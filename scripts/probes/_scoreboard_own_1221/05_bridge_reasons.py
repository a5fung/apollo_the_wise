"""Why the 11-01 replay's 2017-20 fills are not fills here, and why 8 trades with the same fill and stop differ."""
import csv,gzip,collections,json
Y=("2017","2018","2019","2020")
def rd(p): 
    with gzip.open(p,"rt") as fh: return [r for r in csv.DictReader(fh,delimiter="\t") if r["E"][:4] in Y and r["E"]>="2017-03-02"]
W={(r["ticker"],r["E"]):r for r in rd("walk_2017_2018_2019_2020.tsv.gz")}; L={(r["ticker"],r["E"]):r for r in rd("list_all.tsv.gz")}
O={(r["ticker"],r["E"]):r for r in rd("../_breakout_v1_replay_1101/out/trades.tsv.gz") if r["filled"]=="True" and r["r_2c"]}
c=collections.Counter(); v=collections.defaultdict(list)
for k,o in O.items():
    w=W.get(k); l=L.get(k)
    s=("walked: "+(w["u_outcome"] or w["minutes"])) if w else "not on today's list" if not l else "listed, not narrow" if l["narrow"]!="1" else "narrow, daily high not above today's level" if not float(l["high_E"] or 0)>float(l["level"]) else "other"
    c[s]+=1; v[s].append(float(o["r_2c"]))
for s,n in c.most_common(): print(f"{s:46s} n {n:5d}  its own R there {sum(v[s])/n:+.3f}")
print("\nfills here that the 11-01 replay did not take:")
A={(r["ticker"],r["E"]):r for r in rd("../_breakout_v1_replay_1101/out/trades.tsv.gz")}
d=collections.Counter()
for k,w in W.items():
    if w["u_fill_minute"] and k not in O: a=A.get(k); d["not in its list file" if a is None else (a["reason"] or a["outcome"] or "?")[:60]]+=1
print(d.most_common(8))
print("\nsame fill and stop, different R:")
for t,e in [('ATTU','2018-08-27'),('DNR','2018-07-09'),('DQ','2017-12-27'),('JKS','2019-05-30'),('MZOR','2017-04-20'),('NOG','2018-07-24'),('RUN','2018-05-30'),('WLL','2018-04-10')]:
    w,o=W[(t,e)],O[(t,e)]; print(t,e,"adr20",o["adr20"][:7],L[(t,e)]["adr20"][:7],"| there",o["r_2c"][:6],o["exit_kind"],o["sessions_held"],o["events"][:150],"| here",w["u_r_2c"][:6],w["u_exit_kind"],w["u_sessions_held"],w["u_legs"][:150])
