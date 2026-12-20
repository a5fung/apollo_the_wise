"""Operator ruling 2026-12-20 ("yes, keep it in paper"): breakout_v1 stays in paper. The hold is recorded in
code (promotion.OPERATOR_HOLDS) so the weekly review stops asking a question he has answered. No gate or
threshold changes; an un-held strategy and parabolic_short's MANUAL_REVIEW_HOLD_REASON behave as before."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from agents.market_intelligence.strategies import promotion as promotion_mod
from agents.market_intelligence.strategies.adapters import OutcomeRow
from agents.market_intelligence.strategies.promotion import (
    MANUAL_REVIEW_HOLD_REASON, OPERATOR_HOLDS, is_operator_hold)
from agents.market_intelligence.strategies.registry import Strategy

HOLD = OPERATOR_HOLDS[("breakout_v1", "paper_to_live")]


def _strategy(sid):
    return Strategy(strategy_id=sid, name=sid, family="orb_long", phase="paper", enabled=True,
                    signal_type=sid, outcomes_table="mi_live_trades", promotion_model="unpaired_r",
                    promotion_thresholds={"paper_to_live": {"min_closed": 30, "min_median_r": None}})


def _rows(sid, n=35):
    return [OutcomeRow(strategy_id=sid, ticker="T", alert_date=date(2026, 12, 1), status="closed",
                       r_multiple=-1.0, pnl=-10.0, hold_days=3,
                       closed_at=datetime(2026, 12, 2, tzinfo=timezone.utc)) for _ in range(n)]


async def _verdict(monkeypatch, sid):
    async def _gs(_sid):
        return _strategy(sid)
    monkeypatch.setattr(promotion_mod, "get_strategy", _gs)
    return await promotion_mod.check_promotion_eligibility(sid, rows=_rows(sid))


@pytest.mark.asyncio
async def test_held_strategy_is_not_eligible_even_when_metrics_pass(monkeypatch):
    v = await _verdict(monkeypatch, "breakout_v1")
    assert v.eligible is False
    assert v.blocking_reasons == [HOLD]
    assert v.metrics["n_closed"] == 35          # metrics kept


@pytest.mark.asyncio
async def test_unheld_strategy_is_unchanged(monkeypatch):
    v = await _verdict(monkeypatch, "some_other_strategy")
    assert v.eligible is True
    assert v.blocking_reasons == []


def test_is_operator_hold_covers_both_reasons_only():
    assert is_operator_hold(MANUAL_REVIEW_HOLD_REASON)
    assert is_operator_hold(HOLD)
    assert not is_operator_hold("need 30 closed (have 9)")


def test_parabolic_short_manual_review_hold_unchanged():
    _m, blocking = promotion_mod._eval_telemetry_review([], {"review_required": True})
    assert MANUAL_REVIEW_HOLD_REASON in blocking
