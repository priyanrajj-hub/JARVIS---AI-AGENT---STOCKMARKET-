"""Unit tests for native C/Rust kernel loader and Bounce AI engine."""

from __future__ import annotations

from unittest.mock import patch
import numpy as np
from fastapi.testclient import TestClient

from backend import bounce_ai, fast_kernel
from backend.main import app


def test_fast_kernel_outputs_finite_16_features() -> None:
    rng = np.random.default_rng(7)
    n = 120
    cl = 200.0 * np.exp(np.cumsum(rng.normal(0.0, 0.02, n)))
    op = cl * (1.0 + rng.normal(0.0, 0.005, n))
    hi = np.maximum(op, cl) * (1.0 + np.abs(rng.normal(0.0, 0.01, n)))
    lo = np.minimum(op, cl) * (1.0 - np.abs(rng.normal(0.0, 0.01, n)))
    vl = rng.uniform(1e5, 3e6, n)

    feats = fast_kernel.extract_washout_features(op, hi, lo, cl, vl)
    assert feats.shape == (n, 16)
    assert np.all(np.isfinite(feats))
    # RSI in [0, 100], dist_52w_low >= 0, dist_52w_hi <= 0
    assert np.all((feats[:, 7] >= 0.0) & (feats[:, 7] <= 100.0))
    assert np.all(feats[:, 5] >= 0.0)
    assert np.all(feats[:, 6] <= 0.0)

    status = fast_kernel.get_kernel_status()
    assert status["feature_count"] == 16
    assert "c11" in status["sources_present"]
    assert "rust" in status["sources_present"]


def test_circuit_bounce_routes_mocked() -> None:
    client = TestClient(app)
    r_k = client.get("/api/ai/kernel-status")
    assert r_k.status_code == 200
    assert r_k.json()["benchmark"]["bars_processed"] == 252

    fake_payload = {
        "updated_ist": "2027-01-02 17:30:00 IST",
        "nse_status": {"available": True, "status": "Close", "trade_date": "01-Jan-2027 15:40"},
        "kernel": {"backend": "numpy_c_vectorized", "elapsed_ms": 4.2, "bars_per_sec": 350000},
        "model": {"roc_auc": 0.68, "train_samples": 1200, "test_samples": 300},
        "zero_peek_replays": [{"symbol": "PATANJALI.NS", "ml_prob_pct": 52.0}],
        "count": 1,
        "items": [{"symbol": "PATANJALI.NS", "final_conviction_score": 72.0}],
        "note": "ok",
    }
    with patch("backend.routers.market.build_circuit_bounce_ai", return_value=fake_payload):
        r_b = client.get("/api/ai/circuit-bounce")
    assert r_b.status_code == 200
    assert r_b.json()["items"][0]["symbol"] == "PATANJALI.NS"
    assert bounce_ai._display_name("PATANJALI.NS") == "Patanjali Foods"


def test_numpy_vectorized_matches_native_and_handles_empty() -> None:
    empty = np.zeros(0, dtype=np.float64)
    assert fast_kernel.extract_washout_features(empty, empty, empty, empty, empty).shape == (0, 16)
    assert fast_kernel._extract_numpy_vectorized(empty, empty, empty, empty, empty).shape == (0, 16)

    rng = np.random.default_rng(19)
    n = 160
    cl = np.ascontiguousarray(150.0 * np.exp(np.cumsum(rng.normal(0.0, 0.025, n))), dtype=np.float64)
    op = np.ascontiguousarray(cl * (1.0 + rng.normal(0.0, 0.004, n)), dtype=np.float64)
    hi = np.ascontiguousarray(np.maximum(op, cl) * 1.015, dtype=np.float64)
    lo = np.ascontiguousarray(np.minimum(op, cl) * 0.985, dtype=np.float64)
    vl = np.ascontiguousarray(rng.uniform(2e5, 4e6, n), dtype=np.float64)

    native_out = fast_kernel.extract_washout_features(op, hi, lo, cl, vl)
    numpy_out = fast_kernel._extract_numpy_vectorized(op, hi, lo, cl, vl)
    assert np.allclose(native_out, numpy_out, atol=1e-6)


def test_bounce_ai_end_to_end_offline(monkeypatch) -> None:
    from datetime import datetime, timedelta, timezone

    bounce_ai._RESULT_CACHE["ts"] = 0.0
    bounce_ai._RESULT_CACHE["data"] = None
    bounce_ai._NEWS_CACHE.clear()

    def _mk_ohlcv(seed: int, n: int = 200) -> dict[str, np.ndarray]:
        rng = np.random.default_rng(seed)
        base_ts = int((datetime.now(timezone.utc) - timedelta(days=n)).timestamp())
        ts = np.array([base_ts + i * 86400 for i in range(n)], dtype=np.int64)
        rets = rng.normal(0.0, 0.022, size=n)
        for k in range(35, n - 8, 25):
            rets[k - 2:k + 1] = -0.05
            rets[k + 1:k + 4] = 0.048
        # Ensure latest bar looks like a washout / near 52W low
        rets[-4:-1] = -0.05
        rets[-1] = 0.015
        cl = 200.0 * np.exp(np.cumsum(rets))
        op = np.roll(cl, 1)
        op[0] = cl[0]
        hi = np.maximum(op, cl) * 1.02
        lw = np.minimum(op, cl) * 0.98
        vl = rng.uniform(5e5, 2e6, size=n)
        vl[-2] *= 4.0
        vl[-1] *= 3.0
        return {"t": ts, "o": op, "h": hi, "l": lw, "c": cl, "v": vl}

    fake_syms = ["PATANJALI.NS", "CUPID.NS", "TCS.NS", "INFY.NS", "ITC.NS", "NIFTYBEES.NS"]
    fake_map = {s: _mk_ohlcv(10 + i) for i, s in enumerate(fake_syms)}
    monkeypatch.setattr(bounce_ai, "_PRIORITY_SYMBOLS", fake_syms)
    monkeypatch.setattr(bounce_ai, "ALL_STOCK_SYMBOLS", [])
    monkeypatch.setattr(bounce_ai, "_fetch_1y_ohlcv", lambda s: (s, fake_map.get(s)))
    monkeypatch.setattr(bounce_ai, "nse_market_status", lambda: {"available": True, "source": "NSE Mock", "states": [{"market": "Capital Market", "status": "Close", "trade_date": "01-Jan-2027 15:40", "last": 25275.5, "pct_change": 0.07}]})
    monkeypatch.setattr(bounce_ai, "nse_equity_quote", lambda sym: {"available": True, "price": 271.0, "pct_change": 6.69, "last_update_time": "01-Jan-2027 16:00:00", "delivery_pct": 18.2, "traded_value_cr": 120.5, "symbol_pe": 14.8, "sector_pe": 16.0})
    monkeypatch.setattr(bounce_ai, "nse_corporate_announcements", lambda sym: {"available": True, "announcements": [{"date": "01-Jan-2027", "category": "Board Meeting", "summary": "Buyback update", "attachment_url": "https://nseindia.com/doc.pdf"}]})
    monkeypatch.setattr(bounce_ai, "nse_board_meetings", lambda sym: {"available": True, "meetings": [{"date": "05-Jan-2028", "purpose": "Buyback", "description": "Consider equity buyback"}, {"date": "10-Nov-2025", "purpose": "Results", "description": "Q2 results"}]})
    monkeypatch.setattr(bounce_ai, "fetch_screener_sync", lambda sym: {"available": True, "ratios": {"Market Cap": "₹29,488 Cr.", "Stock P/E": "14.8", "Book Value": "₹124", "ROCE": "12.1 %", "ROE": "16.0 %"}, "pros": ["Low debt"], "cons": [], "url": f"https://www.screener.in/company/{sym}/"})

    class _FakeRss:
        status_code = 200
        text = """<rss version="2.0"><channel>
        <item><title>Patanjali Foods announces upcoming buyback board meeting after crash</title><link>https://example.com/1</link><pubDate>Thu, 01 Jan 2027 10:00:00 GMT</pubDate><source>Mint</source></item>
        <item><title>Shares tumble on selling pressure before rebound</title><link>https://example.com/2</link><pubDate>Wed, 31 Dec 2026 09:00:00 GMT</pubDate><source>ET</source></item>
        </channel></rss>"""

    monkeypatch.setattr(bounce_ai.cffi_requests, "get", lambda *_a, **_kw: _FakeRss())

    # Force inline blend path so bounce_ai tests cover _fit_blend/_predict_blend too
    from backend import automl_arena
    monkeypatch.setattr(automl_arena, "load_champion_artifact", lambda: None)

    out = bounce_ai.build_circuit_bounce_ai_sync(force=True)
    assert out["count"] >= 2
    assert out["items"][0]["nse_live"] is True
    assert out["items"][0]["screener"]["pe_flag"] == "VALUE P/E"
    assert len(out["items"][0]["nse_filings"]["upcoming_meetings"]) == 1
    assert out["items"][0]["news_21d"]["total_headlines_21d"] == 2
    assert bounce_ai._display_name("UNKNOWN.NS") == "UNKNOWN"
    assert bounce_ai._sector_name("NIFTYBEES.NS") == "IN Broad ETF"
    assert bounce_ai._parse_nse_date("05-Jan-2028") is not None
    assert bounce_ai._parse_nse_date("bad-date") is None

    # Test zero-peek replay helper directly on an existing bar date
    X_all, y_all, t_all, _, _, k_info = bounce_ai._build_supervised_dataset(fake_map, horizon=5, high_thr=0.05, close_thr=0.03)
    target_ts = int(fake_map["PATANJALI.NS"]["t"][-15])
    target_date = datetime.fromtimestamp(target_ts, tz=bounce_ai.IST).strftime("%Y-%m-%d")
    rp = bounce_ai._replay_case("PATANJALI.NS", target_date, fake_map, k_info["feat_cache"], X_all, y_all, t_all)
    assert rp is not None and rp["zero_peek"] is True
