"""Market Overview, Sectors, Scanner, Stock Analysis, Backtest, Screener, Heatmaps & WS Router."""

from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect

from ..backtest import run_vectorized_backtest
from ..connectors import fetch_fear_greed_sync
from ..db import get_recent_prediction_calibration
from ..early_warning import compute_early_warning
from ..market_data import (
    fetch_52w_and_opportunities,
    fetch_all_quotes,
    fetch_chart,
    fetch_live_news,
    fetch_macro_political_news,
    get_nse_market_status,
    search_symbols,
)
from ..paper_trader import get_portfolio
from ..predictor import run_ml_prediction
from ..screener_tools import compute_trading_tools, fetch_screener
from ..sectors import BENCHMARK_INDICES, CORE_SECTOR_IDS, SECTORS
from ..services import (
    build_gold_live,
    build_market_overview_data,
    build_scanner_rows,
    build_sectors_summary,
    build_silver_live,
    build_stock_analysis_data,
    build_us_indices,
    resolve_hook,
)
from ..sharks_intel import fetch_sharks_intel
from ..technicals import compute_technicals
from ..tradingview_fiscal import build_fiscal_scorecard, fetch_tradingview_technicals_sync

router = APIRouter()

_SYMBOL_RE = re.compile(r"^[A-Za-z0-9^.=_-]{1,24}$")


def _validate_symbol(symbol: str) -> str:
    cleaned = symbol.strip()
    if not _SYMBOL_RE.match(cleaned):
        raise HTTPException(status_code=400, detail="Invalid symbol format")
    return cleaned


@router.get("/api/market/overview")
async def market_overview(force: bool = False) -> Dict[str, Any]:
    return await build_market_overview_data(force=force)


@router.get("/api/sectors")
async def get_sectors(force: bool = False) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=force)
    return {"market": resolve_hook("get_nse_market_status", get_nse_market_status)(), "sectors": build_sectors_summary(quotes)}


@router.get("/api/scanner")
async def get_scanner(
    filter_type: str = Query("all", alias="filter"),
    sector_id: Optional[str] = None,
    min_chg: Optional[float] = None,
    min_range: Optional[float] = None,
    bias: Optional[str] = None,
    force: bool = False,
) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=force)
    sectors_out = build_sectors_summary(quotes)
    rows = build_scanner_rows(quotes, sectors_out)

    if sector_id:
        rows = [r for r in rows if r["sector_id"] == sector_id]
    if min_chg is not None:
        rows = [r for r in rows if abs(r["pct_change"]) >= min_chg]
    if min_range is not None:
        rows = [r for r in rows if r["intraday_range_pct"] >= min_range]
    if bias and bias.upper() in ("BULLISH", "BEARISH"):
        rows = [r for r in rows if r["bias"] == bias.upper()]

    if filter_type == "heavyweights":
        core_hw_syms = {
            st["symbol"]
            for sec in SECTORS
            if sec["id"] in CORE_SECTOR_IDS
            for st in sec["stocks"][:3]
        }
        rows = [r for r in rows if r["symbol"] in core_hw_syms]
    elif filter_type == "gainers":
        rows = sorted([r for r in rows if r["pct_change"] > 0], key=lambda x: x["pct_change"], reverse=True)
    elif filter_type == "losers":
        rows = sorted([r for r in rows if r["pct_change"] < 0], key=lambda x: x["pct_change"])
    elif filter_type == "volatility":
        rows = sorted([r for r in rows if r["intraday_range_pct"] >= 1.5], key=lambda x: x["intraday_range_pct"], reverse=True)
    elif filter_type == "open_eq":
        rows = [r for r in rows if r["open_eq_low"] or r["open_eq_high"]]
    elif filter_type == "nifty50":
        rows = [r for r in rows if r["nifty50"]]

    return {"market": resolve_hook("get_nse_market_status", get_nse_market_status)(), "count": len(rows), "items": rows[:60]}


@router.get("/api/scanner/opportunities")
async def scanner_opportunities(force: bool = False) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=force)
    return await fetch_52w_and_opportunities(quotes)


@router.get("/api/stock/{symbol}")
async def get_stock_analysis(symbol: str, interval: str = "5m", force: bool = False) -> Dict[str, Any]:
    sym = _validate_symbol(symbol)
    try:
        return await build_stock_analysis_data(symbol=sym, interval=interval, force=force)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/predictions/{symbol}/history")
async def prediction_history(
    symbol: str,
    limit: int = Query(default=20, ge=1, le=200),
) -> Dict[str, Any]:
    sym = _validate_symbol(symbol)
    return {"symbol": sym, "calibration": get_recent_prediction_calibration(sym, limit=limit)}


@router.get("/api/backtest/{symbol}")
async def get_backtest_report(
    symbol: str,
    days: int = Query(default=30, ge=5, le=180),
    initial_capital: float = Query(default=100000.0, ge=10000.0, le=10_000_000.0),
) -> Dict[str, Any]:
    sym = _validate_symbol(symbol)
    try:
        chart_data = await resolve_hook("fetch_chart", fetch_chart)(sym, interval="15m", force=False)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    tech = compute_technicals(chart_data["df"], interval="15m")
    bt = run_vectorized_backtest(
        tech["df"],
        symbol=sym,
        days=days,
        initial_capital=initial_capital,
    )
    ml = run_ml_prediction(tech["df"], interval="15m", steps_ahead=12, symbol=sym, canonical_df=tech["df"])
    bt["validation"] = ml.get("validation")
    return bt


@router.get("/api/search")
async def search(q: str = Query(..., min_length=1)) -> Dict[str, Any]:
    return {"query": q, "results": await search_symbols(q)}


@router.get("/api/news/macro")
async def macro_political_news(symbol: str = "^NSEI") -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    return await fetch_macro_political_news(symbol=symbol, quotes=quotes)


@router.get("/api/news/{symbol}")
async def stock_news(symbol: str) -> Dict[str, Any]:
    sym = _validate_symbol(symbol)
    return {"symbol": sym, "items": await fetch_live_news(sym)}


@router.get("/api/market/early-warning")
async def market_early_warning() -> Dict[str, Any]:
    quotes, fg = await asyncio.gather(
        resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False),
        asyncio.to_thread(fetch_fear_greed_sync),
    )
    macro = await fetch_macro_political_news(symbol="^NSEI", quotes=quotes)
    return compute_early_warning(quotes=quotes, fear_greed=fg, news_items=macro.get("items", []))


@router.get("/api/screener/{symbol}")
async def get_screener_data(symbol: str, capital: float = Query(default=10000.0, ge=1000.0, le=100_000_000.0)) -> Dict[str, Any]:
    from ..indian_feeds import fetch_tickertape_stock_sync

    sym = _validate_symbol(symbol)
    screener_task = fetch_screener(sym)
    tt_task = asyncio.to_thread(fetch_tickertape_stock_sync, sym)
    tv_task = asyncio.to_thread(fetch_tradingview_technicals_sync, sym, None)
    quotes_task = resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    screener, tickertape, tv_ta, quotes = await asyncio.gather(screener_task, tt_task, tv_task, quotes_task)
    fiscal_scorecard = build_fiscal_scorecard(sym, tv_data=tv_ta, screener_data=screener)
    q = quotes.get(sym)
    tools = (
        compute_trading_tools(price=q["price"], day_high=q["day_high"], day_low=q["day_low"], capital=capital)
        if q
        else None
    )
    return {
        "screener": screener,
        "tickertape": tickertape,
        "tradingview_ta": tv_ta,
        "fiscal_scorecard": fiscal_scorecard,
        "tools": tools,
    }


@router.get("/api/sharks")
async def get_sharks(force: bool = False) -> Dict[str, Any]:
    return await fetch_sharks_intel(force=force)


@router.get("/api/heatmaps")
async def get_heatmaps(force: bool = False) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=force)
    sectors_out = build_sectors_summary(quotes)
    scanner_rows = build_scanner_rows(quotes, sectors_out)
    sectors_by_weight = sorted(sectors_out, key=lambda x: x["nifty50_weight"], reverse=True)

    treemap_list = []
    heavyweights_map = []
    for s in sectors_by_weight:
        stocks_by_share = sorted(s["stocks"], key=lambda x: x.get("sector_share", 0.0), reverse=True)
        mapped_stocks = []
        for idx, st in enumerate(stocks_by_share, start=1):
            eff_w = round((s["nifty50_weight"] * float(st["sector_share"])) / 100.0, 2)
            imp = round((eff_w * float(st["pct_change"])) / 100.0, 4)
            item = {
                "symbol": st["symbol"],
                "short": st["symbol"].replace(".NS", ""),
                "name": st["name"],
                "price": st["price"],
                "pct_change": st["pct_change"],
                "sector_share": st["sector_share"],
                "nifty_effective_weight": eff_w,
                "nifty_impact_pct": imp,
                "heavyweight_rank": idx,
                "is_top3": idx <= 3,
                "intraday_range_pct": st["intraday_range_pct"],
                "nifty50": st["nifty50"],
            }
            mapped_stocks.append(item)
            if s["id"] in CORE_SECTOR_IDS and idx <= 3:
                heavyweights_map.append({**item, "sector_name": s["name"], "sector_weight": s["nifty50_weight"]})

        treemap_list.append({
            "id": s["id"],
            "name": s["name"],
            "is_core_sector": s["id"] in CORE_SECTOR_IDS,
            "nifty50_weight": s["nifty50_weight"],
            "equal_weight": s["equal_weight"],
            "weighted_pct_change": s["weighted_pct_change"],
            "nifty_contribution_pct": s["nifty_contribution_pct"],
            "stocks": mapped_stocks,
        })

    heavyweights_map.sort(key=lambda x: x["nifty_effective_weight"], reverse=True)
    return {
        "market": resolve_hook("get_nse_market_status", get_nse_market_status)(),
        "treemap": treemap_list,
        "video_heavyweights": heavyweights_map,
        "scatter_points": [
            {
                "symbol": r["symbol"],
                "short": r["symbol"].replace(".NS", ""),
                "sector_name": r["sector_name"],
                "pct_change": r["pct_change"],
                "volatility": r["intraday_range_pct"],
                "score": r["score"],
                "price": r["price"],
            }
            for r in scanner_rows[:65]
        ],
    }


@router.websocket("/ws/live/{symbol}")
async def websocket_live(websocket: WebSocket, symbol: str, interval: str = "5m") -> None:
    await websocket.accept()
    try:
        while True:
            market = resolve_hook("get_nse_market_status", get_nse_market_status)()
            try:
                chart_fn = resolve_hook("fetch_chart", fetch_chart)
                quotes_fn = resolve_hook("fetch_all_quotes", fetch_all_quotes)
                chart_data, quotes = await asyncio.gather(
                    chart_fn(symbol, interval=interval, force=market["is_open"]),
                    quotes_fn(force=market["is_open"]),
                )
                live_prices = {s: q["price"] for s, q in quotes.items()}
                live_prices[symbol] = chart_data["price"]
                portfolio = resolve_hook("get_portfolio", get_portfolio)(live_prices)

                df = chart_data["df"]
                last_row = df.iloc[-1]
                benchmarks = [
                    {**quotes[b["symbol"]], "short": b["short"]}
                    for b in BENCHMARK_INDICES
                    if b["symbol"] in quotes
                ]
                await websocket.send_json({
                    "type": "tick",
                    "market": market,
                    "symbol": symbol,
                    "price": chart_data["price"],
                    "change": chart_data["change"],
                    "pct_change": chart_data["pct_change"],
                    "last_trade_ist": chart_data["last_trade_ist"],
                    "latest_candle": {
                        "time": int(last_row["time"]),
                        "open": round(float(last_row["open"]), 2),
                        "high": round(float(last_row["high"]), 2),
                        "low": round(float(last_row["low"]), 2),
                        "close": round(float(last_row["close"]), 2),
                    },
                    "benchmarks": benchmarks,
                    "us_indices": resolve_hook("_build_us_indices", build_us_indices)(quotes),
                    "gold_live": resolve_hook("_build_gold_live", build_gold_live)(quotes),
                    "silver_live": resolve_hook("_build_silver_live", build_silver_live)(quotes),
                    "portfolio": portfolio,
                })
            except WebSocketDisconnect:
                return
            except Exception as exc:
                try:
                    await websocket.send_json({"type": "error", "detail": str(exc)})
                except (WebSocketDisconnect, RuntimeError):
                    return

            await asyncio.sleep(4.0 if market["is_open"] else 15.0)
    except WebSocketDisconnect:
        return
