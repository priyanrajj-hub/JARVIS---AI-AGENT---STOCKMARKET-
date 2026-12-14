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
    assert r_good_origin.headers.get("Cross-Origin-Opener-Policy") == "same-origin-allow-popups"
    assert r_good_origin.headers.get("X-Permitted-Cross-Domain-Policies") == "none"
    assert "form-action 'self'" in r_good_origin.headers.get("Content-Security-Policy", "")


def test_head_spa_unknown_api_and_traversal_guards(tmp_path):
    import os
    from fastapi import FastAPI

    if os.path.isdir(main_mod.FRONTEND_DIST):
        client = TestClient(main_mod.app)
    else:
        dist = tmp_path / "dist"
        (dist / "images").mkdir(parents=True)
        (dist / "index.html").write_text("<!doctype html><title>J.A.R.V.I.S.</title>", encoding="utf-8")
        (dist / "llms.txt").write_text("# J.A.R.V.I.S.\n", encoding="utf-8")
        (dist / "images" / "jarvis-emblem.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
        test_app = FastAPI()
        main_mod._register_spa_routes(test_app, str(dist))
        client = TestClient(test_app)

    r_head = client.head("/")
    assert r_head.status_code == 200

    r_api_404 = client.get("/api/does-not-exist")
    assert r_api_404.status_code == 404
    assert r_api_404.json()["detail"] == "API endpoint not found"

    r_trav = client.get("/%2e%2e/%2e%2e/pyproject.toml")
    assert r_trav.status_code in (400, 404)
    assert "jarvis-ai-stockmarket" not in r_trav.text

    r_llms = client.get("/llms.txt")
    assert r_llms.status_code == 200
    assert "text/plain" in r_llms.headers.get("content-type", "")
    assert "J.A.R.V.I.S." in r_llms.text

    r_fav = client.get("/favicon.ico")
    assert r_fav.status_code == 200
    assert "image/webp" in r_fav.headers.get("content-type", "")


def test_logo_proxy_blocks_non_image_mime_types(monkeypatch):
    from backend.routers import system as sys_router

    sys_router._LOGO_CACHE.clear()

    class _FakeResp:
        def __init__(self, ctype, content):
            self.status_code = 200
            self.headers = {"content-type": ctype}
            self.content = content

    import curl_cffi.requests as cffi_requests

    monkeypatch.setattr(
        cffi_requests,
        "get",
        lambda *_a, **_kw: _FakeResp("text/html; charset=utf-8", b"<script>alert(1)</script>" * 10),
    )
    client = TestClient(main_mod.app)
    r = client.get("/api/logo?domain=untrusted-test.example&label=XT")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert "<script>" not in r.text
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert "sandbox" in r.headers.get("Content-Security-Policy", "")


def test_csv_formula_injection_neutralized():
    from backend.routers.paper import _csv_safe

    assert _csv_safe("=cmd|' /C calc'!A0").startswith("'=")
    assert _csv_safe("+1+1").startswith("'+")
    assert _csv_safe("-1+1").startswith("'-")
    assert _csv_safe("@SUM(A1)").startswith("'@")
    assert _csv_safe("Normal note") == "Normal note"
    assert _csv_safe(123.45) == 123.45


def test_json_ld_and_manifest_valid_and_no_dangerously_set_inner_html():
    import json
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parent.parent
    html = (root / "frontend" / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL)
    assert m is not None
    parsed = json.loads(m.group(1))
    assert parsed["@context"] == "https://schema.org"
    assert len(parsed["@graph"]) >= 2

    manifest = json.loads((root / "frontend" / "public" / "manifest.json").read_text(encoding="utf-8"))
    assert all(icon.get("purpose") in ("any", "maskable") for icon in manifest["icons"])

    for jsx in (root / "frontend" / "src").rglob("*.jsx"):
        assert "dangerouslySetInnerHTML" not in jsx.read_text(encoding="utf-8"), f"Unsafe HTML injection in {jsx}"

    sec_txt = (root / "frontend" / "public" / ".well-known" / "security.txt").read_text(encoding="utf-8")
    assert "Contact:" in sec_txt and "Expires:" in sec_txt


def test_market_symbol_and_limit_validation():
    client = TestClient(main_mod.app)
    assert client.get("/api/stock/BAD%20SYMBOL!").status_code == 400
    assert client.get("/api/backtest/BAD$SYM").status_code == 400
    assert client.get("/api/predictions/RELIANCE.NS/history?limit=9999").status_code == 422

