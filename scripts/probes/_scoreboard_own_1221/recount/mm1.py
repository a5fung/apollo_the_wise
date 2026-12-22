import pandas as pd, numpy as np, sys, pickle
pd.set_option('display.width',260,'display.max_columns',60,'display.max_rows',200)
SP=sys.argv[1]; d=pd.read_pickle(SP+'/daily.pkl'); U,S,A=pickle.load(open(f'{SP}/mine_v1.pkl','rb')); J=pickle.load(open(f'{SP}/cmp_v1.pkl','rb'))['u']
for t,e,x in (('RAD','2020-02-07','2020-02-28'),('GDS','2018-02-14','2018-02-28'),('NVCR','2018-03-02','2018-03-28')):
    g=d[d.ticker==t].sort_values('d'); g['sma']=g.c.rolling(20).mean(); g['diff']=g.c-g.sma; print(t,e,U[(e,t)]['legs']); print(J[(J.E==e)&(J.ticker==t)].u_legs.iloc[0]); 
    pd.set_option('display.precision',17); print(g[(g.d>=e)&(g.d<=x)][['d','o','h','l','c','diff']].to_string()); pd.reset_option('display.precision')
q=J[(J.u_outcome=='chase_capped')&(J.out=='filled')]; q=q.assign(ratio=0.0); print(q[['E','ticker','u_level','ps','fill','kind','at','seat','u_reason']].head(12).to_string())
print(J[(J.u_outcome=='skipped_at_seat')].u_reason.value_counts().to_string()[:300])
