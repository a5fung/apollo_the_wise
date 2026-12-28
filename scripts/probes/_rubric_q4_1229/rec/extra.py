"""Extra composition reads used on the page. Reuses recompute.py's rows. Unjudged."""
import io,contextlib,re
from collections import Counter
b=io.StringIO()
with contextlib.redirect_stdout(b): exec(open(__file__.replace('extra.py','recompute.py')).read())
mm={k for k in met}
def earn(r): return r['cut'] or r['pas'] or r['k'] in mm
for m in ('game_changer','strong','routine'):
    s=[r for r in J if r['mod']==m];print('model col',m,len(s),'fundamentals check looked at',sum(earn(r) for r in s),'cut',sum(r['cut'] for r in s),'passed',sum(r['pas'] for r in s))
rt=re.compile(r"(so (?:it|this) (?:is|grades|rates|stays)|graded?|this is|therefore|grades?|classif\w+ (?:as|this as)?)\W+(?:it |as |a )?\W*routine",re.I)
z=[r for r in J if r['mod']=='strong' and rt.search(r['analysis'])];print('model column strong but stored words say routine',len(z),[(r['k'],earn(r),r['w'],r['act']) for r in z])
z=[r for r in J if r['cut'] and rt.search(r['analysis'])];print('cut names whose stored words say routine',len(z),'of',sum(r['cut'] for r in J),Counter(r['w'] for r in z))
z=[r for r in J if r['mod']=='routine' and not r['cut'] and rt.search(r['analysis'])];print('control: uncut routine whose words say routine',len(z),'of',sum(1 for r in J if r['mod']=='routine' and not r['cut']))
for t in ('PENG','ONT','CHPT','XP','NSSC'):
    for r in G:
        if r['ticker']==t: print(t,r['scan_date'],r['live_quality_last'],r['shadow_tier_last'],r['rule_last'],'gap',r['gap_last'],next(((round(x['o']['reach'],2),round(100*x['o']['pct'],1)) for x in rows if x['k']==(r['scan_date'],t) and x['o']),'not kept/settled'))
x=JK[('2026-10-05','XP')]['o'];print('XP if the 10-26 halving were an unlisted 1-to-2 split: reach',round((max((y[2]*(2 if y[0]>=date(2026,10,26) else 1)) for y in x['fw'])/x['c']-1)/x['adr'],2))
x=JK[('2026-11-18','CAPR')]['o'];print('CAPR if x4 split: reach',round((max((y[2]*(4 if y[0]>=date(2026,11,23) else 1)) for y in x['fw'])/x['c']-1)/x['adr'],2))
q=S('game_changer','strong','routine')
print('up-side dates: 10-01 five names',[(r['k'][1],r['act'],r['w']) for r in J if r['scan_date']=='2026-10-01'])
bd=[r for r in q if r['w']];print('one winner per day-cluster view: days with 3+ winners hold',sum(1 for r in bd if Counter(x['scan_date'] for x in bd)[r['scan_date']]>=3),'of',len(bd))
W5=sorted([r for r in J if r['w']],key=lambda r:-r['o']['reach'])
for r in W5: print(r['scan_date'],r['ticker'],r['act'],'cut' if r['cut'] else '',round(r['o']['reach'],1),f"+{100*r['o']['pct']:.0f}%",f"best close +{100*r['o']['mc']:.0f}%",f"{r['o']['dv']/1e6:.0f}M/day",'| '+r['analysis'][:110])
