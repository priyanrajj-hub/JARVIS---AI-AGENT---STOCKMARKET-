"""Security API tests: admin auth, webhook secrets & schema, SSRF, CORS, rate limit & headers."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

import backend.db as db_mod
from backend import main as main_mod
from backend.auth import validate_webhook_url
from backend.connectors import set_setting
from backend.telemetry import _RATE_BUCKETS


def test_admin_and_paper_auth_enforcement(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DB_PATH", str(tmp_path / "sec_auth.db"))
    db_mod._INITIALIZED_URLS.clear()
    db_mod.init_all_tables(force=True)
    _RATE_BUCKETS.clear()

    client = TestClient(main_mod.app)
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)

    protected = [
        ("POST", "/api/connectors/settings", {"broker_mode": "PAPER_LIVE"}),
        ("POST", "/api/connectors/test-alert", None),
        ("POST", "/api/connectors/broadcast-signal", {"symbol": "RELIANCE.NS", "action": "BUY", "entry": 100, "stop_loss": 95, "target_1": 105, "target_2": 110, "conviction": 80}),
        ("POST", "/api/paper/reset", {"capital": 10000}),
        ("POST", "/api/paper/autobot/toggle?enabled=false", None),
        ("POST", "/api/paper/autobot/run?force_scan=false", None),
        ("POST", "/api/paper/order", {"symbol": "RELIANCE.NS", "side": "LONG", "qty": 1}),
        ("POST", "/api/paper/close/1", None),
    ]
    for method, path, body in protected:
        resp = client.request(method, path, json=body)
        assert resp.status_code == 401, f"{path} expected 401 got {resp.status_code}"

    # Wrong admin token also gets 401 even when ADMIN_TOKEN is set
    monkeypatch.setenv("ADMIN_TOKEN", "strong-admin-token-456")
    resp_wrong = client.post("/api/connectors/settings", headers={"X-Admin-Token": "wrong"}, json={"broker_mode": "PAPER_LIVE"})
    assert resp_wrong.status_code == 401

    resp_ok = client.post("/api/connectors/settings", headers={"X-Admin-Token": "strong-admin-token-456"}, json={"broker_mode": "PAPER_LIVE"})
    assert resp_ok.status_code == 200
    assert "gemini_api_key" not in resp_ok.json()["settings"]
    assert "alert_webhook_url" not in resp_ok.json()["settings"]


def test_secret_storage_blocked_and_ssrf_rejected(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DB_PATH", str(tmp_path / "sec_ssrf.db"))
    db_mod._INITIALIZED_URLS.clear()
    db_mod.init_all_tables(force=True)
    _RATE_BUCKETS.clear()

    for key in ("gemini_api_key", "delta_api_secret", "tradingview_secret", "telegram_bot_token"):
        with pytest.raises(ValueError):
            set_setting(key, "sensitive-value")

    assert validate_webhook_url("https://discord.com/api/webhooks/123/abc").startswith("https://discord.com")
    for bad in (
        "http://discord.com/api/webhooks/123/abc",
        "https://localhost/hook",
        "https://127.0.0.1/hook",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.1/hook",
        "https://user:pass@discord.com/api/webhooks/123/abc",
        "https://evil.example.com/steal",
    ):
        with pytest.raises(ValueError):
            validate_webhook_url(bad)

    monkeypatch.setenv("ADMIN_TOKEN", "ssrf-admin-tok")
    client = TestClient(main_mod.app)
    r_bad = client.post("/api/connectors/settings", headers={"X-Admin-Token": "ssrf-admin-tok"}, json={"alert_webhook_url": "http://127.0.0.1:9000/hook"})
    assert r_bad.status_code == 400


def test_webhook_secret_schema_and_size_checks(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DB_PATH", str(tmp_path / "sec_wh.db"))
    db_mod._INITIALIZED_URLS.clear()
    db_mod.init_all_tables(force=True)
    _RATE_BUCKETS.clear()

    async def fake_quotes(*_a, **_kw):
        return {"RELIANCE.NS": {"symbol": "RELIANCE.NS", "price": 1340.0, "pct_change": 0.5}}

    monkeypatch.setattr(main_mod, "fetch_all_quotes", fake_quotes)
    client = TestClient(main_mod.app)

    monkeypatch.delenv("TRADINGVIEW_SECRET", raising=False)
    assert client.post("/api/webhook/tradingview", json={"symbol": "RELIANCE.NS", "action": "BUY", "qty": 1, "secret": "x"}).status_code == 503

    monkeypatch.setenv("TRADINGVIEW_SECRET", "tv-secret-ok")
    assert client.post("/api/webhook/tradingview", json={"symbol": "RELIANCE.NS", "action": "BUY", "qty": 1}).status_code == 403
    assert client.post("/api/webhook/tradingview", json={"symbol": "RELIANCE.NS", "action": "BUY", "qty": 1, "secret": "wrong"}).status_code == 403
    assert client.post("/api/webhook/tradingview", json={"symbol": "RELIANCE.NS", "action": "INVALID", "qty": 1, "secret": "tv-secret-ok"}).status_code == 422
    assert client.post("/api/webhook/tradingview", json={"symbol": "RELIANCE.NS", "action": "BUY", "qty": 0, "secret": "tv-secret-ok"}).status_code == 422
    assert client.post("/api/webhook/tradingview", json={"symbol": "BAD;DROP TABLE", "action": "BUY", "qty": 1, "secret": "tv-secret-ok"}).status_code == 422

    r_ok = client.post("/api/webhook/tradingview", json={"symbol": "RELIANCE.NS", "action": "BUY", "qty": 2, "secret": "tv-secret-ok"})
    assert r_ok.status_code == 200
    assert r_ok.json()["status"] == "received"


def test_cors_and_security_headers(monkeypatch):
    _RATE_BUCKETS.clear()
    client = TestClient(main_mod.app)

    r_bad_origin = client.get("/api/health", headers={"Origin": "https://evil.attacker.com"})
    assert "access-control-allow-origin" not in r_bad_origin.headers
    assert "Content-Security-Policy" in r_bad_origin.headers
    assert "Strict-Transport-Security" in r_bad_origin.headers
    assert r_bad_origin.headers["X-Frame-Options"] == "DENY"
    assert r_bad_origin.headers["X-Content-Type-Options"] == "nosniff"

    r_good_origin = client.get("/api/health", headers={"Origin": "https://jarvis-ai-stockmarket.vercel.app"})
    assert r_good_origin.headers.get("access-control-allow-origin") == "https://jarvis-ai-stockmarket.vercel.app"
