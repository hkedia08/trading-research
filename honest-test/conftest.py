"""Shared fixtures for the honest-test research tests (never imported by the frozen runners)."""

from datetime import UTC, datetime

import pytest

WALL_CLOCK = datetime(2026, 11, 1, tzinfo=UTC)


@pytest.fixture
def frozen_wall_clock(monkeypatch):
    """Pin ``datetime.now()`` in the given runner modules to before every simulated run time.

    The forward runners stamp new orders at ``max(simulated now, real wall clock)`` so they never
    backdate; without this the month-end catch-up scenarios depend on the date the tests are run.
    """

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return WALL_CLOCK.astimezone(tz) if tz else WALL_CLOCK.replace(tzinfo=None)

    def pin(*modules):
        for module in modules:
            monkeypatch.setattr(module, "datetime", Clock)

    return pin
