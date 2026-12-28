"""Join analyst A and B rows.tsv; list every difference beyond printing precision. Offline."""
import csv,json,os
from collections import Counter
H=os.path.dirname(os.path.abspath(__file__));R=os.path.dirname(H)
def rd(p): return {(r['scan_date'],r['ticker']):r for r in csv.DictReader(open(p),delimiter='\t')}
a=rd(R+'/a/rows.tsv');b=rd(R+'/b/rows.tsv')
print('rows A',len(a),'B',len(b),'only A',sorted(set(a)-set(b)),'only B',sorted(set(b)-set(a)))
M=[('acting_grade','acting'),('model_grade','model'),('judge_grade','judge'),('alerted','alerted'),('big_winner','big_winner'),('exclusion','exclusion')]
N=[('composite','composite',.0),('best15_ranges','best15_ranges',.0006),('best15_pct','best15_pct',.0056),('best21_ranges','best21_ranges',.0006),('best21_pct','best21_pct',.0056),('daily_range_pct','daily_range_pct',.0056)]
d=Counter();ex={}
def ax(s):
    if not s: return {}
    try: return {k:v for k,v in json.loads(s).items() if v is not None}
    except Exception: return s
for k in sorted(set(a)&set(b)):
    x,y=a[k],b[k]
    for p,q in M:
        if x[p]!=y[q]: d[p]+=1;ex.setdefault(p,[]).append((k,x[p],y[q]))
    for p,q,t in N:
        u,v=x[p],y[q]
        if (u=='')!=(v=='') or (u and abs(float(u)-float(v))>t+1e-9): d[p]+=1;ex.setdefault(p,[]).append((k,u,v))
    if ax(x['axes'])!=ax(y['axes']): d['axes']+=1;ex.setdefault('axes',[]).append((k,x['axes'],y['axes']))
print('differences by field:',dict(d))
for f in ex: print(f,len(ex[f]),ex[f][:8])
