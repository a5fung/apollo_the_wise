#!/usr/bin/env python3
"""#790 — the chosen cells of score.py read on Qullamaggie's 269 dated buys (the scorecard fixture, the 11-25 narrow
row's columns), on VOR (his "a wide flat range", a negative) and on BB 12-01 (his "clean flat base"). Run AFTER score.py
chose its cells; BB and VOR never chose anything. $0, offline; reads only tests/fixtures/qm_breakout_scorecard/.

RUN   python3 scripts/probes/_790_flat_base_1204/fixtures.py   (writes fixtures.out.txt beside it)
"""
import csv, gzip, os, sys
from collections import defaultdict
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO)
from agents.market_intelligence import breakout_v1 as bv  # noqa: E402
from agents.market_intelligence import consolidation_breakout as cb  # noqa: E402

FX = os.path.join(REPO, "tests/fixtures/qm_breakout_scorecard")
OUT = open(os.path.join(HERE, "fixtures.out.txt"), "w")
# (label, test) — the cells score.py chose (F) plus the weekly references (the frozen k=2 had NO plateau; k=1 post-hoc)
CELLS = [
    ("F40 2.5 (chosen, primary)", lambda m: bv.flat_base_pass(m["F40"], 2.5)),
    ("F30 2.5 (chosen)", lambda m: bv.flat_base_pass(m["F30"], 2.5)),
    ("WN12 k2 0.6 (no plateau; ref)", lambda m: m["WN12"] is not None and m["WN12"] <= 0.6),
    ("WF12 k2 2.0 (no plateau; ref)", lambda m: bv.flat_base_pass(m["WF12"], 2.0)),
    ("WN12 k1 0.6 (post-hoc chosen)", lambda m: m["WNk1"] is not None and m["WNk1"] <= 0.6),
    ("WF12 k1 2.0 (post-hoc chosen)", lambda m: bv.flat_base_pass(m["WFk1"], 2.0)),
]


def w(s=""):
    print(s); OUT.write(s + "\n")


def measures(ds, o, h, l, c, D):
    a = max(0, D - 130 + 1)
    r2 = bv.weekly_readings(ds[a:], o[a:], h[a:], l[a:], c[a:], D - a, 12)
    r1 = bv.weekly_readings(ds[a:], o[a:], h[a:], l[a:], c[a:], D - a, 12, k=1)
    return {"F40": bv.flat_base_measure(h, l, c, D, 40), "F30": bv.flat_base_measure(h, l, c, D, 30),
            "WN12": r2["ratio"], "WF12": r2["flat"], "WNk1": r1["ratio"], "WFk1": r1["flat"]}


def psv(name):
    rows = [ln.strip().split("|") for ln in open(os.path.join(FX, name)) if ln[:2] == "20"]
    return [date.fromisoformat(r[0]) for r in rows], *(np.array([float(r[k]) for r in rows]) for k in (1, 2, 3, 4))


def main():
    buys = list(csv.DictReader(open(os.path.join(FX, "buys.tsv")), delimiter="\t"))
    by = defaultdict(list)
    with gzip.open(os.path.join(FX, "bars.psv.gz"), "rt") as f:
        for r in csv.DictReader(f, delimiter="|"):
            by[r["eid"]].append(r)
    rows = []
    for r in buys:
        rr = sorted(by[r["eid"]], key=lambda x: x["date"])
        ds = [date.fromisoformat(x["date"]) for x in rr]
        o, h, l, c, v = (np.array([float(x[k]) for x in rr]) for k in "ohlcv")
        D = ds.index(date.fromisoformat(r["D"]))
        g = bv.v1_gates(cb.daily_bars_from_arrays(ds, o, h, l, c, v), D, rs_best=float(r["rs_best"]),
                        raw_close=float(r["raw_close_D"]))
        rows.append((r, g, measures(ds, o, h, l, c, D)))
    nar = [g["narrow"]["pass"] for _r, g, _m in rows]
    listed = [bool(g["ok"]) for _r, g, _m in rows]
    big = [r["big_winner"] == "1" for r, _g, _m in rows]
    w("# #790 the chosen cells on Qullamaggie's 269 dated buys (scorecard fixture), VOR and BB")
    w(f"live narrow: {sum(nar)} of 269 | listed {sum(a and b for a, b in zip(nar, listed))} of {sum(listed)} | "
      f"big winners {sum(a and b for a, b in zip(nar, big))} of {sum(big)}")
    assert sum(nar) == 203 and sum(listed) == 218 and sum(a and b for a, b in zip(nar, big)) == 22
    lost4 = [(r["sym"], r["E"]) for (r, g, m), b in zip(rows, big) if b and not g["narrow"]["pass"]]
    for label, t in CELLS:
        p = [t(m) for _r, _g, m in rows]
        o = [a or b for a, b in zip(nar, p)]
        back = [k for k, (rr, g, m) in zip(lost4, [x for x, b in zip(rows, big) if b and not x[1]["narrow"]["pass"]]) if t(m)]
        w(f"{label:<31} alone {sum(p):>3} of 269, listed {sum(a and b for a, b in zip(p, listed)):>3} of {sum(listed)}, "
          f"big {sum(a and b for a, b in zip(p, big)):>2} of 26 | narrow OR it: {sum(o):>3} of 269, listed "
          f"{sum(a and b for a, b in zip(o, listed)):>3} of {sum(listed)}, big {sum(a and b for a, b in zip(o, big)):>2} of 26 "
          f"| of the 4 lost big winners back: {back or 'none'}")
    for name, nights in (("vor_bars_2026-11-24.psv", ("2026-11-13", "2026-11-20", "2026-11-23", "2026-11-24")),
                         ("bb_bars_2026-12-01.psv", ("2026-11-24", "2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01"))):
        ds, o, h, l, c = psv(name)
        for n in nights:
            D = ds.index(date.fromisoformat(n))
            m = measures(ds, o, h, l, c, D)
            f40 = m["F40"]
            w(f"{name[:3].upper()} {n}: narrow ratio {bv.swings_shrink_ratio(h, l, D):.3f}; F40 highs {f40['n_hi']} "
              f"band {f40['hi_band'] if f40['hi_band'] is None else round(f40['hi_band'], 2)}, lows {f40['n_lo']} band "
              f"{f40['lo_band'] if f40['lo_band'] is None else round(f40['lo_band'], 2)} | "
              + ", ".join(f"{lab.split(' (')[0]} {'YES' if t(m) else 'no'}" for lab, t in CELLS))


if __name__ == "__main__":
    main()
