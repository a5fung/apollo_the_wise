#!/usr/bin/env python3
"""S2 — fit-year (2017-2020) exploration on the capture. No 2021+ row exists in the capture (asserted).
    python3 scripts/probes/_scoreboard_s2_1129/s2_explore.py > scripts/probes/_scoreboard_s2_1129/s2_explore.txt
"""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s2_core as C
CAP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fit_nights_capture.parquet")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 50); pd.set_option("display.max_rows", 200)

def fit_buys_table(df, buys):
    """One row per fit buy: its chosen night + state."""
    cal_iso = sorted(set(df.D) | set(df.E))
    tabs = {ci: {r["ticker"]: r for r in g.to_dict("records")} for ci, g in df.groupby("ci")}
    ci_of_E = df.drop_duplicates("ci").set_index("E").ci.to_dict()
    rows = []
    for b in buys:
        if b["part"] != "fit":
            continue
        cis = sorted(ci_of_E[e] for e in ci_of_E if b["lo"] <= e <= b["hi"])
        ci, state = C.choose_night(tabs, b["ticker"], cis)
        rows.append({**b, "ci": ci, "state": state, "n_nights": len(cis)})
    return pd.DataFrame(rows)

def main():
    df = pd.read_parquet(CAP)
    assert (df.E <= "2020-12-31").all()
    df = df[df.buy_night].copy()
    buys = C.load_buys()
    bt = fit_buys_table(df, buys)
    print("== fit buys by state ==")
    print(bt.groupby(["set", "state"]).size().unstack(fill_value=0))
    print(bt.groupby(["year", "state"]).size().unstack(fill_value=0))
    nights = {ci: g.reset_index(drop=True) for ci, g in df.groupby("ci")}
    base = bt[bt.state.isin(["narrow_fired", "narrow_not_fired"])].copy()
    base["r_b0"] = [C.rank_among_eligible(nights[c], t, C.b0_score(nights[c])) for c, t in zip(base.ci, base.ticker)]
    base["r_b0_noE"] = [C.rank_among_narrow(nights[c], t, C.b0_score(nights[c])) for c, t in zip(base.ci, base.ticker)]
    base["n_elig"] = [int((nights[c].narrow & nights[c].fired).sum()) for c in base.ci]
    base["n_narrow"] = [int(nights[c].narrow.sum()) for c in base.ci]
    for nm, s in (("r_dv", lambda n: n.dollar_vol20.to_numpy(float)), ("r_os", lambda n: n.order_score.to_numpy(float))):
        base[nm] = [C.rank_among_eligible(nights[c], t, s(nights[c])) for c, t in zip(base.ci, base.ticker)]
    print("\n== B0 M on fit years (base = on list + narrow on the chosen night) ==")
    def line(lbl, d):
        s = C.summarize(d.r_b0); s2 = C.summarize(d.r_b0_noE)
        print(f"  {lbl:28s} n {s['n']:4d} | top5 {s['top5']:3d} ({s['share5']:.3f}) top10 {s['top10']:3d} ({s['share10']:.3f}) median {s['median']:.0f} "
              f"| eligible/night median {d.n_elig.median():.0f} | no-E: top5 {s2['top5']} ({s2['share5']:.3f}) median {s2['median']:.0f} of {d.n_narrow.median():.0f} "
              f"| dollar-vol top5 {int((d.r_dv<=5).sum())} order-score top5 {int((d.r_os<=5).sum())}")
    line("all", base)
    for k, d in base.groupby("state"): line(k, d)
    for k, d in base.groupby("set"): line(k, d)
    for k, d in base.groupby("year"): line(str(k), d)
    line("big winners", base[base.big == 1])
    print(f"  nights (clusters): {base.ci.nunique()}")
    base.to_csv(os.path.join(C.HERE, "s2_fit_buys_b0.tsv"), sep="\t", index=False)

    # ── what separates his buys from the eligible names B0 ranks ABOVE them ──
    feats = [c for c in df.columns if c.startswith("f_")] + ["in_first_base"]
    recs = []
    for c, t, r in zip(base.ci, base.ticker, base.r_b0):
        n = nights[c]
        me = n[n.ticker == t].iloc[0]
        el = n[n.narrow & n.fired & (n.ticker != t)]
        above = el[el.rank_pm < me.rank_pm]
        # within-ELIGIBLE percentile of each raw input for the buy
        rec = {"ci": c, "ticker": t, "r_b0": r, "n_above": len(above), "n_el": len(el)}
        for f in feats:
            rec["me_" + f] = me[f]
            rec["ab_" + f] = above[f].astype(float).mean() if len(above) else np.nan
            pool = pd.concat([el[f], pd.Series([me[f]])]).astype(float)
            rec["pe_" + f] = float((pool.rank(pct=True)).iloc[-1])
        rec["me_narrow_ratio"] = me.narrow_ratio; rec["ab_narrow_ratio"] = above.narrow_ratio.astype(float).mean() if len(above) else np.nan
        pool = pd.concat([el.narrow_ratio, pd.Series([me.narrow_ratio])]).astype(float); rec["pe_narrow_ratio"] = float(pool.rank(pct=True).iloc[-1])
        recs.append(rec)
    sep = pd.DataFrame(recs)
    miss = sep[sep.r_b0 > 5]
    print(f"\n== separation: buys B0 ranks OUTSIDE the top 5 (n = {len(miss)}) vs the eligible names ranked above them ==")
    print("  feature (within-night rank the model reads) | coef | buy mean | above-names mean | diff | buy's pct inside the eligible set (all base buys / missed)")
    from agents.market_intelligence import breakout_v1_pick_model as pm
    co = dict(zip(pm.FEATURES, pm.COEF))
    out = []
    for f in feats + ["narrow_ratio"]:
        nm = f.replace("f_", "").replace("in_", "")
        out.append((nm, co.get(nm, float("nan")), miss["me_" + f].astype(float).mean(), miss["ab_" + f].mean(),
                    miss["me_" + f].astype(float).mean() - miss["ab_" + f].mean(), sep["pe_" + f].mean(), miss["pe_" + f].mean()))
    o = pd.DataFrame(out, columns=["feature", "coef", "buy", "above", "diff", "pct_in_elig_all", "pct_in_elig_missed"])
    print(o.round(3).to_string(index=False))
    sep.to_csv(os.path.join(C.HERE, "s2_fit_separation.tsv"), sep="\t", index=False)

if __name__ == "__main__":
    main()
