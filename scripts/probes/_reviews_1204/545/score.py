import statistics as st, collections
L=[l.rstrip('\n') for l in open('rows.out')]
L=[l for l in L if l!='SET' and not l.startswith('(')]
H=L[0].split('|'); R=[dict(zip(H,l.split('|'))) for l in L[1:]]
def f(x):
    try: return float(x)
    except: return None
for r in R:
    for k in H:
        if k.startswith('realized') or k=='spy_after': r[k]=f(r[k])
elig=[r for r in R if r['spy_after'] is not None and r['spy_after']>=20]
arms={'incumbent trail':'realized_r_trail','incumbent hold':'realized_r','0.25 trail':'realized_r_trail_025','0.25 hold':'realized_r_025','0.75 trail':'realized_r_trail_075','0.75 hold':'realized_r_075'}
J=[r for r in elig if all(r[c] is not None for c in ('realized_r_trail','realized_r_trail_025','realized_r_trail_075'))]
C=[r for r in elig if r['realized_r_trail_025'] is None]
print('total rows',len(R),'spy_after>=20',len(elig),'JUDGED',len(J),'censored(0.25 empty)',len(C),[ (r['ticker'],r['fire_date']) for r in C])
def stats(v):
    return len(v),st.mean(v),st.median(v),sum(v),sum(1 for x in v if x>0)
def dropbest(v):
    w=sorted(v)[:-1]; return st.mean(w)
def table(rows,title):
    print('\n==',title,'N=',len(rows))
    print('%-16s %3s %8s %8s %9s %7s %10s'%('arm','N','mean','median','sum','winners','drop-best'))
    for n,c in arms.items():
        v=[r[c] for r in rows if r[c] is not None]
        if not v: print(n,'empty');continue
        N,m,md,s,w=stats(v); print('%-16s %3d %8.3f %8.3f %9.3f %7d %10.3f'%(n,N,m,md,s,w,dropbest(v)))
table(J,'JUDGED, all arms')
print('\n== PAIRED on judged')
for a,b,t in [('realized_r_trail_025','realized_r_trail','0.25 trail - incumbent trail'),('realized_r_025','realized_r','0.25 hold - incumbent hold'),('realized_r_trail_025','realized_r_trail_075','0.25 trail - 0.75 trail'),('realized_r_025','realized_r_075','0.25 hold - 0.75 hold')]:
    d=[r[a]-r[b] for r in J if r[a] is not None and r[b] is not None]
    w=sum(1 for x in d if x>1e-9);l=sum(1 for x in d if x<-1e-9)
    print('%-30s n=%d wins %d ties %d losses %d mean %.3f'%(t,len(d),w,len(d)-w-l,l,st.mean(d)))
print('\n== MONTH SPLIT (judged)')
for mo in ('2026-09','2026-10','2026-11'):
    rows=[r for r in J if r['fire_date'].startswith(mo)]
    if rows: table(rows,mo)
print('\n== CENSORED (spy>=20, 0.25 arm empty)')
for r in C: print(r['ticker'],r['fire_date'],'day_low',r['day_low'],'stop025',r['stop_price_025'] or '(none)','close',r['day_close'],'inc_trail',r['realized_r_trail'],'r075',r['realized_r_trail_075'],'r_075hold',r['realized_r_075'])
print('(CRWD 09-02 in this list = excluded by design, recorded pre-0.25 column)')
Cx=[r for r in C if r['ticker']!='CRWD']
print('censored excl CRWD:',len(Cx))
print('\n== 0.25 arm: judged vs judged + censored(excl CRWD) at -1R')
for n,c in (('0.25 trail','realized_r_trail_025'),('0.25 hold','realized_r_025')):
    v=[r[c] for r in J]; vb=v+[-1.0]*len(Cx)
    print('%-11s judged N=%d mean %.3f | +censored@-1R N=%d mean %.3f sum %.3f median %.3f winners %d'%(n,len(v),st.mean(v),len(vb),st.mean(vb),sum(vb),st.median(vb),sum(1 for x in vb if x>0)))
print('same %d+%d fires, incumbent/0.75 where known:'%(len(J),len(Cx)))
for n,c in (('incumbent trail','realized_r_trail'),('incumbent hold','realized_r'),('0.75 trail','realized_r_trail_075'),('0.75 hold','realized_r_075')):
    v=[r[c] for r in J+Cx if r[c] is not None]; print('  %-16s N=%d mean %.3f sum %.3f'%(n,len(v),st.mean(v),sum(v)))
print('\nBackfill (quote only, never pooled): single 0.25 attempt -0.71R trail / -0.58R hold per fire, 46 ex-May names')
print('\n== ODDITIES')
# incumbent trail vs hold
print('incumbent realized_r_trail != realized_r count (judged):',sum(1 for r in J if r['realized_r_trail']!=r['realized_r']))
print('0.25 hold values not in {-1}:',sum(1 for r in J if r['realized_r_025']!=-1.0),'of',len(J))
print('0.75 hold values not -1:',sum(1 for r in J if r['realized_r_075']!=-1.0))
print('judged w/ day0_resolved empty:',sum(1 for r in J if r['day0_resolved']!='t'))
big=[(r['ticker'],r['fire_date'],r['realized_r_trail_025'],r['realized_r_025'],r['realized_r_trail_075']) for r in J if (r['realized_r_trail_025'] or 0)>3 or (r['realized_r_trail_075'] or 0)>3]
print('big winners:',big)
print('rows spy>=20 with 0.25 present but incumbent empty:',[r['ticker'] for r in elig if r['realized_r_trail_025'] is not None and r['realized_r_trail'] is None])
print('judged missing 075 but 025 present:',[r['ticker'] for r in elig if r['realized_r_trail_025'] is not None and r['realized_r_trail_075'] is None])
print('dup tickers on same fire_date:',[k for k,v in collections.Counter((r['ticker'],r['fire_date']) for r in R).items() if v>1])
