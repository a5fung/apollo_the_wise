"""2026-12-20 (operator ruling "Fix", enforcing his 2026-11-20 ruling #728 at the two sites it
missed): the two backup stops in `trade_stream._process_entry_fill` go at the trade's OWN stop —
the row's `stop_price`, written at INSERT from the setup's signed stop rule — not at `orb_low`.

  A. a buy filled and no stop leg came back  -> audit `entry_fill_stop_remediated`
  B. the entry-fill DB UPDATE raised         -> audit `naked_position_remediation_fired`

The row below is a MAGNA53 trade: opening range 18.50–20.00, so R = 1.50 and the signed stop is
entry − 2R = 17.00. `orb_low` (18.50) is HALF that distance — a stop there is not the setup's stop.
`orb_low` is used only when the row has no stop price, and the audit row says which
(`stop_target_source`); with neither, nothing is placed and the existing pages fire.

One rule for these two sites and the stop-ACK watchdog: `broker/stop_anchor.fallback_stop_target`.
"""
import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agents.market_intelligence.broker import stop_anchor
from agents.market_intelligence.broker import trade_stream as ts
from tests.conftest import make_mock_pool

ORB_LOW, SIGNED_STOP = 18.50, 17.00
_TRADE = {"id": 41, "ticker": "TEST", "entry_shares": 100, "orb_high": 20.00, "orb_low": ORB_LOW,
          "stop_price": SIGNED_STOP, "entry_attempt": 1, "signal_type": "magna53"}


def _wire(monkeypatch, *, stop_leg, db_update_raises=False):
    pool, conn = make_mock_pool()
    conn.fetchval = AsyncMock(return_value=None)

    async def _execute(sql, *a):
        if db_update_raises and "status = 'filled'" in sql:
            raise RuntimeError("AmbiguousParameter")
    conn.execute = AsyncMock(side_effect=_execute)
    place = AsyncMock(return_value={"id": "new-stop-77", "status": "new"})
    audit = AsyncMock()
    page = AsyncMock(return_value=True)
    monkeypatch.setattr(ts.alpaca, "extract_stop_leg_id", lambda o: stop_leg)
    monkeypatch.setattr(ts.alpaca, "get_order",
                        AsyncMock(return_value=SimpleNamespace(id="entry-1", legs=None)))
    monkeypatch.setattr(ts.alpaca, "place_stop_order", place)
    monkeypatch.setattr(ts, "log_audit_event", audit)
    monkeypatch.setattr(ts, "send_telegram_message", page)
    return SimpleNamespace(pool=pool, conn=conn, place=place, audit=audit, page=page)


def _audit_rows(w, event_type):
    """[(summary, detail dict)] for one event type, whether detail was positional or keyword."""
    out = []
    for c in w.audit.await_args_list:
        if c.args[0] != event_type:
            continue
        detail = c.kwargs.get("detail", c.args[2] if len(c.args) > 2 else "{}")
        out.append((c.args[1], json.loads(detail)))
    return out


def _pages(w):
    return [c.args[0] for c in w.page.await_args_list]


async def _fill(w, trade, *, expect_raise=False, mode="live"):
    call = ts._process_entry_fill(dict(trade), SimpleNamespace(id="entry-1"), 20.00, 100.0,
                                  w.pool, mode)
    if expect_raise:
        with pytest.raises(RuntimeError, match="AmbiguousParameter"):
            await call
    else:
        await call


# ── the shared rule ───────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("stop_price,orb_low,want", [
    (17.00, 18.50, (17.00, "last_stop")),
    (Decimal("17.00"), Decimal("18.50"), (17.00, "last_stop")),          # NUMERIC columns
    (24.75, 18.50, (24.75, "last_stop")),                                # a trailed stop
    (None, 18.50, (18.50, "orb_low_no_last_stop")),
    (0, 18.50, (18.50, "orb_low_no_last_stop")),
    (0.0, None, (None, "none")),
    (None, None, (None, "none")),
])
def test_fallback_stop_target_is_the_last_stop_then_orb_low_then_nothing(stop_price, orb_low, want):
    assert stop_anchor.fallback_stop_target({"stop_price": stop_price, "orb_low": orb_low}) == want


def test_fallback_stop_target_reads_a_missing_column_as_null():
    assert stop_anchor.fallback_stop_target({"orb_low": 18.50}) == (18.50, "orb_low_no_last_stop")
    assert stop_anchor.fallback_stop_target({}) == (None, "none")


# ── A. a buy filled and no stop leg came back ─────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["live", "paper"])
async def test_missing_leg_stop_goes_at_the_trades_stop_price_not_orb_low(monkeypatch, mode):
    w = _wire(monkeypatch, stop_leg=None)
    await _fill(w, _TRADE, mode=mode)
    assert w.place.await_count == 1
    assert w.place.await_args.args == ("TEST", 100.0, SIGNED_STOP)
    assert w.place.await_args.args[2] != ORB_LOW
    kw = w.place.await_args.kwargs                      # the id / account binding is untouched
    assert set(kw) == {"account_mode", "client_order_id"} and kw["account_mode"] == mode
    assert kw["client_order_id"].startswith(f"apollo_{mode}_magna53_TEST_")
    [(summary, detail)] = _audit_rows(w, "entry_fill_stop_remediated")
    assert detail["stop_price"] == SIGNED_STOP and detail["stop_target_source"] == "last_stop"
    assert "standalone stop placed at $17.00" in summary
    # the mi_live_orders mirror row records the price actually placed
    [insert] = [c for c in w.conn.execute.await_args_list if "INSERT INTO mi_live_orders" in c.args[0]]
    assert insert.args[1:6] == (41, "new-stop-77", "TEST", 100.0, SIGNED_STOP)
    [page] = [p for p in _pages(w) if "Protective stop placed" in p]
    assert "standalone stop at $17.00 (the trade’s last stop)" in page


@pytest.mark.asyncio
@pytest.mark.parametrize("no_stop", [None, 0, 0.0])
async def test_missing_leg_stop_uses_orb_low_only_when_the_row_has_no_stop_price(monkeypatch, no_stop):
    w = _wire(monkeypatch, stop_leg=None)
    await _fill(w, {**_TRADE, "stop_price": no_stop})
    assert w.place.await_args.args == ("TEST", 100.0, ORB_LOW)
    [(_, detail)] = _audit_rows(w, "entry_fill_stop_remediated")
    assert detail["stop_price"] == ORB_LOW and detail["stop_target_source"] == "orb_low_no_last_stop"
    [page] = [p for p in _pages(w) if "Protective stop placed" in p]
    assert "opening-range low — the trade had no stop price on record" in page
    assert "last stop" not in page


@pytest.mark.asyncio
async def test_missing_leg_with_no_stop_price_and_no_orb_low_places_nothing_and_pages(monkeypatch):
    w = _wire(monkeypatch, stop_leg=None)
    await _fill(w, {**_TRADE, "stop_price": None, "orb_low": None})
    assert w.place.await_count == 0
    assert _audit_rows(w, "entry_fill_stop_remediated") == []
    [page] = [p for p in _pages(w) if "UNPROTECTED POSITION" in p]
    assert "no stop price or opening-range low on record" in page and "orb_low" not in page


@pytest.mark.asyncio
async def test_missing_leg_stop_refused_still_pages_unprotected(monkeypatch):
    w = _wire(monkeypatch, stop_leg=None)
    w.place.side_effect = RuntimeError("broker said no")
    await _fill(w, _TRADE)
    assert w.place.await_args.args == ("TEST", 100.0, SIGNED_STOP)       # tried at the signed stop
    [page] = [p for p in _pages(w) if "UNPROTECTED POSITION" in p]
    assert "stop placement failed: broker said no" in page


# ── B. the entry-fill DB UPDATE raised ────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["live", "paper"])
async def test_db_failure_fallback_goes_at_the_trades_stop_price_not_orb_low(monkeypatch, mode):
    w = _wire(monkeypatch, stop_leg="stop-leg-1", db_update_raises=True)   # leg present: A is skipped
    await _fill(w, _TRADE, expect_raise=True, mode=mode)                   # B still re-raises
    assert w.place.await_count == 1
    assert w.place.await_args.args == ("TEST", 100.0, SIGNED_STOP)
    assert w.place.await_args.args[2] != ORB_LOW
    kw = w.place.await_args.kwargs
    assert set(kw) == {"account_mode", "client_order_id"} and kw["account_mode"] == mode
    assert kw["client_order_id"].startswith(f"apollo_{mode}_magna53_TEST_")
    [(summary, detail)] = _audit_rows(w, "naked_position_remediation_fired")
    assert detail["fallback_stop_price"] == SIGNED_STOP
    assert detail["stop_target_source"] == "last_stop"
    assert detail["fallback_order_id"] == "new-stop-77" and detail["filled_qty"] == 100.0
    assert "fallback stop placed at $17.00 (last_stop)" in summary
    [page] = [p for p in _pages(w) if "NAKED POSITION REMEDIATED" in p]
    assert "fallback stop placed at $17.00 (the trade’s last stop)." in page


@pytest.mark.asyncio
@pytest.mark.parametrize("no_stop", [None, 0])
async def test_db_failure_fallback_uses_orb_low_only_when_the_row_has_no_stop_price(monkeypatch, no_stop):
    w = _wire(monkeypatch, stop_leg="stop-leg-1", db_update_raises=True)
    await _fill(w, {**_TRADE, "stop_price": no_stop}, expect_raise=True)
    assert w.place.await_args.args == ("TEST", 100.0, ORB_LOW)
    [(_, detail)] = _audit_rows(w, "naked_position_remediation_fired")
    assert detail["fallback_stop_price"] == ORB_LOW
    assert detail["stop_target_source"] == "orb_low_no_last_stop"
    [page] = [p for p in _pages(w) if "NAKED POSITION REMEDIATED" in p]
    assert "opening-range low — the trade had no stop price on record" in page


@pytest.mark.asyncio
async def test_db_failure_with_no_stop_price_and_no_orb_low_places_nothing_and_pages(monkeypatch):
    w = _wire(monkeypatch, stop_leg="stop-leg-1", db_update_raises=True)
    await _fill(w, {**_TRADE, "stop_price": None, "orb_low": None}, expect_raise=True)
    assert w.place.await_count == 0
    assert _audit_rows(w, "naked_position_remediation_fired") == []
    [(summary, detail)] = _audit_rows(w, "naked_position_remediation_failed")
    assert "no stop price or opening-range low" in summary and "orb_low" not in summary
    assert detail["trade_id"] == 41
    [page] = [p for p in _pages(w) if "NAKED + NO STOP ANCHOR" in p]
    assert "No stop price or opening-range low on record" in page and "orb_low" not in page


@pytest.mark.asyncio
async def test_db_failure_fallback_refused_still_pages_critical_and_reraises(monkeypatch):
    w = _wire(monkeypatch, stop_leg="stop-leg-1", db_update_raises=True)
    w.place.side_effect = ValueError("broker said no")
    await _fill(w, _TRADE, expect_raise=True)
    assert w.place.await_args.args == ("TEST", 100.0, SIGNED_STOP)
    [(summary, _)] = _audit_rows(w, "naked_position_remediation_failed")
    assert "BOTH UPDATE and fallback stop failed" in summary
    assert any("POSITION NAKED AND UNRECOVERABLE" in p for p in _pages(w))


# ── both sites read the ONE rule ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("stop_leg,db_update_raises,event,price_key", [
    (None, False, "entry_fill_stop_remediated", "stop_price"),
    ("stop-leg-1", True, "naked_position_remediation_fired", "fallback_stop_price"),
])
async def test_both_fill_sites_place_where_the_shared_rule_says(
        monkeypatch, stop_leg, db_update_raises, event, price_key):
    monkeypatch.setattr(ts, "fallback_stop_target", lambda row: (16.11, "last_stop"))
    w = _wire(monkeypatch, stop_leg=stop_leg, db_update_raises=db_update_raises)
    await _fill(w, _TRADE, expect_raise=db_update_raises)
    assert w.place.await_args.args == ("TEST", 100.0, 16.11)
    [(_, detail)] = _audit_rows(w, event)
    assert detail[price_key] == 16.11 and detail["stop_target_source"] == "last_stop"
