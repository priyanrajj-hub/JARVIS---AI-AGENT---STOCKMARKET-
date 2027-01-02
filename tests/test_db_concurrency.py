"""Verify unified SQLAlchemy DB layer: zero SQLite locks under concurrent Alerts/Paper/AutoML writes."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from backend import alerts_manager as alerts
from backend import db as db_mod
from backend.paper_trader import place_order


def test_concurrent_alerts_paper_and_automl_writes_no_lock(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DB_PATH", str(tmp_path / "concurrent.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    db_mod._INITIALIZED_URLS.clear()
    db_mod.init_all_tables(force=True)

    def worker(i: int) -> str:
        alerts.create_alert(
            symbol="ICICIBANK.NS" if i % 2 == 0 else "PATANJALI.NS",
            condition="ABOVE",
            target_price=1000.0 + i,
            note=f"thread-{i}",
        )
        alerts.evaluate_alerts({"ICICIBANK.NS": {"price": 1200.0}, "PATANJALI.NS": {"price": 271.0}})
        place_order(
            symbol="ICICIBANK.NS",
            side="LONG",
            qty=1,
            live_price=100.0,
            product="MIS",
            session_id=f"sess_{i}",
        )
        db_mod.record_automl_run({
            "last_run_date": "2027-01-02",
            "updated_ist": f"2027-01-02 17:4{i % 10}:00 IST",
            "trigger": "concurrency_test",
            "elapsed_ms": 123.4,
            "promoted": i == 0,
            "promotion_reason": "test",
            "dataset": {"symbols_trained": 10, "train_samples": 100, "test_samples": 40},
            "champion": {"id": "top3_ensemble", "label": "Top-3", "roc_auc": 0.62, "selection_score": 0.49},
            "leaderboard": [],
        })
        return "ok"

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(worker, range(12)))

    assert results == ["ok"] * 12
    health = db_mod.get_db_health()
    assert health["ok"] is True
    assert health["dialect"] == "sqlite"
    assert health["journal_mode"].lower() == "wal"
    assert health["counts"]["price_alerts"] == 12
    assert health["counts"]["automl_runs"] == 12
    assert health["counts"]["positions"] == 12
    assert len(db_mod.load_automl_history(limit=20)) == 12
