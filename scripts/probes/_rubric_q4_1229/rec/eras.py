"""Routine share by scan day around the 09-28 evening grader-model adoption; Q1 counts by settled era. Unjudged."""
import io,contextlib
b=io.StringIO();P=__file__.replace('eras.py','recompute.py');_f=__file__
with contextlib.redirect_stdout(b):
    __file__=P;exec(open(P).read())
cu=set(cut)
def sh(v): return f"{sum(r['live_quality_last']=='routine' for r in v)}/{len(v)}"
E=[('08-24..09-28','2026-08-24','2026-09-28'),('09-29..10-02','2026-09-29','2026-10-02'),('10-03..12-03','2026-10-03','2026-12-03'),('12-04..12-21','2026-12-04','2026-12-21'),('12-22..12-28','2026-12-22','2026-12-28')]
g=[r for r in G if r['scan_date']!='2026-12-25']
print('routine in the model column, names the fundamentals check cut left out')
for l,a,z in E:
    v=[r for r in g if a<=r['scan_date']<=z and (r['scan_date'],r['ticker']) not in cu];w=[r for r in g if a<=r['scan_date']<=z]
    ne=[r for r in v if (r['scan_date'],r['ticker']) not in pas and (r['scan_date'],r['ticker']) not in met]
    print(' ',l,'all',sh(w),'| uncut',sh(v),f"{100*sum(r['live_quality_last']=='routine' for r in v)/len(v):.0f}%",'| no earnings check at all',sh(ne),f"{100*sum(r['live_quality_last']=='routine' for r in ne)/len(ne):.0f}%",'| same, acting',f"{sum(r['shadow_tier_last']=='routine' for r in ne)}/{len(ne)}")
for d in sorted({r['scan_date'] for r in g if '2026-09-14'<=r['scan_date']<='2026-10-09'}):
    v=[r for r in g if r['scan_date']==d and (d,r['ticker']) not in cu];print('   ',d,sh(v),end='')
print()
q=S('game_changer','strong','routine')
for l,a,z in E:
    s=[r for r in q if a<=r['scan_date']<=z]
    if s: cmp('Q1 counts '+l,[r for r in s if r['act']!='routine'],[r for r in s if r['act']=='routine'])
print(b.getvalue()[-0:0])
