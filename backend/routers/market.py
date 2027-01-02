"""Market Overview, Sectors, Scanner, Stock Analysis, Backtest, Screener, Heatmaps & WS Router."""

from __future__ import annotations

import asyncio
import os
import re
import secrets
from typing import Any, Dict, Optional

from fastapi import APIRouter, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect

from ..accumulation_radar import build_accumulation_radar
from ..automl_arena import get_automl_status, run_automl_tournament
from ..backtest import run_vectorized_backtest
from ..bounce_ai import build_circuit_bounce_ai
from ..fast_kernel import get_kernel_status, self_benchmark
from ..connectors import fetch_fear_greed_sync
from ..db import get_recent_prediction_calibration
from ..early_warning import compute_early_warning
from ..indian_feeds import (
    fetch_tickertape_mmi_sync,
    fetch_tickertape_screener_sync,
    fetch_tickertape_stock_sync,
)
from ..market_analyzer import build_complete_market_analysis
from ..market_data import (
    fetch_52w_and_opportunities,
    fetch_all_quotes,
    fetch_chart,
    fetch_live_news,
    fetch_macro_political_news,
    get_nse_market_status,
    get_us_market_status,
    search_symbols,
)
from ..paper_trader import get_portfolio
from ..predictor import run_ml_prediction
from ..screener_engine import fetch_stock_fundamentals, run_full_screener
from ..screener_tools import compute_trading_tools, fetch_screener
from ..sectors import BENCHMARK_INDICES, CORE_SECTOR_IDS, SECTORS
from ..us_feeds import (
    build_us_heatmaps_summary,
    build_us_heavyweights_summary,
    build_us_sectors_summary,
    fetch_us_screener_table_sync,
    fetch_us_stock_intel_sync,
    is_us_equity,
)
from ..us_universe import ALL_US_SYMBOLS, US_SECTORS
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
from ..world_indices import build_world_indices_summary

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


@router.get("/api/market/world-indices")
async def market_world_indices(
    region: Optional[str] = Query(default=None),
    force: bool = False,
) -> Dict[str, Any]:
    """Global country indices, index funds/ETFs, and NSE/BSE/S&P/NASDAQ/DOW company counts."""
    return await asyncio.to_thread(build_world_indices_summary, force, region)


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
    res = await run_full_screener(region="ALL", quotes_map=quotes, force=force)
    if res.get("items"):
        return res
    return await fetch_52w_and_opportunities(quotes)


@router.get("/api/screener/accumulation")
async def screener_accumulation(force: bool = False) -> Dict[str, Any]:
    """52-Week Low Accumulation (IN + US + ETFs) & 2-5D Capitulation Bounce Radar."""
    return await build_accumulation_radar(force=force)


@router.get("/api/ai/circuit-bounce")
async def ai_circuit_bounce(force: bool = False) -> Dict[str, Any]:
    """Trained 5D Washout Reversal AI with live NSE quote, filings, Screener ratios & 21D news."""
    return await build_circuit_bounce_ai(force=force)


@router.get("/api/ai/kernel-status")
async def ai_kernel_status() -> Dict[str, Any]:
    """Native Rust/C ABI accelerator status and live micro-benchmark."""
    return {**get_kernel_status(), "benchmark": self_benchmark(252)}


@router.get("/api/ai/automl/status")
async def ai_automl_status() -> Dict[str, Any]:
    """Persisted AutoML Algorithm Arena leaderboard, active Champion, history & daily scheduler status."""
    return get_automl_status()


@router.post("/api/ai/automl/run")
async def ai_automl_run(
    request: Request,
    force: bool = True,
    max_symbols: int = Query(default=110, ge=25, le=160),
    x_admin_token: str = Header(default=""),
) -> Dict[str, Any]:
    """Trigger a live 9-algorithm + Top-3 Ensemble AutoML tournament.
    Open on local loopback when not running on Vercel; requires `X-Admin-Token` remotely.
    """
    expected_admin = os.getenv("ADMIN_TOKEN", "")
    client_host = (request.client.host if request.client else "").strip()
    is_local = (not os.getenv("VERCEL")) and client_host in ("127.0.0.1", "::1", "localhost")
    token_ok = bool(expected_admin and x_admin_token and secrets.compare_digest(x_admin_token, expected_admin))
    if not (is_local or token_ok):
        raise HTTPException(status_code=401, detail="Unauthorized: provide X-Admin-Token to trigger remote retraining")
    try:
        return await run_automl_tournament(max_symbols=max_symbols, force=force, trigger="ui_manual")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"AutoML tournament failed: {exc}") from exc


@router.get("/api/us/stocks")
async def get_us_stocks(
    sector: Optional[str] = None,
    q: Optional[str] = None,
    tag: Optional[str] = None,
    max_pe: Optional[float] = None,
    sort_by: str = "score",
    force: bool = False,
) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    data = await run_full_screener(region="US", quotes_map=quotes, force=force)
    items = list(data["items"])
    if sector and sector.upper() != "ALL":
        items = [x for x in items if x["sector"].lower() == sector.lower()]
    if tag and tag.upper() != "ALL":
        items = [x for x in items if tag.upper() in (x.get("tags") or [])]
    if max_pe is not None:
        items = [x for x in items if x.get("trailing_pe") is not None and 0 < x["trailing_pe"] <= max_pe]
    if q:
        ql = q.strip().lower()
        items = [x for x in items if ql in x["symbol"].lower() or ql in x["name"].lower() or ql in x["sector"].lower()]
    sort_key_map = {
        "score": lambda x: x["score"],
        "pe_low": lambda x: -(x["trailing_pe"] if x["trailing_pe"] and x["trailing_pe"] > 0 else 9999),
        "fwd_pe_low": lambda x: -(x["forward_pe"] if x["forward_pe"] and x["forward_pe"] > 0 else 9999),
        "pct_change": lambda x: x["pct_change"],
        "low52": lambda x: -x["pct_from_52w_low"],
        "rvol": lambda x: x["rvol"] or 0.0,
        "mcap": lambda x: x["market_cap"] or 0.0,
    }
    items.sort(key=sort_key_map.get(sort_by, sort_key_map["score"]), reverse=True)
    return {
        "region": "US",
        "us_market": get_us_market_status(),
        "total_catalog": len(ALL_US_SYMBOLS),
        "count": len(items),
        "sectors": US_SECTORS,
        "summary": data["summary"],
        "top_picks": data["top_picks"],
        "items": items,
    }


@router.get("/api/screener/full")
async def get_full_pe_screener(
    region: str = Query("ALL"),
    sector: Optional[str] = None,
    category: Optional[str] = None,
    max_pe: Optional[float] = None,
    min_pe: Optional[float] = None,
    max_fwd_pe: Optional[float] = None,
    min_score: Optional[float] = None,
    max_pct_from_low: Optional[float] = None,
    min_rvol: Optional[float] = None,
    q: Optional[str] = None,
    sort_by: str = Query("score"),
    limit: int = Query(150, ge=10, le=500),
    force: bool = False,
) -> Dict[str, Any]:
    quotes = await resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    data = await run_full_screener(region=region, quotes_map=quotes, force=force)
    items = list(data["items"])
    if sector and sector.upper() != "ALL":
        items = [x for x in items if x["sector"].lower() == sector.lower()]
    if category and category.upper() != "ALL":
        cat_up = category.upper()
        items = [x for x in items if cat_up in (x.get("tags") or [])]
    if max_pe is not None:
        items = [x for x in items if x.get("trailing_pe") is not None and 0 < x["trailing_pe"] <= max_pe]
    if min_pe is not None:
        items = [x for x in items if x.get("trailing_pe") is not None and x["trailing_pe"] >= min_pe]
    if max_fwd_pe is not None:
        items = [x for x in items if x.get("forward_pe") is not None and 0 < x["forward_pe"] <= max_fwd_pe]
    if min_score is not None:
        items = [x for x in items if x["score"] >= min_score]
    if max_pct_from_low is not None:
        items = [x for x in items if x["pct_from_52w_low"] <= max_pct_from_low]
    if min_rvol is not None:
        items = [x for x in items if (x.get("rvol") or 0.0) >= min_rvol]
    if q:
        ql = q.strip().lower()
        items = [x for x in items if ql in x["symbol"].lower() or ql in x["name"].lower() or ql in x["sector"].lower()]

    sort_key_map = {
        "score": lambda x: x["score"],
        "pe_low": lambda x: -(x["trailing_pe"] if x["trailing_pe"] and x["trailing_pe"] > 0 else 9999),
        "fwd_pe_low": lambda x: -(x["forward_pe"] if x["forward_pe"] and x["forward_pe"] > 0 else 9999),
        "pe_compression": lambda x: x["pe_compression_pct"] if x["pe_compression_pct"] is not None else -999,
        "momentum": lambda x: x["pct_change"],
        "low52": lambda x: -x["pct_from_52w_low"],
        "rvol": lambda x: x["rvol"] or 0.0,
        "mcap": lambda x: x["market_cap"] or 0.0,
    }
    items.sort(key=sort_key_map.get(sort_by, sort_key_map["score"]), reverse=True)
    return {
        "region": data["region"],
        "universe_counts": data["universe_counts"],
        "summary": data["summary"],
        "top_picks": data["top_picks"],
        "sectors": data["sectors"],
        "filtered_count": len(items),
        "count": data["count"],
        "items": items[:limit],
    }


@router.get("/api/fundamentals/{symbol}")
async def get_symbol_fundamentals(symbol: str, force: bool = False) -> Dict[str, Any]:
    sym = _validate_symbol(symbol)
    return await fetch_stock_fundamentals(sym, force=force)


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
    quotes, fg, mmi = await asyncio.gather(
        resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False),
        asyncio.to_thread(fetch_fear_greed_sync),
        asyncio.to_thread(fetch_tickertape_mmi_sync),
    )
    macro = await fetch_macro_political_news(symbol="^NSEI", quotes=quotes)
    res = compute_early_warning(quotes=quotes, fear_greed=fg, news_items=macro.get("items", []))
    res["tickertape_mmi"] = mmi
    return res


@router.get("/api/tickertape/mmi")
async def get_tickertape_mmi() -> Dict[str, Any]:
    """Live Tickertape India Market Mood Index (MMI) with FII, VIX, Skew, TRIN & Momentum."""
    return await asyncio.to_thread(fetch_tickertape_mmi_sync)


@router.get("/api/tickertape/stock/{symbol}")
async def get_tickertape_stock(symbol: str) -> Dict[str, Any]:
    """Live Tickertape stock ratios vs industry P/E, 6Q institutional holdings & peer comparison."""
    sym = _validate_symbol(symbol)
    return await asyncio.to_thread(fetch_tickertape_stock_sync, sym, True)


@router.get("/api/tickertape/screener")
async def get_tickertape_screener(
    sort_by: str = Query("mrktCapf"),
    max_pe: Optional[float] = None,
    min_roe: Optional[float] = None,
    min_mcap: Optional[float] = None,
    sector: Optional[str] = None,
    count: int = Query(80, ge=5, le=150),
) -> Dict[str, Any]:
    """Live Tickertape NSE stock screener with P/E, ROE, EPS Growth, Div Yield, MCap & 52W return."""
    return await asyncio.to_thread(
        fetch_tickertape_screener_sync,
        sort_by=sort_by,
        max_pe=max_pe,
        min_roe=min_roe,
        min_mcap=min_mcap,
        sector=sector,
        count=count,
    )


@router.get("/api/us/sectors")
async def get_us_sectors(force: bool = False) -> Dict[str, Any]:
    """All 11 GICS US sectors (+ ETFs) aggregated from 258 live US stocks/ETFs."""
    return await asyncio.to_thread(build_us_sectors_summary, force)


@router.get("/api/us/heatmaps")
async def get_us_heatmaps(force: bool = False) -> Dict[str, Any]:
    """Proportional market-cap US treemap, core GICS Top-3 leaders & scatter matrix."""
    return await asyncio.to_thread(build_us_heatmaps_summary, force)


@router.get("/api/us/heavyweights")
async def get_us_heavyweights() -> Dict[str, Any]:
    """Top 8 US mega-cap heavyweights with live prices, change % and weight share."""
    items = await asyncio.to_thread(build_us_heavyweights_summary)
    return {"items": items, "count": len(items)}


@router.get("/api/us/stock/{symbol}")
async def get_us_stock_intel(symbol: str, force: bool = False) -> Dict[str, Any]:
    """US deep equity intel: sector-median P/E comparison, ownership, analyst targets & peers."""
    sym = _validate_symbol(symbol)
    return await asyncio.to_thread(fetch_us_stock_intel_sync, sym, force)


@router.get("/api/us/screener")
async def get_us_screener_table(
    sort_by: str = Query("mcap"),
    max_pe: Optional[float] = None,
    max_fwd_pe: Optional[float] = None,
    min_mcap_b: Optional[float] = None,
    sector: Optional[str] = None,
    count: int = Query(100, ge=5, le=260),
) -> Dict[str, Any]:
    """US ratio screener mirroring Tickertape NSE screener."""
    return await asyncio.to_thread(
        fetch_us_screener_table_sync,
        sort_by=sort_by,
        max_pe=max_pe,
        max_fwd_pe=max_fwd_pe,
        min_mcap_b=min_mcap_b,
        sector=sector,
        count=count,
    )


@router.get("/api/analyzer/{symbol}")
async def get_complete_market_analysis(symbol: str, interval: str = "5m") -> Dict[str, Any]:
    """Complete 360-degree Market Analyzer uniting Technicals, AI Movement, Tickertape/US Peers, Yahoo, Fiscal & Alerts."""
    sym = _validate_symbol(symbol)
    is_indian = sym.upper().endswith((".NS", ".BO"))
    us_eq = is_us_equity(sym)
    try:
        stock_task = build_stock_analysis_data(symbol=sym, interval=interval, force=False)
        yf_task = fetch_stock_fundamentals(sym)
        if is_indian:
            stock_data, tt_data, mmi_data, yf_data, sc_data = await asyncio.gather(
                stock_task,
                asyncio.to_thread(fetch_tickertape_stock_sync, sym),
                asyncio.to_thread(fetch_tickertape_mmi_sync),
                yf_task,
                fetch_screener(sym),
            )
            us_intel_data: Optional[Dict[str, Any]] = None
            fg_data: Optional[Dict[str, Any]] = None
        else:
            coros = [stock_task, yf_task, asyncio.to_thread(fetch_fear_greed_sync)]
            if us_eq:
                coros.append(asyncio.to_thread(fetch_us_stock_intel_sync, sym, False))
            res = await asyncio.gather(*coros)
            stock_data, yf_data, fg_data = res[0], res[1], res[2]
            us_intel_data = res[3] if us_eq else None
            tt_data = {"available": False}
            mmi_data = {"available": False}
            sc_data = {"available": False}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    fiscal = build_fiscal_scorecard(sym, tv_data=stock_data.get("tradingview_ta"), screener_data=sc_data)
    return build_complete_market_analysis(
        symbol=sym,
        stock_data=stock_data,
        tickertape=tt_data,
        mmi=mmi_data,
        yahoo_fund=yf_data,
        fiscal=fiscal,
        tv_ta=stock_data.get("tradingview_ta"),
        screener_in=sc_data,
        us_intel=us_intel_data,
        fear_greed=fg_data,
    )


@router.get("/api/screener/{symbol}")
async def get_screener_data(symbol: str, capital: float = Query(default=10000.0, ge=1000.0, le=100_000_000.0)) -> Dict[str, Any]:
    from ..indian_feeds import fetch_tickertape_stock_sync

    sym = _validate_symbol(symbol)
    is_indian = sym.upper().endswith((".NS", ".BO"))
    us_eq = is_us_equity(sym)
    yf_task = fetch_stock_fundamentals(sym)
    tv_task = asyncio.to_thread(fetch_tradingview_technicals_sync, sym, None)
    quotes_task = resolve_hook("fetch_all_quotes", fetch_all_quotes)(force=False)
    if is_indian:
        screener, tickertape, tv_ta, yf_fund, quotes = await asyncio.gather(
            fetch_screener(sym),
            asyncio.to_thread(fetch_tickertape_stock_sync, sym),
            tv_task,
            yf_task,
            quotes_task,
        )
        us_intel: Dict[str, Any] = {"available": False}
    else:
        coros = [tv_task, yf_task, quotes_task]
        if us_eq:
            coros.append(asyncio.to_thread(fetch_us_stock_intel_sync, sym, False))
        res = await asyncio.gather(*coros)
        tv_ta, yf_fund, quotes = res[0], res[1], res[2]
        us_intel = res[3] if us_eq else {"available": False}
        tickertape = {"available": False, "symbol": sym, "reason": "US/Global equity — use US Peers & Flow tab."}
        screener = {"available": False, "symbol": sym, "reason": "US/Global equity — showing live Yahoo Finance institutional fundamentals."}
    fiscal_scorecard = build_fiscal_scorecard(sym, tv_data=tv_ta, screener_data=screener)
    q = quotes.get(sym)
    tools = (
        compute_trading_tools(price=q["price"], day_high=q["day_high"], day_low=q["day_low"], capital=capital)
        if q
        else None
    )
    return {
        "screener": screener,
        "yahoo_fundamentals": yf_fund,
        "tickertape": tickertape,
        "us_intel": us_intel,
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
            t_tick0 = asyncio.get_running_loop().time()
            market = resolve_hook("get_nse_market_status", get_nse_market_status)()
            us_market = get_us_market_status()
            is_indian = symbol.upper().endswith((".NS", ".BO", "^NSEI", "^BSESN", "^NSEBANK", "^INDIAVIX"))
            sym_live = bool(market["is_open"] if is_indian else us_market["is_open"])
            try:
                chart_fn = resolve_hook("fetch_chart", fetch_chart)
                quotes_fn = resolve_hook("fetch_all_quotes", fetch_all_quotes)
                chart_data, quotes = await asyncio.gather(
                    chart_fn(symbol, interval=interval, force=sym_live),
                    quotes_fn(force=sym_live),
                )
                live_prices = {s: q["price"] for s, q in quotes.items()}
                live_prices[symbol] = chart_data["price"]
                portfolio = resolve_hook("get_portfolio", get_portfolio)(live_prices)

                df = chart_data["df"]
                last_row = df.iloc[-1]
                sess_tag = str(last_row["session"]) if "session" in df.columns else "REG"
                benchmarks = [
                    {**quotes[b["symbol"]], "short": b["short"]}
                    for b in BENCHMARK_INDICES
                    if b["symbol"] in quotes
                ]
                tick_ms = round((asyncio.get_running_loop().time() - t_tick0) * 1000.0, 1)
                await websocket.send_json({
                    "type": "tick",
                    "market": market,
                    "us_market": us_market,
                    "symbol": symbol,
                    "price": chart_data["price"],
                    "change": chart_data["change"],
                    "pct_change": chart_data["pct_change"],
                    "last_trade_ist": chart_data["last_trade_ist"],
                    "extended_hours": chart_data.get("extended_hours"),
                    "tick_latency_ms": tick_ms,
                    "latest_candle": {
                        "time": int(last_row["time"]),
                        "open": round(float(last_row["open"]), 2),
                        "high": round(float(last_row["high"]), 2),
                        "low": round(float(last_row["low"]), 2),
                        "close": round(float(last_row["close"]), 2),
                        "session": sess_tag,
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

            await asyncio.sleep(1.0 if sym_live else 10.0)
    except WebSocketDisconnect:
        return
