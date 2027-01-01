"""Audit event name constants (#117, 2026-05-28).

Goal: eliminate stringly-typed event names at call sites. Typos in event
names cause silent failures — the row gets written with the wrong type
and the predicate SQL / drill-down query / weekly review aggregator
never matches it.

**Scope of this initial pass**: the constants module DEFINES names for
all events with 2+ call sites + new events from the 2026-05-28 session.
Call-site MIGRATION is partial — only the events introduced today and
a few referenced in today's PRs (CATALYST_EARNINGS_REVENUE_WEAK_DOWNGRADE,
STUCK_PENDING_NEW_DETECTED, PARTIAL_NOW_OPERATOR_CONFIRMED,
SYNC_NOW_OPERATOR_CONFIRMED) have been migrated. Pre-existing 2+-caller
events like NAKED_POSITION_DETECTED, PARTIAL_EXIT_ABORTED, STOP_UPDATE_FAILED,
MNA_FILTER_FIRED still have string-literal call sites — those get
adopted opportunistically when touching the relevant files.

**Future migrations**: when touching a file that emits an audit event
already in this module, switch the call site to the constant. When
adding a NEW event that will have 2+ callers, add the constant here
first. The unit test `tests/test_audit_event_constants.py` pins
uniqueness + naming pattern but deliberately does NOT enforce that
every call site uses the constant — that would block opportunistic
adoption.

**Naming convention**: SCREAMING_SNAKE_CASE Python identifier, value
is lowercase-snake-case matching the existing audit_log convention.

Author note: this is intentionally NOT an Enum class. Audit event names
are written into a `text` column in mi_audit_log and queried via SQL
predicates. Bare string constants are simpler to use in SQL string
concatenation and don't require .value accessor noise at call sites.
"""

# ── Catalyst / EP detection ─────────────────────────────────────────────────
CATALYST_EARNINGS_REVENUE_WEAK_DOWNGRADE = "catalyst_earnings_revenue_weak_downgrade"
CATALYST_PROSE_MISMATCH_DOWNGRADE = "catalyst_prose_mismatch_downgrade"
CATALYST_PPLX_HEDGE_DOWNGRADE = "catalyst_pplx_hedge_downgrade"
# Two rows for a failed extraction: it raised, or the extractor returned its failure and the grade was
# kept (the 2026-08-06 outage shape, the common one).
EXTRACTION_ERROR = "extraction_error"
CATALYST_EXTRACTION_FAILED_GRADE_KEPT = "catalyst_extraction_failed_grade_kept"

# #448 (2026-09-05, operator-directed). The downgrade event above records the rubric's
# axes for every name it KILLS, and nothing records them for a name it PASSES — so every
# axis-vs-outcome measurement was restricted to composite < 22, the bottom of the range.
# This is the other half: the same rubric block, written when the gate LETS A NAME
# THROUGH, so "does axis N point the way we assume" can be asked across the full range.
# ⚠ Telemetry only — no grade, score, threshold or trade-state depends on this row.
CATALYST_RUBRIC_PASSED = "catalyst_rubric_passed"
CATALYST_DOWNGRADE_CARVEOUT_APPLIED = "catalyst_downgrade_carveout_applied"  # #143/2026-05-28
ANTHROPIC_RATE_LIMITED = "anthropic_rate_limited"
VALIDATION_RATE_LIMITED = "validation_rate_limited"

# ── LLM credit / quota exhaustion (#273) ────────────────────────────────────
# Distinct from the *_rate_limited events above: a rate-limit self-heals on
# retry; credit exhaustion is TERMINAL until the operator refills. One row per
# provider per ~6h is the dedup token for the Telegram alert (see llm_health.py).
ANTHROPIC_CREDITS_EXHAUSTED = "anthropic_credits_exhausted"
PERPLEXITY_CREDITS_EXHAUSTED = "perplexity_credits_exhausted"

# ── Anthropic credit LEDGER / proactive low-balance warning (credit_ledger.py, 2026-11-10) ──
# /credits <usd> records the Console balance; the 08:00/18:00 ET check subtracts logged spend.
ANTHROPIC_BALANCE_RECORDED = "anthropic_balance_recorded"   # detail {"usd", "as_of"}
ANTHROPIC_CREDIT_CHECK = "anthropic_credit_check"           # one telemetry row per run, no Telegram
ANTHROPIC_CREDITS_LOW_WARNED = "anthropic_credits_low_warned"  # dedup token: one warning per ET day

# ── M&A filter ──────────────────────────────────────────────────────────────
MNA_FILTER_FIRED = "mna_filter_fired"
# #692 (2026-10-02) — the filter answers ONE question (is THIS ticker the target of a signed deal
# that fixes its price) instead of matching words. These four rows are its evidence trail; the
# #284 `mna_acquirer_title_skipped` and #516 `mna_keyword_vetoed_by_classifier` streams are
# subsumed by MNA_FILTER_RELEASED (the general "old rule would have blocked, the answer said no").
MNA_FILTER_RELEASED = "mna_filter_released"            # old rule would block (or the grader answered a non-pinning deal), new rule passed — carries the answer
MNA_HEADLINE_UNANSWERED = "mna_headline_unanswered"    # headline question got no answer (error / budget / EP ORB window / article cap) — passed (ruling 4) unless the toggle is ON
MNA_GRADE_WITHOUT_PIN = "mna_grade_without_pin"        # grader said 'mna' but its own ANSWERED deal fields do not pin (blank fields block instead — ruling 5)
MNA_GRADE_RESTORED_SIGNED_TARGET = "mna_grade_restored_signed_target"  # 2026-12-03 (with grader prompt v5): the grader wrote a non-mna grade for a signed TARGET whose own deal fields fix the price (cash / mixed / unknown) — ep_detector._restore_mna_for_pinned_target set it back to 'mna' (detail: from grade, deal fields, prompt version)
EP_THEME_SUB_FLOOR_FILTER_ERROR = "ep_theme_sub_floor_filter_error"  # 2026-12-03 (weekly seeds F2(b)): ep_detector._load_ep_theme_board could not read members' last closes — the EP scan used the UNFILTERED theme board that tick (sub-$5 members may sit in the listed set / baskets); detail: the exception
MNA_RELEASE_MERIT_GRADE = "mna_release_merit_grade"    # #692b 2026-10-03: the 09:35 read released a news-blocked name and the EP scan re-scored it with the grader's quality_if_no_deal instead of 'mna' (detail: from/to grade, the reading)
MNA_RELEASE_WITHOUT_MERIT_GRADE = "mna_release_without_merit_grade"  # #692b: released on price but the grader gave no usable quality_if_no_deal — the name keeps 'mna' (fail safe: 0 catalyst points, cannot reach HIGH)
MNA_DEAL_ANSWERS_CONFLICT = "mna_deal_answers_conflict"  # grader said no pin, a headline pinned — detail.blocked: True (grader found no deal) / False (ruling 7: grader's deal answer governs)
MNA_HEADLINE_CAP_HIT = "mna_headline_cap_hit"          # the day's headline-question budget spent for a pool (ep / shared) — once per pool per ET day, no Telegram
MNA_PIN_CONFIRMED = "mna_pin_confirmed"                # 2026-10-03: the 09:35 open-window read CONFIRMED a pre-market news block (range <= the ceiling) — the positive trace of a working reader (the fired row is deduped); a `pin_free` release is the other outcome
MNA_PIN_UNREADABLE = "mna_pin_unreadable"              # 2026-10-03 review: after the 09:30 window opened, the open-window price could not be read (fetch failed / halt / too few bars) — the news block stands; the named trace of a dead reader, beside mna_pin_confirmed and the pin_free release

# ── Anticipation coil-finder M&A / buyout-pin guards (#387/#410, 2026-06-30 NUVL FP) ────────
ANTICIPATION_MNA_EXCLUDED = "anticipation_mna_excluded"  # #387 — ma_filter.is_likely_ma hit; NO LONGER WRITTEN since #394 (2026-10-03): a coil-board screen writes MNA_FILTER_FIRED `{ticker} via <source> (anticipation)` like every other detector — kept for querying the rows written 2026-06-30..2026-10-03
ANTICIPATION_MNA_PIN_HELD = "anticipation_mna_pin_held"  # #394 (2026-10-03): a coil a past M&A screen took off the board stays off — its own-day range is still <= the day-window ceiling (or unreadable), even though the news may no longer nominate it (deal headline past the 21-day lookback)
ANTICIPATION_MNA_PIN_RELEASED = "anticipation_mna_pin_released"  # #394: a held coil's own-day range opened past the day-window ceiling — every row's off-board mark cleared, back on the board
ANTICIPATION_MNA_PRICE_UNREAD = "anticipation_mna_price_unread"  # #394 (2026-10-03): the news nominated a coil (target of a deal) but its own-day bar was unreadable — KEPT ON the board (the coil-board spec; the #692 rule blocks it elsewhere), recorded with the deal answer + the reading's why
ANTICIPATION_COIL_BUYOUT_PIN_REJECTED = "anticipation_coil_buyout_pin_rejected"  # #410 — shape guard
# ── #327 readiness-job robustness (blocker fix, operator-signed 2026-07-14 — 7/13 >2h hang) ──
CONSOLIDATION_READINESS_SCAN_TIMEOUT = "consolidation_readiness_scan_timeout"  # scan budget hit; failed open, settlement still ran
ANTICIPATION_MNA_CHECK_CAPPED = "anticipation_mna_check_capped"  # per-run M&A-check cap hit; remaining candidates passed UNchecked (fail-open) — since #394 (2026-10-03) the screen walks candidates in the board's own order, so the unchecked tail is the BOTTOM of the board
ANTICIPATION_STALE_BARS_SKIPPED = "anticipation_stale_bars_skipped"  # #701(c) (2026-10-16): the nightly coil scan skipped names whose latest daily bar is more than 3 trading sessions old (QRVO, none since 10-02) — one row per run naming each ticker + its last bar date; stale data hygiene, no coil-finder threshold moved

# ── Theme ecosystems (ADR 0032 Phase 1) ─────────────────────────────────────
THEME_ECOSYSTEM_ASSIGNED = "theme_ecosystem_assigned"  # method=haiku|keyword|unassigned in summary
# ADR 0032 Phase 3 — ecosystem auto-discovery lane (#471, ecosystem_discovery.py).
# ONE vocabulary for the whole state machine; the *_ran row is the weekly
# heartbeat (written on EVERY run, idle included — the verify-live signal).
ECOSYSTEM_DISCOVERY_RAN = "ecosystem_discovery_ran"
ECOSYSTEM_CLUSTER_SIGHTED = "ecosystem_cluster_sighted"
ECOSYSTEM_PROPOSED_PENDING = "ecosystem_proposed_pending"   # the veto alert fired
ECOSYSTEM_AUTO_PROMOTED = "ecosystem_auto_promoted"         # grace ended, no veto
ECOSYSTEM_VETOED = "ecosystem_vetoed"
ECOSYSTEM_COOLDOWN_SKIP = "ecosystem_cooldown_skip"
ECOSYSTEM_RETIRED = "ecosystem_retired"                     # operator retro-retire
ECOSYSTEM_PROMOTION_ERROR = "ecosystem_promotion_error"     # fail-loud on sweep/alert

# ── Sugar Baby / convergence ────────────────────────────────────────────────
SUGAR_BABY_CONVERGENCE_ALERT = "sugar_baby_convergence_alert"
SUGAR_BABY_CONVERGENCE_CHECK_FAILED = "sugar_baby_convergence_check_failed"

# ── Strategy lifecycle ──────────────────────────────────────────────────────
STRATEGY_PHASE_CHANGE = "strategy_phase_change"
STRATEGY_DISABLED_SKIP = "strategy_disabled_skip"
# A strategy's account mode could not be resolved (the fresh row unreadable in the entry funnel, or a
# label resolve that raised). Its `_error` suffix lands it in the morning error banner. Written by
# `broker/entry_pipeline.py` (twice) and `constants.resolve_strategy_mode_nonfatal`.
STRATEGY_MODE_RESOLVE_ERROR = "strategy_mode_resolve_error"
# #312 round 3 (his ruling 2026-11-07 "Close it"): a `/strategy <id> promote|demote|enable|disable`
# that did NOT arrive by his typed command (the chat assistant's tool, or a caller with no origin)
# — refused, nothing moved. Written by `strategies/telegram.py::handle_strategy_action`.
STRATEGY_COMMAND_REFUSED = "strategy_command_refused"
# #312 round 4 (his ruling 2026-11-07, to the rec): `/resume` (lifts the real-money halt),
# `/partialnow TICKER` (sells a third of a filled position) or `/timestop TICKER` (exits one) that did
# NOT arrive by his typed command — refused, nothing changed. `/pause` is deliberately NOT gated
# (halting is the safe direction). Written by `agent.py::_refuse_unless_typed`.
OPERATOR_COMMAND_REFUSED = "operator_command_refused"

# ── ORB / entry flow ────────────────────────────────────────────────────────
ORB_CANCELLATION_CLASSIFICATION = "orb_cancellation_classification"
# #475 (2026-07-15, AEHR LULD): broker-side entry-order death (exchange reject,
# unexpected cancel) reaching the WS handler. Feeds the
# entry_order_rejections_systematic data-gated review — observe before fixing.
ENTRY_ORDER_REJECTED = "entry_order_rejected"
# #540 HEARTBEAT (2026-09-08): ENTRY_ORDER_REJECTED above writes ONLY when a
# rejection actually happens, and it had not fired once since 2026-08-07 —
# three days before the #540 capture shipped 2026-08-10 — making a month of
# silence indistinguishable from a broken capture. Fires from the SAME
# handler (trade_stream._handle_cancel_or_reject), the moment its own
# `entry_trade` lookup comes back empty for a BUY-side order — i.e. the
# capture code path ran, looked, and found nothing NEW to record (the
# expected, frequent case: the 10:00 ET unfilled-cleanup already flipped the
# row's status before this WS event landed). The #452 exposure_family
# "checked" pattern (record the check, not just the hit) applied to the SAME
# function ENTRY_ORDER_REJECTED lives in, not a different one upstream — an
# earlier draft put this in submit_entry(), which only proves an order was
# SUBMITTED (already provable via orb_order_placed) and says nothing about
# whether this handler still runs. Volume is a non-issue: ~19 fills in five
# weeks.
ENTRY_REJECTION_WATCH_ARMED = "entry_rejection_watch_armed"

# ── Regime-keyed risk sizing (#456, operator-ruled 2026-07-26) ──────────────
# Fires when a real-money sizing site (MAGNA53 ORB / 9M Day2) reads a missing,
# stale (regime_date older than the last completed trading day), or
# unrecognized regime label — sizes at the 0.25x fail-safe floor per operator
# ruling 5 ("it should fail loud so we can fix"). Audit-log-as-state dedup
# (mirrors INTRADAY_DRAWDOWN_CROSSING): one row per ET day per account_mode is
# both the durable record AND the Telegram dedup marker — only gated behind
# REGIME_SIZING_ENABLED (see constants.py); byte-identical no-op when the flag
# is off (today's VIX-scaled + qqq_ema_bullish-halve formula never emits this).
SIZING_REGIME_FALLBACK = "sizing_regime_fallback"

# ── Notional (20%-of-equity) cap truncation (#571, 2026-08-23) ──────────────
# `prepare_orb_order`'s `max_position = equity * MAX_POSITION_PCT` step (the
# LIVE MAGNA53 sizing path) silently shrank shares when a tight stop produced
# a share count worth more than 20% of equity — the trade still fired, just
# smaller, and nothing recorded it (only the shares==0 case a few lines below
# logged anything). Measured over the 22 closed live trades as of 2026-08-23
# (docs/analysis/position_sizing_571_2026-08-23.md): bound 11 of 22, cutting
# intended risk from ~$48 to as little as $15. OPERATOR RULING 2026-08-23: the
# cap VALUE stays ("this will be solved with a large account eventually",
# docs/setups/safeguards.md) — this event is telemetry only, the #570
# universe-floor precedent applied to sizing instead of selection. Fires from
# the LIVE call path only (`emit_cap_telemetry=True`, the default); the #482
# shadow lane (shadow_orb_tracker.py) calls with `emit_cap_telemetry=False`
# since it places no real order and would otherwise pollute this signal with
# non-money candidates.
SIZING_NOTIONAL_CAP_TRUNCATED = "sizing_notional_cap_truncated"

# ── Trade-state / broker hygiene ────────────────────────────────────────────
NAKED_POSITION_DETECTED = "naked_position_detected"
NAKED_POSITION_REMEDIATION_FAILED = "naked_position_remediation_failed"
# 2027-01-01: one row per page (one book), written only after the L1 naked-position alert's send returned
# True. Its `positions` list (key, ticker, severity) is what stops a repeat, position by position.
# The breach row (`anomaly_detected`) is written BEFORE the send, so it never means "he was told".
# Kept out of `anomaly_detected` on purpose: the weekly review counts those rows as breaches.
NAKED_POSITION_PAGE_DELIVERED = "naked_position_page_delivered"
PARTIAL_EXIT_ABORTED = "partial_exit_aborted"
# #607 (2026-09-04): `stop_update_failed` used to fire at BOTH the transient
# attempt-1 place_stop_order failure (order_manager.py's #433 retry-in-3s
# class — usually wins, protection never lapses) AND the terminal
# both-attempts-failed case (position genuinely naked). One raw type meant
# every consumer had to re-derive the distinction from the `attempt` field
# in `detail`, and one reader (agent.py's /trade timeline) never did — it
# rendered a healthy self-heal as "update FAILED" (AMLX 08-24..28: 5 of 5
# "failures" were retries that won). Split at the raise site so the type
# itself carries the distinction:
#   STOP_UPDATE_RETRY_TRIGGERED — attempt 1 failed, a 3s retry is in flight.
#     Deliberately does NOT contain "_failed"/"error" so it falls outside
#     system_review.py's silent-failure globs (%_failed%, %error%) by
#     construction — no reader needs a filter to know this is telemetry,
#     not an open defect. Paired with `stop_update_retry_succeeded` (already
#     existed) when the retry wins, or `STOP_UPDATE_FAILED` below when it
#     doesn't.
#   STOP_UPDATE_FAILED — now fires ONLY when the retry also failed (the
#     genuinely-naked, terminal case). Pre-2026-09-04 rows still hold the
#     old overloaded meaning; readers bridge those via `detail.attempt`
#     (dated bridge, see agent.py/system_review.py — not a new parallel
#     path).
STOP_UPDATE_RETRY_TRIGGERED = "stop_update_retry_triggered"
STOP_UPDATE_FAILED = "stop_update_failed"
# 2026-11-21 (operator ruling 2026-11-20, EVER 1427 / PLAN #728): a stop refused as "above the
# market" OUTSIDE the regular session did NOT trigger the #687 ruling (iii) market sale — the
# refusal was against an extended-hours print. One row per refused attempt, written by
# `order_manager._sell_at_market_for_refused_stop`; detail {trade_id, ticker, account_mode,
# stop_price, site, at_et, stop_error}. A `stop_breach_market_sale` row from a ruling (iii) site
# stamped outside 09:30-close ET after this date means the gate failed.
STOP_BREACH_SALE_DEFERRED_EXTENDED_HOURS = "stop_breach_sale_deferred_extended_hours"
# 2026-11-21 (operator "ok" 11-21): the same row is also written by the stream's DEAD full-exit
# restore (site `trade_stream.full_exit_cancel_restore`, inline and its background retry).
# And: a stop RAISE (`order_manager.move_stop_price_only`) whose price-only replace the broker
# provably refused as "above the market" OUTSIDE the regular session — nothing cancelled, the OLD
# stop keeps resting, the row's stop id/price unchanged; detail {trade_id, ticker, account_mode,
# new_stop_price, old_stop_price, broker_stop_price, old_stop_id, stop_source, at_et, stop_error}.
# A `stop_update_started` row for the same trade right after it, outside the session, means the
# old stop was cancelled anyway (the gate failed).
# READ BACK (2026-11-21 follow-up): the 09:35 morning stop refresh replays `new_stop_price` +
# `stop_source` from the trade's latest such row, in the regular session
# (`live_tracker._deferred_stop_raises`) — those two keys are load-bearing.
STOP_RAISE_DEFERRED_EXTENDED_HOURS = "stop_raise_deferred_extended_hours"
# The stop-ACK watchdog's own marker for the same case (pre-market 09:00-09:29, or a half-day
# afternoon). Deliberately NOT in the watchdog's once-per-day dedup set: the next 30-second tick
# tries again, so the first tick inside the regular session acts. 1-hour dedup on the row + page.
STOP_ACK_DEFERRED_EXTENDED_HOURS = "stop_ack_deferred_extended_hours"
STOP_UPDATE_ABORTED = "stop_update_aborted"
STOP_ACK_REMEDIATION_FAILED = "stop_ack_remediation_failed"
ORDER_STATUS_RECONCILE_FAILED = "order_status_reconcile_failed"
STUCK_PENDING_NEW_DETECTED = "stuck_pending_new_detected"  # #142/2026-05-28
DRAWDOWN_CHECK_UNAVAILABLE = "drawdown_check_unavailable"
# #664 (2026-09-18) — `_sdk` thread-pool telemetry. ROLLUP: one row per 5-minute
# interval that saw any broker call (depth max vs the pool width, slot-wait
# histogram, caller timeouts, threads that outlived their budget). SATURATED:
# additionally, when at least one call in the interval had NO free thread and
# waited — the condition under which a stop placement would queue. Telemetry
# only; nothing reads these to act.
SDK_POOL_ROLLUP = "sdk_pool_rollup"
SDK_POOL_SATURATED = "sdk_pool_saturated"

# ── Intraday drawdown crossing (#455 R4 stage-1, 2026-07-16) ────────────────
# ALERT-ONLY intraday check piggybacked on the 15-min order-status-reconcile
# cycle: live-account drawdown vs the breaker's 30d snapshot peak crossed a
# WATCH/REDUCE trip threshold DEEPER than the persisted breaker state. The
# CROSSING row doubles as the per-(tier, ET-day) Telegram dedup state (the
# cost_board.run_daily_spend_alarm audit-log-as-state pattern). *_CHECK_FAILED
# fires once after repeated consecutive piggyback failures — the check itself
# must never break the reconcile cycle.
INTRADAY_DRAWDOWN_CROSSING = "intraday_drawdown_crossing"
INTRADAY_DRAWDOWN_CHECK_FAILED = "intraday_drawdown_check_failed"

# ── Coverage-drift detector (#184 ADR 0008 increment 2, 2026-07-05) ─────────
# Read-only DB↔broker mirror-completeness check. Written per detection
# regardless of severity (telemetry contract); *_ALERTED is the dedup marker
# written only when a HIGH-severity drift actually Telegrams (D1 / D2-HIGH);
# *_CHECK_DEGRADED fires when the broker read itself can't be trusted (#137
# class — never report drift off a failed/empty read).
COVERAGE_DRIFT_DETECTED = "coverage_drift_detected"
COVERAGE_DRIFT_ALERTED = "coverage_drift_alerted"
COVERAGE_DRIFT_CHECK_DEGRADED = "coverage_drift_check_degraded"
# Job-wrapper guard (scheduler._order_status_reconcile_job): the coverage-drift
# call itself blew up (distinct from CHECK_DEGRADED, which is the module's own
# "broker/DB read failed" handling) — the outer per-mode try/except in the job.
COVERAGE_DRIFT_CHECK_FAILED = "coverage_drift_check_failed"

# ── Operator-confirm commands (#138/2026-05-28) ─────────────────────────────
PARTIAL_NOW_OPERATOR_CONFIRMED = "partial_now_operator_confirmed"
SYNC_NOW_OPERATOR_CONFIRMED = "sync_now_operator_confirmed"

# ── Allocator / cross-strategy ──────────────────────────────────────────────
UNIFIED_ALLOCATION_DECIDED = "unified_allocation_decided"

# ── Lifecycle / telegram ────────────────────────────────────────────────────
TRADE_LIFECYCLE_TELEGRAM_ATTEMPTED = "trade_lifecycle_telegram_attempted"
TELEGRAM_SEND_FAILED = "telegram_send_failed"
# A chunk that only landed after a transient-error retry (timeout / 429 / 5xx) — 2026-11-19.
TELEGRAM_SEND_RETRIED = "telegram_send_retried"

# ── Crypto / data ingest ────────────────────────────────────────────────────
CRYPTO_INGEST_ERROR = "crypto_ingest_error"

# ── Judge ensemble-divergence SHADOW (#301, 2026-07-26) ─────────────────────
# Zero-authority 2nd-model (JUDGE_DIVERGENCE_MODEL=Sonnet) check on HIGH-tier
# primary-judge (JUDGE_MODEL=Opus) verdicts — see judge_divergence.py. NEVER
# alters a grade; logs agree/disagree to mi_judge_divergence. CHECK_FAILED
# fires on a 2nd-model call/write failure (fail-open, counted so the module
# can't go silently dark — the #173 lesson); DETECTED fires when the two
# models disagree on tier (informational, no action taken).
JUDGE_DIVERGENCE_DETECTED = "judge_divergence_detected"
JUDGE_DIVERGENCE_CHECK_FAILED = "judge_divergence_check_failed"

# ── Evening briefing send observability (#495, 2026-07-21/25) ──────────────
# send_telegram_message returns False on failure without raising (never
# raises — see its own docstring), so a silently-failed 18:00 ET evening
# brief was invisible AND undiagnosable after a container restart (the
# 2026-07-20 false alarm: "did it send?" was unanswerable from the DB).
# Emitted by send_evening_briefing() itself, not the scheduler job wrapper —
# the wrapper only catches raised exceptions, and send_telegram_message's
# own TELEGRAM_SEND_FAILED audit doesn't cover its early-return paths
# (missing TELEGRAM_BOT_TOKEN / empty TELEGRAM_ALLOWED_USER_IDS), so the
# sender is the only site that observes every False-return cause.
EVENING_BRIEF_SENT = "evening_brief_sent"
EVENING_BRIEF_SEND_FAILED = "evening_brief_send_failed"

# ── #501 Tier-1 (2026-09-10): the silent-failure taxonomy's money-path safety nets ──
# All three names contain "error" ON PURPOSE: `_check_nightly_silent_errors`'s `%error%`
# sweep and `show errors` pick them up with no extra wiring (the RED-3b / F5 lesson —
# an audit-only `*_failed` event was swept only WEEKLY, i.e. surfaced a week late).
# ⚠ #635 F5 (2026-09-30): the nightly sweep now ALSO counts every `*_failed` event that has
# no page of its own (`scheduler.NIGHTLY_SWEEP_FAILED_ALLOWLIST` lists the ones that do), so
# a `_failed` name is no longer a silent one. `_error` is still the preferred spelling for a
# NEW audit-only event: its summary is shown in the digest, a `_failed` one is only counted.
#
# F1 — ANY audit_wrap'd job whose exception reaches `core.job_audit.audit_run` (it has no
# handler of its own — the stuck-fill / stop-ack naked-position watchdogs were the worst
# cases). One row per failure; Telegram deduped per job_id (core.job_audit.record_job_failure).
JOB_FAILED_ERROR = "job_failed_error"
# F2 — Polygon's full-market snapshot answered 200 OK with ZERO tickers. No exception fires
# for this, so every intraday scan (EP, flag ×5, 9M) reads it as a quiet day: a detection
# BLACKOUT. Guarded at the source (collector.get_snapshot_all) via
# llm_health.alert_endpoint_shape_anomaly — row per empty tick, Telegram once sustained.
POLYGON_SNAPSHOT_EMPTY_ERROR = "polygon_snapshot_empty_error"
# F4 — the 15-min DB↔Alpaca reconcile lost a WHOLE account mode (auth broken, first API
# call raising before the per-order loop). Distinct from ORDER_STATUS_RECONCILE_FAILED
# (per-ORDER, advisor-ruled audit-only): a dead mode means the silent-stop catcher is
# off for that whole account. Row per failure; Telegram after N consecutive (order_manager).
ORDER_STATUS_RECONCILE_MODE_ERROR = "order_status_reconcile_mode_error"

# ── #635 Tier 2/3 (2026-09-30): the remaining money-path silent swallows (F6, F8-F11) ──
# Observability only — each is an audit row (and, where noted, a Telegram) added INSIDE an
# existing except/guard; none changes a return value, an order, a stop, a size or a safeguard.
# All contain "error" on purpose: the nightly `%error%` sweep and `show errors` show the
# summary line with no extra wiring (a `_failed` name would only be counted).
#
# F6 and F8 have NO constant here on purpose: they are emitted from inside `run_ep_scan`, which
# names its events as string literals (a function-local import inside that function is the
# 2026-05-20 UnboundLocalError outage class). Their names, for grep:
#   `ep_repoll_upgrade_error` - the cached-ticker late-source RE-POLL (the BFLY mechanism) raised.
#     It used to be `logger.debug`, and the block marks itself done BEFORE the risky call, so one
#     failure also disabled the upgrade for that ticker for the rest of the day. DISTINCT from
#     `live_enriched_grade_failed` on purpose: #543's grading-health ratio counts that exact name
#     as a grade-decision failure (health_checks._GRADING_FAILURE_EVENTS) and this is not one.
#   `ep_candidate_parse_error` - the per-ticker candidate build raised for MANY tickers in one
#     tick (a Polygon schema change hitting a subset). A single bad row is a bulkhead working as
#     designed; a tick past the threshold is a coverage erosion nobody could see. Audit only.
# F9 — drawdown_breaker.read_breaker_state hit a DB error and returned 'OK' (fail-open —
# operator-ruled design, RED-3: unchanged). Callers: the entry-safeguard check and the
# intraday_drawdown monitor. Audit row per failure; Telegram once per hour per account mode.
# Dispatched as a background task, never awaited on the caller's path.
DRAWDOWN_BREAKER_READ_ERROR = "drawdown_breaker_read_error"
# F10 — closing a too-small (<$500) partial entry fill raised, and the trade row is marked
# 'closed' anyway: the DB says flat while the broker may still hold the shares. Audit row +
# a Telegram per occurrence (each is a distinct position).
PARTIAL_FILL_CLOSE_ERROR = "partial_fill_close_error"
# F12 — `_maybe_alert_stuck_pending_new`'s own DB/Telegram step raised and its except only
# logged it: the watchdog that exists to page on a stuck order was itself dead, silently.
# Audit row per failure; Telegram once per hour per account mode. Dispatched as a background
# task - the reconcile loop that calls the watchdog is never awaited on the alarm.
STUCK_PENDING_NEW_ALERT_ERROR = "stuck_pending_new_alert_error"
# F11 — alpaca-py changed TradingStream._run_forever, so the WS fill stream was NOT started
# for this account mode (polling is the only fill observer). Audit row every trip; Telegram
# once per process per mode.
TRADE_STREAM_SDK_SHAPE_ERROR = "trade_stream_sdk_shape_error"

# ── #603 DoD (3): endpoint-SHAPE anomaly canary ─────────────────────────────
# Fires on a response that did NOT raise a classifiable provider-health
# exception (so llm_health.alert_api_failure's classifier never sees it) but
# came back unusable anyway: 200 OK with no extractable answer, a 404 on a
# FIXED-URL endpoint (not a per-item miss), or a body that failed to decode as
# JSON. This is what a future vendor endpoint sunset looks like from the
# outside — see llm_health.alert_endpoint_shape_anomaly for the full design.
# Name contains "error" so `_check_nightly_silent_errors`'s `%error%` sweep
# and `show errors` pick it up automatically, with no extra wiring.
PERPLEXITY_ENDPOINT_ERROR = "perplexity_endpoint_error"

# ── #210 TradingView news cross-reference SHADOW (2026-09-06) ──────────────
# TV_NEWS_ENDPOINT_ERROR reuses llm_health.alert_endpoint_shape_anomaly exactly as its
# own module comment invites ("a future FIXED-URL provider can reuse this ... only a
# new audit_events constant") — one row per DEGRADED NIGHTLY RUN (non-200/timeout
# majority, a missing `items` key, or this run's median item count collapsing well
# below the table's own trailing norm; see tv_news_shadow.classify_run_degradation).
# Name contains "error" for the same %error% sweep reason as PERPLEXITY_ENDPOINT_ERROR.
TV_NEWS_ENDPOINT_ERROR = "tv_news_endpoint_error"
# The per-run SUMMARY row (population size, fetches ok/skipped/failed, rows written) —
# written on every run, healthy or not. Deliberately does NOT contain "error" (a
# healthy run must not appear in the %error% nightly sweep as noise).
TV_NEWS_SHADOW_RUN = "tv_news_shadow_run"

# ── #505 nightly theme PARENT PASS (2026-09-26, behind `theme_parent_pass`) ──
# One RAN heartbeat per armed run (candidate / verdict counts — the "a rule is
# not live until it has fired once" surface), then one row per adjudicated pair
# by verdict. None contains "error" except the real failure row, so a healthy
# night never shows up in the %error% sweep.
THEME_PARENT_PASS_RAN = "theme_parent_pass_ran"
THEME_PARENT_PASS_LINKED = "theme_parent_pass_linked"           # PARENT_CHILD → parent_theme set
THEME_PARENT_PASS_DISTINCT = "theme_parent_pass_distinct"       # DISTINCT → 30d pair cooldown
THEME_PARENT_PASS_MERGE_SIGNAL = "theme_parent_pass_merge_signal"  # MERGE → audited, NEVER executed
THEME_PARENT_PASS_INVERTED = "theme_parent_pass_inverted"       # adjudicator named the larger theme the child
THEME_PARENT_PASS_ERROR = "theme_parent_pass_error"             # adjudication raised / ERROR verdict / pass raised

# ── Weekly-leader discovery SEEDS (operator ruling 2026-12-03, behind `theme_weekly_seeds`) ──
# ADMITTED = one heartbeat per ON run (counts: admitted / under $5 / unscored) — the "a rule is not
# live until it has fired once" surface; DROPPED_THIN = a seed-holding theme cut below 3 members;
# ERROR carries "error" so the nightly %error% sweep and /audit see a broken seed read.
THEME_WEEKLY_SEEDS_ADMITTED = "theme_weekly_seeds_admitted"
THEME_WEEKLY_SEEDS_DROPPED_THIN = "theme_weekly_seeds_dropped_thin"
THEME_WEEKLY_SEEDS_FAILED = "theme_weekly_seeds_error"
# EXTRA_CALL (#793 F3, 2026-12-04): one row per run whose seeds spread over >1 discovery call and got
# the extra seeds-together call — the discriminating live signal for F3.
THEME_WEEKLY_SEEDS_EXTRA_CALL = "theme_weekly_seeds_extra_call"

# ── #655 rule B: a weak-Fading theme under 3 members retires the night it is weak (2026-10-04,
# operator "aligned"; behind `theme_small_fading_retire`, DEFAULT ON). One row PER retirement so
# the live check can count them (the 5-night path's `theme_retired` + `theme_auto_retired` rows are
# written for these too — the pass drops the theme into the same engine-drop path). The error row
# is the pass raising: nothing retired that night, old behaviour.
THEME_RETIRED_SMALL_FADING = "theme_retired_small_fading"
THEME_SMALL_FADING_RETIRE_ERROR = "theme_small_fading_retire_error"

# ── #655 (a): the Pass-2 sector cap KEEPS a theme that provably does not move with the group's top
# theme (2026-10-09, operator "yes"). ONE row per kept theme per MERGE PASS (two on a night a theme split
# re-runs the merge — count distinct themes per night, not rows): theme, group, top theme, how many
# members the co-movement test judged, and that none passed. Replaces the `theme_sector_cap_not_absorbed`
# row for that theme (a kept theme is not dropped, so it has no cap-rejection to record).
THEME_SECTOR_CAP_KEPT_DISTINCT = "theme_sector_cap_kept_distinct"

# ── #655 direction (2026-10-24, his ruling 2026-10-21 "Ok"): a theme is never absorbed into its own
# sub-theme. In the Pass-2 sector cap a sub-theme SITS UNDER its same-group parent: processed after it,
# holding no cap slot, never a target. ONE row per child per merge pass naming the parent it sits under
# — the positive observable for the 10-19 shape (the newborn 'Petroleum Refiners' child out-scored its
# parent and the parent was absorbed into it). Merge 1 and 2 can each write one (count distinct children).
THEME_SECTOR_CAP_CHILD_UNDER_PARENT = "theme_sector_cap_child_under_parent"

# ── #655 move paths (2026-10-24, his rulings 2026-10-20 / 10-21 "yes"): a stock the sector cap or the
# fail-only fold would MOVE first passes the same description check an ordinary new member gets, and a
# stock the check refuses is NOT moved. ONE row per refused (stock, target) — written by
# `_validate_theme_membership` in its `removable` mode in place of `ticker_revalidated_out`: the stock was
# never a member of the target, so the #214 name guard (>= 3 `ticker_revalidated_out` rows a day = a mass
# eviction of that NAME for 30 days) must not read a refused cohort as the target's name being wrong.
THEME_MOVE_REJECTED_BY_DESCRIPTION = "theme_move_rejected_by_description"

# ── #655 fail-only fold of small themes (2026-10-10, operator "ok"; behind `theme_small_fold`, DEFAULT
# ON). FOLDED: one row per folded theme (theme, home, moved, released, the theme's G3 reading). RAN: one
# row per night that had a 2-3-member theme — the counts, so a zero-fold night is distinguishable from a
# pass that never ran. ERROR: the pass raised, nothing folded that night (only that name says "error").
THEME_SMALL_FOLDED = "theme_small_folded"
THEME_SMALL_FOLD_RAN = "theme_small_fold_ran"
THEME_SMALL_FOLD_ERROR = "theme_small_fold_error"

# ── #655 (c): a theme the OPERATOR promotes is not absorbed by Pass 1.5 for its first 3 theme nights
# (2026-10-17, operator "go with rec"). EXEMPT: one row per theme per run, written only on a night Pass 1.5
# WOULD have absorbed it (theme, the would-be absorber, night k of 3). Merge pass 1 and 2 share one
# written-set, so a normal night writes ONE row per theme (a same-night engine re-run writes another —
# count DISTINCT themes per ET date, not rows). ERROR: the exemption read raised, nothing is exempt
# tonight (today's behaviour) — the only row that distinguishes "no promotion in the window" from
# "could not read".
THEME_PASS1_5_OPERATOR_EXEMPT = "theme_pass1_5_operator_exempt"
THEME_PASS1_5_OPERATOR_EXEMPT_ERROR = "theme_pass1_5_operator_exempt_error"

# ── #727 (a) (2026-11-16): the nightly carry-forward filter's SECTOR arm stands down for a theme.
# Both are written by `_apply_carryforward_deterministic_filter`, one row per theme per run, and ONLY
# on a night the arm WOULD have removed a member (the detail names them) — nothing is removed by the
# sector arm on that theme that night; a ban / cooldown / deal pin still applies and still writes its
# own `theme_carryforward_filter_stripped` row. FLOOR_KEPT: removing the outliers would have left the
# theme under PRUNE_MIN_TICKERS (every member a different sector = every member "the odd one out").
# OPERATOR_EXEMPT: the theme is the operator's promotion inside its first 3 engine nights (the #655 (c)
# window). Neither name is read by the quality check's departure parser — these members were KEPT.
THEME_SECTOR_FILTER_FLOOR_KEPT = "theme_sector_filter_floor_kept"
THEME_SECTOR_FILTER_OPERATOR_EXEMPT = "theme_sector_filter_operator_exempt"
THEME_DISSOLVE_OPERATOR_EXEMPT = "theme_dissolve_operator_exempt"  # #727: ADR 0025 Arm A held off a promotion in its window

# #312 (2026-10-16) — written by `job_recovery.ensure_first_seen`, read back by `fetch_first_seen`:
# summary = job id, detail = the boot time (tz-aware ISO) the job was first registered. One row per
# job, ever — the recovery planner skips every slot earlier than it.
JOB_FIRST_SEEN = "job_first_seen"

# 2026-11-24 (operator "Go" on the visibility rec) — one row per member the nightly RS prune
# (`_rescore_existing_theme`) actually removes. Until now a prune lived only in an in-memory changelog +
# logger.info, so a promoted theme losing two of four members left no durable trace. summary = plain words
# ("'<theme>': CORZ pruned — RS 3.5 below the hard floor 25 (not rising)"); detail = theme/ticker/rs_now/
# rule/floor. Membership is unchanged by this row — it is a record, written fail-open.
THEME_MEMBER_PRUNED_RS = "theme_member_pruned_rs"
