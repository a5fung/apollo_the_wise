import pandas as pd, numpy as np, gzip, collections
D='/Users/alvinfung/apollo_data/cb702_pre_v2'; R='/Users/alvinfung/apollo_the_wise/scripts/probes/_scoreboard_s1_1129/'
his=pd.read_csv(R+'his_calls_on_our_list.tsv',sep='\t'); days=sorted({d for d in his.E if d<'2021'})
c=pd.read_csv(D+'/out/candidates_tl_com.tsv',sep='\t',usecols=['ticker','D','E','K','adv20_vol_D','vol_E'],keep_default_na=False,na_values=[''],low_memory=False)
c=c[c.E.isin(days)]
first_raw=c.drop_duplicates(['ticker','E']); tl=c[c.K=='tl'].drop_duplicates(['ticker','E'])
m=tl.merge(first_raw,on=['ticker','E'],suffixes=('','_raw'))
print('days',len(days),'keys',len(tl),'adv differs first-tl vs first-raw',int((~np.isclose(m.adv20_vol_D,m.adv20_vol_D_raw,equal_nan=True)).sum()))
rows=[];dups=0;neg=0
for E,g in tl.groupby('E'):
    want=set(g.ticker); f5=collections.Counter(); day=collections.Counter(); n5=collections.Counter(); seen=set()
    with gzip.open(f'{D}/minutes/{E}.psv.gz','rt') as fh:
        for line in fh:
            q=line.rstrip('\n').split('|')
            if q[0] in want:
                mn=int(q[1]); v=float(q[6]); k=(q[0],mn)
                dups+=k in seen; seen.add(k); neg+=mn<0
                day[q[0]]+=v
                if 0<=mn<5: f5[q[0]]+=v; n5[q[0]]+=1
    for r in g.itertuples():
        rows.append((r.ticker,E,r.D,f5[r.ticker],n5[r.ticker],day[r.ticker],r.adv20_vol_D,r.vol_E))
p=pd.DataFrame(rows,columns=['ticker','E','D','f5','n5','daysh','adv','vol_E'])
p['pace']=np.where(p.adv>0,p.f5/p.adv.where(p.adv>0),np.nan)
p.to_csv('pace.tsv',sep='\t',index=False)
print('dup',dups,'neg',neg,'rows',len(p),'adv<=0/nan',int((~(p.adv>0)).sum()),'f5==0',int((p.f5==0).sum()))
