"""AFTER THE FACT, leads only (nothing here was registered): where the no-slot book's R sits, 2017-20."""
import csv,gzip,collections,bisect
import numpy as np
Y=("2017","2018","2019","2020")
R=[r for r in csv.DictReader(gzip.open("walk_2017_2018_2019_2020.tsv.gz","rt"),delimiter="\t") if r["u_fill_minute"]]
C=[r for r in csv.DictReader(open("his_calls_levels.tsv"),delimiter="\t") if r["E"][:4] in Y]; ck={(r["E"],r["ticker"]) for r in C}; cd={r["E"] for r in C}; cm={d[:7] for d in cd}
x=lambda r: float(r["u_cut_rs_2c"])
def show(n,L):
    v=[x(r) for r in L]
    if len(v)<5: print(f"{n:44s} n {len(v)}"); return
    yr=" ".join(f"{y[2:]}:{np.mean([x(r) for r in L if r['E'][:4]==y]):+.2f}({sum(r['E'][:4]==y for r in L)})" if any(r['E'][:4]==y for r in L) else f"{y[2:]}:-" for y in Y)
    print(f"{n:44s} n {len(v):6d} mean {np.mean(v):+.3f} w/o best {(sum(v)-max(v))/(len(v)-1):+.3f}  {yr}")
print("-- the nightly rank"); 
for a,b in ((1,5),(6,20),(21,50),(51,100),(101,9999)): show(f"rank {a}-{b}",[r for r in R if a<=int(r["list_rank"])<=b])
print("-- Qullamaggie's call days"); show("his calls (listed, narrow, not blocked)",[r for r in R if (r["E"],r["ticker"]) in ck]); show("other names, same days",[r for r in R if r["E"] in cd and (r["E"],r["ticker"]) not in ck]); show("other days of the same months",[r for r in R if r["E"] not in cd and r["E"][:7] in cm]); show("months with none of his calls",[r for r in R if r["E"][:7] not in cm])
print("-- minute of the fill"); 
for n,a,b in (("before 10:00",0,30),("10:00-10:59",30,90),("11:00-12:59",90,210),("13:00 on",210,400)): show(n,[r for r in R if a<=int(r["u_fill_minute"])<b])
print("-- how many names filled that day (hindsight count)"); n=collections.Counter(r["E"] for r in R)
for a,b in ((1,5),(6,15),(16,40),(41,999)): show(f"{a}-{b} fills that day",[r for r in R if a<=n[r["E"]]<=b])
print("-- stop width"); 
for a,b in ((0,.015),(.015,.025),(.025,.04),(.04,1)): show(f"{a:.1%}-{b:.1%}",[r for r in R if a<=float(r["u_width"])<b])
h=[int(r["u_sessions_held"]) for r in R]; print("sessions held: median",np.median(h),"p90",np.percentile(h,90),"| winners 5R+ median",np.median([k for k,r in zip(h,R) if x(r)>=5]))
