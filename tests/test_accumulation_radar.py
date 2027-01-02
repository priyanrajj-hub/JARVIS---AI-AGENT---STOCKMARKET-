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
