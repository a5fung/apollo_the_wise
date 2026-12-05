#!/usr/bin/env python3
"""#790 — a FLAT-BASE reading and a WEEKLY reading of breakout v1's list, scored on the fixed scoreboard (2026-12-04;
offline, $0, research only — no list gate, buy rule, exit, size or safeguard changes with this file).

WHY   his 2026-12-02 correction on BB ("local tops and bottoms forming as clean flat base ... it's not erratic") and his
      follow-up ("investigate looking at different timeframes to spot patterns"). The live narrow reading (swings
      ratio <= 0.6 over 40 sessions) demands SHRINKING swings, so an even flat rectangle never reads narrow (BB 0.96).
FRAME (fixed, docs/analysis/breakout_scoreboard.md — the N1 row's frame, one layer = selection): every list row of the
      266 nights of Qullamaggie's 2017-20 buy windows (`_scoreboard_s2_1129/fit_nights_capture.parquet`, captured under
      the live version, era-A store, 100,033 rows); his 462 fit-year buys (`s2_core.load_buys`); a buy's night =
      `s2_core.choose_night`; eligible = the reading passes AND the name fires on E; rank = the live pick model's order
      among eligible names; picked = rank <= 5. Today (live narrow): 97 of 462, median eligible names a night 108.
BARS  era A only: `apollo_data/cb702_pre_v2/daily_closes_all.csv.gz` (2016-01-04 .. 2022-06-30, asserted < 2025). The
      sealed 2025-26 research data (#710) and the cb702/ folder are NOT opened. Bridge: the live narrow ratio recomputed
      from these bars must equal the capture's `narrow_ratio` row for row.

FROZEN BEFORE ANY SCORE (written 2026-12-04 before this file first ran; BB / VOR are read AFTER the choice, never used
to pick it):
  readings  F  = daily flat (`bv.flat_base_measure` + `bv.flat_base_pass`): window W sessions, band B in ADR20
            WN = weekly swings ratio (`bv.weekly_readings`.ratio <= T over `weeks` weekly bars, k = 2); UNSCORED = NO
            WF = weekly flat (`bv.weekly_readings`.flat, band B in mean weekly ranges); UNSCORED = NO
  grid      F : W in {30, 40, 60}; B in {0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0}
            WN: weeks in {8, 12, 16}; T in {0.4, 0.5, 0.6, 0.7}
            WF: weeks in {8, 12, 16}; B in {0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0}
  primary   window: F 40 sessions (the live narrow window); WN / WF 12 weeks (~ the 60-session base the eye reads)
  rows      each reading ALONE (replaces narrow) and narrow-OR-reading (adds to the live narrow names)
  plateau   per family and window, on the narrow-OR-reading rows: recov(x) = his fit buys that reach the eligible
            list beyond today's 212; readm(x) = the share of NOT-narrow list rows the reading admits; lift = (recov /
            the 71 listed-not-narrow buys) / readm. A cell is eligible when recov >= 10. A cell is ON A PLATEAU when every
            grid neighbour is eligible and its lift is within +-15% of the cell's. The chosen cell = the plateau cell
            with the highest lift (ties -> the tighter cell). No plateau cell = "no plateau", nothing chosen.
  bar       the scoreboard's +10 points (>= 143 of 462 picked), as for N1. A reading below it is a measurement, and any
            change to the live paper buy rule is HIS call (CHANGE_PROCESS) whatever this prints.

RUN   python3 scripts/probes/_790_flat_base_1204/score.py   (writes score.out.txt beside it; ~1 minute)
"""
import csv, gzip, os, sys
from datetime import date
from multiprocessing import get_context

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO)
from agents.market_intelligence import breakout_v1 as bv  # noqa: E402
from agents.market_intelligence import consolidation_breakout as cb  # noqa: E402

MAIN_REPO = "/Users/alvinfung/apollo_the_wise"
CAPTURE = os.path.join(MAIN_REPO, "scripts/probes/_scoreboard_s2_1129/fit_nights_capture.parquet")
BARS_A = "/Users/alvinfung/apollo_data/cb702_pre_v2/daily_closes_all.csv.gz"
FX = os.path.join(REPO, "tests/fixtures/qm_breakout_scorecard")
F_GRID = {30: (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0), 40: (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0),
          60: (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)}
WN_GRID = {8: (0.4, 0.5, 0.6, 0.7), 12: (0.4, 0.5, 0.6, 0.7), 16: (0.4, 0.5, 0.6, 0.7)}
WF_GRID = {8: (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0), 12: (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0),
           16: (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)}
PRIMARY = {"F": 40, "WN": 12, "WF": 12}
WEEKLY_SLICE = 130          # sessions handed to the weekly resample (>= 18 whole weeks; only the last 16 are read)
PLATEAU_TOL, RECOV_MIN = 0.15, 10
# POST-HOC (added 2026-12-04 AFTER the frozen run, disclosed, never chosen from): weekly swings at k = 1, because at the
# frozen k = 2 the weekly swing ratio is unscored on most rows and the weekly flat finds < 2 swing highs on most charts.
POSTHOC_K1_WEEKS = (12, 16)
OUT = open(os.path.join(HERE, "score.out.txt"), "w")


def w(s=""):
    print(s, flush=True); OUT.write(s + "\n"); OUT.flush()


# ───────────────────────── the measures of one chart at D ─────────────────────────
def measures(ds, o, h, l, c, D):
    out = {"narrow_ratio": bv.swings_shrink_ratio(h, l, D)}
    for W in F_GRID:
        out[f"F{W}"] = bv.flat_base_measure(h, l, c, D, W)
    a = max(0, D - WEEKLY_SLICE + 1)
    for wk in sorted(set(WN_GRID) | set(WF_GRID)):
        r = bv.weekly_readings(ds[a:], o[a:], h[a:], l[a:], c[a:], D - a, wk)
        out[f"WN{wk}"], out[f"WF{wk}"], out["n_weeks"] = r["ratio"], r["flat"], r["n_weeks"]
    for wk in POSTHOC_K1_WEEKS:      # POST-HOC sensitivity (added after the frozen grid read mostly unscored at k = 2)
        r = bv.weekly_readings(ds[a:], o[a:], h[a:], l[a:], c[a:], D - a, wk, k=1)
        out[f"WNk1_{wk}"], out[f"WFk1_{wk}"] = r["ratio"], r["flat"]
    return out


def passes(m, fam, win, x):
    if fam == "F":
        return bv.flat_base_pass(m[f"F{win}"], x)
    if fam in ("WN", "WNk1_"):
        r = m[f"{fam}{win}"]
        return r is not None and r <= x
    return bv.flat_base_pass(m[f"{fam}{win}"], x)


# ───────────────────────── era-A bars, per ticker ─────────────────────────
_B = {}


def _work(items):
    out = []
    for tk, rows in items:
        ds, o, h, l, c = _B[tk]
        pos = {d: i for i, d in enumerate(ds)}
        for idx, D_iso in rows:
            D = pos.get(D_iso)
            out.append((idx, None if D is None else measures(ds, o, h, l, c, D)))
    return out


def load_bars(tickers):
    keep = set(tickers)
    per = {}
    with gzip.open(BARS_A, "rt") as fh:
        for ln in fh:
            f = ln.rstrip("\n").split(",")
            if f[0] not in keep:
                continue
            assert f[1] < "2025-01-01", f"era-A bars hold a row dated {f[1]}"
            per.setdefault(f[0], []).append(f[1:7])
    out = {}
    for tk, rr in per.items():
        rr.sort(key=lambda x: x[0])
        out[tk] = ([date.fromisoformat(x[0]) for x in rr],) + tuple(np.array([float(x[k]) for x in rr]) for k in range(1, 5))
    return out


def main():
    cap = pd.read_parquet(CAPTURE)
    assert (cap.E <= "2020-12-31").all() and len(cap) == 100033
    w("# #790 flat-base + weekly readings on the fixed scoreboard (2026-12-04; frame = N1's; outcome-free)")
    bars = load_bars(cap.ticker.unique())
    global _B
    _B = bars
    by_t = {}
    for idx, tk, D in zip(cap.index, cap.ticker, cap.D):
        by_t.setdefault(tk, []).append((idx, date.fromisoformat(D)))
    items = list(by_t.items())
    chunks = [items[i::8] for i in range(8)]
    with get_context("fork").Pool(8) as pool:
        res = [r for part in pool.map(_work, chunks) for r in part]
    M = dict(res)
    cap["m"] = [M[i] for i in cap.index]
    miss = int(cap.m.isna().sum())
    # bridge: the live narrow ratio from these bars == the capture's, row for row
    rr = np.array([np.nan if (m is None or m["narrow_ratio"] is None) else m["narrow_ratio"] for m in cap.m])
    cr = cap.narrow_ratio.to_numpy(dtype=float)
    same = (np.isnan(rr) & np.isnan(cr)) | (np.abs(rr - cr) < 1e-9)
    w(f"bridge: rows {len(cap)}, no bar at D {miss}, live narrow ratio recomputed == capture on {int(same.sum())} "
      f"({same.mean():.4%}); differing rows {int((~same).sum())}")
    assert same.mean() > 0.995, "the era-A bars do not reproduce the capture's narrow reading"

    sys.path.insert(0, os.path.join(REPO, "scripts/probes/_scoreboard_s2_1129"))
    import s2_core as C
    buys = C.load_buys(); fit = [b for b in buys if b["part"] == "fit"]; assert len(fit) == 462
    cal = [ln.strip() for ln in open("/Users/alvinfung/apollo_data/cb702_pre_v2/sessions.txt")]   # the era-A store's calendar
    assert all(cal[ci] == D and cal[ci + 1] == E for ci, D, E in zip(cap.ci, cap.D, cap.E)) and cal[-1] < "2025-01-01"
    need = C.nights_needed(fit, cal, "A")

    def run(narrow_col):
        d = cap.assign(narrow=narrow_col)
        nights = {int(ci): g.reset_index(drop=True) for ci, g in d.groupby("ci")}
        tabs = {ci: {r["ticker"]: r for r in g[["ticker", "narrow", "fired"]].to_dict("records")} for ci, g in nights.items()}
        st, picked, nel, nadm, rows, nel_b = {}, 0, [], [], [], []
        for ci, g in nights.items():
            nel.append(int((g.narrow & g.fired).sum())); nadm.append(int(g.narrow.sum()))
        for bi, cis in need.items():
            b = fit[bi]
            ci, s = C.choose_night(tabs, b["ticker"], cis); st[s] = st.get(s, 0) + 1
            r = None
            if s in ("narrow_fired", "narrow_not_fired"):
                n = nights[ci]; r = C.rank_among_eligible(n, b["ticker"], C.b0_score(n)); picked += r <= 5
                nel_b.append(int((n.narrow & n.fired).sum()))
            rows.append((b["ticker"], b["lo"], s, r))
        run.nel_b = float(np.median(nel_b))      # N1's own "median eligible a night" (over the buys' nights)
        return picked, st, float(np.median(nel)), float(np.median(nadm)), rows

    p0, st0, ne0, na0, rows0 = run(cap.narrow.to_numpy())
    reach0 = st0.get("narrow_fired", 0) + st0.get("narrow_not_fired", 0)
    w(f"live narrow: picked {p0} of 462 = {p0/462:.1%}; states {st0}; median eligible a night {ne0:.0f}; "
      f"median admitted list names a night {na0:.0f}; N1's figure (median eligible over the buys' nights) {run.nel_b:.0f}")
    assert p0 == 97 and run.nel_b == 108, (p0, run.nel_b)
    base = {(t, lo): r for t, lo, s, r in rows0}
    not_narrow = ~cap.narrow.to_numpy()

    def row(label, col):
        p, st, ne, na, rows = run(col)
        reach = st.get("narrow_fired", 0) + st.get("narrow_not_fired", 0)
        lost = sum(1 for t, lo, s, r in rows if base[(t, lo)] is not None and base[(t, lo)] <= 5 and not (r is not None and r <= 5))
        readm = float((col & not_narrow).sum() / not_narrow.sum())
        return {"nel_b": run.nel_b, "label": label, "picked": p, "pts": (p - p0) / 462 * 100, "lost": lost, "reach": reach,
                "recov": reach - reach0, "ne": ne, "na": na, "readm": readm}

    def fmt(r):
        return (f"{r['label']:<28} picked {r['picked']:>3} ({r['pts']:+5.1f} pts) | lost {r['lost']:>2} | buys reaching "
                f"{r['reach']:>3} (recov {r['recov']:+4d}) | not-narrow admitted {r['readm']:6.1%} | median a night: "
                f"eligible {r['ne']:>4.0f}, admitted {r['na']:>4.0f}; on buy nights eligible {r['nel_b']:>4.0f}")

    chosen = {}
    PRIMARY.update({"WNk1_": 12, "WFk1_": 12})
    fams = (("F", F_GRID), ("WN", WN_GRID), ("WF", WF_GRID),
            ("WNk1_", {wk: WN_GRID[wk] for wk in POSTHOC_K1_WEEKS}), ("WFk1_", {wk: WF_GRID[wk] for wk in POSTHOC_K1_WEEKS}))
    for fam, grid in fams:
        for win, xs in grid.items():
            w(f"\n## {fam}{' (POST-HOC k=1 sensitivity, not chosen from)' if 'k1' in fam else ''} window {win}{' (PRIMARY)' if PRIMARY[fam] == win else ''}")
            pas = {x: np.array([m is not None and passes(m, fam, win, x) for m in cap.m]) for x in xs}
            unsc = sum(1 for m in cap.m if m is None or m[f'{fam}{win}'] is None)
            w(f"unscored rows (count as NO): {unsc} of {len(cap)}")
            ors = {}
            for x in xs:
                a = row(f"{fam}{win} {x} alone", pas[x]); w(fmt(a))
                o = row(f"narrow OR {fam}{win} {x}", cap.narrow.to_numpy() | pas[x]); w(fmt(o)); ors[x] = o
            lift = {x: ((o["recov"] / 71) / o["readm"]) if o["readm"] > 0 else 0.0 for x, o in ors.items()}
            elig = {x: ors[x]["recov"] >= RECOV_MIN for x in xs}
            plat = []
            for i, x in enumerate(xs):
                nb = [xs[j] for j in (i - 1, i + 1) if 0 <= j < len(xs)]
                if elig[x] and all(elig[y] and abs(lift[y] - lift[x]) <= PLATEAU_TOL * lift[x] for y in nb):
                    plat.append(x)
            w("lift (recov/71 ÷ not-narrow admitted): " + ", ".join(f"{x}: {lift[x]:.2f}{'*' if x in plat else ''}" for x in xs))
            pick = max(plat, key=lambda x: (round(lift[x], 9), -xs.index(x))) if plat else None
            w(f"plateau cells: {plat or 'none'}; chosen: {pick if pick is not None else 'NO PLATEAU'}")
            chosen[(fam, win)] = pick
    w("\n## chosen cells: " + str(chosen))
    pd.to_pickle({"chosen": chosen}, os.path.join(HERE, "chosen.pkl"))


if __name__ == "__main__":
    main()
