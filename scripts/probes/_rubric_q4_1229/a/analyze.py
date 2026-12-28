#!/usr/bin/env python3
"""Quarterly news-grade review, analyst A. Follows docs/analysis/catalyst_rubric_quarterly_prereg_2026-12-28.md.
Offline, stdlib only. Reads ../pull.out and (check 2 only) ../../_333_step0_1229/outcomes.tsv.

    python3 analyze.py               stage 1: composition and coverage. From CLOSES it uses dates, the graded
                                     day's close and the bars BEFORE it; no later bar is read.
    python3 analyze.py --outcomes    stage 1 + outcomes, checks, verdicts, name lists; writes rows.tsv
The outcome mirrors outcome() in scripts/probes/_333_step0_1130/analyze.py.
"""
import json, os, re, sys
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date
from math import comb, exp, lgamma, log, sqrt
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
START, HOLIDAY = date(2026, 8, 24), date(2026, 12, 25)
ERA_MNA, ERA_MODEL = date(2026, 10, 3), date(2026, 12, 22)
REPEAT_DAYS, W15, W21 = 21, 15, 21
BIG = 5.0
AXN = {1: "revenue", 2: "EPS", 3: "margin", 4: "beat vs consensus", 5: "guidance", 6: "inflection bonus"}
GRADES = ("game_changer", "strong", "routine", "weak", "mna")
DG, PASS = "catalyst_earnings_revenue_weak_downgrade", "catalyst_rubric_passed"


# ---------------------------------------------------------------- parsing
def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load():
    sec, cur, hdr = {}, None, None
    with open(os.path.join(HERE, "..", "pull.out"), encoding="utf-8") as fh:
        for l in fh:
            l = l.rstrip("\n")
            if l.startswith("=== "):
                cur, hdr = l[4:], None
                sec[cur] = []
                continue
            if cur is None or not l:
                continue
            m = re.match(r"^\((\d+) rows?\)$", l)
            if m:
                assert int(m.group(1)) == len(sec[cur]), cur
                continue
            p = l.split("|")
            if hdr is None:
                hdr = p
                continue
            assert len(p) == len(hdr), (cur, l[:120])
            sec[cur].append(dict(zip(hdr, p)))
    return sec


def D(s):
    return date.fromisoformat(s[:10])


# ---------------------------------------------------------------- statistics
def fisher(a, n1, c, n2):
    """P(at least a winners land in arm 1 | margins)."""
    k, n = a + c, n1 + n2
    if not n or not k:
        return 1.0
    return sum(comb(n1, x) * comb(n2, k - x) for x in range(a, min(n1, k) + 1)) / comb(n, k)


def lift(a, n1, c, n2):
    if not n1 or not n2:
        return None
    if c == 0:
        return float("inf") if a else None
    return (a / n1) / (c / n2)


def strat_exact(strata):
    """Exact one-sided test of the summed winner count in arm 1, margins fixed inside each stratum.
    Returns (p upper, p lower, Mantel-Haenszel risk ratio)."""
    dist = {0: 1.0}
    obs, num, den = 0, 0.0, 0.0
    for a, n1, c, n2 in strata:
        k, n = a + c, n1 + n2
        if not n1 or not n2:
            continue
        obs += a
        num += a * n2 / n
        den += c * n1 / n
        nd = defaultdict(float)
        for x in range(max(0, k - n2), min(n1, k) + 1):
            pr = comb(n1, x) * comb(n2, k - x) / comb(n, k)
            for s, q in dist.items():
                nd[s + x] += pr * q
        dist = nd
    up = sum(q for s, q in dist.items() if s >= obs)
    lo = sum(q for s, q in dist.items() if s <= obs)
    return min(1.0, up), min(1.0, lo), (num / den if den else (float("inf") if num else None))


def ranks(v):
    o = sorted(range(len(v)), key=lambda i: v[i])
    r, i = [0.0] * len(v), 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def betai(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0

    def cf(a, b, x):
        c, d = 1.0, 1 - (a + b) * x / (a + 1)
        d = 1 / (d if abs(d) > 1e-300 else 1e-300)
        h = d
        for m in range(1, 500):
            for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                        -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
                d = 1 + num * d
                d = 1 / (d if abs(d) > 1e-300 else 1e-300)
                c = 1 + num / c
                c = c if abs(c) > 1e-300 else 1e-300
                h *= d * c
            if abs(d * c - 1) < 1e-13:
                break
        return h
    bt = exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * log(x) + b * log(1 - x))
    return bt * cf(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1 - bt * cf(b, a, 1 - x) / b


def spearman(x, y):
    n = len(x)
    if n < 4:
        return None, 1.0
    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / n, sum(ry) / n
    sx, sy = sum((a - mx) ** 2 for a in rx), sum((b - my) ** 2 for b in ry)
    if not sx or not sy:
        return None, 1.0
    r = sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / sqrt(sx * sy)
    if abs(r) >= 1:
        return r, 0.0
    t2 = r * r * (n - 2) / (1 - r * r)
    return r, betai((n - 2) / 2, 0.5, (n - 2) / (n - 2 + t2))


def bh(ps):
    m = len(ps)
    o = sorted(range(m), key=lambda i: ps[i])
    out, prev = [1.0] * m, 1.0
    for k in range(m - 1, -1, -1):
        prev = min(prev, ps[o[k]] * m / (k + 1))
        out[o[k]] = prev
    return out


# ---------------------------------------------------------------- prices
def load_bars(rows):
    b = defaultdict(list)
    for r in rows:
        b[r["ticker"]].append({"d": D(r["trade_date"]), "o": f(r["open_price"]), "h": f(r["high_price"]),
                               "l": f(r["low_price"]), "c": f(r["close"]), "split": r["split_from"] != "",
                               "applied": r["adjustment_applied"].startswith("t")})
    for t in b:
        b[t].sort(key=lambda x: x["d"])
    return b


def day0(tb, d):
    """(close, open, average daily range $, prior bars, day bar) from the graded day and before; or (None, why)."""
    valid = [b for b in tb if b["c"] and b["c"] > 0]
    z = [b for b in valid if b["d"] == d]
    if not z:
        return None, "no_alert_day_bar"
    prior = [b for b in valid if b["d"] < d][-20:]
    v = [(b["h"] - b["l"]) / b["c"] for b in prior if b["h"] is not None and b["l"] is not None]
    if len(v) < 10:
        return None, "short_history"
    adr = sum(v) / len(v) * z[0]["c"]
    if adr <= 0:
        return None, "zero_range"
    return {"c0": z[0]["c"], "o0": z[0]["o"], "h0": z[0]["h"], "adr": adr, "prior": prior, "bar": z[0]}, None


def outcome(tb, d, cal, i, w):
    z, why = day0(tb, d)
    if z is None:
        return None, why
    valid = [b for b in tb if b["c"] and b["c"] > 0]
    fwd = [b for b in valid if d < b["d"] <= cal[i + w]]
    if not fwd:
        return None, "no_forward_bars"
    span = z["prior"] + [z["bar"]] + fwd
    if any(b["split"] and not b["applied"] for b in span):
        return None, "unapplied_split"
    after = [b for b in valid if b["d"] > span[-1]["d"]]
    jumps = []
    for j in range(len(span) - 1):
        x, y = span[j], span[j + 1]
        r = y["c"] / x["c"]
        if not (r >= 3 or r <= 1 / 3):
            continue
        if y["split"]:
            return None, "split_jump"
        nxt = (span[j + 2:] + after)[:2]
        mid = (x["c"] * y["c"]) ** 0.5
        if any((q["c"] <= mid) if r > 1 else (q["c"] >= mid) for q in nxt):
            return None, "reversed_jump"
        jumps.append((y["d"], r, len(nxt)))
    hib = max(fwd, key=lambda b: b["h"] if b["h"] is not None else b["c"])
    hi = hib["h"] if hib["h"] is not None else hib["c"]
    lo = min(b["l"] if b["l"] is not None else b["c"] for b in fwd)
    c0, o0, adr = z["c0"], z["o0"], z["adr"]
    return {"x": (hi - c0) / adr, "pct": hi / c0 - 1, "maxc": max(b["c"] for b in fwd) / c0 - 1,
            "xo": (hi - o0) / adr if o0 else None, "pcto": hi / o0 - 1 if o0 else None,
            "low": lo / c0 - 1, "n": len(fwd), "jumps": jumps, "hid": hib["d"],
            "spike": hi / max(hib["c"], hib["o"] or 0)}, None


# ---------------------------------------------------------------- printing
OUT = []


def P(*a):
    s = " ".join(str(x) for x in a)
    OUT.append(s)
    print(s)


def H(s):
    P()
    P("=" * 100)
    P(s)
    P("=" * 100)


def pc(a, n):
    return f"{a}/{n} ({a / n * 100:.1f}%)" if n else "0/0"


def lf(x):
    return "n/a" if x is None else ("inf" if x == float("inf") else f"{x:.2f}")


def cnt(rows, key):
    return dict(Counter(key(r) for r in rows).most_common())


def two(rows, top, w="big"):
    """rows, membership function (True / False / None=out) -> a, n1, c, n2"""
    A = [r for r in rows if top(r) is True]
    B = [r for r in rows if top(r) is False]
    return sum(r[w] for r in A), len(A), sum(r[w] for r in B), len(B)


def line(q, label="top", rest="rest"):
    a, n1, c, n2 = q
    return f"{label} {pc(a, n1)} vs {rest} {pc(c, n2)}; lift {lf(lift(*q))}; one-sided Fisher p {fisher(*q):.4f}"


def judge12(q):
    a, n1, c, n2 = q
    l, p = lift(*q), fisher(*q)
    if l is not None and l >= 1.5 and p < 0.05:
        return "YES"
    if n1 >= 100 and n2 >= 100 and a + c >= 30 and l is not None and l <= 1.0:
        return "NO"
    return "CAN'T TELL"


DEVIATIONS = (
    "Q4 cannot run on the full composite range: pass-side axes were stored empty (telemetry defect). Run on downgraded names only, composite under 22; "
    "on the full range the honest reading is CAN'T TELL for all six.",
    "'Full window behind it': 15 sessions for the judged questions (last day 12-04), 21 sessions only for the 21-session measures (last day 11-25). "
    "Other reading (21 for everything) is under question 1.",
    "Q4 'best high in daily ranges' read as the 21-session measure, the only one the page defines in ranges; the 15-session reading is printed beside it.",
    "Acting grade = last recorded grade of the day, as the page says; first-sight reading is under question 1.",
    "'Model's own grade' used literally (live_quality_last) although the fundamentals check overwrites it; one table shows the acting grade "
    "at the moment of the check (the only 'before' that is stored), and question 3 is repeated with check-made routines left out of the comparison side. "
    "A model game_changer that the corrector cut to strong and the check then cut to routine shows as routine: question 3's DOWN side has lost those names for good.",
    "Q3 'names left at the same model grade': compared inside each model grade and combined with an exact stratified test; crude pooled lift printed. "
    "Up and down are ruled separately.",
    "Repeat rule: holiday rows out first, then day by day over all graded rows including mna; exactly 21 days counts as a repeat, as in #333. "
    "Both other readings are under question 1.",
    "'Weak' never occurs as an acting grade, so routine + weak = routine; the fundamentals label weak is shown in the name list.",
    "Best ISO week = most big winners among the graded names of question 1, earliest on a tie (#333's rule). Terciles are cut on question 1's own names.",
    "'From the graded day's OPEN': same later sessions (+1..+21), base price the graded day's open; the graded day's own high is not counted.",
    "Alerted = a live row in mi_ep_alerts, not the HIGH stamp in the graded table.",
    "Drift candidates: the page gives no flag rule beyond n >= 30; the table is printed and no candidate is named.",
    "Spearman p uses the t approximation with average ranks for ties.",
    "'Composition before any price': price and daily-range mix needs the graded day's close and the bars before it; no later bar is read in stage 1.",
    "Stored reasons are cut at 400 characters by the pull.",
)


# ================================================================ main
def main():
    S = load()
    al = {}
    for a in S["ALERTS"]:
        if a["source"] == "live":
            k = (a["ticker"], D(a["alert_date"]))
            if k not in al or int(a["id"]) > int(al[k]["id"]):
                al[k] = a
    gate, failed = {}, {}
    for r in S["RUBRIC"]:
        k = (r["ticker"], D(r["alert_date"] or r["created_et"]))
        if r["event_type"] in (DG, PASS):
            assert k not in gate, k
            gate[k] = r
        elif r["event_type"].startswith("catalyst_extraction_failed"):
            failed[k] = r
    met = {(m["ticker"], D(m["alert_date"])) for m in S["METRICS"]}
    bars = load_bars(S["CLOSES"])
    per = Counter(c["trade_date"] for c in S["CLOSES"])
    cal = sorted(D(d) for d, n in per.items() if n >= max(5, .2 * max(per.values())))
    ci = {d: i for i, d in enumerate(cal)}
    last15, last21 = cal[-1 - W15], cal[-1 - W21]

    rows = []
    for g in S["GRADED"]:
        d = D(g["scan_date"])
        k = (g["ticker"], d)
        e = gate.get(k)
        r = {"t": g["ticker"], "d": d, "k": k, "g": g, "model": g["live_quality_last"],
             "acting": g["shadow_tier_last"] if g["live_side"] == "lattice" else g["live_quality_last"],
             "acting_first": g["shadow_tier_first"] if g["live_side"] == "lattice" else g["live_quality_first"],
             "alert": al.get(k), "gate": e, "earn": k in met or e is not None or k in failed,
             "down": bool(e and e["event_type"] == DG), "pass": bool(e and e["event_type"] == PASS),
             "comp": f(e["composite"]) if e else None, "label": e["label"] if e else "", "axes": {}}
        r["judge"] = r["alert"]["judge_grade"] if r["alert"] else ""
        if e and e["axes"] not in ("", "{}"):
            r["axes"] = {int(a[1:]): v for a, v in json.loads(e["axes"]).items() if v is not None}
        z, why = day0(bars.get(r["t"], []), d)
        r["z"], r["zwhy"] = z, why
        rows.append(r)
    rows.sort(key=lambda r: (r["d"], r["t"]))
    raw = rows
    hol = [r for r in raw if r["d"] == HOLIDAY]
    base = [r for r in raw if r["d"] != HOLIDAY and r["d"] >= START]
    nosess = [r for r in base if r["d"] not in ci]
    lastk, kept, rep = {}, [], []
    for r in base:
        p = lastk.get(r["t"])
        if p and (r["d"] - p).days <= REPEAT_DAYS:
            rep.append(r)
        else:
            lastk[r["t"]] = r["d"]
            kept.append(r)
    for r in kept:
        r["s15"], r["s21"] = r["d"] <= last15, r["d"] <= last21
    pop = [r for r in kept if r["s15"]]

    # ------------------------------------------------------------ stage 1
    H("STAGE 1 - WHO IS IN IT (graded day and earlier only; no later price)")
    P(f"pull {open(os.path.join(HERE, '..', 'pull.pulled_at')).read().strip()}; graded rows {len(raw)}, "
      f"{min(r['d'] for r in raw)} to {max(r['d'] for r in raw)}; duplicates (ticker, day): "
      f"{len(raw) - len({r['k'] for r in raw})}; graded days that are not a session: {len(nosess)}")
    P(f"holiday 2026-12-25 dropped: {len(hol)} rows: " + ", ".join(r["t"] for r in hol))
    P(f"repeat within {REPEAT_DAYS} calendar days of the previous kept row dropped: {len(rep)}; kept: {len(kept)}")
    P(f"calendar ends {cal[-1]}; last day with {W15} later sessions {last15}, with {W21} {last21}")
    P(f"JUDGED POPULATION (kept, {W15} sessions behind it): {len(pop)}; with {W21} sessions: {sum(r['s21'] for r in pop)}; "
      f"kept but too recent: {len(kept) - len(pop)}")
    P(f"the page guessed 1,000 to 1,800 before the repeat rule; actual {len(base)} (holiday out)")
    P("ungraded rows (blank or unknown grade):", sum(r["acting"] not in GRADES for r in raw))

    def comp(rs, name):
        P(f"\n-- {name}: n = {len(rs)}, tickers {len({r['t'] for r in rs})}")
        P("  acting grade:", cnt(rs, lambda r: r["acting"]))
        P("  model column (live_quality_last):", cnt(rs, lambda r: r["model"]))
        P("  by month:", dict(sorted(Counter(r["d"].strftime("%Y-%m") for r in rs).items())))
        P("  month x acting:", {m: dict(Counter(r["acting"] for r in rs if r["d"].strftime("%Y-%m") == m))
                                for m in sorted({r["d"].strftime("%Y-%m") for r in rs})})
        P("  alerted (live alert row):", pc(sum(r["alert"] is not None for r in rs), len(rs)),
          "| by acting:", {g: pc(sum(r["alert"] is not None for r in rs if r["acting"] == g), sum(r["acting"] == g for r in rs))
                           for g in GRADES if any(r["acting"] == g for r in rs)})
        P("  live_side:", cnt(rs, lambda r: r["g"]["live_side"]))
        ok = [r for r in rs if r["z"]]
        px = [r["z"]["c0"] for r in ok]
        ad = [r["z"]["adr"] / r["z"]["c0"] * 100 for r in ok]
        P("  close on the graded day:", {n: sum(a <= x < b for x in px) for n, a, b in
          (("<5", 0, 5), ("5-10", 5, 10), ("10-20", 10, 20), ("20-50", 20, 50), ("50-100", 50, 100), ("100+", 100, 1e9))},
          f"median ${median(px):.2f}")
        P("  daily range %:", {n: sum(a <= x < b for x in ad) for n, a, b in
          (("<3", 0, 3), ("3-5", 3, 5), ("5-7", 5, 7), ("7-10", 7, 10), ("10+", 10, 1e9))}, f"median {median(ad):.1f}%")
        P("  median daily range % by acting:", {g: round(median(v), 1) for g in GRADES if
          (v := [r["z"]["adr"] / r["z"]["c0"] * 100 for r in ok if r["acting"] == g])})
        P("  no usable day-0 price:", cnt([r for r in rs if not r["z"]], lambda r: r["zwhy"]))
        P("  era: before 2026-10-03:", sum(r["d"] < ERA_MNA for r in rs), "| 10-03 to 12-21:",
          sum(ERA_MNA <= r["d"] < ERA_MODEL for r in rs), "| from 12-22:", sum(r["d"] >= ERA_MODEL for r in rs))
        P("  earnings names (fundamentals gate ran):", sum(r["earn"] for r in rs), "| downgraded by it:",
          sum(r["down"] for r in rs), "| passed:", sum(r["pass"] for r in rs))
        P("  corrector rule:", cnt(rs, lambda r: r["g"]["rule_last"]))
    comp(base, "all graded rows, holiday out, before the repeat rule")
    comp(pop, "JUDGED POPULATION")

    H("SURPRISING TRAITS, EXPLAINED BEFORE SCORING")
    pa = [e for e in S["RUBRIC"] if e["event_type"] == PASS]
    P(f"1. Axis scores of names that PASSED the fundamentals check were never stored: {sum(e['axes'] == '{}' for e in pa)} of "
      f"{len(pa)} pass rows hold an empty set. ep_detector.py line ~6139 reads _rubric_result['axes_scored'], a key the "
      "rubric result does not have (it returns a1_score..a6_score). So question 4 can only see composites under 22.")
    b = [r for r in base if r["down"]]
    P(f"2. The 'model' column is not the model's own answer on names the fundamentals check touched: the check overwrites it "
      f"with routine. Graded rows with a downgrade: {len(b)}; model column on them {cnt(b, lambda r: r['model'])}; "
      f"ACTING grade when the check ran (after the corrector, so not the model's answer either) {cnt(b, lambda r: r['gate']['from_quality'])}. In the judged population, routine in the model "
      f"column: {sum(r['model'] == 'routine' for r in pop)}, of which written by the check and still routine at the end: "
      f"{sum(r['acting'] == 'routine' and r['down'] for r in pop)}. The earnings boost and the 'no news' prose downgrade also "
      "rewrite it and are not in the pull.")
    P("3. A downgrade row does not mean routine acted. Downgraded rows whose acting grade is not routine (3 restored on a later tick, 8 put at strong by the corrector; on those 8 the "
      "pull cannot say whether the model itself had said routine or strong):")
    for r in b:
        if r["acting"] != "routine":
            P(f"     {r['d']} {r['t']}: acting before the check {r['gate']['from_quality']}, check at {r['gate']['created_et'][11:]} "
              f"({r['gate']['reason']}), model column {r['model']}, acting {r['acting']} ({r['g']['rule_last']}), "
              f"alerted {'yes' if r['alert'] else 'no'}")
    P(f"4. The acting grade is never 'weak': 'weak' exists only as the fundamentals label. Rows with that label: "
      f"{sum(r['label'] == 'weak' for r in base)} ({cnt([r for r in base if r['label'] == 'weak'], lambda r: r['acting'])}).")
    gk = {r["k"] for r in raw}
    miss = sorted([(k[1], k[0]) for k in gate if k not in gk])
    P(f"5. Fundamentals rows with no graded row: {len(miss)}, first {miss[0][0]}, last {miss[-1][0]}. The small-cap paper lane (built 10-10) "
      "shares the audit writes but throws its graded rows away; that fits the dates and names but the pull has no lane flag. Out of the population: "
      + ", ".join(f"{t} {d}" for d, t in miss))
    P(f"   extraction failed, grade kept: " + ", ".join(f"{k[0]} {k[1]} ({'graded' if k in gk else 'no graded row'})" for k in failed))
    P(f"6. game_changer is only {sum(r['acting'] == 'game_changer' for r in pop)} names in the judged population: question 2 cannot reach its NO line.")
    ch = [r for r in pop if r["acting"] != r["acting_first"]]
    P(f"7. Acting grade changed during the day on {len(ch)} judged rows; the last one is used.")

    P("8. Routine's share of grades rose in October. Per month: rows, routine %, routine % leaving out names the fundamentals check wrote down, earnings names %:")
    for m in sorted({r["d"].strftime("%Y-%m") for r in base}):
        s = [r for r in base if r["d"].strftime("%Y-%m") == m]
        nd = [r for r in s if not r["down"]]
        P(f"     {m}: {len(s)}, {sum(r['acting'] == 'routine' for r in s) / len(s) * 100:.0f}%, "
          f"{sum(r['acting'] == 'routine' for r in nd) / len(nd) * 100:.0f}%, {sum(r['earn'] for r in s) / len(s) * 100:.0f}%")
    P("   The pull does not show why. The fundamentals check does not explain it (third column). Question 1 is shown on both sides of 10-03.")

    H("CHECK 1 - every live alert has a graded row")
    m1 = [k for k in al if k[1] >= START and k not in gk]
    P(f"live alerts since {START}: {sum(k[1] >= START for k in al)}; missing from the graded table: {len(m1)} {m1}")
    mm = [r for r in raw if r["alert"] and r["alert"]["catalyst_quality"] != r["acting"]]
    P(f"alert's stored grade differs from the acting grade: {len(mm)} {[(r['t'], str(r['d'])) for r in mm]}")
    sc = [a for k, a in al.items() if k[1] >= START]
    P("'alerted' = has a live alert row; their score_tier:", dict(Counter(a["score_tier"] for a in sc)))
    P(f"alert rows not counted (source not live): {[(a['ticker'], a['alert_date'], a['source']) for a in S['ALERTS'] if a['source'] != 'live']}")

    H("COVERAGE")
    for nm, rs in (("all graded, holiday out", base), ("judged population", pop)):
        en = [r for r in rs if r["earn"]]
        dg = [r for r in en if r["down"]]
        P(f"{nm}: earnings names {len(en)} = downgraded with a composite {sum(r['down'] and r['comp'] is not None for r in en)}, "
          f"downgraded without one {sum(r['comp'] is None for r in dg)}, passed {sum(r['pass'] for r in en)}, "
          f"no pass/downgrade row {sum(not r['gate'] for r in en)}")
        wc = [r for r in en if r["axes"] or (r["down"] and r["comp"] is not None)]
        for i in range(1, 7):
            n = sum(i in r["axes"] for r in en)
            P(f"   axis {i} {AXN[i]:<18} scored on {pc(n, len(wc))} of names with stored axes; {pc(n, len(en))} of all earnings names "
              "(floor: pass-side axes were not stored)")
        P(f"   no news text (grounded_len 0): {pc(sum((f(r['g']['grounded_len']) or 0) == 0 for r in rs), len(rs))}; "
          f"under 500 characters: {pc(sum((f(r['g']['grounded_len']) or 0) < 500 for r in rs), len(rs))}; no stored analysis: "
          f"{sum(r['g']['analysis'] == '' for r in rs)}")
        P(f"   composite counts (cutoff not judged): 30+ {sum((r['comp'] or 0) >= 30 for r in rs)}, 22-29.9 "
          f"{sum(22 <= (r['comp'] or 0) < 30 for r in rs)}, 14-21.9 {sum(14 <= (r['comp'] or 0) < 22 for r in rs)}, under 14 "
          f"{sum(r['comp'] is not None and r['comp'] < 14 for r in rs)}")
    if "--outcomes" not in sys.argv:
        return

    # ------------------------------------------------------------ stage 2
    for r in raw:
        r["o15"] = r["o21"] = r["o30"] = None
        r["why15"] = r["why21"] = ""
        i = ci.get(r["d"])
        for w, a in ((15, "o15"), (21, "o21"), (30, "o30")):
            if i is None:
                why = "not_a_session"
            elif i + w >= len(cal):
                why = "too_recent"
            else:
                r[a], why = outcome(bars.get(r["t"], []), r["d"], cal, i, w)
            if w != 30:
                r["why" + str(w)] = why or ""
        r["big"] = (r["o15"]["x"] >= BIG) if r["o15"] else None

    H("CHECK 2 - same outcomes as today's #333 pull")
    bad = shared = empty = 0
    for l in open(os.path.join(HERE, "../../_333_step0_1229/outcomes.tsv")).read().splitlines()[1:]:
        t, d, _, _, x15, b15, x30, b30 = l.split("\t")
        r = next((q for q in raw if q["k"] == (t, D(d))), None)
        if not r:
            continue
        shared += 1
        mine = (f"{r['o15']['x']:.3f}" if r["o15"] else "", f"{r['o15']['maxc']:.4f}" if r["o15"] else "",
                f"{r['o30']['x']:.3f}" if r["o30"] else "", f"{r['o30']['maxc']:.4f}" if r["o30"] else "")
        empty += x15 == ""
        if mine != (x15, b15, x30, b30):
            bad += 1
            P("  MISMATCH", t, d, mine, (x15, b15, x30, b30))
    P(f"shared names {shared} (blank there {empty}); mismatches on 15- or 30-session reach or best close: {bad}")

    H("EXCLUSIONS AND LARGE JUMPS")
    ex = [r for r in pop if not r["o15"]]
    P(f"judged rows with no 15-session outcome: {len(ex)}")
    for r in ex:
        P(f"  {r['d']} {r['t']}: {r['why15']} (acting {r['acting']})")
    for r in pop:
        if r["o15"] and r["s21"] and not r["o21"]:
            P(f"  21-session only: {r['d']} {r['t']} {r['why21']}")
        for a in ("o15", "o21"):
            for j in (r[a]["jumps"] if r[a] else []):
                P(f"  large jump counted: {r['d']} {r['t']} {a}: {j[0]} x{j[1]:.2f}, later sessions checked {j[2]}")
    for r in pop:
        if r["o15"]:
            nf = sum(r["d"] < d <= cal[ci[r["d"]] + 15] for d in cal)
            if r["o15"]["n"] < nf:
                P(f"  fewer than 15 later bars: {r['d']} {r['t']} has {r['o15']['n']} (acting {r['acting']}, big winner {int(r['big'])})")

    U = [r for r in pop if r["o15"]]
    for r in U:
        r["adrp"] = r["z"]["adr"] / r["z"]["c0"] * 100
    V = [r for r in U if r["o21"]]

    def tab(rs, key, order, title):
        P(f"\n-- {title}")
        P(f"  {'':<14}{'n15':>5} {'big winners':>16} {'n21':>5} {'median reach':>13} {'p90':>6} {'median %':>9} {'+20%':>12} {'+50%':>11} "
          f"{'worst low':>10} | from open: {'ranges':>7} {'%':>7} {'+20%':>12} {'+50%':>11}")
        for g in order:
            a = [r for r in rs if key(r) == g]
            v = [r["o21"] for r in a if r["o21"]]
            if not a:
                continue
            s = f"  {str(g):<14}{len(a):>5} {pc(sum(r['big'] for r in a), len(a)):>16} {len(v):>5}"
            if v:
                n = len(v)
                xs = sorted(o["x"] for o in v)
                s += (f" {median(xs):>13.2f} {xs[min(n - 1, int(.9 * n))]:>6.1f} {median(o['pct'] for o in v) * 100:>+9.1f} "
                      f"{pc(sum(o['pct'] >= .2 for o in v), n):>12} {pc(sum(o['pct'] >= .5 for o in v), n):>11} "
                      f"{median(o['low'] for o in v) * 100:>+10.1f} |            {median(o['xo'] for o in v):>7.2f} "
                      f"{median(o['pcto'] for o in v) * 100:>+7.1f} {pc(sum(o['pcto'] >= .2 for o in v), n):>12} "
                      f"{pc(sum(o['pcto'] >= .5 for o in v), n):>11}")
            P(s)

    H("OUTCOME TABLES (big winner = 5 daily ranges in 15 sessions; the rest = 21 sessions, medians)")
    P(f"names with an outcome: {len(U)} (21 sessions: {len(V)}); big winners {pc(sum(r['big'] for r in U), len(U))}")
    tab(U, lambda r: "all", ["all"], "everything (mna included)")
    tab(U, lambda r: r["acting"], GRADES, "ACTING grade")
    tab(U, lambda r: r["model"], GRADES, "model column as frozen (live_quality_last)")
    tab(U, lambda r: (r["gate"]["from_quality"] + "*") if r["down"] else r["model"],
        [g + s for g in GRADES for s in ("", "*")], "model column, but names the check downgraded shown at the ACTING grade they had when it ran (*)")
    tab([r for r in U if r["alert"]], lambda r: r["judge"] or "(blank)", GRADES + ("(blank)",), "judge's grade, alerts only")
    tab(U, lambda r: "alerted" if r["alert"] else "not alerted", ("alerted", "not alerted"), "alerted")
    tab([r for r in U if r["earn"]], lambda r: "passed" if r["pass"] else "downgraded" if r["down"] else "no row",
        ("passed", "downgraded", "no row"), "earnings names, fundamentals check (counts only; the cutoff is not judged)")
    tab([r for r in U if r["comp"] is not None], lambda r: "30+" if r["comp"] >= 30 else "22-29.9" if r["comp"] >= 22 else
        "14-21.9" if r["comp"] >= 14 else "under 14", ("30+", "22-29.9", "14-21.9", "under 14"), "composite band (counts only)")
    for nm, fn in (("before 2026-10-03", lambda r: r["d"] < ERA_MNA), ("2026-10-03 to 12-21", lambda r: ERA_MNA <= r["d"] < ERA_MODEL),
                   ("from 2026-12-22", lambda r: r["d"] >= ERA_MODEL)):
        s = [r for r in U if fn(r)]
        if s:
            tab(s, lambda r: r["acting"], GRADES, f"era {nm}: acting grade")
        else:
            P(f"\n-- era {nm}: no settled names")
    wk = Counter(r["d"].isocalendar()[:2] for r in U if r["big"])
    P("\nbig winners by ISO week:", dict(sorted((f"{y}-W{w}", n) for (y, w), n in wk.items())))

    top = lambda r: True if r["acting"] in ("game_changer", "strong") else False if r["acting"] in ("routine", "weak") else None

    H("QUESTION 1 - does the acting grade put the winners on top?")
    q = two(U, top)
    v1 = judge12(q)
    P("JUDGED:", line(q, "game_changer+strong", "routine+weak"))
    P(f"both sides 100+: {q[1] >= 100 and q[3] >= 100}; winners {q[0] + q[2]} (30 needed for a NO)")
    P(f">>> QUESTION 1: {v1}")
    Q1 = [r for r in U if top(r) is not None]
    wq = Counter(r["d"].isocalendar()[:2] for r in Q1 if r["big"])
    bw = sorted(wq.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    qw = two([r for r in Q1 if r["d"].isocalendar()[:2] != bw[0]], top)
    P(f"best week removed ({bw[0][0]}-W{bw[0][1]}, {bw[1]} winners):", line(qw), "->", judge12(qw))
    a = sorted(r["adrp"] for r in Q1)
    c1, c2 = a[len(a) // 3], a[2 * len(a) // 3]
    st = []
    for nm, fn in ((f"calm (<{c1:.2f}%)", lambda x: x < c1), (f"middle ({c1:.2f}-{c2:.2f}%)", lambda x: c1 <= x < c2), (f"wild (>={c2:.2f}%)", lambda x: x >= c2)):
        t = two([r for r in Q1 if fn(r["adrp"])], top)
        st.append(t)
        P(f"daily range {nm}:", line(t))
    u, lo, rr = strat_exact(st)
    P(f"across the three together (exact, unjudged): lift {lf(rr)}, one-sided p {u:.4f}")
    k = q[0] + q[2]
    for tl in (1.5, 2.0):
        pi = tl * q[1] / (tl * q[1] + q[3])
        P(f"unjudged: chance of {q[0]} or fewer winners on top if the true lift were {tl}: "
          f"{sum(comb(k, x) * pi ** x * (1 - pi) ** (k - x) for x in range(q[0] + 1)):.3f}")

    def rekeep(rs, days):
        last, o = {}, []
        for r in rs:
            if r["t"] not in last or (r["d"] - last[r["t"]]).days > days:
                last[r["t"]] = r["d"]
                o.append(r)
        return [r for r in o if r["o15"]]
    P("OTHER READINGS (unjudged):")
    for nm, rs, fn in (
        ("repeat rule: a row exactly 21 days later is kept", rekeep(base, 20), top),
        ("repeat rule: mna rows do not block a later row", rekeep([r for r in base if r["acting"] != "mna"], 21), top),
        ("grade at first sight instead of last", U, lambda r: True if r["acting_first"] in ("game_changer", "strong") else False if r["acting_first"] == "routine" else None),
        ("names the fundamentals check downgraded left out", [r for r in U if not r["down"]], top),
        ("before 2026-10-03", [r for r in U if r["d"] < ERA_MNA], top),
        ("from 2026-10-03", [r for r in U if r["d"] >= ERA_MNA], top),
        ("only names with 21 sessions behind them", [r for r in U if r["s21"]], top),
        ("no repeat rule", [r for r in base if r["o15"]], top),
        ("model column instead of acting", U, lambda r: True if r["model"] in ("game_changer", "strong") else False if r["model"] == "routine" else None),
        ("alerted names out", [r for r in U if not r["alert"]], top),
    ):
        t = two(rs, fn)
        P(f"  {nm}: {line(t)} -> would read {judge12(t)}")

    H("QUESTION 2 - is game_changer better than strong?")
    gs = lambda r: {"game_changer": True, "strong": False}.get(r["acting"])
    q2 = two(U, gs)
    P("JUDGED:", line(q2, "game_changer", "strong"))
    P(f">>> QUESTION 2: {judge12(q2)}")
    t = two(U, lambda r: {"game_changer": True, "strong": False}.get(r["model"]))
    P(f"  model column instead: {line(t, 'game_changer', 'strong')} -> would read {judge12(t)}")

    H("QUESTION 3 - does the corrector help?")
    rank = {"routine": 0, "strong": 1, "game_changer": 2}

    def q3(rs, tag):
        res = {}
        for way, mv in (("UP", 1), ("DOWN", -1)):
            strata, cells = [], []
            for m in ("routine", "strong", "game_changer"):
                s = [r for r in rs if r["model"] == m]
                x = two(s, lambda r: True if rank[r["acting"]] - rank[m] == mv else False if r["acting"] == m else None)
                if x[1]:
                    strata.append(x)
                    cells.append(f"from {m}: moved {pc(x[0], x[1])} vs left {pc(x[2], x[3])} (lift {lf(lift(*x))})")
            u, lo, rr = strat_exact(strata)
            right, wrong = (u, lo) if mv == 1 else (lo, u)
            good = rr is not None and (rr > 1 if mv == 1 else rr < 1)
            bad_ = rr is not None and (rr < 1 if mv == 1 else rr > 1)
            v = "YES" if good and right < .05 else "NO" if bad_ and wrong < .05 else "CAN'T TELL"
            P(f"  {tag} {way}: " + "; ".join(cells))
            sa = [sum(x[i] for x in strata) for i in range(4)]
            P(f"      within model grade: lift {lf(rr)}; p in the right direction {right:.4f}, in the wrong direction {wrong:.4f}"
              f" | crude pooled lift {lf(lift(*sa))} on {pc(sa[0], sa[1])} vs {pc(sa[2], sa[3])} -> {v}")
            res[way] = (v, sa, rr, right)
        return res
    R3 = q3([r for r in U if r["model"] in rank], "JUDGED")
    P(f">>> QUESTION 3: moved up {R3['UP'][0]}; moved down {R3['DOWN'][0]}")
    P("  OTHER READINGS (unjudged):")
    q3([r for r in U if r["model"] in rank and not (r["down"] and r["acting"] == "routine")], "routines made by the fundamentals check left out of the comparison side;")
    q3([r for r in U if r["model"] in rank and r["d"] < ERA_MNA], "before 10-03;")
    q3([r for r in U if r["model"] in rank and r["d"] >= ERA_MNA], "from 10-03;")

    H("QUESTION 4 - does any axis sort the best high in daily ranges? (composites UNDER 22 only: pass-side axes were not stored)")

    def q4(rs, key, tag):
        P(f"  {tag}")
        res = []
        for i in range(1, 7):
            s = [r for r in rs if i in r["axes"]]
            rho, p = spearman([r["axes"][i] for r in s], [r[key]["x"] for r in s])
            res.append([i, len(s), rho, p])
        for r, ap in zip(res, bh([x[3] for x in res])):
            i, n, rho, p = r
            v = ("CAN'T TELL (under 30)" if n < 30 or rho is None else "YES" if abs(rho) >= .2 and ap < .05 else
                 "NO" if n >= 100 and abs(rho) < .10 else "CAN'T TELL")
            r += [ap, v]
            P(f"    axis {i} {AXN[i]:<18} n={n:<4} rho {'n/a' if rho is None else f'{rho:+.3f}'}  p {p:.4f}  after BH {ap:.4f} -> {v}")
        return res
    R4 = q4(V, "o21", "JUDGED: best high within 21 sessions")
    P(">>> QUESTION 4 (names under the cutoff only):", "YES on axis " + ", ".join(str(x[0]) for x in R4 if x[5] == "YES")
      if any(x[5] == "YES" for x in R4) else "no axis reads YES; " + "; ".join(f"axis {x[0]} {x[5]}" for x in R4))
    q4(U, "o15", "OTHER READING (unjudged): best high within 15 sessions")
    q4([r for r in V if r["acting"] == "routine"], "o21", "OTHER READING (unjudged): acting grade routine only")

    H("DRIFT CANDIDATES (protocol 6): grades and axis bands with n >= 30")
    P("the page gives no rule for naming one beyond n >= 30, so none is named; two-sided exact p against the other names of the same table, for reading only")

    def flag(rs, m, nm):
        x = two(rs, m)
        if x[1] < 30:
            return
        up, dn = fisher(*x), fisher(x[2], x[3], x[0], x[1])
        p = min(1, 2 * min(up, dn))
        P(f"  {nm:<34} {pc(x[0], x[1]):>16} vs {pc(x[2], x[3]):>16} p {p:.3f}")
    for g in GRADES:
        flag(U, lambda r: r["acting"] == g, f"acting {g}")
    for i in range(1, 7):
        s = [r for r in U if i in r["axes"]]
        for b_ in range(6):
            flag(s, lambda r: r["axes"][i] == b_, f"axis {i} {AXN[i]} = {b_}")

    H("NAMES - game_changer that failed (best high under 1 daily range in 21 sessions)")

    def why(r):
        s = f"      rule {r['g']['rule_last']}; model column {r['model']}; judge {r['judge'] or '-'}; alerted {'yes' if r['alert'] else 'no'}"
        if r["gate"]:
            s += (f"; fundamentals check {'passed' if r['pass'] else 'DOWNGRADED from ' + r['gate']['from_quality'] + ' (' + r['gate']['reason'] + ')'}"
                  + (f", composite {r['comp']}, label {r['label']}" if r["comp"] is not None else ""))
        return s + f"\n      stored reason: {r['g']['analysis'] or '(none stored)'}"
    gc = [r for r in U if r["acting"] == "game_changer"]
    fl = [r for r in gc if r["o21"] and r["o21"]["x"] < 1]
    P(f"{len(fl)} of {sum(r['o21'] is not None for r in gc)} with 21 sessions behind them; not yet settled at 21: "
      + (", ".join(f"{r['t']} {r['d']}" for r in gc if not r["o21"]) or "none"))
    for r in fl:
        P(f"  {r['d']} {r['t']}: best high {r['o21']['x']:+.2f} ranges ({r['o21']['pct'] * 100:+.1f}%)")
        P(why(r))
    H("NAMES - routine / weak that became a big winner (5 daily ranges in 15 sessions)")
    rw = [r for r in U if r["acting"] in ("routine", "weak") and r["big"]]
    P(f"{len(rw)} names; of these downgraded to routine by the fundamentals check: {sum(r['down'] for r in rw)}; "
      f"fundamentals label weak: {sum(r['label'] == 'weak' for r in rw)}")
    for r in rw:
        P(f"  {r['d']} {r['t']}: best high {r['o15']['x']:.1f} ranges ({r['o15']['pct'] * 100:+.1f}%) in 15 sessions, daily range {r['adrp']:.1f}%")
        P(why(r))
    P("\nfor reference, big winners in the other grades: " + ", ".join(
        f"{r['t']} {r['d']} ({r['acting']}, {r['o15']['x']:.1f})" for r in U if r["big"] and r not in rw))
    H("BAD-PRINT LOOK (unjudged): big winners whose best high stood 25%+ over that day's open and close")
    for r in U:
        if r["big"] and r["o15"]["spike"] >= 1.25:
            P(f"  {r['d']} {r['t']} ({r['acting']}): high on {r['o15']['hid']} was {r['o15']['spike']:.2f}x the body; "
              f"best close {r['o15']['maxc'] * r['z']['c0'] / r['z']['adr']:.1f} ranges")
    cl = [dict(r, big=r["o15"]["maxc"] * r["z"]["c0"] / r["z"]["adr"] >= BIG) for r in U]
    P("  question 1 on best CLOSE instead of best high:", line(two(cl, top)))

    H("DEVIATIONS AND AMBIGUITIES (choice made; the other reading's numbers are printed in the section named)")
    for x in DEVIATIONS:
        P("  - " + x)

    H("LIMITS")
    P("  - Regime: every row sits in the bear phase he called in November plus the weeks before it. A read here is a read on this market.")
    P("  - Does not answer: names dropped before grading; whether trading a grade makes money (no entry, stop or exit applied); whether the cutoff of 22 is "
      "right (closed 2026-12-07); how the 12-22 grader model grades (no settled day); a healthy market.")
    P("  - Check 3 (second independent script) is the other analyst's; not run here.")
    P("  - Measurement only. No grade, cap, cutoff or code was changed.")

    with open(os.path.join(HERE, "rows.tsv"), "w", encoding="utf-8") as fh:
        fh.write("\t".join(("scan_date ticker acting_grade model_grade judge_grade alerted composite axes big_winner "
                            "exclusion best15_ranges best15_pct best21_ranges best21_pct daily_range_pct acting_grade_when_check_downgraded").split()) + "\n")
        for r in kept:
            o, v = r["o15"], r["o21"]
            fh.write("\t".join(str(x) for x in (
                r["d"], r["t"], r["acting"], r["model"], r["judge"],
                int(r["alert"] is not None), "" if r["comp"] is None else r["comp"],
                " ".join(f"a{i}={x}" for i, x in sorted(r["axes"].items())), "" if r["big"] is None else int(r["big"]), r["why15"],
                f"{o['x']:.3f}" if o else "", f"{o['pct'] * 100:.2f}" if o else "", f"{v['x']:.3f}" if v else "",
                f"{v['pct'] * 100:.2f}" if v else "",
                f"{r['z']['adr'] / r['z']['c0'] * 100:.2f}" if r["z"] else "", r["gate"]["from_quality"] if r["down"] else "")) + "\n")


if __name__ == "__main__":
    main()
    if "--outcomes" in sys.argv:
        with open(os.path.join(HERE, "results.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(OUT) + "\n")
