#!/usr/bin/env python3
"""HTF candidate definition, round 2: Leif Soreide's flag definition with the pole-top / flag-start reading
re-scored on his labelled examples FIRST (recall, no returns), then the same entries and exits as the two
previous studies (Arms B / S / H, exits E1 / E2 - imported, not edited).

Frozen rules: docs/analysis/htf_soreide_definition_r2_prereg_2026-11-29.md. Read-only, $0, nothing in agents/.

Stages:
  --stage recall          the labelled examples against a grid of pole-top tolerances and flag-length floors:
                          every gate's pass / fail per example. STRUCTURE ONLY: reads bars up to the label day,
                          calls no settle or management function.
  --stage scan            the chosen definition (Population L2) and its reported variants over all bars ->
                          out_r2/scan_l2.pkl. OUTCOME-FREE.
  --stage read --era fit|confirm
                          trades for A (previous study's out/scan.pkl, read-only), L (round 1's
                          out_soreide/scan_l.pkl, read-only) and L2 + variants; KEEPS ONLY entries dated in the
                          asked era BEFORE anything is settled.

Usage:
  python scripts/probes/_htf_soreide_def_r2_1129/run.py --data-dir <dir> --stage recall
  python scripts/probes/_htf_soreide_def_r2_1129/run.py --data-dir <dir> --stage scan [--workers 8]
  python scripts/probes/_htf_soreide_def_r2_1129/run.py --data-dir <dir> --stage read --era fit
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
from datetime import date

import numpy as np

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

_spec = importlib.util.spec_from_file_location("r1", REPO / "scripts/probes/_htf_soreide_def_1129/run.py")
r1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(r1)
prev, m610, fd = r1.prev, r1.m610, r1.fd

# ── constants carried unchanged from round 1 ─────────────────────────────────
TOP_WINDOW = r1.TOP_WINDOW                    # 65
FLAG_LEN_MAX = r1.FLAG_LEN_MAX                # 25
POLE_WINDOW = r1.POLE_WINDOW                  # 40
POLE_MIN_RATIO = r1.POLE_MIN_RATIO            # 1.90
BASE_HIGH_WINDOW = r1.BASE_HIGH_WINDOW        # 20
PULLBACK_MAX, PULLBACK_GUARD = r1.PULLBACK_MAX, r1.PULLBACK_GUARD
DEPTH_MAX, ASTS_DEPTH_MAX, ASTS_POLE_RATIO = r1.DEPTH_MAX, r1.ASTS_DEPTH_MAX, r1.ASTS_POLE_RATIO
WEDGE_HALF = r1.WEDGE_HALF
TREND_200_LOOKBACK = r1.TREND_200_LOOKBACK
MIN_HISTORY_IDX = r1.MIN_HISTORY_IDX
PLACEHOLDER_STAGE = r1.PLACEHOLDER_STAGE
SANITY_SEED = 1129

GATES = ("history", "length", "pole_low90", "base_high90", "pullback", "depth25", "depth_asts", "volume",
         "wedge", "trend")

# ── the labelled examples (sources in the prereg) ────────────────────────────
#   kind "buy"    = a Soreide buy with a date: the candidate day is the session BEFORE the buy (both frozen
#                   entries act on the session after a candidate day)
#   kind "called" = a named high tight flag with a date and no dated buy: candidate day = the session before
LABELLED = (
    ("ASTS", date(2024, 7, 23), "buy", "Soreide guide example"),
    ("CDNA", date(2026, 8, 19), "buy", "Soreide guide example + his 08-25 post"),
    ("CDNA", date(2026, 9, 4), "buy", "Soreide guide example (re-buy after the failed breakout)"),
    ("MRNA", date(2026, 9, 17), "called", "Soreide post 09-17, chart dated 09-16"),
    ("HNGE", date(2026, 8, 24), "called", "trader post 08-24/25 (not Soreide)"),
    ("HTFL", date(2026, 10, 20), "called", "operator's own words 10-20 (not Soreide)"),
)
NEGATIVES = (  # his "this is not a high tight flag" (tests/fixtures/htf_labelled.py, kind negative)
    ("NCI", date(2026, 6, 27)), ("ATAI", date(2026, 7, 24)), ("OUST", date(2026, 9, 4)),
    ("SHAZ", date(2026, 9, 4)), ("REPL", date(2026, 9, 4)),
)

_G: dict = {}


def pole_top(h, i, x):
    """Round-2 rule 1. M = the highest high of sessions i-65..i. Start at the FIRST session of that window whose
    high is within x of M (h >= M / (1 + x)); while the next session's high is higher, step forward (so the top is
    a peak, never a session part-way up the pole). x = 0 gives the earliest session of the highest high (round 1
    took the latest; they differ only on exact ties)."""
    lo = i - TOP_WINDOW
    win = h[lo: i + 1]
    thr = float(win.max()) / (1.0 + x) - 1e-12
    p = int(np.argmax(win >= thr))
    while p + 1 < len(win) and win[p + 1] > win[p]:
        p += 1
    return lo + p


def gates_for(tb, i, sma50, sma150, sma200, x, len_min):
    """Every gate of the definition on session i (bars <= i only), none short-circuited.
    Returns (gate -> bool | None, facts dict). None = not computable."""
    h, l, c, v, dates = tb["h"], tb["l"], tb["c"], tb["v"], tb["dates"]
    g = dict.fromkeys(GATES)
    f: dict = {}
    g["history"] = i >= MIN_HISTORY_IDX
    if i - TOP_WINDOW < 0:
        return g, f
    P = pole_top(h, i, x)
    flag_len = i - P
    f.update(P=P, top_date=dates[P], top=float(h[P]), flag_len=flag_len,
             window_high=float(h[i - TOP_WINDOW: i + 1].max()))
    g["length"] = len_min <= flag_len <= FLAG_LEN_MAX
    if P - POLE_WINDOW < 0 or flag_len < 1:
        return g, f
    seg = l[P - POLE_WINDOW: P]
    Lw = (P - POLE_WINDOW) + (len(seg) - 1 - int(np.argmin(seg[::-1])))
    top, pole_low = float(h[P]), float(l[Lw])
    f.update(Lw=Lw, pole_low_date=dates[Lw], pole_low=pole_low, pole_ratio_low=(top / pole_low if pole_low > 0 else None))
    g["pole_low90"] = pole_low > 0 and top / pole_low >= POLE_MIN_RATIO
    run_max, pullback_fail, worst = float(h[Lw]), False, 0.0
    for s in range(Lw + 1, P + 1):
        if run_max >= PULLBACK_GUARD * pole_low:
            gb = (run_max - float(l[s])) / (run_max - pole_low)
            worst = max(worst, gb)
            if gb > PULLBACK_MAX:
                pullback_fail = True
        run_max = max(run_max, float(h[s]))
    g["pullback"] = not pullback_fail
    f["pole_worst_giveback"] = worst
    bh = base_ratio = None
    if Lw - BASE_HIGH_WINDOW >= 0:
        bh = float(c[Lw - BASE_HIGH_WINDOW: Lw].max())
        base_ratio = top / bh if bh > 0 else None
    f.update(pole_base_high=bh, pole_ratio_base=base_ratio)
    g["base_high90"] = base_ratio is not None and base_ratio >= POLE_MIN_RATIO
    # depth: the deepest fall inside the flag from the highest high so far (pole top included). With x = 0 this
    # is round 1's "1 - lowest low / pole top".
    rmax = np.maximum.accumulate(h[P: i + 1])
    depth = float(np.max(1.0 - l[P + 1: i + 1] / rmax[1:]))
    f["depth"] = depth
    g["depth25"] = depth <= DEPTH_MAX
    g["depth_asts"] = depth <= DEPTH_MAX or (base_ratio is not None and base_ratio >= ASTS_POLE_RATIO
                                             and depth <= ASTS_DEPTH_MAX)
    flag_vol = float(np.mean(v[P + 1: i + 1]))
    pole_vol = float(np.mean(v[Lw + 1: P + 1]))
    f.update(flag_vol_mean=flag_vol, pole_vol_mean=pole_vol)
    g["volume"] = flag_vol < pole_vol
    if i - 2 * WEDGE_HALF + 1 >= 0:
        e_h, e_l = h[i - 2 * WEDGE_HALF + 1: i - WEDGE_HALF + 1], l[i - 2 * WEDGE_HALF + 1: i - WEDGE_HALF + 1]
        r_h, r_l = h[i - WEDGE_HALF + 1: i + 1], l[i - WEDGE_HALF + 1: i + 1]
        g["wedge"] = not (float(r_h.max()) > float(e_h.max()) and float(r_l.min()) > float(e_l.min()))
    if i >= MIN_HISTORY_IDX:
        s50, s150, s200, s200p = (float(sma50[i]), float(sma150[i]), float(sma200[i]),
                                  float(sma200[i - TREND_200_LOOKBACK]))
        f.update(sma_50=s50, sma_150=s150, sma_200=s200, sma_200_21ago=s200p)
        g["trend"] = bool(s50 > s150 > s200 and s200 > s200p)
    return g, f


# ── stage 0: recall on the labelled examples (structure only) ────────────────

RECALL_X = (0.0, 0.03, 0.05, 0.08, 0.10, 0.15)
RECALL_LEN = (15, 10)


def _smas(tb):
    return r1._sma_arr(tb["c"], 50), r1._sma_arr(tb["c"], 150), r1._sma_arr(tb["c"], 200)


def stage_recall(dd, out_dir):
    bars = m610.load_bars(dd / "daily_closes_all.csv.gz")
    sectype, _c, _b = m610.load_small(dd / "small_pulls.psv")
    print("RECALL - structure only; no settle / management function is imported into this stage's path\n")
    lines = []
    for tkr, lab, kind, src in LABELLED:
        tb = bars.get(tkr)
        if tb is None:
            print(f"{tkr} {lab}: NO BARS")
            continue
        k = bisect.bisect_left(tb["dates"], lab)
        i = k - 1                                       # the candidate day: the session before the label day
        st = sectype.get(tkr)
        pre, uni = m610.ticker_masks(tb, sectype_ok=(st is None or st in m610.UNI_SECTYPES))
        s50, s150, s200 = _smas(tb)
        print(f"== {tkr} {kind} {lab} ({src}); candidate day {tb['dates'][i]} idx {i}; first bar {tb['dates'][0]}; "
              f"liquidity floors {bool(uni[i])}; prescreen {bool(pre[i])}")
        for len_min in RECALL_LEN:
            for x in RECALL_X:
                g, f = gates_for(tb, i, s50, s150, s200, x, len_min)
                fails = [name for name in GATES if g[name] is False]
                unk = [name for name in GATES if g[name] is None]
                print(f"  x {x:.0%} len {len_min}-25: top {f.get('top_date')} {f.get('top')} flag_len "
                      f"{f.get('flag_len')} | pole low {f.get('pole_low_date')} {f.get('pole_low')} ratio "
                      f"{_r(f.get('pole_ratio_low'))} base {_r(f.get('pole_ratio_base'))} giveback "
                      f"{_r(f.get('pole_worst_giveback'))} | depth {_r(f.get('depth'))} | vol flag/pole "
                      f"{_r((f.get('flag_vol_mean') or 0) / f['pole_vol_mean']) if f.get('pole_vol_mean') else None} "
                      f"| FAILS {fails or 'none'}{' | n/a ' + str(unk) if unk else ''}")
                lines.append((tkr, lab, kind, x, len_min, g, bool(uni[i])))
        # the frozen entries on his buy day (structure only): is the candidate day an inside day on dead volume,
        # and does the buy day trade above its high?
        h, l, v = tb["h"], tb["l"], tb["v"]
        inside = bool(h[i] <= h[i - 1] and l[i] >= l[i - 1])
        print(f"  entry facts: candidate day inside the day before {inside}; double {bool(inside and h[i-1] <= h[i-2] and l[i-1] >= l[i-2])}; "
              f"candidate-day volume {v[i]:,.0f}; label day high {h[k]} vs candidate-day high {h[i]}")
    print("\n== negatives (his 'not a high tight flag'): any candidate day in the 5 sessions to the label date")
    for tkr, lab in NEGATIVES:
        tb = bars.get(tkr)
        if tb is None:
            print(f"{tkr} {lab}: NO BARS")
            continue
        k = bisect.bisect_right(tb["dates"], lab)
        s50, s150, s200 = _smas(tb)
        st = sectype.get(tkr)
        _pre, uni = m610.ticker_masks(tb, sectype_ok=(st is None or st in m610.UNI_SECTYPES))
        for len_min in RECALL_LEN:
            for x in RECALL_X:
                res = []
                for i in range(max(0, k - 5), k):
                    g, _f = gates_for(tb, i, s50, s150, s200, x, len_min)
                    res.append((tb["dates"][i], [n for n in GATES if g[n] is False], bool(uni[i])))
                print(f"  {tkr} x {x:.0%} len {len_min}-25: " + "; ".join(f"{d} {fl or 'PASS'}{'' if u else ' (off universe)'}" for d, fl, u in res))
    with (out_dir / "recall_lines.pkl").open("wb") as fh:
        pickle.dump(lines, fh)


def _r(x):
    return None if x is None else round(float(x), 3)


# ── the chosen definition (frozen in the prereg, chosen on the recall table only) ───────────────────────────
X_PRIMARY = 0.10              # highs up to 10% above the pole top do not restart the flag
LEN_MIN_PRIMARY = 10          # flag length 10..25 sessions from the pole top
LEN_MIN_STRICT = 15           # reported: round 1's 15..25
X_REPORTED = (0.08, 0.03)     # reported: 8% (the smallest grid value keeping his three buys) and 3%
POPS = ("L2", "L2n", "L2w", "L2a", "L2x8", "L2x3")
CORE = ("history", "pole_low90", "base_high90", "pullback", "volume", "trend")   # wedge is NOT a gate in L2


def _pops_for(g, flag_len, x):
    if not all(g[k] for k in CORE) or not (LEN_MIN_PRIMARY <= flag_len <= FLAG_LEN_MAX):
        return set()
    pops = set()
    if x == X_PRIMARY:
        if g["depth25"]:
            pops.add("L2")
            if flag_len >= LEN_MIN_STRICT:
                pops.add("L2n")
            if g["wedge"]:
                pops.add("L2w")
        if g["depth_asts"]:
            pops.add("L2a")
    elif g["depth25"]:
        pops.add("L2x8" if x == 0.08 else "L2x3")
    return pops


def _first_fail(g, flag_len):
    if not g["history"]:
        return "history_lt_221"
    if not (LEN_MIN_PRIMARY <= flag_len <= FLAG_LEN_MAX):
        return "flag_length_not_10_25"
    for k, name in (("pole_low90", "pole_lt_90pct_from_low"), ("depth25", "flag_deeper_than_25pct"),
                    ("volume", "flag_volume_not_below_pole"), ("trend", "trend_stack"),
                    ("pullback", "pullback_gt_50pct_in_pole"), ("base_high90", "base_high_pole_lt_90pct")):
        if not g[k]:
            return name
    return "ok"


def _scan_worker(ticker):
    tb = _G["bars"][ticker]
    sectype = _G["sectype"].get(ticker)
    pre, uni = m610.ticker_masks(tb, sectype_ok=(sectype is None or sectype in m610.UNI_SECTYPES))
    cand = np.flatnonzero(pre & uni)
    if not len(cand):
        return None
    h, l, dates = tb["h"], tb["l"], tb["dates"]
    sma50, sma150, sma200 = _smas(tb)
    gates = Counter()
    rows, breaks, rows_all = [], [], None
    for i in cand:
        i = int(i)
        if i < MIN_HISTORY_IDX:
            gates["history_lt_221"] += 1
            continue
        for x in (X_PRIMARY,) + X_REPORTED:
            P = pole_top(h, i, x)
            flag_len = i - P
            if not (LEN_MIN_PRIMARY <= flag_len <= FLAG_LEN_MAX) or P - POLE_WINDOW < 0:
                if x == X_PRIMARY:
                    gates["flag_length_not_10_25"] += 1
                continue
            g, f = gates_for(tb, i, sma50, sma150, sma200, x, LEN_MIN_PRIMARY)
            if x == X_PRIMARY:
                ff = _first_fail(g, flag_len)
                gates[ff] += 1
                if ff == "ok" and not g["wedge"]:
                    gates["ok_but_rising_wedge"] += 1
            pops = _pops_for(g, flag_len, x)
            if not pops:
                continue
            if rows_all is None:
                rows_all = m610._row_dicts(tb, 0, len(dates))
            row = dict(scan_date=dates[i], stage=PLACEHOLDER_STAGE, pivot_high_date=dates[P],
                       pivot_high_price=f["top"], base_high=float(h[P + 1: i].max()),
                       base_low=float(l[P + 1: i].min()), base_age=flag_len - 1,
                       sma_10=fd._sma(rows_all, i, fd._SMA10_WINDOW), sma_20=fd._sma(rows_all, i, fd._SMA20_WINDOW),
                       idx=i, pops=pops, x=x, pole_low_date=f["pole_low_date"], pole_low=f["pole_low"],
                       pole_base_high=f["pole_base_high"], pole_ratio_low=f["pole_ratio_low"],
                       pole_ratio_base=f["pole_ratio_base"], pole_worst_giveback=f["pole_worst_giveback"],
                       depth_running=f["depth"], flag_vol_mean=f["flag_vol_mean"], pole_vol_mean=f["pole_vol_mean"],
                       sma_50=f["sma_50"], sma_150=f["sma_150"], sma_200=f["sma_200"],
                       sma_200_21ago=f["sma_200_21ago"], wedge_ok=g["wedge"], window_high=f["window_high"])
            rows.append(row)
            b = r1._break_for(ticker, tb, row, sectype)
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
    with (out_dir / ("scan_l2.pkl" if not limit else f"scan_l2_limit{limit}.pkl")).open("wb") as fh:
        pickle.dump(dict(results=res, last_bar=last, gates=gates), fh)
    print(f"scan done ({time.time()-t0:.0f}s); last bar {last}; STRUCTURE ONLY - no outcome computed")
    print("first failed gate per pre-screened universe day, primary tolerance (in this order):")
    for k in ("history_lt_221", "flag_length_not_10_25", "pole_lt_90pct_from_low", "flag_deeper_than_25pct",
              "flag_volume_not_below_pole", "trend_stack", "pullback_gt_50pct_in_pole", "base_high_pole_lt_90pct",
              "ok", "ok_but_rising_wedge"):
        print(f"  {k}: {gates.get(k, 0):,}")
    for p in POPS:
        days = [(r["ticker"], row["scan_date"]) for r in res for row in r["rows"] if p in row["pops"]]
        flags = {(r["ticker"], row["pivot_high_date"]) for r in res for row in r["rows"] if p in row["pops"]}
        brk = sum(1 for r in res for b in r["breaks"] if p in b["pops"])
        era = Counter(prev.era_of(d) for _t, d in days)
        print(f"population {p}: candidate-days n = {len(days):,} (fit {era.get('fit', 0):,}, confirm "
              f"{era.get('confirm', 0):,}) | tickers n = {len({t for t, _ in days}):,} | top dates n = {len(flags):,} "
              f"| break rows n = {brk:,}")


# ── stage 2 ──────────────────────────────────────────────────────────────────

def one_per_flag(trades):
    """A stock's pole top can move later as new highs come in, so one flag can carry two top dates. A later trade
    by the same arm on the same stock is dropped when its pole top is dated on or before the earlier trade's
    entry day (the 'new' top was already inside the flag that was bought). Returns (kept, n dropped)."""
    kept, dropped = [], 0
    for t in sorted(trades, key=lambda t: (t["entry_date"], t["flag_pivot_date"])):
        if any(t["flag_pivot_date"] <= k["entry_date"] for k in kept):
            dropped += 1
            continue
        kept.append(t)
    return kept, dropped


def stage_read(dd, out_dir, era):
    t0 = time.time()
    with (dd / "out" / "scan.pkl").open("rb") as fh:                 # Population A (read-only)
        scan_a = pickle.load(fh)
    with (dd / "out_soreide" / "scan_l.pkl").open("rb") as fh:       # round 1's Population L (read-only)
        scan_l = pickle.load(fh)
    with (out_dir / "scan_l2.pkl").open("rb") as fh:
        scan_l2 = pickle.load(fh)
    bars = m610.load_bars(dd / "daily_closes_all.csv.gz")
    qqq = r1._qqq_state(bars)
    all_dates = bars["SPY"]["dates"] if "SPY" in bars else bars["QQQ"]["dates"]
    l_first_possible = all_dates[MIN_HISTORY_IDX]
    pops = {"A": scan_a["results"], "L": r1._pop_results(scan_l, "L")}
    pops.update({p: r1._pop_results(scan_l2, p) for p in POPS})
    order = ("A", "L") + POPS

    days = {p: {(r["ticker"], row["scan_date"]) for r in rs for row in r["rows"] if row["stage"] in prev.POP_STAGES}
            for p, rs in pops.items()}
    print(f"\n===== ERA: {era} (last bar {scan_l2['last_bar']}) =====")
    print("## candidate-days (ticker, day), by era of the day - structure, no outcome")
    for e in ("fit", "confirm"):
        de = {p: {x for x in s if prev.era_of(x[1]) == e} for p, s in days.items()}
        print(f"{e}: " + " | ".join(f"{p} n = {len(de[p]):,}" for p in order) +
              f" | L2 and A n = {len(de['A'] & de['L2']):,} | L2 and L n = {len(de['L'] & de['L2']):,} | tickers A "
              f"{len({t for t, _ in de['A']})} L2 {len({t for t, _ in de['L2']})} both "
              f"{len({t for t, _ in de['A']} & {t for t, _ in de['L2']})}")

    arms = defaultdict(list)
    flow = Counter()
    for p, results in pops.items():
        for res in results:
            tb = bars[res["ticker"]]
            b, cb = prev.arm_b_trades(res, tb, prev.POP_STAGES)
            s, cs = prev.arm_s_trades(res, tb)
            sd, _ = prev.arm_s_trades(res, tb, deep_only=True)
            if p not in ("A", "L"):                       # round-2 populations only: one trade per flag
                b, d1 = one_per_flag(b)
                s, d2 = one_per_flag(s)
                sd, _d = one_per_flag(sd)
                flow[(p, "B_dropped_same_flag")] += d1
                flow[(p, "S_dropped_same_flag")] += d2
            h = prev.arm_h_trades(b, sd)
            if p not in ("A", "L"):
                h, d3 = one_per_flag(h)
                flow[(p, "H_dropped_same_flag")] += d3
            for k, v in cb.items():
                flow[(p, "B_" + k)] += v
            for k, v in cs.items():
                flow[(p, "S_" + k)] += v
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
                        flow[(p, a + "_unsettled_lt_12_fwd")] += 1
                        continue
                    k = bisect.bisect_left(all_dates, t["entry_date"])
                    t.update(st, pop=p, arm=a, era=era,
                             qqq_above=(qqq.get(all_dates[k - 1]) if qqq and k > 0 else None))
                    arms[(p, a)].append(t)
    for k in arms:
        arms[k].sort(key=lambda t: (t["entry_date"], t["ticker"]))

    print("\n## order flow, all eras (structure): first breaks / refusals / inside-day signals / same-flag drops")
    for p in order:
        print(f"{p}: " + ", ".join(f"{k[1]} {v}" for k, v in sorted(flow.items()) if k[0] == p))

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
        for p in order:
            for a in ("B", "S", "H"):
                print(prev.fmt(f"{p} / arm {a}", prev.stats([t[key] for t in arms[(p, a)]])))
        if era == "fit":
            for a in ("B", "S", "H"):
                print(prev.fmt(f"A from {l_first_possible} (L2's first possible day) / arm {a}",
                               prev.stats([t[key] for t in arms[("A", a)] if t["entry_date"] > l_first_possible])))

    print("\n## trade overlap A vs L2, by (ticker, entry date), per arm")
    for a in ("B", "S", "H"):
        ka = {(t["ticker"], t["entry_date"]) for t in arms[("A", a)]}
        kl = {(t["ticker"], t["entry_date"]) for t in arms[("L2", a)]}
        ta = {t["ticker"] for t in arms[("A", a)]}
        tl = {t["ticker"] for t in arms[("L2", a)]}
        print(f"arm {a}: A n = {len(ka)} | L2 n = {len(kl)} | same ticker and entry date n = {len(ka & kl)} | "
              f"same ticker n = {len(ta & tl)}")

    print("\n## not judged: L2 by Nasdaq-100 ETF (QQQ) state the session before entry, E2")
    print(prev.HDR)
    for a in ("B", "S", "H"):
        for lab, val in (("QQQ above its 50- and 200-day", True), ("QQQ below either", False)):
            print(prev.fmt(f"L2 / arm {a} / {lab}", prev.stats([t["e2_r"] for t in arms[("L2", a)] if t["qqq_above"] is val])))

    print("\n## not judged: L2 stop width / entry-day stops / E2 status / by year")
    for a in ("B", "S", "H"):
        ts = arms[("L2", a)]
        if ts:
            print(f"L2 arm {a}: n = {len(ts)} | stop width median {statistics.median(t['width'] for t in ts):.1%} | "
                  f"E2 status {dict(Counter(t['e2_status'] for t in ts))} | by year "
                  f"{dict(sorted(Counter(t['entry_date'].year for t in ts).items()))} | tickers "
                  f"{len({t['ticker'] for t in ts})}")
            top = sorted(ts, key=lambda t: -t["e2_r"])[:5]
            print("   top 5 E2: " + ", ".join(f"{t['ticker']} {t['entry_date']} {t['e2_r']:+.1f}R" for t in top))

    print("\n## VERDICT INPUTS (E2) - L2 against A")
    rng = random.Random(prev.BOOT_SEED)
    for a in ("B", "S", "H"):
        sl = prev.stats([t["e2_r"] for t in arms[("L2", a)]])
        sa = prev.stats([t["e2_r"] for t in arms[("A", a)]])
        if sl["n"] == 0 or sa["n"] == 0:
            print(f"arm {a}: L2 n = {sl['n']} A n = {sa['n']} - no read")
            continue
        gap = sl["mean"] - sa["mean"]
        ci = prev.boot_gap([t["e2_r"] for t in arms[("L2", a)]], [t["e2_r"] for t in arms[("A", a)]], rng)
        if era == "fit":
            win = sl["mean"] >= 0.25 and sl["n"] >= 30 and gap >= 0.25
            tag = "WIN" if win else ("NULL (too few to read)" if sl["n"] < 30 else "NULL (no edge)")
            print(f"arm {a}: L2 mean {sl['mean']:+.3f} (>= +0.25 {sl['mean'] >= 0.25}) n = {sl['n']} (>= 30 "
                  f"{sl['n'] >= 30}) vs A {sa['mean']:+.3f} n = {sa['n']} -> gap {gap:+.3f} (>= +0.25 {gap >= 0.25}; "
                  f"bootstrap 95% {ci[0]:+.2f}..{ci[1]:+.2f}, not part of the bar) -> FIT {tag}")
        else:
            print(f"arm {a}: L2 confirm mean {sl['mean']:+.3f} (> 0 {sl['mean'] > 0}) n = {sl['n']} vs A "
                  f"{sa['mean']:+.3f} n = {sa['n']} -> gap {gap:+.3f} (bootstrap 95% {ci[0]:+.2f}..{ci[1]:+.2f})")

    if era == "fit":
        pool, seen = [], set()
        for t in sorted(arms[("L2", "B")] + arms[("L2", "S")], key=lambda t: (t["ticker"], t["entry_date"], t["arm"])):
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
        rowidx = {(r["ticker"], row["scan_date"]): row for r in scan_l2["results"] for row in r["rows"]
                  if "L2" in row["pops"]}
        print(f"\n## SANITY: 3 L2 candidates (seed {SANITY_SEED}; pool n = {len(pool)}) - the probe's own values")
        for t in pick:
            row = rowidx[(t["ticker"], t["signal_date"])]
            print(f"\n{t['ticker']} arm {t['arm']} candidate day {t['signal_date']} entry {t['entry_date']} at "
                  f"{t['entry']} stop {t['stop']} | E1 {t['e1_outcome']} {t['e1_r']} | E2 {t['e2_status']} "
                  f"{t['e2_r']} exit {t['e2_exit_date']}")
            print("  " + " | ".join(f"{k} {v}" for k, v in row.items() if k not in ("stage", "idx", "pops")))
    print(f"\nper-trade CSV {fn}; {time.time()-t0:.0f}s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--stage", required=True, choices=("recall", "scan", "read"))
    ap.add_argument("--era", choices=("fit", "confirm"))
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit-tickers", type=int, default=0, help="scan smoke only: first N tickers")
    args = ap.parse_args()
    dd = pathlib.Path(args.data_dir)
    out_dir = dd / "out_r2"
    out_dir.mkdir(exist_ok=True)
    if args.stage == "recall":
        stage_recall(dd, out_dir)
    elif args.stage == "scan":
        stage_scan(dd, out_dir, args.workers, args.limit_tickers)
    else:
        if not args.era:
            raise SystemExit("--stage read needs --era fit|confirm")
        stage_read(dd, out_dir, args.era)


if __name__ == "__main__":
    main()
