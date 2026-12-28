"""
Weekly system self-audit.

Pulls 7 days from every tracking system, aggregates to summary statistics
(the LLM never sees raw rows — that's a token trap), hands the summary to
Claude Sonnet for synthesis, sends a Telegram digest, persists to
mi_system_reviews so next week's run can grade its own prior suggestions.

THE SHAPE OF THE MESSAGE (#662, operator 2026-09-14): an ACTION HEAD — the week's items
that need his decision or my work, or the one sentence "Nothing needs you this week." —
then one line naming every surface that was checked, then everything else inside an
expandable Telegram quote (the fold). Three rules the head enforces: an item the system has
recorded as dealt with is never an open anomaly; a check that no data can change is never
"pending"; a trailing-window number carries its rule era and n or is suppressed.
`compose_report` / `render_review_html` are the pure pieces; `_assemble_report` sorts.

#700 (operator 2026-10-11, *"even if something doesnt need me, if it's informative it can still include so
don't need to remove everthing but remove noise as much as possible"*): the MESSAGE carries what informs and
stops repeating what did not change. Every section still runs, every metric is still computed and stored
in `mi_system_reviews` exactly as before; each section now yields its FULL text (stored as
`report.full_md`) and a compact MESSAGE text (`fold`). Design + decision table:
docs/design/weekly_review_noise_700.md.

Entry points:
  run_weekly_review() — called by scheduler and on-demand route.
"""
from __future__ import annotations

import json
import logging
import os
import re
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import anthropic
from shared.llm_client import make_async_anthropic

from agents.market_intelligence.ep_rubric import (
    old_scale_mark as _ep_old_scale_mark, shown_score as _shown_ep_score,
)
from agents.market_intelligence.briefing import send_telegram_message
from agents.market_intelligence.failure_policy import advisory_fail_open
from agents.market_intelligence.db import (
    get_setup_era_trades,
    get_setup_performance_review,
    get_active_cooldowns,
    get_audit_log,
    get_closed_pnl_by_account_mode,
    get_correlation_clusters,
    get_engine_vs_judge_theme_rows,
    get_ep_outcomes,
    get_job_runs_for,
    get_judge_graded_alert_flags,
    get_latest_regime,
    get_latest_system_review,
    get_weekly_theme_churn,
    insert_system_review,
)

logger = logging.getLogger(__name__)
_ET = ZoneInfo("America/New_York")


def _utcnow() -> datetime:
    """The aggregators' clock, as one seam so an offline regeneration can pin it."""
    return datetime.now(timezone.utc)

_WINDOW_DAYS = 7
# 2800 (was 1200, 2026-08-09 #543 nightly truncation check): this ceiling was ALREADY bounded
# once. 5/17-7/05 (11 calls on claude-sonnet-4-6) sat at exactly 1200 on 10/11 calls (91%) — the
# prompt was asking for more than it had room for. #306 (7/05) and #412 (7/06) moved mfe_capture
# and the Reviews-ready list OUT of this LLM call into deterministic appendices (see
# run_weekly_review below); the very next 4 calls (7/12-8/02, still sonnet-4-6) landed at
# 971-1103, 0/4 at cap — the fix worked. The 8/09 call broke it again, but NOT the same way: it
# is the FIRST call on claude-sonnet-5 (SYSTEM_REVIEW_MODEL auto-resolved via RESOLVED_ROLES,
# "sonnet" tier) and hit the cap on its only try. Same model-swap verbosity jump as postmortem
# and ep_catalyst_grade, not a relapse of the pre-7/05 unbounded ask. 2800 = ~2.5x the largest
# response this caller has ever actually completed (1103, from the post-bound-the-ask period) —
# matching the headroom postmortem was raised to in the same incident, not a guessed round
# number. The single sonnet-5 sample is CENSORED (cut off at 1200) — true new-model need is
# unknown beyond "more than 1200". WATCH: next Sunday 8:00 ET run (1 call); if it lands at
# exactly 2800, the cap is not the constraint and the next move is bounding the ask again
# (candidates: the drift/strategy-promotion/shadow-ORB/silent-failures sections in the
# system prompt below), not a further raise.
from shared.llm_models import SYSTEM_REVIEW_MODEL as _MODEL
from shared.output_ceilings import max_tokens_for
from shared.llm_response import is_truncated
from shared import llm_thinking
_MAX_TOKENS = max_tokens_for("system_review_weekly")

_SYSTEM_PROMPT = """You are Apollo's weekly self-auditor. You review metrics from \
a momentum/EP trading assistant and surface, FACTUALLY, what's working and what \
telemetry anomalies merit a look. You do NOT diagnose bugs or propose code/threshold \
changes — this review repeatedly produced confident-but-WRONG "bugs" and regressive \
"fixes" off telemetry it can't fully interpret (a DESIGNED earnings-override read as an \
"enforcement bug"; an already-hotfixed scan error re-flagged as open). Your job is to \
SURFACE anomalies for the operator to verify, NOT to PRESCRIBE.

Methodology context (NON-NEGOTIABLE — proposals contradicting these get rejected):
- Pradeep Bonde / Qullamaggie momentum doctrine: lose-small / win-big.
  20% win rate × 10R per winner is excellent; win-rate alone is misleading.
  Edge is measured in R-expectancy and profit factor, not pos_rate.
- HOLD WINNERS, stop losers fast. Do NOT propose mandatory partials based
  on gap size — Pradeep methodology lets winners run; auto-partial on
  a +15% gap is a methodology violation regardless of how the math looks.
- Tight defined stop on Day 0; manage via SMA trail + breakeven, not
  time-based exits.
- N=3 trade samples are statistical noise — do not propose changes from
  single-week trade outcomes; require ≥30 closed trades or ≥60 days of
  telemetry for any cohort-driven recommendation.

Rules for flagging anomalies (you SURFACE facts; you do NOT diagnose bugs or prescribe fixes):
- Before proposing a "new" guardrail, check `recent_changes` in the metrics
  JSON. If the change shipped within the last 30 days, do NOT re-propose;
  instead note it shipped and observe whether the metric improved.
- Do NOT speculate on bugs from circumstantial data (e.g. "this loss might
  be a duplicate-exit bug"). Only flag bugs that are SUPPORTED by audit
  events in `audit_errors`. If audit log is silent on a behavior, the
  behavior was nominal.
- Distinguish skipped/blocked alerts from actual trade attempts. If `36`
  EPs were 33 max_positions blocks + 3 actual entries, the cohort is N=3,
  not N=36. Cite the active cohort, not the alert volume.
- An anomaly may be (a) a DESIGNED mechanism (earnings-override admitting a sub-65
  name; conviction-floor flooring gap+catalyst to HIGH; r3 blocking a Day-1 RE-ENTRY
  AFTER a stop; partial-exit retries), (b) ALREADY RESOLVED (a hotfix may have landed
  mid-week — if an error type's count drops to 0 after a date, treat it as likely-resolved,
  NOT open), or (c) KNOWN-IN-FLIGHT (an open task / data-gated review). For EVERY anomaly:
  cite the count, then state it is UNVERIFIED and must be checked against audit ground
  truth + designed-mechanism + resolution status before any action. NEVER assert a bug;
  NEVER propose a fix.

Output exactly this structure, in this order, with these exact section headers:

✅ *Working*
• 3 bullets, each grounded in a specific number from the data

⚠️ *Anomalies to verify* — UNVERIFIED; do NOT act before checking ground truth
• Up to 3 bullets, each grounded in a specific number. State the OBSERVATION only. For
  each, note it may be a designed mechanism / already-resolved / known-in-flight and needs
  verification. NO bug assertions, NO proposed fixes.

🔁 *Last week:*
One sentence: did last week's flagged anomalies persist or clear this week? \
If the relevant metric improved, say so with the delta. If unchanged, assume \
the change was not implemented. Do NOT claim you know whether code was deployed.

Rules:
- No fluff, no filler headers beyond the three above (✅ Working, ⚠️ Anomalies to verify, 🔁 Last week).
- Max 350 words total.
- Every bullet must cite a number from the metrics JSON.
- Keep Telegram Markdown: *bold*, `code`, no tables.
- When `postmortem_best` or `postmortem_worst` is present, weave one concrete insight from each into the ✅/⚠️ sections (e.g. "{ticker}'s exit followed through {pnl}…"). Do not paste the full postmortem — extract the takeaway.
- A CLOSED trade's `skip_reason` is a POST-ENTRY re-entry block (the trade already entered AND exited) — NEVER the entry gate. Do NOT infer "blocked signal traded through" / "block fired but didn't prevent fill" / a missing enforcement from it: a fill-then-reentry-block ordering is enforcement working as designed (#228). The postmortem already labels this explicitly — read its "Post-entry note" line and do not re-cast it as an anomaly.
- When `anomalies.l3_drifts.count > 0`, append a "📉 *Drift:*" line after 🔁 listing up to 3 metrics whose from_band → to_band transition this week (silent during the week, surfaces here only). Use the format `metric_name: from_band→to_band (current vs p50)`. If a transition has `recent_change_hint`, append `— ⚠ may be intentional (improvement landed {hint})` to that line so the operator interprets the drift as deliberate-improvement-settle rather than regression. Do not invent transitions if the count is 0; omit the line entirely.
- `anomalies.l1_invariants` and `anomalies.l2_anomalies` already pinged Telegram during the week — cite their counts in ⚠️ *Anomalies to verify* if non-zero so the user sees the week's invariant/anomaly footprint at a glance.
- The `crypto` field in the metrics is surfaced separately as a deterministic appendix below your output. Do NOT mention crypto in the four sections above — that surface is handled.
- The `mfe_capture` field (W3 winner-harvest KPI) is likewise surfaced as a deterministic appendix. Do NOT restate it in the four sections above, and do NOT propose management/exit changes from it — it is an operator-gated tuning input.
- `strategy_promotions` and `audit_errors` are rendered deterministically BELOW your output (#662 — a hold-by-ruling and a dispositioned incident were being narrated as pending/open). Do NOT render a promotion-check or silent-failures section yourself; you may still cite `audit_errors` counts in ⚠️ *Anomalies to verify* per the rules above.
- `ep_outcomes.by_tier` / `by_catalyst` win rates are the ALERT cohort's forward-return hit rate (`fwd_1w_pct > 0` per alert), NOT a trade win rate — `ep_outcomes.traded` is how many were actually traded, and that is the only cohort a trading read may cite. Never quote a by-tier/by-catalyst rate as if it described trades.
- When `shadow_orb.paired_closed_total >= 10`, append a "📐 *Shadow ORB:*" line after 🔁 summarizing 5-min vs 1-min ORB telemetry. Cite `entered` / `no_entry` counts and the top `by_shape` entry's `per_alert_delta` (e.g. "12 5m entries, 4 no-entry; bounce 9m delta +0.4 R over 8 paired"). Note: by-shape deltas are 9M-cohort only — `shape_tag` is NULL on MAGNA53 rows. If `paired_closed_total < 10`, omit the line entirely (insufficient signal).
- The `pending_reviews` field (data-gated "Reviews ready") is surfaced separately as a deterministic appendix below your output (#412 — the titles are actionable and must not be truncated). Do NOT render a Reviews-ready section yourself.
- `audit_errors.top_types[].disposition` is already decided in code (`live` / `quiet` / `recovered` / `closed` / `refused`); only `live` is an open concern. Never call a `refused`, `recovered`, `closed` or `quiet` type live-concerning.
- When `drift_check.unverified_n > 0`, append a "📄 *Docs drift (unverified):*" section after 🔁 listing up to 3 entries from `drift_check.unverified_claims` as `<where>: <words>`. These are dated doc claims the nightly drift check could not mechanically confirm or refute — NOT bugs, NOT errors; do not fold them into ⚠️ *Anomalies to verify* or 🔴 *Silent failures*. `drift_check.drift_n` (contradictions the nightly check could prove) already Telegrams separately every night it is non-zero — do NOT restate it here, cite `unverified_n` only. If `drift_check` is missing or `unverified_n == 0`, omit the section entirely.
"""


async def run_weekly_review(window_days: int = _WINDOW_DAYS) -> dict:
    """Execute the weekly review: gather, aggregate, synthesize, persist, send."""
    from agents.market_intelligence.collector import et_today
    today = et_today()
    window_start = today - timedelta(days=window_days)

    metrics = await _gather_and_aggregate(window_start, today, window_days)
    # #700: "last week" is the row dated at or before `window_start`, NOT the newest row - an on-demand
    # `weekly review` upserts a row dated that day, and comparing a Sunday run against a Wednesday run
    # would hide the week. A failed fetch fails toward PRINTING (change detection treats a missing prior
    # as "everything is new"), never toward silence.
    try:
        prior = await get_latest_system_review(window_days, on_or_before=window_start)
    except Exception:  # loud-ok: logged; the review prints every section when it has no prior
        logger.exception("weekly review: prior-review fetch failed - every change-only section will print")
        prior = None

    summary = await _synthesize(metrics, prior)

    # #662 (operator 2026-09-14: "info dense, data dense, most weeks there's not much action —
    # make it high signal and highlight action"). The message is now TWO tiers: a HEAD that is
    # nothing but the week's action items — or one sentence saying there are none — and a FOLD
    # (an expandable Telegram quote) holding every section the review used to open with. Every
    # section still runs and every number is still computed and persisted; only the order and
    # the labelling changed. What was suppressed, and by which rule, rides in metrics["report"].
    head_md, fold_md, report = await _assemble_report(metrics, summary, window_start, today, prior=prior)
    metrics["report"] = report

    review = {
        "review_date": today.isoformat(),
        "window_days": window_days,
        "regime": metrics.get("regime", {}).get("current"),
        "summary": summary,
        "metrics": metrics,
        # legacy key/column name — now holds last week's ⚠️ anomalies for the 🔁 check
        "suggestions": _extract_anomalies(summary),
    }
    await insert_system_review(review)

    # ⚠ SEND AS HTML (2026-08-30: the legacy-Markdown send failed to parse and the operator
    # read the digest stripped). The head converts through `md_to_html` — the documented
    # migration path — and the fold is wrapped in the one HTML construct Telegram folds:
    # `<blockquote expandable>`. See `render_review_html` for why the fold carries no code
    # markup.
    await send_telegram_message(render_review_html(head_md, fold_md), parse_mode="HTML")

    logger.info(f"Weekly review complete: {window_start}..{today} — "
                f"{report['needs_you']} for him, {report['needs_me']} for me, "
                f"{len(report['suppressed'])} suppressed")
    return review


# ── #662 report assembly: ACTION head + folded detail ─────────────────────────────────────────

_HEAD_TITLE_CAP = 110     # a review title longer than this wraps a phone three times


def _compact(name: str, fallback, make):
    """`make()`, or `fallback` when it raises (logged). One policy for every message compaction: a
    renderer bug costs that section its compaction, never its content - the caller passes the section's
    FULL text (or a tuple whose text is the full text) as the fallback."""
    try:
        return make()
    except Exception:
        logger.exception(f"{name} compaction failed - the message carries the full text")
        return fallback


async def _assemble_report(metrics: dict, summary: str, window_start: date, today: date,
                           prior: dict | None = None) -> tuple[str, str, dict]:
    """Run every section, sort each into the head (needs a decision or my work THIS week) or
    the fold (everything else), and record what was suppressed and why. Each section is
    error-wrapped exactly as before: one renderer failing costs its own lines, never the
    digest. Returns (head_md, fold_md, report_meta).

    #700: every section yields up to three things - its FULL text (`full`, stored as
    `report.full_md`), its MESSAGE text (`fold`: compact, or empty when nothing about it changed
    since `prior`), and an "also checked" phrase. `prior` is last week's stored row (None = no
    comparison possible: every change-only section PRINTS, never hides). A compaction that raises
    falls back to the section's full text - the failure costs the compaction, never the content."""
    needs_you: list[tuple[int, str]] = []    # (item count, block) - a block may be several lines
    needs_me: list[str] = []
    checked: list[str] = []                   # the "also checked" clause - one phrase per surface
    unchanged: list[str] = []                 # phrases of change-only sections that did NOT print
    fold: list[str] = []                      # the MESSAGE text (what the reader sees)
    full: list[str] = []                      # the FULL text (stored whole as `report.full_md`)
    suppressed: list[dict] = []
    changes: list[dict] = []                  # decision log: one entry per change-only section
    snapshot: dict = {}                       # what NEXT week's run compares against (never a windowed count)

    def log(section: str, shown: bool, why: str) -> None:
        changes.append({"section": section, "shown": bool(shown), "why": str(why)[:200]})

    def note(phrase: str, shown: bool) -> None:
        """A change-only section's phrase for the head: named on the checked line when its block printed,
        under `unchanged since last week` when it did not."""
        (checked if shown else unchanged).append(phrase if shown else _unchanged_form(phrase))

    regime = metrics.get("regime", {}).get("current") or "Unknown"
    header = (f"🧠 *Weekly review — {window_start.strftime('%b')} {window_start.day}–{today.day}* "
              f"· regime {regime}")
    # the event key several sections share: did a trade CLOSE this week? (a 90-day / all-time view over
    # the closed-trade cohort cannot change otherwise - and never key on a windowed count, it slides).
    # ⚠ The loser / post-mortem lists are keyed on the ALERT date, so they miss a trade alerted earlier
    # and held across the week boundary that closes now; the live closed-trade count (all-time, compared
    # with the one stored in last week's snapshot) and the partial-taken winners that closed in the
    # window are the other two signals. It is settled below, once the replay run has the count.
    alert_window_close = bool((metrics.get("loser_breakdown") or {}).get("losers")
                              or metrics.get("postmortem_best") or metrics.get("postmortem_worst")
                              or (metrics.get("mfe_capture") or {}).get("window_closes"))

    # 1. Data-gated reviews whose threshold flipped. A ripe review is MY work first - I run it and
    #    he hears only its result (scripts/operator_asks.py, the SoT for what waits on him: "GATED
    #    REVIEWS NOW READY: MY WORK IS DUE, NOT HIS ANSWER"; operator 2026-09-08, never ask what is
    #    not his). The head counts them under Needs me; the full list (#412, never truncated)
    #    leads the fold.
    try:
        pr = metrics.get("pending_reviews") or {}
        ready_n = len(pr.get("ready") or [])
        block = _format_pending_reviews_section(pr, today=today)
        if block:
            needs_me.append(f"{ready_n} data-gated review(s) ripe — I run each and bring you only "
                            f"its result (listed below)")
            fold.insert(0, block)
            full.insert(0, block)
        checked.append(f"reviews: {ready_n} ripe" + (" (above)" if ready_n else "")
                       + f", {pr.get('pending_count') or 0} still accruing")
    except Exception:
        logger.exception("pending-reviews section render failed")

    # 2. Silent failures - only a row the system has NOT recorded a disposition for is open. The
    #    message collapses repeated rows to one line per type (#700); `metrics` and `suppressed`
    #    keep every row.
    try:
        ae = metrics.get("audit_errors") or {}
        types = ae.get("top_types") or []
        open_rows = [d for t in types for d in (t.get("rows") or []) if d.get("disposition") == "live"]
        if not any("rows" in t for t in types) and types:
            # An older metrics shape (no dispositions) - fail toward surfacing, and say so.
            needs_me += [f"{t['event_type']} ×{t['count']} (last seen {t.get('last_seen')}) — "
                         f"disposition unknown, older metrics shape" for t in types]
        # one line per TYPE (11-29: one Friday-morning incident wrote 25 live rows and the head
        # listed every one, burying the rest of the review) - the fold keeps the detail
        for t in types:
            needs_me += _live_lines(
                t.get("event_type") or "?", t.get("rows") or [],
                lambda d: (f"{d['why']} — no re-run or hand-close in the job ledger" if d.get("job_id") else d["why"]))
        suppressed += ae.get("dispositioned") or []
        n_rows = ae.get("total") or 0
        if n_rows:
            checked.append(f"errors: {n_rows} row{'s' if n_rows != 1 else ''}, "
                           f"{len(open_rows)} open" + (" (above)" if open_rows else ""))
        else:
            checked.append("errors: none")
        sf = _format_silent_failures_section(ae)
        if sf:
            full.append(sf)
            fold.append(_compact("silent-failures", sf, lambda: _silent_failures_message(ae)))
    except Exception:
        logger.exception("silent-failures section render failed")

    # 3. Strategy promotions - a strategy that IS eligible is his sign-off; a metric still
    #    accruing is the fold; a hold-by-ruling is neither pending nor deferred. The message
    #    prints a ladder row only when it is new or moved since last week (#700).
    try:
        sp = metrics.get("strategy_promotions") or {}
        ready = [c for c in sp.get("checks") or [] if c.get("eligible") and c.get("next_phase")]
        for c in ready:
            needs_you.append((1, f"• strategy `{c['strategy_id']}` is ready to move "
                                 f"{c.get('current_phase')} → {c['next_phase']} — your sign-off: "
                                 f"`/strategy {c['strategy_id']} promote`"))
        promo, held = _format_promotion_section(sp)
        suppressed += [{"what": f"{h} promotion blocker", "rule": "held by operator ruling — "
                        "no data can change it, so it is not pending"} for h in held]
        n_accruing = sum(1 for c in sp.get("checks") or []
                         if c.get("next_phase") and not c.get("eligible")
                         and c["strategy_id"] not in held)
        checked.append(f"promotions: {len(ready)} ready" + (" (above)" if ready else "")
                       + f", {n_accruing} accruing" + (f", {len(held)} held by ruling" if held else ""))
        if promo:
            prior_checks = _prior_as(prior, list, "metrics", "strategy_promotions", "checks")
            full.append(promo)
            # the full text always carries a ladder row, so a failed compaction counts as shown
            msg, why, shown = _compact("promotion", (promo, "compaction failed", True),
                                       lambda: _promotion_message(sp, prior_checks))
            fold.append(msg)
            log("promotions", shown, why)
    except Exception:
        logger.exception("promotion section render failed")

    # 4. The LLM narrative - UNVERIFIED by its own label, so it opens the fold, never the head.
    #    #700: the ⚠️ "anomalies to verify" bullets are checked by the job against the record it
    #    already holds; what the record settles is said so in one line, the rest is MY work (a head
    #    count only - the bullets stay in `report.full_md`, never a finding). The LLM's own Drift /
    #    Docs-drift wording is re-rendered from the metrics. The prompt is untouched; the full summary
    #    is stored.
    full.append(summary)
    try:
        blocks, me_line, narrative_suppressed = _narrative_message(summary, metrics)
        fold += blocks
        if me_line:
            needs_me.append(me_line)
        suppressed += narrative_suppressed
    except Exception:
        logger.exception("narrative compaction failed - the narrative folds verbatim")
        fold.append(summary)

    # 4b. Replay-regression RUNS here, ahead of the setup review: its live closed-trade count is half of
    #     the "did a trade close this week" key. Its text is appended at section 7, where it always sat.
    rr: dict = {}
    try:
        from agents.market_intelligence.replay_regression import run_replay_regression
        rr = await run_replay_regression("live", persist=True)
    except Exception:
        logger.exception("replay-regression run failed")
    live_closed_n = (rr.get("fingerprint") or {}).get("n") if isinstance(rr, dict) else None
    live_closed_n = live_closed_n if isinstance(live_closed_n, int) else None
    prev_n = _prior_as(prior, int, "metrics", "report", "snapshot", "live_closed_n")
    closed_known = True                       # a close is ESTABLISHED (vs printed because we cannot tell)
    if alert_window_close:
        closed_this_week, closed_why = True, ("a trade alerted this week closed, or a partial-taken "
                                              "winner closed in the window")
    elif live_closed_n is None:
        closed_this_week, closed_known, closed_why = True, False, (
            "live closed-trade count unavailable - printed, never hidden")
    elif prev_n is None:
        closed_this_week, closed_known, closed_why = True, False, (
            "no stored closed-trade count from last week to compare - printed, never hidden")
    elif live_closed_n != prev_n:
        closed_this_week, closed_why = True, (
            f"the live closed-trade count moved {prev_n} -> {live_closed_n} (a trade alerted earlier closed)")
    else:
        closed_this_week, closed_why = False, (
            f"no close: {live_closed_n} live closed trades, same as last week")
    if live_closed_n is not None:
        snapshot["live_closed_n"] = live_closed_n

    # 5. STANDING setup review (operator 2026-08-02) - its QUESTIONS are his; the table folds, and
    #    (#700) prints only the week a trade closed or a question exists - it is a 90-day view over
    #    the closed-trade cohort and cannot move otherwise.
    try:
        table, asks = await _setup_performance_review()
        for a in asks:
            needs_you.append((1, f"• setup question — {a}"))
        if table:
            full.append(table)
            if closed_this_week or asks:
                fold.append(_compact("setup review", table,
                                     lambda: _setup_review_message(table, closed_known and closed_this_week)))
    except Exception:
        logger.exception("setup-performance section render failed")
    log("closed_this_week", closed_this_week,
        f"{closed_why} - setup review and replay-regression print" if closed_this_week
        else f"{closed_why} - setup review and replay-regression stay in the full text")

    # 6. Kill/scale bands (#275, safeguards.md) - the verdict is the signed safeguard's own
    #    line, untouched; #662 adds the rule-era clause beside its trailing windows. A band
    #    other than HOLD is an action; an unchanged HOLD is one phrase on the checked line (#700).
    try:
        band_block, band, action_line, snap = await _band_section(today)
        found, prev_band = _prior_value(prior, "metrics", "report", "snapshot", "band")
        if snap is None:
            show_band, why = True, "band unavailable - printed"
        elif band != "HOLD":
            show_band, why = True, f"band {band} is an action"
        else:
            show_band, why = _changed(found, snap, prev_band)
            if not show_band:
                why = (f"unchanged: {band}, {'override active' if snap['override_active'] else 'no override'}, "
                       f"{'at floor' if snap['at_floor'] else 'below the sample floor'}")
        if band_block:
            full.append(band_block)
            if show_band:
                fold.append(band_block)
        if band and band != "HOLD":
            needs_you.append((1, f"• kill/scale band is {band} — {action_line}"))
        note(f"bands: {band or 'unavailable'}", show_band)
        log("bands", show_band, why)
        if snap is not None:
            snapshot["band"] = snap
    except Exception:
        logger.exception("kill/scale band section render failed")

    # 7. Early-window drift (#454) and replay-regression (#302): trailing windows over the
    #    same cohort - both carry the era clause or suppress their numbers. #700: the early-window
    #    line exists for the weeks BEFORE the bands have 20 trades, so at the floor the band section
    #    owns the number; replay-regression is event-keyed (a trade closed this week).
    try:
        drift_section, drift_suppressed, n_drift, band_floor = await _early_window_drift_parts(today)
        at_floor = n_drift >= band_floor
        if drift_section:
            full.append(drift_section)
            if at_floor:
                log("early_window_drift", False, f"n={n_drift} >= {band_floor}, at floor: bands own it")
            else:
                fold.append(drift_section)
                log("early_window_drift", True, f"n={n_drift} is below the {band_floor}-trade band floor")
        if drift_suppressed:
            suppressed.append(drift_suppressed)
    except Exception:
        logger.exception("early-window drift section render failed")
    try:
        if rr.get("lines"):
            replay_full = "\n".join(rr["lines"]).strip("\n")
            full.append(replay_full)
            # a failed replay run must stay visible whatever the week - silence has to mean "nothing wrong"
            if closed_this_week or rr.get("error"):
                fold.append(_compact("replay-regression", replay_full,
                                     lambda: "\n".join(_replay_message_lines(rr["lines"])).strip("\n")))
        if rr.get("suppressed"):
            suppressed.append(rr["suppressed"])
    except Exception:
        logger.exception("replay-regression section render failed")

    # 8. The rest of the deterministic appendices - the week's losers, the W3 KPI, the judge
    #    roll-up, missed opportunities, crypto, the 2nd-opinion line, the cost envelope. Each
    #    folds; the three that can carry an action (crypto ready to flip · spend over budget ·
    #    2nd-opinion disagreement over the review bar) surface it.
    try:
        lb = metrics.get("loser_breakdown") or {}
        s = _format_loser_section(lb)
        if s:
            full.append(s)
            fold.append(_compact("loser", s, lambda: _loser_message(lb)))
    except Exception:
        logger.exception("loser section render failed")
    try:
        mfe = metrics.get("mfe_capture") or {}
        s = _format_mfe_capture_section(mfe)
        if s:
            full.append(s)
            show_mfe, why = _mfe_changed(mfe, prior)
            if show_mfe:
                fold.append(s)
            else:
                unchanged.append(f"winner capture {mfe.get('capture_pct')}%")
            log("mfe_capture", show_mfe, why)
    except Exception:
        logger.exception("mfe capture section render failed")
    try:
        jw = metrics.get("judge_weekly") or {}
        s = _format_judge_section(jw)
        if s:
            full.append(s)
            fold.append(_compact("judge", s, lambda: _judge_message(jw)))
    except Exception:
        logger.exception("judge section render failed")
    try:
        from agents.market_intelligence.missed_outcomes import format_missed_section_for_weekly
        missed = metrics.get("missed_opportunities") or {}
        s = format_missed_section_for_weekly(missed)
        if s:
            full.append(s)
            msg, entries = _compact("missed-opportunities", (s, []), lambda: _missed_message(missed, prior))
            if msg:
                fold.append(msg)
            changes.extend(entries)
    except Exception:
        logger.exception("missed_opportunities section render failed")
    try:
        crypto = metrics.get("crypto") or {}
        s = _format_crypto_section(crypto)
        verdict = crypto.get("verdict") or ""
        show_crypto = True
        if s:
            full.append(s)
            found, prev_verdict = _prior_value(prior, "metrics", "crypto", "verdict")
            if crypto.get("ready_to_flip"):
                show_crypto, why = True, "ready to flip"
            else:
                show_crypto, why = _changed(found, verdict, prev_verdict)
            if show_crypto:
                fold.append(_compact("crypto", s, lambda: _crypto_message(
                    crypto, prev_verdict if isinstance(prev_verdict, str) else None)))
            log("crypto", show_crypto, why)
        if crypto.get("ready_to_flip"):
            needs_you.append((1, f"• crypto RS: {verdict} — your call"))
        if crypto:
            note("crypto: " + ("live, gates clean" if crypto.get("is_live")
                               else verdict.split(":")[0].strip("✅⚠️⏳ ") or "checked"), show_crypto)
    except Exception:
        logger.exception("crypto section render failed")
    # Judge 2nd-opinion (#301): reads mi_judge_divergence and NOTHING else - ZERO AUTHORITY
    # (THE LINE: never a grade path); its only action is a grounding check, which is mine.
    try:
        s = await _judge_divergence_section(window_start)
        if s and s.strip():
            fold.append(s)
            full.append(s)
            if "⚠" in s:
                needs_me.append("judge 2nd-opinion disagreement is over the 25% review bar this "
                                "week — I run the grounding check (#301)")
    except Exception:
        logger.exception("judge-divergence section render failed")
    # #486: does the judge see themes the engine misses? TELEMETRY ONLY, zero authority - fold
    # only, never needs_you / needs_me; the "also checked" phrase is the positive observable
    # that the section ran (a failed read prints `unavailable:` there and in the fold).
    try:
        prior_queue = _prior_as(prior, list, "metrics", "report", "snapshot", "theme_queue_keys")
        theme_full, theme_msg, phrase, queue_keys = await _theme_agreement_parts(
            window_start, today, prior_queue)
        if theme_full:
            full.append(theme_full)
        if theme_msg:
            fold.append(theme_msg)
        checked.append(phrase)
        if queue_keys is not None:
            snapshot["theme_queue_keys"] = queue_keys
            new_keys = [k for k in queue_keys if prior_queue is None or k not in set(prior_queue)]
            log("theme_queue", bool(new_keys),
                "no prior snapshot" if prior_queue is None
                else f"{len(new_keys)} of {len(queue_keys)} judge-only names are new to the list")
    except Exception:
        logger.exception("theme-agreement section render failed")
    try:
        s, cost, budget, over = await _spend_envelope()
        if s:
            full.append(s)             # the message drops it: the head's "spend: $X of $150" carries it
        if over:
            needs_you.append((1, f"• LLM spend ${cost:.2f} is OVER the ${budget:.0f} monthly "
                                 f"budget — your call on the ceiling"))
        # the full block's 🟠 flag (>= 80% of the budget) goes with it from the message, so the checked
        # phrase carries the warning: spend nearing the ceiling must not read like spend far below it
        near = budget > 0 and not over and cost / budget * 100 >= 80
        checked.append(f"spend: ${cost:.2f}" + (f" of ${budget:.0f}" if budget > 0 else " (no budget set)")
                       + (f" ({cost / budget * 100:.0f}%, near the ceiling)" if near else ""))
    except Exception:
        logger.exception("spend-envelope section render failed")
    # #313 part 2: the trailing-30-day spend by caller beside the P&L of trades closed in the same
    # days. TELEMETRY ONLY - fold + "also checked" phrase, never an action line, never a budget.
    try:
        spend_full, spend_msg, phrase = await _spend_vs_pnl_parts(today)
        if spend_full:
            full.append(spend_full)
        if spend_msg:
            fold.append(spend_msg)
        checked.append(phrase)
    except Exception:
        logger.exception("spend-vs-pnl section render failed")

    # Breakout rule variants side by side (2026-11-29): every candidate rule set scored on the SAME recorded
    # days (`mi_breakout_variant_path`, no money). TELEMETRY ONLY - fold + "also checked" phrase, never an
    # action line; it has no Telegram of its own.
    try:
        bv_block, phrase = await _breakout_variants_section(today)
        if bv_block:
            fold.append(bv_block)
            full.append(bv_block)
        checked.append(phrase)
    except Exception:
        logger.exception("breakout-variants section render failed")

    # HTF buy-point variants side by side (2026-11-29): every buy point / stop / exit combination scored on the
    # SAME recorded flags (`mi_htf_variant_path`, no money). TELEMETRY ONLY - fold + "also checked" phrase, never
    # an action line; it has no Telegram of its own.
    try:
        hv_block, phrase = await _htf_variants_section(today)
        if hv_block:
            fold.append(hv_block)
            full.append(hv_block)
        checked.append(phrase)
    except Exception:
        logger.exception("htf-variants section render failed")

    head_md, fold_md, meta = compose_report(header, needs_you, needs_me, checked, fold, suppressed,
                                            full_sections=full, unchanged=unchanged, changes=changes)
    meta["snapshot"] = snapshot
    return head_md, fold_md, meta


def compose_report(header: str, needs_you: list[tuple[int, str]], needs_me: list[str],
                   checked: list[str], fold_sections: list[str], suppressed: list[dict],
                   *, full_sections: list[str] | None = None, unchanged: list[str] | None = None,
                   changes: list[dict] | None = None) -> tuple[str, str, dict]:
    """Pure: the head/fold split. The head is the header, then either ONE sentence saying
    nothing needs him or the action lists (his decisions first, my work second), then one
    italic line naming every surface that was checked - the positive observable a broken
    generator cannot print. Everything else is the fold.

    #700: `unchanged` phrases (change-only sections that did not print because nothing moved since
    last week) end the checked line as `unchanged since last week: a · b`, so a quiet section is
    still named. `full_sections` is every section's FULL text (stored as `report.full_md` - the
    message is a compaction of it); `changes` is the decision log, carried into the meta."""
    n_you = sum(n for n, _ in needs_you)
    n_me = len(needs_me)
    head = [header]
    if not n_you and not n_me:
        head.append("*Nothing needs you this week.*")
    else:
        if n_you:
            head.append(f"*Needs you ({n_you}):*")
            head += [block for _, block in needs_you]
        if n_me:
            head.append(f"*Needs me ({n_me}):*")
            head += [f"• {line}" for line in needs_me]
    checked_parts = list(checked)
    if unchanged:
        checked_parts.append("unchanged since last week: " + " · ".join(unchanged))
    if checked_parts:
        head.append("_Also checked — " + " · ".join(checked_parts) + "._")
    head_md = "\n".join(head)
    fold_md = "\n\n".join(s.strip("\n") for s in fold_sections if s and s.strip())
    full_md = "\n\n".join(s.strip("\n") for s in (fold_sections if full_sections is None else full_sections)
                          if s and s.strip())
    meta = {
        "needs_you": n_you, "needs_me": n_me,
        "needs_you_lines": [line for _, block in needs_you for line in block.splitlines()
                            if line.startswith(("•", "🔴"))],
        "needs_me_lines": list(needs_me),
        "suppressed": [{"what": str(s.get("what")), "rule": str(s.get("rule"))} for s in suppressed],
        "head_lines": head_md.count("\n") + 1,
        "fold_chars": len(fold_md),
        "head_md": head_md, "fold_md": fold_md, "full_md": full_md,
        "changes": list(changes or []),
    }
    return head_md, fold_md, meta


def _strip_code_markup(md: str) -> str:
    """Remove ``` fences and `backticks` from folded Markdown. Telegram's documented nesting
    rule says pre/code entities cannot sit inside another entity, and the fold IS a blockquote
    entity; a 400 there would make the sender fall back to plain text — the unfolded dump
    this task exists to end. Monospace alignment is lost inside the fold, by design."""
    out = []
    for line in md.splitlines():
        if line.strip().startswith("```"):
            rest = line.strip()[3:].strip("`").strip()
            if rest:
                out.append(rest)
            continue
        out.append(line.replace("`", ""))
    return "\n".join(out)


def render_review_html(head_md: str, fold_md: str) -> str:
    """The send body: head through `md_to_html` (the documented migration path), the fold
    inside `<blockquote expandable>` so Telegram shows it collapsed under the head."""
    from shared.telegram_format import md_to_html
    html = md_to_html(head_md)
    if fold_md and fold_md.strip():
        html += "\n<blockquote expandable>" + md_to_html(_strip_code_markup(fold_md)) + "</blockquote>"
    return html


# ── #700: the message carries what informs, not what repeats ───────────────────────────────────
# Pure helpers (no I/O, no clock). The rule every one of them keeps: an input that is missing or
# unreadable PRINTS (or stays in the "mine" pile) - it never hides. Presentation only (THE LINE):
# nothing here feeds a grade, an entry, a stop, a size or a safeguard, and no metric is changed.

def _unchanged_form(phrase: str) -> str:
    """'bands: HOLD' -> 'bands HOLD': the form a phrase takes inside `unchanged since last week: ...`."""
    return phrase.replace(": ", " ", 1)


def _brief(v: Any, cap: int = 60) -> str:
    t = repr(v)
    return t if len(t) <= cap else t[:cap - 1] + "…"


def _prior_value(prior: dict | None, *path: str) -> tuple[bool, Any]:
    """`(found, value)` for `path` inside last week's stored row (`prior` is
    `get_latest_system_review`'s return). Anything unreadable - no prior, a missing key, a metrics
    column that came back as an undecoded JSON string that will not decode - is `(False, None)`:
    the caller then PRINTS the section. Never raises."""
    try:
        cur: Any = prior
        for key in path:
            if isinstance(cur, str):
                cur = json.loads(cur)
            if not isinstance(cur, dict) or key not in cur:
                return False, None
            cur = cur[key]
        return True, cur
    except Exception:  # loud-ok: an unreadable prior is the "print everything" direction, by design
        return False, None


def _prior_as(prior: dict | None, typ: type, *path: str) -> Any:
    """The value at `path` in last week's stored row when it is present AND a `typ`, else None (= no usable
    prior: the caller prints). For the sections that only need the value; `_changed` callers keep
    `_prior_value`, because a stored null is "found" there. Never raises."""
    value = _prior_value(prior, *path)[1]
    return value if isinstance(value, typ) else None


def _changed(found: bool, cur: Any, prev: Any) -> tuple[bool, str]:
    """`(print?, reason)`. No prior value -> print ("no prior"); equal -> stay out; different -> print
    and say what moved. The reason text is what `report.changes` records."""
    if not found:
        return True, "no prior"
    if cur != prev:
        return True, f"changed: {_brief(prev)} -> {_brief(cur)}"
    return False, "unchanged"


# -- the narrative: split it, settle what the record settles, re-render what the metrics hold ----

_NARRATIVE_BULLET_LEADS = "•·▪◦‣–—…→"
_NARRATIVE_KINDS = (          # (leading symbol, text the header must contain, kind)
    ("✅", "working", "working"),
    ("⚠", "anomalies to verify", "anomalies"),
    ("🔁", "last week", "last_week"),
    ("📉", "drift", "drift"),
    ("📄", "docs drift", "docs_drift"),
)


def _is_narrative_header(line: str) -> bool:
    """A header is an emoji-led line (the narrator's blocks all open with one). A bullet is not."""
    s = line.strip()
    return bool(s) and ord(s[0]) > 127 and s[0] not in _NARRATIVE_BULLET_LEADS


def _narrative_kind(header: str) -> str:
    h = header.strip()
    low = h.lower()
    for lead, needle, kind in _NARRATIVE_KINDS:
        if h.startswith(lead) and needle in low:
            return kind
    return "other"


def split_narrative_blocks(summary: str) -> list[tuple[str, str]]:
    """The LLM narrative as `(kind, text)` blocks, cut at its emoji-led header lines. Kinds:
    working | anomalies | last_week | drift | docs_drift | other. `other` is anything before the first
    header and any block whose header is not one of the five - those are kept VERBATIM downstream
    (fail-open: an unrecognised block is never dropped, and never swallowed by the block before it)."""
    blocks: list[tuple[str, list[str]]] = []
    kind, cur = "other", []
    for line in (summary or "").splitlines():
        if _is_narrative_header(line):
            if "".join(cur).strip():
                blocks.append((kind, cur))
            kind, cur = _narrative_kind(line), [line]
        else:
            cur.append(line)
    if "".join(cur).strip():
        blocks.append((kind, cur))
    return [(k, "\n".join(ls).strip("\n")) for k, ls in blocks]


_ERR_TYPE_RE = re.compile(r"\b[a-z0-9]+(?:_[a-z0-9]+)*_(?:error|failed)\b")
_TICKER_TOKEN_RE = re.compile(r"\b[A-Z]{2,5}\b")
_NOT_TICKERS = frozenset({"ET", "PT", "UTC", "AM", "PM"})
_BACKTICK_RE = re.compile(r"`([^`\n]+)`")
_NUMBERISH_RE = re.compile(r"^[-+$\d.,:%/]+$")
_AFTER_CLOCK_TIME_RE = re.compile(r"\d{1,2}:\d{2}\s*$")
_NO_ANOMALY_RE = re.compile(r"^(none|nothing|n/a|no anomal)", re.IGNORECASE)


def _collect_record_keys(o: Any, out: set[str]) -> None:
    """Every dict key under `o`, plus the values of the fields that NAME something (`key`,
    `event_type`, `disposition`) - the vocabulary a settled bullet may cite from the AUDIT-ERROR record
    (`audit_errors.*`). Never walked over `anomalies.*`: that is `_settleable_anomaly_names`' job."""
    if isinstance(o, dict):
        for k, v in o.items():
            out.add(str(k))
            if k in ("key", "event_type", "disposition") and isinstance(v, str):
                out.add(v)
            _collect_record_keys(v, out)
    elif isinstance(o, list):
        for v in o:
            _collect_record_keys(v, out)


# The ONLY L1/L2 name the audit-error ledger can speak to: this invariant fires when an `*_error` row
# lands in the recent-error window (audit_invariants.INV_AUDIT_ERROR_WINDOW), so when every error type a
# bullet names is dispositioned with no live row, the invariant's footprint is that same record. Every
# other L1 invariant (a live position with no stop, ...) and every L2 anomaly is a claim about the
# system, not about an error type's recurrence - a settled bullet must never carry one off the page.
_SETTLEABLE_INVARIANTS = frozenset({"silent_audit_error_window"})


def _settleable_anomaly_names(anomalies: dict) -> set[str]:
    """The `anomalies.*` names a SETTLED bullet may cite. The L1/L2 section names (`l1_invariants`,
    `l2_anomalies`) and their structural fields (`count`, `by_key`, `key`) only while the section holds
    nothing beyond `_SETTLEABLE_INVARIANTS` (an entry with count > 0 and any other key, or a count > 0
    with no keys listed, blocks the section - a bare `l1_invariants = 2` must not hide a breach); the
    allowlisted invariant by name. An L1/L2 key with count > 0 outside the allowlist and every L3 drift
    metric are NOT in the set: a bullet citing one keeps its place in the "mine" pile."""
    ok: set[str] = {"anomalies"}
    anomalies = anomalies if isinstance(anomalies, dict) else {}
    for section in ("l1_invariants", "l2_anomalies"):
        sec = anomalies.get(section)
        if not isinstance(sec, dict):
            continue
        entries = [e for e in sec.get("by_key") or [] if isinstance(e, dict)]
        firing = [e for e in entries if not (isinstance(e.get("count"), (int, float)) and e["count"] <= 0)]
        beyond = [e for e in firing if e.get("key") not in _SETTLEABLE_INVARIANTS]
        unlisted = bool(sec.get("count")) and not entries
        if not beyond and not unlisted:
            ok |= {section, "count", "by_key", "key"}
        ok |= {e["key"] for e in firing if e.get("key") in _SETTLEABLE_INVARIANTS}
    return ok


def _week_tickers(metrics: dict) -> set[str]:
    """Every `ticker` value anywhere in the week's metrics (losers, post-mortems, gaps, top winners,
    cooldowns, churn). The audit rows' own summaries are not walked: a ticker that occurs ONLY in a
    dispositioned row's summary (KO in the stop-coverage row) is that row's, not the week's."""
    out: set[str] = set()

    def walk(o: Any) -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("audit_errors", "report"):
                    continue
                if k == "ticker" and isinstance(v, str):
                    out.add(v.upper())
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(metrics)
    return out


def _identifier_resolves(ident: str, record_keys: set[str], anomaly_ok: set[str], row_text: str) -> bool:
    """A backticked identifier in a narrative bullet 'resolves' when the record holds it: a key or path
    under `audit_errors.*` (`record_keys`), a name `_settleable_anomaly_names` allows under `anomalies.*`
    (`anomaly_ok`), or a token that appears in a dispositioned row's own summary / why / detail."""
    if "." in ident:
        root, *rest = ident.split(".")
        if root == "audit_errors" and all(seg in record_keys for seg in rest):
            return True
        if root == "anomalies" and all(seg in anomaly_ok for seg in rest):
            return True
    elif ident in record_keys or ident in anomaly_ok:
        return True
    return bool(row_text) and re.search(r"(?<![\w])" + re.escape(ident) + r"(?![\w])", row_text) is not None


def _verify_one_anomaly(text: str, metrics: dict) -> dict:
    def mine(why: str) -> dict:
        return {"text": text, "settled": False, "why": why}

    ae = metrics.get("audit_errors") or {}
    types = {t.get("event_type"): t for t in ae.get("top_types") or [] if isinstance(t, dict)}
    named = list(dict.fromkeys(_ERR_TYPE_RE.findall(text)))
    if not named:
        return mine("names no audit error type")
    # 1. every named type is in this week's record with NO live row
    for n in named:
        t = types.get(n)
        if t is None:
            return mine(f"{n} is not in this week's record")
        rows = t.get("rows")
        if not rows:
            return mine(f"{n} has no recorded dispositions")
        if any(r.get("disposition") == "live" for r in rows):
            return mine(f"{n} has a live row")
    # 2. every other backticked identifier resolves in the record
    record_keys: set[str] = {"audit_errors"}
    _collect_record_keys(ae, record_keys)
    anomaly_ok = _settleable_anomaly_names(metrics.get("anomalies") or {})
    anomaly_names: set[str] = set()                     # every name under anomalies.*, for the `why` only
    _collect_record_keys(metrics.get("anomalies") or {}, anomaly_names)
    row_text = " ".join(str(r.get(f) or "") for t in types.values() for r in t.get("rows") or []
                        for f in ("summary", "why", "detail"))
    for ident in _BACKTICK_RE.findall(text):
        ident = ident.strip()
        if ident in named or _NUMBERISH_RE.match(ident):
            continue
        if not _identifier_resolves(ident, record_keys, anomaly_ok, row_text):
            if any(seg in anomaly_names for seg in ident.split(".")):
                return mine(f"`{ident}` is an L1/L2/L3 anomaly entry - the audit-error record cannot settle it")
            return mine(f"`{ident}` is not in the audit-error record")
    # 3. it names no ticker from the week's metrics (a zone after a clock time is not a ticker)
    tickers = _week_tickers(metrics)
    for m in _TICKER_TOKEN_RE.finditer(text):
        tok = m.group(0)
        if tok in _NOT_TICKERS or _AFTER_CLOCK_TIME_RE.search(text[:m.start()]):
            continue
        if tok in tickers:
            return mine(f"names {tok}, a ticker from this week's metrics")
    parts = []
    for n in named:
        t, rows = types[n], types[n]["rows"]
        disps = sorted({r.get("disposition") or "?" for r in rows})
        since = " ".join(str(rows[0].get("when") or "").split()[:2]) or str(t.get("last_seen") or "?")
        parts.append(f"{n} ×{t.get('count', len(rows))} — every row {'/'.join(disps)} since {since}")
    return {"text": text, "settled": True, "why": " · ".join(parts)}


def verify_narrative_anomalies(bullets: list[str], metrics: dict) -> list[dict]:
    """The job checks the narrator's 'anomalies to verify' against the record it already holds. A bullet
    is SETTLED only when ALL hold: (1) it names at least one audit event type and EVERY named type is in
    `audit_errors.top_types` with zero `live` rows; (2) every other backticked identifier resolves in
    the AUDIT-ERROR record (`audit_errors.*`, a token in a dispositioned row's own text, or - from
    `anomalies.*` - only `silent_audit_error_window` and the L1/L2 section names while the section holds
    nothing else; numbers, prices and dates are not identifiers); (3) it names no ticker from the week's
    metrics. "Settled" means the named error TYPE is no longer happening - it does not cover an impact
    claim written in prose ("...may have missed real candidates"), which no record lookup can see.
    An L1 invariant or L2 anomaly other than the allowlisted one keeps the bullet MINE.
    Anything else - no type named, a live row, an identifier the record does not hold, a ticker, ANY
    parse doubt or exception - is NOT settled: the bullet stays mine to verify. Returns one
    `{"text", "settled", "why"}` per bullet. The fail direction is "mine", never "settled"."""
    out = []
    for text in bullets or []:
        try:
            out.append(_verify_one_anomaly(text, metrics))
        except Exception:  # loud-ok: logged; the bullet stays in the "mine" pile
            logger.warning("narrative anomaly check failed - leaving the bullet as mine: %r", text[:80],
                           exc_info=True)
            out.append({"text": text, "settled": False, "why": "could not be checked"})
    return out


def _bullet_text(line: str) -> str:
    """A narrator bullet without its list marker ("1.", "-", "•"). The one cleaning rule for the bullets the
    head counts (`_anomaly_block`) and the ones stored for next week's 🔁 check (`_extract_anomalies`)."""
    return line.strip().lstrip("0123456789.•- \t")


def _anomaly_block(text: str, metrics: dict) -> tuple[str, str | None, list[dict]]:
    """The narrator's ⚠️ block -> (fold text, the head's Needs-me line or None, suppressed records). The
    fold text is empty whenever the bullets are counted (they stay in the stored full text); it is the
    narrator's own block, verbatim, only when there is nothing to count."""
    body = [l for l in text.splitlines()[1:] if l.strip()]
    items = [i for i in (_bullet_text(l) for l in body) if i]
    if not items or all(len(i) < 80 and _NO_ANOMALY_RE.match(i) for i in items):
        return text, None, []                           # nothing to count: keep it as written
    verdicts = verify_narrative_anomalies(items, metrics)
    settled = [v for v in verdicts if v["settled"]]
    mine = [v for v in verdicts if not v["settled"]]
    # #700 (his rule 2026-10-11, "remove noise as much as possible"): an unverified observation is MINE to
    # check, not his to read — the message carries only the count; the bullets stay in the stored full text
    # (`metrics.report.full_md`), which is where I read them before reporting a confirmed finding to him.
    me_line = None
    if mine:
        me_line = (f"{len(mine)} observation{'s' if len(mine) != 1 else ''} from this week's narrative "
                   f"for me to check Monday"
                   + (f", {len(settled)} more already settled by the record" if settled else "")
                   + " — kept in the stored full text, not this message")
    sup = [{"what": f"narrative anomaly: {v['text'][:60]}", "rule": f"settled by the record: {v['why']}"}
           for v in settled]
    return "", me_line, sup


def _narrative_message(summary: str, metrics: dict) -> tuple[list[str], str | None, list[dict]]:
    """The narrative as fold blocks -> (blocks, the head's Needs-me line or None, suppressed records).
    ✅ Working and 🔁 Last week pass verbatim; ⚠️ becomes a head count only (the bullets stay in the stored
    full text; a block with nothing to count passes verbatim); 📉 Drift and 📄 Docs drift are re-rendered
    from the metrics (plain words, one line per metric); any other block passes verbatim. A section whose
    metric is absent from `metrics` keeps the narrator's own block - the cut needs the number it
    re-renders from."""
    blocks = split_narrative_blocks(summary)
    # kind -> its re-render, for each kind whose source metric exists ("" = nothing to say: the narrator's
    # block is dropped). Each prints once, where the narrator put it - or at the end if it never did.
    repl: dict[str, str] = {}
    if isinstance(metrics.get("anomalies"), dict):
        repl["drift"] = _render_drift(metrics["anomalies"])
    if isinstance(metrics.get("drift_check"), dict):
        repl["docs_drift"] = _render_docs_drift(metrics["drift_check"])
    out: list[str] = []
    me_line: str | None = None
    supp: list[dict] = []
    emitted: set[str] = set()
    for kind, text in blocks:
        if kind == "anomalies":
            blk, line, sp = _anomaly_block(text, metrics)
            if blk:
                out.append(blk)
            me_line = me_line or line
            supp += sp
        elif kind in repl:
            if repl[kind] and kind not in emitted:
                out.append(repl[kind])
                emitted.add(kind)
        else:
            out.append(text)
    out += [md for kind, md in repl.items() if md and kind not in emitted]
    return out, me_line, supp


_DRIFT_WORDS = {"cooldowns_per_day": "cooldowns per day", "theme_count_active": "active theme count"}


def _num(v: Any) -> str:
    """A metric value in plain digits: 20.0 -> '20', 116.5 -> '116.5', None -> 'n/a'."""
    if v is None:
        return "n/a"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return str(int(f)) if f.is_integer() else f"{f:.3f}".rstrip("0").rstrip(".")


def _render_drift(anomalies: dict) -> str:
    """The week's L3 band moves in plain words, one line per metric (the LATEST transition - the list is
    newest-first - and how many moves there were). Empty when there are none."""
    d = (anomalies or {}).get("l3_drifts") or {}
    transitions = [t for t in d.get("transitions") or [] if isinstance(t, dict)]
    if not transitions:
        return ""
    order: list[Any] = []
    first: dict = {}
    moves: Counter = Counter()
    for t in transitions:
        k = t.get("key")
        moves[k] += 1
        if k not in first:
            first[k] = t
            order.append(k)
    lines = ["📉 *Drift — band moves this week*"]
    for k in order:
        t = first[k]
        words = _DRIFT_WORDS.get(k) or str(k).replace("_", " ")
        per_day = " a day" if str(k).endswith("_per_day") else ""
        hint = f" — may be intentional ({t['recent_change_hint']})" if t.get("recent_change_hint") else ""
        lines.append(f"• {words}: band {t.get('from_band')}→{t.get('to_band')} — {_num(t.get('current'))}"
                     f"{per_day} vs a typical {_num(t.get('p50'))} "
                     f"({moves[k]} move{'s' if moves[k] != 1 else ''} this week){hint}")
    return "\n".join(lines)


def _render_docs_drift(drift_check: dict) -> str:
    """The nightly drift check's unverifiable dated claims as one line: how many and where (mine)."""
    n = int((drift_check or {}).get("unverified_n") or 0)
    if n <= 0:
        return ""
    wheres = [c.get("where") for c in drift_check.get("unverified_claims") or []
              if isinstance(c, dict) and c.get("where")]
    shown = wheres[:3]
    more = n - len(shown) if n > len(shown) and shown else 0
    return (f"📄 Docs: {n} dated claim{'s' if n != 1 else ''} nothing can verify — "
            f"{', '.join(shown) if shown else 'see the full text'}"
            f"{f' +{more} more' if more > 0 else ''} (mine to re-check)")


# -- repeated audit-error rows: one line per type and disposition --------------------------------

_STEM_CAP = 120
_WHEN_RE = re.compile(r"^(\w{3} \d{2}-\d{2}) (\d{2}:\d{2}) ET$")


def _tidy_summary(text: str) -> str:
    """A row summary without the clauses that carry no cause: the '; sample [...' list of example
    names, a '; first error: None' clause, and a JSON payload tail (' {"code": ...')."""
    text = " ".join(text.split())
    text = text.replace("; first error: None", "")
    text = re.split(r";?\s*sample \[", text, maxsplit=1)[0]
    if " {" in text:
        text = text.split(" {", 1)[0].rstrip(": ")
    return text.strip()


def _clip_stem(text: str) -> str:
    """A tidied row summary clipped to `_STEM_CAP` at a word boundary."""
    text = _tidy_summary(text)
    if len(text) <= _STEM_CAP:
        return text
    cut = text[:_STEM_CAP].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:(") + "…"


def _cause_stem(summaries: list[str]) -> str:
    """The common cause of a group of rows: the FIRST row's summary with each digit run that differs
    between the rows replaced by its min–max range (`139–150 of 13235 snapshot rows dropped`). When the
    rows do not share one skeleton, the first row's summary alone."""
    sums = [_tidy_summary(s) for s in summaries if s]
    sums = [s for s in sums if s]
    if not sums:
        return ""
    toks = [re.split(r"(\d+)", s) for s in sums]
    skeleton = toks[0][0::2]
    if not all(len(t) == len(toks[0]) and t[0::2] == skeleton for t in toks):
        return _clip_stem(sums[0])
    parts = []
    for i, seg in enumerate(toks[0]):
        if i % 2 == 0:
            parts.append(seg)
            continue
        vals = [int(t[i]) for t in toks]
        parts.append(seg if min(vals) == max(vals) else f"{min(vals)}–{max(vals)}")
    return _clip_stem("".join(parts))


def _when_span(whens: list[str]) -> str:
    """'all Wed 10-07 07:00–09:55 ET' for several rows on one day, 'Wed 10-07 07:00 ET' for one,
    first–last in full across days."""
    whens = [w for w in whens if w]
    if not whens:
        return "?"
    if len(whens) == 1:
        return whens[0]
    parsed = [_WHEN_RE.match(w) for w in whens]
    if all(parsed) and len({m.group(1) for m in parsed}) == 1:
        times = sorted(m.group(2) for m in parsed)
        return f"all {parsed[0].group(1)} {times[0]}–{times[-1]} ET"
    return f"{whens[0]}–{whens[-1]}"


def _live_groups(rows: list[dict]) -> list[list[dict]]:
    """The LIVE rows of one type, grouped by source: one group per job for job-class rows (a restart
    cancels several jobs under one type, and each job must stay named), one group for the rest."""
    groups: dict = {}
    for d in rows:
        if d.get("disposition") == "live":
            groups.setdefault(d.get("job_id"), []).append(d)
    return list(groups.values())


def _collapsed_live_line(t: str, live: list[dict]) -> str:
    """Several LIVE rows of one type and source -> ONE line: the count, the span and the newest dated
    row's own words (the head's Needs-me line and the errors section use the same form)."""
    span = _when_span([r.get("when") for r in live])
    dated = [r for r in live if r.get("at")]
    newest = max(dated, key=lambda r: r["at"]) if dated else live[-1]
    why = str(newest.get("why") or newest.get("summary") or "?")
    lead = f"{t} — "
    why = why[len(lead):] if why.startswith(lead) else why
    return f"{t} ×{len(live)} — live: {span} · newest: {why}"


def _live_lines(t: str, rows: list[dict], single) -> list[str]:
    """The LIVE rows of one type as lines, ONE rule for the head's Needs-me list and the errors section: a source
    with one live row keeps its own line (`single(row)` - each caller's wording), several collapse to one."""
    return [single(grp[0]) if len(grp) == 1 else _collapsed_live_line(t, grp) for grp in _live_groups(rows)]


def collapse_error_rows(type_entry: dict) -> list[str]:
    """One audit error type -> its message lines (no bullet): a LIVE row keeps its own line (the head
    escalates those; several live rows of one source collapse to one line, 11-29); every other disposition is ONE line per group - `quiet` with its span, 'none
    since (Nd)' and the common cause, `recovered` / `closed` / `refused` with the `why` the code
    recorded. `metrics["audit_errors"]` and `report.suppressed` are NOT collapsed - this is the
    message only. A type with no recorded dispositions says so (older metrics shape)."""
    t = type_entry.get("event_type") or "?"
    rows = type_entry.get("rows") or []
    if not rows:
        return [f"{t} ×{type_entry.get('count')} (last seen {type_entry.get('last_seen')}, "
                f"{type_entry.get('days_ago')}d ago) — disposition unknown"]

    def strip(why: str) -> str:
        prefix = f"{t} — "
        return why[len(prefix):] if why.startswith(prefix) else why

    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r.get("disposition") or "live", []).append(r)
    lines = _live_lines(t, groups.pop("live", []), lambda d: f"{t} — live: {strip(d.get('why') or '?')}")
    for disp, grp in groups.items():
        if disp == "quiet":
            span = _when_span([r.get("when") for r in grp])
            m = re.search(r"in (\d+)d", str(grp[-1].get("why") or ""))
            age = m.group(1) if m else type_entry.get("days_ago")
            stem = _cause_stem([str(r.get("summary") or "") for r in grp])
            lines.append(f"{t} ×{len(grp)} — quiet: {span}"
                         + (f", none since ({age}d)" if age is not None else "")
                         + (f" · {stem}" if stem else ""))
        else:
            whys = list(dict.fromkeys(strip(str(r.get("why") or "?")) for r in grp))
            lines.append(f"{t} ×{len(grp)} — {disp}: " + " · ".join(whys))
    return lines


def _silent_failures_message(ae: dict) -> str:
    """The message form of `_format_silent_failures_section`: a header (🔴 only when something is open)
    and one line per type and disposition instead of one fragment per row."""
    types = ae.get("top_types") or []
    if not types:
        return ""
    n_open = ae.get("open_total") or sum(1 for t in types for d in t.get("rows") or []
                                          if d.get("disposition") == "live")
    total = ae.get("total", 0)
    lines = [f"{'🔴' if n_open else '⚪'} *Errors logged (7d)* — {total} row{'s' if total != 1 else ''}, "
             f"{n_open} open"]
    for t in types:
        lines += [f"• {l}" for l in collapse_error_rows(t)]
    return "\n".join(lines)


# -- change-only sections: the comparison against last week --------------------------------------

def _mfe_changed(mfe: dict, prior: dict | None) -> tuple[bool, str]:
    """Print the winner-capture block when (n, capture %, current-rule trades) moved, a partial-taken
    winner closed this week, or there is no prior to compare."""
    def key(m: dict) -> list:
        return [m.get("n"), m.get("capture_pct"), len(((m.get("era_split") or {}).get("current")) or [])]
    if mfe.get("window_closes"):
        return True, "a partial-taken winner closed this week"
    pm = _prior_as(prior, dict, "metrics", "mfe_capture")
    if pm is None:
        return True, "no prior"
    if key(mfe) != key(pm):
        return True, f"changed: {_brief(key(pm))} -> {_brief(key(mfe))}"
    return False, (f"unchanged: n={mfe.get('n')}, capture {mfe.get('capture_pct')}%, "
                   f"{key(mfe)[2]} current-rule trades")


def _ticker_date_key(r: dict) -> str:
    """`TICKER|alert_date`: the identity a should've-entered gap or a judge-only theme-queue name is
    compared by from one week to the next."""
    return f"{r.get('ticker')}|{r.get('alert_date')}"


def _caps_pair(c: dict | None) -> tuple:
    return ((c or {}).get("denom"), (c or {}).get("unsourced"))


def _gaps_message(gaps: list[dict], caps: dict | None, prior_keys: set[str] | None,
                  prior_caps: dict | None) -> tuple[str, str, bool, bool]:
    """`(message text, decision-log reason, rows printed, caps line printed)` for the gaps section. The
    table holds the rows NEW since last week and the header counts the ones carried; with no prior to
    compare, every row prints. The strong-catalyst caps line prints only when its (denominator,
    unsourced) pair moved. Empty when there are no gaps. The two flags are decided here, where the
    decision is made, so the decision log never has to read the rendered text back."""
    from agents.market_intelligence.missed_outcomes import (
        format_gaps_section_for_weekly, format_source_gap_summary)
    if not gaps:
        return "", "no gaps", False, False
    if prior_keys is None:
        new, why = list(gaps), "no prior"
        head = (f"🚨 *Should've-entered gaps (30d)* — {len(gaps)} on the list "
                f"(no earlier review to compare; explainer: full text)")
    else:
        new = [g for g in gaps if _ticker_date_key(g) not in prior_keys]
        why = f"{len(new)} new, {len(gaps) - len(new)} carried"
        head = (f"🚨 *Should've-entered gaps (30d)* — {len(new)} new this week, "
                f"{len(gaps) - len(new)} carried from last week (full table: full text)")
    lines = [head]
    if new:
        table = format_gaps_section_for_weekly(new).splitlines()
        lines += table[table.index("```"):] if "```" in table else table
    caps_line = format_source_gap_summary(caps)
    caps_shown = bool(caps_line) and (prior_caps is None or _caps_pair(caps) != _caps_pair(prior_caps))
    if caps_shown:
        lines.append(caps_line)
    return "\n".join(lines), why, bool(new), caps_shown


_MOVER_FLOOR = 0.20          # a peak move of at least +20% inside 5 days is worth a line


def _render_top_movers(top_winners: list[dict], window_days: int = 7) -> str:
    """One line: the biggest movers we scored out - at most three, peak at least +20%, one entry per
    ticker, the reason the system skipped each in words. Empty when none qualifies."""
    from agents.market_intelligence.missed_outcomes import _humanize_category
    best: dict[str, dict] = {}
    for r in top_winners or []:
        peak = r.get("max_high_5d")
        if peak is None or peak < _MOVER_FLOOR:
            continue
        if r["ticker"] not in best or peak > best[r["ticker"]]["max_high_5d"]:
            best[r["ticker"]] = r
    rows = sorted(best.values(), key=lambda r: (-r["max_high_5d"], r["ticker"]))[:3]
    if not rows:
        return ""

    def reason(cat) -> str:
        # 'Volume below 2× (post-open)' -> 'volume below 2×, post-open' (no parentheses inside the parentheses)
        return re.sub(r"\s*\(([^)]*)\)", r", \1", _humanize_category(cat).lower())

    return (f"🔍 Biggest movers we scored out ({window_days}d, peak): "
            + " · ".join(f"{r['ticker']} +{r['max_high_5d'] * 100:.0f}% ({reason(r.get('skip_category'))})"
                         for r in rows))


def _missed_message(missed: dict, prior: dict | None) -> tuple[str, list[dict]]:
    """The 'missed opportunities' appendix for the message -> (text, decision-log entries): the new
    should've-entered gaps and the biggest movers. The by-skip-reason table (counts with no
    conclusion) stays in the full text."""
    pg = _prior_as(prior, list, "metrics", "missed_opportunities", "gaps")
    prior_keys = {_ticker_date_key(g) for g in pg if isinstance(g, dict)} if pg is not None else None
    prior_caps = _prior_as(prior, dict, "metrics", "missed_opportunities", "source_gap_summary")
    gaps = missed.get("gaps") or []
    text, why, rows_shown, caps_shown = _gaps_message(gaps, missed.get("source_gap_summary"),
                                                      prior_keys, prior_caps)
    entries = []
    if gaps:
        entries.append({"section": "gaps", "shown": rows_shown, "why": why})
        entries.append({"section": "gaps_caps", "shown": caps_shown,
                        "why": "(denominator, unsourced) moved or no prior" if caps_shown
                        else "unchanged or none"})
    movers = _render_top_movers(missed.get("top_winners") or [], missed.get("window_days", 7))
    return "\n".join(part for part in (text, movers) if part), entries


# -- setup review / replay-regression: event-keyed, boilerplate cut ------------------------------

def _setup_review_message(table: str, closed: bool) -> str:
    """The setup review's table for the message: the header (+ ' — a trade closed this week'), each
    setup's row, bits and unreadable-peaks lines. Cut: the 'Runs win or lose' tagline, every
    parenthetical 'not enough to ask' / 'monitoring only' note, the era-key legend AND the `eras: era_a
    n=.. · era_b n=..` count line - bare era letters mean nothing without the legend, and the replay
    section's `rule eras:` sentence (printed in the same weeks) gives the same split in words. The full
    text keeps all of them."""
    out = []
    for i, line in enumerate(table.splitlines()):
        s = line.strip()
        if s.startswith("_Runs win or lose") or s == f"_{EXIT_ERA_KEY}_" or s.startswith("eras:"):
            continue
        if s.startswith("(") and s.endswith(")"):
            continue
        out.append(line + (" — a trade closed this week" if i == 0 and closed else ""))
    return "\n".join(out)


def _replay_message_lines(lines: list[str]) -> list[str]:
    """Replay-regression lines for the message: the header, the live fingerprint and the rule-era line.
    Cut: the calibration reference card and the 'ⓘ' caveat (both are in the full text). Anything else
    (an `unavailable` note) stays."""
    return [l for l in lines if not l.strip().startswith(("calibration (", "ⓘ"))]


def _format_silent_failures_section(ae: dict) -> str:
    """Fold: every *_error/*_failed type in the window with the disposition the code decided,
    row by row — the reader sees WHY a row is not open, not just that it isn't."""
    types = ae.get("top_types") or []
    if not types:
        return ""
    n_open = ae.get("open_total") or sum(1 for t in types for d in t.get("rows") or []
                                          if d.get("disposition") == "live")
    lines = [f"🔴 *Silent failures (7d)* — {ae.get('total', 0)} row(s), {n_open} open"]
    for t in types:
        rows = t.get("rows") or []
        if rows:
            # the row's `why` names its type for the head; the bullet already does here
            prefix = f"{t['event_type']} — "
            parts = [f"{d['disposition']}: {d['why'][len(prefix):] if d['why'].startswith(prefix) else d['why']}"
                     for d in rows]
            lines.append(f"• {t['event_type']} ×{t['count']} — " + " · ".join(parts))
        else:
            lines.append(f"• {t['event_type']} ×{t['count']} (last seen {t.get('last_seen')}, "
                         f"{t.get('days_ago')}d ago) — disposition unknown")
    return "\n".join(lines)


def _promotion_line(c: dict, body: str) -> str:
    """A ladder row as the message and the full text print it: the strategy, then the row's text."""
    return f"• {c.get('strategy_id')}: {body}"


def _promotion_row(c: dict) -> tuple[str, bool]:
    """One ladder row's text (see `_promotion_line` for its lead) and whether it is a hold-by-ruling. The
    single renderer both the full text and the #700 message use, so a row can never read differently in
    the two."""
    from agents.market_intelligence.strategies.promotion import is_operator_hold
    reasons = [r for r in c.get("blocking_reasons") or [] if not is_operator_hold(r)]
    if c.get("eligible"):
        return f"✓ ready for {c.get('next_phase')} (see above)", False
    if reasons:
        # the verdict text carries an unrounded float ("median R -0.10113402106503139");
        # presentation only - the verdict is untouched
        reason = re.sub(r"-?\d+\.\d{3,}", lambda m: f"{float(m.group()):.2f}", reasons[0])
        n_closed = (c.get("metrics") or {}).get("n_closed")
        if n_closed is not None and "have" not in reason:
            reason += f" (have {n_closed} closed)"
        return reason, False
    if any(is_operator_hold(r) for r in c.get("blocking_reasons") or []):
        return (f"held in {c.get('current_phase')} by operator ruling — "
                f"the metrics clear, and no data can promote it"), True
    return "not eligible (no reason recorded)", False


def _promotion_header(checks: list[dict]) -> str:
    n_ready = sum(1 for c in checks if c.get("eligible"))
    return f"📈 *Strategy promotion* — {n_ready} ready" if n_ready else "📈 *Strategy promotion* — none ready"


def _format_promotion_section(sp: dict) -> tuple[str, list[str]]:
    """Fold: one line per strategy still on the ladder. A blocker that no data can change
    (`is_operator_hold`, a standing operator hold) is printed as the hold it is -
    never as 'deferred', which reads as data pending. Returns (text, held_strategy_ids).
    The FULL form (stored as `report.full_md`); the message prints `_promotion_message`."""
    checks = [c for c in sp.get("checks") or [] if c.get("next_phase")]
    if not checks:
        return "", []
    held: list[str] = []
    lines = []
    for c in checks:
        body, is_held = _promotion_row(c)
        lines.append(_promotion_line(c, body))
        if is_held:
            held.append(c.get("strategy_id"))
    return "\n".join([_promotion_header(checks)] + lines), held


def _promotion_state(c: dict) -> tuple:
    """What counts as a ladder row MOVING: its phase, its next phase, its eligibility, and its first
    blocking reason with the digits removed - a counter ticking (have 9 -> have 10, median R -0.07 ->
    -0.06) is the same blocker, not news."""
    reasons = c.get("blocking_reasons") or [""]
    return (c.get("current_phase"), c.get("next_phase"), bool(c.get("eligible")),
            re.sub(r"\d+", "", str(reasons[0])))


def _promotion_message(sp: dict, prior_checks: list[dict] | None) -> tuple[str, str, bool]:
    """`(message text, decision-log reason, a ladder row printed)`. The header always prints; a ladder row
    prints only when it is NEW on the ladder, moved (see `_promotion_state`), or is eligible (an action).
    `prior_checks` is last week's `strategy_promotions.checks`; None = nothing to compare, so every row
    prints."""
    checks = [c for c in sp.get("checks") or [] if c.get("next_phase")]
    if not checks:
        return "", "no ladder rows", False
    head = _promotion_header(checks)
    if prior_checks is None:
        every = [_promotion_line(c, _promotion_row(c)[0]) for c in checks]
        return "\n".join([head] + every), "no prior", True
    prior_by_id = {c.get("strategy_id"): c for c in prior_checks if isinstance(c, dict)}
    rows: list[str] = []
    for c in checks:
        body, _held = _promotion_row(c)
        prev = prior_by_id.get(c.get("strategy_id"))
        if prev is None:
            rows.append(_promotion_line(c, f"new on the ladder "
                                           f"({c.get('current_phase')} → {c.get('next_phase')}) — {body}"))
        elif _promotion_state(prev) != _promotion_state(c):
            what = ("phase" if prev.get("current_phase") != c.get("current_phase")
                    or prev.get("next_phase") != c.get("next_phase")
                    else "eligibility" if bool(prev.get("eligible")) != bool(c.get("eligible")) else "blocker")
            rows.append(_promotion_line(c, f"{body} (changed: {what})"))
        elif c.get("eligible"):
            rows.append(_promotion_line(c, body))
    if not rows:
        return head, f"unchanged: all {len(checks)} ladder rows match last week's", False
    return ("\n".join([head + " · changed since last week:"] + rows),
            f"{len(rows)} of {len(checks)} rows new or changed", True)


async def _band_section(today: date) -> tuple[str, str | None, str, dict | None]:
    """Kill/scale bands for the fold + the band name for the head. The verdict line is the
    signed safeguard's own `format_band_line`, unchanged; #662 appends the rule-era clause for
    its trailing windows (all n, and the last-20 window t20 reads) or says the split is
    unavailable — never a pooled number presented as one era.

    #700: the 4th element is the SNAPSHOT next week compares against - `{band, override_active,
    at_floor}`, categorical states only (never a windowed count, which slides every week). None when
    the evaluation failed: the caller then prints the block."""
    from agents.market_intelligence.kill_scale_bands import assess_bands, format_band_line, _SAMPLE_FLOOR
    from agents.market_intelligence.replay_regression import era_split_for, era_split_line
    from agents.market_intelligence.rule_eras import era_split_sentence
    try:
        inputs, verdict, override = await assess_bands("live")
    except Exception as e:  # noqa: BLE001 — telemetry must never break the digest
        logger.warning("band section: assess_bands failed: %s", e)
        return (f"*🎚️ Kill/scale bands* (live-money, #268b):\n_kill/scale band eval unavailable: {e}_",
                None, "", None)
    lines = ["*🎚️ Kill/scale bands* (live-money, #268b):",
             format_band_line(verdict, override, inputs.get("open_positions"))]
    split = era_split_for(inputs, today)
    if split is None:
        lines.append(era_split_line(None))
    else:
        rs, meta = inputs.get("realized_rs") or [], inputs.get("realized_r_meta") or []
        last20 = era_split_for({"realized_rs": rs[-20:], "realized_r_meta": meta[-20:]}, today)
        t20 = (f" — the t20 window holds {len(last20['current'])} current, "
               f"{len(last20['older'])} older") if last20 and len(rs) > 20 else ""
        lines.append(f"  rule eras: {era_split_sentence(split)}{t20}")
    snap = {"band": verdict.band, "override_active": bool(override),
            "at_floor": (verdict.n_trades or 0) >= _SAMPLE_FLOOR}
    return "\n".join(lines), verdict.band, verdict.action, snap


# ── Gather + aggregate ────────────────────────────────────────────────────────


async def _gather_and_aggregate(
    window_start: date, today: date, window_days: int
) -> dict:
    """Pull from every tracking table, aggregate to summary stats only."""
    ep = await _aggregate_ep_outcomes(window_days)
    nine_m = await _aggregate_9m_outcomes(window_days)
    paper = await _aggregate_paper_trades(window_start)
    errors = await _aggregate_audit_errors(window_days)
    churn = await _aggregate_theme_churn(window_days)
    cooldowns = await _aggregate_cooldowns(window_start)
    clusters = await _aggregate_clusters(today)
    regime = await _aggregate_regime(window_days)
    postmortems = await _aggregate_trade_postmortems(window_start)
    loser_breakdown = await _aggregate_loser_breakdown(window_start)
    anomalies = await _aggregate_anomalies(window_days)
    crypto = await _aggregate_crypto_readiness(window_days)
    shadow_orb = await _aggregate_shadow_orb_outcomes(window_days)
    strategy_promotions = await _aggregate_promotion_checks()
    pending_reviews = await _aggregate_pending_reviews(today)
    missed_opps = await _aggregate_missed_opportunities(window_days)
    news_quality = await _aggregate_news_source_quality(window_days)
    judge_weekly = await _aggregate_judge_decisions(window_days)
    mfe_capture = await _aggregate_mfe_capture(window_start)
    drift_check = await _aggregate_drift_findings(window_days)

    return {
        "window": {"start": window_start.isoformat(), "end": today.isoformat(), "days": window_days},
        "ep_outcomes": ep,
        "nine_m_outcomes": nine_m,
        "paper_trades": paper,
        "audit_errors": errors,
        "theme_churn": churn,
        "cooldowns": cooldowns,
        "clusters": clusters,
        "regime": regime,
        "anomalies": anomalies,
        "postmortem_best": postmortems.get("best"),
        "postmortem_worst": postmortems.get("worst"),
        "loser_breakdown": loser_breakdown,
        "crypto": crypto,
        "shadow_orb": shadow_orb,
        "strategy_promotions": strategy_promotions,
        "pending_reviews": pending_reviews,
        "missed_opportunities": missed_opps,
        "news_source_quality": news_quality,
        "judge_weekly": judge_weekly,
        "mfe_capture": mfe_capture,
        "drift_check": drift_check,
    }


async def _aggregate_news_source_quality(window_days: int) -> dict:
    """Roll up per-source quality (coverage/density/attribution) for the
    weekly window + drift detection vs trailing baseline. Surfaces
    silent-quality-degradation per 2026-05-21 user-stated discipline."""
    try:
        from agents.market_intelligence.news_source_quality import (
            collect_source_stats, detect_drift,
        )
        from agents.market_intelligence.collector import et_today
        today_d = et_today()
        current_start = today_d - timedelta(days=window_days - 1)
        current = await collect_source_stats(current_start, today_d)
        drift = await detect_drift()
        return {
            "current_stats": current,
            "drift_events": drift.get("drift_events") or [],
            "current_window": drift.get("current_window"),
            "baseline_window": drift.get("baseline_window"),
        }
    except Exception:
        logger.exception("news_source_quality aggregator failed")
        return {"current_stats": {}, "drift_events": []}


async def _aggregate_missed_opportunities(window_days: int) -> dict:
    """Top missed EPs in the window + per-skip-reason roll-up. Surfaces
    opportunity cost so the weekly digest can flag filters that bled the
    most upside (e.g. cooldown skipped 4 trades that ran >30%)."""
    try:
        from agents.market_intelligence.missed_outcomes import aggregate_missed_for_weekly
        return await aggregate_missed_for_weekly(window_days=window_days)
    except Exception:
        logger.exception("missed_opportunities aggregator failed")
        return {"window_days": window_days, "top_winners": [], "by_category": []}


# _aggregate_theme_gated_divergence (#200) removed 2026-06-10 (#249) — the judge
# (ADR 0011) owns the theme axis; theme_gated_* columns are frozen historical.


async def _aggregate_judge_decisions(window_days: int) -> dict:
    """Holistic judge weekly roll-up (#240/#249) — replaced the retired #200/#201
    advisory sections (theme-gated divergence + fire panel) when the judge went
    load-bearing 2026-06-10. DB ground truth from mi_ep_alerts judge columns
    (never in-process state): how many alerts the judge graded, the ▲/▼ split,
    fail-open count (judge_tier NULL = fell back to floor), and the judge's
    fire-axes distribution (empty axes = judge saw no fire on any axis).
    """
    from agents.market_intelligence.db import get_pool
    from agents.market_intelligence.collector import et_today
    today_d = et_today()
    window_start = today_d - timedelta(days=window_days)
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow("""
                SELECT
                    COUNT(*)::INT AS total,
                    COUNT(*) FILTER (WHERE judge_tier IS NOT NULL)::INT AS judged,
                    COUNT(*) FILTER (WHERE judge_direction = 'promote')::INT AS promotes,
                    COUNT(*) FILTER (WHERE judge_direction = 'demote')::INT AS demotes,
                    COUNT(*) FILTER (WHERE grade_engine_authority = 'judge')::INT AS judge_driven,
                    COUNT(*) FILTER (WHERE grade_engine_authority = 'fallback')::INT AS fallbacks,
                    COUNT(*) FILTER (WHERE fire_axes IS NOT NULL
                                       AND fire_axes <> '{}')::INT AS fire_seen,
                    COUNT(*) FILTER (WHERE fire_axes = '{}')::INT AS no_fire
                FROM mi_ep_alerts
                WHERE alert_date >= $1
                  AND COALESCE(source, 'live') = 'live'
            """, window_start)
        return {
            "total": row["total"], "judged": row["judged"],
            "promotes": row["promotes"], "demotes": row["demotes"],
            "judge_driven": row["judge_driven"], "fallbacks": row["fallbacks"],
            "fire_seen": row["fire_seen"], "no_fire": row["no_fire"],
            "window_days": window_days,
        }
    except Exception:
        logger.exception("judge_decisions aggregator failed")
        return {"total": 0, "judged": 0, "window_days": window_days}


@advisory_fail_open(
    default=lambda: {"ready": [], "pending_count": 0, "pending_summary": []},
    label="pending_reviews aggregator")
async def _aggregate_pending_reviews(today: date) -> dict:
    """Walk data_gated_reviews.yaml; surface entries whose data threshold
    has flipped to ready. Surfaces in the Sunday digest as a 📅 line.
    (#259 exemplar: policy-only except block → declared via decorator.)"""
    from agents.market_intelligence.data_gated_reviews import check_pending_reviews
    return await check_pending_reviews(today)


async def _aggregate_promotion_checks() -> dict:
    """Per-strategy promotion eligibility snapshot for the weekly digest.

    Returns one entry per registered strategy with current phase, model,
    eligibility, headline metric, and blocking reasons (if any). The
    weekly review prompt cites this so the user sees which strategies
    are accumulating signal vs ready to graduate.
    """
    try:
        from agents.market_intelligence.strategies.promotion import check_all_strategies
        verdicts = await check_all_strategies()
    except Exception:
        logger.exception("promotion aggregator failed")
        return {"checks": []}
    out: list[dict] = []
    for v in verdicts:
        out.append({
            "strategy_id": v.strategy_id,
            "current_phase": v.current_phase,
            "next_phase": v.next_phase,
            "model": v.model,
            "eligible": v.eligible,
            "metrics": v.metrics,
            "blocking_reasons": v.blocking_reasons[:3],
        })
    return {"checks": out}


def _token_variants(token: str) -> tuple[str, ...]:
    """Return search variants for a metric-name token to absorb plural/singular
    variance ('cooldowns' should match 'cooldown' in change text). Conservative —
    only strips a trailing 's' when removal leaves ≥4 chars to avoid over-
    matching short tokens.
    """
    if len(token) >= 5 and token.endswith("s"):
        return (token, token[:-1])
    return (token,)


def _match_drift_to_recent_changes(metric_key: str, recent_changes: list[str]) -> str | None:
    """Detect whether a drifting metric's subsystem has a recent improvement
    in CLAUDE.md (#112, 2026-05-24). The audit layer can't distinguish good
    drift (deliberate improvement settling into new norm) from regression;
    cross-referencing the metric name against recent change descriptions
    gives the operator the context to interpret correctly.

    Tightened post-/simplify (2026-05-24): a single-token match on short
    common words like "entry" or "rate" produced false positives — almost
    every change in the codebase mentions "entry" in some form. Require:
      (a) the FIRST token (subsystem prefix) to match, OR
      (b) ≥2 tokens to match in the same change line.

    Tokens absorb plural/singular variance via `_token_variants`
    ('cooldowns' → ['cooldowns', 'cooldown']).

    Returns the matching change entry (date + first line) or None.
    """
    if not metric_key or not recent_changes:
        return None
    tokens = [t.lower() for t in metric_key.split("_") if len(t) >= 4]
    if not tokens:
        return None

    def _token_in(token: str, hay: str) -> bool:
        return any(v in hay for v in _token_variants(token))

    first_token = tokens[0]
    for change in recent_changes:
        change_lower = change.lower()
        if _token_in(first_token, change_lower):
            return change
        # Fallback: require ≥2 token hits in the same change
        hits = sum(1 for t in tokens if _token_in(t, change_lower))
        if hits >= 2:
            return change
    return None


async def _aggregate_anomalies(days: int) -> dict:
    """Roll up the week's L1/L2/L3 anomaly_detected audit rows.

    L1/L2 already pinged Telegram during the week. L3 drift was silent —
    Sunday digest is the only place it surfaces. Body shape mirrors what
    system_audit._emit_l1/l2/l3 writes.

    Each L3 drift transition is annotated with `recent_change_hint` when
    the metric name matches a recent CLAUDE.md change — distinguishes
    deliberate-improvement drift from regression (#112).
    """
    since_hours = days * 24
    rows = await get_audit_log(
        limit=500, since_hours=since_hours, event_type="anomaly_detected"
    )
    by_level: dict[int, list[dict]] = {1: [], 2: [], 3: []}
    for r in rows:
        raw = r.get("detail") or "{}"
        try:
            body = json.loads(raw) if isinstance(raw, str) else raw
        except (json.JSONDecodeError, TypeError):
            continue
        lvl = int(body.get("level") or 0)
        if lvl not in by_level:
            continue
        by_level[lvl].append({
            "key": body.get("key"),
            "current": body.get("current"),
            "p50": body.get("baseline_p50"),
            "from_band": body.get("from_band"),
            "to_band": body.get("to_band"),
        })

    def _summarize(items: list[dict]) -> dict:
        keys = Counter(i["key"] for i in items if i.get("key"))
        return {
            "count": len(items),
            "by_key": [{"key": k, "count": c} for k, c in keys.most_common(8)],
        }

    # Recent CLAUDE.md change context for drift-vs-improvement disambiguation (#112).
    try:
        from agents.market_intelligence.system_audit import _recent_changes_context
        recent_changes = _recent_changes_context(limit=7)
    except Exception as e:
        logger.warning(f"Recent-changes context fetch failed: {e}")
        recent_changes = []

    l3_drifts = []
    for i in by_level[3]:
        if i.get("from_band") == i.get("to_band"):
            continue
        item = {
            "key": i["key"],
            "from_band": i.get("from_band"),
            "to_band": i.get("to_band"),
            "current": i.get("current"),
            "p50": i.get("p50"),
        }
        hint = _match_drift_to_recent_changes(i["key"] or "", recent_changes)
        if hint:
            item["recent_change_hint"] = hint
        l3_drifts.append(item)

    return {
        "l1_invariants": _summarize(by_level[1]),
        "l2_anomalies": _summarize(by_level[2]),
        "l3_drifts": {
            "count": len(l3_drifts),
            "transitions": l3_drifts[:10],
        },
    }


@advisory_fail_open(default=dict, label="mfe_capture aggregator")
async def _aggregate_mfe_capture(window_start: date) -> dict:
    """W3 management KPI (#306 STEP-0 → weekly KPI, 2026-07-05; read-only).

    Aggregate MFE capture on closed partial-taken trades: total_pnl kept vs
    the peak excursion (highest_price_seen − entry_price) × entry_shares.
    Cohort is CUMULATIVE (not window-sliced) so the number stays directly
    comparable to the STEP-0 baseline — 18% on N=10, 2026-07-04
    (docs/analysis/w3_winner_harvest_step0_2026-07-04.md); the v2.0 tier-one
    bar is >50%. Trades that CLOSED inside the window are listed as the
    week's new datapoints. pnl_attribution IS NULL excludes bug-attributable
    rows (methodology KPI, not account accounting). highest_price_seen is a
    post-fill high-water mark — it can UNDERSTATE MFE, so true capture is if
    anything worse than shown. SURFACES only; any tune is trade-state
    (CHANGE_PROCESS + operator sign-off).
    """
    from agents.market_intelligence.db import get_pool

    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT ticker, account_mode, total_pnl, alert_date, signal_type,
                   (highest_price_seen - entry_price) * entry_shares AS mfe_dollars,
                   (closed_at AT TIME ZONE 'America/New_York')::date AS closed_et
            FROM mi_live_trades
            WHERE status = 'closed'
              AND partial_taken = TRUE
              AND pnl_attribution IS NULL
              AND total_pnl IS NOT NULL
              AND highest_price_seen IS NOT NULL
              AND entry_price IS NOT NULL
              AND entry_shares IS NOT NULL
              AND (highest_price_seen - entry_price) * entry_shares > 0
            ORDER BY closed_at DESC
        """)

    if not rows:
        return {"n": 0}

    mfe_total = sum(float(r["mfe_dollars"]) for r in rows)
    kept_total = sum(float(r["total_pnl"]) for r in rows)
    window_closes = [
        {
            "ticker": r["ticker"],
            "account_mode": r["account_mode"],
            "capture_pct": round(float(r["total_pnl"]) / float(r["mfe_dollars"]) * 100),
            "kept": round(float(r["total_pnl"])),
            "mfe": round(float(r["mfe_dollars"])),
        }
        for r in rows
        if r["closed_et"] and r["closed_et"] >= window_start
    ]
    # #662: the cumulative number pools every exit rule, so the line also says how many of its
    # trades ran under TODAY's rules and, where that era can carry one, their own capture.
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.rule_eras import split_current_vs_older
    era_split = None
    if all(r["alert_date"] is not None for r in rows):
        # values = (kept $, peak $) per trade, so each era's own capture can be read from them
        era_split = split_current_vs_older(
            [(float(r["total_pnl"]), float(r["mfe_dollars"])) for r in rows],
            [{"alert_date": r["alert_date"], "signal_type": r["signal_type"]} for r in rows],
            et_today())
    return {
        "n": len(rows),
        "mfe_dollars": round(mfe_total),
        "kept_dollars": round(kept_total),
        "capture_pct": round(kept_total / mfe_total * 100),
        "bar_pct": 50,  # v2.0 tier-one bar (roadmap PART II)
        "window_closes": window_closes[:5],
        "era_split": era_split,
    }


async def _aggregate_trade_postmortems(window_start: date) -> dict:
    """
    Pick the window's best and worst closed trade (by total_pnl) and generate
    one-paragraph postmortem narratives. Sources mi_live_trades when available,
    falls back to mi_paper_trades. Returns {} if neither has closed trades.
    """
    from agents.market_intelligence.db import get_pool
    from agents.market_intelligence.postmortem import generate_postmortem_narrative

    pool = await get_pool()
    async with pool.acquire() as conn:
        # pnl_attribution IS NULL: exclude bug-attributable trades from
        # methodology evaluation. Real P&L still hit the account; the weekly
        # postmortem is about strategy fitness, not account safety.
        rows = await conn.fetch("""
            SELECT ticker, alert_date, total_pnl FROM mi_live_trades
            WHERE status = 'closed' AND alert_date >= $1 AND total_pnl IS NOT NULL
              AND pnl_attribution IS NULL
            ORDER BY alert_date DESC
        """, window_start)
        if not rows:
            rows = await conn.fetch("""
                SELECT ticker, alert_date, total_pnl FROM mi_paper_trades
                WHERE status = 'closed' AND alert_date >= $1 AND total_pnl IS NOT NULL
                ORDER BY alert_date DESC
            """, window_start)

    if not rows:
        return {}

    best = max(rows, key=lambda r: float(r["total_pnl"]))
    worst = min(rows, key=lambda r: float(r["total_pnl"]))

    out: dict = {}
    try:
        out["best"] = {
            "ticker": best["ticker"],
            "alert_date": best["alert_date"].isoformat(),
            "pnl": round(float(best["total_pnl"]), 2),
            "narrative": await generate_postmortem_narrative(
                best["ticker"], best["alert_date"]
            ),
        }
    except Exception as e:
        logger.warning(f"Weekly postmortem (best) failed: {e}")
    if worst["ticker"] != best["ticker"] or worst["alert_date"] != best["alert_date"]:
        try:
            out["worst"] = {
                "ticker": worst["ticker"],
                "alert_date": worst["alert_date"].isoformat(),
                "pnl": round(float(worst["total_pnl"]), 2),
                "narrative": await generate_postmortem_narrative(
                    worst["ticker"], worst["alert_date"]
                ),
            }
        except Exception as e:
            logger.warning(f"Weekly postmortem (worst) failed: {e}")
    return out


from agents.market_intelligence.prose_markers import NEGATIVE_CATALYST_MARKERS_BASE

# Post-mortem loser grading adds retrospective signals (litigation language,
# "or catalyst" tail) that the live EP downgrade gate intentionally doesn't fire on.
_LOSER_NEGATIVE_PROSE_MARKERS = NEGATIVE_CATALYST_MARKERS_BASE + (
    "no specific news or catalyst",
    "class action",
    "lawsuit",
)


async def _aggregate_loser_breakdown(window_start: date) -> dict:
    """Per-loser systematic post-mortem for the weekly digest (#76, 2026-05-11).

    For each closed losing trade in the window, joins to mi_ep_alerts +
    mi_orb_shadow_trades + mi_audit_log to surface methodology-tuning
    signals invisible in aggregate P&L: catalyst-prose vs grade mismatch,
    1-min vs 5-min ORB comparison, gap-through severity, time-to-stop,
    re-entry compound-loss pattern.

    Returns {"losers": [...], "aggregates": {...}}. Empty dict when no
    losing closed trades in window.
    """
    from agents.market_intelligence.db import get_pool

    pool = await get_pool()
    async with pool.acquire() as conn:
        # pnl_attribution IS NULL: exclude bug-attributable trades. The
        # loser breakdown is methodology-tuning telemetry — counting a
        # bug-induced loss as a methodology miss would lead to false fixes.
        losers = await conn.fetch("""
            SELECT
                t.id, t.ticker, t.alert_date, t.signal_type, t.entry_attempt,
                t.account_mode, t.total_pnl, t.entry_price, t.stop_price,
                t.orb_high, t.orb_low, t.filled_at, t.closed_at, t.exits,
                a.ep_score, a.ep_score_scale, a.catalyst_quality, a.catalyst AS catalyst_prose,
                a.pm_rvol, a.gap_pct
            FROM mi_live_trades t
            LEFT JOIN mi_ep_alerts a
                ON a.ticker = t.ticker AND a.alert_date = t.alert_date
            WHERE t.status = 'closed'
              AND t.alert_date >= $1
              AND t.total_pnl < 0
              AND t.pnl_attribution IS NULL
            ORDER BY t.total_pnl ASC
        """, window_start)

        if not losers:
            return {}

        # 5-min ORB shadow for the same (ticker, alert_date) pairs.
        shadow_rows = await conn.fetch("""
            SELECT ticker, alert_date,
                   orb_high::numeric AS s5_orb_high,
                   orb_low::numeric AS s5_orb_low,
                   status AS s5_status,
                   skip_reason AS s5_skip_reason
            FROM mi_orb_shadow_trades
            WHERE bar_size_minutes = 5
              AND alert_date >= $1
        """, window_start)
        shadow_idx = {
            (r["ticker"], r["alert_date"]): dict(r) for r in shadow_rows
        }

        # Earnings-boost audit events keyed by ticker+alert_date.
        boost_rows = await conn.fetch("""
            SELECT summary, (created_at AT TIME ZONE 'America/New_York')::date AS et_date
            FROM mi_audit_log
            WHERE event_type = 'catalyst_earnings_boost'
              AND created_at::date >= $1
        """, window_start)
        # Summary format: "MNDY: routine → strong (earnings_day, source=...)"
        boosted: set[tuple] = set()
        for r in boost_rows:
            summary = r["summary"] or ""
            tick = summary.split(":")[0].strip()
            if tick:
                boosted.add((tick, r["et_date"]))

    def _negative_prose(prose: str | None) -> list[str]:
        if not prose:
            return []
        lower = prose.lower()
        hits = []
        for marker in _LOSER_NEGATIVE_PROSE_MARKERS:
            if marker in lower:
                hits.append(marker)
        return hits

    losers_out: list[dict] = []
    n_blocked_by_5m = 0
    n_wider_stop_5m = 0
    n_prose_mismatch = 0
    n_fast_stop = 0
    n_compound_attempt2 = 0
    gap_through_cents: list[float] = []

    for row in losers:
        trade = dict(row)
        ticker = trade["ticker"]
        alert_d = trade["alert_date"]

        # Parse exits[] for stop fill details.
        exits = trade["exits"]
        if isinstance(exits, str):
            try:
                exits = json.loads(exits)
            except Exception as e:
                logger.debug(f"exits[] JSON parse failed for {ticker} {alert_d}: {e}")
                exits = []
        if not isinstance(exits, list):
            exits = []
        # Pair the stop with its OWN attempt. The trade's filled_at reflects
        # the CURRENT (latest) attempt's fill — so for time-to-stop and
        # gap-through we want the stop_hit that BELONGS to that attempt,
        # not attempt 1's stop on a re-entered trade. exits[] is chronological;
        # the last stop_hit corresponds to the most recent attempt and
        # therefore pairs with the current filled_at.
        stop_hits = [e for e in exits if e.get("reason") == "stop_hit"]
        last_stop = stop_hits[-1] if stop_hits else None

        # Gap-through severity: fill price vs stop price (positive = past stop).
        stop_price = float(trade["stop_price"]) if trade.get("stop_price") else None
        gap_through_dollars: float | None = None
        if last_stop and stop_price:
            try:
                gap_through_dollars = round(
                    float(stop_price) - float(last_stop.get("price") or 0), 4
                )
                if gap_through_dollars > 0:
                    gap_through_cents.append(gap_through_dollars)
            except Exception as e:
                logger.debug(f"Gap-through calc failed for {ticker} {alert_d}: {e}")

        # Time-to-stop: filled_at → matching attempt's stop_hit time.
        time_to_stop_min: float | None = None
        if last_stop and trade.get("filled_at"):
            try:
                from datetime import datetime as _dt
                ts_raw = last_stop.get("time")
                if ts_raw:
                    ts = _dt.fromisoformat(ts_raw.replace("Z", "+00:00")) if isinstance(ts_raw, str) else ts_raw
                    if ts.tzinfo is None:
                        from datetime import timezone as _tz
                        ts = ts.replace(tzinfo=_tz.utc)
                    fa = trade["filled_at"]
                    if fa.tzinfo is None:
                        from datetime import timezone as _tz
                        fa = fa.replace(tzinfo=_tz.utc)
                    time_to_stop_min = round((ts - fa).total_seconds() / 60.0, 1)
                    if time_to_stop_min < 10:
                        n_fast_stop += 1
            except Exception as e:
                logger.debug(f"Time-to-stop calc failed for {ticker} {alert_d}: {e}")

        # Catalyst prose vs grade.
        prose_markers = _negative_prose(trade.get("catalyst_prose"))
        earnings_boosted = (ticker, alert_d) in boosted
        # Mismatch flag: graded strong but prose has negative markers AND
        # no earnings backstop fired. The earnings boost is a legitimate
        # reason for "strong" without specific-news prose, so excluding
        # boosted tickers avoids false positives (MNDY 5/11 class).
        prose_mismatch = (
            trade.get("catalyst_quality") == "strong"
            and bool(prose_markers)
            and not earnings_boosted
        )
        if prose_mismatch:
            n_prose_mismatch += 1

        # 5-min ORB comparison.
        s5 = shadow_idx.get((ticker, alert_d))
        s5_verdict = "no_shadow_data"
        if s5:
            s5_status = (s5.get("s5_status") or "").lower()
            if s5_status == "gate_blocked":
                s5_verdict = "would_block"
                n_blocked_by_5m += 1
            elif s5.get("s5_orb_low") is not None and trade.get("orb_low") is not None:
                if float(s5["s5_orb_low"]) + 0.01 < float(trade["orb_low"]):
                    s5_verdict = "wider_stop"
                    n_wider_stop_5m += 1
                else:
                    s5_verdict = "similar_stop"
            else:
                s5_verdict = "shadow_no_levels"

        # Compound-loss check: if attempt 2 exists, are the two stop losses
        # within 15% of each other (i.e., paid the same loss twice)?
        is_compound = False
        if int(trade.get("entry_attempt") or 1) >= 2:
            stop_hits = [e for e in exits if e.get("reason") == "stop_hit"]
            if len(stop_hits) >= 2:
                p1 = float(stop_hits[0].get("pnl") or 0)
                p2 = float(stop_hits[1].get("pnl") or 0)
                if p1 < 0 and p2 < 0:
                    ratio = abs((p2 - p1) / p1) if p1 != 0 else 1.0
                    if ratio < 0.15:
                        is_compound = True
                        n_compound_attempt2 += 1

        losers_out.append({
            "ticker": ticker,
            "alert_date": alert_d.isoformat(),
            "signal_type": trade.get("signal_type"),
            "account_mode": trade.get("account_mode"),
            "entry_attempt": int(trade.get("entry_attempt") or 1),
            "total_pnl": round(float(trade["total_pnl"]), 2),
            "entry_price": float(trade["entry_price"]) if trade.get("entry_price") else None,
            "stop_price": stop_price,
            # on TODAY'S scale (the weekly window can span a score-scale switch, §9.3);
            # an old-rubric row is left as written and flagged
            "ep_score": (float(_shown_ep_score(trade)) if trade.get("ep_score") else None),
            "ep_score_old_scale": bool(_ep_old_scale_mark(trade)),
            "catalyst_quality": trade.get("catalyst_quality"),
            "earnings_boost_fired": earnings_boosted,
            "prose_negative_markers": prose_markers,
            "prose_mismatch": prose_mismatch,
            "orb1_low": float(trade["orb_low"]) if trade.get("orb_low") else None,
            "orb1_high": float(trade["orb_high"]) if trade.get("orb_high") else None,
            "orb5_low": float(s5["s5_orb_low"]) if s5 and s5.get("s5_orb_low") is not None else None,
            "orb5_high": float(s5["s5_orb_high"]) if s5 and s5.get("s5_orb_high") is not None else None,
            "orb5_verdict": s5_verdict,
            "orb5_skip_reason": s5.get("s5_skip_reason") if s5 else None,
            "gap_through_dollars": gap_through_dollars,
            "time_to_stop_min": time_to_stop_min,
            "is_compound_loss": is_compound,
        })

    n = len(losers_out)
    total_loss = sum(L["total_pnl"] for L in losers_out)
    aggregates = {
        "n_losers": n,
        "total_loss": round(total_loss, 2),
        # Raw counts surfaced alongside pcts so the formatter can switch to
        # "X/N" form at low N (single-trade "100%" reads as statistically
        # significant when it's literally one trade — see #110).
        "n_5m_would_block": n_blocked_by_5m,
        "n_5m_wider_stop": n_wider_stop_5m,
        "n_prose_mismatch": n_prose_mismatch,
        "n_fast_stop_lt_10min": n_fast_stop,
        "pct_5m_would_block": round(100.0 * n_blocked_by_5m / n, 1) if n else 0.0,
        "pct_5m_wider_stop": round(100.0 * n_wider_stop_5m / n, 1) if n else 0.0,
        "pct_prose_mismatch": round(100.0 * n_prose_mismatch / n, 1) if n else 0.0,
        "pct_fast_stop_lt_10min": round(100.0 * n_fast_stop / n, 1) if n else 0.0,
        "n_compound_attempt2": n_compound_attempt2,
        "median_gap_through_dollars": (
            round(sorted(gap_through_cents)[len(gap_through_cents) // 2], 4)
            if gap_through_cents else None
        ),
    }
    return {"losers": losers_out, "aggregates": aggregates}


async def _aggregate_ep_outcomes(days: int) -> dict:
    rows = await get_ep_outcomes(days_back=days)
    by_tier: dict[str, dict] = defaultdict(lambda: {"total": 0, "green": 0, "fwd_1w_sum": 0.0, "fwd_1w_n": 0})
    by_catalyst: dict[str, dict] = defaultdict(lambda: {"total": 0, "green": 0})
    trade_status_counts: Counter = Counter()
    for r in rows:
        tier = r.get("score_tier") or "unknown"
        catalyst = r.get("catalyst_quality") or "unknown"
        fwd = r.get("fwd_1w_pct")
        green = fwd is not None and fwd > 0
        by_tier[tier]["total"] += 1
        by_catalyst[catalyst]["total"] += 1
        trade_status_counts[r.get("trade_status") or "unknown"] += 1
        if green:
            by_tier[tier]["green"] += 1
            by_catalyst[catalyst]["green"] += 1
        if fwd is not None:
            by_tier[tier]["fwd_1w_sum"] += float(fwd)
            by_tier[tier]["fwd_1w_n"] += 1
    return {
        "total": len(rows),
        "by_tier": {t: _finalize_bucket(b) for t, b in by_tier.items()},
        "by_catalyst": {c: _finalize_bucket(b) for c, b in by_catalyst.items()},
        "trade_status": dict(trade_status_counts),
        # #662 — say what the denominator IS. The 2026-09-20 review quoted "0% win rate by
        # tier" off five ALERTS of which one was traded; the narrator had to flag its own
        # confusion. `traded` is the only cohort a trading read may cite.
        "traded": int(trade_status_counts.get("traded", 0)),
        "denominator": "alerts in window — by_tier/by_catalyst are the alert's fwd_1w hit "
                       "rate, not a trade win rate; see `traded` for the traded cohort",
    }


async def _aggregate_9m_outcomes(days: int) -> dict:
    # 9M outcomes live in mi_signal_outcomes with signal_type='9m_ep'.
    # Reuse get_ep_outcomes shape by querying the joined table inline via the
    # audit log? No — simpler: reuse the history endpoint + outcomes join.
    from agents.market_intelligence.db import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT a.ticker, a.alert_date, a.is_anticipation,
                   o.fwd_1d_pct, o.fwd_1w_pct
            FROM mi_9m_ep_alerts a
            LEFT JOIN mi_signal_outcomes o
                ON o.signal_type = '9m_ep'
                AND o.signal_date = a.alert_date
                AND o.identifier = a.ticker
            WHERE a.alert_date >= CURRENT_DATE - $1::int
        """, days)
    total = len(rows)
    with_outcome = [r for r in rows if r["fwd_1w_pct"] is not None]
    green = sum(1 for r in with_outcome if r["fwd_1w_pct"] > 0)
    avg_1w = (sum(float(r["fwd_1w_pct"]) for r in with_outcome) / len(with_outcome)) if with_outcome else None
    return {
        "total": total,
        "with_outcome": len(with_outcome),
        "green": green,
        "win_rate": (green / len(with_outcome)) if with_outcome else None,
        "avg_fwd_1w_pct": round(avg_1w, 2) if avg_1w is not None else None,
    }


async def _aggregate_paper_trades(window_start: date) -> dict:
    """Paper-account trades CLOSED in the window, from mi_live_trades (account_mode = 'paper').

    2026-12-06: this read the legacy mi_paper_trades table (last row 2026-04-14), so it reported
    total_closed 0 every week while breakout v1 closed paper trades — the weekly narrative flagged the
    mismatch two weeks running. Windowed on the CLOSE date (ET) — unlike the losers list and the best / worst reviews, which window on
    the ALERT date across both books.
    `total_pnl` is dollars on this table, so the field is `total_pnl_dollars`, not a percent.
    Bug-attributed trades (pnl_attribution set) are excluded, as on every methodology read.
    """
    from agents.market_intelligence.db import BREAKOUT_V1_ACCOUNT_MODE, get_pool

    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT ticker, total_pnl
            FROM mi_live_trades
            WHERE account_mode = $2
              AND status = 'closed'
              AND closed_at IS NOT NULL
              AND pnl_attribution IS NULL
              AND (closed_at AT TIME ZONE 'America/New_York')::date >= $1
            ORDER BY closed_at DESC
        """, window_start, BREAKOUT_V1_ACCOUNT_MODE)
    rows = [dict(r) for r in rows]
    if not rows:
        return {"total_closed": 0, "win_rate": None, "total_pnl_dollars": None, "best": None, "worst": None}
    pnls = [float(r["total_pnl"]) for r in rows if r.get("total_pnl") is not None]
    wins = [p for p in pnls if p > 0]
    best = max(rows, key=lambda r: float(r.get("total_pnl") or 0))
    worst = min(rows, key=lambda r: float(r.get("total_pnl") or 0))
    return {
        "total_closed": len(rows),
        "win_rate": round(len(wins) / len(pnls), 3) if pnls else None,
        "total_pnl_dollars": round(sum(pnls), 2) if pnls else None,
        "best": {"ticker": best["ticker"], "pnl": round(float(best.get("total_pnl") or 0), 2)},
        "worst": {"ticker": worst["ticker"], "pnl": round(float(worst.get("total_pnl") or 0), 2)},
    }


async def _aggregate_audit_errors(days: int) -> dict:
    """Silent-failure surface — captures *_error AND *_failed event types
    across the past `days`. The 2026-05-10 EP scan outcomes typo lurked
    for weeks because it logged only via logger.error and never hit
    audit. Going forward, any try/except path that catches a job-level
    failure must emit an audit event ending in _error or _failed —
    this aggregator surfaces them unconditionally in the weekly digest.

    Synthetic test events (rows whose summary starts with 'SYNTHETIC TEST'
    — emitted by #48/#49 preflight verifications) are filtered out so the
    digest doesn't false-alarm on operator-triggered exception drills.
    """
    since_hours = days * 24
    err_rows = await get_audit_log(limit=500, since_hours=since_hours, event_type_like="%error%")
    failed_rows = await get_audit_log(limit=500, since_hours=since_hours, event_type_like="%_failed%")

    # A failure that RECOVERED on its own retry is not a silent failure — it is telemetry.
    # Found 2026-08-31: the weekly review reported `stop_update_failed x4, last seen 1d ago` as a
    # live silent failure for two weeks running. Every one was AMLX attempt-1, and the counts
    # matched exactly: 5 stop_update_failed against 5 stop_update_retry_succeeded. The retry
    # fires 3s later and wins, protection never lapses, and order_manager.py already documents
    # this at the raise site (#433, 2026-07-06) and deliberately suppresses the naked-position
    # ALARM for it — but the audit row still said `_failed`, so this aggregator counted it.
    # Cost: a week of the operator treating a healthy self-heal as an open defect on the stop
    # path, which is the one place a false alarm is most expensive.
    #
    # #607 (2026-09-04) FIXED THIS AT THE SOURCE: the raise site now emits
    # `stop_update_retry_triggered` for the transient attempt-1 case (a name that
    # contains neither "_failed" nor "error", so it never enters `err_rows`/
    # `failed_rows` above — this aggregator needs no filter for it going forward)
    # and reserves `stop_update_failed` for the genuinely terminal case (both
    # attempts raised). The block below is now a DATED BRIDGE for rows written
    # BEFORE 2026-09-04 under the old overloaded name, still inside the `days`
    # lookback window — it is not a second parallel classification path. Delete
    # it once the lookback window no longer reaches pre-2026-09-04 rows.
    # A SET, not a map: the recovery is proven by this row's own `attempt` field, not by
    # joining to a counterpart row. It was written as {failed: retry_succeeded} and the
    # value was never read — a mapping the code does not perform invites someone to build
    # on it. (The counterpart type IS `stop_update_retry_succeeded`; that is documentation,
    # not a lookup.)
    _SELF_HEALED = frozenset({"stop_update_failed"})

    def _is_real(r: dict) -> bool:
        s = (r.get("summary") or "").upper()
        return not s.startswith("SYNTHETIC TEST")

    def _recovered(r: dict) -> bool:
        """True when this row is a first-attempt failure whose retry succeeded."""
        if r.get("event_type") not in _SELF_HEALED:
            return False
        detail = r.get("detail") or ""
        try:
            return int(json.loads(detail).get("attempt", 0)) == 1
        except (ValueError, TypeError, AttributeError) as e:
            # NARROW + LOUD, deliberately. A broad silent `except` here would be the exact class
            # this function exists to surface — and the no-silent-failures gate caught me adding
            # one. Fail direction is COUNT IT: an unreadable detail must never buy silence on the
            # stop path, so a malformed row stays in the failure tally and says why.
            logger.warning(
                "silent-failure filter: could not read `attempt` from a %s row (%s: %s) — "
                "COUNTING it as a real failure rather than assuming it self-healed",
                r.get("event_type"), type(e).__name__, e)
            return False

    err_rows = [r for r in err_rows if _is_real(r)]
    failed_rows = [r for r in failed_rows if _is_real(r) and not _recovered(r)]
    # Merge + de-dup (a single event_type matching both globs counts once)
    # Recency per type (weekly-review fix 2026-05-31): the narrator needs last-seen
    # to apply its "count dropped to 0 after a date → likely resolved" rule — e.g.
    # ep_scan_failed hotfixed mid-week 5/26 should read as resolved, not re-surfaced
    # as open. Track max(created_at) per event_type alongside the count.
    # CAVEAT: days_ago is a "hasn't-fired-recently" proxy, NOT a true resolution signal —
    # a weekly-recurring error reads as stale mid-week. Safe because every anomaly line is
    # tagged UNVERIFIED downstream, but don't treat days_ago as proof an error was fixed.
    now = _utcnow()

    def _ts(r: dict):
        t = r.get("created_at")
        if isinstance(t, str):
            try:
                t = datetime.fromisoformat(t.replace("Z", "+00:00"))
            except Exception:  # loud-ok: genuine optional-parse fallback — an
                return None    # unparseable timestamp just drops out of the
                               # recency ordering, nothing to alert on.
        if t is not None and getattr(t, "tzinfo", None) is None:
            t = t.replace(tzinfo=timezone.utc)
        return t

    merged: dict[str, int] = {}
    last_seen: dict = {}
    rows_by_type: dict[str, list[dict]] = defaultdict(list)

    def _bump_last(et: str, r: dict) -> None:
        t = _ts(r)
        if t and (et not in last_seen or t > last_seen[et]):
            last_seen[et] = t

    for r in err_rows:
        merged[r["event_type"]] = merged.get(r["event_type"], 0) + 1
        _bump_last(r["event_type"], r)
        rows_by_type[r["event_type"]].append(r)
    seen_err_types = {er["event_type"] for er in err_rows}
    for r in failed_rows:
        # Avoid double-counting events that match both filters
        if r["event_type"] not in seen_err_types:
            merged[r["event_type"]] = merged.get(r["event_type"], 0) + 1
            rows_by_type[r["event_type"]].append(r)
        _bump_last(r["event_type"], r)
    top5 = sorted(merged.items(), key=lambda kv: -kv[1])[:5]

    # ── #662 DISPOSITION — decided in code, per row, so a closed incident or a deliberate
    # refusal can never be printed as an open anomaly. The 2026-09-20 review listed three
    # "silent failures" and every one was already dealt with (a week-old restart, the Friday
    # outage, a Saturday acceptance probe); a fourth was the probe muzzle refusing a send ON
    # PURPOSE. The system can only honour dispositions it RECORDED — the job ledger and the
    # sender's own exception name — so a hand recovery that wrote nothing still surfaces, and
    # that is correct: the fix is to record it (#672's sweep does), not to guess here.
    job_ids = sorted({j for rows in rows_by_type.values() for j in map(_row_job_id, rows) if j})
    try:
        ledger = await get_job_runs_for(job_ids, since_hours=since_hours) if job_ids else []
    except Exception:  # loud-ok: the ledger is a disposition SOURCE — without it every
        logger.exception("silent-failure disposition: job ledger unavailable — "
                         "job-class rows will read as open rather than recovered")
        ledger = []   # job-class row simply stays open, which is the fail-safe direction.

    dispositioned: list[dict] = []
    typed: list[dict] = []
    for t, c in top5:
        rows = sorted(rows_by_type.get(t, []), key=lambda r: _ts(r) or now)
        # quiet is judged on the newest row of the same source - the job for a job-class row, else
        # the type: one still firing keeps every row live, one that stopped goes quiet as a whole
        # (11-29: one incident read 12 quiet + 25 live)
        newest: dict = {}
        for r in rows:
            k, ts = _row_job_id(r), _ts(r)
            if ts and (newest.get(k) is None or ts > newest[k]):
                newest[k] = ts
        row_out = [_dispose_error_row(r, _ts(r), now, ledger, type_newest=newest.get(_row_job_id(r)))
                   for r in rows]
        worst = max(row_out, key=lambda d: _DISPOSITION_RANK[d["disposition"]])["disposition"] \
            if row_out else "live"
        whys = [d["why"] for d in row_out if d["why"]]
        ls = last_seen.get(t)
        typed.append({
            "event_type": t, "count": c,
            "last_seen": ls.date().isoformat() if ls else None,
            "days_ago": (now - ls).days if ls else None,
            "disposition": worst,
            "open": worst == "live",
            "why": " · ".join(dict.fromkeys(whys)),
            "rows": row_out,
        })
        dispositioned += [{"what": f"{t} at {d['at']}", "rule": f"{d['disposition']}: {d['why']}"}
                          for d in row_out if d["disposition"] != "live"]
    return {
        "total": sum(merged.values()),
        "open_total": sum(1 for e in typed for d in e["rows"] if d["disposition"] == "live"),
        "top_types": typed,
        "dispositioned": dispositioned,
    }


# The probe chokepoint's exception (scripts/probes/_muzzle.TelegramSendRefused): a send it
# refused ON PURPOSE is logged by the sender as `telegram_send_failed` with this name first
# in the detail. Pinned by name in tests/test_weekly_review_report_layout.py so a rename there
# breaks a test, not this classification.
_REFUSED_MARKER = "TelegramSendRefused"
_QUIET_AFTER_DAYS = 2      # the narrator's old "fired in the last day or two" rule, made code
_DISPOSITION_RANK = {"refused": 0, "closed": 1, "recovered": 1, "quiet": 2, "live": 3}


def _row_job_id(r: dict) -> str | None:
    """`job_id` from a job-class audit row's JSON detail (`{"job_id": ..., "rows_written": ...}`)."""
    detail = r.get("detail")
    if isinstance(detail, dict):
        return detail.get("job_id") or None
    if isinstance(detail, str) and detail.lstrip().startswith("{"):
        try:
            return (json.loads(detail) or {}).get("job_id") or None
        except (ValueError, TypeError):
            return None
    return None


def _row_exception(r: dict) -> str | None:
    """The exception class name a sender wrote first in the detail (`Name: message | ...`)."""
    detail = r.get("detail")
    if not isinstance(detail, str):
        return None
    head = detail.split(":", 1)[0].strip()
    return head if head.isidentifier() else None


def _dispose_error_row(r: dict, at: datetime | None, now: datetime, ledger: list[dict],
                       type_newest: datetime | None = None) -> dict:
    """One row → {disposition, why, at, job_id, exception, summary}. Order matters: a refusal
    is deliberate whatever its age; a job with a later clean run or an operator hand-close is
    settled in the ledger; anything else is `quiet` once it has not recurred for
    `_QUIET_AFTER_DAYS`, else `live`."""
    from agents.market_intelligence.job_recovery import TERMINAL
    job_id, exc = _row_job_id(r), _row_exception(r)
    when = at.astimezone(_ET).strftime("%a %m-%d %H:%M ET") if at else "?"
    base = {"at": at.isoformat() if at else None, "when": when, "job_id": job_id,
            "exception": exc, "summary": (r.get("summary") or "")[:140]}
    if exc == _REFUSED_MARKER:
        return {**base, "disposition": "refused",
                "why": "refused on purpose by the probe muzzle (a probe, not a failure)"}
    if job_id and at:
        later = [j for j in ledger if j.get("job_id") == job_id
                 and j.get("started_at") and j["started_at"] > at]
        clean = next((j for j in later if j.get("status") == "success"), None)
        if clean:
            ran = clean["started_at"].astimezone(_ET).strftime("%a %m-%d %H:%M ET")
            return {**base, "disposition": "recovered", "why": f"{job_id} ran clean {ran}"}
        closed = next((j for j in later if j.get("status") in TERMINAL), None)
        if closed:
            note = (closed.get("error_message") or "closed in the job ledger")[:90]
            return {**base, "disposition": "closed", "why": f"{job_id}: {note}"}
    # "has not recurred": the newest row of the same source, not this row's own age; a row with no
    # timestamp stays unknown (live), never borrows another row's age
    ref = (type_newest or at) if at else None
    age = (now - ref).days if ref else None
    if age is not None and age >= _QUIET_AFTER_DAYS:
        return {**base, "disposition": "quiet",
                "why": f"{job_id or exc or 'it'} has not recurred in {age}d ({when})"}
    if job_id:
        # the audit summary is "<job>: cancelled — …; outcome unknown, check downstream tables"
        what = f"{job_id}: {base['summary'].split(':', 1)[-1].split(';', 1)[0].strip()}"
    elif exc:
        msg = (r.get("detail") or "")[len(exc) + 1:].split("|", 1)[0].strip()[:90]
        what = f"{r.get('event_type')} — {exc}: {msg}"
    else:
        what = f"{r.get('event_type')} — {base['summary']}"
    return {**base, "disposition": "live", "why": f"{what} ({when})"}


async def _aggregate_drift_findings(days: int) -> dict:
    """Docs-vs-code/prod drift check (scheduler._post_drift_check_job, nightly, 2026-08-29) —
    the ONLY surface for its UNVERIFIED findings (a dated doc claim nothing can check). DRIFT
    already Telegrams every night it stands (health_checks.run_drift_check); repeating that
    count here too would just be noise. This is deliberately its own light aggregator rather
    than routed through `_aggregate_audit_errors`'s %error%/%_failed% glob — an UNVERIFIED
    claim is not a job failure, and mislabeling it that way would be exactly the kind of
    imprecise event-typing this whole check exists to catch.

    Reads the LATEST persisted snapshot only (event_type=drift_check_snapshot, written every
    run by run_drift_check) — the run-over-run diff logic lives in that job, not here.
    """
    rows = await get_audit_log(limit=1, since_hours=days * 24, event_type="drift_check_snapshot")
    if not rows:
        return {}
    try:
        detail = json.loads(rows[0].get("detail") or "{}")
    except Exception:  # loud-ok: a garbled snapshot just reads as "nothing to report"
        return {}
    return {
        "checked_at": rows[0].get("created_at"),
        "drift_n": detail.get("drift_n", 0),
        "unverified_n": detail.get("unverified_n", 0),
        "prod_reachable": detail.get("prod_reachable"),
        "unverified_claims": detail.get("unverified_claims", [])[:5],
    }


async def _aggregate_theme_churn(days: int) -> dict:
    rows = await get_weekly_theme_churn(days=days)
    return {
        # the uncapped count; `rows` itself stops at 20 (it read 20 every week until 2026-12-28)
        "total_high_churn_pairs": rows[0]["total_pairs"] if rows else 0,
        "top": [
            {
                "ticker": r["ticker"],
                "theme": r["theme_name"],
                "adds": r["add_count"],
                "removes": r["remove_count"],
                "events": r["event_count"],
            }
            for r in rows[:10]
        ],
    }


async def _aggregate_cooldowns(window_start: date) -> dict:
    active = await get_active_cooldowns()
    recent = [
        c for c in active
        if c.get("removed_at") and c["removed_at"].date() >= window_start
    ]
    return {
        "active_count": len(active),
        "triggered_this_week": len(recent),
        "recent": [
            {
                "ticker": r["ticker"],
                "theme": r["theme_name"],
                "reason": (r.get("removal_reason") or "")[:120],
            }
            for r in recent[:3]
        ],
    }


async def _aggregate_clusters(today: date) -> dict:
    rows = await get_correlation_clusters(today)
    if not rows:
        return {"count_today": 0, "avg_cohesion": None}
    cohesions = [float(r["mean_corr"]) for r in rows if r.get("mean_corr") is not None]
    return {
        "count_today": len({r["cluster_hash"] for r in rows}),
        "avg_cohesion": round(sum(cohesions) / len(cohesions), 3) if cohesions else None,
    }


async def _aggregate_regime(days: int) -> dict:
    current = await get_latest_regime()
    since_hours = days * 24
    transitions = await get_audit_log(
        limit=50, since_hours=since_hours, event_type="regime_transition"
    )
    return {
        "current": (current or {}).get("regime"),
        "ep_threshold": (current or {}).get("ep_threshold"),
        "transitions_this_week": len(transitions),
    }


async def _aggregate_crypto_readiness(window_days: int) -> dict:
    """Deterministic readiness audit of the crypto RS shadow-mode module.

    Returns a dict consumed by both Sonnet (for context) and the deterministic
    `_format_crypto_section` appendix. Verdict computed here, not by the LLM —
    "ready to flip" is binary; LLM judgment would muddy it.

    Returns empty dict if crypto schema isn't installed (graceful degradation
    for environments where the module hasn't been deployed yet).
    """
    from agents.market_intelligence.db import get_pool
    pool = await get_pool()
    try:
        async with pool.acquire() as conn:
            schema_check = await conn.fetchval(
                "SELECT to_regclass('public.crypto_universe')"
            )
            if schema_check is None:
                return {}

            from agents.market_intelligence.constants import CRYPTO_RS_ENABLED

            universe_size = await conn.fetchval("SELECT COUNT(*) FROM crypto_universe")
            watchlist_total = await conn.fetchval("SELECT COUNT(*) FROM crypto_watchlist")
            watchlist_unresolved = await conn.fetchval(
                "SELECT COUNT(*) FROM crypto_watchlist WHERE coin_id LIKE '_unresolved_%'"
            )
            categories_pairs = await conn.fetchval("SELECT COUNT(*) FROM crypto_categories")
            rs_history_days = await conn.fetchval(
                "SELECT COUNT(DISTINCT score_date) FROM crypto_rs_scores"
            ) or 0
            macro_history_days = await conn.fetchval(
                "SELECT COUNT(DISTINCT date) FROM crypto_total3"
            ) or 0
            stablecoin_history_days = await conn.fetchval(
                "SELECT COUNT(DISTINCT date) FROM crypto_stablecoin_flows"
            ) or 0

            ingest_attempts_7d = await conn.fetchval(
                """
                SELECT COUNT(*) FROM mi_audit_log
                WHERE event_type = 'crypto_ingest_completed'
                  AND created_at >= NOW() - INTERVAL '7 days'
                """
            ) or 0
            ingest_errors_7d = await conn.fetchval(
                """
                SELECT COUNT(*) FROM mi_audit_log
                WHERE event_type = 'crypto_ingest_error'
                  AND created_at >= NOW() - INTERVAL '7 days'
                """
            ) or 0
            last_trigger_row = await conn.fetchrow(
                """
                SELECT triggered_at, alert_type FROM crypto_dominance_alerts
                ORDER BY triggered_at DESC LIMIT 1
                """
            )
            pre_arm_7d = await conn.fetchval(
                """
                SELECT COUNT(*) FROM mi_audit_log
                WHERE event_type = 'crypto_trigger_pre_arm'
                  AND created_at >= NOW() - INTERVAL '7 days'
                """
            ) or 0
    except Exception as e:
        logger.exception("crypto readiness audit failed")
        # Write to mi_audit_log so the daily error-check surface picks it up;
        # otherwise a dropped table or schema rename makes this section silently
        # disappear from weekly digests forever.
        try:
            from agents.market_intelligence.db import log_audit_event
            await log_audit_event(
                "crypto_readiness_audit_error",
                f"weekly review crypto aggregator crashed: {type(e).__name__}",
                str(e)[:4000],
            )
        except Exception:  # loud-ok: double-failure — nothing more we can do
            pass
        return {}

    # Hard gates for "ready to flip"
    blockers: list[str] = []
    if rs_history_days < 30:
        blockers.append(f"need {30 - rs_history_days} more days of RS history (have {rs_history_days}d)")
    if macro_history_days < 90:
        blockers.append(f"need {90 - macro_history_days} more days of macro history for trigger SMA90 (have {macro_history_days}d)")
    if watchlist_unresolved and watchlist_unresolved > 0:
        blockers.append(f"{watchlist_unresolved} watchlist coin(s) still unresolved")
    if categories_pairs == 0:
        blockers.append("crypto_categories empty (Sunday refresh hasn't populated yet)")
    if ingest_errors_7d > 0:
        blockers.append(f"{ingest_errors_7d} crypto_ingest_error events in last 7d")
    if ingest_attempts_7d < 6:
        blockers.append(f"only {ingest_attempts_7d}/7 nightly ingests succeeded (job may not be registered or running)")

    is_live = bool(CRYPTO_RS_ENABLED)
    if blockers:
        verdict_emoji = "⚠️" if (ingest_errors_7d > 0 or watchlist_unresolved > 0) else "⏳"
        verdict = f"{verdict_emoji} not ready: " + "; ".join(blockers)
    elif is_live:
        # Already flipped; gates clean = ongoing health, not a call to action.
        verdict = "✅ live; gates clean"
    else:
        verdict = "✅ ready to flip CRYPTO_RS_ENABLED=true"

    return {
        "shadow_mode": not CRYPTO_RS_ENABLED,
        "universe_size": universe_size,
        "watchlist_total": watchlist_total,
        "watchlist_unresolved": watchlist_unresolved,
        "categories_pairs": categories_pairs,
        "rs_history_days": rs_history_days,
        "macro_history_days": macro_history_days,
        "stablecoin_history_days": stablecoin_history_days,
        "ingest_attempts_7d": ingest_attempts_7d,
        "ingest_errors_7d": ingest_errors_7d,
        "pre_arm_7d": pre_arm_7d,
        "last_trigger_at": last_trigger_row["triggered_at"].isoformat() if last_trigger_row else None,
        "blockers": blockers,
        "verdict": verdict,
        # #662, 2026-09-20: the ACTION head used to decide by string-matching `verdict` for the
        # words "ready to flip" / "live". A wording tweak — an emoji, a rephrase — would have
        # silently stopped the "needs you" line from ever firing, which is the exact silent drop
        # this whole report restructure exists to remove. Decide on the facts, render separately.
        "is_live": is_live,
        "ready_to_flip": not blockers and not is_live,
    }


async def _aggregate_shadow_orb_outcomes(window_days: int) -> dict:
    """Compare 5-min shadow ORB outcomes to live 1-min ORB on the same alerts.

    Joins `mi_orb_shadow_trades` (5m ORB, telemetry-only) to `mi_live_trades`
    on `(ticker, alert_date)` so per-alert R deltas surface — population
    averages would mask "5m wins on bounce, loses on extended" because
    bucket-level dilutes the per-alert truth.

    Returns empty dict if `mi_orb_shadow_trades` doesn't exist (graceful
    degradation for environments where the schema migration hasn't run).

    Slice caveat: `shape_tag` is populated only on `signal_type='9m_day2'`
    rows. MAGNA53 rows store NULL — by-shape deltas are 9M-cohort only.

    Excludes `quarantined` rows (#482, 2026-08-17) — resumed-from-freeze
    rows whose total_pnl/status is fabricated (#216) — from both the
    `entered` count and the paired-R evidence. This is the #482 N>=30
    evidence path; a quarantined row here would let a real bracket-geometry
    decision get made on fabricated numbers.
    """
    from agents.market_intelligence.db import get_pool
    pool = await get_pool()
    try:
        async with pool.acquire() as conn:
            schema_check = await conn.fetchval(
                "SELECT to_regclass('public.mi_orb_shadow_trades')"
            )
            if schema_check is None:
                return {}

            counts = await conn.fetchrow(
                """
                SELECT
                  COUNT(*) FILTER (WHERE status='open' OR status='closed') AS entered,
                  COUNT(*) FILTER (WHERE status='no_entry')                AS no_entry,
                  COUNT(*) FILTER (WHERE status='gate_blocked')            AS gate_blocked
                FROM mi_orb_shadow_trades
                WHERE bar_size_minutes = 5
                  AND alert_date >= CURRENT_DATE - ($1::int * INTERVAL '1 day')
                  AND NOT quarantined
                """,
                window_days,
            )

            paired = await conn.fetch(
                """
                WITH paired AS (
                  SELECT
                    shadow.ticker,
                    shadow.alert_date,
                    shadow.signal_type,
                    shadow.shape_tag,
                    live.total_pnl   / NULLIF(live.risk_dollars,   0) AS r_1m,
                    shadow.total_pnl / NULLIF(shadow.risk_dollars, 0) AS r_5m
                  FROM mi_orb_shadow_trades shadow
                  JOIN mi_live_trades live
                    ON live.ticker = shadow.ticker
                   AND live.alert_date = shadow.alert_date
                  WHERE shadow.bar_size_minutes = 5
                    AND shadow.alert_date >= CURRENT_DATE - ($1::int * INTERVAL '1 day')
                    AND shadow.status = 'closed'
                    AND live.status   = 'closed'
                    AND live.pnl_attribution IS NULL
                    AND shadow.risk_dollars > 0
                    AND live.risk_dollars > 0
                    AND NOT shadow.quarantined
                )
                SELECT
                  signal_type,
                  shape_tag,
                  COUNT(*)            AS n_paired,
                  AVG(r_1m)           AS avg_r_1m,
                  AVG(r_5m)           AS avg_r_5m,
                  AVG(r_5m - r_1m)    AS per_alert_delta
                FROM paired
                GROUP BY signal_type, shape_tag
                ORDER BY per_alert_delta DESC NULLS LAST
                """,
                window_days,
            )
    except Exception:
        logger.exception("shadow_orb aggregator failed")
        return {}

    paired_rows = [dict(r) for r in paired]
    total_paired = sum(int(r["n_paired"] or 0) for r in paired_rows)

    by_shape = [
        {
            "signal_type": r["signal_type"],
            "shape_tag": r["shape_tag"],
            "n": int(r["n_paired"] or 0),
            "avg_r_1m": round(float(r["avg_r_1m"] or 0), 2),
            "avg_r_5m": round(float(r["avg_r_5m"] or 0), 2),
            "per_alert_delta": round(float(r["per_alert_delta"] or 0), 2),
        }
        for r in paired_rows
        if (r["n_paired"] or 0) >= 5
    ]

    return {
        "entered": int(counts["entered"] or 0),
        "no_entry": int(counts["no_entry"] or 0),
        "gate_blocked": int(counts["gate_blocked"] or 0),
        "paired_closed_total": total_paired,
        "by_shape": by_shape[:5],
    }


def _judge_holds(data: dict) -> int:
    """Alerts the judge graded and left at our tier: graded minus the ones it moved up or down (never < 0)."""
    return max((data.get("judged") or 0) - (data.get("promotes") or 0) - (data.get("demotes") or 0), 0)


def _format_judge_section(data: dict) -> str:
    """Holistic judge weekly roll-up (#240/#249). Deterministic — SURFACES the
    judge's week (graded count, ▲/▼ split, fail-open rate, fire-axes spread);
    never prescribes. N=0 heartbeat keeps a dead writer distinguishable from a
    quiet week (#173 insurance). Per-delta detail lives in the 16:25 digest +
    judge_delta_review.py."""
    total = data.get("total") or 0
    if not total:
        return "⚖️ *Holistic judge (#240):* 0 live alerts in window"
    judged = data.get("judged") or 0
    holds = _judge_holds(data)
    lines = [
        "⚖️ *Holistic judge (#240 — load-bearing since 6/10) — sets the ALERT TIER only*",
        "```",
        f"Graded {judged}/{total} alerts   "
        f"▲{data.get('promotes', 0)} ▼{data.get('demotes', 0)} ={holds}",
        f"Fail-open to our score: {total - judged}   "
        f"(tier set by judge:{data.get('judge_driven', 0)} "
        f"by our score:{data.get('fallbacks', 0)})",
        f"Fire axes: seen {data.get('fire_seen', 0)} · none {data.get('no_fire', 0)}",
        "```",
        "_Per-delta review: `judge_delta_review.py` + the 16:25 digest._",
    ]
    return "\n".join(lines)


def _judge_message(data: dict) -> str:
    """#700: the holistic judge's week as ONE line (the full block - a code fence of three lines and a
    pointer - is in the stored full text). Zero alerts reads exactly as before: a heartbeat."""
    total = data.get("total") or 0
    if not total:
        return _format_judge_section(data)
    judged = data.get("judged") or 0
    holds = _judge_holds(data)
    return (f"⚖️ *Holistic judge:* graded {judged} of {total} alerts — {data.get('promotes', 0)} up, "
            f"{data.get('demotes', 0)} down, {holds} held · {total - judged} fell back to our score · "
            f"fire axes seen on {data.get('fire_seen', 0)}, none on {data.get('no_fire', 0)}")


def _loser_agg_line(agg: dict) -> str:
    """Week-over-week methodology signals across the losers. At N<5, single-trade "100%" is
    misleading; show raw counts instead. Shared by the full section and the message."""
    n = agg.get("n_losers", 0)
    median_gt = agg.get("median_gap_through_dollars")

    def _agg(label: str, count_key: str, pct_key: str) -> str:
        cnt = agg.get(count_key, 0)
        if n < 5:
            return f"{label}: {cnt}/{n}"
        return f"{label}: {agg.get(pct_key, 0):.0f}%"

    agg_bits = [
        _agg("5m-blocked",     "n_5m_would_block",     "pct_5m_would_block"),
        _agg("5m-wider",       "n_5m_wider_stop",      "pct_5m_wider_stop"),
        _agg("prose-mismatch", "n_prose_mismatch",     "pct_prose_mismatch"),
        _agg("fast-stop<10m",  "n_fast_stop_lt_10min", "pct_fast_stop_lt_10min"),
    ]
    if median_gt is not None:
        agg_bits.append(f"med gap-thru ${median_gt:.2f}")
    if agg.get("n_compound_attempt2", 0):
        agg_bits.append(f"compound att2: {agg['n_compound_attempt2']}")
    return "_" + " · ".join(agg_bits) + "_"


_LOSER_ROW_CAP = 10          # losers listed by name; the aggregates capture the tail


def _loser_flags(L: dict) -> list[tuple[str, str]]:
    """One losing trade's flags as (emoji form, words form) pairs - the full section prints the first
    (with a legend), the message the second. ONE set of tests and thresholds, so the two cannot disagree
    about which flags a trade carries. The 5-minute-ORB reason is shortened in words:
    'setup:stop_too_wide: ORB range $16.58 (5.7%) > 1.5x ATR $15.70' reads 'range 5.7% > 1.5x ATR'."""
    flags: list[tuple[str, str]] = []
    if L.get("prose_mismatch"):
        flags.append(("📰 prose↔grade", "catalyst grade vs prose mismatch"))
    if L.get("orb5_verdict") == "would_block":
        reason = re.sub(r"^setup:\w+:\s*", "", str(L.get("orb5_skip_reason") or "")).strip()
        m = re.match(r"ORB range \$[\d.,]+ \(([\d.]+%)\) > ([\d.]+x) ATR", reason)
        if m:
            reason = f"range {m.group(1)} > {m.group(2)} ATR"
        flags.append(("⛔ 5m blocked",
                      "the 5-min ORB would have blocked it" + (f" ({reason})" if reason else "")))
    elif L.get("orb5_verdict") == "wider_stop":
        flags.append((f"🪜 5m stop ${L['orb5_low']:.2f}", f"5-min ORB stop would sit at ${L['orb5_low']:.2f}"))
    if (L.get("time_to_stop_min") or 999) < 10:
        flags.append((f"⏱ {L['time_to_stop_min']:.1f}m", f"stopped in {L['time_to_stop_min']:.1f}m"))
    if L.get("is_compound_loss"):
        flags.append(("🔁 compound", "second attempt, compound loss"))
    if (L.get("gap_through_dollars") or 0) > 0.05:
        flags.append((f"⚡ gap-thru ${L['gap_through_dollars']:.2f}",
                      f"filled ${L['gap_through_dollars']:.2f} past the stop"))
    if L.get("earnings_boost_fired"):
        flags.append(("📅 earnings", "earnings backstop fired"))
    return flags


def _loser_flag_words(L: dict) -> list[str]:
    """One losing trade's flags in WORDS (the full section uses emoji + a legend)."""
    return [words for _emoji, words in _loser_flags(L)]


def _loser_rows(losers: list[dict], column: int) -> list[str]:
    """The per-loser lines, in the order given (most recent / largest loss first, already sorted by P&L) and
    capped at `_LOSER_ROW_CAP` to keep the digest scannable, then the count of the rest. `column` picks the
    flags' form: 0 = emoji (the full section), 1 = words (the message)."""
    lines = []
    for L in losers[:_LOSER_ROW_CAP]:
        attempt_marker = f" att{L['entry_attempt']}" if L.get("entry_attempt", 1) > 1 else ""
        flags = [f[column] for f in _loser_flags(L)]
        lines.append(f"• `{L['ticker']}` {L['alert_date']}{attempt_marker} ${L['total_pnl']:+,.0f}"
                     + (" · " + " · ".join(flags) if flags else ""))
    if len(losers) > _LOSER_ROW_CAP:
        lines.append(f"_(+ {len(losers) - _LOSER_ROW_CAP} more losers, see DB row)_")
    return lines


def _loser_message(loser_breakdown: dict) -> str:
    """#700: the week's losers for the message - the header, one line per loser with its flags in words,
    and the aggregate line only from five losers up (below that it is single-trade percentages). The
    5-minute-ORB explainer and the emoji legend are in the full text."""
    losers = (loser_breakdown or {}).get("losers") or []
    agg = (loser_breakdown or {}).get("aggregates") or {}
    if not losers:
        return ""
    n_l = agg.get("n_losers", 0)
    lines = [f"❌ *Losers post-mortem ({n_l} trade{'s' if n_l != 1 else ''} · ${agg.get('total_loss', 0):+,.0f})*"]
    lines += _loser_rows(losers, 1)
    if agg.get("n_losers", 0) >= 5:
        lines.append(_loser_agg_line(agg))
    return "\n".join(lines)


def _format_loser_section(loser_breakdown: dict) -> str:
    """Deterministic per-loser breakdown for the weekly digest (#76).

    Surfaces methodology-tuning signals (catalyst-prose mismatch, 1m vs
    5m ORB, gap-through, fast stops, compound losses) verbatim — no LLM
    paraphrasing so exact stop prices and verdicts land in the digest.
    """
    if not loser_breakdown:
        return ""
    losers = loser_breakdown.get("losers") or []
    agg = loser_breakdown.get("aggregates") or {}
    if not losers:
        return ""

    lines = [
        f"❌ *Losers post-mortem ({agg.get('n_losers', 0)} trades · "
        f"${agg.get('total_loss', 0):+,.0f})*",
        "_5m refs the `shadow_orb_5m` strategy — telemetry-only 5-min ORB "
        "tracker. Per-row 🪜 / ⛔ flags show what that strategy would have "
        "done differently vs. the live 1-min ORB._",
    ]
    lines += _loser_rows(losers, 0)

    # Aggregate roll-up — week-over-week methodology signals (shared with the #700 message).
    lines.append(_loser_agg_line(agg))
    lines.append(
        f"_Legend: 📰=catalyst grade vs prose mismatch · ⛔=5m ORB would block · "
        f"🪜=5m ORB stop wider · ⏱=stopped <10m post-fill · 🔁=att2 loss within 15% "
        f"of att1 · ⚡=fill past stop · 📅=earnings backstop fired_"
    )
    return "\n".join(lines)


_REVIEWS_RENDER_CAP = 8      # an un-scannable wall is WHY the list got ignored
_REVIEWS_STALE_DAYS = 30     # ripe this long = forgotten, not waiting


def _review_era_note(r: dict) -> str:
    """#662 — beside a ripe review's age, the rules that moved since it was WRITTEN. The
    2026-09-20 edition presented the extension-cap review as 'ripe 5d' when its question was
    about a cap reverted three weeks earlier; age said nothing, the switch count would have.
    Empty when the registry entry carries no `added_on`."""
    from agents.market_intelligence.rule_eras import rule_switches_since
    added = r.get("added_on")
    if isinstance(added, str):
        try:
            added = date.fromisoformat(added)
        except ValueError:
            return ""
    if not isinstance(added, date):
        return ""
    switches = rule_switches_since(added)
    if not switches:
        return f" · written {added}, no rule change since"
    n = len(switches)
    return (f" · written {added}, {n} rule change{'s' if n != 1 else ''} since "
            f"(latest {switches[-1][0]}) — re-check the question against the live rule")


def _format_pending_reviews_section(pending: dict, *, today: date | None = None) -> str:
    """Deterministic Reviews-ready block (#412) — data-gated reviews whose threshold flipped.
    Rendered in code (not the LLM) so an actionable title can't be truncated (the 'ADV top-50
    probe…' → 'ADV' nit). Since 2026-10-05 it LEADS THE FOLD (the head counts it under Needs me: ripe reviews
    are my work, not his) — one line per item, the stale ones marked 🔴 — so it must stay scannable. Empty when nothing is ready."""
    ready = (pending or {}).get("ready") or []
    if not ready:
        return ""

    # ⚠ AGE + a CAP (2026-08-02). The registry had 124 reviews with **50 already ripe, the oldest
    # 72 days** — they surfaced here every Sunday and nothing happened. A list that fires and is
    # ignored is not a gate, it is a pile; the same defect the PLAN board had before the growth
    # ceiling. Two teeth, both deliberately mild:
    #   1. AGE per item — "ripe 72d" makes a forgotten review impossible to read as new.
    #   2. A CAP on how many render — an un-scannable wall is WHY it got ignored. The overflow is
    #      COUNTED, never hidden: silently truncating would be the same failure wearing a tidier
    #      face.
    # Deliberately NOT auto-closing or auto-deferring anything: a stale review still holds a real
    # question, and disposing of it is the operator's call (this file's own status semantics).
    from datetime import date as _date
    from agents.market_intelligence.collector import et_today as _et_today
    _today = today or _et_today()

    def _age(r):
        d = r.get("earliest_review_date")
        if isinstance(d, str):
            try:
                d = _date.fromisoformat(d)
            except ValueError:
                return None
        return (_today - d).days if isinstance(d, _date) else None

    # ⚠ AGE MEANS DIFFERENT THINGS FOR DIFFERENT KINDS (2026-08-03). Running every ripe predicate
    # against prod showed the oldest items on this board were TRIPWIRES — `orb_entry_stuck_pending_
    # new` (P0) reads 0/1 across 67 days because the RDW bug HAS NOT RECURRED since its 5/28 fix.
    # Rendering that as "ripe 67d, oldest" turns good news into an accusation of neglect, and I was
    # one step from closing it — which would have deleted a working tripwire. So age is shown only
    # where it means waiting; a tripwire reports the silence instead, and a cadence review just
    # says it is due.
    def _kind(r):
        k = (r.get("kind") or "accrual").strip().lower()
        return k if k in ("accrual", "tripwire", "cadence") else "accrual"

    # #517 2026-08-17 — a date-fire predicate is not real accrual either (same reasoning as
    # tripwire/cadence below): its "age" is just how long ago the calendar floor passed, not how
    # long real evidence has sat unread. Without this, a date-fire item still trips the ≥30d
    # stale banner even though its own tag correctly says "not evidence-gated" — visibly
    # inconsistent with the thing #517 exists to fix.
    def _is_date_fire(r):
        return bool((r.get("evidence_flags") or {}).get("date_fire"))

    def _counts_as_accrual(r):
        return _kind(r) == "accrual" and not _is_date_fire(r)

    # Only ACCRUAL age counts as staleness — a quiet tripwire is the system working.
    scored = sorted(ready, key=lambda r: -((_age(r) or 0) if _counts_as_accrual(r) else -1))
    shown, overflow = scored[:_REVIEWS_RENDER_CAP], scored[_REVIEWS_RENDER_CAP:]
    n_stale = sum(1 for r in scored
                  if _counts_as_accrual(r) and (_age(r) or 0) >= _REVIEWS_STALE_DAYS)

    head = f"📅 *Reviews ready* ({len(scored)}) — data-gated thresholds flipped; I run each and bring you only its result:"
    if n_stale:
        head += f"\n⚠️ _{n_stale} have been ripe ≥{_REVIEWS_STALE_DAYS}d — surfacing is not triage._"
    lines = [head]
    for r in shown:
        title = (r.get("title") or r.get("review_id") or "?").strip()
        action = (r.get("action_when_ready") or "").strip()
        # one line per item: a YAML block scalar carries its own newlines, collapse them
        first = " ".join(action.split(". ")[0].rstrip(".").split()) if action else ""
        age, kind = _age(r), _kind(r)
        flags = r.get("evidence_flags") or {}
        if flags.get("date_fire"):
            # #517 2026-08-17 — a predicate with no FROM clause is a function of the calendar
            # only, never real accrued evidence, even though it is written as SQL and looks like
            # a threshold (exposure_family_cap_promotion was exactly this shape). Rendering it as
            # "ripe Nd" claims evidence that was never gathered — say what it actually is.
            tag = " _[date-only — not evidence-gated]_"
        elif kind == "tripwire":
            fired = (r.get("current_count") or 0) >= (r.get("threshold") or 1)
            tag = (" _[FIRED]_" if fired
                   else f" _[no recurrence in {age}d]_" if age else " _[armed]_")
        elif kind == "cadence":
            tag = " _[periodic — due]_"
        else:
            tag = f" _[ripe {age}d]_" if age else ""
        # #662 — a stale accrual item is the alarm this block exists for: it leads with 🔴 so
        # 56 days ripe shouts from the head of the message instead of sitting in a list.
        stale = _counts_as_accrual(r) and (age or 0) >= _REVIEWS_STALE_DAYS
        marker = "🔴" if stale else "•"
        if len(title) > _HEAD_TITLE_CAP:
            title = title[:_HEAD_TITLE_CAP - 1].rstrip() + "…"
        line = (f"{marker} *{title}*{tag}{_review_era_note(r)}"
                + (f" — {first}." if first else ""))
        # #517 2026-08-17 — an entry that already fired once and came back inconclusive (mis-
        # scoped cohort, too thin after a fix, etc.) is not a fresh look; a bare re-surface reads
        # as untouched. `stop_too_wide_outcome_cohort` is the worked example this was built for.
        if r.get("last_run_inconclusive_on"):
            lines_note = (f"already ran {r['last_run_inconclusive_on']}, inconclusive — "
                          f"not a fresh look")
            line += f"\n    ↻ _{lines_note}._"
        # Population-mismatch: the predicate reads a table with a column that separates
        # different questions (which setup, which entry mode, which account) and never filters
        # on it. Show what it actually counted, broken down by that column, so a real mismatch
        # (two populations sharing the count) is visible at a glance instead of after a full
        # review runs on the wrong cohort (stop_too_wide_outcome_cohort, #517).
        mismatch = flags.get("population_mismatch") or []
        if mismatch:
            breakdown = r.get("population_breakdown") or {}
            for col_tag in mismatch:
                rows = breakdown.get(col_tag)
                detail = (" `(" + ", ".join(f"{v}={n}" for v, n in rows) + ")`") if rows else ""
                line += (f"\n    ⚠ _pop-check:_ `{col_tag}` not filtered{detail} — "
                         f"confirm this cohort matches the question.")
        # #573 2026-08-30 — a predicate that reads a table but has no declared population
        # (`discriminates_on` missing from its YAML entry) must not read as "checked, clean" just
        # because `population_mismatch` is empty — that silence is exactly the defect #573 fixes.
        if flags.get("population_undeclared"):
            line += ("\n    ⚠ _pop-check:_ population not yet declared "
                     "(`discriminates_on` missing) — coverage unknown, confirm by hand.")
        lines.append(line)
    if overflow:
        lines.append(f"_…and {len(overflow)} more ripe, oldest-first above. "
                     f"Full list: `/reviews`._")
    return "\n".join(lines)


async def _spend_envelope_section() -> str:
    """FL-6 / #378 S-C — the cost-envelope appendix: month-to-date Anthropic LLM spend
    (from the #377 `api_usage` meter) vs `ANTHROPIC_MONTHLY_BUDGET`, top callers, a ceiling
    flag, and the fixed-subs reminder. Deterministic (no LLM); the ONE routine surface that
    completes FL-6 (the /status board + the budget alert already exist). Fails to '' so a
    meter/DB hiccup never breaks the digest.
    ⚠ NO PRODUCTION CALLER since #662 (2026-09-20): `_assemble_report` uses the tuple-returning sibling so the head and the fold can be split. This stays as the single-string surface its tests exercise — it DELEGATES, so it cannot drift from the sibling — but do not read it as a live render path.
    """
    text, _cost, _budget, _over = await _spend_envelope()
    return text


async def _spend_envelope() -> tuple[str, float, float, bool]:
    """`_spend_envelope_section` plus the numbers the #662 head needs: (text, cost, budget,
    over_budget) — one query, two consumers."""
    from agents.market_intelligence.db import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        total = await conn.fetchrow(
            "SELECT COUNT(*) AS calls, COALESCE(SUM(cost_usd), 0) AS cost "
            "FROM api_usage WHERE created_at >= date_trunc('month', now())"
        )
        callers = await conn.fetch(
            "SELECT caller, COALESCE(SUM(cost_usd), 0) AS cost FROM api_usage "
            "WHERE created_at >= date_trunc('month', now()) "
            "GROUP BY caller ORDER BY cost DESC LIMIT 3"
        )
    cost = float(total["cost"] or 0) if total else 0.0
    calls = int(total["calls"] or 0) if total else 0
    budget = float(os.environ.get("ANTHROPIC_MONTHLY_BUDGET", "0") or 0)

    lines = ["💵 *Cost envelope (MTD)*"]
    if budget > 0:
        pct = (cost / budget) * 100
        flag = " 🔴 OVER" if cost > budget else (" 🟠" if pct >= 80 else " ✓")
        lines.append(f"LLM: ${cost:.2f} / ${budget:.0f} ({pct:.0f}%){flag} · {calls} calls")
    else:
        lines.append(f"LLM: ${cost:.2f} · {calls} calls (no budget set — set ANTHROPIC_MONTHLY_BUDGET)")
    for r in callers:
        lines.append(f"  {r['caller'].replace('_', ' ')}: ${float(r['cost'] or 0):.2f}")
    # fixed-subs note (not in the LLM meter — keeps the envelope honest, #378 S-C)
    lines.append("_+ fixed infra/data subs (server · Polygon · FMP) not metered here — see the cost-envelope doc._")
    return "\n".join(lines), cost, budget, (budget > 0 and cost > budget)


async def _early_window_drift_section() -> str:
    """#454 R3 part (1) — early-window drift line: the SIGNED #268b kill/scale bands
    (`kill_scale_bands.py`) are silent below `_SAMPLE_FLOOR` (20 closed live trades, ~3
    months at the live rate) — only the equity guards bind before then (premortem R3,
    docs/analysis/premortem_450_2026-07-11.md). This prints the ROLLING live expectancy
    (mean realized R = total_pnl/risk_placed over closed `account_mode='live'` trades, where
    risk_placed is the risk ACTUALLY placed at the stop — prefers `risk_dollars_actual`,
    falls back to `entry_shares * (entry_price - hard_stop)`; #586 — not the pre-cap
    `risk_dollars` budget. This reads `inputs["realized_rs"]` straight from
    `assemble_band_inputs`, so it is BY CONSTRUCTION the SAME cohort + denominator the bands
    themselves gate on) against the #268b calibration envelope from closed-trade 5 onward,
    so a bad early cohort isn't fully invisible pre-floor.

    INFORMATIONAL ONLY — mirrors replay_regression.py's no-verdict posture. Changes NOTHING
    about the bands; the operator reads the number, the bands still gate at n=20.

    The envelope (`kill_scale_bands.CALIBRATION_ENVELOPE`) does not store a full percentile
    curve — only two trailing-20-window reference points computed over the #268b n=399
    cohort (`trailing20_p5_r`, `trailing20_min_r`). No richer percentile series is
    programmatically stored anywhere, so this compares the rolling CUMULATIVE mean against
    those two stored thresholds and says so explicitly in the line — they are a reference
    band from a full-year trailing-20 distribution, not a literal same-window statistic at
    n<20.

    Omitted entirely below n=5 (too thin to show anything meaningful — matches the
    mfe_capture/crypto appendix convention of no misleading near-empty line).
    ⚠ NO PRODUCTION CALLER since #662 (2026-09-20): `_assemble_report` uses the tuple-returning sibling so the head and the fold can be split. This stays as the single-string surface its tests exercise — it DELEGATES, so it cannot drift from the sibling — but do not read it as a live render path.
    """
    from agents.market_intelligence.collector import et_today
    text, _suppressed = await _early_window_drift_review(et_today())
    return text


async def _early_window_drift_review(today: date) -> tuple[str, dict | None]:
    """`_early_window_drift_section` with the #662 rule applied: the rolling mean is a
    trailing window over every closed live trade, so it carries the rule-era clause or its
    numbers are SUPPRESSED (with the reason recorded) — never printed pooled across the
    2026-09-06 exit-rule change. Returns (text, suppressed-record-or-None).
    ⚠ NO PRODUCTION CALLER (#662, #700): `_assemble_report` calls `_early_window_drift_parts`; this stays
    as the 2-tuple surface its tests exercise and delegates, so it cannot drift from it."""
    text, suppressed, _n, _floor = await _early_window_drift_parts(today)
    return text, suppressed


async def _early_window_drift_parts(today: date) -> tuple[str, dict | None, int, int]:
    """`_early_window_drift_review` plus the cohort size it read and the band floor it is judged against
    -> (text, suppressed record or None, n, floor). #700: the message drops this line once the cohort
    reaches the band floor, and the size must come from the SAME read - one query, two consumers."""
    from agents.market_intelligence.kill_scale_bands import (
        assemble_band_inputs, CALIBRATION_ENVELOPE as env, _SAMPLE_FLOOR,
    )
    from agents.market_intelligence.replay_regression import era_split_for
    from agents.market_intelligence.rule_eras import era_split_sentence
    inputs = await assemble_band_inputs("live")
    rs = inputs["realized_rs"]
    n = len(rs)
    if n < 5:
        return "", None, n, _SAMPLE_FLOOR
    split = era_split_for(inputs, today)
    if split is None:
        return (f"\U0001F4C9 *Early-window drift* (live, #454): numbers suppressed — the "
                f"cohort's rule-era split is unavailable, so a trailing mean over {n} closed "
                f"trades would pool rule changes (#662)",
                {"what": "early-window drift numbers",
                 "rule": "era split unavailable — trailing-window numbers are suppressed "
                         "rather than pooled across rule changes"}, n, _SAMPLE_FLOOR)
    mean_r = sum(rs) / n
    p5, floor_r = env["trailing20_p5_r"], env["trailing20_min_r"]
    if mean_r <= floor_r:
        pos = f"at/below calibration's worst trailing-20 window ({floor_r:+.2f}R)"
    elif mean_r <= p5:
        pos = f"below calibration's trailing-20 p5 ({p5:+.2f}R)"
    else:
        pos = f"within calibration's healthy trailing-20 range (p5 {p5:+.2f}R)"
    if n < _SAMPLE_FLOOR:
        caveat = (f"n={n} < {_SAMPLE_FLOOR} sample floor — kill/scale bands are SILENT here, "
                  f"informational only")
    else:
        caveat = (f"n={n} ≥ {_SAMPLE_FLOOR} — see the kill/scale band section above "
                  f"for the live verdict")
    return (
        f"\U0001F4C9 *Early-window drift* (live, #454 vs {env['source']}): "
        f"rolling mean {mean_r:+.2f}R over {n} closed trades — {pos}; "
        f"{era_split_sentence(split)}. _{caveat}_"
    ), None, n, _SAMPLE_FLOOR


async def _judge_divergence_section(window_start: date) -> str:
    """#301 P1 ensemble-divergence SHADOW — ONE line: how often the independent 2nd-model
    (JUDGE_DIVERGENCE_MODEL, currently Sonnet) check disagreed with the primary holistic
    judge's (JUDGE_MODEL, currently Opus) HIGH-tier verdict this window.

    ZERO AUTHORITY (THE LINE): purely informational, mirrors the crypto/mfe_capture/
    early-window-drift appendix posture — SURFACES the disagreement rate, never verdicts on
    it or proposes a threshold change. Consolidate-not-proliferate build-spec: this is the
    ONE weekly-review line for #301, not a new digest section.

    Omitted entirely when the window has no rows (n=0) — no misleading 0% line, same
    no-data convention as `_format_crypto_section` / `_format_mfe_capture_section`.

    #650 (2026-09-12): `n`/`n_disagree`/`n_stricter` stay HIGH-tier-scoped (`db.
    get_judge_divergence_stats` filters them to `primary_tier = 'HIGH'`) — this line's own
    text has always claimed to measure "the HIGH-tier judge verdict", and #650 widened the
    underlying check to ALSO fire on demotions, which is a different population entirely.
    `n_looser` is DELIBERATELY excluded from that scoping (see the db.py docstring) because
    it is the demotion population's own signal, not a partition of `n_disagree` — rendered
    below as its own additive clause, never combined with the stricter/looser split, so a
    demotion disagreement can never be mis-rendered as part of the HIGH-tier direction
    read (found by review before this shipped: `strict` is now MATHEMATICALLY GUARANTEED
    to equal `n_disagree` for the real HIGH-scoped population — a HIGH primary can only
    disagree by moving DOWN a tier — so the pre-#650 `loose == n_disagree` branch would
    otherwise coincidentally fire on an unrelated demotion count and mislabel it as "the
    HIGH disagreements were all looser")."""
    from agents.market_intelligence.db import get_judge_divergence_stats
    stats = await get_judge_divergence_stats(window_start)
    n = stats.get("n") or 0
    if n == 0:
        return ""
    n_disagree = stats.get("n_disagree") or 0
    pct = round(100 * n_disagree / n)
    # >25% flags for a grounding investigation per the PLAN #301 build-spec's gated-review
    # threshold — this line just flags it; the review itself is the operator's call.
    flag = " ⚠" if pct > 25 else ""
    secondary_model = stats.get("secondary_model") or "2nd model"
    # DIRECTION, not just rate (2026-08-02). A bare "50% disagreed ⚠" reads as "the judge is a
    # coin flip" — but the first 18 rows were 9 disagreements ALL HIGH->MODERATE and ZERO the
    # other way. One-directional disagreement is a systematic tier bias in the cheaper 2nd model;
    # a scattered one would be genuine instability. They call for opposite responses, so the rate
    # alone is not just incomplete, it is misleading.
    strict = stats.get("n_stricter") or 0
    loose = stats.get("n_looser") or 0
    if n_disagree and strict == n_disagree:
        direction = (f" — ALL {n_disagree} one-directional (2nd model stricter), "
                     f"i.e. systematic tier bias, not instability")
    elif n_disagree:
        # Defensive only, NEVER reachable with real data post-#650: `strict` is filtered to
        # the identical HIGH-scoped population as `n_disagree` (db.py), and for that
        # population NOT agree ALWAYS implies secondary_tier <> 'HIGH' (that's what
        # disagreement on a HIGH primary IS), so strict == n_disagree unconditionally.
        # Kept so a future inconsistency renders sanely rather than crashing — deliberately
        # drops `loose` from this line (#650): it is a DIFFERENT population, see below.
        direction = f" — {strict} stricter"
    else:
        direction = ""
    # #650: n_looser is a SEPARATE, additive signal — demotion disagreements where the 2nd
    # model would have kept the name alive (primary_tier <> 'HIGH', secondary_tier = 'HIGH').
    # Structurally always 0 before #650 (no non-HIGH primary_tier rows existed to read).
    # Never folded into `direction` above — that split's denominator is HIGH-tier
    # disagreements only, and this counts an entirely different set of alert-days.
    demoted_clause = (
        f" · +{loose} demoted name{'s' if loose != 1 else ''} the 2nd model would have "
        f"graded HIGH"
    ) if loose else ""
    return (
        f"\U0001F50D *Judge 2nd-opinion (#301, {secondary_model}):* "
        f"{n_disagree}/{n} disagreed ({pct}%) with the HIGH-tier judge verdict this week{flag}"
        f"{direction}{demoted_clause}"
    )


# ── #486: engine vs judge THEME agreement (2026-10-10) ───────────────────────────────────────
# TELEMETRY ONLY — nothing here feeds a grade, an entry, a stop or a size (THE LINE). It turns the
# 08-29 hand analysis (docs/analysis/486_judge_vs_theme_engine_2026-08-29.md) into a recurring
# readout so "where does the judge see a theme our engine missed" needs no manual query. The
# definitions are that doc's exact ones: engine = `mi_ep_alerts.in_active_theme`, judge =
# 'theme' in `fire_axes`, over the shadow rows whose 7d-bounded and unbounded theme reads agree.
_THEME_AGREEMENT_MIN_N = 10         # a weekly n below this ALSO shows the trailing window
_THEME_AGREEMENT_TRAIL_DAYS = 30
_THEME_QUEUE_CAP = 8                # an un-scannable wall is WHY lists get ignored

# Why the engine missed a name the judge called themed — the 08-29 doc §3's buckets. The ORDER is
# the queue's priority too: a genuine coverage gap leads, an instrument-timing artifact trails.
_THEME_MISS_REASONS = (
    ("no_theme_row", "no theme row at all"),
    ("excluded_fading", "theme known, excluded (stage Fading)"),
    ("excluded_nascent", "theme known, excluded (stage Nascent)"),
    ("artifact", "shadow shows an active theme, live flag says none"),
    ("other_stage", "theme known, other stage"),
)
_THEME_MISS_RANK = {k: i for i, (k, _) in enumerate(_THEME_MISS_REASONS)}
_THEME_MISS_WORDS = dict(_THEME_MISS_REASONS)


def _theme_miss_reason(r: dict) -> str:
    """Bucket one JUDGE-ONLY row (judge lit the theme axis, engine flag false) by what the
    shadow's 7d-bounded read — the SAME bounded question the live credit path asks — says.
    EXHAUSTIVE by construction (`other_stage` is the catch-all) so the buckets always sum to
    the judge-only count. `in_active_theme` credits only Accelerating/Mainstream, so a known
    theme in Fading/Nascent is a deliberate exclusion, not a coverage failure; an ACTIVE stage
    with the flag still false is the timing artifact the PLAN line documents (the snapshot the
    shadow read postdates the one the live scan saw)."""
    if not r.get("theme_name_7d"):
        return "no_theme_row"
    stage = r.get("theme_stage_7d")
    if stage == "Fading":
        return "excluded_fading"
    if stage == "Nascent":
        return "excluded_nascent"
    if stage in ("Accelerating", "Mainstream"):
        return "artifact"
    return "other_stage"


def _aggregate_theme_agreement(rows: list[dict], graded: list[dict] | None = None) -> dict:
    """Pure: the 2x2 (engine themed? x judge themed?), the judge-only mismatch cohorts by reason,
    and the judge-only QUEUE (the engine-improvement candidates, coverage gaps first, then
    newest). `rows` are `db.get_engine_vs_judge_theme_rows` rows (the CLEAN-read alerts - the only
    ones counted in `n`). `graded` is `db.get_judge_graded_alert_flags` for the same window: every
    judge-graded alert, so `graded_n - n` is how many the clean-read filter LEFT OUT and
    `excluded_judge` how many of those the judge themed (None = the caller did not supply it, and
    the footer then states no coverage count rather than a wrong one)."""
    both = engine_only = judge_only = neither = 0
    reasons: Counter = Counter()
    queue: list[dict] = []
    for r in rows:
        engine, judge = bool(r.get("engine_theme")), bool(r.get("judge_theme"))
        if engine and judge:
            both += 1
        elif engine:
            engine_only += 1
        elif judge:
            judge_only += 1
            why = _theme_miss_reason(r)
            reasons[why] += 1
            queue.append({"ticker": r.get("ticker"), "alert_date": r.get("alert_date"), "reason": why})
        else:
            neither += 1
    n = both + engine_only + judge_only + neither
    graded_n = excluded = excluded_judge = None
    if graded is not None:
        clean_keys = {(r.get("ticker"), r.get("alert_date")) for r in rows}
        left_out = [g for g in graded if (g.get("ticker"), g.get("alert_date")) not in clean_keys]
        graded_n, excluded = n + len(left_out), len(left_out)
        excluded_judge = sum(1 for g in left_out if g.get("judge_theme"))
    # newest first, then a stable sort on reason rank = coverage gaps lead, each tier newest-first
    queue.sort(key=lambda q: q["alert_date"], reverse=True)
    queue.sort(key=lambda q: _THEME_MISS_RANK[q["reason"]])
    return {
        "n": n, "both": both, "engine_only": engine_only, "judge_only": judge_only,
        "neither": neither,
        "agree_pct": round(100 * (both + neither) / n) if n else None,
        "reasons": dict(reasons), "queue": queue,
        "graded_n": graded_n, "excluded": excluded, "excluded_judge": excluded_judge,
    }


def _theme_agreement_line(label: str, agg: dict) -> list[str]:
    """The 2x2 for one window as two labelled lines (the fold is code-markup-free, so a spaced
    grid would lose its alignment): the headline agreement, then the four cells."""
    if not agg["n"]:
        return [f"{label} (n=0): no judge-graded alert had a clean theme read"]
    return [
        f"{label} (n={agg['n']}): engine and judge agree on {agg['both'] + agg['neither']} of "
        f"{agg['n']} ({agg['agree_pct']}%)",
        f"  both saw a theme {agg['both']} · judge only {agg['judge_only']} · "
        f"engine only {agg['engine_only']} · neither {agg['neither']}",
    ]


def _theme_basis(weekly: dict, trailing: dict | None) -> tuple[dict, str]:
    """The window the mismatch cohorts and the queue are read off, with its label: the wider trailing window
    when the week alone is too thin to stand (`trailing` is set), else the week."""
    if trailing is not None:
        return trailing, f"the last {_THEME_AGREEMENT_TRAIL_DAYS} days"
    return weekly, "this week"


def _theme_queue_row(q: dict) -> str:
    d = q["alert_date"]
    return f"• {q['ticker']} {d.strftime('%m-%d') if d else '?'} — {_THEME_MISS_WORDS[q['reason']]}"


def _format_theme_agreement(weekly: dict, trailing: dict | None, *, today: date) -> str:
    """Render the #486 section. `trailing` is None when the weekly n is big enough to stand alone;
    otherwise BOTH windows print with their n, and the mismatch cohorts + queue are read off the
    wider one (the week alone would be a handful of names). Pure."""
    basis, basis_label = _theme_basis(weekly, trailing)
    lines = ["\U0001F9E9 *Theme read, engine vs judge (#486)*"]
    lines += _theme_agreement_line("This week", weekly)
    if trailing is not None:
        lines += _theme_agreement_line(
            f"Last {_THEME_AGREEMENT_TRAIL_DAYS} days to {today.strftime('%b')} {today.day}", trailing)
    if basis["judge_only"]:
        parts = [f"{_THEME_MISS_WORDS[k]} {basis['reasons'][k]}"
                 for k, _ in _THEME_MISS_REASONS if basis["reasons"].get(k)]
        lines.append(f"Judge saw a theme the engine did not — {basis['judge_only']} in "
                     f"{basis_label}: " + " · ".join(parts))
        lines.append("Engine-improvement queue (judge only; coverage gaps first):")
        lines += [_theme_queue_row(q) for q in basis["queue"][:_THEME_QUEUE_CAP]]
        if len(basis["queue"]) > _THEME_QUEUE_CAP:
            lines.append(f"  +{len(basis['queue']) - _THEME_QUEUE_CAP} more")
    lines.append("_Telemetry only, never a grade input. Engine = the theme flag on the alert; "
                 "judge = it lit its 'theme' axis (the 'narrative' axis is not counted). "
                 + _theme_coverage_clause(basis, basis_label) + "_")
    return "\n".join(lines)


def _theme_window_line(label: str, agg: dict) -> str:
    """One window of the #486 readout as a single line (the full section spends two on it)."""
    first, *rest = _theme_agreement_line(label, agg)
    return " — ".join([first, *(line.strip() for line in rest)])


def _theme_agreement_message(weekly: dict, trailing: dict | None, *, today: date,
                             prior_queue_keys: list[str] | None = None) -> str:
    """#700: the #486 readout for the message - one line per window; the judge-only queue lists only the
    names NEW to the list since last week (`prior_queue_keys`, from the stored snapshot) and counts the
    carried ones; None = no snapshot to compare, so every name lists and no novelty is claimed. The
    footer is a one-line pointer to the definitions in the full text. The numbers are the full
    section's, unchanged."""
    basis, basis_label = _theme_basis(weekly, trailing)
    lines = ["\U0001F9E9 *Theme read, engine vs judge (#486)*", _theme_window_line("This week", weekly)]
    if trailing is not None:
        lines.append(_theme_window_line(
            f"Last {_THEME_AGREEMENT_TRAIL_DAYS} days to {today.strftime('%b')} {today.day}", trailing))
    k = basis["judge_only"]
    if k:
        seen = None if prior_queue_keys is None else set(prior_queue_keys)
        new = [q for q in basis["queue"] if seen is None or _ticker_date_key(q) not in seen]
        if seen is None:
            # nothing to compare against (the first run, or last week's snapshot is unreadable): every
            # name lists, and NO novelty claim is made - "new to this list" would be unfounded
            lines.append(f"Judge saw a theme the engine did not — {k} in {basis_label} "
                         f"(no earlier review to compare):")
        else:
            if len(new) == k:
                novelty = ("new to this list" if k == 1 else "both new to this list" if k == 2
                           else f"all {k} new to this list")
            else:
                novelty = f"{len(new)} new to this list" if new else "none new to this list"
            lines.append(f"Judge saw a theme the engine did not — {k} in {basis_label}, {novelty}"
                         + (":" if new else "."))
        lines += [_theme_queue_row(q) for q in new[:_THEME_QUEUE_CAP]]
        if len(new) > _THEME_QUEUE_CAP:
            lines.append(f"  +{len(new) - _THEME_QUEUE_CAP} more")
    graded, excluded = basis.get("graded_n"), basis.get("excluded")
    if graded is None:
        lines.append("_Definitions: full text._")
    elif not graded:
        lines.append("_No judge-graded alerts in the window; definitions: full text._")
    elif not excluded:
        lines.append(f"_Counts all {graded} judge-graded alerts; definitions: full text._")
    else:
        lines.append(f"_Counts {basis['n']} of {graded} judge-graded alerts; definitions and the "
                     f"{excluded} left out: full text._")
    return "\n".join(lines)


def _theme_coverage_clause(basis: dict, basis_label: str) -> str:
    """How much of the judge-graded population the 2x2 covers. The filter (only alerts whose
    7-day and unbounded theme reads agree) drops alerts the judge may have themed - state the
    count so the reader knows what the table cannot see. Pure."""
    graded, excluded = basis.get("graded_n"), basis.get("excluded")
    if graded is None:
        return "Counts only alerts where the engine's 7-day and unbounded theme reads agree."
    if not graded:
        return "No judge-graded alerts in the window."
    if not excluded:
        return f"Counts all {graded} judge-graded alerts in {basis_label}."
    return (f"Counts {basis['n']} of {graded} judge-graded alerts in {basis_label}; {excluded} left "
            f"out where the engine's 7-day and unbounded theme reads disagree or none was "
            f"captured, {basis['excluded_judge']} of them judge-themed.")


def _short_reason(e: BaseException, cap: int = 80) -> str:
    """One-line, markup-safe reason for an `unavailable:` line — the exception class and a
    clipped message, with the characters the legacy-Markdown layer reads as markup removed
    so a failure message cannot itself break the send."""
    msg = " ".join(str(e).split())
    for ch in "*`\\[]":
        msg = msg.replace(ch, "")
    return f"{type(e).__name__}: {msg[:cap]}".rstrip(": ")


async def _theme_agreement_section(window_start: date, today: date) -> tuple[str, str]:
    """#486 — returns (fold block, the "Also checked" phrase). FAIL-OPEN like every other section:
    a failed read prints a one-line `unavailable: <reason>` (never raises, never blanks the
    review) so a dead section stays distinguishable from a quiet one. The FULL block; the #700
    message uses `_theme_agreement_parts`.
    ⚠ NO PRODUCTION CALLER (#700): `_assemble_report` calls `_theme_agreement_parts`; this stays as the
    (block, phrase) surface its tests and the #486 probe exercise, and it delegates, so it cannot drift."""
    full, _msg, phrase, _keys = await _theme_agreement_parts(window_start, today)
    return full, phrase


async def _theme_agreement_parts(window_start: date, today: date,
                                 prior_queue_keys: list[str] | None = None
                                 ) -> tuple[str, str, str, list[str] | None]:
    """`_theme_agreement_section` plus the #700 pieces, from ONE read: (full block, message block,
    phrase, this week's judge-only queue keys `TICKER|date` - None when the section was unavailable,
    so no snapshot is written for it). A failed read gives the SAME `unavailable:` line as the full
    block and the message - a dead section must not turn into silence in the message."""
    try:
        trail_start = today - timedelta(days=_THEME_AGREEMENT_TRAIL_DAYS - 1)
        fetch_start = min(window_start, trail_start)
        rows = await get_engine_vs_judge_theme_rows(fetch_start, today)
        graded = await get_judge_graded_alert_flags(fetch_start, today)

        def since(lo: date) -> tuple[list[dict], list[dict]]:
            return ([r for r in rows if r["alert_date"] >= lo],
                    [g for g in graded if g["alert_date"] >= lo])
        weekly = _aggregate_theme_agreement(*since(window_start))
        trailing = (_aggregate_theme_agreement(*since(trail_start))
                    if weekly["n"] < _THEME_AGREEMENT_MIN_N else None)
        shown = trailing if trailing is not None else weekly
        span = f"{_THEME_AGREEMENT_TRAIL_DAYS}d" if trailing is not None else "7d"
        phrase = (f"themes: {span} n={shown['n']}, {shown['agree_pct']}% engine-judge agree"
                  if shown["n"] else f"themes: {span} n=0")
        full = _format_theme_agreement(weekly, trailing, today=today)
        msg = _compact("theme-agreement", full, lambda: _theme_agreement_message(
            weekly, trailing, today=today, prior_queue_keys=prior_queue_keys))
        return full, msg, phrase, sorted(_ticker_date_key(q) for q in shown["queue"])
    except Exception as e:  # noqa: BLE001 — advisory section; the review must still go out
        logger.warning("theme-agreement section failed: %s", e, exc_info=True)
        text = f"\U0001F9E9 *Theme read, engine vs judge (#486):* unavailable: {_short_reason(e)}"
        return text, text, "themes: unavailable", None


# ── #313 part 2: LLM spend by caller vs realised P&L (2026-10-10) ─────────────────────────────
# TELEMETRY ONLY. The roadmap container's DoD says per-role LLM spend is reported against P&L on a
# fixed cadence, and its WOULD-FAIL-IF is "nobody can answer 'what did the judge cost us last
# month' without a manual query". This is that answer, printed every Sunday: the trailing 30 ET
# days of metered spend by caller beside the realised P&L of the trades that CLOSED in the same
# 30 days. It changes no grade, entry, stop, size or budget.
_SPEND_PNL_DAYS = 30
_SPEND_CALLER_CAP = 6       # callers listed by name; the tail folds into "+N other callers"

# How a book is named for him. Keyed by what `mi_live_trades.account_mode` holds; an unknown
# mode still prints (under its own name) rather than being dropped - never blend, never hide.
_BOOK_LABELS = {"live": "live book (real money)", "paper": "paper lane"}


def _aggregate_spend_vs_pnl(callers: list[dict], pnl_rows: list[dict]) -> dict:
    """Pure: totals + the per-caller list from `cost_board.compute_caller_spend_window` rows, and
    per-book P&L from `db.get_closed_pnl_by_account_mode` rows. Books come out live first, then
    the rest alphabetically; zero-spend callers are dropped. 'judge' spend is a NAME match
    (every caller whose log_caller contains "judge": the live grader, the management judge, the
    2nd-opinion shadow and the offline judge evals) - a spend LABEL, not a claim about which of
    those drove a decision. `judge_callers` lists each such caller, largest first, so the block
    names what is inside the subtotal - the live grader is not always among the top callers, and
    an offline eval is otherwise indistinguishable from it."""
    spenders = [c for c in callers if (c.get("spend") or 0) > 0]
    total = sum(float(c["spend"]) for c in spenders)
    judge_callers = sorted(({"caller": c["caller"], "spend": float(c["spend"])}
                            for c in spenders if "judge" in (c.get("caller") or "")),
                           key=lambda c: (-c["spend"], c["caller"]))
    judge = sum(c["spend"] for c in judge_callers)
    books = sorted(
        ({"account_mode": r["account_mode"], "n": int(r["n"]), "wins": int(r["wins"]),
          "pnl": float(r["total_pnl"])} for r in pnl_rows),
        key=lambda b: (b["account_mode"] != "live", b["account_mode"] or ""))
    return {
        "callers": [{"caller": c["caller"], "spend": float(c["spend"]), "calls": int(c["calls"])}
                    for c in spenders],
        "total_spend": total, "total_calls": sum(int(c["calls"]) for c in spenders),
        "judge_spend": judge, "judge_callers": judge_callers, "books": books,
    }


def _spend_title(window_start: date, today: date) -> str:
    span = (f"{window_start.strftime('%b')} {window_start.day} – "
            f"{today.strftime('%b')} {today.day}")
    return f"\U0001F4B8 *LLM spend vs realised P&L (#313) — last {_SPEND_PNL_DAYS} days, {span}*"


def _book_rows(agg: dict) -> list[tuple[str, str]]:
    """`(book label, what it closed)` per book: the live book first and ALWAYS (a month with no live close
    says so), then the others in the order given. Shared by the full block and the message."""
    by_mode = {b["account_mode"]: b for b in agg["books"]}
    ordered = [by_mode.get("live") or {"account_mode": "live", "n": 0, "wins": 0, "pnl": 0.0}]
    ordered += [b for b in agg["books"] if b["account_mode"] != "live"]
    rows = []
    for b in ordered:
        label = _BOOK_LABELS.get(b["account_mode"], str(b["account_mode"]))
        if not b["n"]:
            rows.append((label, "no trade closed"))
        else:
            rows.append((label, f"${b['pnl']:+,.0f} over {b['n']} closed trade"
                                f"{'s' if b['n'] != 1 else ''} ({b['wins']} winner{'s' if b['wins'] != 1 else ''})"))
    return rows


def _format_spend_vs_pnl(agg: dict, *, window_start: date, today: date) -> str:
    """The #313 block. The live book ALWAYS prints (a month with no live close says so, rather
    than the line vanishing); another book prints only when it closed something. Pure."""
    lines = [_spend_title(window_start, today)]
    if not agg["callers"]:
        lines.append("LLM spend: $0.00 (no metered calls in the window)")
    else:
        lines.append(f"LLM spend: ${agg['total_spend']:,.2f} across {agg['total_calls']:,} calls")
        shown = agg["callers"][:_SPEND_CALLER_CAP]
        for c in shown:
            lines.append(f"• {c['caller']} ${c['spend']:,.2f} ({c['calls']:,} calls)")
        rest = agg["callers"][_SPEND_CALLER_CAP:]
        if rest:
            lines.append(f"• +{len(rest)} other callers ${sum(c['spend'] for c in rest):,.2f}")
        if agg["judge_spend"]:
            lines.append(f"Callers with 'judge' in the name: ${agg['judge_spend']:,.2f} "
                         f"({round(100 * agg['judge_spend'] / agg['total_spend'])}% of spend)")
            named = agg["judge_callers"][:_SPEND_CALLER_CAP]
            tail = len(agg["judge_callers"]) - len(named)
            lines.append("  " + " · ".join(f"{c['caller']} ${c['spend']:,.2f}" for c in named)
                         + (f" · +{tail} more" if tail else ""))
    lines.append("Realised P&L, trades closed in the same days:")
    lines += [f"• {label}: {detail}" for label, detail in _book_rows(agg)]
    lines.append("_Telemetry only. Spend is every metered caller (Claude + Perplexity, live and "
                 "shadow lanes); P&L is every closed trade, bug-attributed ones included._")
    return "\n".join(lines)


def _spend_vs_pnl_message(agg: dict, *, window_start: date, today: date) -> str:
    """#700: the #313 block for the message in four lines - the header; total spend with the top three
    callers inline; the judge-named callers' subtotal with its top three; one line per book. The
    full caller list, the '+N other callers' tail and the footer are in the full text."""
    lines = [_spend_title(window_start, today)]
    if not agg["callers"]:
        lines.append("LLM spend $0.00 (no metered calls in the window)")
    else:
        top = sorted(agg["callers"], key=lambda c: (-c["spend"], c["caller"]))[:3]
        lines.append(f"LLM spend ${agg['total_spend']:,.2f} across {agg['total_calls']:,} calls · top: "
                     + " · ".join(f"{c['caller']} ${c['spend']:,.2f}" for c in top))
        if agg["judge_spend"]:
            named = agg["judge_callers"][:3]
            lines.append(f"Judge-named callers ${agg['judge_spend']:,.2f} "
                         f"({round(100 * agg['judge_spend'] / agg['total_spend'])}% of spend): "
                         + " · ".join(f"{c['caller']} ${c['spend']:,.2f}" for c in named))
    lines += [f"{label[:1].upper() + label[1:]}: {detail}" for label, detail in _book_rows(agg)]
    return "\n".join(lines)


_BREAKOUT_VARIANT_DAYS = 120      # calendar days of recorded breakout days the weekly table reads


def _format_breakout_variants(result: dict) -> str:
    """The compact block: one line per variant - settled trades, R per trade, total R - over the recorded days."""
    from agents.market_intelligence.breakout_variant_scorer import format_table
    first, last = result.get("first_day"), result.get("last_day")
    title = (f"\U0001F9EA *Breakout rule variants, side by side (no money):* {result['n_days']} recorded "
             f"day{'s' if result['n_days'] != 1 else ''}"
             + (f", {first.strftime('%b')} {first.day} \u2013 {last.strftime('%b')} {last.day}" if first and last else ""))
    legend = " · ".join(f"{v['key'].split('_')[0]} = {v['label']}" for v in result["variants"])
    open_n = max((v["open"] for v in result["variants"]), default=0)
    return "\n".join([title, "```", *format_table(result, compact=True), "```",
                      f"_{legend}. n = closed trades, capR = total R after the position cap. Same days for every "
                      f"variant; open trades are not in R (up to {open_n} open)._"])


async def _breakout_variants_section(today: date) -> tuple[str, str]:
    """(fold block, the "also checked" phrase). FAIL-OPEN: a failed read prints `unavailable: <reason>` in the
    phrase and no block; no recorded day yet prints no block. Reads `mi_breakout_variant_path` only; the scoring
    is `breakout_variant_scorer.Book` (pure), one recorded day at a time, off the event loop."""
    try:
        from agents.market_intelligence.breakout_variant_scorer import score_recorded_days
        result = await score_recorded_days(today - timedelta(days=_BREAKOUT_VARIANT_DAYS), today, off_loop=True)
        if not result["n_days"]:
            return "", "breakout variants: no recorded day yet"
    except Exception as e:  # loud-ok: named in the "also checked" line; the review still goes out
        logger.exception("breakout-variants read failed")
        return "", f"breakout variants: unavailable: {_short_reason(e)}"
    return (_format_breakout_variants(result),
            f"breakout variants: {len(result['variants'])} rule sets on {result['n_days']} recorded days")


_HTF_VARIANT_DAYS = 240           # calendar days of recorded flags the weekly table reads (a managed trade runs 120 sessions)


def _format_htf_variants(result: dict) -> str:
    """The compact block: one line per variant - settled trades, R per trade, % per trade, total R."""
    from agents.market_intelligence.htf_variant_scorer import format_table
    first, last = result.get("first_night"), result.get("last_night")
    title = (f"\U0001F9EA *HTF buy-point variants, side by side (no money):* {result['n_flags']} recorded "
             f"flag{'s' if result['n_flags'] != 1 else ''}"
             + (f", {first.strftime('%b')} {first.day} \u2013 {last.strftime('%b')} {last.day}" if first and last else ""))
    legend = " \u00b7 ".join(f"{v['key'].split('_')[0]} = {v['label']}" for v in result["variants"])
    open_n = max((v["open"] for v in result["variants"]), default=0)
    part = result.get("truncated") or 0
    return "\n".join([title, "```", *format_table(result, compact=True), "```",
                      f"_{legend}. n = closed trades, %/tr = return on the position per trade. Same flags for "
                      f"every variant; open trades are not in R (up to {open_n} open)"
                      + (f"; {part} more first seen part-way, not scored" if part else "") + "._"])


async def _htf_variants_section(today: date) -> tuple[str, str]:
    """(fold block, the "also checked" phrase). FAIL-OPEN: a failed read prints `unavailable: <reason>` in the
    phrase and no block; no recorded flag yet prints no block. Reads `mi_htf_variant_path` only; the scoring is
    `htf_variant_scorer.Book` (pure), one night's flags at a time, off the event loop."""
    try:
        from agents.market_intelligence.htf_variant_scorer import score_recorded_flags
        result = await score_recorded_flags(today - timedelta(days=_HTF_VARIANT_DAYS), today, off_loop=True)
        if not result["n_flags"]:
            part = result.get("truncated") or 0
            return "", ("HTF buy-point variants: no recorded flag yet" if not part else
                        f"HTF buy-point variants: no whole flag yet ({part} first seen part-way, not scored)")
    except Exception as e:  # loud-ok: named in the "also checked" line; the review still goes out
        logger.exception("htf-variants read failed")
        return "", f"HTF buy-point variants: unavailable: {_short_reason(e)}"
    part = result.get("truncated") or 0
    return (_format_htf_variants(result),
            f"HTF buy-point variants: {len(result['variants'])} combinations on {result['n_flags']} recorded flags"
            + (f" ({part} more first seen part-way, not scored)" if part else ""))


async def _spend_vs_pnl_section(today: date) -> tuple[str, str]:
    """#313 part 2 - returns (fold block, the "Also checked" phrase). FAIL-OPEN: a failed read of
    EITHER side prints `unavailable: <reason>` for the block and the review still goes out. The FULL
    block; the #700 message uses `_spend_vs_pnl_parts`.
    ⚠ NO PRODUCTION CALLER (#700): `_assemble_report` calls `_spend_vs_pnl_parts`; this stays as the
    (block, phrase) surface its tests and the #313 probe exercise, and it delegates, so it cannot drift."""
    full, _msg, phrase = await _spend_vs_pnl_parts(today)
    return full, phrase


async def _spend_vs_pnl_parts(today: date) -> tuple[str, str, str]:
    """`_spend_vs_pnl_section` plus the #700 message form, from ONE read: (full block, message block,
    phrase). A failed read gives the same `unavailable:` line for both."""
    title = "\U0001F4B8 *LLM spend vs realised P&L (#313):*"
    try:
        from agents.market_intelligence.cost_board import compute_caller_spend_window
        window_start = today - timedelta(days=_SPEND_PNL_DAYS - 1)
        callers = await compute_caller_spend_window(today, _SPEND_PNL_DAYS)
        pnl_rows = await get_closed_pnl_by_account_mode(window_start, today)
        agg = _aggregate_spend_vs_pnl(callers, pnl_rows)
        live = next((b for b in agg["books"] if b["account_mode"] == "live"), None)
        pnl_phrase = (f"live P&L ${live['pnl']:+,.0f} on {live['n']}" if live and live["n"]
                      else "no live close")
        full = _format_spend_vs_pnl(agg, window_start=window_start, today=today)
        msg = _compact("spend-vs-pnl", full,
                       lambda: _spend_vs_pnl_message(agg, window_start=window_start, today=today))
        return full, msg, f"{_SPEND_PNL_DAYS}d LLM ${agg['total_spend']:,.0f} vs {pnl_phrase}"
    except Exception as e:  # noqa: BLE001 — advisory section; the review must still go out
        logger.warning("spend-vs-pnl section failed: %s", e, exc_info=True)
        text = f"{title} unavailable: {_short_reason(e)}"
        return text, text, "spend vs P&L: unavailable"


_SETUP_REVIEW_MIN_N = 10   # below this the row REPORTS but asks nothing — see the docstring

# ── Rule-era boundaries for the ASK logic only (#585, 2026-08-23) ────────────────────────────
# A cohort statistic spanning one of these dates blends trades that ran under DIFFERENT rules
# and answers a question the rule change already closed — exactly what happened 2026-08-23: the
# weekly review said "5 trades reached +2R and closed red — winners converting to losers" as
# though that were a live, open question, when 4 of the 5 predate PROFIT_TRIGGER_R (the
# mechanism that answers that very question) and the operator had to catch it himself.
#
# SAME era-scoping principle already applied to the exit-tune trigger in
# data_gated_reviews.yaml's `_EXIT_ERA_START` (commit 8fbce666, 2026-08-22). That fix lives in
# SQL inline in a YAML file and cannot import a Python constant, so the two boundary values are
# necessarily duplicated, not shared — bump BOTH in the SAME commit as any future exit-rule
# change, or one of the two reviews will again grade a mixture dominated by superseded rules.
# Full era taxonomy this mirrors (A: no executable partial · B: partial live, old 1R-equivalent
# stop · C: partial live, entry-2R stop): docs/analysis/exit_tune_cohort_review_2026-08-22.md.
# 2026-09-03 (#482): both pins now READ the shared dated switch table (rule_eras.py) rather
# than carrying their own copy of the date — the #482 recorder and scripts/ep_replay.py
# stamp eras from the same table, so a boundary can no longer move in one place and not the
# others. Values unchanged (08-01 / 08-16); the names below are kept for every reader.
from agents.market_intelligence.rule_eras import (  # noqa: E402
    EXIT_ERA_KEY,
    PARTIAL_LIVE_DATE as _PROFIT_TRIGGER_ERA_START,
    STOP_2R_DATE as _STOP_GEOMETRY_ERA_START,
    exit_era_label,
)
# _PROFIT_TRIGGER_ERA_START — constants.PROFIT_TRIGGER_R live (operator-signed, #508). Governs
#     "could a profit-take even fire" — the exit-reason-concentration ask.
# _STOP_GEOMETRY_ERA_START — entry-2R half-size stop live (operator-signed,
#     broker/order_manager.py ~line 480, THE LINE). "R" itself is measured off the ACTUAL placed
#     stop (sell_discipline.trade_risk_per_share = entry - hard_stop), so any ask reading
#     peak_r / realized_r / stop_per_adr must gate on THIS boundary, not the profit-trigger one —
#     a "+2R" move is a different price distance before vs. after this date (stop width roughly
#     doubled), so mixing peak_r across it isn't just a cohort mix, it's a unit mismatch.
_SETUP_REVIEW_ERA_MIN_N = 2   # floor for "is there enough era-scoped data to even ask" — the
                                # same occurrence floor the blended ran_then_lost ask always used.


def _era_split_stats(trades: list[dict], signal_type: str, account_mode: str, era_start: date) -> dict:
    """Pure aggregation: trades for one (signal_type, account_mode) row with alert_date >=
    era_start. Used to check whether a blended ask still holds once scoped to the rule actually
    being asked about."""
    grp = [
        t for t in trades
        if t.get("signal_type") == signal_type and t.get("account_mode") == account_mode
        and t.get("alert_date") is not None and t["alert_date"] >= era_start
    ]
    n = len(grp)
    n_stop_hit = sum(1 for t in grp if t.get("exit_reason") == "stop_hit")
    reached_2r = [t for t in grp if t.get("peak_r") is not None and t["peak_r"] >= 2]
    ran_then_lost = sum(1 for t in reached_2r if t.get("realized_r") is not None and t["realized_r"] < 0)
    adr_vals = [t["stop_per_adr"] for t in grp if t.get("stop_per_adr") is not None]
    med_stop_per_adr = statistics.median(adr_vals) if adr_vals else None
    return {
        "n": n, "n_stop_hit": n_stop_hit,
        "reached_2r": len(reached_2r), "ran_then_lost": ran_then_lost,
        "med_stop_per_adr": med_stop_per_adr,
    }


async def _setup_performance_section(lookback_days: int = 90) -> str:
    """The setup review as ONE block: the geometry table followed by its questions. Kept as
    the single-string surface; `_assemble_report` uses `_setup_performance_review` so the
    questions can go to the head and the table to the fold (#662).
    ⚠ NO PRODUCTION CALLER since #662 (2026-09-20): `_assemble_report` uses the tuple-returning sibling so the head and the fold can be split. This stays as the single-string surface its tests exercise — it DELEGATES, so it cannot drift from the sibling — but do not read it as a live render path.
    """
    table, asks = await _setup_performance_review(lookback_days)
    if not table:
        return ""
    if asks:
        table += "\n*Questions for you:*\n" + "\n".join(f"• {a}" for a in asks)
    return table


async def _setup_performance_review(lookback_days: int = 90) -> tuple[str, list[str]]:
    """STANDING per-setup entry/stop geometry review (operator 2026-08-02).

    *"every setup, entry/stop, win/losses, etc will need periodic review regardless if we're
    winning or losing... we're not trying to overfit, but we need to regularly monitor, ask
    questions, test assumptions."*

    ⚠ **The anti-overfit guard is the N-GATE, not the cadence.** Running weekly is fine; asking a
    QUESTION every week on n=3 is how you tune on noise. Below `_SETUP_REVIEW_MIN_N` a setup is
    reported with its numbers and explicitly marked "monitoring only — no question asked".

    ⚠ **SURFACES, never prescribes** (THE LINE + CHANGE_PROCESS r3): it can say "every exit was a
    stop" or "4 ran past +2R then closed red". It must never say which stop to use.

    The three cuts, each chosen because it caught something a win-rate number hid on 2026-08-02:
      · exit-reason concentration  — 12 of 12 stop_hit meant nothing EVER reached a profit-take
      · peak_r vs realized_r       — winners becoming losers, fatal to a low-win-rate strategy
      · stop / ADR                 — geometry vs the instrument's own volatility (measured 0.46)

    ⚠ **Every ASK is era-scoped (#585, 2026-08-23).** The reported numbers (exits/peak-real/
    stop-ADR bits) stay the full `lookback_days` window — but a QUESTION built from a cohort that
    spans a rule change answers something the rule already settled, which is exactly what
    happened 2026-08-23: "5 trades reached +2R and closed red" as a live question, when 4 of the
    5 predated the mechanism that answers it. Each ask below is re-checked against only the
    trades entered under the CURRENT rule (`_PROFIT_TRIGGER_ERA_START` / `_STOP_GEOMETRY_ERA_START`);
    when the era-scoped sample is too thin to say anything, the row reports that instead of
    asking — never the blended finding alone.
    """
    try:
        rows = await get_setup_performance_review(lookback_days)
    except Exception:
        logger.exception("system_review: setup-performance section failed")
        return "", []
    if not rows:
        return "", []

    # Era-scoped trades for the ASK logic (#585, 2026-08-23) — see the two boundary constants
    # above. FAILS CLOSED: if this fetch breaks, era-sensitive asks are suppressed rather than
    # falling back to the blended (potentially rule-mixing) condition — the whole point of this
    # fix is to never again surface a question a rule change already closed.
    try:
        era_trades = await get_setup_era_trades(lookback_days)
    except Exception:
        logger.exception("system_review: era-scoped setup-trade fetch failed — "
                          "era-sensitive asks suppressed this run")
        era_trades = None

    L = [f"\U0001F9EA *Setup review — entry/stop geometry ({lookback_days}d)*",
         "_Runs win or lose. Surfaces questions, never verdicts._", "```"]
    asks: list[str] = []
    for r in rows:
        n = r["n"] or 0
        label = f"{r['signal_type']}/{r['account_mode']}"
        wins = r["wins"] or 0
        # ⚠ RETIRED cohorts must be MARKED (2026-08-02). Historical rows of a deleted strategy
        # otherwise sit unlabelled beside live ones and read as still running — the operator saw
        # 9m_day2 here hours after we deleted it and reasonably asked "why is it back?". The rows
        # were old paper trades; the section simply was not saying so.
        phase = (r.get("phase") or "").lower()
        retired = phase == "deprecated"
        tag = "  [RETIRED — history only]" if retired else ""
        line = f"{label:<20} n={n:<3} W={wins}/{n}  ${r['total_pnl']}{tag}"
        L.append(line)
        bits = []
        if r["top_exit"]:
            bits.append(f"exits: {r['n_stop_hit']}/{n} {r['top_exit']}")
        if r["med_peak_r"] is not None:
            bits.append(f"peak {float(r['med_peak_r']):+.2f}R -> real {float(r['med_realized_r']):+.2f}R")
        if r["med_stop_per_adr"] is not None:
            bits.append(f"stop/ADR {float(r['med_stop_per_adr']):.2f}")
        if bits:
            L.append("   " + " · ".join(bits))
        # #665: era breakdown for the numbers just printed above, so a lookback_days window
        # that pools two rule-eras SAYS SO instead of reading as one steady number (the exact
        # defect #662 found: "31 of 33 closed trades predate the 2026-09-06 exit rule" printed
        # as one blended figure). exit_era_label is table-driven (rule_eras.py) — a future
        # switch (era E...) appears here automatically, no code change in this file. era_trades
        # is the SAME per-trade fetch the ASK logic below uses (None only on a failed fetch,
        # same fail-closed guard) — reused rather than re-queried.
        if era_trades is not None:
            era_counts: dict[str, int] = {}
            for t in era_trades:
                if (t.get("signal_type") != r["signal_type"]
                        or t.get("account_mode") != r["account_mode"]
                        or t.get("alert_date") is None):
                    continue
                era = exit_era_label(t["alert_date"], t.get("signal_type"))
                era_counts[era] = era_counts.get(era, 0) + 1
            if era_counts:
                L.append("   eras: " + " · ".join(
                    f"{era} n={cnt}" for era, cnt in sorted(era_counts.items())))
        if r["blind_peaks"]:
            L.append(f"   ⚠ {r['blind_peaks']} peak(s) unreadable (fast exit, recorder blind <10m)")
        # QUESTIONS — only when the sample can carry one.
        if retired:
            L.append("   (retired strategy — shown for history, no question asked)")
            continue
        if n < _SETUP_REVIEW_MIN_N:
            L.append(f"   (n<{_SETUP_REVIEW_MIN_N} — monitoring only, no question asked)")
            continue

        # Era-scoped counterparts of this row, for the ASK gates below only — the reported
        # numbers above (exits/peak-real/stop-ADR bits) stay the full blended window; only a
        # QUESTION must be scoped or explained (#585, 2026-08-23).
        #
        # #585 fails CLOSED: if the era fetch broke this run, `era_trades` is None and no
        # era-sensitive ask below has anything to check against. ONE guard here — the three
        # ask blocks used to each re-check `pt is None` / `sg is None` separately, a condition
        # this single check already settles for the rest of the row, and each left its own
        # empty `pass` stub. Do NOT fill those stubs with a blended-cohort fallback if
        # tempted to — that is the exact rule-mixing bug #585 fixed (commit f04173f0): a
        # question built from a cohort spanning a rule change answers something the rule
        # already settled, and saying nothing is the correct, honest output when the era
        # split can't be trusted.
        if era_trades is None:
            continue
        pt = _era_split_stats(era_trades, r["signal_type"], r["account_mode"], _PROFIT_TRIGGER_ERA_START)
        sg = _era_split_stats(era_trades, r["signal_type"], r["account_mode"], _STOP_GEOMETRY_ERA_START)

        # ── ask 1: exit-reason concentration — gated on the PROFIT-TRIGGER era (2026-08-01).
        # Before that date nothing but stop_hit / manual COULD exit a trade, so a blended
        # concentration finding is partly just "the alternative didn't exist yet".
        if r["n_stop_hit"] == n:
            if pt["n"] < _SETUP_REVIEW_ERA_MIN_N:
                L.append(f"   ({pt['n']} trade(s) under the current rules since "
                         f"{_PROFIT_TRIGGER_ERA_START} — not enough to ask about exit concentration)")
            elif pt["n_stop_hit"] == pt["n"]:
                # predate count from era_trades directly (not n - pt["n"]) — n comes from a
                # SEPARATE query (get_setup_performance_review, joined to mi_strategies) and
                # subtracting across two queries would misreport if that join ever fans out.
                predate = sum(
                    1 for t in (era_trades or [])
                    if t.get("signal_type") == r["signal_type"] and t.get("account_mode") == r["account_mode"]
                    and t.get("alert_date") is not None and t["alert_date"] < _PROFIT_TRIGGER_ERA_START
                )
                note = (f" ({predate} predate the {_PROFIT_TRIGGER_ERA_START} profit-trigger rule, "
                        f"excluded)" if predate else "")
                asks.append(f"{label}: every one of {pt['n']} exits under the current rules{note} "
                            f"was the stop — nothing reached a profit-take or trail. Is that the "
                            f"design working, or the exit path never engaging?")
            # else: under the current rules other exits DO happen — nothing to ask.

        # ── ask 2: winners converting to losers — gated on the STOP-GEOMETRY era (2026-08-16),
        # not the profit-trigger one. "R" is measured off the ACTUAL placed stop, which widened
        # on that date, so "reached ≥+2R" is a different price move before vs. after it — a
        # blended count here isn't just mixed trades, it's mixed units (see boundary comment).
        if (r["ran_then_lost"] or 0) >= 2:
            if sg["reached_2r"] < _SETUP_REVIEW_ERA_MIN_N:
                L.append(f"   ({sg['reached_2r']} trade(s) reached ≥+2R under the current stop "
                         f"rules since {_STOP_GEOMETRY_ERA_START} — not enough to ask; the "
                         f"{r['ran_then_lost']} such trades across the full {lookback_days}d "
                         f"window were measured under the pre-{_STOP_GEOMETRY_ERA_START} stop, "
                         f"so they are not the same measurement)")
            elif sg["ran_then_lost"] >= 2:
                asks.append(f"{label}: {sg['ran_then_lost']} of {sg['reached_2r']} trades that "
                            f"reached ≥+2R under the current stop rules (since "
                            f"{_STOP_GEOMETRY_ERA_START}) still closed red — winners converting "
                            f"to losers.")
            # else: under the current stop, the reached-2R trades mostly held — nothing to ask.

        # ── ask 3: stop tighter than the instrument's own range — gated on the STOP-GEOMETRY
        # era (2026-08-16), the date the placed stop distance itself changed.
        if r["med_stop_per_adr"] is not None and float(r["med_stop_per_adr"]) < 0.6:
            if sg["n"] < _SETUP_REVIEW_ERA_MIN_N or sg["med_stop_per_adr"] is None:
                L.append(f"   ({sg['n']} trade(s) under the current stop since "
                         f"{_STOP_GEOMETRY_ERA_START} — not enough to ask about stop geometry)")
            elif sg["med_stop_per_adr"] < 0.6:
                asks.append(f"{label}: median stop under the current rules (since "
                            f"{_STOP_GEOMETRY_ERA_START}) is {sg['med_stop_per_adr']:.2f}× the "
                            f"instrument's own ADR — inside normal daily range.")
            # else: under the current (wider) stop, this is no longer true — nothing to ask.
    L.append("```")
    L.append(f"_{EXIT_ERA_KEY}_")   # #662 — the A/B/C/D letters above, readable in place
    return "\n".join(L), asks


def _capture_read(pairs: list) -> str:
    """One era's winner capture from its (kept $, peak $) pairs — the #662 clause's read."""
    peak = sum(m for _, m in pairs)
    return f"capture {round(sum(k for k, _ in pairs) / peak * 100)}%" if peak > 0 else "capture n/a"


def _format_mfe_capture_section(data: dict) -> str:
    """W3 winner-harvest KPI (#306) — deterministic; SURFACES the cumulative
    MFE-capture number against the v2.0 tier-one bar, never prescribes.
    Omitted entirely until the cohort exists (no misleading 0-line)."""
    if not data or not data.get("n"):
        return ""
    pct = data.get("capture_pct")
    if pct is None:
        return ""
    lines = [
        f"🎯 *MFE capture (W3 KPI):* {pct}% cumulative — "
        f"${data.get('kept_dollars', 0):+,.0f} kept of "
        f"${data.get('mfe_dollars', 0):,.0f} peak "
        f"(n={data['n']} partial-taken closed · bar >{data.get('bar_pct', 50)}%)",
    ]
    from agents.market_intelligence.replay_regression import era_split_line
    lines.append(era_split_line(data.get("era_split"), read=_capture_read))
    for w in data.get("window_closes") or []:
        lines.append(
            f"• `{w['ticker']}` closed this week: {w['capture_pct']}% "
            f"(${w['kept']:+,} of ${w['mfe']:,})"
        )
    return "\n".join(lines)


def _format_crypto_section(crypto: dict) -> str:
    """Render the deterministic crypto-readiness appendix for the weekly digest.

    Returns empty string if the module isn't installed (skips the section
    entirely rather than emitting a misleading "0 days" line).
    """
    if not crypto:
        return ""

    # Telegram parse_mode="Markdown" (legacy) does NOT support `**bold**` — use
    # single asterisks. Unbalanced ** would also break the whole appendix.
    mode = "shadow mode" if crypto.get("shadow_mode") else "LIVE"
    universe = crypto.get("universe_size") or 0
    wl_total = crypto.get("watchlist_total") or 0
    wl_unresolved = crypto.get("watchlist_unresolved") or 0
    wl_marker = "all resolved ✓" if wl_unresolved == 0 else f"{wl_unresolved} unresolved ⚠"
    cats = crypto.get("categories_pairs") or 0
    cats_marker = "" if cats > 0 else " ⚠"
    rs_days = crypto.get("rs_history_days") or 0
    macro_days = crypto.get("macro_history_days") or 0
    attempts = crypto.get("ingest_attempts_7d") or 0
    errors = crypto.get("ingest_errors_7d") or 0
    pre_arm = crypto.get("pre_arm_7d") or 0

    lines = [
        f"🪙 *Crypto RS — {mode}*",
        f"History: {rs_days}d RS · {macro_days}d macro",
        f"Universe: {universe} coins · {wl_total} watchlist ({wl_marker})",
        f"Categories: {cats} pairs{cats_marker}",
        f"Last 7d: {attempts}/7 ingests · {errors} errors",
    ]
    if pre_arm > 0:
        lines.append(f"Pre-arm: stables flowing in but alts not rotating ({pre_arm} of last 7 days)")
    if crypto.get("last_trigger_at"):
        lines.append(f"Last trigger fire: {crypto['last_trigger_at'][:10]}")
    lines.append(f"Verdict: {crypto.get('verdict') or '(unknown)'}")
    return "\n".join(lines)


_LEADING_SYMBOLS_RE = re.compile(r"^[^\w]+")


def _crypto_words(verdict: str | None, *, last_week: bool = False) -> str:
    """The crypto verdict without its emoji, and without the words the header already says ('live;')
    - or, for last week's reading, 'not ready:' (so 'last week: 1 crypto_ingest_error ...')."""
    v = _LEADING_SYMBOLS_RE.sub("", verdict or "").strip()
    v = re.sub(r"^live;\s*", "", v)
    if last_week:
        v = re.sub(r"^not ready:\s*", "", v)
    return v or "(unknown)"


def _crypto_message(crypto: dict, prior_verdict: str | None) -> str:
    """#700: the crypto readiness block for the message, in one or two lines: the verdict in words with
    last week's reading beside it (`prior_verdict`; None = no prior), the ingest health, the universe and
    watchlist, and the pre-arm / last-trigger clauses when they exist. Printed only the week the verdict
    moved (the caller decides); the History / Categories lines are in the full text."""
    mode = "shadow mode" if crypto.get("shadow_mode") else "LIVE"
    wl_unresolved = crypto.get("watchlist_unresolved") or 0
    wl_marker = "all resolved" if wl_unresolved == 0 else f"{wl_unresolved} unresolved ⚠"
    parts = [f"{crypto.get('ingest_attempts_7d') or 0}/7 ingests, {crypto.get('ingest_errors_7d') or 0} errors",
             f"{crypto.get('universe_size') or 0} coins, {crypto.get('watchlist_total') or 0} watchlist {wl_marker}"]
    if not (crypto.get("categories_pairs") or 0):
        parts.append("no category pairs ⚠")
    if (crypto.get("pre_arm_7d") or 0) > 0:
        parts.append(f"stables in but alts not rotating {crypto['pre_arm_7d']} of the last 7 days")
    if crypto.get("last_trigger_at"):
        parts.append(f"last trigger fired {str(crypto['last_trigger_at'])[:10]}")
    last = f" (last week: {_crypto_words(prior_verdict, last_week=True)})" if prior_verdict else ""
    return f"🪙 *Crypto RS — {mode}*: {_crypto_words(crypto.get('verdict'))}{last} · " + " · ".join(parts)


def _finalize_bucket(b: dict) -> dict:
    total = b["total"]
    out = {"total": total, "green": b["green"]}
    if total:
        out["win_rate"] = round(b["green"] / total, 3)
    if b.get("fwd_1w_n"):
        out["avg_fwd_1w_pct"] = round(b["fwd_1w_sum"] / b["fwd_1w_n"], 2)
    return out


# ── LLM synthesis ─────────────────────────────────────────────────────────────


async def _synthesize(metrics: dict, prior: dict | None) -> str:
    client = make_async_anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
    prior_block = ""
    if prior:
        # #700: `metrics["report"]` is last week's RENDERED text (full_md / fold_md / head_md, ~15 KB) -
        # it is not a metric, and this prompt has truncated three times. Everything else rides as before.
        prior_metrics = prior.get("metrics")
        if isinstance(prior_metrics, dict):
            prior_metrics = {k: v for k, v in prior_metrics.items() if k != "report"}
        prior_block = (
            f"\n\nPREVIOUS REVIEW ({prior['review_date']}, window={prior['window_days']}d):\n"
            f"Anomalies flagged last week: {prior.get('suggestions')}\n"
            f"Metrics last week: {prior_metrics}\n"
        )
    user_prompt = (
        f"THIS WEEK'S METRICS (window={metrics['window']['days']}d, "
        f"{metrics['window']['start']} → {metrics['window']['end']}):\n"
        f"{json.dumps(metrics, default=str, indent=2)}"
        f"{prior_block}"
    )
    # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
    from agents.market_intelligence.spend_tracker import log_anthropic_call_safe

    # thinking (#575): left on the model default for the first attempt — this is a
    # genuinely freeform weekly digest (the operator's actual weekly read), not a
    # fixed schema, so thinking may be earning its keep and there is no measurement
    # either way. But this caller has truncated THREE times (1200->2800->8000, each
    # raise re-pegged within days) with zero truncation handling at the call site,
    # and the 2026-08-19 theme_validation row proved thinking can consume the WHOLE
    # (shared) ceiling and return zero text. So: make it recoverable instead of
    # disabling outright — one retry with thinking explicitly OFF if the first
    # attempt gets cut.
    resp = None
    for attempt in range(2):
        thinking_kwarg = {"thinking": llm_thinking.DISABLED} if attempt == 1 else {}
        resp = await client.messages.create(
            model=_MODEL,
            max_tokens=_MAX_TOKENS,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
            **thinking_kwarg,
        )
        await log_anthropic_call_safe(model=_MODEL, caller="system_review_weekly", response=resp)
        if not is_truncated(resp):
            break
        if attempt == 0:
            logger.warning(
                "system_review_weekly: response TRUNCATED at max_tokens on the first "
                "attempt — retrying once with thinking disabled")
        else:
            logger.warning(
                "system_review_weekly: retry with thinking disabled ALSO truncated — "
                "returning whatever text came back, not blocking the digest")
    return "".join(block.text for block in resp.content if hasattr(block, "text")).strip()


def _extract_anomalies(summary: str) -> list[str]:
    """Parse the '⚠️ Anomalies to verify' block — its • bullets — so next week's run can
    feed them into the 🔁 persistence check (did they clear?). Replaces the removed
    '💡 Proposed changes' parser (2026-05-31: the review surfaces facts, never prescribes).
    The block ends at the first blank line or ⚠️/🔁/✅ header AFTER a bullet; `split_narrative_blocks` (what
    `_anomaly_block` counts) runs to the next emoji header. On a malformed reply the two can disagree - left
    as is, because unifying them would change what is stored for next week's check."""
    out: list[str] = []
    in_block = False
    for line in summary.splitlines():
        stripped = line.strip()
        if "Anomalies to verify" in stripped:
            in_block = True
            continue
        if in_block:
            if stripped.startswith(("🔁", "⚠️", "✅")) or not stripped:
                if out:  # end of block
                    break
                continue
            cleaned = _bullet_text(stripped)
            if cleaned:
                out.append(cleaned)
    return out
