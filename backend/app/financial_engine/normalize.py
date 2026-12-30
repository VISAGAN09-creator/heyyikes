"""Deterministic description, channel, merchant, and category normalization."""
import re
from typing import Protocol

from .types import Channel, LedgerRow, NormalizedTransaction, TxKind, UserOverride

CHANNEL_PATTERNS: tuple[tuple[Channel, re.Pattern[str]], ...] = (
    ("UPI", re.compile(r"\bupi\b|@", re.IGNORECASE)),
    ("ATM", re.compile(r"\batm\b|\bcash\s*wdl\b|\bcash\s*withdrawal\b", re.IGNORECASE)),
    ("NEFT", re.compile(r"\bneft\b", re.IGNORECASE)),
    ("IMPS", re.compile(r"\bimps\b", re.IGNORECASE)),
    ("RTGS", re.compile(r"\brtgs\b", re.IGNORECASE)),
    ("card", re.compile(r"\b(pos|card|debit\s*card|credit\s*card|visa|mastercard|rupay)\b", re.IGNORECASE)),
    ("cheque", re.compile(r"\b(chq|cheque)\b", re.IGNORECASE)),
    ("cash", re.compile(r"\bcash\b", re.IGNORECASE)),
)

REFUND_PATTERN = re.compile(r"\b(refund|reversal|reversed|chargeback|cashback)\b", re.IGNORECASE)
TRANSFER_HINT_PATTERN = re.compile(r"\b(self\s*transfer|own\s*account|internal\s*transfer|sweep)\b", re.IGNORECASE)

MERCHANT_RULES: tuple[tuple[re.Pattern[str], str, str, TxKind | None], ...] = (
    (re.compile(r"\b(salary|stipend|payroll|project\s*fee|design\s*work|consulting)\b", re.IGNORECASE),
     "Income / Fee", "income", "income"),
    (re.compile(r"\b(rent|landlord|lease)\b", re.IGNORECASE), "Housing Rent", "rent", "expense"),
    (re.compile(r"\b(emi|loan|mortgage)\b", re.IGNORECASE), "Loan EMI", "emi", "expense"),
    (re.compile(r"\b(electricity|water\s*bill|broadband|internet|mobile\s*bill|utility|utilities)\b", re.IGNORECASE),
     "Utilities", "utilities", "expense"),
    (re.compile(r"\b(netflix|spotify|icloud|prime|subscription|saas|membership)\b", re.IGNORECASE),
     "Subscription", "subscriptions", "expense"),
    (re.compile(r"\b(cafe|coffee|restaurant|dining|breakfast|lunch|dinner)\b", re.IGNORECASE),
     "Dining & Cafe", "dining", "expense"),
    (re.compile(r"\b(grocer|groceries|supermarket|market|mart)\b", re.IGNORECASE),
     "Groceries", "groceries", "expense"),
    (re.compile(r"\b(bookshop|books|stationery)\b", re.IGNORECASE),
     "Books & Learning", "shopping", "expense"),
    (re.compile(r"\b(rail|bus|metro|flight|uber|ola|cab|ticket|fuel|petrol)\b", re.IGNORECASE),
     "Transit & Travel", "transport", "expense"),
    (re.compile(r"\b(pharmacy|clinic|hospital|medical|health)\b", re.IGNORECASE),
     "Healthcare", "healthcare", "expense"),
)


class ClassifierPort(Protocol):
    """Optional interface for classifying unresolved sanitized narrations."""

    def classify(self, sanitized_label: str, minor: int, currency: str) -> tuple[str, str] | None: ...


def detect_channel(label: str) -> Channel:
    """Detect payment channel from narration keywords."""
    for channel, pattern in CHANNEL_PATTERNS:
        if pattern.search(label):
            return channel
    return "unknown"


def clean_merchant_name(label: str) -> str:
    """Extract a stable, human-readable merchant key from raw narration."""
    cleaned = re.sub(r"\b(upi|neft|imps|rtgs|pos|atm|ref\s*\w+)\b", " ", label, flags=re.IGNORECASE)
    cleaned = re.sub(r"[^A-Za-z0-9\s&-]", " ", cleaned)
    tokens = [t for t in cleaned.split() if not t.isdigit()]
    return " ".join(tokens[:4]).strip() or "Unresolved Merchant"


def normalize_transaction(
    row: LedgerRow,
    tx_override: UserOverride | None = None,
    merchant_rules: dict[str, UserOverride] | None = None,
    classifier: ClassifierPort | None = None,
) -> NormalizedTransaction:
    """Normalize a single transaction; user overrides take precedence over built-in rules."""
    label = row.label.strip()
    channel = detect_channel(label)
    merchant = clean_merchant_name(label)
    category = "uncategorized"
    kind: TxKind = "income" if row.minor > 0 else "expense"
    confidence: str = "medium"
    override_applied = False

    if channel in ("ATM", "cash") and row.minor < 0:
        category = "cash_withdrawal"
        kind = "cash_withdrawal"
        confidence = "medium"
    elif REFUND_PATTERN.search(label) and row.minor > 0:
        category = "refund"
        kind = "refund"
        confidence = "medium"
    elif TRANSFER_HINT_PATTERN.search(label):
        category = "transfer"
        kind = "unknown"
        confidence = "low"
    else:
        matched = False
        for pattern, default_merchant, cat, forced_kind in MERCHANT_RULES:
            if pattern.search(label):
                category = cat
                if forced_kind == "income" and row.minor > 0:
                    kind = "income"
                elif row.minor < 0:
                    kind = "expense"
                else:
                    kind = "unknown"
                if merchant == "Unresolved Merchant":
                    merchant = default_merchant
                confidence = "high"
                matched = True
                break
        if not matched:
            if classifier is not None:
                suggestion = classifier.classify(merchant, row.minor, row.currency)
                if suggestion:
                    merchant, category = suggestion
                    confidence = "medium"
            if category == "uncategorized":
                kind = "income" if row.minor > 0 else "expense"
                confidence = "low"

    if merchant_rules:
        lowered = label.lower()
        for pattern_key, rule in merchant_rules.items():
            if pattern_key.lower() in lowered:
                merchant = rule.merchant or merchant
                category = rule.category or category
                kind = rule.kind or kind
                channel = rule.channel or channel
                confidence = "user_confirmed"
                override_applied = True
                break

    if tx_override is not None:
        merchant = tx_override.merchant or merchant
        category = tx_override.category or category
        kind = tx_override.kind or kind
        channel = tx_override.channel or channel
        confidence = "user_confirmed"
        override_applied = True

    return NormalizedTransaction(
        id=row.id,
        account_id=row.account_id,
        date=row.date,
        value_date=row.value_date,
        raw_label=row.label,
        merchant=merchant,
        channel=channel,
        category=category,
        kind=kind,
        minor=row.minor,
        currency=row.currency,
        reference=row.reference,
        balance=row.balance,
        confidence=confidence,  # type: ignore[arg-type]
        override_applied=override_applied,
    )


def normalize_transactions(
    rows: list[LedgerRow],
    tx_overrides: dict[str, UserOverride] | None = None,
    merchant_rules: dict[str, UserOverride] | None = None,
    classifier: ClassifierPort | None = None,
) -> list[NormalizedTransaction]:
    """Normalize a list of transactions deterministically."""
    tx_map = tx_overrides or {}
    return [
        normalize_transaction(row, tx_override=tx_map.get(row.id), merchant_rules=merchant_rules, classifier=classifier)
        for row in rows
    ]
