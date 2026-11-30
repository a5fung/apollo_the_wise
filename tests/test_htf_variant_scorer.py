"""HTF buy-point variants side by side (2026-11-29) - the offline SCORER (`htf_variant_scorer.py`, pure).

Every number below is worked by hand from the fixture bars in the comments beside it:
  * each ENTRY (the flag-high buy stop-limit with and without the live volume test, the dead-volume inside day,
    the double inside day, the depth hybrid) fills where and when its rule says;
  * each STOP (ours = `prepare_htf_breakout_order`'s, the inside day's low, the 5-session low held to 3-8%, flat
    5%, the flag low) lands on its hand-computed price;
  * the ORDER inside the entry day comes from the minute bars: a low BEFORE the fill is not a stop-out, a low
    after it is; an inside-day order is cancelled only by a trade under its low that comes BEFORE the fill;
  * one trade per flag per variant; a session with no minute bars is an abstain, never a daily-bar guess;
  * the two exits are the SHIPPED functions (`_htf_settle_from_bars`, `_htf_management_replay`), pinned here;
  * the module binds no I/O, loads no order path, and nothing live reads its table.
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from agents.market_intelligence import flag_detector as fd
from agents.market_intelligence import htf_variant_scorer as sc

ROOT = Path(__file__).resolve().parent.parent


def _sessions(start: dt.date, n: int) -> list:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


CAL = _sessions(dt.date(2026, 3, 2), 260)
P = 60                      # the pole top's session index
V = {v.key: v for v in sc.REGISTRY}


def flat(n, o, h, l, c, v=5000.0):
    return [(o, h, l, c, v)] * n


class Fx:
    """One recorded flag. Sessions 0..59 flat at 8.00 on 1M shares; the pole top (session 60) 9.00 / 10.00 / 8.90 /
    9.80 on 3M; every later day is added by the test."""

    def __init__(self, ticker="AAA", feed="sip"):
        self.ticker, self.feed = ticker, feed
        self.daily = {i: (8.0, 8.1, 7.9, 8.0, 1e6) for i in range(P)}
        self.daily[P] = (9.0, 10.0, 8.9, 9.8, 3e6)
        self.nights, self.minutes = {}, {}

    def day(self, i, o, h, l, c, v=1e6):
        self.daily[i] = (o, h, l, c, v)
        return self

    def night(self, i, stage="TIGHTENING", **kw):
        self.nights[i] = {"stage": stage, "base_high": 10.0, "base_low": 9.3, "base_age": i - P, "sma_10": 9.4,
                          "sma_20": 9.0, "pivot_high_price": 10.0, **kw}
        return self

    def mins(self, i, bars):
        self.minutes[i] = bars
        return self

    def drift(self, start, n, px, step=1.005):
        """n rising sessions from `start`: each closes `step` above the last, low 1% under, high 1% over."""
        for i in range(start, start + n):
            px = round(px * step, 4)
            self.daily[i] = (px, round(px * 1.01, 4), round(px * 0.99, 4), px, 1e6)
        return self

    def row(self):
        idx = sorted(self.daily)
        assert idx == list(range(len(idx)))
        mins = {}
        for i, bars in self.minutes.items():
            mins[CAL[i].isoformat()] = None if bars is None else {
                "m": list(range(len(bars))), **{k: [b[j] for b in bars] for j, k in enumerate("ohlcv")}}
        return {"ticker": self.ticker, "pivot_high_date": CAL[P], "first_scan_date": CAL[min(self.nights)],
                "last_open_date": CAL[max(self.nights)], "status": "ended", "end_reason": "break",
                "pivot_high_price": 10.0, "minutes_feed": self.feed, "minute_end_date": None, "fwd_n": 0,
                "fwd_cut": None, "complete": False, "daily_n": len(idx),
                "nights": {CAL[i].isoformat(): n for i, n in self.nights.items()},
                "daily": {"d": [CAL[i].isoformat() for i in idx],
                          **{k: [self.daily[i][j] for i in idx] for j, k in enumerate("ohlcv")}},
                "minutes": mins}


# The break day's minutes: ten quiet bars at 9.60 (low 9.50), then bar 10 opens 9.90 and trades 10.10 on 100,000
# shares, then the stock sits above 10.00.
BREAK_MINUTES = flat(10, 9.6, 9.7, 9.5, 9.6) + [(9.9, 10.1, 9.9, 10.05, 100000.0)] + flat(379, 10.2, 10.6, 10.0, 10.2)


def break_fx(minutes=None, feed="sip", **night_kw) -> Fx:
    """A flag that reads TIGHTENING on nights 63-65 (flag high 10.00, flag low 9.30, 10-day 9.40, 20-day 9.00) and
    trades through 10.00 on session 66 (9.60 / 10.60 / 9.50 / 10.50 on 2M); then 11.00 and 12.00 highs."""
    f = Fx(feed=feed)
    for i in range(61, 66):
        f.day(i, 9.5, 9.6, 9.3, 9.5)
    for i in (63, 64, 65):
        f.night(i, **night_kw)
    f.day(66, 9.6, 10.6, 9.5, 10.5, 2e6).mins(66, BREAK_MINUTES if minutes is None else minutes)
    f.day(67, 10.5, 11.0, 10.4, 10.9).day(68, 10.9, 12.0, 10.8, 11.9)
    return f.drift(69, 130, 11.9)


def inside_fx(entry_minutes=None, **night_kw) -> Fx:
    """Nights 63 and 64 TIGHTENING (flag low 9.20). Session 63 is 9.50 / 9.70 / 9.20; session 64 is an INSIDE day
    9.50 / 9.60 / 9.30 on 400,000 shares - the lowest of the flag's four sessions (1M, 1M, 1M, 0.4M). Session 65
    trades through 9.60 in minute 5 (that bar opens 9.55)."""
    f = Fx()
    f.day(61, 9.5, 9.6, 9.3, 9.5).day(62, 9.5, 9.8, 9.3, 9.5).day(63, 9.5, 9.7, 9.2, 9.5)
    f.day(64, 9.5, 9.6, 9.3, 9.45, 4e5)
    for i in (63, 64):
        f.night(i, **{"base_low": 9.2, **night_kw})
    mins = (flat(5, 9.45, 9.5, 9.4, 9.45) + [(9.55, 9.7, 9.5, 9.65, 5000.0)] + flat(384, 9.65, 9.8, 9.6, 9.7)
            if entry_minutes is None else entry_minutes)
    f.day(65, 9.45, 9.8, 9.4, 9.7).mins(65, mins)
    return f.drift(66, 130, 9.7)


def one(fx: Fx, key: str):
    """(the variant's trade on this one flag or None, its counts)."""
    res = sc.score([fx.row()], (V[key],))["variants"][0]
    assert len(res["trade_rows"]) <= 1
    return (res["trade_rows"][0] if res["trade_rows"] else None), res["counts"]


def fixture_rows() -> list:
    """Three flags: a flag-high break that reaches +3R, an inside-day buy, a deep (18%) flag with an inside day."""
    a = break_fx().row()
    b = dict(inside_fx().row(), ticker="BBB")
    c = dict(inside_fx(base_low=8.2).row(), ticker="CCC")
    return [a, b, c]


class TestTheRegistry:
    def test_it_resolves_and_names_the_live_rule_first(self):
        assert len(sc.REGISTRY) == 14 and len(V) == 14 and sc.REGISTRY[0].key == "a_live"
        assert (V["a_live"].entry, V["a_live"].stop, V["a_live"].exit) == ("flag_high_live", "ours", "e1")
        assert {v.entry for v in sc.REGISTRY} == set(sc.ENTRIES)
        assert {v.stop for v in sc.REGISTRY} == set(sc.STOPS) and {v.exit for v in sc.REGISTRY} == set(sc.EXITS)
        assert all(v.note and v.label for v in sc.REGISTRY)
        # every variant scores every fixture flag without raising
        res = sc.score(fixture_rows())
        assert [s["key"] for s in res["variants"]] == [v.key for v in sc.REGISTRY] and res["n_flags"] == 3

    @pytest.mark.parametrize("kw", [dict(entry="nope"), dict(stop="nope"), dict(exit="nope"),
                                    dict(entry="flag_high_live", stop="s0"), dict(entry="flag_high", stop="s0"),
                                    dict(entry="inside_day", stop="ours"), dict(entry="hybrid", stop="ours")])
    def test_an_undefined_combination_is_refused(self, kw):
        with pytest.raises(ValueError):
            sc.Variant("bad", "bad", **kw)

    def test_the_constants_are_the_shipped_ones(self):
        from agents.market_intelligence import htf_variant_recorder as rec
        assert sc.E2_HORIZON == rec.FWD_SESSIONS == 120 and sc.S_VALID_SESSIONS == rec.ORDER_SESSIONS == 3
        assert sc.MAX_STOP == fd._HTF_MAX_LOSS_PCT == 0.08 and sc.TARGET_R == fd._HTF_BREAKOUT_TARGET_R == 3.0
        assert sc.POP_STAGES == rec.OPEN_STAGES


class TestFlagHigh:
    def test_the_live_rule_fills_at_the_flag_high_with_our_stop_and_reaches_3r(self):
        t, counts = one(break_fx(), "a_live")
        spec, reject = fd.prepare_htf_breakout_order(base_high=10.0, base_low=9.3, sma_10=9.4, sma_20=9.0)
        assert reject is None and spec["stop_kind"] == "sma_10"       # 9.40: the tightest of 9.30 / 9.40 inside 8%
        assert (t["fill"], t["stop"]) == (spec["entry_price"], spec["stop_loss_price"]) == (10.0, 9.4)
        assert t["fill_minute"] == 10 and t["entry_date"] == CAL[66] and t["signal_date"] == CAL[65]
        assert t["leg"] == "flag_high" and t["width_pct"] == pytest.approx(0.06)
        # +3R = 10.00 + 3 x 0.60 = 11.80: the entry day tops at 10.60, session 67 at 11.00, session 68 trades 12.00
        assert (t["status"], t["r"], t["mature"], t["same_day_stop"]) == ("capture", 3.0, True, False)
        assert t["pct"] == pytest.approx(0.18) and counts["volume_test:minute_pace"] == 1

    def test_the_managed_exit_is_the_shipped_replay(self):
        # (1) a trend that never closes under its averages: still open after 120 sessions -> marked at that close
        fx = break_fx()
        t, _ = one(fx, "b_live_mgmt")
        f = sc.Flag(fx.row())
        seg = f.bars[: 66 + 121]
        mg = fd._htf_management_replay(seg, 66, entry_price=10.0, initial_stop=9.4, shares=1000.0)
        assert mg["status"] == "open" and any(e["type"] == "scale_out" for e in mg["events"])   # the 40% sale ran
        mark = mg["realized_r"] + mg["remaining_shares"] / 1000.0 * (seg[-1]["c"] - 10.0) / 0.6
        assert (t["status"], t["mature"]) == ("open_at_horizon", True) and t["r"] == pytest.approx(mark)
        assert seg[-1]["date"] == CAL[66 + 120].isoformat()
        # (2) the same trend breaking down on session 100: the shipped replay's own exit and R
        fx = break_fx()
        last = fx.daily[99][3]
        fx.drift(100, 99, last * 0.80, step=0.999)
        t, _ = one(fx, "b_live_mgmt")
        mg = fd._htf_management_replay(sc.Flag(fx.row()).bars[: 66 + 121], 66, entry_price=10.0, initial_stop=9.4,
                                       shares=1000.0)
        assert mg["status"] == "closed_trail_exit"
        assert (t["r"], t["status"], t["mature"]) == (mg["realized_r"], "closed_trail_exit", True)

    def test_a_low_before_the_fill_is_not_a_stop_out(self):
        """The daily bar's low is 9.30 - UNDER the 9.40 stop - but it printed in the first ten minutes, before the
        10.00 fill in minute 10. The prereg's daily rule booked -1R; the minutes say the trade was never stopped."""
        early = flat(10, 9.6, 9.7, 9.3, 9.6) + BREAK_MINUTES[10:]
        fx = break_fx(early).day(66, 9.6, 10.6, 9.3, 10.5, 2e6)
        e1, _ = one(fx, "a_live")
        e2, _ = one(fx, "b_live_mgmt")
        assert (e1["status"], e1["r"]) == ("capture", 3.0) and not e1["same_day_stop"]
        assert e2["status"] != "entry_day_stop" and not e2["same_day_stop"]

    def test_a_low_after_the_fill_is_a_same_day_stop_out(self):
        late = BREAK_MINUTES[:11] + flat(20, 10.2, 10.3, 10.0, 10.2) + [(10.0, 10.0, 9.35, 9.5, 5000.0)] \
            + flat(358, 9.5, 9.6, 9.45, 9.5)
        fx = break_fx(late).day(66, 9.6, 10.3, 9.35, 9.5, 2e6)
        for key, status in (("a_live", "stop"), ("b_live_mgmt", "entry_day_stop")):
            t, _ = one(fx, key)
            assert (t["status"], t["r"], t["same_day_stop"], t["mature"]) == (status, -1.0, True, True)
            assert t["pct"] == pytest.approx(-0.06)

    def test_the_3r_bet_is_decided_inside_the_entry_day_in_minute_order(self):
        up = BREAK_MINUTES[:11] + [(10.2, 11.9, 10.1, 11.8, 5000.0)] + flat(378, 11.0, 11.2, 9.0, 11.0)
        t, _ = one(break_fx(up).day(66, 9.6, 11.9, 9.0, 11.0, 2e6), "a_live")       # +3R first, the 9.00 low after
        assert (t["status"], t["r"], t["same_day_stop"]) == ("capture", 3.0, False)
        dn = BREAK_MINUTES[:11] + [(10.0, 10.1, 9.0, 9.5, 5000.0)] + flat(378, 11.0, 12.0, 10.9, 11.0)
        t, _ = one(break_fx(dn).day(66, 9.6, 12.0, 9.0, 11.0, 2e6), "a_live")       # the stop first
        assert (t["status"], t["r"], t["same_day_stop"]) == ("stop", -1.0, True)

    def test_the_live_volume_test_is_the_5_minute_scans(self):
        """adv = 1,000,000 (the median of the 20 sessions before). Quiet minutes: by the 09:45 tick 15 bars x 5,000
        = 75,000 shares -> a 1.95M pace, enough - but under the first half-hour's 15% floor (150,000); by 10:00
        150,000 shares -> pace 1.95M and past the floor, so the scan fires at 10:00 when the price is still up."""
        quiet = flat(10, 9.6, 9.7, 9.5, 9.6) + flat(380, 10.05, 10.1, 9.9, 10.05)
        f = sc.Flag(break_fx(quiet).row())
        assert sc.adv20(f, 66) == 1_000_000
        assert sc.scan_confirms(f, 66, f.minutes[CAL[66]], 10.0) == (True, "minute_pace")
        thin = [(o, h, l, c, 100.0) for o, h, l, c, _v in BREAK_MINUTES]                           # 39,000 all day
        t, counts = one(break_fx(thin), "a_live")
        assert t is None and counts["break_without_volume"] == 1 and counts["no_entry:no_break"] == 1
        t, _ = one(break_fx(thin), "c_fh_novol")                  # the plain buy stop takes it: no volume test
        assert (t["fill"], t["fill_minute"], t["stop"]) == (10.0, 10, 9.4)
        # price back under the flag high at every tick: no scan fires however heavy the volume
        fade = flat(10, 9.6, 9.7, 9.5, 9.6) + [(9.9, 10.1, 9.9, 9.95, 500000.0)] + flat(379, 9.95, 9.99, 9.9, 9.95, 50000.0)
        f = sc.Flag(break_fx(fade).row())
        assert sc.scan_confirms(f, 66, f.minutes[CAL[66]], 10.0) == (False, "minute_pace")

    def test_off_the_sip_feed_the_volume_test_is_the_daily_proxy(self):
        thin = flat(10, 9.6, 9.7, 9.5, 9.6, 100.0) + flat(380, 10.05, 10.1, 9.9, 10.05, 100.0)
        t, counts = one(break_fx(thin, feed="iex"), "a_live")     # one venue's minutes; the day traded 2M >= 1M
        assert t is not None and counts["volume_test:daily_proxy"] == 1
        t, counts = one(break_fx(thin, feed="iex").day(66, 9.6, 10.6, 9.5, 10.5, 9e5), "a_live")
        assert t is None and counts["break_without_volume"] == 1

    def test_a_gap_over_the_limit_waits_for_the_limit(self):
        """Limit = max(10.00 x 1.005, 10.02) = 10.05. A bar wholly above it does not fill; the first bar back at or
        under 10.05 fills at the limit (or at its open when it opens under)."""
        never = flat(390, 10.3, 10.6, 10.2, 10.4, 50000.0)
        t, counts = one(break_fx(never).day(66, 10.3, 10.6, 10.2, 10.4, 2e6), "a_live")
        assert t is None and counts["no_entry:unfilled_past_limit"] == 1
        back = flat(20, 10.3, 10.6, 10.2, 10.4, 50000.0) + [(10.2, 10.3, 10.03, 10.2, 5000.0)] \
            + flat(369, 10.2, 10.6, 10.1, 10.3, 5000.0)
        t, _ = one(break_fx(back).day(66, 10.3, 10.6, 10.03, 10.3, 2e6), "a_live")
        assert (t["fill"], t["fill_minute"]) == (10.05, 20)
        opens_in = [(10.03, 10.2, 10.0, 10.1, 50000.0)] + flat(389, 10.2, 10.6, 10.1, 10.3, 50000.0)
        t, _ = one(break_fx(opens_in).day(66, 10.03, 10.6, 10.0, 10.3, 2e6), "a_live")
        assert (t["fill"], t["fill_minute"]) == (10.03, 0)

    def test_an_order_our_rule_rejects_is_no_trade_but_other_stops_take_it(self):
        fx = break_fx(base_low=9.0, sma_10=None, sma_20=None)      # the only stop is 10% away
        t, counts = one(fx, "a_live")
        assert t is None and counts["no_trade:reject:stop_distance_gt_8pct"] == 1
        t, _ = one(fx, "e_fh_s5b")
        assert t["stop"] == 9.5                                    # flat 5% under the 10.00 fill
        t, _ = one(fx, "f_fh_sf")
        assert t["stop"] == 9.2                                    # the 9.00 flag low is 10% away: held at 8%
        t, _ = one(fx, "d_fh_s5")
        assert t["stop"] == 9.3                                    # the lowest low of sessions 61-65

    def test_a_break_day_with_no_minute_bars_is_an_abstain(self):
        for mins in (None, "absent"):
            fx = break_fx()
            if mins == "absent":
                del fx.minutes[66]
            else:
                fx.mins(66, None)
            t, counts = one(fx, "a_live")
            assert t is None and counts["no_entry:no_minutes"] == 1

    def test_the_first_break_only_and_a_parent_already_above_the_high_is_not_one(self):
        fx = break_fx().night(66, stage="TRIGGERED").mins(67, BREAK_MINUTES)
        t, _ = one(fx, "a_live")
        assert t["entry_date"] == CAL[66]
        # a flag whose only open-parent night CLOSED above its flag high: the live scan's guard skips it
        g = Fx()
        for i in range(61, 66):
            g.day(i, 9.5, 9.6, 9.3, 9.5)
        g.day(65, 9.9, 10.2, 9.8, 10.1).night(65).day(66, 10.1, 10.6, 10.0, 10.5, 2e6).mins(66, BREAK_MINUTES)
        g.drift(67, 20, 10.5)
        t, counts = one(g, "a_live")
        assert t is None and counts["no_entry:no_break"] == 1


class TestInsideDay:
    def test_the_dead_volume_inside_day_buys_its_high_the_next_session(self):
        t, counts = one(inside_fx(), "g_inside")
        assert (t["leg"], t["signal_date"], t["entry_date"]) == ("inside_day", CAL[64], CAL[65])
        assert (t["fill"], t["fill_minute"], t["stop"]) == (9.6, 5, 9.3) and t["double_inside"] is False
        assert t["width_pct"] == pytest.approx(0.3 / 9.6) and counts["signals"] == 1

    @pytest.mark.parametrize("key,stop", [
        ("g_inside", 9.3),          # s0: the inside day's low
        ("i_inside_s5", 8.9),       # s5: the lowest low of sessions 60-64 = the pole top's 8.90 (7.3% - inside 3-8%)
        ("j_inside_s5b", 9.12),     # s5b: 9.60 x 0.95
        ("k_inside_sf", 9.2),       # sf: that night's flag low
    ])
    def test_each_stop_on_the_same_fill(self, key, stop):
        t, _ = one(inside_fx(), key)
        assert t["fill"] == 9.6 and t["stop"] == stop

    def test_the_stops_are_held_inside_their_limits(self):
        f = sc.Flag(inside_fx().row())
        ent = {"leg": "inside_day", "i": 65, "fill": 10.0, "inside_low": 9.0, "night": {"base_low": 8.0},
               "reject": None, "spec": None}
        assert sc.stop_for(f, ent, "s0") == (9.2, None)            # a 10% inside low: held at 8%
        assert sc.stop_for(f, ent, "sf") == (9.2, None)            # a 20% flag low: held at 8%
        assert sc.stop_for(f, ent, "s5") == (9.2, None)            # the 8.90 five-session low is 11%: held at 8%
        f.l[60:65] = [9.9] * 5
        assert sc.stop_for(f, ent, "s5") == (9.7, None)            # a 1% five-session low: no tighter than 3%
        assert sc.stop_for(f, dict(ent, fill=9.0), "s0") == (None, "stop_at_or_above_fill")

    def test_the_signal_is_the_preregs(self):
        f = sc.Flag(inside_fx().row())
        assert sc.inside_day_signal(f, 64)["high"] == 9.6 and sc.inside_day_signal(f, 63) is None    # 63 is not inside 62
        # not the dead-volume day: 1M shares is not under the flag's median
        assert sc.inside_day_signal(sc.Flag(inside_fx().day(64, 9.5, 9.6, 9.3, 9.45, 1e6).row()), 64) is None
        # two flag sessions already traded less: third-lowest is not dead volume
        lo = inside_fx().day(61, 9.5, 9.6, 9.3, 9.5, 1e5).day(62, 9.5, 9.8, 9.3, 9.5, 2e5)
        assert sc.inside_day_signal(sc.Flag(lo.row()), 64) is None
        # a close above the flag high: the flag has already broken
        assert sc.inside_day_signal(sc.Flag(inside_fx(base_high=9.4).row()), 64) is None
        # the night must read TIGHTENING / COILED
        assert sc.inside_day_signal(sc.Flag(inside_fx(stage="WATCH").row()), 64) is None

    def test_the_signal_agrees_with_the_studys_probe(self):
        """The same bars through the frozen probe's own `inside_day_signal` (when it imports here)."""
        import importlib.util
        try:
            spec = importlib.util.spec_from_file_location("htf_inside_probe", ROOT / "scripts/probes/_htf_inside_day_1129/run.py")
            probe = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(probe)
        except Exception as e:                                     # the probe pulls the #610 replay in: optional here
            pytest.skip(f"probe not importable in this environment: {type(e).__name__}")
        for fx in (inside_fx(), inside_fx().day(64, 9.5, 9.6, 9.3, 9.45, 1e6), inside_fx(base_high=9.4)):
            f = sc.Flag(fx.row())
            tb = {"dates": f.dates, "o": f.o, "h": f.h, "l": f.l, "c": f.c, "v": f.v}
            for j in (63, 64):
                row = dict(f.nights[CAL[j]], pivot_high_date=CAL[P], idx=j)
                theirs, ours = probe.inside_day_signal(tb, j, row), sc.inside_day_signal(f, j)
                assert (theirs is None) == (ours is None)
                if ours:
                    assert (theirs["high"], theirs["low"], theirs["double_inside"]) == (ours["high"], ours["low"], ours["double_inside"])

    def test_a_trade_under_the_inside_low_cancels_only_when_it_comes_first(self):
        """Session 65 trades BOTH under 9.30 and over 9.60. Daily bars cannot order them (the prereg let the fill
        stand); the minutes can."""
        under_first = flat(3, 9.4, 9.45, 9.25, 9.4) + flat(5, 9.4, 9.5, 9.35, 9.45) + flat(382, 9.6, 9.8, 9.5, 9.7)
        t, counts = one(inside_fx(under_first).day(65, 9.4, 9.8, 9.25, 9.7), "g_inside")
        assert t is None and counts["cancelled_below_inside_low"] == 1 and counts["no_entry:no_fill"] == 1
        over_first = flat(3, 9.5, 9.7, 9.45, 9.65) + flat(387, 9.5, 9.6, 9.25, 9.4)
        t, _ = one(inside_fx(over_first).day(65, 9.5, 9.7, 9.25, 9.4), "g_inside")
        assert (t["fill"], t["fill_minute"]) == (9.6, 0)
        assert (t["status"], t["r"], t["same_day_stop"]) == ("entry_day_stop", -1.0, True)     # 9.25 after the fill

    def test_a_gap_over_the_inside_high_fills_at_the_open(self):
        gap = flat(390, 9.75, 9.9, 9.7, 9.8)
        t, _ = one(inside_fx(gap).day(65, 9.75, 9.9, 9.7, 9.8), "g_inside")
        assert (t["fill"], t["fill_minute"], t["stop"]) == (9.75, 0, 9.3)

    def test_the_buy_stop_lives_three_sessions(self):
        quiet = flat(390, 9.45, 9.55, 9.4, 9.5)
        go = flat(5, 9.45, 9.5, 9.4, 9.45) + [(9.55, 9.7, 9.5, 9.65, 5000.0)] + flat(384, 9.65, 9.8, 9.6, 9.7)

        def fx(fill_on):
            f = inside_fx(quiet).day(65, 9.45, 9.55, 9.4, 9.5)
            for i in (66, 67, 68):
                if i == fill_on:
                    f.day(i, 9.45, 9.8, 9.4, 9.7).mins(i, go)
                else:
                    f.day(i, 9.45, 9.55, 9.4, 9.5).mins(i, quiet)
            return f.drift(69, 30, 9.7)
        t, _ = one(fx(67), "g_inside")
        assert t["entry_date"] == CAL[67] and t["signal_date"] == CAL[64]          # the third session: still live
        t, counts = one(fx(68), "g_inside")
        assert t is None and counts["expired"] == 1                                # the fourth: the order is gone

    def test_a_newer_inside_day_replaces_the_order(self):
        quiet65 = flat(390, 9.45, 9.55, 9.35, 9.5)
        f = inside_fx(quiet65).day(65, 9.45, 9.55, 9.35, 9.5, 3e5).night(65, base_low=9.2)    # inside 64, lower volume
        go = flat(4, 9.45, 9.5, 9.4, 9.45) + [(9.5, 9.58, 9.45, 9.57, 5000.0)] + flat(385, 9.57, 9.7, 9.5, 9.6)
        f.day(66, 9.45, 9.7, 9.4, 9.6).mins(66, go).drift(67, 30, 9.6)
        t, counts = one(f, "g_inside")
        assert (t["signal_date"], t["fill"], t["stop"]) == (CAL[65], 9.55, 9.35) and counts["replaced"] == 1
        assert t["double_inside"] is True                           # 65 inside 64, and 64 inside 63
        t2, _ = one(f, "l_double")                                  # ... so the double-inside variant buys the same day
        assert (t2["signal_date"], t2["fill"], t2["stop"]) == (CAL[65], 9.55, 9.35)

    def test_the_double_inside_day(self):
        f = Fx()
        f.day(61, 9.5, 9.6, 9.3, 9.5).day(62, 9.5, 9.9, 9.1, 9.5).day(63, 9.5, 9.7, 9.2, 9.5)    # 63 inside 62
        f.day(64, 9.5, 9.6, 9.3, 9.45, 4e5)                                                     # 64 inside 63
        for i in (63, 64):
            f.night(i, base_low=9.1)
        f.day(65, 9.45, 9.8, 9.4, 9.7).mins(65, flat(5, 9.45, 9.5, 9.4, 9.45) + flat(385, 9.55, 9.8, 9.5, 9.7))
        f.drift(66, 30, 9.7)
        t, _ = one(f, "l_double")
        assert (t["fill"], t["stop"], t["double_inside"]) == (9.6, 9.3, True)
        t, counts = one(inside_fx(), "l_double")                    # a single inside day is no double
        assert t is None and counts["no_entry:no_signal"] == 1

    def test_one_trade_per_flag(self):
        """After the fill a later inside day arms nothing: the flag has had its trade."""
        f = inside_fx()
        f.day(66, 9.7, 9.75, 9.65, 9.7, 1e5).night(66, base_low=9.2).day(67, 9.7, 9.9, 9.6, 9.8)
        f.mins(67, flat(390, 9.7, 9.9, 9.6, 9.8)).drift(68, 30, 9.8)
        res = sc.score([f.row()], (V["g_inside"],))["variants"][0]
        assert [t["entry_date"] for t in res["trade_rows"]] == [CAL[65]]


class TestHybrid:
    def test_a_shallow_flag_buys_the_flag_high_with_our_stop(self):
        t, counts = one(break_fx(), "m_hybrid")                     # 1 - 9.30 / 10.00 = 7% deep
        assert (t["leg"], t["fill"], t["stop"], t["depth"]) == ("flag_high", 10.0, 9.4, pytest.approx(0.07))
        assert counts["leg:flag_high"] == 1
        t, _ = one(break_fx(), "n_hybrid_s5")
        assert (t["leg"], t["stop"]) == ("flag_high", 9.3)          # the 5-session low on the flag-high leg too

    def test_a_deep_flag_buys_the_inside_day(self):
        t, _ = one(inside_fx(base_low=8.2), "m_hybrid")              # 18% deep
        assert (t["leg"], t["fill"], t["stop"]) == ("inside_day", 9.6, 9.3)
        t, counts = one(inside_fx(), "m_hybrid")                     # 8% deep: no inside-day leg, and no break
        assert t is None and counts["no_entry:no_signal"] == 1

    def test_a_deep_flags_break_is_not_the_hybrids_trade(self):
        t, _ = one(break_fx(base_low=8.4, sma_10=9.4), "m_hybrid")   # 16% deep: the flag-high leg is not taken
        assert t is None
        assert sc.DEPTH_SPLIT == pytest.approx(0.15)
        t, _ = one(break_fx(base_low=8.5, sma_10=9.4), "m_hybrid")   # exactly 15%: shallow
        assert t["leg"] == "flag_high"


class TestTheBook:
    def test_the_summary_is_hand_countable(self):
        late = BREAK_MINUTES[:11] + flat(20, 10.2, 10.3, 10.0, 10.2) + [(10.0, 10.0, 9.35, 9.5, 5000.0)] \
            + flat(358, 9.5, 9.6, 9.45, 9.5)
        stopped = dict(break_fx(late).day(66, 9.6, 10.3, 9.35, 9.5, 2e6).row(), ticker="BBB")
        young = break_fx()
        for i in range(70, 199):
            del young.daily[i]                                      # only 3 sessions after the entry: not settled
        res = sc.score([break_fx().row(), stopped, dict(young.row(), ticker="CCC"),
                        dict(break_fx().row(), ticker="VOID", status="void_split")], (V["a_live"],))
        s = res["variants"][0]
        assert res["n_flags"] == 3 and res["status"] == {"ended": 3, "void_split": 1}
        assert (res["first_night"], res["last_night"]) == (CAL[63], CAL[63])
        # AAA +3R (18%), BBB -1R (-6%), CCC captured +3R inside its 3 sessions (a capture needs no full window)
        assert (s["trades"], s["open"], s["total_r"]) == (3, 0, 5.0)
        assert s["r_per_trade"] == pytest.approx(5 / 3) and s["pct_per_trade"] == pytest.approx(0.30 / 3)
        assert (s["win_rate"], s["big_winners"], s["same_day_stops"], s["best_r"]) == (pytest.approx(2 / 3), 2, 1, 3.0)

    def test_an_unfinished_trade_is_an_open_mark_not_in_r(self):
        young = break_fx()
        for i in range(68, 199):
            del young.daily[i]                                      # one session after the entry: 11.00 high, no +3R
        for key in ("a_live", "b_live_mgmt"):
            s = sc.score([young.row()], (V[key],))["variants"][0]
            assert (s["trades"], s["open"], s["r_per_trade"], s["total_r"]) == (0, 1, None, 0)
            assert s["open_mark_r"] == pytest.approx((10.9 - 10.0) / 0.6) and s["trade_rows"][0]["mature"] is False

    def test_the_managed_trade_is_marked_at_the_horizon(self):
        fx = break_fx()
        t, _ = one(fx, "b_live_mgmt")
        assert t["mature"] is True
        f = sc.Flag(fx.row())
        assert len(f.dates) - 1 - 66 >= sc.E2_HORIZON               # the fixture holds the full 120 sessions

    def test_the_table_is_fixed_width_and_fits_a_phone(self):
        res = sc.score(fixture_rows())
        compact = sc.format_table(res, compact=True)
        assert compact[0].split() == ["variant", "n", "R/tr", "%/tr", "totR"]
        assert [ln.split()[0] for ln in compact[1:]] == [v.key for v in sc.REGISTRY]
        assert max(len(ln) for ln in compact) <= 46 and len({len(ln) for ln in compact}) == 1
        full = sc.format_table(res)
        assert len(full) == 1 + len(sc.REGISTRY) and len({len(ln) for ln in full}) == 1 and "|" not in "".join(full)

    def test_a_row_read_back_as_json_text_scores_the_same(self):
        row = break_fx().row()
        text = dict(row, nights=json.dumps(row["nights"]), daily=json.dumps(row["daily"]), minutes=json.dumps(row["minutes"]),
                    pivot_high_date=row["pivot_high_date"].isoformat(), first_scan_date=row["first_scan_date"].isoformat())
        a, b = sc.score([row]), sc.score([text])
        assert [(s["trades"], s["total_r"]) for s in a["variants"]] == [(s["trades"], s["total_r"]) for s in b["variants"]]


class TestTheLine:
    def test_the_scorer_binds_no_io_and_no_clock(self):
        names = set(vars(sc))
        assert not names & {"get_pool", "asyncpg", "datetime", "log_audit_event", "send_telegram_message", "logging"}

    @pytest.mark.parametrize("module", ["htf_variant_scorer", "htf_variant_recorder"])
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
        bad = [v for v in gate.find_violations() if "htf_variant" in v[0]]
        assert bad == []

    def test_no_live_path_reads_the_table(self):  # source-pin-ok: the ABSENCE of a reader under broker/ (or anywhere unlisted) is not exercisable behaviour - a scan of the tree is the only form the claim has
        """`mi_htf_variant_path` is named only by its DDL / readers in db.py, the recorder, the scorer, the weekly
        review and the scheduler's job - never under broker/, never by the flag detector."""
        hits = []
        for py in (ROOT / "agents").rglob("*.py"):
            text = py.read_text(errors="replace")
            if "mi_htf_variant_path" in text or "htf_variant_" in text or "hvp_" in text:
                hits.append(py.relative_to(ROOT).as_posix())
        assert not [h for h in hits if "/broker/" in h], hits
        assert set(hits) <= {"agents/market_intelligence/db.py", "agents/market_intelligence/htf_variant_recorder.py",
                             "agents/market_intelligence/htf_variant_scorer.py",
                             "agents/market_intelligence/system_review.py", "agents/market_intelligence/scheduler.py"}, hits

    def test_the_sealed_functions_are_called_not_copied(self):
        """The scorer's exits and order shape ARE the shipped objects (a copy would drift)."""
        f = sc.Flag(break_fx().row())
        ent, why, _notes = sc.flag_high_entry(f, live=True)
        assert why is None and ent["spec"] == fd.prepare_htf_breakout_order(
            base_high=10.0, base_low=9.3, sma_10=9.4, sma_20=9.0)[0]
        calls = Counter()
        real_settle, real_mgmt = fd._htf_settle_from_bars, fd._htf_management_replay
        mp = pytest.MonkeyPatch()
        try:
            mp.setattr(fd, "_htf_settle_from_bars", lambda *a, **k: (calls.update(["e1"]), real_settle(*a, **k))[1])
            mp.setattr(fd, "_htf_management_replay", lambda *a, **k: (calls.update(["e2"]), real_mgmt(*a, **k))[1])
            sc.score([break_fx().row()], (V["a_live"], V["b_live_mgmt"]))
        finally:
            mp.undo()
        assert calls == {"e1": 1, "e2": 1}


class TestTheScript:
    def _mod(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("htf_variant_scores", ROOT / "scripts" / "htf_variant_scores.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_render_lists_every_variant_with_its_note_and_trades(self):
        mod = self._mod()
        text = mod.render(sc.score(fixture_rows()), trades=True)
        assert "3 recorded flag(s)" in text and all(v.key + ": " + v.note in text for v in sc.REGISTRY)
        assert "AAA" in text and "stopped on the entry day" in text and "flag_high" in text and "inside_day" in text

    def test_an_unknown_variant_key_is_refused_before_any_read(self, capsys):
        assert self._mod().main(["--only", "nope"]) == 2
        assert "unknown variant key" in capsys.readouterr().err

    def test_the_script_reads_one_night_at_a_time_and_writes_nothing(self, monkeypatch, capsys):
        from agents.market_intelligence import db
        rows, asked = fixture_rows(), []

        async def nights(start, end):
            return sorted({r["first_scan_date"] for r in rows})

        async def paths(start, end):
            assert start == end
            asked.append(start)
            return [r for r in rows if r["first_scan_date"] == start]
        monkeypatch.setattr(db, "hvp_get_first_dates", nights)
        monkeypatch.setattr(db, "hvp_get_paths", paths)
        assert self._mod().main(["--only", "a_live,g_inside", "--json"]) == 0
        out = json.loads(capsys.readouterr().out)
        assert [v["key"] for v in out["variants"]] == ["a_live", "g_inside"] and asked == [CAL[63]]
        assert out["n_flags"] == 3
