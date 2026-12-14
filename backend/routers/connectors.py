"""Connectors, Non-Secret Configuration, Delta Live & Outbound Alert Router."""

from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import require_admin
from ..connectors import dispatch_alert_webhook, fetch_delta_live_sync, get_connectors_overview, set_setting

router = APIRouter()


class ConnectorSettingsRequest(BaseModel):
    """Non-secret connector configuration only; API keys/tokens MUST come from env vars."""
    openai_base_url: Optional[str] = Field(default=None, max_length=256)
    alert_webhook_url: Optional[str] = Field(default=None, max_length=1024)
    telegram_chat_id: Optional[str] = Field(default=None, max_length=64)
    dhan_client_id: Optional[str] = Field(default=None, max_length=64)
    ollama_url: Optional[str] = Field(default=None, max_length=256)
    ollama_model: Optional[str] = Field(default=None, max_length=128)
    fyers_app_id: Optional[str] = Field(default=None, max_length=64)
    broker_mode: Optional[str] = Field(default=None, max_length=32)


class BroadcastSignalRequest(BaseModel):
    symbol: str = Field(..., max_length=24)
    action: str = Field(..., max_length=16)
    entry: float = Field(..., gt=0)
    stop_loss: float = Field(..., gt=0)
    target_1: float = Field(..., gt=0)
    target_2: float = Field(..., gt=0)
    conviction: float = Field(..., ge=0, le=100)


@router.get("/api/connectors")
async def connectors_overview() -> Dict[str, Any]:
    return await asyncio.to_thread(get_connectors_overview)


@router.get("/api/delta/live")
async def delta_live_feed() -> Dict[str, Any]:
    instruments = await asyncio.to_thread(fetch_delta_live_sync)
    status = "LIVE" if instruments else "UNAVAILABLE"
    return {
        "status": status,
        "count": len(instruments),
        "instruments": instruments,
        "source": "Delta Exchange India Public API (api.india.delta.exchange)",
        "note": "Configure DELTA_API_KEY & DELTA_API_SECRET env vars to enable account features.",
    }


@router.post("/api/connectors/settings", dependencies=[Depends(require_admin)])
async def update_connector_settings(req: ConnectorSettingsRequest) -> Dict[str, Any]:
    fields = [
        "openai_base_url",
        "alert_webhook_url",
        "telegram_chat_id",
        "dhan_client_id",
        "ollama_url",
        "ollama_model",
        "fyers_app_id",
        "broker_mode",
    ]
    try:
        for f in fields:
            val = getattr(req, f)
            if val is not None:
                set_setting(f, val.strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_connectors_overview()


@router.post("/api/connectors/test-alert", dependencies=[Depends(require_admin)])
async def test_alert_webhook() -> Dict[str, Any]:
    try:
        return dispatch_alert_webhook(
            "J.A.R.V.I.S. Live Alert Connected",
            "Live trading & AI predictor webhook/Telegram dispatch verified.",
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/connectors/broadcast-signal", dependencies=[Depends(require_admin)])
async def broadcast_signal(req: BroadcastSignalRequest) -> Dict[str, Any]:
    try:
        msg = (
            f"Signal: {req.action} (Score {req.conviction})\n"
            f"Entry: {req.entry} | Stop Loss: {req.stop_loss}\n"
            f"Target 1: {req.target_1} | Target 2: {req.target_2}"
        )
        return dispatch_alert_webhook(f"J.A.R.V.I.S. Setup — {req.symbol}", msg)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
