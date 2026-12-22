exec(open('reads.py').read())
print('READ1')
for n,m in sets.items(): row(n,d[m],L,R_)
for y in range(2017,2022): row(f'other {y}',d[o&(d.year==y)],L,R_)
print('READ2 top5 - rest of LIST')
for n,m in list(sets.items())[:3]: row(n,d[m],T5,T5r)
for y in range(2017,2022): row(f'other {y}',d[o&(d.year==y)],T5,T5r,full=False)
print('BREAK')
for n,m in sets.items():
    print('--',n)
    row(' equal-day',d[m],L,R_,wt='eq'); row(' cap10',d[m],L,R_,cap=10); row(' cap10 eqday',d[m],L,R_,cap=10,wt='eq',full=False)
    row(' %ret (R*width*100)',d[m],L,R_,v='ret',full=False)
    row(' REST adr>=4.25',d[m],L,R_&(d.adr20>=.0425),full=False)
row('other 17-19',d[o&(d.year<2020)],L,R_); row('other 17-19 top5',d[o&(d.year<2020)],T5,T5r)
x=d[o&e].copy()
for v in ('adr20','w'):
    base=x if v=='adr20' else x[x.mature]
    cut=base[v].quantile([1/3,2/3]).values
    x['t']=np.searchsorted(cut,x[v]); x.loc[x[v].isna(),'t']=-1
    print(v,'cuts',cut.round(4),'median L/REST',x[x.L&x.mature][v].median(),x[~x.L&x.mature][v].median())
    for t in range(3):
        row(f' {v} third {t+1}',x[x.t==t],L,R_,full=False)
S=np.searchsorted
print('structure (mature fills)')
d['px']=np.nan
for n,m in sets.items():
    for nm,s in (('LIST',L),('REST',R_)):
        z=d[m&s]; print(f"{n:12s} {nm} rows {len(z)} fillrate {z.filled.mean():.3f} immature/fill {1-z.mature.sum()/z.filled.sum():.4f} adr med {z.adr20.median():.4f} width med {z.w.median():.4f} >=5R {100*(z.R.dropna()>=5).mean():.1f}% >=10R {100*(z.R.dropna()>=10).mean():.1f}%")
print('pool mean R (all kept, mature)')
for y in range(2017,2022):
    z=d[(d.year==y)&d.R.notna()]
    z=z.assign(c=z.call.map({True:'c',False:'o'})); g=z.groupby(['month','c']).R.agg(['mean','size']).unstack()
    if ('size','c') not in g: print(y,'no call days; other',z[~z.call].R.mean(),'LIST',z[z.L].R.mean(),'REST',z[~z.L].R.mean()); continue
    both=g.dropna(); w=both[('size','c')]
    dm=((both[('mean','c')]-both[('mean','o')])*w).sum()/w.sum()
    print(y,'other %+.3f (n %d)'%(z[~z.call].R.mean(),(~z.call).sum()),'call %+.3f (n %d)'%(z[z.call].R.mean(),z.call.sum()),'within-month call-other %+.3f, months %d'%(dm,len(both)),
          'LIST call/other %+.3f/%+.3f REST %+.3f/%+.3f'%(z[z.call&z.L].R.mean(),z[~z.call&z.L].R.mean(),z[z.call&~z.L].R.mean(),z[~z.call&~z.L].R.mean()))
