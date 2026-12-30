"""Three explicit fictional INR layouts. Every nonempty source line is accounted for."""
import re
from datetime import date, datetime

VERSION = "synthetic-inr/1"
HEADERS = {
    "SBI": "Txn Date Value Date Description Ref Debit Credit Balance",
    "HDFC": "Date Narration Ref Value Date Withdrawal Deposit Closing Balance",
    "ICICI": "Date Ref Remarks Amount Type Balance",
}
MARK = "SYNTHETIC / NOT A REAL BANK STATEMENT"


def money(value):
    if not re.fullmatch(r"-?\d{1,13}\.\d{2}", value):
        raise ValueError("Invalid decimal amount")
    return int(value.replace(".", ""))


def day(value):
    if not re.fullmatch(r"\d{2}/\d{2}/\d{4}", value):
        raise ValueError("Invalid transaction date")
    return datetime.strptime(value, "%d/%m/%Y").date().isoformat()


def parse_row(family, text):
    parts = text.split()
    txn_date = day(parts[0])
    value_date = None
    if family == "ICICI":
        ref = parts[1]
        narration = " ".join(parts[2:-3])
        amount = money(parts[-3])
        if parts[-2] not in ("DR", "CR") or amount <= 0:
            raise ValueError("Expected DR or CR")
        signed = -amount if parts[-2] == "DR" else amount
    else:
        if family == "SBI":
            value_date, ref = day(parts[1]), parts[-4]
            narration = " ".join(parts[2:-4])
        else:
            ref, value_date = parts[-5], day(parts[-4])
            narration = " ".join(parts[1:-5])
        debit, credit = parts[-3:-1]
        if (debit == "-") == (credit == "-"):
            raise ValueError("Expected one amount")
        amount = money(credit if debit == "-" else debit)
        if amount <= 0:
            raise ValueError("Nonpositive amount")
        signed = amount if debit == "-" else -amount
    if not narration or not re.fullmatch(r"[A-Z0-9]{3,30}", ref):
        raise ValueError("Missing narration or reliable reference")
    return {"date": txn_date, "value_date": value_date, "label": narration, "reference": ref,
                "minor": str(signed), "balance": str(money(parts[-1]))}


def parse(pages):
    meta = {}
    issues = []
    rows = []
    marks = 0
    table = False
    headers = 0
    for page, sheet in enumerate(pages, 1):
        for line, text in enumerate(sheet["lines"], 1):
            pos = f"Page {page}, line {line}"
            if text == MARK:
                marks += 1
                continue
            match = re.fullmatch(r"Format (SBI|HDFC|ICICI) Account (TEST[A-Z0-9]{2,12}) Currency INR", text)
            if match:
                family, account = match.groups()
                if meta.get("family", family) != family or meta.get("account", account) != account:
                    issues.append(f"{pos}: inconsistent account or layout")
                meta.update(family=family, account=account, currency="INR")
                continue
            try:
                if text.startswith("Period "):
                    _, start, end = text.split()
                    start, end = date.fromisoformat(start).isoformat(), date.fromisoformat(end).isoformat()
                    if start > end or "start" in meta:
                        raise ValueError()
                    meta.update(start=start, end=end)
                elif text.startswith(("Opening ", "Closing ")):
                    name, value = text.lower().split()
                    if name in meta:
                        raise ValueError()
                    meta[name] = str(money(value))
                    if name == "closing":
                        table = False
                elif text == HEADERS.get(meta.get("family")):
                    table = True
                    headers += 1
                elif table and text.startswith("Continued ") and rows:
                    rows[-1]["label"] += " " + text.removeprefix("Continued ")
                    rows[-1]["continuations"].append([page, line])
                elif table:
                    row = parse_row(meta["family"], text)
                    rows.append(dict(**row, page=page, line=line, method=sheet["method"], continuations=[]))
                else:
                    raise ValueError()
            except (IndexError, KeyError, ValueError):
                issues.append(f"{pos}: unreadable or unexpected line")
    if not marks or not headers or not rows or not {"start","end","opening","closing","account","family"} <= meta.keys():
        issues.append("Missing synthetic identity, table, period, rows or balances")
    if len({r["reference"] for r in rows}) != len(rows):
        issues.append("Repeated transaction reference within statement")
    if {"start", "end", "opening", "closing"} <= meta.keys():
        balance = int(meta["opening"])
        ordered = reversed(rows) if meta.get("family") == "ICICI" else iter(rows)
        previous = meta["start"]
        for row in ordered:
            if not previous <= row["date"] <= meta["end"]:
                issues.append(f"Date order or coverage at page {row['page']}, line {row['line']}")
            previous = row["date"]
            balance += int(row["minor"])
            if balance != int(row["balance"]):
                issues.append(f"Running balance mismatch at page {row['page']}, line {row['line']}")
        if balance != int(meta["closing"]):
            issues.append("Opening plus signed movements differs from closing")
    return {"parser": VERSION, "metadata": meta, "rows": rows, "issues": issues}
