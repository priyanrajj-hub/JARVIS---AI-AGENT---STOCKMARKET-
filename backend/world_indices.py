"""
Index of World Today — Global Stock Indices, Index Funds (ETFs) & Exchange Company Counts.
Uses batched Yahoo Finance spark endpoints (60s TTL cache) with zero fabricated quotes.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from .market_data import _fetch_spark_batch
from .sectors import ALL_STOCK_SYMBOLS
from .us_universe import ALL_US_SYMBOLS

_WORLD_CACHE_LOCK = threading.Lock()
_WORLD_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_WORLD_TTL_SEC = 60.0

INDEX_ICON_MAP: Dict[str, str] = {
    "^NSEI": "/logos/indices/nifty50.svg",
    "^BSESN": "/logos/indices/sensex.svg",
    "^NSEBANK": "/logos/indices/banknifty.svg",
    "^CNXIT": "/logos/indices/niftyit.svg",
    "^GSPC": "/logos/indices/sp500.svg",
    "^IXIC": "/logos/indices/nasdaq.svg",
    "^NDX": "/logos/indices/ndx.svg",
    "^DJI": "/logos/indices/dow30.svg",
    "^RUT": "/logos/indices/rut.svg",
    "^GSPTSE": "/logos/indices/tsx.svg",
    "^BVSP": "/logos/indices/bvsp.svg",
    "^MXX": "/logos/indices/mxx.svg",
    "^FTSE": "/logos/indices/ftse.svg",
    "^GDAXI": "/logos/indices/dax.svg",
    "^FCHI": "/logos/indices/cac.svg",
    "^STOXX50E": "/logos/indices/stoxx50.svg",
    "^SSMI": "/logos/indices/smi.svg",
    "^IBEX": "/logos/indices/ibex.svg",
    "FTSEMIB.MI": "/logos/indices/mib.svg",
    "^AEX": "/logos/indices/aex.svg",
    "^N225": "/logos/indices/nikkei.svg",
    "^HSI": "/logos/indices/hsi.svg",
    "000001.SS": "/logos/indices/sse.svg",
    "^KS11": "/logos/indices/kospi.svg",
    "^TWII": "/logos/indices/taiex.svg",
    "^AXJO": "/logos/indices/asx.svg",
    "^STI": "/logos/indices/sti.svg",
    "^JKSE": "/logos/indices/jkse.svg",
    "^KLSE": "/logos/indices/klci.svg",
    "^TA125.TA": "/logos/indices/ta125.svg",
    # Global & India Index Funds (ETFs)
    "VT": "/logos/indices/vanguard.svg",
    "VGK": "/logos/indices/vanguard.svg",
    "ACWI": "/logos/indices/ishares.svg",
    "EWJ": "/logos/indices/ishares.svg",
    "FXI": "/logos/indices/ishares.svg",
    "EEM": "/logos/indices/ishares.svg",
    "INDA": "/logos/indices/ishares.svg",
    "SPY": "/logos/spy.webp",
    "QQQ": "/logos/qqq.webp",
    "DIA": "/logos/dia.webp",
    "IWM": "/logos/iwm.webp",
    "NIFTYBEES.NS": "/logos/indices/nippon.png",
    "JUNIORBEES.NS": "/logos/indices/nippon.png",
    "MID150BEES.NS": "/logos/indices/nippon.png",
    "BANKBEES.NS": "/logos/indices/nippon.png",
}


def get_exchange_company_counts() -> List[Dict[str, Any]]:
    """Verified approximate listed company & constituent counts for major exchanges."""
    return [
        {
            "id": "NSE",
            "name": "NSE India",
            "index_name": "NIFTY 50",
            "symbol": "^NSEI",
            "iso2": "in",
            "emblem": "/logos/indices/nifty50.svg",
            "listed_companies": "~2,850+",
            "listed_companies_num": 2850,
            "index_constituents": 50,
            "detail": "Main Board + Emerge SME · NIFTY 50 has 50 cos · Bank Nifty 12",
            "tracked_in_app": len(ALL_STOCK_SYMBOLS),
        },
        {
            "id": "BSE",
            "name": "BSE India",
            "index_name": "SENSEX",
            "symbol": "^BSESN",
            "iso2": "in",
            "emblem": "/logos/indices/sensex.svg",
            "listed_companies": "~5,400+",
            "listed_companies_num": 5400,
            "index_constituents": 30,
            "detail": "~4,900+ actively traded · SENSEX tracks 30 blue-chips",
            "tracked_in_app": len(ALL_STOCK_SYMBOLS),
        },
        {
            "id": "SP500",
            "name": "S&P 500",
            "index_name": "S&P 500",
            "symbol": "^GSPC",
            "iso2": "us",
            "emblem": "/logos/indices/sp500.svg",
            "listed_companies": "500",
            "listed_companies_num": 500,
            "index_constituents": 500,
            "stocks_lines": 503,
            "detail": "500 large-cap US companies (503 common stock lines)",
            "tracked_in_app": len(ALL_US_SYMBOLS),
        },
        {
            "id": "NASDAQ",
            "name": "NASDAQ",
            "index_name": "NASDAQ Composite",
            "symbol": "^IXIC",
            "iso2": "us",
            "emblem": "/logos/indices/nasdaq.svg",
            "listed_companies": "~3,350+",
            "listed_companies_num": 3350,
            "index_constituents": 100,
            "detail": "Composite ~3,350+ cos · NASDAQ-100 tracks 100 non-financials",
            "tracked_in_app": len(ALL_US_SYMBOLS),
        },
        {
            "id": "DOW",
            "name": "Dow Jones",
            "index_name": "DOW 30",
            "symbol": "^DJI",
            "iso2": "us",
            "emblem": "/logos/indices/dow30.svg",
            "listed_companies": "30",
            "listed_companies_num": 30,
            "index_constituents": 30,
            "detail": "30 price-weighted US blue-chip industrial leaders",
            "tracked_in_app": 30,
        },
    ]


WORLD_INDICES_CATALOG: List[Dict[str, Any]] = [
    # --- India ---
    {
        "symbol": "^NSEI",
        "name": "NIFTY 50",
        "country": "India",
        "iso2": "in",
        "region": "India",
        "companies_label": "50 (of ~2,850+)",
        "companies_num": 50,
        "exchange": "NSE",
        "etf_symbol": "NIFTYBEES.NS",
        "etf_label": "NIFTYBEES",
        "tz": "Asia/Kolkata",
        "open_hhmm": 915,
        "close_hhmm": 1530,
    },
    {
        "symbol": "^BSESN",
        "name": "BSE SENSEX",
        "country": "India",
        "iso2": "in",
        "region": "India",
        "companies_label": "30 (of ~5,400+)",
        "companies_num": 30,
        "exchange": "BSE",
        "etf_symbol": "INDA",
        "etf_label": "INDA",
        "tz": "Asia/Kolkata",
        "open_hhmm": 915,
        "close_hhmm": 1530,
    },
    {
        "symbol": "^NSEBANK",
        "name": "NIFTY BANK",
        "country": "India",
        "iso2": "in",
        "region": "India",
        "companies_label": "12",
        "companies_num": 12,
        "exchange": "NSE",
        "etf_symbol": "BANKBEES.NS",
        "etf_label": "BANKBEES",
        "tz": "Asia/Kolkata",
        "open_hhmm": 915,
        "close_hhmm": 1530,
    },
    {
        "symbol": "^CNXIT",
        "name": "NIFTY IT",
        "country": "India",
        "iso2": "in",
        "region": "India",
        "companies_label": "10",
        "companies_num": 10,
        "exchange": "NSE",
        "etf_symbol": None,
        "etf_label": None,
        "tz": "Asia/Kolkata",
        "open_hhmm": 915,
        "close_hhmm": 1530,
    },
    # --- Americas ---
    {
        "symbol": "^GSPC",
        "name": "S&P 500",
        "country": "United States",
        "iso2": "us",
        "region": "Americas",
        "companies_label": "500 (503 lines)",
        "companies_num": 500,
        "exchange": "NYSE/NASDAQ",
        "etf_symbol": "SPY",
        "etf_label": "SPY",
        "tz": "America/New_York",
        "open_hhmm": 930,
        "close_hhmm": 1600,
    },
    {
        "symbol": "^IXIC",
        "name": "NASDAQ Composite",
        "country": "United States",
        "iso2": "us",
        "region": "Americas",
        "companies_label": "~3,350+",
        "companies_num": 3350,
        "exchange": "NASDAQ",
        "etf_symbol": "QQQ",
        "etf_label": "QQQ",
        "tz": "America/New_York",
        "open_hhmm": 930,
        "close_hhmm": 1600,
    },
    {
        "symbol": "^NDX",
        "name": "NASDAQ-100",
        "country": "United States",
        "iso2": "us",
        "region": "Americas",
        "companies_label": "100",
        "companies_num": 100,
        "exchange": "NASDAQ",
        "etf_symbol": "QQQ",
        "etf_label": "QQQ",
        "tz": "America/New_York",
        "open_hhmm": 930,
        "close_hhmm": 1600,
    },
    {
        "symbol": "^DJI",
        "name": "Dow Jones 30",
        "country": "United States",
        "iso2": "us",
        "region": "Americas",
        "companies_label": "30",
        "companies_num": 30,
        "exchange": "NYSE/NASDAQ",
        "etf_symbol": "DIA",
        "etf_label": "DIA",
        "tz": "America/New_York",
        "open_hhmm": 930,
        "close_hhmm": 1600,
    },
    {
        "symbol": "^RUT",
        "name": "Russell 2000",
        "country": "United States",
        "iso2": "us",
        "region": "Americas",
        "companies_label": "~2,000",
        "companies_num": 2000,
        "exchange": "US Small Cap",
        "etf_symbol": "IWM",
        "etf_label": "IWM",
        "tz": "America/New_York",
        "open_hhmm": 930,
        "close_hhmm": 1600,
    },
    {
        "symbol": "^GSPTSE",
        "name": "S&P/TSX Composite",
        "country": "Canada",
        "iso2": "ca",
        "region": "Americas",
        "companies_label": "~220+",
        "companies_num": 220,
        "exchange": "TSX",
        "etf_symbol": None,
        "etf_label": None,
        "tz": "America/Toronto",
        "open_hhmm": 930,
        "close_hhmm": 1600,
    },
    {
        "symbol": "^BVSP",
        "name": "Ibovespa",
        "country": "Brazil",
        "iso2": "br",
        "region": "Americas",
        "companies_label": "~85",
        "companies_num": 85,
        "exchange": "B3",
        "etf_symbol": None,
        "etf_label": None,
        "tz": "America/Sao_Paulo",
        "open_hhmm": 1000,
        "close_hhmm": 1700,
    },
    {
        "symbol": "^MXX",
        "name": "S&P/BMV IPC",
        "country": "Mexico",
        "iso2": "mx",
        "region": "Americas",
        "companies_label": "35",
        "companies_num": 35,
        "exchange": "BMV",
        "etf_symbol": None,
        "etf_label": None,
        "tz": "America/Mexico_City",
        "open_hhmm": 830,
        "close_hhmm": 1500,
    },
    # --- Europe ---
    {
        "symbol": "^FTSE",
        "name": "FTSE 100",
        "country": "United Kingdom",
        "iso2": "gb",
        "region": "Europe",
        "companies_label": "100",
        "companies_num": 100,
        "exchange": "LSE",
        "etf_symbol": "VGK",
        "etf_label": "VGK",
        "tz": "Europe/London",
        "open_hhmm": 800,
        "close_hhmm": 1630,
    },
    {
        "symbol": "^GDAXI",
        "name": "DAX 40",
        "country": "Germany",
        "iso2": "de",
        "region": "Europe",
        "companies_label": "40",
        "companies_num": 40,
        "exchange": "XETRA",
        "etf_symbol": "VGK",
        "etf_label": "VGK",
        "tz": "Europe/Berlin",
        "open_hhmm": 900,
        "close_hhmm": 1730,
    },
    {
        "symbol": "^FCHI",
        "name": "CAC 40",
        "country": "France",
        "iso2": "fr",
        "region": "Europe",
        "companies_label": "40",
        "companies_num": 40,
        "exchange": "Euronext Paris",
        "etf_symbol": "VGK",
        "etf_label": "VGK",
        "tz": "Europe/Paris",
        "open_hhmm": 900,
        "close_hhmm": 1730,
    },
    {
        "symbol": "^STOXX50E",
        "name": "EURO STOXX 50",
        "country": "Eurozone",
        "iso2": "eu",
        "region": "Europe",
        "companies_label": "50",
        "companies_num": 50,
        "exchange": "STOXX",
        "etf_symbol": "VGK",
        "etf_label": "VGK",
        "tz": "Europe/Berlin",
        "open_hhmm": 900,
        "close_hhmm": 1730,
    },
    {
        "symbol": "^SSMI",
        "name": "SMI Switzerland",
        "country": "Switzerland",
        "iso2": "ch",
        "region": "Europe",
        "companies_label": "20",
        "companies_num": 20,
        "exchange": "SIX",
        "etf_symbol": "VGK",
        "etf_label": "VGK",
        "tz": "Europe/Zurich",
        "open_hhmm": 900,
        "close_hhmm": 1730,
    },
    {
        "symbol": "^IBEX",
        "name": "IBEX 35",
        "country": "Spain",
        "iso2": "es",
        "region": "Europe",
        "companies_label": "35",
        "companies_num": 35,
        "exchange": "BME",
        "etf_symbol": "VGK",
        "etf_label": "VGK",
        "tz": "Europe/Madrid",
        "open_hhmm": 900,
        "close_hhmm": 1730,
    },
    {
        "symbol": "FTSEMIB.MI",
        "name": "FTSE MIB",
        "country": "Italy",
        "iso2": "it",
        "region": "Europe",
        "companies_label": "40",
        "companies_num": 40,
        "exchange": "Borsa Italiana",
        "etf_symbol": "VGK",
        "etf_label": "VGK",
        "tz": "Europe/Rome",
        "open_hhmm": 900,
        "close_hhmm": 1730,
    },
    {
        "symbol": "^AEX",
        "name": "AEX Amsterdam",
        "country": "Netherlands",
        "iso2": "nl",
        "region": "Europe",
        "companies_label": "25",
        "companies_num": 25,
        "exchange": "Euronext AMS",
        "etf_symbol": "VGK",
        "etf_label": "VGK",
        "tz": "Europe/Amsterdam",
        "open_hhmm": 900,
        "close_hhmm": 1730,
    },
    # --- Asia-Pacific & Middle East ---
    {
        "symbol": "^N225",
        "name": "Nikkei 225",
        "country": "Japan",
        "iso2": "jp",
        "region": "Asia-Pacific",
        "companies_label": "225",
        "companies_num": 225,
        "exchange": "TSE",
        "etf_symbol": "EWJ",
        "etf_label": "EWJ",
        "tz": "Asia/Tokyo",
        "open_hhmm": 900,
        "close_hhmm": 1530,
    },
    {
        "symbol": "^HSI",
        "name": "Hang Seng",
        "country": "Hong Kong",
        "iso2": "hk",
        "region": "Asia-Pacific",
        "companies_label": "~83",
        "companies_num": 83,
        "exchange": "HKEX",
        "etf_symbol": "FXI",
        "etf_label": "FXI",
        "tz": "Asia/Hong_Kong",
        "open_hhmm": 930,
        "close_hhmm": 1600,
    },
    {
        "symbol": "000001.SS",
        "name": "SSE Composite",
        "country": "China",
        "iso2": "cn",
        "region": "Asia-Pacific",
        "companies_label": "~2,200+",
        "companies_num": 2200,
        "exchange": "SSE",
        "etf_symbol": "FXI",
        "etf_label": "FXI",
        "tz": "Asia/Shanghai",
        "open_hhmm": 930,
        "close_hhmm": 1500,
    },
    {
        "symbol": "^KS11",
        "name": "KOSPI",
        "country": "South Korea",
        "iso2": "kr",
        "region": "Asia-Pacific",
        "companies_label": "~840+",
        "companies_num": 840,
        "exchange": "KRX",
        "etf_symbol": "EEM",
        "etf_label": "EEM",
        "tz": "Asia/Seoul",
        "open_hhmm": 900,
        "close_hhmm": 1530,
    },
    {
        "symbol": "^TWII",
        "name": "TAIEX",
        "country": "Taiwan",
        "iso2": "tw",
        "region": "Asia-Pacific",
        "companies_label": "~1,000+",
        "companies_num": 1000,
        "exchange": "TWSE",
        "etf_symbol": "EEM",
        "etf_label": "EEM",
        "tz": "Asia/Taipei",
        "open_hhmm": 900,
        "close_hhmm": 1330,
    },
    {
        "symbol": "^AXJO",
        "name": "S&P/ASX 200",
        "country": "Australia",
        "iso2": "au",
        "region": "Asia-Pacific",
        "companies_label": "200",
        "companies_num": 200,
        "exchange": "ASX",
        "etf_symbol": "ACWI",
        "etf_label": "ACWI",
        "tz": "Australia/Sydney",
        "open_hhmm": 1000,
        "close_hhmm": 1600,
    },
    {
        "symbol": "^STI",
        "name": "Straits Times",
        "country": "Singapore",
        "iso2": "sg",
        "region": "Asia-Pacific",
        "companies_label": "30",
        "companies_num": 30,
        "exchange": "SGX",
        "etf_symbol": "EEM",
        "etf_label": "EEM",
        "tz": "Asia/Singapore",
        "open_hhmm": 900,
        "close_hhmm": 1700,
    },
    {
        "symbol": "^JKSE",
        "name": "IDX Composite",
        "country": "Indonesia",
        "iso2": "id",
        "region": "Asia-Pacific",
        "companies_label": "~900+",
        "companies_num": 900,
        "exchange": "IDX",
        "etf_symbol": "EEM",
        "etf_label": "EEM",
        "tz": "Asia/Jakarta",
        "open_hhmm": 900,
        "close_hhmm": 1600,
    },
    {
        "symbol": "^KLSE",
        "name": "FTSE Bursa KLCI",
        "country": "Malaysia",
        "iso2": "my",
        "region": "Asia-Pacific",
        "companies_label": "30",
        "companies_num": 30,
        "exchange": "Bursa MY",
        "etf_symbol": "EEM",
        "etf_label": "EEM",
        "tz": "Asia/Kuala_Lumpur",
        "open_hhmm": 900,
        "close_hhmm": 1700,
    },
    {
        "symbol": "^TA125.TA",
        "name": "TA-125",
        "country": "Israel",
        "iso2": "il",
        "region": "Asia-Pacific",
        "companies_label": "125",
        "companies_num": 125,
        "exchange": "TASE",
        "etf_symbol": "ACWI",
        "etf_label": "ACWI",
        "tz": "Asia/Jerusalem",
        "open_hhmm": 959,
        "close_hhmm": 1725,
    },
]

GLOBAL_INDEX_FUNDS: List[Dict[str, Any]] = [
    {"symbol": "VT", "name": "Vanguard Total World Stock", "country": "Global", "iso2": "un", "region": "Index Funds", "companies_label": "~9,800+", "companies_num": 9800, "exchange": "NYSE Arca", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
    {"symbol": "ACWI", "name": "iShares MSCI ACWI", "country": "Global", "iso2": "un", "region": "Index Funds", "companies_label": "~2,500+", "companies_num": 2500, "exchange": "NASDAQ", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
    {"symbol": "SPY", "name": "SPDR S&P 500 ETF Trust", "country": "United States", "iso2": "us", "region": "Index Funds", "companies_label": "500 (503 lines)", "companies_num": 500, "exchange": "NYSE Arca", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
    {"symbol": "QQQ", "name": "Invesco QQQ (NASDAQ-100)", "country": "United States", "iso2": "us", "region": "Index Funds", "companies_label": "100", "companies_num": 100, "exchange": "NASDAQ", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
    {"symbol": "DIA", "name": "SPDR Dow Jones Industrial", "country": "United States", "iso2": "us", "region": "Index Funds", "companies_label": "30", "companies_num": 30, "exchange": "NYSE Arca", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
    {"symbol": "IWM", "name": "iShares Russell 2000", "country": "United States", "iso2": "us", "region": "Index Funds", "companies_label": "~2,000", "companies_num": 2000, "exchange": "NYSE Arca", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
    {"symbol": "NIFTYBEES.NS", "name": "Nippon India Nifty 50 BeES", "country": "India", "iso2": "in", "region": "Index Funds", "companies_label": "50", "companies_num": 50, "exchange": "NSE", "currency": "INR", "tz": "Asia/Kolkata", "open_hhmm": 915, "close_hhmm": 1530},
    {"symbol": "JUNIORBEES.NS", "name": "Nippon Nifty Next 50 BeES", "country": "India", "iso2": "in", "region": "Index Funds", "companies_label": "50", "companies_num": 50, "exchange": "NSE", "currency": "INR", "tz": "Asia/Kolkata", "open_hhmm": 915, "close_hhmm": 1530},
    {"symbol": "MID150BEES.NS", "name": "Nippon Midcap 150 BeES", "country": "India", "iso2": "in", "region": "Index Funds", "companies_label": "150", "companies_num": 150, "exchange": "NSE", "currency": "INR", "tz": "Asia/Kolkata", "open_hhmm": 915, "close_hhmm": 1530},
    {"symbol": "BANKBEES.NS", "name": "Nippon India Bank BeES", "country": "India", "iso2": "in", "region": "Index Funds", "companies_label": "12", "companies_num": 12, "exchange": "NSE", "currency": "INR", "tz": "Asia/Kolkata", "open_hhmm": 915, "close_hhmm": 1530},
    {"symbol": "INDA", "name": "iShares MSCI India ETF", "country": "India", "iso2": "in", "region": "Index Funds", "companies_label": "~150+", "companies_num": 150, "exchange": "Cboe BZX", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
    {"symbol": "VGK", "name": "Vanguard FTSE Europe ETF", "country": "Europe", "iso2": "eu", "region": "Index Funds", "companies_label": "~1,250+", "companies_num": 1250, "exchange": "NYSE Arca", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
    {"symbol": "EWJ", "name": "iShares MSCI Japan ETF", "country": "Japan", "iso2": "jp", "region": "Index Funds", "companies_label": "~190+",
    "companies_num": 190, "exchange": "NYSE Arca", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
    {"symbol": "FXI", "name": "iShares China Large-Cap ETF", "country": "China", "iso2": "cn", "region": "Index Funds", "companies_label": "50", "companies_num": 50, "exchange": "NYSE Arca", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
    {"symbol": "EEM", "name": "iShares MSCI Emerging Markets", "country": "Emerging Markets", "iso2": "un", "region": "Index Funds", "companies_label": "~1,200+", "companies_num": 1200, "exchange": "NYSE Arca", "currency": "USD", "tz": "America/New_York", "open_hhmm": 930, "close_hhmm": 1600},
]


def _market_open_state(meta: Dict[str, Any], now_utc: Optional[datetime] = None) -> bool:
    """Compute exchange open/closed from local timezone and trading window."""
    try:
        tz = ZoneInfo(meta["tz"])
        now_local = (now_utc or datetime.now(timezone.utc)).astimezone(tz)
    except Exception:
        return False
    wd = now_local.weekday()  # Mon=0 .. Sun=6
    # Tel Aviv trades Sun-Thu
    if meta.get("iso2") == "il":
        if wd in (4, 5):
            return False
    elif wd >= 5:
        return False
    hhmm = now_local.hour * 100 + now_local.minute
    return int(meta["open_hhmm"]) <= hhmm <= int(meta["close_hhmm"])


def fetch_world_sparks(symbols: List[str]) -> Dict[str, Any]:
    """Fetch 5-day daily spark payloads in chunks of 20 (mockable in tests)."""
    merged: Dict[str, Any] = {}
    uniq = list(dict.fromkeys(symbols))
    for i in range(0, len(uniq), 20):
        batch = uniq[i:i + 20]
        try:
            payload = _fetch_spark_batch(batch, range_str="5d", interval="1d")
            if isinstance(payload, dict):
                merged.update(payload)
        except Exception:
            continue
    return merged


def _build_entry(meta: Dict[str, Any], raw: Optional[Dict[str, Any]], now_utc: datetime, is_etf: bool = False) -> Optional[Dict[str, Any]]:
    if not raw:
        return None
    closes_raw = raw.get("close") or []
    ts_raw = raw.get("timestamp") or []
    pairs = [
        (int(t), float(c))
        for t, c in zip(ts_raw, closes_raw)
        if t is not None and c is not None
    ]
    if pairs:
        closes = [c for _, c in pairs]
        last_ts = pairs[-1][0]
    else:
        closes = [float(c) for c in closes_raw if c is not None]
        if not closes:
            return None
        last_ts = int(now_utc.timestamp())
    price = closes[-1]
    prev_close = closes[-2] if len(closes) >= 2 else float(raw.get("chartPreviousClose") or price)
    change = price - prev_close
    pct_change = (change / prev_close * 100.0) if prev_close else 0.0

    return {
        "symbol": meta["symbol"],
        "name": meta["name"],
        "country": meta["country"],
        "iso2": meta["iso2"],
        "flag_src": f"/logos/flags/{meta['iso2']}.svg",
        "icon_src": INDEX_ICON_MAP.get(meta["symbol"], f"/logos/flags/{meta['iso2']}.svg"),
        "region": meta["region"],
        "exchange": meta["exchange"],
        "companies_label": meta["companies_label"],
        "companies_num": meta["companies_num"],
        "etf_symbol": meta.get("etf_symbol"),
        "etf_label": meta.get("etf_label"),
        "currency": meta.get("currency", ""),
        "is_etf": is_etf,
        "price": round(price, 2),
        "prev_close": round(prev_close, 2),
        "change": round(change, 2),
        "pct_change": round(pct_change, 2),
        "is_open": _market_open_state(meta, now_utc=now_utc),
        "last_ts": last_ts,
        "sparkline": [round(c, 2) for c in closes[-6:]],
    }


def build_world_indices_summary(force: bool = False, region: Optional[str] = None) -> Dict[str, Any]:
    """Return global indices, index funds/ETFs, region breadth, and exchange company counts."""
    now = time.time()
    cached = _WORLD_CACHE.get("data")
    if not force and cached is not None and (now - float(_WORLD_CACHE["ts"])) < _WORLD_TTL_SEC:
        data = cached
    else:
        with _WORLD_CACHE_LOCK:
            now = time.time()
            cached = _WORLD_CACHE.get("data")
            if not force and cached is not None and (now - float(_WORLD_CACHE["ts"])) < _WORLD_TTL_SEC:
                data = cached
            else:
                all_syms = [x["symbol"] for x in WORLD_INDICES_CATALOG] + [x["symbol"] for x in GLOBAL_INDEX_FUNDS]
                sparks = fetch_world_sparks(all_syms)
                now_utc = datetime.now(timezone.utc)

                indices_out: List[Dict[str, Any]] = []
                for meta in WORLD_INDICES_CATALOG:
                    entry = _build_entry(meta, sparks.get(meta["symbol"]), now_utc, is_etf=False)
                    if entry:
                        indices_out.append(entry)

                funds_out: List[Dict[str, Any]] = []
                for meta in GLOBAL_INDEX_FUNDS:
                    entry = _build_entry(meta, sparks.get(meta["symbol"]), now_utc, is_etf=True)
                    if entry:
                        funds_out.append(entry)

                adv = sum(1 for x in indices_out if x["pct_change"] > 0)
                dec = sum(1 for x in indices_out if x["pct_change"] < 0)
                open_cnt = sum(1 for x in indices_out if x["is_open"])
                by_pct = sorted(indices_out, key=lambda x: x["pct_change"], reverse=True)
                best = by_pct[0] if by_pct else None
                worst = by_pct[-1] if by_pct else None

                data = {
                    "updated_utc": now_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "updated_ist": now_utc.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%H:%M IST"),
                    "exchange_counts": get_exchange_company_counts(),
                    "summary": {
                        "total_indices": len(indices_out),
                        "total_funds": len(funds_out),
                        "advances": adv,
                        "declines": dec,
                        "open_count": open_cnt,
                        "best": {"symbol": best["symbol"], "name": best["name"], "country": best["country"], "iso2": best["iso2"], "flag_src": best["flag_src"], "pct_change": best["pct_change"]} if best else None,
                        "worst": {"symbol": worst["symbol"], "name": worst["name"], "country": worst["country"], "iso2": worst["iso2"], "flag_src": worst["flag_src"], "pct_change": worst["pct_change"]} if worst else None,
                    },
                    "regions": ["All", "India", "Americas", "Europe", "Asia-Pacific", "Index Funds"],
                    "indices": indices_out,
                    "index_funds": funds_out,
                }
                if indices_out or funds_out:
                    _WORLD_CACHE["ts"] = now
                    _WORLD_CACHE["data"] = data

    if region and region.lower() != "all":
        rl = region.strip().lower()
        if rl in ("index funds", "funds", "etfs", "etf"):
            filtered = list(data["index_funds"])
        else:
            filtered = [x for x in data["indices"] if x["region"].lower() == rl]
        return {**data, "active_region": region, "items": filtered}

    return {**data, "active_region": "All", "items": data["indices"] + data["index_funds"]}
