"""2027-01-01, docs/design/alert_noise_2027-01-01.md rows 1 and 8.

Row 8 (the unprotected-position alert) may only get LOUDER. Every path through
`run_naked_position_check` and `_emit_l1` is walked here against one in-memory audit store:
the read fails or hangs, the broker check fails, a dedupe read fails, the audit write fails, the
send returns False, the send raises, one book is delivered and the other is not. "He has been told"
is a second audit row written only after a send that returned True; the breach row is still written
before the send and never counts as told.

Row 1: the nightly error sweep leaves out a fault whose own row says it already paged (`tg=1`), and
its own death (or an unsent digest) pages instead of being logged.
"""
import asyncio
import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from agents.market_intelligence import audit_invariants, briefing, scheduler as sched, system_audit
from agents.market_intelligence.audit_invariants import INV_NAKED_POSITION
from agents.market_intelligence.broker import alpaca_client
from agents.market_intelligence.constants import mode_prefix
from core import job_audit
from tests.conftest import make_mock_pool

_ET = ZoneInfo("America/New_York")
PAPER = mode_prefix("paper")


def _row(ticker, mode="live", held=10, id=1):
    return {"id": id, "ticker": ticker, "alert_date": datetime(2027, 1, 4).date(), "status": "filled",
            "stop_order_id": None, "filled_at": datetime(2027, 1, 4, 14, 31), "account_mode": mode,
            "remaining_shares": held}


class World:
    """The database, the broker and Telegram, in memory. Flip an attribute to break one of them."""

    def __init__(self, monkeypatch):
        self.rows, self.orders = [], {}
        self.audit, self.sent, self.attempts, self.job_pages = [], [], [], []
        self.read_error = self.pool_error = self.broker_error = None
        self.deliver = lambda text: True          # returns True / False, or raises
        self.audit_write = lambda event: True      # returns True / False, or raises
        self.dedupe_error = None
        pool, self.conn = make_mock_pool()

        async def fetch(*a, **k):
            if self.read_error:
                raise self.read_error
            return list(self.rows)
        self.conn.fetch = fetch

        async def get_pool():
            if self.pool_error:
                raise self.pool_error
            return pool

        async def open_orders(ticker=None, account_mode=None, raise_on_error=False):
            if self.broker_error:
                raise self.broker_error
            return self.orders.get(ticker, [])

        async def log(event, summary="", detail="", **k):
            ok = self.audit_write(event)
            if ok:
                self.audit.append({"event_type": event, "summary": summary, "detail": detail,
                                   "created_at": datetime.now(_ET)})
            return ok

        async def today_details(key):
            if self.dedupe_error:
                raise self.dedupe_error
            return [r["detail"] for r in self.audit
                    if r["event_type"] == "anomaly_detected" and f'"key": "{key}"' in r["detail"]]

        async def get_log(limit=30, event_type=None, since_hours=48, event_type_like=None):
            if self.dedupe_error:
                raise self.dedupe_error
            return [r for r in self.audit if r["event_type"] == event_type]

        async def send(text, *a, **k):
            self.attempts.append((text, [r["event_type"] for r in self.audit]))
            ok = self.deliver(text)
            if ok:
                self.sent.append(text)
            return ok

        async def job_failed(job, error):
            self.job_pages.append((job, str(error)))

        async def count_today(key, on_date=None):
            return len(await today_details(key))

        monkeypatch.setattr(system_audit, "get_pool", get_pool)
        monkeypatch.setattr(alpaca_client, "get_open_orders", open_orders)
        monkeypatch.setattr(system_audit, "log_audit_event", log)
        monkeypatch.setattr(system_audit, "fetch_today_anomaly_details", today_details)
        monkeypatch.setattr(system_audit, "count_today_anomalies", count_today)
        monkeypatch.setattr(system_audit, "get_audit_log", get_log, raising=False)
        monkeypatch.setattr(briefing, "send_telegram_message", send)
        monkeypatch.setattr(sched, "notify_job_failure", job_failed)
        import core.notifications
        monkeypatch.setattr(core.notifications, "notify_job_failure", job_failed)

    async def pre_close(self):
        self.sent, self.attempts, self.job_pages = [], [], []
        await sched._naked_position_pre_close_check_job()

    async def post_refresh(self):
        self.sent, self.attempts, self.job_pages = [], [], []
        await sched._naked_position_post_refresh_check_job()

    def breaches(self):
        return [json.loads(r["detail"]) for r in self.audit if r["event_type"] == "anomaly_detected"]


@pytest.fixture
def w(monkeypatch):
    return World(monkeypatch)


# ── row 8: the ordinary answers are unchanged ────────────────────────────────


@pytest.mark.asyncio
async def test_a_covered_book_is_silent_and_writes_nothing(w):
    await w.pre_close()
    assert w.attempts == [] and w.audit == [] and w.job_pages == []


@pytest.mark.asyncio
async def test_an_uncovered_live_position_pages_once_a_day_and_the_row_comes_first(w):
    w.rows = [_row("AAPL")]
    await w.pre_close()
    assert len(w.sent) == 1 and "AAPL" in w.sent[0] and "real $ exposure" in w.sent[0]
    assert w.attempts[0][1] == ["anomaly_detected"], "the breach row must exist before the send"
    assert w.breaches()[0]["classified"] is True and w.breaches()[0]["paged_books"] == ["live"]
    await w.post_refresh()
    assert w.attempts == [] and len(w.breaches()) == 1


# ── row 8: the read ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("broken", ["read_error", "pool_error"])
async def test_a_failed_read_pages_at_once(w, broken):
    setattr(w, broken, RuntimeError("connection was closed"))
    await w.pre_close()
    assert len(w.sent) + len(w.job_pages) == 1
    assert "stop" in (w.sent[0] if w.sent else w.job_pages[0][1])
    assert "connection was closed" in w.sent[0]


@pytest.mark.asyncio
async def test_a_read_that_hangs_pages_instead_of_waiting_for_ever(w, monkeypatch):
    async def hang(*a, **k):
        await asyncio.sleep(3600)
    w.conn.fetch = hang
    monkeypatch.setattr(system_audit, "_NAKED_READ_TIMEOUT_S", 0.02, raising=False)
    await asyncio.wait_for(w.pre_close(), 2)
    assert len(w.sent) == 1 and "TimeoutError" in w.sent[0]


async def _stuck(*a, **k):
    """A call that ignores being cancelled, as releasing a connection to a stuck database does. It ends
    after three seconds so a failing test cannot hang the run."""
    loop = asyncio.get_running_loop()
    end = loop.time() + 3
    while loop.time() < end:
        try:
            await asyncio.sleep(0.05)
        except asyncio.CancelledError:
            pass
    return []


@pytest.mark.asyncio
@pytest.mark.parametrize("stuck", ["the read", "the pool", "today's rows", "delivered rows", "the broker"])
async def test_a_call_that_will_not_stop_never_holds_the_page(w, monkeypatch, stuck):
    w.rows = [_row("AAPL")]
    for limit in ("_NAKED_READ_TIMEOUT_S", "_NAKED_DEDUPE_TIMEOUT_S", "_NAKED_BROKER_TIMEOUT_S"):
        monkeypatch.setattr(system_audit, limit, 0.05, raising=False)
    if stuck == "the read":
        w.conn.fetch = _stuck
    elif stuck == "the broker":
        monkeypatch.setattr(alpaca_client, "get_open_orders", _stuck)
    else:
        name = {"the pool": "get_pool", "today's rows": "fetch_today_anomaly_details",
                "delivered rows": "get_audit_log"}[stuck]
        monkeypatch.setattr(system_audit, name, _stuck)
    loop = asyncio.get_running_loop()
    started = loop.time()
    await w.pre_close()
    assert loop.time() - started < 2, "the page waited for a call that had already timed out"
    assert len(w.sent) == 1 and "stop" in w.sent[0]
    if stuck in ("the read", "the pool"):
        assert "no answer after" in w.sent[0]
    else:
        assert "AAPL" in w.sent[0]
        assert ("broker could not be checked" in w.sent[0]) is (stuck == "the broker")


@pytest.mark.asyncio
async def test_a_failed_read_whose_page_cannot_be_sent_falls_to_the_loud_job_page(w):
    w.read_error = RuntimeError("connection was closed")
    w.deliver = lambda text: False
    await w.pre_close()
    assert [j for j, _ in w.job_pages] == ["naked_position_pre_close_check"]
    await w.post_refresh()
    assert [j for j, _ in w.job_pages] == ["naked_position_post_refresh_check"]


@pytest.mark.asyncio
async def test_a_live_position_behind_many_paper_ones_is_still_paged(w):
    w.rows = [_row(f"PAP{i}", "paper") for i in range(12)] + [_row("AAPL")]
    await w.pre_close()
    assert any("AAPL" in t and "real $ exposure" in t for t in w.sent)


# ── row 8: the broker check and the dedupe read ──────────────────────────────


@pytest.mark.asyncio
async def test_a_broker_check_that_dies_still_pages_and_does_not_claim_the_broker_answered(w, monkeypatch):
    w.rows = [_row("AAPL"), _row("ZYME", "paper")]
    monkeypatch.setattr(audit_invariants, "classify_naked_positions",
                        AsyncMock(side_effect=ImportError("no execution client")))
    await w.pre_close()
    assert len(w.sent) == 2
    live = next(t for t in w.sent if "AAPL" in t)
    assert "broker could not be checked" in live and "broker confirms" not in live
    paper = next(t for t in w.sent if "ZYME" in t)
    assert paper.startswith(PAPER) and "real $" not in paper
    assert w.breaches()[0]["classified"] is False


@pytest.mark.asyncio
async def test_one_unreadable_ticker_at_the_broker_still_pages(w):
    w.rows, w.broker_error = [_row("AAPL")], RuntimeError("execution unreachable")
    await w.pre_close()
    assert len(w.sent) == 1 and "AAPL" in w.sent[0]


@pytest.mark.asyncio
async def test_a_failed_dedupe_read_never_costs_the_page(w):
    w.rows = [_row("AAPL")]
    await w.pre_close()
    w.dedupe_error = RuntimeError("pool exhausted")
    await w.post_refresh()
    assert len(w.sent) == 1 and "AAPL" in w.sent[0]


# ── row 8: the audit write ───────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["raises", "returns_false"])
async def test_a_failed_audit_write_does_not_stop_the_page(w, how):
    def broken(event):
        if how == "raises":
            raise RuntimeError("audit table locked")
        return False
    w.rows, w.audit_write = [_row("AAPL")], broken
    await w.pre_close()
    assert len(w.sent) == 1 and "AAPL" in w.sent[0]
    await w.post_refresh()                         # nothing on record says he was told: page again
    assert len(w.sent) == 1


@pytest.mark.asyncio
async def test_a_failed_delivery_row_means_a_repeat_page_never_a_lost_one(w):
    w.rows = [_row("AAPL"), _row("ZYME", "paper")]
    w.audit_write = lambda event: event == "anomaly_detected"
    await w.pre_close()
    assert len(w.sent) == 2
    await w.post_refresh()
    assert len(w.sent) == 2


@pytest.mark.asyncio
async def test_an_ordinary_breach_still_pages_when_its_audit_write_fails(w):
    w.audit_write = lambda event: (_ for _ in ()).throw(RuntimeError("audit table locked"))
    await system_audit._emit_l1("stale_order_placed", {"summary": "1 stuck order"})
    assert len(w.sent) == 1 and "1 stuck order" in w.sent[0]


# ── row 8: the send ──────────────────────────────────────────────────────────


def _raise(text):
    raise RuntimeError("telegram down")


@pytest.mark.asyncio
@pytest.mark.parametrize("deliver", [lambda text: False, _raise], ids=["returns_false", "raises"])
async def test_an_undelivered_page_is_sent_again_at_1627(w, deliver):
    """THE DISCRIMINATING CASE. The old code logged the failed send, and the breach row it had already
    written made 16:27 silent."""
    w.rows, w.deliver = [_row("AAPL")], deliver
    await w.pre_close()
    assert w.sent == [] and len(w.breaches()) == 1
    job, text = w.job_pages[0]                     # the second way out, and it buzzes
    assert job == "naked_position_pre_close_check" and "AAPL" in text
    w.deliver = lambda text: True
    await w.post_refresh()
    assert len(w.sent) == 1 and "AAPL" in w.sent[0] and w.job_pages == []
    await w.post_refresh()                         # delivered now: quiet for the rest of the day
    assert w.attempts == []


@pytest.mark.asyncio
@pytest.mark.parametrize("failing, other", [("AAPL", "ZYME"), ("ZYME", "AAPL")])
@pytest.mark.parametrize("raises", [True, False])
async def test_one_book_sent_and_the_other_not(w, failing, other, raises):
    w.rows = [_row("AAPL"), _row("ZYME", "paper")]

    def deliver(text):
        if failing in text:
            return _raise(text) if raises else False
        return True
    w.deliver = deliver
    await w.pre_close()
    assert len(w.sent) == 1 and other in w.sent[0]
    assert len(w.job_pages) == 1 and failing in w.job_pages[0][1] and other not in w.job_pages[0][1]
    w.deliver = lambda text: True
    await w.post_refresh()
    assert len(w.sent) == 1 and failing in w.sent[0] and other not in w.sent[0]


@pytest.mark.asyncio
async def test_an_alert_that_cannot_be_written_falls_to_a_bare_one_and_is_asked_again(w, monkeypatch):
    w.rows = [_row("AAPL"), _row("ZYME", "paper")]
    real = system_audit._format_naked_position_alert
    monkeypatch.setattr(system_audit, "_format_naked_position_alert",
                        lambda *a, **k: (_ for _ in ()).throw(KeyError("ticker")))
    await w.pre_close()
    assert len(w.sent) == 2 and w.job_pages == []
    assert any("AAPL" in t and not t.startswith(PAPER) for t in w.sent)
    paper = next(t for t in w.sent if "ZYME" in t)
    assert paper.startswith(PAPER) and "no real money" in paper
    monkeypatch.setattr(system_audit, "_format_naked_position_alert", real)
    await w.post_refresh()                         # the bare one is not the alert: say it properly
    assert len(w.sent) == 2


@pytest.mark.asyncio
async def test_yesterdays_delivery_does_not_silence_today(w):
    w.rows = [_row("AAPL")]
    await w.pre_close()
    for r in w.audit:
        r["created_at"] -= timedelta(days=1)
    w.audit = [r for r in w.audit if r["event_type"] != "anomaly_detected"]
    await w.post_refresh()
    assert len(w.sent) == 1


@pytest.mark.asyncio
async def test_a_breach_row_without_a_delivery_row_is_not_told(w):
    """A row written before this change (or before a send that died with the process)."""
    w.rows = [_row("AAPL")]
    w.audit.append({"event_type": "anomaly_detected", "summary": "L1 naked_position",
                    "detail": json.dumps({"key": INV_NAKED_POSITION, "paged_books": ["live"]}),
                    "created_at": datetime.now(_ET)})
    await w.post_refresh()
    assert len(w.sent) == 1


@pytest.mark.asyncio
async def test_a_queued_sale_is_recorded_once_and_pages_nobody(w):
    w.rows = [_row("ZYME", "paper", 565)]
    w.orders = {"ZYME": [{"side": "sell", "type": "market", "qty": 565.0, "stop_price": None}]}
    await w.pre_close()
    await w.post_refresh()
    assert w.attempts == [] and w.job_pages == [] and len(w.breaches()) == 1


# ── row 8: what one delivered page holds back (2027-01-01, second change) ────
# A page used to hold back its whole BOOK until midnight: a 15:55 notice about AAPL, even a mere
# "database lost track, broker has the stop", silenced a bare MSFT at 16:27. It now holds back only the
# positions it named, at the severity it named them or a lower one.

STOP = [{"side": "sell", "type": "stop", "qty": 10.0, "stop_price": 90.0}]


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["bare", "drift"])
@pytest.mark.parametrize("mode", ["live", "paper"])
async def test_a_page_about_one_position_does_not_silence_another(w, first, mode):
    w.rows = [_row("AAPL", mode, id=1)]
    w.orders = {"AAPL": STOP} if first == "drift" else {}
    await w.pre_close()
    assert len(w.sent) == 1 and ("DB-DRIFT" in w.sent[0]) is (first == "drift")
    w.rows.append(_row("MSFT", mode, id=2))
    await w.post_refresh()
    assert len(w.sent) == 1 and "MSFT" in w.sent[0] and "NAKED POSITION" in w.sent[0]
    assert "AAPL" not in w.sent[0], "the same position at the same severity is not said twice"
    assert w.breaches()[-1]["paged_books"] == [mode] and len(w.breaches()) == 2
    await w.post_refresh()
    assert w.attempts == [], "both are told now"


@pytest.mark.asyncio
@pytest.mark.parametrize("row_id", [7, None])      # None: no trade id, so the ticker names the position
async def test_a_drift_notice_does_not_silence_the_same_stock_when_it_turns_bare(w, row_id):
    w.rows, w.orders = [_row("AAPL", id=row_id)], {"AAPL": STOP}
    await w.pre_close()
    assert len(w.sent) == 1 and "DB-DRIFT" in w.sent[0] and "NAKED POSITION" not in w.sent[0]
    w.orders = {}
    await w.post_refresh()
    assert len(w.sent) == 1 and "NAKED POSITION" in w.sent[0] and "AAPL" in w.sent[0]
    w.orders = {"AAPL": STOP}                      # bare was told, so the lesser notice adds nothing
    await w.post_refresh()
    assert w.attempts == []


@pytest.mark.asyncio
async def test_a_page_the_broker_could_not_confirm_counts_as_the_severe_one(w, monkeypatch):
    w.rows = [_row("AAPL", id=1)]
    real = audit_invariants.classify_naked_positions
    monkeypatch.setattr(audit_invariants, "classify_naked_positions",
                        AsyncMock(side_effect=RuntimeError("execution unreachable")))
    await w.pre_close()
    assert len(w.sent) == 1 and "broker could not be checked" in w.sent[0]
    monkeypatch.setattr(audit_invariants, "classify_naked_positions", real)
    w.rows.append(_row("MSFT", id=2))
    await w.post_refresh()
    assert len(w.sent) == 1 and "MSFT" in w.sent[0] and "AAPL" not in w.sent[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("detail", [
    '{"book": "live"}',                                             # a row written before this change
    '{"book": "live", "positions": "AAPL"}',
    '{"book": "live", "positions": [null, "AAPL", {"key": "id:1"}, {"severity": "real"}]}',
    '{"book": "live", "positions": [{"key": "id:1", "severity": "mild"}]}',
    '{"book": "live", "positions": [{"key": "id:1", "severity": ["real"]}]}',
    "not json", "", None, "[]",
])
async def test_a_delivery_row_that_does_not_say_which_position_blocks_nothing(w, detail):
    w.rows = [_row("AAPL")]
    w.audit.append({"event_type": "naked_position_page_delivered", "summary": "", "detail": detail,
                    "created_at": datetime.now(_ET)})
    await w.post_refresh()
    assert len(w.sent) == 1 and "AAPL" in w.sent[0]


@pytest.mark.asyncio
async def test_a_position_the_page_counted_but_did_not_name_is_not_told(w):
    w.rows = [_row(f"T{i}X", id=i) for i in range(1, 9)]
    await w.pre_close()
    assert len(w.sent) == 1 and "(8 rows)" in w.sent[0] and "T6X" in w.sent[0] and "T7X" not in w.sent[0]
    await w.post_refresh()
    assert len(w.sent) == 1 and "T7X" in w.sent[0] and "T8X" in w.sent[0] and "T6X" not in w.sent[0]
    await w.post_refresh()
    assert w.attempts == []


@pytest.mark.asyncio
async def test_a_page_withheld_by_a_missed_job_rerun_is_not_told(w):
    """Seam: a 16:27 check missed on Monday is re-run on Tuesday morning with its messages WITHHELD and
    answered 200. Counted as told, it silenced Tuesday's own 15:55 check."""
    from shared.dates import pinned_recovery
    w.rows = [_row("AAPL")]
    with pinned_recovery("naked_position_post_refresh_check", datetime(2027, 1, 4, 16, 27, tzinfo=_ET)):
        await w.post_refresh()
    assert not [r for r in w.audit if r["event_type"] == "naked_position_page_delivered"]
    assert any("AAPL" in " ".join(t.split())[:90] for t in w.sent), \
        "the re-run summary prints 90 characters of each withheld message: one must name the stock"
    await w.pre_close()
    assert len(w.sent) == 1 and "AAPL" in w.sent[0]


# ── the other L1 checks ──────────────────────────────────────────────────────


def _checks(monkeypatch, *specs):
    async def ok(conn, **k):
        return True, {}

    def make(result):
        async def fn(conn, **k):
            if isinstance(result, Exception):
                raise result
            return result
        return fn
    monkeypatch.setattr(system_audit, "all_invariants",
                        lambda **k: [(n, make(r), {}) for n, r in specs])


async def _sweep():
    now = datetime.now(_ET)
    return await system_audit._check_invariants(None, since=now.date(), since_dt=now, now_et=now)


@pytest.mark.asyncio
async def test_l1_checks_that_raise_page_in_one_message_and_the_sweep_goes_on(w, monkeypatch):
    _checks(monkeypatch, ("stale_order_placed", RuntimeError("no such column")),
            ("job_no_show", RuntimeError("timeout")), ("zombie_theme", (True, {})),
            ("exit_share_sum_mismatch", (False, {"summary": "1 trade does not add up"})))
    assert await _sweep() == 1
    assert len(w.sent) == 2
    failed = next(t for t in w.sent if "stale_order_placed" in t)
    assert "job_no_show" in failed and "no such column" in failed and "zombie_theme" not in failed


@pytest.mark.asyncio
async def test_clean_checks_send_nothing(w, monkeypatch):
    _checks(monkeypatch, ("stale_order_placed", (True, {})), ("job_no_show", (True, {})))
    assert await _sweep() == 0 and w.attempts == [] and w.job_pages == []


@pytest.mark.asyncio
async def test_a_breach_whose_alert_did_not_go_out_is_named_not_dropped(w, monkeypatch):
    _checks(monkeypatch, ("stale_order_placed", (False, {"summary": "1 stuck order"})))
    w.deliver = lambda text: "INVARIANT BREACH" not in text
    assert await _sweep() == 0
    assert len(w.sent) == 1 and "stale_order_placed" in w.sent[0] and "1 stuck order" in w.sent[0]
    w.audit.clear()
    w.sent, w.deliver = [], lambda text: False     # Telegram refuses everything: the other sender
    assert await _sweep() == 0
    assert len(w.job_pages) == 1 and "stale_order_placed" in w.job_pages[0][1]


# ── row 1: the nightly error sweep ───────────────────────────────────────────


@pytest.fixture
def sweep(monkeypatch):
    class S:
        rows, sent, watermark, failures = [], [], [], []
        deliver = True
        read_error = None
    s = S()
    s.rows, s.sent, s.watermark, s.failures = [], [], [], []

    async def get_log(limit=40, event_type=None, since_hours=2, event_type_like=None):
        if s.read_error:
            raise s.read_error
        needle = (event_type_like or event_type).replace("%", "").replace("\\", "")
        return [r for r in s.rows if needle in r["event_type"]][:limit]

    async def send(text, *a, **k):
        s.sent.append(text)
        return s.deliver

    async def ran(job):
        s.watermark.append(job)

    async def failed(job, exc, consequence=""):
        s.failures.append((job, f"{consequence} {exc}"))
        return True
    monkeypatch.setattr(sched, "get_audit_log", get_log)
    monkeypatch.setattr(sched, "send_telegram_message", send)
    monkeypatch.setattr(sched, "log_job_run", ran)
    monkeypatch.setattr(sched, "count_truncated_audit_rows", AsyncMock(return_value=0))
    monkeypatch.setattr(job_audit, "record_job_failure", failed)
    monkeypatch.setattr("agents.market_intelligence.db.hours_since_job_last_ran", AsyncMock(return_value=3.0))
    return s


def _ev(i, event, summary):
    return {"id": i, "event_type": event, "summary": summary}


@pytest.mark.asyncio
async def test_a_fault_that_already_paged_is_left_out(sweep):
    sweep.rows = [_ev(1, "job_failed_error", "job=cot_ingest RuntimeError: boom tg=1"),
                  _ev(2, "pivot_stop_shadow_error", "pivot shadow died"),
                  _ev(3, "polygon_snapshot_empty_error", "provider=polygon count=1 tg=0")]
    await sched._late_silent_error_sweep_job()
    assert len(sweep.sent) == 1
    assert "cot_ingest" not in sweep.sent[0] and "2 engine event(s)" in sweep.sent[0]
    assert "pivot shadow died" in sweep.sent[0] and "provider=polygon" in sweep.sent[0]   # never paged


@pytest.mark.asyncio
async def test_a_night_whose_every_fault_already_paged_sends_nothing(sweep):
    sweep.rows = [_ev(1, "job_failed_error", "job=cot_ingest RuntimeError: boom tg=1")]
    await sched._late_silent_error_sweep_job()
    assert sweep.sent == [] and len(sweep.watermark) == 1 and sweep.failures == []


@pytest.mark.asyncio
async def test_a_failed_send_in_the_window_keeps_every_fault(sweep):
    """`tg=1` means a page was tried. When Telegram refused anything in this window, tried is not told."""
    sweep.rows = [_ev(1, "drawdown_breaker_read_error", "breaker state unreadable tg=1"),
                  _ev(2, "telegram_send_failed", "Telegram send exception")]
    await sched._late_silent_error_sweep_job()
    assert "breaker state unreadable" in sweep.sent[0] and "telegram_send_failed" in sweep.sent[0]


@pytest.mark.asyncio
async def test_a_page_withheld_by_a_rerun_keeps_its_fault(sweep):
    """Seam: a missed-job re-run's own pages are WITHHELD and answered 200, so `tg=1` is on the row and no
    failed send is. The re-run summary prints twelve of them, cut at 90 characters."""
    sweep.rows = [_ev(1, "job_failed_error", "job=cot_ingest RuntimeError: boom tg=1"),
                  _ev(2, "jobs_recovered", "Missed-job recovery: 1 re-run OK")]
    await sched._late_silent_error_sweep_job()
    assert len(sweep.sent) == 1 and "cot_ingest" in sweep.sent[0] and "1 engine event(s)" in sweep.sent[0]


@pytest.mark.asyncio
async def test_a_withheld_digest_does_not_count_as_sent(sweep):
    """Seam: the 21:30 sweep re-run after a restart has its digest withheld. The next one covers it."""
    from shared.dates import pinned_recovery
    sweep.rows = [_ev(2, "pivot_stop_shadow_error", "pivot shadow died")]
    with pinned_recovery(sched.JOB_SILENT_ERROR_SWEEP, datetime(2027, 1, 4, 21, 30, tzinfo=_ET)):
        await sched._late_silent_error_sweep_job()
    assert len(sweep.sent) == 1 and sweep.watermark == [] and sweep.failures == []
    await sched._late_silent_error_sweep_job()
    assert len(sweep.sent) == 2 and len(sweep.watermark) == 1


@pytest.mark.asyncio
async def test_an_unsent_digest_pages_and_is_swept_again(sweep):
    sweep.rows, sweep.deliver = [_ev(2, "pivot_stop_shadow_error", "pivot shadow died")], False
    await sched._late_silent_error_sweep_job()
    assert sweep.watermark == [], "the events were not told; the next sweep must cover them again"
    assert [j for j, _ in sweep.failures] == [sched.JOB_SILENT_ERROR_SWEEP]


@pytest.mark.asyncio
async def test_a_sweep_that_dies_pages(sweep):
    sweep.read_error = RuntimeError("audit log unreadable")
    await sched._late_silent_error_sweep_job()
    assert len(sweep.failures) == 1 and "audit log unreadable" in sweep.failures[0][1]
    assert sweep.watermark == []


@pytest.mark.asyncio
async def test_a_failed_send_is_seen_behind_three_hundred_other_failures(sweep):
    sweep.rows = [_ev(1, "drawdown_breaker_read_error", "breaker state unreadable tg=1")]
    sweep.rows += [_ev(10 + i, "premarket_bars_failed", "one ticker") for i in range(300)]
    sweep.rows += [_ev(999, "telegram_send_failed", "Telegram send exception")]
    await sched._late_silent_error_sweep_job()
    assert "breaker state unreadable" in sweep.sent[0]


class _Telegram:
    """The Bot API as `core.notifications` sees it: answers `status`, or raises when it is None."""
    status = 200

    def __init__(self, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, json=None):
        if self.status is None:
            raise ConnectionError("network unreachable")
        return type("R", (), {"status_code": self.status, "text": ""})()


@pytest.mark.asyncio
@pytest.mark.parametrize("status, told", [(200, True), (500, False), (None, False)])
async def test_a_job_failure_page_that_was_lost_stays_in_the_nightly_digest(monkeypatch, status, told):
    """A job's failure page goes through a sender that only logged a lost page. Its `tg=1` row is written
    before the send, so without a record of the loss the digest would drop a fault nobody was told about."""
    from agents.market_intelligence import db
    from core import notifications
    rows, digest = [], []

    async def log(event, summary="", detail="", **k):
        rows.append({**_ev(len(rows) + 1, event, summary), "detail": detail})
        return True

    async def get_log(limit=40, event_type=None, since_hours=2, event_type_like=None):
        needle = (event_type_like or event_type).replace("%", "").replace("\\", "")
        return [r for r in rows if needle in r["event_type"]][:limit]

    async def send(text, *a, **k):
        digest.append(text)
        return True
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "1")
    monkeypatch.setattr(_Telegram, "status", status)
    monkeypatch.setattr(notifications.httpx, "AsyncClient", _Telegram)
    monkeypatch.setattr(db, "log_audit_event", log)
    monkeypatch.setattr(db, "get_audit_log", get_log)
    monkeypatch.setattr(db, "hours_since_job_last_ran", AsyncMock(return_value=3.0))
    monkeypatch.setattr(job_audit, "_last_job_failure_alert_ts", {})
    monkeypatch.setattr(sched, "get_audit_log", get_log)
    monkeypatch.setattr(sched, "send_telegram_message", send)
    monkeypatch.setattr(sched, "log_job_run", AsyncMock())
    monkeypatch.setattr(sched, "count_truncated_audit_rows", AsyncMock(return_value=0))

    await job_audit.record_job_failure("cot_ingest", RuntimeError("boom"))
    await sched._late_silent_error_sweep_job()
    assert rows[0]["event_type"] == "job_failed_error" and "tg=1" in rows[0]["summary"]
    if told:
        assert digest == [] and len(rows) == 1
    else:
        assert len(digest) == 1 and "cot_ingest" in digest[0]
