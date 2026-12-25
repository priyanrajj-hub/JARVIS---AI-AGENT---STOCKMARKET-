"""Stock Price Alerts CRUD, Browser Sync & Live Evaluator Router."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from ..alerts_manager import (
    VALID_CONDITIONS,
    create_alert,
    delete_alert,
    evaluate_alerts,
    list_alerts,
    sync_alerts_from_client,
    update_alert_status,
)
from ..market_data import fetch_all_quotes, fetch_quotes_for_symbols
from ..services import resolve_hook

router = APIRouter()

_SYMBOL_RE = re.compile(r"^[A-Za-z0-9^.=_-]{1,24}$")


class PriceAlertCreateRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=24, pattern=r"^[A-Za-z0-9^.=_-]{1,24}$")
    condition: str = Field(..., min_length=1, max_length=16)
    target_price: Optional[float] = Field(default=None, gt=0, le=10_000_000)
    pct_threshold: Optional[float] = Field(default=None, gt=0, le=500)
    baseline_price: Optional[float] = Field(default=None, gt=0, le=10_000_000)
    note: str = Field(default="", max_length=240)
    notify_webhook: bool = False
    notify_browser: bool = True
    repeat_mode: bool = False
    name: str = Field(default="", max_length=80)
    currency: str = Field(default="", max_length=8)

    @field_validator("condition")
    @classmethod
    def _validate_condition(cls, v: str) -> str:
        norm = v.strip().upper()
        if norm not in VALID_CONDITIONS:
            raise ValueError(f"condition must be one of {sorted(VALID_CONDITIONS)}")
        return norm


class PriceAlertStatusRequest(BaseModel):
    status: str = Field(..., min_length=1, max_length=16)


class PriceAlertSyncRequest(BaseModel):
    alerts: List[Dict[str, Any]] = Field(default_factory=list, max_length=60)


@router.get("/api/alerts")
async def api_list_alerts() -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    alerts = list_alerts(quotes)
    missing = [a["symbol"] for a in alerts if a["symbol"] not in quotes and _SYMBOL_RE.match(a["symbol"])]
    if missing:
        extra = await fetch_quotes_for_symbols(missing)
        quotes = {**quotes, **extra}
        alerts = list_alerts(quotes)
    return {"count": len(alerts), "alerts": alerts}


@router.post("/api/alerts")
async def api_create_alert(req: PriceAlertCreateRequest) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    sym_up = req.symbol.upper().strip()
    baseline = req.baseline_price
    if baseline is None:
        q = quotes.get(sym_up)
        if not q:
            extra = await fetch_quotes_for_symbols([sym_up])
            q = extra.get(sym_up)
        baseline = float(q["price"]) if q and q.get("price") else None
    try:
        alert = create_alert(
            symbol=sym_up,
            condition=req.condition,
            target_price=req.target_price,
            pct_threshold=req.pct_threshold,
            baseline_price=baseline,
            note=req.note,
            notify_webhook=req.notify_webhook,
            notify_browser=req.notify_browser,
            repeat_mode=req.repeat_mode,
            name=req.name,
            currency=req.currency,
        )
        return {"alert": alert, "alerts": list_alerts(quotes)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/api/alerts/{alert_id}")
async def api_update_alert(alert_id: int, req: PriceAlertStatusRequest) -> Dict[str, Any]:
    try:
        updated = update_alert_status(alert_id, req.status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Alert not found")
    return {"alert": updated}


@router.delete("/api/alerts/{alert_id}")
async def api_delete_alert(alert_id: int) -> Dict[str, Any]:
    if not delete_alert(alert_id):
        raise HTTPException(status_code=404, detail="Alert not found")
    return {"deleted": True, "id": alert_id}


@router.post("/api/alerts/check")
async def api_check_alerts() -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    alerts = list_alerts()
    missing = [a["symbol"] for a in alerts if a["status"] == "ACTIVE" and a["symbol"] not in quotes and _SYMBOL_RE.match(a["symbol"])]
    if missing:
        extra = await fetch_quotes_for_symbols(missing)
        quotes = {**quotes, **extra}
    return evaluate_alerts(quotes)


@router.post("/api/alerts/sync")
async def api_sync_alerts(req: PriceAlertSyncRequest) -> Dict[str, Any]:
    synced = sync_alerts_from_client(req.alerts)
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    missing = [a["symbol"] for a in synced if a["symbol"] not in quotes and _SYMBOL_RE.match(a["symbol"])]
    if missing:
        extra = await fetch_quotes_for_symbols(missing)
        quotes = {**quotes, **extra}
    return {"count": len(synced), "alerts": list_alerts(quotes)}
