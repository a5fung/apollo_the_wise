"""Reconciler: own recompute from the raw dump + attack tables. Offline, stdlib. No new judged test:
everything under ATTACK is composition or an unjudged line."""
import os,re,csv,json
from math import comb,sqrt
from statistics import median
from collections import Counter,defaultdict
from datetime import date,timedelta
H=os.path.dirname(os.path.abspath(__file__));R=os.path.dirname(H)
sec={};cur=None
for l in open(R+'/pull.out',encoding='utf-8'):
    l=l.rstrip('\n')
    if l.startswith('=== '): cur=l[4:];sec[cur]=[];continue
    if cur and l and not re.match(r'^\(\d+ rows?\)$',l): sec[cur].append(l)
def T(n):
    h=sec[n][0].split('|');o=[]
    for l in sec[n][1:]:
        p=l.split('|');assert len(p)==len(h),(n,l[:80]);o.append(dict(zip(h,p)))
    return o
G,AL,RU,ME,CL=[T(x) for x in ('GRADED','ALERTS','RUBRIC','METRICS','CLOSES')]
D=date.fromisoformat;f=lambda s:float(s) if s else None
bars=defaultdict(list);per=Counter()
for r in CL:
    per[r['trade_date']]+=1
    bars[r['ticker']].append((D(r['trade_date']),f(r['open_price']),f(r['high_price']),f(r['low_price']),f(r['close']),f(r['volume']),r['split_from'],r['adjustment_applied']))
for t in bars: bars[t].sort()
cal=sorted(D(d) for d,n in per.items() if n>=.2*max(per.values()));ix={d:i for i,d in enumerate(cal)}
print('sessions',len(cal),cal[0],cal[-1],'thin dates',{d:n for d,n in per.items() if n<.8*max(per.values())})
def out(t,d,w):
    b=[x for x in bars[t] if x[4]];z=[x for x in b if x[0]==d]
    if not z or ix[d]+w>=len(cal): return None
    c=z[0][4];pr=[x for x in b if x[0]<d][-20:];rg=[(x[2]-x[3])/x[4] for x in pr if x[2] and x[3]]
    if len(rg)<10: return None
    a=sum(rg)/len(rg);fw=[x for x in b if d<x[0]<=cal[ix[d]+w]]
    m=max(fw,key=lambda x:x[2])
    return dict(c=c,adr=a,hi=m[2],hid=m[0],reach=(m[2]/c-1)/a,pct=m[2]/c-1,mc=max(x[4] for x in fw)/c-1,n=len(fw),open0=z[0][1],prev=pr[-1][4],fw=fw,pr=pr,dv=median([x[4]*x[5] for x in pr if x[5]]))
rows=[];last={}
for r in sorted(G,key=lambda r:(r['scan_date'],r['ticker'])):
    d=D(r['scan_date'])
    if d==date(2026,12,25): continue
    t=r['ticker']
    if t in last and (d-last[t]).days<=21: continue
    last[t]=d
    r['d']=d;r['act']=r['shadow_tier_last'] if r['live_side']=='lattice' else r['live_quality_last'];r['mod']=r['live_quality_last']
    r['o']=out(t,d,15);r['o21']=out(t,d,21);rows.append(r)
cut={};pas={};ext=set()
for r in RU:
    k=(r['alert_date'] or r['created_et'][:10],r['ticker'])
    {'catalyst_earnings_revenue_weak_downgrade':cut,'catalyst_rubric_passed':pas}.get(r['event_type'],{}).setdefault(k,r)
J=[r for r in rows if r['o']]
for r in rows: r['k']=(r['scan_date'],r['ticker']);r['cut']=r['k'] in cut;r['pas']=r['k'] in pas;r['w']=bool(r['o'] and r['o']['reach']>=5)
print('kept',len(rows),'judged',len(J),'21',sum(1 for r in rows if r['o21']),'winners',sum(r['w'] for r in J))
A={(x['scan_date'],x['ticker']):x for x in csv.DictReader(open(R+'/a/rows.tsv'),delimiter='\t')}
bad=[r['k'] for r in rows if r['k'] not in A or A[r['k']]['acting_grade']!=r['act'] or (r['o'] and (abs(float(A[r['k']]['best15_ranges'])-r['o']['reach'])>.0006 or int(A[r['k']]['big_winner'])!=r['w']))]
print('mismatch vs analysts rows',bad,'| members only there',len(set(A)-{r['k'] for r in rows}))
def fi(a,n,c,m):
    k=a+c;return sum(comb(n,x)*comb(m,k-x) for x in range(a,min(n,k)+1))/comb(n+m,k)
def cmp(l,P,Q):
    a,c=sum(r['w'] for r in P),sum(r['w'] for r in Q);n,m=len(P),len(Q)
    L=(a/n)/(c/m) if n and m and c else float('nan')
    print(f'  {l}: {a}/{n} ({100*a/max(n,1):.1f}%) vs {c}/{m} ({100*c/max(m,1):.1f}%) lift {L:.2f} p {fi(a,n,c,m):.4f}')
S=lambda *g:[r for r in J if r['act'] in g]
print('JUDGED COUNTS');cmp('Q1',S('game_changer','strong'),S('routine','weak'));cmp('Q2',S('game_changer'),S('strong'))
M=lambda m,a:[r for r in J if r['mod']==m and r['act']==a]
cmp('Q3 up routine->strong vs left',M('routine','strong'),M('routine','routine'));cmp('Q3 up strong->gc vs left',M('strong','game_changer'),M('strong','strong'));cmp('Q3 down gc->strong vs left',M('game_changer','strong'),M('game_changer','game_changer'))
def rk(v):
    s=sorted(range(len(v)),key=lambda i:v[i]);o=[0]*len(v);i=0
    while i<len(s):
        j=i
        while j+1<len(s) and v[s[j+1]]==v[s[i]]: j+=1
        for q in range(i,j+1): o[s[q]]=(i+j)/2
        i=j+1
    return o
def rho(x,y):
    x,y=rk(x),rk(y);mx,my=sum(x)/len(x),sum(y)/len(y)
    return sum((a-mx)*(b-my) for a,b in zip(x,y))/sqrt(sum((a-mx)**2 for a in x)*sum((b-my)**2 for b in y))
print('Q4 rows with axes on cut rows; pass rows with a nonempty axis set:',sum(1 for r in RU if r['event_type']=='catalyst_rubric_passed' and r['axes'] not in('','{}')),'of',sum(1 for r in RU if r['event_type']=='catalyst_rubric_passed'))
for i in range(1,7):
    X=[(json.loads(cut[r['k']]['axes']).get(f'a{i}'),r['o21']['reach']) for r in rows if r['cut'] and cut[r['k']]['axes'] and r['o21']]
    X=[x for x in X if x[0] is not None];q=rho([x[0] for x in X],[x[1] for x in X]);print(f'  axis {i} n {len(X)} rho {q:+.3f} values {dict(sorted(Counter(x[0] for x in X).items()))}')
print('pass audit rows: all',sum(1 for r in RU if r['event_type']=='catalyst_rubric_passed'),'graded ex-holiday',sum(1 for r in G if r['scan_date']!='2026-12-25' and (r['scan_date'],r['ticker']) in pas),'kept',sum(r['pas'] for r in rows),'judged',sum(r['pas'] for r in J))
print('cut: kept',sum(r['cut'] for r in rows),'judged',sum(r['cut'] for r in J),'both',[r['k'] for r in rows if r['cut'] and r['pas']])
met={(m['alert_date'],m['ticker']) for m in ME}
nr=[r['k'] for r in J if r['k'] in met and not r['cut'] and not r['pas']];print('metrics row but no pass/cut (judged)',len(nr),nr)
print('\nATTACK')
print('rubric_version by month in alerts',Counter((a['alert_date'][:7],a['rubric_version']) for a in AL))
vv=defaultdict(list)
for a in AL: vv[a['rubric_version']].append(a['alert_date'])
print({k:(min(v),max(v),len(v)) for k,v in vv.items()})
print('09-10 rows: graded',sum(r['scan_date']=='2026-09-10' for r in G),'alerts',sum(a['alert_date']=='2026-09-10' for a in AL),'rubric',sum(r['created_et'][:10]=='2026-09-10' for r in RU),'metrics',sum(m['alert_date']=='2026-09-10' for m in ME))
print('month: rows, routine%, routine% with a score, routine% without a score, share without score')
for m in sorted({r['scan_date'][:7] for r in G}):
    g=[r for r in G if r['scan_date'][:7]==m and r['scan_date']!='2026-12-25'];x=[r for r in g if r['live_ep_score']];y=[r for r in g if not r['live_ep_score']]
    q=lambda z:f"{sum(r['shadow_tier_last']=='routine' for r in z)}/{len(z)}"
    print(' ',m,q(g),'|',q(x),'|',q(y),'| median gap',median(f(r['gap_first']) for r in g))
print('grade vs size/wildness (judged): median dollars traded/day (20 bars), adv_dollar col, close, range%')
for g in ('game_changer','strong','routine','mna'):
    s=S(g);print(' ',g,len(s),f"{median(r['o']['dv'] for r in s)/1e6:.0f}M",f"{median(f(r['adv_dollar']) for r in s if r['adv_dollar'])/1e6:.0f}M",f"${median(r['o']['c'] for r in s):.1f}",f"{100*median(r['o']['adr'] for r in s):.1f}%",'gap',median(f(r['gap_last']) for r in s))
Q=S('game_changer','strong','routine')
Q.sort(key=lambda r:r['o']['dv']);n=len(Q)
for i,l in enumerate(('small','middle','large')):
    s=Q[i*n//3:(i+1)*n//3];cmp('size third '+l+f" (to {s[-1]['o']['dv']/1e6:.0f}M/day)",[r for r in s if r['act']!='routine'],[r for r in s if r['act']=='routine'])
for m in ('2026-08','2026-09','2026-10','2026-11','2026-12'):
    s=[r for r in Q if r['scan_date'][:7]==m];cmp('month '+m,[r for r in s if r['act']!='routine'],[r for r in s if r['act']=='routine'])
W=[r for r in J if r['w']];wk=Counter(r['d'].isocalendar()[1] for r in W);print('winners by week',sorted(wk.items()),'distinct days',len({r['d'] for r in W}),'by day top',Counter(r['scan_date'] for r in W).most_common(6),'tickers',len({r['ticker'] for r in W}))
allw=Counter(r['d'].isocalendar()[1] for r in Q);print('names by week',sorted(allw.items()))
lo=[]
for w in sorted(allw):
    s=[r for r in Q if r['d'].isocalendar()[1]!=w];P=[r for r in s if r['act']!='routine'];Z=[r for r in s if r['act']=='routine'];lo.append((round((sum(r['w'] for r in P)/len(P))/(sum(r['w'] for r in Z)/len(Z)),2),w))
print('leave one week out lift: min',min(lo),'max',max(lo))
print('high the day itself of the peak: winners whose best CLOSE under 5 ranges:',sum(r['o']['mc']/r['o']['adr']<5 for r in W),'of',len(W),'top',sum(r['o']['mc']/r['o']['adr']<5 for r in W if r['act']!='routine'))
print('winners: peak-bar high over next-best close >25%:',[(r['k'],round(r['o']['hi']/r['o']['c'],2),round(1+r['o']['mc'],2)) for r in W if r['o']['hi']/r['o']['c']>1.25*(1+r['o']['mc'])])
print('close-to-close jumps x1.4+ or /1.4 in the 20 before..+15 span, all judged:')
for r in J:
    sp=r['o']['pr']+[(r['d'],None,None,None,r['o']['c'],None,'','')]+r['o']['fw']
    for x,y in zip(sp,sp[1:]):
        q=y[4]/x[4]
        if (q>=1.4 or q<=1/1.4) and (r['w'] or q>=1.8 or q<=.56): print('  ',r['k'],r['act'],'WIN' if r['w'] else '-',y[0],f'x{q:.2f}','day0' if y[0]==r['d'] else ('before' if y[0]<r['d'] else 'after'),'split' if y[6] else '')
# is a split in the splits table missing? list any judged row w/ split rows
print('split rows in span',[(r['k'],r['w'],x[0].isoformat(),x[6],x[7]) for r in J for x in bars[r['ticker']] if x[6] and r['d']-timedelta(30)<=x[0]<=r['d']+timedelta(24)])
print('duplicate share classes/ETF look: analysis blank',[r['k'] for r in J if not r['analysis']])
print('close day0 vs gap: strong names prev close',)
json.dump([[r['scan_date'],r['ticker'],r['act'],r['mod'],r['cut'],r['pas'],r['w'],round(r['o']['reach'],3),round(r['o']['pct'],4)] for r in J],open(H+'/judged.json','w'))
near=sorted(J,key=lambda r:abs(r['o']['reach']-5))[:10];print('nearest the 5.0 line',[(r['k'],r['act'],round(r['o']['reach'],3)) for r in near])
print('within 0.25 of the line: just over',Counter(r['act'] for r in J if 5<=r['o']['reach']<5.25),'just under',Counter(r['act'] for r in J if 4.75<=r['o']['reach']<5))
# hand check
pick=[('2026-11-13','SLS'),('2026-11-27','IQMX'),('2026-09-17','SECZ'),('2026-09-21','GRAL'),('2026-10-01','EPAM')]
JK={r['k']:r for r in J}
ov=sorted([r for r in W],key=lambda r:r['o']['reach']);un=sorted([r for r in J if not r['w']],key=lambda r:-r['o']['reach'])
pick+=[r['k'] for r in ov if r['k'] not in pick][:2];pick+=[next(r['k'] for r in W if r['d'].isocalendar()[1]==44 and r['act']=='strong' and r['k'] not in pick)]
pick+=[('2026-11-18','CAPR'),('2026-10-30','BUUU'),('2026-11-06','SNDK')]+[r['k'] for r in un[:2]]+[('2026-10-28','GMAB'),('2026-09-08','ROIV'),('2026-10-26','LU')]
with open(H+'/handcheck.txt','w') as fh:
    for k in pick:
        r=JK[k];o=r['o'];fh.write(f"\n{k} acting {r['act']} winner {r['w']} close {o['c']} range {100*o['adr']:.2f}% from {len(o['pr'])} bars; bar needed {o['c']*(1+5*o['adr']):.2f}; best high {o['hi']} on {o['hid']} = {o['reach']:.2f} ranges; fwd bars {o['n']}\n   "+' '.join(f'{x[0]:%m-%d}:{x[1]:g}/{x[2]:g}/{x[3]:g}/{x[4]:g}'+('S' if x[6] else '') for x in o['pr'][-3:])+' ||day0 '+' '.join(f'{x[1]:g}/{x[2]:g}/{x[3]:g}/{x[4]:g}' for x in bars[k[1]] if x[0]==r['d'])+' || '+' '.join(f'{x[0]:%m-%d}:{x[1]:g}/{x[2]:g}/{x[3]:g}/{x[4]:g}'+('S' if x[6] else '') for x in o['fw'])+'\n')
