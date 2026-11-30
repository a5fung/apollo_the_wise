"""Breakout rule variants side by side (2026-11-29) - the offline SCORER (`breakout_variant_scorer.py`, pure).

  1. a HAND-COMPUTED 3-day fixture: which names a variant may buy (filter, rank cap), who gets the slots, and each
     trade's R, worked out by hand below and asserted to the cent;
  2. PARITY: variant (a) "live as wired" against the paper book's OWN functions on the same bars -
     `breakout_v1_entry.evaluate` / `first_break` / `stop_at_fill_decision` / `narrow_of` for the entry and stop, and the
     live exit mapping built from `breakout_pp_rules` (`tests/test_breakout_pp_exit.live_replay`) for the exit. The
     scorer itself may not import `broker/` (THE LINE), so the proof lives here;
  3. the registry (a variant is DATA) and THE LINE (no broker import, pure).
"""
from __future__ import annotations

import datetime as dt
import json
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

from agents.market_intelligence import breakout_variant_scorer as sc
from agents.market_intelligence import consolidation_breakout as cb

ROOT = Path(__file__).resolve().parent.parent
D0 = dt.date(2026, 12, 1)                       # a Tuesday
DAYS = [D0 + dt.timedelta(days=k) for k in range(0, 14) if (D0 + dt.timedelta(days=k)).weekday() < 5]
LEVEL, ADR = 10.0, 0.10
NARROW = {"pass": True, "value": {"ratio": 0.4, "window": 40, "max": 0.6, "scored": True}}
NOT_NARROW = {"pass": False, "value": {"ratio": 0.8, "window": 40, "max": 0.6, "scored": True}}


def break_minutes() -> dict:
    """Opening range 09:30-09:34 high 9.90 / low 9.70 (under the 10.00 list level, so the level stays 10.00); the
    09:36 bar trades through it from 9.95 -> the fill is 10.00 at minute 6, the stop the day's low so far, 9.70
    (R = 0.30, width 3%). Nothing after it comes near the stop. Day: open 9.80, high 10.20, low 9.70, close 10.10."""
    m, o, h, l, c = [], [], [], [], []
    for k in range(390):
        if k < 5:
            bar = (9.80, 9.90, 9.70, 9.80)
        elif k == 5:
            bar = (9.80, 9.95, 9.80, 9.95)
        elif k == 6:
            bar = (9.95, 10.20, 9.90, 10.10)
        else:
            bar = (10.10, 10.15, 10.05, 10.10)
        m.append(k); o.append(bar[0]); h.append(bar[1]); l.append(bar[2]); c.append(bar[3])
    return {"m": m, "o": o, "h": h, "l": l, "c": c, "v": [1000.0] * 390}


E_BAR = {"o": 9.80, "h": 10.20, "l": 9.70, "c": 10.10, "v": 390000.0}
PRE = {"d": [], "o": [9.0] * 20, "h": [9.1] * 20, "l": [8.9] * 20, "c": [9.0] * 20, "v": [1e6] * 20}


def fwd(e: dt.date, bars: list) -> dict:
    days = [e + dt.timedelta(days=k) for k in range(1, 400) if (e + dt.timedelta(days=k)).weekday() < 5][:len(bars)]
    assert len(days) == len(bars)
    return {"d": [d.isoformat() for d in days], "o": [b[0] for b in bars], "h": [b[1] for b in bars],
            "l": [b[2] for b in bars], "c": [b[3] for b in bars], "v": [1e6] * len(bars)}


def row(ticker: str, e: dt.date, rank: int, *, bars=None, broke=True, narrow=NARROW, dv=50e6, status=None) -> dict:
    r = {"scan_date": e - dt.timedelta(days=1), "ticker": ticker, "break_date": e,
         "status": status or ("recorded" if broke else "no_break"), "broke": broke, "list_rank": rank,
         "rank_pick_model": rank, "rank_order_score": rank, "rank_dollar_volume": rank, "level": LEVEL, "adr20": ADR,
         "dollar_vol20": dv, "narrow": narrow, "e_bar": E_BAR, "minutes": None, "pre_bars": None, "fwd_bars": None,
         "fwd_n": 0}
    if r["status"] == "recorded":
        r.update(minutes=break_minutes(), pre_bars=PRE, fwd_bars=fwd(e, bars or []), fwd_n=len(bars or []))
    return r


LOSER = [(10.0, 10.1, 9.6, 9.8)]                                    # session 1 trades down through the 9.70 stop
WINNER = [(10.2, 10.6, 10.1, 10.5), (10.5, 11.0, 10.4, 10.9), (10.9, 11.3, 10.8, 11.2), (11.0, 11.0, 9.9, 10.0)]


def fixture_rows() -> list:
    d1, d2, d3 = DAYS[0], DAYS[1], DAYS[2]
    return [
        row("AAA", d1, 1, bars=LOSER), row("BBB", d1, 2, bars=WINNER), row("CCC", d1, 3, bars=WINNER),
        row("DDD", d1, 4, broke=False), row("NNN", d1, 5, bars=WINNER, narrow=NOT_NARROW),
        row("EEE", d2, 1, bars=LOSER), row("QQQQ", d2, 2, broke=False),
        row("FFF", d3, 1, bars=[]), row("GGG", d3, 2, broke=True, status="no_minutes"),
    ]


def V(**kw) -> sc.Variant:
    base = dict(key="t", label="test", filters=(("narrow_ok", "==", True),), rank_cap=2, max_slots=1,
                exit="p33_s3_t10", slippage=0.0)
    base.update(kw)
    return sc.Variant(**base)


def one(rows, v) -> dict:
    return sc.score(rows, (v,))["variants"][0]


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 1. The hand-computed fixture
# ═══════════════════════════════════════════════════════════════════════════════════════════════
class TestHandComputed:
    """Every name fills at 10.00 (minute 6) with the stop at 9.70: R = 0.30 a share.
       LOSER: session 1's low 9.60 is through the stop -> sold at 9.70 = -1.00R, held 1 session.
       WINNER (exit `p33_s3_t10`): a third at the close of session 3, 11.20 -> (11.20 - 10.00) / 3 = 0.40 a share; the
       stop moves to the fill; session 4's low 9.90 takes the rest at 10.00 (0) -> 0.40 / 0.30 = +1.3333R, held 4.
       FFF (day 3) has no bar after its breakout day: an OPEN MARK at its close 10.10 = +0.3333R, never settled."""

    def test_one_slot_top_two(self):
        s = one(fixture_rows(), V())
        # day 1: AAA (rank 1) and BBB (rank 2) break in the same minute -> AAA takes the one slot; BBB is missed.
        #        CCC is rank 3 (over the cap), NNN is not narrow, DDD did not break.
        # day 2: AAA's slot frees only AFTER day 2's session (stopped that day) -> EEE is missed.
        # day 3: the slot is free -> FFF is bought and is still open; GGG broke but has no minutes (unscorable).
        got = [(t["ticker"], t["mature"]) for t in s["trade_rows"]]
        assert got == [("AAA", True), ("FFF", False)]
        assert s["trades"] == 1 and s["open"] == 1 and s["missed_by_slots"] == 2
        assert s["r_per_trade"] == pytest.approx(-1.0) and s["total_r"] == pytest.approx(-1.0)
        assert s["win_rate"] == 0.0 and s["big_winners"] == 0
        assert s["open_mark_r"] == pytest.approx((10.10 - 10.00) / 0.30)
        assert s["counts"]["unscorable:no_minutes"] == 1
        aaa = s["trade_rows"][0]
        assert (aaa["fill"], aaa["stop"], aaa["fill_minute"], aaa["status"], aaa["sessions_held"]) == \
            (10.0, 9.70, 6, "stopped", 1)

    def test_two_slots_top_two(self):
        s = one(fixture_rows(), V(max_slots=2))
        # day 1: AAA and BBB both seat. day 2: AAA frees after the session, BBB is held -> EEE missed.
        # day 3: one slot free (BBB runs to its 4th session) -> FFF bought, open.
        assert [(t["ticker"], t["mature"]) for t in s["trade_rows"]] == [("AAA", True), ("BBB", True), ("FFF", False)]
        assert s["trades"] == 2 and s["open"] == 1 and s["missed_by_slots"] == 1
        assert s["trade_rows"][1]["r"] == pytest.approx(0.40 / 0.30)
        assert s["trade_rows"][1]["sessions_held"] == 4 and s["trade_rows"][1]["status"] == "stopped"
        assert s["total_r"] == pytest.approx(-1.0 + 0.40 / 0.30)
        assert s["r_per_trade"] == pytest.approx((-1.0 + 0.40 / 0.30) / 2)
        assert s["win_rate"] == 0.5 and s["best_r"] == pytest.approx(0.40 / 0.30)
        # sized R: the stop is 3% wide; a 20% position cap lets 0.20 x 0.03 / 0.01 = 0.6 of a 1%-risk position through
        assert s["total_r_sized"] == pytest.approx(0.6 * (-1.0 + 0.40 / 0.30))

    def test_the_position_cap_changes_sized_r_only(self):
        a, b = one(fixture_rows(), V(max_slots=2)), one(fixture_rows(), V(max_slots=2, position_cap=0.30))
        assert a["total_r"] == b["total_r"] and a["trades"] == b["trades"]
        assert b["total_r_sized"] == pytest.approx(0.9 * b["total_r"])

    def test_the_rank_cap_and_the_filter_choose_the_names(self):
        rows = fixture_rows()
        no_cap = one(rows, V(rank_cap=None, max_slots=None))
        assert [t["ticker"] for t in no_cap["trade_rows"]] == ["AAA", "BBB", "CCC", "EEE", "FFF"]      # NNN: not narrow
        original = one(rows, V(filters=(), rank_cap=None, max_slots=None))
        assert "NNN" in [t["ticker"] for t in original["trade_rows"]]
        top1 = one(rows, V(rank_cap=1, max_slots=None))
        assert [t["ticker"] for t in top1["trade_rows"]] == ["AAA", "EEE", "FFF"]
        # "eligible" scope: the top 4 of the names that PASS the filter (NNN is rank 5 on the list, 5th of 5 there)
        scoped = one(rows, V(filters=(), rank_cap=4, rank_cap_scope="eligible", max_slots=None))
        assert "NNN" not in [t["ticker"] for t in scoped["trade_rows"]]

    def test_a_blank_filter_value_never_admits_a_name(self):
        rows = fixture_rows()
        rows[0]["dollar_vol20"] = None
        s = one(rows, V(filters=(("dollar_vol20", ">=", 20e6),), rank_cap=None, max_slots=None))
        assert "AAA" not in [t["ticker"] for t in s["trade_rows"]]
        rows[1]["dollar_vol20"] = 5e6
        s = one(rows, V(filters=(("dollar_vol20", ">=", 20e6),), rank_cap=None, max_slots=None))
        assert "BBB" not in [t["ticker"] for t in s["trade_rows"]]

    def test_by_rank_takes_the_best_rank_whatever_the_minute(self):
        rows = fixture_rows()
        late = rows[0]["minutes"]                       # AAA (rank 1) breaks LATER than BBB: shift its break to minute 9
        for k in (6, 7, 8):
            late["o"][k], late["h"][k], late["l"][k], late["c"][k] = 9.95, 9.95, 9.90, 9.95
        late["o"][9], late["h"][9], late["l"][9], late["c"][9] = 9.95, 10.20, 9.90, 10.10
        first = one(rows, V())
        ranked = one(rows, V(slot_order="by_rank"))
        assert first["trade_rows"][0]["ticker"] == "BBB" and ranked["trade_rows"][0]["ticker"] == "AAA"

    def test_a_path_that_stopped_growing_frees_its_slot(self):
        """A trade whose path ended unsettled (a split cut, a delisted name: 3 quiet bars, then nothing) is an open
        mark - but it must not hold the one slot, or its ticker, for the rest of the record."""
        d1, late = DAYS[0], DAYS[8]
        quiet = [(10.1, 10.2, 10.0, 10.1)] * 3                           # never stopped, never settles
        rows = [row("CUT", d1, 1, bars=quiet), row("LATE", late, 1, bars=LOSER), row("CUT", late, 2, bars=LOSER)]
        s = one(rows, V(max_slots=1, exit="stop_only"))
        assert [(t["ticker"], t["break_date"], t["mature"]) for t in s["trade_rows"]] == \
            [("CUT", d1, False), ("LATE", late, True)]
        assert s["missed_by_slots"] == 1 and "skipped:already_held" not in s["counts"]   # CUT's re-break: slot, not ticker
        # while its bars still run THROUGH the later day, the same open trade keeps the slot
        running = [(10.1, 10.2, 10.0, 10.1)] * 8
        s2 = one([row("CUT", d1, 1, bars=running), row("LATE", late, 1, bars=LOSER)], V(max_slots=1, exit="stop_only"))
        assert [t["ticker"] for t in s2["trade_rows"]] == ["CUT"] and s2["missed_by_slots"] == 1

    def test_minutes_that_disagree_with_the_daily_bar_are_a_counted_abstain(self):
        rows = fixture_rows()
        rows[0]["e_bar"] = dict(E_BAR, h=10.50)                          # the daily high 2.9% above the minutes' high
        s = one(rows, V(rank_cap=None, max_slots=None))
        assert "AAA" not in [t["ticker"] for t in s["trade_rows"]]
        assert s["counts"]["abstain:minute_daily_mismatch"] == 1

    def test_every_variant_is_scored_on_the_same_days(self):
        res = sc.score(fixture_rows())
        assert res["n_days"] == 3 and res["first_day"] == DAYS[0] and res["last_day"] == DAYS[2]
        assert [s["key"] for s in res["variants"]] == [v.key for v in sc.REGISTRY]
        lines = sc.format_table(res)
        assert len(lines) == 1 + len(sc.REGISTRY) and all("|" not in ln for ln in lines)
        compact = sc.format_table(res, compact=True)
        assert [ln.split()[0] for ln in compact[1:]] == [v.key for v in sc.REGISTRY]

    def test_feeding_one_day_at_a_time_equals_the_whole(self):
        rows = fixture_rows()
        book = sc.Book(sc.REGISTRY)
        for d in DAYS[:3]:
            book.add_day(d, [r for r in rows if r["break_date"] == d])
        assert json.dumps(book.result(), default=str) == json.dumps(sc.score(rows), default=str)
        with pytest.raises(ValueError):
            book.add_day(DAYS[1], [])                             # oldest first, once each

    def test_rows_arriving_as_json_text_score_the_same(self):
        rows = fixture_rows()
        txt = [dict(r, **{k: (json.dumps(r[k]) if r[k] is not None else None)
                          for k in ("narrow", "e_bar", "minutes", "pre_bars", "fwd_bars")}) for r in rows]
        assert one(txt, V(max_slots=2))["total_r"] == pytest.approx(one(rows, V(max_slots=2))["total_r"])


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 1b. A slot that frees DURING the day, and a name held for it (review 2026-11-29, defect 1)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def day_minutes(break_at: int, *, stop_at=None, under_from=None, run_from=None) -> dict:
    """`break_minutes` with the break at minute `break_at` (fill 10.00, stop 9.70) and, optionally: `stop_at` = that
    minute trades down through 9.70 (a breakout-day stop-out; flat at 9.60 after); `under_from` = from that minute
    on every bar is back UNDER the level (high 9.95); `run_from` = from that minute on the stock trades at 11.50."""
    m, o, h, l, c = [], [], [], [], []
    for k in range(390):
        if k < 5:
            bar = (9.80, 9.90, 9.70, 9.80)
        elif k < break_at:
            bar = (9.80, 9.95, 9.80, 9.95)
        elif k == break_at:
            bar = (9.95, 10.20, 9.90, 10.10)
        elif stop_at is not None and k == stop_at:
            bar = (10.10, 10.10, 9.60, 9.60)
        elif stop_at is not None and k > stop_at:
            bar = (9.60, 9.65, 9.60, 9.60)
        elif under_from is not None and k >= under_from:
            bar = (9.90, 9.95, 9.85, 9.90)
        elif run_from is not None and k >= run_from:
            bar = (11.50, 11.55, 11.45, 11.50)
        else:
            bar = (10.10, 10.15, 10.05, 10.10)
        m.append(k); o.append(bar[0]); h.append(bar[1]); l.append(bar[2]); c.append(bar[3])
    return {"m": m, "o": o, "h": h, "l": l, "c": c, "v": [1000.0] * 390}


def drow(ticker: str, e: dt.date, rank: int, mins: dict, bars=None) -> dict:
    r = row(ticker, e, rank, bars=bars or [])
    r["minutes"] = mins
    r["e_bar"] = {"o": mins["o"][0], "h": max(mins["h"]), "l": min(mins["l"]), "c": mins["c"][-1], "v": 390000.0}
    return r


class TestASlotFreedDuringTheDay:
    """AAA (rank 1) fills at 10.00 in minute 6 and is stopped out the SAME day in minute 10 (9.70 = -1R): its slot is
    free from minute 11 on. One slot."""

    def aaa(self):
        return drow("AAA", DAYS[0], 1, day_minutes(6, stop_at=10))

    @pytest.mark.parametrize("exit_name", ["p33_s3_t10", "pp"])
    def test_a_later_first_break_takes_the_freed_slot(self, exit_name):
        """LATE first trades through its level in minute 20 - after the slot freed. (A release judged by DATE only
        would call the slot taken all day.)"""
        s = one([self.aaa(), drow("LATE", DAYS[0], 2, day_minutes(20))], V(exit=exit_name))
        got = [(t["ticker"], t["status"], t["fill_minute"], t["held_from_minute"]) for t in s["trade_rows"]]
        assert got == [("AAA", "stopped_day0", 6, None), ("LATE", "degraded", 20, None)]
        assert s["missed_by_slots"] == 0 and s["seated_after_hold"] == 0

    def test_a_break_in_the_stop_out_minute_itself_is_too_early(self):
        s = one([self.aaa(), drow("SAME", DAYS[0], 2, day_minutes(10, under_from=11))], V())
        assert [t["ticker"] for t in s["trade_rows"]] == ["AAA"] and s["missed_by_slots"] == 1

    @pytest.mark.parametrize("exit_name", ["p33_s3_t10", "pp"])
    def test_a_held_name_seats_when_the_slot_frees(self, exit_name):
        """The review's repro. BBB breaks in minute 7 with the slot taken (HELD) and stays above its level all day.
        Live seats it the next minute it reads a break with a slot free: minute 11, at that bar's price - it opens at
        10.10, through the level, so the fill is 10.10; the stop is the day's low through that bar, 9.70."""
        s = one([self.aaa(), drow("BBB", DAYS[0], 2, day_minutes(7))], V(exit=exit_name))
        assert [(t["ticker"], t["fill_minute"], t["held_from_minute"]) for t in s["trade_rows"]] == \
            [("AAA", 6, None), ("BBB", 11, 7)]
        bbb = s["trade_rows"][1]
        assert (bbb["fill"], bbb["stop"]) == (10.10, 9.70) and bbb["width_pct"] == pytest.approx(0.40 / 10.10)
        assert s["missed_by_slots"] == 0 and s["seated_after_hold"] == 1 and s["counts"]["seated_after_hold"] == 1

    def test_two_held_names_take_the_freed_slot_in_rank_order(self):
        """CCC (rank 2) breaks in minute 8, BBB (rank 3) a minute EARLIER, both held. At minute 11 both read a break:
        the slot goes to the better RANK (live PASS 2 sorts the minute's names by list rank), the other is missed."""
        rows = [self.aaa(), drow("BBB", DAYS[0], 3, day_minutes(7)), drow("CCC", DAYS[0], 2, day_minutes(8))]
        s = one(rows, V(rank_cap=None))
        assert [(t["ticker"], t["fill_minute"], t["held_from_minute"]) for t in s["trade_rows"]] == \
            [("AAA", 6, None), ("CCC", 11, 8)]
        assert s["missed_by_slots"] == 1 and s["seated_after_hold"] == 1
        two = one(rows, V(rank_cap=None, max_slots=2))            # with two slots BBB had one from the start
        assert [(t["ticker"], t["fill_minute"]) for t in two["trade_rows"]] == [("AAA", 6), ("BBB", 7), ("CCC", 11)]
        assert two["missed_by_slots"] == 0

    def test_a_held_name_back_under_its_level_is_not_bought(self):
        """No resting buy ahead of a break: BBB broke in minute 7 and is under its level from minute 8 on, so when
        the slot frees no bar is through the level - missed."""
        s = one([self.aaa(), drow("BBB", DAYS[0], 2, day_minutes(7, under_from=8))], V())
        assert [t["ticker"] for t in s["trade_rows"]] == ["AAA"]
        assert s["missed_by_slots"] == 1 and s["seated_after_hold"] == 0

    def test_a_held_name_too_wide_at_its_seat_is_not_bought(self):
        """BBB has run to 11.50 by the minute the slot frees: 11.50 against the 9.70 stop is 15.7% wide, over the 10%
        ADR - the one-ADR rule at THAT minute's price refuses it (live: a terminal skip, recorded as missed)."""
        s = one([self.aaa(), drow("BBB", DAYS[0], 2, day_minutes(7, run_from=9))], V())
        assert [t["ticker"] for t in s["trade_rows"]] == ["AAA"]
        assert s["missed_by_slots"] == 1 and s["counts"]["held_then_abstain:too_wide"] == 1

    def test_by_rank_does_not_re_seat(self):
        s = one([self.aaa(), drow("BBB", DAYS[0], 2, day_minutes(7))], V(slot_order="by_rank"))
        assert [t["ticker"] for t in s["trade_rows"]] == ["AAA"] and s["missed_by_slots"] == 1

    @pytest.mark.parametrize("exit_name", ["p33_s3_t10", "r2_p33_t10", "c3_p33_t10"])
    def test_a_breakout_day_stop_out_frees_the_slot_under_every_exit(self, exit_name):
        """Review 11-29: under a +2R-target exit (`r2_` / `c3_`) a breakout-day stop-out returned no exit minute, so
        the slot stayed busy to the close. AAA is stopped in minute 30; BBB first breaks in minute 60 - seated, the
        same as under the session-partial exit."""
        rows = [drow("AAA", DAYS[0], 1, day_minutes(6, stop_at=30)), drow("BBB", DAYS[0], 2, day_minutes(60))]
        s = one(rows, V(exit=exit_name))
        assert [(t["ticker"], t["status"], t["fill_minute"]) for t in s["trade_rows"]] == \
            [("AAA", "stopped_day0", 6), ("BBB", "degraded", 60)]
        assert s["missed_by_slots"] == 0

    def test_a_breakeven_stop_out_after_the_target_frees_the_slot_at_that_minute(self):
        """AAA (fill 10.00, stop 9.70, +2R = 10.60) touches 10.60 in minute 15 - a third sold, the stop moves to
        the fill - then trades down to 9.90 in minute 30: out at 10.00, ABOVE the original stop, so the walk against
        the original stop (`ent["day0"]`) never sees it. The slot is free from minute 31: BBB (first break in minute
        60) is seated; a break in minute 30 itself is too early. Under the session-partial exit AAA is still held."""
        mins = day_minutes(6)
        for k in range(15, 390):
            bar = ((10.10, 10.65, 10.05, 10.50) if k == 15 else (10.50, 10.55, 10.45, 10.50) if k < 30
                   else (10.50, 10.50, 9.90, 9.90) if k == 30 else (9.90, 9.95, 9.85, 9.90))
            mins["o"][k], mins["h"][k], mins["l"][k], mins["c"][k] = bar
        aaa = drow("AAA", DAYS[0], 1, mins)
        for exit_name in ("r2_p33_t10", "c3_p33_t10"):
            s = one([aaa, drow("BBB", DAYS[0], 2, day_minutes(60))], V(exit=exit_name))
            assert [(t["ticker"], t["status"], t["fill_minute"]) for t in s["trade_rows"]] == \
                [("AAA", "stopped_day0", 6), ("BBB", "degraded", 60)], exit_name
            assert s["trade_rows"][0]["r"] == pytest.approx((0.60 / 3) / 0.30)      # a third at +2R, the rest flat
            early = one([aaa, drow("BBB", DAYS[0], 2, day_minutes(30, under_from=31))], V(exit=exit_name))
            assert [t["ticker"] for t in early["trade_rows"]] == ["AAA"] and early["missed_by_slots"] == 1
        held = one([aaa, drow("BBB", DAYS[0], 2, day_minutes(60))], V(exit="p33_s3_t10"))
        assert [t["ticker"] for t in held["trade_rows"]] == ["AAA"] and held["missed_by_slots"] == 1

    def test_a_late_seat_does_not_share_an_exit_with_the_first_break(self):
        """Two variants on the same day: with two slots BBB is bought at its first break (minute 7, 10.00); with one
        it is seated late (minute 11, 10.10). The exits are walked from each one's OWN fill."""
        rows = [self.aaa(), drow("BBB", DAYS[0], 2, day_minutes(7), bars=WINNER)]
        res = sc.score(rows, (V(key="two", max_slots=2), V(key="one")))
        first = next(t for t in res["variants"][0]["trade_rows"] if t["ticker"] == "BBB")
        late = next(t for t in res["variants"][1]["trade_rows"] if t["ticker"] == "BBB")
        assert (first["fill"], late["fill"]) == (10.0, 10.10)
        assert first["r"] == pytest.approx(0.40 / 0.30)                     # the WINNER walk from 10.00 (above)
        # from 10.10 (R = 0.40): a third at 11.20 = 1.10 / 3; the rest at the fill -> (1.10 / 3) / 0.40
        assert late["r"] == pytest.approx((1.10 / 3) / 0.40)


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 1b-2. Position count and FUNDS (operator 11-29: "doesn't really have position # limits, although of course limit
#       by funds") - `max_exposure`
# ═══════════════════════════════════════════════════════════════════════════════════════════════
class TestPositionCountAndFunds:
    """Twelve names break on one day, one a minute from minute 6 (rank = break order). Each: fill 10.00, stop 9.70 -
    3% wide, so 1% risk asks for 33% of the account and the 20% position cap makes every position 20%."""

    def day(self, n=12, first=None):
        rows = [drow(f"T{i:02d}", DAYS[0], i + 1, day_minutes(6 + i), bars=WINNER) for i in range(n)]
        if first is not None:
            rows[0] = drow("T00", DAYS[0], 1, first)
        return rows

    def test_five_ten_and_no_limit_take_different_trades(self):
        got = {n: one(self.day(), V(rank_cap=None, max_slots=n)) for n in (5, 10, None)}
        assert [len(got[n]["trade_rows"]) for n in (5, 10, None)] == [5, 10, 12]
        assert [got[n]["missed_by_slots"] for n in (5, 10, None)] == [7, 2, 0]
        assert all(got[n]["missed_by_funds"] == 0 for n in got)                  # no funds limit on these
        assert [t["ticker"] for t in got[10]["trade_rows"]] == [f"T{i:02d}" for i in range(10)]

    @pytest.mark.parametrize("slots", [10, None])
    def test_funds_stop_the_sixth_seat_at_100_percent(self, slots):
        """Five 20% positions are the whole account: the sixth break is refused for FUNDS, not for a slot."""
        v = V(rank_cap=None, max_slots=slots, max_exposure=1.0)
        assert sc.position_share(0.03, v) == 0.20
        s = one(self.day(6), v)
        assert [t["ticker"] for t in s["trade_rows"]] == ["T00", "T01", "T02", "T03", "T04"]
        assert (s["missed_by_funds"], s["missed_by_slots"]) == (1, 0) and s["counts"]["missed_by_funds"] == 1
        free = one(self.day(6), V(rank_cap=None, max_slots=slots))               # the same day with no funds limit
        assert len(free["trade_rows"]) == 6 and free["missed_by_funds"] == 0

    def test_funds_scale_with_the_position_size(self):
        """A 10% position cap = ten positions in a 100% account, and half the account = five."""
        s = one(self.day(), V(rank_cap=None, max_slots=None, max_exposure=1.0, position_cap=0.10))
        assert (len(s["trade_rows"]), s["missed_by_funds"]) == (10, 2)
        half = one(self.day(), V(rank_cap=None, max_slots=None, max_exposure=0.5, position_cap=0.10))
        assert (len(half["trade_rows"]), half["missed_by_funds"]) == (5, 7)

    def test_a_name_held_for_funds_seats_when_a_stop_out_frees_them(self):
        """As for a slot: T00 is stopped out in minute 20, so T05 (broke in minute 11 with the account full) is
        seated at minute 21 - the same `held_from_minute` / `seated_after_hold` record."""
        s = one(self.day(6, first=day_minutes(6, stop_at=20)), V(rank_cap=None, max_slots=None, max_exposure=1.0))
        assert [(t["ticker"], t["fill_minute"], t["held_from_minute"]) for t in s["trade_rows"]][-1] == ("T05", 21, 11)
        assert (len(s["trade_rows"]), s["missed_by_funds"], s["seated_after_hold"]) == (6, 0, 1)

    def test_the_position_count_rows_are_limited_by_funds_and_nothing_else_is(self):
        capped = {v.key for v in sc.REGISTRY if v.max_exposure is not None}
        assert capped == {"h_top20_10pos", "h_top20_15pos", "h_top20_20pos", "h_live_20pos", "h_top20_nolimit",
                          "h_top20_10pos_cap10", "h_top20_15pos_cap7", "h_top20_20pos_cap5"}
        assert all(v.max_exposure == 1.0 and "limited by funds at 100% of equity" in v.note
                   for v in sc.REGISTRY if v.key in capped)
        with pytest.raises(ValueError):
            V(max_exposure=0.0)

    def test_smaller_positions_spread_the_same_funds_over_the_count(self):
        # Narrow stops: at the 20% cap the 10-position row fills at 5; the 10%-cap row seats all 10.
        reg = {v.key: v for v in sc.REGISTRY}
        n = {k: len(one(self.day(12), reg[k])["trade_rows"])
             for k in ("h_top20_10pos", "h_top20_10pos_cap10", "h_top20_20pos_cap5")}
        assert n["h_top20_10pos_cap10"] == 10 and n["h_top20_20pos_cap5"] == 12 and n["h_top20_10pos"] < 10

    def test_the_full_table_shows_the_funds_misses_and_the_compact_one_is_unchanged(self):
        res = sc.score(self.day(6), (V(rank_cap=None, max_slots=None, max_exposure=1.0),))
        full = sc.format_table(res)
        assert full[0].split()[-2:] == ["no", "$"] and full[1].split()[-1] == "1"
        assert sc.format_table(res, compact=True)[0].split() == ["variant", "n", "R/tr", "totR", "capR"]


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 1c. The horizon is the setup's registered 120 sessions, not 60 (review 2026-11-29, defect 2)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def runner(n: int, drop_at=None) -> list:
    """`n` forward sessions rising 0.5% a day from 10.20 (never near the stop or under its 10-day average); at
    session `drop_at` the close falls 15% - under every trail."""
    bars, px = [], 10.20
    for j in range(1, n + 1):
        op = px
        px = round(px * (0.85 if j == drop_at else 1.005), 4)
        bars.append((op, max(op, px) * 1.002, min(op, px) * 0.998, px))
    return bars


class TestTheHorizon:
    def test_it_is_the_setups_registered_horizon(self):
        from agents.market_intelligence import breakout_variant_recorder as rec
        assert sc.HORIZON == cb.EXIT_HORIZON == rec.FWD_SESSIONS == 120

    @pytest.mark.parametrize("exit_name", ["p33_s3_t10", "pp", "d3_p33_tspd"])
    def test_a_winner_still_running_after_60_sessions_is_not_closed_there(self, exit_name):
        """90 sessions up, the trail broken on session 80: the trade ends at ITS exit (sold at session 81's open),
        with everything it made after session 60 - never marked at session 60."""
        s = one([row("RUN", DAYS[0], 1, bars=runner(90, drop_at=80))], V(exit=exit_name))
        t = s["trade_rows"][0]
        assert t["status"] == "trailed" and t["sessions_held"] == 81 and t["mature"] is True
        assert s["closed_at_horizon"] == 0
        at_60 = one([row("RUN", DAYS[0], 1, bars=runner(61))], V(exit=exit_name))["trade_rows"][0]
        assert at_60["mature"] is False                             # 61 bars and no exit: still OPEN, not settled
        assert t["r"] > 0 and at_60["r"] > 0

    def test_a_trade_open_after_120_sessions_is_marked_there_and_counted(self):
        s = one([row("RUN", DAYS[0], 1, bars=runner(121))], V())
        t = s["trade_rows"][0]
        assert (t["status"], t["sessions_held"], t["mature"]) == ("censored", 120, True)
        assert s["trades"] == 1 and s["closed_at_horizon"] == 1
        s = one([row("RUN", DAYS[0], 1, bars=runner(120))], V())  # the 121st bar not stored yet: an open mark
        assert s["trades"] == 0 and s["open"] == 1 and s["closed_at_horizon"] == 0

    def test_a_running_trade_keeps_its_slot_past_session_60(self):
        """One slot. RUN is still open 70 sessions on: a break on that day is missed (at a 60-session horizon the
        slot had been handed back on session 61)."""
        d1 = DAYS[0]
        late = dt.date.fromisoformat(fwd(d1, runner(90))["d"][69])
        rows = [row("RUN", d1, 1, bars=runner(90, drop_at=80)), row("NEW", late, 1, bars=LOSER)]
        s = one(rows, V())
        assert [t["ticker"] for t in s["trade_rows"]] == ["RUN"] and s["missed_by_slots"] == 1


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 2. Parity: variant (a) against the paper book's own functions
# ═══════════════════════════════════════════════════════════════════════════════════════════════
A_LIVE = next(v for v in sc.REGISTRY if v.key == "a_live")


def _random_day(rng: random.Random) -> tuple:
    """A random regular-hours minute day on the cent around a 10.00 list level, and its daily bar."""
    px = round(rng.uniform(9.4, 10.3), 2)
    drift = rng.choice([-0.002, 0.0, 0.002, 0.006])
    m, o, h, l, c = [], [], [], [], []
    for k in range(390):
        if k > 20 and rng.random() < 0.03:
            continue                                         # a thin minute has no bar
        op = px
        cl = round(max(1.0, op + rng.gauss(drift, 0.03)), 2)
        hi = round(max(op, cl) + abs(rng.gauss(0, 0.02)), 2)
        lo = round(min(op, cl) - abs(rng.gauss(0, 0.02)), 2)
        m.append(k); o.append(op); h.append(hi); l.append(lo); c.append(cl)
        px = cl
    mins = {"m": m, "o": o, "h": h, "l": l, "c": c, "v": [float(rng.randint(100, 5000)) for _ in m]}
    return mins, {"o": o[0], "h": max(h), "l": min(l), "c": c[-1], "v": sum(mins["v"])}


def _live_mins(mins: dict) -> dict:
    return {k: {"open": mins["o"][i], "high": mins["h"][i], "low": mins["l"][i], "close": mins["c"][i],
                "volume": mins["v"][i]} for i, k in enumerate(mins["m"])}


class TestVariantAEqualsTheLiveFunctions:
    def test_the_registered_variant_is_the_wired_setup(self):
        from agents.market_intelligence.broker import breakout_v1_entry as be
        from agents.market_intelligence.setup_versions import BREAKOUT_V1, current_setup_version
        assert A_LIVE.entry == "orh5" and cb.OPENING_RANGE_MINUTES[A_LIVE.entry] == be.OR_MINUTES
        assert (A_LIVE.stop, A_LIVE.exit, A_LIVE.max_slots, A_LIVE.rank_cap, A_LIVE.slot_order, A_LIVE.ranking) == \
            ("lod", "pp", 5, None, "first_to_break", "list_rank")
        assert A_LIVE.filters == (("narrow_ok", "==", True),)
        assert current_setup_version(BREAKOUT_V1) in A_LIVE.note          # a new buy-rule version must revisit (a)
        assert be.VOLUME_PACE_GATE is False                               # the scorer has no volume condition either

    def test_narrow_ok_is_the_paper_books_rule(self):
        from agents.market_intelligence.broker import breakout_v1_entry as be
        cases = [NARROW, NOT_NARROW, None, {}, {"pass": "true"}, {"pass": 1}, {"pass": None}, "garbage",
                 json.dumps(NARROW), json.dumps(NOT_NARROW), {"pass": True}, {"pass": True, "value": "x"}, 7]
        for n in cases:
            assert sc.narrow_ok(n) is be.narrow_of({"narrow": n})["ok"], n

    def test_entry_and_stop_equal_evaluate_first_break_and_the_stop_at_the_fill(self):
        from agents.market_intelligence.broker import breakout_v1_entry as be
        rng = random.Random(1129)
        v0 = sc.with_slippage(A_LIVE, 0.0)
        seen = {"filled": 0, "too_wide": 0, "no_trigger": 0}
        for _ in range(400):
            mins, e_bar = _random_day(rng)
            adr = rng.choice([0.02, 0.04, 0.08])
            r = {"scan_date": D0, "ticker": "X", "break_date": DAYS[1], "level": LEVEL, "adr20": adr, "e_bar": e_bar,
                 "minutes": mins, "pre_bars": PRE, "fwd_bars": None}
            path = sc.parse_path(r)
            ent = sc.entry_for(r, path, v0)
            live = _live_mins(mins)
            if not any(k < be.OR_MINUTES for k in live):
                assert ent["reason"] == "no_opening_range_minutes"
                continue
            level = be.evaluate({k: b for k, b in live.items() if k < be.OR_MINUTES}, list_level=LEVEL, adr20=adr,
                                vol_bar=0.0, last_completed=be.OR_MINUTES - 1)["level"]
            brk = be.first_break(live, level=level, vol_bar=0.0, from_minute=be.OR_MINUTES)
            if brk is None:
                assert ent["status"] in ("no_trigger", "abstain") and ent["fill"] is None, ent
                seen["no_trigger"] += 1
                continue
            # the same level, the same break minute, the same low of the day at the fill (on the cent)
            assert ent["level"] == pytest.approx(level) and ent["fill_minute"] == brk["minute"]
            true_low = min(b["low"] for k, b in live.items() if k <= brk["minute"])
            assert ent["stop"] == pytest.approx(true_low) and brk["stop"] == pytest.approx(be.stop_from_low(true_low))
            assert abs(ent["stop"] - brk["stop"]) < 0.01 + 1e-9
            # the fill the scorer books: the level, or the break minute's open when it gapped through
            op = live[brk["minute"]]["open"]
            assert ent["fill"] == pytest.approx(level if op <= level else op)
            # the one-ADR width rule: the paper book's verdict AT THAT FILL (`stop_at_fill_decision`) is the scorer's
            dec = be.stop_at_fill_decision(fill=ent["fill"], true_low=true_low, adr20=adr, placed_stop=brk["stop"])
            if ent["stop"] >= ent["fill"]:
                assert ent["reason"] == "stop_at_or_above_fill"
            elif dec["action"] == "sell_all":
                assert (ent["status"], ent["reason"]) == ("abstain", "too_wide")
                seen["too_wide"] += 1
            else:
                assert ent["status"] == "filled" and ent["width_pct"] == pytest.approx(dec["width"])
                seen["filled"] += 1
                # and the REGISTERED variant only adds the module's slippage to that fill
                reg = sc.entry_for(r, path, A_LIVE)
                if reg["status"] == "filled":
                    assert reg["fill"] == pytest.approx(ent["fill"] * (1 + cb.ENTRY_SLIPPAGE_PCT))
                    assert reg["stop"] == ent["stop"] and reg["fill_minute"] == ent["fill_minute"]
        assert min(seen.values()) >= 10, seen                # every branch was exercised

    def test_a_held_names_seat_equals_break_this_minute_and_evaluate(self):
        """A name held for a slot that frees in minute f: the scorer seats it at `entry_for(..., from_minute=f + 1)`. The
        paper book's tick after minute k seats a held name when `break_this_minute` reads bar k through the level
        (lookback 1: the bar itself) and `evaluate` on the bars through k permits the buy. Same minute, same stop
        (the day's low through that bar), same one-ADR verdict."""
        from agents.market_intelligence.broker import breakout_v1_entry as be
        rng = random.Random(1130)
        v0 = sc.with_slippage(A_LIVE, 0.0)
        seen = {"seated": 0, "no_later_break": 0, "too_wide": 0}
        for _ in range(600):
            mins, e_bar = _random_day(rng)
            adr = rng.choice([0.02, 0.04, 0.08])
            r = {"scan_date": D0, "ticker": "X", "break_date": DAYS[1], "level": LEVEL, "adr20": adr, "e_bar": e_bar,
                 "minutes": mins, "pre_bars": PRE, "fwd_bars": None}
            path = sc.parse_path(r)
            first = sc.entry_for(r, path, v0)
            if first["status"] != "filled":
                continue
            f = rng.randint(first["fill_minute"], 388)             # the minute the slot frees (at or after the hold)
            got = sc.entry_for(r, path, v0, from_minute=f + 1)
            live = _live_mins(mins)
            want = None
            for k in range(f + 1, 390):                            # the tick after minute k: last completed = k
                upto = {j: b for j, b in live.items() if j <= k}
                brk = be.break_this_minute(upto, level=first["level"], vol_bar=0.0, last_completed=k, lookback=1)
                if brk is not None:
                    want = (k, brk, be.evaluate(upto, list_level=LEVEL, adr20=adr, vol_bar=0.0, last_completed=k))
                    break
            if want is None:
                assert (got["status"], got["fill"]) == ("no_trigger", None)
                seen["no_later_break"] += 1
                continue
            k, brk, st = want
            assert got["fill_minute"] == k and got["level"] == pytest.approx(st["level"])
            true_low = min(b["low"] for j, b in live.items() if j <= k)
            assert got["stop"] == pytest.approx(true_low) and abs(got["stop"] - st["stop"]) < 0.01 + 1e-9
            op = live[k]["open"]
            assert got["fill"] == pytest.approx(first["level"] if op <= first["level"] else op)
            if op > first["level"] or abs((first["level"] - true_low) / first["level"] - adr) < 2e-3:
                continue                                           # a gap through / a width on the line: not compared
            if st["status"] == "ok":
                assert got["status"] == "filled" and got["width_pct"] == pytest.approx(st["width"], abs=2e-3)
                seen["seated"] += 1
            else:
                assert (got["status"], got["reason"]) == ("abstain", "too_wide") and "stop_too_wide" in st["reason"]
                seen["too_wide"] += 1
        assert min(seen.values()) >= 10, seen

    def test_exit_equals_the_live_exit_mapping(self):
        """The scorer's `pp` result on a recorded path = the live jobs' decisions (`breakout_pp_rules`, replayed by
        `tests/test_breakout_pp_exit.live_replay`) on the same bars, event for event."""
        from agents.market_intelligence.broker import breakout_pp_rules as rules
        from tests.test_breakout_pp_exit import _fwd_dicts, _mins, _same, live_replay
        rng = random.Random(29)
        v0 = sc.with_slippage(A_LIVE, 0.0)
        compared = 0
        for _ in range(300):
            mins, e_bar = _random_day(rng)
            px, bars = e_bar["c"], []
            for _k in range(rng.choice([0, 2, 5, 12, 30])):
                op = round(px * (1 + rng.gauss(0, 0.01)), 2)
                cl = round(op * (1 + rng.gauss(0.004, 0.03)), 2)
                bars.append((op, round(max(op, cl) * 1.01, 2), round(min(op, cl) * 0.99, 2), cl))
                px = cl
            r = {"scan_date": D0, "ticker": "X", "break_date": DAYS[1], "level": LEVEL, "adr20": 0.08,
                 "e_bar": e_bar, "minutes": mins, "pre_bars": PRE, "fwd_bars": fwd(DAYS[1], bars)}
            path = sc.parse_path(r)
            ent = sc.entry_for(r, path, v0)
            if ent["status"] != "filled":
                continue
            got = sc.exit_for(r, path, ent, v0)
            facts = rules.day0_facts(_mins(path.minutes), fill=ent["fill"], stop=ent["stop"],
                                     fill_minute=ent["fill_minute"])
            want = live_replay(fill=ent["fill"], stop=ent["stop"], closes_before=list(path.closes_before),
                               fwd=_fwd_dicts(path.fwd), facts=facts, adr20=0.08, horizon=sc.HORIZON,
                               day0_minutes=_mins(path.minutes))
            _same(got, want)
            compared += 1
        assert compared >= 40


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 3. The registry, THE LINE
# ═══════════════════════════════════════════════════════════════════════════════════════════════
class TestRegistryAndTheLine:
    def test_the_starting_candidates(self):
        by = {v.key: v for v in sc.REGISTRY}
        assert len(by) == len(sc.REGISTRY)
        b = by["b_top20"]
        assert (b.rank_cap, by["c_top10"].rank_cap) == (20, 10)
        assert by["d_top20_liquid"].filters[-1] == ("dollar_vol20", ">=", 20_000_000.0)
        assert by["e_qm_rules"].exit == cb.PRIMARY_ARM == "p33_s3_t10" and by["e2_qm_original"].filters == ()
        assert by["f_top20_cap30"].position_cap == 0.30 and b.position_cap == 0.20
        g = by["g_top20_cap30_speed"]
        assert g.exit == "d3_p33_tspd" and cb.HIS_EXIT_ARMS[g.exit].trail_mode == "speed" and g.position_cap == 0.30
        # (b) differs from (a) by the rank cap ONLY; (f) from (b) by the position cap only: one layer per variant
        import dataclasses
        strip = lambda v, *ks: {k: x for k, x in dataclasses.asdict(v).items() if k not in ("key", "label", "note", *ks)}
        assert strip(by["a_live"], "rank_cap") == strip(b, "rank_cap")
        assert strip(b, "position_cap") == strip(by["f_top20_cap30"], "position_cap")

    def test_a_new_variant_is_one_registry_entry(self):
        new = sc.Variant("x", "60-minute range, half-ADR stop cap, the 20-day", entry="orh60", stop="lod_cap05",
                         exit="p33_s3_t20", ranking="dollar_volume", rank_cap=15, max_slots=3)
        res = sc.score(fixture_rows(), sc.REGISTRY + (new,))
        assert res["variants"][-1]["key"] == "x"

    def test_a_bad_variant_is_refused_at_definition(self):
        for kw in ({"exit": "nope"}, {"entry": "orh9"}, {"stop": "base_low"}, {"ranking": "vibes"},
                   {"filters": (("x", "~", 1),)}, {"slot_order": "random"}):
            with pytest.raises((ValueError, KeyError)):
                sc.Variant("bad", "bad", **kw)

    def test_the_scorer_binds_no_io_and_no_clock(self):
        names = set(vars(sc))
        assert not names & {"get_pool", "asyncpg", "datetime", "log_audit_event", "send_telegram_message", "logging"}

    @pytest.mark.parametrize("module", ["breakout_variant_scorer", "breakout_variant_recorder"])
    def test_importing_it_loads_no_order_path(self, module):
        """A fresh interpreter that imports the module has loaded nothing from `broker/` except the pure exit-ladder
        math `consolidation_breakout` already imports under its sanctioned marker."""
        code = (f"import sys; import agents.market_intelligence.{module}; "
                "print(sorted(m for m in sys.modules if '.broker' in m))")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
        loaded = eval(out.stdout.strip().splitlines()[-1])
        assert set(loaded) <= {"agents.market_intelligence.broker", "agents.market_intelligence.broker.exit_logic"}, loaded

    def test_the_execution_boundary_gate_passes(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import check_execution_boundary as gate
        bad = [v for v in gate.find_violations() if "breakout_variant" in v[0]]
        assert bad == []

    def test_no_live_path_reads_the_table(self):  # source-pin-ok: the ABSENCE of a reader under broker/ (or anywhere unlisted) is not exercisable behaviour - a scan of the tree is the only form the claim has
        """`mi_breakout_variant_path` is named only by its DDL / readers in db.py, the recorder, the scorer's doc,
        the weekly review and the offline script - never under broker/."""
        hits = []
        for py in (ROOT / "agents").rglob("*.py"):
            if "mi_breakout_variant_path" in py.read_text(errors="replace") or "breakout_variant_" in py.read_text(errors="replace"):
                hits.append(py.relative_to(ROOT).as_posix())
        assert not [h for h in hits if "/broker/" in h], hits
        assert set(hits) <= {"agents/market_intelligence/db.py", "agents/market_intelligence/breakout_variant_recorder.py",
                             "agents/market_intelligence/breakout_variant_scorer.py",
                             "agents/market_intelligence/system_review.py", "agents/market_intelligence/scheduler.py"}, hits


class TestTheScript:
    def _mod(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("breakout_variant_scores", ROOT / "scripts" / "breakout_variant_scores.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_render_lists_every_variant_with_its_note_and_trades(self):
        mod = self._mod()
        text = mod.render(sc.score(fixture_rows()), trades=True)
        assert "3 recorded day(s)" in text and all(v.key + ": " + v.note in text for v in sc.REGISTRY)
        assert "AAA" in text and "(open)" in text and "missed for no free slot" in text and "missed for funds" in text

    def test_an_unknown_variant_key_is_refused_before_any_read(self, capsys):
        assert self._mod().main(["--only", "nope"]) == 2
        assert "unknown variant key" in capsys.readouterr().err

    def test_the_script_reads_one_day_at_a_time_and_writes_nothing(self, monkeypatch, capsys):
        from agents.market_intelligence import db
        rows, asked = fixture_rows(), []

        async def days(start, end):
            return sorted({r["break_date"] for r in rows})

        async def paths(start, end):
            assert start == end
            asked.append(start)
            return [r for r in rows if r["break_date"] == start]
        monkeypatch.setattr(db, "bvp_get_break_dates", days)
        monkeypatch.setattr(db, "bvp_get_paths", paths)
        assert self._mod().main(["--only", "a_live,b_top20", "--json"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert [v["key"] for v in out["variants"]] == ["a_live", "b_top20"] and asked == DAYS[:3]
