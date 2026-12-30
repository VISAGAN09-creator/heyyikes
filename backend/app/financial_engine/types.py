"""Core immutable data types for the pure financial engine."""
from dataclasses import dataclass
from typing import Literal

Channel = Literal["UPI", "ATM", "NEFT", "IMPS", "RTGS", "card", "cheque", "cash", "unknown"]
TxKind = Literal["income", "expense", "transfer", "refund", "cash_withdrawal", "unknown"]


@dataclass(frozen=True)
class LedgerRow:
    """Single canonical transaction record from ledger or statement movements."""

    id: str
    account_id: str | None
    date: str | None
    value_date: str | None
    label: str
    minor: int
    currency: str = "INR"
    reference: str | None = None
    balance: int | None = None


@dataclass(frozen=True)
class UserOverride:
    """Owner-scoped correction or merchant rule stored in financial memory."""

    merchant: str | None = None
    category: str | None = None
    kind: TxKind | None = None
    channel: Channel | None = None


@dataclass(frozen=True)
class NormalizedTransaction:
    """Transaction enriched with deterministic channel, merchant, category, and kind."""

    id: str
    account_id: str | None
    date: str | None
    value_date: str | None
    raw_label: str
    merchant: str
    channel: Channel
    category: str
    kind: TxKind
    minor: int
    currency: str
    reference: str | None
    balance: int | None
    confidence: Literal["user_confirmed", "high", "medium", "low"]
    override_applied: bool


@dataclass(frozen=True)
class Coverage:
    """Data coverage metadata returned with every financial aggregate."""

    start_date: str | None
    end_date: str | None
    transaction_count: int
    dated_count: int
    undated_count: int
    accounts: tuple[str, ...]
    currencies: tuple[str, ...]


@dataclass(frozen=True)
class TransferCandidate:
    """Potential one-to-one internal transfer between two owned accounts."""

    debit_tx_id: str
    credit_tx_id: str
    debit_account_id: str
    credit_account_id: str
    amount_minor: int
    currency: str
    debit_date: str
    credit_date: str
    confidence: Literal["high", "medium"]
    reason: str
    status: Literal["confirmed", "rejected", "pending_confirmation"]
