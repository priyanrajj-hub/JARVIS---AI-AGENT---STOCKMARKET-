"""ML Predictor, 09:30 Anchor, Purged TimeSeriesSplit, Vectorized Backtester & Multi-Engine Tests."""

from __future__ import annotations

from fastapi.testclient import TestClient
import numpy as np

import backend.db as db_mod
from backend import main as main_mod
from backend.ai_insights import compute_ai_insights
from backend.backtest import run_vectorized_backtest
from backend.deep_models import purged_walk_forward_validate
from backend.predictor import detect_intraday_smoke, generate_trade_blueprint, run_ml_prediction
from backend.quant_algos import compute_all_strategies
from backend.technicals import compute_technicals
from backend.video_logic import analyze_video_market_logic, classify_sentiment

from conftest import make_multiday_5m_ohlcv, make_sample_ohlcv


def test_technicals_cpr_and_sr_zones():
    df = make_sample_ohlcv(120)
    res = compute_technicals(df, interval="5m")
    snap = res["snapshot"]

    assert 0.0 <= snap["rsi14"] <= 100.0
    assert snap["vwap"] > 0
    assert snap["cpr"]["tc"] >= snap["cpr"]["bc"]
    assert snap["cpr"]["pdh"] >= snap["cpr"]["pdl"]
    assert "sr_zones" in snap
    assert snap["orb"]["orb30_high"] >= snap["orb"]["orb30_low"]
    for k in ("stoch_k", "stoch_d", "williams_r", "cci20", "mfi14"):
        assert k in snap


def test_ml_predictor_blueprint_and_multi_strategy_engines():
    df = make_sample_ohlcv(120)
    tech = compute_technicals(df, interval="5m")
    ml = run_ml_prediction(tech["df"], interval="5m", steps_ahead=12)

    assert len(ml["cone"]) == 13
    assert 0.0 <= ml["walk_forward_accuracy_pct"] <= 100.0
    for pt in ml["cone"]:
        assert pt["lower"] <= pt["median"] <= pt["upper"]

    bp = generate_trade_blueprint(
        tech["snapshot"], ml, nifty_pct=0.8, sector_pct=1.1, sector_rank=1, is_sideways_conflict=False
    )
    assert bp["risk_reward"] >= 1.5
    if bp["direction"] == "LONG":
        assert bp["stop_loss"] < bp["entry"] < bp["target_1"] < bp["target_2"]
    else:
        assert bp["stop_loss"] > bp["entry"] > bp["target_1"] > bp["target_2"]

    quotes = {
        "^INDIAVIX": {"price": 16.5, "pct_change": -1.2},
        "GC=F": {"price": 2650.0, "pct_change": 0.2},
        "NVDA": {"price": 140.0, "pct_change": 1.5},
        "BTC-USD": {"price": 59000.0, "pct_change": -2.0},
    }
    bundle = compute_all_strategies(tech["df"], tech["snapshot"], ml, quotes, nifty_pct=0.6, sector_pct=0.9, sector_rank=2)
    assert bundle["default_strategy"] == "jarvis_youtube"
    for key in ("jarvis_youtube", "stat_arb_engine", "risk_parity_engine", "momentum_engine", "ml_ensemble"):
        assert key in bundle["strategies"]
        assert bundle["strategies"][key]["risk_reward"] >= 1.2

    insights = compute_ai_insights(tech["df"], tech["snapshot"], ml, bp, bundle, inference_ms=42.5)
    assert len(insights["factors"]) == 6
    assert 0.0 <= insights["half_kelly_pct"] <= 25.0
    assert insights["volatility_regime"] in ("LOW VOLATILITY", "NORMAL VOLATILITY", "HIGH VOLATILITY")
    assert insights["mc_p10"] <= insights["mc_p90"]


def test_video_sentiment_and_sideways_conflict():
    assert classify_sentiment(1.75)["label"] == "SUPER POSITIVE"
    assert classify_sentiment(-1.60)["label"] == "SUPER NEGATIVE"
    assert classify_sentiment(0.25)["label"] == "SLIGHTLY POSITIVE"

    quotes = {
        "^NSEI": {"symbol": "^NSEI", "price": 25000.0, "pct_change": 0.10},
        "^NSEBANK": {"symbol": "^NSEBANK", "price": 62000.0, "pct_change": -0.45},
        "HDFCBANK.NS": {"symbol": "HDFCBANK.NS", "price": 900.0, "pct_change": -1.10},
        "ICICIBANK.NS": {"symbol": "ICICIBANK.NS", "price": 1200.0, "pct_change": -0.80},
        "RELIANCE.NS": {"symbol": "RELIANCE.NS", "price": 1400.0, "pct_change": 1.20},
        "INFY.NS": {"symbol": "INFY.NS", "price": 1600.0, "pct_change": 0.95},
        "BHARTIARTL.NS": {"symbol": "BHARTIARTL.NS", "price": 1700.0, "pct_change": 0.60},
        "LT.NS": {"symbol": "LT.NS", "price": 3500.0, "pct_change": -0.50},
        "TCS.NS": {"symbol": "TCS.NS", "price": 4000.0, "pct_change": 0.40},
        "ITC.NS": {"symbol": "ITC.NS", "price": 480.0, "pct_change": -0.20},
    }
    res = analyze_video_market_logic(quotes, [])
    assert res["is_sideways_conflict"] is True
    assert res["market_regime"] == "SIDEWAYS / CONFLICT"


def test_0930_anchor_deep_ensemble_and_consistency(tmp_path, monkeypatch):
    import pandas as pd

    monkeypatch.setenv("JARVIS_DB_PATH", str(tmp_path / "test_anchor.db"))
    db_mod._INITIALIZED_PATHS.clear()
    db_mod.init_all_tables(force=True)

    df_full = make_multiday_5m_ohlcv(n_days=22, bars_per_day=75)
    last_date = df_full["date_ist"].iloc[-1]
    prior = df_full[df_full["date_ist"] < last_date]
    today_all = df_full[df_full["date_ist"] == last_date]

    df_1015 = pd.concat([prior, today_all.iloc[:12]], ignore_index=True)
    df_1230 = pd.concat([prior, today_all.iloc[:39]], ignore_index=True)

    tech_1015 = compute_technicals(df_1015, interval="5m")
    tech_1230 = compute_technicals(df_1230, interval="5m")

    pred_1015 = run_ml_prediction(tech_1015["df"], interval="5m", steps_ahead=24, symbol="^NSEI", canonical_df=tech_1015["df"])
    pred_1230 = run_ml_prediction(tech_1230["df"], interval="5m", steps_ahead=24, symbol="^NSEI", canonical_df=tech_1230["df"])

    assert pred_1015["anchor_0930"]["predicted_close"] == pred_1230["anchor_0930"]["predicted_close"]
    assert pred_1015["anchor_0930"]["time_ist"] == "09:30 IST"
    assert pred_1015["predicted_day_low"] <= pred_1015["predicted_close"] <= pred_1015["predicted_day_high"]
    assert "deep_resnet" in pred_1015["ensemble_weights"]
    assert pred_1015["backtest_audit"]["days_audited"] >= 2

    pred_15m = run_ml_prediction(tech_1230["df"].iloc[::3].copy(), interval="15m", steps_ahead=24, symbol="^NSEI", canonical_df=tech_1230["df"])
    assert pred_15m["predicted_close"] == pred_1230["predicted_close"]
    assert pred_15m["anchor_0930"]["predicted_close"] == pred_1230["anchor_0930"]["predicted_close"]


def test_smoke_detector_catches_breakdown():
    df = make_multiday_5m_ohlcv(n_days=3, bars_per_day=30, seed=9)
    tech = compute_technicals(df, interval="5m")["df"].copy()
    idx = tech.index[-3:]
    tech.loc[idx, "volume"] = tech["volume"].mean() * 3.5
    tech.loc[idx, "high"] = tech.loc[idx, "close"] + 45.0
    tech.loc[idx, "close"] = tech.loc[idx, "open"] - 35.0
    tech.loc[idx, "low"] = tech.loc[idx, "close"] - 2.0

    smoke = detect_intraday_smoke(tech, quotes={"^INDIAVIX": {"price": 22.0, "pct_change": 7.5}})
    assert smoke["crash_smoke_pct"] >= 50.0
    assert smoke["status"] in ("SMOKE_DETECTED", "FIRE_IMMINENT")
    assert len(smoke["triggers"]) >= 2


def test_purged_validation_and_backtester(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DB_PATH", str(tmp_path / "phase4_val.db"))
    db_mod._INITIALIZED_URLS.clear()
    db_mod.init_all_tables(force=True)

    df = make_multiday_5m_ohlcv(n_days=22, bars_per_day=75)
    tech = compute_technicals(df, interval="5m")
    ml = run_ml_prediction(tech["df"], interval="5m", steps_ahead=12, symbol="^NSEI", canonical_df=tech["df"])

    val = ml["validation"]
    assert val["n_splits"] >= 5
    assert val["purge_gap_bars"] == 12
    assert isinstance(val["beats_baseline"], bool)
    assert "always_up_dir_acc_pct" in val["baselines"]
    assert "prev_direction_dir_acc_pct" in val["baselines"]
    assert "zero_drift_mae_pct" in val["baselines"]

    rng = np.random.default_rng(7)
    val2 = purged_walk_forward_validate(rng.normal(0, 1, size=(240, 6)), rng.normal(0, 0.01, size=(240,)), horizon=10, n_splits=5)
    assert val2["n_splits"] == 5
    assert all(f["purge_gap"] == 10 for f in val2["folds"])

    bt1 = run_vectorized_backtest(tech["df"], symbol="RELIANCE.NS", days=22, initial_capital=100000.0, slippage_bps=5.0)
    bt2 = run_vectorized_backtest(tech["df"], symbol="RELIANCE.NS", days=22, initial_capital=100000.0, slippage_bps=5.0)
    assert bt1["total_return_pct"] == bt2["total_return_pct"]
    assert bt1["total_costs_inr"] > 0.0 and bt1["total_slippage_inr"] > 0.0
    assert bt1["trade_count"] >= 1 and len(bt1["equity_curve"]) >= 10

    async def fake_chart(*_a, **_kw):
        return {"symbol": "RELIANCE.NS", "price": float(df["close"].iloc[-1]), "df": df}

    monkeypatch.setattr(main_mod, "fetch_chart", fake_chart)
    client = TestClient(main_mod.app)
    r = client.get("/api/backtest/RELIANCE.NS?days=20")
    assert r.status_code == 200
    assert r.json()["validation"]["n_splits"] >= 5
