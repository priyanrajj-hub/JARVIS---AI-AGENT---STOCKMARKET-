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


def test_tickertape_match_syntax_sids_and_screener_peers():
    from bs4 import BeautifulSoup
    from backend.indian_feeds import _TT_KNOWN_SIDS, _build_tt_screener_match
    from backend.screener_tools import parse_screener_peers

    assert _TT_KNOWN_SIDS["RELIANCE"] == "RELI"
    assert _TT_KNOWN_SIDS["LT"] == "LART"
    assert _TT_KNOWN_SIDS["M&M"] == "MAHM"

    m = _build_tt_screener_match("roe", max_pe=25.0, min_roe=15.0, min_mcap=5000.0, sector="Information Technology")
    assert m == {
        "apef": {"g": 0, "l": 25.0},
        "roe": {"g": 15.0},
        "mrktCapf": {"g": 5000.0},
        "sector": ["Information Technology"],
    }

    html = """
    <section id="peers"><table><tbody>
      <tr><th>Company</th><th>CMP</th><th>P/E</th><th>Mar Cap</th><th>Div Yld</th><th>NP</th><th>PV</th><th>Sales</th><th>SV</th><th>ROCE</th></tr>
      <tr><td>Reliance Industries</td><td>1,229</td><td>20.2</td><td>16,62,878</td><td>0.49%</td><td>29,550</td><td>41%</td><td>3,30,601</td><td>30%</td><td>10%</td></tr>
    </tbody></table></section>
    """
    peers = parse_screener_peers(BeautifulSoup(html, "html.parser"))
    assert len(peers) == 1
    assert peers[0]["name"] == "Reliance Industries"
    assert peers[0]["cmp"] == "1,229"
    assert peers[0]["pe"] == "20.2"
    assert peers[0]["mcap_cr"] == "16,62,878"
    assert peers[0]["roce"] == "10%"


def test_sr_zones_not_inverted_and_tv_column_signals():
    import pandas as pd
    from backend.technicals import _compute_sr_zones
    from backend.tradingview_fiscal import _build_tv_signals_from_columns

    # Build simple zigzag around 100..110 with current price 105
    rows = []
    vals = [100, 102, 106, 109, 105, 101, 103, 108, 112, 107, 103, 104, 105, 106, 105]
    for i, c in enumerate(vals):
        rows.append({"open": c - 0.5, "high": c + 1.0, "low": c - 1.0, "close": c, "volume": 1000})
    df = pd.DataFrame(rows)
    sr = _compute_sr_zones(df, price=105.0, atr=1.2, cpr={"pdh": 111.0, "pdl": 99.0})
    for z in sr["support"]:
        assert z["mid"] < 105.0
    for z in sr["resistance"]:
        assert z["mid"] > 105.0

    osc, ma = _build_tv_signals_from_columns({
        "close": 1228.8, "RSI": 38.2, "Stoch.K": 24.5, "CCI20": -110.0,
        "MACD.macd": -4.0, "MACD.signal": -1.5, "ADX": 28.4,
        "SMA20": 1255.0, "EMA20": 1250.0, "EMA50": 1280.0, "EMA200": 1310.0,
    })
    assert len(osc) == 5 and osc[0]["value"] == "38.2" and osc[0]["action"] == "SELL"
    assert len(ma) == 4 and all(s["action"] == "SELL" for s in ma)


def test_us_feeds_and_nyse_tv_ticker(monkeypatch):
    from backend import us_feeds
    from backend.tradingview_fiscal import _to_tv_ticker

    assert _to_tv_ticker("JPM") == ("america", "JPM")
    assert _to_tv_ticker("BRK-B") == ("america", "BRK.B")
    assert _to_tv_ticker("BTC-USD") == ("global", "BTC-USD")

    sample_us = [
        {"symbol": "NVDA", "name": "NVIDIA", "sector": "Technology", "price": 140.0, "pct_change": 2.1, "market_cap": 3.4e12, "trailing_pe": 45.0, "forward_pe": 30.0, "price_to_book": 40.0, "pe_compression_pct": 33.3, "dividend_yield_pct": 0.03, "pct_from_52w_low": 55.0, "pct_from_52w_high": -5.0, "low_52w": 90.0, "high_52w": 150.0, "score": 88, "recommendation": "BEST BUY"},
        {"symbol": "MSFT", "name": "Microsoft", "sector": "Technology", "price": 450.0, "pct_change": 0.8, "market_cap": 3.3e12, "trailing_pe": 35.0, "forward_pe": 29.0, "price_to_book": 12.0, "pe_compression_pct": 17.1, "dividend_yield_pct": 0.72, "pct_from_52w_low": 20.0, "pct_from_52w_high": -3.0, "low_52w": 375.0, "high_52w": 465.0, "score": 80, "recommendation": "CONSIDER"},
        {"symbol": "JPM", "name": "JPMorgan", "sector": "Financials", "price": 240.0, "pct_change": -0.4, "market_cap": 6.8e11, "trailing_pe": 13.0, "forward_pe": 12.5, "price_to_book": 2.1, "pe_compression_pct": 3.8, "dividend_yield_pct": 2.1, "pct_from_52w_low": 35.0, "pct_from_52w_high": -2.0, "low_52w": 178.0, "high_52w": 245.0, "score": 76, "recommendation": "BEST BUY"},
    ]
    monkeypatch.setattr(us_feeds, "run_full_screener_sync", lambda region="US", force=False: {"items": sample_us})
    monkeypatch.setattr(us_feeds, "fetch_stock_fundamentals_sync", lambda sym, force=False: {
        "available": True, "symbol": sym, "sector": "Technology", "price": 140.0, "market_cap": 3.4e12,
        "trailing_pe": 45.0, "forward_pe": 30.0, "price_to_book": 40.0, "held_pct_institutions": 68.5, "short_pct_float": 1.2,
    })

    us_feeds._US_SECTORS_CACHE = None
    secs = us_feeds.build_us_sectors_summary(force=True)
    assert secs["count"] == 2
    assert secs["sectors"][0]["name"] == "Technology"
    assert secs["sectors"][0]["median_pe"] == 40.0

    hw = us_feeds.build_us_heavyweights_summary()
    assert len(hw) == 2 and hw[0]["symbol"] == "NVDA"

    intel = us_feeds.fetch_us_stock_intel_sync("NVDA")
    assert intel["available"] is True
    assert intel["ratios"]["industry_pe"] == 40.0
    assert intel["ratios"]["pe_vs_industry_pct"] == 12.5
    assert intel["ownership"]["institutions_pct"] == 68.5
    assert len(intel["peers"]) == 2

    scr = us_feeds.fetch_us_screener_table_sync(sort_by="fwd_pe_low", max_pe=40.0)
    assert scr["available"] is True
    assert scr["items"][0]["symbol"] == "JPM"

    us_feeds._US_HEATMAP_CACHE = None
    hm = us_feeds.build_us_heatmaps_summary(force=True)
    assert hm["region"] == "US"
    assert len(hm["treemap"]) == 2
    assert len(hm["video_heavyweights"]) >= 2
    assert len(hm["scatter_points"]) == 3


def test_extended_chart_ranges_and_horizons():
    from datetime import datetime, timedelta, timezone
    import pandas as pd
    from backend.market_data import INTERVAL_RANGE_MAP, INTERVAL_YAHOO_MAP
    from backend.predictor import INTERVAL_MINUTES, run_ml_prediction
    from backend.technicals import compute_technicals

    for tf, exp_range, exp_bar in [
        ("1mo", "1mo", "1h"),
        ("3mo", "3mo", "1d"),
        ("6mo", "6mo", "1d"),
        ("1y", "1y", "1d"),
    ]:
        assert INTERVAL_RANGE_MAP[tf] == exp_range
        assert INTERVAL_YAHOO_MAP[tf] == exp_bar
        assert tf in INTERVAL_MINUTES

    ist = timezone(timedelta(hours=5, minutes=30))
    start = datetime(2026, 8, 1, 9, 15, tzinfo=ist)
    rows = []
    for i in range(45):
        dt = start + timedelta(days=i)
        px = 100.0 + i * 0.5
        rows.append({
            "time": int(dt.timestamp()),
            "open": px - 0.3,
            "high": px + 1.0,
            "low": px - 0.8,
            "close": px,
            "volume": 100000.0,
            "dt_ist": dt,
            "date_ist": dt.date(),
        })
    tech = compute_technicals(pd.DataFrame(rows), interval="3mo")
    pred_3m = run_ml_prediction(tech["df"], interval="3mo", steps_ahead=24, symbol="", canonical_df=tech["df"])
    assert [h["label"] for h in pred_3m["horizons"]] == ["+1D", "+3D", "+5D"]
    assert pred_3m["cone"][1]["time"] - pred_3m["cone"][0]["time"] == 86400

    pred_1m_range = run_ml_prediction(tech["df"], interval="1mo", steps_ahead=24, symbol="", canonical_df=tech["df"])
    assert [h["label"] for h in pred_1m_range["horizons"]] == ["+1H", "+3H", "+6H"]
    assert pred_1m_range["cone"][1]["time"] - pred_1m_range["cone"][0]["time"] == 3600


def test_us_benchmark_labels_and_reference_price():
    from backend.predictor import generate_trade_blueprint
    from backend.screener_tools import compute_trading_tools

    snap = {
        "price": 140.0, "vwap": 139.0, "atr14": 2.0, "rsi14": 58.0, "rvol": 1.3,
        "ema9": 140.5, "ema21": 139.5, "supertrend_bias": "BULLISH",
        "swing_low": 137.0, "swing_high": 143.0, "adx14": 26.0,
        "cpr": {"pivot": 138.0, "tc": 138.5, "bc": 137.5, "pdh": 142.0, "pdl": 136.0},
        "orb": {"status": "ORB_BULLISH_BREAKOUT"},
        "sr_zones": {"action": "BOUNCE_AT_SUPPORT"},
    }
    ml_pred = {"bias": "BULLISH", "expected_move_pct": 0.9, "walk_forward_accuracy_pct": 60.0, "smoke_alert": {}}
    bp = generate_trade_blueprint(
        snap, ml_pred, nifty_pct=1.02, sector_pct=0.48, sector_rank=1,
        benchmark_name="S&P 500", sector_total=11,
    )
    assert bp["factors"][0]["factor"] == "S&P 500 Trend"
    assert "S&P +1.02%" in bp["factors"][0]["detail"]
    assert "(Rank #1/11)" in bp["factors"][1]["detail"]

    tools = compute_trading_tools(price=140.0, day_high=142.0, day_low=138.0)
    assert tools["mis_calculator"]["reference_price"] == 140.0
