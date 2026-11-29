"""#654 (2026-11-29) - the flag failure columns follow the breakout the name MADE, including after the pivot
re-anchors to the breakout day (KOD: TRIGGERED 11-24, pivot re-anchored 11-25, close 110.38 < base_high 112.79,
failed_at stayed NULL). Telemetry only: stage/reason/score must be identical with and without the carry."""
from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import AsyncMock

import pytest

from agents.market_intelligence import db
from agents.market_intelligence import flag_detector as fd
from tests.conftest import make_mock_pool
from tests.test_354_flag_failure_telemetry import _append_close, _triggered_fixture


def _kod_anchor(bd, pivot):
    return {"pivot_high_date": pivot, "scan_date": bd, "base_high": 112.79,
            "base_low": 100.0, "breakout_close": 114.68}


def _bars(start, closes):
    return [{"trade_date": start + timedelta(days=i), "close": c} for i, c in enumerate(closes)]


def _base(pivot, pbf, scan):
    return {"pivot_high_date": pivot, "post_breakout_from": pbf, "scan_date": scan,
            "failed_at": None, "low_after_breakout": None, "undercut_after_breakout": None}


OLD, NEW, BD = date(2026, 11, 11), date(2026, 11, 24), date(2026, 11, 24)


def test_kod_reanchor_stamps_failure_and_low_on_both_rows():
    rows = _bars(BD, [114.68, 110.38])                        # breakout day, then 11-25 close under 112.79
    carry = {"pivot_high_date": NEW, "failed_at": None, "low_after_breakout": None,
             "undercut_after_breakout": None, "anchors": [_kod_anchor(BD, OLD)]}
    b = _base(NEW, OLD, rows[-1]["trade_date"])
    fd._apply_failure_telemetry(b, rows, 1, carry, 110.38)
    assert b["failed_at"] == date(2026, 11, 25)
    assert b["low_after_breakout"] == 110.38
    assert b["undercut_after_breakout"] is False
    # 11-27 row: carry holds the stamp; close 111.51 does not raise the recorded low
    rows2 = rows + [{"trade_date": date(2026, 11, 27), "close": 111.51}]
    carry2 = {**carry, "failed_at": date(2026, 11, 25), "low_after_breakout": 110.38}
    b2 = _base(NEW, OLD, date(2026, 11, 27))
    fd._apply_failure_telemetry(b2, rows2, 2, carry2, 111.51)
    assert b2["failed_at"] == date(2026, 11, 25) and b2["low_after_breakout"] == 110.38


def test_missed_night_is_exact_from_bars():
    rows = _bars(BD, [114.68, 110.38, 113.0])               # 11-25 dip, no row stored; 11-26 recovered
    carry = {"pivot_high_date": NEW, "anchors": [_kod_anchor(BD, OLD)]}
    b = _base(NEW, OLD, rows[-1]["trade_date"])
    fd._apply_failure_telemetry(b, rows, 2, carry, 113.0)
    assert b["failed_at"] == date(2026, 11, 25) and b["low_after_breakout"] == 110.38


def test_success_case_stays_null():
    rows = _bars(BD, [114.68, 116.0, 115.0])
    carry = {"pivot_high_date": NEW, "anchors": [_kod_anchor(BD, OLD)]}
    b = _base(NEW, OLD, rows[-1]["trade_date"])
    fd._apply_failure_telemetry(b, rows, 2, carry, 115.0)
    assert b["failed_at"] is None and b["undercut_after_breakout"] is False
    assert b["low_after_breakout"] == 114.68


def test_unrelated_new_base_inherits_nothing():
    rows = _bars(BD, [114.68, 90.0])
    carry = {"pivot_high_date": OLD, "failed_at": date(2026, 11, 25),
             "low_after_breakout": 80.0, "undercut_after_breakout": True,
             "anchors": [_kod_anchor(BD, OLD)]}
    b = _base(date(2026, 12, 1), date(2026, 10, 1), date(2026, 11, 25))   # neither pivot nor pbf matches
    fd._apply_failure_telemetry(b, rows, 1, carry, 90.0)
    assert (b["failed_at"], b["low_after_breakout"], b["undercut_after_breakout"]) == (None, None, None)


def test_undercut_from_bars():
    rows = _bars(BD, [114.68, 99.0])
    carry = {"pivot_high_date": NEW, "anchors": [_kod_anchor(BD, OLD)]}
    b = _base(NEW, OLD, rows[-1]["trade_date"])
    fd._apply_failure_telemetry(b, rows, 1, carry, 99.0)
    assert b["undercut_after_breakout"] is True


def test_through_compute_flag_metrics_reanchor_and_byte_identical_stage(monkeypatch):
    """Real compute_flag_metrics, post_breakout_from forced to a breakout pivot that is NOT today's pivot (the
    re-anchored case); stage/reason/score identical with and without the carry."""
    rows, d0, di, day0 = _triggered_fixture()
    other = date(2026, 1, 2)                                 # the breakout's pivot, distinct from today's pivot
    anchor = {"pivot_high_date": other, "scan_date": day0["scan_date"], "base_high": day0["base_high"],
              "base_low": day0["base_low"], "breakout_close": day0["breakout_close"]}
    rows1 = _append_close(rows, d0, di, day0["base_high"] * 0.9)           # closes back under the level
    monkeypatch.setattr(fd, "_post_breakout_state", lambda *a, **k: (other, 1))
    kw = dict(ticker="TST", recent_stages=["TRIGGERED"] * 5,
              prior_pivot_date=day0["pivot_high_date"], prior_pivot_high=day0["pivot_high_price"])
    with_c = fd.compute_flag_metrics(rows1, prior_failure={"pivot_high_date": day0["pivot_high_date"],
                                                           "anchors": [anchor]}, **kw)
    without = fd.compute_flag_metrics(rows1, prior_failure=None, **kw)
    assert with_c["failed_at"] == rows1[-1]["trade_date"]
    assert with_c["low_after_breakout"] == pytest.approx(day0["base_high"] * 0.9)
    assert without["failed_at"] is None
    for k in ("stage", "reason", "score", "held_from_stage", "post_breakout_from"):
        assert with_c[k] == without[k]


def test_fails_open_on_bad_carry():
    rows, d0, di, day0 = _triggered_fixture()
    out = fd.compute_flag_metrics(
        _append_close(rows, d0, di, 5.0), ticker="TST", recent_stages=["TRIGGERED"] * 5,
        prior_failure={"anchors": [{"pivot_high_date": day0["pivot_high_date"], "scan_date": "garbage",
                                    "base_high": 1, "breakout_close": 1}]})
    assert out["failed_at"] is None and out["low_after_breakout"] is None


@pytest.mark.asyncio
async def test_carry_shapes_anchors_list(monkeypatch):
    raw = ('[{"pivot_high_date": "2026-11-11", "scan_date": "2026-11-24", "base_high": 112.79, '
           '"base_low": 100.0, "breakout_close": 114.68}]')
    fake = [{"ticker": "KOD", "pivot_high_date": date(2026, 11, 24), "failed_at": None,
             "low_after_breakout": None, "undercut_after_breakout": None, "anchor_base_high": None,
             "anchor_base_low": None, "anchor_breakout_close": None, "anchor_scan_date": None,
             "anchors": raw}]
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=fake)
    monkeypatch.setattr(db, "get_pool", AsyncMock(return_value=pool))
    out = await db.get_flag_failure_carry(date(2026, 11, 25))
    a = out["KOD"]["anchors"][0]
    assert a["pivot_high_date"] == date(2026, 11, 11) and a["scan_date"] == date(2026, 11, 24)
    assert a["breakout_close"] == pytest.approx(114.68)
