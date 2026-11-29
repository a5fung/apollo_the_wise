"""Scoreboard N1 fit stage (2017-20 only, outcome-free): his 462 fit buys in our top 5 under a looser narrow limit L.
Prereg: docs/analysis/scoreboard_n1_narrow_limit_prereg_2026-11-29.md (grid + bar fixed before this ran)."""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.getcwd()); sys.path.insert(0, "scripts/probes/_scoreboard_s2_1129")
import s2_core as C
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = open(os.path.join(HERE, "n1_fit.txt"), "w")
def w(s=""):
    print(s); OUT.write(s + "\n")
cap = pd.read_parquet("scripts/probes/_scoreboard_s2_1129/fit_nights_capture.parquet")
assert (cap.E <= "2020-12-31").all()
ctx = C.ctx_a()
buys = C.load_buys(); fit = [b for b in buys if b["part"] == "fit"]; assert len(fit) == 462
need = C.nights_needed(fit, ctx.cal_iso, "A")
def run(L):
    d = cap.copy()
    if L is not None:
        d["narrow"] = d.narrow | (d.narrow_ratio.notna() & (d.narrow_ratio <= L))
    nights = {int(ci): g.reset_index(drop=True) for ci, g in d.groupby("ci")}
    tabs = {ci: {r["ticker"]: r for r in g[["ticker", "narrow", "fired"]].to_dict("records")} for ci, g in nights.items()}
    st, picked, nel, rows = {}, 0, [], []
    for bi, cis in need.items():
        b = fit[bi]; ci, s = C.choose_night(tabs, b["ticker"], cis); st[s] = st.get(s, 0) + 1
        r = None
        if s in ("narrow_fired", "narrow_not_fired"):
            n = nights[ci]; r = C.rank_among_eligible(n, b["ticker"], C.b0_score(n)); picked += r <= 5
            nel.append(int((n.narrow & n.fired).sum()))
        rows.append((b["ticker"], b.get("lo"), s, r))
    return picked, st, np.median(nel), rows
p0, st0, ne0, rows0 = run(None)
w(f"# N1 fit (2017-20, in-sample, outcome-free). Bar: +10 points = >= 143 of 462.")
w(f"live (0.60): picked {p0} of 462 = {p0/462:.1%}; states {st0}; median eligible names a night {ne0:.0f}")
assert p0 == 97, p0
base = {(t, lo): r for t, lo, s, r in rows0}
for L in (0.65, 0.70, 0.75, 0.80, 0.90, 1.00):
    p, st, ne, rows = run(L)
    lost = sum(1 for t, lo, s, r in rows if base[(t, lo)] is not None and base[(t, lo)] <= 5 and not (r is not None and r <= 5))
    w(f"L {L:.2f}: picked {p} = {p/462:.1%} ({(p-p0)/462*100:+.1f} points) | lost from today's picks {lost} | "
      f"narrow buys {st.get('narrow_fired',0)+st.get('narrow_not_fired',0)} | median eligible a night {ne:.0f} | reaches bar: {p >= 143}")
