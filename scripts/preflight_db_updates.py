"""Boot-time DB UPDATE prepare validation (Gate 5 deliverable B, 2026-05-14).

Walks every parameterized UPDATE statement that runs on the trade lifecycle
hot path and calls `connection.prepare(sql)` against the production schema.
asyncpg's `AmbiguousParameterError` (and similar type-deduction failures)
fire at prepare-time, so this catches the CRMD-class bug at deploy rather
than at first entry fill.

Why this specifically: the 2026-05-14 CRMD incident silently broke every
entry-fill UPDATE for 4 days because the parameter was used for both
`double precision` (entry_price) and `numeric` (lowest_price_seen) columns.
asyncpg flagged it at prepare; nothing ran the prepare until a real fill.
A boot-time walk over the SQL would have caught it before deploy.

Designed to run as a final preflight step. Exits non-zero on any failure.
"""
from __future__ import annotations

import asyncio
import logging
import sys

from agents.market_intelligence.catalyst_metrics_extractor import YOY_RECOVERY_WRITEBACK_SQL
from agents.market_intelligence.ep_theme_belonging import EP_THEME_BELONGING_SHADOW_UPSERT_SQL
from agents.market_intelligence.db import (
    _ANALYST_EST_DIVERGENCE_UPSERT_SQL, _ANALYST_EST_UPSERT_SQL, _BOOK_ARM_FILLS_SQL,
    _COUNTERFACTUAL_FILLS_SQL, _DELAYED_DAY0_SQL,
    _DELAYED_SETTLE_SQL,
    DELAYED_CHAIN_INSERT_SQL, DELAYED_CHAIN_NEXT_SQL, DELAYED_CHAIN_SETTLE_SQL,
    _DELAYED_VARIANT_SETTLE_SQL, EOD_UNSCORED_THEME_AXIS_INSERT_SQL,
    EP_ALERT_JUDGE_RESULT_UPDATE_SQL,
    GAP_NEAR_MISS_REPLAY_UPSERT_SQL, JUDGE_NAMED_THEME_INSERT_SQL,
    LOWCAP_LANE_REPLAY_UPSERT_SQL, LOWCAP_LANE_SIGNAL_INSERT_SQL,
    LOWCAP_PAPER_LANE_JUDGE_UPDATE_SQL, LOWCAP_PAPER_LANE_REPLAY_UPSERT_SQL,
    LOWCAP_PAPER_LANE_UPSERT_SQL,
    THEME_AXIS_SHADOW_BOUNDED_BACKFILL_UPDATE_SQL, THEME_RESILIENCE_WEEKLY_INSERT_SQL,
    ECOSYSTEM_PROPOSAL_INSERT_SQL, ECOSYSTEM_DYNAMIC_INSERT_SQL,
    LIVE_FILL_CF_INSERT_SQL, SUSTAIN_REJECT_REPLAY_UPSERT_SQL, THEME_RENAME_INSERT_SQL,
    GRADE_CORPUS_INSERT_SQL, UNIVERSE_FLOOR_SHADOW_INSERT_SQL, _TV_NEWS_SHADOW_UPSERT_SQL,
    CB_ENTRY_UPSERT_SQL, CB_EXIT_UPSERT_SQL, CB_SIC_UPSERT_SQL, CB_WATCH_UPSERT_SQL,
    BV1_GRADE_UPSERT_SQL, BV1_LIST_INSERT_SQL, BV1_LIST_SELECT_SQL, BV1_UNGRADED_SQL,
    HVP_CUT_SQL, HVP_FIRST_DATES_SQL, HVP_FLAG_ROWS_SQL, HVP_KEYS_SQL, HVP_LIVE_PATHS_SQL, HVP_MINUTES_MERGE_SQL,
    HVP_PRIOR_OPEN_SQL,
    HVP_PATH_INSERT_SQL, HVP_SCAN_EXISTS_SQL, HVP_SCORER_SQL, HVP_STATE_UPDATE_SQL,
    BVP_BREAK_DATES_SQL, BVP_FWD_CUT_SQL, BVP_FWD_UPDATE_SQL, BVP_LIST_ROWS_SQL, BVP_OPEN_PATHS_SQL, BVP_PATH_UPSERT_SQL, BVP_SCORER_SQL, BVP_STATES_SQL, SECURITY_TYPES_UPSERT_SQL,
    PS_SHADOW_INSERT_SQL, SHADOW_HOUR_LANE_CANDIDATES_SQL, SHADOW_TRADE_EXIT_STEP_UPDATE_SQL,
    SHADOW_TRADE_INSERT_SQL,
    get_pool)
from agents.market_intelligence.cot_family import (
    _COT_ALERT_UPSERT_SQL, _COT_ALERTS_SENT_SQL, _COT_CALENDAR_UPSERT_SQL, _COT_INDEX_UPSERT_SQL,
    _COT_KNOWN_WEEK_SQL, _COT_NETS_UPSERT_SQL, _COT_WEEK_SENT_SQL, _COT_WEEK_UPSERT_SQL,
)
from agents.market_intelligence.ep_slot_rank_shadow import (
    _SHELF_BARS_SQL as _SLOT_RANK_SHELF_BARS_SQL,
    _SHELF_UPDATE_SQL as _SLOT_RANK_SHELF_UPDATE_SQL,
)
from agents.market_intelligence.ladder_press import _DECIDE_PAGE_SQL as _LADDER_DECIDE_PAGE_SQL
from agents.market_intelligence import judge_named_press as _jn_press
from agents.market_intelligence import db as _jn_db
from agents.market_intelligence.ladder_watchdog import (
    _CLOSE_EPISODE_SQL as _LADDER_CLOSE_EPISODE_SQL,
    _INSERT_PAGE_SQL as _LADDER_INSERT_PAGE_SQL,
    _MARK_PAGE_SENT_SQL as _LADDER_MARK_PAGE_SENT_SQL,
    _OPEN_EPISODE_INSERT_SQL as _LADDER_OPEN_EPISODE_INSERT_SQL,
    _STALE_OPEN_PAGES_SQL as _LADDER_STALE_OPEN_PAGES_SQL,
)

logger = logging.getLogger(__name__)


# Each entry is (label, sql) where sql is the EXACT parameterized SQL we
# execute in production code. Update this list when adding new UPDATEs to
# trade-lifecycle tables. The deploy fails if any prepare raises.
#
# The mi_live_trades statements below are DELIBERATE COPIES of the source
# (#265 reviewed 2026-06-10): hoisting them to module constants would break
# Gate 5 G ([5c/7] audit_column_writes.py), which attributes each inline
# `UPDATE mi_live_trades SET ...` block to its ENCLOSING FUNCTION to enforce
# the per-column writer allow-list. Keep each copy in sync with its source —
# the label names the exact module.function to diff against. Statements on
# OTHER tables (e.g. the judge result) are imported from their owner module
# instead, so those can't go stale.
TRADE_LIFECYCLE_UPDATES: list[tuple[str, str]] = [
    (
        # Breakout v1 PAPER (2026-10-30): the order step's two compare-and-set writes on its own unfilled paper
        # rows (copies — tests/test_breakout_v1_entry.py pins each against its source). A type-deduction failure
        # here would first fire on the first re-price / named cancel in the market.
        "breakout_v1_entry._mark_cancelled: a planned cancel settles the row",
        """
            UPDATE mi_live_trades SET status = 'cancelled', skip_reason = $4
            WHERE id = $1 AND status = $2 AND entry_order_id IS NOT DISTINCT FROM $3
              AND signal_type = $5 AND account_mode = $6
            RETURNING id
        """,
    ),
    (
        # Review fix 2026-10-30: check_fills' compare-and-set cancel write for a breakout_v1 row (a copy —
        # tests/test_breakout_v1_entry.py pins it against what the writer sends).
        "order_manager._cancel_breakout_row_if_unchanged: check_fills' breakout cancel write (CAS)",
        """
            UPDATE mi_live_trades SET status = 'cancelled', skip_reason = $3
            WHERE id = $1 AND status = 'order_placed' AND entry_order_id = $2 AND signal_type = $4
            RETURNING id
        """,
    ),
    (
        "breakout_v1_entry._set_unsubmitted_order: the stop re-priced to a new day low, the row re-armed",
        """
            UPDATE mi_live_trades SET status = 'confirmed', entry_order_id = NULL, stop_order_id = NULL,
                   stop_price = $4, hard_stop = $4, entry_shares = $5, position_size = $6,
                   risk_dollars_actual = $7, skip_reason = NULL
            WHERE id = $1 AND status = $2 AND entry_order_id IS NOT DISTINCT FROM $3
              AND signal_type = $8 AND account_mode = $9
            RETURNING id
        """,
    ),
    (
        # His ruling 2026-10-29 (the stop at the fill): the row follows the lowered stop leg (a copy —
        # tests/test_breakout_v1_entry.py pins it against what the writer sends).
        "breakout_v1_entry._record_stop_lowered: the stop lowered to the true low after the fill",
        """
            UPDATE mi_live_trades SET stop_order_id = $2, stop_price = $3, hard_stop = $3, risk_dollars_actual = $4
            WHERE id = $1 AND status = 'filled' AND signal_type = $5 AND account_mode = $6
              AND COALESCE(partial_taken, FALSE) = FALSE AND (stop_price IS NULL OR stop_price >= $3)
            RETURNING id
        """,
    ),
    (
        "trade_stream._process_entry_fill: entry-fill UPDATE (post-T1.1 5-param)",
        # T1.1 refactor 2026-05-17: dropped stop_price + hard_stop from this
        # UPDATE (entry-fill is not the authorized writer; INSERT sets initial
        # value, update_stop owns trail). Param count 6 → 5.
        """
        UPDATE mi_live_trades SET
            status = 'filled',
            entry_price = $2, entry_shares = $3, remaining_shares = $3,
            filled_at = NOW(),
            stop_order_id = COALESCE($4, stop_order_id),
            lowest_price_seen = COALESCE(lowest_price_seen, $5),
            highest_price_seen = COALESCE(highest_price_seen, $5)
        WHERE id = $1
        """,
    ),
    (
        "trade_stream._process_entry_fill: orders UPDATE",
        """
        UPDATE mi_live_orders SET
            status = 'filled', filled_qty = $2, filled_avg_price = $3, filled_at = NOW()
        WHERE alpaca_order_id = $1
        """,
    ),
    (
        "order_manager.finalize_partial_exit",
        """
        UPDATE mi_live_trades SET
            exits = $2::jsonb,
            remaining_shares = $3,
            total_pnl = $4,
            partial_taken = TRUE,
            breakeven_active = TRUE
        WHERE id = $1
        """,
    ),
    (
        # #545 (2026-09-06): price-armed breakeven, flag-only shape (broker stop already
        # at/above entry — nothing replaced). Dark until mi_strategies.breakeven_arm_r is set.
        "order_manager._mark_breakeven_armed: flag-only branch (#545)",
        "UPDATE mi_live_trades SET breakeven_active = TRUE WHERE id = $1",
    ),
    (
        # #728 (2026-11-21): pointer + price after a confirmed-live price-only stop replace.
        "order_manager._mark_stop_replaced: confirmed price-only replace (#728)",
        "UPDATE mi_live_trades SET stop_order_id = $2, stop_price = $3 WHERE id = $1",
    ),
    (
        # #545: the confirmed-live shape — pointer + price + flag in ONE statement.
        "order_manager._mark_breakeven_armed: confirmed-successor branch (#545)",
        """
        UPDATE mi_live_trades SET
            stop_order_id = $2,
            stop_price = $3,
            breakeven_active = TRUE
        WHERE id = $1
        """,
    ),
    (
        "order_manager._finalize_partial_exit_locked: close-at-zero branch (#566)",
        """
        UPDATE mi_live_trades SET
            exits = $2::jsonb,
            remaining_shares = $3,
            total_pnl = $4,
            partial_taken = TRUE,
            breakeven_active = TRUE,
            status = 'closed',
            stop_order_id = NULL,
            closed_at = NOW()
        WHERE id = $1
        """,
    ),
    (
        "order_manager._finalize_stop_fill_locked: partial-qty branch (#566)",
        """
        UPDATE mi_live_trades SET
            exits = $2::jsonb,
            remaining_shares = $3,
            total_pnl = $4,
            stop_order_id = CASE WHEN stop_order_id = $5
                                 THEN NULL ELSE stop_order_id END
        WHERE id = $1
        """,
    ),
    (
        "order_manager._finalize_full_exit_locked: partial-qty branch (#687 b)",
        """
                UPDATE mi_live_trades SET
                    exits = $2::jsonb,
                    remaining_shares = $3,
                    total_pnl = $4
                WHERE id = $1
        """,
    ),
    (
        "order_manager._book_dead_full_exit_leg_locked: dead-sale leg (#687, exits + total_pnl ONLY)",
        """
            UPDATE mi_live_trades SET
                exits = $2::jsonb,
                total_pnl = $3
            WHERE id = $1 AND account_mode = $4
        """,
    ),
    (
        "live_tracker.update_open_positions_live: depth close-below mark (#687 B)",
        """
                    UPDATE mi_live_trades SET
                        hold_days = $2, running_closes = $3::jsonb,
                        depth_sell_pending_on = $4
                    WHERE id = $1
        """,
    ),
    (
        # Breakout v1 PAPER (2026-10-30): the pp exit's write-once day-0 facts (a copy — tests/test_breakout_pp_exit.py
        # pins it against its source). A type-deduction failure here would first fire on the first breakout fill's 16:45.
        "breakout_pp_exit._store_day0_facts: the breakout day's pp facts (write-once)",
        """
            UPDATE mi_live_trades SET breakout_day0_pp = $2::jsonb
            WHERE id = $1 AND breakout_day0_pp IS NULL AND exit_rule = $3 AND account_mode = $4
            RETURNING id
        """,
    ),
    (
        "entry_pipeline.submit_trade_entry: exit-rule stamp (#687 B)",
        "UPDATE mi_live_trades SET exit_rule = $2 WHERE id = $1",
    ),
    (
        "entry_pipeline.submit_trade_entry: setup-version stamp (2026-11-25)",
        "UPDATE mi_live_trades SET setup_version = $2 WHERE id = $1",
    ),
    (
        "order_manager._clear_depth_sell_mark (#687 B)",
        "UPDATE mi_live_trades SET depth_sell_pending_on = NULL WHERE id = $1",
    ),
    (
        "trade_stream._process_stop_fill: partial-qty branch (#566)",
        """
        UPDATE mi_live_trades SET
            status = 'filled', exits = $2::jsonb,
            remaining_shares = $3, total_pnl = $4,
            stop_order_id = NULL
        WHERE id = $1 AND status = 'stop_processing'
        """,
    ),
    (
        "order_manager.track_open_position_extremes",
        """
        UPDATE mi_live_trades SET
            lowest_price_seen = LEAST(COALESCE(lowest_price_seen, $2), $2),
            highest_price_seen = GREATEST(COALESCE(highest_price_seen, $3), $3)
        WHERE id = $1
        """,
    ),
    (
        "live_tracker.morning_stop_refresh: non-partial branch (post-T1.4 4-param)",
        # T1.4 refactor 2026-05-17: dropped stop_price + total_pnl +
        # partial_taken + remaining_shares. update_stop owns stop_price;
        # finalize_* own the others. Kept hold_days + breakeven_active +
        # running_closes (live_tracker domain).
        """
        UPDATE mi_live_trades SET
            hold_days = $2,
            breakeven_active = $3,
            running_closes = $4::jsonb
        WHERE id = $1
        """,
    ),
    (
        "live_tracker.morning_stop_refresh: partial_fired branch (post-T1.2 3-param)",
        # T1.2 refactor 2026-05-17: dropped stop_price from this UPDATE.
        # update_stop() at the same call site is the authorized writer.
        """
        UPDATE mi_live_trades SET
            hold_days = $2,
            running_closes = $3::jsonb
        WHERE id = $1
        """,
    ),
    (
        "live_tracker.sync_positions: remaining_shares overwrite",
        "UPDATE mi_live_trades SET remaining_shares = $2 WHERE id = $1",
    ),
    (
        "live_tracker._full_exit: close with exits",
        """
        UPDATE mi_live_trades SET
            status = 'closed', exits = $2::jsonb,
            remaining_shares = 0, stop_price = NULL,
            total_pnl = $3, hold_days = $4, closed_at = NOW(),
            stop_order_id = NULL
        WHERE id = $1
        """,
    ),
    (
        "db.update_ep_alert_judge_result: atomic judge verdict + grade override (#247)",
        # Not mi_live_trades, but LOAD-BEARING since the 2026-06-10 judge flip:
        # this one statement writes the judge columns AND the authoritative
        # score_tier that alert/entry read. A prepare failure here = every
        # judged alert silently falls back to the floor tier. Imported from
        # db.py (the executing module) — the gate prepares the REAL SQL (#265).
        EP_ALERT_JUDGE_RESULT_UPDATE_SQL,
    ),
    # #312 act step (2026-11-07): the ladder's page / episode writers and the press's decision write.
    # Imported from their owner modules (the executing code); a prepare failure here would surface
    # only on the first real breach night (the page row INSERT) or his first press (the decision
    # UPDATE) — exactly the kind of first-use failure this gate exists to move to deploy time.
    ("ladder_watchdog.page_breaches: the breach page row (two ::jsonb params)", _LADDER_INSERT_PAGE_SQL),
    ("ladder_watchdog.page_breaches: the page marked sent", _LADDER_MARK_PAGE_SENT_SQL),
    ("ladder_watchdog.page_breaches: the breach episode opened", _LADDER_OPEN_EPISODE_INSERT_SQL),
    ("ladder_watchdog.page_breaches / ladder_press: the episode closed", _LADDER_CLOSE_EPISODE_SQL),
    ("ladder_press.handle_ladder_press: the page's decision (demote / no_action / stale)", _LADDER_DECIDE_PAGE_SQL),
    # #312 review (2026-11-07): the nightly read marks a closed episode's undecided pages stale.
    ("ladder_watchdog: a closed episode's undecided pages marked stale", _LADDER_STALE_OPEN_PAGES_SQL),
]


# ── SHADOW / RECORDER WRITERS (added 2026-09-01) ──────────────────────────────────────
#
# WHY THIS SECOND LIST EXISTS. The gate above was scoped to "parameterized UPDATEs on the
# trade-lifecycle hot path" — the shape of the 2026-05-14 CRMD incident. But the BUG CLASS is
# type deduction on ANY parameterized statement, and on 2026-09-01 it recurred in a statement
# the narrow scope did not cover: `mi_universe_floor_shadow`'s INSERT re-used $4/$5/$13/$14/$15
# both as plain column values and inside bare `CASE WHEN ... THEN $n END` arms. Postgres typed
# the CASE arm as `text` against `double precision` elsewhere, asyncpg refused the whole
# executemany batch, and the table sat EMPTY through its first live morning while every tick
# logged a warning nobody was reading. Last night's deploy ran this gate and passed it — the
# statement simply was not in the list.
#
# The lesson is the SCOPE, not the statement: a silent recorder is exactly where this bug hides
# longest, because nothing downstream fails loudly when the write dies. Register a writer here
# when you add one. Statements are IMPORTED from their owner module, never copied — a copy can
# drift from what actually executes, which would make this gate green about the wrong SQL.
SHADOW_WRITER_STATEMENTS: list[tuple[str, str]] = [
    # #594 (2026-11-21): the slot-rank watch's shelf step — records only, runs detached after the
    # entries. Imported from the owner so they cannot go stale. A column or type mismatch here would
    # otherwise show only as shelf columns that stay NULL.
    ("ep_slot_rank_shadow._shelf_step: the shelf columns filled on the watch rows", _SLOT_RANK_SHELF_UPDATE_SQL),
    ("ep_slot_rank_shadow._shelf_step: the board's prior-day daily bars", _SLOT_RANK_SHELF_BARS_SQL),
    (
        "db.insert_universe_floor_shadow_rows: #606 D-1 universe-floor shadow (the 2026-09-01 case)",
        UNIVERSE_FLOOR_SHADOW_INSERT_SQL,
    ),
    (
        "db.upsert_analyst_estimates: #333 analyst-estimates recorder (executemany since 2026-08-31)",
        _ANALYST_EST_UPSERT_SQL,
    ),
    (
        "db.upsert_tv_news_shadow_rows: #210 TradingView news cross-reference shadow "
        "(executemany since 2026-09-06)",
        _TV_NEWS_SHADOW_UPSERT_SQL,
    ),
    (
        # #210 build (2026-10-10): the grade-corpus writer runs INSIDE the 07:00-10:00 ET scan, one
        # INSERT per graded candidate, and is fail-open - so a type-deduction bug here would not
        # raise anywhere: it would leave the table EMPTY (a logged warning per grade) and the
        # TradingView comparison with nothing to diff against. Exactly the silent-recorder case.
        "db.write_grade_corpus: #210 corpus the grade read, one row per graded candidate "
        "(fail-open INSERT in the scan)",
        GRADE_CORPUS_INSERT_SQL,
    ),
    (
        "db.upsert_analyst_estimates_divergence: #333 v4 Finnhub-vs-yfinance divergence "
        "(executemany since 2026-09-03)",
        _ANALYST_EST_DIVERGENCE_UPSERT_SQL,
    ),
    (
        "db.settle_delayed_entry_trigger: delayed-entry lane incumbent settlement",
        _DELAYED_SETTLE_SQL,
    ),
    *(
        (f"db.settle_delayed_entry_trigger_variant[{_sfx}]: #616 ADR-stop variant settlement",
         _sql)
        for _sfx, _sql in sorted(_DELAYED_VARIANT_SETTLE_SQL.items())
    ),
    (
        "db.record_delayed_entry_trigger_day0: #616 day-0 excursion cache",
        _DELAYED_DAY0_SQL,
    ),
    # #794 (2026-12-05): the 0.25xADR retry chain — a SILENT shadow writer; a type-deduction
    # bug here would leave mi_delayed_entry_chain empty with nothing downstream to notice.
    ("db.insert_delayed_entry_chain_attempt: #794 0.25xADR retry-chain attempt",
     DELAYED_CHAIN_INSERT_SQL),
    ("db.settle_delayed_entry_chain_attempt: #794 retry-chain attempt settlement",
     DELAYED_CHAIN_SETTLE_SQL),
    ("db.set_delayed_entry_chain_next: #794 retry-chain end/next stamp",
     DELAYED_CHAIN_NEXT_SQL),
    (
        # #601: the theme-identity record. If this write dies silently, every operator
        # ruling filed under a renamed theme's old name is discarded — the exact defect.
        "db.record_theme_rename: #601 theme rename lineage (operator rulings follow renames)",
        THEME_RENAME_INSERT_SQL,
    ),
    (
        # #482: the live-fill counterfactual recorder's single writer. Two jsonb params bound
        # with explicit ::jsonb casts; a silent failure here would leave the stop/harvest
        # evidence lane empty through its first fills with no downstream error.
        "db.insert_live_fill_counterfactual: #482 stop/harvest counterfactuals beside every MAGNA53 fill",
        LIVE_FILL_CF_INSERT_SQL,
    ),
    (
        # #482 book arms (2026-10-26): the ORIGINAL recorder's fill query gained a `$3::text[]`
        # exclusion (the book rows do not count toward its 12 arms) — the one change that reaches the
        # frozen recorder in prod, and only as SQL; every test mocks the DB. A type or syntax error
        # here would first show at 18:04 that night as a failed run; prepared at deploy instead.
        "db.get_counterfactual_fills: #482 original recorder's fill query (book rows excluded from its count)",
        _COUNTERFACTUAL_FILLS_SQL,
    ),
    (
        "db.get_book_arm_fills: #482 book arms' fill query (fills missing any book row, by name)",
        _BOOK_ARM_FILLS_SQL,
    ),
    (
        # #593: the sustain-reject bracket replay's single writer. An UPSERT (ON CONFLICT
        # DO UPDATE ... WHERE outcome='open') with two jsonb params — a type-deduction bug
        # here would leave the 4R/positive-return evidence this task exists to produce empty
        # through its first run with no downstream error.
        "db.upsert_sustain_reject_replay: #593 CURRENT-era bracket replay on net-declined sustain-reject names",
        SUSTAIN_REJECT_REPLAY_UPSERT_SQL,
    ),
    (
        # #617 Step 2: the gap-floor near-miss replay's single writer. An UPSERT (ON CONFLICT
        # DO UPDATE ... WHERE outcome='open') with two jsonb params, same shape as #593's —
        # a type-deduction bug here would leave the standing recall-debt evidence this task
        # exists to produce empty through its first run with no downstream error.
        "db.upsert_gap_near_miss_replay: #617 Step 2 standing 7-9% gap-floor near-miss replay",
        GAP_NEAR_MISS_REPLAY_UPSERT_SQL,
    ),
    (
        # #651: the judge-named theme recorder's single writer. Nightly, silent, and the
        # only place the judge's proposed group names land — a type bug here would leave
        # the lateness measurement empty with no downstream error.
        "db.insert_judge_named_theme_row: #651 judge-named theme capture (nightly sweep)",
        JUDGE_NAMED_THEME_INSERT_SQL,
    ),
    # #651 scenario pages (2026-12-03): the nightly surface's two new reads (a date-minus-int
    # window and a LAG over daily closes), its page row, and every statement his three buttons
    # run. A prepare failure here would otherwise surface on the first night a judge-named
    # group pages, or on his first tap — first-use failures this gate moves to deploy time.
    ("judge_named_themes: the day's grader news rows (+90d background)", _jn_db.JUDGE_NAMED_NEWS_ROWS_SQL),
    ("judge_named_themes: the day's close-to-close moves", _jn_db.JUDGE_NAMED_DAY_MOVES_SQL),
    ("judge_named_themes: the page row, written before the send", _jn_db.JUDGE_NAMED_PAGE_INSERT_SQL),
    ("judge_named_themes: the page marked sent", _jn_db.JUDGE_NAMED_PAGE_MARK_SENT_SQL),
    ("judge_named_press: the page row locked for a press", _jn_press.PAGE_FOR_UPDATE_SQL),
    ("judge_named_press: the page re-read after the press", _jn_press.PAGE_STATE_SQL),
    ("judge_named_press: names added from a page", _jn_press.PAGE_ADD_DONE_SQL),
    ("judge_named_press: rename request filed from a page", _jn_press.PAGE_RENAME_DONE_SQL),
    ("judge_named_press: sub-theme promoted from a page", _jn_press.PAGE_SUB_DONE_SQL),
    ("judge_named_press: is the nightly pull running", _jn_press.NIGHTLY_RUNNING_SQL),
    ("judge_named_press: the theme's latest row", _jn_press.THEME_LATEST_ROW_SQL),
    ("judge_named_press: a recorded rename edge", _jn_press.RENAME_EDGE_EXISTS_SQL),
    ("judge_named_press: the page's last rename request", _jn_press.PAGE_LAST_REQUEST_STATUS_SQL),
    ("db: his theme rename request filed", _jn_db.THEME_RENAME_REQUEST_INSERT_SQL),
    ("db: a theme rename request closed by the theme run", _jn_db.THEME_RENAME_REQUEST_RESOLVE_SQL),
    ("db: refused rename requests marked reported", _jn_db.THEME_RENAME_REQUEST_REPORTED_SQL),
    ("db: a renamed theme keeps its ecosystem row", _jn_db.THEME_ECOSYSTEM_COPY_SQL),
    (
        # #624: the low-cap lane's scan-tick recorder — a batched INSERT with one jsonb param
        # (blocking_filters) written from a DETACHED task off the ORB-window scan, so a
        # type-deduction failure here would leave the lane empty through its first morning with
        # no downstream error (exactly the #606 shape this gate was built for).
        "db.insert_lowcap_lane_signals: #624 low-cap lane signals at the scan tick",
        LOWCAP_LANE_SIGNAL_INSERT_SQL,
    ),
    (
        # #624: the lane's nightly walker — an UPSERT (ON CONFLICT DO UPDATE ... WHERE
        # outcome='open') with THREE jsonb params (exits, offering_forms, replay_exit_rules).
        "db.upsert_lowcap_lane_replay: #624 low-cap lane CURRENT-era bracket replay",
        LOWCAP_LANE_REPLAY_UPSERT_SQL,
    ),
    (
        # #624 small-cap PAPER lane (2026-10-10): its alerts-table upsert — written from a
        # DETACHED task off the scan tick (one jsonb param, score_breakdown). A type-deduction
        # failure here would leave the lane's table empty and its order step with nothing to read.
        "db.upsert_lowcap_paper_lane_row: #624 small-cap paper lane alerts",
        LOWCAP_PAPER_LANE_UPSERT_SQL,
    ),
    (
        # the lane's judge-result UPDATE (COALESCE shape of EP_ALERT_JUDGE_RESULT_UPDATE_SQL +
        # setup_class; fire_axes TEXT[]) — a dead write would leave every lane tier on the floor.
        "db.update_lowcap_paper_lane_judge_result: #624 small-cap paper lane judge result",
        LOWCAP_PAPER_LANE_JUDGE_UPDATE_SQL,
    ),
    (
        "db.upsert_lowcap_paper_lane_replay: #624 small-cap paper lane replay",
        LOWCAP_PAPER_LANE_REPLAY_UPSERT_SQL,
    ),
    (
        # #321 write-back (2026-09-04): the recovered prior-year YoY beside the extraction row.
        # One jsonb param with an explicit ::jsonb cast. If this write died silently every
        # in-window tick would re-derive "missing" and downgrade — the NSSC 8/24 defect back
        # again with a green deploy; the column is added at boot by initialize_schema.
        "catalyst_metrics_extractor.persist_yoy_recovery: #321 live YoY recovery write-back",
        YOY_RECOVERY_WRITEBACK_SQL,
    ),
    (
        # #486 backfill (2026-09-07): the one-time bounded-read recorder for
        # mi_theme_axis_shadow's 588 pre-instrumentation rows. Four plain params, no jsonb —
        # low risk, but registered for the same reason as every other shadow writer here: a
        # silent failure would leave the backfill claiming success while writing nothing.
        "db.write_theme_axis_shadow_bounded_backfill: #486 bounded-read backfill",
        THEME_AXIS_SHADOW_BOUNDED_BACKFILL_UPDATE_SQL,
    ),
    (
        # Theme-correctness programme Step 4 (THE INSTRUMENT, 2026-09-07): the
        # EOD-unscored writer — the exact #629 shape this list exists for, a silent
        # recorder feeding an analysis step (step 2's null control) that would never
        # notice an empty table. Plain params, no jsonb, but still registered.
        "db.write_unscored_theme_axis_row: theme-correctness Step 4 EOD-unscored recorder",
        EOD_UNSCORED_THEME_AXIS_INSERT_SQL,
    ),
    (
        # #644 (2026-09-11): the weekly theme down-day-resilience recorder — the capture the
        # November forward test (PLAN.md #644) reads instead of reconstructing from closes.
        # An UPSERT (ON CONFLICT (theme_name, week_start) DO UPDATE) with eleven plain params
        # (one TEXT[] cast implicitly by asyncpg, no jsonb) — same silent-recorder shape this
        # list exists for: a dead write here would leave the table empty through its first
        # weeks with no downstream error, and November would have nothing to read.
        "db.write_theme_resilience_weekly_row: #644 weekly theme down-day-resilience recorder",
        THEME_RESILIENCE_WEEKLY_INSERT_SQL,
    ),
    (
        # #471 ADR 0032 Phase 3 (2026-09-12): the ecosystem-proposal writer — three
        # TEXT[] params + a RETURNING id, the exact asyncpg type-deduction shape this
        # list exists for. A dead insert here would make the weekly lane read as
        # "idle" forever (its heartbeat still fires) with no downstream error.
        "db.insert_ecosystem_proposal: #471 ecosystem discovery sighting/proposal writer",
        ECOSYSTEM_PROPOSAL_INSERT_SQL,
    ),
    (
        # #471: the auto-promoted bucket writer (two TEXT[] params, ON CONFLICT DO
        # NOTHING). Runs once per promotion, from the grace sweep.
        "db.insert_dynamic_ecosystem: #471 auto-promoted ecosystem bucket writer",
        ECOSYSTEM_DYNAMIC_INSERT_SQL,
    ),
    (
        # Theme BELONGING (2026-09-13/14, operator-directed bug fix): the list-vs-belonging
        # score record beside every scored EP candidate — an UPSERT with 27 params, four of
        # them ($3, $19-$21) bound TWICE (first/last), every one explicitly cast. This is the
        # evidence the operator reads to judge the fix and the Nascent question; a dead write
        # here would leave the table empty with no downstream error.
        "ep_theme_belonging.record_ep_theme_belonging_shadow: theme belonging list-vs-belonging record",
        EP_THEME_BELONGING_SHADOW_UPSERT_SQL,
    ),
    (
        # #702 P6 (2026-10-17): the Consolidation Breakout forward shadow's four writers. Nightly,
        # SILENT, and the only place the setup's forward record lands - a type-deduction failure
        # (the entry/watch upserts bind jsonb params beside plain ones, the entry upsert carries a
        # conditional DO UPDATE ... WHERE) would leave the tables empty with no downstream error.
        "db.cb_upsert_watch_rows: #702 Consolidation Breakout watch rows (nightly)",
        CB_WATCH_UPSERT_SQL,
    ),
    (
        "db.cb_upsert_entry_rows: #702 Consolidation Breakout entry rows (guarded no_minutes retry)",
        CB_ENTRY_UPSERT_SQL,
    ),
    (
        "db.cb_upsert_exit_rows: #702 Consolidation Breakout exit rows (a mature row is final)",
        CB_EXIT_UPSERT_SQL,
    ),
    (
        "db.cb_upsert_sic_rows: #702 Consolidation Breakout SIC cache",
        CB_SIC_UPSERT_SQL,
    ),
    (
        # Breakout v1 phase 1 (2026-10-29): the nightly list's one writer (a jsonb `gates` param beside plain
        # ones; SILENT on a normal night, so a type-deduction failure would leave the list empty with only a
        # job-failure page), his /bgrade upsert, and the security-type refresh that now stores the fund NAME the
        # single-asset fund rule reads (a dead write there excludes every fund, fail closed, silently).
        "db.bv1_replace_list: breakout v1 nightly list rows",
        BV1_LIST_INSERT_SQL,
    ),
    (
        "db.bv1_upsert_grade: breakout v1 /bgrade grade upsert",
        BV1_GRADE_UPSERT_SQL,
    ),
    (
        # a SELECT, registered because it reads the order_score column the 2026-11-02 rebuild added (the list
        # INSERT above writes it too): a schema without it fails HERE, not on his first bare /bgrade
        "db.bv1_ungraded: bare /bgrade's ungraded names (top 10 by list rank; reads the 2026-11-14 ranking columns)",
        BV1_UNGRADED_SQL,
    ),
    (
        # the same reason: the breakout v1 entry tick's ONE list read (every minute 09:35-15:55 ET) reads order_score
        # since #717 stage 2 (2026-11-07) — a schema without it would fail every tick, not the gate
        "db.bv1_get_list: the breakout v1 entry tick's list read (order_score since stage 2)",
        BV1_LIST_SELECT_SQL,
    ),
    (
        # Breakout rule-variant recorder (2026-11-29): SILENT on a normal night, so a type-deduction failure on its
        # jsonb params (or a schema without its table) would leave the table empty with only a job-failure page.
        "db.bvp_upsert_paths: breakout variant recorder path rows",
        BVP_PATH_UPSERT_SQL,
    ),
    (
        "db.bvp_update_forward: breakout variant recorder forward daily bars",
        BVP_FWD_UPDATE_SQL,
    ),
    (
        "db.bvp_cut_forward: breakout variant recorder path stopped at a split",
        BVP_FWD_CUT_SQL,
    ),
    (
        "db.bvp_get_list_rows: breakout variant recorder's list read (the ranking columns + gates)",
        BVP_LIST_ROWS_SQL,
    ),
    (
        "db.bvp_get_open_paths: breakout variant recorder's open paths",
        BVP_OPEN_PATHS_SQL,
    ),
    (
        "db.bvp_get_paths: breakout variant scorer's read (the weekly review + scripts/breakout_variant_scores.py)",
        BVP_SCORER_SQL,
    ),
    (
        "db.bvp_get_states: breakout variant recorder's read of the rows already written for a list night",
        BVP_STATES_SQL,
    ),
    (
        "db.bvp_get_break_dates: breakout variant scorer's list of recorded breakout days",
        BVP_BREAK_DATES_SQL,
    ),
    (
        # HTF buy-point variant recorder (2026-11-29): SILENT on a normal night, and its two writes merge jsonb
        # (`$3::jsonb || nights`) - a type-deduction failure or a schema without its table would leave the table
        # empty with only a job-failure page.
        "db.hvp_insert_paths: HTF variant recorder's new flag rows",
        HVP_PATH_INSERT_SQL,
    ),
    (
        "db.hvp_update_paths: HTF variant recorder's nightly state (nights merged, daily bars rewritten)",
        HVP_STATE_UPDATE_SQL,
    ),
    (
        "db.hvp_merge_minutes: HTF variant recorder's minute bars, merged by session",
        HVP_MINUTES_MERGE_SQL,
    ),
    (
        "db.hvp_cut: HTF variant recorder path stopped at a split",
        HVP_CUT_SQL,
    ),
    (
        "db.hvp_scan_exists: HTF variant recorder's check that tonight's flag scan wrote rows",
        HVP_SCAN_EXISTS_SQL,
    ),
    (
        "db.hvp_get_flag_rows: HTF variant recorder's read of mi_flag_candidates (every column it names must exist)",
        HVP_FLAG_ROWS_SQL,
    ),
    (
        "db.hvp_get_live_paths: HTF variant recorder's paths still being written",
        HVP_LIVE_PATHS_SQL,
    ),
    (
        "db.hvp_get_keys: HTF variant recorder's existing flag keys",
        HVP_KEYS_SQL,
    ),
    (
        "db.hvp_get_prior_open_keys: HTF variant recorder's check that a new flag was not already open (mi_flag_candidates read)",
        HVP_PRIOR_OPEN_SQL,
    ),
    (
        "db.hvp_get_first_dates: HTF variant scorer's list of nights with a recorded flag",
        HVP_FIRST_DATES_SQL,
    ),
    (
        "db.hvp_get_paths: HTF variant scorer's read (the weekly review + scripts/htf_variant_scores.py)",
        HVP_SCORER_SQL,
    ),
    (
        "db.upsert_security_types_batch: mi_security_types refresh (type, exchange, name)",
        SECURITY_TYPES_UPSERT_SQL,
    ),
    # COT family live alerts (2026-11-15): every parameterized statement of the two jobs, imported from the module
    # that executes them. cot_daily is SILENT on a day with no alert and cot_weekly writes once a week, so a
    # type-deduction failure (the alert row's jsonb `detail` beside 20 plain params) would otherwise first show on
    # the first real alert day.
    ("cot_family.Io.upsert_nets: the CFTC weekly nets cache", _COT_NETS_UPSERT_SQL),
    ("cot_family.Io.store_week: the report week (known_from)", _COT_WEEK_UPSERT_SQL),
    ("cot_family.Io.store_week: the weekly index rows", _COT_INDEX_UPSERT_SQL),
    ("cot_family.Io.mark_week_sent: the weekly message marked sent", _COT_WEEK_SENT_SQL),
    ("cot_family.Io.known_week: the week known before a day (no look-ahead)", _COT_KNOWN_WEEK_SQL),
    ("cot_family.Io.replace_calendar: the forward calendar rows", _COT_CALENDAR_UPSERT_SQL),
    ("cot_family.Io.store_alerts: an alert row (a ::jsonb detail param)", _COT_ALERT_UPSERT_SQL),
    ("cot_family.Io.mark_alerts_sent: alerts marked sent", _COT_ALERTS_SENT_SQL),
    (
        # #314 (2026-10-17): the parabolic-short shadow's one writer - arm / trigger / outcome rows, INSERT
        # ONCE (ON CONFLICT DO NOTHING ... RETURNING id). Nightly inside the 17:15 scan job and fail-open
        # per episode, so a type-deduction failure (a jsonb param beside plain ones) would leave the table
        # EMPTY with only a logged error per episode - the silent-recorder case this gate exists for.
        "db.insert_parabolic_short_shadow_row: #314 parabolic-short shadow arm/trigger/outcome rows",
        PS_SHADOW_INSERT_SQL,
    ),
    (
        # #482 add-on (2026-10-27): the ORB shadow lanes' one INSERT (5-minute rows at 10:00 ET, the
        # first-hour 60-minute rows at 16:50 ET, both ON CONFLICT DO NOTHING ... RETURNING id) and the
        # widest UPDATE the nightly exit step writes (a closing step: two jsonb lists beside the plain
        # columns). Unregistered since 2026-05 — a type-deduction failure would have left the hour
        # lane empty with one logged error per candidate.
        "db.insert_shadow_trade: ORB shadow lanes (5-minute + first-hour) row insert",
        SHADOW_TRADE_INSERT_SQL,
    ),
    (
        "db.update_shadow_trade: ORB shadow lanes' closing exit-step UPDATE shape",
        SHADOW_TRADE_EXIT_STEP_UPDATE_SQL,
    ),
    (
        # a SELECT, registered because it is the one statement the hour lane runs OUTSIDE its
        # per-candidate isolation — a prepare failure would page every night and record nothing
        "shadow_orb_tracker._fetch_hour_lane_candidates: the first-hour lane's population",
        SHADOW_HOUR_LANE_CANDIDATES_SQL,
    ),
]


# EP score 0-100 (2026-11-22): the scale-tag back-fill's statements, DERIVED from db.py's own
# table list (39 = 13 tables x probe + two UPDATEs). They run once at market-agent boot inside a
# per-table try/except, so a statement Postgres rejects would be a logged warning and an
# untagged table — prepared here instead, where it fails the deploy. The columns they name are
# added by initialize_schema at boot, which the deploy runs before this gate.
from agents.market_intelligence.db import ep_score_scale_backfill_statements  # noqa: E402

SHADOW_WRITER_STATEMENTS.extend(ep_score_scale_backfill_statements())

# ...and the module-level statements that READ or WRITE the new `ep_score_scale` column on
# the entry path and its shadows. Before the 0-100 build none of them named a column that
# boot adds; now a schema without it (an execution deploy run before the market-agent boot
# that adds the column) fails HERE instead of at the first 09:31 HIGH read.
from agents.market_intelligence.broker.live_tracker import (  # noqa: E402
    _HIGH_ALERT_SELECT_SQL as _EP_HIGH_ALERT_SELECT_SQL,
)
from agents.market_intelligence.catalyst_tier_shadow import (  # noqa: E402
    _UPSERT_SQL as _CATALYST_TIER_SHADOW_UPSERT_SQL,
)
from agents.market_intelligence.db import (  # noqa: E402
    _DELAYED_WATCH_UPSERT_SQL, _EP_ALERT_ADMISSION_STAMP_SQL, _LOWCAP_PAPER_LANE_HIGHS_SQL,
)
from agents.market_intelligence.ep_slot_rank_shadow import (  # noqa: E402
    _INSERT_SQL as _SLOT_RANK_INSERT_SQL,
)
from agents.market_intelligence.missed_outcomes import (  # noqa: E402
    _MISSED_OUTCOMES_BACKFILL_SQL,
)

SHADOW_WRITER_STATEMENTS.extend([
    ("live_tracker._HIGH_ALERT_SELECT_SQL: the 09:31 HIGH-alert read (names ep_score_scale)",
     _EP_HIGH_ALERT_SELECT_SQL),
    ("db._LOWCAP_PAPER_LANE_HIGHS_SQL: the paper lane's HIGH read (names ep_score_scale)",
     _LOWCAP_PAPER_LANE_HIGHS_SQL),
    ("db._EP_ALERT_ADMISSION_STAMP_SQL: the live-fill admission stamp read (names ep_score_scale)",
     _EP_ALERT_ADMISSION_STAMP_SQL),
    ("db._DELAYED_WATCH_UPSERT_SQL: the delayed-entry watch upsert (writes ep_score_scale)",
     _DELAYED_WATCH_UPSERT_SQL),
    ("ep_slot_rank_shadow._INSERT_SQL: the acting slot-order board snapshot (writes ep_score_scale)",
     _SLOT_RANK_INSERT_SQL),
    ("catalyst_tier_shadow._UPSERT_SQL: the graded-candidate shadow upsert (writes ep_score_scale)",
     _CATALYST_TIER_SHADOW_UPSERT_SQL),
    ("missed_outcomes._MISSED_OUTCOMES_BACKFILL_SQL: the missed-outcomes back-fill (copies the tag)",
     _MISSED_OUTCOMES_BACKFILL_SQL),
])


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print("=== Preflight: DB UPDATE prepare validation ===\n")
    pool = await get_pool()
    failures: list[tuple[str, str]] = []
    async with pool.acquire() as conn:
        # Ensure lazily-created columns exist BEFORE preparing statements that
        # reference them (2026-06-11: rubric_version is added by
        # _ensure_ep_alert_columns on the first insert after boot, but this
        # gate runs at deploy time, before any insert — the prepare failed on
        # a column the code itself creates moments later. Idempotent.)
        from agents.market_intelligence.db import _ensure_ep_alert_columns
        await _ensure_ep_alert_columns(conn)
        for label, sql in (*TRADE_LIFECYCLE_UPDATES, *SHADOW_WRITER_STATEMENTS):
            try:
                stmt = await conn.prepare(sql)
                params = stmt.get_parameters()
                print(f"  ✓ {label}  ({len(params)} params)")
            except Exception as e:
                print(f"  ✗ {label}: {type(e).__name__}: {e}")
                failures.append((label, f"{type(e).__name__}: {e}"))

    if failures:
        print(f"\n=== PREFLIGHT-DB-UPDATES FAILED ({len(failures)}) ===")
        for label, err in failures:
            print(f"  {label}\n    {err}")
        sys.exit(1)

    print(f"\nPREFLIGHT-DB-UPDATES OK — "
          f"{len(TRADE_LIFECYCLE_UPDATES)} trade-lifecycle + "
          f"{len(SHADOW_WRITER_STATEMENTS)} shadow-writer statements prepared cleanly.")


if __name__ == "__main__":
    asyncio.run(main())
