"""
EP (Episodic Pivot) Detector.

Scans pre-market for gap-up stocks and scores them using the MAGNA53 model
(Pradeep Bonde / Kullamägi methodology).

Hard filters (applied BEFORE scoring — stocks that fail never reach the DB or briefing):
- Gap ≥ 8% vs previous close
- Previous close ≥ $5, previous day volume ≥ 50K shares
- Post-open only: relative volume ≥ 2x ADV. Pre-market: only 25K share floor (pre-market vol is structurally tiny vs full-day ADV even on huge news days — gap + catalyst carry the signal)
- Pre-trade quality: ADV dollar volume ≥ $1M, ATR% ≤ 15%, market cap ≥ $500M
  (same check_filters used by backtester/tracker — single source of truth)
- Extension: skip if already up ≥ 50% in last 5 trading days
- Cooldown: skip if this ticker had an EP alert in last 60 days
- No M&A/buyout catalysts

MAGNA53 scoring (0-100):
- Gap magnitude:     20%+ = 25pts, 15%+ = 20pts, 10%+ = 15pts, 8-9% = 10pts
- Catalyst quality:  game-changer = 25pts, strong = 15pts, routine = 0pts
- Relative volume:   5x+ ADV = 15pts, 2-4x = 10pts, 1-2x = 5pts
- Neglect period:    6mo+ base = 15pts, 3mo = 8pts
- Volume conviction: pre-mkt vol ≥90th pct = 5pts, ≥70th = 3pts
- Analyst upgrades:  3+ = 5pts
- Low float:         <50M shares = 5pts
- Market multiplier: Bull regime = 1.2x, Perplexity agreement = 1.2x (stack)

Max raw: 95. A 20%+ game-changer gap scores ≥70 before bonuses.
(⚠ The component list above is the ORIGINAL 2026-03 rubric kept for history —
the acting weights live in `ep_rubric.SCORE_WEIGHTS`, flag-switched per #533.)
Thresholds: separation ON (default) = presented 0-100 scale (1.25 x internal,
since the 2026-11-22 ruling; 1.25x+15 with bar 65 before it), score ≥
`ep_rubric.SEPARATION_BAR` (50) = HIGH, below = skip, no MODERATE band; flag
OFF = legacy raw scale,
≥ ep_threshold (regime 65-80) = HIGH, 50-to-bar = MODERATE, <50 = skip.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import re
import time
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from typing import Any, NamedTuple, Optional

import anthropic
from shared.llm_client import make_async_anthropic

from agents.market_intelligence.collector import et_today
from agents.market_intelligence.collector import (
    get_snapshot_all,
    get_index_history,
    get_fmp_profile,
    get_fmp_earnings,
    get_fmp_news,
    get_alpaca_news,
    is_primary_subject_news,
    search_news_perplexity,
    get_sec_recent_filings,
)
from agents.market_intelligence.constants import SKIP_TICKERS
from agents.market_intelligence.db import insert_ep_alert, get_adv_map, get_latest_regime, get_volume_history, get_volume_history_daily_closes, get_pool, log_ep_scan_candidates, log_audit_event, enqueue_pending_allocation, get_runtime_toggle, LIVE_SOURCE_SQL, latest_complete_score_date, write_grade_corpus
from agents.market_intelligence.backtester.filters import check_filters
from agents.market_intelligence.minute_volume import (
    compute_rvol_at_time,
    MIN_PM_RVOL,
    MIN_SESSION_RVOL,
    MIN_BASELINE_N_FOR_GATE,
    SESSION_START_MIN,
)
from agents.market_intelligence.broker.skip_reasons import (
    FILTER_MCAP_TOO_SMALL,
    FILTER_PM_RVOL_TOO_LOW,
    FILTER_SESSION_RVOL_TOO_LOW,
    FILTER_UNIVERSE_BELOW_GAP_FLOOR,
    FILTER_UNIVERSE_PREV_CLOSE_TOO_LOW,
    FILTER_UNIVERSE_PREV_DAY_ILLIQUID,
)
from agents.market_intelligence.ma_filter import (
    DEAL_FIELD_PROPERTIES, DealAnswer, deal_answer_from_fields, deal_pins_price, is_likely_ma,
)
from agents.market_intelligence.earnings_calendar import is_earnings_day, is_revenue_stage
from shared.llm_models import GROUNDED_GRADE_MODEL
from shared.output_ceilings import max_tokens_for
# MODEL (not JUDGE_MODEL) — #509: the audit trail must record the id that
# ACTUALLY graded the call. grade_holistic()'s default `model=` is bound to
# ep_grade_judge.MODEL (resolver-tracked); shared.llm_models.JUDGE_MODEL is
# only the committed pin the deploy gate checks, and can lag the live value.
from agents.market_intelligence.ep_grade_judge import MODEL as _JUDGE_MODEL_ACTUAL
from agents.market_intelligence.ep_grade_judge import RUBRIC_HASH, RUBRIC_VERSION
from agents.market_intelligence.ep_rubric import (
    SCORE_WEIGHTS, SEPARATION_BAR, SHORTLIST_SIZE, apply_output_scale,
    resolve_conviction_floor, resolve_ep_bar, resolve_moderate_cutline,
    fmt_sub_bar_score, scale_version_for_side,
    resolve_score_weights, tier_points)
# The ONE stage set the theme bonus pays on (2026-09-13 belonging fix) — the list read here
# and the co-movement read in ep_theme_belonging share this name, never two literals.
from agents.market_intelligence.ep_theme_belonging import (
    THEME_BONUS_STAGES, resolve_theme_bonus_input)
from shared.llm_response import is_truncated
from shared.env_flags import env_is_true
from shared.operator_labelled_eps import OPERATOR_LABELLED_EPS
from shared.error_text import safe_err as _safe_err

logger = logging.getLogger(__name__)

# Observe-lane per-day dedup (tiny-cap movers: one audit row per ticker/day).
_tinycap_seen_date = None
_tinycap_seen: set = set()

# Catalyst-grade prompt era (operator directive 2026-06-11 — see
# ep_grade_judge.RUBRIC_VERSION for the scheme). Bump on every signed change
# to the _classify_catalyst_claude prompt; stamped on ep_grade_decision rows.
# v1 = pre-#269. v2 = #269 revenue-over-EPS + sustainable-turnaround. v3 = #269 freshness.
# v4 = #692 (2026-10-02 deal fields + RULE 3 asks the M&A question; 2026-10-03 #692b
# `quality_if_no_deal`, the merit grade used when the opening price releases a news-blocked
# name — operator: "the label doesn't kill it only if the M&A is false").
# v5 = 2026-12-03 (operator "ship"): the MARKET-MOVING NAMED EVENT exception to rule 4 — a named
# policy / industry-wide event the market re-prices a whole industry on grades "strong" for a
# company whose core business is in that industry. Wording = replay V3 byte-for-byte
# (scripts/probes/_mktnews_1203/replay/out_v3.jsonl header `v1_block`). Shipped with the code
# guard `_restore_mna_for_pinned_target` (a signed, price-fixed TARGET keeps 'mna').
CATALYST_GRADE_PROMPT_VERSION = "v5-2026-12-03-market-moving-named-event"

# Hard filters
# MIN_GAP_PCT: 2026-05-17 R2 ship — lifted 8.0 → 10.0 on a 0/8 WIN-RATE read of the 8-10% bucket
# (ADR 0003 §3, N=8). REVERSED 2026-08-19 (operator-ruled): 10.0 → 9.0 — that win-rate read
# predates P3 (docs/roadmap/ep_profitability_program.md, "hunt the tail, not the average") and
# cannot see the tail; on the same excluded band, 337R of R-available sits below the line vs 174R
# in today's entire pool. See docs/setups/magna53_ep.md change log, 2026-08-19 entry, and
# docs/decisions/0003-ep-selectivity-overhaul.md's superseded-note. Env override available via
# EP_MIN_GAP_PCT for fast rollback without redeploy.
_MIN_GAP_PCT_DEFAULT = 9.0
MIN_GAP_PCT = float(os.environ.get("EP_MIN_GAP_PCT", _MIN_GAP_PCT_DEFAULT))

# #489 hybrid real-time detection (Alpaca SIP Pass-2). Master flag: when ON, Pass-1 admits at the
# (lower) superset so fast movers whose ~15-min-DELAYED Polygon gap is still <9% survive to the
# real-time Alpaca confirm, then the REAL 9% MIN_GAP_PCT floor is re-applied on the rt gap. The
# gap_pct AUTHORITY is the separate `ep_rt_gap_authoritative` runtime toggle (default off = shadow:
# rt logged alongside, delayed still decides). All OFF (default) = byte-identical to today.
EP_RT_PASS2_ENABLED = env_is_true("EP_RT_PASS2_ENABLED")
EP_PASS1_SUPERSET_GAP_PCT = float(os.environ.get("EP_PASS1_SUPERSET_GAP_PCT", 5.0))
# #489 real-time MISS watchdog (observability, ALERT-ONLY — never changes what we enter): each in-window
# tick it checks the full RT universe live and LOUD-Telegrams any 9% crosser the ~15-min-delayed screen
# missed. It is the #490 Pass-0 fetch in observe mode (doubles as the full-cutover shadow). Default on
# when the RT infra (EP_RT_PASS2_ENABLED) is on; own kill switch.
EP_RT_MISS_WATCHDOG_ENABLED = env_is_true("EP_RT_MISS_WATCHDOG_ENABLED", default=True)

# ── #490 FULL real-time detection — RT-1 dark build (design signed 2026-07-24,
# docs/analysis/490_full_realtime_design_2026-07-25.md). Master flag OFF (deploy default) =
# byte-identical to the #489 hybrid: Pass-0 never fetches, no overlay, no volume shadow.
# When ON: overlay real-time Alpaca SIP prices on the full ~3,325-ticker RT universe every
# scan tick. gap AUTHORITY stays the separate `ep_rt_universe_authoritative` runtime toggle
# (mi_safeguard_state, ~60s, no deploy — default off = shadow: rt logged + catch events only,
# delayed still decides). Volume authority is `ep_rt_volume_authoritative` (own toggle, §6.1,
# flipped ≥3 market days after the gap per the cutover ladder). Rollback rungs R1-R5: §8.
EP_RT_UNIVERSE_ENABLED = env_is_true("EP_RT_UNIVERSE_ENABLED")
EP_RT_UNIVERSE_CONCURRENCY = int(os.environ.get("EP_RT_UNIVERSE_CONCURRENCY", "1"))
EP_RT_UNIVERSE_TIMEOUT_S = float(os.environ.get("EP_RT_UNIVERSE_TIMEOUT_S", "15"))
# §3 tick-quality guard thresholds (Q1-Q4) — env-tunable, rejections LOUD
# (`ep_rt_tick_quality_reject` + reason enum; the C1 silent-clamp lesson mechanized).
# #490 SUSTAIN rule (operator-signed 2026-08-02, N=3). A price level that holds across N
# consecutive minutes is a LEVEL; a level touched in one minute and gone is a PRINT. Same reasoning
# as the Q3 print-corroboration guard, one level up: Q3 asks "is this print real", this asks "is this
# LEVEL real". Evidence + the overfitting caveat the operator raised himself:
# docs/analysis/490_change_proposal_sustain_rule_2026-08-02.md.
# BACKWARD-looking only — a forward wait would push detection past the 09:45 ORB cutoff and recreate
# the very miss #490 exists to remove.
EP_RT_SUSTAIN_BARS = int(os.environ.get("EP_RT_SUSTAIN_BARS", "3"))
EP_RT_SUSTAIN_LOOKBACK_MIN = int(os.environ.get("EP_RT_SUSTAIN_LOOKBACK_MIN", "15"))
EP_RT_QBAND_PCT = float(os.environ.get("EP_RT_QBAND_PCT", "0.5"))                       # Q1 NBBO band width
EP_RT_QUOTE_MAX_AGE_PREOPEN_S = float(os.environ.get("EP_RT_QUOTE_MAX_AGE_PREOPEN_S", "300"))  # Q2 pre-open
EP_RT_QUOTE_MAX_AGE_RTH_S = float(os.environ.get("EP_RT_QUOTE_MAX_AGE_RTH_S", "30"))    # Q2 RTH
EP_RT_BAR_MAX_AGE_S = float(os.environ.get("EP_RT_BAR_MAX_AGE_S", "600"))               # Q3 bar age ≤ 10 min
EP_RT_INSANE_GAP_PCT = float(os.environ.get("EP_RT_INSANE_GAP_PCT", "200"))             # Q4 absolute insanity bound
EP_RT_HALT_TRADE_AGE_S = float(os.environ.get("EP_RT_HALT_TRADE_AGE_S", "90"))          # §4 halt-suspect trade age


def _pass1_gap_floor() -> float:
    """The Pass-1 (delayed universe screen) gap floor: the lower superset when the hybrid is on,
    else the real MIN_GAP_PCT. The superset only WIDENS Pass-1; the authoritative 9% floor is
    always re-applied to the decided gap in Pass 2 (`_apply_realtime_pass2`), so it can never leak."""
    return EP_PASS1_SUPERSET_GAP_PCT if EP_RT_PASS2_ENABLED else MIN_GAP_PCT


# #605 decision-vector capture (2026-08-29): the FIXED capture floor. Every name whose gap sits in
# [EP_CAPTURE_GAP_FLOOR, acting admission floor) gets a scan_log ROW (filter:universe_below_gap_floor,
# full decision vector as of that stage) — RECORD ONLY: it is never graded, scored, alerted, or
# entered, and the admission floor itself is untouched (THE LINE). WHY FIXED, not derived from
# MIN_GAP_PCT: deriving it re-creates the floor-censorship class this exists to end — June+July 2026
# logged ZERO rows in the 9-10% band because MIN_GAP_PCT was 10.0 then, so the 08-19 floor change
# could not be evaluated on our own history. 5.0 matches EP_PASS1_SUPERSET_GAP_PCT (the hybrid
# already screens at 5%), so the captured band is identical whether the hybrid is on or off.
# tests/test_605_decision_vector_capture.py pins EP_CAPTURE_GAP_FLOOR <= every acting admission
# floor — an operator floor change below 5% must move this in the same commit.
EP_CAPTURE_GAP_FLOOR = float(os.environ.get("EP_CAPTURE_GAP_FLOOR", "5.0"))
MIN_PREMARKET_SHARES = 25_000  # Absolute minimum — filters micro-float noise
MIN_PREV_CLOSE = 5.0           # Skip sub-$5 stocks — noise, not EPs
MAX_TICKER_LEN = 5             # Skip warrants/units (long symbols like ABCDW)
MIN_PREV_DAY_VOLUME = 50_000   # Skip illiquid stocks — stale quotes create phantom gaps


def _universe_floor_skip(
    ticker: str, prev_close: float, prev_volume: float, current_price: float | None,
) -> dict | None:
    """#570 (2026-08-22): visibility for the two silent D-1 universe floors (MIN_PREV_CLOSE,
    MIN_PREV_DAY_VOLUME) inside run_ep_scan's snapshot loop — previously the ONLY exclusions
    in the whole EP pipeline that left no row anywhere (docs/analysis/silent_universe_floors_570_
    2026-08-22.md). VALUES UNCHANGED — this only makes the rejection visible (P1: a false
    exclusion is invisible while a false inclusion is a visible loss).

    Returns a scan_log-ready dict {ticker, gap_pct, prev_close, filter_reason} if `ticker` fails
    one of the two floors AND its live gap clears today's Pass-1 gap floor — i.e. it was a real
    would-be candidate, not universe noise. Logging unconditionally would flood scan_log with the
    entire sub-$5/illiquid market every 5-minute tick regardless of whether it ever gapped — the
    same reasoning the P2.0b unclassified fail-safe above already applies (aggregate-count only,
    no per-ticker row). Gating on the SAME `_pass1_gap_floor()` real candidates are admitted
    through keeps this row's meaning exact: "the only thing standing between this ticker and a
    real scan candidate was a D-1 universe floor."

    Returns None when neither floor is failed, or when the gap can't be assessed (no current
    price — data availability, not policy) or doesn't clear the floor. Pure / no I/O — callable
    in isolation for tests.
    """
    gap_pct = (
        (current_price - prev_close) / prev_close * 100
        if current_price and prev_close else None
    )
    if gap_pct is None or gap_pct < _pass1_gap_floor():
        return None
    if not prev_close or prev_close < MIN_PREV_CLOSE:
        reason = (
            f"{FILTER_UNIVERSE_PREV_CLOSE_TOO_LOW}: prior close ${prev_close:.2f} "
            f"< ${MIN_PREV_CLOSE:.2f} floor"
        )
    elif prev_volume < MIN_PREV_DAY_VOLUME:
        reason = (
            f"{FILTER_UNIVERSE_PREV_DAY_ILLIQUID}: prior-day volume "
            f"{prev_volume:,.0f} < {MIN_PREV_DAY_VOLUME:,.0f} shares floor"
        )
    else:
        return None
    return {
        "ticker": ticker, "gap_pct": gap_pct, "prev_close": prev_close,
        "filter_reason": reason,
        # #605: the gate's compared values as COLUMNS (previously only inside the
        # reason string) + the funnel stage tag.
        "prev_day_volume": prev_volume, "current_price": current_price,
        "reject_stage": "universe_floor",
    }


# Auto-disqualifiers (hard filters — applied before scoring)
MAX_EXTENSION_PCT = 50.0   # Skip if already up 50%+ in last 5 trading days before the gap
# 2026-08-29: 75.0 -> 50.0, OPERATOR-SIGNED — REVERTING the 08-22 loosening, whose evidence was
# corrupt. That change rested on "5 names that ran >=50% (2 doublers) against 1 loser" drawn from
# mi_ep_missed_outcomes, which #595 showed was crediting names whose PRE-MARKET spike faded before
# the open — days that were never tradeable setups at all.
#
# Re-run on corrected data (docs/analysis/577_extension_cap_recheck_2026-08-29.md): the band's
# claimed winners fall 21 -> 12, and only 3 of those 12 are even inside 50-75 (the other nine had
# run 128%-2,264% and are still blocked at 75). Replayed through the LIVE bracket on minute bars
# fetched from Alpaca — entry = stop-buy at the 9:30 bar's high, stop = that bar's low, walked in
# sequence — the band returned -1.00R on 15 of 15. Zero winners.
#
# ⚠ THE CAP IS NOT THE BINDING CONSTRAINT — THE STOP IS. Five names in that band ran 2.9R to
# 15.2R (AKTX +15.2R) and every one still paid -1R, because the 9:30 bar's low was taken out
# first. Reverting stops us paying -1R to discover that; it does not make the cohort tradeable.
# The lever is bracket geometry (#482), not admission. Do not re-litigate this constant as if it
# were the problem.
#
# 🔭 RE-OPEN THIS on either trigger (operator 2026-08-29: "we'll review this again in future when
# we have more samples; also if/when we miss a real strong EP because of this"):
#   (a) the 50-75 band accrues materially more than 15 scoreable names, or
#   (b) ANY single name blocked by this gate turns out to be a real strong EP we wanted.
# Both are watched by health_checks._extension_cap_revisit_watch, which surfaces (b) per-name.
# SSoT + change log: docs/setups/magna53_ep.md.
# How many candidates get ADV backfilled + rank-21..50 probe telemetry after the
# shortlist sort — a wider, cheaper slice than the graded cohort. Shapes TELEMETRY
# BREADTH only, not the traded cohort (the graded cap is ep_rubric.SHORTLIST_SIZE,
# which IS cohort-shaping and is registered in scripts/gate_provenance_registry.py;
# this one deliberately is not — that asymmetry is intentional, not an omission).
# Named 2026-08-22, replacing the bare `50` at the backfill slice.
ADV_BACKFILL_LIMIT = 50

EP_COOLDOWN_DAYS = 60       # Skip if this ticker had an EP alert in last 60 days
# #170 shadow (2026-06-01): a cooldown-suppressed candidate that gapped hard
# >= this many days after its prior alert is likely a RE-SETUP (the prior EP has
# played out), not a re-fire — backward-check 2026-06-01 showed these ran ~2x
# the alerted cohort. Telemetry-only for now (cooldown_resetup_admit_shadow);
# live admission gated on realized-R per CHANGE_PROCESS (#170).
EP_COOLDOWN_RESETUP_MIN_DAYS = 10


def _is_cooldown_resetup(gap_pct: float, days_since_prior_alert: int | None,
                         min_days: int = EP_COOLDOWN_RESETUP_MIN_DAYS) -> bool:
    """#170 telemetry classifier: True if a cooldown-suppressed candidate looks
    like a RE-SETUP rather than a still-extended re-fire — a hard gap (>=15%)
    far enough (>= min_days) after the prior alert that the prior EP has played
    out. Shadow-only; does NOT change suppression."""
    return (
        days_since_prior_alert is not None
        and days_since_prior_alert >= min_days
        and gap_pct >= 15.0
    )


# Leveraged/inverse ETFs and broad ETFs — never real EPs
_SKIP_TICKERS = SKIP_TICKERS

# Catalyst cache — FMP + Claude + Perplexity results for today.
# A stock oscillating near the 15% conviction threshold (e.g. BE at 13-15%)
# gets re-scored every 5 min. The catalyst doesn't change; skip the API calls.
# filters_cleared (S6/#405, 2026-07-03): True once the ticker has passed the
# 3 post-grade filters (M&A / routine-catalyst / pm-shares floor) — the cache
# now stores a grade THE MOMENT IT COMPLETES, even for filter-failing tickers,
# so they never trigger a full LLM re-grade on a later tick. See
# `_post_grade_filters` — it re-runs the (time-sensitive) filters against the
# cached grade fields every tick with zero LLM calls.
# Resets automatically when the calendar date changes.
# The classify-failure sentinel (7/4 review F4): PROSE-COUPLED control flow —
# the producer (_classify_catalyst_claude's failure return) and BOTH #347 checks
# (the flip's APOG fallback + the repoll validity gate) key off this literal.
# Reword ONLY here.
_CLASSIFY_FAIL_SENTINEL = "Classification failed"


class CachedGrade(NamedTuple):
    """Catalyst-cache value shape (simplify GROUP 1, 2026-07-03) — was a
    positional 6-tuple; named fields + `_replace()` for the single-field
    updates at the earnings-boost / downgrade call sites. Zero behavior
    change from the prior tuple (still a tuple; positional access/unpack
    still works, but every write site now uses named fields or `_replace`)."""
    catalyst_quality: str
    confidence_multiplier: float
    news_summary: str
    claude_analysis: "str | None"
    pplx_quality: "str | None"
    filters_cleared: bool
    # 7/4 review (Finding-2): the grade-time corpus rides the cache so a
    # cached-path-fired alert no longer inserts grounded_text=NULL (15/43 of
    # 30d alerts had an empty corpus — the judge graded them blind and the
    # #367 attribution read was contaminated). Default None keeps every
    # existing positional construction/_replace valid.
    grounded_text: "str | None" = None
    # #405 Part-1 (7/9): has_direct_source rides the cache so a cached-path re-grade PRESERVES
    # the display flag. Was dropped (the cached path left `_has_direct_source=None` → the
    # catalyst discovery line was kept as the safe default even when the grade rested on a
    # direct source; #317/#405-P2 suppress-on-direct-source). Same corpus across a quality
    # re-grade, so `_replace` on other fields preserves it. Default None = flag absent (safe).
    has_direct_source: "bool | None" = None
    # #692 (2026-10-02): the grader's own answer to the M&A question (role / status /
    # consideration / counterparty) rides the cache so every later tick's `_post_grade_filters`
    # re-run decides on the SAME answer the grade gave. None = UNANSWERED (grade failed, or a
    # cache entry from before #692) — distinct from DealAnswer(role="none") = answered, no deal.
    deal_answer: "DealAnswer | None" = None
    # #692b (2026-10-03): the grader's merit grade "as if the deal were not real", used when the
    # 09:35 open-window read RELEASES a news-blocked name. None = not given → a release keeps
    # 'mna' (fail safe: 0 catalyst points, cannot reach HIGH).
    quality_if_no_deal: "str | None" = None
    # #692b: set once the 09:35 read released this name and the raw grade above was re-scored
    # with `quality_if_no_deal` — every later tick (and the judge) reads the same fact.
    mna_released_on_price: bool = False


_catalyst_cache: dict[str, CachedGrade] = {}
_catalyst_cache_date: "date | None" = None


# Prose-mismatch downgrade markers (#72, 2026-05-11). When the catalyst
# classifier returns "strong" but the prose explicitly says "no catalyst" or
# "no fresh news", the classifier is over-weighting volume/gap features
# against hedged news. MRAM 5/11 was the motivating case (-$2200 compound
# loss). Only fires when earnings backstop did NOT fire — MNDY 5/11 had
# the same prose pattern but was earnings day, the boost correctly graded
# it strong, downgrade must not fight the boost.
from agents.market_intelligence.prose_markers import NEGATIVE_CATALYST_MARKERS_BASE

# EP downgrade fires on the shared base plus the EP-specific shorter form
# "no specific news" (catches summaries that don't include " or catalyst" tail).
_PROSE_NEGATIVE_MARKERS = NEGATIVE_CATALYST_MARKERS_BASE + (
    "no specific news",
)

# Per-day audit dedupe: keys (ticker, date, event_type). EP scan runs every 5 min
# from 7:00–10:00 ET (~36 ticks); without dedup, the same ticker emits ~36 rows
# of `earnings_override_no_match` / `tape_conviction_shadow` per day.
_audit_dedupe: set[tuple[str, "date", str]] = set()
_audit_dedupe_date: "date | None" = None

def _audit_dedupe_check(ticker: str, scan_date: "date", event: str) -> bool:
    """Returns True if (ticker, date, event) hasn't been logged this session.

    In-memory only — wiped on container restart. Use the DB-backed
    `_should_log_catalyst_earnings_event_today` for events that must
    survive restarts (the catalyst-earnings family is restart-sensitive
    because _catalyst_cache also gets wiped).
    """
    global _audit_dedupe, _audit_dedupe_date
    if _audit_dedupe_date != scan_date:
        _audit_dedupe.clear()
        _audit_dedupe_date = scan_date
    key = (ticker, scan_date, event)
    if key in _audit_dedupe:
        return False
    _audit_dedupe.add(key)
    return True


# Heuristic: does Claude's analysis text describe an earnings catalyst?
# Used as a textual fallback when yfinance earnings_dates / forward calendar
# don't surface today (CRSR 2026-05-27 — clean Q1 numbers in Claude prose,
# but yfinance no_match → extraction never ran → no rubric). Catches the
# "ingest lag" class the AGYS hotfix was designed for, one layer earlier.
_EARNINGS_TEXT_SIGNAL_RE = re.compile(
    r"\b(?:"
    r"reported\s+(?:Q[1-4]|first[- ]quarter|second[- ]quarter|third[- ]quarter|fourth[- ]quarter|quarterly|annual|full[- ]year)"
    r"|Q[1-4]\s+(?:20\d{2}|FY\d{2,4})\s+earnings"
    r"|(?:beat|missed|matched)\s+(?:consensus|estimates|analyst\s+estimates)"
    r"|revenue\s+(?:of\s+)?\$[\d.]+\s*[BMK]"
    r"|EPS\s+of\s+\$[\d.]+"
    r"|earnings\s+(?:release|report|results)"
    r")\b",
    re.IGNORECASE,
)


# 2026-09-05 (#448, operator-directed: "we should know if it's earnings on the day or not,
# if not, we shouldn't look at any earnings data and focus on news").
# The signal regex above has no notion of negation, so a sentence saying there was NO
# earnings release matched it. BFLY 2026-06-18 is the case: our own stored analysis read
# "No new earnings release, FDA decision, major contract, or 8-K filing has been identified
# as the trigger" — and `earnings release` matched. That pulled a PARTNERSHIP catalyst into
# the earnings rubric path, where it was then downgraded strong->routine on
# `news_corpus_sparse_no_q_rev` for lacking quarterly revenue it never could have had.
# He has called BFLY an EP twice (2026-06-19 hard label, again 2026-09-05).
_EARNINGS_NEGATION_RE = re.compile(
    r"\b(?:no|not|never|without|absent|lack(?:s|ing|ed)?\s+(?:of\s+)?|"
    r"isn't|wasn't|aren't|weren't|didn't|doesn't|hasn't|haven't|"
    r"nothing|none|neither|nor|failed\s+to|yet\s+to)\b",
    re.IGNORECASE,
)
# How far back to look for a negator. Long enough for "No new earnings release" and
# "absent any earnings results"; short enough that an unrelated "not" in the previous
# clause does not suppress a real signal.
_EARNINGS_NEGATION_WINDOW = 40


def _claude_text_signals_earnings(claude_analysis: str | None) -> bool:
    """Does Claude's analysis text describe an earnings catalyst?

    A NEGATED mention does not. Every match is checked against a short lookbehind for a
    negator, and a negated match is skipped rather than accepted — so the function means
    what its name says. If every match in the text is negated, the answer is False and the
    name never enters the earnings path.
    """
    if not claude_analysis:
        return False
    for m in _EARNINGS_TEXT_SIGNAL_RE.finditer(claude_analysis):
        window = claude_analysis[max(0, m.start() - _EARNINGS_NEGATION_WINDOW):m.start()]
        if _EARNINGS_NEGATION_RE.search(window):
            continue  # "No new earnings release ..." — not an earnings catalyst
        return True
    return False


def _rubric_axis_scores(rubric_result: dict) -> dict:
    """The six axis scores as BOTH rubric audit rows record them: a1..a6, None = not scored.

    `score_ticker` returns them flat (`a1_score`..`a6_score`), never as one dict. The pass row
    once read a dict that does not exist and stored {} on all 74 rows (2026-09-05 to 12-28)
    while the downgrade row was right, so the two rows share this. Telemetry only.
    """
    return {f"a{i}": rubric_result.get(f"a{i}_score") for i in range(1, 7)}


def _should_apply_yoy_carveout(extracted: dict) -> bool:
    """Carve-out predicate (2026-05-28): when the only downgrade reason is
    missing YoY but the extraction captured a positive beat + a directional
    guidance signal with high/medium confidence, the LLM grade is more
    trustworthy than the safety net.

    Returns True iff downgrade should be SKIPPED. See
    `docs/setups/catalyst_rubric.md` 2026-05-28 entry for full spec + evidence.
    """
    qr = extracted.get("q_revenue_usd") or {}
    gc = extracted.get("guidance_change") or {}
    beat = qr.get("beat_vs_est_pct")
    g_dir = gc.get("direction")
    g_conf = gc.get("confidence")
    return (
        isinstance(beat, (int, float)) and beat > 0
        and g_dir in ("raised", "initiated", "reaffirmed")
        and g_conf in ("high", "medium")
    )


def _persisted_yoy_recovery(extracted: dict) -> "dict | None":
    """The #321 write-back (2026-09-04): the prior-year YoY recovered on an EARLIER tick today,
    carried by lookup_cached_metrics under `_yoy_recovered` (or set on this tick's dict right
    after a fetch). Shape-checked — a dict with a numeric yoy_pct — else None. Reading it is a dict
    lookup with no latency, which is why it is honoured inside the 9:30-9:45 ORB window where the
    FETCH is (rightly) off: NSSC 8/24 was recovered +10.1% at 07:25 and re-derived "missing" at
    09:30:07 because nothing carried the answer across ticks."""
    rec = (extracted or {}).get("_yoy_recovered")
    if isinstance(rec, dict) and isinstance(rec.get("yoy_pct"), (int, float)):
        return rec
    return None


# In-window BACKGROUND #321 fetch (2026-09-04; operator toggle `live_yoy_recovery_inwindow`,
# default OFF). A name first seen at/after 9:30 (BE 8/12 09:30:42, GPRK 8/31 09:40:37) has no
# earlier answer to read, and the fetch is off in-window for latency. Instead of the calendar
# pre-fetch the review floated (it cannot compute anything ahead of time — fiscal_period and the
# current-quarter value only exist after the in-window extraction — and would spend hundreds of
# speculative yfinance calls pre-open, with 429 risk to the 07:00-09:30 scan), start the SAME
# fetch detached and never await it: the write-back lands for the next 5-min tick, which reads
# it through _persisted_yoy_recovery. BE would have had its number by the 09:35 tick.
_yoy_bg_tasks: set = set()                 # strong refs — a bare create_task can be GC'd mid-flight
_yoy_bg_started: set[str] = set()          # per-ticker dedup: ONE background fetch per name per day
_yoy_bg_started_date: "date | None" = None
_yoy_bg_semaphore: "asyncio.Semaphore | None" = None
_YOY_BG_CONCURRENCY = 2                    # the default executor is shared with the scan's own yfinance calls
_YOY_BG_TIMEOUT_S = 20                     # nothing on the scan path waits on this

# The post-scan advisory block (catalyst_type + judge shadow, run_ep_scan's tail) runs under ONE
# wait_for ceiling. Values UNCHANGED from the literals they replace (W2c, #243): 25s keeps the
# advisory-only path from delaying a HIGH alert against the 9:45 ORB cutoff; 110s gives a
# LOAD-BEARING judge (toggle ON) room for ≈4 _JUDGE_SEMAPHORE(3) waves × its own 25s timeout.
# Hoisted 2026-10-03 (#663) ONLY so a test can shrink the ceiling and drive the REAL
# wait_for → cancel → TimeoutError path, which is what dropped `setup_class` in CI on
# 2026-09-14 — a 26-second sleep in the suite is not a test anyone runs.
_POST_SCAN_CEILING_SHADOW_S = 25
_POST_SCAN_CEILING_AUTHORITY_S = 110


def _spawn_yoy_recovery_background(ticker: str, alert_date: "date", fiscal_period: "str | None",
                                   value: "float | None") -> bool:
    """Start the detached in-window fetch. True when a task was started (False = no inputs, or
    already started for this ticker today). The scan path returns immediately."""
    global _yoy_bg_started_date
    if not fiscal_period or not value:
        return False
    if _yoy_bg_started_date != alert_date:
        _yoy_bg_started.clear()
        _yoy_bg_started_date = alert_date
    if ticker in _yoy_bg_started:
        return False
    _yoy_bg_started.add(ticker)

    async def _run() -> None:
        global _yoy_bg_semaphore
        if _yoy_bg_semaphore is None:
            _yoy_bg_semaphore = asyncio.Semaphore(_YOY_BG_CONCURRENCY)
        try:
            from agents.market_intelligence.fundamentals import compute_yoy_from_prior_year
            from agents.market_intelligence.catalyst_metrics_extractor import persist_yoy_recovery
            async with _yoy_bg_semaphore:
                rec = await asyncio.wait_for(
                    compute_yoy_from_prior_year(ticker, fiscal_period, value, alert_date=alert_date),
                    timeout=_YOY_BG_TIMEOUT_S)
            if rec is None:
                logger.info(f"{ticker}: in-window background YoY recovery found no prior-year comparable")
                return
            ok = await persist_yoy_recovery(ticker, alert_date, rec)
            logger.info(f"{ticker}: in-window background YoY recovery {rec['yoy_pct']:+.1f}% "
                        f"({'written back' if ok else 'NOT written back'}) — the next tick applies it")
        except Exception as e:  # loud-ok: logged; a failed background fetch leaves today's conservative downgrade in place
            logger.warning(f"{ticker}: in-window background YoY recovery failed: {e}")

    task = asyncio.get_running_loop().create_task(_run())
    _yoy_bg_tasks.add(task)
    task.add_done_callback(_yoy_bg_tasks.discard)
    return True


async def _revenue_weak_downgrade_logged_today(ticker: str) -> bool:
    """Returns True iff a `catalyst_earnings_revenue_weak_downgrade` audit
    row exists for `ticker` on the current ET trading day. Fail-open: any
    DB error returns False so the caller does NOT skip the override — that
    preserves the original news-ingest-lag tolerance.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT 1 FROM mi_audit_log
                WHERE event_type = 'catalyst_earnings_revenue_weak_downgrade'
                  AND summary LIKE $1
                  AND (created_at AT TIME ZONE 'America/New_York')::date
                      = (NOW() AT TIME ZONE 'America/New_York')::date
                LIMIT 1
                """,
                f"{ticker}:%",
            )
            return row is not None
    except Exception as e:
        logger.debug(f"earnings_override downgrade-check failed: {e}")
        return False


def _is_operator_real_ep(ticker: str) -> bool:
    """A stock he has called a real EP. Only these get a per-ticker downgrade / extraction ping (alert
    noise row 5, 2027-01-01); every other name is listed by the 10:10 ET digest. Matched on ticker: the
    list's dates are past EP days, and the ping is about the next time that stock is graded."""
    return any(ep.ticker == ticker for ep in OPERATOR_LABELLED_EPS)


def _past_downgrade_digest() -> bool:
    """True when today's 10:10 ET digest can no longer list this downgrade (a scan run by hand later,
    e.g. after the 10:05 watchdog page, or on a weekend): the per-ticker ping is then the only notice."""
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("America/New_York"))
    return now.weekday() >= 5 or (now.hour, now.minute) >= (10, 10)  # recovery-clock-ok: asks whether TODAY'S real 10:10 digest is still to come; no date is recorded


_REAL_EP_PAGED_EVENT = "real_ep_extraction_page_sent"


async def _real_ep_extraction_paged_today(ticker: str) -> bool:
    """True once today's extraction-failed ping for `ticker` was DELIVERED (a failed extraction is not
    cached, so it repeats every tick). Fail-open: a read error sends."""
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT 1 FROM mi_audit_log
                WHERE event_type = $1 AND summary = $2
                  AND (created_at AT TIME ZONE 'America/New_York')::date
                      = (NOW() AT TIME ZONE 'America/New_York')::date
                LIMIT 1
                """,
                _REAL_EP_PAGED_EVENT, ticker,
            )
        return row is not None
    except Exception as e:  # loud-ok: fail-open by design, the send still happens
        logger.warning(f"{ticker}: extraction-ping dedup read failed ({e}) — sending")
        return False


async def _prose_downgrade_telegram_already_sent(ticker: str) -> bool:
    """True iff today's #72 prose-downgrade Telegram for `ticker` has already gone out.

    WOLF 2026-12-17: the lattice reversed the downgrade every tick (raw routine, acting
    strong), which re-opened the `catalyst_quality == "strong"` gate, so the same message
    went out 7 times (09:10..09:35 ET). The audit row is written BEFORE the send, so more
    than one row for the ticker today means an earlier tick already sent it. DB-backed so a
    restart does not resend. Fail-open (False → send): a missed dedup costs one duplicate,
    a wrong True would hide the only notice.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            n = await conn.fetchval(
                """
                SELECT COUNT(*) FROM mi_audit_log
                WHERE event_type = 'catalyst_prose_mismatch_downgrade'
                  AND summary LIKE $1
                  AND (created_at AT TIME ZONE 'America/New_York')::date
                      = (NOW() AT TIME ZONE 'America/New_York')::date
                """,
                f"{ticker}:%",
            )
            return (n or 0) > 1
    except Exception as e:  # loud-ok: fail-open by design, the send still happens
        logger.warning(f"{ticker}: prose-downgrade send dedup read failed ({e}) — sending")
        return False


async def _should_log_catalyst_earnings_event_today(event_type: str, ticker: str) -> bool:
    """DB-backed dedup for catalyst_earnings_* family. Returns True iff no
    prior row exists for (event_type, ticker) on the current ET trading day.

    Why DB-backed instead of `_audit_dedupe_check`: the in-memory dedup is
    wiped on container restart, but _catalyst_cache is ALSO wiped, so the
    boost block re-fires on the first scan tick after each restart. 2026-05-26
    had 3 restarts and JOYY/MOD/ESLT boost-event counts of 28/15/14 (vs 1
    each expected). DB-backed dedup is restart-immune. Same shape as #89
    M&A filter and #85 convergence-alert dedups.

    Fail-open: any DB error returns True (caller proceeds to log). Better
    to over-log than silently drop a catalyst-grade decision audit.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            prior = await conn.fetchrow("""
                SELECT 1 FROM mi_audit_log
                WHERE event_type = $1
                  AND summary LIKE $2
                  AND (created_at AT TIME ZONE 'America/New_York')::date
                      = (NOW() AT TIME ZONE 'America/New_York')::date
                LIMIT 1
            """, event_type, f"{ticker}:%")
        return prior is None
    except Exception as e:
        logger.debug(f"catalyst earnings dedup check failed (non-critical): {e}")
        return True

_claude = None
# Cap concurrent Anthropic calls — earnings days can gap 30+ stocks simultaneously,
# and unbounded parallel requests → 429s → degraded catalyst classification.
_ANTHROPIC_SEMAPHORE = asyncio.Semaphore(5)
# #240 judge runs in the SAME post-loop gather as catalyst_type/fire (the live #201
# advisory). A separate semaphore keeps the larger 6000-char judge call concurrent with —
# not starving — the catalyst grader under the 9:45 ORB cutoff.
_JUDGE_SEMAPHORE = asyncio.Semaphore(3)
# #624 small-cap PAPER lane (10-10 review fix): the lane grades AFTER live grading, detached — but
# a lane tick can still be in flight when the NEXT live tick grades (09:35), and on the shared
# semaphores above it could hold a slot a live grader/judge call is waiting for. The lane gets its
# OWN slots (1 grader, 1 judge), so a lane call can never take a live slot. Paper-only names run
# slower at 1 slot each; that is the ruling ("never slowing the 09:30–09:45 entry window").
_LANE_GRADER_SEMAPHORE = asyncio.Semaphore(1)
_LANE_JUDGE_SEMAPHORE = asyncio.Semaphore(1)
# The grader is reached through _build_enriched_corpus and the legacy fallback, neither of which
# carries `lane`. The lane TASK sets this (asyncio copies the context into a task at creation, so
# the value lives only in the lane task and the tasks it spawns — never in the live scan's), and
# `_classify_catalyst_claude` reads it. Unset → `_ANTHROPIC_SEMAPHORE`: live is unchanged.
_GRADER_SEMAPHORE_OVERRIDE: "ContextVar[Optional[asyncio.Semaphore]]" = ContextVar(
    "ep_grader_semaphore_override", default=None)


def _grader_semaphore() -> asyncio.Semaphore:
    sem = _GRADER_SEMAPHORE_OVERRIDE.get()
    return _ANTHROPIC_SEMAPHORE if sem is None else sem


def _get_claude():
    global _claude
    if _claude is None:
        _claude = make_async_anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
    return _claude


def _resolve_grade_authority(judge_authority: bool, verdict: "dict | None", floor_tier):
    """Pure W2c (#243 / ADR 0011) grade-authority decision — returns
    (score_tier, grade_engine_authority, db_override). Toggle OFF → floor keeps authority,
    NO override (byte-identical to shadow). ON + verdict → the judge tier drives the grade
    (promote/hold/demote, incl. 'none' → suppression downstream). ON + None → FAIL-OPEN to
    the floor tier, authority 'fallback' (counted). Extracted pure so the load-bearing
    branch logic is unit-tested independent of the scan loop."""
    if not judge_authority:
        return floor_tier, "floor", False
    if verdict is not None:
        return verdict["tier"], "judge", True
    return floor_tier, "fallback", True


# #335 (2026-09-19, operator ruling 2026-09-15 "aligned, keep container"): the theme axis
# (the retired `compute_theme_axis_credit_live`) is UNPLUGGED — the judge already receives
# theme membership directly and demoted anyway on both post-rescale samples (ALAB/ERO
# 09-08). This list is the RAIL: #331 (gap-vs-structure) registers its own axis credit
# function here — `async def fn(r: dict) -> dict | None`, the same shape the retired theme
# function used (None = uncomputable/no signal, else a credit dict carrying `credit_steps`) —
# and nothing else in `_apply_composite_authority` below needs to change for it to compose.
_COMPOSITE_AXIS_CREDIT_SOURCES: list = []


async def _apply_composite_authority(r: dict, new_tier: str, authority: str, do_override: bool):
    """M1-d composite authority (ADR 0024 §6) — DARK: default OFF, byte-identical until the
    operator flips the DB toggle (mi_safeguard_state 'composite_authority_enabled'; the read
    FAILS CLOSED — missing row or any error → False). Extracted out of `_judge_shadow`
    (2026-09-19, #335) so the empty-registry no-op is unit-testable independent of the scan
    loop — the same reason `_resolve_grade_authority` above is a pure function.

    With `_COMPOSITE_AXIS_CREDIT_SOURCES` EMPTY (today: theme retired, #331 not yet landed),
    this returns `(new_tier, authority, do_override)` UNCHANGED and never imports or calls
    `resolve_composite_tier`/`compose_final_tier` — an EXPLICIT no-op (not a passthrough via
    an empty credits list), so the composer is provably unreached no matter the toggle's DB
    state. Byte-identical to toggle OFF, regardless of whether it's ON.

    Once an axis is registered: reads the toggle, gathers every source's credit for `r`
    (None-skipping — a source with no signal contributes nothing), and — only if at least
    one credit came back — composes via the pure M1-a composer and commits the composed
    (tier, authority, override). Own try/except → FAIL-OPEN to the base grade on ANY error
    (an audit-logged `composite_authority_failed` event); a composition failure never blocks
    the base-grade write or breaks the scan. base_tier == new_tier in EVERY case
    (`_resolve_grade_authority` returns floor_tier whenever `!do_override`, judge tier
    otherwise)."""
    if not _COMPOSITE_AXIS_CREDIT_SOURCES:
        return new_tier, authority, do_override
    from agents.market_intelligence.db import get_composite_authority_enabled
    if not await get_composite_authority_enabled():
        return new_tier, authority, do_override
    try:
        from agents.market_intelligence.meta_rubric_compose import resolve_composite_tier
        base_tier = new_tier  # == floor_tier when !do_override, judge tier otherwise
        credits = []
        for _axis_fn in _COMPOSITE_AXIS_CREDIT_SOURCES:
            _credit = await _axis_fn(r)
            if _credit is not None:
                credits.append(_credit)
        if not credits:
            return new_tier, authority, do_override
        # Stage into temps; COMMIT only as the return — a failure anywhere above (even the
        # trace write) leaves the base grade fully intact (caught below, fail-open).
        _c_tier, _c_auth, _c_over, _composition = resolve_composite_tier(
            base_tier, authority, do_override, credits)
        if _composition is not None and _composition.final_tier != base_tier:
            # Composed tier moved — persist an explicit trace row for verify-live + /why,
            # and mirror it on r (display-only).
            _trace = {
                "base_tier": base_tier,
                "final_tier": _composition.final_tier,
                "net_raw": _composition.net_raw,
                "net_capped": _composition.net_capped,
                "contributions": [
                    {"axis": c.axis, "steps": c.steps,
                     "marker": c.marker, "reason": c.reason}
                    for c in _composition.contributions
                ],
                "credits": credits,
            }
            await log_audit_event(
                "composite_axis_composed",
                f"{r['ticker']} {r['alert_date']}: {base_tier} -> "
                f"{_composition.final_tier} "
                f"(net {_composition.net_capped:+d}, authority=composite)",
                json.dumps(_trace, default=str),
            )
            r["composite_trace"] = _trace  # display-only, for /why later
        return _c_tier, _c_auth, _c_over
    except Exception as _ce:
        # FAIL-OPEN: base grade stands untouched (temps never committed); counted
        # (log_audit_event never raises) so silent degradation is visible in /audit + the
        # weekly review.
        await log_audit_event(
            "composite_authority_failed",
            f"{r.get('ticker')} {r.get('alert_date')}: {type(_ce).__name__}: {_ce}",
        )
        return new_tier, authority, do_override


def _is_judge_demotion(judge_tier, floor_tier) -> bool:
    """#650 — FACTUAL tier-rank comparison (SSoT `constants.TIER_RANK`, the same none <
    MODERATE < HIGH lattice ADR 0024 §3 and `briefing._judge_direction` use). A demotion is
    the judge's tier landing STRICTLY BELOW the floor's: HIGH→MODERATE, HIGH→none, or
    MODERATE→none — the exact population #485's feasibility read counted (17 since 07-27,
    docs/analysis/485_judge_meta_review_feasibility_2026-09-12.md §2d).

    Deliberately NOT the judge's own raw `direction_vs_floor` field. That field is
    unvalidated model output — `_normalize_verdict` checks it for enum membership only,
    never for agreement with tier-vs-floor — and the model routinely answers it on the
    catalyst-grade axis instead of the tier axis (OKTA 2026-08-27: `direction_vs_floor` said
    'demote' while the tier held at HIGH == floor_tier; nothing moved).
    `briefing._judge_direction` documents this exact gap and computes the same rank-based
    move for the operator-facing tier-transition line — so this CALLS it rather than
    re-typing the comparison. ⚠ That is not cosmetic: `system_review`'s divergence section
    asserts `strict == n_disagree` as mathematically guaranteed, which holds only while the
    trigger population and the reported population read the SAME lattice comparison. Two
    copies could drift on a new tier or on tie-handling and break that silently."""
    from agents.market_intelligence.briefing import _judge_direction  # lazy: cycle
    return _judge_direction(judge_tier, floor_tier) == "demote"


def _resolve_catalyst_text(claude_analysis, news_summary, has_direct_source, limit):
    """Pick the text persisted to the alert's `catalyst` field (#360 / CHANGE_PROCESS
    2026-06-23, operator-signed).

    WHY: the Perplexity `news_summary` is a DISCOVERY narrative — when Perplexity can't
    find the catalyst it confabulates a disclaimer ("no specific catalyst"), which then
    CONTRADICTS the grade that was grounded on a primary source. QURE alert 12310 is the
    proof case: its stored `catalyst` disclaimed a catalyst while `claude_analysis`
    (grounded on the 8-K) correctly led with the FDA AMT-130 BLA. The principle: the LLM
    is the JUDGE of grounded text, NOT a discoverer. So when a DIRECT/primary source was
    found (`has_direct_source` truthy), prefer the grounded `claude_analysis`; otherwise
    keep the existing Perplexity narrative.

    Fail-safe: the grounded branch requires a NON-EMPTY claude_analysis (it can be None on
    an LLM-call failure), so a failed grade falls back to `news_summary` rather than
    blanking the field. NEVER returns blank by construction — the fallback is exactly the
    pre-#360 line `news_summary[:limit]` (which may itself be "" if there's no news), so the
    no-direct-source path is byte-identical to prior behavior. Same clip limit as before —
    #360 changes only WHICH field sources the text, not the clip."""
    if has_direct_source and claude_analysis and claude_analysis.strip():
        return claude_analysis[:limit]
    return news_summary[:limit]


async def _emit_grade_decision(r: dict, floor_tier, verdict: "dict | None") -> None:
    """Comprehensive per-candidate grade decision trace (W2a #243 / ADR 0011 logging
    requirement — OPERATOR-signed). ONE `ep_grade_decision` audit row per graded candidate
    (verdict, hold, OR null) so any grade is fully reconstructable for review/debug/tune:
    floor vs judge tier, the engine that drove it (`authority`), the judge's load-bearing
    rationale, and the inputs. `judge_outcome` makes the fail-open ('null') case explicit +
    COUNTED (the silent-degradation guard). Error-wrapped — logging never breaks the scan."""
    try:
        v = verdict or {}
        outcome = "verdict" if verdict is not None else "null"
        direction = v.get("direction_vs_floor") or "none"
        payload = {
            "authority": r.get("grade_engine_authority", "floor"),
            "judge_outcome": outcome,
            # Prompt-era versioning (operator directive 2026-06-11): every
            # decision row records WHICH rubric/grader text produced it, so
            # evals/replays segment by era instead of silently mixing.
            "rubric_version": RUBRIC_VERSION,
            "rubric_hash": RUBRIC_HASH,
            "grade_prompt_version": CATALYST_GRADE_PROMPT_VERSION,
            "judge_model": _JUDGE_MODEL_ACTUAL,
            "floor_tier": floor_tier,
            "floor_catalyst_quality": r.get("catalyst_quality"),
            "judge_grade": v.get("grade"),
            "judge_grade_reason": v.get("grade_reason"),
            "judge_tier_reason": v.get("tier_reason"),
            "judge_tier": v.get("tier"),
            "judge_direction": v.get("direction_vs_floor"),
            "judge_materiality_tier": v.get("materiality_tier"),
            "fire_axes": v.get("fire_axes"),
            "confidence": v.get("confidence"),
            "rationale": v.get("rationale"),
            "gap_pct": r.get("gap_pct"),
            "ep_score": r.get("ep_score"),
            "in_active_theme": bool(r.get("in_active_theme")),
            "in_narrative_cohort": bool(r.get("in_narrative_cohort")),
            "materiality_tier": r.get("materiality_tier"),
            "market_cap": r.get("market_cap"),
            "sector": r.get("sector"),
            # #329 data-readiness: log has_direct_source so the monthly judge review can track,
            # over time, how often the judge graded WITHOUT seeing a direct source (the call-site
            # blindness this trace exposes). Available on r since #317; the judge doesn't yet
            # CONSUME it (that's the #335 flip) — logging it here makes the gap measurable.
            "has_direct_source": r.get("has_direct_source"),
            # #332 (C1 setup-class classifier, ADR 0028) — P0 VISIBILITY: rides this trace so
            # every decision row is class-splittable too. Set on `r` just above the judge
            # payload assembly in _judge_shadow; None when the classifier failed or hasn't
            # run yet (never gates/affects anything on this row).
            "setup_class": r.get("setup_class"),
        }
        # This string is the audit-row SUMMARY, which /audit renders to the operator — so it
        # names each axis in words and never says "floor" (2026-08-27). The JSON payload below
        # keeps every raw key; nothing parses this line.
        detail = (f"{r.get('ticker')} our score {floor_tier} · judge {v.get('tier')} · "
                  f"judge note {direction} · outcome {outcome}")
        await log_audit_event("ep_grade_decision", detail, json.dumps(payload, default=str))
    except Exception as _e:  # noqa: BLE001 — observability must never break the scan
        logger.debug(f"ep_grade_decision emit skipped for {r.get('ticker')}: {_e}")


async def _compute_adv_from_polygon(ticker: str, trade_date: date, days: int = 20) -> Optional[float]:
    """Fetch recent daily bars from Polygon and compute 20-day median daily volume.
    Used for EP candidates not in the RS universe.
    Uses median (not mean) — consistent with get_adv_from_daily_closes in db.py."""
    from_date = (trade_date - timedelta(days=days * 2)).strftime("%Y-%m-%d")  # fetch extra for weekends/holidays
    to_date = (trade_date - timedelta(days=1)).strftime("%Y-%m-%d")  # exclude today
    bars = await get_index_history(ticker, from_date, to_date)
    volumes = sorted(b["v"] for b in bars if "v" in b and b["v"] > 0)
    if len(volumes) < 5:
        return None  # not enough data
    recent = volumes[-days:] if len(volumes) > days else volumes
    # Median: immune to single-day volume spikes that would inflate mean
    mid = len(recent) // 2
    if len(recent) % 2 == 1:
        return float(recent[mid])
    return float((recent[mid - 1] + recent[mid]) / 2)


# #692 (2026-10-02): property ORDER is the contract — the grade, then the four deal fields (the
# M&A question, shared word-for-word with the headline question in ma_filter), then the one
# free-text field LAST (sonnet-5-5 refuses prompts that ask for reasons before the verdict;
# the model reasons privately). `quality` stays first so a truncated tool call still carries it.
_CATALYST_TOOL = {
    "name": "classify_catalyst",
    "description": "Classify the quality of a stock EP catalyst and provide analysis.",
    "input_schema": {
        "type": "object",
        "properties": {
            "quality": {
                "type": "string",
                "enum": ["game_changer", "strong", "routine", "mna"],
                "description": (
                    "game_changer: massive earnings beat + guidance raise, FDA approval, "
                    "transformative contract. strong: solid beat + guidance raise, analyst "
                    "upgrade cluster, major partnership. routine: in-line results, no "
                    "company-specific catalyst. mna: ONLY when deal_status is signed AND either "
                    "deal_role is shell, or deal_role is target and deal_consideration is cash, "
                    "mixed or unknown — this company's price is fixed by a signed deal, no "
                    "momentum trade. Any other deal is graded on its own merit."
                ),
            },
            **DEAL_FIELD_PROPERTIES,
            # #692b (operator 2026-10-03: "the label doesn't kill it only if the M&A is false"):
            # the merit grade the system uses when the 09:35 open-window read shows the deal does
            # NOT fix the price (the name is released) — a verdict field, before the free text.
            "quality_if_no_deal": {
                "type": "string",
                "enum": ["game_changer", "strong", "routine", "mna"],
                "description": (
                    "The catalyst's grade on its own merit AS IF the deal were not real — the "
                    "same scale as quality, graded under rules 1, 2, 4 and 5 with the deal set "
                    "aside. The system uses it when the opening price shows the deal does not fix "
                    "the price. When no deal is involved, repeat quality."
                ),
            },
            "analysis": {
                "type": "string",
                "description": "2-3 sentences on the specific catalyst and classification rationale.",
            },
        },
        "required": ["quality", *DEAL_FIELD_PROPERTIES, "quality_if_no_deal", "analysis"],
    },
}

# The grades a released name may be re-scored with (#692b). 'mna' is deliberately NOT one of
# them: a `quality_if_no_deal` of 'mna' (or a missing / out-of-vocabulary value) FAILS SAFE —
# the name keeps 'mna', scores 0 catalyst points and cannot reach HIGH.
_MERIT_GRADES: frozenset = frozenset({"game_changer", "strong", "routine"})


def merit_grade_after_release(raw_quality: "str | None",
                              quality_if_no_deal: "str | None") -> "tuple[str | None, str]":
    """#692b (pure). The acting RAW grade for a name the M&A filter RELEASED on price (the
    09:35 open window traded freely — the deal does not fix the price). Returns (grade, why):
      raw grade not 'mna'                      → unchanged,            'grade_not_mna'
      'mna' + a merit quality_if_no_deal       → quality_if_no_deal,   'merit_grade'
      'mna' + missing / 'mna' / out of vocab   → 'mna' (FAIL SAFE),    'no_merit_grade_fail_safe'
    A pinned (confirmed) name never reaches this: the filter still blocks it."""
    if raw_quality != "mna":
        return raw_quality, "grade_not_mna"
    if quality_if_no_deal in _MERIT_GRADES:
        return quality_if_no_deal, "merit_grade"
    return "mna", "no_merit_grade_fail_safe"


def _judge_grade_after_release(verdict: "dict | None", r: dict) -> "dict | None":
    """#692b (pure) — on a name the M&A filter RELEASED on price (`r["mna_released_on_price"]`),
    a judge verdict whose grade is 'mna' is re-labelled with the grader's `quality_if_no_deal`
    (the deal is not what the market is trading); the judge's TIER is its own call and is never
    touched here (the payload told it the price was free). FAIL SAFE: no usable merit grade →
    the judge's 'mna' stands. Any other verdict is returned unchanged."""
    if not verdict or not r.get("mna_released_on_price") or verdict.get("grade") != "mna":
        return verdict
    merit = r.get("quality_if_no_deal")
    if merit not in _MERIT_GRADES:
        return verdict
    out = dict(verdict)
    out["grade"] = merit
    out["grade_reason"] = (f"[mna -> {merit}: the open window released this name] "
                           + (verdict.get("grade_reason") or ""))[:200]
    return out


async def _apply_release_merit_grade(
    ticker: str, c: dict, llm_quality: "str | None", quality_if_no_deal: "str | None",
    release_meta: dict, claude_analysis, grounded_text, news_summary, board_sectors: dict,
    lattice_live: bool, today,
) -> "tuple[str, str, dict | None, str] | None":
    """#692b — the M&A filter RELEASED this name on price this tick (`release_meta` from
    `_post_grade_filters`). Re-score it with the grader's `quality_if_no_deal` instead of 'mna'
    and re-resolve the acting grade through the lattice (ONE GRADE EVERYWHERE). Returns the new
    (raw, acting, lattice_verdict, live_side) or None when nothing changes — the filter did not
    release, the grade was not 'mna', or no usable merit grade exists (FAIL SAFE: the name keeps
    'mna', scores 0 catalyst points and cannot reach HIGH; an audit row says so). Marks the
    candidate (`mna_released_on_price`, `quality_if_no_deal`) for the judge and the scan log."""
    if not release_meta.get("released_on_price"):
        return None
    c["mna_released_on_price"] = True
    c["quality_if_no_deal"] = quality_if_no_deal
    new_raw, why = merit_grade_after_release(llm_quality, quality_if_no_deal)
    pin = release_meta.get("pin") or {}
    if why == "merit_grade":
        acting, lattice_verdict, live_side = _resolve_acting_catalyst_quality(
            ticker, new_raw, claude_analysis, grounded_text, news_summary, board_sectors, lattice_live)
        c["llm_catalyst_quality"] = new_raw
        c["acting_catalyst_quality"] = acting
        await log_audit_event(
            "mna_release_merit_grade",
            f"{ticker} re-scored {llm_quality} -> {new_raw} (acting {acting}): the open window "
            f"released it ({pin.get('window')} range {pin.get('range_pct')}% > {pin.get('threshold_pct')}%)",
            json.dumps({"ticker": ticker, "alert_date": str(today), "from": llm_quality, "to": new_raw,
                        "acting": acting, "pin": pin, "answer": release_meta.get("answer")}, default=str))
        return new_raw, acting, lattice_verdict, live_side
    if why == "no_merit_grade_fail_safe":
        await log_audit_event(
            "mna_release_without_merit_grade",
            f"{ticker} released on price but the grader gave no usable quality_if_no_deal "
            f"({quality_if_no_deal!r}) — keeps 'mna' (fail safe: cannot reach HIGH)",
            json.dumps({"ticker": ticker, "alert_date": str(today), "quality_if_no_deal": quality_if_no_deal,
                        "pin": pin}, default=str))
    return None


def _sec_filing_label(sec_filing: dict) -> str:
    """`8-K filed 2026-06-10, items 2.02` - the one-line description of the filing the grade read.
    Wrapped as `[SEC <label>]` in the grounded corpus and the news summary, and stored bare as
    `mi_ep_grade_corpus.sec_title` (#210); one function so the evidence cannot drift from the input."""
    return f"{sec_filing['form']} filed {sec_filing['filed']}, items {sec_filing['items']}"


def build_grounded_text(
    sec_filing: Optional[dict],
    benzinga_items: list[dict],
    perplexity_answer: Optional[str],
) -> Optional[str]:
    """Assemble the grounded catalyst corpus the grade reasons on.

    Ordered primary-first: SEC filing body → Benzinga press wires (#210 Wave A)
    → web synthesis. Shared by run_ep_scan and the offline re-grade validation
    so both build the byte-identical string. Every input is already
    error-wrapped at fetch (returns [] / None), so this never raises.
    """
    parts: list[str] = []
    if sec_filing:
        parts.append(f"[SEC {_sec_filing_label(sec_filing)}] {sec_filing['text']}")
    for b in benzinga_items:
        created = (b.get("created_at") or "")[:10]
        body = (b.get("summary") or b.get("content") or "").strip()
        parts.append(f"[Benzinga {created}] {(b.get('title') or '').strip()}. {body}".strip())
    if perplexity_answer:
        parts.append(f"[Web summary] {perplexity_answer}")
    return "\n\n".join(parts) or None


def corpus_provenance(sec_filing: Optional[dict],
                      benzinga_items: list[dict],
                      perplexity_answer: Optional[str],
                      grounded_text: Optional[str],
                      fmp_news: list[dict]) -> dict:
    """Source-class provenance of what the GRADE actually consumed (#210 Wave B).

    Returns {"sources": {class: count}, "has_direct_source": bool}. Mirrors the
    grader's INPUT BRANCH, not build_grounded_text — they diverge in the
    fallback: `_classify_catalyst_claude` reasons on `grounded_text` (SEC +
    Benzinga + web) when present, else falls back to `all_news` = fmp headlines.
    So an fmp-only mover records `fmp_aggregator`, NOT `{}` — "aggregator-only"
    and "total silence" are different sourcing gaps for #211.

    `has_direct_source` is the load-bearing field: graded strong/game_changer
    with it False = the sourcing-gap cohort the #211 KPI drives down. Derived
    structurally (`sec_*` or `benzinga_pr`) so Wave D's `sec_425` counts direct
    automatically. Deterministic, no I/O.
    """
    sources: dict[str, int] = {}
    if grounded_text:
        if sec_filing:
            form = (sec_filing.get("form") or "").lower().replace("-", "")  # 8-K -> 8k
            sources[f"sec_{form}" if form else "sec"] = 1
        if benzinga_items:
            sources["benzinga_pr"] = len(benzinga_items)
        if perplexity_answer:
            sources["web_perplexity"] = 1
    elif fmp_news:
        # Grade fell back to all_news (fmp headlines) — aggregator-only coverage.
        sources["fmp_aggregator"] = len(fmp_news)
    has_direct = any(k.startswith("sec_") or k == "benzinga_pr" for k in sources)
    return {"sources": sources, "has_direct_source": has_direct}


# ── #344 corpus-completeness enrichment (SSoT — the replay imports these) ──────────
# Today's news alone under-grades a catalyst that is an UPDATE to an existing material
# partnership (BFLY 6/18: the $74M Midjourney co-dev license was in a prior 8-K, not the
# 6/18 PR). These helpers assemble a grade corpus that adds clearly-DATED prior
# material-agreement + revenue context for MATERIALITY sizing, with a "today" anchor so
# the freshness rule can't mis-time stale filings as today's catalyst (the date-confusion
# trap). Used in SHADOW first (web-inclusive net-correctness telemetry); the live grade
# flip is gated on shadow data + operator sign-off (CHANGE_PROCESS).
_GRADE_TODAY_WINDOW_DAYS = 10  # a filing within this many days of the gap = "today's"
# Corpus-window budgeting (the grader slices grounded_text[:max_chars]; the enriched
# corpus appends context AFTER today's news, so a long today's-news would push it past a
# 6000 window — the #238/#344 truncation bug, advisor 6/19). Cap today's news to the same
# effective window the lean live grader sees, then grade the enriched corpus with a larger
# window so the appended prior-agreement / dilution context actually reaches the model.
_GRADE_TODAY_MAX_CHARS = 6000   # today's-news cap inside the enriched corpus
_GRADE_ENRICH_MAX_CHARS = 12000  # grade window for the enriched corpus
# INVARIANT: the enriched grade window MUST exceed the today's-news cap, or the appended
# dilution/agreement context gets sliced off again (the #238/#344 truncation bug). Fail loud
# at import if a future edit lowers the enrich cap below the today cap.
assert _GRADE_ENRICH_MAX_CHARS > _GRADE_TODAY_MAX_CHARS, "enrich window must exceed today cap"

_AGREEMENT_MARKERS = (
    "entered into", "definitive agreement", "agreement (the", "license",
    "pursuant to the agreement", "co-development", "controlled equity",
    "at-the-market", "at the market", "sales agreement", "credit agreement",
    "purchase agreement",
)
_REVENUE_MARKERS = ("revenue", "net cash", "partnership contributed", "total revenue")
# #238 dilution feed: a RECENT priced takedown (424B5) or actual equity sale (8-K item
# 3.02) is a capital-raise overhang fed to the grader as DATED NEGATIVE context (not a
# deterministic skip — the LLM stays judge so a real EP that also raises capital still
# fires). Recency window keeps a stale shelf-takedown from suppressing today's gap.
_DILUTION_WINDOW_DAYS = 21
_DILUTION_MARKERS = (
    "shares of", "per share", "offering", "proceeds", "purchase price",
    "underwrit", "placement", "prospectus supplement", "registered direct",
)


def _grade_substantive_slice(text: str, markers: tuple, n: int) -> str:
    """Skip the iXBRL/cover boilerplate (the disclosure body lives past it) — a window
    around the first substantive marker, else the head."""
    if not text:
        return ""
    low = text.lower()
    best = None
    for mk in markers:
        i = low.find(mk)
        if i > 150 and (best is None or i < best):
            best = i
    start = max(0, best - 80) if best is not None else 0
    return text[start:start + n]


def _grade_age_label(alert_date: date, filed_str: str) -> str:
    try:
        d = date.fromisoformat(filed_str)
    except (ValueError, TypeError):
        return "date unknown"
    days = (alert_date - d).days
    if days >= 60:
        return f"~{days // 30} months BEFORE today's gap"
    if days >= 1:
        return f"~{days} days BEFORE today's gap"
    return "TODAY"


def recent_filing_by_item(filings: list, item_code: str, on_before: date):
    """Most recent filing whose `items` contains item_code, filed <= on_before, with text."""
    cands = []
    for f in filings or []:
        if item_code not in (f.get("items") or "") or not f.get("text"):
            continue
        try:
            fd = date.fromisoformat(f["filed"])
        except (ValueError, TypeError, KeyError):
            continue
        if fd <= on_before:
            cands.append((fd, f))
    if not cands:
        return None
    cands.sort(key=lambda x: x[0], reverse=True)
    return cands[0][1]


def nearest_today_filing(filings: list, alert_date: date):
    """The same-day / near catalyst SEC filing (filed within the today-window, <= alert)."""
    cands = []
    for f in filings or []:
        if not f.get("text"):
            continue
        try:
            fd = date.fromisoformat(f["filed"])
        except (ValueError, TypeError, KeyError):
            continue
        if alert_date - timedelta(days=_GRADE_TODAY_WINDOW_DAYS) <= fd <= alert_date:
            cands.append((fd, f))
    if not cands:
        return None
    cands.sort(key=lambda x: x[0], reverse=True)
    return cands[0][1]


def recent_dilution_filing(filings: list, on_before: date,
                           within_days: int = _DILUTION_WINDOW_DAYS):
    """#238: most recent DILUTIVE capital-raise filing — a 424B5 priced takedown OR an
    8-K item 3.02 actual unregistered equity sale — filed in (on_before - within_days,
    on_before]. POINT-IN-TIME: only PRE-grade filings; an offering filed AFTER today's gap
    is raising INTO strength, a different animal, and is excluded by the on_before cutoff.
    The recency window keeps a stale shelf-takedown from suppressing today's catalyst."""
    floor = on_before - timedelta(days=within_days)
    cands = []
    for f in filings or []:
        form = f.get("form") or ""
        items = f.get("items") or ""
        is_dilutive = form.startswith("424B5") or (form.startswith("8-K") and "3.02" in items)
        if not is_dilutive:
            continue
        try:
            fd = date.fromisoformat(f["filed"])
        except (ValueError, TypeError, KeyError):
            continue
        if floor < fd <= on_before:
            cands.append((fd, f))
    if not cands:
        return None
    cands.sort(key=lambda x: x[0], reverse=True)
    return cands[0][1]


def assemble_grade_corpus(alert_date: date, today_sec, today_benz, prior_agreement_8k,
                          recent_earnings_8k, perplexity_answer=None, *, enrich: bool,
                          dilution_filing=None) -> str:
    """SINGLE source of truth for the grounded grade corpus (live grade path + offline
    replay). Anchors the grade DATE so the freshness rule sizes prior-dated context
    correctly instead of mis-timing it as today (the #344 date-confusion root cause).
    When `enrich`, appends clearly-dated + age-labeled PRIOR material-agreement + revenue
    context — for MATERIALITY sizing only, never as today's catalyst — and, when present,
    a RECENT dilutive-filing (#238) block as dated NEGATIVE context the grader weighs
    against today's move (it stays judge; a real EP that also raises capital still fires)."""
    # Cap today's news to the SAME effective window the lean live grader sees (it slices
    # grounded_text[:6000]) so the appended prior/dilution context isn't pushed out of the
    # enriched grade window by a long 8-K body (the truncation bug, advisor 6/19).
    today_text = (build_grounded_text(today_sec, (today_benz or [])[:3], perplexity_answer)
                  or "")[:_GRADE_TODAY_MAX_CHARS]
    parts = [
        f"DATE CONTEXT: today is {alert_date.isoformat()}. Grade ONLY a catalyst that is "
        f"FRESH as of today. Items explicitly dated BEFORE today below are BACKGROUND for "
        f"sizing how MATERIAL today's news is to this company — they are NOT themselves "
        f"today's catalyst, and a stale agreement or a dilutive financing is never a buy "
        f"catalyst on its own.",
        "[TODAY'S NEWS — the catalyst to grade]\n"
        + (today_text or "(no same-day primary source found)"),
    ]
    if enrich and prior_agreement_8k:
        terms = _grade_substantive_slice(prior_agreement_8k.get("text") or "",
                                         _AGREEMENT_MARKERS, 1600)
        parts.append(
            f"[PRIOR CONTEXT — material agreement (8-K item 1.01) filed "
            f"{prior_agreement_8k.get('filed')}, "
            f"{_grade_age_label(alert_date, prior_agreement_8k.get('filed'))}; "
            f"BACKGROUND for materiality, NOT today's catalyst]\n{terms}")
    # Dilution (#238) is a SHORT, decision-critical NEGATIVE flag — emit it BEFORE the
    # lowest-value "financial scale" earnings block so it survives any window budget (advisor 6/19).
    if enrich and dilution_filing:
        form = dilution_filing.get("form") or "424B5/8-K"
        kind = ("priced offering / prospectus supplement" if form.startswith("424B")
                else "unregistered equity sale (8-K item 3.02)")
        dtxt = _grade_substantive_slice(dilution_filing.get("text") or "",
                                        _DILUTION_MARKERS, 700)
        parts.append(
            f"[RECENT DILUTIVE FILING — {form} ({kind}) filed "
            f"{dilution_filing.get('filed')}, "
            f"{_grade_age_label(alert_date, dilution_filing.get('filed'))}; a fresh "
            f"capital raise / dilution overhang. Weigh AGAINST today's move: a gap into a "
            f"freshly-priced dilutive raise is frequently a pump rather than a clean "
            f"catalyst. But do NOT auto-reject — a genuine EP catalyst can coincide with an "
            f"opportunistic raise; judge whether TODAY'S news is itself materially bullish.]"
            + (f"\n{dtxt}" if dtxt else ""))
    if enrich and recent_earnings_8k:
        rev = _grade_substantive_slice(recent_earnings_8k.get("text") or "",
                                       _REVENUE_MARKERS, 1000)
        parts.append(
            f"[PRIOR CONTEXT — most recent earnings (8-K item 2.02) filed "
            f"{recent_earnings_8k.get('filed')}, "
            f"{_grade_age_label(alert_date, recent_earnings_8k.get('filed'))}; "
            f"company financial scale, NOT today's catalyst]\n{rev}")
    return "\n\n".join(parts)


def should_repoll_shadow(cached_quality: str, grade_source_count: int,
                         current_source_count: int, already_logged: bool,
                         in_orb_window: bool) -> bool:
    """#344 re-poll trigger (pure → unit-tested). Shadow-re-grade a CACHED grade exactly
    ONCE when a NEW primary-subject direct source appears within the ORB window — but
    NEVER re-poll a grade that already fires (non-routine is terminal for the miss-class
    we fix: BFLY graded routine pre-PR, the PR arrived later, the cache pinned routine)."""
    if already_logged:
        return False                         # exactly once — no per-tick thrash
    if not in_orb_window:
        return False                         # only the ORB-actionable window
    if cached_quality != "routine":
        return False                         # never re-poll a firing/terminal grade
    return current_source_count > grade_source_count  # a NEW direct source arrived


# Re-poll shadow dedup state (module-level, mirrors _catalyst_cache lifecycle — cleared
# on a new trading day; a restart re-arming it just re-logs once, harmless for shadow).
_repoll_shadow_state: dict = {}
_repoll_shadow_date = None

# #635 F8 - the candidate-build drops audit in AGGREGATE once a tick drops >= 50 rows AND (raised
# drops >= 1% of the snapshot OR all drops >= 4%). Telemetry only; nothing admits or rejects on it.
# BASELINED 2026-10-07 from the first real rows: every ordinary tick dropped 139-150 of ~13,250 rows
# (1.05-1.13%), ALL `no prev_close` (thin units/warrants/preferreds/just-listed), 0 raised — the old
# combined 1% floor fired 38 times and paged via the L1 '*_error' sweep with nothing broken.
_PARSE_DROP_AUDIT_MIN = 50
_PARSE_DROP_AUDIT_FRAC = 0.01           # raised drops alone
_PARSE_DROP_MISSING_AUDIT_FRAC = 0.04   # all drops, no-prev-close included


class _ParseDropTally:
    """#635 F8 - per-scan tally of snapshot rows the candidate build silently DROPPED.

    Two shapes, one audit row, split thresholds (the constants above):
      * `n_raised`         - the per-ticker build raised (the bulkhead's `continue`).
      * `n_no_prev_close`  - the row read `prev_close` = 0 / had no `prevDay` at all. That is NOT an
                             exception: `_universe_floor_skip` returns None when the gap cannot be
                             computed, so the row left no trace anywhere. A Polygon rename of
                             `prevDay` would drop EVERY ticker this way with zero exceptions.
    The split is kept in the audit detail (a thin/just-listed ticker legitimately has
    prevDay.c == 0 — that background is why no-prev-close drops have the higher floor).

    Every method is fail-safe: the tally sits inside the scan's per-ticker `except`, so nothing it
    does may raise into the scan loop (a hostile `__str__` on the swallowed exception included).
    Local to one scan - never module state, so one tick's counts cannot leak into the next.
    """
    __slots__ = ("n_raised", "n_no_prev_close", "first_error",
                 "sample_raised", "sample_no_prev_close")

    def __init__(self) -> None:
        self.n_raised = 0
        self.n_no_prev_close = 0
        self.first_error: str | None = None
        self.sample_raised: list[str] = []
        self.sample_no_prev_close: list[str] = []

    @property
    def total(self) -> int:
        return self.n_raised + self.n_no_prev_close

    def note_raised(self, ticker, exc) -> None:
        try:
            self.n_raised += 1
            if self.first_error is None:
                try:
                    msg = str(exc)[:160]
                except Exception:  # loud-ok: a swallowed exception whose own __str__ raises must not escape the tally
                    msg = "<unprintable exception>"
                self.first_error = f"{type(exc).__name__}: {msg}"
            if len(self.sample_raised) < 5:
                self.sample_raised.append(str(ticker))
        except Exception as _te:
            logger.warning(f"#635 F8 parse-drop tally (raised) failed: {_te}")

    def note_no_prev_close(self, ticker) -> None:
        try:
            self.n_no_prev_close += 1
            if len(self.sample_no_prev_close) < 5:
                self.sample_no_prev_close.append(str(ticker))
        except Exception as _te:
            logger.warning(f"#635 F8 parse-drop tally (no prev close) failed: {_te}")

    def should_audit(self, n_snapshots: int) -> bool:
        def past(n: int, frac: float) -> bool:
            return n >= max(_PARSE_DROP_AUDIT_MIN, n_snapshots * frac)
        return (past(self.n_raised, _PARSE_DROP_AUDIT_FRAC)
                or past(self.total, _PARSE_DROP_MISSING_AUDIT_FRAC))


def _is_premarket(now_et: datetime) -> bool:
    """True strictly before 9:30 ET. Shared guard for BOTH #344 shadows (enrichment +
    re-poll) — advisor 6/19: the shadows do extra SEC GETs + a Sonnet call SYNCHRONOUSLY
    on run_ep_scan, the order-submission path. Confining them to premarket keeps that
    work OFF the 9:30-10:00 ORB entry window; the motivating case (BFLY's PR, 8:12 ET) is
    premarket, so coverage is preserved."""
    return now_et.hour < 9 or (now_et.hour == 9 and now_et.minute < 30)


async def _build_enriched_corpus(
    ticker: str, today: date, profile: dict, *,
    ext_filings: Optional[list] = None,
    sec_filing_fallback: Optional[dict] = None,
    dilution: Optional[dict] = None,
    dilution_computed: bool = False,
    benzinga_items: Optional[list] = None,
    perplexity_answer: Optional[str] = None,
    news_for_classify: Optional[list] = None,
    state_sink: Optional[dict] = None,
    deal_sink: Optional[dict] = None,
):
    """#344 shared corpus pipeline — used by BOTH the enrichment shadow (uncached grade
    tick) and the re-poll shadow (cached grade tick): SEC 400d filings fetch/reuse ->
    nearest/recent-filing + dilution selection -> primary-subject Benzinga filter
    (content-bearing) -> assemble_grade_corpus -> _classify_catalyst_claude. Each shadow
    block keeps its own trigger condition and audit-log call inline; only this
    corpus-through-grade middle is shared.

    Every fetched piece can be passed in already-computed (reuse, no second
    EDGAR/Benzinga/Perplexity hit) or left None (fresh fetch). `dilution_computed`
    disambiguates "not yet computed" (dilution=None -> fetch) from "computed and
    genuinely found nothing" (dilution=None but dilution_computed=True -> don't
    re-fetch) — mirrors the cached path's `"dilution" not in _st` check.

    `state_sink`, when given, is written into AS SOON AS each piece is freshly fetched
    (not just at the end) — matches the original inline code's ordering, where
    ext_filings/dilution were cached into _repoll_shadow_state immediately so a later
    exception (e.g. in the Benzinga fetch or the classify call) doesn't lose them.

    Returns (quality, analysis, ext_filings, dilution, prior_agreement_8k,
    recent_earnings_8k). `deal_sink` (#692) is handed to `_classify_catalyst_claude`, which
    writes `deal_sink["deal_answer"]` on a successful grade — the same sink idiom as
    `state_sink`, so the 6-tuple return shape every caller unpacks stays unchanged.

    The 4 SEC/Benzinga/Perplexity fetches below are mutually independent (none
    consumes another's output) and premarket-only, so they run concurrently via
    asyncio.gather (simplify GROUP 5, 2026-07-03 — was 4 sequential awaits, a
    latency add on the premarket path). Each is a small wrapper coro so the
    reuse-or-fetch kwargs semantics and the `state_sink` incremental-write
    (written the moment ITS OWN fetch completes, not at the end) are unchanged;
    an already-provided piece resolves immediately with no I/O and no
    state_sink write, matching the pre-gather short-circuit. On any fetch's
    exception, gather propagates it (same as a sequential await raising) and
    any SIBLING fetch that already completed has already written its
    state_sink entry — partial-progress semantics unchanged, just concurrent."""

    async def _fetch_ext_filings():
        if ext_filings is not None:
            return ext_filings
        v = await get_sec_recent_filings(
            ticker, forms=("8-K", "6-K"), lookback_days=400,
            max_filings=8, want_text=True)
        if state_sink is not None:
            state_sink["ext_filings"] = v  # reuse on re-poll
        return v

    async def _fetch_dilution():
        # #238 dilution overhang — separate tight-window fetch (424B5 priced takedown +
        # recent 8-Ks for item 3.02); kept off the 400d agreement fetch so a recent
        # prospectus can't crowd the 7-month-old 1.01 out of max_filings. Point-in-time
        # (filed <= today).
        if dilution_computed:
            return dilution
        dil_ext = await get_sec_recent_filings(
            ticker, forms=("424B5", "8-K"), lookback_days=_DILUTION_WINDOW_DAYS,
            max_filings=8, want_text=True)
        v = recent_dilution_filing(dil_ext, today)
        if state_sink is not None:
            state_sink["dilution"] = v  # reuse on re-poll
        return v

    async def _fetch_benzinga_items():
        # F5 (2026-07-03): content-bearing Benzinga fetch — only paid here, once/ticker/day
        # (the enrichment shadow's first tick, or the re-poll shadow's one trigger); the
        # re-poll precheck that runs every tick uses a light include_content=False list to
        # count, never this.
        if benzinga_items is not None:
            return benzinga_items
        benz_full = await get_alpaca_news(ticker, include_content=True)
        return [
            n for n in (benz_full or [])
            if is_primary_subject_news(n, ticker, profile.get("companyName", ""))
        ][:3]

    async def _fetch_perplexity_answer():
        if perplexity_answer is not None:
            return perplexity_answer
        _a = await search_news_perplexity(
            f"What caused {ticker} stock to gap up? Latest catalyst and news.",
            recency="week")
        await _note_if_news_provider_failed(_a, ticker, "enriched corpus")
        return _a

    # return_exceptions=True + re-raise-first (7/3 review): plain gather propagates
    # the FIRST exception while sibling fetches keep running in the background —
    # they'd write state_sink entries AFTER the caller caught + moved on (orphan
    # writes into a possibly-rekeyed state dict), and a SECOND failing sibling's
    # exception would go unretrieved. Waiting for all four, then re-raising the
    # first failure, keeps the fail-fast contract with no background stragglers
    # (premarket-only path — the extra wait on failure is fine).
    _results = await asyncio.gather(
        _fetch_ext_filings(), _fetch_dilution(),
        _fetch_benzinga_items(), _fetch_perplexity_answer(),
        return_exceptions=True,
    )
    for _r in _results:
        if isinstance(_r, BaseException):
            raise _r
    ext_filings, dilution, benzinga_items, perplexity_answer = _results

    today_sec = nearest_today_filing(ext_filings, today) or sec_filing_fallback
    prior_agr = recent_filing_by_item(
        ext_filings, "1.01", today - timedelta(days=_GRADE_TODAY_WINDOW_DAYS + 1))
    recent_earn = recent_filing_by_item(ext_filings, "2.02", today)

    corpus = assemble_grade_corpus(
        today, today_sec, benzinga_items, prior_agr, recent_earn,
        perplexity_answer, enrich=True, dilution_filing=dilution)

    quality, analysis = await _classify_catalyst_claude(
        ticker, news_for_classify or [], profile, grounded_text=corpus,
        max_chars=_GRADE_ENRICH_MAX_CHARS, deal_sink=deal_sink)

    return quality, analysis, ext_filings, dilution, prior_agr, recent_earn


#: Live handles for the guard's fire-and-forget audit write (same reason as
#: `_PENDING_PROVIDER_NOTES` below: asyncio keeps only a weak reference to a task).
_PENDING_MNA_GUARD_NOTES: "set[asyncio.Task]" = set()


def _restore_mna_for_pinned_target(ticker: str, quality: str,
                                   deal: "DealAnswer | None") -> str:
    """The grade the system acts on, given the grader's `quality` and its own parsed deal fields.

    OPERATOR-SIGNED 2026-12-03 with the v5 MARKET-MOVING NAMED EVENT rule. Prompt RULE 3 already
    says a signed TARGET paid in cash / cash+stock / on unstated terms is "mna"; the v5 replay
    showed the model breaking that on one row once the named-event text was in the prompt (MFIC
    2026-10-27, a signed cash+stock merger target: mna in 3 of 3 runs before, strong in 2 of 3
    after). So the rule is enforced in code: role 'target' + `ma_filter.deal_pins_price` → 'mna'.

    Does NOT touch: a signed ALL-STOCK target (his CSR ruling — the price floats, graded on
    merit), a buyer, a proposed / rumoured deal, a shell (rule 3 already grades it; never seen
    broken), an unanswered deal question (`deal` None), or `quality_if_no_deal` — the 09:35
    release still re-scores a freed name with the merit grade exactly as before.

    Writes one `mna_grade_restored_signed_target` row when it acts. The write is fire-and-forget:
    this runs inside the grader's fail-open `try` and inside the sequential grading loop, so a
    slow or failing audit write must cost the grade nothing."""
    if quality == "mna" or deal is None or deal.role != "target" or not deal_pins_price(deal):
        return quality

    async def _record() -> None:
        try:
            await log_audit_event(
                "mna_grade_restored_signed_target",
                f"{ticker}: grader wrote {quality!r} for a signed target whose deal fixes the "
                f"price ({deal.consideration}) — grade set to 'mna'",
                json.dumps({"ticker": ticker, "from": quality, "to": "mna",
                            "role": deal.role, "status": deal.status,
                            "consideration": deal.consideration,
                            "counterparty": deal.counterparty,
                            "grade_prompt_version": CATALYST_GRADE_PROMPT_VERSION}, default=str))
        except Exception:  # loud-ok: recording only — the restored grade must not depend on its own audit row
            logger.exception("%s: could not record the restored mna grade", ticker)

    logger.warning("%s: grader wrote %r for a signed price-fixed target — grade set to 'mna'",
                   ticker, quality)
    _coro = _record()
    try:
        _task = asyncio.create_task(_coro)
    except RuntimeError:  # no running loop (a sync offline caller) — the warning above is the trace
        _coro.close()
        logger.warning("%s: no event loop — restored mna grade not written to the audit log", ticker)
    else:
        _PENDING_MNA_GUARD_NOTES.add(_task)
        _task.add_done_callback(_PENDING_MNA_GUARD_NOTES.discard)
    return "mna"


async def _classify_catalyst_claude(ticker: str, news: list[dict], profile: dict, grounded_text=None,
                                    max_chars: int = 6000, *,
                                    deal_sink: Optional[dict] = None) -> tuple[str, str]:
    """
    Use Claude to classify catalyst quality via structured tool use.
    Returns: (quality, analysis_text)
    quality: "game_changer" | "strong" | "routine" | "mna"

    #692 (2026-10-02): the same call answers the M&A question — `deal_role` / `deal_status` /
    `deal_consideration` / `deal_counterparty`. When `deal_sink` is given, a valid answer lands
    in `deal_sink["deal_answer"]` (a `ma_filter.DealAnswer`); a failed grade (the routine
    sentinel) or an out-of-vocabulary answer leaves it ABSENT = unanswered, which the M&A filter
    treats differently from an answered role="none". The 2-tuple return is kept so the offline
    scripts and tests that call this keep working unchanged.

    2026-12-03: the returned quality passes through `_restore_mna_for_pinned_target` — a signed,
    price-fixed TARGET is returned as "mna" whatever the model wrote (with or without a sink).

    Uses tool_choice to guarantee schema-valid output — no string parsing,
    no silent fallback to "routine" on format deviations.

    `max_chars` bounds the grounded corpus fed to the model. Default 6000 = the lean live
    grade path (unchanged). The enriched shadow passes a larger window so the appended
    prior-agreement / dilution context survives a long today's-news (truncation fix 6/19).
    """
    if grounded_text:
        # Grounded summary (SEC 8-K body + web synthesis), UNTRUNCATED — the catalyst body
        # lives past the first ~200 chars (after the 8-K iXBRL cover), so the old per-item
        # [:200] starved the grader and forced confabulation from raw headlines (#190 / RUM 6/4).
        news_text = grounded_text[:max_chars]
    else:
        news_text = "\n".join([f"- {n.get('title', '')} {n.get('text', '')[:200]}" for n in news[:5]])
    company_desc = profile.get("description", "")[:300]
    # #189 materiality anchor: deal/contract value is only EP-grade if SIGNIFICANT vs company size.
    _mc = profile.get("marketCap")
    try:
        mktcap_str = f"${float(_mc) / 1e9:.1f}B" if float(_mc) >= 1e9 else f"${float(_mc) / 1e6:.0f}M"
    except (TypeError, ValueError):
        mktcap_str = "unknown"

    prompt = f"""You are analyzing a stock gap-up for EP (Episodic Pivot) trading.
This stock is gapping up significantly in pre-market. Your job is to identify the catalyst.

Stock: {ticker}
Company: {profile.get('companyName', '')} — {profile.get('sector', '')}
Market cap: {mktcap_str}
Description: {company_desc}

Recent news (may include earnings announcements, guidance, contracts, upgrades):
{news_text or "No news found."}

IMPORTANT RULES:
1. Look for: earnings releases, guidance raises, FDA decisions, major contracts, analyst upgrades.
2. On GROWTH names, REVENUE growth/acceleration with a guidance raise = game_changer or strong.
   The market does not pay for EPS changes on growth stocks — an EPS beat with flat or missing
   REVENUE is "routine". EPS matters only in TURNAROUNDS (loss→profit inflection), and the
   turnaround must be SUSTAINABLE/structural — a single-quarter EPS anomaly from one-time items
   (asset sale, litigation settlement, tax benefit) is "routine".
3. DEAL FIELDS — answer about THIS company only.
   deal_role: 'target' if another company is acquiring all of, or control of, this company, so its
   holders are paid out; 'buyer' if this company is buying another company, an asset, or the rest of a
   subsidiary; 'shell' if this listed company is the vehicle of a reverse merger (a private company
   merges into it and its holders take control); 'none' if no one is acquiring all of or control of
   this company (a minority stake, a PIPE or private placement, a government or strategic equity
   investment, warrants, a buyback, a peer's deal, sector M&A commentary, an index inclusion, a funding
   or supply agreement are all 'none').
   deal_status: 'signed' only when a definitive or merger agreement has been signed or a tender offer
   has commenced; a proposal, letter of intent, bid received, 'in talks', 'exploring a sale' is
   'proposed'; rumours, analyst 'potential target' lists, 'could pursue', or a denial is 'speculation';
   a closed deal is 'completed'.
   deal_consideration: what the target's holders receive — 'cash' (a stated cash price or all-cash),
   'stock' (acquirer shares only / fixed exchange ratio / all-stock merger), 'mixed', 'unknown' (deal
   described, terms not in the text), or 'none'.
   deal_counterparty: the other company, or empty.
   Grade "mna" ONLY when deal_status is 'signed' AND either deal_role is 'shell', or deal_role is
   'target' and deal_consideration is 'cash', 'mixed' or 'unknown' — that is the one case where the
   price is fixed by the deal and there is no momentum trade. In every other case (this company is the
   buyer, the deal is proposed or rumoured, the merger is all-stock, the deal involves another company)
   grade the catalyst on its own merit under rules 1, 2, 4 and 5.
   quality_if_no_deal: the grade this catalyst earns on its own merit under rules 1, 2, 4 and 5 AS IF
   the deal were not real — the system uses it when the opening price shows the deal does not fix the
   price. When no deal is involved, repeat quality.
4. Broad SECTOR-MOMENTUM, SHORT-SQUEEZE, or non-company-specific technical moves with no concrete
   company event = "routine" (a gap-up alone is not a catalyst).
   MARKET-MOVING NAMED EVENT — the one exception to rule 4. When a specific, NAMED external event —
   a government or regulator policy action or advisory, or a major industry-wide announcement — is
   what today's news shows the market re-pricing a
   whole industry on it (several of that industry's companies moving together on that event), it IS a
   real catalyst for companies whose CORE business is directly in that industry: grade it "strong"
   ("game_changer" only if it meets that standard on its own). Do not require the event to name this
   company or to quantify its revenue effect — the industry-wide re-pricing on a named event is the
   evidence. A company only loosely adjacent to that industry stays "routine". Generic sector momentum
   with no named event, a commodity price rebound, and sympathy with a peer's earnings stay "routine".
   This exception changes nothing else: deals, mergers, FDA decisions, earnings and the company's own
   news are graded exactly as the other rules say. It can only ADD a catalyst: it never makes any
   other news count as less fresh, less verified or less material than the rules above already do.
5. MATERIALITY — weigh the catalyst's magnitude RELATIVE to the company (market cap above). A contract,
   deal, or order is game_changer/strong ONLY if its value is SIGNIFICANT vs the company's size (a
   meaningful fraction of market cap / revenue); a small or routine-sized deal for the company's scale
   is "routine" however positively worded.

CRITICAL — VERIFY THE CATALYST IS REAL:
- FRESHNESS: the catalyst must be NEW (dated today/overnight, or freshly disclosed in a filing/
  press wire). An UNDATED event, or one that predates today's gap (an old partnership/contract
  resurfacing in a web summary), is NOT today's catalyst no matter how large — classify what is
  actually fresh, or "routine" with the driver marked unidentified.
- If the news text mentions "earnings" or "quarterly results" but does NOT include specific numbers
  (revenue, EPS, guidance figures), the catalyst is likely FABRICATED. Classify as "routine".
- If the news is vague, generic, or reads like a summary with no specific details (no dates, no
  numbers, no named sources), classify as "routine" — the news source may have hallucinated.
- If none of the news items clearly explain WHY the stock gapped, classify as "routine".
- Penny stocks, biotechs with no revenue, and SPACs frequently gap on low-quality catalysts
  (press releases, conference presentations, speculative articles). Be skeptical — classify as "routine"
  unless the catalyst is concrete and verifiable.
- Do NOT assume earnings occurred just because news mentions "earnings" — look for actual reported
  numbers (EPS beat/miss, revenue figures, guidance).

In your analysis, state the SPECIFIC catalyst clearly. If you cannot identify a concrete, verifiable
catalyst, say so explicitly."""

    try:
        async with _grader_semaphore():   # live: _ANTHROPIC_SEMAPHORE; the #624 paper lane: its own
            for attempt in range(2):
                try:
                    response = await _get_claude().messages.create(
                        model=GROUNDED_GRADE_MODEL,  # #190: grade the grounded summary on Sonnet (Haiku confabulated on raw headlines)
                        # ⚠ 2026-08-07: was 300 and it became BINDING the moment this role tracked
                        # to Sonnet 5 — the SECOND cap sized for the previous model's verbosity to
                        # break the same day (the extractor's was the first). Measured in
                        # api_usage: on sonnet-4-6 this ran avg 228 / p90 265 / max 300 output
                        # tokens. On sonnet-5: avg 284, **median 298, p90 300, p99 300** — pegged.
                        # The response is a TOOL CALL whose JSON gets truncated mid-object, so
                        # `result["analysis"]` raises KeyError('analysis') and the whole grade
                        # fails open to routine. Correlation, same hour: 16 of 29 calls at the cap
                        # / 16 `live_enriched_grade_failed` rows.
                        # ⚠ SILENT, and that is the real defect (operator, 2026-08-07: "another
                        # silent failure"). It writes an audit row and alerts NOBODY; it surfaced
                        # only as a side-delta inside an unrelated L2 anomaly. Detection is #543.
                        max_tokens=max_tokens_for("ep_catalyst_grade"),
                        tools=[_CATALYST_TOOL],
                        tool_choice={"type": "tool", "name": "classify_catalyst"},
                        messages=[{"role": "user", "content": prompt}],
                    )
                    break
                except anthropic.RateLimitError:
                    if attempt == 1:
                        raise
                    await log_audit_event("anthropic_rate_limited", ticker, "retrying ep catalyst")
                    await asyncio.sleep(2 + random.random() * 3)
        # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
        from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
        await log_anthropic_call_safe(model=GROUNDED_GRADE_MODEL, caller="ep_catalyst_grade",
                                       response=response)
        # ⚠ The SECOND shape failure of 2026-08-06, and it is a DIFFERENT bug from the
        # extractor's: `Claude catalyst classification failed for INOD: 'analysis'` — a
        # KeyError on a response KEY, not a block position. Cause: when max_tokens cuts a
        # forced tool call off, the SDK still returns a tool_use block with PARTIAL input.
        # `quality` is emitted first and survives; `analysis` gets truncated away, and
        # `result["analysis"]` raises straight into the fail-open below, grading a real
        # catalyst as routine. This ran at max_tokens=300 with 25% of calls at the cap.
        #
        # Two fixes, because the ceiling alone is not a guarantee: the cap is now 1500, AND a
        # truncated response is REJECTED outright rather than half-read (#543/#544 — same rule
        # the shared judge transport now enforces).
        _stop = getattr(response, "stop_reason", None)
        if is_truncated(response):
            raise ValueError(
                f"catalyst grade TRUNCATED at max_tokens for {ticker} — refusing to grade on a "
                "partial tool call")
        tool_block = next(b for b in response.content if b.type == "tool_use")
        result = tool_block.input
        # .get() with an explicit check, not [] — a missing key must read as "the model did not
        # answer", never as an exception indistinguishable from a network failure.
        quality, analysis = result.get("quality"), result.get("analysis")
        if not quality:
            raise ValueError(
                f"catalyst grade returned no quality for {ticker} "
                f"(keys: {sorted(result)}, stop_reason={_stop})")
        _deal = deal_answer_from_fields(result)
        # 2026-12-03 guard (operator-signed with the v5 named-event rule): a signed, price-fixed
        # TARGET keeps 'mna' whatever grade the model wrote. Done HERE, before the return, so
        # every reader (score, lattice, judge, records, the 09:35 release) sees one grade.
        quality = _restore_mna_for_pinned_target(ticker, quality, _deal)
        if deal_sink is not None:
            if _deal is not None:
                deal_sink["deal_answer"] = _deal
            else:
                logger.warning(f"{ticker}: catalyst grade carried no valid deal fields — "
                               f"M&A question unanswered by the grader (keys: {sorted(result)})")
            # #692b: the merit grade for a price-released name. Out of vocabulary / missing →
            # ABSENT in the sink = no merit grade → a release keeps 'mna' (fail safe).
            _merit = str(result.get("quality_if_no_deal") or "").strip().lower()
            if _merit in ("game_changer", "strong", "routine", "mna"):
                deal_sink["quality_if_no_deal"] = _merit
        return quality, analysis or ""
    except Exception as e:
        # #273: a credit-exhaustion failure here silently turns every catalyst
        # into "routine" — alert it (terminal + actionable) before failing open.
        try:
            from agents.market_intelligence.llm_health import (
                alert_credit_exhausted, is_credit_error)
            if is_credit_error(e):
                await alert_credit_exhausted("catalyst grader", e)
        except Exception as _alert_err:
            logger.warning("catalyst grader: credit-exhaustion alert path failed for %s: %s", ticker, _alert_err)
        logger.error(f"Claude catalyst classification failed for {ticker}: {e}")
        return "routine", f"{_CLASSIFY_FAIL_SENTINEL} — treating as routine."


# Phrases a search model emits when it found NOTHING. Two readers, ONE definition
# (hoisted from inside run_ep_scan 2026-08-27): the hedge-DOWNGRADE below, and the
# nothing-to-validate guard in _validate_catalyst_perplexity. They must agree on what
# "no news" looks like — two copies would drift.
def _in_orb_cutoff(now_et: datetime) -> bool:
    """Is `now_et` inside the 9:30-9:45 ET ORB-submission window?

    ONE definition, two users — hoisted 2026-09-21. It was a bare local beside the prior-year
    YoY fetch, whose comment carries the rule and the reason (advisor 6/28): *"the prior-year
    leg FETCH must NOT run inside the 9:30-9:45 ORB-cutoff window — a few x 4s serially could
    push the scan past 9:45 -> WINDOW_OUT_OF_ORB on the GOOD names that needed to submit."*
    A second caller appeared the moment #679 put a sleeping retry on the catalyst path, and two
    copies of a money-path latency boundary is exactly the drift this repo keeps paying for.
    """
    return now_et.hour == 9 and 30 <= now_et.minute <= 45


_PPLX_HEDGE_PHRASES = (
    "no specific information",
    "couldn't find",
    "could not find",
    "search results don't contain",
    "search results do not contain",
    "no recent news",
    "unable to find",
    "i don't have",
    "i do not have",
)


#: Live handles for the fire-and-forget audit writes below. asyncio keeps only a WEAK reference
#: to a task, so a bare `create_task(...)` whose result nobody holds can be collected before it
#: runs — the write would vanish silently, which is the worst failure mode for a recorder.
_PENDING_PROVIDER_NOTES: "set[asyncio.Task]" = set()


async def _note_if_news_provider_failed(answer, ticker: str, where: str) -> bool:
    """Record that an EP corpus was built WITHOUT the news provider, and say so. Returns True
    when the provider failed.

    #680 (2026-09-21). `search_news_perplexity` now returns a `NewsAnswer` that knows whether the
    provider actually answered, so the EP path can finally tell "there is no news about this
    name" from "we never got an answer". Those two produced the identical empty string before,
    which is the same conflation that demoted four themes on 2026-09-04 (#679) — the EP side of
    it was simply never visible.

    ⚠ THIS RECORDS; IT DOES NOT RE-GRADE. Whether a degraded corpus should change an EP grade is
    a detection-criterion question and it needs measured harm, not an assumption — no rule
    without it. This writes the rows that would MEASURE it: how often an EP was graded on a
    corpus missing its news leg, and for which names. If that turns out to be never, there is
    nothing to fix and no criterion was touched on a guess. [[no-rules-without-measured-harm]]
    """
    if not getattr(answer, "provider_failed", False):
        return False
    _why = getattr(answer, "failure_reason", "unknown")
    logger.warning("%s: EP corpus built WITHOUT the news provider (%s) — grade rests on the "
                   "remaining sources", ticker, _why)
    # ⚠ WRAPPED, AND THE KWARG IS GONE. The first draft passed `severity="L3"` — a parameter
    # `log_audit_event` does not have (`event_type, summary, detail="", *, conn=None`). That is a
    # TypeError on the FIRST REAL OUTAGE, raised from inside `_fetch_perplexity_answer`, inside
    # the `gather(return_exceptions=True)` whose consumer re-raises the first exception — so a
    # recording call would have aborted the whole enriched corpus. Precisely the failure this
    # task's own design notes say a raising default would cause, reintroduced by the fix for it.
    # The test hid it: the stub took `**kw` and swallowed the bad signature.
    # The wrap stays regardless of the signature being right now — this module's rule is that a
    # shadow/recording write can never break the grading path it observes.
    # ⚠ FIRE-AND-FORGET, NOT AWAITED — caught by the advisor review before this ever deployed.
    # BOTH call sites sit inside the sequential `for c in candidates[:SHORTLIST_SIZE]` grading
    # loop, and `log_audit_event` is timeout-bounded at 5s (#621). Awaiting it meant a Perplexity
    # outage during 9:30-9:45 ET cost up to 5s PER SHORTLISTED NAME — with SHORTLIST_SIZE=20 that
    # is worse than the 22.5s retry regression fixed hours earlier tonight, added by the fix for
    # it. A recording write must cost the path it observes NOTHING, so nothing awaits it.
    # The reference is held: a bare `create_task` can be garbage-collected mid-flight.
    async def _record() -> None:
        try:
            await log_audit_event(
                "ep_corpus_missing_news_provider",
                f"{ticker}: {where} — provider did not answer ({_why}); the EP grade for this "
                f"name was formed without its news leg. Recording only — no grade was changed.",
            )
        except Exception:  # loud-ok: recording only — never cost a name its grade to log about it
            logger.exception("%s: could not record the missing news provider", ticker)

    _task = asyncio.create_task(_record())
    _PENDING_PROVIDER_NOTES.add(_task)
    _task.add_done_callback(_PENDING_PROVIDER_NOTES.discard)
    return True


async def _validate_catalyst_perplexity(ticker: str, news_summary: str) -> Optional[str]:
    """
    Use Perplexity Sonar to cross-validate catalyst quality.
    Returns "game_changer", "strong", "routine", or None if unavailable.
    """
    import httpx

    from agents.market_intelligence import collector

    api_key = os.environ.get("PERPLEXITY_API_KEY")
    if not api_key:
        return None

    # ⚠ NOTHING TO VALIDATE → UNAVAILABLE, and DON'T PAY FOR THE CALL (2026-08-27, operator:
    # "curious when perplexity returned routine (instead of unavailable) the judge can still
    # tell it didn't actually evaluate anything... I just want to see how robust our judge is
    # in case we have blind spots").
    #
    # `news_summary` is "" whenever there was no Perplexity synthesis AND no FMP headline.
    # We were still calling out and asking a model to pick one of three words about nothing —
    # which reliably comes back ROUTINE. That is a SUCCESSFUL call returning a spurious grade,
    # so the unrecognised-text guard below cannot catch it.
    #
    # It matters more since #233: a spurious `routine` against a strong/game_changer label
    # counts as a DISAGREEMENT and renders the second-opinion block to the judge — and the
    # block carries a grade with no provenance, so THE JUDGE CANNOT TELL the second model was
    # handed nothing. Closing it here is the only place that knows.
    _summary = (news_summary or "").strip()
    if not _summary:
        logger.info(f"{ticker}: no catalyst text to cross-validate — Perplexity grade "
                    f"UNAVAILABLE (call skipped)")
        return None
    # Same for a summary that says there IS no news: there is nothing to cross-validate, and
    # the hedge-downgrade path already handles that case on its own terms.
    _low = _summary.lower()
    if any(_p in _low for _p in _PPLX_HEDGE_PHRASES):
        logger.info(f"{ticker}: catalyst text reports no news — Perplexity grade UNAVAILABLE "
                    f"(call skipped)")
        return None

    prompt = f"""For stock {ticker}, classify this catalyst as GAME_CHANGER, STRONG, or ROUTINE:
{news_summary}

Respond with ONLY the classification word."""

    # #679 (2026-09-21): ONE bounded retry on a 429, the same rule the news path has had since
    # 2026-08-12 (`collector.pplx_429_wait_s`). Without it a single transient provider blip —
    # Perplexity answering `{"type":"overloaded"}`, nothing to do with our key or quota — pages
    # the operator from here while the news path absorbs the identical 429 silently. Measured
    # 2026-09-21 08:15:07 ET: news search got a 429, waited 6.4s, succeeded; 1.3s later this
    # call site got the same 429 and hard-failed. It also makes the ALERT honest — llm_health
    # classifies 429 as actionable on the stated ground "429-after-retries", which was false
    # here because there were none.
    # ⚠ LATENCY GUARD, added by the 2026-09-21 simplify review — the retry above is correct
    # everywhere EXCEPT inside the ORB-submission window. This call is awaited inside the
    # sequential `for c in candidates[:SHORTLIST_SIZE]` grading loop, so one 429 costs up to
    # 7.5s of sleep PLUS a second 15s attempt (~37.5s worst case, up from ~15s) on a path where
    # the file's own precedent already forbids a 4s fetch for the same reason. MEASURED, not
    # assumed: 38 catalyst validations ran inside 09:30-09:45 over the 60 days to 2026-09-21,
    # so this is a real population. In-window we take ONE attempt and fail to None (UNAVAILABLE)
    # — byte-identical to the behaviour before #679. The 429 that motivated #679 landed 08:15 ET,
    # pre-market, where the retry still runs.
    #
    # ⚠ AND THE WINDOW REALLY DOES TAKE 429s — an earlier draft of this comment claimed it had
    # never seen one, and prod says otherwise. `mi_audit_log` for 2026-09-21 holds THREE
    # `api_failure_perplexity` rows on the catalyst path: 08:15:18, 09:25:11 and **09:40:20 ET**.
    # The last is inside 9:30-9:45. No stall resulted, only because #679's retry did not deploy
    # until 12:02 that day — so the very first in-window 429 after it shipped would have been the
    # one that stalled the grading loop. This guard is not insurance against a hypothetical.
    from agents.market_intelligence.collector import _ET
    _attempts = (1,) if _in_orb_cutoff(datetime.now(_ET)) else (1, 2)
    for _attempt in _attempts:
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(
                    # #603 — Agent API. The old /chat/completions is sunset 2026-09-27, and this
                    # was the THIRD call site (the two in collector.py were migrated first). No
                    # model string: the preset routes to whatever currently serves it.
                    collector._PPLX_AGENT_URL,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "preset": collector._PPLX_PRESET,
                        "instructions": "You classify stock catalysts. Respond with exactly one "
                                        "word: GAME_CHANGER, STRONG, or ROUTINE.",
                        "input": prompt,
                        # ⚠ MEASURED, NOT ASSUMED (2026-08-27): omitting `tools` — and even
                        # sending `"tools": []` — does NOT suppress search. Both probes came
                        # back with a `search_results` item and a tool-call charge ($0.0025).
                        # Under a preset the Agent API searches regardless, so this path can see
                        # fresh web results alongside the summary it is grading. That matches the
                        # old behaviour (the retired `sonar` model was itself a search model), so
                        # it is parity, not a regression — but do not write "no search here".
                    },
                )
                r.raise_for_status()
                try:
                    _data = r.json()
                except ValueError as je:
                    # #603 DoD (3): see the matching guard in collector.search_news_perplexity —
                    # a 200 that doesn't decode as JSON never raises a classifiable
                    # provider-health exception, so it would otherwise be silent here too.
                    from agents.market_intelligence.llm_health import alert_perplexity_invalid_json
                    await alert_perplexity_invalid_json(str(je))
                    logger.warning(f"Perplexity validation for {ticker}: response was not valid JSON: {je}")
                    return None
                try:  # #377 cost meter — additive. Never alters the validation result.
                    from agents.market_intelligence.spend_tracker import log_perplexity_call
                    await log_perplexity_call(
                        caller="perplexity_catalyst_validate", response=_data,
                    )
                except Exception as _meter_err:
                    logger.warning("Perplexity validation for %s: cost-meter write failed: %s", ticker, _meter_err)
                text = collector._pplx_answer_text(_data).strip().upper()
            # ⚠ SAFETY (operator 2026-08-27): "make sure any issue with perplexity doesn't affect
            # live trades, just render as no-op or unavailable input."
            #
            # This used to `else: return "routine"` — so an EMPTY or unparseable answer became a
            # real grade. That is a FAILURE rendered as a JUDGEMENT, and "routine" is the lowest
            # one: it counted as a disagreement against a strong/game_changer label, which now
            # renders the second-opinion block to the judge (#233). A degraded provider could
            # therefore argue every catalyst down. Unrecognised text is now UNAVAILABLE (None),
            # which is a no-op on every consumer.
            if "GAME_CHANGER" in text or "GAME CHANGER" in text:
                return "game_changer"
            if "STRONG" in text:
                return "strong"
            if "ROUTINE" in text:
                return "routine"
            if text:
                logger.warning(
                    f"Perplexity validation for {ticker} returned an unrecognised classification "
                    f"({text[:60]!r}) — treating as unavailable, not as 'routine'")
            else:
                # #603 DoD (3): a 200 with NOTHING extractable — no exception, so nothing else
                # here would ever alert on it. `_summary` was confirmed non-empty and non-hedge
                # before this call was made, so a legitimate "no news" read isn't possible here;
                # this is the response shape breaking, the same signature a vendor endpoint
                # sunset would leave.
                from agents.market_intelligence.llm_health import alert_perplexity_empty_answer
                await alert_perplexity_empty_answer()
            return None
        except Exception as e:
            _wait = collector.pplx_429_wait_s(e)      # None unless this is a 429
            # ⚠ `_attempt < _attempts[-1]`, NOT `_attempt == 1`. With the ORB guard above,
            # `_attempts` can be the single-element `(1,)` — and `== 1` would then `continue`
            # off the end of the loop on an in-window 429, skipping triage entirely and
            # returning None SILENTLY. That is strictly worse than the pre-#679 behaviour it
            # was meant to restore: a 429 in the ORB window used to alert. "Is there another
            # attempt left" is the real question; the literal 1 only answered it by accident.
            if _attempt < _attempts[-1] and _wait is not None:
                logger.warning(f"Perplexity validation for {ticker} rate-limited "
                               f"(429, attempt 1/2) — retrying in {_wait:.1f}s")
                await asyncio.sleep(_wait)
                continue
            # #376: a 401/402 here is Perplexity credit exhaustion — alert (deduped).
            # #603 DoD (3): this call site previously alerted on credit exhaustion only — every
            # other failure (5xx/timeout/connect/the fixed-URL 404 case) was entirely silent,
            # even though this is the site that actually PRODUCES the #233 second opinion. Now
            # routed through the same shared triage as collector.search_news_perplexity.
            from agents.market_intelligence.llm_health import triage_perplexity_exception
            await triage_perplexity_exception(
                e, credit_context="Perplexity catalyst validation", api_context="catalyst validation",
            )
            logger.warning(f"Perplexity validation failed for {ticker}: {e}")
            return None
    return None                                   # unreachable: both arms above return


def _rt_anchor_measured(rt_vols: "dict | None", now_et: datetime) -> bool:
    """#490 §6.1 — did the real-time minute-bar read actually MEASURE the bucket the RVOL@T
    gate is about to use? NOT-YET-AVAILABLE must never be read as "no volume, reject".

    A zero summed from ZERO BARS is not a measurement. The EP scan's 09:30 tick fires 5–25 s
    after the bell and no minute bar timestamped ≥ 09:30 exists yet (the 09:30 bar only closes
    at 09:31:00), so `session_vol` comes back 0 while `pm_vol` from the SAME successful call is
    full — which the gate would read as a 0.00× session pace and reject on. Bars that ARE
    present and all carry volume 0 is a genuine measurement and stays authoritative; that is the
    whole distinction this function exists to draw.

    Evidence (2026-08-27, 678 recorded `ep_rt_volume_shadow`/`ep_rt_rvol_gate_flip` rows,
    2026-07-27→08-27): 155/155 rt=0.00× readings are at the 09:30 tick with `session_vol == 0`
    and a large `pm_vol`; 0/523 rows at every other tick (07:00→09:55, incl. 09:31) have a zero
    acting bucket; 0/678 have BOTH buckets zero. Not a failed call — a failed batch returns `{}`
    and the symbol is simply absent from the map.

    Anchor rule is single-sourced with `compute_rvol_at_time` (< SESSION_START_MIN → pm anchor,
    else session anchor) so the two can never disagree about which bucket acts.

    Fail direction: False (fall back to the delayed read = today's behaviour) on a missing map
    entry, a missing count key, or an unparseable count. Never reject on absence.
    """
    if not rt_vols:
        return False
    key = "pm_bars" if (now_et.hour * 60 + now_et.minute) < SESSION_START_MIN else "session_bars"
    if key not in rt_vols:
        return False  # pre-fallback map shape — treat as unmeasured, never as zero volume
    try:
        return int(rt_vols[key] or 0) > 0
    except (TypeError, ValueError):
        return False


def _apply_rt_volume(c: dict, rt_vols: "dict | None", now_et: datetime,
                     minutes_since_open: "int | None") -> "tuple[int, int] | None":
    """#490 §6.1/§6.2 AUTHORITATIVE substitution (RT-5, operator-flipped). Returns the
    (premkt_vol, session_vol) anchor inputs from the real-time read and refreshes every
    today_volume-derived figure on `c`, or **None when the rt read must NOT act** — the caller
    then keeps the delayed values untouched, byte-identical to pre-#490 behaviour.

    ⚠ The §6.2 cascade is ALL-OR-NOTHING on `_rt_anchor_measured`: `today_volume`,
    `rel_volume`, `projected_vol_multiple`, `volume_source` and the two anchors either all move
    to the rt read or none of them do. Half-enabling it is the 09:30 trap in a new costume — in
    that shape the rt sum is premarket-only, so `rel_volume` and the open-intensity projection
    would silently undercount. Do not re-enable part of this block on an unmeasured anchor.
    """
    if not _rt_anchor_measured(rt_vols, now_et):
        return None
    premkt_vol, session_vol = int(rt_vols["pm_vol"]), int(rt_vols["session_vol"])
    c["vol_delayed"] = c["today_volume"]
    c["today_volume"] = premkt_vol + session_vol
    c["volume_source"] = "alpaca_sip_minute"
    if c.get("adv") and c["adv"] > 0:
        c["rel_volume"] = round(c["today_volume"] / c["adv"], 2)
        if minutes_since_open and minutes_since_open >= 15 and c["today_volume"] > 0:
            c["projected_vol_multiple"] = round(
                c["rel_volume"] * (_SESSION_MINUTES / minutes_since_open), 1)
    return premkt_vol, session_vol


def _volume_percentile(today_volume: float, adv_history: list[float]) -> float:
    """
    Percentile rank of today's pre-market volume vs the stock's historical ADV values.
    Returns 0-100.

    Interpretation: a score of 80 means today's pre-market volume already
    exceeds 80% of this stock's typical full-day average volumes — genuine
    conviction, not thin-float RVOL inflation.
    """
    if not adv_history or today_volume <= 0:
        return 50.0  # unknown — neutral
    below = sum(1 for v in adv_history if today_volume > v)
    return round(below / len(adv_history) * 100, 1)


def _score_ep(
    gap_pct: float,
    rel_volume: float,
    catalyst_quality: str,
    profile: dict,
    regime_multiplier: float,
    vol_percentile: float = 50.0,
    prior_3m_change: float | None = None,
    projected_vol_multiple: float | None = None,
    in_active_theme: bool = False,
    adv_dollar: float | None = None,
    weights: dict = SCORE_WEIGHTS,
) -> tuple[float, dict]:
    """
    Calculate MAGNA53 EP score (raw score before regime multiplier; uncapped
    — the prior 0-100 cap was removed by #42, 2026-05-09, see below).
    Returns: (final_score, score_breakdown)

    `weights` selects WHICH rubric table acts (#533 separation change,
    2026-08-22, operator-signed): `SCORE_WEIGHTS` (default — flat gap credit,
    single branch-4 conviction floor) or `SCORE_WEIGHTS_LEGACY` (the revert
    side: the old gap-size ladder + all four floors, under which a 20%+
    game-changer gap scored ≥70 on its own). `run_ep_scan` passes the table
    chosen by the `ep_score_separation` runtime toggle.

    projected_vol_multiple: open intensity — raw_rvol * (390 / min_since_open).
    Measures how many times above the normal rate-for-this-time the stock is trading.
    Linear extrapolation overstates final daily RVOL (opening minutes are always dense),
    but correctly rewards early institutional conviction. Pre-market: raw RVOL used instead.

    in_active_theme: ticker is in an Accelerating or Mainstream theme on
    alert_date. Adds +10 to score breakdown (R4 ship 2026-05-17). Evidence:
    in-theme alerts had 67% WR vs 40% uncovered in label cross-tab; +27pp
    lift. Under current ep_threshold=70 the bonus is decorative (60d
    verification: 0 MODERATE-in-theme alerts would have crossed to HIGH
    with +10). Shipped for telemetry/visibility — future Phase 5 meta-
    rubric will use theme_context as a composite input with its own
    weight calibration. Env-flagged for fast rollback.

    All tier cuts and point values below live in `ep_rubric.SCORE_WEIGHTS`
    (Stage 2 of the score-tunability plan, 2026-08-22) — that module carries
    the full evidence/provenance for each component; this function just reads
    the table. Pure refactor, no behaviour change: see
    `tests/test_ep_score_stage2_refactor.py`.
    """
    breakdown = {}

    # Gap magnitude — see ep_rubric.SCORE_WEIGHTS["gap"].
    breakdown["gap"] = tier_points(
        gap_pct, weights["gap"]["tiers"], weights["gap"]["default"]
    )

    # Liquidity — operator-signed 2026-08-22; full evidence + the unknown-ADV
    # RVOL fallback rationale live in ep_rubric.SCORE_WEIGHTS["liquidity"].
    # ⚠ The separate 2.0x session-RVOL GATE is untouched — this changes RANKING only.
    _liq = weights["liquidity"]
    if adv_dollar is not None and adv_dollar > 0:
        breakdown["liquidity"] = tier_points(adv_dollar, _liq["adv_tiers"], _liq["adv_default"])
    else:
        # ADV unknown (new listing, thin history) — P1: a false exclusion is invisible.
        vol_signal = projected_vol_multiple if projected_vol_multiple is not None else rel_volume
        breakdown["liquidity"] = tier_points(vol_signal, _liq["fallback_tiers"], _liq["fallback_default"])

    # Catalyst quality — see ep_rubric.SCORE_WEIGHTS["catalyst"].
    # "mna" should never reach scoring (hard-filtered above), but treat as 0 if it does
    # — any unrecognized label falls to the default, same as before.
    breakdown["catalyst"] = weights["catalyst"]["points"].get(
        catalyst_quality, weights["catalyst"]["default"]
    )

    # Low float bonus — see ep_rubric.SCORE_WEIGHTS["float"].
    float_shares = profile.get("floatShares", 0) or 0
    _float = weights["float"]
    if float_shares > 0 and float_shares < _float["max_shares"]:
        breakdown["float"] = _float["points"]
    else:
        breakdown["float"] = _float["default"]

    # Analyst upgrades bonus REMOVED (#332, 2026-07-18, operator-signed — CHANGE_PROCESS +
    # docs/analysis/332_analyst_bonus_backtest_2026-07-18.md). The feed (get_fmp_analyst_ratings,
    # yfinance Ticker.recommendations) has been structurally dead since 2026-03-14 — it returns
    # the AGGREGATE grade-count table, and the string-matcher can never match an integer count.
    # Verified against the real production function (NVDA/AAPL/PLTR + 20 sampled alerted
    # tickers all returned 0). Realized impact of removal: 0 alerts, 0 tier flips across all
    # 251 retained live alerts — behavior-identical BY CONSTRUCTION. A repaired feed would add
    # no measured edge either (permutation p=0.29 overall / 0.18 within-HIGH on the
    # reconstructed counterfactual) and would select analyst-coverage BREADTH (a mature-large-
    # cap proxy — TXN/QCOM/ROKU class), the opposite of this rubric's neglect thesis
    # (`breakdown["neglect"]` below already scores that axis directly).

    # NEGLECT COMPONENT DELETED 2026-08-22, operator-signed. NOT replaced — deliberately.
    # It scored "is this stock >=30% below its 52-week high", i.e. a BEATEN-DOWN detector,
    # while the operator's neglect thesis is a long QUIET base wherever it sits: "with a
    # large base there's indication of neglect (at least there's no major movements up or
    # down) so the news moving it significantly is truly unexpected." MRNA — his own
    # canonical textbook EP — sits Off 52W High 0.0% and scored ZERO on the component named
    # after his own thesis; 65% of labelled real EPs scored zero. It also paid JUNK more than
    # real EPs (48% of controls got points vs 35% of members). Deleting it is worth +0.09 AUC
    # in-package.
    # ⚠ WHY NO REPLACEMENT: the pre-registered quietness measure WAS built and calibrated to
    # his MRNA annotations (it finds his 106-day base exactly) and scored AUC 0.42 — real EPs
    # have SHORTER quiet bases than their board rivals. That is the third null/backwards read
    # across three definitions and two labels. The base thesis stays in the VISION lane and the
    # rank shadow, not in this score, until something measures it that does not run backwards.
    # Evidence: docs/analysis/score_redesign_proposal_533_2026-08-22.md. SSoT: magna53_ep.md.

    # Volume conviction: pre-market volume vs stock's own historical ADV
    # distribution — see ep_rubric.SCORE_WEIGHTS["vol_conviction"].
    breakdown["vol_conviction"] = tier_points(
        vol_percentile,
        weights["vol_conviction"]["tiers"],
        weights["vol_conviction"]["default"],
    )

    # PRIOR-MOMENTUM PENALTY DELETED 2026-08-22, operator-signed. It was sourced from
    # Qullamaggie ("best if stock has not rallied past 3-6 months") but measured as NOISE on
    # our own data: it fires on labelled real EPs and on ordinary gap days at the SAME rate
    # (31% vs 32%), so it subtracts up to 25 points without separating anything. It is what
    # drove ARM to a score of -12 — dead last on its board — on a name that was a real EP and
    # had already beaten the admission cap at rank 18. `prior_3m_change` is still computed and
    # still logged; it is simply no longer SCORED.
    # Evidence: docs/analysis/score_redesign_proposal_533_2026-08-22.md. SSoT: magna53_ep.md.

    # R4 in-theme bonus (2026-05-17 ship). Env-flagged for fast rollback —
    # that's control flow, stays here. Point value + full evidence live in
    # ep_rubric.SCORE_WEIGHTS["theme_bonus"].
    _R4_ENABLED = env_is_true("R4_THEME_BONUS_ENABLED", default=True)
    _theme = weights["theme_bonus"]
    if _R4_ENABLED and in_active_theme:
        breakdown["theme_bonus"] = _theme["points"]
    else:
        breakdown["theme_bonus"] = _theme["default"]

    raw_score = sum(breakdown.values())

    # Conviction floor: massive gap + quality catalyst = high-conviction
    # regardless of secondary factors — see ep_rubric.SCORE_WEIGHTS["conviction_floor"].
    # `resolve_conviction_floor` mirrors the original if/elif/elif/elif exactly:
    # first matching rule wins, and no match leaves "conviction_floor" out of
    # the breakdown entirely (same as before).
    _floor = resolve_conviction_floor(
        gap_pct, catalyst_quality, weights["conviction_floor"]["rules"]
    )
    if _floor is not None:
        raw_score = max(raw_score, _floor)
        breakdown["conviction_floor"] = max(
            0, _floor - sum(v for k, v in breakdown.items() if k != "conviction_floor")
        )

    # Removed prior `min(..., 100)` cap (#42, 2026-05-09). The cap squashed
    # multiple high-conviction setups to identical 100s — 5/8 spike showed
    # 3+ MAGNA53 names tied at 100 on 3/8 sampled days. Cross-strategy
    # allocator (#31) needs ranking resolution at the top tier; uncapping
    # gives natural 100-115 spread under Bull regime (×1.2 multiplier on
    # raw_score that maxes near 95). Tier thresholds (HIGH ≥ 70-90 by
    # regime) unchanged — uncap never promotes a candidate that wasn't
    # already capped, and conviction floors apply to raw_score pre-multiplier
    # so they aren't affected.
    final_score = round(raw_score * regime_multiplier, 1)

    # #533 RESCALE (2026-08-22): presentation-only output transform — LAST,
    # after the conviction floor AND the regime multiplier, so it acts on the
    # one final number whatever branch produced it. Strictly increasing +
    # the bar goes through the same function (SEPARATION_BAR = T(40)), so
    # the alerting set cannot change (full proof: apply_output_scale
    # docstring; pinned by tests/test_ep_score_0_100_invariant.py for today's
    # 0-100 scale and tests/test_533_rescale_invariant.py for the one before). No-op on
    # the legacy table (output_scale=None) — flag OFF presents the old raw
    # scale byte-identically. `breakdown` stays RAW components deliberately:
    # it is the component diagnosis, and it already didn't sum to the final
    # score (the regime multiplier sat outside it too).
    final_score = apply_output_scale(final_score, weights.get("output_scale"))
    return final_score, breakdown


def _score_skip_reason(ep_score: float, ep_threshold: float, catalyst_quality: str,
                       mod_cut: "int | None") -> str:
    """The scan-log reason for a graded candidate that scored under the bar.

    Separation side (`mod_cut` None): "score 49.5 < bar 50 (catalyst=routine)" — the score
    keeps ONE DECIMAL when it has one (design C3, 2026-11-22): a reachable 49.5 printed with
    `:.0f` rounds to "50" and the line reads "score 50 < bar 50". Legacy side: the historical
    "score 48 < 50 (catalyst=...)" text, unchanged (byte-identical revert). Every parser of
    this string accepts both (briefing short form, scanned_report, theme_axis_shadow's stage
    map, missed_outcomes' "< bar" / "< 50" bucket)."""
    if mod_cut is None:
        return (f"score {fmt_sub_bar_score(ep_score)} < bar {ep_threshold:.0f} "
                f"(catalyst={catalyst_quality})")
    return f"score {ep_score:.0f} < 50 (catalyst={catalyst_quality})"


# Counterfactual floors of the `conviction_floor_extension` review (legacy side only).
_CONVICTION_FLOOR_CANDIDATES = (55, 58, 60)


def _conviction_floor_flags(legacy_score: float, legacy_bar: float) -> dict:
    """Would a LEGACY-side candidate have been HIGH with its raw score lifted to each
    candidate floor? Legacy scale only — see the call site."""
    return {f"would_be_high_at_{f}": max(legacy_score, f) >= legacy_bar
            for f in _CONVICTION_FLOOR_CANDIDATES}


# _yoy_shadow_decision (#149) removed 2026-07-02 (#400b): the #321 LIVE YoY
# recovery in the gate block supersedes the shadow — see the tombstone at the
# former post-scan block for the full rationale.


# _compute_fire_status (#201) removed 2026-06-10 (#249): the holistic judge's
# verdict carries fire_axes (catalyst/theme/narrative) on every graded alert —
# the heuristic two-pass compute is subsumed. mi_ep_alerts.fire_status is frozen
# historical (last heuristic row 2026-06-10); fire_axes is judge-written now.


async def _post_grade_filters(
    ticker: str,
    catalyst_quality: str,
    claude_analysis: str,
    news_summary: str,
    gap_pct: float,
    today_volume: int,
    pm_rvol: float | None,
    today: "date",
    *,
    # Required, no default (Finding 2, 2026-08-2x cleanup): a defaulted `False` let a
    # forgetful third call site silently score with raw-side semantics while reading
    # the corrected grade. Keyword-only + no default makes an omitted call fail loudly
    # instead of quietly forking.
    lattice_acting: bool,
    # #692: the grader's own answer to the M&A question (None = unanswered). Defaulted, unlike
    # lattice_acting, because None is a real state (a failed grade) with defined behaviour —
    # the headline question decides (ruling 5 aside: a grade of 'mna' with no fields blocks).
    deal_answer: "DealAnswer | None" = None,
    # #692b: when the M&A filter RELEASES a news-blocked name on price (the 09:35 read), the
    # release meta lands here so the caller can re-score the name with `quality_if_no_deal`.
    release_sink: "dict | None" = None,
    # #692b: the grader's merit grade for THIS name (None = not given). A release of a 'mna'
    # name WITHOUT a usable merit grade stays BLOCKED here (his wording: "stays 'mna' / blocked").
    quality_if_no_deal: "str | None" = None,
    # #624 paper lane (2026-10-10): which M&A headline-question budget pool this check spends.
    # "ep" (the default — the live scan, byte-identical) may spend the whole daily budget; the
    # paper lane passes "shared", which stops short of the EP reserve, so a lane question can
    # never take one the live scan needs later that day.
    ma_budget_pool: str = "ep",
) -> str | None:
    """The three post-grade hard filters — M&A/buyout, routine-catalyst-low-gap,
    pm-shares floor (R6 carve-out) — extracted (S6/#405, 2026-07-03) so BOTH the
    fresh-grade tick AND a later tick re-checking a cached-but-not-yet-cleared
    grade can run them without re-grading. ⚠ Not model-free since #692: the M&A check asks
    the Polygon headline deal question — a small model call per keyword-candidate article,
    memoized per article per ET day, inside a daily budget with an EP reserve, never started
    inside 9:30-9:45 ET (`skip_in_orb=True` here and nowhere else). ORDER + reason strings +
    thresholds were frozen byte-identical to the pre-#405 inline checks until 2026-08-22.

    ⚖ ONE GRADE EVERYWHERE (operator 2026-08-22: "if we change something we change it
    everywhere, consistency at all times, no forks" — CHANGE_PROCESS entry in
    docs/setups/magna53_ep.md): `catalyst_quality` here is the ACTING grade — the
    lattice-corrected tier when the `catalyst_tier_lattice` toggle is ON (the caller
    resolves it via `_resolve_acting_catalyst_quality` and passes
    `lattice_acting=True`), the raw LLM grade when it is OFF (`lattice_acting=False`,
    byte-identical pre-flip behaviour). A filter and the score must never disagree
    about what the same news is worth. Plain-words rules these filters implement:
      1) A takeover/buyout target is never a momentum trade — skip.
      2) A routine-news name gapping under 12% is skipped — but "routine" now means
         the CORRECTED grade, so a real EP the LLM mis-graded routine is no longer
         binned before the correction (and the score) can see it.
      3) Under 25K pre-market shares is skipped, unless volume is exploding (5x pm
         RVOL) or the gap is 10%+ with a strong-or-better catalyst (`lattice_acting`
         extends the R6 carve-out to game_changer — without that, a lattice PROMOTION
         to the top tier would strip a name of a bypass its old grade earned, i.e. a
         better grade would admit less; raw side keeps the historical strong-only
         carve-out exactly).

    All three inputs besides `catalyst_quality`/`claude_analysis`/`news_summary`
    (the settled grade fields) are per-tick/time-sensitive — gap_pct, today_volume,
    pm_rvol from the live snapshot, and the M&A check's own Polygon news lookup
    (`on_or_before=today`) — which is exactly why this must re-run every tick
    instead of being decided once (BFLY class: routine grade at 7:00, M&A/PR
    news lands at 8:12; pm-volume grows through the morning).

    Returns the skip-reason string (same string previously passed to
    `_log_filtered`), or None if the ticker clears all three.
    """
    # 1) M&A / buyout — a signed deal that fixes this ticker's price: no momentum trade.
    # Single-source filter (ma_filter.is_likely_ma) — same logic used by the flag / 9M /
    # low-cap / anticipation paths. #692 (2026-10-02): it decides on the ANSWER to one question
    # (target / buyer / shell / none, signed or not, paid how) — the grader's own deal fields
    # first (`deal_answer`), then the Polygon headline question (closes the Perplexity coverage
    # gap: AVNS 5/4 — Polygon had the going-private headline the whole time).
    #
    # `catalyst_quality` decides one case only (ruling 5: graded 'mna' with no usable deal
    # fields → block, as before #692); otherwise it and the keyword texts below feed only the
    # `mna_filter_released` comparator ("the pre-#692 rule would have blocked here").
    # The Perplexity disclaimer is still stripped from those texts (2026-05-14
    # perplexity_hallucination_keyword_leak) so the comparator does not count another
    # company's deal from a "Nearest match is X" disclaimer.
    # `skip_in_orb` / `budget_pool="ep"`: the EP scan alone skips new headline questions in the
    # 9:30-9:45 window and spends the reserved EP share of the daily question budget.
    from agents.market_intelligence.collector import strip_perplexity_disclaimer
    _, news_is_disclaimer = strip_perplexity_disclaimer(news_summary)
    catalyst_texts_for_filter = [claude_analysis]
    if not news_is_disclaimer:
        catalyst_texts_for_filter.append(news_summary)
    else:
        logger.info(f"{ticker}: Perplexity disclaimer in news_summary — excluding from M&A keyword scan")
        await log_audit_event(
            "perplexity_disclaimer_stripped",
            f"{ticker}: news_summary suppressed from M&A keyword scan",
            json.dumps({
                "ticker": ticker,
                "news_summary_lead": (news_summary or "")[:200],
            }),
        )
    # 2026-10-03 (operator): the news NOMINATES, the PRICE DECIDES — and his timing ruling the
    # same day ("we buy 1 min orb break for EP, we shouldn't change how we enter stops for
    # extraneous reasons"): pre-market the news alone BLOCKS a nominated name (a signed OR
    # proposed target, a signed shell) exactly as a block does today — no hold, no delay, the
    # 09:31 ORB entry untouched for every name. Because a filter-failing grade is cached with
    # `filters_cleared=False`, the 09:35 tick re-runs this filter; the reader (the first five
    # regular-session minutes from the same Alpaca bars + feed the ORB entry reads) can then
    # only RELEASE a news-blocked name whose price moves freely — it is scored on that tick like
    # any fresh survivor and alerts / enters via the post-open path — or leave a pinned one
    # blocked. The price-only arm (`gap_pct`, his ruling 3) acts only when the window is
    # readable, i.e. on names first evaluated after 09:35 — never a pre-market hold.
    from agents.market_intelligence.ma_filter import read_open_window_pin
    is_mna, mna_meta = await is_likely_ma(
        ticker,
        deal_answer=deal_answer,
        check_polygon=True,
        on_or_before=today,
        catalyst_quality=catalyst_quality,
        catalyst_texts=catalyst_texts_for_filter,
        skip_in_orb=True,
        budget_pool=ma_budget_pool,
        pin_reader=lambda: read_open_window_pin(ticker, today),
        gap_pct=gap_pct,
    )
    if not is_mna and (mna_meta or {}).get("released_on_price"):
        if catalyst_quality == "mna" and quality_if_no_deal not in _MERIT_GRADES:
            # #692b FAIL SAFE — the price released a 'mna' name but the grader gave no usable
            # merit grade. "Keeps mna" alone would NOT keep it out: a 0-catalyst name still
            # scores 45 raw with a theme match against the 40 bar. So it stays BLOCKED, with its
            # own row (the operator's wording: "stays 'mna' / blocked").
            # One row per name per day: the name stays uncleared, so every later tick lands here
            # again, and the row's count is the "grader is not answering" reading.
            from agents.market_intelligence.ma_filter import _first_today
            if await _first_today("mna_release_without_merit_grade",
                                  f"{ticker} released on price%"):
                pin = (mna_meta or {}).get("pin") or {}
                await log_audit_event(
                    "mna_release_without_merit_grade",
                    f"{ticker} released on price but the grader gave no usable quality_if_no_deal "
                    f"({quality_if_no_deal!r}) — stays blocked (fail safe)",
                    json.dumps({"ticker": ticker, "alert_date": today.isoformat(),
                                "quality_if_no_deal": quality_if_no_deal, "pin": pin}, default=str))
            reason = "M&A/buyout catalyst — no momentum trade"
            logger.info(f"Skip {ticker}: {reason} (released on price, no merit grade — fail safe)")
            return reason
        if release_sink is not None:
            release_sink.update(mna_meta)
            if catalyst_quality == "mna":
                # The caller re-scores it on the merit grade and runs filters 2-3 on THAT grade
                # (`_grade_floor_filters`) — never on 'mna', which the score no longer reads.
                return None
    if is_mna:
        reason = "M&A/buyout catalyst — no momentum trade"
        logger.info(f"Skip {ticker}: {reason} ({(mna_meta or {}).get('source')})")
        # Filter behavior is ALWAYS applied; only audit log is
        # deduped (#89, 2026-05-23). Summary now includes (ep)
        # suffix matching the 4 other detector sites for
        # consistent should_log_mna_filter_fired LIKE-keying.
        from agents.market_intelligence.ma_filter import should_log_mna_filter_fired
        if await should_log_mna_filter_fired(ticker, "ep"):
            await log_audit_event(
                "mna_filter_fired",
                f"{ticker} via {(mna_meta or {}).get('source', 'unknown')} (ep)",
                json.dumps({
                    "ticker": ticker,
                    "alert_date": today.isoformat(),
                    "detector": "ep",
                    "catalyst_quality": catalyst_quality,
                    "news_summary": (news_summary or "")[:200],
                    **(mna_meta or {}),
                }),
            )
        return reason

    return _grade_floor_filters(ticker, catalyst_quality, gap_pct, today_volume, pm_rvol,
                                lattice_acting=lattice_acting)


def _grade_floor_filters(
    ticker: str, catalyst_quality: str, gap_pct: float, today_volume: int,
    pm_rvol: float | None, *, lattice_acting: bool,
) -> str | None:
    """Post-grade filters 2-3 (routine catalyst at a low gap; the pm-shares floor with its R6
    carve-out) on the ACTING grade. Split from `_post_grade_filters` (2026-10-03 review) so a name
    the 09:35 read releases faces them on its merit grade (#692b), as any fresh survivor does."""
    # 2) Skip routine catalysts outright
    if catalyst_quality == "routine" and gap_pct < 12:
        reason = f"routine catalyst, gap {gap_pct:.1f}%"
        logger.info(f"Skip {ticker}: {reason}")
        return reason

    # 3) R6 pm-shares carve-out (2026-05-17 ship). Moved from pre-catalyst
    # position so we can use catalyst_quality in the carve-out condition.
    # Reject the absolute pm-shares floor UNLESS one of the carve-outs
    # bypasses it:
    #   1. pm_rvol ≥ 5x (relative anomaly — original 2026-05-08 carve-out)
    #   2. gap ≥ 10% AND catalyst_quality='strong' (high-conviction —
    #      NEW R6 carve-out; CPA 5/14 class: gap 13%, strong, but
    #      pm-shares=7K blocked entry for 24 min in old pre-catalyst
    #      position)
    # Env-flagged for fast rollback: set R6_PMSHARES_CARVEOUT_ENABLED=false
    # to disable carve-out #2 only (carve-out #1 always active).
    _R6_ENABLED = env_is_true("R6_PMSHARES_CARVEOUT_ENABLED", default=True)
    if today_volume < MIN_PREMARKET_SHARES:
        bypass_reason = None
        if pm_rvol is not None and pm_rvol >= 5.0:
            bypass_reason = f"pm_rvol={pm_rvol:.1f}x ≥ 5.0x"
        elif (
            _R6_ENABLED
            and gap_pct >= 10.0
            # Acting-grade side: strong OR game_changer (a lattice promotion must never
            # cost a name the bypass its previous grade earned). Raw side: the
            # historical strong-only condition, byte-identical.
            and catalyst_quality in (
                ("strong", "game_changer") if lattice_acting else ("strong",)
            )
        ):
            bypass_reason = (
                f"R6 carve-out: gap={gap_pct:.1f}% + catalyst={catalyst_quality}"
            )
        if bypass_reason is None:
            reason = (
                f"pre-mkt volume {today_volume:,} < "
                f"{MIN_PREMARKET_SHARES:,} shares"
            )
            logger.info(f"Skip {ticker}: {reason} (gap={gap_pct:.1f}%)")
            return reason
        logger.info(
            f"{ticker}: pm-shares floor bypassed — {bypass_reason}"
        )

    return None


def _resolve_acting_catalyst_quality(
    ticker: str,
    llm_quality: "str | None",
    claude_analysis: "str | None",
    grounded_text: "str | None",
    news_summary: "str | None",
    board_sectors: dict,
    lattice_live: bool,
) -> "tuple[str | None, dict | None, str]":
    """ONE GRADE EVERYWHERE (operator 2026-08-22: "if we change something we change it
    everywhere, consistency at all times, no forks"). The acting catalyst grade at EVERY
    decision point — the admission filters, the earnings boost, the revenue gate, the
    #72 prose downgrade, the score, the tier — is the lattice verdict over the CURRENT
    raw LLM grade when the `catalyst_tier_lattice` toggle is ON, and the raw grade
    itself when it is OFF (byte-identical pre-flip behaviour, the one revert flag).
    This helper is the single derivation; `run_ep_scan` calls it at grade-settle and
    again after every raw-grade mutation, so no consumer ever reads a stale side and
    no code path can read the raw grade while another reads the corrected one
    (pinned by tests/test_lattice_admission_consistency.py).

    Returns (acting_quality, verdict, live_side). Fail direction: any error degrades
    to the raw LLM grade, loudly — a lattice failure can delay the corrected tier,
    never dark the scan (same contract as the pre-consistency flip point)."""
    try:
        from agents.market_intelligence.catalyst_tier_shadow import (
            compute_shadow_verdict, resolve_live_tier)
        verdict = compute_shadow_verdict(
            ticker=ticker,
            live_quality=llm_quality,
            claude_analysis=claude_analysis,
            grounded_text=grounded_text,
            news_summary=news_summary,
            sector_by_ticker=board_sectors,
        )
        acting, side = resolve_live_tier(llm_quality, verdict, lattice_live)
        return acting, verdict, side
    except Exception as e:  # loud-ok: fail direction = the raw LLM grade acts this tick
        logger.warning(
            f"{ticker}: catalyst lattice failed — LLM grade acts this tick: {e}")
        return llm_quality, None, "llm"


def _tier_shadow_base(
    ticker: str,
    llm_quality: "str | None",
    verdict: "dict | None",
    live_side: str,
    claude_analysis: "str | None",
    grounded_text: "str | None",
    news_summary: "str | None",
    c: dict,
    rel_volume: float,
    *,
    deal_answer: "DealAnswer | None" = None,
) -> dict:
    """The 11 fields every `mi_catalyst_tier_shadow` row shares — a filter-killed
    graded candidate (`_tier_kill_row`) and a scored survivor (the post-score capture
    in `run_ep_scan`) both spread this, then add their own `ep_score`/`live_tier`
    (None for a kill, computed for a survivor). Factored out (Finding 3, 2026-08-2x
    cleanup): the two call sites used to hand-write the same 13-key dict literal —
    the exact two-places-to-sync fork the 2026-08-22 grade-consistency commit was
    itself fixing for the grade. Key NAMES must not change —
    `catalyst_tier_shadow.record_catalyst_tier_shadow` reads every key by name.

    #692: + the grader's answer to the M&A question (deal_role / deal_status /
    deal_consideration / deal_counterparty; all None when unanswered) so every graded name —
    alerted or filter-killed — keeps the answer the filter decided on, for the monthly review
    and the replay."""
    return {
        "ticker": ticker,
        "live_quality": llm_quality,
        "verdict": verdict,
        "live_side": live_side,
        "claude_analysis": claude_analysis,
        "grounded_text": grounded_text,
        "news_summary": news_summary,
        "gap_pct": c.get("gap_pct"),
        "adv_dollar": ((c.get("adv") or 0) * (c.get("prev_close") or 0)) or None,
        "rel_volume": rel_volume,
        "projected_vol_multiple": c.get("projected_vol_multiple"),
        "deal_role": deal_answer.role if deal_answer else None,
        "deal_status": deal_answer.status if deal_answer else None,
        "deal_consideration": deal_answer.consideration if deal_answer else None,
        "deal_counterparty": deal_answer.counterparty if deal_answer else None,
    }


def _tier_kill_row(
    ticker: str,
    llm_quality: "str | None",
    verdict: "dict | None",
    live_side: str,
    claude_analysis: "str | None",
    grounded_text: "str | None",
    news_summary: "str | None",
    c: dict,
    rel_volume: float,
    *,
    deal_answer: "DealAnswer | None" = None,
) -> "dict | None":
    """Catalyst-tier record row for a GRADED candidate killed by a post-grade filter
    (no score, no tier — ep_score/live_tier stay None). Closes the ARM-class evidence
    hole: filter-killed graded names previously left no recorded analysis text
    anywhere, which is exactly why 4 of the 7 routine-graded labelled real EPs were
    'undetermined offline' in the #533 shadow eval. Returns None on any error —
    capture must never jeopardize the scan."""
    try:
        return {
            **_tier_shadow_base(
                ticker, llm_quality, verdict, live_side, claude_analysis,
                grounded_text, news_summary, c, rel_volume, deal_answer=deal_answer),
            "ep_score": None,
            "live_tier": None,
        }
    except Exception as e:  # loud-ok path: telemetry capture must never kill the scan
        logger.debug(f"{ticker}: tier-shadow kill-row capture failed — {e}")
        return None


# ── Large-cap rel_volume floor SHADOW (data_gated_reviews.yaml
# `large_cap_relvol_floor_shadow_evidence`, forward-tracking successor to the
# retrospective `rel_volume_large_cap_floor_evidence` review) ──────────────────
#
# AUDIT-ONLY OBSERVER. THE LINE: this function NEVER mutates `r`, never touches
# score_tier/grade/entry, never skips the alert — it only WRITES ONE audit row
# observing that a future LIVE floor (a separate, later, operator-signed step)
# WOULD have skipped this entry. Call it AFTER score_tier is finally settled
# (post-judge-override, if any) so the observation reflects the real graded
# alert, not a pre-override intermediate value.
#
# Retrospective evidence (rel_volume_large_cap_floor_evidence, entry-aware
# mi_live_trades join): large-cap (ADV$ >= $50M) HIGH EP alerts with
# rel_volume < 0.5 at alert time underperformed sharply vs the >=0.5 control.
# Before any live gate, we need FORWARD (post-shadow-ship) confirmation that
# isn't just a timing artifact: rel_volume = today's cumulative volume / ADV
# (ep_detector.py, computed earlier this scan tick) is mechanically low in the
# first few minutes of the session regardless of real participation. This
# shadow captures rel_volume, ADV$, and the alert's clock time (now_et, the
# scan-tick timestamp) so the offline review can separate genuine
# thin-participation from an early-alert artifact — see
# `large_cap_relvol_floor_shadow_evidence` for the decision matrix.
#
# Gated on LARGE_CAP_RELVOL_FLOOR_SHADOW_ENABLED (default ON — audit-only, so
# safe to default-on; mirrors the ENRICH_SHADOW_ENABLED default-on shadow
# pattern elsewhere in this file). Flag OFF -> zero extra writes, detection
# output byte-identical. Reuses already-computed rel_volume/adv/prev_close
# off `r` — no recompute, no extra DB/API round-trip. Dedup via
# `_audit_dedupe_check` (same in-memory per-scan-day guard as the sibling
# theme/structure axis shadows) since `_judge_shadow` re-runs per 5-min tick
# for every still-open candidate.
#
# PRICE BASIS (advisor-flagged 2026-07-19, fixed before parent commit): both the
# retrospective evidence AND this shadow's own predicate_sql define large-cap as
# `mi_stock_scores.adv_20 * close` — the PRE-GAP price. Using `current_price`
# (today's already-gapped price, ~current_price = prev_close * (1 + gap_pct/100))
# would run every ADV$ figure hot by the gap size and silently admit names the
# retrospective set would have excluded (methodology drift the sibling review's
# 2026-05-18 close-to-close-vs-entry-aware correction already burned us on once).
# `r["prev_close"]` (the same prior-close ep_detector.py used to compute gap_pct
# at candidate-construction time) is the matching basis — use it, not
# current_price. Both raw `adv` and `prev_close` are captured in the payload
# (not just the derived adv_dollar) so the review can reconstruct either
# definition and reconcile against the retrospective cohort exactly.
async def _emit_large_cap_relvol_floor_shadow(r: dict, now_et: datetime) -> None:
    """SHADOW ONLY — see docs/setups/magna53_ep.md change log. Writes ONE
    `filter:large_cap_relvol_floor_shadow` mi_audit_log row when `r` is a HIGH
    alert with ADV$ (adv_20 * prev_close) >= $50M and rel_volume < 0.5. Never
    raises (log_audit_event swallows its own errors); wrapped defensively
    anyway so a bug here can never affect the live alert/entry path.

    ⚠ THE ROWS ARE A CENSORED SAMPLE, NOT A POPULATION. A name at rel_volume
    >= 0.5 returns early and writes NOTHING, so counting these rows can only
    ever tell you that every recorded row is below the floor -- which is the
    emit condition restated, not a finding. Any question of the form "how often
    does a large cap CLEAR the floor" must be asked of `mi_ep_alerts`, never of
    this event. (Answered wrongly from this table once, 2026-09-09, and
    corrected the same day: docs/analysis/large_cap_relvol_floor_shadow_2026-09-09.md.)"""
    try:
        if not env_is_true("LARGE_CAP_RELVOL_FLOOR_SHADOW_ENABLED", default=True):
            return
        if r.get("score_tier") != "HIGH":
            return
        adv = r.get("adv")
        prev_close = r.get("prev_close")
        rel_volume = r.get("rel_volume")
        if adv is None or prev_close is None or rel_volume is None:
            return
        # Defensive float() cast: adv/prev_close/rel_volume are plain Python floats
        # on every known path today (mi_stock_scores.adv_20 is FLOAT, not NUMERIC —
        # so asyncpg never hands back a Decimal here), but a bare `adv * prev_close`
        # would silently no-op (caught by the outer except, no shadow event) rather
        # than compute correctly if a future source ever returned Decimal.
        adv = float(adv)
        prev_close = float(prev_close)
        adv_dollar = adv * prev_close
        rel_volume = float(rel_volume)
        if adv_dollar < 50_000_000 or rel_volume >= 0.5:
            return
        ticker = r["ticker"]
        alert_date = r["alert_date"]
        if not _audit_dedupe_check(ticker, alert_date, "large_cap_relvol_floor_shadow"):
            return
        await log_audit_event(
            "filter:large_cap_relvol_floor_shadow",
            f"{ticker} HIGH rel_vol={rel_volume:.2f}x adv$={adv_dollar:,.0f} "
            f"@ {now_et.strftime('%H:%M')} ET (SHADOW — alert NOT skipped)",
            json.dumps({
                "ticker": ticker,
                "alert_date": alert_date.isoformat(),
                "rel_volume": rel_volume,
                "adv_dollar": round(adv_dollar, 0),
                "adv_20": adv,
                "prev_close": prev_close,
                "alert_timestamp_et": now_et.isoformat(),
                "alert_time_et": now_et.strftime("%H:%M"),
                "score_tier": r["score_tier"],
                "gap_pct": round(r.get("gap_pct") or 0.0, 2),
            }),
        )
    except Exception as _e:
        logger.warning(f"large_cap_relvol_floor_shadow failed for {r.get('ticker')}: {_e}")


# ── #490 RT-1 helpers (design docs/analysis/490_full_realtime_design_2026-07-25.md) ──────────

def _ts_age_s(ts, now_et: datetime) -> "float | None":
    """Age of a (tz-aware Alpaca) timestamp vs now_et, in seconds. None on any failure —
    a bad/naive timestamp must degrade the guard it feeds, never raise on the scan path."""
    if ts is None:
        return None
    try:
        return (now_et - ts).total_seconds()
    except Exception:  # loud-ok: age None → the consuming guard treats the input as stale/unknown
        return None


def _bar_date_et(ts) -> "date | None":
    """ET calendar date of an Alpaca bar timestamp (bars are stamped at bar OPEN — midnight ET
    for daily bars, so the ET date IS the trading date). None-safe."""
    if ts is None:
        return None
    try:
        from agents.market_intelligence.collector import _ET
        return ts.astimezone(_ET).date()
    except Exception:  # loud-ok: unparseable ts → no date match → the §2.1 fail-safe (no cross-check)
        return None


def _alpaca_ref_close(sn: dict, prev_trade_date: "date | None") -> "float | None":
    """§2.1 DATE-KEYED prev_close cross-check reference: whichever Alpaca bar (daily_bar OR
    previous_daily_bar) has bar-date == the known previous trading date. Pre-open that selects
    daily_bar (which still holds T-1 — proven by 190/190 T-2 matches on the OTHER field);
    post-rollover it selects previous_daily_bar. No clock heuristic — the date does the
    selection, so the Alpaca-internal rollover moment can't bite. None = no cross-check
    available (new listing / data gap / neither date matches, incl. holiday-approximation
    misses of `last_trading_day`) → caller keeps the Polygon denominator UNVERIFIED and any
    RT-only admission additionally requires Q3 bar corroboration (design O1 fail-safe)."""
    bar = _alpaca_ref_bar(sn, prev_trade_date)
    return bar[0] if bar else None


def _alpaca_ref_bar(sn: dict, prev_trade_date: "date | None") -> "tuple | None":
    """(close, volume) of the Alpaca bar `_alpaca_ref_close` selects — the SAME date-keyed
    selection (daily_bar first, then previous_daily_bar; bar-date must equal the date), with that
    bar's own volume (None when the feed omits it). #736: the missing-prevDay fill takes close and
    volume from one bar so the two can never come from different days."""
    if prev_trade_date is None:
        return None
    for close_key, ts_key, vol_key in (("daily_bar_close", "daily_bar_ts", "day_volume"),
                                       ("prev_close", "prev_daily_bar_ts", "prev_daily_bar_volume")):
        close = sn.get(close_key)
        if close and _bar_date_et(sn.get(ts_key)) == prev_trade_date:
            return close, sn.get(vol_key)
    return None


# ── #736 missing-prevDay fill (2026-11-27, BUG FIX — no EP rule, threshold or score changed) ──
# The morning after a market holiday Polygon's snapshot carried prevDay.c = 0 on up to 3,482 of
# 13,253 rows (ordinary names: TTC, BG, UFPI), so the candidate build dropped them and they could
# not be EP candidates that morning. A row with NO Polygon prev close is now filled with the close
# (and, when prevDay.v is also missing, the volume) of the KNOWN previous trading date — first the
# date-keyed Alpaca bar, else our stored `mi_daily_closes` row for that same date, else it is
# dropped and counted exactly as before. Never a close from any other date. Rows WITH a Polygon
# prev close are never touched. A filled row carries `prev_close_source` and is always UNVERIFIED
# for the §2.1 RT-only admission path (Q3 bar corroboration required) — an Alpaca fill would
# otherwise "verify" itself against the bar it came from.
PREV_CLOSE_FILL_SRC_ALPACA = "alpaca_ref"
PREV_CLOSE_FILL_SRC_STORED = "stored_daily_close"
_PREV_CLOSE_FILL_MARK = "_prev_close_fill"   # key on a patched snapshot row → the fill source
EP_PREV_CLOSE_FILL_TIMEOUT_S = float(os.environ.get("EP_PREV_CLOSE_FILL_TIMEOUT_S", "12"))
EP_PREV_CLOSE_FILL_DB_TIMEOUT_S = float(os.environ.get("EP_PREV_CLOSE_FILL_DB_TIMEOUT_S", "3"))
# Per-(scan date, fill date) cache: the previous day's closes do not change intra-day, so the fetch
# runs once a morning (normally the first premarket tick), not on every ORB-window tick. A stage that
# FAILED does not mark its tickers done — they are retried next tick (the _corp_action idiom).
# ONE state dict (reset by .clear() when the (scan date, fill date) key changes) — every key is
# created by `_prev_close_fill_state_for`, nowhere else:
#   key           (scan date, fill date) the cache belongs to
#   map           ticker -> (close, volume, source) when filled, None when answered "not found"
#                 OR left unfetched after the cap (a ticker in the map is never asked again)
#   failed        ticks this morning whose fill OR split read had a failed stage (the single cap)
#   split_capped  the SPLIT READ itself crossed the cap -> the fill is off for the day
#   summary_done  the morning's summary audit row is WRITTEN (set only after the write succeeded)
#   summary_inflight / summary_tries   a summary write is running / how many were dispatched
_prev_close_fill_state: dict = {}
# A failed stage is retried on the next tick at most this many times a morning, then the unfilled
# rows are left on today's drop path for the day — an Alpaca/DB/split-reference outage must not
# cost every ORB-window tick the full stage timeout.
EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS = int(os.environ.get("EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS", "2"))
# The summary row is retried on a later tick when its audit write failed, at most this many
# dispatches a morning (a DB outage must not queue one write per ORB tick all day).
_PREV_CLOSE_FILL_SUMMARY_MAX_TRIES = 3


def _prev_close_fill_state_for(key: tuple) -> dict:
    st = _prev_close_fill_state
    if st.get("key") != key:
        st.clear()
        st.update(key=key, map={}, failed=0, split_capped=False,
                  summary_done=False, summary_inflight=False, summary_tries=0)
    return st


def _prev_close_fill_summary_written(scan_date: "date") -> bool:
    """Is this scan date's summary row already written (or given up on)? Lets a no-target tick
    skip resolving the fill date once the morning's row exists."""
    st = _prev_close_fill_state
    key = st.get("key")
    return bool(key and key[0] == scan_date and (
        st.get("summary_done") or st.get("summary_tries", 0) >= _PREV_CLOSE_FILL_SUMMARY_MAX_TRIES))


def _note_prev_close_fill_failure(st: dict, what: str) -> None:
    """Count one failed tick against the single cap; warn once, on the tick that crosses it."""
    st["failed"] += 1
    if st["failed"] == EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS:
        logger.warning(f"#736 prev_close fill: {what} failed {st['failed']} ticks - unfilled rows "
                       f"stay on today's drop path for the rest of the morning")


def _cross_check_prev_date(today: "date", prev_close_date: "str | None") -> "date":
    """The KNOWN previous trading date for the §2.1 Alpaca cross-check (`_alpaca_ref_close`).
    An explicit `prev_close_date` (≠ today) wins; else the exchange calendar's previous session,
    holidays included — the same date the #736 fill uses (`_prev_close_fill_date`). Before
    2026-11-29 this was `last_trading_day(today - 1)` (weekends only), which on a post-holiday
    morning named the holiday, so the cross-check reported "unavailable" all morning; on every
    other morning the two agree (2024-2027: 965 same, the 40 that differ are all post-holiday).
    The outer `last_trading_day` keeps the old weekend roll-back if the calendar library fails
    (its fail-open answer is plain yesterday)."""
    from shared.dates import last_trading_day
    from agents.market_intelligence.trading_calendar import previous_trading_day
    if prev_close_date and prev_close_date != today.isoformat():
        return date.fromisoformat(prev_close_date)
    return last_trading_day(previous_trading_day(today))


def _prev_close_fill_date(today: "date", prev_close_date: "str | None") -> "date | None":
    """The KNOWN previous trading date for the #736 fill. An explicit `prev_close_date` (≠ today)
    wins; else the exchange calendar's previous session, holidays included. NOT the scan's
    `_prev_trade_date` — `last_trading_day` skips weekends only, so on 2026-11-27 it named the
    Thanksgiving holiday, the one date no bar or stored row exists for. None → no fill.
    run_ep_scan calls this ONCE per scan; the calendar walk is a few steps, so it is not memoised."""
    try:
        if prev_close_date and prev_close_date != today.isoformat():
            return date.fromisoformat(prev_close_date)
        from agents.market_intelligence.trading_calendar import previous_trading_day
        return previous_trading_day(today)
    except Exception as e:   # loud-ok: logged; no fill date → today's drop behaviour
        logger.warning(f"#736 prev_close fill date unreadable ({_safe_err(e)}) - no fill this tick")
        return None


def _candidate_skip(ticker: str, known_stock: "set | None", non_stock: "set | None") -> "str | None":
    """The candidate build loop's head filters, in order — ONE copy shared by the build loop and
    the #736 fill's target pick, so an edit to one cannot silently desync the other. Returns
    'skip' (warrant/unit/non-standard symbol), 'non_stock' (ETF etc.), 'unclassified' (not in
    the known-stock set, P2.0b fail-safe) or None (a candidate)."""
    if len(ticker) > MAX_TICKER_LEN or ticker in _SKIP_TICKERS or "." in ticker:
        return "skip"
    if non_stock and ticker in non_stock:
        return "non_stock"
    if known_stock and ticker not in known_stock:
        return "unclassified"
    return None


def _prev_close_fill_targets(snapshots: dict, known_stock: "set | None",
                             non_stock: "set | None") -> dict:
    """Rows the candidate build would drop as prev_close 0/missing — the SAME skip filters
    (`_candidate_skip`) as the build loop's head. A `prevDay` that is not a dict is left alone (the
    loop counts that as a raise today)."""
    out = {}
    for ticker, snap in snapshots.items():
        try:
            if _candidate_skip(ticker, known_stock, non_stock):
                continue
            if not isinstance(snap, dict):
                continue
            pd = snap.get("prevDay", {})
            if not isinstance(pd, dict) or pd.get("c", 0):
                continue
            out[ticker] = snap
        except Exception:  # loud-ok: a malformed row is left to the build loop, which counts it as a raise (#635 F8)
            continue
    return out


async def _load_stored_daily_closes(d: "date", tickers: list) -> list:
    """ONE batched read of our stored closes for exactly date `d` (never another date)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT ticker, close, volume FROM mi_daily_closes "
            "WHERE trade_date = $1 AND ticker = ANY($2::text[])",
            d, list(tickers))


async def _fill_missing_prev_closes(rows: dict, scan_date: "date",
                                    fill_date: "date | None") -> "tuple[dict, dict]":
    """#736: fill the prev close of `rows` (ticker → snapshot row with prevDay.c 0/missing) from the
    known previous trading date. Returns ({ticker: patched snapshot row}, {"alpaca": n, "stored": n}).
    A patched row is a NEW dict (the shared snapshot is never mutated) with prevDay.c and prevDay.v
    filled (v = the matched bar/row's own volume; Polygon's prevDay.v only when the source has
    none, resolved ONCE when the match is made) and `_PREV_CLOSE_FILL_MARK` set. A row whose volume
    is still unknown is not filled — it stays a counted no-prev-close drop, never a silent
    volume-floor reject. Bounded (one wait_for per stage) and NEVER raises: any failure leaves that
    row on today's drop path. ONE budget: once the shared failed-tick cap is reached (by a fill
    stage or the split read), a ticker not yet in the map is marked answered WITHOUT a fetch — the
    fill is off for the day; closes already in the map are still applied."""
    counts = {"alpaca": 0, "stored": 0}
    if not rows or fill_date is None:
        return {}, counts
    try:
        st = _prev_close_fill_state_for((scan_date, fill_date))
        fmap = st["map"]

        def _poly_vol(t):
            return (rows[t].get("prevDay") or {}).get("v") or 0

        todo = [t for t in rows if t not in fmap]
        if todo and st["failed"] >= EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS:
            for t in todo:   # the budget is spent: no fetch, today's drop (review S1, 2026-11-29)
                fmap[t] = None
            todo = []
        if todo:
            clean, found = True, {}
            try:
                from agents.market_intelligence import collector
                stats: dict = {}
                snaps = await asyncio.wait_for(
                    collector.get_alpaca_snapshots_batch(
                        todo, concurrency=EP_RT_UNIVERSE_CONCURRENCY, stats=stats,
                        max_consecutive_failures=3),
                    timeout=EP_PREV_CLOSE_FILL_TIMEOUT_S)
                clean = not stats.get("batches_failed")
                for t in todo:
                    sn = (snaps or {}).get(t)
                    bar = _alpaca_ref_bar(sn, fill_date) if sn else None
                    v = (bar[1] or _poly_vol(t)) if bar else 0
                    if v:
                        found[t] = (float(bar[0]), v, PREV_CLOSE_FILL_SRC_ALPACA)
            except Exception as e:   # loud-ok: logged; the stored stage below still runs
                clean = False
                logger.warning(f"#736 prev_close fill: Alpaca stage failed ({_safe_err(e)})")
            rest = [t for t in todo if t not in found]
            if rest:
                try:
                    db_rows = await asyncio.wait_for(_load_stored_daily_closes(fill_date, rest),
                                                     timeout=EP_PREV_CLOSE_FILL_DB_TIMEOUT_S)
                    for r in db_rows or []:
                        t, close, vol = r["ticker"], r["close"], r["volume"]
                        if t not in rows:
                            continue
                        v = vol or _poly_vol(t)
                        if close and close > 0 and v:
                            found.setdefault(t, (float(close), v, PREV_CLOSE_FILL_SRC_STORED))
                except Exception as e:   # loud-ok: logged; unfilled rows keep today's drop behaviour
                    clean = False
                    logger.warning(f"#736 prev_close fill: stored-close stage failed "
                                   f"({_safe_err(e)})")
            fmap.update(found)
            if not clean:
                _note_prev_close_fill_failure(st, "a fill stage")
            if clean or st["failed"] >= EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS:
                for t in todo:
                    fmap.setdefault(t, None)   # answered (not found) — never asked again this morning

        patched = {}
        for t, snap in rows.items():
            f = fmap.get(t)
            if not f:
                continue
            close, v, src = f
            pd = snap.get("prevDay") or {}
            patched[t] = {**snap, "prevDay": {**pd, "c": close, "v": v}, _PREV_CLOSE_FILL_MARK: src}
            counts["alpaca" if src == PREV_CLOSE_FILL_SRC_ALPACA else "stored"] += 1
        return patched, counts
    except Exception as e:   # loud-ok: logged; the whole fill degrades to today's drop behaviour
        logger.warning(f"#736 prev_close fill failed ({_safe_err(e)}) - rows stay dropped")
        return {}, {"alpaca": 0, "stored": 0}


def _prev_close_fill_summary_once(st: dict, rows: dict, scan_date: "date", fill_date: "date",
                                  *, n_snapshots: int = 0, n_split_held: int = 0) -> None:
    """#736 telemetry: ONE durable, non-paging audit row per scan morning (per process — a restart
    writes another), dispatched on the FIRST settled tick: every row of `rows` answered (filled or
    not found), or the retry cap reached. `rows` empty settles at once, so a morning with NO
    missing prev close still gets its row (`n_targets` 0; `n_snapshots` says how much the scan
    saw) — a missing row then means the fill did not run, not "nothing to fill". Targets that only
    appear on later ticks are not counted. Counts by source over the fill map at that tick:
    alpaca_ref / stored_daily_close / not_found.
    `summary_done` is set only AFTER the write succeeded; a failed write is retried on a later
    tick, at most `_PREV_CLOSE_FILL_SUMMARY_MAX_TRIES` dispatches a morning. `ep_prev_close_fill_
    summary` is a plain info event (no `_error` suffix, in no alert list). Fire-and-forget with a
    strong ref; NEVER raises into the scan."""
    try:
        if (st["summary_done"] or st["summary_inflight"]
                or st["summary_tries"] >= _PREV_CLOSE_FILL_SUMMARY_MAX_TRIES):
            return
        fmap = st["map"]
        if not (all(t in fmap for t in rows) or st["failed"] >= EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS):
            return
        by_src = {PREV_CLOSE_FILL_SRC_ALPACA: 0, PREV_CLOSE_FILL_SRC_STORED: 0, "not_found": 0}
        for f in fmap.values():
            by_src[f[2] if f else "not_found"] += 1
        pending = sum(1 for t in rows if t not in fmap)
        summary = (f"prev_close fill {scan_date} (prior session {fill_date}): "
                   f"{by_src[PREV_CLOSE_FILL_SRC_ALPACA]} alpaca_ref, "
                   f"{by_src[PREV_CLOSE_FILL_SRC_STORED]} stored_daily_close, "
                   f"{by_src['not_found']} not_found, {pending} unanswered")
        detail = json.dumps({**by_src, "n_unanswered": pending, "n_targets": len(rows),
                             "n_split_held": n_split_held, "n_snapshots": n_snapshots,
                             "failed_ticks": st["failed"], "scan_date": scan_date.isoformat(),
                             "fill_date": fill_date.isoformat()})
        key = st["key"]

        async def _write() -> None:
            ok = False
            try:
                # log_audit_event never raises; it returns False when the write was swallowed
                ok = (await log_audit_event("ep_prev_close_fill_summary", summary, detail)) is not False
            except Exception as e:   # loud-ok: telemetry only; retried on a later tick
                logger.warning(f"#736 prev_close fill summary write failed ({_safe_err(e)})")
            finally:
                if st.get("key") == key:   # the dict is reused across mornings (.clear())
                    st["summary_inflight"] = False
                    st["summary_done"] = ok

        st["summary_inflight"] = True
        st["summary_tries"] += 1
        _t = asyncio.create_task(_write())
        _WATCHDOG_BG_TASKS.add(_t)
        _t.add_done_callback(_WATCHDOG_BG_TASKS.discard)
    except Exception as e:   # loud-ok: telemetry only; the scan must not notice
        logger.warning(f"#736 prev_close fill summary dispatch failed ({_safe_err(e)})")


async def _prev_close_fill_split_holds(today: "date", st: dict) -> "set[str] | None":
    """The §2.2 split set for the fill, or None (= do not fill this tick). Never raises.
    A failed / timed-out read counts against the SAME per-morning cap as the fill stages
    (`st["failed"]`). Once the cap is reached the reference is not read again here: only a split
    set already cached for today is returned, so a hanging reference cannot cost every ORB tick
    the timeout. When THIS read is what crossed the cap, `st["split_capped"]` is set and the fill
    stays off for the rest of the day, even if a later split read succeeds elsewhere."""
    if st["split_capped"] or (
            st["failed"] >= EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS and _corp_action_date != today):
        return None
    try:
        holds = await asyncio.wait_for(_corp_action_holds_today(today),
                                       timeout=EP_PREV_CLOSE_FILL_TIMEOUT_S)
    except Exception as e:   # loud-ok: logged; None → no fill this tick (today's drop)
        logger.warning(f"#736 prev_close fill: split reference failed ({_safe_err(e)})")
        holds = None
    if holds is None:
        _note_prev_close_fill_failure(st, "the split reference")
        if st["failed"] >= EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS:
            st["split_capped"] = True   # strict: the split read crossing the cap keeps the fill off for the day
    return holds


# §2.2 corporate-action (split) guard — one Polygon reference call per morning, cached for the
# day. A FAILED fetch is NOT cached (retried next tick) so a transient reference outage falls
# back to the 0.5% cross-check alone for that tick only (today's protection level).
_corp_action_date: "date | None" = None
_corp_action_set: "set[str] | None" = None


async def _corp_action_holds_today(today: "date") -> "set[str] | None":
    global _corp_action_date, _corp_action_set
    if _corp_action_date == today:
        return _corp_action_set
    from agents.market_intelligence import collector
    holds = await collector.get_splits_today(today.isoformat())
    if holds is not None:
        _corp_action_date, _corp_action_set = today, holds
    return holds


# §4 halt quarantine session state — per-day in-memory set of tickers seen with a FRESH print
# this RTH session (distinguishes "halted mid-morning" from "just thin"). Wiped on date change
# and on container restart (restart → nothing is halt_suspect until re-observed — fail-open to
# today's delayed-fallback semantics, never a false quarantine).
_rt_fresh_seen_date: "date | None" = None
_rt_fresh_seen: set = set()


def _rt_track_fresh_prints(snaps: dict, now_et: datetime) -> None:
    """Record every ticker whose latest_trade is fresh (age ≤ EP_RT_HALT_TRADE_AGE_S) this RTH
    session. Called once per rt fetch BEFORE halt-suspect evaluation."""
    global _rt_fresh_seen_date, _rt_fresh_seen
    if _is_premarket(now_et):
        return
    adate = now_et.date()
    if _rt_fresh_seen_date != adate:
        _rt_fresh_seen = set()
        _rt_fresh_seen_date = adate
    for sym, sn in snaps.items():
        age = _ts_age_s(sn.get("price_ts"), now_et)
        if age is not None and age <= EP_RT_HALT_TRADE_AGE_S:
            _rt_fresh_seen.add(sym)


def _is_halt_suspect(ticker: str, sn: dict, now_et: datetime) -> bool:
    """§4: RTH-only heuristic — latest_trade frozen (age > EP_RT_HALT_TRADE_AGE_S) AND the quote
    is invalid-or-stale (Q1/Q2 fail), for a name that had a fresh print earlier this session.
    A halt_suspect cannot be RT-only admitted this tick; it re-admits naturally at the next
    5-min tick once prints/quotes refresh (post-resume ORB mechanics stay the real backstop)."""
    if _is_premarket(now_et) or ticker not in _rt_fresh_seen:
        return False
    trade_age = _ts_age_s(sn.get("price_ts"), now_et)
    if trade_age is None or trade_age <= EP_RT_HALT_TRADE_AGE_S:
        return False
    bid, ask = sn.get("bid"), sn.get("ask")
    quote_valid = bid is not None and ask is not None and bid > 0 and ask > bid
    quote_age = _ts_age_s(sn.get("quote_ts"), now_et)
    quote_fresh = quote_age is not None and quote_age <= EP_RT_QUOTE_MAX_AGE_RTH_S
    return not (quote_valid and quote_fresh)


def _q3_bar_corroborated(sn: dict, prev_close: float, now_et: datetime) -> bool:
    """Q3 — bar corroboration, REQUIRED for every RT-ONLY admission (extends the shipped
    never-loosen rule): minute_bar present, volume > 0, bar age ≤ EP_RT_BAR_MAX_AGE_S, and
    bar-close gap ≥ MIN_GAP_PCT − 0.5pp. Consolidated minute bars exclude most condition-coded
    prints per SIP aggregation rules — a phantom print cannot mint a qualifying bar with
    volume behind it. No name enters the scored cohort on one print alone."""
    mb_close = sn.get("minute_close")
    if not mb_close or not (sn.get("minute_volume") or 0) > 0 or not prev_close:
        return False
    bar_age = _ts_age_s(sn.get("minute_ts"), now_et)
    if bar_age is None or bar_age > EP_RT_BAR_MAX_AGE_S:
        return False
    return (mb_close - prev_close) / prev_close * 100 >= MIN_GAP_PCT - 0.5


def _sustain_ok(series: "list | None", prev_close: float, bars: int) -> "tuple[bool | None, dict]":
    """#490 — did the >=MIN_GAP_PCT level HOLD for the last `bars` consecutive minutes?

    `series` = [(HH:MM, close), ...] oldest->newest. Returns (verdict, detail):
      True  — the last `bars` real bars all closed >= MIN_GAP_PCT
      False — they did not
      None  — UNDECIDABLE (no series, or fewer than `bars` real bars available)

    ⚠ `None` is not a rejection and callers must not treat it as one. Pre-market bars are genuinely
    sparse (SCL had no 09:30 bar at all), and a rule that silently converted "no data" into "reject"
    would become "reject everything pre-market" — a far bigger change than the one signed.
    """
    if bars <= 1:
        return None, {"reason": "disabled"}
    if not series:
        return None, {"reason": "no_bars"}
    window = series[-bars:]
    if len(window) < bars:
        return None, {"reason": "too_few_bars", "have": len(window), "need": bars}
    gaps = [round((c - prev_close) / prev_close * 100, 2) for _hhmm, c in window]
    return (all(g >= MIN_GAP_PCT for g in gaps),
            {"gaps": gaps, "minutes": [hhmm for hhmm, _c in window]})


def _rt_quality_read(sn: dict, prev_close: float, now_et: datetime,
                     rt_only: bool) -> "tuple[float | None, str | None, dict]":
    """§3 tick-quality guards Q1-Q4 on one rt snapshot. Returns (price, reject_reason, meta).

    price None + reason None  → no usable rt read at all (silent per-ticker delayed fallback).
    price None + reason set   → a LOUD guard rejection (caller emits ep_rt_tick_quality_reject
                                with the reason enum: no_quote | crossed_quote | outside_band |
                                stale_quote | no_bar_confirm | insane_gap).
    price set                 → the accepted rt price (latest_trade, or the fresh minute-bar
                                close when Q1 rejected the print — meta['basis']).

    Q1 (NBBO band) runs only on a VALID (bid>0, ask>bid) and FRESH (Q2: ≤300s pre-open / ≤30s
    RTH) quote; without one, Q1 is unavailable and Q3 governs admission. `rt_only=True` makes
    Q3 mandatory (every universe admission); rt_only=False (an already-delayed-corroborated
    Pass-2 candidate) skips the mandatory-Q3 clause."""
    meta: dict = {"q1_pass": False, "q3_pass": False, "basis": "latest_trade",
                  "quote_state": None, "minute_close": sn.get("minute_close")}
    price = sn.get("price")
    bid, ask = sn.get("bid"), sn.get("ask")
    if bid is None or ask is None:
        quote_state = "missing"
    elif not (bid > 0 and ask > bid):
        quote_state = "invalid"   # one-sided, zero, crossed/locked — the phantom-cross vector
    else:
        q_max_age = EP_RT_QUOTE_MAX_AGE_PREOPEN_S if _is_premarket(now_et) else EP_RT_QUOTE_MAX_AGE_RTH_S
        q_age = _ts_age_s(sn.get("quote_ts"), now_et)
        quote_state = "fresh" if (q_age is not None and q_age <= q_max_age) else "stale"
    meta["quote_state"] = quote_state
    q3_pass = _q3_bar_corroborated(sn, prev_close, now_et)
    meta["q3_pass"] = q3_pass

    if not price:
        # No trade print — a fresh corroborating bar can still carry the read; else silent fallback.
        if q3_pass:
            price = sn.get("minute_close")
            meta["basis"] = "minute_bar"
        else:
            return None, None, meta
    elif quote_state == "fresh":
        mid = (bid + ask) / 2
        band = max(EP_RT_QBAND_PCT / 100 * mid, 0.01)
        if (bid - band) <= price <= (ask + band):
            meta["q1_pass"] = True
        elif q3_pass:
            # Print outside the band (likely late-reported / condition-coded / off-exchange odd
            # print) → fall through to the fresh minute-bar close.
            price = sn.get("minute_close")
            meta["basis"] = "minute_bar"
        else:
            return None, "outside_band", meta
    # quote_state stale/invalid/missing → Q1 skipped (unavailable) → Q3 governs admission below.

    rt_gap = (price - prev_close) / prev_close * 100
    meta["rt_gap"] = rt_gap
    # Q4 — absolute insanity bound (replaces the 30pp delta clamp for the universe path, which
    # structurally rejected the NVVE +95% class): hard-reject only rt_gap > EP_RT_INSANE_GAP_PCT
    # or price outside [0.25×, 4×] prev_close UNLESS Q1 AND Q3 both pass (a real +100% mover has
    # a real NBBO and real printed bars).
    if (rt_gap > EP_RT_INSANE_GAP_PCT or price < 0.25 * prev_close or price > 4 * prev_close) \
            and not (meta["q1_pass"] and q3_pass):
        return None, "insane_gap", meta
    if rt_only and not q3_pass:
        # Q3 mandatory — name the most-informative failed guard: a band-passed fresh print that
        # merely lacks the bar is no_bar_confirm; an uncheckable print is named by its quote gap.
        reason = ("no_bar_confirm" if quote_state == "fresh"
                  else {"missing": "no_quote", "invalid": "crossed_quote", "stale": "stale_quote"}[quote_state])
        return None, reason, meta
    return price, None, meta


def _delayed_gap_for(snap: "dict | None", prev_close: float) -> "float | None":
    """The delayed (Polygon snapshot) gap for a ticker — same price chain as the Pass-1 loop
    (min.c → day.o → lastTrade.p). None when no delayed price exists (the pure rt-only class)."""
    if not snap or not prev_close:
        return None
    current = (snap.get("min", {}).get("c")
               or snap.get("day", {}).get("o")
               or snap.get("lastTrade", {}).get("p", 0))
    if not current:
        return None
    return (current - prev_close) / prev_close * 100


_SESSION_MINUTES = 390  # 6.5-hour regular session (shared by Pass-1 + the Pass-0 admit path)


def _snap_today_volume(snap: dict) -> float:
    """Today's traded volume off an already-fetched snapshot: day.v for the
    regular session, min.av accumulated (includes pre-market) as fallback.
    SINGLE SOURCE for this read (#584) — shared by `_snap_candidate` (the live
    pipeline's volume) and the universe-floor shadow's same-day liquidity
    columns, so the shadow's "today volume" can never drift from the value the
    scan itself acts on. Pure dict read, no I/O."""
    return snap.get("day", {}).get("v", 0) or snap.get("min", {}).get("av", 0) or 0


def _snap_candidate(ticker: str, snap: dict, prev_close: float, current_price: float,
                    gap_pct: float, adv_map: dict, minutes_since_open: "int | None") -> dict:
    """Build the Pass-1 candidate dict for one ticker (#490 RT-1 extraction — shared verbatim
    by the delayed Pass-1 loop and the Pass-0 universe admission path so the two can never
    drift). Output-identical to the pre-#490 inline block (freeze-tested)."""
    # Volume: day.v for regular session, min.av for accumulated (includes pre-mkt)
    today_volume = _snap_today_volume(snap)
    adv = adv_map.get(ticker)
    # prevDay.v as temporary placeholder — proper 20-day ADV computed later for non-universe stocks
    adv_source = "rs_universe" if adv else "pending"
    if not adv:
        adv = snap.get("prevDay", {}).get("v") or None

    raw_rvol = round((today_volume / adv), 2) if adv and adv > 0 else None
    # Open intensity: projected full-day RVOL = raw_rvol * (390 / min_elapsed)
    # Gate: only project after 15 minutes (9:45 AM). The opening 15 minutes are
    # structurally dense — every stock shows 10-30x projected RVOL at 9:31 AM
    # regardless of real institutional interest. Before the gate, use raw RVOL.
    open_intensity = None
    if raw_rvol is not None and minutes_since_open and today_volume > 0:
        if minutes_since_open >= 15:
            open_intensity = round(raw_rvol * (_SESSION_MINUTES / minutes_since_open), 1)
        # else: intensity stays None — vol filter uses raw_rvol pre-9:45

    cand = {
        "ticker": ticker,
        "prev_close": prev_close,
        "current_price": current_price,
        "gap_pct": round(gap_pct, 2),
        "today_volume": today_volume,
        # #605: the MIN_PREV_DAY_VOLUME gate's compared value, persisted per candidate
        # (previously existed only inside the #570 reason STRING on floor-fail rows).
        "prev_day_volume": snap.get("prevDay", {}).get("v", 0) or 0,
        "adv": adv,
        "adv_source": adv_source,
        "rel_volume": raw_rvol,
        "projected_vol_multiple": open_intensity,  # field name kept for DB compat
        "gap_pct_delayed": round(gap_pct, 2),   # #489 Pass-1 delayed gap (both readings kept)
        "price_source": "polygon_delayed",       # Pass-2/Pass-0 overwrite when the rt gap decides
    }
    _fill_src = snap.get(_PREV_CLOSE_FILL_MARK)
    if _fill_src:
        cand["prev_close_source"] = _fill_src   # #736: only on a filled row (others byte-identical)
    return cand


async def _apply_rt_universe_overlay(candidates: list[dict], rt_universe: list, snapshots: dict,
                                     adv_map: dict, minutes_since_open: "int | None",
                                     now_et: datetime,
                                     prev_trade_date: "date | None", *,
                                     declined_out: "dict | None" = None) -> "tuple[list[dict], dict | None]":
    """#490 Pass-0 — full-universe real-time overlay (design §5.1). ONE Alpaca SIP fetch of the
    whole RT universe per tick (the watchdog + Pass-2 reuse the returned map — one fetch, not
    three). For every universe ticker NOT already a Pass-1 candidate whose rt gap crosses the
    real MIN_GAP_PCT floor: run the §2 prev_close guards (date-keyed cross-check, split hold) +
    §3 Q1-Q4 tick-quality (Q3 mandatory — RT-only admission) + §4 halt quarantine, then
      - SHADOW (`ep_rt_universe_authoritative` off, default): emit `ep_rt_universe_catch`
        audit-only (digest surfacing per the 7/21 noise ruling) — NOT admitted, no LLM spend;
      - AUTHORITATIVE (operator-flipped, RT-3): ADMIT it as a real candidate
        (price_source='alpaca_sip_universe'; rt price faces MIN_GAP_PCT directly).
    Polygon prevDay.c stays the SOLE gap denominator (§2). Every failure rung degrades to the
    hybrid path (§5.3): per-ticker miss → that ticker stays delayed; batch failure →
    ep_rt_universe_degraded; whole-fetch failure / budget breach → today's shadow-hybrid +
    deduped Telegram via maybe_alert_api_failure. NEVER raises. Returns (candidates, snaps|None).

    Master flag OFF (deploy default) → pure no-op, candidates returned unchanged (freeze-tested
    byte-identical).

    #643: `declined_out`, when passed, is filled at every point this function DECLINES a ticker
    that had already cleared the raw_gap >= MIN_GAP_PCT check — `declined_out[ticker] = "<event>"`
    naming the guard that refused it. Callers thread the SAME dict into `_rt_miss_watchdog` (same
    tick) so a deliberate decline is never re-reported as a delay-missed EP (the BGSI 2026-09-11
    defect — #643). A keyword-only OUT param rather than a bigger return tuple: this function has
    multiple early returns and a new positional element would need touching all of them correctly."""
    if not (EP_RT_UNIVERSE_ENABLED and EP_RT_PASS2_ENABLED) or not rt_universe:
        return candidates, None
    try:
        from agents.market_intelligence import collector
        authoritative = await get_runtime_toggle(
            "ep_rt_universe_authoritative", "EP_RT_UNIVERSE_AUTHORITATIVE", default=False)
        # #490 sustain rule — own toggle so it reverts in ~60s with no deploy, independent of the
        # authority flip. Default OFF = byte-identical to today.
        _sustain_on = await get_runtime_toggle(
            "ep_rt_sustain_enabled", "EP_RT_SUSTAIN_ENABLED", default=False)
        _sustain_bars: dict = {}   # per-TICK memo: one bar request per ticker, not per check
        stats: dict = {}
        try:
            snaps = await asyncio.wait_for(
                collector.get_alpaca_snapshots_batch(
                    [t for t, _ in rt_universe],
                    concurrency=EP_RT_UNIVERSE_CONCURRENCY, stats=stats),
                timeout=EP_RT_UNIVERSE_TIMEOUT_S)
        except Exception as e:
            # §5.3 rung 3 — whole-fetch failure / total budget breach → the tick runs EXACTLY
            # today's shadow-hybrid; sustained outage is loud within one dedup window (#370 idiom).
            from agents.market_intelligence.llm_health import maybe_alert_api_failure
            logger.warning(f"#490 Pass-0 universe fetch failed — hybrid tick: {e}")
            await maybe_alert_api_failure("alpaca", e, context="ep_rt_universe")
            return candidates, None
        # #490 gate-1 diagnostic (2026-08-02): per-tick RT snapshot COVERAGE, logged
        # UNCONDITIONALLY. The degraded event below only fires on a whole-BATCH failure, so a tick
        # where every batch succeeded but individual symbols came back empty was invisible — and
        # `price = sn.get("price"); if not price: continue` below drops those symbols with ZERO
        # telemetry. That silent path is the leading explanation for the 5 unexplained gate-1
        # misses (QMCO/QURE/SCL 7/29, DY 7/30, VECO 7/31), each of which passed every universe
        # filter, was liquid and CS-classified, and yet produced no ep_rt_* event of any kind.
        # Audit-only, one row per tick (~36/day in window). See
        # docs/analysis/490_rt2_shadow_packet_2026-08-02.md.
        try:
            _uni_n, _snap_n = len(rt_universe), len(snaps or {})
            _missing = [t for t, _ in rt_universe if t not in (snaps or {})]
            await log_audit_event(
                "ep_rt_universe_coverage",
                f"RT snapshot coverage {_snap_n}/{_uni_n} "
                f"({100.0 * _snap_n / _uni_n if _uni_n else 0:.1f}%), "
                f"{len(_missing)} symbol(s) absent @ {now_et:%H:%M} ET",
                json.dumps({"universe": _uni_n, "returned": _snap_n,
                            "missing_count": len(_missing),
                            "missing_sample": sorted(_missing)[:40],
                            "batches_failed": stats.get("batches_failed"),
                            "tick_et": now_et.strftime("%H:%M"),
                            "authoritative": authoritative}))
        except Exception as _ce:   # loud-ok: diagnostics must never break the scan
            logger.warning(f"#490 coverage telemetry failed (non-fatal): {_ce}")

        if stats.get("batches_failed"):
            # §5.3 rung 2 — those symbols degrade per rung 1; the rest stay RT.
            await log_audit_event(
                "ep_rt_universe_degraded",
                f"RT universe fetch degraded: {stats['batches_failed']}/{stats.get('batches_total')} "
                f"batches failed, {len(rt_universe) - len(snaps)} symbols missing @ {now_et:%H:%M} ET",
                json.dumps({"batches_failed": stats["batches_failed"],
                            "batches_total": stats.get("batches_total"),
                            "symbols_missing": len(rt_universe) - len(snaps),
                            "tick_et": now_et.strftime("%H:%M")}))
        if not snaps:
            return candidates, None
        _rt_track_fresh_prints(snaps, now_et)   # §4 — before any suspect evaluation this tick
        holds = await _corp_action_holds_today(now_et.date())
        adate = now_et.date()
        in_candidates = {c["ticker"] for c in candidates}
        for tkr, pc in rt_universe:
            if tkr in in_candidates or not pc:
                continue   # the candidate cohort is Pass-2's job (cross-check + floor, one place)
            sn = snaps.get(tkr)
            if not sn:
                continue   # rung 1: per-ticker symbology miss → hybrid semantics (fail-safe)
            price = sn.get("price")
            if not price:
                # #490: the snapshot came back for this symbol but carries no price. Distinct from
                # "absent from the response" (counted above) — both were previously silent.
                if _audit_dedupe_check(tkr, adate, "ep_rt_no_price"):
                    await log_audit_event(
                        "ep_rt_no_price",
                        f"{tkr} in RT universe but snapshot carries no price @ {now_et:%H:%M} ET",
                        json.dumps({"ticker": tkr, "tick_et": now_et.strftime("%H:%M")}))
                continue
            raw_gap = (price - pc) / pc * 100
            if raw_gap < MIN_GAP_PCT:
                continue   # guards are evaluated only on the would-be-catch set (bounded events)
            # §2.2 — corporate-action hold: a split effective today makes "settled yesterday"
            # vendor-ambiguous; no RT-only admission that day.
            if holds and tkr in holds:
                if _audit_dedupe_check(tkr, adate, "ep_rt_corp_action_hold"):
                    await log_audit_event(
                        "ep_rt_corp_action_hold",
                        f"{tkr} split effective today — RT-only admission held (delayed-path semantics)",
                        json.dumps({"ticker": tkr, "rt_gap": round(raw_gap, 2),
                                    "tick_et": now_et.strftime("%H:%M")}))
                if declined_out is not None:
                    declined_out[tkr] = "ep_rt_corp_action_hold"
                continue
            # §4 — halt quarantine: frozen print + dead quote on a previously-fresh name.
            if _is_halt_suspect(tkr, sn, now_et):
                if _audit_dedupe_check(tkr, adate, "ep_rt_halt_suspect"):
                    await log_audit_event(
                        "ep_rt_halt_suspect",
                        f"{tkr} rt {raw_gap:.1f}% but print frozen + quote dead @ {now_et:%H:%M} ET — "
                        f"no RT-only admission this tick",
                        json.dumps({"ticker": tkr, "rt_gap": round(raw_gap, 2),
                                    "trade_age_s": _ts_age_s(sn.get("price_ts"), now_et),
                                    "tick_et": now_et.strftime("%H:%M")}))
                if declined_out is not None:
                    declined_out[tkr] = "ep_rt_halt_suspect"
                continue
            # §2.1 — date-keyed prev_close cross-check (Polygon prevDay.c stays the denominator).
            a_ref = _alpaca_ref_close(sn, prev_trade_date)
            # #736: a filled denominator is never verified — an Alpaca fill would match itself
            _pc_fill = (snapshots.get(tkr) or {}).get(_PREV_CLOSE_FILL_MARK)
            if _pc_fill == PREV_CLOSE_FILL_SRC_ALPACA:
                a_ref = None
            if a_ref is not None and abs(a_ref - pc) / pc * 100 > 0.5:
                if _audit_dedupe_check(tkr, adate, "ep_rt_prev_close_mismatch"):
                    await log_audit_event(
                        "ep_rt_prev_close_mismatch",
                        f"{tkr} prev_close alpaca {a_ref} vs polygon {pc} (date-keyed) — using delayed",
                        json.dumps({"ticker": tkr, "alpaca": a_ref, "polygon": pc,
                                    "prev_trade_date": prev_trade_date.isoformat() if prev_trade_date else None,
                                    "tick_et": now_et.strftime("%H:%M")}))
                if declined_out is not None:
                    declined_out[tkr] = "ep_rt_prev_close_mismatch"
                continue   # degrade to delayed semantics — exactly today's fail direction
            # §3 — Q1-Q4; Q3 is ALWAYS mandatory here (every one of these is an RT-only admission;
            # an unverified prev_close (a_ref None) is covered by the same mandatory Q3, per §2.1).
            rt_price, reject, meta = _rt_quality_read(sn, pc, now_et, rt_only=True)
            if rt_price is None:
                if reject:
                    if declined_out is not None:
                        declined_out[tkr] = "ep_rt_tick_quality_reject"
                    if _audit_dedupe_check(tkr, adate, "ep_rt_tick_quality_reject"):
                        await log_audit_event(
                            "ep_rt_tick_quality_reject",
                            f"{tkr} rt {raw_gap:.1f}% REJECTED ({reject}) @ {now_et:%H:%M} ET",
                            json.dumps({"ticker": tkr, "reason": reject, "rt_gap": round(raw_gap, 2),
                                        "quote_state": meta.get("quote_state"),
                                        "tick_et": now_et.strftime("%H:%M")}))
                continue
            rt_gap = (rt_price - pc) / pc * 100
            if rt_gap < MIN_GAP_PCT:
                # #490: BENIGN (the name crossed, then the accepted price fell back under the
                # floor) — but previously silent, so it was indistinguishable from a data gap.
                # Naming it is what lets gate 1's misses be attributed rather than guessed at.
                if _audit_dedupe_check(tkr, adate, "ep_rt_retreated_below_floor"):
                    await log_audit_event(
                        "ep_rt_retreated_below_floor",
                        f"{tkr} raw {raw_gap:.1f}% but accepted price reads {rt_gap:.1f}% "
                        f"(< {MIN_GAP_PCT:.0f}% floor) @ {now_et:%H:%M} ET — no catch",
                        json.dumps({"ticker": tkr, "raw_gap": round(raw_gap, 2),
                                    "accepted_gap": round(rt_gap, 2),
                                    "basis": meta.get("basis"),
                                    "tick_et": now_et.strftime("%H:%M")}))
                if declined_out is not None:
                    declined_out[tkr] = "ep_rt_retreated_below_floor"
                continue
            # ── #490 SUSTAIN gate (operator-signed 2026-08-02, N=3) ──────────────────────
            # Runs HERE, at the would-be-catch, because the set is tiny (~0-3 symbols a tick) so a
            # short batched bar request is cheap — and because deciding admission anywhere else
            # would split the decision from its evidence. `_sustain_bars` memoises per TICK, so a
            # second catch in the same tick costs nothing.
            # FAIL-OPEN on an undecidable verdict: no bars / too few bars => today's behaviour.
            # That is the operator's own pre-market case; converting "no data" into "reject" would
            # silently become "reject everything pre-market".
            if _sustain_on and EP_RT_SUSTAIN_BARS > 1:
                if tkr not in _sustain_bars:
                    try:
                        from agents.market_intelligence.collector import get_alpaca_minute_closes
                        _fetched = await get_alpaca_minute_closes(
                            [tkr], now_et, lookback_min=EP_RT_SUSTAIN_LOOKBACK_MIN)
                        _sustain_bars[tkr] = _fetched.get(tkr)
                    except Exception as _se:   # loud-ok: rule unavailable -> fall through, never block
                        logger.warning(f"#490 sustain bars fetch failed for {tkr}: {_se}")
                        _sustain_bars[tkr] = None
                _held, _sd = _sustain_ok(_sustain_bars.get(tkr), pc, EP_RT_SUSTAIN_BARS)
                if _held is False:
                    # REJECTED. Logged by name so dropped candidates stay auditable — a rule whose
                    # rejects are invisible cannot be judged later (pre-committed watch item).
                    if _audit_dedupe_check(tkr, adate, "ep_rt_sustain_reject"):
                        await log_audit_event(
                            "ep_rt_sustain_reject",
                            f"{tkr} rt {rt_gap:.1f}% but the level did NOT hold "
                            f"{EP_RT_SUSTAIN_BARS} consecutive bars @ {now_et:%H:%M} ET — no catch",
                            json.dumps({"ticker": tkr, "rt_gap": round(rt_gap, 2),
                                        "bars_required": EP_RT_SUSTAIN_BARS,
                                        "tick_et": now_et.strftime("%H:%M"), **_sd}))
                    # #643: BGSI 2026-09-11 — this is the exact defect. The watchdog does not
                    # consult the overlay's own rejections, so a name declined HERE was silently
                    # re-reported as "delay-missed EP" at the same tick.
                    if declined_out is not None:
                        declined_out[tkr] = "ep_rt_sustain_reject"
                    continue
                if _held is None:
                    # #643: deliberately NOT recorded in `declined_out`. This site does not
                    # `continue` — it falls through to the catch below, and its own message says
                    # "admitted on today's behaviour". Calling it a decline would print a
                    # SHADOW-mode CATCH inside the digest's DECLINED line, which is the exact
                    # false-label defect this task exists to remove. My card spec listed it as a
                    # decline site; the card pushed back and was right (2026-09-11).
                    if _audit_dedupe_check(tkr, adate, "ep_rt_sustain_undecidable"):
                        # Fail-open, but NAMED — otherwise "the rule is on" and "the rule never had
                        # data" look identical in the log, which is the instrumentation trap that made
                        # gate 1 unanswerable in the first place.
                        await log_audit_event(
                            "ep_rt_sustain_undecidable",
                            f"{tkr} sustain rule UNAVAILABLE ({_sd.get('reason')}) @ {now_et:%H:%M} ET "
                            f"— admitted on today's behaviour",
                            json.dumps({"ticker": tkr, "rt_gap": round(rt_gap, 2),
                                        "tick_et": now_et.strftime("%H:%M"), **_sd}))
            delayed_gap = _delayed_gap_for(snapshots.get(tkr), pc)
            # The shadow-proof event — fires in BOTH modes (the RT-2 proof-join and the RT-4
            # regression monitor read it). AUDIT-ONLY + morning digest (operator fork 4, 7/21
            # noise ruling) — never a per-catch Telegram. Includes the latest_trade-vs-minute_bar
            # divergence (§3 accepted-risk measurement).
            if _audit_dedupe_check(tkr, adate, "ep_rt_universe_catch"):
                await log_audit_event(
                    "ep_rt_universe_catch",
                    f"{tkr} rt {rt_gap:.1f}% ≥{MIN_GAP_PCT:.0f} vs delayed "
                    f"{'%.1f%%' % delayed_gap if delayed_gap is not None else 'n/a'} @ {now_et:%H:%M} ET"
                    + ("" if authoritative else " (SHADOW — would have caught)"),
                    json.dumps({"ticker": tkr, "rt_gap": round(rt_gap, 2),
                                "delayed_gap": round(delayed_gap, 2) if delayed_gap is not None else None,
                                "tick_et": now_et.strftime("%H:%M"), "authoritative": authoritative,
                                "basis": meta.get("basis"), "q1_pass": meta.get("q1_pass"),
                                "quote_state": meta.get("quote_state"),
                                "trade_price": price, "minute_close": meta.get("minute_close"),
                                "prev_close_verified": a_ref is not None and not _pc_fill}))
            if not authoritative:
                continue   # SHADOW: not admitted, no LLM spend
            snap = snapshots.get(tkr) or {}
            cand = _snap_candidate(tkr, snap, pc, rt_price, rt_gap, adv_map, minutes_since_open)
            cand["price_source"] = "alpaca_sip_universe"
            cand["gap_pct_rt"] = round(rt_gap, 2)
            if delayed_gap is not None:
                cand["gap_pct_delayed"] = round(delayed_gap, 2)
            else:
                del cand["gap_pct_delayed"]   # no delayed read exists — never present rt as delayed
            cand["prev_close_alpaca"] = a_ref
            cand["prev_close_verified"] = a_ref is not None and not _pc_fill
            age = _ts_age_s(sn.get("price_ts"), now_et)
            if age is not None:
                cand["rt_price_age_s"] = round(age, 1)
            candidates.append(cand)
        return candidates, snaps
    except Exception as e:
        # §5.3 rung 6 — outer belt: unexpected exception → the hybrid path, never a blind tick.
        logger.warning(f"#490 Pass-0 overlay failed — degrading to the hybrid path: {e}")
        return candidates, None


async def _apply_realtime_pass2(candidates: list[dict], now_et: datetime,
                                prev_trade_date: "date | None" = None,
                                snaps: "dict | None" = None) -> list[dict]:
    """#489 hybrid Pass 2 — real-time Alpaca SIP confirm on the superset candidates.

    When EP_RT_PASS2_ENABLED: fetch rt prices, recompute the gap on the rt price (Polygon prev_close
    stays the SOLE denominator), and under the `ep_rt_gap_authoritative` runtime toggle make the rt
    gap the decided `gap_pct`. Then RE-APPLY the real MIN_GAP_PCT floor. In shadow (toggle off) the
    decided gap stays delayed, so every superset-only admit is dropped here -> the live cohort is
    byte-identical to today; the rt reading rides along for scan-log shadow columns + floor-flip
    events. NEVER raises; every failure degrades to exactly the delayed 9%-floor path.

    #490 RT-1: `prev_trade_date` arms the §2.1 DATE-KEYED prev_close cross-check (ships as a BUG
    FIX regardless of the cutover — pre-open Alpaca's previous_daily_bar deterministically holds
    T-2, so the old field-hardcoded compare silently censored the RT read of every candidate whose
    prior day moved >0.5%). `snaps` accepts the Pass-0 pre-fetched universe map (no second fetch);
    None → Pass-2 fetches its own cohort exactly as before."""
    if not EP_RT_PASS2_ENABLED or not candidates:
        return candidates
    try:
        from agents.market_intelligence import collector
        authoritative = await get_runtime_toggle(
            "ep_rt_gap_authoritative", "EP_RT_GAP_AUTHORITATIVE", default=False)
        # #490 split (2026-08-01): the REMOVE half on its own toggle. Subsumed by full gap
        # authority — when `authoritative` is on it already removes, so this is only consulted
        # in the else-branch. Default off = byte-identical to today.
        down_authoritative = (not authoritative) and await get_runtime_toggle(
            "ep_rt_gap_down_authoritative", "EP_RT_GAP_DOWN_AUTHORITATIVE", default=False)
        if snaps is None:
            snaps = await collector.get_alpaca_snapshots_batch([c["ticker"] for c in candidates])
        adate = now_et.date()

        def _floor(cs):
            # Re-apply the REAL floor to the decided gap. A superset-only admit (delayed<9%) whose
            # rt read is MISSING under authority is DROPPED — a fetch miss must never loosen detection.
            # #490: `_rt_admit_block` extends the same never-loosen rule — an unverified-prev_close
            # flip-up without Q3 bar corroboration (§2.1) or a halt_suspect (§4) is likewise DROPPED.
            out = []
            for c in cs:
                if authoritative and c.get("gap_pct_delayed", c["gap_pct"]) < MIN_GAP_PCT:
                    if "gap_pct_rt" not in c or c.get("_rt_admit_block"):
                        continue
                if c["gap_pct"] >= MIN_GAP_PCT:
                    out.append(c)
            return out

        if not snaps:
            await log_audit_event(
                "ep_rt_pass2_degraded",
                f"EP Pass-2 ran on DELAYED data — Alpaca batch empty ({len(candidates)} syms) @ {now_et:%H:%M} ET",
                json.dumps({"tick_et": now_et.strftime("%H:%M"), "superset_count": len(candidates),
                            "authoritative": authoritative}))
            return _floor(candidates)

        _rt_track_fresh_prints({c["ticker"]: snaps[c["ticker"]] for c in candidates
                                if c["ticker"] in snaps}, now_et)   # §4 session state (RTH no-op premarket)
        for c in candidates:
            if c.get("price_source") == "alpaca_sip_universe":
                continue   # #490: Pass-0 already rt-priced + Q1-Q4-validated this one (the 30pp
                           # clamp below would structurally reject the NVVE class it carries)
            sn = snaps.get(c["ticker"])
            rt_price = sn.get("price") if sn else None
            if not rt_price:
                continue   # no rt read → per-ticker fallback to the delayed gap
            pc = c["prev_close"]
            # §2.1 date-keyed cross-check (the pre-open T-2 bug fix): select whichever Alpaca bar
            # matches the known prev trading date; None = no cross-check available → keep the
            # Polygon denominator UNVERIFIED (any authoritative flip-up then requires Q3 below).
            a_ref = _alpaca_ref_close(sn, prev_trade_date)
            # #736: a filled denominator is never verified — an Alpaca fill would match itself
            _pc_fill = c.get("prev_close_source")
            if _pc_fill == PREV_CLOSE_FILL_SRC_ALPACA:
                a_ref = None
            if a_ref is not None and pc and abs(a_ref - pc) / pc * 100 > 0.5:
                if _audit_dedupe_check(c["ticker"], adate, "ep_rt_prev_close_mismatch"):
                    await log_audit_event("ep_rt_prev_close_mismatch",
                        f"{c['ticker']} prev_close alpaca {a_ref} vs polygon {pc} (date-keyed) — using delayed",
                        json.dumps({"ticker": c["ticker"], "alpaca": a_ref, "polygon": pc,
                                    "prev_trade_date": prev_trade_date.isoformat() if prev_trade_date else None}))
                continue
            dl = c.get("gap_pct_delayed", c["gap_pct"])
            rt_gap = (rt_price - pc) / pc * 100
            if abs(rt_gap - dl) > 30:   # bad print / odd-lot / symbology mismatch → keep delayed
                # #490 C1 fix: the clamp is LOUD now — "zero clamp events" was vacuous when it
                # silently continued. (Pass-2 delayed-fallback population keeps this clamp; the
                # universe path replaced it with Q4, see _rt_quality_read.)
                if _audit_dedupe_check(c["ticker"], adate, "ep_rt_gap_clamped"):
                    await log_audit_event("ep_rt_gap_clamped",
                        f"{c['ticker']} rt {rt_gap:.1f}% vs delayed {dl:.1f}% (Δ>30pp) — keeping delayed",
                        json.dumps({"ticker": c["ticker"], "rt_gap": round(rt_gap, 2),
                                    "delayed_gap": round(dl, 2), "tick_et": now_et.strftime("%H:%M")}))
                continue
            c["gap_pct_rt"] = round(rt_gap, 2)
            c["prev_close_alpaca"] = a_ref
            c["prev_close_verified"] = a_ref is not None and not _pc_fill
            ts = sn.get("price_ts")
            if ts is not None:
                try:
                    c["rt_price_age_s"] = round((now_et - ts).total_seconds(), 1)
                except Exception:  # loud-ok: rt_price_age_s is observability-only; a bad timestamp just omits it
                    pass
            # #490 never-loosen extensions on the RT-only (superset flip-up) admission class:
            # unverified prev_close requires Q3 bar corroboration (§2.1); a halt_suspect cannot
            # be RT-only admitted this tick (§4). Only consulted by _floor under authority;
            # in shadow they are telemetry (the reject/halt events still measure the class).
            if rt_gap >= MIN_GAP_PCT > dl:
                if not c["prev_close_verified"] and not _q3_bar_corroborated(sn, pc, now_et):
                    c["_rt_admit_block"] = "no_bar_confirm"
                    if _audit_dedupe_check(c["ticker"], adate, "ep_rt_tick_quality_reject"):
                        await log_audit_event("ep_rt_tick_quality_reject",
                            f"{c['ticker']} flip-up rt {rt_gap:.1f}% REJECTED (no_bar_confirm — "
                            f"prev_close unverified) @ {now_et:%H:%M} ET",
                            json.dumps({"ticker": c["ticker"], "reason": "no_bar_confirm",
                                        "rt_gap": round(rt_gap, 2), "prev_close_verified": False,
                                        "tick_et": now_et.strftime("%H:%M")}))
                elif _is_halt_suspect(c["ticker"], sn, now_et):
                    c["_rt_admit_block"] = "halt_suspect"
                    if _audit_dedupe_check(c["ticker"], adate, "ep_rt_halt_suspect"):
                        await log_audit_event("ep_rt_halt_suspect",
                            f"{c['ticker']} flip-up rt {rt_gap:.1f}% but print frozen + quote dead — "
                            f"no RT-only admission this tick",
                            json.dumps({"ticker": c["ticker"], "rt_gap": round(rt_gap, 2),
                                        "tick_et": now_et.strftime("%H:%M")}))
            if authoritative:
                c["gap_pct"] = round(rt_gap, 2)
                c["current_price"] = rt_price   # §6.4 (C5): the alert/scan-log/Telegram row renders
                                                # the price the decision actually used
                c["price_source"] = "alpaca_sip"
            elif down_authoritative and rt_gap < MIN_GAP_PCT <= dl:
                # #490 DOWN-ONLY authority — the REMOVE half of `ep_rt_gap_authoritative`, split out
                # so the stale-false-admit cleanup can run WITHOUT the flip-up expansion (which adds
                # ~+25 candidates/day to the LLM grading path and eats the 09:45 ORB latency margin;
                # evidence: docs/analysis/490_delay_missed_eps_2026-08-01.md §6).
                # STRICTLY REMOVAL: the guard `rt_gap < MIN_GAP_PCT <= dl` is the flip-DOWN condition
                # exactly, so this branch can only ever push a decided gap BELOW the floor. It can
                # never admit — a superset-only admit (dl < MIN_GAP_PCT) fails `MIN_GAP_PCT <= dl`
                # and is left on the delayed path, where `_floor` drops it as it does today.
                c["gap_pct"] = round(rt_gap, 2)
                c["current_price"] = rt_price
                c["price_source"] = "alpaca_sip"
            # #490 measurement subset (2026-08-01, telemetry-only): the day-level dedupe logs a
            # flip-down ONCE per ticker per day, so it records THAT a name went stale but not
            # whether it was STILL stale at 09:31 when the entry fires. That is exactly the number
            # the entry-time re-validation decision needs, and it is currently unmeasurable —
            # FTNT 7/30 is a single observation. Inside the pre-entry window the dedupe key carries
            # the tick, giving per-tick resolution where the entry decision is made. Outside it,
            # unchanged. Bounded: only flip-down names, only 9:15-9:35, audit-only, no Telegram.
            # Computed HERE, above the flip-up branch, so the flip-down below stays an `elif` —
            # the original control flow is preserved exactly rather than restructured.
            _fd_pre_entry = now_et.hour == 9 and 15 <= now_et.minute <= 35
            _fd_key = f"ep_rt_floor_flip_down@{now_et:%H:%M}" if _fd_pre_entry else "ep_rt_floor_flip_down"
            if rt_gap >= MIN_GAP_PCT > dl and _audit_dedupe_check(c["ticker"], adate, "ep_rt_floor_flip_up"):
                _flip_msg = (f"{c['ticker']} rt {rt_gap:.1f}% ≥{MIN_GAP_PCT:.0f} > delayed {dl:.1f}% @ {now_et:%H:%M} ET"
                             + ("" if authoritative else " (SHADOW — would have caught)"))
                await log_audit_event("ep_rt_floor_flip_up", _flip_msg,
                    json.dumps({"ticker": c["ticker"], "rt_gap": round(rt_gap, 2), "delayed_gap": round(dl, 2),
                                "tick_et": now_et.strftime("%H:%M"), "authoritative": authoritative}))
                # #489: AUDIT-ONLY (operator 7/21 — was a per-ticker Telegram, too noisy: 10+/volatile open).
                # The hybrid-catchable class is "the fix works" shadow proof, not an actionable miss; it stays
                # in mi_audit_log for /audit + the residual dashboard. The residual class digests once/morning.
            elif rt_gap < MIN_GAP_PCT <= dl and _audit_dedupe_check(c["ticker"], adate, _fd_key):
                # `acted` distinguishes a real removal from shadow telemetry — without it the event
                # reads identically in both modes and verify-live cannot tell whether the cleanup
                # is actually running.
                _acted = authoritative or down_authoritative
                await log_audit_event("ep_rt_floor_flip_down",
                    f"{c['ticker']} delayed {dl:.1f}% >={MIN_GAP_PCT:.0f} > rt {rt_gap:.1f}% (stale false-admit "
                    + ("REMOVED)" if _acted else "cleaned — SHADOW, still admitted)"),
                    json.dumps({"ticker": c["ticker"], "rt_gap": round(rt_gap, 2), "delayed_gap": round(dl, 2),
                                "acted": _acted, "pre_entry": _fd_pre_entry,
                                "authoritative": authoritative,
                                "down_authoritative": down_authoritative,
                                "tick_et": now_et.strftime("%H:%M")}))
            elif rt_gap >= MIN_GAP_PCT and dl >= MIN_GAP_PCT and _audit_dedupe_check(
                    c["ticker"], adate, "ep_rt_admit"):
                # #490 leg 2, added 2026-08-03 — TELEMETRY ONLY, no control-flow change (third arm
                # of the existing chain; both branches above are untouched).
                #
                # The two branches above fire only when RT and delayed DISAGREE across the floor,
                # and the flip-UP is deduped once per DAY. So when they AGREE — the case for an
                # alert that is about to be written — nothing is recorded at all. FTK on 2026-08-03
                # made that concrete: flip-DOWN at 07:25 (rt 7.6%), alert WRITTEN at 08:45 on a
                # delayed 10.45%, flip-DOWN again at 09:20 (rt 8.75%). The overlay demonstrably ran
                # at 08:45 and did not remove it, which is consistent with a genuine recovery above
                # the floor — but NOTHING logged the passing value, so verify-live leg 2 ("removed
                # tickers absent from mi_ep_alerts") could be neither confirmed nor refuted.
                #
                # An unanswerable verify leg is worse than a failing one: it reads as a pass.
                await log_audit_event(
                    "ep_rt_admit",
                    f"{c['ticker']} rt {rt_gap:.1f}% and delayed {dl:.1f}% BOTH >={MIN_GAP_PCT:.0f} "
                    f"@ {now_et:%H:%M} ET — real-time AGREES with the admit",
                    json.dumps({"ticker": c["ticker"], "rt_gap": round(rt_gap, 2),
                                "delayed_gap": round(dl, 2),
                                "tick_et": now_et.strftime("%H:%M"),
                                "authoritative": authoritative}))
        return _floor(candidates)
    except Exception as e:
        logger.warning(f"Pass-2 failed, degrading to delayed {MIN_GAP_PCT:.0f}% floor: {e}")
        return [c for c in candidates if c.get("gap_pct", 0) >= MIN_GAP_PCT]


# Strong refs for fire-and-forget watchdog tasks — asyncio only keeps a weak ref, so a task with
# no live reference can be GC'd mid-run. add on launch, discard on done.
_WATCHDOG_BG_TASKS: set = set()


async def _rt_miss_watchdog(rt_universe: list, caught: set, now_et: datetime,
                            snaps: "dict | None" = None, *,
                            declined: "dict | None" = None) -> None:
    """#489 real-time MISS detector — ALERT-ONLY (records; a morning digest sends the summary). The
    hybrid structurally can't catch the residual (flat-premarket-then-explode) class in real time, but
    this CAN surface it: each in-window tick, fetch REAL-TIME Alpaca SIP prices for the full RT universe
    (every ticker that cleared the non-gap filters) and record any that has crossed the 9% floor
    real-time, PASSES the scan's mechanical EP gates (extension / mcap / ADV$ / ATR), but is NOT in
    `caught` (the PRE-Pass-2 5% superset — so the hybrid-catchable class is excluded and only the TRUE
    residual, delayed <5%, is flagged; no double-fire w/ the floor-flip). Audit-only (operator 7/21 —
    `send_rt_miss_digest` sends ONE morning summary, not a per-tick blast). #490's Pass-0 fetch in
    OBSERVE mode — never changes what we enter, not THE LINE. Deduped per ticker/day; never raises.

    #490 RT-1: `snaps` accepts the Pass-0 pre-fetched universe map (§5.1 — one universe fetch per
    tick, not two). None (universe flag off / Pass-0 degraded) → own fetch, exactly as before.

    #643: `declined`, when passed, is the SAME dict `_apply_rt_universe_overlay` filled this tick
    (`declined_out`) — ticker -> the named guard event that refused it. A ticker present there was
    SEEN by the overlay and deliberately excluded, so it is never a "delay couldn't see it" miss;
    it gets `ep_rt_declined_not_missed` instead of `ep_rt_live_miss` (the BGSI 2026-09-11 defect —
    the watchdog previously had no way to tell a genuine miss from a deliberate decline)."""
    if not (EP_RT_MISS_WATCHDOG_ENABLED and EP_RT_PASS2_ENABLED) or not rt_universe:
        return
    mod = now_et.hour * 60 + now_et.minute
    if not (9 * 60 + 31 <= mod <= 9 * 60 + 44):   # only the ORB window — a later cross can't be entered anyway
        return
    try:
        from agents.market_intelligence import collector
        pc_map = {t: pc for t, pc in rt_universe}
        if snaps is None:
            snaps = await collector.get_alpaca_snapshots_batch(list(pc_map.keys()))
        adate = now_et.date()
        # Missed crossers = real-time ≥9% but NOT a scan candidate (the delay couldn't see them).
        missed = []
        for tkr, sn in snaps.items():
            if tkr in caught:
                continue
            price, pc = sn.get("price"), pc_map.get(tkr)
            if not price or not pc:
                continue
            rt_gap = (price - pc) / pc * 100
            if rt_gap < MIN_GAP_PCT:
                continue
            if declined and tkr in declined:
                # #643: the overlay already saw this ticker THIS tick and declined it on a named
                # guard — never re-report it as a miss. One audit row per ticker per day names why.
                if _audit_dedupe_check(tkr, adate, "ep_rt_declined_not_missed"):
                    _reason = declined[tkr]
                    await log_audit_event(
                        "ep_rt_declined_not_missed",
                        f"{tkr} rt {rt_gap:.1f}% @ {now_et:%H:%M} ET — DECLINED by {_reason}, not missed",
                        json.dumps({"ticker": tkr, "rt_gap": round(rt_gap, 2),
                                    "tick_et": now_et.strftime("%H:%M"), "declined_reason": _reason}))
                continue
            missed.append((tkr, pc, rt_gap))
        if not missed:
            return
        # #489 (A): mechanical EP gates — alert only on a REAL EP-shaped miss, not every 9% spike.
        # Apply the same NON-LLM gates the live scan uses: already-extended (≥50% up over ~5d), then
        # check_filters (market-cap ≥$500M / ADV$ / ATR). Drops micro-cap pumps, illiquid, choppy, and
        # extended names. The full catalyst + HIGH-grade confirmation is B (the #490 shadow scoring).
        ext_low = {}
        try:
            pool = await get_pool()
            async with pool.acquire() as conn:
                rows = await conn.fetch("""
                    SELECT ticker, MIN(close) AS low_close FROM mi_daily_closes
                    WHERE ticker = ANY($1) AND trade_date >= $2 AND trade_date < $3 GROUP BY ticker
                """, [m[0] for m in missed], adate - timedelta(days=10), adate)
            ext_low = {r["ticker"]: float(r["low_close"]) for r in rows}
        except Exception as e:  # loud-ok: extension lookup best-effort; a failure just skips this one gate
            logger.warning(f"rt_miss_watchdog extension query failed (non-fatal): {e}")
        for tkr, pc, rt_gap in missed:
            low5 = ext_low.get(tkr)
            if low5 and (pc - low5) / low5 * 100 >= MAX_EXTENSION_PCT:
                continue   # already extended — the live scan would have skipped it too
            try:
                passed, _skip_reason = await check_filters(tkr, adate)
            except Exception:  # loud-ok: a filter-lookup failure must not silently drop a real miss
                passed = True
            if not passed:
                continue
            if not _audit_dedupe_check(tkr, adate, "ep_rt_live_miss"):
                continue
            await log_audit_event(
                "ep_rt_live_miss",
                f"{tkr} rt {rt_gap:.1f}% ≥{MIN_GAP_PCT:.0f} @ {now_et:%H:%M} ET, passes mechanical "
                f"EP gates and the RT overlay did not see it — no decline recorded this tick",
                json.dumps({"ticker": tkr, "rt_gap": round(rt_gap, 2), "tick_et": now_et.strftime("%H:%M")}))
            # #489 (operator 7/21): AUDIT-ONLY — no per-ticker Telegram (was too noisy). The residual
            # misses digest ONCE per morning via send_rt_miss_digest (~10:00 ET), not a per-tick blast.
    except Exception as e:
        logger.warning(f"rt_miss_watchdog failed (alert-only, non-fatal): {e}")


async def send_rt_miss_digest(run_date=None) -> int:
    """#489 (operator 7/21): ONE morning digest of the residual real-time EP misses. The watchdog records
    each `ep_rt_live_miss` audit-only per in-window tick; this sends a single summary after the ORB window
    instead of a per-ticker blast. No-money observability; safe no-op if none. Returns the count.

    #490 RT-1 (operator fork 4 — shadow surfacing DIGEST-ONLY): the same digest carries the day's
    `ep_rt_universe_catch` events (Pass-0 would-have-caught, incl. pre-open — a window the
    watchdog never covers). Zero catch events (universe flag off, today's prod) → the message is
    byte-identical to before.

    Display-text fix (2026-08-26, #578-class — the operator read a "shadow catches" line the
    morning AFTER `ep_rt_universe_authoritative` flipped on, because the word was hand-written
    rather than derived): the catch line's ADMITTED-vs-shadow wording is now read from the SAME
    `ep_rt_universe_authoritative` toggle the admission path (`_apply_rt_universe_overlay`) reads,
    via `get_runtime_toggle`, so the next flip can't leave it stale again. A toggle-read error
    omits the claim rather than guessing.

    #643 (2026-09-11, BGSI): a ticker the overlay SAW and declined on a named guard (sustain
    reject, corp-action hold, ...) is no longer eligible for `ep_rt_live_miss` at all — the
    watchdog now excludes it and records `ep_rt_declined_not_missed` instead. This digest reads
    that event as its own DECLINED line. When there is other real activity to report (a genuine
    miss or a decline) but zero genuine misses, the miss line renders "0 genuine misses" rather
    than being omitted — an omitted line is indistinguishable from a job that never ran."""
    d = run_date or et_today()
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT detail FROM mi_audit_log WHERE event_type='ep_rt_live_miss'
                  AND (created_at AT TIME ZONE 'America/New_York')::date = $1
                ORDER BY created_at
            """, d)
            catch_rows = await conn.fetch("""
                SELECT detail FROM mi_audit_log WHERE event_type='ep_rt_universe_catch'
                  AND (created_at AT TIME ZONE 'America/New_York')::date = $1
                ORDER BY created_at
            """, d)
            # #643: the overlay's own declines this day — a ticker here was SEEN and refused on a
            # named guard, so it must render as DECLINED, never folded into the miss line above.
            declined_rows = await conn.fetch("""
                SELECT detail FROM mi_audit_log WHERE event_type='ep_rt_declined_not_missed'
                  AND (created_at AT TIME ZONE 'America/New_York')::date = $1
                ORDER BY created_at
            """, d)
    except Exception as e:  # loud-ok: surfaced below; the digest never raises into its job
        logger.warning(f"send_rt_miss_digest query failed (non-fatal): {e}")
        # 2026-09-30: under the authoritative overlay a zero-miss day now sends NOTHING, so a
        # failed read and a quiet day looked identical. Surface the failure (#635 pattern: audit
        # row always, deduped Telegram) — the digest's silence must mean "nothing to report".
        try:
            from core.job_audit import record_job_failure
            await record_job_failure(
                "rt_miss_digest", e,
                consequence="the morning real-time-miss digest could not read its events, so "
                            "a genuine missed EP would not reach you today")
        except Exception:  # loud-ok: record_job_failure never raises; belt and braces
            pass
        return 0

    def _parse(rs):
        out = []
        for r in rs:
            try:
                j = json.loads(r["detail"]) if isinstance(r["detail"], str) else (r["detail"] or {})
                out.append(j)
            except (ValueError, TypeError):
                continue
        return out

    miss_js = _parse(rows)
    items = [f"{j.get('ticker', '?')} +{j.get('rt_gap', '?')}% @{j.get('tick_et', '?')}" for j in miss_js]
    miss_tickers = {j.get("ticker") for j in miss_js}
    catch_items = [
        f"{j.get('ticker', '?')} +{j.get('rt_gap', '?')}% @{j.get('tick_et', '?')}"
        for j in _parse(catch_rows)
        if j.get("ticker") not in miss_tickers   # the in-window overlap is already in the miss line
    ]
    declined_items = [
        f"{j.get('ticker', '?')} +{j.get('rt_gap', '?')}% @{j.get('tick_et', '?')} "
        f"({j.get('declined_reason', '?')})"
        for j in _parse(declined_rows)
    ]
    if not items and not catch_items and not declined_items:
        return 0
    # 2026-09-30 (operator, after the delay-miss page was retired: "there's a similar alert in the
    # morning"): under the AUTHORITATIVE overlay the catch line lists names already ADMITTED as
    # candidates (they reach him through the normal EP path) and the declined line lists names the
    # overlay refused on purpose — neither asks anything of him. Only a GENUINE miss is actionable,
    # so on a zero-miss day nothing is sent (the rows stay in the audit log; the job's own run is
    # tracked by audit_wrap and the job-liveness sweep, so silence is not an unwatched job). A miss
    # day still carries all three lines. Before the cutover (shadow posture) nothing changes; a
    # toggle that cannot be read keeps the send.
    if not items:
        try:
            _auth_now = await get_runtime_toggle(
                "ep_rt_universe_authoritative", "EP_RT_UNIVERSE_AUTHORITATIVE", default=False)
        except Exception as _te:  # loud-ok: unreadable -> keep sending (fail toward telling him)
            logger.warning(f"send_rt_miss_digest toggle read failed (non-fatal): {_te}")
            _auth_now = False
        if _auth_now:
            logger.info(f"rt miss digest {d}: 0 genuine misses — not sent "
                        f"({len(declined_items)} declined, {len(catch_items)} admitted catches; see /audit)")
            return len(catch_items) + len(declined_items)

    # #578-class fix (2026-08-26, display-text only — no admission/behaviour change): derive
    # ADMITTED-vs-shadow wording from the SAME toggle the admission path reads, so the label
    # can never drift from what actually happened again. Only read it when there is a catch
    # line to render. Fail direction: a toggle-read error asserts NOTHING about admit status
    # (omits the claim) rather than guessing — get_runtime_toggle already fails open internally
    # to the env default, so this outer guard is belt+braces for an unexpected error here.
    _catch_label = None
    if catch_items:
        try:
            _catch_authoritative = await get_runtime_toggle(
                "ep_rt_universe_authoritative", "EP_RT_UNIVERSE_AUTHORITATIVE", default=False)
            _catch_label = ("ADMITTED as candidates" if _catch_authoritative
                             else "shadow-observed only, NOT admitted")
        except Exception as _te:
            logger.warning(f"send_rt_miss_digest toggle read failed (non-fatal): {_te}")

    parts = []
    # #643: the miss line renders EVERY time the digest sends anything — including "0 genuine
    # misses" — never omitted. The early return above already covers the true "nothing happened"
    # case (no misses, no catches, no declines); anything past it is a real digest send, and a
    # silently-vanished miss line inside a real send is indistinguishable from a job that never
    # ran (the exact defect this card exists to end — it applied to the catch-only case too, not
    # just the declined case).
    if items:
        parts.append(
            f"🚨 Real-time EP misses today ({len(items)} residual — the delay-missed class the hybrid can't "
            f"catch): " + " · ".join(items) + ". No entry (observability); grade/catalyst unconfirmed.")
    else:
        parts.append(
            "🚨 Real-time EP misses today: 0 genuine misses (the delay-missed class the hybrid can't catch).")
    if declined_items:
        parts.append(
            f"🔕 Declined, not missed ({len(declined_items)} — the overlay saw these and refused on a named "
            f"guard, so they were never delay-missed): " + " · ".join(declined_items) + ".")
    if catch_items:
        _label_suffix = f", {_catch_label}" if _catch_label else ""
        parts.append(
            f"👁 #490 rt-universe catches ({len(catch_items)} more, guard-passing{_label_suffix}): "
            + " · ".join(catch_items) + ".")
    try:
        from agents.market_intelligence.briefing import send_telegram_message
        from shared.telegram_format import md_to_html
        # #647, THE FOURTEENTH SENDER — missed by the 2026-09-12 migration (144666a9 never touched
        # this file) and caught on 2026-09-17 while verifying that task's own DoD. This digest
        # carries `ep_rt_sustain_reject` and `ep_rt_halt_suspect`, so legacy Markdown 400'd it on
        # EVERY firing day since the deploy — 4 of 4 — and the operator only ever saw the
        # plain-text retry, which strips paired underscores and delivers those identifiers
        # corrupted. Delivery only: the words are unchanged.
        await send_telegram_message(md_to_html(" ".join(parts)), parse_mode="HTML")
    except Exception:  # loud-ok: Telegram best-effort; the audit rows are durable
        pass
    return len(items) + len(catch_items) + len(declined_items)


async def _last_night_adv_map(today: date) -> dict[str, float]:
    """#694 (2026-10-10, his option 2): LAST NIGHT'S completed 20-day ADV (shares) per ticker, for
    the SHORTLIST RANKING only -- read on EVERY tick (SSoT: docs/setups/magna53_ep.md, "#694").

    Why it exists: `run_ep_scan`'s `adv_map` is `get_adv_map(prev_date)` and both callers pass no
    date, so prev_date == today and it reads today's mi_stock_scores rows, which the RS run writes
    only at ~17:00 -- empty ALL DAY. The volume term of the signed pre-score (45 of 65 points)
    collapsed and every tie fell to ticker A->Z. This map feeds the RANKING ONLY (grading, the
    liquidity gates and the candidate build keep `adv_map` untouched -- a separate change he has
    not ruled).

    Fail-open: no complete prior date (within 7 days) / an empty map / ANY error -> {} (today's
    behaviour: the ranking runs without it), one log line."""
    try:
        _pool = await get_pool()
        async with _pool.acquire() as _conn:
            _ln_date = await latest_complete_score_date(
                _conn, on_or_before=today - timedelta(days=1),
                on_or_after=today - timedelta(days=7))
        _adv = await get_adv_map(_ln_date) if _ln_date is not None else {}
        if not _adv:
            logger.info(
                "shortlist: no complete prior mi_stock_scores date with volume "
                "(date=%s) -- ranking without last-night volume", _ln_date)
        return _adv
    except Exception as _lne:  # loud-ok: fail direction = today's ranking (no last-night volume)
        logger.warning(
            f"shortlist: last-night volume lookup failed -- ranking without it: {_lne}")
        return {}


async def _load_ep_theme_board(today: date) -> tuple[list[dict], set[str]]:
    """The theme board the EP scan reads, and its LISTED set (members of a THEME_BONUS_STAGES
    theme). Weekly seeds F2(b) (operator 2026-12-03): members whose last close before `today` is
    under MIN_PREV_CLOSE are removed from the board FIRST, through the ONE helper
    `ep_theme_belonging.themes_without_sub_floor_members`, so the listed set and the belonging
    baskets (`prepare_basket_context(<this board>)`) never carry a sub-$5 name. A failure of that
    filter keeps the unfiltered board, loudly — it never disables the theme bonus. With no member
    under $5 the board is the loaded list itself (byte-identical to pre-F2). Raises only if the
    board itself cannot be loaded (the caller's existing fail path)."""
    from agents.market_intelligence.audit_events import EP_THEME_SUB_FLOOR_FILTER_ERROR
    from agents.market_intelligence.db import get_active_themes
    from agents.market_intelligence.ep_theme_belonging import themes_without_sub_floor_members
    themes = await get_active_themes(stale_after_days=7)
    try:
        themes, dropped = await themes_without_sub_floor_members(themes, today, MIN_PREV_CLOSE)
        if dropped:
            logger.info(
                f"EP scan: {len(dropped)} theme member(s) under ${MIN_PREV_CLOSE:.2f} left out of the "
                f"theme board (listed set + baskets): "
                + ", ".join(f"{t} ${px:.2f}" for t, px in sorted(dropped.items())))
    except Exception as e:  # loud-ok: the filter degrades to the unfiltered board; the bonus still works
        logger.warning(f"EP scan: sub-${MIN_PREV_CLOSE:.0f} theme-member filter failed ({e}) — "
                       f"unfiltered theme board this tick")
        await log_audit_event(
            EP_THEME_SUB_FLOOR_FILTER_ERROR,
            summary=f"sub-${MIN_PREV_CLOSE:.0f} theme-member filter raised — unfiltered board this tick",
            detail=f"{type(e).__name__}: {e}",
        )
    listed: set[str] = set()
    for _theme in themes:
        if (_theme.get("stage") or "").strip() in THEME_BONUS_STAGES:
            for _t in (_theme.get("tickers") or []):
                listed.add(_t)
    return themes, listed


async def run_ep_scan(prev_close_date: str | None = None) -> list[dict]:
    """
    Run pre-market EP scan.
    Returns list of EP candidates with scores.

    prev_close_date: "YYYY-MM-DD" of the last trading day
    """
    today = et_today()
    today_str = today.strftime("%Y-%m-%d")
    prev_date = prev_close_date or today_str  # fallback

    # #490 §2.1 — the KNOWN previous trading date, for the date-keyed Alpaca prev_close
    # cross-check (selects daily_bar vs previous_daily_bar by bar-date, no clock heuristic).
    # #736 (2026-11-29, his "go with rec"): the exchange calendar's previous session, holidays
    # included — the same date the #736 fill uses. Before, `last_trading_day(today - 1)` skipped
    # weekends only, so on a post-holiday morning (11-27) it named the holiday, no Alpaca bar
    # matched and the cross-check reported "unavailable" all morning. On every other morning the
    # two agree. The outer `last_trading_day` keeps the old weekend roll-back if the calendar
    # library fails (its fail-open answer is plain yesterday) — never a wrong-day compare.
    _prev_trade_date = _cross_check_prev_date(today, prev_close_date)

    # Get regime for threshold adjustment
    regime = await get_latest_regime()
    regime_label = regime.get("regime", "Unknown") if regime else "Unknown"
    _regime_bar = regime.get("ep_threshold", 70) if regime else 70

    # ── #533 SEPARATION FLIP (2026-08-22, OPERATOR-SIGNED) ─────────────────────
    # Flat gap credit + conviction floor trimmed to branch 4 (ep_rubric
    # SCORE_WEIGHTS) + uniform HIGH bar (SEPARATION_BAR) — coupled parts, ONE
    # revert flag: `ep_score_separation` runtime toggle /
    # EP_SCORE_SEPARATION_ENABLED env, default ON. OFF -> SCORE_WEIGHTS_LEGACY
    # + the per-regime bar (65/70/75/80) act, byte-identical pre-change
    # behaviour, no redeploy (~60s toggle cache). Operator quote + evidence:
    # docs/setups/magna53_ep.md change log 2026-08-22. Fail direction on a
    # toggle-read error: separation stays ON (the shipped default), loudly.
    # Since the #533 RESCALE (2026-08-22) the separation side presents scores
    # on the readable scale (0-100: 1.25 x internal, bar 50 since the
    # 2026-11-22 ruling; 1.25x+15 with bar 65 before it — either way the raw 40
    # policy through the same map, alerting set proven identical) and NO
    # MODERATE cutline; the legacy side keeps the old raw scale + 50 cutline.
    _sep_live = True
    try:
        _sep_live = await get_runtime_toggle(
            "ep_score_separation", "EP_SCORE_SEPARATION_ENABLED", default=True)
    except Exception as _spe:  # loud-ok: get_runtime_toggle fails open internally; belt+braces
        logger.warning(f"ep_score_separation toggle read failed — separation stays ON: {_spe}")
    _act_weights = resolve_score_weights(_sep_live)
    _cf_weights = resolve_score_weights(not _sep_live)
    ep_threshold = resolve_ep_bar(_sep_live, _regime_bar)
    _cf_bar = resolve_ep_bar(not _sep_live, _regime_bar)
    # The scale tag every score WRITTEN this tick carries (design §4.3): the
    # current scale on the separation side, 1 on the legacy side — a
    # separation-OFF tick writes old-rubric numbers and must not be marked current.
    _score_scale_tag = scale_version_for_side(_sep_live)
    # #533 rescale: MODERATE cutline per side — 50 on the legacy side (the
    # historical briefing band), None on the separation side (no MODERATE
    # band; the old 50 sat above the raw bar 40 so the band was already empty
    # every day — resolve_moderate_cutline states that instead of keeping a
    # dead number). Scores/bars per side are on that side's own scale
    # (separation = presented 1.25x+15, legacy = old raw).
    _mod_cut = resolve_moderate_cutline(_sep_live)
    _cf_cut = resolve_moderate_cutline(not _sep_live)
    # "keep tracking existing" (operator condition on the sign-off): BOTH sides
    # are scored for every graded candidate and batch-written to
    # mi_ep_score_shadow after the loop (fire-and-forget, read by no live path).
    _score_shadow_inputs: list[dict] = []

    regime_multiplier = 1.2 if regime_label == "Bull" else 1.0

    # Get stored ADV map (from last RS run)
    adv_map = await get_adv_map(prev_date)

    # Authoritative ETF/non-stock filter from security_types table.
    # _SKIP_TICKERS catches known leveraged ETFs fast; this catches anything
    # classified as non-common-stock in our reference data (ETF, ETP, ETPT, etc.).
    #
    # Fix 2026-05-17 (P2.0b): also build `_known_stock_tickers` so we can
    # detect candidates that are NEITHER classified as stock NOR non-stock
    # (i.e., not in mi_security_types at all). USAX/USGG 4/20 case: the
    # weekly Monday refresh hadn't run yet for those names, so they slipped
    # through `_non_stock_tickers` (empty for unknown tickers) and got
    # admitted as EP candidates despite being ETFs. Fail-safe: skip
    # unclassified candidates entirely — the next weekly refresh adds them
    # to mi_security_types and they'll be properly admitted/excluded.
    _non_stock_tickers: set[str] = set()
    _known_stock_tickers: set[str] = set()
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            non_stock_rows = await conn.fetch(
                "SELECT ticker FROM mi_security_types WHERE security_type NOT IN ('CS', 'ADRC')"
            )
            stock_rows = await conn.fetch(
                "SELECT ticker FROM mi_security_types WHERE security_type IN ('CS', 'ADRC')"
            )
        _non_stock_tickers = {r["ticker"] for r in non_stock_rows}
        _known_stock_tickers = {r["ticker"] for r in stock_rows}
        logger.info(
            f"EP scan: security_types loaded — "
            f"{len(_known_stock_tickers)} stock, "
            f"{len(_non_stock_tickers)} non-stock"
        )
    except Exception as e:
        logger.warning(f"EP scan: could not load security_types ({e}) — relying on SKIP_TICKERS only")

    logger.info(
        f"EP scan: regime={regime_label}, threshold={ep_threshold} "
        f"(separation={'ON' if _sep_live else 'OFF — legacy rubric + per-regime bar'})")

    # R4 (2026-05-17 ship): cache the set of tickers currently LISTED in an
    # active (THEME_BONUS_STAGES) theme. Built once per scan tick
    # to avoid N+1 PostgreSQL array-containment queries per ticker
    # (Gemini 2026-05-17). Per-ticker membership check is O(1) on the
    # set. Since the 2026-09-13 BELONGING fix this set is ONE of two ways
    # to belong (see `_theme_bonus_input` below); it also keeps its
    # original meaning everywhere a row/payload records `in_active_theme`
    # (list membership — the judge payload, mi_ep_alerts, the scan log).
    _in_active_theme_set: set[str] = set()
    _active_themes: list[dict] = []
    try:
        # F2(b) (2026-12-03): the board both EP theme readers use (this listed set AND the
        # belonging baskets below) has its sub-$5 members removed ONCE, here — see
        # `_load_ep_theme_board`.
        _active_themes, _in_active_theme_set = await _load_ep_theme_board(today)
        logger.info(
            f"EP scan: {len(_in_active_theme_set)} tickers in active themes "
            f"({'/'.join(THEME_BONUS_STAGES)}) for R4 bonus"
        )
    except Exception as e:
        logger.warning(f"EP scan: theme set load failed ({e}) — R4 bonus disabled this tick")

    # ── THEME BELONGING (2026-09-13, operator-directed BUG FIX, ships ON) ─────────────────
    # The +10 pays when the stock BELONGS to a theme at alert time — listed (above) OR
    # co-moving with a THEME_BONUS_STAGES basket over the sessions strictly before today
    # (ep_theme_belonging.py has the definition, the bar and the operator's ruling). The
    # basket context is built ONCE PER DAY (cached on the board signature — neither the
    # board nor prior closes move intraday); the graded names are scored against it before
    # the loop. Toggle `ep_theme_belonging` is REVERSION ONLY (default ON): OFF = list
    # membership alone, byte-identical to the pre-fix behaviour. Fail direction on ANY error
    # here: list membership decides, loudly — never a dead scan, never a manufactured bonus.
    _belonging_live = False
    _belonging_ctx = None
    try:
        from agents.market_intelligence.ep_theme_belonging import (
            prepare_basket_context, read_belonging_toggle)
        _belonging_live = await read_belonging_toggle()
        _belonging_ctx = await prepare_basket_context(_active_themes, today)
        logger.info(
            f"EP scan: theme belonging {'ON' if _belonging_live else 'OFF (reverted — list membership acts)'}"
            f" — {len(_belonging_ctx.baskets)} baskets from {len(_belonging_ctx.excess)} member series"
            f" over {len(_belonging_ctx.sessions)} sessions before {today}"
            f" ({'cached' if _belonging_ctx.cached else f'{_belonging_ctx.prep_ms:.0f}ms, {_belonging_ctx.n_closes_rows} close rows'})"
        )
    except Exception as e:  # loud-ok: the fix degrades to the pre-fix read, never a dead scan
        logger.warning(f"EP scan: theme belonging setup failed ({e}) — list membership decides the theme bonus this tick")
        _belonging_ctx = None

    # Narrative-cohort membership set (#201 fire panel — the #167 narrative axis).
    # Built once per scan from prior-days narrative_cogap candidates (the lane is
    # EOD, so same-day cohorts don't exist at premarket; prior days are the
    # available signal). ADVISORY only — one of several fire axes. Nearly empty
    # today (lane accrual is slow); the plumbing is forward-ready for the 6/23
    # narrative promote-gate.
    # Lane-2 cohorts kept WHOLE for the judge (plan lane2-judge-theme-axis): the judge
    # matches the catalyst against narrative {name, thesis, tickers} semantically, so a
    # NEW JOINER of a spreading story lights the axis even when set-membership is false
    # (RCAT 5/28 class). One fetch; the membership set is derived from it.
    _narrative_cohorts: list[dict] = []
    _in_narrative_cohort_set: set[str] = set()
    try:
        from agents.market_intelligence.db import get_narrative_theme_candidates
        _narrative_cohorts = await get_narrative_theme_candidates(days=5)
        _in_narrative_cohort_set = {
            _t for _c in _narrative_cohorts for _t in (_c.get("tickers") or [])
        }
        logger.info(
            f"EP scan: {len(_in_narrative_cohort_set)} tickers in prior-5d "
            f"narrative cohorts (fire panel narrative axis; {len(_narrative_cohorts)} "
            f"cohort(s) fed to the judge theme axis)"
        )
    except Exception as e:
        logger.warning(f"EP scan: narrative set load failed ({e}) — narrative axis off this tick")

    # Minutes since market open — used for projected volume calculation post-open
    from agents.market_intelligence.collector import _ET
    now_et = datetime.now(_ET)
    # _SESSION_MINUTES is module-level (390) — shared with _snap_candidate since #490 RT-1.
    if now_et.hour > 9 or (now_et.hour == 9 and now_et.minute >= 30):
        _minutes_since_open = max(1, (now_et.hour - 9) * 60 + (now_et.minute - 30))
    else:
        _minutes_since_open = None  # pre-market — no projection

    # Fetch all snapshots (1 Polygon call)
    snapshots = await get_snapshot_all(caller="ep_scan")
    if not snapshots:
        # #501 F2: an empty snapshot is NOT a market-hours condition — Polygon
        # answers with last-known data around the clock. get_snapshot_all has
        # already surfaced it (exception path → _polygon_get alerts; 200-OK-empty
        # path → _note_empty_snapshot audit + sustained page). This tick is blind.
        logger.error("EP scan: Polygon snapshot EMPTY — EP detection is BLIND this tick")
        return []

    # Find gap candidates
    candidates = []
    _unclassified_skipped = 0  # P2.0b counter
    # #635 F8: snapshot rows the candidate build dropped this tick - raised OR prev_close 0/missing
    # (see `_ParseDropTally`). Local, not module state - one scan's counts must never leak into
    # the next.
    _parse_drops = _ParseDropTally()
    _rt_universe = []   # #489 miss watchdog: every ticker that clears all NON-gap filters
    _universe_floor_skips: list[dict] = []  # #570: visibility rows for the two silent D-1 floors
    _below_floor_rows: list[dict] = []  # #605: [EP_CAPTURE_GAP_FLOOR, acting floor) capture rows
    # #606: dollar-volume-floor shadow — one row per real candidate, BOTH sides of the
    # D-1 floor (see universe_floor_shadow.py). Imported once per tick, not per ticker.
    from agents.market_intelligence.universe_floor_shadow import build_universe_floor_shadow_row
    _dv_floor_shadow_rows: list[dict] = []

    def _record_floor_shadow(ticker, prev_close, prev_volume, gap_pct, *,
                             today_volume, current_price) -> None:
        """#606: one row per real candidate, on BOTH sides of the D-1 floor. Defined
        once here rather than repeated at the three call sites below (two reject
        branches + the admit branch) so a column added to the row builder is a
        one-place edit — and, more importantly, so the try/except is UNIFORM. It used
        to guard only the admit branch; the two reject branches relied on the ticker
        loop's outer `except Exception: continue`, which reached the same outcome by
        accident and logged nothing.
        ⚖ THE LINE: a bug in the shadow builder must never change what the scan
        admits. Every call site sits AFTER its own admit/reject decision, and this
        swallows the failure with a warning instead of letting it reach the loop."""
        try:
            _dv_floor_shadow_rows.append(build_universe_floor_shadow_row(
                ticker, prev_close, prev_volume, gap_pct,
                MIN_PREV_CLOSE, MIN_PREV_DAY_VOLUME, today,
                minutes_since_open=_minutes_since_open, seen_et=now_et,
                today_volume=today_volume, current_price=current_price))
        except Exception as _dve:
            logger.warning(f"#606 universe-floor shadow row build failed for {ticker}: {_dve}")
    # #736: rows with prevDay.c 0/missing get the KNOWN previous trading date's close (Alpaca bar,
    # else our stored close, same date only) BEFORE the build, so the loop below sees an ordinary
    # row. `snapshots` is rebound to a NEW dict (the shared snapshot is never mutated; key order
    # kept); rows with a Polygon prev close are the same objects as before. Fail-open: any error
    # leaves every row on today's drop path.
    _prev_fill_counts = {"alpaca": 0, "stored": 0}
    _prev_fill_date = None
    try:
        _prev_fill_rows = _prev_close_fill_targets(
            snapshots, _known_stock_tickers, _non_stock_tickers)
        # The fill date is resolved ONCE per scan (see `_prev_close_fill_date`); since 11-29 it
        # equals the verification date `_prev_trade_date` above (both use the exchange calendar).
        # With no targets it is still resolved until the morning's summary row is written, so a
        # no-target morning records `n_targets` 0 (never on an empty snapshot: that saw nothing).
        if _prev_fill_rows or (snapshots and not _prev_close_fill_summary_written(today)):
            _prev_fill_date = _prev_close_fill_date(today, prev_close_date)
        if _prev_fill_date is not None:
            _pf_state = _prev_close_fill_state_for((today, _prev_fill_date))
            _pf_summary_rows, _pf_split_held = _prev_fill_rows, 0
            if _prev_fill_rows:
                # §2.2 split guard: a filled close is a RAW pre-split prior-day close, and the
                # delayed path has no Q3/split check — so a split-effective-today row is NOT
                # filled (today's drop). A failed split read (None) skips the fill for this tick
                # entirely (the failure and the cap crossing are logged by the read itself); the
                # summary then counts the pre-filter targets (the capped path).
                _prev_fill_holds = await _prev_close_fill_split_holds(today, _pf_state)
                if _prev_fill_holds is None:
                    _prev_fill_rows = {}
                else:
                    if _prev_fill_holds:
                        _pf_split_held = len(_prev_fill_rows)
                        _prev_fill_rows = {t: r for t, r in _prev_fill_rows.items()
                                           if t not in _prev_fill_holds}
                        _pf_split_held -= len(_prev_fill_rows)
                    _pf_summary_rows = _prev_fill_rows
            _pf_n_snapshots = len(snapshots)
            if _prev_fill_rows:
                _prev_patched, _prev_fill_counts = await _fill_missing_prev_closes(
                    _prev_fill_rows, today, _prev_fill_date)
                if _prev_patched:
                    snapshots = {**snapshots, **_prev_patched}
            _prev_close_fill_summary_once(
                _pf_state, _pf_summary_rows, today, _prev_fill_date,
                n_snapshots=_pf_n_snapshots, n_split_held=_pf_split_held)
    except Exception as _pfe:
        logger.warning(f"#736 prev_close fill skipped this tick: {_safe_err(_pfe)}")
    for ticker, snap in snapshots.items():
        try:
            # Skip warrants, units, non-standard symbols, ETFs, and leveraged products
            _skip = _candidate_skip(ticker, _known_stock_tickers, _non_stock_tickers)
            if _skip in ("skip", "non_stock"):
                continue
            # P2.0b 2026-05-17: fail-safe for unclassified candidates.
            # If a ticker is not in EITHER set, mi_security_types hasn't
            # classified it yet (weekly cadence — gap window up to 7 days).
            # USAX/USGG class names slipped through this gap on 4/20.
            # Skip the unknown — next weekly refresh will classify. Don't
            # per-ticker log (would flood scan_log with thousands of names);
            # the aggregate count is logged once at scan end.
            if _skip == "unclassified":
                _unclassified_skipped += 1
                continue

            prev_close = snap.get("prevDay", {}).get("c", 0)
            prev_volume = snap.get("prevDay", {}).get("v", 0) or 0
            # Current price: min.c (latest minute bar, includes pre/post-market)
            # → day.o (regular session open) → lastTrade.p (fallback)
            # Pre-market: min.c is the only field that updates before 9:30 open
            # Hoisted above the two D-1 floors below (#570) — a pure read off the
            # already-fetched `snap` dict (no extra I/O), so a floor-fail ticker's gap can
            # still be assessed for the visibility log without touching the floors' own
            # admit/reject logic (unchanged below — same comparisons, same order).
            current_price = (
                snap.get("min", {}).get("c")
                or snap.get("day", {}).get("o")
                or snap.get("lastTrade", {}).get("p", 0)
            )
            # #584: today's traded volume off the same already-fetched snap —
            # the SAME-DAY liquidity read for the universe-floor shadow (every
            # live liquidity test reads yesterday; this records this morning).
            # Same expression the live pipeline uses (_snap_today_volume, the
            # _snap_candidate source). Pure dict read, no I/O, no latency.
            _today_vol = _snap_today_volume(snap)

            if not prev_close or prev_close < MIN_PREV_CLOSE:
                _fs = _universe_floor_skip(ticker, prev_close, prev_volume, current_price)
                if _fs:
                    if snap.get(_PREV_CLOSE_FILL_MARK):   # #736: a filled prev close says so
                        _fs["prev_close_source"] = snap[_PREV_CLOSE_FILL_MARK]
                    _universe_floor_skips.append(_fs)
                    # #606: real candidate killed by the D-1 floor — record what a
                    # dollar-volume floor would have to work with (raw inputs only).
                    _record_floor_shadow(ticker, prev_close, prev_volume, _fs["gap_pct"],
                                         today_volume=_today_vol,
                                         current_price=current_price)
                elif not prev_close:
                    # #635 F8 (review fix): prev_close 0 / no `prevDay` key is NOT a sub-$5 name -
                    # `_universe_floor_skip` cannot compute a gap off it and returns None, so the
                    # row used to vanish with no log, no scan_log row and no exception. Counted
                    # into the SAME tick aggregate as the raise-drops below. Tally only: the
                    # `continue` (and so what the scan admits) is exactly as before.
                    _parse_drops.note_no_prev_close(ticker)
                continue

            # Skip illiquid stocks — stale/erroneous quotes create phantom gaps
            if prev_volume < MIN_PREV_DAY_VOLUME:
                _fs = _universe_floor_skip(ticker, prev_close, prev_volume, current_price)
                if _fs:
                    if snap.get(_PREV_CLOSE_FILL_MARK):   # #736: a filled prev close says so
                        _fs["prev_close_source"] = snap[_PREV_CLOSE_FILL_MARK]
                    _universe_floor_skips.append(_fs)
                    # #606: same as above — the volume-floor-fail side of the D-1 gate.
                    _record_floor_shadow(ticker, prev_close, prev_volume, _fs["gap_pct"],
                                         today_volume=_today_vol,
                                         current_price=current_price)
                continue

            _rt_universe.append((ticker, prev_close))   # #489 watchdog: this ticker cleared all non-gap filters

            if not current_price:
                continue

            gap_pct = (current_price - prev_close) / prev_close * 100
            if gap_pct < _pass1_gap_floor():   # #489: superset floor when hybrid on; else MIN_GAP_PCT
                # #605: a name in [EP_CAPTURE_GAP_FLOOR, acting floor) is RECORDED with its
                # full Pass-1 decision vector — record only, admission unchanged (the
                # `continue` below is the same rejection as before). Ends floor censorship:
                # a future floor change can be re-asked against this band's history instead
                # of against a hole (the June/July 9-10% blank). Pure dict build, no I/O.
                if gap_pct >= EP_CAPTURE_GAP_FLOOR:
                    _bf = _snap_candidate(
                        ticker, snap, prev_close, current_price, gap_pct,
                        adv_map, _minutes_since_open)
                    _bf["filter_reason"] = (
                        f"{FILTER_UNIVERSE_BELOW_GAP_FLOOR}: gap {gap_pct:.1f}% < "
                        f"{_pass1_gap_floor():.1f}% admission floor (recorded only)")
                    _bf["reject_stage"] = "gap_floor"
                    _below_floor_rows.append(_bf)
                continue

            # Volume / ADV / open-intensity + the dict shape live in _snap_candidate (#490 RT-1
            # extraction — shared verbatim with the Pass-0 universe admission path).
            candidates.append(_snap_candidate(
                ticker, snap, prev_close, current_price, gap_pct, adv_map, _minutes_since_open))

            # #606: same real-candidate population, the ADMITTED side of the D-1 floor —
            # judging a floor swap needs both directions (recall gained vs. cost incurred).
            # Both floor checks already passed here, so failed_price_floor/failed_volume_floor
            # come back False — recorded anyway for a uniform row shape across both sides.
            # ⚖ THE LINE: this call sits AFTER candidates.append above, and
            # _record_floor_shadow swallows its own failures — a bug in the shadow
            # builder must never un-admit a live candidate.
            _record_floor_shadow(ticker, prev_close, prev_volume, gap_pct,
                                 today_volume=_today_vol,
                                 current_price=current_price)
        except Exception as _pe:  # loud-ok: counted per tick and audited in aggregate right after the loop (#635 F8); a per-ticker line would flood
            # #635 F8: the bulkhead is correct (one malformed row must not kill the scan) and
            # stays exactly as it was - `continue`. What it lacked was any count: a Polygon schema
            # change hitting a SUBSET of tickers would erode candidate coverage forever with no
            # trace. The tally is fail-safe (`str(_pe)` on a hostile exception included), so
            # nothing in this handler can raise into the scan loop.
            _parse_drops.note_raised(ticker, _pe)
            continue

    # #635 F8: aggregate audit of the parse-drops above (thresholds + baseline: the constants by
    # `_ParseDropTally`). ⚠ An `*_error` row PAGES — the L1 `silent_audit_error_window` invariant
    # counts every one — so it fires only past threshold; every tick also logs its counts at INFO,
    # so the ordinary background stays visible and the 4% floor can be re-checked. Fire-and-forget
    # with a strong ref (the _WATCHDOG_BG_TASKS idiom) so a slow audit write can never delay the scan
    # on the ORB path. The WHOLE block is guarded: no part of the alarm may raise into the scan.
    try:
        _n_prev_filled = _prev_fill_counts["alpaca"] + _prev_fill_counts["stored"]
        if _parse_drops.total or _n_prev_filled:   # #736: a fully-filled tick still logs
            logger.info(f"EP scan: candidate build dropped {_parse_drops.total}/{len(snapshots)} "
                        f"snapshot rows ({_parse_drops.n_raised} raised, "
                        f"{_parse_drops.n_no_prev_close} with prev_close 0/missing); "
                        f"prev_close filled {_n_prev_filled} "
                        f"({_prev_fill_counts['alpaca']} alpaca, {_prev_fill_counts['stored']} stored, "
                        f"date {_prev_fill_date})")
        if _parse_drops.should_audit(len(snapshots)):
            logger.error(
                f"EP scan: {_parse_drops.total}/{len(snapshots)} snapshot rows DROPPED in the "
                f"candidate build ({_parse_drops.n_raised} raised, {_parse_drops.n_no_prev_close} "
                f"with prev_close 0/missing; first error: {_parse_drops.first_error}) - "
                f"candidate coverage is eroded this tick")
            _pdt = asyncio.create_task(log_audit_event(
                "ep_candidate_parse_error",
                f"{_parse_drops.total} of {len(snapshots)} snapshot rows dropped in the EP "
                f"candidate build ({_parse_drops.n_raised} raised, "
                f"{_parse_drops.n_no_prev_close} with prev_close 0/missing; "
                f"first error: {_parse_drops.first_error}); "
                f"sample {_parse_drops.sample_raised + _parse_drops.sample_no_prev_close}",
                json.dumps({"n_dropped": _parse_drops.total,
                            "n_raised": _parse_drops.n_raised,
                            "n_no_prev_close": _parse_drops.n_no_prev_close,
                            "n_snapshots": len(snapshots),
                            "first_error": _parse_drops.first_error,
                            "sample_tickers": (_parse_drops.sample_raised
                                               + _parse_drops.sample_no_prev_close),
                            "sample_raised": _parse_drops.sample_raised,
                            "sample_no_prev_close": _parse_drops.sample_no_prev_close,
                            "threshold_min": _PARSE_DROP_AUDIT_MIN,
                            "threshold_frac": _PARSE_DROP_AUDIT_FRAC,
                            "threshold_frac_with_missing": _PARSE_DROP_MISSING_AUDIT_FRAC,
                            "n_prev_close_filled_alpaca": _prev_fill_counts["alpaca"],
                            "n_prev_close_filled_stored": _prev_fill_counts["stored"],
                            "prev_close_fill_date": (_prev_fill_date.isoformat()
                                                     if _prev_fill_date else None),
                            "scan_date": today.isoformat()}),
            ))
            _WATCHDOG_BG_TASKS.add(_pdt)
            _pdt.add_done_callback(_WATCHDOG_BG_TASKS.discard)
    except Exception as _pde:
        logger.warning(f"#635 F8 parse-drop audit dispatch failed: {_pde}")

    # #570: flush the D-1-floor visibility rows NOW, unconditionally — `if not candidates:
    # return []` a few lines below would otherwise silently drop them on a tick with zero
    # real candidates (the exact invisibility this card exists to end). Awaited directly
    # (not asyncio.create_task like the end-of-scan flush) — this write is small (bounded to
    # this tick's floor-fail count) and happens long before the ORB-critical scoring/entry
    # path below, so there is no fire-and-forget GC hazard to manage for it.
    # #605: the below-admission-floor capture rows ride the same flush (ONE batched insert,
    # not a second round trip) with whatever decision-vector fields their stage had in hand.
    def _pre_candidate_row(r: dict) -> dict:
        """scan_log row for a name rejected BEFORE candidacy (universe floor / gap floor /
        Pass-2 floor re-check) — carries exactly the fields that stage computed."""
        return {
            "scan_date": today,
            "ticker": r["ticker"],
            "gap_pct": r.get("gap_pct"),
            "prev_close": r.get("prev_close"),
            "rel_volume": r.get("rel_volume"),
            "filter_reason": r.get("filter_reason"),
            "scan_time_et": now_et,
            "projected_vol_multiple": r.get("projected_vol_multiple"),
            "adv": r.get("adv"),
            "adv_source": r.get("adv_source"),
            "minutes_since_open": _minutes_since_open,
            "gap_pct_rt": r.get("gap_pct_rt"),
            "gap_pct_delayed": r.get("gap_pct_delayed"),
            "price_source": r.get("price_source"),
            "rt_price_age_s": r.get("rt_price_age_s"),
            "prev_close_alpaca": r.get("prev_close_alpaca"),
            "reject_stage": r.get("reject_stage"),
            "current_price": r.get("current_price"),
            "prev_day_volume": r.get("prev_day_volume"),
            "today_volume": r.get("today_volume"),
            "prev_close_source": r.get("prev_close_source"),   # #736: set only on a filled row
        }

    if _universe_floor_skips or _below_floor_rows:
        try:
            await log_ep_scan_candidates([
                _pre_candidate_row(r)
                for r in (_universe_floor_skips + _below_floor_rows)
            ])
        except Exception as e:
            logger.warning(f"#570/#605 pre-candidate scan_log write failed: {e}")

    # #606 dollar-volume-floor shadow — fire-and-forget, same contract as
    # ep_shortlist_shadow / catalyst_tier_shadow: never blocks the scan, one batched
    # insert for the whole tick's rows. Strong task ref via _WATCHDOG_BG_TASKS
    # (asyncio.create_task only keeps a weak one — it would otherwise be GC'd
    # mid-flight).
    if _dv_floor_shadow_rows:
        try:
            from agents.market_intelligence.universe_floor_shadow import (
                record_universe_floor_shadow)
            _dvt = asyncio.create_task(
                record_universe_floor_shadow(_dv_floor_shadow_rows))
            _WATCHDOG_BG_TASKS.add(_dvt)
            _dvt.add_done_callback(_WATCHDOG_BG_TASKS.discard)
        except Exception as e:
            logger.warning(f"#606 universe-floor shadow dispatch failed: {e}")

    # #489 Pass 2 — real-time Alpaca SIP confirm on the (superset) candidates BEFORE ranking/scoring,
    # so the sort, top-20 cap, _score_ep, scan_log row, and the ORB decision all read the
    # authoritative gap. No-op (candidates unchanged, byte-identical) when EP_RT_PASS2_ENABLED is off.
    # #489: capture the PRE-Pass-2 superset (the 5%-floor delayed candidates = the hybrid-catchable class)
    # so the watchdog EXCLUDES them and flags only the TRUE residual (delayed <5%, never a candidate). Else a
    # 5-10%-delayed ticker that Pass-2 shadow-drops double-fires floor-flip + watchdog (AEHR, 7/21).
    _superset = {c["ticker"] for c in candidates}
    # #643: one dict, created fresh per tick, threaded into BOTH the overlay (which fills it) and
    # the watchdog (which reads it) — the SAME object, so a future refactor cannot silently
    # disconnect the two and resurrect the BGSI "declined re-reported as missed" defect.
    _declined_this_tick: dict = {}
    # #490 Pass-0 — full-universe rt overlay (no-op + no fetch when EP_RT_UNIVERSE_ENABLED is off,
    # the deploy default). One universe fetch per tick: Pass-2 and the watchdog reuse `_rt_snaps`.
    candidates, _rt_snaps = await _apply_rt_universe_overlay(
        candidates, _rt_universe, snapshots, adv_map, _minutes_since_open, now_et, _prev_trade_date,
        declined_out=_declined_this_tick)
    _pre_pass2 = list(candidates)   # #605: the set Pass-2 decides over, for drop capture below
    candidates = await _apply_realtime_pass2(
        candidates, now_et, prev_trade_date=_prev_trade_date, snaps=_rt_snaps)
    # #605: Pass-2's floor re-check silently discarded every superset-only name (delayed gap
    # 5-9% that the rt read did not confirm) and every authoritative flip-down removal — full
    # decision vectors in hand, zero rows anywhere. RECORD them (capture only; the drop itself
    # is unchanged — these dicts are already out of `candidates`). Fire-and-forget with a strong
    # task ref (asyncio only keeps a weak one — the _WATCHDOG_BG_TASKS idiom).
    try:
        _p2_kept = {c["ticker"] for c in candidates}
        _p2_dropped = [c for c in _pre_pass2 if c["ticker"] not in _p2_kept]
        if _p2_dropped:
            for _dc in _p2_dropped:
                _dc["filter_reason"] = (
                    f"{FILTER_UNIVERSE_BELOW_GAP_FLOOR}: decided gap {_dc['gap_pct']:.1f}% < "
                    f"{MIN_GAP_PCT:.1f}% after real-time confirm (recorded only)")
                _dc["reject_stage"] = "gap_floor"
            _p2t = asyncio.create_task(log_ep_scan_candidates(
                [_pre_candidate_row(_dc) for _dc in _p2_dropped]))
            _WATCHDOG_BG_TASKS.add(_p2t)
            _p2t.add_done_callback(_WATCHDOG_BG_TASKS.discard)
    except Exception as _p2e:  # loud-ok: capture-only — the scan itself must never die here
        logger.warning(f"#605 pass-2 floor-drop capture failed: {_p2e}")
    # #489: launch the alert-only miss watchdog CONCURRENTLY, not inline — it fetches the full RT universe
    # (~34 sequential Alpaca calls) and must NEVER sit on the ORB-window scoring/entry critical path (its
    # result is never consumed). Audit-only (send_rt_miss_digest sends the morning summary); the task-set
    # holds a strong ref (asyncio only keeps a weak one).
    # #490: exclusion set = the pre-Pass-2 superset ∪ anything that IS a candidate now (a Pass-0
    # authoritative admit is a real scan candidate — the watchdog must not re-flag it as a miss).
    _wt = asyncio.create_task(_rt_miss_watchdog(
        _rt_universe, _superset | {c["ticker"] for c in candidates}, now_et, snaps=_rt_snaps,
        declined=_declined_this_tick))
    _WATCHDOG_BG_TASKS.add(_wt)
    _wt.add_done_callback(_WATCHDOG_BG_TASKS.discard)

    # Sort by gap size descending. Since the SHORTLIST PRE-SCORE flip below this is
    # no longer the acting order (unless the flag is OFF) — it stays first so
    # rank_by_gap is always the true gap-counterfactual, and so the flag-OFF revert
    # restores gap ordering EXACTLY (stable sort, untouched).
    candidates.sort(key=lambda c: c["gap_pct"], reverse=True)
    rank_by_gap = {c["ticker"]: i + 1 for i, c in enumerate(candidates)}

    # ── SHORTLIST PRE-SCORE FLIP (2026-08-22, OPERATOR-DIRECTED) ──────────────────
    # The graded shortlist (top SHORTLIST_SIZE below) is ranked by the three-term
    # pre-score (ep_rubric.SHORTLIST_WEIGHTS: liquidity 15×3 / flat gap 10×1 /
    # theme 10×1), NOT by gap size — the same-day separation change deleted gap
    # size from the SCORE for running backwards on real EPs (AUC 0.34), and the
    # operator caught it still deciding who gets looked at: "how are we still
    # using it after all this work". ONE revert flag — `ep_shortlist_prescore`
    # runtime toggle / EP_SHORTLIST_PRESCORE_ENABLED env, default ON; OFF → gap
    # ordering acts, byte-identical pre-change behaviour, no redeploy (~60s
    # toggle cache). Fail direction on ANY error here: gap ordering acts, loudly.
    # Both orderings are recorded per candidate per tick in mi_ep_shortlist_shadow
    # (raw inputs only — see ep_shortlist_shadow.py). Evidence + honest scope
    # (recovery is at most ONE name; this is coherence + future-proofing):
    # docs/setups/magna53_ep.md change log 2026-08-22 +
    # docs/analysis/shortlist_survival_stage0_2026-08-22.md.
    _prescore_live = True
    try:
        _prescore_live = await get_runtime_toggle(
            "ep_shortlist_prescore", "EP_SHORTLIST_PRESCORE_ENABLED", default=True)
    except Exception as _pse:  # loud-ok: get_runtime_toggle fails open internally; belt+braces
        logger.warning(f"ep_shortlist_prescore toggle read failed — prescore stays ON: {_pse}")
    rank_by_prescore: dict[str, int] = {}
    _shortlist_shadow_rows: list[dict] = []
    if candidates:
        # #694: the ranking reads LAST NIGHT'S completed volume (see `_last_night_adv_map`); grading's
        # `adv_map` is untouched.
        _last_night_adv = await _last_night_adv_map(today)
        try:
            from agents.market_intelligence.ep_shortlist_shadow import (
                build_shortlist_shadow_rows, compute_shortlist_ranking)
            _sl_entries, rank_by_prescore = compute_shortlist_ranking(
                candidates, _in_active_theme_set, last_night_adv=_last_night_adv)
            # Sorted COPY first, assign second — any exception lands BEFORE the
            # list mutates, so the fail direction (gap ordering) is airtight.
            _pre_order = sorted(candidates, key=lambda c: rank_by_prescore[c["ticker"]])
            if _prescore_live:
                candidates[:] = _pre_order
            _shortlist_shadow_rows = build_shortlist_shadow_rows(
                _sl_entries, rank_by_prescore, rank_by_gap,
                acting_key="prescore" if _prescore_live else "gap",
                minutes_since_open=_minutes_since_open)
        except Exception as _sre:  # loud-ok: fail direction = gap ordering (pre-change behaviour)
            logger.warning(f"shortlist pre-score failed — gap ordering acts this tick: {_sre}")
            rank_by_prescore = {}
            _shortlist_shadow_rows = []
    # The rank the ACTING order produced — the graded cohort is candidates[:SHORTLIST_SIZE]
    # under this order (used by the ADV-probe boundary below).
    _rank_acting = (rank_by_prescore if (_prescore_live and rank_by_prescore)
                    else rank_by_gap)
    logger.info(f"Gap candidates ≥{MIN_GAP_PCT}%: {len(candidates)}"
                + (f" (top: {candidates[0]['ticker']} {candidates[0]['gap_pct']:.1f}%)" if candidates else ""))
    # P2.0b 2026-05-17: log aggregate count of unclassified-skip — surfaces
    # when the weekly mi_security_types refresh is overdue. If this is high
    # (≥10/scan), there are many new tickers that haven't been classified;
    # consider bumping the refresh cadence from weekly to daily.
    if _unclassified_skipped > 0:
        logger.info(
            f"EP scan: {_unclassified_skipped} candidates skipped — unclassified "
            f"(not in mi_security_types). Weekly refresh runs Mondays; if "
            f"this number is high consistently, bump to daily."
        )
    if not candidates:
        return []

    # Batch-fetch volume history for all candidates (one DB query)
    candidate_tickers = [c["ticker"] for c in candidates]
    vol_history_map = await get_volume_history(candidate_tickers)
    # SHADOW (2026-09-04, vol-conviction post-open probe — see the `vol_percentile_shadow`
    # block below + docs/setups/magna53_ep.md Known Limitations). mi_daily_closes-sourced
    # companion history — never fed into vol_pct/_score_ep, telemetry only. Fail-open: an
    # empty map here just means the shadow has nothing to rank against for that ticker.
    try:
        vol_history_daily_map = await get_volume_history_daily_closes(candidate_tickers, today)
    except Exception as _vhd_e:
        logger.warning(f"vol_history_daily_map fetch failed (shadow-only, non-fatal): {_vhd_e}")
        vol_history_daily_map = {}

    # Batch-fetch 3-month-ago closes for prior momentum check
    prior_3m_map: dict[str, float] = {}
    try:
        pool = await get_pool()
        target_date = today - timedelta(days=90)
        async with pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT DISTINCT ON (ticker) ticker, close
                FROM mi_daily_closes
                WHERE ticker = ANY($1) AND trade_date <= $2 AND trade_date >= $3
                ORDER BY ticker, trade_date DESC
            """, candidate_tickers, target_date, target_date - timedelta(days=14))
        prior_3m_map = {r["ticker"]: float(r["close"]) for r in rows}
    except Exception as e:
        logger.warning(f"Failed to fetch 3-month closes for prior momentum: {e}")

    # Compute proper 20-day ADV for non-universe candidates.
    # Top SHORTLIST_SIZE are the scored cohort (under the ACTING order — prescore
    # since 2026-08-22, gap on revert). The next ranks up to ADV_BACKFILL_LIMIT are
    # a telemetry-only probe (Option 2): synthesize ADV → rel_volume so we can
    # detect "did rank 21-50 candidates with high rel_volume turn into winners?"
    # Without ADV those rows hit mi_ep_scan_log with placeholder prevDay.v which
    # is useless for outcome analysis. Probe-stage results emit an
    # `ep_adv_probe_synthesized` audit event — `data_gated_reviews.yaml`
    # entry `adv_probe_retirement` triggers a manual review at 30 days.
    non_universe = [c for c in candidates[:ADV_BACKFILL_LIMIT] if c["adv_source"] == "pending"]
    if non_universe:
        logger.info(f"Fetching 20-day ADV for {len(non_universe)} non-universe candidates (incl. rank 21-50 probe)...")
        adv_tasks = [_compute_adv_from_polygon(c["ticker"], today) for c in non_universe]
        adv_results = await asyncio.gather(*adv_tasks)
        for c, computed_adv in zip(non_universe, adv_results):
            if computed_adv:
                c["adv"] = computed_adv
                c["adv_source"] = "polygon_20d"
                c["rel_volume"] = round(c["today_volume"] / computed_adv, 2) if computed_adv > 0 else None
                if c["rel_volume"] and _minutes_since_open and _minutes_since_open >= 15:
                    c["projected_vol_multiple"] = round(c["rel_volume"] * (_SESSION_MINUTES / _minutes_since_open), 1)
                logger.info(f"  {c['ticker']}: ADV={computed_adv:,.0f} → rel_vol={c.get('rel_volume')}x")
                # Probe-only event for the backfilled-but-ungraded ranks (the
                # slice past SHORTLIST_SIZE under the ACTING order — prescore
                # since 2026-08-22). The top-SHORTLIST_SIZE cohort is the
                # canonical scored set and doesn't need a separate event.
                gap_rank = rank_by_gap.get(c["ticker"])
                _acting_rank = _rank_acting.get(c["ticker"])
                if _acting_rank and _acting_rank > SHORTLIST_SIZE:
                    await log_audit_event(
                        "ep_adv_probe_synthesized",
                        f"{c['ticker']} rank={_acting_rank} gap={c['gap_pct']:.1f}% rel_vol={c['rel_volume']}x",
                        json.dumps({
                            "ticker": c["ticker"],
                            "scan_date": today.isoformat(),
                            "rank_by_gap": gap_rank,
                            "rank_by_prescore": rank_by_prescore.get(c["ticker"]),
                            "gap_pct": round(c["gap_pct"], 2),
                            "adv_polygon_20d": int(computed_adv),
                            "rel_volume": c.get("rel_volume"),
                            "projected_vol_multiple": c.get("projected_vol_multiple"),
                            "today_volume": int(c["today_volume"]),
                        }),
                    )

    # Batch-fetch MIN close over last 5 trading days for extension check.
    # Using MIN (not the close from exactly 5 days ago) catches stocks that surged
    # 3 days ago and are now re-extending — a single look-back point would miss this.
    extension_map: dict[str, float] = {}
    try:
        window_start = today - timedelta(days=10)  # ~5 trading days + buffer
        async with pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT ticker, MIN(close) AS low_close
                FROM mi_daily_closes
                WHERE ticker = ANY($1) AND trade_date >= $2 AND trade_date < $3
                GROUP BY ticker
            """, candidate_tickers, window_start, today)
        extension_map = {r["ticker"]: float(r["low_close"]) for r in rows}
    except Exception as e:
        logger.warning(f"Failed to fetch 5-day closes for extension check: {e}")

    # Batch-fetch recent EP alerts for cooldown check (same ticker in last 60 days)
    # Also check today — skip re-scoring tickers already alerted in an earlier scan run
    cooldown_tickers: set[str] = set()
    cooldown_last_alert: dict = {}  # #170 shadow: ticker -> most-recent prior alert_date
    already_today: set[str] = set()
    try:
        async with pool.acquire() as conn:
            # LIVE rows only (#268 review, 2026-06-11): replay batches insert
            # source='historical_scan' rows across the cooldown window —
            # unfiltered, they SUPPRESS real EP alerts (the one trade-path
            # contamination the replay could cause).
            rows = await conn.fetch(f"""
                SELECT DISTINCT ticker FROM mi_ep_alerts
                WHERE ticker = ANY($1) AND alert_date >= $2 AND alert_date < $3
                  AND {LIVE_SOURCE_SQL}
            """, candidate_tickers, today - timedelta(days=EP_COOLDOWN_DAYS), today)
            cooldown_tickers = {r["ticker"] for r in rows}
            rows_today = await conn.fetch(f"""
                SELECT DISTINCT ticker FROM mi_ep_alerts
                WHERE ticker = ANY($1) AND alert_date = $2
                  AND {LIVE_SOURCE_SQL}
            """, candidate_tickers, today)
            already_today = {r["ticker"] for r in rows_today}
    except Exception as e:
        logger.warning(f"Failed to fetch EP cooldown data: {e}")

    # #170 shadow: prior-alert dates for the re-setup classifier. SEPARATE query,
    # independently fail-open, so it can NEVER affect the cooldown suppression
    # above (on any failure the dict stays empty -> the shadow simply no-ops).
    try:
        async with pool.acquire() as conn:
            _date_rows = await conn.fetch(f"""
                SELECT ticker, MAX(alert_date) AS last_alert FROM mi_ep_alerts
                WHERE ticker = ANY($1) AND alert_date >= $2 AND alert_date < $3
                  AND {LIVE_SOURCE_SQL}
                GROUP BY ticker
            """, candidate_tickers, today - timedelta(days=EP_COOLDOWN_DAYS), today)
            cooldown_last_alert = {r["ticker"]: r["last_alert"] for r in _date_rows}
    except Exception as e:
        logger.warning(f"#170 shadow: failed to fetch cooldown last-alert dates: {e}")

    # Score each candidate (rate-limited FMP calls)
    results = []
    scan_log: list[dict] = []  # accumulated for batch DB write at end
    # #533 Change 6 — catalyst-tier record inputs (raw LLM grade + the lattice verdict
    # that ACTED + live_side), accumulated per graded candidate and batch-written
    # fire-and-forget after the loop (same contract as scan_log). The table is read by
    # nothing in the scan; its only reader is the read-only flip monitor
    # (health_checks.run_catalyst_lattice_monitor). See catalyst_tier_shadow.py.
    _tier_shadow_inputs: list[dict] = []

    def _scan_row(c: dict, *, reason: str | None, ep_score: float | None,
                  tier: str | None, catalyst_quality: str | None,
                  stage: str | None = None) -> dict:
        # #605: extension_pct + days_since_prior_alert are derived HERE from the maps the
        # gates themselves read, so EVERY row carries them — not only the rows a gate
        # killed (the survivor rows are the counterfactual denominators).
        _lc5 = extension_map.get(c["ticker"])
        _pc = c.get("prev_close")
        _ext = (round((_pc - _lc5) / _lc5 * 100, 2)
                if _lc5 and _lc5 > 0 and _pc else None)
        _last_alert = cooldown_last_alert.get(c["ticker"])
        return {
            "scan_date": today,
            "ticker": c["ticker"],
            "gap_pct": c.get("gap_pct"),
            "prev_close": c.get("prev_close"),
            "rel_volume": c.get("rel_volume"),
            "filter_reason": reason,
            "ep_score": ep_score,
            "score_tier": tier,
            "catalyst_quality": catalyst_quality,
            "scan_time_et": now_et,
            "rank_by_gap": rank_by_gap.get(c["ticker"]),
            "projected_vol_multiple": c.get("projected_vol_multiple"),
            "pm_rvol": c.get("pm_rvol"),
            "adv": c.get("adv"),
            "adv_source": c.get("adv_source"),
            "minutes_since_open": _minutes_since_open,
            # #490 G1 (design M5/C4 — REQUIRED RT-1 scope): the per-row rt-vs-delayed evidence
            # the RT-2 shadow gates read. Columns exist since #489; never threaded until now.
            "gap_pct_rt": c.get("gap_pct_rt"),
            "gap_pct_delayed": c.get("gap_pct_delayed"),
            "price_source": c.get("price_source"),
            "rt_price_age_s": c.get("rt_price_age_s"),
            "prev_close_alpaca": c.get("prev_close_alpaca"),
            # #736: where a FILLED prev close came from (NULL on every Polygon-denominator row)
            "prev_close_source": c.get("prev_close_source"),
            # #605 decision-vector columns (2026-08-29): every gate/score INPUT that was in
            # hand when this row was written. NULL = genuinely not computed at this stage
            # (e.g. no catalyst on a pre-grading kill) — never "computed then discarded".
            # Registry + test: ep_decision_vector.py / test_605_decision_vector_capture.py.
            "reject_stage": stage,
            "current_price": c.get("current_price"),
            "prev_day_volume": c.get("prev_day_volume"),
            "today_volume": c.get("today_volume"),
            "pm_rvol_baseline_n": c.get("pm_rvol_baseline_n"),
            "days_since_prior_alert": ((today - _last_alert).days
                                       if _last_alert else None),
            "extension_pct": _ext,
            "quality_adv_dollar": c.get("quality_adv_dollar"),
            "atr_pct": c.get("atr_pct"),
            "market_cap": c.get("market_cap"),
            "vol_percentile": c.get("vol_percentile"),
            "prior_3m_change": c.get("prior_3m_change"),
            "float_shares": c.get("float_shares"),
            "in_active_theme": c["ticker"] in _in_active_theme_set,
            "llm_catalyst_quality": c.get("llm_catalyst_quality"),
            "score_breakdown": c.get("score_breakdown"),
            "ep_bar": float(ep_threshold),
            "score_side": "separation" if _sep_live else "legacy",
            "rank_by_prescore": rank_by_prescore.get(c["ticker"]),
        }

    def _log_filtered(c: dict, reason: str, stage: str | None = None) -> None:
        # catalyst fields ride on `c` (set the moment they are computed), so a row killed
        # AFTER grading carries its grade even though tier/score were never assigned —
        # the 88%-unreconstructible-catalyst hole (#605).
        scan_log.append(_scan_row(
            c, reason=reason, ep_score=None, tier=None,
            catalyst_quality=c.get("acting_catalyst_quality"), stage=stage,
        ))

    # ── #624 LOW-CAP LANE — SHADOW RECORDER (2026-09-04, operator-approved) ─────────────
    # Over the FULL candidate list BEFORE the shortlist cut below: the graded loop sees only
    # the top-SHORTLIST_SIZE, the liquidity-led pre-score sorts small caps LAST, and the
    # $500M floor kills the rest at check_filters — so the lane's population (sub-$500M,
    # gap >= 15%, volume percentile >= 90 at a post-open tick) has never been seen by any
    # study. THE LINE: this call SNAPSHOTS the board and DETACHES a task (strong ref in
    # _WATCHDOG_BG_TASKS); it never awaits, never mutates `candidates` or any map, sets no
    # key on any candidate, adds no `continue` and no `_log_filtered` — the acting scan is
    # byte-identical with the hook on / off / raising (tests/test_624_lowcap_lane.py runs
    # this function end to end to prove it). Lazy import: ep_detector is on
    # scripts/exec_loaded_modules.txt and the lane module must stay off it.
    try:
        from agents.market_intelligence.lowcap_lane import schedule_lowcap_lane_tick
        schedule_lowcap_lane_tick(
            candidates, today=today, now_et=now_et, minutes_since_open=_minutes_since_open,
            vol_history_daily_map=vol_history_daily_map, extension_map=extension_map,
            cooldown_tickers=cooldown_tickers, cooldown_last_alert=cooldown_last_alert,
            rank_by_prescore=rank_by_prescore, rank_by_gap=rank_by_gap,
            acting_rank=_rank_acting, regime_label=regime_label, bg_tasks=_WATCHDOG_BG_TASKS)
    except Exception as _lle:  # loud-ok: shadow-only — the acting scan never depends on the lane
        logger.warning(f"#624 low-cap lane dispatch failed (shadow-only, non-fatal): {_lle}")

    # Log candidates beyond the graded-shortlist cap. Both reason forms keep the
    # "outside top-20" substring the downstream classifiers key on
    # (missed_outcomes / ep_selectivity_breakdowns / ep_latency_audit); the
    # flag-OFF form is byte-identical to the pre-2026-08-22 string.
    for c in candidates[SHORTLIST_SIZE:]:
        if _prescore_live and rank_by_prescore:
            _log_filtered(c, (
                f"outside top-{SHORTLIST_SIZE} shortlist "
                f"(prescore rank {rank_by_prescore.get(c['ticker'])}, "
                f"gap {c['gap_pct']:.1f}%)"), stage="shortlist_cap")
        else:
            _log_filtered(c, f"outside top-{SHORTLIST_SIZE} gap cap (gap {c['gap_pct']:.1f}%)",
                          stage="shortlist_cap")

    # #444 mode-label sweep: the catalyst-downgrade Telegram below (prose-mismatch
    # branch) is MAGNA53-bound. Resolve the owning strategy's account_mode lazily
    # (fetched at most once per scan tick, only if a downgrade actually fires) so
    # the label reflects live vs paper instead of the legacy global default —
    # without adding a DB round-trip to the common no-downgrade path.
    _magna53_mode_fetched = False
    _magna53_account_mode: str | None = None

    # ── #490 §6.1 — real-time volume/RVOL refresh (co-requisite, SEPARATE flip) ────────────
    # ONE batched Alpaca minute-bars call on the scored cohort only (≤20 syms), summed into the
    # two RVOL@T anchors. The delayed `day.v`/`min.av` hasn't seen the flat-premarket class's
    # real session volume, so the session anchor false-rejects (`session_rvol_too_low`) exactly
    # the names the RT gap admits. Authority = `ep_rt_volume_authoritative` runtime toggle
    # (default off; RT-5, operator-flipped ≥3 market days after the gap flip). Toggle off →
    # shadow telemetry only (ep_rt_volume_shadow / ep_rt_rvol_gate_flip — the named flip list).
    # Master flag off → no fetch, byte-identical.
    # ⚠ The rt read is only ever consulted for a bucket it actually MEASURED — see
    # `_rt_anchor_measured` / `_apply_rt_volume`. An anchor with zero published bars (the
    # 09:30-tick shape) falls back to the delayed number and NEVER rejects on the absence.
    _rt_vol_map: dict = {}
    _rt_vol_authoritative = False
    if EP_RT_UNIVERSE_ENABLED and EP_RT_PASS2_ENABLED and candidates:
        try:
            _rt_vol_authoritative = await get_runtime_toggle(
                "ep_rt_volume_authoritative", "EP_RT_VOLUME_AUTHORITATIVE", default=False)
            from agents.market_intelligence.collector import get_alpaca_minute_cum_volumes
            _rt_vol_map = await get_alpaca_minute_cum_volumes(
                [c["ticker"] for c in candidates[:SHORTLIST_SIZE]], now_et)
        except Exception as _ve:  # loud-ok: rt volume degrades to the delayed read — today's behavior
            logger.warning(f"#490 rt volume fetch failed (delayed volume keeps deciding): {_ve}")
            _rt_vol_map = {}

    # ── #533 Change 6 — CATALYST TIER FLIP (2026-08-22, OPERATOR-SIGNED) ──────────────
    # The corrected lattice (catalyst_tier_shadow) is the LIVE catalyst tier: its verdict
    # replaces the raw LLM grade at EVERY decision point — grade-settle (so the admission
    # filters read it), after each raw-grade mutation, and the final resolve before
    # _score_ep (ONE GRADE EVERYWHERE, 2026-08-22 consistency fix — the resolves all go
    # through _resolve_acting_catalyst_quality). ONE revert flag —
    # `catalyst_tier_lattice` runtime toggle / CATALYST_TIER_LATTICE_ENABLED env, default
    # ON; OFF = raw LLM grade acts everywhere, byte-identical pre-flip behaviour.
    # Evidence + operator quote: docs/setups/magna53_ep.md change log 2026-08-22. Fail
    # direction on ANY error here: the raw grade acts (pre-flip behaviour), loudly —
    # never a dead scan.
    _lattice_live = True
    _board_sectors: dict[str, Optional[str]] = {}
    try:
        from agents.market_intelligence.catalyst_tier_shadow import fetch_board_sectors
        _lattice_live = await get_runtime_toggle(
            "catalyst_tier_lattice", "CATALYST_TIER_LATTICE_ENABLED", default=True)
        if candidates:
            _board_sectors = await fetch_board_sectors([c["ticker"] for c in candidates])
    except Exception as _lce:  # loud-ok: flip degrades to the raw-grade (pre-flip) path
        logger.warning(f"catalyst lattice setup failed — LLM grade acts this tick: {_lce}")
        _lattice_live = False

    # Theme BELONGING, STAGE 1 for the graded cohort — one small closes query for the names
    # the basket context does not already hold, then pure arithmetic: listed, or a correlation
    # SHORTLIST of paying-stage themes (a filter, never a verdict — ep_theme_belonging.py "why
    # two stages"). STAGE 2 (the fit judgement, one bounded Sonnet call per shortlisted name
    # per day) runs inside the loop below, once the FMP profile is in hand, and is what
    # decides. `_theme_bonus_input` is THE seam every `_score_ep` call below reads its
    # `in_active_theme` argument through: toggle OFF -> list membership (pre-fix,
    # byte-identical); ON -> the belonging verdict, falling back to list membership for any
    # name without a read or without a verdict.
    _belonging: dict = {}
    _belonging_score_ms = 0.0
    _belonging_shadow_inputs: list[dict] = []
    _fit_budget = None
    if _belonging_ctx is not None and candidates:
        try:
            from agents.market_intelligence.ep_theme_belonging import FitBudget, score_candidates
            _bt0 = time.monotonic()
            _belonging = await score_candidates(
                _belonging_ctx, [c["ticker"] for c in candidates[:SHORTLIST_SIZE]])
            _belonging_score_ms = (time.monotonic() - _bt0) * 1000.0
            _fit_budget = FitBudget()
        except Exception as _ble:  # loud-ok: list membership decides — the pre-fix read
            logger.warning(f"EP scan: theme belonging scoring failed ({_ble}) — list membership decides this tick")
            _belonging = {}

    def _theme_bonus_input(_tk: str) -> bool:
        # imported at module top — this is called ~5x per graded candidate per tick
        return resolve_theme_bonus_input(
            _tk in _in_active_theme_set, _belonging.get((_tk or "").upper()), _belonging_live)

    # #624 paper lane: names the loop below turns away ONLY on the market-cap floor (filled in
    # the FILTER_MCAP_TOO_SMALL branch; read by the detached lane dispatch at the end).
    _lowcap_paper_candidates: list = []

    async def _grade_admitted(c: dict, ticker: str, rel_volume, *, lane=None,
                              _log_filtered=_log_filtered, scan_log=scan_log, results=results,
                              _tier_shadow_inputs=_tier_shadow_inputs,
                              _score_shadow_inputs=_score_shadow_inputs,
                              _belonging_shadow_inputs=_belonging_shadow_inputs,
                              _fit_budget=_fit_budget) -> None:
        """The graded tail of the per-candidate loop below — volume-conviction percentile,
        catalyst grade, post-grade filters, score, earnings override, result + alert insert —
        extracted VERBATIM (2026-10-10, #624 paper lane) so the small-cap PAPER lane grades its
        names with THIS code, never a restatement of it. `return` here is the loop's old
        `continue`.

        LIVE (`lane is None`, the only way the loop below calls it): every default above IS the
        object the loop used before the extraction, so the live path is byte-identical
        (tests/test_624_lowcap_lane.py runs the scan end to end on/off/raising).

        LANE (`lowcap_paper_lane`, after live grading has finished, detached): the caller passes
        ONLY `lane=` (its LaneSink). The prologue below points the sinks at the lane's — scan
        rows, results, a `_log_filtered` that writes lane rows, throwaway shadow lists, no
        theme-fit budget (the per-day fit counter is the live scan's) — so a lane call can never
        fall through to the live objects bound above as defaults. In the body `lane` swaps
        exactly five things: the grade cache + re-poll state (the lane's own), the alert writer
        (the lane's own table — NEVER mi_ep_alerts, which the live order step reads), the
        allocator enqueue (skipped), the two catalyst Telegrams (skipped — the lane pages only on
        failures) and the M&A question budget pool ('shared' — the EP reserve stays the live
        scan's). Gates, grader, score and order are the live ones."""
        nonlocal _magna53_mode_fetched, _magna53_account_mode
        if lane is not None:
            _log_filtered, scan_log, results = lane.log_filtered, lane.scan_rows, lane.results
            _tier_shadow_inputs, _score_shadow_inputs, _belonging_shadow_inputs = [], [], []
            _fit_budget = None
        _ma_pool = "ep" if lane is None else "shared"   # which M&A headline-question budget this grade spends
        # Volume conviction percentile — only valid pre-open (compares cumulative
        # to full-day ADV history). Post-open the partial-day cumulative would
        # falsely rank near 0 against full-day distributions, so return neutral.
        # ⚠ 2026-09-04 CORRECTION: the line this comment used to end on ("post-open
        # conviction is captured via projected_vol_multiple") is FALSE and was never
        # true — verified against the live code, not asserted. `projected_vol_multiple`
        # only feeds `_score_ep`'s LIQUIDITY fallback tier, which only fires when
        # `adv_dollar is None` (new/thin-history listings); for any candidate with a
        # known ADV — the normal case, and true of CHPT (2026-09-03, adv_dollar known,
        # projected_vol_multiple=392.1x, liquidity component scored 0 from the ADV$
        # tiers, not from proj_vol) — it is read nowhere else in the scorer. Post-open,
        # `vol_conviction` is a HARDCODED neutral (0 points, same as a dead stock) for
        # every candidate, full stop. SHADOW instrumentation below measures the honest
        # fix; nothing here changes live scoring. Full writeup + evidence:
        # docs/setups/magna53_ep.md "Known limitations / open questions".
        if _minutes_since_open is None:
            vol_pct = _volume_percentile(c["today_volume"], vol_history_map.get(ticker, []))
        elif vol_history_daily_map.get(ticker):
            # LIVE since 2026-09-04 (operator-directed: "we should fix and monitor, not
            # shadow unless you have a valid reason"). BUG FIX, not a criteria change —
            # no weight, tier or bar moved; the rubric always intended to score volume
            # conviction and this input was a CONSTANT, so a stock trading 11x its
            # all-time-high volume scored identically to a dead one (CHPT 2026-09-03,
            # which the operator flagged on day one).
            #
            # Why the old hardcode existed and why this is safe: ranking a PART-DAY
            # cumulative against FULL-DAY history would rank almost everything near
            # zero, so returning neutral was the cautious choice. But neutral scores 0
            # points, identical to a genuine zero — the caution bought nothing and cost
            # the whole signal. The tier table only pays at the 70th/90th percentile,
            # so an ordinary part-day session still lands below both cuts exactly as
            # neutral did; only a genuinely extreme session can now differ.
            #
            # Measured before shipping, both populations: 1 admission flip in 109
            # mcap-excluded names (a -1.0R loser) and ZERO flips in 234 names the stack
            # actually scored over 90 days. It is a correct measurement with a small
            # blast radius, monitored by the `vol_conviction_shadow` audit row below.
            # `vol_history_daily_map` is mi_daily_closes-sourced BECAUSE the adv_20 map
            # covers only the ~2,400 RS-ranked names and returns "unknown -> 50" for most
            # off-universe EP candidates, CHPT included.
            vol_pct = _volume_percentile(c["today_volume"], vol_history_daily_map[ticker])
        else:
            # No usable history for this ticker -> neutral, exactly as before. Fail-open:
            # a missing history must never be read as "no conviction".
            vol_pct = 50.0
        c["vol_percentile"] = vol_pct  # #605: score input, persisted per candidate

        # SHADOW ONLY (2026-09-04, telemetry — CHANGE_PROCESS "when not to log": no
        # detection-logic change, so no change-log entry, just this comment + the SSoT
        # limitations note). `vol_pct` above is UNTOUCHED and still what `_score_ep`
        # receives. This computes what an HONEST point-in-time post-open reading would
        # be: TODAY's actual cumulative volume so far (`c["today_volume"]` — the exact
        # same point-in-time number the pre-open branch above already trusts; no
        # lookahead, no projection) ranked against a mi_daily_closes-sourced rolling-
        # 20-day-mean history (`vol_history_daily_map` — NOT `vol_history_map`/adv_20,
        # which only covers the top ~2,400 RS-ranked names and would itself return
        # "unknown → 50" for most off-universe EP candidates, incl. CHPT). The tier
        # table only pays points at the 70th/90th percentile (`ep_rubric.SCORE_WEIGHTS
        # ["vol_conviction"]`), so an ordinary session's partial-day cumulative — well
        # under a full day's total — safely lands below both cuts same as neutral 50
        # does; only a genuinely extreme session (CHPT: 100th percentile at the 09:31
        # tick) can differ from today's hardcoded 0. The paired score comparison + the
        # "would this cross the alert bar" check are logged once per ticker/day further
        # below, next to the scan's other shadow score comparisons (e.g.
        # `perplexity_boost_shadow`).
        c["vol_percentile_shadow"] = (
            _volume_percentile(c["today_volume"], vol_history_daily_map.get(ticker, []))
            if _minutes_since_open is not None and vol_history_daily_map.get(ticker) else None
        )

        # Catalyst cache check — skip FMP/Claude/Perplexity if already evaluated today.
        # A stock oscillating near the 15% threshold gets re-scored every 5 min;
        # the catalyst is the same each time. One evaluation per ticker per day —
        # S6/#405 (2026-07-03): this now holds even when the ticker fails the
        # post-grade filters. Pre-#405 the M&A / routine-catalyst / pm-shares
        # filters ran BEFORE the cache-store, so a filter-skipped ticker (CMCSA
        # hitting the routine-catalyst filter, e.g.) was never cached — full
        # LLM re-grade every 5-min tick (36x/day). Fix: cache the GRADE the
        # moment it's fully computed (Claude + Perplexity + hedge-downgrade),
        # tagged `filters_cleared`; the 3 filters re-run EVERY tick off the
        # cached grade fields (no LLM) because they're time-sensitive — M&A/
        # routine/pm-volume state changes through the morning (BFLY class).
        global _catalyst_cache, _catalyst_cache_date
        global _repoll_shadow_state, _repoll_shadow_date  # #344 re-poll shadow dedup
        if lane is None:
            if _catalyst_cache_date != today:
                _catalyst_cache.clear()
                _catalyst_cache_date = today
            if _repoll_shadow_date != today:
                _repoll_shadow_state.clear()
                _repoll_shadow_date = today
            _grade_cache, _repoll_state = _catalyst_cache, _repoll_shadow_state
        else:
            # #624 paper lane: its OWN grade cache + re-poll state (per ET day, held by the
            # lane) — a lane grade never sits in, reads or clears the live cache.
            _grade_cache, _repoll_state = lane.grade_cache(today), lane.repoll_state(today)

        _has_direct_source = None  # Wave C shadow (#233): set on the uncached grade tick
        grounded_text = None       # #240 judge shadow: the cached path skips the grounded build
        # #692: the grader's answer to the M&A question for THIS candidate (None = unanswered).
        # Bound per candidate so no path can read a previous ticker's answer.
        deal_answer: "DealAnswer | None" = None
        # #692b: the grader's merit grade "as if the deal were not real" (None = not given).
        quality_if_no_deal: "str | None" = None
        # DISPLAY-ONLY (2026-08-27, OKTA alert-coherence fix). Which keep-event — if any —
        # preserved the FLOOR catalyst grade against the floor's OWN revenue safety net, so
        # the alert can NAME the mechanism that acted instead of a hardcoded word. Three
        # different events can do it (earnings carve-out / live prior-year YoY recovery /
        # extraction-failure fail-open) and they must not be reported as each other.
        # Reset per candidate. Set from the DECISION branches (idempotent, re-run every
        # 5-min tick) and NEVER from the audit emits, which are deduped per-ticker-per-day
        # and would blank the label on every tick after the first. Cleared again if a
        # downgrade ultimately DID fire — "kept" must never survive an applied downgrade.
        _floor_grade_kept: "dict | None" = None
        cached = _grade_cache.get(ticker)
        if cached:
            # filters_cleared: True = this grade already passed the M&A/routine/
            # pm-volume filters (pre-#405 cache semantics: only survivors were
            # ever cached, so this is "today's fast path unchanged"). False =
            # graded but still filter-failing; re-run the filters fresh
            # below (no LLM call) instead of trusting a stale pass/fail.
            catalyst_quality = cached.catalyst_quality
            confidence_multiplier = cached.confidence_multiplier
            news_summary = cached.news_summary
            claude_analysis = cached.claude_analysis
            pplx_quality = cached.pplx_quality
            filters_cleared = cached.filters_cleared
            grounded_text = cached.grounded_text  # 7/4: cached-path alerts carry the grade-time corpus (was NULL)
            _has_direct_source = cached.has_direct_source  # #405 Part-1: preserve the display flag on the cached path
            deal_answer = cached.deal_answer  # #692: the grade's own M&A answer re-decides every tick
            quality_if_no_deal = cached.quality_if_no_deal  # #692b
            # #692b: a release already applied on an earlier tick rides the cache (the raw grade
            # there is already the merit grade), so the judge and the scan log see the same fact.
            c["mna_released_on_price"] = cached.mna_released_on_price
            c["quality_if_no_deal"] = cached.quality_if_no_deal

            # ── ONE GRADE EVERYWHERE (2026-08-22 consistency fix, operator-directed) ──
            # Resolve the acting grade the moment the raw grade is in hand. The cache
            # keeps the RAW LLM grade (llm_catalyst_quality — the lattice input, re-
            # resolved every tick: the intraday-regrade design); catalyst_quality from
            # here on is the ONE acting grade every consumer reads — admission filters
            # included. Pre-fix, the filters read the raw grade while the score read
            # the lattice verdict: a real EP mis-graded routine at a sub-12% gap was
            # binned before the correction (and the score) could see it.
            llm_catalyst_quality = catalyst_quality
            catalyst_quality, _lattice_verdict, _live_side = _resolve_acting_catalyst_quality(
                ticker, llm_catalyst_quality, claude_analysis, grounded_text,
                news_summary, _board_sectors, _lattice_live)
            # #605: grade fields ride the candidate dict so a filter-killed row still
            # carries the grade that was in hand (scan_log's catalyst columns were NULL
            # for every post-grade kill — the 88%-unreconstructible hole).
            c["llm_catalyst_quality"] = llm_catalyst_quality
            c["acting_catalyst_quality"] = catalyst_quality

            if not filters_cleared:
                _mna_release: dict = {}
                skip_reason = await _post_grade_filters(
                    ticker, catalyst_quality, claude_analysis, news_summary,
                    c["gap_pct"], c["today_volume"], c.get("pm_rvol"), today,
                    lattice_acting=(_live_side == "lattice"),
                    ma_budget_pool=_ma_pool,
                    deal_answer=deal_answer,
                    release_sink=_mna_release,
                    quality_if_no_deal=quality_if_no_deal,
                )
                if not skip_reason:
                    # #692b: the 09:35 read RELEASED a news-blocked name — re-score it with the
                    # grader's merit grade (the deal is not what the market is trading), persist
                    # the merit grade as the cache's raw grade so every later tick agrees, and run
                    # filters 2-3 on THAT grade, as any fresh survivor faces them.
                    _rel = await _apply_release_merit_grade(
                        ticker, c, llm_catalyst_quality, quality_if_no_deal, _mna_release,
                        claude_analysis, grounded_text, news_summary, _board_sectors,
                        _lattice_live, today)
                    if _rel is not None:
                        llm_catalyst_quality, catalyst_quality, _lattice_verdict, _live_side = _rel
                        cached = cached._replace(catalyst_quality=llm_catalyst_quality,
                                                 mna_released_on_price=True)
                        _grade_cache[ticker] = cached
                        skip_reason = _grade_floor_filters(
                            ticker, catalyst_quality, c["gap_pct"], c["today_volume"],
                            c.get("pm_rvol"), lattice_acting=(_live_side == "lattice"))
                if skip_reason:
                    logger.debug(
                        f"{ticker}: cached grade ({catalyst_quality}) still filtered — {skip_reason}"
                    )
                    _log_filtered(c, skip_reason, stage="post_grade_filter")
                    # Filter-killed GRADED candidates get a tier record too (the
                    # ARM-class evidence hole — see _tier_kill_row).
                    _kill_row = _tier_kill_row(
                        ticker, llm_catalyst_quality, _lattice_verdict, _live_side,
                        claude_analysis, grounded_text, news_summary, c, rel_volume,
                        deal_answer=deal_answer)
                    if _kill_row:
                        _tier_shadow_inputs.append(_kill_row)
                    return
                # A time-sensitive filter input cleared since the grade tick
                # (pm-volume grew, M&A stopped matching, gap moved) — flip the
                # flag and fall through EXACTLY as a fresh survivor would.
                filters_cleared = True
                _grade_cache[ticker] = cached._replace(filters_cleared=True)
                logger.info(f"{ticker}: cached grade ({catalyst_quality}) now clears filters — proceeding")

            profile = await get_fmp_profile(ticker)  # still need profile for neglect/float scoring
            logger.debug(f"{ticker}: using cached catalyst ({catalyst_quality}, {confidence_multiplier}x)")

            # #344 re-poll SHADOW (cached path): if a NEW primary-subject source appeared
            # after a ROUTINE grade within the ORB window, shadow-re-grade ONCE with the
            # full enriched (web-inclusive) corpus and log what WOULD fire — telemetry only,
            # never touches the live grade or the cache. This is the BFLY mechanism (the
            # 8:12 PR after the 7:00 routine grade). Cheap per-tick check — F5 (2026-07-03):
            # the count precheck uses include_content=False (no article bodies for a len());
            # full content is fetched inside _build_enriched_corpus only when the trigger
            # actually fires, once per ticker per day.
            # PREMARKET-ONLY (advisor 6/19): same guard as the enrichment shadow — keep the
            # re-poll's SEC GET + Sonnet call OFF the ORB entry window. BFLY's PR (8:12 ET)
            # is premarket, so the late-source class is still covered.
            _st = _repoll_state.get(ticker)
            _in_window = _is_premarket(now_et)
            # NB: ENRICH_SHADOW_ENABLED is the MASTER enrichment switch — despite the
            # "shadow" name it now also gates this LIVE-acting re-poll (#347). A rename
            # is a deploy-coordination change (env lives in prod .env) — deferred.
            if (_st and not _st["logged"] and _in_window and _st["quality"] == "routine"
                    and env_is_true("ENRICH_SHADOW_ENABLED", default=True)):
                try:
                    import time as _time
                    _t0 = _time.monotonic()
                    _benz_light = await get_alpaca_news(ticker, include_content=False)
                    _cur = sum(
                        1 for n in (_benz_light or [])
                        if is_primary_subject_news(n, ticker, profile.get("companyName", ""))
                    )
                    if should_repoll_shadow(catalyst_quality, _st["count"], _cur,
                                            _st["logged"], _in_window):
                        _st["logged"] = True  # exactly once
                        # Trigger fired (once/ticker/day) — pay for the content-bearing
                        # corpus build here; reuse the grade-time 400d filings / dilution
                        # fetch when available (no second EDGAR hit).
                        _rq_deal: dict = {}  # #692: the re-grade's own M&A answer
                        _rq, _ran, _ext, _dilution, _prior_agr, _recent_earn = await _build_enriched_corpus(
                            ticker, today, profile,
                            ext_filings=_st.get("ext_filings"),
                            dilution=_st.get("dilution"),
                            dilution_computed="dilution" in _st,
                            deal_sink=_rq_deal,
                        )
                        # #347 (operator-approved 2026-07-04): the re-poll acts LIVE —
                        # the BFLY mechanism. A VALID upgrade (no fail-routine sentinel,
                        # quality actually changed) rewrites the grade cache: new quality
                        # + analysis, confidence_multiplier reset to 1.0 (no stale boost,
                        # the #320 lesson), pplx_quality=None (no fresh validation ran),
                        # filters_cleared=False → the NEXT tick re-runs the filters and,
                        # if they pass, proceeds exactly as a fresh survivor (the S6
                        # machinery alerts/enters naturally). Toggle-gated with the same
                        # 'live_enriched_corpus' instant-revert; toggle off = the old
                        # shadow-only telemetry.
                        _repoll_live = await get_runtime_toggle(
                            "live_enriched_corpus", "LIVE_ENRICHED_CORPUS")
                        _valid_change = (
                            # vs the RAW cached grade — the re-poll rewrites the raw
                            # cache; the lattice re-resolves it next tick (one-grade rule)
                            _rq != llm_catalyst_quality
                            and _CLASSIFY_FAIL_SENTINEL not in (_ran or "")
                        )
                        if _repoll_live and _valid_change:
                            # CACHE-ONLY apply (7/4 review fix): the CHANGE takes
                            # effect on the NEXT tick (<=5 min), where the
                            # filters_cleared=False path re-runs _post_grade_filters
                            # against the NEW quality before anything can alert or
                            # enter. Applying to THIS tick's local would skip that
                            # re-filter (an upgraded 'mna' would dodge the M&A
                            # filter this tick) — the deferred-tick delay IS the
                            # designed safety semantic.
                            _grade_cache[ticker] = _grade_cache[ticker]._replace(
                                catalyst_quality=_rq,
                                claude_analysis=_ran,
                                confidence_multiplier=1.0,
                                pplx_quality=None,
                                filters_cleared=False,
                                # #692: the new grade's own M&A answer replaces the old one —
                                # never let the 7:00 grade's answer ride a re-grade.
                                deal_answer=_rq_deal.get("deal_answer"),
                                # #692b: and its own merit grade — a 09:35 release re-scores on
                                # THIS grade's quality_if_no_deal, never the 07:00 grade's.
                                quality_if_no_deal=_rq_deal.get("quality_if_no_deal"),
                            )
                        await log_audit_event(
                            "catalyst_repoll_regraded_live" if (_repoll_live and _valid_change)
                            else "ep_repoll_shadow",
                            f"{ticker} re-poll routine → {_rq} (+{_cur - _st['count']} src)"
                            + (" [LIVE cache updated]" if (_repoll_live and _valid_change) else ""),
                            json.dumps({
                                "ticker": ticker, "alert_date": today.isoformat(),
                                "cached_quality": _st["quality"], "repoll_quality": _rq,
                                "would_change": _rq != _st["quality"],
                                "applied_live": bool(_repoll_live and _valid_change),
                                "grade_src_count": _st["count"], "current_src_count": _cur,
                                "has_prior_agreement": _prior_agr is not None,
                                "has_dilution": _dilution is not None,
                                "dilution_form": _dilution.get("form") if _dilution else None,
                                "repoll_analysis": (_ran or "")[:300],
                                "shadow_latency_s": round(_time.monotonic() - _t0, 2),
                            }),
                        )
                except Exception as _e:
                    # #635 F6 (2026-09-30): this was `logger.debug`, and `_st["logged"] = True` is
                    # set BEFORE the risky call - so ONE failure here also disabled the late-source
                    # upgrade (the BFLY mechanism: routine pre-PR, PR at 8:12) for this ticker for
                    # the rest of the day, recorded nowhere durable. Mirrors the fresh-ticker
                    # path's logger.error + audit row below, under a DISTINCT event name:
                    # `live_enriched_grade_failed` is counted by #543's grading-health ratio as a
                    # grade-decision failure (health_checks._GRADING_FAILURE_EVENTS) and a failed
                    # re-poll is not one. Audit + log ONLY - the grade, the cache and the control
                    # flow are exactly as before.
                    logger.error(
                        f"{ticker}: re-poll upgrade check FAILED - a late primary source cannot "
                        f"upgrade today's routine grade: {_e}")
                    try:
                        await log_audit_event(
                            "ep_repoll_upgrade_error",
                            f"{ticker}: {type(_e).__name__}: {str(_e)[:200]}",
                            json.dumps({"ticker": ticker, "alert_date": today.isoformat(),
                                        "path": "cached_repoll"}),
                        )
                    except Exception:  # loud-ok: the logger.error above already carries it; log_audit_event self-catches
                        pass
        else:
            # Fetch all external data concurrently
            # #332 (2026-07-18, operator-signed): get_fmp_analyst_ratings dropped from this
            # gather — the analyst-upgrades bonus it fed was removed from _score_ep (dead
            # feed since 2026-03-14; see docs/analysis/332_analyst_bonus_backtest_2026-07-18.md
            # + docs/setups/magna53_ep.md's change log). No other consumer read `ratings`.
            profile, fmp_news, perplexity_answer, sec_filings, alpaca_news = await asyncio.gather(
                get_fmp_profile(ticker),
                get_fmp_news(ticker),
                search_news_perplexity(f"What caused {ticker} stock to gap up? Latest catalyst and news.", recency="week"),
                # 8-K (US) + 6-K (foreign issuers — SE/BABA earnings & deals, #208).
                # 6-K text is pulled from the EX-99 exhibit, not the cover boilerplate.
                get_sec_recent_filings(ticker, forms=("8-K", "6-K")),
                # Benzinga press wires via Alpaca (#210 Wave A) — the press-release-only
                # catalyst class (GRRR 6/2 $2B Supermicro deal) that both SEC (6-K lags
                # the same-day PR for foreign issuers) and Perplexity (confabulated "no
                # large contract") missed. Free, error-wrapped → [], never slows the scan.
                get_alpaca_news(ticker),
            )
            await _note_if_news_provider_failed(perplexity_answer, ticker, "legacy corpus")
            await asyncio.sleep(0.5)  # Single FMP cooldown after concurrent burst

            # Combine news sources — Perplexity synthesized answer + yfinance headlines
            all_news = fmp_news + ([{"title": "Perplexity synthesis", "text": perplexity_answer}]
                                    if perplexity_answer else [])
            news_summary = perplexity_answer[:500] if perplexity_answer else "\n".join(
                [n.get("title", "") for n in fmp_news[:3]]
            )

            # Grounded catalyst summary (#187/#190): authoritative SEC 8-K/6-K body (the catalyst
            # the LLMs were blind to — e.g. RUM 6/4 $270M GPU-cloud deal) + Benzinga press wires
            # (#210 Wave A — GRRR 6/2 class) + the web synthesis, UNTRUNCATED — the grade reasons
            # on this, not raw 200-char headlines. Every fetch is error-wrapped, so this can never
            # slow or break the scan.
            sec_filing = next((f for f in sec_filings if f.get("text")), None)
            # #210 Wave A: primary-subject-filtered Benzinga items (drops the #88/#90 multi-tag
            # bleed + roundups), capped so they don't crowd the SEC body in the 6000-char grade
            # window. Grounded-corpus only — deliberately NOT fed to the M&A keyword scan this
            # wave (avoids regressing is_likely_ma); the grade's own mna verdict still sees it.
            benzinga_items = [
                n for n in (alpaca_news or [])
                if is_primary_subject_news(n, ticker, profile.get("companyName", ""))
            ][:3]
            if sec_filing:
                news_summary = (f"[SEC {_sec_filing_label(sec_filing)}] " + news_summary)[:600]
            grounded_text = build_grounded_text(sec_filing, benzinga_items, perplexity_answer)

            # Perplexity validation runs regardless of corpus branch (S6: both always
            # awaited; the agreement/hedge machinery below applies to whichever grade
            # wins). Grading stays capped at ONE full evaluation per ticker per day.
            pplx_task = asyncio.create_task(_validate_catalyst_perplexity(ticker, news_summary))

            # ── #347 LIVE ENRICHED CORPUS (operator-approved flip 2026-07-04; evidence +
            # CHANGE_PROCESS entry: docs/setups/magna53_ep.md).
            # VALIDATED SHAPE ONLY: premarket grades use the enriched pipeline (the shadow
            # never graded in-window); a 9:30+ first-seen name keeps the legacy corpus.
            # Instant revert: runtime toggle 'live_enriched_corpus' (#400 pattern — a
            # mi_safeguard_state row overrides, <=60s, no redeploy; LIVE_ENRICHED_CORPUS env
            # fallback). APOG guard: _classify fail-defaults to routine — LIVE treats that
            # sentinel as a FAILURE and falls back to the LEGACY grade (audited, never a
            # silent fail-to-routine).
            _use_enriched = (
                _is_premarket(now_et)
                and await get_runtime_toggle("live_enriched_corpus", "LIVE_ENRICHED_CORPUS")
            )
            _enr_sink: dict = {}
            catalyst_quality = None
            if _use_enriched:
                try:
                    # #692: one sink PER grade attempt — a failed enriched grade's answer can
                    # never leak into the legacy fallback below.
                    _enr_deal: dict = {}
                    _eq, _ea, _enr_ext, _enr_dil, _enr_prior, _enr_earn = await _build_enriched_corpus(
                        ticker, today, profile,
                        sec_filing_fallback=sec_filing,
                        perplexity_answer=perplexity_answer,
                        news_for_classify=all_news,
                        state_sink=_enr_sink,
                        deal_sink=_enr_deal,
                    )
                    if _CLASSIFY_FAIL_SENTINEL in (_ea or ""):
                        raise RuntimeError("enriched classify returned the fail-routine sentinel")
                    catalyst_quality, claude_analysis = _eq, _ea
                    deal_answer = _enr_deal.get("deal_answer")
                    quality_if_no_deal = _enr_deal.get("quality_if_no_deal")   # #692b
                except Exception as _ee:  # loud-ok: audited + legacy fallback below — never a silent degrade
                    logger.error(
                        f"{ticker}: live enriched grade failed — legacy-corpus fallback: {_ee}")
                    try:
                        await log_audit_event(
                            "live_enriched_grade_failed",
                            f"{ticker}: {type(_ee).__name__}: {str(_ee)[:200]}",
                            json.dumps({"ticker": ticker, "alert_date": today.isoformat()}),
                        )
                    except Exception:  # loud-ok: the logger.error above already carries it
                        pass
            if catalyst_quality is None:
                _leg_deal: dict = {}
                claude_task = asyncio.create_task(
                    _classify_catalyst_claude(ticker, all_news, profile, grounded_text=grounded_text,
                                              deal_sink=_leg_deal))
                catalyst_quality, claude_analysis = await claude_task
                deal_answer = _leg_deal.get("deal_answer")
                quality_if_no_deal = _leg_deal.get("quality_if_no_deal")   # #692b

            # #210 Wave B — record source-class provenance of the grounded corpus that
            # produced this grade (telemetry-only; once per ticker/day on the uncached
            # path, matching the catalyst cache). Feeds the #211 unknown-rate-by-source
            # KPI: graded strong/game_changer with has_direct_source=False = a sourcing
            # gap. Error-wrapped — provenance logging can never break the scan.
            try:
                _prov = corpus_provenance(sec_filing, benzinga_items, perplexity_answer,
                                          grounded_text, fmp_news)
                _has_direct_source = _prov.get("has_direct_source")  # Wave C shadow (#233)
                await log_audit_event(
                    "ep_catalyst_provenance",
                    f"{ticker} {catalyst_quality} direct={_prov['has_direct_source']}",
                    json.dumps({
                        "ticker": ticker,
                        "alert_date": today.isoformat(),
                        "catalyst_quality": catalyst_quality,
                        **_prov,
                    }),
                )
            except Exception as _e:
                logger.debug(f"{ticker}: provenance log skipped — {_e}")

            # #210 build (2026-10-10) - keep the corpus THIS grade read, for EVERY graded
            # candidate (mi_ep_grade_corpus; contract in db.write_grade_corpus). TELEMETRY ONLY
            # (THE LINE): no grade/admission/entry/sizing path reads the table and nothing below
            # depends on this call. Every input is already in scope from the gather above - NO new
            # fetch, so a grade-corpus row has no Polygon side. Its own try/except beside the audit
            # INSERT (write_grade_corpus is fail-open too): it can never break or slow-fail the
            # scan. `catalyst_quality` here is the RAW grade; `captured_at` is stamped HERE, after
            # the grade returned (the provenance row's time), not when the corpus was fetched - a
            # known caveat, carried in tv_news_shadow's docstring ("READ THE none SHARE AS AN
            # UPPER BOUND").
            try:
                await write_grade_corpus(
                    ticker, today, datetime.now(_ET), profile.get("companyName"),
                    alpaca_news, fmp_news, perplexity_answer,
                    _sec_filing_label(sec_filing) if sec_filing else None,
                    catalyst_quality,
                )
            except Exception as _e:
                logger.warning(f"{ticker}: grade-corpus write skipped - {_e}")

            # #344 enrichment SHADOW (once/ticker/day, uncached path) — web-INCLUSIVE
            # net-correctness telemetry: re-grade with prior material-agreement context
            # added, log current vs enriched. NEVER changes the live grade. Arms the
            # re-poll shadow state (grade-time direct-source count + quality). Fully
            # error-wrapped + flag-killable — can't break or slow-fail the scan.
            # Re-poll trigger signal = primary-subject Benzinga count (the dominant
            # late-source class is a PR arriving after a routine grade; cheap = 1 call/tick
            # to re-check). Same-day SEC-only late catalysts are a known v1 gap to measure.
            _grade_src_count = sum(
                1 for n in (alpaca_news or [])
                if is_primary_subject_news(n, ticker, profile.get("companyName", ""))
            )
            _repoll_state[ticker] = {
                "count": _grade_src_count, "quality": catalyst_quality, "logged": False,
                # reuse the live-enriched fetches when they ran (no second EDGAR hit)
                "ext_filings": _enr_sink.get("ext_filings"),
                **({"dilution": _enr_sink["dilution"]} if "dilution" in _enr_sink else {}),
            }
            # PREMARKET-ONLY guard (advisor 6/19): the shadow does extra SEC GETs + a Sonnet
            # call SYNCHRONOUSLY on run_ep_scan — the order-submission path. Confining it to
            # premarket (< 9:30 ET) keeps it OFF the 9:30–10:00 ORB entry window (no added
            # latency where orders submit; no EDGAR-budget contention with the live grade
            # fetch during entries). The motivating case (BFLY's PR, 8:12 ET) is premarket, so
            # coverage is preserved; only open-driven gappers are skipped.
            # #347: with the LIVE path already grading enriched, this shadow would compare
            # enriched-vs-enriched (pure noise + double LLM cost) — it runs only in
            # REVERSION mode (toggle off), where it resumes validating exactly as before.
            if (not _use_enriched
                    and _is_premarket(now_et)
                    and env_is_true("ENRICH_SHADOW_ENABLED", default=True)):
                try:
                    import time as _time
                    _t0 = _time.monotonic()
                    _enr_q, _enr_an, _ext, _dilution, _prior_agr, _recent_earn = await _build_enriched_corpus(
                        ticker, today, profile,
                        sec_filing_fallback=sec_filing,
                        perplexity_answer=perplexity_answer,
                        news_for_classify=all_news,
                        state_sink=_repoll_state[ticker],
                    )
                    await log_audit_event(
                        "ep_grade_enrich_shadow",
                        f"{ticker} {catalyst_quality} → {_enr_q}",
                        json.dumps({
                            "ticker": ticker, "alert_date": today.isoformat(),
                            "current_quality": catalyst_quality, "enriched_quality": _enr_q,
                            "changed": _enr_q != catalyst_quality,
                            "has_prior_agreement": _prior_agr is not None,
                            "prior_agreement_filed": _prior_agr.get("filed") if _prior_agr else None,
                            "has_dilution": _dilution is not None,
                            "dilution_form": _dilution.get("form") if _dilution else None,
                            "dilution_filed": _dilution.get("filed") if _dilution else None,
                            "enriched_analysis": (_enr_an or "")[:300],
                            "shadow_latency_s": round(_time.monotonic() - _t0, 2),
                        }),
                    )
                except Exception as _e:
                    logger.debug(f"{ticker}: enrich shadow skipped — {_e}")

            pplx_quality = await pplx_task

            # #233 (operator-signed 2026-08-27) — THE AGREEMENT BOOST IS RETIRED. It set
            # confidence_multiplier=1.2 whenever Perplexity's grade matched the grader's,
            # which multiplied straight into the EP score: a 20% increase for two models
            # concurring. Measured over 419 alerts
            # (docs/analysis/pplx_agreement_boost_233_2026-08-27.md): boosted names ran a
            # SMALLER 5-day max move (9.17% vs 11.20%), and once score band is held constant
            # the effect is a null — worse in two bands, level in one, better in one. What it
            # was actually doing is visible in the gap column: boosted names gap 15.5% vs
            # 18.8%, i.e. the boost lifted smaller movers over the bar.
            # The comparison itself is NOT discarded — the DISAGREEMENT now goes to the judge
            # as a labelled re-read prompt (rubric rule 7), which is the half of it that has
            # evidence. The column stays (history + the never-1.2-again test) and is pinned
            # at 1.0.
            confidence_multiplier = 1.0
            _pplx_disagreed = bool(pplx_quality and pplx_quality != catalyst_quality)
            if _pplx_disagreed:
                logger.info(f"{ticker}: Claude={catalyst_quality}, Perplexity={pplx_quality} → "
                            f"disagreement, passed to the judge as a second opinion")

            # Hedge-phrase downgrade: when Perplexity self-acknowledges null search
            # results, both classifiers are grading a hollow news_summary. RDDT 5/1
            # case: Q1 earnings beat 4/30 AH was the real catalyst, but Perplexity
            # returned hedged synthesis → Claude classified an Evercore initiation
            # blurb as "strong". Downgrade by one notch and cancel agreement boost.
            pplx_low = (perplexity_answer or "").lower()
            hedged = any(p in pplx_low for p in _PPLX_HEDGE_PHRASES)
            if hedged and catalyst_quality in ("game_changer", "strong"):
                _DOWNGRADE = {"game_changer": "strong", "strong": "routine"}
                downgraded = _DOWNGRADE[catalyst_quality]
                logger.info(
                    f"{ticker}: Perplexity hedge detected — downgrading "
                    f"{catalyst_quality} → {downgraded}"
                )
                await log_audit_event(
                    "catalyst_pplx_hedge_downgrade",
                    f"{ticker} {catalyst_quality} → {downgraded}",
                    json.dumps({
                        "ticker": ticker,
                        "alert_date": today.isoformat(),
                        "from_quality": catalyst_quality,
                        "to_quality": downgraded,
                        "pplx_excerpt": (perplexity_answer or "")[:200],
                    }),
                )
                catalyst_quality = downgraded
                # #233: the agreement boost is retired, so there is nothing left to cancel —
                # but the downgrade CHANGES catalyst_quality, so the disagreement flag has to
                # be recomputed against the new label or the telemetry records a stale answer.
                _pplx_disagreed = bool(pplx_quality and pplx_quality != catalyst_quality)

            # ── ONE GRADE EVERYWHERE (2026-08-22 consistency fix, operator-directed) ──
            # The raw LLM grade is SETTLED here (Claude + Perplexity + hedge-downgrade).
            # Resolve the acting grade before anything decides on it: the admission
            # filters below and every later consumer read catalyst_quality (the ONE
            # acting grade); llm_catalyst_quality carries the raw grade for the cache
            # and the both-sides record. Pre-fix, the filters read the raw grade while
            # the score read the lattice verdict — the fork the operator forbade.
            llm_catalyst_quality = catalyst_quality
            catalyst_quality, _lattice_verdict, _live_side = _resolve_acting_catalyst_quality(
                ticker, llm_catalyst_quality, claude_analysis, grounded_text,
                news_summary, _board_sectors, _lattice_live)
            # #605: grade fields ride the candidate dict (see the cached-path note).
            c["llm_catalyst_quality"] = llm_catalyst_quality
            c["acting_catalyst_quality"] = catalyst_quality

            # Post-grade filters — S6/#405 (2026-07-03): M&A / routine-catalyst /
            # pm-shares-floor, extracted to _post_grade_filters so the IDENTICAL
            # check can re-run on a later tick against a cached-but-not-yet-
            # cleared grade with no LLM call. Order + reason strings unchanged;
            # they read the ACTING (lattice-resolved) grade since 2026-08-22 —
            # toggle OFF passes the raw settled grade, byte-identical pre-flip.
            _mna_release: dict = {}
            skip_reason = await _post_grade_filters(
                ticker, catalyst_quality, claude_analysis, news_summary,
                c["gap_pct"], c["today_volume"], c.get("pm_rvol"), today,
                lattice_acting=(_live_side == "lattice"),
                ma_budget_pool=_ma_pool,
                deal_answer=deal_answer,
                release_sink=_mna_release,
                quality_if_no_deal=quality_if_no_deal,
            )
            # #692b: a name first graded after 09:35 whose open window read free on this very
            # tick — re-score it with the merit grade, cache THAT grade, and run filters 2-3 on it.
            _rel = None if skip_reason else await _apply_release_merit_grade(
                ticker, c, llm_catalyst_quality, quality_if_no_deal, _mna_release,
                claude_analysis, grounded_text, news_summary, _board_sectors, _lattice_live, today)
            if _rel is not None:
                llm_catalyst_quality, catalyst_quality, _lattice_verdict, _live_side = _rel
                skip_reason = _grade_floor_filters(
                    ticker, catalyst_quality, c["gap_pct"], c["today_volume"],
                    c.get("pm_rvol"), lattice_acting=(_live_side == "lattice"))

            # Store in cache AT GRADE COMPLETION regardless of filter outcome
            # (S6/#405) — filters_cleared True/False per today's check. This is
            # what makes the ticker reusable (no re-grade) on every later tick
            # this trading day, whether it cleared or not. ⚠ The cache stores the
            # RAW grade (llm_catalyst_quality), never the acting one — the lattice
            # re-resolves it every tick; caching the verdict would double-apply it.
            _grade_cache[ticker] = CachedGrade(
                llm_catalyst_quality, confidence_multiplier, news_summary, claude_analysis,
                pplx_quality, skip_reason is None,
                grounded_text=grounded_text,
                has_direct_source=_has_direct_source,  # #405 Part-1: cache the display flag
                deal_answer=deal_answer,  # #692: later ticks re-decide on this same answer
                quality_if_no_deal=quality_if_no_deal,  # #692b: the merit grade rides the cache
                mna_released_on_price=_rel is not None,
            )

            if skip_reason:
                _log_filtered(c, skip_reason, stage="post_grade_filter")
                # Filter-killed GRADED candidates get a tier record too (the
                # ARM-class evidence hole — see _tier_kill_row).
                _kill_row = _tier_kill_row(
                    ticker, llm_catalyst_quality, _lattice_verdict, _live_side,
                    claude_analysis, grounded_text, news_summary, c, rel_volume,
                    deal_answer=deal_answer)
                if _kill_row:
                    _tier_shadow_inputs.append(_kill_row)
                return

        # Earnings-day pre-score catalyst boost (DDOG/AAON 5/07 incident class).
        # Existing earnings-day override (below) only fires for MODERATE→HIGH
        # promotion (score ≥ 50). DDOG/AAON scored 30 because catalyst='routine'
        # mathematically caps score below 50 regardless of gap/volume. The
        # classifier (Claude + Perplexity) returned 'routine' because the news
        # scrape was hedged/hollow. is_earnings_day is structurally independent
        # evidence — when yfinance confirms today is the earnings date, the
        # catalyst IS the earnings event regardless of LLM grade. Upgrade
        # routine→strong (or no-op if already strong/game_changer) so the
        # score can clear the 50 threshold.
        # Fail-soft direction (advisor alignment 2026-05-08): on yfinance
        # error, treat as earnings day → catalyst boost FIRES. Defensive:
        # rather over-boost on data outage than miss a real earnings EP.
        try:
            earnings_today_match, earnings_src = await is_earnings_day(ticker, today)
        except Exception as _earn_err:
            logger.warning("catalyst boost: is_earnings_day failed for %s - treating as earnings day (boost fires, fail-soft): %s", ticker, _earn_err)
            earnings_today_match, earnings_src = True, "unavailable"

        # Revenue-stage check (2026-05-20): pre-revenue companies (clinical-
        # stage biotech, SPACs, blank-check) shouldn't be earnings-boosted.
        # Their "earnings" event is really management commentary on pipeline
        # / trials, not a Q-rev catalyst. Triggering the boost makes the
        # rubric gate engage and produces misleading "Q-rev YoY un-extractable"
        # downgrades. Fail-soft to revenue-stage on data outage.
        # IMVT 2026-05-20 was the trigger case.
        # TWO VARIABLES, ON PURPOSE — they answer different questions and must not be merged:
        #   `revenue_stage`           = what the BOOST GATE below needs (a bool; True = "do not
        #                               block"), and it has a fail-soft default.
        #   `revenue_stage_for_judge` = what we actually MEASURED (tri-state; None = we did not
        #                               look, or we looked and the lookup failed).
        # Carried as its own value rather than as a companion `_known` flag (2026-09-02): the
        # flag had to stay correctly paired with `revenue_stage` across ~950 lines to the judge
        # payload, and any future reassignment in between would silently re-assert an unmeasured
        # fact — the exact bug class this whole thread exists to remove.
        if earnings_today_match:
            try:
                revenue_stage = await is_revenue_stage(ticker)
                revenue_stage_for_judge = revenue_stage  # measured today, on the day it matters
            except Exception:
                # ⚠ THE FAIL-SOFT SEAM (fixed 2026-09-02). `True` on a data outage is a GUESS
                # that keeps the boost gate open; it is not a finding. Until today it also went
                # to the judge as a confident "yes", which is the identical
                # assert-what-we-did-not-check defect as the non-earnings branch below — one
                # branch over, and it survived yesterday's fix. The judge now gets None.
                logger.warning("catalyst boost: is_revenue_stage failed for %s - assuming revenue-stage for the gate, judge gets None (fail-soft)", ticker, exc_info=True)
                revenue_stage = True
                revenue_stage_for_judge = None
        else:
            revenue_stage = True  # not used when not earnings day
            # ⚠ TRACKED SEPARATELY (2026-09-01). `True` here is a LOCAL CONVENIENCE for the
            # boost gate below — it means "do not block", NOT "we checked and this company has
            # revenue". We never looked: is_revenue_stage only runs on earnings day. Passing
            # that True to the judge would assert an unmeasured fact, which is precisely the
            # bug class being fixed (see the judge payload below), so the judge gets None and
            # renders "not checked".
            revenue_stage_for_judge = None

        # Boost gate: same yfinance-or-text fallback as the extraction gate
        # (#131). If yfinance earnings_dates miss and Claude prose clearly
        # describes earnings, treat as earnings day so a real earnings EP
        # isn't silently de-classified as routine.
        _boost_earnings_signal = (
            earnings_today_match
            or _claude_text_signals_earnings(claude_analysis)
        )
        if _boost_earnings_signal and revenue_stage and catalyst_quality in ("routine", None):
            original_quality = catalyst_quality
            # The boost corrects the RAW grade (structural earnings-day evidence) —
            # both sides move, then the acting grade re-resolves below (one-grade rule).
            llm_catalyst_quality = "strong"
            catalyst_quality = "strong"
            # Per-trading-day-per-ticker dedup. Without this, 3 container
            # restarts today wiped _grade_cache 3x; each restart's first
            # scan tick re-fired the boost for JOYY/MOD/ESLT = 57 events
            # for what should be 3. Same shape as #89 M&A filter dedup.
            if await _should_log_catalyst_earnings_event_today(
                "catalyst_earnings_boost", ticker
            ):
                await log_audit_event(
                    "catalyst_earnings_boost",
                    f"{ticker}: {original_quality} → strong (earnings_day, source={earnings_src})",
                    json.dumps({
                        "ticker": ticker,
                        "alert_date": today.isoformat(),
                        "from_quality": original_quality,
                        "to_quality": "strong",
                        "earnings_source": earnings_src,
                        "gap_pct": c["gap_pct"],
                    }),
                )
            # Also update cache so subsequent scan ticks see the boosted grade.
            # filters_cleared stays True — only reachable post-filter (S6/#405).
            # The cache stores the RAW grade (one-grade rule: the lattice re-resolves
            # it every tick, so caching the verdict would double-apply it).
            _grade_cache[ticker] = _grade_cache[ticker]._replace(
                catalyst_quality=llm_catalyst_quality,
            )
            # Raw grade changed → re-resolve the acting grade so every consumer
            # between here and the score reads the same one (no forks).
            catalyst_quality, _lattice_verdict, _live_side = _resolve_acting_catalyst_quality(
                ticker, llm_catalyst_quality, claude_analysis, grounded_text,
                news_summary, _board_sectors, _lattice_live)
        elif earnings_today_match and not revenue_stage and catalyst_quality in ("routine", None):
            # Pre-revenue company on earnings day — log the skip so operator
            # can see WHY the boost didn't fire. Catalyst grade stays at
            # Claude's original verdict (likely routine, no HIGH alert).
            await log_audit_event(
                "catalyst_earnings_boost_skipped",
                f"{ticker}: pre-revenue company on earnings day, boost skipped "
                f"(catalyst stays {catalyst_quality}, source={earnings_src})",
                json.dumps({
                    "ticker": ticker,
                    "alert_date": today.isoformat(),
                    "catalyst_quality": catalyst_quality,
                    "earnings_source": earnings_src,
                    "reason": "pre_revenue_company",
                    "gap_pct": c["gap_pct"],
                }),
            )

        # ── Revenue-growth gate (2026-05-19, AGYS hotfix) ──────────────
        # The LLM catalyst classifier returns 'strong' based on overall
        # earnings narrative (beat %, qualitative factors like "record Q4",
        # "SaaS growth", "AI innovation"). AGYS 2026-05-19 fired HIGH on
        # 24% earnings beat + record-revenue prose despite ~1% revenue
        # growth. The Pradeep catalyst hierarchy + weekend Phase-5 rubric
        # work established: revenue growth IS the substance of earnings
        # catalysts; narrative-only "strong" without revenue substance is
        # a non-EP wearing EP clothing.
        #
        # Gate logic: for earnings catalysts (LLM 'strong' or 'game_changer'
        # on is_earnings_day=True), look up mi_fundamental_flags.sales_yoy_latest.
        # If < 5% (or missing — fail-closed; can't verify substance), downgrade
        # to 'routine'. The 50-score threshold will then filter naturally.
        #
        # 5% threshold is conservative ("company actually growing"). Refine
        # via Phase 5 calibration with operator labels. Env flag for fast
        # rollback if a real EP gets blocked.
        from agents.market_intelligence.constants import (
            EARNINGS_REVENUE_GATE_ENABLED, EARNINGS_REVENUE_GATE_MIN_YOY,
        )
        # Belt-and-suspenders: also skip the revenue gate entirely for
        # pre-revenue companies (clinical-stage biotechs, SPACs). Even if
        # Claude graded the catalyst strong on its own merit (e.g. FDA
        # news, trial readout, M&A), the Q-rev YoY check is structurally
        # inapplicable. Without this, the rubric would always downgrade
        # pre-revenue strong-catalyst names with the misleading "Q-rev YoY
        # un-extractable" reason. 2026-05-20 IMVT trigger case.
        # Extract on earnings-day OR when Claude's analysis textually signals
        # earnings (CRSR 2026-05-27 case: yfinance earnings_dates missed the
        # date, but Claude prose had revenue + Q-period markers). The earlier
        # `is_earnings_day` gate is yfinance-only; ingest lag there silently
        # skipped extraction → no rubric on real earnings EPs.
        _claude_signals_earn = _claude_text_signals_earnings(claude_analysis)
        if (EARNINGS_REVENUE_GATE_ENABLED
                and (earnings_today_match or _claude_signals_earn)
                and revenue_stage
                and catalyst_quality in ("strong", "game_changer")):
            # Multi-source FRESH extraction (2026-05-19, AGYS hotfix).
            # yfinance quarterly_financials lags announcements by 24-72h →
            # stale data on catalyst-day. Read structured numbers FROM the
            # actual press-release news corpus (Polygon + FMP + Perplexity +
            # internal Claude analysis) via Sonnet extraction → cache to
            # mi_ep_catalyst_metrics for subsequent scan ticks + /why.
            from agents.market_intelligence.catalyst_metrics_extractor import (
                extract_earnings_metrics, lookup_cached_metrics,
                persist_catalyst_metrics, get_q_revenue_yoy_pct,
                persist_yoy_recovery,
            )

            _cached = await lookup_cached_metrics(ticker, today)
            if _cached:
                _extracted = _cached
                logger.info(f"{ticker}: catalyst metrics cached (extraction_quality={_extracted.get('extraction_quality')})")
            else:
                try:
                    _extracted = await extract_earnings_metrics(
                        ticker, today,
                        claude_analysis=claude_analysis,
                        perplexity_text=news_summary,
                        fmp_news=fmp_news if 'fmp_news' in dir() else None,
                    )
                    await persist_catalyst_metrics(ticker, today, _extracted)
                    logger.info(
                        f"{ticker}: catalyst metrics extracted "
                        f"(quality={_extracted.get('extraction_quality')}, "
                        f"q_rev_yoy={get_q_revenue_yoy_pct(_extracted)})"
                    )
                except Exception as e:
                    # Silent extraction failures leave the rubric gate unused
                    # (falls through to Q-rev safety net). Surface as audit
                    # event + Telegram so operator knows the gate wasn't
                    # exercised. (Item #15, 2026-05-19.)
                    logger.warning(f"{ticker}: catalyst metrics extraction failed: {e}")
                    _extracted = {"extraction_quality": "low", "extraction_error": str(e)[:200]}
                    # NOTE: do NOT do `from agents.market_intelligence.db import log_audit_event`
                    # here — log_audit_event is imported at module level (line 53) and a local
                    # import INSIDE this 1000+ line function would make `log_audit_event` a local
                    # variable, causing UnboundLocalError at ALL prior references in run_ep_scan.
                    # This is the 2026-05-20 bug class. Use the module-level import directly.
                    _row_lost = True   # no row = the 10:10 digest cannot list it, so the ping goes
                    try:
                        _row_lost = await log_audit_event(
                            "extraction_error",
                            f"{ticker}: catalyst extraction failed — {str(e)[:200]} "
                            f"(rubric gate skipped; Q-rev safety-net engaged)",
                        ) is False
                    except Exception as _audit_err:
                        logger.warning("extraction_error audit row NOT written for %s: %s", ticker, _audit_err)
                    # Only Telegram on HIGH-tier catalysts — extraction failures
                    # on MODERATE are noise (rubric doesn't gate MODERATE anyway).
                    # Alert noise row 5: and only for a stock he called a real EP — the
                    # 10:10 ET digest lists every other failed extraction.
                    if (lane is None and catalyst_quality in ("strong", "game_changer")
                            and (_is_operator_real_ep(ticker) or _past_downgrade_digest() or _row_lost)
                            and not await _real_ep_extraction_paged_today(ticker)):
                        try:
                            from agents.market_intelligence.briefing import send_telegram_message
                            _paged = await send_telegram_message(
                                f"⚠️ *{ticker}*: catalyst extraction failed — "
                                f"rubric gate not exercised, Q-rev safety-net engaged. "
                                f"_See `/why {ticker}` for context; `mi_audit_log` for full error._"
                            )
                            if _paged:
                                await log_audit_event(_REAL_EP_PAGED_EVENT, ticker)
                        except Exception as _tg_err:
                            logger.warning("catalyst-extraction-failed Telegram NOT sent for %s: %s", ticker, _tg_err)

            _q_rev_yoy = get_q_revenue_yoy_pct(_extracted)
            _quality = _extracted.get("extraction_quality", "low")
            _reasoning = _extracted.get("reasoning_brief", "")

            # 6-axis rubric gate (Phase 5 ship 2026-05-19). Runs on fresh
            # multi-source extraction; composite_scaled < threshold →
            # downgrade. Falls through to Q-rev safety net if rubric
            # can't score.
            _downgrade_reason = None
            _rubric_result = None
            # Set when extraction FAILED and we deliberately did not downgrade
            # (operator 2026-08-07) — carried so the audit row can say so.
            _extraction_failed_no_downgrade = None
            from agents.market_intelligence.constants import (
                CATALYST_RUBRIC_GATE_ENABLED, CATALYST_RUBRIC_MIN_COMPOSITE,
            )
            if CATALYST_RUBRIC_GATE_ENABLED:
                try:
                    from agents.market_intelligence.catalyst_rubric_runtime import (
                        score_ep_with_rubric,
                    )
                    _rubric_result = score_ep_with_rubric(ticker, _extracted, today)
                    if _rubric_result:
                        _composite = _rubric_result.get("composite_scaled")
                        _label = _rubric_result.get("label")
                        _caps = _rubric_result.get("caps_applied", [])
                        logger.info(
                            f"{ticker}: rubric composite={_composite}/39 "
                            f"label={_label} caps={_caps}"
                        )
                        if _composite is not None and _composite < CATALYST_RUBRIC_MIN_COMPOSITE:
                            _downgrade_reason = (
                                f"rubric_composite_{_composite:.1f}_below_"
                                f"{CATALYST_RUBRIC_MIN_COMPOSITE:.0f}_"
                                f"label_{_label}"
                            )
                        elif _composite is not None:
                            # (the `elif` matters: this branch is reached when the composite
                            # is None too — that is the rubric FAILING to score, not passing,
                            # and it must not be logged as a pass.)
                            # #448 (2026-09-05, operator-directed): the PASS side. The
                            # downgrade path below records `axes_scored` for every name the
                            # gate KILLS and nothing recorded them for a name it PASSES, so
                            # every axis-vs-outcome read was trapped inside composite < 22 —
                            # the bottom of the range. This is the missing half.
                            # ⚠ TELEMETRY ONLY: nothing reads this row. It is written after
                            # the verdict is already decided and changes no grade, score,
                            # threshold or trade state. Same per-ticker-per-day dedup as the
                            # downgrade event, and it fails open — a logging error here must
                            # never cost us an alert.
                            try:
                                from agents.market_intelligence.audit_events import (
                                    CATALYST_RUBRIC_PASSED,
                                )
                                if await _should_log_catalyst_earnings_event_today(
                                    CATALYST_RUBRIC_PASSED, ticker
                                ):
                                    await log_audit_event(
                                        CATALYST_RUBRIC_PASSED,
                                        f"{ticker}: rubric PASSED composite={_composite:.1f} "
                                        f"(>= {CATALYST_RUBRIC_MIN_COMPOSITE:.0f}) label={_label}",
                                        json.dumps({
                                            "ticker": ticker,
                                            "alert_date": today.isoformat(),
                                            "verdict": "passed",
                                            "rubric": {
                                                "label": _label,
                                                "composite_scaled": _composite,
                                                "caps_applied": _caps,
                                                "axes_scored": _rubric_axis_scores(_rubric_result),
                                            },
                                            "gap_pct": c.get("gap_pct"),
                                        }),
                                    )
                            except Exception as _e:
                                logger.warning(f"{ticker}: rubric-pass telemetry failed: {_e}")
                except Exception as e:
                    logger.warning(f"{ticker}: rubric scoring failed: {e}")
                    _rubric_result = None

            # Safety-net Q-rev threshold gate (fires when rubric couldn't
            # score, e.g. extraction lacks q_revenue_yoy_pct entirely).
            #
            # 2026-05-20 #51: disambiguate WHY q_rev_yoy is missing so the
            # operator-facing message names the actual cause. Three causes:
            #
            #   (a) extraction_error — the API call itself raised (Sonnet
            #       error, timeout). The rubric never got a chance.
            #   (b) sparse news corpus — extraction ran but the news scrape
            #       was thin (no press release indexed yet, e.g. pre-market
            #       on earnings day before announcement). Quality stays low.
            #   (c) non-earnings catalyst — extraction ran, news corpus had
            #       content, but no Q-rev numbers because the catalyst is
            #       FDA / M&A / partnership / pipeline rather than earnings.
            #       Quality medium+ usually (other fields populated).
            #
            # Previous reason 'q_rev_yoy_unextractable_quality_X' conflated
            # all three, leading to operator confusion (IMVT/ROIV reports).
            if _downgrade_reason is None and _rubric_result is None:
                if _q_rev_yoy is None:
                    extraction_error = _extracted.get("extraction_error")
                    _qr_block_check = _extracted.get("q_revenue_usd") or {}
                    has_q_rev_value = isinstance(_qr_block_check.get("value"), (int, float))
                    if extraction_error:
                        # ⚖ OPERATOR 2026-08-07, mid-incident: *"we shouldn't downgrade
                        # stocks due to call failure."* A failed CALL is not evidence of a
                        # weak quarter — it is the ABSENCE of evidence, and case (a) above
                        # says so in its own words ("the rubric never got a chance").
                        # Downgrading here conflated "we don't know" with "it's weak".
                        #
                        # BLAST RADIUS, measured on the morning this was found: 14 of 14
                        # earnings names knocked to `routine` on 08-07, which is what caps
                        # the score under 50 — including a whole software cohort gapping
                        # together (DOCS +178%, PUBM +36%, TEAM +33%, plus NET/TWLO/FROG)
                        # against weeks of rising software RS. Zero HIGH alerts that
                        # morning, and none of it was a judgement about the setups.
                        #
                        # Same shape as the SNOW 2026-05-28 carve-out below, which is
                        # operator-signed for exactly this class ("lost-alpha, not
                        # cosmetic") — a missing YoY there, a dead API call here. Leave the
                        # catalyst as graded and let the downstream judge rule on it; the
                        # audit row still records that extraction failed, so this is
                        # visible rather than silent.
                        _downgrade_reason = None
                        _extraction_failed_no_downgrade = extraction_error
                    elif _quality == "low" and not has_q_rev_value:
                        _downgrade_reason = "news_corpus_sparse_no_q_rev"
                    elif has_q_rev_value:
                        # Got a revenue value but no YoY — KLAR-class (IPO,
                        # no prior-year comparable). Rubric returns None
                        # because Axis 1 needs YoY.
                        _downgrade_reason = "q_rev_yoy_missing_no_prior_year_comparable"
                    else:
                        # Extraction succeeded with non-revenue content —
                        # likely non-earnings catalyst (FDA/M&A/partnership)
                        # that yfinance happens to flag as earnings_day.
                        _downgrade_reason = "non_earnings_catalyst_no_q_rev_in_news"
                elif _q_rev_yoy < EARNINGS_REVENUE_GATE_MIN_YOY:
                    _downgrade_reason = (
                        f"q_rev_yoy_{_q_rev_yoy:.1f}pct_below_"
                        f"{EARNINGS_REVENUE_GATE_MIN_YOY:.0f}pct"
                    )

            # ── SCORING ORDER (operator-approved 2026-09-04): this block now runs BEFORE the
            # 2026-05-28 beat+guidance carve-out below, not after. Pre-fix, the carve-out ran
            # first and — when its heuristic fired — set `_downgrade_reason = None`, which made
            # this block's own condition (below) false, so the real prior-year number was never
            # even looked up. Evidence: a $0 replay of 15 carve-out-eligible names
            # (docs/setups/catalyst_rubric.md, Known limitations #5) found 9 keep their grade on
            # a real number, 4 (HGTY, PRGO, RPD, HRB) get downgraded on a real number and all four
            # fell the following week with no live entry attached, 2 (EROC, DG) have no prior-year
            # row so fall through to the carve-out unchanged. No code changes to the carve-out
            # block's own condition — reordering + this ONE extra clause is the entire change.
            #
            # Revert = the DEDICATED `yoy_recovery_before_carveout` toggle (default ON), NOT the
            # existing `live_yoy_recovery` one — that one gates the whole #321 mechanism (fetch +
            # write-back + in-window background fill, all shipped 6/28-9/04) and turning IT off
            # would revert all the way to pre-6/28 (no #321 at all), silently dropping the signed
            # rescue for every carve-out-INELIGIBLE name too (the QFIN/ESLT/LION class — no
            # guidance signal, so the carve-out never applied to them and #321 alone rescued
            # them). This toggle instead reaches into ONLY the ordering decision: OFF adds
            # `not _should_apply_yoy_carveout(_extracted)` to the condition below, which skips
            # THIS block for exactly the names the carve-out would have claimed — the carve-out
            # (running second) then decides them exactly as it did pre-2026-09-04 — while
            # carve-out-ineligible names still get recovery, unaffected, both ON and OFF. That is
            # the byte-identical pre-2026-09-04 order; `live_yoy_recovery` OFF is not.
            #
            # #321 LIVE rescue (operator 6/28: it's a BUG — the gate fires "no prior-year comparable"
            # when the comparable IS available, just not in the news corpus). Recover the YoY from the
            # prior-year SAME quarter and let it DRIVE the gate: recovered >= floor -> not weak (clear the
            # downgrade); < floor -> legitimately weak (keep, with the real number); None -> stay
            # conservative. Latency-bounded (off-corpus yfinance fetch, 4s cap, fail-open) + a revert
            # toggle — #400a: DB-instant via get_runtime_toggle('live_yoy_recovery', ...) with the
            # LIVE_YOY_RECOVERY env as fallback; flipping the DB row to 'off' reverts to the
            # conservative pre-fix downgrade in ≤60s, no redeploy. Runs only on the missing-YoY reason.
            # Latency guard (advisor 6/28): the prior-year leg FETCH must NOT run inside the 9:30-9:45
            # ORB-cutoff window — a few × 4s serially could push the scan past 9:45 -> WINDOW_OUT_OF_ORB on
            # the GOOD names that needed to submit. Earnings names classify pre-market, so the fetch runs
            # pre-9:30.
            # ⚠ 2026-09-04 (NSSC 8/24): the 6/28 comment here used to claim "the rescued grade caches in
            # _grade_cache for the in-window scans". It did not, on this path: this block re-runs
            # every 5-min tick from the DB-cached extraction (which never had the YoY), the recovered
            # number was written nowhere a later tick could see, and a name recovered +10.1% at 07:25
            # was re-derived "missing" at 09:30:07 — in-window, fetch off — and DOWNGRADED. The recovery
            # is now written back beside the extraction row (persist_yoy_recovery -> yoy_recovered_json,
            # read by lookup_cached_metrics) and read FIRST on every later tick: a dict lookup with no
            # latency, so the window guard — which exists for the fetch — does not apply to it.
            # Behaviour is otherwise identical: same toggle, same 4s cap, same floor, same audit.
            if (_downgrade_reason == "q_rev_yoy_missing_no_prior_year_comparable"
                    and await get_runtime_toggle("live_yoy_recovery", "LIVE_YOY_RECOVERY")
                    and (await get_runtime_toggle(
                            "yoy_recovery_before_carveout", "YOY_RECOVERY_BEFORE_CARVEOUT",
                            default=True)
                         or not _should_apply_yoy_carveout(_extracted))):
                _qr2 = _extracted.get("q_revenue_usd") or {}
                # 1) an answer already computed on an earlier tick today (valid in-window: no fetch)
                _rec = _persisted_yoy_recovery(_extracted)
                if _rec is None and not _in_orb_cutoff(now_et):
                    # 2) outside the window: the fetch, exactly as before — then write it back
                    try:
                        from agents.market_intelligence.fundamentals import compute_yoy_from_prior_year
                        _rec = await asyncio.wait_for(
                            compute_yoy_from_prior_year(
                                ticker, _extracted.get("fiscal_period"), _qr2.get("value"),
                                alert_date=today),
                            timeout=4,
                        )
                    except Exception:  # loud-ok: fail-open — timeout/error -> None -> stays the conservative downgrade (safe default)
                        _rec = None
                    if _rec is not None:
                        # Write-back BEFORE the floor decision below: a real below-floor number must
                        # survive too, or the next tick re-derives "missing" and loses the real number.
                        _extracted["_yoy_recovered"] = _rec
                        await persist_yoy_recovery(ticker, today, _rec)
                elif _rec is None and await get_runtime_toggle(
                        "live_yoy_recovery_inwindow", "LIVE_YOY_RECOVERY_INWINDOW", default=False):
                    # 3) IN the window with nothing in hand (first seen at/after 9:30 — BE 8/12): start
                    # the same fetch DETACHED, never awaited here, so scan latency is untouched; the
                    # next 5-min tick picks the write-back up at step 1. OPERATOR TOGGLE, default OFF —
                    # the signed #321 rule acting in the window it was excluded from purely for latency,
                    # but it changes in-window acting behaviour on the money path (a routine can become
                    # a HIGH -> live ORB entry). Flip = mi_safeguard_state 'live_yoy_recovery_inwindow'.
                    _spawn_yoy_recovery_background(
                        ticker, today, _extracted.get("fiscal_period"), _qr2.get("value"))
                if _rec is not None:
                    _ryoy = _rec["yoy_pct"]
                    if _ryoy >= EARNINGS_REVENUE_GATE_MIN_YOY:
                        _downgrade_reason = None   # real growth recovered — NOT a weak/missing-comparable name
                        _floor_grade_kept = {
                            "gate": "revenue safety net (no prior-year comparable extracted)",
                            "effect": "would have cut the catalyst grade to routine",
                            "by": "the live prior-year revenue lookup",
                            "why": f"recovered year-over-year revenue {_ryoy:+.1f}%",
                            "grade": catalyst_quality,
                        }
                        # Per-ticker-per-day dedup on the AUDIT EMIT only — the recovery
                        # DECISION above (_downgrade_reason = None) is idempotent and MUST
                        # run every scan. Without this guard the event re-fires on every
                        # 5-min scan for an earnings name (KRNT logged 5x 2026-08-12 → the
                        # digest read "10 rescued" when only 1 name was actually rescued);
                        # same idiom as the carve-out guard above (~line 3789) and the
                        # 2026-08-11 extraction-failed-grade-kept fix.
                        if await _should_log_catalyst_earnings_event_today(
                            "catalyst_yoy_recovered_live", ticker
                        ):
                            await log_audit_event(
                                "catalyst_yoy_recovered_live",
                                f"{ticker}: kept {catalyst_quality} — recovered prior-yr YoY "
                                f"{_ryoy:+.1f}% (>= {EARNINGS_REVENUE_GATE_MIN_YOY:.0f})",
                                json.dumps({"ticker": ticker, "alert_date": today.isoformat(),
                                            "recovered_yoy_pct": _ryoy,
                                            "prior_period": _rec.get("prior_period"),
                                            "kept_quality": catalyst_quality}))
                    else:
                        _downgrade_reason = (
                            f"q_rev_yoy_{_ryoy:.1f}pct_below_"
                            f"{EARNINGS_REVENUE_GATE_MIN_YOY:.0f}pct_recovered")

            # Carve-out (2026-05-28, data-gated review
            # `rubric_safety_net_yoy_required` ripened at N=10): when the
            # downgrade reason is purely missing-YoY but OTHER positive
            # signals corroborate the catalyst strength (beat vs estimate
            # + raised/initiated/reaffirmed guidance with high/medium
            # confidence), the LLM's original game_changer/strong grade
            # is more trustworthy than the missing-data safety net.
            #
            # ⚠ 2026-09-04: this now runs SECOND, after the #321 live recovery above. The
            # recovery already cleared `_downgrade_reason` for every name whose real YoY was
            # computable — this carve-out's own condition (`== "...missing..."` below) is
            # therefore ONLY still true for names with no prior-year comparable to recover at
            # all (EROC/DG class in the 2026-09-04 replay), OR every carve-out-eligible name when
            # the `yoy_recovery_before_carveout` toggle above is OFF (the revert). Belt-and-
            # suspenders, exactly as this entry's original architectural note anticipated. No
            # condition changed here — this block itself is untouched by the reorder.
            #
            # Cohort evidence: N=10 cases since 2026-05-14. Carve-out subset
            # = 6 (SNOW/BBWI/JOYY/RL/TATT/KLAR); mature N=3 (RL/TATT/KLAR)
            # all positive fwd_5d (+4.59 / +5.87 / +1.08%), mean +3.85%.
            # The 4 cases still downgraded (QFIN, ESLT, LION big-beat-no-
            # guidance, ROIV miss) showed flat-to-negative forward returns,
            # confirming the safety net's intended catch zone.
            #
            # Triggered by SNOW 2026-05-28 false negative: +37.5% gap on
            # a guidance-raised beat got downgraded to routine purely
            # because Q1 YoY% wasn't extracted, suppressing the HIGH-tier
            # alert + ORB pipeline. Operator-identified blast radius =
            # lost-alpha, not cosmetic.
            if (
                _downgrade_reason == "q_rev_yoy_missing_no_prior_year_comparable"
                and _should_apply_yoy_carveout(_extracted)
            ):
                qr = _extracted.get("q_revenue_usd") or {}
                gc = _extracted.get("guidance_change") or {}
                _downgrade_reason = None
                _beat = qr.get("beat_vs_est_pct")
                _floor_grade_kept = {
                    "gate": "revenue safety net (no prior-year comparable extracted)",
                    # What the gate WOULD have done, recorded by the branch that knows —
                    # never inferred by the renderer, because it differs per event (the
                    # extraction-failure branch never reached a verdict at all).
                    "effect": "would have cut the catalyst grade to routine",
                    "by": "the earnings carve-out",
                    "why": (
                        f"beat estimate by {_beat:.1f}%, guidance "
                        f"{gc.get('direction')}, {gc.get('confidence')} confidence"
                        if isinstance(_beat, (int, float)) else None
                    ),
                    # The grade AS PRESERVED HERE. The unconditional #533 final resolve
                    # below re-derives the acting grade, so this can legitimately differ
                    # from the alert's catalyst_quality — the renderer says so rather than
                    # crediting this mechanism with a value it did not set.
                    "grade": catalyst_quality,
                }
                # Per-ticker-per-day dedup on the AUDIT EMIT only — the carve-out
                # DECISION above (_downgrade_reason = None) is idempotent and MUST
                # run every scan. Without this guard the event re-fires on every
                # 5-min scan for an earnings name (CLF logged 13× 2026-07-23 →
                # 9m_alerts_per_day L2 false-alarm); mirrors the weak-downgrade
                # guard below (line ~3035). DB-backed → restart-immune.
                if await _should_log_catalyst_earnings_event_today(
                    "catalyst_downgrade_carveout_applied", ticker
                ):
                    try:
                        await log_audit_event(
                            "catalyst_downgrade_carveout_applied",
                            f"{ticker}: kept {catalyst_quality} "
                            f"(beat {qr.get('beat_vs_est_pct'):.1f}% + "
                            f"{gc.get('direction')}:{gc.get('confidence')})",
                            json.dumps({
                                "ticker": ticker,
                                "alert_date": today.isoformat(),
                                "kept_quality": catalyst_quality,
                                "beat_vs_est_pct": qr.get("beat_vs_est_pct"),
                                "guidance_direction": gc.get("direction"),
                                "guidance_confidence": gc.get("confidence"),
                            }),
                        )
                    except Exception as _audit_err:
                        logger.warning("catalyst_downgrade_carveout_applied audit row NOT written for %s: %s", ticker, _audit_err)

            # Extraction died and we deliberately kept the grade (operator 2026-08-07).
            # Emitted BEFORE the downgrade block so it is recorded even though nothing
            # is downgraded — a silent no-downgrade would be indistinguishable from a
            # healthy extraction, which is how the 08-06/08-07 outage went unnoticed for
            # a full session. Per-ticker-per-day dedup, same idiom as the carve-out above.
            if _extraction_failed_no_downgrade:
                _floor_grade_kept = {
                    "gate": "revenue safety net",
                    # NOT "would have cut it to routine" — the gate never reached a verdict
                    # here, so claiming one would assert something the record does not say.
                    "effect": "could not run",
                    "by": "the extraction-failure fail-open",
                    "why": "the revenue metrics extraction failed",
                    "grade": catalyst_quality,
                }
                try:
                    # ⚠ arg order is (event_type, ticker) — this call had them SWAPPED until
                    # 2026-08-11, so the dedup query matched nothing, failed open, and re-logged
                    # every scan tick (prod 08-07: ACMR 4x, CART 2x for a once-per-day event).
                    if await _should_log_catalyst_earnings_event_today(
                        "catalyst_extraction_failed_grade_kept", ticker
                    ):
                        await log_audit_event(
                            "catalyst_extraction_failed_grade_kept",
                            f"{ticker}: extraction FAILED ({_extraction_failed_no_downgrade[:60]}) "
                            f"— catalyst KEPT at {catalyst_quality}, not downgraded to routine",
                            json.dumps({
                                "ticker": ticker,
                                "extraction_error": _extraction_failed_no_downgrade,
                                "catalyst_quality_kept": catalyst_quality,
                            }),
                        )
                except Exception as _e:
                    logger.warning(f"{ticker}: could not log extraction-failed-grade-kept: {_e}")

            if _downgrade_reason:
                # The downgrade ACTED — no keep-event claim can stand alongside it.
                _floor_grade_kept = None
                _original_quality = catalyst_quality
                # The gate corrects the RAW grade — both sides move, then the acting
                # grade re-resolves below (one-grade rule).
                llm_catalyst_quality = "routine"
                catalyst_quality = "routine"
                confidence_multiplier = 1.0  # #320: reset the stale agreement boost on downgrade (mirrors the pplx-hedge reset ~line 2016)
                _qr_block = _extracted.get("q_revenue_usd") or {}
                _gf_block = _extracted.get("guidance_fy_revenue_usd") or {}
                # Rubric details if available (Phase 5 ship)
                _rubric_summary = None
                if _rubric_result:
                    _rubric_summary = {
                        "composite_scaled": _rubric_result.get("composite_scaled"),
                        "label": _rubric_result.get("label"),
                        "caps_applied": _rubric_result.get("caps_applied"),
                        "axes_scored": _rubric_axis_scores(_rubric_result),
                    }
                from agents.market_intelligence.audit_events import (
                    CATALYST_EARNINGS_REVENUE_WEAK_DOWNGRADE,
                )
                if await _should_log_catalyst_earnings_event_today(
                    CATALYST_EARNINGS_REVENUE_WEAK_DOWNGRADE, ticker
                ):
                    await log_audit_event(
                        CATALYST_EARNINGS_REVENUE_WEAK_DOWNGRADE,
                        f"{ticker}: {_original_quality} → routine "
                        f"(earnings catalyst, {_downgrade_reason})",
                        json.dumps({
                            "ticker": ticker,
                            "alert_date": today.isoformat(),
                            "from_quality": _original_quality,
                            "to_quality": "routine",
                            "reason": _downgrade_reason,
                            "q_revenue_yoy_pct": _q_rev_yoy,
                            "extraction_quality": _quality,
                            "extraction_reasoning": _reasoning,
                            "extraction_sources": _qr_block.get("sources"),
                            "extraction_confidence": _qr_block.get("confidence"),
                            "guidance_midpoint_yoy_pct": _gf_block.get("midpoint_yoy_pct"),
                            "rubric": _rubric_summary,
                            "earnings_source": earnings_src,
                            "gap_pct": c["gap_pct"],
                        }),
                    )
                _grade_cache[ticker] = _grade_cache[ticker]._replace(
                    catalyst_quality=llm_catalyst_quality,
                    confidence_multiplier=confidence_multiplier,
                )
                # Raw grade changed → re-resolve the acting grade (one-grade rule).
                # NB the routine corrective can re-promote a name whose analysis
                # carries rule-4 markers + a concrete event — identical to the
                # pre-fix flip point, which also ran after this downgrade.
                catalyst_quality, _lattice_verdict, _live_side = _resolve_acting_catalyst_quality(
                    ticker, llm_catalyst_quality, claude_analysis, grounded_text,
                    news_summary, _board_sectors, _lattice_live)
                # Per-ticker Telegram suppressed (was 5-10 noise alerts per
                # morning). Audit event above is the source of truth — the
                # 10:10 ET _catalyst_downgrade_digest_job reads mi_audit_log
                # directly so the digest survives container restart (#143
                # post-mortem 2026-05-28).

        # Prose-mismatch downgrade (#72, 2026-05-11). Strong-graded alerts
        # whose prose explicitly says "no catalyst / no fresh news" are
        # late-stage retail-driven gappers (MRAM 5/11 class). The classifier
        # over-weights volume+gap features against hedged news. Downgrade to
        # 'routine' so the score-50 threshold filters them out. Must run
        # AFTER the earnings boost so legitimate earnings-day strongs are
        # preserved (MNDY 5/11 same prose, but earnings = real catalyst).
        # Reset unconditionally EVERY candidate (Finding 5, 2026-08-2x): Python has no
        # block scope, so if these stayed None-initialized only inside the `if` below,
        # a candidate that never enters it would read the PREVIOUS candidate's stale
        # values downstream — a Telegram about a downgrade that never happened here.
        _prose_downgrade_marker: Optional[str] = None
        _prose_downgrade_source: Optional[str] = None
        _prose_row_lost = False   # no row = the 10:10 digest cannot list it, so the ping goes
        if catalyst_quality == "strong" and not earnings_today_match:
            matched_marker: Optional[str] = None
            matched_source: Optional[str] = None
            for src_name, text in (
                ("claude_analysis", claude_analysis or ""),
                ("news_summary", news_summary or ""),
            ):
                if not text:
                    continue
                low = text.lower()
                for marker in _PROSE_NEGATIVE_MARKERS:
                    if marker in low:
                        matched_marker = marker
                        matched_source = src_name
                        break
                if matched_marker:
                    break
            if matched_marker:
                original_quality = catalyst_quality
                # The #72 downgrade corrects the RAW grade — both sides move; the
                # final resolve directly below re-derives the acting grade.
                llm_catalyst_quality = "routine"
                catalyst_quality = "routine"
                confidence_multiplier = 1.0  # #320: reset the stale agreement boost on downgrade (mirrors the pplx-hedge reset ~line 2016)
                _prose_row_lost = await log_audit_event(
                    "catalyst_prose_mismatch_downgrade",
                    f"{ticker}: strong → routine "
                    f"(prose marker '{matched_marker}' in {matched_source})",
                    json.dumps({
                        "ticker": ticker,
                        "alert_date": today.isoformat(),
                        "from_quality": original_quality,
                        "to_quality": "routine",
                        "matched_marker": matched_marker,
                        "matched_source": matched_source,
                        "gap_pct": c["gap_pct"],
                    }),
                ) is False
                _grade_cache[ticker] = _grade_cache[ticker]._replace(
                    catalyst_quality=llm_catalyst_quality,
                    confidence_multiplier=confidence_multiplier,
                )
                # Visibility surface (advisor 2026-05-11) — the SEND itself moved to
                # AFTER the FINAL RESOLVE below (Finding 5, 2026-08-2x): this downgrade's
                # own prose can satisfy the lattice corrective's own rule-4-demotion-
                # marker condition ("no specific catalyst"/"no specific news" are literal
                # substrings of its regex) — if a concrete company event is ALSO present,
                # the final resolve promotes the name straight back out of routine, after
                # a message sent HERE would already have told the operator it would not
                # promote. Only capture the fact that the downgrade fired; the message
                # itself reports whatever actually acted.
                _prose_downgrade_marker = matched_marker
                _prose_downgrade_source = matched_source

        # ── #533 Change 6 FLIP, FINAL RESOLVE (one grade everywhere, 2026-08-22) ──────
        # The acting grade was first resolved at grade-settle (so the admission filters
        # — M&A / routine-gap<12 / pm-shares — read the SAME grade the score reads; the
        # 2026-08-22 consistency fix, operator-directed: "consistency at all times, no
        # forks") and re-resolved after every raw-grade mutation (earnings boost,
        # revenue gate, #72 prose downgrade). This last, unconditional resolve runs
        # BEFORE _score_ep so score + conviction floors, tier, alert row, allocator and
        # judge inputs always read the verdict over the FINAL raw grade — identical
        # inputs give the identical verdict when nothing mutated. llm_catalyst_quality
        # = the raw LLM grade (the lattice input, kept for the cache + the both-sides
        # record). The cache keeps the RAW grade — the lattice recomputes every tick,
        # which is the intraday-regrade design (the MRNA 07:05 grade-pinning fix).
        catalyst_quality, _lattice_verdict, _live_side = _resolve_acting_catalyst_quality(
            ticker, llm_catalyst_quality, claude_analysis, grounded_text,
            news_summary, _board_sectors, _lattice_live)
        # #605: refresh the ride-along grade fields after the FINAL resolve so the scored
        # row's llm_catalyst_quality column reflects the settled raw grade (boost /
        # revenue-gate / prose-downgrade mutations included).
        c["llm_catalyst_quality"] = llm_catalyst_quality
        c["acting_catalyst_quality"] = catalyst_quality

        # #72 downgrade visibility surface (advisor 2026-05-11; moved here Finding 5,
        # 2026-08-2x). Sent AFTER the final resolve above, not from inside the downgrade
        # branch, so the message reports what actually acted — not what the downgrade
        # alone decided before the lattice corrective got a chance to run on the SAME
        # prose. `_prose_downgrade_marker` is reset to None every candidate and only set
        # inside the downgrade branch above, unchanged from the pre-Finding-5 gating.
        # UNREVERSED case: the cache holds the downgraded RAW "routine" grade, so
        # `catalyst_quality == "strong"` (the downgrade's own gate) is false on every
        # later tick. REVERSED case: the lattice re-derives "strong" from that same cached
        # raw grade + prose on the settle-resolve, so the gate re-opens every tick the
        # reversal holds — WOLF 12-17 sent 7 copies. `_prose_downgrade_telegram_already_sent`
        # now caps it at one send per (ticker, ET day); the audit row still writes each tick.
        # Alert noise row 5 (2027-01-01): per ticker only for a stock he called a real EP — the
        # 10:10 ET digest lists the rest, reading the acting grade for the reversed case.
        if (lane is None and _prose_downgrade_marker
                and (_is_operator_real_ep(ticker) or _past_downgrade_digest() or _prose_row_lost)
                and not await _prose_downgrade_telegram_already_sent(ticker)):
            try:
                from agents.market_intelligence.briefing import send_telegram_message
                from agents.market_intelligence.constants import strategy_mode_prefix
                if not _magna53_mode_fetched:
                    # Shared fail-open resolver (review 7/17 dedup): loud
                    # via strategy_mode_resolve_error on failure, never
                    # raises; strategy_mode_prefix(None) says "mode unknown"
                    # (main chat, #699) rather than guessing the legacy paper default.
                    from agents.market_intelligence.constants import (
                        resolve_strategy_mode_nonfatal,
                    )
                    _magna53_account_mode = await resolve_strategy_mode_nonfatal("magna53")
                    _magna53_mode_fetched = True
                if catalyst_quality == "routine":
                    _downgrade_outcome = (
                        f"Grade strong → routine — prose marker "
                        f"\"{_prose_downgrade_marker}\" in {_prose_downgrade_source}\n"
                        f"_Late-stage / no-fresh-news filter (#72). "
                        f"This alert will not promote to HIGH._"
                    )
                else:
                    # The lattice corrective read the SAME prose that fired the #72
                    # downgrade, found a concrete company event alongside the demotion
                    # marker, and promoted the name back out of routine — say so plainly
                    # rather than leave the operator with the wrong "will not promote"
                    # message.
                    _downgrade_outcome = (
                        f"Grade strong → routine — prose marker "
                        f"\"{_prose_downgrade_marker}\" in {_prose_downgrade_source}\n"
                        f"_#72 filter fired, but the catalyst-tier corrective found a "
                        f"concrete company event in the same text and reversed it. "
                        f"Acting grade now: {catalyst_quality}._"
                    )
                await send_telegram_message(
                    f"{strategy_mode_prefix(_magna53_account_mode)}📰 *Catalyst downgrade:* `{ticker}` "
                    f"gap +{c['gap_pct']:.1f}%\n" + _downgrade_outcome
                )
            except Exception as e:
                logger.warning(
                    f"catalyst_downgrade_telegram_failed: {ticker}: {e}"
                )

        # Compute prior 3-month change %
        prior_3m_change = None
        close_3m_ago = prior_3m_map.get(ticker)
        if close_3m_ago and close_3m_ago > 0 and c["prev_close"]:
            prior_3m_change = (c["prev_close"] - close_3m_ago) / close_3m_ago * 100
        # #605: score inputs ride the candidate dict → the scan_log row.
        c["prior_3m_change"] = (round(prior_3m_change, 2)
                                if prior_3m_change is not None else None)
        c["float_shares"] = profile.get("floatShares")

        # Theme BELONGING, STAGE 2 (2026-09-13): a shortlisted, unlisted name gets the fit
        # judgement HERE — after every gate above that could still drop it (no call is spent
        # on a name that never reaches scoring) and with the FMP profile in hand for the
        # description. ONE seam, before the first `_score_ep`: all four scoring sites below
        # read `_belonging` through `_theme_bonus_input` at call time. Cached per day, capped
        # per tick and per day, under a timeout, premarket only (`_is_premarket` — the #344
        # posture: nothing new on the ORB entry path); every failure = listed decides.
        if _fit_budget is not None:
            _bl_pending = _belonging.get((ticker or "").upper())
            if _bl_pending is not None and _bl_pending.fit_status == "pending":
                try:
                    from agents.market_intelligence.ep_theme_belonging import resolve_fit
                    _belonging[_bl_pending.ticker] = await resolve_fit(
                        _bl_pending, ctx=_belonging_ctx, profile=profile, budget=_fit_budget,
                        live=_belonging_live, in_window=_is_premarket(now_et), scan_date=today)
                except Exception as _fre:  # loud-ok: resolve_fit never raises; belt and braces
                    logger.warning(f"EP scan: theme fit for {ticker} failed outside its guard ({_fre}) — list membership decides")

        # Score (weights = the side the ep_score_separation flag chose above)
        ep_score, breakdown = _score_ep(
            gap_pct=c["gap_pct"],
            rel_volume=rel_volume,
            catalyst_quality=catalyst_quality,
            profile=profile,
            regime_multiplier=regime_multiplier * confidence_multiplier,
            projected_vol_multiple=c.get("projected_vol_multiple"),
            adv_dollar=((c.get("adv") or 0) * (c.get("prev_close") or 0)) or None,
            vol_percentile=vol_pct,
            prior_3m_change=prior_3m_change,
            in_active_theme=_theme_bonus_input(ticker),
            weights=_act_weights,
        )
        # #605: the full component vector — previously computed then DISCARDED for every
        # sub-bar candidate (only alert rows kept any trace, and not even they kept this).
        c["score_breakdown"] = breakdown

        # Theme BELONGING record (2026-09-13): what list membership ALONE and what BELONGING
        # would each have scored this name — same scorer, same inputs, only the theme flag
        # differs — whichever one ACTED. Keeps the pre-fix rule observable after the fix, and
        # the fix observable if he reverts it. Telemetry only; never alters ep_score / tier.
        try:
            from agents.market_intelligence.ep_theme_belonging import build_belonging_shadow_row
            _bl_read = _belonging.get((ticker or "").upper())
            _bl_listed = ticker in _in_active_theme_set
            _bl_acting = _theme_bonus_input(ticker)
            _bl_belongs = _bl_read.belongs_paying if _bl_read is not None else _bl_listed

            def _bl_score(_flag: bool) -> float:
                if _flag == _bl_acting:
                    return ep_score
                _s, _ = _score_ep(
                    gap_pct=c["gap_pct"],
                    rel_volume=rel_volume,
                    catalyst_quality=catalyst_quality,
                    profile=profile,
                    regime_multiplier=regime_multiplier * confidence_multiplier,
                    projected_vol_multiple=c.get("projected_vol_multiple"),
                    adv_dollar=((c.get("adv") or 0) * (c.get("prev_close") or 0)) or None,
                    vol_percentile=vol_pct,
                    prior_3m_change=prior_3m_change,
                    in_active_theme=_flag,
                    weights=_act_weights,
                )
                return _s

            _belonging_shadow_inputs.append(build_belonging_shadow_row(
                _bl_read, ticker=ticker, listed=_bl_listed, acting_in_theme=_bl_acting,
                ep_score_acting=ep_score,
                ep_score_listed_only=_bl_score(_bl_listed),
                ep_score_with_belonging=_bl_score(_bl_belongs),
                ep_bar=float(ep_threshold), toggle_on=_belonging_live,
                ep_score_scale=_score_scale_tag,
            ))
        except Exception as _bse:
            logger.debug(f"{ticker}: theme belonging shadow capture failed — {_bse}")

        # #533 separation — "keep tracking existing": the OTHER side's score,
        # from the SAME scorer with the other weight table, tiered against the
        # other side's bar. Column semantics are CONSTANT (sep_* = ALWAYS the
        # separation side, legacy_* = ALWAYS the old rubric at the old
        # per-regime bar) and live_side stamps which side ACTED — a reader
        # never infers the acting side from dates (the mi_catalyst_tier_shadow
        # contract). Tiers are the PRE-override read (earnings override /
        # judge may still move the acting tier), same caveat as the
        # catalyst-tier record. Never raises, never alters any live value.
        try:
            _cf_score, _ = _score_ep(
                gap_pct=c["gap_pct"],
                rel_volume=rel_volume,
                catalyst_quality=catalyst_quality,
                profile=profile,
                regime_multiplier=regime_multiplier * confidence_multiplier,
                projected_vol_multiple=c.get("projected_vol_multiple"),
                adv_dollar=((c.get("adv") or 0) * (c.get("prev_close") or 0)) or None,
                vol_percentile=vol_pct,
                prior_3m_change=prior_3m_change,
                in_active_theme=_theme_bonus_input(ticker),
                weights=_cf_weights,
            )
            _act_t = ("HIGH" if ep_score >= ep_threshold
                      else "MODERATE" if _mod_cut is not None
                      and ep_score >= _mod_cut else None)
            _cf_t = ("HIGH" if _cf_score >= _cf_bar
                     else "MODERATE" if _cf_cut is not None
                     and _cf_score >= _cf_cut else None)
            if _sep_live:
                _sep_sc, _sep_t, _leg_sc, _leg_t = ep_score, _act_t, _cf_score, _cf_t
            else:
                _sep_sc, _sep_t, _leg_sc, _leg_t = _cf_score, _cf_t, ep_score, _act_t
            _score_shadow_inputs.append({
                "ticker": ticker,
                "sep_score": _sep_sc, "sep_tier": _sep_t,
                "legacy_score": _leg_sc, "legacy_tier": _leg_t,
                "sep_bar": SEPARATION_BAR, "legacy_bar": _regime_bar,
                "live_side": "separation" if _sep_live else "legacy",
                "gap_pct": c.get("gap_pct"),
                "catalyst_quality": catalyst_quality,
            })
        except Exception as _sse:
            logger.debug(f"{ticker}: score-shadow capture failed — {_sse}")

        # #533 Change 6 — catalyst-tier record capture. Records EVERY graded candidate
        # (including the score<50 skips below — the ARM/QCOM/AMD class died exactly
        # there with no recorded text). live_quality = ALWAYS the raw LLM grade and
        # "verdict" = the lattice verdict that acted at the flip point above (recorded
        # verbatim — no recompute drift); "live_side" stamps which one ACTED. The tier
        # here is the PRE-override read (earnings override / judge may still move it).
        # Never raises, never alters any live value.
        try:
            _tier_shadow_inputs.append({
                **_tier_shadow_base(
                    ticker, llm_catalyst_quality, _lattice_verdict, _live_side,
                    claude_analysis, grounded_text, news_summary, c, rel_volume,
                    deal_answer=deal_answer),
                "ep_score": ep_score,
                "ep_score_scale": _score_scale_tag,
                "live_tier": ("HIGH" if ep_score >= ep_threshold
                              else "MODERATE" if _mod_cut is not None
                              and ep_score >= _mod_cut else None),
            })
        except Exception as _tse:
            logger.debug(f"{ticker}: tier-shadow input capture failed — {_tse}")

        # #533 separation + rescale: the HIGH decision outranks the cutline —
        # a bar-clearing score never dies on it (the priced bar-40-raw policy;
        # cutline-first would silently have shipped the bar-50 row, -77%
        # alerts). Since the rescale the separation side has NO MODERATE
        # cutline (_mod_cut=None: skip is simply score < the presented bar,
        # which is the SAME candidates as the old raw `< 50 and < 40` == <40 —
        # proven in test_533_rescale_invariant.py); the legacy side keeps the
        # historical `< 50 and < bar` == `< 50` byte-identically (bars 65-80),
        # and its MODERATE band reappears intact on revert.
        if ep_score < ep_threshold and (_mod_cut is None or ep_score < _mod_cut):
            reason = _score_skip_reason(ep_score, ep_threshold, catalyst_quality, _mod_cut)
            logger.info(f"Skip {ticker}: {reason} (gap={c['gap_pct']:.1f}% breakdown={breakdown})")
            scan_log.append(_scan_row(
                c, reason=reason, ep_score=ep_score, tier=None,
                catalyst_quality=catalyst_quality, stage="score_bar",
            ))
            return

        tier = "HIGH" if ep_score >= ep_threshold else "MODERATE"
        earnings_override_fired = False  # set True if the earnings-day MOD→HIGH fires below

        # Earnings-day HIGH override. The catalyst classifier rates textual
        # news_summary; when news ingest lags the announcement (DOCN 5/05: Q1
        # beat pre-market, no headlines yet → catalyst='routine'), a qualifying
        # gap silently scores below threshold. Per Pradeep Bonde, a meaningful
        # gap on an earnings day is a qualified EP regardless of beat/miss
        # prose grade — downside bounded by ORB stop-limit + 10:00 cancel + ATR.
        if tier == "MODERATE" and c["gap_pct"] >= 10.0:
            # Fail-soft direction (advisor alignment 2026-05-08): on yfinance
            # error, treat as earnings day → MODERATE→HIGH override fires.
            # Defensive: rather over-promote than miss a real earnings EP.
            try:
                earnings_match, earnings_source = await is_earnings_day(ticker, today)
            except Exception as _earn_err:
                logger.warning("MODERATE->HIGH override: is_earnings_day failed for %s - treating as earnings day (fail-soft): %s", ticker, _earn_err)
                earnings_match, earnings_source = True, "unavailable"

            if earnings_match and await _revenue_weak_downgrade_logged_today(ticker):
                # Explicit data-quality downgrade present — respect it.
                # Override exists for the news-ingest-lag class (catalyst
                # stayed routine because no headlines); a same-day
                # revenue_weak downgrade is the opposite signal.
                logger.info(
                    f"{ticker}: earnings-day override SKIPPED — "
                    f"catalyst already downgraded for data-quality today"
                )
                if _audit_dedupe_check(
                    ticker, today, "earnings_override_skipped_post_downgrade",
                ):
                    await log_audit_event(
                        "earnings_override_skipped_post_downgrade",
                        f"{ticker}: MODERATE stays MODERATE — downgrade respected",
                        json.dumps({
                            "ticker": ticker,
                            "alert_date": today.isoformat(),
                            "gap_pct": round(c["gap_pct"], 2),
                            "ep_score": round(ep_score, 1),
                            "catalyst_quality": catalyst_quality,
                            "source": earnings_source,
                        }),
                    )
            elif earnings_match:
                logger.info(
                    f"{ticker}: earnings-day override MODERATE→HIGH "
                    f"(gap={c['gap_pct']:.1f}% source={earnings_source})"
                )
                await log_audit_event(
                    "earnings_override_applied",
                    f"{ticker} MODERATE→HIGH via {earnings_source}",
                    json.dumps({
                        "ticker": ticker,
                        "alert_date": today.isoformat(),
                        "gap_pct": round(c["gap_pct"], 2),
                        "ep_score": round(ep_score, 1),
                        "ep_threshold": ep_threshold,
                        "catalyst_quality": catalyst_quality,
                        "source": earnings_source,
                    }),
                )
                tier = "HIGH"
                earnings_override_fired = True
            else:
                event = (
                    "earnings_override_unavailable"
                    if earnings_source == "unavailable"
                    else "earnings_override_no_match"
                )
                if _audit_dedupe_check(ticker, today, event):
                    await log_audit_event(
                        event,
                        f"{ticker} {earnings_source}",
                        json.dumps({
                            "ticker": ticker,
                            "alert_date": today.isoformat(),
                            "gap_pct": round(c["gap_pct"], 2),
                            "ep_score": round(ep_score, 1),
                            "catalyst_quality": catalyst_quality,
                            "source": earnings_source,
                        }),
                    )

        # Theme-gated ADVISORY grade (#200) RETIRED 2026-06-10 (#249): its
        # question — should theme gate the floor? — was answered by the judge
        # going load-bearing (ADR 0011); the judge weighs the theme/narrative
        # axes on every grade. in_theme stays — it feeds the judge payload.
        in_theme = ticker in _in_active_theme_set

        # Fire panel heuristic (#201) RETIRED 2026-06-10 (#249): the judge's
        # verdict fire_axes (catalyst/theme/narrative) is the fire signal,
        # written post-scan by _judge_shadow. in_narrative stays — judge input.
        in_narrative = ticker in _in_narrative_cohort_set

        # Tape-conviction shadow — forward-only baseline for a future tape-only
        # override; one row per ticker per scan_date (deduped across cron ticks).
        proj_vol = c.get("projected_vol_multiple")
        if (
            c["gap_pct"] >= 12.0
            and proj_vol is not None
            and proj_vol >= 5.0
            and _audit_dedupe_check(ticker, today, "tape_conviction_shadow")
        ):
            await log_audit_event(
                "tape_conviction_shadow",
                f"{ticker} gap={c['gap_pct']:.1f}% proj={proj_vol:.1f}x tier={tier}",
                json.dumps({
                    "ticker": ticker,
                    "alert_date": today.isoformat(),
                    "gap_pct": round(c["gap_pct"], 2),
                    "projected_vol_multiple": round(proj_vol, 2),
                    "ep_score": round(ep_score, 1),
                    "tier": tier,
                    "catalyst_quality": catalyst_quality,
                }),
            )

        # Wave C shadow (#233) — does the Perplexity AGREEMENT BOOST manufacture
        # HIGHs with no direct primary source? confidence_multiplier==1.2 means
        # Claude+Perplexity agreed on strong/gc AND the answer did NOT self-hedge
        # (the hedge path L1496-1529 already cancels the boost) — the confident-
        # confabulation population. Record the boost-OFF score via the REAL scorer
        # (single-source-of-truth) + whether the earnings override would rescue it;
        # the offline analyzer decides "manufactured". Telemetry-only, one row per
        # ticker/day on the uncached grade tick. Pairs with Wave-B
        # ep_provenance_daily (the sole-source role). This is a LOWER BOUND on ONE
        # mechanism — the base grade is itself lifted by Perplexity-in-corpus
        # (unmeasured until the Part-2 corpus re-grade); do NOT read a small count
        # as "Perplexity demotion is low-value".
        if (
            confidence_multiplier >= 1.2
            and _has_direct_source is not None
            and _audit_dedupe_check(ticker, today, "perplexity_boost_shadow")
        ):
            try:
                _score_noboost, _ = _score_ep(
                    gap_pct=c["gap_pct"],
                    rel_volume=rel_volume,
                    catalyst_quality=catalyst_quality,
                    profile=profile,
                    regime_multiplier=regime_multiplier,  # boost OFF (×1.0)
                    projected_vol_multiple=c.get("projected_vol_multiple"),
                    adv_dollar=((c.get("adv") or 0) * (c.get("prev_close") or 0)) or None,
                    vol_percentile=vol_pct,
                    prior_3m_change=prior_3m_change,
                    in_active_theme=_theme_bonus_input(ticker),
                    weights=_act_weights,  # #533: boost-off compare stays on the acting side
                )
                await log_audit_event(
                    "perplexity_boost_shadow",
                    f"{ticker} {tier} boost={confidence_multiplier} direct={_has_direct_source}",
                    json.dumps({
                        "ticker": ticker,
                        "alert_date": today.isoformat(),
                        "catalyst_quality": catalyst_quality,
                        "has_direct_source": _has_direct_source,
                        "live_tier": tier,
                        "live_score": round(ep_score, 1),
                        "score_without_boost": round(_score_noboost, 1),
                        "ep_threshold": ep_threshold,
                        "earnings_override_fired": earnings_override_fired,
                    }),
                )
            except Exception as _e:
                logger.debug(f"{ticker}: perplexity_boost_shadow skipped — {_e}")

        # vol_conviction_shadow (2026-09-04) — the honest post-open volume-conviction
        # percentile, paired against the REAL scorer, so the fix's actual effect on THIS
        # candidate's score/tier is on record rather than argued in the abstract. `vol_pct`
        # (live) is UNTOUCHED; only `_vol_pct_shadow` differs from what `_score_ep` above
        # actually used. Telemetry-only — never alters `ep_score`/`tier`/admission.
        _vol_pct_shadow = c.get("vol_percentile_shadow")
        if (
            _minutes_since_open is not None
            and _vol_pct_shadow is not None
            and _audit_dedupe_check(ticker, today, "vol_conviction_shadow")
        ):
            try:
                _score_shadow_vol, _ = _score_ep(
                    gap_pct=c["gap_pct"],
                    rel_volume=rel_volume,
                    catalyst_quality=catalyst_quality,
                    profile=profile,
                    regime_multiplier=regime_multiplier * confidence_multiplier,
                    projected_vol_multiple=c.get("projected_vol_multiple"),
                    adv_dollar=((c.get("adv") or 0) * (c.get("prev_close") or 0)) or None,
                    vol_percentile=_vol_pct_shadow,  # the ONLY input that differs from ep_score above
                    prior_3m_change=prior_3m_change,
                    in_active_theme=_theme_bonus_input(ticker),
                    weights=_act_weights,
                )
                _would_cross = ep_score < ep_threshold <= _score_shadow_vol
                await log_audit_event(
                    "vol_conviction_shadow",
                    f"{ticker} {tier} live_vol_pct={vol_pct:.0f} shadow_vol_pct="
                    f"{_vol_pct_shadow:.0f} live_score={ep_score:.1f} "
                    f"shadow_score={_score_shadow_vol:.1f}"
                    + (" WOULD_CROSS_BAR" if _would_cross else ""),
                    json.dumps({
                        "ticker": ticker,
                        "alert_date": today.isoformat(),
                        "minutes_since_open": _minutes_since_open,
                        "live_vol_percentile": vol_pct,
                        "shadow_vol_percentile": _vol_pct_shadow,
                        "live_tier": tier,
                        "live_score": round(ep_score, 1),
                        "shadow_score": round(_score_shadow_vol, 1),
                        "ep_threshold": ep_threshold,
                        "would_cross_bar": _would_cross,
                        "today_volume": int(c.get("today_volume") or 0),
                    }),
                )
            except Exception as _e:
                logger.debug(f"{ticker}: vol_conviction_shadow skipped — {_e}")

        result = {
            **c,
            "ep_score": ep_score,
            "ep_score_scale": _score_scale_tag,
            # the regime multiplier that is INSIDE the score above (x1.2 on a Bull day):
            # carried so the alert line can say so in words (his 2026-11-22 ruling, fork 3)
            "regime_multiplier": regime_multiplier,
            "score_tier": tier,
            "catalyst_quality": catalyst_quality,
            # #360: grounded claude_analysis when a direct source was found, else the
            # Perplexity narrative (see _resolve_catalyst_text). Same clip (500).
            "catalyst": _resolve_catalyst_text(claude_analysis, news_summary, _has_direct_source, 500),
            "claude_analysis": claude_analysis,
            # #317: whether the catalyst sources include a DIRECT/primary source (SEC filing /
            # press wire) — load-bearing for the alert's catalyst-display coherence. When True,
            # claude_analysis is grounded in it and the separate Perplexity discovery narrative
            # (the "catalyst" field) is suppressed in the alert (it sometimes contradicts the grade).
            "has_direct_source": _has_direct_source,
            # #242 revenue-stage, wired to the judge 2026-09-01. TRI-STATE ON PURPOSE:
            # True/False only when is_revenue_stage actually ran (earnings day), None when it
            # did not. It exists to stop the rubric judging a clinical-stage biotech, SPAC or
            # blank-cheque by revenue-growth criteria (rule 4) — the IMVT 2026-05-21 gate
            # inversion. It was computed and used by the earnings boost, but never reached the
            # judge, which was therefore told "Revenue-stage: no" for every company alive.
            "revenue_stage": revenue_stage_for_judge,
            "gemini_validation": pplx_quality,  # DB column name kept for compatibility
            "confidence_multiplier": confidence_multiplier,
            "vol_percentile": vol_pct,
            "score_breakdown": breakdown,
            "in_active_theme": in_theme,
            "in_narrative_cohort": in_narrative,
            "alert_date": today,
            # Holistic Grade Judge (#240) inputs threaded for the post-loop shadow call.
            "grounded_text": grounded_text,
            "market_cap": profile.get("marketCap"),
            "sector": profile.get("sector"),
            # #332 (C1 setup-class classifier, ADR 0028 §2): the REAL 52-week high (distinct
            # from structure_axis_shadow's ~13-month mi_daily_closes trailing_high — don't
            # conflate the two), threaded at detection time so the classifier is point-in-
            # time/lookahead-honest per the ADR's field-provenance paragraph. `current_price`
            # (the Polygon gap-detection price) is already on `r` via `**c` above — no
            # separate "price" field needed. (upgrades_30d is NOT threaded here — #332
            # 2026-07-18: the old get_fmp_analyst_ratings-based source was a dead feed;
            # the classifier now sources its own recent-upgrade count directly via
            # setup_class_classifier.compute_setup_class_fields, see that module.)
            "week52_high": profile.get("52WeekHigh"),
            "baseline_floor_tier": tier,
            # W2a (#243): floor drove this alert's tier (holistic_judge_enabled OFF —
            # W1/W2-dormant). The W2 flip overwrites this with 'judge'/'fallback'.
            "grade_engine_authority": "floor",
            # DISPLAY-ONLY: read solely by briefing.format_grade_outcome_lines. Not
            # persisted (the alert is sent from THIS dict — scheduler.py::_ep_scan_job
            # iterates run_ep_scan's return value), and nothing scores/gates on it.
            "floor_grade_kept": _floor_grade_kept,
        }
        results.append(result)

        # Log to scan log as passed
        scan_log.append(_scan_row(
            c, reason=None, ep_score=ep_score, tier=tier,
            catalyst_quality=catalyst_quality,
        ))

        # Store in DB
        await (insert_ep_alert if lane is None else lane.insert_alert)({
            "ticker": ticker,
            "alert_date": today,
            "gap_pct": c["gap_pct"],
            "rel_volume": rel_volume,
            "ep_score": ep_score,
            "ep_score_scale": _score_scale_tag,
            "score_tier": tier,
            # #360: same source resolution as the in-memory result above (anti-drift).
            "catalyst": _resolve_catalyst_text(claude_analysis, news_summary, _has_direct_source, 500),
            "catalyst_quality": catalyst_quality,
            "claude_analysis": claude_analysis,
            "gemini_validation": pplx_quality,  # DB column name kept for compatibility
            "confidence_multiplier": confidence_multiplier,
            "vol_percentile": vol_pct,
            "pm_rvol": c.get("pm_rvol"),
            "pm_rvol_baseline_n": c.get("pm_rvol_baseline_n"),
            "detected_at": now_et,
            "in_active_theme": in_theme,
            "in_narrative_cohort": in_narrative,
            "grounded_text": grounded_text,
            "baseline_floor_tier": tier,
            "grade_engine_authority": "floor",  # W2a: floor authority while toggle OFF
        })

        # Cross-strategy allocator (#31) Phase 1A — shadow enqueue. HIGH and
        # MODERATE tiers are slot contenders. Legacy submission pipeline runs
        # unchanged; the 9:28 AM allocator job reads this queue, scores, and
        # writes shadow_rank for offline comparison vs actual fills. UPSERT —
        # later-tick re-scores update in place. Failure here MUST NOT block
        # the alert path; wrap defensively.
        if lane is None and tier in ("HIGH", "MODERATE"):
            try:
                from agents.market_intelligence.cross_strategy_allocator import score_magna53
                cand = score_magna53(
                    ticker=ticker,
                    alert_date=today,
                    ep_score=ep_score,
                    catalyst_quality=catalyst_quality,
                    pm_rvol=c.get("pm_rvol"),
                    gap_pct=c.get("gap_pct"),
                    regime_label=regime_label,
                )
                await enqueue_pending_allocation(
                    ticker=ticker, alert_date=today, strategy="magna53",
                    composite_score=cand.composite,
                    raw_dimensions=cand.raw_dimensions,
                )
            except Exception as e:
                logger.warning(f"allocator enqueue failed for {ticker} ({tier}): {e}")

        # Telemetry for `conviction_floor_extension` review (data_gated_reviews.yaml).
        # Cell under evaluation: gap∈[10,15) + catalyst='strong'. Logs whether the
        # candidate would have been promoted to HIGH at floors 55/58/60.
        # ⚠ Scale note (#533 rescale): on the separation side `ep_score` /
        # `ep_threshold` here are on the PRESENTED scale (0-100, bar 50) and the
        # three booleans degenerate to tier==HIGH — as they already did at raw bar
        # 40 (55 > any sub-bar gap). They stay meaningful on the legacy side
        # (bars 65-80, raw scale), which is the side the 08-03 review evaluated.
        if catalyst_quality == "strong" and 10 <= c["gap_pct"] < 15:
            await log_audit_event(
                "conviction_floor_eligible",
                f"{ticker} gap={c['gap_pct']:.1f}% score={ep_score:.0f} tier={tier}",
                json.dumps({
                    "ticker": ticker,
                    "alert_date": today.isoformat(),
                    "gap_pct": round(c["gap_pct"], 2),
                    "ep_score": round(ep_score, 1),
                    "ep_threshold": ep_threshold,
                    "actual_tier": tier,
                    "score_side": "separation" if _sep_live else "legacy",
                    # The three floor flags are emitted ONLY on the legacy side (raw
                    # scale, bars 65-80), where they mean something. On the separation
                    # side they were already identical to tier==HIGH, and with the bar at
                    # 50 they would read True on every row (55 > 50) — so that side
                    # records the tier only (design §5 group 2, 2026-11-22).
                    **(_conviction_floor_flags(ep_score, ep_threshold)
                       if not _sep_live else {}),
                }),
            )

        proj = c.get("projected_vol_multiple")
        pm_rvol_val = c.get("pm_rvol")
        vol_parts = [f"rvol={rel_volume:.1f}x"]
        if proj:
            vol_parts.append(f"proj={proj:.0f}x")
        if pm_rvol_val is not None:
            vol_parts.append(f"pm_rvol@t={pm_rvol_val:.2f}x")
        vol_str = " ".join(vol_parts)
        logger.info(f"EP alert: {ticker} gap={c['gap_pct']:.1f}% {vol_str} score={ep_score} tier={tier}")

    for c in candidates[:SHORTLIST_SIZE]:  # graded cap — the LLM/FMP call budget
        ticker = c["ticker"]
        rel_volume = c.get("rel_volume") or 0

        # ── Volume gate (RVOL@T) ──────────────────────────────────────────
        # ONE primitive, two anchors. Pre-9:30 → pm anchor (cumulative from
        # 4:00 ET vs 22-day pre-market baseline). 9:30 onward → session
        # anchor (cumulative from 9:30 vs 22-day session baseline). RVOL@T
        # answers: "is today's pace at this clock-minute above this ticker's
        # normal pace at this clock-minute." Replaces the structurally broken
        # `today_5min_vol / 390min_ADV` ratio that mathematically rejected
        # every name in the first 15 min unless they had outsized pre-market
        # volume (HUT/BLMN/GLW false-rejects 5/6).
        #
        # Silent fallback: if the ticker has no baseline (outside dollar-vol
        # universe, or curves not yet refreshed), the gate passes — the
        # absolute-share floor below catches micro-float noise.
        try:
            if _minutes_since_open is None:
                premkt_vol, session_vol = c["today_volume"], 0
            else:
                premkt_vol, session_vol = 0, c["today_volume"]
            _rt_vols = _rt_vol_map.get(ticker)
            if _rt_vol_authoritative:
                # #490 §6.1 AUTHORITATIVE (RT-5, operator-flipped): the rt cumulatives replace
                # the delayed single-bucket split as the RVOL@T anchor inputs, and the
                # candidate's today-volume-derived figures follow (§6.2 — rel_volume /
                # today's $-vol / open-intensity projection all derive from today_volume).
                # `_apply_rt_volume` returns None when the ACTING anchor's bucket was never
                # measured (no bars yet — the 09:30-tick shape) or the symbol is absent: the
                # whole §6.2 cascade then stays off and the delayed values decide, exactly as
                # they do today. NOT-YET-AVAILABLE is never a zero. See `_rt_anchor_measured`.
                _rt_applied = _apply_rt_volume(c, _rt_vols, now_et, _minutes_since_open)
                if _rt_applied is not None:
                    premkt_vol, session_vol = _rt_applied
                    rel_volume = c.get("rel_volume") or 0
            rvol_info = await compute_rvol_at_time(
                ticker=ticker,
                now_et=now_et,
                today_premkt_vol=premkt_vol,
                today_session_vol=session_vol,
            )
        except Exception as e:
            logger.warning(f"RVOL@T lookup failed for {ticker}: {e}")
            rvol_info = None
        if rvol_info:
            anchor = rvol_info["anchor"]
            threshold = MIN_PM_RVOL if anchor == "pm" else MIN_SESSION_RVOL
            reason_const = (
                FILTER_PM_RVOL_TOO_LOW if anchor == "pm" else FILTER_SESSION_RVOL_TOO_LOW
            )
            audit_event = "ep_filter_pm_rvol" if anchor == "pm" else "ep_filter_session_rvol"
            phase_label = "pre-open" if anchor == "pm" else "session"
            c["pm_rvol"] = rvol_info["rvol_at_time"]  # column reused for both anchors
            c["pm_rvol_baseline_n"] = rvol_info["baseline_n"]
            # #490 §6.1 SHADOW (toggle off): would the RVOL@T gate decide differently on the rt
            # cumulatives? Logged BEFORE the gate-skip below so false-rejected names still
            # accrue evidence. ep_rt_rvol_gate_flip = the NAMED flip list (CHANGE_PROCESS rule 3
            # — reviewed by the operator at RT-2, never self-classified). Once per ticker/day.
            _rt_vols = _rt_vol_map.get(ticker)
            if _rt_vols is not None and not _rt_vol_authoritative:
                try:
                    _rt_rvol_info = await compute_rvol_at_time(
                        ticker=ticker, now_et=now_et,
                        today_premkt_vol=_rt_vols["pm_vol"],
                        today_session_vol=_rt_vols["session_vol"],
                    )
                    if _rt_rvol_info:
                        _gate_fail_delayed = (
                            rvol_info["baseline_n"] >= MIN_BASELINE_N_FOR_GATE
                            and rvol_info["rvol_at_time"] < threshold)
                        _gate_fail_rt = (
                            _rt_rvol_info["baseline_n"] >= MIN_BASELINE_N_FOR_GATE
                            and _rt_rvol_info["rvol_at_time"] < threshold)
                        _would_flip = _gate_fail_delayed != _gate_fail_rt
                        # #490 §6.1 no-data fallback — ADDITIVE ONLY. `_would_flip`, the event
                        # type and the message stay byte-identical: reclassifying a recorded
                        # flip is the OPERATOR's call (CHANGE_PROCESS rule 3, never
                        # self-classified). What the row gains is the second reading —
                        # `rt_vol_state` says whether the ACTING anchor was measured at all, and
                        # `would_rvol_gate_flip_measured` is the verdict once the fallback is
                        # honoured (an unmeasured anchor cannot act, so it cannot flip). Both
                        # readings now sit in the same row; the operator picks which one counts.
                        _rt_measured = _rt_anchor_measured(_rt_vols, now_et)
                        _would_flip_measured = _would_flip and _rt_measured
                        _vol_ev = "ep_rt_rvol_gate_flip" if _would_flip else "ep_rt_volume_shadow"
                        if _audit_dedupe_check(ticker, today, _vol_ev):
                            await log_audit_event(
                                _vol_ev,
                                f"{ticker} {anchor}_rvol delayed={rvol_info['rvol_at_time']:.2f}x "
                                f"rt={_rt_rvol_info['rvol_at_time']:.2f}x"
                                + (" — GATE WOULD FLIP (SHADOW)" if _would_flip else ""),
                                json.dumps({
                                    "ticker": ticker, "alert_date": today.isoformat(),
                                    "anchor": anchor,
                                    "vol_delayed": c["today_volume"],
                                    "vol_rt_pm": _rt_vols["pm_vol"],
                                    "vol_rt_session": _rt_vols["session_vol"],
                                    "rvol_delayed": rvol_info["rvol_at_time"],
                                    "rvol_rt": _rt_rvol_info["rvol_at_time"],
                                    "would_rvol_gate_flip": _would_flip,
                                    "rt_vol_state": (
                                        "measured" if _rt_measured else "no_bars_for_anchor"),
                                    "would_rvol_gate_flip_measured": _would_flip_measured,
                                    "tick_et": now_et.strftime("%H:%M"),  # recovery-clock-ok: a wall-clock TIME-OF-DAY label — when the tick actually happened, which is about NOW by definition. Leave it unpinned. What keeps a stale re-run off the ORB path is the FRESHNESS rule, not this: classify_slot calls sessions_opened_between and marks a slot unrecoverable once any session has opened since it, so a 09:00 slot dies at 09:30 and the only live recovery window is roughly [09:00, 09:30) — where the slot and the real clock both satisfy `hour==9 and minute<45` anyway (ORB_QUIET 09:25-10:05 is belt-and-braces). Pinning would make the text claim a time the scan never ran at, and would drop the safe default if that freshness rule ever loosened. (#672, corrected 2026-09-20.)
                                }),
                            )
                except Exception as _vse:  # loud-ok: shadow-only — never touches the live gate
                    logger.debug(f"{ticker}: rt volume shadow skipped — {_vse}")
            if (
                rvol_info["baseline_n"] >= MIN_BASELINE_N_FOR_GATE
                and rvol_info["rvol_at_time"] < threshold
            ):
                detail = (
                    f"{anchor}_rvol={rvol_info['rvol_at_time']:.2f}x "
                    f"(today {rvol_info['today_cum_vol']:,} / "
                    f"baseline {rvol_info['baseline_mean']:,.0f} "
                    f"n={rvol_info['baseline_n']}) < {threshold}x"
                )
                reason = f"{reason_const}: {detail}"
                logger.info(f"Skip {ticker}: {detail} (gap={c['gap_pct']:.1f}%)")
                _log_filtered(c, reason, stage="rvol_gate")
                await log_audit_event(
                    audit_event,
                    f"{ticker} {phase_label} pace below normal",
                    f"{detail} | gap={c['gap_pct']:.1f}%",
                )
                continue

        # NOTE: pm-shares absolute-floor gate moved post-catalyst (R6 ship,
        # 2026-05-17) so we can carve out high-conviction names. The new
        # location is after catalyst classification — search for "R6 pm-shares".

        # Hard filter: EP cooldown — don't re-alert same ticker within 60 days,
        # UNLESS a fresh earnings catalyst is firing (HIMX 5/07 incident class:
        # ticker on cooldown from prior alert, but fresh earnings + qualifying
        # gap is structurally a new event — earnings are quarterly, the prior
        # alert was a different catalyst). Bypass requires both gap >= 15%
        # AND is_earnings_day to avoid bypassing on routine post-news bumps.
        if ticker in cooldown_tickers:
            cooldown_bypass = False
            if c["gap_pct"] >= 15.0:
                # Fail-soft direction (advisor alignment 2026-05-08): on
                # yfinance error, treat as earnings day → cooldown BYPASSED.
                # Defensive: rather over-allow on data outage than block a
                # real fresh-earnings EP.
                try:
                    earnings_match_cd, _ = await is_earnings_day(ticker, today)
                except Exception as _earn_err:
                    logger.warning("cooldown: is_earnings_day failed for %s - treating as earnings day (cooldown bypassed, fail-soft): %s", ticker, _earn_err)
                    earnings_match_cd = True
                if earnings_match_cd:
                    cooldown_bypass = True
                    await log_audit_event(
                        "ep_cooldown_bypassed_earnings",
                        f"{ticker}: cooldown bypassed — fresh earnings + gap {c['gap_pct']:.1f}%",
                        json.dumps({
                            "ticker": ticker,
                            "alert_date": today.isoformat(),
                            "gap_pct": c["gap_pct"],
                            "cooldown_days": EP_COOLDOWN_DAYS,
                        }),
                    )
            if not cooldown_bypass:
                # #170 SHADOW (telemetry-only, fail-open): if this suppressed
                # candidate looks like a RE-SETUP (hard gap, weeks since the
                # prior alert), record it — it is STILL suppressed live; this
                # only accrues the cohort for the realized-R review. Wrapped so
                # a shadow failure can never affect the suppression below.
                try:
                    _last = cooldown_last_alert.get(ticker)
                    _dsince = (today - _last).days if _last else None
                    if _is_cooldown_resetup(c["gap_pct"], _dsince):
                        await log_audit_event(
                            "cooldown_resetup_admit_shadow",
                            f"{ticker}: SHADOW re-setup — gap {c['gap_pct']:.1f}%, "
                            f"{_dsince}d since prior alert (suppressed by "
                            f"{EP_COOLDOWN_DAYS}d cooldown; #170)",
                            json.dumps({
                                "ticker": ticker, "alert_date": today.isoformat(),
                                "gap_pct": c["gap_pct"],
                                "days_since_prior_alert": _dsince,
                                "prev_close": c.get("prev_close"),
                            }),
                        )
                except Exception as _e:
                    logger.warning(f"#170 shadow emit failed for {ticker}: {_e}")
                reason = f"EP cooldown — alerted within last {EP_COOLDOWN_DAYS} days"
                logger.info(f"Skip {ticker}: {reason}")
                _log_filtered(c, reason, stage="cooldown")
                continue

        # Skip if already scored in an earlier scan run today
        if ticker in already_today:
            logger.debug(f"Skip {ticker}: already scored today")
            _log_filtered(c, "already scored earlier today", stage="duplicate")
            continue

        # Hard filter: extension — skip if already up 50%+ before today's gap
        close_5d_ago = extension_map.get(ticker)
        if close_5d_ago and close_5d_ago > 0 and c["prev_close"]:
            extension_pct = (c["prev_close"] - close_5d_ago) / close_5d_ago * 100
            if extension_pct >= MAX_EXTENSION_PCT:
                reason = f"already up {extension_pct:.0f}% in prior 5 days (extended)"
                logger.info(f"Skip {ticker}: {reason}")
                _log_filtered(c, reason, stage="extension")
                continue

        # Hard filter: pre-trade quality (ADV $1M, ATR%, market cap)
        # Single source of truth — same filters used by backtester and live tracker
        # #605: `metrics` deposits the COMPARED values (30d median $ADV / ATR% / mcap)
        # onto the candidate so the scan_log row carries the inputs, not just the verdict
        # — zero extra queries (check_filters already computed them).
        _qf_metrics: dict = {}
        passed, skip_reason = await check_filters(ticker, today, metrics=_qf_metrics)
        c["quality_adv_dollar"] = _qf_metrics.get("quality_adv_dollar")
        c["atr_pct"] = _qf_metrics.get("atr_pct")
        c["market_cap"] = _qf_metrics.get("market_cap")
        if not passed:
            reason = f"quality filter: {skip_reason}"
            logger.info(f"Skip {ticker}: pre-trade filter — {skip_reason}")
            _log_filtered(c, reason, stage="quality_filter")
            # OBSERVE LANE (operator-approved 2026-06-11, the MNTS case): a
            # sub-$500M mover that passed every gap/RVOL gate is the tiny-cap
            # fast-runner class — auto-trade stays EXCLUDED (this skip stands),
            # but it becomes VISIBLE: one audit row per ticker per day, read by
            # the morning briefing. Themes/9M/flag lanes already see these.
            if skip_reason and skip_reason.startswith(FILTER_MCAP_TOO_SMALL):
                global _tinycap_seen_date, _tinycap_seen
                if _tinycap_seen_date != today:
                    _tinycap_seen = set()
                    _tinycap_seen_date = today
                if ticker not in _tinycap_seen:
                    _tinycap_seen.add(ticker)
                    await log_audit_event(
                        "ep_tinycap_observed",
                        f"{ticker} gap={c.get('gap_pct') or 0:.1f}% — {skip_reason} (observe-only)",
                        json.dumps({"ticker": ticker, "gap_pct": c.get("gap_pct"),
                                    "rel_volume": c.get("rel_volume"),
                                    "price": c.get("price"),
                                    "skip_reason": skip_reason}, default=str),
                    )
                # #624 PAPER LANE (2026-10-10, operator 'Ok to recs'): a name turned away ONLY
                # by the market-cap floor (check_filters reads the cap LAST — volume pace,
                # cooldown, already-scored, extension, $1M ADV$ and ATR all passed) is graded
                # by the SAME code AFTER live grading finishes, detached (see the dispatch at
                # the end of this function). One append of a COPY — no gate, no log row.
                _lowcap_paper_candidates.append((dict(c), ticker, rel_volume))
            continue

        await _grade_admitted(c, ticker, rel_volume)

    results.sort(key=lambda r: r["ep_score"], reverse=True)

    # Batch-write scan log (fire and forget — never block results)
    asyncio.create_task(log_ep_scan_candidates(scan_log))

    # #533 Change 6 — catalyst-tier record batch write (fire and forget, fail-open).
    # Writes BOTH sides (raw LLM grade + the acting lattice verdict + live_side) to
    # mi_catalyst_tier_shadow so the live-vs-old comparison continues uninterrupted
    # across the 2026-08-22 flip; read only by the flip monitor, never by the scan.
    if _tier_shadow_inputs:
        try:
            from agents.market_intelligence.catalyst_tier_shadow import (
                record_catalyst_tier_shadow)
            asyncio.create_task(record_catalyst_tier_shadow(
                _tier_shadow_inputs, [c["ticker"] for c in candidates], today, now_et))
        except Exception as _tse:
            logger.warning(f"tier-shadow batch dispatch failed — {_tse}")

    # #533 separation — both-sides score record batch write (fire and forget,
    # fail-open; mi_ep_score_shadow is read by NO grading / entry / sizing /
    # safeguard path — comparison telemetry only, the operator's "keep
    # tracking existing" condition).
    if _score_shadow_inputs:
        try:
            from agents.market_intelligence.ep_score_shadow import record_ep_score_shadow
            asyncio.create_task(record_ep_score_shadow(_score_shadow_inputs, today, now_et))
        except Exception as _sse:
            logger.warning(f"score-shadow batch dispatch failed — {_sse}")

    # Shortlist pre-score counterfactual batch write (fire and forget, fail-open;
    # mi_ep_shortlist_shadow is read by NO grading / entry / sizing / ordering /
    # safeguard path — raw inputs + both orderings per candidate per tick, see
    # ep_shortlist_shadow.py). Rows were snapshotted AT THE SORT (pre ADV
    # backfill / rt-volume mutation) so the record is what the ordering ACTED on.
    if _shortlist_shadow_rows:
        try:
            from agents.market_intelligence.ep_shortlist_shadow import (
                record_ep_shortlist_shadow)
            asyncio.create_task(record_ep_shortlist_shadow(
                _shortlist_shadow_rows, today, now_et))
        except Exception as _sle2:
            logger.warning(f"shortlist-shadow batch dispatch failed — {_sle2}")

    # Theme BELONGING batch write (fire and forget, fail-open; mi_ep_theme_belonging_shadow
    # is read by NO grading / entry / sizing / safeguard path — the list-vs-belonging
    # evidence per scored name per day, see ep_theme_belonging.py).
    if _belonging_shadow_inputs:
        try:
            from agents.market_intelligence.ep_theme_belonging import (
                record_ep_theme_belonging_shadow)
            asyncio.create_task(record_ep_theme_belonging_shadow(
                _belonging_shadow_inputs, today, now_et))
        except Exception as _bde:
            logger.warning(f"theme-belonging batch dispatch failed — {_bde}")

    # Summary log — always visible, even when no alerts fire. Helps verify the scan ran
    # and diagnose why candidates were filtered out.
    high = [r for r in results if r["score_tier"] == "HIGH"]
    moderate = [r for r in results if r["score_tier"] == "MODERATE"]
    _bl_shortlisted = sum(1 for _r in _belonging.values() if _r.shortlist and not _r.listed)
    _bl_fit = sum(1 for _r in _belonging.values() if _r.reason == "fit")
    _bl_fit_calls = (f", fit calls {_fit_budget.calls} in {_fit_budget.seconds * 1000:.0f}ms "
                     f"({_fit_budget.confirmed} confirmed, {_fit_budget.rejected} rejected, "
                     f"{_fit_budget.unjudged} unjudged)" if _fit_budget is not None else "")
    logger.info(
        f"EP scan complete: {len(candidates)} gap candidates → {len(results)} scored "
        f"({len(high)} HIGH, {len(moderate)} MODERATE) | "
        f"regime={regime_label} threshold={ep_threshold} | "
        f"theme belonging: {len(_belonging)} read, {_bl_shortlisted} shortlisted (unlisted), "
        f"{_bl_fit} belong by fit, scored in {_belonging_score_ms:.0f}ms{_bl_fit_calls}"
        + (f", baskets {'cached' if _belonging_ctx.cached else f'{_belonging_ctx.prep_ms:.0f}ms'}"
           if _belonging_ctx is not None else ", baskets unavailable")
    )

    # ── North Star C1 (2026-05-30): catalyst-TYPE classification (ADVISORY) ──
    # Fire-identity signal (Pradeep hierarchy: theme > policy > shortage >
    # operational). Runs AFTER the candidate loop + per-candidate
    # insert/gating/alert-decision (all byte-identical + unblocked — DECOUPLED
    # from the `quality` gating call). Concurrent (semaphore-capped inside the
    # classifier) → ~one Haiku round-trip total, not per-candidate, before the
    # caller sends alerts → catalyst_type surfaces on the alert. Uses the SAME
    # day-of inputs (catalyst summary + claude_analysis) the historical backfill
    # used → backfill↔live input parity (feedback_backfill_llm_label_lookahead).
    # FAIL-OPEN: any error leaves catalyst_type NULL; NEVER blocks/breaks alerts.
    #
    # ── #663 (2026-10-03): the result SHAPE must not depend on anything in the block below. ──
    # d747f414 moved `r["setup_class"] = ...` outside the classifier's try so an EXCEPTION
    # could not drop the key. It still vanished in CI on 2026-09-14, and the log shows why:
    # the FIRST scan's post-scan block died with an empty-message error — `str(TimeoutError())`
    # is '' — i.e. the wait_for ceiling fired (a live yfinance call inside
    # compute_setup_class_fields stalled on a fresh runner). wait_for CANCELS the gather;
    # CancelledError is a BaseException, so every `except Exception` in _judge_shadow /
    # _classify_type is bypassed and the assignments after them never run. Seeding the three
    # advisory keys HERE — synchronous, BEFORE the try, before any await or import that could
    # fail — makes a timed-out scan, a failed scan and a completed scan the same shape (key
    # present; None until a classifier completes). VALUES are untouched: a completed
    # classifier overwrites with exactly what it did before, and every reader is `.get`
    # (ep_detector :798 render, live_fill_counterfactuals :832), so None and absent were
    # already indistinguishable downstream — no grade, tier, entry or row changes. The timeout
    # path is RED-proved in tests/test_663_ep_scan_result_shape.py, and the same file's AST gate
    # fails if a result key is ever again written only inside a try or a cancellable coroutine
    # without a seed out here.
    for _r in high + moderate:
        _r.setdefault("setup_class", None)
        _r.setdefault("catalyst_type", None)
        _r.setdefault("catalyst_type_rationale", None)
    # #624 paper lane: bound BEFORE the try so the lane dispatch below can tell "the judge block
    # never got as far as defining its closure" (None → the lane keeps its floor tiers, exactly
    # what live keeps when this block fails) from a real judge. Both are rebound in the try.
    _judge_shadow = None
    _judge_authority = False
    try:
        from agents.market_intelligence.catalyst_type_classifier import classify_catalyst_type
        from agents.market_intelligence.db import (
            update_ep_alert_advisory, update_ep_alert_judge_result,
            update_ep_alert_setup_class,
            get_holistic_judge_enabled,
        )
        from agents.market_intelligence.ep_grade_judge import (
            assemble_judge_inputs, grade_holistic,
        )
        from agents.market_intelligence.catalyst_materiality import (
            extract_deal_value, rule_materiality,
        )

        # W2c (#243 / ADR 0011): read the authority toggle ONCE per scan (not per
        # candidate). OFF → judge stays pure shadow (byte-identical to W1). ON → the judge
        # tier OVERWRITES the authoritative score_tier (drives alert/entry); the floor tier
        # is preserved as baseline_floor_tier. FAIL-CLOSED inside the helper (error → floor).
        _judge_authority = await get_holistic_judge_enabled()

        async def _judge_shadow(r: dict, lane=None) -> None:
            # `lane` (#624 paper lane, 2026-10-10): None on the live path (byte-identical).
            # The lane calls THIS judge on its own graded names after live grading has
            # finished; with a lane, the setup-class write and the judge-result write go to
            # the LANE'S table, the call is billed as 'lowcap_paper_lane_judge', and the
            # live-book telemetry (theme-gap feed, divergence check, decision trace, axis
            # shadows) is skipped — the same verdict, authority and tier resolution acts.
            # Holistic Grade Judge (#240 / ADR 0011) — Wave 1 SHADOW: records the
            # judge's bidirectional verdict (judge_tier/direction/rationale) alongside
            # the floor's baseline_floor_tier; drives NOTHING. FAIL-OPEN: a None verdict
            # leaves the columns NULL + emits ep_grade_decision with judge_outcome='null'
            # (counted, via _emit_grade_decision) — never breaks the scan. Runs in the same
            # bounded gather as catalyst_type but on its OWN
            # _JUDGE_SEMAPHORE — the larger 6000-char judge call stays concurrent with,
            # rather than starving, the catalyst grader/fire panel under the 9:45 cutoff.
            floor_tier = r.get("baseline_floor_tier")
            # ── C1 setup-class classifier (#332, ADR 0028) — OWN try/except: P0 VISIBILITY
            # ONLY (THE LINE: zero grade mutation, no salience weights, no composite/tier
            # change — that's P1/P2/P3, each its own future operator-gated flip). Computed
            # FIRST (before the judge payload is assembled below) so the tag rides the SAME
            # grading pass's judge DecisionContext from day one (ADR 0028 §2). A classify
            # failure must NEVER block judge grading or the axis shadows further down — hence
            # its own isolated try/except rather than sharing the outer one.
            _setup_class: "str | None" = None
            try:
                from agents.market_intelligence.setup_class_classifier import (
                    classify_setup_class, compute_setup_class_fields,
                )
                _sc_pool = await get_pool()
                async with _sc_pool.acquire() as _sc_conn:
                    _sc_fields = await compute_setup_class_fields(_sc_conn, r)
                _setup_class = classify_setup_class(_sc_fields)
                if lane is None:
                    await update_ep_alert_setup_class(r["ticker"], r["alert_date"], _setup_class)
            except Exception as _sce:
                logger.warning(f"setup-class classify failed for {r.get('ticker')}: {_sce}")
            # SET UNCONDITIONALLY, OUTSIDE the try — display-only, mirrors catalyst_type /
            # judge_rationale. Assigning it INSIDE meant a classify failure changed the result
            # dict's SHAPE (key absent) rather than its VALUE (key None), so two scans of the
            # same inputs could differ by a key's existence. That made #624's lane-on/off
            # BYTE-IDENTITY assertion fail in CI on 2026-09-14 for a reason that had nothing to
            # do with the lowcap lane. Every reader already uses r.get("setup_class")
            # (e.g. :711), so absent and None are indistinguishable downstream — this changes
            # the shape's determinism, never a value, a grade or a trade.
            r["setup_class"] = _setup_class
            try:
                # W4 (#245): feed the judge the DETERMINISTIC deal-size÷market-cap
                # materiality tier — the exact ratio an LLM can't compute reliably
                # (RUM $270M @ $2.5B = material). rule_materiality ONLY: the judge's own
                # call owns the soft/abstain materiality (it outputs materiality_tier over
                # the same grounded_text+cap), so we deliberately do NOT invoke
                # assess_materiality's Sonnet leg here — that'd be a redundant 2nd hot-path
                # LLM call the judge would just reproduce. Not a single-source violation:
                # the deterministic rule is the shared function; the LLM leg is subsumed
                # into the one judge by design. None ratio → judge decides materiality.
                try:
                    _mc = float(r.get("market_cap")) if r.get("market_cap") is not None else None
                except (TypeError, ValueError):
                    _mc = None
                _rule_mat = rule_materiality(
                    extract_deal_value(f"{r.get('catalyst') or ''} {r.get('claude_analysis') or ''}"),
                    _mc,
                )
                payload = assemble_judge_inputs(
                    r, grounded_text=r.get("grounded_text"),
                    market_cap=_mc, sector=r.get("sector"),
                    materiality_tier=_rule_mat,
                    # THE MISSING ARGUMENT (2026-09-01). This call omitted has_direct_source
                    # from the day it was written, so the payload took the parameter default
                    # None on EVERY grade — and `_build_judge_prompt`'s `_b()` renders falsy as
                    # a definitive "no". The 09-01 monthly review measured it: 97 of 99
                    # assessable rows HAD a direct source while the judge was told there was
                    # none, and the rubric treats a "no" as grounds to prefer the floor tier.
                    # Everything else was already built — corpus_provenance computes it, the
                    # cache preserves it across re-grades, the prompt has a slot for it. One
                    # argument was missing at one call site.
                    # ⚠ BUG FIX, not a criteria change (the max_tokens fix in ep_grade_judge.py
                    # set this precedent explicitly): the rubric, the tool schema and the
                    # normalizer are untouched — the judge simply stops being told something
                    # untrue. It WILL move live grades; that is the point, and it is why this
                    # shipped on the operator's word rather than as a tidy-up.
                    has_direct_source=r.get("has_direct_source"),
                    # Same omission, found by tests/test_judge_payload_completeness.py the hour
                    # the guard was written. Tri-state: None = we never checked (not an
                    # earnings day), which renders "not checked" rather than a false "no".
                    revenue_stage=r.get("revenue_stage"),
                    active_narratives=_narrative_cohorts,
                    setup_class=_setup_class,
                    # #233 (operator-signed 2026-08-27) — Perplexity's independent grade.
                    # Rendered to the judge ONLY when it disagrees with the grader's label;
                    # agreement carries no measured information.
                    second_opinion=r.get("gemini_validation"),
                )
                if lane is None:
                    verdict = await grade_holistic(
                        _get_claude(), payload,
                        # THE LIVE grade path — the one caller entitled to this bucket. Passed
                        # explicitly since 2026-08-02 (the default was removed); same string, so
                        # attribution is byte-identical to every historical row.
                        log_caller="ep_grade_judge",
                        # 15→25s with the 2026-06-10 JUDGE_MODEL=OPUS flip — Opus
                        # is slower; the eval's only ERR row was an Opus timeout.
                        # A tight ceiling converts model quality into fail-open.
                        semaphore=_JUDGE_SEMAPHORE, timeout=25,
                    )
                else:
                    # #624 paper lane: the SAME judge call, billed to its own bucket so the live
                    # judge's spend line stays the live judge's.
                    verdict = await grade_holistic(
                        _get_claude(), payload,
                        log_caller="lowcap_paper_lane_judge",
                        # its OWN slot — a lane judge call can never hold one of the live
                        # judge's three (10-10 review)
                        semaphore=_LANE_JUDGE_SEMAPHORE, timeout=25,
                    )
                # W2c (#243): LOAD-BEARING override — only when the toggle is ON. The judge
                # tier overwrites the authoritative score_tier (the field the caller reads for
                # alert+entry, and downstream reads from the DB row). 'none' → suppression
                # (score_tier != HIGH → no alert, no ORB entry); promote MODERATE→HIGH → flows
                # into the ORB path exactly as a floor-HIGH. baseline_floor_tier is preserved
                # as the counterfactual. A None verdict FAILS OPEN to the floor (authority
                # 'fallback', floor tier kept). Toggle OFF → none of this runs (byte-identical).
                # #692b (operator 2026-10-03): on a name the M&A filter RELEASED on price, the
                # judge's own 'mna' read is replaced by the grader's merit grade.
                verdict = _judge_grade_after_release(verdict, r)
                new_tier, authority, do_override = _resolve_grade_authority(
                    _judge_authority, verdict, floor_tier)
                # ── M1-d composite authority (ADR 0024 §6) — DARK: default OFF, byte-
                # identical until the operator flips the DB toggle (mi_safeguard_state
                # 'composite_authority_enabled'; the read FAILS CLOSED — missing row or
                # any error → False). #335 (2026-09-19) retired the theme axis and
                # extracted this step into `_apply_composite_authority` (module-level,
                # near `_resolve_grade_authority`) so the empty-registry no-op is unit-
                # tested independent of the scan loop — see its docstring. With
                # `_COMPOSITE_AXIS_CREDIT_SOURCES` empty (today), this is a no-op and the
                # composer is never reached. The composed values (once #331 registers an
                # axis) flow through the SAME atomic update_ep_alert_judge_result below —
                # no new write path.
                new_tier, authority, do_override = await _apply_composite_authority(
                    r, new_tier, authority, do_override)
                if verdict is not None or do_override:
                    v = verdict or {}
                    # ONE atomic UPDATE (#247): judge_* columns + the conditional
                    # score_tier/authority override land in the same statement —
                    # no partial-write window. DB FIRST, then mutate the
                    # in-memory result — a failed write leaves BOTH on the floor
                    # tier (the caller reads r, the entry job reads the row —
                    # they must agree).
                    try:
                        await (update_ep_alert_judge_result if lane is None
                               else lane.update_judge_result)(
                            r["ticker"], r["alert_date"],
                            judge_tier=v.get("tier"),
                            judge_direction=v.get("direction_vs_floor"),
                            judge_rationale=v.get("rationale"),
                            judge_materiality_tier=v.get("materiality_tier"),
                            # The judge's own catalyst read. It never overwrites
                            # catalyst_quality — but it is what the judge weighed to reach
                            # the tier it set, so it is an ACTING input, not a discarded
                            # opinion. Persisted 2026-08-27 so /why can render it.
                            judge_grade=v.get("grade"),
                            judge_grade_reason=v.get("grade_reason"),
                            judge_tier_reason=v.get("tier_reason"),
                            fire_axes=v.get("fire_axes"),
                            score_tier=new_tier if do_override else None,
                            grade_engine_authority=authority if do_override else None,
                            rubric_version=RUBRIC_VERSION if verdict is not None else None,
                        )
                    except Exception as _we:
                        # A failed judge write is the one fail-open path the DB
                        # decision trace can't show — make it COUNTED (#173
                        # silent-failure class): audit row (log_audit_event never
                        # raises) + revert to the floor in memory so r and the
                        # row agree (both floor). The delta digest stays empty,
                        # but /audit + weekly review see judge_write_failed.
                        logger.error(
                            f"judge result write failed for {r.get('ticker')}: {_we}")
                        do_override = False
                        await log_audit_event(
                            "judge_write_failed",
                            f"{r['ticker']} {r['alert_date']}: {type(_we).__name__}: {_we}",
                        )
                    else:
                        if verdict is not None:
                            # #249: the judge's fire_axes IS the fire signal —
                            # mutate r AFTER the write succeeds (DB-first), so
                            # the Telegram alert never renders axes the row lacks.
                            r["fire_axes"] = v.get("fire_axes")
                            # #329-trace (display-only): surface the JUDGE's own
                            # rationale + materiality on the alert. Same DB-first
                            # discipline as fire_axes — only after the write, so
                            # the alert never shows a "why" the row lacks. The
                            # alert italic leads with judge_rationale when the
                            # judge is authoritative (it was showing the FLOOR's
                            # analysis under an authoritative judge — same
                            # coherence gap as #319).
                            r["judge_rationale"] = v.get("rationale")
                            r["judge_materiality_tier"] = v.get("materiality_tier")
                            # DISPLAY-ONLY (2026-08-27, OKTA alert-coherence fix), same
                            # DB-first discipline as the two lines above. NEITHER value is
                            # authoritative: `direction_vs_floor` is raw model output that
                            # _normalize_verdict checks for ENUM MEMBERSHIP ONLY — never for
                            # agreement with tier-vs-floor_tier — and `grade` is the judge's
                            # catalyst-grade opinion, which is not written to the alert row
                            # by update_ep_alert_judge_result and therefore never acts. They
                            # are surfaced so the alert can LABEL them as the view that did
                            # not carry, instead of letting the judge's prose read as the
                            # outcome (OKTA 2026-08-27: prose said "demoted from gamechanger"
                            # while the tier held at HIGH and the floor grade stayed
                            # game_changer). Nothing downstream reads either key.
                            r["judge_direction"] = v.get("direction_vs_floor")
                            r["judge_grade"] = v.get("grade")
                            r["judge_grade_reason"] = v.get("grade_reason")
                            r["judge_tier_reason"] = v.get("tier_reason")
                            # ── #322 judge → narrative-radar feed ──────────────────
                            # The judge lit fire_axes theme/narrative on a ticker
                            # NEITHER lane tracks (the JBL AI-infra class) — write a
                            # surface-only mi_theme_candidates_shadow candidate
                            # (source='judge_inferred') so the gap accrues into the
                            # narrative radar instead of living only in prose the
                            # alert discards (judge_theme_gap.py has the full
                            # mechanism + the anti-circularity walls). OWN
                            # try/except: a feed failure must never disturb the
                            # judge write or the alert path (SHADOW invariant).
                            if lane is None:
                                try:
                                    from agents.market_intelligence.judge_theme_gap import (
                                        feed_judge_theme_gap,
                                    )
                                    _jtg_pool = await get_pool()
                                    async with _jtg_pool.acquire() as _jtg_conn:
                                        await feed_judge_theme_gap(
                                            _jtg_conn, r["ticker"], r["alert_date"],
                                            sector=r.get("sector"),
                                            fire_axes=v.get("fire_axes"),
                                            in_active_theme=bool(r.get("in_active_theme")),
                                            in_narrative_cohort=bool(r.get("in_narrative_cohort")),
                                            rationale=v.get("rationale"),
                                        )
                                except Exception as _jtge:
                                    logger.warning(
                                        f"judge theme-gap feed failed for {r.get('ticker')}: {_jtge}")
                            # ── #301 ensemble-divergence SHADOW ─────────────────────
                            # ZERO AUTHORITY (THE LINE): fire-and-forget 2nd-model
                            # (Sonnet) independent grade on the primary judge's
                            # HIGH-tier verdict, for operator visibility only — never
                            # touches r/score_tier/the alert. Placed HERE, strictly
                            # AFTER the DB-first write above succeeded (v.get('tier')
                            # is the SETTLED primary verdict), so it can only ever run
                            # once the primary path has fully completed. Gated on the
                            # once-per-ticker-per-day dedupe guard (the EP scan re-runs
                            # every 5 min; without it a HIGH alert re-fires the 2nd-
                            # model call on every tick, ~36x/day instead of the
                            # designed ~2-5/day). Dedupe key uses `today` (NOT
                            # r["alert_date"]) deliberately — _audit_dedupe_check shares
                            # ONE module-level set that CLEARS whenever its scan_date arg
                            # differs from the previous call's, regardless of event name;
                            # the sibling theme_axis_shadow_adjusted guard just below
                            # keys off `today` too, so matching it here is what keeps the
                            # two guards from clearing each other's state (r["alert_date"]
                            # == today for every candidate today, but `today` is the
                            # guaranteed-matching key, not an assumption about `r`).
                            # launch_divergence_check schedules a background asyncio.Task
                            # and returns immediately — it is NEVER awaited, so a slow/
                            # failed/timed-out 2nd-model call cannot add latency here or
                            # anywhere downstream.
                            # #650: widened from HIGH-only. A DEMOTION (_is_judge_demotion:
                            # the judge's tier landing strictly below floor_tier — HIGH→
                            # MODERATE, HIGH→none, MODERATE→none) is the judge deciding a
                            # name is NOT tradeable, i.e. exactly the decision that silently
                            # removes a candidate — #485's feasibility read found 17 of
                            # these since 07-27 with zero second-model reads (0/17), vs
                            # 97/97 coverage on HIGH. Same trigger, same dedupe key/guard,
                            # same call — a demotion is just a second population that now
                            # satisfies the same `if`, not a new code path.
                            if lane is None and (
                                v.get("tier") == "HIGH"
                                or _is_judge_demotion(v.get("tier"), floor_tier)
                            ) and _audit_dedupe_check(
                                r["ticker"], today, "judge_divergence_check"
                            ):
                                try:
                                    from agents.market_intelligence.judge_divergence import (
                                        launch_divergence_check,
                                    )
                                    launch_divergence_check(
                                        r["ticker"], r["alert_date"], payload, v,
                                    )
                                except Exception as _jde:
                                    logger.warning(
                                        f"judge divergence launch failed for {r.get('ticker')}: {_jde}")
                if do_override:
                    r["score_tier"] = new_tier
                    r["grade_engine_authority"] = authority
                if lane is not None:
                    # #624 paper lane: the settled tier is all the lane needs; the decision
                    # trace and the axis shadows below are LIVE-book telemetry.
                    return
                # Comprehensive decision trace (W2a #243, OPERATOR REQUIREMENT). ONE
                # ep_grade_decision per graded candidate — verdict, hold, OR null — so a
                # grade is never a black box: review/debug/tune read this. judge_outcome
                # makes the silent-degradation case ('null': timeout/malformed → fail-open
                # to floor) explicit + COUNTED. authority='floor' while the toggle is OFF.
                await _emit_grade_decision(r, floor_tier, verdict)
                # ── Large-cap rel_volume floor SHADOW (data_gated_reviews.yaml
                # `large_cap_relvol_floor_shadow_evidence`) ─────────────────────────────
                # Placed HERE (right after the override settles + _emit_grade_decision, same
                # "final settled tier" placement rule as the theme/structure axis shadows
                # below) but BEFORE them and OUTSIDE their shared `if HIGH/MODERATE` block —
                # deliberately decoupled so a failure in either sibling shadow can never
                # suppress this one. Self-contained top-level function (defined above
                # run_ep_scan, unit-testable in isolation); internally re-checks
                # score_tier=='HIGH'/the env flag/ADV$/rel_volume, so it's safe to call
                # unconditionally here. NEVER mutates r/score_tier (THE LINE) — writes ONE
                # audit row, never raises (wrapped internally + never touches the alert path).
                await _emit_large_cap_relvol_floor_shadow(r, now_et)
                # ── Theme-axis SHADOW (#329 STEP-0) ───────────────────────────────────
                # Log the as-of theme heat + deterministic structural attribution for each
                # scored EP HIGH+MODERATE — telemetry the live judge is blind to (theme
                # stage/score), so DATA can size the theme weighting before the #335
                # load-bearing flip. Placed AFTER the override settles (2901-2903) +
                # _emit_grade_decision so we read the FINAL authoritative score_tier, not
                # the pre-override value. SHADOW: own conn, read-only on r, writes only
                # mi_theme_axis_shadow, never raises (the writer swallows to an audit event).
                # Gate = final settled tier in (HIGH, MODERATE) — S1 of the coverage loop
                # (docs/analysis/ep_theme_coverage_loop_design_2026-07-13.md §6). Widened
                # from HIGH-only 2026-07-13: this COMPLETES ADR 0015's signed "accrue incl.
                # sub-HIGH tiers" rollout intent (design C3 — the deployed gate had never
                # matched the ADR), and starts accruing the exact MODERATE population the
                # DARK M1-d credit acts on. Both shadow writers below are tier-agnostic
                # (they log whatever grade they're handed) and NEVER mutate r/score_tier —
                # they write only mi_theme_axis_shadow + mi_audit_log (THE LINE holds; the
                # once/ticker/day dedupe guards still apply: STEP-0 via its
                # (ticker, alert_date) upsert, the credit shadow via _audit_dedupe_check).
                if r.get("score_tier") in ("HIGH", "MODERATE"):
                    from agents.market_intelligence.theme_axis_shadow import (
                        log_theme_axis_shadow,
                    )
                    _pool = await get_pool()
                    async with _pool.acquire() as _tas_conn:
                        await log_theme_axis_shadow(_tas_conn, r)
                    # ── ADR 0015 (#328) theme-axis CREDIT shadow ───────────────────────
                    # SHADOW ONLY, distinct from the STEP-0 structural-attribution shadow
                    # just above: computes theme_axis_credit() (the operator-signed
                    # stage->credit table) against the SAME cached rubric result + as-of
                    # membership, and logs 'theme_axis_shadow_adjusted' when informative.
                    # Read-only on r, writes only mi_audit_log, NEVER mutates the live
                    # label/tier (THE LINE — the flip to load-bearing is a separate
                    # CHANGE_PROCESS gate, never on agent authority). Same gate/placement
                    # as the STEP-0 shadow — final settled tier, low blast radius.
                    # 7/4 review: once/ticker/day like the sibling shadows —
                    # _judge_shadow re-runs per 5-min tick; without this guard the
                    # credit shadow re-paid the rubric recompute AND wrote ~36
                    # duplicate audit rows/day into the very telemetry #368 counts.
                    if _audit_dedupe_check(r["ticker"], today, "theme_axis_shadow_adjusted"):
                        from agents.market_intelligence.catalyst_rubric_runtime import (
                            log_theme_axis_adjusted_shadow,
                        )
                        await log_theme_axis_adjusted_shadow(r)
                    # ── Structure-axis SHADOW (#330, ADR 0016) ─────────────────────────
                    # Sibling of the #329 theme-axis shadow just above — same gate/placement
                    # (final settled tier, low blast radius) and same wiring shape: there is
                    # no separate scheduler.py job for this (mirrors theme_axis_shadow.py
                    # exactly — neither rides a dedicated cron entry; both ride the existing
                    # `ep_scan` job via this call site inside _judge_shadow). Own upsert-
                    # guarded table (mi_structure_axis_shadow, UNIQUE (ticker, alert_date)) —
                    # no additional dedupe guard needed, unlike the audit-log-only credit
                    # shadow above. SHADOW ONLY: reads mi_daily_closes (read-only), writes
                    # only mi_structure_axis_shadow + mi_audit_log, NEVER mutates
                    # r/score_tier (THE LINE).
                    from agents.market_intelligence.structure_axis_shadow import (
                        log_structure_axis_shadow,
                    )
                    async with _pool.acquire() as _sas_conn:
                        await log_structure_axis_shadow(_sas_conn, r)
            except Exception as _je:
                logger.warning(f"judge shadow failed for {r.get('ticker')}: {_je}")

        async def _classify_type(r: dict) -> None:
            # Seed both advisory keys BEFORE the try (2026-09-14, same defect class as
            # setup_class above): assigning them only on success meant a classify failure
            # dropped the keys entirely, so two scans of identical inputs could differ by a
            # key's existence. Every reader uses .get, so absent and None are identical
            # downstream — this fixes shape determinism, never a value, grade or trade.
            # PROVEN 2026-09-19 (#663): the #624 admit fixture's own stub for
            # classify_catalyst_type unconditionally re-patches it to a happy-path mock, so a
            # caller-supplied raising patch set beforehand was silently clobbered — the exact
            # reason this was UNPROVEN at d747f414 (the classifier ran zero times). Fixed by
            # threading `catalyst_type_raises` through `_run_scan_once`; RED-proven by
            # test_a_catalyst_type_classify_failure_keeps_the_key_present_as_none (remove the
            # two setdefaults below and exactly that one test fails).
            r.setdefault("catalyst_type", None)
            r.setdefault("catalyst_type_rationale", None)
            try:
                res = await classify_catalyst_type(
                    r["ticker"], r.get("catalyst"), r.get("claude_analysis"),
                    sector=(r.get("sector") or None),
                )
                _ct, _ctr = res.get("catalyst_type"), res.get("rationale")
                # Fire-panel refine RETIRED 2026-06-10 (#249) — the judge's
                # verdict fire_axes (persisted in _judge_shadow) is the fire
                # signal; catalyst_type stays a pure advisory label here.
                r["catalyst_type"], r["catalyst_type_rationale"] = _ct, _ctr
                await update_ep_alert_advisory(r["ticker"], r["alert_date"], _ct, _ctr)
            except Exception as _te:
                logger.warning(f"catalyst_type classify failed for {r.get('ticker')}: {_te}")

        _alerted = high + moderate
        if _alerted:
            # (#663: the three advisory keys were seeded BEFORE this try — see the block's head.
            # Nothing below may be the only writer of a result key.)
            # Bounded: this advisory signal must NEVER delay the latency-sensitive
            # HIGH alert (9:45 ORB cutoff). wait_for cancels stragglers on timeout;
            # classifications that already completed keep their values (fail-open
            # on latency, not just on exception). Outer except handles TimeoutError.
            # W2c (#243): when the judge is LOAD-BEARING (toggle ON) its grade override +
            # ep_grade_decision log are correctness-critical — a straggler cancelled at the
            # 25s shadow ceiling would silently drop the override (keeps floor) AND its
            # decision row (logging hole on heavy mornings). So give the gather room
            # (≈4 _JUDGE_SEMAPHORE(3) waves × the 25s judge timeout, 2026-06-10
            # Opus flip) when ON; keep the tight latency guard for the
            # advisory-only catalyst_type when OFF. Still well inside the
            # 5-min ORB scan cadence.
            _post_loop_timeout = (_POST_SCAN_CEILING_AUTHORITY_S if _judge_authority
                                  else _POST_SCAN_CEILING_SHADOW_S)
            await asyncio.wait_for(
                asyncio.gather(
                    *[_classify_type(r) for r in _alerted],
                    *[_judge_shadow(r) for r in _alerted],  # #240 — concurrent
                ),
                timeout=_post_loop_timeout,
            )
    except Exception as _e:
        logger.warning(f"catalyst_type post-scan block failed (non-critical): {_e}")

    # #149 shadow RETIRED 2026-07-02 (#400b). The #321 LIVE recovery (the
    # q_rev_yoy_missing rescue in the gate block above) supersedes it: post-fix
    # the shadow only re-fetched the same yfinance answer for names the rescue
    # had already decided — rescue-None dupes (CHTR 6/29: the same stay_down
    # logged every 5-min tick for hours) and in-ORB-window skips that stay
    # conservative BY DESIGN (the latency guard). History lives in the
    # catalyst_q_rev_yoy_shadow_recovered audit rows (last emitted 2026-07-02).

    # ── #498 TQS Stage 1 — tape-quality SHADOW annotation ─────────────────────────────────
    # (docs/design/tape_quality_score.md §4 Stage 1, operator-AUTHORIZED 2026-07-21 —
    # TELEMETRY-ONLY.) Placed as the LAST post-scan block, architecturally DOWNSTREAM of
    # every decision path: the floor score/tier (candidate loop), the judge override, the
    # composite authority, and _emit_grade_decision (post-loop block above) have ALL fully
    # settled before this runs — TQS cannot reach the grade, the entry, or sizing by
    # construction (THE LINE; the Stage-4 gate/demote decision is operator-only, never here).
    # It reads mi_daily_closes (strictly PRE-alert bars — no lookahead) and writes ONLY the
    # mi_ep_alerts tape_* columns + the display-only r['tape_quality'] key (rendered by
    # send_ep_alert; nothing in grading/entry reads it). UNIVERSAL — every scored alert row,
    # all tiers (wide-and-loose is bad across ALL EP charts, not just #331's fades cohort).
    # Bounded + fail-open: pure DB reads + arithmetic (no LLM) under a hard wait_for ceiling,
    # so a DB stall can't delay the latency-sensitive HIGH alerts the caller sends next; any
    # failure/timeout leaves tape columns NULL and the alert renders without a TAPE line.
    try:
        from agents.market_intelligence.tape_quality import annotate_ep_alerts_tape_quality
        await asyncio.wait_for(annotate_ep_alerts_tape_quality(results), timeout=20)
    except Exception as _tqe:
        logger.warning(f"tape-quality annotation failed (non-critical): {_tqe}")

    # ── #624 SMALL-CAP PAPER LANE — dispatch (2026-10-10, operator "Ok to recs") ────────────
    # LAST, after every live decision of this tick has settled (grading, judge, tape): the names
    # the loop turned away ONLY on the $500M floor are graded by the SAME `_grade_admitted` and
    # `_judge_shadow`, in a DETACHED task (strong ref in _WATCHDOG_BG_TASKS) — the scan never
    # awaits it, so the ORB-window tick is not slowed. The lane writes its OWN table and orders
    # only through its own PAPER-only step (lowcap_paper_lane.py); nothing here touches
    # `results`, mi_ep_alerts or the live order step. Lazy import: ep_detector is
    # execution-loaded and the lane module must stay off that list. Fail-open, loudly.
    try:
        from agents.market_intelligence.lowcap_paper_lane import schedule_paper_lane_tick
        schedule_paper_lane_tick(
            _lowcap_paper_candidates, grade=_grade_admitted, judge=_judge_shadow,
            scan_row=_scan_row, today=today, now_et=now_et, regime_label=regime_label,
            judge_timeout_s=(_POST_SCAN_CEILING_AUTHORITY_S if _judge_authority
                             else _POST_SCAN_CEILING_SHADOW_S),
            bg_tasks=_WATCHDOG_BG_TASKS)
    except Exception as _ple:  # loud-ok: paper-only lane — the live scan never depends on it
        logger.warning(f"#624 paper lane dispatch failed (paper-only, non-fatal): {_ple}")

    return results
