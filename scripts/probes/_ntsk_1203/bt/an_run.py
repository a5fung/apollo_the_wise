"""NTSK 12-03 study: softer revenue-axis (a1) variants for fast growers whose growth is easing.

READ-ONLY, $0, offline. Reads the 2026-11-19 prod capture in scripts/probes/_b6_backtest_1119/
(nothing is written there). Output: stdout (-> an_results.txt) + an_rows.tsv in this folder.
    python scripts/probes/_ntsk_1203/bt/an_run.py > scripts/probes/_ntsk_1203/bt/an_results.txt
Scores are shown on today's 0-100 scale (shown = 1.25 x internal, bar 50). Stored rows from the
capture are on the 08-22 scale (1.25 x internal + 15, bar 65): shown = stored - 15.
"""
from __future__ import annotations

import gzip
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
SRC = REPO / "scripts/probes/_b6_backtest_1119"
sys.path.insert(0, str(REPO))

from agents.market_intelligence.ep_detector import _grade_floor_filters, _score_ep  # noqa: E402
from agents.market_intelligence.ep_rubric import SCORE_WEIGHTS, resolve_conviction_floor  # noqa: E402

PTS = SCORE_WEIGHTS["catalyst"]["points"]
FLOOR_RULES = SCORE_WEIGHTS["conviction_floor"]["rules"]
assert SCORE_WEIGHTS["output_scale"]["mult"] == 1.25 and SCORE_WEIGHTS["output_scale"]["offset"] == 0
POST = "2026-08-22"
LAST_BAR = date(2026, 11, 18)
FLOOR = 22.0
AXIS_MAX = {"a1": 5, "a2": 5, "a3": 5, "a4": 5, "a5": 5, "a6": 4}
AXIS_W = {"a1": 2, "a2": 1, "a3": 1, "a4": 1, "a5": 2, "a6": 1}
LABELLED = {("BFLY", "2026-06-18"), ("ABNB", "2026-08-07"), ("PLTR", "2026-08-04"),
            ("TEAM", "2026-08-07"), ("HTFL", "2026-08-14"), ("MRNA", "2026-08-19"),
            ("CHPT", "2026-09-03"), ("PENG", "2026-10-07"), ("ONT", "2026-11-05")}


def P(*a):
    print(*a)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def read_sections(path):
    sections, cur = {}, None
    for line in path.read_text().splitlines():
        if line.startswith("=== "):
            cur = line.strip("= ").strip()
            sections[cur] = []
        elif cur is not None:
            sections[cur].append(line)
    out = {}
    for name, lines in sections.items():
        lines = [l for l in lines if l and not (l.startswith("(") and l.endswith("rows)"))]
        if not lines:
            out[name] = []
            continue
        hdr = lines[0].split("|")
        out[name] = [dict(zip(hdr, p)) for l in lines[1:] if len(p := l.split("|")) == len(hdr)]
    return out


s1 = read_sections(SRC / "pull_1.out")
s2 = read_sections(SRC / "pull_2_scanlog.out")
s3 = read_sections(SRC / "pull_3_alerts_trades.out")
daily = defaultdict(dict)
with gzip.open(SRC / "pull_4_daily.out.gz", "rt") as fh:
    for line in fh:
        p = line.rstrip("\n").split("|")
        if len(p) != 7 or p[0] == "ticker":
            continue
        try:
            d = date.fromisoformat(p[1])
        except ValueError:
            continue
        daily[p[0]][d] = {"o": _f(p[2]), "h": _f(p[3]), "l": _f(p[4]), "c": _f(p[5])}

regime = {r["regime_date"]: r for r in s1["REGIME"]}
ticks = defaultdict(list)
for r in s2["SCANLOG"]:
    ticks[(r["ticker"], r["scan_date"])].append(r)
for v in ticks.values():
    v.sort(key=lambda r: (r["scan_et"], int(r["id"])))
tier = {(r["ticker"], r["scan_date"]): r for r in s2["TIERSHADOW"]}
pop = {(r["ticker"], r["alert_date"]): r for r in s1["POP"]}
alerts = defaultdict(list)
for a in s3["ALERTS"]:
    alerts[(a["ticker"], a["alert_date"])].append(a)

dg_all = defaultdict(list)
for r in sorted(s1["DOWNGRADES"], key=lambda r: r["created_et"]):
    if r["reason"].startswith("rubric_composite_"):
        dg_all[(r["ticker"], r["alert_date"])].append(r)
dg_first = {k: v[0] for k, v in dg_all.items()}
other_dg = {(r["ticker"], r["alert_date"]) for r in s1["DOWNGRADES"]
            if not r["reason"].startswith("rubric_composite_")}


def era(d):
    return "post" if d >= POST else "pre"


# ── composite re-scorer ──────────────────────────────────────────────────────────────
def composite(ax):
    av = [k for k in AXIS_MAX if ax.get(k) is not None]
    if not av:
        return None
    return sum(ax[k] * AXIS_W[k] for k in av) * 39 / sum(AXIS_MAX[k] * AXIS_W[k] for k in av)


def a1_possible(a1, yoy):
    """Is the stored a1 reachable from the stored yoy (percent) under catalyst_rubric.py:78-103?"""
    if a1 is None:
        return yoy is None
    if yoy is None:
        return False
    y = yoy / 100
    opts = set()
    if y <= 0:
        return a1 == 0
    opts.add(4 if y >= .5 else 3 if y >= .25 else 2 if y >= .15 else 1)        # accel unknown
    if y >= .5:
        opts.add(5)
    if y >= .25:
        opts.add(4)
    if y >= .15:
        opts.add(3)
    if y >= .10:
        opts.add(2)
    if y < .15:
        opts.add(1)   # 10-15% with accel >= 0, or < 10%
    return a1 in opts


def variant_a1(a1, yoy, v, cut=25.0):
    """New a1 under variant v. yoy in percent. a1 == 2 with yoy >= 25 can ONLY be 'decelerating'
    (accel unknown would have scored 3+), so V1/V3 are exact at yoy >= 25."""
    if a1 is None or yoy is None:
        return a1
    if v == "V0":
        return a1
    if v == "V1":                       # yoy >= cut and decelerating -> 3
        return 3 if (a1 == 2 and yoy >= cut) else a1
    if v == "V2":                       # yoy >= 25 -> at least 3; yoy >= 50 -> at least 4
        if yoy >= 50:
            return max(a1, 4)
        if yoy >= 25:
            return max(a1, 3)
        return a1
    if v == "V3":                       # decelerating scored as accel-unknown, yoy >= 15
        if a1 == 2 and yoy >= 50:
            return 4
        if a1 == 2 and yoy >= 25:
            return 3
        return a1                       # 15-25%: accel-unknown is 2 as well -> no change
    if v == "V4":                       # own: a1 not reachable from the stored growth (a1=1 at yoy>=15) -> accel-unknown score
        if a1 == 1 and yoy >= 15:
            return 4 if yoy >= 50 else 3 if yoy >= 25 else 2
        return a1
    raise ValueError(v)


# ── EP score reconstruction (port of _b6_backtest_1119/run_backtest.py::reconstruct) ──
def regime_mult(d):
    keys = sorted(k for k in regime if k < d)
    return 1.2 if keys and regime[keys[-1]]["regime"] == "Bull" else 1.0


def shown(internal_times_m):            # today's scale
    return round(1.25 * round(internal_times_m, 1), 1)


def worked_back(row):
    bd = json.loads(row["score_breakdown"])
    raw = sum(v for k, v in bd.items() if k != "conviction_floor")
    eff = raw + (bd.get("conviction_floor") or 0)
    stored = _f(row["ep_score"])
    best = None
    for m in (1.0, 1.2):
        got = round(1.25 * round(eff * m, 1) + 15, 1)
        if best is None or abs(got - stored) < abs(best[1] - stored):
            best = (m, got)
    return bd, raw, best[0], abs(best[1] - stored) <= 0.1


def cf_score(row, fq, today_rules):
    """Would-be shown score (0-100 scale) of a scored routine tick with grade fq restored.
    today_rules=True also zeroes the low-float bonus (pays 0 since 2026-11-22, 5c85c20f)."""
    gap = _f(row["gap_pct"]) or 0.0
    if row["score_breakdown"]:
        bd, raw, m, ok = worked_back(row)
        cf = raw - (bd.get("catalyst") or 0) + PTS.get(fq, 0)
        if today_rules:
            cf -= (bd.get("float") or 0)
        fl = resolve_conviction_floor(gap, fq, FLOOR_RULES)
        if fl is not None:
            cf = max(cf, fl)
        return shown(cf * m), "exact"
    m = regime_mult(row["scan_date"])
    raw_m = (_f(row["ep_score"]) - 15) / 1.25
    cf = raw_m / m + PTS.get(fq, 0)
    fl = resolve_conviction_floor(gap, fq, FLOOR_RULES)
    if fl is not None:
        cf = max(cf, fl)
    return shown(cf * m), "additive_no_breakdown"   # float bonus not separable on these ticks


def day_static(tk):
    for r in tk:
        if r["score_breakdown"]:
            bd = json.loads(r["score_breakdown"])
            return bd.get("theme_bonus", 0) > 0, worked_back(r)[2]
    return None, None


def tick_time(row):
    return datetime.strptime(row["scan_et"], "%Y-%m-%d %H:%M:%S")


def reconstruct(key, restore, from_et, today_rules=True):
    """First tick at or over the bar with the grade restored from the downgrade event on.
    Returns (first_high_time|None, method, cf_max_shown, why Counter)."""
    tk = ticks.get(key, [])
    why = Counter()
    cf_max = None
    ev_t = datetime.strptime(from_et, "%Y-%m-%d %H:%M:%S")
    prior = [i for i, r in enumerate(tk) if tick_time(r) <= ev_t]
    i0 = prior[-1] if prior else 0
    for i, r in enumerate(tk):
        bar = (_f(r["ep_bar"]) or 65.0) - 15
        stage = r["reject_stage"]
        sc = _f(r["ep_score"])
        sc = sc - 15 if sc is not None else None
        affected = i >= i0
        if not affected or (r["catalyst_quality"] and r["catalyst_quality"] != "routine"):
            if sc is not None and sc >= bar:
                return tick_time(r), "factual", max(cf_max or -1e9, sc), why
            why[stage or "scored_below_bar"] += 1
            continue
        if sc is not None and r["catalyst_quality"] == "routine":
            cf, how = cf_score(r, restore, today_rules)
            cf_max = max(cf_max or -1e9, cf)
            if cf >= bar:
                return tick_time(r), how, cf_max, why
            why["cf_below_bar"] += 1
            continue
        if stage == "post_grade_filter" and (r["filter_reason"].startswith("routine catalyst")
                                             or r["filter_reason"].startswith("pre-mkt volume")):
            skip = _grade_floor_filters(r["ticker"], restore, _f(r["gap_pct"]) or 0.0,
                                        int(_f(r["today_volume"]) or 0), _f(r["pm_rvol"]),
                                        lattice_acting=True)
            if skip is not None:
                why["post_grade_filter_still_fails"] += 1
                continue
            th, m = day_static(tk)
            if m is None:
                m = regime_mult(r["scan_date"])
            adv, pc = _f(r["adv"]), _f(r["prev_close"])
            outs = []
            for the in ([th] if th is not None else [False, True]):
                s, _ = _score_ep(
                    gap_pct=_f(r["gap_pct"]) or 0.0, rel_volume=_f(r["rel_volume"]) or 0.0,
                    catalyst_quality=restore, profile={"floatShares": 10**12}, regime_multiplier=m,
                    vol_percentile=_f(r["vol_percentile"]) if _f(r["vol_percentile"]) is not None else 50.0,
                    projected_vol_multiple=_f(r["projected_vol_multiple"]), in_active_theme=the,
                    adv_dollar=(adv * pc) if adv and pc else None, weights=SCORE_WEIGHTS)
                outs.append(s)
            cf_max = max(cf_max or -1e9, max(outs))
            if min(outs) >= bar:
                return tick_time(r), "rescored_unscored_tick", cf_max, why
            why["band_straddles_bar" if max(outs) >= bar else "cf_below_bar"] += 1
            continue
        why[stage or "other"] += 1
    return None, None, cf_max, why


# ── outcomes ─────────────────────────────────────────────────────────────────────────
def outcome(tkr, ds):
    """day-0 open->close; max high over 20 sessions (day 0..19) vs the day-0 open.
    mx20 is None when fewer than 20 sessions exist before the capture ended (censored)."""
    bars = daily.get(tkr, {})
    d0 = date.fromisoformat(ds)
    days = sorted(d for d in bars if d >= d0)
    if not days or days[0] != d0 or not bars[d0]["o"]:
        return None
    o = bars[d0]["o"]
    win = days[:20]
    mx = max(bars[d]["h"] for d in win) / o - 1
    w10 = days[:10]
    return {"oc": bars[d0]["c"] / o - 1, "mx": mx, "n": len(win), "mx20": mx if len(win) == 20 else None,
            "mx10": (max(bars[d]["h"] for d in w10) / o - 1) if len(w10) == 10 else None}


def tail(keys, label, w=34):
    oc = [O[k]["oc"] for k in keys if O.get(k)]
    m20 = [O[k]["mx20"] for k in keys if O.get(k) and O[k]["mx20"] is not None]
    cens = sum(1 for k in keys if O.get(k) and O[k]["mx20"] is None)
    nob = sum(1 for k in keys if not O.get(k))

    def sh(xs, t):
        return f"{sum(1 for x in xs if x >= t)}/{len(xs)} ({sum(1 for x in xs if x >= t) / len(xs) * 100:.0f}%)" if xs else "0/0"
    med = sorted(oc)[len(oc) // 2] * 100 if oc else float("nan")
    m10 = [O[k]["mx10"] for k in keys if O.get(k) and O[k]["mx10"] is not None]
    flag = " ANECDOTAL(N<10)" if len(m20) < 10 else ""
    P(f"  {label:{w}} names {len(keys):3} | 20-session high: +20% {sh(m20, .20):14} +50% {sh(m20, .50):12} | 10-session high: +10% {sh(m10, .10):13} +20% {sh(m10, .20):13} "
      f"| day-0 open->close: >=+5% {sh(oc, .05):13} >=+10% {sh(oc, .10):12} neg {sh([-x for x in oc], 1e-9):13} med {med:+.1f}% "
      f"| too recent {cens}, no bar {nob}{flag}")


# ════════════════════════════════════════════════════════════════════════════════════
P("NTSK a1-variant study | capture 2026-11-19 (last daily bar 2026-11-18) | run", datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z"))
P("\n== POPULATION ==")
D = {e: sorted(k for k in dg_first if era(k[1]) == e) for e in ("pre", "post")}
PASS = {e: sorted(k for k in pop if era(k[1]) == e and k not in dg_first and k not in other_dg) for e in ("pre", "post")}
for e in ("pre", "post"):
    ds = [k[1] for k in D[e]]
    P(f"  {e}: composite-downgraded names {len(D[e])} ({min(ds)}..{max(ds)}), never-downgraded (PASS) {len(PASS[e])}; "
      f"from_quality {dict(Counter(dg_first[k]['from_quality'] for k in D[e]))}")
P(f"  tier-shadow (sector_confirm) rows: {len(tier)}, {min(k[1] for k in tier)}..{max(k[1] for k in tier)}")

P("\n== FIDELITY (before any outcome) ==")
rows = {}
bad_c = bad_a1 = 0
axes_change = 0
misfits = []
for k, evs in dg_all.items():
    e0 = evs[0]
    ax = json.loads(e0["axes_scored"]) if e0["axes_scored"] else {}
    yoy = _f(e0["q_revenue_yoy_pct"])
    c = composite(ax)
    st = _f(e0["composite_scaled"])
    if c is None or st is None or abs(c - st) > 0.011:
        bad_c += 1
    if not a1_possible(ax.get("a1"), yoy):
        bad_a1 += 1
        misfits.append((k, ax.get("a1"), yoy))
    if len({e["axes_scored"] for e in evs}) > 1:
        axes_change += 1
    rows[k] = {"ax": ax, "yoy": yoy, "comp": st, "fq": e0["from_quality"], "ev_et": e0["created_et"],
               "gap": _f(e0["gap_pct"]), "n_ev": len(evs)}
P(f"  composite recomputed from the stored axes matches the stored composite on {len(rows) - bad_c} of {len(rows)} names")
P(f"  stored a1 reachable from the stored revenue growth: {len(rows) - bad_a1} of {len(rows)}; misfits {misfits[:12]}")
P(f"  names whose axes differ between the day's events: {axes_change} of {len(rows)} (first event used)")
tot = ok = 0
for r in s2["SCANLOG"]:
    if r["score_breakdown"] and r["ep_score"]:
        tot += 1
        ok += worked_back(r)[3]
P(f"  stored score rebuilt from stored parts: {ok} of {tot} scored ticks")
n_high_1119 = 0
for k in D["post"]:
    fh, how, cfm, why = reconstruct(k, rows[k]["fq"], rows[k]["ev_et"], today_rules=False)
    n_high_1119 += fh is not None
P(f"  prior-study gate (rules as of 11-19, float bonus kept): post downgraded {len(D['post'])} -> would-be HIGH {n_high_1119} (prior study: 176 -> 64)")

O = {k: outcome(*k) for k in set(rows) | set(pop)}
CF = {}
for k in D["post"]:
    fh, how, cfm, why = reconstruct(k, rows[k]["fq"], rows[k]["ev_et"], today_rules=True)
    CF[k] = {"high": fh is not None, "cf_max": cfm, "how": how,
             "why": (why.most_common(1)[0][0] if why else "")}
P(f"  today's rules (float bonus 0): post downgraded {len(D['post'])} -> would-be HIGH {sum(v['high'] for v in CF.values())}")

P("\n== LABELLED EPs (operator list, 9 names) vs this population ==")
for k in sorted(LABELLED, key=lambda x: x[1]):
    where = ("composite-downgraded" if k in dg_first else "other downgrade reason" if k in other_dg
             else "scored, passed" if k in pop else "not in the scored earnings population")
    extra = f" axes {rows[k]['ax']} yoy {rows[k]['yoy']} composite {rows[k]['comp']}" if k in rows else ""
    P(f"  {k[0]:5} {k[1]} [{era(k[1])}]: {where}{extra}")

P("\n== MISFIT ROWS (a1=1 at growth >= 15%; scorer returns 1 when the acceleration input is NaN) ==")
for k, a, y in misfits:
    r = rows[k]; ax = dict(r["ax"]); ax["a1"] = variant_a1(a, y, "V4"); o = outcome(*k)
    P(f"  {k[0]:5} {k[1]} yoy {y} axes {r['ax']} composite {r['comp']} -> a1 {ax['a1']} composite {composite(ax):.1f}"
      f" | d0 o->c {(o['oc']*100 if o else float('nan')):+.1f}% high over {o['n'] if o else 0} sessions {(o['mx']*100 if o else float('nan')):+.1f}%")
P("\n== THE AFFECTED CELL: where is a1 by revenue growth among downgraded names ==")
for e in ("pre", "post"):
    c = Counter()
    for k in D[e]:
        y, a = rows[k]["yoy"], rows[k]["ax"].get("a1")
        b = "none" if y is None else "<10" if y < 10 else "10-15" if y < 15 else "15-25" if y < 25 else "25-50" if y < 50 else ">=50"
        c[(b, a)] += 1
    P(f"  {e}: " + "  ".join(f"yoy {b} a1={a}: {n}" for (b, a), n in sorted(c.items(), key=lambda x: (str(x[0][0]), str(x[0][1])))))

VARS = [("V0", None), ("V1", 25.0), ("V3", None), ("V2", None), ("V4", None)]


def flips(v, e, cut=25.0):
    out = []
    for k in D[e]:
        r = rows[k]
        ax = dict(r["ax"])
        ax["a1"] = variant_a1(ax.get("a1"), r["yoy"], v, cut)
        c = composite(ax)
        if c is not None and r["comp"] is not None and r["comp"] < FLOOR <= c + 1e-9:
            out.append(k)
    return out


P("\n== VARIANTS ==")
FL = {}
for e in ("post", "pre"):
    P(f"\n-- era {e} ({'PRIMARY: 2026-08-22..11-18, scores comparable' if e == 'post' else 'SECONDARY: 2026-05-19..08-21, old score ladder, outcomes only'}) --")
    for v, cut in VARS:
        f = flips(v, e)
        FL[(v, e)] = f
        touched = sum(1 for k in D[e] if variant_a1(rows[k]["ax"].get("a1"), rows[k]["yoy"], v) != rows[k]["ax"].get("a1"))
        lab = [k for k in f if k in LABELLED]
        line = f"  {v}: a1 re-scored on {touched} names; flip routine->restored grade {len(f)}; labelled EPs gained {len(lab)}; flipped and NOT labelled {len(f) - len(lab)}"
        if e == "post":
            hi = [k for k in f if CF[k]["high"]]
            line += f"; of the flips, would-be score at/over 50: {len(hi)}"
        P(line)
    P("  set differences: V3 minus V1 " + str(sorted(set(FL[("V3", e)]) - set(FL[("V1", e)])))
      + " | V2 minus V3 " + str(sorted(set(FL[("V2", e)]) - set(FL[("V3", e)]))))

P("\n== FLIPPED ROWS (union over variants) ==")
P("  era  ticker date        from  yoy%  axes(a1..a6)        comp  V1    V3    V2    in   would-be/bar50   why-not            gap%   d0 o->c  20s-high  sector_confirm")
out_rows = []
for e in ("post", "pre"):
    for k in sorted(set(FL[("V2", e)]) | set(FL[("V3", e)]) | set(FL[("V1", e)]), key=lambda x: x[1]):
        r = rows[k]
        cs = {}
        for v in ("V1", "V3", "V2"):
            ax = dict(r["ax"])
            ax["a1"] = variant_a1(ax.get("a1"), r["yoy"], v)
            cs[v] = composite(ax)
        o = O.get(k)
        cf = CF.get(k)
        inv = "".join(v[1] for v in ("V1", "V3", "V2") if k in FL[(v, e)])
        sc = tier.get(k, {}).get("sector_confirm", "-")
        P(f"  {e:4} {k[0]:6} {k[1]}  {r['fq'][:6]:6}{r['yoy']:5.0f}  {' '.join(str(r['ax'].get(a)) for a in AXIS_MAX):18} {r['comp']:5.1f} "
          f"{cs['V1']:5.1f} {cs['V3']:5.1f} {cs['V2']:5.1f} {inv:4} "
          f"{(str(cf['cf_max']) if cf and cf['cf_max'] is not None else 'n/a'):>6} {('HIGH' if cf and cf['high'] else 'no' if cf else 'n/a'):5} "
          f"{(cf['why'] if cf and not cf['high'] else ''):22} {r['gap'] if r['gap'] is not None else float('nan'):5.1f} "
          f"{(o['oc'] * 100 if o else float('nan')):+7.1f}% {(o['mx'] * 100 if o else float('nan')):+7.1f}%{'' if (o and o['mx20'] is not None) else '*'}  {sc}")
        out_rows.append("\t".join(map(str, [e, k[0], k[1], r["fq"], r["yoy"], json.dumps(r["ax"]), r["comp"], cs["V1"], cs["V3"], cs["V2"], inv,
                                            cf["cf_max"] if cf else "", cf["high"] if cf else "", o["oc"] if o else "", o["mx"] if o else "",
                                            o["n"] if o else "", sc, k in LABELLED])))
(HERE / "an_rows.tsv").write_text("era\tticker\talert_date\tfrom_quality\tyoy_pct\taxes\tcomposite\tV1\tV3\tV2\tin_variants\twould_be_score\twould_be_high\td0_open_close\tmax_high_vs_open\tsessions\tsector_confirm\tlabelled\n" + "\n".join(out_rows) + "\n")
P("  (* = fewer than 20 sessions before the capture ended; shown high is over the sessions available)")

P("\n== OUTCOME TAIL (20-session max high and day-0 open->close, both vs the day-0 open) ==")
for e in ("post", "pre"):
    P(f"-- era {e} --")
    for v in ("V1", "V3", "V2", "V4"):
        tail(FL[(v, e)], f"{v} flipped")
        if e == "post":
            tail([k for k in FL[(v, e)] if CF[k]["high"]], f"{v} flipped AND would alert")
    f2 = set(FL[("V2", e)])
    tail([k for k in D[e] if k not in f2], "kept routine (not flipped by V2)")
    fast_dec = [k for k in D[e] if rows[k]["ax"].get("a1") == 2 and (rows[k]["yoy"] or 0) >= 25]
    tail(fast_dec, "all fast+easing (a1=2, yoy>=25)")
    tail([k for k in fast_dec if k not in f2], "fast+easing, still under 22")
    tail(PASS[e], "already strong (never downgraded)")
    tail([k for k in PASS[e] if any(a["score_tier"] == "HIGH" for a in alerts.get(k, []))], "already strong AND alerted HIGH")
P("-- both eras pooled (outcomes only; scores are NOT pooled) --")
for v in ("V1", "V3", "V2"):
    tail(FL[(v, "post")] + FL[(v, "pre")], f"{v} flipped")
tail([k for e in ("pre", "post") for k in D[e] if k not in set(FL[("V2", e)])], "kept routine")
tail(PASS["pre"] + PASS["post"], "already strong")

P("\n== PLATEAU: sweep the growth cut of V1 (decelerating at or above the cut scores 3) ==")
P("  cuts under 25 are an UPPER BOUND: a1=2 at 15-25% may also be 'acceleration unknown'")
for cut in (15, 20, 25, 30, 35, 40, 50):
    for e in ("post", "pre"):
        f = flips("V1", e, float(cut))
        m20 = [O[k]["mx20"] for k in f if O.get(k) and O[k]["mx20"] is not None]
        hi = sum(1 for k in f if e == "post" and CF[k]["high"])
        P(f"  cut {cut:2}% {e:4}: flips {len(f):2}" + (f", would alert {hi:2}" if e == "post" else "              ")
          + f" | +20% {sum(1 for x in m20 if x >= .2)}/{len(m20)}  +50% {sum(1 for x in m20 if x >= .5)}/{len(m20)}")
P("  floor sweep with a1 unchanged (how many downgraded names sit just under the floor):")
for fl in (22, 21, 20, 19, 18):
    P(f"   floor {fl}: post names at/over it {sum(1 for k in D['post'] if rows[k]['comp'] is not None and rows[k]['comp'] >= fl)}, "
      f"pre {sum(1 for k in D['pre'] if rows[k]['comp'] is not None and rows[k]['comp'] >= fl)}")

P("\n== SECTOR CONFIRMATION (post era, names with a tier-shadow row; from 2026-08-26) ==")
Dt = [k for k in D["post"] if k in tier]
P(f"  downgraded names with a sector row: {len(Dt)} of {len(D['post'])}; sector_confirm true on {sum(1 for k in Dt if tier[k]['sector_confirm'] == 't')}")
for sc in ("t", "f"):
    tail([k for k in Dt if tier[k]["sector_confirm"] == sc], f"downgraded, sector_confirm={sc}")
for sc in ("t", "f"):
    for fd in (True, False):
        ks = [k for k in Dt if tier[k]["sector_confirm"] == sc
              and ((rows[k]["ax"].get("a1") == 2 and (rows[k]["yoy"] or 0) >= 25) == fd)]
        tail(ks, f"sector={sc}, fast+easing={'yes' if fd else 'no'}")
ran = [k for k in Dt if O.get(k) and O[k]["mx20"] is not None and O[k]["mx20"] >= .20]
base = [k for k in Dt if O.get(k) and O[k]["mx20"] is not None]
P(f"  of downgraded names that reached +20%: sector_confirm true on {sum(1 for k in ran if tier[k]['sector_confirm'] == 't')} of {len(ran)}; "
  f"base rate among all measurable downgraded {sum(1 for k in base if tier[k]['sector_confirm'] == 't')} of {len(base)}")
ran5 = [k for k in base if O[k]["mx20"] >= .50]
P(f"  of downgraded names that reached +50%: sector_confirm true on {sum(1 for k in ran5 if tier[k]['sector_confirm'] == 't')} of {len(ran5)}: "
  + ", ".join(f"{k[0]} {k[1]} sc={tier[k]['sector_confirm']} a1={rows[k]['ax'].get('a1')} yoy={rows[k]['yoy']}" for k in ran5))
Pt = [k for k in PASS["post"] if k in tier]
for sc in ("t", "f"):
    tail([k for k in Pt if tier[k]["sector_confirm"] == sc], f"already strong, sector_confirm={sc}")
dd = Counter(k[1] for k in Dt if tier[k]["sector_confirm"] == "t")
P(f"  sector_confirm=true downgraded names sit on {len(dd)} dates; top dates {dd.most_common(5)}")

P("\n== NTSK 2026-12-03 (arithmetic only; not in the capture; not a labelled EP) ==")
ax = {"a1": 2, "a2": 4, "a3": 2, "a4": 3, "a5": 3, "a6": 1}
for v in ("V0", "V1", "V3", "V2"):
    a = dict(ax)
    a["a1"] = variant_a1(2, 27.0, v)
    P(f"  {v}: a1 {a['a1']} composite {composite(a):.1f} -> {'passes (>= 22)' if composite(a) >= FLOOR else 'downgraded'}")
