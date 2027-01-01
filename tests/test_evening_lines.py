"""One evening message (docs/design/alert_noise_2027-01-01.md row 2).

Theme state changes and a flagged hierarchy check ride the 18:00 ET brief; they are their own message
only when no brief carries them. These tests run the real jobs and senders. Only the database and the
Telegram call are replaced, and the clock is set.
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

import agents.market_intelligence.briefing as briefing
import agents.market_intelligence.db as db
import agents.market_intelligence.evening_lines as evening_lines
import agents.market_intelligence.scheduler as sched
import agents.market_intelligence.state_alerts as state_alerts
import agents.market_intelligence.trading_calendar as trading_calendar

ET = ZoneInfo("America/New_York")
DAY = date(2027, 1, 5)          # a Tuesday session
CHANGE = "*Themes*\nQuantum moved up to Accelerating"


class World:
    def __init__(self):
        self.now = datetime(2027, 1, 5, 17, 20, tzinfo=ET)
        self.open_day = True
        self.telegram_up = True
        self.log_ok = True
        self.messages: list[str] = []       # what reached him
        self.keyboards: list = []
        self.audit: list[dict] = []
        self.pages: list[str] = []

    def rows(self, event):
        return [r for r in self.audit if r["event_type"] == event]

    def holding(self, text):
        return [m for m in self.messages if text in m]


@pytest.fixture
def world(monkeypatch):
    w = World()

    async def send(text, chat_id=None, *a, **k):
        if w.telegram_up:
            w.messages.append(text)
            w.keyboards.append(k.get("reply_markup"))
        return w.telegram_up

    async def log(event, summary="", detail=""):
        if w.log_ok:
            w.audit.append({"event_type": event, "summary": summary, "detail": detail, "created_at": w.now})
        return w.log_ok

    async def read(limit=30, event_type=None, since_hours=48, event_type_like=None):
        rows = [r for r in w.rows(event_type) if r["created_at"] >= w.now - timedelta(hours=since_hours)]
        return rows[::-1][:limit]

    async def page(job_id, exc, consequence=""):
        w.pages.append(f"{job_id}: {exc} {consequence}")
        return True

    monkeypatch.setattr(briefing, "send_telegram_message", send)
    monkeypatch.setattr(db, "log_audit_event", log)
    monkeypatch.setattr(db, "get_audit_log", read)
    monkeypatch.setattr("core.job_audit.record_job_failure", page)
    monkeypatch.setattr(evening_lines, "_now", lambda: w.now)
    monkeypatch.setattr(evening_lines, "et_today", lambda: w.now.date())
    monkeypatch.setattr(evening_lines, "_sent_here", set())
    status = lambda d: SimpleNamespace(is_trading_day=w.open_day, reason="holiday")
    monkeypatch.setattr(trading_calendar, "get_market_status", status)
    monkeypatch.setattr(sched, "get_market_status", status)
    monkeypatch.setattr(sched, "log_job_run", AsyncMock())
    monkeypatch.setattr(sched, "notify_job_failure",
                        AsyncMock(side_effect=lambda job, err, *a: w.pages.append(f"{job}: {err}")))
    _wire_brief(monkeypatch, w)
    # the pull's theme step, with a fixed change to report
    monkeypatch.setattr(sched, "detect_state_changes", AsyncMock(return_value=([{"t": 1}], [], [])))
    monkeypatch.setattr(state_alerts, "format_state_alerts", lambda *a, **k: (CHANGE, {}))
    return w


def _wire_brief(monkeypatch, w):
    """Everything `send_evening_briefing` gathers, empty; the compose, the send and the rest are real."""
    for name in ("get_rs_leaders", "get_today_themes", "get_rs_velocity", "get_ma_pullbacks", "get_rs_turners",
                 "get_rs_recovery", "get_prior_theme_scores", "get_quality_warnings"):
        monkeypatch.setattr(briefing, name, AsyncMock(return_value=[]))
    monkeypatch.setattr(briefing, "get_rs_leaders", AsyncMock(return_value=[{"ticker": "AAA"}]))
    for name in ("get_latest_regime", "get_crypto_vs_market_pulse", "get_fundamental_flags"):
        monkeypatch.setattr(briefing, name, AsyncMock(return_value={}))
    monkeypatch.setattr(briefing, "annotate_acting_bar", AsyncMock(side_effect=lambda r: r))
    monkeypatch.setattr(briefing, "_et_today", lambda: w.now.date())
    monkeypatch.setattr(briefing, "_compose_delta_brief", AsyncMock(return_value="THE BRIEF"))
    monkeypatch.setattr(briefing, "log_audit_event", AsyncMock())
    for name in ("get_active_cooldowns", "get_undercut_rallies", "get_ep_outcomes"):
        monkeypatch.setattr(db, name, AsyncMock(return_value=[]))
    monkeypatch.setattr(db, "get_ticker_overrides", AsyncMock(return_value={}))
    monkeypatch.setattr("agents.market_intelligence.strength_map.compute_strength_map", AsyncMock(return_value=None))
    monkeypatch.setattr("agents.market_intelligence.health_checks.get_theme_hierarchy_evening_line",
                        AsyncMock(return_value=None))
    w.x_post = AsyncMock(return_value=True)
    w.mosaic_to_telegram = AsyncMock(return_value=True)
    monkeypatch.setattr("agents.market_intelligence.charts.build_chart_mosaic",
                        AsyncMock(return_value=(b"png", "url")))
    monkeypatch.setattr("agents.market_intelligence.charts.send_chart_mosaic", w.mosaic_to_telegram)
    monkeypatch.setattr("agents.market_intelligence.twitter.post_to_twitter", w.x_post)


async def pull_theme_step():
    await sched._state_alerts_step(DAY, [], [])


def at(w, hour, minute=0, day=DAY):
    w.now = datetime(day.year, day.month, day.day, hour, minute, tzinfo=ET)


# ── the brief carries the theme changes ──────────────────────────────────────

@pytest.mark.asyncio
async def test_theme_changes_ready_before_the_brief_go_inside_it(world):
    await pull_theme_step()
    assert world.messages == []                                  # no message of its own
    at(world, 18)
    await sched._evening_briefing_job()
    assert len(world.messages) == 1
    assert world.messages[0].startswith("THE BRIEF") and CHANGE in world.messages[0]
    assert len(world.rows("evening_lines_delivered")) == 1
    at(world, 18, 5)
    await evening_lines.send_leftovers()
    at(world, 9, day=date(2027, 1, 6))
    await evening_lines.send_leftovers()
    assert len(world.holding(CHANGE)) == 1                       # told once
    assert world.pages == []


@pytest.mark.asyncio
async def test_a_pull_that_ends_after_the_brief_sends_on_its_own(world):
    at(world, 18)
    await sched._evening_briefing_job()
    at(world, 19, 10)
    await pull_theme_step()
    assert world.messages == ["THE BRIEF", CHANGE]


@pytest.mark.asyncio
async def test_a_line_stored_while_the_brief_is_being_composed_is_not_lost(world, monkeypatch):
    at(world, 17, 59)

    async def compose(**k):
        await pull_theme_step()
        at(world, 18, 1)
        return "THE BRIEF"
    monkeypatch.setattr(briefing, "_compose_delta_brief", compose)
    await sched._evening_briefing_job()
    assert len(world.holding(CHANGE)) == 1


@pytest.mark.asyncio
async def test_a_closed_day_sends_at_once(world):
    world.open_day = False
    await pull_theme_step()
    assert world.messages == [CHANGE]


@pytest.mark.asyncio
async def test_a_brief_that_raises_still_gets_the_stored_changes_out(world, monkeypatch):
    await pull_theme_step()
    monkeypatch.setattr(briefing, "get_rs_leaders", AsyncMock(side_effect=RuntimeError("no scores")))
    at(world, 18)
    await sched._evening_briefing_job()
    assert world.messages == [CHANGE]
    assert any("no scores" in p for p in world.pages)            # the brief's own page, as before


@pytest.mark.asyncio
async def test_a_failed_send_is_not_told_and_goes_out_later(world):
    await pull_theme_step()
    at(world, 18)
    world.telegram_up = False
    await sched._evening_briefing_job()
    assert world.rows("evening_lines_delivered") == []
    assert any("did NOT reach you" in p for p in world.pages)
    world.telegram_up = True
    at(world, 9, day=date(2027, 1, 6))
    await evening_lines.send_leftovers()
    assert world.messages == [f"(from 2027-01-05)\n{CHANGE}"]
    await evening_lines.send_leftovers()
    assert len(world.messages) == 1


@pytest.mark.asyncio
async def test_only_the_line_that_failed_stays_undelivered(world, monkeypatch):
    for text in ("first", "second"):
        await evening_lines.hand_over(text)
    monkeypatch.setattr(briefing, "send_telegram_message", AsyncMock(side_effect=lambda t, *a, **k: t != "first"))
    at(world, 18, 5)
    assert await evening_lines.send_leftovers() == 1
    assert [line.text for line in await evening_lines.undelivered()] == ["first"]


@pytest.mark.asyncio
async def test_a_line_that_cannot_be_stored_is_sent_directly(world):
    world.log_ok = False
    await pull_theme_step()
    assert world.messages == [CHANGE]


@pytest.mark.asyncio
async def test_a_line_neither_stored_nor_sent_pages(world):
    world.log_ok = world.telegram_up = False
    await pull_theme_step()
    (page,) = world.pages
    assert "neither stored nor sent" in page and "will not be retried" in page and "Quantum" in page


@pytest.mark.asyncio
async def test_a_page_for_a_line_that_is_retried_does_not_silence_the_page_for_a_lost_one(world, monkeypatch):
    """Through the real pager, which pages one job id once an hour."""
    import importlib.util
    import core.job_audit as live
    spec = importlib.util.spec_from_file_location("job_audit_real", live.__file__)
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)
    monkeypatch.setattr("core.job_audit.record_job_failure", real.record_job_failure)
    paged = []
    monkeypatch.setattr(real, "notify_job_failure",
                        AsyncMock(side_effect=lambda job, *a, **k: paged.append(job)))
    await evening_lines.hand_over("stored")
    world.telegram_up = False
    at(world, 18, 5)
    await evening_lines.send_leftovers()
    world.log_ok = False
    await evening_lines.hand_over("lost")
    assert len(paged) == 2 and len(set(paged)) == 2


@pytest.mark.asyncio
async def test_an_unreadable_store_pages_and_the_brief_still_goes(world, monkeypatch):
    await pull_theme_step()
    monkeypatch.setattr(db, "get_audit_log", AsyncMock(side_effect=RuntimeError("db down")))
    at(world, 18)
    await sched._evening_briefing_job()
    assert world.messages == ["THE BRIEF"]
    assert any("db down" in p for p in world.pages)


@pytest.mark.asyncio
async def test_a_delivered_mark_that_does_not_land_is_not_repeated_by_this_process(world):
    await pull_theme_step()
    at(world, 18)
    world.log_ok = False
    await sched._evening_briefing_job()
    assert len(world.holding(CHANGE)) == 1


@pytest.mark.asyncio
async def test_looking_at_the_brief_marks_nothing(world):
    await pull_theme_step()
    text = await briefing.send_evening_briefing(dry_run=True)
    assert CHANGE in text
    assert world.messages == [] and world.rows("evening_lines_delivered") == []


@pytest.mark.asyncio
async def test_a_withheld_recovery_run_marks_nothing_as_told(world, monkeypatch):
    """A recovery re-run's Telegrams are withheld but report success: that is not 'told'."""
    await pull_theme_step()
    monkeypatch.setattr(evening_lines, "recovery_pin", lambda: object())
    monkeypatch.delenv("APOLLO_RECOVERY_SEND_LATE", raising=False)
    at(world, 18)
    await sched._evening_briefing_job()
    assert world.messages == ["THE BRIEF"]                       # (withheld) brief without the lines
    assert world.rows("evening_lines_delivered") == []
    monkeypatch.setattr(evening_lines, "recovery_pin", lambda: None)
    await evening_lines.send_leftovers()
    assert world.messages[-1] == CHANGE


@pytest.mark.asyncio
async def test_a_pull_re_run_the_same_day_does_not_repeat_the_line(world):
    await pull_theme_step()
    await pull_theme_step()
    at(world, 18)
    await sched._evening_briefing_job()
    assert world.messages[0].count(CHANGE) == 1


# ── long messages, through the real sender ───────────────────────────────────

@pytest.mark.asyncio
async def test_a_brief_over_the_limit_arrives_whole_in_several_parts(monkeypatch):
    from shared.telegram_format import chunk_html, md_to_html
    lines = [evening_lines.Line("2027-01-05 a", "*Themes*\n```\n" + "\n".join(
        f"theme number {i:03d} moved up" for i in range(200)) + "\n```")]
    monkeypatch.setattr(evening_lines, "et_today", lambda: DAY)
    parts = chunk_html(md_to_html(evening_lines.add_to_brief("x" * 3000, None, lines)))
    assert len(parts) > 1
    joined = "".join(parts)
    for i in range(200):
        assert f"theme number {i:03d} moved up" in joined
    for part in parts:
        assert len(part) <= 4096 and part.count("<pre>") == part.count("</pre>")


def test_the_hierarchy_flag_is_not_printed_twice(monkeypatch):
    monkeypatch.setattr(evening_lines, "et_today", lambda: DAY)
    from agents.market_intelligence import health_checks as hc
    metrics = {"n_live": 100, "n_child": 10, "n_root": 88, "n_catch_all_kind": 2, "lost_link_7d": 6,
               "top_e_code": None, "top_pct": None}
    flags = [{"kind": "lost_link", "n": 6, "window_days": 60, "alert_n": 3}]
    worded = hc._format_hierarchy_flag(flags[0])
    nightly = f"🌳 Theme hierarchy: {hc._hier_format_summary(metrics, flags)}"
    flag = evening_lines.Line("2027-01-05 a", f"{evening_lines.HIERARCHY_FLAG_TITLE}\n```\n{worded}\n```")
    assert nightly.count(worded) == 1                            # the real nightly line names it
    both = evening_lines.add_to_brief("B", nightly, [flag])
    assert both.count(worded) == 1 and "FLAGGED" not in both
    assert evening_lines.add_to_brief("B", nightly, []).count(worded) == 1


# ── mosaic ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_the_chart_mosaic_goes_to_x_only(world):
    at(world, 18)
    await sched._evening_briefing_job()
    world.mosaic_to_telegram.assert_not_called()
    assert world.x_post.call_args.kwargs["mosaic_bytes"] == b"png"


# ── theme synthesis: only a new or changed group ─────────────────────────────

def _synthesis(monkeypatch, groups):
    """Drive the real `run_theme_synthesis` with the model proposing `groups`."""
    import agents.market_intelligence.collector as collector
    import agents.market_intelligence.theme_engine as te
    import agents.market_intelligence.theme_synthesis as ts
    monkeypatch.setattr(collector, "et_today", lambda: DAY)
    monkeypatch.setattr(collector, "last_trading_day", lambda: DAY)
    monkeypatch.setattr(db, "get_rs_velocity", AsyncMock(
        return_value=[{"ticker": f"T{i}", "rs_composite": 95.0} for i in range(12)]))
    monkeypatch.setattr(db, "get_rs_turners", AsyncMock(return_value=[]))
    monkeypatch.setattr(db, "get_descriptions_batch", AsyncMock(return_value={}))
    monkeypatch.setattr(db, "get_active_themes", AsyncMock(return_value=[]))
    monkeypatch.setattr(db, "persist_synthesis_theme_candidates", AsyncMock(return_value=1))
    cohorts = [{"name": n, "tickers": t, "confidence": "high", "thesis": "a coherent thesis"} for n, t in groups]
    block = SimpleNamespace(type="tool_use", name="propose_emerging_cohorts", input={"cohorts": cohorts})
    resp = SimpleNamespace(stop_reason="tool_use", content=[block], model="m",
                           usage=SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0,
                                                 cache_creation_input_tokens=0))
    client = SimpleNamespace(messages=SimpleNamespace(create=AsyncMock(return_value=resp)))
    monkeypatch.setattr(te, "_get_anthropic_client", lambda: client)
    monkeypatch.setattr(ts, "datetime", SimpleNamespace(now=lambda tz: evening_lines._now()))
    return ts.run_theme_synthesis


@pytest.mark.asyncio
async def test_a_group_already_sent_is_not_sent_again(world, monkeypatch):
    for day, name in ((5, "Cloud software"), (6, "Cloud software"), (7, "SaaS names")):   # renamed nightly
        at(world, 18, 5, day=date(2027, 1, day))
        await _synthesis(monkeypatch, [(name, ["T1", "T2", "T3"])])()
    assert len(world.messages) == 1
    assert len(world.rows("theme_synthesis_run")) == 3           # the nightly row is always written


@pytest.mark.asyncio
async def test_a_group_with_a_new_member_is_sent_and_the_unchanged_one_is_left_out(world, monkeypatch):
    await _synthesis(monkeypatch, [("Cloud", ["T1", "T2", "T3"]), ("Rails", ["T4", "T5", "T6"])])()
    await _synthesis(monkeypatch, [("Cloud", ["T1", "T2", "T3", "T7"]), ("Rails", ["T4", "T5", "T6"])])()
    assert len(world.messages) == 2
    assert "Cloud" in world.messages[1] and "Rails" not in world.messages[1]
    assert len(world.keyboards[1]["inline_keyboard"]) == 1


@pytest.mark.asyncio
async def test_a_renamed_group_comes_back_before_its_old_button_dies(world, monkeypatch):
    await _synthesis(monkeypatch, [("Cloud software", ["T1", "T2", "T3"])])()
    at(world, 18, 5, day=date(2027, 1, 12))
    await _synthesis(monkeypatch, [("SaaS names", ["T1", "T2", "T3"])])()
    await _synthesis(monkeypatch, [("Cloud software", ["T1", "T2", "T3"])])()
    assert len(world.messages) == 2


@pytest.mark.asyncio
async def test_a_failed_synthesis_send_pages_and_is_sent_next_time(world, monkeypatch):
    world.telegram_up = False
    await _synthesis(monkeypatch, [("Cloud", ["T1", "T2", "T3"])])()
    assert any("theme_synthesis" in p for p in world.pages)
    world.telegram_up = True
    await _synthesis(monkeypatch, [("Cloud", ["T1", "T2", "T3"])])()
    assert len(world.messages) == 1


@pytest.mark.asyncio
async def test_an_unreadable_history_sends_every_group(world, monkeypatch):
    await _synthesis(monkeypatch, [("Cloud", ["T1", "T2", "T3"])])()
    monkeypatch.setattr(db, "get_audit_log", AsyncMock(side_effect=RuntimeError("db down")))
    await _synthesis(monkeypatch, [("Cloud", ["T1", "T2", "T3"])])()
    assert len(world.messages) == 2


@pytest.mark.asyncio
async def test_the_0900_and_1805_jobs_deliver_what_is_left(world, monkeypatch):
    monkeypatch.setattr(sched, "_ep_scan_job", AsyncMock())
    monkeypatch.setattr(sched, "send_morning_briefing", AsyncMock())
    for name in ("run_health_heartbeat", "run_evening_verify_heartbeat"):
        monkeypatch.setattr(f"agents.market_intelligence.health_checks.{name}", AsyncMock(return_value={}))
    await evening_lines.hand_over("one")
    at(world, 18, 5)
    monkeypatch.setattr("agents.market_intelligence.theme_synthesis.run_theme_synthesis", AsyncMock(
        return_value={"n_candidates": 0, "n_kept": 0, "n_proposed": 0, "dropped": []}))
    await sched._theme_synthesis_job()
    assert world.messages == ["one"]
    at(world, 17)
    await evening_lines.hand_over("two")
    at(world, 9, day=date(2027, 1, 6))
    await sched._morning_briefing_job()
    assert world.messages[1:] == ["(from 2027-01-05)\ntwo"]
