import pandas as pd, numpy as np, sys, pickle, json
SP=sys.argv[1]; W=pd.read_csv('../walk_2017_2018_2019_2020.tsv.gz',sep='\t',low_memory=False,keep_default_na=False,na_values=[''])
J=pickle.load(open(SP+'/cmp_v2.pkl','rb'))['u']; x=J[J.u_fill_minute.notna()]; q=x[~((x.u_stop-x['stop']).abs()<=1e-4)]; print('stop disagreements',len(q),q.u_status.value_counts().to_dict())
M=pickle.load(open(SP+'/min_2017.pkl','rb')); mb=M[('2017-07-05','MRAM')][1]; print('MRAM',mb[(mb[:,0]>=84)&(mb[:,0]<=89)].tolist())
c=float(mb[mb[:,0]==86][0,4]) if (mb[:,0]==86).any() else None; print('latest',c,'python round',round(c*1.002,2),'numpy round',round(np.float64(c)*1.002,2),repr(c*1.002))
# chase ties
v1=pickle.load(open(SP+'/mine_v1.pkl','rb')); v2=pickle.load(open(SP+'/mine_v2.pkl','rb'))
JJ=pickle.load(open(SP+'/cmp_v1.pkl','rb'))
for b,i in (('u',0),('s',1)):
    A=pickle.load(open(SP+'/mine_v2.pkl','rb'))[2]; k=[z for z,v in v1[2].items() if v['out']=='filled' and A[z]['out']=='refused_chase']
    if b=='u':
        print('chase ties, every-name-alone rows flipped v1->v2',len(k),'v1 mean R',np.mean([v1[2][z]['cut2'] for z in k]).round(3))
    k=[z for z,v in v1[i].items() if v['out']=='filled' and v2[i][z]['out']=='refused_chase']; print(b,'book flipped',len(k),'v1 mean R',np.mean([v1[i][z]['cut2'] for z in k]).round(3),'sum',np.sum([v1[i][z]['cut2'] for z in k]).round(1))
    if b=='u':
        from collections import Counter; r=[]
        for e,t in k:
            v=v1[0][(e,t)]; m=pickle.load(open(f'{SP}/min_{e[:4]}.pkl','rb'))[(e,t)][1] if False else None
# asked sample drawn from ALL walk fills; no fill in mine = mismatch
for tag in ('v1','v2'):
    J=pickle.load(open(f'{SP}/cmp_{tag}.pkl','rb'))
    for b in 'us':
        f=J[b][J[b][b+'_fill_minute'].notna()].sort_values(['E','ticker']).reset_index(drop=True); ok=((f[b+'_cut_rs_2c']-f.cut2).abs()<=.02)
        print(tag,b,'all',ok.sum(),'/',len(f),'top10',ok[f[b+'_cut_rs_2c'].nlargest(10).index].sum(),'random150' if b=='u' else '',ok[np.random.default_rng(99).choice(len(f),150,replace=False)].sum() if b=='u' else '')
# later-session stops in the slot book
s=W[W.s_fill_minute.notna()]; n=g=0
for r in s.itertuples():
    l=json.loads(r.s_legs)[-1]
    if r.s_status=='stopped': n+=1; g+= l[1]=='stop_gap'
print('s later-session stop-outs',n,'opened under the stop',g,'| stall cuts',(s.s_status=='time_exit').sum())
for b in 'us':
    f=W[W[b+'_fill_minute'].notna()]; m=f[b+'_free_date']>='2021'; print(b,'exits dated 2021:',m.sum(),'sum R',f[b+'_cut_rs_2c'][m].sum().round(1),'of',f[b+'_cut_rs_2c'].sum().round(1),' top10 in 2021',(f.nlargest(10,b+'_cut_rs_2c')[b+'_free_date']>='2021').sum())
