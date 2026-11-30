#!/usr/bin/env python3
"""HTF entry test: Leif Soreide's inside-day entry (Arm S) and his depth hybrid (Arm H) against our shipped
flag-high breakout entry (Arm B), on the SAME candidate population — every (ticker, day) our shipped detector
reads TIGHTENING/COILED, replayed by the #610 chain (`scripts/probes/_610_htf_replay.py`, imported, not edited).

Frozen rules: docs/analysis/htf_inside_day_entry_prereg_2026-11-29.md. Read-only, $0, nothing in agents/ changes.

Two stages so the confirm era cannot be read early:
  --stage scan            the 610 detector replay over all bars -> out/scan.pkl. OUTCOME-FREE: every settle /
                          management field the 610 worker computes is dropped before the pickle is written; prints
                          row counts by stage only.
  --stage read --era fit|confirm
                          builds the three arms' trades from scan.pkl + raw bars, KEEPS ONLY entries dated in the
                          asked era BEFORE anything is settled, settles them, writes out/trades_<era>.csv and prints
                          the tables. The fit run never computes a confirm-era outcome.

Usage:
  python scripts/probes/_htf_inside_day_1129/run.py --data-dir <dir> --stage scan [--workers 8]
  python scripts/probes/_htf_inside_day_1129/run.py --data-dir <dir> --stage read --era fit
"""
from __future__ import annotations

import argparse
import bisect
import csv
import importlib.util
import math
import multiprocessing as mp
import pathlib
import pickle
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import date

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

_spec = importlib.util.spec_from_file_location("m610", REPO / "scripts/probes/_610_htf_replay.py")
m610 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m610)
fd = m610.fd
db_rows_to_bars = m610.db_rows_to_bars


class _FdForThe610Worker:
    """Crash fix after the freeze (disclosed in the doc): the 610 worker reads res["realized_r"] from the settler,
    but since #667 the settler returns {"outcome": None, "abstain_reason": ...} for an unfillable gap-over break,
    and the worker dies with KeyError. The 610 file may not be edited, so its module-level `fd` name is pointed
    at this pass-through, which hands the worker None for that one shape. Every other attribute is the shipped
    flag_detector, untouched. The worker's outcome fields are dropped before the pickle either way; this probe's
    own settle (below) calls the real function and handles the abstain itself."""

    def __getattr__(self, name):
        return getattr(fd, name)

    @staticmethod
    def _htf_settle_from_bars(*a, **k):
        res = fd._htf_settle_from_bars(*a, **k)
        return None if (res is not None and res.get("outcome") is None) else res


m610.fd = _FdForThe610Worker()

# ── frozen constants (prereg) ────────────────────────────────────────────────
FIT_START, FIT_END = date(2021, 9, 7), date(2024, 12, 31)
CONFIRM_START = date(2025, 1, 1)
POP_STAGES = ("TIGHTENING", "COILED")
S_VALID_SESSIONS = 3          # the buy-stop lives for the 3 sessions after the inside day
S_MAX_STOP = 0.08             # stop never wider than 8% below the fill
DEPTH_SPLIT = 0.15 + 1e-9     # <= 15% deep = shallow (15.0% is shallow; 1e-9 absorbs float noise)
MIN_FWD = 12                  # a trade needs 12 forward sessions (the shipped E1 window) to count, both exits
E2_HORIZON = 120              # sessions after the entry day
SHARES = 1000.0               # same share count for every arm (R does not depend on it; integer scale-out)
WIDTH_FLOOR = 0.02            # not-judged split of Arm S by stop width
BOOT_N, BOOT_SEED = 10_000, 1129

SCAN_KEEP_ROW = ("scan_date", "stage", "pivot_high_date", "pivot_high_price", "base_high", "base_low",
                 "base_age", "sma_10", "sma_20", "idx")
SCAN_KEEP_BREAK = ("ticker", "break_date", "parent_scan_date", "parent_stage", "pivot_high_date", "pivot_high",
                   "base_age", "base_high", "base_low", "sma_10", "sma_20", "entry", "limit", "stop", "stop_kind",
                   "max_loss_pct", "would_reject", "sectype")


# ── stage 1: the 610 replay, outcome fields stripped ─────────────────────────

def _scan_worker(ticker):
    r = m610.replay_ticker(ticker)
    if r is None:
        return None
    rows = [{k: row[k] for k in SCAN_KEEP_ROW} for row in r["rows"]
            if row["stage"] in ("TIGHTENING", "COILED", "TRIGGERED")]
    breaks = [{k: b[k] for k in SCAN_KEEP_BREAK} for b in r["breaks"]]
    if not rows and not breaks:
        return None
    return dict(ticker=ticker, rows=rows, breaks=breaks)


def stage_scan(dd, out_dir, workers, limit):
    t0 = time.time()
    assert fd._RUNUP_MIN_RATIO == 1.90 and fd._HTF_MIN_ADR_PCT == 0.04 and fd._HTF_MIN_ADV_SHARES == 500_000 \
        and fd._FLAG_DEPTH_MIN == 0.75 and fd._HTF_MAX_LOSS_PCT == 0.08, "constants are not the shipped values"
    bars = m610.load_bars(dd / "daily_closes_all.csv.gz")
    sectype, _cands, _brk = m610.load_small(dd / "small_pulls.psv")
    tickers = sorted(bars.keys())
    if limit:
        tickers = tickers[:limit]
    m610._G.update(bars=bars, sectype=sectype)
    res = []
    ctx = mp.get_context("fork")
    with ctx.Pool(workers, initializer=m610._init_worker, initargs=(m610._G,)) as pool:
        for k, r in enumerate(pool.imap_unordered(_scan_worker, tickers, chunksize=25)):
            if r is not None:
                res.append(r)
            if (k + 1) % 2000 == 0:
                print(f"  ... {k+1:,}/{len(tickers):,} tickers ({time.time()-t0:.0f}s)", flush=True)
    res.sort(key=lambda r: r["ticker"])
    last = max(tb["dates"][-1] for tb in bars.values())
    with (out_dir / ("scan.pkl" if not limit else f"scan_limit{limit}.pkl")).open("wb") as fh:
        pickle.dump(dict(results=res, last_bar=last, n_tickers=len(tickers)), fh)
    stages = Counter(row["stage"] for r in res for row in r["rows"])
    print(f"scan done: {len(res):,} tickers with TIGHTENING/COILED/TRIGGERED rows; rows by stage {dict(stages)}; "
          f"last bar {last}; {time.time()-t0:.0f}s  (structure only - no outcome was kept)")


# ── stage 2: trades ──────────────────────────────────────────────────────────

def era_of(d):
    if FIT_START <= d <= FIT_END:
        return "fit"
    if d >= CONFIRM_START:
        return "confirm"
    return None


def depth_of(row_or_break):
    ph = row_or_break.get("pivot_high_price", row_or_break.get("pivot_high"))
    bl = row_or_break.get("base_low")
    if not ph or bl is None or ph <= 0:
        return None
    return 1.0 - float(bl) / float(ph)


def arm_b_trades(res, tb, stages):
    """First break per flag (ticker + pivot date) among breaks whose parent stage is in `stages`; a trade only
    if that first break is takeable (would_reject is None) and fillable (break-day low <= entry, the shipped
    #667 rule). Returns (trades, counters)."""
    cnt = Counter()
    seen, out = set(), []
    for b in sorted((b for b in res["breaks"] if b["parent_stage"] in stages), key=lambda b: b["break_date"]):
        key = b["pivot_high_date"]
        if key in seen:
            continue
        seen.add(key)
        cnt["first_breaks"] += 1
        if b["would_reject"] is not None:
            cnt[f"reject:{b['would_reject']}"] += 1
            continue
        j = bisect.bisect_left(tb["dates"], b["break_date"])
        if float(tb["l"][j]) > float(b["entry"]):
            cnt["unfillable_gap_over"] += 1
            continue
        out.append(dict(ticker=res["ticker"], flag_pivot_date=key, signal_date=b["parent_scan_date"],
                        entry_date=b["break_date"], entry_idx=j, entry=float(b["entry"]), stop=float(b["stop"]),
                        capped=False, depth=depth_of(b), stage=b["parent_stage"], double_inside=None,
                        gap_fill=None, stop_kind=b["stop_kind"]))
    return out, cnt


def inside_day_signal(tb, i, row):
    """The frozen Arm-S signal test on session i with its own detector row. Returns dict or None."""
    if row["stage"] not in POP_STAGES or i < 2:
        return None
    h, l, c, v, dates = tb["h"], tb["l"], tb["c"], tb["v"], tb["dates"]
    if not (h[i] <= h[i - 1] and l[i] >= l[i - 1]):
        return None
    if not row["base_high"] or float(c[i]) > float(row["base_high"]):
        return None
    p = bisect.bisect_left(dates, row["pivot_high_date"])
    if p >= len(dates) or dates[p] != row["pivot_high_date"] or p >= i:
        return None
    flag_v = [float(x) for x in v[p + 1: i + 1]]            # the flag's sessions: pivot+1 .. today
    vi = float(v[i])
    if not vi > 0 or len(flag_v) < 2:
        return None
    if not vi < statistics.median(flag_v):
        return None
    if sum(1 for x in flag_v if x < vi) > 1:                # lowest or second-lowest (ties count for it)
        return None
    return dict(sig_idx=i, high=float(h[i]), low=float(l[i]), key=row["pivot_high_date"], depth=depth_of(row),
                stage=row["stage"], double_inside=bool(h[i - 1] <= h[i - 2] and l[i - 1] >= l[i - 2]))


def arm_s_trades(res, tb, deep_only=False):
    """One pending buy-stop per ticker; newest qualifying inside day replaces it; first fill per flag."""
    rowmap = {r["idx"]: r for r in res["rows"] if r["stage"] in POP_STAGES}
    if not rowmap:
        return [], Counter()
    n = len(tb["dates"])
    idxs = sorted({j for i in rowmap for j in range(i, min(n, i + S_VALID_SESSIONS + 1))})
    cnt = Counter()
    pending, filled, out = None, set(), []
    for j in idxs:
        if pending is not None:
            if j > pending["sig_idx"] + S_VALID_SESSIONS:
                cnt["expired"] += 1
                pending = None
            elif float(tb["h"][j]) > pending["high"]:
                o = float(tb["o"][j])
                gap = (not math.isnan(o)) and o > pending["high"]
                entry = o if gap else pending["high"]
                stop = pending["low"]
                capped = (entry - stop) / entry > S_MAX_STOP
                if capped:
                    stop = entry * (1 - S_MAX_STOP)
                out.append(dict(ticker=res["ticker"], flag_pivot_date=pending["key"],
                                signal_date=tb["dates"][pending["sig_idx"]], entry_date=tb["dates"][j],
                                entry_idx=j, entry=round(entry, 4), stop=round(stop, 4), capped=capped,
                                depth=pending["depth"], stage=pending["stage"],
                                double_inside=pending["double_inside"], gap_fill=gap, stop_kind="inside_low",
                                inside_high=pending["high"], inside_low=pending["low"]))
                filled.add(pending["key"])
                pending = None
            elif float(tb["l"][j]) < pending["low"]:
                cnt["cancelled_below_inside_low"] += 1
                pending = None
        row = rowmap.get(j)
        if row is None or row["pivot_high_date"] in filled:
            continue
        sig = inside_day_signal(tb, j, row)
        if sig is None:
            continue
        if deep_only and not (sig["depth"] is not None and sig["depth"] > DEPTH_SPLIT):
            continue
        cnt["signals"] += 1
        if pending is not None:
            cnt["replaced"] += 1
        pending = sig
    return out, cnt


def arm_h_trades(b_trades, s_deep_trades):
    """Shallow flags (parent depth <= 15%) take the Arm-B trade; deeper flags take the Arm-S trade. One entry
    per flag: the earlier entry date (Arm B on a same-day tie)."""
    best = {}
    for src, trades in (("B", [t for t in b_trades if t["depth"] is not None and t["depth"] <= DEPTH_SPLIT]),
                        ("S", s_deep_trades)):
        for t in trades:
            k = (t["ticker"], t["flag_pivot_date"])
            cur = best.get(k)
            if cur is None or t["entry_date"] < cur["entry_date"]:
                best[k] = dict(t, h_route=src)
    return list(best.values())


def settle(t, bars_all):
    """E1 = the shipped +3R/-1R 12-session settle. E2 = the shipped #396 management replay, 120-session
    horizon, entry-day stop counted as -1R (both arms), still-open trades marked at the last close."""
    j, entry, stop = t["entry_idx"], t["entry"], t["stop"]
    n = len(bars_all)
    if n - 1 - j < MIN_FWD or entry - stop <= 0:
        return None
    risk = entry - stop
    e1 = fd._htf_settle_from_bars(bars_all, j, entry_price=entry, stop=stop)
    if not e1 or e1.get("outcome") is None:
        return None
    seg = bars_all[: j + E2_HORIZON + 1]
    mg = fd._htf_management_replay(seg, j, entry_price=entry, initial_stop=stop, shares=SHARES)
    realized = (mg["realized_r"] or 0.0)
    exit_date = next((e["date"] for e in mg["events"] if e["type"] in ("trail_exit", "hard_stop_exit")), None)
    if mg["status"] == "open":
        raw_r = realized + (mg["remaining_shares"] / SHARES) * (seg[-1]["c"] - entry) / risk
        raw_status = "open_at_horizon" if len(seg) - 1 - j >= E2_HORIZON else "open_at_data_end"
        exit_date = seg[-1]["date"]
    else:
        raw_r, raw_status = realized, mg["status"]
    if bars_all[j]["l"] <= stop:
        e2_r, e2_status, e2_exit = -1.0, "entry_day_stop", bars_all[j]["date"]
    else:
        e2_r, e2_status, e2_exit = raw_r, raw_status, exit_date
    return dict(e1_outcome=e1["outcome"], e1_r=e1["realized_r"], e2_r=round(e2_r, 4), e2_status=e2_status,
                e2_exit_date=e2_exit, e2raw_r=round(raw_r, 4), e2raw_status=raw_status,
                width=round(risk / entry, 5))


# ── stats ────────────────────────────────────────────────────────────────────

def stats(rr):
    n = len(rr)
    if n == 0:
        return dict(n=0)
    top5 = sorted(rr, reverse=True)[5:]
    return dict(n=n, mean=statistics.fmean(rr), median=statistics.median(rr),
                win=sum(1 for x in rr if x > 0) / n, ge3=sum(1 for x in rr if x >= 3) / n,
                ge5=sum(1 for x in rr if x >= 5) / n, sum=sum(rr),
                mean_ex_top5=(statistics.fmean(top5) if top5 else None), max=max(rr))


def fmt(label, s):
    if s["n"] == 0:
        return f"| {label} | n = 0 | | | | | | | |"
    ex = "" if s["mean_ex_top5"] is None else f"{s['mean_ex_top5']:+.2f}"
    return (f"| {label} | n = {s['n']} | {s['mean']:+.2f} | {s['median']:+.2f} | {s['win']:.0%} | {s['ge3']:.0%} | "
            f"{s['ge5']:.0%} | {s['sum']:+.1f} | {ex} | {s['max']:+.1f} |")


HDR = ("| set | n | mean R | median R | win (R>0) | >=3R | >=5R | sum R | mean R without top 5 | best |\n"
       "|---|---|---|---|---|---|---|---|---|---|")


def boot_gap(a, b, rng):
    if not a or not b:
        return None
    gaps = []
    for _ in range(BOOT_N):
        ma = statistics.fmean(rng.choices(a, k=len(a)))
        mb = statistics.fmean(rng.choices(b, k=len(b)))
        gaps.append(ma - mb)
    gaps.sort()
    return gaps[int(0.025 * BOOT_N)], gaps[int(0.975 * BOOT_N)]


def stage_read(dd, out_dir, era):
    t0 = time.time()
    with (out_dir / "scan.pkl").open("rb") as fh:
        scan = pickle.load(fh)
    bars = m610.load_bars(dd / "daily_closes_all.csv.gz")
    arms = defaultdict(list)
    counters = defaultdict(Counter)
    for res in scan["results"]:
        tb = bars[res["ticker"]]
        b, cb = arm_b_trades(res, tb, POP_STAGES)
        b3, cb3 = arm_b_trades(res, tb, m610.BREAK_PARENT_STAGES)
        s, cs = arm_s_trades(res, tb)
        sd, _ = arm_s_trades(res, tb, deep_only=True)
        h = arm_h_trades(b, sd)
        counters["B"].update(cb); counters["B3"].update(cb3); counters["S"].update(cs)
        per = {"B": b, "B3": b3, "S": s, "H": h}
        # ERA FILTER BEFORE ANY SETTLE: nothing outside the asked era gets an outcome computed.
        per = {a: [t for t in ts if era_of(t["entry_date"]) == era] for a, ts in per.items()}
        if not any(per.values()):
            continue
        bars_all = db_rows_to_bars(m610._row_dicts(tb, 0, len(tb["dates"])))
        for a, ts in per.items():
            for t in ts:
                st = settle(t, bars_all)
                if st is None:
                    counters[a]["not_settled_lt_12_fwd_or_bad_risk"] += 1
                    continue
                t.update(st, arm=a, era=era,
                         depth_bucket=("<=15%" if t["depth"] is not None and t["depth"] <= DEPTH_SPLIT else "15-25%"))
                arms[a].append(t)
    for a in arms:
        arms[a].sort(key=lambda t: (t["entry_date"], t["ticker"]))

    cols = ["arm", "era", "ticker", "flag_pivot_date", "signal_date", "entry_date", "entry", "stop", "width",
            "capped", "depth", "depth_bucket", "stage", "double_inside", "gap_fill", "stop_kind", "h_route",
            "inside_high", "inside_low", "e1_outcome", "e1_r", "e2_r", "e2_status", "e2_exit_date", "e2raw_r",
            "e2raw_status"]
    fn = out_dir / f"trades_{era}.csv"
    with fn.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for a in ("B", "S", "H", "B3"):
            for t in arms[a]:
                w.writerow({k: (round(v, 5) if isinstance(v, float) else v) for k, v in t.items()})

    print(f"\n===== ERA: {era}  (last bar {scan['last_bar']}; git HEAD detector, shipped constants) =====")
    print("pre-settle counters (all eras, structure):", {a: dict(c) for a, c in counters.items()})
    names = {"B": "Arm B (ours: flag-high break)", "S": "Arm S (inside day)", "H": "Arm H (hybrid)",
             "B3": "B3 not judged (610-identical parents incl. TRIGGERED)"}
    for ex, key in (("E2 (primary: #396 management, 120 sessions)", "e2_r"), ("E1 (+3R/-1R, 12 sessions)", "e1_r"),
                    ("E2 as shipped, no entry-day stop rule (not judged)", "e2raw_r")):
        print(f"\n## {ex}\n{HDR}")
        for a in ("B", "S", "H", "B3"):
            print(fmt(names[a], stats([t[key] for t in arms[a]])))
            if a != "B3":
                for bk in ("<=15%", "15-25%"):
                    print(fmt(f"  {a} depth {bk}", stats([t[key] for t in arms[a] if t["depth_bucket"] == bk])))
    print("\n## not judged: stop width, % return per trade, entry-day stops, E2 status")
    for a in ("B", "S", "H"):
        ts = arms[a]
        if not ts:
            continue
        ws = sorted(t["width"] for t in ts)
        pct = [t["e2_r"] * t["width"] for t in ts]
        print(f"{a}: n = {len(ts)} | stop width median {statistics.median(ws):.1%} p10 {ws[int(.1*len(ws))]:.1%} "
              f"p90 {ws[int(.9*len(ws))]:.1%} | capped at 8%: {sum(1 for t in ts if t['capped'])} | "
              f"mean % return per trade (E2) {statistics.fmean(pct):+.2%} median {statistics.median(pct):+.2%} | "
              f"E2 status {dict(Counter(t['e2_status'] for t in ts))} | gap fills {sum(1 for t in ts if t['gap_fill'])} "
              f"| double inside {sum(1 for t in ts if t['double_inside'])}")
    print(f"\n## not judged: Arm S by stop width (floor {WIDTH_FLOOR:.0%}), E2\n{HDR}")
    print(fmt("S width < 2%", stats([t["e2_r"] for t in arms["S"] if t["width"] < WIDTH_FLOOR])))
    print(fmt("S width >= 2%", stats([t["e2_r"] for t in arms["S"] if t["width"] >= WIDTH_FLOOR])))
    print("\n## anchor to the 610 doc: B3, E1, by year of entry")
    for y in sorted({t["entry_date"].year for t in arms["B3"]}):
        print(fmt(f"B3 {y}", stats([t["e1_r"] for t in arms["B3"] if t["entry_date"].year == y])))

    # ── the frozen bar
    rng = random.Random(BOOT_SEED)
    sb = stats([t["e2_r"] for t in arms["B"]])
    print("\n## VERDICT INPUTS (E2)")
    for a in ("S", "H"):
        sa = stats([t["e2_r"] for t in arms[a]])
        if sa["n"] == 0 or sb["n"] == 0:
            print(f"{a}: n = {sa['n']} vs B n = {sb['n']} - no read")
            continue
        gap = sa["mean"] - sb["mean"]
        ci = boot_gap([t["e2_r"] for t in arms[a]], [t["e2_r"] for t in arms["B"]], rng)
        if era == "fit":
            win = gap >= 0.25 and sa["mean"] > 0 and sa["n"] >= 30
            print(f"{a}: mean {sa['mean']:+.3f} vs B {sb['mean']:+.3f} -> gap {gap:+.3f} (bootstrap 95% "
                  f"{ci[0]:+.2f}..{ci[1]:+.2f}, not part of the bar) | mean>0 {sa['mean'] > 0} | n = {sa['n']} "
                  f"(>=30 {sa['n'] >= 30}) -> FIT {'WIN' if win else 'NULL'}")
        else:
            print(f"{a}: confirm mean {sa['mean']:+.3f} (>0 {sa['mean'] > 0}) vs B {sb['mean']:+.3f} -> gap {gap:+.3f} "
                  f"(bootstrap 95% {ci[0]:+.2f}..{ci[1]:+.2f}) | n = {sa['n']} -> HOLDS needs mean>0 and the fit gap's sign")

    # ── the three hand-check trades, chosen by position not outcome: first / middle / last Arm-S trade by date
    s = arms["S"]
    if s:
        print("\n## SANITY: Arm S first / middle / last by entry date - raw bars")
        for t in (s[0], s[len(s) // 2], s[-1]):
            tb = bars[t["ticker"]]
            i = bisect.bisect_left(tb["dates"], t["signal_date"])
            p = bisect.bisect_left(tb["dates"], t["flag_pivot_date"])
            x = bisect.bisect_left(tb["dates"], date.fromisoformat(str(t["e2_exit_date"])))
            print(f"\n{t['ticker']} pivot {t['flag_pivot_date']} inside {t['signal_date']} entry {t['entry_date']} "
                  f"fill {t['entry']} stop {t['stop']} width {t['width']:.2%} depth {t['depth']:.1%} | E1 {t['e1_outcome']} "
                  f"{t['e1_r']} | E2 {t['e2_status']} {t['e2_r']} exit {t['e2_exit_date']}")
            print(f"  flag volumes pivot+1..inside: {[int(v) for v in tb['v'][p + 1: i + 1]]}")
            for k in list(range(max(0, i - 2), min(len(tb['dates']), t['entry_idx'] + 6))) + ([x] if x > t['entry_idx'] + 5 else []):
                print(f"  {tb['dates'][k]} o {tb['o'][k]:.4f} h {tb['h'][k]:.4f} l {tb['l'][k]:.4f} c {tb['c'][k]:.4f} v {int(tb['v'][k])}")
    print(f"\nper-trade CSV {fn}; {time.time()-t0:.0f}s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--stage", required=True, choices=("scan", "read"))
    ap.add_argument("--era", choices=("fit", "confirm"))
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit-tickers", type=int, default=0, help="scan smoke only: first N tickers")
    args = ap.parse_args()
    dd = pathlib.Path(args.data_dir)
    out_dir = dd / "out"
    out_dir.mkdir(exist_ok=True)
    if args.stage == "scan":
        stage_scan(dd, out_dir, args.workers, args.limit_tickers)
    else:
        if not args.era:
            raise SystemExit("--stage read needs --era fit|confirm")
        stage_read(dd, out_dir, args.era)


if __name__ == "__main__":
    main()
