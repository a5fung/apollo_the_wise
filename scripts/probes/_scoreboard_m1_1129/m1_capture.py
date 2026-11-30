#!/usr/bin/env python3
"""Scoreboard M1 — capture (2017-20 ONLY). Reuses S2's machinery (s2_core / s2_run): the fit-night list capture, the
ranking-free night per buy, the base. Adds ONE thing: per NARROW list row of a fit buy-night, the last 60 daily bars
ending the night D (never a bar after D). No outcome is read. No night with a breakout day after 2020-12-31 exists here.

    python3 scripts/probes/_scoreboard_m1_1129/m1_capture.py > m1_capture.console.txt 2>&1
Writes m1_bars.npz (h, l, c, v per row x 60, n bars, level in bar units, adr20), m1_rows.parquet, m1_base.parquet.
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
S2 = os.path.join(HERE, "..", "_scoreboard_s2_1129")
sys.path.insert(0, S2)
import s2_core as C  # noqa: E402
import s2_run as S2R  # noqa: E402

N_BARS = 60
FIT_LAST_E = "2020-12-31"


def main():
    buys = C.load_buys()
    assert len(buys) == 757 and C.load_buys.dropped == 0
    fit = [b for b in buys if b["part"] == "fit"]
    assert len(fit) == S2R.REG["fit_buys"] and all(b["hi"] <= FIT_LAST_E for b in fit)
    ctx = C.ctx_a()
    need = C.nights_needed(fit, ctx.cal_iso, "A")
    assert len(need) == len(fit)
    cis = sorted({c for v in need.values() for c in v})
    assert all(ctx.cal_iso[c + 1] <= FIT_LAST_E for c in cis)
    cap = pd.read_parquet(os.path.join(S2, "fit_nights_capture.parquet"))
    assert (cap.E <= FIT_LAST_E).all()
    df = cap[cap.ci.isin(cis)].reset_index(drop=True)
    assert df.ci.nunique() == len(cis) == 240 and len(df) == 89958, (df.ci.nunique(), len(df))
    rows, nights = S2R.buy_table(fit, need, df, "A")
    bt = pd.DataFrame(rows)
    base = S2R.rank_base(bt, {"A": nights}, {"b0": C.b0_score})
    n5 = int((base.r_b0 <= 5).sum())
    print(f"base {len(base)} buys on {base.D.nunique()} nights; B0 top 5 {n5}")
    assert len(base) == 212 and base.D.nunique() == 130 and n5 == 97
    keep = df[df.ci.isin(set(base.ci)) & df.narrow].reset_index(drop=True)
    D = ctx.S.D
    n = len(keep)
    H, L, Cl, V = (np.full((n, N_BARS), np.nan) for _ in range(4))
    nb = np.zeros(n, dtype=int)
    cdiff = np.zeros(n)
    max_ci = 0
    for j, (t, ci) in enumerate(zip(keep.ticker.to_numpy(), keep.ci.to_numpy())):
        k = D.tid[t]
        a, b = int(D.start[k]), int(D.stop[k])
        p = a + int(np.searchsorted(D.ci[a:b], ci))
        assert p < b and int(D.ci[p]) == ci, (t, ci)                 # the bar of night D exists
        lo = max(a, p - N_BARS + 1)
        m = p + 1 - lo
        assert int(D.ci[lo:p + 1].max()) == ci                        # nothing after D
        max_ci = max(max_ci, ci)
        H[j, -m:], L[j, -m:], Cl[j, -m:], V[j, -m:] = D.h[lo:p + 1], D.l[lo:p + 1], D.c[lo:p + 1], D.v[lo:p + 1]
        nb[j] = m
        cdiff[j] = D.c[p] / keep.close.iloc[j] - 1
    assert ctx.cal_iso[max_ci] <= "2020-12-30"
    print(f"rows (narrow, on the 130 base nights) {n:,}; short history (<60 bars) {int((nb < N_BARS).sum())}; min bars {nb.min()}")
    print(f"bar close vs the capture's close: max |rel diff| {np.abs(cdiff).max():.2e}")
    assert np.abs(cdiff).max() < 1e-6, "the list level is not in the bars' price units"
    np.savez_compressed(os.path.join(HERE, "m1_bars.npz"), h=H, l=L, c=Cl, v=V, nb=nb)
    keep.to_parquet(os.path.join(HERE, "m1_rows.parquet"), index=False)
    base.drop(columns=["sym"]).to_parquet(os.path.join(HERE, "m1_base.parquet"), index=False)
    print(f"latest bar read: {ctx.cal_iso[max_ci]}; eligible (narrow+fired) rows {int(keep.fired.sum()):,}")


if __name__ == "__main__":
    main()
