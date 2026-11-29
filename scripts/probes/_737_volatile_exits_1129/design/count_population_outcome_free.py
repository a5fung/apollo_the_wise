#!/usr/bin/env python3
"""#737 design - OUTCOME-FREE population counts for docs/analysis/volatile_breakout_exits_prereg_DRAFT_2026-11-29.md.

READS ONLY the stage-1f feature table of the breakout big-winner study (features knowable at D / at the cross of the level on E;
sha256 asserted by s2lib) and, for the entry facts, FOUR columns of the stage-1e events parquet: level, adr20, close(D), open(E).
It does NOT read high(E), low(E), close(E), any bar after E, any outcome file (stage3 / stage7 *_outcomes*), or any row dated after
2024-12-31 (asserted by s2lib.load). It prints counts and entry / stop-width facts known at the fill. No R, no return.

Thirds: the study's own (s2lib.assign_thirds within (era, month), groups under 6 events not assigned). The combination: as
s7_check.py K3 / s3 - equal-weight mean of within-(era, month) percentile ranks of f01 (high), f02 (low), f04 (high), f09 (high),
on events scored on all four, built SEPARATELY on the discovery rows and on the check rows (as the study did).
Asserts the stage-7 check layout (f01 2105/2088/2070, combo 2014/1996/1977) so the thirds here ARE the study's.
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1] / "_breakout_winner_study_1124"
sys.path.insert(0, str(STUDY / "stage2"))
import s2lib as L                                      # noqa: E402

EMBARGO = "2020-10-06"                                 # the study's: last E whose 60-session window ends inside 2020
DIR = {"f01": 1, "f02": -1, "f04": 1, "f09": 1}
OUT = []


def P(s=""):
    print(s, flush=True); OUT.append(s)


def combo(X):
    m = np.ones(len(X), bool)
    for f in DIR:
        m &= X[f].notna().to_numpy()
    acc = np.zeros(len(X))
    sub = X[m]
    for f, d in DIR.items():
        pr = np.full(len(X), np.nan)
        g = sub.groupby(["era", "month"], sort=False)[f]
        pr[np.flatnonzero(m)] = ((g.rank(method="average") - 0.5) / g.transform("size")).to_numpy()
        acc += pr if d > 0 else 1.0 - pr
    return np.where(m, acc / 4, np.nan)


def thirds(X, col):
    return L.assign_thirds(X[col].to_numpy(float), [X.era.to_numpy(), X.month.to_numpy()], L.MIN_MONTH)


T = L.load()
K, D, C = L.kept_events(T)
for X in (D, C):
    X["combo"] = combo(X)
    X["t_f01"] = thirds(X, "f01")
    X["t_combo"] = thirds(X, "combo")
lay = lambda X, c: tuple(int((X[c] == q).sum()) for q in (0, 1, 2))
assert lay(C, "t_f01") == (2105, 2088, 2070), lay(C, "t_f01")
assert lay(C, "t_combo") == (2014, 1996, 1977), lay(C, "t_combo")
assert lay(D, "t_f01") == (1793, 1775, 1762), lay(D, "t_f01")
P("# #737 population counts - OUTCOME-FREE (feature table + level / adr20 / close(D) / open(E) only)")
P("thirds asserted equal to the study's: check f01 2105/2088/2070, check combo 2014/1996/1977, discovery f01 1793/1775/1762")
P(f"discovery combo layout (bottom/middle/top): {lay(D, 't_combo')}; not assigned f01 {int((D.t_f01 < 0).sum())}, combo {int((D.t_combo < 0).sum())}")
P(f"check     not assigned: f01 {int((C.t_f01 < 0).sum())}, combo {int((C.t_combo < 0).sum())}")

EV = pd.read_parquet("/Users/alvinfung/apollo_data/cb702/bws1124_events_postdrop.parquet",
                     columns=["era", "ci", "ticker", "D", "E", "level", "adr20", "close", "oE"])
assert EV.E.max() <= "2024-12-31"


def facts(X):
    Y = X.merge(EV, on=["era", "ci", "ticker", "D", "E"], how="left", validate="1:1")
    assert Y.level.notna().all()
    return Y


D, C = facts(D), facts(C)
D["half"] = np.where(D.E <= "2019-12-31", "2017-19", np.where(D.E <= EMBARGO, "2020 to 10-06", "2020 after 10-06 (embargoed OUT)"))
C["half"] = np.where(C.era == "A", "era A 2021-22Q1", "era B 2022Q2-24")


def block(X, name, tcol):
    P("")
    P(f"## {name}")
    P(f"{'slice':34s} {'all':>6s} {'VOL(top)':>9s} {'REST':>6s} {'unassg':>6s} | VOL: tickers  E-days  months  gap-open%  medADR%  p10ADR%  p90ADR%  | REST medADR%")
    for h in list(dict.fromkeys(X.half)) + ["ALL"]:
        S = X if h == "ALL" else X[X.half == h]
        V, R = S[S[tcol] == 2], S[S[tcol].isin([0, 1])]
        gap = 100 * (V.oE > V.level).mean() if len(V) else float("nan")
        P(f"{h:34s} {len(S):6d} {len(V):9d} {len(R):6d} {int((S[tcol] < 0).sum()):6d} | {V.ticker.nunique():12d} {V.E.nunique():7d} {V.month.nunique():7d} "
          f"{gap:9.1f} {100 * V.adr20.median():8.2f} {100 * V.adr20.quantile(.1):8.2f} {100 * V.adr20.quantile(.9):8.2f}  | {100 * R.adr20.median():8.2f}")
    for y, S in X.groupby(X.E.str[:4]):
        P(f"   year {y}: all {len(S)}, VOL {int((S[tcol] == 2).sum())}, REST {int(S[tcol].isin([0, 1]).sum())}")


for X, nm in ((D, "DISCOVERY (choose set candidates)"), (C, "CHECK 2021-24 (confirm set candidate)")):
    block(X, f"{nm} - population 1: f01 daily range (ADR20), top third vs the rest", "t_f01")
    block(X, f"{nm} - population 2: the combination (f01, f02, f04, f09), top third vs the rest", "t_combo")
    a, b = X.t_f01 == 2, X.t_combo == 2
    P(f"   overlap: in both top thirds {int((a & b).sum())}; f01-top only {int((a & ~b).sum())}; combo-top only {int((~a & b).sum())}")
    P(f"   events per ticker in the f01 top third: max {int(X[a].ticker.value_counts().max())}, tickers with >= 3: {int((X[a].ticker.value_counts() >= 3).sum())}")
    V = X[a]
    P(f"   f01 top third, events per E-day: median {V.groupby('E').size().median():.0f}, max {V.groupby('E').size().max()}; per month: min {V.groupby('month').size().min()}, median {V.groupby('month').size().median():.0f}, max {V.groupby('month').size().max()}")
    P(f"   close(D) to level, f01 top third: level above close(D) by median {100 * (V.level / V.close - 1).median():.2f}% (a D-side fact)")

P("")
P("## Composition (D-side facts; a surprising trait here is an alarm, not a finding)")
for X, nm in ((D[D.E <= EMBARGO], "choose"), (C, "confirm")):
    for tc, pn in (("t_f01", "f01"), ("t_combo", "combo")):
        V, R = X[X[tc] == 2], X[X[tc].isin([0, 1])]
        P(f"   {nm:7s} {pn:5s} VOL n = {len(V)}: median raw price ${V.f02.median():.2f} (under $5: {100 * (V.f02 < 5).mean():.0f}%, NULL {int(V.f02.isna().sum())}), first break after 10 quiet sessions {100 * V.first10.mean():.0f}%, "
          f"common stock {100 * (V.sectype == 'CS').mean():.0f}%, lowest ADR20 in the third {100 * V.adr20.min():.2f}% | REST n = {len(R)}: median price ${R.f02.median():.2f} (under $5: {100 * (R.f02 < 5).mean():.0f}%), first break {100 * R.first10.mean():.0f}%")
De = D[D.E <= EMBARGO]
P("")
P(f"## Choose set as proposed: discovery with E <= {EMBARGO}")
for tc, nm in (("t_f01", "f01"), ("t_combo", "combo")):
    P(f"   {nm}: VOL {int((De[tc] == 2).sum())}, REST {int(De[tc].isin([0, 1]).sum())}, unassigned {int((De[tc] < 0).sum())}; of VOL, 2017-19 {int(((De[tc] == 2) & (De.E <= '2019-12-31')).sum())} / 2020 {int(((De[tc] == 2) & (De.E > '2019-12-31')).sum())}")
# month layout files for the power simulation (counts only)
for X, tag in ((De, "choose"), (C, "confirm")):
    for tc, nm in (("t_f01", "f01"), ("t_combo", "combo")):
        g = X.assign(vol=(X[tc] == 2).astype(int), rest=X[tc].isin([0, 1]).astype(int)).groupby(["era", "month"])[["vol", "rest"]].sum().reset_index()
        g.to_csv(HERE / f"layout_{tag}_{nm}.tsv", sep="\t", index=False)
P("")
P("month layouts written: layout_{choose,confirm}_{f01,combo}.tsv (era, month, n VOL, n REST) - counts only")
(HERE / "count_population_outcome_free.txt").write_text("\n".join(OUT) + "\n")
