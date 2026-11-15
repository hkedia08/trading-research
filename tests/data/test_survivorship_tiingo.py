"""Offline test of ``honest-test/survivorship_bias.tiingo_fill`` against a fake Tiingo session."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from data_testkit import FakeResponse, FakeSession, fake_http, utc

from trading_system.data.http import RetryPolicy
from trading_system.data.providers.tiingo import TiingoProvider

HONEST = Path(__file__).resolve().parents[2] / "honest-test"
NOW = utc(2026, 11, 7, 10)  # Saturday; last completed U.S. session 2026-11-06
TOKEN = "tiingo-secret-token-123"


def tiingo_rows() -> list[dict[str, Any]]:
    """Four sessions: 4:1 split on 11-04, 0.25 dividend (post-split share) on 11-05."""
    return [
        {"date": "2026-11-02T00:00:00.000Z", "open": 400.0, "high": 404.0, "low": 396.0, "close": 400.0,
         "volume": 1000, "adjClose": 99.75, "divCash": 0.0, "splitFactor": 1.0},
        {"date": "2026-11-03T00:00:00.000Z", "open": 404.0, "high": 408.0, "low": 400.0, "close": 404.0,
         "volume": 1100, "adjClose": 100.74, "divCash": 0.0, "splitFactor": 1.0},
        {"date": "2026-11-04T00:00:00.000Z", "open": 102.0, "high": 103.0, "low": 101.0, "close": 102.0,
         "volume": 4800, "adjClose": 101.75, "divCash": 0.0, "splitFactor": 4.0},
        {"date": "2026-11-05T00:00:00.000Z", "open": 102.5, "high": 103.5, "low": 102.0, "close": 103.0,
         "volume": 4000, "adjClose": 103.0, "divCash": 0.25, "splitFactor": 1.0},
        {"date": "2026-11-06T00:00:00.000Z", "open": 103.0, "high": 104.0, "low": 102.5, "close": 103.5,
         "volume": 4100, "adjClose": 103.5, "divCash": 0.0, "splitFactor": 1.0},
    ]


def tiingo(session: FakeSession, **kw: Any) -> TiingoProvider:
    http = fake_http(session, name="tiingo",
                     retry=RetryPolicy(max_attempts=1, deny_statuses=frozenset({401, 403, 429})))
    return TiingoProvider(TOKEN, http, calendars=None, now_fn=lambda: NOW, **kw)


def _survivorship() -> Any:
    if str(HONEST) not in sys.path:
        sys.path.insert(0, str(HONEST))
    import survivorship_bias

    return survivorship_bias


def test_survivorship_tiingo_fill_is_optional_capped_and_cached(tmp_path: Any) -> None:
    sb = _survivorship()
    histories, status = sb.tiingo_fill(["AAPL"], tmp_path, environ={})
    assert histories == {} and status["status"] == "not configured" and status["requested"] == 0

    def session() -> FakeSession:
        return FakeSession({"daily/AAPL/prices": FakeResponse(200, json.dumps(tiingo_rows()).encode()),
                            "daily/GONE/prices": FakeResponse(404, b'{"detail":"Error: Ticker not found"}'),
                            "daily/MORE/prices": FakeResponse(200, json.dumps(tiingo_rows()).encode())})

    first = session()
    histories, status = sb.tiingo_fill(["AAPL", "GONE", "MORE"], tmp_path, cap=2, provider=tiingo(first))
    assert sorted(histories) == ["AAPL"] and len(first.calls) == 2
    assert (status["requested"], status["filled"], status["no_data"], status["deferred_by_cap"]) == (2, 1, 1, 1)
    frame = histories["AAPL"]
    assert list(frame.columns) == ["Open", "Close", "Volume", "AdjustedClose", "AdjustedOpen"]
    assert frame.index[-1] == pd.Timestamp("2026-11-05")  # research END cutoff
    assert frame.loc["2026-11-02", "Close"] == pytest.approx(100.0)  # split-adjusted like Yahoo Close
    assert frame.loc["2026-11-02", "AdjustedOpen"] == pytest.approx(100.0 * 99.75 / 100.0)
    second = session()
    histories, status = sb.tiingo_fill(["AAPL", "GONE", "MORE"], tmp_path, cap=2, provider=tiingo(second))
    assert sorted(histories) == ["AAPL", "MORE"] and len(second.calls) == 1  # only MORE was new
    assert status["from_cache"] == 2 and status["no_data"] == 1
    limited = FakeSession({"tiingo": FakeResponse(429, b"")})
    histories, status = sb.tiingo_fill(["NEW1", "NEW2"], tmp_path, cap=5, provider=tiingo(limited))
    assert histories == {} and status["stopped"] and status["deferred_by_cap"] == 2
    assert not list(tmp_path.glob("NEW*"))  # a refusal is never cached as "no data"
