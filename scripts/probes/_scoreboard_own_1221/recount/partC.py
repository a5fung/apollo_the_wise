# attacks on the WALK's own rows (occupancy, seating, reachability, guard). python3 -B partC.py SP
import pandas as pd, numpy as np, sys, pickle, json, collections
pd.set_option('display.width',250,'display.max_columns',60)
SP=sys.argv[1]; W=pd.read_csv('../walk_2017_2018_2019_2020.tsv.gz',sep='\t',low_memory=False,keep_default_na=False,na_values=[''])
M={}; [M.update(pickle.load(open(f'{SP}/min_{y}.pkl','rb'))) for y in (2017,2018,2019,2020)]
dl=pd.read_pickle(SP+'/daily.pkl').merge(pd.read_pickle(SP+'/raw.pkl'),on=['ticker','d']).sort_values(['ticker','d']); D={t:g.set_index('d') for t,g in dl.groupby('ticker')}
CAL=[x.strip() for x in open('/Users/alvinfung/apollo_data/cb702_pre_v2/sessions.txt') if x.strip()]; CP={d:i for i,d in enumerate(CAL)}
# cost + raw scale on every fill, from raw close / adjusted close on E
for b in 'us':
    f=W[W[b+'_fill_minute'].notna()].copy()
    adj=np.array([D[t].c[e] for t,e in zip(f.ticker,f.E)]); raw=np.array([D[t].raw[e] for t,e in zip(f.ticker,f.E)])
    c=(f[b+'_cut_rs_0c']-f[b+'_cut_rs_2c'])*(f[b+'_level']-f[b+'_placed_stop']); want=.04*adj/raw
    print(b,'raw_factor==raw/adj',np.allclose(f.raw_factor,raw/adj,rtol=1e-6),' cost==4 raw cents',(abs(c/want-1)<1e-6).sum(),'of',len(f),' raw!=adj on',(abs(raw/adj-1)>.005).sum())
    unit=(f[b+'_level']-f[b+'_placed_stop'])*raw/adj
    print('  raw $ risk per share: pct', np.percentile(unit,[1,10,25,50,90]).round(3),' unit<=5c',(unit<=.05).sum(),' <=10c',(unit<=.10+1e-9).sum(), ' mean R of unit<=10c',f[b+'_cut_rs_2c'][unit<=.10+1e-9].mean().round(3),' rest',f[b+'_cut_rs_2c'][unit>.10+1e-9].mean().round(3),'raw price<3:',(raw<3).sum())
    held=f[b+'_sessions_held']; print('  held sessions median',held.median(),'p75',held.quantile(.75),'p90',held.quantile(.9),'max',held.max(),'mean',held.mean().round(2),' same-day exits',(f[b+'_free_date']==f.E).mean().round(3))
    # reachability
    bad=collections.Counter(); ex={}
    volraw=[]; 
    for r in f.itertuples():
        g=lambda k:getattr(r,b+'_'+k); mb=M[(r.E,r.ticker)][1]; x=mb[mb[:,0]==g('fill_minute')]; s=r.split_ratio
        if not len(x): bad['no bar at fill']+=1; continue
        x=x[0]; 
        if not x[3]*s-1e-6<=g('fill')<=x[2]*s+1e-6: bad['fill outside bar']+=1; ex['fill outside bar']=(r.E,r.ticker)
        volraw.append(x[5]*x[4])
        d=D[r.ticker]; ki=CP[r.E]; last=0
        for j,k,px,fr in json.loads(g('legs')):
            if fr==0: continue
            last=j; row=d.loc[CAL[ki+j]]
            if not row.l-1e-6<=px<=row.h+1e-6:
                bad['leg outside day range '+k]+=1; ex[k]=(r.E,r.ticker,j,k,px,row.l,row.h)
        if CAL[ki+last]!=g('free_date'): bad['free_date != last leg']+=1; ex['fd']=(r.E,r.ticker,g('free_date'),CAL[ki+last])
        if abs(sum(l[3] for l in json.loads(g('legs')))-1)>1e-6: bad['fractions != 1']+=1
    print('  reach',dict(bad),ex); v=np.array(volraw); print('  $ volume in the fill minute: p5/25/50',np.percentile(v,[5,25,50]).round(0),' <$20k',(v<20000).mean().round(3),' <$100k',(v<1e5).mean().round(3))
    R=f[b+'_cut_rs_2c'].values; print('  mean R where fill-minute $vol <20k',R[v<2e4].mean().round(3),'>=20k',R[v>=2e4].mean().round(3))
    print('  fill vs level: below',(f[b+'_fill']<f[b+'_level']-1e-6).sum(),'at',(abs(f[b+'_fill']-f[b+'_level'])<=1e-6).sum(),'above',(f[b+'_fill']>f[b+'_level']+1e-6).sum()); 
    q=np.sign((f[b+'_fill']-f[b+'_level']).round(6)); print('  mean R by that',f.groupby(q)[b+'_cut_rs_2c'].agg(['size','mean']).round(3).to_dict())
    print('  adverse_stop days',f[b+'_adverse_stop'].astype(str).eq('True').sum(),'mean R of them',f[b+'_cut_rs_2c'][f[b+'_adverse_stop'].astype(str)=='True'].mean())
    print('  status',f[b+'_cut_status'].value_counts().to_dict(),'fwd_end',f.fwd_end.value_counts().to_dict(),'immature',(f[b+'_mature'].astype(str)!='True').sum(),'cut!=uncut',(abs(f[b+'_cut_rs_2c']-f[b+'_rs_2c'])>1e-9).sum())
    f['trail_free']=[any(l[1]=='trail' for l in json.loads(x)) for x in f[b+'_legs']]
    if b=='s': sf=f
    else: uf=f
# occupancy of the slot book, minute by minute
sd={e:g for e,g in W.groupby('E')}; seat=W[W.s_seat_m.notna()]
P=[]; peak=collections.Counter(); full=0; bad=[]; hist=collections.Counter(); early=[]
fr={ (r.E,r.ticker):r for r in sf.itertuples()}; openp=[]; startc=[]
for e in sorted(W.E.unique()):
    openp=[r for r in openp if r.s_free_date>e or (r.s_free_date==e and not r.trail_free)]; startc.append(len(openp))
    g=sd[e]; st=g[g.s_seat_m.notna()]; ivs=[]
    for r in openp: ivs.append((0,999))
    for r in st.itertuples():
        if pd.notna(r.s_fill_minute):
            f=fr[(e,r.ticker)]; end=999 if f.s_free_date>e else (f.s_free_minute if pd.notna(f.s_free_minute) else 999)
            openp.append(f) if f.s_free_date>e else None
        else: end=r.s_cancel_m-1 if pd.notna(r.s_cancel_m) else 999
        ivs.append((r.s_seat_m,end))
    occ=np.array([sum(a<=t<=z for a,z in ivs) for t in range(0,391)]); peak[int(occ.max())]+=1; hist.update(occ[6:385].tolist())
    if occ.max()>5: bad.append((e,int(occ.max())))
    # every held name's first hold tick must see a full book; seats beat holds of the same tick by rank
    for r in g[g.s_hold_first_m.notna()].itertuples():
        t=int(r.s_hold_first_m); 
        if occ[t]<5: early.append((e,r.ticker,t,int(occ[t]),r.list_rank))
        same=st[(st.s_seat_m==t)]
        if len(same) and (same.list_rank>r.list_rank).any(): early.append(('RANK',e,r.ticker,t))
print('\nslot occupancy: max per day',dict(peak),' over five',bad[:5],' minute share full',hist[5]/sum(hist.values()),' held-but-not-full or rank breaks',len(early),early[:8])
print('open positions carried into the day: mean',np.mean(startc).round(2),collections.Counter(startc))
print('seat minutes',seat.s_seat_m.describe().round(1).to_dict(),' seats at 09:36',(seat.s_seat_m==6).mean().round(3)); print('days with a seat',seat.E.nunique(),'of',W.E.nunique())
# ticker guard in the no-slot book
uo=collections.defaultdict(list); viol=0; allf=collections.defaultdict(list)
for r in uf.itertuples(): allf[r.ticker].append((r.E,r.u_free_date,r.trail_free))
for t,x in allf.items():
    x.sort(); 
    for a,c in zip(x,x[1:]): viol+= not (a[1]<c[0] or (a[1]==c[0] and a[2]))
bl=W[W.u_outcome=='blocked_ticker']; nof=[(r.E,r.ticker) for r in bl.itertuples() if not any(a<r.E and (z>r.E or (z==r.E and not tr)) for a,z,tr in allf[r.ticker])]
print('\nguard: overlapping fills',viol,' blocks',len(bl),' blocks with no open earlier fill',len(nof),nof[:5])
inwin=0; cnt=0
for r in W[W.u_break_m.notna()].itertuples():
    if any(a<r.E and (z>r.E or (z==r.E and not tr)) for a,z,tr in allf[r.ticker]): inwin+=1
print('break-days inside an open position of the same name',inwin,' position-days held overnight',int(uf.u_sessions_held.sum()),' blocks per fill',round(len(bl)/len(uf),2))
bl=bl.assign(pos=[ [ (a) for a,z,tr in allf[r.ticker] if a<r.E and (z>r.E or (z==r.E and not tr))][0] if any(a<r.E and (z>r.E or (z==r.E and not tr)) for a,z,tr in allf[r.ticker]) else None for r in bl.itertuples()])
k=bl.groupby(['ticker','pos']).size(); print('blocking positions',len(k),'max blocks by one position',k.sort_values(ascending=False).head(4).to_dict()); print('blocks by year',bl.groupby(bl.E.str[:4]).size().to_dict())
