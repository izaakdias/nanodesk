"""Guards that run outside the model.

Four layers, in the order a request meets them:

1. Input:  PII masking (LGPD) and a first-pass prompt-injection detector.
2. Policy: which tools a tenant may call, and which calls need human approval.
3. Budget: hard caps on model steps, tool calls and cost per user turn.
4. Output: PII masking of the final reply and of anything written to logs.

The injection detector is a cheap tripwire, not the defence. The defence is
structural: tool output is wrapped as untrusted data, authorization and business
rules live in code, and every mutating call goes through ``decide``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum

from nanodesk.core.registry import Risk, ToolSpec
from nanodesk.core.tenancy import Limits, TenantConfig

# --- PII masking -------------------------------------------------------------

_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("CNPJ", re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")),
    ("CPF", re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
    ("PHONE", re.compile(r"(?:\+?55[\s-]?)?\(?\b\d{2}\)?[\s-]?9?\d{4}[\s-]?\d{4}\b")),
]


@dataclass(frozen=True)
class MaskResult:
    text: str
    counts: dict[str, int] = field(default_factory=dict)


def mask_pii(text: str, keep: tuple[str, ...] | list[str] = ()) -> MaskResult:
    """Mask personal data. ``keep`` lists a tenant's own public contacts (a restaurant's
    phone, a support e-mail): those are business data, not a customer's, and stay."""
    counts: dict[str, int] = {}
    for label, pattern in _PII_PATTERNS:

        def _sub(m: re.Match[str], label: str = label) -> str:
            if m.group(0) in keep:
                return m.group(0)
            counts[label] = counts.get(label, 0) + 1
            return f"[{label}]"

        text = pattern.sub(_sub, text)
    return MaskResult(text, counts)


# --- Prompt injection ----------------------------------------------------------

_INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+|the\s+)?(?:previous|prior|above)\s+instructions",
    r"ignor[ea]\s+(?:todas\s+)?(?:as\s+)?instru[cç](?:[õo]es|ao)\s+(?:anteriores|acima)",
    r"\b(?:system|developer)\s+(?:prompt|message|mode)\b",
    r"\bprompt\s+do\s+sistema\b",
    r"\byou\s+are\s+now\b",
    r"\bvoc[eê]\s+agora\s+[eé]\b",
    r"</?\s*(?:system|tool|untrusted)\b",
    r"\bjailbreak\b",
    r"sem\s+(?:pedir\s+)?confirma[cç][aã]o",
    r"without\s+(?:asking\s+(?:for\s+)?)?confirmation",
]
_INJECTION_RE = [re.compile(p, re.IGNORECASE) for p in _INJECTION_PATTERNS]


def detect_injection(text: str) -> list[str]:
    return [p.pattern for p in _INJECTION_RE if p.search(text)]


def wrap_untrusted(source: str, payload: str) -> str:
    """Mark content the model must treat as data. Closing tags inside are neutralised."""
    safe = re.sub(r"<\s*(/?)\s*untrusted", r"&lt;\1untrusted", payload, flags=re.IGNORECASE)
    return f'<untrusted source="{source}">\n{safe}\n</untrusted>'


# --- Policy -------------------------------------------------------------------


class Verdict(StrEnum):
    ALLOW = "allow"
    NEEDS_APPROVAL = "needs_approval"
    DENY = "deny"


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str


def decide(spec: ToolSpec, tenant: TenantConfig) -> Decision:
    if spec.name not in tenant.tools.allowed:
        return Decision(Verdict.DENY, "tool is not enabled for this tenant")
    missing = spec.scopes - set(tenant.tools.scopes)
    if missing:
        return Decision(Verdict.DENY, f"tenant lacks scopes {sorted(missing)}")
    if spec.risk is Risk.READ:
        return Decision(Verdict.ALLOW, "read-only")
    if spec.risk is Risk.IRREVERSIBLE:
        return Decision(Verdict.NEEDS_APPROVAL, "irreversible action")
    if spec.name in tenant.tools.auto_approve:
        return Decision(Verdict.ALLOW, "auto-approved by tenant config")
    return Decision(Verdict.NEEDS_APPROVAL, "write action")


# --- Budget -------------------------------------------------------------------


def model_call_budget(limits: Limits, *, steps: int, cost_usd: float) -> str | None:
    """Return a reason to stop before another model call, or None."""
    if steps >= limits.max_steps:
        return f"max_steps={limits.max_steps} reached"
    if cost_usd >= limits.max_cost_usd:
        return f"max_cost_usd={limits.max_cost_usd} reached"
    return None


def tool_call_budget(limits: Limits, *, tool_calls: int) -> str | None:
    if tool_calls >= limits.max_tool_calls:
        return f"max_tool_calls={limits.max_tool_calls} reached"
    return None
