import pandas as pd, numpy as np, gzip, sys
exec(open('report.py').read().split("es=split(el)")[0].split("import era_a")[0].replace("print(","(lambda *a:None)("))
D='/Users/alvinfung/apollo_data/cb702_pre_v2'
es=split(el); a=split(d[d.keep==1])
op={}
for E,g in d.groupby('E'):
    w=set(g.ticker)
    with gzip.open(f'{D}/minutes/{E}.psv.gz','rt') as fh:
        for l in fh:
            s=l.split('|')
            if s[0] in w and (s[0],E) not in op: op[(s[0],E)]=float(s[2])
names=set(d.ticker)
def closes(f):
    out={}
    with gzip.open(f,'rt') as fh:
        first=fh.readline(); print(f.split('/')[-1],'first line',first.strip())
    for ch in pd.read_csv(f,header=None,chunksize=500000,dtype=str):
        ch=ch[ch[0].isin(names)&(ch[1]<'2021')]
        for t,dt,c in zip(ch[0],ch[1],ch[ch.columns[5] if ch.shape[1]>=7 else ch.columns[2]]): out[(t,dt)]=float(c)
    return out
adj=closes(D+'/daily_closes_all.csv.gz'); raw=closes(D+'/daily_raw_close.csv.gz')
g=pd.read_csv(D+'/out/candidates_tl_com.tsv',sep='\t',usecols=['ticker','E','K','gap_open_pct','open_E','C0'])
g=g[(g.K=='tl')&(g.E<'2021')].drop_duplicates(['ticker','E'])
d=d.drop(columns='gap').merge(g[['ticker','E','gap_open_pct','open_E']],on=['ticker','E'],how='left')
d['op']=[op.get((t,E),np.nan) for t,E in zip(d.ticker,d.E)]
d['gap']=[o/adj.get((t,D_),np.nan)-1 for t,D_,o in zip(d.ticker,d.D,d.op)]
d['adj_over_raw']=[adj.get((t,D_),np.nan)/raw.get((t,D_),np.nan) for t,D_ in zip(d.ticker,d.D)]
d['min_vs_day_open']=d.op/d.open_E
d['vr']=d.daysh/d.vol_E
d['sp']=pd.cut(d.adj_over_raw,[0,.8,1.25,1e9],labels=['adj<raw (later fwd split)','same','adj>raw (later rev split)'])
print(d.groupby('sp',observed=True).agg(n=('vr','size'),vr_med=('vr','median'),pace_med=('pace','median'),mingap=('min_vs_day_open','median')))
print('fast share by split group (all kept):',a.merge(d[['ticker','E','sp']],on=['ticker','E']).groupby('sp',observed=True).fast.mean().round(3).to_dict())
print('min open / daily open_E q',d.min_vs_day_open.quantile([.001,.01,.5,.99,.999]).round(4).tolist(),'off >20%:',int((abs(d.min_vs_day_open-1)>.2).sum()))
print('adj/raw close q',d.adj_over_raw.quantile([.01,.1,.5,.9,.99]).round(4).tolist(),'off >20%:',int((abs(d.adj_over_raw-1)>.2).sum()),'nan',int(d.adj_over_raw.isna().sum()))
print('gap_open_pct == open/pivot-1 (not vs D close); |gap|>.3:',int((d.gap.abs()>.3).sum()),'|cand gap|>.3:',int((d.gap_open_pct.abs()>.3).sum()))
big=d[d.gap.abs()>.3]; print(big[['ticker','E','gap','gap_open_pct','min_vs_day_open','adj_over_raw','vr','pace']].head(12).to_string(index=False))
flag=d[(abs(d.min_vs_day_open-1)>.2)|(d.gap.abs()>.3)]
fk=set(zip(flag.ticker,flag.E)); print('flagged',len(fk))
def f(x): return x[[k not in fk for k in zip(x.ticker,x.E)]]
def q(x,nm,**kw):
    r=diff(x,**kw); r2=diff(x,drop=1,**kw); m=x[x.mature==1]
    print(f"{nm}: diff {r[0]:.3f} [{r[1]:.3f},{r[2]:.3f}] exbest {r2[0]:.3f} [{r2[1]:.3f},{r2[2]:.3f}]")
for nm,x,df in (('elig',es,el),('all',a,d[d.keep==1])):
    print(nm,'flagged fast/rest',[int(len(x[x.fast==v])-len(f(x[x.fast==v]))) for v in (1,0)])
    q(split(f(df)),nm+' flagged dropped, resplit')
    z=x.drop(columns=['gap','gap_open_pct'],errors='ignore').merge(d[['ticker','E','gap']],on=['ticker','E'])
    z=f(z); cut=pd.qcut(z.gap,3,labels=['lo','mid','hi'])
    print(' gap fast/rest',z.groupby('fast')['gap'].agg(['mean','median']).round(4).to_dict())
    for l in ['lo','mid','hi']: q(z[cut==l],f' {nm} clean gap third {l} n={int((cut==l).sum())} fastshare={z[cut==l].fast.mean():.2f}')
    q(x[x.E!='2020-12-14'],nm+' without 2020-12-14')
    # registered resamples
    for seed in (702,1,2):
        mm=x[x.mature==1]; gg=mm.groupby(['E','fast'])['R'].agg(['sum','count']).unstack(fill_value=0).values.astype(float)
        rng=np.random.default_rng(seed); Z=gg[rng.integers(0,len(gg),(2000,len(gg)))].sum(1); b=Z[:,1]/Z[:,3]-Z[:,0]/Z[:,2]
        print(' seed',seed,'2000 CI',np.percentile(b,[2.5,97.5]).round(3).tolist())
# picks with flagged dropped
e=f(el).sort_values(['E','pace','ticker'],ascending=[True,False,True]); V=e[e.groupby('E').cumcount()<e.E.map(K)]
e2=f(el).sort_values(['E','elig_rank']); S=e2[e2.groupby('E').cumcount()<e2.E.map(K)]
for nm,P in (('V1',V),('S1',S)): print(nm,'flagged-dropped picks',len(P),'mean R',round(P[P.mature==1].R.mean(),3))
for fn in ('picks.tsv','his_calls_on_our_list.tsv'):
    z=pd.read_csv(R+fn,sep='\t'); z=z[z.E<'2021'].dropna(subset=['rank_among_eligible']).merge(el[['ticker','E','elig_rank']],on=['ticker','E'])
    print(fn,'rank rows',len(z),'mismatch',int((z.rank_among_eligible!=z.elig_rank).sum()))
