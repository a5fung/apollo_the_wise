"""an_run.py — market-moving-event names: grades, scores, alerts, outcomes. Offline, $0, read-only."""
import csv, gzip, re, sys, collections, statistics as st
D = "/Users/alvinfung/apollo_the_wise/scripts/probes/_mktnews_1203/"
def rd(p, gz=False):
    f = gzip.open(D+p, "rt") if gz else open(D+p)
    lines = [l.rstrip("\n") for l in f if l.strip() and l.strip() != "SET" and not re.match(r"^\(\d+ rows?\)$", l.strip())]
    hdr = lines[0].split("|"); return [dict(zip(hdr, l.split("|"))) for l in lines[1:]]
A = rd("a_shadow.out"); B = rd("b_alerts.out"); C = rd("c_daily.out.gz", True)
CL = [r for r in csv.DictReader(open(D+"cl_clusters.tsv"), delimiter="|")]
alerts = {(r["alert_date"], r["ticker"]): r for r in B}
bars = collections.defaultdict(list)
for r in C:
    try: bars[r["ticker"]].append((r["trade_date"], float(r["open_price"]), float(r["high_price"]), float(r["close"])))
    except ValueError: pass
for t in bars: bars[t].sort()
SCALE = "2026-11-28"; BEAR = "2026-11-01"
ev = {}
for r in CL:
    if r["role"] == "source": continue
    k = (r["date"], r["ticker"])
    if k in ev and ev[k]["event_id"].startswith("E"): continue   # WDC: keep cluster row
    ev[k] = r
SILENT = {("2026-12-03", t) for t in ("NTSK", "SAIL", "QLYS", "OKTA", "QBTS")}
EARN = re.compile(r"items 2\.02|reported (?:its )?(?:fiscal )?(?:Q[1-4]|first|second|third|fourth)|quarter(?:ly)? results|Q[1-4] (?:FY)?\d{2,4} (?:results|earnings)", re.I)
def internal(r):
    s = r["live_ep_score"]
    if not s: return None
    s = round(float(s)*4)/4   # stored shown score is rounded to 1dp (31.2 = 31.25)
    return s/1.25 if r["scan_date"] >= SCALE else (s-15)/1.25
def outcome(r):
    b = bars.get(r["ticker"], []); i = next((j for j, x in enumerate(b) if x[0] == r["scan_date"]), None)
    if i is None: return None
    o = b[i][1]; out = {"d0": (b[i][3]/o-1)*100, "n": len(b)-i}
    for w in (5, 10, 20):
        seg = b[i:i+w]; mx = (max(x[2] for x in seg)/o-1)*100
        out[f"mx{w}"] = mx; out[f"full{w}"] = len(seg) == w
    return out
rows = []
for r in A:
    k = (r["scan_date"], r["ticker"]); e = ev.get(k)
    act = r["shadow_tier_last"] if r["live_side"] == "lattice" else r["live_quality_last"]
    txt = r["news"]+" "+r["why"]
    if e: grp = "event"
    elif k in SILENT: grp = "silent_1203"
    elif act == "routine":
        grp = "routine_earnings" if (r["expct_sched"] == "scheduled" and EARN.search(txt)) else "routine_other"
    else: grp = act
    it = internal(r)
    rows.append(dict(r, act=act, grp=grp, ev=e, internal=it, alerted=k in alerts, out=outcome(r),
                     era="bear(Nov-Dec)" if r["scan_date"] >= BEAR else "Aug-Oct",
                     only_grade=(act == "routine" and it is not None and it < 40 and it+15 >= 40)))
P = lambda *a: print(*a)
def cell(rs, w, lvl):
    h = m = o = nb = 0
    for r in rs:
        x = r["out"]
        if x is None: nb += 1
        elif x[f"mx{w}"] >= lvl: h += 1
        elif x[f"full{w}"]: m += 1
        else: o += 1
    return f"{h}/{m}/{o}" + (f" (+{nb} no bar)" if nb else "")
def line(name, rs):
    d0 = [r["out"]["d0"] for r in rs if r["out"]]
    med = f"{st.median(d0):+.1f}" if d0 else "na"; up5 = sum(1 for x in d0 if x >= 5)
    al = sum(r["alerted"] for r in rs); sc = sum(r["internal"] is not None for r in rs)
    ab = sum(1 for r in rs if r["internal"] is not None and r["internal"] >= 40)
    P(f"{name:42s} N={len(rs):3d} dates={len({r['scan_date'] for r in rs}):2d} scored={sc:3d} >=bar={ab:3d} alerted={al:3d} d0med={med} d0>=5%={up5}/{len(d0)} "
      f"| +20%: 5s {cell(rs,5,20)}  10s {cell(rs,10,20)}  20s {cell(rs,20,20)} | +50%: 20s {cell(rs,20,50)}")
P("== composition (all graded rows) =="); P(collections.Counter(r["grp"] for r in rows)); P("live_side", collections.Counter(r["live_side"] for r in rows))
P("grader(live_quality_last) x acting:", collections.Counter((r["live_quality_last"], r["act"]) for r in rows))
P("\n== 1. grades / scores / alerts ==  (hit/miss/open; a short window that already hit counts as hit)")
E = [r for r in rows if r["grp"] == "event"]; edates = {r["scan_date"] for r in E}
G = collections.OrderedDict()
G["event members (clusters E)"] = [r for r in E if r["ev"]["event_id"].startswith("E")]
G["event singles (S)"] = [r for r in E if r["ev"]["event_id"].startswith("S")]
G["event all"] = E
G["event all excl 12-03"] = [r for r in E if r["scan_date"] != "2026-12-03"]
G["other routine: non-earnings"] = [r for r in rows if r["grp"] == "routine_other"]
G["other routine: earnings-type (heuristic)"] = [r for r in rows if r["grp"] == "routine_earnings"]
G["other strong"] = [r for r in rows if r["grp"] == "strong"]
G["other game_changer"] = [r for r in rows if r["grp"] == "game_changer"]
G["mna"] = [r for r in rows if r["grp"] == "mna"]
for k, v in G.items(): line(k, v)
P("\n-- same-date controls (event dates only, excl 12-03) --")
ed = edates - {"2026-12-03"}
for k in ("event all", "other routine: non-earnings", "other routine: earnings-type (heuristic)", "other strong", "other game_changer"):
    line(k+" @event dates", [r for r in G[k] if r["scan_date"] in ed])
P("\n-- by era --")
for era in ("Aug-Oct", "bear(Nov-Dec)"):
    for k in ("event all", "other routine: non-earnings", "other routine: earnings-type (heuristic)", "other strong", "other game_changer"):
        line(f"{era} | {k}", [r for r in G[k] if r["era"] == era])
P("\n-- event rows by grader x acting tier --")
for key, rs in sorted(collections.defaultdict(list, {}).items()): pass
gx = collections.defaultdict(list)
for r in E: gx[(r["live_quality_last"], r["act"])].append(r)
for k, v in gx.items(): line(f"event grader={k[0]} acting={k[1]}", v)
P("\n-- by event type --")
bt = collections.defaultdict(list)
for r in E: bt[r["ev"]["event_type"]].append(r)
for k, v in bt.items():
    line(k, v); line(k+" excl 12-03", [r for r in v if r["scan_date"] != "2026-12-03"])
P("   events per type:", {k: len({r['ev']['event_id'] for r in v}) for k, v in bt.items()})
P("\n== every event row ==")
P("date|ev|type|ticker|grader|acting|shown|internal|bar40|alerted|only_grade|gap|d0|mx5|mx10|mx20|sessions")
for r in sorted(E, key=lambda r: (r["scan_date"], r["ev"]["event_id"])):
    x = r["out"]; f = lambda v: "na" if v is None else f"{v:+.1f}"
    P("|".join(map(str, [r["scan_date"], r["ev"]["event_id"], r["ev"]["event_type"], r["ticker"], r["live_quality_last"], r["act"], r["live_ep_score"] or "-",
        "-" if r["internal"] is None else f"{r['internal']:.0f}", "-" if r["internal"] is None else ("Y" if r["internal"] >= 40 else "n"),
        (alerts[(r["scan_date"], r["ticker"])]["score_tier"] if r["alerted"] else "no"), "ONLY-GRADE" if r["only_grade"] else "", r["gap"],
        f(x and x["d0"]), f(x and x["mx5"]), f(x and x["mx10"]), f(x and x["mx20"]), x["n"] if x else 0])))
P("\n== 12-03 text-silent ==")
for r in rows:
    if r["grp"] == "silent_1203": P(r["ticker"], r["live_quality_last"], r["act"], r["live_ep_score"], r["internal"], r["alerted"], r["only_grade"], r["rule_last"])
P("\n== held back ONLY by grade (acting routine, internal<40, +15>=40), all groups ==")
P(collections.Counter(r["grp"] for r in rows if r["only_grade"]))
P("acting routine & scored, by grp:", collections.Counter(r["grp"] for r in rows if r["act"] == "routine" and r["internal"] is not None))
P("acting routine & unscored, by grp:", collections.Counter(r["grp"] for r in rows if r["act"] == "routine" and r["internal"] is None))
for g in ("routine_other", "routine_earnings"):
    line(f"ONLY-GRADE {g}", [r for r in rows if r["only_grade"] and r["grp"] == g])
P("\n== 3. operator-labelled EPs in window ==")
for t, d in (("CHPT", "2026-09-03"), ("PENG", "2026-10-07"), ("ONT", "2026-11-05")):
    m = [r for r in rows if r["ticker"] == t and r["scan_date"] == d]
    P(t, d, [(r["grp"], r["live_quality_last"], r["act"], r["live_ep_score"], r["why"][:160]) for r in m] or "not in graded table")
P("\n== earnings-type routine rows on event dates (candidates for option c) ==")
for r in rows:
    if r["grp"] in ("routine_earnings", "silent_1203") and r["scan_date"] in edates:
        x = r["out"]
        P(r["scan_date"], r["ticker"], r["sector"], "shown", r["live_ep_score"], "int", r["internal"], "only_grade", r["only_grade"], "d0/mx10", x and (round(x["d0"], 1), round(x["mx10"], 1), x["n"]), "|", r["why"][:110])
P("\n== tail names (+20% in 20s) per group ==")
for k in ("event all", "other strong", "other game_changer"):
    P(k, sorted([(r["scan_date"][5:], r["ticker"], round(r["out"]["mx20"])) for r in G[k] if r["out"] and r["out"]["mx20"] >= 20], key=lambda x: -x[2])[:25])

P("\n== event rows that stayed routine: which keyword test failed ==")
for r in E:
    if r["act"] == "routine": P(r["scan_date"], r["ticker"], "sector-words", r["demotion_marker"], "event-words", r["concrete_event"], "score", r["live_ep_score"] or "-", "relvol", r["relvol"], "gap", r["gap"])
P("\n== routine->strong lifts: event vs non-event ==")
L = [r for r in rows if r["live_quality_last"] == "routine" and r["act"] == "strong"]
line("lifted, event", [r for r in L if r["grp"] == "event"]); line("lifted, non-event", [r for r in L if r["grp"] != "event"])
line("lifted, non-event, Aug-Oct", [r for r in L if r["grp"] != "event" and r["era"] == "Aug-Oct"]); line("lifted, event, Aug-Oct", [r for r in L if r["grp"] == "event" and r["era"] == "Aug-Oct"])
P("\n== would-cross list (acting routine, +15 internal reaches 40) among event + silent ==")
for r in rows:
    if r["only_grade"] and r["grp"] in ("event", "silent_1203"): P(r["scan_date"], r["ticker"], r["internal"], r["out"])
P("\n== unscored share by acting tier ==")
P(collections.Counter((r["act"], r["internal"] is None) for r in rows))
P("relvol of unscored vs scored routine (median):", st.median(float(r["relvol"] or 0) for r in rows if r["act"]=="routine" and r["internal"] is None), st.median(float(r["relvol"] or 0) for r in rows if r["act"]=="routine" and r["internal"] is not None))
P("\n== game-changer what-if on 12-03 (internal +25 vs 40) ==")
for r in rows:
    if r["scan_date"]=="2026-12-03" and (r["grp"] in ("event","silent_1203")) and r["internal"] is not None:
        base = r["internal"] - (15 if r["act"]=="strong" else 0)
        P(r["ticker"], "no-catalyst internal", base, "strong", base+15, "game_changer", base+25)

# ---- advisor checks ----
P("\n== routine rows: last gap <12 x scored ==")
P(collections.Counter((float(r["gap"]) < 12, r["internal"] is not None) for r in rows if r["act"] == "routine"))
P("routine gap>=12 unscored relvol median:", st.median(float(r["relvol"] or 0) for r in rows if r["act"]=="routine" and float(r["gap"])>=12 and r["internal"] is None))
P("routine gap<12 scored: ", [(r["scan_date"][5:], r["ticker"], r["gap"]) for r in rows if r["act"]=="routine" and float(r["gap"])<12 and r["internal"] is not None][:40])
sys.path.insert(0, "/Users/alvinfung/apollo_the_wise")
try:
    from agents.market_intelligence.alert_rank_shadow import classify_expectedness, combined_expectedness_class
    P("\n== option (a) second-order: a grader 'strong' that is unscheduled + sector-confirmed + forward is promoted to game changer (floor 60 internal at gap>=10) ==")
    P("forward-looking is re-derived from the stored 600-char news only (live used the full corpus) -> a bound")
    for r in rows:
        if r["grp"] in ("event", "silent_1203") and r["live_quality_last"] == "routine":
            cls = classify_expectedness(r["news"], None, None, r["news"] + " " + r["why"], None)
            comb = combined_expectedness_class(cls["looking"])
            flag = r["expct_sched"] == "unscheduled" and r["sector_confirm"] == "t"
            if flag or r["scan_date"] == "2026-12-03":
                P(r["scan_date"], r["ticker"], "acting", r["act"], "sched", r["expct_sched"], "sector_confirm", r["sector_confirm"], "fwd(bound)", comb, "gap", r["gap"], "internal", r["internal"],
                  "=> GC-promote" if (flag and comb == "forward") else ("=> possible (fwd unknown)" if flag else ""))
    P("event rows by (sched, sector_confirm):", collections.Counter((r["expct_sched"], r["sector_confirm"]) for r in rows if r["grp"] == "event"))
    P("existing strong->game_changer promotions in window:", [(r["scan_date"], r["ticker"], r["live_ep_score"], r["out"] and round(r["out"]["mx20"])) for r in rows if r["rule_last"] == "strong_promoted_group_repricing"])
except Exception as e:
    P("classifier import failed:", repr(e))
