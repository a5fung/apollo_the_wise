import sys; sys.path.insert(0,'/Users/alvinfung/apollo_the_wise/scripts/probes/_scoreboard_wide_1221'); sys.dont_write_bytecode=True
import era_a_wide as X; A=X.A
exec(open('reads.py').read())
import bisect
from datetime import date
cal=pickle_cal=None
import pickle
_,tr,cal=pickle.load(open('t_2017.pkl','rb'))
for y in (2020,2021): tr.update(pickle.load(open(f't_{y}.pkl','rb'))[1])
T={k:A.Trade(*v) for k,v in tr.items()}
start=bisect.bisect_left(cal,date.fromisoformat('2017-03-02'))
def run(keys):
    r=A.simulate([T[k] for k in keys if k in T],A.PRIMARY_CONFIG,cal,start)
    return r
top=d[T5]; r=run(list(zip(top.ticker,top.E)))
print('top5 rows',len(top),'filled',top.filled.sum(),'final %.3f maxdd %.3f entered %d'%(r['final'],r['max_dd'],r['counts']['entered']),{k:round(v,3) for k,v in r['yearly'].items()},'mean R %.3f'%top.R.mean())
pools={E:list(zip(g.ticker,g.E)) for E,g in d.sort_values(['E','ticker']).groupby('E')}
rng=np.random.default_rng(702); f=[];mr=[];fy=[]
Rm=dict(zip(zip(d.ticker,d.E),d.R))
for i in range(200):
    ks=[]
    for E in sorted(pools):
        p=pools[E]; ks+=[p[j] for j in rng.choice(len(p),min(5,len(p)),replace=False)]
    f.append(run(ks)['final']); mr.append(np.nanmean([Rm[k] for k in ks]))
f=np.array(f); print('random p5/50/95 %.3f %.3f %.3f max %.3f share>=top5 %.3f; mean R p50 %.3f'%(*np.percentile(f,[5,50,95]),f.max(),(f>=r['final']).mean(),np.median(mr)))
# random 5 drawn with the same per-day count as top5
n=top.groupby('E').size(); f2=[]
for i in range(200):
    ks=[]
    for E,k in n.items():
        p=pools[E]; ks+=[p[j] for j in rng.choice(len(p),min(k,len(p)),replace=False)]
    f2.append(run(ks)['final'])
print('random, same count/day as top5: p5/50/95 %.3f %.3f %.3f share>=top5 %.3f'%(*np.percentile(f2,[5,50,95]),(np.array(f2)>=r['final']).mean()))
