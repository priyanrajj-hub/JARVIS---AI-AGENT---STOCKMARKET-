"""
Live Screener.in Fundamentals & Pro Trading Tools Engine.
Fetches real-time Screener.in ratios, Promoter/FII/DII shareholding, Pros/Cons,
and computes Fibonacci retracement levels, 5x MIS exposure ladder (₹10k min),
and exact NSE Equity Intraday brokerage/STT/breakeven calculations.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests

_SCREENER_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_SCREENER_CIRCUIT_UNTIL: float = 0.0


def parse_screener_peers(soup: BeautifulSoup) -> List[Dict[str, str]]:
    """Parse Screener.in #peers table (td cols: Name, CMP, P/E, MCap Cr, Div Yld, ..., ROCE)."""
    peers: List[Dict[str, str]] = []
    for tr in soup.select("#peers table tbody tr")[:6]:
        cols = [td.get_text(" ", strip=True) for td in tr.select("td")]
        if len(cols) >= 4:
            peers.append({
                "name": cols[0],
                "cmp": cols[1],
                "pe": cols[2],
                "mcap_cr": cols[3],
                "div_yield": cols[4] if len(cols) > 4 else "",
                "roce": cols[9] if len(cols) > 9 else "",
            })
    return peers


def fetch_screener_sync(symbol: str) -> Dict[str, Any]:
    """Fetch live Screener.in fundamentals, shareholding (Promoter/FII/DII) and Pros/Cons."""
    global _SCREENER_CIRCUIT_UNTIL
    clean = symbol.upper().replace(".NS", "").replace(".BO", "").strip()
    if clean.startswith("^") or "=" in clean or "-" in clean:
        return {"available": False, "symbol": symbol, "reason": "Screener.in covers Indian NSE/BSE equities."}

    cached = _SCREENER_CACHE.get(clean)
    if cached and (time.time() - cached[0]) < 300.0:
        return cached[1]

    if time.time() < _SCREENER_CIRCUIT_UNTIL:
        return {"available": False, "symbol": symbol, "reason": f"Screener.in temporarily unreachable for {clean}"}

    urls = [
        f"https://www.screener.in/company/{quote(clean)}/consolidated/",
        f"https://www.screener.in/company/{quote(clean)}/",
    ]
    html = ""
    used_url = ""
    for url in urls:
        try:
            r = cffi_requests.get(url, impersonate="chrome", timeout=4)
            if r.status_code == 200 and "top-ratios" in r.text:
                html = r.text
                used_url = url
                break
        except Exception:
            _SCREENER_CIRCUIT_UNTIL = time.time() + 60.0
            break

    if not html:
        return {"available": False, "symbol": symbol, "reason": f"No Screener.in profile found for {clean}"}

    soup = BeautifulSoup(html, "html.parser")
    ratios: Dict[str, str] = {}
    for li in soup.select("#top-ratios li"):
        name_el = li.select_one(".name")
        val_el = li.select_one(".value")
        if name_el and val_el:
            ratios[name_el.get_text(strip=True)] = " ".join(val_el.get_text(" ", strip=True).split())

    # If consolidated had empty ratios (e.g. standalone bank), fallback to standalone
    if not ratios.get("Market Cap") and "/consolidated/" in used_url:
        try:
            r2 = cffi_requests.get(urls[1], impersonate="chrome", timeout=10)
            if r2.status_code == 200 and "top-ratios" in r2.text:
                soup = BeautifulSoup(r2.text, "html.parser")
                used_url = urls[1]
                for li in soup.select("#top-ratios li"):
                    name_el = li.select_one(".name")
                    val_el = li.select_one(".value")
                    if name_el and val_el:
                        ratios[name_el.get_text(strip=True)] = " ".join(val_el.get_text(" ", strip=True).split())
        except Exception:
            pass

    shareholding: Dict[str, str] = {}
    for tr in soup.select("#shareholding table tbody tr"):
        cols = [td.get_text(" ", strip=True) for td in tr.select("td")]
        if len(cols) >= 2:
            k = cols[0].replace("+", "").strip()
            shareholding[k] = cols[-1]

    pros = [li.get_text(" ", strip=True) for li in soup.select(".pros li")][:5]
    cons = [li.get_text(" ", strip=True) for li in soup.select(".cons li")][:5]

    # Latest Quarterly Results (#quarters table)
    quarterly_latest: Dict[str, str] = {}
    q_headers = [th.get_text(" ", strip=True) for th in soup.select("#quarters table thead th")]
    latest_q_period = q_headers[-1] if len(q_headers) >= 2 else ""
    for tr in soup.select("#quarters table tbody tr"):
        cols = [td.get_text(" ", strip=True) for td in tr.select("td")]
        if len(cols) >= 2:
            metric = cols[0].replace("+", "").strip()
            if metric in ("Sales", "Operating Profit", "OPM %", "Net Profit", "EPS in Rs"):
                quarterly_latest[metric] = cols[-1]

    # Top Peer Companies (#peers table)
    peers = parse_screener_peers(soup)

    payload = {
        "available": True,
        "symbol": symbol,
        "screener_code": clean,
        "url": used_url,
        "ratios": ratios,
        "shareholding": shareholding,
        "quarterly_period": latest_q_period,
        "quarterly_latest": quarterly_latest,
        "peers": peers,
        "pros": pros,
        "cons": cons,
    }
    _SCREENER_CACHE[clean] = (time.time(), payload)
    return payload


async def fetch_screener(symbol: str) -> Dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fetch_screener_sync, symbol)


def compute_nse_trade_costs(buy_val: float, sell_val: float) -> Dict[str, float]:
    """
    Compute NSE Equity Intraday MIS transaction charges (brokerage, STT, exchange txn,
    SEBI turnover fee, stamp duty, and 18% GST). Shared across Trading Tools & Backtester.
    """
    buy_v = max(0.0, float(buy_val))
    sell_v = max(0.0, float(sell_val))
    turnover = buy_v + sell_v
    brokerage = min(20.0, buy_v * 0.0003) + min(20.0, sell_v * 0.0003)
    stt = round(sell_v * 0.00025, 4)
    exch_txn = round(turnover * 0.0000297, 4)
    sebi = round(turnover * 0.000001, 4)
    stamp = round(buy_v * 0.00003, 4)
    gst = round(0.18 * (brokerage + exch_txn + sebi), 4)
    total = round(brokerage + stt + exch_txn + sebi + stamp + gst, 2)
    return {
        "total_charges": total,
        "brokerage": round(brokerage, 2),
        "stt": round(stt, 2),
        "exchange_sebi": round(exch_txn + sebi, 2),
        "stamp": round(stamp, 2),
        "gst": round(gst, 2),
    }


def compute_trading_tools(
    price: float,
    day_high: float,
    day_low: float,
    pdh: Optional[float] = None,
    pdl: Optional[float] = None,
    capital: float = 10000.0,
) -> Dict[str, Any]:
    """
    Compute live Fibonacci retracement levels, 5x MIS exposure ladder (from ₹10k min),
    and NSE Equity Intraday MIS brokerage/STT/breakeven fees.
    """
    hi = max(day_high, pdh or day_high)
    lo = min(day_low, pdl or day_low)
    span = max(hi - lo, 0.01)

    fib_levels = [
        {"ratio": "0.0% (Low)", "price": round(lo, 2)},
        {"ratio": "23.6%", "price": round(lo + 0.236 * span, 2)},
        {"ratio": "38.2%", "price": round(lo + 0.382 * span, 2)},
        {"ratio": "50.0% (Mid)", "price": round(lo + 0.500 * span, 2)},
        {"ratio": "61.8% (Golden)", "price": round(lo + 0.618 * span, 2)},
        {"ratio": "78.6%", "price": round(lo + 0.786 * span, 2)},
        {"ratio": "100% (High)", "price": round(hi, 2)},
    ]

    cap = max(10000.0, float(capital))
    mis_exposure = cap * 5.0
    max_mis_qty = int(mis_exposure // max(price, 1.0))

    # NSE Equity Intraday MIS Charge Structure (buy + sell sample on max_mis_qty or 10 shares)
    sample_qty = max(1, min(max_mis_qty, 25) if max_mis_qty > 0 else 2)
    buy_val = sample_qty * price
    sell_val = sample_qty * price
    charges = compute_nse_trade_costs(buy_val, sell_val)
    total_charges = charges["total_charges"]
    breakeven_pts = round(total_charges / max(sample_qty, 1), 2)

    capital_tiers = []
    for c_tier in (10000, 20000, 50000, 100000):
        exp = c_tier * 5
        qty_5x = int(exp // max(price, 1.0))
        capital_tiers.append({
            "capital": c_tier,
            "mis_exposure_5x": exp,
            "max_shares": qty_5x,
            "pnl_at_1pct_move": round(qty_5x * price * 0.01, 2),
        })

    return {
        "fibonacci": fib_levels,
        "mis_calculator": {
            "capital": cap,
            "reference_price": round(float(price), 2),
            "mis_exposure_5x": round(mis_exposure, 2),
            "max_mis_qty": max_mis_qty,
            "sample_qty": sample_qty,
            "total_charges_inr": total_charges,
            "breakeven_points": breakeven_pts,
            "breakdown": {
                "brokerage": charges["brokerage"],
                "stt": charges["stt"],
                "exchange_sebi": charges["exchange_sebi"],
                "stamp": charges["stamp"],
                "gst": charges["gst"],
            },
        },
        "capital_tiers": capital_tiers,
    }
