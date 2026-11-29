"""#730 — the golden for the stop-deferral refactor (behaviour-preserving, money path).

WHAT IT PINS. For every deferral / refusal path the 2026-11-20/21 rulings touch, the EXACT broker
calls (orders, with `account_mode` and the mode-bound client order id), every audit row (type,
summary, detail), every Telegram page, the returned value's truthiness / identity, the book
afterwards, and the SQL each reader sends to `mi_audit_log` (the fake DB ignores the time window
and ORDER BY, so the text is the only proof the 8-hour / 5-day windows and the event lists
survived). Captured on the code BEFORE the refactor (commit 1 of the #730 branch) into
`tests/fixtures/730_stop_deferral_golden.json`; the refactor must reproduce it byte for byte.

Paths: in-session refused stop -> market sale; after-hours refusal -> defer; a refused raise
keeps the old stop; the 09:35 retry of deferred raises (and every event that supersedes one);
the 16:20 / 21:00 / 09:00 retry passes; the 17:00 / 19:00 / 21:10 pages naming the reason (and
every event that ends that reason); the stop-ACK watchdog fallback at the trade's last stop; the
stream's partial-exit and dead full-exit restores; live AND paper.

NEVER edit the JSON by hand and never regenerate it to make a refactor pass. A deliberate,
signed behaviour change regenerates it in its own commit:
    APOLLO_730_REGEN=1 python -m pytest tests/test_730_stop_deferral_golden.py -q
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

import agents.market_intelligence.scheduler as sched
import tests._convergence_687_harness as H
from agents.market_intelligence.broker import live_tracker as lt
from agents.market_intelligence.broker import order_manager as om
from agents.market_intelligence.broker import trade_stream as ts
from tests._convergence_687_harness import (
    BREACH,
    World,
    _bsell,
    _bstop,
    _mirror,
    _position,
    _trade,
    _ws_order,
)

GOLDEN = Path(__file__).parent / "fixtures" / "730_stop_deferral_golden.json"
HELD = ('{"available":"0","code":40310000,"existing_qty":"10","held_for_orders":"10",'
        '"message":"insufficient qty available for order (requested: 10, available: 0)"}')
OTHER = "order rejected: account restricted"
SALE_DEFERRED = "stop_breach_sale_deferred_extended_hours"
ACK_DEFERRED = "stop_ack_deferred_extended_hours"
RAISE_DEFERRED = "stop_raise_deferred_extended_hours"

# Every event the evening-page reader treats as ENDING a no-stop deferral, and every event the
# 09:35 reader treats as SUPERSEDING a deferred raise — named one by one (a count is not a
# population test), plus the neighbours that must NOT.
NO_STOP_ENDERS = ("stop_updated", "stop_update_retry_succeeded", "stop_coverage_repaired",
                  "stop_coverage_adopted", "stop_ack_timeout_remediated", "breakeven_armed",
                  "partial_exit_breakeven_armed", "stop_breach_market_sale",
                  "stop_ack_breach_sold_at_market")
NO_STOP_NOT_ENDERS = ("stop_update_failed", "naked_position_detected", RAISE_DEFERRED,
                      "breakout_pp_stop_to_fill_after_third", "stop_update_started",
                      "stop_refresh_ran")
RAISE_ENDERS = ("stop_updated", "stop_update_retry_succeeded", "breakeven_armed",
                "partial_exit_breakeven_armed")
RAISE_NOT_ENDERS = ("stop_coverage_repaired", "stop_coverage_adopted",
                    "stop_ack_timeout_remediated", "stop_update_failed", SALE_DEFERRED,
                    ACK_DEFERRED, "stop_breach_market_sale", "stop_refresh_ran")


# ── fixtures ──────────────────────────────────────────────────────────────────────────────────

def _world(in_session: bool) -> World:
    w = World()
    w.regular_session = in_session
    return w


def _breach(w, n=40):
    w.place_errors = [Exception(BREACH) for _ in range(n)]


def _session(w, is_open):
    async def _set():
        w.regular_session = is_open
    return _set


def _seed(w, event_type, tid=401, ticker="KOD", **detail):
    async def _go():
        w.audits.append({"event_type": event_type, "summary": f"{ticker} seeded",
                         "created_at": H.NOW_UTC,
                         "detail": json.dumps({"trade_id": tid, "ticker": ticker, **detail})})
    return _go


def _refresh(label):
    return lambda: lt._stop_refresh(include_same_day=(label != "Morning"), label=label)


def _slot(name):
    return lambda: sched._coverage_watch_job(name)


def _watchdog():
    return lambda: sched._stop_ack_timeout_watchdog_job()


def _sync(mode):
    return lambda: om._sync_positions_for_mode(mode)


def _live_stop(in_session, mode="live", position_free=0) -> World:
    """KOD, 10 sh, a stop resting at $58."""
    w = _world(in_session)
    _trade(w, stop_price=58.0, account_mode=mode)
    _position(w, "KOD", 10, position_free)
    _bstop(w, "stop-1", "KOD", 10, 58.0)
    return w


def _expired_stop(in_session, mode="live") -> World:
    """A DAY stop that expired at the close; the refresh re-places it."""
    w = _world(in_session)
    _trade(w, account_mode=mode)
    _position(w, "KOD", 10, 10)
    _bstop(w, "stop-1", "KOD", 10, 58.0, status="expired")
    return w


def _no_stop(in_session, mode="live") -> World:
    """A position with no stop on the row (the orphan / fresh entry / bare gap)."""
    w = _world(in_session)
    _trade(w, stop_id=None, account_mode=mode)
    _position(w, "KOD", 10, 10)
    return w


def _partial(in_session, mode="live") -> World:
    w = _world(in_session)
    _trade(w, stop_id="stop-r", account_mode=mode)
    _position(w, "KOD", 10, 0)
    _bstop(w, "stop-r", "KOD", 7, 58.0)
    _bsell(w, "sell-p", "KOD", 3, status="canceled")
    _mirror(w, "sell-p", 401, "KOD", "partial_exit", 3, status="accepted",
            exit_reason="partial_profit", raw={"order_class": "simple"})
    return w


def _dead_sale(in_session, mode="live") -> World:
    w = _world(in_session)
    _trade(w, stop_id=None, account_mode=mode)
    _position(w, "KOD", 10, 10)
    _bsell(w, "sell-q", "KOD", 10, status="canceled")
    _mirror(w, "sell-q", 401, "KOD", "full_exit", 10, status="accepted", exit_reason="stop_hit")
    return w


def _partial_died(mode="live"):
    return lambda: ts._handle_cancel_or_reject(_ws_order("sell-p", "KOD"), "canceled", mode)


def _full_exit_died(mode="live"):
    async def _go():
        await ts._handle_cancel_or_reject(_ws_order("sell-q", "KOD"), "canceled", mode)
        for task in list(ts._RESTORE_RETRY_BG_TASKS):
            await task
    return _go


def _raise(w, target=61.5, source="trail", tid=401, refused=True):
    async def _go():
        if refused:
            w.replace_errors = [Exception(BREACH)]
        return await om.move_stop_price_only(tid, target, stop_source=source)
    return _go


def _then(w, **changes):
    """Set world attributes between two steps (the clock, the next broker refusals)."""
    async def _go():
        for name, value in changes.items():
            setattr(w, name, value() if callable(value) else value)
    return _go


def _breaches(n):
    return lambda: [Exception(BREACH) for _ in range(n)]


def _helds(n):
    return lambda: [Exception(HELD) for _ in range(n)]


# ── the scenarios: name -> (world, steps) ─────────────────────────────────────────────────────

def _scenarios() -> dict:
    out: dict = {}

    def add(name, w, *steps):
        assert name not in out, name
        out[name] = (w, steps)

    for mode in ("live", "paper"):
        # A — `update_stop` and the refreshes that call it
        w = _live_stop(True, mode); _breach(w)
        add(f"a1_update_stop_raise_refused_in_session_sells[{mode}]", w,
            lambda: om.update_stop(401, 61.5, stop_source="trail"))
        w = _live_stop(False, mode); _breach(w)
        add(f"a2_update_stop_raise_refused_after_hours_defers[{mode}]", w,
            lambda: om.update_stop(401, 61.5, stop_source="trail"))
        w = _expired_stop(False, mode); _breach(w)
        add(f"a3_1620_refresh_refused_after_hours_defers[{mode}]", w, _refresh("post-close"))
        w = _expired_stop(False, mode); _breach(w)
        add(f"a4_1620_deferred_then_0935_still_refused_sells[{mode}]", w,
            _refresh("post-close"), _session(w, True), _refresh("Morning"))
        # B — a refused RAISE keeps the old stop; the 09:35 retry
        w = _live_stop(False, mode)
        add(f"b1_raise_refused_after_hours_keeps_old_stop[{mode}]", w, _raise(w))
        w = _live_stop(False, mode)
        add(f"b2_deferred_raise_made_at_0935[{mode}]", w,
            _raise(w), _session(w, True), _refresh("Morning"))
        w = _live_stop(False, mode)
        add(f"b3_deferred_raise_still_refused_at_0935_sells[{mode}]", w,
            _raise(w), _then(w, regular_session=True, replace_errors=_breaches(1),
                             place_errors=_breaches(6)), _refresh("Morning"))
        # C — the retry passes
        w = _no_stop(False, mode); _breach(w)
        add(f"c1_sync_orphan_refused_after_hours_defers[{mode}]", w, _sync(mode))
        w = _no_stop(True, mode); _breach(w)
        add(f"c2_sync_orphan_refused_in_session_sells[{mode}]", w, _sync(mode))
        w = _no_stop(False, mode); _breach(w, n=16)
        add(f"c5_watchdog_pre_market_defers_then_sells_at_the_open[{mode}]", w,
            _watchdog(), _watchdog(), _session(w, True), _watchdog())
        w = _no_stop(True, mode)
        add(f"c6_watchdog_fallback_at_the_last_stop[{mode}]", w, _watchdog())
        # E — the stream's restores
        w = _partial(False, mode); _breach(w)
        add(f"e1_partial_restore_refused_after_hours_defers[{mode}]", w, _partial_died(mode))
        w = _partial(True, mode); _breach(w)
        add(f"e2_partial_restore_refused_in_session_sells[{mode}]", w, _partial_died(mode))
        w = _dead_sale(False, mode); _breach(w)
        add(f"e3_dead_full_exit_restore_refused_after_hours_defers[{mode}]", w,
            _full_exit_died(mode))
        w = _dead_sale(True, mode); _breach(w)
        add(f"e4_dead_full_exit_restore_refused_in_session_sells[{mode}]", w,
            _full_exit_died(mode))
        w = _dead_sale(False, mode); w.place_errors = [Exception(HELD), Exception(BREACH)]
        add(f"e5_dead_full_exit_background_retry_after_hours_defers[{mode}]", w,
            _full_exit_died(mode))
        w = _dead_sale(True, mode); w.place_errors = [Exception(HELD), Exception(BREACH)]
        add(f"e6_dead_full_exit_background_retry_in_session_sells[{mode}]", w,
            _full_exit_died(mode))

    # A/B — the rest, live only
    w = _expired_stop(True)
    add("a5_0935_refresh_expired_stop_re_placed", w, _refresh("Morning"))
    w = _expired_stop(True); _breach(w)
    add("a6_0935_refresh_refused_in_session_sells", w, _refresh("Morning"))
    w = _expired_stop(False); w.place_errors = [Exception(OTHER) for _ in range(8)]
    add("a7_1620_refresh_other_refusal_after_hours_is_naked", w, _refresh("post-close"))
    w = _live_stop(True)
    add("b4_raise_refused_in_session_goes_through_update_stop_and_sells", w,
        _then(w, place_errors=_breaches(6)), _raise(w))
    w = _live_stop(False)
    add("b5_two_evenings_deferred_the_latest_level_is_made", w,
        _raise(w), _raise(w, target=62.25), _session(w, True), _refresh("Morning"))
    w = _live_stop(False)
    add("b6_a_later_real_move_supersedes_the_deferral", w,
        _raise(w), _raise(w, target=59.0, source="breakeven", refused=False),
        _session(w, True), _refresh("Morning"))
    w = _live_stop(False)
    add("b7_no_retry_at_1620_after_hours", w, _raise(w), _refresh("post-close"))
    w = _live_stop(False)
    add("b8_no_retry_at_0935_on_a_closed_day", w, _raise(w), _refresh("Morning"))
    w = _live_stop(False)
    add("b9_no_retry_at_the_post_close_pass_even_in_session", w,
        _raise(w), _session(w, True), _refresh("post-close"))
    w = _live_stop(False)
    add("b10_retry_that_leaves_no_stop_is_paged", w,
        _raise(w), _then(w, regular_session=True, replace_errors=_helds(1),
                         place_errors=_helds(8)), _refresh("Morning"))
    w = _live_stop(False)
    add("b11_depth_trail_source_is_replayed", w,
        _raise(w, source="depth_trail"), _session(w, True), _refresh("Morning"))
    w = _live_stop(False)
    _trade(w, tid=402, ticker="ZZZ", stop_id="stop-z", stop_price=20.0, account_mode="paper")
    _position(w, "ZZZ", 10, 0)
    _bstop(w, "stop-z", "ZZZ", 10, 20.0)
    add("b12_two_trades_two_accounts_only_the_deferred_one_is_retried", w,
        _raise(w), _session(w, True), _refresh("Morning"))
    for later in RAISE_ENDERS:
        w = _live_stop(False)
        add(f"b20_raise_superseded_by[{later}]", w,
            _raise(w), _seed(w, later, new_stop_price=59.0), _session(w, True),
            _refresh("Morning"))
    for moved in (True, False):
        w = _live_stop(False)
        add(f"b21_raise_and_breakout_stop_to_fill[moved={moved}]", w,
            _raise(w), _seed(w, "breakout_pp_stop_to_fill_after_third", moved=moved),
            _session(w, True), _refresh("Morning"))
    for later in RAISE_NOT_ENDERS:
        w = _live_stop(False)
        add(f"b22_raise_not_superseded_by[{later}]", w,
            _raise(w), _seed(w, later, stop_price=58.0, stop_target=58.0),
            _session(w, True), _refresh("Morning"))
    w = _live_stop(False)
    add("b23_another_trades_move_does_not_supersede", w,
        _raise(w), _seed(w, "stop_updated", tid=999, ticker="ZZZ"), _session(w, True),
        _refresh("Morning"))
    w = _live_stop(False)
    add("b24_a_row_without_a_trade_id_is_skipped", w,
        _raise(w), _seed(w, "stop_updated", tid=None), _session(w, True), _refresh("Morning"))

    # C — the rest
    w = _no_stop(False); _breach(w, n=4)
    add("c3_a_later_sync_places_the_stop_at_the_same_price", w, _sync("live"), _sync("live"))
    w = _no_stop(False); w.place_errors = [Exception(OTHER) for _ in range(4)]
    add("c4_sync_orphan_other_refusal_after_hours", w, _sync("live"))
    w = _no_stop(True); _breach(w, n=6)
    add("c7_watchdog_fallback_refused_in_session_sells", w, _watchdog())
    w = _no_stop(False); _breach(w)
    add("c8_coverage_reconciler_refused_after_hours_flags", w,
        lambda: om._ensure_stop_coverage_outcome(401, "KOD", 10.0, 58.0, "magna53", "live"))
    w = _no_stop(True); _breach(w)
    add("c9_coverage_reconciler_refused_in_session_sells", w,
        lambda: om._ensure_stop_coverage_outcome(401, "KOD", 10.0, 58.0, "magna53", "live"))
    w = _dead_sale(False); w.place_errors = [Exception(BREACH)]
    add("c10_1620_refresh_re_places_after_a_deferred_dead_sale_restore", w,
        _full_exit_died(), _refresh("Post-close"))

    # D — the evening pages name the reason. The UNPROTECTED page is LIVE-ONLY
    # (`_coverage_watch_job` returns when live trading is off and checks the live book), so the
    # paper d1 variants pin "a paper deferral produces no evening page" — the reason reader
    # itself is exercised by the live ones only.
    for mode in ("live", "paper"):
        for slot in ("post_close", "late", "evening"):
            w = _expired_stop(False, mode); _breach(w)
            add(f"d1_evening_page_names_the_deferral[{slot},{mode}]", w,
                _refresh("post-close"), _slot(slot))
    w = _no_stop(False); w.place_errors = [Exception("insufficient qty available")]
    add("d2_gap_with_no_deferral_pages_without_a_reason", w, _slot("post_close"))
    w = _no_stop(False); _breach(w)
    add("d3_watchdog_deferral_is_named", w,
        _seed(w, ACK_DEFERRED, stop_target=57.5), _slot("evening"))
    w = _no_stop(False); _breach(w)
    add("d4_watchdogs_own_deferral_then_the_evening_page", w, _watchdog(), _slot("evening"))
    for later in NO_STOP_ENDERS:
        w = _no_stop(False); _breach(w)
        add(f"d5_deferral_ended_by[{later}]", w,
            _seed(w, SALE_DEFERRED, stop_price=58.0, site="order_manager.update_stop"),
            _seed(w, later, new_stop_id="stop-9"), _slot("evening"))
    for later in NO_STOP_NOT_ENDERS:
        w = _no_stop(False); _breach(w)
        add(f"d6_deferral_not_ended_by[{later}]", w,
            _seed(w, SALE_DEFERRED, stop_price=58.0, site="order_manager.update_stop"),
            _seed(w, later, new_stop_price=61.5, moved=True), _slot("evening"))
    w = _no_stop(False); _breach(w)
    add("d7_a_deferred_raise_alone_is_never_the_reason", w,
        _seed(w, RAISE_DEFERRED, new_stop_price=61.5, old_stop_price=58.0), _slot("evening"))
    w = _no_stop(False); _breach(w)
    add("d8_another_trades_deferral_is_not_borrowed", w,
        _seed(w, SALE_DEFERRED, tid=999, ticker="ZZZ", stop_price=12.0), _slot("evening"))
    w = _no_stop(False); _breach(w)
    add("d9_the_newer_of_two_deferrals_gives_the_price", w,
        _seed(w, SALE_DEFERRED, stop_price=58.0), _seed(w, ACK_DEFERRED, stop_target=57.5),
        _slot("evening"))
    w = _no_stop(False); _breach(w)
    add("d10_a_deferral_row_without_a_price_gives_no_reason", w,
        _seed(w, SALE_DEFERRED), _slot("evening"))

    # E — the rest
    w = _dead_sale(False); w.place_errors = [Exception(OTHER)]
    add("e7_dead_full_exit_other_refusal_after_hours", w, _full_exit_died())
    w = _partial(False); w.place_errors = [Exception(OTHER) for _ in range(4)]
    add("e8_partial_restore_other_refusal_after_hours", w, _partial_died())
    return out


# ── capture ───────────────────────────────────────────────────────────────────────────────────

def _result(r):
    if r is om.STOP_SOLD_AT_MARKET or r is om.STOP_BREACH_SALE_DEFERRED:
        return {"truthy": bool(r), "sold_at_market": r is om.STOP_SOLD_AT_MARKET,
                "sale_deferred": r is om.STOP_BREACH_SALE_DEFERRED}
    if isinstance(r, om.CoverageOutcome):
        return {"status": r.status, "message": r.message, "reason": r.reason}
    return H._jsonable(r)


def _audit(a):
    detail = a.get("detail") or ""
    try:
        detail = json.loads(detail)
    except ValueError:
        pass
    if isinstance(detail, dict) and "at_et" in detail:
        from datetime import datetime
        datetime.fromisoformat(detail["at_et"])          # a real ET stamp — then masked (wall clock)
        detail["at_et"] = "<wall clock>"
    return {"event_type": a["event_type"], "summary": a["summary"], "detail": detail}


async def _capture(w, steps) -> dict:
    import agents.market_intelligence.broker as broker_pkg
    name = "agents.market_intelligence.broker.alpaca_client"
    before = (getattr(broker_pkg, "alpaca_client", None), sys.modules.get(name))
    broker_pkg.alpaca_client = sys.modules[name] = om.alpaca
    env = {k: os.environ.get(k) for k in ("STOP_ACK_TIMEOUT_GATE_ENABLED", "DRAWDOWN_BREAKER_PHASE")}
    os.environ["STOP_ACK_TIMEOUT_GATE_ENABLED"] = "true"
    os.environ["DRAWDOWN_BREAKER_PHASE"] = "shadow"
    audit_sql: list[str] = []
    real_query = H.FakeConn._audit_query

    def _recording(self, kind, s, args):
        if s.startswith("SELECT"):
            audit_sql.append(s)
        return real_query(self, kind, s, args)

    H.FakeConn._audit_query = _recording
    real_sleep_s = om._RESTORE_RETRY_SLEEP_S
    om._RESTORE_RETRY_SLEEP_S = 0.0
    undo = H._install(w)
    results, raised = [], None
    try:
        for step in steps:
            results.append(_result(await step()))
    except Exception as e:                # noqa: BLE001 — recorded, compared like a return value
        raised = f"{type(e).__name__}: {e}"
    finally:
        H._uninstall(undo)
        om._RESTORE_RETRY_SLEEP_S = real_sleep_s
        H.FakeConn._audit_query = real_query
        broker_pkg.alpaca_client, sys.modules[name] = before
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return {"results": results, "raised": raised, "broker_calls": w.calls,
            "audits": [_audit(a) for a in w.audits], "pages": w.pages,
            "book_after": H._snapshot(w),
            "broker_orders_after": H._jsonable(w.broker_orders),
            "audit_log_reads": audit_sql, "unknown_sql": sorted(set(w.unknown))}


def _dump(cap: dict) -> str:
    return json.dumps(cap, indent=1, sort_keys=True, ensure_ascii=False, default=str)


SCENARIO_NAMES = sorted(_scenarios())


@pytest.fixture(scope="module")
def golden() -> dict:
    if os.environ.get("APOLLO_730_REGEN") == "1":
        return {}
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


@pytest.mark.asyncio
@pytest.mark.parametrize("name", SCENARIO_NAMES)
async def test_path_is_byte_identical_to_the_golden(name, golden):
    w, steps = _scenarios()[name]
    got = json.loads(_dump(await _capture(w, steps)))
    assert got["unknown_sql"] == [], got["unknown_sql"]
    if os.environ.get("APOLLO_730_REGEN") == "1":
        _REGEN[name] = got
        return
    assert name in golden, f"{name}: not in the golden — regenerate deliberately, in its own commit"
    want = golden[name]
    for part in sorted(set(want) | set(got)):
        assert got.get(part) == want.get(part), (
            f"{name}: {part} differs from the pre-refactor golden\n"
            f"--- golden\n{_dump(want.get(part))}\n--- now\n{_dump(got.get(part))}")


_REGEN: dict = {}


def test_the_golden_covers_exactly_these_scenarios(golden):
    if os.environ.get("APOLLO_730_REGEN") == "1":
        assert sorted(_REGEN) == SCENARIO_NAMES, "regenerate with the whole file, not a subset"
        GOLDEN.write_text(_dump(_REGEN) + "\n", encoding="utf-8")
        return
    assert sorted(golden) == SCENARIO_NAMES


# ── the golden must be able to FAIL: what each path is expected to show, stated once ──────────

# The stop placements that send NO client order id today, as {scenario: how many}: the stop-ACK
# watchdog's fallback (`scheduler._stop_ack_timeout_watchdog_job`) and the stream's partial-exit
# and dead-full-exit restores (`trade_stream._handle_cancel_or_reject`, and the first attempt of
# `order_manager._restore_stop_after_failed_exit`). They predate #730 and sit against the
# dual-account rule "mode-bound client order ids at EVERY submission site"; the golden pins them
# as they are. Every other `place_stop_order` / `replace_order` in the golden must carry an
# `apollo_{mode}_` id — a new site without one fails below.
_M = ("live", "paper")
NO_CLIENT_ORDER_ID_TODAY = {
    **{f"c5_watchdog_pre_market_defers_then_sells_at_the_open[{m}]": 3 for m in _M},
    **{f"c6_watchdog_fallback_at_the_last_stop[{m}]": 1 for m in _M},
    "c7_watchdog_fallback_refused_in_session_sells": 1,
    "d4_watchdogs_own_deferral_then_the_evening_page": 1,
    **{f"e1_partial_restore_refused_after_hours_defers[{m}]": 1 for m in _M},
    **{f"e2_partial_restore_refused_in_session_sells[{m}]": 1 for m in _M},
    **{f"e3_dead_full_exit_restore_refused_after_hours_defers[{m}]": 1 for m in _M},
    **{f"e4_dead_full_exit_restore_refused_in_session_sells[{m}]": 1 for m in _M},
    **{f"e5_dead_full_exit_background_retry_after_hours_defers[{m}]": 1 for m in _M},
    **{f"e6_dead_full_exit_background_retry_in_session_sells[{m}]": 1 for m in _M},
    "e7_dead_full_exit_other_refusal_after_hours": 1,
    "e8_partial_restore_other_refusal_after_hours": 1,
    "c10_1620_refresh_re_places_after_a_deferred_dead_sale_restore": 1,
}


def _has(cap, method):
    return [c for c in cap["broker_calls"] if c["method"] == method]


def _types(cap):
    return [a["event_type"] for a in cap["audits"]]


def test_the_golden_shows_each_ruling_and_not_its_opposite(golden):
    if not golden:
        pytest.skip("regenerating")
    for mode, prefix_word in (("live", "LIVE"), ("paper", "PAPER")):
        sold = golden[f"a1_update_stop_raise_refused_in_session_sells[{mode}]"]
        assert len(_has(sold, "close_position")) == 1 and "stop_breach_market_sale" in _types(sold)
        assert sold["results"] == [{"truthy": False, "sold_at_market": True, "sale_deferred": False}]
        deferred = golden[f"a2_update_stop_raise_refused_after_hours_defers[{mode}]"]
        assert not _has(deferred, "close_position") and SALE_DEFERRED in _types(deferred)
        assert deferred["results"] == [
            {"truthy": False, "sold_at_market": False, "sale_deferred": True}]
        assert any("No stop resting, no sale queued" in p for p in deferred["pages"])
        kept = golden[f"b1_raise_refused_after_hours_keeps_old_stop[{mode}]"]
        assert [c["method"] for c in kept["broker_calls"] if c["method"] in (
            "cancel_order", "place_stop_order", "close_position")] == []
        assert kept["book_after"]["trades"]["401"]["stop_order_id"] == "stop-1"
        assert RAISE_DEFERRED in _types(kept) and kept["results"] == [False]
        made = golden[f"b2_deferred_raise_made_at_0935[{mode}]"]
        assert made["book_after"]["trades"]["401"]["stop_price"] == 61.5
        watchdog = golden[f"c6_watchdog_fallback_at_the_last_stop[{mode}]"]
        [placed] = _has(watchdog, "place_stop_order")
        assert placed["args"]["stop_price"] == 58 != 57.5          # the last stop, not orb_low
        # dual-account: every broker call names the trade's own account
        for name, cap in golden.items():
            if name.endswith(f"[{mode}]") or name.endswith(f",{mode}]"):
                modes = {c["args"].get("account_mode") for c in cap["broker_calls"]}
                assert modes <= {mode}, (name, modes)
                assert all(prefix_word in p.split("\n")[0] or "Position Sync" in p
                           or "UNPROTECTED" in p for p in cap["pages"]), (name, cap["pages"])
    # dual-account: EVERY stop placement / replace carries its own account's client order id —
    # in every scenario, suffixed or not — except the sites named in NO_CLIENT_ORDER_ID_TODAY
    no_id: dict = {}
    for name, cap in golden.items():
        for c in cap["broker_calls"]:
            coid, call_mode = c["args"].get("client_order_id"), c["args"].get("account_mode")
            assert call_mode in ("live", "paper"), (name, c)
            if coid:
                assert coid.startswith(f"apollo_{call_mode}_"), (name, c)
            elif c["method"] in ("place_stop_order", "replace_order"):
                no_id[name] = no_id.get(name, 0) + 1
    assert no_id == NO_CLIENT_ORDER_ID_TODAY, (
        f"stop placements with no mode-bound client order id — new: "
        f"{ {n: k for n, k in no_id.items() if NO_CLIENT_ORDER_ID_TODAY.get(n) != k} }, "
        f"listed but now carrying one: {sorted(set(NO_CLIENT_ORDER_ID_TODAY) - set(no_id))}")
    for later in NO_STOP_ENDERS:
        assert not any("Why:" in p for p in golden[f"d5_deferral_ended_by[{later}]"]["pages"]), later
    for later in NO_STOP_NOT_ENDERS:
        assert any("Why:" in p for p in golden[f"d6_deferral_not_ended_by[{later}]"]["pages"]), later
    for later in RAISE_ENDERS:
        assert len(_has(golden[f"b20_raise_superseded_by[{later}]"], "replace_order")) == 1, later
    for later in RAISE_NOT_ENDERS:
        assert len(_has(golden[f"b22_raise_not_superseded_by[{later}]"], "replace_order")) == 2, later
    assert len(_has(golden["b21_raise_and_breakout_stop_to_fill[moved=True]"], "replace_order")) == 1
    assert len(_has(golden["b21_raise_and_breakout_stop_to_fill[moved=False]"], "replace_order")) == 2
    # the two readers' windows and lists, as sent to the database
    reads = {s for cap in golden.values() for s in cap["audit_log_reads"]}
    assert any("INTERVAL '8 hours'" in s and SALE_DEFERRED in s for s in reads)
    assert any("INTERVAL '5 days'" in s and RAISE_DEFERRED in s for s in reads)
