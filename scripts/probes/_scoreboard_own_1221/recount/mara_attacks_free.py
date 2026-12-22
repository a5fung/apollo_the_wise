"""My own replay of both books from raw minute + daily bars, written from the live rule text (breakout_v1_entry.py, breakout_pp_rules.py,
submit_entry's #500 rule). Imports nothing from the repo. Does not read the walk. python3 -B myreplay.py SP TAG"""
import pandas as pd, numpy as np, sys, pickle, math, collections
SP,TAG=sys.argv[1],sys.argv[2]
V=dict(atlimit=False,adverse=False,delay=0)
HALF={'2017-07-03','2017-11-24','2018-07-03','2018-11-23','2018-12-24','2019-07-03','2019-11-29','2019-12-24','2020-11-27','2020-12-24'}
CAL=[x.strip() for x in open('/Users/alvinfung/apollo_data/cb702_pre_v2/sessions.txt') if x.strip()]; CP={d:i for i,d in enumerate(CAL)}
dl=pd.read_pickle(SP+'/daily.pkl').merge(pd.read_pickle(SP+'/raw.pkl'),on=['ticker','d'],how='left').sort_values(['ticker','d'])
DAY={t:(g.d.tolist(),np.array([CP[x] for x in g.d]),g[['o','h','l','c','raw']].to_numpy(float)) for t,g in dl.groupby('ticker')}
sg=pd.read_csv('/Users/alvinfung/apollo_data/cb702_pre_v2/symbol_guard.tsv',sep='\t',keep_default_na=False,dtype=str)
BR={s:sorted({x.split(':')[0] for x in b.split(';') if x}) for s,b in zip(sg.symbol,sg.breaks) if b}
fl=lambda x: math.floor(round(x*100,6))/100.0
def sl_limit(p): return round(max(p*1.005,p+.02),2)
def scale(mb,bar):
    """minute price scale -> daily price scale: ratio from the four daily numbers, snapped to 1 or a small-integer ratio"""
    r=np.median([bar[1]/mb[:,2].max(), bar[2]/mb[:,3].min(), bar[3]/mb[-1,4]])
    if abs(r-1)<.02: return 1.0
    best=min(((abs(r/(a/b)-1),a/b) for a in range(1,101) for b in range(1,101) if a==1 or b==1 or (a<=5 and b<=5)))
    return best[1] if best[0]<.02 else r
class Name: pass
def prep(e,row,mb,i):
    n=Name(); n.t=row.ticker; n.rank=row.list_rank; n.adr=row.adr20; n.e=e; n.why=None
    if mb is None: n.why='nomin'; return n
    ds,ci,B=DAY[n.t]; k=int(np.searchsorted(ci,CP[e]))
    if k>=len(ci) or ci[k]!=CP[e]: n.why='nodaily'; return n
    n.k=k; last=209 if e in HALF else 389; mb=mb[(mb[:,0]>=0)&(mb[:,0]<=last)]; n.last=last
    if len(mb)==0: n.why='nomin'; return n
    n.sc=scale(mb,B[k]); 
    if abs(mb[:,2].max()*n.sc/B[k][1]-1)>.01 or abs(mb[:,3].min()*n.sc/B[k][2]-1)>.01: n.gap=True
    else: n.gap=False
    if n.gap: n.why='mismatch'; return n
    m=mb[:,0].astype(int); n.o,n.h,n.l,n.c=[np.full(391,np.nan) for _ in range(4)]
    for a,j in ((n.o,1),(n.h,2),(n.l,3),(n.c,4)): a[m]=mb[:,j]*n.sc
    n.raw=B[k][4]/B[k][3]; n.cost=.02/n.raw
    if np.isnan(n.h[:5]).all(): n.why='noOR'; return n
    n.level=max(np.nanmax(n.h[:5]),float(row.level))
    lo=np.where(np.isnan(n.l),np.inf,n.l); n.cl=np.minimum.accumulate(lo)             # day low through minute i
    idx=np.where(~np.isnan(n.c),np.arange(391),-1); n.lastbar=np.maximum.accumulate(idx)
    n.brk=np.nan_to_num(n.h,nan=-1)>n.level+1e-9; n.brk[:5]=False
    # first tick at which the name's state is terminal (stop too wide / zero range); tick m reads minutes <= m-1; the 09:35 tick needs the 09:34 bar
    n.dead=999
    for m in range(5,(last+1 if last==209 else 385)+1):
        if m==5 and np.isnan(n.h[4]): continue
        if n.bad(m): n.dead=m; break
    return n
def bad(n,m):
    s=fl(n.cl[m-1]); return s>=n.level or (n.level-s)/n.level>n.adr
Name.bad=bad
def order(n,m):
    """the order the live submit would place at tick m -> (kind, limit, stop) or a refusal"""
    s=fl(n.cl[m-1]); px=n.c[n.lastbar[m-1]]
    if px>n.level+1e-9:
        lim=round(px*1.002,2)
        if (lim-s)/lim>n.adr: return ('refused','width')
        if (lim-s)>1.5*(n.level-s): return ('refused','chase')
        return ('limit',lim,s)
    return ('stop',sl_limit(n.level),s)
def try_fill(n,o,b):
    """does the resting order o fill in minute bar b -> (price, low_is_after_fill)"""
    if np.isnan(n.o[b]): return None
    kind,lim,s,trig=o
    op,hi,lo=n.o[b],n.h[b],n.l[b]
    if kind=='limit' or trig:
        if op<=lim+1e-9: return (max(op,lim) if V['atlimit'] else op),True
        return (lim,True) if lo<=lim+1e-9 else None
    if hi<n.level-1e-9: return None
    o[3]=True
    if op>=n.level-1e-9:
        if op<=lim+1e-9: return op,True
        return (lim,True) if lo<=lim+1e-9 else None
    return n.level,(V['adverse'] and lo<=s+1e-9)
def finish(n,fm,fill,after,ps):
    """from the fill to the last share. -> dict with legs [(j,kind,px,frac)], free point, pnl readings"""
    r=dict(fill=fill,fm=fm,ps=ps,level=n.level); unit=n.level-ps; B=DAY[n.t][2]; ci=DAY[n.t][1]; ds=DAY[n.t][0]; k=n.k
    def out(legs,status,free,fmn,cut=None,stop=None,mature=True):
        R=lambda L,c: sum(f*(p-fill-2*c) for _,_,p,f in L)/unit
        cl,cs=cut if cut else (legs,status)
        r.update(legs=legs,status=status,free=free,free_min=fmn,stop=stop,rs0=R(legs,0),rs2=R(legs,n.cost),cut0=R(cl,0),cut2=R(cl,n.cost),cut_legs=cl,cut_status=cs,mature=mature,held=legs[-1][0]); return r
    if fill<=ps+1e-9: return out([(0,'degenerate',fill,1.)],'filled_degenerate',n.e,fm)
    if after and n.l[fm]<=ps+1e-9: return out([(0,'fillmin_stop',ps,1.)],'stopped_in_fill_minute',n.e,fm,stop=ps)
    low=n.cl[fm]; st=ps
    nxt=[b for b in range(fm+1,n.last+1) if not np.isnan(n.o[b])]
    if (fill-low)/fill>n.adr:
        if nxt: return out([(0,'after_fill',n.o[nxt[0]],1.)],'sold_after_fill',n.e,nxt[0],stop=ps)
        return out([(0,'after_fill',n.c[fm],1.)],'sold_after_fill',n.e,fm,stop=ps)
    if fl(low)<ps-.005: st=fl(low)
    st0=st; risk=fill-st; tgt=fill+2*risk; legs=[]; rem=1.; third=False; peak=-1
    for b in nxt:
        gap=n.o[b] if (not third and n.o[b]>=tgt) else None
        if n.l[b]<=st or n.o[b]<st:
            if gap is not None: legs.append((0,'t',gap,1/3)); rem-=1/3
            legs.append((0,'stop',min(n.o[b],st),rem)); return out(legs,'stopped_day0',n.e,b,stop=st0)
        peak=max(peak,n.h[b])
        if not third and n.h[b]>=tgt:
            legs.append((0,'t',gap if gap is not None else tgt,1/3)); rem-=1/3; third=True; st=max(st,fill)
    def walk(end_break):
        L=list(legs); rm,th,s=rem,third,st; reach=(peak>=fill+risk) or th
        closes=list(B[max(0,k-19):k+1,3]); j=0; x=k
        while True:
            j+=1; x=k+j
            stop_data = x>=len(ci) or ci[x]!=ci[k]+j or (end_break and x<len(ci) and any(ds[k]<bb<=ds[x] for bb in BR.get(n.t,[])))
            if stop_data:
                L.append((j-1,'mark',B[k+j-1,3],rm)); return L,'degraded',ds[k+j-1],None,False
            o,h,l,c=B[x,:4]; gap=o if (not th and o>=tgt) else None
            if o<=s or l<=s:
                if gap is not None: L.append((j,'t',gap,1/3)); rm-=1/3
                L.append((j,'stop',min(o,s),rm)); return L,'stopped',ds[x],None,True
            if not th and h>=tgt:
                L.append((j,'t',gap if gap is not None else tgt,1/3)); rm-=1/3; th=True; s=max(s,fill)
            closes.append(c); reach=reach or (j<=3 and h>=fill+risk)
            if j==3:
                if not reach: L.append((3,'cut',c,rm)); return L,'time_exit',ds[x],None,True
                if not th and c>fill: L.append((3,'t3',c,1/3)); rm-=1/3; th=True; s=max(s,fill)
            sma=(lambda cs: (cs[-1]-(cs[-21] if len(cs)>20 else 0.0))/20)(np.cumsum(closes)) if len(closes)>=20 else None
            if (j>=3 or th) and sma is not None and c<sma:
                y=x+1
                if y<len(ci) and ci[y]==ci[x]+1 and not(end_break and any(ds[x]<bb<=ds[y] for bb in BR.get(n.t,[]))):
                    L.append((j+1,'trail',B[y,0],rm)); return L,('censored' if j==120 else 'trailed'),ds[y],'open',True
            if j==120: L.append((120,'mark',c,rm)); return L,'censored',ds[x],None,True
    a=walk(False); bk=any(ds[k]<bb for bb in BR.get(n.t,[])); c_=walk(True) if bk else a
    return out(a[0],a[1],a[2],a[3],cut=(c_[0],c_[1]),stop=st0,mature=a[4])
def day(e,names,pos,slots,rec):
    pos=[p for p in pos if p['free']>e]
    half=e in HALF; lastT=209 if half else 384
    live={}; row={}; seen_hold=set()
    at=collections.defaultdict(list)
    for n in names:
        if n.why: continue
        for b in np.flatnonzero(n.brk):
            for t in (b+1,b+2):
                if 5<t<=lastT and n not in at[t]: at[t].append(n)
    occ=lambda t:[p for p in pos if p['free']>e or p['free_min'] is None or p['free_min']>=t]
    for t in range(5,lastT+1):
        for n in sorted(live.values(),key=lambda n:n.rank):                      # PASS 1: resting buys
            o=n.ord
            if n.dead<=t: rec[(e,n.t)]=dict(out='cancelled'); del live[n.t]; continue
            s=fl(n.cl[t-1])
            if s<o[2]-.005:
                w=order(n,t)
                if w[0]=='refused': rec[(e,n.t)]=dict(out='cancelled_'+w[1]); del live[n.t]; continue
                n.ord=[w[0],w[1],w[2],False]; n.pt=t
        el=sorted([n for n in at.get(t,[]) if n.t not in row and n.dead>t],key=lambda n:n.rank)   # PASS 2
        for n in el:
            if slots is not None and len(occ(t))+len(live)>=slots:
                rec.setdefault((e,n.t),dict(out='held',hold=t)); continue
            row[n.t]=1; h=rec.get((e,n.t),{}).get('hold')
            if any(p['t']==n.t for p in occ(t)): rec[(e,n.t)]=dict(out='blocked_ticker',at=t,hold=h); continue
            w=order(n,t)
            if w[0]=='refused': rec[(e,n.t)]=dict(out='refused_'+w[1],at=t,hold=h); continue
            n.ord=[w[0],w[1],w[2],False]; n.seat=t; n.pt=t; n.hold=h; live[n.t]=n
        for n in list(live.values()):                                             # the minute's bar
            if t<n.pt+V['delay']: continue
            f=try_fill(n,n.ord,t)
            if f is None: continue
            r=finish(n,t,f[0],f[1],n.ord[2]); r.update(out='filled',seat=n.seat,hold=n.hold,kind=n.ord[0],sc=n.sc,raw=n.raw,gapflag=n.gap)
            rec[(e,n.t)]=r; del live[n.t]; pos.append(dict(t=n.t,free=r['free'],free_min=r['free_min']))
    for n in live.values(): rec[(e,n.t)]=dict(out='unfilled_eod',seat=n.seat)
    for n in names:
        rec.setdefault((e,n.t),dict(out=n.why or ('dead' if n.dead<999 else 'nobreak'),gapflag=getattr(n,'gap',None),sc=getattr(n,'sc',None)))
    return pos

if __name__=='__main__':
    import time; t0=time.time(); DAYS=[]
    for Y in ('2017','2018','2019','2020'):
        P=pd.read_pickle(f'{SP}/pop_{Y}.pkl'); M=pickle.load(open(f'{SP}/min_{Y}.pkl','rb'))
        for e,g in P.groupby('E',sort=True): DAYS.append((e,[n for n in (prep(e,r,M[(e,r.ticker)][1],None) for r in g.itertuples()) if not n.why]))
    def run(slots,key=None):
        X={}; pos=[]
        for e,nm in DAYS:
            if key is not None:
                for n in nm: n.rank=key.random()
            pos=day(e,nm,pos,slots,X)
        a=pd.DataFrame([(k[0],k[1],v['cut2'],v['cut0'],v['level'],v['ps'],v['free']) for k,v in X.items() if v['out']=='filled'],columns=['E','t','r','r0','lv','ps','free']); return a
    def acc(a):
        x=a.r*np.minimum(.02,.2*(a.lv-a.ps)/a.lv); eq=1.; pk=1.; dd=0; bk=collections.defaultdict(float); by=collections.defaultdict(list)
        for e,f,w in zip(a.E,a.free,x): by[e].append((f,w))
        for d in sorted(set(a.E)|set(a.free)):
            for f,w in by.get(d,[]): bk[f]+=w*eq
            eq+=bk.pop(d,0); pk=max(pk,eq); dd=min(dd,eq/pk-1)
        return eq,dd
    def show(nm,a):
        m=a[a.t=='MARA']; print('   MARA fills',[(x,round(y,1)) for x,y in zip(m.E,m.r) if x>'2020-11'],' top',a.nlargest(3,'r')[['E','t','r']].round(1).values.tolist())
        s=np.sort(a.r.values)[::-1]; e,d=acc(a) if nm.startswith('s') else (np.nan,np.nan); y=a.groupby(a.E.str[:4]).r.mean().round(3).tolist()
        print(f'{nm:34s} n {len(a):6d} mean {s.mean():+.4f} ex1 {s[1:].mean():+.4f} ex3 {s[3:].mean():+.4f} win {(s>0).mean():.3f} >=10 {(s>=10).mean():.4f} by yr {y} acct {e:.3f} dd {d:.3f}  [{time.time()-t0:.0f}s]',flush=True)
    if TAG=='free': show('s all later-day exits free at open',run(5))
    elif TAG=='var':
        for nm,kw in (('base',{}),('limit buys fill at their limit',dict(atlimit=True)),('low in fill minute = stopped',dict(adverse=True)),('orders act from the next minute',dict(delay=1)),('all three',dict(atlimit=True,adverse=True,delay=1))):
            V.update(atlimit=False,adverse=False,delay=0); V.update(kw); show('s '+nm,run(5))
    else:
        lo,hi=map(int,TAG.split('-'))
        for k in range(lo,hi): show(f's random order {k}',run(5,np.random.default_rng(k)))
