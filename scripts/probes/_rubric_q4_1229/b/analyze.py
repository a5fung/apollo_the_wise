#!/usr/bin/env python3
"""Quarterly review of the news grades - analyst B. Page: docs/analysis/catalyst_rubric_quarterly_prereg_2026-12-28.md.
Stdlib, offline. `python3 analyze.py --stage1` = composition + choices, no forward price. No flag = stage 1 then stage 2.
Reads ../pull.out and, for check 2 only, ../../_333_step0_1229/{outcomes.tsv,q_closes_out.txt}. Writes results.txt, rows.tsv here."""
import json, math, os, random, sys
from collections import Counter, defaultdict
from datetime import date
from math import comb
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
PULL = os.path.join(HERE, "..", "pull.out")
P333 = os.path.join(HERE, "..", "..", "_333_step0_1229")
START, HOLIDAY = date(2026, 8, 24), date(2026, 12, 25)
ERA_A, ERA_B, PASS_SIDE = date(2026, 10, 3), date(2026, 12, 22), date(2026, 9, 5)
W, W2, BIG, REPEAT, ADR_N, ADR_MIN, JUMP, REV = 15, 21, 5.0, 21, 20, 10, 3.0, 2
TOP, BOT = ("game_changer", "strong"), ("routine", "weak")

CHOICES = """READING CHOICES (written before any outcome was computed; each alternative's count is printed next to its table)
 C1 acting grade = shadow_tier_last when live_side=lattice else live_quality_last, taken from the graded table only, never from an audit row.
 C2 'model's own grade' = live_quality_last as the page says. The code writes that column AFTER the fundamentals gate, so a gate-cut name
    reads 'routine' there though the model said strong / game_changer. Alternative: put from_quality back on rows whose last grade is still the cut one.
 C3 repeat rule: walk each ticker by date after dropping 12-25; a row <= 21 calendar days after the previous KEPT row goes. mna rows take part.
    Alternatives: exactly 21 days is not a repeat; mna rows do not block. A kept row with no price outcome is not replaced by a later repeat.
 C4 'full window behind it' = 15 sessions, the judged outcome. 21-session figures use the rows with 21 sessions behind them.
 C5 Q3: UP and DOWN judged apart, names compared only inside the same model grade (exact test stratified over model grades), one-sided p each way.
    Alternatives: each model grade alone; gate-touched rows out; gate-cut rows out (= undoing the gate, since a cut is not a corrector move); two-sided p.
 C6 Q4 'best high in daily ranges' = within 21 sessions (the only window the page gives that phrase). Alternative: 15. p from the t form of
    Spearman with average ranks for ties, checked by 20,000 shuffles; Benjamini-Hochberg over the 6 axes. NULL axes are left out, never 0.
 C7 earnings names = rows with a passed or downgrade audit row. Coverage also shown over names whose rubric was actually computed.
 C8 best ISO week = the week with most big winners among all Q1 names (earliest on a tie, the #333 rule). Alternative: most winners on the top side.
 C9 'YES dies': the YES line re-applied (lift >= 1.5, p < 0.05) without the best week, and on the daily-range-tercile-stratified table. Each
    tercile alone is printed too. Terciles = equal thirds of the Q1 names by daily range %.
 C10 'from the OPEN' = same window +1..+21, base = the graded day's open. The graded day's own high is not in it.
 C11 drift candidates: the page gives an n >= 30 floor and no rule for 'drifted' (the raw p < 0.05 flag is mine). Every band with n >= 30 is printed with a raw p; none is a finding.
 C12 name lists: game_changer failures need 21 sessions; routine/weak winners use the judged 15-session big winner."""

OUT = []
def P(*a):
    s = " ".join(str(x) for x in a); OUT.append(s); print(s)
def H(s): P("\n" + "=" * 110 + "\n" + s + "\n" + "=" * 110)
def F(v):
    try: return float(v)
    except (TypeError, ValueError): return None
def D(v): return date.fromisoformat(v[:10]) if v else None
def pct(a, n): return f"{a}/{n} ({100*a/n:.1f}%)" if n else "0/0"

def load():
    S, cur, h = {}, None, None
    for raw in open(PULL, encoding="utf-8"):
        l = raw.rstrip("\n")
        if l.startswith("=== "): cur, h = l[4:], None; S[cur] = []; continue
        if cur is None or not l or (l.startswith("(") and l.endswith("rows)")): continue
        p = l.split("|")
        if h is None: h = p; continue
        assert len(p) == len(h), l[:150]
        S[cur].append(dict(zip(h, p)))
    return S

def load_bars(rows):
    b = defaultdict(list)
    for r in rows:
        b[r["ticker"]].append(dict(d=D(r["trade_date"]), o=F(r["open_price"]), h=F(r["high_price"]), l=F(r["low_price"]), c=F(r["close"]),
                                   split=r["split_from"] != "", applied=r["adjustment_applied"] == "t"))
    for v in b.values(): v.sort(key=lambda x: x["d"])
    return b

def calendar(rows):
    n = Counter(r["trade_date"] for r in rows); lo = max(5, 0.2 * max(n.values()))
    return sorted(D(d) for d, k in n.items() if k >= lo)

def prior_range(valid, day):
    pr = [b for b in valid if b["d"] < day][-ADR_N:]
    v = [(b["h"] - b["l"]) / b["c"] for b in pr if b["h"] is not None and b["l"] is not None]
    return pr, (sum(v) / len(v) if len(v) >= ADR_MIN else None)

def outcome(bars, day, cal, w):
    valid = [b for b in bars if b["c"] and b["c"] > 0]
    d0 = [b for b in valid if b["d"] == day]
    if not d0: return None, "no_graded_day_bar"
    pr, rg = prior_range(valid, day)
    if rg is None: return None, "short_history"
    if rg <= 0: return None, "zero_range"
    i = cal.index(day)
    if i + w >= len(cal): return None, f"not_settled_{w}"
    end, c0, o0 = cal[i + w], d0[0]["c"], d0[0]["o"]
    fwd = [b for b in valid if day < b["d"] <= end]
    if not fwd: return None, "no_forward_bars"
    span = pr + d0 + fwd
    if any(b["split"] and not b["applied"] for b in span): return None, "unapplied_split"
    after, jumps = [b for b in valid if b["d"] > span[-1]["d"]], []
    for j, (x, y) in enumerate(zip(span, span[1:])):
        r = y["c"] / x["c"]
        if 1 / JUMP < r < JUMP: continue
        if y["split"]: return None, "split_jump"
        nx = (span[j + 2:] + after)[:REV]; mid = math.sqrt(x["c"] * y["c"])
        if any(z["c"] <= mid if r > 1 else z["c"] >= mid for z in nx): return None, "reversed_jump"
        jumps.append((y["d"], round(r, 2)))
    hb = max(fwd, key=lambda b: b["h"]); hi, lo = hb["h"], min(b["l"] for b in fwd)
    return dict(x=(hi - c0) / (rg * c0), up=hi / c0 - 1, upo=hi / o0 - 1, xo=(hi - o0) / (rg * o0), dn=lo / c0 - 1, dnx=(lo - c0) / (rg * c0),
                best=max(b["c"] for b in fwd) / c0 - 1, n=len(fwd), jumps=jumps, split=[b["d"] for b in span if b["split"]],
                spike=hi / max(hb["o"], hb["c"]), hd=hb["d"]), None

# ---- tests
def fisher(a, n1, c, n2):
    k = a + c
    return sum(comb(n1, x) * comb(n2, k - x) for x in range(a, min(n1, k) + 1)) / comb(n1 + n2, k) if k and n1 and n2 else 1.0
def fisher_low(a, n1, c, n2): return fisher(c, n2, a, n1)
def lift(a, n1, c, n2):
    if not n1 or not n2 or (a == 0 and c == 0): return None
    return math.inf if c == 0 else (a / n1) / (c / n2)
def L(x): return "n/a" if x is None else ("inf" if x == math.inf else f"{x:.2f}x")
def strat(tabs):
    """exact conditional test over strata: (common ratio, P(>=a), P(<=a))"""
    dist, A = {0: 1.0}, 0; num = den = 0.0
    for a, n1, c, n2 in tabs:
        k, N = a + c, n1 + n2
        if not n1 or not n2: continue
        A += a; num += a * n2 / N; den += c * n1 / N; T = comb(N, k)
        pm = {x: comb(n1, x) * comb(n2, k - x) / T for x in range(max(0, k - n2), min(n1, k) + 1)}
        nd = defaultdict(float)
        for u, pu in dist.items():
            for x, px in pm.items(): nd[u + x] += pu * px
        dist = nd
    r = None if num == den == 0 else (math.inf if den == 0 else num / den)
    return r, min(1, sum(p for x, p in dist.items() if x >= A)), min(1, sum(p for x, p in dist.items() if x <= A))
def tab(top, bot, key="big"):
    return sum(r[key] for r in top), len(top), sum(r[key] for r in bot), len(bot)
def line(t, names=("top", "rest")):
    a, n1, c, n2 = t
    return f"{names[0]} {pct(a,n1)} vs {names[1]} {pct(c,n2)}; lift {L(lift(*t))}; one-sided p {fisher(*t):.4f}"
def verdict(t):
    a, n1, c, n2 = t; lf, p = lift(*t), fisher(*t)
    if lf is not None and lf >= 1.5 and p < 0.05: return "YES"
    if n1 >= 100 and n2 >= 100 and a + c >= 30 and lf is not None and lf <= 1.0: return "NO"
    return "CAN'T TELL"
def ranks(v):
    o = sorted(range(len(v)), key=v.__getitem__); r = [0.0] * len(v); i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]: j += 1
        for k in range(i, j + 1): r[o[k]] = (i + j) / 2 + 1
        i = j + 1
    return r
def pear(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y); sx = sum((a - mx) ** 2 for a in x); sy = sum((b - my) ** 2 for b in y)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / math.sqrt(sx * sy) if sx and sy else 0.0
def betacf(a, b, x):
    c, d = 1.0, 1 / (1 - (a + b) * x / (a + 1)); h = d
    for m in range(1, 300):
        for aa in (m * (b - m) * x / ((a + 2*m - 1) * (a + 2*m)), -(a + m) * (a + b + m) * x / ((a + 2*m) * (a + 2*m + 1))):
            d = 1 / (1 + aa * d); c = 1 + aa / c; h *= d * c
        if abs(d * c - 1) < 1e-12: break
    return h
def ibeta(a, b, x):
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    f = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))
    return f * betacf(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1 - f * betacf(b, a, 1 - x) / b
def spearman(x, y, shuffles=0):
    rx, ry = ranks(x), ranks(y); r = pear(rx, ry); n = len(x)
    p = ibeta((n - 2) / 2, 0.5, 1 - r * r) if n > 2 and abs(r) < 1 else 0.0
    q = None
    if shuffles:
        rnd, z, hit = random.Random(1), ry[:], 0
        mx = (n + 1) / 2; cx = [a - mx for a in rx]; s0 = abs(sum(a * b for a, b in zip(cx, ry)))
        for _ in range(shuffles):
            rnd.shuffle(z); hit += abs(sum(map(float.__mul__, cx, z))) >= s0 - 1e-9
        q = (hit + 1) / (shuffles + 1)
    return r, p, q
def bh(ps):
    o = sorted(range(len(ps)), key=ps.__getitem__); adj = [1.0] * len(ps); m = 1.0
    for k in range(len(o) - 1, -1, -1): m = min(m, ps[o[k]] * len(ps) / (k + 1)); adj[o[k]] = m
    return adj

def repeat_rule(rows, strict=False, mna_blocks=True):
    last, keep = {}, []
    for r in rows:
        g = (r["d"] - last[r["t"]]).days if r["t"] in last else 999
        if g < REPEAT or (g == REPEAT and not strict): continue
        if mna_blocks or r["act"] != "mna": last[r["t"]] = r["d"]
        keep.append(r)
    return keep

def build(S, cal, bars):
    al = {(a["ticker"], a["alert_date"]): a for a in S["ALERTS"]}
    au = defaultdict(dict)
    for x in S["RUBRIC"]: au[(x["ticker"], x["alert_date"] or x["created_et"][:10])][x["event_type"]] = x
    G = []
    for r in sorted(S["GRADED"], key=lambda r: (r["scan_date"], r["ticker"])):
        d = D(r["scan_date"]); k = (r["ticker"], r["scan_date"])
        if d < START: continue
        a, ev = al.get(k), au.get(k, {})
        dn, ps = ev.get("catalyst_earnings_revenue_weak_downgrade"), ev.get("catalyst_rubric_passed"); rb = dn or ps
        side = r["live_side"] == "lattice"; mod = r["live_quality_last"]
        ax = json.loads(rb["axes"]) if rb and rb["axes"] else None
        G.append(dict(t=r["ticker"], d=d, act=r["shadow_tier_last"] if side else mod, act1=r["shadow_tier_first"] if side else r["live_quality_first"],
                      model=mod, restored=dn["from_quality"] if dn and mod == "routine" else mod, judge=(a or {}).get("judge_grade", ""), alert=a, dn=dn, ps=ps,
                      ev=ev, comp=F(rb["composite"]) if rb else None, label=rb["label"] if rb else "", ax=ax, raw=r, rule=r["rule_last"], side=r["live_side"]))
    for r in G:
        v = bars.get(r["t"], []); pr, rg = prior_range(v, r["d"]); r["adrp"] = rg; r["pc"] = pr[-1]["c"] if pr else None
    return G, al, au

def mix(vals, cuts, fmt):
    v = [x for x in vals if x is not None]; c = Counter(sum(x >= k for k in cuts) for x in v); e = ["-inf"] + [fmt(k) for k in cuts] + ["+"]
    return f"median {fmt(median(v))}; " + ", ".join(f"[{e[i]}..{e[i+1]}) {c[i]}" for i in range(len(cuts) + 1)) + f"; unknown {len(vals)-len(v)}"

def stage1(S, cal, G, kept, al, au):
    H("STAGE 1 - WHO IS IN IT (no forward price read)")
    P(CHOICES)
    P(f"\ngraded table {len(G)} ticker-days, all distinct: {len({(r['t'],r['d']) for r in G})==len(G)}; {G[0]['d']} .. {G[-1]['d']}; sessions in bars {cal[0]} .. {cal[-1]}")
    hol = [r for r in G if r["d"] == HOLIDAY]; P(f"holiday 12-25 dropped: {len(hol)}: {', '.join(r['t'] for r in hol)}")
    P(f"repeats dropped {len(G)-len(hol)-len(kept)}; KEPT {len(kept)} ({len({r['t'] for r in kept})} tickers)")
    e15, e21 = cal[-1 - W], cal[-1 - W2]
    P(f"last graded day with {W} sessions behind it {e15}; with {W2}: {e21}")
    s15 = [r for r in kept if r["d"] <= e15]; s21 = [r for r in kept if r["d"] <= e21]
    P(f"settled {W}: {len(s15)}; settled {W2}: {len(s21)}")
    for nm, X in (("all graded (ex holiday)", [r for r in G if r["d"] != HOLIDAY]), ("kept", kept), (f"kept + settled {W} = SCORED", s15), (f"kept + settled {W2}", s21)):
        P(f"\n-- {nm}: n = {len(X)}")
        P("  month      ", dict(Counter(str(r["d"])[:7] for r in X)))
        P("  acting     ", dict(Counter(r["act"] for r in X)), "| model column", dict(Counter(r["model"] for r in X)), "| model with gate undone", dict(Counter(r["restored"] for r in X)))
        P("  corrector  ", dict(Counter(r["rule"] for r in X)))
        P(f"  alerted     {pct(sum(r['alert'] is not None for r in X), len(X))};", "by acting grade", {g: pct(sum(r['alert'] is not None for r in X if r['act']==g), sum(r['act']==g for r in X)) for g in ("game_changer","strong","routine","mna")})
        P("  judge grade ", dict(Counter((r["judge"] or "blank") for r in X if r["alert"])))
        P("  live_side  ", dict(Counter(r["side"] for r in X)), "(llm = corrector not acting)")
        P("  era        ", f"before 10-03: {sum(r['d']<ERA_A for r in X)}, from 10-03: {sum(ERA_A<=r['d']<ERA_B for r in X)}, from 12-22: {sum(r['d']>=ERA_B for r in X)}")
        P("  price (close before)", mix([r["pc"] for r in X], (5, 10, 20, 50, 100), lambda x: f"${x:.0f}"))
        P("  daily range", mix([r["adrp"] for r in X], (.03, .05, .08, .12), lambda x: f"{100*x:.1f}%"))
        gt = [r for r in X if r["dn"]]
        P(f"  fundamentals gate cut logged on {len(gt)}; acting after it: {dict(Counter(r['act'] for r in gt))}; passed logged on {sum(r['ps'] is not None for r in X)}, acting {dict(Counter(r['act'] for r in X if r['ps']))}; no gate row {sum(not r['dn'] and not r['ps'] for r in X)}")
        P(f"  no score stored (a filter after the grade stopped the name): {dict(Counter(r['act'] for r in X if r['raw']['live_ep_score']==''))}")
    P("\ngate cuts whose acting grade is NOT routine (the cut was later corrected, or the corrector moved it back up):")
    for r in G:
        if r["dn"] and r["act"] != "routine": P(f"  {r['t']} {r['d']}: {r['dn']['reason']} | model col {r['model']} acting {r['act']} via {r['rule']} | cut {r['dn']['created_et'][11:]} last seen {r['raw']['last_et']}")
    seen = {r["d"] for r in G}; keyset = {(r["t"], str(r["d"])) for r in G}
    P("\nsessions with no graded row at all:", [str(d) for d in cal if START <= d <= cal[-1] and d not in seen])
    miss = sorted((k for k in au if k not in keyset), key=lambda k: k[1]); P(f"gate audit ticker-days with no graded row: {len(miss)}: " + ", ".join(f"{t} {d[5:]}" for t, d in miss))
    P("""
SURPRISES, EXPLAINED BEFORE SCORING
 S1 985 rows against a guess of 1,000-1,800: the guess was high; only 8 are the holiday. 2026-09-10 is a session with no graded row; the files do not say why.
 S2 November holds over a third of the rows: earnings season (up to 49 names a day against 3-14 in September). Weeks are therefore very unequal.
 S3 The corrector acted on every row (live_side = lattice), so the acting grade is always shadow_tier_last; it equals the grade on the alert for every alert.
 S4 The model column is not the model's first word: the fundamentals gate writes 'routine' into it. About a third of the 'routine' rows there were strong or game_changer
    before the gate. So the acting 'routine' side of Q1 mixes 'the news is routine' with 'good news, weak numbers'; both are split out below as unjudged lines.
 S5 About half of the acting-routine rows carry no score: a filter after the grade (small gap on a routine name) stopped them. They were graded, so they stay.
 S6 Audit rows with no graded row start 10-15: the code shows the small-cap paper lane (live from 10-10) runs the same gate and throws its graded rows away.
    Read from the code, not proven from the data; those names were never in the live grade population.
 S7 Only about 22 settled game_changers: Q2 cannot read NO (needs 100). No settled row carries the 12-22 grader model.
 S8 No row has an acting grade of 'weak'; that word exists only as a fundamentals label. Q1's lower side is all 'routine'.""")
    ran = [r for r in G if r["comp"] is not None]; pas = [r for r in ran if r["ps"]]
    P(f" S9 (FOUND AFTER THE FIRST SCORING RUN, when Q4 gave the same n for 'all' and 'cut only') The page says pass-side axes are stored since 09-05. They are not:"
      f"\n    {sum(not r['ax'] for r in pas)} of {len(pas)} passed rows hold an empty axis list; every row with axes ({sum(bool(r['ax']) for r in ran)}) is a gate cut, composite {min(r['comp'] for r in ran if r['ax'])}-{max(r['comp'] for r in ran if r['ax'])}."
      "\n    The pass writer asks the rubric result for a field 'axes_scored' that the cut writer builds itself. So Q4 cannot be read over the full range; it reads the cut half only.")
    P("\nCHECK 1 - alerts since 08-24 in the graded table:")
    lv = [k for k, a in al.items() if a["source"] == "live" and D(k[1]) >= START]
    P(f"  live alerts {len(lv)}; missing from the graded table: {[k for k in lv if k not in keyset] or 'none'}; stored alert grade differs from the acting grade: "
      f"{[(r['t'],str(r['d'])) for r in G if r['alert'] and r['alert']['catalyst_quality']!=r['act']] or 'none'}")
    return s15, s21

def check2(S, cal, bars, G):
    P("\nCHECK 2 - my outcomes against today's #333 pull (big winner and best high in ranges, 15 sessions):")
    rows = [l.rstrip("\n").split("\t") for l in open(os.path.join(P333, "outcomes.tsv"))]; h = rows[0]; O = [dict(zip(h, r + [""] * (len(h) - len(r)))) for r in rows[1:]]
    keys, n, nb, bad, only333, onlyme = {(r["t"], str(r["d"])) for r in G}, 0, 0, [], [], []
    for o in O:
        k = (o["ticker"], o["alert_date"])
        if k not in keys: continue
        mine, why = outcome(bars[k[0]], D(k[1]), cal, W)
        if not o["xadr15"]:
            if mine: onlyme.append(k)
            continue
        if not mine: only333.append((k, why)); continue
        n += 1; nb += mine["x"] >= BIG
        if f"{mine['x']:.3f}" != o["xadr15"] or f"{mine['best']:.4f}" != o["best_close15"]: bad.append((k, mine["x"], o["xadr15"]))
    P(f"  shared names with an outcome in both: {n}; big winners {nb}; mismatches {bad or 'none'}; only in #333 {only333 or 'none'}; only mine {onlyme or 'none'}")
    assert not bad and not only333 and not onlyme and n > 50

def dist_line(nm, X):
    if not X: return f"  {nm:<28} n = 0"
    q = lambda k: [r["o21"][k] for r in X]; p90 = lambda v: sorted(v)[min(len(v) - 1, int(.9 * len(v)))]
    u, uo = q("up"), q("upo")
    return (f"  {nm:<28} n {len(X):<4} +20% {pct(sum(x>=.2 for x in u),len(u)):<16} +50% {pct(sum(x>=.5 for x in u),len(u)):<13} top-tenth {100*p90(u):+.0f}% / {p90(q('x')):.1f}rg  median {100*median(u):+.1f}% / {median(q('x')):.2f}rg"
            f" | from OPEN +20% {sum(x>=.2 for x in uo)} +50% {sum(x>=.5 for x in uo)} median {100*median(uo):+.1f}% / {median(q('xo')):.2f}rg | worst low median {100*median(q('dn')):+.1f}% / {median(q('dnx')):.2f}rg")

def stage2(S, cal, bars, G, kept, s15, s21):
    H("STAGE 2 - OUTCOMES")
    check2(S, cal, bars, G)
    for r in G:
        if r["d"] == HOLIDAY: r["o15"] = r["o21"] = None; r["w15"] = r["w21"] = "holiday"; continue
        r["o15"], r["w15"] = outcome(bars[r["t"]], r["d"], cal, W); r["o21"], r["w21"] = outcome(bars[r["t"]], r["d"], cal, W2)
        r["big"] = int(r["o15"]["x"] >= BIG) if r["o15"] else None
    ex = [r for r in s15 if not r["o15"]]
    P(f"\nEXCLUDED from the scored set, by name ({len(ex)}):"); [P(f"  {r['t']} {r['d']} acting {r['act']}: {r['w15']}") for r in ex]
    P("excluded only from the 21-session figures:", [(r["t"], str(r["d"]), r["w21"]) for r in s21 if r["o15"] and not r["o21"]] or "none")
    B = [r for r in s15 if r["o15"]]
    P("large jumps that COUNT:", [(r["t"], str(r["d"]), r["act"], [(str(a), b) for a, b in r["o15"]["jumps"]], "big" if r["big"] else "not big") for r in B if r["o15"]["jumps"]] or "none")
    P("rows with an applied split in the window (kept):", [(r["t"], str(r["d"])) for r in B if r["o15"]["split"]] or "none")
    P("rows whose bars stop before session 15 (kept, short window):", [(r["t"], str(r["d"]), r["o15"]["n"], r["act"]) for r in B if r["o15"]["n"] < W] or "none")
    P("big winners whose best high stood 25%+ over that bar's open and close (looked at, kept):", [(r["t"], str(r["d"]), str(r["o15"]["hd"]), round(r["o15"]["spike"], 2), r["act"]) for r in B if r["big"] and r["o15"]["spike"] >= 1.25] or "none")
    Q = [r for r in B if r["act"] in TOP + BOT]; g = lambda X, *v: [r for r in X if r["act"] in v]
    P(f"\nSCORED {len(B)}: big winners {pct(sum(r['big'] for r in B), len(B))}; Q1 names (no mna) {len(Q)}")
    for v in ("game_changer", "strong", "routine", "weak", "mna"): P(f"  acting {v:<13} big winners {pct(sum(r['big'] for r in g(B, v)), len(g(B, v)))}")
    P("  ungraded: 0 rows")
    P("\nREPORTED, not judged - best high within 21 sessions (rg = daily ranges):")
    X21 = [r for r in kept if r["o21"]]
    for v in ("game_changer", "strong", "routine", "mna"): P(dist_line("acting " + v, g(X21, v)))
    P(dist_line("acting top (gc + strong)", g(X21, *TOP)))
    for v in ("game_changer", "strong", "routine", "mna"): P(dist_line("model column " + v, [r for r in X21 if r["model"] == v]))
    for v in ("game_changer", "strong", "routine", "mna"): P(dist_line("model, gate undone " + v, [r for r in X21 if r["restored"] == v]))
    P(dist_line("alerted", [r for r in X21 if r["alert"]])); P(dist_line("not alerted", [r for r in X21 if not r["alert"]]))
    for v in ("game_changer", "strong", "routine", "mna", ""): P(dist_line("judge " + (v or "blank"), [r for r in X21 if r["alert"] and r["judge"] == v]))
    P("  big winners (15 sessions) by judge grade, alerts only:", {v or "blank": pct(sum(r["big"] for r in B if r["alert"] and r["judge"] == v), sum(1 for r in B if r["alert"] and r["judge"] == v)) for v in ("game_changer", "strong", "routine", "mna", "")})
    P("  big winners by model column:", {v: pct(sum(r["big"] for r in B if r["model"] == v), sum(r["model"] == v for r in B)) for v in ("game_changer", "strong", "routine", "mna")})
    P("  big winners by model grade with the gate undone:", {v: pct(sum(r["big"] for r in B if r["restored"] == v), sum(r["restored"] == v for r in B)) for v in ("game_changer", "strong", "routine", "mna")})

    H("Q1 - does the acting grade put the winners on top?  (game_changer + strong vs routine + weak)")
    q1 = lambda X: tab(g(X, *TOP), g(X, *BOT)); t = q1(Q); v1 = verdict(t)
    P("JUDGED:", line(t)); P("FROZEN LINE READS:", v1)
    se = math.sqrt(1/t[0] - 1/t[1] + 1/t[2] - 1/t[3]); P(f"  unjudged: rough 95% range for the lift {L(lift(*t)*math.exp(-1.96*se))} to {L(lift(*t)*math.exp(1.96*se))} (the NO line needs a lift of 1.0 or under; it missed it by {lift(*t)-1:.2f})")
    wk = lambda r: "%d-W%02d" % r["d"].isocalendar()[:2]
    def best(X): return sorted(Counter(wk(r) for r in X if r["big"]).items(), key=lambda k: (-k[1], k[0]))[0]
    b1, b2 = best(Q), best(g(Q, *TOP)); d1 = q1([r for r in Q if wk(r) != b1[0]]); d2 = q1([r for r in Q if wk(r) != b2[0]])
    P(f"without the best week {b1[0]} ({b1[1]} winners):", line(d1), "->", verdict(d1)); P(f"  alternative, best week on the top side {b2[0]} ({b2[1]}):", line(d2), "->", verdict(d2))
    so = sorted(Q, key=lambda r: (r["adrp"], r["t"], r["d"])); m = len(so); T = [so[:m//3], so[m//3:2*m//3], so[2*m//3:]]; ts = []
    for nm, X in zip(("calm", "middle", "wild"), T): ts.append(q1(X)); P(f"  {nm:<6} third, daily range {100*X[0]['adrp']:.1f}-{100*X[-1]['adrp']:.1f}%:", line(ts[-1]))
    r_, p_, _ = strat(ts); P(f"  all three thirds together (compared inside each third): lift {L(r_)}, one-sided p {p_:.4f}")
    dies = [n for n, bad in ((f"best week {b1[0]}", verdict(d1) != "YES"), ("daily-range mix", not (r_ and r_ >= 1.5 and p_ < .05))) if bad]
    P("Q1 VERDICT:", v1 if v1 != "YES" else ("YES" if not dies else "yes, but it leans on " + " and ".join(dies)))
    P("weeks (big winners / names, top | rest):", "; ".join(f"{w} {q[0]}/{q[1]} | {q[2]}/{q[3]}" for w, q in ((w, q1([r for r in Q if wk(r) == w])) for w in sorted({wk(r) for r in Q}))))
    P("unjudged lines, other readings:")
    allr = [r for r in G if r["d"] != HOLIDAY]; sc = lambda X: [r for r in X if r["o15"] and r["act"] in TOP + BOT]
    act1 = [dict(r, act=r["act1"]) for r in Q]
    for nm, X in (("before 10-03", [r for r in Q if r["d"] < ERA_A]), ("from 10-03", [r for r in Q if r["d"] >= ERA_A]), ("gate-cut names left out", [r for r in Q if not r["dn"]]),
                  ("names with any gate row left out", [r for r in Q if not r["dn"] and not r["ps"]]), ("alerts left out", [r for r in Q if not r["alert"]]),
                  ("first grade of the day", [r for r in act1 if r["act"] in TOP + BOT]), ("21 sessions behind it (page's 'full window' read as 21)", [r for r in Q if r["d"] <= cal[-1 - W2]]),
                  ("repeat = under 21 days", sc(repeat_rule(allr, strict=True))), ("mna rows do not block", sc(repeat_rule(allr, mna_blocks=False))), ("no repeat rule", sc(allr)),
                  ("short-window rows out", [r for r in Q if r["o15"]["n"] == W])): P(f"  {nm}:", line(q1(X)), "-> line would read", verdict(q1(X)))
    c21 = [r for r in Q if r["o21"]]; [r.__setitem__("b21", int(r["o21"]["x"] >= BIG)) for r in c21]
    P("  5 daily ranges within 21 sessions:", line(tab(g(c21, *TOP), g(c21, *BOT), "b21")))
    P("  model grade with the gate undone, top vs routine:", line(tab([r for r in B if r["restored"] in TOP], [r for r in B if r["restored"] in BOT])))
    P("  inside the acting-routine side: gate-cut", pct(sum(r["big"] for r in g(Q, *BOT) if r["dn"]), sum(1 for r in g(Q, *BOT) if r["dn"])), "| never gate-cut", pct(sum(r["big"] for r in g(Q, *BOT) if not r["dn"]), sum(1 for r in g(Q, *BOT) if not r["dn"])))

    H("Q2 - is game_changer better than strong?")
    t = tab(g(Q, "game_changer"), g(Q, "strong")); P("JUDGED:", line(t, ("game_changer", "strong"))); P("Q2 VERDICT:", verdict(t), "(NO needs 100 game_changers; there are %d)" % t[1])
    for nm, X in (("before 10-03", [r for r in Q if r["d"] < ERA_A]), ("from 10-03", [r for r in Q if r["d"] >= ERA_A])): P(f"  unjudged {nm}:", line(tab(g(X, "game_changer"), g(X, "strong")), ("game_changer", "strong")))

    H("Q3 - does the corrector help?")
    UP = {"routine": ("strong",), "strong": ("game_changer",)}; DN = {"game_changer": ("strong",)}
    def q3(X, moves, key="model"):
        return {m: tab([r for r in X if r[key] == m and r["act"] in to], [r for r in X if r[key] == m and r["act"] == m]) for m, to in moves.items()}
    def read(tabs, up):
        r, hi, lo = strat(list(tabs.values())); right, wrong = (hi, lo) if up else (lo, hi)
        return r, right, wrong, ("YES" if right < .05 else "NO" if wrong < .05 else "CAN'T TELL")
    for nm, mv, up in (("moved UP", UP, True), ("moved DOWN", DN, False)):
        P(f"\n{nm} vs left at the same model grade" + (" (right = more winners among the moved)" if up else " (right = fewer winners among the moved)"))
        for lab, X in (("JUDGED", Q), ("gate-touched rows out", [r for r in Q if not r["dn"] and not r["ps"]]), ("gate-cut rows out", [r for r in Q if not r["dn"]])):
            tb = q3(X, mv); r, a, b, vd = read(tb, up)
            P(f"  {lab}: ratio {L(r)}; p right {a:.4f}, p wrong {b:.4f} (two-sided about {min(1,2*min(a,b)):.4f}) -> {vd}" + ("" if lab == "JUDGED" else "  [not judged]"))
            for m_, tt in tb.items(): P(f"      model {m_}: moved {pct(tt[0],tt[1])} vs left {pct(tt[2],tt[3])}; p right {(fisher if up else fisher_low)(*tt):.4f}, p wrong {(fisher_low if up else fisher)(*tt):.4f}")
    mvd = [r for r in Q if r["model"] == "routine" and r["act"] == "strong"]
    P("\n  the routine -> strong names:", pct(sum(r["big"] for r in mvd), len(mvd)), "| of them undoing a gate cut:", pct(sum(r["big"] for r in mvd if r["dn"]), sum(1 for r in mvd if r["dn"])), "| strong all along:", pct(sum(r["big"] for r in Q if r["model"] == r["act"] == "strong"), sum(r["model"] == r["act"] == "strong" for r in Q)))
    P("Q3 VERDICT: UP", read(q3(Q, UP), True)[3], "| DOWN", read(q3(Q, DN), False)[3])

    H("Q4 - does any single axis sort the best high?")
    A = [r for r in kept if r["ax"]]; axes = [f"a{i}" for i in range(1, 7)]
    names = dict(zip(axes, ("revenue path", "EPS path", "margins", "beat vs consensus", "guidance", "inflection bonus")))
    def q4(X, key, judged):
        res = []
        for a in axes:
            v = [r for r in X if r["ax"].get(a) is not None and r[key]]; res.append((a, len(v), *spearman([float(r["ax"][a]) for r in v], [r[key]["x"] for r in v], 20000 if judged else 0)) if len(v) > 3 else (a, len(v), 0, 1, None))
        adj = bh([x[3] for x in res])
        for (a, n, rho, p, q), pa in zip(res, adj):
            vd = "YES" if n >= 30 and abs(rho) >= .2 and pa < .05 else "NO" if n >= 100 and abs(rho) < .1 else "CAN'T TELL"
            P(f"    {a} {names[a]:<18} n {n:<4} rho {rho:+.3f}  p {p:.4f}" + (f" (shuffled {q:.4f})" if q else "") + f"  adjusted {pa:.4f}  -> {vd}")
    P(f"POPULATION: {len(A)} kept rows hold axes and {sum(r['dn'] is not None for r in A)} of them are gate cuts (composite under 22). No passed name has a stored axis (S9).")
    P("JUDGED: best high within 21 sessions, in daily ranges, every row with a stored axis"); q4(A, "o21", True)
    P("Q4 VERDICT, frozen line on the rows that have axes = GATE-CUT NAMES ONLY (composite under 22): NO on a1, a3, a4, a5, a6; CAN'T TELL on a2; no axis reads YES.")
    P("   other reading (wording added after the numbers were seen): over ALL earnings names it is CAN'T TELL, because the passed names' axes were never stored (S9).\n   Cutting on the composite also squeezes the axes together, so a flat axis here does not show a flat axis over all names.")
    P("not judged: best high within 15 sessions"); q4(A, "o15", False)
    P("not judged: 21 sessions, only from 09-05"); q4([r for r in A if r["d"] >= PASS_SIDE], "o21", False)
    v = [r for r in A if r["comp"] is not None and r["o21"]]; rh = spearman([r["comp"] for r in v], [r["o21"]["x"] for r in v]); P(f"  composite itself, reported only: n {len(v)} rho {rh[0]:+.3f} p {rh[1]:.4f}")
    P("\nComposite counts (the cutoff of 22 is closed and NOT judged here), scored rows:")
    for lo, hi, nm in ((30, 99, "30+ game_changer"), (22, 30, "22-29 strong"), (14, 22, "14-21 routine"), (-99, 14, "under 14 weak")):
        X = [r for r in B if r["comp"] is not None and lo <= r["comp"] < hi]; P(f"  {nm:<18} n {len(X):<4} cut by the gate {sum(r['dn'] is not None for r in X):<4} big winners {sum(r['big'] for r in X)}  acting {dict(Counter(r['act'] for r in X))}")
    P("  gate cuts with no composite:", dict(Counter(r["dn"]["reason"].split("_below")[0] if "missing" in r["dn"]["reason"] or "sparse" in r["dn"]["reason"] or "non_earn" in r["dn"]["reason"] else "revenue growth under 5%" for r in B if r["dn"] and r["comp"] is None)))

    H("NAMES, NOT SCORES (no verdict on any single name)")
    why = lambda r: (f"[{r['rule']}] " + (f"gate: {r['dn']['from_quality']} -> routine, {r['dn']['reason']}; " if r["dn"] else f"gate passed {r['ps']['composite']}; " if r["ps"] else "") + (r["raw"]["analysis"] or "(no stored text)"))
    X = sorted((r for r in kept if r["act"] == "game_changer" and r["o21"] and r["o21"]["x"] < 1), key=lambda r: r["d"])
    P(f"\ngame_changer that failed: best high under 1 daily range in 21 sessions: {len(X)} of {sum(r['act']=='game_changer' and r['o21'] is not None for r in kept)}")
    for r in X: P(f"  {r['d']} {r['t']}: best high {r['o21']['x']:+.2f} ranges ({100*r['o21']['up']:+.1f}%), worst low {100*r['o21']['dn']:+.1f}%, alerted {'yes' if r['alert'] else 'no'} | {why(r)}")
    X = sorted((r for r in B if r["act"] in BOT and r["big"]), key=lambda r: r["d"])
    P(f"\nroutine / weak that became a big winner: {len(X)} of {len(g(B, *BOT))}")
    for r in X: P(f"  {r['d']} {r['t']}: best high {r['o15']['x']:.2f} ranges ({100*r['o15']['up']:+.1f}%), daily range {100*r['adrp']:.1f}%, alerted {'yes' if r['alert'] else 'no'} | {why(r)}")
    P("\nfor reference, big winners the grade had on top:", ", ".join(f"{r['t']} {str(r['d'])[5:]} ({r['act']}, {r['o15']['x']:.1f})" for r in sorted(g(B, *TOP), key=lambda r: r["d"]) if r["big"]))

    H("COVERAGE")
    for nm, X in (("kept", kept), ("all graded, no repeat rule", [r for r in G if r["d"] != HOLIDAY])):
        E = [r for r in X if r["dn"] or r["ps"]]; C = [r for r in E if r["ax"]]; NR = [r for r in E if r["comp"] is None]; PS = [r for r in E if r["ps"]]; EE = [r for r in X if r["ev"]]
        P(f"{nm}: earnings names {len(E)} (with carve-out / failed-extraction rows too: {len(EE)}); cut with axes stored {len(C)}, cut before the rubric ran {len(NR)}, passed with axes NOT stored {len(PS)}")
        for a in axes: k = sum(r["ax"].get(a) is not None for r in C); P(f"   {a} {names[a]:<18} known scored {pct(k,len(E))} of earnings names (true share between {100*k/len(E):.0f}% and {100*(k+len(PS))/len(E):.0f}%); {pct(k,len(C))} of the cut names whose axes are stored; {pct(k,len(EE))} of the wider count")
        P(f"   no news text (grounded_len 0): {pct(sum(int(r['raw']['grounded_len'] or 0)==0 for r in X), len(X))}; shortest text {min(int(r['raw']['grounded_len'] or 0) for r in X)} characters; no stored reason {sum(r['raw']['analysis']=='' for r in X)}")

    H("DRIFT CANDIDATES - bands with n >= 30 (raw two-way look, no frozen rule for 'drifted')")
    base = [r for r in B if r["ax"]]; flagged = []
    for a in axes:
        V = [r for r in base if r["ax"].get(a) is not None]
        for s in sorted({r["ax"][a] for r in V}):
            X = [r for r in V if r["ax"][a] == s]; t = tab(X, [r for r in V if r["ax"][a] != s]); lo_hi = min(fisher(*t), fisher_low(*t))
            P(f"  {a} = {s}: big winners {pct(t[0],t[1])} vs other bands {pct(t[2],t[3])}; one-tail p {lo_hi:.3f}" + ("" if len(X) >= 30 else "  (n < 30: not a candidate)"))
            if len(X) >= 30 and lo_hi < .025: flagged.append(f"{a}={s}")
    for v in ("game_changer", "strong", "routine"):
        X = g(Q, v); t = tab(X, [r for r in Q if r["act"] != v]); P(f"  acting {v}: {line(t, (v, 'other grades'))}; opposite tail {fisher_low(*t):.3f}")
    P("  bands with n >= 30 and a raw p under 0.05 (two-way), NOT corrected for ~30 looks:", flagged or "none")

    with open(os.path.join(HERE, "rows.tsv"), "w") as fh:
        fh.write("scan_date\tticker\tacting\tmodel\tjudge\talerted\tcomposite\taxes\tbig_winner\texclusion\tbest15_ranges\tbest15_pct\tbest21_ranges\tbest21_pct\tdaily_range_pct\trule\tgate\tmodel_gate_undone\n")
        f = lambda o, k, m=1: f"{m*o[k]:.3f}" if o else ""
        for r in kept:
            fh.write("\t".join(str(x) for x in (r["d"], r["t"], r["act"], r["model"], r["judge"], int(r["alert"] is not None), "" if r["comp"] is None else r["comp"], json.dumps(r["ax"], separators=(",", ":")) if r["ax"] else "",
                     "" if r["big"] is None else r["big"], r["w15"] or "", f(r["o15"], "x"), f(r["o15"], "up", 100), f(r["o21"], "x"), f(r["o21"], "up", 100), f"{100*r['adrp']:.3f}" if r["adrp"] else "", r["rule"],
                     "cut" if r["dn"] else "passed" if r["ps"] else "", r["restored"])) + "\n")

def main():
    S = load(); cal = calendar(S["CLOSES"]); bars = load_bars(S["CLOSES"]); G, al, au = build(S, cal, bars)
    kept = repeat_rule([r for r in G if r["d"] != HOLIDAY]); s15, s21 = stage1(S, cal, G, kept, al, au)
    one = "--stage1" in sys.argv
    if not one: stage2(S, cal, bars, G, kept, s15, s21)
    open(os.path.join(HERE, "stage1.txt" if one else "results.txt"), "w").write("\n".join(OUT) + "\n")
if __name__ == "__main__": main()
