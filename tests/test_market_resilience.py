"""Regression tests for Yahoo circuit-breaker threshold, query2 failover, and stale-cache resilience."""

from __future__ import annotations

import pandas as pd

from backend import market_data as md


def test_circuit_breaker_requires_three_failures_and_resets():
    md._YAHOO_CIRCUIT_UNTIL = 0.0
    md._YAHOO_FAIL_STREAK = 0

    md._trip_yahoo_circuit(12.0, threshold=3)
    assert md._is_yahoo_tripped() is False
    md._trip_yahoo_circuit(12.0, threshold=3)
    assert md._is_yahoo_tripped() is False
    md._trip_yahoo_circuit(12.0, threshold=3)
    assert md._is_yahoo_tripped() is True

    md._record_yahoo_success()
    assert md._is_yahoo_tripped() is False
    assert md._YAHOO_FAIL_STREAK == 0


def test_fetch_chart_fails_over_to_query2_without_tripping(monkeypatch):
    md._CACHE.clear()
    md._STALE_CHART_CACHE.clear()
    md._YAHOO_CIRCUIT_UNTIL = 0.0
    md._YAHOO_FAIL_STREAK = 0
    seen_urls: list[str] = []

    def fake_get_json(url: str, timeout: int = 6):
        seen_urls.append(url)
        if "query1.finance.yahoo.com" in url:
            raise TimeoutError("simulated query1 stall")
        return {
            "chart": {
                "result": [{
                    "meta": {
                        "regularMarketPrice": 210.21,
                        "chartPreviousClose": 198.15,
                        "currency": "INR",
                        "exchangeName": "NSI",
                        "regularMarketTime": 1767262200,
                    },
                    "timestamp": [1767258600, 1767262200],
                    "indicators": {
                        "quote": [{
                            "open": [200.0, 205.0],
                            "high": [206.0, 212.0],
                            "low": [199.0, 204.0],
                            "close": [205.0, 210.21],
                            "volume": [1000, 2000],
                        }]
                    },
                }]
            }
        }

    monkeypatch.setattr(md, "_http_get_json", fake_get_json)
    out = md.fetch_chart_sync("CUPID.NS", interval="1d", force=True)
    assert out["price"] == 210.21
    assert isinstance(out["df"], pd.DataFrame)
    assert any("query1" in u for u in seen_urls)
    assert any("query2" in u for u in seen_urls)
    assert md._is_yahoo_tripped() is False

    # If Yahoo later fails completely, stale cache returns cleanly instead of raising
    def always_fail(url: str, timeout: int = 6):
        raise TimeoutError("upstream down")

    monkeypatch.setattr(md, "_http_get_json", always_fail)
    stale = md.fetch_chart_sync("CUPID.NS", interval="1d", force=True)
    assert stale["price"] == 210.21
    assert stale.get("stale") is True
