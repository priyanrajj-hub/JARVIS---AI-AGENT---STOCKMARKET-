"""
Big Sharks, Institutional Funds & Famous Investors Live Intelligence Engine.
Combines verified public quant/value methodologies (BlackRock, Jane Street,
J.P. Morgan, Citadel, Renaissance, Warren Buffett, Ray Dalio, Indian Sharks)
with LIVE real-time online news & FII/DII institutional RSS feeds.
"""

from __future__ import annotations

import asyncio
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Tuple
from urllib.parse import quote

from curl_cffi import requests as cffi_requests

from .market_data import _score_headline

_EXECUTOR = ThreadPoolExecutor(max_workers=4)
_SHARKS_CACHE: Tuple[float, Dict[str, Any]] | None = None

BIG_SHARK_PROFILES = [
    {
        "id": "blackrock",
        "name": "BlackRock (Aladdin)",
        "tier": "BIG 3",
        "aum_focus": "Global ETFs, Macro Risk-Parity & Aladdin Factor Risk",
        "key_figures": "Larry Fink",
        "core_algo": "Multi-factor risk decomposition (VIX, Rates, Credit, VaR 95%) & passive/active index flows.",
        "watch_tickers": ["RELIANCE.NS", "HDFCBANK.NS", "INFY.NS", "NVDA"],
    },
    {
        "id": "jane_street",
        "name": "Jane Street",
        "tier": "QUANT SHARK",
        "aum_focus": "Quantitative Market Making, ETF Arbitrage & Options Volatility",
        "key_figures": "Quant Desk",
        "core_algo": "Order-Flow Imbalance (OFI), statistical arbitrage mean-reversion, microstructure spread capture.",
        "watch_tickers": ["^NSEBANK", "^NSEI", "HDFCBANK.NS", "ICICIBANK.NS"],
    },
    {
        "id": "jpmorgan",
        "name": "J.P. Morgan",
        "tier": "BIG 3",
        "aum_focus": "Institutional Prime Brokerage, LOXM Execution & Global Macro",
        "key_figures": "Jamie Dimon",
        "core_algo": "VWAP/TWAP execution minimization, deep liquidity block detection & cross-sector momentum.",
        "watch_tickers": ["ICICIBANK.NS", "TCS.NS", "BHARTIARTL.NS", "AAPL"],
    },
    {
        "id": "citadel_rentech",
        "name": "Citadel & Renaissance Tech",
        "tier": "QUANT SHARK",
        "aum_focus": "Multi-Manager Pod Trading & Medallion Stat-Arb",
        "key_figures": "Ken Griffin · Jim Simons Legacy",
        "core_algo": "Short-horizon non-linear ML pattern extraction, variance-ratio regimes & market-neutral alpha.",
        "watch_tickers": ["NVDA", "INFY.NS", "BAJFINANCE.NS", "TRENT.NS"],
    },
    {
        "id": "global_legends",
        "name": "Berkshire · Bridgewater · Scion · ARK",
        "tier": "FAMOUS INVESTORS",
        "aum_focus": "Value Moats, All-Weather Macro, Contrarian & Disruptive AI",
        "key_figures": "Warren Buffett · Ray Dalio · Michael Burry · Cathie Wood",
        "core_algo": "Intrinsic moat compounding, All-Weather inflation/growth parity, deep-value contrarian & AI beta.",
        "watch_tickers": ["AAPL", "NVDA", "TSLA", "GC=F"],
    },
    {
        "id": "indian_sharks",
        "name": "Indian Market Sharks & FII/DII",
        "tier": "INDIA SHARKS",
        "aum_focus": "NSE Bulk/Block Deals, FII/DII Institutional Flows & High-Conviction Mid/Large Caps",
        "key_figures": "Rakesh Jhunjhunwala Legacy (Rare) · Vijay Kedia · Ashish Kacholia · Radhakishan Damani",
        "core_algo": "Earnings growth + sector leadership + FII/DII institutional accumulation & bulk-deal breakouts.",
        "watch_tickers": ["TITAN.NS", "DMART.NS", "HAL.NS", "BSE.NS"],
    },
]


def _fetch_rss(query: str, category: str, limit: int = 8) -> List[Dict[str, Any]]:
    url = f"https://news.google.com/rss/search?q={quote(query)}&hl=en-IN&gl=IN&ceid=IN:en"
    items: List[Dict[str, Any]] = []
    try:
        r = cffi_requests.get(url, impersonate="chrome", timeout=10)
        root = ET.fromstring(r.text)
        for item in root.findall("./channel/item")[:limit]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            src_el = item.find("source")
            src = src_el.text.strip() if src_el is not None and src_el.text else "Financial Press"
            if title:
                items.append({
                    "title": title,
                    "link": link,
                    "published": pub,
                    "source": src,
                    "category": category,
                    "sentiment": _score_headline(title),
                })
    except Exception:
        pass
    return items


def fetch_sharks_intel_sync(force: bool = False) -> Dict[str, Any]:
    global _SHARKS_CACHE
    if not force and _SHARKS_CACHE and (time.time() - _SHARKS_CACHE[0]) < 120.0:
        return _SHARKS_CACHE[1]

    feeds = [
        ("BlackRock Jane Street JPMorgan Citadel quant market", "Big 3 & Quants"),
        ("FII DII NSE Nifty India institutional equity flow", "FII / DII & NSE"),
        ("Warren Buffett Ray Dalio Michael Burry Cathie Wood stock market", "Famous Investors"),
        ("NSE bulk deal block deal Vijay Kedia Ashish Kacholia Damani", "Indian Sharks"),
    ]
    futures = [_EXECUTOR.submit(_fetch_rss, q, cat, 7) for q, cat in feeds]
    all_news: List[Dict[str, Any]] = []
    seen = set()
    for fut in futures:
        for it in fut.result(timeout=14):
            if it["title"] not in seen:
                seen.add(it["title"])
                all_news.append(it)

    bull_cnt = sum(1 for n in all_news if n["sentiment"] == "BULLISH")
    bear_cnt = sum(1 for n in all_news if n["sentiment"] == "BEARISH")
    overall = "BULLISH" if bull_cnt > bear_cnt + 1 else ("BEARISH" if bear_cnt > bull_cnt + 1 else "MIXED / NEUTRAL")

    payload = {
        "profiles": BIG_SHARK_PROFILES,
        "live_news": all_news,
        "sentiment_summary": {
            "overall": overall,
            "bullish_count": bull_cnt,
            "bearish_count": bear_cnt,
            "total": len(all_news),
        },
    }
    _SHARKS_CACHE = (time.time(), payload)
    return payload


async def fetch_sharks_intel(force: bool = False) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_sharks_intel_sync, force)
