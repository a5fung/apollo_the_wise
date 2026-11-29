#!/usr/bin/env python3
"""S2 — fit-year exploration 2: what carries signal BEYOND the live score, and simple one-knob variants. 2017-20 only."""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s2_core as C
from s2_explore import fit_buys_table, CAP
from agents.market_intelligence import breakout_v1_pick_model as pm
from agents.market_intelligence import breakout_v1_list as bl

def prep():
    df = pd.read_parquet(CAP); assert (df.E <= "2020-12-31").all()
    df = df[df.buy_night].copy()
    bt = fit_buys_table(df, C.load_buys())
    base = bt[bt.state.isin(["narrow_fired", "narrow_not_fired"])].reset_index(drop=True)
    nights = {ci: g.reset_index(drop=True) for ci, g in df.groupby("ci")}
    for ci, n in nights.items():
        nar = n.narrow.to_numpy()
        # extra within-night ranks (over the WHOLE list, like the model's) for inputs the model does not read
        n["x_narrow"] = pd.Series(n.narrow_ratio.astype(float)).rank(pct=True).fillna(0.5).to_numpy()   # unscored chart = middle
        n["x_rs_best"] = n.rs_best.rank(pct=True).to_numpy()
        n["x_close"] = n.close.rank(pct=True).to_numpy()
        n["x_dist_pct"] = (n.level / n.close - 1).rank(pct=True).to_numpy()
        for f in pm.PCT_FEATURES:
            n["f_" + f] = n["f_" + f].astype(float).fillna(0.5)
            v = n["in_" + f].astype(float)
            r = v[nar].rank(pct=True)
            n["n_" + f] = 0.5
            n.loc[nar, "n_" + f] = r.fillna(0.5).to_numpy()
        n["f_first_base"] = n.in_first_base.astype(float).fillna(0.0)
        n["n_first_base"] = n["f_first_base"]
        n["pm"] = n.pick_score.astype(float)
    return base, nights

def M(base, nights, fn, mask=None):
    b = base if mask is None else base[mask]
    r = np.array([C.rank_among_eligible(nights[c], t, fn(nights[c])) for c, t in zip(b.ci, b.ticker)])
    return r

def fmt(r): s = C.summarize(r); return f"top5 {s['top5']:3d}/{s['n']} ({s['share5']:.3f}) top10 {s['top10']:3d} ({s['share10']:.3f}) median {s['median']:.0f}"

def clogit_data(base, nights, cols):
    """Per buy: X of the choice set (the buy + the night's eligible names), y index 0 = the buy."""
    sets = []
    for c, t in zip(base.ci, base.ticker):
        n = nights[c]
        me = n.ticker.to_numpy() == t
        el = (n.narrow & n.fired).to_numpy() & ~me
        X = np.vstack([n.loc[me, cols].to_numpy(float), n.loc[el, cols].to_numpy(float)])
        off = np.r_[n.loc[me, "pm"].to_numpy(float), n.loc[el, "pm"].to_numpy(float)]
        sets.append((X, np.nan_to_num(off, nan=-30.0)))
    return sets

def clogit_fit(sets, l2, use_offset, k):
    """Newton's method on the L2-penalised conditional logit (convex; k <= 17)."""
    w = np.zeros(k)
    def parts(w):
        tot, g, H = 0.0, np.zeros(k), np.zeros((k, k))
        for X, off in sets:
            z = X @ w + (off if use_offset else 0.0)
            z = z - z.max(); p = np.exp(z); p /= p.sum()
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
    return w, f


def folds(base, k=5):
    """Night-blocked folds, contiguous in time: nights sorted, cut into k blocks of ~equal BUY count."""
    order = base.sort_values("ci").ci.to_numpy()
    cuts = [order[int(len(order) * j / k)] for j in range(1, k)]
    return np.searchsorted(cuts, base.ci.to_numpy(), side="right")

def main():
    base, nights = prep()
    print(f"base buys {len(base)} on {base.ci.nunique()} nights")
    b0 = M(base, nights, C.b0_score); print("B0                         ", fmt(b0))
    print("pm score direct            ", fmt(M(base, nights, lambda n: n.pm.to_numpy())))
    print("dollar volume              ", fmt(M(base, nights, lambda n: n.dollar_vol20.to_numpy(float))))
    # PM recomputed with ranks inside the narrow names
    co = np.array(pm.COEF); F = list(pm.FEATURES)
    print("pm, ranks inside narrow    ", fmt(M(base, nights, lambda n: n[["n_" + f for f in F]].to_numpy(float) @ co)))
    print("\n-- signal beyond the live score: one-feature conditional logit WITH the live score as offset (choice set = the buy + the night's eligible names) --")
    cand = ["f_" + f for f in F] + ["x_narrow", "x_rs_best", "x_close", "x_dist_pct"]
    rows = []
    for c in cand:
        sets = clogit_data(base, nights, [c])
        w, f1 = clogit_fit(sets, 0.0, True, 1)
        _, f0 = 0, sum(-np.log(np.exp(off - off.max())[0] / np.exp(off - off.max()).sum()) for _, off in sets)
        rows.append((c, w[0], 2 * (f0 - f1)))
    print(pd.DataFrame(rows, columns=["feature", "coef_beyond_pm", "LR_chi2_1df"]).sort_values("LR_chi2_1df", ascending=False).round(3).to_string(index=False))
    fd = folds(base)
    print("\nfold sizes (buys):", np.bincount(fd).tolist(), " fold nights:", [int(base.ci[fd == j].nunique()) for j in range(5)])
    print("B0 by fold top5:", [f"{int((b0[fd == j] <= 5).sum())}/{int((fd == j).sum())}" for j in range(5)])
    print("\n-- one-knob variants: live score + lam x (within-night rank of one input) --")
    for c in ["x_narrow", "f_dollar_vol20", "f_vs_ema21_adr", "f_dist_52w", "f_spread10_adr", "f_rs_1m", "f_rs_3m", "f_rs_6m", "f_dist_level", "x_close", "f_adr20", "f_since_low", "f_base_len", "f_depth_adr", "x_dist_pct"]:
        out = []
        for lam in (-4, -3, -2, -1.5, -1, -0.5, 0.5, 1, 1.5, 2, 3, 4):
            r = M(base, nights, lambda n, c=c, lam=lam: np.nan_to_num(n.pm.to_numpy(), nan=-30) + lam * n[c].to_numpy(float))
            out.append(f"{lam:+.1f}:{int((r <= 5).sum())}/{int((r <= 10).sum())}")
        print(f"  {c:16s} " + "  ".join(out))
    print("\n-- conditional-logit REFIT (no offset) on the eligible choice sets, night-blocked 5-fold OUT-OF-FOLD --")
    for name, cols in (("model's 16", ["f_" + f for f in F]), ("16 + narrow", ["f_" + f for f in F] + ["x_narrow"]),
                       ("16 ranks inside narrow", ["n_" + f for f in F]), ("16 inside narrow + narrow", ["n_" + f for f in F] + ["x_narrow"])):
        for l2 in (0.3, 1, 3, 10, 30):
            r = np.zeros(len(base))
            for j in range(5):
                tr, te = base[fd != j], base[fd == j]
                w, _ = clogit_fit(clogit_data(tr, nights, cols), l2, False, len(cols))
                r[fd == j] = M(te, nights, lambda n, w=w, cols=cols: n[cols].to_numpy(float) @ w)
            wall, _ = clogit_fit(clogit_data(base, nights, cols), l2, False, len(cols))
            rin = M(base, nights, lambda n, w=wall, cols=cols: n[cols].to_numpy(float) @ w)
            print(f"  {name:28s} l2 {l2:5.1f}  OOF {fmt(r)} | by fold {[int((r[fd == j] <= 5).sum()) for j in range(5)]} | in-sample {fmt(rin)}")
    print("\n-- offset refit (live score + correction terms), OOF --")
    for name, cols in (("narrow only", ["x_narrow"]), ("narrow + ema21 + 52w", ["x_narrow", "f_vs_ema21_adr", "f_dist_52w"]), ("all 16 + narrow as corrections", ["f_" + f for f in F] + ["x_narrow"])):
        for l2 in (1, 3, 10, 30, 100):
            r = np.zeros(len(base))
            for j in range(5):
                tr, te = base[fd != j], base[fd == j]
                w, _ = clogit_fit(clogit_data(tr, nights, cols), l2, True, len(cols))
                r[fd == j] = M(te, nights, lambda n, w=w, cols=cols: np.nan_to_num(n.pm.to_numpy(), nan=-30) + n[cols].to_numpy(float) @ w)
            print(f"  {name:28s} l2 {l2:5.1f}  OOF {fmt(r)} | by fold {[int((r[fd == j] <= 5).sum()) for j in range(5)]}")

if __name__ == "__main__":
    main()
