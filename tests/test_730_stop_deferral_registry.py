"""#730 — ONE list decides "is a stop deferral pending" (`order_manager._STOP_DEFERRAL_EVENTS`).

Before: the evening-page reader (`order_manager.stop_deferral_reasons`, 11 event types, 8 hours)
and the 09:35 retry reader (`live_tracker._deferred_stop_raises`, 6 types, 5 days) each kept their
own SQL list. Now both lists, both windows and the one "newest row per trade decides" scan are
derived from the registry. What the two readers DO is pinned by
tests/test_730_stop_deferral_golden.py (byte-identical to the pre-refactor code); this file pins
the registry itself and makes a NEW stop-writing audit event a decision somebody has to take.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from agents.market_intelligence.broker import live_tracker as lt
from agents.market_intelligence.broker import order_manager as om

ROOT = Path(__file__).resolve().parents[1]

# The membership the two hand-kept SQL lists had on 2026-11-21 (commit f687ea73), in their order.
NO_STOP_LIST_1121 = (
    "stop_breach_sale_deferred_extended_hours", "stop_ack_deferred_extended_hours", "stop_updated",
    "stop_update_retry_succeeded", "stop_coverage_repaired", "stop_coverage_adopted",
    "stop_ack_timeout_remediated", "breakeven_armed", "partial_exit_breakeven_armed",
    "stop_breach_market_sale", "stop_ack_breach_sold_at_market")
RAISE_LIST_1121 = (
    "stop_raise_deferred_extended_hours", "stop_updated", "stop_update_retry_succeeded",
    "breakeven_armed", "partial_exit_breakeven_armed", "breakout_pp_stop_to_fill_after_third")


def _norm(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def test_both_readers_lists_and_windows_come_out_of_the_registry_unchanged():
    assert om.stop_deferral_event_types(om.STOP_DEFERRAL_NO_STOP) == NO_STOP_LIST_1121
    assert om.stop_deferral_event_types(om.STOP_DEFERRAL_RAISE) == RAISE_LIST_1121
    assert _norm(om.stop_deferral_lookback_sql(om.STOP_DEFERRAL_NO_STOP)) == (
        "SELECT event_type, detail FROM mi_audit_log WHERE event_type IN ("
        + ", ".join(f"'{e}'" for e in NO_STOP_LIST_1121)
        + ") AND created_at > NOW() - INTERVAL '8 hours' ORDER BY id DESC")
    assert _norm(om.stop_deferral_lookback_sql(om.STOP_DEFERRAL_RAISE)) == (
        "SELECT event_type, detail FROM mi_audit_log WHERE event_type IN ("
        + ", ".join(f"'{e}'" for e in RAISE_LIST_1121)
        + ") AND created_at > NOW() - INTERVAL '5 days' ORDER BY id DESC")


def test_every_registry_row_is_named_once_and_does_something():
    names = [row.event for row in om._STOP_DEFERRAL_EVENTS]
    assert len(names) == len(set(names))
    for row in om._STOP_DEFERRAL_EVENTS:
        assert row.is_deferral or row.ends, row
        assert not (row.is_deferral and row.ends), row      # a deferral row never ends another kind
        assert set(row.ends) <= {om.STOP_DEFERRAL_NO_STOP, om.STOP_DEFERRAL_RAISE}, row
        assert re.fullmatch(r"[a-z0-9_]+", row.event), row  # the names go into SQL text


class _Conn:
    def __init__(self, rows):
        self.rows, self.sql = rows, []

    async def fetch(self, sql, *a):
        self.sql.append(sql)
        return list(self.rows)


def _row(event_type, detail):
    import json
    return {"event_type": event_type, "detail": detail if isinstance(detail, str) else json.dumps(detail)}


@pytest.mark.asyncio
async def test_the_newest_listed_row_per_trade_decides():
    rows = [   # newest first, as the SQL orders them
        _row("stop_updated", {"trade_id": 1}),
        _row("stop_raise_deferred_extended_hours", {"trade_id": 1, "new_stop_price": 9.0}),
        _row("stop_raise_deferred_extended_hours", {"trade_id": 2, "new_stop_price": 12.0}),
        _row("stop_raise_deferred_extended_hours", {"trade_id": 2, "new_stop_price": 11.0}),
        _row("breakout_pp_stop_to_fill_after_third", {"trade_id": 3, "moved": False}),
        _row("stop_raise_deferred_extended_hours", {"trade_id": 3, "new_stop_price": 7.0}),
        _row("breakout_pp_stop_to_fill_after_third", {"trade_id": 4, "moved": True}),
        _row("stop_raise_deferred_extended_hours", {"trade_id": 4, "new_stop_price": 7.0}),
        _row("stop_updated", "not json"),
        _row("stop_updated", {"no_trade_id": 1}),
        _row("stop_raise_deferred_extended_hours", {"trade_id": 5}),      # no target recorded
    ]
    conn = _Conn(rows)
    pending = await om.pending_stop_deferrals(conn, om.STOP_DEFERRAL_RAISE)
    assert {t: d.get("new_stop_price") for t, d in pending.items()} == {2: 12.0, 3: 7.0, 5: None}
    assert conn.sql == [om.stop_deferral_lookback_sql(om.STOP_DEFERRAL_RAISE)]
    # the 09:35 reader is the same scan, minus rows that record no target
    assert {t: d["new_stop_price"] for t, d in (await lt._deferred_stop_raises(_Conn(rows))).items()} \
        == {2: 12.0, 3: 7.0}


def test_an_unknown_kind_is_refused():
    with pytest.raises(KeyError):
        om.stop_deferral_lookback_sql("sideways")


# ── a NEW stop-writing audit event must be classified ─────────────────────────────────────────
# Every audit event the money path writes whose name says it touches a stop, and that is NOT in
# the registry: reviewed 2026-11-28 as "does not end either deferral TODAY". This is the CURRENT
# behaviour written down, not a judgment that each is right — #730 changed no deferral semantics
# (THE LINE). A new event name that is in neither place fails the test below.
NOT_IN_THE_REGISTRY_TODAY = frozenset({
    "breakeven_arm_failed", "breakeven_arm_noop", "breakeven_arm_rejected",
    "breakeven_arm_reprotect_failed", "breakeven_arm_skipped", "breakeven_arm_unverified",
    "breakout_pp_session_third_unsold_reprotected", "breakout_pp_stop_held_at_placement",
    "breakout_pp_stop_to_fill_deferred", "breakout_pp_stop_to_fill_reprotect_failed",
    "breakout_pp_third_retry_third_stopped", "breakout_v1_stop_repriced",
    "partial_exit_reprotect_failed", "position_unprotected", "position_unprotected_check_failed",
    "stop_price_replace_reprotect_failed", "stop_restore_retried", "stop_restore_retry_ended",
    "breakout_pp_stop_to_fill_failed", "breakout_pp_third_stopped_in_race",
    "breakout_v1_fill_stop_checked", "breakout_v1_fill_stop_no_leg",
    "breakout_v1_fill_stop_successor_adopted", "breakout_v1_fill_stop_unchecked",
    "breakout_v1_fill_stop_unchecked_after_close", "breakout_v1_fill_stop_unreadable",
    "breakout_v1_stop_lower_failed", "breakout_v1_stop_lower_rejected",
    "breakout_v1_stop_lower_row_moved", "breakout_v1_stop_lower_unverified",
    "breakout_v1_stop_lowered_after_fill", "dead_stop_price_preserved",
    "entry_fill_stop_remediated", "naked_alarm_suppressed_silent", "naked_position_detected",
    "naked_position_remediation_failed", "naked_position_remediation_fired",
    "partial_exit_breakeven_deferred", "partial_exit_breakeven_unverifiable",
    "partial_exit_breakeven_unverified", "partial_exit_stop_replaced",
    "partial_exit_stop_telegram_pending", "planned_sale_stop_cancel", "stop_ack_broker_covered",
    "stop_ack_broker_unreadable", "stop_ack_deferred_trade_locked", "stop_ack_remediation_failed",
    "stop_breach_sale_failed", "stop_breach_sale_skipped", "stop_cancel_by_planned_sale_silent",
    # 2026-12-07 (QLYS 2355): a diagnostic beside the sale's own terminal row
    # (`stop_breach_market_sale` / `stop_breach_sale_failed`, unchanged) — ends neither deferral.
    "stop_breach_sale_retried",
    "stop_cancel_partial_fill_committed", "stop_coverage_ambiguous", "stop_coverage_breach",
    "stop_coverage_no_price", "stop_coverage_repair_failed", "stop_coverage_retry_attempted",
    "stop_coverage_retry_deferred", "stop_exit_committed", "stop_fill_position_stays_open",
    "stop_leg_shares_netted", "stop_order_id_changed", "stop_pointer_repair_deferred",
    "stop_price_replace_fallback", "stop_price_replace_unconfirmed", "stop_processing_seen",
    "stop_refresh_failed", "stop_refresh_ran", "stop_remediation_skipped_pending_exit",
    "stop_replacement_confirmed_silent", "stop_reprotect_floor_applied", "stop_update_aborted",
    "stop_update_cancel_failed", "stop_update_failed", "stop_update_retry_triggered",
    "stop_update_started", "stuck_stop_processing_detected", "sync_gone_stop_fill_recorded",
    "time_stop_candidate",
})
_STOP_WORDS = re.compile(r"stop|breakeven|naked|protect")
_MONEY_PATH = ("agents/market_intelligence/broker", "agents/market_intelligence/scheduler.py")
# `log_audit_event` calls on the money path whose event name is COMPUTED at run time, so the scan
# below cannot read it from the source: {(file, enclosing function): every name it can write}.
# Read 2026-11-28, one by one. The names listed here are classified exactly like the ones the
# scan reads itself (a stop-word name must be in the registry or in NOT_IN_THE_REGISTRY_TODAY).
# A computed-name call in any other function fails the test below until somebody reads it and
# lists it here; so does an entry whose call is gone.
COMPUTED_EVENT_NAMES_REVIEWED = {
    # `_emit(event_type, ...)` — called only with the INGEST_* constants
    ("order_ingest.py", "_emit"): ("ingest_proposed", "ingest_reconstructed", "ingest_rejected"),
    # the two tier maps, defaulting to drawdown_state_change
    ("drawdown_breaker.py", "recompute_drawdown_state"): (
        "drawdown_watch_entered", "drawdown_reduce_entered", "drawdown_block_entered",
        "drawdown_watch_released", "drawdown_reduce_released", "drawdown_block_released",
        "drawdown_state_change"),
    # `_skip(..., audit_event=...)` inside submit_trade_entry — an ENTRY outcome
    ("entry_pipeline.py", "_skip"): (
        "orb_skipped", "orb_blocked", "orb_faded", "orb_open_below_gap_floor",
        "orb_gap_below_floor"),
    # `_RETRY_OUTCOME.get(action, "breakout_pp_third_retry_failed")`
    ("live_tracker.py", "_breakout_pp_third_retry"): (
        "breakout_pp_third_retry_sold", "breakout_pp_third_retry_third_filled",
        "breakout_pp_third_retry_third_stopped", "breakout_pp_third_retry_failed"),
    # `_audit_restore_retry(event, ...)` — the two STOP_RESTORE_* constants
    ("order_manager.py", "_audit_restore_retry"): (
        "stop_restore_retried", "stop_restore_retry_ended"),
    # f"{reason_prefix}_reprotect_failed" — reason_prefix is one of the two callers' literals
    ("order_manager.py", "_replace_stop_price_only"): (
        "breakout_pp_stop_to_fill_reprotect_failed", "stop_price_replace_reprotect_failed"),
    ("order_manager.py", "cancel_unfilled_entries"): (
        "orb_unfilled_cancelled", "eod_unfilled_cancelled"),
    ("order_manager.py", "scan_profit_triggers"): (
        "profit_trigger_fired", "profit_trigger_failed", "profit_trigger_resting"),
    # `_COVERAGE_SLOTS[slot][0]` and that name + "_repair_attempted"
    ("scheduler.py", "_coverage_watch_job"): (
        "coverage_checked_post_close", "coverage_checked_late", "coverage_verified_evening",
        "coverage_checked_post_close_repair_attempted", "coverage_checked_late_repair_attempted",
        "coverage_verified_evening_repair_attempted"),
}


def _scan_audit_calls(sources: "dict[str, str]", consts: "dict[str, str]"):
    """({event type: files}, [(file, enclosing function, line)]) for every
    `log_audit_event(<name>, ...)` call in `sources` ({file name: text}). The first result holds
    the names the source states outright: a string literal, an UPPER_CASE string constant (of
    `consts` or of any scanned file, bare or as `module.NAME`), or `A if cond else B` of those.
    The second holds the calls whose name is computed (or missing) and cannot be read here."""
    trees = {fname: ast.parse(text) for fname, text in sources.items()}
    known = dict(consts)
    for tree in trees.values():
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                    and isinstance(node.value.value, str):
                known.update({t.id: node.value.value for t in node.targets
                              if isinstance(t, ast.Name) and t.id.isupper()})

    def names(arg) -> "list[str] | None":
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            return [arg.value]
        if isinstance(arg, ast.Name) and arg.id in known:
            return [known[arg.id]]
        if isinstance(arg, ast.Attribute) and arg.attr in known:
            return [known[arg.attr]]
        if isinstance(arg, ast.IfExp):
            a, b = names(arg.body), names(arg.orelse)
            return a + b if a is not None and b is not None else None
        return None

    found: dict[str, set[str]] = {}
    unresolved: list[tuple[str, str, int]] = []
    for fname, tree in trees.items():
        def visit(node, func):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                func = node.name
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", None)
                if name == "log_audit_event":
                    arg = node.args[0] if node.args else next(
                        (k.value for k in node.keywords if k.arg == "event_type"), None)
                    got = names(arg)
                    if got is None:
                        unresolved.append((fname, func, node.lineno))
                    for event in got or ():
                        found.setdefault(event, set()).add(fname)
            for child in ast.iter_child_nodes(node):
                visit(child, func)

        visit(tree, "<module>")
    return found, unresolved


def _audit_events_written():
    consts: dict[str, str] = {}
    events_py = ROOT / "agents/market_intelligence/audit_events.py"
    for node in ast.parse(events_py.read_text()).body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            consts.update({t.id: node.value.value for t in node.targets if isinstance(t, ast.Name)})
    files: list[Path] = []
    for where in _MONEY_PATH:
        p = ROOT / where
        files += sorted(p.rglob("*.py")) if p.is_dir() else [p]
    return _scan_audit_calls({p.name: p.read_text() for p in files}, consts)


def test_every_stop_writing_audit_event_is_in_the_registry_or_reviewed():
    # source-pin-ok: a population gate — it DERIVES the audit events the money path writes (AST)
    # so a new stop-writing event cannot be added without deciding which deferral it ends.
    found, unresolved = _audit_events_written()
    # a computed event name cannot be classified from the source: every such call site must be
    # one somebody read (both directions — a listed site that no longer exists fails too)
    sites = {(fname, func) for fname, func, _line in unresolved}
    assert sites == set(COMPUTED_EVENT_NAMES_REVIEWED), (
        f"log_audit_event with a computed event name — unreviewed: "
        f"{sorted(s for s in unresolved if (s[0], s[1]) not in COMPUTED_EVENT_NAMES_REVIEWED)}; "
        f"listed but gone: {sorted(set(COMPUTED_EVENT_NAMES_REVIEWED) - sites)}. Read what names "
        f"it can write, make sure none is a stop event, then list (file, function) in "
        f"COMPUTED_EVENT_NAMES_REVIEWED.")
    for (fname, _func), listed in COMPUTED_EVENT_NAMES_REVIEWED.items():
        for event in listed:
            found.setdefault(event, set()).add(fname)
    written = {e: f for e, f in found.items() if _STOP_WORDS.search(e)}
    registry = {row.event for row in om._STOP_DEFERRAL_EVENTS}
    assert registry <= set(written), sorted(registry - set(written))   # no dead registry row
    assert not (registry & NOT_IN_THE_REGISTRY_TODAY)
    assert NOT_IN_THE_REGISTRY_TODAY <= set(written), (                # no stale reviewed name
        sorted(NOT_IN_THE_REGISTRY_TODAY - set(written)))
    unclassified = {e: sorted(f) for e, f in written.items()
                    if e not in registry and e not in NOT_IN_THE_REGISTRY_TODAY}
    assert not unclassified, (
        f"new stop-writing audit event(s) {unclassified}: does it end a no-stop deferral (the "
        f"evening pages' reason) and/or supersede a deferred raise (the 09:35 retry)? Add a row "
        f"to order_manager._STOP_DEFERRAL_EVENTS — a deferral-semantics decision is the "
        f"operator's — or list it in NOT_IN_THE_REGISTRY_TODAY with that answer being 'neither'.")


def test_the_scan_reports_a_computed_event_name_and_resolves_the_rest():
    src = (
        "LOCAL_EVENT = 'stop_local_const'\n"
        "async def literal():\n"
        "    await log_audit_event('position_unprotected', 's')\n"
        "async def constant():\n"
        "    await db.log_audit_event(LOCAL_EVENT, 's')\n"
        "    await log_audit_event(events.SHARED_EVENT, 's')\n"
        "    await log_audit_event(event_type='stop_by_keyword', summary='s')\n"
        "async def computed(name):\n"
        "    await log_audit_event(name, 's')\n"
        "    await log_audit_event(f'stop_{name}', 's')\n"
        "    def inner():\n"
        "        return log_audit_event(PICK.get(name, 'stop_x'), 's')\n")
    found, unresolved = _scan_audit_calls({"x.py": src}, {"SHARED_EVENT": "stop_shared_const"})
    assert set(found) == {"position_unprotected", "stop_local_const", "stop_shared_const",
                          "stop_by_keyword"}
    assert [(f, fn) for f, fn, _ in unresolved] == [
        ("x.py", "computed"), ("x.py", "computed"), ("x.py", "inner")]
    assert all(_STOP_WORDS.search(e) for e in found)      # 'protect' is a stop word


@pytest.mark.asyncio
async def test_the_evening_page_reasons_are_only_for_the_trades_asked_about(monkeypatch):
    rows = [_row("stop_breach_sale_deferred_extended_hours", {"trade_id": 1, "stop_price": 58.0}),
            _row("stop_ack_deferred_extended_hours", {"trade_id": 2, "stop_target": 20.0})]

    class _Pool:
        def acquire(self):
            return self

        async def __aenter__(self):
            return _Conn(rows)

        async def __aexit__(self, *a):
            return False

    async def _pool():
        return _Pool()

    monkeypatch.setattr(om, "get_pool", _pool)
    assert set(await om.stop_deferral_reasons([1, 2])) == {1, 2}      # both are pending…
    notes = await om.stop_deferral_reasons([1, 999])
    assert set(notes) == {1}                # …and a trade nobody asked about is never returned
    assert await om.stop_deferral_reasons([]) == {}


@pytest.mark.asyncio
async def test_one_kinds_scan_ignores_the_other_kinds_rows():
    # The SQL filters by kind, so production never hands the raise scan a no-stop row; if a read
    # ever did, the other kind's deferral must not be treated as ending (or being) this one.
    rows = [_row("stop_breach_sale_deferred_extended_hours", {"trade_id": 1, "stop_price": 58.0}),
            _row("stop_raise_deferred_extended_hours", {"trade_id": 1, "new_stop_price": 9.0})]
    pending = await om.pending_stop_deferrals(_Conn(rows), om.STOP_DEFERRAL_RAISE)
    assert {t: d.get("new_stop_price") for t, d in pending.items()} == {1: 9.0}
