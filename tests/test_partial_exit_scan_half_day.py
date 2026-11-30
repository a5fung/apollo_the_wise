"""2026-11-30 (TENB 1579): on the half day Fri 2026-11-27 (close 13:00 ET) the 15:45 `partial_exit_scan`
ran AFTER the close. Its breakout stall cut cancelled the stop and queued a market sale that could not
fill until Monday's open — the cut is meant to be taken at the close of the cut session, market open.

The scan now runs in the 15 minutes before the REAL session close: 15:45 on a regular day (unchanged),
12:45 on a half day (a second slot), and it stands down once the session has shut.
"""
from __future__ import annotations

from datetime import datetime, time
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from apscheduler.triggers.cron import CronTrigger

from agents.market_intelligence import scheduler as sched
from agents.market_intelligence.broker import live_tracker as lt

ET = ZoneInfo("America/New_York")
HALF_DAYS = [(2026, 11, 27), (2026, 12, 24)]
REGULAR = (2026, 11, 30)


def _at(ymd, hh, mm, ss=0):
    return datetime(*ymd, hh, mm, ss, tzinfo=ET)


async def _fire(monkeypatch, job, now):
    """Run one scheduler slot at `now` (real NYSE calendar). Returns (scan calls, failure pages)."""
    from agents.market_intelligence import constants
    monkeypatch.setattr(constants, "LIVE_TRADING_ENABLED", True)
    monkeypatch.setattr(sched, "_partial_exit_scan_now", lambda: now)
    scan = AsyncMock(return_value=[])
    monkeypatch.setattr(lt, "run_partial_exits", scan)
    failed = AsyncMock()
    monkeypatch.setattr(sched, "notify_job_failure", failed)
    monkeypatch.setattr(sched, "log_audit_event", AsyncMock())
    await job()
    return scan.await_count, failed.await_count


@pytest.mark.asyncio
@pytest.mark.parametrize("ymd", HALF_DAYS)
async def test_on_a_half_day_the_scan_runs_before_the_1300_close(monkeypatch, ymd):
    assert await _fire(monkeypatch, sched._partial_exit_scan_early_close_job, _at(ymd, 12, 45)) == (1, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("ymd", HALF_DAYS)
async def test_on_a_half_day_the_1545_slot_stands_down(monkeypatch, ymd):
    """THE BUG: this run acted on a closed market. It is also what stops a second run on the day."""
    assert await _fire(monkeypatch, sched._partial_exit_scan_job, _at(ymd, 15, 45)) == (0, 0)


@pytest.mark.asyncio
async def test_a_regular_day_is_unchanged(monkeypatch):
    assert await _fire(monkeypatch, sched._partial_exit_scan_job, _at(REGULAR, 15, 45)) == (1, 0)
    # the 600 s misfire grace still lands inside the session
    assert await _fire(monkeypatch, sched._partial_exit_scan_job, _at(REGULAR, 15, 55)) == (1, 0)
    # and the half-day slot does nothing on a regular day
    assert await _fire(monkeypatch, sched._partial_exit_scan_early_close_job,
                       _at(REGULAR, 12, 45)) == (0, 0)


@pytest.mark.asyncio
async def test_the_scan_never_runs_once_the_session_has_shut(monkeypatch):
    assert await _fire(monkeypatch, sched._partial_exit_scan_job, _at(REGULAR, 16, 0)) == (0, 0)
    assert await _fire(monkeypatch, sched._partial_exit_scan_early_close_job,
                       _at(HALF_DAYS[0], 13, 0)) == (0, 0)


@pytest.mark.asyncio
async def test_an_early_close_no_slot_covers_is_paged_not_silently_skipped(monkeypatch):
    """Every scheduled NYSE early close is 13:00. One at another time would leave the day with no
    scan before its close — that must reach the operator, not pass as a quiet stand-down."""
    monkeypatch.setattr(sched, "session_close_time", lambda d: time(14, 0))
    assert await _fire(monkeypatch, sched._partial_exit_scan_job, _at(REGULAR, 15, 45)) == (0, 1)


@pytest.mark.asyncio
async def test_an_unreadable_calendar_keeps_the_1545_run(monkeypatch):
    """`session_close_time` falls back to 16:00 on a calendar error: the regular slot still runs."""
    from agents.market_intelligence import trading_calendar as tc

    def _boom():
        raise RuntimeError("calendar library broken")
    monkeypatch.setattr(tc, "_get_nyse_calendar", _boom)
    assert await _fire(monkeypatch, sched._partial_exit_scan_job, _at(REGULAR, 15, 45)) == (1, 0)


def _registered_jobs(monkeypatch) -> dict:
    """What `start_scheduler` REALLY registers, by job id (the capture test_job_partition uses)."""
    import asyncio

    from tests.test_job_partition import _CapturingScheduler, _start
    made = []

    class _Keep(_CapturingScheduler):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.all_jobs = {}
            made.append(self)

        def add_job(self, func, trigger=None, *a, id=None, **k):
            super().add_job(func, trigger, *a, id=id, **k)
            self.all_jobs[id] = self._jobs[-1]
    monkeypatch.setattr(sched, "AsyncIOScheduler", _Keep)
    asyncio.run(_start(sched))
    return made[-1].all_jobs


def test_both_slots_are_registered_and_the_1545_one_is_untouched(monkeypatch):
    jobs = _registered_jobs(monkeypatch)
    regular, early = jobs["partial_exit_scan"], jobs["partial_exit_scan_early_close"]
    assert regular.misfire_grace_time == 600 and early.misfire_grace_time == 600
    midnight = _at(HALF_DAYS[1], 0, 0)                      # Thu 2026-12-24
    assert regular.trigger.get_next_fire_time(None, midnight) == _at(HALF_DAYS[1], 15, 45)
    # 12:45 + the 600 s grace = 12:55, still before the 13:00 close
    assert early.trigger.get_next_fire_time(None, midnight) == _at(HALF_DAYS[1], 12, 45)
    saturday = _at((2026, 12, 26), 0, 0)                    # mon-fri only: next fire is Monday
    assert regular.trigger.get_next_fire_time(None, saturday) == _at((2026, 12, 28), 15, 45)
    assert early.trigger.get_next_fire_time(None, saturday) == _at((2026, 12, 28), 12, 45)


def test_the_half_day_slot_is_execution_owned():
    """It touches the broker — it must live where the Alpaca credentials are."""
    assert "partial_exit_scan_early_close" in sched.EXECUTION_OWNED_JOB_IDS
    assert "partial_exit_scan" in sched.EXECUTION_OWNED_JOB_IDS
