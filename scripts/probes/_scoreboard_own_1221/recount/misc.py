import pandas as pd, numpy as np, sys, pickle, json
SP=sys.argv[1]; W=pd.read_csv('../walk_2017_2018_2019_2020.tsv.gz',sep='\t',low_memory=False,keep_default_na=False,na_values=[''])
u=W[W.u_fill_minute.notna()].copy(); s=W[W.s_fill_minute.notna()].copy()
bk=[0,6.5,10.5,30.5,90.5,400]
for b,f in (('u',u),('s',s)):
    print(b,'by seat minute',f.groupby(pd.cut(f[b+'_seat_m'],bk))[b+'_cut_rs_2c'].agg(['size','mean']).round(3).to_dict())
    print(b,'by order kind',f.groupby(b+'_order_kind')[b+'_cut_rs_2c'].agg(['size','mean']).round(3).to_dict())
    print(b,'sum R top3 / total',f[b+'_cut_rs_2c'].nlargest(3).sum().round(1),f[b+'_cut_rs_2c'].sum().round(1))
yw=s.groupby(s.E.str[:4]).size(); um=u.groupby(u.E.str[:4]).u_cut_rs_2c.mean(); print('u mean at the slot book year mix',round((yw*um).sum()/yw.sum(),4))
print('Nov-Dec 2020 fills: u',(u.E>='2020-11').sum(),u.u_cut_rs_2c[u.E>='2020-11'].mean().round(3),' u without them',u.u_cut_rs_2c[u.E<'2020-11'].mean().round(4),' s',(s.E>='2020-11').sum(),s.s_cut_rs_2c[s.E>='2020-11'].mean().round(3),' s without',s.s_cut_rs_2c[s.E<'2020-11'].mean().round(4))
w=(s.s_level-s.s_placed_stop)/s.s_level; print('stop distance % of level: median',(100*w).median().round(2),' weight 0.2w: median % acct',(20*w).median().round(3))
for m in (1,.75,.5,.25): print(' risk mult',m,'share of s trades where it, not the 20% cap, sets size',(0.02*m<.2*w).mean().round(3))
# drawdown path dates
s['x']=s.s_cut_rs_2c*np.minimum(.02,.2*w); eq=pk=1.; book={}; by=dict(list(s.groupby('E'))); hit={}; under=0; ds=sorted(set(s.E)|set(s.s_free_date)); n12=0
for d in ds:
    if d in by:
        dd0=eq/pk-1; n12+=len(by[d]) if dd0<=-.12 else 0
        for r in by[d].itertuples(): book[r.s_free_date]=book.get(r.s_free_date,0)+r.x*eq
    eq+=book.pop(d,0); pk=max(pk,eq)
    for q in (.07,.12,.3,.5): 
        if eq/pk-1<=-q: hit.setdefault(q,d)
print('first day realised drawdown reached',hit,' slot trades bought while >=12% under the peak',n12,'of',len(s))
# his listed & narrow calls without the ticker guard (my replay)
U,S,A=pickle.load(open(f'{SP}/mine_v2.pkl','rb')); h=pd.read_csv('../his_calls_levels.tsv',sep='\t'); h=h[(h.E<='2020-12-31')&(h.on_list==1)&(h.narrow_file==1)]
r=[A[(e,t)] for e,t in zip(h.E,h.ticker) if (e,t) in A]; f=np.array([x['cut2'] for x in r if x['out']=='filled']); print('his listed narrow calls, no guard: filled',len(f),'mean',f.mean().round(3),'ex1',np.sort(f)[:-1].mean().round(3),'ex3',np.sort(f)[:-3].mean().round(3))
bl=[(e,t) for e,t in zip(h.E,h.ticker) if (e,t) in U and U[(e,t)]['out']=='blocked_ticker']; q=np.array([A[k]['cut2'] for k in bl if A[k]['out']=='filled']); print(' the 26 blocked: would fill',len(q),'mean',q.mean().round(3))
b=[A[k]['cut2'] for k,v in U.items() if v['out']=='blocked_ticker' and A[k]['out']=='filled']; print('all guard-blocked rows: would fill',len(b),'mean',np.mean(b).round(4))
