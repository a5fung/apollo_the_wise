"""2026-11-29 (review N5, id half): the two entry-fill protective stops in trade_stream send a
mode-bound client order id (dual-account rule: at EVERY submission site). Price, shares and
account are what they were — only the id is new."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agents.market_intelligence.broker import trade_stream as ts
from tests.conftest import make_mock_pool

_TRADE = {"id": 41, "ticker": "TEST", "entry_shares": 100, "orb_low": 18.50, "entry_attempt": 1,
          "signal_type": "magna53"}


def _wire(monkeypatch, *, stop_leg):
    pool, conn = make_mock_pool()
    conn.fetchval = AsyncMock(return_value=None)
    conn.execute = AsyncMock()
    place = AsyncMock(return_value={"id": "new-stop-77", "status": "new"})
    monkeypatch.setattr(ts.alpaca, "extract_stop_leg_id", lambda o: stop_leg)
    monkeypatch.setattr(ts.alpaca, "get_order",
                        AsyncMock(return_value=SimpleNamespace(id="entry-1", legs=None)))
    monkeypatch.setattr(ts.alpaca, "place_stop_order", place)
    monkeypatch.setattr(ts, "log_audit_event", AsyncMock())
    monkeypatch.setattr(ts, "send_telegram_message", AsyncMock(return_value=True))
    return pool, conn, place


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["live", "paper"])
@pytest.mark.parametrize("signal_type,segment", [("magna53", "magna53"), (None, "unknown")])
async def test_the_missing_leg_remediation_stop_carries_its_accounts_id(
        monkeypatch, mode, signal_type, segment):
    pool, _, place = _wire(monkeypatch, stop_leg=None)
    await ts._process_entry_fill({**_TRADE, "signal_type": signal_type},
                                 SimpleNamespace(id="entry-1"), 20.00, 100.0, pool, mode)
    assert place.await_count == 1
    assert place.await_args.args == ("TEST", 100.0, 18.50)             # price / shares unchanged
    kw = place.await_args.kwargs
    assert set(kw) == {"account_mode", "client_order_id"} and kw["account_mode"] == mode
    assert kw["client_order_id"].startswith(f"apollo_{mode}_{segment}_TEST_")


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["live", "paper"])
async def test_the_db_failure_fallback_stop_carries_its_accounts_id(monkeypatch, mode):
    pool, conn, place = _wire(monkeypatch, stop_leg="stop-leg-1")       # leg present: no remediation

    async def _execute(sql, *a):
        if "status = 'filled'" in sql:
            raise RuntimeError("AmbiguousParameter")
    conn.execute = AsyncMock(side_effect=_execute)
    with pytest.raises(RuntimeError):
        await ts._process_entry_fill(dict(_TRADE), SimpleNamespace(id="entry-1"),
                                     20.00, 100.0, pool, mode)
    assert place.await_count == 1
    assert place.await_args.args == ("TEST", 100.0, 18.50)
    kw = place.await_args.kwargs
    assert set(kw) == {"account_mode", "client_order_id"} and kw["account_mode"] == mode
    assert kw["client_order_id"].startswith(f"apollo_{mode}_magna53_TEST_")
