"""How many graded names really opened with a gap? Composition only."""
import io,contextlib
b=io.StringIO();__file__=__file__.replace('opens.py','recompute.py')
with contextlib.redirect_stdout(b): exec(open(__file__).read())
for g in ('game_changer','strong','routine','mna'):
    s=S(g);x=[r['o']['open0']/r['o']['prev']-1 for r in s];print(g,len(s),'median open gap',f"{100*median(x):.1f}%",'opened under +5%',sum(v<.05 for v in x),'under +9%',sum(v<.09 for v in x),'graded gap read median',median(f(r['gap_last']) for r in s))
for l,t in (('under +5%',lambda v:v<.05),('+5% or more',lambda v:v>=.05),('+9% or more',lambda v:v>=.09)):
    s=[r for r in S('game_changer','strong','routine') if t(r['o']['open0']/r['o']['prev']-1)];cmp('opened '+l,[r for r in s if r['act']!='routine'],[r for r in s if r['act']=='routine'])
print('names that opened under +5% and became big winners')
for r in S('game_changer','strong','routine'):
    v=r['o']['open0']/r['o']['prev']-1
    if v<.05 and r['w']: print('  ',r['scan_date'],r['ticker'],r['act'],f"graded gap {r['gap_last']} real open {100*v:+.1f}% close {100*(r['o']['c']/r['o']['prev']-1):+.1f}%",round(r['o']['reach'],1))
for lo in (0,.03,.05,.07,.09):
    s=[r for r in S('game_changer','strong','routine') if r['o']['open0']/r['o']['prev']-1<lo];cmp(f'opened under {100*lo:.0f}%',[r for r in s if r['act']!='routine'],[r for r in s if r['act']=='routine'])
