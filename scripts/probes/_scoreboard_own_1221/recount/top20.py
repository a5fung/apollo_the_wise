import pandas as pd, numpy as np, sys, pickle, json
SP=sys.argv[1]; W=pd.read_csv('../walk_2017_2018_2019_2020.tsv.gz',sep='\t',low_memory=False,keep_default_na=False,na_values=[''])
M=pickle.load(open(SP+'/min_2020.pkl','rb')); [M.update(pickle.load(open(f'{SP}/min_{y}.pkl','rb'))) for y in (2017,2018,2019)]
dl=pd.read_pickle(SP+'/daily.pkl').merge(pd.read_pickle(SP+'/raw.pkl'),on=['ticker','d']).sort_values(['ticker','d'])
sg=pd.read_csv('/Users/alvinfung/apollo_data/cb702_pre_v2/symbol_guard.tsv',sep='\t',keep_default_na=False,dtype=str).set_index('symbol')
for b in 'su':
  for r in W[W[b+'_fill_minute'].notna()].nlargest(10,b+'_cut_rs_2c').itertuples():
    g=lambda k:getattr(r,b+'_'+k); d=dl[dl.ticker==r.ticker].reset_index(drop=True); i=d.index[d.d==r.E][0]
    print(f"\n#### {b} {r.ticker} {r.E} rank {r.list_rank} R {g('cut_rs_2c'):.2f} (uncut {g('rs_2c'):.2f}, own-risk {g('cut_r_2c'):.1f}) level {g('level')} fill {g('fill')} @m{int(g('fill_minute'))} placed {g('placed_stop')} stop {g('stop')} raw_factor {r.raw_factor:.3f} split_ratio {r.split_ratio} {g('cut_status')} free {g('free_date')} fwd_end {r.fwd_end} break_after {r.break_after_E}")
    print('  legs',[(l[0],l[1],round(l[2],2),round(l[3],2)) for l in json.loads(g('legs'))]); s=sg.loc[r.ticker]; print('  guard',s['breaks'],s['flags'],s['first'],s['last'])
    mb=M[(r.E,r.ticker)][1]; f=g('fill_minute'); x=mb[(mb[:,0]>=f-2)&(mb[:,0]<=f+2)]; print('  min',' | '.join('%d o%.3f h%.3f l%.3f c%.3f v%d'%tuple(y) for y in x))
    j=d.index[d.d==g('free_date')][0]; h=d.loc[i-2:j+1]; h=h.assign(rf=h.raw/h.c, ret=d.c.pct_change()); 
    print('  biggest daily moves in hold:',[(a,round(z,3)) for a,z in h.iloc[2:].nlargest(3,'ret')[['d','ret']].values],'min',round(h.iloc[2:].ret.min(),3),' raw/adj in hold',h.rf.round(3).min(),h.rf.round(3).max(),' gaps in sessions',None)
    k=h if len(h)<=9 else h.iloc[np.unique(np.r_[0:5,np.linspace(5,len(h)-3,5).astype(int),len(h)-3:len(h)])]
    print(k[['d','o','h','l','c','raw','v']].round(3).to_string(index=False,header=False))
