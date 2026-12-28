"""Last unjudged reads: day-0 move by grade, judge-grade mix, day-clustered range for Q1's lift, full name lists."""
import io,contextlib,random
b=io.StringIO();__file__=__file__.replace('extra2.py','recompute.py')
with contextlib.redirect_stdout(b): exec(open(__file__).read())
for g in ('game_changer','strong','routine','mna'):
    s=S(g);x=[r['o']['c']/r['o']['prev']-1 for r in s];y=[r['o']['c']/r['o']['open0']-1 for r in s]
    s2=[r for r in s if r['o21']];z=[max(q[2] for q in r['o21']['fw'])/r['o21']['open0']-1 for r in s2]
    print(g,len(s),f"prev close to graded close median {100*median(x):+.1f}%; open to close {100*median(y):+.1f}%; best 21-session high over the graded day's OPEN median {100*median(z):+.1f}% (n {len(z)}), +20% {sum(v>=.2 for v in z)}, +50% {sum(v>=.5 for v in z)}")
jg={(a['alert_date'],a['ticker']):a['judge_grade'] for a in AL if a['source']=='live'}
for g in ('game_changer','strong','routine'):
    s=[r for r in J if jg.get(r['k'])==g];print('judge',g,len(s),'range',f"{100*median(r['o']['adr'] for r in s):.1f}%",'dollars/day',f"{median(r['o']['dv'] for r in s)/1e6:.0f}M",'months',dict(Counter(r['scan_date'][:7] for r in s)),'big',sum(r['w'] for r in s),'+20% in 21:',sum(r['o21']['pct']>=.2 for r in s if r['o21']),'of',sum(1 for r in s if r['o21']))
q=S('game_changer','strong','routine');by=defaultdict(list)
for r in q: by[r['scan_date']].append((r['act']!='routine',r['w']))
days=list(by);random.seed(1);L=[]
for _ in range(5000):
    a=n=c=m=0
    for d in random.choices(days,k=len(days)):
        for t,w in by[d]:
            if t: n+=1;a+=w
            else: m+=1;c+=w
    if n and m and c: L.append((a/n)/(c/m))
L.sort();print('Q1 lift, resampling whole days (5,000 draws, seed 1): 2.5% / 50% / 97.5%',[round(L[int(len(L)*p)],2) for p in (.025,.5,.975)],'share at 2x or more',round(sum(x>=2 for x in L)/len(L),3),'1.5x or more',round(sum(x>=1.5 for x in L)/len(L),3),'days',len(days))
f1=[r for r in S('game_changer') if r['o21'] and r['o21']['reach']<1]
print('failed game_changers');
for r in sorted(f1,key=lambda r:r['k']): print('  ',r['scan_date'],r['ticker'],round(r['o21']['reach'],2),f"{100*r['o21']['pct']:+.1f}% | graded day open to close {100*(r['o']['c']/r['o']['open0']-1):+.1f}% | prev close to close {100*(r['o']['c']/r['o']['prev']-1):+.1f}%")
with open(H+'/names.tsv','w') as fh:
    fh.write('list\tday\tticker\tacting\tmodel_column\tcut_by_fundamentals\tbest15_ranges\tbest15_pct\tstored_reason\n')
    for l,s in (('game_changer_failed',f1),('routine_big_winner',sorted([r for r in S('routine') if r['w']],key=lambda r:-r['o']['reach']))):
        for r in s: fh.write('\t'.join(map(str,(l,r['scan_date'],r['ticker'],r['act'],r['mod'],int(r['cut']),round(r['o']['reach'],2),round(100*r['o']['pct'],1),r['analysis'].replace('\t',' '))))+'\n')
