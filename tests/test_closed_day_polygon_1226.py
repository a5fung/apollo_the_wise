"""Fri 2026-12-25 (market holiday): the 15:45 partial-exit scan read `session_close_time`'s 16:00 fallback
as a live session, asked Polygon for one bar over 12-25..12-25, got a 403 and paged "POLYGON DATA-API
FAILURE". The scan now stands down on a non-trading day, and `get_index_history` does not call Polygon for
a range that holds no NYSE session. Every calendar failure still makes the call."""
from __future__ import annotations

import logging
from datetime import datetime
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from agents.market_intelligence import collector
from agents.market_intelligence import scheduler as sched
from agents.market_intelligence import trading_calendar as tc
from tests.test_partial_exit_scan_half_day import _fire

ET = ZoneInfo("America/New_York")
CLOSED = [(2026, 12, 25), (2027, 1, 1), (2026, 12, 26), (2026, 12, 27)]


def _boom():
    raise RuntimeError("calendar library broken")


@pytest.mark.asyncio
@pytest.mark.parametrize("ymd", CLOSED)
@pytest.mark.parametrize("hh", [12, 15])
async def test_the_scan_stands_down_on_a_closed_day_without_a_page(monkeypatch, caplog, ymd, hh):
    caplog.set_level(logging.INFO)
    now = datetime(*ymd, hh, 45, tzinfo=ET)
    assert sched._partial_exit_scan_due(now) == (False, "market_closed")
    assert await _fire(monkeypatch, sched._partial_exit_scan_job, now) == (0, 0)
    assert caplog.text.count("Partial-exit scan: not a trading day") == 1


@pytest.fixture
def polygon(monkeypatch):
    get = AsyncMock(return_value={"results": [{"c": 1.0}]})
    monkeypatch.setattr(collector, "_polygon_get", get)
    return get


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end", [
    ("2026-12-25", "2026-12-25"),
    ("2027-01-01", "2027-01-01"),
    ("2026-12-26", "2026-12-27"),   # a weekend
    ("2026-12-25", "2026-12-27"),   # holiday + weekend
    ("2012-10-27", "2012-10-30"),   # Hurricane Sandy: weekend + two unscheduled closed days
])
async def test_a_range_with_no_session_is_not_requested(polygon, caplog, start, end):
    caplog.set_level(logging.INFO)
    assert await collector.get_index_history("AXGN", start, end) == []
    polygon.assert_not_awaited()
    assert "skipping nightly pull" not in caplog.text
    assert f"History for AXGN {start}..{end}: no NYSE session in the range, not requested" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end", [
    ("2026-12-24", "2026-12-24"),   # half day
    ("2026-11-10", "2026-11-10"),   # regular day
    ("2026-12-25", "2026-12-28"),   # holiday, weekend, then a session
    ("2026-12-24", "2026-12-25"),   # a session, then the holiday
    ("2025-12-25", "2026-12-25"),   # long history
    ("2026-12-28", "2026-12-25"),   # inverted: left to Polygon
    ("not-a-date", "2026-12-25"),
    ("2126-12-25", "2126-12-25"),   # outside the calendar's bounds
])
async def test_every_other_range_is_requested(polygon, start, end):
    assert await collector.get_index_history("AXGN", start, end) == [{"c": 1.0}]
    assert polygon.await_count == 1


@pytest.mark.asyncio
async def test_a_broken_calendar_still_requests(polygon, monkeypatch, caplog):
    monkeypatch.setattr(tc, "_get_nyse_calendar", _boom)
    assert await collector.get_index_history("AXGN", "2026-12-25", "2026-12-25") == [{"c": 1.0}]
    assert polygon.await_count == 1
    assert [r.levelno for r in caplog.records
            if "session check for 2026-12-25..2026-12-25 failed" in r.getMessage()] == [logging.WARNING]


def test_a_broken_calendar_leaves_the_scan_due(monkeypatch):
    monkeypatch.setattr(tc, "_get_nyse_calendar", _boom)
    assert sched._partial_exit_scan_due(datetime(2026, 12, 25, 15, 45, tzinfo=ET)) == (True, "due")
