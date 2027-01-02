"""Unit tests for 52W Low Accumulation & Short-Term Bounce Radar."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import accumulation_radar
from backend.main import app


def _make_hist(low_3d: float, close_now: float, vol_now: float = 5_000_000.0) -> dict:
    bars = []
    for i in range(10):
        t = 1766500000 + i * 86400
        if i == 7:
            bars.append({"t": t, "o": low_3d * 1.15, "h": low_3d * 1.18, "l": low_3d, "c": low_3d * 1.03, "v": vol_now * 4.0})
        elif i == 8:
            bars.append({"t": t, "o": low_3d * 1.04, "h": close_now * 0.96, "l": low_3d * 1.02, "c": close_now * 0.94, "v": vol_now * 2.0})
        elif i == 9:
            bars.append({"t": t, "o": close_now * 0.93, "h": close_now * 1.01, "l": close_now * 0.92, "c": close_now, "v": vol_now * 2.5})
        else:
            bars.append({"t": t, "o": close_now * 1.2, "h": close_now * 1.25, "l": close_now * 1.18, "c": close_now * 1.22, "v": vol_now * 0.5})
    return {"bars": bars}


def test_enrich_candidate_catches_capitulation_bounce() -> None:
    raw = {
        "regularMarketPrice": 271.0,
        "regularMarketPreviousClose": 254.0,
        "regularMarketChangePercent": 6.69,
        "regularMarketDayHigh": 276.6,
        "regularMarketDayLow": 233.5,
        "fiftyTwoWeekHigh": 576.45,
        "fiftyTwoWeekLow": 219.1,
        "fiftyDayAverage": 310.0,
        "regularMarketVolume": 54_000_000,
        "averageDailyVolume3Month": 10_000_000,
        "trailingPE": 18.5,
    }
    row = accumulation_radar._enrich_candidate("PATANJALI.NS", raw, _make_hist(219.1, 271.0, 10_000_000.0))
    assert row is not None
    assert row["setup_type"] == "CAPITULATION BOUNCE"
    assert row["washout_low_3d"] == 219.1
    assert row["rebound_3d_pct"] > 20.0
    assert row["invalidation_sl"] < 219.1
    assert row["rebound_target"] > 271.0
    assert row["region"] == "INDIA"
    assert len(row["reasons"]) >= 2


def test_accumulation_route_and_buckets() -> None:
    accumulation_radar._CACHE["ts"] = 0.0
    accumulation_radar._CACHE["data"] = None
    sample_payload = {
        "updated_ist": "2027-01-02 15:30 IST",
        "counts": {"scanned_total": 430, "deep_checked": 4, "india_low_stocks": 1, "us_low_stocks": 1, "india_low_etfs": 1, "us_low_etfs": 1, "short_term_bounces": 1},
        "india_low_stocks": [{"symbol": "PATANJALI.NS"}],
        "us_low_stocks": [{"symbol": "DOW"}],
        "india_low_etfs": [{"symbol": "MID150BEES.NS"}],
        "us_low_etfs": [{"symbol": "KRE"}],
        "low_etfs": [{"symbol": "MID150BEES.NS"}, {"symbol": "KRE"}],
        "short_term_bounces": [{"symbol": "CUPID.NS"}],
        "note": "ok",
    }
    client = TestClient(app)
    with patch("backend.routers.market.build_accumulation_radar", return_value=sample_payload):
        resp = client.get("/api/screener/accumulation")
    assert resp.status_code == 200
    body = resp.json()
    assert body["short_term_bounces"][0]["symbol"] == "CUPID.NS"
    assert body["india_low_stocks"][0]["symbol"] == "PATANJALI.NS"
    assert len(body["low_etfs"]) == 2


def test_accumulation_radar_sync_all_four_buckets(monkeypatch) -> None:
    accumulation_radar._CACHE["ts"] = 0.0
    accumulation_radar._CACHE["data"] = None

    monkeypatch.setattr(accumulation_radar, "ALL_STOCK_SYMBOLS", ["TCS.NS"])
    monkeypatch.setattr(accumulation_radar, "ALL_US_SYMBOLS", ["DOW"])
    monkeypatch.setattr(accumulation_radar, "_BOUNCE_WATCHLIST", ["PATANJALI.NS"])
    monkeypatch.setattr(accumulation_radar, "INDIA_ETFS", {"MID150BEES.NS": {"name": "Mid150", "sector": "IN ETF"}})
    monkeypatch.setattr(accumulation_radar, "_ALL_US_ETF_SYMS", ["KRE"])

    fake_quotes = {
        "PATANJALI.NS": {"regularMarketPrice": 271.0, "regularMarketPreviousClose": 254.0, "regularMarketChangePercent": 6.69, "regularMarketDayHigh": 276.0, "regularMarketDayLow": 233.0, "fiftyTwoWeekHigh": 576.0, "fiftyTwoWeekLow": 219.1, "fiftyDayAverage": 310.0, "regularMarketVolume": 50_000_000, "averageDailyVolume3Month": 10_000_000, "trailingPE": 15.0},
        "TCS.NS": {"regularMarketPrice": 3200.0, "regularMarketPreviousClose": 3180.0, "regularMarketChangePercent": 0.63, "regularMarketDayHigh": 3220.0, "regularMarketDayLow": 3170.0, "fiftyTwoWeekHigh": 4500.0, "fiftyTwoWeekLow": 3120.0, "fiftyDayAverage": 3450.0, "regularMarketVolume": 2_000_000, "averageDailyVolume3Month": 1_800_000, "trailingPE": 25.0},
        "DOW": {"regularMarketPrice": 38.0, "regularMarketPreviousClose": 37.5, "regularMarketChangePercent": 1.33, "regularMarketDayHigh": 38.4, "regularMarketDayLow": 37.2, "fiftyTwoWeekHigh": 58.0, "fiftyTwoWeekLow": 36.8, "fiftyDayAverage": 43.0, "regularMarketVolume": 6_000_000, "averageDailyVolume3Month": 4_000_000, "trailingPE": 11.0},
        "MID150BEES.NS": {"regularMarketPrice": 185.0, "regularMarketPreviousClose": 183.0, "regularMarketChangePercent": 1.09, "regularMarketDayHigh": 186.0, "regularMarketDayLow": 182.0, "fiftyTwoWeekHigh": 230.0, "fiftyTwoWeekLow": 180.0, "fiftyDayAverage": 195.0, "regularMarketVolume": 800_000, "averageDailyVolume3Month": 600_000},
        "KRE": {"regularMarketPrice": 51.0, "regularMarketPreviousClose": 50.2, "regularMarketChangePercent": 1.59, "regularMarketDayHigh": 51.5, "regularMarketDayLow": 50.0, "fiftyTwoWeekHigh": 68.0, "fiftyTwoWeekLow": 49.5, "fiftyDayAverage": 55.0, "regularMarketVolume": 9_000_000, "averageDailyVolume3Month": 7_000_000},
    }

    monkeypatch.setattr(accumulation_radar, "fetch_yahoo_fundamentals_batch_sync", lambda syms, force=False, ttl_sec=120.0: {s: fake_quotes[s] for s in syms if s in fake_quotes})
    monkeypatch.setattr(accumulation_radar, "_fetch_daily_history", lambda s: (s, _make_hist(219.1, 271.0) if s == "PATANJALI.NS" else _make_hist(36.8, 38.0)))

    res = accumulation_radar.build_accumulation_radar_sync(force=True)
    assert res["counts"]["scanned_total"] >= 4
    assert len(res["short_term_bounces"]) >= 1
    assert len(res["india_low_stocks"]) >= 1
    assert len(res["us_low_stocks"]) >= 1
    assert len(res["low_etfs"]) >= 1

    # Also cover cached return path
    cached = accumulation_radar.build_accumulation_radar_sync(force=False)
    assert cached["updated_ist"] == res["updated_ist"]
