#!/usr/bin/env python3
"""#790 POST-REVEAL cause check (written AFTER reading ../score.out.txt): recount.py with the zero-range abstain
(stop >= level -> refused, the live SETUP_ZERO_RANGE) added to the refusal, plus the BUYABLE count (top 5 AND fires AND
not refused). Everything else is recount.py unchanged; (a) is skipped.

#790 BLIND RECOUNT (2026-12-05; offline, $0, research only — no list gate, buy rule, exit, size or safeguard change).

Written BEFORE reading the first scorer's score.py / coverage.py / score.out.txt / RESULT.md in the parent folder; only
its prereg.md (the frozen weekly grid, commit 0d1ee01c) was read. Era-A bars only (cb702_pre_v2, asserted < 2025); the
sealed 2025-26 data and apollo_data/cb702/ are never opened. The dated-buy scorecard fixture (tests/fixtures, E < 2025,
asserted) is read only for the 12-04 "big winners of 26" column.

FRAME (held, row B1 / N1): the 266-night capture `_scoreboard_s2_1129/fit_nights_capture.parquet` (100,033 list rows);
Qullamaggie's 462 fit-year buys (`s2_core.load_buys`, part = fit); the buy's night = the first E of its window where
it is listed + reading + fired, else listed + reading, else listed (not in base); eligible = reading AND fired; rank =
1 + eligible peers with a better live pick rank (`rank_pm`, ties by ticker); picked = rank <= 5 (narrow-not-fired buys
are ranked too, as in N1 / 12-04). Bar = +10 points (>= 143 of 462). Baseline must give 97 picked, 212 on the list,
median eligible over buy nights 108, median admitted names a night 192. Calibration: B1's chosen narrow OR F40 2.5 must
give 101 picked, 240 on the list, big winners 24 of 26.

(a) WEEKLY — OWN CODE (ISO-week resample of the last 200 sessions ending D, fractal swing pivots with alternation,
    legs, ratio = mean(last 2 legs) / max leg, >= 3 legs; flat = swing-high band and swing-low band in mean weekly
    ranges of the 10 weeks ending D's week, >= 2 of each), asserted equal to `bv.weekly_readings` on every row.
    Frozen primaries (prereg): WN 26 weeks k = 2, T in {0.4, 0.5, 0.6, 0.7}; WF 16 weeks k = 1, B in {0.25 .. 2.0}.
    Unscored = NO. Plateau rule as prereg (recov >= 10; neighbours eligible and lift within +-15%; highest lift, ties
    -> tighter). Each threshold scored alone and narrow-OR.

(b) WIDE-STOP REFUSAL — definition written here before any number (no prereg covers it):
    live rule (broker/breakout_v1_entry.evaluate): stop = the day's low so far floored to the cent; refused when
    (level - stop) / level > ADR20 (or ADR20 unknown / <= 0); level = max(ORH5, list level). Daily bars cannot see
    the low up to the break minute or ORH5, so:
      WS-A (headline, as specified)  level = the list level; stop = floor(low of E) -> an UPPER bound on refusals
                                     for names whose low came after the break.
      WS-B (level lifted to open)    level = max(list level, open of E) (ORH5 >= open) — more refusals on gap-ups.
    ADR20 = the capture's `in_adr20` (bridged to a recompute from bars). Applied only to rows that FIRED (no break =
    no entry attempt). Scored three ways:
      held+peers   the buy's night held at the baseline night; a refused buy is not picked; refused peers leave
                   the eligible set (ranks can improve)
      held only    the buy's night held; refused buy not picked; peers untouched
      re-chosen    fired := fired AND not refused everywhere, the buy's night re-chosen
    Minute side check (labelled, his fired buys with era-A minutes only): exact live rule with ORH5 and the low through
    the break minute, minute prices scaled to the daily bar (skipped when the day's high/low disagree > 1%).

RUN   python3 scripts/probes/_790_weekly_widestop_1205/recount/recount.py   (writes recount.out.txt beside it)
"""
import csv, gzip, math, os, sys
from datetime import date
from multiprocessing import get_context

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "/Users/alvinfung/apollo_the_wise"
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "scripts/probes/_scoreboard_s2_1129"))
from agents.market_intelligence import breakout_v1 as bv  # noqa: E402

CAPTURE = os.path.join(REPO, "scripts/probes/_scoreboard_s2_1129/fit_nights_capture.parquet")
BARS_A = "/Users/alvinfung/apollo_data/cb702_pre_v2/daily_closes_all.csv.gz"
CAL_A = "/Users/alvinfung/apollo_data/cb702_pre_v2/sessions.txt"
MIN_A = "/Users/alvinfung/apollo_data/cb702_pre_v2/minutes"
FX = os.path.join(REPO, "tests/fixtures/qm_breakout_scorecard")
SLICE = 200
WN_T = (0.4, 0.5, 0.6, 0.7)
WF_B = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
OUT = open(os.path.join(HERE, "compare_zero.out.txt"), "w")


def w(s=""):
    print(s, flush=True); OUT.write(s + "\n"); OUT.flush()


# ───────────────────────── own weekly code ─────────────────────────
def my_weeks(ds, h, l, c):
    keys = [d.isocalendar()[:2] for d in ds]
    WH, WL, WC = [], [], []
    i = 0
    while i < len(keys):
        j = i
        while j + 1 < len(keys) and keys[j + 1] == keys[i]:
            j += 1
        WH.append(max(h[i:j + 1])); WL.append(min(l[i:j + 1])); WC.append(c[j])
        i = j + 1
    return np.array(WH, float), np.array(WL, float), np.array(WC, float)


def my_pivots(H, L, k):
    raw = []
    for i in range(k, len(H) - k):
        ish = H[i] == max(H[i - k:i + k + 1])
        isl = L[i] == min(L[i - k:i + k + 1])
        if ish and isl:
            prev = raw[-1][2] if raw else 0
            raw.extend([(i, L[i], -1), (i, H[i], 1)] if prev == 1 else [(i, H[i], 1), (i, L[i], -1)])
        elif ish:
            raw.append((i, H[i], 1))
        elif isl:
            raw.append((i, L[i], -1))
    piv = []
    for p in raw:
        if piv and piv[-1][2] == p[2]:
            better = p[1] > piv[-1][1] if p[2] == 1 else p[1] < piv[-1][1]
            if better:
                piv[-1] = p
        else:
            piv.append(p)
    return piv


def my_ratio(WH, WL, weeks, k):
    if len(WH) < weeks:
        return None
    H, L = np.log(WH[-weeks:]), np.log(WL[-weeks:])
    if not (np.isfinite(H).all() and np.isfinite(L).all()):
        return None
    piv = my_pivots(H, L, k)
    if not piv:
        return None
    legs = [abs(piv[j + 1][1] - piv[j][1]) for j in range(len(piv) - 1)]
    i0, v0, t0 = piv[-1]
    if i0 + 1 < len(H):
        legs.append(max(0.0, v0 - L[i0 + 1:].min()) if t0 == 1 else max(0.0, H[i0 + 1:].max() - v0))
    else:
        legs.append(0.0)
    if len(legs) < 3:
        return None
    top = max(legs)
    if not (math.isfinite(top) and top > 0):
        return None
    r = (legs[-1] + legs[-2]) / 2 / top
    return r if math.isfinite(r) else None


def my_flat(WH, WL, WC, weeks, k, adr_n=10):
    """-> (hi_band, lo_band, n_hi, n_lo) or None"""
    if len(WH) < max(weeks, adr_n):
        return None
    adr = float(np.mean((WH[-adr_n:] - WL[-adr_n:]) / WC[-adr_n:]))
    H, L = np.log(WH[-weeks:]), np.log(WL[-weeks:])
    if not (np.isfinite(H).all() and np.isfinite(L).all()) or not (math.isfinite(adr) and adr > 0):
        return None
    piv = my_pivots(H, L, k)
    hs = [v for _i, v, t in piv if t == 1]
    ls = [v for _i, v, t in piv if t == -1]
    return ((max(hs) - min(hs)) / adr if len(hs) >= 2 else None, (max(ls) - min(ls)) / adr if len(ls) >= 2 else None,
            len(hs), len(ls))


def flat_ok(m, B):
    return m is not None and m[2] >= 2 and m[3] >= 2 and m[0] is not None and m[1] is not None and m[0] <= B and m[1] <= B


# ───────────────────────── bars ─────────────────────────
_B = {}


def load_bars(keep):
    per = {}
    with gzip.open(BARS_A, "rt") as fh:
        for ln in fh:
            f = ln.rstrip("\n").split(",")
            if f[0] not in keep:
                continue
            assert f[1] < "2025-01-01", f[1]
            per.setdefault(f[0], []).append(f[1:6])
    out = {}
    for tk, rr in per.items():
        rr.sort(key=lambda x: x[0])
        out[tk] = ([date.fromisoformat(x[0]) for x in rr],) + tuple(np.array([float(x[j]) for x in rr]) for j in (1, 2, 3, 4))
    return out


def _bv_equal(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) < 1e-9


def _work(items):
    res = []
    for tk, rows in items:
        ds, o, h, l, c = _B[tk]
        pos = {d: i for i, d in enumerate(ds)}
        for idx, D_iso, E_iso in rows:
            D = pos.get(date.fromisoformat(D_iso))
            if D is None:
                res.append((idx, None)); continue
            a = max(0, D - SLICE + 1)
            WH, WL, WC = my_weeks(ds[a:D + 1], h[a:D + 1], l[a:D + 1], c[a:D + 1])
            wn = my_ratio(WH, WL, 26, 2)
            wf = my_flat(WH, WL, WC, 16, 1)
            # bridge to the module on the same slice
            r2 = bv.weekly_readings(ds[a:], o[a:], h[a:], l[a:], c[a:], D - a, 26, k=2)
            r1 = bv.weekly_readings(ds[a:], o[a:], h[a:], l[a:], c[a:], D - a, 16, k=1)
            f1 = r1["flat"]
            same_wn = _bv_equal(wn, r2["ratio"])
            if f1 is None or wf is None:
                same_wf = f1 is None and wf is None
            else:
                same_wf = (f1["n_hi"], f1["n_lo"]) == wf[2:] and _bv_equal(f1["hi_band"], wf[0]) and _bv_equal(f1["lo_band"], wf[1])
            f40 = bv.flat_base_measure(h, l, c, D, 40)
            adr_re = float(np.mean((h[D - 19:D + 1] - l[D - 19:D + 1]) / c[D - 19:D + 1])) if D >= 19 else None
            eb = None
            if D + 1 < len(ds) and ds[D + 1].isoformat() == E_iso:
                eb = (float(o[D + 1]), float(h[D + 1]), float(l[D + 1]), float(c[D + 1]))
            res.append((idx, {"wn": wn, "wf": wf, "same_wn": same_wn, "same_wf": same_wf,
                              "f40": bv.flat_base_pass(f40, 2.5), "adr_re": adr_re, "eb": eb}))
    return res


# ───────────────────────── frame ─────────────────────────
def main():
    cap = pd.read_parquet(CAPTURE)
    assert len(cap) == 100033 and (cap.E <= "2020-12-31").all() and cap.ci.nunique() == 266
    cal = [x.strip() for x in open(CAL_A)]
    assert cal[-1] < "2025-01-01"
    w("# #790 BLIND RECOUNT — weekly primaries + wide-stop refusal (own code; frame held)")
    global _B
    _B = load_bars(set(cap.ticker))
    by = {}
    for idx, tk, D, E in zip(cap.index, cap.ticker, cap.D, cap.E):
        by.setdefault(tk, []).append((idx, D, E))
    items = list(by.items())
    with get_context("fork").Pool(8) as pool:
        M = dict(r for part in pool.map(_work, [items[i::16] for i in range(16)]) for r in part)
    ms = [M[i] for i in cap.index]
    nobar = sum(m is None for m in ms)
    w(f"rows {len(cap)}; no era-A bar at D {nobar}")
    sw = sum(1 for m in ms if m is not None and m["same_wn"]); sf = sum(1 for m in ms if m is not None and m["same_wf"])
    w(f"own weekly code == bv.weekly_readings: WN26 k2 {sw} / {len(cap) - nobar}; WF16 k1 {sf} / {len(cap) - nobar}")
    assert sw == sf == len(cap) - nobar
    unwn = sum(1 for m in ms if m is None or m["wn"] is None)
    unwf = sum(1 for m in ms if m is None or m["wf"] is None or m["wf"][2] < 2 or m["wf"][3] < 2)
    w(f"unscored: WN26 k2 {unwn} ({unwn/len(cap):.2%}; prereg 5.70%) | WF16 k1 {unwf} ({unwf/len(cap):.2%}; prereg 9.83%)")

    # bridges for (b)
    eb_ok = [m is not None and m["eb"] is not None for m in ms]
    hasE = cap.has_e.to_numpy()
    w(f"E bar present: {sum(eb_ok)}; capture has_e {int(hasE.sum())}; disagree {int(sum(a != b for a, b in zip(eb_ok, hasE)))}")
    fired_re = np.array([ok and m["eb"][1] > lv for ok, m, lv in zip(eb_ok, ms, cap.level)])
    fired = cap.fired.to_numpy()
    w(f"fired recomputed (high(E) > level) vs capture on listed rows: disagree {int((fired_re != fired).sum())} "
      f"(capture fired {int(fired.sum())}, recompute {int(fired_re.sum())})")
    adr = cap.in_adr20.to_numpy(dtype=float)
    adr_re = np.array([np.nan if (m is None or m["adr_re"] is None) else m["adr_re"] for m in ms])
    dd = np.abs(adr - adr_re)
    w(f"in_adr20 vs ADR20 recomputed from bars: max |diff| {np.nanmax(dd):.2e}; rows > 1e-6 {int((dd > 1e-6).sum())}; "
      f"in_adr20 null {int(np.isnan(adr).sum())}, <= 0 {int((adr <= 0).sum())}")

    import s2_core as C
    buys = C.load_buys(); fit = [b for b in buys if b["part"] == "fit"]; assert len(fit) == 462
    assert all(cal[ci] == D and cal[ci + 1] == E for ci, D, E in zip(cap.ci, cap.D, cap.E))
    # windows: nights ci = E-1 for the sessions E of [lo, hi] (all fit nights are era A)
    import bisect
    need = {}
    for bi, b in enumerate(fit):
        a_, z = bisect.bisect_left(cal, b["lo"]), bisect.bisect_right(cal, b["hi"])
        cis = [e - 1 for e in range(max(a_, 1), z)]
        if cis:
            need[bi] = cis
    nights = {int(ci): np.flatnonzero(cap.ci.to_numpy() == ci) for ci in sorted(cap.ci.unique())}
    tk_arr = cap.ticker.to_numpy(); rpm = cap.rank_pm.to_numpy()
    tix = {ci: {tk_arr[j]: j for j in js} for ci, js in nights.items()}
    narrow0 = cap.narrow.to_numpy()

    def rank(j, ci, elig):
        js = nights[ci]
        e = elig[js].copy(); e[js == j] = False
        better = (rpm[js] < rpm[j]) | ((rpm[js] == rpm[j]) & (tk_arr[js] < tk_arr[j]))
        return 1 + int((e & better).sum())

    def run(reading, fire, held=None, peer_elig=None, buy_block=None):
        """-> dict. reading/fire = row arrays. held = {bi: (j, state)} to hold nights; peer_elig overrides the peer set;
        buy_block = row bool: a held buy on a blocked row is not picked."""
        elig = reading & fire
        pe = elig if peer_elig is None else peer_elig
        st, picked, nb, out = {}, 0, [], {}
        for bi, cis in need.items():
            t = fit[bi]["ticker"]
            if held is not None:
                j, s = held[bi]
            else:
                L = [(ci, tix[ci][t]) for ci in cis if ci in tix and t in tix[ci]]
                f = [x for x in L if reading[x[1]] and fire[x[1]]]
                n = [x for x in L if reading[x[1]]]
                j, s = (f[0][1], "narrow_fired") if f else (n[0][1], "narrow_not_fired") if n else \
                       (L[0][1], "listed_not_narrow") if L else (None, "not_listed")
            st[s] = st.get(s, 0) + 1
            r = None
            if s in ("narrow_fired", "narrow_not_fired"):
                ci = int(cap.ci.iat[j])
                r = rank(j, ci, pe)
                if buy_block is not None and buy_block[j]:
                    r = None
                picked += r is not None and r <= 5
                nb.append(int(pe[nights[ci]].sum()))
            out[bi] = (j, s, r)
        el_n = [int(pe[js].sum()) for js in nights.values()]
        ad_n = [int(reading[js].sum()) for js in nights.values()]
        reach = st.get("narrow_fired", 0) + st.get("narrow_not_fired", 0)
        return {"picked": picked, "st": st, "reach": reach, "ne": float(np.median(el_n)), "na": float(np.median(ad_n)),
                "nb": float(np.median(nb)), "rows": out}

    base = run(narrow0, fired)
    w(f"\nBASELINE live narrow: picked {base['picked']} of 462; on the list (reading) {base['reach']}; states {base['st']}; "
      f"median a night eligible {base['ne']:.0f}, admitted {base['na']:.0f}; eligible on buy nights {base['nb']:.0f}")
    assert base["picked"] == 97 and base["reach"] == 212 and base["nb"] == 108 and base["na"] == 192

    # 12-04 "big winners of 26" — the 269 dated buys on the fixture bars (reading at D; narrow = live narrow_reading)
    fbuys = list(csv.DictReader(open(os.path.join(FX, "buys.tsv")), delimiter="\t"))
    assert all(r["E"] < "2025-01-01" for r in fbuys)
    fb = {}
    with gzip.open(os.path.join(FX, "bars.psv.gz"), "rt") as f:
        for r in csv.DictReader(f, delimiter="|"):
            assert r["date"] < "2025-01-01"
            fb.setdefault(r["eid"], []).append(r)
    fx = []
    for r in fbuys:
        rr = sorted(fb[r["eid"]], key=lambda x: x["date"])
        ds = [date.fromisoformat(x["date"]) for x in rr]
        o, h, l, c = (np.array([float(x[k]) for x in rr]) for k in "ohlc")
        D = ds.index(date.fromisoformat(r["D"]))
        a = max(0, D - SLICE + 1)
        WH, WL, WC = my_weeks(ds[a:D + 1], h[a:D + 1], l[a:D + 1], c[a:D + 1])
        fx.append({"sym": r["sym"], "E": r["E"], "big": r["big_winner"] == "1", "nar": bv.narrow_reading(h, l, D)["pass"],
                   "f40": bv.flat_base_pass(bv.flat_base_measure(h, l, c, D, 40), 2.5),
                   "wn": my_ratio(WH, WL, 26, 2), "wf": my_flat(WH, WL, WC, 16, 1)})
    big_n = sum(x["big"] for x in fx)
    big_nar = sum(x["big"] and x["nar"] for x in fx)
    w(f"fixture: {len(fx)} dated buys, big winners {big_n}; live narrow passes {sum(x['nar'] for x in fx)}, big {big_nar}")
    assert len(fx) == 269 and big_n == 26 and big_nar == 22

    def big_col(fn):
        alone = [x for x in fx if x["big"] and fn(x)]
        orr = [x for x in fx if x["big"] and (x["nar"] or fn(x))]
        back = [(x["sym"], x["E"]) for x in orr if not x["nar"]]
        return len(alone), len(orr), back

    def line(label, R, bigs=None):
        s = (f"{label:<30} picked {R['picked']:>3} ({(R['picked'] - 97) / 462 * 100:+5.1f} pts; bar 143) | his buys on the list "
             f"{R['reach']:>3} | median names a night: eligible {R['ne']:>4.0f}, admitted {R['na']:>4.0f}, eligible on buy nights "
             f"{R['nb']:>4.0f}")
        if bigs is not None:
            s += f" | big winners {bigs} of 26"
        w(s)

    # calibration: B1's chosen cell
    f40 = np.array([m is not None and m["f40"] for m in ms])
    cal_r = run(narrow0 | f40, fired)
    b = big_col(lambda x: x["f40"])
    line("CALIB narrow OR F40 2.5", cal_r, f"{b[1]} back {b[2]}")
    assert cal_r["picked"] == 101 and cal_r["reach"] == 240 and b[1] == 24

    # (a) weekly primaries
    not_narrow = ~narrow0
    for fam, xs in ():
        w(f"\n## (a) {fam} (frozen primary)")
        ors, lift = {}, {}
        for x in xs:
            if fam.startswith("WN"):
                col = np.array([m is not None and m["wn"] is not None and m["wn"] <= x for m in ms])
                fn = lambda z, x=x: z["wn"] is not None and z["wn"] <= x
            else:
                col = np.array([m is not None and flat_ok(m["wf"], x) for m in ms])
                fn = lambda z, x=x: flat_ok(z["wf"], x)
            ra = run(col, fired); bg = big_col(fn)
            line(f"{fam} {x} alone", ra, f"{bg[0]}")
            ro = run(narrow0 | col, fired)
            line(f"narrow OR {fam} {x}", ro, f"{bg[1]} back {bg[2]}")
            readm = float((col & not_narrow).sum() / not_narrow.sum())
            recov = ro["reach"] - 212
            ors[x] = recov
            lift[x] = (recov / 71) / readm if readm > 0 else 0.0
            w(f"    recov {recov:+d}, not-narrow admitted {readm:.2%}, lift {lift[x]:.3f}")
        plat = []
        for i, x in enumerate(xs):
            nb_ = [xs[j] for j in (i - 1, i + 1) if 0 <= j < len(xs)]
            if ors[x] >= 10 and all(ors[y] >= 10 and abs(lift[y] - lift[x]) <= 0.15 * lift[x] for y in nb_):
                plat.append(x)
        pick = max(plat, key=lambda x: (round(lift[x], 9), -xs.index(x))) if plat else None
        w(f"plateau cells {plat or 'none'}; CHOSEN {pick if pick is not None else 'NO PLATEAU'}")

    # (b) wide-stop refusal
    w("\n## (b) wide-stop refusal (refused when (level - floor(low E)) / level > ADR20; ADR20 null/<=0 = refused)")
    lo = np.array([np.nan if (m is None or m["eb"] is None) else m["eb"][2] for m in ms])
    op = np.array([np.nan if (m is None or m["eb"] is None) else m["eb"][0] for m in ms])
    stop = np.floor(np.round(lo * 100, 6)) / 100
    lvl = cap.level.to_numpy(dtype=float)
    bad_adr = ~(np.isfinite(adr) & (adr > 0))
    defs = {"WS-A list level": lvl, "WS-B level lifted to open": np.maximum(lvl, op)}
    fit_big = {bi for bi, bb in enumerate(fit) if bb.get("big")}
    for name, L in defs.items():
        with np.errstate(invalid="ignore"):
            refused = fired & (bad_adr | (stop >= L) | ((L - stop) / L > adr))
        ne_ref = float(np.median([int((narrow0 & refused)[js].sum()) for js in nights.values()]))
        ne_fir = float(np.median([int((narrow0 & fired)[js].sum()) for js in nights.values()]))
        w(f"\n### {name}: refused fired rows {int(refused.sum())} of {int(fired.sum())} "
          f"(narrow fired {int((narrow0 & refused).sum())} of {int((narrow0 & fired).sum())}); median a night: narrow+fired "
          f"{ne_fir:.0f}, of them refused {ne_ref:.0f}")
        held = {bi: (j, s) for bi, (j, s, r) in base["rows"].items()}
        bf = [bi for bi, (j, s, r) in base["rows"].items() if s == "narrow_fired"]
        bp = [bi for bi, (j, s, r) in base["rows"].items() if r is not None and r <= 5]
        rf = [bi for bi in bf if refused[base["rows"][bi][0]]]
        w(f"his buys refused on their baseline night: {len(rf)} of {len(bf)} that fired; of the 97 picked "
          f"{sum(1 for bi in bp if bi in rf)}; fit big winners refused {sum(1 for bi in rf if bi in fit_big)} of "
          f"{sum(1 for bi in bf if bi in fit_big)} fired big winners")
        b_fp = [bi for bi, (j, s, r) in base["rows"].items() if s == "narrow_fired" and r <= 5]
        w(f"BUYABLE picks (top 5 AND fired): {len(b_fp)} today -> {sum(1 for bi in b_fp if not refused[base['rows'][bi][0]])} not refused; zero-range buys {sum(1 for bi in bf if stop[base['rows'][bi][0]] >= L[base['rows'][bi][0]])}")
        R1 = run(narrow0, fired, held=held, peer_elig=narrow0 & fired & ~refused, buy_block=refused)
        line("held + refused peers out", R1)
        R2 = run(narrow0, fired, held=held, buy_block=refused)
        line("held, peers untouched", R2)
        R3 = run(narrow0, fired & ~refused)
        line("re-chosen (fired AND not refused)", R3)
        w(f"    re-chosen BUYABLE (state narrow_fired AND rank <= 5 in the re-chosen run): {sum(1 for j, s_, r in R3['rows'].values() if s_ == 'narrow_fired' and r <= 5)}")
        w(f"    re-chosen states {R3['st']} (a refused buy falls to narrow_not_fired and the frame still ranks it)")
        R4 = run(narrow0, fired & ~refused, buy_block=refused)
        line("re-chosen, refused buy not picked", R4)
        if name.startswith("WS-A"):
            refA, rfA = refused, rf
    # minute side check on his fired buys (baseline nights) with era-A minutes on E
    w("\n## minute side check (exact live rule: level = max(ORH5, list level); stop = floor(low through the break minute))")
    bf = [(bi, base["rows"][bi][0]) for bi, (j, s, r) in base["rows"].items() if s == "narrow_fired"]
    cover = skip = 0; agree = 0; tab = {"min ref / daily ref": 0, "min ok / daily ref": 0, "min ref / daily ok": 0, "min ok / daily ok": 0,
                                       "no break after 09:35": 0}
    cache = {}
    for bi, j in bf:
        t, E = tk_arr[j], cap.E.iat[j]
        if E not in cache:
            p = os.path.join(MIN_A, f"{E}.psv.gz"); d = {}
            if os.path.exists(p):
                with gzip.open(p, "rt") as fh:
                    for ln in fh:
                        f = ln.rstrip("\n").split("|")
                        d.setdefault(f[0], []).append((int(f[1]), float(f[3]), float(f[4])))
            cache[E] = d
        mb = cache[E].get(t)
        if not mb:
            continue
        mb.sort()
        o_, h_, l_, c_ = ms[j]["eb"]
        mh, ml = max(x[1] for x in mb), min(x[2] for x in mb)
        k = h_ / mh
        if abs(l_ / ml - k) / k > 0.01:
            skip += 1; continue
        cover += 1
        rng = [x for x in mb if x[0] < 5]
        if not rng:
            tab["no break after 09:35"] += 1; continue
        level = max(max(x[1] for x in rng) * k, lvl[j])
        brk = next((x for x in mb if x[0] >= 5 and x[1] * k > level), None)
        if brk is None:
            tab["no break after 09:35"] += 1; continue
        low = min(x[2] for x in mb if x[0] <= brk[0]) * k
        st_ = math.floor(round(low * 100, 6)) / 100
        mref = bad_adr[j] or (level - st_) / level > adr[j]
        tab[f"min {'ref' if mref else 'ok'} / daily {'ref' if refA[j] else 'ok'}"] += 1
    w(f"his fired buys {len(bf)}; with minutes {cover} (+{skip} skipped: scale mismatch > 1%); {tab}")
    OUT.close()


if __name__ == "__main__":
    main()
