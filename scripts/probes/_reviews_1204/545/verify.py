import statistics as st, sys
lines=[l.rstrip('\n') for l in open('rows.out')]
lines=[l for l in lines if l!='SET' and not (l.startswith('(') and l.endswith('rows)'))]
hdr=lines[0].split('|'); R=[dict(zip(hdr,l.split('|'))) for l in lines[1:] if l]
print('rows',len(R))
def f(x):
    try: return float(x)
    except: return None
arms=[('inc_trail','realized_r_trail'),('inc_hold','realized_r'),('025_trail','realized_r_trail_025'),('025_hold','realized_r_025'),('075_trail','realized_r_trail_075'),('075_hold','realized_r_075')]
sa=[r for r in R if f(r['spy_after']) is not None and f(r['spy_after'])>=20]
J=[r for r in sa if all(f(r[c]) is not None for c in ('realized_r_trail','realized_r_trail_025','realized_r_trail_075'))]
print('spy_after>=20',len(sa),'judged',len(J), 'spy<20',len(R)-len(sa))
# check hold presence in judged
for n,c in arms: print(n,'missing in judged',sum(f(r[c]) is None for r in J))
def summ(v):
    v=[x for x in v if x is not None]
    if not v: return 'n=0'
    s=sorted(v); db=s[:-1]
    return f"n={len(v)} mean={sum(v)/len(v):+.3f} med={st.median(v):+.3f} sum={sum(v):+.2f} win={sum(x>0 for x in v)} dropbest={sum(db)/len(db) if db else float('nan'):+.3f}"
print('\nJUDGED')
for n,c in arms: print(n,summ([f(r[c]) for r in J]))
def pair(a,b,rows):
    d=[f(r[a])-f(r[b]) for r in rows if f(r[a]) is not None and f(r[b]) is not None]
    return f"n={len(d)} W={sum(x>1e-9 for x in d)} T={sum(abs(x)<=1e-9 for x in d)} L={sum(x<-1e-9 for x in d)} mean={sum(d)/len(d):+.3f}"
print('\nPAIRED')
print('025t-inct',pair('realized_r_trail_025','realized_r_trail',J))
print('025h-inch',pair('realized_r_025','realized_r',J))
print('025t-075t',pair('realized_r_trail_025','realized_r_trail_075',J))
print('025h-075h',pair('realized_r_025','realized_r_075',J))
print('\nMONTH')
for m in ('2026-09','2026-10','2026-11','2026-12'):
    rr=[r for r in J if r['fire_date'].startswith(m)]
    if not rr: continue
    print(m,len(rr)); 
    for n,c in arms: print('  ',n,summ([f(r[c]) for r in rr]))
print('\nCENSORED')
C=[r for r in sa if r not in J]
for r in C:
    print(r['ticker'],r['fire_date'],'o025=',r['outcome_trail_025'],'r025t=',r['realized_r_trail_025'],'r025h=',r['realized_r_025'],'stop025=',r['stop_price_025'],'low=',r['day_low'],'close=',r['day_close'],'inct=',r['realized_r_trail'],'inch=',r['realized_r'],'075t=',r['realized_r_trail_075'],'075h=',r['realized_r_075'],
      'low<=s025' if f(r['stop_price_025']) and f(r['day_low'])<=f(r['stop_price_025']) else '', 'close<s025' if f(r['stop_price_025']) and f(r['day_close'])<f(r['stop_price_025']) else '')
C6=[r for r in C if r['ticker']!='CRWD']
print('censored ex-CRWD',len(C6))
for n,c in [('025_trail','realized_r_trail_025'),('025_hold','realized_r_025')]:
    v=[f(r[c]) for r in J]+[-1.0]*len(C6)
    print(n,'judged+cens@-1',summ(v))
for n,c in arms:
    print(n,'on 37 where present',summ([f(r[c]) for r in J+C6]))
print('\nODDITIES')
print('day0_resolved empty in judged',sum(r['day0_resolved']=='' for r in J))
print('inc trail!=hold in judged',sum(abs(f(r['realized_r_trail'])-f(r['realized_r']))>1e-9 for r in J if f(r['realized_r']) is not None))
print('025 hold != inc hold',sum(abs(f(r['realized_r_025'])-f(r['realized_r']))>1e-9 for r in J))
for r in J:
    if any((f(r[c]) or -9)>0 for _,c in arms): print(' ',r['ticker'],r['fire_date'],[r[c] for _,c in arms], r['day0_resolved'])
# first attempt check: duplicates ticker+ep_date
from collections import Counter
k=Counter((r['ticker'],r['ep_date']) for r in R); print('dup ticker/ep',[x for x,v in k.items() if v>1])
print('fire_date min',min(r['fire_date'] for r in R))
