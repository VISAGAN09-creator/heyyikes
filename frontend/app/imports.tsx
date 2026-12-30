"use client";
import {useEffect, useState, type FormEvent} from "react";

export type Statement = {id: string; status: string};
type Review = Statement & {
  reason: string; revision: number; evidence: {method: string; lines: string[]}[] | null;
  parsed: {metadata: {family?: string; opening?: string; closing?: string}; issues: string[];
    rows: {page: number; line: number; label: string; minor: string; balance: string}[]} | null;
  edits: {page:number; line:number; text:string}[] | null;
};
type Props = {statements: Statement[]; call: (path: string, options?: RequestInit) => Promise<Response>;
  refresh: () => void; download: (id:string) => Promise<void>};
const active = (s:string) => s === "queued" || s === "extracting";

export default function Imports({statements,call,refresh,download}:Props) {
  const [detail,setDetail] = useState<Review | null>(null);
  const [changes,setChanges] = useState<Record<string,string>>({});
  const [message,setMessage] = useState("");
  const [busy,setBusy] = useState(false);
  const pending = statements.some(s => active(s.status));
  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(refresh,1800);
    return () => clearInterval(timer);
  },[pending,refresh]);
  async function run(action: () => Promise<void>) {
    setBusy(true); setMessage("");
    try {await action();}
    catch {setMessage("Request failed. Reload the statement status and try again.");}
    finally {setBusy(false);}
  }
  async function request(path:string, options?:RequestInit) {
    const response = await call("statements/"+path,options);
    if (!response.ok) throw new Error();
    return response.json();
  }
  function upload(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const body = new FormData(form);
    const files = body.getAll("files") as File[];
    if (files.length > 5 || files.some(f=>f.size>2*1024*1024)) {
      setMessage("Choose up to five PDFs, each 2 MiB or smaller."); return;
    }
    void run(async () => {
      const data = await request("batch",{method:"POST",body});
      setMessage(data.files.map((f:{status:string; error?:string; duplicate:boolean},i:number)=>
        files[i].name+" — "+(f.error || (f.duplicate ? "Previously uploaded · " : "")+f.status)).join(" · "));
      form.reset(); refresh();
    });
  }
  async function open(id:string) {
    const data:Review = await request(id+"/review");
    setDetail(data);
    setChanges(Object.fromEntries((data.edits || []).map(e=>[e.page+"-"+e.line,e.text])));
  }
  async function decision(action:string) {
    if (!detail) return;
    const edits = Object.entries(changes).map(([key,text])=>{
      const [page,line]=key.split("-").map(Number); return {page,line,text};
    });
    const result = await request(detail.id+"/review",{method:"POST",
      body: JSON.stringify({action,revision:detail.revision,edits})});
    setDetail(result); setMessage(result.reason || result.status); refresh();
  }
  return <section aria-label="Statement imports"><h2>Import synthetic statements</h2>
    <form onSubmit={upload}><label htmlFor="pdfs">PDF files · up to 5, 2 MiB each</label>
    <input className="block my-2" id="pdfs" name="files" type="file" multiple required accept="application/pdf,.pdf"/>
    <button disabled={busy}>Upload PDFs</button></form>
    {message && <p role="status">{message}</p>}
    <ul>{statements.filter(s=>s.status !== "fixture").map(s=><li key={s.id}>
      <div>Statement {s.id.slice(0,8)}<small>{s.status.replaceAll("_"," ")}</small></div>
      <button disabled={busy} onClick={()=>run(()=>open(s.id))}>Inspect</button>
      <button onClick={()=>download(s.id)}>Original PDF</button></li>)}</ul>
    {detail && <article><h2>Statement {detail.id.slice(0,8)}</h2>
    <p>{detail.status.replaceAll("_"," ")} · revision {detail.revision}</p>
    <button onClick={()=>run(()=>open(detail.id))}>Reload status</button>
    {detail.reason && <p>{detail.reason}</p>}
    {detail.status === "password_required" && <form onSubmit={e=>{
      e.preventDefault(); const form=e.currentTarget; const secret=String(new FormData(form).get("password")); form.reset();
      void run(async()=>{await request(detail.id+"/password",{method:"POST",body:secret});
        setMessage("Password submitted. Reload status after processing.");refresh();});
    }}><label>Transient PDF password <input type="password" name="password" required autoComplete="off"/></label>
      <button disabled={busy}>Unlock PDF</button></form>}
    {detail.parsed && <><p>{detail.parsed.metadata.family} · {detail.parsed.rows.length} parsed rows.
      Opening {detail.parsed.metadata.opening ?? "unknown"} paise · closing {detail.parsed.metadata.closing ?? "unknown"} paise.</p>
      {detail.parsed.issues.map((issue,i)=><p key={i}>{issue}</p>)}</>}
    {detail.evidence?.map((page,p)=><details key={p} open={detail.status==="needs_review"}>
      <summary>Source page {p+1} · {page.method}</summary>
      <ol>{page.lines.map((raw,l)=>{const key=(p+1)+"-"+(l+1);return <li className="block" key={key}>
        <small>Line {l+1}</small><code>{raw}</code>
        {detail.status==="needs_review" && /^\d/.test(raw) &&
          <input className="block w-full border p-1" aria-label={"Correction for page "+(p+1)+" line "+(l+1)}
          value={changes[key] ?? raw} onChange={e=>setChanges({...changes,[key]:e.target.value})}/>}</li>;})}</ol></details>)}
    {detail.status==="needs_review" && <button disabled={busy} onClick={()=>run(()=>decision("approve"))}>Validate and approve</button>}
    {["needs_review","failed","password_required"].includes(detail.status) &&
      <div className="flex gap-4"><button disabled={busy} onClick={()=>run(()=>decision("reject"))}>Reject statement</button>
      <button disabled={busy} onClick={()=>run(()=>decision("retry"))}>Reprocess original</button></div>}</article>}
  </section>;
}
