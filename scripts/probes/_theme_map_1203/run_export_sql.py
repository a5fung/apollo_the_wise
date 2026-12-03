"""Theme-map export on an embedded Postgres + synthetic fixture, recomputed independently in Python (2026-12-03).
Venv needs pixeltable-pgserver, psycopg2-binary, pyyaml. Output: output.json. PASS line = every checked number matched."""
import pathlib
REPO = pathlib.Path(__file__).resolve().parents[3]
import datetime as dt, random, json, statistics, tempfile, sys
import psycopg2, psycopg2.extras
import pixeltable_pgserver as pgserver
SQL=open(REPO/'scripts'/'export_theme_snapshot.sql').read()
DDL=open(REPO/'scripts'/'probes'/'_719_export_breadth_1104'/'run_export_sql.py').read().split('DDL = """')[1].split('"""')[0]
random.seed(7)
end=dt.date(2026,12,2)
days=[]; d=end
while len(days)<110:
    if d.weekday()<5: days.append(d)
    d-=dt.timedelta(1)
days=sorted(days)   # ascending
srv=pgserver.get_server(tempfile.mkdtemp()); conn=psycopg2.connect(srv.get_uri()); cur=conn.cursor()
cur.execute(DDL)
tick=[f"R{i:04d}" for i in range(3050)]+['SPY']
px={}
rows=[];types=[]
for t in tick:
    p=50.0; px[t]={}
    types.append((t,'CS' if t!='SPY' else 'ETF'))
    for dd in days:
        if t=='R0003' and dd==days[-1-5]: continue   # missing 1w base bar
        if t=='R0004' and dd==days[-1-63]: continue  # missing 3m base bar
        p*=1+random.gauss(0.001,0.02); px[t][dd]=p
        rows.append((dd,t,p,1000000,p,p,p))
psycopg2.extras.execute_values(cur,"INSERT INTO mi_daily_closes(trade_date,ticker,close,volume,open_price,high_price,low_price) VALUES %s",rows,page_size=20000)
psycopg2.extras.execute_values(cur,"INSERT INTO mi_security_types(ticker,security_type) VALUES %s",types)
def th(date,name,stage,tk): cur.execute("INSERT INTO mi_themes(theme_date,name,stage,tickers) VALUES (%s,%s,%s,%s)",(date,name,stage,tk))
A=[f"R{i:04d}" for i in range(0,12)]+['NOBARS','R0001']   # R0003/R0004 gaps, dup, no-bars
B=[f"R{i:04d}" for i in range(20,30)]
C=[f"R{i:04d}" for i in range(40,46)]
for dd in days[-40:]:
    th(dd,'Alpha','Rising',A); th(dd,'Beta','Strong',B); th(dd,'Gamma','Nascent',C)
    th(dd,'Dead','Retired',C)
    th(dd,'EmptyT','Rising',[])
for dd in days[-9:]: th(dd,'Newbie','Nascent',[f"R{i:04d}" for i in range(50,54)])
th(days[-20],'Old','Rising',B)   # older than 7 days -> not current
th(dt.date(2026,12,3),'Alpha','Rising',A[:8])   # row dated after as_of: week 0 membership
cur.execute("INSERT INTO mi_theme_ecosystems(theme_name,e_code) VALUES ('Alpha','E-X'),('Beta','E-X'),('Newbie','E-Y'),('EmptyT','E-Z')")
conn.commit()
cur.execute(SQL); out=cur.fetchone()[0]
json.dump(out,open('out.json','w'),indent=1)
tm=out['theme_map']
print(tm['as_of'],tm['benchmark'],tm['spx'])
def idx(t,off):  # session index from as_of calendar
    return px[t].get(days[-1-off])
def ret(t,o,n):
    e=idx(t,o);b=idx(t,o+n)
    return None if e is None or b is None else (e/b-1)*100
def med(ts,o):
    r1=[];r3=[]
    for t in ts:
        a=ret(t,o,5);b=ret(t,o,63)
        if a is not None and b is not None: r1.append(a);r3.append(b)
    return (round(statistics.median(r1),1),round(statistics.median(r3),1),len(r1)) if r1 else (None,None,0)
ok=True
spx=(round(ret('SPY',0,5),1),round(ret('SPY',0,63),1)); ok&= (tm['spx']['ret_1w'],tm['spx']['ret_3m'])==spx
a0=A[:8] # week0 membership (post-as_of row)
for r in tm['themes']:
    print(r['name'],r['stage'],r['ecosystem'],r['n_members'],r['n_priced'],r['ret_1w'],r['ret_3m'],len(r['tickers']),[ (x['date'],x['ret_1w']) for x in (r['trail'] or [])])
exp={'Alpha':a0,'Beta':B,'Gamma':C}
for r in tm['themes']:
    if r['name'] in exp:
        e=med(set(exp[r['name']]),0); g=(r['ret_1w'],r['ret_3m'],r['n_priced']); 
        if e!=g: ok=False; print('MISMATCH',r['name'],e,g)
# trail week off=5 for Beta
for r in tm['themes']:
    if r['name']=='Beta':
        for x,o in zip(r['trail'],[15,10,5,0]):
            e=med(set(B),o)
            if (x['ret_1w'],x['ret_3m'])!=e[:2]: ok=False; print('TRAILMISMATCH',x,e)
            if x['date']!=days[-1-o].isoformat(): ok=False; print('DATE',x['date'])
for r in tm['ecosystems']:
    print('ECO',r['ecosystem'],r['n_subthemes'],r['n_members'],r['n_priced'],r['ret_1w'],r['ret_3m'],len(r['trail'] or []))
ex=[r for r in tm['ecosystems'] if r['ecosystem']=='E-X'][0]
e=med(set(a0)|set(B),0)
print('E-X',e,(ex['ret_1w'],ex['ret_3m'],ex['n_priced'])); ok&= e==(ex['ret_1w'],ex['ret_3m'],ex['n_priced'])
print('PASS' if ok else 'FAIL')
print({k for k in out})
