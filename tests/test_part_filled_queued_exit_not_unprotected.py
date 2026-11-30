"""2026-11-30 (TENB 1579, breakout v1 PAPER): a FALSE "No stop on TENB ... unprotected" page.

The closing order for all 102 shares was queued (stop cancelled on purpose) and part-filled 81 at
the open. Books: `remaining_shares` stays 102 until the order is terminal (the stream commits a sale
only on its last fill). The coverage question compared the order's UNFILLED 21 shares against the
102 on the books and called 81 shares bare — shares that order had already sold.

The honest comparison: the shares our own live closing order has already sold are no longer held,
so they need no cover. Both readers of that question are pinned here — the stop refresh's "No stop
on X" page and the #527 coverage detector — and so is every direction a real gap could hide in.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from agents.market_intelligence import audit_invariants
from agents.market_intelligence.broker import alpaca_client
from agents.market_intelligence.broker import live_tracker as lt
from agents.market_intelligence.broker import order_manager as om
from tests.test_687_ruling2_false_unprotected_pages import _RConn, _RPool
from tests.test_position_coverage_check_527 import _live_stop, _run_coverage_check, _trade, _wire

HELD = 102


def _sale(qty=102, filled=81, status="partially_filled", order_id="sell-1", order_type="market"):
    return {"id": order_id, "side": "sell", "type": order_type, "order_class": "simple",
            "qty": qty, "filled_qty": filled, "status": status}


async def _refresh_pages(monkeypatch, open_orders, *, ours=("sell-1",), mirror_raises=False,
                         orders_raise=False):
    """The 09:35 Morning stop refresh on TENB with no stop placeable. Returns the pages sent."""
    trade = {"id": 1579, "ticker": "TENB", "remaining_shares": HELD, "stop_price": 43.26,
             "stop_order_id": None, "account_mode": "paper"}
    monkeypatch.setattr(lt, "get_pool", AsyncMock(return_value=_RPool(_RConn([trade]))))
    monkeypatch.setattr(lt, "move_stop_price_only", AsyncMock(return_value=False))
    sent: list = []
    monkeypatch.setattr(lt, "send_telegram_message",
                        AsyncMock(side_effect=lambda m, *a, **k: sent.append(m)))
    monkeypatch.setattr(lt, "log_audit_event", AsyncMock())

    async def _orders(*a, **k):
        if orders_raise:
            raise RuntimeError("broker down")
        return [dict(o) for o in open_orders]
    monkeypatch.setattr(om.alpaca, "get_open_orders", _orders)
    mirror = (AsyncMock(side_effect=RuntimeError("db down")) if mirror_raises
              else AsyncMock(return_value=set(ours)))
    monkeypatch.setattr(om, "_pending_full_exit_order_ids", mirror)
    await lt._stop_refresh(include_same_day=True, label="Morning")
    return sent


# ── the false alarm ──────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_part_filled_closing_order_is_not_paged_no_stop(monkeypatch):
    """THE BUG: 81 of 102 sold, 21 still working — every share held is in the sale."""
    assert await _refresh_pages(monkeypatch, [_sale()]) == []


@pytest.mark.asyncio
async def test_the_coverage_detector_reads_a_part_filled_closing_order_as_covered():
    ctx, audited, telegram, _ = _wire([_trade(1, "TENB", float(HELD))], {"TENB": [_sale()]},
                                      pending_full_exit_ids=["sell-1"])
    result = await _run_coverage_check(ctx)
    assert result["gaps"] == [] and result["covered"] == 1, result
    assert audited == []
    telegram.assert_not_called()


@pytest.mark.asyncio
async def test_a_part_filled_sale_beside_a_resting_stop_is_covered(monkeypatch):
    """7 of 10 queued beside a 3-share stop, 4 of the 7 sold: 6 held, 3 + 3 covering."""
    monkeypatch.setattr(om.alpaca, "get_open_orders", AsyncMock(return_value=[
        _sale(qty=7, filled=4), _live_stop("stop-1", 3)]))
    monkeypatch.setattr(om, "_pending_full_exit_order_ids", AsyncMock(return_value={"sell-1"}))
    assert await om._resting_exits_cover_position(1, "TENB", 10.0, "paper") is True


# ── a real gap must still page ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("orders, kwargs, why", [
    ([_sale(order_id="someone-else")], {}, "a part-filled sell that is not ours"),
    ([_sale(qty=50, filled=30)], {}, "our closing order is for fewer shares than are held"),
    ([_sale(status="pending_cancel")], {}, "the broker is cancelling our sale"),
    ([_sale()], {"mirror_raises": True}, "the mirror could not be read"),
    ([_sale()], {"orders_raise": True}, "the broker could not be read"),
    ([_sale(qty=34, filled=10, order_type="limit")], {"ours": ()},
     "a resting partial exit for fewer shares than held"),
    ([{"id": "oco-1", "side": "sell", "type": "limit", "order_class": "oco", "qty": 34,
       "filled_qty": 10, "status": "partially_filled"}], {"ours": ()},
     "a part-filled OCO third and no closing order: its sold shares are never subtracted"),
    ([], {}, "nothing resting at all"),
])
async def test_a_real_gap_still_pages(monkeypatch, orders, kwargs, why):
    sent = await _refresh_pages(monkeypatch, orders, **kwargs)
    assert len(sent) == 1 and "No stop on TENB" in sent[0], (why, sent)


@pytest.mark.asyncio
@pytest.mark.parametrize("orders, ours, why", [
    ([_sale(order_id="someone-else")], ["sell-1"], "not our order"),
    ([_sale(qty=50, filled=30)], ["sell-1"], "50-share sale, 102 held: 52 shares bare"),
    ([_sale(status="pending_cancel")], ["sell-1"], "sale being cancelled"),
    ([{"id": "oco-1", "side": "sell", "type": "limit", "order_class": "oco", "qty": 34,
       "filled_qty": 10, "status": "partially_filled"}], [],
     "a part-filled OCO third and no closing order"),
])
async def test_the_coverage_detector_still_reports_a_real_gap(orders, ours, why):
    ctx, _audited, telegram, _ = _wire([_trade(1, "TENB", float(HELD))], {"TENB": orders},
                                       pending_full_exit_ids=ours)
    result = await _run_coverage_check(ctx)
    assert len(result["gaps"]) == 1, (why, result)
    telegram.assert_called_once()


@pytest.mark.asyncio
async def test_the_sold_shares_are_only_ever_read_from_a_live_order_of_ours():
    """What may be subtracted from the shares held: the filled part of a LIVE sell the mirror says
    is this trade's full exit. Nothing else — and `_queued_full_exit_qty` keeps its meaning."""
    with patch.object(om, "_pending_full_exit_order_ids", AsyncMock(return_value={"sell-1"})):
        assert await om._queued_full_exit_split(1, [_sale()]) == (21.0, 81.0)
        assert await om._queued_full_exit_qty(1, [_sale()]) == 21.0
        assert await om._queued_full_exit_split(1, [_sale(order_id="other")]) == (0.0, 0.0)
        assert await om._queued_full_exit_split(1, [_sale(status="pending_cancel")]) == (0.0, 0.0)
    with patch.object(om, "_pending_full_exit_order_ids",
                      AsyncMock(side_effect=RuntimeError("db down"))):
        assert await om._queued_full_exit_split(1, [_sale()]) == (0.0, 0.0)


@pytest.mark.asyncio
@pytest.mark.parametrize("cum_filled, commits", [(81.0, 0), (102.0, 1)])
async def test_the_books_do_not_move_until_the_closing_orders_last_fill(monkeypatch, cum_filled,
                                                                        commits):
    """THE DEPENDENCY. `held = remaining_shares - sold` is honest only while a NON-terminal partial
    fill leaves the books alone. 81 of 102: nothing is committed (no finaliser, no write). 102 of
    102: the finaliser runs — and by then the broker no longer lists the order as live. If the
    stream ever commits a sale before its last fill, the subtraction hides a gap of exactly the
    sold amount — change both together."""
    from types import SimpleNamespace

    from agents.market_intelligence.broker import trade_stream as ts
    from tests.conftest import make_mock_pool

    pool, conn = make_mock_pool()
    conn.fetchrow = AsyncMock(side_effect=[
        None,                                             # not an entry / stop pointer
        {"id": 1579, "ticker": "TENB"},                   # found through the order mirror
        {"trade_id": 1579, "purpose": "full_exit", "exit_reason": "breakout_pp_stall_cut",
         "qty": 102},                                     # the terminal claim (102 of 102 only)
    ])
    conn.execute = AsyncMock()
    monkeypatch.setattr(ts, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(ts, "log_audit_event", AsyncMock())
    monkeypatch.setattr(ts, "send_telegram_message", AsyncMock())
    finalise = AsyncMock()
    monkeypatch.setattr(om, "finalize_full_exit", finalise)
    order = SimpleNamespace(id="sell-1", symbol="TENB", filled_qty=cum_filled, qty=102.0,
                            filled_avg_price=42.9, side="OrderSide.SELL", order_class="simple")
    await ts._handle_partial_fill(SimpleNamespace(order=order, qty=cum_filled), "paper")
    assert finalise.await_count == commits
    conn.execute.assert_not_awaited()
    assert conn.fetchrow.await_count == (3 if commits else 2), "a mid-order fill writes nothing"


# ── the 15:55 / 16:27 naked-position invariant already reads it right — pinned ───────────────

@pytest.mark.asyncio
async def test_the_naked_position_invariant_counts_the_whole_part_filled_sale():
    row = {"id": 1579, "ticker": "TENB", "account_mode": "paper", "remaining_shares": HELD,
           "stop_order_id": None}
    with patch.object(alpaca_client, "get_open_orders", new=AsyncMock(return_value=[_sale()])):
        out = await audit_invariants.classify_naked_positions({"offending_rows": [row]})
    assert [r["ticker"] for r in out["covered_by_exit"]] == ["TENB"] and out["real_naked"] == []
    with patch.object(alpaca_client, "get_open_orders",
                      new=AsyncMock(return_value=[_sale(qty=50, filled=30)])):
        out = await audit_invariants.classify_naked_positions({"offending_rows": [row]})
    assert [r["ticker"] for r in out["real_naked"]] == ["TENB"]
