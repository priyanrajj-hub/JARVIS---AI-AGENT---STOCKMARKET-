"""TradingView Webhook Receiver Router."""

from __future__ import annotations

import os
import secrets
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from ..connectors import log_webhook_event
from ..market_data import fetch_all_quotes
from ..paper_trader import place_order
from ..sectors import GLOBAL_WATCHLIST, SYMBOL_LOOKUP, US_SCREENER_SYMBOLS
from ..services import resolve_hook
from ..us_universe import US_SYMBOL_LOOKUP

_GLOBAL_SYMBOLS = set(US_SCREENER_SYMBOLS) | set(US_SYMBOL_LOOKUP.keys()) | {g["symbol"] for g in GLOBAL_WATCHLIST} | {"BTC-USD", "ETH-USD", "SOL-USD", "GC=F", "SI=F", "CL=F", "BZ=F"}

router = APIRouter()


class TradingViewWebhookRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=24, pattern=r"^[A-Za-z0-9^.=_-]{1,24}$")
    action: str = Field(..., min_length=1, max_length=16)
    price: Optional[float] = Field(default=None, gt=0, le=10_000_000)
    qty: int = Field(default=2, ge=1, le=1000)
    secret: Optional[str] = Field(default=None, max_length=256)
    auto_execute_paper: bool = False
    strategy: str = Field(default="TradingView Alert", max_length=100)

    @field_validator("action")
    @classmethod
    def _validate_action(cls, v: str) -> str:
        norm = v.strip().upper()
        if norm not in {"BUY", "SELL", "LONG", "SHORT"}:
            raise ValueError("action must be one of BUY, SELL, LONG, SHORT")
        return norm


@router.post("/api/webhook/tradingview")
async def tradingview_webhook(request: Request, req: TradingViewWebhookRequest) -> Dict[str, Any]:
    raw_body = await request.body()
    if len(raw_body) > 16384:
        raise HTTPException(status_code=413, detail="Webhook payload exceeds 16KB limit")

    expected = os.getenv("TRADINGVIEW_SECRET", "")
    if not expected:
        raise HTTPException(status_code=503, detail="TradingView webhook secret is not configured")
    if not req.secret or not secrets.compare_digest(req.secret, expected):
        raise HTTPException(status_code=403, detail="Invalid TradingView webhook secret")

    sym = req.symbol.upper().strip()
    if (
        not sym.endswith((".NS", ".BO"))
        and not sym.startswith("^")
        and "=" not in sym
        and "-" not in sym
        and sym not in SYMBOL_LOOKUP
        and sym not in _GLOBAL_SYMBOLS
    ):
        sym = f"{sym}.NS"

    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    live_price = quotes.get(sym, {}).get("price") or req.price
    executed = False

    if req.auto_execute_paper and live_price:
        side = "LONG" if req.action.upper() in ("BUY", "LONG") else "SHORT"
        place_order(
            symbol=sym,
            side=side,
            qty=max(1, req.qty),
            live_price=float(live_price),
            product="MIS",
            notes=f"Webhook: {req.strategy}",
        )
        executed = True

    event_id = log_webhook_event(
        source="TradingView",
        symbol=sym,
        action=req.action.upper(),
        price=float(live_price) if live_price else None,
        payload=req.model_dump(exclude={"secret"}),
        executed=executed,
    )
    return {"status": "received", "event_id": event_id, "symbol": sym, "live_price": live_price, "executed_paper": executed}
