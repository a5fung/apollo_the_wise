import sys, os
sys.path.insert(0, os.getcwd()); sys.path.insert(0, "scripts/probes/_scoreboard_s2_1129")
import s2_core as C
ctx = C.ctx_a()
D = ctx.S.D
print(type(D), [a for a in dir(D) if not a.startswith('_')])
import numpy as np, csv
print(np.shape(D.c), D.tid if not hasattr(D.tid,'__len__') or len(D.tid)<5 else type(D.tid), type(D.start))
rows=[r for r in csv.DictReader(open("scripts/probes/_scoreboard_gates_1129/gates_fit_buys.tsv"),delimiter="\t") if r["fails"]=="adr"]
out=open("scripts/probes/_scoreboard_gates_1129/adr_window_probe.out","w")
def w(*a):
    s=" ".join(str(x) for x in a); print(s); out.write(s+"\n")
w("ticker date ours_20d qm_20d(h/l-1) pre_base_60d(D-80..D-21) max20_in_prior_6m")
for r in rows:
    t=r["ticker"]; ci=int(r["D_ci"])
    k=D.tid[t] if isinstance(D.tid,dict) else list(D.tickers).index(t)
    s0,s1=D.start[k],D.stop[k]
    idx=np.where(D.ci[s0:s1]==ci)[0]
    if not len(idx): w(t,"no bar"); continue
    i=s0+idx[0]
    h,l,c=D.h[s0:i+1],D.l[s0:i+1],D.c[s0:i+1]
    rng=(h-l)/c; qm=h/l-1
    a=rng[-20:].mean(); b=qm[-20:].mean(); pre=qm[-80:-20].mean()
    roll=[qm[j-20:j].mean() for j in range(max(20,len(qm)-126),len(qm)+1)]
    w(t,D.cal[ci],f"{a:.2%} {b:.2%} {pre:.2%} {max(roll):.2%}")
