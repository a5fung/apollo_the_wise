import pandas as pd, numpy as np, pickle, gzip, sys
exec(open('report.py').read().split("es=split(el)")[0].split("import era_a")[0].replace("print(","(lambda *a:None)("))
es=split(el); a=split(d[d.keep==1])
def q(x,nm):
    r=diff(x); r2=diff(x,drop=1); m=x[x.mature==1]
    print(f"{nm}: n {int((x.fast==1).sum())}/{int((x.fast==0).sum())} diff {r[0]:.3f} [{r[1]:.3f},{r[2]:.3f}] exbest {r2[0]:.3f} [{r2[1]:.3f},{r2[2]:.3f}]")
d['vr']=d.daysh/d.vol_E
print('minute-day-sum / vol_E quantiles',d.vr.quantile([.01,.1,.5,.9,.99]).round(3).tolist(),'outside .5-1.5:',int((~d.vr.between(.5,1.5)).sum()))
for nm,x in (('elig',es),('all',a)):
    for v in (1,0):
        g=x[x.fast==v]; print(nm,v,'f5==0',int((g.f5==0).sum()),'n5<5',int((g.n5<5).sum()),'filled of n5<5',int(g[g.n5<5].filled.sum()),'fill rate',round(g.filled.mean(),3),'unfilled=0 meanR',round(g.R.where(g.mature==1,0)[(g.filled==0)|(g.mature==1)].mean(),3))
    y=x.copy(); y['R0']=y.R.where(y.filled==1,0.0); y=y[(y.filled==0)|(y.mature==1)]
    print(' unfilled=0 diff %.3f [%.3f,%.3f]'%diff(y,val='R0'))
    q(x[x.n5==5],nm+' n5==5 only')
    z=x.merge(d[['ticker','E','vr']],on=['ticker','E']); q(z[z.vr.between(.5,1.5)],nm+' volume units ok (.5-1.5)')
# gap: day-E first minute open vs D close
D='/Users/alvinfung/apollo_data/cb702_pre_v2'
op={}
for E,g in d.groupby('E'):
    w=set(g.ticker)
    with gzip.open(f'{D}/minutes/{E}.psv.gz','rt') as fh:
        for line in fh:
            s=line.split('|')
            if s[0] in w and (s[0],E) not in op: op[(s[0],E)]=(int(s[1]),float(s[2]))
need=set(zip(d.ticker,d.D)); names=set(d.ticker); px={}; vol={}
for ch in pd.read_csv(D+'/daily_closes_all.csv.gz',header=None,chunksize=500000):
    ch=ch[ch[0].isin(names)&(ch[1]<'2021')]
    for t,g in ch.groupby(0): vol.setdefault(t,[]).append(g[[1,5,6]] if False else g[[1,5,6]])
V={t:pd.concat(v).sort_values(1) for t,v in vol.items()}
def look(t,Dd):
    g=V[t]; i=np.searchsorted(g[1].values,Dd,'right'); return g,i
for x in (es,a):
    pass
def gapf(r):
    if (r.ticker,r.E) not in op or r.ticker not in V: return np.nan
    g,i=look(r.ticker,r.D)
    return op[(r.ticker,r.E)][1]/g[5].values[i-1]-1 if i and g[1].values[i-1]==r.D else np.nan
d['gap']=d.apply(gapf,axis=1)
print('gap missing',int(d.gap.isna().sum()),'quantiles',d.gap.quantile([.01,.33,.5,.67,.99]).round(4).tolist())
# 200-name adv check
s=d.sample(200,random_state=7); eD=[];eE=[]
for r in s.itertuples():
    g,i=look(r.ticker,r.D); v=g[6].values
    eD.append(v[max(0,i-20):i].mean()/r.adv); j=np.searchsorted(g[1].values,r.E,'right'); eE.append(v[max(0,j-20):j].mean()/r.adv)
for nm,e in (('ending D',np.array(eD)),('ending E',np.array(eE))): print('adv20',nm,'within 0.1%:',int((abs(e-1)<.001).sum()),'/200 median',round(float(np.median(e)),4))
for nm,x in (('elig',es),('all',a)):
    x=x.drop(columns='gap').merge(d[['ticker','E','gap']],on=['ticker','E'])
    print('==',nm,'mean gap fast/rest',x.groupby('fast').gap.mean().round(4).to_dict(),'mean adr',x.groupby('fast').adr20.mean().round(4).to_dict())
    for col in ('gap','adr20'):
        cut=pd.qcut(x[col],3,labels=['lo','mid','hi'])
        for l in ['lo','mid','hi']: q(x[cut==l],f'{col} third {l} (pooled)')
    x['mo']=x.E.str[:7]; x['qt']=pd.to_datetime(x.E).dt.to_period('Q').astype(str); x['yr']=x.E.str[:4]
    for yr,g in x.groupby('yr'): q(g,'year '+yr)
    for col in ('qt','mo'):
        r=sorted((diff(x[x[col]!=k])[0],k) for k in x[col].unique())
        k=r[0][1]; print('leave one',col,'out: min',round(r[0][0],3),k,'max',round(r[-1][0],3),r[-1][1]); q(x[x[col]!=k],' without '+k)
    q(x[x.yr!='2020'],'without all 2020')
    m=x[x.mature==1]; big=m.nlargest(5,'R')[['ticker','E','R','fast']]; print(big.to_string(index=False))
