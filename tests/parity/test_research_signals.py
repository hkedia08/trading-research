"""Ported signal functions in ``trading_system.strategies.signals`` equal the frozen research exactly."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from trading_system.strategies import signals


def test_ported_features_equal_research_exactly(india, us, honest):
    sessions = pd.DatetimeIndex([pd.Timestamp(day) for day in india.sessions if day <= date(2026, 9, 30)])
    symbols = [*india.stock_symbols[:40], "NIFTYBEES", "LIQUIDBEES"]
    adj = pd.DataFrame({s: india.frames[s].adj_close.reindex(sessions) for s in symbols})
    raw = pd.DataFrame({s: india.frames[s].close.reindex(sessions) for s in symbols})
    vol = pd.DataFrame({s: india.frames[s].volume.reindex(sessions) for s in symbols})
    ported, original = signals.india_features(adj, raw, vol), honest.india.features(adj, raw, vol)
    assert set(ported) == set(original)
    for key in original:
        pd.testing.assert_frame_equal(ported[key], original[key])
    when = sessions[-1]
    rank_p, stage_p = signals.india_stock_rank(ported, when)
    rank_o, stage_o = honest.india.stock_rank(original, when)
    pd.testing.assert_series_equal(rank_p, rank_o)
    assert stage_p["quality_pass"] == stage_o["quality_pass"]
    momentum = original["momentum"].loc[when, ["NIFTYBEES", "LIQUIDBEES", *symbols[:5]]]
    assert signals.dual_weights(momentum, "LIQUIDBEES") == honest.india.dual_weights(momentum)

    us_symbols = us.stock_symbols[:40]
    us_index = pd.DatetimeIndex([pd.Timestamp(day) for day in us.sessions if day <= date(2026, 9, 30)])
    us_adj = pd.DataFrame({s: us.frames[s].adj_close.reindex(us_index) for s in us_symbols})
    us_raw = pd.DataFrame({s: us.frames[s].close.reindex(us_index) for s in us_symbols})
    us_vol = pd.DataFrame({s: us.frames[s].volume.reindex(us_index) for s in us_symbols})
    flags = pd.DataFrame(False, index=us_index, columns=us_symbols)
    ported_us = signals.us_stock_features(us_adj, us_raw, us_vol, flags)
    original_us = honest.improvements.stock_features(us_adj, us_raw, us_vol, flags)
    for key in original_us:
        pd.testing.assert_frame_equal(ported_us[key], original_us[key])
    rank_p, _ = signals.us_liquid_rank(ported_us, us_index[-1])
    rank_o, _ = honest.improvements.liquid_rank(original_us, us_index[-1])
    pd.testing.assert_series_equal(rank_p, rank_o)
    previous = [*list(rank_o.index[20:30]), "ZZZ"]
    assert signals.buffered_holdings(rank_p, previous, 15, 25) == honest.improvements.buffered_holdings(
        rank_o, previous, 15, 25)
    etf_momentum = pd.Series({"SPY": 0.1, "QQQ": 0.05, "TLT": np.nan, "IEF": 0.02, "BIL": 0.04})
    assert signals.dual_weights(etf_momentum, "BIL") == honest.improvements.dual_weights(etf_momentum)
    with pytest.raises(ValueError):
        signals.dual_weights(etf_momentum.drop("BIL"), "BIL")
