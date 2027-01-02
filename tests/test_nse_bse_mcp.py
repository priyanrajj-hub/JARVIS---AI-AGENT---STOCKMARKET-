"""Unit tests for the built-in NSE & BSE MCP JSON-RPC 2.0 server, tools, and REST router."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend import nse_bse_mcp
from backend.main import app


def test_mcp_option_chain_summary_math():
    sample_records = {
        "underlyingValue": 25000.0,
        "expiryDates": ["05-Jan-2027", "12-Jan-2027"],
        "data": [
            {
                "strikePrice": 24800,
                "expiryDates": "05-Jan-2027",
                "CE": {"openInterest": 1000, "totalTradedVolume": 200, "changeinOpenInterest": 50, "impliedVolatility": 12.0, "lastPrice": 260.0},
                "PE": {"openInterest": 5000, "totalTradedVolume": 1200, "changeinOpenInterest": 300, "impliedVolatility": 13.0, "lastPrice": 45.0},
            },
            {
                "strikePrice": 25000,
                "expiryDates": "05-Jan-2027",
                "CE": {"openInterest": 3000, "totalTradedVolume": 800, "changeinOpenInterest": 150, "impliedVolatility": 11.5, "lastPrice": 120.0},
                "PE": {"openInterest": 3500, "totalTradedVolume": 900, "changeinOpenInterest": 200, "impliedVolatility": 12.5, "lastPrice": 115.0},
            },
            {
                "strikePrice": 25200,
                "expiryDates": "05-Jan-2027",
                "CE": {"openInterest": 6000, "totalTradedVolume": 1500, "changeinOpenInterest": 400, "impliedVolatility": 12.0, "lastPrice": 40.0},
                "PE": {"openInterest": 500, "totalTradedVolume": 100, "changeinOpenInterest": -20, "impliedVolatility": 13.5, "lastPrice": 240.0},
            },
        ],
    }
    res = nse_bse_mcp.compute_option_chain_summary(sample_records, underlying="NIFTY", expiry="05-Jan-2027")
    assert res["spot_price"] == 25000.0
    assert res["total_call_oi"] == 10000
    assert res["total_put_oi"] == 9000
    assert res["pcr_oi"] == 0.9
    assert res["max_pain_strike"] == 25000
    assert res["atm_iv_pct"] == 12.0
    assert res["resistance_call_walls"][0]["strike"] == 25200
    assert res["support_put_walls"][0]["strike"] == 24800


def test_mcp_jsonrpc_lifecycle_and_rest_routes(monkeypatch):
    nse_bse_mcp._CACHE.clear()
    monkeypatch.setattr(
        nse_bse_mcp,
        "nse_market_status",
        lambda: {
            "available": True,
            "exchange": "NSE",
            "source": "mock",
            "states": [{"market": "Capital Market", "status": "Close", "trade_date": "01-Jan-2027 15:40"}],
            "gift_nifty": {"price": 25334.5, "pct_change": -0.09, "expiry": "25-Jan-2027"},
            "india_market_cap": {"lakh_cr_inr": 501.23, "trillion_usd": 5.35},
        },
    )
    # Rebind registry entry so tools/call uses the mocked function
    schema, _ = nse_bse_mcp._TOOL_REGISTRY["nse_market_status"]
    monkeypatch.setitem(nse_bse_mcp._TOOL_REGISTRY, "nse_market_status", (schema, lambda _a: nse_bse_mcp.nse_market_status()))

    client = TestClient(app)

    # Discovery GET
    r_disc = client.get("/api/mcp")
    assert r_disc.status_code == 200
    disc = r_disc.json()
    assert disc["tools_count"] == 14
    assert disc["nse_tools_count"] == 10
    assert disc["bse_tools_count"] == 4

    # initialize
    r_init = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
    assert r_init.status_code == 200
    assert r_init.json()["result"]["serverInfo"]["name"] == "jarvis-nse-bse-mcp"
    assert r_init.headers.get("MCP-Protocol-Version") == "2025-03-26"

    # notification -> 202 empty
    r_notif = client.post("/api/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert r_notif.status_code == 202

    # ping & tools/list
    assert client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "ping"}).json()["result"] == {}
    tools_res = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "tools/list"}).json()["result"]["tools"]
    names = {t["name"] for t in tools_res}
    assert "nse_option_chain_summary" in names
    assert "bse_scrip_lookup" in names
    assert "bse_stock_quote" in names
    assert "bse_corporate_filings" in names

    # tools/call
    r_call = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "nse_market_status", "arguments": {}}})
    assert r_call.status_code == 200
    call_res = r_call.json()["result"]
    assert call_res["isError"] is False
    parsed = json.loads(call_res["content"][0]["text"])
    assert parsed["gift_nifty"]["price"] == 25334.5

    # unknown tool -> -32601
    r_bad = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "does_not_exist", "arguments": {}}})
    assert r_bad.json()["error"]["code"] == -32601

    # resources/list & resources/read
    r_res = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 6, "method": "resources/list"})
    assert len(r_res.json()["result"]["resources"]) == 4

    # REST convenience wrapper
    r_rest = client.post("/api/mcp/tools/nse_market_status", json={"arguments": {}})
    assert r_rest.status_code == 200
    assert r_rest.json()["data"]["india_market_cap"]["trillion_usd"] == 5.35

    r_rest_404 = client.post("/api/mcp/tools/nope", json={"arguments": {}})
    assert r_rest_404.status_code == 404


def test_bse_lookup_and_quote_fallback(monkeypatch):
    nse_bse_mcp._CACHE.clear()
    monkeypatch.setattr(nse_bse_mcp, "_bse_get_json", lambda _path, timeout=6: (_ for _ in ()).throw(RuntimeError("BSE API HTTP 403")))
    monkeypatch.setattr(
        nse_bse_mcp,
        "_yahoo_chart_quote",
        lambda sym, timeout=6: {
            "symbol": sym,
            "name": "Reliance Industries Ltd",
            "exchange": "BSE",
            "currency": "INR",
            "price": 1230.5,
            "previous_close": 1228.0,
            "change": 2.5,
            "pct_change": 0.2,
            "day_high": 1232.0,
            "day_low": 1220.0,
            "volume": 250000,
            "week52_high": 1611.0,
            "week52_low": 1152.0,
            "last_trade_ist": "2027-01-01 15:30:00 IST",
        },
    )

    lk = nse_bse_mcp.bse_scrip_lookup("RELIANCE")
    assert lk["available"] is True
    assert lk["scrip_code"] == "500325"

    lk_rev = nse_bse_mcp.bse_scrip_lookup("532540")
    assert lk_rev["symbol"] == "TCS"

    bq = nse_bse_mcp.bse_stock_quote("500325")
    assert bq["available"] is True
    assert bq["exchange"] == "BSE"
    assert bq["price"] == 1230.5
    assert bq["scrip_code"] == "500325"
    assert "403" in bq["bse_direct_api_note"]

    monkeypatch.setattr(
        nse_bse_mcp,
        "nse_corporate_announcements",
        lambda sym, days=60, limit=10: {"available": True, "announcements": [{"date": "31-Dec-2026", "category": "Trading Window", "summary": "Closed"}]},
    )
    monkeypatch.setattr(
        nse_bse_mcp,
        "nse_corporate_actions",
        lambda sym, limit=10: {"available": True, "actions": [{"ex_date": "05-Jun-2026", "subject": "Dividend - Rs 6 Per Share"}]},
    )
    fil = nse_bse_mcp.bse_corporate_filings("500325")
    assert fil["available"] is True
    assert fil["bse_direct_api_status"] == "BLOCKED_403"
    assert fil["actions"][0]["subject"] == "Dividend - Rs 6 Per Share"
