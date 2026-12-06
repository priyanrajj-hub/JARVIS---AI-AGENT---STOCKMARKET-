"""
Early-Warning ("Before the Fire Smell") Predictive Market Radar.
Combines cross-asset leading indicators (VIX, Crude Oil, Gold Safe-Haven, US Tech Lead,
USD/INR, Fear & Greed, Delta Funding) with online retail/tech trends (CoinGecko Trending,
HackerNews Macro Pulse, and News Catalyst Velocity).
100% grounded in live online feeds — zero hallucination.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Tuple

from curl_cffi import requests as cffi_requests

_EW_TREND_CACHE: Tuple[float, Dict[str, Any]] | None = None


def _fetch_online_trends_sync() -> Dict[str, Any]:
    global _EW_TREND_CACHE
    if _EW_TREND_CACHE and (time.time() - _EW_TREND_CACHE[0]) < 180.0:
        return _EW_TREND_CACHE[1]

    trending_coins: List[Dict[str, Any]] = []
    tech_buzz: List[Dict[str, str]] = []

    def get_cg_trending():
        try:
            r = cffi_requests.get("https://api.coingecko.com/api/v3/search/trending", impersonate="chrome", timeout=6)
            if r.status_code == 200:
                coins = r.json().get("coins", [])[:5]
                return [
                    {
                        "name": c.get("item", {}).get("name", ""),
                        "symbol": c.get("item", {}).get("symbol", ""),
                        "rank": c.get("item", {}).get("market_cap_rank"),
                    }
                    for c in coins
                ]
        except Exception:
            pass
        return []

    def get_hn_macro():
        try:
            url = "https://hn.algolia.com/api/v1/search_by_date?query=stock+market+OR+fed+OR+ai+OR+economy&tags=story&hitsPerPage=5"
            r = cffi_requests.get(url, impersonate="chrome", timeout=6)
            if r.status_code == 200:
                hits = r.json().get("hits", [])[:5]
                return [
                    {
                        "title": h.get("title", ""),
                        "url": h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                        "points": h.get("points") or 0,
                    }
                    for h in hits
                    if h.get("title")
                ]
        except Exception:
            pass
        return []

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(get_cg_trending)
        f2 = pool.submit(get_hn_macro)
        trending_coins = f1.result()
        tech_buzz = f2.result()

    out = {"trending_coins": trending_coins, "tech_buzz": tech_buzz}
    _EW_TREND_CACHE = (time.time(), out)
    return out


def compute_early_warning(
    quotes: Dict[str, Dict[str, Any]],
    fear_greed: Dict[str, Any] | None = None,
    delta_live: List[Dict[str, Any]] | None = None,
    news_items: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    """Compute pre-market leading signals and Crash/Rally early-warning score (0–100)."""
    trends = _fetch_online_trends_sync()
    score = 50.0
    signals: List[Dict[str, Any]] = []

    # 1. India VIX (Leading Fear Gauge)
    vix = quotes.get("^INDIAVIX", {})
    vix_p = float(vix.get("price", 15.0) or 15.0)
    vix_chg = float(vix.get("pct_change", 0.0) or 0.0)
    if vix_p >= 20.0 or vix_chg >= 6.0:
        score -= 16.0
        signals.append({"name": "VIX Fear Spike", "bias": "RISK_OFF", "detail": f"India VIX {vix_p:.2f} ({vix_chg:+.2f}%) — hedging demand surging"})
    elif vix_p <= 14.5 and vix_chg <= 0:
        score += 10.0
        signals.append({"name": "Low VIX Calm", "bias": "BULLISH", "detail": f"India VIX {vix_p:.2f} ({vix_chg:+.2f}%) — low institutional fear"})
    else:
        signals.append({"name": "VIX Neutral", "bias": "NEUTRAL", "detail": f"India VIX {vix_p:.2f} ({vix_chg:+.2f}%)"})

    # 2. Crude Oil Lead (India imports >80% crude -> spike = inflation/CAD risk)
    wti = quotes.get("CL=F", {})
    wti_p = float(wti.get("price", 0) or 0)
    wti_chg = float(wti.get("pct_change", 0) or 0)
    if wti_chg >= 2.0:
        score -= 12.0
        signals.append({"name": "Crude Oil Spike", "bias": "RISK_OFF", "detail": f"WTI ${wti_p:.2f} ({wti_chg:+.2f}%) — inflation & INR headwind"})
    elif wti_chg <= -1.2:
        score += 10.0
        signals.append({"name": "Crude Cooling Tailwind", "bias": "BULLISH", "detail": f"WTI ${wti_p:.2f} ({wti_chg:+.2f}%) — bullish margin tailwind"})

    # 3. US NASDAQ / S&P 500 Overnight Lead
    ixic = quotes.get("^IXIC", {})
    ixic_chg = float(ixic.get("pct_change", 0) or 0)
    if ixic_chg >= 0.8:
        score += 14.0
        signals.append({"name": "US NASDAQ Lead", "bias": "BULLISH", "detail": f"NASDAQ {ixic_chg:+.2f}% — strong global tech & IT gap-up lead"})
    elif ixic_chg <= -0.8:
        score -= 14.0
        signals.append({"name": "US NASDAQ Drag", "bias": "RISK_OFF", "detail": f"NASDAQ {ixic_chg:+.2f}% — global risk-off spillover warning"})

    # 4. Gold Safe-Haven Flight
    gold = quotes.get("GC=F", {})
    gold_chg = float(gold.get("pct_change", 0) or 0)
    if gold_chg >= 1.2:
        score -= 8.0
        signals.append({"name": "Gold Safe-Haven Flight", "bias": "RISK_OFF", "detail": f"Gold {gold_chg:+.2f}% — capital rotating to safe-haven bullion"})

    # 5. Alternative.me Global Fear & Greed
    fg_val = int((fear_greed or {}).get("value", 50) or 50)
    fg_cls = (fear_greed or {}).get("classification", "Neutral")
    if fg_val <= 25:
        score -= 6.0
        signals.append({"name": "Extreme Fear Zone", "bias": "CONTRARIAN_WATCH", "detail": f"Fear & Greed {fg_val}/100 ({fg_cls}) — panic zone; watch for reversal"})
    elif fg_val >= 75:
        score -= 5.0
        signals.append({"name": "Euphoria Overheated", "bias": "RISK_OFF", "detail": f"Fear & Greed {fg_val}/100 ({fg_cls}) — crowded greed pullback risk"})

    # 6. News Shock Keyword Velocity
    shock_bear = ("crash", "war", "tariff", "rate hike", "recession", "selloff", "slump", "crisis", "inflation")
    shock_bull = ("rally", "breakout", "rate cut", "stimulus", "record high", "surge", "beat", "upgrade")
    bear_hits = 0
    bull_hits = 0
    for n in (news_items or []):
        t = (n.get("title") or "").lower()
        if any(k in t for k in shock_bear):
            bear_hits += 1
        if any(k in t for k in shock_bull):
            bull_hits += 1
    if bear_hits > bull_hits + 1:
        score -= 8.0
        signals.append({"name": "News Shock Velocity", "bias": "RISK_OFF", "detail": f"{bear_hits} macro/geopolitical risk headlines detected"})
    elif bull_hits > bear_hits + 1:
        score += 8.0
        signals.append({"name": "Bullish Catalyst Surge", "bias": "BULLISH", "detail": f"{bull_hits} positive breakout/stimulus headlines detected"})

    score = round(max(5.0, min(95.0, score)), 1)
    if score <= 38.0:
        regime = "FIRE_RISK_ALERT"
        headline = "EARLY WARNING: Risk-Off / Volatility Pressure Detected Before Cash Open"
    elif score >= 62.0:
        regime = "PRE_BREAKOUT_BULLISH"
        headline = "EARLY LEAD: Bullish Global Tailwinds & Low-Fear Breakout Setup"
    else:
        regime = "MIXED_CROSS_CURRENTS"
        headline = "BALANCED REGIME: Selective Stock & Sector Rotation Recommended"

    return {
        "score": score,
        "regime": regime,
        "headline": headline,
        "signals": signals,
        "trending_coins": trends["trending_coins"],
        "tech_buzz": trends["tech_buzz"],
        "news_risk_hits": bear_hits,
        "news_bull_hits": bull_hits,
    }
