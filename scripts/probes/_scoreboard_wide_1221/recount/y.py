exec(open('reads.py').read())
for th in (.04,.045):
    for n,m in sets.items(): row(f'{n} REST>={th}',d[m],L,R_&(d.adr20>=th),full=False); row(f'{n}  both>={th}',d[m],L&(d.adr20>=th),R_&(d.adr20>=th),full=False)
t=pd.read_csv('/Users/alvinfung/apollo_data/cb702_pre_v2/daily_closes_all.csv.gz',header=None,usecols=[0,1],names=['t','d'],keep_default_na=False)
last=t.groupby('t').d.max(); x=last.reindex(d.ticker.unique())
print('candidate tickers',len(x),'last bar before 2022-06-30: %.3f'%(x<'2022-06-30').mean())
