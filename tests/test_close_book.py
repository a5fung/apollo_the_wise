"""One close message (docs/design/alert_noise_2027-01-01.md row 3): BOOK, the concentration flag and
the management judge are in the 16:55 ET message, and a message that cannot be built or sent pages.
"""
import json
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from tests.conftest import make_mock_pool
import agents.market_intelligence.book_concentration as bc
import agents.market_intelligence.briefing as briefing
import agents.market_intelligence.close_book as close_book
import agents.market_intelligence.close_digest as close_digest
import agents.market_intelligence.constants as constants
import agents.market_intelligence.db as db
import agents.market_intelligence.scheduler as sched
import agents.market_intelligence.trading_calendar as trading_calendar

ET = ZoneInfo("America/New_York")
DAY = date(2027, 1, 4)

LIVE = {
    "stats": dict(total=40, winners=12, losers=20, realized_pnl=-321.5),
    "open": [
        dict(ticker="AAA", entry_price=10.0, remaining_shares=30, stop_price=9.0, hold_days=3,
             partial_taken=True, total_pnl=5.0),
        dict(ticker="BBB", entry_price=20.0, remaining_shares=10, stop_price=19.0, hold_days=0,
             partial_taken=False, total_pnl=0.0)],
    "closes": [dict(ticker="CCC", total_pnl=-12.34, hold_days=2)],
    "entries": [dict(ticker="BBB", entry_price=20.0, entry_shares=10)],
    "skipped": [dict(ticker="PENG", skip_reason="window:out_of_orb: detected 09:55 ET")],
    "equity": dict(equity=4897.4, snapshot_date=DAY),
}
PAPER = {
    "stats": dict(total=35, winners=10, losers=24, realized_pnl=-10669.59),
    "open": [dict(ticker="PPP", entry_price=5.0, remaining_shares=100, stop_price=4.0, hold_days=1,
                  partial_taken=False, total_pnl=0)],
    "closes": [], "entries": [dict(ticker="SHDW", entry_price=10.0, entry_shares=100)], "skipped": [],
    "equity": dict(equity=89846.0, snapshot_date=DAY),
}
CLOSE = datetime(2027, 1, 4, 16, 0, tzinfo=ET)


def _bar(ticker, close, hour=15, minute=59):
    return dict(ticker=ticker, close=close, bar_time=datetime(2027, 1, 4, hour, minute, tzinfo=ET))


BARS = {t: _bar(t, px) for t, px in (("AAA", 12.5), ("BBB", 19.0), ("PPP", 6.0))}

# Recorded from `live_tracker.send_live_trade_summary` at b0baa72e, run on these same two books with
# the broker quoting the prices in BARS.
GOLDEN_BOTH = (
    "💰 LIVE-$ 📊 *Live Trade Update (Alpaca — Live)*\n\n*Entered today:*\n  ▶ BBB @$20.00 × 10\n\n"
    "*Filtered today:*\n  ⊘ PENG: Arrived after ORB window closed (detected 09:55 ET)\n\n"
    "*Closed today:*\n  ❌ CCC $-12.34 (2d)\n\n*Open positions (2):*\n"
    "  🟢 AAA $10.00→$12.50 $+75 · 3d ½\n  🔴 BBB $20.00→$19.00 $-10 · 0d\n\n*Account:* $4,897\n"
    "*Record:* 12W/20L (38%) · $-321.50\n\n"
    "— 📄 *Paper (shadow book):* $89,846 · 10W/24L (29%) · $-10,669.59  ·  today: 1 entered, 1 open")
GOLDEN_PAPER_ONLY = (
    "📄 PAPER 📊 *Live Trade Update (Alpaca — Paper)*\n\n*Entered today:*\n  ▶ SHDW @$10.00 × 100\n\n"
    "*Open positions (1):*\n  🟢 PPP $5.00→$6.00 $+100 · 1d\n\n*Account:* $89,846\n"
    "*Record:* 10W/24L (29%) · $-10,669.59")


# ── the book itself ──────────────────────────────────────────────────────────

def test_the_book_reads_exactly_as_the_old_summary_did():
    assert close_book.render_book({"paper": PAPER, "live": LIVE}, BARS, DAY, CLOSE) == GOLDEN_BOTH
    assert close_book.render_book({"paper": PAPER}, BARS, DAY, CLOSE) == GOLDEN_PAPER_ONLY


def _skip(ticker, reason, status="skipped"):
    return dict(ticker=ticker, skip_reason=reason, status=status)


def _filtered(rows):
    return close_book.render_book({"live": {**LIVE, "skipped": rows}}, BARS, DAY, CLOSE)


def test_a_busy_day_counts_routine_filtered_stocks_per_reason():
    """2026-12-31 had 182 filtered rows across both books."""
    msg = _filtered([_skip(f"W{i}", f"window:out_of_orb: detected 10:{i % 60:02d} ET") for i in range(60)]
                    + [_skip(f"S{i}", f"setup:stop_too_wide: ORB ${i}") for i in range(30)] + [_skip("NONE", None)])
    assert "*Filtered today (91):*" in msg
    assert "  ⊘ 60 · Arrived after ORB window closed: W0, W1, W2 +57\n" in msg
    assert "S0, S1, S2 +27" in msg and "  ⊘ 1 · no attempt: NONE" in msg
    assert msg.count("⊘") == 3, "one line per reason"


def test_a_failed_order_is_named_with_its_error_however_busy_the_day():
    routine = [_skip(f"{c}{i}", f"{r}: x{i}") for c, r in (
        ("A", "window:out_of_orb"), ("B", "setup:stop_too_wide"), ("C", "filter:adv_too_low"),
        ("D", "filter:atr_too_high"), ("E", "filter:mcap_too_small"), ("F", "setup:size_too_small"),
        ("G", "window:duplicate")) for i in range(3)]
    msg = _filtered(routine + [
        _skip("BAD", "infra:order_submit_failed: insufficient buying power", "order_failed"),
        _skip("REJ", "broker:entry_rejected: not tradable"), _skip("ODD", "something new"),
        _skip("CAPD", "setup:chase_cap_exceeded: too far", "order_failed"),
        _skip("ACCT", "setup:account_fetch_failed: timeout"), _skip("BRK", "block:drawdown_breaker: paused")])
    for ticker, text in (("BAD", "insufficient buying power"), ("REJ", "not tradable"), ("ODD", "something new"),
                         ("CAPD", "too far"), ("ACCT", "timeout")):
        assert any(f"⊘ {ticker}: " in ln and text in ln for ln in msg.split("\n")), ticker
    assert "BRK" in msg, "a safeguard block is never folded away"


def test_many_failures_are_all_still_named():
    msg = _filtered([_skip(f"X{i}", "infra:subscribe_failed: lock") for i in range(40)])
    assert "  ⊘ 28 more that failed: X12, " in msg
    assert all(f"X{i}" in msg for i in range(40))


def test_one_row_without_a_price_or_result_does_not_cost_the_book():
    book = {**LIVE, "entries": [dict(ticker="REST", entry_price=None, entry_shares=None)],
            "closes": [dict(ticker="LOST", total_pnl=None, hold_days=2)]}
    msg = close_book.render_book({"live": book}, BARS, DAY, CLOSE)
    assert "▶ REST @? (not filled) × 0" in msg and "⚪ LOST result not recorded (2d)" in msg
    assert "*Open positions (2):*" in msg


def test_an_unknown_price_shows_no_profit_and_old_figures_say_so():
    live = {**LIVE, "equity": dict(equity=4897.4, snapshot_date=date(2026, 12, 31))}
    text = close_book.render_book({"live": live}, {"BBB": _bar("BBB", 19.0, 11, 30)}, DAY, CLOSE)
    assert "⚪ AAA $10.00→? · 3d ½" in text
    assert "$19.00 (at 11:30 ET)" in text
    assert "$4,897 (as of 12-31)" in text


def _conn(run=None, modes=(("paper", PAPER), ("live", LIVE)), bars=()):
    """A connection answering by query and account, so a read for the wrong account shows."""
    books = dict(modes)
    pool, conn = make_mock_pool()

    async def fetchrow(sql, *args):
        if "mi_job_runs" in sql:
            return run() if callable(run) else run
        if "mi_account_equity_snapshots" in sql:
            return books[args[0]]["equity"]
        return books[args[0]]["stats"]

    async def fetch(sql, *args):
        if "mi_intraday_bars" in sql:
            tickers, start, end = args
            last = {}
            for bar in sorted([*BARS.values(), *bars], key=lambda b: b["bar_time"]):
                if bar["ticker"] in tickers and start <= bar["bar_time"] < end:
                    last[bar["ticker"]] = bar
            return list(last.values())
        key = ("open" if "remaining_shares > 0" in sql else "closes" if "closed_at" in sql
               else "entries" if "entry_shares" in sql else "skipped")
        return next(books[a] for a in args if a in books)[key]

    conn.fetchrow, conn.fetch = fetchrow, fetch
    return pool


DONE = dict(status="success", rows_written=3)


@pytest.fixture
def close(monkeypatch):
    """The real 16:55 job over a fake database; Telegram and the page are captured."""
    w = SimpleNamespace(sent=[], audit=[], pages=[], up=True, run=DONE, open_day=True, flag_rows=[],
                        now=datetime(2027, 1, 4, 16, 55, tzinfo=ET))

    async def send(text, *a, **k):
        w.sent.append(text)
        return w.up

    async def log(event, summary="", detail=""):
        w.audit.append((event, json.loads(detail)))
        return True

    async def page(job_id, exc, consequence=""):
        w.pages.append(f"{job_id}: {exc} {consequence}")

    monkeypatch.setattr(briefing, "send_telegram_message", send)
    monkeypatch.setattr(db, "log_audit_event", log)
    monkeypatch.setattr(db, "get_audit_log", AsyncMock(side_effect=lambda **k: w.flag_rows))
    monkeypatch.setattr("core.job_audit.record_job_failure", page)
    monkeypatch.setattr("shared.dates.et_today", lambda: w.now.date())
    monkeypatch.setattr(close_digest, "_now", lambda: w.now)
    monkeypatch.setattr(trading_calendar, "get_market_status",
                        lambda d: SimpleNamespace(is_trading_day=w.open_day, reason="x"))
    monkeypatch.setattr(close_book, "get_pool", AsyncMock(side_effect=lambda: _conn(lambda: w.run)))
    monkeypatch.setattr(constants, "active_account_modes", lambda: ["paper", "live"])
    monkeypatch.setattr(constants, "LIVE_TRADING_ENABLED", True)
    monkeypatch.setattr(close_book.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(sched, "_boot_at", datetime(2027, 1, 3, 21, 30, tzinfo=ET))
    close_digest.clear()
    yield w
    close_digest.clear()


@pytest.mark.asyncio
async def test_on_a_half_day_the_price_is_the_1300_close_not_an_after_hours_print(close, monkeypatch):
    """The recorder stores bars until 16:00 on every day, a 13:00 close included."""
    from datetime import time
    monkeypatch.setattr(trading_calendar, "session_close_time", lambda d: time(13, 0))
    bars = [_bar(t, px, 12, 59) for t, px in (("AAA", 11.0), ("BBB", 21.0), ("PPP", 5.5))]
    monkeypatch.setattr(close_book, "get_pool", AsyncMock(side_effect=lambda: _conn(lambda: DONE, bars=bars)))
    text = await close_book.build_book(DAY)
    assert "AAA $10.00→$11.00 $+30" in text and "BBB $20.00→$21.00 $+10" in text
    assert "12.50" not in text and " ET)" not in text.split("Open positions")[1]


# ── the 16:55 message ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_the_close_message_carries_the_book(close):
    await sched._close_digest_job()
    (msg,) = close.sent
    assert close_digest._strip_md(GOLDEN_BOTH) in msg and "⚠️" not in msg
    (event, detail), = close.audit
    assert event == "market_close_digest_sent" and detail["sections"] == ["BOOK"] and detail["sent"]
    assert close.pages == []


@pytest.mark.asyncio
@pytest.mark.parametrize("run, says", [
    (None, "did not run today"),
    (dict(status="running", rows_written=None), "still running"),
    (dict(status="success", rows_written=None), "did not complete"),    # the job swallowed its error
    (dict(status="interrupted", rows_written=None), "did not complete"),
])
async def test_an_unfinished_trade_update_is_said_and_the_book_still_shown(close, run, says):
    close.run = run
    await sched._close_digest_job()
    (msg,) = close.sent
    assert says in msg and "AAA $10.00→$12.50" in msg


@pytest.mark.asyncio
async def test_the_close_message_waits_for_an_update_that_then_finishes(close, monkeypatch):
    close.run = dict(status="running", rows_written=None)

    async def sleep(_):
        close.run = DONE
    monkeypatch.setattr(close_book.asyncio, "sleep", sleep)
    await sched._close_digest_job()
    assert "⚠️" not in close.sent[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_the_trade_update_records_a_count_only_when_it_completed(monkeypatch, fails):
    from agents.market_intelligence.broker import live_tracker
    monkeypatch.setattr(constants, "LIVE_TRADING_ENABLED", True)
    monkeypatch.setattr(sched, "notify_job_failure", AsyncMock())
    monkeypatch.setattr(live_tracker, "update_open_positions_live",
                        AsyncMock(side_effect=RuntimeError("x") if fails else None, return_value=[]))
    assert await sched._live_position_update_job() == (None if fails else 0)


@pytest.mark.asyncio
async def test_a_book_that_cannot_be_read_pages_and_the_rest_still_goes(close, monkeypatch):
    monkeypatch.setattr(close_book, "get_pool", AsyncMock(side_effect=RuntimeError("db down")))
    close_digest.contribute("EP", "EP recap")
    await sched._close_digest_job()
    assert "EP recap" in close.sent[0] and "The book could not be read tonight" in close.sent[0]
    assert "BOOK" not in close.audit[0][1]["sections"]
    assert any("db down" in p for p in close.pages)


@pytest.mark.asyncio
async def test_a_close_message_that_cannot_be_sent_pages(close):
    close.up = False
    await sched._close_digest_job()
    assert close.audit[0][1]["sent"] is False
    assert any("did NOT reach you" in p for p in close.pages)


@pytest.mark.asyncio
async def test_a_close_message_withheld_by_a_rerun_is_not_recorded_as_sent(close):
    """A 16:55 slot lost to a restart is re-run with its message withheld and answered 200."""
    from shared.dates import pinned_recovery
    with pinned_recovery("close_digest", datetime(2027, 1, 4, 16, 55, tzinfo=ET)):
        await sched._close_digest_job()
    assert len(close.sent) == 1 and close.audit[0][1]["sent"] is False and close.pages == []


@pytest.mark.asyncio
async def test_an_unreadable_book_does_not_silence_the_page_for_a_failed_send(close, monkeypatch):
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
    monkeypatch.setattr(close_book, "get_pool", AsyncMock(side_effect=RuntimeError("db down")))
    close_digest.contribute("EP", "EP recap")
    close.up = False
    await sched._close_digest_job()
    assert paged == ["close_digest_book", "close_digest_send"]


@pytest.mark.asyncio
async def test_a_closed_day_has_no_book_and_keeps_what_was_buffered(close):
    close.open_day = False
    await sched._close_digest_job()
    assert close.sent == [] and close.audit == []
    close_digest.contribute("EP", "EP recap")
    await sched._close_digest_job()
    assert close.audit[0][1]["sections"] == ["EP"]


@pytest.mark.asyncio
async def test_a_restart_after_the_close_is_said(close, monkeypatch):
    monkeypatch.setattr(sched, "_boot_at", datetime(2027, 1, 4, 16, 20, tzinfo=ET))
    await sched._close_digest_job()
    assert "restarted at 16:20 ET" in close.sent[0]


@pytest.mark.asyncio
async def test_a_message_over_the_limit_keeps_its_block_and_every_line(close):
    from shared.telegram_format import chunk_html, md_to_html
    close_digest.contribute("POSITIONS", "🧭 *Judge*\n" + "\n".join(f"`row {i:03d}` holds" for i in range(400)))
    await sched._close_digest_job()
    parts = chunk_html(md_to_html(close.sent[0]))
    assert len(parts) > 1
    for part in parts:
        assert len(part) <= 4096 and part.startswith("<pre>") and part.endswith("</pre>")
    joined = "".join(parts)
    assert "AAA $10.00" in joined
    for i in range(400):
        assert f"row {i:03d} holds" in joined


# ── concentration and the management judge ───────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("held, day, shown", [
    (("QBTS", "QUBT"), 4, True),
    (("QBTS", "PBF"), 4, False),            # nothing shared, nothing said
    (("QBTS", "QUBT"), 3, False),           # an earlier day's row
])
async def test_the_concentration_flag_is_read_from_todays_row(close, monkeypatch, held, day, shown):
    """The real 16:18 run writes the row; the real 16:55 run reads it back."""
    themes = [dict(name="Quantum Computing Hardware", tickers=["QBTS", "QUBT"])]
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(side_effect=[
        [dict(ticker=t, remaining_shares=10, entry_price=20.0) for t in held], themes])
    conn.fetchrow = AsyncMock(return_value={"equity": 15_000})
    monkeypatch.setattr(bc, "get_pool", AsyncMock(return_value=pool))

    async def log(event, summary, detail):
        close.flag_rows = [dict(created_at=datetime(2027, 1, day, 21, 18, tzinfo=ZoneInfo("UTC")), detail=detail)]
        return True
    monkeypatch.setattr(bc, "log_audit_event", log)
    close.now = close.now.replace(hour=16, minute=18)
    await bc.run_book_concentration_snapshot("live")
    assert close.sent == []
    close.now = close.now.replace(hour=16, minute=55)
    await sched._close_digest_job()
    assert ("QBTS" in close.sent[0]) is shown
    assert ("CONCENTRATION" in close.audit[0][1]["sections"]) is shown


@pytest.mark.asyncio
@pytest.mark.parametrize("hour, minute, open_day, buffered", [
    (16, 2, True, True), (17, 5, True, False), (16, 2, False, False)])
async def test_the_judge_text_joins_the_close_message_while_it_can(
        close, monkeypatch, hour, minute, open_day, buffered):
    from agents.market_intelligence import mgmt_judge
    close.now = close.now.replace(hour=hour, minute=minute)
    close.open_day = open_day
    monkeypatch.setattr(db, "get_open_live_trades", AsyncMock(return_value=[]))
    sections = AsyncMock(return_value=("LIVE SELLS", ""))
    monkeypatch.setattr("agents.market_intelligence.sell_discipline.build_sell_discipline_sections", sections)
    await mgmt_judge.run_position_mgmt_judge(send=True)
    assert ("POSITIONS" in close_digest._buffer) is buffered
    assert close.sent == ([] if buffered else ["LIVE SELLS"])


@pytest.mark.asyncio
async def test_an_empty_book_adds_nothing(close, monkeypatch):
    from agents.market_intelligence import mgmt_judge
    monkeypatch.setattr(db, "get_open_live_trades", AsyncMock(return_value=[]))
    monkeypatch.setattr("agents.market_intelligence.sell_discipline.build_sell_discipline_sections",
                        AsyncMock(return_value=("", "")))
    close.now = close.now.replace(hour=16, minute=2)
    await mgmt_judge.run_position_mgmt_judge(send=True)
    assert close.sent == [] and close_digest._buffer == {}


@pytest.mark.asyncio
async def test_text_the_buffer_refuses_is_sent_directly(close, monkeypatch):
    from agents.market_intelligence import mgmt_judge
    monkeypatch.setattr(db, "get_open_live_trades", AsyncMock(return_value=[]))
    monkeypatch.setattr("agents.market_intelligence.sell_discipline.build_sell_discipline_sections",
                        AsyncMock(return_value=("LIVE SELLS", "")))
    monkeypatch.setattr(close_digest, "contribute", lambda *a: False)
    close.now = close.now.replace(hour=16, minute=2)
    await mgmt_judge.run_position_mgmt_judge(send=True)
    assert close.sent == ["LIVE SELLS"]
