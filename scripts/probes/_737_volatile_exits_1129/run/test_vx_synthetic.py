"""#737 - the synthetic-fixture test: every exit variant's arithmetic on HAND-BUILT bars.

Every expected number below was worked out BY HAND from the rules in the doc (s2-s4) and typed in as a constant - none is
derived from the walkers under test. No real bar, no real event. Run: python3 -m pytest -q <this file>   (or run it directly).
"""
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
sys.path.insert(0, str(HERE))
import vx_lib as X                                                      # noqa: E402
import agents.market_intelligence.consolidation_breakout_pp as pp      # noqa: E402

TOL = 1e-4


def ev(oE, hE, lE, cE, fwd, pre=90.0, level=100.0, adr=0.05):
    o, h, l, c = zip(*fwd) if fwd else ((), (), (), ())
    return X.EvBars(level, adr, oE, hE, lE, cE, np.array([pre] * 24 + [cE], dtype=float), X.make_fwd(o, h, l, c))


def R(e, v, **kw):
    return X.units(X.walk(e, v, **kw), adr=e.adr)[0]


def close(a, b):
    return abs(a - b) <= TOL


def check(e, want, **kw):
    for v, w in want.items():
        got = R(e, v, **kw)
        assert close(got, w), (v, got, w)


# fill 100, stop 95 (1 daily range), R = 5, +1R 105, +2R 110, +3R 115; V8: stop 97.5; V9: the close entry
QUIET_E = (99, 101, 98, 100.5)


def test_plain_stop_is_minus_one_r():
    e = ev(*QUIET_E, [(100, 101, 94.5, 96)])
    check(e, {v: -1.0 for v in ("V0", "V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "D1", "V1c")})
    r9 = X.walk(e, "V9")                                 # fill 100.5, stop = max(98, 95.475) = 98, risk 2.5
    assert close(r9["fill"], 100.5) and close(r9["stop"], 98.0)
    r, a, u = X.units(r9, adr=e.adr)
    assert close(r, -1.0) and close(a, -0.497512) and close(u, -0.497512)     # cap: 0.20 x (2.5 / 100.5) / 0.01 = 0.4975
    assert close(X.units(r9, adr=e.adr, risk_pct=0.005)[1], -0.995025)        # at 0.5% risk the cap is 0.995


def test_gap_through_the_stop_fills_at_the_open():
    e = ev(*QUIET_E, [(93, 94, 92, 93)])
    check(e, {v: -1.4 for v in ("V0", "V1", "V2", "V3", "V5", "V6", "V7")})    # (93 - 100) / 5
    r, a, _ = X.units(X.walk(e, "V9"), adr=e.adr)                              # (93 - 100.5) / 2.5 = -3.0, capped x 0.4975
    assert close(r, -3.0) and close(a, -1.492537)
    assert X.walk(e, "V0")["events"][-1][1] == "stop_gap"
    assert X.target_first(e, X.walk(e, "V0"))[1] is False                       # a gap through the stop is never re-ordered


def test_same_bar_stop_and_target_books_the_stop_and_the_bound_books_the_target():
    e = ev(*QUIET_E, [(100, 111, 94, 100)])
    check(e, {v: -1.0 for v in ("V0", "V1", "V2", "V3", "V5", "V6", "V7")})
    want = {"V0": 10 / 3 / 5, "V2": 5 / 3 / 5, "V3": 2.5 / 5, "V1": 10 / 3 / 5}  # the part at the target, the rest at the fill
    for v, w in want.items():
        res = X.walk(e, v)
        pnl, applied = X.target_first(e, res)
        assert applied and close(pnl / res["risk"], w), (v, pnl / res["risk"], w)
    res = X.walk(e, "V7")                                                       # +3R = 115 was not reached: unchanged
    assert X.target_first(e, res) == (res["pnl"], False)


def test_day0_stop_and_target_on_e_and_the_optimistic_reading():
    e = ev(99, 111, 94, 100, [(100, 101, 99.9, 100.5)])
    check(e, {v: -1.0 for v in ("V0", "V1", "V2", "V3", "V5", "V6", "V7", "V4")})  # rule 1: the stop, always
    assert X.walk(e, "V0")["status"] == "stopped_day0"
    # optimistic: open under the level and E closed above the stop -> not booked; third at 110 on E, rest stopped at the fill next day
    assert close(R(e, "V0", day0="optimistic"), (10 / 3) / 5)
    e2 = ev(99, 111, 94, 94.5, [(100, 101, 99.9, 100.5)])                          # E CLOSED under the stop: still the stop
    assert close(R(e2, "V0", day0="optimistic"), -1.0)
    e3 = ev(101, 111, 94, 100, [(100, 101, 99.9, 100.5)])                          # a GAP day: the low came after the fill
    assert close(R(e3, "V0", day0="optimistic"), -1.0)                             # fill 101, stop 95.95, low 94


def test_day0_partial_then_a_close_under_the_fill():
    e = ev(99, 110.5, 98.5, 99.5, [(99, 99.5, 98, 98.5), (98.5, 99, 94, 95)])
    # V0: third at 110 on E (+3.3333); stop to the fill; next open 99 is under it: 2/3 x (99 - 100) = -0.6667 -> 2.6667 / 5
    check(e, {"V0": 0.533333, "V1": 0.533333, "V5": 0.533333, "V6": 0.533333,
              "V2": 0.2,           # third at 105 (+1.6667) - 0.6667 = 1.0 / 5
              "V3": 0.4,           # half at 105 (+2.5) - 0.5 = 2.0 / 5
              "V4": -1.0,          # +3R not reached; stopped at 95 on session 2
              "V7": -1.0})
    r9 = X.walk(e, "V9")
    assert r9["traded"] is False and X.units(r9, adr=e.adr) == (0.0, 0.0, 0.0)    # E closed under the level: not traded, counts 0
    r0 = X.walk(e, "V0")
    assert close(X.pnl_pessimistic(e, r0) / r0["risk"], 0.666667)                # same-day reading: rest sold at the fill on E
    assert ("be_above_close" in [k for (_, k, _, _) in r0["events"]])


def test_session3_third_and_the_early_partials():
    f = [(104, 107, 103, 106), (106, 108, 105, 107), (107, 109, 106, 108), (108, 108.5, 99, 99.5), (99.5, 100, 94, 94.5)]
    e = ev(99, 106, 98, 104, f)
    check(e, {"V0": 0.533333,      # reached +1R on E; third at the session-3 close 108 (+2.6667); rest stopped at the fill on session 4
              "V4": 0.533333, "V5": 0.533333, "V6": 0.533333, "D1": 0.533333, "V1c": 0.533333,
              "V2": 0.333333,      # third at 105 on E (+1.6667); rest at the fill
              "V3": 0.5,           # HALF at 105 on E (+2.5); rest at the fill
              "V1": -1.0,          # no +2R, no session rule, no cut: rides to the stop at 95 on session 5
              "V7": -1.0,
              "V9": 0.769231,      # fill 104, stop 98.8, +1R 109.2 never reached -> all sold at the session-3 close 108: 4 / 5.2
              "B": 0.666667})      # stop 98, +2R 104 on E: third +1.3333, rest at the fill -> 1.3333 / 2
    r8 = X.walk(e, "V8")                                                           # stop 97.5: third at 105 on E, rest at the fill
    r, a, _ = X.units(r8, adr=e.adr)
    assert close(r, 0.666667) and close(a, 0.333333)                               # cap 0.20 x 0.025 / 0.01 = 0.5
    r0 = X.walk(e, "V0")
    assert [close(X.remaining_after(r0, q), w) for q, w in ((2, 1.0), (3, 2 / 3), (4, 0.0))] == [True] * 3
    assert close(X.pnl_slippage(e, r0, 20.0) / 5, 0.45)                            # 2.6667 - 0.25 x (1 + 2/3) = 2.25
    assert close(X.units(X.walk(e, "V9"), adr=e.adr)[1], 0.769231)                 # stop distance 5%: the cap does not bind


def test_stall_cut_and_no_stall_cut():
    f = [(100.5, 102, 99, 101), (101, 103, 100, 102), (102, 104, 101, 103), (103, 103.5, 99.5, 100), (100, 100.5, 94, 94.5)]
    e = ev(*QUIET_E, f)
    check(e, {"V0": 0.6, "V2": 0.6, "V3": 0.6, "V4": 0.6, "V6": 0.6,   # no +1R by the close of session 3: all sold at 103
              "V5": 0.2,           # no cut: third at 103 (+1.0), rest stopped at the fill on session 4
              "V1": -1.0, "V7": -1.0})
    r, a, _ = X.units(X.walk(e, "V9"), adr=e.adr)   # fill 100.5 stop 98: +1R 103 reached on session 2; third at 103; rest at the fill
    assert close(r, 0.333333) and close(a, 0.165837)
    assert X.walk(e, "V0")["status"] == "time_exit"


def test_time_stop_and_the_trail_at_the_open_of_session_21():
    flat = [(106, 107, 105, 106)] * 19
    e_a = X.EvBars(100.0, 0.05, 99, 106, 98, 104, np.array([104.0] * 25), X.make_fwd(*zip(*(flat + [(106, 106, 104, 104.5), (103, 104, 102, 103), (103, 104, 102, 103)]))))
    # third at the session-3 close 106 (+2.0); session 20 closes 104.5 under its 20-day 105.925 -> the rest sells at the OPEN of 21 (103): +2.0
    check(e_a, {"V6": 0.8, "V0": 0.8})
    r6 = X.walk(e_a, "V6")
    assert r6["status"] == "censored" and r6["events"][-1][:2] == (21, "trail") and not X.open_at_horizon(r6)
    e_b = X.EvBars(100.0, 0.05, 99, 106, 98, 104, np.array([104.0] * 25), X.make_fwd(*zip(*(flat + [(106, 107, 105, 106), (106, 106, 94, 95), (95, 96, 94, 95)]))))
    # no signal on session 20: V6 sells the rest at that close 106 (+4.0) -> 6 / 5; V0 holds and is stopped at the fill on session 21 -> 2 / 5
    check(e_b, {"V6": 1.2, "V0": 0.4})
    assert X.walk(e_b, "V6")["events"][-1][:2] == (20, "mark")


def test_slippage_and_cheap_names():
    e = ev(*QUIET_E, [(100, 101, 94.5, 96)])
    r0 = X.walk(e, "V0")
    assert close(X.pnl_slippage(e, r0, 20.0) / 5, -1.1)        # -5 - 0.05 x 0.05 x 100 x (buy 1 + stop 1)
    assert close(X.pnl_slippage(e, r0, 4.0) / 5, -1.2)         # under $5: 0.10 of a daily range each
    assert close(X.pnl_slippage(e, r0, float("nan")) / 5, -1.1)


def test_winner_flag_from_the_window():
    f = [(101, 120, 100, 119), (119, 151, 118, 150), (150, 160, 140, 149)]
    e = ev(*QUIET_E, f)
    big, q, mx, proxy = X.winner_facts(e)
    assert big and q == 2 and close(mx, 1.5) and proxy == 100.0
    assert X.winner_facts(ev(*QUIET_E, f[:1])) == (False, -1, 1.19, 100.0)


def test_truncated_window_is_marked_degraded():
    e = ev(99, 106, 98, 104, [(104, 107, 103, 106)])           # one forward bar only; reached +1R on E; marked at 106
    r = X.walk(e, "V0")
    assert r["status"] == "degraded" and close(r["pnl"] / 5, 1.2)


def test_pp_base_is_restored_after_an_error(monkeypatch=None):
    orig = pp.walk_pp

    def boom(**kw):
        assert pp._BASE is not X.BASE0                          # the variant's arm is in force inside the walk
        raise RuntimeError("boom")
    pp.walk_pp = boom
    try:
        try:
            X.walk(ev(*QUIET_E, [(100, 101, 99, 100)]), "V3")
            raise AssertionError("the error was swallowed")
        except RuntimeError:
            pass
        assert pp._BASE is X.BASE0
    finally:
        pp.walk_pp = orig
    for v in X.ALL_VARIANTS:
        X.walk(ev(*QUIET_E, [(100, 101, 99, 100)]), v)
        assert pp._BASE is X.BASE0


def test_statistics_by_hand():
    assert [round(p, 6) for p in X.holm([0.01, 0.04, 0.03, 0.5])] == [0.04, 0.09, 0.09, 0.5]
    assert abs(X.t_sf(2.0, 10) - 0.036694) < 1e-5 and abs(X.t_sf(-2.0, 10) - 0.963306) < 1e-5
    assert abs(X.t_ppf(0.975, 14) - 2.144787) < 1e-4 and abs(X.t_sf(4.540703, 3) - 0.01) < 1e-5
    lay = X.make_layout(["A"] * 4, ["m1", "m2", "m3", "m4"], ["a", "a", "b", "b"], ["d1", "d2", "d1", "d2"])
    x = np.array([1.0, 2.0, 3.0, 4.0]); g = np.ones(4, int)
    assert abs(X.twoway_se(x, g, lay) - 0.559017) < 1e-6       # sqrt(0.5 + 0.125 - 0.3125)
    assert lay.n_blocks == 2 and lay.df == 1
    # 4 months holding 0, 0, 4, 4: 2 blocks of 3 months (circular), cut to 4 picks; exact SD by listing the 16 start pairs
    x = np.array([0.0, 0.0, 4.0, 4.0])
    vals = [np.mean([x[(s1 + k) % 4] for k in range(3)] + [x[s2]]) for s1 in range(4) for s2 in range(4)]
    se = X.block_boot_se(x, g, lay, np.random.default_rng(1), draws=200_000)
    assert abs(se - float(np.std(vals))) < 0.02 * float(np.std(vals))
    g2 = np.array([1, 1, 2, 2])
    assert X.estimate(np.array([1.0, 3.0, 10.0, 20.0]), g2) == 2.0 - 15.0


PINNED_BAR = {"V1": 0.10, "V2": 0.10, "V3": 0.10, "V5": 0.10, "V6": 0.10, "V7": 0.10, "V9": 0.13}


class _pinned_bar:
    """the hand-built decision cases are written for the 0.10 bar; the gate may run them after an F5 ruling of 0.05"""
    def __enter__(self):
        self.saved = dict(X.BAR); X.BAR.update(PINNED_BAR)

    def __exit__(self, *a):
        X.BAR.clear(); X.BAR.update(self.saved)


def _arrays(n=240):
    rng = np.random.default_rng(5)
    era = np.array(["A"] * (n // 2) + ["B"] * (n // 2))
    month = np.array([f"m{(i * 12) // (n // 2):02d}" for i in range(n // 2)] * 2)
    lay = X.make_layout(era, month, [f"t{i}" for i in range(n)], [f"d{i}" for i in range(n)])
    vol = np.arange(n) % 3 == 0
    halves = (era == "A", era == "B")
    noise = rng.standard_normal(n) * 0.05
    return n, lay, vol, ~vol, halves, noise


def _verdict(v0, pick=None, gain_vol=0.0, gain_rest=0.0, slip=0.0, trail_gain=None):
    n, lay, vol, rest, halves, noise = _arrays()
    A = {"V0": v0 + noise, "V0opt": v0 + noise}
    for c in X.CANDIDATES:
        A[c] = A["V0"] + np.where(vol, gain_vol, gain_rest) * (c == pick)
    trail = vol.copy()
    if trail_gain is not None:
        trail = ~vol
        A[pick] = A[pick] + np.where(trail, trail_gain, 0.0)
    Aslip = {k: a - slip for k, a in A.items()}
    return X.confirm_verdict(pick, A, A, Aslip, vol, rest, trail, halves, lay, np.random.default_rng(3), draws=500)


def test_the_ordered_verdict_list():
    with _pinned_bar():
        assert _verdict(1.0, "V2", gain_vol=0.5)["row"] == 1                       # pays, beats, only on VOL, holds on the trailing cut
        assert _verdict(1.0, "V2", gain_vol=0.5, trail_gain=-2.0)["row"] == 2      # ... but loses on the trailing cut
        assert _verdict(1.0, "V2", gain_vol=0.5, gain_rest=0.5)["row"] == 3        # the same gain everywhere: not specific
        assert _verdict(1.0, "V2", gain_vol=0.05)["row"] == 4                      # BLOCKER 2: the live rules pay, the pick is under the 0.10 bar
        assert _verdict(1.0, None)["row"] == 4
        assert _verdict(1.0, "V2", gain_vol=0.5, slip=2.0)["row"] == 5             # positive before costs only: never a PAYS row
        assert _verdict(-1.0, "V2", gain_vol=0.5)["row"] == 6                      # beats the baseline but still loses money
        assert _verdict(-1.0, None)["row"] == 6
        v = _verdict(1.0, None)
        assert v["p"]["T2"] == v["p"]["T3"] == v["p"]["T4"] == 1.0 and len(v["p_holm"]) == 4
    saved = dict(X.BAR)
    X.BAR["V2"] = 0.05                                                         # fork F5 = 0.05: the same 0.2 gain is now over the bar
    try:
        assert _verdict(1.0, "V2", gain_vol=0.2)["row"] == 1 and _verdict(1.0, "V2", gain_vol=0.02)["row"] == 4
    finally:
        X.BAR.clear(); X.BAR.update(saved)


def test_choose_pick_rule():
    with _pinned_bar():
        n, lay, vol, rest, halves, noise = _arrays()
        A = {"V0": 0.2 + noise, "V0opt": 0.2 + noise}
        for c in X.CANDIDATES:
            A[c] = A["V0"].copy()
        A["V2"] = A["V0"] + 0.30                                   # steady gain
        A["V5"] = A["V0"] + 0.05                                   # under the 0.10 bar
        A["V1"] = A["V0"] + 0.40 + np.random.default_rng(9).standard_normal(n) * 3.0   # larger but noisy
        A["V3"] = A["V0"] + 0.30 - 5.0 * (np.arange(n) % 15 == 0)  # breaks the tail guard (and the mean)
        out = X.choose_pick(A, vol, halves, lay, np.random.default_rng(4), draws=500)
        assert out["pick"] == "V2" and not out["rows"]["V5"]["qualifies"] and not out["rows"]["V3"]["ii"]
        for c in X.CANDIDATES:
            A[c] = A["V0"].copy()
        assert X.choose_pick(A, vol, halves, lay, np.random.default_rng(4), draws=500)["pick"] is None


# ------------------------------------------------------------------ end to end: the single entry point on a SYNTHETIC fixture
import gzip, hashlib, json, subprocess, tempfile       # noqa: E402
import pandas as pd                                     # noqa: E402

RUN = HERE / "vx_run.py"
DOC = HERE.parents[3] / "docs/analysis/volatile_breakout_exits_prereg_DRAFT_2026-11-29.md"
RULED = "**F1 RULING (operator):** (a)\n**F2 RULING (operator):** (a)\n**F5 RULING (operator):** 0.10\n"


def _fixture(tmp, doc_text=RULED, late_event=False, late_bar=False):
    """a made-up universe written in the real file formats: 108 tickers, one event each, random-walk bars. Nothing real."""
    tmp = Path(tmp); rng = np.random.default_rng(42)
    cal = {"A": [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2018-06-01", "2022-06-30")],
           "B": [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2022-01-03", "2024-12-31")]}
    plan = [("DISC", "A", m) for m in ("2019-03", "2019-04", "2019-05", "2020-03", "2020-04", "2020-05")] + \
           [("CHECK", "A", m) for m in ("2021-03", "2021-04", "2021-05")] + [("CHECK", "B", m) for m in ("2023-03", "2023-04", "2023-05")]
    feat, evs, outc, bars, raw = [], [], {"DISC": [], "CHECK": []}, {"A": [], "B": []}, []
    n = 0
    for st, era, month in plan:
        days = [i for i, d in enumerate(cal[era]) if d[:7] == month]
        for q in range(9):
            tk = f"T{n:03d}"; n += 1
            adr = float(rng.uniform(0.03, 0.10)); N = len(cal[era])
            c = float(rng.choice([4.0, 20.0, 60.0])) * np.cumprod(1 + rng.standard_normal(N) * adr / 1.6 + 0.0015)
            o = np.concatenate(([c[0]], c[:-1])) * (1 + rng.standard_normal(N) * adr / 4)
            h = np.maximum(o, c) * (1 + np.abs(rng.standard_normal(N)) * adr / 3)
            l = np.minimum(o, c) * (1 - np.abs(rng.standard_normal(N)) * adr / 3)
            iE = int(rng.choice(days)); level = float(c[iE - 1] * 1.01)
            h[iE] = max(h[iE], level * 1.005)
            o, h, l, c = ([float(x) for x in a] for a in (o, h, l, c))
            for i in range(N):
                bars[era].append(f"{tk},{cal[era][i]},{o[i]!r},{h[i]!r},{l[i]!r},{c[i]!r},1000\n")
                if era == "A":
                    raw.append(f"{tk},{cal[era][i]},{c[i]!r}\n")
            feat.append(dict(era=era, ci=iE - 1, D=cal[era][iE - 1], E=cal[era][iE], ticker=tk, kept=True, set=st, month=month,
                             f01=100 * adr, f02=c[iE - 1], f04=float(rng.uniform(80, 99)), f09=float(rng.uniform(0, 2))))
            evs.append(dict(era=era, ci=iE - 1, ticker=tk, D=cal[era][iE - 1], E=cal[era][iE], level=level, adr20=adr, close=c[iE - 1], oE=o[iE], hE=h[iE], lE=l[iE], last_ci=N - 1))
            proxy = max(level, o[iE]); w = np.array(c[iE:iE + 61])
            big = bool(w.max() >= 1.5 * proxy)
            outc[st].append(dict(era=era, ci=iE - 1, ticker=tk, kept=True, big=int(big), first_hit=(int(np.argmax(w >= 1.5 * proxy)) if big else -1), maxc=w.max() / proxy, proxy=proxy))
    if late_event:
        feat.append(dict(feat[-1], D="2024-12-31", E="2025-01-02", ticker="LATE"))
    if late_bar:
        bars["A"].append("ZZZZ,2025-01-02,1.0,1.0,1.0,1.0,1\n")
    pd.DataFrame(feat).to_csv(tmp / "table.tsv.gz", sep="\t", index=False)
    pd.DataFrame(evs).to_parquet(tmp / "events.parquet")
    cfg = {"synthetic": True, "doc": str(tmp / "doc.md"), "out": str(tmp / "out"), "table": str(tmp / "table.tsv.gz"), "events": str(tmp / "events.parquet"),
           "cal": {}, "bars": {}, "raw_close_A": str(tmp / "rawA.csv.gz"), "guard": {}, "splits": str(tmp / "splits.psv"), "outcomes": {}, "sha": {}}
    for e in ("A", "B"):
        (tmp / f"cal{e}.txt").write_text("\n".join(cal[e]) + "\n"); cfg["cal"][e] = str(tmp / f"cal{e}.txt")
        with gzip.open(tmp / f"bars{e}.csv.gz", "wt") as fh:
            fh.writelines(bars[e])
        cfg["bars"][e] = str(tmp / f"bars{e}.csv.gz")
        (tmp / f"guard{e}.tsv").write_text("symbol\tbreaks\n"); cfg["guard"][e] = str(tmp / f"guard{e}.tsv")
    with gzip.open(tmp / "rawA.csv.gz", "wt") as fh:
        fh.writelines(raw)
    (tmp / "splits.psv").write_text("")
    for st in outc:
        pd.DataFrame(outc[st]).to_csv(tmp / f"out_{st}.tsv.gz", sep="\t", index=False); cfg["outcomes"][st] = str(tmp / f"out_{st}.tsv.gz")
    (tmp / "doc.md").write_text("# fixture doc\n" + doc_text)
    (tmp / "cfg.json").write_text(json.dumps(cfg))
    return tmp / "cfg.json", hashlib.sha256((tmp / "doc.md").read_bytes()).hexdigest()


def _run(mode, cfg, freeze):
    r = subprocess.run([sys.executable, str(RUN), mode, "--freeze", freeze, "--config", str(cfg)], capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def test_e2e_single_entry_point_on_a_synthetic_fixture():
    import vx_run as VR
    with tempfile.TemporaryDirectory() as tmp:
        cfg, fz = _fixture(tmp)
        rc, out, err = _run("choose", cfg, fz)
        assert rc == 2 and "gate" in err, (rc, err)                         # no gate stamp yet
        rc, out, err = _run("confirm", cfg, fz)
        assert rc == 2 and "pick" in err, (rc, err)                         # no pick yet
        rc, out, err = _run("gate", cfg, fz)
        assert rc == 0 and "SYNTHETIC GATE" in out, (rc, out[-500:], err[-2000:])
        rc, out, err = _run("choose", cfg, fz)
        assert rc == 0, err[-3000:]
        assert "SYNTHETIC FIXTURE" in out and "THE PICK:" in out
        for t in VR.TITLES:
            assert t in out, f"choose output lacks: {t}"
        rc2, _, err2 = _run("choose", cfg, fz)
        assert rc2 == 2 and "runs once" in err2
        rc, out, err = _run("confirm", cfg, fz)
        assert rc == 0, err[-3000:]
        for t in VR.TITLES:
            assert t in out, f"confirm output lacks: {t}"
        assert "VERDICT (row" in out and "TAGS:" in out and "Holm" in out
        rc2, _, err2 = _run("confirm", cfg, fz)
        assert rc2 == 2 and "runs once" in err2


def test_e2e_runs_with_the_f5_ruling_at_0_05():
    import vx_run as VR
    with tempfile.TemporaryDirectory() as tmp:
        cfg, fz = _fixture(tmp, doc_text=RULED.replace("0.10", "0.05"))
        for mode in ("gate", "choose", "confirm"):
            rc, out, err = _run(mode, cfg, fz)
            assert rc == 0, (mode, err[-3000:])
        assert "minimum gain for V2 / V3: 0.05 A" in out and "VERDICT (row" in out
        for t in VR.TITLES:
            assert t in out


def test_e2e_refusals():
    with tempfile.TemporaryDirectory() as tmp:
        cfg, fz = _fixture(tmp)
        rc, _, err = _run("gate", cfg, "0" * 64)
        assert rc == 2 and "sha256" in err                                   # a wrong freeze hash
    for bad, word in ((RULED.replace("(a)\n**F2", "PENDING\n**F2"), "F1"), (RULED.replace("**F2 RULING (operator):** (a)", "**F2 RULING (operator):** (b)"), "F2"),
                      (RULED.replace("0.10", "PENDING"), "F5"), ("", "F1")):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, fz = _fixture(tmp, doc_text=bad)
            rc, _, err = _run("gate", cfg, fz)                              # the right hash of an UNRULED doc is still refused
            assert rc == 2 and word in err, (bad, rc, err)
    with tempfile.TemporaryDirectory() as tmp:
        cfg, fz = _fixture(tmp, late_event=True)
        assert _run("gate", cfg, fz)[0] == 0
        rc, _, err = _run("choose", cfg, fz)
        assert rc != 0 and "after the seal" in err, err[-800:]              # an event dated 2025-01-02
    with tempfile.TemporaryDirectory() as tmp:
        cfg, fz = _fixture(tmp, late_bar=True)
        assert _run("gate", cfg, fz)[0] == 0
        rc, _, err = _run("choose", cfg, fz)
        assert rc != 0 and "after the seal" in err, err[-800:]              # a bar dated 2025-01-02, on a ticker no event uses
        assert not (Path(tmp) / "out" / "pick_a.json").exists()


def test_e2e_real_config_refuses_the_unruled_draft():
    """today's draft has no operator ruling: the real entry point must refuse it even with its correct sha256"""
    fz = hashlib.sha256(DOC.read_bytes()).hexdigest()
    if "**F1 RULING (operator):** (" in DOC.read_text():
        return                                                               # ruled and frozen later: nothing to prove here
    r = subprocess.run([sys.executable, str(RUN), "choose", "--freeze", fz], capture_output=True, text=True)
    assert r.returncode == 2 and "F1" in r.stderr, (r.returncode, r.stderr[-500:])


def test_doc_promises_the_tables_the_run_prints():
    import vx_run as VR
    text = DOC.read_text()
    for t in VR.TITLES:
        assert t.rstrip(" -") in text, f"the doc does not promise: {t}"



if __name__ == "__main__":
    fns = [f for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for f in fns:
        f()
    print(f"SYNTHETIC TEST: {len(fns)} of {len(fns)} passed - hand-built bars per exit variant, statistics, the ordered verdict list, and the entry point end to end on a synthetic fixture with its refusals")
