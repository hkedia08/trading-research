"""Rebalance cadence: production month-end rules match the frozen research calendars exactly."""

from __future__ import annotations

from datetime import date

import pandas as pd
from strategy_fixtures import IN_HOLIDAYS, US_CALENDAR

from trading_system.strategies import month_end_sessions, month_end_signal


def test_month_end_matches_research_india(india, honest):
    checked = [day for day in india.sessions if day <= date(2026, 11, 30)]
    for day in checked:
        assert month_end_signal(day, india.sessions) == honest.india_forward.month_end(day, IN_HOLIDAYS), day
    positions = honest.portfolio.monthly_signal_dates(pd.DatetimeIndex(india.sessions))
    assert month_end_sessions(india.sessions) == [india.sessions[position] for position in positions]
    assert date(2026, 3, 30) in month_end_sessions(india.sessions)  # 2026-03-31 is a holiday
    assert date(2026, 11, 8) in india.sessions  # research special Sunday session is honoured by the fixture
    assert not month_end_signal(date(2026, 3, 31), india.sessions)  # holiday, not a session


def test_month_end_matches_research_us(us, honest):
    for day in (day for day in us.sessions if day <= date(2026, 11, 30)):
        assert month_end_signal(day, us.sessions) == honest.us_forward.is_month_end(day, US_CALENDAR), day
    positions = honest.portfolio.monthly_signal_dates(pd.DatetimeIndex(us.sessions))
    assert month_end_sessions(us.sessions) == [us.sessions[position] for position in positions]
