"""
APScheduler jobs for Market Intelligence Agent.

Schedule (US Eastern Time / Pacific Time):
- 4:30 PM ET (1:30 PM PT): Nightly data pull — RS engine + market regime + themes
- 6:00 PM ET (3:00 PM PT): Evening briefing — regime + RS leaders + themes + MA pullbacks
- 7:00 AM – 10:00 AM ET (4:00 – 7:00 AM PT): EP scan every 5 minutes; HIGH alerts sent immediately
- 9:00 AM ET (6:00 AM PT): Morning briefing — EP recap + regime context (30 min before open)
- 10:00 AM ET (7:00 AM PT): Stop EP scanning
"""
from __future__ import annotations

import asyncio
import functools
import json
import logging
from datetime import date, datetime, time as _dt_time, timedelta
from zoneinfo import ZoneInfo
from shared.env_flags import env_is_true

_ET = ZoneInfo("America/New_York")

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.events import EVENT_JOB_MISSED
from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger

from agents.market_intelligence.db import (
    purge_old_data, log_job_run, job_ran_today, upsert_fundamental_flags_batch,
    get_rs_leaders, update_sectors_batch, get_audit_log, get_pool, log_audit_event,
    count_truncated_audit_rows, BREAKOUT_V1_STRATEGY_ID,
)
from agents.market_intelligence.rs_engine import run_rs_engine, ingest_daily
from agents.market_intelligence.regime import run_regime_engine
from agents.market_intelligence.theme_engine import run_theme_engine
from agents.market_intelligence.trading_calendar import get_market_status, session_close_time
from agents.market_intelligence.ep_detector import run_ep_scan
from agents.market_intelligence.fundamentals import compute_fundamental_flags
from agents.market_intelligence.data_quality import (
    check_ingest_quality,
    check_rs_quality,
    check_sector_quality,
)
from agents.market_intelligence.outcome_tracker import run_outcome_tracker
from agents.market_intelligence.state_alerts import detect_state_changes, send_state_alerts
from agents.market_intelligence.briefing import (
    send_morning_briefing,
    send_evening_briefing,
    send_ep_alert,
    send_telegram_message,
)
from agents.market_intelligence import close_digest, evening_lines
from agents.market_intelligence.constants import mode_prefix, active_account_modes, strategy_mode_prefix
from agents.market_intelligence.backtester.tracker import (
    run_paper_trade_tracker,
    format_tracker_telegram,
)
from core.notifications import notify_job_failure, notify_job_success, notify_owner
from core.job_audit import audit_wrap, record_job_failure
from shared.llm_models import DESCRIPTION_MODEL
from shared.output_ceilings import max_tokens_for
from shared.llm_response import first_text

logger = logging.getLogger(__name__)

# Job name constants — used in mi_job_log; must match exactly
JOB_NIGHTLY_DATA_PULL = "nightly_data_pull"
# #625 (2026-09-05): the silent-error sweep is now its OWN named job so it can carry a
# watermark ("everything since I last looked") instead of a fixed 2h window that silently
# dropped every job scheduled after it.
JOB_SILENT_ERROR_SWEEP = "silent_error_sweep"
JOB_EVENING_BRIEFING = "evening_briefing"
JOB_MORNING_BRIEFING = "morning_briefing"
JOB_PARABOLIC_SCAN = "parabolic_scan"
JOB_FLAG_SCAN = "flag_continuation_scan"
JOB_TIME_STOP_SCAN = "time_stop_scan"
JOB_FLAG_BREAK_SCAN = "flag_break_scan"
JOB_SUPPORT_TEST_SCAN = "support_test_scan"
JOB_MA_PULLBACK_SCAN = "ma_pullback_scan"
JOB_LOW_VOL_REST_SCAN = "low_vol_rest_scan"
JOB_UNDERCUT_RALLY_SCAN = "undercut_rally_scan"
JOB_BACKUP_HEALTH_CHECK = "backup_health_check"
JOB_CREDIT_CHECK = "credit_check"
JOB_ORDER_STATUS_RECONCILE = "order_status_reconcile"
JOB_9M_PACE_DIGEST = "9m_pace_digest"
JOB_CATALYST_DOWNGRADE_DIGEST = "catalyst_downgrade_digest"
JOB_JUDGE_DELTA_DIGEST = "judge_delta_digest"
JOB_MODEL_RESOLUTION_REFRESH = "model_resolution_refresh"
JOB_JUDGE_EVAL_DIVERGENCE_CHECK = "judge_eval_divergence_check"

# ── Service-split job partition (#256 W2, 2026-06-13) ────────────────────────
# The EXECUTION service owns broker / streams / safeguards / trade-state jobs;
# the INTELLIGENCE service owns detection / themes / judge / briefings. Until
# cutover the single process runs SERVICE_ROLE=combined = BOTH sets (this set is
# inert at combined default). Source of truth = the W2 partition table in
# ~/.claude/plans/execution-intelligence-split-256.md (operator-approved).
# NB: the post-start conditional `order_status_reconcile_boot` job is gated on
# runs_execution_jobs() at its own registration site (it is added AFTER the
# partition pass), so it is intentionally NOT in this main-body set.
#
# Fallback fill-checker fires (HH, MM ET): the WebSocket trade-stream is primary,
# these poll Alpaca for fills only when it goes unhealthy. SSoT for BOTH the
# scheduler registration AND the execution partition so a new fire time can't
# register without auto-joining the execution set (the omission the W2 audit
# caught 2026-06-13: the 7 ids were registered but absent here, so the split
# would have dropped the broker fallback from execution AND handed it to the
# credential-less intelligence service).
_FILL_CHECK_TIMES = [(10, 0), (10, 30), (11, 0), (12, 0), (13, 0), (14, 0), (15, 0)]
_CHECK_FILLS_JOB_IDS = frozenset(
    f"check_fills_{h:02d}{m:02d}" for h, m in _FILL_CHECK_TIMES
)

EXECUTION_OWNED_JOB_IDS = frozenset({
    # ORB / entry
    "orb_window_cleanup", "shadow_orb_entry", "shadow_orb_exit",
    "orb_reclassify_eod", "bar_stream_cleanup",
    # lifecycle / reconcile / safeguards
    "paper_trade_tracker", "morning_stop_refresh", "post_close_stop_refresh",
    "position_coverage_check",  # #527 — market-hours broker-truth coverage detector
    "stop_coverage_repair_retry",  # #596 — re-drives a FAILED coverage repair (touches the broker)
    "live_position_update",
    "partial_exit_scan",  # #361 — 3:45 PM market-hours partial-profit (split from 4:45)
    "partial_exit_scan_early_close",  # the same scan's 12:45 PM slot for a 13:00 half day (2026-11-30)
    "depth_open_auction_sale",  # #687 B — 7:01 PM ET depth sale (broker writes; live opg / paper DAY market, #687 c)
    "evening_position_backstop",
    # #646 (a1) — MUST be execution-owned: it reads broker truth, and an intelligence
    # container holds no Alpaca credentials, where an empty read is indistinguishable
    # from an empty broker (proven 2026-09-11: two probes in apollo-market returned
    # "no position, no orders" on a book holding three protected positions).
    "coverage_watch_post_close", "coverage_watch_late", "coverage_watch_evening",
    JOB_ORDER_STATUS_RECONCILE,
    JOB_ORDER_STATUS_RECONCILE + "_open", "track_position_extremes",
    "position_path_eod_sweep",  # #306 — 16:10 ET path-recorder EOD completion sweep
    "alert_day_path_persist",  # 2026-08-15 capture audit item 3 — 16:22 ET minute bars for every alert ticker-day (needs Alpaca data creds)
    "forward_alert_path_persist",  # 2026-08-18 §0g conversion rehearsal — 16:24 ET forward-window minute bars for stopped-out alert ticker-days (needs Alpaca data creds)
    "stuck_fill_watchdog", "stop_ack_timeout_watchdog", "stream_health_watchdog",
    "eod_cleanup", JOB_TIME_STOP_SCAN, "account_equity_snapshot",
    "unified_allocator_shadow",
    "sdk_pool_rollup",  # #664 — flushes `_sdk` thread-pool telemetry; the pool it measures is THIS process's
    "breakout_v1_entry",  # breakout v1 PAPER phase 2 (2026-10-30) — the minute order step 09:35-15:55 ET: places / re-prices / cancels PAPER breakout buys (broker writes)
    "breakout_pp_open_sale",  # breakout v1 PAPER phase 2 part B (2026-10-30) — 19:02 ET: the pp arm's 20-day trail sale at the next open (PAPER DAY market order; broker writes)
}) | _CHECK_FILLS_JOB_IDS

# Declared INTELLIGENCE jobs — detection / themes / judge / briefings / audits /
# data. Routing still treats intelligence as "everything not execution-owned"
# (byte-identical), so this manifest is NOT a routing input; it is the
# COMPLETENESS ORACLE for the omission guard in `_apply_role_partition`. Without
# it, the existing fail-loud guards only catch a de-registered or leaked
# execution id — NOT a NEW execution job simply never added to
# EXECUTION_OWNED_JOB_IDS, which would silently route to intelligence (exactly
# the check_fills class the 6/13 audit caught). A registered job in NEITHER set
# fails the split-role boot loudly. Keep disjoint from EXECUTION_OWNED (the
# verify script + a test assert this). Conditionally-registered jobs (e.g.
# crypto) belong here too — for THIS manifest the guard is one-directional
# (registered ⊆ classified), so a classified-but-unregistered intelligence id is
# harmless. EXECUTION_OWNED is stricter: checked BIDIRECTIONALLY in both split
# roles (#279) — a stale execution entry fails boot, so execution jobs must stay
# unconditionally registered.
INTELLIGENCE_OWNED_JOB_IDS = frozenset({
    "theme_axis_bounded_sweep",  # #486 — shadow table only, no broker
    JOB_SILENT_ERROR_SWEEP,  # #625 late evening-tail error sweep (21:30 ET)
    # detection scans
    "ep_scan", "ep_scan_open", "ep_scan_start", "ep_scan_stop",
    "ep_scan_watchdog", "9m_ep_scan", "parabolic_scan", "flag_break_scan",
    "flag_continuation_scan", "low_vol_rest_scan",
    "ma_pullback_scan", "support_test_scan", "undercut_rally_scan",
    "anticipation_readiness", "anticipation_3b", "consolidation_readiness",
    "htf_management_shadow",  # #396 HTF Phase 4 — pure compute + DB/audit-log only, no broker calls
    # "giveback_shadow" / "pivot_stop_shadow" — UNREGISTERED 2026-09-09 (#631, operator: "stop
    # one off, consolidate"). The pivot-stop arms now record inside live_fill_counterfactuals
    # (trail_pivot_swing / trail_character_ma, same fill, same bars, same era stamp); the
    # giveback rule was ruled out 2026-08-11 ("we let winners run") and records nowhere. Both
    # tables stay, READ-ONLY, with every row they ever wrote; the modules stay importable.
    "sell_discipline_recorder",  # #508 WS1 — reached-vs-kept record per closed trade; pure compute + DB/audit, no broker calls, no rule
    "exit_path_shadow",  # 2026-08-16 — per-trading-day path record on every LIVE fill; pure compute + DB/audit, no broker calls, no rule
    "alert_rank_shadow",  # 2026-08-16 — EOD + as-of-09:45 selection-rank record on every EP alert; pure compute + DB/audit, no broker calls, no grading/ordering change
    "delayed_entry_shadow",  # #327 2026-08-30 — EOD watch-lane record on every EP-scan name; pure compute + DB/audit, no broker calls, no rule, SILENT (no Telegram)
    "live_fill_counterfactuals",  # #482 2026-09-03 — stop/harvest counterfactuals recorded beside every MAGNA53 fill; pure compute + DB/audit, no broker calls, no rule, SILENT (no Telegram)
    "sustain_reject_replay",  # #593 2026-09-03 — CURRENT-era bracket replay on every net-declined ep_rt_sustain_reject name (4R+/positive, not a price move); pure compute + DB/audit, no broker calls, no rule, SILENT (no Telegram)
    "gap_near_miss_replay",  # #617 Step 2 2026-09-03 — standing CURRENT-era bracket replay on every 7-9% open-gap name universe admission excluded that day (4R+/positive); pure compute + DB/audit, no broker calls, no admission change, SILENT (no Telegram)
    "lowcap_lane_replay",  # #624 2026-09-04 — CURRENT-era bracket replay on every low-cap lane signal, from the row's OWN tick wall-clock (tail rate >=3R, next-open gap, offering flag); pure compute + market-data read + DB/audit, no order path, no admission change, SILENT (no Telegram)
    "analyst_estimates_snapshot",  # #333 2026-08-31 — EOD FMP consensus-estimate capture for the alert population; pure fetch + DB/audit, no broker calls, no rule, SILENT (no Telegram)
    "tv_news_shadow",  # #210 2026-09-06 — TradingView news cross-reference for every alert, now 10:10 ET mon-fri (was nightly 20:45; 2026-10-10); pure fetch + DB/audit, no broker calls, no grade/admission change, Telegram only on a sustained run-level endpoint degradation (never a single blip)
    "theme_axis_co_move_refresh",  # #329 STEP-0 — EOD co-movement backfill for the theme-axis shadow; pure compute + DB/audit, no broker calls
    "theme_axis_eod_unscored",  # theme-correctness Step 4 (THE INSTRUMENT) 2026-09-07 — EOD null-control population write for the theme-axis shadow; pure compute + DB/audit, no broker calls, no grade/admission change, SILENT (no Telegram)
    # #471 ADR 0032 Phase 3 (2026-09-12) — the ecosystem auto-discovery lane.
    # Theme STRUCTURE only: re-points mi_theme_ecosystems rows, alerts, audits.
    # No broker call, no grade/admission/sizing/exit input (THE LINE).
    "ecosystem_discovery",       # Sunday 09:30 ET weekly pass (<=2 Sonnet calls)
    "ecosystem_grace_sweep",     # hourly :12 — pending → live at grace-end
    "judge_named_themes_extract",  # #651 2026-09-12 — nightly Haiku extraction of the GROUP the judge named in its stored rationale (mi_ep_alerts.judge_rationale) into mi_judge_named_themes, THEN the surface: a group named on >=2 tickers that matches no theme we ever had is seeded as a SHADOW candidate (source judge_named, walled off from auto-promote) and paged ONCE with the existing one-tap promote button (~1/month); since 2026-12-03 a group that DOES match one of our themes gets the page its scenario calls for (rally inside our theme: member list with the day's % + add buttons, no promote / narrow driver: sub-theme promote) — reads the day's grader news + closes, writes one mi_judge_named_pages row per page; bounded batch, ~pennies/month; no broker calls, no grade/admission change, NEVER CREATES A THEME and never changes a member or a name — only the operator's tap does (judge_named_press)
    "theme_resilience_weekly",  # #644 2026-09-11 — Sunday weekly per-theme down-day-resilience capture for the November forward test; pure compute (get_active_themes + the already-tested get_down_day_resilience) + DB/audit, no broker calls, no grade/admission/ranking change, SILENT (no Telegram), RECORDS ONLY
    "book_concentration",  # #452 R1 Stage 1 — correlated-book telemetry (premortem TOP risk); read-only + audit, a close-message line only when flagged
    "strength_spread_alert",  # #579 2026-09-12 — ad-hoc strength-map direction-spread crossing alert; read-only + audit, Telegram only on a genuine crossing
    "spend_alarm",  # #378 Phase 2 — daily LLM-spend alarm (budget cap + 2x-median anomaly); read-only, Telegram only on breach
    "delayed_residual",  # #489 — EOD delayed-feed residual tracker; read-only (Polygon replay + DB/audit), no broker calls
    "rt_miss_digest",  # #489 — 10:00 ET residual real-time-miss morning digest; read-only (mi_audit_log + Telegram)
    # themes / validation
    "theme_synthesis", "theme_round_trip_validator", "post_validation_check",
    "coverage_probe",  # S2 coverage loop — zero-LLM EOD blind-spot probe; shadow tables + audit only, no broker calls
    # judge / digests / briefings
    "judge_delta_digest", "catalyst_downgrade_digest", "9m_pace_digest",
    "intraday_signals_eod_digest", "eod_ep_recap", "morning_briefing",
    "close_digest",  # #479 — 16:55 ET consolidated Market Close Digest flush
    "premarket_gap_risk",  # ADR 0023 Card 5 — read-only 9:00 ET gap-through heads-up, no broker calls
    "evening_briefing", "friday_watchlist", "hud_refresh",
    "position_mgmt_judge",
    "chart_axis_shadow", "chart_axis_shadow_weekly_digest", "kill_scale_band_eval",
    "ladder_watchdog",  # #312 ADR 0022 L2 (2026-10-15; act step 2026-11-07) — nightly demotion-trigger read per paper/live strategy; registry + mi_live_trades READ, ONE audit row + its own page/episode rows, no phase/sizing/order write, no broker; on a breach ONE Telegram page with Demote / No action buttons (his press moves the phase, in ladder_press.py, never this job)
    "breakout_v1_list",  # breakout v1 PAPER phase 1 (2026-10-29) — the nightly list (mi_daily_closes + mi_security_types READ, mi_breakout_v1_list + ONE audit row WRITTEN) and ONE paper-chat Telegram naming tonight's names (only when the list is non-empty); no phase/sizing/order write, no strategy row, no broker import
    "breakout_variant_recorder",  # 2026-11-29 — breakout RULE-VARIANT recorder; mi_breakout_v1_list + mi_daily_closes + Alpaca minute-bar READ, mi_breakout_variant_path + ONE audit row WRITTEN, no phase/sizing/order write, no broker import (gate 5j), SILENT (no Telegram on a normal night)
    "htf_variant_recorder",  # 2026-11-29 — HTF BUY-POINT VARIANT recorder; mi_flag_candidates + mi_daily_closes + Alpaca minute-bar READ, mi_htf_variant_path + ONE audit row WRITTEN, no phase/sizing/order write, no broker import (gate 5j), SILENT (no Telegram on a normal night)
    "consolidation_breakout_shadow",  # #702 P6 (2026-10-17) — Consolidation Breakout forward SHADOW; mi_daily_closes + Alpaca minute-bar READ, four shadow tables + ONE audit row WRITTEN, no phase/sizing/order write, no broker import (gate 5j), SILENT (no Telegram on a normal night) — same DB-only shape as ladder_watchdog
    # data / RS / regime / crypto
    "nightly_data_pull", "baseline_refresh", "minute_volume_curves_refresh",
    "crypto_category_refresh", "crypto_nightly_ingest",
    # audits / health / methodology
    "post_eod_audit", "post_nightly_audit", "weekly_system_review", "drift_check",
    # #604 — naked_position L1 pulled out of post_eod_audit's 16:15 slot (which
    # sat inside the 16:00 stop-expiry -> 16:20 refresh gap) into these two;
    # same read-only DB check + on-breach broker read as post_eod_audit always
    # did, same INTELLIGENCE classification.
    "naked_position_pre_close_check", "naked_position_post_refresh_check",
    "monthly_backward_check_sweep", "news_quality_drift_check",
    "source_gap_finder", "backup_health_check", "telegram_poll_watchdog",
    "credit_check",  # 2026-11-10 - proactive Anthropic low-balance ledger check (api_usage READ, audit rows WRITTEN, Telegram only on a low estimate); no money path
    "weekly_cleanup",
    # model registry (#509) — INTELLIGENCE, and deliberately not execution: both
    # only read models.list + write the resolution cache/audit rows, and the boot
    # recorder is already `runs_intelligence_jobs()`-gated, so running them on
    # execution too would double-record and double-Telegram every release.
    "model_resolution_refresh", "judge_eval_divergence_check",
    "missed_job_recovery",  # #672 2026-09-20 — the ledger-derived re-run of missed daily jobs; INTELLIGENCE by construction (it excludes EXECUTION_OWNED_JOB_IDS itself and never touches the broker)
    "breadth_live_refresh",  # #723 2026-11-10 — live market breadth (Today view): Alpaca SIP snapshot READ, one JSON file + ONE audit row WRITTEN under /app/logs; no DB table, no broker import, no money path
    "cot_minutes_archive",  # 2026-11-15 - weekly COT 1-minute futures archive: yfinance READ, one gzip CSV + ONE audit row WRITTEN under /app/logs; no DB table, no broker import, no money path
    "cot_weekly",  # 2026-11-15 - COT family live ALERTS (no orders): CFTC public report READ, mi_cot_nets_weekly / mi_cot_weeks / mi_cot_index_weekly (+ mi_cot_alerts for a Friday confirmation) + ONE audit row WRITTEN, ONE paper-chat Telegram per report week; no strategy row, no broker import, no money path
    "cot_daily",  # 2026-11-15 - COT family live ALERTS (no orders): yfinance futures bars + free public calendars READ, mi_cot_calendar / mi_cot_alerts + ONE audit row WRITTEN, ONE paper-chat Telegram only when a set-up market had a failure day; no strategy row, no broker import, no money path
})


def _job_belongs_to_role(job_id: str, role: str) -> bool:
    """Does a job with `job_id` run under `role`? combined runs everything;
    execution runs only the execution-owned set; intelligence runs the rest."""
    if role == "combined":
        return True
    if role == "execution":
        return job_id in EXECUTION_OWNED_JOB_IDS
    # intelligence
    return job_id not in EXECUTION_OWNED_JOB_IDS


def _apply_role_partition(scheduler, role: str) -> dict:
    """Remove jobs this service role does NOT own, fail LOUD on a partition
    mistake (#256 W2). combined = no-op (byte-identical to pre-split).

    Three fail-loud guards (a partition bug must never silently drop a safety
    job or run a broker job in the wrong service):
      - omission (both split roles): every REGISTERED job must be classified in
        EXECUTION_OWNED_JOB_IDS or INTELLIGENCE_OWNED_JOB_IDS. An unclassified
        job would silently route to intelligence (the check_fills class) — this
        guard turns that into a loud boot failure at the cutover where it bites.
      - stale-entry (both split roles — was execution-only pre-#279): every id
        in EXECUTION_OWNED_JOB_IDS must be REGISTERED. Together with the
        omission guard this makes the partition check BIDIRECTIONAL: a renamed
        job whose partition entry went stale fails as loudly as an
        unpartitioned one, at whichever split service boots first (in execution
        the stale id would silently DROP a trade/safeguard job; in intelligence
        it's a dangling manifest entry that must not wait for the next
        execution deploy to surface). Safe in both roles because every
        execution-owned registration is unconditional by design — conditional
        jobs (order_status_reconcile_boot, added post-partition) are
        deliberately outside the set.
      - intelligence: NO execution-owned id may survive the removal.
    """
    registered = {j.id for j in scheduler.get_jobs()}
    if role == "combined":
        logger.info(f"Job partition: role=combined — all {len(registered)} jobs kept")
        return {"role": role, "kept": list(registered), "removed": []}

    # Omission guard (registered ⊆ classified). Runs only in split roles, so it
    # can never break combined-mode production boot.
    unclassified = registered - EXECUTION_OWNED_JOB_IDS - INTELLIGENCE_OWNED_JOB_IDS
    if unclassified:
        raise RuntimeError(
            f"Job partition FAILED (role={role}): unclassified registered jobs: "
            f"{sorted(unclassified)} — classify each in EXECUTION_OWNED_JOB_IDS or "
            f"INTELLIGENCE_OWNED_JOB_IDS before boot. An unclassified job would "
            f"silently route to intelligence (the check_fills omission class). "
            f"Refusing to boot."
        )

    # Stale-entry guard (EXECUTION_OWNED ⊆ registered) — the reverse direction
    # of the omission guard, in BOTH split roles (#279; execution-only before).
    missing = EXECUTION_OWNED_JOB_IDS - registered
    if missing:
        raise RuntimeError(
            f"Job partition FAILED (role={role}): expected execution jobs "
            f"not registered: {sorted(missing)} — a stale partition entry "
            f"(renamed/removed job?). In execution role a missing id would "
            f"silently DROP a trade/safeguard job. Refusing to boot."
        )

    removed = []
    for jid in registered:
        if not _job_belongs_to_role(jid, role):
            scheduler.remove_job(jid)
            removed.append(jid)
    kept = sorted(registered - set(removed))

    if role == "intelligence":
        leaked = set(kept) & EXECUTION_OWNED_JOB_IDS
        if leaked:
            raise RuntimeError(
                f"Job partition FAILED (role=intelligence): execution-owned jobs "
                f"survived: {sorted(leaked)} — a broker job must NOT run in "
                f"intelligence. Refusing to boot."
            )

    logger.info(
        f"Job partition: role={role} — kept {len(kept)}, removed {len(removed)}. "
        f"removed={sorted(removed)}"
    )
    return {"role": role, "kept": kept, "removed": sorted(removed)}


_scheduler: AsyncIOScheduler | None = None
_boot_at: datetime | None = None   # #312: when THIS process registered its jobs; the recovery sweep's first-seen stamp
_ep_scan_active = False  # Legacy — no longer gates scanning. Kept for /status display.


async def _state_alerts_step(today, theme_changelog, summary_parts: list) -> None:
    """Nightly step 8 — the theme state-change message, which rides the 18:00 ET brief when the
    pull ends before it (`evening_lines.py`). Extracted from
    _nightly_data_pull (#635 F13, 2026-09-30) so the failure surface is testable.

    Behaviour is IDENTICAL to the inline block it replaced: a failure is swallowed
    (the pull carries on) and `summary_parts` only grows on a send. What is NEW is
    that the swallow is no longer container-log-only: before, the deterioration /
    regime Telegrams could silently stop arriving and the only trace was a
    `logger.error` that rotates out on the next restart.

    Deliberately NOT `failures.append(...)` (the taxonomy's original one-liner):
    a non-empty `failures` skips `log_job_run(JOB_NIGHTLY_DATA_PULL)`, and
    `check_missed_jobs` reads that marker at boot to decide the pull "never ran" —
    so a failed alert step would re-run the WHOLE pull on the next evening restart.
    `record_job_failure` surfaces it (audit row + deduped Telegram) with no change
    to that control flow."""
    try:
        alerts, today_themes, prior_themes = await detect_state_changes(today)
        if alerts or theme_changelog:
            await send_state_alerts(alerts, theme_changelog, today_themes, prior_themes)
            total_alerts = len(alerts) + len(theme_changelog)
            logger.info(f"State alerts: {total_alerts} alerts sent")
            summary_parts.append(f"{total_alerts} state alerts")
    except Exception as e:
        logger.error(f"State alerts failed: {e}")
        await record_job_failure(
            "nightly_state_alerts", e,
            consequence="tonight's regime / theme state-change alerts did NOT go out "
                        "(deterioration, MA breaks, stage changes) — the nightly pull "
                        "itself carried on;",
        )


async def _theme_shadow_pass_step(today, correlation_clusters) -> str:
    """Nightly step 5b — the ADR-0007 shadow_v2 discovery pass, or its audited
    retirement. Returns the summary part for the nightly digest. Extracted from
    _nightly_data_pull (2026-09-13) so the per-mode decision is testable the way
    _coverage_probe_job is: mode 'on' ⇒ the stream is RETIRED (skipped, audited
    `shadow_v2_stream_retired`); 'off' / 'observe' / 'dedup_only' / error ⇒ the
    pass runs exactly as it always has. Raises into the caller's try like the
    inline code it replaced (non-fatal there)."""
    from agents.market_intelligence.db import get_theme_birth_gate_mode
    if (await get_theme_birth_gate_mode()) == "on":
        logger.info("Theme shadow pass (ADR 0007) SKIPPED — shadow_v2 stream retired (birth-gate ON)")
        await log_audit_event(
            "shadow_v2_stream_retired",
            summary="shadow_v2 discovery stream retired (theme_birth_gate mode 'on') — "
                    "a/a2 selectors run inside Lane-1 discovery",
            detail="run_theme_discovery_shadow skipped; no source='shadow_v2' rows written tonight",
        )
        return "shadow:retired"
    from agents.market_intelligence.theme_engine import run_theme_discovery_shadow
    shadow_summary = await run_theme_discovery_shadow(today, clusters=correlation_clusters)
    logger.info(f"Theme shadow pass (ADR 0007): {shadow_summary}")
    return f"shadow:{shadow_summary.get('shadow_themes', 0)}"


async def _nightly_data_pull():
    """
    Run at 5:00 PM ET (30 min after tape settles).
    Order: ingest → RS → regime → sector → themes → fundamentals → outcomes → state alerts.
    Regime runs after RS so breadth_full() can use stored mi_stock_scores.
    """
    logger.info("Nightly data pull starting...")
    from agents.market_intelligence.collector import et_today
    _today = et_today()
    today_str = _today.strftime("%Y-%m-%d")
    failures = []
    summary_parts = []
    ingested = 0
    scored = 0
    top_for_sector = None

    # 0. Skip on NYSE holidays — the 0-ingest guardrail below handles genuine Polygon failures.
    market_status = get_market_status(_today)
    if not market_status.is_trading_day:
        logger.info(
            f"Nightly pull skipped — {market_status.reason}. "
            f"No alert sent. To audit skipped days, grep logs for '[trading_calendar]'."
        )
        return

    # 0b. Splits ingest — fetch new Polygon split records + re-fetch affected
    # tickers' history with adjusted=true so cached close/volume reflect the
    # post-split denomination BEFORE today's grouped daily writes new bars.
    # Failure here is logged but non-fatal — the heuristic-free RS engine will
    # still score, and unapplied splits stay queued for the next run.
    try:
        from agents.market_intelligence.splits_ingest import run_splits_ingest
        splits_summary = await run_splits_ingest()
        if splits_summary["splits_applied_ok"] or splits_summary["splits_detected_new"]:
            summary_parts.append(
                f"splits new={splits_summary['splits_detected_new']} "
                f"applied={splits_summary['splits_applied_ok']}"
            )
    except Exception as e:
        logger.error(f"Splits ingest failed: {e}")
        failures.append(f"Splits ingest: {e}")

    # 1. Ingest today's daily closes
    # Try grouped daily first; if it fails/returns 0 (Polygon same-day restriction),
    # fall back to snapshot endpoint which works on Starter plan.
    try:
        ingested = await ingest_daily(_today)
        if ingested == 0 and _today.weekday() < 5:
            logger.warning("Grouped daily returned 0 on a weekday — falling back to snapshot")
            from agents.market_intelligence.rs_engine import ingest_from_snapshot
            ingested = await ingest_from_snapshot(_today)
        logger.info(f"Daily closes ingested: {ingested} tickers")
        await check_ingest_quality(ingested, _today)
    except Exception as e:
        logger.error(f"Daily close ingestion failed: {e}")
        failures.append(f"Daily ingestion: {e}")

    # GUARDRAIL: if no data ingested on a confirmed trading day, abort the pipeline.
    # The calendar check above already handled holidays — if we reach here with 0
    # tickers, it's a genuine Polygon failure or data issue.
    if ingested == 0 and _today.weekday() < 5:
        msg = f"Aborting nightly pull: 0 tickers ingested for {today_str} (confirmed trading day per NYSE calendar). Stale data would produce wrong signals."
        logger.error(msg)
        await notify_job_failure(JOB_NIGHTLY_DATA_PULL, msg)
        return

    # 1b. Refresh security types (weekly — classifies CS vs ETF/warrant/SPAC/etc.)
    try:
        from agents.market_intelligence.db import (
            get_security_type_names_count, get_security_types_count, upsert_security_types_batch,
        )
        types_count = await get_security_types_count()
        # Bootstrap on first run, then refresh weekly (Monday). Breakout v1 (2026-10-29): also when NO row carries a
        # stored name yet (the column is new) - the single-asset fund rule reads the name, and a fund with none is
        # excluded, so the first night after the deploy fills names instead of waiting for Monday.
        if types_count == 0 or _today.weekday() == 0 or await get_security_type_names_count() == 0:
            from agents.market_intelligence.collector import fetch_all_ticker_types
            ticker_types = await fetch_all_ticker_types()
            if ticker_types:
                stored = await upsert_security_types_batch(ticker_types)
                logger.info(f"Security types: stored {stored} tickers")
    except Exception as e:
        logger.error(f"Security types refresh failed: {e}")

    # 2. RS engine — scores, SMAs, raw returns
    try:
        rs_result = await run_rs_engine(_today)
        scored = rs_result.get("stocks_scored", 0)
        logger.info(f"RS engine: scored {scored} stocks")
        summary_parts.append(f"{scored} stocks scored")
        await check_rs_quality(scored, _today)
    except Exception as e:
        logger.error(f"RS engine failed: {e}")
        failures.append(f"RS engine: {e}")

    # 3. Regime engine — now can use full-universe breadth from stored data
    try:
        regime_result = await run_regime_engine(_today)
        regime = regime_result.get("regime", "?")
        logger.info(f"Regime: {regime}")
        summary_parts.append(f"regime={regime}")
    except Exception as e:
        logger.error(f"Regime engine failed: {e}")
        failures.append(f"Regime: {e}")

    # 4. Sector enrichment — fetch sector + industry for top RS stocks
    profile_cache: dict[str, dict] = {}  # shared across steps 4 and 4a
    try:
        from agents.market_intelligence.collector import get_fmp_profile
        from agents.market_intelligence.db import upsert_ticker_override
        from agents.market_intelligence.universe import get_description
        top_for_sector = await get_rs_leaders(today_str, limit=200, min_adv=0, min_price=0)
        sector_sem = asyncio.Semaphore(5)
        sector_map: dict[str, str] = {}
        desc_updates: dict[str, str] = {}
        async def _fetch_sector(ticker: str):
            async with sector_sem:
                profile = await get_fmp_profile(ticker)
                profile_cache[ticker] = profile
                s = profile.get("sector")
                if s:
                    sector_map[ticker] = s
                # Save industry as description for stocks without a curated one
                industry = profile.get("industry")
                if industry and not get_description(ticker):
                    desc_updates[ticker] = industry
        await asyncio.gather(*[_fetch_sector(s["ticker"]) for s in top_for_sector if not s.get("sector")])
        if sector_map:
            updated = await update_sectors_batch(_today, sector_map)
            logger.info(f"Sector enrichment: updated {updated} tickers")
            summary_parts.append(f"{updated} sectors")
        if desc_updates:
            for tk, desc in desc_updates.items():
                await upsert_ticker_override(tk, desc)
            from agents.market_intelligence.universe import apply_overrides
            apply_overrides(desc_updates)
            logger.info(f"Description enrichment: {len(desc_updates)} industry descriptions saved")

        # Data quality: sector coverage check (count pre-existing + newly fetched)
        with_sector = sum(1 for s in top_for_sector if s.get("sector") or s["ticker"] in sector_map)
        total_top = len(top_for_sector)
        if total_top > 0:
            await check_sector_quality(with_sector, total_top, _today)
    except Exception as e:
        logger.error(f"Sector enrichment failed: {e}")

    # 4a. Claude description generation — upgrade generic industry names to trading-relevant descriptions
    try:
        from agents.market_intelligence.universe import UNIVERSE_WITH_DESC, get_description
        from agents.market_intelligence.db import upsert_ticker_overrides_batch
        from agents.market_intelligence.universe import apply_overrides as _apply_overrides

        # Curated tickers from universe.py — skip these
        curated_tickers = {t for t, _ in UNIVERSE_WITH_DESC}

        # Find top RS stocks needing better descriptions
        # top_for_sector is from step 4 — if it failed, fall back to fresh query
        if top_for_sector is None:
            top_for_sector = await get_rs_leaders(today_str, limit=200, min_adv=0, min_price=0)
        candidates = []
        for s in top_for_sector:
            tk = s["ticker"]
            if tk in curated_tickers:
                continue
            desc = get_description(tk)
            # Skip if already has a trading-quality description (contains comma = multi-part = likely curated)
            if desc and "," in desc:
                continue
            candidates.append(s)

        if candidates[:40]:
            # Fetch company info — reuse profiles cached by step 4, only fetch missing ones
            from agents.market_intelligence.collector import get_fmp_profile
            profile_sem = asyncio.Semaphore(5)
            profiles: dict[str, dict] = {tk: p for tk, p in profile_cache.items()}
            need_fetch = [c["ticker"] for c in candidates[:40] if c["ticker"] not in profiles]
            async def _fetch_profile(ticker: str):
                async with profile_sem:
                    profiles[ticker] = await get_fmp_profile(ticker)
            if need_fetch:
                await asyncio.gather(*[_fetch_profile(tk) for tk in need_fetch])

            # Build batch prompt for Claude
            stock_lines = []
            tickers_to_describe = []
            for c in candidates[:40]:
                tk = c["ticker"]
                p = profiles.get(tk, {})
                name = p.get("companyName", tk)
                industry = p.get("industry", "")
                biz = p.get("description", "")[:200]
                if not (name or industry or biz):
                    continue
                tickers_to_describe.append(tk)
                stock_lines.append(f"- {tk}: {name}. Industry: {industry}. {biz}")

            if stock_lines:
                import os
                from shared.llm_client import make_async_anthropic
                from agents.market_intelligence.theme_engine import FUND_EXPOSURE_PROMPT_RULE
                client = make_async_anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))

                prompt = (
                    "Generate concise trading-relevant descriptions for these stocks. "
                    "Each description should be 3-8 words describing what the company actually does, "
                    "focused on the business that drives the stock price. Use the style of these examples:\n"
                    "- NVDA: AI/data center GPUs, inference & training chips\n"
                    "- MU: DRAM & NAND memory, HBM for AI GPUs\n"
                    "- AMAT: Semiconductor equipment, deposition & etch\n"
                    "- LLY: Pharma, GLP-1 obesity/diabetes drugs\n"
                    "- FCX: Copper & gold mining\n"
                    "- VST: Power generation, nuclear fleet\n\n"
                    + FUND_EXPOSURE_PROMPT_RULE + "\n\n"
                    "Return ONLY a JSON object mapping ticker to description. No markdown, no explanation.\n"
                    "Example: {\"ACME\": \"Industrial automation, robotics\"}\n\n"
                    "Stocks:\n" + "\n".join(stock_lines)
                )

                resp = await client.messages.create(
                    model=DESCRIPTION_MODEL,
                    max_tokens=max_tokens_for("description_backfill"),
                    messages=[{"role": "user", "content": prompt}],
                )
                # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
                from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
                await log_anthropic_call_safe(model=DESCRIPTION_MODEL,
                                               caller="description_backfill",
                                               response=resp)
                import json
                raw = first_text(resp).strip()  # #544: never content[0]
                # Strip markdown code fences if present
                if raw.startswith("```"):
                    raw = raw.split("\n", 1)[1] if "\n" in raw else raw[3:]
                    if raw.endswith("```"):
                        raw = raw[:-3]
                    raw = raw.strip()

                try:
                    desc_map = json.loads(raw)
                    if isinstance(desc_map, dict):
                        valid = {tk.upper(): desc for tk, desc in desc_map.items()
                                 if isinstance(desc, str) and desc and tk.upper() in tickers_to_describe}
                        if valid:
                            await upsert_ticker_overrides_batch(valid)
                        _apply_overrides(desc_map)
                        logger.info(f"Claude descriptions: generated {len(valid)} trading-relevant descriptions")
                        summary_parts.append(f"{len(valid)} descriptions")
                except (json.JSONDecodeError, TypeError) as e:
                    logger.warning(f"Claude description parse failed: {e}")
    except Exception as e:
        # #376: alert on credit exhaustion (deduped) before the fail-open.
        from agents.market_intelligence.llm_health import maybe_alert_credit_exhausted
        await maybe_alert_credit_exhausted("description backfill", e)
        logger.error(f"Claude description enrichment failed: {e}")

    # 4b. Quote type enrichment — classify tracked stocks as EQUITY/ETF/etc.
    try:
        from agents.market_intelligence.db import (
            get_tracked_tickers_missing_quote_type, update_quote_types_batch,
        )
        missing_qt = await get_tracked_tickers_missing_quote_type(limit=50)
        if missing_qt:
            from agents.market_intelligence.collector import get_fmp_profile
            qt_map: dict[str, str] = {}
            qt_sem = asyncio.Semaphore(5)
            async def _fetch_qt(ticker: str):
                async with qt_sem:
                    try:
                        import yfinance as yf
                        loop = asyncio.get_event_loop()
                        info = await loop.run_in_executor(None, lambda: yf.Ticker(ticker).info)
                        qt = info.get("quoteType", "EQUITY")
                        qt_map[ticker] = qt
                    except Exception as e:
                        logger.debug(f"quote-type lookup failed for {ticker}, defaulting to EQUITY: {e}")
                        qt_map[ticker] = "EQUITY"  # assume equity if lookup fails
            await asyncio.gather(*[_fetch_qt(tk) for tk in missing_qt])
            if qt_map:
                await update_quote_types_batch(qt_map)
                n_etf = sum(1 for v in qt_map.values() if v != "EQUITY")
                logger.info(f"Quote type enrichment: classified {len(qt_map)} tickers ({n_etf} non-equity)")
    except Exception as e:
        logger.error(f"Quote type enrichment failed: {e}")

    # 4.5. Correlation clustering — statistical pre-pass for theme discovery
    correlation_clusters: list[dict] = []
    try:
        from agents.market_intelligence.correlation_engine import run_correlation_clustering
        correlation_clusters = await run_correlation_clustering(_today)
        logger.info(f"Correlation clustering: {len(correlation_clusters)} clusters found")
        if correlation_clusters:
            summary_parts.append(f"{len(correlation_clusters)} corr clusters")
    except Exception as e:
        logger.warning(f"Correlation clustering failed (non-fatal): {e}")

    # 4.5. 9M EP EOD sweep — runs after data ingestion, before theme engine
    try:
        from agents.market_intelligence.ninem_detector import run_9m_eod_sweep
        _9m_count = await run_9m_eod_sweep(_today)
        if _9m_count:
            summary_parts.append(f"{_9m_count} 9M sugar babies")
    except Exception as e:
        logger.warning(f"9M EOD sweep failed (non-fatal): {e}")

    # 5. Theme engine
    theme_changelog: list[dict] = []
    try:
        themes, theme_changelog = await run_theme_engine(clusters=correlation_clusters)
        logger.info(f"Theme engine: {len(themes)} themes identified, {len(theme_changelog)} changes")
        summary_parts.append(f"{len(themes)} themes")
    except Exception as e:
        logger.error(f"Theme engine failed: {e}")
        failures.append(f"Theme engine: {e}")

    # 5b. Theme-discovery SHADOW pass (ADR 0007) — runs the new nascent-discovery
    # selectors (a/a2) on the widened assembly (c/c2) into mi_theme_candidates_shadow,
    # WITHOUT touching live mi_themes / the brief. ERROR-WRAPPED + non-fatal: a failure
    # here must NEVER break the live theme run above. Shadow-only until the N-night diff
    # validates promotion (ADR 0007 §5). Skips non-trading days with the rest of this job.
    #
    # Theme consolidation Phase 1 (operator-ruled 2026-07-27, decision 1): in mode
    # 'on' the shadow_v2 STREAM IS RETIRED — its a/a2 selectors were ported INTO
    # run_theme_engine's discovery pool first (5a above runs them), so skipping here
    # loses nothing. Fail-closed mode read: 'off'/'observe'/'dedup_only'/error ⇒ the
    # pass runs exactly as today (byte-identical — observe must change NOTHING
    # behavioral; dedup_only acts on the join verdict alone and keeps this lane —
    # 2026-09-13 split). Audited nightly when retired, never silent. The decision
    # lives in _theme_shadow_pass_step so it can be pinned per mode.
    try:
        summary_parts.append(await _theme_shadow_pass_step(_today, correlation_clusters))
    except Exception as e:
        logger.warning(f"Theme shadow pass failed (non-fatal, ADR 0007): {e}")
        # Audit the swallowed failure — a bare logger.warning let #173 die silently for
        # days (it rotates out on container restart; the DB row persists + is queryable).
        # log_audit_event is module-level (line 28); a function-local re-import here would
        # shadow it and trip the [5d] UnboundLocalError guard (refs at 452/488 precede it).
        try:
            await log_audit_event(
                "theme_discovery_shadow_failed",
                summary="Theme discovery shadow raised (non-fatal)",
                detail=f"{type(e).__name__}: {e}",
            )
        except Exception:  # loud-ok: audit-of-audit best-effort; outer logger.warning above already surfaced the real error
            pass

    # 5c. #167 NARRATIVE-theme discovery (C2/C3 rung-1, shadow) — groups same-day EP
    # alerts by SHARED CATALYST-NARRATIVE via one Sonnet call; catches cross-sector /
    # govt-policy themes the RS+correlation engine structurally misses (validated 6/2:
    # drone cohort step-b + §5 PASS). discover_narrative_themes is itself fully
    # error-wrapped; this hook is belt-and-suspenders so it can NEVER break the pull.
    try:
        from agents.market_intelligence.theme_engine import discover_narrative_themes
        narr = await discover_narrative_themes(_today)
        logger.info(f"Narrative-theme discovery (#167): {narr}")
        summary_parts.append(f"narrative:{narr.get('themes', 0)}")
        # 5c.1 THEME-ONLY story fetch (operator 2026-12-13) — on a night the lane wrote a
        # narrative, fetch the story for gappers a trade filter rejected before the scan
        # researched them (LSCC 12-03). Writes mi_theme_story_fetch only; touches no alert,
        # score, grade or universe. Self-wrapped (never raises); ~$0.011 a name, capped.
        from agents.market_intelligence.theme_story_fetch import run_theme_story_fetch
        _sf = await run_theme_story_fetch(_today, narratives_tonight=int(narr.get("themes") or 0))
        logger.info(f"Theme story fetch: {_sf}")
        summary_parts.append(f"theme_stories:{_sf.get('fetched', 0)}")
    except Exception as e:
        logger.warning(f"Narrative-theme discovery failed (non-fatal, #167): {e}")

    # 5d. #226 GRADUATION — promote qualifying shadow cohorts (5b shadow_v2 + 5c narrative) into the
    # LIVE mi_themes table (operator 2026-06-28: "graduate this ASAP" — the missing promo path was the
    # gap that let cohorts sit idle). Runs AFTER the live theme save (5a; its DELETE is now
    # source='live'-scoped so it can't clobber promoted rows) and AFTER the shadow lanes write, so it
    # reads today's fresh cohorts. Error-wrapped + non-fatal: a promote failure must NEVER break the pull.
    try:
        from agents.market_intelligence.theme_engine import promote_shadow_themes
        # #479: pass the changelog so a NEW shadow→live graduation rides the themes
        # state-change message (step 8 below) instead of a standalone ping.
        n_promoted = await promote_shadow_themes(_today, changelog=theme_changelog)
        logger.info(f"Shadow->live graduation (#226): promoted {n_promoted}")
        summary_parts.append(f"promoted:{n_promoted}")
    except Exception as e:
        logger.warning(f"Shadow->live graduation failed (non-fatal, #226): {e}")
        try:
            await log_audit_event(
                "shadow_promotion_failed",
                summary="Shadow->live graduation raised (non-fatal)",
                detail=f"{type(e).__name__}: {e}",
            )
        except Exception:  # loud-ok: outer logger.warning already surfaced the real error; audit is best-effort
            pass

    # 6. Fundamental flags — fetch for top RS stocks + theme constituents
    try:
        from agents.market_intelligence.db import get_active_themes
        rs_leaders = await get_rs_leaders(today_str, limit=40)
        fund_tickers = {s["ticker"] for s in rs_leaders}
        try:
            active_themes = await get_active_themes()
            for t in active_themes:
                for tk in (t.get("tickers") or []):
                    fund_tickers.add(tk)
        except Exception as e:
            logger.warning(
                f"fundamental flags: active-themes fetch failed, falling back to "
                f"RS-leaders-only ticker set: {e}"
            )
        fund_list = list(fund_tickers)[:80]
        if fund_list:
            flag_records = await compute_fundamental_flags(fund_list, _today)
            await upsert_fundamental_flags_batch(flag_records)
            logger.info(f"Fundamental flags: cached {len(flag_records)} tickers")
            summary_parts.append(f"{len(flag_records)} fund flags")
    except Exception as e:
        logger.error(f"Fundamental flags failed: {e}")

    # 7. Signal outcome tracker
    try:
        outcome_result = await run_outcome_tracker(_today)
        total_outcomes = outcome_result.get("total", 0)
        if total_outcomes:
            logger.info(f"Outcome tracker: {total_outcomes} outcomes computed")
            summary_parts.append(f"{total_outcomes} outcomes")
    except Exception as e:
        logger.error(f"Outcome tracker failed: {e}")

    # 7b. Missed-EP opportunity-cost telemetry — rebuild the 30-day rolling
    # window of filtered / MODERATE / HIGH-unentered alerts with forward
    # returns from mi_daily_closes. Slots after outcome tracker so all
    # daily closes are settled. Failure non-fatal: this window's rows just
    # don't refresh tonight; reconcile_missed_outcomes_categories below is
    # what stops a row that's PAST the window from freezing forever (#583).
    try:
        from agents.market_intelligence.missed_outcomes import refresh_missed_outcomes
        missed_summary = await refresh_missed_outcomes(window_days=30)
        await log_audit_event(
            "missed_outcomes_refreshed",
            f"window {missed_summary['window_start']}..{missed_summary['window_end']}: "
            f"scan_filter={missed_summary.get('scan_filter', 0)}, "
            f"moderate_alert={missed_summary.get('moderate_alert', 0)}, "
            f"high_unentered={missed_summary.get('high_unentered', 0)}",
            detail=str(missed_summary)[:500],
        )
        total = sum(v for k, v in missed_summary.items() if isinstance(v, int))
        if total:
            summary_parts.append(f"{total} missed-EP rows")
        # #583 — full-history reconcile against the CURRENT categorisation/
        # inclusion logic: prunes rows the logic no longer produces, fixes
        # any whose category drifted, backfills rows a since-shipped fix
        # should have captured but couldn't (they'd already aged past the
        # 30-day window). Every action is counted here so a spike (e.g.
        # mi_ep_alerts unexpectedly losing rows) is visible, not silent.
        # #577 (operator 2026-08-29, on reverting the extension cap to 50%): "we'll review this
        # again in future when we have more samples; also if/when we miss a real strong EP because
        # of this." Runs here because the refresh above has just settled today's outcomes. The
        # per-name arm TELEGRAMS — a real strong EP the cap blocked is his named trigger and must
        # reach him as it happens, not wait for a review he has to remember to call.
        try:
            from agents.market_intelligence.missed_outcomes import check_extension_cap_revisit
            _ext = await check_extension_cap_revisit()
            if _ext.get("names"):
                _lines = "\n".join(
                    f"• {n['ticker']} {n['alert_date']} — opened "
                    f"{(n['open_gap_pct'] or 0) * 100:+.0f}%, ran {(n['max_high_5d'] or 0) * 100:+.0f}% "
                    f"in 5 sessions ({(n['skip_reason'] or '')[:60]})"
                    for n in _ext["names"])
                await log_audit_event(
                    "extension_cap_revisit_trigger",
                    f"{len(_ext['names'])} strong EP(s) blocked by the extension cap",
                    detail=str(_ext["names"])[:900])
                for _n in _ext["names"]:   # one row per name: the watch never re-sends it
                    await log_audit_event("extension_cap_revisit_sent",
                                          f"{_n['ticker']} {_n['alert_date']}")
                # NO function-local import: `send_telegram_message` is already bound at module
                # level (line 45), and a local one would make the name LOCAL for this whole
                # function — the 2026-05-20 UnboundLocalError outage class that killed EP scans
                # for 81 minutes. Deploy gate [5c] catches it; it caught this one.
                await send_telegram_message(
                    "🔭 *Extension cap — the trigger you named*\n\n"
                    "A real setup the 50% cap blocked then doubled:\n"
                    f"{_lines}\n\n"
                    "You asked to revisit the cap if this happened. Evidence: "
                    "docs/analysis/577_extension_cap_recheck_2026-08-29.md")
            elif _ext.get("sample_ready"):
                await log_audit_event(
                    "extension_cap_sample_ready",
                    f"the 50-75% band now holds {_ext['band_n']} scoreable names "
                    f"(was 15 at the 2026-08-29 revert) — enough to re-read")
            if _ext.get("blocked_anyway"):
                # recorded, not sent: the quality filters would have blocked these with no cap at all
                await log_audit_event(
                    "extension_cap_watch_blocked_anyway",
                    f"{len(_ext['blocked_anyway'])} extended runner(s) the quality filters would also "
                    f"have blocked — not sent",
                    detail=str([(b["ticker"], str(b["alert_date"]), b["also_blocked_by"])
                                for b in _ext["blocked_anyway"]])[:900])
        except Exception as _ee:
            logger.warning(f"extension-cap revisit watch failed (non-fatal): {_ee}")

        from agents.market_intelligence.missed_outcomes import reconcile_missed_outcomes_categories
        reconcile_summary = await reconcile_missed_outcomes_categories()
        await log_audit_event(
            "missed_outcomes_reconciled",
            f"pruned={reconcile_summary['orphaned_pruned']}, "
            f"recategorized={reconcile_summary['miscategorized_fixed']}, "
            f"backfilled={reconcile_summary['missing_backfilled']}",
            detail=str(reconcile_summary)[:500],
        )
        # #197 cap+1 shadow ledger — persist every cap_blocked decision durably
        # (the missed-outcomes window rolls; the ledger must not). Telemetry-only.
        from agents.market_intelligence.missed_outcomes import record_cap_plus_one_shadow
        cap_led = await record_cap_plus_one_shadow()
        await log_audit_event(
            "cap_plus_one_shadow_recorded",
            f"ledger: {cap_led['total_ledger']} total "
            f"({cap_led['recent_window']} in 30d window)",
        )
    except Exception as e:
        logger.error(f"Missed-outcomes refresh failed: {e}")

    # 8. State-change alerts (inside the evening brief, or on their own once it has gone)
    await _state_alerts_step(_today, theme_changelog, summary_parts)

    # 9. ORB-extension shadow settlement — re-evaluate every still-open
    # counterfactual position via apply_daily_exit_step. Runs after
    # mi_daily_closes is refreshed (ingest_daily completed earlier above).
    # Failure non-fatal: rows stay open, settle next night.
    try:
        from agents.market_intelligence.broker.orb_extension_shadow import (  # exec-boundary-ok: moves-with-job (W2)
            settle_open_shadows,
        )
        shadow_summary = await settle_open_shadows(_today)
        if shadow_summary["reviewed"]:
            logger.info(f"orb_ext_shadow settlement: {shadow_summary}")
            await log_audit_event(
                "orb_extension_shadow_settled",
                f"reviewed={shadow_summary['reviewed']} settled={shadow_summary['settled']} "
                f"still_open={shadow_summary['still_open']} errors={shadow_summary['errors']}",
            )
    except Exception as e:
        logger.error(f"ORB-extension shadow settlement failed: {e}", exc_info=True)

    # Check for silent engine errors (parse failures, API errors that didn't
    # hard-fail). Body lives in _check_nightly_silent_errors (extracted
    # 2026-07-12 RED-3b so the alert wiring is unit-testable — same behavior).
    try:
        await _check_nightly_silent_errors()
    except Exception as e:
        logger.error(f"Error check after nightly run failed: {e}")

    if failures:
        await notify_job_failure(JOB_NIGHTLY_DATA_PULL, " | ".join(failures))
    else:
        await log_job_run(JOB_NIGHTLY_DATA_PULL)
        await notify_job_success(JOB_NIGHTLY_DATA_PULL, ", ".join(summary_parts))

    logger.info("Nightly data pull complete")
    return int(scored or 0)


# ── #635 F5 (2026-09-30): the sweep's `*_failed` bucket — RED-3b, generalized ─────────────
# The sweep below used to match `%error%` / `%rate_limited%` / `%api_failure%` plus ONE
# hand-carved event (`drawdown_check_unavailable`). An audit-only event named `*_failed`
# matched none of them and surfaced only in the WEEKLY review (system_review `%_failed%`)
# - a week late. `order_status_reconcile_failed` (advisor-ruled audit-only) and
# `coverage_drift_check_failed` (a crashed drift check) were exactly that shape. The rule now
# is ONE PATTERN, not a growing list of carve-outs: every `*_failed` event is swept, except
# those on the allowlist below.
#
# LIKE `_` is a single-character wildcard - escaped so the pattern means a literal "_failed".
NIGHTLY_SWEEP_FAILED_LIKE = "%\\_failed%"
# The allowlist = events whose EVERY emit site ALSO sends a Telegram about that same failure
# from inside the same function, so a nightly line would only repeat a page the operator already
# got. It is NOT "events we consider unimportant": shadow / telemetry `*_failed` events are
# deliberately swept (they are silent, and a dead observation layer is the #173 shape).
# `tests/test_v1_honesty_monitoring.py` DERIVES the emit sites from the source and fails if an
# entry's emitting FUNCTION no longer calls a Telegram sender, or names an event nothing emits.
# It checks at function level, not branch level (2026-09-30 review: removing one branch's page
# inside a function that pages elsewhere stays green) - each entry was also hand-checked that day.
# Deliberately ABSENT although they look loud: `stop_ack_remediation_failed` (silent from
# order_manager.py), `breakeven_arm_failed` (one branch hands off to a later re-protect),
# `order_status_reconcile_failed` (per-order, advisor-ruled audit-only - the headline F5 case),
# `telegram_send_failed` (the Telegram IS the thing that failed).
NIGHTLY_SWEEP_FAILED_ALLOWLIST = frozenset({
    "ep_scan_failed",                     # "EP SCAN DOWN - TRADING IMPACTED" (deduped per exception type)
    "evening_brief_send_failed",          # "Evening brief FAILED to send"
    "naked_position_remediation_failed",  # all three branches: "CRITICAL: POSITION NAKED ..."
    "orb_order_failed",                   # "auto-enter failed"
    "orb_subscribe_failed",               # "bar stream subscribe failed - 9:31 cron fallback will run"
    "partial_exit_reprotect_failed",      # "Partial exit ABORTED" / "breakeven move FAILED" (both sites)
    "stop_update_failed",                 # "STOP FAILED - position NAKED"
    "stop_refresh_failed",                # "No stop on <tickers>"
    "unfilled_cancel_failed",             # "cancel FAILED for N order(s) - investigate broker side"
})


# "This row already paged": the writers that page beside their own audit row put the outcome in its
# summary (`tg=1`). `tg=0` stays in the sweep - it can mean "below the paging threshold", never told.
_PAGED_MARK = "tg=1"


async def _check_nightly_silent_errors() -> None:
    """The sweep, plus the page for its own death (2027-01-01). Both callers only log a failure, so a
    dead sweep looked exactly like a clean night. `record_job_failure` never raises and dedupes."""
    try:
        await _sweep_silent_errors()
    except Exception as e:
        from core.job_audit import record_job_failure
        await record_job_failure(
            JOB_SILENT_ERROR_SWEEP, e, "Tonight's engine errors have not been reported to you.")
        raise


async def _sweep_silent_errors() -> None:
    """Post-nightly silent-failure surfacer (called at the end of
    _nightly_data_pull; extracted 2026-07-12 RED-3b for testability).

    Buckets by category so a flood of one type (e.g. Anthropic 5xx burst)
    collapses to a single line and doesn't drown out genuinely novel errors.

    RED-3b: `drawdown_check_unavailable` matches NONE of the LIKE patterns
    below (no "error"/"rate_limited"/"api_failure" in the name), so a
    FAIL-OPEN drawdown-breaker check was invisible here. It is now fetched
    explicitly — with a 6h window, not 2h, because the event fires at the
    16:12 ET equity-snapshot job while this check runs at the END of the
    nightly pull (17:30–18:30+); a 2h window can straddle past it.
    """
    from agents.market_intelligence.audit_events import DRAWDOWN_CHECK_UNAVAILABLE
    from agents.market_intelligence.db import hours_since_job_last_ran

    # #625 (2026-09-05) — WATERMARK, not a fixed window. The old fixed 2h lookback ran at
    # the end of the 17:00 ET nightly pull, so every job registered later (18:04-18:15, and
    # a 21:00) fired AFTER the only thing that would have shouted about their errors. None
    # of them had ever been covered. That is how #593 errored on 95 of 95 candidates in
    # silence. Sweeping from "when I last ran" means an event can be surfaced LATE, but it
    # can no longer fall through the gap between two sweeps and be lost.
    #   +1h margin so a slightly-early run cannot leave a sliver uncovered.
    #   floor 2h  — never narrower than the behaviour this replaces.
    #   cap  26h  — bounds the query on a first run or after an outage.
    # Fail SAFE, and deliberately toward MORE coverage: if the watermark read itself fails
    # we sweep the full 24h rather than narrowing. An error surfacer that goes quiet because
    # its own bookkeeping query broke is the exact failure this task exists to remove; a
    # duplicate alert is the acceptable cost.
    try:
        _elapsed = await hours_since_job_last_ran(JOB_SILENT_ERROR_SWEEP, 24)
    except Exception as e:
        logger.warning(f"silent-error sweep: watermark read failed, sweeping 24h: {e}")
        _elapsed = 24.0
    _since = min(26.0, max(2.0, _elapsed + 1.0))
    error_rows = await get_audit_log(limit=40, event_type_like="%error%", since_hours=_since)
    rate_rows = await get_audit_log(limit=40, event_type_like="%rate_limited%", since_hours=_since)
    api_rows = await get_audit_log(limit=40, event_type_like="%api_failure%", since_hours=_since)
    # #635 F5: a bigger page than the others - this bucket is rendered as COUNTS per event
    # name, so a noisy night (one row per ticker) must not be cut off at 40 and under-count.
    failed_rows = await get_audit_log(
        limit=300, event_type_like=NIGHTLY_SWEEP_FAILED_LIKE, since_hours=_since)
    safeguard_rows = await get_audit_log(
        limit=40, event_type=DRAWDOWN_CHECK_UNAVAILABLE, since_hours=max(6.0, _since),
    )
    # 2027-01-01 (alert_noise design, row 1): a fault that already paged is not repeated here. `tg=1`
    # is written when a page is TRIED, so a failed send on record in this window keeps every row. Both
    # kinds of writer leave that record: `send_telegram_message`, and `record_job_failure` for a
    # `job_failed_error` page. Asked for by name: `failed_rows` is cut at 300 on a noisy night.
    # A missed-job re-run (`jobs_recovered`) withholds its jobs' pages and answers 200, so it leaves
    # `tg=1` and no failed send; its own summary prints only the start of the first twelve.
    _pages_lost = any([await get_audit_log(limit=1, event_type=evt, since_hours=_since)
                       for evt in ("telegram_send_failed", "jobs_recovered")])
    rate_limited_types = {"validation_rate_limited", "anthropic_rate_limited",
                          "assignment_rate_limited", "discovery_rate_limited"}
    api_failure_types  = {"validation_api_failure", "assignment_api_failure",
                          "discovery_api_failure"}
    parse_error_types  = {"validation_error"}
    buckets: dict[str, list] = {"rate_limited": [], "api_failure": [],
                                 "validation_error": [], "safeguard_unavailable": [],
                                 "other": [], "failed": []}
    seen_ids: set = set()
    for r in (error_rows + rate_rows + api_rows + safeguard_rows + failed_rows):
        row_id = r.get("id") or id(r)
        if row_id in seen_ids:
            continue
        seen_ids.add(row_id)
        if not _pages_lost and _PAGED_MARK in (r.get("summary") or ""):
            continue
        evt = r.get("event_type") or ""
        if evt in rate_limited_types:
            buckets["rate_limited"].append(r)
        elif evt in api_failure_types:
            buckets["api_failure"].append(r)
        elif evt in parse_error_types:
            buckets["validation_error"].append(r)
        elif evt == DRAWDOWN_CHECK_UNAVAILABLE:
            buckets["safeguard_unavailable"].append(r)
        elif "error" in evt:
            buckets["other"].append(r)
        elif "_failed" in evt and evt not in NIGHTLY_SWEEP_FAILED_ALLOWLIST:
            buckets["failed"].append(r)
    # TRUNCATED AUDIT PAYLOADS (2026-09-10). Truncation is not an event_type — it is a marker
    # INSIDE an otherwise-normal row's detail — so none of the `%error%` patterns above can see it.
    # It was silent until a JSON parse failed by accident while verifying #486. `_fit_audit_detail`
    # now marks every truncated row; this is the surface that reads the mark, because a marker no
    # surface queries is the same silence in a new place. Deliberately NOT an audit event of its
    # own: log_audit_event writing about log_audit_event is a recursion waiting to happen.
    _trunc = 0
    try:
        _trunc = await count_truncated_audit_rows(since_hours=_since)
    except Exception as e:   # loud-ok: a diagnostic must never break the sweep it rides on
        logger.warning(f"truncated-audit-row count failed: {e}")

    total = sum(len(v) for v in buckets.values())
    if total or _trunc:
        lines = [f"⚠️ *{total} engine event(s) during nightly run:*"]
        if _trunc:
            lines.append(
                f"  ✂️ {_trunc} audit row(s) TRUNCATED — a payload exceeded the detail budget and "
                f"its tail is gone. The rows are marked `_truncated` and stay queryable, but the "
                f"content is lost; raise the budget or trim at the writer.")
        if buckets["safeguard_unavailable"]:
            # Static text only (no dynamic summary echo — an unpaired `_` in
            # legacy-Markdown 400s the send, 2026-07-05 lesson); the event
            # name is backtick-fenced for the same reason.
            lines.append(
                f"  🔴 {len(buckets['safeguard_unavailable'])} "
                f"`drawdown_check_unavailable` event(s) — drawdown breaker "
                f"FAIL-OPEN; verify 16:12 equity snapshot / Alpaca API"
            )
        if buckets["rate_limited"]:
            lines.append(
                f"  🟠 {len(buckets['rate_limited'])} Anthropic rate-limited call(s) — tickers unchanged"
            )
        if buckets["api_failure"]:
            lines.append(
                f"  🔵 {len(buckets['api_failure'])} transient Anthropic API failure(s) — will retry next run"
            )
        if buckets["validation_error"]:
            lines.append(
                f"  🟡 {len(buckets['validation_error'])} theme validation parse error(s) — tickers unchanged"
            )
        for r in buckets["other"][:5]:
            lines.append(f"  🔴 {r['summary']}")
        if len(buckets["other"]) > 5:
            lines.append(f"  …{len(buckets['other']) - 5} more")
        if buckets["failed"]:
            # #635 F5: event NAMES + counts only, backtick-fenced. Never the row's summary -
            # these carry tickers / order ids / exception text, and an unpaired `_` in
            # legacy-Markdown 400s the whole digest (2026-07-05 lesson, above). A noisy night
            # (one row per ticker) collapses to one line per event name.
            _by_name: dict[str, int] = {}
            for r in buckets["failed"]:
                _by_name[r["event_type"]] = _by_name.get(r["event_type"], 0) + 1
            _ranked = sorted(_by_name.items(), key=lambda kv: (-kv[1], kv[0]))
            for _name, _n in _ranked[:6]:
                lines.append(f"  🟠 `{_name}` ×{_n} — failed with no page of its own")
            if len(_ranked) > 6:
                lines.append(f"  …{len(_ranked) - 6} more failed event type(s)")
        lines.append("Type 'show errors' for details.")
        if await send_telegram_message("\n".join(lines)) is not True:
            raise RuntimeError(f"the digest of {total} engine event(s) could not be sent")
        from shared.telegram_hold import withholding
        if withholding():   # a missed-job re-run: nothing reached him, so the next sweep covers it again
            logger.warning(f"Nightly sweep re-run: digest of {total} events withheld, watermark not advanced")
            return
        logger.warning(f"Nightly run had {total} silent events — alerted via Telegram")

    # #625: advance the watermark LAST, and only on a clean pass. If anything above raised,
    # the watermark stays put and the next sweep re-covers this window rather than skipping
    # it — the failure mode of a watermark is a duplicate alert, never a dropped one.
    try:
        await log_job_run(JOB_SILENT_ERROR_SWEEP)
    except Exception as e:
        # Watermark did not advance — next sweep re-covers this window. Duplicate, not lost.
        logger.warning(f"silent-error sweep: watermark write failed: {e}")


async def _late_silent_error_sweep_job():
    """#625 (2026-09-05) — the SECOND sweep, after the last nightly job of the day.

    The first sweep runs at the end of the 17:00 ET nightly pull. Everything registered
    after it (18:04-18:15, and a 21:00) fired afterwards, so its errors were never seen by
    the only generic surfacer we have. This run closes the evening tail SAME-DAY; the
    watermark in `_check_nightly_silent_errors` is what guarantees nothing is lost even if
    a job is later added after THIS one too.

    `tests/test_625_late_job_error_sweep.py` fails the build if any registered cron job is
    scheduled later than this sweep — so the next late job cannot quietly re-open the gap.
    """
    try:
        await _check_nightly_silent_errors()
    except Exception as e:
        logger.error(f"Late silent-error sweep failed: {e}", exc_info=True)


def _brief_closed_reason() -> "str | None":
    """Why today's brief is not sent, or None on a session day (half days included). Operator
    2027-01-01, on the New Year's Day morning brief: "Market closed should skip brief"."""
    from agents.market_intelligence.collector import et_today
    status = get_market_status(et_today())   # fails OPEN to 'trading day'
    return None if status.is_trading_day else status.reason


async def _evening_briefing_job():
    """Run at 6:00 PM ET (3:00 PM PT) — CronTrigger hour=18 below is authoritative. Send evening
    briefing — full EOD review package. (Was mislabeled '8:00 PM' here for a while; the actual
    fire time is 18:00 ET — #479 moved/confirmed it, and assuming 8PM caused a bad deploy-timing
    call 2026-07-20. Update this string with the cron, never independently.)"""
    logger.info("Sending evening briefing...")
    try:
        closed = _brief_closed_reason()
        if closed:
            logger.info(f"Evening briefing: not sent - {closed}")
        else:
            await send_evening_briefing()
        await log_job_run(JOB_EVENING_BRIEFING)   # closed day too: no "job missing" page
    except Exception as e:
        import traceback
        logger.error(f"Evening briefing failed: {e}\n{traceback.format_exc()}")
        await notify_job_failure(JOB_EVENING_BRIEFING, str(e))
    # Theme lines no brief delivered (closed day, failed send, raise) go out on their own.
    await evening_lines.send_leftovers()


def _ep_scan_trigger() -> OrTrigger:
    """The `ep_scan` job's schedule: every 5 minutes, Mon-Fri, 07:00-09:55 ET, EXCEPT 09:00.

    WHY 09:00 IS MISSING (operator "Ok" 2026-10-17 — a duplicate-run bug fix, NOT a detection
    criterion change): `_morning_briefing_job` (CronTrigger 09:00 ET) calls `_ep_scan_job()` FIRST so
    the brief reads a fresh scan, and the old `hour="7-9", minute="*/5"` cron ALSO fired `ep_scan`
    at 09:00:00 — two full scans at the same instant (duplicate API/LLM work, and both read
    `already_alerted` before either has written). The brief keeps its scan; the cron tick is dropped.

    ONE CronTrigger cannot express this (hour x minute is a cross product: 07-09 x */5 includes
    09:00, and 09:05-09:55 needs its own minute range), hence an OrTrigger of two. Job id, grace
    time and the 09:05-09:55 + 07:00-08:55 ticks are unchanged; 09:30-09:59 and the 10:00 stop are
    untouched (`ep_scan_open` 09:31, `ep_scan_stop` 10:00, the ORB window).

    Consumers checked when this changed (all unaffected): `job_recovery.fires_at_most_daily` (an
    OrTrigger has no `.fields` -> False -> `ep_scan` stays excluded as sub-daily, as with the single
    cron); `_on_job_missed` (an unscheduled slot cannot misfire); `_ep_scan_watchdog` (counts any
    `ep_scan` success row today - 35 remain); `health_checks` job-liveness (run-DATES, not rows);
    `scripts/check_job_date_sources.registrations` (only parses a literal `CronTrigger(...)`; this was
    already non-daily). Pinned in tests/test_ep_scan_0900_duplicate.py.

    The brief's registration carries `misfire_grace_time=300` (the dropped tick's grace) so the 09:00
    scan keeps the tolerance it had: at the 1 s default a brief dispatched late is skipped, re-run by
    the recovery sweep with its Telegrams held, and a 09:00 HIGH never reaches the operator directly.

    ⚠ The brief's inline scan is NOT an `ep_scan` ledger row (it runs inside the `morning_briefing`
    audit_wrap, so its ledger trace is the `morning_briefing` row); its product is the
    `mi_ep_scan_log` rows stamped ~09:00:00. Do not wrap it in a second `audit_run`."""
    return OrTrigger([
        CronTrigger(hour="7-8", minute="*/5", day_of_week="mon-fri", timezone="America/New_York"),
        CronTrigger(hour=9, minute="5-55/5", day_of_week="mon-fri", timezone="America/New_York"),
    ])


async def _morning_briefing_job():
    """Run at 9:00 AM ET (6:00 AM PT). Send morning briefing — EP recap + regime context."""
    logger.info("Sending morning briefing...")
    try:
        # Run EP scan first so alerts are in DB before briefing reads them. This IS the 09:00 ET
        # scan: the `ep_scan` cron deliberately has no 09:00 tick (`_ep_scan_trigger`, 2026-10-17),
        # so do not remove this call without restoring that tick.
        await _ep_scan_job()
        closed = _brief_closed_reason()
        if closed:
            logger.info(f"Morning briefing: not sent - {closed}")
        else:
            await send_morning_briefing()
        await log_job_run(JOB_MORNING_BRIEFING)   # closed day too: no "job missing" page
    except Exception as e:
        import traceback
        logger.error(f"Morning briefing failed: {e}\n{traceback.format_exc()}")
        await notify_job_failure(JOB_MORNING_BRIEFING, str(e))
    await evening_lines.send_leftovers()   # last night's theme lines, if Telegram was down all evening

    # Health-guard HEARTBEAT (#370 increment 4): runs HERE (the 9 AM brief), independent of the 17:30
    # audit that hosts the null-rate + job-liveness sweeps — if THAT job dies, this still fires. OWN
    # try/except so an EP-scan or briefing failure above can't suppress the guard's own liveness check.
    try:
        from agents.market_intelligence.health_checks import run_health_heartbeat
        hb = await run_health_heartbeat()
        logger.info(f"Health heartbeat: {hb.get('status')}")
    except Exception as e:
        logger.error(f"Health heartbeat failed: {e}", exc_info=True)
        await notify_job_failure("health_heartbeat", str(e))

    # #646 (a1): did last night's 21:10 coverage verifier run at all? Hosted HERE for the
    # same reason as the heartbeat above — a different job in a different container, so
    # the verifier cannot vouch for its own liveness. Own try/except; DB-only, no broker
    # credentials needed, which is why it can live on the intelligence side.
    try:
        from agents.market_intelligence.health_checks import run_evening_verify_heartbeat
        ev = await run_evening_verify_heartbeat()
        logger.info(f"Evening coverage verifier heartbeat: {ev.get('status')}")
    except Exception as e:
        logger.error(f"Evening verify heartbeat failed: {e}", exc_info=True)
        await notify_job_failure("evening_verify_heartbeat", str(e))


async def _stood_down_closed_day(job_id: str, day: date | None = None) -> bool:
    """True on a day the NYSE is closed (alert noise row 6): the job does nothing and leaves one
    audit row, so a stand-down is provable. `day` = the job's own trade date when it has one.
    Pinned to the slot's day on a recovery re-run."""
    from shared.dates import et_today
    status = get_market_status(day or et_today())   # fails OPEN to 'trading day'
    if status.is_trading_day:
        return False
    logger.info(f"{job_id}: standing down - {status.reason}")
    await log_audit_event("job_stood_down_closed_day", f"{job_id}: {status.reason}")
    return True


def _is_first_session_of_month(day: date) -> bool:
    # The weekday test is ours: get_market_status fails open for a weekend too, which would make every
    # weekday "not the first" in a month that starts on one, and the sweep would be skipped unsaid.
    earlier = [d for n in range(1, day.day) if (d := day.replace(day=n)).weekday() < 5]
    return get_market_status(day).is_trading_day and not any(
        get_market_status(d).is_trading_day for d in earlier)


async def _monthly_backward_check_sweep_job():
    """18:00 ET on the FIRST SESSION of the month (alert noise row 6: a 1st that is a holiday or a
    weekend moves to the next session). The cron fires on the weekdays of days 1-7."""
    from shared.dates import et_today
    if not _is_first_session_of_month(et_today()):
        return
    from agents.market_intelligence.quarterly_review import quarterly_backward_check_sweep_job
    await quarterly_backward_check_sweep_job()


async def _news_quality_drift_check_job():
    if await _stood_down_closed_day("news_quality_drift_check"):
        return
    from agents.market_intelligence.news_source_quality import run_quality_check
    await run_quality_check()


async def _ep_scan_job():
    """Run every 5 minutes 7:00–9:55 AM ET, EXCEPT 09:00 (the morning brief runs this scan itself
    at 09:00 — see `_ep_scan_trigger`). Scan for EP gaps; HIGH alerts sent immediately.

    Pre-market new HIGHs: subscribed to bar stream for real-time first-bar ORB entry.
    Post-open new HIGHs: bar already closed, ORB entry triggered inline immediately.

    Stands down on a day the NYSE is closed (the crons are mon-fri, holidays included): the snapshot
    is the previous session's, and a `mi_ep_alerts` row written off it, any tier, starts that
    ticker's 60-day cooldown (RPD, 2026-12-25)."""
    from agents.market_intelligence.collector import et_today, _ET
    today = et_today()
    market_status = get_market_status(today)   # fails OPEN to 'trading day'
    if not market_status.is_trading_day:
        logger.info(f"EP scan: skipping - {market_status.reason}")
        return
    logger.info("EP scan starting...")
    try:
        from agents.market_intelligence.execution_client import subscribe_orb_candidate
        # get_pool already imported at module level (line 24); local import
        # here would shadow + cause UnboundLocalError in later refs (e.g.
        # the except handler) if a prior line raised first.
        pool = await get_pool()
        async with pool.acquire() as conn:
            already_alerted = {
                r["ticker"] for r in await conn.fetch(
                    "SELECT DISTINCT ticker FROM mi_ep_alerts WHERE alert_date = $1",
                    today,
                )
            }
        eps = await run_ep_scan()
        high_count = sum(1 for ep in eps if ep.get("score_tier") == "HIGH")
        logger.info(f"EP scan complete: {len(eps)} candidates, {high_count} HIGH")

        now_et = datetime.now(_ET)
        market_open = now_et.hour > 9 or (now_et.hour == 9 and now_et.minute >= 31)
        # ORB bracket orders are only valid in the first 14 min of the session
        # (9:31–9:44 AM ET). A HIGH first surfacing at 9:55 against a 9:30–9:31
        # ORB bar is typically placing a stop-limit buy at a level the tape has
        # already faded from; fills come hours later on dead-cat-bounce retests.
        # Matches the 15-min gate already used for EP projection.
        within_orb_window = market_open and now_et.hour == 9 and now_et.minute < 45
        new_highs_post_open = []

        # #444 mode-label sweep: both the pre-market bar-stream subscribe path
        # (below) and the out-of-ORB-window skip path (further down) attribute
        # to magna53's account — resolved lazily (at most once per scan tick,
        # only if a HIGH actually needs it) rather than unconditionally so a
        # no-HIGH scan tick costs no extra strategy lookup.
        _ep_mode_fetched = False
        _ep_account_mode: str | None = None

        async def _magna53_account_mode() -> str | None:
            nonlocal _ep_mode_fetched, _ep_account_mode
            if not _ep_mode_fetched:
                # Shared fail-open resolver (review 7/17 dedup): never aborts
                # the subscribe/skip paths; a failure emits
                # strategy_mode_resolve_error (morning error banner) instead of
                # a silent container-log line — strategy_mode_prefix(None) then says
                # "mode unknown" (main chat, #699) instead of guessing the paper default.
                from agents.market_intelligence.constants import resolve_strategy_mode_nonfatal
                _ep_account_mode = await resolve_strategy_mode_nonfatal("magna53")
                _ep_mode_fetched = True
            return _ep_account_mode

        for ep in eps:
            if ep.get("score_tier") == "HIGH" and ep["ticker"] not in already_alerted:
                # A HIGH that arrives after the ORB window says so inside its own alert (alert noise
                # row 5). The account is resolved first for the note's LIVE / PAPER tag.
                note_delivered = False
                if market_open and not within_orb_window:
                    note_mode = await _magna53_account_mode()
                    note_delivered = await send_ep_alert(ep, order_note=(
                        f"{strategy_mode_prefix(note_mode)}⏰ *ORB window closed, no order* "
                        f"({now_et.strftime('%H:%M')} ET)"))  # recovery-clock-ok: wall-clock TIME-OF-DAY label of this tick, as on the skip line below
                else:
                    await send_ep_alert(ep)
                already_alerted.add(ep["ticker"])
                logger.info(f"Sent HIGH EP alert: {ep['ticker']}")
                try:
                    # log_audit_event already imported at module level (line 24)
                    # — local import here would shadow + cause UnboundLocalError
                    # in any later-in-function ref that runs when this branch
                    # is skipped (e.g. the except handler at end of function).
                    await log_audit_event(
                        "ep_alert",
                        summary=f"HIGH EP: {ep['ticker']} gap={ep.get('gap_pct', 0):.1f}% score={ep['ep_score']:.0f}",
                        detail=f"Catalyst: {ep.get('catalyst', '')[:300]}\nAnalysis: {ep.get('claude_analysis', '')[:200]}",
                    )
                except Exception as _audit_err:
                    logger.warning("ep_alert audit row NOT written for %s (the alert itself was sent): %s", ep['ticker'], _audit_err)

                if within_orb_window:
                    # First bar already closed — trigger ORB inline, no bar stream needed
                    new_highs_post_open.append(ep["ticker"])
                elif not market_open:
                    # Pre-market — subscribe to bar stream; ORB fires when first bar closes.
                    # Threaded account_mode (#444): so a per-ticker subscribe-failure alert
                    # (bar_stream._record_subscribe_failure) labels correctly for a live HIGH.
                    await subscribe_orb_candidate(ep["ticker"], account_mode=await _magna53_account_mode())
                else:
                    # HIGH arrived after ORB window closed — no order possible. Persist a
                    # skipped-trade row + audit event + Telegram so every HIGH alert has a
                    # durable terminal state for evening brief / `/why`.
                    from agents.market_intelligence.execution_client import record_skipped_trade
                    from agents.market_intelligence.broker.skip_reasons import WINDOW_OUT_OF_ORB
                    from agents.market_intelligence.collector import et_today
                    # Attribute this skip + its alerts to the OWNING strategy's Alpaca
                    # account (magna53 = the EP strategy). Was defaulting to the legacy
                    # paper mode, so a live-money EP HIGH read as PAPER + its skip row
                    # landed under paper in the EOD summary (operator 7/8).
                    ep_mode = await _magna53_account_mode()
                    skip_msg = f"{WINDOW_OUT_OF_ORB}: detected {now_et.strftime('%H:%M')} ET"  # recovery-clock-ok: a wall-clock TIME-OF-DAY label — when the tick actually happened, which is about NOW by definition. Leave it unpinned. What keeps a stale re-run off the ORB path is the FRESHNESS rule, not this: classify_slot calls sessions_opened_between and marks a slot unrecoverable once any session has opened since it, so a 09:00 slot dies at 09:30 and the only live recovery window is roughly [09:00, 09:30) — where the slot and the real clock both satisfy `hour==9 and minute<45` anyway (ORB_QUIET 09:25-10:05 is belt-and-braces). Pinning would make the text claim a time the scan never ran at, and would drop the safe default if that freshness rule ever loosened. (#672, corrected 2026-09-20.)
                    try:
                        await record_skipped_trade(
                            ep["ticker"], et_today(), ep, None, skip_msg,
                            signal_type="magna53", account_mode=ep_mode,
                        )
                    except Exception as ins_e:
                        # NON-NEGOTIABLE (feedback_no_silent_trading_failures): a
                        # logger.error-only swallow here is EXACTLY what hid the
                        # LZB gap for ~4 days — the daily invariant caught it, we
                        # didn't. Make the write-failure LOUD. The immediate
                        # Telegram below is the real-time alert; the audit row
                        # (named `*_error` so it matches the '%error%' surfacer)
                        # is the durable backstop for `show errors` + the Sunday
                        # weekly review (7d window).
                        logger.error(f"Could not insert out-of-ORB skip for {ep['ticker']}: {ins_e}")
                        try:
                            await log_audit_event(
                                "skip_row_write_error",
                                f"{ep['ticker']} out-of-ORB skip row NOT persisted — "
                                f"{type(ins_e).__name__}: {ins_e}",
                            )
                        except Exception as _audit_err:
                            logger.warning("skip_row_write_error audit row NOT written for %s: %s", ep['ticker'], _audit_err)
                        await send_telegram_message(
                            f"{strategy_mode_prefix(ep_mode)}🚨 *{ep['ticker']}* skip-row write FAILED "
                            f"({type(ins_e).__name__}) — HIGH alert has no terminal "
                            f"state; check execution service"
                        )
                    try:
                        # NOTE: do NOT `from ... import log_audit_event` here —
                        # it's imported at module level + referenced earlier in
                        # this function, so a local import would shadow and
                        # cause UnboundLocalError (2026-05-20 ep_detector bug).
                        await log_audit_event("orb_out_of_window", f"{ep['ticker']} — {skip_msg}")
                    except Exception as _audit_err:
                        logger.warning("orb_out_of_window audit row NOT written for %s: %s", ep['ticker'], _audit_err)
                    if note_delivered is not True:   # the alert did not land: say it on its own
                        await send_telegram_message(
                            f"{strategy_mode_prefix(ep_mode)}⏰ *{ep['ticker']}* HIGH EP arrived {now_et.strftime('%H:%M')} ET — "  # recovery-clock-ok: a wall-clock TIME-OF-DAY label — when the tick actually happened, which is about NOW by definition. Leave it unpinned. What keeps a stale re-run off the ORB path is the FRESHNESS rule, not this: classify_slot calls sessions_opened_between and marks a slot unrecoverable once any session has opened since it, so a 09:00 slot dies at 09:30 and the only live recovery window is roughly [09:00, 09:30) — where the slot and the real clock both satisfy `hour==9 and minute<45` anyway (ORB_QUIET 09:25-10:05 is belt-and-braces). Pinning would make the text claim a time the scan never ran at, and would drop the safe default if that freshness rule ever loosened. (#672, corrected 2026-09-20.)
                            f"ORB window closed, no order"
                        )
                    logger.info(f"EP {ep['ticker']}: outside ORB window ({now_et.strftime('%H:%M')} ET) — alert sent, no order")  # recovery-clock-ok: a wall-clock TIME-OF-DAY label — when the tick actually happened, which is about NOW by definition. Leave it unpinned. What keeps a stale re-run off the ORB path is the FRESHNESS rule, not this: classify_slot calls sessions_opened_between and marks a slot unrecoverable once any session has opened since it, so a 09:00 slot dies at 09:30 and the only live recovery window is roughly [09:00, 09:30) — where the slot and the real clock both satisfy `hour==9 and minute<45` anyway (ORB_QUIET 09:25-10:05 is belt-and-braces). Pinning would make the text claim a time the scan never ran at, and would drop the safe default if that freshness rule ever loosened. (#672, corrected 2026-09-20.)

        # ORB entry is EXECUTION-owned (#256 W2): route through the facade so
        # the split hands it to the execution service without changing this site
        # again. inprocess = byte-identical direct call to _orb_monitor_job.
        from agents.market_intelligence.execution_client import trigger_orb_entry
        if new_highs_post_open:
            logger.info(f"Post-open new HIGHs {new_highs_post_open} — triggering ORB entry via execution facade")
            await trigger_orb_entry(trigger="post_open_new_high")
        elif within_orb_window and now_et.minute == 31:
            # 9:31 open scan: always run ORB as fallback for pre-market HIGHs
            # bar_stream handles them in real-time, but if stream was unhealthy or missed
            # a subscription, process_new_alerts_live skips already-processed tickers safely.
            logger.info("9:31 ORB fallback: checking for unprocessed pre-market HIGHs")
            await trigger_orb_entry(trigger="cron_9_31")

    except Exception as e:
        import traceback
        tb_str = traceback.format_exc()
        logger.error(f"EP scan failed: {e}\n{tb_str}")

        # Durable audit-log record FIRST — guarantees a DB row even if
        # Telegram fails (silent-failure class fix: don't rely on a single
        # surfacing channel for trading-path failures).
        # 2026-05-20: morning EP-scan UnboundLocalError fired 17× over
        # 1h21m. Operator noticed via missing-alerts symptom, not via the
        # existing notify_job_failure call. Adding redundant durable
        # surfacing + escalated framing + dedup.
        exc_type = type(e).__name__
        try:
            await log_audit_event(
                "ep_scan_failed",
                f"{exc_type}: {str(e)[:300]}",
                # detail param accepts JSON string
                __import__('json').dumps({
                    "exception_type": exc_type,
                    "traceback_tail": tb_str[-1500:],
                }),
            )
        except Exception as audit_e:
            logger.error(f"audit_log write also failed: {audit_e}")

        # Dedup Telegram: identical-exception failures within the last 1h
        # → audit-only (no Telegram spam). FIRST occurrence is LOUD with
        # escalated framing. EP-scan failure = no alerts fire = missed
        # trades. Trading-path class, treated like CRMD.
        _suppress_tg = False
        try:
            pool_d = await get_pool()
            async with pool_d.acquire() as conn_d:
                prior = await conn_d.fetchrow("""
                    SELECT 1 FROM mi_audit_log
                    WHERE event_type = 'ep_scan_failed'
                      AND summary LIKE $1
                      AND created_at > NOW() - INTERVAL '1 hour'
                      AND created_at < NOW() - INTERVAL '1 second'
                    LIMIT 1
                """, f"{exc_type}:%")
                _suppress_tg = prior is not None
        except Exception as _dedup_err:
            logger.warning("ep_scan_failed Telegram dedup lookup failed - sending the page (fail-open): %s", _dedup_err)
            _suppress_tg = False  # fail-open

        if not _suppress_tg:
            try:
                await send_telegram_message(
                    f"🚨 *EP SCAN DOWN — TRADING IMPACTED*\n"
                    f"`{exc_type}`: {str(e)[:200]}\n"
                    f"_No HIGH EP alerts will fire until this is fixed._\n"
                    f"_Logs: `docker logs apollo-market --since 5m`_"
                )
            except Exception as tg_e:
                # Telegram itself failed — log loud. The audit-log row above
                # is the durable record either way.
                logger.error(f"EP_SCAN_DOWN Telegram alert also failed: {tg_e}")
        # NOTE: not calling notify_job_failure here — the escalated TG above
        # IS the failure notification, with explicit trading-impact framing.
        # notify_job_failure was the previous (less loud) version; adding it
        # AGAIN would produce a second un-deduped Telegram per scan tick
        # (3-message spam pattern observed during synthetic test 2026-05-20).


async def _delayed_residual_job():
    """#489 — EOD delayed-feed residual tracker. Records the QUALITY in-window (9:31-9:44) 10%-crossers
    the ~16-min Polygon detection delay made us miss + whether the 5% hybrid would catch each.

    #490 §9.4 (operator-signed 2026-07-24): the O-9 escalation trigger is RETIRED — its question
    ("escalate to full-RT?") was consumed by the #490 ruling, and its metric ran on the wrong (close)
    basis. This job now (a) stamps CROSS-basis forward outcomes, (b) runs the RT-2/RT-4 proof-join
    (every hybrid_caught=false row on a shadow/cutover day must have a same-day
    `ep_rt_universe_catch`), and (c) logs the regression-monitor stats (post-cutover the residual
    count should trend ~0 — a sustained nonzero = the overlay is leaking)."""
    from agents.market_intelligence.ep_delayed_residual import (
        run_delayed_residual_scan, backfill_residual_outcomes,
        residual_regression_stats, rt_shadow_capture_join)
    from shared.dates import et_today as _et_today
    run_date = _et_today().strftime("%Y-%m-%d")   # #672: the DATA day — pinned on a recovery re-run
    missed, residual = await run_delayed_residual_scan(run_date)
    logger.info(f"delayed_residual_job {run_date}: {missed} missed, {residual} residual beyond hybrid")
    # G3: stamp forward outcomes on settled misses (cross-basis since #490 §9.4).
    await backfill_residual_outcomes()
    stats = await residual_regression_stats()
    logger.info(f"residual regression monitor: count={stats['count']} median_fwd5d={stats['median_fwd5d']}")
    # #490 RT-2/RT-4 proof-join — only meaningful once the Pass-0 overlay is fetching (the master
    # env flag); before that there are no catch events and 0-coverage would be pure noise.
    from agents.market_intelligence.ep_detector import EP_RT_UNIVERSE_ENABLED
    if EP_RT_UNIVERSE_ENABLED:
        join = await rt_shadow_capture_join(run_date)
        await log_audit_event(
            "ep_rt_shadow_capture",
            f"{run_date}: {join['caught_by_rt']}/{join['residual_total']} residual crossers had a "
            f"same-day ep_rt_universe_catch"
            + (f" — MISSING: {', '.join(join['missing'])}" if join["missing"] else ""),
            json.dumps({"run_date": run_date, **join}))
        if join["missing"]:
            # In shadow this is an RT-2 gate-1 miss to explain; post-flip (RT-4) it is the
            # regression alarm — the overlay leaked a catchable name. Audit-only here; the
            # existing 🔴 residual Telegram in run_delayed_residual_scan already surfaces
            # miss days loudly (digest-only surfacing per the 7/21 noise ruling).
            from agents.market_intelligence.db import get_runtime_toggle
            if await get_runtime_toggle("ep_rt_universe_authoritative",
                                        "EP_RT_UNIVERSE_AUTHORITATIVE", default=False):
                await log_audit_event(
                    "ep_rt_postcutover_residual_regression",
                    f"{run_date}: {len(join['missing'])} residual crosser(s) with NO rt catch under "
                    f"AUTHORITATIVE overlay — the overlay is leaking: {', '.join(join['missing'])}",
                    json.dumps({"run_date": run_date, "missing": join["missing"]}))


async def _paper_trade_tracker_job():
    """Run at 4:45 PM ET. Simulate Day 1 for new EPs, update trailing stops on open positions.
    Skipped when LIVE_TRADING_ENABLED=true — the live Alpaca path is the single source of truth."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if LIVE_TRADING_ENABLED:
        logger.info("Paper trade tracker: skipped (live trading enabled — Alpaca is source of truth)")
        return
    logger.info("Paper trade tracker starting...")
    try:
        summary = await run_paper_trade_tracker()
        msg = format_tracker_telegram(summary)
        await send_telegram_message(msg)
        logger.info("Paper trade tracker complete")
    except Exception as e:
        import traceback
        logger.error(f"Paper trade tracker failed: {e}\n{traceback.format_exc()}")
        await notify_job_failure("paper_trade_tracker", str(e))


async def _orb_monitor_job(trigger: str = "cron"):
    """Process HIGH EP alerts: fetch first bar, place buy stop at ORB high.
    Called from two paths:
    - 9:31 AM fallback (trigger="cron_9_31"): pre-market HIGH alerts, bar just closed
    - Inline from _ep_scan_job (trigger="post_open_new_high"): at-open upgrades"""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    logger.info(f"ORB monitor starting [{trigger}]...")
    try:
        from agents.market_intelligence.broker.live_tracker import process_new_alerts_live  # exec-boundary-ok: moves-with-job (W2)
        results = await process_new_alerts_live(trigger=trigger)
        entered = sum(1 for r in results if r.get("action") in ("auto_entered", "proposed"))
        skipped = sum(1 for r in results if r.get("action") in ("filtered", "skipped", "blocked"))
        logger.info(f"ORB monitor [{trigger}]: {entered} entered, {skipped} skipped, {len(results)} total")
    except Exception as e:
        import traceback
        logger.error(f"ORB monitor failed: {e}\n{traceback.format_exc()}")
        await notify_job_failure("orb_monitor", str(e))


async def _check_fills_job():
    """Fallback fill checker — only runs if WebSocket stream is unhealthy."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return

    # Skip if WebSocket stream is handling fills
    try:
        from agents.market_intelligence.broker.trade_stream import get_stream_status  # exec-boundary-ok: moves-with-job (W2)
        status = get_stream_status()
        if status["healthy"] and status["task_alive"]:
            logger.debug("Stream healthy, skipping polling fill check")
            return
    except ImportError:
        pass  # trade_stream not available — always poll

    logger.warning("Stream unhealthy, running fallback fill check")
    try:
        from agents.market_intelligence.broker.order_manager import check_fills  # exec-boundary-ok: moves-with-job (W2)
        results = await check_fills()
        if results:
            logger.info(f"Fallback fill check: {len(results)} updates")
    except Exception as e:
        import traceback
        logger.error(f"Fallback fill check failed: {e}\n{traceback.format_exc()}")
        # #501 F3: this handler was container-log ONLY — and it only runs when
        # the WS stream is already down, so a failure here was a DOUBLE outage
        # nobody could see. Audit row + deduped Telegram (one per hour), consequence
        # first; still swallowed (mirrors orb_monitor / the flag scans three lines
        # away). Residual: audit_wrap still records this run as 'success'.
        await record_job_failure(
            "check_fills", e,
            consequence="the WS-outage FALLBACK fill checker is DOWN while the trade "
                        "stream is unhealthy — fills and stop-fills are UNOBSERVED "
                        "until it recovers;",
        )


async def _stream_health_watchdog():
    """Check if the trade stream is alive. Restart if dead."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    try:
        from agents.market_intelligence.broker.trade_stream import get_stream_status, start_trade_stream  # exec-boundary-ok: moves-with-job (W2)
        status = get_stream_status()
        if not status["task_alive"]:
            logger.warning("Stream watchdog: task not alive, restarting")
            await send_telegram_message("⚠️ Trade stream died, restarting...")
            asyncio.create_task(start_trade_stream())
    except Exception as e:
        logger.error(f"Stream watchdog error: {e}")
        # #501 F3: the mechanism that RESTARTS a dead trade stream was itself
        # log-only on failure. Same shared surface as check_fills (deduped 1/h).
        await record_job_failure(
            "stream_health_watchdog", e,
            consequence="the watchdog that RESTARTS a dead trade stream is itself "
                        "failing — a dead stream would stay dead and fills would go "
                        "unobserved;",
        )


async def _post_close_stop_refresh_job():
    """Run at 4:20 PM ET. Put a GTC stop on every open position for the next session.

    ⚖ Operator 2026-08-04: *"do we have a stop always during market hours"* — until
    this job the answer was no for the first five minutes of every session. The entry
    bracket's stop leg is DAY and dies at the 16:00 close; the morning refresh only
    re-placed it at 09:35. Placing it now means the position arrives at the open
    already protected. Slotted at 16:20 — after eod_cleanup (16:05) and the order
    reconcile (16:15), so the expired leg is already known dead.
    """
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    try:
        from agents.market_intelligence.broker.live_tracker import post_close_stop_refresh  # exec-boundary-ok: moves-with-job (W2)
        count = await post_close_stop_refresh()
        logger.info(f"Post-close stop refresh: {count} stops placed")
    except Exception as e:
        logger.error(f"Post-close stop refresh failed: {e}")
        await notify_job_failure("post_close_stop_refresh", str(e))


async def _morning_stop_refresh_job():
    """Run at 9:35 AM ET. Refresh stop orders for Day 2+ positions."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    try:
        from agents.market_intelligence.broker.live_tracker import morning_stop_refresh  # exec-boundary-ok: moves-with-job (W2)
        count = await morning_stop_refresh()
        logger.info(f"Morning stop refresh: {count} stops refreshed")
    except Exception as e:
        logger.error(f"Morning stop refresh failed: {e}")
        await notify_job_failure("morning_stop_refresh", str(e))


async def _position_coverage_check_job():
    """Run every ~15 min, 09:31-15:55 ET (#527 DoD's stated window). #527 market-hours
    coverage DETECTOR — reads BROKER truth for every LIVE open position and confirms a
    live sell-stop covers it. DETECTOR ONLY: never places/cancels/repairs an order
    (`_ensure_stop_coverage` owns repair). Silent on a normally-covered book; Telegrams
    + writes `position_unprotected` on a real gap, deduped to once per trade per
    session. See `order_manager.check_position_coverage` for the full contract.

    ⚠ The cron slot below (`hour="9-15", minute="*/15"`) follows `track_position_extremes`'s
    REGISTRATION idiom, but fires wider than 09:31-15:55 — at 9:00/9:15 a Day-2+
    position genuinely EXISTS in mi_live_trades (unlike track_position_extremes, whose
    early fires ARE no-ops for lack of intraday bar data). The guard below enforces the
    DoD's stated window explicitly rather than relying on the cron slot alone (advisor
    review, #527) — so a 9:00/9:15 tick no-ops here, in code, not by accident of what
    data happens to exist yet.
    """
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    now_et = datetime.now(_ET)
    if not (
        (now_et.hour == 9 and now_et.minute >= 31)
        or (10 <= now_et.hour <= 14)
        or (now_et.hour == 15 and now_et.minute <= 55)
    ):
        return
    try:
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            check_position_coverage,
        )
        result = await check_position_coverage()
        if result["gaps"] or result["check_failed"]:
            logger.warning(
                f"position_coverage_check: examined {result['examined']}, "
                f"gaps {len(result['gaps'])}, check_failed {len(result['check_failed'])}"
            )
    except Exception as e:
        logger.error(f"Position coverage check failed: {e}")
        await notify_job_failure("position_coverage_check", str(e))


async def _stop_coverage_repair_retry_job():
    """Run every 5 min, 09:31-15:55 ET (#596). Re-drives `_ensure_stop_coverage`
    for trades whose coverage repair FAILED earlier today.

    WHY IT EXISTS: a failed repair used to produce ONE 🚨 Telegram and nothing
    else. `position_coverage_check` (above) only DETECTS by design, and the next
    scheduled REPAIR is `sync_positions` inside `eod_cleanup` at 16:05 ET — so a
    09:31 failure could leave a position unprotected for the whole session.
    This is the SAME signed repair (#523/#151) driven again, not a second
    order-emission mechanism: every order decision stays inside
    `_ensure_stop_coverage`, which re-reads broker truth each pass.

    Bounded by `_COVERAGE_RETRY_MAX_ATTEMPTS` per trade per ET day, and silent
    on a healthy book (no failure row today → nothing selected). The window
    guard is enforced HERE rather than left to the cron slot, for the same
    reason `_position_coverage_check_job` does it: the hour="9-15" registration
    idiom fires wider than the intended window.
    """
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    now_et = datetime.now(_ET)
    if not (
        (now_et.hour == 9 and now_et.minute >= 31)
        or (10 <= now_et.hour <= 14)
        or (now_et.hour == 15 and now_et.minute <= 55)
    ):
        return
    try:
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            retry_failed_coverage_repairs,
        )
        result = await retry_failed_coverage_repairs()
        if result["retried"] or result["exhausted"]:
            logger.warning(
                f"stop_coverage_repair_retry: examined {result['examined']}, "
                f"retried {result['retried']}, resolved {result['resolved']}, "
                f"exhausted {result['exhausted']}"
            )
    except Exception as e:
        logger.error(f"Stop coverage repair retry failed: {e}")
        await notify_job_failure("stop_coverage_repair_retry", str(e))


async def _sdk_pool_rollup_job():
    """Every 5 minutes, every day (#664). Flushes the in-memory `_sdk` thread-pool
    telemetry (slot wait per call, depth vs the pool's width, callers that timed
    out and how long their thread kept its slot) into ONE `sdk_pool_rollup`
    audit row, plus `sdk_pool_saturated` when any call in the interval had to
    wait for a thread. Writes nothing for an idle interval.

    Deliberately NOT audit_wrap'd — same reasoning as `telegram_poll_watchdog`:
    288 self-guarding telemetry runs a day would only spam mi_job_runs. Its own
    failure is logged at ERROR; `log_audit_event` itself never raises.
    Execution-owned because the pool it measures is the one a stop placement
    borrows from — each service role's process has its own executor.
    """
    try:
        from agents.market_intelligence.broker.sdk_pool_telemetry import flush_to_audit_log  # exec-boundary-ok: execution-owned job flushing the execution process's own in-memory pool telemetry (#664)
        await flush_to_audit_log()
    except Exception as e:
        logger.error(f"sdk_pool_rollup failed (telemetry interval lost, broker calls unaffected): {e}")


async def _premarket_gap_risk_job():
    """Run at 9:00 AM ET (pre-market). Heads-up if an open position is trading BELOW its
    stop pre-market (may gap THROUGH at the open). Read-only telemetry, no order action —
    ADR 0023 Card 5. NOT gated on LIVE_TRADING_ENABLED (the heads-up is useful even when
    submits are paused; it reads positions, never trades)."""
    try:
        from agents.market_intelligence.briefing import premarket_gap_risk_scan
        n = await premarket_gap_risk_scan()
        logger.info(f"Premarket gap-risk scan: {n} at-risk position(s) alerted")
    except Exception as e:
        logger.error(f"Premarket gap-risk scan failed: {e}")
        await notify_job_failure("premarket_gap_risk", str(e))


async def _time_stop_scan_job():
    """Run at 4:55 PM ET (Mon-Fri). Identify 9M Day 2 meanderers eligible
    for operator-confirm time-stop and Telegram-alert them.

    Discriminator (#91, 2026-05-23):
      - signal_type = '9m_day2' (narrow scope; MAGNA53 has different
        hold-time dynamics — BW at day 11 still working)
      - trading days since fill >= 5 (gives the slow-runner shape
        room to start, e.g. GOOGL +6.8% peak at later days)
      - highest_price_seen excursion < +3% (excludes positions that
        had a real run — PURR-class +13% spike followed by fade is
        a partial-take/breakeven-trail issue, not a meanderer issue)
      - status = 'filled' (only currently-open positions)

    No actual exit fired — operator confirms via /timestop TICKER
    command (operator_only automation_class per ADR 0004).

    Slots after live_position_update (4:45) + shadow_orb_exit (4:50)
    + before data_pull (5:00). Single-pass query; lightweight.
    """
    pool = await get_pool()
    candidates: list[dict] = []
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT id, ticker, alert_date, filled_at::date AS filled_d,
                   entry_price, stop_price, remaining_shares,
                   highest_price_seen, lowest_price_seen,
                   -- Compute trading-days-since-fill explicitly (hold_days
                   -- is calendar days, weekends inflate it).
                   (SELECT COUNT(*)::int FROM generate_series(
                        filled_at::date + 1, CURRENT_DATE, '1 day') s
                    WHERE EXTRACT(DOW FROM s) BETWEEN 1 AND 5) AS trading_days
            FROM mi_live_trades
            WHERE status = 'filled'
              AND signal_type = '9m_day2'
              AND filled_at IS NOT NULL
              AND entry_price > 0
              AND highest_price_seen IS NOT NULL
        """)
        for r in rows:
            entry = float(r["entry_price"])
            high = float(r["highest_price_seen"]) if r["highest_price_seen"] is not None else None
            if high is None or entry <= 0:
                continue
            high_excur_pct = (high - entry) / entry * 100.0
            trading_days = r["trading_days"] or 0
            # Discriminator gate: >=5 trading days AND high excursion <+3%
            if trading_days >= 5 and high_excur_pct < 3.0:
                candidates.append({
                    "id": r["id"],
                    "ticker": r["ticker"],
                    "trading_days": trading_days,
                    "entry": entry,
                    "stop": float(r["stop_price"]) if r["stop_price"] else None,
                    "shares": float(r["remaining_shares"]) if r["remaining_shares"] else 0,
                    "high_excur_pct": high_excur_pct,
                    "low_excur_pct": (
                        (float(r["lowest_price_seen"]) - entry) / entry * 100.0
                        if r["lowest_price_seen"] else None
                    ),
                })

    if not candidates:
        logger.info("time_stop_scan: no candidates")
        return 0

    # Same-day audit dedup pattern (#85/#89 shape) — log time_stop_candidate
    # once per (ticker, ET date). Re-runs of the EOD scan don't inflate the
    # audit count and don't re-Telegram the same set.
    new_candidates: list[dict] = []
    async with pool.acquire() as conn:
        for c in candidates:
            prior = await conn.fetchrow("""
                SELECT 1 FROM mi_audit_log
                WHERE event_type = 'time_stop_candidate'
                  AND summary LIKE $1
                  AND (created_at AT TIME ZONE 'America/New_York')::date
                      = (NOW() AT TIME ZONE 'America/New_York')::date
                LIMIT 1
            """, f"{c['ticker']} 9m_day2%")
            if prior is None:
                await log_audit_event(
                    "time_stop_candidate",
                    f"{c['ticker']} 9m_day2 — "
                    f"trading_days={c['trading_days']} "
                    f"high_excur={c['high_excur_pct']:+.2f}% "
                    f"low_excur={c['low_excur_pct']:+.2f}%"
                    if c['low_excur_pct'] is not None else
                    f"{c['ticker']} 9m_day2 — "
                    f"trading_days={c['trading_days']} "
                    f"high_excur={c['high_excur_pct']:+.2f}%"
                )
                new_candidates.append(c)

    # No Telegram (alert noise row 7, 2027-01-01): the 9M day-2 entry is retired. The
    # `time_stop_candidate` row above is the record; `/timestop` still works.
    if new_candidates:
        logger.info(f"time_stop_scan: {len(new_candidates)} candidate(s) recorded")

    return len(new_candidates)


_PARTIAL_EXIT_SCAN_LEAD = timedelta(minutes=15)
# The two registered slots (ET). A session close that is 15 minutes after neither is one no slot
# runs before — paged, never a quiet stand-down.
_PARTIAL_EXIT_SCAN_SLOTS = (_dt_time(12, 45), _dt_time(15, 45))


def _partial_exit_scan_now() -> datetime:
    """The scan's clock (ET). A seam so the half-day tests can set the time."""
    return datetime.now(_ET)


def _partial_exit_scan_due(now_et: datetime) -> tuple[bool, str]:
    """Is `now_et` inside the scan's window — the 15 minutes before today's REAL session close?

    Regular day (close 16:00): 15:45:00–15:59:59, which holds the 15:45 slot and its whole 600 s
    misfire grace, so a regular day behaves exactly as before. Half day (close 13:00): 12:45–12:59,
    the `partial_exit_scan_early_close` slot. Outside the window nothing acts:
      'market_closed'           not an NYSE trading day (a weekday holiday; one info line, no page)
      'before_window'           the 12:45 slot on a regular day (every ordinary day; silent)
      'session_closed'          the 15:45 slot on a half day — the 12:45 slot was the day's run
      'session_closed_no_slot'  the session shut at a time neither slot precedes (paged)
    The close is `trading_calendar.session_close_time`, which falls back to 16:00 on a calendar
    error — the 15:45 run then goes ahead as it always did. PURE apart from the calendar reads."""
    # Checked first: on a non-session `session_close_time` falls back to 16:00, so Christmas looked due.
    # `get_market_status` fails OPEN to 'trading day'.
    if not get_market_status(now_et.date()).is_trading_day:
        return False, "market_closed"
    close = session_close_time(now_et.date())
    close_dt = datetime.combine(now_et.date(), close, tzinfo=_ET)
    start_dt = close_dt - _PARTIAL_EXIT_SCAN_LEAD
    if now_et >= close_dt:
        if start_dt.time() in _PARTIAL_EXIT_SCAN_SLOTS:
            return False, "session_closed"
        return False, "session_closed_no_slot"
    if now_et < start_dt:
        return False, "before_window"
    return True, "due"


async def _partial_exit_scan_early_close_job():
    """Run at 12:45 PM ET. The half-day slot of `_partial_exit_scan_job` — the same scan, 15 minutes
    before a 13:00 close (the day after Thanksgiving, Christmas Eve). On a regular day the scan's own
    window check (`_partial_exit_scan_due`) makes this a no-op; on a half day it makes the 15:45 slot
    the no-op, so the scan runs exactly once per session, before the close. Execution-owned."""
    await _partial_exit_scan_job()


async def _partial_exit_scan_job():
    """Run at 3:45 PM ET (DURING market hours). Day 3-5 partial-profit exits.

    #361 (2026-06-23): the partial-profit decision was SPLIT OUT of the 4:45 PM
    `_live_position_update_job` into this dedicated market-hours trigger. WHY:
    the 4:45 job fires AFTER the 16:00 ET close, so a partial's stop-replace
    parked in `pending_replace` until the next session open — both old+new stops
    reserved the shares (qty_available=0) and the partial aborted. At 3:45, the
    stop-replace settles in ~0.2s and the sell fills. The partial decision LOGIC
    is unchanged (single source of truth in apply_daily_exit_step); only the
    trigger time moved. Execution-side job (partials touch the broker) →
    registered in EXECUTION_OWNED_JOB_IDS. Guards mirror _live_position_update_job
    exactly (LIVE_TRADING_ENABLED gate, try/except + notify_job_failure, the
    moves-with-job import pattern).
    """
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    # 2026-11-30 (TENB 1579): the scan acts only in the 15 minutes before the REAL session close.
    # Fri 2026-11-27 closed at 13:00; this job ran at 15:45 on a shut market, and the breakout stall
    # cut cancelled the stop and queued a sale that could not fill until Monday's open.
    due, why = _partial_exit_scan_due(_partial_exit_scan_now())
    if not due:
        if why == "session_closed_no_slot":
            await notify_job_failure(
                "partial_exit_scan",
                "the session closed early at a time neither scan slot (12:45 / 15:45 ET) runs "
                "before — no partial-exit scan ran today")
        elif why == "session_closed":
            logger.info("Partial-exit scan: the session has already closed (half day — the 12:45 "
                        "slot is the day's run); standing down")
        elif why == "market_closed":
            logger.info("Partial-exit scan: not a trading day; standing down")
        return
    logger.info("Partial-exit scan starting (market hours, 15 min before the close)...")
    try:
        from agents.market_intelligence.broker.live_tracker import (  # exec-boundary-ok: moves-with-job (W2)
            run_partial_exits,
        )
        results = await run_partial_exits()
        logger.info(f"Partial-exit scan complete: {len(results)} positions scanned")
    except Exception as e:
        import traceback
        logger.error(f"Partial-exit scan failed: {e}\n{traceback.format_exc()}")
        await notify_job_failure("partial_exit_scan", str(e))


async def _live_position_update_job():
    """Run at 4:45 PM ET (EOD, on the close). SMA10/20 trail + stop updates for
    live positions. The day's BOOK summary is built at 16:55 from the database
    (`close_book.py`), not here: this job runs in the execution container.

    #361 (2026-06-23): partials NO LONGER run here — the Day 3-5 partial-profit
    decision was split into `_partial_exit_scan_job` (3:45 PM, market-hours) so
    the partial's stop-replace settles intraday instead of parking in
    `pending_replace` after the close. This job keeps ONLY the SMA-trail +
    stop-update (which correctly run on the settled close), and
    passes skip_partial_decision=True into update_open_positions_live so the
    partial can never double-fire here.
    """
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    logger.info("Live position update starting...")
    try:
        from agents.market_intelligence.broker.live_tracker import (  # exec-boundary-ok: moves-with-job (W2)
            update_open_positions_live,
        )
        results = await update_open_positions_live()
        logger.info(f"Live position update complete: {len(results)} positions processed")
        # The count lands in mi_job_runs.rows_written. This handler swallows a failure, so a run row
        # with no count is how the 16:55 close message knows the update did not complete.
        return len(results)
    except Exception as e:
        import traceback
        logger.error(f"Live position update failed: {e}\n{traceback.format_exc()}")
        await notify_job_failure("live_position_update", str(e))


async def _eod_cleanup_job():
    """Run at 4:05 PM ET. Cancel unfilled orders, sync positions with Alpaca."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    logger.info("EOD cleanup starting...")
    try:
        from agents.market_intelligence.broker.order_manager import cancel_unfilled_entries, expire_stale_proposals, sync_positions  # exec-boundary-ok: moves-with-job (W2)
        cancelled = await cancel_unfilled_entries()
        expired = await expire_stale_proposals()   # #436 — dead staged proposals, no broker calls
        discrepancies = await sync_positions()
        logger.info(f"EOD cleanup: {cancelled} cancelled, {expired} proposal(s) expired, "
                    f"{len(discrepancies)} discrepancies")
    except Exception as e:
        logger.error(f"EOD cleanup failed: {e}")
        await notify_job_failure("eod_cleanup", str(e))


async def _account_equity_snapshot_job():
    """Run at 4:12 PM ET. Snapshot Alpaca account.equity to mi_account_equity_snapshots
    and recompute the drawdown breaker state machine (#39).

    Sequenced after eod_cleanup (16:05) which syncs positions — by 16:12 equity
    reflects settled MTM. State transitions emit one audit event each
    (drawdown_breaker_tripped / drawdown_breaker_released). Active phase reads
    the persisted state via cheap PK lookup in _check_safeguards.

    Failure-safe: snapshot failures emit drawdown_check_unavailable audit event;
    state recompute is skipped (don't transition without fresh data). Stale-data
    fail-open guard inside compute_drawdown_state covers the case where this
    job has been failing silently for >48h.
    """
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    try:
        from agents.market_intelligence.broker.drawdown_breaker import (  # exec-boundary-ok: moves-with-job (W2)
            snapshot_account_equity, recompute_drawdown_state,
        )
        # Dual-account #66: snapshot + recompute per mode. Each mode has its
        # own equity, peak, drawdown state — paper drift doesn't trip the
        # live breaker and vice versa.
        for mode in active_account_modes():
            try:
                snap = await snapshot_account_equity(account_mode=mode)
                if snap:
                    await recompute_drawdown_state(mode)
                # else: snapshot_account_equity already audit-logged drawdown_check_unavailable
            except Exception as e:
                logger.error(
                    f"Account equity snapshot/recompute for mode={mode} failed: {e}"
                )
    except Exception as e:
        logger.error(f"Account equity snapshot/recompute failed: {e}")
        await notify_job_failure("account_equity_snapshot", str(e))


async def _kill_scale_band_job():
    """Run at 4:13 PM ET — right after the 16:12 equity snapshot + drawdown recompute, when
    the band inputs (cohort R, equity, drawdown tier) are freshest. Evaluate the SIGNED
    live-money kill/scale bands (#268b/#275) and Telegram on a band TRANSITION only (deduped
    via mi_safeguard_state — mirrors the drawdown-tier alert). DB-sourced + fully error-wrapped
    inside run_band_evaluation, so a band-eval hiccup can never break the EOD chain. Pre-launch
    (no live closed trades) it HOLDs below the sample floor and stays silent."""
    from agents.market_intelligence.kill_scale_bands import run_band_evaluation
    await run_band_evaluation("live", send=True)


async def _stuck_fill_watchdog_job():
    """Gate 5 deliverable D (2026-05-14): surface stuck-filling trade rows.

    If an entry order is placed but the WS fill handler errored (e.g. CRMD
    AmbiguousParameter), the trade row stays at status='filling' indefinitely.
    Today's naked-position remediation in _process_entry_fill submits a
    fallback stop, but the row's state still needs operator attention.

    Predicate: entry_order_id IS NOT NULL AND status='filling' AND
    filled_at IS NULL AND created_at < NOW() - INTERVAL '2 minutes'.

    Runs every 60s during market hours. Fires `stuck_fill_detected` audit
    event + escalated Telegram on first detection per trade (dedup via
    audit log presence).
    """
    from agents.market_intelligence.db import get_pool, log_audit_event
    from agents.market_intelligence.briefing import send_telegram_message
    from agents.market_intelligence.constants import mode_prefix
    pool = await get_pool()
    async with pool.acquire() as conn:
        stuck = await conn.fetch(
            """
            SELECT id, ticker, account_mode, entry_order_id, created_at
            FROM mi_live_trades
            WHERE entry_order_id IS NOT NULL
              AND status = 'filling'
              AND filled_at IS NULL
              AND created_at < NOW() - INTERVAL '2 minutes'
            """
        )
        for row in stuck:
            already = await conn.fetchval(
                "SELECT 1 FROM mi_audit_log WHERE event_type='stuck_fill_detected' "
                "AND summary LIKE $1 AND created_at > NOW() - INTERVAL '1 day' LIMIT 1",
                f"{row['ticker']} #{row['id']} %",
            )
            if already:
                continue
            await log_audit_event(
                "stuck_fill_detected",
                f"{row['ticker']} #{row['id']} ({row['account_mode']}): "
                f"status='filling' with no filled_at for >2 min — WS handler likely threw",
            )
            await send_telegram_message(
                f"{mode_prefix(row['account_mode'])}🚨 *STUCK FILL DETECTED:* {row['ticker']}\n"
                f"Trade #{row['id']} stuck in status='filling' since "
                f"{row['created_at'].astimezone(_ET):%H:%M:%S} ET.\n"
                f"WS handler likely threw — check broker for naked position and Apollo logs."
            )

        # ── stop_processing sibling (money-path audit 2026-07-12 R5) ─────────
        # 'filling' had this watchdog; 'stop_processing' (the stop-fill claim in
        # trade_stream) had NONE — a crash inside _process_stop_fill strands the
        # row invisibly. No claim-timestamp column exists, so two sightings:
        # first sighting writes a marker audit row; still stuck on a sighting
        # >2 min after the marker → alert (legitimate processing lasts seconds).
        stuck_sp = await conn.fetch(
            "SELECT id, ticker, account_mode FROM mi_live_trades WHERE status = 'stop_processing'"
        )
        for row in stuck_sp:
            marker = await conn.fetchval(
                "SELECT created_at FROM mi_audit_log "
                "WHERE event_type='stop_processing_seen' AND summary LIKE $1 "
                "ORDER BY created_at DESC LIMIT 1",
                f"{row['ticker']} #{row['id']} %",
            )
            age = None if marker is None else await conn.fetchval(
                "SELECT NOW() - $1::timestamptz", marker
            )
            # A marker >10 min old belongs to a PREVIOUS stop_processing episode
            # (a Day-1 re-entry trade can enter this state twice in one day:
            # stop → re-entry → second stop). Treat it as absent — else episode
            # 2's FIRST sighting would false-alert instantly off episode 1's
            # marker. Genuine stuck-ness re-alerts within 2-10 min regardless.
            if marker is None or (age is not None and age.total_seconds() > 600):
                await log_audit_event(
                    "stop_processing_seen",
                    f"{row['ticker']} #{row['id']} ({row['account_mode']}): first sighting",
                )
                continue
            if age is None or age.total_seconds() < 120:
                continue
            already = await conn.fetchval(
                "SELECT 1 FROM mi_audit_log WHERE event_type='stuck_stop_processing_detected' "
                "AND summary LIKE $1 AND created_at > NOW() - INTERVAL '1 day' LIMIT 1",
                f"{row['ticker']} #{row['id']} %",
            )
            if already:
                continue
            await log_audit_event(
                "stuck_stop_processing_detected",
                f"{row['ticker']} #{row['id']} ({row['account_mode']}): "
                f"status='stop_processing' across two watchdog sightings >2 min apart — "
                f"stop-fill handler likely threw",
            )
            await send_telegram_message(
                f"{mode_prefix(row['account_mode'])}🚨 *STUCK STOP-PROCESSING:* {row['ticker']}\n"
                f"Trade #{row['id']} stuck in status='stop_processing' >2 min.\n"
                f"Stop-fill handler likely threw — verify the position/stop state on Alpaca."
            )


async def _stop_ack_timeout_watchdog_job():
    """Stop-ACK timeout gate (2026-05-17, MRAM-class). Sibling of Gate 5 D
    stuck-fill watchdog.

    Gate 5 A (2026-05-14) covers the EXCEPTION case — when entry-fill
    UPDATE raises (CRMD AmbiguousParameter), submit a fallback stop
    immediately. Gate 5 A does NOT cover the SILENT case where the entry
    UPDATE succeeds normally but `stop_order_id` stays NULL because the
    OTO bracket's child stop leg either never ACK'd from Alpaca or its
    acceptance event was missed by the WS handler. MRAM #120
    (2026-05-11) is the canonical example: entry filled, stop_order_id
    persisted as NULL, position closed via WS-only path with phantom
    double-exit logged.

    Predicate: status='filled' AND filled_at IS NOT NULL AND
    stop_order_id IS NULL AND filled_at < NOW() - INTERVAL '30 seconds'.

    Runs every 30s during market hours. On detection, submits a fallback
    stop-market at the trade's own LAST stop — the row's `stop_price`, never
    below the last level the broker held (`_apply_reprotect_floor`, as the
    coverage repair and the sync's orphan repair place) — operator ruling
    2026-11-20 (#728). `orb_low` only when the row has no stop price, named in
    the audit row (`stop_target_source`). On fallback failure: escalates to
    CRITICAL Telegram + audit event.

    Env flag STOP_ACK_TIMEOUT_GATE_ENABLED=false disables the gate for
    fast rollback (default true).
    """
    import os
    if not env_is_true("STOP_ACK_TIMEOUT_GATE_ENABLED", default=True):
        return
    import json as _json
    from agents.market_intelligence.db import get_pool, log_audit_event
    from agents.market_intelligence.briefing import send_telegram_message
    from agents.market_intelligence.constants import mode_prefix
    from agents.market_intelligence.broker import alpaca_client as alpaca  # exec-boundary-ok: moves-with-job (W2)
    from agents.market_intelligence.broker.stop_anchor import fallback_stop_target  # exec-boundary-ok: moves-with-job (W2)
    from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
        STOP_BREACH_SALE_DEFERRED,
        _apply_reprotect_floor,
        _sell_at_market_for_refused_stop,
        _trade_advisory_try_lock,
        stop_deferred_page,
    )
    pool = await get_pool()
    async with pool.acquire() as conn:
        stuck = await conn.fetch(
            """
            SELECT id, ticker, account_mode, orb_low, stop_price, entry_shares,
                   remaining_shares, filled_at, entry_order_id, signal_type
            FROM mi_live_trades
            WHERE status = 'filled'
              AND filled_at IS NOT NULL
              AND stop_order_id IS NULL
              AND filled_at < NOW() - INTERVAL '30 seconds'
            """
        )
        for row in stuck:
            ticker = row["ticker"]
            account_mode = row["account_mode"]
            trade_id = row["id"]
            # #687 (e), 2026-10-01: TAKE THE PER-TRADE LOCK before acting. This watchdog used
            # to take none, so a tick landing between a full exit's stop-cancel and its sell
            # (the WS cancel handler nulls `stop_order_id` within the second) saw a filled row
            # with no stop and no covering sell yet, and placed a fallback stop at the ORIGINAL
            # orb_low — reserving the shares, so the sale was then rejected. `execute_full_exit`
            # holds the BLOCKING lock from the cancel to the queued-sell row; the NON-blocking
            # try-lock here defers to it, exactly as `_ensure_stop_coverage` and
            # `check_position_coverage` already defer to an in-flight partial. Deferring does
            # NOT burn the once-per-day remediation attempt (its event type is not in the
            # dedup set below) — the next 30-second tick re-checks.
            async with _trade_advisory_try_lock(trade_id) as _have_lock:
                if not _have_lock:
                    logger.info(
                        f"stop_ack_watchdog: {ticker} #{trade_id} — trade lock held by an "
                        f"in-flight exit/partial; deferring to the next cycle")
                    recently_deferred = await conn.fetchval(
                        "SELECT 1 FROM mi_audit_log "
                        "WHERE event_type = 'stop_ack_deferred_trade_locked' "
                        "AND summary LIKE $1 "
                        "AND created_at > NOW() - INTERVAL '1 hour' LIMIT 1",
                        f"{ticker} #{trade_id}%",
                    )
                    if not recently_deferred:
                        await log_audit_event(
                            "stop_ack_deferred_trade_locked",
                            f"{ticker} #{trade_id}: trade lock held (an exit or partial is "
                            f"mid-flight) — deferred, retrying next cycle",
                            detail=_json.dumps({"trade_id": trade_id, "ticker": ticker,
                                                "account_mode": account_mode}),
                        )
                    continue
                # Re-read under the lock: whatever held it may have just re-protected or
                # closed this trade since the `stuck` read above.
                fresh = await conn.fetchrow(
                    "SELECT status, stop_order_id FROM mi_live_trades WHERE id = $1",
                    trade_id,
                )
                if (fresh is None or fresh["status"] != "filled"
                        or fresh["stop_order_id"] is not None):
                    continue
                # Dedup — one remediation attempt per (trade_id, day). If a
                # prior attempt already fired we don't re-fire (the prior
                # action either succeeded or escalated to CRITICAL).
                already = await conn.fetchval(
                    "SELECT 1 FROM mi_audit_log "
                    "WHERE event_type IN ('stop_ack_timeout_remediated', "
                    "                     'stop_ack_remediation_failed', "
                    "                     'stop_ack_broker_covered', "
                    "                     'stop_ack_breach_sold_at_market') "
                    "AND summary LIKE $1 "
                    "AND created_at > NOW() - INTERVAL '1 day' LIMIT 1",
                    f"{ticker} #{trade_id}%",
                )
                if already:
                    continue

                qty = float(row["remaining_shares"] or row["entry_shares"] or 0)
                # ⚖ Operator ruling 2026-11-20 (#728): the fallback goes at the trade's own LAST
                # stop, not `orb_low` (which sits ABOVE a MAGNA53 entry − 2R stop, and below a
                # trailed one). `orb_low` only when the row carries no stop price. The floor is
                # applied just before the placement below.
                # ONE rule, shared with the two entry-fill sites in `trade_stream` (2026-12-20).
                stop_target, stop_target_source = fallback_stop_target(row)

                # Broker-side coverage check (#128, 2026-05-27): DB stop_order_id
                # being NULL is a flawed proxy for "naked". After partial-exit
                # cycles or stop-replacement timing gaps, DB can show NULL while
                # broker has a working sell order covering the position. Before
                # placing a redundant stop (which Alpaca rejects with
                # `insufficient qty available`, surfacing as the BW #119 false
                # CRITICAL on 2026-05-27), confirm with the broker.
                try:
                    existing = await alpaca.get_open_orders(
                        ticker, account_mode=account_mode, raise_on_error=True,
                    )
                except Exception as get_err:
                    # DEFER on an unreadable broker (#456, operator-ruled 2026-07-26).
                    # This branch became reachable in the same card's F16 sweep
                    # (raise_on_error=True above; get_open_orders' own [] fallback
                    # used to swallow the failure internally). It previously fell
                    # through with existing=[] and placed a stop BLIND — which
                    # defeats the very check it sits inside: the broker query exists
                    # because a REDUNDANT stop is rejected with `insufficient qty
                    # available`, i.e. the BW #119 false CRITICAL of 2026-05-27
                    # (see the #128 comment above). Acting on an unreadable broker
                    # re-creates exactly that bug.
                    # Now matches the sibling policy (_try_adopt_existing_stop's
                    # _BROKER_UNREADABLE sentinel, _ensure_stop_coverage's early
                    # return None): skip this trade, retry next cycle. Cheap — this
                    # job runs every 30s during market hours — and a genuinely naked
                    # position is independently covered by _ensure_stop_coverage and
                    # the 15-min order-status reconcile.
                    # The audit event_type is deliberately NOT one of the three the
                    # dedup above matches, so deferring does NOT burn the
                    # once-per-day remediation attempt; its own 1-hour dedup keeps a
                    # sustained outage from flooding the log at 2 rows/minute.
                    logger.warning(
                        f"stop_ack_watchdog: get_open_orders({ticker}) failed: "
                        f"{get_err} — DEFERRING to next cycle (fail-safe)"
                    )
                    recently_logged = await conn.fetchval(
                        "SELECT 1 FROM mi_audit_log "
                        "WHERE event_type = 'stop_ack_broker_unreadable' "
                        "AND summary LIKE $1 "
                        "AND created_at > NOW() - INTERVAL '1 hour' LIMIT 1",
                        f"{ticker} #{trade_id}%",
                    )
                    if not recently_logged:
                        await log_audit_event(
                            "stop_ack_broker_unreadable",
                            f"{ticker} #{trade_id}: broker unreadable "
                            f"({get_err}) — deferred, retrying next cycle",
                            detail=_json.dumps({
                                "trade_id": trade_id,
                                "ticker": ticker,
                                "account_mode": account_mode,
                                "error": str(get_err),
                            }),
                        )
                    continue
                sell_orders = [
                    o for o in existing
                    if str(o.get("side", "")).lower().endswith("sell")
                ]
                # Use REMAINING unfilled qty, not original order qty. A
                # partially-filled stop (388 of 776 already sold) has already
                # reduced the position to 388 shares; only 388 are still
                # broker-protected. Summing original qty would falsely classify
                # a half-naked position as fully covered.
                covered = sum(
                    max(
                        float(o.get("qty") or 0) - float(o.get("filled_qty") or 0),
                        0.0,
                    )
                    for o in sell_orders
                )
                if qty > 0 and covered >= qty:
                    stop_o = next(
                        (o for o in sell_orders
                         if "stop" in str(o.get("type", "")).lower()
                         or o.get("stop_price") is not None),
                        None,
                    )
                    if stop_o:
                        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
                            set_stop_order_id,
                        )
                        await set_stop_order_id(
                            trade_id, stop_o["id"],
                            reason="watchdog_synced_from_broker",
                            account_mode=account_mode,
                        )
                    await log_audit_event(
                        "stop_ack_broker_covered",
                        f"{ticker} #{trade_id}: broker has {covered} sh covering "
                        f"{qty} remaining "
                        f"(stop_order_id={'synced' if stop_o else 'no_stop_only_market'})",
                        detail=_json.dumps({
                            "trade_id": trade_id,
                            "ticker": ticker,
                            "account_mode": account_mode,
                            "remaining_shares": qty,
                            "broker_covered": covered,
                            "synced_stop_order_id": stop_o["id"] if stop_o else None,
                            "open_sell_orders": [
                                {"id": o["id"], "type": str(o.get("type")),
                                 "qty": o.get("qty"), "stop_price": o.get("stop_price")}
                                for o in sell_orders
                            ],
                        }),
                    )
                    continue

                if qty <= 0 or stop_target is None:
                    await log_audit_event(
                        "stop_ack_remediation_failed",
                        f"{ticker} #{trade_id}: cannot remediate — qty={qty}, stop={stop_target}",
                        detail=_json.dumps({
                            "trade_id": trade_id,
                            "ticker": ticker,
                            "account_mode": account_mode,
                            "filled_at": str(row["filled_at"]),
                            "reason": "missing_qty_or_stop",
                        }),
                    )
                    await send_telegram_message(
                        f"{mode_prefix(account_mode)}🚨🚨 *CRITICAL: STOP-ACK TIMEOUT + NO FALLBACK* {ticker}\n"
                        f"Trade #{trade_id} filled at {row['filled_at'].astimezone(_ET):%H:%M:%S} ET, "
                        f"no stop_order_id, can't remediate (qty={qty}, stop={stop_target}).\n"
                        f"MANUAL INTERVENTION REQUIRED on Alpaca dashboard."
                    )
                    continue

                # #600, as the coverage repair and the sync's orphan repair: never BELOW the last
                # level the broker held (the pointer is NULL here, so the price preserved when it
                # was nulled). Raise-only and fail-open — no data returns the price unchanged.
                _row_stop = stop_target
                stop_target = await _apply_reprotect_floor(
                    trade_id, ticker, stop_target, None, account_mode,
                    site="scheduler.stop_ack_watchdog", consult_dead_stop=True,
                )
                if stop_target > _row_stop + 1e-9:
                    stop_target_source += "+broker_floor"
                try:
                    # Dual-account rule: a mode-bound client order id at EVERY submission
                    # site, built fresh per placement like every other stop.
                    fallback = await alpaca.place_stop_order(
                        ticker, qty, stop_target, account_mode=account_mode,
                        client_order_id=alpaca.make_client_order_id(
                            account_mode, row.get("signal_type") or "unknown", ticker),
                    )
                    # Update the row so subsequent watchdog runs don't re-fire
                    from agents.market_intelligence.broker.order_manager import set_stop_order_id  # exec-boundary-ok: moves-with-job (W2)
                    await set_stop_order_id(
                        trade_id, fallback["id"],
                        reason="stop_ack_timeout",
                        account_mode=account_mode,
                    )
                    await log_audit_event(
                        "stop_ack_timeout_remediated",
                        f"{ticker} #{trade_id}: stop-ACK timeout (filled_at "
                        f"{row['filled_at'].astimezone(_ET):%H:%M:%S} ET, stop_order_id NULL >30s); "
                        f"fallback stop placed at ${stop_target:.2f} order={fallback['id']}",
                        detail=_json.dumps({
                            "trade_id": trade_id,
                            "ticker": ticker,
                            "account_mode": account_mode,
                            "filled_at": str(row["filled_at"]),
                            "qty": qty,
                            "stop_target": stop_target,
                            "stop_target_source": stop_target_source,
                            "fallback_order_id": fallback["id"],
                        }),
                    )
                    await send_telegram_message(
                        f"{mode_prefix(account_mode)}🛡 *STOP-ACK TIMEOUT — REMEDIATED:* {ticker}\n"
                        f"Trade #{trade_id} filled at {row['filled_at'].astimezone(_ET):%H:%M:%S} ET, "
                        f"stop_order_id never populated.\n"
                        f"Fallback stop placed at ${stop_target:.2f} "
                        f"({'the opening-range low — the trade had no stop price on record' if stop_target_source.startswith('orb_low') else 'the trade’s last stop'}). Original OTO child "
                        f"stop-leg likely failed silently on Alpaca side."
                    )
                except Exception as stop_err:
                    # #687 ruling (iii): price through the fallback stop → sell at market (see
                    # `_sell_at_market_for_refused_stop`), under this watchdog's per-trade
                    # try-lock. Nothing sold → today's CRITICAL page below.
                    sold = await _sell_at_market_for_refused_stop(
                        trade_id, ticker, account_mode, stop_price=stop_target,
                        site="scheduler.stop_ack_watchdog", refusal=stop_err)
                    if sold:
                        sold_order, sold_qty = sold
                        # In the dedup set above: one remediation per (trade, day) — the next
                        # 30-second tick does not act again.
                        await log_audit_event(
                            "stop_ack_breach_sold_at_market",
                            f"{ticker} #{trade_id}: stop-ACK timeout; fallback stop "
                            f"${stop_target:.2f} refused — the price is already through it; "
                            f"{sold_qty} sh sold at market order={sold_order['id']}",
                            detail=_json.dumps({
                                "trade_id": trade_id,
                                "ticker": ticker,
                                "account_mode": account_mode,
                                "stop_target": stop_target,
                                "stop_target_source": stop_target_source,
                                "sold_qty": sold_qty,
                                "sale_order_id": sold_order["id"],
                                "stop_error": f"{type(stop_err).__name__}: {str(stop_err)[:200]}",
                            }),
                        )
                        continue
                    if sold is STOP_BREACH_SALE_DEFERRED:
                        # 2026-11-20 ruling (EVER 1427): the fallback stop was refused against an
                        # extended-hours print (this job's cron starts 09:00, before the open).
                        # No sale, and NOT `stop_ack_remediation_failed` — that row is in the
                        # once-per-day dedup set above and would stand this watchdog down for
                        # the whole session. The next 30-second tick tries again, so the first
                        # tick inside the regular session places the stop or (still refused)
                        # sells. Row + page deduped to one an hour, as the two deferrals above.
                        recently_deferred = await conn.fetchval(
                            "SELECT 1 FROM mi_audit_log "
                            "WHERE event_type = 'stop_ack_deferred_extended_hours' "
                            "AND summary LIKE $1 "
                            "AND created_at > NOW() - INTERVAL '1 hour' LIMIT 1",
                            f"{ticker} #{trade_id}%",
                        )
                        if not recently_deferred:
                            from agents.market_intelligence.audit_events import (
                                STOP_ACK_DEFERRED_EXTENDED_HOURS,
                            )
                            await log_audit_event(
                                STOP_ACK_DEFERRED_EXTENDED_HOURS,
                                f"{ticker} #{trade_id}: fallback stop ${stop_target:.2f} refused "
                                f"as above the market outside the regular session — no sale, "
                                f"retrying every 30 s",
                                detail=_json.dumps({
                                    "trade_id": trade_id, "ticker": ticker,
                                    "account_mode": account_mode, "stop_target": stop_target,
                                    "stop_error": f"{type(stop_err).__name__}: {str(stop_err)[:200]}",
                                }),
                            )
                            await send_telegram_message(stop_deferred_page(
                                account_mode, ticker, stop_target, lead=f"Trade #{trade_id}: ",
                                tail="The stop watchdog retries every 30 seconds."))
                        continue
                    await log_audit_event(
                        "stop_ack_remediation_failed",
                        f"{ticker} #{trade_id}: stop-ACK timeout AND fallback stop submit failed",
                        detail=_json.dumps({
                            "trade_id": trade_id,
                            "ticker": ticker,
                            "account_mode": account_mode,
                            "stop_target": stop_target,
                            "stop_target_source": stop_target_source,
                            "stop_error": f"{type(stop_err).__name__}: {str(stop_err)[:200]}",
                        }),
                    )
                    await send_telegram_message(
                        f"{mode_prefix(account_mode)}🚨🚨 *CRITICAL: POSITION NAKED, REMEDIATION FAILED* {ticker}\n"
                        f"Trade #{trade_id} filled at {row['filled_at'].astimezone(_ET):%H:%M:%S} ET, "
                        f"no stop, fallback also failed: {stop_err}\n"
                        f"MANUAL INTERVENTION REQUIRED on Alpaca dashboard NOW."
                    )


async def _track_open_position_extremes_job():
    """Run every 5 min during market hours (9:30 AM - 4:00 PM ET, mon-fri).

    #306 (2026-07-25): subsumed into the Alpaca-sourced intraday path recorder
    — same job id, same cron slot. Fetches real-time Alpaca minute bars per
    ticker with an open-OR-closed-today position (the #310-class fix that
    captures fast trades' final minutes), upserts the full path into
    mi_intraday_bars, then updates each trade's lowest_price_seen /
    highest_price_seen via monotonic LEAST/GREATEST over the in-hold window
    only. Feeds setup-quality analytics (does this setup let trades run high
    before exit, or drag toward stop?) AND the offline intraday
    partial-profit sweep. Full contract — the two correctness clamps, the
    #310-class selection predicate, the time-stop provenance note — lives on
    order_manager.track_open_position_extremes's docstring; don't duplicate
    it here, keep it in sync if either changes.
    """
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    try:
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            track_open_position_extremes,
        )
        n = await track_open_position_extremes()
        if n:
            logger.info(f"track_position_extremes: updated {n} open trade rows")

        # #508 — profit trigger runs IMMEDIATELY AFTER, on the bars the recorder
        # just persisted. Deliberately a separate function (not a branch inside
        # the recorder, which is name-registered in the column-write authority
        # gate) and deliberately sequential (not its own cron) so it can never
        # read a poll's bars before they land. OFF unless PROFIT_TRIGGER_R is set.
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            scan_profit_triggers,
        )
        fired = await scan_profit_triggers()
        if fired:
            logger.info(f"profit trigger: {fired}")
    except Exception as e:
        logger.error(f"track_position_extremes failed: {e}")

    # #545 — price-armed breakeven runs AFTER the partial, on the same poll's bars,
    # in its OWN try/except: an exception out of the new path must never starve
    # today's live partial above (that alone would falsify its dark claim). Same-
    # poll double-cross costs nothing in this order — the partial's fold-in already
    # moves the stop to entry. DARK until `mi_strategies.breakeven_arm_r` is set
    # (returns [] before any position read or broker call).
    try:
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            scan_breakeven_arms,
        )
        armed = await scan_breakeven_arms()
        if armed:
            logger.info(f"breakeven arm: {armed}")
    except Exception as e:
        logger.error(f"scan_breakeven_arms failed: {e}")


async def _position_path_eod_sweep_job():
    """Run once at 16:10 ET, mon-fri (#306, 2026-07-25).

    The last `*/5` poll of `_track_open_position_extremes_job` fires at
    15:55, so bars 15:55-16:00 and any position closed in that window need
    one final pass. Also heals restart-day `mi_intraday_bars` coverage holes
    for open multi-day positions (`sweep=True` — see
    order_manager.track_open_position_extremes / _sweep_multi_day_coverage).
    DB-write only (log_audit_event on a persistent gap, never Telegram) —
    scheduled off :00-:05 so it stays clear of the EOD digest chain, and
    before the 16:15 post-EOD audit.
    """
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    try:
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            track_open_position_extremes,
        )
        n = await track_open_position_extremes(sweep=True)
        if n:
            logger.info(f"position_path_eod_sweep: updated {n} trade rows")
    except Exception as e:
        logger.error(f"position_path_eod_sweep failed: {e}")


async def _alert_day_path_persist_job():
    """Run once at 16:22 ET, mon-fri (2026-08-15 capture audit item 3).

    Persists day-of minute bars for EVERY EP alert ticker-day (skips, cancels,
    moderates, rt catches included), closing the 56% hole where only traded
    names got an intraday path. DB-write only (log_audit_event on a thin day,
    never Telegram). After the 16:10 path sweep so recorder-covered traded
    names are already in `mi_intraday_bars` and skip without an API call.
    Deliberately NOT gated on LIVE_TRADING_ENABLED — telemetry capture must
    keep recording while trading is paused (that switch kills submits, not
    data). Execution-owned: the Alpaca data creds live only there.
    """
    try:
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            persist_alert_day_paths,
        )
        out = await persist_alert_day_paths()
        logger.info(f"alert_day_path_persist: {out}")
    except Exception as e:
        logger.error(f"alert_day_path_persist failed: {e}")
        await notify_job_failure("alert_day_path_persist", str(e))


async def _forward_alert_path_persist_job():
    """Run once at 16:24 ET, mon-fri (2026-08-18, ep_profitability_program.md
    §0g — the conversion rehearsal). For an EP name that was alerted and then
    STOPPED OUT of a live position, keeps persisting minute bars for
    `order_manager.FORWARD_CAPTURE_WINDOW_SESSIONS` trading sessions AFTER the
    alert day (day 0 stays owned by `_alert_day_path_persist_job` above — this
    job explicitly skips it). Closes the gap that made the 620 trigger and any
    delayed-entry read untestable without a fresh vendor pull every time.
    DB-write only (log_audit_event on a thin day, never Telegram). Scheduled 2
    minutes after the day-0 job so it never overlaps. Deliberately NOT gated on
    LIVE_TRADING_ENABLED — telemetry capture must keep recording while trading
    is paused. Execution-owned: the Alpaca data creds live only there.
    """
    try:
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            persist_forward_alert_paths,
        )
        out = await persist_forward_alert_paths()
        logger.info(f"forward_alert_path_persist: {out}")
    except Exception as e:
        logger.error(f"forward_alert_path_persist failed: {e}")
        await notify_job_failure("forward_alert_path_persist", str(e))


async def _depth_open_auction_sale_job():
    """Run at 7:01 PM ET (#687 B). Sends the depth rule's next-open sale for every depth-rule
    trade the 16:45 job marked as closed below its trailing line: on a LIVE row a market-on-open
    AUCTION sell (TIF opg), on a PAPER row a regular DAY market sell (#687 c, 2026-10-10 — paper's
    simulator never fills an opg order); `run_depth_open_sales` picks the vehicle per row. Alpaca
    rejects OPG orders submitted after 9:28 AM and before 7:00 PM ET and queues those sent after
    7:00 PM for the next session's opening auction, hence 19:01 — after the 19:00 coverage slot,
    which therefore still sees the depth stop resting.

    Inert unless a trade row carries `exit_rule = 'depth'`, which only the
    `magna53_depth_exit` toggle stamps (default OFF)."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    try:
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            run_depth_open_sales,
        )
        results = await run_depth_open_sales()
        if results:
            logger.info(f"Depth open-auction sales: {results}")
    except Exception as e:
        logger.error(f"Depth open-auction sale job failed: {e}")
        await notify_job_failure("depth_open_auction_sale", str(e))


async def _breakout_pp_open_sale_job():
    """Run at 7:02 PM ET (breakout v1 PAPER phase 2 part B, 2026-10-30). For every 'breakout_pp' trade the 16:45
    job marked (its session closed under the 20-day), the sale at the next open: a PAPER DAY market sell queued
    overnight (#687 option (c)'s vehicle), through the depth rule's own sale path (`execute_depth_open_sale`).
    Its own job, one minute after the depth sale, so a failure of one never touches the other. Inert while no
    row carries exit_rule='breakout_pp' with a mark."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    try:
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            run_breakout_pp_open_sales,
        )
        results = await run_breakout_pp_open_sales()
        if results:
            logger.info(f"Breakout pp next-open sales: {results}")
    except Exception as e:
        logger.error(f"Breakout pp next-open sale job failed: {e}")
        await notify_job_failure("breakout_pp_open_sale", str(e))


async def _evening_position_backstop_job():
    """Run at 9:00 PM ET. Backstop sync_positions catching late EXPIRED events
    or earlier remediation failures — market closed, no other jobs running, so
    a fresh orphan scan + retry costs nothing and closes the gap before next day's open."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    logger.info("Evening position backstop starting...")
    try:
        from agents.market_intelligence.broker.order_manager import sync_positions  # exec-boundary-ok: moves-with-job (W2)
        discrepancies = await sync_positions()
        logger.info(f"Evening backstop: {len(discrepancies)} discrepancies")
    except Exception as e:
        logger.error(f"Evening position backstop failed: {e}")
        await notify_job_failure("evening_position_backstop", str(e))


# ── #646 (a1) (2026-09-11): VERIFY THE 21:00 REPAIR ACTUALLY WORKED ──────────────
# THE HOLE THIS CLOSES, and it is narrower than #646's line originally claimed. The
# task said a stop lost after ~16:30 sits bare "until the next session's 09:31 — on a
# Friday ~64 hours". That is WRONG: `evening_position_backstop` (21:00 ET mon-fri,
# below) runs `sync_positions`, whose orphan loop re-places a missing stop — and that
# is exactly what protected OKTA on 2026-09-11 at 21:00, hours before the fix for the
# crash half was even deployed.
#
# What nothing does is check whether that 21:00 pass SUCCEEDED. `sync_positions`'
# orphan loop writes `set_stop_order_id` ONLY inside its `if new_order:` branch; when
# its place attempts are exhausted it writes `stop_ack_remediation_failed` and NO
# pointer, and the next look is 09:00. So the ONE repairer standing between a bare
# position and the open can fail and say so only in an audit row nobody reads at
# 21:0x. This job is the look after the last thing that can strip or restore coverage
# — literally DoD (a)'s "the check must outlive the replacement cycle".
#
# ⚠ DETECTION AND REPORTING ONLY — it places, cancels and replaces NOTHING. Whether
# this slot should ALSO re-drive `_ensure_stop_coverage` is a real fork with a real
# upside, and it is the OPERATOR'S: `check_position_coverage`'s own docstring reserves
# it in writing ("must never become a second order-emission site; that would be a
# strategy/safeguard-shaped change reserved for the operator"). Pending his ruling.
#
# WHY 21:10 AND NOT EARLIER: every earlier slot is upstream of something that can
# still remove coverage — the repair job stops 15:55, eod_cleanup runs 16:05, the
# naked-position check ran 16:27 and was correctly green on OKTA night because the
# stop still existed then, and the replacement cycle runs 16:45. 21:10 is the first
# minute at which nothing further is scheduled to touch a stop until 09:00.
#
# WHAT A BROKEN SYSTEM PRODUCES HERE (the discriminating test): a night where
# sync_positions exhausted its attempts reads `gaps=[...]` and pages. A healthy night
# reads `covered == examined` and writes a row saying so. The two are never the same
# reading — and the row lands EVERY run, so "no page" can be told apart from
# "the job never ran" by the morning heartbeat below.
# #649 (2026-09-12): the SAME check, run at three points, because the bare window is
# longer than the one slot #646 (a1) covered. OKTA lost its stop at 16:02 and the first
# thing that could have noticed was the 21:00 backstop — **about five hours, four of them
# inside extended-hours trading, when the position was tradeable and unprotected.**
#
# ⚠ THE REPAIR HALF IS DELIBERATELY ABSENT. Widening `stop_ack_timeout_watchdog` past
# 16:00 is the obvious fix and it is BARRED: it re-arms at the ORIGINAL `orb_low` with no
# #600 re-protect floor (scheduler.py ~1973), so on a trailed position it would LOWER
# protection — a price change, THE LINE, his call. He ruled on the sibling fork the same
# day: page only, no repair arm. So these slots TELL him inside the window; they place,
# cancel and replace nothing.
#
# WHY THESE THREE TIMES: 17:00 is after the 16:20 post-close refresh has put the overnight
# GTC stop back, so a gap there is real rather than the ordinary 16:15 expiry; 19:00 sits
# mid-window while extended hours are still trading; 21:10 is #646 (a1)'s original slot,
# ten minutes after the 21:00 backstop, and keeps its own wording because by then a repair
# has been attempted and failed.
# `repairs` (#649, OPERATOR-AUTHORISED 2026-09-12): whether this slot may re-drive the
# SIGNED repairer. ⚠ `check_position_coverage`'s docstring reserves a second order-emission
# site for him in writing, and he authorised exactly this one after seeing WHY the obvious
# repair was barred: `stop_ack_timeout_watchdog` re-arms at the ORIGINAL `orb_low`, handing
# back every point of a trail. `_ensure_stop_coverage` does NOT — it places at
# `_apply_reprotect_floor` (#600), which is floored to the last level the broker actually
# held, so it can never place worse than the position's current stop. That difference is
# the whole reason this is allowed and the watchdog widening is not.
#
# The 21:10 slot stays DETECT-ONLY on his earlier ruling, and that ruling still holds on
# its own evidence: the 21:00 backstop has already made 3 attempts with backoff by then,
# so a 4th ten minutes later adds little. 17:00 and 19:00 are the opposite case — NOTHING
# has tried, and nothing will for hours.
_COVERAGE_SLOTS = {
    # slot: (audit event, headline, what-happens-next line, repairs)
    "post_close": (
        "coverage_checked_post_close",
        "🚨 *UNPROTECTED AFTER THE CLOSE*",
        "Extended hours are still trading, and the automatic repair above did not hold.",
        True,
    ),
    "late": (
        "coverage_checked_late",
        "🚨 *STILL UNPROTECTED THIS EVENING*",
        "The repair above did not hold; the 9:00 PM sync is the next automatic attempt.",
        True,
    ),
    "evening": (
        "coverage_verified_evening",
        "🚨 *STILL UNPROTECTED AFTER THE 9 PM REPAIR*",
        "The 9:00 PM sync already tried and did not fix this.\n"
        "Nothing else runs automatically until *9:00 AM ET*, when the stop watchdog "
        "re-arms — at the trade's last stop (#728, 2026-11-21).",
        False,
    ),
}


async def _coverage_watch_job(slot: str = "evening"):
    """Broker-truth coverage check for one slot of the bare window (#646 a1, #649).

    Reads BROKER TRUTH per open live position via the signed #527 detector and pages
    if any position holding shares has no resting stop. Always writes the slot's audit
    row, whether or not there is a gap: that row is the job's own liveness evidence
    (see `health_checks.run_evening_verify_heartbeat` for the 21:10 slot), and without
    it a quiet evening and a dead job are the same silence.

    ⚖ Detection and reporting only — places, cancels and replaces nothing.
    """
    event, headline, next_line, repairs = _COVERAGE_SLOTS[slot]
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    try:
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            check_position_coverage,
        )
        # notify=False: we own the wording here. The detector's own Telegram is deduped
        # per trade per ET day, which would SUPPRESS this page on any ticker it already
        # alerted about intraday — and "the 21:00 repair did not hold" is a new fact.
        result = await check_position_coverage(notify=False)
        gaps = result.get("gaps") or []
        failed = result.get("check_failed") or []
        deferred = result.get("deferred") or []

        await log_audit_event(
            event,
            f"coverage check [{slot}]: examined {result.get('examined', 0)}, "
            f"covered {result.get('covered', 0)}, gaps {len(gaps)}, "
            f"unreadable {len(failed)}, deferred {len(deferred)}",
            json.dumps({
                "examined": result.get("examined", 0),
                "covered": result.get("covered", 0),
                "gaps": gaps,
                "check_failed": failed,
                "deferred": deferred,
            }),
        )

        if not gaps and not failed:
            logger.info(
                f"Coverage check [{slot}]: {result.get('covered', 0)}/"
                f"{result.get('examined', 0)} positions covered"
            )
            return

        # ── #649 REPAIR ARM (operator-authorised 2026-09-12, in-window slots only) ──
        # Re-drive the SIGNED repairer, the same one `sync_positions` calls, and then
        # ASK THE BROKER AGAIN rather than trusting the attempt. A repair that reports
        # success but leaves no live stop must still page — "I tried" is not coverage.
        repaired: list[str] = []
        # #687 ruling (a): tickers the repairer found FLAT at the broker (it placed nothing). The
        # re-check below reads our books, so their page line says what the broker showed instead.
        broker_flat: set[str] = set()
        if repairs and gaps:
            from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
                COVERAGE_BROKER_FLAT_PHRASE,
                _ensure_stop_coverage,
            )
            for gap in gaps:
                try:
                    _msg = await _ensure_stop_coverage(
                        gap.get("trade_id"), gap.get("ticker"),
                        float(gap.get("target") or 0),
                        gap.get("stop_price"),
                        gap.get("signal_type") or "unknown",
                        gap.get("account_mode") or "live",
                    )
                    if isinstance(_msg, str) and COVERAGE_BROKER_FLAT_PHRASE in _msg:
                        broker_flat.add(str(gap.get("ticker")))
                    repaired.append(str(gap.get("ticker")))
                except Exception as _re:  # loud-ok: the re-check below is the real verdict
                    logger.warning(
                        f"Coverage repair [{slot}] raised for {gap.get('ticker')}: {_re}"
                    )
            # BROKER TRUTH AGAIN. Whatever the repairer returned, the question is whether
            # a stop is resting now — the #527 detector is the only thing that answers it.
            result = await check_position_coverage(notify=False)
            gaps = result.get("gaps") or []
            failed = result.get("check_failed") or []
            await log_audit_event(
                f"{event}_repair_attempted",
                f"coverage repair [{slot}]: tried {len(repaired)} "
                f"({', '.join(repaired) or 'none'}), {len(gaps)} still uncovered",
                json.dumps({"slot": slot, "attempted": repaired,
                            "still_uncovered": gaps, "unreadable": failed}),
            )
            if not gaps and not failed:
                logger.info(
                    f"Coverage repair [{slot}]: {len(repaired)} position(s) re-protected"
                )
                return

        # 2026-11-21 follow-up: when the position has no stop BECAUSE a stop was refused against
        # an after-hours price (no sale queued, retried at the next pass), the page says so. The
        # page is still sent, at the same slots; a gap with no such deferral reads as before.
        from agents.market_intelligence.broker.order_manager import (  # exec-boundary-ok: moves-with-job (W2)
            stop_deferral_reasons,
        )
        why = await stop_deferral_reasons([g.get("trade_id") for g in gaps])
        lines = []
        for gap in gaps:
            if str(gap.get("ticker")) in broker_flat:
                lines.append(
                    f"• {gap.get('ticker')}: the broker shows NO position, so no stop was placed; "
                    f"our records still show {float(gap.get('target') or 0):.0f} sh open — "
                    f"`/syncnow` books the exit, or reconcile the row by hand"
                )
                continue
            lines.append(
                f"• {gap.get('ticker')}: holds {float(gap.get('target') or 0):.0f} sh, "
                f"live stop covers {float(gap.get('live_qty') or 0):.0f} sh"
            )
            if why.get(gap.get("trade_id")):
                lines.append(f"  Why: {why[gap.get('trade_id')]}")
        for bad in failed:
            lines.append(f"• {bad.get('ticker')}: broker read FAILED — coverage unknown")
        await send_telegram_message(
            headline + "\n"
            + "\n".join(lines)
            + f"\n\n{next_line}\n"
            "`/syncnow live` re-runs the same repair now."
        )
        logger.warning(
            f"Coverage check [{slot}]: {len(gaps)} gap(s), {len(failed)} unreadable"
        )
    except Exception as e:
        logger.error(f"Coverage check [{slot}] failed: {e}")
        await notify_job_failure(f"coverage_watch_{slot}", str(e))


# ── #486 (2026-09-12): the bounded read runs NIGHTLY now, not by hand ──────────────
# WHY THIS EXISTS. `mi_theme_axis_shadow` is how the engine's view of a theme is compared
# against the judge's, and that comparison needs a bounded, as-of-alert-time value per row.
# The value was filled by a ONE-TIME backfill probe (`scripts/probes/_486_backfill_bounded.py`)
# which last ran 2026-09-07 — a script correctly built for a one-off job. The FORWARD path
# was never built, so every alert captured since has no comparison value: 10 of 598 rows on
# 2026-09-12, growing every scan day. A readout published on that population would measure a
# silently shrinking slice and look worse every week for reasons having nothing to do with
# themes.
#
# WHY NIGHTLY RATHER THAN AT CAPTURE, the obvious alternative: the bounded read needs the
# day's own theme snapshot, which the nightly theme run writes AFTER the alert fires.
# Computing it at capture would read an incomplete picture — precisely why these rows were
# backfilled in the first place (see `theme_axis_shadow.bounded_backfill_anchor` and its
# same-day-latency note). 18:10 sits after the 17:58 co-move refresh and the 18:03
# EOD-unscored writer, so the day's rows exist before this sweeps them, and it is clear of
# BOTH deploy windows (12:00-13:00 and 21:15-22:15 ET) so a deploy restart cannot clip it.
#
# SHADOW ONLY: three columns on a shadow table, no grade / alert / entry / exit / size.
# Idempotent by construction — both the SELECT and the UPDATE filter on
# `bounded_matches_unbounded IS NULL`, so a re-run is a no-op and a row captured live is
# never overwritten.
async def _theme_axis_bounded_sweep_job():
    """Fill the bounded as-of read for any shadow row still missing it (#486).

    Writes an audit row on EVERY run, including the common zero-rows case — without it a
    quiet night and a dead job are the same silence, and this job going dark is exactly
    what produced the gap it exists to close.
    """
    try:
        from agents.market_intelligence.theme_axis_shadow import backfill_bounded_theme_reads
        pool = await get_pool()
        async with pool.acquire() as conn:
            result = await backfill_bounded_theme_reads(conn) or {}
        await log_audit_event(
            "theme_axis_bounded_sweep",
            f"bounded read swept: {result.get('updated', 0)} row(s) filled, "
            f"{result.get('remaining', 0)} still missing",
            json.dumps({k: v for k, v in result.items()
                        if isinstance(v, (int, float, str, bool, type(None)))}),
        )
        logger.info(f"Theme-axis bounded sweep: {result}")
    except Exception as e:
        logger.error(f"Theme-axis bounded sweep failed: {e}")
        await notify_job_failure("theme_axis_bounded_sweep", str(e))


async def _shadow_orb_entry_job():
    """Run at 10:00 AM ET. 5-min shadow ORB entry pass — telemetry only.

    Records would-be 5-min ORB entries for every live MAGNA53 HIGH + 9M
    Day-2 candidate so we can compare 1m vs 5m bar-size outcomes. No
    Alpaca submits, no new alerts.
    """
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.broker.shadow_orb_tracker import run_shadow_pass  # exec-boundary-ok: moves-with-job (W2)
    today = et_today()
    if not get_market_status(today).is_trading_day:
        return None
    logger.info("Shadow ORB entry pass starting...")
    try:
        counts = await run_shadow_pass(today)
        logger.info(f"Shadow ORB entry pass complete: {counts}")
        return counts.get("open", 0)
    except Exception as e:
        logger.error(f"Shadow ORB entry pass failed: {e}")
        await notify_job_failure("shadow_orb_entry", str(e))
        return None


async def _shadow_orb_exit_job():
    """Run at 4:50 PM ET. First the #482 add-on's first-hour ENTRY pass (the 60-minute rows for
    every 5-minute row of the last 14 calendar days that lacks one — it needs the day's minutes
    through the close, so it cannot share the 10:00 slot; no new job id, the #314 precedent), then
    the daily exit step on every open shadow row of both bar sizes. The two halves fail
    independently: a crashed hour pass pages as `shadow_orb_hour_entry` and the exit step still runs."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.broker.shadow_orb_tracker import (  # exec-boundary-ok: moves-with-job (W2)
        run_shadow_hour_pass,
        update_shadow_positions,
    )
    today = et_today()
    if not get_market_status(today).is_trading_day:
        return None
    logger.info("Shadow ORB first-hour entry pass starting...")
    try:
        hour_counts = await run_shadow_hour_pass(today)
        logger.info(f"Shadow ORB first-hour entry pass complete: {hour_counts}")
    except Exception as e:
        logger.error(f"Shadow ORB first-hour entry pass failed: {e}")
        await notify_job_failure("shadow_orb_hour_entry", str(e))
    logger.info("Shadow ORB exit pass starting...")
    try:
        counts = await update_shadow_positions(today)
        logger.info(f"Shadow ORB exit pass complete: {counts}")
        return counts.get("closed", 0) + counts.get("updated", 0)
    except Exception as e:
        logger.error(f"Shadow ORB exit pass failed: {e}")
        await notify_job_failure("shadow_orb_exit", str(e))
        return None


async def _breakout_v1_entry_job():
    """Every minute 09:35-15:55 ET mon-fri — breakout v1 PAPER phase 2 (`broker/breakout_v1_entry.py`): last night's
    list names get their `orh5` buy on the PAPER account (F1 volume curve, the day-low stop re-priced until the fill,
    cancelled when too wide / volume lapses / 15:55 ET). EXECUTION-owned (broker writes). The window is enforced inside
    the tick (the hour="9-15" cron idiom fires wider). A per-name failure is audited + paged inside; a failure of
    the whole tick lands here."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    try:
        from agents.market_intelligence.broker.breakout_v1_entry import run_breakout_v1_entry_tick  # exec-boundary-ok: moves-with-job (W2)
        await run_breakout_v1_entry_tick()
    except Exception as e:
        logger.error(f"breakout v1 entry tick failed: {e}")
        await notify_job_failure("breakout_v1_entry", str(e))


async def _orb_window_cleanup_job():
    """Run at 10:00 AM ET. Cancel unfilled ORB entries that haven't triggered.
    If the stop-limit buy hasn't filled in the first 29 min, the ORB high wasn't
    broken during the window — the setup is invalid and the pending order should
    not sit for six more hours waiting for a failed-gap-reclaim bounce."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return
    logger.info("ORB window cleanup starting (10:00 AM cancel)...")
    try:
        from agents.market_intelligence.broker.order_manager import cancel_unfilled_entries, expire_stale_proposals  # exec-boundary-ok: moves-with-job (W2)
        # Breakout v1's buy rests all day under its own job (cancelled at 15:55 ET by
        # broker/breakout_v1_entry.py) — excluded by SIGNAL TYPE; the small-cap paper lane's
        # unfilled orders in the same paper book are still cancelled here.
        cancelled = await cancel_unfilled_entries(reason="ORB window unfilled",
                                                  exclude_signal_types=(BREAKOUT_V1_STRATEGY_ID,))
        expired = await expire_stale_proposals()   # #436 — dead staged proposals, no broker calls
        logger.info(f"ORB window cleanup: {cancelled} cancelled, {expired} proposal(s) expired")
    except Exception as e:
        logger.error(f"ORB window cleanup failed: {e}")
        await notify_job_failure("orb_window_cleanup", str(e))


async def _rt_miss_digest_job():
    """Run at 10:00 AM ET. ONE morning digest of the residual real-time EP misses the watchdog recorded
    audit-only during the 9:31-9:44 ORB window (operator 7/21 — replaces the per-ticker Telegram blast).
    Intelligence-side, read-only (mi_audit_log + Telegram); no broker calls, no LIVE gate (observability)."""
    from agents.market_intelligence.ep_detector import send_rt_miss_digest
    n = await send_rt_miss_digest()
    logger.info(f"rt_miss_digest_job: {n} residual real-time miss(es) summarized")


async def _eod_ep_recap_job():
    """Run at 4:10 PM ET. One-shot summary of today's HIGH EP outcomes.
    #479: no longer Telegrams directly — the render text goes to
    close_digest.contribute("EP", ...) and lands in the 16:55 Market Close
    Digest. Detection, DB reads, and logs unchanged.

    Fires after _eod_cleanup_job (4:05 PM) so trade rows reflect the settled state.
    On zero-HIGH days: still posts a short feed-telemetry recap when any
    bar-fetch or feed-failure events occurred, so silent SIP degradation
    (subscription lapse, auth failure) surfaces even without HIGH activity.
    Fully silent only when the day had zero HIGH alerts AND zero feed events.
    """
    logger.info("EOD EP recap starting...")
    try:
        from agents.market_intelligence.db import get_ep_outcomes, get_sip_feed_telemetry
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.execution_client import get_data_feed_name
        today = et_today()
        today_str = str(today)
        outcomes = await get_ep_outcomes(days_back=1, tier="HIGH")
        today_outcomes = [o for o in outcomes if str(o.get("alert_date")) == today_str]

        feed_tel = await get_sip_feed_telemetry(today)
        feed = get_data_feed_name()
        feed_line = (
            f"📡 Feed ({feed}): {feed_tel['bars_fetched']} bars · "
            f"{feed_tel['zero_range']} zero-range · "
            f"{feed_tel['subscribe_failed']} subscribe-fail · "
            f"{feed_tel['stream_disconnect']} disconnect"
        )
        feed_alert = (
            feed_tel["subscribe_failed"] > 0
            or (feed == "sip" and feed_tel["zero_range"] > 0 and feed_tel["bars_fetched"] > 0)
        )

        # Judge demotes (operator request 2026-06-10, judge load-bearing same
        # day): "No HIGH EPs" is ambiguous — none detected, or did the judge cut
        # the ones our score rated HIGH? Count them explicitly (always shown, so
        # 0 is an answer, not silence). Per-delta detail stays in the 16:25
        # judge digest; this is the headline count.
        # ⚠ The PREDICATE is judge_direction — the judge's OWN word, which can say
        # "demote" while the tier it set never moved (OKTA 2026-08-27). So the line
        # reports the note as a note and prints the tier that ACTED per name; it must
        # not say "demoted N" when N of those tiers are still sitting at HIGH.
        pool = await get_pool()
        async with pool.acquire() as conn:
            _demoted = await conn.fetch("""
                SELECT ticker, score_tier FROM mi_ep_alerts
                WHERE alert_date = $1 AND judge_direction = 'demote'
                  AND baseline_floor_tier = 'HIGH'
                  AND COALESCE(source, 'live') = 'live'
            """, today)
        if _demoted:
            _dt = ", ".join(
                f"`{r['ticker']}` {r['score_tier'] or '?'}" for r in _demoted[:6])
            judge_line = (f"⚖️ Judge argued a demote on {len(_demoted)} name(s) our score "
                          f"rated HIGH — alert tier that acted: {_dt}")
        else:
            judge_line = "⚖️ Judge argued no demotes on the names our score rated HIGH"

        # Vol-profile Slice 1 (V4, docs/analysis/volume_profile_alert_context_2026-07-27.md):
        # alert-day volume landmark, EOD truth — rendered HERE and not on the alert because
        # 128/196 alerts fire pre-9:45 where "on pace for #1" is premarket noise. All tiers
        # (the ~23% fire rate was measured all-tier). Display + telemetry only (THE LINE);
        # the pass never raises — [] on any failure (audited inside).
        from agents.market_intelligence.vol_profile import eod_vol_landmark_pass
        landmark_lines = await eod_vol_landmark_pass(today)
        landmark_block = ""
        if landmark_lines:
            landmark_block = ("📊 Vol landmark" + ("s" if len(landmark_lines) > 1 else "")
                              + ":\n" + "\n".join(f"  • {l}" for l in landmark_lines))

        if not today_outcomes:
            # Still report feed health — the silent-feed case is exactly why this exists.
            if feed_alert or feed_tel["bars_fetched"] > 0 or _demoted or landmark_lines:
                prefix = "⚠️ " if feed_alert else ""
                # #479: folded into the 16:55 Market Close Digest (same render text).
                close_digest.contribute(
                    "EP",
                    f"{prefix}*EP EOD Recap — {today_str}*\n"
                    f"No HIGH EPs today.\n{judge_line}\n"
                    + (landmark_block + "\n" if landmark_block else "")
                    + feed_line
                )
            logger.info("EOD EP recap: no HIGH EPs today")
            return

        entered_states = {"filled", "closed", "order_placed", "pending_confirmation", "confirmed", "submitting"}
        entered = [o for o in today_outcomes if o.get("pt_status") in entered_states]
        missed = [o for o in today_outcomes if o not in entered]

        lines = [
            f"📊 *EP EOD Recap — {today_str}*",
            f"HIGH: {len(today_outcomes)} detected → {len(entered)} entered · {len(missed)} missed",
            judge_line,
        ]
        for o in entered[:5]:
            pnl = o.get("total_pnl")
            pnl_str = f" ${float(pnl):+,.0f}" if pnl is not None else ""
            lines.append(f"  • `{o['ticker']}` entered{pnl_str}")
        from agents.market_intelligence.broker.skip_reasons import humanize
        for o in missed[:8]:
            lines.append(f"  • `{o['ticker']}` — {humanize(o.get('skip_reason'))}")
        dropped = max(0, len(missed) - 8)
        if dropped:
            lines.append(f"  • …{dropped} more missed")

        if landmark_block:
            lines.append(landmark_block)
        lines.append(feed_line)
        if feed_alert:
            lines.insert(0, "⚠️ *Feed health flagged — see 📡 line below*")

        # #479: folded into the 16:55 Market Close Digest (same render text).
        close_digest.contribute("EP", "\n".join(lines))
        logger.info("EOD EP recap contributed to close digest")
    except Exception as e:
        logger.error(f"EOD EP recap failed: {e}")
        await notify_job_failure("eod_ep_recap", str(e))


async def _orb_reclassify_eod_job():
    """Run at 4:25 PM ET (#183). Re-classify today's cancelled ORB entries on
    COMPLETE bars over the canonical 9:31–10:00 window, correcting the intraday
    classifier's lag-corrupted `clean_miss` labels (AVAV-class). Audit-only —
    writes `orb_cancellation_reclassified`; no trade-state mutation, no
    retroactive Telegram (#123 discipline). Bars from the morning ORB window are
    long settled by now."""
    from agents.market_intelligence.broker.gap_through_telemetry import (  # exec-boundary-ok: moves-with-job (W2)
        reclassify_orb_cancellations_eod,
    )
    from agents.market_intelligence.collector import et_today
    res = await reclassify_orb_cancellations_eod(et_today())
    logger.info(f"ORB reclassify EOD: {res['summary']}; {len(res['flips'])} flip(s)")


async def _post_eod_audit_job():
    """Run at 4:15 PM ET. Trade-side invariants + metrics scan post-EOD cleanup.

    Reads settled `mi_live_trades` rows after 4:05 EOD cleanup and 4:10 recap.
    L1 invariant breaches and L2 metric anomalies fire Telegram immediately;
    L3 drift is silent (rolled up in Sunday digest).

    #604: naked_position is NOT part of this sweep — see
    `_naked_position_pre_close_check_job` / `_naked_position_post_refresh_check_job`
    below. This slot (16:15) sits right after the 16:00 DAY-order stop expiry
    with no replacement stop placed yet (today that's the 16:20
    post_close_stop_refresh; before it existed, 2026-07-27/06-23 relied on
    the next-morning stop_ack_timeout_watchdog instead) — a known, harmless
    gap naked_position used to false-fire in every time.
    """
    logger.info("Post-EOD audit starting...")
    try:
        from agents.market_intelligence.system_audit import run_post_eod_audit
        result = await run_post_eod_audit()
        logger.info(f"Post-EOD audit: {result}")
    except Exception as e:
        logger.error(f"Post-EOD audit failed: {e}", exc_info=True)
        await notify_job_failure("post_eod_audit", str(e))


async def _naked_position_pre_close_check_job():
    """Run at 3:55 PM ET. Naked-position L1 check BEFORE the 16:00 close (#604).

    A DAY-order stop expires at the 16:00 close; checking naked_position
    right after that (the old 16:15 slot) means checking inside a known,
    harmless, after-hours gap before anything re-places the stop — every
    historical firing (2026-08-28, 2026-07-27, 2026-06-23) landed there. This
    slot runs while the market is STILL OPEN (this is a point-in-time check,
    not continuous — continuous market-hours coverage is the separate,
    unmodified `stop_ack_timeout_watchdog`, 9-15 ET every 30s), so a row it
    catches is a genuinely bare position during market hours — a real alarm,
    not the gap artifact.
    """
    logger.info("Naked-position pre-close check starting...")
    try:
        from agents.market_intelligence.system_audit import run_naked_position_check
        result = await run_naked_position_check()
        logger.info(f"Naked-position pre-close check: {result}")
    except Exception as e:
        logger.error(f"Naked-position pre-close check failed: {e}", exc_info=True)
        await notify_job_failure("naked_position_pre_close_check", str(e))


async def _naked_position_post_refresh_check_job():
    """Run at 4:27 PM ET. Naked-position L1 check AFTER the 4:20 PM post-close
    stop refresh (#604).

    Gives the refresh (post_close_stop_refresh, 16:20 ET) a 7-minute buffer to
    finish before asking. If a position is STILL bare at this point, the
    refresh genuinely failed to re-cover it and this is a real alarm — not a
    replacement for the refresh job (untouched), just a later look at its
    result.
    """
    logger.info("Naked-position post-refresh check starting...")
    try:
        from agents.market_intelligence.system_audit import run_naked_position_check
        result = await run_naked_position_check()
        logger.info(f"Naked-position post-refresh check: {result}")
    except Exception as e:
        logger.error(f"Naked-position post-refresh check failed: {e}", exc_info=True)
        await notify_job_failure("naked_position_post_refresh_check", str(e))


async def _crypto_nightly_ingest_job():
    """Run at 6:00 PM ET. Crypto RS shadow-mode ingest pipeline.

    See agents/market_intelligence/crypto/ingest.py::run_nightly for details.
    Always-on data collection regardless of CRYPTO_RS_ENABLED flag — the flag
    only gates Telegram surfaces, not ingest itself.
    """
    logger.info("Crypto RS nightly ingest starting...")
    try:
        from agents.market_intelligence.crypto.ingest import run_nightly
        result = await run_nightly()
        logger.info(f"Crypto RS ingest: {result}")
        return int(result.get("coins_scored") or 0)
    except Exception as e:
        logger.error(f"Crypto RS ingest failed: {e}", exc_info=True)
        await notify_job_failure("crypto_nightly_ingest", str(e))
        return None


async def _crypto_category_refresh_job():
    """Run Sundays at 19:00 ET. Refresh CG category membership for all
    universe coins -> crypto_categories table.

    Heavy CG fanout (~250 /coins/{id} calls); rate-limited to 30/min.
    Daily would burn the budget for no benefit since taxonomy is low-churn.
    """
    logger.info("Crypto category refresh starting...")
    try:
        from agents.market_intelligence.crypto.categories import refresh_category_membership
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT coin_id FROM crypto_universe ORDER BY mcap_rank NULLS LAST LIMIT 250"
            )
        coin_ids = [r["coin_id"] for r in rows]
        n = await refresh_category_membership(coin_ids)
        logger.info(f"Crypto category refresh: {n} (coin, category) pairs")
        return int(n or 0)
    except Exception as e:
        logger.error(f"Crypto category refresh failed: {e}", exc_info=True)
        await notify_job_failure("crypto_category_refresh", str(e))
        return None


async def _parabolic_scan_job():
    """Run at 5:15 PM ET. Scan universe for parabolic-short candidates.

    Slots between 5:00 PM nightly_data_pull (which refreshes mi_daily_closes)
    and 5:30 PM post_nightly_audit. Persists every scored ticker (incl.
    `unqualified`) to mi_parabolic_candidates so thresholds can be tuned
    against historical scans. Telegram digest only fires on non-empty results
    (parabolas are rare — silence is the expected daily state).

    #314 (ADR 0020 card B3): after the scan, the parabolic-SHORT forward shadow runs in the same job —
    it arms tonight's climax candidates (post-exclusions), advances every open episode from stored bars,
    and writes arm / trigger / outcome rows. NO order path (its only broker reach is the read-only
    `execution_client.get_asset`). It is isolated: a shadow failure pages on its own and the scan's digest
    still goes out, and a scan failure does not stop open episodes from settling (the shadow reads the
    persisted candidates and stored bars, not the scan's return value). Imported INSIDE the function —
    `scheduler.py` is on the execution image's module list and execution must never load it.
    """
    logger.info("Parabolic scan starting...")
    from agents.market_intelligence.collector import et_today
    trade_date = et_today()
    by_stage: dict = {}
    # Closed day: no new bars, so the scan and its message stand down. The shadow leg below still runs -
    # its one audit row per night is how a dead shadow is told apart from a quiet one.
    closed = await _stood_down_closed_day(JOB_PARABOLIC_SCAN, trade_date)
    try:
        if not closed:
            from agents.market_intelligence.parabolic_detector import run_parabolic_scan
            by_stage = await run_parabolic_scan(trade_date)
    except Exception as e:
        logger.error(f"Parabolic scan failed: {e}", exc_info=True)
        await notify_job_failure(JOB_PARABOLIC_SCAN, str(e))
    shadow = None
    try:
        from agents.market_intelligence.parabolic_short_shadow import run_parabolic_short_shadow
        shadow = await run_parabolic_short_shadow(trade_date)
        if shadow.get("errors"):
            await notify_job_failure(
                "parabolic_short_shadow",
                f"{len(shadow['errors'])} episode error(s): " + " | ".join(shadow["errors"][:3]))
    except Exception as e:
        logger.error(f"Parabolic short shadow failed: {e}", exc_info=True)
        await notify_job_failure("parabolic_short_shadow", str(e))
    try:
        if not closed:
            from agents.market_intelligence.parabolic_digest import send_new_parabolic_names
            await send_new_parabolic_names(by_stage, shadow=shadow)
    except Exception as e:
        logger.error(f"Parabolic digest failed: {e}", exc_info=True)
        await notify_job_failure(JOB_PARABOLIC_SCAN, str(e))


async def _flag_break_scan_job():
    """Run every 5 min during market hours. Intraday flag-break detector
    (#94, ADR 0005, 2026-05-23 ship Commit 1).

    Cron fires hourly minute=*/5 9-15 (Mon-Fri); this function gates
    internally to 9:35 AM – 3:55 PM ET so we skip pre-9:35 (opening
    range settles) and post-3:55 (closing-auction noise). Pattern
    matches run_9m_scan's internal time gate.

    Telemetry-only first ship: writes mi_flag_breaks rows + audit events +
    Telegram alert. No entry execution. Forward-return validation gated
    on N>=10 settled breaks (data_gated_reviews.yaml::intraday_flag_break
    review, filed in Commit 2).
    """
    now_et = datetime.now(_ET)
    if not (_dt_time(9, 35) <= now_et.time() <= _dt_time(15, 55)):
        return 0
    try:
        from agents.market_intelligence.flag_detector import run_intraday_flag_break_scan
        n = await run_intraday_flag_break_scan(now_et)
        return int(n) if n is not None else 0
    except Exception as e:
        logger.error(f"intraday_flag_break_scan failed: {e}", exc_info=True)
        await notify_job_failure(JOB_FLAG_BREAK_SCAN, str(e))
        return None


async def _support_test_scan_job():
    """Run every 5 min during market hours. Intraday support-test detector
    (#95, entry-technique #2, 2026-05-24 ship).

    Counter-trend mechanic — detects when price tests base_low and bounces.
    Cron fires minute=*/5 9-15 (Mon-Fri); function gates internally to
    9:35 AM – 3:55 PM ET. NO volume gate per Morales methodology.
    Telemetry-only shadow phase; N>=10 settled before paper.
    """
    now_et = datetime.now(_ET)
    if not (_dt_time(9, 35) <= now_et.time() <= _dt_time(15, 55)):
        return 0
    try:
        from agents.market_intelligence.flag_detector import run_intraday_support_test_scan
        n = await run_intraday_support_test_scan(now_et)
        return int(n) if n is not None else 0
    except Exception as e:
        logger.error(f"intraday_support_test_scan failed: {e}", exc_info=True)
        await notify_job_failure(JOB_SUPPORT_TEST_SCAN, str(e))
        return None


async def _ma_pullback_scan_job():
    """Run every 5 min during market hours. Intraday MA-pullback detector
    (#96, entry-technique #3, 2026-05-24 ship).

    Classic VCP/Minervini pullback to SMA10 or SMA20 inside the range.
    LIGHT-VOLUME gate (today_pace ≤ ADV) — the defining characteristic.
    Telemetry-only shadow phase; N>=10 settled before paper.
    """
    now_et = datetime.now(_ET)
    if not (_dt_time(9, 35) <= now_et.time() <= _dt_time(15, 55)):
        return 0
    try:
        from agents.market_intelligence.flag_detector import run_intraday_ma_pullback_scan
        n = await run_intraday_ma_pullback_scan(now_et)
        return int(n) if n is not None else 0
    except Exception as e:
        logger.error(f"intraday_ma_pullback_scan failed: {e}", exc_info=True)
        await notify_job_failure(JOB_MA_PULLBACK_SCAN, str(e))
        return None


async def _intraday_signals_eod_digest_job():
    """16:00 ET — ONE consolidated digest of the day's 5 intraday entry-technique
    shadow detectors (#168 noise fix, 2026-06-07). Replaces the ~23/day per-tick
    pings (now default-off) with a single roll-up; reads the persisted tables, so
    detection + telemetry are untouched. Suppressed entirely on zero-fire days."""
    from shared.dates import et_today as _et_today
    run_day = _et_today()      # #672: the DATA day — pinned to the slot on a recovery re-run
    if not get_market_status(run_day).is_trading_day:
        logger.info("intraday signals digest: non-trading day — skip")
        return 0
    from agents.market_intelligence.flag_detector import run_intraday_signals_eod_digest
    n = await run_intraday_signals_eod_digest(run_day)
    logger.info(f"intraday signals EOD digest: {n} signals surfaced")
    return int(n) if n is not None else 0


async def _low_vol_rest_scan_job():
    """Run every 5 min during market hours. Intraday low-volume-rest detector
    (#97, entry-technique #4). A quiet tight coil INSIDE the base on dried-up
    volume (no test/bounce — the calm is the signal). Telemetry-only shadow
    phase; N>=10 settled before paper.
    """
    now_et = datetime.now(_ET)
    if not (_dt_time(9, 35) <= now_et.time() <= _dt_time(15, 55)):
        return 0
    try:
        from agents.market_intelligence.flag_detector import run_intraday_low_vol_rest_scan
        n = await run_intraday_low_vol_rest_scan(now_et)
        return int(n) if n is not None else 0
    except Exception as e:
        logger.error(f"intraday_low_vol_rest_scan failed: {e}", exc_info=True)
        await notify_job_failure(JOB_LOW_VOL_REST_SCAN, str(e))
        return None


async def _undercut_rally_scan_job():
    """Run every 5 min during market hours. Intraday U&R (Undercut & Rally)
    detector (#98, entry-technique #5, Morales/OWL, 2026-05-31 ship).

    A shallow stop-run BELOW base_low (deeper than the support-test ≤2% band)
    that then reclaims back above it. NO volume gate (Morales). Telemetry-only
    shadow phase; N>=10 settled before paper.
    """
    now_et = datetime.now(_ET)
    if not (_dt_time(9, 35) <= now_et.time() <= _dt_time(15, 55)):
        return 0
    try:
        from agents.market_intelligence.flag_detector import run_intraday_undercut_rally_scan
        n = await run_intraday_undercut_rally_scan(now_et)
        return int(n) if n is not None else 0
    except Exception as e:
        logger.error(f"intraday_undercut_rally_scan failed: {e}", exc_info=True)
        await notify_job_failure(JOB_UNDERCUT_RALLY_SCAN, str(e))
        return None


# Telegram formatting helpers (`_md_escape`, `_humanize_downgrade_reason`, the
# `_DOWNGRADE_REASON_*` maps, and `_build_judge_delta_message`) were re-homed to
# briefing.py (#121, 2026-06-23) — a scheduler shouldn't own message formatting.
# Imported lazily at the call sites below to avoid pulling briefing at module load.


_PROSE_DOWNGRADE_EVENT = "catalyst_prose_mismatch_downgrade"
_HEDGE_DOWNGRADE_EVENT = "catalyst_pplx_hedge_downgrade"
# Two rows for a failed extraction: it raised, or the extractor returned its failure and the grade was
# kept (the 2026-08-06 outage shape, the common one).
_EXTRACTION_FAILED_EVENTS = ("extraction_error", "catalyst_extraction_failed_grade_kept")


def _audit_ticker(row) -> str:
    """The ticker of a downgrade / extraction audit row: its detail JSON when there is one (the hedge
    row's summary has no colon), else the summary's `TICKER:` prefix."""
    try:
        t = (json.loads(row["detail"] or "{}") or {}).get("ticker")
        if t:
            return str(t)
    except (ValueError, TypeError, AttributeError):
        pass
    return (row["summary"] or "").split(":", 1)[0].strip()


async def _catalyst_downgrade_digest_job():
    """Morning roll-up of catalyst-downgrade alerts (#143, 2026-05-28).

    Queries mi_audit_log for today's three catalyst-downgrade events (revenue
    gate, no-fresh-news prose, hedged search answer) and failed metric
    extractions, and renders one digest at 10:10 ET (5 min after EP scan window
    closes at 10:00). Empty day → no Telegram. It is the only message for these
    (except a stock he called a real EP, pinged by the scan), so a digest that
    cannot be sent pages.

    2026-05-28 ship-day bug: original implementation drained an
    in-process accumulator in ep_detector, which got reset on the
    10:04:31 container restart and lost the morning's 9 downgrades.
    Same in-process-state-vs-restart bug class as the IBM `sync_positions`
    fix (#137) and the EP watchdog (commit 99f66f1). The audit row is
    the source of truth; sourcing the digest from it survives any
    restart, deploy, or process-recycle event.

    Audit log retains per-ticker rows for `/rubric TICKER` drilldown.
    """
    from agents.market_intelligence.collector import _ET
    from agents.market_intelligence.audit_events import (
        CATALYST_EARNINGS_REVENUE_WEAK_DOWNGRADE,
    )
    from agents.market_intelligence.briefing import (
        _md_escape, _humanize_downgrade_reason,
    )
    now_et = datetime.now(_ET)
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT event_type, summary, detail, created_at
            FROM mi_audit_log
            WHERE event_type = ANY($2::text[])
              AND (created_at AT TIME ZONE 'America/New_York')::date = $1
            ORDER BY created_at ASC
            """,
            now_et.date(),
            [CATALYST_EARNINGS_REVENUE_WEAK_DOWNGRADE, _PROSE_DOWNGRADE_EVENT,
             _HEDGE_DOWNGRADE_EVENT, *_EXTRACTION_FAILED_EVENTS],
        )
        # #321 self-verify: today's LIVE YoY-recoveries (a wrongly-downgraded name rescued by the
        # prior-year comparable). Surfaced here so the operator SEES the fix firing, not infers from silence.
        rescued = await conn.fetch(
            """
            SELECT summary FROM mi_audit_log
            WHERE event_type = 'catalyst_yoy_recovered_live'
              AND (created_at AT TIME ZONE 'America/New_York')::date = $1
            ORDER BY created_at ASC
            """,
            now_et.date(),
        )
        if not rows and not rescued:
            return 0
        # One line per (event, ticker): the prose and extraction rows repeat every scan tick.
        downgrades: dict[tuple[str, str], object] = {}
        failed_extractions: list[str] = []
        for r in rows:
            event = r.get("event_type") or CATALYST_EARNINGS_REVENUE_WEAK_DOWNGRADE
            t = _audit_ticker(r)
            if event in _EXTRACTION_FAILED_EVENTS:
                if t not in failed_extractions:
                    failed_extractions.append(t)
            else:
                downgrades.setdefault((event, t), r)
        # Defer to the load-bearing judge (#249): a catalyst the FLOOR downgraded but the JUDGE
        # promoted to an authoritative HIGH should not read as a bare downgrade contradicting the
        # HIGH alert 20 min earlier (LZB 6/17). Annotate those lines so the digest is coherent
        # with the alert rather than fighting it. (Only queried when there ARE downgrades.)
        judge_rows = await conn.fetch(
            "SELECT ticker, score_tier, grade_engine_authority FROM mi_ep_alerts WHERE alert_date = $1",
            now_et.date(),
        )
        # The prose and hedge rows are written BEFORE the final grade resolve, which can reverse them:
        # read the acting grade off today's scan rows (latest wins) so the line does not claim a cut
        # that did not stick.
        recheck = [t for (ev, t) in downgrades if ev in (_PROSE_DOWNGRADE_EVENT, _HEDGE_DOWNGRADE_EVENT)]
        acting_grades = {}
        if recheck:
            for g in await conn.fetch(
                "SELECT ticker, catalyst_quality FROM mi_ep_scan_log "
                "WHERE scan_date = $1 AND ticker = ANY($2::text[]) AND catalyst_quality IS NOT NULL "
                "ORDER BY scan_time_et ASC NULLS FIRST, id ASC",
                now_et.date(), recheck,
            ):
                acting_grades[g["ticker"]] = g["catalyst_quality"]
    judge_map = {jr["ticker"]: jr for jr in judge_rows}

    lines = [
        f"📉 *Catalyst downgrades — morning digest ({len(downgrades)})*",
        "_LLM-graded narrative strong, methodology rubric disagrees._",
        "",
    ]
    for (event, ticker), r in downgrades.items():
        # Summary shape from ep_detector audit emit:
        #   "{TICKER}: {from_quality} → routine (earnings catalyst, {reason})"
        # Markdown-escape the dynamic content — `from_quality` (e.g.
        # `game_changer`) and the humanized reason can both contain `_`
        # which Markdown V1 parses as italic delimiters (#148).
        summary = r["summary"] or ""
        jr = judge_map.get(ticker)
        judge_promoted = bool(jr and jr["grade_engine_authority"] == "judge"
                              and jr["score_tier"] == "HIGH")
        inner = summary.split("(earnings catalyst, ", 1)
        if event == _PROSE_DOWNGRADE_EVENT:
            line = f"• {_md_escape(ticker)}: strong → routine — the news text says nothing fresh"
            acting = acting_grades.get(ticker)
            if acting and acting != "routine":
                line += f" _(reversed: company event found, grade is {_md_escape(acting)})_"
        elif event == _HEDGE_DOWNGRADE_EVENT:
            line = f"• {_md_escape(summary.replace(ticker, ticker + ':', 1))} — the news search was unsure"
            acting = acting_grades.get(ticker)
            if acting and not summary.endswith(f"→ {acting}"):
                line += f" _(the grade is now {_md_escape(acting)})_"
        elif len(inner) == 2:
            head = inner[0].rstrip(" (")
            reason_raw = inner[1].rstrip(")")
            reason_human = _humanize_downgrade_reason(reason_raw)
            line = f"• {_md_escape(head)} — {_md_escape(reason_human)}"
        else:
            line = f"• {_md_escape(summary)}"
        if judge_promoted:
            line += "  _(↑ judge promoted to HIGH — authoritative)_"
        lines.append(line)
    if rescued:
        # Belt-and-braces dedup by ticker at RENDER time, independent of the source-side
        # guard in ep_detector.py — the digest must never inflate even if a future event
        # is added to this query without its own per-ticker/day dedup (KRNT logged 5x on
        # 2026-08-12 and the digest read "10 rescued" for what was really 1 rescue).
        _seen_rescued: set[str] = set()
        _rescued_tickers = []
        for rs in rescued:
            t = (rs["summary"] or "").split(":", 1)[0].strip()
            if t and t not in _seen_rescued:
                _seen_rescued.add(t)
                _rescued_tickers.append(t)
        _rtix = ", ".join(_md_escape(t) for t in _rescued_tickers)
        lines.append("")
        lines.append(f"🟢 *{len(_rescued_tickers)} rescued* — wrongly downgraded for a missing YoY, prior-year recovered (#321): {_rtix}")
    if failed_extractions:
        lines.append("")
        # "at least once": a failure is retried every scan, and a later try may have worked
        lines.append("⚠️ *Reading the revenue numbers failed at least once:* "
                     + ", ".join(_md_escape(t) for t in failed_extractions))
    lines.append("")
    lines.append("_Drilldown: `/rubric TICKER` for full breakdown._")
    try:
        delivered = await send_telegram_message("\n".join(lines))
    except Exception as e:
        logger.error(f"catalyst_downgrade_digest Telegram failed: {e}")
        delivered = False
    if delivered is False:
        names = sorted({t for (_, t) in downgrades} | set(failed_extractions))
        await notify_job_failure(
            "catalyst_downgrade_digest", f"digest NOT delivered: {', '.join(names)}")
    return len(downgrades) + len(failed_extractions)


async def _9m_pace_digest_job():
    """End-of-day rollup of 9M EP pace (anticipation) alerts (#133; EOD
    consolidation 2026-06-07).

    Pace alerts are projection-based — "on track to hit 9M by close" — not
    realtime-actionable (they were ~89% of pinged 9M volume). Moved from 3×
    hourly (10/11/12 ET) to ONE 16:00 ET roll-up of the whole trading day,
    matching the entry-technique EOD digest (#168). Actual 9M crossings still
    ride the prompt per-tick digest in ninem_detector.

    Dedup: skip tickers that ALSO fired as actual today (already pinged
    realtime). Ranked by projected volume, capped with overflow. Empty day →
    no Telegram.
    """
    from shared.dates import et_today as _et_today
    run_day = _et_today()      # #672: the DATA day — pinned to the slot on a recovery re-run
    if not get_market_status(run_day).is_trading_day:
        # Mirror the entry-technique digest sibling + #120 precedent: don't query
        # or fire on weekday market holidays (mon-fri cron alone doesn't exclude them).
        logger.info("9m pace digest: non-trading day — skip")
        return 0
    pool = await get_pool()
    # The window belongs to the DATA day, not the clock. On a recovery re-run `run_day` is the
    # MISSED slot's day, so the scan has to cover that day and stop at its end — running to
    # "now" would sweep a day or more of later rows into a digest labelled with the old date.
    window_start = datetime.combine(run_day, _dt_time.min, tzinfo=_ET)
    window_end = min(datetime.now(_ET), window_start + timedelta(days=1))

    # `created_at` is TIMESTAMPTZ — compare directly against tz-aware
    # datetime params. Original SQL applied `AT TIME ZONE 'America/New_York'`
    # to the column (yielding naive TIMESTAMP) while passing tz-aware params,
    # which asyncpg refuses with "can't subtract offset-naive and offset-aware
    # datetimes" — caught 2026-05-28 first-fire, job failed in 89ms.
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT ticker, projected_vol, current_price, gap_pct
            FROM mi_9m_ep_alerts
            WHERE is_anticipation = TRUE
              AND created_at >= $1
              AND created_at <  $2
            """,
            window_start, window_end,
        )
        actual_tickers_row = await conn.fetch(
            """
            SELECT DISTINCT ticker
            FROM mi_9m_ep_alerts
            WHERE is_anticipation = FALSE
              AND created_at >= $1
              AND created_at <  $2
            """,
            window_start, window_end,
        )

    if not rows:
        return 0

    actual_set = {r["ticker"] for r in actual_tickers_row}
    seen: dict[str, dict] = {}
    for r in rows:
        if r["ticker"] in actual_set:
            continue
        # Most-recent row per ticker wins (highest projection within window)
        prior = seen.get(r["ticker"])
        if prior is None or (r["projected_vol"] or 0) > (prior["projected_vol"] or 0):
            seen[r["ticker"]] = dict(r)

    if not seen:
        return 0

    ranked_all = sorted(
        seen.values(),
        key=lambda r: (r["projected_vol"] or 0),
        reverse=True,
    )
    ranked = ranked_all[:20]

    date_str = run_day.strftime("%b %d")      # #672: the missed day on a recovery, not today
    parts = [
        f"🏦 *9M EP Pace — EOD {date_str} ({len(ranked_all)})*",
        "_Projection-based anticipations · watchlist, not entries._",
    ]
    for r in ranked:
        proj_m = (r["projected_vol"] or 0) / 1_000_000
        parts.append(
            f"• `{r['ticker']}` ~{proj_m:.1f}M proj "
            f"${r['current_price']:.2f} +{(r['gap_pct'] or 0):.1f}%"
        )
    if len(ranked_all) > 20:
        parts.append(f"…+{len(ranked_all) - 20} more")
    # #479: folded into the 16:55 Market Close Digest (same render text).
    # Detection-layer pace only, non-empty days only (empty returns above) —
    # the deprecated 9M Day 2 STRATEGY gets no line anywhere (operator 7/17).
    close_digest.contribute("9M", "\n".join(parts))
    return len(ranked)


async def _position_mgmt_judge_job():
    """ADR 0014 / #300 P3 — the 16:00-class daily SHADOW management-judge pass over open live
    positions. ZERO execution authority: one bounded verdict (HOLD/PARTIAL_TAKE/TRAIL_TIGHTEN/
    FORCE_EXIT) + rationale per position, persisted to mi_position_mgmt_decisions + a digest line,
    accruing the agree/disagree-with-mechanical evidence the load-bearing P3 will need (graduation
    = post-launch + own evidence + CHANGE_PROCESS + sign-off). DB-sourced ground truth; current
    price from a LIVE snapshot (never mi_daily_closes — the part-1 QURE stale-close artifact);
    per-position fail-open. Skips non-trading days."""
    from shared.dates import et_today as _et_today
    if not get_market_status(_et_today()).is_trading_day:   # #672: pinned on a recovery re-run
        logger.info("position mgmt judge: non-trading day — skip")
        return 0
    from agents.market_intelligence.mgmt_judge import run_position_mgmt_judge
    await run_position_mgmt_judge(send=True)
    return 1


async def _judge_delta_digest_job():
    """EOD push of the EP Holistic Grade Judge's bidirectional deltas (#240 / W3,
    2026-06-09). The judge_delta_review.py / unjustified_demotion_sweep.py surfaces
    are PULL (operator runs them); this is the PUSH complement — once a day, the names
    the judge moved UP or DOWN vs our own score's tier land in Telegram so the
    judgment-correctness review doesn't depend on remembering to run a script.

    DB-sourced (feedback_scheduler_aggregators_db_sourced): reads today's judged rows
    straight from mi_ep_alerts — never module state. Empty day → no Telegram (the judge
    is shadow until the W2 flip + most days have 0 deltas; build-ahead-of-data). The
    subtitle reflects the LIVE authority toggle so the operator always knows whether the
    deltas DROVE entries (toggle ON) or are advisory (OFF)."""
    from shared.dates import et_today as _et_today
    run_day = _et_today()      # #672: the DATA day — pinned to the slot on a recovery re-run
    if not get_market_status(run_day).is_trading_day:
        logger.info("judge delta digest: non-trading day — skip")
        return 0
    from agents.market_intelligence.db import get_holistic_judge_enabled
    from agents.market_intelligence.briefing import _build_judge_delta_message
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT ticker, baseline_floor_tier, judge_tier, judge_direction,
                   judge_materiality_tier, gap_pct, judge_rationale
            FROM mi_ep_alerts
            WHERE alert_date = $1
              AND judge_tier IS NOT NULL
              AND judge_direction IN ('promote', 'demote')
            ORDER BY CASE judge_direction WHEN 'promote' THEN 0 ELSE 1 END,
                     gap_pct DESC NULLS LAST
            """,
            run_day,
        )
    if not rows:
        return 0

    authority_on = False
    try:
        authority_on = await get_holistic_judge_enabled()
    except Exception:  # loud-ok: display-only; default to the safe "advisory" framing, no state change
        pass

    msg = _build_judge_delta_message(rows, authority_on, run_day.strftime("%b %d"))
    # #479: folded into the 16:55 Market Close Digest (same render text).
    close_digest.contribute("JUDGE", msg)
    return len(rows)


async def _close_digest_job():
    """16:55 ET — send the Market Close Digest (#479 half-1, operator-ruled).

    The ONE post-close message: the book and the concentration flag, read from the database, plus
    what the 16:00–16:30 jobs buffered (intraday_signals 16:00 · position_mgmt_judge 16:02 ·
    eod_ep_recap 16:10 · 9m_pace 16:20 · judge_delta 16:25 · news_quality_drift 16:30). Writes one
    market_close_digest_sent audit row; a failed send pages. Observability only; real-time alerts
    are untouched.
    """
    return await close_digest.build_and_send(booted_at=_boot_at)


async def _order_status_reconcile_job(lookback_days: int = 90, run_coverage_drift: bool = True):
    """Periodic DB↔Alpaca order-status reconciliation (#123, 2026-05-26).

    Catches silent stops (Apollo never sees the trade_update stream event)
    and stuck PENDING_NEW/new/accepted orders that diverge from Alpaca's
    authoritative state. Runs every 15 min during market hours +
    one-shot on container boot.

    Audit-only — no Telegram (advisor 2026-05-26: retroactive 'stop fired
    hours ago' alerts are operationally confusing; operator drills via
    `/audit order_status_reconciled`).

    #184 ADR 0008 increment 2 (2026-07-05): right after the order-status
    reconcile, runs the READ-ONLY DB↔broker coverage-drift detector
    (positions + open orders vs mi_live_trades) for each active account
    mode — same 15-min cadence, consolidated onto this existing job rather
    than a new one (per the consolidate-surfaces rule). Coverage-drift is
    strictly observe-only (audit rows + Telegram; no mutation) but still
    runs under its own per-mode try/except — an exception there must never
    break this reconcile job (loud: logged + audited, never silently
    swallowed). `run_coverage_drift=False` on the #150 1-minute open-window
    variant below.
    """
    try:
        from agents.market_intelligence.broker.order_manager import reconcile_all_modes  # exec-boundary-ok: moves-with-job (W2)
        result = await reconcile_all_modes(lookback_days=lookback_days)
        if result.get("updated", 0) > 0 or result.get("errors", 0) > 0:
            logger.info(
                f"order_status_reconcile: examined={result['examined']} "
                f"updated={result['updated']} errors={result['errors']}"
            )

        if run_coverage_drift:
            from agents.market_intelligence.broker.coverage_drift import detect_coverage_drift  # exec-boundary-ok: moves-with-job (W2)
            for mode in active_account_modes():
                try:
                    await detect_coverage_drift(mode)
                except Exception as e:
                    from agents.market_intelligence.audit_events import COVERAGE_DRIFT_CHECK_FAILED
                    logger.exception(f"coverage_drift_check[{mode}] failed: {e}")
                    await log_audit_event(
                        COVERAGE_DRIFT_CHECK_FAILED,
                        f"coverage-drift check crashed for {mode}: {e}",
                        f"account_mode={mode}",
                    )

            # #455 R4 stage-1 (2026-07-16): ALERT-ONLY intraday drawdown-crossing
            # check on the LIVE book — piggybacked on this 15-min cycle per the
            # consolidate-surfaces rule (the 16:12 EOD breaker still owns ALL
            # state/sizing; this only closes the intraday VISIBILITY gap). Gated
            # on run_coverage_drift like coverage-drift so the #150 1-minute
            # open-window variant doesn't add ~10 get_account calls each morning.
            # run_intraday_drawdown_check never raises by contract; wrapped
            # anyway — a failure here must never break the reconcile cycle.
            try:
                from agents.market_intelligence.broker.intraday_drawdown import run_intraday_drawdown_check  # exec-boundary-ok: moves-with-job (W2)
                await run_intraday_drawdown_check()
            except Exception as e:
                logger.exception(f"intraday_drawdown_check failed: {e}")

        return result.get("updated", 0)
    except Exception as e:
        logger.error(f"order_status_reconcile_job failed: {e}", exc_info=True)
        await notify_job_failure(JOB_ORDER_STATUS_RECONCILE, str(e))
        return None


async def _order_status_reconcile_job_open():
    """#150 open-window variant — 1-day lookback only. The 9:31-9:40 every-minute
    cadence exists to time TODAY's pending_new->new transition; a 90-day sweep would
    re-poll every stale non-terminal order ~10x/morning for nothing (/simplify
    efficiency finding 2026-06-02).

    run_coverage_drift=False (#184): the 15-min job above already runs the
    coverage-drift check on its own cadence — running it 10x every morning on
    this tight timing-only cadence would be redundant noise on top of that.
    """
    return await _order_status_reconcile_job(lookback_days=1, run_coverage_drift=False)


async def _credit_check_job():
    """08:00 + 18:00 ET Mon-Fri - proactive Anthropic low-balance warning (credit_ledger.py).
    Fail-open inside run_credit_check; silent when no balance was ever recorded."""
    from agents.market_intelligence.credit_ledger import run_credit_check
    await run_credit_check()


async def _backup_health_check_job():
    """Daily check that off-site backup completed within last 36h.

    Cron runs nightly at 02:00 ET (host-level /home/apollo/backup.sh).
    Success writes `gdrive_backup_success` audit row; failure writes
    `gdrive_backup_failed` + Telegrams from the bash script directly.
    This check is the BACKSTOP: if the cron itself stops firing (host
    reboot, cron daemon down), no audit row gets written at all —
    silent failure. This job alerts on absence.

    Fires at 04:30 ET (2.5 hours after backup runs at 02:00 ET) so a
    slow upload has time to complete. Stale threshold: 36h covers
    weekend + Memorial-Day-class gaps without flapping.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("""
            SELECT
              MAX(CASE WHEN event_type='gdrive_backup_success'  THEN created_at END) AS last_pg,
              MAX(CASE WHEN event_type='gdrive_secrets_success' THEN created_at END) AS last_secrets,
              MAX(CASE WHEN event_type IN (
                  'gdrive_backup_failed','gdrive_secrets_failed',
                  'backup_failed','secrets_backup_skipped'
              ) THEN created_at END) AS last_failure
            FROM mi_audit_log
        """)
    last_pg, last_secrets, last_failure = row["last_pg"], row["last_secrets"], row["last_failure"]

    now = datetime.now(_ET)

    if last_pg is None:
        await send_telegram_message(
            "🚨 *Apollo off-site backup MISSING*\n"
            "No `gdrive_backup_success` event ever recorded.\n"
            "Run `/home/apollo/backup.sh` manually to surface the failure mode.",
            # #652: NO parse_mode — take the converting default. These three kept the
            # legacy opt-in when the default flipped, and the third one is a LIVE 400:
            # "pg_dump is current" carries ONE bare `_` outside any backtick span, so
            # Telegram rejects the whole message and the plain-text retry then STRIPS
            # the underscores — a disaster-recovery page arriving degraded. Verified by
            # counting unmatched underscores outside backticks, 2026-09-19. The other
            # two are safe only by accident (every `_` happens to sit inside backticks).
        )
        return

    pg_hours = (now - last_pg.astimezone(_ET)).total_seconds() / 3600.0
    secrets_hours = (
        (now - last_secrets.astimezone(_ET)).total_seconds() / 3600.0
        if last_secrets else None
    )

    fail_note = ""
    if last_failure and last_failure > last_pg:
        fail_note = f"\nLast failure: {last_failure.astimezone(_ET).strftime('%Y-%m-%d %H:%M ET')}"

    if pg_hours > 36:
        await send_telegram_message(
            f"🚨 *Apollo off-site backup STALE*\n"
            f"Last `gdrive_backup_success`: {last_pg.astimezone(_ET).strftime('%Y-%m-%d %H:%M ET')} "
            f"({pg_hours:.1f}h ago){fail_note}\n"
            f"Check `/home/apollo/backups/gdrive.log` on prod.",
        )
    elif secrets_hours is None or secrets_hours > 36:
        # pg_dump fresh but encrypted secrets blob stale → passphrase file
        # probably missing or GPG failing. Defense in depth per advisor 2026-05-23.
        secrets_summary = (
            "never recorded" if secrets_hours is None
            else f"last {last_secrets.astimezone(_ET).strftime('%Y-%m-%d %H:%M ET')} ({secrets_hours:.1f}h ago)"
        )
        await send_telegram_message(
            f"🚨 *Apollo secrets backup STALE*\n"
            f"pg_dump is current ({pg_hours:.1f}h ago) but encrypted secrets blob is {secrets_summary}.\n"
            f"Recreate `/home/apollo/.backup-passphrase` per `docs/ops/disaster_recovery.md` Phase 6.{fail_note}",
        )


async def _flag_scan_job():
    """Run at 5:25 PM ET. Continuation-flag detector daily pass.

    Runs before the 5:30 post_nightly_audit. Persists
    every scored ticker (incl. `unqualified`) to mi_flag_candidates so
    thresholds can be retuned offline. TRIGGERED rows fire single-ticker
    Telegram alerts as found; daily digest summarizes the rest with
    zero-suppression on quiet days.
    """
    logger.info("Flag scan starting...")
    try:
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.flag_detector import run_flag_scan
        by_stage = await run_flag_scan(et_today())
        # send_flag_digest is invoked from within run_flag_scan (same pattern
        # as parabolic_detector — keeps the per-ticker TRIGGERED alerts
        # ordered before the digest).
        # #488 SHADOW piggyback — dead-data-guard compare (inferred RMV dead-floor vs
        # authoritative halt events). run_dead_data_guard_shadow never raises, and this
        # guard makes even an IMPORT failure non-fatal to the flag scan (shadow-only).
        try:
            from agents.market_intelligence.dead_data_guard_shadow import (
                run_dead_data_guard_shadow,
            )
            await run_dead_data_guard_shadow(et_today())
        except Exception:
            logger.exception("dead-data guard shadow piggyback failed (shadow-only)")
        n_total = sum(len(v) for v in by_stage.values())
        return int(n_total)
    except Exception as e:
        logger.error(f"Flag scan failed: {e}", exc_info=True)
        await notify_job_failure(JOB_FLAG_SCAN, str(e))
        return None


async def _source_gap_finder_job():
    """Sun 08:45 ET — weekly gap-discovery pass (#235 Wave E / #211). Asks
    where the week's unsourced real movers WERE reported; surfaces a
    source-onboarding queue to the operator. Bounded ≤8 Perplexity calls,
    audit-deduped per (ticker, alert_date). Telemetry only."""
    from agents.market_intelligence.source_gap_finder import run_source_gap_finder
    res = await run_source_gap_finder(days=7)
    logger.info(
        f"source gap finder: {res['n_cohort']} unknowns → "
        f"{res['n_found']} findings"
    )
    return res["n_found"]


async def _theme_synthesis_job():
    """6:05 PM ET — cross-ticker emerging-theme synthesis (#240 advisory feed).
    Top-down LLM pass over the coordinated-RS-slope candidates (velocity +
    turners): propose 0-3 emerging cross-sector narrative cohorts, mechanically
    validated, written to mi_theme_candidates_shadow (source='rs_slope_synthesis')
    where the operator reviews them and the judge's narrative axis reads them.
    Augment-not-automate: never writes live mi_themes."""
    # 18:05, five minutes after the brief's slot: covers a brief the scheduler skipped altogether.
    await evening_lines.send_leftovers()
    from shared.dates import et_today as _et_today
    run_day = _et_today()      # #672: the DATA day — pinned to the slot on a recovery re-run (was datetime.now(_ET).date())
    if not get_market_status(run_day).is_trading_day:
        logger.info("theme synthesis: non-trading day — skip")
        return 0
    from agents.market_intelligence.theme_synthesis import run_theme_synthesis
    res = await run_theme_synthesis(run_day)
    logger.info(
        f"theme synthesis: {res['n_candidates']} candidates → "
        f"{res['n_proposed']} proposed → {res['n_kept']} kept"
    )
    return res["n_kept"]


async def _post_nightly_audit_job():
    """Run at 5:30 PM ET. Theme/cooldown/regime invariants + metrics scan post-data-pull.

    Fires after _nightly_data_pull (5:00 PM) so themes/cooldowns/regime reflect
    tonight's run. Critical for catching zombie themes, cooldown floods,
    9M alert regressions before the next morning's briefing.
    """
    logger.info("Post-nightly audit starting...")
    try:
        from agents.market_intelligence.system_audit import run_post_nightly_audit
        # Run record on a closed day (alert noise row 6): the metric anomaly checks inside this audit
        # stand down themselves (system_audit._compute_anomaly); everything else here still runs.
        await _stood_down_closed_day("metric_anomalies")
        result = await run_post_nightly_audit()
        logger.info(f"Post-nightly audit: {result}")
    except Exception as e:
        logger.error(f"Post-nightly audit failed: {e}", exc_info=True)
        await notify_job_failure("post_nightly_audit", str(e))

    # Systematic anti-silent-failure NULL-RATE sweep (#370, operator 6/24): a normally-populated
    # column that silently goes null (the spy_vs_200ma-for-3-weeks class) → ONE grouped Telegram.
    # Own try/except so a sweep failure can't break the audit; the sweep is internally robust too.
    try:
        from agents.market_intelligence.health_checks import run_null_rate_sweep
        sweep = await run_null_rate_sweep()
        logger.info(
            f"Null-rate sweep: {sweep['tables_scanned']} tables, "
            f"{len(sweep['flags'])} flag(s), {len(sweep['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Null-rate sweep failed: {e}", exc_info=True)
        await notify_job_failure("null_rate_sweep", str(e))

    # DEAD-COLUMN sweep (#543): the COMPLEMENT to the null-rate sweep above, which by design
    # skips always-null columns ("never met the populated bar") and only looks at 5 tables.
    # A numeric column 100% NULL across its whole history is dead or unwired — binary, not a
    # rate. Announced ONCE per column ever, because it is a build defect and not a daily
    # condition — and only on the SECOND sighting (first = quiet "suspect" row), because a
    # column's writer can run minutes after this 17:30 sweep on the same evening. Found by the
    # operator on crypto_btc_dominance.slope_30d: 97 rows, all NULL, unnoticed for three
    # months because nothing read it.
    try:
        from agents.market_intelligence.health_checks import run_dead_column_sweep
        dc = await run_dead_column_sweep()
        logger.info(
            f"Dead-column sweep: {dc['tables_scanned']} tables, {len(dc['dead'])} dead "
            f"({sum(1 for d in dc['dead'] if d['new'])} new), {len(dc['suspect'])} suspect, "
            f"{len(dc['event_gated'])} event-gated, {len(dc['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Dead-column sweep failed: {e}", exc_info=True)
        await notify_job_failure("dead_column_sweep", str(e))

    # GRADING-HEALTH check (#543 DoD (c)): the share of today's catalyst-grading decisions
    # driven by a component FAILURE rather than by the data. The 08-06/08-07 extraction
    # outage ran that share 0% -> 53% -> 88% across three days while every existing monitor
    # stayed green — a dead grader is indistinguishable from a weak tape unless this ratio
    # is watched. Silent on a healthy day (every non-incident day since May has <=1 failure
    # event, measured on prod). Own try/except — a health guard that dies silently is the
    # failure it exists to prevent.
    try:
        from agents.market_intelligence.health_checks import run_grading_health_check
        gh = await run_grading_health_check()
        logger.info(
            f"Grading-health check: {gh['failure_n']} failure-driven of {gh['total']} "
            f"grading decisions" + (" — ALERT" if gh["flag"] else ""))
    except Exception as e:
        logger.error(f"Grading-health check failed: {e}", exc_info=True)
        await notify_job_failure("grading_health_check", str(e))

    # ACCOUNT-MODE GRADUATION sweep (2026-08-11): a hardcoded `account_mode`/`phase` literal
    # in a query is correct the day it ships and rots the day a strategy graduates — the
    # get_flag_universe paper-pin sat dark ~7 weeks after MAGNA53 went live 6/22. Static
    # gate [5o/7] forces every such literal to carry a reviewed `mode-ok:` annotation (the
    # inventory); THIS sweep replays that inventory at the only moments rot can happen:
    # any mi_strategies.phase change (announced once — the audit-log snapshot advancing is
    # the dedupe) and a pinned book going dormant 21+ days while another moves (announced
    # once per book ever, the dead-column pattern). Silent on a healthy day by design.
    try:
        from agents.market_intelligence.health_checks import run_account_mode_graduation_sweep
        gs = await run_account_mode_graduation_sweep()
        logger.info(
            f"Account-mode graduation sweep: {len(gs['transitions'])} phase transition(s), "
            f"{len(gs['dormant'])} dormant pinned book(s) "
            f"({sum(1 for d in gs['dormant'] if d['new'])} new), {len(gs['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Account-mode graduation sweep failed: {e}", exc_info=True)
        await notify_job_failure("account_mode_graduation_sweep", str(e))

    # Row-count DRIFT sweep (#340): a hand-pinned `expected_min_rows` rots silently — when the real
    # distribution steps down legitimately the job sits `empty_result` forever and the red light
    # stops meaning anything (#286: nightly_data_pull red EVERY market day for 2+ weeks). Flags a
    # >25% drop vs the trailing median AND pins that have gone stale. Own try/except — a health
    # guard that dies silently is the failure it exists to prevent.
    try:
        from agents.market_intelligence.health_checks import run_row_count_drift_sweep
        drift = await run_row_count_drift_sweep()
        logger.info(
            f"Row-count drift sweep: {drift['jobs_scanned']} jobs, "
            f"{len(drift['drops'])} drop(s), {len(drift['stale_floors'])} stale floor(s), "
            f"{len(drift['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Row-count drift sweep failed: {e}", exc_info=True)
        await notify_job_failure("row_count_drift_sweep", str(e))

    # DB-GROWTH check (2026-08-15 capture audit): retention was relaxed on measured storage maths
    # (mi_ep_alerts forever, mi_intraday_bars 5y, alert-day minute bars persisted) — this keeps
    # the maths measured. Nightly audit row of DB size + largest tables (the audit log IS the
    # baseline store); Telegrams ONLY when pro-rated weekly growth is ~10x the planned ~30 MB/wk
    # or total size crosses the 30 GB line — a guard that always fires is not a guard. Own
    # try/except — a health guard that dies silently is the failure it exists to prevent.
    try:
        from agents.market_intelligence.health_checks import run_db_growth_check
        dg = await run_db_growth_check()
        logger.info(
            f"DB-growth check: {dg['db_bytes']} bytes, "
            f"flag={dg['flag']['kind'] if dg['flag'] else None}, "
            f"{len(dg['errors'])} error(s)")
    except Exception as e:
        logger.error(f"DB-growth check failed: {e}", exc_info=True)
        await notify_job_failure("db_growth_check", str(e))

    # DETECTOR-LIVENESS check (#543, 2026-08-16): the 08-15 review-registry sweep found
    # detectors that produced nothing for months (mi_anticipation_lifecycle since 06-16, the
    # #270 pin rejects every candidate; mi_flag_undercut_rally, 4 rows all-time) and nothing
    # told anyone — the only watcher was a data-gated review predicate gated on the same dead
    # counter. Per-table cadence derived from each table's own write history (see
    # health_checks.py header for the full rule + why it won't cry wolf on a legitimately rare
    # detector). Own try/except — a health guard that dies silently is the failure it exists
    # to prevent.
    try:
        from agents.market_intelligence.health_checks import run_detector_liveness_check
        dl = await run_detector_liveness_check()
        logger.info(
            f"Detector-liveness check: {dl['tables_scanned']} tables, "
            f"{len(dl['flags'])} dark, {len(dl['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Detector-liveness check failed: {e}", exc_info=True)
        await notify_job_failure("detector_liveness_check", str(e))

    # CATALYST-TIER FLIP MONITOR (#533 Change 6, 2026-08-22, operator-signed): the lattice
    # flip's three revert triggers — (a) a must-not-miss member graded routine by the acting
    # side, (b) 7-day HIGH average down >50% vs the prior 30 trading days, (c) two consecutive
    # zero-alert trading days. Any hit -> Telegram naming the trigger + the numbers + the exact
    # revert SQL, plus an audit row. Stands down when the `catalyst_tier_lattice` toggle is OFF
    # (reverted = nothing to guard). Own try/except — a health guard that dies silently is the
    # failure it exists to prevent.
    try:
        from agents.market_intelligence.health_checks import run_catalyst_lattice_monitor
        lm = await run_catalyst_lattice_monitor()
        logger.info(
            f"Catalyst-lattice monitor: enabled={lm['enabled']}, "
            f"{len(lm['triggers'])} trigger(s), {len(lm['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Catalyst-lattice monitor failed: {e}", exc_info=True)
        await notify_job_failure("catalyst_lattice_monitor", str(e))

    # Job-liveness sweep (#370 increment 3): a scheduled job that RAN successfully but produced
    # NOTHING (theme synthesis truncating to 0 cohorts; theme-shadow 0 rows #173) — reads each output
    # table's real new-row count, NOT the lying self-report. Own try/except; internally robust.
    # #521 INERT-SWEEP CHECK (2026-08-03): a study that varies a parameter must produce variation.
    # `mi_orb_extension_shadow` swept six cutoffs for 91 days and every one returned an identical
    # result for every trade — a one-word bug (fill threshold read the STOP, not the LIMIT) that
    # nobody could see until the review's N>=20 threshold tripped. Operator: "disappointing to have
    # bad data for months, need to prevent this going forward." Own try/except — a health guard that
    # dies silently is the failure it exists to prevent.
    try:
        from agents.market_intelligence.health_checks import run_inert_sweep_check
        inert = await run_inert_sweep_check()
        logger.info(
            f"Inert-sweep check: {inert['lanes_scanned']} lane(s), "
            f"{len(inert['inert'])} inert, {len(inert['skipped'])} skipped, "
            f"{len(inert['errors'])} error(s)")
        # ANNOUNCE ONCE PER LANE, not nightly. The condition persists until someone recomputes the
        # stored rows, so an un-deduped alert would repeat every night about a defect already known
        # and already filed — which is how a real signal becomes wallpaper. Same idiom as the
        # new-lane detector and the 7/17 budget-alarm re-fire fix: the audit log IS the state.
        _already = set()
        try:
            from agents.market_intelligence.db import get_pool as _pool_for_dedupe
            _p = await _pool_for_dedupe()
            async with _p.acquire() as _c:
                _already = {r["t"] for r in await _c.fetch(
                    "SELECT DISTINCT split_part(summary, ':', 1) AS t FROM mi_audit_log "
                    "WHERE event_type = 'inert_sweep_detected'")}
        except Exception as e:  # loud-ok: logged, and failing OPEN here only risks a duplicate alert, never a missed one
            logger.warning(f"inert-sweep dedupe read failed (will re-announce): {e}")
        fresh = [l for l in inert["inert"] if l["table"] not in _already]
        for lane in fresh:
            await log_audit_event(
                "inert_sweep_detected", f"{lane['table']}: {lane['swept']} sweep is measuring nothing",
                json.dumps(lane))
        inert["inert"] = fresh
        if inert["inert"]:
            # NO function-local import here: `send_telegram_message` is bound at MODULE level, and a
            # local `from ... import` would make the name local to this whole function — the
            # 2026-05-20 UnboundLocalError outage class, caught by preflight [import-shadowing].
            lines = ["🔴 *SWEEP IS MEASURING NOTHING* — a study that varies a setting produced",
                     "identical results across every variant, so the setting is not reaching the code:",
                     "```"]
            for lane in inert["inert"][:3]:
                lines.append(f"{lane['table']}  ({lane['multi_variant_subjects']} subjects, 0 varied)")
            lines.append("```")
            await send_telegram_message("\n".join(lines))
    except Exception as e:  # loud-ok: logger.error + notify_job_failure — a health guard that dies silently is the failure it exists to prevent
        logger.error(f"Inert-sweep check failed: {e}", exc_info=True)
        await notify_job_failure("inert_sweep_check", str(e))

    # THEME QUALITY check (#531, operator 2026-08-04: "quality checks regularly to make sure our
    # themes are solid without me needing to check it and review manually"). Two signatures,
    # measured against 97 days of real prod mi_themes before shipping: (A) a theme retired while
    # its last-known state was healthy (the #368/F2 regression guard) and (B) a member pruned
    # while its RS was rising (the #368/F3 regression guard). Dedupe + Telegram + audit rows all
    # happen inside run_theme_quality_check (mirrors the null/job-liveness sweeps' internal
    # persistence, same idiom as run_inert_sweep_check's dedupe: mi_audit_log IS the state, no new
    # table, fails OPEN). Own try/except — a health guard that dies silently is the failure it
    # exists to prevent.
    try:
        from agents.market_intelligence.health_checks import run_theme_quality_check
        tq = await run_theme_quality_check()
        logger.info(
            f"Theme quality check: {len(tq['retired_while_healthy'])} retirement flag(s), "
            f"{len(tq['pruned_while_rising'])} prune flag(s), {len(tq['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Theme quality check failed: {e}", exc_info=True)
        await notify_job_failure("theme_quality_check", str(e))

    # ECOSYSTEM REACTIVATION detector (#534 D3(b), 2026-08-05 — design §5b of
    # docs/analysis/534_theme_universe_expansion_2026-08-05.md): a DORMANT ecosystem (no live
    # theme / all-Fading at the alert window's start) collecting >=3 distinct HIGH EP tickers
    # within 5 sessions against a quiet 15-session baseline — the deterministic $0 aggregation
    # of the wake-up that prod expressed on 08-04 as five duplicate defense births nobody
    # aggregated. Thresholds derived from a 66-session replay (health_checks.py #534 header).
    # Output: operator line + a discovery seed (source='ecosystem_reactivation', allowlist-
    # excluded from auto-promote — the birth gate owns promotion; NEVER births a theme itself).
    # Runs HERE (17:30 ET) deliberately: after the 17:00 theme engine, so tonight's board and
    # its ecosystem mappings exist when the detector reads them. Dedupe/audit/Telegram live
    # inside run_ecosystem_reactivation_check (mi_audit_log IS the state, fails OPEN). Own
    # try/except — a health guard that dies silently is the failure it exists to prevent.
    try:
        from agents.market_intelligence.health_checks import run_ecosystem_reactivation_check
        er = await run_ecosystem_reactivation_check()
        logger.info(
            f"Ecosystem reactivation check: {len(er['flags'])} firing(s), "
            f"{len(er['skipped'])} skipped, {len(er['errors'])} error(s) "
            f"over {er['sessions_used']} sessions")
    except Exception as e:
        logger.error(f"Ecosystem reactivation check failed: {e}", exc_info=True)
        await notify_job_failure("ecosystem_reactivation_check", str(e))

    # THEME-HIERARCHY health check (#506, operator 2026-07-27: parent_theme sat at 1-of-94 for
    # 11 days and NOTHING could have told anyone — no operator surface reads it. Four metrics
    # (orphan rate / lost-parent-link / catch-all size / ecosystem concentration drift), each
    # threshold DERIVED fresh every run off mi_themes' own history, never a picked constant —
    # see health_checks.py's #506 section header for the full derivation + why the "childless
    # parents" framing was tried and rejected. Runs HERE (17:30 ET), same slot and same reason as
    # the ecosystem reactivation check just above: after the 17:00 engine so tonight's board and
    # its ecosystem mappings exist. Own try/except — a health guard that dies silently is the
    # failure it exists to prevent.
    try:
        from agents.market_intelligence.health_checks import run_theme_hierarchy_health_check
        hh = await run_theme_hierarchy_health_check()
        logger.info(
            f"Theme-hierarchy health check: skipped={hh['skipped']}, "
            f"{len(hh['flags'])} flag(s), {len(hh['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Theme-hierarchy health check failed: {e}", exc_info=True)
        await notify_job_failure("theme_hierarchy_health_check", str(e))

    try:
        from agents.market_intelligence.health_checks import run_delayed_entry_population_check
        dp = await run_delayed_entry_population_check()
        logger.info(
            f"Delayed-entry population check: {dp['breach_rows']} breach row(s), "
            f"{dp['legacy_rows']} legacy row(s), {len(dp['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Delayed-entry population check failed: {e}", exc_info=True)
        await notify_job_failure("delayed_entry_population_check", str(e))

    # #655 signed theme-correctness test (2026-09-27, operator-signed bars): G1-G4 (are the right
    # stocks together) + the step-2 naming-latency read, on the live board exactly as the engine
    # defines it. READ-ONLY (never touches mi_themes/membership), no Telegram except on a load
    # failure (own try/except, same contract as every check in this job) — see
    # agents/market_intelligence/theme_correctness.py and docs/architecture/theme_engine.md.
    try:
        from agents.market_intelligence.theme_correctness import run_theme_correctness_check
        tcc = await run_theme_correctness_check()
        logger.info(f"Theme correctness check: {len(tcc['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Theme correctness check failed: {e}", exc_info=True)
        await notify_job_failure("theme_correctness_check", str(e))

    try:
        from agents.market_intelligence.health_checks import run_job_liveness_sweep
        jl = await run_job_liveness_sweep()
        logger.info(
            f"Job-liveness sweep: {jl['jobs_checked']} jobs, "
            f"{len(jl['flags'])} flag(s), {len(jl['errors'])} error(s)")
    except Exception as e:
        logger.error(f"Job-liveness sweep failed: {e}", exc_info=True)
        await notify_job_failure("job_liveness_sweep", str(e))

    # JSONB DOUBLE-ENCODING regression guard (PLAN #216, 2026-08-17): db.py's jsonb codec
    # auto-json.dumps()es every jsonb bind param; several write-path call sites ALSO
    # json.dumps()ed before binding `$N::jsonb`, so the column held a JSON STRING containing
    # JSON text instead of a real object/array — ~4,300 rows across 9 tables, measured on
    # prod 2026-08-17. `scripts/_216_jsonb_repair.py` is the one-time cleanup; this is the
    # nightly tripwire so a future write-path regression (a stray json.dumps() re-added
    # before an ::jsonb bind) can't silently come back. Baseline/dedupe/announce all live
    # inside run_jsonb_encoding_check (mi_audit_log IS the state, fails OPEN — same idiom as
    # run_db_growth_check). Own try/except — a health guard that dies silently is the
    # failure it exists to prevent.
    try:
        from agents.market_intelligence.health_checks import run_jsonb_encoding_check
        je = await run_jsonb_encoding_check()
        logger.info(
            f"JSONB encoding check: {sum(je['counts'].values())} string-typed row(s) across "
            f"{len(je['counts'])} column(s), {len(je['flags'])} flag(s), "
            f"{len(je['errors'])} error(s)")
    except Exception as e:
        logger.error(f"JSONB encoding check failed: {e}", exc_info=True)
        await notify_job_failure("jsonb_encoding_check", str(e))

    # Data-gated-review escalation (#54 RMV-miss mitigation, Prong B). A review that's been
    # READY — or whose predicate has been ERRORING (a silently-broken locked query, the exact
    # #54 class) — beyond the grace window gets a `review_escalation` audit row. No Telegram
    # (alert noise row 7, 2027-01-01): these are mine to run, surfaced at session open and on
    # /datareviews. So a failure of this block must PAGE. Deduped via mi_review_escalation_state.
    try:
        from agents.market_intelligence.data_gated_reviews import escalate_overdue_reviews
        for esc in await escalate_overdue_reviews():
            await log_audit_event(
                "review_escalation",
                f"{esc['review_id']} {esc['kind']} {esc['age_days']}d",
                detail=esc.get("title") or "",
            )
    except Exception as e:
        logger.error(f"Review escalation failed: {e}", exc_info=True)
        await notify_job_failure("review_escalation", str(e))


async def _post_drift_check_job():
    """Run at 6:02 PM ET, every day (docs rot on weekends too — this checks docs against code
    and prod state, nothing market-hours-dependent, unlike the mon-fri jobs around it).

    Nightly production twin of `python scripts/live_rules.py --drift-only` (2026-08-29):
    a runtime toggle flip in mi_safeguard_state, or a doc that stops matching the code it
    describes, used to sit unnoticed for weeks because the check only ran when someone typed
    it by hand. Reuses scripts/live_rules.py's detection functions via
    health_checks.run_drift_check — never a second copy of the rules.

    DRIFT (a doc provably contradicts code/prod) Telegrams every run while it stands, always
    naming what's NEW since the previous run — a standing unfixed count is noise, a new one is
    signal. UNVERIFIED (a dated claim nothing can check) is mi_audit_log only, surfaced by
    _aggregate_drift_findings in the Sunday weekly digest — alerting nightly on something
    nobody can act on is how an alert gets muted. THE LINE: read-only observability; never
    writes or flips a toggle.
    """
    logger.info("Drift check starting...")
    try:
        from agents.market_intelligence.health_checks import run_drift_check
        result = await run_drift_check()
        logger.info(f"Drift check: {result}")
    except Exception as e:
        logger.error(f"Drift check failed: {e}", exc_info=True)
        await notify_job_failure("drift_check", str(e))


async def _feed_anticipation_sip(*, ticker, gap_day, state, entry_tactic=None,
                               entry_price=None, stop_price=None,
                               base_run=None, rmv_5d=None) -> None:
    """Fail-open: mirror a anticipation ready/triggered row into mi_stocks_in_play so
    /watch surfaces it alongside every other detector (ADR 0004; /sip stays the
    drill-down). SHADOW → operator_only — never apollo_eligible (only that class
    auto-routes, and nothing reads this table for routing anyway: it is display-only).
    A failed write NEVER breaks the lifecycle jobs (ADR 0004 §11 fail-open-everywhere)."""
    try:
        from agents.market_intelligence import anticipation as de
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.db import upsert_stocks_in_play
        from agents.market_intelligence.stocks_in_play_sources import (
            SOURCE_ANTICIPATION_REENTRY, CLASS_OPERATOR_ONLY,
        )
        reason, signal = de.sip_payload(
            state=state, gap_day_iso=gap_day.isoformat(), entry_tactic=entry_tactic,
            entry_price=entry_price, stop_price=stop_price,
            base_run=base_run, rmv_5d=rmv_5d)
        # ~5 trading sessions ≈ 7 calendar days (ADR 0004 §3 flag-stage TTL).
        expires_at = datetime.combine(et_today() + timedelta(days=7),
                                      _dt_time(23, 59), tzinfo=_ET)
        await upsert_stocks_in_play(
            ticker=ticker, source_detector=SOURCE_ANTICIPATION_REENTRY,
            automation_class=CLASS_OPERATOR_ONLY, reason=reason,
            readiness_signal=signal, source_phase="shadow", expires_at=expires_at)
    except Exception as e:
        logger.error(f"anticipation SiP feed {ticker}/{gap_day}: {e}", exc_info=True)


async def _anticipation_readiness_job():
    """#270 Step 3 SHADOW — derive the anticipation re-entry lifecycle nightly + alert ARMED
    transitions. 17:35 ET, after the 17:00 nightly_data_pull refreshes mi_daily_closes.

    DB-sourced ground truth only (no module state — containers restart): seed gap candidates
    from mi_daily_closes, CONFIRM + derive each via the pure anticipation.evaluate_candidate over
    full bars, settle a triggered anticipation entry once its forward window completes, UPSERT,
    and Telegram the watched→armed TRANSITIONS (deduped via the prior-state map — only rows that
    crossed into armed+ this run). SHADOW: observes + alerts, never submits.
    """
    from datetime import date as _date
    from agents.market_intelligence import anticipation as de
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.briefing import send_telegram_message
    from agents.market_intelligence.db import (
        get_anticipation_gap_seeds, get_anticipation_ohlcv, get_anticipation_state_map,
        upsert_anticipation_lifecycle,
    )
    _MINUTE_TACTICS = ("first5_break", "gdl_reclaim")
    try:
        today = et_today()
        seeds = await get_anticipation_gap_seeds(today)
        state_map = await get_anticipation_state_map()
        keys = {(s["ticker"], s["gap_day"]) for s in seeds}
        keys |= {k for k, v in state_map.items()
                 if v["state"] != "expired" and not v["settled"]}

        written, transitions = 0, []
        for ticker, gap_day in sorted(keys):
            prior = state_map.get((ticker, gap_day))
            if prior and prior.get("entry_tactic") in _MINUTE_TACTICS:
                continue  # 3b/execution owns a minute-tactic entry — never clobber it
            try:
                bars = de.db_rows_to_bars(await get_anticipation_ohlcv(ticker, today))
                if len(bars) < 30:
                    continue
                row = de.evaluate_candidate(bars, gap_day.isoformat())
                if row is None:
                    continue  # replay didn't confirm the coarse seed as a WATCHED gap
                realized_r = fwd_mfe = None
                settled = False
                if row["state"] == "triggered" and row.get("_entry_idx") is not None:
                    days_since = (today - _date.fromisoformat(row["triggered_date"])).days
                    st = de.settle_row(
                        entry_tactic="anticipation", entry_price=row["entry_price"],
                        stop_price=row["stop_price"], bars=bars,
                        entry_idx=row["_entry_idx"], days_since_trigger=days_since)
                    if st:
                        realized_r, fwd_mfe, settled = st["realized_r"], st["fwd_mfe_pct"], st["settled"]
                await upsert_anticipation_lifecycle(
                    ticker, gap_day, state=row["state"], gap_day_low=row["gap_day_low"],
                    gap_day_vol=row["gap_day_vol"], sma200_at_gap=row["sma200_at_gap"],
                    armed_date=row["armed_date"], coiled_date=row["coiled_date"],
                    ready_date=row["ready_date"], triggered_date=row["triggered_date"],
                    entry_tactic=row["entry_tactic"], entry_price=row["entry_price"],
                    stop_price=row["stop_price"], reenter_count=row["reenter_count"],
                    base_run=row["base_run"], rmv_5d=row["rmv_5d"], rmv_15d=row["rmv_15d"],
                    tight_close_pct=row["tight_close_pct"], fwd_mfe_pct=fwd_mfe,
                    realized_r=realized_r, settled=settled, last_eval=today,
                    pullback_shape=row.get("pullback_shape"),
                    pullback_shapes=row.get("pullback_shapes"),
                    armed_shape=row.get("armed_shape"),
                    fresh_tightening=row.get("fresh_tightening"),
                    fresh_2bar_tr_pct=row.get("fresh_2bar_tr_pct"),
                    atr14_pct=row.get("atr14_pct"),
                    tight_close_streak=row.get("tight_close_streak"))
                written += 1
                if row["state"] in ("ready", "triggered"):
                    await _feed_anticipation_sip(
                        ticker=ticker, gap_day=gap_day, state=row["state"],
                        entry_tactic=row["entry_tactic"], entry_price=row["entry_price"],
                        stop_price=row["stop_price"], base_run=row["base_run"],
                        rmv_5d=row["rmv_5d"])
                prior_state = prior["state"] if prior else None
                if (prior_state in (None, "watched")
                        and row["state"] in ("armed", "coiled", "ready", "triggered")):
                    transitions.append((ticker, gap_day, row["state"]))
            except Exception as e:
                logger.error(f"anticipation readiness {ticker}/{gap_day}: {e}", exc_info=True)

        logger.info(f"anticipation readiness: {written} rows, {len(transitions)} armed transitions")
        if transitions:
            lines = ["⏱️ *Anticipation (SHADOW) — newly ARMED* "
                     "(gap-low undercut → watch for the reclaim):"]
            for ticker, gap_day, st in transitions[:12]:
                lines.append(f"  • {ticker} gap {gap_day.isoformat()} → {st}")
            lines.append("/anticipation for the full lifecycle board.")
            await send_telegram_message("\n".join(lines))
    except Exception as e:
        logger.error(f"anticipation readiness job failed: {e}", exc_info=True)


async def _anticipation_3b_job():
    """#270 Step 3 SHADOW — 3b FIRST5/gdl intraday-confirmation watch + fill-sim. 16:20 ET.

    INTELLIGENCE-role (a considered deviation from the plan's 'execution'): a SHADOW EOD pass
    needs only Polygon REST minute bars via collector.get_minute_bars, NOT execution's live
    stream — so it runs creds-LESS, which makes structural-shadow STRUCTURAL BY SERVICE (no
    submit path exists in intelligence at all), strictly safer than an import guard inside the
    creds-bearing service. Imports only db + collector(data) + briefing + the pure anticipation.

    (A) DETECT: for each watch-set name (armed/ready/coiled), fetch today's RTH minute bars and
        run FIRST5-break (primary) / GDL-reclaim (fallback); record a 'triggered' first5/gdl
        entry + alert. (B) FILL-SIM: for first5/gdl entries whose forward window has completed,
        harvest realized_r over the FAITHFUL day-0-minute + daily path and settle. No submit.
    """
    from agents.market_intelligence import anticipation as de
    from agents.market_intelligence.collector import et_today, get_minute_bars
    from agents.market_intelligence.briefing import send_telegram_message
    from agents.market_intelligence.db import (
        get_anticipation_watch_set, record_anticipation_3b_entry,
        get_anticipation_3b_unsettled, settle_anticipation_3b, get_anticipation_ohlcv,
    )
    try:
        today = et_today()
        today_iso = today.isoformat()

        # (A) DETECT today's intraday FIRST5/gdl breaks among the watch set
        fired = []
        for w in await get_anticipation_watch_set():
            try:
                gdl = w.get("gap_day_low")
                if gdl is None:
                    continue
                mb = de.polygon_to_rth_minutes(
                    await get_minute_bars(w["ticker"], today_iso, today_iso), today_iso)
                if len(mb) < 6:
                    continue
                det, tactic = de.detect_first5_break(mb, float(gdl)), "first5_break"
                if det is None:
                    det, tactic = de.detect_gdl_reclaim(mb, float(gdl)), "gdl_reclaim"
                if det is None:
                    continue
                entry, stop, _idx = det
                if await record_anticipation_3b_entry(
                        w["ticker"], w["gap_day"], entry_tactic=tactic,
                        entry_price=entry, stop_price=stop, triggered_date=today):
                    fired.append((w["ticker"], w["gap_day"], tactic, entry, stop))
                    await _feed_anticipation_sip(
                        ticker=w["ticker"], gap_day=w["gap_day"], state="triggered",
                        entry_tactic=tactic, entry_price=entry, stop_price=stop)
            except Exception as e:
                logger.error(f"anticipation 3b detect {w['ticker']}: {e}", exc_info=True)

        # (B) FILL-SIM: settle first5/gdl entries whose forward window has completed
        settled_n = 0
        for r in await get_anticipation_3b_unsettled():
            try:
                tdate = r["triggered_date"]
                if tdate is None or r.get("gap_day_low") is None:
                    continue
                daily = de.db_rows_to_bars(await get_anticipation_ohlcv(r["ticker"], today))
                fwd = [b for b in daily if b["date"] > tdate.isoformat()]
                if len(fwd) < de.SETTLE_FORWARD_BARS:
                    continue   # forward window not complete → re-eval a later run
                mb = de.polygon_to_rth_minutes(
                    await get_minute_bars(r["ticker"], tdate.isoformat(), tdate.isoformat()),
                    tdate.isoformat())
                det = (de.detect_first5_break(mb, float(r["gap_day_low"]))
                       if r["entry_tactic"] == "first5_break"
                       else de.detect_gdl_reclaim(mb, float(r["gap_day_low"])))
                if det is None:
                    continue
                entry, stop, bidx = det
                sim = de.simulate_first5(entry, stop, mb, bidx, fwd[:de.SETTLE_FORWARD_BARS])
                if sim is None:
                    continue
                await settle_anticipation_3b(
                    r["ticker"], r["gap_day"], realized_r=sim["realized_r"],
                    fwd_mfe_pct=sim["fwd_mfe_pct"], day0_fills=sim["fills"])
                settled_n += 1
            except Exception as e:
                logger.error(f"anticipation 3b fillsim {r['ticker']}: {e}", exc_info=True)

        logger.info(f"anticipation 3b: {len(fired)} new entries, {settled_n} settled")
        if fired:
            lines = ["🎯 *Anticipation (SHADOW) — 3b intraday entry fired* (FIRST5/gdl break, derisk fast):"]
            for tk, gd, tac, e, s in fired[:12]:
                lines.append(f"  • {tk} gap {gd.isoformat()} "
                             f"{'first5' if tac == 'first5_break' else 'gdl'} "
                             f"entry {e:.2f} stop {s:.2f}")
            lines.append("/anticipation for the board.")
            await send_telegram_message("\n".join(lines))
    except Exception as e:
        logger.error(f"anticipation 3b job failed: {e}", exc_info=True)


# ── #327 readiness-scan robustness bounds (blocker fix, operator-signed 2026-07-14) ──────────
# The 7/13 Monday run HUNG >2h inside the SCAN section and was watchdog-killed, so the INLINE
# settlement (DB-fast) never ran → 170 rows stuck past-ripe. Suspect: the #387 M&A guard's Polygon
# calls under sustained rate-limiting — _polygon_get is firm PER CALL (30s httpx timeout, ≤3
# attempts, 429 backoff 15/30/45s → worst ~3 min/call) but UNBOUNDED cumulatively across coil
# candidates. Two bounds, both fail-OPEN (SHADOW-only — a partial scan is safe: the open-dedup pins
# re-fires, upserted rows stand, tomorrow's run re-scans the full universe):
_CONS_SCAN_BUDGET_S = 900        # per-run time budget for the SCAN section ONLY (15 min);
                                 # the settlement runs AFTER, unconditionally
_CONS_MNA_CHECKS_CAP = 40        # max Polygon-backed M&A checks per run (defense in depth under
                                 # the budget; overflow candidates pass UNchecked + one audit row)
_CONS_STALE_BAR_SESSIONS = 3     # #701(c): a key whose latest daily bar is more than this many NYSE
                                 # sessions before the scan date is not evaluated (a name with no
                                 # price for 3+ sessions cannot be a coil today). QRVO, a merger
                                 # target, has had no bar since 2026-10-02 yet its frozen series still
                                 # read as a coil: it spent one of the 40 checks every night 10-05..10-16


def _stale_bar_cutoff(today, sessions: int | None = None):
    """The OLDEST latest-bar date a coil key may carry and still be evaluated (default
    _CONS_STALE_BAR_SESSIONS = 3): a latest bar dated BEFORE it has more than `sessions` NYSE
    sessions between it and `today` (sessions in (bar, today]). Counted on the real NYSE calendar
    (get_market_status: weekends + holidays), never weekday arithmetic, so a holiday inside the span
    is not counted as a session. Scan Fri 10-16, sessions=3 → cutoff Tue 10-13: a 10-13 bar is kept
    (10-14, 10-15, 10-16 follow it), a 10-12 bar is skipped (4). A non-session `today` (weekend run)
    counts from the latest session before it, so the same rule holds. Computed ONCE per run — a
    per-key walk would be hundreds of calendar probes (each logs an INFO line)."""
    n = _CONS_STALE_BAR_SESSIONS if sessions is None else sessions
    d, seen = today + timedelta(days=1), 0
    for _ in range((n + 1) * 7 + 10):    # bounded: >= 1 session per 5 calendar days even around holidays
        d -= timedelta(days=1)
        # the explicit weekday test keeps weekends out even if the calendar library fails open
        if d.weekday() < 5 and get_market_status(d).is_trading_day:
            seen += 1                    # `today` itself counts when it is a session
            if seen > n:
                break
    return d

# #394 — the /anticipation board's own order, so the scan screens the TOP of the board first and
# the cap's unchecked tail is its bottom. The renderer shows the coiled section, then post_runup;
# within each, db.get_consolidation_board's ORDER BY (tight_close_streak DESC NULLS LAST,
# today_pct ASC NULLS LAST). An aged row is never shown → last. Python's sort is stable, so ties
# keep the key order.
_COIL_BOARD_SECTION = {"coiled": 0, "post_runup": 1}


def _coil_board_rank(cons: dict) -> tuple:
    streak = cons.get("tight_close_streak")
    pct = cons.get("today_pct")
    return (_COIL_BOARD_SECTION.get(cons.get("state"), 2),
            streak is None, -(streak or 0),
            pct is None, pct if pct is not None else 0.0)


async def _consolidation_readiness_job():
    """FAMILY A — "consolidation plays post a runup" (ADR 0013, signed §2) SHADOW RECORDER +
    the #327 forward-shadow settlement, ONE job → ONE daily digest (operator 6/18). 17:35 ET
    mon-fri, after the 17:00 nightly_data_pull refreshes mi_daily_closes. SHADOW: records +
    settles telemetry, never submits.

    STRUCTURE (#327 blocker fix, operator-signed 2026-07-14): the SCAN section
    (_consolidation_readiness_scan — universe → coil-finder → M&A guard → entry-watch → upsert)
    runs under asyncio.wait_for(_CONS_SCAN_BUDGET_S) and FAILS OPEN on timeout (log + a
    consolidation_readiness_scan_timeout audit event, partial results kept); the SETTLEMENT
    (_run_entry_shadow_settlement) then runs UNCONDITIONALLY — on 7/13 a >2h scan hang starved it
    and 170 ripe rows sat unsettled until the watchdog kill. The settlement is idempotent
    (abstains on short bars, retries next run), so settling after a partial scan is safe."""
    from agents.market_intelligence import anticipation as de
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.briefing import send_telegram_message
    from agents.market_intelligence.audit_events import CONSOLIDATION_READINESS_SCAN_TIMEOUT
    from agents.market_intelligence.db import get_open_shadow_tickers
    try:
        today = et_today()
        # Accumulators are passed INTO the scan so a budget timeout keeps the PARTIAL results —
        # rows already upserted / entry-shadows already fired before the cancel still reach the
        # digest instead of vanishing with the cancelled coroutine.
        stats = {"universe": 0, "written": 0}
        transitions, entries_fired = [], []
        scan_timed_out = False
        try:
            await asyncio.wait_for(
                _consolidation_readiness_scan(today, stats, transitions, entries_fired),
                timeout=_CONS_SCAN_BUDGET_S)
        except asyncio.TimeoutError:
            # FAIL-OPEN (#327 blocker fix): a hung/slow scan must never take the settlement down
            # with it. SHADOW-only, so a partial scan loses nothing durable — the open-dedup pins
            # re-fires and tomorrow's run re-scans the full universe.
            scan_timed_out = True
            logger.error(
                f"consolidation readiness SCAN timed out after {_CONS_SCAN_BUDGET_S}s — fail-open: "
                f"partial scan kept ({stats['written']} rows written, {len(entries_fired)} entry "
                f"fires, {len(transitions)} transitions); settlement proceeds")
            try:
                await log_audit_event(
                    CONSOLIDATION_READINESS_SCAN_TIMEOUT,
                    f"scan exceeded its {_CONS_SCAN_BUDGET_S}s budget — kept partial results "
                    f"({stats['written']} rows, {len(entries_fired)} fires); settlement still ran",
                    detail=str({"budget_s": _CONS_SCAN_BUDGET_S, **stats})[:500],
                )
            except Exception as _ae:   # the audit write must not block the settlement either
                logger.error(f"scan-timeout audit write failed: {_ae}")

        # ── #327 forward-shadow SETTLEMENT — ALWAYS runs, scan outcome irrespective (the 7/13
        #    lesson: 170 rows stuck past-ripe because the scan hung first). Folded in so the WHOLE
        #    Family-A lifecycle is ONE job → ONE daily digest (operator 6/18 — consolidate, don't
        #    add surfaces; no cross-job ordering). ──
        just_settled = await _run_entry_shadow_settlement(today)
        # #356 Phase 3 — HTF breakout-shadow settlement folded into the SAME daily Family-A job (NOT a
        # new surface). Never submits; the settled count is surfaced in the digest below so the operator
        # SEES it firing (advisor: don't infer a live shadow from silence).
        try:
            htf_settled = await _htf_breakout_settle_job(today)
        except Exception as _he:   # loud-ok: shadow settlement, must not break the Family-A digest job
            logger.warning(f"htf_breakout_settle folded-call failed (non-critical): {_he}")
            htf_settled = []

        logger.info(f"consolidation readiness: {stats['universe']} universe, {stats['written']} rows, "
                    f"{len(transitions)} newly coiled, {len(entries_fired)} entries fired, "
                    f"{len(just_settled)} settled"
                    + (" [SCAN TIMED OUT — partial]" if scan_timed_out else ""))

        # Fires AND settles outside breakout v1's signed universe (his 10-29 ruling: stocks + single-asset funds;
        # leveraged / inverse / basket funds and general ETFs out) stay RECORDED — the #327 A/B writes
        # both cohorts — but never reach his push (operator 11-17, FNGD: "Fngd is a levered etf").
        # Unknown type passes, as everywhere else.
        _ok = await de.listable_tickers({x[0] for x in entries_fired} | {t for t, _ in just_settled})

        def _listable(tk):
            return tk in _ok

        just_settled = [x for x in just_settled if _listable(x[0])]   # display only; settlement already ran
        digest = []
        if scan_timed_out:
            digest.append(f"⚠️ Readiness SCAN hit its {_CONS_SCAN_BUDGET_S // 60}-min budget — "
                          f"partial board today ({stats['written']} evaluated); settlement ran in full.")
            digest.append("")
        if just_settled:
            cap = sum(1 for _, s in just_settled if s["outcome"] == "capture")
            digest.append(f"📐 *Settled today* ({len(just_settled)} · {cap} capture)")
            for ticker, s in just_settled[:12]:
                digest.append(de.format_entry_settled_row(ticker, s["outcome"], s["realized_r"]))
            digest.append("")
        if htf_settled:
            hcap = sum(1 for _, s in htf_settled if s["outcome"] == "capture")
            digest.append(f"🚩 *HTF breakouts settled* ({len(htf_settled)} · {hcap} capture) — SHADOW (#356)")
            digest.append("")
        # Both Family-A entry modes surface, SEPARATELY tagged (#327 shadow-fix §3 — never blended):
        ant_fired = [x for x in entries_fired if x[2] == "anticipate" and _listable(x[0])]
        conf_fired = [x for x in entries_fired if x[2] == "confirm" and _listable(x[0])]
        if ant_fired:
            digest.append(f"🎯 *Anticipate entry fired today* ({len(ant_fired)}) — in-coil (N≥{de.ENTRY_TIGHT_N} tight days at apex)")
            for ticker, origin, _m, sig in ant_fired[:12]:
                digest.append(de.format_entry_fired_row(ticker, sig["entry_price"],
                                                        sig["stop_price"], origin))
            digest.append("")
        if conf_fired:
            digest.append(f"✅ *Confirm entry fired today* ({len(conf_fired)}) — base-high breakout + volume (control arm, SHADOW)")
            for ticker, origin, _m, sig in conf_fired[:12]:
                digest.append(de.format_entry_fired_row(ticker, sig["entry_price"],
                                                        sig["stop_price"], origin))
            digest.append("")
        # a name with ANY open entry-shadow (today's OR a prior day's) has graduated past "newly
        # coiled" — show it once. Use the UNCAPPED open set so a prior-day fire still suppresses it
        # (else the lifecycle runs backward in the feed; altitude review 6/18).
        graduated = await get_open_shadow_tickers()
        newly_coiled = [x for x in transitions if x[0] not in graduated]
        # #479 (2026-07-17): the newly-coiled roster is a lifecycle telemetry
        # tail (a name entering "coiling" isn't actionable) — record the count
        # but keep the full roster on /anticipation, off the push.
        coiled_count = len(newly_coiled)
        # #479: push this SHADOW board only on a NOTABLE night — an entry fired
        # (ant/conf), a shadow SETTLED (the graduation-relevant events the
        # operator watches), or a scan-timeout WARNING (actionable — something
        # went wrong). Coiling-only nights → /anticipation on demand, no push
        # (a shadow board isn't a terminal/actionable event — house rule).
        notable = bool(scan_timed_out or just_settled or htf_settled
                       or ant_fired or conf_fired)
        if notable:
            if coiled_count:
                digest.append(f"🪙 +{coiled_count} newly coiling (`/anticipation`)")
            head = ["🪙 *Anticipation plays* (Family A · SHADOW) — today", ""]
            digest.append("/anticipation for the full board.")
            await send_telegram_message("\n".join(head + digest))
        elif coiled_count:
            logger.info(f"anticipation: coiling-only night ({coiled_count} newly "
                        f"coiled, no fires/settles) — Telegram suppressed (#479)")
    except Exception as e:
        logger.error(f"consolidation readiness job failed: {e}", exc_info=True)


async def _entry_shadow_fire_kwargs(ticker, sig, bars, *, mode, non_stock, regime_label, today):
    """Build insert_consolidation_entry_shadow kwargs for ONE #327 entry-shadow fire (anticipate
    OR confirm), applying the operator-signed 2026-07-14 shadow-fix pack. RECORDS readings + flags
    only — NEVER filters the write (A/B doctrine: both would-pass and would-fail cohorts accrue).

      §1 quality flag: stocks-only (mi_security_types complement; unknown type = pass, the
         codebase convention) + above-50SMA + RS≥65 + dollar-ADV≥$5M, via the pure
         anticipation.quality_readings / would_pass_quality_flag; raw components recorded so any
         floor can be re-cut offline (the diagnostic's ETF magnitude was unverified — flag only).
      §2 stop geometry (anticipate): structural_low becomes the HEADLINE stop
         (stop_kind/stop_price — what settlement settles); the validated fire-bar low keeps
         accruing in coiled_low so the legacy bet stays re-derivable. sub1pct_reject flags a
         sub-1% coiled_low risk (min observed 0.06% — noise stops that poison R math). Confirm
         fires keep base_low (its structural stop already) and flag on that same geometry.
      §4 regime_at_entry: the mi_market_regime label as-of the run (fetched once by the scan).

    The single RS lookup is this helper's only I/O; everything else is pure reads on `bars`."""
    from agents.market_intelligence import anticipation as de
    from agents.market_intelligence.db import get_rs_for_tickers
    q = de.quality_readings(bars, len(bars) - 1)
    rs_row = (await get_rs_for_tickers(today, [ticker])).get(ticker) or {}
    rs = rs_row.get("rs_composite")
    is_cs = ticker not in non_stock
    entry = sig["entry_price"]
    if mode == "anticipate":
        stop_kind, stop_price = "structural_low", sig["structural_low"]
        coiled_low = sig["stop_price"]           # the fire-bar low — recorded for continuity
    else:                                        # confirm: stop = base_low (already structural)
        stop_kind, stop_price = sig["stop_kind"], sig["stop_price"]
        coiled_low = None
    tightest_pct = de.stop_pct_of_entry(entry, coiled_low if coiled_low is not None else stop_price)
    return dict(
        entry_date=sig["entry_date"], entry_price=entry,
        stop_kind=stop_kind, stop_price=stop_price, structural_low=sig["structural_low"],
        signal_n=sig["signal_n"], rmv_5d=sig["rmv_5d"], rmv_15d=sig.get("rmv_15d"),
        range_pct=sig["range_pct"], vol_ratio=sig["vol_ratio"],
        vol_sma_3=sig.get("vol_sma_3"), vol_sma_15=sig.get("vol_sma_15"),
        vol_dryup_ratio=sig.get("vol_dryup_ratio"), target_r=sig["target_r"], entry_mode=mode,
        coiled_low=coiled_low,
        stop_pct=de.stop_pct_of_entry(entry, stop_price),
        sub1pct_reject=(tightest_pct is not None and tightest_pct < de.STOP_FLOOR_MIN_PCT),
        would_pass_quality=de.would_pass_quality_flag(
            is_common_stock=is_cs, above_50sma=q["above_50sma"],
            rs_composite=rs, adv20_dollar=q["adv20_dollar"]),
        is_common_stock=is_cs, above_50sma=q["above_50sma"],
        rs_at_entry=rs, adv20_dollar=q["adv20_dollar"], regime_at_entry=regime_label,
    )


async def _consolidation_readiness_scan(today, stats, transitions, entries_fired):
    """The SCAN section of _consolidation_readiness_job, split out so the caller can bound it with
    asyncio.wait_for(_CONS_SCAN_BUDGET_S) — a hung/slow scan (the 7/13 >2h M&A-guard hang) fails
    open instead of starving the inline settlement. MUTATES the caller's accumulators
    (stats / transitions / entries_fired) so a mid-scan cancel keeps the partial results.
    SHADOW: records the shortlist + tightness telemetry + entry-shadow fires, never submits.

    DB-sourced ground truth only (no module state — containers restart): the universe PROPOSER
    (get_anticipation_universe) pre-filters to the signed §2 set; select_consolidation_keys UNIONS
    it with the existing non-aged rows (CARRY-FORWARD — keeps a base's ORIGINAL key when its
    rolling-window anchor would otherwise drift to a lesser peak); the pure
    anticipation.evaluate_coil_consolidation re-confirms the runup per key (the authoritative gate — the
    COO canary) + records the coil/tightness telemetry; UPSERT keyed on (ticker, anchor_date);
    Telegram (via the caller's digest) the newly-COILED transitions (deduped via the prior-state map).

    UN-PAUSED 2026-06-17 (carry-forward verified by tests/test_anticipation_consolidation.py — the
    7 real 6/15→6/16 drift names carry their original anchor). Registered at 17:35 ET mon-fri.

    #327 FORWARD SHADOW (operator "wire it", 6/18): per key, after the coil evaluation, fire the
    validated entry signal (anticipation.entry_signal_at — N≥ENTRY_TIGHT_N tight days at the
    coil apex) AS OF the latest bar and record one shadow row per OPEN coil
    (insert_consolidation_entry_shadow; open-dedup pins the first fire). SHADOW — no execution.

    #327 shadow-fix pack (operator-signed 2026-07-14 —
    docs/analysis/327_shadow_fix_proposal_2026-07-14.md): every fire is enriched via
    _entry_shadow_fire_kwargs (§1 quality flag RECORDED never gated · §2 structural_low headline
    stop + sub-1% flag · §4 regime_at_entry), and the CONFIRM control arm is RE-WIRED (§3 —
    REVERSES the operator's 6/29 anticipate-only un-wire, per the signed proposal; obsoletes the
    #404 removal task): confirm_signal_at (enter ON the confirmed base_high breakout + volume,
    stop = base_low) records a SEPARATELY-TAGGED entry_mode='confirm' row on the same coil — the
    3-col open-dedup lets both modes coexist; both settle through the same settlement step. The
    diagnostic's key head-to-head: 85% of anticipated coils never broke out; Confirm is
    structurally shielded from paying for false coils — measured forward as the control.

    #387/#410 buyout/M&A GUARDS (operator-filed 2026-06-30, NUVL FP — gapped ~37% to the deal
    price and flatlined; the coil-finder read the post-deal PIN as a tight coil, buy 123.50/stop
    123.43 = 0.06% the giveaway): #410 is a pure price-SHAPE check baked into
    anticipation.evaluate_coil_consolidation (coil_pin_reject_reason — reuses flag_detector's
    proven deal-pin primitive); a reject is re-derived + audited here
    (anticipation_coil_buyout_pin_rejected) since the pure function can't do I/O. #387 re-applies
    the SAME news-backed single-source filter (ma_filter.is_likely_ma) the EP/flag/9M paths use,
    on the surviving coil candidates only (cost control) — a hit excludes + audits (since #394,
    2026-10-03: takes EVERY board row of the ticker off the coil board and writes
    `mna_filter_fired` `(anticipation)` with the deal answer + the day-window reading; an
    unreadable own-day bar keeps the name ON the board + an `anticipation_mna_price_unread`
    row; and the scan now runs in two phases — evaluate every key, then screen + write in the
    board's own order, so the cap's unchecked tail is the bottom of the board; a name a past
    screen marked is then held off by its own-day price — day range <= 2.0% or unreadable stays
    off, > 2.0% releases — even once its deal headline leaves the 21-day news lookback), now CAPPED at
    _CONS_MNA_CHECKS_CAP Polygon-backed checks per run
    (#327 blocker fix — the unbounded cumulative Polygon time was the prime hang suspect; overflow
    candidates pass UNchecked, fail-open + anticipation_mna_check_capped audit). Neither guard
    touches the #327 gates themselves (runup / hold / tightness) — additive exclusions only, per
    THE LINE (SHADOW-only, zero execution authority).

    #701(c) STALE-BAR HYGIENE (2026-10-16): PHASE 1 skips a key whose latest daily bar is more than
    _CONS_STALE_BAR_SESSIONS NYSE sessions old (QRVO — no bar since 10-02, yet a coil candidate and
    a spent M&A check every night). Counted in stats['stale_bars'] + ONE
    anticipation_stale_bars_skipped audit row per run; no coil-finder threshold moves."""
    from datetime import date, timedelta
    from agents.market_intelligence import anticipation as de
    from agents.market_intelligence.ma_filter import (
        is_likely_ma, day_window_pin, should_log_mna_filter_fired,
    )
    from agents.market_intelligence.audit_events import (
        ANTICIPATION_COIL_BUYOUT_PIN_REJECTED, ANTICIPATION_MNA_CHECK_CAPPED,
        ANTICIPATION_MNA_PRICE_UNREAD, ANTICIPATION_MNA_PIN_HELD, ANTICIPATION_MNA_PIN_RELEASED,
        ANTICIPATION_STALE_BARS_SKIPPED, MNA_FILTER_FIRED,
    )
    from agents.market_intelligence.db import (
        get_anticipation_universe, get_anticipation_ohlcv, get_consolidation_state_map,
        upsert_consolidation, insert_consolidation_entry_shadow, get_recent_9m_tickers,
        get_non_common_stock_tickers, get_latest_regime, mark_consolidation_mna_screened,
        clear_consolidation_mna_screened,
    )
    universe = await get_anticipation_universe(today)
    stats["universe"] = len(universe)
    state_map = await get_consolidation_state_map()
    nine_m = await get_recent_9m_tickers(today - timedelta(days=90))  # #327 origin tag
    # #327 shadow-fix per-run context (fetched ONCE): the regime label stamped on every fire (§4)
    # + the non-CS/ADRC set for the quality flag's stocks-only component (§1; a ticker absent
    # from mi_security_types passes — the codebase's unknown-type convention).
    regime_row = await get_latest_regime()
    regime_label = (regime_row or {}).get("regime")
    non_stock = await get_non_common_stock_tickers()

    # CARRY-FORWARD: union the fresh §2 proposer with existing non-aged rows so a base whose
    # rolling-window anchor drifts (peak aging out) keeps its ORIGINAL key (no duplicate rows).
    existing = {}
    for (tk, anc), v in state_map.items():
        if v["state"] != "aged":
            existing.setdefault(tk, []).append(
                {"anchor_date": anc, "runup_high": v["runup_high"], "dvol_med": v["dvol_med"]})
    keys = de.select_consolidation_keys(universe, existing)

    mna_checks, mna_cap_logged = 0, False
    # #394 M&A screen state, per run: ONE check per ticker (a ticker can carry two board rows —
    # NUVL did — and the news + own-day bar are per ticker), one off-board mark, one unread row.
    screened: dict = {}
    off_board: set = set()
    unread_logged: set = set()
    # #394 THE PRICE HOLDS A SCREENED NAME: tickers a past screen took off the board (any row still
    # carrying the mark) → the date it was first marked. Their own-day price decides each night.
    marked: dict = {}
    for (tk, _anc), v in state_map.items():
        on = v.get("mna_screened_on")
        if on is not None and v["state"] != "aged":
            marked[tk] = min(marked.get(tk, on), on)
    held: dict = {}                 # ticker -> True (kept off) / False (released), once per run
    # PHASE 1 (#394) — evaluate every key first: DB reads + the pure coil-finder, no Polygon, so
    # it is fast and holds no hang risk. The M&A screen + writes run in PHASE 2 below, in the
    # BOARD's own order.
    candidates: list = []
    # #701(c) STALE-BAR HYGIENE: a key whose latest daily bar is more than _CONS_STALE_BAR_SESSIONS
    # NYSE sessions old is not evaluated — a frozen series can still read as a coil (QRVO: no bar
    # since 10-02, a coil candidate + one of the 40 M&A checks every night). NOT a coil-finder
    # change: no threshold moves; the skipped name is simply not rewritten tonight, so it leaves
    # the board (db.get_consolidation_board shows only the rows the latest scan rewrote).
    stale_cutoff = _stale_bar_cutoff(today)
    stale: dict = {}                # ticker -> its latest bar date (a two-row ticker is named once)
    for k in keys:
        ticker, anchor_date = k["ticker"], k["anchor_date"]
        try:
            bars = de.db_rows_to_bars(await get_anticipation_ohlcv(ticker, today))
            if len(bars) < 60:
                continue
            last_bar = date.fromisoformat(str(bars[-1]["date"]))
            if last_bar < stale_cutoff:
                stale.setdefault(ticker, last_bar)
                continue
            # #327 LIVE base detection: the COIL-FINDER (runup leg → hold-≤50% → tight) REPLACES
            # the old peak-anchored evaluate_consolidation (which swallowed the post-runup
            # pullback — CRWD read a 24% "base"). It finds the TRUE coil + its peak; the
            # carry-forward key's anchor_date is just the candidate SEED now. A name with no held
            # coil (runup gate / hold-≤50% gate) is simply not a candidate — skip, same as today.
            cons, pin_reason = de.evaluate_coil_consolidation(bars)
            if cons is None:
                # #410 buyout/deal-pin shape guard (NUVL 6/30 FP): evaluate_coil_consolidation
                # now RETURNS the reject reason directly (simplify GROUP 2, 2026-07-03) instead
                # of bare None — no re-derivation (no second find_coil_setup / hold-check /
                # coil_pin_reject_reason call). pin_reason is only set for the #410 pin guard
                # ('stop_floor' | 'gap_to_flat'); a plain non-candidate (no runup→coil, or hold
                # exceeded) leaves it None and is silently skipped, same as before.
                if pin_reason:
                    await log_audit_event(
                        ANTICIPATION_COIL_BUYOUT_PIN_REJECTED,
                        f"{ticker} coil rejected — {pin_reason}",
                        detail=str({"ticker": ticker, "reason": pin_reason})[:500],
                    )
                continue
            candidates.append((k, bars, cons))
        except Exception as e:
            logger.error(f"consolidation readiness {ticker}/{anchor_date}: {e}", exc_info=True)

    stats["stale_bars"] = len(stale)
    if stale:
        # ONE audit row per run (never Telegram): the tickers + each one's last bar date. The summary
        # is cut at 500 chars by the audit writer, so it names the first 12; the detail holds all.
        ordered = sorted(stale.items())
        named = ", ".join(f"{t} (last bar {d.isoformat()})" for t, d in ordered[:12])
        more = f", +{len(ordered) - 12} more" if len(ordered) > 12 else ""
        await log_audit_event(
            ANTICIPATION_STALE_BARS_SKIPPED,
            f"{len(ordered)} coil key name(s) skipped — latest daily bar older than "
            f"{_CONS_STALE_BAR_SESSIONS} sessions (before {stale_cutoff.isoformat()}): {named}{more}",
            detail=json.dumps({"scan_date": today.isoformat(), "cutoff": stale_cutoff.isoformat(),
                               "sessions": _CONS_STALE_BAR_SESSIONS,
                               "stale": {t: d.isoformat() for t, d in ordered}}),
        )

    # PHASE 2 (#394) — screen + entry + write, walking the candidates in the order the board
    # SHOWS them (_coil_board_rank). The per-run check cap (_CONS_MNA_CHECKS_CAP) tripped on every
    # run in the 07-14..08-24 audit capture, and the keys come in DB order, so the unchecked tail
    # was arbitrary — a pinned buyout could reach the TOP of the board unchecked. Walking in board
    # order makes the unchecked tail the BOTTOM. Writes still land one candidate at a time, so a
    # budget timeout mid-phase keeps the partial results (the top of the board, fresh).
    candidates.sort(key=lambda c: _coil_board_rank(c[2]))

    async def _write_board_row(ticker, anchor_date, cons, dvol_med):
        await upsert_consolidation(
            ticker, anchor_date, state=cons["state"], runup_ratio=cons["runup_ratio"],
            runup_high=cons["runup_high"], coil_days=cons["coil_days"],
            last_close=cons["last_close"], today_pct=cons["today_pct"],
            rmv_5d=cons["rmv_5d"], rmv_15d=cons["rmv_15d"],
            pullback_shape=cons["pullback_shape"], pullback_shapes=cons["pullback_shapes"],
            fresh_tightening=cons["fresh_tightening"],
            fresh_2bar_tr_pct=cons["fresh_2bar_tr_pct"], atr14_pct=cons["atr14_pct"],
            tight_close_streak=cons["tight_close_streak"], dvol_med=dvol_med,
            last_eval=today,
            # #394 Phase 1: recorded for the board line only (.get — display telemetry; it
            # gates nothing, sorts nothing, and never reaches the entry signals).
            orderliness=cons.get("orderliness"))

    for k, bars, cons in candidates:
        ticker, anchor_date, dvol_med = k["ticker"], k["anchor_date"], k["dvol_med"]
        try:
            # #387 M&A exclusion (operator-filed 6/30 post-NUVL FP): a coil-shaped candidate whose
            # "tight days at the apex" turn out to be the post-acquisition PIN. Re-applies the SAME
            # single-source filter (ma_filter.is_likely_ma) the EP/flag/9M paths use, gated on the
            # coil candidate subset only (cost control). CAPPED per run (#327 blocker fix): past
            # _CONS_MNA_CHECKS_CAP the remaining candidates pass UNCHECKED (fail-open — dropping
            # real candidates to an infra cap would bias the shadow; a rare deal-pin fire is
            # shadow-only noise and the #410 shape guard above still runs). One audit row marks
            # the capped run so a systematic cap-hit is visible, not silent.
            #
            # #394 THE COIL-BOARD M&A SCREEN (operator 2026-10-03, "Add it now" — the board's top
            # 5 was mostly stocks pinned by buyouts: CRNX, NUVL, DV, FBRX, MKTX; a cash-pinned
            # stock reads as a perfect coil, tight range + dry volume, but cannot break out). The
            # SAME decision the flag scan uses — is_likely_ma with the DAY WINDOW (the news
            # nominates: this stock is the target of a deal, signed or proposed, or a signed
            # shell; the price decides: own-day range <= 2.0% = pinned). This call already gated
            # the write + the Confirm entry (#387); #394 extends it to the BOARD: a screened name's
            # EVERY board row is taken off (mark_consolidation_mna_screened) — before, `continue`
            # only skipped today's write and its earlier rows kept ranking — and the fired row
            # follows #692's convention. A marked name is then held by its own-day price (the
            # hold check below); the price releasing it is the ONLY thing that clears the mark.
            # Unreadable own-day bar, not yet held → ON the board + recorded (below).
            if ticker in screened:
                is_mna, mna_meta = screened[ticker]
            elif mna_checks < _CONS_MNA_CHECKS_CAP:
                mna_checks += 1

                async def _day_reader(_bars=bars):
                    return day_window_pin(_bars, today)
                is_mna, mna_meta = await is_likely_ma(
                    ticker, check_polygon=True, on_or_before=today, polygon_lookback_days=21,
                    pin_reader=_day_reader,
                )
                screened[ticker] = (is_mna, mna_meta)
            else:
                is_mna, mna_meta = False, None
                if not mna_cap_logged:                       # log the cap ONCE per run
                    mna_cap_logged = True
                    await log_audit_event(
                        ANTICIPATION_MNA_CHECK_CAPPED,
                        f"M&A checks capped at {_CONS_MNA_CHECKS_CAP} this run — remaining coil "
                        f"candidates pass unchecked (fail-open, shadow-only)",
                    )
            meta = mna_meta or {}
            # The news nominated it but the scan date's own bar could not be read (no own-day bar
            # — a holiday run, a missing pull — or a bad bar). The coil-board spec (2026-10-03):
            # keep today's behaviour and record it — for a name NOT already held off, that is ON
            # the board. This is the one place the board departs from is_likely_ma's verdict,
            # which blocks on the news alone when the price is unread (the flag scan keeps that).
            unread_nominated = bool(is_mna and meta.get("why") == "news_blocked_price_unread")
            if is_mna and not unread_nominated:
                if ticker not in off_board:
                    off_board.add(ticker)
                    off_n = await mark_consolidation_mna_screened(ticker, today)
                    if off_n == 0:
                        # A FIRST-SEEN pinned coil has no row for the mark to sit on, so once its
                        # headline aged out of the 21-day news lookback it came back with its full
                        # streak. Write the row, then mark it: the board hides it and the price
                        # hold below decides it from the next run.
                        await _write_board_row(ticker, date.fromisoformat(cons["anchor_date"]),
                                               cons, dvol_med)
                        off_n = await mark_consolidation_mna_screened(ticker, today)
                    if await should_log_mna_filter_fired(ticker, "anticipation"):
                        pin = meta.get("pin") or {}
                        answer = (f"{meta.get('role')}/{meta.get('status')}/"
                                  f"{meta.get('consideration')}" if meta.get("role")
                                  else "no deal answer")
                        reading = (f"{pin.get('window')} range {pin.get('range_pct')}% <= "
                                   f"{pin.get('threshold_pct')}% pinned" if pin.get("readable")
                                   else f"news alone ({meta.get('why') or 'no price check'})")
                        await log_audit_event(
                            MNA_FILTER_FIRED,
                            f"{ticker} via {meta.get('source', 'unknown')} (anticipation) — "
                            f"{answer}, {reading}; off the coil board ({off_n} row(s))",
                            detail=json.dumps({"ticker": ticker, "detector": "anticipation",
                                               "scan_date": today.isoformat(),
                                               "anchor_date": cons["anchor_date"],
                                               "off_board_rows": off_n, **meta}, default=str),
                        )
                continue

            # #394 THE PRICE HOLDS A SCREENED NAME (his word 2026-10-03). The news only nominates
            # inside the 21-day headline lookback, so a buyout target screened off the board
            # passes the news check once its deal headline ages out — and came straight back
            # with its full tight-day streak. A ticker a past screen marked is now decided by its
            # OWN-DAY price, the same day-window reading (day_window_pin, DAY_WINDOW_PIN_MAX_PCT
            # — no new threshold): pinned → stays off; moves past the ceiling → released (every
            # row's mark cleared, so one tight day later cannot re-hold it off an old row's mark);
            # unreadable → stays off (an unreadable price changes nothing — a holiday run must
            # not release every held buyout). No Polygon call, so the per-run cap never skips it.
            if ticker in marked:
                if ticker not in held:
                    reading = day_window_pin(bars, today)
                    keep_off = not (reading.readable and not reading.pinned)
                    held[ticker] = keep_off
                    shown = (f"day range {reading.range_pct}% "
                             f"{'<=' if reading.pinned else '>'} {reading.threshold_pct}%"
                             if reading.readable else f"own-day bar unreadable ({reading.why})")
                    hold_detail = json.dumps(
                        {"ticker": ticker, "detector": "anticipation",
                         "scan_date": today.isoformat(), "screened_on": marked[ticker],
                         "anchor_date": cons["anchor_date"], "pin": reading.as_dict(),
                         "news": {k: meta.get(k) for k in ("source", "role", "status",
                                                           "consideration", "why")}},
                        default=str)
                    if keep_off:
                        await log_audit_event(
                            ANTICIPATION_MNA_PIN_HELD,
                            f"{ticker}: kept off the coil board — screened as a pinned buyout on "
                            f"{marked[ticker]}; {shown}",
                            detail=hold_detail)
                    else:
                        cleared = await clear_consolidation_mna_screened(ticker)
                        await log_audit_event(
                            ANTICIPATION_MNA_PIN_RELEASED,
                            f"{ticker}: back on the coil board — screened on {marked[ticker]}, the "
                            f"price moved: {shown} ({cleared} row mark(s) cleared)",
                            detail=hold_detail)
                if held[ticker]:
                    continue
            elif unread_nominated and ticker not in unread_logged:
                unread_logged.add(ticker)
                await log_audit_event(
                    ANTICIPATION_MNA_PRICE_UNREAD,
                    f"{ticker}: deal-nominated ({meta.get('role')}/{meta.get('status')}/"
                    f"{meta.get('consideration')} via {meta.get('source', 'unknown')}) but "
                    f"the own-day bar is unreadable ({(meta.get('pin') or {}).get('why')}) "
                    f"— kept ON the coil board",
                    detail=json.dumps({"ticker": ticker, "detector": "anticipation",
                                       "scan_date": today.isoformat(),
                                       "anchor_date": cons["anchor_date"], **meta},
                                      default=str),
                )

            anchor_date = date.fromisoformat(cons["anchor_date"])   # the coil peak = the anchor now

            # #327 FORWARD SHADOW: fire the entry signal AS OF the latest bar. SHADOW recorder;
            # the open-dedup pins one row per mode to the first fire day. anchor_idx from the coil
            # peak (guaranteed in-bars). Confirm = the base-high breakout on the SAME §2 universe
            # (NOT the live #94 path).
            #
            # ANTICIPATE PARKED (operator ruling, 2026-08-09 — "stop the shadow, we have data but
            # don't kill the setup, we need to dig into it more ... this is all part of
            # consolidation, we just need to find if there's proper entry and exit, save for later
            # after we complete htf"). Evidence: split at the 2026-07-12 Confirm re-wire — pre 32
            # trades/3 days at -1.23R avg, post 92 trades/8 days at -0.08R avg, but the TYPICAL
            # trade stayed -0.84R with a 29% win rate; the mean only rose because a few large
            # winners pulled it, the leg carrying ~90% of volume never flipped sign. The 136
            # settled rows already answer "does this edge exist as specified" — more fires would
            # only add noise, not new evidence.
            # UN-WIRED, NOT DELETED — the fire call was removed here but `de.entry_signal_at`
            # itself stays defined + tested; the same pattern un-wired Confirm on 6/29 (and
            # Confirm was re-wired 7/14 — see ADR 0013 §1 change log 2026-08-09). OPEN anticipate
            # rows already on the board keep settling via the mode-agnostic
            # `_run_entry_shadow_settlement` below. Confirm (control arm) is UNAFFECTED — it is a
            # separate entry mode and was never part of this ruling. Re-wiring needs an operator
            # ruling (not a fresh CHANGE_PROCESS N>=10 — detection criteria are not changing).
            anchor_idx = next((j for j, b in enumerate(bars)
                               if b["date"] == cons["anchor_date"]), None)
            if anchor_idx is not None:
                origin = "9m" if ticker in nine_m else "family_a"
                csig = de.confirm_signal_at(bars, len(bars) - 1, anchor_idx)
                if csig:
                    kw = await _entry_shadow_fire_kwargs(
                        ticker, csig, bars, mode="confirm", non_stock=non_stock,
                        regime_label=regime_label, today=today)
                    if await insert_consolidation_entry_shadow(ticker, anchor_date,
                                                               origin=origin, **kw):
                        entries_fired.append((ticker, origin, "confirm", csig))

            await _write_board_row(ticker, anchor_date, cons, dvol_med)
            stats["written"] += 1
            prior = state_map.get((ticker, anchor_date))
            prior_state = prior["state"] if prior else None
            if prior_state in (None, "post_runup") and cons["state"] == "coiled":
                transitions.append((ticker, anchor_date, cons))
        except Exception as e:
            logger.error(f"consolidation readiness {ticker}/{anchor_date}: {e}", exc_info=True)


async def _run_entry_shadow_settlement(today):
    """FAMILY A — #327 forward-shadow SETTLEMENT step. Called INLINE by _consolidation_readiness_job
    (so the lifecycle is one job → one digest; operator 6/18 — not a separate scheduled job). For
    each OPEN mi_consolidation_entry_shadow row with ≥ENTRY_SETTLE_WINDOW forward trading bars,
    settle outcome (capture/stop/open) + fwd_mfe_r (the validated bet under coiled_low) + the
    bankable realized_r and write it back — flipping outcome non-NULL also frees the open-dedup.
    Returns the just-settled [(ticker, res), ...] for the caller's unified digest. SHADOW — no exec.

    DB-sourced ground truth (no module state): a coarse entry_date pre-filter bounds the bars-fetch;
    the pure de.settle_entry_shadow re-checks the EXACT forward-bar count and ABSTAINS if short
    (re-tried next run). Logs ripe-considered vs settled so a silent-0 is distinguishable from
    'nothing ripe yet'.

    MODE-AGNOSTIC: anticipate AND confirm rows settle identically off the row's own recorded
    stop_price (headline stop) + target_r — both are close-of-bar entries (#327 shadow-fix §3;
    the re-wired Confirm control arm needs no settle branch). §5 write-back: bound_conflict +
    realized_r_h12 thread through from settle_entry_shadow (NULL-safe for pre-fix rows)."""
    from datetime import timedelta
    from agents.market_intelligence import anticipation as de
    from agents.market_intelligence.db import (
        get_settleable_consolidation_entry_shadows, get_anticipation_ohlcv,
        settle_consolidation_entry_shadow,
    )
    # ENTRY_SETTLE_WINDOW=12 trading bars ≈ 17 calendar days; the exact bar-count gate lives in
    # settle_entry_shadow, so this floor only needs to be a safe over-include.
    ripe = await get_settleable_consolidation_entry_shadows(today - timedelta(days=17))
    settled = []
    for r in ripe:
        try:
            bars = de.db_rows_to_bars(await get_anticipation_ohlcv(r["ticker"], today))
            entry_idx = next((j for j, b in enumerate(bars)
                              if b["date"] == r["entry_date"].isoformat()), None)
            if entry_idx is None:
                continue  # entry day not in the fetched window (shouldn't happen at 340d lookback)
            res = de.settle_entry_shadow(bars, entry_idx, float(r["stop_price"]),
                                         target_r=float(r["target_r"]))
            if res is None:
                continue  # not enough forward bars yet — abstain, retry next run
            if await settle_consolidation_entry_shadow(
                    r["id"], outcome=res["outcome"], realized_r=res["realized_r"],
                    fwd_mfe_r=res["fwd_mfe_r"], bound_conflict=res.get("bound_conflict"),
                    realized_r_h12=res.get("realized_r_h12")):
                settled.append((r["ticker"], res))
        except Exception as e:
            logger.error(f"entry-shadow settle {r['ticker']}/{r['id']}: {e}", exc_info=True)
    logger.info(f"entry-shadow settlement: {len(ripe)} ripe considered, {len(settled)} settled")
    return settled


# #704: how long an HTF row waits on a split the splits ingest has not applied before it is marked unbookable. Counted
# from the split's EXECUTION date (not the break date - a ripe row is already >= 24 days past its break). The nightly
# ingest retries a split for up to 60 days (`splits_ingest.LOOKBACK_DAYS`); a split still unapplied 30 days after it
# executed is one the ingest is not going to resolve (it raises every night, or its ratio is unreadable). The same
# backstop as the parabolic shadow's `STALE_EPISODE_DAYS`, so no consumer of the split verdict can wait forever.
HTF_SPLIT_UNRESOLVED_DAYS = 30


async def _htf_breakout_settle_job(today):
    """#356 Phase 3 — settle ripe HTF breakout-shadow rows from daily bars. Mirrors the #327 entry-shadow
    settle job, but the HTF entry FILLS at base_high (a stop-limit-buy), NOT the bar close — so the R-math
    uses flag_detector._htf_settle_from_bars (entry=base_high, break-day-inclusive). SHADOW telemetry;
    never submits. Logs ripe-considered vs settled so a silent-0 is distinguishable from 'nothing ripe'."""
    from datetime import timedelta
    from agents.market_intelligence import anticipation as de
    from agents.market_intelligence.flag_detector import _htf_settle_from_bars
    from agents.market_intelligence.db import (
        get_settleable_htf_breakout_shadows, get_anticipation_ohlcv, settle_htf_breakout_shadow,
        get_split_dates_after, mark_htf_breakout_shadow_unbookable, scale_unmoved, split_row_factor,
        stored_price_scale,
    )
    ripe = await get_settleable_htf_breakout_shadows(today - timedelta(days=24))
    settled = []
    abstained = []
    waiting = []
    for r in ripe:
        try:
            # ── #667 GUARD 1: a SPLIT between the break and now ──────────────────────────
            # The shadow stores RAW prices as of the break day; mi_daily_closes is retro-
            # ADJUSTED. A split in between makes the two incomparable, and the settler would
            # silently compare them anyway. CRWD 2026-07-01 is the recorded case: entry 778.82
            # against a break-day low of 191.25, because a 1:4 executed on 2026-07-02.
            # Checked BEFORE fetching bars — no point pulling prices we must not compare.
            #
            # #704: ONE reading of "did a split move the stored bars", the splits ingest's own verdict
            # (`stored_price_scale`, the window (break_date, today] - an ANNOUNCED split not yet executed is no
            # longer a reason to void). 1.0 = nothing moved (no split, or the ingest recorded a phantom): settle.
            # None = a split executed and is not applied yet: the bars cannot be read either way, so the row
            # waits for the next run instead of being marked unbookable for good (it may turn out phantom) - but
            # not for ever: a split still unresolved `HTF_SPLIT_UNRESOLVED_DAYS` after it executed is marked
            # unbookable (the ingest is not going to decide it), so no row waits without an exit.
            # Anything else = a real restatement: unbookable, as before.
            scale = await stored_price_scale(r["ticker"], r["break_date"], today)
            if scale is None:
                unresolved = [sp for sp in await get_split_dates_after(r["ticker"], r["break_date"], today)
                              if split_row_factor(sp) is None]
                oldest = min(unresolved, key=lambda sp: sp["execution_date"]) if unresolved else None
                age = (today - oldest["execution_date"]).days if oldest else 0
                if oldest is not None and age > HTF_SPLIT_UNRESOLVED_DAYS:
                    reason = (f"split_unresolved_{oldest['split_from']}:{oldest['split_to']}_on_"
                              f"{oldest['execution_date']}_{age}d_unapplied")
                    if await mark_htf_breakout_shadow_unbookable(r["id"], reason):
                        abstained.append((r["ticker"], reason))
                else:
                    waiting.append((r["ticker"], str(oldest["execution_date"]) if oldest else "?"))
                continue
            if not scale_unmoved(scale):
                splits = await get_split_dates_after(r["ticker"], r["break_date"], today)
                sp = splits[0] if splits else None
                reason = (f"split_{sp['split_from']}:{sp['split_to']}_on_{sp['execution_date']}"
                          f"_between_break_and_settle" if sp else f"split_scale_{scale:.6g}_between_break_and_settle")
                if await mark_htf_breakout_shadow_unbookable(r["id"], reason):
                    abstained.append((r["ticker"], reason))
                continue

            bars = de.db_rows_to_bars(await get_anticipation_ohlcv(r["ticker"], today))
            entry_idx = next((j for j, b in enumerate(bars)
                              if b["date"] == r["break_date"].isoformat()), None)
            if entry_idx is None:
                continue  # break day not in the fetched window
            res = _htf_settle_from_bars(bars, entry_idx, entry_price=float(r["entry_price"]),
                                        stop=float(r["stop_loss_price"]), target_r=float(r["target_r"]))
            if res is None:
                continue  # not enough forward bars yet — abstain, retry next run
            # ── #667 GUARD 2: the settler refused the fill itself ────────────────────────
            # PERMANENT, unlike the None above — mark it so no reader counts it and so it
            # stops being re-considered every run.
            if res.get("abstain_reason"):
                if await mark_htf_breakout_shadow_unbookable(r["id"], res["abstain_reason"]):
                    abstained.append((r["ticker"], res["abstain_reason"]))
                continue
            if await settle_htf_breakout_shadow(r["id"], outcome=res["outcome"],
                                                realized_r=res["realized_r"], fwd_mfe_r=res["fwd_mfe_r"]):
                settled.append((r["ticker"], res))
        except Exception as e:
            logger.error(f"htf-breakout-shadow settle {r['ticker']}/{r['id']}: {e}", exc_info=True)
    logger.info(f"htf-breakout-shadow settlement: {len(ripe)} ripe considered, {len(settled)} settled, "
                f"{len(abstained)} marked unbookable (#667), {len(waiting)} waiting on an unapplied split (#704)"
                + (f" — {abstained}" if abstained else "")
                + (f" — waiting {waiting}" if waiting else ""))
    return settled


async def _htf_management_shadow_job():
    """#396 HTF Phase 4 — MANAGEMENT shadow (SEPARATE from Phase 3's fixed-3R bet settlement
    above). For every clean Phase-3 breakout-shadow row still open (or never yet replayed),
    replays the SOURCED management protocol (docs/setups/htf.md "Management, Phase 4, shadow":
    scale 33-50% day 3-5 -> breakeven -> trail the 10/20 EMA -> exit on close-below) forward from
    daily bars via flag_detector._htf_management_replay, and UPSERTs the current full lifecycle
    snapshot. DB-SOURCED, restart-safe (feedback_scheduler_aggregators_db_sourced): every row is
    a FULL recompute from mi_daily_closes each run — no incremental cross-run state is trusted,
    so a container restart mid-lifecycle loses nothing (the next run just recomputes from bars +
    the immutable Phase-3 entry spec). INTELLIGENCE-side — no broker calls, matches how the other
    HTF shadow jobs (flag_continuation_scan / the Phase 3 settle folded into
    consolidation_readiness) are classified. Audit-log only (CLAUDE.md: transient shadow
    telemetry -> mi_audit_log, never a new Telegram surface) — never submits an order."""
    from datetime import timedelta
    from agents.market_intelligence import anticipation as de
    from agents.market_intelligence.flag_detector import (
        _htf_management_replay, _HTF_MGMT_SCALE_FRACTION, _HTF_MGMT_TRAIL_MODE,
    )
    from agents.market_intelligence.db import (
        get_htf_management_shadow_candidates, get_anticipation_ohlcv,
        upsert_htf_management_shadow, log_audit_event,
    )
    from agents.market_intelligence.collector import et_today
    today = et_today()
    candidates = await get_htf_management_shadow_candidates()
    updated = newly_trail_exit = newly_hard_stop = 0
    for r in candidates:
        try:
            bars = de.db_rows_to_bars(
                await get_anticipation_ohlcv(r["ticker"], today, lookback_days=340))
            entry_idx = next((j for j, b in enumerate(bars)
                              if b["date"] == r["break_date"].isoformat()), None)
            if entry_idx is None:
                continue  # break day not yet in the fetched window (shouldn't happen at 340d)
            res = _htf_management_replay(
                bars, entry_idx, entry_price=float(r["entry_price"]),
                initial_stop=float(r["stop_loss_price"]), shares=float(r["shares"] or 0))
            if res is None:
                continue  # degenerate spec (risk<=0 / no shares) — nothing to replay
            await upsert_htf_management_shadow(
                r["shadow_id"], r["ticker"], r["break_date"],
                entry_price=float(r["entry_price"]), initial_stop=float(r["stop_loss_price"]),
                initial_shares=float(r["shares"] or 0),
                scale_fraction=_HTF_MGMT_SCALE_FRACTION, trail_mode=_HTF_MGMT_TRAIL_MODE,
                status=res["status"], remaining_shares=res["remaining_shares"],
                partial_taken=res["partial_taken"], breakeven_active=res["breakeven_active"],
                events=res["events"], realized_r=res["realized_r"],
                last_bar_date=res["last_bar_date"])
            updated += 1
            if res["status"] == "closed_trail_exit":
                newly_trail_exit += 1
            elif res["status"] == "closed_hard_stop":
                newly_hard_stop += 1
        except Exception as e:   # loud-ok: per-row shadow telemetry, must not drop the rest of the run
            logger.error(f"htf-management-shadow replay {r.get('ticker')}/{r.get('shadow_id')}: {e}",
                        exc_info=True)
    logger.info(f"htf-management-shadow: {len(candidates)} candidates, {updated} upserted "
                f"({newly_trail_exit} trail-exit, {newly_hard_stop} hard-stop this run)")
    if candidates:
        await log_audit_event(
            "htf_management_shadow_run",
            f"{len(candidates)} candidates, {updated} upserted, "
            f"{newly_trail_exit} trail-exit, {newly_hard_stop} hard-stop")
    return updated


async def _spend_alarm_job():
    """Run at 17:52 ET (after the EOD LLM-heavy chain). #378 Phase 2 — Telegram
    WARN only when MTD variable spend breaches ANTHROPIC_MONTHLY_BUDGET or
    today's spend is a >2× trailing-30d-median anomaly; silent otherwise
    (/cost is the on-demand board). Read-only on api_usage."""
    try:
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.cost_board import run_daily_spend_alarm
        fired = await run_daily_spend_alarm(et_today())
        logger.info(f"spend-alarm: {'FIRED' if fired else 'quiet'}")
    except Exception as e:
        logger.error(f"spend-alarm job failed: {e}", exc_info=True)
        await notify_job_failure("spend_alarm", str(e))
    # #379 Phase 3 — THE WATCHDOG. Own try/except so a watchdog failure never
    # blots out the (already-vetted) #378 spend alarm above; named separately
    # in notify_job_failure so an operator can tell which sub-check broke.
    try:
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.cost_board import run_cost_watchdog
        watchdog = await run_cost_watchdog(et_today())
        logger.info(f"cost-watchdog: {'FIRED' if watchdog else 'quiet'}")
    except Exception as e:
        logger.error(f"cost-watchdog job failed: {e}", exc_info=True)
        await notify_job_failure("cost_watchdog", str(e))
    # #543 TRUNCATION CHECK. Rides this job because it reads the same table, but it is a
    # CORRECTNESS check, not a cost one: a response cut off by max_tokens is silent data
    # corruption (theme_assignment was dead for ten days that way). Own try/except so it can
    # never blot out the two vetted checks above, and named separately in notify_job_failure.
    try:
        from agents.market_intelligence.cost_board import run_truncation_check
        trunc = await run_truncation_check()
        logger.info(f"truncation-check: {'FIRED' if trunc else 'quiet'}")
    except Exception as e:
        logger.error(f"truncation-check job failed: {e}", exc_info=True)
        await notify_job_failure("truncation_check", str(e))


async def _book_concentration_job():
    """Run at 16:18 ET (after the close, after the 16:12 equity snapshot so the
    %-of-equity line is same-day). #452 R1 Stage 1 — correlated-book telemetry:
    audit row every run, a line in the 16:55 close message ONLY when ≥2 open live
    positions share an ADR-0025 Stage-A family. READ-ONLY on trade state, no broker calls
    (THE LINE; the Stage-2 entry gate is operator-gated CHANGE_PROCESS)."""
    try:
        from agents.market_intelligence.book_concentration import (
            run_book_concentration_snapshot,
        )
        res = await run_book_concentration_snapshot("live")
        logger.info(
            f"book-concentration: {res['n_open']} open, "
            f"{len(res['flagged'])} flagged famil(ies)")
    except Exception as e:
        logger.error(f"book-concentration job failed: {e}", exc_info=True)
        await notify_job_failure("book_concentration", str(e))


async def _ladder_watchdog_job():
    """16:17 ET mon-fri — the ladder demotion watchdog (#312, ADR 0022 §1): one audit row, and on a
    breach ONE page to the operator with Demote / No action buttons (`ladder_watchdog.py`; the press
    is `ladder_press.py`). The job itself moves no phase. A crash propagates to `audit_wrap`."""
    from agents.market_intelligence.ladder_watchdog import run_ladder_watchdog
    res = await run_ladder_watchdog()
    paged = [p["strategy_id"] for p in res.get("paged", []) if p["action"] == "paged"]
    logger.info(f"ladder watchdog: {len(res['evaluated'])} evaluated, "
                f"{res['would_demote_count']} would demote, paged: {paged or 'none'}, acted: none")


async def _consolidation_breakout_shadow_job():
    """17:48 ET mon-fri — the Consolidation Breakout forward SHADOW recorder (#702 P6, no money, SILENT): last
    night's watch rows that broke out today get their entry rows, tonight's watch list is built, every open
    entry is walked over all exit arms, ONE audit row. The date comes from `et_today()` (the #672 recovery pin
    reaches it); a crash propagates to `audit_wrap`, which is the one Telegram. Imported INSIDE the function:
    `scheduler.py` is on the execution image's module list and execution must never load this module."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.consolidation_breakout_shadow import run_consolidation_breakout_shadow
    res = await run_consolidation_breakout_shadow(et_today())
    logger.info(f"consolidation breakout shadow: {res['watch_n']} watch row(s), {res['entry_rows']} entry row(s), "
                f"{res['exit_rows']} exit row(s), skipped={res['skipped']}, timed_out={res['timed_out']}")


async def _htf_variant_recorder_job():
    """18:06 ET mon-fri — the HTF BUY-POINT VARIANT recorder (`htf_variant_recorder.py`, 2026-11-29; no money,
    SILENT): every high-tight-flag the 17:25 scan reads TIGHTENING / COILED gets one path row in
    `mi_htf_variant_path` (its fields night by night, its daily bars, the minute bars of every session an order
    could be working, then the daily bars after it), ONE audit row. No order path, no strategy row; it does not
    touch the flag scan's own tables. The date comes from `et_today()` (the #672 recovery pin reaches it); a crash
    propagates to `audit_wrap`, which is the one Telegram. Imported INSIDE the function: `scheduler.py` is on the
    execution image's module list and execution must never load this module."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.htf_variant_recorder import run_htf_variant_recorder
    res = await run_htf_variant_recorder(et_today())
    logger.info(f"htf variant recorder: {res['live_paths']} flag path(s), {res['new_flags']} new, "
                f"{res['minute_sessions']} minute session(s), skipped={res['skipped']}, "
                f"timed_out={res['timed_out']}")


async def _breakout_variant_recorder_job():
    """17:59 ET mon-fri — the breakout RULE-VARIANT recorder (`breakout_variant_recorder.py`, 2026-11-29; no money,
    SILENT): for every name on LAST night's breakout v1 list, today's path -> `mi_breakout_variant_path` (minute bars
    for the names that traded through their level, one light row for the rest), then the forward daily bars of every
    open path, ONE audit row. No order path, no strategy row. The date comes from `et_today()` (the #672 recovery
    pin reaches it); a crash propagates to `audit_wrap`, which is the one Telegram. Imported INSIDE the function:
    `scheduler.py` is on the execution image's module list and execution must never load this module."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.breakout_variant_recorder import run_breakout_variant_recorder
    res = await run_breakout_variant_recorder(et_today())
    logger.info(f"breakout variant recorder: {res['path_rows']} path row(s) {res['status']}, forward bars on "
                f"{res['fwd_rows']} of {res['fwd_open']} open path(s), skipped={res['skipped']}, "
                f"timed_out={res['timed_out']}")


async def _breakout_v1_list_job():
    """17:55 ET mon-fri — breakout v1 PAPER phase 1 (`breakout_v1_list.py`): tonight's list of names passing every
    v1 gate -> `mi_breakout_v1_list`, ONE audit row, ONE paper-chat message when the list is non-empty. No order
    path. The date comes from `et_today()` (the #672 recovery pin reaches it); a crash propagates to `audit_wrap`.
    Imported INSIDE the function: `scheduler.py` is on the execution image's module list and execution must never
    load this module."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.breakout_v1_list import run_breakout_v1_list
    res = await run_breakout_v1_list(et_today())
    logger.info(f"breakout v1 list: {res['passing']} name(s) of {res['universe_n']}, message {res['message']}, "
                f"skipped={res['skipped']}, timed_out={res['timed_out']}")


async def _strength_spread_alert_job():
    """Run at 17:40 ET mon-fri — after the 17:00 nightly_data_pull refreshes
    mi_daily_closes (the input is DAILY CLOSES, so this is the earliest hour the reading can
    honestly be said to have changed; no intraday read is implied). #579 — ad-hoc alert on the
    strength-map direction spreads (`agents/market_intelligence/strength_map.py`): Telegrams
    ONLY on a genuine crossing of each pair's own freshly recalculated 75th-percentile bar, in
    plain words naming the direction — not on a schedule, and not on every day the reading
    stays above the bar. Only Precious metals and Energy qualify (the only two complexes with
    both an anchor and an equity expression). READ-ONLY + Telegram; no strategy, entry, exit,
    sizing, safeguard, grade or admission touched anywhere in this path (THE LINE)."""
    try:
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.strength_map import run_spread_crossing_alert
        res = await run_spread_crossing_alert(et_today())
        logger.info(
            f"strength-spread-alert: fired={res['fired']} skipped={res['skipped']} "
            f"errors={res['errors']}")
        if res["errors"]:
            await notify_job_failure(
                "strength_spread_alert", f"complex(es) failed: {res['errors']}")
    except Exception as e:
        logger.error(f"strength-spread-alert job failed: {e}", exc_info=True)
        await notify_job_failure("strength_spread_alert", str(e))


async def _sell_discipline_recorder_job():
    """Run at 17:46 ET (EOD, after the 17:00 nightly close pull; the 17:38/17:42 pivot and
    giveback shadows that used to precede it were unregistered 2026-09-09, #631).
    #508 WS1: write one durable sell-discipline record per newly-closed trade (ALL setups,
    both account modes) — what it REACHED (intraday + daily-close axes, with WHEN) vs what
    it KEPT — BEFORE mi_intraday_bars' 120d retention purges the minute-level peak timing.
    Catch-up window (the #310 lesson), idempotent. RECORD ONLY — no exit rule, no broker
    calls, no live-trade mutation (THE LINE). Surfaces on the 16:02 mgmt-judge Telegram
    (records for a trade closed today appear on the NEXT day's digest; same-day closes
    show as provisional lines meanwhile)."""
    try:
        from agents.market_intelligence.sell_discipline import record_sell_discipline
        from agents.market_intelligence.collector import et_today
        n = await record_sell_discipline(et_today())
        logger.info(f"sell-discipline recorder: wrote {n} record(s)")
    except Exception as e:
        logger.error(f"sell-discipline recorder job failed: {e}", exc_info=True)
        await notify_job_failure("sell_discipline_recorder", str(e))


async def _exit_path_shadow_job():
    """Run at 17:50 ET (EOD, after the 17:00 nightly close pull refreshes mi_daily_closes
    AND the 17:38/17:42/17:46 shadow family — same slot logic as sell_discipline: this
    table's day_close/trail must match the OFFICIAL daily close the live trail sees, not
    a minute-bar proxy, so it cannot run before mi_daily_closes has today's row).

    2026-08-16 — RECORD THE PATH, NOT THE RULES (operator: "shouldn't we just expand the
    shadow to all our combination of variables since it doesn't cost real money?"). Writes
    one mi_exit_path_shadow row per LIVE trade per trading day open (fill through close or
    60 calendar days), full per-trade backfill on first sight, idempotent UPSERT after —
    so ANY exit rule (the -2R-hold fork in ep_profitability_program.md §0c, or any future
    candidate) can be scored offline with no new capture. RECORD ONLY — no exit rule, no
    broker calls, no live-trade mutation (THE LINE; see exit_path_shadow.py docstring)."""
    try:
        from agents.market_intelligence.exit_path_shadow import record_exit_path_shadow
        from agents.market_intelligence.collector import et_today
        out = await record_exit_path_shadow(et_today())
        logger.info(
            f"exit-path shadow: wrote/updated {out['written']} row(s) across "
            f"{out['population']} eligible trade(s), {out['errors']} error(s)"
        )
    except Exception as e:
        logger.error(f"exit-path shadow job failed: {e}", exc_info=True)
        await notify_job_failure("exit_path_shadow", str(e))


async def _live_fill_counterfactuals_job():
    """Run at 18:04 ET (EOD, after the 17:00 nightly close pull and the 16:22 day-0 minute
    back-fill). #482 (2026-09-03): for every MAGNA53 fill, record beside the real outcome
    what each counterfactual stop (ORB low · entry−0.5×ADR · entry−0.75×ADR) and harvest
    rule (no breakeven · trail only · sell the runner at the 3rd close) would have produced
    on the SAME recorded bars, settled through the SAME exit ladder, every row era-stamped.
    RECORD ONLY — no exit rule, no broker calls, no live-trade mutation, no Telegram (THE
    LINE; see live_fill_counterfactuals.py docstring). run_live_fill_counterfactuals never
    raises; the guard here is the last-resort wrapper only."""
    try:
        from agents.market_intelligence.live_fill_counterfactuals import run_live_fill_counterfactuals
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.health_checks import check_recorder_failure_rate
        out = await run_live_fill_counterfactuals(et_today())
        logger.info(
            f"live-fill counterfactuals: {out['written']} arm row(s) written across "
            f"{out['population']} fill(s) — {out['settled']} settled, {out['abstained']} abstained, "
            f"{out['unscoreable']} unscoreable, {out['horizon']} at horizon, "
            f"{out['pending']} pending, {out['errors']} error(s)"
        )
        # #593 (2026-09-04): distinguish "wrote 0 because nothing to write" from "wrote 0
        # because it failed on essentially everything it tried" — see health_checks.py's
        # #593 RECORDER FAILURE-RATE CHECK section for the rule and why it lives there.
        await check_recorder_failure_rate(
            "live_fill_counterfactuals", out, attempted_key="arms_considered")
    except Exception as e:
        logger.error(f"live-fill counterfactual job failed: {e}", exc_info=True)
        await notify_job_failure("live_fill_counterfactuals", str(e))
    # #482 BOOK ARMS (2026-10-26) — the book's entry (first 1-hour bar), stop (low of the day) and
    # both together, plus one fill-facts row per fill, beside the same fills, written to the SAME
    # table by a sibling module because live_fill_counterfactuals.py is hash-pinned by the #705 v2
    # freeze. Own try/except: a failure here can never blot out the original recorder above, and vice
    # versa. RECORD ONLY — no rule, no broker, no live-trade mutation, no Telegram beyond the
    # failure-rate guard (THE LINE; see book_geometry_arms.py docstring). It never raises.
    try:
        from agents.market_intelligence.book_geometry_arms import audit_summary, run_book_geometry_arms
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.health_checks import check_recorder_failure_rate
        book = await run_book_geometry_arms(et_today())
        logger.info(f"book geometry arms: {audit_summary(book)}")
        await check_recorder_failure_rate(
            "book_geometry_arms", book, attempted_key="arms_considered")
    except Exception as e:
        logger.error(f"book geometry arms job failed: {e}", exc_info=True)
        await notify_job_failure("book_geometry_arms", str(e))


async def _sustain_reject_replay_job():
    """Run at 18:13 ET (EOD, after the 18:12 analyst-estimates sibling). #593 (2026-09-03):
    for every net-declined ep_rt_sustain_reject ticker-day, reconstruct the CURRENT-era
    MAGNA53 entry and walk the SAME live exit ladder to ask whether OUR OWN bracket would
    have realized >=4R or any positive return — replacing the +20%-price-move test the #593
    signed condition used (a price move is not a trade outcome; IPST/WETO both closed ~49%
    below the declined level and would have stopped out). RECORD ONLY — no broker calls, no
    live-trade mutation, no admission change, no Telegram (THE LINE; see
    sustain_reject_replay.py docstring). run_sustain_reject_replay never raises; the guard
    here is the last-resort wrapper only."""
    try:
        from agents.market_intelligence.sustain_reject_replay import run_sustain_reject_replay
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.health_checks import check_recorder_failure_rate
        out = await run_sustain_reject_replay(et_today())
        logger.info(
            f"sustain-reject replay: {out['written']} row(s) written across "
            f"{out['population']} net-declined ticker-day(s) ({out['candidates']} candidate(s) "
            f"processed) — {out['settled']} settled, {out['no_trade']} no_trade, "
            f"{out['unscoreable']} unscoreable, {out['open']} open, {out['horizon']} at horizon, "
            f"{out['pending']} pending, {out['errors']} error(s)"
        )
        # #593 (2026-09-04): the incident this check exists for — 95/95 candidates errored,
        # 0 written, reported success. See health_checks.py's #593 RECORDER FAILURE-RATE CHECK.
        await check_recorder_failure_rate(
            "sustain_reject_replay", out, attempted_key="candidates")
    except Exception as e:
        logger.error(f"sustain-reject replay job failed: {e}", exc_info=True)
        await notify_job_failure("sustain_reject_replay", str(e))


async def _gap_near_miss_replay_job():
    """Run at 18:14 ET (EOD, after the 18:13 sustain-reject-replay sibling; needs today's
    mi_daily_closes row and day-0 minute bars, both long settled by then). #617 Step 2
    (2026-09-03): for every 7-9% open-gap near-miss name universe admission excluded that
    day (no scored scan_log row, no live alert), reconstruct the CURRENT-era MAGNA53 entry
    at 09:31 ET and walk the SAME live exit ladder to ask whether OUR OWN bracket would have
    realized >=4R or any positive return — making Step 1's hand-run scan
    (docs/analysis/617_universe_admission_recall_jun_aug_2026-09-03.md) a STANDING
    measurement. RECORD ONLY — no broker calls, no live-trade mutation, no admission change,
    no Telegram (THE LINE; see gap_near_miss_replay.py docstring). run_gap_near_miss_replay
    never raises; the guard here is the last-resort wrapper only."""
    try:
        from agents.market_intelligence.gap_near_miss_replay import run_gap_near_miss_replay
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.health_checks import check_recorder_failure_rate
        out = await run_gap_near_miss_replay(et_today())
        logger.info(
            f"gap near-miss replay: {out['written']} row(s) written across "
            f"{out['population']} near-miss ticker-day(s) ({out['candidates']} candidate(s) "
            f"processed) — {out['settled']} settled, {out['no_trade']} no_trade, "
            f"{out['unscoreable']} unscoreable, {out['open']} open, {out['horizon']} at horizon, "
            f"{out['pending']} pending, {out['errors']} error(s)"
        )
        # #593 (2026-09-04): see health_checks.py's #593 RECORDER FAILURE-RATE CHECK.
        await check_recorder_failure_rate(
            "gap_near_miss_replay", out, attempted_key="candidates")
    except Exception as e:
        logger.error(f"gap near-miss replay job failed: {e}", exc_info=True)
        await notify_job_failure("gap_near_miss_replay", str(e))


async def _lowcap_lane_replay_job():
    """Run at 18:15 ET (EOD, after the 18:14 gap-near-miss sibling; needs today's
    mi_daily_closes row, and fetches day-0 minute bars itself for never-alerted names). #624
    (2026-09-04): for every low-cap lane signal (mi_lowcap_lane_signals — the sub-$500M names
    that cleared the lane's gap + volume-percentile terms at a post-open scan tick),
    reconstruct the CURRENT-era MAGNA53 entry FROM THAT ROW'S OWN TICK and walk the SAME live
    exit ladder — the tail rate (>=3R) is the number the shadow exists to resolve. RECORD
    ONLY — no broker order path, no live-trade mutation, no admission change, no Telegram
    (THE LINE; see lowcap_lane_replay.py docstring). run_lowcap_lane_replay never raises;
    the guard here is the last-resort wrapper only."""
    try:
        from agents.market_intelligence.lowcap_lane_replay import run_lowcap_lane_replay
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.health_checks import check_recorder_failure_rate
        out = await run_lowcap_lane_replay(et_today())
        logger.info(
            f"low-cap lane replay: {out['written']} row(s) written across "
            f"{out['population']} lane signal(s) ({out['candidates']} candidate(s) processed) — "
            f"{out['settled']} settled, {out['no_trade']} no_trade, {out['unscoreable']} unscoreable, "
            f"{out['open']} open, {out['horizon']} at horizon, {out['pending']} pending, "
            f"{out['errors']} error(s)"
        )
        # #593 (2026-09-04): see health_checks.py's #593 RECORDER FAILURE-RATE CHECK.
        await check_recorder_failure_rate(
            "lowcap_lane_replay", out, attempted_key="candidates")
    except Exception as e:
        logger.error(f"low-cap lane replay job failed: {e}", exc_info=True)
        await notify_job_failure("lowcap_lane_replay", str(e))
    # #624 small-cap PAPER lane (2026-10-10): the SAME walker over every name the paper lane
    # graded (mi_lowcap_paper_lane_alerts) — the lane's tail rate is read from these replays,
    # not from its ~1-a-month paper fills. Its own try: one walker failing never stops the other.
    try:
        from agents.market_intelligence.lowcap_lane_replay import run_paper_lane_replay
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.health_checks import check_recorder_failure_rate
        pout = await run_paper_lane_replay(et_today())
        logger.info(
            f"small-cap paper lane replay: {pout['written']} row(s) written across "
            f"{pout['population']} graded name(s) — {pout['settled']} settled, "
            f"{pout['no_trade']} no_trade, {pout['unscoreable']} unscoreable, {pout['open']} open, "
            f"{pout['errors']} error(s)")
        await check_recorder_failure_rate(
            "lowcap_paper_lane_replay", pout, attempted_key="candidates")
    except Exception as e:
        logger.error(f"small-cap paper lane replay failed: {e}", exc_info=True)
        await notify_job_failure("lowcap_paper_lane_replay", str(e))
    # #624 paper lane DAILY HEARTBEAT (10-10 silent-lane check): one audit row per scan day —
    # screened / turned away only on the cap / graded / HIGH / ordered — so a quiet day and a broken
    # lane read differently (a cap-only name that never reached the lane pages). Never raises; its
    # own try regardless, so it can never stop the walkers above from having run.
    try:
        from agents.market_intelligence.lowcap_paper_lane import write_paper_lane_heartbeat
        from agents.market_intelligence.collector import et_today
        hb = await write_paper_lane_heartbeat(et_today())
        logger.info(f"small-cap paper lane heartbeat: {hb.get('verdict')} — {hb}")
    except Exception as e:
        logger.error(f"small-cap paper lane heartbeat failed: {e}", exc_info=True)
        await notify_job_failure("lowcap_paper_lane_heartbeat", str(e))


async def _alert_rank_shadow_job():
    """Run at 17:53 ET (after the 17:00 nightly close pull refreshes mi_daily_closes and
    the 17:50 exit-path shadow — same family, +3 min spacing convention).

    2026-08-16 — docs/roadmap/ep_profitability_program.md §0d found a three-feature
    ranking rule with a 2.5x lift on tradeable >=10R winners, but the features were chosen
    ON the tested data and a true time holdout is impossible today. Writes one
    mi_alert_rank_shadow row per mi_ep_alerts row (every alert, HIGH or not, filled or
    not), scoring it both EOD (exactly as tested) and as-of-09:45 (only what an ORB
    decision could have known) — the gap between the two is the deliverable. RECORD ONLY —
    no grading/entry/sizing/ordering change, no broker calls (THE LINE; see
    alert_rank_shadow.py module docstring)."""
    try:
        from agents.market_intelligence.alert_rank_shadow import record_alert_rank_shadow
        from agents.market_intelligence.collector import et_today
        out = await record_alert_rank_shadow(et_today())
        logger.info(
            f"alert-rank shadow: wrote/updated {out['written']} row(s) across "
            f"{out['population']} date(s), {out['errors']} error(s)"
        )
    except Exception as e:
        logger.error(f"alert-rank shadow job failed: {e}", exc_info=True)
        await notify_job_failure("alert_rank_shadow", str(e))


async def _delayed_entry_shadow_job():
    """Run at 17:57 ET (EOD shadow family — after the 17:00 nightly close pull refreshes
    mi_daily_closes and the 17:50/17:53 siblings; +4 min spacing convention).

    #327 2026-08-30 — the delayed-entry WATCH LANE (Stage 0 verdict: rebuild). Enrolls
    every name the EP scan saw today, watches each for 20 trading sessions, records
    per-session state + the three rung fires with the ex-ante decision vector, then
    SETTLES every open trigger that has become definitive (M-none / M-trail, 20
    sessions from the fire; inline — one job, one digest). RECORD ONLY — no entry/exit
    rule, no broker calls, no admission/scoring change (THE LINE;
    see delayed_entry_shadow.py module docstring).

    ⚠ SILENT BY RULING (operator 2026-08-30: "Silent. Log only." — an unproven signal
    in his notifications becomes a de-facto trade signal): unlike the sibling jobs this
    one does NOT call notify_job_failure — failures land in mi_audit_log + logs, and
    the detector-liveness registry (mi_delayed_entry_watch) is the watchdog for a
    silently-dead writer. run_delayed_entry_shadow itself never raises; the guard here
    is belt-and-braces for import-time errors."""
    try:
        from agents.market_intelligence.delayed_entry_shadow import run_delayed_entry_shadow
        from agents.market_intelligence.collector import et_today
        out = await run_delayed_entry_shadow(et_today())
        logger.info(
            f"delayed-entry shadow: {out['watch_rows']} watch row(s), "
            f"{out['triggers']} trigger(s) across {out['members']} member(s) "
            f"({out['enrolled']} enrolled, {out['unscoreable']} unscoreable, "
            f"{out['errors']} error(s)); settlement {out['settle_considered']} "
            f"considered / {out['settle_settled']} settled / "
            f"{out['settle_abstained']} abstained / "
            f"{out['settle_unscoreable']} unscoreable"
        )
    except Exception as e:
        logger.error(f"delayed-entry shadow job failed: {e}", exc_info=True)
        try:
            # NO function-local import here: `log_audit_event` is bound at module level (:26).
            # A local import would make the name LOCAL for this whole function and raise
            # UnboundLocalError on any earlier reference — deploy gate [5c], the class that
            # killed EP scans for 81 minutes on 2026-05-20.
            await log_audit_event("delayed_entry_shadow_error",
                                  f"job-level failure: {type(e).__name__}: {e}")
        except Exception:  # loud-ok: logger.error above already fired
            pass


async def _analyst_estimates_snapshot_job():
    """Run at 18:12 ET mon-fri (EOD shadow family, after the 18:05/18:08/18:09
    siblings — +3 min spacing).

    #333 2026-08-31 — ANALYST-ESTIMATES RECORDER, the sourcing backbone whose >=60
    days of stored estimates gate the catalyst-durability forward axis. Snapshots
    FMP consensus estimates for every live-source EP-alert ticker from the trailing
    30 days, each row stamped with the date it was READ plus the ticker's last
    filing date (the honest-window anchor — the lookahead rule). DATA CAPTURE ONLY —
    no rubric axis, no scoring, no admission change; nothing on the 09:45 scan path
    reads this (THE LINE; see analyst_estimates_recorder.py module docstring).

    SILENT by the data-capture contract: no notify_job_failure — failures land in
    mi_audit_log + logs, and the detector-liveness registry (mi_analyst_estimates)
    is the watchdog for a silently-dead writer. run_analyst_estimates_snapshot
    itself never raises; the guard here is belt-and-braces for import-time errors."""
    try:
        from agents.market_intelligence.analyst_estimates_recorder import (
            run_analyst_estimates_snapshot,
        )
        from agents.market_intelligence.collector import et_today
        out = await run_analyst_estimates_snapshot(et_today())
        logger.info(
            f"analyst-estimates snapshot: {out['rows_written']} row(s) across "
            f"{out['tickers_written']}/{out['population']} ticker(s), "
            f"{out['no_anchor']} no-anchor, "
            f"{out['quarter_yf_no_cadence']} quarter-no-cadence, "
            f"{out['errors']} error(s)"
        )
    except Exception as e:
        logger.error(f"analyst-estimates snapshot job failed: {e}", exc_info=True)
        try:
            # NO function-local import of log_audit_event (module-level binding — the
            # UnboundLocalError deploy-gate class, [5c]).
            await log_audit_event("analyst_estimates_error",
                                  f"job-level failure: {type(e).__name__}: {e}")
        except Exception:  # loud-ok: logger.error above already fired
            pass


async def _tv_news_shadow_job():
    """Run at 10:10 ET mon-fri (was 20:45 until 2026-10-10) — after the scan's last tick and the
    10:00 stop / unfilled-order cancel / 10:05 watchdog, so the before-grade and re-poll buckets
    are complete. Why that slot, in full: the `tv_news_shadow` add_job comment in
    start_scheduler and the tv_news_shadow.py module docstring. The catalyst-downgrade digest
    also fires at 10:10 — two independent jobs, no shared state.

    #210 2026-09-06 — TradingView news CROSS-REFERENCE SHADOW (the BFLY 2026-06-18
    case: our four feeds never carried the Midjourney catalyst; TradingView's did).
    Fetches TradingView headlines for EVERY alert in the trailing few days that is not yet
    recorded and stores the comparison frame against the corpus the grade read
    (mi_ep_grade_corpus). DATA CAPTURE ONLY — no
    grade/score/admission/trade-state path reads this (THE LINE; see
    tv_news_shadow.py module docstring). NEVER on the live scan path (07:00-10:00 ET)
    or the 09:31-09:44 ET ORB window.

    SILENT by the same data-capture contract as the other data-capture shadows: no
    notify_job_failure — failures land in mi_audit_log (+ a Telegram ONLY on a
    sustained, run-level endpoint degradation via llm_health.alert_endpoint_shape_
    anomaly, never on a single blip), and the detector-liveness registry
    (mi_tv_news_shadow) is the watchdog for a silently-dead writer.
    run_tv_news_shadow itself never raises; the guard here is belt-and-braces for
    import-time errors."""
    try:
        from agents.market_intelligence.tv_news_shadow import run_tv_news_shadow
        from agents.market_intelligence.collector import et_today
        out = await run_tv_news_shadow(et_today())
        logger.info(
            f"tv-news shadow: {out.get('rows_written', 0)} row(s) across "
            f"{out.get('population', 0)} candidate(s), {out.get('fetches_ok', 0)} ok, "
            f"{out.get('skipped_exchange', 0)} skipped-exchange, "
            f"{out.get('fetches_failed', 0)} fetch-error, {out.get('errors', 0)} error(s)"
            + (f", DEGRADED: {out['degradation_reasons']}"
               if out.get("degradation_reasons") else "")
        )
    except Exception as e:
        logger.error(f"tv-news shadow job failed: {e}", exc_info=True)
        try:
            # NO function-local import of log_audit_event (module-level binding — the
            # UnboundLocalError deploy-gate class, [5c]).
            await log_audit_event("tv_news_shadow_error",
                                  f"job-level failure: {type(e).__name__}: {e}")
        except Exception:  # loud-ok: logger.error above already fired
            pass


# ── #343 chart-vision judge-axis SHADOW (operator-approved 6/18, ~$30/6wk, HIGH+MODERATE) ──────
# Decision-window start: the registry predicate counts `chart_axis_shadow_delta` rows with
# created_at >= this date, so only the SCHEDULED accrual (first counted fire Mon 6/22) feeds N — a
# manual smoke before it stays out of the decision. Backstop: N>=10 deltas OR the 7-31 date.
# ⚠️ THESE TWO DATES ARE HAND-SYNCED with data_gated_reviews.yaml → review_id
# `chart_vision_axis_shadow_decision` (predicate_sql: created_at >= '2026-06-19', CURRENT_DATE >=
# '2026-07-31'). YAML SQL can't import a Python constant — if you bump either date, change BOTH.
_CHART_AXIS_SHADOW_START = "2026-06-19"
_CHART_AXIS_SHADOW_BACKSTOP = "2026-07-31"
_CHART_AXIS_SHADOW_DAILY_CAP = 8   # per-day candidate cap (cost guard ~ HIGH+MODERATE/day)
_CHART_AXIS_SHADOW_REPLICATES = 3  # per arm, for the judge noise floor


async def _chart_axis_shadow_job():
    """#343 chart-vision judge-axis SHADOW recorder. EOD (17:50 ET mon-fri) — grades TODAY's cohort.
    Thin wrapper over _run_chart_axis_shadow so the verify one-shot can drive the SAME emit path
    against a prior trading day (the scheduled fire is always et_today())."""
    from agents.market_intelligence.collector import et_today
    await _run_chart_axis_shadow(et_today())


async def _run_chart_axis_shadow(today):
    """Date-parameterized core, entirely OFF the live 9:45 grade path. For each of `today`'s EP
    HIGH+MODERATE alerts (capped), re-grades through the holistic judge TWICE — arm B (the candidate
    text-only axis note, NO chart) and arm C (the same note + a point-in-time prior-day daily chart)
    — FRESH ×3 each, and emits a `chart_axis_shadow_delta` audit row when BOTH arms are modal-stable
    and the verdict DIFFERS (the chart changed the call = the labelable signal). The operator labels
    the deltas at N>=10 / 7-31 (data_gated_reviews `chart_vision_axis_shadow_decision`); promotion
    into the live rubric axis is the separate sign-off step (ADR 0011).

    SHADOW INVARIANT: writes ONLY mi_audit_log (`chart_axis_shadow_*`) — never mi_ep_alerts /
    mi_safeguard_state / anything the EP/judge path reads, and NO files. Delta charts are RE-RENDERED
    at digest time from the audit row's ticker+alert_date (render is deterministic — mi_daily_closes
    < alert_date), so there is no ephemeral container-disk dependency to survive deploys.
    `grade_holistic` is pure (no DB writes). Own AsyncAnthropic client + own semaphore (never the
    live grader's). Fail-open: any error logs + continues; an empty cohort (e.g. the 6/19 holiday) is
    a clean no-op.

    IDEMPOTENT: a same-day re-run skips tickers already marked graded/norender; an API-failed
    candidate leaves NO marker, so it retries on a same-day re-run. Cohort is today-only by design.
    """
    import os
    import anthropic
    from shared.llm_client import make_async_anthropic
    from agents.market_intelligence import chart_axis as ca
    from agents.market_intelligence.db import (
        get_chart_axis_shadow_cohort, get_chart_axis_shadow_processed_tickers, log_audit_event,
    )
    from agents.market_intelligence.judge_replay_common import (
        build_judge_payload, fetch_profile, resolve_grounded_text,
    )
    client = None
    try:
        cohort, already = await asyncio.gather(  # independent reads
            get_chart_axis_shadow_cohort(today, limit=_CHART_AXIS_SHADOW_DAILY_CAP),
            get_chart_axis_shadow_processed_tickers(today),
        )
        pending = [r for r in cohort if r["ticker"] not in already]
        if not pending:
            logger.info(f"chart-axis shadow: {len(cohort)} cohort, 0 pending (all processed / "
                        f"empty {today}) — no-op")
            return

        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            logger.warning("chart-axis shadow: no ANTHROPIC_API_KEY — skip")
            return
        client = make_async_anthropic(api_key=api_key)
        sem = asyncio.Semaphore(3)  # OWN bound; never the live grader's semaphore

        graded = deltas = norender = 0
        for row in pending:
            ticker, alert_date = row["ticker"], row["alert_date"]
            try:
                png, n_daily = await ca.render_prior_day_chart(ticker, alert_date)
                if png is None:
                    # data shortfall (too few prior bars) — won't change on re-run; mark handled.
                    # summary = ticker|alert_date so dedup keys on the COHORT, not write wall-clock.
                    await log_audit_event("chart_axis_shadow_norender",
                                          f"{ticker}|{alert_date.isoformat()}",
                                          f"no chart (n_daily={n_daily})")
                    norender += 1
                    continue
                mc, sector, company = await fetch_profile(ticker)
                grounded_text, _ = await resolve_grounded_text(dict(row), company, grounded=False)
                # has_direct_source is RECOVERED INSIDE build_judge_payload (2026-09-02) — this
                # job used to do it itself, and a cleanup pass found the other eight callers
                # still passing None, i.e. still told a confident "no direct source" on every
                # row. The recovery needs only grounded_text, which the mirror already has, so
                # no caller has to remember. revenue_stage stays None BY NECESSITY: computed
                # live on earnings day, never persisted, so "not checked" is the truth here.
                payload, _ = build_judge_payload(dict(row), grounded_text, mc, sector)

                bc = await ca.grade_b_c(client, sem, payload, png, _CHART_AXIS_SHADOW_REPLICATES,
                                        log_caller="chart_axis_shadow")
                if bc["b_verdict"] is None or bc["c_verdict"] is None:
                    # an arm fully failed (API) — leave NO marker so a same-day re-run retries.
                    logger.warning(f"chart-axis shadow {ticker}: arm produced no verdict — retry")
                    continue

                # grading COMPLETED (both arms ran; instability is itself a finding) → mark graded.
                # summary = ticker|alert_date so dedup keys on the COHORT, not write wall-clock.
                await log_audit_event(
                    "chart_axis_shadow_graded", f"{ticker}|{alert_date.isoformat()}",
                    f"our-score={row['floor_tier']} B={bc['b_tiers']} C={bc['c_tiers']} "
                    f"stable={bc['both_stable']}")
                graded += 1

                if bc["visual_changed"]:
                    bv, cv = bc["b_verdict"], bc["c_verdict"]
                    # detail is SELF-CONTAINED: the chart is re-rendered at digest time from
                    # ticker+alert_date (deterministic) — no saved-PNG dependency across deploys.
                    detail = json.dumps({
                        "ticker": ticker, "alert_date": alert_date.isoformat(),
                        "floor_tier": row["floor_tier"],
                        "b_modal": bc["b_modal"], "c_modal": bc["c_modal"],
                        "direction": cv.get("direction_vs_floor"),
                        "b_rationale": (bv.get("rationale") or "")[:600],
                        "c_rationale": (cv.get("rationale") or "")[:600],
                    })
                    await log_audit_event(
                        "chart_axis_shadow_delta",
                        f"{ticker} {bc['b_modal']}→{bc['c_modal']} (chart moved the verdict)",
                        detail)
                    deltas += 1
            except Exception as e:
                logger.error(f"chart-axis shadow {ticker}/{alert_date}: {e}", exc_info=True)

        logger.info(f"chart-axis shadow: {len(pending)} pending, {graded} graded, "
                    f"{deltas} deltas, {norender} no-render")
    except Exception as e:
        logger.error(f"chart-axis shadow job failed: {e}", exc_info=True)
    finally:
        if client is not None:
            try:
                await client.close()
            except Exception:  # loud-ok: best-effort HTTP client cleanup on job exit, nothing to remediate
                pass


async def _coverage_probe_job():
    """S2 coverage probe (EP↔theme coverage loop, design 2026-07-13 §3) — EOD, zero-LLM.
    Probes TODAY's themeless EP HIGH+MODERATE alerts for blind-spot theme cohorts via
    deterministic evidence (peer-name match in the catalyst corpus + same-day co-gap +
    market-adjusted co-movement) and logs every row to mi_coverage_probe; §3.3-confirmed
    cohorts feed mi_theme_candidates_shadow (source='coverage_probe', SURFACE-ONLY — the
    nightly auto-promote carve-out in get_shadow_theme_candidates keeps them off the
    promote lane; /promotetheme is the only graduation path). run_coverage_probe is
    fully defensively wrapped — a probe failure can never break the EOD chain.

    Theme consolidation Phase 1 (operator-ruled 2026-07-27, decision 2): in mode
    'on' this JOB IS RETIRED — 0 confirmed cohorts / 0 candidates lifetime; its
    P3 market-adjusted co-movement primitive survives as the birth gate's
    evidence annotation (theme_birth_gate._p3_annotation, importing the same
    coverage_probe helpers). Fail-closed mode read: 'off'/'observe'/'dedup_only'/
    error ⇒ the probe runs exactly as today (observe changes nothing behavioral;
    dedup_only acts on the join verdict alone — 2026-09-13 split). Audited on
    skip, never silent."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.db import get_theme_birth_gate_mode
    if (await get_theme_birth_gate_mode()) == "on":
        logger.info("coverage probe SKIPPED — job retired (birth-gate mode 'on'); P3 lives on in theme_birth_gate")
        await log_audit_event(
            "coverage_probe_retired",
            summary="coverage_probe job retired (theme_birth_gate mode 'on') — "
                    "P3 co-movement survives as the birth gate's evidence annotation",
            detail="run_coverage_probe skipped; mi_coverage_probe/mi_theme_candidates_shadow untouched",
        )
        return
    from agents.market_intelligence.coverage_probe import run_coverage_probe
    await run_coverage_probe(et_today())


async def _theme_axis_co_move_refresh_job():
    """#329 STEP-0 — EOD recompute of the theme-axis shadow's INDEPENDENT co-movement check
    for TODAY's themed rows. The shadow writer rides the 7:00–10:00 AM EP scan, when today's
    mi_daily_closes rows don't exist yet (the 17:00 nightly pull ingests them) — so the live
    path logged co_moving=NULL on every row, permanently; the #367 health read's ~90%
    not-computable was largely this instrumentation artifact, not signal absence. SHADOW:
    writes ONLY mi_theme_axis_shadow's three co-movement columns + mi_audit_log; the theme
    cohort is re-derived STRICTLY-PRIOR (no lookahead, no born-today-theme circularity — see
    refresh_co_movement_for_date's docstring). Never raises past the wrapper."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.db import get_pool
    from agents.market_intelligence.theme_axis_shadow import refresh_co_movement_for_date
    pool = await get_pool()
    async with pool.acquire() as conn:
        out = await refresh_co_movement_for_date(conn, et_today())
    logger.info(f"theme-axis co-movement EOD refresh: {out}")


async def _theme_axis_eod_unscored_job():
    """Theme-correctness programme Step 4 (THE INSTRUMENT, 2026-09-07) — EOD write of the
    NULL-CONTROL population `mi_theme_axis_shadow` has never recorded: every mi_ep_scan_log
    candidate that got past the gap floor but never became a live alert (scored-under-bar
    'score_bar', plus the group prior scoping missed — killed before scoring ever ran at
    shortlist_cap/rvol_gate/cooldown/extension/quality_filter/post_grade_filter). Without
    this group there is no comparison population for a themeless-alert rate to be falsified
    against (the step-2 reflexivity read's null control). Sequenced AFTER
    theme_axis_co_move_refresh (17:58) — same dependency (today's mi_daily_closes/mi_themes
    must already be ingested) plus its own extra one: theme_axis_co_move_refresh's own
    as-of anchor assumes trade_date's mi_themes row does NOT yet exist when IT runs, so this
    job (which explicitly anchors AROUND that row via bounded_backfill_anchor) must not run
    before it. SHADOW: writes ONLY mi_theme_axis_shadow (source='eod_unscored') +
    mi_audit_log — never a grade/alert/entry/exit/size column or table (THE LINE). Never
    raises past the wrapper (log_unscored_theme_axis_for_date swallows internally too)."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.db import get_pool
    from agents.market_intelligence.theme_axis_shadow import log_unscored_theme_axis_for_date
    pool = await get_pool()
    async with pool.acquire() as conn:
        out = await log_unscored_theme_axis_for_date(conn, et_today())
    logger.info(f"theme-axis EOD-unscored write: {out}")


async def _judge_named_themes_extract_job():
    """#651 — nightly 6:20 PM ET SHADOW extraction of the group name the judge wrote into
    `mi_ep_alerts.judge_rationale` on today's (and any still-owed) EP alerts, into
    `mi_judge_named_themes`. Runs AFTER the market day so the scan tick never waits on a
    Haiku call, and after the 17:00 nightly pull so the day's alerts are settled; clear of
    both deploy windows (12:00-13:00, 21:15-22:15 ET). Bounded batch (`limit`) so a
    backlog can never turn into a surprise bill — the historical pass is the script
    (`scripts/judge_named_themes_651.py`), not this job.

    THEN THE SURFACE (2026-09-12, second half): `surface_new_candidates` — a group the judge
    named on >= 2 distinct tickers that matches no theme the engine EVER had is SEEDED as a
    shadow candidate (source 'judge_named', outside the auto-promote allowlist, the judge's
    own feed and the assignment-pool exemption) and paged ONCE with the EXISTING one-tap
    promote button (tpromo: -> /promotetheme_id -> promote_candidate_by_name). Expected
    ~one page a month. Every run writes a `judge_named_theme_candidates_evaluated` audit
    row with counts — the liveness signal, so a quiet month and a dead trigger never read
    the same.

    SCENARIO PAGES (2026-12-03): a group that matches one of OUR themes is no longer dropped
    silently. By how much of the theme moved on the naming day (members up 3%+ or in the same
    news; half the theme = "the same move") it gets "Rally inside our theme: <T>" — every
    member with the day's %, the same-day gappers whose grader news names the same event, an
    "Add <ticker>" button per addable name and NO promote — or "New driver inside <T>" with a
    sub-theme promote. Nothing theme-sized that day, or prices not in yet: no page, and the
    audit row says which. The widening is one read of the gap board's stored grader news
    (no model call). Adding a member, filing a rename and promoting a sub-theme happen only on his tap,
    in `judge_named_press` (each page's buttons carry that page's random token). It also
    reports any rename request the 17:00 theme run could not apply.

    THE LINE: writes mi_judge_named_themes, ONE shadow-candidate row, one mi_judge_named_pages
    row per page and audit rows; NO theme is created and no member or name changes — only the
    operator's tap does that; nothing reaches a grade, entry, exit or size. The extraction
    swallows per-alert failures (retried next night);
    the surface RAISES on a read failure on purpose — audit_wrap records the run failed and
    the #501 watch pages, because a trigger that dies quietly is the failure it exists to
    end."""
    from agents.market_intelligence.judge_named_themes import extract_pending, surface_new_candidates
    out = await extract_pending(limit=40)
    logger.info(f"judge-named themes nightly extraction: {out}")
    surfaced = await surface_new_candidates()
    logger.info(f"judge-named themes surface: {surfaced}")


async def _theme_resilience_weekly_job():
    """#644 — Sunday 9:00 AM ET weekly SHADOW capture of theme down-day resilience: one
    `mi_theme_resilience_weekly` row per currently-active theme, carrying its as-of
    resilience (db.get_down_day_resilience — frozen, unchanged, called never reimplemented)
    so the November forward test (PLAN.md #644, decision rule frozen 2026-09-11) reads a
    value CAPTURED at the time, never one reconstructed later from closes (the #629 defect
    class). Slot chosen to sit clear of the two deploy-restricted windows
    (9:25-10:05 / 16:00-17:00 ET) and of the existing Sunday cluster (2:00 cleanup, 8:00
    system review, 8:45 gap finder, 19:00/19:30 later jobs) — the first open slot in that
    run of mostly-hourly Sunday-morning jobs. RECORDS ONLY (THE LINE): writes ONLY
    mi_theme_resilience_weekly + mi_audit_log, ranks/scores/admits/sizes/alerts on nothing.
    Never raises past the wrapper (record_theme_resilience_weekly swallows internally too,
    same SHADOW contract as theme_axis_shadow.py)."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.theme_resilience_shadow import record_theme_resilience_weekly
    out = await record_theme_resilience_weekly(et_today())
    logger.info(f"theme resilience weekly capture: {out}")


async def _ecosystem_discovery_job():
    """#471 — ADR 0032 Phase 3 weekly ecosystem auto-discovery (Sunday 09:30 ET,
    after the 08:00 / 08:45 / 09:00 Sunday jobs so the alert lands in the same
    operator reading window; 48h grace ⇒ Tuesday 09:30 ET promotion, spanning the
    Mon + Tue briefs the ADR intends). Clusters the E-UNASSIGNED themes; a cluster
    seen twice ≥7d apart and ≥14d old gets ONE Sonnet proposal → `pending` + the
    veto alert. Writes the `ecosystem_discovery_ran` heartbeat on EVERY run (idle
    included — G8: the substrate is ~1 theme today, so idle is the expected early
    reading and must still be visible). Theme STRUCTURE only (THE LINE): touches
    mi_ecosystem_proposals / mi_theme_ecosystems / mi_audit_log / Telegram and
    nothing that grades, admits, sizes or exits. Returns None on purpose —
    audit_wrap reads an int as rows_written and would arm the empty-result
    invariant against a lane that idles for weeks by design."""
    from agents.market_intelligence.ecosystem_discovery import run_ecosystem_discovery
    out = await run_ecosystem_discovery()
    logger.info(f"ecosystem discovery: {out}")


async def _ecosystem_grace_sweep_job():
    """#471 — hourly grace sweep: every `pending` ecosystem proposal whose 48h
    grace has ended and was not vetoed goes LIVE (dynamic bucket row + member
    themes remapped E-UNASSIGNED → E-<new> + Telegram confirm + audit). The claim
    is a status-guarded UPDATE, so this and the boot catch-up sweep can both run
    and promote once. Returns None (see _ecosystem_discovery_job)."""
    from agents.market_intelligence.ecosystem_discovery import sweep_ecosystem_grace
    out = await sweep_ecosystem_grace()
    if out.get("promoted") or out.get("errors"):
        logger.info(f"ecosystem grace sweep: {out}")


async def _ecosystem_grace_sweep_boot():
    """Downtime catch-up: a container that was down across a grace-end promotes
    on boot instead of waiting up to an hour. Own try/except — a boot task must
    never take the process down."""
    try:
        from agents.market_intelligence.ecosystem_discovery import sweep_ecosystem_grace
        out = await sweep_ecosystem_grace()
        if out.get("promoted") or out.get("errors"):
            logger.info(f"ecosystem grace sweep (boot): {out}")
    except Exception as e:
        logger.warning(f"ecosystem grace sweep (boot) failed: {e}")


async def _chart_axis_shadow_weekly_digest_job():
    """#343 — Sunday push of the week's new chart-axis SHADOW deltas for OPERATOR labeling. RE-RENDERS
    each delta's chart from the audit row's ticker+alert_date (render is deterministic — no saved-PNG
    dependency, survives deploys) and sends it inline (Telegram sendPhoto) with the no-chart→with-chart
    caption + the with-chart rationale, plus the running delta count and days to the 7-31 backstop so
    the decision never arrives by surprise. Empty week → quiet (no Telegram). Read-only; the operator
    owns the label + the eventual promote/hold call (ADR 0011)."""
    from datetime import date as _date
    from agents.market_intelligence import chart_axis as ca
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.db import get_audit_log, get_chart_axis_shadow_delta_count
    from agents.market_intelligence.briefing import send_telegram_message, send_telegram_photo
    try:
        rows, total = await asyncio.gather(  # independent reads
            get_audit_log(event_type="chart_axis_shadow_delta", since_hours=168, limit=50),
            get_chart_axis_shadow_delta_count(_date.fromisoformat(_CHART_AXIS_SHADOW_START)),
        )
        days_left = (_date.fromisoformat(_CHART_AXIS_SHADOW_BACKSTOP) - et_today()).days
        if not rows:
            logger.info("chart-axis weekly digest: 0 new deltas — quiet")
            return
        head = (f"📈 *Chart-vision shadow — {len(rows)} new delta(s) to label* (#343)\n"
                f"Running N={total}/10 · decision by {_CHART_AXIS_SHADOW_BACKSTOP} "
                f"({days_left}d) — label each: did the chart move it the RIGHT way?\n"
                "(label when you can — the decision gate re-pulls every delta, nothing's lost.)")
        await send_telegram_message(head)
        for r in rows:
            try:
                d = json.loads(r.get("detail") or "{}")
            except (ValueError, TypeError):
                d = {}
            caption = (f"{d.get('ticker','?')} {d.get('alert_date','')}  "
                       f"our score's alert tier: {d.get('floor_tier')}\n"
                       f"no-chart={d.get('b_modal')} → +chart={d.get('c_modal')} "
                       f"({d.get('direction')})\n"
                       f"why(+chart): {(d.get('c_rationale') or '')[:300]}")
            ticker, ad = d.get("ticker"), d.get("alert_date")
            sent = False
            if ticker and ad:
                try:  # re-render the SAME point-in-time chart the judge saw (deterministic)
                    png, _ = await ca.render_prior_day_chart(ticker, _date.fromisoformat(ad))
                    if png:
                        sent = await send_telegram_photo(png, caption=caption,
                                                         filename=f"{ticker}_{ad}.png")
                except Exception as e:
                    logger.warning(f"chart-axis digest re-render {ticker}: {e}")
            if not sent:  # render unavailable — still surface the text so it's labelable
                await send_telegram_message(caption + "\n(chart re-render unavailable)")
    except Exception as e:
        logger.error(f"chart-axis weekly digest failed: {e}", exc_info=True)


async def _theme_round_trip_validator_job():
    """Run daily at 6:00 AM ET (Area 2, 2026-05-15).

    Defense-in-depth secondary catch for the class of bugs where an LLM-
    generated theme has most of its members stripped by validation soon
    after creation. Area 1's carryforward filter handles the "stale
    members persist" case; this catches the "brand new theme born bad"
    case — a theme created/modified on day D where ≥50% of its members
    were stripped within the next 3 days.

    Today's biotech case (had Area 1 been in place) wouldn't have caught
    the FIRST-day-of-cycle hallucination — only its persistence. This job
    closes that gap by firing immediately on the day the strip rate
    crosses 50%.

    Pure observability — no new schema, no LLM calls, no write authorities.
    SQL + audit event. Dedup by (theme_name, day) via audit-log presence so
    same theme doesn't re-alarm.

    Audit row only, no Telegram (operator 2026-10-13, "any action for these?"): the
    strips it counts have already happened — validation removed the misfit members and
    the rehome moved the rest — so the page asked him to review work already done. The
    `theme_high_strip_rate` rows feed the theme-birth quality reads (#655).
    """
    from agents.market_intelligence.db import get_pool, log_audit_event

    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            WITH recent_themes AS (
                SELECT
                    name,
                    theme_date,
                    tickers,
                    created_at,
                    array_length(tickers, 1) AS member_count
                FROM mi_themes
                WHERE created_at >= NOW() - INTERVAL '7 days'
            ),
            strips AS (
                SELECT theme_name, ticker, removed_at
                FROM mi_validation_cooldowns
                WHERE removed_at >= NOW() - INTERVAL '10 days'
            )
            SELECT
                t.name,
                t.theme_date,
                t.created_at,
                t.member_count,
                COUNT(DISTINCT s.ticker) FILTER (
                    WHERE s.ticker = ANY(t.tickers)
                      AND s.removed_at BETWEEN t.created_at
                                          AND t.created_at + INTERVAL '3 days'
                ) AS stripped_within_3d
            FROM recent_themes t
            LEFT JOIN strips s ON s.theme_name = t.name
            WHERE t.member_count >= 2
            GROUP BY t.name, t.theme_date, t.created_at, t.tickers, t.member_count
            HAVING COUNT(DISTINCT s.ticker) FILTER (
                       WHERE s.ticker = ANY(t.tickers)
                         AND s.removed_at BETWEEN t.created_at
                                             AND t.created_at + INTERVAL '3 days'
                   ) >= GREATEST(2, (t.member_count * 0.5)::int)
            ORDER BY t.created_at DESC
        """)
        # Dedup: skip if we've already alarmed for this (theme, theme_date)
        for row in rows:
            already = await conn.fetchval(
                """
                SELECT 1 FROM mi_audit_log
                WHERE event_type='theme_high_strip_rate'
                  AND summary LIKE $1
                  AND created_at > NOW() - INTERVAL '7 days'
                LIMIT 1
                """,
                f"%{row['name']}%{row['theme_date']}%",
            )
            if already:
                continue
            stripped = row["stripped_within_3d"]
            count = row["member_count"]
            pct = (stripped / count * 100) if count else 0
            summary = (
                f"'{row['name']}' ({row['theme_date']}): {stripped}/{count} members "
                f"stripped within 3d of creation ({pct:.0f}%)"
            )
            await log_audit_event(
                "theme_high_strip_rate",
                summary=summary,
                detail=(
                    f"theme={row['name']} theme_date={row['theme_date']} "
                    f"created_at={row['created_at']} "
                    f"member_count={count} stripped_within_3d={stripped} "
                    f"strip_pct={pct:.1f}"
                ),
            )
        logger.info(
            f"Theme round-trip validator: scanned 7d window, "
            f"{len(rows)} theme(s) flagged for ≥50% strip rate"
        )


async def _baseline_refresh_job():
    """Run at 2:00 AM ET daily. Recompute mi_metric_baselines from trailing 30d.

    Trimmed median + MAD per metric; respects mi_baseline_resets epochs so
    deploy/fix points correctly invalidate pre-fix history.
    """
    logger.info("Baseline refresh starting...")
    refreshed = 0
    try:
        from agents.market_intelligence.system_audit import run_baseline_refresh
        refreshed = await run_baseline_refresh()
        logger.info(f"Baseline refresh complete: {refreshed} metrics")
    except Exception as e:
        logger.error(f"Baseline refresh failed: {e}", exc_info=True)
        await notify_job_failure("baseline_refresh", str(e))
    return refreshed


async def _minute_volume_curves_refresh_job():
    """Run at 6:30 PM ET. Rebuild per-minute cumulative-volume baselines for
    the top-dollar-volume universe. Powers the RVOL@T pre-9:45 gate in
    `ep_detector` — a like-for-like comparison of today's minute-cumulative
    volume against the 20-day mean at the same clock-time, replacing the
    apples-to-oranges raw_vol/daily_ADV ratio for early-session entries.

    Slot: after 18:00 evening_briefing so its DB writes don't contend, well
    before midnight. Lookback ends at yesterday so we only baseline closed
    sessions. Polygon minute-bar fetch is gated by the global `_polygon_lock`
    so runtime scales linearly with universe size — ~500 tickers × ~0.2s
    courtesy delay ≈ 100s typical, +misfire_grace_time of 30 min for restart
    overlap. No Telegram on success; failures notify via job_failure path.
    """
    logger.info("Minute volume curves refresh starting...")
    try:
        from agents.market_intelligence.minute_volume import refresh_curves
        summary = await refresh_curves()
        logger.info(f"Minute volume curves refresh complete: {summary}")
        return int(summary.get("rows_written") or 0)
    except Exception as e:
        logger.error(f"Minute volume curves refresh failed: {e}", exc_info=True)
        await notify_job_failure("minute_volume_curves_refresh", str(e))
        return None


async def _post_validation_check_job():
    """Run Sat 8:00 AM ET. Recap Friday's theme validation run.

    Theme validation fans out Mon/Wed/Fri nightly. The 2026-04-22 session-2
    fix (semaphore + split exception handling) should route 429s to the
    `validation_rate_limited` bucket instead of mislabeling them as
    `validation_error`. This job confirms the fix is holding: it counts
    yesterday's validation_error / validation_rate_limited / anthropic_rate_limited /
    ticker_revalidated_out events and sends a single Telegram line. Silent when
    yesterday was zero-activity (e.g. the validation job didn't run).
    """
    logger.info("Post-validation check starting...")
    try:
        from agents.market_intelligence.collector import et_today
        # timedelta imported at module level per preflight [5d/5]

        yesterday = et_today() - timedelta(days=1)
        y_str = str(yesterday)
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT
                  COUNT(*) FILTER (WHERE event_type = 'validation_error')         AS errors,
                  COUNT(*) FILTER (WHERE event_type = 'validation_rate_limited')  AS rate_limited,
                  COUNT(*) FILTER (WHERE event_type = 'anthropic_rate_limited')   AS retries,
                  COUNT(*) FILTER (WHERE event_type = 'ticker_revalidated_out')   AS removals
                FROM mi_audit_log
                WHERE created_at >= ($1::date AT TIME ZONE 'America/New_York')
                  AND created_at <  (($1::date + INTERVAL '1 day')::date AT TIME ZONE 'America/New_York')
                """,
                yesterday,
            )
        errors = int(row["errors"] or 0)
        rate_limited = int(row["rate_limited"] or 0)
        retries = int(row["retries"] or 0)
        removals = int(row["removals"] or 0)

        if errors + rate_limited + retries + removals == 0:
            logger.info("Post-validation check: no validation activity yesterday")
            return

        if errors > 0:
            icon = "🔴"
            verdict = f"{errors} validation_error"
        elif rate_limited > 0:
            icon = "🟠"
            verdict = f"{rate_limited} rate-limited (fix working — correctly classified)"
        else:
            # Clean (alert noise row 7): recorded, not sent.
            await log_audit_event(
                "post_validation_clean",
                f"{y_str}: clean · retries: {retries} · removals: {removals}")
            return

        await send_telegram_message(
            f"{icon} *Post-validation check — {y_str}*\n"
            f"{verdict}\n"
            f"retries: {retries} · removals: {removals}"
        )
        logger.info("Post-validation check sent")
    except Exception as e:
        logger.error(f"Post-validation check failed: {e}")
        await notify_job_failure("post_validation_check", str(e))


async def _weekly_cleanup():
    """Run Sunday 2:00 AM ET. Purge old rows per retention policy."""
    logger.info("Weekly DB cleanup starting...")
    try:
        deleted = await purge_old_data()
        summary = "  ".join(f"{t.split('_',1)[1]}: -{n}" for t, n in deleted.items())
        await notify_job_success("weekly_cleanup", summary or "nothing to purge")
    except Exception as e:
        logger.error(f"Weekly cleanup failed: {e}")
        await notify_job_failure("weekly_cleanup", str(e))


async def _friday_watchlist_job():
    """Friday 6:00 PM ET. Curated weekly watchlist for chart-review. Stands down on a closed Friday
    (`/watchlist` still builds it on request)."""
    if await _stood_down_closed_day("friday_watchlist"):
        return
    from agents.market_intelligence.friday_watchlist import run_friday_watchlist
    logger.info("Friday watchlist starting...")
    try:
        result = await run_friday_watchlist(window_days=7, persist=True)
        await notify_job_success(
            "friday_watchlist",
            f"watchlist sent ({result['row_count']} tickers, delivered={result['delivered']})",
        )
        if result["delivered"] is False:
            await notify_job_failure("friday_watchlist", "the watchlist was built but NOT delivered")
    except Exception as e:
        logger.exception(f"Friday watchlist failed: {e}")
        await notify_job_failure("friday_watchlist", str(e))


async def _weekly_system_review_job():
    """Sunday 8:00 AM ET. Synthesize last 7 days of system metrics via Claude + Telegram digest."""
    from agents.market_intelligence.system_review import run_weekly_review
    logger.info("Weekly system review starting...")
    try:
        review = await run_weekly_review(window_days=7)
        suggestion_count = len(review.get("suggestions") or [])
        await notify_job_success(
            "weekly_system_review",
            f"review sent (regime={review.get('regime')}, suggestions={suggestion_count})",
        )
    except Exception as e:
        logger.exception(f"Weekly system review failed: {e}")
        await notify_job_failure("weekly_system_review", str(e))


async def _start_ep_scanning():
    """Kept for /status display. Scanning is controlled by cron window, not this flag."""
    logger.info("EP scan window open (7:00 AM ET)")


async def _stop_ep_scanning():
    """Kept for /status display. Scanning is controlled by cron window, not this flag."""
    logger.info("EP scan window closed (10:00 AM ET)")


async def _ep_scan_watchdog():
    """Run at 10:05 AM ET. Alert if scans failed to run. No alert for zero EPs (normal).

    Ground-truth check against `mi_job_runs` (NOT the in-process
    `_ep_scans_completed_today` counter). 2026-05-28 false-positive
    incident: container restarted at 10:04:31 ET (29s before watchdog),
    in-process counter reset to 0 on module reload while morning scans
    had all run successfully in the prior container — same bug class
    as the IBM cascade `sync_positions` mass-close (#137 fix pattern).
    """
    from agents.market_intelligence.collector import _ET
    now = datetime.now(_ET)
    if now.weekday() >= 5:
        return
    market_status = get_market_status(now.date())
    if not market_status.is_trading_day:
        logger.info(f"EP scan watchdog: skipping — {market_status.reason}")
        return
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            scan_count = await conn.fetchval(
                """SELECT COUNT(*) FROM mi_job_runs
                   WHERE job_id = 'ep_scan'
                     AND status = 'success'
                     AND (started_at AT TIME ZONE 'America/New_York')::date = $1""",
                now.date(),
            ) or 0
            if scan_count == 0:
                logger.warning("EP scan watchdog: NO scans completed today!")
                await send_telegram_message(
                    "⚠️ *EP Scan Watchdog*\n"
                    "No EP scan completed today. The scanner may have failed or "
                    "the container restarted after the scan window.\n"
                    "Run manually: tell Apollo \"run EP scan\""
                )
            else:
                alert_count = await conn.fetchval(
                    "SELECT COUNT(*) FROM mi_ep_alerts WHERE alert_date = $1",
                    now.date(),
                )
                logger.info(f"EP scan watchdog: {scan_count} scans ran, {alert_count} alerts — OK")

                # #210 Wave A/B verify + #211 daily KPI seed: confirm the catalyst
                # corpus path emitted source-provenance, and record the unknown-rate
                # (graded strong/gc with NO direct source). Telegram ONLY on the
                # broken case (alerts graded but zero provenance = path silently
                # dead — the #173 silent-death class); the healthy summary is an
                # audit row only (alert-vs-audit discipline). DB-sourced, no module
                # state (feedback-scheduler-aggregators-db-sourced).
                try:
                    prov_rows = await conn.fetch(
                        "SELECT detail FROM mi_audit_log "
                        "WHERE event_type = 'ep_catalyst_provenance' AND created_at >= $1",
                        now.replace(hour=0, minute=0, second=0, microsecond=0),
                    )
                    n_prov = len(prov_rows)
                    n_direct = n_unknown = 0
                    by_class: dict[str, int] = {}
                    for r in prov_rows:
                        try:
                            d = json.loads(r["detail"] or "{}")
                        except (ValueError, TypeError):
                            continue
                        if d.get("has_direct_source"):
                            n_direct += 1
                        elif d.get("catalyst_quality") in ("strong", "game_changer"):
                            n_unknown += 1
                        for cls in (d.get("sources") or {}):
                            by_class[cls] = by_class.get(cls, 0) + 1
                    if alert_count and n_prov == 0:
                        await send_telegram_message(
                            "🔴 *EP Catalyst Provenance*\n"
                            f"{alert_count} EP alert(s) today but 0 provenance rows — the "
                            "#210 Benzinga/grade-corpus path may not be firing. Check the "
                            "`ep_catalyst_provenance` audit + EP scan logs."
                        )
                    else:
                        await log_audit_event(
                            "ep_provenance_daily",
                            f"{n_prov} graded · {n_direct} direct · {n_unknown} unknown(strong/gc,no-direct)",
                            json.dumps({
                                "date": now.date().isoformat(),
                                "graded": n_prov, "direct_sourced": n_direct,
                                "unknown_cohort": n_unknown, "by_source_class": by_class,
                            }),
                        )
                        logger.info(f"EP provenance: {n_prov} graded, {n_direct} direct, "
                                    f"{n_unknown} unknown, classes={by_class}")
                except Exception as _pe:
                    logger.warning(f"EP provenance check skipped: {_pe}")
    except Exception as e:
        logger.error(f"EP scan watchdog failed: {e}")


async def _9m_scan_job() -> None:
    """Run every 5 min, 9:30 AM – 4:00 PM ET. Detect 9M EP volume events.

    ⛔ GATED ON THE STRATEGY FLAG since 2026-09-08. `mi_strategies.9m_day2` has been
    phase='deprecated', enabled=false for weeks and the operator has ruled repeatedly
    that "9M is GONE — stop raising it", yet this job kept scanning every five minutes
    and writing mi_9m_ep_alerts (17 rows on 2026-09-08). That surfaced as an L2 anomaly
    that PAGED him about a lane which cannot place an order.

    The defect was structural, not specific to 9M: a detector ignoring its own
    strategy's master switch. `should_run` is the sanctioned gate for exactly this
    (same lever flag_detector uses) and it fails OPEN for an unregistered strategy, so
    nothing else changes behaviour. Re-enabling `9m_day2` revives the scan by itself —
    the switch is data, not this code. Sibling precedent: the 9M Day-2 ORB job was
    REMOVED outright on 2026-08-02 (#515); gating rather than deleting keeps the lane
    replayable and reversible.
    """
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.strategies.registry import should_run
    today = et_today()
    if not get_market_status(today).is_trading_day:
        return
    if not await should_run("9m_day2"):
        return  # deprecated lane — no scan, no rows, no page
    try:
        from agents.market_intelligence.ninem_detector import run_9m_scan
        alerts = await run_9m_scan()
        if alerts:
            logger.info(f"9M scan: {len(alerts)} new alert(s)")
    except Exception as e:
        import traceback
        logger.error(f"9M EP scan error: {e}\n{traceback.format_exc()}")
        await notify_job_failure("9m_scan", str(e))


# 9M Day 2 ORB job REMOVED 2026-08-02 (#515, operator: "9m day2 is dead and needs to be gone
# period"). The 9M CHARACTER detection stays — only the Day-2 ENTRY strategy is retired.


async def _unified_allocator_shadow_job() -> None:
    """Cross-strategy allocator (#31) Phase 1A — shadow.

    Runs at 09:28 ET (#312 Step A, 2026-10-10 — operator-signed 2026-09-14),
    BEFORE the 09:31 ORB submits, so the ranking is taken against the
    pre-entry book. The queue (`mi_pending_allocations`) is filled by the EP
    scan that runs every 5 min from 07:00 ET (`enqueue_pending_allocation`,
    HIGH + MODERATE tiers); the 09:31 `ep_scan_open` upgrades land AFTER this
    ranking by design — that is the cost he signed ("A, then B if this becomes
    necessary"; the Step B bar is in the SSoT). Drains today's queue, scores
    each candidate via cross_strategy_allocator.run_shadow_allocation, marks
    shadow_rank + shadow_allocated, emits `unified_allocation_decided` audit.

    Does NOT submit. It ran at 09:35 from 2026-05-08 to 2026-10-10, four
    minutes AFTER the entries it was ranking, which double-counted 6 of the 7
    winners that ever filled (docs/analysis/unified_allocator_phase_1b_2026-09-14.md
    §2). SSoT: docs/architecture/cross_strategy_allocator.md.
    """
    from agents.market_intelligence.collector import et_today
    today = et_today()
    if not get_market_status(today).is_trading_day:
        return
    try:
        from agents.market_intelligence.cross_strategy_allocator import run_shadow_allocation
        result = await run_shadow_allocation(today)
        logger.info(
            f"unified_allocator_shadow: {result['n_winners']}/{result['n_candidates']} "
            f"winners (slots={result.get('slots', 0)}); top_picks={result['top_picks']}"
        )
    except Exception as e:
        import traceback
        logger.error(f"unified_allocator_shadow error: {e}\n{traceback.format_exc()}")
        await notify_job_failure("unified_allocator_shadow", str(e))


async def check_missed_jobs() -> None:
    """
    On startup, send any briefings that were missed while the machine was off.

    Catch-up windows (ET):
    - Morning briefing:  09:00 – 12:00  (fires if missed and we start in that window)
    - Nightly data pull: 17:00 – 18:00  (fires if missed and we start in that window)
    - Evening briefing:  18:00 – 23:59  (fires if missed and we start in that window)

    Each job is only caught up once per day (guarded by mi_job_log).
    Weekdays only.
    """
    from agents.market_intelligence.collector import _ET
    now = datetime.now(_ET)

    if now.weekday() >= 5:  # Saturday / Sunday
        return

    market_status = get_market_status(now.date())
    if not market_status.is_trading_day:
        logger.info(f"check_missed_jobs: skipping catch-up — {market_status.reason}")
        return

    hour = now.hour

    # Morning briefing: 9 AM – noon ET
    if 9 <= hour < 12:
        if not await job_ran_today(JOB_MORNING_BRIEFING):
            logger.info("Catch-up: sending missed morning briefing")
            await send_telegram_message("_(Missed briefing — sending now)_")
            await _morning_briefing_job()

    # Nightly data pull: 5:00 PM – 6 PM ET
    if hour == 17:
        if not await job_ran_today(JOB_NIGHTLY_DATA_PULL):
            logger.info("Catch-up: running missed nightly data pull")
            await _nightly_data_pull()

    # Evening briefing: 6 PM – midnight ET
    if 18 <= hour < 24:
        # Check both jobs concurrently before deciding what to run
        data_ran, brief_ran = await asyncio.gather(
            job_ran_today(JOB_NIGHTLY_DATA_PULL),
            job_ran_today(JOB_EVENING_BRIEFING),
        )
        if not data_ran:
            logger.info("Catch-up: running missed nightly data pull before evening briefing")
            await _nightly_data_pull()
        if not brief_ran:
            logger.info("Catch-up: sending missed evening briefing")
            await send_telegram_message("_(Missed briefing — sending now)_")
            await _evening_briefing_job()


async def _hud_refresh_job() -> None:
    """Edit the pinned HUD message in-place with fresh data (market hours only)."""
    from agents.market_intelligence.db import get_hud_state, set_hud_state
    from agents.market_intelligence.briefing import edit_telegram_message
    from agents.market_intelligence.agent import _build_hud_text

    chat_id_str = await get_hud_state("hud_chat_id")
    message_id_str = await get_hud_state("hud_message_id")
    if not chat_id_str or not message_id_str:
        return

    try:
        text = await _build_hud_text()
        ok = await edit_telegram_message(int(chat_id_str), int(message_id_str), text)
        if not ok:
            # Message was deleted — clear stored IDs so next /hud command re-pins
            await set_hud_state("hud_chat_id", "")
            await set_hud_state("hud_message_id", "")
    except Exception as e:
        logger.error(f"HUD refresh failed: {e}", exc_info=True)


async def _emit_boot_audit_marker() -> None:
    """Emit `account_mode_active` audit event on scheduler startup.

    Forensic anchor for live $ migration: any later ambiguity about which
    Alpaca account a `mi_live_trades` row was written against can be resolved
    by walking back to the nearest preceding boot marker. Records the
    resolved env (alpaca_paper, live_trading_enabled), the broker-reported
    equity, and the derived account mode label. Equity fetch is best-effort —
    Alpaca outages or missing keys must not block startup.
    """
    import os
    from agents.market_intelligence.constants import current_account_mode
    paper_env = os.environ.get("ALPACA_PAPER", "true")
    live_env = os.environ.get("LIVE_TRADING_ENABLED", "false")
    mode = current_account_mode()

    # Equity comes from the broker (creds live in the execution role). Skip the
    # call entirely in the intelligence role — no creds, and the boot marker is
    # forensic-only (#256 W2 seam item 2: was a non-fatal fetch_failed degrade).
    from agents.market_intelligence.constants import runs_execution_jobs
    equity_str = "unknown"
    if not runs_execution_jobs():
        equity_str = "n/a (intelligence role — no broker creds)"
    else:
        try:
            from agents.market_intelligence.broker import alpaca_client as alpaca  # exec-boundary-ok: moves-with-job (W2)
            account = await alpaca.get_account()
            equity_str = f"${float(account.get('equity', 0)):,.2f}"
        except Exception as e:
            logger.warning(f"Boot marker: equity fetch failed (non-fatal): {e}")
            equity_str = f"fetch_failed: {str(e)[:80]}"

    summary = f"mode={mode} equity={equity_str}"
    detail = (
        f"alpaca_paper_env={paper_env} live_trading_enabled_env={live_env} "
        f"equity={equity_str}"
    )
    try:
        await log_audit_event("account_mode_active", summary, detail)
        logger.info(f"Boot marker: {summary} | {detail}")
    except Exception as e:
        logger.error(f"Boot marker audit write failed: {e}", exc_info=True)


_REAP_REASON = (
    "process restarted mid-run — row was still 'running' at boot of a new "
    "process; outcome unknown (work may have completed), check the job's "
    "output table directly"
)


async def _reap_stale_running_runs(boot_time: datetime) -> None:
    """Mark any mi_job_runs row still status='running' from BEFORE this
    process started as 'interrupted' (#528).

    Was gated on `started_at < NOW() - INTERVAL '2 hours'` (an arbitrary hang
    heuristic) since 2026-05-03 — the exact bug #528 found: `nightly_data_pull`
    id=118746 (started 17:00 ET, killed by a 17:07 deploy) sat 'running' for
    DAYS because nothing restarted market-agent again within a window that
    would age it past 2h before ANOTHER boot could reap it. This process has
    not fired a single job at the point this task runs (`boot_time` is
    captured before any `add_job()` call, let alone `_scheduler.start()`), so
    ANY 'running' row with `started_at < boot_time` is unambiguously orphaned
    from a PRIOR process — no time-based guess needed, and the row gets
    caught on the VERY NEXT boot instead of possibly never.

    ⚠ Role-scoped (#256 W2 split): `apollo-execution` and `apollo-market`
    (intelligence) are SEPARATE containers sharing this table. An execution
    restart must never reap an intelligence job that is genuinely still
    running in the OTHER, un-restarted container (and vice versa) — that
    would be a false 'interrupted' on a live job. `combined` (single-process/
    dev) sweeps every job_id, matching pre-split behavior.

    Deliberately does NOT guess whether the work finished — #528 found a case
    where it had (12,293 mi_daily_closes rows written that same evening) — so
    the marker says 'interrupted', never 'aborted'/'failed'/'success'. A real
    hang inside a still-alive process is a DIFFERENT problem this sweep
    cannot see (it only runs once, at boot); that stays a live investigation,
    not a silent reclassification.

    Surfaces two ways when (and only when) rows are actually reaped — a
    normal shutdown between jobs matches zero rows and produces NOTHING:
    the durable `stale_runs_reaped` audit event, and a direct Telegram via
    `notify_owner` (not `notify_job_failure` — that renders "Scheduled job
    failed", which is exactly the claim #528 says not to make).
    """
    from agents.market_intelligence.constants import SERVICE_ROLE
    args: list = [boot_time, _REAP_REASON]
    if SERVICE_ROLE == "execution":
        scope_clause = "AND job_id = ANY($3::text[])"
        args.append(sorted(EXECUTION_OWNED_JOB_IDS))
    elif SERVICE_ROLE == "intelligence":
        scope_clause = "AND NOT (job_id = ANY($3::text[]))"
        args.append(sorted(EXECUTION_OWNED_JOB_IDS))
    else:  # combined — single process owns every job, sweep all (pre-split behavior)
        scope_clause = ""
    sql = f"""
        UPDATE mi_job_runs
           SET status='interrupted',
               finished_at=NOW(),
               error_message=$2
         WHERE status='running' AND started_at < $1 {scope_clause}
     RETURNING job_id, started_at
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, *args)
        if rows:
            detail = ", ".join(f"{r['job_id']}@{r['started_at']:%Y-%m-%d %H:%M}Z" for r in rows)
            await log_audit_event("stale_runs_reaped", f"reaped {len(rows)} interrupted row(s): {detail}")
            logger.warning(f"Reaped {len(rows)} stale mi_job_runs row(s) as interrupted: {detail}")
            try:
                await notify_owner(
                    f"🔶 *{len(rows)} job run(s) marked interrupted*\n"
                    f"Still showing 'running' at startup — the prior process died mid-run "
                    f"(deploy/restart). Outcome unknown, not a confirmed failure; the work "
                    f"may have completed — check the output table if it matters.\n{detail}"
                )
            except Exception as e:
                logger.warning(f"Stale-run reap: notify failed (non-fatal): {e}")
    except Exception as e:
        logger.error(f"Stale-run reap failed: {e}", exc_info=True)


# ── #672: the nightly pull carries a HARD CAP ────────────────────────────────
# 45 minutes = 2.5x its worst NORMAL run. Measured, not guessed: over the eight
# weekdays before the incident `nightly_data_pull` took 740-1,070 s (12-18 min).
# On 2026-09-18 it ran 26,192 s — 7.3 HOURS — and only stopped because a deploy
# restarted the container. Nothing in the job had a timeout, and `pool.acquire()`
# has none either, so the hang was unbounded by construction.
#
# ⚠ WHY THE CAP IS ON THE JOB AND NOT ON THE POOL. The obvious fix — a
# `command_timeout` on `asyncpg.create_pool` — is NOT taken here and must not be
# taken without the operator's sign-off: `db.py` builds ONE pool and it serves the
# ORDER PATH as well as the nightly, so a global query timeout turns a slow query
# during a 9:31 ORB entry into a FAILED ENTRY. That is trade-state behaviour, not
# plumbing. Capping this job touches nothing any other caller does.
#
# Cancelling mid-run leaves partial work, and the alert says so rather than
# claiming a clean failure — same honesty rule as the stale-run reaper: state
# what is known (it was cut off), never what is merely convenient (that it
# failed, or that it finished).
_NIGHTLY_PULL_MAX_S = 45 * 60


async def _nightly_data_pull_bounded():
    """`_nightly_data_pull` with a hard ceiling, raising a TimeoutError that CARRIES the
    operator-facing explanation.

    ⚠ IT DELIBERATELY SENDS NOTHING ITSELF (corrected on simplify review 2026-09-19). The
    first version wrote its own `log_audit_event` and its own `notify_owner` and THEN
    re-raised — but this is registered through `audit_wrap`, and `audit_run`'s
    `except Exception` already calls `record_job_failure`, which writes a JOB_FAILED_ERROR
    row and pages. So one timeout produced TWO audit rows and TWO Telegrams for the same
    event, with the operator-facing wording living in two places that could drift. Both
    pages were silent (`nightly_data_pull` is not in `LOUD_FAILURE_JOBS` and `notify_owner`
    defaults to silent), so the duplicate bought nothing at all.

    The message now travels ON the exception, which is the one path that reaches every
    surface at its own budget: `mi_job_runs.error_message` keeps 500 chars (the full text,
    durable), the audit row 300, and `notify_job_failure` renders 200 — so the FIRST 200
    CHARACTERS have to carry the actionable part, and they are ordered that way on purpose.
    Pinned in tests/test_672_missed_jobs_and_pull_cap.py.
    """
    try:
        return await asyncio.wait_for(_nightly_data_pull(), timeout=_NIGHTLY_PULL_MAX_S)
    except asyncio.TimeoutError:
        mins = _NIGHTLY_PULL_MAX_S // 60
        # Front-loaded: what it is, then what to DO, then the history. The Telegram cuts at 200.
        msg = (f"nightly_data_pull CANCELLED at the {mins}-minute ceiling (#672). Outcome is "
               f"PARTIAL and unknown — check the output tables; do not assume it failed OR "
               f"finished. Normal runs are 12-18 min; on 2026-09-18 an uncapped hang held it "
               f"7.3 h and took 23 downstream jobs with it.")
        logger.error(msg)
        raise asyncio.TimeoutError(msg)


# ── #672: a SKIPPED nightly job must be LOUD ─────────────────────────────────
# WHY THIS EXISTS, in one sentence: on 2026-09-18 twenty-three nightly jobs did
# not run — the evening briefing among them — and NOTHING said so. Nobody knew
# until the gap was found by hand the next morning.
#
# What actually happened: `nightly_data_pull` deadlocked (a nested pool.acquire,
# fixed separately) and held the loop past every queued job's
# `misfire_grace_time`. APScheduler then did the correct thing — it SKIPPED them
# and emitted EVENT_JOB_MISSED for each. Nothing was listening. The scheduler had
# no listeners at all.
#
# ⚠ A skipped job is INVISIBLE in a way a failed one is not: `audit_wrap` only
# records a run that STARTED, so a job that never starts writes no row anywhere.
# `mi_job_runs` could only reconstruct 09-18 at all because the hung pull had
# opened its own row first. The other 23 left no trace.
#
# DEBOUNCED ON PURPOSE. Friday's shape is a BURST — one stall skips a whole
# chain — so alerting per job would have sent 23 Telegrams in under an hour,
# which is how an alert trains you to ignore it. One flush, one message, every
# job named. The DB rows are written for all of them regardless: the record must
# be complete even when the notification is summarised.
_MISSED_FLUSH_DELAY_S = 60
_missed_buffer: "list[tuple[str, datetime]]" = []
_missed_flush_task: "asyncio.Task | None" = None
_missed_loop = None          # captured at start_scheduler(); listeners are sync


def _on_job_missed(event) -> None:
    """APScheduler EVENT_JOB_MISSED listener. SYNC, and it MUST NEVER RAISE —
    an exception here propagates into the scheduler's own dispatch loop, which
    would turn a reporting gap into an outage. Everything is inside try."""
    global _missed_flush_task
    try:
        _missed_buffer.append((event.job_id, event.scheduled_run_time))
        logger.warning(
            f"job MISSED (misfire): {event.job_id} scheduled for "
            f"{event.scheduled_run_time} — never ran")
        if _missed_loop is None:
            # Never silent: this branch means the flush path is dead, and the whole
            # point of #672 is that a gap announces itself.
            logger.error("missed job recorded in-memory only — no event loop bound, "
                         "so nothing will reach mi_job_runs or Telegram (#672).")
            return
        if _missed_flush_task is None or _missed_flush_task.done():
            _missed_flush_task = _missed_loop.create_task(_flush_missed_jobs())
    except Exception as e:               # loud-ok: never let a listener break dispatch
        logger.error(f"missed-job listener failed (non-fatal): {e}", exc_info=True)


async def _flush_missed_jobs() -> None:
    """Record every buffered miss in `mi_job_runs` + `mi_audit_log`, then send ONE
    Telegram naming all of them. Waits `_MISSED_FLUSH_DELAY_S` first so a burst
    coalesces into a single message."""
    from agents.market_intelligence.db import get_pool, log_audit_event
    try:
        await asyncio.sleep(_MISSED_FLUSH_DELAY_S)
        batch, _missed_buffer[:] = list(_missed_buffer), []
        if not batch:
            return
        detail = ", ".join(
            f"{jid}@{when:%H:%M}" if hasattr(when, "strftime") else str(jid)
            for jid, when in batch)
        try:
            pool = await get_pool()
            async with pool.acquire() as conn:
                await conn.executemany(
                    """INSERT INTO mi_job_runs
                           (job_id, started_at, finished_at, status, error_message, scheduled_for)
                       VALUES ($1, $2, NOW(), 'missed', $3, $2)""",
                    [(jid, when,
                      "never ran — APScheduler misfire (the scheduler was busy past this "
                      "job's misfire_grace_time). #672")
                     for jid, when in batch])
        except Exception as e:           # loud-ok: the Telegram still goes out below
            logger.error(f"missed-job rows not written (alert still sent): {e}", exc_info=True)
        await log_audit_event(
            "jobs_missed",
            f"{len(batch)} scheduled job(s) never ran: {detail}")
        try:
            await notify_owner(
                f"🔴 *{len(batch)} scheduled job(s) never ran*\n"
                f"They were SKIPPED, not failed — the scheduler was still busy when their "
                f"start time passed, so APScheduler dropped them (misfire). The recovery sweep "
                f"re-runs what it can (date pinned to the slot) and reports separately.\n{detail}")
        except Exception as e:
            logger.warning(f"missed-job notify failed (non-fatal): {e}")
        # #672: recording a miss is not the fix — re-running it is. Same sweep as boot/periodic.
        _kick_recovery_sweep("missed")
    except asyncio.CancelledError:
        raise
    except Exception as e:               # loud-ok
        logger.error(f"missed-job flush failed: {e}", exc_info=True)


# ── #672: a MISSED job is RE-RUN, not just recorded ──────────────────────────
# The listener above only sees a miss the RUNNING scheduler notices. It cannot see the shape
# 09-18 actually had: jobs dispatched on time, blocked on the pool before their start row,
# killed by the restart, and FORGOTTEN AT BOOT — APScheduler's in-memory store emits no
# EVENT_JOB_MISSED for a slot that is already past when it starts (measured: `events at
# boot: []`). The ledger is the only witness that survives a restart, so the sweep in
# job_recovery.py derives the gap set FROM THE LEDGER and re-runs it with the date pinned.
# Three triggers, one function: boot (the 09-18 shape), every 30 minutes (a stall that ended
# without a restart), and right after the listener records a burst.
_RECOVERY_BOOT_DELAY_S = 120        # let initialize_schema + the stale-run reaper land first


async def _run_recovery_sweep(reason: str) -> dict:
    from agents.market_intelligence.job_recovery import run_recovery_sweep
    if _scheduler is None:
        return {"reason": reason, "skipped": "no scheduler"}
    return await run_recovery_sweep(_scheduler, EXECUTION_OWNED_JOB_IDS, reason=reason, boot_at=_boot_at)


async def _missed_job_recovery_job():
    """Every 30 min (intelligence role). Nothing to do → nothing said."""
    return await _run_recovery_sweep("periodic")


async def _recovery_sweep_boot():
    """Boot catch-up: the one trigger that covers a restart. Own try/except — a boot task must
    never take the process down."""
    try:
        await asyncio.sleep(_RECOVERY_BOOT_DELAY_S)
        out = await _run_recovery_sweep("boot")
        logger.info(f"recovery sweep (boot): eligible={out.get('eligible')} "
                    f"gaps={sum(1 for d in out.get('plan', []) if d.kind == 'gap')} ran={len(out.get('ran', []))}")
    except Exception as e:                           # loud-ok
        logger.error(f"recovery sweep (boot) failed: {e}", exc_info=True)


async def _run_recovery_sweep_guarded(reason: str) -> None:
    """A kicked task has nobody awaiting it: an exception (a starved pool inside fetch_ledger) would
    vanish into the loop's default handler. Log it as the failure it is."""
    try:
        await _run_recovery_sweep(reason)
    except Exception as e:                           # loud-ok: nothing awaits this task
        logger.error(f"recovery sweep ({reason}) failed: {e}", exc_info=True)


def _kick_recovery_sweep(reason: str) -> None:
    """Fire-and-forget from a place that cannot await (the flush is one; tests another)."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.error(f"recovery sweep ({reason}) not started — no running loop (#672)")
        return
    loop.create_task(_run_recovery_sweep_guarded(reason))


# ── Telegram polling-bot health watchdog (#153) ──────────────────────────────
# The orchestrator's PTB long-poll loop can wedge on a persistent NetworkError
# and silently stop receiving updates (the 2026-05-22→05-29 7-day outage). The
# orchestrator writes a Redis heartbeat (apollo:telegram:poll_heartbeat) on each
# successful get_updates. This watchdog runs in the MARKET-AGENT — a separate
# container, so it survives an orchestrator poll-wedge — and alarms if the
# heartbeat goes stale. Missing key = not polling / pre-boot (never alarm);
# stale key = poll loop died (alarm). Detection latency drops from days to mins.
_TG_POLL_HEARTBEAT_KEY = "apollo:telegram:poll_heartbeat"
_TG_POLL_ALERT_KEY = "apollo:telegram:poll_watchdog_alerted"
_TG_POLL_STALE_SECONDS = 300       # ≈30 missed ~10s polls — unambiguous
_TG_POLL_ALERT_COOLDOWN = 1800     # ≤1 Telegram + audit per 30 min during outage
_tg_watchdog_redis = None


async def _telegram_poll_watchdog_job():
    """Alarm if the orchestrator's Telegram poll heartbeat is stale (#153).
    Alerts via sendMessage — a different Bot API call than the wedged
    getUpdates, on the market-agent's own network path, so it gets through —
    plus a durable audit row as backstop if the whole Telegram path is down."""
    global _tg_watchdog_redis
    try:
        import time
        if _tg_watchdog_redis is None:
            import redis.asyncio as _redis
            from shared.secrets import get_secrets
            _tg_watchdog_redis = _redis.from_url(
                get_secrets().redis_url, decode_responses=True,
            )
        r = _tg_watchdog_redis
        raw = await r.get(_TG_POLL_HEARTBEAT_KEY)
        if raw is None:
            return  # not polling / pre-boot — never alarm on a missing key
        age = int(time.time()) - int(raw)
        if age <= _TG_POLL_STALE_SECONDS:
            await r.delete(_TG_POLL_ALERT_KEY)  # healthy → reset dedup for next outage
            return
        if await r.get(_TG_POLL_ALERT_KEY):
            return  # already alerted this outage (cooldown active)
        await log_audit_event(
            "telegram_poll_stale",
            f"Telegram poll heartbeat stale {age}s (>{_TG_POLL_STALE_SECONDS}s) — "
            f"bot may have silently stopped receiving",
            json.dumps({"age_seconds": age, "stale_threshold": _TG_POLL_STALE_SECONDS}),
        )
        await send_telegram_message(
            f"🚨 *Telegram bot health alert*\n"
            f"Polling heartbeat is *{age // 60}m {age % 60}s* stale — the bot may have "
            f"silently stopped receiving messages (the 7-day-outage class).\n\n"
            f"If commands/alerts aren't flowing, restart `apollo-orchestrator`."
        )
        await r.set(_TG_POLL_ALERT_KEY, int(time.time()), ex=_TG_POLL_ALERT_COOLDOWN)
    except Exception as e:
        logger.warning(f"telegram poll watchdog error: {e}")


async def _cot_minutes_archive_job():
    """Weekly (Sat 10:00 ET) save of 1-minute futures bars for the COT family. Read-only; no money path.
    SSoT: docs/setups/cot_family.md."""
    from agents.market_intelligence import cot_minutes_archive
    return await cot_minutes_archive.run_scheduled()


async def _cot_weekly_job():
    """Fri 17:40 + 18:40 ET — COT family live alerts (`cot_family.py`): the new CFTC report -> the rebuilt index ->
    this week's set ups, the markets that left / reached neutral and the Friday-confirmation alerts, in ONE
    paper-chat message per report week (the second slot is a no-op once the first has sent). No order path.
    Imported INSIDE the function: `scheduler.py` is on the execution image's module list. SSoT:
    docs/setups/cot_family.md §Live alerts."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence import cot_family
    res = await cot_family.run_weekly(et_today())
    logger.info(f"cot weekly: report {res['report_date']} - {res['status']}")


async def _cot_daily_job():
    """Mon-Fri 17:15 ET — COT family live alerts (`cot_family.py`): for every market set up in the COT week known
    BEFORE today, today's futures bar against feed A (a news day closing against the crowd; peers closing the
    crowd's way). ONE paper-chat message only when there is an alert; ONE audit row every run. No order path. The
    date comes from `et_today()` (the #672 recovery pin reaches it)."""
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence import cot_family
    res = await cot_family.run_daily(et_today())
    logger.info(f"cot daily: {res['status']}, alerts {res['alerts']}, sent {res['sent']}")


async def _breadth_live_refresh_job():
    """Every 15 min, 09:45-16:00 ET on trading days (#723). Recounts the Market Breadth page's TODAY
    numbers (new highs / lows, advances / declines, group + theme 1-day returns) from real-time
    Alpaca SIP snapshots against the nightly reference and writes ONE JSON file under /app/logs,
    which the host's push_breadth_live.sh cron publishes to portfolio-app2's `live-breadth` branch.
    The cron slot (hour 9-16, */15) fires wider than the window; the window, the trading-day check,
    the stale-reference refusal and the page-after-three-straight-failures rule all live in
    `breadth_live.run_scheduled`. Display only — no money path. SSoT: docs/architecture/market_breadth_snapshot.md."""
    from agents.market_intelligence import breadth_live
    return await breadth_live.run_scheduled()


def start_scheduler() -> AsyncIOScheduler:
    global _scheduler, _boot_at
    _scheduler = AsyncIOScheduler(timezone="America/New_York")
    _boot_at = datetime.now(_ET)       # #312: every job below is first registered NOW, before any slot of today can fire

    # Reap stale 'running' rows from prior process kills before any new job fires.
    # boot_time captured HERE — before add_job()/_scheduler.start() below — is
    # the provable "this process has not run a job yet" cutoff (#528).
    asyncio.create_task(_reap_stale_running_runs(datetime.now(_ET)))

    # Boot marker: forensic anchor for paper/live $ mode at process start.
    asyncio.create_task(_emit_boot_audit_marker())

    # #509 model auto-resolution: record what every LLM role is EFFECTIVELY
    # running this boot (traceability — "what was the judge running on date X").
    # Intelligence/combined role only internally guarded inside the function
    # (runs_intelligence_jobs()) — the execution container shares the DB/
    # registry and would otherwise double-write.
    from agents.market_intelligence.model_resolution import record_boot_resolution
    asyncio.create_task(record_boot_resolution())

    # #471 ADR 0032 Phase 3 — grace-sweep downtime catch-up (intelligence role only;
    # the execution container shares the DB and would otherwise double-run it).
    from agents.market_intelligence.constants import runs_intelligence_jobs
    if runs_intelligence_jobs():
        asyncio.create_task(_ecosystem_grace_sweep_boot())
        # #672 — boot catch-up of every daily intelligence job that should have run and did not.
        asyncio.create_task(_recovery_sweep_boot())

    # #672 — the periodic half of the recovery sweep. NOT itself daily (hour is `*`), so it is
    # excluded from its own population; a job in flight at a pass is skipped, so a pass landing
    # on a real slot is harmless. Intelligence-owned; the partition removes it on execution.
    _scheduler.add_job(
        audit_wrap(_missed_job_recovery_job, "missed_job_recovery"),
        CronTrigger(minute="20,50", timezone="America/New_York"),
        id="missed_job_recovery",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # Data pull: 5:00 PM ET (30 min after tape settles), Mon-Fri.
    # expected_min_rows recalibrated 5000→3500 (#263, 2026-06-10), then
    # 3500→2200 (2026-07-02): #286 (dd4eeb4, 6/15, operator-signed) added the
    # $10M/day liquidity floor which INTENTIONALLY shrank the scored universe
    # 3,888–4,008 → 2,467–2,530 (9 runs observed) — the stale 3500 floor had
    # the job stuck on empty_result every market day since, a permanently-red
    # dead signal (the second instance of this class after #263; #340's
    # delta-vs-trailing-median design is the durable fix — this is evidence).
    # 2200 ≈ 10% below the new observed band floor: still catches a genuine
    # universe/writer drop without alarming on the steady state.
    _scheduler.add_job(
        audit_wrap(_nightly_data_pull_bounded, JOB_NIGHTLY_DATA_PULL, expected_min_rows=2200),  # #672: hard 45-min cap
        CronTrigger(hour=17, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id=JOB_NIGHTLY_DATA_PULL,
        replace_existing=True,
    )

    # FAMILY B — gap-anchored anticipation readiness + 3b (SHADOW) — PAUSED 2026-06-16 (ADR-0013).
    # Root cause (root-caused 2026-06-16): the universe seed `get_anticipation_gap_seeds`
    # hard-gates on a +40% one-day gap (`close >= 1.40*prev_close`) reverse-engineered from
    # ONE stock (MNTS), never the operator's methodology, never sign-off-surfaced. Both jobs
    # write `mi_anticipation_lifecycle` off that phantom universe nightly, contaminating the
    # shadow telemetry. The matched pair is UN-REGISTERED to stop active contamination. The
    # gap-anchored machine (`replay`/`evaluate_candidate` + `mi_anticipation_lifecycle`) now
    # belongs to FAMILY B / #297 (delayed-EP rework) to reclaim — it is NOT the
    # Family-A consolidation rebuild. Its phantom rows are #297's to archive/clean (decoupled
    # from this Phase 1, per advisor 6/17). IDs remain in INTELLIGENCE_OWNED_JOB_IDS
    # (classified-but-unregistered is harmless) so #297 re-registration is a one-block uncomment.
    #   _scheduler.add_job(
    #       audit_wrap(_anticipation_readiness_job, "anticipation_readiness"),
    #       CronTrigger(hour=17, minute=35, day_of_week="mon-fri", timezone="America/New_York"),
    #       id="anticipation_readiness",
    #       replace_existing=True,
    #   )
    #   _scheduler.add_job(
    #       audit_wrap(_anticipation_3b_job, "anticipation_3b"),
    #       CronTrigger(hour=16, minute=20, day_of_week="mon-fri", timezone="America/New_York"),
    #       id="anticipation_3b",
    #       replace_existing=True,
    #   )

    # FAMILY A — "consolidation plays post a runup" (ADR 0013, signed §2) SHADOW RECORDER.
    # The #270 rebuild on the SIGNED universe (runup MAX/MIN≥1.15 → coil → shortlist). Keyed on
    # (ticker, anchor_date), kept stable by select_consolidation_keys' CARRY-FORWARD (the live probe
    # showed the raw rolling-window anchor drifts 7/71 names/day; carry-forward absorbs it — proven
    # in tests/test_anticipation_consolidation.py::test_carry_forward_*). UN-PAUSED 2026-06-17
    # (operator decision 4 fast-follow — collect data asap, observe-only). 17:35 ET after the 17:00
    # nightly_data_pull. Surfaces via /anticipation (now reads mi_anticipation_consolidation).
    # 17:35 ET runs the WHOLE Family-A lifecycle: scan/coil + the #327 entry-watch + the
    # forward-shadow settlement (folded in via _run_entry_shadow_settlement) + ONE unified daily
    # digest. After the 17:00 nightly_data_pull. SHADOW, observe-only.
    # The base detection is now the COIL-FINDER (anticipation.evaluate_coil_consolidation: runup leg
    # → hold-≤50% → tight), which REPLACED the peak-anchored evaluate_consolidation on 2026-06-27
    # (the old one swallowed the post-runup pullback — CRWD read 24%). Same job, same digest, same
    # /anticipation board + entry-signals + settlement; only the base detector changed. ADR 0013.
    _scheduler.add_job(
        audit_wrap(_consolidation_readiness_job, "consolidation_readiness"),
        CronTrigger(hour=17, minute=35, day_of_week="mon-fri", timezone="America/New_York"),
        id="consolidation_readiness",
        replace_existing=True,
    )

    # #396 HTF Phase 4 — MANAGEMENT shadow, 17:36 ET mon-fri (right after consolidation_readiness,
    # which folds in Phase 3's HTF settle — keeps the whole HTF shadow family scheduled adjacently).
    # Needs today's daily-close bar (from nightly_data_pull @ 17:00) + the Phase 3 breakout-shadow
    # rows (populated intraday by the live #94 scan, not EOD-gated). INTELLIGENCE-side — pure
    # compute + DB/audit-log only, no broker calls (matches flag_continuation_scan/
    # consolidation_readiness's classification below).
    _scheduler.add_job(
        audit_wrap(_htf_management_shadow_job, "htf_management_shadow"),
        CronTrigger(hour=17, minute=36, day_of_week="mon-fri", timezone="America/New_York"),
        id="htf_management_shadow",
        replace_existing=True,
    )

    # #378 Phase 2 — daily spend alarm, 17:52 ET mon-fri (after the EOD LLM
    # chain). Telegram only on budget breach / 2×-median anomaly; /cost is the
    # on-demand board. Read-only on api_usage. Same job also runs the #379
    # Phase 3 watchdog (per-caller cost anomaly + reduction surfacing).
    _scheduler.add_job(
        audit_wrap(_spend_alarm_job, "spend_alarm"),
        # DAILY incl. weekends (review 7/17): mon-fri left Sat/Sun spend
        # permanently outside the day-scoped 2×-median trigger — a weekend
        # runaway loop (Sun 8AM self-audit, Fable blocks) would never fire it.
        CronTrigger(hour=17, minute=52, timezone="America/New_York"),
        id="spend_alarm",
        replace_existing=True,
    )

    # #452 R1 Stage 1 — book-concentration telemetry, 16:18 ET mon-fri (after the
    # close + the 16:12 equity snapshot). Audit row every run; a line in the 16:55 close
    # message only when ≥2 open live positions share a Stage-A family. Read-only, no broker calls.
    _scheduler.add_job(
        audit_wrap(_book_concentration_job, "book_concentration"),
        CronTrigger(hour=16, minute=18, day_of_week="mon-fri", timezone="America/New_York"),
        id="book_concentration",
        replace_existing=True,
    )

    # #579 — ad-hoc strength-map spread-crossing alert, 17:40 ET mon-fri: after the 17:00
    # nightly_data_pull refreshes mi_daily_closes, and a free slot ahead of the 17:45+ EOD
    # chain (17:35/17:36 HTF family, 17:46 sell_discipline, ...).
    # Outside both deploy blackout windows (09:25-10:05 and 16:00-17:00 ET) like every job in
    # this file. Fires ONLY on a genuine crossing of each pair's own recalculated 75th-
    # percentile bar — not on a schedule. Read-only + Telegram, no strategy/entry/exit/sizing/
    # safeguard change (THE LINE).
    _scheduler.add_job(
        audit_wrap(_strength_spread_alert_job, "strength_spread_alert"),
        CronTrigger(hour=17, minute=40, day_of_week="mon-fri", timezone="America/New_York"),
        id="strength_spread_alert",
        replace_existing=True,
    )

    # giveback_shadow (17:38) + pivot_stop_shadow (17:42) — UNREGISTERED 2026-09-09 (#631).
    # See INTELLIGENCE_OWNED_JOB_IDS for the reason; the 18:04 live_fill_counterfactuals job
    # below is the ONE exit-counterfactual recorder now.

    # #508 WS1 sell-discipline RECORDER — 17:46 ET mon-fri, after the 17:00 nightly close pull
    # (close-day daily rows exist) and the 17:38/17:42 counterfactual shadows. One durable
    # reached-vs-kept record per newly-closed trade; record + display only, no exit rule.
    _scheduler.add_job(
        audit_wrap(_sell_discipline_recorder_job, "sell_discipline_recorder"),
        CronTrigger(hour=17, minute=46, day_of_week="mon-fri", timezone="America/New_York"),
        id="sell_discipline_recorder",
        replace_existing=True,
    )

    # 2026-08-16 EXIT-PATH SHADOW — 17:50 ET mon-fri, after the 17:46 sell-discipline
    # recorder (same family, +4 min spacing convention) and after mi_daily_closes is
    # fresh for today. Per-trading-day path record on every LIVE fill (open + closed);
    # pure compute + DB/audit, no broker calls, no exit rule (THE LINE).
    _scheduler.add_job(
        audit_wrap(_exit_path_shadow_job, "exit_path_shadow"),
        CronTrigger(hour=17, minute=50, day_of_week="mon-fri", timezone="America/New_York"),
        id="exit_path_shadow",
        replace_existing=True,
    )

    # 2026-08-16 ALERT-RANK SHADOW — 17:53 ET mon-fri, after the 17:50 exit-path shadow
    # (same family, +3 min spacing) and after mi_daily_closes is fresh for today. One
    # EOD + as-of-09:45 selection-rank record per EP alert; pure compute + DB/audit, no
    # broker calls, no grading/ordering rule (THE LINE).
    _scheduler.add_job(
        audit_wrap(_alert_rank_shadow_job, "alert_rank_shadow"),
        CronTrigger(hour=17, minute=53, day_of_week="mon-fri", timezone="America/New_York"),
        id="alert_rank_shadow",
        replace_existing=True,
    )

    # #327 DELAYED-ENTRY WATCH LANE — 17:57 ET mon-fri, after the 17:53 alert-rank
    # shadow (same EOD family, +4 min spacing) and after mi_daily_closes is fresh for
    # today. Enrolls every EP-scan name + advances the 20-session lane; pure compute +
    # DB/audit, no broker calls, no rule, SILENT — no Telegram on any path (THE LINE;
    # operator ruling 2026-08-30).
    _scheduler.add_job(
        audit_wrap(_delayed_entry_shadow_job, "delayed_entry_shadow"),
        CronTrigger(hour=17, minute=57, day_of_week="mon-fri", timezone="America/New_York"),
        id="delayed_entry_shadow",
        replace_existing=True,
    )

    # #482 LIVE-FILL COUNTERFACTUAL RECORDER — 18:04 ET mon-fri (the 17:5x EOD-shadow
    # family is full: 50/52/53/55/57/58 are taken, as are 18:00/02/05). Needs today's
    # mi_daily_closes row (17:00 pull) and day-0 minute bars (16:22 back-fill), both long
    # done by then. Records, beside every MAGNA53 fill, what each counterfactual stop and
    # harvest rule would have produced on the same bars — pure compute + DB/audit, no broker
    # calls, no rule, no Telegram (THE LINE; see live_fill_counterfactuals.py docstring).
    _scheduler.add_job(
        audit_wrap(_live_fill_counterfactuals_job, "live_fill_counterfactuals"),
        CronTrigger(hour=18, minute=4, day_of_week="mon-fri", timezone="America/New_York"),
        id="live_fill_counterfactuals",
        replace_existing=True,
    )

    # #333 ANALYST-ESTIMATES RECORDER — 18:12 ET mon-fri (EOD shadow family, after the
    # 18:05/18:08/18:09 siblings). Snapshots yfinance consensus estimates (two quarters + the
    # two fiscal years, 2026-10-16) and Finnhub's earnings calendar for the trailing 30-day
    # live-alert population, honest-window stamped (read date + last-filing anchor). FMP is
    # GONE from this job (2026-10-16 — its free tier refused the call every night). DATA
    # CAPTURE ONLY, SILENT — no Telegram on any path (THE LINE; analyst_estimates_recorder.py docstring).
    _scheduler.add_job(
        audit_wrap(_analyst_estimates_snapshot_job, "analyst_estimates_snapshot"),
        CronTrigger(hour=18, minute=12, day_of_week="mon-fri", timezone="America/New_York"),
        id="analyst_estimates_snapshot",
        replace_existing=True,
    )

    # #593 SUSTAIN-REJECT BRACKET REPLAY — 18:13 ET mon-fri (EOD shadow family, after the
    # 18:12 analyst-estimates sibling; needs today's mi_daily_closes row and day-0 minute
    # bars, both long settled by then). For every net-declined ep_rt_sustain_reject name,
    # walks the CURRENT-era MAGNA53 bracket to ask whether it would have made >=4R or any
    # positive return — pure compute + DB/audit, no broker calls, no admission change, no
    # Telegram (THE LINE; see sustain_reject_replay.py docstring).
    _scheduler.add_job(
        audit_wrap(_sustain_reject_replay_job, "sustain_reject_replay"),
        CronTrigger(hour=18, minute=13, day_of_week="mon-fri", timezone="America/New_York"),
        id="sustain_reject_replay",
        replace_existing=True,
    )

    # #617 STEP 2 GAP-FLOOR NEAR-MISS REPLAY — 18:14 ET mon-fri (EOD shadow family, after the
    # 18:13 sustain-reject-replay sibling; needs today's mi_daily_closes row and day-0 minute
    # bars, both long settled by then). For every 7-9% open-gap name universe admission
    # excluded that day, walks the CURRENT-era MAGNA53 bracket to ask whether it would have
    # made >=4R or any positive return — making Step 1's hand-run scan a standing measurement.
    # Pure compute + DB/audit, no broker calls, no admission change, no Telegram (THE LINE;
    # see gap_near_miss_replay.py docstring).
    _scheduler.add_job(
        audit_wrap(_gap_near_miss_replay_job, "gap_near_miss_replay"),
        CronTrigger(hour=18, minute=14, day_of_week="mon-fri", timezone="America/New_York"),
        id="gap_near_miss_replay",
        replace_existing=True,
    )

    # #624 LOW-CAP LANE REPLAY — 18:15 ET mon-fri (EOD shadow family, after the 18:14
    # gap-near-miss sibling). For every lane signal recorded at the scan tick, walks the
    # CURRENT-era MAGNA53 bracket from the row's OWN tick wall-clock and records the tail
    # (>=3R), the next-open gap and the offering flag — pure compute + a market-DATA read for
    # day-0 minutes + DB/audit, no order path, no admission change, no Telegram (THE LINE;
    # see lowcap_lane_replay.py docstring).
    _scheduler.add_job(
        audit_wrap(_lowcap_lane_replay_job, "lowcap_lane_replay"),
        CronTrigger(hour=18, minute=15, day_of_week="mon-fri", timezone="America/New_York"),
        id="lowcap_lane_replay",
        replace_existing=True,
    )

    # #343 chart-vision judge-axis SHADOW — 17:50 ET mon-fri, EOD (scan idle since 10:00, after the
    # 17:00 nightly pull). Grades today's EP HIGH+MODERATE B (text-axis) vs C (+chart) and logs the
    # deltas the operator labels. SHADOW: audit-only writes, never the live grade path. (#267/#343)
    _scheduler.add_job(
        audit_wrap(_chart_axis_shadow_job, "chart_axis_shadow"),
        # ⚠ PAUSED 2026-08-02 (operator): the DAILY drip is off; the CAPABILITY is kept.
        # Measured: 56 rows over 24 days (~2.3/day against a cap of 8), 336 judge calls,
        # ~$11/mo — about 85% of all ep_grade_judge spend — for 5 verdict changes, 1 clean
        # delta, and ZERO influence on any trade (verified: the shadow never writes a grade
        # back, and of its 5 flagged names only NNE reached a trade row, which never filled —
        # skipped window:out_of_orb). #343 was signed "hold, no promotion" on 8/01, so it was
        # collecting for a decision already made.
        #
        # NOTHING IS LOST BY STOPPING. `render_prior_day_chart` builds the chart point-in-time
        # from stored daily OHLCV, so any historical alert can be re-graded on demand — and the
        # offline corpus is ALREADY 4x larger (227 graded alerts with settled outcomes vs 56
        # shadow rows), with a better scorer available: 43 closed trades carry realized R, which
        # is what actually happened to money rather than a 5-day drift.
        #
        # Operator 2026-08-02: "i want chart reading to play a role but maybe not just the
        # current way where it's not bringing value; however, i still want to leverage all the
        # data/trades we're collecting to eval and test chart reading separately, once we can
        # refine it properly to be valuable, we can introduce back into trading process."
        # ⇒ the deliberate tool is `scripts/eval_chart_judge.py` (read-only, point-in-time, no
        # lookahead, two-sided cohorts, replicate noise floor). Run it on purpose, with the spend
        # authorised, over a real sample — do NOT resurrect a 2-a-day cron.
        CronTrigger(hour=17, minute=50, day_of_week="mon-fri", timezone="America/New_York"),
        id="chart_axis_shadow",
        replace_existing=True,
        # ⚠ CORRECTED 2026-08-02 (the /simplify altitude pass caught the rationale, not the code):
        # an earlier comment here claimed de-registering would trip the role-partition guard. It
        # would NOT — for INTELLIGENCE_OWNED ids that guard is ONE-DIRECTIONAL (registered ⊆
        # classified, scheduler.py:~218), so a classified-but-unregistered intelligence job is
        # explicitly harmless; only EXECUTION_OWNED is checked bidirectionally. The REAL reason to
        # keep these registered is that the pause is TEMPORARY, pending the #519 offline eval:
        # resuming is deleting one kwarg, with the job body, the audit dedupe and the digest all
        # still wired. Contrast `9m_day2_orb`, RETIRED the same day and correctly de-registered
        # outright — park is for paused, deletion is for retired.
        next_run_time=None,
    )
    # Sunday 19:30 ET — push the week's new chart-axis deltas (chart inline) for operator labeling
    # + the running N vs the 7/31 backstop. Empty week → quiet.
    _scheduler.add_job(
        audit_wrap(_chart_axis_shadow_weekly_digest_job, "chart_axis_shadow_weekly_digest"),
        CronTrigger(day_of_week="sun", hour=19, minute=30, timezone="America/New_York"),
        id="chart_axis_shadow_weekly_digest",
        replace_existing=True,
        # ⚠ PAUSED with the shadow (2026-08-02). It was asking the operator to label deltas for
        # #343 — a decision SIGNED "hold, no promotion" on 8/01 — and even said so itself:
        # "decision by 2026-07-31 (-2d)". A nag for a closed decision is pure noise.
        next_run_time=None,
    )

    # S2 coverage probe: 5:55 PM ET mon-fri — after the 17:00 nightly pull has refreshed
    # today's mi_daily_closes (P3 co-movement) + mi_themes (the 7d-bounded themeless test)
    # and AFTER the pull's own promote pass (5d), so a probe cohort written tonight cannot
    # ride tonight's auto-promote even in ordering terms (the source carve-out is the real
    # wall). Zero-LLM, shadow tables + audit only; slots between chart_axis_shadow (17:50)
    # and the 18:00 evening briefing.
    _scheduler.add_job(
        audit_wrap(_coverage_probe_job, "coverage_probe"),
        CronTrigger(hour=17, minute=55, day_of_week="mon-fri", timezone="America/New_York"),
        id="coverage_probe",
        replace_existing=True,
        misfire_grace_time=900,
    )

    # #329 STEP-0 theme-axis co-movement EOD refresh: 5:58 PM ET mon-fri — same dependency
    # the 17:55 coverage probe rides (the 17:00 nightly pull must have ingested TODAY's
    # mi_daily_closes). The intraday shadow writer can never compute same-day co-movement
    # (closes don't exist at scan time), so without this the independent check beside the
    # structural attributor stays permanently NULL on the live path. Shadow-table-only
    # writes (mi_theme_axis_shadow + mi_audit_log) — never a grade/theme/trade table.
    _scheduler.add_job(
        audit_wrap(_theme_axis_co_move_refresh_job, "theme_axis_co_move_refresh"),
        CronTrigger(hour=17, minute=58, day_of_week="mon-fri", timezone="America/New_York"),
        id="theme_axis_co_move_refresh",
        replace_existing=True,
        misfire_grace_time=900,
    )

    # Theme-correctness programme Step 4 (THE INSTRUMENT): 6:03 PM ET mon-fri — sequenced
    # AFTER theme_axis_co_move_refresh (17:58), which itself depends on the 17:00 nightly
    # pull's mi_daily_closes/mi_themes ingestion. Shadow-table-only writes
    # (mi_theme_axis_shadow, source='eod_unscored' + mi_audit_log) — never a grade/alert/
    # entry/exit/size table.
    _scheduler.add_job(
        audit_wrap(_theme_axis_eod_unscored_job, "theme_axis_eod_unscored"),
        CronTrigger(hour=18, minute=3, day_of_week="mon-fri", timezone=ZoneInfo("America/New_York")),
        id="theme_axis_eod_unscored",
        replace_existing=True,
        misfire_grace_time=900,
    )

    # #486: sweep the bounded as-of read onto any shadow row still missing it. 18:10 ET,
    # after the 17:58 co-move refresh and the 18:03 unscored writer so the day's rows exist,
    # and clear of both deploy windows (12:00-13:00, 21:15-22:15) so a restart cannot clip it.
    _scheduler.add_job(
        audit_wrap(_theme_axis_bounded_sweep_job, "theme_axis_bounded_sweep"),
        CronTrigger(hour=18, minute=10, day_of_week="mon-fri", timezone="America/New_York"),
        id="theme_axis_bounded_sweep",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # #651: judge-named theme capture + surface — 18:20 ET mon-fri, after the 18:10 bounded
    # sweep so the theme-side rows of the day exist, still clear of both deploy windows.
    # Writes mi_judge_named_themes + mi_audit_log + (on a trigger) ONE shadow-candidate row
    # under source 'judge_named' for the operator's one-tap promote; never mi_themes, never a
    # grade/alert/entry/exit/size table. Off the alert hot path by construction (nightly).
    _scheduler.add_job(
        audit_wrap(_judge_named_themes_extract_job, "judge_named_themes_extract"),
        CronTrigger(hour=18, minute=20, day_of_week="mon-fri", timezone="America/New_York"),
        id="judge_named_themes_extract",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # Telegram polling-bot health watchdog: every 2 min, 24/7 (#153). Raw (not
    # audit_wrap'd) — it's a high-frequency liveness check that self-guards and
    # would otherwise spam mi_job_runs. Telegram is not market-hours gated.
    _scheduler.add_job(
        _telegram_poll_watchdog_job,
        CronTrigger(minute="*/2", timezone="America/New_York"),
        id="telegram_poll_watchdog",
        replace_existing=True,
        # A 2-minute liveness check self-heals at its next tick, so a slot skipped while the
        # ~17:05 engine run holds the loop is not a gap. The 1-second APScheduler default
        # paged "never ran" on 11-27, 12-07 and 12-17. 100 s stays below the 120 s period.
        misfire_grace_time=100,
    )

    # Evening briefing: 6:00 PM ET (3:00 PM PT), Mon-Fri
    _scheduler.add_job(
        audit_wrap(_evening_briefing_job, JOB_EVENING_BRIEFING),
        CronTrigger(hour=18, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id=JOB_EVENING_BRIEFING,
        replace_existing=True,
    )

    # Reset bar stream daily state + start EP scanning at 7:00 AM ET. The bar
    # stream lives in the EXECUTION service, so the reset routes through the
    # facade (inprocess = byte-identical; http = reaches execution's live stream).
    # _start_ep_scanning is intelligence-local (#256 W2 seam item 1).
    async def _ep_scan_start_job():
        from agents.market_intelligence.execution_client import reset_bar_stream_daily_state
        await reset_bar_stream_daily_state()
        await _start_ep_scanning()

    _scheduler.add_job(
        audit_wrap(_ep_scan_start_job, "ep_scan_start"),
        CronTrigger(hour=7, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id="ep_scan_start",
        replace_existing=True,
    )

    # EP scan: every 5 minutes 7:00–9:55 AM ET EXCEPT 09:00 (see `_ep_scan_trigger`: the morning
    # brief runs the 09:00 scan itself, so a cron tick at the same instant was a duplicate run).
    # Pre-market HIGHs → bar stream subscription (ORB fires on first bar close)
    # Post-open HIGHs  → ORB entry inline immediately after scan
    _scheduler.add_job(
        audit_wrap(_ep_scan_job, "ep_scan"),
        _ep_scan_trigger(),
        id="ep_scan",
        replace_existing=True,
        misfire_grace_time=300,  # skip if restart fires this >5 min late
    )

    # EP scan at 9:31 AM — first complete bar just closed, catches at-open volume upgrades
    _scheduler.add_job(
        audit_wrap(_ep_scan_job, "ep_scan_open"),
        CronTrigger(hour=9, minute=31, day_of_week="mon-fri", timezone="America/New_York"),
        id="ep_scan_open",
        replace_existing=True,
        misfire_grace_time=300,
    )

    # Unsubscribe bar stream at 9:35 AM — ORB window closed
    async def _bar_stream_cleanup():
        from agents.market_intelligence.broker import bar_stream  # exec-boundary-ok: moves-with-job (W2)
        await bar_stream.unsubscribe_all()

    _scheduler.add_job(
        audit_wrap(_bar_stream_cleanup, "bar_stream_cleanup"),
        CronTrigger(hour=9, minute=35, day_of_week="mon-fri", timezone="America/New_York"),
        id="bar_stream_cleanup",
        replace_existing=True,
    )

    # Morning briefing: 9:00 AM ET (6:00 AM PT), 30 min before open. It also RUNS the 09:00 EP scan
    # (`_ep_scan_trigger` has no 09:00 tick), so it carries the grace the dropped tick had: with the
    # APScheduler default (1 s) a brief that dispatched a moment late would be SKIPPED, the recovery
    # sweep would re-run it with its Telegrams HELD, and a HIGH first seen at 09:00 would reach the
    # operator only as a name in the recovery summary (the 09:05 tick sees it as already alerted).
    _scheduler.add_job(
        audit_wrap(_morning_briefing_job, JOB_MORNING_BRIEFING),
        CronTrigger(hour=9, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id=JOB_MORNING_BRIEFING,
        replace_existing=True,
        misfire_grace_time=300,  # = ep_scan's: the 09:00 scan keeps the dropped cron tick's tolerance
    )

    # Stop EP scanning at 10:00 AM ET (7:00 AM PT) — extended past open to catch
    # at-open gaps with 15-min delayed data (Polygon Starter)
    _scheduler.add_job(
        audit_wrap(_stop_ep_scanning, "ep_scan_stop"),
        CronTrigger(hour=10, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id="ep_scan_stop",
        replace_existing=True,
    )

    # EP scan watchdog: 10:05 AM ET — alert if no scan ran today
    _scheduler.add_job(
        audit_wrap(_ep_scan_watchdog, "ep_scan_watchdog"),
        CronTrigger(hour=10, minute=5, day_of_week="mon-fri", timezone="America/New_York"),
        id="ep_scan_watchdog",
        replace_existing=True,
    )

    # Paper trade tracker: 4:45 PM ET — after nightly data pull, simulate new EPs + update stops
    _scheduler.add_job(
        audit_wrap(_paper_trade_tracker_job, "paper_trade_tracker"),
        CronTrigger(hour=16, minute=45, day_of_week="mon-fri", timezone="America/New_York"),
        id="paper_trade_tracker",
        replace_existing=True,
    )

    # #489 delayed-feed residual tracker: 4:35 PM ET — post-close; records the QUALITY in-window
    # 10%-crossers the detection delay missed + whether the 5% hybrid would have caught them.
    _scheduler.add_job(
        audit_wrap(_delayed_residual_job, "delayed_residual"),
        CronTrigger(hour=16, minute=35, day_of_week="mon-fri", timezone="America/New_York"),
        id="delayed_residual",
        replace_existing=True,
    )

    # #489 residual real-time-miss morning digest: 10:00 AM ET — ONE summary of the misses the watchdog
    # recorded audit-only during the ORB window (operator 7/21; replaces the per-ticker Telegram blast).
    _scheduler.add_job(
        audit_wrap(_rt_miss_digest_job, "rt_miss_digest"),
        CronTrigger(hour=10, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id="rt_miss_digest",
        replace_existing=True,
    )

    # Weekly cleanup: Sunday 2:00 AM ET
    _scheduler.add_job(
        audit_wrap(_weekly_cleanup, "weekly_cleanup"),
        CronTrigger(day_of_week="sun", hour=2, minute=0, timezone="America/New_York"),
        id="weekly_cleanup",
        replace_existing=True,
    )

    # Weekly system review: Sunday 8:00 AM ET — self-audit digest via Claude
    _scheduler.add_job(
        audit_wrap(_weekly_system_review_job, "weekly_system_review"),
        CronTrigger(day_of_week="sun", hour=8, minute=0, timezone="America/New_York"),
        id="weekly_system_review",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # Source-gap finder: Sunday 8:45 AM ET (#235 Wave E — after the weekly
    # review so its digest lands in the same operator reading window). Bounded
    # ≤8 Perplexity calls over the week's unknown cohort; output = operator
    # source-onboarding queue (source_gap_candidate audit rows + Telegram only
    # when an actionable non-covered finding exists). Telemetry — never grades.
    _scheduler.add_job(
        audit_wrap(_source_gap_finder_job, "source_gap_finder"),
        CronTrigger(day_of_week="sun", hour=8, minute=45, timezone="America/New_York"),
        id="source_gap_finder",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # #644 theme down-day-resilience weekly SHADOW capture: Sunday 9:00 AM ET — right after
    # source_gap_finder (8:45), clear of the existing Sunday cluster, and clear of the
    # deploy-restricted 9:25-10:05 ET window by 25+ minutes (that window's own live ORB
    # entry job runs mon-fri only — no Sunday market — the margin here is purely so this
    # slot could never be mistaken for landing inside it). Reads mi_themes +
    # mi_daily_closes, both settled well before Sunday morning either way.
    # RECORDS ONLY (THE LINE) — see _theme_resilience_weekly_job's docstring.
    _scheduler.add_job(
        audit_wrap(_theme_resilience_weekly_job, "theme_resilience_weekly"),
        CronTrigger(day_of_week="sun", hour=9, minute=0, timezone="America/New_York"),
        id="theme_resilience_weekly",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # #471 ADR 0032 Phase 3 — weekly ecosystem auto-discovery: Sunday 09:30 ET
    # (design §2.1: after the Sunday-morning cluster, alert lands Sunday morning
    # PT, 48h grace ⇒ Tuesday 09:30 ET promotion spanning the Mon + Tue briefs).
    # Theme STRUCTURE only — see _ecosystem_discovery_job's docstring.
    _scheduler.add_job(
        audit_wrap(_ecosystem_discovery_job, "ecosystem_discovery"),
        CronTrigger(day_of_week="sun", hour=9, minute=30, timezone="America/New_York"),
        id="ecosystem_discovery",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # #471 — hourly grace sweep at :12 (cheap indexed SELECT; idempotent claim).
    _scheduler.add_job(
        audit_wrap(_ecosystem_grace_sweep_job, "ecosystem_grace_sweep"),
        CronTrigger(minute=12, timezone="America/New_York"),
        id="ecosystem_grace_sweep",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Friday watchlist: Friday 6:00 PM ET — curated chart-review aggregator
    _scheduler.add_job(
        audit_wrap(_friday_watchlist_job, "friday_watchlist"),
        CronTrigger(day_of_week="fri", hour=18, minute=0, timezone="America/New_York"),
        id="friday_watchlist",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # Post-validation check: Saturday 8:00 AM ET — recap Fri's theme validation run
    _scheduler.add_job(
        audit_wrap(_post_validation_check_job, "post_validation_check"),
        CronTrigger(day_of_week="sat", hour=8, minute=0, timezone="America/New_York"),
        id="post_validation_check",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # ── Live trading jobs (only fire if LIVE_TRADING_ENABLED) ──────────────

    # Fill checker — fallback polling (WebSocket is primary, this is safety net)
    # Runs every 30 min; skips if WebSocket stream is healthy. Times come from
    # the module-level _FILL_CHECK_TIMES SSoT (shared with EXECUTION_OWNED_JOB_IDS).
    for hour, minute in _FILL_CHECK_TIMES:
        check_id = f"check_fills_{hour:02d}{minute:02d}"
        _scheduler.add_job(
            # Single audit job_id "check_fills" (not per-time) so all 7 fires/day
            # aggregate into one baseline — fragmenting per HHMM gives only 30
            # samples/month per id, too thin for L2 detection.
            audit_wrap(_check_fills_job, "check_fills"),
            CronTrigger(hour=hour, minute=minute, day_of_week="mon-fri", timezone="America/New_York"),
            id=check_id,
            replace_existing=True,
        )

    # Stream health watchdog: every 5 min during market hours
    _scheduler.add_job(
        audit_wrap(_stream_health_watchdog, "stream_health_watchdog"),
        CronTrigger(hour="9-15", minute="*/5", day_of_week="mon-fri", timezone="America/New_York"),
        id="stream_health_watchdog",
        replace_existing=True,
    )

    # Pre-market gap-risk heads-up: 9:00 AM ET — warn if an open position is trading below
    # its stop pre-market (may gap through at the open). Read-only telemetry (ADR 0023 Card 5).
    _scheduler.add_job(
        audit_wrap(_premarket_gap_risk_job, "premarket_gap_risk"),
        CronTrigger(hour=9, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id="premarket_gap_risk",
        replace_existing=True,
    )

    # Morning stop refresh: 9:35 AM ET — re-place stops for Day 2+ positions
    _scheduler.add_job(
        audit_wrap(_morning_stop_refresh_job, "morning_stop_refresh"),
        CronTrigger(hour=9, minute=35, day_of_week="mon-fri", timezone="America/New_York"),
        id="morning_stop_refresh",
        replace_existing=True,
    )

    # Position coverage check: every ~15 min, 09:31-15:55 ET (#527) — DETECTOR ONLY,
    # reads broker truth and confirms a live sell-stop covers every LIVE open
    # position. Cron slot uses the same hour="9-15" REGISTRATION idiom as
    # track_position_extremes below, but — unlike that job — a Day-2+ position
    # genuinely exists at 9:00/9:15, so the DoD's 09:31-15:55 window is enforced
    # explicitly inside _position_coverage_check_job, not left to the cron slot.
    _scheduler.add_job(
        audit_wrap(_position_coverage_check_job, "position_coverage_check"),
        CronTrigger(hour="9-15", minute="*/15", day_of_week="mon-fri", timezone="America/New_York"),
        id="position_coverage_check",
        replace_existing=True,
        misfire_grace_time=300,
    )

    # #723 live market breadth (2026-11-10): every 15 min through the session. hour="9-16" +
    # minute="*/15" fires 09:00..16:45; breadth_live.run_scheduled keeps 09:45..the session close
    # (16:00; 13:00 on a half day) and trading days only (the explicit-window idiom above). Intelligence-owned: a data read, a file write,
    # an audit row — nothing the broker or a trade reads. misfire grace is short on purpose: a
    # refresh that missed its slot is replaced by the next one 15 minutes later.
    _scheduler.add_job(
        audit_wrap(_breadth_live_refresh_job, "breadth_live_refresh"),
        CronTrigger(hour="9-16", minute="*/15", day_of_week="mon-fri", timezone="America/New_York"),
        id="breadth_live_refresh",
        replace_existing=True,
        misfire_grace_time=120,
    )

    # COT 1-minute archive (2026-11-15): Saturdays 10:00 ET; yfinance keeps ~30 days of 1m bars, a weekly 8-day
    # save loses nothing. Intelligence-owned, read-only.
    _scheduler.add_job(
        audit_wrap(_cot_minutes_archive_job, "cot_minutes_archive"),
        CronTrigger(day_of_week="sat", hour=10, minute=0, timezone="America/New_York"),
        id="cot_minutes_archive",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # COT family live ALERTS, no orders (2026-11-15). cot_daily 17:15 ET mon-fri: after the 17:00 ET futures daily
    # close (the day's bar must be final) and clear of the 17:00 nightly pull's first minutes; it reads no Apollo
    # table but its own. cot_weekly Fri 17:40 + 18:40 ET: after the CFTC's 15:30 ET release AND after the 17:00 close
    # (the Friday-confirmation check needs Friday's bar); the second slot retries a report that was not out, and is
    # a no-op once the week's message has gone. A holiday-delayed release is picked up by cot_daily Mon-Thu.
    _scheduler.add_job(
        audit_wrap(_cot_daily_job, "cot_daily"),
        CronTrigger(day_of_week="mon-fri", hour=17, minute=15, timezone="America/New_York"),
        id="cot_daily",
        replace_existing=True,
        misfire_grace_time=1800,
    )
    _scheduler.add_job(
        audit_wrap(_cot_weekly_job, "cot_weekly"),
        CronTrigger(day_of_week="fri", hour="17-18", minute=40, timezone="America/New_York"),
        id="cot_weekly",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Stop-coverage repair RETRY: every 5 min, 09:31-15:55 ET (#596). The
    # detector above never repairs and `sync_positions` (the repair driver) does
    # not run again until 16:05 ET, so a failed repair had no retry at all —
    # a 09:31 failure could sit unprotected all session. Same window guard,
    # enforced inside the job for the same reason.
    _scheduler.add_job(
        audit_wrap(_stop_coverage_repair_retry_job, "stop_coverage_repair_retry"),
        CronTrigger(hour="9-15", minute="*/5", day_of_week="mon-fri", timezone="America/New_York"),
        id="stop_coverage_repair_retry",
        replace_existing=True,
        misfire_grace_time=120,
    )

    # #664 — `_sdk` thread-pool telemetry rollup: every 5 min, every day (the
    # evening backstops and weekend syncs call the broker too). One audit row per
    # interval with calls; see `_sdk_pool_rollup_job`.
    _scheduler.add_job(
        _sdk_pool_rollup_job,
        CronTrigger(minute="*/5", timezone="America/New_York"),
        id="sdk_pool_rollup",
        replace_existing=True,
        misfire_grace_time=60,
    )

    # Post-close stop refresh: 4:20 PM ET — place the next session's GTC stop the
    # evening before, so a position is never unprotected during market hours.
    # Closes the 9:30-9:35 hole left by the DAY-lifetime bracket leg (operator
    # 2026-08-04: "as long as during market hours there's a stop in place").
    _scheduler.add_job(
        audit_wrap(_post_close_stop_refresh_job, "post_close_stop_refresh"),
        CronTrigger(hour=16, minute=20, day_of_week="mon-fri", timezone="America/New_York"),
        id="post_close_stop_refresh",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Naked-position pre-close check: 3:55 PM ET (#604) — before the 16:00
    # DAY-order stop expiry. See run_post_eod_audit's docstring: naked_position
    # used to be checked at 16:15, squarely inside the 16:00 expiry -> 16:20
    # refresh gap, and false-fired there every time (08-28, 07-27, 06-23).
    _scheduler.add_job(
        audit_wrap(_naked_position_pre_close_check_job, "naked_position_pre_close_check"),
        CronTrigger(hour=15, minute=55, day_of_week="mon-fri", timezone="America/New_York"),
        id="naked_position_pre_close_check",
        replace_existing=True,
        misfire_grace_time=120,
    )

    # Naked-position post-refresh check: 4:27 PM ET (#604) — 7 min after the
    # 16:20 post_close_stop_refresh above, so a still-bare position here is a
    # genuine refresh failure, not the expected expiry->refresh gap.
    _scheduler.add_job(
        audit_wrap(_naked_position_post_refresh_check_job, "naked_position_post_refresh_check"),
        CronTrigger(hour=16, minute=27, day_of_week="mon-fri", timezone="America/New_York"),
        id="naked_position_post_refresh_check",
        replace_existing=True,
        misfire_grace_time=120,
    )

    # ORB window cleanup: 10:00 AM ET — cancel unfilled entries once ORB window
    # closes. Prevents stop-limit buys sitting for hours and filling on
    # dead-cat-bounce retests well outside the setup's validity window.
    _scheduler.add_job(
        audit_wrap(_orb_window_cleanup_job, "orb_window_cleanup"),
        CronTrigger(hour=10, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id="orb_window_cleanup",
        replace_existing=True,
    )

    # Breakout v1 PAPER phase 2 (2026-10-30): the minute order step, 09:35-15:55 ET mon-fri (window enforced inside
    # the tick). second=10 gives the just-closed minute bar time to publish. One instance at a time: a tick that runs
    # past a minute makes the next one skip, never overlap (every tick reconciles from the broker anyway).
    _scheduler.add_job(
        audit_wrap(_breakout_v1_entry_job, "breakout_v1_entry"),
        CronTrigger(hour="9-15", minute="*", second=10, day_of_week="mon-fri", timezone="America/New_York"),
        id="breakout_v1_entry",
        replace_existing=True,
        misfire_grace_time=30,
        max_instances=1,
        coalesce=True,
    )

    # Shadow ORB entry: 10:00 AM ET — 5-min ORB telemetry. Shares the slot
    # with orb_window_cleanup (distinct job_id). Reads 9:30-10:00 1-min bars,
    # writes mi_orb_shadow_trades rows. No Alpaca submits.
    _scheduler.add_job(
        audit_wrap(_shadow_orb_entry_job, "shadow_orb_entry"),
        CronTrigger(hour=10, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id="shadow_orb_entry",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # Shadow ORB exit: 4:50 PM ET — after live_position_update (4:45), so the
    # Polygon daily aggregate has settled (the exit logic walks daily bars; a
    # pre-aggregate run would see partial/zero data). First the #482 add-on's
    # first-hour entry pass (60-minute rows need the day's minutes through the
    # close), then the daily exit step on every open shadow row (both bar sizes).
    _scheduler.add_job(
        audit_wrap(_shadow_orb_exit_job, "shadow_orb_exit"),
        CronTrigger(hour=16, minute=50, day_of_week="mon-fri", timezone="America/New_York"),
        id="shadow_orb_exit",
        replace_existing=True,
        misfire_grace_time=900,
    )

    # Time-stop candidate scan: 4:55 PM ET — after live_position_update
    # (4:45) + shadow_orb_exit (4:50), before data_pull (5:00). Identifies
    # 9M Day 2 meanderers eligible for operator-confirm time-stop. Pure
    # observability + Telegram alert; operator confirms via /timestop
    # TICKER which submits TimeInForce.OPG sell for next-open fill.
    # #91 ship 2026-05-23.
    _scheduler.add_job(
        audit_wrap(_time_stop_scan_job, JOB_TIME_STOP_SCAN),
        CronTrigger(hour=16, minute=55, day_of_week="mon-fri", timezone="America/New_York"),
        id=JOB_TIME_STOP_SCAN,
        replace_existing=True,
        misfire_grace_time=900,
    )

    # EOD cleanup: 4:05 PM ET — cancel unfilled, sync positions
    _scheduler.add_job(
        audit_wrap(_eod_cleanup_job, "eod_cleanup"),
        CronTrigger(hour=16, minute=5, day_of_week="mon-fri", timezone="America/New_York"),
        id="eod_cleanup",
        replace_existing=True,
    )

    # #625 LATE SILENT-ERROR SWEEP: 9:30 PM ET — AFTER every other job of the day
    # (the latest is the 21:00 evening position backstop registered just below). The
    # first sweep runs at the end of the 17:00 nightly pull, which is BEFORE the
    # 18:04-18:15 recorders and the 21:00 backstop — none of them had ever been
    # covered by it. `tests/test_625_late_job_error_sweep.py` fails the build if any
    # job is ever registered later than this one, so the gap cannot silently reopen.
    _scheduler.add_job(
        audit_wrap(_late_silent_error_sweep_job, JOB_SILENT_ERROR_SWEEP),
        CronTrigger(hour=21, minute=30, day_of_week="mon-fri", timezone="America/New_York"),
        id=JOB_SILENT_ERROR_SWEEP,
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # #210 TV-NEWS SHADOW: 10:10 AM ET mon-fri (moved from 8:45 PM ET on 2026-10-10). Why 10:10:
    # (a) at 20:45, 3 of 10 captured windows had already rolled past the period start (the
    # three most heavily covered names) and a busy name's 25-slot window had spent most of its
    # slots on items published AFTER 10:10; (b) it is the earliest slot after which the
    # before-grade and re-poll buckets are complete - the scan's last tick is 09:55 (ep_scan is
    # */5 over 07:00-09:55 except 09:00, which the morning brief scans; ep_scan_stop fires at 10:00), the latest grade seen is 09:55, the
    # worst grade-to-metrics-row lag seen is ~10 min; (c) it is clear of the 10:00 jobs
    # (ep_scan_stop, rt_miss_digest, orb_window_cleanup, shadow_orb_entry), the
    # 10:05 ep_scan_watchdog and the 12:00-13:00 ET deploy window. The catalyst-downgrade digest
    # shares the minute (independent jobs). Data capture only, silent: see the job's docstring
    # and the tv_news_shadow.py module docstring (THE LINE).
    # KNOWN, ACCEPTED (#672): the slot is now INSIDE market hours, so a restart that crosses 10:10
    # gets the job recorded 'unrecoverable: slot is inside market hours' and a loud (non-silent)
    # 're-run by hand' page - even though the shadow needs no re-run, because its 3-day lookback
    # (_TV_LOOKBACK_DAYS) picks up every unrecorded alert on the next run. A replay of
    # job_recovery.plan_recovery on boots Sat 14:00, Sun 20:00 and Mon 09:00 read every 10:10 slot
    # as 'done' off the ordinary 20:45 ledger rows, so the weekend deploy itself pages nothing.
    _scheduler.add_job(
        audit_wrap(_tv_news_shadow_job, "tv_news_shadow"),
        CronTrigger(hour=10, minute=10, day_of_week="mon-fri", timezone="America/New_York"),
        id="tv_news_shadow",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Evening position backstop: 9:00 PM ET — second sync_positions pass after
    # extended hours close (8 PM) and all nightly jobs are done. Catches late
    # WS EXPIRED events and earlier remediation failures before next-day open.
    _scheduler.add_job(
        audit_wrap(_evening_position_backstop_job, "evening_position_backstop"),
        CronTrigger(hour=21, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id="evening_position_backstop",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # #646 (a1): verify the 21:00 repair actually held — 9:10 PM ET, the first minute
    # after which nothing else is scheduled to touch a stop until 09:00. Detection and
    # reporting only; the repair fork is the operator's (see the job's own comment).
    # #646 (a1) + #649: the same broker-truth check at three points across the bare
    # window. 17:00 is after the 16:20 post-close refresh restores the overnight GTC stop,
    # so a gap there is real; 19:00 is mid-window with extended hours still trading; 21:10
    # is ten minutes after the 21:00 backstop and reports on a repair that already failed.
    # #687 B: the depth rule's next-open sale — 7:01 PM ET, the first minute Alpaca accepts an
    # OPG (market-on-open) order for the next session (live's vehicle), and after the 19:00 coverage
    # slot. A PAPER row's sale is a DAY market order sent at the same minute (#687 c).
    # Inert while no row carries exit_rule='depth' (toggle `magna53_depth_exit`, default OFF).
    _scheduler.add_job(
        audit_wrap(_depth_open_auction_sale_job, "depth_open_auction_sale"),
        CronTrigger(hour=19, minute=1, day_of_week="mon-fri", timezone="America/New_York"),
        id="depth_open_auction_sale",
        replace_existing=True,
        misfire_grace_time=1800,
    )
    # Breakout v1 PAPER phase 2 part B (2026-10-30): the pp arm's 20-day trail sale at the next open — the 16:45
    # mark's PAPER DAY market order, one minute after the depth sale (its own job, its own failure page).
    _scheduler.add_job(
        audit_wrap(_breakout_pp_open_sale_job, "breakout_pp_open_sale"),
        CronTrigger(hour=19, minute=2, day_of_week="mon-fri", timezone="America/New_York"),
        id="breakout_pp_open_sale",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    for _slot, _hh, _mm in (("post_close", 17, 0), ("late", 19, 0), ("evening", 21, 10)):
        _scheduler.add_job(
            audit_wrap(functools.partial(_coverage_watch_job, _slot),
                       f"coverage_watch_{_slot}"),
            CronTrigger(hour=_hh, minute=_mm, day_of_week="mon-fri",
                        timezone="America/New_York"),
            id=f"coverage_watch_{_slot}",
            replace_existing=True,
            misfire_grace_time=900,
        )

    # EOD EP recap: 4:10 PM ET — one-line Telegram summary of today's HIGH outcomes.
    # Fires after eod_cleanup so trade rows have settled (cancel unfilled, sync fills).
    _scheduler.add_job(
        audit_wrap(_eod_ep_recap_job, "eod_ep_recap"),
        CronTrigger(hour=16, minute=10, day_of_week="mon-fri", timezone="America/New_York"),
        id="eod_ep_recap",
        replace_existing=True,
    )

    # Account equity snapshot + drawdown breaker recompute: 4:12 PM ET — runs
    # after eod_cleanup (16:05) and recap (16:10) so equity reflects settled
    # MTM. Single source for daily peak tracking + drawdown state machine (#39).
    _scheduler.add_job(
        audit_wrap(_account_equity_snapshot_job, "account_equity_snapshot"),
        CronTrigger(hour=16, minute=12, day_of_week="mon-fri", timezone="America/New_York"),
        id="account_equity_snapshot",
        replace_existing=True,
    )

    # Kill/scale band EOD evaluation: 4:13 PM ET — one minute after the equity
    # snapshot/drawdown recompute so the band inputs are fresh. Telegram on a band
    # TRANSITION only (#275 / signed #268b bands). Intelligence-owned, DB-sourced.
    _scheduler.add_job(
        audit_wrap(_kill_scale_band_job, "kill_scale_band_eval"),
        CronTrigger(hour=16, minute=13, day_of_week="mon-fri", timezone="America/New_York"),
        id="kill_scale_band_eval",
        replace_existing=True,
    )

    # #312 / ADR 0022 L2 — ladder DEMOTION watchdog, DARK: 4:17 PM ET mon-fri, after the
    # 16:05 cleanup settles closes and the 16:13 band eval (same realised-R definition),
    # before the 16:18 book snapshot. ONE `ladder_demotion_shadow` audit row per night; no
    # phase / sizing / order write exists in the module, no Telegram. Intelligence-owned,
    # DB-sourced (the kill_scale_band_eval precedent).
    _scheduler.add_job(
        audit_wrap(_ladder_watchdog_job, "ladder_watchdog"),
        CronTrigger(hour=16, minute=17, day_of_week="mon-fri", timezone="America/New_York"),
        id="ladder_watchdog",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # #702 P6 — Consolidation Breakout forward SHADOW: 17:48 ET mon-fri, after the 17:00 nightly pull has
    # refreshed mi_daily_closes (45-min hard cap -> 17:45 at the latest) and the 17:46 sell-discipline
    # recorder. The spec said 17:50, but exit_path_shadow and chart_axis_shadow already sit there; 17:48 is
    # free. SILENT (no Telegram on a normal night), no order path, no strategy row. Intelligence-owned.
    _scheduler.add_job(
        audit_wrap(_consolidation_breakout_shadow_job, "consolidation_breakout_shadow"),
        CronTrigger(hour=17, minute=48, day_of_week="mon-fri", timezone="America/New_York"),
        id="consolidation_breakout_shadow",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # Breakout v1 PAPER phase 1 (2026-10-29): the nightly list, 17:55 ET mon-fri — after the 17:48 consolidation
    # breakout shadow (its own job and budget, so neither can starve the other) and the 17:00 nightly pull. A LIST
    # and a GRADE only: no order path, no strategy row. Shares the minute with coverage_probe (both DB-only).
    _scheduler.add_job(
        audit_wrap(_breakout_v1_list_job, "breakout_v1_list"),
        CronTrigger(hour=17, minute=55, day_of_week="mon-fri", timezone="America/New_York"),
        id="breakout_v1_list",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # Breakout RULE-VARIANT recorder (2026-11-29): 17:59 ET mon-fri — after the 17:00 nightly pull (today's daily
    # bars) and clear of the 17:48 shadow / 17:55 list jobs. It reads LAST night's list, so tonight's 17:55 list
    # write is not an input. SILENT, no order path, no strategy row. Intelligence-owned.
    _scheduler.add_job(
        audit_wrap(_breakout_variant_recorder_job, "breakout_variant_recorder"),
        CronTrigger(hour=17, minute=59, day_of_week="mon-fri", timezone="America/New_York"),
        id="breakout_variant_recorder",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # HTF BUY-POINT VARIANT recorder (2026-11-29): 18:06 ET mon-fri — after the 17:00 nightly pull (today's daily
    # bars), the 17:25 flag scan (tonight's stages; its post-scan reconcile runs inside that job) and clear of the
    # 17:59 breakout variant recorder's Alpaca minute reads. 18:06 was a free minute. SILENT, no order path, no
    # strategy row. Intelligence-owned.
    _scheduler.add_job(
        audit_wrap(_htf_variant_recorder_job, "htf_variant_recorder"),
        CronTrigger(hour=18, minute=6, day_of_week="mon-fri", timezone="America/New_York"),
        id="htf_variant_recorder",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # ORB cancellation EOD reclassify: 4:25 PM ET (#183) — corrects the intraday
    # classifier's lag-corrupted clean_miss labels on complete bars. Audit-only.
    _scheduler.add_job(
        audit_wrap(_orb_reclassify_eod_job, "orb_reclassify_eod"),
        CronTrigger(hour=16, minute=25, day_of_week="mon-fri", timezone="America/New_York"),
        id="orb_reclassify_eod",
        replace_existing=True,
    )

    # Intraday path recorder + worst-price/best-price tracking for open
    # positions: every 5 min from 9:30 AM to 4:00 PM ET (2026-05-10; subsumed
    # to Alpaca-sourced path recording #306, 2026-07-25 — same id, same cron
    # slot). Fetches real-time Alpaca minute bars per ticker with an
    # open-OR-closed-today position (#310-class fix), upserts the path into
    # mi_intraday_bars, then monotonic LEAST/GREATEST updates
    # lowest_price_seen + highest_price_seen on mi_live_trades over the
    # in-hold window only. Powers setup-quality analytics (does this setup
    # let trades run high before exit, or drag near stop?) AND the offline
    # intraday partial-profit sweep (docs/design/306_intraday_path_recorder_2026-07-25.md).
    _scheduler.add_job(
        audit_wrap(_track_open_position_extremes_job, "track_position_extremes"),
        CronTrigger(
            hour="9-15", minute="*/5",
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id="track_position_extremes",
        replace_existing=True,
        misfire_grace_time=180,
    )

    # Intraday path recorder EOD completion sweep: once at 16:10 PM ET (#306,
    # 2026-07-25). The last */5 poll above fires 15:55, so this catches bars
    # 15:55-16:00 + any position closed in that window, and heals restart-day
    # mi_intraday_bars coverage holes for open multi-day positions. DB-write
    # only, no Telegram.
    _scheduler.add_job(
        audit_wrap(_position_path_eod_sweep_job, "position_path_eod_sweep"),
        CronTrigger(
            hour=16, minute=10,
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id="position_path_eod_sweep",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # Alert-day minute-path persist: once at 16:22 ET (2026-08-15 capture audit
    # item 3). Day-of minute bars for EVERY EP alert ticker-day — skips,
    # cancels, moderates, rt catches — not just traded names (which the 16:10
    # sweep above already covers and this job then skips). DB-write only.
    _scheduler.add_job(
        audit_wrap(_alert_day_path_persist_job, "alert_day_path_persist"),
        CronTrigger(
            hour=16, minute=22,
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id="alert_day_path_persist",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # Forward alert-day minute-path persist: once at 16:24 ET (2026-08-18, §0g
    # conversion rehearsal). Extends the day-0 job above FORWARD in time for EP
    # names that were alerted and then stopped out — bounded to
    # FORWARD_CAPTURE_WINDOW_SESSIONS trading sessions past the alert day.
    # DB-write only. 2 minutes after the day-0 job so the two never overlap.
    _scheduler.add_job(
        audit_wrap(_forward_alert_path_persist_job, "forward_alert_path_persist"),
        CronTrigger(
            hour=16, minute=24,
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id="forward_alert_path_persist",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # Stuck-fill watchdog (Gate 5 deliverable D, 2026-05-14). Every 60s
    # during market hours, surface trade rows that show status='filling'
    # with no filled_at for >2 min — symptom of a WS handler exception
    # like the CRMD AmbiguousParameter case.
    _scheduler.add_job(
        audit_wrap(_stuck_fill_watchdog_job, "stuck_fill_watchdog"),
        CronTrigger(
            hour="9-15", minute="*",
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id="stuck_fill_watchdog",
        replace_existing=True,
        misfire_grace_time=30,
    )

    # Stop-ACK timeout watchdog (2026-05-17, MRAM-class). Every 30s
    # during market hours, detect filled trades where stop_order_id is
    # NULL >30 seconds after fill — symptom of silent OTO bracket
    # child-leg failure not caught by Gate 5 A (which only handles the
    # entry-fill UPDATE exception path). MRAM #120 2026-05-11 is the
    # canonical case: stop_order_id persisted as NULL, position closed
    # via WS-only path with phantom double-exit logged. Fallback stop
    # at the trade's LAST stop (`stop_price`; `orb_low` only when the row has
    # none — #728, `broker/stop_anchor.py`), the same rule Gate 5 A uses.
    _scheduler.add_job(
        audit_wrap(_stop_ack_timeout_watchdog_job, "stop_ack_timeout_watchdog"),
        CronTrigger(
            hour="9-15", minute="*", second="0,30",
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id="stop_ack_timeout_watchdog",
        replace_existing=True,
        misfire_grace_time=30,
    )

    # Post-EOD audit: 4:15 PM ET — trade-side invariants + metrics, runs after
    # 4:05 cleanup and 4:10 recap so trade rows reflect settled state.
    # #604: naked_position invariant excluded here (see run_post_eod_audit) —
    # checked instead at 15:55 and 16:27 below, bracketing the 16:00 expiry ->
    # 16:20 refresh gap this slot used to sit inside.
    _scheduler.add_job(
        audit_wrap(_post_eod_audit_job, "post_eod_audit"),
        CronTrigger(hour=16, minute=15, day_of_week="mon-fri", timezone="America/New_York"),
        id="post_eod_audit",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # Parabolic-short scan: 5:15 PM ET — slots after 5:00 nightly_data_pull
    # (fresh mi_daily_closes) and before 5:30 post_nightly_audit. Telemetry-only
    # per TI1; persists all stages, Telegrams only anticipation/climax.
    _scheduler.add_job(
        audit_wrap(_parabolic_scan_job, JOB_PARABOLIC_SCAN),
        CronTrigger(hour=17, minute=15, day_of_week="mon-fri", timezone="America/New_York"),
        id=JOB_PARABOLIC_SCAN,
        replace_existing=True,
        misfire_grace_time=900,
    )

    # Continuation-flag scan: 5:25 PM ET — before the 5:30 post_nightly_audit. Telemetry-only (phase=shadow); persists all
    # stages, Telegrams TRIGGERED + COILED + new-tightening on non-empty days.
    _scheduler.add_job(
        audit_wrap(_flag_scan_job, JOB_FLAG_SCAN),
        CronTrigger(hour=17, minute=25, day_of_week="mon-fri", timezone="America/New_York"),
        id=JOB_FLAG_SCAN,
        replace_existing=True,
        misfire_grace_time=900,
    )

    # Cross-ticker emerging-theme synthesis: 6:05 PM ET — after the 5:00 nightly
    # pull has refreshed RS + themes (parabolic at 5:15 already relies on that),
    # before the 8:00 evening briefing. ADVISORY (#240): proposals go to
    # mi_theme_candidates_shadow (source='rs_slope_synthesis') for operator
    # review + the judge's narrative axis; never live mi_themes. Telegram only
    # on non-empty proposals; silent runs are audit-only.
    _scheduler.add_job(
        audit_wrap(_theme_synthesis_job, "theme_synthesis"),
        CronTrigger(hour=18, minute=5, day_of_week="mon-fri", timezone="America/New_York"),
        id="theme_synthesis",
        replace_existing=True,
        misfire_grace_time=900,
    )

    # #509 model auto-resolution — nightly refresh: 6:08 PM ET, calls
    # models.list and writes logs/model_resolution.json. expected_min_rows=3:
    # TIERS is always (opus, sonnet, haiku) — fewer than 3 resolved tiers is a
    # genuine anomaly (models.list came back missing a whole family), not a
    # quiet day. A new release is never silent (Telegram + audit inside the
    # job); this job only ever WRITES the cache — no role's live binding
    # changes until that role's process next boots (shared/llm_models.py
    # RESOLVED_ROLES / effective_model).
    from agents.market_intelligence.model_resolution import (
        check_judge_eval_divergence, refresh_model_resolution,
    )
    _scheduler.add_job(
        audit_wrap(refresh_model_resolution, JOB_MODEL_RESOLUTION_REFRESH, expected_min_rows=3),
        CronTrigger(hour=18, minute=8, day_of_week="mon-fri", timezone="America/New_York"),
        id=JOB_MODEL_RESOLUTION_REFRESH,
        replace_existing=True,
        misfire_grace_time=900,
    )

    # #509 guardrail — 6:09 PM ET, right after the refresh above (though
    # logically independent: it compares THIS PROCESS's boot-time judge
    # binding, fixed since last boot, against the last passing eval — not
    # anything the refresh just wrote). A notice sent ONCE per model change — never
    # a block and, since 2026-09-22, never an eval demand (operator ruling; see
    # model_resolution.py::check_judge_eval_divergence docstring).
    _scheduler.add_job(
        audit_wrap(check_judge_eval_divergence, JOB_JUDGE_EVAL_DIVERGENCE_CHECK),
        CronTrigger(hour=18, minute=9, day_of_week="mon-fri", timezone="America/New_York"),
        id=JOB_JUDGE_EVAL_DIVERGENCE_CHECK,
        replace_existing=True,
        misfire_grace_time=900,
    )

    # Intraday flag-break scan: every 5 min, 9-15 hour (cron product-set),
    # Mon-Fri. The job function gates internally to 9:35 AM – 3:55 PM ET to
    # skip pre-9:35 (opening range settles) and post-3:55 (closing-auction
    # noise). #94 ship Commit 1 — telemetry-only shadow phase per ADR 0005.
    _scheduler.add_job(
        audit_wrap(_flag_break_scan_job, JOB_FLAG_BREAK_SCAN),
        CronTrigger(
            hour="9-15", minute="*/5",
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id=JOB_FLAG_BREAK_SCAN,
        replace_existing=True,
        misfire_grace_time=120,
    )

    # Intraday support-test scan: every 5 min during market hours
    # (gate internally 9:35-15:55 ET). Entry-technique #2 per
    # memory/user_tight_range_entry_techniques.md. Telemetry-only
    # shadow phase; N>=10 settled before paper.
    _scheduler.add_job(
        audit_wrap(_support_test_scan_job, JOB_SUPPORT_TEST_SCAN),
        CronTrigger(
            hour="9-15", minute="*/5",
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id=JOB_SUPPORT_TEST_SCAN,
        replace_existing=True,
        misfire_grace_time=120,
    )

    # Intraday MA-pullback scan: every 5 min during market hours
    # (gate internally 9:35-15:55 ET). Entry-technique #3 per
    # memory/user_tight_range_entry_techniques.md. Light-volume gate
    # is the defining characteristic. Telemetry-only shadow phase.
    _scheduler.add_job(
        audit_wrap(_ma_pullback_scan_job, JOB_MA_PULLBACK_SCAN),
        CronTrigger(
            hour="9-15", minute="*/5",
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id=JOB_MA_PULLBACK_SCAN,
        replace_existing=True,
        misfire_grace_time=120,
    )

    # Intraday low-volume-rest scan: every 5 min during market hours (gate
    # internally 9:35-15:55 ET). Entry-technique #4 (#97) per
    # memory/user_tight_range_entry_techniques.md. A quiet tight coil inside the
    # base on dried-up volume. Telemetry-only shadow phase.
    _scheduler.add_job(
        audit_wrap(_low_vol_rest_scan_job, JOB_LOW_VOL_REST_SCAN),
        CronTrigger(
            hour="9-15", minute="*/5",
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id=JOB_LOW_VOL_REST_SCAN,
        replace_existing=True,
        misfire_grace_time=120,
    )

    # Intraday entry-technique EOD digest: 16:00 ET — ONE consolidated roll-up of
    # the day's 5 shadow detectors (#168 noise fix; replaces ~23/day per-tick
    # pings, now default-off). Runs after the 15:55 scan stop.
    _scheduler.add_job(
        audit_wrap(_intraday_signals_eod_digest_job, "intraday_signals_eod_digest"),
        CronTrigger(hour=16, minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id="intraday_signals_eod_digest",
        replace_existing=True,
    )

    # P3 management-judge SHADOW pass (ADR 0014 / #300): 16:02 ET — one bounded EXIT verdict per
    # open live position, telemetry-only (zero execution authority). Staggered 2 min after the
    # 16:00 entry-technique digest so the two snapshot/LLM passes don't fire the same tick; still
    # "16:00-class", before the 17:00 nightly pull (so the snapshot is today's live price, not a
    # stale close — the part-1 QURE caveat). INTELLIGENCE-owned.
    _scheduler.add_job(
        audit_wrap(_position_mgmt_judge_job, "position_mgmt_judge"),
        CronTrigger(hour=16, minute=2, day_of_week="mon-fri", timezone="America/New_York"),
        id="position_mgmt_judge",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Materiality SHADOW writer (16:25 ET) RETIRED 2026-06-10 (#249): the holistic
    # judge (ADR 0011, load-bearing since 2026-06-10) computes materiality on every
    # graded alert (rule_materiality input + its own Sonnet soft-tier), so the
    # offline would-be-fire_status accrual is subsumed. Historical shadow columns
    # (materiality_tier / materiality_source / fire_status_mat_shadow) remain in
    # mi_ep_alerts, frozen.

    # Intraday U&R (Undercut & Rally) scan: every 5 min during market hours
    # (gate internally 9:35-15:55 ET). Entry-technique #5 per
    # memory/user_tight_range_entry_techniques.md (Morales/OWL). Depth band is
    # adjacent to support-test (deeper undercut). Telemetry-only shadow phase.
    _scheduler.add_job(
        audit_wrap(_undercut_rally_scan_job, JOB_UNDERCUT_RALLY_SCAN),
        CronTrigger(
            hour="9-15", minute="*/5",
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id=JOB_UNDERCUT_RALLY_SCAN,
        replace_existing=True,
        misfire_grace_time=120,
    )

    # Order-status reconcile: every 15 min during market hours (mon-fri).
    # Polls Alpaca for orders in non-terminal DB status; updates rows where
    # broker state has diverged. Catches silent stops + stuck PENDING_NEW
    # (#123, 2026-05-26). Audit-only — no Telegram. Misfire grace short
    # since the next cycle is only 15 min away.
    _scheduler.add_job(
        audit_wrap(_order_status_reconcile_job, JOB_ORDER_STATUS_RECONCILE),
        CronTrigger(
            hour="9-16", minute="*/15",
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id=JOB_ORDER_STATUS_RECONCILE,
        replace_existing=True,
        misfire_grace_time=300,
    )

    # #150 open-window FINE reconcile: every minute 9:31-9:40 ET (mon-fri). The
    # 15-min cadence above can't resolve WHETHER a stop-limit was WORKING ('new')
    # during the ~9:31-9:33 fillable window vs still PENDING_NEW. That fork —
    # paper fill-engine fail (paper-only) vs acceptance-latency (#142-family, may
    # carry live) — decides #150's live-carry + whether the stop-market mitigation
    # is needed. Reuses the SAME reconcile job (zero order-handling logic touched);
    # the tight cadence times the pending_new->new transition via the
    # order_status_reconciled audit rows. Audit-only, ~10 extra 1-day-scoped polls/day.
    _scheduler.add_job(
        audit_wrap(_order_status_reconcile_job_open, JOB_ORDER_STATUS_RECONCILE + "_open"),
        CronTrigger(
            hour="9", minute="31-40",
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id=JOB_ORDER_STATUS_RECONCILE + "_open",
        replace_existing=True,
        misfire_grace_time=60,
    )

    # 9M EP Pace digest: hourly rollup at 10/11/12 ET (#133, 2026-05-27).
    # Pace alerts (89% of pinged 9M volume on 2026-05-27) aren't realtime
    # actionable — roll them up ONCE at 16:00 ET (whole-day window), matching
    # the entry-technique EOD digest (#168 noise fix, 2026-06-07). Was 3× hourly
    # (10/11/12); operator: anticipation → 1/day EOD. Actual 9M still rides the
    # prompt per-5-min digest in ninem_detector.
    _scheduler.add_job(
        audit_wrap(_9m_pace_digest_job, JOB_9M_PACE_DIGEST),
        CronTrigger(
            # 16:20 — staggered off the 16:00 entry-technique digest so the two
            # EOD rollups don't land the same second (the 16:xx family is spaced).
            hour=16, minute=20,
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id=JOB_9M_PACE_DIGEST,
        replace_existing=True,
        misfire_grace_time=300,
    )

    # EP Judge delta digest: 16:25 ET (#240 / W3, 2026-06-09). PUSH complement to the
    # pull-only judge_delta_review.py / unjustified_demotion_sweep.py — once a day, the
    # names the holistic judge moved UP or DOWN vs our own score's tier land in Telegram
    # judgment-correctness review. Staggered after the 16:20 9m_pace digest (the 16:xx
    # family is spaced). Empty day → no Telegram (shadow until the W2 flip).
    _scheduler.add_job(
        audit_wrap(_judge_delta_digest_job, JOB_JUDGE_DELTA_DIGEST),
        CronTrigger(
            hour=16, minute=25,
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id=JOB_JUDGE_DELTA_DIGEST,
        replace_existing=True,
        misfire_grace_time=300,
    )

    # Market Close Digest flush: 16:55 ET (#479 half-1, operator-ruled fold).
    # The single post-close message — the book read from the database plus every
    # contribution buffered by the folded 16:00–16:30 jobs (see _close_digest_job),
    # as ONE monospace digest. Fires after the 16:45 live_position_update and
    # checks in mi_job_runs that it finished; shares the 16:55 slot with
    # time_stop_scan (independent async jobs).
    _scheduler.add_job(
        audit_wrap(_close_digest_job, "close_digest"),
        CronTrigger(hour=16, minute=55, day_of_week="mon-fri",
                    timezone="America/New_York"),
        id="close_digest",
        replace_existing=True,
        misfire_grace_time=900,
    )

    # Catalyst-downgrade morning digest: 10:10 ET (#143, 2026-05-28).
    # Drains the in-process accumulator from ep_detector. Bundles all the
    # morning's downgrades into one Telegram instead of 5-10 per-ticker
    # alerts. 10:10 vs 10:00 to clear the last EP scan tick in-flight.
    # Audit log retains per-ticker rows for `/rubric` drilldown.
    _scheduler.add_job(
        audit_wrap(_catalyst_downgrade_digest_job, JOB_CATALYST_DOWNGRADE_DIGEST),
        CronTrigger(
            hour=10, minute=10,
            day_of_week="mon-fri", timezone="America/New_York",
        ),
        id=JOB_CATALYST_DOWNGRADE_DIGEST,
        replace_existing=True,
        misfire_grace_time=300,
    )

    # Anthropic low-credit ledger check - 08:00 + 18:00 ET Mon-Fri (credit_ledger.py).
    _scheduler.add_job(
        audit_wrap(_credit_check_job, JOB_CREDIT_CHECK),
        CronTrigger(hour="8,18", minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id=JOB_CREDIT_CHECK,
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # Backup health check: 4:30 AM ET daily — 2.5h after host cron backup
    # (02:00 ET). Telegrams if no `gdrive_backup_success` audit row in the
    # last 36h. Backstops the case where the host cron itself stops firing.
    _scheduler.add_job(
        audit_wrap(_backup_health_check_job, JOB_BACKUP_HEALTH_CHECK),
        CronTrigger(hour=4, minute=33, timezone="America/New_York"),
        id=JOB_BACKUP_HEALTH_CHECK,
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # Post-nightly audit: 5:30 PM ET — theme/cooldown/regime invariants + metrics,
    # after 5:00 nightly data pull so tonight's themes/cooldowns are visible.
    _scheduler.add_job(
        audit_wrap(_post_nightly_audit_job, "post_nightly_audit"),
        CronTrigger(hour=17, minute=30, day_of_week="mon-fri", timezone="America/New_York"),
        id="post_nightly_audit",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Docs-vs-reality drift check: 6:02 PM ET, EVERY DAY (no day_of_week — this compares docs
    # against code/prod state, nothing market-hours-dependent, and docs rot on weekends same as
    # weekdays; deliberately NOT copying the mon-fri trading-day guard other jobs here use).
    # Nightly production twin of `python scripts/live_rules.py --drift-only` (2026-08-29).
    _scheduler.add_job(
        audit_wrap(_post_drift_check_job, "drift_check"),
        CronTrigger(hour=18, minute=2, timezone="America/New_York"),
        id="drift_check",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Baseline refresh: 2:00 AM ET daily — rebuild mi_metric_baselines from
    # trailing 30 days. Idempotent; loss → next refresh recomputes from scratch.
    _scheduler.add_job(
        audit_wrap(_baseline_refresh_job, "baseline_refresh"),
        CronTrigger(hour=2, minute=0, timezone="America/New_York"),
        id="baseline_refresh",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # Monthly backward-check sweep — regime-shift monitor.
    # 2026-05-20 originally shipped at quarterly cadence (#62).
    # 2026-05-22 converted to monthly per user — backward checks ARE the
    # regime-change-detection mechanism, not just methodology tuning.
    # Same scripts as before + #77 Pradeep rally bands. Per-band WR
    # shifts month-over-month surface regime inflections that quarterly
    # would miss by ~60 days. Methodology ship still requires N≥10-30
    # per script per the existing sample-size discipline.
    # 2026-07-01 moved 08:00 -> 18:00 ET (after close) per operator — this heavy
    # telemetry digest was landing on the market-day MORNING. It reads historical
    # backward-check data (no fresh-EOD dependency), so any post-close slot works;
    # runs after the 4:05-5:30 PM EOD jobs and before the 8 PM evening briefing.
    # 2027-01-01 (alert noise row 6): day 1 -> the first SESSION of the month.
    _scheduler.add_job(
        audit_wrap(_monthly_backward_check_sweep_job, "monthly_backward_check_sweep"),
        CronTrigger(day="1-7", day_of_week="mon-fri", hour=18, minute=0, timezone="America/New_York"),
        id="monthly_backward_check_sweep",
        replace_existing=True,
        misfire_grace_time=5 * 3600,  # stays inside the same ET day: the job asks "is TODAY the first session"
    )

    # News source quality drift check (2026-05-21 #71/#72 trigger):
    # Daily 4:30 PM ET (post-market-close, pre-EOD-cleanup at 5pm). Runs
    # the drift detector; emits news_source_quality_drift audit + Telegram
    # when any source's coverage/attribution drops >40pp week-over-week.
    # 24h Telegram dedup so persistent drift doesn't spam — audit row
    # writes daily regardless for durable telemetry.
    # Sunday weekly review also surfaces current 7d quality stats.
    # Quarterly sweep (Feb/May/Aug/Nov 1st) surfaces 90d quarter-wide view.
    _scheduler.add_job(
        audit_wrap(_news_quality_drift_check_job, "news_quality_drift_check"),
        CronTrigger(hour=16, minute=30, day_of_week="mon-fri",
                    timezone="America/New_York"),
        id="news_quality_drift_check",
        replace_existing=True,
        misfire_grace_time=3600,  # 1h grace; missed once is fine, next day runs
    )

    # Theme round-trip outcome validator: 6:00 AM ET daily (Area 2,
    # 2026-05-15). Defense-in-depth secondary catch for hallucinated
    # themes where ≥50% of members are stripped within 3 days of
    # creation. Pure observability; emits theme_high_strip_rate audit
    # + Telegram on first detection per (theme, day).
    _scheduler.add_job(
        audit_wrap(_theme_round_trip_validator_job, "theme_round_trip_validator"),
        CronTrigger(hour=6, minute=0, timezone="America/New_York"),
        id="theme_round_trip_validator",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Crypto RS nightly ingest: 6:00 PM ET mon-sun (crypto trades 24/7; daily
    # cadence is sufficient for our RS surveillance use case). Slots after
    # post_nightly_audit (17:30) so equity ingestion is settled first.
    # Shadow mode (CRYPTO_RS_ENABLED=false) by default — pipeline runs and
    # collects data, but Telegram surfaces stay quiet.
    _scheduler.add_job(
        audit_wrap(_crypto_nightly_ingest_job, "crypto_nightly_ingest", expected_min_rows=10),
        CronTrigger(hour=18, minute=0, timezone="America/New_York"),
        id="crypto_nightly_ingest",
        replace_existing=True,
        misfire_grace_time=3600,  # 1h: history fetch + RS + macro can take 20+ min
    )

    # Crypto category-membership refresh: Sundays 19:00 ET. Hits CG /coins/{id}
    # per universe coin to pull `categories` array — ~250 calls throttled to
    # 30/min = ~10 min of work. Low churn (categories rarely change), so weekly
    # is plenty. Slots after the Sunday nightly_ingest at 18:00.
    _scheduler.add_job(
        audit_wrap(_crypto_category_refresh_job, "crypto_category_refresh", expected_min_rows=50),
        CronTrigger(hour=19, minute=0, day_of_week="sun", timezone="America/New_York"),
        id="crypto_category_refresh",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # Minute volume curves refresh: 6:30 PM ET — rebuild RVOL@T baselines for
    # the top-500 dollar-volume universe. Slots after 6:00 evening briefing.
    # Idempotent; if missed, next run recomputes from scratch.
    _scheduler.add_job(
        audit_wrap(_minute_volume_curves_refresh_job, "minute_volume_curves_refresh", expected_min_rows=50000),
        CronTrigger(hour=18, minute=30, day_of_week="mon-fri", timezone="America/New_York"),
        id="minute_volume_curves_refresh",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Partial-exit scan: 3:45 PM ET (DURING market hours) — Day 3-5
    # partial-profit exits. #361 (2026-06-23): SPLIT OUT of the 4:45 PM
    # live_position_update job. The 4:45 job fires after the 16:00 close, so a
    # partial's stop-replace parked in `pending_replace` until next-session open
    # (both old+new stops reserved the shares → qty_available=0 → partial
    # aborted). At 3:45 the stop-replace settles in ~0.2s and the sell fills.
    # The partial decision LOGIC is unchanged (single source of truth in
    # apply_daily_exit_step); only the trigger time moved. No double-fire: the
    # 4:45 job passes skip_partial_decision=True. Execution-owned (partials
    # touch the broker) → in EXECUTION_OWNED_JOB_IDS. ZoneInfo per #-tz rule
    # (pytz banned).
    # misfire_grace_time=600 (10 min): 3:45 is now the ONLY partial window (the
    # 4:45 job can no longer backstop it, #361). APScheduler's ~1s default would
    # silently DROP the day's partial if the scheduler were briefly busy at
    # 15:45:00. A 10-min grace still fires the partial well within market hours
    # (before the 16:00 close, so the stop-replace settles intraday — the whole
    # point of the split). Cap it at 600s so a long-after-close misfire (which
    # would reintroduce the pending_replace problem) is NOT honored.
    _scheduler.add_job(
        audit_wrap(_partial_exit_scan_job, "partial_exit_scan"),
        CronTrigger(hour=15, minute=45, day_of_week="mon-fri",
                    timezone=ZoneInfo("America/New_York")),
        id="partial_exit_scan",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # Partial-exit scan, HALF-DAY slot: 12:45 PM ET (2026-11-30, TENB 1579). On a 13:00 close the
    # 15:45 slot above fired on a shut market (Fri 2026-11-27): the breakout stall cut cancelled
    # the stop and queued a sale that waited for Monday's open. Same job function; its own window
    # check (`_partial_exit_scan_due`: the 15 min before the REAL close) makes THIS slot a no-op on
    # a regular day and the 15:45 slot a no-op on a half day. 12:45 + the same 600 s grace = 12:55,
    # still inside the session. Execution-owned → in EXECUTION_OWNED_JOB_IDS.
    _scheduler.add_job(
        audit_wrap(_partial_exit_scan_early_close_job, "partial_exit_scan_early_close"),
        CronTrigger(hour=12, minute=45, day_of_week="mon-fri",
                    timezone=ZoneInfo("America/New_York")),
        id="partial_exit_scan_early_close",
        replace_existing=True,
        misfire_grace_time=600,
    )

    # Live position update: 4:45 PM ET — SMA trail + stop updates + summary.
    # #361 (2026-06-23): partials MOVED to partial_exit_scan (3:45 PM) — see
    # the registration above. This job no longer takes partials.
    # PAUSED 2026-05-29 (#151, advisor Option D) after 2 days of automated
    # partial-take failures; RE-ENABLED 2026-06-01 once the restoration
    # conditions were substantively met:
    #   (a) verify-broker-state between steps — SHIPPED as execute_partial_exit
    #       Step-1b verify-stop-live (poll-confirm replacement stop live before
    #       the sell). The "architectural split" refactor was cosmetic; the
    #       safety substance is in. Plus 2026-06-01: sub-penny stop rounding at
    #       the replace boundary + false-naked-on-replace-failure fix + #150
    #       share-reservation sell-retry.
    #   (b) Preflight Gate G6 — replace_order paper-Alpaca smoke in deploy. OK
    #   (c) Outcome-history circuit breaker — the cron calls execute_partial_exit
    #       with force=False (default), so the breaker guards this UNATTENDED
    #       path (vs /partialnow's force=True attended bypass). OK
    # Validated 2026-06-01: 2 paper integration-test passes + CRSR/RCAT
    # /partialnow clean. Watch the first unattended automated partial (~FPS Day 3).
    _scheduler.add_job(
        audit_wrap(_live_position_update_job, "live_position_update"),
        CronTrigger(hour=16, minute=45, day_of_week="mon-fri", timezone="America/New_York"),
        id="live_position_update",
        replace_existing=True,
    )

    # 9M EP intraday scan: every 5 min, 9:30 AM – 4:00 PM ET (regular session)
    _scheduler.add_job(
        audit_wrap(_9m_scan_job, "9m_ep_scan"),
        CronTrigger(hour="9-15", minute="*/5", day_of_week="mon-fri", timezone="America/New_York"),
        id="9m_ep_scan",
        replace_existing=True,
    )

    # Cross-strategy unified allocator (#31) Phase 1A — SHADOW.
    # 09:28 ET (#312 Step A, 2026-10-10): BEFORE the 09:31 ORB submits, so the
    # ranking is taken against the pre-entry book (it ran at 09:35 for five
    # months and double-counted the morning's fills — see the job docstring).
    # Contention: no other once-a-day job fires at :28 (ep_scan is */5 and never at :28, the ORB
    # bar stream wakes at 09:30, ep_scan_open at 09:31). The every-minute
    # execution watchdogs (stuck_fill_watchdog, stop_ack_timeout_watchdog) DO fire
    # at 09:28:00 — exactly as they did at 09:35:00, so the move adds no new
    # contention; the job is a handful of DB reads and row stamps (43 runs in
    # mi_job_runs over 60 days, all success, 20-543 ms each). misfire_grace_time
    # = 90 s is the pre-open bound: a stalled loop may start it as late as
    # 09:29:30 but never at or after 09:30, so a late run still reads a book
    # with no same-day fills in it. Past the grace it is SKIPPED and paged
    # (#672), and the recovery sweep never re-runs it — it excludes every
    # execution-owned id — so a miss can never re-run after the fills.
    # Fail-open stays: the job's own try/except pages and returns.
    _scheduler.add_job(
        audit_wrap(_unified_allocator_shadow_job, "unified_allocator_shadow"),
        CronTrigger(hour=9, minute=28, day_of_week="mon-fri", timezone="America/New_York"),
        id="unified_allocator_shadow",
        replace_existing=True,
        misfire_grace_time=90,
    )

    # HUD auto-refresh: hourly during market hours — edits the pinned message in-place.
    # Weekdays only; outside market hours /hud works on-demand but the scheduler doesn't push.
    _scheduler.add_job(
        audit_wrap(_hud_refresh_job, "hud_refresh"),
        CronTrigger(hour="9-15", minute=0, day_of_week="mon-fri", timezone="America/New_York"),
        id="hud_refresh",
        replace_existing=True,
    )

    # Apply the service-role job partition BEFORE the scheduler runs (#256 W2).
    # combined (default) = no-op; execution/intelligence drop the jobs they don't
    # own, fail-loud on a partition mistake. Read role here (not at import) so
    # tests can exercise both sides.
    from agents.market_intelligence.constants import SERVICE_ROLE as _ROLE
    _apply_role_partition(_scheduler, _ROLE)

    # #672 — a skipped job must be loud. Registered BEFORE .start() so a miss during
    # the very first scheduling pass is caught too.
    global _missed_loop
    # get_RUNNING_loop, not get_event_loop: the listener is sync and schedules its
    # flush with `_missed_loop.create_task`, which is a SILENT no-op on a loop that
    # is not running. get_event_loop would happily hand back a foreign/idle loop and
    # every miss would then log one line and do nothing else — an absence-shaped
    # failure inside the very guard built to end an absence-shaped failure. The live
    # call site is inside `async def startup()`, so this always binds the real loop;
    # the probes and tests that call start_scheduler() from sync code take the
    # fallback and say so.
    try:
        _missed_loop = asyncio.get_running_loop()
    except RuntimeError:
        _missed_loop = None
        logger.warning("start_scheduler() ran outside a running event loop — missed "
                       "jobs will be LOGGED but not recorded or sent (#672).")
    _scheduler.add_listener(_on_job_missed, EVENT_JOB_MISSED)

    _scheduler.start()
    logger.info("Market Intelligence scheduler started (ET timezone)")

    # One-shot post-boot order reconcile (#123, 2026-05-26): closes the
    # deploy-during-market-hours gap where a container restart loses live
    # WebSocket trade_update events. Runs 60 seconds after boot to let
    # Alpaca clients finish their dual-account verification first.
    # Boot reconcile is EXECUTION-owned (#256 W2) and registered AFTER the
    # partition pass + .start(), so gate it on role directly here rather than
    # relying on removal. combined/execution add it; intelligence skips it.
    from agents.market_intelligence.constants import runs_execution_jobs as _runs_exec
    now_et_for_boot = datetime.now(_ET)
    if (_runs_exec() and now_et_for_boot.weekday() < 5
            and _dt_time(9, 30) <= now_et_for_boot.time() <= _dt_time(16, 5)):
        _scheduler.add_job(
            audit_wrap(_order_status_reconcile_job, JOB_ORDER_STATUS_RECONCILE + "_boot"),
            "date",
            run_date=now_et_for_boot + timedelta(seconds=60),
            id=JOB_ORDER_STATUS_RECONCILE + "_boot",
            replace_existing=True,
            misfire_grace_time=600,
        )

    # SIGTERM handler — wait for in-flight jobs to reach their finally path
    # before exiting. Without this, Docker stop/restart kills `await` inside
    # audit_run mid-job → mi_job_runs row stuck at status='running' (the
    # stale-row reaper at startup catches these but it's hygiene; this is
    # prevention).
    #
    # Registration order (advisor flag 2026-05-08): try asyncio loop's
    # add_signal_handler first — composes with uvicorn's own signal
    # handling instead of competing via signal.signal which uvicorn
    # may overwrite. Falls back to signal.signal on Windows / no running
    # loop. Stale-row reaper at startup is the backup if both fail.
    import signal
    import asyncio as _asyncio

    def _trigger_shutdown():
        logger.info("SIGTERM received — graceful shutdown (waiting for in-flight jobs)")
        if _scheduler and _scheduler.running:
            _scheduler.shutdown(wait=True)
            logger.info("Scheduler shutdown complete")

    try:
        loop = _asyncio.get_running_loop()
        loop.add_signal_handler(signal.SIGTERM, _trigger_shutdown)
        logger.info("SIGTERM handler registered via asyncio.add_signal_handler")
    except (RuntimeError, NotImplementedError) as e:
        # No running loop (e.g. called from sync context) or Windows.
        # Fall back to signal.signal — works in main thread of main interpreter.
        try:
            signal.signal(signal.SIGTERM, lambda signum, frame: _trigger_shutdown())
            logger.info(f"SIGTERM handler registered via signal.signal (loop unavailable: {e})")
        except (ValueError, OSError) as e2:
            logger.warning(
                f"Could not register SIGTERM handler "
                f"(asyncio: {e}; signal: {e2}). Stale-row reaper is the backup."
            )

    return _scheduler


def get_scheduler_status() -> dict:
    """Return scheduler state: EP scan active flag and next fire times for key jobs."""
    next_jobs = []
    scheduler_running = _scheduler is not None and _scheduler.running
    if scheduler_running:
        for job_id in [JOB_NIGHTLY_DATA_PULL, JOB_EVENING_BRIEFING, JOB_MORNING_BRIEFING]:
            job = _scheduler.get_job(job_id)
            if job and job.next_run_time:
                next_jobs.append({
                    "id": job_id,
                    "next_run": job.next_run_time.isoformat(),
                })
    # EP scan window is 7-10 AM ET, controlled by cron (not a flag)
    from agents.market_intelligence.collector import _ET
    now_et = datetime.now(_ET)
    in_scan_window = 7 <= now_et.hour < 10 and now_et.weekday() < 5
    return {
        "ep_scan_active": in_scan_window,
        "scheduler_running": scheduler_running,
        "next_jobs": next_jobs,
    }


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown()
        logger.info("Scheduler stopped")
