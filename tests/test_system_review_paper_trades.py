"""The weekly review's paper-trade block reads the paper book of mi_live_trades (2026-12-06).

It read the legacy mi_paper_trades table (last row 2026-04-14) and reported total_closed 0 every week
while breakout v1 closed paper trades. WOULD-FAIL-IF: the query goes back to mi_paper_trades, drops the
account_mode filter, or windows on something other than the close date.
"""
from datetime import date
from unittest.mock import AsyncMock

import pytest

import agents.market_intelligence.db as db
from agents.market_intelligence import system_review as sr


def _pool(rows, seen):
    class _Conn:
        async def fetch(self, sql, *args):
            seen["sql"], seen["args"] = sql, args
            return rows

    class _Acq:
        async def __aenter__(self):
            return _Conn()

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _Acq()

    return _Pool()


@pytest.mark.asyncio
async def test_reads_closed_paper_trades_from_live_trades(monkeypatch):
    seen = {}
    rows = [{"ticker": "KSS", "total_pnl": 128.0}, {"ticker": "SN", "total_pnl": -116.92},
            {"ticker": "QLYS", "total_pnl": -40.0}]
    monkeypatch.setattr(db, "get_pool", AsyncMock(return_value=_pool(rows, seen)))
    out = await sr._aggregate_paper_trades(date(2026, 11, 29))
    sql = " ".join(seen["sql"].split())
    assert "FROM mi_live_trades" in sql and "mi_paper_trades" not in sql
    assert "account_mode = $2" in sql and "status = 'closed'" in sql
    assert "pnl_attribution IS NULL" in sql
    assert "(closed_at AT TIME ZONE 'America/New_York')::date >= $1" in sql
    assert seen["args"] == (date(2026, 11, 29), db.BREAKOUT_V1_ACCOUNT_MODE)
    assert out["total_closed"] == 3
    assert out["win_rate"] == round(1 / 3, 3)
    assert out["total_pnl_dollars"] == round(128.0 - 116.92 - 40.0, 2)
    assert out["best"]["ticker"] == "KSS" and out["worst"]["ticker"] == "SN"


@pytest.mark.asyncio
async def test_empty_window_reads_zero(monkeypatch):
    monkeypatch.setattr(db, "get_pool", AsyncMock(return_value=_pool([], {})))
    out = await sr._aggregate_paper_trades(date(2026, 11, 29))
    assert out["total_closed"] == 0 and out["best"] is None
