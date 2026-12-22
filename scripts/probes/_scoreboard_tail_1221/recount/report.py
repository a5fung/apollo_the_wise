import pandas as pd, numpy as np, pickle, bisect, sys, math
from datetime import date
sys.path.insert(0,'/Users/alvinfung/apollo_the_wise/scripts/probes/_scoreboard_tail_1221')
R='/Users/alvinfung/apollo_the_wise/scripts/probes/_scoreboard_s1_1129/'
p=pd.read_csv('pace.tsv',sep='\t'); t=pd.read_csv('trades.tsv',sep='\t')
c=pd.read_csv('/Users/alvinfung/apollo_the_wise/scripts/probes/_scoreboard_tail_1221/capture.tsv',sep='\t'); c=c[c.year<=2020]
d=p.merge(t,on=['ticker','E'],validate='1:1').merge(c[['ticker','E','keep','on_list','narrow','elig_rank','his','pace5','first5_sh','adv20']],on=['ticker','E'],validate='1:1')
assert len(d)==len(p) and (d.keep==d.keep_ev).all()
print('capture diffs: f5',int((d.f5!=d.first5_sh).sum()),'adv',int((~np.isclose(d.adv_x if 'adv_x' in d else d.adv,d.adv20)).sum()),'pace',int((~np.isclose(d.pace,d.pace5,rtol=1e-4)).sum()))
h=pd.read_csv(R+'his_calls_on_our_list.tsv',sep='\t'); h=h[h.E<'2021']; hk=set(zip(h.ticker,h.E)); mine=set(zip(d[d.his==1].ticker,d[d.his==1].E))
print('his file',len(hk),'capture his',len(mine),'mismatch',len(hk^mine))
el=d[(d.keep==1)&(d.on_list==1)&(d.narrow==1)].copy()
n=pd.read_csv(R+'picks_nights.tsv',sep='\t'); n=n[n.E<'2021']
ec=el.groupby('E').size(); print('eligible',len(el),'nights count mismatch',int((ec.reindex(n.E,fill_value=0).values!=n.eligible_n.values).sum()))
K=dict(zip(n.E,n.k_his))
S1=el[el.elig_rank<=el.E.map(K)]
pk=pd.read_csv(R+'picks.tsv',sep='\t'); pk=pk[pk.E<'2021']
print('S1 vs picks.tsv symmetric diff',len(set(zip(S1.ticker,S1.E))^set(zip(pk.ticker,pk.E))),len(pk))
def split(df):
    out=[]
    for E,g in df.groupby('E'):
        if len(g)<3: continue
        g=g.sort_values(['pace','ticker'],ascending=[False,True],na_position='last').copy()
        g['fast']=np.arange(len(g))<math.ceil(len(g)/3); out.append(g)
    return pd.concat(out)
def diff(df,col='fast',drop=0,seed=1,val='R',mask=None):
    f=df[df.mature==1] if val=='R' else df
    a=f[f[col]==1]; b=f[f[col]==0]
    if drop: a=a.drop(a[val].idxmax()); b=b.drop(b[val].idxmax())
    x=pd.concat([a.assign(s=1),b.assign(s=0)])
    g=x.groupby(['E','s'])[val].agg(['sum','count']).unstack(fill_value=0)
    M=g.values.astype(float)  # sum0,sum1,n0,n1
    rng=np.random.default_rng(seed); idx=rng.integers(0,len(M),(4000,len(M))); Z=M[idx].sum(1)
    boot=Z[:,1]/Z[:,3]-Z[:,0]/Z[:,2]
    lo,hi=np.nanpercentile(boot,[2.5,97.5])
    return a[val].mean()-b[val].mean(),lo,hi
def side(df,col='fast'):
    for v,nm in ((1,'A'),(0,'B')):
        g=df[df[col]==v]; m=g[g.mature==1]
        print(f"  {col}={v}: names {len(g)} filled {int(g.filled.sum())} ({g.filled.mean():.3f}) mature {len(m)} meanR {m.R.mean():.3f} ex-best {m.R.drop(m.R.idxmax()).mean():.3f} median {m.R.median():.3f} best {m.R.max():.1f} his {int(g.his.sum())}")
def show(df,nm,col='fast'):
    print('##',nm); side(df,col)
    print('  diff %.3f CI [%.3f, %.3f]'%diff(df,col),' ex-best %.3f CI [%.3f, %.3f]'%diff(df,col,1))
es=split(el); show(es,'eligible')
# V1
A_=None
import era_a as X
A=X.A
T,cal,first=pickle.load(open('T.pkl','rb')); start=bisect.bisect_left(cal,date.fromisoformat(first))
el['Kd']=el.E.map(K)
V=el.sort_values(['E','pace','ticker'],ascending=[True,False,True]); V=V[V.groupby('E').cumcount()<V.Kd]
print('## picks (start',first,')')
for nm,P in (('V1',V),('S1',S1)):
    tr=[T[('A',a,b)] for a,b in zip(P.ticker,P.E) if ('A',a,b) in T]
    s=A.simulate(tr,A.PRIMARY_CONFIG,cal,start); m=P[P.mature==1]
    print(f"  {nm}: picks {len(P)} filled {len(tr)} mature {len(m)} meanR {m.R.mean():.3f} ex-best {m.R.drop(m.R.idxmax()).mean():.3f} best {m.R.max():.1f} acct {s['final']:.3f} entered {s['counts']['entered']} his {int(P.his.sum())}")
    for tk in [max((x for x in tr if x.mature),key=lambda x:x.realized_r)]:
        s2=A.simulate([x for x in tr if x is not tk],A.PRIMARY_CONFIG,cal,start); print('    best',tk.ticker,tk.key[2],'acct without it %.3f'%s2['final'])
al=split(d[d.keep==1]); show(al,'all kept rows')
k=d[d.keep==1].copy(); show(k,'on list (1) vs off (0)','on_list'); show(k[k.on_list==1],'listed: narrow vs not','narrow')
pickle.dump((d,el,es,al),open('R.pkl','wb'))
import __main__
