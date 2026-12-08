"""Shared deterministic fixtures & offline network protection for all tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd
import pytest

IST = timezone(timedelta(hours=5, minutes=30))


class _OfflineResponse:
    def __init__(self, status_code: int = 503, json_data: Any = None, text: str = "") -> None:
        self.status_code = status_code
        self._json = json_data if json_data is not None else {}
        self.text = text
        self.content = text.encode("utf-8")
        self.headers: dict[str, str] = {"content-type": "application/json"}

    def json(self) -> Any:
        return self._json

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"Offline mock HTTP {self.status_code}")


@pytest.fixture(autouse=True)
def mock_external_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent any accidental outbound HTTP requests so tests are fast, offline & deterministic."""
    from curl_cffi import requests as cffi_requests

    def _blocked_http(*_args: Any, **_kwargs: Any) -> _OfflineResponse:
        return _OfflineResponse(status_code=503, json_data={})

    monkeypatch.setattr(cffi_requests, "get", _blocked_http)
    monkeypatch.setattr(cffi_requests, "post", _blocked_http)


def make_sample_ohlcv(n_bars: int = 120) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    base_ts = int(datetime(2026, 11, 26, 9, 15, tzinfo=IST).timestamp())
    times = [base_ts + i * 300 for i in range(60)]
    day2_ts = int(datetime(2026, 11, 27, 9, 15, tzinfo=IST).timestamp())
    times.extend(day2_ts + i * 300 for i in range(n_bars - 60))

    closes = 1000.0 + np.cumsum(rng.normal(0.3, 2.2, size=len(times)))
    opens = np.roll(closes, 1)
    opens[0] = 1000.0
    highs = np.maximum(opens, closes) + rng.uniform(0.5, 2.5, size=len(times))
    lows = np.minimum(opens, closes) - rng.uniform(0.5, 2.5, size=len(times))
    vols = rng.integers(10000, 90000, size=len(times)).astype(float)

    df = pd.DataFrame({
        "time": times,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": vols,
    })
    df["dt_ist"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.tz_convert(IST)
    df["date_ist"] = df["dt_ist"].dt.date
    return df


def make_multiday_5m_ohlcv(n_days: int = 22, bars_per_day: int = 75, seed: int = 19) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    price = 25000.0
    start_day = datetime(2026, 11, 2, 9, 15, tzinfo=IST)
    day_idx = 0
    cur_dt = start_day
    while day_idx < n_days:
        if cur_dt.weekday() < 5:
            for b in range(bars_per_day):
                ts = int((cur_dt + timedelta(minutes=5 * b)).timestamp())
                drift = 0.25 if (day_idx % 2 == 0) else -0.2
                ret = rng.normal(drift, 8.5)
                o = price
                c = max(100.0, o + ret)
                h = max(o, c) + float(rng.uniform(2.0, 12.0))
                lo = min(o, c) - float(rng.uniform(2.0, 12.0))
                v = float(rng.integers(50000, 220000))
                rows.append({"time": ts, "open": o, "high": h, "low": lo, "close": c, "volume": v})
                price = c
            day_idx += 1
        cur_dt = cur_dt + timedelta(days=1)

    df = pd.DataFrame(rows)
    df["dt_ist"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.tz_convert(IST)
    df["date_ist"] = df["dt_ist"].dt.date
    return df
