"""Differential: the REAL run_breakout_v1_entry_tick + REAL prepare_breakout_order + REAL order_manager.submit_entry on a fake DB/broker,
against own_engine.run_day, on synthetic random days only."""
import sys, os, asyncio, random, json, logging
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from collections import Counter
sys.dont_write_bytecode=True
R="/Users/alvinfung/apollo_the_wise"; sys.path.insert(0,R); sys.path.insert(0,R+"/scripts/probes/_scoreboard_own_1221")
import own_engine as E
logging.disable(logging.CRITICAL)
be=E.bve
from agents.market_intelligence.broker import order_manager as om, live_tracker as lt, entry_pipeline as ep
from agents.market_intelligence import db, briefing, trading_calendar
from agents.market_intelligence.strategies import registry
TODAY=date(2026,11,2); PREV=date(2026,10,30); DAY=TODAY.isoformat(); ET=be._ET
NAR={"pass":True,"value":{"ratio":.4,"window":40,"max":.6}}
class W: pass
def T(m): return datetime(2026,11,2,9,30,10,tzinfo=ET)+timedelta(minutes=m)
def install(w):
    class Conn:
        def transaction(self):
            @asynccontextmanager
            async def c(): yield
            return c()
        async def fetch(s,sql,*a):
            if "FROM mi_live_trades WHERE alert_date" in sql: return [dict(r) for r in w.rows.values() if r["ticker"] in a[2]]
            if "FROM mi_audit_log" in sql: return [{"event_type":e,"detail":d} for e,d in w.aud if e==a[0]]
            raise AssertionError(sql[:100])
        async def fetchrow(s,sql,*a):
            if "mi_market_regime" in sql: return None
            if "SELECT account_mode FROM mi_live_trades" in sql: return {"account_mode":"paper"}
            if "SET status = 'submitting'" in sql:
                r=w.byid[a[0]]
                if r["status"]!="confirmed": return None
                r["status"]="submitting"; return dict(r)
            raise AssertionError(sql[:100])
        async def fetchval(s,sql,*a):
            if "COUNT(*)" in sql: return sum(r["status"] in a[-1] for r in w.rows.values())+sum(E.held_at(p,DAY,w.m) for p in w.carried)
            if "max_concurrent_positions" in sql: return None
            r=w.byid[a[0]]; cas=r["status"]==a[1] and r.get("entry_order_id")==a[2]
            assert cas
            if "SET status = 'cancelled'" in sql: r.update(status="cancelled",skip_reason=a[3]); return r["id"]
            if "SET status = 'confirmed'" in sql:
                r.update(status="confirmed",entry_order_id=None,stop_price=a[3],hard_stop=a[3],entry_shares=a[4]); r["rep"]+=1; return r["id"]
            raise AssertionError(sql[:100])
        async def execute(s,sql,*a):
            if "status = 'order_placed'" in sql: w.byid[a[0]].update(status="order_placed",entry_order_id=a[1],stop_order_id=a[2]); return
            if "INSERT INTO mi_live_orders" in sql: return
            if "SET status = $2, skip_reason = $3" in sql: w.byid[a[0]].update(status=a[1],skip_reason=a[2]); return
            raise AssertionError(sql[:100])
    class Pool:
        def acquire(self):
            @asynccontextmanager
            async def c(): yield Conn()
            return c()
    pool=Pool()
    async def gp(*a,**k): return pool
    for mod in (be,db,om,lt): mod.get_pool=gp
    async def aud(ev,summ="",detail="",*a,**k):
        if "crash" in ev: print(summ)
        w.aud.append((ev,detail or "{}")); return True
    be.log_audit_event=aud; om.log_audit_event=aud
    async def none(*a,**k): return None
    async def tr(*a,**k): return True
    om.send_telegram_message=tr; briefing.send_telegram_message=tr
    trading_calendar.get_market_status=lambda d: SimpleNamespace(is_trading_day=True)
    be.get_runtime_toggle=tr; om._ask_aware_entry_enabled=(lambda *_: asyncio.sleep(0,False))
    async def strat(*a): return SimpleNamespace(enabled=True,phase="paper",account_mode="paper",strategy_id="breakout_v1")
    registry.get_strategy_fresh=strat
    be.resolve_account_mode_for_strategy=lambda s:"paper"
    be.LIVE_TRADING_ENABLED=True; be.CANCEL_POLL_S=0
    be._preflight_ok_date=None; be._paged=set(); be._noted={}; be._fill_checked=set()
    async def bl(prev): return w.list
    be.bv1_get_list=bl
    async def ps(t): return PREV
    be._previous_session=ps
    async def rp(*a,**k): return 0.005
    om._resolve_regime_risk_pct=rp; om._log_notional_cap_truncation=none
    async def ins(t,today,alert,reg,reason,**k): newrow(w,t,"skipped",skip_reason=reason)
    lt._insert_skipped_trade=ins
    A=SimpleNamespace()
    def bars(t,last):
        o=datetime(2026,11,2,9,30,tzinfo=ET); return [dict(b,t_et=o+timedelta(minutes=k)) for k,b in w.days[t].items() if k<=last]
    async def goo(**k): return [dict(o) for o in w.orders.values() if o["status"]=="new"]
    async def bb(ts,s,e,*,last_completed=None,chunk_max=200): return {t:bars(t,w.m) for t in ts}   # the in-progress bar is served too
    async def br(t,s,e): return bars(t,w.m)
    async def go(oid,**k): return dict(w.orders[oid])
    async def co(oid,**k): w.orders[oid]["status"]="canceled"; return True
    async def ga(**k): return {"equity":1e9}
    async def glt(t):
        ks=[k for k in w.days[t] if k<w.m]; return {"price":w.days[t][max(ks)]["close"]}
    def neworder(t,kind,lim,trig,stop,coid):
        w.n+=1; oid=f"o{w.n}"; w.orders[oid]={"id":oid,"symbol":t,"side":"buy","status":"new","filled_qty":0,"client_order_id":coid,"kind":kind,"limit":lim,"trig":trig,"stop":stop,"on":kind=="limit"}
        return w.orders[oid]
    async def pbo(ticker,qty,stop_price,limit_price,stop_loss_price,account_mode,client_order_id): return neworder(ticker,"stop_limit",limit_price,stop_price,stop_loss_price,client_order_id)
    async def plb(ticker,qty,limit_price,stop_loss_price,account_mode,client_order_id): return neworder(ticker,"limit",limit_price,None,stop_loss_price,client_order_id)
    A.get_open_orders=goo;A.get_minute_bars_range_batch=bb;A.get_minute_bars_range=br;A.get_order=go;A.cancel_order=co;A.get_account=ga;A.get_latest_trade=glt
    A.place_bracket_order=pbo;A.place_limit_buy_with_stop=plb;A.make_client_order_id=lambda a,b,c:f"apollo_{a}_{b}_{c}_1";A.extract_stop_leg_id=lambda o:"leg"
    be.alpaca=A; om.alpaca=A
    async def funnel(*,alert_context,spec_builder,regime_record,bar_fetcher,today,**k):     # steps 1, 1b, 2, 3, 5, 6, 7
        t=alert_context["ticker"]
        if t in w.rows: return {"action":"skipped","reason":"window:duplicate"}
        if any(p["ticker"]==t and E.held_at(p,DAY,w.m) for p in w.carried):
            newrow(w,t,"skipped",skip_reason="block:ticker_open_position"); return {"action":ep.ACTION_BLOCKED,"reason":"block:ticker_open_position"}
        if w.slots<99: assert await Conn().fetchval("COUNT(*)",be_open)<w.slots
        spec,why=await spec_builder(alert_context,await bar_fetcher(t,today,""),regime_record,"paper")
        if not spec: newrow(w,t,"skipped",skip_reason=why); return {"action":ep.ACTION_SKIPPED,"reason":why}
        r=newrow(w,t,"confirmed",orb_high=spec["orb_high"],orb_low=spec["orb_low"],stop_price=spec["stop_loss_price"],hard_stop=spec["stop_loss_price"],entry_shares=float(spec["shares"]),risk_dollars=spec["risk_dollars"],seat_m=w.m)
        o=await om.submit_entry(r["id"])
        if o: r["kind"]=o["kind"]; return {"action":ep.ACTION_AUTO_ENTERED,"trade_id":r["id"]}
        r["seat_m"]=None
        return {"action":ep.ACTION_CHASE_CAP_SKIPPED,"reason":"setup:chase_cap_exceeded"}
    be.submit_trade_entry=funnel
    async def sell(row,dec): w.byid[row["id"]].update(sold=w.m,chk="sell_all"); be._fill_checked.add(row["id"]); return "x"
    async def low(row,dec): w.byid[row["id"]].update(stop_price=dec["new_stop"],chk="lower"); be._fill_checked.add(row["id"]); return "x"
    async def mk(row,decision,*a,**k): w.byid[row["id"]]["chk"]="keep" if decision=="kept" else decision; be._fill_checked.add(row["id"])
    be._sell_after_fill=sell; be._lower_stop_after_fill=low; be._mark_fill_checked=mk
    be.MAX_CONCURRENT_LIVE_POSITIONS=w.slots
be_open=db.OPEN_POSITION_STATUSES
def newrow(w,t,status,**k):
    w.nid+=1; r=dict(id=w.nid,ticker=t,alert_date=TODAY,account_mode="paper",signal_type="breakout_v1",status=status,entry_order_id=None,stop_order_id=None,rep=0,seat_m=None,kind=None,fill=None,fm=None,chk=None,sold=None,skip_reason=None); r.update(k)
    w.rows[t]=r; w.byid[w.nid]=r; return r
def rday(rng):
    px=10.0; d={}; drift=rng.choice([0,.0002,-.0002,.0005]); vol=rng.choice([.001,.002,.004]); miss=rng.choice([0,.05,.3])
    p0=rng.random()<.03
    for m in range(390):
        o=round(px*(1+rng.gauss(0,vol/3)),2); px=max(1,px*(1+rng.gauss(drift,vol))); c=round(px,2)
        h=round(max(o,c)*(1+abs(rng.gauss(0,vol/2))),2); l=round(min(o,c)*(1-abs(rng.gauss(0,vol/2))),2)
        if rng.random()<.01: l=round(l*(1-rng.uniform(0,.03)),2)
        if rng.random()<miss or (p0 and m<5): continue
        d[m]=dict(open=o,high=h,low=l,close=c,volume=1000.)
    return d
async def live_day(w):
    install(w)
    for m in range(4,392):
        w.m=m
        if m>385: out=None
        else:
            # broker stop fills of filled rows in completed bars -> closed
            for r in w.rows.values():
                if r["status"]=="filled" and r["sold"] is not None and r["sold"]<m: r["status"]="closed"
                if r["status"]=="filled" and r["chk"]:
                    k=m-1
                    if k>r["fm"]:
                        nd=E.SimpleNS if False else None
                        d0=r.get("d0")
                        if d0 is None:
                            if r["stop_price"]<r["fill"]:
                                d0=r["d0"]=E.ppr.day0_facts([(a,b["open"],b["high"],b["low"]) for a,b in sorted(w.days[r["ticker"]].items())],fill=r["fill"],stop=r["stop_price"],fill_minute=r["fm"])
                            else: d0=r["d0"]={"stopped":True,"exit_minute":r["fm"]+1}
                        if r["sold"] is None and d0["stopped"] and d0["exit_minute"]<m: r["status"]="closed"
            out=await be.run_breakout_v1_entry_tick(T(m))
            for t,a in out["actions"].items():
                if a=="held_slots_full": w.holds[t]+=1
                if a=="crashed": raise AssertionError("crash "+t+str([d for e,d in w.aud if "crash" in e]))
        for o in w.orders.values():
            b=w.days[o["symbol"]].get(m)
            if o["status"]!="new" or b is None or m>=390: continue
            f=None; was_on=o["on"]; not_trig_before=not o["on"]
            if not o["on"]:
                if b["high"]>=o["trig"]:
                    o["on"]=True
                    f=o["trig"] if b["open"]<=o["trig"] else b["open"] if b["open"]<=o["limit"] else o["limit"] if b["low"]<=o["limit"] else None
            else: f=b["open"] if b["open"]<=o["limit"] else o["limit"] if b["low"]<=o["limit"] else None
            if f is not None:
                o.update(status="filled",filled_qty=1,filled_avg_price=f,filled_at=T(m).isoformat())
                w.rows[o["symbol"]].update(status="filled",fill=f,fm=m,kind=o["kind"],remaining_shares=1)
                r=w.rows[o["symbol"]]; from_above=(f==b["open"]) or not_trig_before and b["open"]>f or (was_on and b["open"]>f)
                if BROKER_STOP and (f<=r["stop_price"] or (from_above and b["low"]<=r["stop_price"])): r.update(status="closed",chk="stopped_before_check"); FIRED[0]+=1
BROKER_STOP=sys.argv[3]=="1"; FIRED=[0]
def exit_fn(nd):
    if nd.tr["outcome"] in ("sold_after_fill","filled_degenerate","stopped_in_fill_minute"): return {}
    d0=E.day0_of(nd)
    return {"free_date":DAY,"free_minute":d0["exit_minute"]} if d0["stopped"] else {"free_date":"2099-01-01"}
def main(seed,n):
    rng=random.Random(seed); C=Counter(); bad=0
    for i in range(n):
        k=rng.choice([1,4,12]); slots=rng.choice([1,2,5,99]); names=[f"N{j:02d}" for j in range(k)]; ranks=list(range(1,k+1)); rng.shuffle(ranks)
        w=W(); w.rows={};w.byid={};w.orders={};w.aud=[];w.n=w.nid=0;w.m=0;w.holds=Counter();w.slots=slots
        w.days={t:rday(rng) for t in names}; w.carried=[]
        if rng.random()<.5: w.carried=[{"ticker":rng.choice(names+["ZZ"]),"free_date":"2099-01-01","free_minute":None,"at_open":False}]
        w.list=[dict(ticker=t,level=round(10*rng.uniform(.99,1.02),2),adr20=rng.uniform(.015,.08),vol_bar=1e6,close=10.,list_rank=r,narrow=NAR) for t,r in zip(names,ranks)]
        nds=[E.NameDay(l["ticker"],w.days[l["ticker"]],list_level=l["level"],adr20=l["adr20"],vol_bar=1e6,list_rank=l["list_rank"]) for l in w.list]
        E.run_day(DAY,nds,slots=None if slots==99 else slots,carried=[dict(p) for p in w.carried],exit_fn=exit_fn)
        asyncio.run(live_day(w))
        for nd in nds:
            t=nd.ticker; r=w.rows.get(t); tr=nd.tr; C[tr["outcome"]]+=1; C["reprices"]+=tr["reprices"]; C["kind_"+str(tr["order_kind"])]+=1; C["lower"]+=tr["stop_check"]=="lower"
            if r is None: L=(None,None,None,None,0,None,None,w.holds[t])
            else: L=(E.reason_key(r["skip_reason"]),r["seat_m"],r["fill"],r["fm"],r["rep"],r["chk"],r["stop_price"] if r["fill"] else None,w.holds[t])
            chk=tr["stop_check"]
            S=(E.reason_key(tr["reason"]) if tr["outcome"] in("abstain","skipped_at_seat","chase_capped","blocked_ticker","cancelled") else None,tr["seat_m"],tr["fill"],tr["fill_minute"],tr["reprices"],chk,(nd.pos["stop"] if nd.pos else None),tr["holds"])
            if L!=S:
                bad+=1
                if bad<=8: print("DIFF day",i,"slots",slots,t,"live",L,"replay",S,tr["outcome"])
    print(seed,"broker stop",BROKER_STOP,"fired",FIRED[0],"days",n,"diffs",bad,dict(C))
main(int(sys.argv[1]),int(sys.argv[2]))
