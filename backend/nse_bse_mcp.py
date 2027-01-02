"""
NSE & BSE Model Context Protocol (MCP) Server & Live Exchange Bridge.

Implements a zero-dependency, serverless-friendly MCP JSON-RPC 2.0 Streamable HTTP
server (`POST /api/mcp`, `GET /api/mcp`) exposing real-time National Stock Exchange
(NSE) and Bombay Stock Exchange (BSE) tools, resources, and prompts:
  - Direct NSE official APIs via curl_cffi browser-impersonated session cookies
    (marketStatus + GIFT Nifty, allIndices, NextApi quotes, option-chain-v3 with
    PCR / Max Pain / OI walls, corporate actions, announcements, board meetings,
    gainers/losers, bulk/block deals, and upcoming IPOs).
  - BSE support: attempts `api.bseindia.com` directly first; when Akamai blocks
    datacenter requests (HTTP 403), transparently falls back to live Yahoo BSE
    (`.BO` / `^BSESN`, exchangeName=BSE), verified BSE scrip code mapping +
    Screener.in lookup, and cross-listed NSE SEBI Regulation 30 filings without
    fabricating BSE-only records.
  - Optional external Streamable HTTP MCP bridge via `NSE_BSE_MCP_URL` env var
    (for running `npx nse-bse-mcp` / `bshada/nse-bse-mcp` alongside locally).
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from curl_cffi import requests as cffi_requests

IST = timezone(timedelta(hours=5, minutes=30))

MCP_SERVER_NAME = "jarvis-nse-bse-mcp"
MCP_SERVER_VERSION = "1.0.0"
MCP_PROTOCOL_VERSION = "2025-03-26"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")

_NSE_BASE = "https://www.nseindia.com"
_BSE_API_BASE = "https://api.bseindia.com/BseIndiaAPI/api"
_NSE_HEADERS = {
    "Referer": "https://www.nseindia.com/",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}
_BSE_HEADERS = {
    "Referer": "https://www.bseindia.com/",
    "Origin": "https://www.bseindia.com",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}

_NSE_LOCK = threading.Lock()
_NSE_SESSION: Optional[Any] = None
_NSE_SESSION_TS: float = 0.0
_CACHE: Dict[str, Tuple[float, Any]] = {}
_CIRCUIT: Dict[str, float] = {}

_SYMBOL_CLEAN_RE = re.compile(r"[^A-Z0-9&-]")
_SCRIP_CODE_RE = re.compile(r"^\d{5,6}$")

# Verified NSE symbol -> BSE 6-digit scrip code map for major Indian equities
KNOWN_BSE_SCRIP_CODES: Dict[str, str] = {
    "RELIANCE": "500325",
    "TCS": "532540",
    "HDFCBANK": "500180",
    "ICICIBANK": "532174",
    "INFY": "500209",
    "BHARTIARTL": "532454",
    "SBIN": "500112",
    "LICI": "543526",
    "ITC": "500875",
    "LT": "500510",
    "HINDUNILVR": "500696",
    "BAJFINANCE": "500034",
    "KOTAKBANK": "500247",
    "AXISBANK": "532215",
    "MARUTI": "532500",
    "SUNPHARMA": "524715",
    "NTPC": "532555",
    "ONGC": "500312",
    "TATAMOTORS": "500570",
    "TATASTEEL": "500470",
    "TITAN": "500114",
    "ASIANPAINT": "500820",
    "HCLTECH": "532281",
    "WIPRO": "507685",
    "TECHM": "532755",
    "ULTRACEMCO": "532538",
    "ADANIENT": "512599",
    "ADANIPORTS": "532921",
    "ADANIPOWER": "533096",
    "ADANIGREEN": "541450",
    "POWERGRID": "532898",
    "COALINDIA": "533278",
    "M&M": "500520",
    "BAJAJ-AUTO": "532977",
    "BAJAJFINSV": "532978",
    "DRREDDY": "500124",
    "CIPLA": "500087",
    "DIVISLAB": "532488",
    "JSWSTEEL": "500228",
    "HINDALCO": "500440",
    "GRASIM": "500300",
    "BPCL": "500547",
    "IOC": "530965",
    "HAL": "541154",
    "BEL": "500049",
    "EICHERMOT": "505200",
    "HEROMOTOCO": "500182",
    "NESTLEIND": "500790",
    "BRITANNIA": "500825",
    "TRENT": "500251",
    "VEDL": "500295",
    "TATAPOWER": "500400",
    "TATACONSUM": "500800",
    "TATACOMM": "500483",
    "DMART": "540376",
    "BSE": "532922",
    "MCX": "534091",
    "ETERNAL": "543320",
    "ZOMATO": "543320",
    "SHRIRAMFIN": "511218",
    "MAXHEALTH": "543220",
    "INDIGO": "539448",
    "SWIGGY": "544285",
}
_BSE_CODE_TO_NSE: Dict[str, str] = {code: sym for sym, code in KNOWN_BSE_SCRIP_CODES.items()}


def _clean_nse_symbol(raw: str) -> str:
    s = (raw or "RELIANCE").strip().upper()
    s = s.replace(".NS", "").replace(".BO", "").replace("^", "")
    s = _SYMBOL_CLEAN_RE.sub("", s)
    return s or "RELIANCE"


def _opt_float(val: Any, digits: int = 2) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        txt = str(val).replace(",", "").strip()
        if txt in ("", "-", "NA", "N/A", "null", "None"):
            return None
        f = float(txt)
        return round(f, digits) if f == f else None
    except (TypeError, ValueError):
        return None


def _cache_get(key: str, ttl: float) -> Optional[Any]:
    hit = _CACHE.get(key)
    if hit and (time.time() - hit[0]) < ttl:
        return hit[1]
    return None


def _cache_set(key: str, value: Any) -> Any:
    if len(_CACHE) > 200:
        cutoff = time.time() - 600.0
        for k in [k for k, (ts, _) in _CACHE.items() if ts < cutoff][:80]:
            _CACHE.pop(k, None)
    _CACHE[key] = (time.time(), value)
    return value


def _circuit_open(name: str) -> bool:
    return time.time() < _CIRCUIT.get(name, 0.0)


def _trip_circuit(name: str, seconds: float = 90.0) -> None:
    _CIRCUIT[name] = max(_CIRCUIT.get(name, 0.0), time.time() + seconds)


def _get_nse_session(force_refresh: bool = False) -> Any:
    global _NSE_SESSION, _NSE_SESSION_TS
    with _NSE_LOCK:
        if not force_refresh and _NSE_SESSION is not None and (time.time() - _NSE_SESSION_TS) < 240.0:
            return _NSE_SESSION
        sess: Any = cffi_requests.Session(impersonate="chrome")
        try:
            sess.get(f"{_NSE_BASE}/get-quotes/equity?symbol=RELIANCE", timeout=6)
        except Exception:
            try:
                sess.get(f"{_NSE_BASE}/", timeout=6)
            except Exception:
                pass
        _NSE_SESSION = sess
        _NSE_SESSION_TS = time.time()
        return sess


def _nse_get_json(path: str, timeout: int = 7, referer: Optional[str] = None) -> Any:
    if _circuit_open("nse_direct"):
        raise RuntimeError("NSE direct feed temporarily paused after upstream block")
    url = f"{_NSE_BASE}{path}"
    hdrs = dict(_NSE_HEADERS)
    if referer:
        hdrs["Referer"] = referer
    last_err: Optional[str] = None
    for attempt in range(2):
        sess = _get_nse_session(force_refresh=(attempt == 1))
        try:
            r = sess.get(url, headers=hdrs, timeout=timeout)
            if r.status_code == 200:
                return r.json()
            last_err = f"HTTP {r.status_code}"
            if r.status_code in (401, 403) and attempt == 0:
                continue
            if r.status_code in (403, 429):
                _trip_circuit("nse_direct", 60.0)
                raise RuntimeError(f"NSE returned {last_err}")
            raise RuntimeError(f"NSE returned {last_err}")
        except Exception as exc:
            last_err = str(exc)
            if attempt == 0 and "403" in last_err:
                continue
            if "403" in last_err or "429" in last_err:
                _trip_circuit("nse_direct", 60.0)
            raise
    raise RuntimeError(last_err or "NSE request failed")


def _bse_get_json(path: str, timeout: int = 6) -> Any:
    if _circuit_open("bse_direct"):
        raise RuntimeError("BSE direct API blocked (HTTP 403 Akamai circuit open)")
    sess: Any = cffi_requests.Session(impersonate="chrome")
    try:
        r = sess.get(f"{_BSE_API_BASE}{path}", headers=_BSE_HEADERS, timeout=timeout)
        if r.status_code == 200 and r.text.strip().startswith(("{", "[")):
            return r.json()
        if r.status_code in (403, 429):
            _trip_circuit("bse_direct", 180.0)
        raise RuntimeError(f"BSE API HTTP {r.status_code}")
    except Exception:
        if not _circuit_open("bse_direct"):
            _trip_circuit("bse_direct", 90.0)
        raise


def _yahoo_chart_quote(yahoo_sym: str, timeout: int = 6) -> Optional[Dict[str, Any]]:
    enc = urllib.parse.quote(yahoo_sym, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc}?interval=1d&range=5d"
    try:
        r = cffi_requests.get(url, impersonate="chrome", timeout=timeout)
        if r.status_code != 200:
            return None
        res_list = ((r.json().get("chart") or {}).get("result")) or []
        if not res_list:
            return None
        meta = res_list[0].get("meta") or {}
        price = _opt_float(meta.get("regularMarketPrice"))
        prev = _opt_float(meta.get("chartPreviousClose") or meta.get("previousClose"))
        # Prefer last two valid daily closes when available
        closes = [c for c in (((res_list[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []) if c is not None]
        if len(closes) >= 2 and price is None:
            price = _opt_float(closes[-1])
        if len(closes) >= 2:
            prev = _opt_float(closes[-2])
        if price is None:
            return None
        chg = round(price - prev, 2) if prev else None
        pct = round(((price - prev) / prev) * 100.0, 2) if prev else None
        reg_ts = meta.get("regularMarketTime")
        ts_ist = (
            datetime.fromtimestamp(int(reg_ts), tz=IST).strftime("%Y-%m-%d %H:%M:%S IST")
            if reg_ts
            else None
        )
        return {
            "symbol": meta.get("symbol") or yahoo_sym,
            "name": meta.get("longName") or meta.get("shortName") or yahoo_sym,
            "exchange": meta.get("exchangeName") or meta.get("fullExchangeName") or "BSE",
            "currency": meta.get("currency") or "INR",
            "price": price,
            "previous_close": prev,
            "change": chg,
            "pct_change": pct,
            "day_high": _opt_float(meta.get("regularMarketDayHigh")),
            "day_low": _opt_float(meta.get("regularMarketDayLow")),
            "volume": meta.get("regularMarketVolume"),
            "week52_high": _opt_float(meta.get("fiftyTwoWeekHigh")),
            "week52_low": _opt_float(meta.get("fiftyTwoWeekLow")),
            "last_trade_ist": ts_ist,
        }
    except Exception:
        return None


def _external_mcp_url() -> str:
    raw = (os.environ.get("NSE_BSE_MCP_URL") or "").strip()
    if not raw:
        return ""
    parsed = urllib.parse.urlparse(raw)
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return ""
    is_local_host = host in ("localhost", "127.0.0.1", "::1")
    if parsed.scheme.lower() == "https":
        if is_local_host:
            return raw if not os.environ.get("VERCEL") else ""
        try:
            ip_lit = ipaddress.ip_address(host)
            if ip_lit.is_private or ip_lit.is_loopback or ip_lit.is_link_local or ip_lit.is_reserved:
                return ""
        except ValueError:
            pass
        return raw
    if parsed.scheme.lower() == "http" and is_local_host and not os.environ.get("VERCEL"):
        return raw
    return ""


def call_external_mcp_tool(tool_name: str, arguments: Optional[Dict[str, Any]] = None, timeout: int = 8) -> Optional[Dict[str, Any]]:
    """Optional Streamable HTTP JSON-RPC 2.0 client bridge to `NSE_BSE_MCP_URL` (e.g. npx nse-bse-mcp)."""
    url = _external_mcp_url()
    if not url:
        return None
    payload = {
        "jsonrpc": "2.0",
        "id": int(time.time() * 1000) % 1_000_000,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments or {}},
    }
    try:
        r = cffi_requests.post(
            url,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            json=payload,
            timeout=timeout,
            allow_redirects=False,
        )
        if r.status_code != 200:
            return None
        text = r.text.strip()
        if text.startswith("data:") or "\ndata:" in text:
            for line in text.splitlines():
                if line.startswith("data:"):
                    cand = line[5:].strip()
                    if cand.startswith("{"):
                        text = cand
                        break
        data = json.loads(text)
        if "result" in data:
            return {"source": f"external_mcp ({url})", "result": data["result"]}
    except Exception:
        return None
    return None


# ── Pure Computation Helper (Option Chain PCR, Max Pain & OI Walls) ─────────


def compute_option_chain_summary(records: Dict[str, Any], underlying: str, expiry: str = "") -> Dict[str, Any]:
    """Compute real PCR, Max Pain strike, Call/Put OI walls & ATM IV from NSE option-chain-v3 records."""
    rows = records.get("data") or []
    spot = _opt_float(records.get("underlyingValue"))
    expiry_dates = records.get("expiryDates") or []
    if not expiry and expiry_dates:
        expiry = str(expiry_dates[0])

    strikes: Dict[float, Dict[str, float]] = {}
    total_ce_oi = 0.0
    total_pe_oi = 0.0
    total_ce_vol = 0.0
    total_pe_vol = 0.0
    total_ce_chg_oi = 0.0
    total_pe_chg_oi = 0.0

    for row in rows:
        row_exp = str(row.get("expiryDates") or row.get("expiryDate") or "")
        if expiry and row_exp and row_exp != expiry:
            continue
        strike = _opt_float(row.get("strikePrice"))
        if strike is None:
            continue
        ce = row.get("CE") or {}
        pe = row.get("PE") or {}
        ce_oi = float(ce.get("openInterest") or 0.0)
        pe_oi = float(pe.get("openInterest") or 0.0)
        ce_vol = float(ce.get("totalTradedVolume") or 0.0)
        pe_vol = float(pe.get("totalTradedVolume") or 0.0)
        ce_chg = float(ce.get("changeinOpenInterest") or 0.0)
        pe_chg = float(pe.get("changeinOpenInterest") or 0.0)
        ce_iv = float(ce.get("impliedVolatility") or 0.0)
        pe_iv = float(pe.get("impliedVolatility") or 0.0)
        if spot is None:
            uval = _opt_float(ce.get("underlyingValue") or pe.get("underlyingValue"))
            if uval:
                spot = uval
        total_ce_oi += ce_oi
        total_pe_oi += pe_oi
        total_ce_vol += ce_vol
        total_pe_vol += pe_vol
        total_ce_chg_oi += ce_chg
        total_pe_chg_oi += pe_chg
        strikes[strike] = {
            "ce_oi": ce_oi,
            "pe_oi": pe_oi,
            "ce_chg_oi": ce_chg,
            "pe_chg_oi": pe_chg,
            "ce_iv": ce_iv,
            "pe_iv": pe_iv,
            "ce_ltp": float(ce.get("lastPrice") or 0.0),
            "pe_ltp": float(pe.get("lastPrice") or 0.0),
        }

    pcr_oi = round(total_pe_oi / total_ce_oi, 3) if total_ce_oi > 0 else None
    pcr_vol = round(total_pe_vol / total_ce_vol, 3) if total_ce_vol > 0 else None

    sorted_strikes = sorted(strikes.keys())
    max_pain_strike: Optional[float] = None
    if sorted_strikes and (total_ce_oi > 0 or total_pe_oi > 0):
        # Compute intrinsic payout across strikes around spot to stay fast
        cand_strikes = sorted_strikes
        if spot is not None and len(sorted_strikes) > 60:
            near = [s for s in sorted_strikes if abs(s - spot) / max(spot, 1.0) <= 0.12]
            if len(near) >= 10:
                cand_strikes = near
        best_pain: Optional[float] = None
        for settle in cand_strikes:
            pain = 0.0
            for k in sorted_strikes:
                info = strikes[k]
                if settle > k:
                    pain += (settle - k) * info["ce_oi"]
                elif settle < k:
                    pain += (k - settle) * info["pe_oi"]
            if best_pain is None or pain < best_pain:
                best_pain = pain
                max_pain_strike = settle

    top_call_walls = sorted(
        [{"strike": k, "oi": int(v["ce_oi"]), "chg_oi": int(v["ce_chg_oi"]), "ltp": round(v["ce_ltp"], 2)} for k, v in strikes.items() if v["ce_oi"] > 0],
        key=lambda x: x["oi"],
        reverse=True,
    )[:3]
    top_put_walls = sorted(
        [{"strike": k, "oi": int(v["pe_oi"]), "chg_oi": int(v["pe_chg_oi"]), "ltp": round(v["pe_ltp"], 2)} for k, v in strikes.items() if v["pe_oi"] > 0],
        key=lambda x: x["oi"],
        reverse=True,
    )[:3]

    atm_iv: Optional[float] = None
    if spot is not None and sorted_strikes:
        atm_k = min(sorted_strikes, key=lambda k: abs(k - spot))
        ivs = [x for x in (strikes[atm_k]["ce_iv"], strikes[atm_k]["pe_iv"]) if x > 0]
        if ivs:
            atm_iv = round(sum(ivs) / len(ivs), 2)

    bias = "NEUTRAL"
    if pcr_oi is not None:
        if pcr_oi >= 1.2:
            bias = "BULLISH (Strong Put Writing)"
        elif pcr_oi <= 0.7:
            bias = "BEARISH (Heavy Call Writing)"
        elif pcr_oi >= 1.0:
            bias = "MILDLY BULLISH"
        else:
            bias = "MILDLY BEARISH"

    return {
        "symbol": underlying,
        "expiry": expiry,
        "available_expiries": [str(x) for x in expiry_dates[:8]],
        "spot_price": spot,
        "strikes_count": len(sorted_strikes),
        "total_call_oi": int(total_ce_oi),
        "total_put_oi": int(total_pe_oi),
        "total_call_chg_oi": int(total_ce_chg_oi),
        "total_put_chg_oi": int(total_pe_chg_oi),
        "pcr_oi": pcr_oi,
        "pcr_volume": pcr_vol,
        "max_pain_strike": max_pain_strike,
        "atm_iv_pct": atm_iv,
        "oi_bias": bias,
        "resistance_call_walls": top_call_walls,
        "support_put_walls": top_put_walls,
        "source": "NSE India Official Option Chain v3",
    }


# ── Live NSE Tools ───────────────────────────────────────────────────────────


def nse_market_status() -> Dict[str, Any]:
    cached = _cache_get("nse_market_status", 45.0)
    if cached:
        return cached
    try:
        d = _nse_get_json("/api/marketStatus")
        gift = d.get("giftnifty") or {}
        mcap = d.get("marketcap") or {}
        states = [
            {
                "market": s.get("market"),
                "status": s.get("marketStatus"),
                "trade_date": s.get("tradeDate"),
                "index": s.get("index"),
                "last": _opt_float(s.get("last")),
                "change": _opt_float(s.get("variation")),
                "pct_change": _opt_float(s.get("percentChange")),
                "message": s.get("marketStatusMessage"),
            }
            for s in (d.get("marketState") or [])
        ]
        out = {
            "available": True,
            "exchange": "NSE",
            "source": "NSE India Official API (/api/marketStatus)",
            "states": states,
            "gift_nifty": {
                "price": _opt_float(gift.get("LASTPRICE")),
                "change": _opt_float(gift.get("DAYCHANGE")),
                "pct_change": _opt_float(gift.get("PERCHANGE")),
                "expiry": gift.get("EXPIRYDATE"),
                "timestamp": gift.get("TIMESTMP"),
            } if gift else None,
            "india_market_cap": {
                "lakh_cr_inr": _opt_float(mcap.get("marketCapinLACCRRupees")),
                "trillion_usd": _opt_float(mcap.get("marketCapinTRDollars")),
                "as_of": mcap.get("timeStamp"),
            } if mcap else None,
        }
        return _cache_set("nse_market_status", out)
    except Exception as exc:
        q = _yahoo_chart_quote("^NSEI")
        return {
            "available": bool(q),
            "exchange": "NSE",
            "source": "Yahoo Finance NSE fallback",
            "fallback_reason": str(exc)[:120],
            "nifty50": q,
            "states": [],
        }


def nse_indices(filter_text: str = "") -> Dict[str, Any]:
    ft = (filter_text or "").strip().upper()
    ck = f"nse_indices:{ft}"
    cached = _cache_get(ck, 60.0)
    if cached:
        return cached
    try:
        d = _nse_get_json("/api/allIndices")
        items = []
        for row in (d.get("data") or []):
            name = str(row.get("index") or "")
            sym = str(row.get("indexSymbol") or name)
            if ft and ft not in name.upper() and ft not in sym.upper():
                continue
            items.append({
                "index": name,
                "symbol": sym,
                "last": _opt_float(row.get("last")),
                "pct_change": _opt_float(row.get("percentChange")),
                "open": _opt_float(row.get("open")),
                "high": _opt_float(row.get("high")),
                "low": _opt_float(row.get("low")),
                "pe": _opt_float(row.get("pe")),
                "pb": _opt_float(row.get("pb")),
                "dy": _opt_float(row.get("dy")),
                "advances": row.get("advances"),
                "declines": row.get("declines"),
            })
        out = {
            "available": True,
            "exchange": "NSE",
            "source": "NSE India Official API (/api/allIndices)",
            "count": len(items),
            "indices": items[:40],
        }
        return _cache_set(ck, out)
    except Exception as exc:
        return {"available": False, "exchange": "NSE", "error": str(exc)[:140], "indices": []}


def nse_equity_quote(symbol: str = "RELIANCE") -> Dict[str, Any]:
    sym = _clean_nse_symbol(symbol)
    ck = f"nse_quote:{sym}"
    cached = _cache_get(ck, 20.0)
    if cached:
        return cached
    try:
        enc = urllib.parse.quote(sym, safe="")
        d = _nse_get_json(
            f"/api/NextApi/apiClient/GetQuoteApi?functionName=getSymbolData&marketType=N&series=EQ&symbol={enc}",
            referer=f"{_NSE_BASE}/get-quotes/equity?symbol={enc}",
        )
        eq_list = d.get("equityResponse") or []
        if not eq_list:
            raise RuntimeError("Empty NSE equityResponse")
        eq = eq_list[0]
        md = eq.get("metaData") or {}
        ti = eq.get("tradeInfo") or {}
        pi = eq.get("priceInfo") or {}
        si = eq.get("secInfo") or {}
        ob = eq.get("orderBook") or {}
        prev = _opt_float(md.get("previousClose"))
        ltp = _opt_float(ti.get("lastPrice") or md.get("closePrice"))
        chg = round(ltp - prev, 2) if (ltp is not None and prev is not None) else None
        pct = round((chg / prev) * 100.0, 2) if (chg is not None and prev) else None
        out = {
            "available": True,
            "exchange": "NSE",
            "source": "NSE India NextApi Official Quote",
            "symbol": sym,
            "company_name": md.get("companyName") or sym,
            "isin": md.get("isinCode"),
            "series": md.get("series") or "EQ",
            "price": ltp,
            "previous_close": prev,
            "change": chg,
            "pct_change": pct,
            "open": _opt_float(md.get("open")),
            "day_high": _opt_float(md.get("dayHigh")),
            "day_low": _opt_float(md.get("dayLow")),
            "vwap": _opt_float(md.get("averagePrice")),
            "volume": ti.get("totalTradedVolume"),
            "traded_value_cr": round(float(ti["totalTradedValue"]) / 1e7, 2) if ti.get("totalTradedValue") else None,
            "delivery_pct": _opt_float(ti.get("deliveryToTradedQuantity")),
            "week52_high": _opt_float(pi.get("yearHigh")),
            "week52_low": _opt_float(pi.get("yearLow")),
            "daily_volatility_pct": _opt_float(pi.get("cmDailyVolatility")),
            "symbol_pe": _opt_float(si.get("pdSymbolPe")),
            "sector_pe": _opt_float(si.get("pdSectorPe")),
            "industry": si.get("basicIndustry"),
            "best_bid": _opt_float(ob.get("buyPrice1")),
            "best_ask": _opt_float(ob.get("sellPrice1")),
            "last_update_time": eq.get("lastUpdateTime"),
        }
        return _cache_set(ck, out)
    except Exception as exc:
        fb = _yahoo_chart_quote(f"{sym}.NS")
        if fb:
            return {
                "available": True,
                "exchange": "NSE",
                "source": "Yahoo Finance .NS fallback",
                "fallback_reason": str(exc)[:120],
                **fb,
                "symbol": sym,
                "isin": None,
                "bse_scrip_code": KNOWN_BSE_SCRIP_CODES.get(sym),
            }
        return {"available": False, "exchange": "NSE", "symbol": sym, "error": str(exc)[:140]}


def nse_top_gainers_losers(index: str = "NIFTY", limit: int = 8) -> Dict[str, Any]:
    idx = (index or "NIFTY").strip().upper()
    if idx not in ("NIFTY", "BANKNIFTY", "NIFTYNEXT50", "FOSEC", "ALLSEC"):
        idx = "NIFTY"
    idx_key = {"FOSEC": "FOSec", "ALLSEC": "allSec"}.get(idx, idx)
    cap = max(1, min(int(limit), 20))
    ck = f"nse_gl:{idx_key}:{cap}"
    cached = _cache_get(ck, 60.0)
    if cached:
        return cached
    try:
        g_raw = _nse_get_json("/api/live-analysis-variations?index=gainers")
        l_raw = _nse_get_json("/api/live-analysis-variations?index=loosers")

        def _fmt(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            return [
                {
                    "symbol": r.get("symbol"),
                    "ltp": _opt_float(r.get("ltp")),
                    "prev_close": _opt_float(r.get("prev_price")),
                    "pct_change": _opt_float(r.get("net_price")),
                    "volume": r.get("trade_quantity"),
                    "turnover": r.get("turnover"),
                }
                for r in (rows or [])[:cap]
            ]

        out = {
            "available": True,
            "exchange": "NSE",
            "index": idx_key,
            "source": "NSE India Official Variations Feed",
            "gainers": _fmt(((g_raw.get(idx_key) or {}).get("data")) or []),
            "losers": _fmt(((l_raw.get(idx_key) or {}).get("data")) or []),
        }
        return _cache_set(ck, out)
    except Exception as exc:
        return {"available": False, "exchange": "NSE", "index": idx_key, "error": str(exc)[:140], "gainers": [], "losers": []}


def nse_option_chain_summary(symbol: str = "NIFTY", expiry: str = "") -> Dict[str, Any]:
    sym = _clean_nse_symbol(symbol)
    is_idx = sym in ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50")
    oc_type = "Indices" if is_idx else "Equities"
    ck = f"nse_oc:{sym}:{expiry}"
    cached = _cache_get(ck, 60.0)
    if cached:
        return cached
    try:
        enc = urllib.parse.quote(sym, safe="")
        info = _nse_get_json(
            f"/api/option-chain-contract-info?symbol={enc}",
            referer=f"{_NSE_BASE}/option-chain",
        )
        expiries = info.get("expiryDates") or []
        chosen_exp = expiry if expiry and expiry in expiries else (str(expiries[0]) if expiries else "")
        if not chosen_exp:
            return {"available": False, "exchange": "NSE", "symbol": sym, "error": "No option expiries found"}
        raw = _nse_get_json(
            f"/api/option-chain-v3?type={oc_type}&symbol={enc}&expiry={urllib.parse.quote(chosen_exp, safe='')}",
            referer=f"{_NSE_BASE}/option-chain",
        )
        recs = raw.get("records") or {}
        if not recs.get("expiryDates"):
            recs["expiryDates"] = expiries
        summary = compute_option_chain_summary(recs, underlying=sym, expiry=chosen_exp)
        summary["available"] = True
        summary["exchange"] = "NSE"
        return _cache_set(ck, summary)
    except Exception as exc:
        return {"available": False, "exchange": "NSE", "symbol": sym, "error": str(exc)[:140]}


def nse_corporate_actions(symbol: str = "RELIANCE", limit: int = 12) -> Dict[str, Any]:
    sym = _clean_nse_symbol(symbol) if symbol else ""
    cap = max(1, min(int(limit), 30))
    ck = f"nse_ca:{sym}:{cap}"
    cached = _cache_get(ck, 300.0)
    if cached:
        return cached
    try:
        qs = f"index=equities&symbol={urllib.parse.quote(sym, safe='')}" if sym else "index=equities"
        rows = _nse_get_json(f"/api/corporates-corporateActions?{qs}")
        items = [
            {
                "symbol": r.get("symbol"),
                "company": r.get("comp"),
                "series": r.get("series"),
                "subject": r.get("subject"),
                "ex_date": r.get("exDate"),
                "record_date": r.get("recDate"),
                "face_value": r.get("faceVal"),
                "isin": r.get("isin"),
            }
            for r in (rows if isinstance(rows, list) else [])[:cap]
        ]
        out = {
            "available": True,
            "exchange": "NSE",
            "symbol": sym or "ALL",
            "source": "NSE India Official Corporate Actions",
            "count": len(items),
            "actions": items,
        }
        return _cache_set(ck, out)
    except Exception as exc:
        return {"available": False, "exchange": "NSE", "symbol": sym or "ALL", "error": str(exc)[:140], "actions": []}


def nse_corporate_announcements(symbol: str = "RELIANCE", days: int = 60, limit: int = 12) -> Dict[str, Any]:
    sym = _clean_nse_symbol(symbol) if symbol else ""
    lookback = max(1, min(int(days), 365))
    cap = max(1, min(int(limit), 25))
    ck = f"nse_ann:{sym}:{lookback}:{cap}"
    cached = _cache_get(ck, 180.0)
    if cached:
        return cached
    try:
        end_dt = datetime.now(IST)
        start_dt = end_dt - timedelta(days=lookback)
        qs = (
            f"index=equities&from_date={start_dt.strftime('%d-%m-%Y')}&to_date={end_dt.strftime('%d-%m-%Y')}"
            + (f"&symbol={urllib.parse.quote(sym, safe='')}" if sym else "")
        )
        rows = _nse_get_json(f"/api/corporate-announcements?{qs}")
        items = [
            {
                "symbol": r.get("symbol"),
                "company": r.get("sm_name") or r.get("companyName"),
                "date": r.get("an_dt"),
                "category": r.get("desc"),
                "summary": (r.get("attchmntText") or "")[:280],
                "attachment_url": r.get("attchmntFile"),
                "file_size": r.get("attFileSize"),
            }
            for r in (rows if isinstance(rows, list) else [])[:cap]
        ]
        out = {
            "available": True,
            "exchange": "NSE",
            "symbol": sym or "ALL",
            "source": "NSE India Official Corporate Filings",
            "count": len(items),
            "announcements": items,
        }
        return _cache_set(ck, out)
    except Exception as exc:
        return {"available": False, "exchange": "NSE", "symbol": sym or "ALL", "error": str(exc)[:140], "announcements": []}


def nse_board_meetings(symbol: str = "RELIANCE", limit: int = 10) -> Dict[str, Any]:
    sym = _clean_nse_symbol(symbol) if symbol else ""
    cap = max(1, min(int(limit), 25))
    ck = f"nse_bm:{sym}:{cap}"
    cached = _cache_get(ck, 300.0)
    if cached:
        return cached
    try:
        qs = f"index=equities&symbol={urllib.parse.quote(sym, safe='')}" if sym else "index=equities"
        rows = _nse_get_json(f"/api/corporate-board-meetings?{qs}")
        items = [
            {
                "symbol": r.get("bm_symbol"),
                "date": r.get("bm_date"),
                "purpose": r.get("bm_purpose"),
                "description": (r.get("bm_desc") or "")[:280],
                "isin": r.get("sm_isin"),
            }
            for r in (rows if isinstance(rows, list) else [])[:cap]
        ]
        out = {
            "available": True,
            "exchange": "NSE",
            "symbol": sym or "ALL",
            "source": "NSE India Official Board Meetings",
            "count": len(items),
            "meetings": items,
        }
        return _cache_set(ck, out)
    except Exception as exc:
        return {"available": False, "exchange": "NSE", "symbol": sym or "ALL", "error": str(exc)[:140], "meetings": []}


def nse_bulk_block_deals(limit: int = 12) -> Dict[str, Any]:
    cap = max(1, min(int(limit), 30))
    ck = f"nse_deals:{cap}"
    cached = _cache_get(ck, 180.0)
    if cached:
        return cached
    try:
        d = _nse_get_json("/api/snapshot-capital-market-largedeal")

        def _fmt(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            return [
                {
                    "date": r.get("date"),
                    "symbol": r.get("symbol"),
                    "name": r.get("name"),
                    "client": r.get("clientName"),
                    "side": r.get("buySell"),
                    "qty": r.get("qty"),
                    "price": _opt_float(r.get("watp")),
                }
                for r in (rows or [])[:cap]
            ]

        out = {
            "available": True,
            "exchange": "NSE",
            "source": "NSE India Official Large Deals Snapshot",
            "as_on_date": d.get("as_on_date"),
            "bulk_deals_total": d.get("BULK_DEALS"),
            "block_deals_total": d.get("BLOCK_DEALS"),
            "short_deals_total": d.get("SHORT_DEALS"),
            "bulk_deals": _fmt(d.get("BULK_DEALS_DATA") or []),
            "block_deals": _fmt(d.get("BLOCK_DEALS_DATA") or []),
        }
        return _cache_set(ck, out)
    except Exception as exc:
        return {"available": False, "exchange": "NSE", "error": str(exc)[:140], "bulk_deals": [], "block_deals": []}


def nse_upcoming_ipos() -> Dict[str, Any]:
    cached = _cache_get("nse_ipos", 300.0)
    if cached:
        return cached
    try:
        cur = _nse_get_json("/api/ipo-current-issue")
        upc = _nse_get_json("/api/all-upcoming-issues?category=ipo")
        out = {
            "available": True,
            "exchange": "NSE",
            "source": "NSE India Official IPO Feeds",
            "current_issues": cur if isinstance(cur, list) else [],
            "upcoming_issues": upc if isinstance(upc, list) else [],
        }
        return _cache_set("nse_ipos", out)
    except Exception as exc:
        return {"available": False, "exchange": "NSE", "error": str(exc)[:140], "current_issues": [], "upcoming_issues": []}


# ── Live BSE Tools (Direct API + Verified .BO Exchange Feed Fallback) ────────


def bse_scrip_lookup(query: str = "RELIANCE") -> Dict[str, Any]:
    q = (query or "RELIANCE").strip().upper().replace(".BO", "").replace(".NS", "")
    ck = f"bse_lookup:{q}"
    cached = _cache_get(ck, 600.0)
    if cached:
        return cached

    # 1. Try direct BSE API first when reachable
    try:
        raw = _bse_get_json(f"/Suggest/w?flag=AllMkt&txt={urllib.parse.quote(q, safe='')}")
        if raw:
            out = {"available": True, "exchange": "BSE", "query": q, "source": "BSE India Official Suggest API", "results": raw}
            return _cache_set(ck, out)
    except Exception:
        pass

    # 2. Reverse/direct lookup in verified map
    if _SCRIP_CODE_RE.match(q) and q in _BSE_CODE_TO_NSE:
        sym = _BSE_CODE_TO_NSE[q]
        out = {
            "available": True,
            "exchange": "BSE",
            "query": q,
            "source": "Verified NSE/BSE Scrip Map",
            "scrip_code": q,
            "symbol": sym,
            "yahoo_bse_symbol": f"{sym}.BO",
        }
        return _cache_set(ck, out)

    clean = _clean_nse_symbol(q)
    if clean in KNOWN_BSE_SCRIP_CODES:
        code = KNOWN_BSE_SCRIP_CODES[clean]
        out = {
            "available": True,
            "exchange": "BSE",
            "query": q,
            "source": "Verified NSE/BSE Scrip Map",
            "scrip_code": code,
            "symbol": clean,
            "yahoo_bse_symbol": f"{clean}.BO",
        }
        return _cache_set(ck, out)

    # 3. Dynamic Screener.in lookup (`BSE: 500325`)
    try:
        r = cffi_requests.get(f"https://www.screener.in/company/{urllib.parse.quote(clean, safe='')}/consolidated/", impersonate="chrome", timeout=6)
        if r.status_code != 200:
            r = cffi_requests.get(f"https://www.screener.in/company/{urllib.parse.quote(clean, safe='')}/", impersonate="chrome", timeout=6)
        if r.status_code == 200:
            m = re.search(r"BSE:\s*(\d{5,6})", r.text)
            if m:
                code = m.group(1)
                out = {
                    "available": True,
                    "exchange": "BSE",
                    "query": q,
                    "source": "Screener.in Verified Exchange Header",
                    "scrip_code": code,
                    "symbol": clean,
                    "yahoo_bse_symbol": f"{clean}.BO",
                }
                return _cache_set(ck, out)
    except Exception:
        pass

    return {
        "available": False,
        "exchange": "BSE",
        "query": q,
        "error": "BSE direct suggest API returned HTTP 403 and ticker was not found in verified map/Screener.in.",
    }


def bse_sensex_quote() -> Dict[str, Any]:
    cached = _cache_get("bse_sensex", 30.0)
    if cached:
        return cached
    bse_err: Optional[str] = None
    try:
        d = _bse_get_json("/GetSensexData/w")
        if d:
            out = {"available": True, "exchange": "BSE", "source": "BSE India Official API", "data": d}
            return _cache_set("bse_sensex", out)
    except Exception as exc:
        bse_err = str(exc)[:120]

    q = _yahoo_chart_quote("^BSESN")
    if q:
        out = {
            "available": True,
            "exchange": "BSE",
            "source": "Yahoo Finance BSE Exchange Feed (^BSESN)",
            "bse_direct_api_note": bse_err,
            **q,
        }
        return _cache_set("bse_sensex", out)
    return {"available": False, "exchange": "BSE", "error": bse_err or "SENSEX feed unavailable"}


def bse_stock_quote(symbol_or_code: str = "RELIANCE") -> Dict[str, Any]:
    raw_in = (symbol_or_code or "RELIANCE").strip().upper()
    scrip_code: Optional[str] = raw_in if _SCRIP_CODE_RE.match(raw_in) else None
    sym = _BSE_CODE_TO_NSE.get(raw_in, _clean_nse_symbol(raw_in)) if scrip_code else _clean_nse_symbol(raw_in)
    if not scrip_code:
        scrip_code = KNOWN_BSE_SCRIP_CODES.get(sym)

    ck = f"bse_quote:{sym}:{scrip_code}"
    cached = _cache_get(ck, 25.0)
    if cached:
        return cached

    bse_err: Optional[str] = None
    if scrip_code:
        try:
            d = _bse_get_json(f"/getScripHeaderData/w?Debtflag=&scripcode={scrip_code}&seriesid=")
            if d and isinstance(d, dict) and d.get("CurrRate"):
                cr = d["CurrRate"]
                out = {
                    "available": True,
                    "exchange": "BSE",
                    "source": "BSE India Official Scrip Header API",
                    "scrip_code": scrip_code,
                    "symbol": sym,
                    "price": _opt_float(cr.get("LTP")),
                    "change": _opt_float(cr.get("Chg")),
                    "pct_change": _opt_float(cr.get("PcChg")),
                    "data": d,
                }
                return _cache_set(ck, out)
        except Exception as exc:
            bse_err = str(exc)[:120]

    q = _yahoo_chart_quote(f"{sym}.BO")
    if q:
        out = {
            "available": True,
            "exchange": "BSE",
            "scrip_code": scrip_code,
            "nse_symbol": sym,
            "source": "Yahoo Finance BSE Feed (.BO)",
            "bse_direct_api_note": bse_err or "BSE direct API requires browser Akamai clearance from this IP.",
            **q,
        }
        return _cache_set(ck, out)
    return {
        "available": False,
        "exchange": "BSE",
        "symbol": sym,
        "scrip_code": scrip_code,
        "error": bse_err or f"No BSE quote available for {symbol_or_code}",
    }


def bse_corporate_filings(symbol_or_code: str = "RELIANCE", days: int = 60, limit: int = 10) -> Dict[str, Any]:
    lookup = bse_scrip_lookup(symbol_or_code)
    scrip_code = lookup.get("scrip_code")
    sym = lookup.get("symbol") or _clean_nse_symbol(symbol_or_code)
    lookback = max(1, min(int(days), 365))
    cap = max(1, min(int(limit), 20))

    bse_err: Optional[str] = None
    if scrip_code:
        try:
            end_dt = datetime.now(IST)
            start_dt = end_dt - timedelta(days=lookback)
            ann = _bse_get_json(
                f"/AnnSubCategoryGetData/w?pageno=1&strCat=-1&strPrevDate={start_dt.strftime('%Y%m%d')}"
                f"&strScrip={scrip_code}&strSearch=P&strToDate={end_dt.strftime('%Y%m%d')}&strType=C&subcategory=-1"
            )
            acts = _bse_get_json(
                f"/DefaultData/w?Fdate=&Purposecode=&TDate=&ddlcategorys=E&ddlindustrys=&segment=0&strScrip={scrip_code}"
            )
            return {
                "available": True,
                "exchange": "BSE",
                "source": "BSE India Official Corporate Filings API",
                "scrip_code": scrip_code,
                "symbol": sym,
                "announcements": (ann.get("Table") or [])[:cap] if isinstance(ann, dict) else [],
                "actions": acts[:cap] if isinstance(acts, list) else [],
            }
        except Exception as exc:
            bse_err = str(exc)[:120]

    # Honest fallback: cross-listed Indian equities file identical SEBI Reg-30 disclosures on NSE & BSE.
    nse_ann = nse_corporate_announcements(sym, days=lookback, limit=cap)
    nse_ca = nse_corporate_actions(sym, limit=cap)
    return {
        "available": bool(nse_ann.get("available") or nse_ca.get("available")),
        "exchange": "BSE (cross-listed SEBI filings via NSE)",
        "bse_direct_api_status": "BLOCKED_403",
        "bse_direct_api_note": (
            f"{bse_err or 'api.bseindia.com returned HTTP 403 Akamai block from this host'}. "
            "Showing verified cross-listed SEBI Regulation 30 corporate filings & actions from NSE for the same company, "
            "or set NSE_BSE_MCP_URL to connect an external bshada/nse-bse-mcp server."
        ),
        "scrip_code": scrip_code,
        "symbol": sym,
        "announcements": nse_ann.get("announcements") or [],
        "actions": nse_ca.get("actions") or [],
    }


# ── MCP Tool Registry & JSON-RPC 2.0 Server ──────────────────────────────────

_TOOL_REGISTRY: Dict[str, Tuple[Dict[str, Any], Callable[[Dict[str, Any]], Dict[str, Any]]]] = {
    "nse_market_status": (
        {
            "name": "nse_market_status",
            "description": "Live NSE Capital Market/Currency/Commodity status, GIFT Nifty futures price, and India total market cap (INR Lakh Cr & USD T).",
            "inputSchema": {"type": "object", "properties": {}},
        },
        lambda args: nse_market_status(),
    ),
    "nse_indices": (
        {
            "name": "nse_indices",
            "description": "Live NSE indices with LTP, % change, P/E, P/B, dividend yield, and advance/decline counts.",
            "inputSchema": {
                "type": "object",
                "properties": {"filter": {"type": "string", "description": "Optional substring filter like NIFTY, BANK, IT, AUTO"}},
            },
        },
        lambda args: nse_indices(str(args.get("filter") or "")),
    ),
    "nse_equity_quote": (
        {
            "name": "nse_equity_quote",
            "description": "Live NSE equity quote via official NextApi (LTP, OHLC, VWAP, delivery %, 52W H/L, volatility, PE, ISIN, best bid/ask).",
            "inputSchema": {
                "type": "object",
                "properties": {"symbol": {"type": "string", "description": "NSE symbol (e.g. RELIANCE, TCS, INFY, HDFCBANK)"}},
                "required": ["symbol"],
            },
        },
        lambda args: nse_equity_quote(str(args.get("symbol") or "RELIANCE")),
    ),
    "nse_top_gainers_losers": (
        {
            "name": "nse_top_gainers_losers",
            "description": "Live top gainers and losers from NSE official variations feed.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "index": {"type": "string", "enum": ["NIFTY", "BANKNIFTY", "NIFTYNEXT50", "FOSec", "allSec"], "default": "NIFTY"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 8},
                },
            },
        },
        lambda args: nse_top_gainers_losers(str(args.get("index") or "NIFTY"), int(args.get("limit") or 8)),
    ),
    "nse_option_chain_summary": (
        {
            "name": "nse_option_chain_summary",
            "description": "Live NSE Option Chain v3 analytics: PCR (OI & Volume), Max Pain strike, top Call/Put OI walls, ATM IV, and expiries.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "Index or F&O equity symbol (NIFTY, BANKNIFTY, FINNIFTY, RELIANCE)", "default": "NIFTY"},
                    "expiry": {"type": "string", "description": "Optional expiry date (e.g. 05-Jan-2027)"},
                },
            },
        },
        lambda args: nse_option_chain_summary(str(args.get("symbol") or "NIFTY"), str(args.get("expiry") or "")),
    ),
    "nse_corporate_actions": (
        {
            "name": "nse_corporate_actions",
            "description": "NSE corporate actions: dividends, bonus issues, splits, rights, ex-dates, and record dates.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "Optional NSE symbol (blank for market-wide)"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 30, "default": 12},
                },
            },
        },
        lambda args: nse_corporate_actions(str(args.get("symbol") or ""), int(args.get("limit") or 12)),
    ),
    "nse_corporate_announcements": (
        {
            "name": "nse_corporate_announcements",
            "description": "Recent official NSE corporate filings & PDF attachment URLs from nsearchives.nseindia.in.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "Optional NSE symbol (e.g. RELIANCE, TCS)"},
                    "days": {"type": "integer", "minimum": 1, "maximum": 365, "default": 60},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10},
                },
            },
        },
        lambda args: nse_corporate_announcements(str(args.get("symbol") or ""), int(args.get("days") or 60), int(args.get("limit") or 10)),
    ),
    "nse_board_meetings": (
        {
            "name": "nse_board_meetings",
            "description": "NSE board meeting intimations (financial results, dividends, fund raising).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "Optional NSE symbol"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10},
                },
            },
        },
        lambda args: nse_board_meetings(str(args.get("symbol") or ""), int(args.get("limit") or 10)),
    ),
    "nse_bulk_block_deals": (
        {
            "name": "nse_bulk_block_deals",
            "description": "Latest NSE Bulk Deals, Block Deals, and Short Selling disclosure counts & trades.",
            "inputSchema": {
                "type": "object",
                "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 30, "default": 12}},
            },
        },
        lambda args: nse_bulk_block_deals(int(args.get("limit") or 12)),
    ),
    "nse_upcoming_ipos": (
        {
            "name": "nse_upcoming_ipos",
            "description": "Current active and upcoming IPO issues on NSE India.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        lambda args: nse_upcoming_ipos(),
    ),
    "bse_sensex_quote": (
        {
            "name": "bse_sensex_quote",
            "description": "Live BSE SENSEX (^BSESN) benchmark price, change, day range, and 52W high/low.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        lambda args: bse_sensex_quote(),
    ),
    "bse_scrip_lookup": (
        {
            "name": "bse_scrip_lookup",
            "description": "Resolve an Indian stock symbol or 6-digit BSE scrip code (e.g. RELIANCE <-> 500325, TCS <-> 532540).",
            "inputSchema": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Stock symbol or 6-digit BSE scrip code"}},
                "required": ["query"],
            },
        },
        lambda args: bse_scrip_lookup(str(args.get("query") or "RELIANCE")),
    ),
    "bse_stock_quote": (
        {
            "name": "bse_stock_quote",
            "description": "Live BSE stock quote (.BO exchange feed or direct BSE scrip header API) by NSE symbol or BSE 6-digit scrip code.",
            "inputSchema": {
                "type": "object",
                "properties": {"symbol": {"type": "string", "description": "Symbol (RELIANCE, TCS) or BSE scrip code (500325)"}},
                "required": ["symbol"],
            },
        },
        lambda args: bse_stock_quote(str(args.get("symbol") or "RELIANCE")),
    ),
    "bse_corporate_filings": (
        {
            "name": "bse_corporate_filings",
            "description": "BSE corporate announcements & actions (attempts api.bseindia.com first; transparently attaches cross-listed SEBI filings via NSE if Akamai blocks direct BSE API).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string", "description": "Symbol (RELIANCE) or BSE scrip code (500325)"},
                    "days": {"type": "integer", "minimum": 1, "maximum": 365, "default": 60},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10},
                },
                "required": ["symbol"],
            },
        },
        lambda args: bse_corporate_filings(
            str(args.get("symbol") or "RELIANCE"),
            int(args.get("days") or 60),
            int(args.get("limit") or 10),
        ),
    ),
}

_RESOURCES = [
    {"uri": "nse://market-status", "name": "NSE Market Status & GIFT Nifty", "mimeType": "application/json"},
    {"uri": "nse://indices", "name": "NSE Live Indices", "mimeType": "application/json"},
    {"uri": "nse://bulk-block-deals", "name": "NSE Bulk & Block Deals", "mimeType": "application/json"},
    {"uri": "bse://sensex", "name": "BSE SENSEX Live Quote", "mimeType": "application/json"},
]

_PROMPTS = [
    {
        "name": "analyze_indian_equity",
        "description": "Inspect live NSE quote, BSE scrip quote, corporate actions, announcements, and option chain sentiment for an Indian stock.",
        "arguments": [{"name": "symbol", "description": "NSE symbol (e.g. RELIANCE, TCS, HDFCBANK)", "required": True}],
    }
]


def list_mcp_tools() -> List[Dict[str, Any]]:
    return [schema for schema, _ in _TOOL_REGISTRY.values()]


def call_mcp_tool(tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Execute an NSE/BSE MCP tool (or forward to configured external MCP bridge if tool isn't built in)."""
    args = arguments or {}
    entry = _TOOL_REGISTRY.get(tool_name)
    if entry is not None:
        _, fn = entry
        return fn(args)
    ext = call_external_mcp_tool(tool_name, args)
    if ext is not None:
        return ext
    raise KeyError(f"Unknown MCP tool: {tool_name}")


def get_mcp_status() -> Dict[str, Any]:
    ext_url = _external_mcp_url()
    return {
        "server_name": MCP_SERVER_NAME,
        "version": MCP_SERVER_VERSION,
        "protocol_version": MCP_PROTOCOL_VERSION,
        "transport": "Streamable HTTP (JSON-RPC 2.0)",
        "endpoint": "/api/mcp",
        "tools_count": len(_TOOL_REGISTRY),
        "nse_tools_count": sum(1 for k in _TOOL_REGISTRY if k.startswith("nse_")),
        "bse_tools_count": sum(1 for k in _TOOL_REGISTRY if k.startswith("bse_")),
        "nse_direct_status": "CIRCUIT_PAUSED" if _circuit_open("nse_direct") else "ACTIVE",
        "bse_direct_status": "CIRCUIT_PAUSED_403" if _circuit_open("bse_direct") else "AUTO_FALLBACK_BO",
        "bse_bo_feed_status": "ACTIVE",
        "external_mcp_bridge": {
            "configured": bool(ext_url),
            "url": ext_url or None,
        },
        "tools": list_mcp_tools(),
        "resources": _RESOURCES,
    }


def handle_mcp_rpc(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Process one JSON-RPC 2.0 MCP message; returns None for notifications."""
    msg_id = payload.get("id")
    method = str(payload.get("method") or "")
    params = payload.get("params") or {}

    def _ok(result: Any) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _err(code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}

    if payload.get("jsonrpc") != "2.0" or not method:
        return _err(-32600, "Invalid Request: expected jsonrpc='2.0' and non-empty method")

    # Notifications (no id) require HTTP 202 with empty body
    if method.startswith("notifications/") or ("id" not in payload):
        return None

    if method == "initialize":
        req_ver = str(params.get("protocolVersion") or MCP_PROTOCOL_VERSION)
        ver = req_ver if req_ver in SUPPORTED_PROTOCOL_VERSIONS else MCP_PROTOCOL_VERSION
        return _ok({
            "protocolVersion": ver,
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"subscribe": False, "listChanged": False},
                "prompts": {"listChanged": False},
            },
            "serverInfo": {"name": MCP_SERVER_NAME, "version": MCP_SERVER_VERSION},
            "instructions": (
                "Provides live NSE & BSE Indian stock market tools (market status, GIFT Nifty, "
                "indices, NextApi equity quotes, option chain PCR & max pain, corporate actions, "
                "SEBI filings, board meetings, bulk/block deals, IPOs, BSE scrip lookup, and BSE .BO quotes)."
            ),
        })

    if method == "ping":
        return _ok({})

    if method == "tools/list":
        return _ok({"tools": list_mcp_tools()})

    if method == "tools/call":
        name = str(params.get("name") or "")
        args = params.get("arguments") or {}
        if not name:
            return _err(-32602, "Missing required parameter: params.name")
        if not isinstance(args, dict):
            return _err(-32602, "params.arguments must be an object")
        try:
            result = call_mcp_tool(name, args)
            return _ok({
                "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, default=str)}],
                "structuredContent": result,
                "isError": False,
            })
        except KeyError as exc:
            return _err(-32601, str(exc))
        except Exception as exc:
            return _ok({
                "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                "isError": True,
            })

    if method == "resources/list":
        return _ok({"resources": _RESOURCES})

    if method == "resources/read":
        uri = str(params.get("uri") or "")
        resource_map: Dict[str, Callable[[], Dict[str, Any]]] = {
            "nse://market-status": nse_market_status,
            "nse://indices": nse_indices,
            "nse://bulk-block-deals": nse_bulk_block_deals,
            "bse://sensex": bse_sensex_quote,
        }
        fn = resource_map.get(uri)
        if fn is None:
            return _err(-32002, f"Resource not found: {uri}")
        data = fn()
        return _ok({
            "contents": [{
                "uri": uri,
                "mimeType": "application/json",
                "text": json.dumps(data, ensure_ascii=False, default=str),
            }]
        })

    if method == "prompts/list":
        return _ok({"prompts": _PROMPTS})

    if method == "prompts/get":
        pname = str(params.get("name") or "")
        if pname != "analyze_indian_equity":
            return _err(-32602, f"Unknown prompt: {pname}")
        sym = _clean_nse_symbol(str((params.get("arguments") or {}).get("symbol") or "RELIANCE"))
        return _ok({
            "description": _PROMPTS[0]["description"],
            "messages": [{
                "role": "user",
                "content": {
                    "type": "text",
                    "text": (
                        f"Use nse_equity_quote, bse_stock_quote, nse_corporate_actions, "
                        f"nse_corporate_announcements, and nse_option_chain_summary for {sym}, "
                        f"then synthesize key price, valuation, filings, and OI positioning facts."
                    ),
                },
            }],
        })

    return _err(-32601, f"Method not found: {method}")
