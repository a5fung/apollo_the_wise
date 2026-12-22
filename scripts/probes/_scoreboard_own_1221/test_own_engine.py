"""Synthetic days with hand-computed answers for the own-buys engine. NO real row is read here.

Run:  python3 -B -m pytest -q -p no:cacheprovider scripts/probes/_scoreboard_own_1221/test_own_engine.py
      (or python3 -B test_own_engine.py)

The standard day: every bar 10.00 flat, list level 10.50 -> ORH5 10.00, level 10.50, day-low stop 10.00,
width (10.50 - 10.00) / 10.50 = 4.76%."""
import contextlib
import io
import os
import random
import re
import subprocess
import sys
from collections import Counter
from datetime import date, timedelta

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import own_engine as E  # noqa: E402
W = E.X._load(os.path.join(HERE, "02_walk_own.py"), "_walk_own_under_test")

cb, cpp, ppr, bve, VR = E.cb, E.cpp, E.ppr, E.bve, E.VR
VB = 1e6


def flat(px=10.0, over=None, drop=()):
    d = {m: {"open": px, "high": px, "low": px, "close": px, "volume": 1000.0} for m in range(390)}
    for m, b in (over or {}).items():
        d[m] = dict(d[m], **b)
    for m in drop:
        d.pop(m, None)
    return d


def bar(o, h, l, c):
    return {"open": o, "high": h, "low": l, "close": c}


def at(px, a, b):
    return {m: bar(px, px, px, px) for m in range(a, b)}


def sim(d, level=10.5, adr=0.05, **kw):
    return E.simulate_entry_today(d, level, adr, VB, **kw)


def both(d, level=10.5, adr=0.05, **kw):
    """fast and slow paths must agree; -> the fast trace"""
    a, b = sim(d, level, adr, fast=True, **kw), sim(d, level, adr, fast=False, **kw)
    assert a == b, (a, b)
    return a


def approx(a, b, tol=1e-9):
    return abs(a - b) <= tol


# ── the entry, branch by branch ──────────────────────────────────────────────────────────────────
BREAK_BACK = {20: bar(10.0, 10.6, 10.0, 10.4), **at(10.4, 21, 30)}          # through 10.50 at 09:50, closes back under


def test_break_then_rests_at_the_level():
    # 09:51 tick: bar 20 high 10.60 > 10.50; latest 10.40 <= level -> stop-limit at 10.50, limit max(10.5525, 10.52) = 10.55
    # bar 30 opens 10.45 <= level, high 10.70 -> fills AT the level; 09:31+1 check: true low 10.00, 4.76% <= 5% -> keep
    r = both(flat(over={**BREAK_BACK, 30: bar(10.45, 10.7, 10.45, 10.6), **at(10.6, 31, 390)}))
    assert (r["outcome"], r["seat_m"], r["break_m"], r["order_kind"]) == ("filled", 21, 20, "stop_limit")
    assert (r["fill"], r["fill_minute"], r["placed_stop"], r["stop"], r["stop_check"]) == (10.5, 30, 10.0, 10.0, "keep")
    assert r["level"] == 10.5 and r["orh5"] == 10.0 and not r["adverse_stop"]
    assert ("order", ("stop_limit", 10.55, 10.0)) in [x[2:] for x in r["log"]]


def test_stop_limit_gap_fills():
    # the bar that triggers opens between the level and the limit -> the open; above the limit with the low back to it
    # -> the limit; above the limit all bar -> rests as a limit, next bar opening under it fills at that open
    r = both(flat(over={**BREAK_BACK, 30: bar(10.53, 10.7, 10.5, 10.6), **at(10.6, 31, 390)}))
    assert (r["fill"], r["fill_minute"]) == (10.53, 30)
    r = both(flat(over={**BREAK_BACK, 30: bar(10.60, 10.7, 10.54, 10.6), **at(10.6, 31, 390)}))
    assert (r["fill"], r["fill_minute"]) == (10.55, 30)
    r = both(flat(over={**BREAK_BACK, 30: bar(10.60, 10.7, 10.58, 10.6), 31: bar(10.52, 10.6, 10.5, 10.6), **at(10.6, 32, 390)}))
    assert (r["fill"], r["fill_minute"]) == (10.52, 31)


def test_break_and_already_above_buys_at_latest_x_1002():
    # latest 10.58 > level -> a limit at round(10.58 x 1.002, 2) = round(10.60116) = 10.60
    # width (10.60 - 10.00) / 10.60 = 5.66% <= 8%; chase 0.60 <= 1.5 x 0.50 = 0.75 -> placed; bar 21 opens 10.59 -> 10.59
    d = flat(over={20: bar(10.0, 10.6, 10.0, 10.58), 21: bar(10.59, 10.65, 10.55, 10.6), **at(10.6, 22, 390)})
    r = both(d, adr=0.08)
    assert (r["outcome"], r["seat_m"], r["order_kind"], r["fill"], r["fill_minute"]) == ("filled", 21, "limit", 10.59, 21)
    assert ("order", ("limit", 10.6, 10.0)) in [x[2:] for x in r["log"]] and r["stop_check"] == "keep"
    # the next bar opens above the limit and its low comes back to it -> the limit
    r = both(flat(over={20: bar(10.0, 10.6, 10.0, 10.58), 21: bar(10.7, 10.7, 10.6, 10.65), **at(10.65, 22, 390)}), adr=0.08)
    assert (r["fill"], r["fill_minute"]) == (10.6, 21)
    # ... never comes back that bar -> rests; the bar after opens 10.55 -> 10.55
    r = both(flat(over={20: bar(10.0, 10.6, 10.0, 10.58), 21: bar(10.7, 10.7, 10.65, 10.65), 22: bar(10.55, 10.6, 10.5, 10.6),
                        **at(10.6, 23, 390)}), adr=0.08)
    assert (r["fill"], r["fill_minute"]) == (10.55, 22)


def test_chase_cap():
    # latest 10.80 -> limit round(10.8216) = 10.82; width 0.82 / 10.82 = 7.58% <= 8% passes; risk 0.82 > 0.75 -> no order
    d = flat(over={20: bar(10.0, 10.85, 10.0, 10.8), **at(10.8, 21, 60), **at(10.6, 60, 390)})
    r = both(d, adr=0.08)
    assert (r["outcome"], r["seat_m"], r["fill"], r["end_m"]) == ("chase_capped", None, None, 21)
    assert r["reason"].startswith("setup:chase_cap_exceeded: limit $10.82 risk $0.82/sh vs planned $0.50/sh")
    # exactly at the cap is allowed: limit 10.75 <- latest 10.73 (10.73 x 1.002 = 10.75146)
    r = both(flat(over={20: bar(10.0, 10.75, 10.0, 10.73), **at(10.73, 21, 390)}), adr=0.08)
    assert (r["outcome"], r["order_kind"], r["fill"]) == ("filled", "limit", 10.73)


def test_stop_too_wide_at_the_level_ends_the_day_before_any_break():
    # bar 10 low 9.90 -> (10.50 - 9.90) / 10.50 = 5.71% > 5%: abstain at the 09:41 tick; the 09:50 break buys nothing
    r = both(flat(over={10: bar(10.0, 10.0, 9.9, 10.0), 20: bar(10.0, 10.6, 10.0, 10.4)}))
    assert (r["outcome"], r["end_m"], r["seat_m"], r["break_m"]) == ("abstain", 11, None, None)
    assert r["reason"].startswith("setup:stop_too_wide: level $10.50 - day low $9.90")


def test_stop_too_wide_at_the_expected_fill():
    # 4.76% at the level passes; at the #500 fill 10.60 it is 5.66% > 5% -> the funnel's skip, no order, day over
    r = both(flat(over={20: bar(10.0, 10.6, 10.0, 10.58), **at(10.4, 21, 390)}))
    assert (r["outcome"], r["seat_m"], r["end_m"]) == ("skipped_at_seat", None, 21)
    assert r["reason"].startswith("setup:stop_too_wide: fill $10.60 - stop $10.00")


def test_stop_too_wide_after_the_fill_sells_all():
    # the fill bar flushes to 9.80 -> true low 9.80, (10.50 - 9.80) / 10.50 = 6.67% > 5% -> sold at the 10:01 open 10.20
    d = flat(over={**BREAK_BACK, 30: bar(10.45, 10.7, 9.8, 10.3), 31: bar(10.2, 10.3, 10.1, 10.2), **at(10.2, 32, 390)})
    r = both(d)
    assert (r["outcome"], r["fill"], r["fill_minute"], r["stop_check"], r["sold_px"]) == ("sold_after_fill", 10.5, 30, "sell_all", 10.2)
    assert r["adverse_stop"] and r["reason"].startswith("setup:stop_too_wide_after_fill")
    # with 8% of room the same flush only LOWERS the stop to the true low
    r = both(d, adr=0.08)
    assert (r["outcome"], r["stop_check"], r["placed_stop"], r["stop"]) == ("filled", "lower", 10.0, 9.8)


def test_a_touch_is_not_a_break():
    r = both(flat(over={20: bar(10.0, 10.5, 10.0, 10.4)}))
    assert (r["outcome"], r["seat_m"], r["break_m"]) == ("never_placed", None, None)
    r = both(flat(over={20: bar(10.0, 10.51, 10.0, 10.4)}))
    assert (r["seat_m"], r["break_m"]) == (21, 20)


def test_first_possible_order_is_the_0936_tick():
    # list level 9.00, bar 3 high 10.20 -> level = ORH5 = 10.20; an opening-range bar is never a break
    d = flat(over={3: bar(10.0, 10.2, 10.0, 10.0), 4: bar(10.0, 10.2, 10.0, 10.0), 5: bar(10.0, 10.3, 10.0, 10.15)})
    r = both(d, level=9.0)
    assert (r["level"], r["break_m"], r["break_tick"], r["seat_m"], r["order_kind"]) == (10.2, 5, 6, 6, "stop_limit")
    # a 09:34 bar far above the LIST level sets the range high; the 09:35 tick places nothing and nothing after breaks it
    r = both(flat(over={4: bar(10.0, 11.0, 10.0, 10.9), **at(10.9, 5, 390)}), level=9.0, adr=0.2)
    assert (r["level"], r["outcome"], r["seat_m"]) == (11.0, "never_placed", None)


def test_unfilled_at_1555_is_cancelled_and_nothing_new_goes_out():
    r = both(flat(over={**BREAK_BACK, **at(10.4, 30, 390)}))
    assert (r["outcome"], r["seat_m"], r["cancel_m"]) == ("cancelled", 21, 385)
    assert r["reason"] == "window:breakout_unfilled_eod: unfilled at 15:55 ET"
    # a first break in the 15:54 bar is read by no tick that may order (15:55 places nothing)
    r = both(flat(over={384: bar(10.0, 10.7, 10.0, 10.6), **at(10.6, 385, 390)}))
    assert (r["outcome"], r["seat_m"]) == ("never_placed", None)
    # the 15:53 bar: the 15:54 tick orders, bar 384 can fill, and the 15:55 tick runs the stop check
    r = both(flat(over={383: bar(10.0, 10.6, 10.0, 10.4), 384: bar(10.45, 10.7, 10.45, 10.6), **at(10.6, 385, 390)}))
    assert (r["outcome"], r["seat_m"], r["fill_minute"], r["stop_check"]) == ("filled", 384, 384, "keep")
    # a resting buy cannot fill in the 15:55 bar: it was cancelled at the 15:55 tick
    r = both(flat(over={**BREAK_BACK, **at(10.4, 30, 385), 385: bar(10.45, 10.9, 10.45, 10.8)}))
    assert (r["outcome"], r["fill"]) == ("cancelled", None)


def test_no_opening_range():
    r = both(flat(drop=range(0, 10), over={20: bar(10.0, 10.6, 10.0, 10.4)}))
    assert (r["outcome"], r["end_m"], r["seat_m"]) == ("abstain", 11, None)
    assert r["reason"].startswith("setup:no_opening_range_minutes")
    # no bar at all before 09:40 is a wait, not an abstain, until the first bar shows
    assert [x for x in r["log"] if x[0] < 11] == []


def test_reprice_on_a_new_low():
    # bar 25 low 9.95: (10.50 - 9.95) / 10.50 = 5.24% <= 6% -> cancel + re-place with the stop at 9.95
    d = flat(over={**BREAK_BACK, 25: bar(10.4, 10.4, 9.95, 10.3), 30: bar(10.45, 10.7, 10.45, 10.6), **at(10.6, 31, 390)})
    r = both(d, adr=0.06)
    assert (r["outcome"], r["reprices"], r["placed_stop"], r["stop"], r["fill"]) == ("filled", 1, 9.95, 9.95, 10.5)
    # with 5% of room the same low is too wide at the level: the resting buy is cancelled at the 09:56 tick
    r = both(d)
    assert (r["outcome"], r["cancel_m"], r["fill"]) == ("cancelled", 26, None)
    assert r["reason"].startswith("setup:stop_too_wide")
    # a re-price while the price is already above the level re-decides the order type: latest 10.52 -> limit 10.54
    d = flat(over={**BREAK_BACK, 25: bar(10.4, 10.56, 9.95, 10.52), 26: bar(10.53, 10.6, 10.5, 10.6), **at(10.6, 27, 390)})
    r = both(d, adr=0.08)
    # bar 25 itself triggers the resting stop-limit first (opened 10.40 <= level, high 10.56): filled AT the level
    assert (r["fill"], r["fill_minute"], r["reprices"], r["placed_stop"], r["stop_check"], r["stop"]) == (10.5, 25, 0, 10.0, "lower", 9.95)


def test_half_day():
    hd = E.HALF_DAY_CLOSE
    # a resting buy that never fills dies at the 13:00 close; bars stored after 13:00 are never read
    r = both(flat(over={**BREAK_BACK, **at(10.4, 30, 390), 250: bar(10.45, 10.9, 10.45, 10.8)}), close_minute=hd)
    assert (r["outcome"], r["seat_m"], r["cancel_m"], r["fill"]) == ("cancelled", 21, 210, None)
    assert "half day" in r["reason"]
    r = both(flat(over={250: bar(10.0, 10.9, 10.0, 10.8)}), close_minute=hd)
    assert r["outcome"] == "never_placed"
    # a break in the 12:58 bar is ordered at the 12:59 tick and can fill in the last bar; its stop check still runs
    r = both(flat(over={208: bar(10.0, 10.6, 10.0, 10.4), 209: bar(10.45, 10.7, 10.45, 10.6)}), close_minute=hd)
    assert (r["outcome"], r["seat_m"], r["fill_minute"], r["stop_check"]) == ("filled", 209, 209, "keep")
    # a break in the last bar (12:59) is never ordered
    r = both(flat(over={209: bar(10.0, 10.6, 10.0, 10.4)}), close_minute=hd)
    assert r["outcome"] == "never_placed"
    # the day-0 walk after a fill never reads a bar stored after 13:00 either (a 15:00 print under the stop is not a stop-out)
    d = flat(over={**BREAK_BACK, 30: bar(10.45, 10.7, 10.45, 10.6), **at(10.6, 31, 390), 300: bar(10.6, 10.6, 9.0, 9.5)})
    x = nd("X", 1, d, close_minute=hd)
    E.run_day(DAY, [x], slots=None, carried=[], close_minute=hd)
    assert x.tr["outcome"] == "filled" and E.day0_of(x)["stopped"] is False and E.day0_of(x)["peak"] == 10.6
    y = nd("X", 1, d)
    E.run_day(DAY, [y], slots=None, carried=[])
    assert E.day0_of(y)["stopped"] is True and E.day0_of(y)["exit_minute"] == 300


def test_not_narrow_never_orders():
    r = both(flat(over={**BREAK_BACK, 30: bar(10.45, 10.7, 10.45, 10.6)}), narrow=False)
    assert (r["outcome"], r["seat_m"], r["break_m"]) == ("original_only_break", None, 20)


# ── the book ─────────────────────────────────────────────────────────────────────────────────────
DAY = "2020-01-02"


def nd(t, rank, d, adr=0.05, fast=True, level=10.5, close_minute=390):
    return E.NameDay(t, d, list_level=level, adr20=adr, vol_bar=VB, list_rank=rank, fast=fast, close_minute=close_minute)


def day0_exit(day=DAY, later="2099-01-01"):
    def fn(x):
        if x.state == "sold":
            return {}
        d0 = E.day0_of(x)
        if d0["stopped"]:
            return {"free_date": day, "free_minute": d0["exit_minute"], "at_open": False}
        return {"free_date": later, "free_minute": None, "at_open": False}
    return fn


def book(defs, slots, carried=(), day=DAY, exit_fn=None, close_minute=390):
    """defs = [(ticker, rank, day dict, adr)] -> {ticker: trace}, the carried list after; fast and slow must agree"""
    out = []
    for fast in (True, False):
        names = [nd(t, r, d, a, fast, close_minute=close_minute) for t, r, d, a in defs]
        after = E.run_day(day, list(reversed(names)), slots=slots, carried=[dict(p) for p in carried],
                          exit_fn=exit_fn or day0_exit(day), close_minute=close_minute)
        out.append(({x.ticker: dict(x.tr) for x in names}, sorted((p["ticker"], p["free_date"]) for p in after),
                    {x.ticker: list(x.log) for x in names}))
    assert out[0] == out[1], "fast != slow"
    return out[0][0], out[0][1]


REST = flat(over={**BREAK_BACK, **at(10.4, 30, 390)})                       # breaks 09:50, rests all day


def test_book_same_minute_breaks_seat_in_rank_order():
    tr, _ = book([("A", 2, REST, 0.05), ("B", 1, REST, 0.05)], 1)
    assert (tr["B"]["seat_m"], tr["B"]["outcome"]) == (21, "cancelled")
    # A is held at the break tick and at the next (the 2-minute lookback), then never reads a break again
    assert (tr["A"]["outcome"], tr["A"]["seat_m"], tr["A"]["hold_first_m"], tr["A"]["holds"]) == ("missed_by_slots", None, 21, 2)
    tr, _ = book([("A", 2, REST, 0.05), ("B", 1, REST, 0.05)], 2)
    assert (tr["A"]["seat_m"], tr["B"]["seat_m"]) == (21, 21)
    tr, _ = book([("A", 2, REST, 0.05), ("B", 1, REST, 0.05)], None)
    assert (tr["A"]["seat_m"], tr["B"]["seat_m"], tr["A"]["holds"]) == (21, 21, 0)
    # a tie on rank falls to the ticker, as the live sort does
    tr, _ = book([("B", 1, REST, 0.05), ("A", 1, REST, 0.05)], 1)
    assert (tr["A"]["seat_m"], tr["B"]["seat_m"]) == (21, None)


def test_book_held_name_seats_in_a_later_break_minute_after_a_same_day_exit():
    # B: #500 limit, filled 10.59 at 09:51, stop 10.00; its 10:10 bar trades 9.95 -> stopped on day 0 in minute 40
    b = flat(over={20: bar(10.0, 10.6, 10.0, 10.58), 21: bar(10.59, 10.65, 10.55, 10.6), **at(10.6, 22, 40),
                   40: bar(10.6, 10.6, 9.95, 10.0)})
    # A: breaks 09:50 (held at 09:51, 09:52), again 10:00 while B still holds (held 10:01, 10:02), again 10:15 -> seats 10:16
    a = flat(over={**BREAK_BACK, 30: bar(10.4, 10.7, 10.4, 10.4), **at(10.4, 31, 45), 45: bar(10.4, 10.7, 10.4, 10.45),
                   **at(10.45, 46, 50), 50: bar(10.45, 10.8, 10.45, 10.7), **at(10.7, 51, 390)})
    tr, after = book([("A", 2, a, 0.05), ("B", 1, b, 0.08)], 1)
    assert (tr["B"]["outcome"], tr["B"]["fill"], tr["B"]["fill_minute"]) == ("filled", 10.59, 21)
    assert (tr["A"]["hold_first_m"], tr["A"]["holds"], tr["A"]["seat_m"], tr["A"]["seat_break_m"]) == (21, 4, 46, 45)
    assert (tr["A"]["order_kind"], tr["A"]["placed_stop"], tr["A"]["fill"], tr["A"]["fill_minute"]) == ("stop_limit", 10.0, 10.5, 50)
    assert after == [("A", "2099-01-01")]
    # the slot frees for ticks AFTER the exit minute: a break read at the 10:10 tick itself is still held
    a2 = flat(over={**BREAK_BACK, 39: bar(10.4, 10.7, 10.4, 10.45), **at(10.45, 40, 390)})
    tr, _ = book([("A", 2, a2, 0.05), ("B", 1, b, 0.08)], 1)
    assert tr["A"]["hold_first_m"] == 21 and tr["A"]["holds"] == 3 and tr["A"]["seat_m"] == 41    # held 21, 22, 40; lookback seats 41
    assert tr["A"]["seat_break_m"] == 39


def test_book_a_cancel_frees_its_slot_the_same_minute_and_the_lookback_seats():
    # B (rank 2) broke 09:49 and rests; its 09:51 bar trades 9.90 -> too wide at the level -> cancelled at the 09:52 tick
    b = flat(over={19: bar(10.0, 10.6, 10.0, 10.4), 20: bar(10.4, 10.4, 10.4, 10.4), 21: bar(10.4, 10.4, 9.9, 10.4), **at(10.4, 22, 390)})
    # A (rank 1) broke 09:50, held at 09:51; at 09:52 only the lookback bar carries its break -> seated, a stop-limit rests
    a = flat(over={**BREAK_BACK, **at(10.4, 30, 390)})
    tr, _ = book([("A", 1, a, 0.05), ("B", 2, b, 0.05)], 1)
    assert (tr["B"]["seat_m"], tr["B"]["outcome"], tr["B"]["cancel_m"]) == (20, "cancelled", 22)
    assert (tr["A"]["hold_first_m"], tr["A"]["holds"], tr["A"]["seat_m"], tr["A"]["seat_break_m"], tr["A"]["order_kind"]) == (21, 1, 22, 20, "stop_limit")
    # one minute later the lookback no longer reaches the break: B cancelled at 09:53 instead -> A is never seated
    b2 = flat(over={19: bar(10.0, 10.6, 10.0, 10.4), **at(10.4, 20, 22), 22: bar(10.4, 10.4, 9.9, 10.4), **at(10.4, 23, 390)})
    tr, _ = book([("A", 1, a, 0.05), ("B", 2, b2, 0.05)], 1)
    assert (tr["B"]["cancel_m"], tr["A"]["outcome"], tr["A"]["holds"]) == (23, "missed_by_slots", 2)


def test_book_terminal_skips_use_no_slot():
    # rank 1 is too wide at its expected fill, rank 2 is chase-capped: rank 3 still gets the one slot in the same minute
    wide = flat(over={20: bar(10.0, 10.6, 10.0, 10.58), **at(10.4, 21, 390)})
    chase = flat(over={20: bar(10.0, 10.85, 10.0, 10.8), **at(10.8, 21, 390)})
    tr, _ = book([("W", 1, wide, 0.05), ("C", 2, chase, 0.08), ("A", 3, REST, 0.05)], 1)
    assert (tr["W"]["outcome"], tr["C"]["outcome"], tr["A"]["seat_m"]) == ("skipped_at_seat", "chase_capped", 21)


def test_book_one_position_per_ticker_and_carried_slots():
    x1 = flat(over={**BREAK_BACK, 30: bar(10.45, 10.7, 10.45, 10.6), **at(10.6, 31, 390)})      # fills 10.50, holds
    fn = lambda later: day0_exit(later=later)                                                  # noqa: E731
    # day 1: X fills and stays open to 2020-01-06 (a trail sale at that open)
    names = [nd("X", 1, x1)]
    car = E.run_day("2020-01-02", names, slots=2, carried=[], exit_fn=lambda n: {"free_date": "2020-01-06", "free_minute": None, "at_open": True})
    assert car == [{"ticker": "X", "free_date": "2020-01-06", "free_minute": None, "at_open": True}]
    # day 2: X breaks again with a slot free -> blocked (no slot used), Y takes the second slot in the same minute
    tr, after = book([("X", 1, REST, 0.05), ("Y", 2, REST, 0.05)], 2, carried=car, day="2020-01-03", exit_fn=fn("2099-01-01"))
    assert (tr["X"]["outcome"], tr["X"]["reason"], tr["X"]["seat_m"], tr["Y"]["seat_m"]) == ("blocked_ticker", E.BLOCK_TICKER, None, 21)
    # ... with ONE slot the carried position fills the book: both are held and missed, X is not yet a guard block
    tr, _ = book([("X", 1, REST, 0.05), ("Y", 2, REST, 0.05)], 1, carried=car, day="2020-01-03")
    assert (tr["X"]["outcome"], tr["Y"]["outcome"]) == ("missed_by_slots", "missed_by_slots")
    # ... with no slot limit the guard still blocks the same ticker and Y is on its own
    tr, _ = book([("X", 1, REST, 0.05), ("Y", 2, REST, 0.05)], None, carried=car, day="2020-01-03")
    assert (tr["X"]["outcome"], tr["Y"]["seat_m"]) == ("blocked_ticker", 21)
    # day 3 = the trail's open: the position left before the first tick -> X may be bought again, the slot is free
    tr, _ = book([("X", 1, REST, 0.05)], 1, carried=car, day="2020-01-06")
    assert tr["X"]["seat_m"] == 21
    # a daily-bar exit on that day (no minute, not at the open) holds its slot and its ticker to the end of the day
    car2 = [dict(car[0], at_open=False)]
    tr, _ = book([("X", 1, REST, 0.05)], 2, carried=car2, day="2020-01-06")
    assert tr["X"]["outcome"] == "blocked_ticker"
    tr, _ = book([("Y", 1, REST, 0.05)], 1, carried=car2, day="2020-01-06")
    assert tr["Y"]["outcome"] == "missed_by_slots"
    tr, _ = book([("Y", 1, REST, 0.05)], 1, carried=car2, day="2020-01-07")
    assert tr["Y"]["seat_m"] == 21


def test_book_sale_after_the_fill_frees_the_slot_from_the_next_minute():
    s = flat(over={**BREAK_BACK, 30: bar(10.45, 10.7, 9.8, 10.3), 31: bar(10.2, 10.3, 10.1, 10.2), **at(10.2, 32, 390)})
    a = flat(over={**BREAK_BACK, 30: bar(10.4, 10.7, 10.4, 10.4), 31: bar(10.4, 10.7, 10.4, 10.4), **at(10.4, 32, 390)})
    tr, after = book([("S", 1, s, 0.05), ("A", 2, a, 0.05)], 1)
    assert tr["S"]["outcome"] == "sold_after_fill"
    # S is sold at the 10:01 tick; A (breaking 10:00 and 10:01) is held at 10:01 and seated at 10:02
    assert (tr["A"]["seat_m"], tr["A"]["holds"]) == (32, 3)
    assert after == []


# ── the exit and R ───────────────────────────────────────────────────────────────────────────────
def filled_name(after_fill_px, extra=None):
    """fill 10.50 at 10:00, stop 10.00 (risk 0.50): +1R = 11.00, +2R = 11.50"""
    d = flat(over={**BREAK_BACK, 30: bar(10.45, 10.7, 10.45, 10.6), **at(after_fill_px, 31, 390), **(extra or {})})
    x = nd("X", 1, d)
    E.run_day(DAY, [x], slots=None, carried=[])
    assert (x.pos["fill"], x.pos["stop"], x.pos["fill_minute"]) == (10.5, 10.0, 30)
    return x


def daily(rows):
    d0 = date(2020, 1, 3)
    return cb.daily_bars_from_arrays([d0 + timedelta(days=i) for i in range(len(rows))], [r[0] for r in rows],
                                     [r[1] for r in rows], [r[2] for r in rows], [r[3] for r in rows], [1.0] * len(rows))


BEFORE = [10.0] * 24 + [10.6]


def test_exit_third_at_2r_then_stopped_at_cost():
    # session 1 high 11.70 -> a third at 11.50, stop to 10.50; session 2 low 10.40 -> the rest at 10.50
    x = filled_name(10.6)
    ex = E.exit_trade(x, closes_before=BEFORE, fwd=daily([(10.6, 11.7, 10.55, 11.6), (11.6, 11.65, 10.4, 10.45), (10.4, 10.5, 10.3, 10.4)]), raw_factor=1.0)
    assert (ex["status"], ex["sessions_held"], ex["free_j"], ex["free_minute"], ex["at_open"]) == ("stopped", 2, 2, None, False)
    assert approx(ex["r"][0], (1.0 / 3) / 0.5)                                   # +0.6667
    assert approx(ex["r"][2], ((11.5 - 0.02 - 10.52) / 3 + (10.5 - 0.02 - 10.52) * 2 / 3) / 0.5)   # +0.5867
    assert approx(ex["r"][2], 0.5866666666666667)


def test_exit_stall_cut_and_the_raw_price_cost():
    # no high at 11.00 by session 3 -> everything at the session-3 close 10.80: +0.6R; 2c on a RAW price twice the
    # adjusted one is 1c here: (10.80 - 0.01 - 10.51) / 0.50 = +0.56R
    x = filled_name(10.6)
    fwd = daily([(10.6, 10.9, 10.55, 10.7), (10.7, 10.9, 10.55, 10.7), (10.7, 10.9, 10.55, 10.8), (10.8, 10.9, 10.7, 10.8)])
    ex = E.exit_trade(x, closes_before=BEFORE, fwd=fwd, raw_factor=2.0)
    assert (ex["status"], ex["sessions_held"], ex["exit_kind"]) == ("time_exit", 3, "cut")
    assert approx(ex["r"][0], 0.6) and approx(ex["r"][2], 0.56)
    assert approx(E.exit_trade(x, closes_before=BEFORE, fwd=fwd, raw_factor=1.0)["r"][2], 0.52)


def test_exit_day0_stop_and_sale_after_fill():
    # the minute after the fill trades the stop: -1R, the slot frees after minute 31
    x = filled_name(10.0)
    ex = E.exit_trade(x, closes_before=BEFORE, fwd=daily([]), raw_factor=1.0)
    assert (ex["status"], ex["free_j"], ex["free_minute"]) == ("stopped_day0", 0, 31)
    assert approx(ex["r"][0], -1.0) and approx(ex["r"][2], (10.0 - 0.02 - 10.52) / 0.5)          # -1.08
    # sold a minute after the fill at 10.20 against the PLACED stop 10.00: -0.6R; at 2c -0.68R
    d = flat(over={**BREAK_BACK, 30: bar(10.45, 10.7, 9.8, 10.3), 31: bar(10.2, 10.3, 10.1, 10.2), **at(10.2, 32, 390)})
    s = nd("S", 1, d)
    E.run_day(DAY, [s], slots=None, carried=[])
    ex = E.exit_trade(s, closes_before=BEFORE, fwd=daily([]), raw_factor=1.0)
    assert (ex["status"], ex["free_j"], ex["free_minute"]) == ("sold_after_fill", 0, 31)
    assert approx(ex["r"][0], -0.6) and approx(ex["r"][2], -0.68)


def test_exit_equals_the_live_definition_on_random_paths():
    rng = random.Random(1221)
    seen = Counter()
    for _ in range(300):
        px = 10.6
        extra = {}
        for m in range(31, 390):
            o = px * (1 + rng.gauss(0, 0.003)); h = o * (1 + abs(rng.gauss(0, 0.004))); l = o * (1 - abs(rng.gauss(0, 0.004)))
            px = rng.uniform(l, h); extra[m] = bar(o, h, l, px)
        x = filled_name(10.6, extra)
        if x.tr["outcome"] != "filled":
            seen[x.tr["outcome"]] += 1
            continue
        rows, p = [], px
        for _j in range(rng.randint(0, 140)):
            o = p * (1 + rng.gauss(0, 0.02)); h = o * (1 + abs(rng.gauss(0, 0.03))); l = o * (1 - abs(rng.gauss(0, 0.03)))
            p = rng.uniform(l, h); rows.append((o, h, l, p))
        before = [10.0 * (1 + rng.gauss(0, 0.02)) for _ in range(rng.randint(0, 40))] + [px]
        fwd = daily(rows)
        ex = E.exit_trade(x, closes_before=before, fwd=fwd, raw_factor=1.0)
        ref = cpp.walk_pp_arms({"fill": x.pos["fill"], "stop": x.pos["stop"]}, E.day0_of(x), closes_before=before, fwd=fwd,
                               adr20=x.adr20, horizon=E.HORIZON, arms=(cpp.PP_ARM,))[cpp.PP_ARM]
        assert ex["status"] == ref["status"] and VR.events_equal(ex["events"], ref["events"])
        assert approx(ex["r"][0], float(ref["realized_r"])) and ex["r"][2] < ex["r"][0]
        seen[ex["status"]] += 1
    assert {"stopped", "stopped_day0", "time_exit", "trailed"} <= set(seen), seen


# ── fuzz: fast == slow, no look-ahead ────────────────────────────────────────────────────────────
def random_day(rng, missing=0.0, vol=0.004):
    d, p = {}, 10.0
    for m in range(390):
        o = p * (1 + rng.gauss(0, vol / 2)); h = o * (1 + abs(rng.gauss(0, vol))); l = o * (1 - abs(rng.gauss(0, vol)))
        p = rng.uniform(l, h)
        if m < 5 or rng.random() >= missing:
            d[m] = {"open": o, "high": h, "low": l, "close": p, "volume": 1000.0}
    return d


def random_book(rng):
    k = rng.randint(1, 6)
    return [(f"T{i}", rng.choice([1, 2, 3, 4, None]), random_day(rng, rng.choice([0.0, 0.0, 0.3, 0.7]), rng.choice([0.002, 0.004, 0.008])),
             rng.choice([0.02, 0.04, 0.08]), 10.0 * rng.uniform(0.995, 1.03)) for i in range(k)]


def run_book(defs, slots, fast, carried=(), close_minute=390):
    names = [E.NameDay(t, d, list_level=lv, adr20=a, vol_bar=VB, list_rank=r, fast=fast, close_minute=close_minute) for t, r, d, a, lv in defs]
    E.run_day(DAY, names, slots=slots, carried=[dict(p) for p in carried], exit_fn=day0_exit(), close_minute=close_minute)
    return names


def test_fuzz_fast_equals_slow_and_no_lookahead():
    rng = random.Random(7)
    seen, checked = Counter(), 0
    for _ in range(400):
        defs = random_book(rng)
        slots = rng.choice([None, 1, 1, 2, 5])
        cm = rng.choice([390, 390, 390, 210])
        carried = [{"ticker": "T0", "free_date": "2099-01-01", "free_minute": None, "at_open": False}] if rng.random() < 0.1 else []
        a = run_book(defs, slots, True, carried, cm)
        b = run_book(defs, slots, False, carried, cm)
        for x, y in zip(a, b):
            assert x.tr == y.tr and x.log == y.log, (x.ticker, x.tr, y.tr)
            seen[x.tr["outcome"]] += 1
            assert x.tr["seat_m"] is None or x.tr["seat_m"] >= 6                       # the 09:36 tick at the earliest
            assert x.tr["break_m"] is None or x.tr["break_m"] >= 5                     # never an opening-range bar
            assert x.tr["fill_minute"] is None or x.tr["seat_m"] <= x.tr["fill_minute"] < min(385, cm)
        # NO LOOK-AHEAD: replace every bar AFTER minute m0 with a different path; every decision and fill logged at
        # or before m0 is unchanged (a tick at m reads bars <= m-1, a fill in bar m reads bar m)
        m0 = rng.randint(5, 388)
        defs2 = []
        for t, r, d, adr, lv in defs:
            other = random_day(rng, rng.choice([0.0, 0.5]), 0.02)
            defs2.append((t, r, {**{m: v for m, v in d.items() if m <= m0}, **{m: v for m, v in other.items() if m > m0}}, adr, lv))
        c = run_book(defs2, slots, True, carried, cm)
        for x, z in zip(a, c):
            assert [e for e in x.log if e[0] <= m0] == [e for e in z.log if e[0] <= m0], (x.ticker, m0)
            checked += len([e for e in x.log if e[0] <= m0])
    assert checked > 300
    need = {"filled", "cancelled", "abstain", "skipped_at_seat", "chase_capped", "missed_by_slots", "never_placed",
            "sold_after_fill", "blocked_ticker", "stopped_in_fill_minute"}
    assert need <= set(seen), sorted(need - set(seen))


def test_with_slots_none_the_book_equals_each_name_on_its_own():
    rng = random.Random(11)
    for _ in range(100):
        defs = random_book(rng)
        for x in run_book(defs, None, True):
            t, r, d, adr, lv = next(q for q in defs if q[0] == x.ticker)
            solo = E.simulate_entry_today(d, lv, adr, VB)
            assert {k: v for k, v in solo.items() if k != "log"} == x.tr


# ── the split rescale ────────────────────────────────────────────────────────────────────────────
def test_split_factor():
    assert E.split_factor(10.0, 9.0, 10.05, 9.02) == (1.0, "ok")
    assert E.split_factor(10.0, 9.0, 20.0, 18.1) == (2.0, "rescaled")              # a 2:1 split between the two adjustments
    assert E.split_factor(100.0, 90.0, 10.0, 9.0) == (0.1, "rescaled")             # a 1:10 reverse split
    assert E.split_factor(10.0, 9.0, 15.0, 13.5) == (1.5, "rescaled")
    assert E.split_factor(10.0, 9.0, 10.5, 9.45) == (None, "minute_daily_mismatch")   # 5%: not a clean ratio
    assert E.split_factor(10.0, 9.0, 20.0, 9.0) == (None, "minute_daily_mismatch")    # high and low disagree
    assert E.split_factor(10.0, 9.0, 10.2, 9.0) == (None, "minute_daily_mismatch")
    d = E.rescale({0: {"open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5, "volume": 100.0}}, 2.0)
    assert d[0] == {"open": 20.0, "high": 22.0, "low": 18.0, "close": 21.0, "volume": 50.0}


# ── review 2026-12-21: the stop leg inside the fill minute ───────────────────────────────────────
def lim(b21, rest=10.6, adr=0.08):
    """the 09:50 break closes 10.58 -> a #500 limit at 10.60 (stop 10.00, planned risk 0.50); bar 21 = `b21`"""
    return nd("X", 1, flat(over={20: bar(10.0, 10.6, 10.0, 10.58), 21: b21, **at(rest, 22, 390)}), adr=adr)


def run1(x, fwd=None, **kw):
    car = E.run_day(DAY, [x], slots=None, carried=[], exit_fn=lambda n: dict(E.exit_trade(
        n, closes_before=BEFORE, fwd=daily(fwd or []), raw_factor=1.0), free_date=DAY), **kw)
    return x.tr, x.exit, car


def test_fill_at_or_under_the_placed_stop_is_stopped_at_once():
    # reviewer's day: filled 9.9969, a hair under the 10.00 stop. Before the fix: 'filled', stop lowered to 9.99, R = +87
    for px in (9.9969, 10.0, 9.7):
        tr, ex, _ = run1(lim(bar(px, px, px, px)), fwd=[(10.6, 11.0, 10.5, 10.9)])
        assert (tr["outcome"], tr["reason"], tr["stop_check"], tr["sold_px"]) == \
            ("filled_degenerate", "fill_at_or_under_placed_stop", "stopped_before_check", px)
        assert ex["r"] == {0: None, 2: None} and approx(ex["rs"][0], 0.0) and approx(ex["rs"][2], -0.04 / 0.5)
        assert (ex["free_j"], ex["free_minute"]) == (0, 21)


def test_a_low_known_to_follow_the_fill_fires_the_stop_leg():
    # filled at the open 10.20, the bar trades 9.90 after it: out at the placed stop 10.00, never lowered to 9.90
    tr, ex, _ = run1(lim(bar(10.2, 10.3, 9.9, 10.2)))
    assert (tr["outcome"], tr["fill"], tr["sold_px"], tr["stop"], tr["stop_check"]) == \
        ("stopped_in_fill_minute", 10.2, 10.0, 10.0, "stopped_before_check")
    assert approx(ex["r"][0], -1.0) and approx(ex["rs"][0], -0.4) and not tr["adverse_stop"]
    # the stop fires on a touch; a low a cent above it does not
    assert run1(lim(bar(10.2, 10.3, 10.0, 10.2)))[0]["outcome"] == "stopped_in_fill_minute"
    assert run1(lim(bar(10.2, 10.3, 10.01, 10.2)))[0]["outcome"] == "filled"
    # ahead of the width rule's sale: the leg has already fired
    assert run1(lim(bar(10.2, 10.3, 9.0, 9.1)))[0]["outcome"] == "stopped_in_fill_minute"
    # opened above the limit and fell through it: filled at 10.60 on the way down, then the stop
    tr, ex, _ = run1(lim(bar(10.7, 10.7, 9.9, 10.2)))
    assert (tr["outcome"], tr["fill"]) == ("stopped_in_fill_minute", 10.6) and approx(ex["rs"][0], -1.2)
    # a stop-limit that triggers at the open is the same case; one that opened UNDER its level is not (the low may come first)
    r = both(flat(over={**BREAK_BACK, 30: bar(10.53, 10.7, 9.95, 10.6), **at(10.6, 31, 390)}), adr=0.08)
    assert (r["outcome"], r["fill"], r["sold_px"]) == ("stopped_in_fill_minute", 10.53, 10.0)
    r = both(flat(over={**BREAK_BACK, 30: bar(10.45, 10.7, 9.95, 10.6), **at(10.6, 31, 390)}), adr=0.08)
    assert (r["outcome"], r["stop_check"], r["stop"], r["adverse_stop"]) == ("filled", "lower", 9.95, True)


def test_a_stop_inside_the_fill_minute_frees_the_slot_at_the_next_tick():
    b = flat(over={20: bar(10.0, 10.6, 10.0, 10.58), 21: bar(9.9969, 9.9969, 9.9969, 9.9969), **at(10.4, 22, 390)})
    tr, after = book([("A", 2, REST, 0.05), ("B", 1, b, 0.08)], 1)
    assert tr["B"]["outcome"] == "filled_degenerate"
    assert (tr["A"]["hold_first_m"], tr["A"]["seat_m"], tr["A"]["seat_break_m"]) == (21, 22, 20) and after == []


# ── review 2026-12-21: R in units of the sized risk ──────────────────────────────────────────────
def test_r_in_sized_risk_units():
    # filled 10.05 on a one-print bar: 0.05 a share at risk against the 0.50 the order was sized on. Day-0 third at the
    # 10.60 open, the rest at cost: 0.55 / 3 a share = 3.67 "R" on the fill's own risk, 0.367 of the risk sized
    tr, ex, _ = run1(lim(bar(10.05, 10.05, 10.05, 10.05)), fwd=[(10.6, 10.6, 10.0, 10.1)])
    assert tr["outcome"] == "filled" and approx(ex["r"][0], 0.55 / 3 / 0.05, 1e-6)
    assert approx(ex["rs"][0], 0.55 / 3 / 0.50, 1e-6) and approx(ex["rs"][2], (0.55 / 3 - 0.04) / 0.50, 1e-6)
    assert W.arm_cells(lim_done(10.05), True)["risk_ratio"] == 0.1
    # a fill AT the level: the two units are the same
    x = filled_name(10.0)
    ex = E.exit_trade(x, closes_before=BEFORE, fwd=daily([]), raw_factor=1.0)
    assert approx(ex["r"][0], ex["rs"][0]) and approx(ex["r"][2], ex["rs"][2])
    # after a re-price the sized risk is level - the RE-PLACED stop (9.95): 0.55
    y = nd("Y", 1, flat(over={**BREAK_BACK, 25: bar(10.4, 10.4, 9.95, 10.3), 30: bar(10.45, 10.7, 10.45, 10.6), **at(10.6, 31, 390)}), adr=0.06)
    E.run_day(DAY, [y], slots=None, carried=[])
    assert approx(y.pos["planned"], 0.55)


def lim_done(px):
    x = lim(bar(px, px, px, px))
    E.run_day(DAY, [x], slots=None, carried=[])
    return x


# ── review 2026-12-21: missed for want of a slot, the live reading ───────────────────────────────
def test_missed_slot_is_the_live_definition():
    wide = flat(over={**BREAK_BACK, **at(10.4, 21, 40), 40: bar(10.4, 10.4, 9.8, 10.4), **at(10.4, 41, 390)})
    tr, _ = book([("A", 2, wide, 0.05), ("B", 1, REST, 0.05)], 1)
    assert (tr["A"]["outcome"], tr["A"]["holds"], tr["A"]["missed_slot"]) == ("abstain", 2, True)     # live: a skipped row
    assert tr["B"]["missed_slot"] is False
    row = {"status": "skipped"}
    assert bve._never_seated({"A": {"list_rank": 2}}, {"A": row}) == ["A"]
    tr, _ = book([("A", 2, REST, 0.05), ("B", 1, REST, 0.05)], 1)
    assert (tr["A"]["outcome"], tr["A"]["missed_slot"]) == ("missed_by_slots", True)
    tr, _ = book([("A", 2, wide, 0.05)], 1)
    assert (tr["A"]["outcome"], tr["A"]["missed_slot"]) == ("cancelled", False)                      # had its slot


# ── review 2026-12-21: the rescale ───────────────────────────────────────────────────────────────
def scaled_day(high, base, k):
    d = flat(base * k)
    d[20] = bar(base * k, high, base * k, base * k); d[20]["volume"] = 1.0
    return d


def test_a_touch_stays_a_touch_after_the_rescale():
    for high, r, level, base in ((72.7, 0.1, 7.27, 7.0), (36.35, 0.2, 7.27, 7.0), (6199.2, 0.1, 619.92, 600.0), (407.6, 0.05, 20.38, 20.0),
                                 (100.0, 1 / 30, 3.3333, 3.2)):                  # 1/30: the daily store rounds 3.33333.. to 3.3333
        d = scaled_day(high, base, 1 / r)
        assert both(E.rescale(d, r), level=level, adr=0.2)["outcome"] == "never_placed", (high, r)
        up = scaled_day(high + 0.01, base, 1 / r)
        assert both(E.rescale(up, r), level=level, adr=0.2)["seat_m"] == 21, (high, r)    # one minute-store cent through still breaks


def test_exact_split_ratios_outside_the_usual_table():
    for k in (6.6, 16, 22, 24, 1500):
        assert E.split_factor(10.0 * k, 9.0 * k, 10.0, 9.0) == (1 / k, "rescaled"), k
    assert E.split_factor(137.0, 123.3, 10.0, 9.0) == (None, "minute_daily_mismatch")     # 1:13.7 agrees at both ends: still dropped


# ── review 2026-12-21: the walk's guards and what a row says ─────────────────────────────────────
def refused(f, *a, why="", **k):
    """f refuses, and for the reason named (`why` in the message)"""
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            f(*a, **k)
    except SystemExit as e:
        assert why in out.getvalue(), out.getvalue()
        return e.code == 2
    return False


ALL = ["2017-03-02", "2017-03-03", "2017-03-06", "2020-12-31", "2021-01-04"]


def test_days_must_be_one_unbroken_part_and_2021_is_held_back():
    ok = dict(count_only=False, has_carry=False, released=False)
    assert W.check_days(ALL, ALL[:2], **ok) is False
    assert refused(W.check_days, ALL, [ALL[0], ALL[2]], why="skips listed", **ok)                              # a skipped session
    assert refused(W.check_days, ALL, ALL[1:3], why="pass --carry-in", **ok)                                      # not the first day, no carry
    assert W.check_days(ALL, ALL[1:3], count_only=False, has_carry=True, released=False) is False
    assert refused(W.check_days, ALL, [ALL[1], ALL[3]], count_only=False, has_carry=True, released=False)
    assert refused(W.check_days, ALL, ALL[:2], count_only=False, has_carry=True, released=False)   # a carry before the first day
    assert refused(W.check_days, ALL, ALL, why="held back", **ok)                                           # 2021 inside
    assert W.check_days(ALL, ALL, count_only=False, has_carry=False, released=True) is False
    assert W.check_days(ALL, [ALL[0], ALL[4]], count_only=True, has_carry=False, released=False) is True      # a cold smoke says so


def test_carry_must_come_from_the_same_registered_chain():
    st = {"registered": "abc", "code": {"x": "1"}, "list_sha": "L", "data": {"minutes": ["m"]}}
    cin = {"first_day": ALL[0], "last_day": ALL[1], "carried": {}, "stamp": st}
    assert W.check_carry(cin, ALL, ALL[2:4], st) is None
    assert refused(W.check_carry, cin, ALL, ALL[3:4], st)                                  # days skipped between the parts
    assert refused(W.check_carry, dict(cin, first_day=ALL[1]), ALL, ALL[2:4], st)          # a chain that started cold
    assert refused(W.check_carry, {"last_day": ALL[1], "carried": {}, "list_sha": "L"}, ALL, ALL[2:4], st)   # the old carry format
    for k, v in (("registered", "def"), ("code", {"x": "2"}), ("list_sha", "M"), ("data", {"minutes": ["n"]})):
        assert refused(W.check_carry, dict(cin, stamp=dict(st, **{k: v})), ALL, ALL[2:4], st), k


def test_count_only_never_reads_or_writes_a_carry():
    out = os.path.join(HERE, "never_written.pkl")
    for flag in ("--carry-out", "--carry-in"):
        r = subprocess.run([sys.executable, "-B", os.path.join(HERE, "02_walk_own.py"), "--count-only", "--days", "2017-03-03", flag, out,
                            "--tag", "never_written"], capture_output=True, text=True)
        assert r.returncode == 2 and "REFUSED" in r.stdout, r.stdout + r.stderr
    assert not [f for f in os.listdir(HERE) if "never_written" in f]


def fake_git(files, ancestors=()):
    class R:
        def __init__(self, code, out=b""):
            self.returncode, self.stdout = code, out
    def git(*a):
        if a[0] == "rev-parse":
            c = a[2].split("^")[0]
            return R(0, c.encode()) if c in files else R(1)
        if a[0] in ("cat-file", "show"):
            c, rel = a[-1].split(":", 1)
            return R(0, files[c][rel]) if rel in files.get(c, {}) else R(1)
        return R(0 if (a[-2], a[-1]) in ancestors else 1)
    return git


def test_registration_ties_down_all_loaded_code_the_list_and_the_data():
    code = W.code_files()
    for rel in ("agents/market_intelligence/broker/breakout_v1_entry.py", "agents/market_intelligence/broker/breakout_pp_rules.py",
                "agents/market_intelligence/broker/order_manager.py", "agents/market_intelligence/consolidation_breakout.py",
                "agents/market_intelligence/consolidation_breakout_pp.py", "scripts/probes/_breakout_v1_replay_1101/v1_replay.py",
                "scripts/probes/_scoreboard_own_1221/own_engine.py", "scripts/probes/_scoreboard_own_1221/02_walk_own.py"):
        assert rel in code, rel
    rels = code + [W.LIST_REL, W.PINS_REL]
    blobs = {W.DOC_REL: b"doc", **{r: open(os.path.join(E.REPO, r), "rb").read() for r in rels}}
    keep = W.git
    try:
        W.git = fake_git({"good": blobs})
        assert W.check_registered("good")[0] == "good"
        assert refused(W.check_registered, None) and refused(W.check_registered, "nope")
        for rel in (W.DOC_REL, W.LIST_REL, W.PINS_REL, "agents/market_intelligence/broker/breakout_pp_rules.py",
                    "scripts/probes/_breakout_v1_replay_1101/v1_replay.py"):
            W.git = fake_git({"bad": {k: v for k, v in blobs.items() if k != rel}})
            assert refused(W.check_registered, "bad"), rel
            if rel != W.DOC_REL:
                W.git = fake_git({"bad": dict(blobs, **{rel: b"other"})})
                assert refused(W.check_registered, "bad"), rel
        # 2021: another commit, after the registration
        W.git = fake_git({"good": blobs, "later": blobs, "side": blobs}, {("good", "later")})
        assert W.check_release("later", "good") == "later"
        assert refused(W.check_release, "good", "good") and refused(W.check_release, "side", "good")
    finally:
        W.git = keep


def test_data_pins_and_coverage(tmp=None):
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        a, b = os.path.join(d, "a"), os.path.join(d, "b")
        for f, done in ((a, "2017-03-02|X|390|ok\n"), (b, "2017-03-02|Y|390|ok\n")):
            os.mkdir(f); open(os.path.join(f, "_done.psv"), "w").write(done); open(os.path.join(f, "2017-03-02.psv.gz"), "wb").write(b"z")
        full, short = W.folder_pins([a, b]), W.folder_pins([a])
        assert W.pin_problems({"minutes": full}, {"minutes": full}) == [] and W.pin_problems({"minutes": full}, {"minutes": short})
        open(os.path.join(b, "2017-03-02.psv.gz"), "ab").write(b"more")
        assert W.pin_problems({"minutes": full}, {"minutes": W.folder_pins([a, b])})
        by_e = {"2017-03-02": [{"ticker": "X"}, {"ticker": "Y"}]}
        assert W.uncovered(W.Minutes([a, b]), by_e, ["2017-03-02"]) == []
        assert W.uncovered(W.Minutes([a]), by_e, ["2017-03-02"]) == [("2017-03-02", "Y")]       # --extra-minutes forgotten


def daily_name(rows, breaks=()):
    """a name filled 10.50 / stop 10.00 on E = 2020-01-02 with E's bar + `rows` in the daily store"""
    d0 = date(2020, 1, 2)
    al = [(10.0, 10.7, 10.0, 10.6)] + list(rows)
    bars = cb.daily_bars_from_arrays([d0 + timedelta(days=i) for i in range(len(al))], *[[r[k] for r in al] for k in range(4)], [1.0] * len(al))
    x = filled_name(10.6)
    x.daily = (bars, list(range(len(al))), 0, 1.0)
    return x, bars


REUSED = [(10.6, 10.9, 10.55, 10.7), (100.0, 101.0, 99.0, 100.0)] + [(100.0, 101.0, 99.0, 100.0)] * 5


def test_identity_break_after_the_buy_day_is_named_and_read_both_ways():
    x, bars = daily_name(REUSED)
    ords = E.VR.np.array([date(2020, 1, 4).toordinal()])
    ex = W.make_exit_fn(False, {"X": ords})(x)
    assert ex["rs"][0] > 50 and ex["cut"]["status"] == "degraded" and approx(ex["cut"]["rs"][0], 0.4)     # marked at 10.70
    x.exit = ex
    c = W.arm_cells(x, False)
    assert (c["cut_status"], c["cut_mature"]) == ("degraded", False) and approx(c["cut_rs_2c"], (0.2 - 0.04) / 0.5) and c["rs_0c"] > 50
    f = W.fwd_facts(x.daily, ords, {"2020-01-04": "jump"}, date(2022, 6, 30))
    assert f == {"fwd_sessions": 7, "fwd_end": "bars_end", "break_after_E": "2020-01-04:jump"}
    # no break ahead: the two readings are one
    ex = W.make_exit_fn(False, {})(x)
    assert ex["cut"]["rs"] == ex["rs"] and W.fwd_facts(x.daily, None, {}, date(2022, 6, 30))["break_after_E"] == ""


def test_why_the_forward_bars_end():
    q = (10.6, 10.7, 10.55, 10.6)
    x, bars = daily_name([q] * 3)
    assert W.fwd_facts(x.daily, None, {}, date(2022, 6, 30))["fwd_end"] == "bars_end"              # bought out / delisted
    assert W.fwd_facts(x.daily, None, {}, bars.dates[-1])["fwd_end"] == "store_end"
    assert W.fwd_facts((bars, [0, 1, 3, 4], 0, 1.0), None, {}, date(2022, 6, 30)) == {"fwd_sessions": 1, "fwd_end": "hole", "break_after_E": ""}
    x, bars = daily_name([q] * 130)
    assert W.fwd_facts(x.daily, None, {}, date(2022, 6, 30)) == {"fwd_sessions": 121, "fwd_end": "full", "break_after_E": ""}
    assert {"fwd_end", "fwd_sessions", "break_after_E"} <= set(W.BASE_COLS)


def test_count_only_columns_and_errors_carry_no_price():
    assert not set(W.PRICE_COLS) & set(W.BLIND_COLS + W.BASE_COLS)
    x, _ = daily_name(REUSED)
    x.exit = W.make_exit_fn(True, {})(x)
    assert set(x.exit) == {"free_j", "free_minute", "at_open", "free_date"}
    assert set(W.arm_cells(x, True)) == set(W.BLIND_COLS)
    keep = VR.exit_one
    def boom(**k):
        raise AssertionError(f"stepper != walk_pp: fill {k['fill']} stop {k['stop']}")
    try:
        VR.exit_one = boom
        try:
            W.make_exit_fn(True, {})(x)
            raise SystemError("no error")
        except RuntimeError as e:
            assert str(e) == "the exit walk failed on 2020-01-02 X (AssertionError)" and e.__suppress_context__
    finally:
        VR.exit_one = keep


def test_registered_walk_end_to_end_on_synthetic_data():
    """The registered path of `main` (guards, price columns, carry from part to part) on ONE invented stock in invented stores.
    Every real loader is replaced, so a guard that fails to refuse can never reach a real row."""
    import csv, gzip, json, tempfile
    from pathlib import Path
    from types import SimpleNamespace
    days = [date(2019, 12, 31), date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6), date(2020, 1, 7), date(2020, 1, 8)]
    ohlc = [(10.0, 10.7, 10.0, 10.6), (10.1, 10.7, 10.05, 10.6)] + [(10.6, 10.9, 10.55, 10.7)] * 4
    bars = cb.daily_bars_from_arrays(days, *[[r[k] for r in ohlc] for k in range(4)], [1.0] * 6)
    row = lambda e: {"E": e, "ticker": "ZZ", "list_rank": "1", "level": "10.5", "adr20": "0.05", "vol_bar": "1000000"}      # noqa: E731
    by_e = {"2019-12-31": [row("2019-12-31")], "2020-01-02": [row("2020-01-02")]}
    d = flat(over={**BREAK_BACK, 30: bar(10.45, 10.7, 10.45, 10.6), **at(10.6, 31, 390)})
    S = SimpleNamespace(D=SimpleNamespace(cal=days, tid={"ZZ": 0}, start=[0]), raw_factor=[1.0] * 6, breaks={"ZZ": VR.np.array([days[3].toordinal()])})
    with tempfile.TemporaryDirectory() as t:
        mdir = Path(t) / "m"; mdir.mkdir(); (Path(t) / "pins").mkdir()
        (mdir / "_done.psv").write_text("".join(f"{e}|ZZ|390|ok\n" for e in by_e))
        for e in by_e:
            with gzip.open(mdir / f"{e}.psv.gz", "wt") as fh:
                fh.writelines(f"ZZ|{m}|{b['open']}|{b['high']}|{b['low']}|{b['close']}|{b['volume']}\n" for m, b in sorted(d.items()))
        loaded = []
        fake = {"HERE": t, "PRE_MINUTES": mdir, "read_walk_rows": lambda p: (by_e, {}), "PINS_REL": os.path.join(t, "pins", "pins.json"),
                "check_registered": lambda c: ("c" * 40, {W.LIST_REL: "L", "x.py": "1"}), "break_kinds": lambda p: {"ZZ": {"2020-01-06": "jump"}},
                "data_pins": lambda dirs: {"minutes": W.folder_pins(dirs)}}
        keep, keep_store, keep_bars = {k: getattr(W, k) for k in fake}, VR.load_store, W.AR.bars_for
        try:
            for k, v in fake.items():
                setattr(W, k, v)
            VR.load_store = lambda era: loaded.append(era) or S
            W.AR.bars_for = lambda D, k: (bars, VR.np.arange(6))
            assert W.main(["--write-pins"]) == 0
            go = ["--list", os.path.join(E.REPO, W.LIST_REL), "--registered", "c", "--years"]
            c1, c2 = os.path.join(t, "c1.pkl"), os.path.join(t, "c2.pkl")
            assert refused(W.main, go + ["2020"], why="pass --carry-in")                                          # no carry for the second part
            assert refused(W.main, go + ["2019", "--extra-minutes", str(mdir)], why="pins.json holds (minutes)")            # other folders than pins.json
            assert refused(W.main, ["--registered", "c", "--days", "2019-12-31"], why="named by --years")
            gone = by_e["2019-12-31"]
            by_e["2019-12-31"] = gone + [dict(gone[0], ticker="QQ")]
            assert refused(W.main, go + ["2019"], why="1 walk rows were never asked for")                                          # a name no folder was asked for
            by_e["2019-12-31"] = gone
            assert loaded == [] and not [f for f in os.listdir(t) if f.startswith("walk_")]    # every refusal leaves nothing behind
            assert W.main(go + ["2019", "--carry-out", c1]) == 0
            assert refused(W.main, go + ["2019", "--carry-out", c1], why="runs once")                       # runs once
            assert W.main(go + ["2020", "--carry-in", c1, "--carry-out", c2]) == 0
            r1, r2 = (next(csv.DictReader(gzip.open(os.path.join(t, f"walk_{y}.tsv.gz"), "rt"), delimiter="\t")) for y in (2019, 2020))
            # bought 10.50, stop 10.00; +1R (11.00) never trades: cut at the session-3 close 10.70 = +0.40R, 0.32R at 2 cents
            for arm in ("u", "s"):
                assert (r1[f"{arm}_outcome"], r1[f"{arm}_exit_kind"], r1[f"{arm}_free_date"]) == ("filled", "cut", "2020-01-06")
                assert approx(float(r1[f"{arm}_rs_0c"]), 0.4) and approx(float(r1[f"{arm}_r_2c"]), 0.32)
                # the break on 01-06 (session 3): the cut reading is a mark at the 01-03 close, the same price here, not a sale
                assert (r1[f"{arm}_cut_status"], r1[f"{arm}_cut_mature"]) == ("degraded", "False") and approx(float(r1[f"{arm}_cut_rs_0c"]), 0.4)
                assert r2[f"{arm}_outcome"] == "blocked_ticker"                            # still held: the carry reached the second part
            assert (r1["fwd_end"], r1["fwd_sessions"], r1["break_after_E"]) == ("store_end", "5", "2020-01-06:jump")
            assert "REGISTERED at " + "c" * 40 in open(os.path.join(t, "walk_2019.txt")).read()
            assert json.load(open(os.path.join(t, "pins", "pins.json")))["minutes"][0]["day_files"] == 2
        finally:
            for k, v in keep.items():
                setattr(W, k, v)
            VR.load_store, W.AR.bars_for = keep_store, keep_bars


def test_the_header_states_the_half_days_that_exist():
    n = sum(1 for d in E.X.A.EARLY_CLOSE if W.E_FIRST <= d <= W.E_LAST)
    assert n == 11 and "11 early closes" in W.__doc__


# ── the copies are pinned to the live source; the walk refuses without a registration ────────────
def test_copies_match_order_manager_source():
    src = open(os.path.join(E.REPO, "agents", "market_intelligence", "broker", "order_manager.py")).read()
    assert 'CHASE_RISK_INFLATION_CAP = float(os.getenv("CHASE_RISK_INFLATION_CAP", "1.5"))' in src and E.CHASE_CAP == 1.5
    assert 'if latest and latest.get("price") and float(latest["price"]) > orb_high_f:' in src
    assert 'return "limit", round(float(latest["price"]) * 1.002, 2)' in src and E.FALLBACK_X == 1.002
    assert re.search(r"planned = orb_high_f - stop_loss_f\s+actual = fallback_limit - stop_loss_f\s+"
                     r"if planned > 0 and actual <= CHASE_RISK_INFLATION_CAP \* planned:\s+return None", src)
    assert E.stop_limit_buy_price(10.5) == 10.55 and E.stop_limit_buy_price(1.0) == 1.02
    assert (E.FIRST, E.EOD, E.OR, bve.BREAK_LOOKBACK_MINUTES, E.SLOTS, bve.VOLUME_PACE_GATE) == (5, 385, 5, 2, 5, False)
    assert E.pick_entry(10.5, 10.5) == ("stop_limit", None) and E.pick_entry(10.5, 10.58) == ("limit", 10.6)
    assert E.chase_cap_reason(10.5, 10.0, 10.75) is None and E.chase_cap_reason(10.5, 10.0, 10.76) is not None
    assert E.width_reason(10.5, 10.0, 0.05, 10.4) is None and E.width_reason(10.5, 10.0, 0.05, 10.58).startswith("setup:stop_too_wide")
    assert bve.alpaca is not E._LATEST                                              # the stand-in never stays installed


def test_walk_refuses_without_a_registration():
    walk = os.path.join(HERE, "02_walk_own.py")
    r = subprocess.run([sys.executable, "-B", walk, "--list", os.path.join(HERE, "list_all.tsv.gz")], capture_output=True, text=True)
    assert r.returncode != 0 and "REFUSED" in (r.stdout + r.stderr)
    r = subprocess.run([sys.executable, "-B", walk, "--list", os.path.join(HERE, "list_all.tsv.gz"), "--registered", "HEAD~500"],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "REFUSED" in (r.stdout + r.stderr)


if __name__ == "__main__":
    fails = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_") and callable(f):
            try:
                f(); print("ok  ", k)
            except (Exception, SystemExit) as e:  # noqa: BLE001
                fails += 1; print("FAIL", k, type(e).__name__, str(e)[:300])
    sys.exit(1 if fails else 0)
