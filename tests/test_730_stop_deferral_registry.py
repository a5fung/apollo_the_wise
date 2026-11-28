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
    "breakout_pp_stop_held_at_placement", "breakout_pp_stop_to_fill_deferred",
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
_STOP_WORDS = re.compile(r"stop|breakeven|naked")
_MONEY_PATH = ("agents/market_intelligence/broker", "agents/market_intelligence/scheduler.py")


def _audit_events_written() -> dict[str, set[str]]:
    """{event type: files} for every `log_audit_event(<name>, ...)` call on the money path whose
    name is a string literal or a module constant (a computed name cannot be resolved here)."""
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
    found: dict[str, set[str]] = {}
    for path in files:
        tree = ast.parse(path.read_text())
        local = dict(consts)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                    and isinstance(node.value.value, str):
                local.update({t.id: node.value.value for t in node.targets
                              if isinstance(t, ast.Name) and t.id.isupper()})
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and node.args):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", None)
            if name != "log_audit_event":
                continue
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                event = arg.value
            elif isinstance(arg, ast.Name) and arg.id in local:
                event = local[arg.id]
            elif isinstance(arg, ast.Attribute) and arg.attr in local:
                event = local[arg.attr]
            else:
                continue
            found.setdefault(event, set()).add(path.name)
    return found


def test_every_stop_writing_audit_event_is_in_the_registry_or_reviewed():
    # source-pin-ok: a population gate — it DERIVES the audit events the money path writes (AST)
    # so a new stop-writing event cannot be added without deciding which deferral it ends.
    written = {e: f for e, f in _audit_events_written().items() if _STOP_WORDS.search(e)}
    registry = {row.event for row in om._STOP_DEFERRAL_EVENTS}
    assert registry <= set(written), sorted(registry - set(written))   # no dead registry row
    assert not (registry & NOT_IN_THE_REGISTRY_TODAY)
    unclassified = {e: sorted(f) for e, f in written.items()
                    if e not in registry and e not in NOT_IN_THE_REGISTRY_TODAY}
    assert not unclassified, (
        f"new stop-writing audit event(s) {unclassified}: does it end a no-stop deferral (the "
        f"evening pages' reason) and/or supersede a deferred raise (the 09:35 retry)? Add a row "
        f"to order_manager._STOP_DEFERRAL_EVENTS — a deferral-semantics decision is the "
        f"operator's — or list it in NOT_IN_THE_REGISTRY_TODAY with that answer being 'neither'.")
    gone = sorted(NOT_IN_THE_REGISTRY_TODAY - set(written))
    assert not gone, f"no longer written anywhere — drop from NOT_IN_THE_REGISTRY_TODAY: {gone}"
