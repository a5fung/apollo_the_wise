"""Weekly seeds F2(b) (operator ruling 2026-12-03 "Aligned, go"): theme members whose last close is
under $5 have ZERO effect on EP — they are left out of the EP scan's theme board, so neither the
LISTED set nor the co-movement BASKETS carry them. ONE helper
(`ep_theme_belonging.themes_without_sub_floor_members`), applied once by
`ep_detector._load_ep_theme_board`, at the EP floor `ep_detector.MIN_PREV_CLOSE` (no second literal).

Prod read 12-03: no live theme member is under $5 today, so day-one EP inputs are unchanged — pinned
here as "nothing under the floor -> the loaded board itself comes back" (identity, not a hand-built
expectation). No EP threshold moves. SSoT: docs/setups/magna53_ep.md change log 2026-12-03 (F2).
"""
from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import AsyncMock

import numpy as np
import pytest

from agents.market_intelligence import db as dbmod
from agents.market_intelligence import ep_detector
from agents.market_intelligence import ep_theme_belonging as etb

TODAY = date(2026, 12, 4)


def _theme(name, tickers, stage="Accelerating"):
    return {"name": name, "stage": stage, "tickers": list(tickers), "score": 60.0}


BOARD = [
    _theme("Quantum Pure-Plays", ["QNT", "IONQ", "RGTI", "QBTS", "LAES"]),       # LAES under $5
    _theme("Grid Storage", ["FLNC", "EOSE", "NRGV"], stage="Nascent"),           # EOSE under $5
    _theme("Old Theme", ["AAA", "BBB", "CCC"], stage="Fading"),                  # never read by EP
]
LAST = {"QNT": 44.0, "IONQ": 40.0, "RGTI": 25.0, "QBTS": 22.0, "LAES": 3.53,
        "FLNC": 12.0, "EOSE": 4.10, "NRGV": 5.00, "AAA": 1.0}


@pytest.fixture(autouse=True)
def _clean():
    etb._reset_cache()
    yield
    etb._reset_cache()


# ═══ the pure rule ════════════════════════════════════════════════════════════════════════════

def test_a_sub_floor_member_leaves_every_theme_the_ep_scan_reads_and_only_those():
    out, dropped = etb.drop_sub_floor_members(BOARD, LAST, ep_detector.MIN_PREV_CLOSE)
    by = {t["name"]: t["tickers"] for t in out}
    assert by["Quantum Pure-Plays"] == ["QNT", "IONQ", "RGTI", "QBTS"]
    assert by["Grid Storage"] == ["FLNC", "NRGV"]          # Nascent baskets are read too; $5.00 stays
    assert by["Old Theme"] == ["AAA", "BBB", "CCC"]        # Fading: no EP reader, untouched
    assert dropped == {"LAES": 3.53, "EOSE": 4.10}
    assert BOARD[0]["tickers"][-1] == "LAES"               # the loaded board is never mutated


def test_a_member_with_no_close_is_kept_and_nothing_under_the_floor_returns_the_same_list():
    board = [_theme("Q", ["QNT", "NEWCO"])]
    out, dropped = etb.drop_sub_floor_members(board, {"QNT": 44.0}, ep_detector.MIN_PREV_CLOSE)
    assert out is board and dropped == {}


# ═══ the EP scan's board (both readers) ═══════════════════════════════════════════════════════

def _wire(monkeypatch, board, last):
    monkeypatch.setattr(dbmod, "get_active_themes", AsyncMock(return_value=board))
    fetch = AsyncMock(return_value=dict(last))
    monkeypatch.setattr(etb, "fetch_last_closes", fetch)
    audits = AsyncMock()
    monkeypatch.setattr(ep_detector, "log_audit_event", audits)
    return fetch, audits


def _closes_for(tickers, start, end):
    """A deterministic random walk per ticker over every weekday in [start, end)."""
    days, d = [], start
    while d < end:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    out = {}
    for t in tickers:
        rng = np.random.default_rng(sum(map(ord, t)))
        px = 20.0 * np.exp(np.cumsum(rng.normal(0, 0.02, len(days))))
        out[t] = {dd: float(p) for dd, p in zip(days, px)}
    return out


@pytest.mark.asyncio
async def test_a_sub_5_member_is_absent_from_the_listed_set_and_from_every_basket(monkeypatch):
    _wire(monkeypatch, [dict(t) for t in BOARD], LAST)
    themes, listed = await ep_detector._load_ep_theme_board(TODAY)
    assert "LAES" not in listed and {"QNT", "IONQ", "RGTI", "QBTS"} <= listed
    asked: list[set] = []

    async def _fetch_closes(tickers, start, end):
        syms = {(t or "").upper() for t in tickers}
        asked.append(syms)
        data = _closes_for(sorted(syms), start, end)
        return data, sum(len(v) for v in data.values())
    monkeypatch.setattr(etb, "fetch_closes", _fetch_closes)
    ctx = await etb.prepare_basket_context(themes, TODAY)
    assert asked and not ({"LAES", "EOSE"} & asked[0])               # their returns are never read
    members = {m for bk in ctx.baskets for m in bk.members}
    assert {"QNT", "IONQ", "RGTI", "QBTS"} <= members
    assert not ({"LAES", "EOSE"} & members)
    assert "LAES" not in ctx.listed_paying


@pytest.mark.asyncio
async def test_f2_is_a_no_op_when_no_member_is_under_5(monkeypatch):
    """The 12-03 prod board: nothing under $5. The board the scan reads IS the loaded list, and the
    listed set equals the one an identity filter produces (the pre-F2 read)."""
    board = [_theme("Q", ["QNT", "IONQ", "RGTI"]), _theme("G", ["FLNC", "NRGV"], stage="Mainstream")]
    _wire(monkeypatch, board, {t: 30.0 for t in ("QNT", "IONQ", "RGTI", "FLNC", "NRGV")})
    themes, listed = await ep_detector._load_ep_theme_board(TODAY)
    assert themes is board

    async def _identity(th, before_date, floor):
        return th, {}
    monkeypatch.setattr(etb, "themes_without_sub_floor_members", _identity)
    pre_themes, pre_listed = await ep_detector._load_ep_theme_board(TODAY)
    assert pre_themes is board and listed == pre_listed


@pytest.mark.asyncio
async def test_the_floor_is_the_ep_floor_constant_not_a_second_literal(monkeypatch):
    _wire(monkeypatch, [_theme("Q", ["QNT", "IONQ", "RGTI"])], {"QNT": 44.0, "IONQ": 40.0, "RGTI": 25.0})
    monkeypatch.setattr(ep_detector, "MIN_PREV_CLOSE", 30.0)
    _themes, listed = await ep_detector._load_ep_theme_board(TODAY)
    assert listed == {"QNT", "IONQ"}


@pytest.mark.asyncio
async def test_a_failed_close_read_keeps_the_unfiltered_board_loudly_and_the_bonus_still_reads(monkeypatch):
    board = [dict(t) for t in BOARD]
    fetch, audits = _wire(monkeypatch, board, {})
    fetch.side_effect = RuntimeError("db down")
    themes, listed = await ep_detector._load_ep_theme_board(TODAY)
    assert themes is board and "LAES" in listed              # pre-F2 read, not an empty set
    assert [c for c in audits.await_args_list if c.args and c.args[0] == "ep_theme_sub_floor_filter_error"]


@pytest.mark.asyncio
async def test_the_close_read_runs_once_per_day_for_an_unchanged_board(monkeypatch):
    fetch, _a = _wire(monkeypatch, [dict(t) for t in BOARD], LAST)
    await ep_detector._load_ep_theme_board(TODAY)
    await ep_detector._load_ep_theme_board(TODAY)
    assert fetch.await_count == 1
    await ep_detector._load_ep_theme_board(TODAY + timedelta(days=1))
    assert fetch.await_count == 2
