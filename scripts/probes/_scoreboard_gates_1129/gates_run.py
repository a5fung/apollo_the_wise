#!/usr/bin/env python3
import os, sys, json, time
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gates_core as GC
C = GC.C

def main():
    t0 = time.time()
    buys = C.load_buys()
    fit = [b for b in buys if b["part"] == "fit"]
    ctx = C.ctx_a()
    need = C.nights_needed(fit, ctx.cal_iso, "A")
    cap = pd.read_parquet(os.path.join(GC.S2, "fit_nights_capture.parquet"))
    assert (cap.E <= "2020-12-31").all()
    nights = {int(ci): g for ci, g in cap.groupby("ci")}
    tabs = {ci: {r["ticker"]: r for r in g[["ticker", "narrow", "fired", "narrow_ratio"]].to_dict("records")} for ci, g in nights.items()}
    rows, targets = [], []
    for bi, cis in need.items():
        b = fit[bi]
        ci0, state = C.choose_night(tabs, b["ticker"], cis)
        if state in ("not_listed", "listed_not_narrow"):
            targets.append((bi, cis, state))
        rows.append(state)
    from collections import Counter
    cnt = Counter(rows)
    print("S2 states on the capture:", dict(cnt), flush=True)
    assert cnt["not_listed"] == 179 and cnt["listed_not_narrow"] == 71, cnt
    cache = GC.NightCache(ctx)
    out = []
    for n, (bi, cis, state) in enumerate(targets):
        b = fit[bi]
        per_night = []
        for ci in cis:
            e = GC.eval_name(cache, ci, b["ticker"])
            on_cap = b["ticker"] in tabs.get(ci, {})
            if e["stage"] == "eval":
                assert e["listed_live"] == on_cap, (b["ticker"], ci, e["listed_live"], on_cap, e["fails"])
                if on_cap:
                    cr = tabs[ci][b["ticker"]]["narrow_ratio"]
                    nr = e["gates"]["narrow"][1]["ratio"]
                    assert (cr is None and nr is None) or abs(cr - nr) < 1e-9, (b["ticker"], ci, cr, nr)
            else:
                assert not on_cap
            per_night.append((ci, e, on_cap))
        out.append({"bi": bi, "buy": b, "state": state, "nights": per_night})
        if n % 50 == 0:
            print(n, len(targets), f"{time.time()-t0:.0f}s", flush=True)
    import pickle
    pickle.dump(out, open(os.path.join(HERE, "gates_eval.pkl"), "wb"))
    print("done", len(out), f"{time.time()-t0:.0f}s")

if __name__ == "__main__":
    main()
