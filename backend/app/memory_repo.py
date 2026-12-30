"""Owner-scoped repository adapter connecting SQLite ledger/memory to the pure engine."""
from dataclasses import asdict

from .db import connection
from .financial_engine import (
    LedgerRow,
    NormalizedTransaction,
    UserOverride,
    normalize_transactions,
)
from .financial_engine.transfers import apply_confirmed_transfers


def load_owner_ledger(owner: str) -> list[LedgerRow]:
    """Load all finalized ledger and movement rows for a single verified owner."""
    with connection() as db:
        rows = db.execute(
            """SELECT id, NULL AS account_id, NULL AS date, NULL AS value_date, label, minor,
                      'INR' AS currency, NULL AS reference, NULL AS balance
               FROM ledger WHERE owner=?
               UNION ALL
               SELECT m.id, m.account_id, m.date, m.value_date, m.label, m.minor,
                      a.currency, m.reference, m.balance
               FROM movements m
               JOIN accounts a ON a.owner = m.owner AND a.id = m.account_id
               WHERE m.owner=?""",
            (owner, owner),
        ).fetchall()
    return [
        LedgerRow(
            id=r[0],
            account_id=r[1],
            date=r[2],
            value_date=r[3],
            label=r[4],
            minor=int(r[5]),
            currency=r[6],
            reference=r[7],
            balance=int(r[8]) if r[8] is not None else None,
        )
        for r in rows
    ]


def load_owner_memory(owner: str):
    """Load owner-scoped overrides, merchant rules, and transfer decisions."""
    with connection() as db:
        overrides = {
            r[0]: UserOverride(merchant=r[1], category=r[2], kind=r[3], channel=r[4])
            for r in db.execute(
                "SELECT transaction_id, merchant, category, kind, channel FROM transaction_overrides WHERE owner=?",
                (owner,),
            ).fetchall()
        }
        rules = {
            r[0]: UserOverride(merchant=r[1], category=r[2], kind=r[3])
            for r in db.execute(
                "SELECT pattern, merchant, category, kind FROM merchant_rules WHERE owner=?",
                (owner,),
            ).fetchall()
        }
        transfers = db.execute(
            "SELECT debit_tx_id, credit_tx_id, status FROM confirmed_transfers WHERE owner=?",
            (owner,),
        ).fetchall()
    confirmed = {(r[0], r[1]) for r in transfers if r[2] == "confirmed"}
    rejected = {(r[0], r[1]) for r in transfers if r[2] == "rejected"}
    return overrides, rules, confirmed, rejected


def load_normalized_for_owner(owner: str) -> tuple[list[NormalizedTransaction], set[tuple[str, str]], set[tuple[str, str]]]:
    """Return normalized transactions (with confirmed transfers applied) and transfer sets."""
    ledger = load_owner_ledger(owner)
    overrides, rules, confirmed, rejected = load_owner_memory(owner)
    normalized = normalize_transactions(ledger, tx_overrides=overrides, merchant_rules=rules)
    return apply_confirmed_transfers(normalized, confirmed), confirmed, rejected


def save_transaction_correction(
    owner: str,
    tx_id: str,
    merchant: str | None = None,
    category: str | None = None,
    kind: str | None = None,
    channel: str | None = None,
    note: str | None = None,
    save_merchant_rule: bool = False,
) -> dict | None:
    """Persist an audited correction for an owned transaction; returns None if not found."""
    ledger = load_owner_ledger(owner)
    target = next((r for r in ledger if r.id == tx_id), None)
    if target is None:
        return None
    overrides, rules, confirmed, _rejected = load_owner_memory(owner)
    before = apply_confirmed_transfers(
        normalize_transactions([target], tx_overrides=overrides, merchant_rules=rules), confirmed
    )[0]

    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT merchant, category, kind, channel, note FROM transaction_overrides WHERE owner=? AND transaction_id=?",
            (owner, tx_id),
        ).fetchone()
        new_merchant = merchant if merchant is not None else (existing[0] if existing else None)
        new_category = category if category is not None else (existing[1] if existing else None)
        new_kind = kind if kind is not None else (existing[2] if existing else None)
        new_channel = channel if channel is not None else (existing[3] if existing else None)
        new_note = note if note is not None else (existing[4] if existing else None)

        db.execute(
            """INSERT INTO transaction_overrides(owner, transaction_id, merchant, category, kind, channel, note)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(owner, transaction_id) DO UPDATE SET
                 merchant=excluded.merchant, category=excluded.category, kind=excluded.kind,
                 channel=excluded.channel, note=excluded.note, updated_at=unixepoch()""",
            (owner, tx_id, new_merchant, new_category, new_kind, new_channel, new_note),
        )
        for field_name, new_val in (("merchant", merchant), ("category", category), ("kind", kind), ("channel", channel)):
            if new_val is not None:
                db.execute(
                    "INSERT INTO correction_audit(owner, transaction_id, field, old_value, new_value) VALUES (?, ?, ?, ?, ?)",
                    (owner, tx_id, field_name, str(getattr(before, field_name)), new_val),
                )
        if save_merchant_rule:
            pattern = before.merchant if before.merchant != "Unresolved Merchant" else target.label.strip()
            db.execute(
                """INSERT INTO merchant_rules(owner, pattern, merchant, category, kind)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(owner, pattern) DO UPDATE SET
                     merchant=excluded.merchant, category=excluded.category, kind=excluded.kind, updated_at=unixepoch()""",
                (owner, pattern, new_merchant, new_category, new_kind),
            )

    updated_list, _, _ = load_normalized_for_owner(owner)
    updated = next(r for r in updated_list if r.id == tx_id)
    return {"transaction": asdict(updated), "audit": get_correction_audit(owner, tx_id)}


def get_correction_audit(owner: str, tx_id: str) -> list[dict]:
    """Return owner-scoped correction audit entries for a transaction."""
    with connection() as db:
        rows = db.execute(
            """SELECT field, old_value, new_value, created_at FROM correction_audit
               WHERE owner=? AND transaction_id=? ORDER BY id""",
            (owner, tx_id),
        ).fetchall()
    return [{"field": r[0], "old_value": r[1], "new_value": r[2], "created_at": r[3]} for r in rows]


def save_transfer_decision(owner: str, debit_tx_id: str, credit_tx_id: str, status: str) -> bool:
    """Confirm or reject an internal transfer pair; verifies both transactions belong to owner."""
    ledger = load_owner_ledger(owner)
    by_id = {r.id: r for r in ledger}
    debit = by_id.get(debit_tx_id)
    credit = by_id.get(credit_tx_id)
    if debit is None or credit is None or debit.minor >= 0 or credit.minor <= 0:
        return False
    if debit.account_id == credit.account_id or debit.currency != credit.currency:
        return False
    with connection() as db, db:
        db.execute(
            """INSERT INTO confirmed_transfers(owner, debit_tx_id, credit_tx_id, status)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(owner, debit_tx_id, credit_tx_id) DO UPDATE SET
                 status=excluded.status, updated_at=unixepoch()""",
            (owner, debit_tx_id, credit_tx_id, status),
        )
    return True
