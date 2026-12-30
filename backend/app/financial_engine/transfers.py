"""One-to-one internal transfer matching and refund/reversal candidate detection."""
from dataclasses import replace
from datetime import date

from .types import NormalizedTransaction, TransferCandidate


def _days_apart(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def _has_transfer_clue(debit: NormalizedTransaction, credit: NormalizedTransaction) -> bool:
    if debit.reference and credit.reference and debit.reference == credit.reference:
        return True
    combined = f"{debit.raw_label} {credit.raw_label}".lower()
    return any(word in combined for word in ("transfer", "self", "own", "sweep", "neft", "imps", "rtgs"))


def detect_transfer_candidates(
    rows: list[NormalizedTransaction],
    confirmed_pairs: set[tuple[str, str]] | None = None,
    rejected_pairs: set[tuple[str, str]] | None = None,
    max_days: int = 3,
) -> list[TransferCandidate]:
    """Find one-to-one internal transfer candidates across distinct owned accounts."""
    confirmed = confirmed_pairs or set()
    rejected = rejected_pairs or set()
    debits = [r for r in rows if r.minor < 0 and r.account_id and r.date]
    credits = [r for r in rows if r.minor > 0 and r.account_id and r.date]

    used_credits: set[str] = set()
    candidates: list[TransferCandidate] = []

    for debit in debits:
        matches = [
            c for c in credits
            if c.id not in used_credits
            and c.account_id != debit.account_id
            and c.currency == debit.currency
            and c.minor == -debit.minor
            and (debit.id, c.id) not in rejected
            and _days_apart(debit.date or "", c.date or "") <= max_days
        ]
        if not matches:
            continue
        # Prefer confirmed match, then reference/clue match, then closest date.
        matches.sort(key=lambda c: (
            (debit.id, c.id) not in confirmed,
            not _has_transfer_clue(debit, c),
            _days_apart(debit.date or "", c.date or ""),
            c.id,
        ))
        credit = matches[0]
        pair = (debit.id, credit.id)
        used_credits.add(credit.id)

        is_confirmed = pair in confirmed
        ambiguous = len(matches) > 1
        clue = _has_transfer_clue(debit, credit)
        confidence = "high" if (is_confirmed or (clue and not ambiguous)) else "medium"
        reason = (
            "Confirmed by user" if is_confirmed
            else "Multiple matching candidates; confirm one-to-one pair" if ambiguous
            else "Matching reference/transfer clue across owned accounts" if clue
            else "Opposite-direction equal amount within 3 days across owned accounts"
        )
        candidates.append(TransferCandidate(
            debit_tx_id=debit.id,
            credit_tx_id=credit.id,
            debit_account_id=debit.account_id or "",
            credit_account_id=credit.account_id or "",
            amount_minor=credit.minor,
            currency=debit.currency,
            debit_date=debit.date or "",
            credit_date=credit.date or "",
            confidence=confidence,  # type: ignore[arg-type]
            reason=reason,
            status="confirmed" if is_confirmed else "pending_confirmation",
        ))
    return candidates


def apply_confirmed_transfers(
    rows: list[NormalizedTransaction],
    confirmed_pairs: set[tuple[str, str]],
) -> list[NormalizedTransaction]:
    """Mark transactions belonging to confirmed internal transfer pairs."""
    confirmed_ids = {tx_id for pair in confirmed_pairs for tx_id in pair}
    if not confirmed_ids:
        return rows
    return [
        replace(r, kind="transfer", category="transfer", confidence="user_confirmed")
        if r.id in confirmed_ids else r
        for r in rows
    ]


def detect_refund_candidates(rows: list[NormalizedTransaction]) -> list[dict]:
    """Identify positive transactions that appear to be refunds or reversals of prior debits."""
    debits = [r for r in rows if r.minor < 0]
    results = []
    for credit in rows:
        if credit.minor <= 0:
            continue
        is_refund_kind = credit.kind == "refund"
        matching_debit = next(
            (d for d in debits
             if d.currency == credit.currency
             and -d.minor == credit.minor
             and (d.merchant == credit.merchant or (d.reference and d.reference == credit.reference))),
            None,
        )
        if is_refund_kind or matching_debit is not None:
            results.append({
                "transaction_id": credit.id,
                "matched_debit_id": matching_debit.id if matching_debit else None,
                "amount_minor": str(credit.minor),
                "currency": credit.currency,
                "merchant": credit.merchant,
                "reason": "Explicit refund/reversal keyword" if is_refund_kind else "Exact reversal of prior debit",
            })
    return results
