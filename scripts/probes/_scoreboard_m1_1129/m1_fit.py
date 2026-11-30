#!/usr/bin/env python3
"""Scoreboard M1 — BUILD + GATE 1 (2017-20 ONLY; prereg docs/analysis/scoreboard_m1_chart_model_prereg_2026-11-29.md).

Reads only m1_capture.py's outputs (bars ending each fit night D, the narrow list rows, S2's base of 212 buys).
No 2021+ night, no outcome.

THE ONE PIPELINE — written before any out-of-fold number existed; nothing below is tuned on the outer folds.
  inputs   per list row, the last 60 daily bars ending D, normalised to that night's breakout level and the chart's
           own ADR20 (mean of high/low - 1 over the last 20 bars):
             cl, hi, lo = (price / level - 1) / ADR20, clipped to [-40, 10]
             lv         = log(volume / mean of the last 50 volumes), ratio clipped to [0.02, 50]
           No ticker, no date, no dollar volume, no price level, no outcome.
  reps     RAW    the 240 numbers as they are (60 x cl, hi, lo, lv)
           POOL   summaries of the same 240 numbers over the last 3/5/10/20/40/60 bars (mean close, highest high, lowest low,
                  mean bar range, spread of closes, mean volume, net move) + the last bar + range/spread contraction ratios
                  + up-day counts + where the 60-bar high and low sit + depth
           BOTH   RAW + POOL
  model    S2's `_clogit_fit`: L2 conditional logit, the buy against its night's eligible names (narrow + fires on E).
           Inputs standardised on the training rows only, clipped to +-6.
  grids    L2 in (3, 10, 30, 100, 300, 1000); lambda in (0, .1, .2, .35, .5, .75, 1, 1.5, 2, 3, 5)
  folds    OUTER: S2's 5 night-blocked folds in time order (the same two lines of code). INNER: 4 night-blocked folds in
           time order inside each outer training set.
  choose   inside each outer training set only, on inner out-of-fold top-5 hits:
             (a) chart alone: best (rep, L2); ties -> larger L2, then POOL < RAW < BOTH
             (b) pick model + lambda x chart (chart = within-night z-score over the night's narrow names; a name with no
                 pick score is ordered last, as live): best (rep, L2, lambda); ties -> larger L2, smaller lambda, same rep order
  gate 1   better of (a) / (b) out of fold minus B0 (97 of 212) >= +10 points, i.e. >= 119 of 212. Interval: S2's
           night-clustered paired bootstrap (10,000 draws, seed 1129) — reported, not gating.
  final    on PASS only: the same choose-rule on S2's 5 folds over all 212, refit on all 2017-20, frozen.

    python3 scripts/probes/_scoreboard_m1_1129/m1_fit.py > m1_fit.console.txt 2>&1
"""
import hashlib
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
S2 = os.path.join(HERE, "..", "_scoreboard_s2_1129")
sys.path.insert(0, S2)
import s2_core as C  # noqa: E402
from s2_run import _clogit_fit, BOOT_DRAWS, BOOT_SEED, FOLDS  # noqa: E402

L2_GRID = (3.0, 10.0, 30.0, 100.0, 300.0, 1000.0)
LAM_GRID = (0.0, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0)
REPS = ("POOL", "RAW", "BOTH")
INNER = 4
GATE_POINTS = 0.10
WINS = (3, 5, 10, 20, 40, 60)
OUT = os.path.join(HERE, "m1_fit.txt")
LINES = []


def say(s=""):
    LINES.append(s)
    print(s, flush=True)


# ───────────────────────────── inputs ─────────────────────────────
def features(h, l, c, v, level):
    adr = (h[:, -20:] / l[:, -20:] - 1).mean(axis=1)
    adr = np.maximum(adr, 1e-4)
    f = lambda x: np.clip((x / level[:, None] - 1) / adr[:, None], -40, 10)
    cl, hi, lo = f(c), f(h), f(l)
    lv = np.log(np.clip(v / np.maximum(v[:, -50:].mean(axis=1), 1e-9)[:, None], 0.02, 50))
    raw = np.hstack([cl, hi, lo, lv])
    rng = hi - lo
    P, names = [], []

    def add(n, x):
        names.append(n)
        P.append(x)
    for w in WINS:
        add(f"cl_mean{w}", cl[:, -w:].mean(1))
        add(f"hi_max{w}", hi[:, -w:].max(1))
        add(f"lo_min{w}", lo[:, -w:].min(1))
        add(f"range_mean{w}", rng[:, -w:].mean(1))
        add(f"cl_std{w}", cl[:, -w:].std(1))
        add(f"vol_mean{w}", lv[:, -w:].mean(1))
        add(f"net_move{w}", cl[:, -1] - cl[:, -w])
    add("cl_last", cl[:, -1])
    add("hi_last", hi[:, -1])
    add("lo_last", lo[:, -1])
    add("vol_last", lv[:, -1])
    lr = lambda a, b: np.log(np.maximum(a, 1e-3) / np.maximum(b, 1e-3))
    add("range5_vs_20", lr(rng[:, -5:].mean(1), rng[:, -20:].mean(1)))
    add("range10_vs_40", lr(rng[:, -10:].mean(1), rng[:, -40:].mean(1)))
    add("std5_vs_20", lr(cl[:, -5:].std(1), cl[:, -20:].std(1)))
    add("std10_vs_40", lr(cl[:, -10:].std(1), cl[:, -40:].std(1)))
    up = (np.diff(cl, axis=1) > 0).astype(float)
    add("up_days5", up[:, -5:].sum(1))
    add("up_days10", up[:, -10:].sum(1))
    add("bars_since_high60", (59 - hi.argmax(1)) / 59.0)
    add("bars_since_low60", (59 - lo.argmin(1)) / 59.0)
    add("depth60", hi.max(1) - lo.min(1))
    add("below_high60", hi.max(1) - cl[:, -1])
    pool = np.column_stack(P)
    rawn = [f"{k}[{t - 60}]" for k in ("cl", "hi", "lo", "lv") for t in range(60)]
    return {"RAW": raw, "POOL": pool, "BOTH": np.hstack([raw, pool])}, {"RAW": rawn, "POOL": names, "BOTH": rawn + names}, adr


# ───────────────────────────── model ─────────────────────────────
class Data:
    pass


def load():
    d = Data()
    z = np.load(os.path.join(HERE, "m1_bars.npz"))
    d.rows = pd.read_parquet(os.path.join(HERE, "m1_rows.parquet"))
    d.base = pd.read_parquet(os.path.join(HERE, "m1_base.parquet"))
    assert (d.rows.E <= "2020-12-31").all() and (d.rows.D <= "2020-12-30").all() and d.rows.narrow.all()
    assert len(d.base) == 212 and int((d.base.r_b0 <= 5).sum()) == 97
    d.F, d.names, d.adr = features(z["h"], z["l"], z["c"], z["v"], d.rows.level.to_numpy(dtype=float))
    for k in d.F:
        assert np.isfinite(d.F[k]).all(), k
    d.pos = {int(ci): g.index.to_numpy() for ci, g in d.rows.groupby("ci")}
    d.night = {ci: d.rows.loc[ix].reset_index(drop=True) for ci, ix in d.pos.items()}
    tk, fired = d.rows.ticker.to_numpy(), d.rows.fired.to_numpy()
    d.sets = []                                                      # per buy: row ids, the buy first, then the eligible others
    for ci, t in zip(d.base.ci, d.base.ticker):
        ix = d.pos[int(ci)]
        me = ix[tk[ix] == t]
        assert len(me) == 1
        d.sets.append(np.concatenate([me, ix[fired[ix] & (tk[ix] != t)]]))
    d.ci = d.base.ci.to_numpy().astype(int)
    d.tick = d.base.ticker.to_numpy()
    return d


def blocked_folds(ci, k):
    """S2's fold rule: night-blocked, in time order."""
    order = np.sort(ci)
    cuts = [order[int(len(order) * j / k)] for j in range(1, k)]
    return np.searchsorted(cuts, ci, side="right")


def fit(d, rep, l2, train):
    X = d.F[rep]
    u = np.unique(np.concatenate([d.sets[i] for i in train]))
    mu, sd = X[u].mean(0), X[u].std(0)
    sd = np.where(sd < 1e-9, 1.0, sd)
    Z = np.clip((X - mu) / sd, -6, 6)
    w = _clogit_fit([Z[d.sets[i]] for i in train], l2, Z.shape[1])
    return {"rep": rep, "l2": l2, "mu": mu, "sd": sd, "w": w}


def chart_scores(d, m, ci):
    """The chart score of every narrow row of night ci (aligned to d.night[ci])."""
    X = d.F[m["rep"]][d.pos[ci]]
    return np.clip((X - m["mu"]) / m["sd"], -6, 6) @ m["w"]


def zs(s):
    sd = s.std()
    return (s - s.mean()) / (sd if sd > 1e-12 else 1.0)


def combo(night, s, lam):
    return night.pick_score.to_numpy(dtype=float) + lam * zs(s)      # no pick score -> NaN -> ordered last by the ranker


def oof_scores(d, rep, l2, ids, fold):
    """{buy id: its night's chart scores} from models that never saw the buy's fold."""
    out = {}
    for j in np.unique(fold):
        m = fit(d, rep, l2, ids[fold != j])
        for i in ids[fold == j]:
            out[int(i)] = chart_scores(d, m, d.ci[i])
    return out


def ranks_a(d, sc, ids):
    return np.array([C.rank_among_eligible(d.night[d.ci[i]], d.tick[i], sc[int(i)]) for i in ids])


def ranks_b(d, sc, ids, lam):
    return np.array([C.rank_among_eligible(d.night[d.ci[i]], d.tick[i], combo(d.night[d.ci[i]], sc[int(i)], lam)) for i in ids])


def choose(d, ids, k):
    """The choose-rule on the buys `ids` with k night-blocked folds -> ((rep, l2), hits), ((rep, l2, lam), hits), table."""
    fold = blocked_folds(d.ci[ids], k)
    best_a, best_b, tab = None, None, []
    for ri, rep in enumerate(REPS):
        for l2 in L2_GRID:
            sc = oof_scores(d, rep, l2, ids, fold)
            ha = int((ranks_a(d, sc, ids) <= 5).sum())
            key = (ha, l2, -ri)
            if best_a is None or key > best_a[0]:
                best_a = (key, (rep, l2), ha)
            hb = []
            for lam in LAM_GRID:
                h = int((ranks_b(d, sc, ids, lam) <= 5).sum())
                hb.append(h)
                key = (h, l2, -lam, -ri)
                if best_b is None or key > best_b[0]:
                    best_b = (key, (rep, l2, lam), h)
            tab.append((rep, l2, ha, hb))
    return best_a[1:], best_b[1:], tab


def spearman(a, b):
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 8:
        return np.nan
    ra, rb = pd.Series(a[ok]).rank().to_numpy(), pd.Series(b[ok]).rank().to_numpy()
    if ra.std() == 0 or rb.std() == 0:
        return np.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def main():
    t0 = time.time()
    d = load()
    n = len(d.base)
    ids_all = np.arange(n)
    fold = blocked_folds(d.ci, FOLDS)
    b0 = d.base.r_b0.to_numpy()
    b0hit = b0 <= 5
    say("# Scoreboard M1 — BUILD + GATE 1 (2017-2020 only; no night with a breakout day after 2020-12-31 is built or read; no outcome)")
    say(f"- base: his fit-year buys on our list and narrow on their night: {n} on {d.base.D.nunique()} nights (S2's base); narrow list rows "
        f"on those nights {len(d.rows):,}; eligible names per buy (narrow + fires next day): median {int(np.median([len(s) - 1 for s in d.sets]))}")
    say(f"- **B0 (the live pick model): top 5 {int(b0hit.sum())} of {n} ({b0hit.mean() * 100:.1f}%)**, top 10 {int((b0 <= 10).sum())}, median rank {np.median(b0):.0f}")
    assert np.bincount(fold).tolist() == [42, 42, 42, 43, 43] and [int(b0hit[fold == j].sum()) for j in range(FOLDS)] == [21, 20, 15, 21, 20]
    say(f"- folds: {FOLDS} night-blocked in time order, S2's rule; buys per fold {np.bincount(fold).tolist()}; B0 top 5 per fold "
        f"{[int(b0hit[fold == j].sum()) for j in range(FOLDS)]}")
    ain = d.rows.in_adr20.to_numpy(dtype=float)
    ok = np.isfinite(ain)
    say(f"- inputs: 60 bars x (close, high, low vs the level in ADR units; volume vs its 50-day mean) = {d.F['RAW'].shape[1]} numbers; "
        f"POOL = {d.F['POOL'].shape[1]} summaries of them. The chart's own ADR20 vs the pick model's adr20 input: correlation "
        f"{np.corrcoef(d.adr[ok], ain[ok])[0, 1]:.3f} (n {int(ok.sum()):,})")
    # lambda = 0 must be the live order
    r0 = np.array([C.rank_among_eligible(d.night[d.ci[i]], d.tick[i], d.night[d.ci[i]].pick_score.to_numpy(dtype=float)) for i in ids_all])
    say(f"- check: (b) at lambda 0 (the pick score alone through this script's path): top 5 {int((r0 <= 5).sum())} (B0 {int(b0hit.sum())}); "
        f"buys whose rank differs from B0's: {int((r0 != b0).sum())}")

    # ── the nested out-of-fold run ──
    ra, rb = np.zeros(n, dtype=int), np.zeros(n, dtype=int)
    sc_a = {}
    picks = []
    for j in range(FOLDS):
        tr, te = ids_all[fold != j], ids_all[fold == j]
        (pa, ha), (pb, hb), _tab = choose(d, tr, INNER)
        ma = fit(d, pa[0], pa[1], tr)
        mb = ma if pb[:2] == pa else fit(d, pb[0], pb[1], tr)
        for i in te:
            sc_a[int(i)] = chart_scores(d, ma, d.ci[i])
        ra[te] = ranks_a(d, sc_a, te)
        rb[te] = ranks_b(d, {int(i): chart_scores(d, mb, d.ci[i]) for i in te}, te, pb[2])
        picks.append([j, len(tr), len(te), int(b0hit[te].sum()), f"{pa[0]} L2 {pa[1]:g}", f"{ha}/{len(tr)}", int((ra[te] <= 5).sum()),
                      f"{pb[0]} L2 {pb[1]:g} lambda {pb[2]:g}", f"{hb}/{len(tr)}", int((rb[te] <= 5).sum())])
        print(f"  fold {j} done ({time.time() - t0:.0f}s)", flush=True)
    say("\n## Out of fold (each fold's model and its settings were chosen on the other four folds only)")
    for ln in C.A.table(["fold", "train buys", "test buys", "B0 top 5", "(a) chosen", "(a) inner hits", "(a) top 5", "(b) chosen", "(b) inner hits", "(b) top 5"], picks):
        say(ln)
    res = {}
    for nm, r in (("a", ra), ("b", rb)):
        p, lo, hi = C.cluster_boot_diff(d.base.D.to_numpy(), b0hit, r <= 5, BOOT_DRAWS, BOOT_SEED)
        res[nm] = {"top5": int((r <= 5).sum()), "top10": int((r <= 10).sum()), "median": float(np.median(r)), "p": p, "lo": lo, "hi": hi,
                   "gained": int(((r <= 5) & ~b0hit).sum()), "lost": int(((r > 5) & b0hit).sum())}
    lbl = {"a": "(a) the chart score alone", "b": "(b) the pick model + lambda x the chart score"}
    for ln in C.A.table(["order", "top 5", "share", "top 10", "median rank", "vs B0 (points)", "95% (night-clustered)", "buys gained", "buys lost"],
                        [["B0 the live pick model", int(b0hit.sum()), f"{b0hit.mean() * 100:.1f}%", int((b0 <= 10).sum()), f"{np.median(b0):.0f}", "-", "-", "-", "-"]]
                        + [[lbl[k], v["top5"], f"{v['top5'] / n * 100:.1f}%", v["top10"], f"{v['median']:.0f}", f"{v['p'] * 100:+.1f}",
                            f"{v['lo'] * 100:+.1f} .. {v['hi'] * 100:+.1f}", v["gained"], v["lost"]] for k, v in res.items()]):
        say(ln)
    best = max(res, key=lambda k: res[k]["top5"])
    v = res[best]
    need = int(np.ceil(b0hit.sum() + GATE_POINTS * n - 1e-9))
    gate = (v["top5"] - int(b0hit.sum())) / n >= GATE_POINTS - 1e-12
    say(f"\n## GATE 1 (fixed in the prereg: out-of-fold gain over B0 >= +10 points = at least {need} of {n} in the top 5)")
    say(f"- better of (a)/(b): {lbl[best]}: top 5 {v['top5']} of {n} ({v['top5'] / n * 100:.1f}%) vs B0 {int(b0hit.sum())} ({b0hit.mean() * 100:.1f}%): "
        f"{v['p'] * 100:+.1f} points; night-clustered paired 95%: {v['lo'] * 100:+.1f} .. {v['hi'] * 100:+.1f} ({d.base.D.nunique()} nights, "
        f"{BOOT_DRAWS} draws, seed {BOOT_SEED})")
    say(f"- **GATE 1: {'PASS' if gate else 'FAIL — STOP. 2021-24 is not read; nothing is frozen.'}**")

    # ── what the chart score leans on (the out-of-fold (a) score, among each night's eligible names + the buy) ──
    say("\n## What the chart score leans on (out-of-fold (a) score; mean within-night rank correlation over the nights; eligible names + his buys)")
    cols = [("distance to the level (in ADR)", "in_dist_level"), ("narrow ratio (small = tight)", "narrow_ratio"),
            ("10-day spread (in ADR; small = tight)", "in_spread10_adr"), ("6-month run-up", "in_runup6m"),
            ("above the 21-day EMA (in ADR)", "in_vs_ema21_adr"), ("1-month strength", "in_rs_1m"), ("3-month strength", "in_rs_3m"),
            ("ADR20", "in_adr20"), ("DOLLAR VOLUME (20-day)", "in_dollar_vol20"), ("the pick model's score", "pick_score")]
    seen, per = set(), {c: [] for _, c in cols}
    for i in ids_all:
        ci = int(d.ci[i])
        if ci in seen:
            continue
        seen.add(ci)
        nt = d.night[ci]
        el = nt.fired.to_numpy() | nt.ticker.isin(d.tick[d.ci == ci]).to_numpy()
        for _, c in cols:
            per[c].append(spearman(sc_a[int(i)][el], nt[c].to_numpy(dtype=float)[el]))
    rows = [[nm, f"{np.nanmean(per[c]):+.2f}", f"{np.nanmedian(per[c]):+.2f}", int(np.isfinite(per[c]).sum())] for nm, c in cols]
    for ln in C.A.table(["against", "mean correlation", "median", "nights"], rows):
        say(ln)
    dv = np.nanmean(per["in_dollar_vol20"])
    say(f"- dollar volume: {dv:+.2f}. The score has no dollar-volume, price or date input; a value near zero means it is not a liquidity proxy.")

    # ── beside: every single setting out of fold (decides nothing; the gate number is the nested one above) ──
    say("\n## Beside, deciding nothing: every fixed setting run out of fold on S2's 5 folds (top 5 of 212; B0 97)")
    (fa, fha), (fb, fhb), tab = choose(d, ids_all, FOLDS)
    for ln in C.A.table(["inputs", "L2", "(a) chart alone"] + [f"(b) lambda {l:g}" for l in LAM_GRID],
                        [[rep, f"{l2:g}", ha] + hb for rep, l2, ha, hb in tab]):
        say(ln)
    say(f"- highest cell anywhere in this table: {max(max([ha] + hb) for _, _, ha, hb in tab)} (picked after the fact, so optimistic; the gate needs {need} from the nested run)")

    if gate:
        which = fa if best == "a" else fb
        m = fit(d, which[0], which[1], ids_all)
        lam = None if best == "a" else which[2]
        path = os.path.join(HERE, "frozen_model.npz")
        np.savez(path, w=m["w"], mu=m["mu"], sd=m["sd"])
        meta = {"variant": best, "rep": which[0], "l2": which[1], "lambda": lam, "features": d.names[which[0]], "n_bars": 60,
                "clip_price": [-40, 10], "clip_vol_ratio": [0.02, 50], "clip_z": 6, "chart_z": "within-night z over the narrow names",
                "trained_on": "2017-2020, 212 buys", "spec": "m1_fit.py::features"}
        mp = os.path.join(HERE, "frozen_model.json")
        json.dump(meta, open(mp, "w"), indent=1)
        with open(os.path.join(HERE, "FREEZE_SHA256.txt"), "w") as fh:
            for p_ in (path, mp, os.path.abspath(__file__), os.path.join(HERE, "m1_capture.py")):
                fh.write(f"{hashlib.sha256(open(p_, 'rb').read()).hexdigest()}  {os.path.basename(p_)}\n")
        say(f"\n## Frozen: variant ({best}) {which}, fitted on all 212 -> frozen_model.npz + frozen_model.json + FREEZE_SHA256.txt")
    with open(OUT, "w") as fh:
        fh.write("\n".join(LINES) + "\n")
    print(f"({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
