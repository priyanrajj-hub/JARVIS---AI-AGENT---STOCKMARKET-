"""
Indian Market Intelligence Feeds:
  1. Tickertape Public Market Mood Index (MMI) with full sub-indicators
  2. Tickertape Equity Intelligence (/info, /peers?tab=valuation, /holdings 6Q)
  3. Tickertape Live NSE Screener (POST /screener/query)
  4. Moneycontrol Public Market & Buzzing Stocks RSS Feeds
All feeds use public endpoints with short TTL caching, circuit breakers, and
graceful fallbacks so offline/rate-limited environments never break core APIs.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from curl_cffi import requests as cffi_requests

_MMI_CACHE: Tuple[float, Dict[str, Any]] | None = None
_MC_RSS_CACHE: Tuple[float, List[Dict[str, Any]]] | None = None
_TT_STOCK_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_TT_SCREENER_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_TT_CIRCUIT: Dict[str, float] = {}
_TT_HEADERS = {
    "Accept": "application/json",
    "Origin": "https://www.tickertape.in",
    "Referer": "https://www.tickertape.in/",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
}

# Verified Tickertape security IDs for liquid NSE stocks (skips /search & <3-char 400s).
_TT_KNOWN_SIDS: Dict[str, str] = {
    "ADANIENT": "ADEL", "ADANIPORTS": "APSE", "APOLLOHOSP": "APLH", "ASIANPAINT": "ASPN",
    "AXISBANK": "AXBK", "BAJAJ-AUTO": "BAJA", "BAJAJFINSV": "BJFS", "BAJFINANCE": "BJFN",
    "BEL": "BAJE", "BHARTIARTL": "BRTI", "BPCL": "BPCL", "BRITANNIA": "BRIT",
    "CIPLA": "CIPL", "COALINDIA": "COAL", "DIVISLAB": "DIVI", "DRREDDY": "REDY",
    "EICHERMOT": "EICH", "GRASIM": "GRAS", "HAL": "HIAE", "HCLTECH": "HCLT",
    "HDFCBANK": "HDBK", "HDFCLIFE": "HDFL", "HEROMOTOCO": "HROM", "HINDALCO": "HALC",
    "HINDUNILVR": "HLL", "ICICIBANK": "ICBK", "INDUSINDBK": "INBK", "INFY": "INFY",
    "ITC": "ITC", "JSWSTEEL": "JSTL", "KOTAKBANK": "KTKM", "LT": "LART",
    "M&M": "MAHM", "MARUTI": "MRTI", "NESTLEIND": "NEST", "NTPC": "NTPC",
    "ONGC": "ONGC", "POWERGRID": "PGRD", "RELIANCE": "RELI", "SBILIFE": "SBIL",
    "SBIN": "SBI", "SUNPHARMA": "SUN", "TATAMOTORS": "TAMO", "TATAPOWER": "TTPW",
    "TATASTEEL": "TISC", "TCS": "TCS", "TECHM": "TEML", "TITAN": "TITN",
    "TRENT": "TREN", "ULTRACEMCO": "ULTC", "WIPRO": "WIPR",
}

_BULL_WORDS = {
    "surge", "rally", "jump", "gain", "soar", "beat", "profit", "growth", "upgrade",
    "buy", "bullish", "breakout", "record", "high", "strong", "wins", "order", "expansion",
    "dividend", "outperform", "rise", "rises", "positive", "boost",
}
_BEAR_WORDS = {
    "fall", "drop", "plunge", "slump", "loss", "miss", "downgrade", "sell", "bearish",
    "crash", "weak", "cut", "warning", "probe", "penalty", "decline", "low", "risk",
    "lawsuit", "debt", "slide", "falls", "negative", "concern",
}


def _opt_round(val: Any, ndigits: int = 2) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return round(f, ndigits) if f == f else None
    except (TypeError, ValueError):
        return None


def _score_headline(title: str) -> str:
    words = set(title.lower().replace(",", "").replace(".", "").split())
    b = len(words & _BULL_WORDS)
    s = len(words & _BEAR_WORDS)
    if b > s:
        return "BULLISH"
    if s > b:
        return "BEARISH"
    return "NEUTRAL"


def classify_mmi_zone(val: float) -> str:
    if val < 30.0:
        return "Extreme Fear"
    if val < 50.0:
        return "Fear"
    if val < 70.0:
        return "Greed"
    return "Extreme Greed"


def _tt_request_json(
    method: str,
    url: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 6,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Request Tickertape JSON via curl_cffi, with urllib fallback and diagnostic status."""
    last_err: Optional[str] = None
    headers = {**_TT_HEADERS, "Content-Type": "application/json"} if payload is not None else _TT_HEADERS
    try:
        if method == "POST":
            r = cffi_requests.post(url, impersonate="chrome", headers=headers, json=payload, timeout=timeout)
        else:
            r = cffi_requests.get(url, impersonate="chrome", headers=headers, timeout=timeout)
        if r.status_code == 200:
            res = r.json()
            if isinstance(res, dict):
                return res, None
        last_err = f"cffi_http_{r.status_code}"
    except Exception as exc:
        last_err = f"cffi_{type(exc).__name__}"

    # Secondary attempt with stdlib urllib (avoids Linux TLS/impersonation mismatches)
    try:
        data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                res2 = json.loads(resp.read().decode("utf-8"))
                if isinstance(res2, dict):
                    return res2, None
            last_err = f"{last_err};urllib_http_{resp.status}"
    except urllib.error.HTTPError as exc:
        last_err = f"{last_err};urllib_http_{exc.code}"
    except Exception as exc:
        last_err = f"{last_err};urllib_{type(exc).__name__}"
    return None, last_err


def _build_tt_screener_match(
    sort_field: str,
    max_pe: Optional[float] = None,
    min_roe: Optional[float] = None,
    min_mcap: Optional[float] = None,
    sector: Optional[str] = None,
) -> Dict[str, Any]:
    """Build Tickertape screener `match` filter using its real g/l range & list-sector syntax."""
    match: Dict[str, Any] = {}
    if max_pe is not None and max_pe > 0:
        match["apef"] = {"g": 0, "l": float(max_pe)}
    elif sort_field == "apef":
        match["apef"] = {"g": 0}
    if min_roe is not None:
        match["roe"] = {"g": float(min_roe)}
    if min_mcap is not None and min_mcap > 0:
        match["mrktCapf"] = {"g": float(min_mcap)}
    if sector and sector.upper() != "ALL":
        match["sector"] = [sector]
    return match


def fetch_tickertape_mmi_sync() -> Dict[str, Any]:
    """Fetch India Market Mood Index (MMI) + sub-indicators from Tickertape public API."""
    global _MMI_CACHE
    if _MMI_CACHE and (time.time() - _MMI_CACHE[0]) < 180.0:
        return _MMI_CACHE[1]
    if time.time() < _TT_CIRCUIT.get("mmi", 0.0):
        return _MMI_CACHE[1] if _MMI_CACHE else {"available": False, "value": None, "zone": "Unavailable", "source": "Tickertape MMI"}

    payload, err = _tt_request_json("GET", "https://api.tickertape.in/mmi/now", timeout=5)
    if payload:
        data = payload.get("data") or payload
        cur = float(data.get("indicator") or data.get("currentValue") or 50.0)
        last_day_obj = data.get("lastDay")
        last_week_obj = data.get("lastWeek")
        last_month_obj = data.get("lastMonth")
        last_day = float(last_day_obj.get("indicator", cur) if isinstance(last_day_obj, dict) else (last_day_obj or cur))
        last_week = float(last_week_obj.get("indicator", cur) if isinstance(last_week_obj, dict) else (last_week_obj or cur))
        last_month = float(last_month_obj.get("indicator", cur) if isinstance(last_month_obj, dict) else (last_month_obj or cur))
        out: Dict[str, Any] = {
            "available": True,
            "value": round(cur, 1),
            "raw": _opt_round(data.get("raw"), 1),
            "zone": classify_mmi_zone(cur),
            "last_day": round(last_day, 1),
            "last_week": round(last_week, 1),
            "last_month": round(last_month, 1),
            "change_vs_day": round(cur - last_day, 1),
            "change_vs_week": round(cur - last_week, 1),
            "trend": "RISING" if cur > last_week + 1.5 else ("FALLING" if cur < last_week - 1.5 else "STEADY"),
            "date": data.get("date"),
            "components": {
                "fii": _opt_round(data.get("fii"), 0),
                "skew": _opt_round(data.get("skew"), 2),
                "momentum": _opt_round(data.get("momentum"), 2),
                "gold_on_nifty": _opt_round(data.get("goldOnNifty"), 4),
                "vix": _opt_round(data.get("vix"), 2),
                "trin": _opt_round(data.get("trin"), 2),
                "nifty": _opt_round(data.get("nifty"), 2),
                "fma": _opt_round(data.get("fma"), 2),
                "sma": _opt_round(data.get("sma"), 2),
            },
            "source": "Tickertape MMI",
        }
        _MMI_CACHE = (time.time(), out)
        return out
    _TT_CIRCUIT["mmi"] = time.time() + 45.0
    return _MMI_CACHE[1] if _MMI_CACHE else {"available": False, "value": None, "zone": "Unavailable", "source": "Tickertape MMI", "upstream_error": err}


def _tt_get_json(url: str, timeout: int = 5) -> Optional[Dict[str, Any]]:
    data, _ = _tt_request_json("GET", url, timeout=timeout)
    return data


def _extract_holding_snapshot(row: Dict[str, Any]) -> Dict[str, Any]:
    d = row.get("data") or {}
    return {
        "date": str(row.get("date") or "")[:10],
        "promoter_pct": _opt_round(d.get("pmPctT"), 2),
        "pledged_pct": _opt_round(d.get("pmPctP"), 2),
        "fii_pct": _opt_round(d.get("fiPctT"), 2),
        "dii_pct": _opt_round(d.get("diPctT"), 2),
        "mf_pct": _opt_round(d.get("mfPctT"), 2),
        "insurance_pct": _opt_round(d.get("isPctT"), 2),
        "retail_pct": _opt_round(d.get("rhPctT"), 2),
    }


def _fallback_nse_stock_payload(symbol: str, upstream_error: Optional[str]) -> Dict[str, Any]:
    """Fallback using live Screener.in + Yahoo Finance when Tickertape blocks cloud egress."""
    from .screener_engine import fetch_stock_fundamentals_sync
    from .screener_tools import fetch_screener_sync

    clean = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    sc = fetch_screener_sync(symbol)
    yf = fetch_stock_fundamentals_sync(symbol)
    if not sc.get("available") and not yf.get("available"):
        return {"available": False, "symbol": symbol, "upstream_error": upstream_error}

    sh = sc.get("shareholding") or {}
    def _parse_pct(s: Any) -> Optional[float]:
        if s is None:
            return None
        try:
            return round(float(str(s).replace("%", "").replace(",", "").strip()), 2)
        except ValueError:
            return None

    mcap_cr = round(float(yf["market_cap"]) / 1e7, 0) if yf.get("market_cap") else None
    peers = []
    for p in (sc.get("peers") or [])[:6]:
        pname = str(p.get("name") or "")
        peers.append({
            "ticker": pname,
            "symbol": "",
            "name": pname,
            "ttm_pe": _parse_pct(p.get("pe")),
            "pb": None,
            "div_yield_pct": _parse_pct(p.get("div_yield")),
            "is_current": clean.lower() in pname.lower(),
            "url": sc.get("url") or "",
        })
    return {
        "available": True,
        "fallback_used": True,
        "upstream_error": upstream_error,
        "symbol": symbol,
        "ticker": clean,
        "sid": _TT_KNOWN_SIDS.get(clean, ""),
        "name": clean,
        "sector": yf.get("sector") or "",
        "market_cap_cr": mcap_cr,
        "price": yf.get("price"),
        "url": sc.get("url") or "",
        "ratios": {
            "last_price": yf.get("price"),
            "market_cap_cr": mcap_cr,
            "ttm_pe": yf.get("trailing_pe"),
            "pe": yf.get("trailing_pe"),
            "pb": yf.get("price_to_book"),
            "roe_pct": yf.get("roe_pct"),
            "eps": yf.get("eps_ttm"),
            "div_yield_pct": yf.get("dividend_yield_pct"),
            "beta": yf.get("beta"),
            "shareholders": sh.get("No. of Shareholders"),
        },
        "peers": peers,
        "holdings_history": [],
        "holdings_qoq": {
            "quarter": sc.get("quarterly_period") or "Latest",
            "promoter_pct": _parse_pct(sh.get("Promoters")),
            "fii_pct": _parse_pct(sh.get("FIIs")),
            "dii_pct": _parse_pct(sh.get("DIIs")),
            "retail_pct": _parse_pct(sh.get("Public")),
        } if sh else {},
        "source": "Screener.in + Yahoo NSE Fallback",
        "note": "Tickertape stock API unreachable from this server egress; showing live Screener.in & Yahoo NSE data.",
    }


def fetch_tickertape_stock_sync(symbol: str, allow_fallback: bool = False) -> Dict[str, Any]:
    """
    Fetch rich public Tickertape equity intelligence for an NSE stock:
      - Fast verified NSE->SID map (falls back to /search for unmapped tickers)
      - /stocks/info/{sid} -> ratios vs industry P/E, P/B, DivYield, MCap rank, shareholders, 4w/52w perf
      - /stocks/peers/{sid}?tab=valuation -> peer valuation comparison
      - /stocks/holdings/{sid} -> 6-quarter shareholding history & QoQ institutional flow deltas
    """
    clean = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    if not clean or clean.startswith("^") or "=" in clean or "-" in clean or (not symbol.upper().endswith((".NS", ".BO")) and "." in symbol):
        return {"available": False, "symbol": symbol}
    if not symbol.upper().endswith((".NS", ".BO")):
        return {"available": False, "symbol": symbol, "reason": "Tickertape covers Indian NSE/BSE stocks."}

    cached = _TT_STOCK_CACHE.get(clean)
    if cached and (time.time() - cached[0]) < 300.0:
        return cached[1]
    if time.time() < _TT_CIRCUIT.get("stock", 0.0):
        return _fallback_nse_stock_payload(symbol, "circuit_open") if allow_fallback else {"available": False, "symbol": symbol, "upstream_error": "circuit_open"}

    sid = _TT_KNOWN_SIDS.get(clean, "")
    match: Optional[Dict[str, Any]] = None
    last_err: Optional[str] = None
    if not sid:
        if len(clean) < 3:
            return _fallback_nse_stock_payload(symbol, "short_ticker_unmapped") if allow_fallback else {"available": False, "symbol": symbol}
        search_json, last_err = _tt_request_json(
            "GET",
            f"https://api.tickertape.in/search?text={quote(clean)}&types=stock&pageNumber=0",
            timeout=5,
        )
        if not search_json:
            _TT_CIRCUIT["stock"] = time.time() + 30.0
            return _fallback_nse_stock_payload(symbol, last_err) if allow_fallback else {"available": False, "symbol": symbol, "upstream_error": last_err}
        items = (search_json.get("data") or {}).get("stocks") or []
        match = next((it for it in items if (it.get("ticker") or "").upper() == clean), items[0] if items else None)
        if not match:
            return _fallback_nse_stock_payload(symbol, "not_found") if allow_fallback else {"available": False, "symbol": symbol}
        sid = str(match.get("sid") or "").strip()

    if not sid:
        return _fallback_nse_stock_payload(symbol, "missing_sid") if allow_fallback else {"available": False, "symbol": symbol}

    quote_info = (match or {}).get("quote") or {}
    slug = str((match or {}).get("slug") or "")
    out: Dict[str, Any] = {
        "available": True,
        "fallback_used": False,
        "symbol": symbol,
        "ticker": (match or {}).get("ticker", clean),
        "sid": sid,
        "name": (match or {}).get("name", clean),
        "sector": (match or {}).get("sector", ""),
        "market_cap_cr": _opt_round((match or {}).get("marketCap"), 2),
        "price": _opt_round(quote_info.get("price"), 2),
        "url": f"https://www.tickertape.in{slug}" if slug.startswith("/") else "",
        "ratios": {},
        "peers": [],
        "holdings_history": [],
        "holdings_qoq": {},
        "source": "Tickertape Live API",
    }

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_info = pool.submit(_tt_request_json, "GET", f"https://api.tickertape.in/stocks/info/{quote(sid)}", None, 5)
        f_peers = pool.submit(_tt_request_json, "GET", f"https://api.tickertape.in/stocks/peers/{quote(sid)}?tab=valuation", None, 5)
        f_hold = pool.submit(_tt_request_json, "GET", f"https://api.tickertape.in/stocks/holdings/{quote(sid)}", None, 5)
        (info_json, info_err), (peers_json, _), (hold_json, _) = f_info.result(), f_peers.result(), f_hold.result()

    if not info_json and not peers_json and not hold_json:
        _TT_CIRCUIT["stock"] = time.time() + 30.0
        return _fallback_nse_stock_payload(symbol, info_err) if allow_fallback else {"available": False, "symbol": symbol, "upstream_error": info_err}

    if info_json and isinstance(info_json.get("data"), dict):
        d_info = info_json["data"]
        meta = d_info.get("info") or {}
        rat = d_info.get("ratios") or {}
        slug2 = str(d_info.get("slug") or slug)
        if slug2.startswith("/"):
            out["url"] = f"https://www.tickertape.in{slug2}"
        out["name"] = meta.get("name") or out["name"]
        out["ticker"] = meta.get("ticker") or out["ticker"]
        out["sector"] = meta.get("sector") or out["sector"]
        out["description"] = str(meta.get("description") or "")[:360]
        out["isin"] = d_info.get("isin") or ""
        if out["price"] is None:
            out["price"] = _opt_round(rat.get("lastPrice"), 2)
        if out["market_cap_cr"] is None:
            out["market_cap_cr"] = _opt_round(rat.get("marketCap"), 2)
        pe = _opt_round(rat.get("ttmPe") or rat.get("pe"), 2)
        ind_pe = _opt_round(rat.get("indpe"), 2)
        pe_vs_ind_pct = round(((pe - ind_pe) / ind_pe) * 100.0, 1) if (pe and ind_pe and ind_pe > 0) else None
        out["market_cap_label"] = rat.get("marketCapLabel") or ""
        out["ratios"] = {
            "last_price": _opt_round(rat.get("lastPrice"), 2),
            "market_cap_cr": _opt_round(rat.get("marketCap"), 0),
            "market_cap_rank": rat.get("mrktCapRank"),
            "shareholders": rat.get("nShareholders"),
            "ttm_pe": pe,
            "pe": _opt_round(rat.get("pe"), 2),
            "industry_pe": ind_pe,
            "pe_vs_industry_pct": pe_vs_ind_pct,
            "pb": _opt_round(rat.get("pb") or rat.get("pbr"), 2),
            "industry_pb": _opt_round(rat.get("indpb"), 2),
            "roe_pct": _opt_round(rat.get("roe"), 2),
            "eps": _opt_round(rat.get("eps"), 2),
            "div_yield_pct": _opt_round(rat.get("divYield"), 2),
            "industry_div_yield_pct": _opt_round(rat.get("inddy"), 2),
            "beta": _opt_round(rat.get("beta"), 2),
            "ret_4w_pct": _opt_round(rat.get("4wpct"), 2),
            "ret_52w_pct": _opt_round(rat.get("52wpct"), 2),
            "high_52w": _opt_round(rat.get("52wHigh"), 2),
            "low_52w": _opt_round(rat.get("52wLow"), 2),
            "vol_12m_pct": _opt_round(rat.get("12mVol"), 2),
            "risk": _opt_round(rat.get("risk"), 2),
        }

    if peers_json and isinstance(peers_json.get("data"), list):
        peers_out: List[Dict[str, Any]] = []
        for p in peers_json["data"][:8]:
            if not isinstance(p, dict):
                continue
            pr = p.get("ratios") or {}
            pslug = str(p.get("slug") or "")
            peers_out.append({
                "ticker": p.get("ticker") or "",
                "symbol": f"{p.get('ticker')}.NS" if p.get("ticker") else "",
                "name": p.get("name") or "",
                "ttm_pe": _opt_round(pr.get("ttmPe") or pr.get("apef"), 2),
                "pb": _opt_round(pr.get("pbr"), 2),
                "div_yield_pct": _opt_round(pr.get("divDps"), 2),
                "is_current": (p.get("ticker") or "").upper() == out["ticker"].upper(),
                "url": f"https://www.tickertape.in{pslug}" if pslug.startswith("/") else "",
            })
        out["peers"] = peers_out

    if hold_json and isinstance(hold_json.get("data"), list) and hold_json["data"]:
        hist = [_extract_holding_snapshot(h) for h in hold_json["data"][-6:] if isinstance(h, dict)]
        out["holdings_history"] = hist
        if len(hist) >= 2:
            prev_q, cur_q = hist[-2], hist[-1]
            def _delta(k: str) -> Optional[float]:
                a, b = prev_q.get(k), cur_q.get(k)
                return round(float(b) - float(a), 2) if (a is not None and b is not None) else None
            out["holdings_qoq"] = {
                "quarter": cur_q["date"],
                "prev_quarter": prev_q["date"],
                "promoter_pct": cur_q["promoter_pct"],
                "promoter_delta": _delta("promoter_pct"),
                "pledged_pct": cur_q["pledged_pct"],
                "fii_pct": cur_q["fii_pct"],
                "fii_delta": _delta("fii_pct"),
                "dii_pct": cur_q["dii_pct"],
                "dii_delta": _delta("dii_pct"),
                "mf_pct": cur_q["mf_pct"],
                "mf_delta": _delta("mf_pct"),
                "retail_pct": cur_q["retail_pct"],
                "retail_delta": _delta("retail_pct"),
            }
        elif hist:
            cur_q = hist[-1]
            out["holdings_qoq"] = {
                "quarter": cur_q["date"],
                "promoter_pct": cur_q["promoter_pct"],
                "pledged_pct": cur_q["pledged_pct"],
                "fii_pct": cur_q["fii_pct"],
                "dii_pct": cur_q["dii_pct"],
                "mf_pct": cur_q["mf_pct"],
                "retail_pct": cur_q["retail_pct"],
            }

    _TT_STOCK_CACHE[clean] = (time.time(), out)
    return out


_TT_ALLOWED_SORTS = {
    "mrktCapf": ("mrktCapf", -1),
    "pe_low": ("apef", 1),
    "roe": ("roe", -1),
    "epsg": ("epsg", -1),
    "divDps": ("divDps", -1),
    "pr1d": ("pr1d", -1),
    "52w_low": ("52wpct", 1),
    "52w_high": ("52wpct", -1),
}


def _fallback_nse_screener_payload(
    sort_by: str,
    max_pe: Optional[float],
    min_roe: Optional[float],
    min_mcap: Optional[float],
    sector: Optional[str],
    capped: int,
    upstream_error: Optional[str],
) -> Dict[str, Any]:
    """Live Yahoo Finance NSE fallback when Tickertape screener blocks cloud egress."""
    try:
        from .screener_engine import run_full_screener_sync
        data = run_full_screener_sync(region="INDIA", force=False)
        rows = list(data.get("items") or [])
    except Exception:
        rows = []

    items: List[Dict[str, Any]] = []
    for x in rows:
        mcap_cr = round(float(x["market_cap"]) / 1e7, 0) if x.get("market_cap") else None
        pe = x.get("trailing_pe")
        if max_pe is not None and max_pe > 0 and (pe is None or pe <= 0 or pe > max_pe):
            continue
        if min_mcap is not None and min_mcap > 0 and (mcap_cr is None or mcap_cr < min_mcap):
            continue
        if sector and sector.upper() != "ALL" and x.get("sector", "").lower() != sector.lower():
            continue
        ticker = str(x.get("symbol") or "").replace(".NS", "").replace(".BO", "")
        items.append({
            "sid": _TT_KNOWN_SIDS.get(ticker, ""),
            "ticker": ticker,
            "symbol": x.get("symbol"),
            "name": x.get("name") or ticker,
            "sector": x.get("sector") or "Equity",
            "price": x.get("price"),
            "pct_change": x.get("pct_change"),
            "market_cap_cr": mcap_cr,
            "pe": pe,
            "pb": x.get("price_to_book"),
            "roe_pct": None,
            "eps_growth_pct": None,
            "div_yield_pct": x.get("dividend_yield_pct"),
            "ret_52w_pct": x.get("pct_from_52w_low"),
            "url": f"https://www.screener.in/company/{quote(ticker)}/consolidated/",
        })

    def _sk(it: Dict[str, Any]) -> float:
        if sort_by == "pe_low":
            return -(it["pe"] if it["pe"] and it["pe"] > 0 else 99999.0)
        if sort_by == "divDps":
            return float(it["div_yield_pct"] or 0.0)
        if sort_by == "pr1d":
            return float(it["pct_change"] or 0.0)
        if sort_by == "52w_low":
            return -float(it["ret_52w_pct"] if it["ret_52w_pct"] is not None else 999.0)
        if sort_by == "52w_high":
            return float(it["ret_52w_pct"] or -999.0)
        return float(it["market_cap_cr"] or 0.0)

    items.sort(key=_sk, reverse=True)
    note = "Tickertape Screener API blocked from cloud egress — showing live Yahoo Finance NSE stocks."
    if min_roe is not None:
        note += " (ROE/EPS Growth filters unavailable in fallback mode.)"
    return {
        "available": bool(items),
        "fallback_used": True,
        "upstream_error": upstream_error,
        "source": "NSE Live Fallback (Yahoo Finance)",
        "note": note,
        "sort_by": sort_by,
        "count": len(items[:capped]),
        "sectors": sorted({it["sector"] for it in items if it.get("sector")}),
        "items": items[:capped],
    }


def fetch_tickertape_screener_sync(
    sort_by: str = "mrktCapf",
    max_pe: Optional[float] = None,
    min_roe: Optional[float] = None,
    min_mcap: Optional[float] = None,
    sector: Optional[str] = None,
    count: int = 80,
) -> Dict[str, Any]:
    """Query the live Tickertape NSE stock screener API (with Yahoo NSE fallback if cloud-blocked)."""
    sort_field, sort_order = _TT_ALLOWED_SORTS.get(sort_by, ("mrktCapf", -1))
    capped = max(5, min(150, int(count)))
    cache_key = f"{sort_field}:{sort_order}:{max_pe}:{min_roe}:{min_mcap}:{sector}:{capped}"
    cached = _TT_SCREENER_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < 180.0:
        return cached[1]
    if time.time() < _TT_CIRCUIT.get("screener", 0.0):
        return _fallback_nse_screener_payload(sort_by, max_pe, min_roe, min_mcap, sector, capped, "circuit_open")

    match = _build_tt_screener_match(sort_field, max_pe=max_pe, min_roe=min_roe, min_mcap=min_mcap, sector=sector)
    body = {
        "match": match,
        "sortBy": sort_field,
        "sortOrder": sort_order,
        "project": ["ticker", "name", "lastPrice", "apef", "pr1d", "pbr", "roe", "divDps", "mrktCapf", "52wpct", "epsg"],
        "offset": 0,
        "count": capped,
    }
    resp_json, err = _tt_request_json("POST", "https://api.tickertape.in/screener/query", payload=body, timeout=8)
    if resp_json:
        raw_list = (resp_json.get("data") or {}).get("results") or []
        items: List[Dict[str, Any]] = []
        for entry in raw_list:
            stk = entry.get("stock") or {}
            info = stk.get("info") or {}
            ar = stk.get("advancedRatios") or {}
            ticker = str(info.get("ticker") or "").strip()
            if not ticker:
                continue
            slug = str(stk.get("slug") or "")
            items.append({
                "sid": entry.get("sid") or "",
                "ticker": ticker,
                "symbol": f"{ticker}.NS",
                "name": info.get("name") or ticker,
                "sector": info.get("sector") or "Equity",
                "price": _opt_round(ar.get("lastPrice"), 2),
                "pct_change": _opt_round(ar.get("pr1d"), 2),
                "market_cap_cr": _opt_round(ar.get("mrktCapf"), 0),
                "pe": _opt_round(ar.get("apef"), 2),
                "pb": _opt_round(ar.get("pbr"), 2),
                "roe_pct": _opt_round(ar.get("roe"), 2),
                "eps_growth_pct": _opt_round(ar.get("epsg"), 2),
                "div_yield_pct": _opt_round(ar.get("divDps"), 2),
                "ret_52w_pct": _opt_round(ar.get("52wpct"), 2),
                "url": f"https://www.tickertape.in{slug}" if slug.startswith("/") else "",
            })
        sectors_avail = sorted({it["sector"] for it in items if it.get("sector")})
        out = {
            "available": True,
            "fallback_used": False,
            "source": "Tickertape Live Screener API",
            "sort_by": sort_by,
            "count": len(items),
            "sectors": sectors_avail,
            "items": items,
        }
        _TT_SCREENER_CACHE[cache_key] = (time.time(), out)
        return out

    _TT_CIRCUIT["screener"] = time.time() + 30.0
    return _fallback_nse_screener_payload(sort_by, max_pe, min_roe, min_mcap, sector, capped, err)


def parse_moneycontrol_rss_xml(xml_text: str, category: str = "Moneycontrol Markets", limit: int = 8) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    if not xml_text or len(xml_text) > 512_000:
        return items
    upper = xml_text[:4096].upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        return items
    try:
        root = ET.fromstring(xml_text)
        for item in root.findall("./channel/item")[:limit]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            if title:
                items.append({
                    "title": title,
                    "link": link,
                    "published": pub,
                    "source": "Moneycontrol RSS",
                    "category": category,
                    "sentiment": _score_headline(title),
                })
    except Exception:
        pass
    return items


def fetch_moneycontrol_rss_sync(limit: int = 10) -> List[Dict[str, Any]]:
    """Fetch live Indian market & buzzing stock headlines from Moneycontrol public RSS feeds."""
    global _MC_RSS_CACHE
    if _MC_RSS_CACHE and (time.time() - _MC_RSS_CACHE[0]) < 180.0:
        return _MC_RSS_CACHE[1][:limit]

    feeds = [
        ("https://www.moneycontrol.com/rss/marketreports.xml", "Moneycontrol Markets"),
        ("https://www.moneycontrol.com/rss/buzzingstocks.xml", "Moneycontrol Buzzing Stocks"),
    ]
    all_items: List[Dict[str, Any]] = []
    seen = set()
    for url, cat in feeds:
        try:
            r = cffi_requests.get(url, impersonate="chrome", timeout=6)
            if r.status_code == 200 and "<rss" in r.text.lower():
                for it in parse_moneycontrol_rss_xml(r.text, category=cat, limit=8):
                    if it["title"] not in seen:
                        seen.add(it["title"])
                        all_items.append(it)
        except Exception:
            continue

    if not all_items:
        fallback_urls = [
            ("https://news.google.com/rss/search?q=site:moneycontrol.com+stock+market+nifty&hl=en-IN&gl=IN&ceid=IN:en", "Moneycontrol (via RSS Mirror)"),
            ("https://news.google.com/rss/search?q=site:tickertape.in+OR+site:screener.in+NSE+stocks&hl=en-IN&gl=IN&ceid=IN:en", "Tickertape / Screener RSS"),
        ]
        for url, cat in fallback_urls:
            try:
                r = cffi_requests.get(url, impersonate="chrome", timeout=6)
                if r.status_code == 200 and "<rss" in r.text.lower():
                    for it in parse_moneycontrol_rss_xml(r.text, category=cat, limit=6):
                        if it["title"] not in seen:
                            seen.add(it["title"])
                            all_items.append(it)
            except Exception:
                continue

    if all_items:
        _MC_RSS_CACHE = (time.time(), all_items)
    return all_items[:limit]
