"""
J.A.R.V.I.S. LangChain LCEL Multi-Provider RAG Pipeline
-------------------------------------------------------
Builds a production LangChain Expression Language (LCEL) chain:
  ChatPromptTemplate -> Multi-Provider LLM (with_fallbacks) -> StrOutputParser
with:
  - Callback tracing (provider, model, latency_ms, fallback count)
  - Numerically grounded system prompt bound to retrieved RAG chunks
  - Support for Google Gemini, OpenAI/OpenRouter, Groq, Hugging Face Router, and Ollama
  - Graceful fallback to the Deterministic Grounded Engine when no LLM key is set
    or if output guardrails detect ungrounded numbers.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Tuple

from pydantic import SecretStr
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable

from .guardrails import run_output_guardrails

try:
    from langchain_google_genai import ChatGoogleGenerativeAI
except Exception:  # pragma: no cover
    ChatGoogleGenerativeAI = None  # type: ignore

try:
    from langchain_openai import ChatOpenAI
except Exception:  # pragma: no cover
    ChatOpenAI = None  # type: ignore


_SYSTEM_PROMPT = (
    "You are J.A.R.V.I.S., a quantitative market analyst producing numerically grounded answers.\n"
    "STRICT GUARDRAIL RULES:\n"
    "1. Answer ONLY using facts, tickers, and numbers present in the EVIDENCE below.\n"
    "2. Cite chunk IDs inline like [LIVE-STOCK], [KB-VIDEO-02], [LIVE-SHARKS].\n"
    "3. If a metric is missing from EVIDENCE, state 'Not available in live evidence'. Never invent or extrapolate numbers.\n"
    "4. Keep the response concise, structured with markdown bullets, and strictly factual."
)

_RAG_PROMPT = ChatPromptTemplate.from_messages([
    ("system", _SYSTEM_PROMPT),
    ("human", "EVIDENCE:\n{evidence}\n\nUSER QUESTION: {question}"),
])


class JarvisTraceCallbackHandler(BaseCallbackHandler):
    """Captures LangChain run latency, model errors, and provider metadata."""

    def __init__(self) -> None:
        self.started_at: float = 0.0
        self.latency_ms: float = 0.0
        self.llm_calls: int = 0
        self.errors: List[str] = []

    def on_llm_start(self, serialized: Dict[str, Any], prompts: List[str], **kwargs: Any) -> None:
        self.started_at = time.perf_counter()
        self.llm_calls += 1

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        if self.started_at:
            self.latency_ms = round((time.perf_counter() - self.started_at) * 1000.0, 2)

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        self.errors.append(str(error)[:160])


def _resolve_setting(key: str, default: str = "") -> str:
    # Secret API keys must only be loaded from environment variables; non-secret settings can use DB
    if key.endswith(("_key", "_token", "_secret")):
        return os.environ.get(key.upper(), default)
    try:
        from .connectors import get_setting
        val = get_setting(key, "")
        if val:
            return val
    except Exception:
        pass
    return os.environ.get(key.upper(), default)


def _build_provider_chains() -> List[Tuple[str, str, Runnable]]:
    """Construct configured LangChain LCEL chains in priority order."""
    providers: List[Tuple[str, str, Runnable]] = []
    parser = StrOutputParser()

    gemini_key = _resolve_setting("gemini_api_key")
    if gemini_key and ChatGoogleGenerativeAI is not None:
        gemini_models = [
            _resolve_setting("gemini_model", "gemini-flash-latest"),
            "gemini-flash-lite-latest",
            "gemini-3-flash-preview",
            "gemma-4-31b-it",
        ]
        seen_gm = set()
        for gm in gemini_models:
            if not gm or gm in seen_gm:
                continue
            seen_gm.add(gm)
            llm = ChatGoogleGenerativeAI(
                model=gm,
                google_api_key=gemini_key,
                temperature=0.1,
                max_output_tokens=900,
                timeout=7,
                max_retries=0,
            )
            providers.append(("gemini", gm, _RAG_PROMPT | llm | parser))

    openai_key = _resolve_setting("openai_api_key")
    if openai_key and ChatOpenAI is not None:
        base_url = _resolve_setting("openai_base_url", "https://api.openai.com/v1").rstrip("/")
        model = _resolve_setting("openai_model", "gpt-4o-mini")
        llm_oa = ChatOpenAI(
            model=model,
            api_key=SecretStr(openai_key),
            base_url=base_url,
            temperature=0.1,
            max_completion_tokens=900,
            timeout=8,
            max_retries=0,
        )
        providers.append(("openai", model, _RAG_PROMPT | llm_oa | parser))

    groq_key = _resolve_setting("groq_api_key")
    if groq_key and ChatOpenAI is not None:
        llm_groq = ChatOpenAI(
            model="llama-3.3-70b-versatile",
            api_key=SecretStr(groq_key),
            base_url="https://api.groq.com/openai/v1",
            temperature=0.1,
            max_completion_tokens=900,
            timeout=10,
        )
        providers.append(("groq", "llama-3.3-70b-versatile", _RAG_PROMPT | llm_groq | parser))

    hf_token = _resolve_setting("huggingface_api_token")
    if hf_token and ChatOpenAI is not None:
        hf_model = _resolve_setting("huggingface_model", "Qwen/Qwen2.5-72B-Instruct")
        llm_hf = ChatOpenAI(
            model=hf_model,
            api_key=SecretStr(hf_token),
            base_url="https://router.huggingface.co/v1",
            temperature=0.1,
            max_completion_tokens=900,
            timeout=12,
        )
        providers.append(("huggingface", hf_model, _RAG_PROMPT | llm_hf | parser))

    ollama_url = _resolve_setting("ollama_url").rstrip("/")
    is_vercel = bool(os.environ.get("VERCEL"))
    if ollama_url and ChatOpenAI is not None and not (is_vercel and "localhost" in ollama_url):
        ollama_model = _resolve_setting("ollama_model", "qwen2.5:3b")
        v1_url = ollama_url if ollama_url.endswith("/v1") else f"{ollama_url}/v1"
        llm_ollama = ChatOpenAI(
            model=ollama_model,
            api_key=SecretStr("ollama"),
            base_url=v1_url,
            temperature=0.1,
            max_completion_tokens=900,
            timeout=8,
        )
        providers.append(("ollama", ollama_model, _RAG_PROMPT | llm_ollama | parser))

    return providers


def get_langchain_status() -> Dict[str, Any]:
    """Return active LangChain runtime & configured provider chain metadata."""
    providers = _build_provider_chains()
    return {
        "framework": "langchain-core LCEL",
        "providers_configured": [{"provider": p, "model": m} for p, m, _ in providers],
        "fallback_mode": "Deterministic Numerically Grounded Engine",
        "ready": True,
    }


def run_langchain_rag_synthesis(
    query: str,
    retrieved_chunks: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Execute the LangChain LCEL chain across configured LLM providers with
    automatic fallbacks and strict Output Guardrail verification.
    """
    t0 = time.perf_counter()
    providers = _build_provider_chains()
    if not providers:
        return {
            "ok": False,
            "text": None,
            "provider": "deterministic",
            "model": "live-bound-engine",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "guardrail_rejected": False,
            "errors": [],
        }

    evidence_str = "\n\n".join(
        f"[{c['id']}] {c['title']}: {c['content']}" for c in retrieved_chunks
    )
    primary_name, primary_model, primary_chain = providers[0]
    chain: Runnable = primary_chain
    if len(providers) > 1:
        chain = primary_chain.with_fallbacks([c for _, _, c in providers[1:]])

    tracer = JarvisTraceCallbackHandler()
    try:
        raw_text = chain.invoke(
            {"evidence": evidence_str, "question": query},
            config={"callbacks": [tracer], "run_name": "jarvis_rag_synthesis"},
        )
        raw_text = (raw_text or "").strip()
        if not raw_text:
            return {
                "ok": False,
                "text": None,
                "provider": primary_name,
                "model": primary_model,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "guardrail_rejected": False,
                "errors": tracer.errors + ["empty_llm_output"],
            }

        og = run_output_guardrails(raw_text, retrieved_chunks, enforce_disclaimer=True)
        if not og["grounding"]["zero_hallucination_pass"]:
            return {
                "ok": False,
                "text": None,
                "provider": primary_name,
                "model": primary_model,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "guardrail_rejected": True,
                "grounding": og["grounding"],
                "errors": tracer.errors,
            }

        return {
            "ok": True,
            "text": og["reply"],
            "provider": primary_name,
            "model": primary_model,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "guardrail_rejected": False,
            "grounding": og["grounding"],
            "errors": tracer.errors,
        }
    except Exception as exc:
        return {
            "ok": False,
            "text": None,
            "provider": primary_name,
            "model": primary_model,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "guardrail_rejected": False,
            "errors": tracer.errors + [str(exc)[:160]],
        }
