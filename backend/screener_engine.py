"""
Institutional P/E, Valuation Potential & Multi-Factor Stock Screener Engine.
Fetches 100% LIVE fundamental and market metrics from Yahoo Finance (v7/quote
& v10/quoteSummary with automatic crumb session handling):
  - Trailing P/E, Forward P/E, P/E Compression %, EPS Growth Est %, PEG Est
  - P/B, Market Cap, Dividend Yield, Beta, Analyst Rating & Target Upside %
  - 50 DMA / 200 DMA Trend, Golden Cross, Relative Volume (RVOL), 52W High/Low
Classifies every stock across 380+ NSE + US equities & ETFs into transparent,
zero-hallucination recommendation buckets:
  - BEST_BUY      (high-conviction composite score >= 70)
  - BREAKOUT      (52W-high / DMA breakout with volume confirmation)
  - MOMENTUM      (trend-aligned upward acceleration)
  - 52W_LOW_VALUE (near 52-week low with quality/valuation support)
  - PE_VALUE      (reasonable P/E or compressing Forward P/E / low PEG)
  - CONSIDER      (solid watchlist pullback / moderate-high conviction)
"""

from __future__ import annotations

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from curl_cffi import requests as cffi_requests

from .sectors import (
    ALL_STOCK_SYMBOLS,
    COMMODITY_AND_INDEX_SYMBOLS,
    GLOBAL_WATCHLIST,
    SYMBOL_LOOKUP,
)
from .us_universe import ALL_US_SYMBOLS, US_SECTORS, US_SYMBOL_LOOKUP

_SESSION_LOCK = threading.Lock()
_YF_SESSION: Optional[cffi_requests.Session] = None
_YF_CRUMB: str = ""
_YF_CRUMB_TS: float = 0.0
_CRUMB_TTL_SEC = 1200.0  # 20 min

_BATCH_CACHE: Dict[str, Tuple[float, Dict[str, Dict[str, Any]]]] = {}
_FULL_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_QS_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_POOL = ThreadPoolExecutor(max_workers=8)


def _get_yf_session_and_crumb(force_refresh: bool = False) -> Tuple[cffi_requests.Session, str]:
    """Maintain a thread-safe curl_cffi session + Yahoo Finance crumb cookie."""
    global _YF_SESSION, _YF_CRUMB, _YF_CRUMB_TS
    with _SESSION_LOCK:
        now = time.time()
        if (
            not force_refresh
            and _YF_SESSION is not None
            and _YF_CRUMB
            and (now - _YF_CRUMB_TS) < _CRUMB_TTL_SEC
        ):
            return _YF_SESSION, _YF_CRUMB

        sess: Any = cffi_requests.Session(impersonate="chrome")
        sess.get("https://fc.yahoo.com", timeout=8)
        cr = sess.get("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=8)
        crumb = cr.text.strip()
        if cr.status_code != 200 or not crumb or "<" in crumb:
            raise RuntimeError(f"Failed to acquire Yahoo Finance crumb (status {cr.status_code})")
        _YF_SESSION = sess
        _YF_CRUMB = crumb
        _YF_CRUMB_TS = now
        return sess, crumb


def _round_opt(val: Optional[float], ndigits: int = 2) -> Optional[float]:
    return round(val, ndigits) if val is not None else None


def _safe_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, dict):
        val = val.get("raw")
    try:
        f = float(val)
        if f != f:  # NaN check
            return None
        return f
    except (TypeError, ValueError):
        return None


def _parse_analyst_score(rating_str: Any) -> Optional[float]:
    """Parse '1.7 - Buy' -> 1.7 (1=Strong Buy .. 5=Sell)."""
    if not rating_str:
        return None
    try:
        return float(str(rating_str).split("-")[0].strip())
    except (ValueError, IndexError):
        return None


def _fetch_v7_chunk(chunk: List[str], retried: bool = False) -> Dict[str, Dict[str, Any]]:
    sess, crumb = _get_yf_session_and_crumb(force_refresh=retried)
    encoded = quote(",".join(chunk), safe=",")
    url = f"https://query1.finance.yahoo.com/v7/finance/quote?symbols={encoded}&crumb={quote(crumb)}"
    resp = sess.get(url, timeout=14)
    if resp.status_code in (401, 403) and not retried:
        return _fetch_v7_chunk(chunk, retried=True)
    resp.raise_for_status()
    rows = (resp.json().get("quoteResponse") or {}).get("result") or []
    return {r["symbol"]: r for r in rows if r.get("symbol")}


def fetch_yahoo_fundamentals_batch_sync(
    symbols: List[str],
    force: bool = False,
    ttl_sec: float = 120.0,
) -> Dict[str, Dict[str, Any]]:
    """Fetch live v7/finance/quote rows for arbitrary symbols in 50-symbol concurrent chunks."""
    uniq = list(dict.fromkeys(symbols))
    cache_key = f"v7:{len(uniq)}:{hash(tuple(sorted(uniq)))}"
    if not force:
        cached = _BATCH_CACHE.get(cache_key)
        if cached and (time.time() - cached[0]) < ttl_sec:
            return cached[1]

    # Warm crumb once before fanning out across worker threads
    try:
        _get_yf_session_and_crumb(force_refresh=False)
    except Exception:
        return {}

    chunks = [uniq[i:i + 50] for i in range(0, len(uniq), 50)]
    futures = [_POOL.submit(_fetch_v7_chunk, ch, False) for ch in chunks]
    out: Dict[str, Dict[str, Any]] = {}
    for fut in futures:
        try:
            out.update(fut.result(timeout=18))
        except Exception:
            continue

    if out:
        _BATCH_CACHE[cache_key] = (time.time(), out)
    return out


def fetch_stock_fundamentals_sync(symbol: str, force: bool = False) -> Dict[str, Any]:
    """
    Fetch institutional live fundamentals for ANY US or NSE symbol via Yahoo v10/quoteSummary
    combined with v7 quote valuation fields. Zero fake/hardcoded numbers.
    """
    sym = symbol.upper().strip()
    if sym.startswith("^") or "=" in sym:
        return {"available": False, "symbol": sym, "reason": "Fundamentals apply to equities and ETFs."}

    if not force:
        cached = _QS_CACHE.get(sym)
        if cached and (time.time() - cached[0]) < 300.0:
            return cached[1]

    try:
        sess, crumb = _get_yf_session_and_crumb(force_refresh=False)
        enc_sym = quote(sym, safe="")
        v7_map = fetch_yahoo_fundamentals_batch_sync([sym], force=force, ttl_sec=60.0)
        q7 = v7_map.get(sym, {})

        url = (
            f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{enc_sym}"
            f"?modules=financialData,defaultKeyStatistics,summaryDetail,summaryProfile,majorHoldersBreakdown&crumb={quote(crumb)}"
        )
        r = sess.get(url, timeout=12)
        if r.status_code in (401, 403):
            sess, crumb = _get_yf_session_and_crumb(force_refresh=True)
            url = (
                f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{enc_sym}"
                f"?modules=financialData,defaultKeyStatistics,summaryDetail,summaryProfile,majorHoldersBreakdown&crumb={quote(crumb)}"
            )
            r = sess.get(url, timeout=12)

        fd: Dict[str, Any] = {}
        ks: Dict[str, Any] = {}
        sd: Dict[str, Any] = {}
        sp: Dict[str, Any] = {}
        mh: Dict[str, Any] = {}
        if r.status_code == 200:
            res_list = (r.json().get("quoteSummary") or {}).get("result") or []
            if res_list:
                r0 = res_list[0]
                fd = r0.get("financialData") or {}
                ks = r0.get("defaultKeyStatistics") or {}
                sd = r0.get("summaryDetail") or {}
                sp = r0.get("summaryProfile") or {}
                mh = r0.get("majorHoldersBreakdown") or {}

        price = _safe_float(q7.get("regularMarketPrice")) or _safe_float(fd.get("currentPrice"))
        target_mean = _safe_float(fd.get("targetMeanPrice"))
        target_high = _safe_float(fd.get("targetHighPrice"))
        target_low = _safe_float(fd.get("targetLowPrice"))
        upside_pct = (
            round(((target_mean - price) / price) * 100.0, 2)
            if (price and price > 0 and target_mean and target_mean > 0)
            else None
        )

        trailing_pe = _safe_float(q7.get("trailingPE")) or _safe_float(sd.get("trailingPE"))
        forward_pe = _safe_float(q7.get("forwardPE")) or _safe_float(sd.get("forwardPE"))
        roe = _safe_float(fd.get("returnOnEquity"))
        roa = _safe_float(fd.get("returnOnAssets"))
        rev_g = _safe_float(fd.get("revenueGrowth"))
        earn_g = _safe_float(fd.get("earningsGrowth"))
        profit_m = _safe_float(fd.get("profitMargins"))
        op_m = _safe_float(fd.get("operatingMargins"))
        div_y = _safe_float(sd.get("dividendYield"))
        if div_y is None:
            raw_dy = _safe_float(q7.get("dividendYield"))
            div_y = (raw_dy / 100.0) if (raw_dy is not None and raw_dy > 0.25) else raw_dy

        inst_h = _safe_float(ks.get("heldPercentInstitutions") or mh.get("institutionsPercentHeld"))
        ins_h = _safe_float(ks.get("heldPercentInsiders") or mh.get("insidersPercentHeld"))
        sh_f = _safe_float(ks.get("shortPercentOfFloat"))

        us_m = US_SYMBOL_LOOKUP.get(sym)
        in_m = SYMBOL_LOOKUP.get(sym)
        payload = {
            "available": bool(price or trailing_pe or target_mean or sp.get("sector")),
            "source": "Yahoo Finance Live Institutional Data",
            "symbol": sym,
            "currency": q7.get("currency") or ("INR" if sym.endswith(".NS") else "USD"),
            "sector": sp.get("sector") or (us_m["sector"] if us_m else None) or (in_m.get("sector_name") if in_m else None),
            "industry": sp.get("industry"),
            "website": sp.get("website"),
            "price": round(price, 2) if price is not None else None,
            "market_cap": _safe_float(q7.get("marketCap")) or _safe_float(sd.get("marketCap")),
            "trailing_pe": round(trailing_pe, 2) if trailing_pe is not None else None,
            "forward_pe": round(forward_pe, 2) if forward_pe is not None else None,
            "price_to_book": _round_opt(_safe_float(q7.get("priceToBook")) or _safe_float(ks.get("priceToBook"))),
            "peg_ratio": _round_opt(_safe_float(ks.get("pegRatio"))),
            "eps_ttm": _round_opt(_safe_float(q7.get("epsTrailingTwelveMonths"))),
            "eps_forward": _round_opt(_safe_float(q7.get("epsForward"))),
            "dividend_yield_pct": round(div_y * 100.0, 2) if div_y is not None else None,
            "beta": _round_opt(_safe_float(ks.get("beta")) or _safe_float(sd.get("beta"))),
            "target_mean_price": round(target_mean, 2) if target_mean is not None else None,
            "target_high_price": round(target_high, 2) if target_high is not None else None,
            "target_low_price": round(target_low, 2) if target_low is not None else None,
            "analyst_upside_pct": upside_pct,
            "analyst_opinions": int(fd["numberOfAnalystOpinions"]["raw"])
            if isinstance(fd.get("numberOfAnalystOpinions"), dict)
            else fd.get("numberOfAnalystOpinions"),
            "recommendation_key": fd.get("recommendationKey") or q7.get("averageAnalystRating"),
            "roe_pct": round(roe * 100.0, 2) if roe is not None else None,
            "roa_pct": round(roa * 100.0, 2) if roa is not None else None,
            "revenue_growth_pct": round(rev_g * 100.0, 2) if rev_g is not None else None,
            "earnings_growth_pct": round(earn_g * 100.0, 2) if earn_g is not None else None,
            "profit_margin_pct": round(profit_m * 100.0, 2) if profit_m is not None else None,
            "operating_margin_pct": round(op_m * 100.0, 2) if op_m is not None else None,
            "free_cash_flow": _safe_float(fd.get("freeCashflow")),
            "debt_to_equity": _round_opt(_safe_float(fd.get("debtToEquity"))),
            "current_ratio": _round_opt(_safe_float(fd.get("currentRatio"))),
            "held_pct_institutions": round(inst_h * 100.0, 2) if inst_h is not None else None,
            "held_pct_insiders": round(ins_h * 100.0, 2) if ins_h is not None else None,
            "short_pct_float": round(sh_f * 100.0, 2) if sh_f is not None else None,
            "short_ratio": _round_opt(_safe_float(ks.get("shortRatio"))),
            "fifty_day_avg": _round_opt(_safe_float(q7.get("fiftyDayAverage"))),
            "two_hundred_day_avg": _round_opt(_safe_float(q7.get("twoHundredDayAverage"))),
            "week52_high": _round_opt(_safe_float(q7.get("fiftyTwoWeekHigh"))),
            "week52_low": _round_opt(_safe_float(q7.get("fiftyTwoWeekLow"))),
        }
        _QS_CACHE[sym] = (time.time(), payload)
        return payload
    except Exception as exc:
        return {"available": False, "symbol": sym, "reason": f"Live fundamentals temporarily unavailable: {exc}"}


async def fetch_stock_fundamentals(symbol: str, force: bool = False) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_stock_fundamentals_sync, symbol, force)


def score_and_classify_stock(
    sym: str,
    raw: Dict[str, Any],
    spark_quote: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Derive P/E potential, valuation tier, technical trend, RVOL, and recommendation
    buckets strictly from real live market/fundamental data.
    """
    price = _safe_float(raw.get("regularMarketPrice")) or (float(spark_quote["price"]) if spark_quote and spark_quote.get("price") else None)
    if price is None or price <= 0:
        return None

    prev_close = _safe_float(raw.get("regularMarketPreviousClose")) or (spark_quote or {}).get("prev_close")
    pct_change = _safe_float(raw.get("regularMarketChangePercent"))
    if pct_change is None:
        pct_change = float((spark_quote or {}).get("pct_change", 0.0) or 0.0)

    day_high = _safe_float(raw.get("regularMarketDayHigh")) or float((spark_quote or {}).get("day_high", price) or price)
    day_low = _safe_float(raw.get("regularMarketDayLow")) or float((spark_quote or {}).get("day_low", price) or price)
    rng_pct = ((day_high - day_low) / day_low * 100.0) if day_low > 0 else float((spark_quote or {}).get("intraday_range_pct", 0.0) or 0.0)

    h52 = _safe_float(raw.get("fiftyTwoWeekHigh")) or day_high
    l52 = _safe_float(raw.get("fiftyTwoWeekLow")) or day_low
    h52 = max(h52, price)
    l52 = min(l52, price) if l52 > 0 else price
    pct_from_low = ((price - l52) / l52 * 100.0) if l52 > 0 else 0.0
    pct_from_high = ((price - h52) / h52 * 100.0) if h52 > 0 else 0.0
    span52 = max(0.01, h52 - l52)
    pos_52w = max(0.0, min(100.0, ((price - l52) / span52) * 100.0))

    dma50 = _safe_float(raw.get("fiftyDayAverage"))
    dma200 = _safe_float(raw.get("twoHundredDayAverage"))
    above_50 = (price >= dma50) if (dma50 and dma50 > 0) else None
    above_200 = (price >= dma200) if (dma200 and dma200 > 0) else None
    golden_cross = (dma50 > dma200) if (dma50 and dma200 and dma200 > 0) else None
    pct_vs_50 = round(((price - dma50) / dma50) * 100.0, 2) if (dma50 and dma50 > 0) else None
    pct_vs_200 = round(((price - dma200) / dma200) * 100.0, 2) if (dma200 and dma200 > 0) else None

    vol = _safe_float(raw.get("regularMarketVolume")) or 0.0
    avg_vol = _safe_float(raw.get("averageDailyVolume3Month")) or 0.0
    rvol = round(vol / avg_vol, 2) if (vol > 0 and avg_vol > 0) else None

    trailing_pe = _safe_float(raw.get("trailingPE"))
    forward_pe = _safe_float(raw.get("forwardPE"))
    pb = _safe_float(raw.get("priceToBook"))
    mcap = _safe_float(raw.get("marketCap"))
    eps_ttm = _safe_float(raw.get("epsTrailingTwelveMonths"))
    eps_fwd = _safe_float(raw.get("epsForward"))

    div_raw = _safe_float(raw.get("dividendYield"))
    t_div_raw = _safe_float(raw.get("trailingAnnualDividendYield"))
    div_yield_pct = None
    if div_raw is not None:
        div_yield_pct = round(
            div_raw * 100.0
            if 0 < div_raw < 0.08 and t_div_raw is not None and abs(div_raw - t_div_raw) < 0.005
            else div_raw,
            2,
        )

    pe_compression_pct = None
    if trailing_pe and forward_pe and trailing_pe > 0 and forward_pe > 0:
        pe_compression_pct = round(((trailing_pe - forward_pe) / trailing_pe) * 100.0, 1)

    eps_growth_est_pct = None
    if eps_ttm is not None and eps_fwd is not None and abs(eps_ttm) > 0.05:
        eps_growth_est_pct = round(((eps_fwd - eps_ttm) / abs(eps_ttm)) * 100.0, 1)

    peg_est = None
    if forward_pe and forward_pe > 0 and eps_growth_est_pct and eps_growth_est_pct > 2.0:
        peg_est = round(forward_pe / eps_growth_est_pct, 2)

    analyst_rating = raw.get("averageAnalystRating")
    analyst_score = _parse_analyst_score(analyst_rating)

    # Identify Region, Currency, Name, Sector, Exchange
    comm_set = set(COMMODITY_AND_INDEX_SYMBOLS)
    global_name_map = {g["symbol"]: g["name"] for g in GLOBAL_WATCHLIST}
    if sym in comm_set:
        region = "COMMODITY"
        currency = "USD" if sym in ("GC=F", "SI=F", "CL=F", "BZ=F") else "INR"
        name = global_name_map.get(sym, raw.get("shortName") or sym)
        sector = "Commodities & Indices"
        exchange = raw.get("exchange") or "GLOBAL"
    elif sym in US_SYMBOL_LOOKUP:
        um = US_SYMBOL_LOOKUP[sym]
        region = "US"
        currency = "USD"
        name = um["name"]
        sector = um["sector"]
        exchange = um["exchange"]
    elif sym in SYMBOL_LOOKUP:
        im = SYMBOL_LOOKUP[sym]
        region = "INDIA"
        currency = "INR"
        name = im["name"]
        sector = im["sector_name"]
        exchange = "NSE"
    else:
        region = "INDIA" if sym.endswith(".NS") or sym.endswith(".BO") else "US"
        currency = raw.get("currency") or ("INR" if region == "INDIA" else "USD")
        name = raw.get("shortName") or raw.get("longName") or sym
        sector = "ETF" if raw.get("quoteType") == "ETF" else "Global"
        exchange = raw.get("exchange") or ""

    # --- P/E Valuation Tier ---
    eff_pe = forward_pe if (forward_pe and forward_pe > 0) else trailing_pe
    if eff_pe is None or eff_pe <= 0:
        val_tier = "N/A"
    elif eff_pe <= 14.0 or (peg_est is not None and 0 < peg_est <= 0.9 and eff_pe <= 28.0):
        val_tier = "UNDERVALUED"
    elif eff_pe <= 21.0 or (peg_est is not None and 0 < peg_est <= 1.3 and eff_pe <= 32.0):
        val_tier = "ATTRACTIVE"
    elif eff_pe <= 30.0 or (peg_est is not None and 0 < peg_est <= 1.8 and eff_pe <= 38.0):
        val_tier = "FAIR"
    elif eff_pe <= 45.0:
        val_tier = "GROWTH PREMIUM"
    else:
        val_tier = "EXPENSIVE"

    # --- Composite Quantitative Potential Score (0..100, calibrated strictly) ---
    score = 38.0
    reasons: List[str] = []

    # 1. P/E & Forward Earnings Potential (max +24)
    if val_tier == "UNDERVALUED" and eff_pe is not None:
        score += 18.0
        reasons.append(f"Undervalued (P/E {round(eff_pe, 1)})")
    elif val_tier == "ATTRACTIVE" and eff_pe is not None:
        score += 13.0
        reasons.append(f"Attractive P/E ({round(eff_pe, 1)})")
    elif val_tier == "FAIR":
        score += 6.0
    elif val_tier == "GROWTH PREMIUM":
        score -= 2.0
    elif val_tier == "EXPENSIVE" and eff_pe is not None:
        score -= 12.0
        reasons.append(f"Expensive P/E ({round(eff_pe, 1)})")

    if (
        pe_compression_pct is not None
        and pe_compression_pct >= 12.0
        and forward_pe is not None
        and 0 < forward_pe <= 35.0
    ):
        score += 6.0
        reasons.append(f"Fwd P/E -{pe_compression_pct:.0f}% vs Trailing")
    elif peg_est is not None and 0 < peg_est <= 1.1 and (eff_pe is not None and eff_pe <= 35.0):
        score += 6.0
        reasons.append(f"Low PEG est. {peg_est:.2f}")

    # 2. Trend & Moving Average Structure (max +13)
    if above_50 and above_200:
        score += 9.0
        if golden_cross:
            score += 4.0
            reasons.append("Golden Cross (50>200 DMA)")
        else:
            reasons.append("Above 50 & 200 DMA")
    elif above_200 and not above_50:
        score += 4.0
        reasons.append("Pullback above 200 DMA")
    elif above_50 is False and above_200 is False:
        score -= 6.0

    # 3. Analyst Consensus (max +11)
    if analyst_score is not None:
        if analyst_score <= 1.6:
            score += 11.0
            reasons.append(f"Analyst: {analyst_rating}")
        elif analyst_score <= 2.2:
            score += 7.0
            reasons.append(f"Analyst: {analyst_rating}")
        elif analyst_score <= 2.6:
            score += 2.0
        elif analyst_score >= 3.4:
            score -= 8.0

    # 4. Momentum & Volume Confirmation (max +12)
    if pct_change >= 1.8:
        score += 7.0
        reasons.append(f"Momentum +{pct_change:.2f}%")
    elif pct_change >= 0.6:
        score += 3.0
    elif pct_change <= -2.5:
        score -= 4.0

    if rvol is not None and rvol >= 1.4:
        score += 5.0
        reasons.append(f"High RVOL {rvol:.2f}x")
    elif rvol is not None and rvol >= 1.1:
        score += 2.0

    # 5. 52W Positioning (Value Dip vs Breakout)
    if pct_from_low <= 18.0 and val_tier in ("UNDERVALUED", "ATTRACTIVE", "FAIR"):
        score += 7.0
        reasons.append(f"Near 52W Low (+{pct_from_low:.1f}%)")
    if pct_from_high >= -7.0 and above_50 is True and pct_change >= 0.0:
        score += 6.0
        reasons.append(f"Near 52W High ({pct_from_high:.1f}%)")

    potential_score = round(max(12.0, min(97.0, score)), 1)

    # --- Recommendation Buckets (exact user-requested categories) ---
    tags: List[str] = []

    is_breakout = (
        (pct_from_high >= -7.5 and above_50 is True and above_200 is True and pct_change >= 0.0)
        or (pct_vs_50 is not None and -1.0 <= pct_vs_50 <= 6.0 and pct_change >= 1.0 and (rvol is None or rvol >= 1.0))
        or (pct_change >= 2.2 and (rvol is None or rvol >= 1.15))
    )
    if is_breakout:
        tags.append("BREAKOUT")

    is_momentum = (
        (above_50 is True and above_200 is True and pct_change >= 0.4)
        or (pct_change >= 1.4)
        or (above_50 is True and golden_cross is True and pct_change >= 0.1)
    )
    if is_momentum:
        tags.append("MOMENTUM")

    is_52w_low = pct_from_low <= 18.0 and pct_change >= -4.5 and val_tier != "EXPENSIVE"
    if is_52w_low:
        tags.append("52W_LOW_VALUE")

    is_pe_value = (
        (forward_pe is not None and 0 < forward_pe <= 20.0)
        or (forward_pe is None and trailing_pe is not None and 0 < trailing_pe <= 18.0)
        or (peg_est is not None and 0 < peg_est <= 1.25 and eff_pe is not None and eff_pe <= 32.0)
    )
    if is_pe_value:
        tags.append("PE_VALUE")

    is_best_buy = (
        potential_score >= 76.0
        and val_tier in ("UNDERVALUED", "ATTRACTIVE", "FAIR")
        and (analyst_score is None or analyst_score <= 2.35)
    )
    if is_best_buy:
        tags.append("BEST_BUY")
    elif (
        (64.0 <= potential_score < 76.0 and val_tier != "EXPENSIVE")
        or (is_52w_low and is_pe_value and (analyst_score is None or analyst_score <= 2.5))
    ):
        tags.append("CONSIDER")

    # Primary verdict label
    if potential_score >= 84.0 and "BEST_BUY" in tags:
        recommendation = "STRONG BUY"
    elif "BEST_BUY" in tags:
        recommendation = "BEST BUY"
    elif "BREAKOUT" in tags and pct_change >= 0.5:
        recommendation = "BREAKOUT BUY"
    elif "MOMENTUM" in tags and pct_change >= 1.0:
        recommendation = "MOMENTUM BUY"
    elif "52W_LOW_VALUE" in tags and "PE_VALUE" in tags:
        recommendation = "52W LOW VALUE"
    elif "52W_LOW_VALUE" in tags:
        recommendation = "ACCUMULATE (52W)"
    elif "CONSIDER" in tags:
        recommendation = "CONSIDER"
    elif val_tier == "EXPENSIVE":
        recommendation = "AVOID / HIGH P/E"
    else:
        recommendation = "WATCH"

    return {
        "symbol": sym,
        "name": name,
        "region": region,
        "currency": currency,
        "sector": sector,
        "exchange": exchange,
        "price": round(price, 2),
        "prev_close": round(prev_close, 2) if prev_close else None,
        "pct_change": round(pct_change, 2),
        "day_high": round(day_high, 2),
        "day_low": round(day_low, 2),
        "intraday_range_pct": round(rng_pct, 2),
        "high_52w": round(h52, 2),
        "low_52w": round(l52, 2),
        "pct_from_52w_low": round(pct_from_low, 2),
        "pct_from_52w_high": round(pct_from_high, 2),
        "pos_52w_pct": round(pos_52w, 1),
        "dma50": round(dma50, 2) if dma50 else None,
        "dma200": round(dma200, 2) if dma200 else None,
        "pct_vs_50dma": pct_vs_50,
        "pct_vs_200dma": pct_vs_200,
        "above_50dma": above_50,
        "above_200dma": above_200,
        "golden_cross": golden_cross,
        "rvol": rvol,
        "volume": int(vol) if vol else None,
        "market_cap": mcap,
        "trailing_pe": round(trailing_pe, 2) if trailing_pe is not None else None,
        "forward_pe": round(forward_pe, 2) if forward_pe is not None else None,
        "pe_compression_pct": pe_compression_pct,
        "price_to_book": round(pb, 2) if pb is not None else None,
        "eps_ttm": round(eps_ttm, 2) if eps_ttm is not None else None,
        "eps_forward": round(eps_fwd, 2) if eps_fwd is not None else None,
        "eps_growth_est_pct": eps_growth_est_pct,
        "peg_est": peg_est,
        "dividend_yield_pct": div_yield_pct,
        "analyst_rating": analyst_rating,
        "analyst_score": analyst_score,
        "valuation_tier": val_tier,
        "score": potential_score,
        "tags": tags,
        "recommendation": recommendation,
        "reasons": reasons[:4],
        "sparkline": (spark_quote or {}).get("sparkline", []),
    }


def run_full_screener_sync(
    region: str = "ALL",
    quotes_map: Optional[Dict[str, Dict[str, Any]]] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """Build full live P/E & potential screener across NSE + 250+ US + Commodities."""
    reg = (region or "ALL").upper()
    if reg not in ("ALL", "INDIA", "US", "COMMODITY"):
        reg = "ALL"

    if not force:
        cached = _FULL_CACHE.get(reg)
        if cached and (time.time() - cached[0]) < 120.0:
            return cached[1]

    if reg == "US":
        universe = list(ALL_US_SYMBOLS)
    elif reg == "INDIA":
        universe = list(ALL_STOCK_SYMBOLS)
    elif reg == "COMMODITY":
        universe = list(COMMODITY_AND_INDEX_SYMBOLS)
    else:
        universe = list(dict.fromkeys(ALL_US_SYMBOLS + ALL_STOCK_SYMBOLS + COMMODITY_AND_INDEX_SYMBOLS))

    v7_data = fetch_yahoo_fundamentals_batch_sync(universe, force=force, ttl_sec=120.0)
    items: List[Dict[str, Any]] = []
    for sym in universe:
        raw = v7_data.get(sym, {})
        sq = (quotes_map or {}).get(sym)
        if not raw and not sq:
            continue
        row = score_and_classify_stock(sym, raw, sq)
        if row:
            items.append(row)

    items.sort(key=lambda x: x["score"], reverse=True)

    def by_tag(t: str) -> List[Dict[str, Any]]:
        return [x for x in items if t in x["tags"]]
    best_buy = sorted(
        by_tag("BEST_BUY"),
        key=lambda x: (-x["score"], x["forward_pe"] if x["forward_pe"] and x["forward_pe"] > 0 else (x["trailing_pe"] or 999.0)),
    )
    breakout = sorted(by_tag("BREAKOUT"), key=lambda x: (x["pct_change"], x["score"]), reverse=True)
    momentum = sorted(by_tag("MOMENTUM"), key=lambda x: x["pct_change"], reverse=True)
    low52 = sorted(by_tag("52W_LOW_VALUE"), key=lambda x: (x["pct_from_52w_low"], -x["score"]))
    pe_value = sorted(
        by_tag("PE_VALUE"),
        key=lambda x: (x["forward_pe"] if x["forward_pe"] and x["forward_pe"] > 0 else (x["trailing_pe"] or 999.0)),
    )
    consider = sorted(by_tag("CONSIDER"), key=lambda x: x["score"], reverse=True)

    sectors_avail = sorted({x["sector"] for x in items if x.get("sector")})
    out = {
        "region": reg,
        "count": len(items),
        "universe_counts": {
            "india_nse": len(ALL_STOCK_SYMBOLS),
            "us_equities_etfs": len(ALL_US_SYMBOLS),
            "commodities_indices": len(COMMODITY_AND_INDEX_SYMBOLS),
            "total_catalog": len(ALL_STOCK_SYMBOLS) + len(ALL_US_SYMBOLS) + len(COMMODITY_AND_INDEX_SYMBOLS),
        },
        "summary": {
            "best_buy_count": len(best_buy),
            "breakout_count": len(breakout),
            "momentum_count": len(momentum),
            "low52_count": len(low52),
            "pe_value_count": len(pe_value),
            "consider_count": len(consider),
            "us_count": sum(1 for x in items if x["region"] == "US"),
            "india_count": sum(1 for x in items if x["region"] == "INDIA"),
        },
        "top_picks": {
            "best_buy": best_buy[:6],
            "breakout": breakout[:6],
            "momentum": momentum[:6],
            "low52": low52[:6],
            "pe_value": pe_value[:6],
            "consider": consider[:6],
        },
        "sectors": sectors_avail,
        "us_sectors": US_SECTORS,
        "items": items,
    }
    _FULL_CACHE[reg] = (time.time(), out)
    return out


async def run_full_screener(
    region: str = "ALL",
    quotes_map: Optional[Dict[str, Dict[str, Any]]] = None,
    force: bool = False,
) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, run_full_screener_sync, region, quotes_map, force)
