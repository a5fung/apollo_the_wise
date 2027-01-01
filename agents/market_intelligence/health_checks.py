"""
Systematic anti-silent-failure / completeness-health layer (PLAN #370, operator 6/24, EMPHATIC).

THE CLASS, NOT THE INSTANCE. A money-adjacent signal can silently stop computing and degrade
trading for weeks with ZERO alert: the regime's `spy_vs_200ma` was NULL for ~3 weeks (drives the
EP threshold + position sizing), the theme synthesis truncated to 0 cohorts for days, theme-shadow
wrote 0 rows (#173), the gdrive backup went stale. Every one "looked fine, wasn't." The directive
is to make silent failure impossible to miss, SYSTEMATICALLY — not to patch each instance.

PRIMARY LAYER = a GENERIC class-catcher (no hand-curated "failures we thought of" registry).

──────────────────────────────────────────────────────────────────────────────────────────────
THIS INCREMENT — the NULL-RATE DRIFT sweep (`run_null_rate_sweep`): the generic version of the
200MA catch. For each key output table, for each numeric value column, it compares the column's
recent per-date non-null rate against the latest date. If a column is NORMALLY populated but its
latest date went entirely NULL → a column silently stopped computing → FLAG + Telegram.

Granularity decision (advisor-refined): we evaluate **per-DATE non-null fractions**, NOT per-row.
The spec's "latest row" wording was written picturing `mi_market_regime` (one row per date); taken
literally on the multi-row tables (`mi_ep_alerts`, `mi_daily_closes` ~9,700 rows/day) a per-row
check is either noise or meaningless. The faithful generalization: group by the table's date
column, the series is `COUNT(col)::float / COUNT(*)` per date. For a one-row-per-date table this
collapses to 0.0 / 1.0 — i.e. EXACTLY the 200MA case, which is the proof this is the right
generalization, not a deviation.

Noise calibration (the make-or-break — a noisy guard gets muted and then misses the REAL failure):
  - BASELINE = the prior dates (excluding the latest). Require non-null rate ≥ 0.95 over ≥ 10
    prior dates → "normally populated". This is what separates STRUCTURALLY-BROKEN from
    legitimately-sparse: a column null half the time (`rel_volume`, `theme_score`) never clears
    the 0.95 gate, so it can never flag — it self-excludes.
  - TRIGGER = the latest date is ENTIRELY null (per-date non-null fraction == 0). Conservative:
    a single legit-null row among several on the latest date will NOT fire.
  - Flag only when BOTH hold. Latest-date driven (not a calendar 'today') → trading-day-aware.

Column selection is automatic, not a skip list: we take only NUMERIC columns from
`information_schema` (double precision / numeric / integer / bigint / real / smallint), which
auto-drops ids, timestamps, text blobs, booleans, and jsonb. A nice consequence: the legit-sparse
numeric columns self-exclude via the ≥95% gate, so the ACTIVE catches land on exactly the
high-value always-on signals — regime inputs, daily closes, rs scores.

──────────────────────────────────────────────────────────────────────────────────────────────
INCREMENT 3 — the JOB → OUTPUT-LIVENESS sweep (`run_job_liveness_sweep`, below): catches the OTHER
recurring silent-failure class — a scheduled JOB that ran clean ('success') but produced NOTHING (the
theme synthesis truncating to 0 cohorts 6/22-24, theme-shadow 0 rows #173). Where increment 1 reads a
column's null rate, this reads the OUTPUT TABLE's new-row count on the job's successful run-dates,
DECOUPLED from the job's own (lying) self-reported rows_written. See its section header for the full
noise-calibration (always-on K=1 vs legit-quiet K=3 cadence; ran-but-empty only; no-run = heartbeat).

──────────────────────────────────────────────────────────────────────────────────────────────
The BASELINE-SELF-POISON limitation of THIS sweep (the null sweep alerts day-1/2 of a silent null,
then quiets as the null walks into its own rolling baseline — DoD "alert day-1" is MET) is now
ADDRESSED by INCREMENT 2 (`reconcile_health_flags` + the direct re-check fns, bottom of file): a
flagged-AND-still-broken target keeps nagging daily, DECOUPLED from the rolling baseline. The
self-poison of the sweep ITSELF is still pinned by test_persistent_null_self_silences_known_limitation
(the sweep going quiet is BY DESIGN — increment 2's direct re-check is what keeps the alert alive).
DEFERRED next increment: (5) the specific hard-check registry (backups etc., CHANGE_PROCESS). See PLAN #370.
"""
from __future__ import annotations

import ast
import json
import logging
import os
import re
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from agents.market_intelligence.db import (
    get_pool, log_audit_event, LIVE_SOURCE_SQL, BOOK_ARM_NAMES,
    get_latest_two_theme_dates, get_theme_retired_candidate_names,
    get_theme_history_window, get_theme_member_departures, get_theme_departure_explanations,
    get_theme_quality_alerted_targets, get_recent_rs_batch, get_rs_on_date,
    get_reactivation_sessions, get_high_ep_ticker_days,
    get_ticker_ecosystem_membership, get_mapped_theme_stages_before,
    get_reactivation_alerted_ecosystems, persist_reactivation_seed,
    get_theme_hierarchy_window, get_theme_ecosystem_map,
    get_theme_hierarchy_baseline, get_theme_hierarchy_own_history,
    get_theme_hierarchy_evening_summary, get_theme_parent_nominations,
    PARENT_NOMINATION_EVENT_TYPES,
)
from shared.dates import et_today  # canonical ET-today (tz-bug-class centralization, /simplify 6/25)
from agents.market_intelligence.flag_detector import UNDERCUT_POOL_WHERE  # #543 probe = the scan's pool
from agents.market_intelligence.rule_eras import SEP_SCORE_DATE  # #665: the ONE dated switch
from agents.market_intelligence.theme_ecosystems import (
    containment_parent, resolve_theme_parent, get_ecosystem_map, E_UNASSIGNED,
    PARENT_KIND_CHILD, PARENT_KIND_ROOT, PARENT_KIND_CATCH_ALL,
)  # #505/#506: the ONE reader of the overloaded parent_theme column
    # table — see _LATTICE_FLIP_DATE_FALLBACK below, which used to carry its own copy of this
    # same operator-signed 2026-08-22 date.

_ET = ZoneInfo("America/New_York")  # codebase tz rule — never naive datetime.now()

logger = logging.getLogger(__name__)

# (table_name, date_column). The date column differs per table; everything else
# (the numeric value columns) is discovered automatically from information_schema.
# A simple list constant so it's trivial to extend — add a (table, date_col) tuple.
_NULL_SWEEP_TABLES: list[tuple[str, str]] = [
    ("mi_market_regime", "regime_date"),     # spy_vs_200ma etc. — the original 200MA catch
    ("mi_daily_closes", "trade_date"),       # close/volume/ohlc — the daily data spine
    ("mi_stock_scores", "score_date"),       # rs_1m/3m/6m/composite — RS engine output
    ("mi_ep_alerts", "alert_date"),          # ep_score/gap_pct — EP detector output
    ("mi_theme_axis_shadow", "alert_date"),  # theme attribution shadow
]

# Postgres numeric data_types we treat as "value columns" worth checking. Anything
# else (text, timestamptz, boolean, jsonb, ARRAY, …) is skipped automatically.
_NUMERIC_DATA_TYPES = frozenset({
    "double precision", "numeric", "real",
    "integer", "bigint", "smallint",
})

# Noise-calibration thresholds.
_MIN_BASELINE_DATES = 10   # need ≥10 prior dates to call a column "normally populated"
_POPULATED_RATE = 0.95     # ≥95% non-null over the baseline → normally populated
_RECENT_WINDOW = 30        # most-recent N dates pulled per table


def _evaluate_column(per_date_fractions: list[float]) -> dict[str, Any] | None:
    """Pure decision: given a column's per-DATE non-null fractions ordered MOST-RECENT FIRST,
    decide whether the column has silently broken.

    Returns a flag dict (baseline_rate, baseline_n) if the column is normally populated
    (≥95% over ≥10 prior dates) BUT the latest date is entirely null. Returns None otherwise.

    This is the whole noise calibration, isolated and mock-free so it can be tested directly:
      - latest entirely null + healthy baseline  → flag        (the 200MA / silently-broken case)
      - latest null + sparse baseline (<95%)      → None        (legit-often-null, self-excludes)
      - always-null                               → None        (never met the populated bar)
      - latest still populated                    → None        (nothing broke)
    """
    if len(per_date_fractions) < _MIN_BASELINE_DATES + 1:
        return None  # not enough history to judge

    latest = per_date_fractions[0]
    baseline = per_date_fractions[1:]  # prior dates only — exclude the latest from the baseline
    # (len(baseline) >= _MIN_BASELINE_DATES is guaranteed by the line-93 guard above.)

    # TRIGGER: the latest date is ENTIRELY null. Conservative — a partial-null latest date
    # (some rows null) does not fire (deferred refinement). >0 means at least one row populated.
    if latest > 0.0:
        return None

    # BASELINE GATE: was this column NORMALLY populated before it broke?
    baseline_rate = sum(baseline) / len(baseline)
    if baseline_rate < _POPULATED_RATE:
        return None  # legitimately-often-null column — NOT a silent failure, self-excludes

    return {
        "baseline_rate": round(baseline_rate, 4),
        "baseline_n": len(baseline),
    }


async def _numeric_columns(conn, table: str) -> list[str]:
    """Numeric value columns for `table`, discovered from information_schema (no skip list)."""
    rows = await conn.fetch(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = $1 AND data_type = ANY($2::text[])
        ORDER BY ordinal_position
        """,
        table,
        list(_NUMERIC_DATA_TYPES),
    )
    return [r["column_name"] for r in rows]


async def _per_date_fractions(conn, table: str, date_col: str, columns: list[str]) -> list[dict]:
    """One GROUP-BY query: per-date row count + per-column non-null count over the recent window.

    Aggregation happens in SQL (mi_daily_closes / mi_stock_scores are ~9,700 rows/day; pulling
    30 days into Python would be ~290k rows). Identifiers are double-quoted; the table/date_col
    come from our own constant and the column names from information_schema for the same table,
    so this is not attacker-controlled — but quoting keeps it correct for odd identifiers.
    """
    if not columns:
        return []
    counts = ",\n               ".join(
        f'COUNT("{c}")::float AS "nn_{c}"' for c in columns
    )
    # Bounded, NOT a full scan: every swept table has a DATE-LEADING index (PK or explicit), so the
    # planner does Index-Scan-Backward + GroupAggregate + LIMIT early-stop — reading ~_RECENT_WINDOW
    # dates, not the whole table. EXPLAIN-verified on mi_daily_closes (the largest): "Index Scan
    # Backward using mi_daily_closes_pkey" with the Limit early-stopping at 30 groups. (No WHERE date
    # bound needed; the LIMIT + index is the bound.)
    sql = f'''
        SELECT "{date_col}" AS d,
               COUNT(*)::float AS total,
               {counts}
        FROM "{table}"
        GROUP BY "{date_col}"
        ORDER BY "{date_col}" DESC
        LIMIT {_RECENT_WINDOW}
    '''
    rows = await conn.fetch(sql)
    return [dict(r) for r in rows]


def _fractions_for_column(date_rows: list[dict], column: str) -> list[float]:
    """Extract the per-date non-null FRACTION series for one column, most-recent-first.

    Dates with total == 0 are impossible from a GROUP BY (an empty date produces no row at all,
    which is the deferred job-liveness concern), so total is always > 0 here.
    """
    out: list[float] = []
    for r in date_rows:
        total = r["total"]
        if not total:  # defensive — should never happen from GROUP BY
            continue
        out.append(r[f"nn_{column}"] / total)
    return out


async def _sweep_table(conn, table: str, date_col: str) -> dict[str, Any]:
    """Sweep one table. Wrapped by the caller in try/except so a bad table can't kill the sweep."""
    columns = await _numeric_columns(conn, table)
    date_rows = await _per_date_fractions(conn, table, date_col, columns)

    flags: list[dict[str, Any]] = []
    for col in columns:
        fractions = _fractions_for_column(date_rows, col)
        verdict = _evaluate_column(fractions)
        if verdict is not None:
            flags.append({"table": table, "column": col, **verdict})
    return {"columns_checked": len(columns), "flags": flags}


def _format_flag(f: dict[str, Any]) -> str:
    pct = round(f["baseline_rate"] * 100)
    return (
        f"• `{f['table']}.{f['column']}` null in latest date — "
        f"was {pct}% populated over {f['baseline_n']}d"
    )


async def run_null_rate_sweep(conn=None) -> dict[str, Any]:
    """Run the NULL-RATE DRIFT sweep across the key output tables.

    For each table, for each numeric value column: if the column was normally populated
    (≥95% non-null over ≥10 prior dates) but the LATEST date is entirely null, flag it — a
    column silently stopped computing. All flags are sent as ONE grouped Telegram; zero flags
    → audit-only (Telegram is reserved for real failures).

    Robust by design (a health guard that itself fails silently is the worst failure): per-table
    work is wrapped in try/except so one bad table doesn't kill the sweep; errors are logged and
    surfaced in the returned summary AND in the audit row.

    Args:
        conn: optional asyncpg connection. If None, acquires one from the shared pool.

    Returns:
        Summary dict: tables_scanned, columns_checked, flags (list), errors (list).
    """
    if conn is None:
        pool = await get_pool()
        async with pool.acquire() as acquired:
            return await run_null_rate_sweep(acquired)

    all_flags: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    tables_scanned = 0
    columns_checked = 0

    for table, date_col in _NULL_SWEEP_TABLES:
        try:
            result = await _sweep_table(conn, table, date_col)
            tables_scanned += 1
            columns_checked += result["columns_checked"]
            all_flags.extend(result["flags"])
        except Exception as e:  # one bad table must not kill the sweep
            logger.warning("null_rate_sweep: table %s failed: %s", table, e)
            errors.append({"table": table, "error": str(e)})

    summary = {
        "tables_scanned": tables_scanned,
        "columns_checked": columns_checked,
        "flags": all_flags,
        "errors": errors,
    }

    # ── Alert ────────────────────────────────────────────────────────────────────────────────
    if all_flags:
        header = f"🩺 SILENT-NULL DETECTED ({len(all_flags)})"
        lines = [header, ""]
        lines.extend(_format_flag(f) for f in all_flags)
        lines.append("")
        lines.append("A normally-populated column went null in its latest date — it may have "
                     "silently stopped computing (PLAN #370).")
        body = "\n".join(lines)
        try:
            # Imported lazily so a Telegram/env issue can't break module import or tests.
            from agents.market_intelligence.briefing import send_telegram_message
            await send_telegram_message(body)
        except Exception as e:
            logger.warning("null_rate_sweep: telegram send failed: %s", e)
            errors.append({"telegram": str(e)})

        detail_cols = ", ".join(f"{f['table']}.{f['column']}" for f in all_flags)
        await log_audit_event(
            "health_null_sweep_flagged",
            f"{len(all_flags)} silently-null column(s): {detail_cols}",
            detail=str(summary),
        )
    else:
        # Zero flags → audit-only (do NOT Telegram a clean run — Telegram is for real failures).
        note = (
            f"clean: {tables_scanned} tables, {columns_checked} numeric cols"
            + (f"; {len(errors)} table error(s)" if errors else "")
        )
        await log_audit_event("health_null_sweep_clean", note, detail=str(summary))

    if errors:
        logger.warning("null_rate_sweep completed with %d error(s): %s", len(errors), errors)

    # Persistence reconcile (#370 increment 2): record state + NAG flags the rolling baseline has
    # self-silenced but that are STILL broken (the self-poison fix — the direct re-check is decoupled
    # from the >=95% baseline gate). Internally robust; can't take down the sweep.
    recon = await reconcile_health_flags(
        conn, "null_sweep", all_flags, _recheck_null_flag, key_fn=_null_flag_target_key)
    summary["persistence"] = {k: recon[k] for k in ("nagged", "resolved", "still_open")}

    return summary


# ══════════════════════════════════════════════════════════════════════════════════════════════
# INCREMENT 3 — JOB → OUTPUT-LIVENESS sweep (PLAN #370). The OTHER recurring silent-failure class.
# ══════════════════════════════════════════════════════════════════════════════════════════════
#
# Increment 1 (above) catches a COLUMN silently going null. THIS catches a JOB that RAN but produced
# NOTHING — the theme synthesis truncating to 0 cohorts for days (6/22-24), theme-shadow writing 0
# rows (#173). "Ran today" stays GREEN through these: the job exits status='success', no exception,
# no empty_result — it just didn't write to its output table. We verify the OUTPUT TABLE directly.
#
# WHY CHECK THE TABLE, NOT `mi_job_runs.rows_written` (the decoupling IS the whole point): the job's
# OWN self-report lies. `nightly_data_pull` returns ~3,900 RS-scores and records status='success'
# even on a night the theme step inside it wrote 0 rows to `mi_themes` — its rows_written counts
# RS-scores, not themes. So we read the table's NEW-rows ground truth, decoupled from what the job
# claimed (memory feedback_scheduler_aggregators_db_sourced: never trust in-process/self-reported
# state; query the DB). audit_wrap's `expected_min_rows` (nightly=3500, crypto, minute_volume) is the
# complementary self-report band — we filter to status='success' so we never double-alert those jobs
# (an empty_result already Telegrams via audit_wrap; we only fire on the clean-but-empty case it misses).
#
# SCOPE — a job that did NOT run at all is a SEPARATE concern (heartbeat = increment 4). We flag ONLY
# ran-but-empty. No run-date in the window → SKIP, never flag (the no-false-fire rule for holidays /
# weekends / a genuinely-down job, which increment 4 owns).
#
# NOISE CALIBRATION (the make-or-break — a noisy guard gets muted, then misses the real one):
#   - Run-dates come from `mi_job_runs` as DISTINCT (started_at AT TIME ZONE 'America/New_York')::date
#     for status='success'. Dedup to DATES matters: ep_scan runs every 5 min → ~75 rows/day. Keying
#     off RUN-dates (not a calendar 'today') gives weekend-awareness for free (no weekend success-run).
#     HOLIDAYS are NOT free, though — a weekday holiday produces a success-run with ZERO output (the
#     nightly job early-returns past the theme step but still records 'success', PLAN #325), so we
#     explicitly DROP non-trading run-dates in `_successful_run_dates` (else the K=1 always-on entry
#     false-fires ~9-10×/yr → mutes the guard). This makes the sweep host-independent, not reliant on
#     the 17:30 caller being trading-day-gated (it is NOT — _post_nightly_audit_job runs mon-fri incl.
#     holidays). Same calendar increment 1 leans on implicitly via latest-date-WITH-DATA.
#   - Per output table we compare the table's NEW-row count on each of those run-dates against
#     `min_expected_rows`. A run-date "produced nothing" when its new-row count < min_expected_rows.
#   - CADENCE (the legit-quiet distinction): always-on tables (the nightly data spine — `mi_themes`,
#     RS/closes) MUST be non-empty every run → K=1 (a single empty run = broken). Legitimately-quiet
#     tables (theme-synthesis proposing 0-3 cohorts) are empty some days by
#     DESIGN → K=3: flag only after K CONSECUTIVE empty run-dates (a structural break, not one quiet
#     day). This is the direct analog of increment 1's ≥95%-baseline gate: it's what separates
#     STRUCTURALLY-BROKEN from legitimately-quiet so the guard fires on the former only.
#   - Fewer than K successful run-dates in the window → SKIP (not enough history to judge), mirroring
#     increment 1's <10-baseline-dates guard.

# (job_id, label, output_table, date_col, min_expected_rows, k). The job_id is the audit_wrap id in
# scheduler.py (the run-ground-truth); the table/date_col is where that job's output lands. A simple
# list constant so it's trivially extensible — append a tuple. K encodes the cadence:
#   K=1  → always-on: every successful run MUST write ≥ min rows (a single empty run = structurally broken)
#   K=3  → legitimately-quiet: flag only after 3 CONSECUTIVE empty run-dates (avoids single-quiet-day noise)
_JOB_OUTPUT_CHECKS: list[tuple[str, str, str, str, int, int]] = [
    # ── Always-on (K=1): the nightly data spine. mi_themes is written INSIDE nightly_data_pull as a
    # fresh theme_date=today snapshot of the full active set EVERY run (theme_engine._save_themes) —
    # and audit_wrap's rows_written for this job counts RS-scores, NOT themes, so the theme step is
    # exactly the silently-truncatable output audit_wrap does NOT separately verify (the decoupling
    # value). During the #325 16-day discovery drought it still held ~15 rows/day → K=1/min≥1
    # correctly would NOT have fired (that was a births problem, not truncation-to-0 → out of scope).
    ("nightly_data_pull", "nightly theme snapshot", "mi_themes", "theme_date", 1, 1),

    # ── Legitimately-quiet (K=3): empty on a slow day is NORMAL, so require a 3-run consecutive zero.
    # theme_synthesis proposes 0-3 cohorts by design (the headline 6/22-24 truncation example) →
    # writes mi_theme_candidates_shadow; 0 for a single run is legit, 0 for 3 runs = structural break.
    ("theme_synthesis", "theme synthesis (RS-slope cohorts)",
     "mi_theme_candidates_shadow", "run_date", 1, 3),
    # ep_scan: watch the SCAN LOG, not the alerts. A quiet market is not a fault: no EP alert for days
    # is normal (the old mi_ep_alerts row paged 11-30 … 12-30 on healthy scans), while a working scan
    # logs thousands of names every trading day — so one empty day is a real break (K=1).
    # A lost ALERT insert is paged elsewhere: it raises out of run_ep_scan → "EP SCAN DOWN"
    # (`ep_scan_failed`, scheduler._ep_scan_job).
    ("ep_scan", "EP scan log", "mi_ep_scan_log", "scan_date", 1, 1),
    # 9m_ep_scan REMOVED 2026-09-14 — it could only ever fire FALSELY. The 9M lane is deprecated
    # (mi_strategies: phase='deprecated', enabled=f) and `_9m_scan_job` early-returns on
    # `should_run("9m_day2")` with "deprecated lane — no scan, no rows, no page". So the job
    # records a SUCCESS run and writes zero rows every single trading day, which is exactly the
    # shape this check flags — it paged him on 2026-09-14 and would have kept paging forever.
    # ⚠ THE GENERAL RULE, so the next retirement does not repeat it: when a lane is deprecated,
    # DELETE its row here. A check over a job that is designed to produce nothing is not a check,
    # it is a scheduled false alarm — and every one of those spends the credibility of the ones
    # that are real. Nothing about 9M itself changed: it was already gone.
]

# Keys of rows removed or repointed above. A flag left open under one has no config to re-check, so
# `_recheck_job_liveness_flag` would keep it open and nag "STILL BROKEN" for good. The sweep closes
# them without a "recovered" note (nothing recovered; the check changed).
_RETIRED_JOB_CHECK_KEYS: tuple[str, ...] = ("ep_scan:mi_ep_alerts",)

# NOTE on scope (judgment call, documented per advisor): mi_stock_scores / mi_daily_closes are
# DELIBERATELY EXCLUDED here. nightly_data_pull already declares expected_min_rows=3500 → audit_wrap
# band-checks + Telegrams an RS-score shortfall, AND increment 1's null-sweep covers their columns.
# Adding a degenerate-floor liveness check too would be redundant. mi_themes is the one nightly output
# NEITHER of those covers (rows_written counts RS-scores, not themes) → it's the high-value add here.


def _evaluate_job_liveness(
    per_date_counts: list[int], min_expected_rows: int, k: int
) -> dict[str, Any] | None:
    """Pure decision: given a job's output-row counts on its recent SUCCESSFUL run-dates, ordered
    MOST-RECENT FIRST, decide whether the job has been silently producing nothing.

    Returns a flag dict (empty_runs, window) if the job RAN but its output table got fewer than
    `min_expected_rows` new rows on ALL of the last `k` run-dates. Returns None otherwise.

    This is the whole noise calibration, isolated and mock-free so it can be tested directly:
      - last K run-dates all empty   → flag   (structurally broken: the truncation / #173 class)
      - K=1, latest run-date empty   → flag   (always-on table: one empty run = broken)
      - quiet table, single zero     → None    (legit quiet day; needs K consecutive zeros)
      - latest run-date has rows      → None    (job produced output — nothing broken)
      - fewer than K run-dates        → None    (not enough run history to judge — heartbeat's job)
    """
    if len(per_date_counts) < k:
        return None  # not enough successful run-dates to judge — a no/low-run case is heartbeat (incr 4)

    window = per_date_counts[:k]  # the most-recent k run-dates
    # TRIGGER: every one of the last k run-dates produced too few rows (all empty/degenerate).
    if all(c < min_expected_rows for c in window):
        return {"empty_runs": k, "window_counts": list(window)}
    return None


def _is_trading_day(d) -> bool:
    """True if `d` is an NYSE trading day. Isolated + lazy-imported so it's mockable and the import
    can't break module load. Defaults to True on any failure (fail-OPEN: better to risk one extra
    check than to silently drop a real run-date and miss a truncation)."""
    try:
        from agents.market_intelligence.trading_calendar import get_market_status
        return bool(get_market_status(d).is_trading_day)
    except Exception as _cal_err:  # calendar lookup failed — don't let it silence the sweep
        logger.warning("health_checks: trading-calendar lookup failed for %s — treating it as a trading day (fail-open): %s", d, _cal_err)
        return True


async def _successful_run_dates(conn, job_id: str, limit: int) -> list[str]:
    """The most-recent DISTINCT TRADING-DAY ET dates on which `job_id` ran to status='success'.

    Deduped to DATES (ep_scan runs every 5 min → ~75 rows/day; we want run-DATES, not run-rows) and
    ET-localized (AT TIME ZONE) per the codebase tz rule. status='success' only: a 'failed' or
    'empty_result' run is NOT a clean run that silently produced nothing — those already alert via
    notify_job_failure / audit_wrap, so including them would double-count. Most-recent first.

    TRADING-DAY FILTER (the holiday false-fire fix): a weekday HOLIDAY is the trap for the K=1
    always-on entry — `nightly_data_pull` RUNS on a holiday, EARLY-RETURNS before the theme step,
    and STILL records status='success' in mi_job_runs (PLAN #325: "success = the clean holiday-skip"
    on Juneteenth). So the holiday's run-date has 0 theme rows → K=1 would false-fire ~9-10×/yr →
    the guard gets muted → it misses the real truncation. Increment 1 is holiday-safe by accident
    (a holiday produces NO regime row, so its latest-date-with-DATA skips the holiday); this sweep
    keys off run-happened+rows, where a holiday IS a success-run with zero output — NOT equivalent.
    We make it host-independent (not reliant on the caller gating non-trading days) by dropping
    non-trading run-dates here, exactly the calendar increment 1 leans on implicitly. We over-fetch
    (limit*2 + 5) so in-window holidays don't starve us below k real trading run-dates.

    #672: a RECOVERY re-run (job_recovery.py) runs on a later day but writes rows dated the slot
    it missed, so its run-date is `scheduled_for`, not `started_at` — otherwise Saturday's re-run
    of Friday's job would be judged against Saturday-dated output it never wrote.
    """
    rows = await conn.fetch(
        """
        SELECT DISTINCT (COALESCE(scheduled_for, started_at) AT TIME ZONE 'America/New_York')::date AS run_date
        FROM mi_job_runs
        WHERE job_id = $1 AND status = 'success'
        ORDER BY run_date DESC
        LIMIT $2
        """,
        job_id,
        limit * 2 + 5,  # over-fetch so dropped holidays don't starve us below `limit` trading days
    )
    trading = [r["run_date"] for r in rows if _is_trading_day(r["run_date"])]
    return trading[:limit]


async def _new_rows_on_date(conn, table: str, date_col: str, run_date) -> int:
    """COUNT of rows in `table` whose date column == `run_date`.

    The output's date column IS the "produced for this date" key (theme_date / alert_date / run_date),
    so a same-date count is the new-rows-on-that-run measure — no separate created_at window needed,
    and it's idempotent against the every-5-min upserts (ep_scan re-runs UPSERT the same date's rows).
    Identifiers are double-quoted; table/date_col come from our own constant (not attacker-controlled).
    """
    val = await conn.fetchval(
        f'SELECT COUNT(*) FROM "{table}" WHERE "{date_col}" = $1',
        run_date,
    )
    return int(val or 0)


async def _check_job(
    conn, job_id: str, table: str, date_col: str, min_expected_rows: int, k: int
) -> dict[str, Any] | None:
    """Check one job→table pairing. Wrapped by the caller in try/except so one bad job can't kill
    the sweep. Returns a flag dict (with job_id/table context) or None.

    Pulls a few more run-dates than k so the verdict is robust if a run-date has no rows at all to
    count against (we still want the k most-recent run-dates' output counts).
    """
    run_dates = await _successful_run_dates(conn, job_id, limit=k + 2)
    if len(run_dates) < k:
        return None  # not enough successful runs in history → skip (heartbeat territory, not ours)

    # One grouped COUNT keyed by date instead of a per-date round-trip each (/simplify 6/25 efficiency,
    # ~16 COUNT(*) -> 4 across the sweep, every nightly run). A run-date absent from the GROUP BY result
    # had 0 rows that day -> .get(d, 0) preserves the prior _new_rows_on_date `int(val or 0)` semantics.
    _rows = await conn.fetch(
        f'SELECT "{date_col}" AS d, COUNT(*) AS n FROM "{table}" '
        f'WHERE "{date_col}" = ANY($1::date[]) GROUP BY "{date_col}"',
        run_dates,
    )
    _by_date = {r["d"]: int(r["n"] or 0) for r in _rows}
    counts = [_by_date.get(d, 0) for d in run_dates]
    verdict = _evaluate_job_liveness(counts, min_expected_rows, k)
    if verdict is None:
        return None
    return {
        "job_id": job_id,
        "table": table,
        "min_expected_rows": min_expected_rows,
        **verdict,
    }


def _format_job_flag(label_by_job: dict[str, str], f: dict[str, Any]) -> str:
    label = label_by_job.get(f["job_id"], f["job_id"])
    runs = f["empty_runs"]
    run_word = "run" if runs == 1 else "runs"
    return (
        f"• `{label}` ({f['job_id']}) ran but `{f['table']}` got "
        f"< {f['min_expected_rows']} rows for {runs} {run_word}"
    )


async def run_job_liveness_sweep(conn=None) -> dict[str, Any]:
    """Run the JOB → OUTPUT-LIVENESS sweep (PLAN #370 increment 3).

    For each curated (job, output-table) pair: did the job RUN successfully recently (mi_job_runs)?
    If so, did its output table get ≥ min_expected_rows NEW rows on the expected run-date(s)? A job
    that RAN but whose table got 0/too-few rows for its cadence window (K=1 always-on, K=3 quiet) is
    FLAGGED. A job that did NOT run is NOT flagged here (that's the heartbeat, increment 4).

    All flags are sent as ONE grouped Telegram; zero flags → audit-only (Telegram reserved for real
    failures). Robust by design — per-job try/except so one bad job can't kill the sweep; a health
    guard that itself fails silently is the worst failure.

    Args:
        conn: optional asyncpg connection. If None, acquires one from the shared pool.

    Returns:
        Summary dict: jobs_checked, flags (list), errors (list).
    """
    if conn is None:
        pool = await get_pool()
        async with pool.acquire() as acquired:
            return await run_job_liveness_sweep(acquired)

    label_by_job = {job_id: label for (job_id, label, *_rest) in _JOB_OUTPUT_CHECKS}
    all_flags: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    jobs_checked = 0

    for job_id, _label, table, date_col, min_rows, k in _JOB_OUTPUT_CHECKS:
        try:
            flag = await _check_job(conn, job_id, table, date_col, min_rows, k)
            jobs_checked += 1
            if flag is not None:
                all_flags.append(flag)
        except Exception as e:  # one bad job/table must not kill the sweep
            logger.warning("job_liveness_sweep: job %s (%s) failed: %s", job_id, table, e)
            errors.append({"job_id": job_id, "table": table, "error": str(e)})

    summary = {
        "jobs_checked": jobs_checked,
        "flags": all_flags,
        "errors": errors,
    }

    # ── Alert ────────────────────────────────────────────────────────────────────────────────
    if all_flags:
        header = f"🩺 JOB PRODUCED NOTHING ({len(all_flags)})"
        lines = [header, ""]
        lines.extend(_format_job_flag(label_by_job, f) for f in all_flags)
        lines.append("")
        lines.append("A scheduled job ran successfully but its output table stayed empty — it may "
                     "have silently stopped producing rows (PLAN #370).")
        body = "\n".join(lines)
        try:
            # Imported lazily so a Telegram/env issue can't break module import or tests.
            from agents.market_intelligence.briefing import send_telegram_message
            from shared.telegram_format import md_to_html
            # #647: HTML layer — the bare `(ep_scan)` job ids between the code spans 400'd
            # legacy Markdown; the identifiers are the point of this page.
            await send_telegram_message(md_to_html(body), parse_mode="HTML")
        except Exception as e:
            logger.warning("job_liveness_sweep: telegram send failed: %s", e)
            errors.append({"telegram": str(e)})

        detail = ", ".join(f"{f['job_id']}→{f['table']}" for f in all_flags)
        await log_audit_event(
            "health_job_liveness_flagged",
            f"{len(all_flags)} job(s) ran but produced nothing: {detail}",
            detail=str(summary),
        )
    else:
        # Zero flags → audit-only (do NOT Telegram a clean run — Telegram is for real failures).
        note = (
            f"clean: {jobs_checked} jobs checked"
            + (f"; {len(errors)} job error(s)" if errors else "")
        )
        await log_audit_event("health_job_liveness_clean", note, detail=str(summary))

    if errors:
        logger.warning("job_liveness_sweep completed with %d error(s): %s", len(errors), errors)

    # Persistence reconcile (#370 increment 2): nag job-liveness flags the K-consecutive cadence has
    # self-silenced but whose latest successful run is STILL empty (direct re-check). Internally robust.
    try:
        await conn.execute(
            "UPDATE mi_health_open_flags SET status = 'resolved', updated_at = NOW() "
            "WHERE check_kind = 'job_liveness' AND status = 'open' AND target_key = ANY($1::text[])",
            list(_RETIRED_JOB_CHECK_KEYS),
        )
    except Exception as e:
        logger.warning("job_liveness_sweep: could not close retired-check flags: %s", e)
    recon = await reconcile_health_flags(
        conn, "job_liveness", all_flags, _recheck_job_liveness_flag, key_fn=_job_flag_target_key)
    summary["persistence"] = {k: recon[k] for k in ("nagged", "resolved", "still_open")}

    return summary


# ══════════════════════════════════════════════════════════════════════════════════════════════
# INCREMENT 4 — the guard's own HEARTBEAT (`run_health_heartbeat`, PLAN #370). THE most important gap.
# ══════════════════════════════════════════════════════════════════════════════════════════════
#
# Increments 1 + 3 catch OTHER silent failures (a column going null, a job producing nothing). But
# they are themselves a single point of failure: BOTH run inside `_post_nightly_audit_job` (17:30 ET).
# If THAT job dies — the cron misfires, the job errors before it reaches the sweep calls, a deploy
# breaks the import — then NOTHING runs, and NOTHING alerts. The guard fails SILENTLY: the worst
# possible case, and exactly the class #370 exists to kill. The heartbeat detects "the guard itself
# hasn't run."
#
# WHAT IT CHECKS: the most-recent timestamp across the FOUR sweep audit events (the sweeps' own
# proof-of-life — `health_null_sweep_clean/flagged` + `health_job_liveness_clean/flagged`). Every
# successful 17:30 run writes at least one of these (each sweep ALWAYS logs clean-or-flagged at its
# end). So a fresh sweep audit == "the 17:30 job ran AND reached the sweeps". A missing/stale one ==
# the job died before producing any — whole-job death, which is the target. (A single sweep of the
# two dying is already covered by its own notify_job_failure in the scheduler; the heartbeat owns the
# both-dead / job-never-ran case the per-sweep guards structurally cannot see.) We filter to exactly
# those four event types so the heartbeat's OWN `health_heartbeat_ok` rows can never self-satisfy a
# later check (a heartbeat that proves itself alive off its own pulse is no heartbeat).
#
# INDEPENDENCE — the load-bearing design constraint: the heartbeat MUST run in a DIFFERENT scheduled
# job than the sweeps, or it dies WITH them and proves nothing. The sweeps live in
# `_post_nightly_audit_job` (17:30). The intended host is the MORNING BRIEFING job (`_morning_briefing_job`,
# 09:00 ET) — an independent, reliably-firing job ~15.5h after the sweeps. This function is
# host-AGNOSTIC (takes only a conn); the wiring is the operator's. HARD RULE: do NOT call it from
# `_post_nightly_audit_job` — co-locating it there re-creates the single point of failure it exists to
# remove.
#
# THE THRESHOLD — trading-day-aware, NOT a flat 26h (the make-or-break, advisor-refined). The sweep
# host is a mon-fri cron (`day_of_week="mon-fri"`), so NO sweep runs Sat/Sun. A flat 26h threshold
# would false-fire EVERY Monday morning (the most-recent sweep would be Friday 17:30 ≈ 63h ago, on a
# perfectly healthy system) — the exact "noisy guard gets muted then misses the real failure" trap
# increments 1+3 obsessed over. There is no flat value that both catches a missed WEEKNIGHT (needs
# ≤ ~39h) and survives MONDAY (needs > 63h). So instead of wall-clock age we compute the cutoff =
# the most-recent expected sweep run, and ALERT iff no sweep audit landed at/after it.
#
# The cutoff is PLAIN WEEKDAY ARITHMETIC, deliberately NOT the trading calendar (advisor-corrected):
# the sweep host is a holiday-BLIND mon-fri cron ("runs mon-fri incl. holidays", per the increment-3
# comment) — the sweeps EXECUTE and write a clean audit every weekday, holiday or not. So we expect a
# sweep audit every weekday and must MATCH THE CRON, not the market. Using `get_market_status` would
# skip weekday holidays (a sweep dying Thanksgiving evening wouldn't be caught Friday morning — a blind
# spot on exactly #370's failure class). Weekday math catches it next morning, with no calendar import.

# The four sweep audit event types — the sweeps' proof-of-life. A fresh row of ANY of these means the
# 17:30 job ran and reached the sweep calls. NOT including health_heartbeat_* (those are THIS job's own
# pulse and must never self-satisfy the check).
_SWEEP_AUDIT_EVENTS: list[str] = [
    "health_null_sweep_clean",
    "health_null_sweep_flagged",
    "health_job_liveness_clean",
    "health_job_liveness_flagged",
]

_SWEEP_HOUR = 17    # the sweep host (_post_nightly_audit_job) fires at 17:30 ET
_SWEEP_MINUTE = 30


def _expected_sweep_cutoff(now_et: datetime) -> datetime:
    """The most-recent expected sweep run (a mon-fri 17:30 ET) STRICTLY before `now_et`.

    Pure date math (no calendar import) so it's trivially mock-free testable and matches the sweep
    host's holiday-BLIND mon-fri cron exactly. A sweep audit at/after this cutoff == the 17:30 job
    ran on schedule; nothing at/after == it died.

    Walk back from today@17:30: if that instant is not strictly in the past, step a day; then roll any
    Saturday/Sunday back to Friday (no sweep runs on the weekend). Examples (all ET):
      - Tue 09:00  → Mon 17:30   (last night's sweep; ~15.5h, normal)
      - Mon 09:00  → Fri 17:30   (weekend gap auto-widens; would be ~63h — NOT a false fire)
      - Wed 18:00  → Wed 17:30   (tonight's sweep already due+past)
    """
    cutoff = now_et.replace(hour=_SWEEP_HOUR, minute=_SWEEP_MINUTE, second=0, microsecond=0)
    if cutoff >= now_et:
        cutoff -= timedelta(days=1)        # today's 17:30 hasn't happened yet → expect yesterday's
    while cutoff.weekday() >= 5:           # 5=Sat, 6=Sun — no sweep ran; roll back to Friday
        cutoff -= timedelta(days=1)
    return cutoff


def _evaluate_heartbeat(latest_ts: datetime | None, cutoff: datetime) -> dict[str, Any] | None:
    """Pure decision: given the most-recent sweep-audit timestamp (or None) and the expected cutoff,
    decide whether the guard has gone dark.

    Returns a flag dict (reason) when the guard is dead, None when it's alive. Isolated + mock-free so
    cases 1-3 test directly:
      - latest_ts is None          → flag "never"   (the guard has NEVER run / its audit is broken)
      - latest_ts < cutoff         → flag "stale"   (no sweep audit since the last expected 17:30 run)
      - latest_ts >= cutoff        → None           (the guard ran on schedule — alive)
    """
    if latest_ts is None:
        return {"reason": "never", "latest_ts": None}
    if latest_ts < cutoff:
        return {"reason": "stale", "latest_ts": latest_ts}
    return None


# ── #646 (a1) (2026-09-11): the 21:10 coverage verifier's OWN liveness ───────────
# The verifier only matters for one minute a day, so its silence is ambiguous by
# construction: a book with no gaps and a job that never ran produce the same absence
# of a Telegram. That is precisely the reading CLAUDE.md forbids accepting. So the job
# writes `coverage_verified_evening` on EVERY run and this heartbeat asserts the row
# exists — hosted in the 09:00 morning briefing, a DIFFERENT job in a DIFFERENT
# container, so the verifier cannot vouch for itself.
#
# CADENCE, stated rather than overclaimed: this answers "did last night's 21:10 run?"
# every weekday morning BEFORE the open. A Friday-night no-show is reported Monday
# 09:00 — which is not a hole, because no scheduled job can strip a stop over a
# weekend (every stop-touching cron is mon-fri) and the 09:00 stop watchdog is the
# same repairer a Monday-morning report would send him to anyway.
_EVENING_VERIFY_HOUR = 21
_EVENING_VERIFY_MINUTE = 10
_EVENING_VERIFY_AUDIT_EVENTS = ["coverage_verified_evening"]

# The first ET date the 21:10 verifier could run at all. It was deployed Sat 2026-09-12
# and its cron is mon-fri, so its FIRST scheduled run is Mon 2026-09-14 21:10. Without
# this floor the MONDAY 09:00 briefing (cutoff Fri 09-11 21:10) reads a genuinely empty
# table and pages "the 9:10 PM check has never run... the verifier appears DEAD" — a
# true absence, a FALSE diagnosis, on the money pager before the open. A heartbeat may
# not accuse a job of being dead for a night it did not yet exist. Armed from Tue 09-15
# onward (cutoff Mon 21:10 == this date); nothing to remove, it stops mattering.
_EVENING_VERIFY_LIVE_FROM = date(2026, 9, 14)


def _expected_evening_verify_cutoff(now_et: datetime) -> datetime:
    """The most-recent expected 21:10 ET mon-fri verifier run STRICTLY before `now_et`.

    Same pure date math as `_expected_sweep_cutoff` (no calendar import, mock-free,
    holiday-BLIND to match the cron exactly). Examples (all ET):
      - Tue 09:00  -> Mon 21:10   (last night's run; ~12h, normal)
      - Mon 09:00  -> Fri 21:10   (the weekend gap widens itself — not a false fire)
      - Wed 22:00  -> Wed 21:10   (tonight's run already due and past)
    """
    cutoff = now_et.replace(hour=_EVENING_VERIFY_HOUR, minute=_EVENING_VERIFY_MINUTE,
                            second=0, microsecond=0)
    if cutoff >= now_et:
        cutoff -= timedelta(days=1)        # today's 21:10 hasn't happened yet
    while cutoff.weekday() >= 5:           # 5=Sat, 6=Sun — the job is mon-fri
        cutoff -= timedelta(days=1)
    return cutoff


async def run_evening_verify_heartbeat(conn=None) -> dict[str, Any]:
    """Assert last night's 21:10 coverage verifier actually ran (#646 a1).

    LOUD ON FAILURE, mirroring `run_health_heartbeat`: a heartbeat that cannot run its
    own check must never report healthy. Fresh -> audit row only; missing or stale ->
    ONE Telegram, because a dead verifier means the night's coverage was unverified and
    he should look at the broker himself before the open.
    """
    if conn is None:
        pool = await get_pool()
        async with pool.acquire() as acquired:
            return await run_evening_verify_heartbeat(acquired)

    now_et = _now_et()
    cutoff = _expected_evening_verify_cutoff(now_et)

    try:
        latest_ts = await conn.fetchval(
            """
            SELECT MAX(created_at)
            FROM mi_audit_log
            WHERE event_type = ANY($1::text[])
            """,
            _EVENING_VERIFY_AUDIT_EVENTS,
        )
    except Exception as e:
        logger.error("evening_verify_heartbeat: check FAILED: %s", e, exc_info=True)
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            await send_telegram_message(
                "🩺 *Evening coverage verifier UNVERIFIED* — the heartbeat could not query "
                f"the audit log ({type(e).__name__}). Nobody confirmed last night's stops."
            )
        except Exception as te:
            logger.error("evening_verify_heartbeat: degraded telegram ALSO failed: %s", te)
        try:
            await log_audit_event(
                "evening_verify_heartbeat_error",
                f"heartbeat check failed: {type(e).__name__}: {e}",
                detail=str({"cutoff": cutoff.isoformat()}),
            )
        except Exception as ae:
            logger.error("evening_verify_heartbeat: error-audit write ALSO failed: %s", ae)
        return {"status": "error", "latest_ts": None, "cutoff": cutoff.isoformat(),
                "error": str(e)}

    if latest_ts is not None and latest_ts.tzinfo is None:
        latest_ts = latest_ts.replace(tzinfo=_ET)

    verdict = _evaluate_heartbeat(latest_ts, cutoff)
    latest_iso = latest_ts.isoformat() if latest_ts is not None else None
    summary = {"status": "ok" if verdict is None else "alert",
               "latest_ts": latest_iso, "cutoff": cutoff.isoformat()}

    if (verdict is not None and verdict["reason"] == "never"
            and cutoff.date() < _EVENING_VERIFY_LIVE_FROM):
        # No row, and the expected run predates the job's existence — not a death.
        summary["status"] = "not_yet_live"
        await log_audit_event(
            "evening_verify_heartbeat_not_yet_live",
            f"evening verifier not yet live at cutoff {cutoff.isoformat()} "
            f"(first scheduled run {_EVENING_VERIFY_LIVE_FROM.isoformat()} 21:10 ET)",
            detail=str(summary),
        )
        return summary

    if verdict is not None:
        if verdict["reason"] == "never":
            detail_line = ("there is NO evening-verify audit at all — the 9:10 PM check has "
                           "never run, or its audit write is broken.")
        else:
            age_hours = round((now_et - latest_ts).total_seconds() / 3600)
            detail_line = (f"the last evening-verify audit was {age_hours}h ago, before the "
                           f"expected {cutoff.strftime('%a %H:%M')} ET run.")
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            await send_telegram_message(
                "🩺 *Nobody checked last night's stops* — " + detail_line +
                " The 9:10 PM coverage verifier appears DEAD, so a position left bare after "
                "the 9 PM repair would have gone unreported. Check the broker before the open."
            )
        except Exception as e:
            logger.error("evening_verify_heartbeat: telegram failed on a REAL alert: %s", e)
            summary["telegram_error"] = str(e)
        await log_audit_event(
            "evening_verify_heartbeat_stale",
            f"evening verifier liveness ALERT ({verdict['reason']}): latest {latest_iso}, "
            f"expected >= {cutoff.isoformat()}",
            detail=str(summary),
        )
    else:
        await log_audit_event(
            "evening_verify_heartbeat_ok",
            f"evening verifier alive: latest {latest_iso} >= cutoff {cutoff.isoformat()}",
            detail=str(summary),
        )
    return summary


def _now_et() -> datetime:
    """tz-aware now() in ET. Isolated so tests can monkeypatch it without touching the clock."""
    return datetime.now(_ET)


async def run_health_heartbeat(conn=None) -> dict[str, Any]:
    """Run the guard's own HEARTBEAT (PLAN #370 increment 4) — detect "the silent-failure guard
    itself hasn't run".

    Queries the most-recent timestamp across the four sweep audit events. If the latest is OLDER than
    the expected cutoff (the most-recent mon-fri 17:30 ET) — or there is NO sweep audit at all — the
    guard has gone dark → ONE grouped Telegram. If fresh → audit-only (`health_heartbeat_ok`).

    INDEPENDENCE: must be hosted in a DIFFERENT scheduled job than the sweeps (intended: the 09:00
    morning briefing). Do NOT call from `_post_nightly_audit_job` — that would re-create the single
    point of failure this exists to remove.

    LOUD ON FAILURE (deliberately the OPPOSITE of the sweeps' swallow-and-report-clean pattern): if the
    DB query / check itself throws, we send a DEGRADED Telegram, log at ERROR, and write a
    `health_heartbeat_error` audit — we NEVER fall through to `health_heartbeat_ok`. A heartbeat that
    cannot check must not pretend everything is fine; a silent heartbeat is the worst failure of all.

    Args:
        conn: optional asyncpg connection. If None, acquires one from the shared pool.

    Returns:
        Summary dict: status ("ok" | "alert" | "error"), latest_ts (iso str | None), cutoff (iso str).
    """
    if conn is None:
        pool = await get_pool()
        async with pool.acquire() as acquired:
            return await run_health_heartbeat(acquired)

    now_et = _now_et()
    cutoff = _expected_sweep_cutoff(now_et)

    # ── The check itself — LOUD on failure (never silently "ok") ──────────────────────────────────
    try:
        latest_ts = await conn.fetchval(
            """
            SELECT MAX(created_at)
            FROM mi_audit_log
            WHERE event_type = ANY($1::text[])
            """,
            _SWEEP_AUDIT_EVENTS,
        )
    except Exception as e:
        # A heartbeat that can't run its own check must FAIL LOUD, not pretend healthy.
        logger.error("health_heartbeat: check FAILED (cannot verify guard liveness): %s", e,
                     exc_info=True)
        body = (
            "🩺 SILENT-FAILURE GUARD HEARTBEAT BROKEN — the heartbeat itself could not query the "
            f"audit log ({type(e).__name__}). It cannot confirm the health sweeps are alive; treat "
            "the guard as UNVERIFIED (PLAN #370)."
        )
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            await send_telegram_message(body)
        except Exception as te:  # even the degraded alert failed — log, but do NOT report ok
            logger.error("health_heartbeat: degraded telegram ALSO failed: %s", te)
        try:
            await log_audit_event(
                "health_heartbeat_error",
                f"heartbeat check failed: {type(e).__name__}: {e}",
                detail=str({"cutoff": cutoff.isoformat()}),
            )
        except Exception as ae:
            logger.error("health_heartbeat: error-audit write ALSO failed: %s", ae)
        return {"status": "error", "latest_ts": None, "cutoff": cutoff.isoformat(),
                "error": str(e)}

    # Normalize the timestamp to ET so the < comparison is tz-consistent (created_at is TIMESTAMPTZ;
    # asyncpg returns it tz-aware, but normalize defensively in case of a naive value).
    if latest_ts is not None and latest_ts.tzinfo is None:
        latest_ts = latest_ts.replace(tzinfo=_ET)

    verdict = _evaluate_heartbeat(latest_ts, cutoff)
    latest_iso = latest_ts.isoformat() if latest_ts is not None else None
    summary = {
        "status": "ok" if verdict is None else "alert",
        "latest_ts": latest_iso,
        "cutoff": cutoff.isoformat(),
    }

    # ── Alert ─────────────────────────────────────────────────────────────────────────────────────
    if verdict is not None:
        if verdict["reason"] == "never":
            headline = "🩺 SILENT-FAILURE GUARD HASN'T RUN — EVER"
            detail_line = ("there is NO health-sweep audit at all — the guard has never run, or its "
                          "audit log is broken.")
        else:
            age_hours = round((now_et - latest_ts).total_seconds() / 3600)
            headline = f"🩺 SILENT-FAILURE GUARD HASN'T RUN in {age_hours}h"
            detail_line = (
                f"the last health-sweep audit was {age_hours}h ago (before the expected "
                f"{cutoff.strftime('%a %H:%M')} ET run) — the 17:30 sweeps may be DEAD."
            )
        body = (
            f"{headline} — {detail_line} The health sweeps that catch silent failures appear to have "
            "stopped; the system is currently BLIND to the silent-failure class (PLAN #370). Check "
            "the 17:30 post-nightly audit job."
        )
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            await send_telegram_message(body)
        except Exception as e:
            logger.error("health_heartbeat: telegram send failed on a REAL alert: %s", e)
            summary["telegram_error"] = str(e)

        await log_audit_event(
            "health_heartbeat_stale",
            f"guard liveness ALERT ({verdict['reason']}): latest sweep audit {latest_iso}, "
            f"expected ≥ {cutoff.isoformat()}",
            detail=str(summary),
        )
    else:
        # Fresh → audit-only (do NOT Telegram a healthy heartbeat — Telegram is for real failures).
        await log_audit_event(
            "health_heartbeat_ok",
            f"guard alive: latest sweep audit {latest_iso} ≥ cutoff {cutoff.isoformat()}",
            detail=str(summary),
        )

    return summary


# ══════════════════════════════════════════════════════════════════════════════════════════════
# INCREMENT 2 — PERSISTENCE-TRACKING (the SELF-POISON fix, PLAN #370). The operator's exact pain.
# ══════════════════════════════════════════════════════════════════════════════════════════════
#
# THE GAP (the KNOWN LIMITATION documented in increment 1's docstring + pinned by
# test_persistent_null_self_silences_known_limitation): the null-rate sweep alerts DAY-1/2 of a
# silent null, then SELF-SILENCES. As the persisting null walks into its own rolling 30-date
# baseline, the baseline non-null rate drops below 95% and the alert goes quiet. The 200MA was null
# for ~3 WEEKS; the sweep catches it day-1 then goes dark — the EXACT "looked fine for weeks" mode
# #370 exists to kill. (Identical shape for job-liveness: K consecutive empty run-dates flag, then
# as the broken run-dates age out of the K-window the sweep quiets while the job stays dead.)
#
# THE FIX: a STATE table (`mi_health_open_flags`) + a DIRECT re-check that is DECOUPLED from the
# rolling baseline. Each sweep, AFTER it computes its current flags, calls `reconcile_health_flags`:
#   (a) UPSERT each current flag → state ('open'; first_flagged set on insert, kept on update).
#   (b) For each OPEN state row of this check_kind whose target is NOT in current_flags, it either
#       RESOLVED (the column repopulated / the job produced rows) OR SELF-POISONED (the rolling
#       baseline went quiet but the underlying break PERSISTS). We DISTINGUISH by calling
#       `recheck_fn(target_key)` — the CRUX — which checks the UNDERLYING condition DIRECTLY (latest
#       row still null? latest successful run-date still empty?), NOT the baseline. Still-broken →
#       keep 'open' + re-alert on a once/day cadence (the persistence-nag); healthy → 'resolved'.
#
# WHY THE DIRECT RE-CHECK IS THE WHOLE POINT (and must NOT reuse the baseline-gated evaluators):
# `_evaluate_column` / `_evaluate_job_liveness` carry the ≥95%-over-30d / K-consecutive baseline
# gate that is EXACTLY what self-poisons. A recheck that reused them would self-silence in lockstep
# with the sweep → the persistence-nag would be a silent no-op. So the recheck fns below read ONLY
# the latest-date condition (fractions[0] == 0.0 for null; latest run-date count < min for job),
# reusing the sweep's data-pulling primitives but NONE of its baseline decision logic.
#
# CADENCE: a still-open flag re-alerts at most ONCE PER ET DAY (last_alerted < today → nag + bump).
# Not every run = no spam; not never = the whole point. The day a flag self-poisons out of
# current_flags, the sweep goes silent and reconcile becomes the SOLE alerter → ≤1 Telegram/target/day.

# Re-alert cadence: a persistent open flag re-nags at most once per ET day (compared on last_alerted).
_NAG_CADENCE_DAYS = 1


# ── The CRUX: the two CONCRETE direct re-check fns. ──────────────────────────────────────────────
# Each takes (conn, target_key) and returns True iff the UNDERLYING condition is STILL broken, by
# reading the LATEST-DATE condition DIRECTLY — never the rolling baseline (that is what self-poisons).
# The operator threads these into the sweeps as the recheck_fn for their check_kind.


def _parse_null_target(target_key: str) -> tuple[str, str]:
    """'mi_market_regime.spy_vs_200ma' → ('mi_market_regime', 'spy_vs_200ma'). rsplit on the LAST
    dot so a column containing no dot is safe (table names here never contain a dot)."""
    table, column = target_key.rsplit(".", 1)
    return table, column


def _parse_job_target(target_key: str) -> tuple[str, str]:
    """'theme_synthesis:mi_theme_candidates_shadow' → ('theme_synthesis', 'mi_theme_candidates_shadow')."""
    job_id, table = target_key.split(":", 1)
    return job_id, table


async def _recheck_null_flag(conn, target_key: str) -> bool:
    """DIRECT re-check for a null_sweep flag: is `table.column` STILL entirely null in its LATEST date?

    The crux of the self-poison fix. We pull the per-date non-null fractions (reusing the sweep's own
    `_per_date_fractions`) but apply ONLY the latest-date trigger (`fractions[0] == 0.0`) — we do NOT
    call `_evaluate_column`, whose ≥95%-baseline gate is the very thing that self-silences once the
    null has aged into the baseline. The date_col comes from `_NULL_SWEEP_TABLES` so the direct check
    can't drift from what the sweep checks. Returns True = still broken (keep nagging), False = healthy.
    """
    table, column = _parse_null_target(target_key)
    date_col = next((dc for (t, dc) in _NULL_SWEEP_TABLES if t == table), None)
    if date_col is None:
        # Target not in the swept-tables config — can't re-check directly. Conservative: treat as
        # still-broken (keep-open) so a config gap can't silently RESOLVE a real break.
        logger.warning("recheck_null_flag: %s not in _NULL_SWEEP_TABLES — keeping open", table)
        return True
    date_rows = await _per_date_fractions(conn, table, date_col, [column])
    fractions = _fractions_for_column(date_rows, column)
    if not fractions:
        # No rows at all for this table/date → the latest date produced nothing. That's a job-liveness
        # concern, not a null-fill; we can't confirm a fill, so keep-open (don't silently resolve).
        return True
    return fractions[0] == 0.0  # latest date STILL entirely null → still broken


async def _recheck_job_liveness_flag(conn, target_key: str) -> bool:
    """DIRECT re-check for a job_liveness flag: did the job's LATEST successful run-date STILL produce
    fewer than min_expected_rows?

    Decoupled from the sweep's K-consecutive cadence gate (which self-silences as broken run-dates age
    out of the K-window). We look ONLY at the most-recent successful trading-day run-date and ask "did
    that run produce rows?" — reusing `_successful_run_dates` + `_new_rows_on_date`, never
    `_evaluate_job_liveness`. min_expected_rows/date_col come from `_JOB_OUTPUT_CHECKS`. Returns True =
    still broken (latest run still empty), False = healthy (the job produced rows again).
    """
    job_id, table = _parse_job_target(target_key)
    cfg = next((c for c in _JOB_OUTPUT_CHECKS if c[0] == job_id and c[2] == table), None)
    if cfg is None:
        logger.warning("recheck_job_liveness_flag: %s not in _JOB_OUTPUT_CHECKS — keeping open",
                       target_key)
        return True  # config gap → conservative keep-open (never silently resolve a real break)
    _job_id, _label, _table, date_col, min_rows, _k = cfg
    run_dates = await _successful_run_dates(conn, job_id, limit=1)
    if not run_dates:
        # No recent successful run to judge against → can't confirm the job produced output. Keep-open
        # (a non-running job is heartbeat's concern, but we must not silently resolve a persisted break).
        return True
    count = await _new_rows_on_date(conn, table, date_col, run_dates[0])
    return count < min_rows  # latest successful run STILL produced too few rows → still broken


# ── The reconcile driver: UPSERT current flags + nag/resolve persisted ones. ─────────────────────


def _null_flag_target_key(f: dict[str, Any]) -> str:
    """Stable target_key for a null_sweep flag dict: 'table.column'."""
    return f"{f['table']}.{f['column']}"


def _job_flag_target_key(f: dict[str, Any]) -> str:
    """Stable target_key for a job_liveness flag dict: 'job_id:table'."""
    return f"{f['job_id']}:{f['table']}"


async def reconcile_health_flags(
    conn,
    check_kind: str,
    current_flags: list[dict[str, Any]],
    recheck_fn,
    *,
    key_fn,
    detail_fn=None,
) -> dict[str, Any]:
    """Persistence-tracking reconcile for ONE check_kind (PLAN #370 increment 2) — the self-poison fix.

    Called by a sweep AFTER it computes `current_flags`. Two passes, both scoped to `check_kind`:
      (a) UPSERT each current flag → `mi_health_open_flags` (status='open'; first_flagged set on
          INSERT, kept on open→open UPDATE, RESET on resolved→open re-break). No alert here — the
          sweep already day-1/2 alerts everything in current_flags; we just record state.
      (b) For each OPEN row of this check_kind whose target is NOT in current_flags: call
          `recheck_fn(conn, target_key)` — the DIRECT, baseline-decoupled re-check.
            still-broken → keep 'open'; re-alert at most once/ET-day (the persistence-nag).
            healthy      → mark 'resolved' (optional ✅ recovered note).
          recheck_fn raising → KEEP OPEN + log (never silently resolve on a broken re-check — that
          would re-introduce the exact silent failure this increment kills).

    Args:
        check_kind:    'null_sweep' | 'job_liveness' — scopes every query (a null reconcile must not
                       touch job rows).
        current_flags: the flag dicts the sweep just produced (may be empty — a clean sweep still must
                       nag persisted flags + resolve fixed ones).
        recheck_fn:    async (conn, target_key) -> bool. True = still broken. The CRUX.
        key_fn:        flag dict -> target_key (`_null_flag_target_key` / `_job_flag_target_key`).
        detail_fn:     optional flag dict -> detail str stored on the state row.

    Returns: summary dict {upserted, nagged, resolved, still_open, errors} for the caller's audit.

    Robust by design: the whole body is wrapped so a reconcile failure can NEVER take down the sweep
    that called it (a health guard whose own bookkeeping crashes the guard is the worst failure).
    """
    summary: dict[str, Any] = {
        "check_kind": check_kind,
        "upserted": 0, "nagged": 0, "resolved": 0, "still_open": 0,
        "nags": [], "resolutions": [], "errors": [],
    }
    try:
        today = et_today()
        current_keys: set[str] = set()

        # ── (a) UPSERT current flags ──────────────────────────────────────────────────────────────
        for f in current_flags:
            key = key_fn(f)
            current_keys.add(key)
            detail = detail_fn(f) if detail_fn else ""
            # first_flagged: today on INSERT; kept on open→open; RESET to today on resolved→open
            # (a re-break after a healthy gap shouldn't report an inflated "STILL BROKEN (Nd)").
            await conn.execute(
                """
                INSERT INTO mi_health_open_flags
                    (check_kind, target_key, first_flagged, last_alerted, status, detail, updated_at)
                VALUES ($1, $2, $3, NULL, 'open', $4, NOW())
                ON CONFLICT (check_kind, target_key) DO UPDATE SET
                    status = 'open',
                    detail = EXCLUDED.detail,
                    updated_at = NOW(),
                    first_flagged = CASE
                        WHEN mi_health_open_flags.status = 'resolved' THEN EXCLUDED.first_flagged
                        ELSE mi_health_open_flags.first_flagged
                    END
                """,
                check_kind, key, today, detail,
            )
            summary["upserted"] += 1

        # ── (b) Reconcile OPEN rows NOT in current_flags: nag (still-broken) or resolve (healthy) ──
        open_rows = await conn.fetch(
            """
            SELECT target_key, first_flagged, last_alerted, detail
            FROM mi_health_open_flags
            WHERE check_kind = $1 AND status = 'open'
            """,
            check_kind,
        )
        for row in open_rows:
            target_key = row["target_key"]
            if target_key in current_keys:
                continue  # still in current_flags → the sweep is alerting it; reconcile (a) handled it

            # The CRUX: DIRECT re-check, decoupled from the rolling baseline that self-poisoned.
            try:
                still_broken = await recheck_fn(conn, target_key)
            except Exception as e:  # a broken re-check must KEEP-OPEN, never silently resolve
                logger.warning("reconcile_health_flags: recheck %s/%s failed: %s — keeping open",
                               check_kind, target_key, e)
                summary["errors"].append({"target_key": target_key, "error": str(e)})
                summary["still_open"] += 1
                continue

            if still_broken:
                summary["still_open"] += 1
                last_alerted = row["last_alerted"]
                due = last_alerted is None or (today - last_alerted).days >= _NAG_CADENCE_DAYS
                if due:
                    days_open = (today - row["first_flagged"]).days + 1  # day-1 reads as "1d"
                    await _send_persistence_nag(check_kind, target_key, days_open, row["first_flagged"])
                    await conn.execute(
                        """
                        UPDATE mi_health_open_flags SET last_alerted = $3, updated_at = NOW()
                        WHERE check_kind = $1 AND target_key = $2
                        """,
                        check_kind, target_key, today,
                    )
                    summary["nagged"] += 1
                    summary["nags"].append({"target_key": target_key, "days_open": days_open})
            else:
                # The underlying condition healed → resolve + optional ✅ recovered note.
                await conn.execute(
                    """
                    UPDATE mi_health_open_flags SET status = 'resolved', updated_at = NOW()
                    WHERE check_kind = $1 AND target_key = $2
                    """,
                    check_kind, target_key,
                )
                summary["resolved"] += 1
                summary["resolutions"].append(target_key)
                await _send_recovery_note(check_kind, target_key)

    except Exception as e:  # reconcile must NEVER take down the sweep that called it
        logger.warning("reconcile_health_flags: %s reconcile failed: %s", check_kind, e)
        summary["errors"].append({"reconcile": str(e)})

    return summary


async def _send_persistence_nag(check_kind: str, target_key: str, days_open: int, first_flagged) -> None:
    """The persistence-nag Telegram — a STILL-BROKEN flag the rolling sweep has gone quiet on.
    Names the target + days-open + since-date. Lazy import so a Telegram issue can't break tests."""
    body = (
        f"🩺 STILL BROKEN ({days_open}d): `{target_key}` "
        f"{'null' if check_kind == 'null_sweep' else 'producing nothing'} since "
        f"{first_flagged.isoformat() if hasattr(first_flagged, 'isoformat') else first_flagged}. "
        "The rolling-baseline sweep self-silenced, but a direct re-check confirms it's STILL "
        "broken (PLAN #370). It will keep nagging daily until the underlying signal repopulates."
    )
    try:
        from agents.market_intelligence.briefing import send_telegram_message
        await send_telegram_message(body)
    except Exception as e:
        logger.warning("persistence_nag: telegram send failed for %s: %s", target_key, e)


async def _send_recovery_note(check_kind: str, target_key: str) -> None:
    """Optional ✅ recovered note when a persisted flag's underlying condition heals. Best-effort."""
    body = (
        f"✅ recovered: `{target_key}` "
        f"({'column repopulated' if check_kind == 'null_sweep' else 'job producing rows again'}) "
        "— a direct re-check confirms the silent break is fixed (PLAN #370)."
    )
    try:
        from agents.market_intelligence.briefing import send_telegram_message
        await send_telegram_message(body)
    except Exception as e:
        logger.warning("recovery_note: telegram send failed for %s: %s", target_key, e)


# ══════════════════════════════════════════════════════════════════════════════════════════════
# ROW-COUNT DRIFT sweep (#340) — the delta-check that replaces trusting a FROZEN floor
# ══════════════════════════════════════════════════════════════════════════════════════════════
#
# `audit_run(job_id, expected_min_rows=N)` compares each run against a HAND-PINNED N. That
# constant rots, and its rot is silent in the worst direction: when the real distribution steps
# DOWN for a legitimate reason, the job sits `empty_result` forever and the red light stops
# meaning anything. Twice now:
#   • #263 (2026-06-10) 5000 → 3500 after a universe change.
#   • #286 (2026-06-15) added a liquidity floor: nightly rows 3,888-4,008 → 2,467-2,530. The
#     stale 3500 pin left `nightly_data_pull` empty_result EVERY market day for 2+ WEEKS — a
#     permanently-red signal nobody read — until it was recalibrated 3500 → 2200 on 7/02.
#
# Operator's design (#340): alert on a >X% night-over-night DROP vs the TRAILING MEDIAN rather
# than vs a frozen baseline — catches a genuine collapse AND auto-adapts to an intended step
# without the deadlock, plus a one-time transition note so an intended step-down is NOTED once
# rather than silent.
#
# TWO signals, because they catch opposite failures:
#   A. DROP        — latest run is >DROP_PCT below the trailing median → the data broke.
#   B. STALE FLOOR — the job keeps tripping `empty_result` while its row counts are STABLE →
#                    the PIN is wrong, not the data. This is the #286 class specifically, and
#                    signal A alone would never catch it: after the step, the new level becomes
#                    the median and the drop check goes quiet — correctly — while the frozen pin
#                    stays red forever. B is what turns 2+ weeks of unread red into one alert.
#
# ADDITIVE, deliberately. `expected_min_rows` stays as the absolute-catastrophe floor (it catches
# a 0-row run on day one, before any median exists). Signal A is the sensitive relative check;
# together they cover sudden collapse, slow rot, and miscalibration. Removing the pin in favour
# of the median alone would lose the cold-start guarantee.
#
# Calibration against the real incident: the #286 step was −36.5% (3,888 → 2,467); ordinary
# wobble INSIDE the post-step band (2,467-2,530) is ~2.5%. DROP_PCT = 25% sits well clear of the
# noise and well under the real step. `_MIN_HISTORY` keeps a thin history from alerting at all.

_ROWCOUNT_DROP_PCT = 0.25      # >25% below the trailing median → flag
# ⚠ Added 2026-08-01 after the FIRST live run, which found exactly one "drop": `shadow_orb_entry`
# at 0 rows vs a median of 1 = a 100% collapse. It was a Saturday. On a job that normally writes
# a single row, any quiet day is a 100% drop — pure noise, and noise is how a guard gets muted
# and then misses the real failure (the calibration risk this file already warns about). A
# percentage is only meaningful once the median is big enough for a percentage to mean anything;
# below this, the ABSOLUTE `expected_min_rows` floor is the right instrument and already runs.
_ROWCOUNT_MIN_MEDIAN = 20      # medians under this are too small for a % drop to carry signal
_ROWCOUNT_MIN_HISTORY = 5      # need this many prior runs before the median means anything
_ROWCOUNT_WINDOW = 10          # trailing runs forming the median
_STALE_FLOOR_MIN_RUNS = 3      # consecutive empty_results before we suspect the PIN
_STALE_FLOOR_STABILITY = 0.10  # ...and only if those runs' spread is within 10% of their median


async def run_row_count_drift_sweep() -> dict[str, Any]:
    """#340 — flag row-count DROPS against a trailing median, and PINS that have gone stale.

    Returns `{"jobs_scanned": n, "drops": [...], "stale_floors": [...], "errors": [...]}`.
    Never raises: a health guard that dies silently is the failure it exists to prevent.
    """
    out: dict[str, Any] = {"jobs_scanned": 0, "drops": [], "stale_floors": [], "errors": []}
    try:
        pool = await get_pool()
        async with pool.acquire() as c:
            rows = await c.fetch(
                """
                SELECT job_id, started_at, status, rows_written, expected_min_rows
                FROM mi_job_runs
                WHERE rows_written IS NOT NULL
                  AND started_at >= NOW() - INTERVAL '45 days'
                ORDER BY job_id, started_at DESC
                """
            )
    except Exception as e:
        logger.error("row_count_drift: query failed: %s", e, exc_info=True)
        out["errors"].append(f"query: {e}")
        return out

    # Judge each run ONCE: a job whose newest run predates the previous sweep was already judged on
    # it. Without this a job that stops running (retired, like sugar_babies_cohort_refresh 2026-11-09)
    # re-pages its last run every weekday until it ages out of the 45-day window. Fails open: no
    # previous sweep (or a failed read) judges every job, as before.
    prev_sweep = None
    try:
        async with pool.acquire() as c:
            prev_sweep = await c.fetchval(
                "SELECT MAX(created_at) FROM mi_audit_log WHERE event_type = 'row_count_drift_sweep'")
    except Exception as e:
        logger.warning("row_count_drift: previous-sweep lookup failed (judging every job): %s", e)
    if not isinstance(prev_sweep, datetime):
        prev_sweep = None

    by_job: dict[str, list] = {}
    for r in rows:
        by_job.setdefault(r["job_id"], []).append(r)

    for job_id, runs in by_job.items():
        try:
            out["jobs_scanned"] += 1
            if prev_sweep is not None and runs[0]["started_at"] <= prev_sweep:
                continue                                          # no new run since the last sweep
            counts = [int(r["rows_written"]) for r in runs]      # newest first
            # The flag scan writes nothing on a market holiday on purpose (flag_detector.run_flag_scan).
            if (job_id == "flag_continuation_scan" and counts[0] == 0
                    and not _is_trading_day(runs[0]["started_at"].astimezone(_ET).date())):
                continue
            latest, history = counts[0], counts[1:1 + _ROWCOUNT_WINDOW]
            if len(history) < _ROWCOUNT_MIN_HISTORY:
                continue                                          # thin history → cannot judge

            median = statistics.median(history)
            if median >= _ROWCOUNT_MIN_MEDIAN and latest < median * (1 - _ROWCOUNT_DROP_PCT):
                out["drops"].append({
                    "job_id": job_id, "latest": latest, "median": median,
                    "drop_pct": round((1 - latest / median) * 100, 1),
                    "at": runs[0]["started_at"],
                })

            # Signal B — the pin, not the data. Consecutive empty_results whose row counts are
            # TIGHT means the job is producing a stable new normal that the pin no longer admits.
            leading = 0
            for r in runs:
                if r["status"] != "empty_result":
                    break
                leading += 1
            if leading >= _STALE_FLOOR_MIN_RUNS:
                s_counts = counts[:leading]
                s_med = statistics.median(s_counts)
                spread = (max(s_counts) - min(s_counts)) / s_med if s_med else 1.0
                if spread <= _STALE_FLOOR_STABILITY:
                    out["stale_floors"].append({
                        "job_id": job_id, "consecutive": leading,
                        "stable_at": int(s_med),
                        "expected_min_rows": runs[0]["expected_min_rows"],
                        "spread_pct": round(spread * 100, 1),
                    })
        except Exception as e:                       # one bad job must not kill the sweep
            logger.warning("row_count_drift: job %s failed: %s", job_id, e)
            out["errors"].append(f"{job_id}: {e}")

    await _emit_row_count_drift(out)
    return out


async def _emit_row_count_drift(out: dict[str, Any]) -> None:
    """Audit row always; ONE grouped Telegram only when there is something to act on."""
    try:
        await log_audit_event(
            "row_count_drift_sweep",
            f"{out['jobs_scanned']} jobs · {len(out['drops'])} drop(s) · "
            f"{len(out['stale_floors'])} stale floor(s) · {len(out['errors'])} error(s)",
            json.dumps(out, default=str),
        )
    except Exception as e:
        logger.warning("row_count_drift: audit log failed: %s", e)

    if not out["drops"] and not out["stale_floors"]:
        return                                    # Telegram is reserved for real failures
    lines = ["*Row-count drift*", "```"]
    for d in out["drops"]:
        lines.append(f"DROP  {d['job_id']}: {d['latest']} vs median {int(d['median'])} "
                     f"(-{d['drop_pct']}%)")
    for s in out["stale_floors"]:
        lines.append(f"PIN?  {s['job_id']}: {s['consecutive']} straight empty_result at a stable "
                     f"~{s['stable_at']} rows (pin {s['expected_min_rows']}) — recalibrate")
    lines.append("```")
    if out["stale_floors"]:
        lines.append("_PIN? = the floor looks stale, not the data — this is the #286 class._")
    try:
        from agents.market_intelligence.briefing import send_telegram_message
        await send_telegram_message("\n".join(lines))
    except Exception as e:
        logger.warning("row_count_drift: telegram send failed: %s", e)

# ── DB-GROWTH CHECK (2026-08-15 capture audit) ────────────────────────────────────────────────
#
# WHY. The capture audit relaxed retention (mi_ep_alerts kept forever, mi_intraday_bars 120d → 5y,
# minute bars now persisted for every alert ticker-day) on measured storage maths: whole DB 1.2 GB,
# planned growth ~1.3-1.7 GB/yr, 58 GB free. The operator's condition: unbounded retention must not
# be able to SURPRISE us. This check makes the maths a standing measurement instead of a one-off.
#
# HOW IT DECIDES TO SPEAK (a guard that always fires is not a guard): every night it records DB
# size + the largest tables as a `db_growth_check` audit row — the audit log IS the baseline store,
# no new table (the inert-sweep/theme-quality idiom). It compares against its own row from ~a week
# ago and Telegrams ONLY when the pro-rated weekly growth exceeds _DB_GROWTH_ALERT_BYTES (~10x the
# planned ~30 MB/wk — legit spikes like a heavy earnings week ≈ 30 MB or a one-off backfill ≈
# 100-200 MB stay under it) OR total size crosses _DB_SIZE_CEILING_BYTES (half the disk headroom —
# the "someone should look regardless of rate" line). First week (no baseline yet) → audit row
# only, silent. A firing that persists re-announces at most weekly (_DB_GROWTH_DEDUPE_DAYS).
_DB_GROWTH_MIN_BASELINE_AGE_DAYS = 6      # newest own row at least this old = the comparison point
_DB_GROWTH_MAX_BASELINE_AGE_DAYS = 45     # older than this (long downtime) → treat as no baseline
_DB_GROWTH_ALERT_BYTES = 300 * 1024**2    # pro-rated PER-WEEK growth above this speaks
_DB_SIZE_CEILING_BYTES = 30 * 1024**3     # absolute size above this speaks regardless of rate
_DB_GROWTH_DEDUPE_DAYS = 6                # a persisting condition re-announces at most weekly
_DB_GROWTH_TOP_TABLES = 8


def _evaluate_db_growth(
    current_bytes: int, baseline_bytes: int | None, baseline_age_days: float | None,
) -> dict[str, Any] | None:
    """Pure decision, isolated so it is testable mock-free (the file's idiom).

    Returns a flag dict or None. Growth is pro-rated to a 7-day rate because the
    baseline row's age floats (~6-45 days after downtime) — 300 MB over 6 weeks
    is on-plan, 300 MB over 6 days is 10x plan.
    """
    if current_bytes > _DB_SIZE_CEILING_BYTES:
        return {"kind": "ceiling", "current_bytes": current_bytes,
                "ceiling_bytes": _DB_SIZE_CEILING_BYTES}
    if (
        baseline_bytes is None or baseline_age_days is None
        or baseline_age_days < _DB_GROWTH_MIN_BASELINE_AGE_DAYS
        or baseline_age_days > _DB_GROWTH_MAX_BASELINE_AGE_DAYS
    ):
        return None                      # no usable baseline yet → measure, stay silent
    weekly_growth = (current_bytes - baseline_bytes) * 7.0 / baseline_age_days
    if weekly_growth > _DB_GROWTH_ALERT_BYTES:
        return {"kind": "growth", "current_bytes": current_bytes,
                "baseline_bytes": baseline_bytes,
                "baseline_age_days": round(baseline_age_days, 1),
                "weekly_growth_bytes": int(weekly_growth)}
    return None


def _fmt_bytes(n: int | float) -> str:
    """Plain-words sizes for the operator message (no raw byte counts)."""
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} GB"


async def run_db_growth_check() -> dict[str, Any]:
    """Nightly DB size + largest-tables recorder; speaks only when growth is out of line.

    Returns {"db_bytes": n, "tables": {...}, "flag": dict|None, "spoke": bool, "errors": [...]}.
    Never raises — a health guard that dies silently is the failure it exists to prevent.
    """
    out: dict[str, Any] = {"db_bytes": None, "tables": {}, "flag": None,
                           "spoke": False, "errors": []}
    try:
        pool = await get_pool()
        async with pool.acquire() as c:
            out["db_bytes"] = int(await c.fetchval(
                "SELECT pg_database_size(current_database())"))
            rows = await c.fetch(
                """
                SELECT c.relname AS t, pg_total_relation_size(c.oid) AS b
                FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relkind = 'r'
                ORDER BY pg_total_relation_size(c.oid) DESC
                LIMIT $1
                """, _DB_GROWTH_TOP_TABLES)
            out["tables"] = {r["t"]: int(r["b"]) for r in rows}
            baseline = await c.fetchrow(
                """
                SELECT created_at, detail FROM mi_audit_log
                WHERE event_type = 'db_growth_check'
                  AND created_at <= NOW() - make_interval(days => $1)
                ORDER BY created_at DESC LIMIT 1
                """, _DB_GROWTH_MIN_BASELINE_AGE_DAYS)
    except Exception as e:
        logger.error("db_growth_check: measurement failed: %s", e, exc_info=True)
        out["errors"].append(f"measure: {e}")
        return out

    baseline_bytes: int | None = None
    baseline_age_days: float | None = None
    baseline_tables: dict[str, int] = {}
    if baseline is not None:
        try:
            detail = baseline["detail"]
            payload = json.loads(detail) if isinstance(detail, str) else (detail or {})
            baseline_bytes = int(payload["db_bytes"])
            baseline_tables = {k: int(v) for k, v in (payload.get("tables") or {}).items()}
            baseline_age_days = (
                datetime.now(_ET) - baseline["created_at"].astimezone(_ET)
            ).total_seconds() / 86400.0
        except (KeyError, TypeError, ValueError) as e:
            out["errors"].append(f"baseline parse: {e}")  # measure + record anyway

    out["flag"] = _evaluate_db_growth(out["db_bytes"], baseline_bytes, baseline_age_days)

    # Record tonight's measurement — this row IS next week's baseline, so it must
    # be written on every run, flagged or not, before any announce decision.
    try:
        await log_audit_event(
            "db_growth_check",
            f"db {_fmt_bytes(out['db_bytes'])}"
            + (f" · +{_fmt_bytes(out['db_bytes'] - baseline_bytes)}"
               f"/{baseline_age_days:.0f}d" if baseline_bytes is not None
               and baseline_age_days is not None else " · no baseline yet"),
            json.dumps({"db_bytes": out["db_bytes"], "tables": out["tables"]}),
        )
    except Exception as e:
        logger.warning("db_growth_check: audit log failed: %s", e)
        out["errors"].append(f"audit: {e}")

    if out["flag"] is None:
        return out

    # Dedupe: a condition that persists (especially the ceiling) must not become
    # nightly wallpaper — re-announce at most weekly. Fails OPEN (a dedupe-read
    # failure only risks a duplicate alert, never a missed one).
    try:
        pool = await get_pool()
        async with pool.acquire() as c:
            recent = await c.fetchval(
                """
                SELECT count(*) FROM mi_audit_log
                WHERE event_type = 'db_growth_alert'
                  AND created_at >= NOW() - make_interval(days => $1)
                """, _DB_GROWTH_DEDUPE_DAYS)
        if recent:
            return out
    except Exception as e:
        logger.warning("db_growth_check: dedupe read failed (will announce): %s", e)

    f = out["flag"]
    if f["kind"] == "ceiling":
        headline = (f"DB is {_fmt_bytes(f['current_bytes'])} — past the "
                    f"{_fmt_bytes(f['ceiling_bytes'])} line where retention needs a re-look")
    else:
        headline = (f"DB grew {_fmt_bytes(f['weekly_growth_bytes'])} in a week — "
                    f"~10x the planned rate ({_fmt_bytes(f['baseline_bytes'])} → "
                    f"{_fmt_bytes(f['current_bytes'])} in {f['baseline_age_days']:.0f}d)")
    grower_lines = []
    for t, b in out["tables"].items():
        delta = b - baseline_tables.get(t, 0)
        if baseline_tables and delta > 0:
            grower_lines.append((delta, f"{t}: {_fmt_bytes(b)} (+{_fmt_bytes(delta)})"))
        else:
            grower_lines.append((b, f"{t}: {_fmt_bytes(b)}"))
    grower_lines.sort(reverse=True)
    lines = ["\U0001F4BE *DB growth out of line*", headline, "```"]
    lines += [l for _, l in grower_lines[:5]]
    lines.append("```")
    try:
        from agents.market_intelligence.briefing import send_telegram_message
        out["spoke"] = bool(await send_telegram_message("\n".join(lines)))
        await log_audit_event("db_growth_alert", headline, json.dumps(f))
    except Exception as e:
        logger.warning("db_growth_check: announce failed: %s", e)
        out["errors"].append(f"announce: {e}")
    return out


# ── #543 DETECTOR-LIVENESS check (2026-08-16) ───────────────────────────────────────────────────
#
# WHY. The 2026-08-15 review-registry sweep found detectors that produced nothing for months —
# `mi_anticipation_lifecycle` (last write 2026-06-16, the #270 pin rejects every candidate),
# `mi_flag_undercut_rally` (4 rows all-time, last 2026-06-18), the sugar-baby convergence alert
# (0 fires ever since 2026-05-22 ship) — and NOTHING TOLD ANYONE. The only thing "watching" them
# was a data-gated review predicate gated on the same dead counter, so it never fired either.
# Operator: "the biggest concern i have is lack of awareness when a critical part of the system
# fails, the silent failure i keep complaining about."
#
# THE RULE, stated so it can be checked, not just trusted: for each watched table, pull the
# distinct FIRE-DAYS (calendar days it wrote >=1 row) over the trailing LOOKBACK_DAYS. Bucketing
# to days, not raw rows, matters — several of these detectors write in same-day bursts (a hot tape
# can put a dozen mi_ep_alerts rows down in an hour), and a raw-row median gap would read as
# minutes, making the busiest tables hair-trigger.
#   - >= MIN_ACTIVE_DAYS distinct fire-days in the window -> the table's OWN median gap between
#     fire-days becomes its cadence. Alarm line = CADENCE_MULTIPLIER x that median, floored at
#     MIN_THRESHOLD_DAYS (a near-daily table can't be tripped by an ordinary quiet week) and
#     capped at ABSOLUTE_FALLBACK_DAYS (real cadence data can only TIGHTEN the alarm, never loosen
#     it past what a totally-unknown detector gets — see below).
#   - < MIN_ACTIVE_DAYS fire-days -> no reliable median to derive (mi_flag_undercut_rally: 4 rows
#     ALL-TIME). Falls back to the flat ABSOLUTE_FALLBACK_DAYS floor.
#   - Zero rows ever (MAX(date_col) IS NULL) -> its own case, flagged outright as "never fired" —
#     there is no cadence to be silent relative to.
#
# WHY THIS WON'T CRY WOLF: the threshold is DERIVED from each table's own history, not one shared
# constant. A detector that legitimately fires twice a month has a ~15-day median fire-gap, so even
# the flat sparse-path floor (45d, 3x that) comfortably clears a quiet fortnight (14d) — the task's
# own example case stays silent under EITHER path. MIN_THRESHOLD_DAYS=14 exists to protect the
# opposite end (a near-daily table with a 1-day median would otherwise get a 3-day trigger from the
# multiplier alone) — a bare-minimum "give it two weeks" floor before this guard speaks at all.
# That floor is deliberately generous for the CHATTIEST tables (mi_ep_alerts, mi_9m_ep_alerts)
# because they are NOT this guard's primary job — `run_job_liveness_sweep` already watches them at
# K=1/K=3 day-granularity via `_JOB_OUTPUT_CHECKS`, and the null-rate sweep covers their columns.
# This guard exists for the RARE detectors nothing else watches; a slower trigger on the tables
# that are already covered elsewhere is an acceptable trade, not a hole.
#
# COLD START: several watched tables are ALREADY dark by this rule on day one. All fresh flags from
# one run batch into ONE Telegram message — day one reads as a single "these are dark" line, not a
# stream. Re-announce is PER-TABLE (mirrors `run_inert_sweep_check`'s once-per-lane idiom, windowed
# instead of permanent — a table's condition can resolve, a permanent dedupe would silence it
# forever) and capped at once per DEDUPE_DAYS: these are structural defects, not daily conditions,
# so nightly repetition of an already-known dark table is wallpaper. A per-table (not one shared
# global) dedupe matters — a stale global count would let one already-announced table suppress a
# DIFFERENT table going dark days later, folding a fresh finding into an old one's silence window.
#
# COLUMN CHOICE, why it is NOT always the business date column: `mi_anticipation_lifecycle` rows are
# UPSERT-style (`PRIMARY KEY (ticker, gap_day)`) — a row's business dates (armed_date, coiled_date,
# ...) get REWRITTEN by state-advancing UPDATEs on the SAME row, so they would read "fresh" even
# when no NEW candidate has been seeded in months (exactly the #270-pin failure: nothing new is
# ever created, existing rows just sit). `created_at` is set once at INSERT and never touched again
# on that table, so it is the true "did a new candidate get seeded" signal — used ONLY for this one
# table, called out explicitly in the registry below.
#
# `mi_ep_alerts` NEEDS A LIVE-ROWS FILTER: it carries replay/backtest rows (`source='historical_scan'`,
# #268) sharing the table across a ~12-month span. An unfiltered read could see a REPLAY BATCH's
# rows (a fresh `created_at`, an old `alert_date`, or vice versa depending on the batch) and read a
# genuinely dead LIVE detector as active — the exact false-negative this guard exists to prevent.
# `LIVE_SOURCE_SQL` (db.py) is the canonical filter; applied here via the registry's extra-WHERE slot.
#
# THE LINE: telemetry only. This reads output tables and writes to mi_audit_log / Telegram — it does
# not touch any detector, gate, alert, entry, exit, or sizing path.
#
# KNOWN GAP, named not built: the sugar-baby convergence alert (0 fires ever, #543's own headline
# example) is an `mi_audit_log` event (`sugar_baby_convergence_alert`), not an output TABLE — this
# check is table-shaped and does not cover it. Left as a named follow-on, not silently dropped.
#
# 2026-08-16 cleanup review, finding 1 Fix B: the two shadow recorders that can fail
# 100% SILENTLY (exit_path_shadow.py / alert_rank_shadow.py — see their own headers)
# were the exact failure class this registry exists to catch, and were themselves
# excluded from it. Both DATE columns below are the modules' own business-date
# columns (`trading_day` / `alert_date`), NOT `computed_at` — `_detector_liveness_col_is_timestamp`
# is name-based (`== "created_at"`), so a timestamptz column here would silently mis-key
# as a plain DATE, crash the per-table try/except, and the table would just never get
# checked (the failure class this whole registry exists to prevent). ⚠ Both tables are
# EMPTY as of this commit — they read as `never_fired` until their first scheduled run
# (17:50 / 17:53 ET respectively).
#
# 2026-08-17 follow-up: the line above was aspirational, not implemented — this whole
# check runs inside post_nightly_audit at 17:30 ET, TWENTY MINUTES BEFORE either writer's
# own cron slot, so on deploy night both tables alarmed immediately ("Detectors gone
# quiet ... 0 rows ever") despite being perfectly healthy; a table simply cannot have
# written yet when the check that judges it runs first. A same-day clock comparison can't
# fix this: the checker precedes the writer EVERY evening, forever, so "hasn't fired yet
# today" is true on night 1 AND on night 1000 of a genuinely broken detector — it would
# suppress permanently, not just once. Fixed instead via `_evaluate_table_liveness`'s own
# run history (see `run_detector_liveness_check`): a `never_fired` table is only silenced
# the FIRST calendar day it is ever seen never_fired; if it is still never_fired on any
# later day, that means a full day-night cycle already passed with its writer given every
# chance, and it alarms for real. Self-resolving on first fire is genuinely true now.
_DETECTOR_LIVENESS_TABLES: tuple[tuple[str, str, str, str | None], ...] = (
    # (table, label, date/timestamp column, extra WHERE clause or None)
    # RETIRED 2026-08-31 — `mi_anticipation_lifecycle` is not a broken detector, it is a
    # SUPERSEDED one, and a watch on a deliberately-dead table cries wolf weekly forever
    # (the #604 class). Ground truth checked tonight, not assumed: the table holds 19 rows,
    # ALL written 2026-06-16 17:35:01-17:35:11 ET — one cycle, ten seconds, never again.
    # That matches the #327 Stage-0 teardown exactly (the #270 machine ran once; its entry
    # layer never ran because `replay()` re-gates +40% internally). Family A is literally
    # "reset of #270" and #327 IS the replacement — whose table `mi_delayed_entry_watch` is
    # registered below and FIRED ITS FIRST REAL RUN TONIGHT (4,414 rows / 871 tickers /
    # 1,269 lane members, 2026-08-31 17:57-18:46 ET). The old watch came off only AFTER the
    # replacement wrote, never before ([[a-rule-is-not-live-until-it-has-fired-once]]).
    # If the #270 anticipation machine is ever revived, re-add this line with it.
    ("mi_flag_undercut_rally", "flag undercut & rally", "ur_date", None),
    ("mi_flag_breaks", "flag breaks", "break_date", None),
    ("mi_htf_breakout_shadow", "HTF breakout shadow", "break_date", None),
    ("mi_consolidation_entry_shadow", "consolidation entry shadow", "entry_date", None),
    # RETIRED 2026-09-23 — `mi_9m_ep_alerts` is not a broken detector, it is a GATED-OFF
    # one, and a watch on a deliberately-silenced writer cries wolf forever (the same
    # #604 class the mi_anticipation_lifecycle removal above already fixed once). Ground
    # truth checked tonight: `9m_day2` has been permanently gated off since 2026-09-08
    # (`scheduler.py::_9m_scan_job`: `if not await should_run("9m_day2"): return` — the
    # strategy row itself is `mi_strategies.9m_day2` phase='deprecated', enabled=false).
    # The table isn't dead by accident, it's dead by design, so every night since 09-08
    # this watch alarmed on exactly the outcome the gate exists to produce. If 9m_day2 is
    # ever re-enabled, re-add this line with it.
    ("mi_ep_alerts", "EP alerts", "alert_date", LIVE_SOURCE_SQL),
    ("mi_exit_path_shadow", "exit-path shadow", "trading_day", None),
    ("mi_alert_rank_shadow", "alert-rank shadow", "alert_date", None),
    # Shortlist pre-score counterfactual (2026-08-22): written every scan tick with
    # >=1 candidate — a silent writer here means the gap-vs-prescore record has
    # stopped accruing (the 100%-silent recorder class this registry exists for).
    ("mi_ep_shortlist_shadow", "EP shortlist pre-score shadow", "scan_date", None),
    # #327 delayed-entry watch lane (2026-08-30): written every evening while ANY name
    # is inside its 20-session window — and the lane is SILENT by operator ruling (no
    # Telegram even on job failure), so this registry is its ONLY watchdog. Keyed on
    # the plain-DATE business column `session_date` (a timestamptz here would silently
    # never be checked — the name-based `created_at` rule below). The trigger table is
    # deliberately NOT registered: rungs legitimately go quiet for weeks in a quiet
    # tape, and a false liveness alarm on a genuinely quiet detector is exactly the
    # noise class this registry avoids — the watch table covers the writer, and both
    # tables are written by the same job.
    ("mi_delayed_entry_watch", "delayed-entry watch lane (#327)", "session_date", None),
    # #702 P6 (2026-10-17): the Consolidation Breakout forward shadow - SILENT on a normal night (a crash
    # pages through audit_wrap; a `success` run whose writer wrote nothing is the one failure audit_wrap
    # cannot see). The watch table writes ~200 rows every market night, keyed on the plain-DATE business
    # column `scan_date` (created_at/updated_at are timestamptz and would silently never be checked).
    # The entry / exit tables are deliberately NOT registered: breakouts legitimately go quiet.
    ("mi_consolidation_breakout_watch", "Consolidation Breakout watch (#702)", "scan_date", None),
    # #533 slot-ranking watch (2026-08-30): written on EVERY process_new_alerts_live
    # invocation with >=1 HIGH alert on the board, and SILENT by convention (no
    # Telegram on any path) — so this registry is its only watchdog. Keyed on the
    # plain-DATE business column `alert_date` (recorded_at/created_at are timestamptz
    # and would silently never be checked — the name-based `created_at` rule).
    ("mi_ep_slot_rank_shadow", "EP slot-rank watch (#533)", "alert_date", None),
    # #624 (2026-09-04): the low-cap lane's two SILENT recorders (no Telegram on any path).
    # `mi_lowcap_lane_signals` is written by a DETACHED task off the scan tick (~0.7 rows a
    # session on the evidence, so a quiet week can read as silence — the sparse branch's
    # absolute fallback governs, and a false alarm here is a cheap re-check, whereas a dead
    # writer would silently stall the only evidence the lane exists to produce).
    # `mi_lowcap_lane_replays` is the nightly walker's table, keyed on the plain-DATE
    # `settled_session` like its #593/#617 siblings (recorded_at/updated_at are timestamptz
    # and would silently never be checked — the name-based `created_at` rule).
    ("mi_lowcap_lane_signals", "low-cap lane signals (#624)", "scan_date", None),
    ("mi_lowcap_lane_replays", "low-cap lane replay (#624)", "settled_session", None),
    # #624 small-cap PAPER lane (2026-10-10): its alerts table (~2.3 graded names a session on
    # the 08-28 → 10-09 measurement, written by a DETACHED task off the scan tick and SILENT —
    # no Telegram on an alert) and its nightly replays. This registry is their watchdog.
    ("mi_lowcap_paper_lane_alerts", "small-cap paper lane (#624)", "alert_date", None),
    ("mi_lowcap_paper_lane_replays", "small-cap paper lane replay (#624)", "settled_session", None),
    # #606 D-1 universe floor shadow (2026-08-31): written every scan tick with
    # >=1 real candidate on EITHER side of the D-1 floor — a fire-and-forget writer
    # read by nothing on the scan path, the same can-fail-100%-silently class as the
    # shortlist pre-score shadow above. Keyed on the plain-DATE business column
    # `scan_date` (created_at is timestamptz and would silently never be checked).
    ("mi_universe_floor_shadow", "D-1 universe floor dollar-volume shadow (#606)", "scan_date", None),
    # #333 analyst-estimates recorder (2026-08-31): written every weekday evening while
    # ANY live-source EP alert exists in the trailing 30 days — and the recorder is
    # SILENT by the data-capture contract (no Telegram even on job failure), so this
    # registry is its ONLY watchdog. A dead writer here silently stops the >=60-day
    # accrual clock that gates the #333 durability axis — exactly the
    # can-fail-100%-silently class this registry exists for. Keyed on the plain-DATE
    # business column `as_of_date` (created_at is timestamptz and would silently never
    # be checked — the name-based `created_at` rule).
    ("mi_analyst_estimates", "analyst estimates recorder (#333)", "as_of_date", None),
    # #482 (2026-09-03): the live-fill counterfactual recorder. Writes only when a MAGNA53
    # fill has arms left to settle (~a handful a month), so its cadence is sparse by nature —
    # the liveness rule derives that from the table's own history, as for mi_exit_path_shadow.
    # Keyed on `settled_session` (the last settled session the run had walked when it wrote —
    # a plain business DATE that advances with every writing run), NOT `recorded_at`: the
    # date-column rule below is name-based and only `created_at` routes to the timestamp branch.
    ("mi_live_fill_counterfactuals", "live-fill counterfactual recorder (#482)", "settled_session", None),
    ("mi_sustain_reject_replays", "sustain-reject bracket replay (#593)", "settled_session", None),
    # #617 Step 2 (2026-09-03): the gap-floor near-miss replay. Step 1 measured ~4-5 excluded
    # names/session in the 7-9% band across three months, so this writes on almost every
    # trading day — but the whole POINT of this task is "nothing was watching, so a dead
    # writer went unnoticed from April to September." Keyed on `settled_session` (same
    # name-based-timestamp rule as its two siblings above).
    ("mi_gap_near_miss_replays", "gap-floor near-miss replay (#617 Step 2)", "settled_session", None),
    # #210 (2026-09-06): the TradingView news cross-reference shadow. Written at 10:10 ET
    # mon-fri (it was nightly 20:45 ET until 2026-10-10) whenever the trailing few days
    # hold an alert not yet recorded. Since 2026-10-10 the population is EVERY alert (it was
    # only the thin/no-catalyst ~5-7% of them), but alerts themselves come in bursts — long
    # silent stretches on a quiet tape are still EXPECTED, not a defect (the "sparse" branch
    # below, same shape as mi_live_fill_counterfactuals, derives its own threshold rather
    # than assuming a daily cadence). SILENT by the data-capture contract (no Telegram on a dead
    # writer, only on a sustained live-endpoint degradation — a different mechanism,
    # llm_health.alert_endpoint_shape_anomaly) — this registry is its only watchdog
    # for the writer itself. Keyed on the plain-DATE business column `alert_date`
    # (checked_at is timestamptz and would silently never be checked — the name-based
    # `created_at` rule above).
    ("mi_tv_news_shadow", "TradingView news cross-reference shadow (#210)", "alert_date", None),
    # #506 (2026-09-26, adversarial review): the theme-hierarchy health check itself had no
    # liveness watch — a crash before its OWN log_audit_event call (or the scheduler never
    # reaching it at all) would go unnoticed exactly like the "1-of-94 for 11 days" incident
    # #506 was built to catch in the first place. Unlike every other entry above, the "table"
    # here IS `mi_audit_log` itself, filtered to this check's own event type via `extra_where`
    # — the registry already supports that (the generic per-table query below builds `WHERE
    # {date_col} >= $1 AND {extra_where}`), just never exercised it before. Keyed on
    # `created_at` (the ONE column name the registry's is-timestamp rule recognises) since
    # `mi_audit_log` carries no separate business-date column.
    ("mi_audit_log", "theme hierarchy health check (#506)", "created_at",
     "event_type = 'theme_hierarchy_health'"),
    # #327 population guard (2026-09-26): its own nightly row is its liveness evidence, same
    # mi_audit_log + extra_where shape as the #506 entry above.
    ("mi_audit_log", "delayed-entry population check (#327)", "created_at",
     "event_type = 'delayed_entry_population_check'"),
    # #655 signed theme-correctness test (2026-09-27): the nightly scorer's own row is its
    # liveness evidence, same mi_audit_log + extra_where shape as the #327/#506 entries above.
    ("mi_audit_log", "theme correctness check (#655)", "created_at",
     "event_type = 'theme_correctness_check'"),
)
# INPUT PROBES (2026-11-25, operator "go" on the 71d U&R page): a table's silence only means
# "check the detector" when the detector HAD something to act on. `mi_flag_undercut_rally`'s scan ran
# 839 times OK in 14 days, but its input pool (flag candidates in TIGHTENING/COILED/TRIGGERED with a
# base_low) fell from ~20/week in Aug to 0-4/week in the Nov bear tape - the alarm paged on a starved
# input, not a dead detector. An optional per-table probe counts the ELIGIBLE input since the table's
# last write (param $1 = that date). Rule, applied ONLY to a cadence/sparse silence flag. The flat "20 eligible rows" floor was measured
# on prod (11-25) and pages anyway: eligible input 06-01..09-15 = 994 rows produced just 7 outputs
# (yield ~0.7%), and the 60 eligible rows since the last write (09-15) predict only ~0.4 outputs
# (P(zero) ~66%) - the silence is explained by the input. So the test is EXPECTED OUTPUTS:
#   yield    = outputs in the history window / eligible rows in the history window
#   expected = yield x eligible rows since the last write
#   expected < _DETECTOR_EXPECTED_OUTPUTS_PAGE_MIN -> quiet: input explains it, NO page, recorded in the
#     audit row (kind "quiet_input_explains") so it stays visible;
#   expected >= the constant                        -> page as before;
#   history too thin (rows < _DETECTOR_PROBE_MIN_HISTORY_ROWS or outputs < _DETECTOR_PROBE_MIN_OUTPUTS)
#     -> page (cannot judge);  probe raises / returns nothing usable -> page (fail loud).
# Every number comes from SQL (history = the input table's own start .. the output's last write).
# Probe param $1 = the output table's last write; it returns ONE row (since_rows, hist_rows, outputs).
# It mirrors the scan's pool query MINUS the per-ticker daily-close join: it can over-count input
# (-> page, the safe side), never under-count it. A table with NO probe is unchanged
# here (the two flag-break tables have their own MISSED-BREAK probe, block below).
# Siblings checked: support_test / ma_pullback share the flag-candidate input but their tables
# (mi_flag_support_tests / mi_flag_ma_pullbacks) are NOT in the registry above - nothing to probe.
# 3 = Poisson: with expected >= 3 a WORKING detector writes nothing with P = e^-3 ~ 5%, so a silence
# at/above it is real evidence; below it the silence is the likelier outcome of a working detector.
_DETECTOR_EXPECTED_OUTPUTS_PAGE_MIN = 3.0
_DETECTOR_PROBE_MIN_HISTORY_ROWS = 100
_DETECTOR_PROBE_MIN_OUTPUTS = 3
_ELIGIBLE_FLAG_INPUT = UNDERCUT_POOL_WHERE.format(a="")   # the scan's own pool predicate (flag_detector owns it)
_DETECTOR_INPUT_PROBES: dict[str, str] = {
    "mi_flag_undercut_rally": (
        "SELECT "
        f"(SELECT COUNT(*) FROM mi_flag_candidates WHERE scan_date > $1 AND {_ELIGIBLE_FLAG_INPUT}) "
        "AS since_rows, "
        f"(SELECT COUNT(*) FROM mi_flag_candidates WHERE scan_date <= $1 AND {_ELIGIBLE_FLAG_INPUT}) "
        "AS hist_rows, "
        "(SELECT COUNT(*) FROM mi_flag_undercut_rally WHERE ur_date <= $1 AND ur_date >= "
        "(SELECT MIN(scan_date) FROM mi_flag_candidates)) AS outputs"
    ),
}
# MISSED-BREAK PROBE (2026-12-24, operator "yes": fire on missed breaks, not quiet weeks). On 12-24 flag breaks
# and the HTF breakout shadow read 30d silent while the scan had run all 22 sessions and missed nothing - the
# market was quiet. So a cadence/sparse silence on these two tables pages only for a CLEAR MISS: a flag in the
# scan's own pool (TIGHTENING/COILED/TRIGGERED, base_high > 0, not already closed over it on the scan date) whose
# NEXT session closed over base_high on >= 1.5x normal volume (median of the last 20 volumes, 40 days) with no row
# for that ticker and date. For the shadow, also a mi_flag_breaks row with no shadow row (written together).
# 1.5 is measured (scripts/probes/_verify_1225/break_share.out, 5,090 ticker-days): a day ending 1.0-1.1x normal
# had reached normal pace by the scan's last look 2% of the time, 1.5-1.75x 88%, 1.75x+ 95%+. LFTO 12-14 (1.07x)
# must not page. Closes over on 1.0-1.5x with no row are "close calls": audit row only. Nothing missed -> quiet
# (kind "quiet_nothing_missed"). BLIND pages: read failed or empty, flag scan or daily prices > 5 days old, no flag
# marked TIGHTENING/COILED/TRIGGERED for > 45 days (2026-12-25: a dead labeller empties the pool and would read quiet
# forever), or more than half of the flags with a next session have no usable price/volume. never_fired is unchanged.
# Weekly mute (2026-12-25): per break and per blindness, not per table, so one page never hides a different new miss.
# Holiday nights (2026-12-24 bug fix): the break scan now skips them when it picks its list
# (flag_detector.session_night_sql) and the nightly scan writes nothing on them. This pool does not filter them: a
# leftover 12-25-2026 row wins over 12-24's for the 12-28 session and has no close of its own to skip it by, so it
# could page only if it is TIGHTENING/COILED/TRIGGERED with base_high > 0.
_MISSED_BREAK_TABLES = ("mi_flag_breaks", "mi_htf_breakout_shadow")
_MISSED_BREAK_VOLUME_MULT = 1.5
_MISSED_BREAK_DEAD_INPUT_DAYS = 5
_MISSED_BREAK_NAMES_SHOWN = 5


def _missed_break_sql(table: str) -> str:
    """Read-only, $1 = `table`'s last write. One row per pool flag (stage list = the break scan's, pinned by
    test), hung off a one-row freshness read so an empty pool still reports whether the inputs are alive."""
    unpaired = ""
    if table == "mi_htf_breakout_shadow":
        # $1 is the shadow's own newest break_date, so a break row after it has no shadow row by construction.
        unpaired = """
            UNION ALL
            SELECT b.ticker, b.break_date, NULL, NULL, NULL, NULL, NULL, FALSE, TRUE
            FROM mi_flag_breaks b
            WHERE b.break_date > $1"""
    return f"""
        WITH pool AS (
            SELECT c.ticker, c.scan_date, c.base_high, dc.close AS scan_close,
                   (SELECT MIN(trade_date) FROM mi_daily_closes WHERE trade_date > c.scan_date) AS session
            FROM mi_flag_candidates c
            LEFT JOIN mi_daily_closes dc ON dc.ticker = c.ticker AND dc.trade_date = c.scan_date
            WHERE c.scan_date >= $1
              AND c.stage IN ('TIGHTENING', 'COILED', 'TRIGGERED')
              AND c.base_high > 0
        ),
        flags AS (
            SELECT DISTINCT ON (ticker, session) ticker, session, base_high, scan_close
            FROM pool ORDER BY ticker, session, scan_date DESC
        ),
        found AS (
            SELECT f.ticker, f.session, f.base_high, f.scan_close, d.close, d.volume,
                   (SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY v.volume) FROM (
                        SELECT volume FROM mi_daily_closes x
                        WHERE x.ticker = f.ticker AND x.trade_date < f.session
                          AND x.trade_date >= f.session - 40 AND x.volume > 0
                        ORDER BY x.trade_date DESC LIMIT 20) v) AS normal,
                   EXISTS (SELECT 1 FROM {table} t
                           WHERE t.ticker = f.ticker AND t.break_date = f.session) AS recorded,
                   FALSE AS unpaired
            FROM flags f
            LEFT JOIN mi_daily_closes d ON d.ticker = f.ticker AND d.trade_date = f.session{unpaired}
        )
        SELECT m.newest_scan, m.newest_close, m.newest_flag, found.*
        FROM (SELECT (SELECT MAX(scan_date) FROM mi_flag_candidates) AS newest_scan,
                     (SELECT MAX(trade_date) FROM mi_daily_closes) AS newest_close,
                     (SELECT MAX(scan_date) FROM mi_flag_candidates
                      WHERE stage IN ('TIGHTENING', 'COILED', 'TRIGGERED') AND base_high > 0) AS newest_flag) m
        LEFT JOIN found ON TRUE
    """


def _missed_break_verdict(rows, today) -> dict[str, Any]:
    """Pure: probe rows -> {"misses", "close_calls", "flags_judged", "blind"}. `blind` is the plain-words
    reason the check cannot vouch for quiet, else None. Raises on an unusable result (caller pages)."""
    if not rows:
        raise ValueError("missed-break probe returned no rows")
    misses: dict[tuple, dict] = {}
    close_calls: list[dict] = []
    judged = unusable = 0
    for r in rows:
        if r["ticker"] is None or r["session"] is None:
            continue  # empty pool, or a flag whose next session has not happened
        name = {"ticker": r["ticker"], "date": r["session"].isoformat()}
        key = (r["ticker"], r["session"])
        if r["unpaired"]:
            misses[key] = {**name, "no_shadow_row": True}
            continue
        high = float(r["base_high"])
        if r["scan_close"] is not None and r["scan_close"] > high:
            continue  # already broken on the scan date: the scan does not watch it
        if r["close"] is None or not r["volume"] or not r["normal"]:
            unusable += 1
            continue
        judged += 1
        ratio = float(r["volume"]) / float(r["normal"])
        if r["recorded"] or r["close"] <= high or ratio < 1.0:
            continue
        hit = {**name, "pct_over": (float(r["close"]) / high - 1.0) * 100.0, "volume_x": ratio}
        if ratio >= _MISSED_BREAK_VOLUME_MULT:
            misses.setdefault(key, hit)
        else:
            close_calls.append(hit)

    blind = None
    for what, newest in (("the flag scan's newest night", r["newest_scan"]),
                         ("the latest day of daily prices", r["newest_close"])):
        if newest is None:
            blind = f"{what} is missing"
        elif (today - newest).days > _MISSED_BREAK_DEAD_INPUT_DAYS:
            blind = f"{what} is {newest:%m-%d}, {(today - newest).days} days old"
        if blind:
            break
    if not blind:
        # not flags_judged == 0: older judged flags keep that count above zero after the labelling dies
        marked = r["newest_flag"]
        if marked is None:
            blind = "the flag scan has never marked a flag as watchable"
        elif (today - marked).days > _DETECTOR_LIVENESS_ABSOLUTE_FALLBACK_DAYS:
            blind = (f"the flag scan has marked no flag as watchable since {marked:%m-%d}, "
                     f"{(today - marked).days} days")
    with_session = judged + unusable
    if not blind and unusable * 2 > with_session:
        blind = f"no usable daily price or volume for {unusable} of {with_session} flags"
    return {"misses": sorted(misses.values(), key=lambda m: (m["date"], m["ticker"])),
            "close_calls": close_calls, "flags_judged": judged, "blind": blind}


def _format_missed_break(m: dict[str, Any]) -> str:
    who = f"{m['ticker']} {m['date'][5:]}"
    if m.get("no_shadow_row"):
        return f"{who} has a flag-break row but no shadow row"
    return f"{who} closed {m['pct_over']:.1f}% over its high on {m['volume_x']:.1f}x normal volume"


def _miss_key(table: str, m: dict[str, Any]) -> tuple:
    return table, m["ticker"], m["date"], bool(m.get("no_shadow_row"))


def _announced_breaks(alert_rows) -> tuple[set, set]:
    """Pure: recent alert rows -> (miss keys already named, tables whose blindness was already announced).
    A row that is unreadable or has neither key (as written up to 2026-12-24) mutes nothing."""
    misses: set[tuple] = set()
    blind: set[str] = set()
    for r in alert_rows:
        try:
            detail = json.loads(r["detail"] or "{}")
            keys = {_miss_key(r["t"], m) for m in detail.get("misses") or []}
            was_blind = bool(detail.get("blind"))
        except (ValueError, TypeError, AttributeError, KeyError):
            continue
        misses |= keys
        if was_blind:
            blind.add(r["t"])
    return misses, blind


def _unannounced(f: dict[str, Any], said_misses: set, said_blind: set) -> dict[str, Any] | None:
    """Pure: a COPY of the entry holding only what was not announced yet, or None if nothing is new."""
    new = [m for m in f.get("misses") or [] if _miss_key(f["table"], m) not in said_misses]
    blind = None if f["table"] in said_blind else f["blind"]
    return {**f, "misses": new, "blind": blind} if new or blind else None


_DETECTOR_LIVENESS_LOOKBACK_DAYS = 90
_DETECTOR_LIVENESS_MIN_ACTIVE_DAYS = 6            # >=6 fire-days (>=5 gaps) before trusting a median
_DETECTOR_LIVENESS_CADENCE_MULTIPLIER = 3.0
_DETECTOR_LIVENESS_MIN_THRESHOLD_DAYS = 14        # floor — never alarm inside a plain quiet fortnight
_DETECTOR_LIVENESS_ABSOLUTE_FALLBACK_DAYS = 45    # sparse-history floor AND the cadence-path ceiling
_DETECTOR_LIVENESS_DEDUPE_DAYS = 7


def _detector_liveness_col_is_timestamp(date_col: str) -> bool:
    """True for the one timestamptz column name the registry may use (`created_at`); every other
    entry is a plain DATE business column. NO entry uses it right now — the only one that did,
    `mi_anticipation_lifecycle`, was retired 2026-08-31 (see the registry). Kept, not deleted:
    it is the contract five registry comments cite when they explain why they key on a plain
    business date, and it is what a future UPSERT-style table would need. The rule is NAME-BASED,
    so a timestamptz column registered under any OTHER name (`recorded_at`, `fired_at`) is
    silently mis-keyed — pinned by test_detector_liveness_543."""
    return date_col == "created_at"


def _evaluate_table_liveness(
    active_days: list, last_write, today,
) -> dict[str, Any] | None:
    """Pure decision for ONE table's liveness, isolated + mock-free (the file's idiom).

    active_days: the table's fire-days within the trailing lookback window — may contain
      duplicates/be unordered (deduped + sorted here, so callers don't have to); may be empty.
    last_write: the table's true most-recent fire-day, UNBOUNDED by the lookback window (None if
      the table has never written a row at all).
    today: the caller's current ET date.

    Returns a flag dict or None (silent = healthy, or not enough signal against a "never fired"
    table — that case is unconditional, see below).
    """
    if last_write is None:
        return {"kind": "never_fired"}

    silence_days = (today - last_write).days
    days = sorted(set(active_days))

    if len(days) >= _DETECTOR_LIVENESS_MIN_ACTIVE_DAYS:
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        median_gap = statistics.median(gaps)
        threshold = min(
            max(_DETECTOR_LIVENESS_CADENCE_MULTIPLIER * median_gap,
                _DETECTOR_LIVENESS_MIN_THRESHOLD_DAYS),
            float(_DETECTOR_LIVENESS_ABSOLUTE_FALLBACK_DAYS),
        )
        kind = "cadence"
    else:
        median_gap = None
        threshold = float(_DETECTOR_LIVENESS_ABSOLUTE_FALLBACK_DAYS)
        kind = "sparse"

    if silence_days > threshold:
        return {
            "kind": kind,
            "silence_days": silence_days,
            "threshold_days": round(threshold, 1),
            "median_gap_days": median_gap,
            "last_write": last_write,
        }
    return None


def _format_liveness_flag(f: dict[str, Any]) -> str:
    label = f.get("label", f["table"])
    if f["kind"] == "never_fired":
        return f"{label} ({f['table']}): 0 rows ever"
    misses = f.get("misses")
    if misses:
        names = "; ".join(_format_missed_break(m) for m in misses[:_MISSED_BREAK_NAMES_SHOWN])
        more = len(misses) - _MISSED_BREAK_NAMES_SHOWN
        return (f"{label} ({f['table']}): {len(misses)} break{'s' if len(misses) > 1 else ''} not recorded: "
                f"{names}" + (f"; and {more} more" if more > 0 else "")
                + (f"; other missed breaks could not be checked: {f['blind']}" if f.get("blind") else ""))
    if f.get("blind"):
        return (f"{label} ({f['table']}): silent {f['silence_days']}d and missed breaks could not be "
                f"checked: {f['blind']}")
    gap_note = f", normal gap ~{f['median_gap_days']:.0f}d" if f.get("median_gap_days") else ""
    return (f"{label} ({f['table']}): silent {f['silence_days']}d, "
            f"normally <= {f['threshold_days']:.0f}d{gap_note}")


def _input_explains_verdict(probe_row) -> dict[str, Any]:
    """Pure: probe row -> {"quiet": bool, "since_rows", "hist_rows", "outputs", "yield", "expected"}.
    Quiet only when the history is judgeable AND expected outputs < the page minimum. Raises on an
    unusable row (caller pages - fail loud)."""
    since, hist, outs = (int(probe_row["since_rows"]), int(probe_row["hist_rows"]),
                         int(probe_row["outputs"]))
    judgeable = hist >= _DETECTOR_PROBE_MIN_HISTORY_ROWS and outs >= _DETECTOR_PROBE_MIN_OUTPUTS
    yld = outs / hist if hist > 0 else 0.0
    expected = yld * since
    return {"quiet": judgeable and expected < _DETECTOR_EXPECTED_OUTPUTS_PAGE_MIN,
            "since_rows": since, "hist_rows": hist, "outputs": outs, "yield": yld,
            "expected": expected}


def _format_quiet_flag(f: dict[str, Any]) -> str:
    label = f.get("label", f["table"])
    return (f"{label} ({f['table']}): quiet: input explains it ({f['input_rows']} eligible since "
            f"{f['last_write']:%m-%d}; at its {f['input_yield']:.1%} yield ~{f['expected_outputs']:.1f} "
            f"expected)")


async def run_detector_liveness_check() -> dict[str, Any]:
    """Nightly per-table cadence check (PLAN #543): did each watched detector output table write
    a row recently enough for ITS OWN historical cadence? Speaks only when a table's silence
    exceeds its own derived threshold (see the header above for the full rule + why it won't
    cry wolf).

    INPUT-AWARE (2026-11-25): a silent table with an input probe (`_DETECTOR_INPUT_PROBES`) whose
    expected outputs since its last write (yield x eligible rows) below
    `_DETECTOR_EXPECTED_OUTPUTS_PAGE_MIN` is recorded as "quiet: input explains it" (out["quiet"] +
    the audit row), NOT paged; enough expected output, thin history, or a probe error, pages.

    MISSED BREAKS (2026-12-24): a silent `_MISSED_BREAK_TABLES` table pages only for a break that
    should have been written and was not, or when that cannot be checked (see the block above).
    Within the weekly window it speaks again only for a break, or a blindness, not announced yet.

    Returns {"tables_scanned": n, "flags": [...], "quiet": [...], "errors": [...], "spoke": bool}.
    Never raises — a health guard that dies silently is the failure it exists to prevent.
    """
    out: dict[str, Any] = {"tables_scanned": 0, "flags": [], "quiet": [], "errors": [],
                           "spoke": False}
    today = _now_et().date()
    cutoff_date = today - timedelta(days=_DETECTOR_LIVENESS_LOOKBACK_DAYS)

    try:
        pool = await get_pool()
        async with pool.acquire() as c:
            # #543 follow-up (2026-08-17): don't judge a table whose writer hasn't had its
            # FIRST chance to run yet as "gone quiet" — see the registry header above for why
            # this can't be a same-day clock/cron comparison (checker always runs before the
            # writer, every night, forever — that comparison would suppress a genuinely-dead
            # detector permanently, not just once). A single-night grace isn't enough either:
            # mi_exit_path_shadow writes one row per LIVE trade per day — with zero eligible
            # live trades on a given day it correctly writes NOTHING, and that is normal, not
            # broken (see record_exit_path_shadow's population/written counters). A quiet
            # 2-live-trade stretch would otherwise alarm on day 2 exactly like tonight, one
            # day later. So a never_fired table gets the SAME patience an established table
            # with too little history already gets in the cadence branch below
            # (_DETECTOR_LIVENESS_ABSOLUTE_FALLBACK_DAYS, the sparse-path flat floor) — no new
            # policy, just applying the existing "not enough signal yet" tolerance to the
            # zero-signal case too. Anchor date = the EARLIEST calendar day this exact table
            # was ever flagged never_fired in this check's own run history (unconditional
            # every night it's dark — see _evaluate_table_liveness's never_fired branch — so
            # the earliest row is a reliable "since when have we been watching this table"
            # marker, immune to a cron-time reshuffle). mi_audit_log.detail is TEXT, parsed
            # Python-side, malformed rows skipped (mirrors get_judge_grade_decisions_for_date's
            # established pattern in db.py).
            first_never_fired_date: dict[str, date] = {}
            try:
                hist_rows = await c.fetch(
                    "SELECT (created_at AT TIME ZONE 'America/New_York')::date AS d, detail "
                    "FROM mi_audit_log "
                    "WHERE event_type = 'detector_liveness_check' "
                    "AND (created_at AT TIME ZONE 'America/New_York')::date < $1::date "
                    "ORDER BY (created_at AT TIME ZONE 'America/New_York')::date ASC",
                    today,
                )
                for r in hist_rows:
                    try:
                        row_date = r["d"]
                        for entry in json.loads(r["detail"] or "[]"):
                            table_name = entry.get("table")
                            if entry.get("kind") == "never_fired" and table_name:
                                # ASC order -> first write wins -> earliest sighting kept.
                                first_never_fired_date.setdefault(table_name, row_date)
                    # Narrow, matching db.py::get_judge_grade_decisions_for_date's established
                    # pattern for this exact table (mi_audit_log.detail is TEXT and can hold
                    # malformed rows) — one bad history row must not lose the rest.
                    except (ValueError, TypeError, AttributeError, KeyError):
                        continue
            except Exception as e:
                # Fail open toward SUPPRESSING, not alarming — mirrors the announce-dedupe
                # fail-open below. Worst case a genuinely-dead table stays silent one extra
                # night; a lost history read can never manufacture a false alarm from this.
                logger.warning(
                    "detector_liveness_check: history read failed "
                    "(treating all tables as first-seen this run): %s", e)

            for table, label, date_col, extra_where in _DETECTOR_LIVENESS_TABLES:
                try:
                    is_ts = _detector_liveness_col_is_timestamp(date_col)
                    where_sql = f" WHERE {extra_where}" if extra_where else ""
                    if is_ts:
                        day_expr = f'("{date_col}" AT TIME ZONE \'America/New_York\')::date'
                        cutoff_param = datetime(cutoff_date.year, cutoff_date.month,
                                                 cutoff_date.day, tzinfo=_ET)
                        last_write_raw = await c.fetchval(
                            f'SELECT MAX("{date_col}") FROM "{table}"{where_sql}')
                        last_write = last_write_raw.astimezone(_ET).date() if last_write_raw else None
                    else:
                        day_expr = f'"{date_col}"'
                        cutoff_param = cutoff_date
                        last_write = await c.fetchval(
                            f'SELECT MAX("{date_col}") FROM "{table}"{where_sql}')

                    cutoff_pred = f'"{date_col}" >= $1'
                    full_where = f'{cutoff_pred} AND {extra_where}' if extra_where else cutoff_pred
                    rows = await c.fetch(
                        f'SELECT DISTINCT {day_expr} AS d FROM "{table}" WHERE {full_where}',
                        cutoff_param,
                    )
                    active_days = [r["d"] for r in rows]
                    out["tables_scanned"] += 1
                    flag = _evaluate_table_liveness(active_days, last_write, today)
                    if flag is not None:
                        # never_fired within its grace window -> tag in_grace so it still gets
                        # PERSISTED (tomorrow's history read needs the earliest-sighting date)
                        # but does not speak tonight. Once the grace window elapses with the
                        # table STILL never_fired, it goes untagged and speaks normally —
                        # cadence/sparse flags (tables with SOME history) are untouched.
                        if flag["kind"] == "never_fired":
                            first_seen = first_never_fired_date.get(table, today)
                            days_in_grace = (today - first_seen).days
                            if days_in_grace < _DETECTOR_LIVENESS_ABSOLUTE_FALLBACK_DAYS:
                                flag = {
                                    **flag, "in_grace": True,
                                    "first_seen_date": first_seen.isoformat(),
                                }
                        entry = {**flag, "table": table, "label": label}
                        probe_sql = _DETECTOR_INPUT_PROBES.get(table)
                        if probe_sql and flag["kind"] != "never_fired":
                            try:
                                verdict = _input_explains_verdict(
                                    await c.fetchrow(probe_sql, last_write))
                            except Exception as pe:  # fail LOUD: an unreadable probe never silences
                                logger.warning("detector_liveness_check: input probe for %s "
                                               "failed (paging): %s", table, pe)
                                out["errors"].append({"table": table, "probe_error": str(pe)})
                                verdict = None
                            if verdict is not None and verdict["quiet"]:
                                out["quiet"].append({**entry, "kind": "quiet_input_explains",
                                                     "was_kind": flag["kind"],
                                                     "input_rows": verdict["since_rows"],
                                                     "input_yield": verdict["yield"],
                                                     "expected_outputs": verdict["expected"]})
                                continue
                        if table in _MISSED_BREAK_TABLES and flag["kind"] != "never_fired":
                            try:
                                found = _missed_break_verdict(
                                    await c.fetch(_missed_break_sql(table), last_write), today)
                            except Exception as pe:  # fail LOUD: an unreadable probe never silences
                                logger.warning("detector_liveness_check: missed-break probe for %s "
                                               "failed (paging): %s", table, pe)
                                out["errors"].append({"table": table, "probe_error": str(pe)})
                                found = {"blind": "its database read failed"}
                            entry.update(found)
                            if not found.get("misses") and not found["blind"]:
                                out["quiet"].append({**entry, "kind": "quiet_nothing_missed",
                                                     "was_kind": flag["kind"]})
                                continue
                        out["flags"].append(entry)
                except Exception as e:  # one bad table must not kill the sweep
                    logger.warning("detector_liveness_check: table %s failed: %s", table, e)
                    out["errors"].append({"table": table, "error": str(e)})
    except Exception as e:
        logger.error("detector_liveness_check: pool acquisition failed: %s", e, exc_info=True)
        out["errors"].append({"pool": str(e)})
        return out

    # Record tonight's run — always, flagged or not. Unlike db_growth_check this needs no
    # persisted baseline row: cadence is re-derived fresh each run straight from each table's own
    # row history, so this row is a plain audit trail, not next week's comparison point.
    try:
        quiet_notes = "".join(
            f", {n} quiet ({why})" for kind, why in (("quiet_input_explains", "input explains it"),
                                                     ("quiet_nothing_missed", "nothing missed"))
            if (n := sum(q["kind"] == kind for q in out["quiet"])))
        await log_audit_event(
            "detector_liveness_check",
            f"{out['tables_scanned']} tables, {len(out['flags'])} dark{quiet_notes}",
            json.dumps([
                {**f, "last_write": f["last_write"].isoformat() if f.get("last_write") else None}
                for f in out["flags"] + out["quiet"]
            ]),
        )
    except Exception as e:
        logger.warning("detector_liveness_check: audit log failed: %s", e)
        out["errors"].append({"audit": str(e)})

    if not out["flags"]:
        return out

    # PER-TABLE dedupe (not one shared global count) — mirrors run_inert_sweep_check's
    # once-per-lane idiom, windowed instead of permanent (a table's condition CAN resolve, so a
    # permanent dedupe would silence it forever). mi_audit_log IS the dedupe state, no new table.
    # Fails OPEN: a dedupe-read failure only risks one duplicate alert, never a missed one.
    # A missed-break entry (it carries "blind") is muted per break and per blindness instead (2026-12-25).
    try:
        pool = await get_pool()
        async with pool.acquire() as c:
            recent_rows = await c.fetch(
                "SELECT split_part(summary, ':', 1) AS t, detail FROM mi_audit_log "
                "WHERE event_type = 'detector_liveness_alert' "
                "AND created_at >= NOW() - make_interval(days => $1)",
                _DETECTOR_LIVENESS_DEDUPE_DAYS,
            )
        recently_announced = {r["t"] for r in recent_rows}
    except Exception as e:
        logger.warning("detector_liveness_check: dedupe read failed (will announce): %s", e)
        recent_rows, recently_announced = [], set()
    said_misses, said_blind = _announced_breaks(recent_rows)

    # in_grace (a never_fired table still inside its 45-day first-sighting window,
    # #543 follow-up above) never speaks — it exists in out["flags"] only so a later
    # night's history read can find the earliest-sighting date and keep counting from it.
    fresh = []
    for f in out["flags"]:
        if "blind" in f:
            if new := _unannounced(f, said_misses, said_blind):
                fresh.append(new)
        elif f["table"] not in recently_announced and not f.get("in_grace"):
            fresh.append(f)
    if not fresh:
        return out

    lines = ["\U0001FA7A *Detectors gone quiet*", "```"]
    lines.extend(_format_liveness_flag(f) for f in fresh)
    lines.append("```")
    lines.append("Output table(s) above have stopped writing beyond their own normal cadence — "
                 "check the detector, not the tape (PLAN #543).")
    try:
        from agents.market_intelligence.briefing import send_telegram_message
        out["spoke"] = bool(await send_telegram_message("\n".join(lines)))
        for f in fresh:
            await log_audit_event(
                "detector_liveness_alert",
                f"{f['table']}: " + ("never fired" if f["kind"] == "never_fired" else "silent"),
                json.dumps({**f, "last_write": f["last_write"].isoformat() if f.get("last_write") else None}),
            )
    except Exception as e:
        logger.warning("detector_liveness_check: announce failed: %s", e)
        out["errors"].append({"announce": str(e)})
    return out


# ── #593 RECORDER FAILURE-RATE CHECK (2026-09-04) ──────────────────────────────────────────────
#
# WHY. `sustain_reject_replay`'s first nightly pass (#593, 2026-09-03) hit `KeyError: 'volume'`
# on ALL 95 of its candidates, wrote 0 rows, and the job reported success — counters read
# {"population": 95, "candidates": 95, "written": 0, "errors": 95} and nothing anywhere raised
# that as different from a legitimately quiet night (population=0, nothing to write). The root
# cause (a column dropped in a refactor) is fixed elsewhere; this check is the missing detection.
#
# THIS IS A DIFFERENT QUESTION FROM `_DETECTOR_LIVENESS_TABLES` ABOVE, not a special case of it.
# That registry asks "has this table gone dark over MANY nights, relative to its own cadence" —
# read from the table's row history, days after the fact, tolerant of long legitimate silences
# (>=14 days, sparse tables up to 45). It cannot tell tonight's "wrote 0 because there was
# nothing to write" apart from "wrote 0 because everything errored": both leave the identical
# zero-new-rows footprint, and the mechanism is built to not even look until a cadence threshold
# elapses. This check instead reads the run's OWN counters, already in hand the moment the job
# returns — no DB round trip, no calendar delay, fires the SAME night. (Verified while building
# this: the generic `%_error` catch-all in `_check_nightly_silent_errors` ALSO could not have
# caught tonight's 95 rows — it runs once, at the end of the 17:00 ET nightly-data-pull, a >1
# hour BEFORE these four recorders run at 18:04-18:15 ET; its 2h lookback window closes before
# they write a single audit row. Left alone deliberately: fixing that job's timing is a broader,
# separate change than this card, and it would still need the same rate rule below to avoid
# alarming on the ordinary per-ticker errors these recorders already treat as loud-ok.)
#
# THE RULE, stated as narrowly as it can be: fire when the recorder attempted a non-trivial
# amount of work (attempted >= _RECORDER_FAILURE_MIN_ATTEMPTED) AND essentially all of it
# errored (errors / attempted >= _RECORDER_FAILURE_RATE_THRESHOLD). Both guards matter:
#   - Without the minimum, a single bad ticker in a 1- or 2-candidate night reads as "100%
#     failure" and cries wolf on ordinary noise — every one of these recorders' own per-item
#     try/except is commented "loud-ok: one candidate's/reject's/signal's failure is counted;
#     the others proceed", i.e. an occasional isolated error is BY DESIGN, not an incident.
#   - Without the rate floor, an ordinary bad night (a handful of data-quality errors among
#     many successes) would alarm on business-as-usual noise — exactly the "high error RATE on
#     a small population is normal" case this must not fire on.
#   - >=90% is "failed on essentially everything it attempted," not "had a rough night": a real
#     systemic bug (a dropped column referenced on every row, tonight's actual cause) fails at
#     ~100%, not 60-70%. A rate alone, with no floor on N, was considered and rejected — see the
#     first bullet; N and rate must both hold.
# A THIRD, narrower shape is also covered: `attempted == 0` (the population query itself raised,
# never reaching the candidate loop at all) with `errors > 0` is unambiguous regardless of N —
# there is no partial-failure population to reason about, the run failed before it could try
# anything, which is never "no signal" and never ordinary noise.
#
# A FOURTH shape, granularity-independent (added on review 2026-09-04): `arms_considered` counts
# per ARM (several per fill) while `errors` can land per FILL — a failure in `_record_one_fill`'s
# SETUP code (outside its own per-arm try/except, e.g. `get_daily_ohlc_range`, called ONCE per
# fill before the arm loop even starts) escapes to the per-fill `except` in
# `run_live_fill_counterfactuals`'s own loop over `fills`, one error increment for a fill whose
# `arms_considered` already counted every one of its arms. Tonight's bug, in that shape, would
# give `arms_considered=8N, errors=N` — a 12.5% rate the rule above would wave through, on
# exactly the recorder it was built to cover. The fix is not a different threshold; it's a rule
# that doesn't depend on the two counters sharing a unit at all: every attempted item must
# terminate as EITHER a write, a pending (legitimately still open, e.g. an unresolved gap — not
# a failure), or an error — so `written == 0 AND pending == 0 AND errors > 0` means the errors
# accounted for everything regardless of how coarsely they were counted. Checked against the
# same negatives the rate rule was tested on: 50 attempted/40 written/3 errors → written != 0,
# silent. 16 arms/14 pending/2 errors → pending != 0, silent (most of the batch is legitimately
# waiting, not broken).
_RECORDER_FAILURE_MIN_ATTEMPTED = 5
_RECORDER_FAILURE_RATE_THRESHOLD = 0.9


def evaluate_recorder_failure_rate(counters: dict[str, int], attempted_key: str) -> dict[str, Any] | None:
    """Pure decision (mock-free, mirrors `_evaluate_table_liveness`'s idiom): did THIS run fail
    on essentially everything it attempted? `attempted_key` names the counter that increments
    once per unit of work the recorder tried — it is NOT the same key across every recorder
    (`sustain_reject_replay`/`gap_near_miss_replay`/`lowcap_lane_replay` use "candidates", one
    per ticker-day; `live_fill_counterfactuals` uses "arms_considered", one per settle-arm, since
    one fill can carry several arms) — pass the right one for the caller's counters dict.

    Returns a flag dict on a real failure, or None (silent = healthy, or too small a sample to
    judge yet)."""
    attempted = int(counters.get(attempted_key, 0) or 0)
    errors = int(counters.get("errors", 0) or 0)
    written = int(counters.get("written", 0) or 0)
    pending = int(counters.get("pending", 0) or 0)
    if attempted == 0:
        if errors > 0:
            return {"kind": "no_candidates_reached", "attempted": 0, "errors": errors,
                    "rate": None, "written": written}
        return None
    if attempted < _RECORDER_FAILURE_MIN_ATTEMPTED:
        return None
    if written == 0 and pending == 0 and errors > 0:
        return {"kind": "nothing_produced", "attempted": attempted, "errors": errors,
                "rate": errors / attempted, "written": 0}
    rate = errors / attempted
    if rate >= _RECORDER_FAILURE_RATE_THRESHOLD:
        return {"kind": "high_error_rate", "attempted": attempted, "errors": errors,
                "rate": rate, "written": written}
    return None


async def check_recorder_failure_rate(
    job_name: str, counters: dict[str, int], attempted_key: str,
) -> bool:
    """Side-effecting wrapper around `evaluate_recorder_failure_rate` for the nightly
    replay/counterfactual recorders that share this counters shape
    (`live_fill_counterfactuals.py`, `book_geometry_arms.py`, `sustain_reject_replay.py`,
    `gap_near_miss_replay.py`, `lowcap_lane_replay.py` and its paper lane). Call this right after `out = await run_X(...)` in each scheduler
    job, passing the SAME counters dict the job already logs at INFO — no new persistence, no
    new query, just a decision on data already in hand.

    On a fire: writes an `mi_audit_log` row (durable — `/audit` and the weekly digest can find
    it later) AND sends an immediate Telegram via `notify_job_failure`. This condition is rare
    (a healthy night never gets near it), terminal (nothing about it self-heals — the job will
    report the identical shape again tomorrow night until the underlying bug is fixed) and
    actionable (there is a concrete defect to find) — exactly the class CLAUDE.md's Self-Audit
    System reserves Telegram for. An audit-row-only home (silent until the Sunday digest) was
    considered and rejected: that is precisely the up-to-a-week delay that let tonight's 95-row
    failure read as "no signal" for as long as anyone let it. Never raises — a health guard
    that dies silently is the failure it exists to prevent.

    `notify_job_failure` wraps its `error` argument in bare `_..._` (legacy-Markdown italics —
    core/notifications.py) and already renders `job_name` separately, backtick-fenced, in its
    own header line. `body` below is built WITHOUT the job name (every job name here has 2-3
    underscores; one of them, `gap_near_miss_replay`, pairs with the wrapper's own two to an ODD
    total and 400s the send outright, dropping the alert — the exact 2026-07-05 lesson at
    scheduler.py's `_check_nightly_silent_errors`: "an unpaired `_` in legacy-Markdown 400s the
    send"). `msg` (with the job name, for the audit row and the log line, neither Markdown-
    rendered) stays separate.

    Returns True iff it fired (so tests can assert on it without parsing logs)."""
    try:
        flag = evaluate_recorder_failure_rate(counters, attempted_key)
        if flag is None:
            return False
        if flag["kind"] == "no_candidates_reached":
            body = (f"never reached its candidate loop ({flag['errors']} error(s) before any "
                    f"item was attempted), 0 rows written. This is a recorder failure, not a "
                    f"quiet night — investigate before drawing any conclusion from its output.")
        elif flag["kind"] == "nothing_produced":
            body = (f"{flag['errors']} error(s) across {flag['attempted']} attempted item(s), "
                    f"0 written, 0 pending. This is a recorder failure, not a quiet night — "
                    f"investigate before drawing any conclusion from its output.")
        else:
            body = (f"{flag['errors']}/{flag['attempted']} attempted item(s) errored "
                    f"({flag['rate']:.0%}), {flag['written']} row(s) written. This is a "
                    f"recorder failure, not a quiet night — investigate before drawing any "
                    f"conclusion from its output.")
        msg = f"{job_name}: {body}"
        logger.error("recorder_failure_rate: %s", msg)
        await log_audit_event("recorder_failure_rate", msg)
        from core.notifications import notify_job_failure
        await notify_job_failure(job_name, body)
        return True
    except Exception as e:  # loud-ok: a health guard that dies silently is the failure it exists to prevent
        logger.warning("check_recorder_failure_rate(%s) failed: %s", job_name, e)
        return False


# ── #521 INERT-SWEEP CHECK (2026-08-03) ───────────────────────────────────────────────────────
#
# WHY. `mi_orb_extension_shadow` swept six entry-cutoff times for three months and every one of
# them returned a BYTE-IDENTICAL result for every trade. The cause was a one-word bug — the
# simulator computed its fill threshold from the STOP instead of the LIMIT, so the threshold was
# crossed within minutes of the open, long before the earliest cutoff could matter. Nobody looked
# until the review's N>=20 threshold tripped on 2026-08-03, ninety-one days later, and the answer
# it would have given ("10:00 is already optimal") was manufactured by the bug.
#
# Operator, on being told: *"disappointing to have bad data for months, need to prevent this going
# forward."*
#
# THE CHECK, stated as narrowly as it can be: **a study that varies a parameter must produce
# variation.** If a sweep has >=2 variants and >=MIN_SUBJECTS subjects, and every subject scores
# IDENTICALLY across all of them, the sweep is inert — the parameter is not reaching the code, or
# the code is not reading it. That is decidable from the data alone; it needs no view on whether
# the numbers are *right*.
#
# WHAT IT DELIBERATELY DOES NOT DO: judge plausibility, ranges, or units. Those need a model of the
# domain and would cry wolf; a guard that always fires is not a guard (2026-08-01). This one fires
# only on a signature that is always a defect.
#
# ⚠ The registry below is HAND-MAINTAINED, and that is a real cost: a new sweep lane that is not
# added here is not checked. It is four entries, adding one is part of building a sweep, and the
# alternative — inferring "which column is the swept parameter" — was rejected as too magic to
# trust on money-adjacent telemetry.
_SWEEP_LANES: tuple[tuple[str, str, str, int], ...] = (
    # (table, swept-parameter column, outcome column, min subjects before judging)
    ("mi_orb_extension_shadow", "cutoff_minute", "total_pnl", 10),
    ("mi_giveback_shadow", "arm", "realized_r", 10),
    ("mi_htf_management_shadow", "trail_mode", "realized_r", 10),
    ("mi_consolidation_entry_shadow", "entry_mode", "realized_r", 10),
)
_SWEEP_SUBJECT_KEYS = ("trade_id", "ticker")

# Columns that LOOK like a swept study parameter but are NOT — each must say why, because the
# discovery gate (tests/test_inert_sweep_registry_complete.py) refuses to let anything be silently
# omitted. This is the same shape as the scheduler's role-partition guard: everything discovered
# must be CLASSIFIED, in one list or the other, or the check fails.
_NOT_SWEEP_PARAMS: dict[str, str] = {
    "account_mode": "paper vs live ROUTING, not a studied variable — the two arms are different "
                    "accounts, not variants of one experiment, so identical results are expected.",
    "score_tier":   "the alert's own HIGH/MODERATE grade — a classification of the subject, not a "
                    "parameter we vary over it.",
    "breakeven_armed": "mi_exit_path_shadow's observed state (was breakeven armed on the LIVE "
                    "position that day) — matched on the substring 'arm', not a swept parameter; "
                    "there is only one live rule, nothing is varied over it.",
    # #533 Change 6 (2026-08-22) — mi_catalyst_tier_shadow: OUTPUT columns, not swept settings.
    # There is exactly ONE lattice (catalyst_tier_shadow.shadow_retier); nothing varies per row.
    "shadow_tier_first": "mi_catalyst_tier_shadow's VERDICT at the first scan tick — the shadow "
                    "grader's output, a classification of the subject, not a parameter varied "
                    "over it (same shape as score_tier above).",
    "shadow_tier_last": "mi_catalyst_tier_shadow's VERDICT at the latest scan tick — output, not "
                    "a swept parameter; first/last exist to make intraday grade drift countable.",
    "rule_first":   "mi_catalyst_tier_shadow: WHICH single-lattice rule produced the first "
                    "verdict — provenance of an output, not an experimental arm; every row runs "
                    "the same one lattice.",
    "rule_last":    "mi_catalyst_tier_shadow: rule provenance of the latest verdict — same as "
                    "rule_first; recorded so tier changes are attributable, nothing is varied.",
    "live_tier":    "mi_catalyst_tier_shadow's copy of the LIVE alert tier (HIGH/MODERATE/NULL) "
                    "at the recording tick — the subject's own live classification, mirrored for "
                    "the counterfactual join; same not-a-parameter shape as score_tier above.",
    # #533 separation change (2026-08-22) — mi_ep_score_shadow: OUTPUT columns, not swept
    # settings. Both sides are computed on EVERY row by the same _score_ep (the whole point
    # is the per-row comparison); nothing is varied across rows.
    "sep_tier_first": "mi_ep_score_shadow: the separation side's tier at the first scan tick — "
                    "an output classification of the subject (same shape as score_tier above), "
                    "not a parameter varied over it.",
    "sep_tier_last": "mi_ep_score_shadow: the separation side's tier at the latest tick — "
                    "output, not a swept parameter; first/last make intraday drift countable.",
    "legacy_tier_first": "mi_ep_score_shadow: what the pre-2026-08-22 rubric would have tiered "
                    "this name at the first tick — the recorded counterfactual output, computed "
                    "on every row; not an experimental arm assignment.",
    "legacy_tier_last": "mi_ep_score_shadow: the counterfactual tier at the latest tick — same "
                    "as legacy_tier_first; a comparison record, nothing is varied per row.",
    # #210 build (2026-10-10) — mi_tv_news_shadow's comparison-frame columns: OBSERVATIONS about
    # one alert, not settings varied over it. One matcher, one 10:00 ET cutoff, for every row.
    "our_acting_rule": "mi_tv_news_shadow: the lattice rule behind the grade that ACTED on the "
                    "alert (mi_catalyst_tier_shadow.rule_last, mirrored for the second read-time "
                    "cut) — provenance of an output, same shape as rule_last above; nothing is "
                    "varied per row.",
    "tv_items_after_cutoff": "mi_tv_news_shadow: COUNT of TradingView items published after the "
                    "fixed 10:00 ET actionable cutoff - an observation about the window, bucketed "
                    "by one constant for every row; not a swept parameter (the 'cutoff' substring "
                    "is the only resemblance to mi_orb_extension_shadow.cutoff_minute).",
}


async def run_inert_sweep_check() -> dict[str, Any]:
    """Flag parameter sweeps whose variants all produce identical results.

    Returns {"lanes_scanned", "inert", "skipped", "errors"}. Never raises — a health check that
    dies silently is the failure it exists to prevent, so each lane is isolated."""
    from agents.market_intelligence.db import get_pool

    out: dict[str, Any] = {"lanes_scanned": 0, "inert": [], "skipped": [], "errors": []}
    pool = await get_pool()
    for table, sweep_col, outcome_col, min_subjects in _SWEEP_LANES:
        try:
            async with pool.acquire() as conn:
                cols = {r["column_name"] for r in await conn.fetch(
                    "SELECT column_name FROM information_schema.columns WHERE table_name=$1", table)}
                if not cols:
                    out["skipped"].append({"table": table, "why": "table absent"})
                    continue
                subject = next((k for k in _SWEEP_SUBJECT_KEYS if k in cols), None)
                if subject is None or sweep_col not in cols or outcome_col not in cols:
                    out["skipped"].append({"table": table, "why": "expected columns absent"})
                    continue
                row = await conn.fetchrow(f"""
                    WITH per_subject AS (
                        SELECT {subject} AS s,
                               COUNT(DISTINCT {sweep_col}) AS n_variants,
                               COUNT(DISTINCT COALESCE({outcome_col}::text, '~null~')) AS n_outcomes
                        FROM {table} GROUP BY {subject}
                    )
                    SELECT COUNT(*) AS subjects,
                           COUNT(*) FILTER (WHERE n_variants > 1) AS multi_variant_subjects,
                           COUNT(*) FILTER (WHERE n_variants > 1 AND n_outcomes > 1) AS varied
                    FROM per_subject
                """)
            out["lanes_scanned"] += 1
            multi = int(row["multi_variant_subjects"] or 0)
            varied = int(row["varied"] or 0)
            if multi < min_subjects:
                out["skipped"].append({"table": table, "why": f"only {multi} multi-variant subjects "
                                                              f"(<{min_subjects}) — too early to judge"})
                continue
            if varied == 0:
                out["inert"].append({
                    "table": table, "swept": sweep_col, "outcome": outcome_col,
                    "multi_variant_subjects": multi,
                    "note": (f"{table}: {multi} subjects each scored across multiple {sweep_col} "
                             f"values and NOT ONE produced a different {outcome_col}. The swept "
                             f"parameter is not reaching the code, or the code is not reading it — "
                             f"this sweep is measuring nothing."),
                })
        except Exception as e:  # loud-ok: recorded in out["errors"] and surfaced by the caller — per-lane isolation so one bad table cannot blind the other three
            out["errors"].append({"table": table, "error": f"{type(e).__name__}: {e}"})
    return out


# ── #531 NIGHTLY THEME QUALITY CHECK (2026-08-04) ────────────────────────────────────────────────
#
# WHY. Operator, verbatim: "i'm really asking for quality checks regularly to make sure our themes
# are solid without me needing to check it and review manually" — he should learn a theme defect
# from a Telegram, not from an investigation (which is how #368's diagnosis happened: 5 of 9 theme-
# credit false positives traced to one mechanism nobody was watching for).
#
# FOUR candidate signatures were measured against 97 real trading days of prod mi_themes
# (2026-03-19..2026-08-04, captured once via ssh) before anything shipped. Two survived; two were
# DROPPED — dropping is the documented good outcome, not a shortfall (see each write-up below).
#
# SIGNATURE A — "a theme retired while healthy" (#368/F2's exact target). MEASURED: 165 distinct
# retirement incidents (`mi_audit_log.theme_retired`, clustered — the event re-fires nightly for up
# to ~7 days while the theme lingers in `existing`'s recency window, so incidents are keyed on
# theme NAME, first occurrence). Of those, 129 carry an EXPLICIT same-day `mi_themes` Retired row —
# a DIFFERENT, legitimate mechanism (ADR-0025 Arm-A 2-member dissolve on a validation-flagged
# member, or Pass1/1.5 engine-drop consolidation) that #368/F2 does not touch and this check
# deliberately does NOT fire on (hand-verified: Heavy Transportation Equipment Manufacturers,
# Casual Dining Restaurant Turnaround, Specialty Pharma — all exactly 2 members, explicit Retired
# row same day, score=0/rs_avg=None — the validator correctly dissolving a flagged pair, not a
# silent-death bug). Of the remaining SILENT vanishes (no row at all, any stage, on the retirement
# date), 6 had a healthy last-known state (Fading stage, rs_avg NOT NULL) immediately before
# vanishing — the exact #368/F2 signature (a "held"/score-delta Fading row that still cleared the
# strong-member floor, wrongly counted toward the 5-day retire streak): 'Single-Cell Genomics &
# Spatial Biology Instrumentation' (4/21, rs_avg 88.0), 'Lithium & Battery Critical Minerals Mining'
# (4/29, 93.8), 'Workforce Solutions & Technical Staffing Services' (5/06, 80.3), 'Precision
# Frequency & Timing Defense Electronics' (5/12, 80.2), 'Chip Architecture Licensing & CPU/GPU
# Compute Revival' (5/15, 82.8), and the verified prod case: 'Bitcoin Mining & Crypto Infrastructure
# Operators' (8/04, 84.9 on 8/03). 6/165 = a clean, low-noise signal — every firing hand-checked and
# real. NOTE, named deliberately (not left to only live in reasoning): a SEPARATE, DIFFERENT class
# — a healthy Fading theme dropped via the Pass1/1.5 ENGINE-DROP path (explicit same-day Retired
# row, e.g. 'AI Memory & Storage' 7/13 rs_avg 95.4 the day before) — was seen 4x in the same window
# and is NOT covered here: F2 does not fix it (it never reaches `_count_consecutive_fading`), so
# alerting it under this signature would point at the wrong remediation. Filed as a future
# candidate, not silently dropped.
#
# TWO measurement bugs found and fixed before trusting the number (both worth naming — a guard
# built on a buggy measurement is not a guard): (1) using `theme_date <= retirement_date` instead
# of `< ` double-counted a coincidental SAME-NAME rediscovery born in the identical nightly run as
# the old instance's retirement (e.g. 'Precious Metals Royalty & Streaming Companies' 8/03 — a 2-
# ticker Fading sub-theme retired AND a 4-ticker Nascent theme with the identical Haiku-generated
# name was born, same run) — fixed by requiring the lookup strictly BEFORE the retirement date.
# (2) the daily re-fire of `theme_retired` (discovered via this measurement) would have made an
# un-clustered incident count meaningless — fixed by clustering same-name events >7 days apart into
# one incident and keying dedupe on theme name alone (never name+date), so the persisting condition
# doesn't wallpaper the channel on night two.
#
# SIGNATURE B — "a member pruned while its RS was rising" (#368/F3's exact target — the
# `ticker_prune_held_rising` hold is supposed to catch and HOLD these, not let them prune).
# MEASURED: mirroring the ENGINE'S OWN exact prune gate (PRUNE_RS_HARD=25 candidate on any day;
# PRUNE_RS_SOFT=35 candidate only on the 3rd consecutive sub-floor day; >=35 never a candidate —
# an earlier pass that skipped this gate would have false-fired on tickers the engine was never
# going to prune at all) and excluding (a) #214 mass-evictions (>=3 leavers AND >=50% of the
# theme's membership gone at once — a validation strip, not a daily prune) and (b) tickers that
# MOVED to another live theme the same night (present somewhere in today's board — reassignment,
# not a prune): 164 prune-shaped exits over the window, 25 RISING (theme_engine._rs_rising: newest
# RS > oldest RS over the last 6 sessions, >=4 points of history). Of the 14 with a full 10-session
# forward window: 11 recovered to RS>=50, 2 stayed dead, 1 sat in limbo — 79% recovered, vs the
# FALLING control (the hold correctly still prunes these): 35/97 = 36% recovered. That 79-vs-36
# spread, not the raw firing count, is the evidence these are real defects, not noise — an ignited
# recovery pruned early, not routine decay. Verified case inside the window: IREN + APLD pruned
# from 'AI Compute & GPU Data Center Hosting Operators' 7/22 while both were igniting (the exact
# #368 miner-cohort mechanism F3 now holds instead of prunes).
#
# 2026-10-16 — A THIRD exclusion, found in prod rather than in the measurement window: a member
# another rule removed THE SAME ET NIGHT is not an RS prune. The guard flagged 3 members in 30 days
# (HAYW + OKLO 09-17, IBP 10-16) and all three were the carry-forward filter's sector-outlier strip
# (`theme_carryforward_filter_stripped`); validator removals (`ticker_revalidated_out`) are the same
# class. `_explained_departures` drops them before RS is read; the audit read fails open.
#
# DROPPED — fragmentation (2+ live themes sharing >=50% of the smaller theme's members): 251
# day-level firings across 122 DISTINCT theme-name pairs in the same window — far too broad to ship
# (a guard that always fires is not a guard). More important than the noise count: the #368
# diagnosis already identified the real fragmentation signature as "zero crypto x AI pairs were
# EVER proposed for adjudication" (theme_merge_arm's Stage-A family gap), not "two themes overlap"
# — overlap is Arm-B's normal INPUT (the machinery that resolves it working as intended), so an
# overlap-percentage alarm would fire on healthy operation and need domain judgment ("same cohort,
# or two adjacent-but-distinct industries?") to tell real fragmentation from coincidence — exactly
# what this check's template (#521 inert-sweep) refuses to do. The real check (pairs never
# proposed) is F1's territory: withdrawn at its own gate 2026-08-04, filed #529, gated on #471
# (parent/child persistence not yet built). Building a parallel overlap alarm now would duplicate
# work already scoped correctly elsewhere and would not be trustworthy on its own terms.
#
# DROPPED — churn (a theme born-and-dead inside N days, repeatedly, in one ticker neighbourhood):
# 42 of 301 distinct names (14%) born-and-gone within 5 calendar days — mostly normal Nascent
# mortality (a cluster that just didn't have legs), not evidence of a defect on its own. The
# "repeatedly, in the same neighbourhood" qualifier the operator specified requires clustering
# short-lived themes by ticker-overlap across MULTIPLE deaths — the same neighbourhood-identity
# problem fragmentation has, and the same reason it isn't trustworthy to ship today.
#
# Measurement + hand-checks: docs/analysis/531_theme_quality_measurement_2026-08-04.md.
#
# WIRING: registered in `_post_nightly_audit_job` (scheduler.py) the same way `run_inert_sweep_check`
# is — own try/except so a failure here can't break the audit job; each signature isolated inside
# `run_theme_quality_check` (one bad query can't blind the other). Dedupe copies the inert-sweep
# idiom exactly (`mi_audit_log` IS the state; `SELECT DISTINCT split_part(summary, ':', 1)`) and
# fails OPEN — a broken dedupe read costs a duplicate alert, never a missed one. Both event types
# ('theme_retired_while_healthy', 'theme_member_pruned_while_rising') persist forever once
# announced — each finding is a discrete past event (a specific retirement, a specific prune), not
# an ongoing condition that can "heal" the way a null column can, so there is no resolve/re-open
# path here (unlike increment 2's reconcile above).

# Mirrors theme_engine.py's exact prune-gate constants + rising test — mirrored (not imported) so
# this file's lightweight-import discipline holds (see `_is_trading_day`'s docstring), with a pin
# test (tests/test_theme_quality_check.py) asserting byte-parity against the real engine values so
# a future threshold change can't silently drift this check out of sync with what it's guarding.
_PRUNE_RS_HARD_MIRROR = 25.0
_PRUNE_RS_SOFT_MIRROR = 35.0
_PRUNE_HOLD_MIN_POINTS_MIRROR = 4


def _rs_rising_mirror(hist: list[float]) -> bool:
    """Mirrors theme_engine._rs_rising exactly (byte-parity pinned by
    tests/test_theme_quality_check.py): newest-first `hist`, rising iff >=4 points
    AND hist[0] (newest) > hist[-1] (oldest, up to 6 sessions back) AND hist[0] is
    not below EVERY intermediate reading.

    The second clause was added 2026-08-26. The endpoint-only test compares two
    points and is blind to everything between, so a collapse whose oldest reading
    is a one-day trough scored as rising — this check's OWN 2026-08-25 flag on
    BLDR (`[10.0, 13.8, 25.7, 29.4, 29.2, 5.9]`, a 29 → 10 collapse) was a false
    alarm produced exactly that way. Full derivation + the four rejected broader
    shape tests: theme_engine._rs_rising's docstring."""
    if len(hist) < _PRUNE_HOLD_MIN_POINTS_MIRROR or hist[0] <= hist[-1]:
        return False
    interior = hist[1:-1]
    return not interior or hist[0] >= min(interior)


_RETIREMENT_LOOKBACK_DAYS = 7  # mirrors get_active_themes(stale_after_days=7) — the engine's
                               # own definition of "still the same lifecycle"


def _evaluate_theme_retirement(today, history: list[dict]) -> dict | None:
    """Pure decision for ONE candidate name (already known to have a fresh `theme_retired`
    audit event): given its mi_themes rows in [today-7, today] (most-recent-first, from
    `get_theme_history_window`), decide whether this was a SILENT vanish from a healthy
    Fading state — the #368/F2 signature — vs. one of the other legitimate retirement
    shapes this check must stay silent on.

    Returns a flag dict when: (a) NO row exists for `today` itself — an explicit same-day
    row means a DIFFERENT mechanism (ADR-0025 Arm-A 2-member dissolve, or Pass1/1.5
    engine-drop consolidation) that F2 doesn't touch, and firing on it would point at the
    wrong fix; AND (b) the most recent PRIOR row (theme_date < today, within
    `_RETIREMENT_LOOKBACK_DAYS` — `get_active_themes`'s own liveness horizon, enforced HERE
    too, not just by the caller's SQL bound, so this function stays correct even if a wider
    history list is ever passed in) has stage == 'Fading' AND rs_avg IS NOT NULL (the theme
    still cleared the strong-member floor the day it vanished). Returns None otherwise —
    including a weak Fading row (rs_avg IS NULL, the CORRECT, expected retirement shape), a
    stale reused-name row outside the lookback, and no prior history at all.
    """
    if history and history[0]["theme_date"] == today:
        return None  # explicit same-day row — a different, non-F2 mechanism
    prior = next((r for r in history if r["theme_date"] < today), None)
    if prior is None:
        return None  # no recent history to judge — can't confirm "healthy"
    if (today - prior["theme_date"]).days > _RETIREMENT_LOOKBACK_DAYS:
        return None  # a reused name's stale prior life — not "just retired while healthy"
    if prior["stage"] != "Fading" or prior["rs_avg"] is None:
        return None
    return {
        "prior_date": prior["theme_date"],
        "prior_rs_avg": prior["rs_avg"],
        "prior_score": prior.get("score"),
    }


def _is_mass_eviction(n_gone: int, prior_member_count: int) -> bool:
    """Mirrors theme_engine.py's #214 mass-eviction signature: >=3 leavers AND >=50% of
    prior membership gone at once — a validation strip / Arm-A dissolve, not a daily prune.
    The rising-hold only concerns individual PRUNE decisions; scoring a strip event here
    would be pure noise (unrelated to RS trajectory by construction)."""
    return n_gone >= 3 and n_gone * 2 >= prior_member_count


def _evaluate_pruned_while_rising(rs_now: float | None, hist3: list[float], hist6: list[float]) -> dict | None:
    """Pure decision for ONE ticker that left a still-alive theme overnight (already known
    to not be part of a mass-eviction and not present in any theme today — i.e. not moved):
    does this look like a #368/F3 hold regression?

    `hist3`/`hist6` are the ticker's most-recent-first rs_composite history (3 and 6
    sessions respectively, from ONE `get_recent_rs_batch(..., days=6)` call — hist3 is
    hist6[:3]). Mirrors the ENGINE'S OWN exact prune-candidacy gate before judging rising,
    so a ticker the engine was never going to prune in the first place (e.g. RS 40, never a
    candidate at all) can't false-fire here for leaving for some OTHER reason (a move to another
    theme, a strip or a validator removal — all excluded upstream in `_check_pruned_while_rising`):
      rs_now < HARD(25)          -> a prune candidate every day
      HARD <= rs_now < SOFT(35)  -> a candidate ONLY if the last 3 sessions were ALL < SOFT
      rs_now >= SOFT             -> never a prune candidate — not this check's concern
    Returns a flag dict only when it WAS a prune candidate AND `_rs_rising_mirror(hist6)` is
    True. Returns None otherwise (falling exits — the hold correctly still prunes those).
    """
    if rs_now is None:
        return None
    if rs_now < _PRUNE_RS_HARD_MIRROR:
        candidate = True
    elif rs_now < _PRUNE_RS_SOFT_MIRROR:
        candidate = len(hist3) >= 3 and all(v < _PRUNE_RS_SOFT_MIRROR for v in hist3)
    else:
        candidate = False
    if not candidate or not _rs_rising_mirror(hist6):
        return None
    return {"rs_now": rs_now, "hist": list(hist6)}


_STRIP_EVENT = "theme_carryforward_filter_stripped"
_VALIDATOR_EVENT = "ticker_revalidated_out"
# The `<category>=[...]` lines of the carry-forward filter's strip row that mean "this ticker was
# REMOVED" (theme_engine._apply_carryforward_deterministic_filter's `reason_parts`). `comove_kept`
# is deliberately NOT here: the writer logs it in the same row, but those tickers were KEPT — a
# comove-kept member that later leaves on RS must still be scored. The round-trip test in
# tests/test_theme_quality_check.py exercises every current arm; a NEW strip category must be added
# here and to that test (until then its tickers still page — fail open, nothing hidden).
_STRIP_REMOVAL_CATEGORIES = frozenset(
    {"deal_pinned", "banned", "cooldown", "sector_outlier", "comove_below_bar"}
)


def _parse_strip_detail(detail: str | None) -> tuple[str, set[str]] | None:
    """Parse one `theme_carryforward_filter_stripped` detail into (theme, removed tickers), or
    None when the row cannot be trusted. Writer format (theme_engine.py):
        theme=<name>\\npre_size=N post_size=M\\n<category>=['A', 'B']\\n...
    FAIL OPEN: any unparseable removal line, or a missing `theme=` line, voids the WHOLE row —
    an unreadable row explains nothing, so a real regression is never hidden by a parse guess."""
    theme: str | None = None
    removed: set[str] = set()
    for line in (detail or "").split("\n"):
        if theme is None and line.startswith("theme="):
            theme = line[len("theme="):]
            continue
        key, sep, rest = line.partition("=")
        if not sep or key not in _STRIP_REMOVAL_CATEGORIES:
            continue
        try:
            val = ast.literal_eval(rest.strip())
        except (ValueError, SyntaxError):
            return None
        if not isinstance(val, list) or not all(isinstance(t, str) for t in val):
            return None
        removed.update(val)
    if theme is None:
        return None
    return theme, removed


def _explained_departures(
    rows: list[dict], pairs: list[tuple[str, str]], removal_fmt: str,
) -> set[tuple[str, str]]:
    """Of the (theme, ticker) `pairs`, those another rule removed on the SAME ET night, per the
    night's audit `rows` (db.get_theme_departure_explanations): the carry-forward filter's strip
    (theme line must equal the theme; ticker must sit in a removal category) or the validator's
    `ticker_revalidated_out` (summary equals `removal_fmt` filled with this ticker and theme).
    Pure — no DB. Anything that does not match exactly is NOT explained (fail open)."""
    stripped: set[tuple[str, str]] = set()
    validator_summaries: set[str] = set()
    for r in rows:
        if r.get("event_type") == _STRIP_EVENT:
            parsed = _parse_strip_detail(r.get("detail"))
            if parsed is not None:
                theme, removed = parsed
                stripped.update((theme, t) for t in removed)
        elif r.get("event_type") == _VALIDATOR_EVENT:
            validator_summaries.add(r.get("summary") or "")
    return {
        (name, tk) for name, tk in pairs
        if (name, tk) in stripped or removal_fmt.format(tk=tk, theme=name) in validator_summaries
    }


async def _check_theme_retirements(conn, today) -> dict[str, Any]:
    """Signature A. Isolated by the caller's try/except — a bad query here must not blind
    signature B. Returns {"flags": [...], "errors": [...]}."""
    out: dict[str, Any] = {"flags": [], "errors": []}
    start = today - timedelta(days=1)
    names = await get_theme_retired_candidate_names(conn, start, today)
    if not names:
        return out
    history_by_name = await get_theme_history_window(conn, names, today, lookback_days=7)
    for name in names:
        verdict = _evaluate_theme_retirement(today, history_by_name.get(name, []))
        if verdict is not None:
            out["flags"].append({"name": name, **verdict})
    return out


async def _check_pruned_while_rising(conn, today, prior_date) -> dict[str, Any]:
    """Signature B. Isolated by the caller's try/except — a bad query here must not blind
    signature A. Returns {"flags": [...], "errors": [...], "explained_by_other_rule": n}.

    A departure is scored against the RS hold ONLY if no other rule removed the member the same
    ET night: the carry-forward filter's strip (sector outlier / banned / cooldown / deal-pinned /
    comove-below-bar) and the validator's removal are not RS prunes, so the #368 hold never
    decided them (#531, 2026-10-16: HAYW + OKLO 09-17 and IBP 10-16 were each a sector-outlier
    strip, paged as "pruned while rising"). Those are dropped before RS is read and counted in
    `explained_by_other_rule`. The audit read FAILS OPEN — if it errors, nothing is explained
    away and every candidate is scored as before."""
    out: dict[str, Any] = {"flags": [], "errors": [], "explained_by_other_rule": 0}
    departures = await get_theme_member_departures(conn, today, prior_date)
    if not departures:
        return out

    by_theme: dict[str, list[dict]] = {}
    for d in departures:
        by_theme.setdefault(d["name"], []).append(d)

    candidates: list[dict] = []
    for name, rows in by_theme.items():
        # Mass-eviction is judged on ALL leavers (moved + not-moved) — a structural split
        # (e.g. one 18-member theme dividing into two child themes, 16 moved + 1 straggler)
        # must be excluded WHOLESALE, before the moved-filter would otherwise shrink it down
        # to "1 of 18", hiding the split and scoring the straggler as an ordinary prune day.
        prior_member_count = rows[0]["prior_member_count"]
        if _is_mass_eviction(len(rows), prior_member_count):
            continue
        gone = [r for r in rows if not r["moved_today"]]
        if not gone:
            continue
        candidates.extend({"name": name, "ticker": r["ticker"]} for r in gone)

    if not candidates:
        return out

    try:
        # Function-local: theme_engine pulls in anthropic + numpy, which this module's imports
        # deliberately avoid. The format is imported, never re-typed, so a reworded validator
        # summary cannot silently stop matching.
        from agents.market_intelligence.theme_engine import _REMOVAL_SUMMARY_FMT
        explained = _explained_departures(
            await get_theme_departure_explanations(conn, today),
            [(c["name"], c["ticker"]) for c in candidates],
            _REMOVAL_SUMMARY_FMT,
        )
    except Exception as e:
        logger.warning("theme_quality_check: other-rule explanation read failed, scoring every "
                       "departure (fail open): %s", e)
        out["errors"].append({"signature": "pruned_while_rising",
                              "error": f"explanation read failed (fail-open): {e}"})
        explained = set()
    if explained:
        logger.info("theme_quality_check: %d departure(s) explained by another rule the same "
                    "night, not scored: %s", len(explained), sorted(explained))
        out["explained_by_other_rule"] = len(explained)
        candidates = [c for c in candidates if (c["name"], c["ticker"]) not in explained]
        if not candidates:
            return out

    tickers = sorted({c["ticker"] for c in candidates})
    # rs_now must be the ticker's EXACT-today value, not "most recent available" —
    # get_recent_rs_batch silently falls back to a prior date for a ticker absent from
    # today's snapshot, which would misrepresent a stale value as current. A ticker with no
    # row for `today` at all is exactly the engine's SEPARATE missing-data prune branch
    # (theme_engine.py's `missing_rs_tickers`), which prunes on 5-day history and never
    # consults `_rs_rising` — scoring it here would be a false analogy to what the engine did.
    rs_today = await get_rs_on_date(conn, tickers, today)
    rs_hist = await get_recent_rs_batch(tickers, today, days=6)
    for c in candidates:
        rs_now = rs_today.get(c["ticker"])
        if rs_now is None:
            continue  # not in today's RS snapshot — the engine's other prune path, not ours
        hist6 = rs_hist.get(c["ticker"], [])
        verdict = _evaluate_pruned_while_rising(rs_now, hist6[:3], hist6)
        if verdict is not None:
            out["flags"].append({**c, **verdict})
    return out


def _format_retirement_flag(f: dict[str, Any]) -> str:
    # Plain text, no Markdown entities — this line lives INSIDE a ``` code block (below), where
    # Telegram Legacy Markdown does not parse further formatting. Theme names are free text from
    # Haiku (can contain &, -, digits, anything) — inline backticks/asterisks around a dynamic
    # value is exactly the class of bug #148/#121 exist to prevent (unbalanced entities -> 400).
    return (
        f"RETIRED  {f['name']}: was Fading, rs_avg {f['prior_rs_avg']:.1f} "
        f"on {f['prior_date'].isoformat()}, gone the next run"
    )


def _format_prune_flag(f: dict[str, Any]) -> str:
    hist = ", ".join(f"{v:.0f}" for v in f["hist"])
    return (
        f"PRUNED   {f['ticker']} left {f['name']}: RS {f['rs_now']:.1f} while rising — "
        f"last 6 sessions (newest→oldest): {hist}"
    )


async def run_theme_quality_check(conn=None) -> dict[str, Any]:
    """Nightly THEME QUALITY check (#531, operator 2026-08-04) — the two signatures measured
    and hand-verified above. Runs both signatures, each isolated so a bad query in one can't
    blind the other; dedupes each against its own permanent history (the inert-sweep idiom,
    failing OPEN); logs an audit row + sends ONE grouped Telegram only for NEW findings.

    Returns a summary dict: dates used, per-signature flag counts (fresh only), errors, and
    `explained_by_other_rule` (prune-guard departures a strip/validator removed the same night).
    """
    if conn is None:
        pool = await get_pool()
        async with pool.acquire() as acquired:
            return await run_theme_quality_check(acquired)

    today = et_today()
    summary: dict[str, Any] = {
        "today": today.isoformat(),
        "retired_while_healthy": [],
        "pruned_while_rising": [],
        "explained_by_other_rule": 0,
        "assignment_producing_nothing": [],
        "errors": [],
    }

    # ── Signature C — THE ASSIGNMENT STAGE PRODUCED NOTHING (#543, 2026-08-07) ────────────────
    # Added after a TOTAL, TEN-DAY, SILENT outage: every `theme_assignment` call from 07-28 to
    # 08-07 burned exactly its 4000-token ceiling and ended in either "proposed 0 assignment(s)"
    # (11x) or `assignment_silent_stop` (2x). Not one successful assignment in the window, while
    # the board showed 91 themes averaging 3.2 members and a whole gapping software cohort in
    # none. The operator found it by asking; nothing told anyone.
    #
    # It hid because "proposed 0 assignments" is a TELEMETRY line, not an error — a total outage
    # reads exactly like a quiet night. So the signature is deliberately about the STREAK, not a
    # single night: zero assignments on ONE night is normal (nothing needed re-homing); zero on
    # THREE CONSECUTIVE nights the engine ran is a dead stage.
    try:
        c_rows = await conn.fetch("""
            SELECT (created_at AT TIME ZONE 'America/New_York')::date AS d,
                   count(*) FILTER (WHERE event_type = 'assignment_silent_stop')       AS stops,
                   count(*) FILTER (WHERE event_type = 'assignment_llm_proposed'
                                    AND summary LIKE '%proposed 0 assignment%')        AS zeros,
                   count(*) FILTER (WHERE event_type = 'assignment_llm_proposed'
                                    AND summary NOT LIKE '%proposed 0 assignment%')    AS produced
              FROM mi_audit_log
             WHERE event_type IN ('assignment_llm_proposed', 'assignment_silent_stop')
               AND created_at > now() - interval '10 days'
             GROUP BY 1 ORDER BY 1 DESC LIMIT 5
        """)
        # Only nights the stage actually RAN count — a weekend with no run is not a failure.
        ran = [r for r in c_rows if (r["stops"] + r["zeros"] + r["produced"]) > 0]
        barren = []
        for r in ran[:3]:
            if r["produced"] == 0:
                barren.append({"date": r["d"].isoformat(),
                               "silent_stops": int(r["stops"]), "zero_proposals": int(r["zeros"])})
            else:
                break          # streak broken by a night that produced something
        if len(barren) >= 3:
            summary["assignment_producing_nothing"] = barren
    except Exception as e:
        logger.warning("theme_quality_check: assignment-barren signature failed: %s", e)
        summary["errors"].append({"signature": "assignment_producing_nothing", "error": str(e)})

    # ── Signature A ──────────────────────────────────────────────────────────────────────────
    try:
        a_result = await _check_theme_retirements(conn, today)
        summary["retired_while_healthy"] = a_result["flags"]
    except Exception as e:
        logger.warning("theme_quality_check: retirement signature failed: %s", e)
        summary["errors"].append({"signature": "retired_while_healthy", "error": str(e)})

    # ── Signature B ──────────────────────────────────────────────────────────────────────────
    try:
        dates = await get_latest_two_theme_dates(conn)
        if dates is None:
            summary["errors"].append({"signature": "pruned_while_rising",
                                       "error": "fewer than 2 distinct theme_date snapshots — skip"})
        else:
            latest_date, prior_date = dates
            b_result = await _check_pruned_while_rising(conn, latest_date, prior_date)
            summary["pruned_while_rising"] = b_result["flags"]
            summary["explained_by_other_rule"] = b_result["explained_by_other_rule"]
            summary["errors"].extend(b_result["errors"])
    except Exception as e:
        logger.warning("theme_quality_check: prune signature failed: %s", e)
        summary["errors"].append({"signature": "pruned_while_rising", "error": str(e)})

    # ── Dedupe (fails OPEN — a broken read costs a duplicate alert, never a missed one) ───────
    async def _dedupe(flags: list[dict], event_type: str, key_fn) -> list[dict]:
        try:
            already = await get_theme_quality_alerted_targets(conn, event_type)
        except Exception as e:
            logger.warning("theme_quality_check: dedupe read failed for %s (will re-announce): %s",
                           event_type, e)
            already = set()
        return [f for f in flags if key_fn(f) not in already]

    fresh_retirements = await _dedupe(
        summary["retired_while_healthy"], "theme_retired_while_healthy", lambda f: f["name"])
    fresh_prunes = await _dedupe(
        summary["pruned_while_rising"], "theme_member_pruned_while_rising",
        lambda f: f"{f['ticker']}@{f['name']}")

    for f in fresh_retirements:
        await log_audit_event(
            "theme_retired_while_healthy",
            f"{f['name']}: retired while healthy (Fading rs_avg={f['prior_rs_avg']:.1f} "
            f"on {f['prior_date'].isoformat()})",
            detail=str(f),
        )
    for f in fresh_prunes:
        await log_audit_event(
            "theme_member_pruned_while_rising",
            f"{f['ticker']}@{f['name']}: pruned while RS rising (RS={f['rs_now']:.1f})",
            detail=str(f),
        )

    summary["retired_while_healthy"] = fresh_retirements
    summary["pruned_while_rising"] = fresh_prunes

    # ── Alert ────────────────────────────────────────────────────────────────────────────────
    barren = summary.get("assignment_producing_nothing") or []
    if barren:
        # Deliberately NOT deduped and NOT grouped with the two lifecycle signatures: this is a
        # STAGE OUTAGE, not a per-theme finding, and it must keep shouting every night until it
        # is fixed. The 07-28→08-07 outage was silent for ten days precisely because its only
        # trace was a routine-looking telemetry line.
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            n = len(barren)
            body = "\n".join([
                "🔴 THEME ASSIGNMENT IS PRODUCING NOTHING",
                "",
                f"{n} consecutive engine nights with ZERO successful assignments:",
                "```",
                *[f"{b['date']}  silent_stops={b['silent_stops']}  zero_proposals={b['zero_proposals']}"
                  for b in barren],
                "```",
                "This is the stage that puts stocks INTO themes. Zero for one night is normal;",
                "zero for three consecutive runs means it is dead — check max_tokens exhaustion",
                "and tool_choice on theme_engine's assignment loop (#543, the 2026-08-07 outage).",
            ])
            await send_telegram_message(body)
        except Exception as e:
            logger.warning("theme_quality_check: barren-assignment telegram failed: %s", e)
            summary["errors"].append({"telegram_barren": str(e)})
        await log_audit_event(
            "theme_assignment_barren",
            f"{len(barren)} consecutive engine nights with zero successful theme assignments",
            detail=str(barren),
        )

    if fresh_retirements or fresh_prunes:
        # Dynamic free-text (theme names, tickers) goes INSIDE a ``` code block — the same
        # discipline as run_inert_sweep_check / run_row_count_drift_sweep — so Legacy Markdown
        # never attempts to parse entities out of Haiku-generated names (verify-operator-facing-
        # surface: an unbalanced `_`/`*` in a name must not be able to lose the whole alert).
        lines = ["🩺 THEME QUALITY", ""]
        if fresh_retirements:
            lines.append("Retired while healthy (#368/F2 regression guard):")
            lines.append("```")
            lines.extend(_format_retirement_flag(f) for f in fresh_retirements)
            lines.append("```")
        if fresh_prunes:
            lines.append("Member pruned while rising (#368/F3 regression guard):")
            lines.append("```")
            lines.extend(_format_prune_flag(f) for f in fresh_prunes)
            lines.append("```")
        lines.append("")
        lines.append("These are the two theme-lifecycle bugs #368 fixed (F2/F3) — this is the "
                     "nightly guard that the fixes keep working (#531).")
        body = "\n".join(lines)
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            await send_telegram_message(body)
        except Exception as e:
            logger.warning("theme_quality_check: telegram send failed: %s", e)
            summary["errors"].append({"telegram": str(e)})
    else:
        note = (
            f"clean: {len(summary.get('retired_while_healthy', []))} retirement flag(s), "
            f"{len(summary.get('pruned_while_rising', []))} prune flag(s)"
            + (f"; {summary['explained_by_other_rule']} departure(s) explained by another rule"
               if summary["explained_by_other_rule"] else "")
            + (f"; {len(summary['errors'])} error(s)" if summary["errors"] else "")
        )
        await log_audit_event("theme_quality_clean", note, detail=str(summary))

    if summary["errors"]:
        logger.warning("theme_quality_check completed with %d error(s): %s",
                       len(summary["errors"]), summary["errors"])

    return summary


# ══════════════════════════════════════════════════════════════════════════════════════════════
# #534 D3(b) — ECOSYSTEM REACTIVATION detector (2026-08-05, design doc
# docs/analysis/534_theme_universe_expansion_2026-08-05.md §5b). Deterministic, $0, no LLM.
#
# THE SIGNAL: a dormant ecosystem "coming back alive" (operator, 2026-08-04, on the duplicate
# defense themes: "multiple defense stocks moving and having EP around the same time… this group
# is coming back alive after a dormant period"). EP alerts are the only signal in the system that
# sees a wake-up on day one — RS is a 1/3/6-month lookback, so a dormant group has low RS by
# construction, and on 08-04 the signal EXISTED in prod only as five duplicate births nobody
# aggregated. This detector is that aggregation: nightly, map recent HIGH EP tickers to their
# ecosystems (mi_theme_ecosystems lineage memory), and fire when a DORMANT ecosystem collects a
# cluster against a quiet trailing baseline. Observability + a discovery seed — NEVER a theme
# birth (the source is allowlist-excluded from auto-promote; the birth gate owns promotion).
#
# THRESHOLDS — DERIVED, NOT PICKED (replayed over 66 real prod sessions 2026-05-06..2026-08-05,
# 324 HIGH ticker-day alerts; capture + scripts in the #534 build report):
#
#   WINDOW = 5 sessions, CLUSTER >= 3 distinct tickers. The (session, ecosystem) cluster-size
#   distribution over the window: size-1 = 104 pairs, size-2 = 35, size-3 = 11, size-4 = 4
#   (dormant-ecosystem subset: 48 / 15 / 3 / 2). K=3 sits at the elbow: pairs are ~10× more
#   common than triples and are ALREADY other machinery's territory (Lane-2's 2-member same-day
#   anchor; the birth gate's two-sighting arm). Hand-checked what K=2 would admit — 4 extra
#   incidents: DDOG+FTNT (unrelated May earnings gaps), QBTS+RGTI (a pair, not a group),
#   AEHR+TSEM (unconnected semi stories), HUT+IREN (the July miner wake-up — real, but the
#   Lane-2 v2 registry's own acceptance case, 2-member-shaped). K=3 keeps only group-scale.
#
#   BASELINE = 15 prior sessions, QUIET = <= 1 distinct mapped ticker. Across the whole replay
#   only TWO dormant-ecosystem clusters >= 3 exist, and the baseline separates them exactly:
#   E-DEF 08-04/08-05 (baseline 0 — fires, the real wake-up) vs E-AISEMI 07-31..08-05
#   (ARM+LRCX+SIMO, all reporting EARNINGS the same night 07-30, baseline 2 = AEHR+TSEM —
#   correctly suppressed). Q=2 would admit the semis earnings night; B=10 shortens the memory
#   below AEHR/TSEM and admits it too. THIS is the §5 confounder proof: the dormancy + quiet-
#   baseline preconditions are what separate a wake-up from a broad earnings week — the late-July
#   "Technology cluster of 14" fired NOTHING (its names map to LIVE ecosystems — E-AISEMI,
#   E-AIINFRA, E-SAAS, all with non-Fading themes — or map nowhere, having no theme lineage).
#
#   DORMANCY is judged at the WINDOW-START session S0 (board strictly before S0, 7-day liveness
#   horizon mirroring get_active_themes(stale_after_days=7)): dormant = no mapped live theme, or
#   every one Fading. Anchored at S0, not tonight, because births DURING the window are the
#   engine REACTING to the same burst (all five 08-04 defense births land inside it) — judged at
#   D they mask the exact signal this detector exists to surface. Measured: judging dormancy at
#   D never fires at all on the fixture.
#
#   MAPPING: ticker -> e_codes via ANY non-Retired mi_themes membership row (theme_date <= D)
#   whose name is in mi_theme_ecosystems — INCLUDING tonight's board (the reactive births are
#   how new wake-up names reach the dormant lineage's e_code; strictly-prior membership maps 0
#   of the 4 defense tickers — the dead themes never held them), else the taxonomy's exemplar
#   tickers. SECTOR fallback was measured and REJECTED: a conservative 1:1 sector map added
#   E-INDL@05-06 (9 unrelated industrials — CYRX cold-chain, GEO prisons, BLBD buses: a breadth
#   week, not a group) and E-COMM@05-14 (NBIS+STUB+VSNT — three unrelated stories sharing a
#   sector label). Sector grouping is exactly the "earnings surge is not a theme" trap.
#
# RESULT at the chosen shape: ONE incident in 66 sessions — E-DEF first-fire 2026-08-04,
# 4 tickers {AMRC, PLTR, TSAT, VOYG}, baseline 0, board-at-S0 all-Fading. (KTOS, the 5th design
# ticker, alerts 08-05 and joins via that night's board when the engine maps it.) An incident
# self-terminates in ~W sessions (its own alerts walk into the baseline; the reactive births end
# dormancy at S0 as the window advances) — measured 4 fire-days max, hence the RECENCY-bounded
# dedupe (10 days > the longest incident, < a genuine re-awakening months later).
#
# WIRING: _post_nightly_audit_job (scheduler.py), 17:30 ET — after the 17:00 theme engine, so
# tonight's board + ecosystem mappings exist when the detector reads them. Own try/except;
# dedupe fails OPEN; a missing table/column is SKIPPED with a distinct reason, never a finding.
# ══════════════════════════════════════════════════════════════════════════════════════════════

REACT_WINDOW_SESSIONS = 5    # burst window (sessions present in the data, never calendar days)
REACT_BASELINE_SESSIONS = 15  # trailing quiet-memory window (≈ the design's "prior three weeks")
REACT_MIN_CLUSTER = 3        # distinct mapped alert tickers in-window to call it a group
REACT_MAX_BASELINE = 1       # "quiet": at most 1 distinct mapped ticker in the baseline
REACT_DEDUPE_DAYS = 10       # one announcement per incident (longest measured incident: 4 fire-days)
_REACT_BOARD_LOOKBACK_DAYS = 7  # mirrors get_active_themes(stale_after_days=7) — pinned by test


def _is_missing_db_object(e: Exception) -> bool:
    """A missing table/column (asyncpg UndefinedTable/UndefinedColumn, or the textual
    'does not exist' a raw driver error carries) — the caller SKIPS with a distinct
    reason instead of reporting a finding or an error. Checked by NAME so this module
    never imports asyncpg (lightweight-import discipline, see _is_trading_day)."""
    return type(e).__name__ in ("UndefinedTableError", "UndefinedColumnError") \
        or "does not exist" in str(e)


def _evaluate_ecosystem_reactivation(
    window_by_eco: dict[str, set],
    baseline_by_eco: dict[str, set],
    live_stages_by_eco: dict[str, dict[str, str]],
    window_dates_by_eco: dict[str, set] | None = None,
) -> list[dict[str, Any]]:
    """Pure decision over pre-aggregated per-ecosystem sets: fire when a DORMANT
    ecosystem (no live theme at window-start, or every one Fading) collected
    >= REACT_MIN_CLUSTER distinct alert tickers in-window against a quiet trailing
    baseline (<= REACT_MAX_BASELINE distinct mapped tickers). Returns flag dicts,
    deterministically ordered by e_code. All three preconditions measured against
    real prod incidents — see the #534 section header for what each one excludes."""
    flags: list[dict[str, Any]] = []
    for e_code in sorted(window_by_eco):
        tickers = window_by_eco[e_code]
        if len(tickers) < REACT_MIN_CLUSTER:
            continue
        baseline = baseline_by_eco.get(e_code, set())
        if len(baseline) > REACT_MAX_BASELINE:
            continue  # not quiet — the E-AISEMI earnings-night shape stays silent
        stages = live_stages_by_eco.get(e_code, {})
        if stages and any(st != "Fading" for st in stages.values()):
            continue  # a live non-Fading theme at window start — not dormant
        dates = (window_dates_by_eco or {}).get(e_code, set())
        flags.append({
            "e_code": e_code,
            "tickers": sorted(tickers),
            "n_window": len(tickers),
            "n_days": len(dates),
            "n_baseline": len(baseline),
            "baseline_tickers": sorted(baseline),
            "fading_themes": sorted(stages),
        })
    return flags


def _format_reactivation_flag(f: dict[str, Any], display_name: str = "") -> list[str]:
    """The operator lines for one firing — plain text inside a ``` code block (the
    #148/#121 discipline: no Markdown entities around dynamic strings)."""
    disp = f" ({display_name})" if display_name else ""
    dorm = ("all themes Fading" if f.get("fading_themes") else "no live theme")
    days = f["n_days"] if f.get("n_days") else "?"
    return [
        f"{f['e_code']}{disp} reactivating: {f['n_window']} EPs/{days}d, {dorm}",
        f"  {' '.join(f['tickers'])} · baseline {f['n_baseline']} "
        f"in prior {REACT_BASELINE_SESSIONS} sessions",
    ]


async def run_ecosystem_reactivation_check(conn=None) -> dict[str, Any]:
    """Nightly ECOSYSTEM REACTIVATION detector (#534 D3(b)) — see the section header
    for the derived thresholds and the both-ways measurement. Fires an operator line
    + seeds a discovery candidate (source='ecosystem_reactivation', allowlist-excluded
    from auto-promote — the birth gate owns whether anything becomes a theme).

    Returns {today, sessions_used, flags (fresh only), skipped, errors}.
    """
    if conn is None:
        pool = await get_pool()
        async with pool.acquire() as acquired:
            return await run_ecosystem_reactivation_check(acquired)

    today = et_today()
    summary: dict[str, Any] = {
        "today": today.isoformat(), "sessions_used": 0,
        "flags": [], "skipped": [], "errors": [],
    }

    need = REACT_WINDOW_SESSIONS + REACT_BASELINE_SESSIONS
    try:
        sessions = await get_reactivation_sessions(conn, today, need)
        if len(sessions) < need:
            summary["skipped"].append(
                f"only {len(sessions)} sessions in the data (need {need}) — skip")
            return summary
        summary["sessions_used"] = len(sessions)
        window_days = sessions[-REACT_WINDOW_SESSIONS:]
        baseline_days = sessions[:-REACT_WINDOW_SESSIONS]
        s0 = window_days[0]

        alerts = await get_high_ep_ticker_days(conn, sessions[0], today)
        tickers = sorted({a["ticker"] for a in alerts})
        membership = await get_ticker_ecosystem_membership(conn, tickers, today)

        # Exemplar fallback from the taxonomy (fail-safe loader: a broken YAML
        # degrades to membership-only mapping, never raises).
        exemplars: dict[str, str] = {}
        display: dict[str, str] = {}
        try:
            from agents.market_intelligence.theme_ecosystems import get_ecosystems
            for eco in get_ecosystems():
                code = eco.get("e_code")
                if not code:
                    continue
                display[code] = eco.get("name") or ""
                for tk in (eco.get("exemplars") or []):
                    exemplars[str(tk).upper()] = code
        except Exception as e:
            logger.warning("ecosystem_reactivation: taxonomy load failed — "
                           "membership-only mapping: %s", e)

        def _map(tk: str) -> list[str]:
            ecos = membership.get(tk)
            if ecos:
                return ecos
            return [exemplars[tk]] if tk in exemplars else []

        window_set = set(window_days)
        win_by_eco: dict[str, set] = {}
        base_by_eco: dict[str, set] = {}
        win_dates_by_eco: dict[str, set] = {}
        for a in alerts:
            for ec in _map(a["ticker"]):
                if a["alert_date"] in window_set:
                    win_by_eco.setdefault(ec, set()).add(a["ticker"])
                    win_dates_by_eco.setdefault(ec, set()).add(a["alert_date"])
                else:
                    base_by_eco.setdefault(ec, set()).add(a["ticker"])

        board_rows = await get_mapped_theme_stages_before(
            conn, s0, lookback_days=_REACT_BOARD_LOOKBACK_DAYS)
        live_stages: dict[str, dict[str, str]] = {}
        for r in board_rows:
            live_stages.setdefault(r["e_code"], {})[r["name"]] = r["stage"]

        flags = _evaluate_ecosystem_reactivation(
            win_by_eco, base_by_eco, live_stages, win_dates_by_eco)
    except Exception as e:
        if _is_missing_db_object(e):
            summary["skipped"].append(f"missing table/column — skip: {e}")
            logger.warning("ecosystem_reactivation: missing DB object — skipped: %s", e)
        else:
            logger.warning("ecosystem_reactivation: detection failed: %s", e)
            summary["errors"].append({"stage": "detect", "error": str(e)})
        return summary

    # ── Dedupe (RECENCY-bounded, fails OPEN — a broken read costs a duplicate alert,
    #    never a missed one) ─────────────────────────────────────────────────────────
    try:
        already = await get_reactivation_alerted_ecosystems(conn, days=REACT_DEDUPE_DAYS)
    except Exception as e:
        logger.warning("ecosystem_reactivation: dedupe read failed (will re-announce): %s", e)
        already = set()
    fresh = [f for f in flags if f["e_code"] not in already]
    summary["flags"] = fresh

    if not fresh:
        await log_audit_event(
            "ecosystem_reactivation_clean",
            f"clean: {len(flags)} flag(s), {len(flags) - len(fresh)} deduped"
            + (f"; {len(summary['skipped'])} skipped" if summary["skipped"] else ""),
            detail=str(summary),
        )
        return summary

    # ── Audit + discovery seed per fresh firing ───────────────────────────────────
    for f in fresh:
        await log_audit_event(
            "ecosystem_reactivation",
            f"{f['e_code']}: reactivating — {f['n_window']} EP tickers in "
            f"{REACT_WINDOW_SESSIONS} sessions ({', '.join(f['tickers'])}), "
            f"baseline {f['n_baseline']}, "
            + ("all themes Fading" if f["fading_themes"] else "no live theme"),
            detail=str(f),
        )
        try:
            hist = f["fading_themes"]
            thesis = (
                f"Ecosystem reactivation signal ({today.isoformat()}): "
                f"{f['n_window']} HIGH EP alerts in {REACT_WINDOW_SESSIONS} sessions "
                f"({', '.join(f['tickers'])}) vs {f['n_baseline']} in the prior "
                f"{REACT_BASELINE_SESSIONS}; "
                + (f"dormant lineage at window start: {', '.join(hist)}."
                   if hist else "no live theme at window start.")
            )
            await persist_reactivation_seed(today, f["e_code"], f["tickers"], thesis)
        except Exception as e:
            # The seed is the secondary output — its failure must not cost the alert.
            logger.warning("ecosystem_reactivation: seed write failed for %s: %s",
                           f["e_code"], e)
            summary["errors"].append({"stage": "seed", "e_code": f["e_code"],
                                      "error": str(e)})

    # ── Alert (ONE grouped Telegram; dynamic text inside a code block) ────────────
    lines = ["🌱 ECOSYSTEM REACTIVATION", "", "```"]
    for f in fresh:
        lines.extend(_format_reactivation_flag(f, display.get(f["e_code"], "")))
    lines.append("```")
    lines.append("")
    lines.append("A dormant ecosystem is collecting fresh EP alerts — a discovery "
                 "candidate was seeded with the cohort. The birth gate decides "
                 "whether it becomes a theme; nothing is auto-promoted (#534).")
    try:
        from agents.market_intelligence.briefing import send_telegram_message
        await send_telegram_message("\n".join(lines))
    except Exception as e:
        logger.warning("ecosystem_reactivation: telegram send failed: %s", e)
        summary["errors"].append({"telegram": str(e)})

    return summary


# ── #506 NIGHTLY THEME-HIERARCHY HEALTH CHECK (2026-09-26) ────────────────────────────────────
#
# WHY. `parent_theme` sat at 1-of-94 live themes for 11 days after the #471 arm flipped and
# NOTHING could have told anyone — it is written by four internal engine files and read by ZERO
# operator surfaces. The operator noticed unprompted ("I recall only seeing one layer"); no gate,
# counter or digest did. Same shape as #274 (an arm live a full day while its own status line
# still read `pending`) — a mechanism with no surface and no counter cannot be known to be
# working.
#
# THE OVERLOAD SPLIT — #505 (same day, `b0bd97c9`) already shipped it: `theme_ecosystems.
# containment_parent` / `resolve_theme_parent` is now THE ONE reader of the overloaded
# `parent_theme` column (containment link on a live row; retirement/rename SUCCESSOR pointer on a
# Retired row — theme_engine.py's IDENTITY section). #506 reads through those functions, nothing
# else — never re-derives the split. `resolve_theme_parent` also gives ruling-(5)'s full
# vocabulary: every live theme is a **child** of a real theme, a **root** directly under its
# ecosystem, or a **catch_all** root under E-UNASSIGNED — so "every theme has a parent" is true by
# that ruling, and this check's real question is the MIX (how many child vs root vs catch_all),
# not a bare has-a-parent/doesn't.
#
# FOUR METRICS, operator's own words 2026-07-27, each re-derived from real history below (never a
# picked constant):
#   1. SHARE WITH A REAL (CONTAINMENT) PARENT — live themes (mirrors `get_active_themes`'s own
#      7-day/non-Retired definition) that are `resolve_theme_parent`'s "child" kind, as a share of
#      all. Measured 2026-09-26: 8.5% (10/118) — and EXPECTED to stay low until the operator flips
#      `theme_parent_pass` ON (THE LINE: CHANGE_PROCESS + sign-off on #505's dry run first), since
#      today's 10 links are a side-effect of one adjudication path (ADR-0025 Route A) that has
#      fired exactly TWICE in its lifetime, not #505's new pass. Paging on the LEVEL would page
#      every single night on a known, already-tracked condition, so this fires on a day-over-day
#      DROP in the non-child share instead (equivalently, a rise in "orphan" = root+catch_all),
#      against a noise floor derived FRESH EVERY RUN from the last ~60 distinct `theme_date`s' own
#      day-over-day moves (`_derive_orphan_growth_alert_pp`) — never hardcoded, so it keeps
#      re-calibrating through whatever the flip does to the population instead of needing a
#      follow-up edit. The flip can only RAISE the child share, never lower it, so the derived
#      floor is structurally silent on the fix landing.
#   2. LOST-PARENT-LINK — a theme that carried a real containment parent on an earlier day and
#      lost it on a LATER day without itself retiring — the operator's own "half-completed
#      nesting," and the documented #471 known gap (`_canonicalize_theme_names` colliding with
#      `_restore_sub_theme_links`) actually firing in prod. Two framings were tried and rejected
#      before this one, both measured 2026-09-26: (a) a PARENT-centric "parent with zero
#      children" — all 4 of today's candidates were single-child parents whose one child retired
#      NATURALLY months ago (an explicit Retired tombstone); ordinary attrition, not breakage. (b)
#      a bare "child lost its link" scan over 90 days found 16 events, but the biggest cluster (3
#      on one day) turned out to be the PARENT itself retiring/renaming that night — `_restore_
#      sub_theme_links` correctly clearing the dangling pointer, the engine working AS DESIGNED,
#      not the bug. **The fix**: only count a loss when the lost parent NAME is still a live theme
#      as of the loss date — a link can go missing because the child dropped it (the bug) or
#      because the parent stopped existing (not the bug), and only the DB can tell you which.
#      Fires when the trailing-7-day count of genuine losses exceeds every trailing-7-day count
#      observed over the last ~90 days (`_derive_lost_link_alert`) — derived fresh every run.
#   3. CATCH-ALL SIZE — `resolve_theme_parent`'s "catch_all" kind (E-UNASSIGNED or unmapped) as a
#      share of the live board. Measured 2026-09-26: 3/118 (2.5%) — healthy, per ruling (5) that
#      the ecosystem IS the default parent (a root theme sits under its ecosystem, never literally
#      nowhere). Operator: "when catch all grow too big, that's a red flag itself" — fires on
#      GROWTH.
#   4. ECOSYSTEM CONCENTRATION DRIFT — one `e_code`'s share of the live board swelling while
#      others empty, which usually means classifier drift, not a real market move. Measured
#      2026-09-26: 21 buckets, top = E-SAAS at 12/118 (10.2%). Two-sided (a share can drift up
#      OR the rest of the board can hollow out around it) unlike 1-3, which only ever page on
#      growth.
#   5. CHILDLESS NOMINATED PARENTS (added 2026-09-26, adversarial review) — the operator's OWN
#      2026-07-27 framing, "nominated parents with no children" (half-completed nesting), made
#      measurable: a PARENT_CHILD adjudicator verdict (Route A `theme_subtheme_routed`, Arm B
#      `theme_merge_parent_child`, or #505's own `theme_parent_pass_linked` — `db.
#      PARENT_NOMINATION_EVENT_TYPES`) named a parent in the last `_HIER_PARENT_NOMINATION_
#      LOOKBACK_DAYS` (30) days that STILL has no live child today. Distinct from metric 2
#      (lost-parent-link, which needs a link that EXISTED and was later dropped) — this one
#      catches a nomination that never stuck at all, e.g. a same-night canonicalization
#      collision. Self-baselined like 3-4 (an audit-log event scan, not a `mi_themes` snapshot
#      column, so no independent daily history to derive a floor from).
#
# METRICS 1-2 are derived LIVE, every run, straight off `mi_themes`' own history — never a picked
# constant — EXCLUDING history from before 2026-07-25 (the #471 persistence fix): the 1-of-94
# incident this whole check exists because of ran for 11 days on THAT bug, so a max-of-history
# floor built off it would calibrate against known-broken behaviour as if it were normal noise
# (adversarial review, 2026-09-26 — `_HIER_POST_471_FIX`). Today's own reading is never filtered,
# only the historical series the derivation replays. METRICS 3-5 CANNOT be derived off `mi_themes`
# history at all: `mi_theme_ecosystems` is CURRENT-STATE-ONLY (no date column) and the nomination
# metric is an audit-log EVENT scan, not a daily snapshot column — there is no independent history
# to compute a noise floor from for any of the three. So, exactly like `run_db_growth_check` above,
# they self-baseline against THIS CHECK'S OWN accruing `theme_hierarchy_health` audit rows and stay
# silent (recording only, never paging) until `_HIER_MIN_OWN_HISTORY` nights of self-collected
# history exist to derive a noise floor from — n=0 at ship. That is the honest state, not a
# placeholder; inventing a number with nothing to derive it from is exactly the ship-revert-restore
# oscillation CLAUDE.md warns against.
#
# Wired into `_post_nightly_audit_job` (17:30 ET) right after `run_ecosystem_reactivation_check`
# — same slot, same reason: after the 17:00 engine so tonight's board + ecosystem mappings exist.
# Skips (writes a "skipped" audit row, computes nothing) when the live board is thinner than
# `_HIER_MIN_LIVE_THEMES` — the 2026-07-28 zero-row crash night would otherwise compute garbage
# ratios off a near-empty table. An eco_map read failure DEGRADES (metrics 3-4 and the root-vs-
# catch-all split of metric 1 skip, `ecosystem_skipped_reason` recorded — see `run_theme_hierarchy_
# health_check`), it does NOT fail the run: metrics 1-2 don't need eco_map, and a naive continue
# on an empty map would misread as a false 100% catch-all and page on a pure read failure. Any
# OTHER internal failure (the window query, or an unexpected exception) is LOUD, not dark: an
# audit row (status=error) via `_hier_report_failure`, plus the same `notify_job_failure` every
# other loud check in this file calls directly — the scheduler's own wrapping try/except around
# this call is otherwise unreachable, since this function never raises. One line on the operator's
# evening briefing every night (`get_theme_hierarchy_evening_line`, read-only off tonight's own
# audit row, fails silent) closes the actual gap this check exists for: NO operator surface ever
# rendered this, at all, before.
#
# Tests: `tests/test_506_theme_hierarchy_health.py`.

_HIER_ACTIVE_WINDOW_DAYS = 7        # mirrors get_active_themes(stale_after_days=7)
_HIER_LOOKBACK_DAYS = 100           # comfortably covers every derivation window below
_HIER_MIN_LIVE_THEMES = 10          # thinner than this and every ratio is noise (07-28 crash night)
_HIER_MIN_ORPHAN_HISTORY_DATES = 20   # distinct theme_dates needed before trusting a derived floor
_HIER_MIN_LOSTLINK_HISTORY_DAYS = 20  # evaluated trailing-windows needed before trusting one
_HIER_ORPHAN_GROWTH_MARGIN_PP = 0.5   # added on top of the derived historical max day-over-day
                                       # move — a genuine new regime, not a repeat of the worst
                                       # night already on record
_HIER_MIN_OWN_HISTORY = 10          # nights of self-collected audit rows before catch-all /
                                     # concentration-drift will EVER page (bootstrap; see header)
_HIER_CONCENTRATION_MARGIN_PP = 0.5   # same margin idiom, applied to the self-collected series
# A catch-all page also needs this many MORE catch-all themes than the baseline night (his 10-14 paste:
# 2 → 4 themes, +1.8pp, all four genuinely outside the 19 ecosystems — the mapper looked and found no
# fit). On a ~110-theme board one theme is ~0.9pp, so the pp bar alone pages on two small births; a
# mapper outage leaves a whole night's births unassigned and still clears this easily.
_HIER_CATCH_ALL_MIN_NEW_THEMES = 3

# #471 fixed parent_theme PERSISTENCE 2026-07-25 (the "1-of-94 for 11 days" incident this whole
# check exists because of). Every night BEFORE that date reflects the KNOWN-BROKEN era, not
# ordinary noise — a max-of-history floor built off it would be calibrated against a bug, not a
# healthy system (adversarial review finding, 2026-09-26). The orphan-growth and lost-link
# derivations below both exclude history before this date; today's OWN reading (n_live,
# n_parented, this run's lost_link_7d) is never filtered — only the HISTORICAL series feeding
# `_derive_orphan_growth_alert_pp` / `_derive_lost_link_alert` is.
_HIER_POST_471_FIX = date(2026, 7, 25)

# #506 operator metric (2026-07-27, his own words): "nominated parents with no children" — a
# PARENT_CHILD adjudicator verdict named a parent, but it has no live child today. 30 days
# mirrors the merge-cooldown-adjacent cadence these adjudications run at (#505's own pass caps
# at 6/night); a shorter window would mostly measure "hasn't been re-asked yet", not a genuine
# break. Self-baselined like catch-all/concentration (mi_audit_log's OWN history, not mi_themes'
# — a nomination is an event, not a daily snapshot column).
_HIER_PARENT_NOMINATION_LOOKBACK_DAYS = 30
_HIER_CHILDLESS_MARGIN_N = 1   # count metric — a whole extra nominee, not a fractional margin


def _hier_active_snapshot(rows: list[dict], asof: "date",
                          window_days: int = _HIER_ACTIVE_WINDOW_DAYS) -> dict[str, dict]:
    """Pure: mirrors `get_active_themes(stale_after_days=window_days)` over an in-memory row
    list — the latest row per name in [asof-window_days, asof], keeping only names whose latest
    row is non-Retired (the RETIRED-GAP fix `get_active_themes` itself documents: filter AFTER
    picking latest-per-name, never before)."""
    lo = asof - timedelta(days=window_days)
    latest: dict[str, dict] = {}
    for r in rows:
        d = r["theme_date"]
        if d < lo or d > asof:
            continue
        cur = latest.get(r["name"])
        if cur is None or d > cur["theme_date"]:
            latest[r["name"]] = r
    return {n: r for n, r in latest.items() if r["stage"] != "Retired"}


def _hier_orphan_point(snapshot: dict[str, dict]) -> dict[str, Any]:
    """Pure: one day's (n_live, n_parented, orphan_pct) off an already-built active snapshot.
    `n_parented` = `resolve_theme_parent`'s "child" kind — a real containment parent, via
    `containment_parent` (#505's own reader of the overloaded column; #506 never re-derives the
    split). `_hier_active_snapshot` has already dropped every Retired row, so this is belt-and-
    suspenders, not the fix itself."""
    n_live = len(snapshot)
    n_parented = sum(1 for r in snapshot.values() if containment_parent(r))
    orphan_pct = (100.0 * (n_live - n_parented) / n_live) if n_live else None
    return {"n_live": n_live, "n_parented": n_parented, "orphan_pct": orphan_pct}


def _hier_orphan_series(rows: list[dict], asof: "date", lookback_days: int = _HIER_LOOKBACK_DAYS,
                        window_days: int = _HIER_ACTIVE_WINDOW_DAYS) -> list[dict]:
    """Pure: one orphan point per distinct theme_date in the last `lookback_days`, STRICTLY
    BEFORE `asof` (oldest-first) — each computed against that date's OWN active window, the same
    recomputation `run_theme_hierarchy_health_check` does for `asof` itself, just replayed
    backward over history so the growth-alert margin below is derived off real day-to-day noise,
    not guessed. `asof` itself is deliberately EXCLUDED: it is tonight's own reading, and the
    whole point of the alert is to judge it against a floor derived from nights BEFORE it — an
    early version included it and the derivation self-contaminated (a real spike raised its own
    ceiling high enough to hide itself; caught by this file's own test suite). `rows` may carry a
    few extra days BEFORE the lookback floor (the caller pads the DB fetch by `window_days`) so
    the earliest reported date still gets a full, un-truncated active window."""
    min_d = asof - timedelta(days=lookback_days)
    dates = sorted({r["theme_date"] for r in rows if min_d <= r["theme_date"] < asof})
    out = []
    for d in dates:
        snap = _hier_active_snapshot(rows, d, window_days)
        if not snap:
            continue
        pt = _hier_orphan_point(snap)
        pt["theme_date"] = d
        out.append(pt)
    return out


def _derive_orphan_growth_alert_pp(series: list[dict]) -> float | None:
    """Pure: the day-over-day orphan_pct INCREASE that would not have happened on any ordinary
    night in the observed series — max historical daily increase + a small margin. None (never
    page) when there isn't enough history to trust a floor yet."""
    if len(series) < _HIER_MIN_ORPHAN_HISTORY_DATES:
        return None
    diffs = [series[i]["orphan_pct"] - series[i - 1]["orphan_pct"]
             for i in range(1, len(series))]
    if not diffs:
        return None
    return max(0.0, max(diffs)) + _HIER_ORPHAN_GROWTH_MARGIN_PP


def _hier_lost_parent_link_events(rows: list[dict]) -> list[dict]:
    """Pure: for every theme name, walk its rows in recorded order (whatever days it actually
    has — NOT filled to every calendar day) and flag a transition from (a real containment
    parent) to (none) while the theme itself stayed alive (never a retirement) AND the lost
    parent NAME was still a live theme as of the loss date. That last clause is the whole check:
    measured 2026-09-26, a bare (parent -> no parent, child alive) scan found 16 events over 90
    days, but the biggest cluster (3 in one day) was the PARENT retiring/renaming that same
    night — `_restore_sub_theme_links` correctly clearing the now-dangling pointer, the engine
    working AS DESIGNED, not the "half-completed nesting" bug this metric exists to catch. A link
    can go missing because the CHILD dropped it (the bug) or because the PARENT stopped existing
    (not the bug) — only checking whether the parent is still on the board tells you which.
    Returns one event per genuine transition, dated at the LATER row's theme_date, carrying the
    parent name that was lost."""
    by_name: dict[str, list[dict]] = {}
    for r in rows:
        by_name.setdefault(r["name"], []).append(r)
    events = []
    for name, group in by_name.items():
        group.sort(key=lambda r: r["theme_date"])
        for prev, cur in zip(group, group[1:]):
            prev_parent = containment_parent(prev)
            if not prev_parent or cur["stage"] == "Retired" or containment_parent(cur):
                continue
            still_live = prev_parent in _hier_active_snapshot(rows, cur["theme_date"])
            if still_live:
                events.append({"name": name, "theme_date": cur["theme_date"],
                              "lost_parent": prev_parent})
    return events


def _hier_trailing_counts(event_dates: list["date"], asof: "date", lookback_days: int,
                          window_days: int = _HIER_ACTIVE_WINDOW_DAYS) -> list[int]:
    """Pure: for every day from (asof - lookback_days) to asof-1 — STRICTLY BEFORE `asof`, tonight's
    own reading, deliberately excluded for the same self-contamination reason `_hier_orphan_series`
    documents — the count of events landing in that day's OWN trailing [d-window_days, d] window.
    A rolling count series, replayed backward exactly the way `run_theme_hierarchy_health_check`
    evaluates `asof` itself, so the alert floor below is derived off real historical clustering,
    never guessed and never including the very reading it is meant to judge."""
    out = []
    d = asof - timedelta(days=lookback_days)
    while d < asof:
        lo = d - timedelta(days=window_days)
        out.append(sum(1 for e in event_dates if lo <= e <= d))
        d += timedelta(days=1)
    return out


def _derive_lost_link_alert(historical_counts: list[int]) -> int | None:
    """Pure: the trailing-window lost-link count that would not have happened on any ordinary
    week in the observed series — the historical max. None (never page) when there isn't enough
    history to trust a floor yet."""
    if len(historical_counts) < _HIER_MIN_LOSTLINK_HISTORY_DAYS:
        return None
    return max(historical_counts)


def _hier_ecosystem_breakdown(snapshot: dict[str, dict],
                              eco_map: dict[str, str]) -> dict[str, Any]:
    """Pure: catch-all size + the top ecosystem's share of the live board. `E_UNASSIGNED` and a
    name with no mapping row at all are the SAME bucket — both mean nothing owns it (#505 ruling:
    ecosystem is the default parent; nothing floats). ⚠ SSoT note: `catch_all_n` counts every
    live theme mapped to `E_UNASSIGNED`, INCLUDING a theme that is already a CHILD of a real
    parent (`resolve_theme_parent`'s "child" kind) — this function only reads `eco_map`, it does
    not consult containment at all. `_hier_parent_kind_counts` (below) is the one that applies
    ruling (5)'s child/root/catch_all split; the two are related but count different things and
    are reported separately in the metrics dict on purpose."""
    n_live = len(snapshot)
    counts: dict[str, int] = {}
    for name in snapshot:
        code = eco_map.get(name, E_UNASSIGNED)
        counts[code] = counts.get(code, 0) + 1
    catch_all_n = counts.get(E_UNASSIGNED, 0)
    top_code, top_n = (max(counts.items(), key=lambda kv: kv[1]) if counts else (None, 0))
    return {
        "n_buckets": len(counts), "catch_all_n": catch_all_n,
        "catch_all_pct": (100.0 * catch_all_n / n_live) if n_live else None,
        "top_e_code": top_code, "top_n": top_n,
        "top_pct": (100.0 * top_n / n_live) if n_live else None,
    }


def _hier_parent_kind_counts(snapshot: dict[str, dict], eco_map: dict[str, str]) -> dict[str, int]:
    """Pure: ruling-(5) vocabulary — how many live themes are `resolve_theme_parent`'s child /
    root / catch_all kind. Plain-words framing for the evening line and Telegram (#506): a board
    reading "91% orphan" contradicts the SSoT's own "117 of 117 have a parent" (ruling 5 says a
    root under its ecosystem IS a parent) — "N nested under a real theme, M root under their
    ecosystem, K in the catch-all" is the same numbers, honestly worded."""
    counts = {PARENT_KIND_CHILD: 0, PARENT_KIND_ROOT: 0, PARENT_KIND_CATCH_ALL: 0}
    for name, r in snapshot.items():
        kind, _ = resolve_theme_parent(r, eco_map)
        counts[kind] = counts.get(kind, 0) + 1
    return counts


# One regex parses the nominated PARENT name out of all three `PARENT_NOMINATION_EVENT_TYPES`
# summaries on purpose — one shared vocabulary ("... → child of 'X'" / "... → sub-theme of 'X'"),
# one parser, one place a 4th event type's phrasing gets taught to this check. ⚠ KNOWN LIMITATION
# (documented, not fixed — rare in practice): a theme name containing an apostrophe truncates at
# the first `'`, so it silently fails to match `snapshot` and is dropped rather than mis-flagged
# (fails toward under- not over-counting).
_HIER_NOMINATED_PARENT_RE = re.compile(r"(?:child of|sub-theme of) '([^']*)'")


def _hier_extract_nominated_parent(summary: str) -> "str | None":
    """Pure: the PARENT name a PARENT_CHILD adjudicator verdict named, parsed off its own audit
    `summary` text. Returns None on no match (an unparseable/foreign summary is dropped, not
    counted as a false nominee)."""
    m = _HIER_NOMINATED_PARENT_RE.search(summary or "")
    return m.group(1) if m else None


def _hier_childless_nominated_parents(nomination_summaries: list[str],
                                      snapshot: dict[str, dict]) -> list[str]:
    """Pure: operator 2026-07-27's OWN framing, made measurable — "nominated parents with no
    children" (half-completed nesting), as distinct from #506's shipped lost-parent-link metric
    (a link that EXISTED and was later dropped). Every PARENT name a PARENT_CHILD verdict named
    in the lookback window that is (a) still a LIVE theme tonight — a nominee that later retired
    is attrition, the exact false positive this file's own lost-link derivation already rejected
    for the same reason — and (b) has NO live theme currently pointing at it as a containment
    parent. Returns sorted nominee names (empty = healthy)."""
    nominated = {p for p in (_hier_extract_nominated_parent(s) for s in nomination_summaries) if p}
    has_child = {containment_parent(r) for r in snapshot.values() if containment_parent(r)}
    return sorted(p for p in nominated if p in snapshot and p not in has_child)


def _evaluate_theme_hierarchy(
    today: dict[str, Any], baseline: dict[str, Any] | None, own_history: list[dict],
) -> list[dict]:
    """Pure decision over pre-aggregated dicts (the file's idiom — testable mock-free).
    `today` = {orphan_pct, orphan_growth_alert_pp, hist_window_days, lost_link_7d,
    lost_link_alert, catch_all_n, catch_all_pct, top_e_code, top_pct,
    childless_nominated_parents_n}. `baseline` = yesterday's own detail dict, or None (no
    usable baseline yet). `own_history` = prior self-collected (catch_all_pct, top_pct,
    childless_nominated_parents_n) points, oldest-first, for the metrics with no
    independent history to derive from. Returns a list of flag dicts (empty = healthy).
    Every flag carries the `window_days`/`n` its own derived floor was built from — so
    the rendered text (`_format_hierarchy_flag`) can never drift out of sync with the
    actual derivation (a real defect this file's own header once had: a hardcoded "two
    months" / "three months" describing the SAME lookback constant)."""
    flags: list[dict] = []
    hist_window_days = today.get("hist_window_days")

    if (today.get("orphan_growth_alert_pp") is not None and baseline is not None
            and baseline.get("orphan_pct") is not None):
        delta = today["orphan_pct"] - baseline["orphan_pct"]
        if delta > today["orphan_growth_alert_pp"]:
            flags.append({"kind": "orphan_growth", "delta_pp": round(delta, 1),
                         "orphan_pct": today["orphan_pct"],
                         "alert_pp": round(today["orphan_growth_alert_pp"], 1),
                         "window_days": hist_window_days})

    if (today.get("lost_link_alert") is not None
            and today["lost_link_7d"] > today["lost_link_alert"]):
        flags.append({"kind": "lost_link", "n": today["lost_link_7d"],
                     "alert_n": today["lost_link_alert"], "window_days": hist_window_days})

    # ⚠ Every baseline read below requires the SPECIFIC field to be present, never a bare
    # `baseline is not None` + `... or 0` substitution (adversarial-review fix, 2026-09-26): a
    # `theme_hierarchy_health` row written by the thin-board skip OR (post-#506-fix) the loud
    # failure path (`_hier_report_failure`) carries `metrics={}` — a real dict, not None, so
    # `baseline is not None` alone is true but every field is missing. Substituting 0.0/0 for a
    # missing baseline value manufactures a false day-over-day SPIKE off a read/skip failure —
    # exactly the class of false positive metrics 3-5's own `eco_map` degrade (above) exists to
    # prevent, just one night later. The orphan_growth branch above already required
    # `baseline.get("orphan_pct") is not None`; the three self-baselined checks below now match it.
    if len(own_history) >= _HIER_MIN_OWN_HISTORY:
        cat_diffs = [own_history[i]["catch_all_pct"] - own_history[i - 1]["catch_all_pct"]
                    for i in range(1, len(own_history))
                    if own_history[i].get("catch_all_pct") is not None
                    and own_history[i - 1].get("catch_all_pct") is not None]
        if (cat_diffs and today.get("catch_all_pct") is not None and baseline is not None
                and baseline.get("catch_all_pct") is not None):
            cat_alert = max(0.0, max(cat_diffs)) + _HIER_CONCENTRATION_MARGIN_PP
            cat_delta = today["catch_all_pct"] - baseline["catch_all_pct"]
            # Count floor only when both nights carry the count (older rows may not): never a
            # 0-substitution, the 09-26 rule above.
            cat_new = (today["catch_all_n"] - baseline["catch_all_n"]
                       if today.get("catch_all_n") is not None
                       and baseline.get("catch_all_n") is not None else None)
            if cat_delta > cat_alert and (cat_new is None or cat_new >= _HIER_CATCH_ALL_MIN_NEW_THEMES):
                flags.append({"kind": "catch_all_growth", "delta_pp": round(cat_delta, 1),
                             "catch_all_pct": round(today["catch_all_pct"], 1),
                             "alert_pp": round(cat_alert, 1), "n": len(own_history)})

        top_diffs = [abs(own_history[i]["top_pct"] - own_history[i - 1]["top_pct"])
                    for i in range(1, len(own_history))
                    if own_history[i].get("top_pct") is not None
                    and own_history[i - 1].get("top_pct") is not None]
        if (top_diffs and today.get("top_pct") is not None and baseline is not None
                and baseline.get("top_pct") is not None):
            drift_alert = max(0.0, max(top_diffs)) + _HIER_CONCENTRATION_MARGIN_PP
            top_delta = abs(today["top_pct"] - baseline["top_pct"])
            if top_delta > drift_alert:
                flags.append({"kind": "concentration_drift", "e_code": today.get("top_e_code"),
                             "delta_pp": round(top_delta, 1), "top_pct": round(today["top_pct"], 1),
                             "alert_pp": round(drift_alert, 1), "n": len(own_history)})

        childless_diffs = [
            own_history[i]["childless_nominated_parents_n"]
            - own_history[i - 1]["childless_nominated_parents_n"]
            for i in range(1, len(own_history))
            if own_history[i].get("childless_nominated_parents_n") is not None
            and own_history[i - 1].get("childless_nominated_parents_n") is not None
        ]
        if (childless_diffs and today.get("childless_nominated_parents_n") is not None
                and baseline is not None
                and baseline.get("childless_nominated_parents_n") is not None):
            childless_alert = max(0, max(childless_diffs)) + _HIER_CHILDLESS_MARGIN_N
            childless_delta = (today["childless_nominated_parents_n"]
                              - baseline["childless_nominated_parents_n"])
            if childless_delta > childless_alert:
                flags.append({
                    "kind": "childless_nominated_parent_growth",
                    "n": today["childless_nominated_parents_n"],
                    "delta": childless_delta, "alert": childless_alert,
                    "names": today.get("childless_nominated_parents") or [],
                })

    return flags


def _format_hierarchy_flag(f: dict[str, Any]) -> str:
    """Plain-words operator lines — no lingo, every number carries its meaning. Window/count
    text is always rendered FROM the flag's own `window_days`/`n` field, never a separate
    hardcoded phrase, so it cannot drift out of sync with what was actually derived."""
    if f["kind"] == "orphan_growth":
        return (f"Share of themes with NO real parent link rose {f['delta_pp']}pp to "
                f"{f['orphan_pct']:.1f}% (bigger than any overnight move in the last "
                f"{f['window_days']} days, {f['alert_pp']}pp) — a regression, never the "
                f"future parent-pass flip, which can only LOWER this number")
    if f["kind"] == "lost_link":
        return (f"{f['n']} themes lost their parent link this week without retiring "
                f"(worse than any week in the last {f['window_days']} days, {f['alert_n']})")
    if f["kind"] == "catch_all_growth":
        return (f"The no-ecosystem catch-all grew {f['delta_pp']}pp to "
                f"{f['catch_all_pct']}% of all live themes (self-baselined off the last "
                f"{f['n']} nights this check has run)")
    if f["kind"] == "concentration_drift":
        name = _hier_ecosystem_name(f.get("e_code"))
        return (f"{name} swung {f['delta_pp']}pp to {f['top_pct']}% of the live board — "
                f"check for classifier drift, not a real market move (self-baselined off "
                f"the last {f['n']} nights this check has run)")
    if f["kind"] == "childless_nominated_parent_growth":
        names = ", ".join(f"'{n}'" for n in f.get("names", [])[:5]) or "none named"
        return (f"{f['n']} theme(s) an adjudicator named as a parent in the last "
                f"{_HIER_PARENT_NOMINATION_LOOKBACK_DAYS} days still have no live child "
                f"({names}) — half-completed nesting, the operator's own 2026-07-27 framing")
    return str(f)


def _hier_ecosystem_name(e_code: "str | None") -> str:
    """The human-readable name for an ecosystem code (`theme_ecosystems.yaml`'s own
    `name:` field, YAML ∪ dynamic) — never the bare code in operator-facing text.
    Falls back to the code itself if it isn't in the taxonomy (a stale/removed code)."""
    if not e_code:
        return "no ecosystem"
    entry = get_ecosystem_map().get(e_code)
    return (entry or {}).get("name") or e_code


def _hier_format_summary(metrics: dict[str, Any], flags: list[dict]) -> str:
    """Plain-words CONTENT half of the evening line and audit summary (operator 2026-07-27's
    own vocabulary — nested / root / catch-all, never "orphan"; example shape he gave: "10 of
    118 themes sit under a parent theme, 108 under their sector group, none unassigned; no
    links lost this week; largest group is enterprise software at 10%."). `get_theme_hierarchy_
    evening_line` prepends "🌳 Theme hierarchy: " — this function must never repeat that label
    or a date (the evening brief it's appended to already carries today's date; a second one
    here is the redundant-date drift an adversarial review found). No shorthand, no internal
    codes (ecosystem codes are mapped to their human name via `_hier_ecosystem_name`), and on a
    flagged night every flag is named in words, not just counted."""
    n_live = metrics["n_live"]
    n_child = metrics["n_child"]
    n_root, n_catch = metrics["n_root"], metrics["n_catch_all_kind"]
    if n_root is None or n_catch is None:
        hierarchy_clause = (
            f"{n_child} of {n_live} themes sit under a parent theme "
            f"(sector-group breakdown unavailable tonight: "
            f"{metrics.get('ecosystem_skipped_reason') or 'see errors'})")
    else:
        catch_word = "none unassigned" if n_catch == 0 else f"{n_catch} unassigned"
        hierarchy_clause = (f"{n_child} of {n_live} themes sit under a parent theme, "
                           f"{n_root} under their sector group, {catch_word}")

    lost = metrics["lost_link_7d"]
    lost_clause = "no links lost this week" if lost == 0 else f"{lost} link(s) lost this week"

    top_pct = metrics.get("top_pct")
    if metrics.get("top_e_code") and top_pct is not None:
        group_clause = (f"largest group is {_hier_ecosystem_name(metrics['top_e_code'])} "
                        f"at {top_pct:.0f}%")
    else:
        group_clause = "largest-group share unavailable tonight"

    parts = [hierarchy_clause, lost_clause, group_clause]

    n_childless = metrics.get("childless_nominated_parents_n") or 0
    if n_childless:
        parts.append(f"{n_childless} adjudicator-nominated parent(s) still lack a child")

    if flags:
        parts.append("FLAGGED: " + "; ".join(_format_hierarchy_flag(f) for f in flags))

    return "; ".join(parts)


async def _hier_report_failure(conn, out: dict[str, Any], reason: str) -> None:
    """Shared 'this run failed, be LOUD about it' path (adversarial-review fix, 2026-09-26):
    a failed window query used to return early with NO audit row and NO alert — the
    scheduler's own `except Exception: notify_job_failure(...)` around this call is
    unreachable when this function itself never raises, so the failure was silent both
    ways. Writes a status=error audit row AND calls the SAME job-failure notifier every
    other loud health check in this file uses (`check_recorder_failure_rate` above is the
    established idiom: a health guard calls its own notifier rather than relying on
    propagation). Both steps are individually best-effort — a failure IN the failure
    handler must never raise either."""
    out["status"] = "error"
    try:
        await log_audit_event("theme_hierarchy_health", f"error: {reason}",
                              json.dumps(out, default=str), conn=conn)
    except Exception as audit_err:
        logger.warning("theme_hierarchy_health: failure audit write failed: %s", audit_err)
    try:
        from core.notifications import notify_job_failure
        await notify_job_failure("theme_hierarchy_health_check", reason)
    except Exception as notify_err:
        logger.warning("theme_hierarchy_health: failure notify failed: %s", notify_err)


async def run_theme_hierarchy_health_check(conn=None) -> dict[str, Any]:
    """Nightly #506 theme-hierarchy health check — see the section header above for the four
    metrics, why each threshold is derived rather than picked, and the overload split. Returns
    {today (date str), skipped (str|None), metrics (dict), flags (list), errors (list)}.
    Never raises — a health guard that dies silently is the failure it exists to prevent (an
    UNEXPECTED internal failure is caught, audited LOUD via `_hier_report_failure`, and still
    returns normally — see that function's docstring for why a silent early-return was itself
    the defect here)."""
    if conn is None:
        pool = await get_pool()
        async with pool.acquire() as acquired:
            return await run_theme_hierarchy_health_check(acquired)

    today_d = et_today()
    out: dict[str, Any] = {"today": today_d.isoformat(), "skipped": None,
                           "metrics": {}, "flags": [], "errors": []}
    try:
        # Padded by the active-window width: _hier_orphan_series reports dates only back to
        # `_HIER_LOOKBACK_DAYS`, but the OLDEST of those still needs a full, un-truncated
        # [d-7, d] window behind it to avoid an artificially-thin active snapshot at the edge.
        rows = await get_theme_hierarchy_window(
            conn, today_d, _HIER_LOOKBACK_DAYS + _HIER_ACTIVE_WINDOW_DAYS)
    except Exception as e:
        logger.error("theme_hierarchy_health: window query failed: %s", e, exc_info=True)
        out["errors"].append(f"window query: {e}")
        await _hier_report_failure(conn, out, f"window query failed: {e}")
        return out

    snapshot = _hier_active_snapshot(rows, today_d)
    if len(snapshot) < _HIER_MIN_LIVE_THEMES:
        out["skipped"] = f"only {len(snapshot)} live themes (need {_HIER_MIN_LIVE_THEMES})"
        await log_audit_event("theme_hierarchy_health", f"skipped: {out['skipped']}",
                              json.dumps(out, default=str), conn=conn)
        return out

    # eco_map failure is a GRACEFUL DEGRADE, not a run failure: metrics 1-2 (orphan rate,
    # lost-parent-link) don't need it at all (`containment_parent` reads no ecosystem data).
    # Only metrics 3-4 (catch-all size, concentration drift) and the root-vs-catch-all split
    # of metric 1's own kind-count need eco_map — HIGH severity if this degrade is skipped:
    # an empty `{}` map makes EVERY live theme resolve to E_UNASSIGNED (`resolve_theme_parent`'s
    # own fallback), so a naive continue would report a false 100% catch-all / 100% concentration
    # and PAGE on a pure read failure. `eco_map_ok` gates those metrics OFF instead.
    eco_map_ok = True
    try:
        eco_map = await get_theme_ecosystem_map(conn, list(snapshot.keys()))
    except Exception as e:
        logger.warning("theme_hierarchy_health: ecosystem map failed (catch-all/concentration/"
                       "root-vs-catch-all skipped tonight): %s", e)
        out["errors"].append(f"ecosystem map: {e}")
        eco_map = {}
        eco_map_ok = False

    try:
        orphan_pt = _hier_orphan_point(snapshot)

        # #471 fixed parent_theme persistence 2026-07-25 — history from BEFORE that date is the
        # known-broken era, not ordinary noise, and must not calibrate a max-of-history floor
        # (adversarial review, 2026-09-26). Excluded from the two HISTORICAL series below only;
        # today's own reading (`orphan_pt`, `lost_events`/`lost_link_7d` in the CURRENT 7-day
        # window) is computed off the FULL `rows` — always after the fix in any real run anyway.
        hist_rows = [r for r in rows if r["theme_date"] >= _HIER_POST_471_FIX]
        hist_window_days = max(0, min(_HIER_LOOKBACK_DAYS, (today_d - _HIER_POST_471_FIX).days))

        orphan_series = _hier_orphan_series(hist_rows, today_d)
        orphan_growth_alert_pp = _derive_orphan_growth_alert_pp(orphan_series)

        lost_events = _hier_lost_parent_link_events(rows)
        lo7 = today_d - timedelta(days=_HIER_ACTIVE_WINDOW_DAYS)
        lost_link_7d = sum(1 for e in lost_events if lo7 <= e["theme_date"] <= today_d)
        hist_lost_events = _hier_lost_parent_link_events(hist_rows)
        hist_counts = _hier_trailing_counts([e["theme_date"] for e in hist_lost_events],
                                            today_d, _HIER_LOOKBACK_DAYS)
        lost_link_alert = _derive_lost_link_alert(hist_counts)

        if eco_map_ok:
            eco = _hier_ecosystem_breakdown(snapshot, eco_map)
            kinds = _hier_parent_kind_counts(snapshot, eco_map)
            ecosystem_skipped_reason = None
        else:
            eco = {"n_buckets": None, "catch_all_n": None, "catch_all_pct": None,
                   "top_e_code": None, "top_n": None, "top_pct": None}
            # n_child is independent of eco_map (pure containment check) — keep it real.
            # n_root / n_catch_all_kind DO need eco_map to tell root from catch-all; reporting
            # them off an empty map would silently read as "everyone is catch-all" — the exact
            # false positive this whole degrade exists to prevent, so they're skipped (None).
            kinds = {PARENT_KIND_CHILD: orphan_pt["n_parented"],
                    PARENT_KIND_ROOT: None, PARENT_KIND_CATCH_ALL: None}
            ecosystem_skipped_reason = ("ecosystem map unavailable — catch-all / concentration "
                                        "/ root-vs-catch-all skipped tonight")

        # #506 item 4 (operator 2026-07-27, his own framing): "nominated parents with no
        # children" — measurable today via the 3 PARENT_CHILD-linking adjudicator audit events.
        # Fails open toward report-only (an unreadable nomination history costs one quiet night
        # on this ONE metric, never the whole check).
        try:
            since = today_d - timedelta(days=_HIER_PARENT_NOMINATION_LOOKBACK_DAYS)
            nomination_summaries = await get_theme_parent_nominations(conn, since)
            childless_nominated = _hier_childless_nominated_parents(nomination_summaries, snapshot)
        except Exception as e:
            logger.warning("theme_hierarchy_health: parent-nomination read failed (report-only "
                           "tonight): %s", e)
            out["errors"].append(f"parent nominations: {e}")
            childless_nominated = []

        metrics = {
            "n_live": orphan_pt["n_live"], "n_parented": orphan_pt["n_parented"],
            "orphan_pct": orphan_pt["orphan_pct"], "orphan_growth_alert_pp": orphan_growth_alert_pp,
            "hist_window_days": hist_window_days, "orphan_series_n": len(orphan_series),
            "lost_link_7d": lost_link_7d, "lost_link_alert": lost_link_alert,
            "lost_link_hist_n": len(hist_counts),
            "lost_link_names": [e["name"] for e in lost_events
                               if lo7 <= e["theme_date"] <= today_d][:10],
            "n_child": kinds[PARENT_KIND_CHILD], "n_root": kinds[PARENT_KIND_ROOT],
            "n_catch_all_kind": kinds[PARENT_KIND_CATCH_ALL],
            "ecosystem_skipped_reason": ecosystem_skipped_reason,
            "childless_nominated_parents_n": len(childless_nominated),
            "childless_nominated_parents": childless_nominated[:10],
            **eco,
        }
        out["metrics"] = metrics

        # ── Baselines: yesterday's own row (day-over-day) + own history (bootstrap for 3-4) ──
        baseline = None
        own_history: list[dict] = []
        try:
            baseline = await get_theme_hierarchy_baseline(conn)
            own_history = await get_theme_hierarchy_own_history(conn)
        except Exception as e:
            logger.warning("theme_hierarchy_health: baseline read failed (measuring only "
                           "tonight): %s", e)
            out["errors"].append(f"baseline read: {e}")

        out["flags"] = _evaluate_theme_hierarchy(metrics, baseline, own_history)

        # Record tonight's measurement — this row IS tomorrow's baseline AND the self-collected
        # history metrics 3-4 bootstrap off — must be written every run, flagged or not.
        await log_audit_event(
            "theme_hierarchy_health",
            _hier_format_summary(metrics, out["flags"]),
            json.dumps(out, default=str),
            conn=conn,
        )
    except Exception as e:
        logger.error("theme_hierarchy_health: internal failure: %s", e, exc_info=True)
        out["errors"].append(f"internal: {e}")
        await _hier_report_failure(conn, out, str(e))
        return out

    if not out["flags"]:
        return out
    # A flag rides the 18:00 ET brief (docs/design/alert_noise_2027-01-01.md row 2); it is its own
    # message only when no brief will carry it. Stored in full: the audit row's summary, which the
    # nightly line is read from, is cut at 500 characters and two flags do not fit.
    from agents.market_intelligence import evening_lines
    lines = [evening_lines.HIERARCHY_FLAG_TITLE, "```"]
    for f in out["flags"]:
        lines.append(_format_hierarchy_flag(f))
    lines.append("```")
    try:
        await evening_lines.hand_over("\n".join(lines))
    except Exception as e:
        logger.warning("theme_hierarchy_health: telegram send failed: %s", e)
        out["errors"].append(f"telegram: {e}")
    return out


async def get_theme_hierarchy_evening_line() -> str | None:
    """One plain-words line for the evening briefing (#506 DoD: an operator surface must render
    this, every night, not just on a breach — the actual gap the 1-of-94 incident exposed).
    Reads TONIGHT's own audit row (written by `_post_nightly_audit_job` at 17:30 ET, before the
    18:00 ET evening briefing) — never re-computes. Returns None (silent) if the check hasn't
    run tonight, was skipped, or anything fails; a missing line must never break the brief."""
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            summary = await get_theme_hierarchy_evening_summary(conn)
        if summary is None:
            return None
        return f"🌳 Theme hierarchy: {summary}"
    except Exception as e:
        logger.warning("theme_hierarchy_health: evening line unavailable: %s", e)
        return None


# ── DEAD-COLUMN SWEEP (#543, 2026-08-08) ──────────────────────────────────────────────────
#
# Operator, after finding `crypto_btc_dominance.slope_30d` NULL in all 97 rows: *"we need
# better dq checks for our tables and data, null checks at the very least, anomaly detection,
# row counts, etc."*
#
# Most of that already exists — `run_null_rate_sweep` (a populated column going null),
# `run_job_liveness_sweep` (a job producing no rows), the #340 row-count drift sweep, and the
# L1/L2/L3 anomaly system. `slope_30d` slipped through TWO specific holes:
#
#   1. `_evaluate_column` SKIPS always-null columns BY DESIGN — its docstring says so:
#      "always-null → None (never met the populated bar)". That is correct for its job (catching
#      a column that BROKE) and it is precisely why it cannot see one that was never wired.
#   2. `_NULL_SWEEP_TABLES` lists 5 tables. `crypto_btc_dominance` is not one of them, so
#      nothing was looking anyway.
#
# THIS SWEEP IS THE COMPLEMENT, not a replacement: a numeric column that is 100% NULL across
# its ENTIRE history, on a table with real rows, is either dead or never wired. That is binary,
# not a rate — which is what makes it cheap to check. It is NOT immune to a false alarm: this
# runs at 17:30 ET inside the post-nightly audit, and a column's writer can run minutes AFTER it
# on the same evening (2026-10-05: `mi_anticipation_consolidation.orderliness` was added Saturday,
# its only writer runs 17:35 Mon-Fri; the sweep paged at 17:30:04 and the writer filled 106/106
# rows at 17:35). Measured on prod history: 32 of the 40 pages ever sent were that race.
#
# ⚠ TWO-STEP RULE. First sighting of an all-NULL column writes a QUIET `dead_column_suspect` audit
# row (no Telegram). A later sweep announces it only if the column is STILL all-NULL AND the table
# has been written since that first sighting (`_dead_col_written_since`). A column that gets any
# value in between never alerts. It keeps re-checking every night — "no new rows" is never a
# final state, just a reason to wait one more night.
#
# ⚠ REPORTED ONCE PER COLUMN, EVER. This is a BUILD defect, not a daily condition: a column
# unwired today is unwired tomorrow, and re-announcing it every night is how a guard becomes
# noise and gets muted. The audit log IS the dedupe state (same pattern as `cost_new_lane`).
# `dead_column_suspect` and `dead_column_detected` are DISTINCT event types on purpose: the
# `already` set reads only the latter, so a suspect row can never be mistaken for an announcement.
_DEAD_COL_MIN_ROWS = 30          # below this the table is too young to judge
# EVENT-GATED columns (#695, 2026-10-10): a column that IS wired but only holds a value while a
# rare/transient event is live is all-NULL on every night the event is absent — which this sweep
# cannot tell from "never wired". Each `mark_r` below is a mark-to-market on a still-open replay
# walk: the writer fills it while the walk is open (or at its 40-session horizon) and the guarded
# UPSERT clears it when the walk settles. key → (SQL predicate selecting the rows the event is live
# on, why). The column is exempt ONLY while ZERO rows are in that state; the moment one is and the
# column is still all-NULL, the writer is broken and the column counts dead like any other. This
# is not a mute: a dropped/never-wired column is not on this list, and an entry needs a writer test.
# #697 item 4 (2026-10-16) adds `mi_flag_candidates.days_since_breakout`: stamped only in the 25 sessions after
# a formed flag's pole top is closed above, NULL on every other row and on all history (no backfill), so it
# is all-NULL on every night no name has just broken out — the writer test is
# `test_697_item4_post_breakout.py::test_insert_flag_candidate_writes_both_columns_in_their_own_places`.
_WALK_OPEN = ("outcome IN ('open', 'horizon')", "filled while a walk is open; cleared when it settles")
_DEAD_COL_EVENT_GATED: dict[str, tuple[str, str]] = {
    "mi_live_fill_counterfactuals.mark_r": (
        "outcome = 'horizon'",
        "filled only when an arm is still open after 40 forward sessions"),
    # #482 book arms (2026-10-26): the capped-dollar RESULT exists only on a walked book arm that has
    # SETTLED (a horizon, abstain or no-entry row has none, and the twelve original arms never carry
    # it). The arm names are built from db.BOOK_ARM_NAMES, so the SQL cannot drift from the recorder's list.
    "mi_live_fill_counterfactuals.realized_r_capped": (
        "outcome = 'settled' AND arm IN (" + ", ".join(f"'{n}'" for n in BOOK_ARM_NAMES) + ")",
        "filled only on a walked #482 book arm that settled"),
    "mi_gap_near_miss_replays.mark_r": _WALK_OPEN,
    "mi_sustain_reject_replays.mark_r": _WALK_OPEN,
    "mi_lowcap_lane_replays.mark_r": _WALK_OPEN,
    "mi_lowcap_paper_lane_replays.mark_r": _WALK_OPEN,
    # both columns are written together, so a stamped `post_breakout_from` with this one still NULL is a broken writer
    # 2026-11-10 evening digest: the low-cap lane's `days_since_prior_alert` holds a value ONLY when the name had a
    # live EP alert in the 60 days before its scan (the detector's cooldown map, ep_detector ~4386). Low-caps almost
    # never have one: 0 of the first 32 rows did, so all-NULL was the correct reading, not a dead writer.
    "mi_lowcap_lane_signals.days_since_prior_alert": (
        "EXISTS (SELECT 1 FROM mi_ep_alerts e WHERE e.ticker = mi_lowcap_lane_signals.ticker"
        " AND e.alert_date < mi_lowcap_lane_signals.scan_date"
        " AND e.alert_date >= mi_lowcap_lane_signals.scan_date - 60"
        f" AND {LIVE_SOURCE_SQL})",   # unqualified `source` binds to mi_ep_alerts: the signals table has none
        "set only when the name had a live EP alert in the 60 days before its scan (the cooldown map)"),
    "mi_flag_candidates.days_since_breakout": (
        "post_breakout_from IS NOT NULL",
        "set only in the 25 sessions after a formed flag's pole top is closed above; NULL on all other rows "
        "and on all history (no backfill)"),
}
_DEAD_COL_TABLE_PREFIXES = ("mi_", "crypto_")
# Row-write timestamps (a row stamped after the first sighting in ANY of them counts). Deliberately small
# and timestamp-typed only: a business-date column (score_date, alert_date) says which day a row
# is ABOUT, not when it was written, so it cannot show "written since first sighting" — a table
# with none of these falls back to the one-full-ET-day rule instead.
_DEAD_COL_WRITE_TS = ("updated_at", "created_at", "computed_at", "logged_at")


async def _dead_col_written_since(c, table: str, since) -> bool:
    """Has `table` taken any write since `since` (the column's first-sighting time)?

    A table with a write-timestamp column (`_DEAD_COL_WRITE_TS`): was any row stamped after
    `since`. A table with none: True once `since` is from an earlier ET calendar day — one full
    later sweep has passed, which is what the 17:30 race needs.
    """
    present = {r["column_name"] for r in await c.fetch(
        """
        SELECT column_name FROM information_schema.columns
         WHERE table_schema = 'public' AND table_name = $1
           AND column_name::text = ANY($2::text[])
           AND data_type IN ('timestamp with time zone', 'timestamp without time zone')
        """, table, list(_DEAD_COL_WRITE_TS))}
    if not present:
        return since.astimezone(_ET).date() < et_today()
    # ANY of them: an `updated_at` with no insert default reads NULL on a fresh row, and its
    # `created_at` still shows the write.
    where = " OR ".join(f'"{x}" > $1::timestamptz' for x in sorted(present))
    return bool(await c.fetchval(f'SELECT EXISTS (SELECT 1 FROM "{table}" WHERE {where})', since))


async def run_dead_column_sweep(conn=None) -> dict[str, Any]:
    """Numeric columns that have NEVER been populated. Announced once per column, ever, on the
    SECOND look (the TWO-STEP RULE in the section header above):

      1. First sighting of an all-NULL column → a QUIET `dead_column_suspect` row, no Telegram.
      2. A later sweep, column STILL all-NULL, table written since (`_dead_col_written_since`) →
         `dead_column_detected` row + Telegram.
      3. Column filled in between → never alerts. Nothing written since → re-checked tomorrow.

    Returns {"tables_scanned", "dead" [announced, ever], "suspect" [on probation],
    "event_gated" [wired, event not live — `_DEAD_COL_EVENT_GATED`], "errors" [list]}.
    """
    from agents.market_intelligence.db import get_pool, log_audit_event

    async def _run(c) -> dict[str, Any]:
        out: dict[str, Any] = {"tables_scanned": 0, "dead": [], "suspect": [], "event_gated": [],
                               "errors": []}
        tables = [r["table_name"] for r in await c.fetch(
            """
            SELECT table_name FROM information_schema.tables
             WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
               AND (table_name LIKE 'mi\\_%' OR table_name LIKE 'crypto\\_%')
             ORDER BY table_name
            """)]
        already = {r["summary"] for r in await c.fetch(
            "SELECT summary FROM mi_audit_log WHERE event_type = 'dead_column_detected'")}
        # key → when we FIRST saw it all-NULL (earliest row wins: it is the "written since" anchor).
        suspect_since = {r["summary"]: r["first_seen"] for r in await c.fetch(
            "SELECT summary, min(created_at) AS first_seen FROM mi_audit_log "
            "WHERE event_type = 'dead_column_suspect' GROUP BY summary")}

        for table in tables:
            try:
                n = await c.fetchval(f'SELECT count(*) FROM "{table}"')
                if not n or n < _DEAD_COL_MIN_ROWS:
                    continue
                out["tables_scanned"] += 1
                cols = [r["column_name"] for r in await c.fetch(
                    """
                    SELECT column_name FROM information_schema.columns
                     WHERE table_schema = 'public' AND table_name = $1
                       AND data_type = ANY($2::text[])
                    """, table, sorted(_NUMERIC_DATA_TYPES))]
                for col in cols:
                    # count(col) counts NON-NULL. Zero over the whole table = never written.
                    if await c.fetchval(f'SELECT count("{col}") FROM "{table}"'):
                        continue
                    key = f"{table}.{col}"
                    entry = {"table": table, "column": col, "rows": n}
                    gated = _DEAD_COL_EVENT_GATED.get(key)
                    if gated is not None:
                        gated_pred, gated_why = gated
                        if not await c.fetchval(
                                f'SELECT count(*) FROM "{table}" WHERE {gated_pred}'):
                            out["event_gated"].append({**entry, "why": gated_why})
                            continue   # wired; its event is not live — nothing to suspect or announce
                        # Its event IS live and it is still all-NULL: a broken writer. Judged under
                        # its own key, so an announcement from before the event existed (both
                        # mark_r columns were announced 09-07) cannot silence it now.
                        key = f"{key}@event_live"
                    detail = json.dumps(entry)
                    if key in already:   # announced on an earlier night — never again
                        out["dead"].append({**entry, "new": False})
                        continue
                    first_seen = suspect_since.get(key)
                    if first_seen is None:
                        # FIRST SIGHTING: quiet. Its writer may simply not have run yet tonight.
                        await log_audit_event("dead_column_suspect", key, detail, conn=c)
                        out["suspect"].append(entry)
                    elif await _dead_col_written_since(c, table, first_seen):
                        out["dead"].append({**entry, "new": True})
                        await log_audit_event("dead_column_detected", key, detail, conn=c)
                    else:
                        out["suspect"].append(entry)   # nothing written since: ask again tomorrow
            except Exception as e:  # loud-ok: one bad table must not kill the sweep
                out["errors"].append(f"{table}: {type(e).__name__}: {str(e)[:120]}")
                logger.warning(f"dead-column sweep: {table} failed: {e}")

        fresh = [d for d in out["dead"] if d["new"]]
        if fresh:
            from agents.market_intelligence.briefing import send_telegram_message
            lines = ["🟠 *DEAD COLUMNS* — declared but never once written:", "```"]
            for d in fresh[:10]:
                lines.append(f"{d['table']}.{d['column']}  ({d['rows']} rows, 0 populated)")
            lines += ["```", "Either wire the writer or drop the column — a column nothing "
                      "writes is a promise the schema keeps making and nothing honours."]
            await send_telegram_message("\n".join(lines))
        return out

    if conn is not None:
        return await _run(conn)
    pool = await get_pool()
    async with pool.acquire() as acquired:
        return await _run(acquired)

# ── ACCOUNT-MODE GRADUATION SWEEP (2026-08-11) ────────────────────────────────────────────
#
# Operator, after the get_flag_universe path-(c) rot (a query hardcoding
# `account_mode='paper'` that went silently dark for ~7 weeks when MAGNA53 graduated to
# live): *"1) find out if there's more cases like this ... 2) make sure when we graduate a
# setup from paper to live, everything graduates with it and nothing is left behind to
# become stale and dead."*
#
# The deploy gate (scripts/preflight_account_mode_literals.py, [5o/7]) forces every
# hardcoded account-mode/phase literal in production SQL to carry a reviewed
# `mode-ok:` annotation — that makes the INVENTORY complete, but a static check can
# never see the ROT moment: the literal is correct the day it ships and still
# annotated the day it stops matching. This sweep watches for the two data-side
# events that CREATE the rot, and replays the inventory exactly then:
#
#   1. PHASE TRANSITION — any change in `mi_strategies.phase` (the graduation
#      itself). The previous phase map is persisted in the audit log
#      (`strategy_phase_snapshot`); a diff announces ONCE (the snapshot advancing
#      IS the dedupe) with the pinned-literal inventory as the review checklist.
#      This is the day-one catch: the known case would have surfaced the night of
#      2026-06-22 instead of 7 weeks later.
#   2. DORMANT BOOK — an account_mode book in mi_live_trades with a real history
#      (≥30 rows) that has written NOTHING in 21+ days while another book is
#      active, AND code still pins queries to it. Announced once per (table,
#      mode) EVER (dead-column sweep pattern: the audit log is the dedupe state).
#      This is the backstop for a graduation done any way that skips the
#      registry, and it re-fires the review if an annotated pin outlives its era.
#
# ⚠ SILENT on a healthy day BY DESIGN: no phase change + no newly dormant pinned
# book → no Telegram, no audit rows beyond the rolling snapshot baseline. Both
# checks are binary and conjunctive — near-impossible to false-positive (a guard
# that always fires is not a guard, CLAUDE.md 08-03).
_GRAD_SNAPSHOT_EVENT = "strategy_phase_snapshot"
_GRAD_TRANSITION_EVENT = "strategy_phase_transition"
_DORMANT_BOOK_EVENT = "account_mode_book_dormant"
_DORMANT_BOOK_DAYS = 21          # ~a month of calendar; long enough that a thin week can't trip it
_DORMANT_BOOK_MIN_ROWS = 30      # below this the book never really lived — nothing to mourn


def _pinned_literal_inventory() -> tuple[list[dict], str | None]:
    """The gate's annotated-literal inventory (file:line + literal), fail-open.

    Imported from the deploy gate so the checklist the operator sees at a
    graduation is EXACTLY the set the gate enforces — one scanner, two moments.
    """
    try:
        from scripts.preflight_account_mode_literals import collect_pinned_sites
        return collect_pinned_sites(), None
    except Exception as e:  # loud-ok: inventory miss degrades the message, never kills the sweep
        return [], f"{type(e).__name__}: {str(e)[:120]}"


def _format_pinned_sites(sites: list[dict], cap: int = 20) -> list[str]:
    lines = [f"{s['file']}:{s['line']}  {s['text']}" for s in sites[:cap]]
    if len(sites) > cap:
        lines.append(f"… and {len(sites) - cap} more (run scripts/preflight_account_mode_literals.py)")
    return lines


async def run_account_mode_graduation_sweep(conn=None) -> dict[str, Any]:
    """Announce phase transitions + dormant-but-still-pinned books. Once each, ever.

    Returns {"transitions": [...], "dormant": [...], "baseline": bool, "errors": [...]}.
    """
    from agents.market_intelligence.db import get_pool, log_audit_event

    async def _run(c) -> dict[str, Any]:
        out: dict[str, Any] = {"transitions": [], "dormant": [], "baseline": False,
                               "errors": []}
        tg_blocks: list[str] = []

        # ── 1. Phase-transition watch (the graduation moment itself) ────────
        try:
            rows = await c.fetch(
                "SELECT strategy_id, phase FROM mi_strategies ORDER BY strategy_id")
            current = {r["strategy_id"]: r["phase"] for r in rows}
            fingerprint = ",".join(f"{k}:{v}" for k, v in sorted(current.items()))
            prev_row = await c.fetchrow(
                """
                SELECT summary FROM mi_audit_log
                 WHERE event_type = $1
                 ORDER BY created_at DESC LIMIT 1
                """, _GRAD_SNAPSHOT_EVENT)
            if prev_row is None:
                # First run on this DB: pin the baseline SILENTLY (announcing the
                # entire registry on day one is noise, not signal).
                await log_audit_event(_GRAD_SNAPSHOT_EVENT, fingerprint)
                out["baseline"] = True
            elif prev_row["summary"] != fingerprint:
                prev = {}
                for part in (prev_row["summary"] or "").split(","):
                    if ":" in part:
                        k, _, v = part.partition(":")
                        prev[k] = v
                changes = [
                    {"strategy_id": sid,
                     "old": prev.get(sid, "(new)"),
                     "new": current.get(sid, "(removed)")}
                    for sid in sorted(set(prev) | set(current))
                    if prev.get(sid) != current.get(sid)
                ]
                out["transitions"] = changes
                for ch in changes:
                    await log_audit_event(
                        _GRAD_TRANSITION_EVENT,
                        f"{ch['strategy_id']}: {ch['old']} → {ch['new']}",
                        json.dumps(ch))
                # Advance the snapshot — this IS the once-per-transition dedupe.
                await log_audit_event(_GRAD_SNAPSHOT_EVENT, fingerprint)
                sites, inv_err = _pinned_literal_inventory()
                lines = ["🎓 STRATEGY PHASE CHANGE — graduation checklist", "", "```"]
                lines += [f"{ch['strategy_id']}: {ch['old']} → {ch['new']}" for ch in changes]
                if sites:
                    lines.append("")
                    lines.append("Code still pinned to a mode/phase literal:")
                    lines += _format_pinned_sites(sites)
                lines.append("```")
                lines.append(
                    "A phase change moves the book a strategy writes to. Every pinned "
                    "literal above was correct when annotated — re-judge each against "
                    "the NEW phase map (the get_flag_universe rot class, 7 weeks dark).")
                if inv_err:
                    lines.append(f"(inventory scan failed: {inv_err})")
                tg_blocks.append("\n".join(lines))
        except Exception as e:  # loud-ok: one leg must not kill the other
            out["errors"].append(f"phase_watch: {type(e).__name__}: {str(e)[:120]}")
            logger.warning(f"graduation sweep phase-watch failed: {e}")

        # ── 2. Dormant-book watch (the rot moment, however the flip happened) ──
        try:
            today = _now_et().date()
            cutoff = today - timedelta(days=_DORMANT_BOOK_DAYS)
            book_rows = await c.fetch(
                "SELECT account_mode, COUNT(*) AS n, MAX(alert_date) AS last_row "
                "FROM mi_live_trades GROUP BY account_mode")
            books = [dict(r) for r in book_rows if r["account_mode"]]
            active = {b["account_mode"] for b in books if b["last_row"] and b["last_row"] >= cutoff}
            already = {r["summary"] for r in await c.fetch(
                "SELECT summary FROM mi_audit_log WHERE event_type = $1",
                _DORMANT_BOOK_EVENT)}
            for b in books:
                mode = b["account_mode"]
                if mode in active or b["n"] < _DORMANT_BOOK_MIN_ROWS:
                    continue
                if not active:
                    continue  # EVERYTHING quiet = market halt / outage, not a graduation
                sites, inv_err = _pinned_literal_inventory()
                # account_mode literals ONLY — a `phase='paper'` pin (boot-gate
                # prose, terminal-phase migration) does not READ this book and
                # must not resurrect a dormancy alarm for it.
                pinned = [s for s in sites
                          if s["text"].startswith("account_mode")
                          and s["text"].endswith(f"'{mode}'")]
                if not pinned:
                    continue  # dormant book nothing reads = the expected end state
                key = f"mi_live_trades.{mode}"
                out["dormant"].append({"table": "mi_live_trades", "mode": mode,
                                       "last_row": str(b["last_row"]), "rows": b["n"],
                                       "pinned": len(pinned), "new": key not in already})
                if key in already:
                    continue
                await log_audit_event(
                    _DORMANT_BOOK_EVENT, key,
                    json.dumps({"last_row": str(b["last_row"]), "rows": b["n"],
                                "pinned_sites": len(pinned)}))
                lines = [f"🪦 DORMANT BOOK STILL PINNED — mi_live_trades '{mode}'", "", "```",
                         f"last new row: {b['last_row']}  ({b['n']} lifetime rows)",
                         f"other book(s) active: {', '.join(sorted(active))}",
                         "",
                         f"{len(pinned)} quer{'y' if len(pinned) == 1 else 'ies'} still filter to it:"]
                lines += _format_pinned_sites(pinned)
                lines += ["```",
                          "This book stopped moving but code still reads only it — the "
                          "get_flag_universe class (dark 7 weeks). Re-judge each pin; fix or "
                          "re-annotate. Announced once, ever."]
                if inv_err:
                    lines.append(f"(inventory scan failed: {inv_err})")
                tg_blocks.append("\n".join(lines))
        except Exception as e:  # loud-ok: one leg must not kill the other
            out["errors"].append(f"dormant_book: {type(e).__name__}: {str(e)[:120]}")
            logger.warning(f"graduation sweep dormant-book failed: {e}")

        if tg_blocks:
            from agents.market_intelligence.briefing import send_telegram_message
            for block in tg_blocks:
                await send_telegram_message(block)
        return out

    if conn is not None:
        return await _run(conn)
    pool = await get_pool()
    async with pool.acquire() as acquired:
        return await _run(acquired)


# ── GRADING-HEALTH CHECK (#543 DoD (c), 2026-08-11) ──────────────────────────────────────
#
# The 08-06/08-07 extraction outage graded 14 earnings names/day down on an EXCEPTION and
# nothing watched the one number that separates "weak tape" from "dead component": the share
# of the day's catalyst-grading decisions driven by a system FAILURE rather than by the data.
# Measured on prod mi_audit_log, that share ran 0% (08-05: 0 of 23) → 53% (08-06: 9 of 17)
# → 88% (08-07: 46 of 52) across the incident, while every existing monitor stayed green —
# the failure logged as `catalyst_earnings_revenue_weak_downgrade`, a normal-sounding
# business outcome, so a total component outage read as a quiet day of weak catalysts.
#
# A downgrade because the numbers were weak is the system WORKING. A downgrade — or a grade
# held with no evidence — because the extractor/judge DIED is a component outage wearing a
# quiet tape's clothes. This check counts both sides for the ET day and alerts when the
# failure share dominates.
#
# TELEMETRY ONLY (THE LINE): reads mi_audit_log; changes no grade, rubric, or threshold.
# ⚠ SILENT on a healthy day BY DESIGN — replayed against every day since 2026-05-01 on prod:
# fires on exactly the two incident days (08-06, 08-07); every other day has ≤1 failure
# event and never trips the F≥2 floor (07-27 was a real 1-failure/1-data day — silent).
# NOT deduped: an outage that persists must keep shouting nightly (same reasoning as
# run_truncation_check — the original went quiet BECAUSE its only trace looked routine).
_GRADING_FAILURE_EVENTS = (
    "catalyst_extraction_failed_grade_kept",  # extraction died; grade deliberately kept (post-08-07 shape)
    "extraction_error",                       # extraction raised; rubric never got a chance
    "live_enriched_grade_failed",             # enriched grading path failed -> legacy fallback
    "judge_verdict_truncated",                # judge verdict cut by its ceiling -> discarded to floor
)
_GRADING_DATA_EVENTS = (
    "catalyst_earnings_revenue_weak_downgrade",  # failure-reason rows re-classed below
    "catalyst_prose_mismatch_downgrade",
    "catalyst_pplx_hedge_downgrade",
    "catalyst_downgrade_carveout_applied",       # grading RAN and the data said keep — health evidence
    "catalyst_yoy_recovered_live",               # same: the machinery worked, the data decided
)
# The 08-06/07 failure downgrades logged as weak_downgrade with detail reason
# 'extraction_failed_extraction_call_failed'. That downgrade-on-failure path is gone
# (operator 2026-08-07: "we shouldn't downgrade stocks due to call failure"), but the
# classifier keeps the reason split so a regression that reintroduces it is counted as
# FAILURE from day one — this is exactly what would have caught the original incident.
_GRADING_FAILURE_REASON_PREFIXES = ("extraction_failed", "extraction_error")
_GRADING_MIN_FAILURES = 2    # a single failure is never an outage signal
_GRADING_MIN_DECISIONS = 3   # denominator floor — a two-decision day cannot scream
_GRADING_FAIL_RATIO = 0.5    # incident day one read 53%; healthy days are 0-6%


def _classify_grading_event(event_type: str, detail: str | None) -> str | None:
    """'failure' | 'data' | None (not a grading event).

    A weak_downgrade row is DATA unless its detail reason carries the failure prefix —
    garbled/missing detail defaults to DATA, so bad JSON can never fake an outage."""
    if event_type in _GRADING_FAILURE_EVENTS:
        return "failure"
    if event_type not in _GRADING_DATA_EVENTS:
        return None
    if event_type == "catalyst_earnings_revenue_weak_downgrade":
        reason = ""
        try:
            payload = json.loads(detail or "{}")
            reason = (payload or {}).get("reason") or ""
        except (ValueError, TypeError):
            reason = ""
        if isinstance(reason, str) and reason.startswith(_GRADING_FAILURE_REASON_PREFIXES):
            return "failure"
    return "data"


def _grading_row_ticker(detail: str | None, summary: str | None) -> str:
    """Best-effort ticker for FAILURE-side dedup. Most grading events carry it in the
    detail JSON; the rest prefix the summary with 'TICKER: ...' (judge_verdict_truncated's
    summary IS the subject). Unparseable rows collapse onto '?' — conservative toward
    silence, never toward a louder alert."""
    try:
        t = (json.loads(detail or "{}") or {}).get("ticker")
        if t:
            return str(t)
    except (ValueError, TypeError):
        pass
    return (summary or "").split(":", 1)[0].strip() or "?"


def _evaluate_grading_health(failure_n: int, data_n: int) -> dict[str, Any] | None:
    """The alert predicate, pure. Fires only when failures DOMINATE a real day's
    decisions: ≥_GRADING_MIN_FAILURES failures AND ≥_GRADING_MIN_DECISIONS total
    AND failure share ≥ _GRADING_FAIL_RATIO. Returns the flag dict or None."""
    total = failure_n + data_n
    # The F-floor is redundant at the CURRENT thresholds (a 1-failure day always fails the
    # total or ratio floor too) — kept anyway as the explicit encoding of the rule "a single
    # failure never alerts", so it survives any future re-tuning of the other two numbers.
    if failure_n < _GRADING_MIN_FAILURES or total < _GRADING_MIN_DECISIONS:
        return None
    ratio = failure_n / total
    if ratio < _GRADING_FAIL_RATIO:
        return None
    return {"failure_n": failure_n, "data_n": data_n, "total": total,
            "ratio": round(ratio, 3)}


async def run_grading_health_check(conn=None, today=None) -> dict[str, Any]:
    """Failure-share of today's catalyst-grading decisions (#543 DoD (c)).

    Returns {"today", "failure_n", "data_n", "total", "ratio", "by_event", "flag",
    "errors"} — "flag" is None on a healthy day and nothing is written or sent."""
    from agents.market_intelligence.db import get_pool as _gp, log_audit_event as _log

    async def _run(c) -> dict[str, Any]:
        day = today or et_today()
        out: dict[str, Any] = {"today": day.isoformat(), "failure_n": 0, "data_n": 0,
                               "total": 0, "ratio": 0.0, "by_event": {}, "flag": None,
                               "errors": []}
        rows = await c.fetch(
            """
            SELECT event_type, summary, detail FROM mi_audit_log
             WHERE event_type = ANY($1::text[])
               AND (created_at AT TIME ZONE 'America/New_York')::date = $2::date
            """, list(_GRADING_FAILURE_EVENTS + _GRADING_DATA_EVENTS), day)
        by_event: dict[str, dict[str, int]] = {"failure": {}, "data": {}}
        # FAILURE side dedupes on (event, ticker): "two failures" must mean two NAMES
        # failed, not one name re-logged across scan ticks (prod 08-07: ACMR logged 4x by
        # a broken emission dedup; and a persistently-failing ticker re-extracts every
        # tick since the 08-10 cache fix). DATA-side events are already deduped per
        # ticker/day at emission, and any inflation there only makes this check QUIETER.
        seen_failures: set[tuple[str, str]] = set()
        for r in rows:
            side = _classify_grading_event(r["event_type"], r["detail"])
            if side is None:
                continue
            if side == "failure":
                key = (r["event_type"], _grading_row_ticker(r["detail"], r["summary"]))
                if key in seen_failures:
                    continue
                seen_failures.add(key)
            by_event[side][r["event_type"]] = by_event[side].get(r["event_type"], 0) + 1
        out["failure_n"] = sum(by_event["failure"].values())
        out["data_n"] = sum(by_event["data"].values())
        out["total"] = out["failure_n"] + out["data_n"]
        out["ratio"] = round(out["failure_n"] / out["total"], 3) if out["total"] else 0.0
        out["by_event"] = by_event
        flag = _evaluate_grading_health(out["failure_n"], out["data_n"])
        out["flag"] = flag
        if flag is None:
            return out
        pct = round(100.0 * flag["ratio"])
        await _log(
            "grading_health_alert",
            f"{flag['failure_n']} of {flag['total']} grading decisions today were "
            f"failure-driven ({pct}%)",
            json.dumps(out))
        from agents.market_intelligence.briefing import send_telegram_message
        # Event names are snake_case — #477 parity: they stay inside the code fence.
        lines = ["🔴 *GRADING HEALTH* — today's catalyst grades were decided by component "
                 "FAILURES, not by the data:", "```",
                 f"{flag['failure_n']} of {flag['total']} grading decisions ({pct}%) were "
                 f"a component failing"]
        for ev, n in sorted(by_event["failure"].items(), key=lambda kv: -kv[1]):
            lines.append(f"  {ev:<40} {n}")
        lines += ["```",
                  "A weak-looking day can be a dead grader. Check the extractor/judge "
                  "before trusting today's grades — this pattern is how the 08-06 "
                  "extraction outage hid."]
        await send_telegram_message("\n".join(lines))
        return out

    if conn is not None:
        return await _run(conn)
    pool = await _gp()
    async with pool.acquire() as acquired:
        return await _run(acquired)


# ── PLAN #216 JSONB DOUBLE-ENCODING regression guard (2026-08-17) ──────────────────────
#
# WHY. `db.py`'s jsonb codec auto-json.dumps()es every jsonb bind param; several write-path
# call sites ALSO json.dumps()ed the value themselves before binding `$N::jsonb`, so the
# already-serialised text got encoded a SECOND time — the column ends up holding a JSON
# STRING containing JSON text (`jsonb_typeof(col) = 'string'`) instead of a real object or
# array. Measured on prod 2026-08-17: ~4,300 rows across 9 tables (mi_signal_outcomes.detail
# alone 2440/2441). `scripts/_216_jsonb_repair.py` is the one-time cleanup for the rows
# already written wrong; THIS is the nightly tripwire that keeps the bug from silently
# coming back after a future write-path regression (a new call site re-adding a stray
# json.dumps() before an `::jsonb` bind).
#
# THE SIGNAL: per (table, jsonb column) discovered from information_schema — not the
# 9-table list, which is today's measurement, not a spec — COUNT(*) WHERE
# jsonb_typeof(col)='string'. Tonight's counts ARE the baseline for tomorrow's comparison
# (mirrors run_db_growth_check's audit-log-row-is-the-baseline idiom); no min-baseline-age
# gate is needed here, unlike db-growth, because there is no organic growth RATE to
# pro-rate against — the expected trajectory for a healthy column is flat. A column whose
# count is HIGHER than last night's recorded count is flagged.
#
# KNOWN LIMITATION, named not hidden: this counts ALL string-typed jsonb rows, not only the
# ones that would actually decode to a repairable object/array — a jsonb column that
# legitimately stores a plain string would also register here, and ordinary growth of THAT
# column would look identical to a regression. Accepted because (a) measured on prod
# 2026-08-17, every affected column's string-typed rows were ~100% the double-encoding bug —
# a genuinely string-typed jsonb column is the exception in this codebase, not the norm, and
# (b) discovery is column-wide, so a brand-new legitimately-stringy jsonb column gets one
# cold-start cycle to establish its own baseline, the same shape every other check in this
# file uses. The alternative — decoding every string-typed row nightly the way the repair
# script does, just to tell "did this regress" apart from "did this repair-eligible count
# specifically move" — was rejected as unnecessary weight for a guard whose only job is
# noticing regression, not classifying it; the repair script already owns that precision.
#
# THE LINE: telemetry only — reads jsonb_typeof() on existing columns and writes to
# mi_audit_log / Telegram. Never mutates a row (that is the separate, operator-run repair
# script) and never touches a detector, gate, alert, entry, exit, or sizing path.
_JSONB_ENCODING_DEDUPE_DAYS = 3


async def _jsonb_columns(conn) -> list[tuple[str, str]]:
    """All (table, column) pairs in the public schema whose type is jsonb — discovered, not
    hardcoded, so a new jsonb column is covered automatically (PLAN #216).

    Restricted to BASE TABLEs (excludes VIEWs — `information_schema.columns` returns view
    columns too, and a `jsonb_typeof` COUNT(*) over a view runs its whole underlying query
    for nothing). Mirrors `run_db_growth_check`'s `relkind = 'r'` filter.
    """
    rows = await conn.fetch(
        """
        SELECT c.table_name, c.column_name
        FROM information_schema.columns c
        JOIN information_schema.tables t
          ON t.table_schema = c.table_schema AND t.table_name = c.table_name
        WHERE c.table_schema = 'public' AND c.data_type = 'jsonb'
          AND t.table_type = 'BASE TABLE'
        ORDER BY c.table_name, c.column_name
        """
    )
    return [(r["table_name"], r["column_name"]) for r in rows]


def _evaluate_jsonb_growth(
    current: dict[str, int], baseline: dict[str, int] | None,
) -> list[dict[str, Any]]:
    """Pure decision, isolated so it is testable mock-free (the file's idiom).

    Returns a list of per-column flags where the current count exceeds the baseline count.
    Empty list (not an error) when there is no prior baseline yet — measure and stay
    silent, same first-run behavior as run_db_growth_check / run_null_rate_sweep.
    """
    if baseline is None:
        return []
    flags = []
    for key, count in current.items():
        before = baseline.get(key, 0)
        if count > before:
            flags.append({"key": key, "before": before, "after": count, "delta": count - before})
    return flags


# ── #327 delayed-entry population guard (2026-09-26) ─────────────────────────────────────────
# On 2026-09-01 the delayed-entry lane was re-seeded to live EP alerts only (e77436c2), but its
# first week's rows on ~680 non-EP gappers stayed in mi_delayed_entry_trigger, and three analyses on
# 2026-09-26 read them as EPs (98.5% of their fires; ~1.5M agent tokens spent on the wrong stocks).
# This check makes the invariant mechanical: every trigger row whose EP date is on or after the fix
# must belong to a live EP alert. A breach pages; every night writes a row with the counts, including
# the pre-fix legacy count, so any analysis can see how many voided rows are still in the table.
_DELAYED_ENTRY_POP_FIX_DATE = date(2026, 9, 1)
_DE_NON_EP_WHERE = (
    "NOT EXISTS (SELECT 1 FROM mi_ep_alerts a WHERE a.ticker = t.ticker "
    "AND a.alert_date = t.ep_date AND COALESCE(a.source, 'live') = 'live')")


async def run_delayed_entry_population_check(conn=None) -> dict[str, Any]:
    """Nightly: count delayed-entry trigger rows that are NOT on a live EP alert. Rows dated on or
    after 2026-09-01 must be zero (a breach pages); earlier rows are the known voided first week,
    counted and reported so a reader of the table is warned. Never raises; a failure writes an
    error row and pages through notify_job_failure."""
    from agents.market_intelligence.db import get_pool as _gp, log_audit_event as _log

    async def _run(c) -> dict[str, Any]:
        out: dict[str, Any] = {"breach_rows": None, "breach_campaigns": [], "legacy_rows": None,
                               "spoke": False, "errors": []}
        try:
            out["breach_rows"] = int(await c.fetchval(
                f"SELECT COUNT(*) FROM mi_delayed_entry_trigger t WHERE t.ep_date >= $1 "
                f"AND {_DE_NON_EP_WHERE}", _DELAYED_ENTRY_POP_FIX_DATE))
            out["legacy_rows"] = int(await c.fetchval(
                f"SELECT COUNT(*) FROM mi_delayed_entry_trigger t WHERE t.ep_date < $1 "
                f"AND {_DE_NON_EP_WHERE}", _DELAYED_ENTRY_POP_FIX_DATE))
            if out["breach_rows"]:
                rows = await c.fetch(
                    f"SELECT t.ticker, t.ep_date::text AS ep_date FROM mi_delayed_entry_trigger t "
                    f"WHERE t.ep_date >= $1 AND {_DE_NON_EP_WHERE} "
                    f"GROUP BY 1, 2 ORDER BY 2 DESC, 1 LIMIT 10", _DELAYED_ENTRY_POP_FIX_DATE)
                out["breach_campaigns"] = [f"{r['ticker']} {r['ep_date']}" for r in rows]
        except Exception as e:
            logger.error("delayed_entry_population_check: read failed: %s", e, exc_info=True)
            out["errors"].append(str(e))
            await _log("delayed_entry_population_check", f"error: {e}",
                       json.dumps({"status": "error", "error": str(e)}), conn=c)
            from core.notifications import notify_job_failure
            await notify_job_failure("delayed_entry_population_check", str(e))
            return out

        await _log(
            "delayed_entry_population_check",
            f"{out['breach_rows']} non-EP trigger row(s) since {_DELAYED_ENTRY_POP_FIX_DATE}; "
            f"{out['legacy_rows']} voided pre-fix row(s) still in the table",
            json.dumps({"status": "ok", "breach_rows": out["breach_rows"],
                        "legacy_rows": out["legacy_rows"],
                        "breach_campaigns": out["breach_campaigns"],
                        "fix_date": str(_DELAYED_ENTRY_POP_FIX_DATE)}),
            conn=c)
        if not out["breach_rows"]:
            return out
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            msg = (f"⚠️ **Delayed-entry lane is watching non-EP stocks again**\n"
                   f"{out['breach_rows']} trade row(s) since {_DELAYED_ENTRY_POP_FIX_DATE} are on "
                   f"stocks with no live EP alert, e.g. {', '.join(out['breach_campaigns'][:5])}. "
                   f"Any analysis of the lane will read them as EPs until this is fixed.")
            out["spoke"] = bool(await send_telegram_message(msg))
        except Exception as e:
            logger.error("delayed_entry_population_check: announce failed: %s", e, exc_info=True)
            out["errors"].append(f"announce: {e}")
        return out

    if conn is not None:
        return await _run(conn)
    pool = await _gp()
    async with pool.acquire() as c:
        return await _run(c)


async def run_jsonb_encoding_check(conn=None) -> dict[str, Any]:
    """Nightly count of double/multi-encoded jsonb rows per column (PLAN #216); speaks only
    when a column's count of jsonb_typeof='string' rows GROWS beyond last night's recording.

    Returns {"counts": {"table.column": n}, "flags": [...], "errors": [...], "spoke": bool}.
    Never raises — a health guard that dies silently is the failure it exists to prevent.
    """
    from agents.market_intelligence.db import get_pool as _gp, log_audit_event as _log

    async def _run(c) -> dict[str, Any]:
        out: dict[str, Any] = {"counts": {}, "flags": [], "errors": [], "spoke": False}

        for table, column in await _jsonb_columns(c):
            key = f"{table}.{column}"
            try:
                n = await c.fetchval(
                    f'SELECT COUNT(*) FROM "{table}" WHERE jsonb_typeof("{column}") = \'string\''
                )
                out["counts"][key] = int(n)
            except Exception as e:  # one bad column must not kill the sweep
                logger.warning("jsonb_encoding_check: %s failed: %s", key, e)
                out["errors"].append({"column": key, "error": str(e)})

        # Baseline = the most recent PRIOR run's counts (no min-age gate — see header).
        baseline: dict[str, int] | None = None
        try:
            row = await c.fetchrow(
                "SELECT detail FROM mi_audit_log WHERE event_type = 'jsonb_encoding_check' "
                "ORDER BY created_at DESC LIMIT 1"
            )
            if row is not None:
                detail = row["detail"]
                payload = json.loads(detail) if isinstance(detail, str) else (detail or {})
                baseline = {k: int(v) for k, v in (payload.get("counts") or {}).items()}
        except Exception as e:
            logger.warning("jsonb_encoding_check: baseline read failed: %s", e)
            out["errors"].append({"baseline": str(e)})

        out["flags"] = _evaluate_jsonb_growth(out["counts"], baseline)

        # Record tonight's measurement — this row IS next run's baseline, so it must be
        # written on every run, flagged or not, before any announce decision.
        total = sum(out["counts"].values())
        try:
            await _log(
                "jsonb_encoding_check",
                f"{total} string-typed jsonb row(s) across {len(out['counts'])} column(s)",
                json.dumps({"counts": out["counts"]}),
            )
        except Exception as e:
            logger.warning("jsonb_encoding_check: audit log failed: %s", e)
            out["errors"].append({"audit": str(e)})

        if not out["flags"]:
            return out

        # PER-COLUMN dedupe (mirrors detector-liveness / inert-sweep idiom) — a persisting
        # regression must not become nightly wallpaper, and a per-column dedupe means one
        # already-announced column can't mask a DIFFERENT column regressing days later.
        # Fails OPEN: a dedupe-read failure only risks a duplicate alert, never a missed one.
        try:
            recent_rows = await c.fetch(
                "SELECT DISTINCT split_part(summary, ':', 1) AS k FROM mi_audit_log "
                "WHERE event_type = 'jsonb_encoding_alert' "
                "AND created_at >= NOW() - make_interval(days => $1)",
                _JSONB_ENCODING_DEDUPE_DAYS,
            )
            recently_announced = {r["k"] for r in recent_rows}
        except Exception as e:
            logger.warning("jsonb_encoding_check: dedupe read failed (will announce): %s", e)
            recently_announced = set()

        fresh = [f for f in out["flags"] if f["key"] not in recently_announced]
        if not fresh:
            return out

        lines = ["\U0001F9EA *JSONB double-encoding regression*",
                 "A column that should hold objects/arrays is holding JSON-as-a-string "
                 "again (PLAN #216) — check the write path for a stray json.dumps() before "
                 "an `::jsonb` bind:", "```"]
        for f in fresh[:5]:
            lines.append(f"{f['key']}: {f['before']} -> {f['after']} string-typed rows")
        lines.append("```")
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            out["spoke"] = bool(await send_telegram_message("\n".join(lines)))
            for f in fresh:
                await _log("jsonb_encoding_alert", f"{f['key']}: {f['before']} -> {f['after']}",
                           json.dumps(f))
        except Exception as e:
            logger.warning("jsonb_encoding_check: announce failed: %s", e)
            out["errors"].append({"announce": str(e)})
        return out

    if conn is not None:
        return await _run(conn)
    pool = await _gp()
    async with pool.acquire() as acquired:
        return await _run(acquired)


# ── #533 Change 6 — CATALYST TIER FLIP MONITOR (2026-08-22, operator-signed) ──────────────────
#
# WHY. The catalyst tier flipped live 2026-08-22: the corrected lattice
# (catalyst_tier_shadow.py) now re-tiers the LLM grade before _score_ep. The operator chose a
# NEGATIVE TEST over waiting for October labels: *"flip now and revert when wrong, observe/
# compare with existing, and have a condition to test if we're right or not and monitor."* The
# flip TIGHTENS (game_changer false positives 43% -> 18%), so the failure mode to watch is
# MISSED ALERTS — and 4 of the 7 graded labelled real EPs were undetermined offline (they died
# below score 50 with no stored catalyst text), so this monitor IS the test for that class.
#
# THE THREE REVERT TRIGGERS (any one -> Telegram naming the trigger + the numbers, plus an
# audit row; the revert command itself is PRESCRIBED only when the evidence supports it —
# see below):
#   (a) P1 — a member of tests/fixtures/must_not_miss_eps.py is graded `routine` by the ACTING
#       side. A real EP must never be missed; announced once per member ever.
#   (b) HIGH alerts PER STOCK THAT GAPPED over the last 7 days fall MORE THAN 50% vs the prior
#       30 days (both pooled over TRADING days). Supply-normalised 2026-08-26 — see the block
#       above _LATTICE_SUPPLY_GAP_PCT. Since #736 (2026-11-28) a market-wide gap day or a day the
#       scan lost the prior close is not judged — see the block above
#       _LATTICE_MARKET_GAP_SPY_PCT. Supply still counts every ticker; the common-stock-only
#       count is reported alongside, never decided on.
#   (c) Two consecutive trading days with ZERO EP alerts (any tier).
#
# Wired into _post_nightly_audit_job (17:30 ET, scheduler.py) — the existing audit surface, no
# new cron. Stands down when the `catalyst_tier_lattice` toggle is OFF (reverted = nothing to
# guard). Read-only: SELECTs mi_catalyst_tier_shadow / mi_ep_alerts / mi_daily_closes / (#666)
# mi_ep_scan_log, writes only audit rows and Telegram — never a grade, entry, sizing or
# safeguard path.
#
# THE REVERT SQL IS WITHHELD, not printed unconditionally (#638 2026-09-10 + #666 2026-09-19):
# the message always names the trigger and the numbers, but the exact revert command prints
# only when the evidence actually supports reverting — `lattice_inert` (did the lattice change
# ANYTHING in the window? #638) and, for trigger (b) specifically, whether the fact-check's own
# NAMED preventions account for the shortfall it is reporting (#666 — a rate comparison alone
# is a correlation, never proof of cause). See `out["revert_withheld_reason"]` and the announce
# block below for the exact gating.

async def _lattice_retier_rows(days) -> list:
    """The lattice's verdict vs the raw LLM grade for the given scan dates.

    Read-only, and fail-CLOSED for the caller's purpose: on any error it returns [] , which
    `lattice_lowered_nothing` reads as "no evidence the lattice acted" — so a database hiccup
    withholds a revert RECOMMENDATION rather than manufacturing one. The trigger still fires and
    still says the lane was silent; only the prescription is held back."""
    try:
        pool = await get_pool()
        async with pool.acquire(timeout=5.0) as conn:
            rows = await conn.fetch(
                "SELECT scan_date, ticker, live_quality_last, shadow_tier_last, live_ep_score "
                "FROM mi_catalyst_tier_shadow WHERE scan_date = ANY($1::date[])",
                list(days), timeout=5.0)
        return [dict(r) for r in rows]
    except Exception as e:
        logger.warning(f"catalyst_lattice_monitor: retier-row read failed — {e}")
        return []


def lattice_lowered_nothing(retier_rows) -> "bool | None":
    """True when the lattice LOWERED no SCORED candidate's grade in the window — the only change that
    can hide an alert.

    THE POINT (#638, 2026-09-10). Trigger (c) fired on two zero-alert days and printed revert SQL
    for `catalyst_tier_lattice`. Measured on prod that morning: the lattice's verdict was IDENTICAL
    to the raw LLM grade on all 12 candidates of 2026-09-09 — turning it off would have been
    byte-identical. It had suppressed nothing, and the zero came from the best score of the day
    being 58.8 against a bar of 65.

    **A monitor that prescribes a revert without checking whether the thing reverted did anything
    is a gate that cannot be wrong.** Trigger (b) already learned this in a different shape on
    2026-08-24 — it named the flip as cause for a collapse that started five trading days BEFORE
    the flip — and was era-scoped in response. Same lesson, second trigger.

    ⚠ This does NOT silence the trigger: two silent days on a live money path are still worth a
    look, which is exactly what the 2026-08-26 note above argues. It changes what the message
    RECOMMENDS, not whether it speaks.

    ⚠ THREE STATES, not two — the existing monitor tests caught me collapsing them. `None` means
    UNKNOWN (no re-tier rows recorded at all), which is NOT the same as inert: if the shadow
    recorder itself were broken, the lattice could be acting hard while this table sat empty, and
    treating that as "inert" would silently mute the prescription exactly when it was most needed.
    Unknown keeps the revert SQL and says it could not be verified; only OBSERVED sameness
    withholds it.

    ⚠ 2026-09-24 — "altered" means LOWERED. The first cut counted ANY difference, so a lattice that
    only RAISED grades read as "acting" and justified a revert. That night both zero-alert days
    (09-23, 09-24) carried exactly one lattice change — QNT raised from routine to strong — and the
    monitor paged the revert SQL. A raised grade adds catalyst points; it cannot suppress an alert,
    so turning the lattice off would have LOWERED QNT's score and restored nothing (the day's best
    scores were 61.2 against a bar of 65). The ranking is the rubric's own catalyst points
    (`ep_rubric.SCORE_WEIGHTS["catalyst"]`), not a hand-kept order.

    ⚠ …and only on a name that REACHED SCORING. The same window's one real demotion, VKTX 09-22
    (game_changer -> strong), was filtered at the gap floor (5-6% against 9%) before any grade was
    consumed; a grade read at scoring cannot hide a name that never got there. `live_ep_score` is
    the discriminator: NULL on exactly the rows the scan log never scored (51 of 51, and non-NULL on
    112 of 112 scored rows, prod 2026-09-24). A change TO `mna` hard-filters the name, so it counts
    as lowered even though the rubric scores it 0 like `routine` (the lattice has never emitted it
    from a non-mna grade — 0 of 163 rows — but the rule must not depend on that).
    """
    rows = list(retier_rows or [])
    if not rows:
        return None          # UNKNOWN — nothing recorded; do not read that as evidence either way
    from agents.market_intelligence.ep_rubric import SCORE_WEIGHTS
    cat = SCORE_WEIGHTS["catalyst"]

    def _pts(q):
        return cat["points"].get(q, cat.get("default", 0))
    def _lowered(r):
        acted = r.get("shadow_tier_last") or r.get("shadow_tier")
        raw = r.get("live_quality_last") or r.get("live_quality")
        return (_pts(acted) < _pts(raw)) or (acted == "mna" and raw != "mna")
    return not any(_lowered(r) and r.get("live_ep_score") is not None for r in rows)


_LATTICE_TOGGLE = ("catalyst_tier_lattice", "CATALYST_TIER_LATTICE_ENABLED")
_LATTICE_REVERT_SQL = (
    "INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at) "
    "VALUES ('catalyst_tier_lattice', 'global', 'off', NOW(), NOW()) "
    "ON CONFLICT (safeguard, account_mode) DO UPDATE "
    "SET state = EXCLUDED.state, updated_at = NOW();"
)
_LATTICE_HIGH_DROP_FRACTION = 0.5   # trigger (b): recent rate < 50% of prior rate. OPERATOR-
                                    # SIGNED 2026-08-22 and UNCHANGED by the 2026-08-26
                                    # supply-normalisation — only the denominator moved.
_LATTICE_RECENT_DAYS = 7            # trigger (b): recent window, calendar days
_LATTICE_PRIOR_DAYS = 30            # trigger (b): prior window, calendar days
_LATTICE_ZERO_ALERT_DAYS = 2        # trigger (c): consecutive zero-alert trading days
_LATTICE_FIXTURE_WARN_DEDUPE_DAYS = 3

# ── trigger (b) era-scope fix (2026-08-24) ────────────────────────────────────────────────
# Trigger (b) fired 2026-08-24 on a real collapse that started 2026-08-17 — five trading days
# BEFORE the flip (2026-08-22) — and named the flip as cause, printing revert SQL for a change
# measured to CUT bad grades 43% -> 18%. The blended before/after average cannot tell "the
# flip broke this" from "this was already broken and the flip happened to land nearby"; only
# an ERA-SCOPED comparison can, the same principle system_review.py applied to the exit-rule
# asks (commit f04173f0, 2026-08-23: era boundary constant + per-ask re-check against only
# trades under the current rule + "not enough to ask" floor instead of a blended finding).
# THE LINE: this changes which trading days trigger (b) COMPARES, never the 50% threshold,
# never the flip itself, never any grading rule.
_LATTICE_FLIP_DATE_FALLBACK = SEP_SCORE_DATE   # #665: reads rule_eras.py's ONE dated switch
    # table instead of a private copy of this same date — same operator-signed flip (catalyst_
    # tier_shadow.py header + docs/setups/magna53_ep.md 2026-08-22 change log; SEP_SCORE_DATE's
    # own provenance comment in rule_eras.py cites the identical #533 change). Value unchanged
    # (date(2026, 8, 22)) — this is a source-of-truth swap, not a date change. HARDCODED
    # FALLBACK ONLY — see _lattice_flip_date docstring; used only when both DB-recorded signals
    # below are unavailable (fresh DB, migration gap, or a transient query error on both).
_LATTICE_MIN_POST_FLIP_TRADING_DAYS = 5   # trigger (b) floor: fewer post-flip trading days
    # than this cannot support a halving judgement. 5 is not arbitrary — it is exactly the
    # trading-day count a full _LATTICE_RECENT_DAYS(7 calendar)-day window normally yields
    # (Mon-Fri, no holiday) — i.e. the SAME sample size the pre-fix "recent" window always
    # compared on. Below it, trigger (b) is suppressed (silent, like a healthy day) rather
    # than firing on a partial week.

# ── trigger (b) SUPPLY NORMALISATION (2026-08-26) ─────────────────────────────────────────
# WHY. Trigger (b) counted OUR ALERTS against a trailing average of our alerts, i.e. it
# assumed a flat baseline of opportunity. Alert count is a function of SUPPLY, and supply is
# seasonal: the operator, on the second false fire in two days — *"we are at the tail end of
# earnings season, so gap-ups (and downs) shrink naturally"*. A flat-baseline trigger
# therefore false-fires at every earnings trough. Measured over 2026-07-30 -> 2026-08-25 the
# per-trading-day form fires 3x (08-21, 08-24, 08-25) and all three are the tape
# (docs/analysis/alert_volume_collapse_2026-08-24.md: every conversion stage inside the funnel
# was at or above its July level while the number of gapping stocks fell ~50/day -> ~20/day).
#
# THE OPERATOR'S CONSTRAINT, which is the whole design: *"i don't want to make the assumption
# that more real EPs happen during earnings season, just more gap ups (and downs) in general
# due to earnings, let's not conflate the two, I don't have any data to say if there's similar
# effect on real EPs."* So the denominator is GAP SUPPLY, which we measure, and NOTHING here
# encodes an expected EP rate, a seasonal scale factor or a per-month threshold. The trigger
# now asks "did our CONVERSION of available supply halve?" — a thin tape produces few alerts
# without tripping it, and a broken funnel still trips it on a thin tape.
#
# THE SUPPLY MEASURE: stocks whose OPEN gapped >= _LATTICE_SUPPLY_GAP_PCT above the prior
# close, restricted to the D-1 universe floors (prior close >= $5, prior-day volume >= 50k
# shares), counted per trading day from `mi_daily_closes`.
#
# WHY IT SURVIVES THE 2026-08-22 LOGGING BOUNDARY. The obvious denominator — candidates in
# `mi_ep_scan_log` — is NOT comparable across 2026-08-22: #570 made the two silent D-1
# universe floors log a row, so the scan log's distinct-ticker count jumps ~18/day to ~222/day
# (213 of the 222 rows on 2026-08-24 are `filter:universe_prev_close_too_low`, median prior
# close $1.78) purely from the logging change. `mi_daily_closes` is a different table written
# by a different job (nightly_data_pull 17:00 ET), untouched by #570, complete on both sides of
# the boundary (12.2-12.4k rows/day with an open price every day since 2026-07-06) — the
# boundary cannot reach it. It is also OUTSIDE our funnel entirely, which is the second reason
# to prefer it: a scan-log denominator moves with the #489/#490 real-time admission layer, so a
# break THERE would shrink numerator and denominator together and hide itself.
#
# THE FLOORS ARE A YARDSTICK, NOT A RULE — hardcoded here on purpose rather than imported from
# ep_detector, so a signed admission change (MIN_GAP_PCT 10.0 -> 9.0 on 2026-08-19) shows up as
# a CONVERSION MOVE instead of being silently absorbed by a denominator that moved with it. A
# yardstick that moves is not a yardstick. Nothing in this block admits, grades or sizes
# anything.
# THE LINE: this changes trigger (b)'s DENOMINATOR only. _LATTICE_HIGH_DROP_FRACTION (the
# operator-signed 50%), the flip, the revert flag and every grading/entry rule are untouched.
#
# ── #611: RECONCILED AGAINST `mi_ep_scan_log` (2026-09-01) — the two numbers measure
# DIFFERENT THINGS, neither is a bug. On 2026-09-01 the alert read "4 and 3 stocks gapping
# 10%+" for 09-01/08-31; counting DISTINCT TICKERS in `mi_ep_scan_log` with day-MAX
# `gap_pct >= 10` instead gives 42 and 52 — an apparent 10x miss. Traced end to end (prod
# SELECTs, not guessed):
#   1. The naive scan-log count never applies the $5/50k floors at all. Applying them (using
#      the scan log's OWN `prev_close`/`prev_day_volume` columns) drops 42 -> 6 and 52 -> 8 —
#      most of the "10x" is un-floored penny/micro names (e.g. GPRO prev_close $0.88, HKPD
#      $0.33) that were never in this trigger's universe to begin with.
#   2. The remaining gap is definitional, not a bug: `mi_ep_scan_log.gap_pct` is computed in
#      `ep_detector.py` as `(current_price - prev_close) / prev_close * 100` and the scanner
#      writes a fresh row EVERY SCAN TICK (dozens/ticker/day) — so a ticker's day-MAX gap_pct
#      is its PEAK live-price reading vs the prior close at any tick that ran, not the settled
#      opening print. `mi_daily_closes.open_price` IS the settled opening print. The two can
#      and do diverge: PRLD's day-max scan-tick reading was +12.3% (some tick before the bell)
#      but its actual open was BELOW the prior close (-0.9%, opening_gap_pct in
#      `mi_daily_closes`) — a live reading > 10% that resolved to a NEGATIVE opening gap.
#      CRK peaked at a +10.5% tick but opened at +9.6% — a real tick over the line the actual
#      open never reached. Of the 6 (09-01) / 8 (08-31) that pass the floors, only WETO/YEXT/
#      PXS/GDXD (4) and MOVE/WETO/SAIC (3) actually opened >= 10% — reproducing the alert
#      exactly. (GDXD never appears in the scan-log 42 at all — the two lists are not nested
#      either direction.)
#   VERDICT: `mi_daily_closes`'s settled-open measure is what this trigger is DESIGNED to use
# (see "THE SUPPLY MEASURE" above) and it reproduces correctly — nothing here changed. The fix
# is WORDING ONLY: the operator-facing message said "stocks gapping X%+ past the universe
# floors", which reads as "stocks that moved X%+ at some point" — exactly the (wrong) reading
# that produced the 42/52 comparison. It now says "opened X%+ above the prior close" and spells
# out the floor values inline, so a future reader cannot reach for the scan log's per-tick
# `gap_pct` as if it were the same measure. See tests/test_catalyst_lattice_monitor.py for the
# pinned 42->6->4 / 52->8->3 bridge with the real tickers.
_LATTICE_SUPPLY_GAP_PCT = 10.0            # open vs prior close, in percent

_LATTICE_SUPPLY_MIN_PREV_CLOSE = 5.0      # mirrors ep_detector.MIN_PREV_CLOSE as of 2026-08-26
_LATTICE_SUPPLY_MIN_PREV_VOLUME = 50_000  # mirrors ep_detector.MIN_PREV_DAY_VOLUME, same date
_LATTICE_SUPPLY_LAG_WARMUP_DAYS = 10      # extra calendar days read before the span so the
    # first day in the span has a prior-close/prior-volume row to LAG onto (covers a long
    # weekend plus a holiday). Warm-up rows are read, then filtered out of the result.

# ── #736 (2026-11-28) — trigger (b) FALSE PAGES 11-23..11-27: the YARDSTICK was wrong on
# two counts, the lattice was not (operator ruling 'Aligned': keep the lattice, fix the
# monitor). The 17:30 run recorded `high_conversion_drop` five evenings running; the 11-27
# advisor read found the lattice lowered ONE name all week. Offline replay of every weekday
# 2026-08-24..11-27: scripts/probes/_lattice_fix_1128/replay.py -> replay_out.md.
#   (DROPPED) A common-stock-only supply was built and REMOVED the same day: the replay showed
#      it makes the monitor fire MORE (it adds 09-04, 09-17, 09-29, 09-30, 10-05) because the
#      common-stock denominator falls to single digits on quiet days. Supply counts ALL tickers,
#      exactly as before #736. (Its reported-only payload/log field and the `mi_security_types`
#      join that fed it were removed 2026-11-29 — a number no decision used.)
#   1. A MARKET-WIDE GAP DAY IS NOT EP SUPPLY. 11-23: SPY opened +5.0%, QQQ +7.8%, 524 names
#      (244 common stocks) opened 10%+ — against a normal day's 5-15. One such day was ~90% of
#      the recent window's pooled supply. A day whose SPY open gap is at or above
#      `_LATTICE_MARKET_GAP_SPY_PCT` is dropped from BOTH numerator and denominator, exactly
#      the way an unmeasured day already is. ⚠ In 2026-08-03..11-27 this hits 11-23 ONLY (the
#      next-largest SPY open gap is +1.28%), so 2% is a line drawn on one observation.
#   2. A DAY THE SCAN COULD NOT SEE IS NOT A CONVERSION FAILURE. 11-27: 2,414 of 13,267
#      snapshot rows were dropped for a missing prior close (#736) — the funnel never saw
#      them, so zero alerts says nothing about grading. A day carrying an
#      `ep_candidate_parse_error` audit row reporting >= `_LATTICE_PREV_CLOSE_BREACH_MIN_ROWS`
#      rows with prev_close 0/missing is dropped from both sides the same way. (10-07, the
#      only other such day, lost 139 rows — ~1% of the universe — and is deliberately kept.)
# UP-GAPS ONLY for (1): the supply measure counts up-gaps, so only an up day inflates it.
# THE LINE: yardstick only. `_LATTICE_HIGH_DROP_FRACTION` (the operator-signed 50%), the
# windows, the flip, the revert flag, trigger (a)/(c) and every grading/entry rule are
# untouched. Every dropped day is logged and carried in the trigger payload with its reason.
_LATTICE_MARKET_GAP_SPY_PCT = 2.0             # SPY open vs prior close, percent, up only
_LATTICE_MARKET_GAP_TICKER = "SPY"
_LATTICE_PREV_CLOSE_BREACH_MIN_ROWS = 1000    # rows with prev_close 0/missing in ONE scan tick
_LATTICE_PREV_CLOSE_BREACH_EVENT = "ep_candidate_parse_error"   # ep_detector.py emitter (#635 F8)


def _lattice_supply_floors(t: dict) -> str:
    """"prior close $5+, prior-day volume 50k+ shares" — rendered FROM the trigger's own values.

    Typed as literal text until 2026-09-02. The entire reason this alert was rewritten is that
    its words must not describe a different measure than the one it computed; a floor that moves
    (the comment above already flags these as mirroring ep_detector "as of 2026-08-26") would
    have left the message confidently stating the old number. Falls back to the module constants
    for a trigger dict written before they were carried.
    """
    close = t.get("supply_min_prev_close", _LATTICE_SUPPLY_MIN_PREV_CLOSE)
    vol = t.get("supply_min_prev_volume", _LATTICE_SUPPLY_MIN_PREV_VOLUME)
    vol_txt = f"{vol / 1000:.0f}k" if vol >= 1000 else f"{vol:.0f}"
    return f"prior close ${close:.0f}+, prior-day volume {vol_txt}+ shares"


_LATTICE_SUPPLY_MIN_UNIVERSE_ROWS = 2000  # a trading day counts as MEASURED only if it has at
    # least this many rows WITH an open price. Sits below the 2,200-row liveness floor
    # nightly_data_pull is already audited against (scheduler.py expected_min_rows), so a
    # partial or open-less ingest can never masquerade as a quiet tape. Guarding on rows WITH
    # AN OPEN specifically matters: closes-without-opens would score every day as zero supply,
    # which inflates the PRIOR rate and manufactures a false fire.


def _load_must_not_miss_members() -> "list[tuple[str, str]] | None":
    """(ticker, iso-date) pairs from the #577 fixture, excluded members skipped.

    The fixture ships in the market image (docker/Dockerfile.market COPY) precisely so
    trigger (a) is alive in prod. Returns None — never [] — on import failure so the
    caller can tell 'fixture unreachable' (alert-worthy: the P1 trigger is dark) from
    'no members'."""
    try:
        from tests.fixtures.must_not_miss_eps import MUST_NOT_MISS
        return [(m.ticker, m.alert_date) for m in MUST_NOT_MISS if not m.excluded]
    except Exception as e:
        logger.warning("catalyst_lattice_monitor: must_not_miss fixture unreachable: %s", e)
        return None


def _lattice_acting_tier(live_side: "str | None", live_quality_last: "str | None",
                         shadow_tier_last: "str | None") -> "str | None":
    """The tier the LIVE system ACTED on for a row — decided by the row's own live_side
    stamp, never by its date ('llm' rows predate the flip or ran with the flag off)."""
    if live_side == "lattice":
        return shadow_tier_last
    return live_quality_last


def _evaluate_lattice_high_drop(recent_avg: float, prior_avg: float) -> "dict[str, Any] | None":
    """Trigger (b), pure: fire when the recent per-trading-day HIGH average has fallen
    MORE than 50% vs the prior average. prior_avg == 0 never fires (nothing to fall from —
    a cold lane is trigger (c)'s job)."""
    if prior_avg > 0 and recent_avg < _LATTICE_HIGH_DROP_FRACTION * prior_avg:
        return {"recent_avg": round(recent_avg, 3), "prior_avg": round(prior_avg, 3),
                "drop_pct": round(100.0 * (1 - recent_avg / prior_avg), 1)}
    return None


def _lattice_trading_days(end_day: date, n_calendar: int) -> "list[date]":
    """The trading days inside the n_calendar-day window ENDING at end_day (inclusive)."""
    return [end_day - timedelta(days=i) for i in range(n_calendar)
            if _is_trading_day(end_day - timedelta(days=i))]


async def _lattice_flip_date(c) -> "tuple[date, str]":
    """The date the catalyst-tier lattice began ACTING — for era-scoping trigger (b), never a
    hardcoded constant when a DB-recorded signal is available. Returns (date, source); source
    is carried into the trigger payload / audit row so a misfire stays debuggable. Tried in
    order, each wrapped so a query failure falls through rather than raising:

    1. `mi_safeguard_state.last_transition_at` for ('catalyst_tier_lattice', 'global',
       state='on') — the administrative record of the toggle's own transition, when one was
       ever explicitly written (converted to an ET date, per the codebase AT TIME ZONE rule).
       In prod as shipped the flip went live via the `default=True` code default
       (ep_detector.py ~3196), not an explicit toggle write, so this row commonly does not
       exist — that is an EXPECTED miss, not an error, and falls through to source 2 rather
       than logging. ⚠ Caller-visible consequence: `set_safeguard_state` bumps
       `last_transition_at` on EVERY write, so a future revert-then-restore cycle (the exact
       mechanism this monitor's own alert offers) moves this date FORWARD to the restore, not
       the original flip — the era boundary becomes "the restore", the `_LATTICE_MIN_POST_
       FLIP_TRADING_DAYS` floor re-arms for a week, and trigger (b) goes quiet again for that
       week. Correct if the restore is treated as a fresh era (thin new data, same as after
       the original flip); worth a human glance if it lands during exactly that week.
    2. `MIN(scan_date)` from `mi_catalyst_tier_shadow` where `live_side = 'lattice'` — the
       earliest date the lattice is RECORDED as the acting side: the acting record itself,
       the same per-row stamp `_lattice_acting_tier` already trusts over any date guess
       ("never by its date" — this reuses that exact instinct for the era boundary too).
    3. `_LATTICE_FLIP_DATE_FALLBACK` — hardcoded, documented, last resort only (both DB
       signals unavailable)."""
    try:
        row = await c.fetchrow(
            "SELECT (last_transition_at AT TIME ZONE 'America/New_York')::date AS flip_date "
            "FROM mi_safeguard_state WHERE safeguard = 'catalyst_tier_lattice' "
            "AND account_mode = 'global' AND state = 'on'")
        if row is not None and row["flip_date"] is not None:
            return (row["flip_date"], "safeguard_state")
    except Exception as e:
        logger.warning("catalyst_lattice_monitor: flip-date safeguard_state read failed: %s", e)

    try:
        row = await c.fetchrow(
            "SELECT MIN(scan_date) AS flip_date FROM mi_catalyst_tier_shadow "
            "WHERE live_side = 'lattice'")
        if row is not None and row["flip_date"] is not None:
            return (row["flip_date"], "shadow_acting_record")
    except Exception as e:
        logger.warning("catalyst_lattice_monitor: flip-date shadow-table read failed: %s", e)

    return (_LATTICE_FLIP_DATE_FALLBACK, "hardcoded_fallback")


def _lattice_era_windows(day: date, flip_date: date) -> "tuple[list[date], list[date], bool]":
    """Trigger (b)'s two comparison windows, ERA-SCOPED to `flip_date` (2026-08-24 fix). Same
    two calendar-day buckets as before the fix (the last `_LATTICE_RECENT_DAYS` days = the
    'recent' bucket, the following `_LATTICE_PRIOR_DAYS` days back = the 'prior' bucket).
    Returns `(recent, prior, scoped)` — `scoped` tells the caller whether era-filtering
    actually applied, so it (and ONLY it) knows whether the post-flip minimum-days floor is
    relevant; the floor exists to stop a partial post-flip week from being judged and has no
    business constraining a steady-state rolling comparison (see below).

    SELF-HEALING, EXPLICIT: if `flip_date` is AT OR BEFORE the start of the whole
    `_LATTICE_RECENT_DAYS + _LATTICE_PRIOR_DAYS`-day lookback span, every day in both buckets
    is already post-flip and there is nothing to scope — return them UNFILTERED
    (`scoped=False`), byte-identical to the pre-fix windows. This is a real branch, not a
    filter that happens to degrade into one: a naive 'keep recent >= flip, keep prior < flip'
    filter looks like it self-heals but does NOT — once the flip ages past the whole span,
    EVERY prior-bucket day is >= flip_date (chronologically after a now-old flip), so a plain
    `< flip_date` filter empties the prior bucket and PERMANENTLY silences trigger (b) after
    that point. Caught by test_era_windows_self_heal_once_flip_is_outside_the_lookback_span
    before shipping. `scoped=False` ALSO matters for the floor: without it, a normal NYSE
    holiday week (`_lattice_trading_days(day, 7)` returns 4, not 5, ~9-10x/yr) would trip the
    post-flip floor forever, long after the flip stopped being relevant — the floor must only
    gate an ACTUAL partial post-flip window, never a routine short trading week.

    Otherwise (`scoped=True` — the flip is inside the lookback span, the only case that
    actually needs scoping) 'recent' keeps only trading days ON OR AFTER the flip and 'prior'
    keeps only trading days STRICTLY BEFORE it; a day on the wrong side of the flip for its
    ORIGINAL bucket is DROPPED, not moved to the other bucket. During the weeks the flip sits
    inside the window this can leave a handful of days counted in neither average — a narrow,
    temporary gap, never a full window. Whether dropping them makes trigger (b) MORE or LESS
    likely to fire depends on whether those specific days sat above or below the prior mean
    (in the incident this fixes they were collapsed/low, so excluding them from `prior` raises
    `prior_avg` and makes the drop easier to detect — but a dropped HIGH day would cut the
    other way); what it can never do, either direction, is compare a day against the wrong
    era, which is the actual bug this fixes."""
    recent_all = _lattice_trading_days(day, _LATTICE_RECENT_DAYS)
    prior_all = [d for d in _lattice_trading_days(day, _LATTICE_RECENT_DAYS + _LATTICE_PRIOR_DAYS)
                 if d not in set(recent_all)]
    window_start = day - timedelta(days=_LATTICE_RECENT_DAYS + _LATTICE_PRIOR_DAYS - 1)
    if flip_date <= window_start:
        return recent_all, prior_all, False
    recent = [d for d in recent_all if d >= flip_date]
    prior = [d for d in prior_all if d < flip_date]
    return recent, prior, True


async def _lattice_supply_read(c, span_start: date, span_end: date
                               ) -> "tuple[dict[date, int], dict[date, float | None]]":
    """Trigger (b)'s DENOMINATOR plus the index gap that decides whether a day is judged at
    all — ONE query. Returns `(supply_by_date, market_gap_by_date)`.

    `supply_by_date`: per trading day, how many tickers (ALL of them — funds included, exactly
    as before #736) actually gapped past the D-1 universe floors — the tape's offer, measured,
    never assumed (see the block above `_LATTICE_SUPPLY_GAP_PCT` for why this measure and why
    it survives the 2026-08-22 scan-log logging boundary). Contains ONLY days whose
    `mi_daily_closes` ingest is complete enough to trust (>= `_LATTICE_SUPPLY_MIN_UNIVERSE_ROWS`
    rows carrying an open price). A day that is ABSENT is 'not measured' — the caller MUST drop
    it from both the numerator and the denominator, never read it as zero supply.

    `market_gap_by_date`: SPY's open vs its prior close, percent, for the same measured days;
    None when SPY has no usable row that day (the day is then judged normally — an unknown
    index gap is not evidence of a market-wide gap — and the caller logs it).

    ⚠ No security-type join: SPY is an ETF, and any type filter on these rows would remove the
    very row the index gap is read from and shrink `rows_with_open`, the ingest-completeness
    guard.

    `({}, {})` on any query failure: trigger (b) then has no denominator and stays silent,
    which is the correct failure direction for a monitor that would otherwise print revert SQL
    for a trading change.

    Read-only, one query, ~47 calendar days x ~12.3k rows; `mi_daily_closes` is keyed
    PRIMARY KEY (trade_date, ticker) so the span is an index range scan.

    Inline SQL on the caller's connection, not a `db.py` helper, deliberately: it matches the
    rest of this monitor (`_lattice_flip_date`, the alert-count query) and keeps the whole
    trigger-(b) read in one place."""
    try:
        rows = await c.fetch(
            """
            WITH b AS (
                SELECT trade_date, ticker, open_price,
                       lag(close)  OVER (PARTITION BY ticker ORDER BY trade_date) AS prev_close,
                       lag(volume) OVER (PARTITION BY ticker ORDER BY trade_date) AS prev_volume
                FROM mi_daily_closes
                WHERE trade_date >= $1 AND trade_date <= $2
            )
            SELECT trade_date,
                   count(*) FILTER (WHERE open_price IS NOT NULL) AS rows_with_open,
                   count(*) FILTER (
                       WHERE open_price IS NOT NULL
                         AND prev_close >= $4
                         AND prev_volume >= $5
                         -- NULLIF, not a `prev_close > 0` companion clause: Postgres may
                         -- evaluate AND arms in any order, so a zero prior close (a bad
                         -- tick) could reach the division and raise. NULL simply fails the
                         -- comparison, which is the behaviour we want.
                         AND (open_price - prev_close) / NULLIF(prev_close, 0) * 100.0 >= $6
                   ) AS supply,
                   max((open_price - prev_close) / NULLIF(prev_close, 0) * 100.0)
                       FILTER (WHERE b.ticker = $7) AS market_gap_pct
            FROM b
            WHERE trade_date >= $3
            GROUP BY trade_date
            """,
            span_start - timedelta(days=_LATTICE_SUPPLY_LAG_WARMUP_DAYS), span_end, span_start,
            _LATTICE_SUPPLY_MIN_PREV_CLOSE, _LATTICE_SUPPLY_MIN_PREV_VOLUME,
            _LATTICE_SUPPLY_GAP_PCT, _LATTICE_MARKET_GAP_TICKER)
    except Exception as e:
        logger.warning("catalyst_lattice_monitor: supply read failed: %s", e)
        return {}, {}
    measured = [r for r in rows
                if int(r["rows_with_open"] or 0) >= _LATTICE_SUPPLY_MIN_UNIVERSE_ROWS]
    supply = {r["trade_date"]: int(r["supply"]) for r in measured}
    gaps: "dict[date, float | None]" = {}
    for r in measured:
        g = r.get("market_gap_pct")   # .get: asyncpg Record and the test fakes both carry it
        gaps[r["trade_date"]] = float(g) if g is not None else None
    return supply, gaps


async def _lattice_prev_close_breach_days(c, span_start: date, span_end: date
                                          ) -> "dict[date, int] | None":
    """#736: per ET date, the most rows any ONE scan tick dropped for a missing prior close —
    every day that has such an audit row, large or small. Whether a day is big enough to leave
    trigger (b) is decided in ONE place, `_lattice_b_excluded_days`
    (`_LATTICE_PREV_CLOSE_BREACH_MIN_ROWS`), never here. Read from the
    `ep_candidate_parse_error` audit rows the scan itself writes (ep_detector.py, #635 F8).

    The count is parsed from the row's SUMMARY ("... N with prev_close 0/missing ..."), not
    cast out of the JSON detail: `substring` returns NULL on a row that does not match and the
    row simply drops out, where one malformed detail would raise and fail the whole read. The
    MAX over the day's ticks, never a sum — every tick re-reads the same universe.

    ⚠ Worst-tick test, deliberately left as is: ONE tick at >= the threshold drops the whole
    day, even if the other ticks saw the tape. That errs toward silence (a day not judged),
    the safe direction for a monitor that would otherwise print revert SQL for a trading
    change. Both real days (10-07, 11-27) breached on every tick.

    None = COULD NOT READ (never {}), so the caller can tell 'no such day' from 'unknown' and
    say which in the trigger payload."""
    try:
        rows = await c.fetch(
            """
            SELECT (created_at AT TIME ZONE 'America/New_York')::date AS d,
                   max(substring(summary from '(\\d+) with prev_close 0/missing')::int)
                       AS n_missing
            FROM mi_audit_log
            WHERE event_type = $1
              AND created_at >= ($2::date)::timestamp AT TIME ZONE 'America/New_York'
              AND created_at <  ($3::date + 1)::timestamp AT TIME ZONE 'America/New_York'
            GROUP BY 1
            """,
            _LATTICE_PREV_CLOSE_BREACH_EVENT, span_start, span_end)
    except Exception as e:
        logger.warning("catalyst_lattice_monitor: prev-close breach-day read failed: %s", e)
        return None
    return {r["d"]: int(r["n_missing"]) for r in rows if r["n_missing"] is not None}


def _lattice_b_excluded_days(days, market_gap_by_date: "dict[date, float | None]",
                             breach_by_date: "dict[date, int] | None"
                             ) -> "dict[date, dict[str, Any]]":
    """#736, pure: which of trigger (b)'s window days are NOT JUDGED, and why. A day here
    leaves BOTH the numerator and the denominator, the way an unmeasured day already does.
    {day: {"date", "reason", <the number that decided it>}} — the same dict goes to the log
    and into the trigger payload, so a dropped day is never silent. A day matching both rules
    is reported as the market-wide gap (the larger distortion). BOTH thresholds are applied
    here and only here (`breach_by_date` carries every day's count, small ones included)."""
    out: "dict[date, dict[str, Any]]" = {}
    for d in sorted(days):
        gap = market_gap_by_date.get(d)
        n_missing = (breach_by_date or {}).get(d)
        if gap is not None and gap >= _LATTICE_MARKET_GAP_SPY_PCT:
            out[d] = {"date": d.isoformat(), "reason": "market_wide_gap",
                      "spy_open_gap_pct": round(gap, 2)}
        elif n_missing is not None and n_missing >= _LATTICE_PREV_CLOSE_BREACH_MIN_ROWS:
            out[d] = {"date": d.isoformat(), "reason": "scan_prev_close_missing",
                      "rows_missing_prev_close": int(n_missing)}
    return out


def _lattice_b_judge_days(recent_m: "list[date]", prior_m: "list[date]",
                          market_gap_by_date: "dict[date, float | None]",
                          breach_by_date: "dict[date, int] | None"
                          ) -> "tuple[list[date], list[date], dict[str, list], bool]":
    """#736: trigger (b)'s MEASURED window days minus the days not judged
    (`_lattice_b_excluded_days`). Returns `(recent_judged, prior_judged, excluded_payload,
    emptied_by_exclusion)`; `emptied_by_exclusion` = the exclusions themselves left a window
    with no day. Logs the judged/dropped line EVERY run, fired or not — the positive record
    that the exclusions are live (silence alone cannot show that). `breach_by_date` None = the
    breach read failed: nothing is dropped for that reason, and the line says so."""
    days = recent_m + prior_m
    excluded = _lattice_b_excluded_days(days, market_gap_by_date, breach_by_date)
    no_index_gap = sorted(d.isoformat() for d in days if market_gap_by_date.get(d) is None)
    payload = {"recent": [excluded[d] for d in sorted(recent_m) if d in excluded],
               "prior": [excluded[d] for d in sorted(prior_m) if d in excluded]}
    recent_j = [d for d in recent_m if d not in excluded]
    prior_j = [d for d in prior_m if d not in excluded]
    logger.info(
        "catalyst_lattice_monitor: trigger (b) judged %d recent + %d prior "
        "day(s); dropped from both sides: %s%s%s",
        len(recent_j), len(prior_j),
        "; ".join(_lattice_excluded_day_text(e) for e in excluded.values()) or "none",
        (f"; no {_LATTICE_MARKET_GAP_TICKER} open gap readable for "
         f"{', '.join(no_index_gap)} (judged normally)" if no_index_gap else ""),
        ("; prev-close breach days UNREADABLE (none dropped for that)"
         if breach_by_date is None else ""))
    emptied = bool((recent_m and not recent_j) or (prior_m and not prior_j))
    return recent_j, prior_j, payload, emptied


def _lattice_excluded_day_text(e: dict) -> str:
    """One dropped day, in plain words, for the log line and the operator message."""
    if e.get("reason") == "market_wide_gap":
        return (f"{e['date']} (the whole market gapped: SPY opened "
                f"{e['spy_open_gap_pct']:+.1f}%)")
    return (f"{e['date']} (the scan was missing the prior close on "
            f"{e.get('rows_missing_prev_close', '?')} tickers)")


def _lattice_per_100(alerts: int, supply: int) -> float:
    """HIGH alerts per 100 gapping stocks — the rate in a unit a human can hold."""
    return round(100.0 * alerts / supply, 1) if supply else 0.0


# ── #666 (2026-09-19) — trigger (b) STOPS CORRELATING, STARTS COUNTING ───────────────────
#
# WHY. Trigger (b) fired 2026-09-15 at p=0.086 (a coin does this 1 time in 12) and printed
# revert SQL for the catalyst-tier lattice anyway — a RATE comparison, never a named case.
# Operator: "Don't revert, keep monitoring but make monitor more precise." The monitor
# already holds the data to be precise: `mi_catalyst_tier_shadow` stamps which side ACTED
# per ticker-day and `mi_ep_scan_log` carries the score that resulted — so for every name
# the lattice actually moved, the monitor can say EXACTLY whether that move crossed the
# alert bar, by ticker and date, instead of inferring anything from a ratio.
#
# THE LINE: this changes what the monitor MEASURES AND SAYS, never the 50% threshold, the
# flip, the lattice's own behaviour or any grading rule — same boundary the 2026-08-24 and
# 2026-08-26 fixes to this same trigger drew.


def _lattice_b_unknown_qualifies(unknown_info: "dict[str, Any] | None") -> bool:
    """#666 half (b): is the prevented-count QUALIFIED enough to prescribe a revert?

    Returns False — i.e. withhold the SQL — when the unknown-share could not be read at all, or
    when a MAJORITY of the decisions in this window rested on an `unknown` forward-guidance read.
    The reasoning the operator asked for: a prevented-count built mostly out of decisions the
    check made without its input is not evidence the lattice is working, and prescribing a live
    revert off it is the same accusation-on-thin-grounds this task exists to stop.

    ⚠ A query FAILURE returns False, matching `_lattice_prevented_alerts`'s contract that
    'could not check' must never read as 'checked and fine'. Zero decisions also returns False:
    if it changed nothing, it cannot account for a shortfall, so the SQL stays withheld."""
    if not unknown_info or unknown_info.get("n") in (None, 0):
        return False
    share = unknown_info.get("share")
    return share is not None and share <= 0.5


def _lattice_b_accounts_for_shortfall(prevented_count: int, shortfall: float) -> bool:
    """Do the NAMED, counted prevented alerts fully explain trigger (b)'s reported shortfall?

    `shortfall` = the HIGH alerts the recent window would have needed, at the PRIOR
    conversion rate, to not trip the 50% bar, minus what it actually produced — i.e. how many
    alerts are "missing". `prevented_count` is real: alerts `_lattice_prevented_alerts`
    identified BY TICKER AND DATE as ones the fact-check itself stopped. When the named count
    covers the whole shortfall, the drop is explained by the fact-check doing its intended
    job (nothing to revert). When it does not, the fact-check is NOT shown to be the cause of
    most of the drop — pointing a revert at it would not be grounded in the evidence, only in
    the correlation. `shortfall <= 0` has nothing to explain (trivially accounted for)."""
    return shortfall <= 0 or prevented_count >= shortfall


# ⚠ ONE DEFINITION OF "A DECISION THE FACT-CHECK ACTUALLY MADE" (2026-09-21 simplify review).
# `_lattice_prevented_alerts` (half a, the named count) and `_lattice_unknown_share` (half b, the
# share decided on an absence) are ANDed at the trigger as if they describe one population — and
# they did, by hand-copied SQL in two places. `_lattice_unknown_share`'s docstring even ASSERTS
# "same attribution as `_lattice_prevented_alerts`" with nothing enforcing it. Narrowing one copy
# later would silently decouple the two halves: the derive-the-population failure this repo keeps
# paying for. The two queries stay SEPARATE on purpose — half (a) INNER JOINs `mi_ep_scan_log` to
# confirm the verdict was actually scored, and folding them would widen half (b)'s population —
# but the shared half of the predicate now has exactly one source.
_LATTICE_DECISION_PREDICATE = (
    "sh.live_side = 'lattice' AND sh.shadow_tier_last IS DISTINCT FROM sh.live_quality_last"
)


async def _lattice_unknown_share(c, window_days: "list[date]") -> "dict[str, Any]":
    """Half (b) of #666's DoD: of the decisions the fact-check ACTUALLY MADE in this window, what
    share turned on an `unknown` input rather than on evidence.

    WHY THIS HALF EXISTS, and it is the half that answers his actual question. He asked (2026-09-15)
    *"is the fact checking good or bad? Help us decide."* Half (a) — the named prevented count —
    says what the fact-check DID. It cannot say whether it was ENTITLED to. A demotion made because
    the forward-guidance read came back `unknown` is not a fact-check finding anything; it is the
    monitor acting on an absence. Measured by hand on 2026-09-15 over the game_changer cases since
    2026-08-22: the read was `forward` on 4, `unknown` on 4 and `mixed_fwd` on 1 — **~44% of the
    cases that mattered were decided on information the check did not have.**

    ⚠ POPULATION — the decisions, NOT every row it looked at. Same attribution as
    `_lattice_prevented_alerts`: `live_side='lattice'` AND the lattice verdict differs from the raw
    LLM grade. A row where the fact-check agreed with the LLM changed nothing and is not a decision
    it "turned on" anything. Widening this to every shadow row would dilute the share with rows the
    check never acted on — the wrong-population error this whole task exists to stop.

    ⚠ `expct_looking` IS NULLABLE, and NULL is not `'unknown'`. NULL means the column was never
    written for that row (an older row, or a path that skipped the expectation read); `'unknown'`
    means the read RAN and came back empty-handed. They are different failures and are counted
    apart, because folding NULL into `unknown` would inflate the share with rows that never asked
    the question. `n` is the decisions with a readable value; `unwritten` is reported beside it.

    Returns {"n": int, "unknown": int, "share": float|None, "unwritten": int, "by_value": {...}}.
    On any query failure every count is None — never 0 — so the caller can tell "checked, found
    none" from "could not check", the same contract `_lattice_prevented_alerts` keeps.

    ⚠ THE TWO DEFENSIVE SQL CONSTRUCTS HERE HAVE NEVER FIRED, MEASURED 2026-09-21 — and that is
    recorded because the shipping commit claimed only "checked against prod by hand", which is a
    stated gap rather than a measured one. Both were mutated out and run against prod over all
    148 `live_side='lattice'` rows in the table's history (2026-08-24 onward):
      · `IS DISTINCT FROM` -> `<>`              : 12 decisions before, 12 after. ZERO rows have a
        NULL on either side, so the NULL-safe compare changes nothing today.
      · `COALESCE(..., '(unwritten)')` -> bare  : same four buckets. `expct_looking` is written on
        every lattice row so far, so `unwritten` is 0 and the bucket never appears.
    All three columns ARE schema-nullable, so neither construct is dead by schema — they are
    insurance against a case the column permits and the writer has not yet produced. Do not read
    the green as "covered": no test and no production row currently discriminates either one.
    The live reading itself, same run: 12 decisions, 6 on `unknown` — 50%, against the ~44% the
    operator measured by hand on 2026-09-15."""
    if not window_days:
        return {"n": 0, "unknown": 0, "share": None, "unwritten": 0, "by_value": {}}
    try:
        rows = await c.fetch(
            """
            SELECT COALESCE(sh.expct_looking, '(unwritten)') AS looking, COUNT(*) AS n
              FROM mi_catalyst_tier_shadow sh
             WHERE sh.scan_date = ANY($1::date[])
               AND """ + _LATTICE_DECISION_PREDICATE + """
             GROUP BY 1
            """,
            list(window_days),
        )
        # ⚠ SHAPED INSIDE THE TRY ON PURPOSE. The first draft built `by_value` after it, and a
        # row missing the `looking` key raised KeyError straight out of a function whose whole
        # contract is that it cannot break the monitor. This module's rule is that a read failure
        # returns None and the caller withholds — never that it takes the nightly page down.
        by_value = {r["looking"]: int(r["n"]) for r in rows}
    except Exception:
        logger.exception("lattice monitor: unknown-share read failed (#666 half b)")
        return {"n": None, "unknown": None, "share": None, "unwritten": None, "by_value": {}}
    unwritten = by_value.pop("(unwritten)", 0)
    n = sum(by_value.values())
    unknown = by_value.get("unknown", 0)
    return {"n": n, "unknown": unknown, "unwritten": unwritten, "by_value": by_value,
            "share": (unknown / n) if n else None}


async def _lattice_prevented_alerts(c, window_days: "list[date]") -> "dict[str, Any]":
    """Named, counted alerts the fact-check ACTUALLY prevented inside `window_days` — never
    inferred from a rate (#666, 2026-09-19). Reconstructs, from real recorded rows alone,
    what the PRESENTED score would have been had the RAW LLM grade acted instead of the
    lattice's — the same per-name recompute the operator did by hand 2026-09-15 (FEIM 58.8 ->
    71.3, SMMT 55.0 -> 67.5), generalised and run every night instead of once by hand.

    ATTRIBUTION, deliberately tight (advisor review, 2026-09-19): a row counts only when BOTH
    (a) `mi_catalyst_tier_shadow` says the LATTICE was the acting side for that ticker/day and
    its verdict (`shadow_tier_last`) differs from the raw LLM grade (`live_quality_last`), AND
    (b) the LAST `mi_ep_scan_log` tick that day actually scored that same lattice verdict
    (`catalyst_quality == shadow_tier_last`) — never scan_log's own raw/acted pair alone,
    which can also move for reasons that have nothing to do with the fact-check (the M&A /
    sector-momentum / prose-downgrade overrides live in `ep_detector.py`, not here; a row
    those touch AFTER the lattice fails this check and is never pinned on the fact-check). A
    row that fails either check, or is missing a score-reconstruction input, is UNCOUNTABLE —
    added to that bucket, never guessed into either count.

    THE RECOMPUTE, using only what the row already recorded: `score_breakdown` carries every
    RAW axis point EXCEPT the catalyst axis under the OTHER grade — swap that in
    (`ep_rubric.SCORE_WEIGHTS["catalyst"]["points"]`), re-apply the conviction floor
    (`resolve_conviction_floor`, since a demotion can also drop a game_changer+gap>=10 floor),
    and scale by the REGIME MULTIPLIER — the one unknown a row doesn't carry directly, backed
    out from its own recorded `ep_score` (presented) and `score_breakdown` (raw, acted) by
    inverting `apply_output_scale`, then reused forward for the counterfactual (same function,
    both directions — never a re-derivation of its formula). Restricted to
    `score_side == 'separation'` (the live rubric); the legacy table's catalyst points and
    floor differ and are not reconstructed here.

    PREVENTED: the counterfactual (raw LLM grade) would have cleared `ep_bar` and the acted
    score did not. CAUSED: the reverse — the fact-check made an alert fire that would not
    otherwise have. Returns {"prevented": [...], "caused": [...], "uncountable": <int>}, each
    entry {"ticker", "scan_date", "acted_score", "counterfactual_score", "ep_bar",
    "acted_grade", "raw_grade"}. Read-only. On any query failure: everything empty and
    `uncountable=None` (never 0 — the caller can tell 'checked, found nothing' from 'could not
    check'); either way the shortfall stays unaccounted for and the revert SQL stays withheld
    — the conservative failure direction for a check that gates a revert prescription."""
    if not window_days:
        return {"prevented": [], "caused": [], "uncountable": 0}
    try:
        rows = await c.fetch(
            """
            WITH last_scan AS (
                SELECT DISTINCT ON (scan_date, ticker) scan_date, ticker, gap_pct, ep_score,
                       ep_bar, score_breakdown, score_side, catalyst_quality
                FROM mi_ep_scan_log
                WHERE scan_date = ANY($1::date[])
                ORDER BY scan_date, ticker, scan_time_et DESC
            )
            SELECT sh.scan_date, sh.ticker, sh.live_quality_last, sh.shadow_tier_last,
                   ls.gap_pct, ls.ep_score, ls.ep_bar, ls.score_breakdown, ls.score_side,
                   ls.catalyst_quality AS acted_catalyst_quality
            FROM mi_catalyst_tier_shadow sh
            JOIN last_scan ls ON ls.scan_date = sh.scan_date AND ls.ticker = sh.ticker
            WHERE sh.scan_date = ANY($1::date[]) AND """ + _LATTICE_DECISION_PREDICATE + """
            """,
            list(window_days))
    except Exception as e:
        logger.warning("catalyst_lattice_monitor: prevented-alert read failed: %s", e)
        return {"prevented": [], "caused": [], "uncountable": None}

    from agents.market_intelligence.ep_rubric import (
        SCORE_WEIGHTS as _epw, resolve_conviction_floor as _floor_fn, apply_output_scale,
        OUTPUT_SCALE_BY_VERSION as _scale_by_ver, scale_version_from_stamp as _ver_of_bar,
        CURRENT_SCALE_VERSION as _cur_ver, SCALE_V2 as _v2,
        SCALE_V3_SWITCH_DATE as _switch_date)
    _cat_pts = _epw["catalyst"]["points"]
    _cat_default = _epw["catalyst"]["default"]
    _floor_rules = _epw["conviction_floor"]["rules"]

    out: "dict[str, Any]" = {"prevented": [], "caused": [], "uncountable": 0}
    for r in rows:
        acted_cq = r.get("shadow_tier_last")
        raw_cq = r.get("live_quality_last")
        breakdown = r.get("score_breakdown")
        # `score_breakdown` is JSONB; the pool's registered codec (db.py `_init_conn`) decodes
        # it to a dict on every connection this module uses, but a raw string is cheap
        # insurance against a connection that somehow lacks the codec rather than a crash.
        if isinstance(breakdown, str):
            try:
                breakdown = json.loads(breakdown)
            except (TypeError, ValueError):   # narrow — a malformed string, never a swallow
                breakdown = None
        gap_pct = r.get("gap_pct")
        ep_score = r.get("ep_score")
        ep_bar = r.get("ep_bar")
        if (r.get("score_side") != "separation" or not breakdown or gap_pct is None
                or ep_score is None or ep_bar is None or acted_cq is None or raw_cq is None
                or r.get("acted_catalyst_quality") != acted_cq):
            out["uncountable"] += 1
            continue
        # THE ROW'S OWN SCALE, from the bar it was stamped with (40 = no rescale, 65 =
        # 1.25x+15, 50 = 1.25x) — never the current table's: this window spans a scale
        # switch, and inverting an old row with today's transform backs out a wrong regime
        # multiplier. A separation-side row whose bar names no known scale is read by its
        # date: before the 0-100 switch the only presented separation scale was version 2,
        # from it today's (an undated row: today's — what this function did before).
        _ver = _ver_of_bar(ep_bar, "separation")
        if _ver not in _scale_by_ver:
            _d = r.get("scan_date")
            _ver = _v2 if (_d is not None and _d < _switch_date) else _cur_ver
        _scale = _scale_by_ver[_ver]
        try:
            other_raw_sum = sum(v for k, v in breakdown.items()
                                 if k not in ("catalyst", "conviction_floor"))

            def _raw_for(cq: str) -> float:
                cat_pts = _cat_pts.get(cq, _cat_default)
                before_floor = other_raw_sum + cat_pts
                floor = _floor_fn(gap_pct, cq, _floor_rules)
                return before_floor if floor is None else max(before_floor, floor)

            raw_acted = _raw_for(acted_cq)
            if not raw_acted:
                out["uncountable"] += 1
                continue
            final_acted = (round((ep_score - _scale["offset"]) / _scale["mult"], 1)
                           if _scale else ep_score)
            regime_mult = final_acted / raw_acted
            raw_other = _raw_for(raw_cq)
            final_other = round(raw_other * regime_mult, 1)
            presented_other = (apply_output_scale(final_other, _scale) if _scale
                               else round(final_other, 1))
        except Exception as e:
            logger.warning("catalyst_lattice_monitor: prevented-alert recompute failed for "
                           "%s %s: %s", r.get("ticker"), r.get("scan_date"), e)
            out["uncountable"] += 1
            continue

        entry = {"ticker": r["ticker"], "scan_date": r["scan_date"].isoformat(),
                 "acted_score": ep_score, "counterfactual_score": round(presented_other, 1),
                 "ep_bar": ep_bar, "acted_grade": acted_cq, "raw_grade": raw_cq}
        if presented_other >= ep_bar > ep_score:
            out["prevented"].append(entry)
        elif ep_score >= ep_bar > presented_other:
            out["caused"].append(entry)
    return out


async def run_catalyst_lattice_monitor(conn=None, today=None) -> "dict[str, Any]":
    """#533 flip monitor — see the block comment above. Returns {"enabled", "today",
    "triggers", "errors", "spoke"}; never raises (each trigger isolated). Silent when
    healthy; stands down entirely when the revert flag is OFF."""
    from agents.market_intelligence.db import get_pool as _gp, get_runtime_toggle, \
        log_audit_event as _log

    out: "dict[str, Any]" = {"enabled": True, "today": None, "triggers": [], "errors": [],
                             "spoke": False}
    try:
        out["enabled"] = bool(await get_runtime_toggle(*_LATTICE_TOGGLE, default=True))
    except Exception as e:  # toggle read is internally fail-open; belt and braces
        logger.warning("catalyst_lattice_monitor: toggle read failed: %s", e)
        out["errors"].append({"toggle": str(e)})
    if not out["enabled"]:
        return out

    async def _run(c) -> "dict[str, Any]":
        day = today or et_today()
        out["today"] = day.isoformat()
        # #638 SECOND PASS (2026-09-10, cleanup review). Every date ANY fired trigger implicates.
        # The inertness check was computed inside trigger (c) only, so (a) or (b) firing alone left
        # `lattice_inert` unset and printed the revert SQL with NO check at all — and (a) is the
        # worse case, because `_lattice_acting_tier` returns the raw LLM grade whenever
        # `live_side != "lattice"`, so (a) could name the lattice for a miss it was never in the
        # path of. The verdict now belongs to the announce block, which all three triggers share.
        _implicated: list = []

        # ── trigger (a): P1 — a must-not-miss member graded routine by the acting side ──
        members = _load_must_not_miss_members()
        if members is None:
            # The P1 trigger is DARK — itself alert-worthy, never silent. Deduped 3 days.
            out["errors"].append({"fixture": "unreachable"})
            try:
                already = await c.fetchrow(
                    "SELECT 1 FROM mi_audit_log WHERE event_type = 'catalyst_lattice_monitor_error' "
                    "AND created_at > NOW() - make_interval(days => $1) LIMIT 1",
                    _LATTICE_FIXTURE_WARN_DEDUPE_DAYS)
                await _log("catalyst_lattice_monitor_error",
                           "must_not_miss fixture unreachable — P1 trigger (a) is DARK",
                           json.dumps({"today": day.isoformat()}))
                if not already:
                    from agents.market_intelligence.briefing import send_telegram_message
                    await send_telegram_message(
                        "🟠 *CATALYST TIER MONITOR* — the must-not-miss fixture cannot be "
                        "loaded, so revert trigger (a) — a real EP graded routine — is "
                        "DARK. Check the market image ships "
                        "`tests/fixtures/must_not_miss_eps.py` (docker/Dockerfile.market).")
            except Exception as e:
                logger.warning("catalyst_lattice_monitor: fixture-dark warning failed: %s", e)
                out["errors"].append({"fixture_warn": str(e)})
        else:
            try:
                pairs = {(t, d) for t, d in members}
                rows = await c.fetch(
                    "SELECT scan_date, ticker, live_quality_last, shadow_tier_last, live_side "
                    "FROM mi_catalyst_tier_shadow WHERE ticker = ANY($1::text[])",
                    sorted({t for t, _ in pairs}))
                for r in rows:
                    key = (r["ticker"], r["scan_date"].isoformat())
                    if key not in pairs:
                        continue
                    acting = _lattice_acting_tier(
                        r["live_side"], r["live_quality_last"], r["shadow_tier_last"])
                    if acting != "routine":
                        continue
                    # announce once per member EVER (the dead-column idiom)
                    summary_key = f"{key[0]} {key[1]}"
                    already = await c.fetchrow(
                        "SELECT 1 FROM mi_audit_log WHERE event_type = 'catalyst_lattice_p1_miss' "
                        "AND summary LIKE $1 LIMIT 1", summary_key + "%")
                    if already:
                        continue
                    _implicated.append(r["scan_date"])
                    out["triggers"].append({
                        "kind": "p1_member_routine", "ticker": key[0], "date": key[1],
                        "live_side": r["live_side"],
                        "llm_grade": r["live_quality_last"],
                        "lattice_tier": r["shadow_tier_last"]})
            except Exception as e:
                logger.warning("catalyst_lattice_monitor: P1 member check failed: %s", e)
                out["errors"].append({"p1": str(e)})

        # ── per-date alert counts feed triggers (b) and (c) — one query ──────────────
        by_date: "dict[date, tuple[int, int]]" = {}
        try:
            span_start = day - timedelta(days=_LATTICE_RECENT_DAYS + _LATTICE_PRIOR_DAYS - 1)
            arows = await c.fetch(
                f"SELECT alert_date, COUNT(*) AS n, "
                f"COUNT(*) FILTER (WHERE score_tier = 'HIGH') AS high_n "
                f"FROM mi_ep_alerts WHERE alert_date >= $1 AND alert_date <= $2 "
                f"AND {LIVE_SOURCE_SQL} GROUP BY alert_date",
                span_start, day)
            by_date = {r["alert_date"]: (int(r["n"]), int(r["high_n"])) for r in arows}

            # the tape's offer per trading day — trigger (b)'s denominator, and the context
            # trigger (c) prints. Measured, never assumed; {} when unmeasurable.
            # #736: SPY's open gap per day rides the same query; supply is every ticker.
            supply_by_date, market_gap_by_date = await _lattice_supply_read(c, span_start, day)

            # trigger (b): HIGH alerts PER GAPPING STOCK over the last 7 days vs the prior 30,
            # trading days only, ERA-SCOPED to the flip (2026-08-24 fix — see
            # _lattice_era_windows docstring) and SUPPLY-NORMALISED (2026-08-26 fix — see the
            # block above _LATTICE_SUPPLY_GAP_PCT). A drop that falls entirely on the pre-flip
            # side of the boundary must never reach here as a "recent vs prior" comparison the
            # flip could plausibly explain; a drop that is just a thinner tape must not reach
            # the 50% test at all, because the 50% test is now about CONVERSION.
            flip_date, flip_source = await _lattice_flip_date(c)
            recent_td, prior_td, scoped = _lattice_era_windows(day, flip_date)
            if recent_td and prior_td:
                if scoped and len(recent_td) < _LATTICE_MIN_POST_FLIP_TRADING_DAYS:
                    # the floor gates only an ACTUAL partial post-flip window (scoped=True) —
                    # a routine short trading week (holiday) once the flip is old must never
                    # trip it; see _lattice_era_windows docstring.
                    logger.info(
                        "catalyst_lattice_monitor: trigger (b) suppressed — only %d trading "
                        "day(s) since the flip (%s, source=%s), need >= %d to judge a halving",
                        len(recent_td), flip_date, flip_source,
                        _LATTICE_MIN_POST_FLIP_TRADING_DAYS)
                else:
                    # a day whose supply is unmeasured leaves BOTH sides of the ratio — never
                    # counted as zero supply (that would inflate the other window's rate).
                    recent_m = [d for d in recent_td if d in supply_by_date]
                    prior_m = [d for d in prior_td if d in supply_by_date]
                    # #736 (2026-11-28): a market-wide gap day and a day the scan could not
                    # see the tape leave BOTH sides the same way — see the block above
                    # _LATTICE_MARKET_GAP_SPY_PCT. Trigger (c) below is NOT touched: it keeps
                    # reading `supply_by_date` whole. A FAILED breach read does not mute the
                    # trigger (a monitor that goes dark on an auxiliary read is worse than
                    # one judging a day it should have skipped): the day is judged, the gap
                    # is recorded in `errors` and the payload says the read failed.
                    _breach_days = await _lattice_prev_close_breach_days(c, span_start, day)
                    if _breach_days is None:
                        out["errors"].append({"prev_close_breach_days": "unreadable"})
                    # the judged/dropped line is logged and the dropped days are put on `out`
                    # EVERY run, fired or not (the positive record that the exclusions are live).
                    recent_m, prior_m, _excluded_payload, _emptied_by_exclusion = (
                        _lattice_b_judge_days(recent_m, prior_m, market_gap_by_date, _breach_days))
                    out["trigger_b_excluded_days"] = _excluded_payload
                    recent_supply = sum(supply_by_date[d] for d in recent_m)
                    prior_supply = sum(supply_by_date[d] for d in prior_m)
                    if not recent_m or not prior_m or not recent_supply or not prior_supply:
                        # #736 nit: say so when the exclusions themselves emptied a window,
                        # rather than misnaming it a supply-measurement failure.
                        _why_log, _why_err = (
                            ("all days excluded", "all days excluded") if _emptied_by_exclusion
                            else ("gap supply unmeasurable", "unmeasurable"))
                        logger.info(
                            "catalyst_lattice_monitor: trigger (b) suppressed — %s "
                            "(recent %d/%d day(s)=%d stocks, prior %d/%d "
                            "day(s)=%d stocks); conversion cannot be judged without a "
                            "denominator",
                            _why_log,
                            len(recent_m), len(recent_td), recent_supply,
                            len(prior_m), len(prior_td), prior_supply)
                        out["errors"].append({"supply": _why_err})
                    else:
                        recent_high = sum(by_date.get(d, (0, 0))[1] for d in recent_m)
                        prior_high = sum(by_date.get(d, (0, 0))[1] for d in prior_m)
                        # POOLED totals, not a mean of per-day ratios: a 5-name day would
                        # otherwise carry the same weight as a 130-name day.
                        recent_rate = recent_high / recent_supply
                        prior_rate = prior_high / prior_supply
                        drop = _evaluate_lattice_high_drop(recent_rate, prior_rate)
                        if drop:
                            _implicated.extend(recent_m)
                            # #666 (2026-09-19): the shortfall this trigger is reporting —
                            # how many HIGH alerts the recent window would have needed, AT
                            # THE PRIOR CONVERSION RATE, to clear the 50% bar — and the real,
                            # named alerts the fact-check itself prevented INSIDE THIS SAME
                            # WINDOW (never the whole flip era — an out-of-window prevention
                            # cannot explain an in-window shortfall). Counting, not a rate.
                            _expected_recent = prior_rate * recent_supply
                            _shortfall = max(0.0, _expected_recent - recent_high)
                            _prevented_info = await _lattice_prevented_alerts(c, recent_m)
                            # #666 half (b): how much of what it decided rested on an absence.
                            _unknown_info = await _lattice_unknown_share(c, recent_m)
                            out["triggers"].append({
                                "kind": "high_conversion_drop",
                                "recent_rate": round(recent_rate, 5),
                                "prior_rate": round(prior_rate, 5),
                                "drop_pct": drop["drop_pct"],
                                "recent_days": len(recent_m), "prior_days": len(prior_m),
                                "recent_high_n": recent_high, "prior_high_n": prior_high,
                                "recent_supply": recent_supply, "prior_supply": prior_supply,
                                "recent_per_100": _lattice_per_100(recent_high, recent_supply),
                                "prior_per_100": _lattice_per_100(prior_high, prior_supply),
                                "recent_avg": round(recent_high / len(recent_m), 3),
                                "prior_avg": round(prior_high / len(prior_m), 3),
                                "supply_gap_pct": _LATTICE_SUPPLY_GAP_PCT,
                                "supply_min_prev_close": _LATTICE_SUPPLY_MIN_PREV_CLOSE,
                                "supply_min_prev_volume": _LATTICE_SUPPLY_MIN_PREV_VOLUME,
                                # #736: which days the yardstick skipped
                                "excluded_days": _excluded_payload,
                                "market_gap_spy_pct": _LATTICE_MARKET_GAP_SPY_PCT,
                                "prev_close_breach_min_rows":
                                    _LATTICE_PREV_CLOSE_BREACH_MIN_ROWS,
                                "prev_close_breach_days_read": _breach_days is not None,
                                "flip_date": flip_date.isoformat(),
                                "flip_date_source": flip_source,
                                "shortfall": round(_shortfall, 2),
                                "expected_recent_high": round(_expected_recent, 2),
                                "prevented": _prevented_info["prevented"],
                                "caused": _prevented_info["caused"],
                                "prevented_uncountable": _prevented_info["uncountable"],
                                "unknown_share": _unknown_info,
                                # THE DoD: withhold when EITHER half fails — the count cannot
                                # account for the shortfall, OR it is not qualified enough to act on.
                                "accounts_for_shortfall": (
                                    _lattice_b_accounts_for_shortfall(
                                        len(_prevented_info["prevented"]), _shortfall)
                                    and _lattice_b_unknown_qualifies(_unknown_info))})

            # trigger (c): the two most recent trading days both produced ZERO alerts.
            # DELIBERATELY NOT supply-normalised (2026-08-26): two silent days on a live money
            # path is worth a look even when the cause turns out to be the tape, and a monitor
            # that can never speak is worse than one that occasionally says something you
            # dismiss. What changed is the MESSAGE — it now carries each day's gap supply and
            # the trailing conversion rate, so the operator can dismiss it in one glance
            # instead of opening an investigation.
            last_tds: "list[date]" = []
            d = day
            while len(last_tds) < _LATTICE_ZERO_ALERT_DAYS and (day - d).days < 10:
                if _is_trading_day(d):
                    last_tds.append(d)
                d -= timedelta(days=1)
            if (len(last_tds) == _LATTICE_ZERO_ALERT_DAYS
                    and all(by_date.get(d, (0, 0))[0] == 0 for d in last_tds)):
                ctx_days = [d for d in prior_td if d in supply_by_date]
                ctx_supply = sum(supply_by_date[d] for d in ctx_days)
                # ALL tiers, matching this trigger's own "no EP alerts at all" definition —
                # not the HIGH-only count trigger (b) uses.
                ctx_alerts = sum(by_date.get(d, (0, 0))[0] for d in ctx_days)
                _implicated.extend(last_tds)
                out["triggers"].append({
                    "kind": "zero_alert_days",
                    "days": [d.isoformat() for d in last_tds],
                    "supply": [supply_by_date.get(d) for d in last_tds],
                    "supply_gap_pct": _LATTICE_SUPPLY_GAP_PCT,
                    "supply_min_prev_close": _LATTICE_SUPPLY_MIN_PREV_CLOSE,
                    "supply_min_prev_volume": _LATTICE_SUPPLY_MIN_PREV_VOLUME,
                    "trailing_per_100": (_lattice_per_100(ctx_alerts, ctx_supply)
                                         if ctx_supply else None),
                    "trailing_days": len(ctx_days)})
        except Exception as e:
            logger.warning("catalyst_lattice_monitor: alert-volume triggers failed: %s", e)
            out["errors"].append({"volume": str(e)})

        if not out["triggers"]:
            return out

        # ── did the lattice CHANGE anything where the trigger is pointing? ──────────
        # ONE query over the union of every fired trigger's dates. If it altered nothing there, a
        # revert is byte-identical and prescribing one is noise dressed as a finding — whichever
        # trigger fired. No dates at all (should not happen) reads as UNKNOWN, not as inert.
        _win_rows = await _lattice_retier_rows(sorted(set(_implicated))) if _implicated else []
        out["lattice_inert"] = lattice_lowered_nothing(_win_rows)
        out["lattice_rows_seen"] = len(_win_rows)
        out["lattice_days_checked"] = [d.isoformat() for d in sorted(set(_implicated))]

        # ── announce: WHICH trigger, the numbers, the exact revert command ───────────
        lines = ["🔴 *CATALYST TIER MONITOR — revert trigger hit* (#533 flip, 2026-08-22)"]
        for t in out["triggers"]:
            if t["kind"] == "p1_member_routine":
                lines.append(
                    f"• P1 MISS: `{t['ticker']}` {t['date']} — a labelled real EP was graded "
                    f"routine by the acting tier (LLM grade {t['llm_grade']}, tier-change grade "
                    f"{t['lattice_tier']}, acting side {t['live_side']}). A real EP must "
                    f"never be missed — this is the trigger that matters most.")
            elif t["kind"] == "high_conversion_drop":
                lines.append(
                    f"• WE ARE CONVERTING LESS OF WHAT THE TAPE OFFERS: since the "
                    f"catalyst-tier flip ({t['flip_date']}), the {t['recent_days']} trading "
                    f"day(s) on/after it produced {t['recent_high_n']} HIGH alerts out of "
                    f"{t['recent_supply']} stocks that OPENED {t['supply_gap_pct']:.0f}%+ "
                    f"above the prior close ({_lattice_supply_floors(t)}) "
                    f"— {t['recent_per_100']} per 100 — against "
                    f"{t['prior_high_n']} out of {t['prior_supply']} "
                    f"({t['prior_per_100']} per 100) over the {t['prior_days']} trading days "
                    f"before it. That is a {t['drop_pct']}% fall in the share we convert "
                    f"(threshold 50%). Raw volume, for reference only: {t['recent_avg']} "
                    f"alerts/day vs {t['prior_avg']} — a thinner tape alone does NOT trip "
                    f"this trigger.")
                # #736 (2026-11-28): what was counted, and every day left out of BOTH sides.
                # `.get` throughout — an audit row written before these keys must still render.
                _ex = t.get("excluded_days") or {}
                _ex_all = (_ex.get("recent") or []) + (_ex.get("prior") or [])
                if "excluded_days" in t:
                    lines.append(
                        "  ↳ "
                        + ("Left out of both sides: "
                           + "; ".join(_lattice_excluded_day_text(e) for e in _ex_all) + "."
                           if _ex_all else "No day was left out.")
                        + ("" if t.get("prev_close_breach_days_read", True) else
                           " ⚠ Could not read which days the scan was missing prior closes "
                           "— none were left out for that reason."))
                # #666 (2026-09-19): COUNT, don't correlate — the real, named alerts the
                # fact-check prevented in this SAME window, against the shortfall above.
                plist, clist = t.get("prevented", []), t.get("caused", [])
                if plist:
                    names = "; ".join(
                        f"`{p['ticker']}` {p['scan_date']} ({p['acted_score']} -> "
                        f"{p['counterfactual_score']}, bar {p['ep_bar']})" for p in plist)
                    lines.append(
                        f"  ↳ The fact-check actually PREVENTED {len(plist)} alert(s) in "
                        f"this same window: {names}. That is against a shortfall of "
                        f"{t['shortfall']:.1f} alert(s) vs the {t['expected_recent_high']:.1f} "
                        f"the prior conversion rate would have expected.")
                else:
                    lines.append(
                        f"  ↳ The fact-check names ZERO alerts it prevented in this window, "
                        f"against a shortfall of {t['shortfall']:.1f} — a conversion-rate "
                        f"comparison alone is not evidence the lattice caused it.")
                if clist:
                    cnames = "; ".join(f"`{p['ticker']}` {p['scan_date']}" for p in clist)
                    lines.append(
                        f"  ↳ It also CAUSED {len(clist)} alert(s) that would not otherwise "
                        f"have fired: {cnames}.")
                if t.get("prevented_uncountable"):
                    u = t["prevented_uncountable"]
                    lines.append(
                        f"  ↳ {'An unknown number of' if u is None else u} grade change(s) in "
                        f"this window could not be judged — score data missing or unreadable.")
                # #666 half (b), 2026-09-21: half (a) says what the fact-check DID; this says
                # whether it was ENTITLED to. A demotion taken because the forward-guidance read
                # came back `unknown` is the monitor acting on an ABSENCE, not finding anything.
                _u = t.get("unknown_share") or {}
                if _u.get("n") is None:
                    lines.append(
                        "  ↳ Could NOT read how many of these decisions rested on an `unknown` "
                        "input — the query failed. Treat the prevented-count above as "
                        "unqualified.")
                elif _u.get("n"):
                    _pct = 100.0 * (_u.get("share") or 0.0)
                    _mix = ", ".join(f"{k} {v}" for k, v in
                                     sorted(_u.get("by_value", {}).items(), key=lambda kv: -kv[1]))
                    lines.append(
                        f"  ↳ Of the {_u['n']} grade change(s) it made here, "
                        f"{_u['unknown']} ({_pct:.0f}%) turned on an `unknown` "
                        f"forward-guidance read rather than on evidence — it was deciding "
                        f"without the input. Mix: {_mix}."
                        + (f" ({_u['unwritten']} row(s) never recorded the read at all — a "
                           f"different gap, counted apart.)" if _u.get("unwritten") else ""))
                elif _u.get("unwritten"):
                    # ⚠ n==0 does NOT mean "no decisions" — `n` counts decisions with a READABLE
                    # read, and `unwritten` counts decisions where the read was never recorded.
                    # Both come from the same population. So n=0 with unwritten>0 means it DID
                    # change grades and not one of them can be judged, and the branch below would
                    # have reported the exact opposite: "it made ZERO grade changes". Caught by
                    # the 2026-09-21 simplify review; the computation modelled three cases and the
                    # rendering collapsed two of them into the one sentence that reads as good news.
                    lines.append(
                        f"  ↳ It made {_u['unwritten']} grade change(s) here and NOT ONE of them "
                        f"recorded what the forward-guidance read returned, so none can be judged "
                        f"as evidence-led or not. That is a recording gap, not a clean bill.")
                else:
                    lines.append(
                        "  ↳ It made ZERO grade changes in this window, so nothing here "
                        "turned on an `unknown` input — and nothing here can explain the "
                        "shortfall either.")
            elif t["kind"] == "zero_alert_days":
                sup = ["?" if s is None else str(s) for s in t.get("supply", [])]
                ctx = (f" The tape offered {' and '.join(sup)} stocks that OPENED "
                       f"{t['supply_gap_pct']:.0f}%+ above the prior close "
                       f"({_lattice_supply_floors(t)}) on those days"
                       if sup else "")
                rate = t.get("trailing_per_100")
                ctx += (f", against {rate} alerts per 100 such stocks over the prior "
                        f"{t['trailing_days']} trading days." if rate is not None else ".")
                lines.append(
                    f"• ZERO-ALERT DAYS: no EP alerts at all on {' and '.join(t['days'])} "
                    f"— two consecutive trading days.{ctx} (Supply is CONTEXT, not a verdict "
                    f"— this trigger is deliberately not supply-normalised.)")
        lines.append("")
        # #638 (2026-09-10): only PRESCRIBE a revert when the lattice actually changed a grade in
        # the window. On 2026-09-10 this printed revert SQL for a mechanism whose verdict matched
        # the raw LLM grade on all 12 candidates — reverting would have been byte-identical, and
        # the zero came from the day's best score being 58.8 against a bar of 65. The trigger still
        # speaks (a silent money path is worth a look); it no longer names a culprit it has not
        # checked. Trigger (b) learned the same lesson on 2026-08-24 in a different shape.
        #
        # #666 (2026-09-19): a SECOND, independent reason to withhold — trigger (b) fired at
        # p=0.086 on 2026-09-15 and printed revert SQL anyway. A conversion-rate comparison ALONE
        # is a correlation, never proof of cause; it may now prescribe a revert only when (a) a
        # hard-evidence trigger also fired (a named P1 miss, or the always-armed zero-alert-days
        # trigger), or (b) trigger (b)'s own named preventions ACCOUNT FOR the shortfall it is
        # reporting (`accounts_for_shortfall`, set where the trigger is built). Otherwise: withheld,
        # and the message says exactly why — never silently, never a different reason substituted.
        _b_unexplained = any(
            t["kind"] == "high_conversion_drop" and not t.get("accounts_for_shortfall", True)
            for t in out["triggers"])
        _hard_evidence_present = any(
            t["kind"] in ("p1_member_routine", "zero_alert_days") for t in out["triggers"])
        _withhold_correlation_only = _b_unexplained and not _hard_evidence_present
        # ONE derivation, then branch on it. The three sites below used to re-derive the same
        # two conditions independently (simplify review 2026-09-19), so a third withholding
        # reason — or any change to how the two combine — had to be made in four places and
        # would have been noticed in one. `reason is None` is exactly "the SQL is shown".
        reason = out["revert_withheld_reason"] = (
            "lattice_inert" if out.get("lattice_inert") is True
            else "correlation_unexplained" if _withhold_correlation_only else None)
        if reason == "lattice_inert":
            lines.append(
                "⚖ *A revert is NOT indicated and the SQL is deliberately withheld.* The #533 "
                "catalyst-tier change lowered no scored candidate's grade in this window — any change it made raised a "
                "grade or touched a name filtered before scoring — so turning it off could not "
                "bring back a single alert. Look at the tape, the "
                "score bar and the scan log instead. To revert anyway, the flag is in "
                "`docs/setups/magna53_ep.md` 2026-08-22.")
        elif reason == "correlation_unexplained":
            lines.append(
                "⚖ *A revert is NOT indicated and the SQL is deliberately withheld.* The only "
                "evidence here is a conversion-rate comparison, and the fact-check's own named "
                "preventions (above) do not account for the shortfall it is reporting — a "
                "correlation is not proof the #533 tier change caused it. To revert anyway, the flag is "
                "in `docs/setups/magna53_ep.md` 2026-08-22.")
        else:
            if out.get("lattice_inert") is None:
                lines.append(
                    "⚠ *Could not verify the lattice actually acted* — no re-tier rows were "
                    "recorded for these days, which may mean the shadow recorder is down rather "
                    "than that the lattice was quiet. The SQL is below, but check that first.")
            lines.append("Revert the flip (ONE flag; takes effect within ~60s, no redeploy):")
            lines.append("```")
            lines.append(_LATTICE_REVERT_SQL)
            lines.append("```")
        if reason is None:
            lines.append("_Permanent form: set `CATALYST_TIER_LATTICE_ENABLED=false` in prod .env "
                         "and redeploy market-agent. Evidence + change log: "
                         "docs/setups/magna53_ep.md 2026-08-22._")

        headline = ("catalyst lattice revert trigger: "
                    + ", ".join(t["kind"] for t in out["triggers"]))
        try:
            # ⚠ THE VERDICT MUST BE IN THE ROW (2026-09-11). Yesterday's #638 second pass moved
            # `lattice_inert` OFF trigger (c)'s dict and onto `out` — which is right for the
            # decision, and left the audit row recording only `today` and `triggers`. The alarm
            # then ACTED on a verdict nothing could audit afterwards: tonight's alert printed the
            # revert SQL and no row anywhere said whether that was because the lattice had acted
            # (it had — 7 re-tier rows, inert=False) or because the check could not tell. A
            # decision surface that does not record its own input is the defect this whole task
            # is about, introduced by the fix for it.
            await _log("catalyst_lattice_monitor_alert", headline,
                       json.dumps({"today": day.isoformat(), "triggers": out["triggers"],
                                   "lattice_inert": out.get("lattice_inert"),
                                   "lattice_rows_seen": out.get("lattice_rows_seen"),
                                   "lattice_days_checked": out.get("lattice_days_checked"),
                                   # #666 (2026-09-19): WHY the revert SQL was or was not
                                   # printed, recorded — the same "unauditable verdict" lesson
                                   # the 2026-09-11 fix above learned for `lattice_inert`, now
                                   # applied to the second reason a revert can be withheld.
                                   "revert_withheld_reason": out.get("revert_withheld_reason")}))
            for t in out["triggers"]:
                if t["kind"] == "p1_member_routine":
                    await _log("catalyst_lattice_p1_miss",
                               f"{t['ticker']} {t['date']} graded routine by the acting tier",
                               json.dumps(t))
            # 2026-09-23 (operator noise triage): the audit row above is unconditional — it's
            # the historical record — but the SEND is gated. Withheld-and-correlation-only
            # (`reason == "correlation_unexplained"`, no hard evidence) paged three nights
            # running (09-21/22/23) with the identical verdict "revert NOT indicated" and
            # nothing new to act on; `lattice_inert` withheld the same way when it's the only
            # thing that fired. Same test as the SQL-print decision three lines up
            # (`_hard_evidence_present or reason is None`) — a hard trigger (P1 miss,
            # zero-alert-days) or an ACTUALLY-indicated revert still pages; a withheld,
            # correlation-only finding goes to the audit log only.
            # 2026-09-30 (operator: "Yes, reduce noise"): the zero-alert-days trigger no longer
            # pages on its own when the check has shown the flip could not have caused it
            # (`reason` set = revert NOT indicated) — two quiet days on a quiet tape paged with a
            # message that cancelled itself. It pages when a revert COULD matter (`reason is None`:
            # the change acted, or it could not be verified) or on a P1 miss (a labelled real EP
            # graded routine — always worth his eyes). The audit row above stays unconditional.
            _p1_miss = any(t["kind"] == "p1_member_routine" for t in out["triggers"])
            if _p1_miss or reason is None:
                from agents.market_intelligence.briefing import send_telegram_message
                from shared.telegram_format import md_to_html
                # #647: HTML layer — the fenced revert SQL rides <pre> byte-for-byte, and the
                # `magna53_ep.md` underscore in the italic line can no longer 400 the send
                # (4 of the last 14 days it did, and the plain retry then stripped the SQL's `_`).
                out["spoke"] = bool(await send_telegram_message(
                    md_to_html("\n".join(lines)), parse_mode="HTML"))
        except Exception as e:
            logger.warning("catalyst_lattice_monitor: announce failed: %s", e)
            out["errors"].append({"announce": str(e)})
        return out

    if conn is not None:
        return await _run(conn)
    pool = await _gp()
    async with pool.acquire() as acquired:
        return await _run(acquired)


# ═══════════════════════════ DOCS-VS-REALITY DRIFT CHECK (2026-08-29) ═══════════════════════
#
# Nightly production twin of `python scripts/live_rules.py --drift-only`. Operator: *"how do we
# keep this check up to date and everything in sync?"* — until now the answer was "we don't": it
# only ran when someone typed it by hand, so `docs/architecture/entry_pipeline.md` called the
# #490 real-time gap re-check "BUILT OFF" for FOUR WEEKS after it went live globally, and
# `lane2_grouping_v2` ran ON and grade-affecting (feeds the judge's active_narratives, which sets
# alert tiers, which drives real trades) with NO owner document naming it at all. THE LINE: this
# is observability only — it changes no strategy/criterion/safeguard/trade state and never
# writes or flips a toggle, only reads.
#
# Reuses scripts/live_rules.py's detection functions DIRECTLY (collect_code_facts,
# discover_runtime_toggles, load_setup_docs, detect_drift, Resolver, ProdState) — never a second
# copy of the rules; that module's own docstring names the three failures a second copy would
# reintroduce ("a genuinely funny way to fail," per the operator brief for this job).
#
# SEVERITY IS NOT UNIFORM (CLAUDE.md audit L1/L2/L3 tiering, same principle):
#   DRIFT      — a doc provably contradicts code or prod. Actionable → Telegram EVERY run while
#                 it stands (this class rots for WEEKS unmentioned — see the #490 example above
#                 — so a once-ever announcement would let it rot again), but the message always
#                 says WHAT'S NEW since the previous run, not just the standing count: "a standing
#                 count of 2 that nobody has fixed is noise, while '1 NEW drift since yesterday'
#                 is a signal" (operator brief). The previous run's fingerprints are persisted in
#                 mi_audit_log (event_type=_DRIFT_CHECK_EVENT) so this diff is possible.
#   UNVERIFIED — a dated claim nothing can check. mi_audit_log only; read by
#                 _aggregate_drift_findings (system_review.py) for the Sunday weekly digest.
#                 Alerting nightly on something nobody can act on is how an alert gets muted —
#                 this repo has been bitten by exactly that shape before.
#
# PROD READ, done natively instead of over SSH: the interactive tool SSHes OUT to the server
# from a laptop; this job already runs INSIDE apollo-market, ON that server — SSH-ing to itself
# would need an ssh client + keys this slim image does not have, for data already reachable
# natively. So the "prod" snapshot here is read directly: mi_safeguard_state + mi_strategies via
# the existing DB pool (the SAME rows the SSH path reads through `docker exec apollo-postgres
# psql`), and rule env vars off THIS process's os.environ. `deployed_commit` /
# `deployed_constants` stay empty — from inside the deployed container the checkout on disk IS
# the deployed code, so there is nothing to cross-check it against; Resolver already degrades
# that gap honestly ("local; not re-checked on server"), never silently. apollo-execution shares
# the SAME env_file (docker-compose.prod.yml); its only per-container overrides
# (POSTGRES_HOST/REDIS_HOST/SERVICE_ROLE/EXECUTION_*/ALPACA_*) are infra plumbing or secrets
# live_rules._SECRET_TOKENS already excludes — none are rule constants this check tracks, so
# apollo-market's own env is a sound stand-in for "prod env." If the DB read itself fails, prod
# is reported UNREACHABLE — never guessed — and detect_drift skips every prod-dependent rule
# instead of manufacturing false drift (same contract as the SSH path's own failure mode).

_DRIFT_CHECK_EVENT = "drift_check_snapshot"


def _drift_fingerprint(row: Any) -> str:
    """A DriftRow identity that survives an unrelated doc edit shifting line numbers below it —
    `where` is `file:line`; keying on the line would fake 'N NEW drift' on every reflow, which is
    exactly the noise that trains an operator to stop reading the alert."""
    path = row.where.rsplit(":", 1)[0] if ":" in row.where else row.where
    return f"{row.rule}|{row.severity}|{path}|{row.claim.strip()}|{row.actual.strip()}"


async def run_drift_check(conn=None) -> dict[str, Any]:
    """Nightly docs-vs-code/prod drift check — see the module section header above for the full
    design (severity split, in-container prod read, THE LINE). Returns {"drift_n",
    "new_drift_n", "unverified_n", "prod_reachable", "error", "spoke"}."""
    out: dict[str, Any] = {"drift_n": 0, "new_drift_n": 0, "unverified_n": 0,
                           "prod_reachable": False, "error": None, "spoke": False}

    async def _run(c):
        repo = Path(__file__).resolve().parent.parent.parent
        if str(repo) not in sys.path:
            sys.path.insert(0, str(repo))
        try:
            from scripts import live_rules
        except Exception as e:  # loud-ok: an import failure IS the finding here
            out["error"] = f"live_rules import failed: {type(e).__name__}: {str(e)[:200]}"
            logger.error(f"drift check: {out['error']}")
            await log_audit_event("drift_check_error", out["error"], "")
            return out

        code = live_rules.collect_code_facts(repo)
        toggles = live_rules.discover_runtime_toggles(repo)
        env_vars = [f.env_var for f in code.values() if f.kind == "env"] + \
                   [t.env_var for t in toggles.values() if t.env_var]

        # In-process prod snapshot (see header above for why this replaces the SSH path).
        prod = live_rules.ProdState(reachable=False)
        try:
            from agents.market_intelligence.db import (
                get_all_safeguard_states, get_all_strategy_summaries)
            toggle_rows = await get_all_safeguard_states(c)
            strat_rows = await get_all_strategy_summaries(c)
            prod = live_rules.ProdState(reachable=True)
            prod.env = {"apollo-market (in-process)": {v: os.environ.get(v) for v in env_vars}}
            prod.toggles = [
                {"safeguard": r["safeguard"], "account_mode": r["account_mode"],
                 "state": r["state"],
                 "last_transition_at": r["last_transition_at"].isoformat()
                                        if r["last_transition_at"] else ""}
                for r in toggle_rows]
            prod.strategies = [
                {"strategy_id": r["strategy_id"], "phase": r["phase"],
                 "enabled": r["enabled"], "live_real_enabled": r["live_real_enabled"],
                 "position_size_multiplier": str(r["position_size_multiplier"])}
                for r in strat_rows]
        except Exception as e:
            prod = live_rules.ProdState(error=f"{type(e).__name__}: {str(e)[:150]}")
            logger.warning(f"drift check: prod snapshot unavailable — {prod.error}")

        out["prod_reachable"] = prod.reachable
        res = live_rules.Resolver(code, toggles, prod)
        docs = live_rules.load_setup_docs(repo)
        if not docs:
            # Never let "no docs found" read as "no drift found" — a missing docs/ tree (a
            # dropped `COPY docs/ docs/`, a renamed docs/setups/, a bad `repo` resolution) would
            # otherwise silently report 0 DRIFT / 0 UNVERIFIED forever, which is exactly the
            # false-clean failure this whole check exists to prevent.
            out["error"] = f"load_setup_docs found ZERO doc files under {repo} — refusing to report a clean run"
            logger.error(f"drift check: {out['error']}")
            await log_audit_event("drift_check_error", out["error"], "")
            return out
        rows = live_rules.detect_drift(docs, res)

        drift_rows = [r for r in rows if r.severity == "DRIFT"]
        unverified_rows = [r for r in rows if r.severity == "UNVERIFIED"]
        out["drift_n"] = len(drift_rows)
        out["unverified_n"] = len(unverified_rows)

        current_fps = {_drift_fingerprint(r) for r in drift_rows}
        prev = await c.fetchrow(
            "SELECT detail FROM mi_audit_log WHERE event_type = $1 "
            "ORDER BY created_at DESC LIMIT 1", _DRIFT_CHECK_EVENT)
        prev_fps: set = set()
        if prev and prev["detail"]:
            try:
                prev_fps = set(json.loads(prev["detail"]).get("drift_fingerprints", []))
            except Exception:  # loud-ok: a garbled prior snapshot just reads as "all new"
                prev_fps = set()
        new_fps = current_fps - prev_fps
        new_rows = [r for r in drift_rows if _drift_fingerprint(r) in new_fps]
        out["new_drift_n"] = len(new_rows)

        if drift_rows:
            standing_rows = [r for r in drift_rows if _drift_fingerprint(r) not in new_fps]
            lines = [f"🔴 *DOCS-VS-REALITY DRIFT* — {out['drift_n']} finding(s), "
                     f"{out['new_drift_n']} NEW since last night:", "```"]
            for r in sorted(new_rows, key=lambda r: r.where)[:10]:
                lines.append(f"[NEW] {r.where}")
                lines.append(f"  {r.words}")
            if standing_rows:
                lines.append(f"+ {len(standing_rows)} standing (already known, not yet fixed)")
            lines.append("```")
            lines.append("Full report: `python scripts/live_rules.py --drift-only`")
            from agents.market_intelligence.briefing import send_telegram_message
            out["spoke"] = bool(await send_telegram_message("\n".join(lines)))
            if not out["spoke"]:
                # send_telegram_message never raises — it swallows a delivery failure (missing
                # config, network error, a 400 on a genuinely malformed payload) and returns
                # False. Without this line a failed send on the one severity that's supposed to
                # wake someone is invisible everywhere except a single log line nobody tails.
                logger.error(
                    f"drift check: DRIFT Telegram FAILED to send ({out['drift_n']} finding(s), "
                    f"{out['new_drift_n']} new) — check TELEGRAM_BOT_TOKEN / "
                    f"TELEGRAM_ALLOWED_USER_IDS; the finding is still in mi_audit_log")

        # Persist EVERY run, drift or not — this snapshot IS the "previous run" the next run
        # diffs against, and it is also what _aggregate_drift_findings (system_review.py) reads
        # for the Sunday weekly digest's UNVERIFIED line. Includes `spoke` so a silent send
        # failure is visible in the row itself, not just a log line.
        detail = json.dumps({
            "drift_n": out["drift_n"], "unverified_n": out["unverified_n"],
            "new_drift_n": out["new_drift_n"], "prod_reachable": prod.reachable,
            "spoke": out["spoke"],
            "drift_fingerprints": sorted(current_fps),
            "drift_claims": [{"where": r.where, "words": r.words} for r in drift_rows[:15]],
            "unverified_claims": [{"where": r.where, "words": r.words}
                                  for r in unverified_rows[:15]],
        })
        summary = (f"{out['drift_n']} DRIFT ({out['new_drift_n']} new), "
                  f"{out['unverified_n']} UNVERIFIED"
                  + ("" if prod.reachable else " — prod snapshot unavailable")
                  + ("" if out["spoke"] or not drift_rows else " — TELEGRAM SEND FAILED"))
        await log_audit_event(_DRIFT_CHECK_EVENT, summary, detail)
        return out

    if conn is not None:
        return await _run(conn)
    pool = await get_pool()
    async with pool.acquire() as acquired:
        return await _run(acquired)
