"""Paper Trading Desk, Edge Cases, SQLAlchemy Persistence & Alembic Migration Tests."""

from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
import pytest

import backend.db as db_mod
from backend import main as main_mod
from backend.auto_trader import get_all_market_sessions, run_autobot_cycle, set_autobot_enabled
from backend.connectors import set_setting
from backend.paper_trader import (
    DEFAULT_CAPITAL,
    MIN_CAPITAL,
    close_position,
    evaluate_live_triggers,
    get_portfolio,
    place_order,
    reset_account,
)
from backend.screener_tools import compute_nse_trade_costs, compute_trading_tools
from backend.telemetry import _RATE_BUCKETS


def test_min_10k_capital_and_trading_tools():
    assert DEFAULT_CAPITAL == 10000.0
    assert MIN_CAPITAL == 10000.0
    tools = compute_trading_tools(price=1000.0, day_high=1020.0, day_low=990.0, capital=10000.0)
    assert tools["mis_calculator"]["mis_exposure_5x"] == 50000.0
    assert tools["mis_calculator"]["max_mis_qty"] == 50
    assert len(tools["fibonacci"]) == 7
    assert tools["capital_tiers"][0]["capital"] == 10000

    costs = compute_nse_trade_costs(25000.0, 25500.0)
    assert costs["total_charges"] > 0 and costs["stt"] > 0 and costs["gst"] > 0


def test_paper_order_edge_cases_and_short_pnl(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DB_PATH", str(tmp_path / "paper_edge.db"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    db_mod._INITIALIZED_URLS.clear()
    db_mod.init_all_tables(force=True)
    reset_account(10000.0, session_id="edge")

    # Zero/negative qty & invalid side rejected
    with pytest.raises(ValueError, match="qty must be positive"):
        place_order("RELIANCE.NS", "LONG", 0, 1300.0, session_id="edge")
    with pytest.raises(ValueError, match="side must be LONG or SHORT"):
        place_order("RELIANCE.NS", "HOLD", 1, 1300.0, session_id="edge")

    # Insufficient margin rejected (50 qty * 2000 / 5 = 20000 > 10000)
    with pytest.raises(ValueError, match="Insufficient margin"):
        place_order("TCS.NS", "LONG", 50, 2000.0, product="MIS", session_id="edge")

    # SHORT position sizing & profit on downward close
    short_ord = place_order("INFY.NS", "SHORT", 4, 1500.0, product="MIS", stop_loss=1530.0, target_price=1460.0, session_id="edge")
    assert short_ord["margin_used"] == 1200.0
    closed = close_position(short_ord["order_id"], 1450.0, "CLOSED", session_id="edge")
    assert closed["realized_pnl"] == 200.0

    # Auto-trigger SL / Target hit
    long_ord = place_order("TCS.NS", "LONG", 2, 2000.0, product="MIS", stop_loss=1980.0, target_price=2040.0, session_id="edge")
    trig = evaluate_live_triggers({"TCS.NS": 2045.0}, session_id="edge")
    assert len(trig) == 1 and trig[0]["status"] == "TARGET_HIT"
    assert trig[0]["id"] == long_ord["order_id"]

    port = get_portfolio({}, session_id="edge")
    assert len(port["open_positions"]) == 0
    assert port["total_trades"] == 2
    assert port["win_rate"] == 100.0


def test_sqlalchemy_alembic_and_session_isolation(monkeypatch, tmp_path):
    alembic_db = tmp_path / "alembic_fresh.db"
    env = {**os.environ, "JARVIS_DB_PATH": str(alembic_db)}
    env.pop("DATABASE_URL", None)
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=os.path.dirname(os.path.dirname(__file__)),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert alembic_db.exists()
    import sqlite3

    with sqlite3.connect(alembic_db) as con:
        alembic_tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {"paper_accounts", "positions", "autobot_logs", "price_alerts", "automl_runs"}.issubset(alembic_tables)

    test_db = tmp_path / "phase2_iso.db"
    monkeypatch.setenv("JARVIS_DB_PATH", str(test_db))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("ADMIN_TOKEN", "phase2-admin-tok")
    db_mod._INITIALIZED_URLS.clear()
    db_mod.init_all_tables(force=True)
    _RATE_BUCKETS.clear()

    async def fake_quotes(*_a, **_kw):
        return {"RELIANCE.NS": {"symbol": "RELIANCE.NS", "price": 1350.0, "pct_change": 0.5}}

    monkeypatch.setattr(main_mod, "fetch_all_quotes", fake_quotes)

    c_a = TestClient(main_mod.app)
    r_ready = c_a.get("/api/ready")
    assert r_ready.status_code == 200
    assert r_ready.json()["ready"] is True
    assert r_ready.json()["db"]["dialect"] == "sqlite"

    assert c_a.get("/api/paper/portfolio").status_code == 200
    ord_a = c_a.post("/api/paper/order", json={"symbol": "RELIANCE.NS", "side": "LONG", "qty": 2})
    assert ord_a.status_code == 200
    pos_id = ord_a.json()["order"]["order_id"]
    assert len(ord_a.json()["portfolio"]["open_positions"]) == 1

    c_b = TestClient(main_mod.app)
    assert len(c_b.get("/api/paper/portfolio").json()["open_positions"]) == 0
    assert c_b.post("/api/paper/order", json={"symbol": "RELIANCE.NS", "side": "LONG", "qty": 1}).status_code == 200
    assert c_b.post(f"/api/paper/close/{pos_id}").status_code == 404

    r_csv = c_a.get("/api/paper/export.csv")
    assert r_csv.status_code == 200
    assert "RELIANCE.NS" in r_csv.text

    r_rst = c_a.post("/api/paper/reset", headers={"X-Admin-Token": "phase2-admin-tok"}, json={"capital": 12000})
    assert r_rst.status_code == 200
    assert len(r_rst.json()["open_positions"]) == 0
    assert r_rst.json()["starting_capital"] == 12000.0
    assert len(c_b.get("/api/paper/portfolio").json()["open_positions"]) == 1


def test_concurrent_db_and_autobot_no_lock_errors(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DB_PATH", str(tmp_path / "concurrent.db"))
    db_mod._INITIALIZED_URLS.clear()
    db_mod.init_all_tables(force=True)

    sessions = get_all_market_sessions()
    assert set(sessions.keys()) == {"india", "us", "commodities"}
    st = set_autobot_enabled(True)
    assert "min_signal_score" in st

    quotes = {
        "^NSEI": {"symbol": "^NSEI", "price": 25000.0, "pct_change": 0.9, "intraday_range_pct": 1.2, "day_high": 25050.0, "day_low": 24750.0},
        "RELIANCE.NS": {"symbol": "RELIANCE.NS", "price": 1350.0, "pct_change": 1.6, "intraday_range_pct": 1.9, "day_high": 1355.0, "day_low": 1330.0},
        "HDFCBANK.NS": {"symbol": "HDFCBANK.NS", "price": 1720.0, "pct_change": 1.2, "intraday_range_pct": 1.4, "day_high": 1725.0, "day_low": 1700.0},
        "INFY.NS": {"symbol": "INFY.NS", "price": 1820.0, "pct_change": -1.4, "intraday_range_pct": 1.7, "day_high": 1850.0, "day_low": 1815.0},
    }

    def worker(i: int):
        if i % 3 == 0:
            return run_autobot_cycle(quotes, force_scan=True)
        if i % 3 == 1:
            set_setting("ollama_model", f"llama3.2:{i}b")
            return get_portfolio({"RELIANCE.NS": 1352.0})
        try:
            return place_order("TCS.NS", "LONG", 1, 4000.0, product="MIS")
        except ValueError:
            return {"ok": True}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(worker, range(16)))
    assert len(results) == 16

    port = get_portfolio({"RELIANCE.NS": 1355.0, "HDFCBANK.NS": 1725.0, "TCS.NS": 4010.0})
    assert len(port["open_positions"]) >= 1
    assert port["total_equity"] > 0
