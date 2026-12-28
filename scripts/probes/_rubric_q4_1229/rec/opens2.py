"""Trait 2 cause, winners under the prior close, and the reported-measures table (frozen page's list), own recount."""
import io,contextlib
b=io.StringIO();__file__=__file__.replace('opens2.py','recompute.py')
with contextlib.redirect_stdout(b): exec(open(__file__).read())
q=S('game_changer','strong','routine');lo=[r for r in q if r['o']['open0']/r['o']['prev']-1<.05]
print('opened under +5%:',len(lo),'first graded before 09:30:',sum(r['first_et']<'09:30' for r in lo),'last seen before 09:30:',sum(r['last_et']<'09:30' for r in lo),'first gap read under 9:',sum(f(r['gap_first'])<9 for r in lo),'median first gap',median(f(r['gap_first']) for r in lo))
print('  first graded before 09:30 -> of those, day high over prev close under +9%:',sum(r['first_et']<'09:30' and [x for x in bars[r['ticker']] if x[0]==r['d']][0][2]/r['o']['prev']-1<.09 for r in lo))
print('winners whose best high is at or under the close BEFORE the graded day',[(r['k'],r['act'],round(r['o']['hi'],2),r['o']['prev']) for r in J if r['w'] and r['o']['hi']<=r['o']['prev']])
cmp('Q1 without RMIX',[r for r in q if r['act']!='routine'],[r for r in q if r['act']=='routine' and r['ticker']!='RMIX'])
def row(l,s):
    s=[r for r in s if r['o21']];n=len(s)
    if not n: return
    p=[r['o21']['pct'] for r in s];x=[r['o21']['reach'] for r in s];o=[r['o21']['hi']/r['o21']['open0']-1 for r in s];w=[min(z[3] for z in r['o21']['fw'])/r['o21']['c']-1 for r in s]
    print(f"| {l} | {n} | {100*median(p):+.1f}% / {median(x):.1f} | {sum(v>=.2 for v in p)} | {sum(v>=.5 for v in p)} | {100*median(o):+.1f}% | {sum(v>=.2 for v in o)} | {sum(v>=.5 for v in o)} | {100*median(w):+.1f}% |")
for g in ('game_changer','strong','routine','mna'): row(g,S(g))
for g in ('game_changer','strong','routine'): s=[r for r in J if r['mod']==g];print('model',g,sum(r['w'] for r in s),len(s))
