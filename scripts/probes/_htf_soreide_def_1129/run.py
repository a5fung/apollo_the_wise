#!/usr/bin/env python3
"""HTF candidate-definition test: Leif Soreide's high-tight-flag definition (Population L) against our shipped
detector's candidates (Population A), with the ENTRIES and EXITS held exactly as the previous study froze them
(Arms B / S / H, exits E1 / E2 - imported from scripts/probes/_htf_inside_day_1129/run.py, not edited).

Frozen rules: docs/analysis/htf_soreide_definition_prereg_2026-11-29.md. Read-only, $0, nothing in agents/ changes.

Two stages so the confirm era cannot be read early:
  --stage scan            Population L (and its two reported sensitivities) over all bars -> out_soreide/scan_l.pkl.
                          OUTCOME-FREE: only the candidate rows, the break-day order shape and gate counts are
                          kept; no settle or management function is called.
  --stage read --era fit|confirm
                          builds the three arms' trades for A (from the previous study's out/scan.pkl, read-only)
                          and for L / LL / LA, KEEPS ONLY entries dated in the asked era BEFORE anything is settled,
                          settles them, writes out_soreide/trades_<era>.csv and prints the tables.

Usage:
  python scripts/probes/_htf_soreide_def_1129/run.py --data-dir <dir> --stage scan [--workers 8]
  python scripts/probes/_htf_soreide_def_1129/run.py --data-dir <dir> --stage read --era fit
"""
from __future__ import annotations

import argparse
import bisect
import csv
import importlib.util
import multiprocessing as mp
import pathlib
import pickle
import random
import statistics
import sys
import time
from collections import Counter, defaultdict

import numpy as np

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

_spec = importlib.util.spec_from_file_location("prev", REPO / "scripts/probes/_htf_inside_day_1129/run.py")
prev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(prev)
m610, fd = prev.m610, prev.fd

# ── frozen constants (prereg) ────────────────────────────────────────────────
TOP_WINDOW = 65               # the pole top is the highest high of sessions i-65..i (40 pole + 25 flag)
FLAG_LEN_MIN, FLAG_LEN_MAX = 15, 25   # sessions from the pole top to today (3-5 weeks)
POLE_WINDOW = 40              # the pole low is the lowest low of the 40 sessions before the top
POLE_MIN_RATIO = 1.90         # +90%
BASE_HIGH_WINDOW = 20         # base high = highest CLOSE of the 20 sessions before the pole low
PULLBACK_MAX = 0.50           # no pullback inside the pole giving back more than half the gain so far
PULLBACK_GUARD = 1.25         # ... judged only once the pole is already +25% off its low
DEPTH_MAX = 0.25 + 1e-9       # flag low within 25% of the pole top
ASTS_DEPTH_MAX = 0.30 + 1e-9  # sensitivity: up to 30% when the pole is >= +300% from the base high
ASTS_POLE_RATIO = 4.0
WEDGE_HALF = 5                # rising wedge: the last 5 sessions against the 5 before them
TREND_200_LOOKBACK = 21       # 200-day average higher than 21 sessions ago
MIN_HISTORY_IDX = 200 + TREND_200_LOOKBACK - 1   # first index with both 200-day readings (220)
PLACEHOLDER_STAGE = "TIGHTENING"   # the imported arms only read rows whose stage is in prev.POP_STAGES
POPS = ("L", "LL", "LA", "LP")   # L primary (judged). Reported only: LL = low-anchored pole (looser);
                                 # LA = ASTS depth allowance; LP = L without the in-pole pullback gate
SANITY_SEED = 1129

ROW_KEYS = ("scan_date", "stage", "pivot_high_date", "pivot_high_price", "base_high", "base_low", "base_age",
            "sma_10", "sma_20", "idx", "pops", "pole_low_date", "pole_low", "pole_base_high", "pole_ratio_low",
            "pole_ratio_base", "depth_incl_today", "flag_vol_mean", "pole_vol_mean", "sma_50", "sma_150",
            "sma_200", "sma_200_21ago")

_G: dict = {}


def _sma_arr(c, n):
    """out[i] = mean(c[i-n+1..i]); nan where i < n-1."""
    out = np.full(len(c), np.nan)
    if len(c) >= n:
        cs = np.concatenate([[0.0], np.cumsum(c)])
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def l_candidate(tb, i, sma50, sma150, sma200):
    """The frozen Population-L test for session i (uses bars <= i only). Returns (row | None, first failed gate)."""
    h, l, c, v, dates = tb["h"], tb["l"], tb["c"], tb["v"], tb["dates"]
    if i < MIN_HISTORY_IDX:
        return None, "history_lt_221"
    lo = i - TOP_WINDOW
    win = h[lo: i + 1]
    P = lo + (len(win) - 1 - int(np.argmax(win[::-1])))          # latest session with the highest high
    flag_len = i - P
    if not (FLAG_LEN_MIN <= flag_len <= FLAG_LEN_MAX):
        return None, "flag_length_not_15_25"
    if P - POLE_WINDOW < 0:
        return None, "history_lt_221"
    seg = l[P - POLE_WINDOW: P]
    Lw = (P - POLE_WINDOW) + (len(seg) - 1 - int(np.argmin(seg[::-1])))   # latest session with the lowest low
    top, pole_low = float(h[P]), float(l[Lw])
    if not pole_low > 0 or top / pole_low < POLE_MIN_RATIO:
        return None, "pole_lt_90pct_from_low"
    run_max, pullback_fail = float(h[Lw]), False
    for s in range(Lw + 1, P + 1):
        if run_max >= PULLBACK_GUARD * pole_low and (run_max - float(l[s])) > PULLBACK_MAX * (run_max - pole_low):
            pullback_fail = True
            break
        run_max = max(run_max, float(h[s]))
    flag_h, flag_l = h[P + 1: i], l[P + 1: i]                    # detector convention: excludes the top AND today
    base_high, base_low = float(flag_h.max()), float(flag_l.min())
    depth_today = 1.0 - min(base_low, float(l[i])) / top
    base_ratio = None
    if Lw - BASE_HIGH_WINDOW >= 0:
        bh = float(c[Lw - BASE_HIGH_WINDOW: Lw].max())
        base_ratio = top / bh if bh > 0 else None
    else:
        bh = None
    asts_ok = base_ratio is not None and base_ratio >= ASTS_POLE_RATIO and depth_today <= ASTS_DEPTH_MAX
    if depth_today > DEPTH_MAX and not asts_ok:
        return None, "flag_deeper_than_25pct"
    flag_vol = float(np.mean(v[P + 1: i + 1]))
    pole_vol = float(np.mean(v[Lw + 1: P + 1]))
    if not flag_vol < pole_vol:
        return None, "flag_volume_not_below_pole"
    e_h, e_l = h[i - 2 * WEDGE_HALF + 1: i - WEDGE_HALF + 1], l[i - 2 * WEDGE_HALF + 1: i - WEDGE_HALF + 1]
    r_h, r_l = h[i - WEDGE_HALF + 1: i + 1], l[i - WEDGE_HALF + 1: i + 1]
    if float(r_h.max()) > float(e_h.max()) and float(r_l.min()) > float(e_l.min()):
        return None, "rising_wedge"
    s50, s150, s200, s200p = (float(sma50[i]), float(sma150[i]), float(sma200[i]),
                              float(sma200[i - TREND_200_LOOKBACK]))
    if not (s50 > s150 > s200 and s200 > s200p):
        return None, "trend_stack"
    base_ok = base_ratio is not None and base_ratio >= POLE_MIN_RATIO
    pops = set()
    if pullback_fail:
        # reported-only sensitivity LP = L with the pullback gate off; such a day is in no other population
        if not (base_ok and depth_today <= DEPTH_MAX):
            return None, "pullback_gt_50pct_in_pole"
        pops.add("LP")
    else:
        if depth_today <= DEPTH_MAX:
            pops.add("LL")
        if base_ok:
            if depth_today <= DEPTH_MAX:
                pops.update(("L", "LP"))
            pops.add("LA")
    row = dict(scan_date=dates[i], stage=PLACEHOLDER_STAGE, pivot_high_date=dates[P], pivot_high_price=top,
               base_high=base_high, base_low=base_low, base_age=flag_len - 1, sma_10=None, sma_20=None, idx=int(i),
               pops=pops, pole_low_date=dates[Lw], pole_low=pole_low, pole_base_high=bh,
               pole_ratio_low=top / pole_low, pole_ratio_base=base_ratio, depth_incl_today=depth_today,
               flag_vol_mean=flag_vol, pole_vol_mean=pole_vol, sma_50=s50, sma_150=s150, sma_200=s200,
               sma_200_21ago=s200p)
    return row, ("ok" if "L" in pops else "pullback_gt_50pct_in_pole" if pullback_fail else "base_high_pole_lt_90pct")


def _break_for(ticker, tb, row, sectype):
    """The #610 break proxy and order, mirrored line for line from _610_htf_replay.replay_ticker (no settle)."""
    i, n = row["idx"], len(tb["dates"])
    base_high = row["base_high"]
    if not (base_high and base_high > 0 and float(tb["c"][i]) <= base_high and i + 1 < n):
        return None
    j = i + 1
    if float(tb["h"][j]) <= base_high:
        return None
    adv20 = m610._adv20_before(tb, j)
    vol_j = float(tb["v"][j])
    if adv20 <= 0 or vol_j <= 0 or vol_j < adv20:
        return None
    spec, wreject = fd.prepare_htf_breakout_order(base_high=base_high, base_low=row["base_low"],
                                                  sma_10=row["sma_10"], sma_20=row["sma_20"], regime_record=None)
    return dict(ticker=ticker, break_date=tb["dates"][j], parent_scan_date=row["scan_date"],
                parent_stage=row["stage"], pivot_high_date=row["pivot_high_date"], pivot_high=row["pivot_high_price"],
                base_age=row["base_age"], base_high=base_high, base_low=row["base_low"], sma_10=row["sma_10"],
                sma_20=row["sma_20"], entry=spec["entry_price"], limit=spec["limit_price"],
                stop=spec["stop_loss_price"], stop_kind=spec["stop_kind"], max_loss_pct=spec["max_loss_pct"],
                would_reject=wreject, sectype=sectype, pops=row["pops"])


def _scan_worker(ticker):
    tb = _G["bars"][ticker]
    sectype = _G["sectype"].get(ticker)
    pre, uni = m610.ticker_masks(tb, sectype_ok=(sectype is None or sectype in m610.UNI_SECTYPES))
    cand = np.flatnonzero(pre & uni)
    if not len(cand):
        return None
    c = tb["c"]
    sma50, sma150, sma200 = _sma_arr(c, 50), _sma_arr(c, 150), _sma_arr(c, 200)
    gates = Counter()
    rows, breaks, rows_all = [], [], None
    for i in cand:
        row, why = l_candidate(tb, int(i), sma50, sma150, sma200)
        gates[why] += 1
        if row is None:
            continue
        if rows_all is None:
            rows_all = m610._row_dicts(tb, 0, len(tb["dates"]))
        row["sma_10"] = fd._sma(rows_all, row["idx"], fd._SMA10_WINDOW)     # the detector's own averages
        row["sma_20"] = fd._sma(rows_all, row["idx"], fd._SMA20_WINDOW)
        rows.append(row)
        b = _break_for(ticker, tb, row, sectype)
        if b is not None:
            breaks.append(b)
    return dict(ticker=ticker, rows=rows, breaks=breaks, gates=gates)


def _init(g):
    _G.update(g)


def stage_scan(dd, out_dir, workers, limit):
    t0 = time.time()
    bars = m610.load_bars(dd / "daily_closes_all.csv.gz")
    sectype, _c, _b = m610.load_small(dd / "small_pulls.psv")
    tickers = sorted(bars.keys())
    if limit:
        tickers = tickers[:limit]
    _G.update(bars=bars, sectype=sectype)
    res, gates = [], Counter()
    ctx = mp.get_context("fork")
    with ctx.Pool(workers, initializer=_init, initargs=(_G,)) as pool:
        for r in pool.imap_unordered(_scan_worker, tickers, chunksize=25):
            if r is None:
                continue
            gates.update(r.pop("gates"))
            if r["rows"]:
                res.append(r)
    res.sort(key=lambda r: r["ticker"])
    last = max(tb["dates"][-1] for tb in bars.values())
    with (out_dir / ("scan_l.pkl" if not limit else f"scan_l_limit{limit}.pkl")).open("wb") as fh:
        pickle.dump(dict(results=res, last_bar=last, gates=gates), fh)
    print(f"scan done ({time.time()-t0:.0f}s); last bar {last}; STRUCTURE ONLY - no outcome computed")
    print("first failed gate per pre-screened universe day (in this order; a deep flag that also fails the pullback\n"
          "gate or the base-high pole counts under the pullback gate):")
    for k in ("history_lt_221", "flag_length_not_15_25", "pole_lt_90pct_from_low", "flag_deeper_than_25pct",
              "flag_volume_not_below_pole", "rising_wedge", "trend_stack", "pullback_gt_50pct_in_pole",
              "base_high_pole_lt_90pct", "ok"):
        print(f"  {k}: {gates.get(k, 0):,}")
    for p in POPS:
        days = [(r["ticker"], row["scan_date"]) for r in res for row in r["rows"] if p in row["pops"]]
        flags = {(r["ticker"], row["pivot_high_date"]) for r in res for row in r["rows"] if p in row["pops"]}
        brk = sum(1 for r in res for b in r["breaks"] if p in b["pops"])
        era = Counter(prev.era_of(d) for _t, d in days)
        print(f"population {p}: candidate-days n = {len(days):,} (fit {era.get('fit', 0):,}, confirm "
              f"{era.get('confirm', 0):,}) | tickers n = {len({t for t, _ in days}):,} | flags n = {len(flags):,} "
              f"| break rows n = {brk:,}")


# ── stage 2 ──────────────────────────────────────────────────────────────────

def _pop_results(scan_l, p):
    out = []
    for r in scan_l["results"]:
        rows = [row for row in r["rows"] if p in row["pops"]]
        if rows:
            out.append(dict(ticker=r["ticker"], rows=rows, breaks=[b for b in r["breaks"] if p in b["pops"]]))
    return out


def _qqq_state(bars):
    tb = bars.get("QQQ")
    if tb is None:
        return None
    s50, s200 = _sma_arr(tb["c"], 50), _sma_arr(tb["c"], 200)
    return {d: (None if np.isnan(s200[k]) else bool(tb["c"][k] > s50[k] and tb["c"][k] > s200[k]))
            for k, d in enumerate(tb["dates"])}


def stage_read(dd, out_dir, era):
    t0 = time.time()
    with (dd / "out" / "scan.pkl").open("rb") as fh:          # the previous study's Population A (read-only)
        scan_a = pickle.load(fh)
    with (out_dir / "scan_l.pkl").open("rb") as fh:
        scan_l = pickle.load(fh)
    bars = m610.load_bars(dd / "daily_closes_all.csv.gz")
    qqq = _qqq_state(bars)
    all_dates = bars["SPY"]["dates"] if "SPY" in bars else bars["QQQ"]["dates"]
    l_first_possible = all_dates[MIN_HISTORY_IDX]
    pops = {"A": scan_a["results"]}
    pops.update({p: _pop_results(scan_l, p) for p in POPS})

    # candidate-day overlap (structure, all eras): A = TIGHTENING/COILED rows
    days = {p: {(r["ticker"], row["scan_date"]) for r in rs for row in r["rows"] if row["stage"] in prev.POP_STAGES}
            for p, rs in pops.items()}
    print(f"\n===== ERA: {era} (last bar {scan_l['last_bar']}) =====")
    print("## candidate-days (ticker, day), by era of the day - structure, no outcome")
    for e in ("fit", "confirm"):
        de = {p: {x for x in s if prev.era_of(x[1]) == e} for p, s in days.items()}
        print(f"{e}: A n = {len(de['A']):,} | L n = {len(de['L']):,} | in both n = {len(de['A'] & de['L']):,} | "
              f"LL n = {len(de['LL']):,} (both with A {len(de['A'] & de['LL']):,}) | LA n = {len(de['LA']):,} | "
              f"LP n = {len(de['LP']):,} | "
              f"tickers A {len({t for t, _ in de['A']})} L {len({t for t, _ in de['L']})} "
              f"both {len({t for t, _ in de['A']} & {t for t, _ in de['L']})}")

    arms = defaultdict(list)
    for p, results in pops.items():
        for res in results:
            tb = bars[res["ticker"]]
            b, _ = prev.arm_b_trades(res, tb, prev.POP_STAGES)
            s, _ = prev.arm_s_trades(res, tb)
            sd, _ = prev.arm_s_trades(res, tb, deep_only=True)
            h = prev.arm_h_trades(b, sd)
            per = {"B": b, "S": s, "H": h}
            # ERA FILTER BEFORE ANY SETTLE: nothing outside the asked era gets an outcome computed.
            per = {a: [t for t in ts if prev.era_of(t["entry_date"]) == era] for a, ts in per.items()}
            if not any(per.values()):
                continue
            bars_all = prev.db_rows_to_bars(m610._row_dicts(tb, 0, len(tb["dates"])))
            for a, ts in per.items():
                for t in ts:
                    st = prev.settle(t, bars_all)
                    if st is None:
                        continue
                    k = bisect.bisect_left(all_dates, t["entry_date"])
                    t.update(st, pop=p, arm=a, era=era,
                             qqq_above=(qqq.get(all_dates[k - 1]) if qqq and k > 0 else None))
                    arms[(p, a)].append(t)
    for k in arms:
        arms[k].sort(key=lambda t: (t["entry_date"], t["ticker"]))

    cols = ["pop", "arm", "era", "ticker", "flag_pivot_date", "signal_date", "entry_date", "entry", "stop", "width",
            "capped", "depth", "double_inside", "gap_fill", "stop_kind", "h_route", "inside_high", "inside_low",
            "qqq_above", "e1_outcome", "e1_r", "e2_r", "e2_status", "e2_exit_date", "e2raw_r", "e2raw_status"]
    fn = out_dir / f"trades_{era}.csv"
    with fn.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for k in sorted(arms):
            for t in arms[k]:
                w.writerow({kk: (round(vv, 5) if isinstance(vv, float) else vv) for kk, vv in t.items()})

    for ex, key in (("E2 (primary: #396 management, 120 sessions, entry-day stop = -1R)", "e2_r"),
                    ("E1 (+3R/-1R, 12 sessions)", "e1_r"),
                    ("E2 as shipped, no entry-day stop rule (not judged)", "e2raw_r")):
        print(f"\n## {ex}\n{prev.HDR}")
        for p in ("A", "L", "LL", "LA", "LP"):
            for a in ("B", "S", "H"):
                print(prev.fmt(f"{p} / arm {a}", prev.stats([t[key] for t in arms[(p, a)]])))
        if era == "fit":
            for a in ("B", "S", "H"):
                print(prev.fmt(f"A from {l_first_possible} (L's first possible day) / arm {a}",
                               prev.stats([t[key] for t in arms[("A", a)] if t["entry_date"] > l_first_possible])))

    print("\n## trade overlap A vs L, by (ticker, entry date), per arm")
    for a in ("B", "S", "H"):
        ka = {(t["ticker"], t["entry_date"]) for t in arms[("A", a)]}
        kl = {(t["ticker"], t["entry_date"]) for t in arms[("L", a)]}
        ta = {t["ticker"] for t in arms[("A", a)]}
        tl = {t["ticker"] for t in arms[("L", a)]}
        print(f"arm {a}: A n = {len(ka)} | L n = {len(kl)} | same ticker and entry date n = {len(ka & kl)} | "
              f"same ticker n = {len(ta & tl)}")

    print("\n## not judged: L by Nasdaq-100 ETF (QQQ) state the session before entry, E2")
    print(prev.HDR)
    for a in ("B", "S", "H"):
        for lab, val in (("QQQ above its 50- and 200-day", True), ("QQQ below either", False)):
            print(prev.fmt(f"L / arm {a} / {lab}", prev.stats([t["e2_r"] for t in arms[("L", a)] if t["qqq_above"] is val])))

    print("\n## not judged: L stop width / entry-day stops / E2 status")
    for a in ("B", "S", "H"):
        ts = arms[("L", a)]
        if ts:
            print(f"L arm {a}: n = {len(ts)} | stop width median {statistics.median(t['width'] for t in ts):.1%} | "
                  f"E2 status {dict(Counter(t['e2_status'] for t in ts))} | by year "
                  f"{dict(sorted(Counter(t['entry_date'].year for t in ts).items()))}")

    print("\n## VERDICT INPUTS (E2)")
    rng = random.Random(prev.BOOT_SEED)
    for a in ("B", "S", "H"):
        sl = prev.stats([t["e2_r"] for t in arms[("L", a)]])
        sa = prev.stats([t["e2_r"] for t in arms[("A", a)]])
        if sl["n"] == 0 or sa["n"] == 0:
            print(f"arm {a}: L n = {sl['n']} A n = {sa['n']} - no read")
            continue
        gap = sl["mean"] - sa["mean"]
        ci = prev.boot_gap([t["e2_r"] for t in arms[("L", a)]], [t["e2_r"] for t in arms[("A", a)]], rng)
        if era == "fit":
            win = sl["mean"] >= 0.25 and sl["n"] >= 30 and gap >= 0.25
            tag = "WIN" if win else ("NULL (too few to read)" if sl["n"] < 30 else "NULL")
            print(f"arm {a}: L mean {sl['mean']:+.3f} (>= +0.25 {sl['mean'] >= 0.25}) n = {sl['n']} (>= 30 "
                  f"{sl['n'] >= 30}) vs A {sa['mean']:+.3f} n = {sa['n']} -> gap {gap:+.3f} (>= +0.25 {gap >= 0.25}; "
                  f"bootstrap 95% {ci[0]:+.2f}..{ci[1]:+.2f}, not part of the bar) -> FIT {tag}")
        else:
            print(f"arm {a}: L confirm mean {sl['mean']:+.3f} (> 0 {sl['mean'] > 0}) n = {sl['n']} vs A "
                  f"{sa['mean']:+.3f} n = {sa['n']} -> gap {gap:+.3f} (bootstrap 95% {ci[0]:+.2f}..{ci[1]:+.2f})")

    if era == "fit":
        # the frozen sanity draw: L fit-era trades of arms B and S, one per (ticker, flag), seed 1129
        pool, seen = [], set()
        for t in sorted(arms[("L", "B")] + arms[("L", "S")], key=lambda t: (t["ticker"], t["entry_date"], t["arm"])):
            k = (t["ticker"], t["flag_pivot_date"])
            if k not in seen:
                seen.add(k)
                pool.append(t)
        random.Random(SANITY_SEED).shuffle(pool)
        pick = pool[:3]
        non_stop = lambda t: t["e2_status"] != "entry_day_stop" and t["e2_r"] > -0.9   # noqa: E731
        if pick and not any(non_stop(t) for t in pick):
            alt = next((t for t in pool[3:] if non_stop(t)), None)
            if alt is not None:
                pick[-1] = alt
        rowidx = {(r["ticker"], row["scan_date"]): row for r in scan_l["results"] for row in r["rows"]}
        print(f"\n## SANITY: 3 L candidates (seed {SANITY_SEED}; pool n = {len(pool)}) - the probe's own values")
        for t in pick:
            row = rowidx[(t["ticker"], t["signal_date"])]
            print(f"\n{t['ticker']} arm {t['arm']} candidate day {t['signal_date']} entry {t['entry_date']} at "
                  f"{t['entry']} stop {t['stop']} | E1 {t['e1_outcome']} {t['e1_r']} | E2 {t['e2_status']} "
                  f"{t['e2_r']} exit {t['e2_exit_date']}")
            print("  " + " | ".join(f"{k} {row[k]}" for k in ROW_KEYS if k not in ("stage", "idx", "pops")))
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
    out_dir = dd / "out_soreide"
    out_dir.mkdir(exist_ok=True)
    if args.stage == "scan":
        stage_scan(dd, out_dir, args.workers, args.limit_tickers)
    else:
        if not args.era:
            raise SystemExit("--stage read needs --era fit|confirm")
        stage_read(dd, out_dir, args.era)


if __name__ == "__main__":
    main()
