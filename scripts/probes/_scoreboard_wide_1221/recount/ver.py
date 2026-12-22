import sys,bisect,collections,numpy as np,pandas as pd
from datetime import date
sys.path.insert(0,'/Users/alvinfung/apollo_the_wise/scripts/probes/_scoreboard_wide_1221'); sys.dont_write_bytecode=True
import era_a_wide as X
S1,A,cb=X.S1,X.A,X.cb
from agents.market_intelligence.broker.breakout_v1_entry import narrow_of
d=pd.read_pickle('d.pkl')
c=pd.read_csv(X.HERE+'/capture_wide.tsv',sep='\t',usecols=['E','ticker','keep','on_list','narrow','elig_rank','list_rank','listed_n'])
rng=np.random.default_rng(99); days=[]
for y in range(2017,2022): days+=list(rng.choice(sorted(d[d.year==y].E.unique()),5,replace=False))
PAR=X._load(S1.PARITY_PATH,'_p'); st,_=PAR.P.setup(); facts,rows_at=PAR.P.G['facts'],PAR.P.G['rows_at']; cal=st.D.cal
sic2={}
for line in open(S1.SIC):
    f=line.rstrip('\n').split('|'); s=cb.sic2(f[3]) if len(f)>3 else None
    if s is not None: sic2[f[0]]=s
bad=0;n=0;nl=0
for E in days:
    E=str(E); ci=bisect.bisect_left(cal,date.fromisoformat(E))-1
    rows,*_=PAR.live_night(st,facts,rows_at,sic2,ci)
    on={r['ticker']:r for r in rows}; g=c[c.E==E]; keep=set(g[g.keep==1].ticker)
    el=[r['ticker'] for r in rows if r['ticker'] in keep and narrow_of({'narrow':r['gates'].get('narrow')})['ok']]
    er={t:i for i,t in enumerate(el,1)}
    for x in g.itertuples():
        n+=1
        mine=(x.ticker in on, er.get(x.ticker), on[x.ticker]['list_rank'] if x.ticker in on else None, len(rows))
        theirs=(x.on_list==1, None if np.isnan(x.elig_rank) else int(x.elig_rank), None if np.isnan(x.list_rank) else int(x.list_rank), x.listed_n)
        bad+=mine!=theirs
    nl+=len(el)
print('days',len(days),'rows',n,'LIST names',nl,'mismatches',bad)
