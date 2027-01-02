"""Unit tests for Index of World Today & Exchange Company Counts."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import world_indices
from backend.main import app


def _mock_sparks(symbols: list[str]) -> dict:
    out = {}
    for idx, sym in enumerate(symbols):
        base = 100.0 + idx * 10.0
        delta = 2.0 if idx % 2 == 0 else -1.5
        out[sym] = {
            "timestamp": [1767225600, 1767312000, 1767398400],
            "close": [base, base + 0.5, base + delta],
            "chartPreviousClose": base,
        }
    return out


def test_exchange_counts_and_world_summary() -> None:
    world_indices._WORLD_CACHE["ts"] = 0.0
    world_indices._WORLD_CACHE["data"] = None
    with patch.object(world_indices, "fetch_world_sparks", side_effect=_mock_sparks):
        res = world_indices.build_world_indices_summary(force=True)

    ex_ids = [e["id"] for e in res["exchange_counts"]]
    assert ex_ids == ["NSE", "BSE", "SP500", "NASDAQ", "DOW"]
    sp = next(e for e in res["exchange_counts"] if e["id"] == "SP500")
    assert sp["index_constituents"] == 500
    assert sp["stocks_lines"] == 503
    assert res["summary"]["total_indices"] == len(world_indices.WORLD_INDICES_CATALOG)
    assert res["summary"]["total_funds"] == len(world_indices.GLOBAL_INDEX_FUNDS)
    assert res["summary"]["best"] is not None
    assert res["summary"]["worst"] is not None
    assert all(x["flag_src"].startswith("/logos/flags/") for x in res["indices"])

    # Region filter
    funds_only = world_indices.build_world_indices_summary(force=False, region="Index Funds")
    assert len(funds_only["items"]) == len(world_indices.GLOBAL_INDEX_FUNDS)
    assert all(x["is_etf"] for x in funds_only["items"])

    eu_only = world_indices.build_world_indices_summary(force=False, region="Europe")
    assert len(eu_only["items"]) > 0
    assert all(x["region"] == "Europe" for x in eu_only["items"])


def test_world_indices_http_route() -> None:
    world_indices._WORLD_CACHE["ts"] = 0.0
    world_indices._WORLD_CACHE["data"] = None
    client = TestClient(app)
    with patch.object(world_indices, "fetch_world_sparks", side_effect=_mock_sparks):
        resp = client.get("/api/market/world-indices?region=India")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["active_region"] == "India"
    symbols = [x["symbol"] for x in payload["items"]]
    assert "^NSEI" in symbols
    assert "^BSESN" in symbols
    assert "^NSEBANK" in symbols
