import sys,pickle,numpy as np,pandas as pd
sys.path.insert(0,'/Users/alvinfung/apollo_the_wise/scripts/probes/_scoreboard_wide_1221'); sys.dont_write_bytecode=True
import era_a_wide as X
A=X.A
F=list(A.Trade.__dataclass_fields__)
ev=[];tr={};
for y in (2017,2020,2021):
    e,t,cal=pickle.load(open(f't_{y}.pkl','rb'));ev+=e;tr.update(t)
ev=pd.DataFrame(ev,columns=['ticker','E','his','adr20','keep'])
c=pd.read_csv('/Users/alvinfung/apollo_the_wise/scripts/probes/_scoreboard_wide_1221/capture_wide.tsv',sep='\t',usecols=['E','ticker','his','year','keep','on_list','narrow','elig_rank','list_rank','listed_n'],keep_default_na=False,na_values=[''])
c=c[c.E<'2022']
d=ev.merge(c,on=['ticker','E'],how='left',suffixes=('','_c'),validate='1:1')
assert d.year.notna().all() and (d.keep==d.keep_c).all() and (d.his==d.his_c).all()
d=d[d.keep==1].copy()
d['L']=d.elig_rank.notna()
assert ((d.on_list==1)&(d.narrow==1)).equals(d.L)
call=set(d[d.his==1].E); d['call']=d.E.isin(call)
print('rows',len(d),'days',d.E.nunique(),'call days',len(call),'other days',d[~d.call].E.nunique(),'other rows',(~d.call).sum())
g=d[d.L].groupby('year');print((g.size()/d.groupby('year').E.nunique()).round(1).to_dict(), g.size().to_dict())
ix=list(zip(d.ticker,d.E))
def fld(n):
    i=F.index(n); return [tr[k][i] if k in tr else np.nan for k in ix]
d['filled']=[k in tr for k in ix]
d['mature']=[bool(tr[k][F.index('mature')]) if k in tr else False for k in ix]
d['R']=fld('realized_r');d['w']=fld('width')
d.loc[~d.mature,['R','w']]=np.nan
d['ret']=d.R*d.w*100
d['month']=d.E.str[:7]
d.to_pickle('d.pkl')
