"""Offline route tests for market screener, US feeds, heatmaps, and scanner filters."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend import main as main_mod


def test_scanner_us_screener_and_heatmaps_offline(monkeypatch) -> None:
    fake_quotes = {
        "^NSEI": {"symbol": "^NSEI", "name": "NIFTY 50", "price": 25275.5, "pct_change": 0.45, "intraday_range_pct": 0.9, "day_open": 25200.0, "day_high": 25300.0, "day_low": 25150.0, "sector_id": "index", "sector_name": "Index", "nifty50": False},
        "RELIANCE.NS": {"symbol": "RELIANCE.NS", "name": "Reliance", "price": 1230.0, "pct_change": 1.6, "intraday_range_pct": 2.1, "day_open": 1210.0, "day_high": 1235.0, "day_low": 1210.0, "sector_id": "energy", "sector_name": "Energy", "nifty50": True, "sector_share": 30.0},
        "TCS.NS": {"symbol": "TCS.NS", "name": "TCS", "price": 3400.0, "pct_change": -1.2, "intraday_range_pct": 1.8, "day_open": 3440.0, "day_high": 3440.0, "day_low": 3380.0, "sector_id": "it", "sector_name": "IT", "nifty50": True, "sector_share": 25.0},
    }

    async def _fake_quotes(*_a, **_kw):
        return fake_quotes

    async def _fake_screener(region: str = "ALL", quotes_map=None, force: bool = False):
        items = [
            {"symbol": "NVDA", "name": "NVIDIA", "sector": "Technology", "tags": ["BREAKOUT"], "trailing_pe": 32.0, "forward_pe": 24.0, "pe_compression_pct": 25.0, "pct_change": 2.1, "pct_from_52w_low": 35.0, "rvol": 1.8, "market_cap": 3_000_000_000_000.0, "score": 88.0},
            {"symbol": "DOW", "name": "Dow Inc", "sector": "Materials", "tags": ["52W_LOW"], "trailing_pe": 14.0, "forward_pe": 11.0, "pe_compression_pct": 21.0, "pct_change": 0.4, "pct_from_52w_low": 3.0, "rvol": 1.2, "market_cap": 30_000_000_000.0, "score": 72.0},
        ]
        return {
            "region": region,
            "universe_counts": {"IN": 131, "US": 258},
            "summary": {"total": len(items)},
            "top_picks": items[:1],
            "sectors": ["Technology", "Materials"],
            "count": len(items),
            "items": items,
        }

    monkeypatch.setattr(main_mod, "fetch_all_quotes", _fake_quotes)
    monkeypatch.setattr("backend.routers.market.run_full_screener", _fake_screener)
    monkeypatch.setattr("backend.routers.market.build_us_sectors_summary", lambda force=False: {"sectors": [{"name": "Technology"}]})
    monkeypatch.setattr("backend.routers.market.build_us_heatmaps_summary", lambda force=False: {"treemap": [{"id": "tech"}]})
    monkeypatch.setattr("backend.routers.market.build_us_heavyweights_summary", lambda: [{"symbol": "NVDA"}])

    client = TestClient(main_mod.app)
    for filt in ("all", "heavyweights", "gainers", "losers", "volatility", "open_eq", "nifty50"):
        r = client.get(f"/api/scanner?filter={filt}")
        assert r.status_code == 200

    assert client.get("/api/scanner?min_chg=0.5&min_range=1.0&bias=BULLISH").status_code == 200
    assert client.get("/api/us/stocks?sector=Technology&tag=BREAKOUT&max_pe=40&q=nvda&sort_by=pe_low").status_code == 200
    assert client.get("/api/screener/full?region=US&sector=Materials&category=52W_LOW&max_pe=20&min_pe=5&max_fwd_pe=15&min_score=60&max_pct_from_low=10&min_rvol=1.0&q=dow&sort_by=pe_compression").status_code == 200
    assert client.get("/api/heatmaps").status_code == 200
    assert client.get("/api/us/sectors").status_code == 200
    assert client.get("/api/us/heatmaps").status_code == 200
    assert client.get("/api/us/heavyweights").status_code == 200

    monkeypatch.setattr("backend.routers.market.fetch_us_stock_intel_sync", lambda sym, force=False: {"available": True, "symbol": sym})
    monkeypatch.setattr("backend.routers.market.fetch_us_screener_table_sync", lambda **kw: {"items": [{"symbol": "NVDA"}]})
    monkeypatch.setattr("backend.routers.market.fetch_tickertape_mmi_sync", lambda: {"available": True, "value": 42.1})
    monkeypatch.setattr("backend.routers.market.fetch_tickertape_stock_sync", lambda sym, *a: {"available": True, "symbol": sym})
    monkeypatch.setattr("backend.routers.market.fetch_tickertape_screener_sync", lambda **kw: {"items": [{"symbol": "RELIANCE.NS"}]})

    async def _fake_sharks(force: bool = False):
        return {"items": [{"name": "Investor"}]}

    monkeypatch.setattr("backend.routers.market.fetch_sharks_intel", _fake_sharks)

    assert client.get("/api/scanner/opportunities").status_code == 200
    assert client.get("/api/us/stock/NVDA").status_code == 200
    assert client.get("/api/us/screener?sector=Technology&max_pe=50").status_code == 200
    assert client.get("/api/tickertape/mmi").status_code == 200
    assert client.get("/api/tickertape/stock/RELIANCE.NS").status_code == 200
    assert client.get("/api/tickertape/screener?max_pe=40").status_code == 200
    assert client.get("/api/sharks").status_code == 200


def test_bounce_ai_and_fast_kernel_edge_cases(monkeypatch) -> None:
    from backend import bounce_ai, fast_kernel

    monkeypatch.setattr(bounce_ai, "_PRIORITY_SYMBOLS", [])
    assert bounce_ai._display_name("CUPID.NS") == "Cupid Limited"
    assert bounce_ai._sector_name("PATANJALI.NS") == "FMCG"
    assert bounce_ai._sector_name("RANDOM_XYZ.NS") == "NSE Equity"
    X_e, y_e, _, _, _, _ = bounce_ai._build_supervised_dataset({})
    assert X_e.shape == (0, len(fast_kernel.FEATURE_NAMES))
    assert len(y_e) == 0

    # Cover cached _fetch_multiweek_news hit and NSE error/empty parsing paths
    bounce_ai._NEWS_CACHE["TEST.NS"] = (9999999999.0, {"total_headlines_21d": 1, "catalyst_score": 0.0, "positive_hits": 0, "negative_hits": 0, "upcoming_hits": 0, "selloff_headlines": [], "catalyst_headlines": [], "latest_headlines": []})
    assert bounce_ai._fetch_multiweek_news("TEST.NS", "Test")["total_headlines_21d"] == 1
