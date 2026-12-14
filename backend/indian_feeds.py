"""
Indian Market Intelligence Feeds:
  1. Tickertape Public Market Mood Index (MMI) & Stock Search/Scorecard
  2. Moneycontrol Public Market & Buzzing Stocks RSS Feeds
All feeds use public documented/RSS endpoints with short TTL caching and graceful
fallbacks so offline/rate-limited environments never break core endpoints.
"""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Tuple
from urllib.parse import quote

from curl_cffi import requests as cffi_requests

_MMI_CACHE: Tuple[float, Dict[str, Any]] | None = None
_MC_RSS_CACHE: Tuple[float, List[Dict[str, Any]]] | None = None
_TT_STOCK_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_TT_CIRCUIT_UNTIL: float = 0.0
_MC_CIRCUIT_UNTIL: float = 0.0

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
    """Fetch India Market Mood Index (MMI) from Tickertape public API."""
    global _MMI_CACHE, _TT_CIRCUIT_UNTIL
    if _MMI_CACHE and (time.time() - _MMI_CACHE[0]) < 180.0:
        return _MMI_CACHE[1]
    if time.time() < _TT_CIRCUIT_UNTIL:
        return _MMI_CACHE[1] if _MMI_CACHE else {"available": False, "value": None, "zone": "Unavailable", "source": "Tickertape MMI"}

    try:
        r = cffi_requests.get(
            "https://api.tickertape.in/mmi/now",
            impersonate="chrome",
            headers={"Accept": "application/json"},
            timeout=4,
        )
        if r.status_code == 200:
            payload = r.json()
            data = payload.get("data") or payload
            cur = float(data.get("currentValue", 50.0) or 50.0)
            out = {
                "available": True,
                "value": round(cur, 1),
                "zone": classify_mmi_zone(cur),
                "last_day": round(float(data.get("lastDay", {}).get("indicator", cur) if isinstance(data.get("lastDay"), dict) else (data.get("lastDay") or cur)), 1),
                "last_week": round(float(data.get("lastWeek", {}).get("indicator", cur) if isinstance(data.get("lastWeek"), dict) else (data.get("lastWeek") or cur)), 1),
                "source": "Tickertape MMI",
            }
            _MMI_CACHE = (time.time(), out)
            return out
    except Exception:
        _TT_CIRCUIT_UNTIL = time.time() + 60.0
    return _MMI_CACHE[1] if _MMI_CACHE else {"available": False, "value": None, "zone": "Unavailable", "source": "Tickertape MMI"}


def fetch_tickertape_stock_sync(symbol: str) -> Dict[str, Any]:
    """Fetch public Tickertape equity metadata/scorecard by NSE ticker."""
    global _TT_CIRCUIT_UNTIL
    clean = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    if not clean or clean.startswith("^") or "=" in clean or "-" in clean:
        return {"available": False, "symbol": symbol}

    cached = _TT_STOCK_CACHE.get(clean)
    if cached and (time.time() - cached[0]) < 300.0:
        return cached[1]
    if time.time() < _TT_CIRCUIT_UNTIL:
        return {"available": False, "symbol": symbol}

    try:
        r = cffi_requests.get(
            f"https://api.tickertape.in/search?text={quote(clean)}&types=stock&pageNumber=0",
            impersonate="chrome",
            headers={"Accept": "application/json"},
            timeout=4,
        )
        if r.status_code == 200:
            items = (r.json().get("data") or {}).get("stocks") or []
            match = next((it for it in items if (it.get("ticker") or "").upper() == clean), items[0] if items else None)
            if match:
                sid = match.get("sid")
                quote_info = match.get("quote") or {}
                out: Dict[str, Any] = {
                    "available": True,
                    "symbol": symbol,
                    "ticker": match.get("ticker", clean),
                    "sid": sid,
                    "name": match.get("name", clean),
                    "sector": match.get("sector", ""),
                    "market_cap_label": match.get("marketCap", ""),
                    "price": quote_info.get("price"),
                    "source": "Tickertape",
                }
                if sid:
                    try:
                        sc_r = cffi_requests.get(
                            f"https://api.tickertape.in/stocks/scorecard/{quote(str(sid))}",
                            impersonate="chrome",
                            headers={"Accept": "application/json"},
                            timeout=6,
                        )
                        if sc_r.status_code == 200:
                            sc_data = sc_r.json().get("data") or []
                            out["scorecard"] = {
                                item.get("name"): item.get("tag")
                                for item in sc_data
                                if isinstance(item, dict) and item.get("name")
                            }
                    except Exception:
                        pass
                _TT_STOCK_CACHE[clean] = (time.time(), out)
                return out
    except Exception:
        _TT_CIRCUIT_UNTIL = time.time() + 60.0
    return {"available": False, "symbol": symbol}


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
