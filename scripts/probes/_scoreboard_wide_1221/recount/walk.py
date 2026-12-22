import sys, pickle, time
sys.path.insert(0,'/Users/alvinfung/apollo_the_wise/scripts/probes/_scoreboard_wide_1221'); sys.dont_write_bytecode=True
import era_a_wide as X
A=X.A; t0=time.time(); ys={int(a) for a in sys.argv[1:]}
S=X.load(years=ys); res,_=A.walk_all(S, lambda *a,**k:None); T=A.trades_for(S,res,A.ENTRY,A.PRIMARY_ARM)
ev=[(e.ticker,e.E,int(e.his),e.adr20,int(e.keep)) for e in S['evs']]
tr={(k[1],k[2]):tuple(getattr(t,f) for f in t.__dataclass_fields__) for k,t in T.items()}
pickle.dump((ev,tr,S['Ds']['A'].cal),open('t_%d.pkl'%min(ys),'wb'))
print(ys,len(ev),len(tr),time.time()-t0)
