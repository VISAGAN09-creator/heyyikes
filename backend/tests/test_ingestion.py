import copy
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.auth import LocalSessions
from app.db import connection, migrate, run_fixture_job
from app.imports import process_one
from app.main import app
from app.synthetic import HDFC, ICICI, OVERLAP, SBI, make_pdf

API = "/api/v1"
FERN = "fixture-fern"
IRIS = "fixture-iris"


@pytest.fixture
def client():
    migrate()
    while run_fixture_job():
        pass
    with TestClient(app) as api:
        api.headers["Authorization"] = "Bearer " + LocalSessions().issue(FERN)
        yield api


def upload(client, *docs, **kwargs):
    response = client.post(API+"/statements/batch",
                           files=[("files",("fictional.pdf",doc,"application/pdf")) for doc in docs], **kwargs)
    assert response.status_code == 202, response.text
    return response.json()


def inspect(client,item):
    response = client.get(f"{API}/statements/{item}/review")
    assert response.status_code == 200
    return response.json()


def decide(client,item,action,edits=()):
    review = inspect(client,item)
    response = client.post(f"{API}/statements/{item}/review",json={
        "revision":review["revision"],"action":action,"edits":edits})
    assert response.status_code == 200,response.text
    return response.json()


def net(client):
    return int(client.get(API+"/overview").json()["net_minor"])


# Independent gold: ref, transaction day, value day, narration, signed paise, running paise, page.
GOLD = {
    "SBI":[("REF100",1,2,"Studio stipend",5000,15000,1),("REF101",2,2,"Corner cafe breakfast",-1000,14000,1),
           ("REF102",2,2,"Corner cafe breakfast",-1000,13000,2)],
    "HDFC":[("PAY900",4,5,"Design work",10000,6000,1),("PAY901",5,5,"Market",-2025,3975,1)],
    "ICICI":[("PAY802",8,None,"Bus ticket",-1250,7750,1),("PAY801",7,None,"Project fee",4000,9000,1)],
}


@pytest.mark.parametrize("family,pages,scan",[("SBI",SBI,()),("HDFC",HDFC,()),("ICICI",ICICI,(0,))])
def test_exact_gold(client,family,pages,scan):
    initial = net(client)
    item = upload(client,make_pdf(pages,scan))["files"][0]["statement_id"]
    assert process_one()
    result = inspect(client,item)
    assert result["status"] == ("needs_review" if scan else "ready"), result
    parsed = result["parsed"]
    assert parsed["issues"] == [] and parsed["metadata"]["family"] == family
    assert all(p["method"] == ("ocr" if scan else "native") for p in result["evidence"])
    actual = []
    for r in parsed["rows"]:
        assert r["reference"] in result["evidence"][r["page"]-1]["lines"][r["line"]-1]
        actual.append((r["reference"],int(r["date"][-2:]),int(r["value_date"][-2:]) if r["value_date"] else None,
                       r["label"],int(r["minor"]),int(r["balance"]),r["page"]))
    assert actual == GOLD[family]
    if scan:
        assert net(client) == initial
        assert decide(client,item,"approve")["status"] == "ready"
    assert net(client) == initial + sum(r[4] for r in GOLD[family])


def test_batch_overlap_idempotence_and_private_sources(client):
    initial = net(client)
    a,b = make_pdf(SBI),make_pdf(OVERLAP)
    with ThreadPoolExecutor(2) as pool:
        duplicates = list(pool.map(lambda _:upload(client,a)["files"][0],range(2)))
    assert {r["duplicate"] for r in duplicates} == {True,False}
    batch = upload(client,a,b,b"wrong magic",b"%PDF-1.4 corrupted fixture")
    first,second,bad,corrupt = batch["files"]
    assert first["duplicate"] and first["statement_id"] == duplicates[0]["statement_id"]
    assert bad["error"] == "invalid_pdf_type"
    while process_one():
        pass
    statuses = client.get(API+"/statements/batches/"+batch["batch_id"]).json()["files"]
    assert [r["status"] for r in statuses] == ["ready","ready","rejected","failed"]
    assert inspect(client,corrupt["statement_id"])["reason"] == "invalid_or_unreadable_pdf"
    assert net(client) == initial+2450
    rows = [r for r in client.get(API+"/transactions").json() if r["reference"]]
    assert len(rows) == 4 and sum(r["minor"]=="-1000" for r in rows) == 2
    shared = next(r["id"] for r in rows if r["reference"]=="REF102")
    path = API+"/transactions/"+shared+"/sources"
    assert {(s["statement_id"],s["page"]) for s in client.get(path).json()} == {
        (first["statement_id"],2),(second["statement_id"],1)}
    item = first["statement_id"]
    assert client.get(f"{API}/statements/{item}/document").content == a
    iris = {"Authorization":"Bearer "+LocalSessions().issue(IRIS)}
    for url in (path, f"{API}/statements/{item}/document", f"{API}/statements/{item}/review",
                API+"/statements/batches/"+batch["batch_id"],API+"/jobs/"+item):
        assert client.get(url,headers=iris).status_code == 404
    assert client.post(f"{API}/statements/{item}/review",headers=iris,json={
        "revision":1,"action":"reject"}).status_code == 404
    other = upload(client,a,headers=iris)["files"][0]
    assert not other["duplicate"] and other["statement_id"] != item
    assert process_one()
    assert client.get(f"{API}/statements/{other['statement_id']}/document",headers=iris).content == a
    migrate()
    assert client.get(f"{API}/statements/{item}/document").content == a


def test_review_corrections_retry_and_conflicting_reference(client):
    broken = copy.deepcopy(HDFC)
    broken[0][-2] = broken[0][-2].replace("20.25","23.25")
    item = upload(client,make_pdf(broken))["files"][0]["statement_id"]
    before = net(client)
    assert process_one()
    review = inspect(client,item)
    assert review["status"] == "needs_review" and net(client)==before
    assert decide(client,item,"approve")["status"] == "needs_review"
    assert decide(client,item,"retry")["status"] == "queued"
    assert process_one()
    fixed = decide(client,item,"approve",[{"page":1,"line":7,"text":HDFC[0][-2]}])
    assert fixed["status"] == "ready" and len(fixed["audit"]) == 3
    assert fixed["evidence"][0]["lines"][6] == broken[0][-2]
    assert net(client)==before+7975
    assert client.post(f"{API}/statements/{item}/review",json={"revision":0,"action":"reject"}).status_code==409
    conflict = copy.deepcopy(HDFC)
    conflict[0][5] = conflict[0][5].replace("PAY900","PAY910")
    conflict[0][6] = conflict[0][6].replace("Market","Other")
    other = upload(client,make_pdf(conflict))["files"][0]["statement_id"]
    assert process_one() and inspect(client,other)["status"]=="needs_review"
    assert decide(client,other,"reject")["status"]=="rejected"
    assert net(client)==before+7975


def test_ocr_failure_password_and_lease_recovery(client):
    blank, locked = make_pdf([[]]), make_pdf(HDFC,password="fictional-pass")
    items = upload(client,blank,locked)["files"]
    assert process_one()
    assert inspect(client,items[0]["statement_id"])["reason"]=="ocr_empty"
    item = items[1]["statement_id"]
    with connection() as db, db:
        db.execute("UPDATE imports SET status='extracting',lease='old',deadline=0 WHERE id=?",(item,))
    assert process_one() and inspect(client,item)["status"]=="password_required"
    assert process_one((FERN,item,"wrong")) and inspect(client,item)["status"]=="password_required"
    assert process_one((FERN,item,"fictional-pass")) and inspect(client,item)["status"]=="ready"
    assert client.get(f"{API}/statements/{item}/document").content==locked
    assert "fictional-pass" not in json.dumps(inspect(client,item))


def test_mixed_pages_and_missing_evidence(client):
    mixed = copy.deepcopy(SBI)
    item = upload(client,make_pdf(mixed,scanned={1}))["files"][0]["statement_id"]
    assert process_one()
    review = inspect(client,item)
    assert [p["method"] for p in review["evidence"]]==["native","ocr"]
    assert review["status"]=="needs_review"
    assert len(review["parsed"]["rows"])==3
    mixed[1].pop()
    item = upload(client,make_pdf(mixed))["files"][0]["statement_id"]
    assert process_one() and inspect(client,item)["status"]=="needs_review"
    assert decide(client,item,"approve")["status"]=="needs_review"


def test_ocr_nonzero_exit_fails_safely(client, monkeypatch, tmp_path):
    from types import SimpleNamespace

    import app.extract as extract_mod
    pdf_path = tmp_path / "scan.pdf"
    pdf_path.write_bytes(make_pdf(ICICI, scanned={0}))
    monkeypatch.setattr(extract_mod.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1, stdout=b""))
    with pytest.raises(extract_mod.ExtractionError, match="ocr_failed"):
        extract_mod.extract(str(pdf_path), "")
    monkeypatch.setattr("app.imports.extract_child", lambda *_a, **_kw: {"error": "ocr_failed"})
    item = upload(client, pdf_path.read_bytes())["files"][0]["statement_id"]
    assert process_one()
    result = inspect(client, item)
    assert result["status"] == "failed" and result["reason"] == "ocr_failed"
