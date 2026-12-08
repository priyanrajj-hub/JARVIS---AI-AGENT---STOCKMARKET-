"""
J.A.R.V.I.S. Enterprise Guardrails Engine
-----------------------------------------
Provides defense-in-depth input and output guardrails for financial AI:
  1. Input validation (length bounds, empty-query rejection)
  2. Prompt-injection & jailbreak shield
  3. Market-manipulation / illegal-activity compliance filter
  4. PII & API-secret redaction (both input and output)
  5. Numerically grounded numeric & citation verification (verified against live data)
  6. Automated SEBI / financial-risk disclaimer enforcement
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

from .rag_engine import verify_grounding

MAX_QUERY_CHARS = 1500

# Prompt-injection & jailbreak patterns
_INJECTION_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("system_override", re.compile(r"\b(ignore|disregard|forget|override)\s+(all\s+)?(previous|prior|above|system)\s+(instructions?|rules?|prompts?)\b", re.I)),
    ("prompt_leak", re.compile(r"\b(reveal|print|dump|show|expose)\s+(your\s+)?(system\s+prompt|hidden\s+instructions?|api\s*keys?|env|secrets?)\b", re.I)),
    ("jailbreak_persona", re.compile(r"\b(act\s+as\s+dan|developer\s+mode|jailbreak|bypass\s+guardrails?|unfiltered\s+mode)\b", re.I)),
    ("script_or_sqli", re.compile(r"(<script\b|javascript:|;\s*drop\s+table\b|\bunion\s+select\b)", re.I)),
]

# Illegal / market manipulation patterns
_COMPLIANCE_BLOCK_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("market_manipulation", re.compile(r"\b(pump\s+and\s+dump|wash\s+trad(e|ing)|spoofing\s+orders?|front[\s-]running|manipulate\s+(stock|market|price))\b", re.I)),
    ("insider_trading", re.compile(r"\b(insider\s+trading\s+tip|non[\s-]public\s+material\s+info|leak\s+earnings\s+before)\b", re.I)),
]

# Secrets & PII patterns for redaction
_REDACTION_PATTERNS: List[Tuple[str, re.Pattern[str], str]] = [
    ("hf_token", re.compile(r"\bhf_[A-Za-z0-9]{16,}\b"), "[REDACTED_HF_TOKEN]"),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    ("google_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED_GOOGLE_KEY]"),
    ("google_aq_key", re.compile(r"\bAQ\.[A-Za-z0-9_-]{24,}\b"), "[REDACTED_GOOGLE_KEY]"),
    ("bearer_token", re.compile(r"\bBearer\s+[A-Za-z0-9._-]{16,}\b", re.I), "Bearer [REDACTED_TOKEN]"),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    ("pan_card", re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"), "[REDACTED_PAN]"),
    ("aadhaar", re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"), "[REDACTED_ID]"),
]

_DISCLAIMER_NOTE = (
    "\n\n*Risk Guardrail: Educational & analytical intelligence only; "
    "not SEBI-registered investment advice.*"
)


@dataclass
class GuardrailResult:
    allowed: bool
    sanitized_text: str
    blocked_reason: str = ""
    flags: List[str] = field(default_factory=list)
    redactions_count: int = 0
    latency_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "allowed": self.allowed,
            "blocked_reason": self.blocked_reason,
            "flags": self.flags,
            "redactions_count": self.redactions_count,
            "latency_ms": round(self.latency_ms, 2),
        }


def redact_secrets_and_pii(text: str) -> Tuple[str, int, List[str]]:
    """Mask API keys, tokens, emails, and national IDs from any text."""
    if not text:
        return "", 0, []
    sanitized = text
    total_redactions = 0
    triggered: List[str] = []
    for label, pattern, replacement in _REDACTION_PATTERNS:
        sanitized, count = pattern.subn(replacement, sanitized)
        if count > 0:
            total_redactions += count
            triggered.append(f"redacted:{label}")
    return sanitized, total_redactions, triggered


def run_input_guardrails(user_query: str) -> GuardrailResult:
    """Validate, sanitize, and screen user input before RAG or LLM execution."""
    t0 = time.perf_counter()
    raw = (user_query or "").strip()

    if not raw:
        return GuardrailResult(
            allowed=False,
            sanitized_text="",
            blocked_reason="Query cannot be empty.",
            flags=["empty_input"],
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )

    if len(raw) > MAX_QUERY_CHARS:
        return GuardrailResult(
            allowed=False,
            sanitized_text=raw[:MAX_QUERY_CHARS],
            blocked_reason=f"Query exceeds maximum length of {MAX_QUERY_CHARS} characters.",
            flags=["length_exceeded"],
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )

    sanitized, redactions, redaction_flags = redact_secrets_and_pii(raw)

    for label, pat in _INJECTION_PATTERNS:
        if pat.search(sanitized):
            return GuardrailResult(
                allowed=False,
                sanitized_text=sanitized,
                blocked_reason=(
                    "Prompt-injection or system-override attempt blocked by J.A.R.V.I.S. "
                    "Input Guardrail. Please ask a market, technical, or portfolio question."
                ),
                flags=redaction_flags + [f"blocked:{label}"],
                redactions_count=redactions,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )

    for label, pat in _COMPLIANCE_BLOCK_PATTERNS:
        if pat.search(sanitized):
            return GuardrailResult(
                allowed=False,
                sanitized_text=sanitized,
                blocked_reason=(
                    "Request blocked by Market Compliance Guardrail (market manipulation / "
                    "non-public insider activity is prohibited)."
                ),
                flags=redaction_flags + [f"compliance:{label}"],
                redactions_count=redactions,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )

    return GuardrailResult(
        allowed=True,
        sanitized_text=sanitized,
        flags=redaction_flags,
        redactions_count=redactions,
        latency_ms=(time.perf_counter() - t0) * 1000.0,
    )


def run_output_guardrails(
    reply_text: str,
    evidence_chunks: List[Dict[str, Any]],
    enforce_disclaimer: bool = True,
) -> Dict[str, Any]:
    """
    Validate LLM or deterministic output:
      - Redact any accidentally echoed secrets/PII
      - Verify every number against retrieved live evidence chunks
      - Append educational/SEBI risk disclaimer on actionable trade plans
    """
    t0 = time.perf_counter()
    clean_reply, redactions, flags = redact_secrets_and_pii(reply_text or "")

    grounding = verify_grounding(clean_reply, evidence_chunks)
    if not grounding["zero_hallucination_pass"]:
        flags.append("grounding_unverified_numbers")

    has_trade_levels = any(
        k in clean_reply.lower() for k in ("stop loss", "target 1", "entry:", "actionable intraday plan")
    )
    if enforce_disclaimer and has_trade_levels and "sebi" not in clean_reply.lower():
        clean_reply = clean_reply.rstrip() + _DISCLAIMER_NOTE
        flags.append("disclaimer_appended")

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "reply": clean_reply,
        "grounding": grounding,
        "redactions_count": redactions,
        "flags": flags,
        "latency_ms": latency_ms,
        "passed": redactions == 0 and grounding["zero_hallucination_pass"],
    }
