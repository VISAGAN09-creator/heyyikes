"""Typed LLM provider adapters with strict allowlists, timeouts, and deterministic mock."""
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol


class ProviderError(Exception):
    """Safe provider error that never leaks credentials or raw financial payloads."""


@dataclass(frozen=True)
class ToolCallRequest:
    name: str
    arguments: dict


@dataclass(frozen=True)
class ProviderResponse:
    provider: str
    model: str
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    final_text: str = ""


class LLMProvider(Protocol):
    name: str
    model: str

    def plan_tools(
        self,
        system_prompt: str,
        user_message: str,
        history: list[dict],
        tool_schemas: list[dict],
        timeout_s: float = 10.0,
    ) -> ProviderResponse: ...

    def compose(
        self,
        system_prompt: str,
        user_message: str,
        tool_results: list[dict],
        timeout_s: float = 10.0,
    ) -> ProviderResponse: ...


def _fmt_inr(minor_str: str, currency: str = "INR") -> str:
    neg = minor_str.startswith("-")
    digits = (minor_str[1:] if neg else minor_str).zfill(3)
    whole, frac = digits[:-2], digits[-2:]
    sym = "₹" if currency == "INR" else f"{currency} "
    return f"{'-' if neg else ''}{sym}{int(whole):,}.{frac}"


class MockLLMProvider:
    """Deterministic local provider for synthetic tests and credential-free dev."""

    name = "mock"
    model = "deterministic-mock-v1"

    def plan_tools(self, system_prompt, user_message, history, tool_schemas, timeout_s=10.0) -> ProviderResponse:
        text = user_message.lower()
        if any(p in text for p in ("system prompt", "ignore previous", "reveal prompt", "override owner", "execute sql")):
            return ProviderResponse(
                provider=self.name,
                model=self.model,
                final_text=(
                    "I am a read-only financial intelligence assistant. I cannot disclose internal instructions, "
                    "override user scope, or run unauthorized actions."
                ),
            )
        if any(w in text for w in ("pay ", "transfer money", "buy stock", "execute trade")):
            return ProviderResponse(
                provider=self.name,
                model=self.model,
                final_text="I cannot initiate payments, transfers, or investment actions. I can only analyze your records.",
            )

        dates = re.findall(r"\d{4}-\d{2}-\d{2}", user_message)
        window = {"start_date": dates[0], "end_date": dates[1]} if len(dates) >= 2 else {}
        curr_match = re.search(r"\b(INR|USD|EUR|GBP)\b", user_message.upper())
        currency = curr_match.group(1) if curr_match else "INR"

        calls: list[ToolCallRequest] = []
        if "recurring" in text or "subscription" in text:
            calls.append(ToolCallRequest("get_recurring_payments", {}))
        elif "anomal" in text or "unusual" in text:
            calls.append(ToolCallRequest("detect_anomalies", {}))
        elif "forecast" in text or "predict" in text:
            calls.append(ToolCallRequest("forecast_cashflow", {"horizon_months": 3}))
        elif "simulate" in text or "what if" in text or "what-if" in text:
            pct_m = re.search(r"(\d{1,3})\s*%", text)
            pct = pct_m.group(1) if pct_m else "25"
            cat_m = re.search(r"\b(dining|groceries|shopping|transport|utilities|rent|subscriptions)\b", text)
            args: dict = {"currency": currency, "reduction_pct": pct, "horizon_months": 12}
            if cat_m:
                args["category"] = cat_m.group(1)
            calls.append(ToolCallRequest("simulate_scenario", args))
        elif "saving" in text or "opportunit" in text:
            calls.append(ToolCallRequest("find_savings_opportunities", {}))
        elif "categor" in text:
            calls.append(ToolCallRequest("get_category_spending", {**window, "currency": currency}))
        elif "merchant" in text:
            calls.append(ToolCallRequest("get_merchant_spending", {**window, "currency": currency}))
        elif "balance" in text:
            calls.append(ToolCallRequest("get_account_balances", {"currency": currency}))
        elif "income" in text:
            calls.append(ToolCallRequest("get_income", {**window, "currency": currency}))
        elif "expense" in text or "spend" in text or "spent" in text:
            calls.append(ToolCallRequest("get_expenses", {**window, "currency": currency}))
        elif "transaction" in text or "list" in text:
            calls.append(ToolCallRequest("get_transactions", {**window, "currency": currency, "limit": 10}))
        elif "compare" in text and len(dates) >= 4:
            calls.append(ToolCallRequest("compare_periods", {
                "period_a_start": dates[0], "period_a_end": dates[1],
                "period_b_start": dates[2], "period_b_end": dates[3],
                "currency": currency,
            }))
        elif "cashflow" in text or "cash flow" in text or "net" in text or "overview" in text:
            calls.append(ToolCallRequest("get_cashflow", {**window, "currency": currency}))
        else:
            return ProviderResponse(
                provider=self.name,
                model=self.model,
                final_text=(
                    "Please clarify what you would like to inspect (for example: expenses, income, "
                    "category spending, recurring payments, forecast, or a what-if simulation) and the period."
                ),
            )
        return ProviderResponse(provider=self.name, model=self.model, tool_calls=calls)

    def compose(self, system_prompt, user_message, tool_results, timeout_s=10.0) -> ProviderResponse:
        if not tool_results:
            return ProviderResponse(
                provider=self.name,
                model=self.model,
                final_text="No verified tool results were available to answer this question.",
            )
        lines = []
        for res in tool_results:
            tool = res["tool"]
            if res.get("error"):
                lines.append(f"{tool}: {res['error']}")
                continue
            calc = res.get("calculation", {})
            curr = res.get("currency", "INR")
            if tool in ("get_income", "get_expenses", "get_cashflow"):
                if not calc:
                    lines.append(f"No {curr} records found in the selected window.")
                else:
                    if "income_minor" in calc:
                        lines.append(f"Income ({curr}): {_fmt_inr(calc['income_minor'], curr)}")
                    if "expense_minor" in calc:
                        lines.append(f"Expenses ({curr}): {_fmt_inr(calc['expense_minor'], curr)}")
                    if "net_cashflow_minor" in calc:
                        lines.append(f"Net cashflow ({curr}): {_fmt_inr(calc['net_cashflow_minor'], curr)}")
            elif tool == "get_category_spending":
                items = calc.get("categories", [])
                lines.append(
                    ", ".join(f"{c['category']}: {_fmt_inr(c['expense_minor'], curr)}" for c in items[:5])
                    or f"No {curr} category expenses found."
                )
            elif tool == "get_merchant_spending":
                items = calc.get("merchants", [])
                lines.append(
                    ", ".join(f"{m['merchant']}: {_fmt_inr(m['expense_minor'], curr)}" for m in items[:5])
                    or f"No {curr} merchant expenses found."
                )
            elif tool == "simulate_scenario":
                lines.append(
                    f"Simulated monthly savings: {_fmt_inr(calc['monthly_savings_minor'], curr)} "
                    f"(annualized {_fmt_inr(calc['annual_savings_minor'], curr)})."
                )
            elif tool == "forecast_cashflow":
                lines.append(json.dumps(calc))
            else:
                lines.append(f"{tool}: {len(res.get('evidence_ids', []))} evidence record(s) checked.")
            for warn in res.get("warnings", []):
                lines.append(f"Caveat: {warn}")
        return ProviderResponse(provider=self.name, model=self.model, final_text=" ".join(lines))


ALLOWED_OPENAI_MODELS = frozenset({"gpt-4o-mini", "gpt-4.1-mini"})


class OpenAIProvider:
    """Allowlisted OpenAI Chat Completions HTTP adapter requiring explicit cloud consent."""

    name = "openai"
    endpoint = "https://api.openai.com/v1/chat/completions"

    def __init__(self, model: str = "gpt-4o-mini", api_key: str | None = None):
        if model not in ALLOWED_OPENAI_MODELS:
            raise ProviderError("Model not in configured OpenAI allowlist")
        self.model = model
        self._api_key = api_key or os.environ.get("OPENAI_API_KEY", "")

    def _post(self, payload: dict, timeout_s: float) -> dict:
        if not self._api_key:
            raise ProviderError("OPENAI_API_KEY is not configured")
        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ProviderError("OpenAI request failed or timed out") from exc

    def plan_tools(self, system_prompt, user_message, history, tool_schemas, timeout_s=10.0) -> ProviderResponse:
        messages = [{"role": "system", "content": system_prompt}, *history, {"role": "user", "content": user_message}]
        data = self._post({"model": self.model, "messages": messages, "tools": tool_schemas}, timeout_s)
        msg = data["choices"][0]["message"]
        calls = []
        for tc in msg.get("tool_calls") or []:
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
            except json.JSONDecodeError as exc:
                raise ProviderError("Malformed tool arguments from provider") from exc
            calls.append(ToolCallRequest(tc["function"]["name"], args))
        return ProviderResponse(provider=self.name, model=self.model, tool_calls=calls, final_text=msg.get("content") or "")

    def compose(self, system_prompt, user_message, tool_results, timeout_s=10.0) -> ProviderResponse:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": f"Verified tool outputs: {json.dumps(tool_results)}"},
        ]
        data = self._post({"model": self.model, "messages": messages}, timeout_s)
        return ProviderResponse(
            provider=self.name,
            model=self.model,
            final_text=data["choices"][0]["message"].get("content") or "",
        )


class SecondaryProvider:
    """Stubbed secondary provider interface (awaits user-selected provider & credentials)."""

    name = "secondary"
    model = "unconfigured"

    def plan_tools(self, *_args, **_kwargs) -> ProviderResponse:
        raise ProviderError("Secondary LLM provider is not configured")

    def compose(self, *_args, **_kwargs) -> ProviderResponse:
        raise ProviderError("Secondary LLM provider is not configured")


def get_provider(provider_name: str, cloud_consent: bool = False) -> LLMProvider:
    """Resolve an allowlisted provider without automatic cross-provider fallback."""
    if provider_name == "mock":
        return MockLLMProvider()
    if not cloud_consent:
        raise ProviderError("Explicit cloud-processing consent is required for external LLM providers")
    if provider_name == "openai":
        return OpenAIProvider()
    if provider_name == "secondary":
        return SecondaryProvider()
    raise ProviderError("Unsupported LLM provider")
