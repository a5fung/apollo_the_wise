"""V2 recomputed a second way (pandas, own pace5 from the raw minute files on a random 300 fills)."""
import glob, gzip, os, numpy as np, pandas as pd
w=pd.read_csv("walk_2017_2018_2019_2020.tsv.gz",sep="\t",low_memory=False,keep_default_na=False); w=w[w.u_fill_minute!=""].copy(); w["R"]=w.u_cut_rs_2c.astype(float)
p=pd.concat(pd.read_csv(f,sep="\t",keep_default_na=False) for f in ("pace5_2017_2018_2019.tsv","pace5_2020.tsv")); w=w.merge(p,on=["E","ticker"],how="left",validate="1:1"); assert w.pace5.notna().all()
c=pd.read_csv("his_calls_levels.tsv",sep="\t",keep_default_na=False); w["call"]=w.E.isin(set(c.E)); w["fast"]=w.pace5.astype(float)>=.033
for n,q in (("deciding",w[~w.call]),("call days",w[w.call]),("all",w)):
    g=q.groupby(["E","fast"]).R.agg(["mean","size"]).unstack().dropna(); d=g["mean"][True]-g["mean"][False]; k=g["size"][True]; t=pd.DataFrame({"m":g.index.str[:7],"s":d*k,"k":k}).groupby("m").sum()
    r=np.random.RandomState(5); b=[(lambda x:x.s.sum()/x.k.sum())(t.iloc[r.randint(0,len(t),len(t))]) for _ in range(4000)]
    print(n,"fast",q[q.fast].R.agg(["size","mean"]).round(3).tolist(),"slow",q[~q.fast].R.agg(["size","mean"]).round(3).tolist(),"matched",round((d*k).sum()/k.sum(),3),np.percentile(b,[2.5,97.5]).round(3),"share of draws <= 0",round(np.mean(np.array(b)<=0),3),"months",len(t))
