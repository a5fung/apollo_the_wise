#!/usr/bin/env python3
"""#333 STEP-0 — does projected revenue growth (stored consensus, known on the alert day)
split the forward TAIL of real EP alerts?

FROZEN with docs/analysis/durability_step0_prereg_2026-11-30.md, INCLUDING its amendment
of 2026-11-30 (made before any prod row was read). Every constant below is a prereg
number; change one and the prereg needs a dated amendment BEFORE the next run. Stdlib only, offline, $0. Reads three psql dumps in THIS directory:

    psql -A -F '|' -f q_pop.sql    > q_pop_out.txt
    psql -A -F '|' -f q_est.sql    > q_est_out.txt
    psql -A -F '|' -f q_closes.sql > q_closes_out.txt

Stages (run in this order, capture each to a file):
    python3 analyze.py --selftest   inline fixtures for the read rules; no file is read
    python3 analyze.py              STAGE 1, composition only: arms, coverage, read lag,
                                    how many alerts settle. Reads NO price: from
                                    q_closes_out.txt it takes the DATE column only (the
                                    session calendar). Writes arms.tsv.
    python3 analyze.py --outcomes --look first|final
                                    STAGE 2: stage 1 again, then the frozen outcome tables
                                    and the verdict lines. Writes outcomes.tsv.
                                    `first` = a test's first look, computed only when its
                                    stage-1 count shows the SPLIT floor (8 durable); a NULL
                                    is out of reach below the NULL count floors. `final` =
                                    the ONE later look, computed only for a test whose
                                    stage-1 counts meet the NULL floors (30 + 60); a test
                                    still under them on the stopping date is closed
                                    UNREADABLE with no outcome computed.
    python3 analyze.py --power      the prereg's power / NULL-rate table, enumerated from
                                    the same decision rule the verdict uses. Reads no file.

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
SAME_DAY_MAX_LAG_DAYS = 0        # [Read] JUDGED read: as_of_date == alert day (amended 2026-11-30)
LATE_MAX_LAG_DAYS = 3            # [Read] reported, not judged: reads 1-3 calendar days late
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
SUSPECT_RATIO = 3.0              # [Outcome] close-to-close x3 or /3 = a large jump: checked, never auto-dropped
REVERSAL_SESSIONS = 2            # [Outcome] a jump that gives back half (log scale) within 2 sessions = bad print
EARNINGS_FLAG_MAX_AGE_DAYS = 7   # [Read] the earnings-day proxy needs a fundamentals row this recent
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
NULL_EXCLUDE_LIFT = 2.0          # [Verdict] amended 2026-11-30: a NULL must also EXCLUDE a 2x lift:
NULL_EXCLUDE_P = 0.10            #   a durable-winner count this low shows up under 1 time in 10 at a true 2x
STOP_DATE = date(2027, 6, 30)    # [Looks] a test still under the count floors at this stage-1 count is closed UNREADABLE
FUTILITY_DATE = date(2027, 3, 31)  # [Looks] counts-only check: floors out of reach by STOP_DATE -> closed early
READS = ("same", "le3", "wide")  # judged same-day read / same-day plus 1-3 days late / any honest-window read
READ_LABEL = {"same": "same-day read", "le3": "same-day + 1-3-day-late reads", "wide": "wide read"}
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
            return "unknown", None, {"reason": "no_read_in_lag"}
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


def p_if_lift(a, n1, c, n2, rho=NULL_EXCLUDE_LIFT):
    """If the durable arm truly ran `rho` times as many winners per alert as the rest, the
    chance of seeing `a` or FEWER of the a + c winners in it. Given the winner total, each
    winner sits in the durable arm with probability rho*n1 / (rho*n1 + n2) (exact for rare
    events; the exact enumeration in --power is the check that it holds here)."""
    k = a + c
    if k == 0 or n1 == 0 or n2 == 0:
        return 1.0
    pi = rho * n1 / (rho * n1 + n2)
    return sum(comb(k, x) * pi ** x * (1.0 - pi) ** (k - x) for x in range(0, a + 1))


def decide(a, n1, c, n2, exclude_2x=True):
    """The frozen rule on the four counts, BEFORE the drop-a-week step (which needs the
    weeks and can only turn a SPLIT into something else). Returns (label, facts) with label
    'split' | 'null' | 'unreadable'. `exclude_2x=False` is the pre-amendment NULL, kept
    only so --power and the selftest can show what the amendment changed."""
    lf, p = lift(a, n1, c, n2), fisher_one_sided(a, n1, c, n2)
    px = p_if_lift(a, n1, c, n2)
    powered = n1 >= NULL_MIN_DURABLE and n2 >= NULL_MIN_REST and (a + c) >= NULL_MIN_RUNNERS
    facts = {"n_durable": n1, "n_rest": n2, "run_durable": a, "run_rest": c, "lift": lf, "p": p,
             "p_if_2x": px, "powered": powered}
    if (n1 >= SPLIT_MIN_DURABLE and a >= SPLIT_MIN_RUNNERS_DURABLE
            and lf is not None and lf >= SPLIT_MIN_LIFT and p < SPLIT_MAX_P):
        return "split", facts
    if powered and (lf is None or lf < NULL_MAX_LIFT) and (px < NULL_EXCLUDE_P or not exclude_2x):
        return "null", facts
    return "unreadable", facts


def verdict(rows):
    """rows: [(arm, runner_bool, iso_week)] for settled, known alerts. The frozen rule."""
    n1 = sum(1 for r in rows if r[0] == "durable")
    n2 = sum(1 for r in rows if r[0] == "rest")
    a = sum(1 for r in rows if r[0] == "durable" and r[1])
    c = sum(1 for r in rows if r[0] == "rest" and r[1])
    label, out = decide(a, n1, c, n2)
    powered = out["powered"]
    split = label == "split"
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
    elif label == "null":
        out["verdict"] = "NULL"
    else:
        out["verdict"] = "UNREADABLE"
    return out


def _binom_pmf(n, p):
    return [comb(n, k) * p ** k * (1.0 - p) ** (n - k) for k in range(n + 1)]


def rule_rates(n1, n2, base, true_lift, exclude_2x=True):
    """Exact chance that decide() reads split / null when the rest arm wins at `base` and the
    durable arm at base * true_lift: every (durable winners, rest winners) cell, weighted by
    its binomial probability. No drop-a-week step (it only lowers the split figure)."""
    pa, pc = _binom_pmf(n1, min(1.0, base * true_lift)), _binom_pmf(n2, base)
    s = n = 0.0
    for a, wa in enumerate(pa):
        if wa < 1e-13:
            continue
        for c, wc in enumerate(pc):
            if wc < 1e-13:
                continue
            label, _ = decide(a, n1, c, n2, exclude_2x)
            if label == "split":
                s += wa * wc
            elif label == "null":
                n += wa * wc
    return s, n


POWER_GRID = ((8, 22, 0.10), (20, 60, 0.10), (30, 60, 0.10), (30, 90, 0.10), (60, 180, 0.10),
              (90, 270, 0.10), (20, 60, 0.06), (30, 60, 0.06), (30, 90, 0.06), (60, 180, 0.06))


def power_table():
    print("Chance each verdict is read, exact binomial enumeration of decide() (no drop-a-week step:")
    print("it can only lower SPLIT). Rates are made up; base = the rest arm's winner rate.")
    print("| durable / rest | base | SPLIT: flat | 2x | 3x | 4x | NULL: flat | NULL: true 2x | NULL: true 3x "
          "| NULL at true 2x BEFORE the amendment |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    worst = 0.0
    for n1, n2, base in POWER_GRID:
        r = {lf: rule_rates(n1, n2, base, lf) for lf in (1, 2, 3, 4)}
        old = rule_rates(n1, n2, base, 2, exclude_2x=False)[1]
        worst = max(worst, r[2][1])
        print(f"| {n1} / {n2} | {base * 100:.0f}% | " + " | ".join(f"{r[lf][0] * 100:.0f}%" for lf in (1, 2, 3, 4))
              + f" | {r[1][1] * 100:.0f}% | {r[2][1] * 100:.1f}% | {r[3][1] * 100:.1f}% | {old * 100:.0f}% |")
    print(f"worst NULL rate at a true 2x lift on this grid: {worst * 100:.1f}% (target: at most 10%)")


# ── population ───────────────────────────────────────────────────────────────────────────
def load_population(rows):
    """One alert per (ticker, day), newest id. Returns (alerts, duplicate rows dropped).
    The repeat rule is NOT applied here: it runs once per test (keep_for), because each
    test has its own first stored day."""
    seen = {}
    for r in rows:
        k = (r["ticker"], _d(r["alert_date"]))
        if k not in seen or int(r["id"]) > int(seen[k]["id"]):
            seen[k] = r
    alerts = []
    for (t, d) in sorted(seen):
        r = seen[(t, d)]
        alerts.append({"ticker": t, "alert_date": d, "scope": {},
                       "gap_pct": _f(r.get("gap_pct")),
                       "score_tier": r.get("score_tier"), "judge_tier": r.get("judge_tier"),
                       "catalyst_type": r.get("catalyst_type"),
                       "realized_q0": _f(r.get("realized_q0_yoy_pct")),
                       "realized_prior": _f(r.get("prior_sales_yoy_pct")),
                       "prior_flag_date": _d(r.get("prior_flag_date")),
                       "prior_next_earnings": _d(r.get("prior_next_earnings_date"))})
    return alerts, len(rows) - len(seen)


def keep_for(alerts, first_day):
    """The repeat rule for ONE test. `first_day` = that test's first stored estimate day
    (None = nothing stored). Returns ({(ticker, day): 'judged' | 'early'}, repeats dropped).
    'judged' = on/after first_day: the only alerts a same-day table, its unknown arm or a
    verdict may hold. 'early' = before it: wide-read tables only. Judged alerts go through
    the repeat rule first, so an alert this test can never judge cannot drop one it can."""
    keys = sorted((a["ticker"], a["alert_date"]) for a in alerts)
    core = [k for k in keys if first_day is not None and k[1] >= first_day]
    pre = [k for k in keys if first_day is None or k[1] < first_day]
    kept, out, dropped = {}, {}, 0
    for group, tag in ((core, "judged"), (pre, "early")):
        for (t, d) in group:
            if any(abs((d - x).days) <= OVERLAP_CAL_DAYS for x in kept.get(t, [])):
                dropped += 1
                continue
            kept.setdefault(t, []).append(d)
            out[(t, d)] = tag
    return out, dropped


def first_stored_days(est_rows):
    """Per period type, the first as_of_date of the source of record. Annual rows start
    later than quarter rows, so each test gets its own window."""
    out = {}
    for r in est_rows:
        if r["source"] != SOURCE_OF_RECORD or not r["as_of_date"]:
            continue
        d = _d(r["as_of_date"])
        if r["period_type"] not in out or d < out[r["period_type"]]:
            out[r["period_type"]] = d
    return out


def scope(alerts, tid, rname):
    """Same-day and 1-3-day-late tables hold this test's judged alerts only; wide-read
    tables add its early ones."""
    ok = ("judged",) if rname != "wide" else ("judged", "early")
    return [a for a in alerts if a["scope"].get(tid) in ok]


def session_calendar(close_rows):
    """Sessions = dates on which at least a fifth of the busiest day's tickers have a bar.
    Reads the DATE column only."""
    per = Counter(r["trade_date"][:10] for r in close_rows)
    if not per:
        return []
    floor = max(5, 0.2 * max(per.values()))
    return sorted(date.fromisoformat(d) for d, n in per.items() if n >= floor)


def classify(alerts, est):
    lag_of = {"same": SAME_DAY_MAX_LAG_DAYS, "le3": LATE_MAX_LAG_DAYS, "wide": None}
    for al in alerts:
        read = asof_read(est.get(al["ticker"], []), al["alert_date"])
        al["n_read_rows"] = len(read)
        for tid, ptype, gap, ppy in TESTS:
            for rname in READS:
                st, val, info = pick_pair(read, al["alert_date"], ptype, gap, max_lag_days=lag_of[rname])
                g = yearly_growth(val, ppy) if st == "ok" else None
                al[(tid, rname)] = {"status": st, "growth": g, "info": info,
                                    "arm": arm_of(g, BAR_PRIMARY) if g is not None else "unknown",
                                    "arm2": arm_of(g, BAR_SECONDARY) if g is not None else "unknown"}
            # first usable read came 1-3 days late (no same-day pair): reported, never judged
            al[(tid, "late_only")] = al[(tid, "same")]["status"] != "ok" and al[(tid, "le3")]["status"] == "ok"
        st, val, _ = pick_pair(read, al["alert_date"], "quarter", QUARTER_GAP_DAYS, source=FINNHUB,
                               apply_n_rule=False, max_lag_days=SAME_DAY_MAX_LAG_DAYS)
        al["finnhub_q_growth"] = yearly_growth(val, 4) if st == "ok" else None


def earnings_status(al, cal):
    """'earnings' | 'non_earnings' | 'unknown' — a PROXY from stored rows (the live
    is_earnings_day lookup is never persisted). earnings = a just-reported-quarter growth
    row exists (written only for earnings-day alerts), or the newest fundamentals row dated
    before the alert put the next earnings date on the alert day or the session before it
    (an after-close report). non_earnings needs that row to be at most 7 calendar days old
    with an earnings date on/after its own date. Anything else is unknown, never non-earnings."""
    if al["realized_q0"] is not None:
        return "earnings"
    ned, fd, i = al["prior_next_earnings"], al["prior_flag_date"], al.get("cal_i")
    if ned is None or fd is None or i is None or i == 0:
        return "unknown"
    if cal[i - 1] <= ned <= al["alert_date"]:
        return "earnings"
    if (al["alert_date"] - fd).days > EARNINGS_FLAG_MAX_AGE_DAYS or ned < fd:
        return "unknown"
    return "non_earnings"


def weekdays_between(d0, d1):
    """Weekdays after d0 up to and including d1 (an upper count of sessions; holidays ignored)."""
    n, d = 0, d0
    while d < d1:
        d += timedelta(days=1)
        n += d.weekday() < 5
    return n


def look_counts(alerts, tid):
    """Settled, same-day-read alerts per arm: what the look gate reads. Counts only."""
    sub = [a for a in scope(alerts, tid, "same") if a["settled"][W_PRIMARY]]
    arms = Counter(a[(tid, "same")]["arm"] for a in sub)
    return arms["durable"], arms["rest"]


def floors_met(alerts, tid):
    n1, n2 = look_counts(alerts, tid)
    return n1 >= NULL_MIN_DURABLE and n2 >= NULL_MIN_REST


def fmt_pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def stage1(alerts, raw_dupes, drops, cal, est_rows, first_days):
    print("=" * 96)
    print("STAGE 1 — composition only (no price read)")
    print("=" * 96)
    print(f"population: {len(alerts)} alerts, one per (ticker, day); {raw_dupes} duplicate rows dropped")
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
        al["earn"] = earnings_status(al, cal)
    print(f"alerts whose day is not a session: {sum(1 for a in alerts if a['cal_i'] is None)}")
    print(f"alerts with any honest-window row: {sum(1 for a in alerts if a['n_read_rows'])}")
    for tid, ptype, _, _ in TESTS:
        fd = first_days.get(ptype)
        judged = scope(alerts, tid, "same")
        print(f"\n== test {tid} ({ptype} forecasts) ==")
        print(f"SCOPE: first stored {ptype} day of {SOURCE_OF_RECORD} = {fd}. JUDGED alerts (on/after it, after the "
              f"{OVERLAP_CAL_DAYS}-day repeat rule) = {len(judged)}; earlier alerts kept for the wide read only = "
              f"{len(scope(alerts, tid, 'wide')) - len(judged)}; repeats dropped = {drops[tid]}")
        for w in (W_PRIMARY, W_SECONDARY, 60):
            n = sum(1 for a in judged if a["cal_i"] is not None and a["cal_i"] + w <= len(cal) - 1)
            print(f"judged alerts with {w} forward sessions in the calendar: {n}")
        en = Counter(a["earn"] for a in judged)
        print(f"earnings-day proxy on judged alerts: earnings {en['earnings']}, non-earnings {en['non_earnings']}, "
              f"unknown {en['unknown']} (unknown is its own line, never non-earnings)")
        for rname in READS:
            key = (tid, rname)
            print(f"\n-- test {tid}, {READ_LABEL[rname]}{' (JUDGED)' if rname == 'same' else ' (reported, not judged)'} --")
            for label, pred in (("all alerts", lambda a: True),
                                (f"settled {W_PRIMARY} sessions", lambda a: a["settled"][W_PRIMARY]),
                                (f"settled {W_SECONDARY} sessions", lambda a: a["settled"][W_SECONDARY])):
                sub = [a for a in scope(alerts, tid, rname) if pred(a)]
                arms = Counter(a[key]["arm"] for a in sub)
                arms2 = Counter(a[key]["arm2"] for a in sub)
                print(f"  {label:<22} n={len(sub):<4} durable(>=25%)={arms['durable']:<4} rest={arms['rest']:<4} "
                      f"unknown={arms['unknown']:<4} | at >=40%: durable={arms2['durable']} rest={arms2['rest']}")
            why = Counter(a[key]["info"].get("reason") for a in scope(alerts, tid, rname) if a[key]["status"] != "ok")
            print("  unknown, by reason:", dict(why.most_common()))
            ok = [a for a in scope(alerts, tid, rname) if a[key]["status"] == "ok"]
            if ok:
                lags = Counter(a[key]["info"]["lag"] for a in ok)
                gs = sorted(a[key]["growth"] for a in ok)
                print("  read lag in calendar days (as_of - alert day):",
                      dict(sorted(lags.items())) if len(lags) <= 12 else
                      f"min {min(lags)} median {median(a[key]['info']['lag'] for a in ok)} max {max(lags)}")
                print(f"  projected growth: min {fmt_pct(gs[0])} median {fmt_pct(median(gs))} max {fmt_pct(gs[-1])}; "
                      f"mixed-snapshot pairs {sum(1 for a in ok if a[key]['info']['mixed_snapshot'])}; "
                      f"base period already ended {sum(1 for a in ok if a[key]['info']['base_ended'])}")
        late = [a for a in judged if a[(tid, "late_only")]]
        print(f"\n  alerts whose first usable read came 1-3 days late (no same-day pair): {len(late)} "
              f"— unknown in the judged table, shown in the late-read table only")
        # the look gate: counts only
        n1, n2 = look_counts(alerts, tid)
        met = n1 >= NULL_MIN_DURABLE and n2 >= NULL_MIN_REST
        print(f"\n  LOOK GATE test {tid}: settled same-day durable {n1}, rest {n2}. First look (needs "
              f"{SPLIT_MIN_DURABLE} durable): {'open' if n1 >= SPLIT_MIN_DURABLE else 'NOT open'}. Final look (needs "
              f"{NULL_MIN_DURABLE} durable + {NULL_MIN_REST} rest): {'DUE' if met else 'not due'}. Each is taken "
              f"once; check the prereg's look ledger before running stage 2.")
        if cal and fd is not None and not met:
            last = cal[-1]
            done = sum(1 for d in cal if d >= fd) - W_PRIMARY
            left = weekdays_between(last, STOP_DATE)
            if done > 0:
                p1, p2 = n1 + n1 / done * left, n2 + n2 / done * left
                print(f"  projection (straight line, counts only): {n1} durable and {n2} rest from {done} settled "
                      f"sessions; about {left} more by {STOP_DATE} -> about {p1:.0f} durable, {p2:.0f} rest")
                if last >= STOP_DATE:
                    print(f"  >>> test {tid} CLOSED UNREADABLE on the stopping date {STOP_DATE}: no stage 2. The recorder "
                          f"question goes to him with these counts.")
                elif last >= FUTILITY_DATE and (p1 < NULL_MIN_DURABLE or p2 < NULL_MIN_REST):
                    print(f"  >>> test {tid} CLOSED UNREADABLE early (on/after {FUTILITY_DATE} the floors are out of "
                          f"reach by {STOP_DATE}): no stage 2. The recorder question goes to him with these counts.")
            else:
                print(f"  projection: fewer than {W_PRIMARY + 1} sessions since the first stored day — nothing settled yet")
    # descriptive: source disagreement on the quarter proxy (which source wins = his call)
    inw = scope(alerts, "Q", "same")
    both = [a for a in inw if a[("Q", "same")]["growth"] is not None and a["finnhub_q_growth"] is not None]
    flip = sum(1 for a in both if arm_of(a[("Q", "same")]["growth"], BAR_PRIMARY)
               != arm_of(a["finnhub_q_growth"], BAR_PRIMARY))
    print(f"\nFinnhub vs yfinance on the quarter proxy, same-day reads (Finnhub has no analyst count, so it is "
          f"never an arm): {len(both)} alerts have both; {flip} land on opposite sides of the 25% line")
    # descriptive: the realized leg's coverage
    r0 = sum(1 for a in inw if a["realized_q0"] is not None)
    r1 = sum(1 for a in inw if a["realized_prior"] is not None)
    print(f"realized leg coverage (descriptive, not a condition of any arm): just-reported quarter growth "
          f"stored for {r0} alerts; prior-quarter growth stored for {r1}")
    for tid in ("A", "Q"):
        d = [a for a in scope(alerts, tid, "same") if a[(tid, "same")]["arm"] == "durable"]
        full = sum(1 for a in d if a["realized_q0"] is not None and a["realized_q0"] >= REALIZED_BAR_PCT)
        print(f"  test {tid} same-day durable alerts: {len(d)}; of them realized just-reported growth >= 25%: {full}")
    for t, d in LABELLED:
        hit = [a for a in alerts if a["ticker"] == t and a["alert_date"] == d]
        if not hit:
            print(f"his labelled EP {t} {d}: not in the pulled population")
        else:
            a = hit[0]
            print(f"his labelled EP {t} {d}: annual arm {a[('A', 'same')]['arm']} "
                  f"({fmt_pct(a[('A', 'same')]['growth'])}, scope {a['scope'].get('A')}), quarter-proxy arm "
                  f"{a[('Q', 'same')]['arm']} ({fmt_pct(a[('Q', 'same')]['growth'])}, scope {a['scope'].get('Q')})")
    with open(os.path.join(HERE, "arms.tsv"), "w", encoding="utf-8") as fh:
        fh.write("ticker\talert_date\tA_scope\tA_same\tA_same_growth\tA_le3\tA_wide\tQ_scope\tQ_same\tQ_same_growth\t"
                 "Q_le3\tQ_wide\tearnings_proxy\tsettled15\tsettled30\n")
        for a in alerts:
            fh.write("\t".join(str(x) for x in (
                a["ticker"], a["alert_date"],
                a["scope"].get("A"), a[("A", "same")]["arm"], fmt_pct(a[("A", "same")]["growth"]),
                a[("A", "le3")]["arm"], a[("A", "wide")]["arm"],
                a["scope"].get("Q"), a[("Q", "same")]["arm"], fmt_pct(a[("Q", "same")]["growth"]),
                a[("Q", "le3")]["arm"], a[("Q", "wide")]["arm"],
                a["earn"], a["settled"][W_PRIMARY], a["settled"][W_SECONDARY])) + "\n")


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
    alert-day close) / (mean (high-low)/close over the 20 bars before the alert day x that close).

    A close that triples or thirds against the bar before it is a LARGE JUMP. It removes the
    alert only when it is not a real move: the jump bar carries a split row ('split_jump'), or
    within the next 2 sessions a close gives back at least half of it on a log scale
    ('reversed_jump', a bad print). Any other large jump COUNTS and comes back in o['jumps']
    so stage 2 can list it. A split row marked not applied anywhere in the span still excludes."""
    valid = [b for b in tbars if b["c"] and b["c"] > 0]
    day0 = [b for b in valid if b["d"] == alert_date]
    if not day0:
        return None, "no_alert_day_bar"
    c0 = day0[0]["c"]
    prior = [b for b in valid if b["d"] < alert_date][-ADR_WINDOW:]
    vals = [(b["h"] - b["l"]) / b["c"] for b in prior if b["h"] is not None and b["l"] is not None]
    if len(vals) < ADR_MIN_BARS:
        return None, "short_history"
    adr = sum(vals) / len(vals) * c0
    if adr <= 0:
        return None, "zero_range"
    end = cal[cal_i + w]
    fwd = [b for b in valid if alert_date < b["d"] <= end]
    if not fwd:
        return None, "no_forward_bars"
    span = prior + day0[:1] + fwd
    if any(b["split"] and b["split_applied"] is False for b in span):
        return None, "unapplied_split"
    after_span = [b for b in valid if b["d"] > span[-1]["d"]]      # read ONLY to check a late jump
    jumps = []
    for j in range(len(span) - 1):
        x, y = span[j], span[j + 1]
        r = y["c"] / x["c"]
        if not (r >= SUSPECT_RATIO or r <= 1.0 / SUSPECT_RATIO):
            continue
        if y["split"]:
            return None, "split_jump"
        nxt = (span[j + 2:] + after_span)[:REVERSAL_SESSIONS]
        mid = (x["c"] * y["c"]) ** 0.5
        if any((z["c"] <= mid) if r > 1 else (z["c"] >= mid) for z in nxt):
            return None, "reversed_jump"
        jumps.append({"d": y["d"], "ratio": r, "checked": len(nxt)})
    hi = max(b["h"] if b["h"] is not None else b["c"] for b in fwd)
    mc = max(b["c"] for b in fwd)
    return {"xadr": (hi - c0) / adr, "max_close_gain": mc / c0 - 1.0, "n_fwd": len(fwd), "jumps": jumps}, None


def _verdict_line(v):
    lf = "n/a" if v["lift"] is None else ("inf" if v["lift"] == float("inf") else f"{v['lift']:.2f}x")
    line = (f"durable {v['run_durable']} of {v['n_durable']} vs rest {v['run_rest']} of {v['n_rest']}; lift {lf}; "
            f"one-sided Fisher p {v['p']:.3f}; chance of a durable count this low at a true 2x lift {v['p_if_2x']:.3f}")
    if "drop_week" in v:
        top, ka, k1, kc, k2, _ = v["drop_week"]
        line += f"; without ISO week {top[0]}-W{top[1]:02d}: {ka} of {k1} vs {kc} of {k2}"
    return line


def _rows_for(sub, tid, rname, arm_key, w):
    return [(a[(tid, rname)][arm_key], a["out"][w]["xadr"] >= RUNNER_XADR, a["alert_date"].isocalendar()[:2])
            for a in sub if a[(tid, rname)][arm_key] in ("durable", "rest")]


def stage2(alerts, cal, bars, look, only):
    print()
    print("=" * 96)
    print(f"STAGE 2 — outcomes (frozen tables) — look: {look}")
    print("=" * 96)
    last = cal[-1] if cal else None
    looked = []
    for tid, _, _, _ in TESTS:
        if tid != only:
            print(f"test {tid}: not looked at on this run (--test {only}); its looks are its own")
            continue
        n1, n2 = look_counts(alerts, tid)
        met = floors_met(alerts, tid)
        if look == "first" and n1 < SPLIT_MIN_DURABLE:
            print(f"test {tid}: UNREADABLE BY COUNT (settled same-day durable {n1}, under the SPLIT floor of "
                  f"{SPLIT_MIN_DURABLE}; rest {n2}): no outcome computed. Its first look stays unused, for the first "
                  f"monthly count that shows {SPLIT_MIN_DURABLE} durable.")
        elif look == "first":
            looked.append(tid)
            print(f"test {tid}: FIRST look (settled same-day durable {n1}, rest {n2}). "
                  + ("The NULL count floors are already met, so THIS is its one final look: a NULL can be read."
                     if met else "Under the NULL count floors: SPLIT or UNREADABLE only, a NULL is out of reach."))
        elif met:
            looked.append(tid)
            print(f"test {tid}: FINAL look (settled same-day durable {n1}, rest {n2}; floors met). "
                  f"This is its last stage-2 read; write it in the prereg's look ledger.")
        elif last is not None and last >= STOP_DATE:
            print(f"test {tid}: CLOSED UNREADABLE on the stopping date {STOP_DATE} (durable {n1}, rest {n2}): "
                  f"no price table. The recorder question goes to him with these counts.")
        else:
            print(f"test {tid}: floors not met (durable {n1}, rest {n2}) — no price table on this run.")
    if not looked:
        print("no test is due a look: no outcome was computed")
        return
    excluded, listed = Counter(), []
    need = [a for a in alerts if any(a["scope"].get(t) for t in looked)]
    for al in alerts:
        al["out"] = {}
    for al in need:
        for w in (W_PRIMARY, W_SECONDARY):
            if not al["settled"][w]:
                continue
            o, why = outcome(bars.get(al["ticker"], []), al["alert_date"], cal, al["cal_i"], w)
            if o is None:
                excluded[(w, why)] += 1
                if why in ("split_jump", "reversed_jump", "unapplied_split"):
                    print(f"  excluded {al['ticker']} {al['alert_date']} window {w}: {why}")
            else:
                al["out"][w] = o
                for j in o["jumps"]:
                    listed.append((al["ticker"], al["alert_date"], w, j, o["xadr"] >= RUNNER_XADR))
    print("settled alerts with no outcome, by (window, reason):", dict(sorted(excluded.items())))
    print(f"large jumps that COUNT (close x{SUSPECT_RATIO:g} or /{SUSPECT_RATIO:g} against the bar before, no split row, "
          f"not reversed within {REVERSAL_SESSIONS} sessions): {len(listed)}")
    for t, d, w, j, run in listed:
        print(f"  counted {t} alert {d} window {w}: bar {j['d']} closed x{j['ratio']:.2f}; later sessions checked "
              f"{j['checked']} of {REVERSAL_SESSIONS}{' (UNVERIFIED: no later bar)' if j['checked'] == 0 else ''}; "
              f"big winner: {'yes' if run else 'no'}")
    verdicts = {}
    for tid, ptype, _, _ in TESTS:
        if tid not in looked:
            continue
        for rname in READS:
            for bar_name, arm_key in (("25%", "arm"), ("40%", "arm2")):
                for w in (W_PRIMARY, W_SECONDARY):
                    judged = rname == "same" and arm_key == "arm" and w == W_PRIMARY
                    sub = [a for a in scope(alerts, tid, rname) if w in a["out"]]
                    print(f"\n-- test {tid} ({ptype}) | {READ_LABEL[rname]} | bar {bar_name} | {w} sessions | "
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
                    v = verdict(_rows_for(sub, tid, rname, arm_key, w))
                    print("  " + _verdict_line(v))
                    if not judged:
                        print(f"  (the frozen rule would read {v['verdict']} here — not a verdict)")
                        continue
                    verdicts[tid] = v["verdict"]
                    print(f"  >>> FROZEN VERDICT test {tid}: {v['verdict']}  (floors for a NULL "
                          f"{'met' if v['powered'] else 'NOT met'})")
                    # unjudged lines beside the verdict
                    en = Counter(a["earn"] for a in sub if a[(tid, rname)][arm_key] in ("durable", "rest"))
                    print(f"  unjudged — earnings-day proxy among the known alerts: earnings {en['earnings']}, "
                          f"non-earnings {en['non_earnings']}, unknown {en['unknown']}")
                    for name in ("non_earnings", "earnings", "unknown"):
                        ve = verdict(_rows_for([a for a in sub if a["earn"] == name], tid, rname, arm_key, w))
                        print(f"  unjudged — {name.replace('_', '-')} alerts only: {_verdict_line(ve)} -> the frozen rule "
                              f"would read {ve['verdict']} (not a verdict)")
                    lo = [a for a in sub if a[(tid, "late_only")]]
                    vl = verdict(_rows_for(lo, tid, "le3", arm_key, w))
                    print(f"  unjudged — alerts read 1-3 days late only (unknown above): {_verdict_line(vl)}")
    print()
    print("AXIS READ (prereg 'What each outcome means'):")
    a, q = verdicts.get("A"), verdicts.get("Q")
    qs = q or "not looked at on this run"
    if a is None:
        print(f"  annual test not looked at on this run (2-quarter proxy: {qs}): no verdict on the axis from this run.")
    elif a.startswith("SPLIT") and "thin" in a.lower():
        print(f"  annual test {a}: a first-look SPLIT is a LEAD only (prereg); the axis is not sent to him on it. "
              "The test's final look at the NULL floors decides.")
    elif a.startswith("SPLIT"):
        print(f"  annual test {a}: the axis goes to him with its calls; nothing ships before his sign-off.")
    elif a == "NULL" and not (q or "").startswith("SPLIT"):
        print(f"  annual test NULL at the stated floors with a 2x lift excluded (2-quarter proxy: {qs}): the axis "
              "dies at STEP-0; the recorder is re-evaluated for retirement (his call).")
    elif a == "NULL":
        print(f"  annual test NULL but the 2-quarter proxy reads {q}: conflict, goes to him as a table.")
    else:
        print(f"  annual test UNREADABLE (2-quarter proxy: {qs}): no verdict on the axis; the recorder keeps running. "
              f"Stage 1 (counts only) monthly; ONE final stage-2 look per test, at the first count that shows "
              f"{NULL_MIN_DURABLE} durable + {NULL_MIN_REST} rest settled; a test still under them at the "
              f"{STOP_DATE} count is closed UNREADABLE and the recorder question goes to him with the count.")
    if (q or "").startswith("SPLIT") and not (a or "").startswith("SPLIT"):
        print("  the 2-quarter proxy split is a LEAD for him (it cannot tell growth from seasonality), "
              "not a verdict on the axis.")
    with open(os.path.join(HERE, "outcomes.tsv"), "w", encoding="utf-8") as fh:
        fh.write("ticker\talert_date\tA_same\tQ_same\txadr15\tbest_close15\txadr30\tbest_close30\n")
        for al in need:
            o15, o30 = al["out"].get(W_PRIMARY), al["out"].get(W_SECONDARY)
            fh.write("\t".join(str(x) for x in (
                al["ticker"], al["alert_date"],
                al[("A", "same")]["arm"] if "A" in looked else "not_looked",
                al[("Q", "same")]["arm"] if "Q" in looked else "not_looked",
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
    # JUDGED read = same day only. A first read one day late is not judged; it is in the late table.
    assert reason(base(), max_lag_days=SAME_DAY_MAX_LAG_DAYS) == "ok"
    for lag_days, same, le3 in ((1, "no_read_in_lag", "ok"), (3, "no_read_in_lag", "ok"),
                                (4, "no_read_in_lag", "no_read_in_lag"), (10, "no_read_in_lag", "no_read_in_lag")):
        d = alert + timedelta(days=lag_days)
        late = [row(d, D(2026, 8, 1), q1, 100.0, 9), row(d, D(2026, 8, 1), q2, 110.0, 9)]
        assert reason(late) == "ok"
        assert reason(late, max_lag_days=SAME_DAY_MAX_LAG_DAYS) == same, lag_days
        assert reason(late, max_lag_days=LATE_MAX_LAG_DAYS) == le3, lag_days
    # one period read the same day, the other first read a day later: no same-day pair
    mixed = [row(alert, D(2026, 8, 1), q1, 100.0, 9), row(alert + timedelta(days=1), D(2026, 8, 1), q2, 110.0, 9)]
    assert reason(mixed, max_lag_days=SAME_DAY_MAX_LAG_DAYS) == "one_period_only"
    assert reason(mixed, max_lag_days=LATE_MAX_LAG_DAYS) == "ok"
    al = {"ticker": "T", "alert_date": alert}
    classify([al], {"T": mixed})
    assert al[("Q", "same")]["arm"] == "unknown" and al[("Q", "le3")]["arm"] == "durable" and al[("Q", "late_only")]
    al = {"ticker": "T", "alert_date": alert}
    classify([al], {"T": base()})
    assert al[("Q", "same")]["arm"] == "durable" and not al[("Q", "late_only")]
    # annual pair: next fiscal year over this one
    ann = [row(alert, D(2026, 8, 1), D(2026, 12, 31), 1000.0, 7, ptype="annual"),
           row(alert, D(2026, 8, 1), D(2027, 12, 31), 1300.0, 7, ptype="annual")]
    st, val, _ = pick_pair(asof_read(ann, alert), alert, "annual", ANNUAL_GAP_DAYS)
    assert st == "ok" and abs(val - 0.30) < 1e-9 and reason(ann) == "no_estimate"   # annual rows never feed the quarter test

    # statistics
    assert abs(fisher_one_sided(3, 3, 0, 3) - 0.05) < 1e-12           # 1 / C(6,3)
    assert fisher_one_sided(0, 5, 0, 5) == 1.0
    assert lift(2, 10, 1, 10) == 2.0 and lift(0, 10, 0, 10) is None and lift(1, 10, 0, 10) == float("inf")
    # the 2x-exclusion number: 30 durable / 60 rest -> each winner is durable with chance 1/2 at a true 2x
    assert abs(p_if_lift(2, 30, 8, 60) - 56 / 1024) < 1e-12 and abs(p_if_lift(3, 30, 7, 60) - 176 / 1024) < 1e-12
    assert p_if_lift(0, 30, 0, 60) == 1.0
    wk = lambda i: (2026, 40 + i % 6)  # noqa: E731
    strong = ([("durable", i < 6, wk(i)) for i in range(10)] + [("rest", i < 1, wk(i)) for i in range(30)])
    assert verdict(strong)["verdict"] == "SPLIT (thin)", verdict(strong)
    one_week = ([("durable", i < 6, (2026, 40)) for i in range(10)] + [("rest", i < 1, wk(i)) for i in range(30)])
    assert verdict(one_week)["verdict"] == "UNREADABLE"               # every durable winner in one week
    # a flat reading at the floors does NOT exclude 2x any more: 4 of 40 vs 8 of 80 was a NULL before the amendment
    flat = ([("durable", i < 4, wk(i)) for i in range(40)] + [("rest", i < 8, wk(i)) for i in range(80)])
    assert verdict(flat)["verdict"] == "UNREADABLE" and decide(4, 40, 8, 80, exclude_2x=False)[0] == "null", verdict(flat)
    # the same flat reading on three times the alerts does exclude 2x
    big_flat = ([("durable", i < 9, wk(i)) for i in range(90)] + [("rest", i < 27, wk(i)) for i in range(270)])
    assert verdict(big_flat)["verdict"] == "NULL", verdict(big_flat)
    # a durable arm far under the rest reads NULL at the floors
    low = ([("durable", i < 1, wk(i)) for i in range(30)] + [("rest", i < 10, wk(i)) for i in range(60)])
    assert verdict(low)["verdict"] == "NULL", verdict(low)
    thin = ([("durable", i < 1, wk(i)) for i in range(6)] + [("rest", i < 2, wk(i)) for i in range(20)])
    assert verdict(thin)["verdict"] == "UNREADABLE"
    powered = ([("durable", i < 12, wk(i)) for i in range(40)] + [("rest", i < 6, wk(i)) for i in range(80)])
    assert verdict(powered)["verdict"] == "SPLIT", verdict(powered)
    # the enumerator reproduces the reviewer's numbers for the PRE-amendment rule ...
    old = lambda n1, n2, b, lf: rule_rates(n1, n2, b, lf, exclude_2x=False)[1]  # noqa: E731
    assert abs(old(30, 60, 0.10, 2) - 0.22) < 0.01 and abs(old(30, 90, 0.10, 2) - 0.24) < 0.01
    assert abs(old(30, 60, 0.10, 1) - 0.32) < 0.01 and abs(old(30, 90, 0.10, 1) - 0.58) < 0.01
    assert abs(old(30, 90, 0.06, 1) - 0.14) < 0.01
    # ... and under the amended rule a real 2x reads NULL at most 1 time in 10
    # (also off the table's grid: other arm shares, and winner rates from 3% to 15%)
    for n1, n2 in ((30, 60), (30, 90), (60, 60), (90, 60), (30, 150)):
        for b in (0.03, 0.06, 0.10, 0.15):
            assert rule_rates(n1, n2, b, 2)[1] <= 0.10, (n1, n2, b)

    # parsing: SET echo, footer, empty field
    got = parse_psv_lines(["SET\n", "ticker|alert_date|id\n", "AAA|2026-10-06|7\n", "BBB||8\n", "(2 rows)\n"])
    assert got == [{"ticker": "AAA", "alert_date": "2026-10-06", "id": "7"},
                   {"ticker": "BBB", "alert_date": None, "id": "8"}], got
    # population: duplicate (ticker, day) keeps the newest id; a repeat inside 21 days is dropped
    pop = [{"ticker": "AAA", "alert_date": "2026-10-06", "id": "7"}, {"ticker": "AAA", "alert_date": "2026-10-06", "id": "9"},
           {"ticker": "AAA", "alert_date": "2026-10-20", "id": "11"}, {"ticker": "AAA", "alert_date": "2026-11-20", "id": "12"}]
    alerts, dup = load_population(pop)
    assert dup == 1 and len(alerts) == 3
    kq, rep = keep_for(alerts, D(2026, 9, 3))
    assert kq == {("AAA", D(2026, 10, 6)): "judged", ("AAA", D(2026, 11, 20)): "judged"} and rep == 1
    # PER-TEST first day: annual rows start 10-19, so for the annual test 10-06 is 'early' and must not
    # drop the 10-20 alert it can judge; the quarter test (from 09-03) keeps 10-06 and drops 10-20
    ka, rep = keep_for(alerts, D(2026, 10, 19))
    assert ka == {("AAA", D(2026, 10, 20)): "judged", ("AAA", D(2026, 11, 20)): "judged"} and rep == 1, ka
    for a in alerts:
        a["scope"] = {"A": ka.get((a["ticker"], a["alert_date"])), "Q": kq.get((a["ticker"], a["alert_date"]))}
    assert [a["alert_date"] for a in scope(alerts, "A", "same")] == [D(2026, 10, 20), D(2026, 11, 20)]
    assert [a["alert_date"] for a in scope(alerts, "Q", "same")] == [D(2026, 10, 6), D(2026, 11, 20)]
    # an alert before the first stored day can never be judged, so it must not drop an in-window one:
    # 08-25 (before) and 09-08 (in-window) are 14 days apart -> the in-window alert stays, the earlier goes
    pop2 = [{"ticker": "BBB", "alert_date": "2026-08-25", "id": "1"}, {"ticker": "BBB", "alert_date": "2026-09-08", "id": "2"},
            {"ticker": "BBB", "alert_date": "2026-07-01", "id": "3"}]
    alerts2, _ = load_population(pop2)
    k2, rep = keep_for(alerts2, D(2026, 9, 3))
    assert k2 == {("BBB", D(2026, 7, 1)): "early", ("BBB", D(2026, 9, 8)): "judged"} and rep == 1, k2
    # nothing stored for a period type: every alert is 'early', none judged
    k3, _ = keep_for(alerts2, None)
    assert set(k3.values()) == {"early"}
    est_rows = [{"source": "yfinance", "period_type": "quarter", "as_of_date": "2026-09-03"},
                {"source": "yfinance", "period_type": "annual", "as_of_date": "2026-10-19"},
                {"source": FINNHUB, "period_type": "annual", "as_of_date": "2026-08-01"}]
    assert first_stored_days(est_rows) == {"quarter": D(2026, 9, 3), "annual": D(2026, 10, 19)}

    # earnings-day proxy: unknown is never non-earnings
    ecal = [D(2026, 10, 1), D(2026, 10, 2), D(2026, 10, 5), D(2026, 10, 6)]
    e = lambda q0=None, fd=None, ned=None: earnings_status(  # noqa: E731
        {"realized_q0": q0, "prior_flag_date": fd, "prior_next_earnings": ned, "alert_date": alert, "cal_i": 3}, ecal)
    assert e() == "unknown" and e(q0=31.0) == "earnings"
    assert e(fd=D(2026, 10, 5), ned=D(2026, 10, 5)) == "earnings"     # after the close the session before
    assert e(fd=D(2026, 10, 5), ned=D(2026, 10, 6)) == "earnings"
    assert e(fd=D(2026, 10, 5), ned=D(2026, 11, 4)) == "non_earnings"
    assert e(fd=D(2026, 9, 1), ned=D(2026, 11, 4)) == "unknown"       # fundamentals row too old
    assert e(fd=D(2026, 10, 5), ned=D(2026, 7, 30)) == "unknown"      # a stale past earnings date

    # a zero close in the prior bars is skipped, never divided by
    zb = [{"d": D(2026, 9, 1) + timedelta(days=i), "h": 10.5, "l": 9.5, "c": 10.0, "split": False,
           "split_applied": None} for i in range(40)]
    zb[5] = dict(zb[5], c=0.0)
    zcal = [b["d"] for b in zb]
    assert outcome(zb, zcal[20], zcal, 20, 15)[1] is None
    # outcome: reach in daily ranges
    cal = [D(2026, 9, 1) + timedelta(days=i) for i in range(40)]
    flatb = lambda: [{"d": d, "h": 10.5, "l": 9.5, "c": 10.0, "split": False, "split_applied": None} for d in cal]  # noqa: E731
    tb = flatb()
    tb[25] = dict(tb[25], h=16.0, c=15.0)
    o, why = outcome(tb, cal[20], cal, 20, 15)
    assert why is None and abs(o["xadr"] - 6.0) < 1e-9 and abs(o["max_close_gain"] - 0.5) < 1e-9 and o["jumps"] == [], (o, why)
    assert outcome(tb[:15], cal[20], cal, 20, 15)[1] == "no_alert_day_bar"
    # LARGE JUMPS. (1) a real +400% day that HOLDS counts as a winner and is listed
    hold = flatb()
    for i in range(25, 40):
        hold[i] = dict(hold[i], h=52.0, l=48.0, c=50.0)
    o, why = outcome(hold, cal[20], cal, 20, 15)
    assert why is None and o["xadr"] >= RUNNER_XADR and len(o["jumps"]) == 1, (o, why)
    assert o["jumps"][0]["d"] == cal[25] and abs(o["jumps"][0]["ratio"] - 5.0) < 1e-9 and o["jumps"][0]["checked"] == 2
    # ... also when it fades but keeps more than half of the move (50 -> 30; half-way on a log scale is 22.4)
    fade = [dict(b) for b in hold]
    fade[26] = dict(fade[26], c=30.0)
    assert outcome(fade, cal[20], cal, 20, 15)[1] is None
    # ... and a real EP that closes above 3x the prior close on the alert day itself
    ep = flatb()
    for i in range(20, 40):
        ep[i] = dict(ep[i], h=36.0, l=33.0, c=35.0)
    o, why = outcome(ep, cal[20], cal, 20, 15)
    assert why is None and [j["d"] for j in o["jumps"]] == [cal[20]], (o, why)
    # (2) a one-bar spike that is back the next session, or two sessions later, is a bad print
    for back in (26, 27):
        spike = flatb()
        for i in range(25, back):
            spike[i] = dict(spike[i], c=50.0)
        assert outcome(spike, cal[20], cal, 20, 15) == (None, "reversed_jump"), back
    # ... a collapse to a fifth that stays down is a real move and counts
    crash = flatb()
    for i in range(25, 40):
        crash[i] = dict(crash[i], h=2.1, l=1.9, c=2.0)
    o, why = outcome(crash, cal[20], cal, 20, 15)
    assert why is None and len(o["jumps"]) == 1 and o["xadr"] < RUNNER_XADR
    # (3) the same held jump on a bar that carries a split row is the split, not a move
    sp = [dict(b) for b in hold]
    sp[25] = dict(sp[25], split=True, split_applied=True)
    assert outcome(sp, cal[20], cal, 20, 15) == (None, "split_jump")
    # a split row marked not applied excludes with or without a jump
    un = flatb()
    un[22] = dict(un[22], split=True, split_applied=False)
    assert outcome(un, cal[20], cal, 20, 15) == (None, "unapplied_split")
    # an applied split with no jump in the closes is clean data and stays in
    okb = flatb()
    okb[22] = dict(okb[22], split=True, split_applied=True)
    assert outcome(okb, cal[20], cal, 20, 15)[1] is None
    # a jump on the LAST bar of the window is checked against the bars after the window
    edge = flatb()
    edge[35] = dict(edge[35], h=52.0, c=50.0)
    assert outcome(edge, cal[20], cal, 20, 15) == (None, "reversed_jump")
    o, why = outcome(edge[:36], cal[20], cal, 20, 15)                  # no later bar: counts, flagged unverified
    assert why is None and o["jumps"][0]["checked"] == 0
    print("selftest OK")


def main(argv):
    if "--selftest" in argv:
        selftest()
        return
    if "--power" in argv:
        power_table()
        return
    look = None
    if "--outcomes" in argv:
        look = argv[argv.index("--look") + 1] if "--look" in argv and argv.index("--look") + 1 < len(argv) else None
        only = argv[argv.index("--test") + 1] if "--test" in argv and argv.index("--test") + 1 < len(argv) else None
        if only not in ("A", "Q"):
            sys.exit("--outcomes needs --test A or --test Q: one look on one test per run (the look ledger).")
        if look not in ("first", "final"):
            sys.exit("--outcomes needs --look first (a test's one look at the 8-durable floor) or --look final "
                     "(its one look at the 30 + 60 floors). See the prereg's look ledger.")
    selftest()
    pop_rows = parse_psv("q_pop_out.txt")
    est_rows = parse_psv("q_est_out.txt")
    close_rows = parse_psv("q_closes_out.txt")
    if not est_rows:
        sys.exit("q_est_out.txt holds no rows — nothing to read")
    first_days = first_stored_days(est_rows)
    alerts, raw_dupes = load_population(pop_rows)
    drops = {}
    for tid, ptype, _, _ in TESTS:
        keep, drops[tid] = keep_for(alerts, first_days.get(ptype))
        for a in alerts:
            a["scope"][tid] = keep.get((a["ticker"], a["alert_date"]))
    cal = session_calendar(close_rows)
    classify(alerts, load_estimates(est_rows))
    stage1(alerts, raw_dupes, drops, cal, est_rows, first_days)
    if look:
        stage2(alerts, cal, load_bars(close_rows), look, only)
    else:
        print("\n(stage 1 only — no price was read; add --outcomes --look first|final for the frozen outcome tables)")


if __name__ == "__main__":
    main(sys.argv[1:])
