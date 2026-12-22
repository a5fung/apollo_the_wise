# compare my replay with the walk, field by field. python3 -B compare.py SP TAG
import pandas as pd, numpy as np, sys, pickle, json
pd.set_option('display.width',260,'display.max_columns',60,'display.max_rows',200)
SP,TAG=sys.argv[1:3]; U,S,A=pickle.load(open(f'{SP}/mine_{TAG}.pkl','rb'))
W=pd.read_csv('../walk_2017_2018_2019_2020.tsv.gz',sep='\t',low_memory=False,keep_default_na=False,na_values=['']); keep={}
for b,X in (('u',U),('s',S)):
    m=pd.DataFrame([dict(E=k[0],ticker=k[1],**{x:v.get(x) for x in('out','fm','fill','level','ps','stop','cut2','rs2','status','cut_status','free','free_min','held','seat','kind','at','sc','gapflag','raw')}) for k,v in X.items()])
    j=W.merge(m,on=['E','ticker'],how='outer',indicator=True); assert (j._merge=='both').all(); keep[b]=j
    wf=j[b+'_fill_minute'].notna(); mf=j.out=='filled'; print('\n==',b,'walk fills',wf.sum(),'mine',mf.sum(),'both',(wf&mf).sum(),'walk only',(wf&~mf).sum(),'mine only',(mf&~wf).sum())
    print(pd.crosstab(j[b+'_outcome'].fillna('NA/'+j.minutes),j.out).to_string())
    x=j[wf&mf]; ok=lambda a,b_,t: ((a-b_).abs()<=t)
    print('level',ok(x[b+'_level'],x.level,1e-4).mean(),'fillmin',(x[b+'_fill_minute']==x.fm).mean(),'fill',ok(x[b+'_fill'],x.fill,1e-4).mean(),'placed_stop',ok(x[b+'_placed_stop'],x.ps,1e-4).mean(),'stop',ok(x[b+'_stop'],x.stop,1e-4).mean(),'free',(x[b+'_free_date']==x.free).mean(),'status',(x[b+'_status']==x.status).mean())
    dd=(x[b+'_cut_rs_2c']-x.cut2).abs(); print('cut R within .02:',(dd<=.02).sum(),'of',len(x),' uncut',((x[b+'_rs_2c']-x.rs2).abs()<=.02).sum())
    q=x.assign(diff=x[b+'_cut_rs_2c']-x.cut2)[dd>.02]; c=['E','ticker','split_ratio','sc',b+'_level','level',b+'_seat_m','seat',b+'_fill_minute','fm',b+'_fill','fill',b+'_placed_stop','ps',b+'_stop','stop',b+'_cut_status','cut_status',b+'_free_date','free',b+'_cut_rs_2c','cut2']
    print('sum of diffs',q['diff'].sum()); print(q.sort_values('diff',key=abs,ascending=False)[c].head(40).to_string() if len(q) else 'no mismatches')
    z=x[(x[b+'_fill_minute']!=x.fm)]; print('fill-minute differs:',z[c].to_string() if len(z) else 'none')
    # the asked-for sample: 10 best of this book; for u also 150 random fills (rows sorted by E,ticker; rng default_rng(99).choice without replacement)
    f=x.sort_values(['E','ticker']).reset_index(drop=True); d2=(f[b+'_cut_rs_2c']-f.cut2).abs()
    print('10 best within .02:',(d2[f[b+'_cut_rs_2c'].nlargest(10).index]<=.02).sum())
    if b=='u': ix=np.random.default_rng(99).choice(len(f),150,replace=False); print('150 random (seed 99) within .02:',(d2[ix]<=.02).sum())
pickle.dump(keep,open(f'{SP}/cmp_{TAG}.pkl','wb'))
