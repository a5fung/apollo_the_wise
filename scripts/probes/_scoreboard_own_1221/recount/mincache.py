# pull the minute bars for the population's (E,ticker) pairs, own reader; one pickle per year. population = my own filter on list_all
import pandas as pd, numpy as np, sys, os, gzip, io, pickle
SP,Y=sys.argv[1],sys.argv[2]
D=['/Users/alvinfung/apollo_data/cb702_pre_v2/minutes','/Users/alvinfung/apollo_data/bv1_own_1221/minutes']
L=pd.read_csv('../list_all.tsv.gz',sep='\t',keep_default_na=False,na_values=[''],dtype={'ticker':str},low_memory=False)
L=L[(L.E.str[:4]==Y)&(L.E<='2020-12-31')&(L.narrow==1)&(L.identity_break==0)&(L.high_E>L.level)]
L=L[['E','ticker','list_rank','level','adr20','high_E','low_E','close_E','open_E']]; L.to_pickle(f'{SP}/pop_{Y}.pkl')
done=[]
for d in D:
    x=pd.read_csv(d+'/_done.psv',sep='|',header=None,names=['E','t','n','st'],keep_default_na=False,dtype=str); x=x[x.E.str[:4]==Y]; done.append({(a,b):c for a,b,c in zip(x.E,x.t,x.st)})
out={}
for e,g in L.groupby('E'):
    want=set(g.ticker)
    for i,d in enumerate(D):
        w={t for t in want if (e,t) in done[i]}; want-=w
        if not w: continue
        p=f'{d}/{e}.psv.gz'
        b=pd.read_csv(p,sep='|',header=None,names=['t','m','o','h','l','c','v'],keep_default_na=False,dtype={'t':str}) if os.path.exists(p) else None
        if b is not None: b=b[b.t.isin(w)]; G={t:x[['m','o','h','l','c','v']].to_numpy(float) for t,x in b.groupby('t')}
        else: G={}
        for t in w: out[(e,t)]=(i,G.get(t),done[i][(e,t)])
    for t in want: out[(e,t)]=(None,None,'unasked')
pickle.dump(out,open(f'{SP}/min_{Y}.pkl','wb'))
from collections import Counter
print(Y,len(L),Counter((v[0],v[1] is None) for v in out.values()))
