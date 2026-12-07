"""2026-12-07 bug fix (paper QLYS trade 2355, audit id 98158): the #687 ruling (iii) market sale
raced the stop its own caller had just cancelled.

`update_stop` cancelled the old stop, the new stop was refused twice as above the market, and
ruling (iii) sold at market ~3 s after the cancel — Alpaca refused the sale
`insufficient qty available … held_for_orders 24` because the cancel had not settled yet. 8 s later
the stop-ACK watchdog placed a 24-sh stop without trouble: the cancel HAD settled. The sale the
ruling demands never happened.

Fix: `_sell_free_shares_after_stop_breach(settle_ids=…)` — only when the caller names a stop it
just cancelled AND the sale is refused for HELD shares — waits (bounded) for that order to reach a
terminal status and the shares to read free, then retries the sale ONCE, writing a
`stop_breach_sale_retried` row with the outcome. Everything else is today's path.

WOULD-FAIL-IF: the QLYS race recurs and the retry does not happen — test 1 sees ONE
`close_position` call, a `stop_breach_sale_failed` row and a None return (exactly the 12-07 prod
reading); or the retry leaks to paths it must not touch — tests 3/4/5 see a second
`close_position` call or a `stop_breach_sale_retried` row.
"""
from __future__ import annotations

import json

import pytest

import tests._convergence_687_harness as H
from agents.market_intelligence.broker import order_manager as om
from tests._convergence_687_harness import BREACH, World, _bstop, _position, _trade

# The prod refusal, verbatim shape (12-07 15:45 ET).
HELD = ('insufficient qty available for order {"available":"0","code":40310000,'
        '"existing_qty":"24","held_for_orders":"24","message":"insufficient qty available for '
        'order"}')
# Same code, a refusal waiting cannot cure (Day A's opening-auction probe) — must NOT retry.
OPG = '{"code":40310000,"message":"opg orders must be submitted after 7:00pm"}'


async def _drive(w, *steps):
    """Same broker-module pinning as tests/test_stop_breach_extended_hours_1121.py::_drive."""
    import sys

    import agents.market_intelligence.broker as broker_pkg
    name = "agents.market_intelligence.broker.alpaca_client"
    before = (getattr(broker_pkg, "alpaca_client", None), sys.modules.get(name))
    broker_pkg.alpaca_client = sys.modules[name] = om.alpaca
    undo = H._install(w)
    try:
        return [await step() for step in steps]
    finally:
        H._uninstall(undo)
        broker_pkg.alpaca_client, sys.modules[name] = before


def _sales(w) -> list:
    return [c["args"].get("qty") for c in w.calls if c["method"] == "close_position"]


def _audits(w, event_type) -> list[dict]:
    return [json.loads(a["detail"] or "{}") for a in w.audits if a["event_type"] == event_type]


def _qlys_world(*, stop_status_reads=("pending_cancel", "canceled")):
    """A 24-sh position whose stop `stop-1` was JUST cancelled: the broker still holds all 24 (the
    cancel has not settled) and `get_order` walks through `stop_status_reads`."""
    w = World()
    w.regular_session = True
    _trade(w, tid=2355, ticker="QLYS", remaining=24, stop_id="stop-1", stop_price=100.0)
    _position(w, "QLYS", 24, 24)    # free per the broker read used for SIZING (excludes stop-1)
    _bstop(w, "stop-1", "QLYS", 24, 100.0, status="pending_cancel")
    reads = list(stop_status_reads)
    w.settle_reads = []

    def _settling_get_order(original):
        async def get_order(order_id, account_mode=None, **k):
            w.settle_reads.append((order_id, k.get("timeout")))
            if order_id == "stop-1" and reads:
                w.broker_order("stop-1")["status"] = reads.pop(0)
            return await original(order_id, account_mode=account_mode, **k)
        return get_order
    return w, _settling_get_order


async def _sell_with(w, wrap, *, exclude_ids=("stop-1",)):
    # wrap the harness's own get_order after install, so the walk is visible to the code
    async def step():
        om.alpaca.get_order = wrap(om.alpaca.get_order)
        return await om._sell_at_market_for_refused_stop(
            2355, "QLYS", "paper", stop_price=101.0, site="order_manager.update_stop",
            refusal=Exception(BREACH), exclude_ids=exclude_ids, clear_stop_pointer=True)
    [out] = await _drive(w, step)
    return out


# ── (1) the QLYS race: refused for held shares, the stop settles, the ONE retry sells ─────────

@pytest.mark.asyncio
async def test_held_refusal_after_a_cancel_waits_for_the_cancel_and_retries_once():
    w, wrap = _qlys_world()
    w.close_errors = [Exception(HELD)]
    out = await _sell_with(w, wrap)
    assert out and out[1] == 24
    assert _sales(w) == [24, 24]                       # same qty both times, exactly one retry
    assert not _audits(w, "stop_breach_sale_failed"), w.audits
    [retry] = _audits(w, om.STOP_BREACH_SALE_RETRIED_EVENT)
    assert retry["outcome"] == "ok" and retry["settle_ids"] == ["stop-1"]
    assert retry["settle_statuses"] == {"stop-1": "canceled"}
    assert "held_for_orders" in retry["first_error"]
    assert len(_audits(w, "stop_breach_market_sale")) == 1
    assert len([o for o in w.orders if o["purpose"] == "full_exit"]) == 1
    assert any("Price already below the stop" in p for p in w.pages)


# ── (2) the retry is refused too → today's failure, unchanged ──────────────────────────────────

@pytest.mark.asyncio
async def test_retry_also_refused_is_todays_failure():
    w, wrap = _qlys_world()
    w.close_errors = [Exception(HELD), Exception(HELD)]
    out = await _sell_with(w, wrap)
    assert out is None
    assert _sales(w) == [24, 24]
    [failed] = _audits(w, "stop_breach_sale_failed")          # written ONCE, today's payload
    assert failed["qty"] == 24 and failed["site"] == "order_manager.update_stop"
    [retry] = _audits(w, om.STOP_BREACH_SALE_RETRIED_EVENT)
    assert retry["outcome"] == "failed"
    assert not _audits(w, "stop_breach_market_sale")
    assert not [o for o in w.orders if o["purpose"] == "full_exit"]


# ── (3) any other refusal → no retry ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("err", [OPG, "connection reset by peer"])
async def test_other_refusals_are_not_retried(err):
    w, wrap = _qlys_world()
    w.close_errors = [Exception(err)]
    out = await _sell_with(w, wrap)
    assert out is None and _sales(w) == [24]
    assert len(_audits(w, "stop_breach_sale_failed")) == 1
    assert not _audits(w, om.STOP_BREACH_SALE_RETRIED_EVENT)


# ── (4) no just-cancelled stop named → no retry (today's path) ────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("exclude", [(), (None,)])
async def test_no_excluded_stop_means_no_retry(exclude):
    w, wrap = _qlys_world()
    w.close_errors = [Exception(HELD)]
    out = await _sell_with(w, wrap, exclude_ids=exclude)
    assert out is None and _sales(w) == [24]
    assert len(_audits(w, "stop_breach_sale_failed")) == 1
    assert not _audits(w, om.STOP_BREACH_SALE_RETRIED_EVENT)


# ── (5) the "cancelled" stop actually FILLED → the count is stale, no retry ───────────────────

@pytest.mark.asyncio
async def test_excluded_stop_that_filled_is_not_retried():
    w, wrap = _qlys_world(stop_status_reads=("filled",))
    w.close_errors = [Exception(HELD)]
    out = await _sell_with(w, wrap)
    assert out is None and _sales(w) == [24]
    assert len(_audits(w, "stop_breach_sale_failed")) == 1
    [retry] = _audits(w, om.STOP_BREACH_SALE_RETRIED_EVENT)
    assert retry["outcome"] == "skipped_stop_filled"


# ── (6) an order that never reads terminal (or is unreadable) → still ONE bounded retry ───────

@pytest.mark.asyncio
async def test_unsettled_window_still_retries_once_and_is_bounded():
    w, wrap = _qlys_world(stop_status_reads=("pending_cancel",) * 50)
    w.close_errors = [Exception(HELD)]
    out = await _sell_with(w, wrap)
    assert out and _sales(w) == [24, 24]
    # exactly the poll budget, each read with the short SDK timeout (not the 30 s default)
    assert w.settle_reads == [("stop-1", om._BREACH_SALE_SETTLE_READ_TIMEOUT_S)] * om._BREACH_SALE_SETTLE_POLLS
    [retry] = _audits(w, om.STOP_BREACH_SALE_RETRIED_EVENT)
    assert retry["outcome"] == "ok" and retry["settle_statuses"] == {"stop-1": "pending_cancel"}


# ── ruling (3)'s DIRECT callers pass no settle_ids → unchanged ────────────────────────────────

@pytest.mark.asyncio
async def test_direct_caller_default_is_unchanged():
    w, _ = _qlys_world()
    w.close_errors = [Exception(HELD)]

    async def step():
        return await om._sell_free_shares_after_stop_breach(
            2355, "QLYS", 24, "stop_hit", "paper", stop_price=101.0, site="direct", error=BREACH)
    [out] = await _drive(w, step)
    assert out is None and _sales(w) == [24]
    assert not _audits(w, om.STOP_BREACH_SALE_RETRIED_EVENT)
