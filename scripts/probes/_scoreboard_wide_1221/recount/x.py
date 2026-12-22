import pandas as pd,numpy as np
d=pd.read_pickle('d.pkl')
c=pd.read_csv('/Users/alvinfung/apollo_data/cb702_pre_v2/out/candidates_tl_com.tsv',sep='\t',usecols=['ticker','E','K','pivot','open_E','high_E','close_E'])
c=c[c.K=='tl'].drop_duplicates(['ticker','E']); z=d.merge(c,on=['ticker','E'])
print('high>pivot %.4f close>pivot %.3f'%((z.high_E>z['pivot']).mean(),(z.close_E>z['pivot']).mean()))
h=d[d.his==1]; print('his',len(h),'in LIST',h.L.sum(),'top5',(h.elig_rank<=5).sum())
for y in range(2017,2022):
    for n,m in (('L',d.L),('R',~d.L)):
        r=d[(d.year==y)&m&~d.call].R.dropna(); print(y,n,len(r),'mean %+.3f best %.0f 5R %.1f%% 10R %.1f%%'%(r.mean(),r.max(),100*(r>=5).mean(),100*(r>=10).mean()))
