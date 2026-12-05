#!/usr/bin/env python3
"""#790 (a) — COVERAGE-ONLY pass for the weekly reading (2026-12-05; offline, $0, research only).

SCORE-FREE BY CONSTRUCTION: this file reads ONLY the list rows of the fixed frame's capture (ticker, D) and the era-A
daily bars. It does not load Qullamaggie's buys, does not read `fired`, `narrow`, any rank or any score column. Its only
output is, per candidate weekly setting, the share of list rows the reading leaves UNSCORED. The grid and primary are
frozen from these numbers alone (rules written in prereg.md BEFORE this ran).

CANDIDATES  weeks in {12, 16, 20, 26} x swing width k in {1, 2} (k = 2 is the module default `WEEKLY_SWING_K`)
FAMILIES    WN = weekly swings ratio (`bv.weekly_readings`.ratio): SCORED when ratio is not None
            WF = weekly flat (`bv.weekly_readings`.flat): SCORED only when >= 2 swing highs AND >= 2 swing lows exist
                 (n_hi >= 2 and n_lo >= 2) — on 12-04 the dict was counted as "scored" even with < 2 pivots, which
                 made the weekly flat look 100% covered while it could never pass (`bv.flat_base_pass` needs both).
SLICE       200 sessions ending D (= the live list's `HISTORY_SESSIONS`), resampled to weekly bars (no bar after D).
BRIDGE      at slice 130 the 12-04 run printed WN unscored 72917 (12 wk, k2), 39084 (16 wk, k2), 11749 (12 wk, k1),
            2163 (16 wk, k1); this file must reproduce those at slice 200 (the window reads only the last weeks).
ERA         era A only (`apollo_data/cb702_pre_v2/daily_closes_all.csv.gz`, every row asserted < 2025). The sealed
            2025-26 data and `apollo_data/cb702/` are NOT opened.

RUN   python3 scripts/probes/_790_weekly_widestop_1205/coverage.py   (writes coverage.out.txt beside it)
"""
import gzip, os, sys
from datetime import date
from multiprocessing import get_context

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO)
from agents.market_intelligence import breakout_v1 as bv  # noqa: E402

CAPTURE = os.path.join(REPO, "scripts/probes/_scoreboard_s2_1129/fit_nights_capture.parquet")
BARS_A = "/Users/alvinfung/apollo_data/cb702_pre_v2/daily_closes_all.csv.gz"
WEEKS = (12, 16, 20, 26)
KS = (1, 2)
SLICE = 200
UNSCORED_MAX = 0.10
BRIDGE_1204 = {("WN", 12, 2): 72917, ("WN", 16, 2): 39084, ("WN", 12, 1): 11749, ("WN", 16, 1): 2163}

_B = {}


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


def weekly_coverage(ds, o, h, l, c, D):
    a = max(0, D - SLICE + 1)
    out = {}
    for wk in WEEKS:
        for k in KS:
            r = bv.weekly_readings(ds[a:], o[a:], h[a:], l[a:], c[a:], D - a, wk, k=k)
            f = r["flat"]
            out[("WN", wk, k)] = r["ratio"] is not None
            out[("WF", wk, k)] = bool(f and f["n_hi"] >= 2 and f["n_lo"] >= 2)
    return out


def _work(items):
    out = []
    for tk, rows in items:
        if tk not in _B:
            out.extend((idx, None) for idx, _ in rows)
            continue
        ds, o, h, l, c = _B[tk]
        pos = {d: i for i, d in enumerate(ds)}
        for idx, D_iso in rows:
            D = pos.get(D_iso)
            out.append((idx, None if D is None else weekly_coverage(ds, o, h, l, c, D)))
    return out


def main():
    cap = pd.read_parquet(CAPTURE, columns=["ticker", "D", "E"])
    assert (cap.E <= "2020-12-31").all() and len(cap) == 100033
    global _B
    _B = load_bars(cap.ticker.unique())
    by_t = {}
    for idx, tk, D in zip(cap.index, cap.ticker, cap.D):
        by_t.setdefault(tk, []).append((idx, date.fromisoformat(D)))
    items = list(by_t.items())
    with get_context("fork").Pool(8) as pool:
        res = [r for part in pool.map(_work, [items[i::8] for i in range(8)]) for r in part]
    M = dict(res)
    n = len(cap)
    lines = ["# #790 weekly reading — COVERAGE ONLY (no buy, rank, fire or score read); slice 200 sessions; era A",
             f"list rows {n}; rows with no era-A bar at D: {sum(1 for v in M.values() if v is None)}",
             "", f"{'family':<7}{'weeks':>6}{'k':>3}{'unscored':>10}{'share':>9}  kept (< 10%)"]
    cov = {}
    for fam in ("WN", "WF"):
        for wk in WEEKS:
            for k in KS:
                uns = sum(1 for v in M.values() if v is None or not v[(fam, wk, k)])
                cov[(fam, wk, k)] = uns
                lines.append(f"{fam:<7}{wk:>6}{k:>3}{uns:>10}{uns / n:>9.2%}  {'KEPT' if uns / n < UNSCORED_MAX else 'dropped'}")
    lines.append("")
    for key, want in BRIDGE_1204.items():
        lines.append(f"bridge vs 12-04 {key}: {cov[key]} (12-04 printed {want}) {'OK' if cov[key] == want else 'MISMATCH'}")
    txt = "\n".join(lines)
    print(txt)
    open(os.path.join(HERE, "coverage.out.txt"), "w").write(txt + "\n")
    assert all(cov[k] == v for k, v in BRIDGE_1204.items()), "coverage does not reproduce the 12-04 unscored counts"


if __name__ == "__main__":
    main()
