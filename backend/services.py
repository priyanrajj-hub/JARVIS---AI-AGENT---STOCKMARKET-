"""
Domain Aggregation Helpers shared across Market, AI, Paper, and Heatmap routers.
"""

from __future__ import annotations

import asyncio
import sys
import time
from typing import Any, Dict, List, Optional, cast

from .ai_insights import compute_ai_insights
from .connectors import fetch_fear_greed_sync, fetch_live_forex_sync
from .market_data import (
    fetch_all_quotes,
    fetch_chart,
    get_feed_health,
    get_nse_market_status,
    get_us_market_status,
)
from .predictor import run_ml_prediction
from .quant_algos import compute_all_strategies
from .screener_tools import compute_trading_tools
from .sectors import BENCHMARK_INDICES, CORE_SECTOR_IDS, GLOBAL_WATCHLIST, SECTORS, SYMBOL_LOOKUP, US_BENCHMARK_INDICES
from .technicals import compute_technicals
from .tradingview_fiscal import fetch_tradingview_technicals_sync
from .video_logic import analyze_video_market_logic


def resolve_hook(name: str, default: Any) -> Any:
    """Allow unit tests to monkeypatch `backend.main.<name>` transparently across routers."""
    main_mod = sys.modules.get("backend.main")
    if main_mod is not None and hasattr(main_mod, name):
        return getattr(main_mod, name)
    return default


def build_sectors_summary(quotes: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    sectors_out: List[Dict[str, Any]] = []
    for sec in SECTORS:
        constituents = []
        weighted_sum = 0.0
        weight_total = 0.0
        adv = 0
        dec = 0
        for st in sec["stocks"]:
            q = quotes.get(st["symbol"])
            if not q:
                continue
            pct = float(q["pct_change"])
            if pct >= 0:
                adv += 1
            else:
                dec += 1
            w = max(float(st["sector_share"]), 1.0)
            weighted_sum += pct * w
            weight_total += w
            constituents.append({**q, "sector_share": q.get("sector_share", st["sector_share"])})

        if not constituents:
            continue

        avg_pct = sum(c["pct_change"] for c in constituents) / len(constituents)
        w_pct = (weighted_sum / weight_total) if weight_total else avg_pct
        nifty_impact = (sec["nifty50_weight"] / 100.0) * w_pct
        sorted_c = sorted(constituents, key=lambda x: x["pct_change"], reverse=True)

        sectors_out.append({
            "id": sec["id"],
            "name": sec["name"],
            "tagline": sec["tagline"],
            "nifty50_weight": sec["nifty50_weight"],
            "equal_weight": sec["equal_weight"],
            "avg_pct_change": round(avg_pct, 2),
            "weighted_pct_change": round(w_pct, 2),
            "nifty_contribution_pct": round(nifty_impact, 3),
            "advances": adv,
            "declines": dec,
            "top_mover": sorted_c[0],
            "worst_mover": sorted_c[-1],
            "stocks": sorted_c,
        })

    sectors_out.sort(key=lambda x: x["weighted_pct_change"], reverse=True)
    for idx, s in enumerate(sectors_out, start=1):
        s["rank"] = idx
    return sectors_out


def build_scanner_rows(quotes: Dict[str, Dict[str, Any]], sectors_out: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    sector_pct_map = {s["id"]: s["weighted_pct_change"] for s in sectors_out}
    sector_rank_map = {s["id"]: s["rank"] for s in sectors_out}
    nifty_pct = quotes.get("^NSEI", {}).get("pct_change", 0.0)

    rows: List[Dict[str, Any]] = []
    for sym, q in quotes.items():
        if sym not in SYMBOL_LOOKUP:
            continue
        pct = float(q["pct_change"])
        rng = float(q["intraday_range_pct"])
        day_open = float(q["day_open"])
        day_high = float(q["day_high"])
        day_low = float(q["day_low"])
        sec_id = q["sector_id"]
        sec_pct = sector_pct_map.get(sec_id, 0.0)
        sec_rank = sector_rank_map.get(sec_id, 8)

        open_eq_low = abs(day_open - day_low) / max(day_open, 1e-6) <= 0.0018
        open_eq_high = abs(day_high - day_open) / max(day_open, 1e-6) <= 0.0018

        score = 40.0
        score += min(25.0, abs(pct) * 7.5)
        score += min(15.0, rng * 3.5)
        if (pct > 0 and sec_pct > 0) or (pct < 0 and sec_pct < 0):
            score += 12.0
        if (pct > 0 and nifty_pct >= 0) or (pct < 0 and nifty_pct <= 0):
            score += 5.0
        if (pct > 0 and open_eq_low) or (pct < 0 and open_eq_high):
            score += 8.0

        tags = []
        if open_eq_low and pct > 0:
            tags.append("OPEN=LOW")
        elif open_eq_high and pct < 0:
            tags.append("OPEN=HIGH")
        if rng >= 2.0:
            tags.append("HIGH VOLATILITY")
        if (pct > 0.8 and sec_pct > 0.3) or (pct < -0.8 and sec_pct < -0.3):
            tags.append("SECTOR ALIGNED")
        if not tags:
            tags.append("MOMENTUM" if abs(pct) >= 1.0 else "WATCH")

        rows.append({
            **q,
            "sector_pct_change": sec_pct,
            "sector_rank": sec_rank,
            "open_eq_low": open_eq_low,
            "open_eq_high": open_eq_high,
            "score": round(min(99.0, score), 1),
            "bias": "BULLISH" if pct >= 0 else "BEARISH",
            "tag": " • ".join(tags),
        })

    rows.sort(key=lambda x: x["score"], reverse=True)
    return rows


def build_gold_live(quotes: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    gc = quotes.get("GC=F")
    fx = quotes.get("USDINR=X")
    bees = quotes.get("GOLDBEES.NS")
    if not gc:
        return None
    usd_oz = float(gc["price"])
    usdinr = float(fx["price"]) if fx else 85.0
    inr_24k_1g = round((usd_oz * usdinr / 31.1034768), 2)
    inr_22k_1g = round(inr_24k_1g * (22.0 / 24.0), 2)
    return {
        "symbol": "GC=F",
        "usd_per_oz": usd_oz,
        "change": gc["change"],
        "pct_change": gc["pct_change"],
        "usdinr": round(usdinr, 2),
        "inr_24k_1g": inr_24k_1g,
        "inr_22k_1g": inr_22k_1g,
        "inr_24k_10g": round(inr_24k_1g * 10.0, 2),
        "inr_22k_10g": round(inr_22k_1g * 10.0, 2),
        "goldbees_price": bees["price"] if bees else None,
        "goldbees_pct_change": bees["pct_change"] if bees else None,
        "sparkline": gc.get("sparkline", []),
        "last_trade_ist": gc.get("last_trade_ist", ""),
        "rate_note": "Derived from international spot & USD/INR; excludes import duty, GST and local premiums.",
    }


def build_silver_live(quotes: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    si = quotes.get("SI=F")
    fx = quotes.get("USDINR=X")
    bees = quotes.get("SILVERBEES.NS")
    if not si:
        return None
    usd_oz = float(si["price"])
    usdinr = float(fx["price"]) if fx else 85.0
    inr_1g = round((usd_oz * usdinr / 31.1034768), 2)
    return {
        "symbol": "SI=F",
        "usd_per_oz": usd_oz,
        "change": si["change"],
        "pct_change": si["pct_change"],
        "usdinr": round(usdinr, 2),
        "inr_1g": inr_1g,
        "inr_1kg": round(inr_1g * 1000.0, 2),
        "silverbees_price": bees["price"] if bees else None,
        "silverbees_pct_change": bees["pct_change"] if bees else None,
        "sparkline": si.get("sparkline", []),
        "last_trade_ist": si.get("last_trade_ist", ""),
        "rate_note": "Derived from international spot & USD/INR; excludes import duty, GST and local premiums.",
    }


def build_us_indices(quotes: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for u in US_BENCHMARK_INDICES:
        q = quotes.get(u["symbol"])
        if q:
            out.append({**q, "short": u["short"], "display_name": u["name"]})
    return out


async def build_market_overview_data(force: bool = False) -> Dict[str, Any]:
    quotes_fn = resolve_hook("fetch_all_quotes", fetch_all_quotes)
    quotes, fear_greed, forex_live = await asyncio.gather(
        quotes_fn(force=force),
        asyncio.to_thread(fetch_fear_greed_sync),
        asyncio.to_thread(fetch_live_forex_sync),
    )
    benchmarks = []
    for b in BENCHMARK_INDICES:
        q = quotes.get(b["symbol"])
        if q:
            benchmarks.append({**q, "short": b["short"], "display_name": b["name"]})

    global_list = []
    for g in GLOBAL_WATCHLIST:
        q = quotes.get(g["symbol"])
        if q:
            global_list.append({**q, "display_name": g["name"], "category": g["sector"]})

    nse_stocks = [q for sym, q in quotes.items() if sym in SYMBOL_LOOKUP]
    advances = sum(1 for q in nse_stocks if q["pct_change"] >= 0)
    declines = len(nse_stocks) - advances
    sectors_out = build_sectors_summary(quotes)
    video_logic = analyze_video_market_logic(quotes, sectors_out)

    return {
        "market": resolve_hook("get_nse_market_status", get_nse_market_status)(),
        "us_market": get_us_market_status(),
        "feed_health": get_feed_health(),
        "benchmarks": benchmarks,
        "us_indices": resolve_hook("_build_us_indices", build_us_indices)(quotes),
        "gold_live": resolve_hook("_build_gold_live", build_gold_live)(quotes),
        "silver_live": resolve_hook("_build_silver_live", build_silver_live)(quotes),
        "fear_greed": fear_greed,
        "forex_live": forex_live,
        "global": global_list,
        "video_logic": video_logic,
        "breadth": {
            "advances": advances,
            "declines": declines,
            "total": len(nse_stocks),
            "ad_ratio": round(advances / max(declines, 1), 2),
        },
    }


_ANALYSIS_ML_CACHE: Dict[tuple[str, str, int, int, int], tuple[float, Dict[str, Any]]] = {}
_TV_TA_CACHE: Dict[str, tuple[float, Dict[str, Any]]] = {}


def _get_cached_ml_prediction(
    symbol: str,
    interval: str,
    df: Any,
    canon_df: Any,
    quotes: Dict[str, Dict[str, Any]],
    force: bool = False,
) -> Dict[str, Any]:
    """Reuse ML+DL 6-model ensemble forecast when canonical 5m bar timestamp hasn't moved."""
    ref_df = canon_df if (canon_df is not None and len(canon_df) >= 20) else df
    last_ts = int(ref_df["time"].iloc[-1]) if len(ref_df) > 0 else 0
    last_view_ts = int(df["time"].iloc[-1]) if len(df) > 0 else 0
    view_bucket = "daily" if interval in ("1d", "3mo", "6mo", "1y") else "intraday"
    key = (symbol.upper(), view_bucket, last_ts, last_view_ts, len(ref_df))
    now = time.time()
    cached = None if force else _ANALYSIS_ML_CACHE.get(key)
    if cached and (now - cached[0]) < 120.0:
        return cached[1]
    res = run_ml_prediction(
        df,
        interval=interval,
        steps_ahead=24,
        symbol=symbol,
        canonical_df=canon_df,
        quotes=quotes,
    )
    if len(_ANALYSIS_ML_CACHE) >= 128:
        oldest = min(_ANALYSIS_ML_CACHE, key=lambda k: _ANALYSIS_ML_CACHE[k][0])
        _ANALYSIS_ML_CACHE.pop(oldest, None)
    _ANALYSIS_ML_CACHE[key] = (now, res)
    return res


def _get_cached_tv_ta(symbol: str, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    key = symbol.upper()
    now = time.time()
    cached = _TV_TA_CACHE.get(key)
    if cached and (now - cached[0]) < 60.0:
        return cached[1]
    res = fetch_tradingview_technicals_sync(symbol, snapshot)
    if len(_TV_TA_CACHE) >= 128:
        oldest = min(_TV_TA_CACHE, key=lambda k: _TV_TA_CACHE[k][0])
        _TV_TA_CACHE.pop(oldest, None)
    _TV_TA_CACHE[key] = (now, res)
    return res


async def build_stock_analysis_data(symbol: str, interval: str = "5m", force: bool = False) -> Dict[str, Any]:
    chart_fn = resolve_hook("fetch_chart", fetch_chart)
    quotes_fn = resolve_hook("fetch_all_quotes", fetch_all_quotes)

    chart_task = chart_fn(symbol, interval=interval, force=force)
    quotes_task = quotes_fn(force=False)
    if interval != "5m":
        canon_task = chart_fn(symbol, interval="5m", force=False)
        results = await asyncio.gather(chart_task, quotes_task, canon_task, return_exceptions=True)
        if isinstance(results[0], BaseException):
            raise results[0]
        chart_data = cast(Dict[str, Any], results[0])
        quotes = cast(Dict[str, Dict[str, Any]], {} if isinstance(results[1], BaseException) else results[1])
        canon_chart = chart_data if isinstance(results[2], BaseException) else cast(Dict[str, Any], results[2])
    else:
        chart_data, quotes = await asyncio.gather(chart_task, quotes_task)
        canon_chart = chart_data

    t_ai_start = time.perf_counter()
    tech = compute_technicals(chart_data["df"], interval=interval)
    if interval != "5m":
        canon_tech = compute_technicals(canon_chart["df"], interval="5m")
        canon_df = canon_tech["df"]
    else:
        canon_df = tech["df"]

    ml_pred, tv_ta = await asyncio.gather(
        asyncio.to_thread(
            _get_cached_ml_prediction,
            chart_data["symbol"],
            interval,
            tech["df"],
            canon_df,
            quotes,
            force,
        ),
        asyncio.to_thread(_get_cached_tv_ta, chart_data["symbol"], tech["snapshot"]),
    )

    sym_upper = chart_data["symbol"].upper()
    is_us_asset = (
        chart_data.get("currency") == "USD"
        and not sym_upper.endswith((".NS", ".BO"))
        and not sym_upper.startswith("^")
        and not sym_upper.endswith("=F")
        and not sym_upper.endswith("=X")
    )
    if is_us_asset:
        benchmark_name = "S&P 500"
        bench_pct = quotes.get("^GSPC", {}).get("pct_change", 0.0)
        sector_total = 11
    else:
        benchmark_name = "Nifty 50"
        bench_pct = quotes.get("^NSEI", {}).get("pct_change", 0.0)
        sector_total = 15

    sectors_out = build_sectors_summary(quotes)
    video_logic = analyze_video_market_logic(quotes, sectors_out)
    sec_id = chart_data["sector_id"]
    sec_info = next((s for s in sectors_out if s["id"] == sec_id), None)
    sector_pct = sec_info["weighted_pct_change"] if sec_info else 0.0
    sector_rank = sec_info["rank"] if sec_info else None

    core_hw_syms = set()
    for sec in SECTORS:
        if sec["id"] in CORE_SECTOR_IDS:
            for st in sec["stocks"][:3]:
                core_hw_syms.add(st["symbol"])

    strategy_bundle = compute_all_strategies(
        df=tech["df"],
        snapshot=tech["snapshot"],
        ml_pred=ml_pred,
        quotes=quotes,
        nifty_pct=bench_pct,
        sector_pct=sector_pct,
        sector_rank=sector_rank,
        is_sideways_conflict=video_logic["is_sideways_conflict"],
        is_top3_heavyweight=(chart_data["symbol"] in core_hw_syms),
        benchmark_name=benchmark_name,
        sector_total=sector_total,
    )
    blueprint = strategy_bundle["strategies"]["jarvis_youtube"]
    ai_inference_ms = (time.perf_counter() - t_ai_start) * 1000.0
    ai_insights = compute_ai_insights(
        df=tech["df"],
        snapshot=tech["snapshot"],
        prediction=ml_pred,
        blueprint=blueprint,
        strategy_options=strategy_bundle,
        inference_ms=ai_inference_ms,
    )

    tools = compute_trading_tools(
        price=chart_data["price"],
        day_high=chart_data["day_high"],
        day_low=chart_data["day_low"],
        pdh=(tech["snapshot"].get("cpr") or {}).get("pdh"),
        pdl=(tech["snapshot"].get("cpr") or {}).get("pdl"),
        capital=10000.0,
    )

    return {
        "market": resolve_hook("get_nse_market_status", get_nse_market_status)(),
        "feed_health": get_feed_health(),
        "feed_source": chart_data.get("source", "Yahoo Finance"),
        "symbol": chart_data["symbol"],
        "name": chart_data["name"],
        "currency": chart_data["currency"],
        "exchange": chart_data["exchange"],
        "sector_id": sec_id,
        "sector_name": chart_data["sector_name"],
        "sector_pct_change": sector_pct,
        "sector_rank": sector_rank,
        "sector_total": sector_total,
        "benchmark_name": benchmark_name,
        "interval": chart_data["interval"],
        "price": chart_data["price"],
        "prev_close": chart_data["prev_close"],
        "change": chart_data["change"],
        "pct_change": chart_data["pct_change"],
        "day_open": chart_data["day_open"],
        "day_high": chart_data["day_high"],
        "day_low": chart_data["day_low"],
        "day_volume": chart_data["day_volume"],
        "week52_high": chart_data["week52_high"],
        "week52_low": chart_data["week52_low"],
        "last_trade_epoch": chart_data["last_trade_epoch"],
        "last_trade_ist": chart_data["last_trade_ist"],
        "extended_hours": chart_data.get("extended_hours"),
        "fetch_latency_ms": chart_data.get("fetch_latency_ms"),
        "snapshot": tech["snapshot"],
        "series": tech["series"],
        "prediction": ml_pred,
        "blueprint": blueprint,
        "strategy_options": strategy_bundle,
        "ai_insights": ai_insights,
        "tradingview_ta": tv_ta,
        "tools": tools,
    }
