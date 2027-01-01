"""Alert noise, card C (docs/design/alert_noise_2027-01-01.md rows 4-7): fewer, higher-signal
Telegram messages. Messaging only - every test here is about what is SENT or RECORDED.

Row 4: the coiled-setup list and the parabolic scan list new or changed names only.
Row 5: the 10:10 ET digest reads every downgrade event and failed extractions; per-ticker pings
       stop except for a name he called a real EP; "window closed" rides inside the HIGH alert.
Row 6: closed days - Friday watchlist, parabolic, source-quality drift stand down with a record;
       the monthly sweep runs on the first session of the month.
Row 7: routine notices are dropped, their rows kept; the boot ping becomes a restart-loop page.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from agents.market_intelligence import briefing, db, ep_detector
from agents.market_intelligence import flag_detector as fd
from agents.market_intelligence import parabolic_detector as pdx
from agents.market_intelligence import parabolic_digest as pdg
from agents.market_intelligence import scheduler as sched
from tests.conftest import make_mock_pool

D1, D2, D3 = date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9)


# ── a tiny stand-in for the audit log: what the "told" read gets back ─────────
class _Log:
    def __init__(self):
        self.rows: list[tuple[str, str, str]] = []
        self.sent: list[str] = []
        self.deliver = True
        self.read_fails = False

    async def audit(self, event_type, summary, detail="", *, conn=None, **kw):
        self.rows.append((event_type, summary, detail))
        return True

    async def _deliver(self, text, *a, **k):
        self.sent.append(text)
        return self.deliver

    @property
    def send(self):
        return briefing._noted(self._deliver)     # as the real sender is wrapped

    async def fetchrow(self, sql, *args):
        if self.read_fails:
            raise RuntimeError("db down")
        sent_ev, pruned_ev = args[0], args[1]
        for ev, summary, detail in reversed(self.rows):
            if (ev == sent_ev and summary.endswith("(sent)")) or ev == pruned_ev:
                return {"detail": detail}
        return None


@pytest.fixture
def log(monkeypatch):
    lg = _Log()
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=[])
    conn.fetchrow = AsyncMock(side_effect=lg.fetchrow)
    monkeypatch.setattr(briefing, "send_telegram_message", lg.send)
    monkeypatch.setattr(db, "log_audit_event", lg.audit)
    monkeypatch.setattr(db, "get_pool", AsyncMock(return_value=pool))
    lg.paged = AsyncMock()
    monkeypatch.setattr("core.notifications.notify_job_failure", lg.paged)
    return lg


# ── row 4: coiled list ────────────────────────────────────────────────────────
def _flag(ticker, stage="COILED"):
    return {"ticker": ticker, "stage": stage, "runup_pct": 1.3, "pivot_high_price": 49.76,
            "range_contraction_ratio": 0.5, "vol_contraction_ratio": 0.5, "base_age": 10,
            "breakout_close": 51.0, "base_high": 50.0, "breakout_volume_ratio": 2.1}


def _board(*rows):
    out: dict = {}
    for r in rows:
        out.setdefault(r["stage"], []).append(r)
    return out


async def _flags(names, day, stage="COILED"):
    ymap = {n: stage for n in names}       # yesterday = same stage, so no NEW TODAY transition
    await fd.send_flag_digest(_board(*[_flag(n, stage) for n in names]), day, yesterday_map=ymap)


@pytest.mark.asyncio
async def test_an_unchanged_coiled_list_is_not_sent_again(log):
    await _flags(["AAA", "BBB"], D1)
    await _flags(["AAA", "BBB"], D2)
    assert len(log.sent) == 1


@pytest.mark.asyncio
async def test_only_the_new_coiled_name_is_listed(log):
    await _flags(["AAA"], D1)
    await _flags(["AAA", "NEWC"], D2)
    assert len(log.sent) == 2
    assert "NEWC" in log.sent[1] and "<code>AAA</code>" not in log.sent[1]


@pytest.mark.asyncio
async def test_a_failed_send_does_not_mark_the_names_as_told(log):
    log.deliver = False
    await _flags(["AAA"], D1)
    log.deliver = True
    await _flags(["AAA"], D2)
    assert len(log.sent) == 2 and "AAA" in log.sent[1]


@pytest.mark.asyncio
async def test_a_name_that_left_on_a_quiet_night_is_listed_when_it_returns(log):
    await _flags(["AAA", "BBB"], D1)
    await _flags(["BBB"], D2)              # AAA gone, nothing new: no message
    await _flags(["AAA", "BBB"], D3)
    assert len(log.sent) == 2 and "AAA" in log.sent[1]


@pytest.mark.asyncio
async def test_an_unchanged_triggered_name_is_not_repeated(log):
    await _flags(["TRG"], D1, "TRIGGERED")
    await _flags(["TRG"], D2, "TRIGGERED")
    assert len(log.sent) == 1


@pytest.mark.asyncio
async def test_an_unreadable_told_list_sends_everything(log):
    await _flags(["AAA"], D1)
    log.read_fails = True
    await _flags(["AAA"], D2)
    assert len(log.sent) == 2 and "AAA" in log.sent[1]


# ── row 4: parabolic scan ─────────────────────────────────────────────────────
def _para(ticker, stage):
    return {"ticker": ticker, "stage": stage, "prior_move_pct": 2.0, "ext_vs_sma50": 2.0,
            "cap_tier": "small", "score": 3}


@pytest.mark.asyncio
async def test_an_unchanged_parabolic_list_is_not_sent_again(log):
    board = {"anticipation": [_para("PARA", "anticipation")]}
    await pdg.send_new_parabolic_names(board)
    await pdg.send_new_parabolic_names(board)
    assert len(log.sent) == 1


@pytest.mark.asyncio
async def test_a_parabolic_name_moving_to_climax_is_news(log):
    await pdg.send_new_parabolic_names({"anticipation": [_para("PARA", "anticipation")]})
    await pdg.send_new_parabolic_names({"climax": [_para("PARA", "climax")]})
    assert len(log.sent) == 2 and "CLIMAX" in log.sent[1] and "PARA" in log.sent[1]


@pytest.mark.parametrize("shadow", [None, {"armed": [{"ticker": "SHAD"}]}])
@pytest.mark.asyncio
async def test_a_failed_parabolic_scan_does_not_forget_what_was_listed(log, monkeypatch, shadow):
    """The job passes `{}` when the scan raised. That is not "every name left"."""
    monkeypatch.setattr(pdx, "_fmt_shadow_lines", lambda s: ["short shadow: 1 armed"] if s else [])
    board = {"anticipation": [_para("PARA", "anticipation")]}
    await pdg.send_new_parabolic_names(board)
    await pdg.send_new_parabolic_names({}, shadow=shadow)
    before = len(log.sent)
    await pdg.send_new_parabolic_names(board)
    assert len(log.sent) == before


@pytest.mark.asyncio
async def test_a_filtered_name_alone_does_not_claim_there_are_no_setups(log):
    ex = {"ticker": "OGN", "stage": "climax", "excluded_source": "news_check", "excluded_reason": "buyout"}
    setup = _para("PARA", "anticipation")
    await pdg.send_new_parabolic_names({"anticipation": [setup]})
    await pdg.send_new_parabolic_names({"anticipation": [setup], "excluded": [ex]})
    assert "OGN" in log.sent[1] and "No parabolic-short setups" not in log.sent[1]


@pytest.mark.parametrize("which", ["flags", "parabolic"])
@pytest.mark.asyncio
async def test_a_list_withheld_by_a_missed_job_rerun_is_listed_the_next_night(log, which):
    """The re-run's sends are held but report success: he was not told, so the name stays new."""
    from shared.dates import pinned_recovery
    async def _once(day):
        if which == "flags":
            await _flags(["HELD"], day)
        else:
            await pdg.send_new_parabolic_names({"anticipation": [_para("HELD", "anticipation")]})
    with pinned_recovery("flag_continuation_scan", datetime(2026, 12, 7, 17, 25, tzinfo=timezone.utc)):
        await _once(D1)
    await _once(D2)
    assert len(log.sent) == 2 and "HELD" in log.sent[1]
    assert log.paged.await_count == 0            # the recovery summary already names what it withheld


@pytest.mark.asyncio
async def test_the_real_sender_reports_each_delivery_to_the_caller_that_asked(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with briefing.noting_deliveries() as seen:
        assert await briefing.send_telegram_message("x", 1) is False
    assert seen == [False]
    await briefing.send_telegram_message("x", 1)
    assert seen == [False]                       # nothing is collected outside the block


@pytest.mark.parametrize("which", ["flags", "parabolic"])
@pytest.mark.parametrize("delivered", [True, False])
@pytest.mark.asyncio
async def test_a_list_that_cannot_be_sent_pages(log, which, delivered):
    log.deliver = delivered
    if which == "flags":
        await _flags(["AAA"], D1)
    else:
        await pdg.send_new_parabolic_names({"anticipation": [_para("PARA", "anticipation")]})
    assert log.paged.await_count == (0 if delivered else 1)


# ── row 5: the 10:10 digest ───────────────────────────────────────────────────
def _row(event_type, summary, **detail):
    return {"event_type": event_type, "summary": summary,
            "detail": json.dumps(detail) if detail else "", "created_at": None}


async def _run_digest(monkeypatch, rows, *, delivered=True, grades=()):
    pool, conn = make_mock_pool()

    async def _fetch(sql, *args):
        if "mi_ep_scan_log" in sql:
            return [{"ticker": t, "catalyst_quality": q} for t, q in grades]
        if "mi_ep_alerts" in sql or "catalyst_yoy_recovered_live" in sql:
            return []
        wanted = args[1] if isinstance(args[1], list) else [args[1]]
        return [r for r in rows if r["event_type"] in wanted]

    conn.fetch = AsyncMock(side_effect=_fetch)
    sent, paged = [], []

    async def _send(text, *a, **k):
        sent.append(text)
        return delivered

    async def _page(job, err):
        paged.append((job, err))

    monkeypatch.setattr(sched, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(sched, "send_telegram_message", _send)
    monkeypatch.setattr(sched, "notify_job_failure", _page)
    await sched._catalyst_downgrade_digest_job()
    return sent, paged


_PROSE = _row("catalyst_prose_mismatch_downgrade",
              "PRSE: strong → routine (prose marker 'no fresh news' in news_summary)", ticker="PRSE")
_HEDGE = _row("catalyst_pplx_hedge_downgrade", "HDGE strong → routine",
              ticker="HDGE", from_quality="strong", to_quality="routine")
_FAILED = _row("extraction_error", "XFAIL: catalyst extraction failed — boom (rubric gate skipped)")
_KEPT = _row("catalyst_extraction_failed_grade_kept", "XKEPT: extraction FAILED (extraction_call_failed) "
             "— catalyst KEPT at strong", ticker="XKEPT")


@pytest.mark.asyncio
async def test_the_digest_lists_all_three_downgrades_and_failed_extractions(monkeypatch):
    sent, _ = await _run_digest(monkeypatch, [_PROSE, _PROSE, _HEDGE, _FAILED])
    assert len(sent) == 1
    assert "PRSE" in sent[0] and "HDGE" in sent[0] and "XFAIL" in sent[0]
    assert sum("PRSE" in line for line in sent[0].splitlines()) == 1


@pytest.mark.asyncio
async def test_the_digest_says_when_a_prose_downgrade_was_reversed(monkeypatch):
    sent, _ = await _run_digest(monkeypatch, [_PROSE], grades=[("PRSE", "strong")])
    line = next(ln for ln in sent[0].splitlines() if "PRSE" in ln)
    assert "reversed" in line


@pytest.mark.parametrize("acting, noted", [("strong", True), ("routine", False)])
@pytest.mark.asyncio
async def test_the_digest_says_when_a_hedge_downgrade_did_not_stick(monkeypatch, acting, noted):
    sent, _ = await _run_digest(monkeypatch, [_HEDGE], grades=[("HDGE", acting)])
    line = next(ln for ln in sent[0].splitlines() if "HDGE" in ln)
    assert ("the grade is now strong" in line) is noted


@pytest.mark.asyncio
async def test_an_extraction_the_extractor_reported_as_failed_is_listed_once(monkeypatch):
    """The 2026-08-06 outage shape: nothing raised, the grade was kept, only this row was written."""
    both = _row("extraction_error", "XKEPT: catalyst extraction failed — boom")
    sent, _ = await _run_digest(monkeypatch, [both, _KEPT])
    assert sent and sent[0].count("XKEPT") == 1
    sent, _ = await _run_digest(monkeypatch, [_KEPT])
    assert sent and "XKEPT" in sent[0]


@pytest.mark.asyncio
async def test_a_digest_that_cannot_be_sent_pages(monkeypatch):
    rows = [_row("catalyst_earnings_revenue_weak_downgrade",
                 "FOO: strong → routine (earnings catalyst, news_corpus_sparse_no_q_rev)")]
    _, paged = await _run_digest(monkeypatch, rows, delivered=False)
    assert [j for j, _ in paged] == ["catalyst_downgrade_digest"] and "FOO" in paged[0][1]


# ── row 5: per-ticker pings, driven through the real scan ─────────────────────
async def _scan_pings(monkeypatch, *, real_ep: bool, kind: str, audit_fails: bool = False):
    from agents.market_intelligence import catalyst_metrics_extractor as cme
    from agents.market_intelligence import ep_detector
    from tests import test_624_lowcap_lane as h

    labelled = (MagicMock(ticker=h.ADMIT_TICKER),) if real_ep else ()
    monkeypatch.setattr(ep_detector, "OPERATOR_LABELLED_EPS", labelled, raising=False)
    sent = []

    async def _send(text, *a, **k):
        sent.append(text)
        return True

    monkeypatch.setattr(briefing, "send_telegram_message", _send)
    if kind == "prose":
        monkeypatch.setattr(ep_detector, "_PROSE_NEGATIVE_MARKERS", ("landmark",))
    else:
        monkeypatch.setattr(ep_detector, "_claude_text_signals_earnings", lambda *a: True)
        monkeypatch.setattr(cme, "lookup_cached_metrics", AsyncMock(return_value=None))
        monkeypatch.setattr(cme, "extract_earnings_metrics",
                            AsyncMock(side_effect=RuntimeError("extractor down")))
        monkeypatch.setattr(cme, "persist_catalyst_metrics", AsyncMock())
    audits: list = []
    await h._run_scan_once(monkeypatch, lane_mode="untouched", admit=True,
                           cached_quality="strong", audit_sink=audits, audit_fails=audit_fails)
    return sent, [a[0] for a in audits]


@pytest.mark.parametrize("kind, event, words", [
    ("prose", "catalyst_prose_mismatch_downgrade", "Catalyst downgrade"),
    ("extraction", "extraction_error", "extraction failed"),
])
@pytest.mark.parametrize("real_ep", [False, True])
@pytest.mark.asyncio
async def test_a_per_ticker_ping_is_sent_only_for_a_real_ep(monkeypatch, kind, event, words, real_ep):
    monkeypatch.setattr(ep_detector, "_past_downgrade_digest", lambda: False)
    sent, events = await _scan_pings(monkeypatch, real_ep=real_ep, kind=kind)
    assert event in events, "the path did not run, so this proves nothing"
    assert any(words in s for s in sent) is real_ep


@pytest.mark.parametrize("kind, words", [("prose", "Catalyst downgrade"), ("extraction", "extraction failed")])
@pytest.mark.asyncio
async def test_a_scan_the_digest_can_no_longer_list_pings_for_any_stock(monkeypatch, kind, words):
    monkeypatch.setattr(ep_detector, "_past_downgrade_digest", lambda: True)
    sent, _ = await _scan_pings(monkeypatch, real_ep=False, kind=kind)
    assert any(words in s for s in sent)


@pytest.mark.parametrize("kind, words", [("prose", "Catalyst downgrade"), ("extraction", "extraction failed")])
@pytest.mark.asyncio
async def test_a_downgrade_whose_record_was_lost_is_pinged(monkeypatch, kind, words):
    """The audit row IS the digest's queue: no row (the write is swallowed and returns False) means the
    10:10 digest cannot list the stock, so it is sent directly."""
    monkeypatch.setattr(ep_detector, "_past_downgrade_digest", lambda: False)
    sent, _ = await _scan_pings(monkeypatch, real_ep=False, kind=kind, audit_fails=True)
    assert any(words in s for s in sent)


@pytest.mark.parametrize("hhmm, past", [((10, 5), False), ((10, 10), True), ((14, 0), True)])
def test_the_digest_slot_is_1010_eastern(monkeypatch, hhmm, past):
    class _At(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 23, *hhmm, tzinfo=tz)
    monkeypatch.setattr(ep_detector, "datetime", _At)
    assert ep_detector._past_downgrade_digest() is past


# ── row 6: the monthly sweep as registered ────────────────────────────────────
def test_the_registered_monthly_sweep_fires_on_monday_the_4th_and_stays_in_the_day(monkeypatch):
    from zoneinfo import ZoneInfo
    from tests.test_ep_scan_0900_duplicate import _registered_jobs
    _, jobs = _registered_jobs(monkeypatch)
    job = jobs["monthly_backward_check_sweep"]
    et = ZoneInfo("America/New_York")
    after_jan_first = job.trigger.get_next_fire_time(None, datetime(2027, 1, 2, tzinfo=et))
    assert after_jan_first == datetime(2027, 1, 4, 18, 0, tzinfo=et)
    assert 18 * 3600 + job.misfire_grace_time < 24 * 3600


# ── row 5: window closed rides inside the HIGH alert ──────────────────────────
class _After(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 23, 10, 15, tzinfo=tz)


async def _late_high(monkeypatch, delivered):
    from tests import test_ep_scan_holiday as h
    m = h._wire_job(monkeypatch, date(2026, 12, 23))
    m["send_ep_alert"] = AsyncMock(return_value=delivered)
    monkeypatch.setattr(sched, "send_ep_alert", m["send_ep_alert"])
    monkeypatch.setattr(sched, "datetime", _After)
    await sched._ep_scan_job()
    return m


@pytest.mark.asyncio
async def test_a_late_high_is_one_message_that_says_no_order(monkeypatch):
    m = await _late_high(monkeypatch, True)
    assert "ORB window closed" in m["send_ep_alert"].await_args.kwargs["order_note"]
    m["send_telegram_message"].assert_not_awaited()
    m["record_skipped_trade"].assert_awaited_once()


@pytest.mark.asyncio
async def test_the_no_order_line_goes_on_its_own_when_the_alert_did_not_send(monkeypatch):
    m = await _late_high(monkeypatch, False)
    m["send_telegram_message"].assert_awaited_once()
    assert "ORB window closed" in m["send_telegram_message"].await_args.args[0]


@pytest.mark.asyncio
async def test_the_high_alert_carries_the_note_and_reports_delivery(monkeypatch):
    sent = []

    async def _send(text, *a, **k):
        sent.append(text)
        return True

    monkeypatch.setattr(briefing, "send_telegram_message", _send)
    monkeypatch.setattr(briefing, "score_scale_notice_once", AsyncMock(return_value=""))
    monkeypatch.setattr(briefing, "log_audit_event", AsyncMock())
    from agents.market_intelligence import twitter
    monkeypatch.setattr(twitter, "post_ep_tweet", AsyncMock())
    ep = {"ticker": "LATE", "score_tier": "HIGH", "gap_pct": 12.0, "ep_score": 90.0,
          "rel_volume": 3.0, "catalyst": "news", "catalyst_quality": "strong"}
    assert await briefing.send_ep_alert(ep, order_note="ORB window closed, no order") is True
    assert "ORB window closed, no order" in sent[0]


# ── row 6: closed days ────────────────────────────────────────────────────────
HOLIDAY, SESSION = date(2027, 1, 1), date(2027, 1, 8)


def _day(monkeypatch, d):
    import shared.dates
    from agents.market_intelligence import collector
    monkeypatch.setattr(shared.dates, "et_today", lambda: d)
    monkeypatch.setattr(collector, "et_today", lambda: d)
    rows = []

    async def _audit(ev, summary, detail="", **kw):
        rows.append((ev, summary))

    monkeypatch.setattr(sched, "log_audit_event", _audit)
    return rows


@pytest.mark.parametrize("today, runs", [(HOLIDAY, 0), (SESSION, 1)])
@pytest.mark.asyncio
async def test_friday_watchlist_stands_down_on_a_closed_day(monkeypatch, today, runs):
    from agents.market_intelligence import friday_watchlist as fw
    rows = _day(monkeypatch, today)
    run = AsyncMock(return_value={"row_count": 0, "delivered": True})
    monkeypatch.setattr(fw, "run_friday_watchlist", run)
    monkeypatch.setattr(sched, "notify_job_success", AsyncMock())
    await sched._friday_watchlist_job()
    assert run.await_count == runs
    assert [e for e, _ in rows] == ([] if runs else ["job_stood_down_closed_day"])


@pytest.mark.parametrize("today, runs", [(HOLIDAY, 0), (SESSION, 1)])
@pytest.mark.asyncio
async def test_parabolic_scan_and_message_stand_down_on_a_closed_day(monkeypatch, today, runs):
    from agents.market_intelligence import parabolic_short_shadow as shadow
    _day(monkeypatch, today)
    scan, digest = AsyncMock(return_value={}), AsyncMock()
    monkeypatch.setattr(pdx, "run_parabolic_scan", scan)
    monkeypatch.setattr(pdx, "send_parabolic_digest", digest)
    monkeypatch.setattr(shadow, "run_parabolic_short_shadow", AsyncMock(return_value={}))
    await sched._parabolic_scan_job()
    assert (scan.await_count, digest.await_count) == (runs, runs)
    assert shadow.run_parabolic_short_shadow.await_count == 1     # its nightly record keeps running


@pytest.mark.parametrize("today, runs", [(HOLIDAY, 0), (SESSION, 1)])
@pytest.mark.asyncio
async def test_source_quality_drift_stands_down_on_a_closed_day(monkeypatch, today, runs):
    from agents.market_intelligence import news_source_quality as nsq
    _day(monkeypatch, today)
    check = AsyncMock(return_value={})
    monkeypatch.setattr(nsq, "run_quality_check", check)
    await sched._news_quality_drift_check_job()
    assert check.await_count == runs


@pytest.mark.parametrize("today, runs", [
    (date(2027, 1, 1), 0),    # holiday
    (date(2027, 1, 4), 1),    # first session of January
    (date(2027, 1, 5), 0),
    (date(2027, 5, 1), 0),    # a Saturday the 1st
    (date(2027, 5, 3), 1),
    (date(2027, 3, 1), 1),
])
@pytest.mark.asyncio
async def test_monthly_sweep_runs_on_the_first_session_of_the_month(monkeypatch, today, runs):
    from agents.market_intelligence import quarterly_review as qr
    _day(monkeypatch, today)
    sweep = AsyncMock()
    monkeypatch.setattr(qr, "quarterly_backward_check_sweep_job", sweep)
    await sched._monthly_backward_check_sweep_job()
    assert sweep.await_count == runs


@pytest.mark.asyncio
async def test_a_broken_calendar_does_not_skip_a_month_that_starts_on_a_weekend(monkeypatch):
    from agents.market_intelligence import quarterly_review as qr
    from agents.market_intelligence import trading_calendar as tc
    _day(monkeypatch, date(2027, 5, 3))          # Monday; the 1st is a Saturday
    monkeypatch.setattr(tc, "_get_nyse_calendar", MagicMock(side_effect=RuntimeError("calendar down")))
    sweep = AsyncMock()
    monkeypatch.setattr(qr, "quarterly_backward_check_sweep_job", sweep)
    await sched._monthly_backward_check_sweep_job()
    assert sweep.await_count == 1


@pytest.mark.parametrize("delivered", [True, False])
@pytest.mark.asyncio
async def test_a_friday_watchlist_that_cannot_be_sent_pages(monkeypatch, delivered):
    from agents.market_intelligence import friday_watchlist as fw
    _day(monkeypatch, SESSION)
    page = AsyncMock()
    monkeypatch.setattr(fw, "run_friday_watchlist",
                        AsyncMock(return_value={"row_count": 4, "delivered": delivered}))
    monkeypatch.setattr(sched, "notify_job_failure", page)
    await sched._friday_watchlist_job()
    assert page.await_count == (0 if delivered else 1)


# ── row 7: dropped messages, records kept ─────────────────────────────────────
@pytest.mark.parametrize("errors, sends, events", [(0, 0, ["post_validation_clean"]), (2, 1, [])])
@pytest.mark.asyncio
async def test_a_clean_saturday_validation_is_recorded_not_sent(monkeypatch, errors, sends, events):
    rows = _day(monkeypatch, date(2027, 1, 9))
    pool, conn = make_mock_pool()
    conn.fetchrow = AsyncMock(return_value={"errors": errors, "rate_limited": 0,
                                            "retries": 3, "removals": 1})
    send = AsyncMock()
    monkeypatch.setattr(sched, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(sched, "send_telegram_message", send)
    await sched._post_validation_check_job()
    assert send.await_count == sends and [e for e, _ in rows] == events


@pytest.mark.asyncio
async def test_a_9m_time_stop_candidate_is_recorded_not_sent(monkeypatch):
    rows = _day(monkeypatch, date(2027, 1, 8))
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=[{
        "id": 1, "ticker": "OLD", "highest_price_seen": 10.1, "entry_price": 10.0,
        "stop_price": 9.0, "remaining_shares": 5, "lowest_price_seen": 9.5, "trading_days": 9}])
    conn.fetchrow = AsyncMock(return_value=None)
    send = AsyncMock()
    monkeypatch.setattr(sched, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(sched, "send_telegram_message", send)
    assert await sched._time_stop_scan_job() == 1
    send.assert_not_awaited()
    assert [e for e, _ in rows] == ["time_stop_candidate"]


async def _run_review_escalation(monkeypatch, result):
    """The post-nightly audit job with every sweep stubbed out except the review escalation."""
    from agents.market_intelligence import data_gated_reviews as dgr
    from agents.market_intelligence import health_checks as hc
    from agents.market_intelligence import system_audit, theme_correctness
    rows = _day(monkeypatch, date(2027, 1, 8))
    monkeypatch.setattr(system_audit, "run_post_nightly_audit", AsyncMock(return_value={}))
    for mod in (hc, theme_correctness):
        for name in dir(mod):
            if name.startswith("run_"):
                monkeypatch.setattr(mod, name, AsyncMock(side_effect=_Skip()))
    monkeypatch.setattr(dgr, "escalate_overdue_reviews", result)
    send, paged = AsyncMock(), []

    async def _page(job, err):
        paged.append(job)

    monkeypatch.setattr(sched, "send_telegram_message", send)
    monkeypatch.setattr(sched, "notify_job_failure", _page)
    await sched._post_nightly_audit_job()
    return rows, send, paged


class _Skip(Exception):
    pass


@pytest.mark.asyncio
async def test_overdue_reviews_are_recorded_not_sent(monkeypatch):
    esc = AsyncMock(return_value=[{"review_id": "r_one", "kind": "ready", "age_days": 9,
                                   "current_count": 5, "threshold": 3, "title": "t"}])
    rows, send, paged = await _run_review_escalation(monkeypatch, esc)
    send.assert_not_awaited()
    assert ("review_escalation", "r_one ready 9d") in rows
    assert "review_escalation" not in paged


@pytest.mark.asyncio
async def test_a_review_escalation_that_raises_pages(monkeypatch):
    _, _, paged = await _run_review_escalation(
        monkeypatch, AsyncMock(side_effect=RuntimeError("broken")))
    assert "review_escalation" in paged


@pytest.mark.asyncio
async def test_a_dormant_book_is_recorded_not_sent(monkeypatch):
    from agents.market_intelligence import health_checks as hc
    send, rows = AsyncMock(), []

    async def _audit(ev, summary, detail="", **kw):
        rows.append((ev, summary))

    monkeypatch.setattr(briefing, "send_telegram_message", send)
    monkeypatch.setattr(db, "log_audit_event", _audit)
    monkeypatch.setattr(hc, "_pinned_literal_inventory", lambda: (
        [{"text": "account_mode = 'paper'", "path": "x.py", "line": 1}], None))
    monkeypatch.setattr(hc, "_format_pinned_sites", lambda s: ["x.py:1"])
    new = datetime.now(timezone.utc).date()
    old = new - timedelta(days=90)

    async def _fetch(sql, *a):
        if "mi_live_trades" in sql:
            return [{"account_mode": "paper", "n": 99, "last_row": old},
                    {"account_mode": "live", "n": 99, "last_row": new}]
        return []

    conn = MagicMock()
    conn.fetch = AsyncMock(side_effect=_fetch)
    conn.fetchrow = AsyncMock(return_value=None)
    conn.fetchval = AsyncMock(return_value=None)
    await hc.run_account_mode_graduation_sweep(conn)
    assert ("account_mode_book_dormant", "mi_live_trades.paper") in rows
    send.assert_not_awaited()


# ── row 7: startup notices and the restart loop ───────────────────────────────
class _Redis:
    def __init__(self):
        self.kv, self.z = {}, {}

    async def get(self, k):
        return self.kv.get(k)

    async def setex(self, k, ttl, v):
        self.kv[k] = v

    async def zadd(self, k, mapping):
        self.z.setdefault(k, {}).update(mapping)

    async def zremrangebyscore(self, k, lo, hi):
        self.z[k] = {m: s for m, s in self.z.get(k, {}).items() if not s <= hi}

    async def zcard(self, k):
        return len(self.z.get(k, {}))

    async def expire(self, k, ttl):
        pass


def _orchestrator(monkeypatch):
    import core.confirmations
    import core.notifications as n
    r = _Redis()
    monkeypatch.setattr(core.confirmations, "get_redis", AsyncMock(return_value=r))
    sent = []

    async def _owner(text, silent=True, html=False):
        sent.append(text)
        return True

    monkeypatch.setattr(n, "notify_owner", _owner)
    return n, r, sent


@pytest.mark.asyncio
async def test_apollo_online_is_sent_only_when_an_agent_is_down(monkeypatch):
    n, r, sent = _orchestrator(monkeypatch)
    await n.notify_startup({"market": (True, "ok")})
    assert sent == []
    await n.notify_startup({"market": (False, "no answer")})
    assert len(sent) == 1 and "degraded" in sent[0]


@pytest.mark.asyncio
async def test_a_third_orchestrator_boot_in_an_hour_pages_once(monkeypatch):
    n, r, sent = _orchestrator(monkeypatch)
    for _ in range(5):
        await n.notify_startup({"market": (True, "ok")})
    assert len(sent) == 1 and "restarted 3 times" in sent[0]


def _agent_boot(monkeypatch, *, boots, paged=False, fails=False):
    from agents.market_intelligence import agent
    pool, conn = make_mock_pool()

    async def _fetchval(sql, event_type, summary):
        if fails:
            raise RuntimeError("db down")
        return boots if event_type == "service_boot" else int(paged)

    conn.fetchval = AsyncMock(side_effect=_fetchval)
    rows, send = [], AsyncMock(return_value=True)

    async def _audit(ev, summary, detail="", **kw):
        rows.append(ev)
        return True

    monkeypatch.setattr(agent, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(agent, "log_audit_event", _audit)
    monkeypatch.setattr(agent, "send_telegram_message", send)
    return agent, rows, send


@pytest.mark.parametrize("boots, paged, sends", [(1, False, 0), (2, False, 0), (3, False, 1),
                                                 (7, True, 0)])
@pytest.mark.asyncio
async def test_the_market_agent_boot_is_recorded_and_pages_only_in_a_loop(
        monkeypatch, boots, paged, sends):
    agent, rows, send = _agent_boot(monkeypatch, boots=boots, paged=paged)
    await agent._report_boot()
    assert "service_boot" in rows and send.await_count == sends
    assert ("crash_loop_paged" in rows) is bool(sends)


@pytest.mark.asyncio
async def test_an_uncountable_boot_is_still_announced(monkeypatch):
    agent, _, send = _agent_boot(monkeypatch, boots=0, fails=True)
    await agent._report_boot()
    send.assert_awaited_once()
