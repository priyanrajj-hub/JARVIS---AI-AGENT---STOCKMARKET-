"""J.A.R.V.I.S. Hybrid RAG Co-Pilot Chat Router."""

from __future__ import annotations

import asyncio
from typing import Any, Dict

from fastapi import APIRouter
from pydantic import BaseModel

from ..auto_trader import get_autobot_status
from ..jarvis_agent import answer_jarvis_query
from ..market_data import fetch_all_quotes
from ..paper_trader import get_portfolio
from ..services import (
    build_market_overview_data,
    build_scanner_rows,
    build_sectors_summary,
    build_stock_analysis_data,
    resolve_hook,
)
from ..sharks_intel import fetch_sharks_intel
from ..telemetry import METRICS

router = APIRouter()


class JarvisChatRequest(BaseModel):
    message: str
    active_symbol: str = "RELIANCE.NS"


@router.post("/api/jarvis/chat")
async def jarvis_chat(req: JarvisChatRequest) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    overview, sharks_data = await asyncio.gather(
        build_market_overview_data(force=False),
        fetch_sharks_intel(force=False),
    )
    sectors_out = build_sectors_summary(quotes)
    scanner_rows = build_scanner_rows(quotes, sectors_out)
    portfolio_data = resolve_hook("get_portfolio", get_portfolio)(live_prices)

    res = await answer_jarvis_query(
        message=req.message,
        active_symbol=req.active_symbol,
        market_overview=overview,
        sectors_data=sectors_out,
        scanner_data=scanner_rows,
        stock_detail_fn=build_stock_analysis_data,
        portfolio_data=portfolio_data,
        sharks_data=sharks_data,
        quotes=quotes,
        autobot_status=get_autobot_status(),
    )
    METRICS["chat_total"] += 1
    if not res.get("guardrails", {}).get("input", {}).get("allowed", True):
        METRICS["guardrail_blocks_total"] += 1
    if res.get("langchain", {}).get("provider") not in (None, "deterministic", "blocked"):
        METRICS["langchain_llm_total"] += 1
    return res
