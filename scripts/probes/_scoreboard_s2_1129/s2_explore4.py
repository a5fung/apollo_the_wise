#!/usr/bin/env python3
"""S2 — fit-year exploration 4: the same one-knob families under BOTH eligibility readings (fired on E / every narrow name). 2017-20 only."""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s2_core as C
bt = pd.read_csv(os.path.join(C.HERE, "s2_fit_buys.tsv"), sep="\t")
df = pd.read_parquet(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fit_nights_capture.parquet")); assert (df.E <= "2020-12-31").all()
nights = {ci: g.reset_index(drop=True) for ci, g in df[df.buy_night].groupby("ci")}
for ci, n in nights.items():
    from agents.market_intelligence import breakout_v1_list as bl
    n["q_narrow"] = bl.pct_rank([None if pd.isna(x) else float(x) for x in n.narrow_ratio])
def both(fn):
    a = np.array([C.rank_among_eligible(nights[c], t, fn(nights[c])) for c, t in zip(bt.ci, bt.ticker)])
    b = np.array([C.rank_among_narrow(nights[c], t, fn(nights[c])) for c, t in zip(bt.ci, bt.ticker)])
    return a, b
a0, b0 = both(C.b0_score)
print(f"B0: fired-eligible top5 {int((a0<=5).sum())} top10 {int((a0<=10).sum())} | all-narrow top5 {int((b0<=5).sum())} top10 {int((b0<=10).sum())} top20 {int((b0<=20).sum())} median {np.median(b0):.0f}  (n {len(bt)})")
fams = {"narrow": ("q_narrow",), "ema21": ("f_vs_ema21_adr",), "narrow+ema21": ("q_narrow", "f_vs_ema21_adr"), "spread10": ("f_spread10_adr",),
        "narrow+spread10": ("q_narrow", "f_spread10_adr"), "rs_1m": ("f_rs_1m",), "dist_level(neg)": ("f_dist_level",)}
for name, parts in fams.items():
    print(f"-- live score - lam x mean{parts}")
    for lam in (-2, -1, 0.5, 0.75, 1, 1.5, 2, 3, 4, 5):
        a, b = both(lambda n: C.quiet_score(n, lam, parts))
        print(f"   lam {lam:5.2f}: fired-eligible top5 {int((a<=5).sum()):3d} top10 {int((a<=10).sum()):3d} | all-narrow top5 {int((b<=5).sum()):3d} top10 {int((b<=10).sum()):3d} top20 {int((b<=20).sum()):3d} median {np.median(b):.0f}")
