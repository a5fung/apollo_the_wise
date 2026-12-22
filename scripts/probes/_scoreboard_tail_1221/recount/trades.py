import sys,pickle,time
sys.path.insert(0,'/Users/alvinfung/apollo_the_wise/scripts/probes/_scoreboard_tail_1221')
import era_a as X, pandas as pd
A=X.A; t0=time.time()
S=X.load(); S['evs']=[e for e in S['evs'] if e.year<=2020]
assert max(e.E for e in S['evs'])<'2021'
res,_=A.walk_all(S,lambda *a,**k:None); T=A.trades_for(S,res,A.ENTRY,A.PRIMARY_ARM)
ev=pd.DataFrame([dict(ticker=e.ticker,E=e.E,keep_ev=int(e.keep),gap=None,adr20=e.adr20,his_ev=int(e.his),filled=int(('A',e.ticker,e.E) in T),
  mature=int(('A',e.ticker,e.E) in T and T[('A',e.ticker,e.E)].mature),
  R=T[('A',e.ticker,e.E)].realized_r if ('A',e.ticker,e.E) in T else None,
  fm=T[('A',e.ticker,e.E)].fill_minute if ('A',e.ticker,e.E) in T else None) for e in S['evs']])
ev.to_csv('trades.tsv',sep='\t',index=False)
pickle.dump((T,S['Ds']['A'].cal,min(e.E for e in S['evs'] if e.keep)),open('T.pkl','wb'))
x=T.get(('A','SOL','2020-12-14')); print('events',len(ev),'filled',len(T),'SOL',x and x.realized_r,'fillmin<5',int((ev.fm<5).sum()),'min fm',ev.fm.min(),f'{time.time()-t0:.0f}s')
