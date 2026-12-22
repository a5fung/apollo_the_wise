# one stream of the daily store -> per-ticker arrays for the walk's tickers
import pandas as pd, sys, os
SP=sys.argv[1]; P='/Users/alvinfung/apollo_data/cb702_pre_v2/'
t=set(pd.read_csv('../walk_2017_2018_2019_2020.tsv.gz',sep='\t',usecols=['ticker'],keep_default_na=False).ticker)|set(pd.read_csv('../his_calls_levels.tsv',sep='\t',keep_default_na=False).ticker)
def go(f,cols,out):
    o=[c[c.ticker.isin(t)] for c in pd.read_csv(P+f,header=None,names=cols,chunksize=2_000_000,keep_default_na=False,na_values=[''],dtype={'ticker':str,'d':str})]
    x=pd.concat(o); x=x[x.d>='2016-10-01']; x.to_pickle(SP+'/'+out); print(f,len(x),x.ticker.nunique(),x.isna().sum().to_dict(),x.duplicated(['ticker','d']).sum())
go('daily_closes_all.csv.gz',['ticker','d','o','h','l','c','v'],'daily.pkl'); go('daily_raw_close.csv.gz',['ticker','d','raw'],'raw.pkl')
