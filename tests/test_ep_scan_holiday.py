"""The EP scan stands down on a day the NYSE is closed (bug fix, 2026-12-27).

On Fri 2026-12-25 `_ep_scan_job` scanned the previous session's stale snapshot and wrote a live
`mi_ep_alerts` row for RPD (tier none). The cooldown in `run_ep_scan` reads every live row of the
last 60 days, any tier, so a holiday row blocks a real alert for 60 days. No criterion changes: a
session day, half days included, runs exactly as before.

The calendar is NOT mocked (except to break it, in the fail-open test) - `get_market_status` is
rule-based and offline, so these dates are the real NYSE answer. Only "what day is it" is pinned.
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi import FastAPI

from agents.market_intelligence import agent as agent_mod
from agents.market_intelligence import collector, execution_client
from agents.market_intelligence import scheduler as sched
from agents.market_intelligence import trading_calendar
from tests.conftest import make_mock_pool

CLOSED = [date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 18), date(2026, 12, 26), date(2026, 12, 27)]
OPEN = [date(2026, 12, 23), date(2026, 12, 24)]  # a full session and a half day
_HIGH = {"ticker": "RPD", "score_tier": "HIGH", "gap_pct": 12.0, "ep_score": 90.0}


def _wire_job(monkeypatch, today: date) -> dict:
    """Every collaborator `_ep_scan_job` can reach, replaced by a recorder."""
    monkeypatch.setattr(collector, "et_today", lambda: today)
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=[])
    m = {
        "get_pool": AsyncMock(return_value=pool),
        "run_ep_scan": AsyncMock(return_value=[dict(_HIGH)]),
        "send_ep_alert": AsyncMock(),
        "send_telegram_message": AsyncMock(),
        "log_audit_event": AsyncMock(),
    }
    for name, mock in m.items():
        monkeypatch.setattr(sched, name, mock)
    for name in ("subscribe_orb_candidate", "trigger_orb_entry", "record_skipped_trade"):
        m[name] = AsyncMock()
        monkeypatch.setattr(execution_client, name, m[name])
    monkeypatch.setattr(
        "agents.market_intelligence.constants.resolve_strategy_mode_nonfatal",
        AsyncMock(return_value="paper"))
    return m


@pytest.mark.parametrize("today", CLOSED, ids=str)
@pytest.mark.asyncio
async def test_the_scan_stands_down_on_a_closed_day(monkeypatch, caplog, today):
    m = _wire_job(monkeypatch, today)
    caplog.set_level("INFO", logger=sched.logger.name)

    assert await sched._ep_scan_job() is None          # None: audit_wrap records no rows_written

    touched = [name for name, mock in m.items() if mock.await_count]
    assert touched == [], f"{today} is closed, yet the scan reached {touched}"
    lines = [r.getMessage() for r in caplog.records if r.name == sched.logger.name]
    assert len(lines) == 1 and lines[0].startswith(f"EP scan: skipping - {today}"), lines


@pytest.mark.parametrize("today", OPEN, ids=str)
@pytest.mark.asyncio
async def test_a_session_day_and_a_half_day_scan_once_and_alert_as_before(monkeypatch, today):
    m = _wire_job(monkeypatch, today)

    await sched._ep_scan_job()

    m["run_ep_scan"].assert_awaited_once_with()
    # the alert carries an ORB-window note when this test runs after 9:45 ET (real clock)
    assert m["send_ep_alert"].await_count == 1 and m["send_ep_alert"].await_args.args == (_HIGH,)


@pytest.mark.parametrize("today, sends", [(d, 0) for d in CLOSED] + [(d, 1) for d in OPEN], ids=str)
@pytest.mark.asyncio
async def test_the_morning_brief_is_sent_on_session_days_only(monkeypatch, today, sends):
    """Operator 2027-01-01: "Market closed should skip brief". The run is still recorded (no
    job_no_show page at 9:30) and both heartbeats it hosts still run."""
    m = _wire_job(monkeypatch, today)
    send, log = AsyncMock(), AsyncMock()
    monkeypatch.setattr(sched, "send_morning_briefing", send)
    monkeypatch.setattr(sched.evening_lines, "send_leftovers", AsyncMock())   # reads the database and can page
    monkeypatch.setattr(sched, "log_job_run", log)
    ok = AsyncMock(return_value={"status": "ok"})

    with patch("agents.market_intelligence.health_checks.run_health_heartbeat", new=ok), \
         patch("agents.market_intelligence.health_checks.run_evening_verify_heartbeat", new=ok):
        await sched._morning_briefing_job()

    assert send.await_count == sends
    log.assert_awaited_once_with(sched.JOB_MORNING_BRIEFING)
    assert ok.await_count == 2
    assert m["run_ep_scan"].await_count == sends


@pytest.mark.parametrize("today, sends", [(d, 0) for d in CLOSED] + [(d, 1) for d in OPEN], ids=str)
@pytest.mark.asyncio
async def test_the_evening_brief_is_sent_on_session_days_only(monkeypatch, today, sends):
    monkeypatch.setattr(collector, "et_today", lambda: today)
    send, log = AsyncMock(), AsyncMock()
    monkeypatch.setattr(sched, "send_evening_briefing", send)
    monkeypatch.setattr(sched.evening_lines, "send_leftovers", AsyncMock())   # reads the database and can page
    monkeypatch.setattr(sched, "log_job_run", log)

    await sched._evening_briefing_job()

    assert send.await_count == sends
    log.assert_awaited_once_with(sched.JOB_EVENING_BRIEFING)


async def _post_ep_scan(monkeypatch, today: date):
    """Call the real `POST /ep/scan` endpoint as the agent registers it."""
    monkeypatch.setattr(agent_mod, "et_today", lambda: today)
    scan = AsyncMock(return_value=[dict(_HIGH)])
    monkeypatch.setattr(agent_mod, "run_ep_scan", scan)
    host = SimpleNamespace(app=FastAPI())
    agent_mod.MarketIntelligenceAgent._register_extra_routes(host)
    (route,) = [r for r in host.app.routes if getattr(r, "path", "") == "/ep/scan"]
    return await route.endpoint("secret"), scan


@pytest.mark.parametrize("today", CLOSED, ids=str)
@pytest.mark.asyncio
async def test_the_manual_route_does_not_scan_on_a_closed_day(monkeypatch, today):
    body, scan = await _post_ep_scan(monkeypatch, today)

    scan.assert_not_awaited()
    assert body["ep_count"] == 0 and body["results"] == []
    assert body["skipped"].startswith(str(today))


@pytest.mark.parametrize("today", OPEN, ids=str)
@pytest.mark.asyncio
async def test_the_manual_route_answers_as_before_on_a_session_day(monkeypatch, today):
    body, scan = await _post_ep_scan(monkeypatch, today)

    scan.assert_awaited_once_with()
    assert body == {"ep_count": 1, "results": [_HIGH]}


@pytest.mark.asyncio
async def test_a_broken_calendar_never_skips_a_session(monkeypatch):
    """Fail OPEN: if the calendar library raises, both paths scan as if it were a trading day."""
    broken = Mock(side_effect=RuntimeError("calendar down"))
    monkeypatch.setattr(trading_calendar, "_get_nyse_calendar", broken)
    today = date(2026, 12, 23)

    m = _wire_job(monkeypatch, today)
    await sched._ep_scan_job()
    assert broken.called, "the job never consulted the calendar, so this proves nothing"
    m["run_ep_scan"].assert_awaited_once_with()
    assert m["send_ep_alert"].await_count == 1 and m["send_ep_alert"].await_args.args == (_HIGH,)

    broken.reset_mock()
    body, scan = await _post_ep_scan(monkeypatch, today)
    assert broken.called, "the route never consulted the calendar, so this proves nothing"
    scan.assert_awaited_once_with()
    assert body == {"ep_count": 1, "results": [_HIGH]}
