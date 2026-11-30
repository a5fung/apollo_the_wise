#!/usr/bin/env python3
"""#333 STEP-0 — does projected revenue growth (stored consensus, known on the alert day)
split the forward TAIL of real EP alerts?

FROZEN with docs/analysis/durability_step0_prereg_2026-11-30.md (same commit). Every
constant below is a prereg number; change one and the prereg needs a dated amendment
BEFORE the next run. Stdlib only, offline, $0. Reads three psql dumps in THIS directory:

    psql -A -F '|' -f q_pop.sql    > q_pop_out.txt
    psql -A -F '|' -f q_est.sql    > q_est_out.txt
    psql -A -F '|' -f q_closes.sql > q_closes_out.txt

Stages (run in this order, capture each to a file):
    python3 analyze.py --selftest   inline fixtures for the read rules; no file is read
    python3 analyze.py              STAGE 1, composition only: arms, coverage, read lag,
                                    how many alerts settle. Reads NO price: from
                                    q_closes_out.txt it takes the DATE column only (the
                                    session calendar). Writes arms.tsv.
    python3 analyze.py --outcomes   STAGE 2: stage 1 again, then the frozen outcome
                                    tables and the verdict lines. Writes outcomes.tsv.

THE LINE: measurement only. Nothing in agents/ is imported or changed; the two read
rules are MIRRORED here (not imported) so this file runs with no repo on the path:
  asof_read()            mirrors db.get_analyst_estimates_asof — the honest window, and the
                         EARLIEST read on/after the alert day per (period_type,
                         period_end_date, source). The SQL orders as_of_date ASC; its
                         docstring says "newest read wins". The code is what is mirrored.
  estimate_for_scoring() mirrors analyst_estimates_recorder.estimate_for_scoring.
"""
from __future__ import annotations

import os
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from math import comb
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))

# ── frozen constants (prereg section in brackets) ────────────────────────────────────────
MIN_ANALYSTS = 3                 # [Read] thin coverage -> unknown, never "not durable"
FRESH_MAX_LAG_DAYS = 3           # [Read] primary read: as_of within 3 calendar days of the alert
SOURCE_OF_RECORD = "yfinance"    # [Read] his 09-03 ruling; Finnhub rows carry no analyst count
FINNHUB = "finnhub_calendar"
BAR_PRIMARY = 0.25               # [Durable] projected growth >= 25% a year
BAR_SECONDARY = 0.40             # [Durable] reported, not judged (the 39%-class shape)
REALIZED_BAR_PCT = 25.0          # [Realized leg] descriptive only
ANNUAL_GAP_DAYS = (330, 400)     # [Durable] the two fiscal-year ends must be about a year apart
QUARTER_GAP_DAYS = (60, 130)     # [Durable] the two quarter ends must be about a quarter apart
SAME_PERIOD_TOL_DAYS = 20        # [Durable] period ends this close are ONE period (label drift)
W_PRIMARY = 15                   # [Outcome] sessions +1..+15 after the alert day (#684's window)
W_SECONDARY = 30                 # [Outcome] reported, not judged
RUNNER_XADR = 5.0                # [Outcome] big winner = reach of 5 daily ranges
RUNNER_XADR_HI = 8.0             # [Outcome] reported
BIG_PCT = 0.50                   # [Outcome] reported: max close >= +50% over the alert-day close
ADR_WINDOW = 20
ADR_MIN_BARS = 10
OVERLAP_CAL_DAYS = 21            # [Population] a repeat alert within 21 calendar days is dropped
SUSPECT_RATIO = 3.0              # [Outcome] close-to-close x3 or /3 = suspect bar, excluded + listed
SPLIT_MIN_DURABLE = 8            # [Verdict] SPLIT floors (#684's "can't tell" floors)
SPLIT_MIN_RUNNERS_DURABLE = 3
SPLIT_MIN_LIFT = 2.0
SPLIT_MAX_P = 0.05
DROP_WEEK_MIN_LIFT = 1.5
DROP_WEEK_MIN_RUNNERS = 2
NULL_MIN_DURABLE = 30            # [Verdict] a NULL counts only at these floors
NULL_MIN_REST = 60
NULL_MIN_RUNNERS = 10
NULL_MAX_LIFT = 1.5
LABELLED = (("CHPT", date(2026, 9, 3)), ("PENG", date(2026, 10, 7)))  # his labelled EPs in the window

TESTS = (("A", "annual", ANNUAL_GAP_DAYS, 1), ("Q", "quarter", QUARTER_GAP_DAYS, 4))


# ── parsing ──────────────────────────────────────────────────────────────────────────────
def parse_psv_lines(lines):
    """psql -A -F '|' output -> list of dicts. Skips the SET echo, blank lines and the
    '(N rows)' footer. Empty field = None."""
    header, out = None, []
    for raw in lines:
        line = raw.rstrip("\n").rstrip("\r")
        if not line or line == "SET":
            continue
        if line.startswith("(") and line.endswith(")") and "row" in line:
            continue
        parts = line.split("|")
        if header is None:
            header = parts
            continue
        if len(parts) != len(header):
            raise ValueError(f"column count {len(parts)} != header {len(header)}: {line[:120]!r}")
        out.append({k: (v if v != "" else None) for k, v in zip(header, parts)})
    return out


def parse_psv(name):
    path = os.path.join(HERE, name)
    if not os.path.exists(path):
        sys.exit(f"MISSING {path} — run the matching q_*.sql first (see the module docstring)")
    with open(path, encoding="utf-8") as fh:
        return parse_psv_lines(fh)


def _d(v):
    return date.fromisoformat(v[:10]) if v else None


def _f(v):
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


def _i(v):
    x = _f(v)
    return int(x) if x is not None else None


def _b(v):
    return None if v is None else v.strip().lower() in ("t", "true", "1")


def load_estimates(rows):
    out = defaultdict(list)
    for r in rows:
        out[r["ticker"]].append({
            "ticker": r["ticker"], "as_of_date": _d(r["as_of_date"]),
            "valid_from_date": _d(r["valid_from_date"]),
            "anchor_filing_date": _d(r.get("anchor_filing_date")),
            "period_type": r["period_type"], "period_end_date": _d(r["period_end_date"]),
            "revenue_avg": _f(r.get("revenue_avg")),
            "num_analysts_revenue": _i(r.get("num_analysts_revenue")),
            "analyst_count_available": _b(r.get("analyst_count_available")),
            "source": r["source"],
        })
    return out


# ── the two mirrored read rules ──────────────────────────────────────────────────────────
def asof_read(rows, alert_date):
    """The honest window: valid_from_date <= alert_date <= as_of_date; EARLIEST as_of per
    (period_type, period_end_date, source) — db.get_analyst_estimates_asof, mirrored."""
    best = {}
    for r in rows:
        if r["valid_from_date"] is None or r["as_of_date"] is None:
            continue
        if not (r["valid_from_date"] <= alert_date <= r["as_of_date"]):
            continue
        k = (r["period_type"], r["period_end_date"], r["source"])
        if k not in best or r["as_of_date"] < best[k]["as_of_date"]:
            best[k] = r
    return [best[k] for k in sorted(best, key=lambda k: (k[0], k[1], k[2]))]


def estimate_for_scoring(row, min_analysts=MIN_ANALYSTS):
    """analyst_estimates_recorder.estimate_for_scoring, mirrored: no count (Finnhub) or
    fewer than min_analysts revenue analysts -> None."""
    if row.get("analyst_count_available") is False:
        return None
    n = row.get("num_analysts_revenue")
    if n is None or n < min_analysts:
        return None
    return row


# ── projected growth from one alert's read ───────────────────────────────────────────────
def pick_pair(read_rows, alert_date, period_type, gap_days, source=SOURCE_OF_RECORD,
              apply_n_rule=True, max_lag_days=None):
    """(status, value, info). status 'ok' -> value = later consensus / earlier consensus - 1
    for the two earliest distinct periods whose later one ends after the alert day.
    Anything else is ('unknown', None, {'reason': ...}) — never 'not durable'."""
    cand = [r for r in read_rows if r["period_type"] == period_type and r["source"] == source]
    if not cand:
        return "unknown", None, {"reason": "no_estimate"}
    if max_lag_days is not None:
        cand = [r for r in cand if (r["as_of_date"] - alert_date).days <= max_lag_days]
        if not cand:
            return "unknown", None, {"reason": "no_fresh_read"}
    scored = [r for r in cand if estimate_for_scoring(r)] if apply_n_rule else list(cand)
    usable = [r for r in scored if r["revenue_avg"] is not None and r["revenue_avg"] > 0]
    usable.sort(key=lambda r: (r["period_end_date"], r["as_of_date"]))
    merged = []                       # period ends within the tolerance are one period
    for r in usable:
        if merged and (r["period_end_date"] - merged[-1]["period_end_date"]).days <= SAME_PERIOD_TOL_DAYS:
            if r["as_of_date"] < merged[-1]["as_of_date"]:
                merged[-1] = r
            continue
        merged.append(r)
    pair = None
    for i in range(len(merged) - 1):
        if merged[i + 1]["period_end_date"] > alert_date:
            pair = (merged[i], merged[i + 1])
            break
    if pair is None:
        if len(scored) < len(cand) and len(scored) < 2:
            return "unknown", None, {"reason": "thin_coverage"}
        if len(usable) < len(scored) and len(usable) < 2:
            return "unknown", None, {"reason": "zero_or_missing_forecast"}
        return "unknown", None, {"reason": "one_period_only"}
    lo, hi = pair
    gap = (hi["period_end_date"] - lo["period_end_date"]).days
    if not (gap_days[0] <= gap <= gap_days[1]):
        return "unknown", None, {"reason": "bad_period_gap", "gap": gap}
    return "ok", hi["revenue_avg"] / lo["revenue_avg"] - 1.0, {
        "lag": (max(lo["as_of_date"], hi["as_of_date"]) - alert_date).days,
        "mixed_snapshot": lo["as_of_date"] != hi["as_of_date"],
        "base_ended": lo["period_end_date"] <= alert_date,
        "n_lo": lo["num_analysts_revenue"], "n_hi": hi["num_analysts_revenue"],
        "end_lo": lo["period_end_date"], "end_hi": hi["period_end_date"],
    }


def yearly_growth(ratio, periods_per_year):
    """Annual: the ratio is already a year. Quarter: one sequential step, compounded x4."""
    return (1.0 + ratio) ** periods_per_year - 1.0


def arm_of(growth, bar):
    return "durable" if growth >= bar else "rest"


# ── statistics ───────────────────────────────────────────────────────────────────────────
def fisher_one_sided(a, n1, c, n2):
    """P(at least `a` runners land in the durable arm) given the margins. a of n1 durable
    are runners, c of n2 rest are runners."""
    k, n = a + c, n1 + n2
    if n == 0 or k == 0:
        return 1.0
    return sum(comb(n1, x) * comb(n2, k - x) for x in range(a, min(n1, k) + 1)) / comb(n, k)


def lift(a, n1, c, n2):
    if n1 == 0 or n2 == 0:
        return None
    if c == 0:
        return float("inf") if a > 0 else None
    return (a / n1) / (c / n2)


def verdict(rows):
    """rows: [(arm, runner_bool, iso_week)] for settled, known alerts. The frozen rule."""
    n1 = sum(1 for r in rows if r[0] == "durable")
    n2 = sum(1 for r in rows if r[0] == "rest")
    a = sum(1 for r in rows if r[0] == "durable" and r[1])
    c = sum(1 for r in rows if r[0] == "rest" and r[1])
    lf, p = lift(a, n1, c, n2), fisher_one_sided(a, n1, c, n2)
    out = {"n_durable": n1, "n_rest": n2, "run_durable": a, "run_rest": c, "lift": lf, "p": p}
    powered = n1 >= NULL_MIN_DURABLE and n2 >= NULL_MIN_REST and (a + c) >= NULL_MIN_RUNNERS
    out["powered"] = powered
    split = (n1 >= SPLIT_MIN_DURABLE and a >= SPLIT_MIN_RUNNERS_DURABLE
             and lf is not None and lf >= SPLIT_MIN_LIFT and p < SPLIT_MAX_P)
    if split:
        weeks = Counter(r[2] for r in rows if r[1])
        top = sorted(weeks.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        kept = [r for r in rows if r[2] != top]
        k1 = sum(1 for r in kept if r[0] == "durable")
        k2 = sum(1 for r in kept if r[0] == "rest")
        ka = sum(1 for r in kept if r[0] == "durable" and r[1])
        kc = sum(1 for r in kept if r[0] == "rest" and r[1])
        klf = lift(ka, k1, kc, k2)
        out["drop_week"] = (top, ka, k1, kc, k2, klf)
        split = ka >= DROP_WEEK_MIN_RUNNERS and klf is not None and klf >= DROP_WEEK_MIN_LIFT
    if split:
        out["verdict"] = "SPLIT" if powered else "SPLIT (thin)"
    elif powered and (lf is None or lf < NULL_MAX_LIFT):
        out["verdict"] = "NULL"
    else:
        out["verdict"] = "UNREADABLE"
    return out


# ── population ───────────────────────────────────────────────────────────────────────────
def load_population(rows, first_day):
    """One row per (ticker, day), newest id. `first_day` = the first stored estimate day.
    IN-WINDOW alerts (on/after first_day) are the judged population: the repeat rule runs
    on them first, so an alert that can never have a fresh read cannot drop one that can.
    Earlier alerts are kept for the wide-read tables only, and one of them is dropped when
    it sits within the overlap span of a kept alert on either side."""
    seen = {}
    for r in rows:
        k = (r["ticker"], _d(r["alert_date"]))
        if k not in seen or int(r["id"]) > int(seen[k]["id"]):
            seen[k] = r
    kept, dropped = {}, 0                      # ticker -> kept alert days
    core = sorted(k for k in seen if k[1] >= first_day)
    pre = sorted(k for k in seen if k[1] < first_day)
    for (t, d) in core + pre:                  # in-window first, so they always win
        if any(abs((d - x).days) <= OVERLAP_CAL_DAYS for x in kept.get(t, [])):
            dropped += 1
            continue
        kept.setdefault(t, []).append(d)
    alerts = []
    for t in sorted(kept):
        for d in sorted(kept[t]):
            r = seen[(t, d)]
            alerts.append({"ticker": t, "alert_date": d, "in_window": d >= first_day,
                           "gap_pct": _f(r.get("gap_pct")),
                           "score_tier": r.get("score_tier"), "judge_tier": r.get("judge_tier"),
                           "catalyst_type": r.get("catalyst_type"),
                           "realized_q0": _f(r.get("realized_q0_yoy_pct")),
                           "realized_prior": _f(r.get("prior_sales_yoy_pct"))})
    return alerts, len(rows) - len(seen), dropped


def scope(alerts, rname):
    """Fresh-read tables (the judged ones) hold in-window alerts only; wide-read tables hold all."""
    return [a for a in alerts if a["in_window"]] if rname == "fresh" else alerts


def session_calendar(close_rows):
    """Sessions = dates on which at least a fifth of the busiest day's tickers have a bar.
    Reads the DATE column only."""
    per = Counter(r["trade_date"][:10] for r in close_rows)
    if not per:
        return []
    floor = max(5, 0.2 * max(per.values()))
    return sorted(date.fromisoformat(d) for d, n in per.items() if n >= floor)


def classify(alerts, est):
    for al in alerts:
        read = asof_read(est.get(al["ticker"], []), al["alert_date"])
        al["n_read_rows"] = len(read)
        for tid, ptype, gap, ppy in TESTS:
            for rname, lagmax in (("fresh", FRESH_MAX_LAG_DAYS), ("wide", None)):
                st, val, info = pick_pair(read, al["alert_date"], ptype, gap, max_lag_days=lagmax)
                g = yearly_growth(val, ppy) if st == "ok" else None
                al[(tid, rname)] = {"status": st, "growth": g, "info": info,
                                    "arm": arm_of(g, BAR_PRIMARY) if g is not None else "unknown",
                                    "arm2": arm_of(g, BAR_SECONDARY) if g is not None else "unknown"}
        st, val, _ = pick_pair(read, al["alert_date"], "quarter", QUARTER_GAP_DAYS, source=FINNHUB,
                               apply_n_rule=False, max_lag_days=FRESH_MAX_LAG_DAYS)
        al["finnhub_q_growth"] = yearly_growth(val, 4) if st == "ok" else None


def fmt_pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def stage1(alerts, raw_dupes, overlap_dropped, cal, est_rows, first_day):
    print("=" * 96)
    print("STAGE 1 — composition only (no price read)")
    print("=" * 96)
    print(f"population: {len(alerts)} alerts kept; {raw_dupes} duplicate (ticker, day) rows and "
          f"{overlap_dropped} repeat alerts inside {OVERLAP_CAL_DAYS} calendar days dropped")
    if alerts:
        print(f"alert dates {min(a['alert_date'] for a in alerts)} .. {max(a['alert_date'] for a in alerts)}; "
              f"{len({a['ticker'] for a in alerts})} tickers")
    src = Counter((r["source"], r["period_type"]) for r in est_rows)
    print("stored estimate rows by (source, period):", dict(sorted(src.items())))
    days = sorted({r["as_of_date"][:10] for r in est_rows})
    if days:
        print(f"stored days: {len(days)} ({days[0]} .. {days[-1]})")
    if cal:
        print(f"session calendar: {len(cal)} sessions {cal[0]} .. {cal[-1]}")
    idx = {d: i for i, d in enumerate(cal)}
    for al in alerts:
        i = idx.get(al["alert_date"])
        al["cal_i"] = i
        al["settled"] = {w: (i is not None and i + w <= len(cal) - 1) for w in (W_PRIMARY, W_SECONDARY)}
    print(f"alerts whose day is not a session: {sum(1 for a in alerts if a['cal_i'] is None)}")
    inw = [a for a in alerts if a["in_window"]]
    print(f"SCOPE: first stored estimate day {first_day}. IN-WINDOW alerts (on/after it) = {len(inw)}: the "
          f"fresh-read tables, their unknown arm and both verdicts use these only. The {len(alerts) - len(inw)} "
          f"earlier alerts appear in the wide-read tables only.")
    for w in (W_PRIMARY, W_SECONDARY, 60):
        n = sum(1 for a in inw if a["cal_i"] is not None and a["cal_i"] + w <= len(cal) - 1)
        print(f"in-window alerts with {w} forward sessions in the calendar: {n}")
    print(f"alerts with any honest-window row: {sum(1 for a in alerts if a['n_read_rows'])}")
    for tid, ptype, _, _ in TESTS:
        for rname in ("fresh", "wide"):
            key = (tid, rname)
            print(f"\n-- test {tid} ({ptype} consensus), {rname} read --")
            for label, pred in (("all alerts", lambda a: True),
                                (f"settled {W_PRIMARY} sessions", lambda a: a["settled"][W_PRIMARY]),
                                (f"settled {W_SECONDARY} sessions", lambda a: a["settled"][W_SECONDARY])):
                sub = [a for a in scope(alerts, rname) if pred(a)]
                arms = Counter(a[key]["arm"] for a in sub)
                arms2 = Counter(a[key]["arm2"] for a in sub)
                print(f"  {label:<22} n={len(sub):<4} durable(>=25%)={arms['durable']:<4} rest={arms['rest']:<4} "
                      f"unknown={arms['unknown']:<4} | at >=40%: durable={arms2['durable']} rest={arms2['rest']}")
            why = Counter(a[key]["info"].get("reason") for a in scope(alerts, rname) if a[key]["status"] != "ok")
            print("  unknown, by reason:", dict(why.most_common()))
            ok = [a for a in scope(alerts, rname) if a[key]["status"] == "ok"]
            if ok:
                lags = Counter(a[key]["info"]["lag"] for a in ok)
                gs = sorted(a[key]["growth"] for a in ok)
                print("  read lag in calendar days (as_of - alert day):",
                      dict(sorted(lags.items())) if len(lags) <= 12 else
                      f"min {min(lags)} median {median(a[key]['info']['lag'] for a in ok)} max {max(lags)}")
                print(f"  projected growth: min {fmt_pct(gs[0])} median {fmt_pct(median(gs))} max {fmt_pct(gs[-1])}; "
                      f"mixed-snapshot pairs {sum(1 for a in ok if a[key]['info']['mixed_snapshot'])}; "
                      f"base period already ended {sum(1 for a in ok if a[key]['info']['base_ended'])}")
    # descriptive: source disagreement on the quarter proxy (which source wins = his call)
    both = [a for a in inw if a[("Q", "fresh")]["growth"] is not None and a["finnhub_q_growth"] is not None]
    flip = sum(1 for a in both if arm_of(a[("Q", "fresh")]["growth"], BAR_PRIMARY)
               != arm_of(a["finnhub_q_growth"], BAR_PRIMARY))
    print(f"\nFinnhub vs yfinance on the quarter proxy (Finnhub has no analyst count, so it is never an arm): "
          f"{len(both)} alerts have both; {flip} land on opposite sides of the 25% line")
    # descriptive: the realized leg's coverage
    r0 = sum(1 for a in inw if a["realized_q0"] is not None)
    r1 = sum(1 for a in inw if a["realized_prior"] is not None)
    print(f"realized leg coverage (descriptive, not a condition of any arm): just-reported quarter growth "
          f"stored for {r0} alerts; prior-quarter growth stored for {r1}")
    for tid in ("A", "Q"):
        d = [a for a in inw if a[(tid, "fresh")]["arm"] == "durable"]
        full = sum(1 for a in d if a["realized_q0"] is not None and a["realized_q0"] >= REALIZED_BAR_PCT)
        print(f"  test {tid} fresh durable alerts: {len(d)}; of them realized just-reported growth >= 25%: {full}")
    for t, d in LABELLED:
        hit = [a for a in alerts if a["ticker"] == t and a["alert_date"] == d]
        if not hit:
            print(f"his labelled EP {t} {d}: not in the kept population")
        else:
            a = hit[0]
            print(f"his labelled EP {t} {d}: annual arm {a[('A', 'fresh')]['arm']} "
                  f"({fmt_pct(a[('A', 'fresh')]['growth'])}), quarter-proxy arm {a[('Q', 'fresh')]['arm']} "
                  f"({fmt_pct(a[('Q', 'fresh')]['growth'])})")
    with open(os.path.join(HERE, "arms.tsv"), "w", encoding="utf-8") as fh:
        fh.write("ticker\talert_date\tin_window\tA_fresh\tA_fresh_growth\tA_wide\tQ_fresh\tQ_fresh_growth\tQ_wide\t"
                 "settled15\tsettled30\n")
        for a in alerts:
            fh.write("\t".join(str(x) for x in (
                a["ticker"], a["alert_date"], a["in_window"], a[("A", "fresh")]["arm"], fmt_pct(a[("A", "fresh")]["growth"]),
                a[("A", "wide")]["arm"], a[("Q", "fresh")]["arm"], fmt_pct(a[("Q", "fresh")]["growth"]),
                a[("Q", "wide")]["arm"], a["settled"][W_PRIMARY], a["settled"][W_SECONDARY])) + "\n")


# ── outcomes (STAGE 2 only) ──────────────────────────────────────────────────────────────
def load_bars(close_rows):
    bars = defaultdict(list)
    for r in close_rows:
        bars[r["ticker"]].append({
            "d": _d(r["trade_date"]), "h": _f(r.get("high_price")), "l": _f(r.get("low_price")),
            "c": _f(r.get("close")),
            "split": r.get("split_from") is not None, "split_applied": _b(r.get("adjustment_applied")),
        })
    for t in bars:
        bars[t].sort(key=lambda b: b["d"])
    return bars


def outcome(tbars, alert_date, cal, cal_i, w):
    """(dict | None, reason). Reach in daily ranges: (max HIGH over sessions +1..+w minus the
    alert-day close) / (mean (high-low)/close over the 20 bars before the alert day x that close)."""
    day0 = [b for b in tbars if b["d"] == alert_date and b["c"] and b["c"] > 0]
    if not day0:
        return None, "no_alert_day_bar"
    c0 = day0[0]["c"]
    prior = [b for b in tbars if b["d"] < alert_date and b["c"] and b["c"] > 0][-ADR_WINDOW:]
    vals = [(b["h"] - b["l"]) / b["c"] for b in prior if b["h"] is not None and b["l"] is not None and b["c"]]
    if len(vals) < ADR_MIN_BARS:
        return None, "short_history"
    adr = sum(vals) / len(vals) * c0
    if adr <= 0:
        return None, "zero_range"
    end = cal[cal_i + w]
    fwd = [b for b in tbars if alert_date < b["d"] <= end and b["c"] and b["c"] > 0]
    if not fwd:
        return None, "no_forward_bars"
    span = prior + day0[:1] + fwd
    for x, y in zip(span, span[1:]):
        r = y["c"] / x["c"]
        if r >= SUSPECT_RATIO or r <= 1.0 / SUSPECT_RATIO:
            return None, "suspect_bar"
    if any(b["split"] and b["split_applied"] is False for b in span):
        return None, "unapplied_split"
    hi = max(b["h"] if b["h"] is not None else b["c"] for b in fwd)
    mc = max(b["c"] for b in fwd)
    return {"xadr": (hi - c0) / adr, "max_close_gain": mc / c0 - 1.0, "n_fwd": len(fwd)}, None


def stage2(alerts, cal, bars):
    print()
    print("=" * 96)
    print("STAGE 2 — outcomes (frozen tables)")
    print("=" * 96)
    excluded = Counter()
    for al in alerts:
        al["out"] = {}
        for w in (W_PRIMARY, W_SECONDARY):
            if not al["settled"][w]:
                continue
            o, why = outcome(bars.get(al["ticker"], []), al["alert_date"], cal, al["cal_i"], w)
            if o is None:
                excluded[(w, why)] += 1
                if why in ("suspect_bar", "unapplied_split"):
                    print(f"  excluded {al['ticker']} {al['alert_date']} window {w}: {why}")
            else:
                al["out"][w] = o
    print("settled alerts with no outcome, by (window, reason):", dict(sorted(excluded.items())))
    verdicts = {}
    for tid, ptype, _, _ in TESTS:
        for rname in ("fresh", "wide"):
            for bar_name, arm_key in (("25%", "arm"), ("40%", "arm2")):
                for w in (W_PRIMARY, W_SECONDARY):
                    judged = rname == "fresh" and arm_key == "arm" and w == W_PRIMARY
                    sub = [a for a in scope(alerts, rname) if w in a["out"]]
                    print(f"\n-- test {tid} ({ptype}) | {rname} read | bar {bar_name} | {w} sessions | "
                          f"{'JUDGED' if judged else 'reported, not judged'} --")
                    for arm in ("durable", "rest", "unknown"):
                        g = [a for a in sub if a[(tid, rname)][arm_key] == arm]
                        if not g:
                            print(f"  {arm:<8} n = 0")
                            continue
                        xs = [a["out"][w]["xadr"] for a in g]
                        mg = [a["out"][w]["max_close_gain"] for a in g]
                        r5 = sum(1 for x in xs if x >= RUNNER_XADR)
                        r8 = sum(1 for x in xs if x >= RUNNER_XADR_HI)
                        b50 = sum(1 for x in mg if x >= BIG_PCT)
                        print(f"  {arm:<8} n = {len(g):<4} reached 5 daily ranges: {r5} ({r5 / len(g) * 100:.1f}%)  "
                              f"8 ranges: {r8}  +50% close: {b50}  | median reach {median(xs):.2f} ranges, "
                              f"median best close {median(mg) * 100:+.1f}%")
                    rows = [(a[(tid, rname)][arm_key], a["out"][w]["xadr"] >= RUNNER_XADR,
                             a["alert_date"].isocalendar()[:2]) for a in sub
                            if a[(tid, rname)][arm_key] in ("durable", "rest")]
                    v = verdict(rows)
                    lf = "n/a" if v["lift"] is None else ("inf" if v["lift"] == float("inf") else f"{v['lift']:.2f}x")
                    line = (f"  durable {v['run_durable']} of {v['n_durable']} vs rest {v['run_rest']} of "
                            f"{v['n_rest']}; lift {lf}; one-sided Fisher p {v['p']:.3f}")
                    if "drop_week" in v:
                        top, ka, k1, kc, k2, klf = v["drop_week"]
                        line += f"; without ISO week {top[0]}-W{top[1]:02d}: {ka} of {k1} vs {kc} of {k2}"
                    print(line)
                    if judged:
                        verdicts[tid] = v["verdict"]
                        print(f"  >>> FROZEN VERDICT test {tid}: {v['verdict']}  (floors for a NULL "
                              f"{'met' if v['powered'] else 'NOT met'})")
                    else:
                        print(f"  (the frozen rule would read {v['verdict']} here — not a verdict)")
    print()
    print("AXIS READ (prereg 'What each outcome means'):")
    a, q = verdicts.get("A", "UNREADABLE"), verdicts.get("Q", "UNREADABLE")
    if a.startswith("SPLIT"):
        print(f"  annual test {a}: the axis goes to him with its calls; nothing ships before his sign-off.")
    elif a == "NULL" and not q.startswith("SPLIT"):
        print("  annual test NULL at the stated floors and the 2-quarter proxy shows no split: the axis dies "
              "at STEP-0; the recorder is re-evaluated for retirement (his call).")
    elif a == "NULL":
        print(f"  annual test NULL but the 2-quarter proxy reads {q}: conflict, goes to him as a table.")
    else:
        print(f"  annual test UNREADABLE (2-quarter proxy: {q}): no verdict on the axis; the recorder keeps "
              "running; re-run stage 1 monthly and stage 2 only when the NULL floors are met.")
        if q.startswith("SPLIT"):
            print("  the 2-quarter proxy split is a LEAD for him (it cannot tell growth from seasonality), "
                  "not a verdict on the axis.")
    with open(os.path.join(HERE, "outcomes.tsv"), "w", encoding="utf-8") as fh:
        fh.write("ticker\talert_date\tA_fresh\tQ_fresh\txadr15\tbest_close15\txadr30\tbest_close30\n")
        for al in alerts:
            o15, o30 = al["out"].get(W_PRIMARY), al["out"].get(W_SECONDARY)
            fh.write("\t".join(str(x) for x in (
                al["ticker"], al["alert_date"], al[("A", "fresh")]["arm"], al[("Q", "fresh")]["arm"],
                f"{o15['xadr']:.3f}" if o15 else "", f"{o15['max_close_gain']:.4f}" if o15 else "",
                f"{o30['xadr']:.3f}" if o30 else "", f"{o30['max_close_gain']:.4f}" if o30 else "")) + "\n")


# ── selftest ─────────────────────────────────────────────────────────────────────────────
def selftest():
    D = date

    def row(as_of, valid_from, end, rev, n, ptype="quarter", source="yfinance", avail=True):
        return {"ticker": "T", "as_of_date": as_of, "valid_from_date": valid_from, "period_type": ptype,
                "period_end_date": end, "revenue_avg": rev, "num_analysts_revenue": n,
                "analyst_count_available": avail, "source": source}

    alert = D(2026, 10, 6)
    q1, q2 = D(2026, 12, 31), D(2027, 3, 31)
    rows = [
        row(D(2026, 10, 5), D(2026, 8, 1), q1, 90.0, 9),    # read BEFORE the alert: as_of alone would take it
        row(D(2026, 10, 6), D(2026, 8, 1), q1, 100.0, 9),   # the honest read (same evening)
        row(D(2026, 10, 7), D(2026, 8, 1), q1, 130.0, 9),   # a later honest read: must lose to the earlier
        row(D(2026, 10, 9), D(2026, 10, 8), q1, 999.0, 9),  # valid_from AFTER the alert (new filing): excluded
        row(D(2026, 10, 6), D(2026, 8, 1), q2, 110.0, 9),
        row(D(2026, 10, 6), D(2026, 8, 1), q1, 500.0, None, source=FINNHUB, avail=False),
    ]
    read = asof_read(rows, alert)
    got = {(r["period_end_date"], r["source"]): (r["as_of_date"], r["revenue_avg"]) for r in read}
    assert got == {(q1, "yfinance"): (D(2026, 10, 6), 100.0), (q2, "yfinance"): (D(2026, 10, 6), 110.0),
                   (q1, FINNHUB): (D(2026, 10, 6), 500.0)}, got
    # a read that exists only BEFORE the alert is not known on the alert day
    assert asof_read([rows[0]], alert) == []
    # a read whose valid_from is after the alert is not known on the alert day
    assert asof_read([rows[3]], alert) == []
    # boundary days are inside the window
    assert len(asof_read([row(alert, alert, q1, 1.0, 5)], alert)) == 1

    # the n < 3 rule: 2 -> None, 3 -> kept, NULL -> None, count-not-available -> None even with a count
    assert estimate_for_scoring(row(alert, alert, q1, 1.0, 2)) is None
    assert estimate_for_scoring(row(alert, alert, q1, 1.0, 3)) is not None
    assert estimate_for_scoring(row(alert, alert, q1, 1.0, None)) is None
    assert estimate_for_scoring(row(alert, alert, q1, 1.0, 12, avail=False)) is None

    st, val, info = pick_pair(read, alert, "quarter", QUARTER_GAP_DAYS)
    assert st == "ok" and abs(val - 0.10) < 1e-9 and info["lag"] == 0 and not info["mixed_snapshot"], (st, val, info)
    assert abs(yearly_growth(val, 4) - (1.1 ** 4 - 1)) < 1e-9
    assert arm_of(yearly_growth(val, 4), BAR_PRIMARY) == "durable"
    assert arm_of(yearly_growth(0.05, 4), BAR_PRIMARY) == "rest"      # 5% a quarter = 21.6% a year
    assert arm_of(0.25, BAR_PRIMARY) == "durable"                      # exactly the bar counts

    def reason(rs, ptype="quarter", gap=QUARTER_GAP_DAYS, **kw):
        s, _, i = pick_pair(asof_read(rs, alert), alert, ptype, gap, **kw)
        return s if s == "ok" else i["reason"]

    base = lambda rev1=100.0, n1=9, rev2=110.0, n2=9, end2=q2: [  # noqa: E731
        row(alert, D(2026, 8, 1), q1, rev1, n1), row(alert, D(2026, 8, 1), end2, rev2, n2)]
    assert reason([]) == "no_estimate"
    assert reason(base(n2=2)) == "thin_coverage"                      # thin is unknown, never "rest"
    assert reason(base(n1=None, n2=None)) == "thin_coverage"
    assert reason(base(rev2=0.0)) == "zero_or_missing_forecast"       # a $0 forecast is unknown
    assert reason(base(rev2=None)) == "zero_or_missing_forecast"
    assert reason(base(end2=D(2027, 1, 10))) == "one_period_only"     # 10 days apart = the same quarter, relabelled
    assert reason(base(end2=D(2027, 9, 30))) == "bad_period_gap"      # 9 months apart = a skipped quarter
    assert reason([row(alert, D(2026, 8, 1), q1, 100.0, 9)]) == "one_period_only"
    # both quarters already ended before the alert: nothing forward
    assert reason([row(alert, D(2026, 8, 1), D(2026, 6, 30), 100.0, 9),
                   row(alert, D(2026, 8, 1), D(2026, 9, 30), 110.0, 9)]) == "one_period_only"
    # Finnhub-only coverage is unknown under the n rule
    assert reason([row(alert, D(2026, 8, 1), q1, 100.0, None, source=FINNHUB, avail=False),
                   row(alert, D(2026, 8, 1), q2, 110.0, None, source=FINNHUB, avail=False)]) == "no_estimate"
    # fresh read: a first honest read 10 days after the alert is not fresh
    late = [row(D(2026, 10, 16), D(2026, 8, 1), q1, 100.0, 9), row(D(2026, 10, 16), D(2026, 8, 1), q2, 110.0, 9)]
    assert reason(late) == "ok" and reason(late, max_lag_days=FRESH_MAX_LAG_DAYS) == "no_fresh_read"
    # annual pair: next fiscal year over this one
    ann = [row(alert, D(2026, 8, 1), D(2026, 12, 31), 1000.0, 7, ptype="annual"),
           row(alert, D(2026, 8, 1), D(2027, 12, 31), 1300.0, 7, ptype="annual")]
    st, val, _ = pick_pair(asof_read(ann, alert), alert, "annual", ANNUAL_GAP_DAYS)
    assert st == "ok" and abs(val - 0.30) < 1e-9 and reason(ann) == "no_estimate"   # annual rows never feed the quarter test

    # statistics
    assert abs(fisher_one_sided(3, 3, 0, 3) - 0.05) < 1e-12           # 1 / C(6,3)
    assert fisher_one_sided(0, 5, 0, 5) == 1.0
    assert lift(2, 10, 1, 10) == 2.0 and lift(0, 10, 0, 10) is None and lift(1, 10, 0, 10) == float("inf")
    wk = lambda i: (2026, 40 + i % 6)  # noqa: E731
    strong = ([("durable", i < 6, wk(i)) for i in range(10)] + [("rest", i < 1, wk(i)) for i in range(30)])
    assert verdict(strong)["verdict"] == "SPLIT (thin)", verdict(strong)
    one_week = ([("durable", i < 6, (2026, 40)) for i in range(10)] + [("rest", i < 1, wk(i)) for i in range(30)])
    assert verdict(one_week)["verdict"] == "UNREADABLE"               # every durable winner in one week
    flat = ([("durable", i < 4, wk(i)) for i in range(40)] + [("rest", i < 8, wk(i)) for i in range(80)])
    assert verdict(flat)["verdict"] == "NULL", verdict(flat)
    thin = ([("durable", i < 1, wk(i)) for i in range(6)] + [("rest", i < 2, wk(i)) for i in range(20)])
    assert verdict(thin)["verdict"] == "UNREADABLE"
    powered = ([("durable", i < 12, wk(i)) for i in range(40)] + [("rest", i < 6, wk(i)) for i in range(80)])
    assert verdict(powered)["verdict"] == "SPLIT", verdict(powered)

    # parsing: SET echo, footer, empty field
    got = parse_psv_lines(["SET\n", "ticker|alert_date|id\n", "AAA|2026-10-06|7\n", "BBB||8\n", "(2 rows)\n"])
    assert got == [{"ticker": "AAA", "alert_date": "2026-10-06", "id": "7"},
                   {"ticker": "BBB", "alert_date": None, "id": "8"}], got
    # population: duplicate (ticker, day) keeps the newest id; a repeat inside 21 days is dropped
    pop = [{"ticker": "AAA", "alert_date": "2026-10-06", "id": "7"}, {"ticker": "AAA", "alert_date": "2026-10-06", "id": "9"},
           {"ticker": "AAA", "alert_date": "2026-10-20", "id": "11"}, {"ticker": "AAA", "alert_date": "2026-11-20", "id": "12"}]
    kept, dup, rep = load_population(pop, D(2026, 9, 3))
    assert [(a["alert_date"]) for a in kept] == [D(2026, 10, 6), D(2026, 11, 20)] and dup == 1 and rep == 1
    assert all(a["in_window"] for a in kept)
    # an alert before the first stored day can never be judged, so it must not drop an in-window one:
    # 08-25 (before) and 09-08 (in-window) are 14 days apart -> the in-window alert stays, the earlier goes
    pop2 = [{"ticker": "BBB", "alert_date": "2026-08-25", "id": "1"}, {"ticker": "BBB", "alert_date": "2026-09-08", "id": "2"},
            {"ticker": "BBB", "alert_date": "2026-07-01", "id": "3"}]
    kept, dup, rep = load_population(pop2, D(2026, 9, 3))
    assert [(a["alert_date"], a["in_window"]) for a in kept] == [(D(2026, 7, 1), False), (D(2026, 9, 8), True)], kept
    assert rep == 1 and [a["alert_date"] for a in scope(kept, "fresh")] == [D(2026, 9, 8)] and len(scope(kept, "wide")) == 2
    # a zero close in the prior bars is skipped, never divided by
    zb = [{"d": D(2026, 9, 1) + timedelta(days=i), "h": 10.5, "l": 9.5, "c": 10.0, "split": False,
           "split_applied": None} for i in range(40)]
    zb[5] = dict(zb[5], c=0.0)
    zcal = [b["d"] for b in zb]
    assert outcome(zb, zcal[20], zcal, 20, 15)[1] is None
    # outcome: reach in daily ranges, and the suspect-bar guard
    cal = [D(2026, 9, 1) + timedelta(days=i) for i in range(40)]
    tb = [{"d": d, "h": 10.5, "l": 9.5, "c": 10.0, "split": False, "split_applied": None} for d in cal]
    tb[25] = dict(tb[25], h=16.0, c=15.0)
    o, why = outcome(tb, cal[20], cal, 20, 15)
    assert why is None and abs(o["xadr"] - 6.0) < 1e-9 and abs(o["max_close_gain"] - 0.5) < 1e-9, (o, why)
    tb[26] = dict(tb[26], c=50.0)
    assert outcome(tb, cal[20], cal, 20, 15) == (None, "suspect_bar")
    assert outcome(tb[:15], cal[20], cal, 20, 15)[1] == "no_alert_day_bar"
    print("selftest OK")


def main(argv):
    if "--selftest" in argv:
        selftest()
        return
    selftest()
    pop_rows = parse_psv("q_pop_out.txt")
    est_rows = parse_psv("q_est_out.txt")
    close_rows = parse_psv("q_closes_out.txt")
    if not est_rows:
        sys.exit("q_est_out.txt holds no rows — nothing to read")
    first_day = min(_d(r["as_of_date"]) for r in est_rows)
    alerts, raw_dupes, overlap_dropped = load_population(pop_rows, first_day)
    cal = session_calendar(close_rows)
    classify(alerts, load_estimates(est_rows))
    stage1(alerts, raw_dupes, overlap_dropped, cal, est_rows, first_day)
    if "--outcomes" in argv:
        stage2(alerts, cal, load_bars(close_rows))
    else:
        print("\n(stage 1 only — no price was read; add --outcomes for the frozen outcome tables)")


if __name__ == "__main__":
    main(sys.argv[1:])
