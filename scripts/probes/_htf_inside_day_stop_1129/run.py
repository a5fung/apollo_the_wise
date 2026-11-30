#!/usr/bin/env python3
"""HTF inside-day entry, STOP layer only: Leif Soreide's dead-volume inside-day buy (the frozen Arm-S fill of
scripts/probes/_htf_inside_day_1129/run.py, imported, not edited) settled under four stops, against our flag-high
buy (Arm B) on the same detector candidates.

Frozen rules: docs/analysis/htf_inside_day_his_stop_prereg_2026-11-29.md. Read-only, $0, nothing in agents/ changes.
No re-scan: the candidates are the previous study's out/scan.pkl, read-only. Nothing in out/ is written.

Stages:
  --stage structure       OUTCOME-FREE. Rebuilds Arm B and Arm S entries and checks ticker / entry date / fill / stop
                          against the previous study's per-trade files (R columns are never read). Prints counts.
  --stage read --era fit|confirm [--fit-verdict-sha <sha>]
                          keeps only the asked era's entries BEFORE anything is settled, settles each stop arm with
                          the previous probe's settle(), writes out_stop/trades_<era>.csv, prints the tables.
                          The confirm era refuses to run without the sha of the committed fit verdict.

Usage:
  python scripts/probes/_htf_inside_day_stop_1129/run.py --data-dir <dir> --stage structure
  python scripts/probes/_htf_inside_day_stop_1129/run.py --data-dir <dir> --stage read --era fit
"""
from __future__ import annotations

import argparse
import bisect
import csv
import importlib.util
import pathlib
import pickle
import random
import statistics
import subprocess
import sys
import time
from collections import Counter, defaultdict

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

_spec = importlib.util.spec_from_file_location("prev_inside", REPO / "scripts/probes/_htf_inside_day_1129/run.py")
prev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(prev)
m610 = prev.m610

# ── frozen constants (prereg) ────────────────────────────────────────────────
RECENT_N = 5                  # S5: lowest low of the 5 sessions ending on the inside day
S5_FLOOR, S5_FIXED = 0.03, 0.05   # narrower than 3% below the fill -> fill x 0.95
MAX_STOP = 0.08               # wider than 8% below the fill -> fill x 0.92
PIN_RANGE, PIN_DAYS = 0.01, 5  # buyout-pinned: >= 5 flag sessions with (high - low) / close < 1%
ARMS = ("S0", "S5", "S5b", "SF")
JUDGED = ("S5", "S5b", "SF")
WIN_R, WIN_N, WIN_PCT_GAP = 0.25, 30, 0.01
BOOT_N, BOOT_SEED = 10_000, 1129
HAND_SEED = 1129
EPS = 1e-9


def pinned(tb, pivot_date, last_idx):
    """>= 5 sessions among pivot+1 .. last_idx (the arm's own signal / parent day - nothing later) whose
    (high - low) / close is under 1%. Any five, not necessarily consecutive."""
    p = bisect.bisect_left(tb["dates"], pivot_date)
    k = 0
    for x in range(p + 1, last_idx + 1):
        c = float(tb["c"][x])
        if c > 0 and (float(tb["h"][x]) - float(tb["l"][x])) / c < PIN_RANGE:
            k += 1
    return k >= PIN_DAYS


def stop_variants(t, tb, rowmap):
    """The four stops for one frozen Arm-S fill. Returns {arm: (stop, kind)}."""
    e = t["entry"]
    i = bisect.bisect_left(tb["dates"], t["signal_date"])
    assert tb["dates"][i] == t["signal_date"]
    out = {"S0": (t["stop"], "inside_low_capped" if t["capped"] else "inside_low")}
    low5 = min(float(x) for x in tb["l"][max(0, i - RECENT_N + 1): i + 1])
    w = (e - low5) / e
    if w < S5_FLOOR - EPS:
        out["S5"] = (e * (1 - S5_FIXED), "floor_5pct")
    elif w > MAX_STOP + EPS:
        out["S5"] = (e * (1 - MAX_STOP), "cap_8pct")
    else:
        out["S5"] = (low5, "low_5_sessions")
    out["S5b"] = (e * (1 - S5_FIXED), "fixed_5pct")
    row = rowmap[i]
    assert row["pivot_high_date"] == t["flag_pivot_date"]
    flag_low = min(float(row["base_low"]), float(tb["l"][i]))      # lows of pivot+1 .. the inside day
    if (e - flag_low) / e > MAX_STOP + EPS:
        out["SF"] = (e * (1 - MAX_STOP), "cap_8pct")
    else:
        out["SF"] = (flag_low, "flag_low")
    return {a: (round(s, 4), k) for a, (s, k) in out.items()}, i


def build(scan, bars, era):
    """Entries per arm, era-filtered BEFORE any settle. era=None keeps all (structure stage only)."""
    arms = defaultdict(list)
    for res in scan["results"]:
        tb = bars[res["ticker"]]
        b, _ = prev.arm_b_trades(res, tb, prev.POP_STAGES)
        s, _ = prev.arm_s_trades(res, tb)
        if era is not None:
            b = [t for t in b if prev.era_of(t["entry_date"]) == era]
            s = [t for t in s if prev.era_of(t["entry_date"]) == era]
        if not b and not s:
            continue
        rowmap = {r["idx"]: r for r in res["rows"] if r["stage"] in prev.POP_STAGES}
        for t in b:
            pi = bisect.bisect_left(tb["dates"], t["signal_date"])
            arms["B"].append(dict(t, arm="B", pinned=pinned(tb, t["flag_pivot_date"], pi), stop_kind_arm=t["stop_kind"]))
        for t in s:
            var, i = stop_variants(t, tb, rowmap)
            pin = pinned(tb, t["flag_pivot_date"], i)
            for a in ARMS:
                arms[a].append(dict(t, arm=a, stop=var[a][0], stop_kind_arm=var[a][1], pinned=pin))
    return arms


def stage_structure(dd, out_dir):
    with (dd / "out" / "scan.pkl").open("rb") as fh:
        scan = pickle.load(fh)
    bars = m610.load_bars(dd / "daily_closes_all.csv.gz")
    arms = build(scan, bars, None)
    old = defaultdict(dict)
    for era in ("fit", "confirm"):
        with (dd / "out" / f"trades_{era}.csv").open() as fh:
            for r in csv.DictReader(fh):
                if r["arm"] in ("B", "S"):     # structure columns only; no R column is read
                    old[r["arm"]][(r["ticker"], r["entry_date"])] = (float(r["entry"]), float(r["stop"]))
    for mine, theirs in (("B", "B"), ("S0", "S")):
        new = {(t["ticker"], str(t["entry_date"])): (t["entry"], t["stop"]) for t in arms[mine]}
        miss = [k for k in old[theirs] if k not in new]
        diff = [k for k, v in old[theirs].items() if k in new and
                (abs(new[k][0] - v[0]) > 1e-4 or abs(new[k][1] - v[1]) > 1e-4)]
        print(f"{mine}: {len(new)} entries rebuilt (all eras, before the 12-forward-session rule); previous study's "
              f"settled trades {len(old[theirs])}; missing here {len(miss)}; fill/stop differing {len(diff)}")
    print("entries by era (structure):", {a: dict(Counter(prev.era_of(t["entry_date"]) for t in arms[a])) for a in ("B", "S0")})
    print("pinned flags (structure):", {a: sum(1 for t in arms[a] if t["pinned"]) for a in ("B", "S0")})


# ── stats ────────────────────────────────────────────────────────────────────

def row_stats(ts, key):
    n = len(ts)
    if n == 0:
        return None
    rr = [t[key] for t in ts]
    pct = [t[key] * t["width"] for t in ts]
    rest = sorted(rr, reverse=True)[5:]
    return dict(n=n, mean=statistics.fmean(rr), pct=statistics.fmean(pct), median=statistics.median(rr),
                win=sum(1 for x in rr if x > 0) / n, sameday=sum(1 for t in ts if t["e2_status"] == "entry_day_stop") / n,
                ge3=sum(1 for x in rr if x >= 3) / n, ge5=sum(1 for x in rr if x >= 5) / n,
                n3=sum(1 for x in rr if x >= 3), n5=sum(1 for x in rr if x >= 5),
                ex5=(statistics.fmean(rest) if rest else None), best=max(rr), sum=sum(rr),
                width=statistics.median(t["width"] for t in ts))


HDR = ("| arm | exit | n | mean R | mean % | median R | win (R>0) | same-day stop | >=3R | >=5R | mean R without top 5 | best | median stop width |\n"
       "|---|---|---|---|---|---|---|---|---|---|---|---|---|")


def fmt(arm, ex, s):
    if s is None:
        return f"| {arm} | {ex} | n = 0 | | | | | | | | | | |"
    ex5 = "" if s["ex5"] is None else f"{s['ex5']:+.2f}"
    return (f"| {arm} | {ex} | n = {s['n']} | {s['mean']:+.2f} | {s['pct']:+.1%} | {s['median']:+.2f} | {s['win']:.0%} | "
            f"{s['sameday']:.0%} | {s['ge3']:.0%} ({s['n3']}) | {s['ge5']:.0%} ({s['n5']}) | {ex5} | {s['best']:+.1f} | {s['width']:.1%} |")


def boot_gap(a, b, rng):
    gaps = sorted(statistics.fmean(rng.choices(a, k=len(a))) - statistics.fmean(rng.choices(b, k=len(b)))
                  for _ in range(BOOT_N))
    return gaps[int(0.025 * BOOT_N)], gaps[int(0.975 * BOOT_N)]


def stage_read(dd, out_dir, era, fit_sha):
    t0 = time.time()
    if era == "confirm":
        if not fit_sha or subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{fit_sha}^{{commit}}"]).returncode:
            raise SystemExit("the confirm era needs --fit-verdict-sha <the committed fit verdict>")
    with (dd / "out" / "scan.pkl").open("rb") as fh:
        scan = pickle.load(fh)
    bars = m610.load_bars(dd / "daily_closes_all.csv.gz")
    built = build(scan, bars, era)
    arms, unsettled = defaultdict(list), Counter()
    cache = {}
    for a in ("B",) + ARMS:
        for t in built[a]:
            tk = t["ticker"]
            if tk not in cache:
                tb = bars[tk]
                cache[tk] = prev.db_rows_to_bars(m610._row_dicts(tb, 0, len(tb["dates"])))
            st = prev.settle(t, cache[tk])
            if st is None:
                unsettled[a] += 1
                continue
            t.update(st, era=era)
            arms[a].append(t)
        arms[a].sort(key=lambda t: (t["entry_date"], t["ticker"]))

    cols = ["arm", "era", "ticker", "flag_pivot_date", "signal_date", "entry_date", "entry", "stop", "width",
            "stop_kind_arm", "pinned", "depth", "gap_fill", "double_inside", "inside_high", "inside_low",
            "e1_outcome", "e1_r", "e2_r", "e2_status", "e2_exit_date", "e2raw_r", "e2raw_status"]
    fn = out_dir / f"trades_{era}.csv"
    with fn.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for a in ("B",) + ARMS:
            for t in arms[a]:
                w.writerow({k: (round(v, 5) if isinstance(v, float) else v) for k, v in t.items()})

    print(f"===== ERA: {era} (last bar {scan['last_bar']}) =====")
    print("not settled (under 12 forward sessions):", dict(unsettled))
    s0 = row_stats(arms["S0"], "e2_r")
    b0 = row_stats(arms["B"], "e2_r")
    print(f"REPRODUCTION (all flags, pinned names kept): S0 n = {s0['n']} mean {s0['mean']:+.4f} same-day {s0['sameday']:.0%} | "
          f"B n = {b0['n']} mean {b0['mean']:+.4f}   [previous study: fit S 63 / -0.28 / 38%, B 55 / -0.03; "
          f"confirm S 47 / -0.09, B 68 / -0.06]")

    for label, keep in (("JUDGED SET: buyout-pinned flags excluded", lambda t: not t["pinned"]),
                        ("NOT JUDGED: all flags, pinned kept", lambda t: True),
                        ("NOT JUDGED: the pinned flags alone", lambda t: t["pinned"])):
        print(f"\n## {label}\n{HDR}")
        for ex, key in (("E2", "e2_r"), ("E1", "e1_r"), ("E2 as shipped (no entry-day rule)", "e2raw_r")):
            for a in ("B",) + ARMS:
                print(fmt(a, ex, row_stats([t for t in arms[a] if keep(t)], key)))

    print("\n## how each stop was set (judged set)")
    for a in ("B",) + ARMS:
        ts = [t for t in arms[a] if not t["pinned"]]
        ws = sorted(t["width"] for t in ts)
        if ws:
            print(f"{a}: n = {len(ts)} | {dict(Counter(t['stop_kind_arm'] for t in ts))} | width p10 {ws[int(.1*len(ws))]:.1%} "
                  f"median {statistics.median(ws):.1%} p90 {ws[int(.9*len(ws))]:.1%} | E2 status {dict(Counter(t['e2_status'] for t in ts))}")

    print("\n## VERDICT INPUTS (E2, judged set)")
    rng = random.Random(BOOT_SEED)
    jb = [t for t in arms["B"] if not t["pinned"]]
    sb = row_stats(jb, "e2_r")
    winners = []
    for a in JUDGED:
        ja = [t for t in arms[a] if not t["pinned"]]
        sa = row_stats(ja, "e2_r")
        if sa is None or sb is None:
            print(f"{a}: no read")
            continue
        gap = sa["pct"] - sb["pct"]
        ci = boot_gap([t["e2_r"] * t["width"] for t in ja], [t["e2_r"] * t["width"] for t in jb], rng)
        if era == "fit":
            win = sa["mean"] >= WIN_R and sa["n"] >= WIN_N and gap >= WIN_PCT_GAP
            if win:
                winners.append((sa["mean"], a))
            print(f"{a}: mean R {sa['mean']:+.3f} (>= +0.25 {sa['mean'] >= WIN_R}) | n = {sa['n']} (>= 30 {sa['n'] >= WIN_N}) | "
                  f"mean % {sa['pct']:+.2%} vs B {sb['pct']:+.2%} -> gap {gap:+.2%} (>= +1pp {gap >= WIN_PCT_GAP}; bootstrap 95% "
                  f"{ci[0]:+.2%}..{ci[1]:+.2%}, not part of the bar) -> FIT {'WIN' if win else 'NULL'}")
        else:
            print(f"{a}: confirm mean R {sa['mean']:+.3f} (> 0 {sa['mean'] > 0}) | n = {sa['n']} | mean % {sa['pct']:+.2%} vs B "
                  f"{sb['pct']:+.2%} -> gap {gap:+.2%} (ahead {gap > 0}; bootstrap 95% {ci[0]:+.2%}..{ci[1]:+.2%}) -> "
                  f"HOLDS needs a fit WIN, mean R > 0 and ahead of B in %")

    if era == "fit":
        arm = max(winners)[1] if winners else "S5"
        pool = [t for t in arms[arm] if not t["pinned"]]
        order = random.Random(HAND_SEED).sample(pool, len(pool))
        pick = order[:3]
        live = lambda t: t["e2_status"] not in ("entry_day_stop", "closed_hard_stop")
        if pick and not any(live(t) for t in pick):
            nxt = next((t for t in order[3:] if live(t)), None)
            if nxt is not None:
                pick[-1] = nxt
        print(f"\n## HAND-CHECK: arm {arm}, fit era, judged set, seed {HAND_SEED} - raw bars")
        for t in pick:
            tb = bars[t["ticker"]]
            i = bisect.bisect_left(tb["dates"], t["signal_date"])
            j = bisect.bisect_left(tb["dates"], t["entry_date"])
            x = bisect.bisect_left(tb["dates"], type(t["entry_date"]).fromisoformat(str(t["e2_exit_date"])))
            print(f"\n{t['ticker']} pivot {t['flag_pivot_date']} inside {t['signal_date']} entry {t['entry_date']} fill {t['entry']} "
                  f"stop {t['stop']} ({t['stop_kind_arm']}) width {t['width']:.2%} | E1 {t['e1_outcome']} {t['e1_r']} | "
                  f"E2 {t['e2_status']} {t['e2_r']} exit {t['e2_exit_date']} | S0 stop would be {t['inside_low']}")
            for k in range(max(0, i - 30), min(len(tb["dates"]), max(x, j + 5) + 1)):
                print(f"  {tb['dates'][k]} o {tb['o'][k]:.4f} h {tb['h'][k]:.4f} l {tb['l'][k]:.4f} c {tb['c'][k]:.4f} v {int(tb['v'][k])}")
    print(f"\nper-trade CSV {fn}; {time.time()-t0:.0f}s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--stage", required=True, choices=("structure", "read"))
    ap.add_argument("--era", choices=("fit", "confirm"))
    ap.add_argument("--fit-verdict-sha")
    args = ap.parse_args()
    dd = pathlib.Path(args.data_dir)
    out_dir = dd / "out_stop"
    out_dir.mkdir(exist_ok=True)
    if args.stage == "structure":
        stage_structure(dd, out_dir)
    else:
        if not args.era:
            raise SystemExit("--stage read needs --era fit|confirm")
        stage_read(dd, out_dir, args.era, args.fit_verdict_sha)


if __name__ == "__main__":
    main()
