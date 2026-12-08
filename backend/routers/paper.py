"""Paper Trading Desk & Auto-Bot Router."""

from __future__ import annotations

import asyncio
import csv
import io
import os
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from ..auth import (
    generate_signed_session,
    get_optional_session_id,
    require_admin,
    require_paper_session_or_admin,
)
from ..auto_trader import get_autobot_status, maybe_autobot_tick, run_autobot_cycle, set_autobot_enabled
from ..market_data import fetch_all_quotes, fetch_chart
from ..paper_trader import close_position, get_portfolio, place_order, reset_account
from ..services import resolve_hook

router = APIRouter()


class PaperOrderRequest(BaseModel):
    symbol: str
    side: str
    qty: int
    product: str = "MIS"
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None
    notes: str = ""


class ResetPortfolioRequest(BaseModel):
    capital: float = 10000.0


@router.get("/api/paper/autobot")
async def paper_autobot_status() -> Dict[str, Any]:
    return get_autobot_status()


@router.post("/api/paper/autobot/toggle", dependencies=[Depends(require_admin)])
async def paper_autobot_toggle(enabled: bool = Query(...)) -> Dict[str, Any]:
    return set_autobot_enabled(enabled)


@router.post("/api/paper/autobot/run", dependencies=[Depends(require_admin)])
async def paper_autobot_run(force_scan: bool = Query(True)) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    res = run_autobot_cycle(quotes, force_scan=force_scan)
    live_prices = {s: q["price"] for s, q in quotes.items() if q.get("price")}
    res["portfolio"] = resolve_hook("get_portfolio", get_portfolio)(live_prices)
    return res


@router.get("/api/paper/portfolio")
async def paper_portfolio(
    response: Response,
    session_id: Optional[str] = Depends(get_optional_session_id),
) -> Dict[str, Any]:
    sid = session_id
    if sid is None:
        sid, signed_tok = generate_signed_session()
        response.set_cookie(
            key="jarvis_session",
            value=signed_tok,
            httponly=True,
            samesite="lax",
            secure=bool(os.getenv("VERCEL")),
            max_age=86400 * 7,
        )
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    await asyncio.to_thread(maybe_autobot_tick, quotes, 120.0)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    return resolve_hook("get_portfolio", get_portfolio)(live_prices, session_id=sid)


@router.post("/api/paper/order")
async def paper_place_order(
    req: PaperOrderRequest,
    actor_sid: str = Depends(require_paper_session_or_admin),
) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    live_price = quotes.get(req.symbol, {}).get("price")
    if live_price is None:
        chart = await resolve_hook("fetch_chart", fetch_chart)(req.symbol, interval="5m", force=True)
        live_price = chart["price"]
    try:
        res = place_order(
            symbol=req.symbol,
            side=req.side,
            qty=req.qty,
            live_price=live_price,
            product=req.product,
            stop_loss=req.stop_loss,
            target_price=req.target_price,
            notes=req.notes,
            session_id=actor_sid,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    live_prices[req.symbol] = live_price
    return {"order": res, "portfolio": resolve_hook("get_portfolio", get_portfolio)(live_prices, session_id=actor_sid)}


@router.post("/api/paper/close/{position_id}")
async def paper_close(
    position_id: int,
    actor_sid: str = Depends(require_paper_session_or_admin),
) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    port_fn = resolve_hook("get_portfolio", get_portfolio)
    port = port_fn(live_prices, session_id=actor_sid)
    pos = next((p for p in port["open_positions"] if p["id"] == position_id), None)
    if not pos:
        raise HTTPException(status_code=404, detail="Open position not found")

    sym = pos["symbol"]
    ltp = live_prices.get(sym)
    if ltp is None:
        chart = await resolve_hook("fetch_chart", fetch_chart)(sym, interval="5m", force=True)
        ltp = chart["price"]
    res = close_position(position_id, ltp, "CLOSED", session_id=actor_sid)
    live_prices[sym] = ltp
    return {"closed": res, "portfolio": port_fn(live_prices, session_id=actor_sid)}


@router.post("/api/paper/reset", dependencies=[Depends(require_admin)])
async def paper_reset(
    req: ResetPortfolioRequest,
    session_id: Optional[str] = Depends(get_optional_session_id),
) -> Dict[str, Any]:
    return reset_account(req.capital, session_id=session_id or "default")


@router.get("/api/paper/export.csv")
async def export_paper_csv(session_id: Optional[str] = Depends(get_optional_session_id)) -> Response:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    live_prices = {sym: q["price"] for sym, q in quotes.items()}
    port = resolve_hook("get_portfolio", get_portfolio)(live_prices, session_id=session_id or "default")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Symbol", "Side", "Product", "Qty", "Entry", "Exit/LTP", "SL", "Target", "Status", "PnL", "Opened At", "Closed At", "Notes"])
    for p in port["open_positions"] + port["closed_trades"]:
        writer.writerow([
            p["id"], p["symbol"], p["side"], p["product"], p["qty"],
            p["entry_price"], p.get("exit_price") or p.get("ltp"),
            p.get("stop_loss"), p.get("target_price"), p["status"],
            p.get("unrealized_pnl") if p["status"] == "OPEN" else p.get("realized_pnl"),
            p["opened_at"], p.get("closed_at") or "", p.get("notes") or "",
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=jarvis_trade_journal.csv"},
    )
