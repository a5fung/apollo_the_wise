#!/usr/bin/env python3
"""#720 run 2026-12-20 - agenda reads. Reads ONLY this run's captured CSVs (no DB, no network).
Run: python3 analysis/agenda_calc.py > analysis/agenda_calc.out  (from the run folder)"""
import csv, json, statistics as st, sys
from collections import defaultdict, Counter
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
csv.field_size_limit(10**9)
D = Path(__file__).resolve().parent.parent / "data"
ET = ZoneInfo("America/New_York")
EXCL = {"MTW", "ABCL", "OUST", "AMLX", "ZYME"}          # the runner's L3 exclusion list (review.md population row)
NARROW_FIRST = date(2026, 11, 30)                       # setup_versions.py: breakout_v1.5-narrow first_session
def fl(x):
    try: return float(x)
    except (TypeError, ValueError): return None
def et_day(ts):
    return datetime.fromisoformat(ts.replace("+00", "+00:00")).astimezone(ET).date()
def med(xs):
    xs = [x for x in xs if x is not None]
    return st.median(xs) if xs else None
def ver(d): return "v1.5-narrow" if d >= NARROW_FIRST else "v1.4"
trades = list(csv.DictReader(open(D / "trades.csv")))
sd = {r["trade_id"]: r for r in csv.DictReader(open(D / "sell_discipline.csv"))}
bars = defaultdict(list)
for r in csv.DictReader(open(D / "daily_bars.csv")):
    bars[r["ticker"]].append((date.fromisoformat(r["trade_date"]), fl(r["high_price"]), fl(r["low_price"]), fl(r["close"])))
for v in bars.values(): v.sort()
last_bar = max(b[-1][0] for b in bars.values())
print("last daily bar in capture:", last_bar)

# ---------- breakout paper book: stop width vs outcome, by setup version ----------
bo = [t for t in trades if t["signal_type"] == "breakout_v1" and t["status"] == "closed" and t["ticker"] not in EXCL]
print(f"\n== D. breakout v1 paper, closed, excluded list removed: n {len(bo)}")
rows = []
for t in bo:
    s = sd.get(t["id"], {})
    fday = et_day(t["filled_at"]); cday = et_day(t["closed_at"])
    ex = json.loads(t["exits"] or "[]")
    reasons = [e["reason"] for e in ex]
    entry = fl(t["entry_price"]); hard = fl(t["hard_stop"]); adr = fl(s.get("adr_20_pct"))
    b = [x for x in bars.get(t["ticker"], []) if x[0] >= fday][:11]      # day 0 .. day 10
    adr_px = entry * adr / 100 if adr else None
    # deepest low day0..day10 in ADR below the fill, and where a 1.0-ADR stop would sit
    mae_adr = max((entry - x[2]) / adr_px for x in b) if b and adr_px else None
    # walk a 1.0 ADR stop on daily bars from day 0: stopped if low <= entry - adr_px ; else max high
    wide_stopped, mx = None, entry
    if b and adr_px:
        wide_stopped = False
        for x in b:
            if x[2] <= entry - adr_px: wide_stopped = True; break
            mx = max(mx, x[1])
    rows.append(dict(id=t["id"], tk=t["ticker"], fday=fday, cday=cday, ver=ver(fday), r=fl(s.get("realized_r")),
                     peak=fl(s.get("peak_r")), spa=fl(s.get("stop_per_adr")), spct=fl(s.get("stop_pct")),
                     hold=int(s.get("hold_trading_days") or 0), reasons=reasons,
                     full_loss=(reasons == ["stop_hit"] and (fl(s.get("realized_r")) or 0) <= -0.9),
                     same_day=(fday == cday), mae_adr=mae_adr, wide_stopped=wide_stopped,
                     wide_mfe_adr=((mx - entry) / adr_px if adr_px else None), nb=len(b),
                     in_window=(cday >= date(2026, 11, 22))))
def summ(label, xs):
    if not xs: print(f"{label}: n 0"); return
    fl_ = [x for x in xs if x["full_loss"]]
    print(f"{label}: n {len(xs)} | sum R {sum(x['r'] for x in xs):+.2f} | mean {sum(x['r'] for x in xs)/len(xs):+.2f} | "
          f"median stop/ADR {med([x['spa'] for x in xs]):.2f} | full-loss stop-outs {len(fl_)} ({sum(x['same_day'] for x in fl_)} same day) | "
          f"median peak R {med([x['peak'] for x in xs]):+.2f} | >= +2R peak {sum(1 for x in xs if x['peak']>=2)} | "
          f"best R {max(x['r'] for x in xs):+.2f} | best peak {max(x['peak'] for x in xs):+.2f}")
summ("all (carried + window)", rows)
for v in ("v1.4", "v1.5-narrow"):
    summ(f"  version {v} (all)", [x for x in rows if x["ver"] == v])
w = [x for x in rows if x["in_window"]]
summ("window only (closed 11-22..12-20)", w)
for v in ("v1.4", "v1.5-narrow"):
    summ(f"  version {v} (window)", [x for x in w if x["ver"] == v])
print("exit reasons (final leg), all:", Counter(x["reasons"][-1] for x in rows), "| window:", Counter(x["reasons"][-1] for x in w))
print("\nstop/ADR thirds (all closed, by version NOT pooled below):")
for v in ("v1.4", "v1.5-narrow", "both (context only)"):
    xs = [x for x in rows if v.startswith("both") or x["ver"] == v]
    for lo, hi in ((0, 0.45), (0.45, 0.55), (0.55, 9)):
        b_ = [x for x in xs if lo <= x["spa"] < hi]
        if not b_: print(f"  {v} stop/ADR [{lo},{hi}): n 0"); continue
        print(f"  {v} stop/ADR [{lo},{hi}): n {len(b_)} | full-loss stop-outs {sum(x['full_loss'] for x in b_)} | same-day {sum(x['full_loss'] and x['same_day'] for x in b_)} | "
              f"sum R {sum(x['r'] for x in b_):+.2f} | median peak {med([x['peak'] for x in b_]):+.2f} | peak>=2R {sum(1 for x in b_ if x['peak']>=2)} | {' '.join(x['tk'] for x in b_)}")
print("\nfull-loss stop-outs: deepest low in the 11 sessions from the fill day, in ADR below the fill; and a 1.0-ADR stop walked on DAILY bars (proxy)")
fls = [x for x in rows if x["full_loss"]]
for x in sorted(fls, key=lambda x: x["fday"]):
    print(f"  {x['fday']} {x['tk']:<5} {x['ver']:<11} stop {x['spa']:.2f} ADR  R {x['r']:+.2f}  deepest low {x['mae_adr']:.2f} ADR below fill (bars {x['nb']})  "
          f"1.0-ADR stop: {'STOPPED' if x['wide_stopped'] else 'held'}  max high after {x['wide_mfe_adr']:+.2f} ADR above fill")
for v in ("v1.4", "v1.5-narrow"):
    xs = [x for x in fls if x["ver"] == v]
    held = [x for x in xs if x["wide_stopped"] is False]
    print(f"  {v}: full-loss stop-outs {len(xs)}; a 1.0-ADR stop (daily proxy) still stopped {sum(1 for x in xs if x['wide_stopped'])}, held {len(held)} "
          f"(of the held: max high >= +1 ADR above fill on {sum(1 for x in held if x['wide_mfe_adr']>=1)}, >= +2 ADR on {sum(1 for x in held if x['wide_mfe_adr']>=2)}; "
          f"with all 11 sessions of bars {sum(1 for x in held if x['nb']==11)})")

# ---------- magna53 live: where orb_low sits vs the signed stop ----------
print("\n== A. MAGNA53 live fills in the capture: orb_low vs the signed stop (hard_stop = entry - 2R)")
mg = [t for t in trades if t["signal_type"] == "magna53" and t["account_mode"] == "live" and t["filled_at"]]
fr, pierced = [], []
for t in mg:
    e, ol, hs = fl(t["entry_price"]), fl(t["orb_low"]), fl(t["hard_stop"])
    if None in (e, ol, hs) or e <= hs: continue
    frac = (e - ol) / (e - hs); fr.append(frac)
    fday = et_day(t["filled_at"]); cday = et_day(t["closed_at"]) if t["closed_at"] else last_bar
    b = [x for x in bars.get(t["ticker"], []) if fday <= x[0] <= cday]
    lows = [x[2] for x in b]
    s = sd.get(t["id"], {})
    # sessions where the low went through orb_low but stayed above the signed stop, before the exit day
    hit_orb = any(l <= ol for l in lows); hit_hard = any(l <= hs for l in lows)
    first_orb = next((x[0] for x in b if x[2] <= ol), None)
    first_hard = next((x[0] for x in b if x[2] <= hs), None)
    pierced.append((t["ticker"], str(fday), t["status"], round(frac, 2), hit_orb, hit_hard, str(first_orb), str(first_hard), s.get("realized_r"), s.get("peak_r")))
print(f"n {len(fr)}; (entry - orb_low) / (entry - signed stop): median {med(fr):.2f}, min {min(fr):.2f}, max {max(fr):.2f}; orb_low above the signed stop on {sum(1 for x in fr if x < 1)} of {len(fr)}")
n_orb_first = 0
for p in pierced:
    orb_first = p[4] and (not p[5] or p[6] < p[7])
    n_orb_first += orb_first
    print("  ", p, "<- low went through orb_low on an EARLIER session than the signed stop (or the signed stop never traded)" if orb_first else "")
print(f"fills whose daily low went through orb_low on an earlier session than the signed stop (or with the signed stop never touched): {n_orb_first} of {len(pierced)}")
print("breakout paper rows: orb_low vs stop on the row at close (stop moves to the fill after a third):")
d_ = [(t['ticker'], fl(t['orb_low']), fl(t['hard_stop'])) for t in trades if t['signal_type']=='breakout_v1' and t['filled_at']]
print(f"  n {len(d_)}; orb_low == hard_stop within 1 cent on {sum(1 for x in d_ if abs(x[1]-x[2])<=0.011)}; orb_low above hard_stop on {sum(1 for x in d_ if x[1]-x[2]>0.011)}: {[x for x in d_ if x[1]-x[2]>0.011]}")

# ---------- narrow vs original-only breaks (entry_day rows) ----------
print("\n== C. narrow vs original-only breaks, from the 15:55 entry_day rows (counts only; the per-name would-buy rows are NOT in this capture)")
aud = list(csv.DictReader(open(D / "audit_breakout.csv")))
import re
tn = to = days = 0
for r in aud:
    if r["event_type"] != "breakout_v1_entry_day": continue
    m = re.search(r"narrow list (\d+), not narrow (\d+), no reading (\d+); broke today: narrow (\d+), original-only (\d+)", r["summary"])
    dday = r["summary"][:10]
    if not m: continue
    nl, nn, nr, bn, bo_ = map(int, m.groups())
    seated = [t["ticker"] for t in trades if t["signal_type"] == "breakout_v1" and t["filled_at"] and str(et_day(t["filled_at"])) == dday]
    print(f"  {dday}: narrow list {nl}, not narrow {nn}; broke: narrow {bn}, original-only {bo_}; paper bought {len(seated)} {seated}")
    if dday >= "2026-11-30": tn += bn; to += bo_; days += 1
print(f"  sessions 11-30..12-18 with the split: {days}; name-days that broke: narrow {tn}, original-only {to} ({to/(tn+to):.0%} of all breaks were names paper may not buy)")

# ---------- the PROPOSE lens under scrutiny: missed by slots vs seated ----------
print("\n== LENS. missed by slots vs seated - the runner's proxy, then with the BREAK DAY's own low counted")
def walk(entry, stop, day, tk, include_day0):
    width = entry - stop
    b = bars.get(tk, [])
    fwd = [x for x in b if x[0] > day][:10]
    if width <= 0 or len(fwd) < 10: return None
    d0 = [x for x in b if x[0] == day]
    seq = (d0 if include_day0 else []) + fwd
    if include_day0 and not d0: return None
    tgt = entry + 2 * width; plus2 = stopped = False; mx = entry; d0stop = False
    for i, x in enumerate(seq):
        if include_day0 and i == 0:
            # the stop is the day's low at the break, so a lower low on the break day is a stop-out AFTER the break
            if x[2] < stop - 1e-9: stopped = True; d0stop = True; break
            mx = max(mx, x[1])
            if x[1] >= tgt: plus2 = True
            continue
        if x[2] <= stop: stopped = True; break
        mx = max(mx, x[1])
        if x[1] >= tgt: plus2 = True
    # verify 12-20: MFE = best high BEFORE the stop over the 10 sessions (plan's MFE_10), not capped at the first +2R day
    return dict(plus2=plus2, mfe=(mx - entry) / width, d0stop=d0stop, stopped=stopped)
missed = []
for r in aud:
    if r["event_type"] != "breakout_v1_missed_by_slots": continue
    j = json.loads(r["detail"])
    if fl(j.get("width")) is None or fl(j.get("adr20")) is None or j["width"] > j["adr20"]: continue
    missed.append(dict(tk=j["ticker"], day=date.fromisoformat(j["day"]), e=fl(j["break_price"]), s=fl(j["stop"]), wa=j["width"] / j["adr20"], minute=j["minute"], rank=j.get("list_rank")))
mdays = {m["day"] for m in missed}
seated = []
for t in trades:
    if t["signal_type"] != "breakout_v1" or not t["filled_at"]: continue
    fday = et_day(t["filled_at"])
    if fday not in mdays: continue
    s = sd.get(t["id"], {})
    m_ = datetime.fromisoformat(t["filled_at"].replace("+00", "+00:00")).astimezone(ET)
    seated.append(dict(tk=t["ticker"], day=fday, e=fl(t["entry_price"]), s=fl(t["hard_stop"]), wa=fl(s.get("stop_per_adr")), minute=(m_.hour - 9) * 60 + m_.minute - 30, r=fl(s.get("realized_r"))))
print(f"missed records (width rule applied) {len(missed)}, distinct names {len({m['tk'] for m in missed})}, days {len(mdays)}; seated same days {len(seated)}")
def rep(label, xs, inc):
    ws = [(x, walk(x["e"], x["s"], x["day"], x["tk"], inc)) for x in xs]
    ws = [(x, w_) for x, w_ in ws if w_]
    if not ws: print(f"  {label}: n 0 mature"); return
    n = len(ws); p2 = sum(w_["plus2"] for _, w_ in ws)
    print(f"  {label}: mature n {n} | +2R before stop {p2} ({p2/n:.0%}) | median MFE {med([w_['mfe'] for _, w_ in ws]):+.2f}R | "
          f"MFE >= 4R {sum(1 for _, w_ in ws if w_['mfe']>=4)} ({sum(1 for _, w_ in ws if w_['mfe']>=4)/n:.0%}) | "
          + (f"stopped on the break day {sum(w_['d0stop'] for _, w_ in ws)} ({sum(w_['d0stop'] for _, w_ in ws)/n:.0%}) | " if inc else "")
          + f"median stop/ADR {med([x['wa'] for x, _ in ws]):.2f} | median break minute {med([x['minute'] for x, _ in ws]):.0f}")
for inc, name in ((False, "RUNNER PROXY (walk starts the session AFTER the break day)"), (True, "BREAK DAY COUNTED (a lower low on the break day = stopped)")):
    print(name)
    rep("missed, all", missed, inc); rep("seated, all", seated, inc)
    for v in ("v1.4", "v1.5-narrow"):
        rep(f"missed {v}", [m for m in missed if ver(m["day"]) == v], inc)
        rep(f"seated {v}", [m for m in seated if ver(m["day"]) == v], inc)
    rep("missed, break in the first 30 minutes", [m for m in missed if m["minute"] <= 30], inc)
    rep("missed, break after the first 30 minutes", [m for m in missed if m["minute"] > 30], inc)
    rep("missed, list rank <= 20", [m for m in missed if m["rank"] and m["rank"] <= 20], inc)
print("seated real R on the same days: n", len([s for s in seated if s['r'] is not None]), "sum", round(sum(s['r'] for s in seated if s['r'] is not None), 2))
print("missed records per day: median", med([c for c in Counter(m['day'] for m in missed).values()]))

# ---------- missed records by stop width (n large; daily proxy with the break day counted) ----------
print("\n== D2. missed-by-slots records by stop width in ADR (break day counted; would-have rows, not trades)")
for v in ("v1.4", "v1.5-narrow"):
    for lo, hi in ((0, 0.30), (0.30, 0.45), (0.45, 0.60), (0.60, 1.01)):
        rep(f"{v} stop/ADR [{lo},{hi})", [m for m in missed if ver(m["day"]) == v and lo <= m["wa"] < hi], True)
# the same in ADR units (one unit for every width): max high above the break in ADR before a low under the stop, break day counted
def adr_walk(m):
    b = bars.get(m["tk"], []); d0 = [x for x in b if x[0] == m["day"]]; fwd = [x for x in b if x[0] > m["day"]][:10]
    if not d0 or len(fwd) < 10: return None
    adr_px = (m["e"] - m["s"]) / m["wa"]; mx = m["e"]
    for i, x in enumerate(d0 + fwd):
        if (i == 0 and x[2] < m["s"] - 1e-9) or (i > 0 and x[2] <= m["s"]): break
        mx = max(mx, x[1])
    return (mx - m["e"]) / adr_px
print("the same rows, best price before the stop in ADR above the break (one unit for every width):")
for lo, hi in ((0, 0.30), (0.30, 0.45), (0.45, 0.60), (0.60, 1.01)):
    xs = [a for a in (adr_walk(m) for m in missed if lo <= m["wa"] < hi) if a is not None]
    print(f"  both versions stop/ADR [{lo},{hi}): n {len(xs)} | median best {med(xs):+.2f} ADR | mean {sum(xs)/len(xs):+.2f} ADR | >= +2 ADR {sum(1 for a in xs if a>=2)} ({sum(1 for a in xs if a>=2)/len(xs):.0%})")

# ---------- A (corrected): strictly BELOW orb_low on the fill day while the signed stop held that day ----------
print("\n== A2. MAGNA53 live fills: fill-day low strictly below orb_low while above the signed stop (a stop at orb_low sells that day, the signed stop holds)")
n = k = 0; names = []
for t in mg:
    e, ol, hs = fl(t["entry_price"]), fl(t["orb_low"]), fl(t["hard_stop"])
    fday = et_day(t["filled_at"]); d0 = [x for x in bars.get(t["ticker"], []) if x[0] == fday]
    if not d0: continue
    n += 1
    if d0[0][2] < ol - 0.005 and d0[0][2] > hs:
        k += 1; names.append((t["ticker"], str(fday), sd.get(t["id"], {}).get("realized_r")))
print(f"  {k} of {n}: {names}")
print("  (daily bars: a low under orb_low BEFORE the fill minute cannot be told apart; fills were 09:31-09:36 on all but one, see review.md 'fill minutes')")

# ---------- per-trade forensic fields the runner does not print for the breakout lane ----------
print("\n== F. window trades: fill vs level, stop sale vs stop, minutes held when same-day")
fsc = {}
for r in aud:
    if r["event_type"] == "breakout_v1_fill_stop_checked":
        j = json.loads(r["detail"]); fsc[str(j.get("trade_id") or j.get("id") or j.get("ticker"))+"|"+str(j.get("day") or r["created_at"][:10])] = (r["summary"][:230])
for t in sorted(trades, key=lambda t: t["filled_at"] or ""):
    if t["status"] != "closed" or not t["closed_at"] or et_day(t["closed_at"]) < date(2026, 11, 22): continue
    e, oh, hs = fl(t["entry_price"]), fl(t["orb_high"]), fl(t["hard_stop"]); risk = e - hs
    ex = json.loads(t["exits"]); last = ex[-1]
    f_ = datetime.fromisoformat(t["filled_at"].replace("+00", "+00:00")); c_ = datetime.fromisoformat(t["closed_at"].replace("+00", "+00:00"))
    sp = fl(t["stop_price"])
    thru = (sp - last["price"]) / risk if last["reason"] == "stop_hit" else None
    print(f"  {t['id']:>5} {t['ticker']:<5} {t['signal_type'][:8]} fill {e:.2f} vs level/trigger {oh:.2f} = {100*(e-oh)/oh:+.2f}% = {(e-oh)/risk:+.2f}R | stop in force {sp:.2f} sale {last['price']:.2f} -> {('%+.2fR through' % thru) if thru is not None else last['reason']} | "
          f"held {'%d min' % ((c_-f_).total_seconds()/60) if et_day(t['filled_at'])==et_day(t['closed_at']) else str((et_day(t['closed_at'])-et_day(t['filled_at'])).days)+' cal days'} | exit clock ET {c_.astimezone(ET).strftime('%m-%d %H:%M')}")
print("fill-stop decisions in window (summaries):")
for r in aud:
    if r["event_type"] == "breakout_v1_fill_stop_checked" and r["created_at"][:10] >= "2026-11-20":
        print("   ", r["created_at"][:16], r["summary"][:260])

# ---------- C2. narrow breaks vs original-only breaks: the names ARE in the entry_day rows; a daily-bar stand-in ----------
print("\n== C2. narrow vs original-only breakers, same sessions (names from entry_day.narrow_list; NO break price or stop is recorded there)")
print("stand-in: buy at the list level (the lower bound of the real buy price), a stop half a daily range (0.5 x ADR20) under it, walked on DAILY bars from the session after the break; +1 ADR = +2R at that stop")
lst = {(r["scan_date"], r["ticker"]): (fl(r["level"]), fl(r["adr20"])) for r in csv.DictReader(open(D / "breakout_list.csv"))}
scan_dates = sorted({k[0] for k in lst})
def prev_scan(dday):
    p = [s for s in scan_dates if s < dday]
    return p[-1] if p else None
def cwalk(tk, dday, horizon):
    ps = prev_scan(dday); row = lst.get((ps, tk)) if ps else None
    if not row or not row[0] or not row[1]: return None
    level, adr = row; adr_px = level * adr; day = date.fromisoformat(dday)
    b = bars.get(tk, []); d0 = [x for x in b if x[0] == day]; fwd = [x for x in b if x[0] > day][:horizon]
    if not d0 or len(fwd) < horizon: return None
    stop = level - 0.5 * adr_px; mx = level; hit = stopped = False
    for x in fwd:
        if x[2] <= stop: stopped = True; break
        mx = max(mx, x[1])
        if x[1] >= level + adr_px: hit = True; break
    return dict(d0close=(d0[0][3] - level) / adr_px, best=(mx - level) / adr_px, hit=hit, stopped=stopped,
                best_any=(max(x[1] for x in fwd) - level) / adr_px)
for horizon in (10, 5):
    arms = {"narrow": [], "original-only": []}; unread = Counter(); days_used = set()
    for r in aud:
        if r["event_type"] != "breakout_v1_entry_day": continue
        j = json.loads(r["detail"]); nl = j.get("narrow_list")
        if not nl or j["date"] < "2026-11-30": continue
        for arm, key in (("narrow", "narrow_breaks"), ("original-only", "original_only_breaks")):
            for tk in nl.get(key, []):
                w_ = cwalk(tk, j["date"], horizon)
                if w_ is None: unread[arm] += 1
                else: arms[arm].append(w_); days_used.add(j["date"])
    print(f"horizon {horizon} sessions; break days with all bars in: {min(days_used)} .. {max(days_used)} ({len(days_used)} days); not readable (immature / no list row / no bar): {dict(unread)}")
    for arm, xs in arms.items():
        n = len(xs)
        print(f"  {arm}: name-days {n} | closed the break day above the level {sum(1 for x in xs if x['d0close']>0)} ({sum(1 for x in xs if x['d0close']>0)/n:.0%}) | "
              f"+1 ADR before the half-ADR stop {sum(x['hit'] for x in xs)} ({sum(x['hit'] for x in xs)/n:.0%}) | stopped first {sum(x['stopped'] for x in xs)} ({sum(x['stopped'] for x in xs)/n:.0%}) | "
              f"median best high {med([x['best_any'] for x in xs]):+.2f} ADR | best high >= +2 ADR {sum(1 for x in xs if x['best_any']>=2)} ({sum(1 for x in xs if x['best_any']>=2)/n:.0%}) | >= +4 ADR {sum(1 for x in xs if x['best_any']>=4)} ({sum(1 for x in xs if x['best_any']>=4)/n:.1%})")

# ---------- F2. window breakout trades: fill vs the PRIOR NIGHT's list level (the runner's own reference) ----------
print("\n== F2. window breakout trades: fill vs the prior night's list level (breakout_list.csv), and vs max(list level, row orb_high)")
allv = []
for t in sorted(trades, key=lambda t: t["filled_at"] or ""):
    if t["signal_type"] != "breakout_v1" or not t["filled_at"]: continue
    fday = et_day(t["filled_at"]); ps = prev_scan(str(fday)); row = lst.get((ps, t["ticker"])) if ps else None
    e, oh, hs = fl(t["entry_price"]), fl(t["orb_high"]), fl(t["hard_stop"])
    if not row or not row[0]:
        print(f"  {t['id']:>5} {t['ticker']:<5} no list row for {ps}"); continue
    lv = row[0]; trig = max(lv, oh); pct = (e / lv - 1) * 100; allv.append((pct, t["ticker"], str(fday)))
    inw = t["status"] == "closed" and et_day(t["closed_at"]) >= date(2026, 11, 22)
    if inw:
        print(f"  {t['id']:>5} {t['ticker']:<5} {fday} fill {e:.2f} | list level {lv:.2f} ({pct:+.2f}%, {(e-lv)/(e-hs):+.2f}R) | row orb_high {oh:.2f} | vs max(level, orb_high) {(e/trig-1)*100:+.2f}% = {(e-trig)/(e-hs):+.2f}R")
print("all breakout fills, fill vs list level: n", len(allv), "median %+.2f%%" % med([a[0] for a in allv]), "max", max(allv))

# ---------- P. the page's own sums (so every page number has a line here) ----------
print("\n== P. page sums, window trades (closed 11-22..12-20)")
win = [t for t in trades if t["status"] == "closed" and t["closed_at"] and et_day(t["closed_at"]) >= date(2026, 11, 22)]
print("window trades", len(win), "| regime at alert", dict(Counter(t["regime"] for t in win)))
for name, sel in (("MAGNA53 live", lambda t: t["signal_type"] == "magna53"),
                  ("breakout v1.4 (fill before 11-30)", lambda t: t["signal_type"] == "breakout_v1" and et_day(t["filled_at"]) < NARROW_FIRST),
                  ("breakout v1.5-narrow (fill from 11-30)", lambda t: t["signal_type"] == "breakout_v1" and et_day(t["filled_at"]) >= NARROW_FIRST)):
    xs = [t for t in win if sel(t)]
    rs = [fl(sd[t["id"]]["realized_r"]) for t in xs]
    print(f"  {name}: n {len(xs)} | sum R {sum(rs):+.2f} | sum $ {sum(fl(t['total_pnl']) for t in xs):+.2f} | shares {sorted(int(fl(t['entry_shares'])) for t in xs)[:3]}..{max(int(fl(t['entry_shares'])) for t in xs)} | "
          f"kept >= +4R {sum(1 for r in rs if r >= 4)} | <= -1.5R {[t['ticker'] for t, r in zip(xs, rs) if r <= -1.5]} | kept >= +1R {[t['ticker'] for t, r in zip(xs, rs) if r >= 1]}")
bw = [t for t in win if t["signal_type"] == "breakout_v1"]
pk = [(t["ticker"], fl(sd[t["id"]]["peak_r"]), fl(sd[t["id"]]["realized_r"])) for t in bw if fl(sd[t["id"]]["peak_r"]) >= 2]
print("  breakout window trades that peaked >= +2R:", pk, "| sum kept %+.2f" % sum(p[2] for p in pk))
tight = [(t["ticker"], fl(sd[t["id"]]["stop_per_adr"]), et_day(t["filled_at"]) == et_day(t["closed_at"])) for t in bw if fl(sd[t["id"]]["stop_per_adr"]) < 0.30]
print("  breakout window trades with a stop under 0.30 ADR (ticker, stop/ADR, out the same day):", tight)
print("  narrow breaks + original-only breaks 11-30..12-18:", tn, "+", to, "=", tn + to)
