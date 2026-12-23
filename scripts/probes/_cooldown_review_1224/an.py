import re, statistics as st, random, os
D=os.path.dirname(os.path.abspath(__file__))+'/'
def f(x):
    try: return float(x)
    except: return None
q1=[l.rstrip('\n').split('|') for l in open(D+'q1.out')]; i0=[i for i,r in enumerate(q1) if r[0]=='ticker'][0]
h=q1[i0]; B=[dict(zip(h,r)) for r in q1[i0+1:] if len(r)==len(h)]
L=open(D+'q2.out').read().split('\n')
def sect(hdr):
    i=L.index(hdr); out=[]; hh=hdr.split('|')
    for l in L[i+1:]:
        if l.startswith('('): break
        r=l.split('|')
        if len(r)==len(hh): out.append(dict(zip(hh,r)))
    return out
E=sect('ticker|alert_date|gap_pct|score_tier|catalyst_quality|prev_close|o0|c5|c20|hi20|c_50ago')
dsec=sect('ticker|scan_date|prior_alert|c_prior_alert|l0|mkt_o0|mkt_c20|mkt')
cpa={(r['ticker'],r['scan_date']):f(r['c_prior_alert']) for r in dsec}
spy={r['scan_date']:f(r['mkt_c20'])/f(r['mkt_o0'])-1 for r in dsec if r['mkt']=='SPY' and f(r['mkt_c20']) and f(r['mkt_o0'])}
def rows(src,k):
    out=[]
    for r in src:
        o,c20,pc,c50,hi=[f(r[x]) for x in ('o0','c20','prev_close','c_50ago','hi20')]; d=r[k]
        if not (o and c20 and pc): continue
        if o/pc>5 or o/pc<.2: print('artifact',r['ticker'],d); continue
        if k=='scan_date' and (r['ticker'],d)==('SITM','2026-09-17'): pc,c50=548.9,612.13   # later 3:1 split restated the stored closes, not the scan log's prev close
        cp=cpa.get((r['ticker'],d)) if k=='scan_date' else None
        out.append(dict(t=r['ticker'],d=d,r20=c20/o-1,pk=hi/o-1,ru=pc/c50-1 if c50 else None,sp=pc/cp-1 if cp else None,gap=o/pc-1))
    return out
def s(x):
    if not x: return 'n=0'
    r=[a['r20'] for a in x]
    return f"n={len(x)} ({len({a['t'] for a in x})} tkr) mean {st.mean(r)*100:+.1f} med {st.median(r)*100:+.1f} cl20 {sum(v>=.2 for v in r)} pk50 {sum(a['pk']>=.5 for a in x)}"
def sp(x,k,th): return [a for a in x if a[k] is not None and a[k]<=th],[a for a in x if a[k] is not None and a[k]>th]
def show(n,x,k='ru',th=.25):
    a,b=sp(x,k,th); print(f"{n} {k}<={th:.0%}: {s(a)} || >: {s(b)}"); return a,b
blk=rows(B,'scan_date'); ctl=rows(E,'alert_date')
import collections
print('all blocked ticker-days',len(B),'by month',dict(sorted(collections.Counter(r['scan_date'][:7] for r in B).items())),'with r20',len(blk),'last matured',max(x['d'] for x in blk))
print('CHECK old cohort (want 156 / 64:-5.3,-8.9 / 87:-17.3,-20.8):',s([x for x in blk if x['d']<='2026-10-21'])); show('  old',[x for x in blk if x['d']<='2026-10-21'])
new=[x for x in blk if x['d']>='2026-10-22']; print('\nNEW',s(new))
a,b=show('NEW',new)
for th in (0,.1,.4,.6): show('  sweep',new,'ru',th)
if a and b:
    worst=[]
    for t in sorted({x['t'] for x in new}):
        y=[x for x in new if x['t']!=t]; p,q=sp(y,'ru',.25)
        if p and q: worst.append((st.mean(z['r20'] for z in p)-st.mean(z['r20'] for z in q),st.median(z['r20'] for z in p)-st.median(z['r20'] for z in q),t))
    print('drop-one: min mean diff',min(worst)[0::2],'min median diff',min((w[1],w[2]) for w in worst))
show('NEW since-prior',new,'sp',.10); show('NEW since-prior',new,'sp',.25)
cn=[x for x in ctl if x['d']>='2026-10-22']; show('CONTROL same dates',cn); print('control all',s(cn))
adj=[dict(x,r20=x['r20']-spy[x['d']]) for x in new if x['d'] in spy]; show('NEW minus SPY',adj)
show('NEW gap>=9%',[x for x in new if x['gap']>=.09])
show('eraB',[x for x in blk if x['d']>='2026-08-27']); show('ALL',blk); show('ALL since-prior',blk,'sp',.10)
random.seed(7); g=collections.defaultdict(list)
for x in new: g[x['t']].append(x)
c=list(g.values()); dd=[]
for _ in range(3000):
    y=[x for z in random.choices(c,k=len(c)) for x in z]; p,q=sp(y,'ru',.25)
    if p and q: dd.append(st.mean(z['r20'] for z in p)-st.mean(z['r20'] for z in q))
dd.sort(); k=len(dd)
if k: print('NEW mean diff, ticker-clustered 90%% CI %.1f..%.1f, >0 in %.0f%%'%(dd[int(.05*k)]*100,dd[int(.95*k)]*100,100*sum(v>0 for v in dd)/k))
print('\nrows'); [print(x['d'],x['t'],*(f"{v*100:+.0f}" if v is not None else '-' for v in (x['ru'],x['sp'],x['r20'],x['pk']))) for x in sorted(new,key=lambda x:-x['r20'])]
print('not matured',[(r['ticker'],r['scan_date']) for r in B if r['scan_date']>='2026-10-22' and not f(r['c20'])])

pend=[r for r in B if r['scan_date']>='2026-10-22' and not f(r['c20'])]
ru=[f(r['prev_close'])/f(r['c_50ago'])-1 for r in pend if f(r['prev_close']) and f(r['c_50ago'])]
print('pending',len(pend),'with run-up',len(ru),'above 25%:',sum(v>.25 for v in ru),'dates',min(r['scan_date'] for r in pend),max(r['scan_date'] for r in pend))
