"""Tests for the expanded 250+ US stock universe, P/E potential screener & price alerts."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend import alerts_manager as am
from backend import main as main_mod
from backend.screener_engine import score_and_classify_stock
from backend.us_universe import ALL_US_SYMBOLS, US_DOMAIN_MAP, US_SYMBOL_LOOKUP


def test_us_universe_complete_and_unique():
    assert len(ALL_US_SYMBOLS) >= 250
    assert len(ALL_US_SYMBOLS) == len(set(ALL_US_SYMBOLS))
    for sym in ("NVDA", "AAPL", "MSFT", "SPY", "QQQ", "JPM", "LLY", "PLTR", "COIN", "AON", "TRV", "CTAS", "GWW"):
        assert sym in US_SYMBOL_LOOKUP
        assert US_DOMAIN_MAP[sym]


def test_pe_potential_screener_classification():
    good = score_and_classify_stock("NVDA", {
        "regularMarketPrice": 150.0,
        "regularMarketChangePercent": 2.4,
        "regularMarketDayHigh": 151.0,
        "regularMarketDayLow": 146.5,
        "fiftyTwoWeekHigh": 155.0,
        "fiftyTwoWeekLow": 95.0,
        "fiftyDayAverage": 142.0,
        "twoHundredDayAverage": 130.0,
        "regularMarketVolume": 18_000_000,
        "averageDailyVolume3Month": 10_000_000,
        "trailingPE": 22.0,
        "forwardPE": 13.5,
        "priceToBook": 8.0,
        "epsTrailingTwelveMonths": 6.8,
        "epsForward": 11.1,
        "marketCap": 3_500_000_000_000,
        "averageAnalystRating": "1.5 - Strong Buy",
    })
    assert good is not None
    assert good["valuation_tier"] == "UNDERVALUED"
    assert good["golden_cross"] is True
    assert "BEST_BUY" in good["tags"]
    assert "BREAKOUT" in good["tags"]
    assert "MOMENTUM" in good["tags"]
    assert "PE_VALUE" in good["tags"]

    # High P/E stock must not be mislabeled as BEST_BUY even with steep compression
    expensive = score_and_classify_stock("PANW", {
        "regularMarketPrice": 400.0,
        "regularMarketChangePercent": 0.5,
        "fiftyTwoWeekHigh": 450.0,
        "fiftyTwoWeekLow": 280.0,
        "fiftyDayAverage": 390.0,
        "twoHundredDayAverage": 360.0,
        "trailingPE": 800.0,
        "forwardPE": 95.0,
        "averageAnalystRating": "1.8 - Buy",
    })
    assert expensive is not None
    assert expensive["valuation_tier"] == "EXPENSIVE"
    assert "BEST_BUY" not in expensive["tags"]

    low52 = score_and_classify_stock("COALINDIA.NS", {
        "regularMarketPrice": 410.0,
        "regularMarketChangePercent": 0.4,
        "fiftyTwoWeekHigh": 540.0,
        "fiftyTwoWeekLow": 400.0,
        "trailingPE": 8.2,
        "forwardPE": 7.1,
        "averageAnalystRating": "2.0 - Buy",
    })
    assert low52 is not None
    assert "52W_LOW_VALUE" in low52["tags"]
    assert "PE_VALUE" in low52["tags"]


def test_price_alerts_crud_sync_and_api(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DB_PATH", str(tmp_path / "alerts_test.db"))
    am.init_alerts_db()

    a_above = am.create_alert("NVDA", "ABOVE", target_price=140.0, note="Breakout")
    a_below = am.create_alert("AAPL", "BELOW", target_price=220.0, note="Dip buy")
    a_pct = am.create_alert("TSLA", "PCT_UP", pct_threshold=5.0, baseline_price=200.0)
    assert len(am.list_alerts()) == 3

    ev = am.evaluate_alerts({
        "NVDA": {"price": 145.0},
        "AAPL": {"price": 230.0},
        "TSLA": {"price": 212.0},
    })
    hit_ids = {x["id"] for x in ev["newly_triggered"]}
    assert a_above["id"] in hit_ids
    assert a_pct["id"] in hit_ids
    assert a_below["id"] not in hit_ids

    assert am.update_alert_status(a_below["id"], "PAUSED")["status"] == "PAUSED"
    assert am.delete_alert(a_above["id"]) is True
    assert len(am.list_alerts()) == 2

    # Router endpoints check with mocked quotes
    async def fake_quotes(*_a, **_kw):
        return {"MSFT": {"symbol": "MSFT", "price": 465.0, "pct_change": 0.6}}

    monkeypatch.setattr(main_mod, "fetch_all_quotes", fake_quotes)
    client = TestClient(main_mod.app)
    r_create = client.post("/api/alerts", json={"symbol": "MSFT", "condition": "ABOVE", "target_price": 460.0, "note": "Router test"})
    assert r_create.status_code == 200
    aid = r_create.json()["alert"]["id"]
    assert client.get("/api/alerts").status_code == 200
    r_chk = client.post("/api/alerts/check")
    assert r_chk.status_code == 200
    assert any(x["id"] == aid for x in r_chk.json()["newly_triggered"])
    assert client.patch(f"/api/alerts/{aid}", json={"status": "ACTIVE"}).status_code == 200
    assert client.delete(f"/api/alerts/{aid}").status_code == 200
    assert client.get("/api/ready").json()["checks"]["us_symbols"] >= 250


def test_complete_market_analyzer_and_tickertape_helpers():
    from backend.indian_feeds import _extract_holding_snapshot, classify_mmi_zone
    from backend.market_analyzer import build_complete_market_analysis

    assert classify_mmi_zone(25.0) == "Extreme Fear"
    assert classify_mmi_zone(56.2) == "Greed"

    snap = _extract_holding_snapshot({
        "date": "2026-09-30T00:00:00.000Z",
        "data": {"pmPctT": 50.44, "pmPctP": 0.0, "fiPctT": 16.67, "diPctT": 21.71, "mfPctT": 10.31, "rhPctT": 7.24},
    })
    assert snap["date"] == "2026-09-30"
    assert snap["promoter_pct"] == 50.44
    assert snap["fii_pct"] == 16.67

    report = build_complete_market_analysis(
        symbol="RELIANCE.NS",
        stock_data={
            "name": "Reliance Industries",
            "currency": "INR",
            "price": 1228.8,
            "snapshot": {
                "price": 1228.8,
                "above_vwap": True,
                "supertrend_bias": "BULLISH",
                "rsi14": 58.0,
                "sr_zones": {"support": [{"low": 1200.0}], "resistance": [{"high": 1255.0}]},
            },
            "prediction": {
                "expected_move_pct": 0.85,
                "bias": "BULLISH",
                "predicted_close": 1239.2,
                "movement_summary": {"model_agreement_pct": 80.0},
                "validation": {"beats_baseline": True},
                "smoke_alert": {"crash_smoke_pct": 12.0, "surge_smoke_pct": 55.0},
            },
            "blueprint": {"direction": "LONG", "action": "BUY", "stop_loss": 1212.0, "target_1": 1252.0},
            "tradingview_ta": {"summary_score": 0.4, "summary_rating": "BUY"},
        },
        tickertape={
            "ratios": {"pe_vs_industry_pct": -18.0, "industry_pe": 25.0, "ttm_pe": 20.5},
            "holdings_qoq": {"fii_delta": 0.4, "dii_delta": 0.3, "promoter_delta": 0.1, "pledged_pct": 0.0},
        },
        mmi={"value": 32.0},
        yahoo_fund={"analyst_upside_pct": 22.0, "trailing_pe": 20.5, "forward_pe": 16.5},
        fiscal={"fiscal_score": 78.0},
    )
    assert len(report["pillars"]) == 5
    assert report["composite_score"] >= 70.0
    assert report["tone"] == "BULLISH"
    assert len(report["suggested_alerts"]) >= 4
