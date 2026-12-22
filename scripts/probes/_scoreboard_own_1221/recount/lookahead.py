# do the list level / ADR20 of every walked row use only bars before E? ADR20 from the 20 sessions to D; level never above the 5-day high of the sessions before E
import pandas as pd, numpy as np, sys
SP=sys.argv[1]; P=pd.concat([pd.read_pickle(f'{SP}/pop_{y}.pkl') for y in (2017,2018,2019,2020)]); d=pd.read_pickle(SP+'/daily.pkl').sort_values(['ticker','d']); D={t:(g.d.to_numpy(),g[['o','h','l','c']].to_numpy(float)) for t,g in d.groupby('ticker')}
a=[];l5=[];leq=[]; incl=[]
for r in P.itertuples():
    ds,B=D[r.ticker]; k=np.searchsorted(ds,r.E); w=B[max(0,k-20):k]; a.append(((w[:,1]-w[:,2])/w[:,3]).mean()/r.adr20-1); x=B[max(0,k-5):k,1].max(); l5.append(r.level<=x+.0051); leq.append(np.isclose(B[max(0,k-60):k,1],r.level,atol=.0051).any()); w1=B[max(0,k-19):k+1]; incl.append(((w1[:,1]-w1[:,2])/w1[:,3]).mean()/r.adr20-1)
a,incl=np.abs(a),np.abs(incl); print('rows',len(P),'ADR20 equal using bars before E: %.4f'%(a<1e-3).mean(),' if E itself were included: %.4f'%(incl<1e-3).mean(),' level<=prior 5-day high %.4f'%np.mean(l5),' level is a high of the 60 sessions before E %.4f'%np.mean(leq))
