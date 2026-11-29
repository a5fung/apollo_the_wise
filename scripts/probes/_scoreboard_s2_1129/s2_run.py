#!/usr/bin/env python3
"""Breakout scoreboard row S2 — layer: SELECTION (docs/analysis/breakout_scoreboard.md; registration
docs/analysis/scoreboard_s2_ranking_fix_prereg_2026-11-29.md).

S2 asks ONE thing: does a changed ORDER of our live breakout list keep more of Qullamaggie's buys inside the first 5
of the night's eligible names than the live order (B0, the pick model) does? No trade is walked: no fill, stop, exit, R.
The list, the narrow reading and the trigger are the live modules, through S1's own driver (`s2_core.py`).

Stages
  fit         2017-2020 ONLY. Rebuilds our list on every night of his fit-year buys, prints B0's M, the three candidate
              families on their knob grids, the night-blocked folds, the pick, and the power estimate -> s2_fit.txt +
              s2_fit_buys.tsv. Asserts no night with E after 2020-12-31 is built.
  smoke-b     the three store paths the fit years never touch (era A after 2022-03-31; the sealed era-B copy with
              under 300 sessions; era B with full history), each on a night that holds NO buy of his: prints the
              list's size only. No buy is joined, no rank, no M.
  --dry-run   the pins, the self-test (B0's and the chosen ranking's 2017-20 M rebuilt from bars must equal the
              registered numbers), and the OUTCOME-FREE check-year counts (how many buys / windows exist in 2021-24,
              from the fixtures and the calendar). Builds NO check-year night.
  (no flag)   THE CHECK, ONCE: refuses (exit 2) BEFORE any check-year load unless every pin is under <!-- FREEZE -->
              in the registration, or if an output exists.

    python3 scripts/probes/_scoreboard_s2_1129/s2_run.py fit
    python3 scripts/probes/_scoreboard_s2_1129/s2_run.py --dry-run
    python3 scripts/probes/_scoreboard_s2_1129/s2_run.py
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import date

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import s2_core as C  # noqa: E402

REPO, A, S1 = C.REPO, C.A, C.S1
DOC = os.path.join(REPO, "docs", "analysis", "scoreboard_s2_ranking_fix_prereg_2026-11-29.md")
FIT_OUT = os.path.join(HERE, "s2_fit.txt")
FIT_BUYS = os.path.join(HERE, "s2_fit_buys.tsv")
DRY_OUT = os.path.join(HERE, "s2_dryrun.txt")
RUN_OUT = os.path.join(HERE, "s2_run.txt")
RUN_BUYS = os.path.join(HERE, "s2_run_buys.tsv")
STOPPED = os.path.join(HERE, "s2_run.STOPPED.txt")
SMOKE_OUT = os.path.join(HERE, "s2_smoke_b.txt")
SMOKE_NIGHT = "2024-06-12"
SMOKE_NIGHT_B_SHORT = "2022-11-10"      # 284 sessions into the era-B store; his two 2022-11-15 buys sit on a night with 287
SMOKE_NIGHT_A = "2022-06-14"            # era A, past v1_replay's 2022-03-31 seam

BOOT_DRAWS, BOOT_SEED = 10000, 1129
PASS_MIN_DIFF = 0.10            # the chosen ranking's top-5 share on 2021-24 minus B0's, in share points
FOLDS = 5
# THE REGISTERED FIT-YEAR NUMBERS (2017-2020; `fit` printed them, the dry run and the real run must rebuild them)
REG = {"fit_buys": 462, "base_n": 212, "nights": 130,
       "b0": {"top5": 97, "top10": 133, "median": 6.0},
       "chosen": {"top5": 108, "top10": 141, "median": 5.0}}

PIN_FILES = {
    **{k: os.path.join(REPO, v) for k, v in S1.LIVE.items() if k != "anchor_module"},   # the anchor's replay engine is not used: no trade is walked
    "s1_module": C.S1_PATH,
    "s2_core": os.path.join(HERE, "s2_core.py"),
    "s2_module": os.path.abspath(__file__),
    "buys_dated": C.BUYS_DATED,
    "buys_widened": C.BUYS_WIDE,
    "etv_names": os.path.join(REPO, "tests", "fixtures", "breakout_v1_parity", "etv_names_2026-10-28.tsv"),
    "store_A_daily": "/Users/alvinfung/apollo_data/cb702_pre_v2/daily_closes_all.csv.gz",
    "store_A_raw_close": "/Users/alvinfung/apollo_data/cb702_pre_v2/daily_raw_close.csv.gz",
    "store_A_types": "/Users/alvinfung/apollo_data/cb702_pre_v2/small_pulls.psv",
    "store_A_symbol_guard": "/Users/alvinfung/apollo_data/cb702_pre_v2/symbol_guard.tsv",
    "sic_A": S1.SIC,
    "store_B_sealed_daily": C.SEALED_B,
    "store_B_splits": "/Users/alvinfung/apollo_data/cb702/cb702_splits.psv",
    "store_B_types": "/Users/alvinfung/apollo_data/cb702/small_pulls.psv",
    "sic_B": C.SIC_B,
    "fit_numbers": FIT_OUT,
}


def pins() -> dict:
    p = {k: (A.sha(v) if os.path.exists(v) else "MISSING") for k, v in PIN_FILES.items()}
    p["doc_body"] = A.doc_body_sha(DOC) if os.path.exists(DOC) else "MISSING"
    return p


def print_pins(say) -> list:
    p = pins()
    say("\n## Pins (sha256) — every value below goes under `<!-- FREEZE -->` in the registration before the real run")
    for k, v in p.items():
        say(f"- {k}: {v}")
    txt = open(DOC).read() if os.path.exists(DOC) else ""
    tail = txt.split(A.FREEZE_MARKER, 1)[1] if A.FREEZE_MARKER in txt else ""
    miss = [k for k, v in p.items() if v not in tail]
    say(f"- freeze record: {'every pin above is written under the FREEZE marker' if not miss else 'NOT YET under the FREEZE marker: ' + ', '.join(miss)}")
    return miss


# ═════════════════════════════════════════════════════════════════════════════════════════════
# buys x nights -> the per-buy table
# ═════════════════════════════════════════════════════════════════════════════════════════════
def buy_table(buys: list, need: dict, df: pd.DataFrame, era: str) -> tuple:
    """One row per buy of `need` (its chosen night, ranking-free) + {ci: that night's list} for this era's capture."""
    d = df[df.era == era] if len(df) else df
    nights = {int(ci): g.reset_index(drop=True) for ci, g in d.groupby("ci")} if len(d) else {}
    tabs = {ci: {r["ticker"]: r for r in g[["ticker", "narrow", "fired"]].to_dict("records")} for ci, g in nights.items()}
    rows = []
    for bi, cis in need.items():
        b = buys[bi]
        ci, state = C.choose_night(tabs, b["ticker"], cis)
        rows.append({**b, "era": era, "ci": ci, "state": state, "n_window_nights": len(cis)})
    return rows, nights


def rank_base(bt: pd.DataFrame, nights_by_era: dict, scorers: dict) -> pd.DataFrame:
    """The metric's base = the buys on our list AND narrow on their night; one rank column per scorer."""
    base = bt[bt.state.isin(["narrow_fired", "narrow_not_fired"])].copy().reset_index(drop=True)
    base["ci"] = base.ci.astype(int)
    for name, fn in scorers.items():
        base["r_" + name] = [C.rank_among_eligible(nights_by_era[e][c], t, fn(nights_by_era[e][c]))
                             for e, c, t in zip(base.era, base.ci, base.ticker)]
    base["n_eligible"] = [int((nights_by_era[e][c].narrow & nights_by_era[e][c].fired).sum()) for e, c in zip(base.era, base.ci)]
    base["D"] = [nights_by_era[e][c].D.iloc[0] for e, c in zip(base.era, base.ci)]
    return base


SCORERS = {"b0": C.b0_score, "chosen": lambda n: C.quiet_score(n, C.LAMBDA)}


def m_line(r) -> str:
    s = C.summarize(r)
    if not s["n"]:
        return "n 0"
    return (f"n {s['n']} | top 5: {s['top5']} ({s['share5'] * 100:.1f}%) | top 10: {s['top10']} ({s['share10'] * 100:.1f}%) | "
            f"median rank {s['median']:.0f}")


def diff_line(base: pd.DataFrame, a: str = "r_b0", b: str = "r_chosen") -> tuple:
    p, lo, hi = C.cluster_boot_diff(base.D.to_numpy(), (base[a] <= C.SLOTS).to_numpy(), (base[b] <= C.SLOTS).to_numpy(),
                                    BOOT_DRAWS, BOOT_SEED)
    return p, lo, hi, (f"{p * 100:+.1f} points (night-clustered paired 95%: {lo * 100:+.1f} .. {hi * 100:+.1f}; "
                       f"{base.D.nunique()} nights, {BOOT_DRAWS} draws, seed {BOOT_SEED})")


def build_fit(say, workers: int = 6):
    ver = C.assert_live_version()
    buys = C.load_buys()
    assert len(buys) == 757 and C.load_buys.dropped == 0, (len(buys), C.load_buys.dropped)
    fit = [b for b in buys if b["part"] == "fit"]
    assert len(fit) == REG["fit_buys"]
    ctx = C.ctx_a()
    need = C.nights_needed(fit, ctx.cal_iso, "A")
    assert len(need) == len(fit)
    cis = sorted({c for v in need.values() for c in v})
    assert all(ctx.cal_iso[c + 1] <= "2020-12-31" for c in cis), "a fit night has its breakout day after 2020"
    df = C.build_nights(ctx, cis, workers)
    assert (df.E <= "2020-12-31").all()
    rows, nights = buy_table(fit, need, df, "A")
    bt = pd.DataFrame(rows)
    say(f"- live version {ver}; his buys 757 (269 dated + 488 widened; dropped at read for a 2025+ date: 0); fit-year buys "
        f"{len(fit)}; their nights built {len(cis)} (every breakout day <= 2020-12-31); list rows {len(df):,}")
    return buys, ctx, bt, {"A": nights}, df


def score_buys(part: list, ctx_a, get_ctx_b, workers: int = 6) -> tuple:
    """THE scoring path, for any set of buys: their nights on the store that serves each (era A to the seam, the sealed
    era-B copy after it), the ranking-free night per buy, then the rank under every scorer. -> (bt, base, nights by era).
    The dry run exercises it on the FIT buys (none needs era B: `get_ctx_b` is then never called); the check calls it
    on the CHECK buys."""
    need_a = C.nights_needed(part, ctx_a.cal_iso, "A")
    df_a = C.build_nights(ctx_a, sorted({c for v in need_a.values() for c in v}), workers)
    rows, nights_a = buy_table(part, need_a, df_a, "A")
    NB = {"A": nights_a, "B": {}}
    late = [i for i, b in enumerate(part) if i not in need_a]
    if late:
        ctx_b = get_ctx_b()
        need_b = C.nights_needed(part, ctx_b.cal_iso, "B")
        assert sorted(need_b) == late, "a buy is served by neither store (or by both)"
        df_b = C.build_nights(ctx_b, sorted({c for v in need_b.values() for c in v}), workers)
        rows_b, NB["B"] = buy_table(part, need_b, df_b, "B")
        rows += rows_b
        assert all(e < C.SEAL_ISO for e in df_b.E)
    assert len(rows) == len(part)
    bt = pd.DataFrame(rows)
    return bt, rank_base(bt, NB, SCORERS), NB


def selftest_fit(say, base: pd.DataFrame) -> bool:
    got = {k: C.summarize(base["r_" + k]) for k in ("b0", "chosen")}
    ok = len(base) == REG["base_n"] and base.D.nunique() == REG["nights"]
    for k in ("b0", "chosen"):
        ok = ok and all(got[k][f] == REG[k][f] for f in ("top5", "top10", "median"))
    say(f"- SELF-TEST (2017-20 rebuilt from bars through the live code): base {len(base)} buys on {base.D.nunique()} nights "
        f"(registered {REG['base_n']} / {REG['nights']}); B0 {m_line(base.r_b0)} (registered top 5 {REG['b0']['top5']}, top 10 "
        f"{REG['b0']['top10']}, median {REG['b0']['median']:.0f}); chosen {m_line(base.r_chosen)} (registered top 5 "
        f"{REG['chosen']['top5']}, top 10 {REG['chosen']['top10']}, median {REG['chosen']['median']:.0f}) -> "
        f"{'REPRODUCES' if ok else 'DOES NOT REPRODUCE'}")
    return ok


# ═════════════════════════════════════════════════════════════════════════════════════════════
# STAGE fit — 2017-2020 only
# ═════════════════════════════════════════════════════════════════════════════════════════════
def _clogit_fit(sets: list, l2: float, k: int) -> np.ndarray:
    """Newton's method on the L2-penalised conditional logit (the buy against its night's eligible names)."""
    w = np.zeros(k)

    def parts(w):
        tot, g, H = 0.0, np.zeros(k), np.zeros((k, k))
        for X in sets:
            z = X @ w
            z = z - z.max()
            p = np.exp(z)
            p /= p.sum()
            tot -= np.log(p[0] + 1e-300)
            m = p @ X
            g -= X[0] - m
            H += (X * p[:, None]).T @ X - np.outer(m, m)
        return tot + 0.5 * l2 * w @ w, g + l2 * w, H + (l2 + 1e-9) * np.eye(k)
    f, g, H = parts(w)
    for _ in range(50):
        step = np.linalg.solve(H, g)
        t = 1.0
        while True:
            f2, g2, H2 = parts(w - t * step)
            if f2 <= f + 1e-12 or t < 1e-6:
                break
            t /= 2
        w = w - t * step
        done = abs(f - f2) < 1e-9
        f, g, H = f2, g2, H2
        if done:
            break
    return w


def stage_fit() -> int:
    from agents.market_intelligence import breakout_v1_pick_model as pm
    say = A.Say()
    t0 = time.time()
    say("# Scoreboard S2 — FIT YEARS ONLY (2017-2020). No night with a breakout day after 2020-12-31 is built or read.")
    buys, ctx, bt, NB, df = build_fit(say)
    nights = NB["A"]
    say("\n## His fit-year buys against our list (n = 462)")
    for ln in A.table(["set", "n", "on list, narrow, fired", "on list, narrow, not fired", "on list, not narrow", "not on our list"],
                      [[s, len(d), int((d.state == "narrow_fired").sum()), int((d.state == "narrow_not_fired").sum()),
                        int((d.state == "listed_not_narrow").sum()), int((d.state == "not_listed").sum())]
                       for s, d in list(bt.groupby("set")) + [("all", bt)]]):
        say(ln)
    scorers = dict(SCORERS)
    scorers["dv"] = lambda n: n.dollar_vol20.to_numpy(dtype=float)
    scorers["os"] = lambda n: n.order_score.to_numpy(dtype=float)
    base = rank_base(bt, NB, scorers)
    base["r_b0_noE"] = [C.rank_among_narrow(nights[c], t, C.b0_score(nights[c])) for c, t in zip(base.ci, base.ticker)]
    base["r_chosen_noE"] = [C.rank_among_narrow(nights[c], t, SCORERS["chosen"](nights[c])) for c, t in zip(base.ci, base.ticker)]
    base["n_narrow"] = [int(nights[c].narrow.sum()) for c in base.ci]
    say(f"\n## B0 — the live order (the pick model) on 2017-20: M")
    say(f"- base = his buys on our list and narrow on their night: {len(base)} of {len(bt)}, on {base.D.nunique()} nights; "
        f"eligible names a night (narrow + fired): median {base.n_eligible.median():.0f}")
    say(f"- **B0: {m_line(base.r_b0)}**")
    rows = []
    for lbl, d in ([("all", base)] + [(f"set: {k}", d) for k, d in base.groupby("set")] + [(f"state: {k}", d) for k, d in base.groupby("state")]
                   + [(f"year {k}", d) for k, d in base.groupby("year")] + [("big winners", base[base.big == 1])]):
        s = C.summarize(d.r_b0)
        rows.append([lbl, s["n"], s["top5"], f"{s['share5'] * 100:.1f}%", s["top10"], f"{s['median']:.0f}", f"{d.n_eligible.median():.0f}"])
    for ln in A.table(["slice", "n", "B0 top 5", "share", "B0 top 10", "median rank", "eligible a night (median)"], rows):
        say(ln)
    say(f"- beside, the two backup orders on the same base: dollar volume top 5 {int((base.r_dv <= 5).sum())}, the order score "
        f"top 5 {int((base.r_os <= 5).sum())} (n = {len(base)})")
    s = C.summarize(base.r_b0_noE)
    say(f"- SENSITIVITY, no bar of E read (rank among ALL narrow list names, median {base.n_narrow.median():.0f} a night): B0 top 5 "
        f"{s['top5']} of {s['n']} ({s['share5'] * 100:.1f}%), median rank {s['median']:.0f}")

    # ── what separates his buys from the eligible names: signal BEYOND the live score ──
    def x_cols(n):
        X = {"q_narrow": np.nan_to_num(n.q_narrow.to_numpy(dtype=float), nan=0.5)}
        for f in pm.PCT_FEATURES:
            X["f_" + f] = np.nan_to_num(n["f_" + f].to_numpy(dtype=float), nan=0.5)
        X["f_first_base"] = np.nan_to_num(n.in_first_base.to_numpy(dtype=float), nan=0.0)
        return X
    XN = {c: x_cols(n) for c, n in nights.items()}

    def sets_for(b, cols):
        out = []
        for c, t in zip(b.ci, b.ticker):
            n = nights[c]
            me = n.ticker.to_numpy() == t
            el = (n.narrow & n.fired).to_numpy() & ~me
            M_ = np.column_stack([XN[c][k] for k in cols])
            out.append(np.vstack([M_[me], M_[el]]))
        return out
    say("\n## What separates his buys from the names B0 puts above them (2017-20)")
    say("Per input: the mean within-night rank (0..1) of his buys B0 leaves OUTSIDE the first 5, against the eligible names B0 "
        "ranks above them; and the pick model's own weight on it.")
    miss = base[base.r_b0 > 5]
    co = dict(zip(pm.FEATURES, pm.COEF))
    rows = []
    for k in ["q_narrow"] + ["f_" + f for f in pm.PCT_FEATURES]:
        me, ab = [], []
        for c, t in zip(miss.ci, miss.ticker):
            n = nights[c]
            i = n.ticker.to_numpy() == t
            el = (n.narrow & n.fired).to_numpy() & ~i & (n.rank_pm.to_numpy() < int(n.rank_pm[i].iloc[0]))
            me.append(float(XN[c][k][i][0]))
            if el.any():
                ab.append(float(XN[c][k][el].mean()))
        nm = k.replace("f_", "").replace("q_narrow", "narrow ratio (not a model input)")
        rows.append([nm, f"{co[k[2:]]:+.2f}" if k[2:] in co else "-", f"{np.mean(me):.3f}", f"{np.mean(ab):.3f}", f"{np.mean(me) - np.mean(ab):+.3f}"])
    rows.sort(key=lambda r: float(r[4]))
    for ln in A.table(["input", "pick-model weight", f"his missed buys (n = {len(miss)})", "the names above them", "difference"], rows):
        say(ln)
    say("- Reading: the names B0 puts above his buys are MORE extended (further over the 21-day EMA, stronger over 1-3 "
        "months, closer to the 52-week high) and less narrow. The model's weights on being extended are near zero or "
        "positive; nothing in it reads the narrow ratio.")

    # ── the three candidate families, one knob each ──
    fd_order = base.sort_values("ci").ci.to_numpy()
    cuts = [fd_order[int(len(fd_order) * j / FOLDS)] for j in range(1, FOLDS)]
    fold = np.searchsorted(cuts, base.ci.to_numpy(), side="right")
    b0hit = (base.r_b0 <= 5).to_numpy()
    say(f"\n## Candidates (2017-20; base n = {len(base)}; B0 top 5 = {int(b0hit.sum())}; {FOLDS} night-blocked folds in time order, "
        f"buys per fold {np.bincount(fold).tolist()}, B0 top 5 per fold {[int(b0hit[fold == j].sum()) for j in range(FOLDS)]})")
    fams = {"C1 narrow only": ("q_narrow",), "C2 narrow + EMA21 distance": ("q_narrow", "f_vs_ema21_adr")}
    grid = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0)
    for name, parts in fams.items():
        say(f"\n### {name}: the live score - knob x mean({', '.join(parts)})")
        rows = []
        for lam in grid:
            r = np.array([C.rank_among_eligible(nights[c], t, C.quiet_score(nights[c], lam, parts)) for c, t in zip(base.ci, base.ticker)])
            p, lo, hi = C.cluster_boot_diff(base.D.to_numpy(), b0hit, r <= 5, BOOT_DRAWS, BOOT_SEED)
            rn = np.array([C.rank_among_narrow(nights[c], t, C.quiet_score(nights[c], lam, parts)) for c, t in zip(base.ci, base.ticker)])
            rows.append([f"{lam:g}", len(r), int((r <= 5).sum()), f"{(r <= 5).mean() * 100:.1f}%", int((r <= 10).sum()), f"{np.median(r):.0f}",
                         f"{p * 100:+.1f}", f"{lo * 100:+.1f} .. {hi * 100:+.1f}", str([int((r[fold == j] <= 5).sum()) for j in range(FOLDS)]),
                         int(((r <= 5) & ~b0hit).sum()), int(((r > 5) & b0hit).sum()), int((rn <= 5).sum())])
        for ln in A.table(["knob", "n", "top 5", "share", "top 10", "median rank", "vs B0 (points)", "95% (night-clustered)", "top 5 per fold",
                           "buys gained", "buys lost", f"no-E reading: top 5 (B0 {int((base.r_b0_noE <= 5).sum())})"], rows):
            say(ln)
    cols3 = ["f_" + f for f in pm.PCT_FEATURES] + ["f_first_base", "q_narrow"]
    say(f"\n### C3 refit: a conditional logit of the buy against its night's eligible names, on the model's 16 inputs + the "
        f"narrow rank; knob = the L2 penalty. OUT-OF-FOLD (fitted on 4 folds, ranked on the 5th)")
    rows = []
    for l2 in (0.3, 1.0, 3.0, 10.0, 30.0):
        r = np.zeros(len(base), dtype=int)
        for j in range(FOLDS):
            w = _clogit_fit(sets_for(base[fold != j], cols3), l2, len(cols3))
            te = base[fold == j]
            r[fold == j] = [C.rank_among_eligible(nights[c], t, np.column_stack([XN[c][k] for k in cols3]) @ w) for c, t in zip(te.ci, te.ticker)]
        p, lo, hi = C.cluster_boot_diff(base.D.to_numpy(), b0hit, r <= 5, BOOT_DRAWS, BOOT_SEED)
        rows.append([f"{l2:g}", len(r), int((r <= 5).sum()), f"{(r <= 5).mean() * 100:.1f}%", int((r <= 10).sum()), f"{np.median(r):.0f}",
                     f"{p * 100:+.1f}", f"{lo * 100:+.1f} .. {hi * 100:+.1f}", str([int((r[fold == j] <= 5).sum()) for j in range(FOLDS)])])
    for ln in A.table(["L2", "n", "top 5 (out of fold)", "share", "top 10", "median rank", "vs B0 (points)", "95% (night-clustered)", "top 5 per fold"], rows):
        say(ln)
    say("- B0 itself was fitted on these same years, so B0's row is in-sample and C3's is out of fold: the comparison leans against C3.")

    say(f"\n## The pick: C2 at knob {C.LAMBDA:g}")
    say(f"- chosen: {m_line(base.r_chosen)}; B0: {m_line(base.r_b0)}")
    p, lo, hi, txt = diff_line(base)
    say(f"- chosen minus B0, top-5 share, 2017-20: {txt}")
    say(f"- top 5 per fold: chosen {[int((base.r_chosen[fold == j] <= 5).sum()) for j in range(FOLDS)]} vs B0 "
        f"{[int(b0hit[fold == j].sum()) for j in range(FOLDS)]}")
    s = C.summarize(base.r_chosen_noE)
    s0 = C.summarize(base.r_b0_noE)
    say(f"- **no-E sensitivity (rank among ALL narrow names, no bar of E read): chosen top 5 {s['top5']} of {s['n']} ({s['share5'] * 100:.1f}%), "
        f"median {s['median']:.0f} — WORSE than B0's {s0['top5']} ({s0['share5'] * 100:.1f}%), median {s0['median']:.0f}. The gain exists only among "
        f"the names that break out the next day.**")
    bw = base[base.big == 1]
    say(f"- big winners in the base (n = {len(bw)}): B0 top 5 {int((bw.r_b0 <= 5).sum())}, chosen top 5 {int((bw.r_chosen <= 5).sum())}")

    # ── power at the check-year size (fit-year data + fixture counts only) ──
    chk = [b for b in buys if b["part"] == "check"]
    exp_base = int(round(len(chk) * len(base) / len(bt)))
    k_fit = base.D.nunique()
    exp_nights = int(round(k_fit * exp_base / len(base)))
    rng = np.random.default_rng(BOOT_SEED)
    ids = base.D.unique()
    d5 = (base.r_chosen <= 5).to_numpy().astype(float) - b0hit.astype(float)
    per = pd.DataFrame({"D": base.D, "d": d5, "n": 1.0}).groupby("D").sum()
    wid = []
    for _ in range(2000):
        pick = rng.choice(len(ids), exp_nights, replace=True)
        sub = per.iloc[pick]
        w = rng.multinomial(exp_nights, np.full(exp_nights, 1.0 / exp_nights), size=400).astype(float)
        dd = (w @ sub.d.to_numpy()) / (w @ sub.n.to_numpy())
        wid.append((np.percentile(dd, 97.5) - np.percentile(dd, 2.5)) / 2)
    say(f"\n## Power (from 2017-20 data and fixture counts only; decides nothing)")
    say(f"- check-year buys in the fixtures: {len(chk)}; at the fit years' base rate ({len(base)} of {len(bt)}) that is about "
        f"{exp_base} buys on about {exp_nights} nights")
    say(f"- at that size the night-clustered 95% half-width of the paired difference is about {np.median(wid) * 100:.1f} points "
        f"(median of 2,000 resamples of fit-year nights). So an observed +10 points would clear zero; the fit-year gain "
        f"itself is {p * 100:+.1f} points — under the +10 the decision needs.")
    base.drop(columns=["sym"]).to_csv(FIT_BUYS, sep="\t", index=False)
    say.write(FIT_OUT)                                   # no timing line: the file is pinned and must rebuild byte-identical
    print(f"({time.time() - t0:.0f}s)", flush=True)
    return 0


# ═════════════════════════════════════════════════════════════════════════════════════════════
# STAGE smoke-b — the era-B path on a night that holds no buy
# ═════════════════════════════════════════════════════════════════════════════════════════════
def stage_smoke_b() -> int:
    """The three store paths the check will hit that the fit years never touch, each on a night that holds NO buy of
    his: the list's size only is printed. No buy is joined, no rank, no M."""
    say = A.Say()
    t0 = time.time()
    buys = C.load_buys()
    chk = [b for b in buys if b["part"] == "check"]
    say("# Scoreboard S2 — SMOKE: our live list on three check-year nights that hold no buy of his. Sizes only; no buy joined; no M.")

    def one(ctx, night, why):
        ci = ctx.cal_iso.index(night)
        E = ctx.cal_iso[ci + 1]
        assert C.era_of_night(night) == ctx.era
        assert not any(b["lo"] <= E <= b["hi"] for b in buys), f"the smoke night {night} holds a buy"
        rows = C.night_table(ctx, ci)
        say(f"- era {ctx.era}, night {night} (breakout day {E}; in no buy's window) — {why}: on our list {len(rows)}, of them narrow "
            f"{sum(r['narrow'] for r in rows)}, with a pick score {sum(r['pick_score'] is not None for r in rows)}; sessions in the "
            f"store to that night {ci + 1}")
    ctx = C.ctx_a()
    one(ctx, SMOKE_NIGHT_A, f"the era-A store past v1_replay's 2022-03-31 seam (S2's seam is {C.SEAM_A_LAST})")
    del ctx
    ctx = C.ctx_b()
    say(f"- sealed copy: every row's date < 2025-01-01 ({ctx.S.notes['rows_checked_lt_2025']:,} rows checked on the date column); "
        f"calendar {ctx.cal_iso[0]} .. {ctx.cal_iso[-1]} ({len(ctx.cal)} sessions); notes {ctx.S.notes}")
    one(ctx, SMOKE_NIGHT_B_SHORT, "era B with under 300 sessions of history")
    one(ctx, SMOKE_NIGHT, "era B with full history")
    need = C.nights_needed(chk, ctx.cal_iso, "B")
    say(f"- check-year buys the era-B store serves (night after {C.SEAM_A_LAST}): {len(need)}; sessions in the store on their "
        f"nights: {sorted(c + 1 for v in need.values() for c in v)} (the list loads 200, the pick model 300; with fewer the "
        f"window is what exists)")
    print(f"({time.time() - t0:.0f}s)", flush=True)
    say.write(SMOKE_OUT)
    return 0


# ═════════════════════════════════════════════════════════════════════════════════════════════
# the outcome-free check-year counts (fixtures + the era-A calendar only)
# ═════════════════════════════════════════════════════════════════════════════════════════════
def check_counts(say, buys: list, cal_iso_a: list) -> None:
    chk = [b for b in buys if b["part"] == "check"]
    say("\n## Check years 2021-2024 — OUTCOME-FREE counts (the fixtures and the calendar only; no night built, no list, no rank)")
    rows = []
    for y in range(C.CHECK_YEARS[0], C.CHECK_YEARS[1] + 1):
        d = [b for b in chk if b["year"] == y]
        rows.append([y, len(d), sum(b["set"] == "dated" for b in d), sum(b["set"] == "widened" for b in d)])
    rows.append(["all", len(chk), sum(b["set"] == "dated" for b in chk), sum(b["set"] == "widened" for b in chk)])
    for ln in A.table(["year", "his buys n", "dated", "widened"], rows):
        say(ln)
    in_a = [b for b in chk if b["hi"] <= cal_iso_a[-1]]
    nights_a = {e - 1 for b in in_a for e in C.window_sessions(cal_iso_a, b["lo"], b["hi"])}
    late = [b for b in chk if b["hi"] > cal_iso_a[-1]]
    assert all(b["set"] == "dated" for b in late)
    # every check buy is served by exactly one store (the one-shot run asserts the same; here from the calendar alone)
    need_a = C.nights_needed(chk, cal_iso_a, "A")
    assert len(need_a) == len(in_a) and all(chk[i]["hi"] <= cal_iso_a[-1] for i in need_a), (len(need_a), len(in_a))
    assert all(date.fromisoformat(b["lo"]).weekday() < 5 for b in late)
    say(f"- every era-A check buy has at least one window session in the era-A calendar: {len(need_a)} of {len(in_a)}")
    say(f"- candidate nights (every session of every window): {len(nights_a)} in the era-A store for {len(in_a)} buys; "
        f"{len(late)} dated buys after {cal_iso_a[-1]} (one night each, the sealed era-B copy): "
        + ", ".join(f"{b['ticker']} {b['lo']}" for b in late))
    out = [b for b in buys if b["part"] == "outside"]
    say(f"- buys outside 2017-2024: {len(out)}; buys dated 2025-01-01 or later: 0 (dropped at read, asserted)")


# ═════════════════════════════════════════════════════════════════════════════════════════════
# THE CHECK (once)
# ═════════════════════════════════════════════════════════════════════════════════════════════
def real_run(say) -> None:
    ver = C.assert_live_version()
    buys = C.load_buys()
    assert len(buys) == 757 and C.load_buys.dropped == 0
    ctx_a = C.ctx_a()
    say(f"- live version {ver}; his buys 757; dropped at read for a 2025+ date: 0")
    _bt_fit, base_fit, _nb = score_buys([b for b in buys if b["part"] == "fit"], ctx_a, C.ctx_b)
    say("\n## 2017-20 (fit years)")
    if not selftest_fit(say, base_fit):
        raise SystemExit("the fit-year numbers do not reproduce: the check is NOT run")
    # ---- from here on: the check years ----
    bt, base, NBc = score_buys([b for b in buys if b["part"] == "check"], ctx_a, C.ctx_b)
    report_check(say, bt, base, NBc, base_fit)
    base.drop(columns=["sym"]).to_csv(RUN_BUYS, sep="\t", index=False)


def report_check(say, bt: pd.DataFrame, base: pd.DataFrame, NBc: dict, base_fit: pd.DataFrame) -> bool:
    """Every check-year line and the decision. (Exercised once before the freeze on the FIT buys standing in for the
    check buys, output discarded: `s2_selfcheck_report.txt` records only that it ran.)"""
    say("\n## 2021-24 (check years) — run once")
    say(f"- his buys {len(bt)}: on our list and narrow {len(base)} (fired {int((base.state == 'narrow_fired').sum())}, not fired "
        f"{int((base.state == 'narrow_not_fired').sum())}), on the list but not narrow {int((bt.state == 'listed_not_narrow').sum())}, "
        f"not on our list {int((bt.state == 'not_listed').sum())}; nights {base.D.nunique()}; eligible a night median {base.n_eligible.median():.0f}")
    say(f"- era-B nights in the base: {int((base.era == 'B').sum())} buys; of them on a night with under 300 sessions in the store "
        f"{int(((base.era == 'B') & (base.ci + 1 < 300)).sum())}, under 252: {int(((base.era == 'B') & (base.ci + 1 < 252)).sum())}")
    say(f"- **B0 (the live order): {m_line(base.r_b0)}**")
    say(f"- **S2 (the chosen order): {m_line(base.r_chosen)}**")
    p, lo, hi, txt = diff_line(base)
    say(f"- **S2 minus B0, top-5 share: {txt}**")
    pf, lof, hif, txtf = diff_line(base_fit)
    say(f"- 2017-20: S2 minus B0 {txtf}")
    rows = []
    for lbl, d in ([(f"year {k}", d) for k, d in base.groupby("year")] + [(f"set: {k}", d) for k, d in base.groupby("set")]
                   + [(f"state: {k}", d) for k, d in base.groupby("state")] + [("big winners", base[base.big == 1])]):
        rows.append([lbl, len(d), int((d.r_b0 <= 5).sum()), int((d.r_chosen <= 5).sum()), int((d.r_b0 <= 10).sum()), int((d.r_chosen <= 10).sum()),
                     f"{d.r_b0.median():.0f}" if len(d) else "-", f"{d.r_chosen.median():.0f}" if len(d) else "-"])
    say("\nBeside, deciding nothing:")
    for ln in A.table(["slice", "n", "B0 top 5", "S2 top 5", "B0 top 10", "S2 top 10", "B0 median", "S2 median"], rows):
        say(ln)
    ne = {k: np.array([C.rank_among_narrow(NBc[e][c], t, fn(NBc[e][c])) for e, c, t in zip(base.era, base.ci, base.ticker)])
          for k, fn in SCORERS.items()}
    say(f"- no-E reading (rank among ALL narrow names of the night; deciding nothing): B0 top 5 {int((ne['b0'] <= 5).sum())}, S2 top 5 "
        f"{int((ne['chosen'] <= 5).sum())} (n = {len(base)}); median rank B0 {np.median(ne['b0']):.0f}, S2 {np.median(ne['chosen']):.0f}")
    not_worse = (base_fit.r_chosen <= 5).mean() >= (base_fit.r_b0 <= 5).mean()
    ok = (p >= PASS_MIN_DIFF) and (lo > 0) and not_worse
    say("\n## DECISION (the rule written before the run)")
    say(f"- top-5 share difference on 2021-24 >= +{PASS_MIN_DIFF * 100:.0f} points: {'yes' if p >= PASS_MIN_DIFF else 'NO'} ({p * 100:+.1f})")
    say(f"- the night-clustered 95% interval of the difference clear of zero: {'yes' if lo > 0 else 'NO'} ({lo * 100:+.1f} .. {hi * 100:+.1f})")
    say(f"- not worse than B0 on 2017-20: {'yes' if not_worse else 'NO'}")
    say(f"- **{'PASS — the next step (separate, registered) is ONE R row on the 236-call frame, with and without SOL' if ok else 'STOP — S2 is recorded as a stopped row; nothing ships'}**")
    return bool(ok)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("stage", nargs="?", choices=("fit", "smoke-b"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.stage == "fit":
        if os.path.exists(RUN_OUT) or os.path.exists(STOPPED):
            print("REFUSED: the check already happened; the fit numbers are frozen", file=sys.stderr)
            return 2
        return stage_fit()
    if a.stage == "smoke-b":
        return stage_smoke_b()
    say = A.Say()
    t0 = time.time()
    say(f"# Scoreboard S2 — {'DRY RUN (pins, the 2017-20 self-test, outcome-free 2021-24 counts; NO check-year night is built)' if a.dry_run else 'THE REGISTERED CHECK'}")
    say(f"# registration: {os.path.relpath(DOC, REPO)}")
    if a.dry_run:
        ver = C.assert_live_version()
        buys = C.load_buys()
        assert len(buys) == 757 and C.load_buys.dropped == 0
        ctx = C.ctx_a()
        fit = [b for b in buys if b["part"] == "fit"]
        assert all(b["hi"] <= "2020-12-31" for b in fit)

        def _no_b():
            raise AssertionError("the dry run must never load era B")
        _bt, base_fit, _nb = score_buys(fit, ctx, _no_b)             # the check's own scoring path, on the fit buys
        say(f"- live version {ver}; his buys 757 (dropped at read for a 2025+ date: 0); fit-year buys {len(fit)} scored through "
            f"`score_buys`, the function the check uses")
        ok = selftest_fit(say, base_fit)
        check_counts(say, buys, ctx.cal_iso)
        print_pins(say)
        say(f"\n## DRY RUN ends here: no check-year night was built, no check-year rank or share was computed. ({time.time() - t0:.0f}s)")
        say.write(DRY_OUT)
        return 0 if ok else 3
    # ---------------------------------------------------------------- THE CHECK: refusals come BEFORE any load
    if os.path.exists(RUN_OUT) or os.path.exists(STOPPED) or os.path.exists(RUN_BUYS):
        print("REFUSED: an output already exists (the check happens once)", file=sys.stderr)
        return 2
    miss = print_pins(say)
    if miss:
        say("REFUSED: the check needs every pin above under the FREEZE marker of the registration. Nothing was loaded.")
        print("\n".join(say.lines[-2:]), file=sys.stderr)
        return 2
    try:
        real_run(say)
    except BaseException:
        import traceback
        say("\nCRASHED (any number printed above is recorded as seen):\n" + traceback.format_exc())
        say.write(STOPPED)
        return 3
    say(f"\n({time.time() - t0:.0f}s)")
    say.write(RUN_OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
