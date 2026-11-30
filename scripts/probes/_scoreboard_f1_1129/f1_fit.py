"""F1 fit (2017-20, outcome-free). Prereg docs/analysis/scoreboard_f1_setup_filters_prereg_2026-11-29.md."""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.getcwd()); sys.path.insert(0, "scripts/probes/_scoreboard_s2_1129")
import s2_core as C
OUT = open("scripts/probes/_scoreboard_f1_1129/f1_fit.txt", "w")
def w(s=""): print(s); OUT.write(s + "\n")
cap = pd.read_parquet("scripts/probes/_scoreboard_s2_1129/fit_nights_capture.parquet"); assert (cap.E <= "2020-12-31").all()
ctx = C.ctx_a(); buys = [b for b in C.load_buys() if b["part"] == "fit"]; need = C.nights_needed(buys, ctx.cal_iso, "A")
nights = {int(ci): g.reset_index(drop=True) for ci, g in cap.groupby("ci")}
tabs = {ci: {r["ticker"]: r for r in g[["ticker", "narrow", "fired"]].to_dict("records")} for ci, g in nights.items()}
base = []
for bi, cis in need.items():
    ci, st = C.choose_night(tabs, buys[bi]["ticker"], cis)
    if st in ("narrow_fired", "narrow_not_fired"): base.append((ci, buys[bi]["ticker"]))
assert len(base) == 212, len(base)
his = {(c, t) for c, t in base}; bn = sorted({c for c, _ in base})
el = cap[cap.ci.isin(bn) & cap.narrow & cap.fired]; el = el[[(c, t) not in his for c, t in zip(el.ci, el.ticker)]]
hb = pd.concat([nights[c][nights[c].ticker == t] for c, t in base])
def top5(keep):
    n = 0
    for c, t in base:
        g = nights[c]; m = keep(g) | (g.ticker == t)
        if not keep(g[g.ticker == t]).iloc[0]: continue
        n += C.rank_among_eligible(g[m].reset_index(drop=True), t, C.b0_score(g[m].reset_index(drop=True))) <= 5
    return n
w(f"# F1 fit 2017-20: his buys {len(base)} on {len(bn)} nights; other eligible names {len(el)} (median {el.groupby('ci').size().median():.0f} a night); live top 5 now {top5(lambda g: pd.Series(True, index=g.index))}")
def run(name, col, grid, ok_fn):
    res = {}
    w(f"\n## {name}: keeps his buys / cuts the rest / his buys in top 5   (bar >= 90% / >= 30%)")
    for v in grid:
        keep = lambda g, v=v: ok_fn(g[col], v)
        kb = keep(hb).mean(); cut = 1 - keep(el).mean(); p = kb >= .9 and cut >= .3; res[v] = (p, cut)
        w(f"  {v}: {kb:.1%} / {cut:.1%} / {top5(keep)}  {'PASS' if p else ''}")
    plat = [v for i, v in enumerate(grid) if res[v][0] and any(res[grid[j]][0] for j in (i - 1, i + 1) if 0 <= j < len(grid))]
    ch = max(plat, key=lambda v: res[v][1]) if plat else None
    w(f"  -> CHOSEN {ch}" if ch is not None else "  -> STOPPED (no passing plateau cell)"); return ch
a = run("F1a not stretched: (close/EMA21-1)/ADR20 <= a", "in_vs_ema21_adr", [0.5, 0.75, 1.0, 1.25, 1.5], lambda s, v: s.fillna(np.inf) <= v)
f = run("F1b liquid: 20-day median dollar volume >= f", "dollar_vol20", [20e6, 30e6, 50e6, 75e6, 100e6], lambda s, v: s.fillna(0) >= v)
if a is not None and f is not None:
    keep = lambda g: (g.in_vs_ema21_adr.fillna(np.inf) <= a) & (g.dollar_vol20.fillna(0) >= f)
    w(f"\n## both (a {a}, f {f/1e6:.0f}M): keeps his buys {keep(hb).mean():.1%} | cuts the rest {1-keep(el).mean():.1%} | names left a night median {el[keep(el)].groupby('ci').size().reindex(bn, fill_value=0).median():.0f} | his buys in top 5 {top5(keep)}")
import json; json.dump({"a": a, "f": f}, open("scripts/probes/_scoreboard_f1_1129/FROZEN.json", "w"))
