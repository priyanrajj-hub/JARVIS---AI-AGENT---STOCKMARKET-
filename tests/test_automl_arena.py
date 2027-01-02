"""Unit and API tests for the 9-algorithm + Top-3 Ensemble AutoML Arena."""

from __future__ import annotations

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend import automl_arena as arena
from backend import main as main_mod
from backend.fast_kernel import FEATURE_NAMES
from backend.telemetry import _RATE_BUCKETS


def _synthetic_ohlcv(seed: int, n: int = 240) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    base_ts = 1_735_689_600  # 2025-01-01 UTC
    ts = np.array([base_ts + i * 86400 for i in range(n)], dtype=np.int64)
    rets = rng.normal(0.0005, 0.025, size=n)
    # Inject periodic washouts followed by sharp rebounds so both classes exist
    for k in range(35, n - 10, 22):
        rets[k - 2:k + 1] = -0.045
        rets[k + 1:k + 4] = 0.045
    close = 100.0 * np.exp(np.cumsum(rets))
    open_p = np.roll(close, 1)
    open_p[0] = close[0]
    high = np.maximum(open_p, close) * (1.0 + rng.uniform(0.002, 0.025, size=n))
    low = np.minimum(open_p, close) * (1.0 - rng.uniform(0.002, 0.025, size=n))
    vol = rng.uniform(500_000, 3_000_000, size=n)
    for k in range(35, n - 10, 22):
        vol[k] *= 3.2
    return {"t": ts, "o": open_p, "h": high, "l": low, "c": close, "v": vol}


def test_recalibrate_prior_and_scoring():
    raw = np.array([0.5, 0.8, 0.2, 0.9], dtype=np.float64)
    adj = arena._recalibrate_prior(raw, pi_tr=0.15)
    assert np.all((adj > 0.0) & (adj < 1.0))
    assert float(adj[0]) == pytest.approx(0.15, abs=1e-4)

    y_true = np.array([0, 0, 1, 0, 1, 0, 0, 0, 1, 0] * 3, dtype=np.int32)
    probs = np.where(y_true == 1, 0.65, 0.25)
    fwd = np.where(y_true == 1, 0.11, 0.01)
    scores = arena._score_predictions(y_true, probs, fwd)
    assert scores["roc_auc"] == 1.0
    assert scores["lift_x"] > 1.5
    assert 0.0 <= scores["selection_score"] <= 1.0


@pytest.mark.skipif(not arena.HAS_TORCH, reason="PyTorch optional dependency not installed")
def test_torch_tabular_resnet_fit_predict():
    rng = np.random.default_rng(7)
    X = rng.normal(size=(160, len(FEATURE_NAMES))).astype(np.float64)
    y = (X[:, 0] + X[:, 1] > 0.5).astype(np.int32)
    mdl = arena._TorchTabularResNet(in_dim=len(FEATURE_NAMES), hidden=16, epochs=3, lr=5e-3, seed=7)
    mdl.fit(X, y)
    probs = mdl.predict_proba(X[:20])
    assert probs.shape == (20, 2)
    assert np.allclose(probs.sum(axis=1), 1.0, atol=1e-5)
    assert np.all((probs >= 0.0) & (probs <= 1.0))


def test_automl_tournament_and_champion_persistence(monkeypatch, tmp_path):
    from backend import db as db_mod

    monkeypatch.setenv("JARVIS_DB_PATH", str(tmp_path / "arena_test.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    db_mod._INITIALIZED_URLS.clear()
    db_mod.init_all_tables(force=True)
    monkeypatch.setattr(arena, "_BASE_DIR", tmp_path)
    monkeypatch.setattr(arena, "_REGISTRY_PATH", tmp_path / "automl_registry.json")
    monkeypatch.setattr(arena, "_CHAMPION_PATH", tmp_path / "automl_champion.joblib")

    fake_syms = [f"SYN{i}.NS" for i in range(10)]
    monkeypatch.setattr(arena, "_PRIORITY_SYMBOLS", fake_syms)
    monkeypatch.setattr(arena, "ALL_STOCK_SYMBOLS", [])
    fake_data = {s: _synthetic_ohlcv(100 + i) for i, s in enumerate(fake_syms)}
    monkeypatch.setattr(arena, "_fetch_1y_ohlcv", lambda s: (s, fake_data.get(s)))

    res1 = arena.run_automl_tournament_sync(max_symbols=10, force=True, trigger="pytest_1")
    assert res1["champion"] is not None
    assert res1["promoted"] is True
    assert res1["champion_artifact_exists"] is True
    assert len(res1["leaderboard"]) >= 9  # 8 sklearn + ensemble (+ torch_resnet if installed)
    assert any(row["id"] == "top3_ensemble" for row in res1["leaderboard"])
    assert len(res1["history"]) == 1

    art = arena.load_champion_artifact()
    assert art is not None
    assert art["feature_names"] == FEATURE_NAMES
    X_sample = np.zeros((5, len(FEATURE_NAMES)), dtype=np.float64)
    preds = arena.predict_with_champion(art, X_sample)
    assert preds.shape == (5,)
    assert np.all((preds >= 0.01) & (preds <= 0.99))

    # Non-forced rerun same day returns cached_today=True without appending history
    res_cached = arena.run_automl_tournament_sync(max_symbols=10, force=False, trigger="pytest_cached")
    assert res_cached.get("cached_today") is True

    # Forced rerun appends to history
    res2 = arena.run_automl_tournament_sync(max_symbols=10, force=True, trigger="pytest_2")
    assert len(res2["history"]) == 2


def test_automl_api_status_and_remote_auth(monkeypatch):
    _RATE_BUCKETS.clear()
    client = TestClient(main_mod.app)

    r_status = client.get("/api/ai/automl/status")
    assert r_status.status_code == 200
    body = r_status.json()
    assert "scheduler" in body
    assert "torch_available" in body
    assert "leaderboard" in body

    # TestClient host is "testclient" (non-loopback) -> requires X-Admin-Token
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    assert client.post("/api/ai/automl/run?force=true").status_code == 401

    monkeypatch.setenv("ADMIN_TOKEN", "automl-test-token")

    async def _fake_run(max_symbols: int = 110, force: bool = True, trigger: str = "ui_manual"):
        return {"champion": {"id": "hist_gbr"}, "leaderboard": [], "trigger": trigger, "force": force}

    monkeypatch.setattr("backend.routers.market.run_automl_tournament", _fake_run)
    assert client.post("/api/ai/automl/run", headers={"X-Admin-Token": "wrong"}).status_code == 401
    r_ok = client.post("/api/ai/automl/run?force=true", headers={"X-Admin-Token": "automl-test-token"})
    assert r_ok.status_code == 200
    assert r_ok.json()["champion"]["id"] == "hist_gbr"
