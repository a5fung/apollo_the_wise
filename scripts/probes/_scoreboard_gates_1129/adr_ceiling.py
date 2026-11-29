"""Free ceiling for 'measure the 4% daily range before the base' (live formula mean (h-l)/c, sessions D-80..D-21).
Counts flips both ways on Qullamaggie's 462 buys 2017-20; no outcomes read."""
import sys, os, csv
import numpy as np
sys.path.insert(0, os.getcwd()); sys.path.insert(0, "scripts/probes/_scoreboard_s2_1129")
import s2_core as C
D = C.ctx_a().S.D
OUT = open("scripts/probes/_scoreboard_gates_1129/adr_ceiling.out", "w")
def w(*a):
    s = " ".join(str(x) for x in a); print(s); OUT.write(s + "\n")
def adrs(t, ci):
    k = D.tid[t]; s0, s1 = D.start[k], D.stop[k]
    idx = np.where(D.ci[s0:s1] == ci)[0]
    if not len(idx): return None, None
    i = s0 + idx[0]; r = ((D.h - D.l) / D.c)[s0:i + 1]
    return r[-20:].mean(), (r[-80:-20].mean() if len(r) >= 80 else None)
G = list(csv.DictReader(open("scripts/probes/_scoreboard_gates_1129/gates_fit_buys.tsv"), delimiter="\t"))
L = list(csv.DictReader(open("scripts/probes/_scoreboard_s2_1129/s2_fit_buys.tsv"), delimiter="\t"))
w("buys: not listed/not narrow", len(G), "| listed", len(L), "| picked top5 now", sum(int(r["r_b0"]) <= 5 for r in L))
# freed: ADR the only failing gate, and pre-base >= 4%
fr = []
for r in G:
    if r["fails"] != "adr": continue
    a, p = adrs(r["ticker"], int(r["D_ci"]))
    if p is not None and p >= 0.04: fr.append((r["ticker"], D.cal[int(r["D_ci"])], round(a, 4), round(p, 4)))
w("ADR-only blocked that pass 4% before the base (live formula):", len(fr)); [w("  ", *x) for x in fr]
# dropped: listed buys whose pre-base range is < 4%
dr, drp = [], 0
for r in L:
    a, p = adrs(r["ticker"], int(r["ci"]))
    assert str(D.cal[int(r["ci"])]) == r["D"], (r["ticker"], D.cal[int(r["ci"])], r["D"])
    if p is not None and p < 0.04:
        dr.append((r["ticker"], r["D"], round(a, 4), round(p, 4), r["r_b0"])); drp += int(r["r_b0"]) <= 5
w("listed buys that would FAIL 4% before the base:", len(dr), "of which picked now:", drp); [w("  ", *x) for x in dr]
best = (sum(int(r["r_b0"]) <= 5 for r in L) - drp + len(fr)) / 462
w(f"ceiling (every freed buy lands top 5, no new competitors): {best:.1%} vs now {sum(int(r["r_b0"])<=5 for r in L)/462:.1%}")
