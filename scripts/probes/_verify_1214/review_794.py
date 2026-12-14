"""Review delayed_entry_chain_025_794 — per the yaml action_when_ready. Inputs: r_chain.out, r_trig.out, r_bars.out (prod 12-14)."""
import csv, collections, datetime as dt, sys
def load(f):
    L=[l for l in open(f).read().splitlines() if l and l!='SET' and not l.startswith('(')]
    return list(csv.DictReader(L, delimiter='|'))
F=lambda x: float(x) if x not in (None,'') else None
D=lambda x: dt.date.fromisoformat(x) if x else None
chain=load('r_chain.out'); trig={r['id']:r for r in load('r_trig.out')}
bars=collections.defaultdict(dict)
for b in load('r_bars.out'): bars[b['ticker']][D(b['trade_date'])]=(F(b['open_price']),F(b['low_price']))
camps=collections.defaultdict(list)
for r in chain: camps[r['campaign_trigger_id']].append(r)
def gap_r(entry,stop,ticker,fire,hit):
    if not hit or hit<=fire: return None
    o=bars[ticker].get(hit,(None,None))[0]
    if o is None or o>=stop: return None
    return (o-entry)/(entry-stop)
def dollar(r,w): return r*min(1.0,w/5.0)   # #545's column: min(1, stop_width/5%) of the 1% budget
rows=[];cens=[]
for cid,atts in camps.items():
    atts.sort(key=lambda a:int(a['attempt_no'])); last=atts[-1]; t=trig.get(cid)
    if not t: continue
    if D(t['fire_date'])<dt.date(2026,9,2): continue
    if last['chain_next']=='unscoreable': cens.append(cid); continue
    if last['chain_next'] not in ('exit','no_reentry','capped'): continue
    if int(last['window_blind'] or 0)!=0: continue
    if any(F(a['realized_r_trail']) is None for a in atts): continue
    if F(t['realized_r_trail']) is None or F(t['realized_r_trail_075']) is None: continue
    conv=sum(F(a['realized_r_trail']) for a in atts); gadj=0; dol=0
    for a in atts:
        r=F(a['realized_r_trail'])
        if a['outcome_trail']=='stop':
            g=gap_r(F(a['entry_price']),F(a['stop_price']),a['ticker'],D(a['fire_date']),D(a['stop_hit_date']))
            if g is not None and g<r: r=g
        gadj+=r; dol+=dollar(F(a['realized_r_trail']),F(a['stop_width_pct']))
    one=F(t['realized_r_trail_075']); one_g=one
    if t['outcome_trail_075']=='stop':
        e,s=F(t['entry_price']),F(t['stop_price_075']); fd=D(t['fire_date'])
        for d in sorted(x for x in bars[t['ticker']] if x>fd):
            o,lo=bars[t['ticker']][d]
            if lo is not None and lo<=s:
                if o is not None and o<s: one_g=min(one,(o-e)/(e-s))
                break
    one_dol=dollar(one,F(t['stop_width_pct_075']))
    rows.append(dict(cid=cid,tk=t['ticker'],fire=t['fire_date'],month=t['fire_date'][:7],n=len(atts),end=last['chain_next'],
        live=int(atts[0]['recorded_lag_sessions'] or 99)<=1, chain=conv,chain_g=gadj,chain_d=dol,inc=F(t['realized_r_trail']),one=one,one_g=one_g,one_d=one_dol,
        never=all(a['outcome_trail']=='stop' for a in atts)))
def tot(rs,k): return sum(r[k] for r in rs)
def show(rs,label):
    if not rs: print(f"{label}: n=0"); return
    print(f"{label}: n={len(rs)} | chain {tot(rs,'chain'):+.2f}R (gap-adj {tot(rs,'chain_g'):+.2f}, $-eq {tot(rs,'chain_d'):+.2f}) | one-try 0.75 {tot(rs,'one'):+.2f}R (gap-adj {tot(rs,'one_g'):+.2f}, $-eq {tot(rs,'one_d'):+.2f}) | incumbent {tot(rs,'inc'):+.2f}R")
show(rows,'ALL')
print(f"re-entered {sum(r['n']>1 for r in rows)}, capped {sum(r['end']=='capped' for r in rows)}, never positioned {sum(r['never'] for r in rows)}; censored (unscoreable end) {len(cens)}")
w=min(rows,key=lambda r:r['chain_g']); wo=min(rows,key=lambda r:r['one_g'])
print(f"worst chain: {w['tk']} {w['fire']} conv {min(r['chain'] for r in rows):+.2f} gap-adj {w['chain_g']:+.2f}; worst one-try: conv {min(r['one'] for r in rows):+.2f} gap-adj {wo['one_g']:+.2f} ({wo['tk']})")
s=sorted(rows,key=lambda r:-r['chain'])
print(f"drop-best: chain {tot(s[1:],'chain'):+.2f} vs one-try {tot(sorted(rows,key=lambda r:-r['one'])[1:],'one'):+.2f} (best chain {s[0]['tk']} {s[0]['chain']:+.2f}); drop-top-two: chain {tot(s[2:],'chain'):+.2f} vs one-try {tot(sorted(rows,key=lambda r:-r['one'])[2:],'one'):+.2f}")
print(f"drop-best gap-adj: chain {tot(sorted(rows,key=lambda r:-r['chain_g'])[1:],'chain_g'):+.2f} vs one-try {tot(sorted(rows,key=lambda r:-r['one_g'])[1:],'one_g'):+.2f}")
for m in sorted({r['month'] for r in rows}): show([r for r in rows if r['month']==m], m)
show([r for r in rows if r['live']],'LIVE (lag<=1)'); show([r for r in rows if not r['live']],'REPLAYED')
c=tot(rows,'chain')>tot(rows,'one') and tot(rows,'chain_g')>tot(rows,'one_g')
wk=w['chain_g']>=wo['one_g']-2.0
db=tot(s[1:],'chain')>tot(sorted(rows,key=lambda r:-r['one'])[1:],'one')
print(f"PASS legs: beats one-try conv+gap={c}; worst within 2R of one-try worst={wk}; survives drop-best={db} -> {'PASS' if c and wk and db else 'NOT PASS'}")
for r in sorted(rows,key=lambda r:r['chain'])[:3]+sorted(rows,key=lambda r:r['chain'])[-3:]: print(' ',r['tk'],r['fire'],r['n'],r['end'],f"{r['chain']:+.2f}",f"one {r['one']:+.2f}")
