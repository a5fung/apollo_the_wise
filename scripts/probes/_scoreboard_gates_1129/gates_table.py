#!/usr/bin/env python3
import os, sys, pickle
from collections import Counter
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ORDER = ["listable", "identity_break", "history", "universe", "pinned", "adr", "rs", "prior_move", "base_depth", "ema21",
         "sma50_falling_under", "downtrend_6m", "lower_line", "narrow"]
LISTG = ORDER[:-1]
data = pickle.load(open(os.path.join(HERE, "gates_eval.pkl"), "rb"))
L = []
say = lambda s="": L.append(s)

def pick_night(rec, mode):
    ns = rec["nights"]
    if rec["state"] == "listed_not_narrow":
        ns = [x for x in ns if x[2]]
    if mode == "first":
        return ns[0]
    ev = [x for x in ns if x[1]["stage"] == "eval"]
    if not ev:
        return ns[0]
    return min(ev, key=lambda x: (len(x[1]["fails"]), x[0]))

def build(mode):
    R = []
    for rec in data:
        ci, e, on = pick_night(rec, mode)
        R.append({"rec": rec, "ci": ci, "e": e})
    return R

def thr_val(gate, G):
    """(measure value, threshold text, relaxation direction) in native units for the 'how far off' ladder."""
    p, v = G[gate]
    if v is None: return None
    if gate == "adr": return v["adr20"], f">= {v['min']}", "min"
    if gate == "pinned": return v["adr20"], f">= {v['min']}", "min"
    if gate == "rs": return v["rs_best"], f">= {v['min']}", "min"
    if gate == "prior_move": return v["prior_move"], f">= {v['min']}", "min"
    if gate == "ema21": return v["vs_ema21_adr"], f">= {v['min']}", "min"
    if gate == "base_depth": return v["depth_adr"], f"in [{v['min']:.3f}, {v['max']}]", "band"
    if gate == "narrow": return v["ratio"], f"<= {v['max']}", "max"
    if gate == "universe": return v["dollar_vol20"], "dollar_vol20 >= 5,000,000 and raw close >= 2", "min"
    if gate == "downtrend_6m": return v["ret126"], "fails when ret126 < 0 and 50d falling", "ctx"
    if gate == "sma50_falling_under": return v["u50"], "fails when close/SMA50-1 < -0.03 and 50d falling", "ctx"
    if gate == "lower_line": return v["v3"], "fails when v3 > 0.2123 and slope30 <= 0", "ctx"
    if gate == "history": return v["bars_to_d"], f">= {v['need']} consecutive bars", "min"
    return None

def tables(R, title):
    say(f"### {title}")
    n = len(R)
    nodata = [r for r in R if r["e"]["stage"] == "no_data"]
    ev = [r for r in R if r["e"]["stage"] == "eval"]
    say(f"- buys {n}: evaluated {len(ev)}, no bar that night / not in the store {len(nodata)} ({dict(Counter(r['e']['why'] for r in nodata))})")
    for grp, name in (("all250", lambda r: True), ("never_listed_179", lambda r: r["rec"]["state"] == "not_listed"),
                      ("listed_not_narrow_71", lambda r: r["rec"]["state"] == "listed_not_narrow")):
        sub = [r for r in ev if name(r)]
        first, anyf, sole_list, sole_all, unev_cnt = Counter(), Counter(), Counter(), Counter(), 0
        for r in sub:
            f = r["e"]["fails"]
            if not f: first["(none)"] += 1; continue
            first[f[0]] += 1
            for g in f: anyf[g] += 1
            if "history" in f:
                unev_cnt += 1          # gates behind `history` unevaluated: no sole-blocker credit
                continue
            lf = [g for g in f if g != "narrow"]
            if len(lf) == 1 and "narrow" not in f: sole_list[lf[0]] += 1
            if len(lf) == 1 and "narrow" not in f: pass
            if len(f) == 1: sole_all[f[0]] += 1
            if len(lf) == 1: sole_list[("_incl_nonnarrow_" + lf[0])] += 0
        # sole among LIST gates only (narrow ignored): fails minus narrow has exactly 1
        sole_L = Counter()
        for r in sub:
            f = r["e"]["fails"]
            if "history" in f: continue
            lf = [g for g in f if g != "narrow"]
            if len(lf) == 1: sole_L[lf[0]] += 1
        say(f"#### {grp} (n evaluated {len(sub)}; history-failed, others unevaluated: {unev_cnt}; failing nothing: {first.get('(none)',0)})")
        say(f"  {'gate':22}| first-failing | any-failing | sole blocker (all gates incl. narrow) | sole among LIST gates (narrow ignored)")
        say(f"  {'-'*22}+---------------+-------------+---------------------------------------+---------------------------------------")
        for g in ORDER:
            say(f"  {g:22}| {first[g]:<13} | {anyf[g]:<11} | {sole_all[g]:<37} | {sole_L[g] if g!='narrow' else '-'}")
        say(f"  {'TOTAL':22}| {sum(v for k,v in first.items() if k!='(none)'):<13} |             | {sum(sole_all.values()):<37} | {sum(sole_L.values())}")
        say()

def ladder(R, gate, sole_mode):
    """value distribution of the SOLE blockers of `gate` vs its threshold."""
    rows = []
    for r in R:
        if r["e"]["stage"] != "eval": continue
        f = r["e"]["fails"]
        if "history" in f: continue
        lf = [g for g in f if g != "narrow"]
        ok = (len(f) == 1 and f[0] == gate) if sole_mode == "all" else (len(lf) == 1 and lf[0] == gate)
        if ok:
            rows.append((r, thr_val(gate, r["e"]["gates"])))
    return rows

def dist(R, gate, sole_mode, label):
    rows = ladder(R, gate, sole_mode)
    if not rows:
        return
    vals = [tv[0] for _, tv in rows if tv and tv[0] is not None]
    say(f"- {gate} sole blockers ({label}): n = {len(rows)}; rule {rows[0][1][1] if rows[0][1] else ''}")
    if gate == "universe":
        rc = [r["e"]["gates"]["universe"][1] for r, _ in rows]
        say("    values (dollar_vol20 / raw close): " + ", ".join(f"{(v.get('dollar_vol20') or 0)/1e6:.1f}M/{v.get('raw_close') or 0:.2f}" for v in rc))
        return
    if not vals:
        say("    (no scored value)"); return
    a = np.array(vals, float)
    q = np.percentile(a, [0, 25, 50, 75, 100])
    say(f"    his values: min {q[0]:.3f}  p25 {q[1]:.3f}  median {q[2]:.3f}  p75 {q[3]:.3f}  max {q[4]:.3f}  (n scored {len(a)})")
    th = rows[0][1][1]
    # ladder: freed count as the threshold moves
    d = rows[0][1][2]
    if gate == "narrow":
        for t in (0.6, 0.65, 0.7, 0.75, 0.8, 0.9, 1.0):
            say(f"    ratio cut {t:.2f}: frees {int((a <= t).sum())} of {len(a)}")
    elif d == "min":
        base = {"adr": 0.04, "pinned": 0.01, "rs": 35.0, "prior_move": 0.20, "ema21": -0.9}.get(gate)
        if base is not None:
            span = max(abs(base) * 0.1, 1e-9)
            for qq in (25, 50, 75, 100):
                t = float(np.percentile(a, 100 - qq)) if qq < 100 else float(a.min())
                say(f"    lowering the floor to {t:.3f} frees {int((a >= t).sum())} of {len(a)}")
    elif d == "band":
        lo = (a < 1.511376833908041).sum(); hi = (a > 11.0).sum()
        say(f"    below the band: {int(lo)}; above the band (> 11.0): {int(hi)}")
    elif d == "ctx":
        pass
    say()

for mode, title in (("best", "PRIMARY: each buy on its window night with the fewest failing gates (ties: earliest; the 71: listed nights only)"),
                    ("first", "SENSITIVITY: each buy on the FIRST night of its window")):
    R = build(mode)
    say(f"## {title}")
    tables(R, "tables")
    if mode == "best":
        say("### How far off: the top sole blockers (values at the buy's night vs the threshold)")
        res = {}
        for g in ORDER:
            rows_all = ladder(R, g, "all")
            rows_L = ladder(R, g, "list")
            res[g] = (len(rows_all), len(rows_L))
        top = sorted(ORDER, key=lambda g: -res[g][1])
        for g in top:
            if res[g][1] >= 3 or res[g][0] >= 3:
                dist(R, g, "all", "sole of all gates incl. narrow")
                if res[g][1] != res[g][0]:
                    dist(R, g, "list", "sole among list gates, narrow ignored")
        # per-buy table
        with open(os.path.join(HERE, "gates_fit_buys.tsv"), "w") as fh:
            fh.write("set\teid\tticker\tstate\tD_ci\tstage\tfails\tvalues\n")
            for r in R:
                b, e = r["rec"]["buy"], r["e"]
                vals = ""
                if e["stage"] == "eval":
                    vs = []
                    for gname in e["fails"]:
                        tv = thr_val(gname, e["gates"])
                        vs.append(f"{gname}={tv[0] if tv else None}")
                    vals = ";".join(vs)
                fh.write(f"{b['set']}\t{b['eid']}\t{b['ticker']}\t{r['rec']['state']}\t{r['ci']}\t{e['stage'] if e['stage']=='eval' else e['why']}\t{','.join(e['fails']) if e['stage']=='eval' else ''}\t{vals}\n")
    say()
open(os.path.join(HERE, "gates_fit.txt"), "w").write("\n".join(L) + "\n")
print("\n".join(L))
