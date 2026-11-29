"""#730 (3) — `order_manager.StopMoveResult` replaces the two falsy sentinel classes.

The contract that must not move: truthiness means "a stop was placed" and nothing else; the two
module singletons keep their names, repr and identity (callers and ~20 test files use `is`); and
`update_stop` / `move_stop_price_only` still hand back the plain True / False for placed / failed.
What the callers DO with each outcome is pinned by tests/test_730_stop_deferral_golden.py.
"""
from __future__ import annotations

from unittest import mock

import pytest

from agents.market_intelligence.broker import order_manager as om

R = om.StopMoveResult


def test_only_a_placed_stop_is_truthy():
    assert bool(om.STOP_MOVE_PLACED) is True
    for falsy in (om.STOP_SOLD_AT_MARKET, om.STOP_BREACH_SALE_DEFERRED, om.STOP_MOVE_FAILED):
        assert bool(falsy) is False, falsy


def test_the_two_sentinels_keep_their_names_repr_and_kind():
    assert repr(om.STOP_SOLD_AT_MARKET) == "STOP_SOLD_AT_MARKET"
    assert repr(om.STOP_BREACH_SALE_DEFERRED) == "STOP_BREACH_SALE_DEFERRED"
    assert om.STOP_SOLD_AT_MARKET.kind == R.SOLD == "sold"
    assert om.STOP_BREACH_SALE_DEFERRED.kind == R.DEFERRED == "deferred"
    assert om.STOP_SOLD_AT_MARKET is not om.STOP_BREACH_SALE_DEFERRED


@pytest.mark.parametrize("value, kind", [
    (True, "placed"), (False, "failed"), (None, "failed"), (0, "failed"), (1, "placed"),
    (mock.MagicMock(), "placed"),              # a test double standing in for "it worked"
])
def test_of_reads_a_plain_return_by_its_truthiness(value, kind):
    assert R.of(value).kind == kind
    assert bool(R.of(value)) is bool(value)    # normalising never changes what `if moved:` sees


def test_of_returns_an_instance_unchanged():
    for instance in (om.STOP_SOLD_AT_MARKET, om.STOP_BREACH_SALE_DEFERRED, om.STOP_MOVE_PLACED,
                     om.STOP_MOVE_FAILED):
        assert R.of(instance) is instance
