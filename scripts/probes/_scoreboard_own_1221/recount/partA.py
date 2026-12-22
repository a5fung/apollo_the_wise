# Part A: read the walk file only. Bootstrap: resample the calendar months of E (with replacement), pooled mean of the drawn trades.
import pandas as pd, numpy as np
d=pd.read_csv('../walk_2017_2018_2019_2020.tsv.gz',sep='\t',low_memory=False,keep_default_na=False,na_values=[''])
assert d.E.max()<='2020-12-31'
print('rows',len(d),'E',d.E.min(),d.E.max(),'dup',d.duplicated(['E','ticker']).sum())
def book(b):
    f=d[d[b+'_fill_minute'].notna()].copy(); r=f[b+'_cut_rs_2c']; s=np.sort(r.values)[::-1]
    print('\n=====',b,'n',len(f),'nan R',r.isna().sum())
    print('mean %.4f  ex1 %.4f  ex3 %.4f  median %.4f'%(r.mean(),s[1:].mean(),s[3:].mean(),r.median()))
    print('0c mean %.4f | uncut 2c %.4f | own-risk r_2c cut %.4f'%(f[b+'_cut_rs_0c'].mean(),f[b+'_rs_2c'].mean(),f[b+'_cut_r_2c'].mean()))
    print('win %.2f%%  >=5 %d %.2f%%  >=10 %d %.2f%%'%(100*(r>0).mean(),(r>=5).sum(),100*(r>=5).mean(),(r>=10).sum(),100*(r>=10).mean()))
    y=f.groupby(f.E.str[:4])[b+'_cut_rs_2c'].agg(['size','mean']); print(y.round(4).T.to_string()); print('years equal %.4f'%y['mean'].mean())
    g=f.groupby(f.E.str[:7])[b+'_cut_rs_2c'].agg(['sum','size']); S,N=g['sum'].values,g['size'].values
    allm=pd.period_range('2017-03','2020-12',freq='M'); print('months with fills',len(g),'of',len(allm))
    for seed in (702,1,2):
        rng=np.random.default_rng(seed); ix=rng.integers(0,len(g),(2000,len(g))); m=S[ix].sum(1)/N[ix].sum(1)
        print(' seed',seed,'95%% [%.4f, %.4f]  share<=0 %.3f'%(*np.percentile(m,[2.5,97.5]),(m<=0).mean()))
    print(f.nlargest(5,b+'_cut_rs_2c')[['E','ticker',b+'_level',b+'_fill',b+'_placed_stop',b+'_cut_status',b+'_cut_rs_2c']].to_string())
    return f
F={b:book(b) for b in 'us'}
s=F['s'].copy(); s['wt']=np.minimum(.02,.20*(s.s_level-s.s_placed_stop)/s.s_level); s['x']=s.s_cut_rs_2c*s.wt
print('cap binds share s',(s.wt<.02).mean(),' mean pct acct per trade s ',100*s.x.mean())
def acct(t):
    # equity used at a buy day E = everything booked with free_date < E
    ev=[]; pend=[]; eq=1.0; curve=[(None,1.0)]
    days=sorted(set(t.E)|set(t.s_free_date)); byE={k:g for k,g in t.groupby('E')}
    book={}
    for x in days:
        # at start of day x, eq includes all bookings dated before x
        for _,r in (byE[x].iterrows() if x in byE else []): book.setdefault(r.s_free_date,[]).append((r.x*eq))
        eq+=sum(book.pop(x,[])); curve.append((x,eq))
    assert not book
    v=np.array([c[1] for c in curve]); dd=v/np.maximum.accumulate(v)-1; i=dd.argmin()
    pk=v[:i+1].argmax(); return eq,dd.min(),curve[pk][0],curve[i][0]
print('account all',acct(s)); print('account ex best',acct(s.drop(s.s_cut_rs_2c.idxmax())),'best',s.loc[s.s_cut_rs_2c.idxmax(),['E','ticker','x']].tolist())
s2=s.copy()
yr=s.groupby(s.E.str[:4]).x.agg(['size','sum','mean']);print(yr)
# his calls
h=pd.read_csv('../his_calls_levels.tsv',sep='\t'); h=h[h.E<='2020-12-31']; print('\nhis calls',len(h),'days',h.E.nunique())
print('on_list',h.on_list.sum(),'narrow_file',(h.narrow_file==1).sum(),'narrow_gate',(h.narrow_gate==1).sum()); print(pd.crosstab([h.on_list,h.narrow_file.fillna(-1)],h.narrow_gate.fillna(-1)))
ln=h[(h.on_list==1)&(h.narrow_file==1)]
m=ln.merge(d,on=['E','ticker'],how='left',suffixes=('_h',''),indicator=True)
print('listed & narrow',len(ln),'in walk',(m._merge=='both').sum(),'absent',(m._merge!='both').sum(),' absent with high<=level',((m._merge!='both')&(m.high_E<=m.level)).sum())
print(m[m._merge=='both'].u_outcome.value_counts().to_string()); print(m[m._merge=='both'].u_reason.fillna('-').str.split(' ').str[0].value_counts().to_string())
for b in 'us':
    r=m[b+'_cut_rs_2c'].dropna(); print(b,'filled',len(r),'mean %.4f win %.3f ex1 %.4f'%(r.mean(),(r>0).mean(),r.sort_values().iloc[:-1].mean()), 'top',r.nlargest(3).round(2).tolist(), m[m[b+'_cut_rs_2c'].notna()].groupby(m.E.str[:4])[b+'_cut_rs_2c'].agg(['size','mean']).round(3).to_dict())
