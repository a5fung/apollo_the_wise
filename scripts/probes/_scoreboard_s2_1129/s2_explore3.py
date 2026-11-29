#!/usr/bin/env python3
"""S2 — fit-year exploration 3: one-knob composites on the live score, by fold, with the night-clustered interval. 2017-20 only."""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s2_core as C
from s2_explore2 import prep, M, folds

def main():
    base, nights = prep()
    fd = folds(base)
    b0 = M(base, nights, C.b0_score)
    ci = base.ci.to_numpy()
    print(f"B0 top5 {int((b0<=5).sum())}/{len(b0)} top10 {int((b0<=10).sum())} | by fold {[int((b0[fd==j]<=5).sum()) for j in range(5)]}")
    comps = {"narrow": ["x_narrow"], "ema21": ["f_vs_ema21_adr"], "narrow+ema21": ["x_narrow", "f_vs_ema21_adr"],
             "narrow+ema21+rs1m": ["x_narrow", "f_vs_ema21_adr", "f_rs_1m"],
             "narrow+ema21+rs1m+spread": ["x_narrow", "f_vs_ema21_adr", "f_rs_1m", "f_spread10_adr"],
             "narrow+ema21+spread": ["x_narrow", "f_vs_ema21_adr", "f_spread10_adr"],
             "narrow+spread": ["x_narrow", "f_spread10_adr"]}
    for name, cols in comps.items():
        print(f"\n-- live score - lam x mean({' , '.join(cols)}) --")
        for lam in (0.25, 0.5, 0.75, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8):
            r = M(base, nights, lambda n, cols=cols, lam=lam: np.nan_to_num(n.pm.to_numpy(), nan=-30) - lam * n[cols].to_numpy(float).mean(axis=1))
            p, lo, hi = C.cluster_boot_diff(ci, b0 <= 5, r <= 5, 5000, 2)
            s = C.summarize(r)
            print(f"  lam {lam:4.2f}: top5 {s['top5']:3d} ({s['share5']:.3f}) top10 {s['top10']:3d} median {s['median']:.0f} | diff vs B0 {p*100:+.1f} pts (95% {lo*100:+.1f} .. {hi*100:+.1f}) "
                  f"| by fold {[int((r[fd==j]<=5).sum()) for j in range(5)]} | gained {int(((r<=5)&(b0>5)).sum())} lost {int(((r>5)&(b0<=5)).sum())}")

if __name__ == "__main__":
    main()
