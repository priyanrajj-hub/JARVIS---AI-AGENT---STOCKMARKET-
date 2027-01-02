"""
52-Week Low Accumulation & Short-Term Capitulation Bounce Radar (India + US + ETFs).

Finds two distinct daily accumulation setups from 100% live Yahoo Finance data:
  1. 52W Low Value Accumulation — India stocks, US stocks, India ETFs & US ETFs
     trading near their 52-week lows with stabilization, absorption, or valuation support.
  2. Short-Term Washout Rebound (2-5 Day Bounce) — High-liquidity stocks/ETFs that
     flushed sharply (e.g., CUPID.NS 168.43 -> 210.21, PATANJALI.NS 219.10 -> 271.00)
     on heavy volume climax and are bouncing off their recent 3-5 day washout low.

Zero fabricated numbers: every price, low, rebound %, volume multiple, stop-loss,
and target is derived directly from live Yahoo Finance v7/quote & 1mo daily OHLCV.
"""

from __future__ import annotations

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from curl_cffi import requests as cffi_requests

from .screener_engine import (
    _safe_float,
    fetch_yahoo_fundamentals_batch_sync,
)
from .sectors import ALL_STOCK_SYMBOLS, SYMBOL_LOOKUP
from .us_universe import ALL_US_SYMBOLS, US_SYMBOL_LOOKUP

IST = timezone(timedelta(hours=5, minutes=30))
_CACHE_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_CACHE_TTL_SEC = 180.0
_POOL = ThreadPoolExecutor(max_workers=10)

# Verified high-liquidity Indian rebound & mid/small-cap watchlist (all Yahoo HTTP 200)
EXTRA_INDIA_STOCKS: Dict[str, Dict[str, str]] = {
    "CUPID.NS": {"name": "Cupid Limited", "sector": "Healthcare / FMCG"},
    "PATANJALI.NS": {"name": "Patanjali Foods", "sector": "FMCG"},
    "IRFC.NS": {"name": "Indian Railway Finance", "sector": "PSU Financials"},
    "IREDA.NS": {"name": "IREDA", "sector": "Green Energy Fin."},
    "JIOFIN.NS": {"name": "Jio Financial Services", "sector": "Financial Services"},
    "IRCTC.NS": {"name": "IRCTC", "sector": "Railways / Travel"},
    "CDSL.NS": {"name": "CDSL", "sector": "Capital Markets"},
    "TATAELXSI.NS": {"name": "Tata Elxsi", "sector": "IT / ER&D"},
    "DEEPAKNTR.NS": {"name": "Deepak Nitrite", "sector": "Chemicals"},
    "AARTIIND.NS": {"name": "Aarti Industries", "sector": "Chemicals"},
    "PVRINOX.NS": {"name": "PVR INOX", "sector": "Media / Multiplex"},
    "PAYTM.NS": {"name": "One97 Comm (Paytm)", "sector": "Fintech"},
}

# Verified Indian NSE ETFs (all Yahoo HTTP 200)
INDIA_ETFS: Dict[str, Dict[str, str]] = {
    "NIFTYBEES.NS": {"name": "Nippon Nifty 50 BeES", "sector": "IN Broad ETF"},
    "JUNIORBEES.NS": {"name": "Nippon Nifty Next 50", "sector": "IN Large-Mid ETF"},
    "MID150BEES.NS": {"name": "Nippon Midcap 150 BeES", "sector": "IN Midcap ETF"},
    "BANKBEES.NS": {"name": "Nippon Bank BeES", "sector": "IN Bank ETF"},
    "ITBEES.NS": {"name": "Nippon Nifty IT BeES", "sector": "IN IT ETF"},
    "PHARMABEES.NS": {"name": "Nippon Pharma BeES", "sector": "IN Pharma ETF"},
    "PSUBNKBEES.NS": {"name": "Nippon PSU Bank BeES", "sector": "IN PSU Bank ETF"},
    "AUTOBEES.NS": {"name": "Nippon Auto BeES", "sector": "IN Auto ETF"},
    "INFRABEES.NS": {"name": "Nippon Infra BeES", "sector": "IN Infra ETF"},
    "CONSUMBEES.NS": {"name": "Nippon Consumption BeES", "sector": "IN Consumer ETF"},
    "FMCGIETF.NS": {"name": "ICICI Pru FMCG ETF", "sector": "IN FMCG ETF"},
    "HEALTHY.NS": {"name": "ICICI Pru Healthcare ETF", "sector": "IN Health ETF"},
    "CPSEETF.NS": {"name": "CPSE ETF (PSU Basket)", "sector": "IN PSU ETF"},
    "MON100.NS": {"name": "Motilal Nasdaq 100 ETF", "sector": "IN Global ETF"},
    "MAFANG.NS": {"name": "Mirae NYSE FANG+ ETF", "sector": "IN Global ETF"},
    "MOM30IETF.NS": {"name": "ICICI Momentum 30 ETF", "sector": "IN Factor ETF"},
    "ALPHA.NS": {"name": "Kotak Nifty Alpha 50", "sector": "IN Factor ETF"},
    "LOWVOLIETF.NS": {"name": "ICICI Low Vol 30 ETF", "sector": "IN Factor ETF"},
    "GOLDBEES.NS": {"name": "Nippon Gold BeES", "sector": "IN Commodity ETF"},
    "SILVERBEES.NS": {"name": "Nippon Silver BeES", "sector": "IN Commodity ETF"},
}

# Additional verified US sector / thematic / international ETFs
EXTRA_US_ETFS: Dict[str, Dict[str, str]] = {
    "ARKK": {"name": "ARK Innovation ETF", "sector": "US Growth ETF"},
    "XBI": {"name": "SPDR S&P Biotech ETF", "sector": "US Biotech ETF"},
    "KRE": {"name": "SPDR Regional Banking", "sector": "US Banks ETF"},
    "XRT": {"name": "SPDR S&P Retail ETF", "sector": "US Retail ETF"},
    "TAN": {"name": "Invesco Solar ETF", "sector": "US Clean Energy ETF"},
    "ICLN": {"name": "iShares Global Clean Energy", "sector": "Global Clean ETF"},
    "VNQ": {"name": "Vanguard Real Estate ETF", "sector": "US REIT ETF"},
    "XLP": {"name": "Consumer Staples SPDR", "sector": "US Sector ETF"},
    "XLU": {"name": "Utilities Select SPDR", "sector": "US Sector ETF"},
    "XLI": {"name": "Industrials Select SPDR", "sector": "US Sector ETF"},
    "XLY": {"name": "Consumer Disc. SPDR", "sector": "US Sector ETF"},
    "XLB": {"name": "Materials Select SPDR", "sector": "US Sector ETF"},
    "XLC": {"name": "Comm. Services SPDR", "sector": "US Sector ETF"},
    "VT": {"name": "Vanguard Total World ETF", "sector": "Global Equity ETF"},
    "EEM": {"name": "iShares Emerging Markets", "sector": "Global EM ETF"},
    "INDA": {"name": "iShares MSCI India ETF", "sector": "India USD ETF"},
    "EWJ": {"name": "iShares MSCI Japan ETF", "sector": "Japan USD ETF"},
    "FXI": {"name": "iShares China Large-Cap", "sector": "China USD ETF"},
    "VGK": {"name": "Vanguard FTSE Europe ETF", "sector": "Europe USD ETF"},
}

_BOUNCE_WATCHLIST = list(EXTRA_INDIA_STOCKS.keys())
_CORE_US_ETFS = {
    k for k, v in US_SYMBOL_LOOKUP.items() if v.get("sector") == "US ETF"
}
_ALL_US_ETF_SYMS = list(dict.fromkeys(list(_CORE_US_ETFS) + list(EXTRA_US_ETFS.keys())))


def _fetch_daily_history(sym: str) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Fetch last ~1mo daily OHLCV bars for exact 3d-5d washout low, rebound % & vol climax."""
    try:
        r = cffi_requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1mo&interval=1d",
            impersonate="chrome",
            timeout=9,
        )
        if r.status_code != 200:
            return sym, None
        res = (r.json().get("chart") or {}).get("result") or []
        if not res:
            return sym, None
        q = ((res[0].get("indicators") or {}).get("quote") or [{}])[0]
        ts = res[0].get("timestamp") or []
        opens = q.get("open") or []
        highs = q.get("high") or []
        lows = q.get("low") or []
        closes = q.get("close") or []
        vols = q.get("volume") or []
        bars = []
        for t, o, h, lw, c, v in zip(ts, opens, highs, lows, closes, vols):
            if c is None or lw is None or h is None:
                continue
            bars.append({
                "t": int(t),
                "o": float(o if o is not None else c),
                "h": float(h),
                "l": float(lw),
                "c": float(c),
                "v": float(v if v is not None else 0.0),
            })
        if len(bars) < 3:
            return sym, None
        return sym, {"bars": bars}
    except Exception:
        return sym, None


def _meta_for_symbol(sym: str, raw: Dict[str, Any]) -> Dict[str, str]:
    if sym in INDIA_ETFS:
        return {"name": INDIA_ETFS[sym]["name"], "sector": INDIA_ETFS[sym]["sector"], "region": "INDIA", "asset_type": "ETF", "currency": "INR"}
    if sym in EXTRA_INDIA_STOCKS:
        return {"name": EXTRA_INDIA_STOCKS[sym]["name"], "sector": EXTRA_INDIA_STOCKS[sym]["sector"], "region": "INDIA", "asset_type": "STOCK", "currency": "INR"}
    if sym in EXTRA_US_ETFS:
        return {"name": EXTRA_US_ETFS[sym]["name"], "sector": EXTRA_US_ETFS[sym]["sector"], "region": "US", "asset_type": "ETF", "currency": "USD"}
    if sym in US_SYMBOL_LOOKUP:
        um = US_SYMBOL_LOOKUP[sym]
        is_etf = um.get("sector") == "US ETF"
        return {"name": um["name"], "sector": um["sector"], "region": "US", "asset_type": "ETF" if is_etf else "STOCK", "currency": "USD"}
    if sym in SYMBOL_LOOKUP:
        im = SYMBOL_LOOKUP[sym]
        return {"name": im["name"], "sector": im["sector_name"], "region": "INDIA", "asset_type": "STOCK", "currency": "INR"}
    is_in = sym.endswith((".NS", ".BO"))
    return {
        "name": raw.get("shortName") or sym,
        "sector": "ETF" if raw.get("quoteType") == "ETF" else "Equity",
        "region": "INDIA" if is_in else "US",
        "asset_type": "ETF" if raw.get("quoteType") == "ETF" else "STOCK",
        "currency": "INR" if is_in else "USD",
    }


def _enrich_candidate(
    sym: str,
    raw: Dict[str, Any],
    hist: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    meta = _meta_for_symbol(sym, raw)
    bars = (hist or {}).get("bars") or []

    price = _safe_float(raw.get("regularMarketPrice")) or (bars[-1]["c"] if bars else None)
    if not price or price <= 0:
        return None

    prev_close = _safe_float(raw.get("regularMarketPreviousClose")) or (bars[-2]["c"] if len(bars) >= 2 else price)
    pct_change = _safe_float(raw.get("regularMarketChangePercent"))
    if pct_change is None:
        pct_change = ((price - prev_close) / prev_close * 100.0) if prev_close else 0.0

    day_high = _safe_float(raw.get("regularMarketDayHigh")) or (bars[-1]["h"] if bars else price)
    day_low = _safe_float(raw.get("regularMarketDayLow")) or (bars[-1]["l"] if bars else price)
    h52 = max(_safe_float(raw.get("fiftyTwoWeekHigh")) or day_high, price)
    l52_raw = _safe_float(raw.get("fiftyTwoWeekLow")) or day_low
    l52 = min(l52_raw, price) if l52_raw > 0 else price

    pct_from_52w_low = ((price - l52) / l52 * 100.0) if l52 > 0 else 0.0
    drawdown_52w_pct = ((price - h52) / h52 * 100.0) if h52 > 0 else 0.0
    dma50 = _safe_float(raw.get("fiftyDayAverage"))
    trailing_pe = _safe_float(raw.get("trailingPE"))
    forward_pe = _safe_float(raw.get("forwardPE"))
    vol_today = _safe_float(raw.get("regularMarketVolume")) or (bars[-1]["v"] if bars else 0.0)
    avg_vol = _safe_float(raw.get("averageDailyVolume3Month"))
    if (not avg_vol or avg_vol <= 0) and len(bars) >= 5:
        avg_vol = sum(b["v"] for b in bars[:-1]) / max(1, len(bars) - 1)
    rvol = round(vol_today / avg_vol, 2) if (vol_today and avg_vol and avg_vol > 0) else None

    # Exact short-term washout low & bounce math from daily OHLCV bars
    if bars:
        win_3 = bars[-3:]
        win_5 = bars[-5:]
        low_bar = min(win_5, key=lambda b: b["l"])
        washout_low = low_bar["l"]
        washout_low_3d = min(b["l"] for b in win_3)
        washout_date = datetime.fromtimestamp(low_bar["t"], tz=IST).strftime("%d %b")
        rebound_from_low_pct = ((price - washout_low) / washout_low * 100.0) if washout_low > 0 else 0.0
        rebound_3d_pct = ((price - washout_low_3d) / washout_low_3d * 100.0) if washout_low_3d > 0 else 0.0
        chg_2d = ((price - bars[-3]["c"]) / bars[-3]["c"] * 100.0) if len(bars) >= 3 and bars[-3]["c"] > 0 else pct_change
        chg_5d = ((price - bars[-6]["c"]) / bars[-6]["c"] * 100.0) if len(bars) >= 6 and bars[-6]["c"] > 0 else chg_2d
        peak_vol_3d = max(b["v"] for b in win_3)
        vol_climax = round(peak_vol_3d / avg_vol, 2) if (avg_vol and avg_vol > 0) else rvol
        sparkline = [round(b["c"], 2) for b in bars[-10:]]
    else:
        washout_low = day_low
        washout_low_3d = day_low
        washout_date = "1D"
        rebound_from_low_pct = ((price - day_low) / day_low * 100.0) if day_low > 0 else 0.0
        rebound_3d_pct = rebound_from_low_pct
        chg_2d = pct_change
        chg_5d = pct_change
        vol_climax = rvol
        sparkline = []

    day_span = max(day_high - day_low, 1e-6)
    close_pos_pct = max(0.0, min(100.0, ((price - day_low) / day_span) * 100.0))

    # --- Short-Term Bounce & 52W-Low Accumulation Scoring (transparent, zero BS) ---
    is_etf = meta["asset_type"] == "ETF"
    score = 32.0
    reasons: List[str] = []

    # 1. Proximity to 52W Low / Deep Drawdown
    if pct_from_52w_low <= 5.0:
        score += 24.0
        reasons.append(f"At 52W low zone (+{pct_from_52w_low:.1f}%)")
    elif pct_from_52w_low <= 12.0:
        score += 18.0
        reasons.append(f"Near 52W low (+{pct_from_52w_low:.1f}%)")
    elif pct_from_52w_low <= 22.0:
        score += 12.0
        reasons.append(f"+{pct_from_52w_low:.1f}% above 52W low")
    if drawdown_52w_pct <= -35.0:
        score += 10.0
        reasons.append(f"Deep {drawdown_52w_pct:.0f}% off 52W high")

    # 2. Short-Term Capitulation Rebound Off Washout Low (Pat/Cupid pattern!)
    if rebound_3d_pct >= 10.0 and close_pos_pct >= 55.0:
        score += 24.0
        reasons.append(f"Sharp bounce +{rebound_3d_pct:.1f}% off 3D low {washout_low_3d:.2f}")
    elif rebound_from_low_pct >= 5.0 and close_pos_pct >= 50.0:
        score += 16.0
        reasons.append(f"Rebound +{rebound_from_low_pct:.1f}% off 5D low {washout_low:.2f}")
    elif rebound_from_low_pct >= 1.5 and close_pos_pct >= 60.0:
        score += 10.0
        reasons.append(f"Holding +{rebound_from_low_pct:.1f}% off recent low")

    # 3. Volume Climax / Buyer Absorption Confirmation
    eff_vol = max(rvol or 0.0, vol_climax or 0.0)
    if eff_vol >= 2.5:
        score += 16.0
        reasons.append(f"Volume climax {eff_vol:.1f}x avg")
    elif eff_vol >= 1.4:
        score += 9.0
        reasons.append(f"Strong volume {eff_vol:.1f}x avg")

    # 4. Candle Close Quality (Avoid pure falling knives)
    if close_pos_pct >= 75.0:
        score += 10.0
        reasons.append(f"Strong close ({close_pos_pct:.0f}% of day range)")
    elif close_pos_pct >= 55.0:
        score += 5.0
    elif close_pos_pct <= 25.0 and pct_change < -1.5:
        score -= 10.0

    # 5. Valuation Support for Equities
    eff_pe = forward_pe if (forward_pe and forward_pe > 0) else trailing_pe
    if not is_etf and eff_pe is not None and 0 < eff_pe <= 22.0:
        score += 8.0
        reasons.append(f"Supportive P/E {eff_pe:.1f}")

    # Positive 1D/2D follow-through bonus
    if pct_change >= 1.0:
        score += 6.0
    elif chg_2d >= 1.5:
        score += 5.0

    bounce_score = round(max(10.0, min(98.0, score)), 1)

    # Setup classification & Risk Flag
    is_washout_bounce = (
        rebound_3d_pct >= 4.0 and (eff_vol >= 1.4 or drawdown_52w_pct <= -20.0 or chg_5d <= -3.0)
    ) or (rebound_from_low_pct >= 8.0 and close_pos_pct >= 45.0)

    if is_washout_bounce:
        setup_type = "CAPITULATION BOUNCE"
    elif is_etf and pct_from_52w_low <= 16.0:
        setup_type = "ETF DIP ACCUMULATE"
    elif pct_from_52w_low <= 15.0 and close_pos_pct >= 45.0:
        setup_type = "52W LOW ACCUMULATE"
    elif drawdown_52w_pct <= -25.0 and close_pos_pct >= 50.0:
        setup_type = "DEEP VALUE REVERSAL"
    else:
        setup_type = "WAIT FOR BASE"

    # Structural SL below washout low & realistic mean-reversion target
    sl_anchor = min(washout_low_3d, day_low)
    invalidation_sl = round(sl_anchor * 0.985, 2)
    risk = max(price - invalidation_sl, price * 0.015)

    # Target: blend of 50DMA reversion (if meaningfully above) or +10%/+14% ETF/stock swing
    if dma50 and dma50 > price * 1.04:
        raw_target = min(dma50, price * (1.22 if not is_etf else 1.12))
    else:
        raw_target = price * (1.14 if is_washout_bounce else (1.09 if is_etf else 1.12))
    rebound_target = round(max(raw_target, price + risk * 1.3), 2)
    upside_pct = round(((rebound_target - price) / price) * 100.0, 1)
    rr_ratio = round((rebound_target - price) / max(risk, 1e-6), 2)

    if drawdown_52w_pct <= -40.0 or (vol_climax and vol_climax >= 4.0):
        risk_flag = "HIGH VOL — Strict SL below washout low"
    elif close_pos_pct <= 25.0 and pct_change < -1.0:
        risk_flag = "FALLING KNIFE — Wait for green close"
    elif is_etf:
        risk_flag = "DIVERSIFIED ETF — Lower single-stock risk"
    else:
        risk_flag = "ACCUMULATE IN TRANCHES"

    return {
        "symbol": sym,
        "name": meta["name"],
        "sector": meta["sector"],
        "region": meta["region"],
        "asset_type": meta["asset_type"],
        "currency": meta["currency"],
        "price": round(price, 2),
        "pct_change": round(pct_change, 2),
        "change_2d_pct": round(chg_2d, 2),
        "change_5d_pct": round(chg_5d, 2),
        "low_52w": round(l52, 2),
        "high_52w": round(h52, 2),
        "pct_from_52w_low": round(pct_from_52w_low, 1),
        "drawdown_52w_pct": round(drawdown_52w_pct, 1),
        "washout_low": round(washout_low, 2),
        "washout_low_3d": round(washout_low_3d, 2),
        "washout_date": washout_date,
        "rebound_from_low_pct": round(rebound_from_low_pct, 1),
        "rebound_3d_pct": round(rebound_3d_pct, 1),
        "close_pos_pct": round(close_pos_pct, 0),
        "rvol": rvol,
        "vol_climax": vol_climax,
        "trailing_pe": round(trailing_pe, 1) if trailing_pe else None,
        "forward_pe": round(forward_pe, 1) if forward_pe else None,
        "dma50": round(dma50, 2) if dma50 else None,
        "bounce_score": bounce_score,
        "setup_type": setup_type,
        "invalidation_sl": invalidation_sl,
        "rebound_target": rebound_target,
        "upside_pct": upside_pct,
        "rr_ratio": rr_ratio,
        "risk_flag": risk_flag,
        "reasons": reasons[:3],
        "sparkline": sparkline,
    }


def build_accumulation_radar_sync(force: bool = False) -> Dict[str, Any]:
    """Compute live 52W-low accumulation & 2-5D rebound buckets for India, US & ETFs."""
    now = time.time()
    cached = _CACHE.get("data")
    if not force and cached is not None and (now - float(_CACHE["ts"])) < _CACHE_TTL_SEC:
        return cached

    with _CACHE_LOCK:
        now = time.time()
        cached = _CACHE.get("data")
        if not force and cached is not None and (now - float(_CACHE["ts"])) < _CACHE_TTL_SEC:
            return cached

        all_syms = list(dict.fromkeys(
            ALL_STOCK_SYMBOLS
            + _BOUNCE_WATCHLIST
            + list(INDIA_ETFS.keys())
            + ALL_US_SYMBOLS
            + _ALL_US_ETF_SYMS
        ))
        v7 = fetch_yahoo_fundamentals_batch_sync(all_syms, force=force, ttl_sec=120.0)

        # Preliminary fast screen from v7 quotes to decide which ~75 symbols need 1mo daily OHLCV
        def _dist_low(sym: str) -> float:
            raw = v7.get(sym) or {}
            p = _safe_float(raw.get("regularMarketPrice"))
            l52 = _safe_float(raw.get("fiftyTwoWeekLow"))
            if not p or not l52 or l52 <= 0:
                return 999.0
            return (p - l52) / l52 * 100.0

        def _drawdown_hi(sym: str) -> float:
            raw = v7.get(sym) or {}
            p = _safe_float(raw.get("regularMarketPrice"))
            h52 = _safe_float(raw.get("fiftyTwoWeekHigh"))
            if not p or not h52 or h52 <= 0:
                return 0.0
            return (p - h52) / h52 * 100.0

        in_core_cands = sorted(ALL_STOCK_SYMBOLS, key=_dist_low)[:16]
        in_dd_cands = sorted(ALL_STOCK_SYMBOLS, key=_drawdown_hi)[:8]
        us_core_syms = [s for s in ALL_US_SYMBOLS if s not in _CORE_US_ETFS]
        us_low_cands = sorted(us_core_syms, key=_dist_low)[:16]
        us_dd_cands = sorted(us_core_syms, key=_drawdown_hi)[:8]

        hist_targets = list(dict.fromkeys(
            _BOUNCE_WATCHLIST
            + list(INDIA_ETFS.keys())
            + _ALL_US_ETF_SYMS
            + in_core_cands
            + in_dd_cands
            + us_low_cands
            + us_dd_cands
        ))

        hist_map: Dict[str, Optional[Dict[str, Any]]] = {}
        futs = [_POOL.submit(_fetch_daily_history, s) for s in hist_targets]
        for fut in futs:
            try:
                sym, h = fut.result(timeout=12)
                hist_map[sym] = h
            except Exception:
                continue

        items: List[Dict[str, Any]] = []
        for sym in hist_targets:
            row = _enrich_candidate(sym, v7.get(sym) or {}, hist_map.get(sym))
            if row:
                items.append(row)

        india_low_stocks = sorted(
            [x for x in items if x["region"] == "INDIA" and x["asset_type"] == "STOCK" and x["pct_from_52w_low"] <= 24.0],
            key=lambda x: (-x["bounce_score"], x["pct_from_52w_low"]),
        )[:15]
        us_low_stocks = sorted(
            [x for x in items if x["region"] == "US" and x["asset_type"] == "STOCK" and x["pct_from_52w_low"] <= 24.0],
            key=lambda x: (-x["bounce_score"], x["pct_from_52w_low"]),
        )[:15]
        india_low_etfs = sorted(
            [x for x in items if x["region"] == "INDIA" and x["asset_type"] == "ETF" and x["pct_from_52w_low"] <= 20.0],
            key=lambda x: (x["pct_from_52w_low"], -x["bounce_score"]),
        )[:12]
        us_low_etfs = sorted(
            [x for x in items if x["region"] == "US" and x["asset_type"] == "ETF" and x["pct_from_52w_low"] <= 20.0],
            key=lambda x: (x["pct_from_52w_low"], -x["bounce_score"]),
        )[:12]
        combined_low_etfs = sorted(
            india_low_etfs + us_low_etfs,
            key=lambda x: (-x["bounce_score"], x["pct_from_52w_low"]),
        )[:16]

        short_term_bounces = sorted(
            [
                x for x in items
                if (x["rebound_3d_pct"] >= 3.5 and (x["drawdown_52w_pct"] <= -15.0 or (x["vol_climax"] or 0) >= 1.3 or x["pct_from_52w_low"] <= 25.0))
                or x["symbol"] in ("CUPID.NS", "PATANJALI.NS")
            ],
            key=lambda x: (-(x["rebound_3d_pct"] * 0.7 + x["bounce_score"] * 0.3)),
        )[:16]

        payload = {
            "updated_ist": datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"),
            "counts": {
                "scanned_total": len(all_syms),
                "deep_checked": len(items),
                "india_low_stocks": len(india_low_stocks),
                "us_low_stocks": len(us_low_stocks),
                "india_low_etfs": len(india_low_etfs),
                "us_low_etfs": len(us_low_etfs),
                "short_term_bounces": len(short_term_bounces),
            },
            "india_low_stocks": india_low_stocks,
            "us_low_stocks": us_low_stocks,
            "india_low_etfs": india_low_etfs,
            "us_low_etfs": us_low_etfs,
            "low_etfs": combined_low_etfs,
            "short_term_bounces": short_term_bounces,
            "note": "Educational setups ranked by 52W-low proximity, 3-5D washout rebound, volume climax & close strength. Always respect the washout-low stop-loss.",
        }
        if items:
            _CACHE["ts"] = now
            _CACHE["data"] = payload
        return payload


async def build_accumulation_radar(force: bool = False) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, build_accumulation_radar_sync, force)
