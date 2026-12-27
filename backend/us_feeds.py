"""
US Equity Deep Intelligence Engine (Parity with Indian Tickertape Feeds).
Synthesizes real live Yahoo Finance institutional fundamentals, 11 GICS sector
aggregates, US mega-cap heavyweights, sector-median P/E comparison, institutional/
insider/short-float ownership, Wall Street targets, and clickable peer tables.
Zero hardcoded or fabricated prices/ratios.
"""

from __future__ import annotations

import statistics
import time
from typing import Any, Dict, List, Optional, Tuple

from .screener_engine import fetch_stock_fundamentals_sync, run_full_screener_sync

_US_SECTORS_CACHE: Tuple[float, Dict[str, Any]] | None = None
_US_HEAVYWEIGHT_SYMS = ["NVDA", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "BRK-B"]


def is_us_equity(symbol: str) -> bool:
    s = symbol.upper().strip()
    if not s or s.startswith("^") or "=" in s or s.endswith((".NS", ".BO")):
        return False
    return True


def _median_positive(vals: List[Optional[float]]) -> Optional[float]:
    clean = [float(v) for v in vals if v is not None and v > 0]
    if not clean:
        return None
    return round(float(statistics.median(clean)), 2)


def build_us_sectors_summary(force: bool = False) -> Dict[str, Any]:
    """Aggregate all 258 US stocks/ETFs across GICS sectors with weighted moves & constituents."""
    global _US_SECTORS_CACHE
    if not force and _US_SECTORS_CACHE and (time.time() - _US_SECTORS_CACHE[0]) < 120.0:
        return _US_SECTORS_CACHE[1]

    scr = run_full_screener_sync(region="US", force=force)
    items = scr.get("items") or []
    by_sec: Dict[str, List[Dict[str, Any]]] = {}
    total_mcap = 0.0
    for it in items:
        sec = str(it.get("sector") or "Other")
        by_sec.setdefault(sec, []).append(it)
        total_mcap += float(it.get("market_cap") or 0.0)

    sectors_out: List[Dict[str, Any]] = []
    for sec_name, rows in by_sec.items():
        sec_mcap = sum(float(r.get("market_cap") or 0.0) for r in rows)
        if sec_mcap > 0:
            w_chg = sum(float(r.get("pct_change") or 0.0) * float(r.get("market_cap") or 0.0) for r in rows) / sec_mcap
        else:
            w_chg = sum(float(r.get("pct_change") or 0.0) for r in rows) / max(1, len(rows))
        adv = sum(1 for r in rows if float(r.get("pct_change") or 0.0) > 0)
        dec = sum(1 for r in rows if float(r.get("pct_change") or 0.0) < 0)
        rows_sorted = sorted(rows, key=lambda x: float(x.get("market_cap") or 0.0), reverse=True)
        top_mover = max(rows, key=lambda x: abs(float(x.get("pct_change") or 0.0))) if rows else None
        med_pe = _median_positive([r.get("trailing_pe") for r in rows])
        med_fwd = _median_positive([r.get("forward_pe") for r in rows])

        sec_id = sec_name.lower().replace(" ", "_").replace("&", "and")
        mcap_wt = round((sec_mcap / total_mcap) * 100.0, 2) if total_mcap > 0 else 0.0
        mapped_stocks = []
        for r in rows_sorted[:25]:
            rm = float(r.get("market_cap") or 0.0)
            share = round((rm / sec_mcap) * 100.0, 2) if sec_mcap > 0 else round(100.0 / max(1, len(rows)), 2)
            mapped_stocks.append({
                "symbol": r["symbol"],
                "name": r.get("name") or r["symbol"],
                "price": r.get("price") or 0.0,
                "pct_change": r.get("pct_change") or 0.0,
                "day_low": r.get("low_52w") or 0.0,
                "day_high": r.get("high_52w") or 0.0,
                "sector_share": share,
                "trailing_pe": r.get("trailing_pe"),
                "forward_pe": r.get("forward_pe"),
                "market_cap": r.get("market_cap"),
                "recommendation": r.get("recommendation"),
                "score": r.get("score"),
            })

        sectors_out.append({
            "id": sec_id,
            "name": sec_name,
            "tagline": (
                f"{len(rows)} major US ETFs & index trackers"
                if sec_mcap <= 0
                else f"{len(rows)} US equities · Median P/E {med_pe or '—'} · Fwd {med_fwd or '—'}"
            ),
            "is_etf_bucket": sec_mcap <= 0,
            "market_cap_b": round(sec_mcap / 1e9, 1),
            "weight_pct": mcap_wt,
            "weighted_pct_change": round(w_chg, 2),
            "advances": adv,
            "declines": dec,
            "median_pe": med_pe,
            "median_forward_pe": med_fwd,
            "stock_count": len(rows),
            "top_mover": {
                "symbol": top_mover["symbol"],
                "pct_change": round(float(top_mover.get("pct_change") or 0.0), 2),
            } if top_mover else None,
            "stocks": mapped_stocks,
        })

    sectors_out.sort(key=lambda s: s["market_cap_b"], reverse=True)
    for idx, s in enumerate(sectors_out, start=1):
        s["rank"] = idx

    out = {
        "region": "US",
        "count": len(sectors_out),
        "total_stocks": len(items),
        "total_mcap_t": round(total_mcap / 1e12, 2),
        "sectors": sectors_out,
    }
    _US_SECTORS_CACHE = (time.time(), out)
    return out


def build_us_heavyweights_summary() -> List[Dict[str, Any]]:
    """Return top 8 US mega-cap heavyweights with live price, change % and share weight."""
    scr = run_full_screener_sync(region="US", force=False)
    by_sym = {x["symbol"]: x for x in (scr.get("items") or [])}
    rows = [by_sym[s] for s in _US_HEAVYWEIGHT_SYMS if s in by_sym]
    tot_mcap = sum(float(r.get("market_cap") or 0.0) for r in rows) or 1.0
    out = []
    for r in rows:
        wt = round((float(r.get("market_cap") or 0.0) / tot_mcap) * 100.0, 1)
        out.append({
            "symbol": r["symbol"],
            "short": r["symbol"],
            "name": r.get("name") or r["symbol"],
            "price": r.get("price") or 0.0,
            "pct_change": round(float(r.get("pct_change") or 0.0), 2),
            "weight_pct": wt,
            "market_cap_t": round(float(r.get("market_cap") or 0.0) / 1e12, 2),
        })
    return out


def fetch_us_stock_intel_sync(symbol: str, force: bool = False) -> Dict[str, Any]:
    """
    Build Tickertape-equivalent live intelligence for any US stock/ETF:
      - Valuation vs GICS Sector Median P/E & P/B
      - Market Cap rank inside sector
      - Institutional %, Insider %, Short % of Float, Short Ratio
      - Wall Street analyst target mean/high/low & upside %
      - Clickable US sector peer valuation table
    """
    sym = symbol.upper().strip()
    if not is_us_equity(sym):
        return {"available": False, "symbol": sym, "reason": "US equity intelligence applies to US stocks/ETFs."}

    yf = fetch_stock_fundamentals_sync(sym, force=force)
    scr = run_full_screener_sync(region="US", force=False)
    all_us = scr.get("items") or []
    cur_item = next((x for x in all_us if x["symbol"] == sym), None)
    sector = yf.get("sector") or (cur_item.get("sector") if cur_item else None) or "Equity"

    same_sec = [x for x in all_us if str(x.get("sector") or "").lower() == str(sector).lower()]
    same_sec_sorted = sorted(same_sec, key=lambda x: float(x.get("market_cap") or 0.0), reverse=True)
    rank_in_sec = next((i for i, x in enumerate(same_sec_sorted, start=1) if x["symbol"] == sym), None)

    ind_pe = _median_positive([x.get("trailing_pe") for x in same_sec])
    ind_fwd_pe = _median_positive([x.get("forward_pe") for x in same_sec])
    ind_pb = _median_positive([x.get("price_to_book") for x in same_sec])
    pe = yf.get("trailing_pe") or (cur_item.get("trailing_pe") if cur_item else None)
    pe_vs_ind_pct = round(((pe - ind_pe) / ind_pe) * 100.0, 1) if (pe and ind_pe and ind_pe > 0) else None

    peers: List[Dict[str, Any]] = []
    # Include current symbol + top peers in sector
    peer_candidates = same_sec_sorted[:7]
    if cur_item and all(p["symbol"] != sym for p in peer_candidates):
        peer_candidates = [cur_item] + peer_candidates[:6]
    for p in peer_candidates:
        peers.append({
            "ticker": p["symbol"],
            "symbol": p["symbol"],
            "name": p.get("name") or p["symbol"],
            "price": p.get("price"),
            "pct_change": p.get("pct_change"),
            "ttm_pe": p.get("trailing_pe"),
            "forward_pe": p.get("forward_pe"),
            "pb": p.get("price_to_book"),
            "div_yield_pct": p.get("dividend_yield_pct"),
            "market_cap": p.get("market_cap"),
            "is_current": p["symbol"] == sym,
        })

    return {
        "available": bool(yf.get("available") or cur_item),
        "symbol": sym,
        "ticker": sym,
        "name": (cur_item.get("name") if cur_item else None) or sym,
        "sector": sector,
        "industry": yf.get("industry"),
        "website": yf.get("website"),
        "source": "Yahoo Finance US Institutional & Sector Peers",
        "ratios": {
            "last_price": yf.get("price") or (cur_item.get("price") if cur_item else None),
            "market_cap": yf.get("market_cap") or (cur_item.get("market_cap") if cur_item else None),
            "sector_rank": rank_in_sec,
            "sector_total": len(same_sec_sorted) or None,
            "ttm_pe": pe,
            "industry_pe": ind_pe,
            "pe_vs_industry_pct": pe_vs_ind_pct,
            "forward_pe": yf.get("forward_pe") or (cur_item.get("forward_pe") if cur_item else None),
            "industry_forward_pe": ind_fwd_pe,
            "pb": yf.get("price_to_book") or (cur_item.get("price_to_book") if cur_item else None),
            "industry_pb": ind_pb,
            "peg_ratio": yf.get("peg_ratio"),
            "roe_pct": yf.get("roe_pct"),
            "div_yield_pct": yf.get("dividend_yield_pct"),
            "beta": yf.get("beta"),
            "target_mean": yf.get("target_mean_price"),
            "target_high": yf.get("target_high_price"),
            "target_low": yf.get("target_low_price"),
            "analyst_upside_pct": yf.get("analyst_upside_pct"),
            "analyst_opinions": yf.get("analyst_opinions"),
            "recommendation_key": yf.get("recommendation_key"),
            "pct_from_52w_low": cur_item.get("pct_from_52w_low") if cur_item else None,
            "pct_from_52w_high": cur_item.get("pct_from_52w_high") if cur_item else None,
        },
        "ownership": {
            "institutions_pct": yf.get("held_pct_institutions"),
            "insiders_pct": yf.get("held_pct_insiders"),
            "short_float_pct": yf.get("short_pct_float"),
            "short_ratio": yf.get("short_ratio"),
        },
        "peers": peers,
    }


def fetch_us_screener_table_sync(
    sort_by: str = "mcap",
    max_pe: Optional[float] = None,
    max_fwd_pe: Optional[float] = None,
    min_mcap_b: Optional[float] = None,
    sector: Optional[str] = None,
    count: int = 100,
) -> Dict[str, Any]:
    """US Ratio Screener table paralleling Tickertape NSE Screener."""
    scr = run_full_screener_sync(region="US", force=False)
    rows = list(scr.get("items") or [])
    items: List[Dict[str, Any]] = []
    for x in rows:
        mcap_b = round(float(x["market_cap"]) / 1e9, 2) if x.get("market_cap") else None
        pe = x.get("trailing_pe")
        fpe = x.get("forward_pe")
        if max_pe is not None and max_pe > 0 and (pe is None or pe <= 0 or pe > max_pe):
            continue
        if max_fwd_pe is not None and max_fwd_pe > 0 and (fpe is None or fpe <= 0 or fpe > max_fwd_pe):
            continue
        if min_mcap_b is not None and min_mcap_b > 0 and (mcap_b is None or mcap_b < min_mcap_b):
            continue
        if sector and sector.upper() != "ALL" and str(x.get("sector") or "").lower() != sector.lower():
            continue
        items.append({
            "ticker": x["symbol"],
            "symbol": x["symbol"],
            "name": x.get("name") or x["symbol"],
            "sector": x.get("sector") or "Equity",
            "price": x.get("price"),
            "pct_change": x.get("pct_change"),
            "market_cap_b": mcap_b,
            "pe": pe,
            "forward_pe": fpe,
            "pe_compression_pct": x.get("pe_compression_pct"),
            "pb": x.get("price_to_book"),
            "div_yield_pct": x.get("dividend_yield_pct"),
            "pct_from_52w_low": x.get("pct_from_52w_low"),
            "pct_from_52w_high": x.get("pct_from_52w_high"),
            "score": x.get("score"),
            "recommendation": x.get("recommendation"),
            "analyst_rating": x.get("analyst_rating"),
        })

    sort_map = {
        "mcap": lambda r: float(r.get("market_cap_b") or 0.0),
        "pe_low": lambda r: -(r["pe"] if r.get("pe") and r["pe"] > 0 else 99999.0),
        "fwd_pe_low": lambda r: -(r["forward_pe"] if r.get("forward_pe") and r["forward_pe"] > 0 else 99999.0),
        "pe_compression": lambda r: float(r["pe_compression_pct"] if r.get("pe_compression_pct") is not None else -999.0),
        "div_yield": lambda r: float(r.get("div_yield_pct") or 0.0),
        "pr1d": lambda r: float(r.get("pct_change") or 0.0),
        "52w_low": lambda r: -float(r["pct_from_52w_low"] if r.get("pct_from_52w_low") is not None else 999.0),
        "score": lambda r: float(r.get("score") or 0.0),
    }
    items.sort(key=sort_map.get(sort_by, sort_map["mcap"]), reverse=True)
    capped = max(5, min(260, int(count)))
    return {
        "available": bool(items),
        "source": "Yahoo Finance Live US Screener (258 Stocks/ETFs)",
        "sort_by": sort_by,
        "count": len(items[:capped]),
        "total_matched": len(items),
        "sectors": sorted({it["sector"] for it in items if it.get("sector")}),
        "items": items[:capped],
    }


_US_CORE_GICS = {"technology", "communication", "financials", "consumer_disc.", "healthcare", "industrials"}
_US_HEATMAP_CACHE: Tuple[float, Dict[str, Any]] | None = None


def build_us_heatmaps_summary(force: bool = False) -> Dict[str, Any]:
    """Build proportional US market-cap treemap, core-sector Top-3 leaders & scatter matrix."""
    global _US_HEATMAP_CACHE
    if not force and _US_HEATMAP_CACHE and (time.time() - _US_HEATMAP_CACHE[0]) < 120.0:
        return _US_HEATMAP_CACHE[1]

    sec_data = build_us_sectors_summary(force=force)
    equity_secs = [s for s in (sec_data.get("sectors") or []) if not s.get("is_etf_bucket") and s.get("market_cap_b", 0) > 0]
    eq_count = max(1, len(equity_secs))
    eq_wt = round(100.0 / eq_count, 2)

    treemap_list: List[Dict[str, Any]] = []
    heavyweights_map: List[Dict[str, Any]] = []
    scatter_candidates: List[Dict[str, Any]] = []

    for s in equity_secs:
        sec_wt = float(s.get("weight_pct") or 0.0)
        is_core = s["id"] in _US_CORE_GICS
        mapped_stocks = []
        for idx, st in enumerate(s.get("stocks") or [], start=1):
            share = float(st.get("sector_share") or 0.0)
            eff_w = round((sec_wt * share) / 100.0, 2)
            imp = round((eff_w * float(st.get("pct_change") or 0.0)) / 100.0, 4)
            item = {
                "symbol": st["symbol"],
                "short": st["symbol"],
                "name": st["name"],
                "price": st["price"],
                "pct_change": round(float(st.get("pct_change") or 0.0), 2),
                "sector_share": share,
                "nifty_effective_weight": eff_w,
                "nifty_impact_pct": imp,
                "heavyweight_rank": idx,
                "is_top3": idx <= 3,
                "market_cap": st.get("market_cap"),
            }
            mapped_stocks.append(item)
            if is_core and idx <= 3:
                heavyweights_map.append({**item, "sector_name": s["name"], "sector_weight": sec_wt})
            day_lo = float(st.get("day_low") or 0.0)
            day_hi = float(st.get("day_high") or 0.0)
            p_cur = float(st.get("price") or 0.0)
            off_52h = round(((day_hi - p_cur) / day_hi) * 100.0, 2) if (day_hi > day_lo > 0 and p_cur > 0) else 0.0
            scatter_candidates.append({
                "symbol": st["symbol"],
                "short": st["symbol"],
                "sector_name": s["name"],
                "pct_change": round(float(st.get("pct_change") or 0.0), 2),
                "volatility": max(0.0, off_52h),
                "score": float(st.get("score") or 50.0),
                "price": p_cur,
                "market_cap": float(st.get("market_cap") or 0.0),
            })

        treemap_list.append({
            "id": s["id"],
            "name": s["name"],
            "is_core_sector": is_core,
            "nifty50_weight": sec_wt,
            "equal_weight": eq_wt,
            "weighted_pct_change": s["weighted_pct_change"],
            "nifty_contribution_pct": round((sec_wt * float(s["weighted_pct_change"])) / 100.0, 4),
            "market_cap_b": s["market_cap_b"],
            "stocks": mapped_stocks,
        })

    heavyweights_map.sort(key=lambda x: x["nifty_effective_weight"], reverse=True)
    scatter_candidates.sort(key=lambda x: x["market_cap"], reverse=True)
    out = {
        "region": "US",
        "currency": "USD",
        "total_mcap_t": sec_data.get("total_mcap_t", 0.0),
        "treemap": treemap_list,
        "video_heavyweights": heavyweights_map,
        "scatter_points": scatter_candidates[:65],
    }
    _US_HEATMAP_CACHE = (time.time(), out)
    return out
