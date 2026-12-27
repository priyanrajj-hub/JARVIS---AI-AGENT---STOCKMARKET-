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

import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from curl_cffi import requests as cffi_requests

_MMI_CACHE: Tuple[float, Dict[str, Any]] | None = None
_MC_RSS_CACHE: Tuple[float, List[Dict[str, Any]]] | None = None
_TT_STOCK_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_TT_SCREENER_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_TT_CIRCUIT_UNTIL: float = 0.0
_TT_HEADERS = {"Accept": "application/json", "Referer": "https://www.tickertape.in/"}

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


def fetch_tickertape_mmi_sync() -> Dict[str, Any]:
    """Fetch India Market Mood Index (MMI) + sub-indicators from Tickertape public API."""
    global _MMI_CACHE, _TT_CIRCUIT_UNTIL
    if _MMI_CACHE and (time.time() - _MMI_CACHE[0]) < 180.0:
        return _MMI_CACHE[1]
    if time.time() < _TT_CIRCUIT_UNTIL:
        return _MMI_CACHE[1] if _MMI_CACHE else {"available": False, "value": None, "zone": "Unavailable", "source": "Tickertape MMI"}

    try:
        r = cffi_requests.get(
            "https://api.tickertape.in/mmi/now",
            impersonate="chrome",
            headers=_TT_HEADERS,
            timeout=5,
        )
        if r.status_code == 200:
            payload = r.json()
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
    except Exception:
        _TT_CIRCUIT_UNTIL = time.time() + 60.0
    return _MMI_CACHE[1] if _MMI_CACHE else {"available": False, "value": None, "zone": "Unavailable", "source": "Tickertape MMI"}


def _tt_get_json(url: str, timeout: int = 5) -> Optional[Dict[str, Any]]:
    try:
        r = cffi_requests.get(url, impersonate="chrome", headers=_TT_HEADERS, timeout=timeout)
        if r.status_code == 200:
            res = r.json()
            if isinstance(res, dict):
                return res
    except Exception:
        pass
    return None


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


def fetch_tickertape_stock_sync(symbol: str) -> Dict[str, Any]:
    """
    Fetch rich public Tickertape equity intelligence for an NSE stock:
      - /search -> ticker, sid, live quote
      - /stocks/info/{sid} -> ratios vs industry P/E, P/B, DivYield, MCap rank, shareholders, 4w/52w perf
      - /stocks/peers/{sid}?tab=valuation -> peer valuation comparison
      - /stocks/holdings/{sid} -> 6-quarter shareholding history & QoQ institutional flow deltas
    """
    global _TT_CIRCUIT_UNTIL
    clean = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    if not clean or clean.startswith("^") or "=" in clean or "-" in clean or (not symbol.upper().endswith((".NS", ".BO")) and "." in symbol):
        return {"available": False, "symbol": symbol}
    if not symbol.upper().endswith((".NS", ".BO")):
        return {"available": False, "symbol": symbol, "reason": "Tickertape covers Indian NSE/BSE stocks."}

    cached = _TT_STOCK_CACHE.get(clean)
    if cached and (time.time() - cached[0]) < 300.0:
        return cached[1]
    if time.time() < _TT_CIRCUIT_UNTIL:
        return {"available": False, "symbol": symbol}

    search_json = _tt_get_json(f"https://api.tickertape.in/search?text={quote(clean)}&types=stock&pageNumber=0", timeout=4)
    if not search_json:
        _TT_CIRCUIT_UNTIL = time.time() + 45.0
        return {"available": False, "symbol": symbol}

    items = (search_json.get("data") or {}).get("stocks") or []
    match = next((it for it in items if (it.get("ticker") or "").upper() == clean), items[0] if items else None)
    if not match:
        return {"available": False, "symbol": symbol}

    sid = str(match.get("sid") or "").strip()
    quote_info = match.get("quote") or {}
    slug = str(match.get("slug") or "")
    out: Dict[str, Any] = {
        "available": True,
        "symbol": symbol,
        "ticker": match.get("ticker", clean),
        "sid": sid,
        "name": match.get("name", clean),
        "sector": match.get("sector", ""),
        "market_cap_cr": _opt_round(match.get("marketCap"), 2),
        "price": _opt_round(quote_info.get("price"), 2),
        "url": f"https://www.tickertape.in{slug}" if slug.startswith("/") else "",
        "ratios": {},
        "peers": [],
        "holdings_history": [],
        "holdings_qoq": {},
        "source": "Tickertape Live API",
    }

    if sid:
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_info = pool.submit(_tt_get_json, f"https://api.tickertape.in/stocks/info/{quote(sid)}", 5)
            f_peers = pool.submit(_tt_get_json, f"https://api.tickertape.in/stocks/peers/{quote(sid)}?tab=valuation", 5)
            f_hold = pool.submit(_tt_get_json, f"https://api.tickertape.in/stocks/holdings/{quote(sid)}", 5)
            info_json, peers_json, hold_json = f_info.result(), f_peers.result(), f_hold.result()

        if info_json and isinstance(info_json.get("data"), dict):
            d_info = info_json["data"]
            meta = d_info.get("info") or {}
            rat = d_info.get("ratios") or {}
            slug2 = str(d_info.get("slug") or slug)
            if slug2.startswith("/"):
                out["url"] = f"https://www.tickertape.in{slug2}"
            out["sector"] = meta.get("sector") or out["sector"]
            out["description"] = str(meta.get("description") or "")[:360]
            out["isin"] = d_info.get("isin") or ""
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


def fetch_tickertape_screener_sync(
    sort_by: str = "mrktCapf",
    max_pe: Optional[float] = None,
    min_roe: Optional[float] = None,
    sector: Optional[str] = None,
    count: int = 80,
) -> Dict[str, Any]:
    """Query the live Tickertape NSE stock screener API with P/E, ROE, EPS growth & 52W filters."""
    global _TT_CIRCUIT_UNTIL
    sort_field, sort_order = _TT_ALLOWED_SORTS.get(sort_by, ("mrktCapf", -1))
    capped = max(10, min(150, int(count)))
    cache_key = f"{sort_field}:{sort_order}:{max_pe}:{min_roe}:{sector}:{capped}"
    cached = _TT_SCREENER_CACHE.get(cache_key)
    if cached and (time.time() - cached[0]) < 180.0:
        return cached[1]
    if time.time() < _TT_CIRCUIT_UNTIL:
        return {"available": False, "items": [], "count": 0, "sectors": [], "source": "Tickertape Screener"}

    match: Dict[str, Any] = {}
    if max_pe is not None and max_pe > 0:
        match["apef"] = {"$gt": 0, "$lte": float(max_pe)}
    elif sort_field == "apef":
        match["apef"] = {"$gt": 0}
    if min_roe is not None:
        match["roe"] = {"$gte": float(min_roe)}
    if sector and sector.upper() != "ALL":
        match["sector"] = sector

    body = {
        "match": match,
        "sortBy": sort_field,
        "sortOrder": sort_order,
        "project": ["ticker", "name", "lastPrice", "apef", "pr1d", "pbr", "roe", "divDps", "mrktCapf", "52wpct", "epsg"],
        "offset": 0,
        "count": capped,
    }
    try:
        r = cffi_requests.post(
            "https://api.tickertape.in/screener/query",
            impersonate="chrome",
            headers={**_TT_HEADERS, "Content-Type": "application/json"},
            json=body,
            timeout=8,
        )
        if r.status_code == 200:
            raw_list = (r.json().get("data") or {}).get("results") or []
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
                "source": "Tickertape Live Screener API",
                "sort_by": sort_by,
                "count": len(items),
                "sectors": sectors_avail,
                "items": items,
            }
            _TT_SCREENER_CACHE[cache_key] = (time.time(), out)
            return out
    except Exception:
        _TT_CIRCUIT_UNTIL = time.time() + 45.0
    return {"available": False, "items": [], "count": 0, "sectors": [], "source": "Tickertape Screener"}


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
