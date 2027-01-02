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
