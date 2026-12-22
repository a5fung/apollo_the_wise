import numpy as np,pandas as pd
d=pd.read_pickle('d.pkl')
def pair(x,a,b,v='R',wt='fills',drop=False):
    x=x[x[v].notna()]; A=x[a.loc[x.index]]; B=x[b.loc[x.index]]
    if drop: A=A.drop(A[v].idxmax()); B=B.drop(B[v].idxmax())
    ga=A.groupby('E')[v].agg(['mean','size']); gb=B.groupby('E')[v].mean()
    j=ga.join(gb.rename('b'),how='inner')
    w=j['size'] if wt=='fills' else pd.Series(1.0,index=j.index)
    j['s']=(j['mean']-j.b)*w; j['w']=w
    return A,B,j
def boot(j,by='month'):
    k=j.index.str[:7] if by=='month' else j.index
    m=j.groupby(k)[['s','w']].sum().values
    r=np.random.default_rng(702); i=r.integers(0,len(m),(2000,len(m)))
    q=m[i].sum(1); return np.percentile(q[:,0]/q[:,1],[2.5,97.5])
def row(name,x,a,b,v='R',wt='fills',cap=None,full=True):
    if cap: x=x.assign(**{v:x[v].clip(upper=cap)})
    A,B,j=pair(x,a,b,v,wt); diff=j.s.sum()/j.w.sum(); lo,hi=boot(j); 
    s=f"{name:26s} fills {len(A):5d}/{len(B):5d} mean {A[v].mean():+.3f}/{B[v].mean():+.3f} days {len(j):4d} diff {diff:+.3f} [{lo:+.3f},{hi:+.3f}]"
    if full:
        _,_,j2=pair(x,a,b,v,wt,drop=True); dl,dh=boot(j,'day')
        s+=f" dayboot [{dl:+.3f},{dh:+.3f}] exbest {j2.s.sum()/j2.w.sum():+.3f} (best {A[v].max():.1f}/{B[v].max():.1f})"
    print(s)
L=d.L; R_=~d.L
T5=d.L&(d.elig_rank<=5); T5r=d.L&(d.elig_rank>5)
o=~d.call; e=d.year<=2020
sets={'call 17-20':d.call&e,'OTHER 17-20':o&e,'other 2021':o&~e,'call 2021':d.call&~e}
