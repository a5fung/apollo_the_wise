"""
Theme Intelligence Engine — Marios Stamatoudis methodology.

Key insight: themes emerge bottom-up from price action, not top-down from hypothesis.

Daily process:
1. Load existing active themes from DB (re-scored, not re-clustered)
2. Find top RS stocks NOT covered by active themes
3. Claude discovers new themes from uncovered stocks (with existing themes as context)
4. Merge: updated existing themes + new discoveries
5. Lifecycle: Nascent → Accelerating → Mainstream → Fading → Retired

Themes persist for weeks. They evolve as constituent stocks change.
A Fading theme retires after 5 consecutive fading days.
New sub-themes can always emerge from uncovered RS leaders.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import os
from datetime import date, timedelta
from dataclasses import dataclass, field, replace
from typing import Any, NamedTuple

import anthropic
from shared.llm_client import make_async_anthropic

# #246: the transient-failure handlers below do `isinstance(e, (anthropic.APIError, …))`.
# In some local/CI envs the `anthropic` module is stubbed/shadowed so `anthropic.APIError`
# is NOT a real class → `isinstance()` raises `TypeError: arg 2 must be a type`. Resolve the
# exception classes ONCE at import, keeping only actual types, so the guards can never
# TypeError (an empty tuple is a valid, always-False isinstance arg). Real anthropic →
# real classes (unchanged behaviour); stubbed anthropic → degrades to TimeoutError-only.
def _real_types(*candidates) -> tuple:
    return tuple(c for c in candidates if isinstance(c, type))

_THEME_TRANSIENT_EXC = _real_types(getattr(anthropic, "APIError", None), asyncio.TimeoutError)
_THEME_RATELIMIT_EXC = _real_types(getattr(anthropic, "RateLimitError", None))

# Reused across all Haiku calls in this module — avoids rebuilding the HTTP client per call.
_anthropic_client: anthropic.AsyncAnthropic | None = None

# Anthropic org limit is 50 requests/min. The nightly rescore fans out ~20 themes
# via asyncio.gather; at Semaphore(2) the theme pipeline still contends with
# _ensure_descriptions / _discover_new_themes / _assign_uncovered_to_themes at
# the 5 PM pull, and production still logs 20+ 429s per run. Serialise fully —
# validation is not latency-sensitive (the nightly pull has plenty of headroom)
# and a fully serial call rate of ~30 rpm leaves budget for the other callers.
_VALIDATION_SEMAPHORE = asyncio.Semaphore(1)


def _get_anthropic_client() -> anthropic.AsyncAnthropic:
    global _anthropic_client
    if _anthropic_client is None:
        _anthropic_client = make_async_anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
    return _anthropic_client

from agents.market_intelligence.ep_rubric import LANE2_MIN_EP_SCORE, model_prompt_score
from agents.market_intelligence.collector import (
    get_fmp_profile, search_news_perplexity, check_perplexity_health, et_today,
)
from agents.market_intelligence.constants import trimmed_mean
from agents.market_intelligence import market_adjusted_correlation as mac
from agents.market_intelligence import theme_correctness as tc   # imports only mac + numpy: no cycle
from agents.market_intelligence.db import (
    get_pool, get_rs_leaders, get_active_themes, get_rs_velocity, get_rs_turners,
    get_recent_rs_batch, add_theme_exclusion, get_all_theme_exclusions, log_audit_event,
    add_validation_cooldown, get_cooldown_set, get_globally_banned_tickers,
    get_operator_protected_set, get_ticker_breadth_above_sma20, breadth_above_sma20,
    add_merge_distinct_cooldown, get_merge_distinct_pairs,
    get_theme_subtheme_arm_enabled, get_theme_birth_gate_mode,
    get_theme_parent_pass_enabled, get_industries_for_tickers,
    get_seeded_assignment_tickers, latest_complete_score_date_sql,
    record_theme_rename, THEME_RENAME_MECHANISM_MASS_FLAG, THEME_RENAME_MECHANISM_ARM_B_MERGE,
    THEME_RENAME_MECHANISM_OPERATOR, get_operator_rename_edges, get_pending_theme_rename_requests,
    resolve_theme_rename_request, copy_theme_ecosystem,
    get_recent_rehome_judged_tickers, REHOME_JUDGED_EVENT,
    get_theme_weekly_seeds_enabled, get_rs_weekly_leaders,
)
# ADR 0025 (#274) — theme fragmentation controls, behind THEME_MERGE_ARM (default OFF).
# Arm A (dissolve-on-flagged-pair) + Arm B (thesis-coherence merge) both check
# merge_arm_enabled() at run time; with the toggle off every pass below is
# byte-identical to pre-ADR behavior.
from agents.market_intelligence.theme_merge_arm import (
    merge_arm_enabled, propose_merge_pairs, adjudicate_merge_pair,
    adjudicate_containment_pair,
    family_of, pair_key,
    MAX_MERGES_PER_NIGHT, MERGE_DISTINCT_COOLDOWN_DAYS,
)
from agents.market_intelligence.audit_events import (
    THEME_MEMBER_PRUNED_RS,
    THEME_PARENT_PASS_RAN, THEME_PARENT_PASS_LINKED, THEME_PARENT_PASS_DISTINCT,
    THEME_PARENT_PASS_INVERTED, THEME_PARENT_PASS_ERROR,
    THEME_RETIRED_SMALL_FADING, THEME_SMALL_FADING_RETIRE_ERROR,
    THEME_SECTOR_CAP_KEPT_DISTINCT, THEME_SECTOR_CAP_CHILD_UNDER_PARENT,
    THEME_MOVE_REJECTED_BY_DESCRIPTION,
    THEME_SMALL_FOLDED, THEME_SMALL_FOLD_RAN, THEME_SMALL_FOLD_ERROR,
    THEME_PASS1_5_OPERATOR_EXEMPT, THEME_PASS1_5_OPERATOR_EXEMPT_ERROR,
    THEME_SECTOR_FILTER_FLOOR_KEPT, THEME_SECTOR_FILTER_OPERATOR_EXEMPT, THEME_DISSOLVE_OPERATOR_EXEMPT,
    THEME_WEEKLY_SEEDS_ADMITTED, THEME_WEEKLY_SEEDS_DROPPED_THIN, THEME_WEEKLY_SEEDS_FAILED,
    THEME_WEEKLY_SEEDS_EXTRA_CALL,
)
from shared.llm_response import content_block_types, first_text, is_truncated, stop_reason
from shared.output_ceilings import max_tokens_for
from shared import llm_thinking

# Global ticker ban — fires when a ticker has been validation-removed from
# ≥ N distinct themes in the last D days. Closes the per-(theme, ticker)
# cooldown leak when a hallucinated name spreads across fragmented themes.
_GLOBAL_BAN_THRESHOLD = 3
_GLOBAL_BAN_LOOKBACK_DAYS = 30

# Theme breadth decay — force Fading when fewer than 40% of members trade
# above their 20-day SMA for 2 consecutive days. Lifecycle otherwise reacts
# to RS smoothed delta, which can lag member-level rollover.
_BREADTH_DECAY_THRESHOLD = 0.40

logger = logging.getLogger(__name__)

from shared.llm_models import (
    DESCRIPTION_MODEL, THEME_ADVISOR_MODEL, THEME_MODEL,
)

# ── Shared prompt/audit string contracts ─────────────────────────────────────
# Fund/ETF description rule (BOT 2026-06-09 class) — ONE copy, interpolated into BOTH
# description-generation prompts (here + scheduler's nightly pull); both feed
# mi_ticker_overrides, so the rule must not drift between them.
FUND_EXPOSURE_PROMPT_RULE = (
    "For funds/ETFs/closed-end vehicles, describe the underlying EXPOSURE (what it "
    "invests in), not the fund mechanics — e.g. a fund buying robotics companies is "
    "'Robotics & embodied-AI exposure fund', NOT 'investment management'. The exposure "
    "is what moves the price and what themes group on."
)

# Validation audit-summary formats — shared by the EMIT sites and the #214
# inheritance-guard MATCHER (_mass_evicted_patterns). One string each, so a summary
# rewording can never silently kill the fail-open guard.
_REMOVAL_SUMMARY_FMT = "{tk} removed from '{theme}' by validation"
_MASS_REMOVAL_SUMMARY_FMT = (
    "'{theme}': validation flagged {n_flagged}/{n_members} members "
    "— name likely narrower than the cluster (#214)"
)
# #655 move paths: a stock a move path would admit but the description check refuses. Deliberately NOT
# the removal shape above — the #214 matcher's LIKE pattern must not count a refused cohort as an
# eviction of the target's name (the stock was never a member).
_MOVE_REJECTED_SUMMARY_FMT = "{tk} not moved into '{theme}' — description check refused it (#655)"

# Stop-words to ignore when comparing theme names for fuzzy exclusion matching
_THEME_NAME_STOP = {"and", "the", "of", "in", "for", "a", "an", "with", "by", "at", "&", "-"}


def _themes_are_related(name_a: str, name_b: str, threshold: float = 0.35) -> bool:
    """
    Return True if two theme names share enough significant words to be considered
    the same theme under a different name.

    Used for exclusion matching so that renaming "Data Center Infrastructure" to
    "AI Data Center & Cloud Infrastructure" does not bypass the exclusion for CAR.

    threshold=0.35: requires ~1 shared word out of 3 — intentionally low so that
    "Data Center Infrastructure" matches "Data Center AI & Cloud" even after a rename.
    """
    def _words(name: str) -> set[str]:
        return {
            w.lower() for w in re.split(r'[\s\-&,/()]+', name)
            if len(w) > 2 and w.lower() not in _THEME_NAME_STOP
        }

    words_a = _words(name_a)
    words_b = _words(name_b)
    if not words_a or not words_b:
        return False
    jaccard = len(words_a & words_b) / len(words_a | words_b)
    return jaccard >= threshold


def _get_excluded_tickers_for_theme(
    theme_name: str,
    all_exclusions: dict[str, set[str]] | None,
) -> set[str]:
    """
    Return the set of tickers excluded from a given theme (empty when there are no exclusions).
    Matches by exact name AND by fuzzy word-overlap, so exclusions survive renames.

    Example: CAR excluded from "Data Center Infrastructure" also blocks it from
    "AI Data Center & Cloud Infrastructure" (same theme, renamed by Claude).

    #601: the fuzzy net only covers REWORDINGS. A broadening #214 rename shares no
    word ('Oil Refining & Marketing' -> 'Energy Infrastructure' scores unrelated), so
    `all_exclusions` arrives from `db.get_all_theme_exclusions` already keyed under
    every name in each theme's persisted rename lineage — the exact-match arm below
    is what carries those.
    """
    result: set[str] = set()
    for exc_theme, exc_tickers in (all_exclusions or {}).items():
        if exc_theme == theme_name or _themes_are_related(exc_theme, theme_name):
            result |= exc_tickers
    return result


class PerplexityUnavailableError(Exception):
    """
    Raised when the Perplexity API is unavailable due to an auth failure or
    exhausted credits (HTTP 401/402). This is a HARD abort — the theme engine
    must not proceed because every news_check call will return score=0, which
    would cause smooth_delta < -8 for all themes simultaneously and flip them
    all to Fading in one run.
    """
    pass


async def _preflight_perplexity() -> None:
    """
    Probe Perplexity before the theme engine runs. Raises PerplexityUnavailableError
    on 401 (invalid key) or 402 (no credits). Network/transient errors are ignored —
    they won't cause mass Fading because individual _news_check calls return api_err=True
    which now uses a neutral score=15 instead of score=0.
    """
    ok, status_code, detail = await check_perplexity_health()
    if not ok:
        msg = (
            f"Perplexity API unavailable (HTTP {status_code}) — "
            "theme engine ABORTED to prevent mass theme collapse.\n"
            f"Detail: {detail[:200]}"
        )
        raise PerplexityUnavailableError(msg)

# Signals that indicate a Perplexity response (or stored description) is garbage
_GARBAGE_SIGNALS = [
    "no specific news", "no catalysts", "search results show",
    "search results don't", "don't provide current", "results don't provide",
    "no information", "couldn't find", "unable to find", "cannot find",
    "lack timely", "i cannot", "as of my", "no news",
    "lacks real-t", "price movements or specific catalysts",
    "does not provide", "doesn't provide",
    "i don't have", "i would need access", "i recommend checking",
    "don't have search results", "no recent market news",
]


def _extract_json_object(text: str) -> str:
    r"""
    Extract the first well-formed JSON object from text by tracking brace depth.

    The naive r'\{[^{}]*\}' regex breaks when Haiku adds nested objects such as
    {"remove": [], "notes": {"why": "..."}} because [^{}] stops at the inner brace.
    Brace-depth tracking handles arbitrary nesting and ignores braces inside strings.
    Returns the extracted substring, or the original text if no object is found
    (letting json.loads produce a clear error).
    """
    in_string = False
    escape_next = False
    depth = 0
    start = -1
    for i, ch in enumerate(text):
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start != -1:
                return text[start : i + 1]
    return text  # no balanced object found — let caller's json.loads raise


def _is_garbage(text: str) -> bool:
    """Return True if the text is a known bad/garbage description."""
    if not text:
        return False
    low = text.lower()
    return any(sig in low for sig in _GARBAGE_SIGNALS)

# Min RS composite for a stock to "count" as strong within a theme
THEME_RS_MIN = 50.0
# Weekly seeds F1(b) (2026-12-03): `_save_themes` carries the seed-born marker from a name's prior
# row only when that row is at most this many days old — the same window `get_active_themes`
# (stale_after_days=7) uses for "still on the board", so a name reused later starts unmarked.
SEED_BORN_CARRY_DAYS = 7
# #476 (2026-07-17): the ASSIGNMENT candidate pool uses an RS-LEVEL floor, not a
# fixed top-N count. A fixed top-40 count floats the effective quality bar with
# how crowded the RS top is — on a bunched day (50 names ≥ RS 98) the 40th slot
# sits at RS 98.4 and genuinely-strong uncovered names (RS 82-96) are shut out
# of being assigned to the existing themes they fit. Floor+ceiling: RS ≥
# ASSIGN_POOL_RS_FLOOR among the top-ASSIGN_POOL_CEILING leaders (the ceiling
# bounds the pool on a euphoric tape). ASSIGNMENT-ONLY — discovery keeps top-40
# (it has velocity/turners/clusters for emerging names, and shouldn't
# force-cluster static-strong singletons; advisor 7/17). No-money (themes);
# reversible; verify the next nightly's assignments are sane.
# ⚖ WIDENED 2026-08-05 (operator-signed, #534 D2): floor 90 → 70, ceiling 200 → 600.
# His ask: *"we maybe need a larger universe and some sub groupings and show the highest RS,
# biggest, strongest etc. but other stocks are still in a theme but not at the top."* This is
# the "still in a theme but not at the top" half — existing themes gain their mid-RS members
# rather than new noise themes being born (DISCOVERY is untouched at top-40, so this cannot
# mint a single new theme).
# Measured before the change: 104 themes / 319 distinct tickers / avg 3.3 members against 1,762
# liquid names; of liquid RS 70-89, only 22% were in any theme. All liquid RS>=70 is 517 names,
# so ceiling 600 covers the band with headroom. Cost ~+$0.20/day.
# ⚠ Does NOT address the 100 unthemed liquid RS-90+ names — verified 2026-08-05: 0 of them are
# outside the pool. 28 are removed upstream by is_sector_filtered (Healthcare < $50, which cuts
# the #1 and #2 names in the market) and 72 sit inside the pool and are simply never assigned
# because no matching theme exists. That is theme SUPPLY (discovery breadth, still top-40), a
# separate lever — do not expect this change to move it.
ASSIGN_POOL_RS_FLOOR = 70.0
ASSIGN_POOL_CEILING = 600
# A theme is "well-covered" if >= this many of its stocks still show strong RS
THEME_COVERAGE_MIN = 3
# Retire a theme after this many consecutive fading days
FADING_RETIRE_AFTER = 5
# Min uncovered RS leaders needed to attempt new theme discovery
NEW_THEME_MIN_STOCKS = 2
# Weekly-leader SEEDS (operator ruling 2026-12-03, PQC flagged): a theme that holds ANY seed needs at
# least this many members after the birth strips — discovery's own floor (2) is too thin for a group
# whose members were picked by one-week price move alone. No other new threshold: the list is the
# dashboard export's (top 50, $1, $5M) and the 2-session guard is the ruling's.
WEEKLY_SEED_MIN_MEMBERS = 3

# Pruning thresholds — remove weak stocks from themes
PRUNE_RS_HARD = 25.0     # RS below this → prune after 1 day (crash/scandal)
PRUNE_RS_SOFT = 35.0     # RS below this → prune after 3 consecutive days (slow decay)
PRUNE_MIN_TICKERS = 2    # Never prune a theme below this many stocks
# #368 rising-recovery hold (2026-08-04): a sub-floor member whose RS trajectory
# is RISING is an igniting recovery name, not the dead weight the prune floors
# exist for — hold it. Mirrors the birth gate's derived level-OR-rising cell
# (weak-born maturers RISE pre-birth +2.5 median, corpses FALL −5.3 —
# docs/analysis/theme_birth_gate_derivation_2026-07-27.md), applied to the
# member-retention surface: the converting-miner cohort (WULF/IREN/APLD, RS<25
# for weeks post-crash) was pruned from its own theme on day 2 of the 7/21-23
# ignition WHILE rising, splitting one real cohort into competing shards.
# Fail-conservative: short/missing history ⇒ prune exactly as before.
PRUNE_HOLD_WINDOW_SESSIONS = 6   # today + 5 prior — the birth gate's Δ5 idiom
PRUNE_HOLD_MIN_POINTS = 4        # ⚠ DATA points of RS history, NOT points of RS INCREASE.
                                 # The test is `len(hist) >= 4 and hist[0] > hist[-1]`: four
                                 # readings and ANY rise over the window qualifies — RS 1.8 →
                                 # 3.1 holds. "points" read as magnitude once on 2026-08-04
                                 # and produced a wrong description of the rule to the
                                 # operator; the name is ambiguous, so it is spelled out here.
                                 # Fewer readings than this ⇒ no hold (prune as before).
MAX_THEMES_PER_STOCK = 2 # A stock can belong to at most 2 themes (primary + sub-theme)
MIN_SHARED_FOR_MERGE = 3 # Min |intersection| before two themes can be merged on overlap.
                         # Same gate as rs-theme-dash dedup — kills tiny-alias false positives.

# ── ADR 0032 Phase 2 — theme re-granularization, behind THEME_SUBTHEME_ARM ──
# (DB toggle `get_theme_subtheme_arm_enabled`, default OFF/fail-closed). ALL of
# these pins are ILLUSTRATIVE (design doc §1.4): the arm is OFF so they gate
# nothing today; the N≥10 backtest + operator sign-off set the real values
# before any flip. Spec: docs/analysis/theme_ecosystem_phase23_design_2026-07-14.md
SUBTHEME_C_MIN = 0.8       # T4: containment |newborn ∩ parent| / |newborn| (NOT Jaccard —
                           #     both vuln-mgmt fixtures are containment 1.0, Jaccard 0.25/0.33)
SUBTHEME_C_MULTI = 0.34    # T5: max containment vs any OTHER protected incumbent (sole-parent)
SUBTHEME_MIN_MEMBERS = 3   # T6: newborn member floor (matches _SPLIT_MIN_STOCKS)
SUBTHEME_ROUTE_CAP = 2     # T7: routed adjudications per run (every routed call consumes it)
SPLIT_DOM_MIN_MEMBERS = 10 # Route B: min members for ecosystem-dominant split eligibility
SPLIT_DOM_MIN_STRONG = 8   # Route B: min RS-80+ members
DOM_SPLITS_PER_NIGHT = 2   # Route B: global nightly cap on dominant-split nominations

# ── #505 nightly PARENT PASS — behind the `theme_parent_pass` DB toggle ──────
# (`get_theme_parent_pass_enabled`, default OFF / fail-closed). Every CHILDLESS
# live theme, whatever path bore it (Lane-1 discovery, shadow_promoted, a split,
# /promotetheme), is offered its best same-ecosystem candidate parent to
# `theme_merge_arm.adjudicate_containment_pair` — the pass's OWN CONTAINMENT
# adjudicator (Sonnet), never Arm B's same-catalyst MERGE adjudicator. The trigger
# is deterministic and pure (`propose_parent_candidates`) so the dry-run probe
# prints EXACTLY what an armed night would ask. Measured 2026-09-26 before
# building: ticker containment (SUBTHEME_C_MIN, ≥MIN_SHARED_FOR_MERGE shared)
# fires on 1 of ~6,800 board pairs — the 10 links that exist are ticker-DISJOINT
# thesis relationships from Arm B — so ticker overlap is a PRIORITY signal here,
# never the gate. A paid preview the same day of the ORIGINAL design (asking Arm
# B's merge adjudicator instead) confirmed it answers the wrong question for
# parenting — see `scripts/probes/_505_parent_pass_preview_2026-09-26.txt` and
# `adjudicate_containment_pair`'s docstring in theme_merge_arm.py.
PARENT_PASS_CAP_PER_NIGHT = 6     # adjudications per armed night (Sonnet, ~$0.01 each)
PARENT_PASS_NAME_TOKEN_MIN = 5    # shared name-token edge, ecosystem_discovery's own rule
PARENT_PASS_INVERTED_COOLDOWN_DAYS = 7  # INVERTED → recorded, no link — a shorter cooldown
    # than PEERS/UNRELATED's 30d (our call, stated in the SSoT docs/architecture/
    # theme_engine.md): the two themes DO have a real containment relationship, just
    # backwards from what was asked, so membership drift re-broadening one side is worth
    # re-checking sooner than a genuine no-relationship (PEERS/UNRELATED) pair — never zero,
    # so a stable-membership pair isn't re-asked every night for free.

# ── #505 CLOSENESS parent pick (operator 2026-10-09: "Yes") ──────────────────
# The old fallback asked the BIGGEST same-ecosystem theme when nothing was shared
# (Class I Railroads -> tanker shipping: 31 PEERS / 12 UNRELATED of 54 asks). The
# candidate parent is now ranked by closeness of meaning. Rank key, lowest first:
#   (-shared member stocks, -industry overlap, -word similarity, -parent size, name)
# Offline replay: docs/analysis/505_picker_replay_2026-10-09.md; rule fixed before any
# result was seen, ported unchanged from scripts/probes/_505_picker/closeness.py.
# THE MINIMUM (his 10-09 yes): a candidate whose industry overlap is below this AND that
# shares no member stock with the child is never asked.
PARENT_PASS_MIN_INDUSTRY_OVERLAP = 0.5
_CLOSENESS_STOP_WORDS = frozenset("""
a an and are as at be been being but by can could did do does for from had has have he her his how i if in
into is it its itself may might more most much no nor not of off on once only or other our out over own same
she should so some such than that the their them then there these they this those through to too under until
up very was we were what when where which while who whom why will with would you your also just about across
after again against all any because before below between both down during each few further here many new
one two three us via vs per amid around still yet ever even well
""".split())
# Words that appear across theme names/descriptions whatever the subject - they say nothing about closeness.
_CLOSENESS_THEME_COMMON_WORDS = frozenset("""
stock stocks company companies theme themes group groups sector sectors name names play plays basket baskets
catalyst catalysts shared share driven drive driving rally rallies rallying move moves moving trade trading
investor investors broad broader broadly market markets demand expectation expectations appear appears seem
seems single clear common recent recently strong stronger higher rise rising gain gains boost boosted lift
lifted renewed optimism headline headlines news report reports result results quarter quarterly outlook
analyst analysts rating ratings target targets price prices tailwind momentum rotation rebound recovery
upgrade upgrades sentiment continued continue spending fresh specific
""".split())
_CLOSENESS_SKIP = _CLOSENESS_STOP_WORDS | _CLOSENESS_THEME_COMMON_WORDS

# Semaphore: max concurrent Perplexity search calls (5 = ~2 rounds for 10 themes vs 4 at 3)
_SEARCH_SEM = asyncio.Semaphore(5)
# Semaphore: max concurrent FMP sector lookups
_SECTOR_SEM = asyncio.Semaphore(5)

async def _news_check(theme_name: str, tickers: list[str] | None = None) -> tuple[int, str, bool]:
    """
    Query Perplexity for current catalysts driving this theme.
    Returns (score, fresh_description, api_error).
    - score=30, api_error=False: Perplexity confirmed active catalysts
    - score=0, api_error=False: Perplexity returned but found no news
    - score=0, api_error=True: Perplexity is down/rate-limited — caller should NOT penalize theme
    """
    try:
        ticker_str = " ".join(tickers[:6]) if tickers else theme_name
        query = f"What news catalyst is driving {ticker_str} higher this week? Be concise, maximum 3 sentences."
        async with _SEARCH_SEM:
            # #679: raise_on_failure=True so a PROVIDER failure reaches the `except` arm below
            # instead of arriving as "" and being scored as a factual "no catalysts found".
            answer = await search_news_perplexity(query, recency="week", raise_on_failure=True)
        if not answer:
            # Reached only on a 200 that yielded no text — a real answer of nothing, not an
            # outage. api_err stays False on purpose; the caller scores this 0.
            return 0, "", False

        # Detect Perplexity "no results" responses — store nothing, don't pollute DB
        if _is_garbage(answer):
            return 0, "", False

        # Strip citations [1][2], markdown, normalize whitespace
        clean = re.sub(r"\[\d+\]", "", answer)
        clean = re.sub(r"\*+", "", clean).replace("#", "").replace("\n", " ")
        clean = re.sub(r"\s+", " ", clean).strip()

        return 30, clean, False
    except Exception as e:
        # API error (401, network, timeout) — treat as "unknown", not "no catalysts"
        logger.warning(f"[news_check] Perplexity unavailable for '{theme_name}': {e}")
        return 0, "", True


# Cache yfinance sector lookups
_sector_cache: dict[str, str] = {}


async def _get_sector(ticker: str) -> str:
    if ticker in _sector_cache:
        return _sector_cache[ticker]
    profile = await get_fmp_profile(ticker)
    sector = profile.get("sector") or profile.get("industry") or "Unknown"
    _sector_cache[ticker] = sector
    return sector


def _all_candidate_pool(
    leaders: list[dict],
    velocity_all: list[dict] | None,
    turners_all: list[dict] | None,
) -> list[dict]:
    """Union of all discovery candidate-pool stock dicts (ADR 0007 vectors c/c2).

    Sector-enrichment and description-fetch must cover EVERY pool the discovery
    LLM can see (uncovered/velocity/turners + future accelerators), not just the
    top-60 `leaders`. A velocity/turner candidate with a blank sector is
    unclusterable, and one with no description is silently dropped from discovery
    (`_discover_new_themes` ~line 2356) — which is how the igniting drone/software
    leaders below the top-60 cut never reached clustering on 5/28 (see ADR 0007).
    """
    return [*leaders, *(velocity_all or []), *(turners_all or [])]


def _should_revive_theme(
    stage: str,
    member_rs_1m: list,
    days_since_last_revive: "int | None" = None,
    *, hot_rs_1m: float = 90.0, min_hot_members: int = 2, cooldown_days: int = 10,
) -> bool:
    """ADR 0007 (b/d): revive a Fading theme ONLY on disciplined evidence — designed to
    avoid the fade->revive->fade oscillation the 2026-05-31 replay quantified (a naive
    "any member rs_1m>=90" trigger fired on 26% of Fading-theme-days). Hysteresis:
      1. stage must be 'Fading' (nothing else revives),
      2. at least `min_hot_members` (>=2) members are hot — NOT a single transient spike
         (the 26% was single-member; requiring >=2 collapses it),
      3. not within `cooldown_days` of the last revive (one-way latch) — NOT YET WIRED:
         no last-revive timestamp is persisted on `mi_themes`, so the only caller passes
         `days_since_last_revive=None` and this arm is inert. The param is here for when
         revive goes live (persist a `revived_at`, then thread the delta in).
    NB: a 2-member Fading fragment with only ONE hot member (e.g. {KYTX,SWMR}: SWMR hot,
    KYTX cold) does NOT self-revive — it must first gain hot members via accelerator
    assignment (vector a). Revive and assignment are complementary, by design.
    """
    if stage != "Fading":
        return False
    if days_since_last_revive is not None and days_since_last_revive < cooldown_days:
        return False
    hot = sum(1 for v in member_rs_1m if v is not None and v >= hot_rs_1m)
    return hot >= min_hot_members


# ── #167 Lane-2 grouping v2 — INCREMENTAL NARRATIVE REGISTRY (operator-ruled ──
# 2026-07-27; registry reframe same day, superseding the rolling-pool draft).
# Flag: mi_safeguard_state 'lane2_grouping_v2' (db.get_lane2_grouping_v2_enabled,
# FAIL-CLOSED OFF). OFF ⇒ discover_narrative_themes is byte-identical to v1
# (pinned by tests/test_lane2_grouping_v2.py). GRADE-AFFECTING when ON — the
# lane feeds the judge's active_narratives; see the flag docstring in db.py.
#
# The registry design (replaces "re-read a 10-day pool of full documents
# nightly", which re-derived — and re-NAMED — the same dominant story every
# night: 18 of the 23 pool-replay proposals were one narrative under different
# wordings, and each near-duplicate could auto-promote into live mi_themes):
#   • STATE = the lane's own persisted output. ACTIVE narratives are the
#     latest source='narrative_cogap' row per name within the memory horizon;
#     single-name stories persist as source='narrative_seed' watch-list rows
#     (1-member; see the wall notes on get_lane2_pending_seeds).
#   • Each night the model sees ONLY today's qualifying alerts WITH full
#     evidence (grounded_text→claude_analysis→catalyst, unchanged budgets),
#     plus the compact roster (names + theses + members — never the members'
#     documents), and answers ONE question per name: JOIN an active narrative,
#     BIRTH a new theme (2+ names incl. >=1 today), or SEED the watch list.
#   • Dedup is STRUCTURAL: a continuing story is a JOIN (same name, members
#     unioned) — never a fresh proposal to be de-duplicated after the fact.
#   • Drift bounds: name+thesis are FROZEN at birth (a join can never re-write
#     the story definition, so a wrong join cannot compound semantically);
#     a join must include >=1 same-day qualifying alert (a narrative cannot be
#     kept alive by re-listing old members); members are FIFO-capped
#     (LANE2_REGISTRY_MAX_MEMBERS); an untouched narrative ages out of the
#     roster after LANE2_WINDOW_TRADING_DAYS trading days (absence-based
#     expiry, the get_active_themes(stale_after_days=…) idiom — horizon below).
LANE2_WINDOW_TRADING_DAYS = 10  # REGISTRY MEMORY HORIZON in TRADING days (roster staleness for
                                # narratives AND seeds) — operator-measured on the real cohort:
                                # WULF 07-06 → HUT/IREN 07-20 is exactly 10 trading days, and the
                                # WULF→CLSK seed link (07-06→07-14) is 8 CALENDAR days, so the
                                # theme-engine's 7-calendar-day staleness idiom would have expired
                                # the seed one day short — trading-day math at 10 is the measured
                                # minimum memory (167 audit §2/§4). NOTE: unlike the superseded
                                # fixed pool, a narrative TOUCHED by a join refreshes its
                                # last-seen, so a living story is remembered indefinitely.
LANE2_GROUNDED_BUDGET = 10000   # per-ticker chars of grounded_text — a SAFETY CEILING, in practice
                                # the FULL document (era max observed 9,615; build_grounded_text is
                                # upstream-bounded by its inputs). A head-slice budget was tested on
                                # the replay pull and FALSIFIED: the SEC/XBRL boilerplate fills the
                                # head and the linking evidence sits mid-doc (CLSK 'AI'@6394,
                                # JBL 'AI'@4430, SNX 'AI'@6593, WULF 'data center'@2653), with the
                                # story-naming web synthesis LAST in build_grounded_text's order —
                                # a 2.5k head slice re-creates the exact misses this fix targets.
                                # Cost: realistic July pools (11-18 names, all grounded) ≈ 25-35k
                                # input tokens ≈ $0.08-0.11/run at Sonnet $3/MTok; worst-case pool
                                # ≈ 60k tokens ≈ $0.18/run. Once nightly: trivial.
LANE2_ANALYSIS_BUDGET = 1500    # claude_analysis fallback cap (median 722; matches the judge
                                # payload cap in ep_grade_judge.assemble_judge_inputs).
LANE2_CATALYST_BUDGET = 500     # catalyst last resort — the column is hard-truncated at 500
                                # upstream anyway (62/62 forward-era rows, 167 audit §3).
LANE2_REGISTRY_MAX_MEMBERS = 12  # FIFO member cap per narrative — a join appends new joiners and
                                 # drops the OLDEST members past the cap, so a hot macro story
                                 # cannot accrete an unbounded cohort into the judge context or
                                 # the auto-promote path (the "ever-growing re-promoting cohort"
                                 # failure mode). 12 ≈ 2-3× the largest genuine observed cohort
                                 # (WULF/CLSK/HUT/IREN = 4).
LANE2_ROSTER_MAX = 20            # prompt-side cap on roster lines (narratives / seeds each),
                                 # most-recent first — bounds prompt growth if the registry runs
                                 # hot; ~100-150 chars/line so a full roster is ~3-6k chars.
LANE2_SEED_STORY_BUDGET = 160    # chars (~25 words) for a watch-list story line — the seed is a
                                 # LINKING HOOK for a future pairing, not an evidence store; the
                                 # full document is re-fetched from the alert row if it ever
                                 # groups.

# Narrative-definition rules shared VERBATIM by the v1 and v2 prompts. Prompt
# bias was tested and DISCONFIRMED as the primary driver of the misses (167
# audit §5) — do NOT reword these as a recall lever; the v2 levers are input
# richness and the rolling window only.
_LANE2_NARRATIVE_RULES = (
    "Themes MAY span sectors and "
    "RS levels (e.g. a government-policy theme spanning Industrials + Tech + Defense). A theme "
    "must be a real shared story/catalyst, NOT a generic sector label.\n"
    "CRITICAL: a theme is a SPECIFIC shared NARRATIVE / DRIVER (a technology cycle, a "
    "government policy, a supply shortage, a product category, a specific industry catalyst) "
    "— NOT a generic CATALYST-TYPE that names coincidentally share because of the calendar. "
    "'They all beat Q1 earnings', 'broad earnings-beat momentum', 'raised guidance', or "
    "'relief rally' are NOT themes (those are catalyst categories, not narratives). A bare "
    "one-word catchall ('AI', 'software', 'tech') is also too generic — BUT a SPECIFIC "
    "AI/tech-DRIVEN narrative IS a valid theme (e.g. 'AI-native/vertical SaaS adoption', "
    "'AI data-center buildout', 'edge-AI silicon'). Group ONLY when the names share a SPECIFIC "
    "emerging story a trader would name as a theme (e.g. 'nuclear/AI power demand', 'defense "
    "drone expansion', 'quantum computing', 'GLP-1 obesity', 'edge-AI silicon', 'AI-native SaaS'). "
    "If there is NO genuine shared narrative across 2+ of these names, return an EMPTY "
    "list — do NOT force groupings.\n\n"
)
_LANE2_JSON_CONTRACT = (
    'Return ONLY JSON: {"themes":[{"name":"<=6 words","catalyst_type":"theme|govt_policy|shortage|'
    'sales_acceleration|new_product|management_change|other","tickers":["TICK","TICK"],"thesis":"one sentence"}]}. '
)
_LANE2_NAME_BREADTH_RULE = (
    "The name's breadth must match the group: every grouped ticker must individually fit the name."
)
_LANE2_REGISTRY_JSON_CONTRACT = (
    'Return ONLY JSON: {"themes":[{"name":"<=6 words","catalyst_type":"theme|govt_policy|shortage|'
    'sales_acceleration|new_product|management_change|other","tickers":["TICK","TICK"],'
    '"thesis":"one sentence"}],"seeds":[{"ticker":"TICK","story":"<=25 words"}]}. '
)

# ── Lane-2 forced-tool transport (2026-08-10) — bound the output by construction ──
#
# DIAGNOSIS (measured; do NOT revert to the raw-JSON text transport): the lane's
# output was raw JSON text on a plain call. On sonnet-4-6 that cost ~32 output
# tokens per alert (max completed 355 on an 11-alert night, 08-04). On sonnet-5
# the SAME population produced 1249-1312 completed / ≥1500 censored (08-06→08-10,
# 2-5 alert nights) — the JSON payload is unchanged, so ~1000 tokens per call is
# freeform deliberation the plain transport permits (the registry's 08-09
# measurement: forced-tool callers grow ~1.0x cross-model, freeform callers
# ≥2.7-3.5x). The 08-10 truncation cut the JSON mid-string → "Unterminated
# string" parse failure → 0 narrative themes. A FORCED tool call caps the
# response at the schema'd payload — the deliberation channel does not exist —
# so demand returns to the measured ~32-48 tok/alert band: even a 28-alert
# black-swan night (~2.5x the observed max) fits 0.9 × the 1500 ceiling. The
# alert list is deliberately NOT chunked: TODAY+TODAY pairing is the lane's
# core signal and splitting tonight's cohort across calls would break it for a
# population never observed above 11; if a monster night ever truncates anyway,
# the is_truncated() raise + #543 live alarm make it loud, not silent.
_LANE2_NARRATIVE_TOOL = {
    "name": "report_narrative_themes",
    "description": "Report shared narrative themes among today's gap-up stocks.",
    "input_schema": {
        "type": "object",
        "properties": {
            "themes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "<=6 words"},
                        "catalyst_type": {"type": "string"},
                        "tickers": {"type": "array", "items": {"type": "string"}},
                        "thesis": {"type": "string", "description": "one sentence"},
                    },
                    "required": ["name", "tickers"],
                },
            },
            "seeds": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "ticker": {"type": "string"},
                        "story": {"type": "string", "description": "<=25 words"},
                    },
                    "required": ["ticker", "story"],
                },
            },
        },
        "required": ["themes"],
    },
}


def _lane2_tool_input(msg) -> dict:
    """The forced tool call's input dict ({} when absent) — replaces the old
    _extract_json_object(first_text(msg)) text-parse, so a response is either
    schema-shaped or visibly empty, never half-parsed prose.

    2026-08-11 regression fix: tool_choice={"type":"tool"} forces a JSON
    OBJECT at the top level, but the API does not validate nested shapes
    against input_schema — a model can still hand back "themes" as a bare
    string (e.g. a "no shared narrative tonight" explanation) or as a list
    containing bare strings instead of the declared list of objects, and
    likewise for "seeds". Both callers (discover_narrative_themes v1 +
    _discover_lane2_registry, plus the pure _lane2_registry_clean they feed)
    then did `t.get(...)` on a non-dict entry -> 'str' object has no
    attribute 'get', caught by the outer try/except and logged as
    narrative_theme_discovery_failed (first fired 2026-08-11 17:13 ET, the
    first nightly run under 6f0217d's forced-tool conversion). Coerced HERE,
    at the one transport boundary both paths share, so no downstream
    consumer has to re-litigate the type. Non-dict entries are DROPPED, never
    coerced into a fabricated dict — a malformed entry is a transport
    failure, not a discovery decision."""
    block = next((b for b in (getattr(msg, "content", None) or [])
                  if getattr(b, "type", "") == "tool_use"), None)
    inp = getattr(block, "input", None) if block is not None else None
    if not isinstance(inp, dict):
        return {}
    out = dict(inp)
    for key in ("themes", "seeds"):
        val = out.get(key)
        out[key] = [x for x in val if isinstance(x, dict)] if isinstance(val, list) else []
    return out


def _lane2_window_start(scan_date):
    """First alert_date inside the v2 window: scan_date minus
    LANE2_WINDOW_TRADING_DAYS trading days. Uses the repo's weekend-skipping
    prev_trading_days helper (holidays inside the window shrink the effective
    count by one — same approximation every other caller accepts). ET-frame
    dates only; callers pass et_today()-derived dates, never date.today()."""
    from agents.market_intelligence.collector import prev_trading_days
    return prev_trading_days(LANE2_WINDOW_TRADING_DAYS, from_date=scan_date)[-1]


def _lane2_qualifies(a: dict) -> bool:
    """SAME qualifying rule as v1 (ep>=50 + catalyst-or-claude_analysis) — v2
    changes the text FED and the window, never the population definition, so
    replay populations stay comparable with the 167 audit's 62-alert cohort."""
    return ((a.get("ep_score") or 0) >= LANE2_MIN_EP_SCORE
            and bool(a.get("catalyst") or a.get("claude_analysis")))


def _lane2_v1_stock_lines(cand: list[dict]) -> list[str]:
    """The v1 grouping prompt's per-stock lines (one function so the model-input
    byte-identity test can drive it without a model call).
    ⚠ MODEL INPUT: prints the OLD-SCALE score (`model_prompt_score`), as the v2 prompt
    does — these cohorts reach the load-bearing judge (design C1; his 11-22 ruling)."""
    lines = []
    for a in cand:
        cat = (a.get("catalyst") or a.get("claude_analysis") or "")[:280]
        lines.append(f"- {a['ticker']} (gap {a.get('gap_pct','?')}%, ep {model_prompt_score(a)}): {cat}")
    return lines


def _lane2_input_text(a: dict) -> tuple[str, str]:
    """Evidence text for one pooled alert + its source tag.
    Priority (operator ruling 1): grounded_text (SEC-8K-grounded body, 81%
    coverage, budgeted) → claude_analysis (grounded when a direct source
    exists, #360) → catalyst (100% hard-truncated Perplexity preamble — last
    resort). Whitespace is collapsed so each pool entry stays one prompt line.
    The tag feeds the audit summary so a degraded (fallback-heavy) day is
    distinguishable from a rich one."""
    for field, budget, tag in (
        ("grounded_text", LANE2_GROUNDED_BUDGET, "grounded"),
        ("claude_analysis", LANE2_ANALYSIS_BUDGET, "analysis"),
        ("catalyst", LANE2_CATALYST_BUDGET, "catalyst"),
    ):
        v = a.get(field)
        if v and str(v).strip():
            return " ".join(str(v)[:budget].split()), tag
    return "", "none"


def _norm_narrative_name(name: str) -> str:
    """Canonical form for narrative-name matching (JOIN detection): lowercase,
    every non-alphanumeric run collapsed to one space. Catches the observed
    drift classes — case, hyphen-vs-space ("data-center"/"data center"),
    stray punctuation — WITHOUT any fuzzy matching (a semantically different
    wording is deliberately NOT a match; the model is instructed to reuse the
    exact roster name, and a missed join surfaces in the replay/audit rather
    than being force-merged)."""
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()


def _build_lane2_registry_prompt(
    today: list[dict], active: list[dict], seeds: list[dict],
) -> str:
    """v2 REGISTRY prompt: today's qualifying alerts with full budgeted
    evidence, plus the compact state — ACTIVE narratives (name + members +
    last-seen + frozen thesis) and the single-name WATCH LIST. Cold start
    (both rosters empty) simply omits the state blocks: the prompt degrades to
    v1-plus-seeds. Narrative-definition rules are the shared
    _LANE2_NARRATIVE_RULES verbatim (prompt bias was tested and DISCONFIRMED
    as a recall lever — do not reword them).

    BIRTH-BIAS CORRECTION (operator-aligned, first registry replay): the
    original instruction made seeding costless and the model filed shared
    stories as separate seeds (06-17 AEHR+JBL both seeded; 07-20 IREN seeded
    while HUT joined the same story). The decision block is now ordered
    JOIN → NEW → SEED with NEW framed as the EXPECTED outcome for shared
    evidence and SEED an explicit last resort + a pre-answer self-check.
    The deterministic birth guards (>=2 members, >=1 today anchor, duplicate
    tripwire) are unchanged — the threshold moved, not the floor. Calibration
    telemetry: the lane2_decision_record audit stream (seed→narrative
    conversion rate + lag) makes the next tune empirical
    (data_gated_reviews: lane2_seed_birth_calibration)."""
    lines = []
    for a in today:
        text, _src = _lane2_input_text(a)
        # ⚠ MODEL INPUT: the OLD-SCALE number (model_prompt_score), not the stored one —
        # these cohorts reach the load-bearing judge (design C1; his 11-22 ruling).
        lines.append(f"- {a['ticker']} (gap {a.get('gap_pct','?')}%, ep {model_prompt_score(a)}): {text}")
    roster = ""
    if active:
        roster += "ACTIVE tracked narratives (from prior sessions):\n" + "\n".join(
            f'- "{n["name"]}" [members: {", ".join(n.get("tickers") or [])}; '
            f'last seen {n["run_date"]}]: {" ".join(str(n.get("thesis") or "").split())[:300]}'
            for n in active
        ) + "\n\n"
    if seeds:
        roster += "WATCH LIST (recent single-name stories, no cohort yet):\n" + "\n".join(
            f'- {s["ticker"]} ({s["run_date"]}): {s["story"]}' for s in seeds
        ) + "\n\n"
    return (
        "Below are TODAY's gap-up momentum stocks and their catalyst evidence. For each, decide "
        "whether it CONTINUES one of the ACTIVE tracked narratives, forms a NEW theme that 2 OR "
        "MORE names genuinely SHARE, or stands alone. "
        + _LANE2_NARRATIVE_RULES
        + roster
        + "Stocks TODAY:\n" + "\n".join(lines) + "\n\n"
        + _LANE2_REGISTRY_JSON_CONTRACT
        + "Decide in this order. "
        "1) JOIN: if a TODAY stock continues the SAME underlying story as an ACTIVE narrative, "
        "return that narrative's name EXACTLY as listed; tickers = only the names joining it now "
        "(TODAY's, plus any WATCH LIST names sharing the story). A stock that fits an ACTIVE "
        "narrative must be JOINED, never seeded. NEVER re-propose an active narrative's story "
        "under new wording. "
        "2) NEW: when 2 OR MORE names — TODAY's stocks and/or WATCH LIST names, at least one "
        "from TODAY — share a story no ACTIVE narrative covers, you MUST return them as ONE new "
        "themes entry. This is the EXPECTED outcome for shared evidence — never file the same "
        "story as two separate seeds. Check every pairing: TODAY+TODAY and TODAY+WATCH LIST. "
        "3) SEED — last resort: a TODAY stock whose REAL specific story matches NOTHING else "
        "visible tonight (no ACTIVE narrative, no other TODAY stock, no WATCH LIST entry) -> one "
        "seeds entry (<=25-word story); omit stocks with no specific story. "
        "Before answering, re-check your seeds: if any two of them tell the same story, or a "
        "seed's story matches an ACTIVE narrative or a WATCH LIST entry, move those names into "
        "themes instead. "
        + _LANE2_NAME_BREADTH_RULE
    )


def _lane2_registry_clean(
    themes: list[dict],
    raw_seeds: list[dict],
    active: list[dict],
    offered_seeds: list[dict],
    today_set: set[str],
) -> tuple[list[dict], list[dict], list[tuple[str, str]]]:
    """Deterministic post-parse enforcement for the registry mode. Pure
    function (unit-tested directly; the replay exercises the same code).

    JOIN (model reused a roster name, matched via _norm_narrative_name):
      • identity is FROZEN — name and thesis come from the REGISTRY row, never
        the model's re-wording (a wrong join can't rewrite the story, so drift
        cannot compound);
      • additions = listed tickers that qualify TODAY or sit on the offered
        watch list; a join with NO same-day addition is DROPPED (a narrative
        cannot be kept alive by re-listing old members — staleness must bite);
      • members = registry members + additions appended in listing order,
        FIFO-trimmed to LANE2_REGISTRY_MAX_MEMBERS (oldest drop first).
    NEW: tickers filtered to today ∪ watch list; needs >=2 members and >=1
      TODAY anchor, else dropped (hallucinated tickers can't pad a cohort).
    Same-run collapse: two model themes resolving to the same canonical name
      (join or birth) merge into ONE entry — structural dedup, no heuristics.
    Overlap TRIPWIRE (surface, never rule): a NEW theme sharing >=2 members
      with an active narrative is flagged for the operator (possible duplicate
      the model failed to join) but persisted UNMERGED — over-merging two
      genuinely distinct stories on the same cohort (e.g. a miners' halving
      squeeze vs the miners' AI pivot) is as bad as under-merging.
    SEEDS: kept only for TODAY-qualifying tickers that were not placed in any
      theme tonight and are not already members of an active narrative;
      whitespace-collapsed, budgeted to LANE2_SEED_STORY_BUDGET.

    Each clean entry carries `added` — the tickers NEWLY placed into that
    narrative tonight (join additions; for a birth, all members) — the decision
    -record telemetry keys seed→narrative conversions off it.

    Returns (clean_themes, new_seeds, possible_dups) where possible_dups is
    [(new_name, existing_name), …]."""
    by_norm = {_norm_narrative_name(n["name"]): n for n in active}
    seed_tk = {s["ticker"] for s in offered_seeds}
    entries: dict[str, dict] = {}  # canonical-norm-name -> entry (insertion-ordered)
    for t in (themes or []):
        # 2026-08-11: defense-in-depth — this function is also called
        # directly by tests/replay under its own list[dict] contract, so a
        # malformed (non-dict) entry is dropped here too, not only coerced
        # by _lane2_tool_input at the live call site.
        if not isinstance(t, dict):
            continue
        nm = str(t.get("name") or "").strip()
        raw_tks = [x for x in (t.get("tickers") or []) if isinstance(x, str)]
        if not nm or not raw_tks:
            continue
        reg = by_norm.get(_norm_narrative_name(nm))
        if reg is not None:
            additions = [tk for tk in dict.fromkeys(raw_tks)
                         if tk in today_set or tk in seed_tk]
            if not (set(additions) & today_set):
                continue  # join needs fresh same-day evidence — never a re-listing touch
            key = _norm_narrative_name(reg["name"])
            e = entries.get(key)
            if e is None:
                e = {"name": str(reg["name"])[:80],
                     "tickers": list(dict.fromkeys(reg.get("tickers") or [])),
                     "thesis": str(reg.get("thesis") or "")[:500],
                     "catalyst_type": t.get("catalyst_type"),
                     "joined": True, "added": []}
                entries[key] = e
            for tk in additions:
                if tk not in e["tickers"]:
                    e["tickers"].append(tk)
                    e["added"].append(tk)
        else:
            tks = [tk for tk in dict.fromkeys(raw_tks)
                   if tk in today_set or tk in seed_tk]
            if len(tks) < 2 or not (set(tks) & today_set):
                continue
            key = _norm_narrative_name(nm)
            e = entries.get(key)
            if e is None:
                entries[key] = {"name": nm[:80], "tickers": tks,
                                "thesis": str(t.get("thesis") or "")[:500],
                                "catalyst_type": t.get("catalyst_type"),
                                "joined": False, "added": list(tks)}
            else:
                for tk in tks:
                    if tk not in e["tickers"]:
                        e["tickers"].append(tk)
                        e["added"].append(tk)
    clean: list[dict] = []
    possible_dups: list[tuple[str, str]] = []
    for e in entries.values():
        if len(e["tickers"]) > LANE2_REGISTRY_MAX_MEMBERS:
            e["tickers"] = e["tickers"][-LANE2_REGISTRY_MAX_MEMBERS:]
        if not e["joined"]:
            for nrow in active:
                if len(set(e["tickers"]) & set(nrow.get("tickers") or [])) >= 2:
                    possible_dups.append((e["name"], nrow["name"]))
        clean.append(e)
    placed = {tk for e in clean for tk in e["tickers"]}
    member_set = {tk for n in active for tk in (n.get("tickers") or [])}
    new_seeds: list[dict] = []
    seen: set[str] = set()
    for s in (raw_seeds or []):
        # 2026-08-11: same defense-in-depth as the themes loop above.
        if not isinstance(s, dict):
            continue
        tk = s.get("ticker")
        story = " ".join(str(s.get("story") or "").split())
        if (tk in today_set and tk not in placed and tk not in member_set
                and tk not in seen and story):
            new_seeds.append({"ticker": tk, "story": story[:LANE2_SEED_STORY_BUDGET]})
            seen.add(tk)
    return clean, new_seeds, possible_dups


async def discover_narrative_themes(scan_date=None, persist: bool = True, backfilled: bool = False) -> dict:
    """C2/C3 rung-1 NARRATIVE-theme discovery (#167, shadow/advisory).

    Groups EP alerts by SHARED CATALYST-NARRATIVE via one Sonnet call and
    writes proposals to `mi_theme_candidates_shadow` (source='narrative_cogap').
    Catches cross-sector / govt-policy themes the RS+correlation engine structurally
    misses — validated on the 2026-05-28 drone cohort (step-b + the §5 PASS, 6/2).
    Advisory ONLY: no live `mi_themes` mutation; operator confirms before
    canonization — but NOTE the proposals DO feed the judge's active_narratives
    context (get_narrative_theme_candidates → assemble_judge_inputs), so what
    this lane proposes is GRADE-AFFECTING (db.get_lane2_grouping_v2_enabled).

    Two modes, selected per-run by the 'lane2_grouping_v2' DB flag (fail-closed):
    - v1 (flag OFF, the default — byte-identical to pre-flag behavior, pinned
      by tests/test_lane2_grouping_v2.py): today's alerts only, catalyst[:280].
    - v2 (#167 REGISTRY mode, operator-ruled 2026-07-27): incremental,
      state-carrying — today's qualifying alerts with budgeted
      grounded_text→claude_analysis→catalyst evidence, evaluated against the
      lane's own ACTIVE-narrative roster + single-name watch list
      (_discover_lane2_registry; design notes at the LANE2_* constants).

    FULLY error-wrapped — never raises into the caller (the nightly pull).
    """
    import json
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.db import (
        get_today_ep_alerts, persist_narrative_theme_candidates,
        log_audit_event, get_lane2_grouping_v2_enabled,
    )
    out = {"date": None, "alerts": 0, "themes": 0, "names": [], "error": None}
    try:
        scan_date = scan_date or et_today()
        out["date"] = scan_date if isinstance(scan_date, str) else scan_date.strftime("%Y-%m-%d")
        v2 = await get_lane2_grouping_v2_enabled()
        if v2:
            return await _discover_lane2_registry(
                scan_date, out, persist=persist, backfilled=backfilled)
        alerts = await get_today_ep_alerts(scan_date)
        cand = [a for a in alerts if _lane2_qualifies(a)]
        out["alerts"] = len(cand)
        if len(cand) < 2:
            await log_audit_event("narrative_theme_discovery_ran",
                                  f"{out['date']}: {len(cand)} qualifying alert(s) (<2) — no grouping")
            return out
        lines = _lane2_v1_stock_lines(cand)
        prompt = (
            "Below are today's gap-up momentum stocks and their catalysts. Identify EMERGING "
            "NARRATIVE THEMES that 2 OR MORE of them genuinely SHARE. "
            + _LANE2_NARRATIVE_RULES
            + "Stocks:\n" + "\n".join(lines) + "\n\n"
            + _LANE2_JSON_CONTRACT
            + "Include a theme ONLY if 2+ of the listed tickers truly share it; otherwise themes=[]. "
            + _LANE2_NAME_BREADTH_RULE
        )
        client = _get_anthropic_client()
        # Forced tool (2026-08-10) — bounds the output by construction; see
        # _LANE2_NARRATIVE_TOOL for the measured diagnosis. Prompt text is
        # UNCHANGED (byte-pinned by test_flag_off_is_byte_identical_v1).
        msg = await client.messages.create(
            model=THEME_MODEL, max_tokens=max_tokens_for("narrative_theme_discovery"),
            # thinking disabled (#575): forced tool from turn 1, no advisor branch —
            # nothing but the tool call can ever land, so thinking only risks eating
            # the shared ceiling. See shared/llm_thinking.py.
            thinking=llm_thinking.DISABLED,
            tools=[_LANE2_NARRATIVE_TOOL],
            tool_choice={"type": "tool", "name": "report_narrative_themes"},
            messages=[{"role": "user", "content": prompt}],
        )
        # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
        from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
        await log_anthropic_call_safe(model=THEME_MODEL, caller="narrative_theme_discovery",
                                       response=msg)
        if is_truncated(msg):
            # Truncation honesty (2026-08-10): a cut response previously died in
            # json.loads ("Unterminated string") or, worse, could parse to fewer
            # themes than the model meant. Raise into the shared fail-open so the
            # night reads FAILED (narrative_theme_discovery_failed + #543 alarm),
            # never "0 narrative themes".
            raise ValueError(
                "narrative theme discovery TRUNCATED at max_tokens — treated as a "
                f"failed run, not an empty one ({_TRUNCATION_ALARM_NOTE})")
        parsed = _lane2_tool_input(msg)
        themes = parsed.get("themes", []) if isinstance(parsed, dict) else []
        cand_tk = {a["ticker"] for a in cand}
        clean = []
        for t in (themes or []):
            # 2026-08-11: defense-in-depth alongside the _lane2_tool_input
            # boundary coercion — a non-dict entry is dropped, not crashed on.
            if not isinstance(t, dict):
                continue
            tks = [x for x in (t.get("tickers") or []) if x in cand_tk]
            if not (t.get("name") and len(tks) >= 2):
                continue
            clean.append({"name": str(t["name"])[:80], "tickers": tks,
                          "thesis": (t.get("thesis") or "")[:500],
                          "catalyst_type": t.get("catalyst_type")})
        n = (await persist_narrative_theme_candidates(scan_date, clean, backfilled=backfilled)) if persist else len(clean)
        out["themes"] = n
        out["names"] = [t["name"] for t in clean]
        await log_audit_event("narrative_theme_discovery_ran",
                              f"{out['date']}: {len(cand)} alerts -> {n} narrative theme(s): {out['names']}")
        return out
    except Exception as e:
        # #376: a credit-exhaustion failure here silently yields no narrative
        # themes — alert it (deduped) before the fail-open.
        from agents.market_intelligence.llm_health import maybe_alert_credit_exhausted
        await maybe_alert_credit_exhausted("narrative theme discovery", e)
        logger.warning(f"discover_narrative_themes failed: {e}", exc_info=True)
        try:
            await log_audit_event("narrative_theme_discovery_failed", f"{out.get('date')}: {str(e)[:200]}")
        except Exception as _audit_err:
            logger.warning("narrative_theme_discovery_failed audit row NOT written: %s", _audit_err)
        out["error"] = str(e)[:200]
        return out


async def _discover_lane2_registry(
    scan_date, out: dict, *, persist: bool, backfilled: bool,
) -> dict:
    """#167 Lane-2 v2 REGISTRY mode (design notes at the LANE2_* constants).
    Called ONLY from discover_narrative_themes with the flag ON; runs inside
    its caller's try/except (any raise lands in the shared fail-open path).

    Nightly shape: fetch TODAY's qualifying alerts (same population rule as
    v1) → read the lane's own state (ACTIVE narratives + watch-list seeds,
    both windowed to LANE2_WINDOW_TRADING_DAYS trading days, PRIOR sessions
    only) → one Sonnet call (today's full evidence + compact roster) →
    _lane2_registry_clean enforcement → persist themes (narrative_cogap) and
    seeds (narrative_seed; skipped on backfill runs so hindsight rows can
    never enter the forward watch list).

    ANTI-CIRCULARITY: the roster readers are hard-scoped to the lane's own
    sources ('narrative_cogap' / 'narrative_seed') — judge_inferred and
    coverage_probe rows can never enter this prompt, so the judge's own
    inferences cannot reach the judge's active_narratives via this lane
    (the judge_theme_gap.py wall, preserved by construction).

    AUTO-PROMOTE interaction (narrative_cogap IS allowlisted): a JOIN writes
    a new (run_date=today, name) row, so get_shadow_theme_candidates'
    DISTINCT ON (name) sees ONE cohort per story — never a fresh near-
    duplicate name per night. A narrative re-enters the promote window only
    while genuinely touched (join = fresh same-day alert), its membership is
    FIFO-capped, and an untouched narrative leaves the roster after the
    horizon and live mi_themes via the 7d recency cap — bounded, not
    ever-growing. Seeds are 1-member rows under a NON-allowlisted source:
    structurally below _PROMOTE_MIN_MEMBERS AND outside both walls."""
    import json
    from datetime import date as _date
    from agents.market_intelligence.db import (
        get_today_ep_alerts, get_lane2_active_narratives, get_lane2_pending_seeds,
        persist_narrative_theme_candidates, persist_lane2_seeds, log_audit_event,
    )
    scan_d = _date.fromisoformat(scan_date) if isinstance(scan_date, str) else scan_date
    alerts = await get_today_ep_alerts(scan_d)
    cand = [a for a in alerts if _lane2_qualifies(a)]
    src_counts = {"grounded": 0, "analysis": 0, "catalyst": 0, "none": 0}
    for a in cand:
        src_counts[_lane2_input_text(a)[1]] += 1
    out["alerts"] = len(cand)
    out["input_sources"] = src_counts
    window_start = _lane2_window_start(scan_d)
    active = await get_lane2_active_narratives(window_start, scan_d)
    seeds_all = await get_lane2_pending_seeds(window_start, scan_d)
    # Seed origins PRE-hygiene: the conversion telemetry must see a seed even
    # when tonight's hygiene hides it from the prompt (e.g. the ticker
    # re-alerts today and then joins — that IS a conversion, lag = today-seeded).
    seed_origin = {s["ticker"]: s["run_date"] for s in seeds_all}
    # Roster hygiene (deterministic, here so live and replay share it):
    # a seed whose ticker already sits in an active narrative is consumed;
    # a seed alerting again TODAY is superseded by its own fresh evidence line.
    member_set = {tk for n in active for tk in (n.get("tickers") or [])}
    today_set = {a["ticker"] for a in cand}
    seeds = [s for s in seeds_all
             if s["ticker"] not in member_set and s["ticker"] not in today_set]
    active = active[:LANE2_ROSTER_MAX]
    seeds = seeds[:LANE2_ROSTER_MAX]
    out["registry"] = {"active": len(active), "seeds": len(seeds)}
    if not cand:
        await log_audit_event(
            "narrative_theme_discovery_ran",
            f"{out['date']}: v2reg 0 qualifying today — no evaluation "
            f"(roster {len(active)} active / {len(seeds)} seeds)")
        return out
    prompt = _build_lane2_registry_prompt(cand, active, seeds)
    out["prompt_chars"] = len(prompt)
    client = _get_anthropic_client()
    # Forced tool (2026-08-10) — bounds the output by construction; see
    # _LANE2_NARRATIVE_TOOL for the measured diagnosis. Prompt text unchanged.
    msg = await client.messages.create(
        model=THEME_MODEL, max_tokens=max_tokens_for("narrative_theme_discovery"),
        # thinking disabled (#575): forced tool from turn 1, no advisor branch —
        # same reasoning as the Lane-1 call site above.
        thinking=llm_thinking.DISABLED,
        tools=[_LANE2_NARRATIVE_TOOL],
        tool_choice={"type": "tool", "name": "report_narrative_themes"},
        messages=[{"role": "user", "content": prompt}],
    )
    # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
    from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
    await log_anthropic_call_safe(model=THEME_MODEL, caller="narrative_theme_discovery",
                                   response=msg)
    usage = getattr(msg, "usage", None)
    if usage is not None and getattr(usage, "input_tokens", None) is not None:
        out["usage"] = {"input_tokens": usage.input_tokens,
                        "output_tokens": getattr(usage, "output_tokens", None)}
    if is_truncated(msg):
        # Truncation honesty (2026-08-10): raise into the shared fail-open (this
        # registry mode runs inside discover_narrative_themes' try/except) so the
        # night reads FAILED, never "0 join + 0 new". The 2026-08-10 21:20Z call
        # died exactly here as an "Unterminated string" JSON error.
        raise ValueError(
            "narrative theme discovery (v2reg) TRUNCATED at max_tokens — treated as "
            f"a failed run, not an empty one ({_TRUNCATION_ALARM_NOTE})")
    parsed = _lane2_tool_input(msg)
    themes = parsed.get("themes", []) if isinstance(parsed, dict) else []
    raw_seeds = parsed.get("seeds", []) if isinstance(parsed, dict) else []
    clean, new_seeds, possible_dups = _lane2_registry_clean(
        themes, raw_seeds, active, seeds, today_set)
    for born_name, existing_name in possible_dups:
        await log_audit_event(
            "lane2_possible_duplicate_narrative",
            f"{out['date']}: new '{born_name}' shares >=2 members with active "
            f"'{existing_name}' — surfaced for operator review, NOT auto-merged")
    n = (await persist_narrative_theme_candidates(scan_d, clean, backfilled=backfilled)) if persist else len(clean)
    ns = (await persist_lane2_seeds(scan_d, new_seeds)) if (persist and not backfilled) else len(new_seeds)
    joined_names = [e["name"] for e in clean if e["joined"]]
    born_names = [e["name"] for e in clean if not e["joined"]]
    out["themes"] = n
    out["names"] = [e["name"] for e in clean]
    out["joined"] = joined_names
    out["born"] = born_names
    out["seeds"] = ns
    # Full per-proposal detail — the replay chains its in-memory registry off
    # these exact fields, so replay state evolves precisely as prod rows would.
    out["proposals"] = [{"name": e["name"], "tickers": list(e["tickers"]),
                         "thesis": e["thesis"], "joined": e["joined"]} for e in clean]
    out["new_seeds"] = new_seeds
    # ── DECISION RECORD (operator: "if this info is captured, it allows us to
    # tune over time") — per-name outcome + seed→narrative conversions, making
    # the seed-vs-birth threshold EMPIRICAL: every seed that later converts was
    # a deferred birth; every seed that expires unconverted was correctly held.
    # One mi_audit_log row per evaluated night (event 'lane2_decision_record',
    # detail = queryable JSON); the run-count-gated review
    # `lane2_seed_birth_calibration` (data_gated_reviews.yaml) re-tunes on it.
    seeded_tk = {s["ticker"] for s in new_seeds}
    # WHY, not just WHAT (operator 2026-09-08: "let's log why as well so we can know what
    # was decision making at the time"). The calibration read on 2026-09-08 could report
    # that 13 of 25 seeded names never joined any theme, but NOT why — the record stored
    # the outcome and, for join/birth, the theme name; a seed carried neither a story nor
    # a reason, so every seed read "(none given)". The story is already in hand here
    # (`new_seeds` carries it) and was simply being dropped.
    seed_story = {s["ticker"]: s.get("story") for s in new_seeds}
    outcomes: dict[str, dict] = {}
    for tk in sorted(today_set):
        outcome, narr = "none", None
        for e in clean:
            if tk in e["tickers"]:
                outcome = "join" if e["joined"] else "birth"
                narr = e["name"]
                break
        if outcome == "none" and tk in seeded_tk:
            outcome = "seed"
        rec_o: dict = {"outcome": outcome}
        if narr is not None:
            rec_o["narrative"] = narr
        if outcome == "seed":
            # The story the model saw. A seed becomes a theme only when a LATER name
            # shares this story, so the story text is what makes "it stayed a one-off"
            # checkable after the fact instead of inferred.
            rec_o["story"] = seed_story.get(tk)
        outcomes[tk] = rec_o
    conversions = [
        {"ticker": tk, "seeded": str(seed_origin[tk]),
         "lag_days": (scan_d - seed_origin[tk]).days, "narrative": e["name"]}
        for e in clean for tk in e["added"] if tk in seed_origin
    ]
    record = {
        "date": out["date"], "offered": sorted(today_set),
        "watchlist_offered": [s["ticker"] for s in seeds],
        "outcomes": outcomes, "seed_conversions": conversions,
        # Night-level context, so a seed can be judged against the field it was
        # chosen from rather than in isolation: a lone candidate had no peer to
        # pair with by construction, which is a different fact from "the model
        # declined to pair it".
        "offered_count": len(today_set),
        # NOT the live theme board (~118). `active` is the Lane-2 narrative roster the
        # model was actually shown, capped at LANE2_ROSTER_MAX — so the name says roster.
        # It was called `active_themes_at_decision` for one night (2026-09-08) and read as
        # the board; any row carrying the old key is the same roster number.
        "lane2_narratives_at_decision": len(active) if active is not None else None,
    }
    out["decision_record"] = record
    if not backfilled:
        # Hindsight (backfill) runs never write telemetry — the calibration
        # stream must stay a pure forward record.
        _mix = {k: sum(1 for o in outcomes.values() if o["outcome"] == k)
                for k in ("join", "birth", "seed", "none")}
        await log_audit_event(
            "lane2_decision_record",
            f"{out['date']}: offered={len(outcomes)} join={_mix['join']} "
            f"birth={_mix['birth']} seed={_mix['seed']} none={_mix['none']} "
            f"conversions={len(conversions)}",
            detail=json.dumps(record))
    await log_audit_event(
        "narrative_theme_discovery_ran",
        f"{out['date']}: v2reg {len(cand)} today (grounded={src_counts['grounded']} "
        f"analysis={src_counts['analysis']} catalyst={src_counts['catalyst']}) "
        f"roster {len(active)} active / {len(seeds)} seeds -> "
        f"{len(joined_names)} join + {len(born_names)} new + {ns} seed(s): {out['names']}")
    return out


async def evaluate_narrative_themes(days: int = 30, include_backfill: bool = False) -> list[dict]:
    """#167 eval-harness — score the accrued narrative_cogap proposals for the
    promote-gate (data_gated_reviews::narrative_theme_discovery_promote_gate).
    Read-only. Each proposal is enriched with:
      live_unified   — does any SINGLE live theme already group >=2 of these
                       members? False = live did NOT recognize the cohort (the
                       recall value: narrative-discovery unifies what the
                       RS+sector engine fragments — the drone class).
      fwd_5d/10d_pct — fixed-horizon (run_date-anchored) avg member return; None
                       when the proposal is < ~1 trading week old (pending).
      pending        — True when too fresh for a forward read.
      backfilled     — True for the hindsight backfill population (#167
                       segregation). NOTE: on a backfilled row the run_date-anchored
                       forward returns are honest price action, but `live_unified`
                       (scored vs TODAY's themes) is ANACHRONISTIC — so the recall
                       signal is the hindsight-exposed one. The harness SURFACES
                       both nulls neither; the operator splits by `backfilled` at
                       the 6/23 gate (surface-not-prescribe).
    include_backfill=False (default) returns the forward population only, BY
    CONSTRUCTION (source-scoped), so /themes stays hindsight-free.
    """
    from agents.market_intelligence.db import (
        get_pool, get_narrative_theme_candidates, get_active_themes,
    )
    from agents.market_intelligence.collector import et_today

    proposals = await get_narrative_theme_candidates(days, include_backfill=include_backfill)
    if not proposals:
        return []
    live = await get_active_themes()
    live_sets = [set(t.get("tickers") or []) for t in live]
    today = et_today()
    pool = await get_pool()
    out = []
    for p in proposals:
        members = p.get("tickers") or []
        mset = set(members)
        # recall: did any single live theme already group >=2 of these members?
        live_unified = any(len(mset & ts) >= 2 for ts in live_sets)
        run_date = p["run_date"]
        days_elapsed = (today - run_date).days
        # #167 rework: FIXED-horizon forward returns. The old "latest close /
        # base" measured each proposal over a different elapsed window (older =
        # longer = looks better) — not comparable across proposals at the gate.
        # Measure every proposal at the SAME 5d and 10d horizon from run_date.
        # Batched: ONE query per proposal over all members (was N+1 per member).
        fwd5_rets: list[float] = []
        fwd10_rets: list[float] = []
        if members and days_elapsed >= 7:  # >=~5 trading days → 5d readable
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT b.close AS base, f5.close AS fwd5, f10.close AS fwd10
                    FROM unnest($1::text[]) AS t(ticker)
                    LEFT JOIN LATERAL (
                        SELECT close FROM mi_daily_closes
                        WHERE ticker = t.ticker AND trade_date <= $2
                        ORDER BY trade_date DESC LIMIT 1) b ON TRUE
                    LEFT JOIN LATERAL (
                        SELECT close FROM mi_daily_closes
                        WHERE ticker = t.ticker AND trade_date > $2
                        ORDER BY trade_date ASC OFFSET 4 LIMIT 1) f5 ON TRUE
                    LEFT JOIN LATERAL (
                        SELECT close FROM mi_daily_closes
                        WHERE ticker = t.ticker AND trade_date > $2
                        ORDER BY trade_date ASC OFFSET 9 LIMIT 1) f10 ON TRUE
                    """,
                    members, run_date,
                )
            for r in rows:
                if r["base"] and r["fwd5"]:
                    fwd5_rets.append((float(r["fwd5"]) / float(r["base"]) - 1) * 100)
                if r["base"] and r["fwd10"]:
                    fwd10_rets.append((float(r["fwd10"]) / float(r["base"]) - 1) * 100)
        fwd_5d = round(sum(fwd5_rets) / len(fwd5_rets), 1) if fwd5_rets else None
        fwd_10d = round(sum(fwd10_rets) / len(fwd10_rets), 1) if fwd10_rets else None
        out.append({
            "name": p["name"],
            "run_date": run_date,
            "tickers": members,
            "live_unified": live_unified,
            "fwd_5d_pct": fwd_5d,
            "fwd_10d_pct": fwd_10d,
            "avg_return_pct": fwd_5d,  # back-compat alias (now fixed-5d horizon)
            "pending": fwd_5d is None,
            "backfilled": bool(p.get("backfilled")),
        })
    return out


async def run_theme_discovery_shadow(today=None, clusters=None) -> dict:
    """ADR 0007 SHADOW PASS — DRAFT 2026-05-31; VERIFY + TUNE MONDAY on the server.

    ⚠ RETIRED behind the `theme_birth_gate` toggle (consolidation Phase 1,
    operator-ruled 2026-07-27, decision 1): in mode 'on' the nightly caller
    (scheduler 5b) SKIPS this pass — the a/a2 selectors below were ported into
    run_theme_engine's Lane-1 discovery pool first, and 'shadow_v2' leaves the
    effective auto-promote allowlist (db.resolve_auto_promote_sources). Modes
    'off', 'observe' AND 'dedup_only' ⇒ this pass runs exactly as it always has
    (byte-identical — observe changes nothing behavioral; dedup_only acts on
    the join verdict alone and keeps this lane — 2026-09-13 split).

    Runs the NEW nascent-discovery selectors (a/a2) on top of the widened assembly
    (c/c2) through the EXISTING discovery prompt, and writes PROPOSED themes to
    `mi_theme_candidates_shadow` — WITHOUT touching live `mi_themes` / the brief.
    (b/d) revive is computed as a `would_revive` FLAG only (not applied). The (f)
    ignition prompt is a LATER shadow iteration — this baseline first isolates whether
    the selector + assembly fixes ALONE surface the cohorts.

    *** CANNOT be unit-tested locally (needs DB + LLM). MONDAY VERIFY CHECKLIST: ***
      1. `get_rs_accelerators` / `get_rs_recovery_slope` return sane rows on fresh data.
      2. the drone + software cohorts now ENTER `uncovered` (Step-1 recall, read the logs).
      3. shadow themes form; count themes-formed (Step-3 flood check). NB this is NOT
         apples-to-apples vs live `mi_themes`: the shadow assembly deliberately skips the
         live assignment-pass (`_assign_uncovered_to_themes`), the global-ban, and the
         carryforward strip, so shadow `uncovered` is systematically LARGER and it will
         over-form themes. Read the count as "selector recall + headroom", NOT as "live
         would have formed N" — for that comparison, add those filters to the shadow path.
      4. eyeball `mi_theme_candidates_shadow` for a drone/software theme that live missed.
      5. THEN iterate: add the (f) ignition-prompt variant + A/B vs this baseline;
         only after the N-night diff looks right, wire into the 5 PM nightly job + promote.
    Run manually first (NOT cron-wired yet — verify-before-cron):
      `python -c "import asyncio; from agents.market_intelligence.theme_engine import run_theme_discovery_shadow; print(asyncio.run(run_theme_discovery_shadow()))"`
    """
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.db import (
        get_rs_leaders, get_rs_velocity, get_rs_turners,
        get_rs_accelerators, get_rs_recovery_slope,
        get_active_themes, persist_theme_candidates_shadow,
        log_audit_event,
    )
    today = today or et_today()
    today_str = today if isinstance(today, str) else today.strftime("%Y-%m-%d")

    # 1. base pools (same as live) + the NEW selectors (a/a2) — one gather; all five
    #    queries are independent, so there's nothing to serialize across two awaits.
    leaders, velocity_all, turners_all, accelerators, recovery = await asyncio.gather(
        get_rs_leaders(today_str, limit=60),
        get_rs_velocity(today_str, min_rs=THEME_RS_MIN, limit=30),
        get_rs_turners(today_str, max_rs_4w_ago=30.0, min_consecutive_weeks=3, limit=30),
        get_rs_accelerators(today_str),
        get_rs_recovery_slope(today_str),
    )
    if not leaders:
        logger.warning("[theme shadow] no RS data — skipping")
        return {"skipped": "no_rs_data"}

    # 2. enrich sector + descriptions for ALL pools incl. the new selectors (c/c2)
    _pool = _all_candidate_pool(leaders, velocity_all, turners_all) + list(accelerators) + list(recovery)

    async def _enrich(s: dict) -> None:
        if not s.get("sector"):
            async with _SECTOR_SEM:
                s["sector"] = await _get_sector(s["ticker"])
    await asyncio.gather(*[_enrich(s) for s in _pool])
    await _ensure_descriptions(list({s["ticker"] for s in _pool}))

    # 3. existing themes — context + covered set + revive flags
    existing = await get_active_themes()
    covered = {tk for t in existing if t.get("stage") != "Fading" for tk in (t.get("tickers") or [])}

    # 4. candidate pools for discovery (the NEW selectors fold into `uncovered`)
    stocks_by_ticker: dict = {}
    for s in _pool:
        stocks_by_ticker.setdefault(s["ticker"], s)
    _seen: set = set()
    uncovered = []
    for s in [*leaders[:40], *accelerators, *recovery]:
        tk = s["ticker"]
        if tk in covered or tk in _seen:
            continue
        if (s.get("rs_composite") or s.get("rs_now") or 0) >= THEME_RS_MIN:
            _seen.add(tk)
            uncovered.append(s)
    velocity_leaders = [s for s in velocity_all if s["ticker"] not in covered]
    turners = [s for s in turners_all if s["ticker"] not in covered]

    # 5. discovery — EXISTING prompt (baseline; (f) ignition variant is a Monday A/B step)
    await _ensure_cluster_member_descriptions(clusters)
    new_raw = await _discover_new_themes(
        uncovered, existing, stocks_by_ticker,
        velocity_leaders=velocity_leaders, turners=turners,
        correlation_clusters=clusters, recall_mode=True,
    )

    # 6. (b/d) would_revive flags — computed only, NOT applied to live mi_themes
    would_revive: dict = {}
    for t in existing:
        if t.get("stage") == "Fading":
            rs1m = [stocks_by_ticker.get(tk, {}).get("rs_1m") for tk in (t.get("tickers") or [])]
            would_revive[t["name"]] = _should_revive_theme("Fading", rs1m)

    # 7. persist to the SHADOW table (never mi_themes / the brief)
    n = await persist_theme_candidates_shadow(today, new_raw, would_revive)
    summary = {
        "shadow_themes": n,
        "would_revive": sum(1 for v in would_revive.values() if v),
        "accelerators": len(accelerators), "recovery_slope": len(recovery),
        "uncovered_in": len(uncovered),
    }
    logger.info(f"[theme shadow] {summary}")
    # Audit the outcome so a 0-row run is never silent again (#173 wrote 0 rows for days
    # with only an INFO log that rotated out on each container restart).
    try:
        await log_audit_event(
            "theme_discovery_shadow_ran",
            summary=f"Theme discovery shadow: {n} candidate themes written",
            detail=str(summary),
        )
    except Exception as _audit_err:
        logger.warning("theme_discovery_shadow_ran audit row NOT written: %s", _audit_err)
    return summary


async def _ensure_cluster_member_descriptions(clusters: "list[dict] | None") -> None:
    """#486 (2026-09-09): correlation-cluster members are now rendered with a
    description in the discovery prompt (`_render_cluster_block`), and most of
    them sit outside every pool the existing `_ensure_descriptions` calls cover
    (a cluster member at RS 90 is rank ~240 — far below the top-40 leaders).
    Same helper, same cache (mi_ticker_overrides; dedup + early-return keeps a
    re-run free). GUARDED: a description fetch failing must not take discovery
    down with it — the block degrades to bare tickers, which is what it always
    rendered before this change."""
    tks = sorted({str(tk) for c in (clusters or []) for tk in (c.get("tickers") or []) if tk})
    if not tks:
        return
    try:
        await _ensure_descriptions(tks)
    except Exception as e:  # loud-ok: context enrichment must never break discovery
        logger.warning(f"[theme discover] cluster-member descriptions skipped: {e}")


async def _ensure_descriptions(tickers: list[str]) -> None:
    """
    For any ticker missing a trading-relevant description, fetch from yfinance
    and generate a concise one via Claude Haiku. Persists to DB and updates
    TICKER_DESC in memory so clustering can use it immediately.

    Stocks that still have no description after the fetch attempt are logged —
    they will be excluded from clustering rather than clustered blind.
    """
    from agents.market_intelligence.universe import TICKER_DESC, apply_overrides, _STATIC_BASELINE
    from agents.market_intelligence.db import upsert_ticker_overrides_batch

    # Skip tickers with static hardcoded descriptions — even if a bad DB row has
    # overwritten the in-memory entry, we must not re-generate (and re-corrupt) them.
    # Static entries in universe.py are authoritative and should never be touched here.
    missing = [t for t in tickers if not TICKER_DESC.get(t) and t not in _STATIC_BASELINE]
    if not missing:
        return

    logger.info(f"[theme descriptions] {len(missing)} stocks missing descriptions, fetching: {missing}")

    # Fetch yfinance profiles concurrently
    sem = asyncio.Semaphore(5)
    profiles: dict[str, dict] = {}

    async def _fetch(ticker: str) -> None:
        async with sem:
            profiles[ticker] = await get_fmp_profile(ticker)

    await asyncio.gather(*[_fetch(t) for t in missing])

    # Build prompt for Claude Haiku — same style as scheduler step 4a
    stock_lines = []
    to_describe = []
    for tk in missing:
        p = profiles.get(tk, {})
        name = p.get("companyName", tk)
        industry = p.get("industry", "")
        biz = p.get("description", "")[:200]
        if not (name or industry or biz):
            logger.warning(f"[theme descriptions] {tk}: no profile data from yfinance — will be excluded from clustering")
            continue
        to_describe.append(tk)
        stock_lines.append(f"- {tk}: {name}. Industry: {industry}. {biz}")

    if not stock_lines:
        return

    PROMPT_PREFIX = (
        "Generate concise trading-relevant descriptions for these stocks.\n\n"
        "Rules:\n"
        "- 3-8 words describing the PRIMARY revenue driver only\n"
        "- Ignore 'digital transformation', 'technology investments', 'platform initiatives' "
        "unless that IS the core business\n"
        "- A car rental company is 'car & truck rental', NOT 'mobility platform'\n"
        "- A retailer is 'retail stores / e-commerce', NOT 'digital commerce platform'\n"
        "- Focus on what they SELL, not how they describe themselves in PR\n\n"
        "Examples:\n"
        "- NVDA: AI/data center GPUs, inference & training chips\n"
        "- MU: DRAM & NAND memory, HBM for AI GPUs\n"
        "- FCX: Copper & gold mining\n"
        "- AGRO: Agricultural farming, sugar, ethanol production\n"
        "- CAR: Car & truck rental (Avis, Budget brands)\n"
        "- UBER: Rideshare & food delivery marketplace\n\n"
        + FUND_EXPOSURE_PROMPT_RULE + "\n\n"
        "Return ONLY a JSON object mapping ticker to description. No markdown, no explanation.\n\n"
        "Stocks:\n"
    )

    # Chunk to ≤15 tickers — Haiku silently drops tickers on large batches
    CHUNK_SIZE = 15
    client = _get_anthropic_client()
    all_valid: dict[str, str] = {}

    for chunk_start in range(0, len(stock_lines), CHUNK_SIZE):
        chunk_lines = stock_lines[chunk_start:chunk_start + CHUNK_SIZE]
        chunk_tickers = to_describe[chunk_start:chunk_start + CHUNK_SIZE]
        try:
            resp = await client.messages.create(
                model=DESCRIPTION_MODEL,
                max_tokens=max_tokens_for("theme_descriptions"),
                messages=[{"role": "user", "content": PROMPT_PREFIX + "\n".join(chunk_lines)}],
            )
            # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
            from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
            await log_anthropic_call_safe(model=DESCRIPTION_MODEL, caller="theme_descriptions",
                                           response=resp)
            raw = first_text(resp).strip()  # #544: never content[0]
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1] if "\n" in raw else raw[3:]
                raw = raw.rstrip("```").strip()
            m = re.search(r'\{.*\}', raw, re.DOTALL)
            raw = m.group(0) if m else raw
            desc_map = json.loads(raw)
            if isinstance(desc_map, dict):
                for tk, desc in desc_map.items():
                    tk_up = tk.upper()
                    if not isinstance(desc, str) or not desc or tk_up not in chunk_tickers:
                        continue
                    p = profiles.get(tk_up, {})
                    sector = p.get("sector", "")
                    industry = p.get("industry", "")
                    if sector and industry and sector != industry:
                        all_valid[tk_up] = f"{sector} / {industry} — {desc}"
                    elif sector:
                        all_valid[tk_up] = f"{sector} — {desc}"
                    else:
                        all_valid[tk_up] = desc
            dropped = [tk for tk in chunk_tickers if tk not in all_valid]
            if dropped:
                logger.warning(f"[theme descriptions] Haiku dropped {len(dropped)} tickers in chunk: {dropped}")
        except Exception as e:
            # #376: credit exhaustion silently drops every description in the
            # chunk — alert it (deduped) before continuing the fail-open loop.
            from agents.market_intelligence.llm_health import maybe_alert_credit_exhausted
            await maybe_alert_credit_exhausted("theme descriptions", e)
            logger.error(f"[theme descriptions] Chunk {chunk_start//CHUNK_SIZE + 1} failed: {e}")

    if all_valid:
        # Only persist for stocks that were genuinely missing
        truly_new = {tk: desc for tk, desc in all_valid.items() if not TICKER_DESC.get(tk)}
        if truly_new:
            await upsert_ticker_overrides_batch(truly_new)
            await log_audit_event(
                "description_generated",
                summary=f"Generated {len(truly_new)} new stock descriptions",
                detail="\n".join(f"{tk}: {desc}" for tk, desc in truly_new.items()),
            )
        apply_overrides(all_valid)
        logger.info(f"[theme descriptions] Generated and persisted {len(all_valid)} descriptions: {list(all_valid.keys())}")

    still_missing = [t for t in missing if not TICKER_DESC.get(t)]
    if still_missing:
        logger.warning(
            f"[theme descriptions] {len(still_missing)} stocks still have no description after fetch — "
            f"will be excluded from clustering: {still_missing}"
        )


async def _get_theme_history(name: str, days: int = 10, tickers: list[str] | None = None) -> list[dict]:
    """Get recent daily snapshots for a named theme.

    Falls back to ticker-overlap matching when the exact name is not found —
    this handles themes that were renamed or merged by Claude.  A theme with
    Jaccard >= 0.4 against the current tickers is treated as the same theme
    so it keeps its earned stage/age rather than restarting at Nascent.
    """
    pool = await get_pool()
    cutoff = et_today() - timedelta(days=days)
    async with pool.acquire() as conn:
        # Primary: exact name match
        rows = await conn.fetch(
            "SELECT * FROM mi_themes WHERE name = $1 AND theme_date >= $2 ORDER BY theme_date DESC",
            name, cutoff,
        )
        if rows:
            return [dict(r) for r in rows]

        # Fallback: find the best-matching prior theme by ticker overlap
        if tickers:
            current_set = set(tickers)
            all_recent = await conn.fetch(
                "SELECT * FROM mi_themes WHERE name != $1 AND theme_date >= $2 ORDER BY theme_date DESC",
                name, cutoff,
            )
            # Group rows by name, then score each name by Jaccard against current tickers
            seen: dict[str, list[dict]] = {}
            for row in all_recent:
                n = row["name"]
                if n not in seen:
                    seen[n] = []
                seen[n].append(dict(row))

            best_name, best_j = None, 0.0
            for n, hist_rows in seen.items():
                hist_tickers = set(hist_rows[0].get("tickers") or [])
                if not hist_tickers:
                    continue
                j = len(current_set & hist_tickers) / len(current_set | hist_tickers)
                if j > best_j:
                    best_j, best_name = j, n

            if best_j >= 0.4 and best_name:
                logger.info(
                    f"Theme history: '{name}' not found, inheriting from '{best_name}' "
                    f"(Jaccard {best_j:.2f}) — stage/age preserved across rename"
                )
                return seen[best_name]

        return []


async def _count_consecutive_fading(name: str, tickers: list[str] | None = None) -> int:
    """Count consecutive recent WEAK-Fading days for the retire decision.

    Only rows the weak branch emitted count — those carry rs_avg=None (the
    scored path always writes a numeric rs_avg). A Fading row WITH rs_avg is a
    theme that passed the strong-member floor that day and wears Fading for
    display only (score-delta fade, or a recovery flip held by the hysteresis
    damper) — it BREAKS the retire streak (#368, 2026-08-04). Evidence:
    'Bitcoin Mining & Crypto Infrastructure Operators' re-qualified healthy on
    8/03 (elite pair, rs_avg 84.9) but the hysteresis-held Fading row kept the
    streak unbroken at 6 → the theme retired 8/04, one day AFTER its recovery
    confirmed — then the whole cohort had to be re-discovered from scratch.
    """
    history = await _get_theme_history(name, days=10, tickers=tickers)
    count = 0
    for row in history:
        if row["stage"] == "Fading" and row.get("rs_avg") is None:
            count += 1
        else:
            break
    return count


async def _emit_pipeline_diagnostic(
    themes: list[dict],
    stage_label: str,
    *,
    sub_theme_parents: dict[str, str] | None = None,
) -> dict:
    """Stage-boundary diagnostic: emit audit rows for any pipeline-state invariant
    violations after the named stage, with one bounded remediation.

    Captures (audit-only):
      - duplicate ticker sets (two themes with identical members)
      - score-tie groups (≥2 themes at same score → sort non-deterministic)
      - empty themes (tickers list empty after a strip/cap mutation)

    Captures + remediates:
      - orphan sub-themes (parent_theme refers to a name not in the current
        list). 2026-05-13: the orphaned child's `parent_theme` is cleared in
        place and the entry is removed from `sub_theme_parents` so subsequent
        diagnostic stages don't re-fire. Sub-theme survives as a top-level
        theme; only the parent_theme metadata is lost. Chosen over
        block-parent-drop (too coupled to merge/cap logic) and drop-orphan
        (loses information). Triggered by 7 events in 14d, dominant pattern
        E&P/Fracturing oil-sector parent dropped during merge or cap stage.

    Each violation still gets its own event_type so `show errors` / topic
    queries can filter cleanly. Mutations live in this one block only.
    """
    findings: dict = {}

    # 1. Duplicate ticker sets
    dup_groups: dict[frozenset, list[str]] = {}
    for t in themes:
        tk = frozenset(t.get("tickers") or [])
        if not tk:
            continue
        dup_groups.setdefault(tk, []).append(t["name"])
    dups = [(tk, names) for tk, names in dup_groups.items() if len(names) > 1]
    findings["dup_ticker_sets"] = len(dups)
    if dups:
        logger.error(
            f"[invariant] stage='{stage_label}': {len(dups)} duplicate ticker set(s) — "
            f"{[(sorted(tk), names) for tk, names in dups]}"
        )
        detail = "\n".join(f"tickers={sorted(tk)} -> themes={names}" for tk, names in dups)
        await log_audit_event(
            "theme_dup_ticker_sets",
            summary=f"{len(dups)} duplicate ticker set(s) after stage '{stage_label}'",
            detail=f"stage={stage_label}\n{detail}",
        )

    # 2. Score-tie groups (sort order non-deterministic at ties)
    score_groups: dict[float, list[str]] = {}
    for t in themes:
        score = round(float(t.get("score") or 0), 1)
        score_groups.setdefault(score, []).append(t["name"])
    ties = [(s, names) for s, names in score_groups.items() if len(names) > 1]
    findings["score_ties"] = len(ties)
    if ties:
        detail = "\n".join(f"score={s}: {names}" for s, names in sorted(ties, reverse=True))
        await log_audit_event(
            "theme_score_ties",
            summary=f"{len(ties)} score-tie group(s) after stage '{stage_label}'",
            detail=f"stage={stage_label}\n{detail}",
        )

    # 3. Empty themes (tickers stripped to []; should have been pruned)
    empties = [t["name"] for t in themes if not (t.get("tickers") or [])]
    findings["empty_themes"] = len(empties)
    if empties:
        await log_audit_event(
            "theme_empty_tickers",
            summary=f"{len(empties)} theme(s) with empty ticker list after '{stage_label}'",
            detail=f"stage={stage_label}\nempties={empties}",
        )

    # 4. Orphan sub-themes (parent not in this list — relationship snapped).
    # Audit + remediate: clear the orphaned child's parent_theme in place
    # and drop the entry from sub_theme_parents so subsequent stages don't
    # re-fire. See function docstring for rationale.
    if sub_theme_parents:
        names_in_list = {t["name"] for t in themes}
        orphans = [
            (child, parent)
            for child, parent in sub_theme_parents.items()
            if child in names_in_list and parent not in names_in_list
        ]
        findings["orphan_sub_themes"] = len(orphans)
        if orphans:
            detail = "\n".join(f"sub='{c}' parent='{p}' (parent not in list)" for c, p in orphans)
            await log_audit_event(
                "theme_orphan_sub",
                summary=f"{len(orphans)} orphan sub-theme(s) after stage '{stage_label}'",
                detail=f"stage={stage_label}\n{detail}",
            )
            # Remediation: clear parent_theme on each orphaned child and drop
            # the entry from sub_theme_parents (caller-mutating; the same dict
            # is passed to the next stage's diagnostic so subsequent calls
            # see the cleaned-up state).
            orphan_children = {child for child, _ in orphans}
            for t in themes:
                if t["name"] in orphan_children:
                    t["parent_theme"] = None
            for child, _ in orphans:
                sub_theme_parents.pop(child, None)

    return findings


def _restore_sub_theme_links(themes: list[dict], sub_theme_parents: dict[str, str]) -> None:
    """Reconcile every continuing sub-theme's `parent_theme` against today's FINAL
    snapshot. Mutates `themes` in place. Must be the last thing that touches
    `parent_theme` before `_save_themes`.

    Root cause (#471): `_rescore_existing_theme` rebuilds each theme dict from
    scratch every night and never copies `parent_theme` forward from the loaded
    row — so a child's link to its parent survived exactly one day (the
    birth-day write) and went NULL on every save after that, even though
    nothing about the relationship changed. `_emit_pipeline_diagnostic`'s
    orphan remediation above only CLEARS a stale link mid-pipeline when it
    fires — it never restores a live one, and it can't see drops caused by
    `_run_thesis_merge_pass` (runs after the last diagnostic call, before
    save). This function is the single reconciliation point that sees the
    truly final list.

    For every theme whose name is a key in `sub_theme_parents`:
      - parent still present (non-Retired) in `themes` -> parent_theme (re)set
      - parent not present                             -> parent_theme cleared
        (genuine orphan — same semantics as the diagnostic remediation above,
        just re-checked against final state instead of a mid-pipeline one)

    Retired rows are skipped: their `parent_theme` is a deliberate successor
    pointer (`theme_auto_retired`), not a sub-theme link, and must not be
    clobbered here.
    """
    if not sub_theme_parents:
        return
    live_names = {t["name"] for t in themes if t.get("stage") != "Retired"}
    for t in themes:
        if t.get("stage") == "Retired":
            continue
        parent = sub_theme_parents.get(t["name"])
        if parent is None:
            continue
        t["parent_theme"] = parent if parent in live_names else None


# Back-compat alias — older call sites used this name. New code should call
# `_emit_pipeline_diagnostic` directly.
async def _check_unique_ticker_sets(themes: list[dict], stage_label: str) -> int:
    findings = await _emit_pipeline_diagnostic(themes, stage_label)
    return findings.get("dup_ticker_sets", 0)


async def _emit_load_diagnostic(existing: list[dict], today) -> None:
    """Run-start diagnostic: snapshot the `existing` themes loaded from DB.

    Captures:
      - stage distribution (Nascent/Accelerating/Mainstream/Fading counts)
      - theme_date distribution (any rows older than today? cohort mixing?)
      - duplicate ticker sets ALREADY PRESENT in the loaded snapshot
        (cross-run dups that bypassed save-time dedup historically)
      - sub-theme parent integrity (each `parent_theme` reference exists in `existing`)

    Always emits one summary row so we have a daily heartbeat of the load state.
    """
    if not existing:
        return

    stage_counts: dict[str, int] = {}
    date_counts: dict[str, int] = {}
    for t in existing:
        stage_counts[t.get("stage") or "?"] = stage_counts.get(t.get("stage") or "?", 0) + 1
        td = t.get("theme_date")
        td_str = td.isoformat() if hasattr(td, "isoformat") else str(td)
        date_counts[td_str] = date_counts.get(td_str, 0) + 1

    # Duplicate ticker sets in the loaded snapshot — would indicate cross-run
    # duplicates that survived save-time dedup historically.
    dup_groups: dict[frozenset, list[str]] = {}
    for t in existing:
        tk = frozenset(t.get("tickers") or [])
        if not tk:
            continue
        dup_groups.setdefault(tk, []).append(t["name"])
    dups = [(tk, names) for tk, names in dup_groups.items() if len(names) > 1]

    # Sub-theme parent integrity
    names_in_snapshot = {t["name"] for t in existing}
    orphans: list[tuple[str, str]] = []
    for t in existing:
        parent = t.get("parent_theme")
        if parent and parent not in names_in_snapshot:
            orphans.append((t["name"], parent))

    summary_parts = [
        f"n={len(existing)}",
        f"stages={stage_counts}",
        f"dates={len(date_counts)}",
    ]
    if dups:
        summary_parts.append(f"DUPS_AT_LOAD={len(dups)}")
    if orphans:
        summary_parts.append(f"ORPHAN_SUBS={len(orphans)}")

    detail_lines = [
        f"today={today}",
        f"stages={stage_counts}",
        f"date_counts={date_counts}",
    ]
    if dups:
        detail_lines.append("DUPLICATE TICKER SETS at load (cross-run survivors):")
        for tk, names in dups:
            detail_lines.append(f"  tickers={sorted(tk)} themes={names}")
    if orphans:
        detail_lines.append("ORPHAN SUB-THEMES (parent not in snapshot):")
        for child, parent in orphans:
            detail_lines.append(f"  sub='{child}' missing_parent='{parent}'")

    await log_audit_event(
        "theme_load_state",
        summary="theme_load_state " + " ".join(summary_parts),
        detail="\n".join(detail_lines),
    )


async def _emit_cross_run_dup_probe(conn, themes: list[dict], today) -> None:
    """For each theme being saved, query the last 14 days of mi_themes for rows
    with the same ticker set under a DIFFERENT name.

    Informational only — reports Sonnet's tendency to generate name variants
    for stable ticker sets across runs. Most fires are NOT real dups: today's
    name is often the earliest canonical, and `_canonicalize_theme_names`
    correctly leaves it alone. The real same-day dup signal is
    `theme_save_dedup` (line ~836), which has fired 0× in 60d.

    Event name `theme_name_variant_observed` reflects the actual semantics:
    "this ticker set has appeared under a different name in the last 14d."
    Useful telemetry for measuring Sonnet drift rate; NOT an incident.

    History: previously named `theme_cross_run_dup_candidate`. Renamed
    2026-05-13 after a 10-day audit revealed it was over-emitting (7-9
    "candidates" per day, all canonicalization-handled). YAML review
    `theme_engine_dup_incident` closed same day.
    """
    today_names = {t["name"] for t in themes}
    today_sets: dict[frozenset, str] = {}  # frozenset -> our theme name
    for t in themes:
        tk = frozenset(t.get("tickers") or [])
        if tk:
            today_sets[tk] = t["name"]
    if not today_sets:
        return

    rows = await conn.fetch(
        """
        SELECT DISTINCT ON (name) name, theme_date, tickers
        FROM mi_themes
        WHERE theme_date >= $1::date - 14
          AND theme_date < $1::date
        ORDER BY name, theme_date DESC
        """,
        today,
    )

    findings: list[tuple[str, frozenset, str, str]] = []  # (today_name, tk, prior_name, prior_date)
    for row in rows:
        prior_name = row["name"]
        if prior_name in today_names:
            continue  # same theme name — not a cross-run dup, that's normal continuity
        prior_tk = frozenset(row["tickers"] or [])
        if not prior_tk:
            continue
        match_today_name = today_sets.get(prior_tk)
        if match_today_name and match_today_name != prior_name:
            findings.append((match_today_name, prior_tk, prior_name, str(row["theme_date"])))

    if findings:
        detail = "\n".join(
            f"today='{tn}' tickers={sorted(tk)} matches prior='{pn}' last_seen={pd}"
            for tn, tk, pn, pd in findings
        )
        await log_audit_event(
            "theme_name_variant_observed",
            summary=(
                f"{len(findings)} theme(s) had a different name in last 14d for the same ticker set "
                f"(informational — Sonnet name-drift; canonicalize handles)"
            ),
            detail=detail,
        )


def _mass_evicted_patterns(theme_name: str) -> tuple[str, str]:
    """LIKE patterns matching this exact theme's audit rows (#214 guard). Built FROM the
    shared summary-format constants the emit sites use, so producer and matcher cannot
    drift (a rewording would change both or break the binding test). Quoted/anchored
    forms so 'Hydraulic Fracturing…' does not substring-match 'Pure-Play Hydraulic
    Fracturing…'."""
    tripwire = _MASS_REMOVAL_SUMMARY_FMT.format(theme=theme_name, n_flagged="%", n_members="%")
    removal = _REMOVAL_SUMMARY_FMT.format(tk="%", theme=theme_name)
    return tripwire, removal


async def _name_recently_mass_evicted(theme_name: str, days: int = 30, conn=None) -> bool:
    """#214 guard: True when this theme name carries a recent mass-eviction signature —
    either the validation_mass_removal_name_suspect tripwire (forward, shipped 2026-06-09)
    or >=3 ticker_revalidated_out rows on a single day (pre-tripwire history, e.g. the
    12-major Pure-Play eviction 2026-06-08). Fail-open: errors return False so a DB hiccup
    never blocks inheritance.

    ⚠ Note for the 2026-08-26 rename path: under rename-instead-of-strip NO
    `ticker_revalidated_out` rows are written for that theme, so the SECOND pattern stops
    appearing. The tripwire emit in `_validate_theme_membership` is therefore load-bearing
    for this guard and must keep firing on the signature — it was deliberately left in
    place alongside the rename, not replaced by it.

    Two call sites: name INHERITANCE (never adopt a mass-evicted name for a new theme) and
    `_canonicalize_theme_names` (never canonicalize a live theme BACK onto one). `conn` lets
    the latter reuse the connection it already holds rather than nesting a pool acquire.
    """
    tripwire_pat, removal_pat = _mass_evicted_patterns(theme_name)

    async def _query(c):
        return await c.fetchrow(
                """
                SELECT 1 WHERE EXISTS (
                    SELECT 1 FROM mi_audit_log
                    WHERE event_type = 'validation_mass_removal_name_suspect'
                      AND summary LIKE $1
                      AND created_at > NOW() - ($3 || ' days')::interval
                ) OR EXISTS (
                    SELECT 1 FROM mi_audit_log
                    WHERE event_type = 'ticker_revalidated_out'
                      AND summary LIKE $2
                      AND created_at > NOW() - ($3 || ' days')::interval
                    GROUP BY (created_at AT TIME ZONE 'America/New_York')::date
                    HAVING count(*) >= 3
                )
                """,
                tripwire_pat, removal_pat, str(days),
        )

    try:
        if conn is not None:
            return await _query(conn) is not None
        pool = await get_pool()
        async with pool.acquire() as c:
            return await _query(c) is not None
    except Exception as e:
        logger.warning(f"#214 mass-eviction guard lookup failed for '{theme_name}' — failing open: {e}")
        return False


async def _latest_absorbed_into(conn, names: set[str], today) -> dict[str, str]:
    """{name: the theme it was retired INTO} for each of `names` whose LATEST `mi_themes` row
    (same 14-day window as `_canonicalize_theme_names`, its only caller, plus `today`) is a
    Retired row carrying a `parent_theme`. `today` counts because the engine can run twice in an
    evening: run 2 no longer loads the name run 1 tombstoned, and only that row says why. The
    run's own tombstones are not saved yet when this is read. A failed read returns {} with a warning: canonicalize
    then behaves as it did before 2026-12-28 and the save goes on."""
    try:
        rows = await conn.fetch(
            """
            SELECT DISTINCT ON (name) name, stage, parent_theme
            FROM mi_themes
            WHERE theme_date >= $1::date - 14 AND theme_date <= $1::date AND name = ANY($2)
            ORDER BY name, theme_date DESC
            """,
            today, sorted(names),
        )
        return {r["name"]: r["parent_theme"] for r in rows
                if r.get("stage") == "Retired" and r.get("parent_theme")}
    except Exception as e:  # loud-ok: logged; a failed read must not break the nightly save
        logger.warning(f"[canonicalize] latest-row read failed for {sorted(names)} — a retired "
                       f"donor name may be re-adopted tonight: {type(e).__name__}: {e}")
        return {}


async def _canonicalize_theme_names(
    conn, themes: list[dict], today, operator_renames: "OperatorRenames | None" = None,
) -> int:
    """Rename today's themes to match a prior 14d theme when ticker set is
    identical (cross-run dup canonicalization, #59 2026-05-11).

    Sonnet's theme discovery generates new descriptive names every run, so
    `[AMD, ARM, MRVL]` cycles between "AI Datacenter Silicon" and
    "Custom AI Silicon & Chip Architecture Licensing" night-over-night.
    Net effect: theme history (days_active, consecutive_accelerating)
    resets every rename; forward-returns analysis can't track stable
    cohorts; /themes output looks noisier than the underlying reality.

    Rename rules:
    - Same ticker set (exact frozenset match) under different name within
      last 14 days → use prior name.
    - If multiple prior matches, use the EARLIEST (canonical original).
    - Skip if prior name already exists in today's pending save list
      (Sonnet split today; not a rename case).
    - ⚠ Skip a theme this run DELIBERATELY renamed off the #214 mass-eviction
      signature, and skip any donor name that carries that signature
      (2026-08-26). Without this carve-out the two mechanisms fight and
      canonicalize always wins: a #214 rename keeps the ticker set UNCHANGED
      (that is the whole point — the members are not the defect), and an
      unchanged ticker set is precisely this function's trigger, so it would
      rename the theme straight back to the too-narrow name the same night and
      log it as ordinary `theme_renamed_for_continuity` churn. Two guards,
      because one run is not enough: the in-memory `renamed_from` flag protects
      TODAY, and `_name_recently_mass_evicted` on the donor protects every
      later run (the old name's rows sit in this function's 14d window for two
      more weeks). The durable guard is the same rule, and the same helper, the
      #214 name-INHERITANCE guard already applies for the same reason — a name
      that was mass-evicted must not be re-adopted.

    - ⚠ Never adopt a donor name the OPERATOR renamed away (2026-12-03, #651 pages:
      his "Rename our theme to X" tap). The old name's rows sit in the 14d window with
      the SAME ticker set and the EARLIEST date, so without this the night after his
      rename this function would put the old name straight back. `operator_renames`
      (the run's one read of the `operator_rename` edges) drops such donors BEFORE the
      earliest-wins pick, so a cosmetic re-name of the cohort still converges on HIS
      name. None (the promote paths) = no such filter.

    - ⚠ Never adopt a donor that was retired INTO the name this theme holds (2026-12-28, the
      airline name swap): the donor's LATEST row (one written earlier tonight included) is
      Retired with `parent_theme` = the current name. The earliest-row query below cannot see that, so the
      night after Pass 1 absorbed Y into L this function renamed L back to Y, both names were
      live again the next night, and the two swapped for as long as the cohort lived. Only that
      exact tombstone blocks: retired with another parent or none still converges (#59).
      ⚠ The two checks below that KEEP the held name are asked of the earliest donor. When it is
      absorbed AND its name is on tonight's board, or mass-evicted (a #214 rename writes the same
      tombstone), the list is left alone so they still decide, as before; dropping it would move
      the pick to the next-oldest donor and rename a theme that used to be left alone.

    Returns count of themes renamed. Emits one audit event with the
    full rename map for traceability.
    """
    today_names = {t["name"] for t in themes}
    today_sets: dict[frozenset, int] = {}  # ticker set -> index in themes
    for i, t in enumerate(themes):
        tk = frozenset(t.get("tickers") or [])
        if tk:
            today_sets[tk] = i
    if not today_sets:
        return 0

    # Pull EARLIEST appearance per name in last 14d (so cycling renames
    # converge on the original canonical name, not the most recent).
    rows = await conn.fetch(
        """
        SELECT DISTINCT ON (name) name, theme_date, tickers
        FROM mi_themes
        WHERE theme_date >= $1::date - 14 AND theme_date < $1::date
        ORDER BY name, theme_date ASC
        """,
        today,
    )

    # Group prior rows by ticker set → list of (prior_name, prior_date).
    by_set: dict[frozenset, list[tuple[str, str]]] = {}
    for row in rows:
        tk = frozenset(row["tickers"] or [])
        if not tk:
            continue
        by_set.setdefault(tk, []).append((row["name"], str(row["theme_date"])))

    # Probe: ticker-set-evolution gap. Track cases where today's ticker set
    # matches a prior name's LATEST snapshot but NOT its earliest. The current
    # canonicalize uses DISTINCT ON earliest, so these slip through. See
    # canonicalize_ticker_set_evolution review (filed 2026-05-13). Predicate
    # accumulates `theme_canonicalize_gap_observed` events here.
    latest_by_name: dict[str, tuple[frozenset, str]] = {}
    for row in rows:
        nm = row["name"]
        tk = frozenset(row["tickers"] or [])
        if tk:
            # rows already sorted earliest by query; latest = last per name
            latest_by_name[nm] = (tk, str(row["theme_date"]))

    # Read only when some theme has a same-ticker donor under another name.
    donor_names = {nm for tk, idx in today_sets.items() for nm, _ in by_set.get(tk, [])
                   if nm != themes[idx]["name"]}
    absorbed_into = await _latest_absorbed_into(conn, donor_names, today) if donor_names else {}

    renames: list[tuple[str, str, str]] = []  # (old_today_name, new_canonical_name, prior_date)
    for tk, idx in today_sets.items():
        current_name = themes[idx]["name"]
        if themes[idx].get("renamed_from"):
            # #214: renamed deliberately this run — never canonicalize it back.
            continue
        priors = by_set.get(tk)
        if priors and operator_renames is not None:
            _kept = [p for p in priors if not operator_renames.is_renamed_away(p[0])]
            if len(_kept) != len(priors):
                logger.info(
                    f"[canonicalize] '{current_name}': donor name(s) "
                    f"{[p[0] for p in priors if p not in _kept]} were renamed away by the "
                    f"operator — never re-adopted")
                if not _kept:
                    continue
                priors = _kept
        _absorbed = [p for p in priors or [] if absorbed_into.get(p[0]) == current_name]
        if _absorbed:
            _earliest = min(priors, key=lambda x: x[1])
            if not (_earliest in _absorbed
                    and (_earliest[0] in today_names
                         or await _name_recently_mass_evicted(_earliest[0], conn=conn))):
                logger.info(
                    f"[canonicalize] '{current_name}': donor name(s) {[p[0] for p in _absorbed]} "
                    f"were retired into it — never re-adopted")
                priors = [p for p in priors if p not in _absorbed]
                if not priors:
                    continue
        if not priors:
            # Look for ticker-set-evolution gap: did any prior name's latest
            # snapshot match this ticker set even though its earliest didn't?
            for nm, (latest_tk, latest_date) in latest_by_name.items():
                if nm == current_name:
                    continue
                if latest_tk == tk:
                    await log_audit_event(
                        "theme_canonicalize_gap_observed",
                        f"today='{current_name}' tickers={sorted(tk)} matches "
                        f"prior='{nm}' latest_snapshot={latest_date}, but earliest "
                        f"snapshot had different ticker set — canonicalize missed",
                        detail=(
                            f"today_name={current_name} today_tk={sorted(tk)} "
                            f"prior_name={nm} latest_date={latest_date}"
                        ),
                    )
                    break  # one gap event per today_set is enough
            continue
        # Sort earliest first; pick the earliest prior name as canonical.
        priors_sorted = sorted(priors, key=lambda x: x[1])
        prior_name, prior_date = priors_sorted[0]
        if prior_name == current_name:
            continue  # same name already, no rename
        if prior_name in today_names:
            continue  # already a theme today with that name; don't collide
        if await _name_recently_mass_evicted(prior_name, conn=conn):
            # #214: the donor name carries the mass-eviction signature — adopting it
            # resurrects the name-narrower-than-cluster defect (and would undo a
            # deliberate rename from an earlier run, whose old rows are still inside
            # this function's 14d window).
            logger.info(
                f"[canonicalize] BLOCKED '{current_name}' <- '{prior_name}': donor name "
                f"was recently mass-evicted (#214) — keeping the current name")
            await log_audit_event(
                "theme_canonicalize_blocked_mass_evicted",
                summary=(f"Kept '{current_name}' — canonicalization to mass-evicted "
                         f"'{prior_name}' blocked (#214 name-narrower-than-cluster)"),
                detail=f"tickers={sorted(tk)} prior_date={prior_date}",
            )
            continue
        renames.append((current_name, prior_name, prior_date))
        themes[idx]["name"] = prior_name
        today_names.discard(current_name)
        today_names.add(prior_name)

    if renames:
        detail = "\n".join(
            f"'{old}' → '{new}' (canonical from {pd})" for old, new, pd in renames
        )
        await log_audit_event(
            "theme_renamed_for_continuity",
            summary=f"{len(renames)} theme(s) renamed to prior canonical names",
            detail=detail,
        )
    return len(renames)


async def _save_themes(themes: list[dict], operator_renames: "OperatorRenames | None" = None) -> None:
    """
    Persist today's theme snapshot.  Uses upsert by (theme_date, name)
    so manually seeded themes are updated rather than wiped.
    Deletes any themes for today that aren't in the final list (e.g. merged away).

    operator_renames (2026-12-03, #651 pages): the run's operator-rename state. Three uses,
    all no-ops when None: canonicalize never re-adopts a name he renamed away; a theme he
    renamed TONIGHT writes its lineage edge with mechanism `operator_rename`; and a theme
    wearing a name he chose that has no row before today (the rename night, including a
    same-night re-run that lost the in-memory `renamed_from`) carries the OLD name's day
    counters instead of restarting at days_active=1.
    """
    if not themes:
        return
    today = themes[0]["theme_date"]
    pool = await get_pool()
    async with pool.acquire() as conn:
        # Cross-run uniqueness probe: query the last 14 days of `mi_themes` for
        # rows with the same ticker set as anything we're about to save BUT under
        # a DIFFERENT name. Diagnostic only; does not mutate.
        await _emit_cross_run_dup_probe(conn, themes, today)

        # Canonicalize names: rename today's themes to match prior 14d themes
        # when the ticker set is identical (#59, 2026-05-11). Preserves
        # days_active / consecutive_accelerating history through Sonnet's
        # cosmetic rephrasings. Must run AFTER the dup probe so the diagnostic
        # event captures pre-rename state, and BEFORE prior_map fetch so the
        # rebuilt name lookups pick up the canonical history.
        await _canonicalize_theme_names(conn, themes, today, operator_renames)

        # Fetch prior conviction counters for the (possibly renamed) theme names.
        # #214 (2026-08-26): a theme deliberately renamed this run has NO prior row under
        # its new name, so its old name is fetched too and used as the fallback below —
        # otherwise every mass-flag rename would restart the theme at days_active=1 /
        # consecutive_accelerating=0, which is not cosmetic: `consecutive_accelerating`
        # and `days_active` feed the stage machinery, and a theme knocked back to Nascent
        # loses the R4 in-theme bonus for every one of its members.
        _counter_names = {t["name"] for t in themes}
        _counter_names |= {t["renamed_from"] for t in themes if t.get("renamed_from")}
        if operator_renames is not None:
            _counter_names |= {o for t in themes
                               if (o := operator_renames.old_name_of(t["name"], today))}
        prior_rows = await conn.fetch("""
            SELECT DISTINCT ON (name)
                name, days_active, consecutive_accelerating, stage, seed_born, theme_date
            FROM mi_themes
            WHERE name = ANY($1) AND theme_date < $2
            ORDER BY name, theme_date DESC
        """, sorted(_counter_names), today)
        prior_map = {r["name"]: dict(r) for r in prior_rows}

        # Safety net: themes with identical ticker sets are by definition the
        # same theme. Merge passes should have collapsed these upstream — when
        # this fires, an audit row is written so we can diagnose the merge gap.
        groups: dict[frozenset, list[int]] = {}
        for idx, t in enumerate(themes):
            tk = frozenset(t.get("tickers") or [])
            if not tk:
                continue
            groups.setdefault(tk, []).append(idx)

        drop_indices: set[int] = set()
        for tk_set, idxs in groups.items():
            if len(idxs) <= 1:
                continue
            # Survivor: highest prior days_active → highest score → alphabetic
            def _key(i: int) -> tuple:
                t = themes[i]
                prior = prior_map.get(t["name"]) or {}
                return (
                    -(prior.get("days_active") or 0),
                    -float(t.get("score") or 0),
                    t["name"],
                )
            ranked = sorted(idxs, key=_key)
            survivor = themes[ranked[0]]["name"]
            losers = [themes[i]["name"] for i in ranked[1:]]
            drop_indices.update(ranked[1:])
            logger.warning(
                f"[save dedup] identical ticker set {sorted(tk_set)} — "
                f"keeping '{survivor}', dropping {losers}"
            )
            await log_audit_event(
                "theme_save_dedup",
                summary=f"Duplicate ticker sets at save: kept '{survivor}' over {losers}",
                detail=f"tickers={sorted(tk_set)} survivor={survivor} dropped={losers}",
            )

        if drop_indices:
            themes = [t for i, t in enumerate(themes) if i not in drop_indices]

        # Upsert each theme
        for t in themes:
            prior = prior_map.get(t["name"])
            if prior is None and t.get("renamed_from"):
                prior = prior_map.get(t["renamed_from"])   # #214 rename — carry the lineage
            if prior is None and operator_renames is not None:
                # his rename, re-run the same night: the edge is durable, the flag was not
                prior = prior_map.get(operator_renames.old_name_of(t["name"], today) or "")
            if prior is None:
                days_active = 1
                consec_acc = 1 if t["stage"] == "Accelerating" else 0
            else:
                prior_days = prior.get("days_active") or 0
                prior_consec = prior.get("consecutive_accelerating") or 0
                days_active = prior_days if t["stage"] == "Fading" else prior_days + 1
                consec_acc = (prior_consec + 1) if t["stage"] == "Accelerating" else 0
            # Weekly seeds F1(b) (2026-12-03): the seed-born marker is STICKY along the name's lineage —
            # the dict's own flag (set at birth, copied by the rescore) OR the prior row's (the same
            # `prior` that already follows #214 / operator renames). ON CONFLICT keeps a TRUE so a
            # same-night re-run cannot clear it. FALSE everywhere while the toggle has never been ON.
            # The prior row passes the marker on only when it is the SAME lineage still alive: not a
            # Retired tombstone, and dated within SEED_BORN_CARRY_DAYS (the window get_active_themes
            # treats as "still on the board") — a later, unrelated theme reusing the name is not
            # seed-born.
            _p = prior or {}
            _p_date = _p.get("theme_date")
            seed_born = bool(t.get("seed_born")) or bool(
                _p.get("seed_born") and _p.get("stage") != "Retired" and _p_date is not None
                and (today - _p_date).days <= SEED_BORN_CARRY_DAYS)

            await conn.execute("""
                INSERT INTO mi_themes
                    (theme_date, name, stage, score, rs_avg, description, tickers,
                     parent_theme, days_active, consecutive_accelerating, pct_above_20sma,
                     seed_born)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                ON CONFLICT (theme_date, name) DO UPDATE SET
                    stage = EXCLUDED.stage,
                    score = EXCLUDED.score,
                    rs_avg = EXCLUDED.rs_avg,
                    description = EXCLUDED.description,
                    tickers = EXCLUDED.tickers,
                    parent_theme = EXCLUDED.parent_theme,
                    days_active = EXCLUDED.days_active,
                    consecutive_accelerating = EXCLUDED.consecutive_accelerating,
                    pct_above_20sma = EXCLUDED.pct_above_20sma,
                    seed_born = mi_themes.seed_born OR EXCLUDED.seed_born
            """, t["theme_date"], t["name"], t["stage"],
                t["score"], t.get("rs_avg"), t["description"], t["tickers"],
                t.get("parent_theme"), days_active, consec_acc, t.get("pct_above_20sma"),
                seed_born)

            # #601 (2026-09-02): the in-memory `renamed_from` dies with this run. Persist the
            # old -> new edge NOW, on the connection that just landed the new name's row —
            # it is the one record that lets an operator ruling filed under the OLD name
            # (a bypassed cooldown, an exclusion) reach the theme under its new one.
            # Loud on failure, never fatal: the save must still finish for the other themes.
            #
            # #655 (d), 2026-10-17: an Arm B thesis merge that ADOPTED the adjudicator's name
            # stages the winner's old name(s) on the theme as `arm_b_renamed_from` (a list: one
            # winner can win twice in a night). It is a SEPARATE key from `renamed_from` on
            # purpose - `renamed_from` also carries the old name's day counters here, skips
            # `_canonicalize_theme_names`, the small-theme fold and the weak-Fading retire, and
            # the mechanism recorded for it is the #214 one. The edge lands HERE, with the new
            # name's row, not inside the merge pass: a merge that a later step removes from the
            # board (fold, a crash before the save) must not leave an edge to a name that never
            # existed.
            _rename_edges: list[tuple[str, str, str]] = []
            if t.get("renamed_from") and operator_renames is not None and (
                    operator_renames.tonight.get(t["name"]) == t["renamed_from"]):
                _rename_edges.append((
                    t["renamed_from"], THEME_RENAME_MECHANISM_OPERATOR,
                    f"operator rename request (#651 page); {len(t.get('tickers') or [])} members kept"))
            elif t.get("renamed_from"):
                _rename_edges.append((
                    t["renamed_from"], THEME_RENAME_MECHANISM_MASS_FLAG,
                    f"#214 mass-flag rename; {len(t.get('tickers') or [])} members kept"))
            for _old in dict.fromkeys(t.get("arm_b_renamed_from") or ()):
                if _old and _old != t["name"]:
                    _rename_edges.append((
                        _old, THEME_RENAME_MECHANISM_ARM_B_MERGE,
                        f"Arm B thesis-merge rename (#655 d); {len(t.get('tickers') or [])} members"))
            for _old, _mechanism, _detail in _rename_edges:
                try:
                    await record_theme_rename(
                        _old, t["name"],
                        mechanism=_mechanism,
                        theme_date=t["theme_date"],
                        detail=_detail,
                        conn=conn)
                except Exception as e:
                    logger.error(f"#601: rename lineage write FAILED for "
                                 f"'{_old}' -> '{t['name']}': {e}")
                    await log_audit_event(
                        "theme_rename_lineage_write_failed",
                        summary=(f"'{_old}' -> '{t['name']}': lineage row NOT "
                                 f"written — operator rulings under the old name will not "
                                 f"follow the rename until it is (#601)"),
                        detail=str(e)[:500],
                    )

        # Remove LIVE themes that were merged/retired — not in the final list. Scoped to
        # source='live' so a same-day re-run can't clobber shadow_promoted rows (#226 graduation,
        # which runs AFTER this in the nightly pull and owns its own source='shadow_promoted' rows).
        #
        # ⚠ AND NEVER THE RETIRED TOMBSTONES (#539, 2026-08-07). This DELETE was eating the
        # engine's OWN death certificates and resurrecting dead themes:
        #
        #   08-04 run 1  lifecycle-retires `Bitcoin Mining & Crypto Infrastructure Operators`
        #                and writes the engine-drop tombstone (stage='Retired', source='live').
        #   08-04 runs 2/3 (17:10, 17:12) no longer SEE that theme, so its name is absent from
        #                `final_names` — and this DELETE removes the tombstone run 1 just wrote.
        #                VERIFIED: mi_themes ends the night with ZERO rows for 08-04.
        #   08-05        `get_active_themes(stale_after_days=7)` reads latest-per-name, finds the
        #                surviving 08-03 Fading row, and reloads the theme WHOLESALE.
        #
        # It had been dead-and-walking for three weeks: {CIFR,HUT} in every row 07-20 -> 08-06,
        # named "Bitcoin Mining" while its own thesis text says "AI data center lease" / "Nvidia".
        #
        # The #214 RETIRED-GAP guard in `get_active_themes` is CORRECT and was defeated only
        # because the row it reads no longer existed. So the fix belongs here, not there.
        #
        # `stage != 'Retired'` is the whole change. A genuine revival still works: a theme the
        # engine DOES produce this run is in `final_names`, never reaches this DELETE, and its
        # row is rewritten by the ON CONFLICT DO UPDATE above — which overwrites `stage`. Only
        # names the engine no longer emits keep their tombstone, which is exactly the intent.
        final_names = [t["name"] for t in themes]
        await conn.execute("""
            DELETE FROM mi_themes
            WHERE theme_date = $1 AND name != ALL($2) AND source = 'live'
              AND stage != 'Retired'
        """, today, final_names)


_PROMOTE_WINDOW_DAYS = 3
_PROMOTE_MIN_MEMBERS = 3
# Mirrors `_canonicalize_theme_names`'s (#59, 2026-05-11) own 14-day prior-run window — the
# SAME borrowed number, not a new one invented for this fix (see the resolver docstring below).
_PRIOR_DESCRIPTION_MAX_AGE_DAYS = 14


def _resolve_promoted_theme_description(
    candidate_thesis: str | None,
    desc_fallback: str,
    tickers: list[str],
    prior_description: str | None,
    prior_tickers: list[str] | None,
    prior_theme_date=None,
    prior_stage: str | None = None,
    today=None,
) -> str:
    """#530 — decide whether tonight's shadow-lane thesis text REPLACES the theme's stored
    description or the stored text is carried forward untouched.

    Rule (a pure membership-equality check — no invented specificity threshold): if the
    cohort's ticker SET is EXACTLY unchanged from the last known `mi_themes` row for this
    name, there is no new membership evidence to justify regenerating the text, so the
    EXISTING description is preserved. A ticker-set CHANGE (any addition or removal) IS real
    evidence the cohort evolved, so the fresh thesis is always allowed through in that case —
    the theme should describe what it currently holds, not a stale membership.

    Why this rule and not a "more specific" scorer: `_canonicalize_theme_names` (#59,
    2026-05-11) already solved the analogous problem for the theme NAME — "Sonnet's theme
    discovery generates new descriptive names every run... net effect: theme history resets
    every rename" — by freezing the name when the ticker set exact-matches a prior run. The
    description/thesis field never got the same treatment. shadow_v2's correlation-lane LLM
    call re-runs fresh every night regardless of whether anything about the cohort changed,
    and its thesis is frequently a generic price-correlation blurb ("pure-play Bitcoin
    miners... corr 0.84") that clobbers a more specific, catalyst-grounded description already
    on the board (#530). That matters beyond tidiness: F4 (#368) judges theme membership
    against the theme's THESIS, so an overwritten thesis actively evicts correct members — the
    WULF/CORZ eviction root cause traced in #491.

    Two guards on the preserve branch, both borrowed from EXISTING code rather than invented
    (found on review — a naive unbounded "last row" lookup can reach back further than
    `_canonicalize_theme_names` itself would ever trust):
    - **`prior_stage == 'Retired'` never preserves.** A retirement can carry its pre-retirement
      ticker set forward on the SAME name (the auto-retire tombstone zeroes `tickers`, but that
      is not a schema guarantee for every retirement path) — preserving a dead lineage's text
      under a fresh live promote would resurrect stale copy instead of protecting good copy.
    - **Older than `_PRIOR_DESCRIPTION_MAX_AGE_DAYS` (14) never preserves** — the exact window
      `_canonicalize_theme_names` already uses for the analogous name-freeze decision. Only
      applied to THIS decision, not to the shared `prior_rows` lookup (`prior_days_active`
      continuity for a theme returning after a gap must NOT be windowed the same way).

    Edge cases:
    - No prior row (genuine new crossing) → nothing to preserve; candidate thesis (or the
      fallback) is used exactly as before this fix.
    - Prior row has no description (NULL/empty) → nothing worth preserving; candidate thesis
      used.
    - Ticker order differs but the SET is identical → still counts as unchanged (comparison is
      set-based, order-independent).
    - Operator `/promotetheme` on an unchanged cohort → same protection applies (it promotes
      whatever the shadow lane most recently proposed, not operator-authored text, so there is
      no case where a human explicitly typed the new wording and had it discarded).
    - **A cohort whose membership never changes gets a STICKY description** — whatever text
      is written on the first promote persists until a ticker moves, even if the real-world
      story evolves (e.g. a crypto→AI pivot) while the ticker set stays fixed. This is the
      deliberate trade-off: the alternative is letting shadow_v2's noisy re-generation back in.
      A genuine same-membership story change reaches the board through the LIVE lane's own
      daily re-synthesis (out of scope here) or an operator `/promotetheme` with a hand-edited
      thesis, not through this automated path.
    """
    if not (prior_description and prior_tickers is not None and set(prior_tickers) == set(tickers)):
        return candidate_thesis or desc_fallback
    if prior_stage == "Retired":
        return candidate_thesis or desc_fallback
    if prior_theme_date is not None and today is not None:
        if (today - prior_theme_date).days > _PRIOR_DESCRIPTION_MAX_AGE_DAYS:
            return candidate_thesis or desc_fallback
    return prior_description


async def _upsert_promoted_theme(
    conn,
    name: str,
    tickers: list[str],
    thesis: str | None,
    desc_fallback: str,
    today,
    *,
    rs_avg: float | None,
    prior_days_active: int | None,
    pct_above_20sma: float | None,
    parent_theme: str | None = None,
) -> bool:
    """F7 (2026-07-02 review) — the ONE shared write path for graduating a shadow cohort into
    live `mi_themes`, used by BOTH `promote_shadow_themes` (nightly auto-promote, batched lookup
    across all qualifying cohorts) and `promote_candidate_by_name` (operator `/promotetheme`,
    single-candidate lookup). Previously this guarded INSERT...ON CONFLICT was hand-copied in both
    places — a future column/guard/stage-default change to one copy would silently diverge the
    operator path from the nightly job.

    Each caller does its OWN lookup (batched vs single — that shape legitimately differs, and the
    nightly path's batched RS query is a deliberate N+1 avoidance) and passes the resolved
    `rs_avg` / `prior_days_active` in; this helper only merges them into the row and executes the
    upsert. `source='shadow_promoted'` is the ON CONFLICT guard — it makes the update fire ONLY
    when the existing row is itself a prior shadow-promotion, never a native `source='live'` theme
    that happens to share a canonicalized name. Byte-identical SQL/semantics to the pre-extraction
    copies; no behavior change.

    #580 (2026-10-03): `pct_above_20sma` is written so a promoted theme is BORN with breadth (it
    was NULL until its first rescore — 259 of the 420 NULL non-Retired rows since 08-01). A
    REQUIRED keyword, so a new caller must decide (None = unknown, stored NULL) instead of
    silently omitting it. Callers compute it with `db.breadth_above_sma20` over the rows of their
    OWN completeness-checked RS query (same date as `rs_avg`, same held connection). On a
    same-day re-write a NULL never overwrites a stored value (COALESCE).

    `parent_theme` (2026-12-03, #651 pages): set ONLY by his "Promote as sub-theme of <T>" tap
    (`judge_named_press`). The row is born with the link, so the next theme run reads it into
    `prior_sub_parents` (built from every loaded row, any source) and the overlap merge does not
    fold the sub-theme back into its parent. None = the statement below, exactly as before — the
    nightly path never writes a link.

    Returns `wrote`: True on "INSERT 0 1" (row written), False on "INSERT 0 0" (guard skipped an
    existing native live theme — the caller's `noop` case)."""
    desc = thesis or desc_fallback
    days_active = (prior_days_active or 0) + 1
    score = float(rs_avg) if rs_avg is not None else None
    if parent_theme:
        res = await conn.execute("""
            INSERT INTO mi_themes
                (theme_date, name, stage, score, rs_avg, description, tickers,
                 days_active, consecutive_accelerating, source, pct_above_20sma, parent_theme)
            VALUES ($1, $2, 'Nascent', $3, $3, $4, $5, $6, 0, 'shadow_promoted', $7, $8)
            ON CONFLICT (theme_date, name) DO UPDATE SET
                score = EXCLUDED.score, rs_avg = EXCLUDED.rs_avg,
                description = EXCLUDED.description, tickers = EXCLUDED.tickers,
                days_active = EXCLUDED.days_active,
                pct_above_20sma = COALESCE(EXCLUDED.pct_above_20sma, mi_themes.pct_above_20sma),
                parent_theme = EXCLUDED.parent_theme
            WHERE mi_themes.source = 'shadow_promoted'
        """, today, name, score, desc, tickers, days_active, pct_above_20sma, parent_theme)
        return str(res).endswith(" 1")
    res = await conn.execute("""
        INSERT INTO mi_themes
            (theme_date, name, stage, score, rs_avg, description, tickers,
             days_active, consecutive_accelerating, source, pct_above_20sma)
        VALUES ($1, $2, 'Nascent', $3, $3, $4, $5, $6, 0, 'shadow_promoted', $7)
        ON CONFLICT (theme_date, name) DO UPDATE SET
            score = EXCLUDED.score, rs_avg = EXCLUDED.rs_avg,
            description = EXCLUDED.description, tickers = EXCLUDED.tickers,
            days_active = EXCLUDED.days_active,
            pct_above_20sma = COALESCE(EXCLUDED.pct_above_20sma, mi_themes.pct_above_20sma)
        WHERE mi_themes.source = 'shadow_promoted'
    """, today, name, score, desc, tickers, days_active, pct_above_20sma)
    return str(res).endswith(" 1")   # "INSERT 0 1" on write; "INSERT 0 0" when the guard skipped a live theme


async def _map_ecosystems_nonfatal(themes: list[dict], ctx: str) -> None:
    """ADR 0032 — assign ecosystem mappings to `themes`, never raising: every
    path that WRITES mi_themes must run this hook or its themes debut
    E-UNASSIGNED on the board (the 2026-07-16 promote-path gap). One helper so
    the swallow policy (non-fatal, warning-level) can't drift across sites."""
    try:
        # Function-level import — theme_ecosystems imports from briefing,
        # which imports back into the engine's orbit (same reason the
        # original run_theme_engine hook imported locally).
        from agents.market_intelligence.theme_ecosystems import ensure_theme_ecosystems
        await ensure_theme_ecosystems(themes)
    except Exception as e:
        logger.warning(f"[{ctx}] ecosystem mapping pass failed (non-fatal): {e}")


# #491 U2 (2026-10-23) — the nightly shadow promotion honours the cooldown / exclusion wall.
# The wall stays the one `_hard_guard_refusal`; this is only the promotion's own loop over it.
_PROMOTE_GUARD_EVENT = "promote_member_skipped"
_PROMOTE_GUARD_WHY = {
    "cooldown": "an active 14-day cooldown from this theme (a re-homing move or a validation removal)",
    "exclusion": "an operator exclusion on this theme",
}


def _strip_guarded_promotion_members(
    themes: list[dict],
    cooldown_set: "set[tuple[str, str]] | None",
    theme_exclusions: "dict[str, set[str]] | None",
) -> list[dict]:
    """#491 U2 — remove from each cohort about to graduate every member the engine's hard guards bar
    from THAT theme (`_hard_guard_refusal`: an operator exclusion, then a live cooldown from the
    theme's own name). Called AFTER `_canonicalize_theme_names` — the cooldown is keyed on the LIVE
    name and canonicalization converges a cohort to it only by matching the FULL ticker set, so
    stripping first would leave the cohort under its shadow name and the wall would never match.

    Rewrites each theme's `tickers` in place (a theme that lost members also gets
    `guard_refused` = how many) and returns one refusal per removed (theme, ticker) —
    `{"theme", "ticker", "reason", "source", "kept"}` — for the audit rows. Nothing removed ⇒ the
    themes are untouched (the byte-identical path). Why: the rehome pass moves a stock OUT of its
    home and writes the cooldown, but the nightly promotion re-graduated the SAME cohort the next
    night, moved stock included — 4 of 32 moves bounced straight back (MKSI 10-07, PAYX/YUM 10-16,
    CXM 10-21). Pure of I/O."""
    refusals: list[dict] = []
    for t in themes:
        excluded = _get_excluded_tickers_for_theme(t["name"], theme_exclusions)
        kept: list[str] = []
        dropped: list[tuple[str, str]] = []
        for tk in t["tickers"]:
            why = _hard_guard_refusal(tk, t["name"], excluded, cooldown_set)
            if why:
                dropped.append((tk, why))
            else:
                kept.append(tk)
        if dropped:
            t["tickers"] = kept
            t["guard_refused"] = len(dropped)
            refusals.extend({"theme": t["name"], "ticker": tk, "reason": why,
                             "source": t.get("source"), "kept": len(kept)} for tk, why in dropped)
    return refusals


async def promote_shadow_themes(today, changelog: list[dict] | None = None) -> int:
    """#226 — graduate shadow theme cohorts into the LIVE `mi_themes` table (operator 2026-06-28:
    "we need to graduate this ASAP" — the missing promo path was the gap that let cohorts sit idle).
    Reads the FULL shadow lane (`get_shadow_theme_candidates`, all sources incl 'shadow_v2'), promotes
    every cohort with >= _PROMOTE_MIN_MEMBERS members seen in the last _PROMOTE_WINDOW_DAYS, canonicalizes
    names vs live `mi_themes` (reuse `_canonicalize_theme_names` so a promoted cohort converges to the
    canonical name when its ticker-set already exists), and upserts them as source='shadow_promoted'
    rows for `today`. The theme lifecycle (7d recency cap -> Fading/Retired) self-cleans one-offs.

    Runs AFTER `_save_themes` in the nightly pull; the live DELETE is source='live'-scoped so it can't
    clobber promoted rows, and the ON CONFLICT update is guarded (WHERE source='shadow_promoted') so it
    never overwrites a native live theme that happens to share a canonicalized name. Returns # promoted.

    #491 U2 (2026-10-23): a member the engine's hard guards bar from the cohort's (canonical) name —
    an active cooldown (the rehome pass's 14-day `rehome:` wall, or a validation removal's) or an
    operator exclusion — is left out of the write (`_strip_guarded_promotion_members`, audit
    `promote_member_skipped`); a cohort left under `_PROMOTE_MIN_MEMBERS` by that is not graduated
    (the same floor, no 2-member half-state). The operator's `/promotetheme` is not filtered — it is
    his ruling."""
    from agents.market_intelligence.db import (
        get_shadow_theme_candidates, resolve_auto_promote_sources,
    )
    # Phase-1 birth gate (2026-07-27; 4-state since the 2026-09-13 split):
    # resolve the mode ONCE per run — it selects the effective allowlist below
    # and the first-crossing gate in the loop. Fail-closed read: 'off'/error ⇒
    # full allowlist + no gate = byte-identical; 'observe' ⇒ full allowlist +
    # verdicts recorded, nothing acted on; 'dedup_only' ⇒ full allowlist + the
    # gate acts on `join` verdicts ONLY; 'on' ⇒ allowlist minus shadow_v2 + the
    # gate acts on every non-birth verdict. WHICH verdicts act per mode is ONE
    # table — theme_birth_gate.BIRTH_GATE_ACTED_OUTCOMES via gate_acts_on —
    # shared with Lane-1 (run_theme_engine Step 3a.5) so the two cannot drift.
    _gate_mode = await get_theme_birth_gate_mode()
    cands = await get_shadow_theme_candidates(days=_PROMOTE_WINDOW_DAYS)
    # ⚠️ AUTO-PROMOTE WALL 2 of 2 (S3 2026-07-13; ALLOWLIST-inverted #469 2026-07-16,
    # fork F-C = surface-only): the reader above already returns only the vetted
    # allowlist by default; this re-filter is deliberate defense in depth so that
    # even a future reader-default flip can never auto-promote an un-vetted source
    # into live mi_themes (→ live judge context/R4 → THE LINE). Non-allowlisted
    # cohorts graduate ONLY via the operator's /promotetheme.
    # Pinned by tests/test_coverage_probe.py (never-promotes-probe + unknown-source pins).
    # Phase-1 birth gate (2026-07-27): BOTH walls share resolve_auto_promote_sources —
    # the full frozen allowlist in 'off', 'observe' AND 'dedup_only' (byte-identical),
    # minus the retired 'shadow_v2' only in 'on'.
    _allowed_sources = await resolve_auto_promote_sources(_gate_mode)
    cands = [c for c in cands if c.get("source") in _allowed_sources]
    cohorts = [c for c in cands if len(c.get("tickers") or []) >= _PROMOTE_MIN_MEMBERS]
    if not cohorts:
        logger.info("[promote] no shadow cohort met the >=%d-member bar", _PROMOTE_MIN_MEMBERS)
        return 0
    # #491 U2: the cooldown + exclusion wall, read ONCE per run, BEFORE the pool connection is held
    # (each reader takes its own). Deliberately NOT wrapped: a failed read must stop the run loudly
    # (scheduler step 5d turns the raise into a `shadow_promotion_failed` audit row) — an empty-set
    # fallback would silently drop the wall on a bad DB night.
    guard_cooldowns = await get_cooldown_set()
    guard_exclusions = await get_all_theme_exclusions()
    pool = await get_pool()
    async with pool.acquire() as conn:
        # "description" mirrors thesis for the ecosystem mapper —
        # assign_theme_to_ecosystem reads description (never thesis); without
        # it Haiku classifies on name-only and an abstain persists a STICKY
        # E-UNASSIGNED row that the nightly self-heal never revisits.
        themes = [{"name": c["name"], "tickers": list(c.get("tickers") or []),
                   "thesis": c.get("thesis"),
                   "description": c.get("thesis"),
                   # carried for the Phase-1 birth gate's ledger row only —
                   # read by no other consumer (upsert/canonicalize ignore it).
                   "source": c.get("source")} for c in cohorts]
        await _canonicalize_theme_names(conn, themes, today)
        # #491 U2: strip the barred members AFTER canonicalization (the cooldown is keyed on the live
        # name) and BEFORE every lookup below, so the birth gate, the RS average, the breadth, the
        # description check, the write and the ecosystem mapper all see the stripped list.
        guard_refusals = _strip_guarded_promotion_members(themes, guard_cooldowns, guard_exclusions)
        n_guard_held = 0
        if guard_refusals:
            held = [t for t in themes
                    if t.get("guard_refused") and len(t["tickers"]) < _PROMOTE_MIN_MEMBERS]
            n_guard_held = len(held)
            held_names = {t["name"] for t in held}
            for r in guard_refusals:
                is_held = r["theme"] in held_names
                await log_audit_event(
                    _PROMOTE_GUARD_EVENT,
                    summary=f"'{r['theme']}' promotion left out {r['ticker']}: {_PROMOTE_GUARD_WHY[r['reason']]}"
                            + (" — the cohort is then under the member floor and is not graduated"
                               if is_held else ""),
                    detail=json.dumps({**r, "path": r["reason"], "floor": _PROMOTE_MIN_MEMBERS,
                                       "held_below_floor": is_held}))
            held_ids = {id(t) for t in held}
            themes = [t for t in themes if id(t) not in held_ids]
        # #655 bug E (2026-10-04): `stage` rides on this row so the birth gate below can tell a
        # LIVE prior from an auto-retire TOMBSTONE (stage 'Retired', tickers []). Same query,
        # same single fetch — the THREE-fetch sequence test_theme_birth_gate.py pins is unchanged.
        prior_rows = await conn.fetch("""
            SELECT DISTINCT ON (name) name, days_active, stage
            FROM mi_themes WHERE name = ANY($1) AND theme_date < $2
            ORDER BY name, theme_date DESC
        """, [t["name"] for t in themes], today)
        prior_map = {r["name"]: dict(r) for r in prior_rows}
        # #530: a SEPARATE lookup for the re-mint decision — the IMMEDIATELY-prior row above
        # (used for days_active continuity) is frequently an auto-retire TOMBSTONE
        # (`tickers=[]`, per `_synthetic_retired_row` / the engine-drop retire_rows in this same
        # file), which would defeat the set-equality check below before it ever compares real
        # cohorts (a tombstone's empty ticker set never equals tonight's, so the fix would
        # silently never fire on the single most common re-promote shape in prod: retire-by-
        # absorption one day, re-promote the cohort the next). This query skips tombstones and
        # finds the most recent row that actually CARRIES the cohort — batched, not N+1.
        prior_desc_rows = await conn.fetch("""
            SELECT DISTINCT ON (name) name, description, tickers, theme_date, stage
            FROM mi_themes WHERE name = ANY($1) AND theme_date < $2 AND cardinality(tickers) > 0
            ORDER BY name, theme_date DESC
        """, [t["name"] for t in themes], today)
        prior_desc_map = {r["name"]: dict(r) for r in prior_desc_rows}
        # Batch the RS lookup — ONE query for all members across all cohorts, not N+1 per theme.
        # #554: score_date was raw MAX(score_date) — could pick a stray single-row day
        # (score_single_ticker's on-demand write on a non-trading day) and silently zero
        # out rs_avg for every promoting cohort. Same single round trip, just a
        # completeness-checked subquery — keeps this call's position/count in the
        # THREE-conn.fetch sequence test_theme_birth_gate.py pins.
        # #580: close + sma_20 ride on the SAME row so each cohort's birth breadth is read on
        # the date its rs_avg is read on (the completeness-checked one, never a raw `today` an
        # intraday call would find partial) — no second query, no second pool connection.
        _all_members = list({tk for t in themes for tk in t["tickers"]})
        _rs_rows = await conn.fetch(f"""
            SELECT ticker, rs_composite, close, sma_20 FROM mi_stock_scores
            WHERE ticker = ANY($1)
              AND score_date = {latest_complete_score_date_sql()}
        """, _all_members)
        _rs_by_tk = {r["ticker"]: r["rs_composite"] for r in _rs_rows if r["rs_composite"] is not None}
        _score_row_by_tk = {r["ticker"]: r for r in _rs_rows}
        # ── Phase-1 BIRTH GATE on the promote path (mode observe|dedup_only|on). This is
        # THE previously-ungated bypass (theme_engine.py:1999 in the 2026-07-27
        # design — no RS floor, no adjudication): a FIRST-EVER crossing into
        # live mi_themes must now clear the same gate Lane-1 births clear.
        # Re-promotions of names with ANY prior mi_themes row are MAINTENANCE
        # of an existing live theme — never gated (the second leg of the
        # existing-live-themes-are-untouched guarantee). 'off' ⇒ zero gate
        # reads, byte-identical. 'observe' ⇒ verdicts recorded, EVERY cohort
        # still promotes exactly as today. 'dedup_only' ⇒ a first crossing whose
        # verdict is `join` is held; every other verdict promotes as in observe.
        # Held-cohort fidelity carve-out (observe AND dedup_only — any mode
        # where a HELD cohort is still promoted, theme_birth_gate.gate_promotes_held):
        # because such a cohort IS still promoted (so tomorrow it has a prior
        # row and would read as maintenance), a candidate whose ledger row is
        # still 'watching' keeps being evaluated — that is how the two-sighting/
        # floor progression accrues real forward evidence on this lane; once its
        # verdict reaches 'birth' the row flips to 'born' and evaluation stops.
        # A carve-out re-evaluation is NEVER acted on (see the loop): it is
        # maintenance of a theme already live. (_gate_mode resolved once, above.)
        _gate_ledger = None
        _gate_board: list[dict] | None = None
        _gate_outcomes: list[dict] = []
        n = 0
        n_gated_out = 0
        new_grads = []  # genuinely-NEW shadow→live crossings (no prior live row); re-promotions stay silent
        written = []    # themes actually upserted — the ecosystem mapper's input
        attempted = []  # names that reached the write (neither held at the gate nor at the floor)
        for t in themes:
            members = t["tickers"]
            _vals = [_rs_by_tk[tk] for tk in members if tk in _rs_by_tk]
            rs_avg = sum(_vals) / len(_vals) if _vals else None
            prior = prior_map.get(t["name"])
            prior_days_active = prior.get("days_active") if prior else None
            if _gate_mode != "off":
                from agents.market_intelligence.theme_birth_gate import (
                    BIRTH_GATE_LEDGER_DAYS, evaluate_birth, find_ledger_match,
                    gate_acts_on, gate_promotes_held,
                )
                from agents.market_intelligence.db import get_recent_birth_candidates
                if _gate_ledger is None:
                    _gate_ledger = await get_recent_birth_candidates(
                        days=BIRTH_GATE_LEDGER_DAYS)
                    _gate_board = await get_active_themes()
                # #655 bug E (2026-10-04): the immediately-prior row by name is frequently an
                # auto-retire TOMBSTONE (stage 'Retired', tickers [] — `_synthetic_retired_row` /
                # the engine-drop retire_rows). A cohort retired one night and re-promoted the
                # next read as "has a prior row => maintenance", so the gate was never consulted
                # and the dedup_only join arm could not fire: 'Defense & Space Systems Satellite
                # Solutions' was re-minted 10-02 over its live 'Aerospace Engine…' twin. A
                # tombstone prior is a FIRST crossing for the gate (the theme is not live).
                # `prior_days_active` continuity is NOT part of this defect and is untouched —
                # `_resolve_promoted_theme_description`'s docstring deliberately leaves the
                # conviction counter unwindowed for a theme returning after a gap; `new_grads`
                # (the "N new" count) keeps `prior is None` too.
                _prior_is_tombstone = prior is not None and prior.get("stage") == "Retired"
                _first_crossing = prior is None or _prior_is_tombstone
                _consult = _first_crossing
                if not _consult and gate_promotes_held(_gate_mode):
                    # held-cohort carve-out (see block comment): keep evaluating a
                    # cohort we're still watching even though this mode promoted it.
                    _m, _ = find_ledger_match(members, _gate_ledger)
                    _consult = bool(_m) and _m.get("status") == "watching"
                if _consult:
                    res = await evaluate_birth(
                        t["name"], members, f"promote:{t.get('source') or 'unknown'}",
                        today, _gate_board, mode=_gate_mode,
                        ledger=_gate_ledger, rs_by_ticker=_rs_by_tk)
                    res["name"] = t["name"]
                    _gate_outcomes.append(res)
                    if res["outcome"] != "birth":
                        logger.info(
                            f"[promote/birth gate/{_gate_mode}] '{t['name']}' → {res['outcome']}"
                            + (" (re-promotion over a Retired tombstone = first crossing, #655 E)"
                               if _prior_is_tombstone else "")
                            + (f" (target: {res['join_target']})" if res.get("join_target") else "")
                            + f" rs={res['rs_avg']} traj5={res['traj5']} sightings={res['sightings']}")
                        # ACT only on a FIRST crossing. A carve-out re-evaluation
                        # is maintenance of a theme already live — and in prod it
                        # draws `join` against ITSELF (the board holds last
                        # night's promotion at overlap 1.00); acting on that would
                        # cancel a re-promotion 'on' never gated (it only consults
                        # first crossings). Which verdicts act in which mode:
                        # theme_birth_gate.BIRTH_GATE_ACTED_OUTCOMES.
                        if _first_crossing and gate_acts_on(_gate_mode, res["outcome"]):
                            n_gated_out += 1
                            continue
                        # not acted on in this mode: fall through — the cohort
                        # promotes exactly as today.
            # #530: resolve description BEFORE the write — unchanged cohort ⇒ preserve the
            # existing thesis instead of tonight's freshly re-generated shadow_v2 text. Uses
            # prior_desc_map (tombstone-skipping), NOT prior_map (immediately-prior, days_active).
            _prior_desc = prior_desc_map.get(t["name"])
            desc = _resolve_promoted_theme_description(
                t.get("thesis"), f"Graduated from the shadow lane ({len(members)} members).",
                members, _prior_desc.get("description") if _prior_desc else None,
                _prior_desc.get("tickers") if _prior_desc else None,
                prior_theme_date=_prior_desc.get("theme_date") if _prior_desc else None,
                prior_stage=_prior_desc.get("stage") if _prior_desc else None, today=today)
            t["description"] = desc   # keep the ecosystem mapper's input (below) consistent
            attempted.append(t["name"])
            wrote = await _upsert_promoted_theme(
                conn, t["name"], members, desc, desc, today,
                rs_avg=rs_avg, prior_days_active=prior_days_active,
                pct_above_20sma=breadth_above_sma20(
                    [_score_row_by_tk[tk] for tk in set(members) if tk in _score_row_by_tk]))
            if wrote:
                n += 1
                written.append(t)
                if prior is None:          # first crossing into live under this name
                    new_grads.append(t["name"])
        # "Wrote 0" is not "lost" (2026-12-30 false page): the upsert returns False when the name
        # already has its own row for tonight (the ON CONFLICT guard). So before the zero-write
        # alarm, READ the table. Only on that path — the normal night makes no extra query.
        missing: list[str] = []   # reached the write, yet no row of any source / stage for tonight
        n_already = 0             # reached the write, and tonight's row is there
        table_unread = False
        if n == 0 and attempted:
            names = list(dict.fromkeys(attempted))
            try:
                have = {r["name"] for r in await conn.fetch(
                    "SELECT name FROM mi_themes WHERE theme_date=$1 AND name=ANY($2)",
                    today, names)}
                missing = [nm for nm in names if nm not in have]
                n_already = len(names) - len(missing)
            except Exception as e:
                logger.warning("[promote] could not read tonight's mi_themes rows to check a "
                               "zero-write run - paging: %s", e)
                table_unread = True
                missing = names   # unverified: page them, worded as unchecked
        await log_audit_event(
            "shadow_themes_promoted",
            summary=f"Graduated {n} shadow cohort(s) into live mi_themes ({len(new_grads)} new)"
                    + (f" — {n_gated_out} held at the birth gate" if n_gated_out else "")
                    + (f" — {n_guard_held} held under the member floor after a cooldown/exclusion strip"
                       if n_guard_held else "")
                    + (f" — {n_already} already had their own row tonight" if n_already else ""),
            detail=f"promoted={[t['name'] for t in themes]} new={new_grads}"
                   + (f" gated={[o['name'] for o in _gate_outcomes if o['outcome'] != 'birth']}"
                      if n_gated_out else ""))
    if _gate_outcomes:
        from agents.market_intelligence.theme_birth_gate import audit_gate_outcomes
        await audit_gate_outcomes("promote", _gate_outcomes, today, mode=_gate_mode)
    logger.info("[promote] graduated %d shadow cohort(s) into mi_themes", n)
    # Self-verify (#370 systematic-failure-guard) — the nightly run confirms ITSELF, no human in the
    # loop. SILENT-FAILURE (cohorts qualified but 0 written) -> alert, never a silent degrade.
    # SUCCESS -> a one-line operator confirm so "it fired" is visible (silent success is invisible).
    from agents.market_intelligence.briefing import send_telegram_message
    # The alarm is a cohort that is LOST: not held on purpose (birth gate / #491 U2 member floor —
    # those never reach `attempted`) and with no row for tonight (`missing`, read above). A run that
    # wrote nothing because every name already has its row is silent; a failed read still pages.
    if missing:
        await log_audit_event(
            "shadow_promotion_silent_failure",
            summary=f"{len(cohorts)} shadow cohort(s) qualified but 0 graduated",
            detail=f"qualified={[c['name'] for c in cohorts]} "
                   + (f"unchecked={missing}" if table_unread else f"missing={missing}"))
        named = ", ".join(missing[:6]) + (f" +{len(missing) - 6} more" if len(missing) > 6 else "")
        problem = (f"could not read the theme table to check that {len(missing)} cohort(s) are there"
                   if table_unread else
                   f"{len(missing)} cohort(s) have no theme row for tonight")
        await send_telegram_message(
            f"⚠️ Theme graduation RAN but wrote 0 rows, and {problem}: {named}. "
            f"Check the shadow_promotion_silent_failure audit.")
    elif new_grads:
        # Noise fix (operator 7/7): ping ONLY on a genuine NEW shadow→live crossing, and NAME it.
        # Re-promotions of already-live cohorts are steady-state maintenance (still logged in the
        # shadow_themes_promoted audit above) — not actionable, so no Telegram. (Was: fired every
        # nightly run because established cohorts keep re-qualifying → "1 theme graduated" nightly.)
        # #479 (operator 2026-08-12: "can we combine these msg"): when the nightly chain passes a
        # changelog, the graduation is FOLDED into the themes state-change message (same event
        # class — a new live theme) instead of a standalone ping seconds apart. The standalone
        # send remains for callers with no changelog (nothing goes silent).
        if changelog is not None:
            changelog.extend({"type": "theme_graduated", "theme": name} for name in new_grads)
        else:
            n_new = len(new_grads)
            _named = ", ".join(new_grads[:6]) + (f" +{n_new - 6} more" if n_new > 6 else "")
            await send_telegram_message(
                f"🎓 {n_new} theme(s) NEWLY graduated shadow→live: {_named}. `/themes`.")
    # ADR 0032: map promoted themes to ecosystems AT promotion. This job runs
    # AFTER run_theme_engine's ensure hook (17:05 vs 17:03), so without this
    # every new promote sat E-UNASSIGNED on the board until the next nightly
    # self-heal (4 themes, 2026-07-16).
    if written:
        await _map_ecosystems_nonfatal(written, "promote")
    return n


async def promote_candidate_by_name(name_query: str, today, parent_theme: str | None = None) -> dict:
    """Operator-driven SINGLE-candidate promotion — the manual `/promotetheme` version of
    `promote_shadow_themes`. Looks up the shadow candidate whose name matches `name_query`
    (case-insensitive substring; an exact match disambiguates), validates >= _PROMOTE_MIN_MEMBERS,
    canonicalizes vs live themes, and upserts ONE mi_themes row (source='shadow_promoted', same as the
    nightly auto-promote). Returns a status dict for the Telegram confirm.

    The promoted theme then behaves EXACTLY like any other (operator 6/29, verified): the daily
    discovery re-writes it via `_canonicalize_theme_names`'s ticker-set match while its cohort
    co-moves, and the 7d recency cap ages it out only if the cohort dissolves. No special treatment,
    no pinning. The audit row records THAT it was operator-promoted; the lifecycle is identical.

    `parent_theme` (2026-12-03): the promoted row is born as a SUB-THEME of that live theme —
    his "Promote as sub-theme" tap on a judge-named page; the typed command and the plain
    one-tap button never pass it.

    status ∈ {'promoted', 'noop' (matched an existing live theme — left intact), 'not_found',
              'ambiguous', 'too_few'}."""
    from agents.market_intelligence.db import get_shadow_theme_candidates
    q = (name_query or "").strip().strip('"').strip()
    if not q:
        return {"status": "not_found", "available": []}
    # include_probe=True: the operator one-tap IS the sanctioned graduation path for
    # source='coverage_probe' cohorts (S3 carve-out, fork F-C surface-only) — the nightly
    # auto-promote above never sees them; this deliberate human tap may.
    cands = await get_shadow_theme_candidates(days=7, include_probe=True)
    # Word-based match: every query word must appear in the candidate name (case-insensitive). More
    # forgiving than a literal substring — "rare orphan biotech" matches "Rare & Orphan Biotech ..."
    # (the literal "& " between the words would defeat a raw substring search).
    q_words = q.lower().split()
    matches = [c for c in cands if all(w in (c.get("name") or "").lower() for w in q_words)]
    if not matches:
        return {"status": "not_found", "available": [c["name"] for c in cands[:8]]}
    if len(matches) > 1:
        exact = [c for c in matches if (c.get("name") or "").lower() == q.lower()]
        if len(exact) == 1:
            matches = exact
        else:
            return {"status": "ambiguous", "matches": [c["name"] for c in matches]}
    cand = matches[0]
    members = list(cand.get("tickers") or [])
    if len(members) < _PROMOTE_MIN_MEMBERS:
        return {"status": "too_few", "name": cand["name"], "n_members": len(members)}
    pool = await get_pool()
    async with pool.acquire() as conn:
        # description mirrors thesis for the ecosystem mapper (same reason as
        # promote_shadow_themes — the mapper reads description, never thesis).
        themes = [{"name": cand["name"], "tickers": members, "thesis": cand.get("thesis"),
                   "description": cand.get("thesis")}]
        await _canonicalize_theme_names(conn, themes, today)   # converge to a live name if the set exists
        t = themes[0]
        # #554: same stray-day fix as promote_shadow_themes above — single round
        # trip preserved (this is conn.fetch call #1 of the operator-promote path).
        # #580: close + sma_20 on the same completeness-checked rows — the birth breadth below.
        # An intraday /promotetheme must NOT read `today` (no complete run yet; at most a stray
        # on-demand row or two): it reads the latest complete run, the date rs_avg uses. The
        # engine's run tonight then reads this row as the PRIOR night and computes today's —
        # two genuine consecutive readings for the breadth-decay rule.
        _rs_rows = await conn.fetch(f"""
            SELECT ticker, rs_composite, close, sma_20, score_date FROM mi_stock_scores
            WHERE ticker = ANY($1) AND score_date = {latest_complete_score_date_sql()}
        """, t["tickers"])
        # #407: the dict-then-filter was redundant — the query above is already
        # `WHERE ticker = ANY($1)` with these exact tickers, so every returned row is a member
        # by construction. (The BATCH site above genuinely needs its `_rs_by_tk` map: it fetches
        # once for all themes and then indexes per-theme members, which is a different job.)
        _vals = [r["rs_composite"] for r in _rs_rows if r["rs_composite"] is not None]
        rs_avg = sum(_vals) / len(_vals) if _vals else None
        prior = await conn.fetchrow("""
            SELECT days_active FROM mi_themes WHERE name = $1 AND theme_date < $2
            ORDER BY theme_date DESC LIMIT 1
        """, t["name"], today)
        prior_days_active = prior["days_active"] if prior else None
        # #530: a SEPARATE ticker-bearing lookup for the re-mint decision — same reason as
        # promote_shadow_themes (the immediately-prior row is frequently an auto-retire
        # tombstone with `tickers=[]`, which would defeat the set-equality check below).
        prior_desc = await conn.fetchrow("""
            SELECT description, tickers, theme_date, stage FROM mi_themes
            WHERE name = $1 AND theme_date < $2 AND cardinality(tickers) > 0
            ORDER BY theme_date DESC LIMIT 1
        """, t["name"], today)
        desc = _resolve_promoted_theme_description(
            t.get("thesis"), f"Operator-promoted ({len(t['tickers'])} members).", t["tickers"],
            prior_desc.get("description") if prior_desc else None,
            prior_desc.get("tickers") if prior_desc else None,
            prior_theme_date=prior_desc.get("theme_date") if prior_desc else None,
            prior_stage=prior_desc.get("stage") if prior_desc else None, today=today)
        t["description"] = desc   # keep the ecosystem mapper's input (below) consistent
        _parent_kw = ({"parent_theme": parent_theme}
                      if parent_theme and parent_theme != t["name"] else {})
        wrote = await _upsert_promoted_theme(
            conn, t["name"], t["tickers"], desc, desc, today,
            rs_avg=rs_avg, prior_days_active=prior_days_active,
            pct_above_20sma=breadth_above_sma20(_rs_rows), **_parent_kw)
        # 2026-11-24: warn when the nightly RS cut will likely drop members of what he just promoted.
        # Same constants + _rs_rising as the prune; a failed read omits the warning, never the promotion.
        rs_warnings: list[dict] = []
        try:
            _mrs = {r["ticker"]: float(r["rs_composite"]) for r in _rs_rows if r["rs_composite"] is not None}
            # History bounded to the SAME complete date the RS reading uses (a stray on-demand row
            # dated today must not make hist[0] differ from the reading the prune sees).
            _cut = max((r.get("score_date") for r in _rs_rows if r.get("score_date")), default=None)
            _hist = await get_recent_rs_batch(list(t["tickers"]), _cut or today, days=PRUNE_HOLD_WINDOW_SESSIONS)
            _members = {tk: _mrs.get(tk) for tk in t["tickers"]}
            rs_warnings = prune_warnings_for_members(_members, _hist)
        except Exception:  # loud-ok: advisory warning only; promotion proceeds unchanged
            logger.warning("promote: RS prune-warning read failed — warning omitted", exc_info=True)
            rs_warnings = []
        await log_audit_event(
            _OPERATOR_PROMOTED_EVENT,
            summary=(_OPERATOR_PROMOTED_SUMMARY.format(name=t["name"], n=len(t["tickers"]))
                     + ("" if wrote else " — already a live theme, left intact")),
            detail=f"query='{q}' candidate='{cand['name']}' final='{t['name']}' "
                   f"tickers={t['tickers']} cand_source={cand.get('source')}"
                   + (f" parent_theme='{parent_theme}'" if _parent_kw else ""))
    # ADR 0032: same at-promotion ecosystem mapping as the nightly auto-promote
    # (see promote_shadow_themes) — the operator path writes mi_themes outside
    # the engine's ensure hook too.
    if wrote:
        await _map_ecosystems_nonfatal([t], "promote")
    return {"status": "promoted" if wrote else "noop", "name": t["name"],
            "tickers": t["tickers"], "n_members": len(t["tickers"]),
            "canonicalized": t["name"] != cand["name"], "orig_name": cand["name"],
            "rs_warnings": rs_warnings}


async def _validate_new_themes_at_birth(
    new_themes: list[dict],
    changelog: list[dict],
    protected: set[tuple[str, str]] | None,
) -> list[dict]:
    """#266 (operator-signed 2026-06-17): run the SAME `_validate_theme_membership` on each
    newly-DISCOVERED theme's founding members BEFORE persist.

    Root cause (docs/analysis/theme_birth_validation_evidence_2026-06-17.md): the discovery path
    never ran the description-match validator, so a born theme's mismatched members sat ~6d
    (median) until the next Mon/Wed/Fri rescore. This changes WHEN the validator runs, not WHAT
    it checks — the validator's own min-survivor guard (PRUNE_MIN_TICKERS) keeps small/born-bad
    themes intact (identical to Mon/Wed/Fri semantics), and its per-ticker cooldown +
    `ticker_revalidated_out` audit make the strips land at birth (~0d on the re-run latency
    probe). Mutates `new_themes` in place; emits a `theme_birth_validated` roll-up per stripped
    theme. Sequential — new themes per run are few; `_VALIDATION_SEMAPHORE` still bounds
    concurrency inside the validator against other callers."""
    for nt in new_themes:
        tks = list(nt.get("tickers") or [])
        if len(tks) < NEW_THEME_MIN_STOCKS:
            continue
        validated = await _validate_theme_membership(
            nt["name"], tks, changelog, protected=protected,
            thesis=nt.get("description") or nt.get("thesis"))
        if len(validated) != len(tks):
            stripped = sorted(set(tks) - set(validated))
            nt["tickers"] = validated
            logger.info(f"[birth validation #266] '{nt['name']}' stripped at birth: {stripped}")
            await log_audit_event(
                "theme_birth_validated",
                summary=f"Birth-validation stripped {len(stripped)} from new theme '{nt['name']}'",
                detail=f"Removed: {', '.join(stripped)} | kept: {', '.join(validated)}",
            )
    return new_themes


# The validator shows the model the first N characters of a theme's thesis (`_validate_theme_membership`); the merge
# pass sizes the two-description thesis it hands the validator off the same window (`_MERGE_THESIS_HALF_CHARS`).
_VALIDATOR_THESIS_CHARS = 300


async def _validate_theme_membership(
    theme_name: str,
    tickers: list[str],
    changelog: list[dict],
    protected: set[tuple[str, str]] | None = None,
    dissolve_flagged_pair: bool = False,
    thesis: str | None = None,
    mass_flag_out: dict | None = None,
    flagged_out: dict | None = None,
    removable: set[str] | None = None,
) -> list[str]:
    """
    Ask Claude (THEME_MODEL = Sonnet) whether each stock's description is consistent
    with the theme. Removes stocks that clearly don't belong. Runs Mon/Wed/Fri during
    re-scoring.

    removable (#655 move paths, 2026-10-24 — his rulings 2026-10-20 "yes" / 10-21 "Yes"): the
    MOVED-STOCK mode, the fifth and sixth callers (the Pass-2 sector cap's `_admit_rehomed_members`
    and the fail-only fold's `_apply_fold_description_check`). `tickers` is the TARGET's current
    roster PLUS the stocks the move path would admit, and ONLY the names in `removable` may be
    refused — the model sees the whole roster, exactly the prompt an ordinary new member gets
    (judged in the context of the theme's existing members, thesis-aware), but a verdict on an
    EXISTING member is context, not a removal: those members are not being moved and the
    Mon/Wed/Fri rescore owns them. A refused mover is NOT moved (the caller leaves it where it was)
    and gets the same 14-day cooldown on the target an ordinary rejected new member gets, so the
    next night's tape cannot re-propose the pair — but NOT the eviction records, because it was
    never a member: it writes `theme_move_rejected_by_description` instead of
    `ticker_revalidated_out` (the #214 name guard counts >= 3 of those a day as a mass eviction of
    the TARGET's name for 30 days) and a `theme_move_rejected` changelog line instead of
    `ticker_revalidated_out` (the funnel row counts those as F4 removals), and the mass-removal
    tripwire is not consulted (a refused cohort is not a name-is-wrong signal about the target).
    The fail direction is the function's own: an LLM error keeps every input, which for a move
    path is tonight's tape-only admission. None (every pre-existing caller) is byte-identical.

    thesis (#368, 2026-08-04): the theme's OWN description/thesis, when the caller
    has one. Without it the validator judges static business descriptions against
    the theme NAME alone — which evicts a company whose CURRENT driver matches the
    theme but whose legacy classification differs. Evidence: on 7/27 it removed
    WULF + CORZ ("Bitcoin mining facilities…" descriptions) from 'AI Compute & GPU
    Data Center Hosting Operators' — a theme whose stored thesis literally read
    "Bitcoin-miner-to-AI infrastructure" — dissolving the theme and fencing both
    names out for 14d. Garbage theses (_is_garbage) are omitted so a bad
    Perplexity/Haiku description can never shield bad members.

    mass_flag_out (#214 rename-instead-of-strip, 2026-08-26): an out-parameter. When a dict
    is passed AND the flagged set hits `_is_mass_eviction` (>=3 flagged AND >=50% of the
    membership), the removals are SKIPPED — no member is dropped, no 14-day cooldown is
    written — and the dict is populated with {"flagged": [...], "member_count": N}. The
    CALLER then renames the theme. This function deliberately does not rename: it is a
    validator, and the rename needs the caller's run context (loop cap, the theme dict whose
    lineage must be carried, the changelog the engine reads back). Only
    `_rescore_existing_theme` passes it — see the four-caller note below. Passing None (the
    default) is byte-identical to the pre-2026-08-26 behavior.

    ⚠ Scoped to the RESCORE caller on purpose. The other callers keep stripping (the two
    `removable` move-path callers refuse movers, never members — see above):
      * `_validate_new_themes_at_birth` (#266) — a theme being born has no lineage to
        preserve and its members are a proposal, not a cohort with history; the validator's
        own min-survivor guard already keeps small/born-bad themes intact.
      * post-assignment validation — the strip is rejecting stocks the assignment LLM just
        added. The assignment was wrong, not the theme's name; renaming a stable theme
        because one bad assignment was rejected would be backwards.
      * the Arm-B post-merge call — it is called with the MERGED name (#655 d, 2026-10-17:
        the adjudicated name the pass is about to apply, not the winner's old narrower one),
        so a strip there means a member does not fit the name the merge chose; renaming
        that name would fight the pass that just chose it.

    dissolve_flagged_pair (ADR 0025 Arm A, #274 — callers pass merge_arm_enabled()):
    when True and the theme has exactly 2 members, a flagged removal PROCEEDS past the
    min-survivor guard (returning <PRUNE_MIN_TICKERS survivors) so the caller can
    dissolve the theme — the 2-member-immortality fix. The flagged member gets the
    normal 14d cooldown + audit rows below; the survivor gets none. Default False =
    byte-identical legacy behavior (guard skips the removals).

    Model = Sonnet, not Haiku (#213, 2026-06-06): Haiku misread narrowing
    momentum/driver qualifiers in theme names (the "AI" in "AI Memory & Storage")
    as membership filters and falsely evicted core sector members (SNDK/SIMO NAND
    flash, AXTI optical). The isolating eval (scripts/eval_theme_validation_model.py)
    showed Sonnet on the SAME prompt keeps those names while still removing genuine
    mismatches (CAR wrong-industry; XOM/CVX integrated-majors from a pure-play frac
    theme) — deterministic across 4 runs. Operator-protected (bypassed-cooldown)
    pairs are additionally shielded from removal regardless of model.

    This catches stocks that were added before descriptions existed or were incorrectly
    clustered (e.g. AGRO ending up in an IP Licensing theme).
    """
    from agents.market_intelligence.universe import TICKER_DESC

    if len(tickers) < 2:
        return tickers

    # Include ALL tickers — described ones get their description, undescribed ones
    # are identified by ticker symbol alone (the model knows CAR=Avis, UBER=rideshare, etc.)
    # Previously, undescribed tickers were silently kept, making validation blind to them.
    stock_lines_parts = []
    for tk in tickers:
        desc = TICKER_DESC.get(tk)
        if desc:
            stock_lines_parts.append(f"- {tk}: {desc}")
        else:
            stock_lines_parts.append(f"- {tk}: (use your knowledge of this ticker)")
    stock_lines = "\n".join(stock_lines_parts)

    # #368: include the theme's own thesis when the caller supplied a sane one —
    # membership is judged against what the theme IS ABOUT, not its name alone.
    _thesis = (thesis or "").strip()
    thesis_block = ""
    thesis_instruction = ""
    if _thesis and not _is_garbage(_thesis):
        thesis_block = f"Theme thesis: {_thesis[:_VALIDATOR_THESIS_CHARS]}\n\n"
        thesis_instruction = (
            "Judge against the THESIS above, not the theme name alone: a stock whose "
            "CURRENT driver matches the thesis BELONGS even when its legacy industry "
            "label differs (e.g. a company repurposing its existing infrastructure "
            "for the theme's driver, as described by the thesis).\n"
        )

    prompt = (
        f"Theme: \"{theme_name}\"\n\n"
        + thesis_block +
        f"Stocks in this theme:\n{stock_lines}\n\n"
        f"Identify stocks that DO NOT BELONG in this theme.\n"
        f"A stock does not belong if its core business is in a DIFFERENT INDUSTRY than the theme — "
        f"e.g. a car rental company in a data center theme, a mining company in a biotech theme, "
        f"a retailer in a semiconductor theme. Be DECISIVE: wrong industry = remove. "
        f"Do not keep a stock just because you are unsure — if the business sector clearly differs "
        f"from the theme, flag it.\n"
        + thesis_instruction +
        f"\nReturn JSON only: {{\"remove\": [\"TICKER1\", \"TICKER2\"]}} or {{\"remove\": []}} if all belong."
    )

    try:
        client = _get_anthropic_client()
        # Semaphore + single retry on 429 — matches the ep_detector pattern and
        # stops the asyncio.gather fan-out from detonating the 50 rpm org limit.
        import random
        async with _VALIDATION_SEMAPHORE:
            # Three attempts with escalating backoff: 30–45s, then 60–90s.
            # 50 rpm org limit refills continuously, so even a single long wait
            # frees budget reliably — previous 8–12s waits were too short when
            # other pipeline callers (descriptions, discovery) were also active.
            backoffs = [(30, 15), (60, 30)]
            for attempt in range(3):
                try:
                    resp = await client.messages.create(
                        model=THEME_MODEL,
                        max_tokens=max_tokens_for("theme_validation"),
                        # thinking ON since 2026-10-09 (#693): cut, the verdicts were
                        # noisy run to run; the ceiling carries thinking headroom so a
                        # thinking pass cannot eat the whole budget (the #575 failure).
                        # See shared/llm_thinking.py.
                        system="You are a JSON API. Respond with valid JSON only. No prose, no markdown, no explanation.",
                        messages=[{"role": "user", "content": prompt}],
                    )
                    break
                except anthropic.RateLimitError:
                    if attempt == len(backoffs):
                        raise
                    base, jitter = backoffs[attempt]
                    wait = base + random.random() * jitter
                    await log_audit_event(
                        "anthropic_rate_limited",
                        summary=f"Validation rate-limited for '{theme_name}' — retry {attempt+1}/{len(backoffs)} in {wait:.0f}s",
                        detail=f"429 on {THEME_MODEL}",
                    )
                    await asyncio.sleep(wait)
        # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
        from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
        await log_anthropic_call_safe(model=THEME_MODEL, caller="theme_validation",
                                       response=resp)
        # Defensive extraction — the model occasionally returns non-text blocks
        # or empty content, which previously surfaced as cryptic parse errors.
        if not resp.content:
            raise ValueError("empty validation response")
        raw = first_text(resp).strip()  # #544: never content[0]
        if not raw:
            raise ValueError(
                f"validation returned no text (stop_reason={resp.stop_reason}, "
                f"blocks={content_block_types(resp)})")
        # Strip code fences if present
        if raw.startswith("```"):
            parts = raw.split("\n", 1)
            raw = parts[1].rstrip("` \n").strip() if len(parts) > 1 else raw.strip("` ")
        # Extract the outermost JSON object by tracking brace depth.
        # The naive r'\{[^{}]*\}' regex fails when the model adds nested objects
        # (e.g. {"remove": [], "notes": {"why": "..."}}) because [^{}] stops
        # at the inner brace. Brace-depth tracking handles arbitrary nesting.
        raw = _extract_json_object(raw)
        result = json.loads(raw)
        remove_val = result.get("remove") or []  # guard against "remove": null
        to_remove = {tk.upper() for tk in remove_val if isinstance(tk, str)}
        # #655 move paths: only the movers may be refused — a verdict on the existing roster is
        # context the model was shown, never a removal here (`removable` in the docstring).
        if removable is not None:
            to_remove &= {tk.upper() for tk in removable}

        # ── Mass-removal tripwire (#214) — AUDIT-ONLY, no behavior change ───
        # When validation flags >=50% of a theme's members (and >=3 names), the
        # historical cause is the theme NAME being narrower than the cluster it
        # labels (e.g. 12 integrated majors evicted from "Pure-Play Hydraulic
        # Fracturing" 2026-06-08 — the removals were CORRECT given the name; the
        # NAME was the defect). Surface that signature for the operator instead
        # of letting it masquerade as a generic cooldowns_per_day L2 anomaly.
        # Removals still proceed unchanged — validation-prompt behavior changes
        # are #215's gated lane. Not consulted in the moved-stock mode: refused movers were never
        # members, so they say nothing about the TARGET's name (and the row would block that
        # name for 30 days in `_name_recently_mass_evicted`).
        if removable is None and len(to_remove) >= max(3, len(tickers) // 2):
            await log_audit_event(
                "validation_mass_removal_name_suspect",
                summary=_MASS_REMOVAL_SUMMARY_FMT.format(
                    theme=theme_name, n_flagged=len(to_remove), n_members=len(tickers)),
                detail=f"Flagged: {', '.join(sorted(to_remove))}",
            )

        # ── Operator-protection shield (#213) ───────────────────────────────
        # If the operator explicitly bypassed a (ticker, theme) cooldown, they
        # have ruled that this ticker BELONGS in this theme. The validator must
        # never re-remove it — otherwise the next Mon/Wed/Fri run silently
        # undoes the operator's correction (SNDK/SIMO re-stripped from
        # "AI Memory & Storage" on the narrowing "AI" qualifier). The shield is
        # additive + fails open: a DB error here leaves to_remove untouched.
        # #601: the set is keyed on theme IDENTITY — `get_operator_protected_set`
        # emits each pair under every name in the theme's persisted rename
        # lineage, so a ruling filed under a name #214 later renamed still matches.
        if to_remove:
            try:
                # #217: run-level callers pass the protected set (fetched once per
                # run); the fallback fetch keeps direct calls + tests working.
                if protected is None:
                    protected = await get_operator_protected_set()
                shielded = {tk for tk in to_remove if (tk, theme_name) in protected}
                if shielded:
                    to_remove -= shielded
                    for tk in sorted(shielded):
                        logger.info(
                            f"Theme '{theme_name}': KEPT {tk} — operator-protected "
                            f"(bypassed cooldown), validator removal vetoed"
                        )
                    await log_audit_event(
                        "validation_removal_shielded",
                        summary=f"{len(shielded)} operator-protected ticker(s) kept in '{theme_name}': {', '.join(sorted(shielded))}",
                        detail="Bypassed cooldown = operator ruled membership; re-removal vetoed (#213)",
                    )
            except Exception as e:
                logger.warning(f"Operator-protection shield lookup failed for '{theme_name}': {e}")

        # ── #214 RENAME INSTEAD OF STRIP (2026-08-26) ───────────────────────
        # Judged AFTER the operator-protection shield on purpose: the shield is the
        # operator ruling that those members DO belong, so a set that only reaches the
        # signature by counting shielded names is not a mass eviction.
        # Ordered BEFORE the min-survivor guard on purpose too: the guard's own escape
        # ("would drop below 2 survivors -> skip the removals") is what silently swallowed
        # the 42/42 flag on 'Independent Oil Refiners' 08-19 — zero cooldown rows written,
        # theme retired the next day anyway, nothing renamed and nothing learned. That
        # shape is the loudest possible name-is-wrong signal and must reach the rename.
        if mass_flag_out is not None and _is_mass_eviction(len(to_remove), len(tickers)):
            mass_flag_out["flagged"] = sorted(to_remove)
            mass_flag_out["member_count"] = len(tickers)
            logger.info(
                f"Theme '{theme_name}': {len(to_remove)}/{len(tickers)} flagged — "
                f"#214 mass-eviction signature; removals SKIPPED, caller renames instead")
            return tickers

        # Never remove so many that the theme drops below minimum — EXCEPT the
        # ADR 0025 Arm A flagged-pair case (dissolve_flagged_pair=True + exactly
        # 2 members): the removal proceeds so the CALLER can dissolve the theme
        # on validation evidence instead of the pair living forever behind this
        # guard. A ≥3-member theme is never dissolved here (narrow by design).
        # #655 move paths (2026-10-24 review fix): the guard is for the REMOVAL mode. In the
        # moved-stock mode a refusal never shrinks the target's roster (only movers are refusable),
        # so a 1-member target must not admit a refused mover through it.
        survivable = [t for t in tickers if t not in to_remove]
        if removable is None and len(survivable) < PRUNE_MIN_TICKERS:
            if not (dissolve_flagged_pair and len(tickers) == 2 and to_remove):
                if flagged_out is not None:
                    # #727: tell the caller what validation WANTED to remove (guard skipped it)
                    flagged_out["flagged"] = sorted(to_remove)
                logger.warning(
                    f"Theme '{theme_name}': re-validation would drop below {PRUNE_MIN_TICKERS} tickers — skipping removals"
                )
                return tickers
            logger.info(
                f"Theme '{theme_name}': flagged pair — removal proceeds for Arm A dissolve (ADR 0025)"
            )

        if to_remove:
            for tk in to_remove:
                if tk in tickers:
                    desc = TICKER_DESC.get(tk, "")
                    if removable is not None:
                        # #655 move paths: a REFUSED MOVER, not an evicted member — its own
                        # records (docstring: the #214 name guard and the funnel's F4 count both
                        # read the eviction shapes). The cooldown below is the same.
                        changelog.append({
                            "type": "theme_move_rejected",
                            "theme": theme_name,
                            "ticker": tk,
                            "reason": f"description inconsistent with theme '{theme_name}'",
                        })
                        logger.info(
                            f"Theme '{theme_name}': NOT moving {tk} in — description '{desc}' "
                            f"does not match theme (#655 move check)"
                        )
                        await log_audit_event(
                            THEME_MOVE_REJECTED_BY_DESCRIPTION,
                            summary=_MOVE_REJECTED_SUMMARY_FMT.format(tk=tk, theme=theme_name),
                            detail=(f"Description: '{desc}' — validation ({THEME_MODEL}) flagged as not "
                                    f"matching theme; the move path left it where it was"),
                        )
                    else:
                        changelog.append({
                            "type": "ticker_revalidated_out",
                            "theme": theme_name,
                            "ticker": tk,
                            "reason": f"description inconsistent with theme '{theme_name}'",
                        })
                        logger.info(
                            f"Theme '{theme_name}': removed {tk} — description '{desc}' "
                            f"does not match theme"
                        )
                        # Persistent audit record — survives image rebuilds, queryable from Telegram
                        await log_audit_event(
                            "ticker_revalidated_out",
                            summary=_REMOVAL_SUMMARY_FMT.format(tk=tk, theme=theme_name),
                            detail=f"Description: '{desc}' — validation ({THEME_MODEL}) flagged as not matching theme",
                        )
                    # Write 14-day cooldown so the stock can't be re-assigned immediately
                    count = await add_validation_cooldown(
                        tk, theme_name,
                        reason=f"Description '{desc}' does not match theme",
                    )
                    await log_audit_event(
                        "validation_cooldown_triggered",
                        summary=f"{tk} → '{theme_name}' cooldown 14d (removal #{count})",
                        detail=f"Description: '{desc}'",
                    )
                    # NOTE: do NOT auto-persist to mi_theme_exclusions here.
                    # Previously tried (commit d07a363), deliberately reverted (commit f0372ef)
                    # because bad yfinance descriptions caused TSEM to be permanently banned
                    # from semiconductor theme. Validation is in-memory only — re-runs Mon/Wed/Fri.
                    # The real fix for same-run re-assignment is covered_tickers including
                    # Fading themes (so validation-removed tickers don't appear as uncovered).
            return [t for t in tickers if t not in to_remove]

        logger.debug(f"Theme '{theme_name}': validation kept all {len(tickers)} tickers")
        return tickers

    except anthropic.RateLimitError as e:
        # Retry already exhausted — this is a rate-limit failure, NOT a parse error.
        # Mislabeling as "parse error" sent us down a days-long wrong-cause chase; be explicit.
        logger.error(f"Theme '{theme_name}': validation rate-limited (final) — keeping all tickers")
        await log_audit_event(
            "validation_rate_limited",
            summary=f"Validation rate-limited for '{theme_name}' — tickers unchanged",
            detail=f"RateLimitError after retry: {e}",
        )
        return tickers
    except Exception as e:
        # #273: credit exhaustion would silently keep all tickers (validation
        # degraded) with no alert. Detect + alert (deduped) before the fail-open.
        # Ordered before the rate-limit branch — is_credit_error excludes 429.
        from agents.market_intelligence.llm_health import maybe_alert_credit_exhausted
        await maybe_alert_credit_exhausted("theme validation", e)
        # Defensive: some anthropic SDK versions raise subclasses or proxies that
        # escape the anthropic.RateLimitError clause above. Route any rate-limit
        # error here so the audit log gives the correct cause — mislabeling 429s
        # as "parse errors" previously cost days of wrong-cause debugging.
        if isinstance(e, anthropic.RateLimitError) or type(e).__name__ == "RateLimitError":
            logger.error(f"Theme '{theme_name}': validation rate-limited (fell through to Exception) — keeping all tickers")
            await log_audit_event(
                "validation_rate_limited",
                summary=f"Validation rate-limited for '{theme_name}' — tickers unchanged",
                detail=f"RateLimitError after retry (caught via Exception fallback): {e}",
            )
            return tickers
        # Transient failures — Anthropic 5xx, network blips, timeouts. These resolve
        # by themselves on the next Mon/Wed/Fri rerun, so route to a non-`_error`
        # event_type that doesn't trip the L1 silent_audit_error_window invariant.
        # Real bugs (parse errors, unexpected schema) still hit `validation_error`.
        raw_snippet = locals().get("raw", "<not set>")[:200]
        if isinstance(e, _THEME_TRANSIENT_EXC):
            logger.warning(
                f"Theme '{theme_name}': validation transient failure "
                f"({type(e).__name__}: {e}) — keeping all tickers, will retry next run."
            )
            await log_audit_event(
                "validation_api_failure",
                summary=f"Validation API failure for '{theme_name}' — tickers unchanged",
                detail=f"{type(e).__name__}: {e}",
            )
            return tickers
        # Log the raw response so silent failures are diagnosable — this bug cost days of work
        logger.error(
            f"Theme '{theme_name}': re-validation FAILED ({type(e).__name__}: {e}) — "
            f"keeping all tickers. Raw validation response: {raw_snippet!r}"
        )
        await log_audit_event(
            "validation_error",
            summary=f"Validation parse error for '{theme_name}' — tickers unchanged",
            detail=f"{type(e).__name__}: {e} | raw={raw_snippet!r}",
        )
        return tickers


def _check_description_quality(
    name: str, tickers: list[str], description: str | None,
) -> tuple[bool, str]:
    """Validate Sonnet-generated theme description for the bug class caught
    2026-05-26 (GLW report on 'LOVE SEAT' hallucination). Returns (ok, reason).

    Three rules per advisor 2026-05-26 review, calibrated against 30d
    corpus of 26 two-member Accelerating/Mainstream themes (27% clear
    noise rate — fix shape is description guard, not 2-member cap):

      A. Concat detection — substring `"{T1} {T2}"` or `"{T2} {T1}"`
         indicates Sonnet treated two distinct tickers as one entity.
         Catches "LOVE SEAT" / "WLTH LIFE". Legit descriptions use
         "Datadog (DDOG) and Fortinet (FTNT)" style which has `and`,
         comma, or parenthetical between symbols — won't false-positive.

      B. At-least-one-member-mentioned — description must reference
         AT LEAST ONE theme ticker. Catches CLMT/CF themes where
         Sonnet's description talks about LYB/BW/DOW (totally wrong
         stocks). Strict "no non-members" would false-positive on
         legitimate peer-context mentions; relaxed lower bound avoids
         that while catching the categorical-mismatch class.

      C. Empty-description block — empty/whitespace-only description
         can't advance past Nascent. 5/5 empty-description themes in
         the 30d sample were reaching Accelerating without validation;
         this rule is load-bearing.
    """
    if not description or not description.strip():
        return False, "empty_description"

    descr = description
    # Need ticker tokens; uppercase + word-boundary-safe matching
    ticker_set = {t.upper() for t in tickers if t}
    if len(ticker_set) < 2:
        # Sub-2 themes are rare in active state but possible — concat
        # check is N/A. Only the at-least-one rule applies. Empty
        # already handled above.
        for t in ticker_set:
            if t in descr.upper():
                return True, ""
        return False, "no_member_ticker_mentioned"

    # Rule A: concat detection
    descr_upper = descr.upper()
    ticker_list = sorted(ticker_set)
    for i, t1 in enumerate(ticker_list):
        for t2 in ticker_list[i + 1:]:
            if f"{t1} {t2}" in descr_upper or f"{t2} {t1}" in descr_upper:
                return False, f"ticker_concat:{t1}_{t2}"

    # Rule B: at least one member mentioned
    if not any(t in descr_upper for t in ticker_set):
        return False, "no_member_ticker_mentioned"

    return True, ""


# ── #214 — a too-narrow NAME is renamed, not paid for by evicting the members ──
#
# 2026-08-26. The tripwire below has been correctly identifying this failure since
# 2026-06-09 and we kept responding to it the wrong way round: on the mass-eviction
# signature we DELETED the members so they would fit the name. The name is the defect —
# the removals are correct GIVEN the name — so the response is to rename the theme to
# describe the cluster it actually holds.
#
# Evidence it recurs and that stripping does not end it (docs/analysis/
# theme_mass_eviction_2026-08-26.md): the SAME energy block tripped this signature three
# times in ten days under three different theme names — 'Oilfield Equipment & Contract
# Drilling Services' 9/16 on 08-17, 'Independent Oil Refiners' 42/42 on 08-19,
# 'Oil Refining & Marketing' 17/24 on 08-26 (17 regulated utilities and midstream
# operators, none of which refines or markets petroleum). After the 08-26 strip the theme
# REFILLED to 46 members, mostly upstream producers, i.e. re-armed to strip again.
MASS_EVICTION_MIN_LEAVERS = 3

# LOOP CAP. A theme minted by one of these renames may NOT be renamed again for this many
# days — rename -> still mismatched -> rename again is the loop this guard exists to stop.
# 14 days is not a new number: it is the window `_canonicalize_theme_names` (#59) already
# uses for the analogous name-stability decision, and the same 14 days as the validation
# cooldown a strip would have written. Judgement call, stated: on cap exhaustion the theme
# is NEITHER renamed NOR stripped — stripping is the documented-wrong response, so falling
# back to it on the cap would reintroduce exactly the defect. The members stay, the tripwire
# still fires, and a `theme_rename_cap_reached` row asks the operator to look.
RENAME_LOOP_CAP_DAYS = 14

_RENAME_SUMMARY_FMT = (
    "'{old}' renamed to '{new}' — validation flagged {n_flagged}/{n_members} members, "
    "name was narrower than the cluster (#214)"
)


def _is_mass_eviction(n_flagged: int, member_count: int) -> bool:
    """The #214 mass-eviction signature: >=3 flagged AND >=50% of the membership.

    Byte-identical to `health_checks._is_mass_eviction` (pinned by
    tests/test_theme_rename_on_mass_flag.py) — that check EXCLUDES this class from the
    prune-quality signature for the same reason this module now renames on it: it is a
    validation strip driven by a name defect, not a per-member RS decision.

    Deliberately NOT the same predicate as the audit tripwire below it, which fires on
    `>= max(3, len(tickers) // 2)`. Floor division makes the tripwire slightly LOOSER on
    odd membership counts (3 of 7 trips it; 3*2 >= 7 is false). The tripwire is audit-only
    and stays exactly as it was — a rename mutates a live theme, so it takes the strict
    >=50% reading of the signature, never the looser one.
    """
    return n_flagged >= MASS_EVICTION_MIN_LEAVERS and n_flagged * 2 >= member_count


def _rename_summary_pattern(new_name: str) -> str:
    """LIKE pattern matching a rename INTO `new_name`, built from the shared summary
    format so producer and matcher cannot drift (the `_mass_evicted_patterns` idiom)."""
    return _RENAME_SUMMARY_FMT.format(
        old="%", new=new_name, n_flagged="%", n_members="%")


async def _recently_renamed_on_mass_flag(
    theme_name: str, days: int = RENAME_LOOP_CAP_DAYS, conn=None
) -> bool:
    """LOOP CAP: True when `theme_name` is itself the PRODUCT of a mass-flag rename inside
    the window — i.e. renaming it again would be the second hop of a rename loop.

    Keyed on the NEW name, which is what makes this a chain check rather than a per-name
    rate limit: A -> B on day 0 means B cannot become C until day 14, no matter how the
    cluster drifts underneath it. Fails CLOSED (returns True, no rename) on a DB error —
    unlike the #214 inheritance guard, which fails open. The asymmetry is deliberate: an
    inheritance guard failing open costs a bad name, this failing open costs an unbounded
    rename loop, and a skipped rename is recoverable on the next run.
    """
    pattern = _rename_summary_pattern(theme_name)
    try:
        async def _run(c):
            return await c.fetchrow(
                """
                SELECT 1 FROM mi_audit_log
                WHERE event_type = 'theme_renamed_on_mass_flag'
                  AND summary LIKE $1
                  AND created_at > NOW() - ($2 || ' days')::interval
                LIMIT 1
                """,
                pattern, str(days),
            )
        if conn is not None:
            return await _run(conn) is not None
        pool = await get_pool()
        async with pool.acquire() as c:
            return await _run(c) is not None
    except Exception as e:
        logger.warning(
            f"#214 rename loop-cap lookup failed for '{theme_name}' — failing CLOSED "
            f"(no rename this run): {e}")
        return True


async def _rename_theme_to_fit_cluster(
    theme_name: str,
    tickers: list[str],
    thesis: str | None,
    flagged: list[str],
) -> tuple[str, str] | None:
    """Name the cluster this theme ACTUALLY holds. Returns (new_name, new_thesis) or None.

    REUSES THE EXISTING NAMING PATH — `_THEME_DISCOVERY_TOOL` (`report_themes`), the same
    schema, the same THEME_MODEL and the same #214 breadth contract on its `name` field
    ("every listed ticker must individually fit this name — if a specific label excludes
    some members, broaden the name or drop those members"). That contract is the whole
    fix, so it must be the SAME string discovery uses, not a second copy that can drift.
    Only the prompt around it is new: one existing cohort to name instead of a pool to
    cluster.

    Single forced tool call (`tool_choice=any`, thinking DISABLED) — no advisor branch and
    no retry loop, so the cost is exactly one bounded Sonnet call per firing (~3 firings in
    the 10 days this fix was written for). Any failure returns None and the caller leaves
    the theme untouched — never a fallback to stripping.
    """
    from agents.market_intelligence.universe import TICKER_DESC

    stock_lines = "\n".join(
        f"  {tk}: {(TICKER_DESC.get(tk) or '(use your knowledge of this ticker)')[:120]}"
        for tk in sorted(tickers)
    )
    thesis_line = ""
    if thesis and not _is_garbage(thesis):
        thesis_line = f"Its stored thesis: {thesis[:300]}\n"

    prompt = f"""A live theme's NAME has become narrower than the group of stocks it holds.
Membership validation just judged {len(flagged)} of its {len(tickers)} members as not
belonging — and validation is RIGHT given the name. The members are not the defect. The
NAME is. Your job is to rename the theme so it describes the cluster it actually holds.

Current (too narrow) name: {theme_name}
{thesis_line}Members validation flagged as not fitting that name: {', '.join(sorted(flagged))}

ALL current members:
{stock_lines}

RULES:
- Report EXACTLY ONE theme, containing EVERY ticker listed above. Do not drop members and
  do not split the group — dropping members to fit a label is the mistake being corrected.
- The new name must fit every one of those tickers individually. If the group genuinely
  spans several sub-industries, name the shared driver at the level that covers them all
  (e.g. a group of refiners, regulated utilities and midstream operators is an ENERGY
  INFRASTRUCTURE group, not a refining group).
- Do NOT go so broad that the name becomes a sector label ("Energy", "Technology"). Name
  the specific thing these companies have in common.
- The thesis must describe what actually drives THIS group.

Do NOT write any free text outside the tool call. Leave `declined` empty."""

    try:
        client = _get_anthropic_client()
        async with _VALIDATION_SEMAPHORE:
            resp = await client.messages.create(
                model=THEME_MODEL,
                max_tokens=max_tokens_for("theme_rename"),
                # thinking ON (2026-09-29): no written-reasoning field left to reason in.
                tools=[_THEME_DISCOVERY_TOOL],
                tool_choice={"type": "any"},
                messages=[{"role": "user", "content": prompt}],
            )
        from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
        await log_anthropic_call_safe(model=THEME_MODEL, caller="theme_rename", response=resp)

        if is_truncated(resp):
            logger.warning(
                f"[#214 rename] '{theme_name}': response TRUNCATED — no rename this run "
                f"({_TRUNCATION_ALARM_NOTE})")
            return None

        blocks = [b for b in resp.content if b.type == "tool_use" and b.name == "report_themes"]
        if not blocks:
            logger.warning(f"[#214 rename] '{theme_name}': no report_themes tool call")
            return None
        proposed = blocks[0].input.get("themes") or []
        if not proposed:
            logger.info(f"[#214 rename] '{theme_name}': model proposed no name")
            return None

        new_name = (proposed[0].get("name") or "").strip()
        new_thesis = (proposed[0].get("thesis") or "").strip()
        if not new_name or len(new_name) > 120:
            logger.warning(f"[#214 rename] '{theme_name}': unusable name {new_name!r}")
            return None
        return new_name, new_thesis
    except Exception as e:
        logger.warning(f"[#214 rename] '{theme_name}': naming call failed — {e}")
        return None


async def _name_is_live(theme_name: str, days: int = 7) -> bool:
    """True when a non-Retired `mi_themes` row already carries this name inside the
    `get_active_themes` liveness horizon. A rename must never land on a name that is
    already a live theme — `mi_themes` is keyed (theme_date, name), so two themes wearing
    one name on the same day collapse into a single upserted row and one of them silently
    loses its members. Fails CLOSED (True = don't take the name)."""
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT 1 FROM (
                    SELECT DISTINCT ON (name) name, stage FROM mi_themes
                    WHERE name = $1 AND theme_date >= CURRENT_DATE - ($2 || ' days')::INTERVAL
                    ORDER BY name, theme_date DESC
                ) latest WHERE stage != 'Retired'
                """,
                theme_name, str(days),
            )
            return row is not None
    except Exception as e:
        logger.warning(f"[#214 rename] live-name check failed for '{theme_name}' — "
                       f"failing CLOSED (name not taken): {e}")
        return True


# ── A name the OPERATOR chose (#651 scenario pages, 2026-12-03) ─────────────────────────────
# His "Rename our theme to X" tap files a request (`mi_theme_rename_requests`); the next run
# applies it in `_rescore_existing_theme` through the SAME `renamed_from` machinery a #214
# rename uses (day counters carried by `_save_themes`, old name tombstoned with a successor
# pointer, lineage edge written — mechanism `operator_rename`). What is new is that the engine
# never takes his name back:
#   * `_canonicalize_theme_names` drops donors he renamed away (night 2 onward, and a
#     same-night re-run), and name-inheritance resolves such a name forward;
#   * `_apply_mass_flag_rename` leaves a theme wearing a name he chose alone (members kept,
#     audit row) — for OPERATOR_NAME_PROTECT_DAYS days, None = for good (HIS CALL: set it to
#     RENAME_LOOP_CAP_DAYS to protect his name for 14 days and then treat it like any other).
OPERATOR_NAME_PROTECT_DAYS: "int | None" = None
_OPERATOR_RENAME_SUMMARY_FMT = "'{old}' renamed to '{new}' — operator request #{req}"


@dataclass
class OperatorRenames:
    """The run's operator-rename state, read ONCE by `_load_operator_renames`.
    `edges` = (old, new, theme night it was saved under) for every persisted `operator_rename`
    edge, oldest first (the ET theme date, never the UTC write clock);
    `requests` = his pending requests keyed by the theme's current name; `tonight` = new -> old
    for requests applied in THIS run (filled from the changelog before the save)."""
    edges: list = field(default_factory=list)
    requests: dict = field(default_factory=dict)
    tonight: dict = field(default_factory=dict)

    @property
    def active(self) -> bool:
        return bool(self.edges or self.requests or self.tonight)

    def is_renamed_away(self, name: str) -> bool:
        """True when the operator renamed a theme OFF this name."""
        return any(old == name for old, _new, _at in self.edges) or name in self.tonight.values()

    def old_name_of(self, name: str, on: "date | None" = None) -> "str | None":
        """The name this operator-chosen name replaced (latest edge), or None. With `on`, only
        an edge written on that day or the day before counts — the counter fallback in
        `_save_themes` is for the rename NIGHT (and its re-runs), never for an unrelated theme
        that happens to be born under the same name months later."""
        if name in self.tonight:
            return self.tonight[name]
        for old, new, at in reversed(self.edges):
            if new != name:
                continue
            at_date = at.date() if hasattr(at, "date") else at
            if (isinstance(on, date) and isinstance(at_date, date)
                    and not (0 <= (on - at_date).days <= 1)):
                return None
            return old
        return None

    def final_name(self, name: str) -> str:
        """Follow old -> new edges to the name he ended on (cycle-safe)."""
        seen = {name}
        while True:
            nxt = next((new for old, new, _at in reversed(self.edges) if old == name), None)
            if nxt is None or nxt in seen:
                return name
            seen.add(nxt)
            name = nxt

    def protects(self, name: str, today: date) -> bool:
        """True when `name` is a name he chose and it is still inside the protection window."""
        for _old, new, at in reversed(self.edges):
            if new != name:
                continue
            if OPERATOR_NAME_PROTECT_DAYS is None:
                return True
            at_date = at.date() if hasattr(at, "date") else at
            return at_date is None or (today - at_date).days < OPERATOR_NAME_PROTECT_DAYS
        return False


async def _load_operator_renames() -> OperatorRenames:
    """ONE read of the operator-rename edges + his pending requests. On an error nothing is
    applied or protected tonight (a pending request stays pending for the next run) and a
    `theme_operator_rename_read_error` row says so — the nightly never goes down for this."""
    try:
        edges = await get_operator_rename_edges()
        pending = await get_pending_theme_rename_requests()
        return OperatorRenames(
            edges=[(e["old_name"], e["new_name"], e.get("theme_date") or e.get("renamed_at"))
                   for e in edges],
            requests={r["theme_name"]: r for r in pending})
    except Exception as e:
        logger.warning(f"[operator rename] read failed — no request applied tonight: {e}")
        await log_audit_event(
            "theme_operator_rename_read_error",
            summary="operator rename state could not be read — requests stay pending, "
                    "no operator-chosen name is protected tonight",
            detail=str(e)[:500])
        return OperatorRenames()


async def _apply_operator_rename(name: str, tickers: list[str], request: dict,
                                 changelog: list[dict]) -> str:
    """Apply his filed rename to a theme being rescored. Returns the name to use: the new one,
    or `name` unchanged with a `theme_rename_request_refused` changelog entry saying why
    (the run then closes the request as refused and the 18:20 job tells him)."""
    new_name = (request.get("new_name") or "").strip()
    req_id = request.get("id")

    def _refused(reason: str) -> str:
        changelog.append({"type": "theme_rename_request_refused", "theme": name,
                          "new_name": new_name, "request_id": req_id, "reason": reason})
        logger.info(f"[operator rename] '{name}' -> '{new_name}' refused: {reason}")
        return name

    if not new_name or len(new_name) > 120:
        return _refused("the requested name is empty or too long")
    if new_name == name:
        return _refused("the theme already has that name")
    if await _name_is_live(new_name):
        return _refused(f"'{new_name}' is already a live theme")
    if await _name_recently_mass_evicted(new_name):
        return _refused(f"'{new_name}' was recently stripped as too narrow a name (#214)")
    changelog.append({"type": "theme_renamed_by_operator", "theme": new_name, "old_name": name,
                      "new_name": new_name, "request_id": req_id, "n_members": len(tickers)})
    await log_audit_event(
        "theme_renamed_by_operator",
        summary=_OPERATOR_RENAME_SUMMARY_FMT.format(old=name, new=new_name, req=req_id),
        detail=(f"Members (kept): {', '.join(sorted(tickers))}; "
                f"source={request.get('source')} page_id={request.get('page_id')}"))
    logger.info(f"[operator rename] '{name}' -> '{new_name}' ({len(tickers)} members kept)")
    return new_name


async def _resolve_operator_rename_requests(
    operator_renames: OperatorRenames, existing: list[dict], changelog: list[dict],
    final_names: set, today: date,
) -> None:
    """Close every request this run saw, AFTER the save (a rename applied in the rescore can
    still be merged or retired away later in the same run — only a name that reached the
    final board counts as applied). Applied -> the old name's ecosystem row is copied to the
    new name. Never raises: a failed close leaves the request pending for the next run."""
    if not operator_renames.requests:
        return
    applied = {e.get("request_id"): e for e in changelog if e.get("type") == "theme_renamed_by_operator"}
    refused = {e.get("request_id"): e.get("reason") for e in changelog
               if e.get("type") == "theme_rename_request_refused"}
    loaded = {t["name"] for t in existing}
    for theme_name, req in operator_renames.requests.items():
        rid, new_name = req["id"], req["new_name"]
        try:
            if rid in applied and new_name in final_names:
                await copy_theme_ecosystem(theme_name, new_name)
                await resolve_theme_rename_request(rid, "applied", today, f"renamed to '{new_name}'")
                continue
            if rid in applied:
                why = "renamed, but the theme was merged or retired later in the same run"
            elif rid in refused:
                why = refused[rid] or "refused"
            elif theme_name not in loaded:
                why = f"'{theme_name}' is no longer a live theme"
            else:
                why = f"'{theme_name}' retired in the same run"
            await resolve_theme_rename_request(rid, "refused", today, why)
            await log_audit_event(
                "theme_rename_request_refused",
                summary=f"operator rename '{theme_name}' -> '{new_name}' not applied: {why}",
                detail=f"request_id={rid}")
        except Exception as e:
            logger.error(f"[operator rename] could not close request #{rid} "
                         f"('{theme_name}' -> '{new_name}'): {e}")


async def _apply_mass_flag_rename(
    name: str,
    tickers: list[str],
    theme: dict,
    mass_flag: dict,
    changelog: list[dict],
    operator_named: bool = False,
) -> str:
    """The #214 response: rename the theme to fit its cluster. Returns the name to use.

    Returns `name` UNCHANGED on every failure path — the members are already kept (the
    validator skipped the removals before calling here), so "no rename" degrades to "a
    theme with a stale name and all its members", never to a strip.

    IDENTITY — what a rename does and does not move (this is the part that makes a rename
    safe rather than a new theme):
      * `mi_themes` is keyed (theme_date, name), so today's row is written under the NEW
        name. Yesterday's rows stay under the old one. Continuity is therefore carried
        explicitly rather than assumed:
        - `days_active` / `consecutive_accelerating` — `_save_themes` looks these up by
          name and would reset them, so the returned theme dict carries `renamed_from` and
          the save path reads the OLD name's counters. Stage carry-forward matters beyond
          tidiness: a rename that reset an Accelerating/Mainstream theme to Nascent would
          drop every member's R4 in-theme bonus, which IS a change to what gets alerted.
        - stage / age / history — `_get_theme_history` and `_count_consecutive_fading`
          already fall back to ticker-overlap (Jaccard >= 0.4) when a name is not found,
          and a rename leaves the ticker set untouched, so they resolve at Jaccard 1.0.
        - the old name gets an explicit Retired tombstone from the engine-drop pass in
          `run_theme_engine`, with `parent_theme` = the new name, so `get_active_themes`
          stops counting it instead of letting it linger for 7 more days as a duplicate of
          the same cohort under two names.
        - `_canonicalize_theme_names` is carved out — see its own docstring; without that
          carve-out it would rename the theme straight back (unchanged ticker set is
          precisely its trigger) and the fix would no-op in prod while passing tests.
        - OPERATOR RULINGS (#601, 2026-09-02) — `mi_theme_exclusions` (bans) and bypassed
          `mi_validation_cooldowns` (protection) are filed under the theme's NAME. Both
          loaders expand across the persisted rename lineage (`mi_theme_renames`, written
          by `_save_themes` off `renamed_from`), so a ruling under the old name still
          applies under the new one. The fuzzy `_themes_are_related` net could NOT cover
          this: a broadening rename ('Oil Refining & Marketing' -> 'Energy Infrastructure')
          shares no word. Nothing is ever written to the exclusions table here.
        - `mi_theme_ecosystems` re-maps on the next save (`_map_ecosystems_nonfatal` fills
          any theme lacking a row).
      * `mi_validation_cooldowns` rows are keyed (ticker, theme-name). None are written on
        this path — that is the whole point — so no member is fenced out of the renamed
        theme. Old NON-bypassed cooldowns under the old name simply expire (deliberately
        not carried — the rename's premise is that the members were right); BYPASSED ones
        are the operator's ruling and follow the lineage (#601).
    """
    flagged = mass_flag.get("flagged") or []
    n_members = mass_flag.get("member_count") or len(tickers)

    # A NAME HE CHOSE is never renamed by the engine (2026-12-03) — before the loop cap and
    # before spending the naming call. Members are already kept; nothing is stripped.
    if operator_named:
        logger.info(f"[#214 rename] '{name}': operator-chosen name — not renamed, not stripped")
        await log_audit_event(
            "theme_rename_skipped_operator_named",
            summary=(f"'{name}': flagged {len(flagged)}/{n_members} but the name is the "
                     f"operator's choice — members kept, no rename"),
            detail=f"Flagged: {', '.join(flagged)}",
        )
        changelog.append({"type": "theme_rename_skipped_operator_named", "theme": name,
                          "flagged": flagged})
        return name

    # LOOP CAP first — before spending the naming call.
    if await _recently_renamed_on_mass_flag(name):
        logger.info(f"[#214 rename] '{name}': loop cap — renamed within "
                    f"{RENAME_LOOP_CAP_DAYS}d already; not renaming, not stripping")
        await log_audit_event(
            "theme_rename_cap_reached",
            summary=(f"'{name}': flagged {len(flagged)}/{n_members} again but renamed "
                     f"within {RENAME_LOOP_CAP_DAYS}d — members kept, no rename"),
            detail=(f"Flagged: {', '.join(flagged)}\n"
                    f"Loop cap: a theme minted by a #214 rename is not renamed again for "
                    f"{RENAME_LOOP_CAP_DAYS} days. Neither renamed nor stripped — the "
                    f"cluster underneath this name needs an operator look."),
        )
        changelog.append({"type": "theme_rename_cap_reached", "theme": name,
                          "flagged": flagged})
        return name

    proposal = await _rename_theme_to_fit_cluster(
        name, tickers, theme.get("description"), flagged)
    if not proposal:
        return name
    new_name, new_thesis = proposal

    if new_name == name:
        logger.info(f"[#214 rename] '{name}': model returned the same name — no rename")
        return name
    if await _name_is_live(new_name):
        logger.warning(f"[#214 rename] '{name}' -> '{new_name}' REFUSED: that name is "
                       f"already a live theme (would collide on (theme_date, name))")
        return name
    if await _name_recently_mass_evicted(new_name):
        # The #214 inheritance guard's own rule, second call site: never move a cohort
        # ONTO a name that itself carries the mass-eviction signature.
        logger.warning(f"[#214 rename] '{name}' -> '{new_name}' REFUSED: target name was "
                       f"itself recently mass-evicted (#214)")
        return name

    # Adopt the fresh thesis ONLY if it would pass the description-quality check
    # (#125). That check caps an Accelerating/Mainstream theme to Nascent when the
    # description names no member — and a stage cap costs every member the R4 +10
    # in-theme bonus, i.e. it WOULD change EP scores. In the normal path this thesis is
    # never the one that ships (validation runs Mon/Wed/Fri, which is also a description
    # refresh day, so `_news_check` regenerates it under the new name); this guard covers
    # the degraded path where Perplexity errors and `existing_desc` is used instead.
    # Failing the check keeps the prior description for one run — cosmetic and
    # self-healing on the next refresh — rather than risking a stage downgrade.
    if new_thesis:
        _ok, _why = _check_description_quality(new_name, list(tickers), new_thesis)
        if _ok:
            theme["description"] = new_thesis
        else:
            logger.info(f"[#214 rename] '{new_name}': fresh thesis not adopted "
                        f"({_why}) — keeping prior description until the next refresh")
    changelog.append({
        "type": "theme_renamed_on_mass_flag",
        "theme": new_name, "old_name": name, "new_name": new_name,
        "flagged": flagged, "n_members": n_members,
    })
    await log_audit_event(
        "theme_renamed_on_mass_flag",
        summary=_RENAME_SUMMARY_FMT.format(
            old=name, new=new_name, n_flagged=len(flagged), n_members=n_members),
        detail=(f"Flagged (KEPT, not removed): {', '.join(flagged)}\n"
                f"Members: {', '.join(sorted(tickers))}\n"
                f"New thesis: {new_thesis}"),
    )
    logger.info(f"[#214 rename] '{name}' -> '{new_name}' "
                f"({len(flagged)}/{n_members} flagged, 0 removed, 0 cooldowns)")
    return new_name


def _rs_rising(hist: list[float]) -> bool:
    """True when a member's recent RS trajectory is RISING.

    `hist` is newest-first (get_recent_rs_batch ordering). Requires
    PRUNE_HOLD_MIN_POINTS points — short history fails closed (not rising), so
    pruning behaves exactly as before for data-poor names. Strict `>`: a flat
    sub-floor name is not an ignition and still prunes on any down-wobble.

    TWO conditions, both required (2026-08-26 — the second one is new):

    1. `hist[0] > hist[-1]` — newest above oldest, the original test.
    2. `hist[0] >= min(hist[1:-1])` — today is not below EVERY intermediate
       reading. Condition 1 alone compares two ENDPOINTS and is blind to
       everything between them, so a collapse whose OLDEST reading happens to
       be a one-day trough scores as "rising": BLDR on 2026-08-25 read
       `[10.0, 13.8, 25.7, 29.4, 29.2, 5.9]` — a 29 → 10 collapse — and was
       held/flagged as rising purely because 10.0 > 5.9. When today sits below
       every reading except the single oldest one, the entire "rise" rests on
       that one anchor point and is an artifact of where the window happened to
       start. The oldest point is the thing being compared AGAINST, so it is
       deliberately excluded from the floor (`hist[1:-1]`, never `hist[1:]`) —
       including it would make the clause vacuous.

    ⚠ NARROW BY CONSTRUCTION, and that is the evidenced choice — condition 2 can
    only ever REMOVE a hold, never add one, so it cannot admit a name the old
    test pruned. Four broader "shape" tests (OLS slope over the window, slope +
    above-median, recent-half vs older-half mean, today vs the median of earlier
    readings) were measured on the SAME data and every one of them BROKE the
    true-hold: the names each stopped holding recovered at 41-58%, i.e. at or
    above the held population's own base rate, while the extra names they
    admitted recovered at 29-35%, well below it. Only this clause separates
    cleanly. Evidence (prod read-only capture, $0, 2026-03-19..2026-08-26; 645
    de-duplicated prune-candidate episodes):
      * held population's 10-session recovery (peak RS >= 50): 52% before,
        53% after — the hold is not weakened.
      * the 12 episodes it stops holding recover at 17% — the collapse class.
      * 0 episodes newly held.
      * IREN + APLD 2026-07-22, the verified ignition pair this hold was built
        for (#368), are STILL held; BLDR above is correctly rejected.
    Replay: `scripts/probes/_rs_rising_shape_replay_2026-08-26.py`.

    ⚠ `health_checks._rs_rising_mirror` mirrors this function and is pinned to it
    by a byte-parity test — change both together or the nightly quality check
    starts flagging prunes the engine never made.
    """
    if len(hist) < PRUNE_HOLD_MIN_POINTS or hist[0] <= hist[-1]:
        return False
    interior = hist[1:-1]
    return not interior or hist[0] >= min(interior)


_PRUNE_RULE_WORDS = {
    "hard": ("hard", PRUNE_RS_HARD, "below the hard floor {floor:.0f} (not rising)"),
    "hard_no_current_data": ("hard", PRUNE_RS_HARD,
                             "no current RS; last readings all below the hard floor {floor:.0f}"),
    "soft": ("soft", PRUNE_RS_SOFT,
             "below the soft floor {floor:.0f} three days running (not rising)"),
}


async def _audit_member_pruned_rs(theme: str, ticker: str, rs_now: float, rule_key: str) -> None:
    """One `theme_member_pruned_rs` mi_audit_log row per member the nightly RS prune removes.
    Fail-open: a failed write never changes membership or stops the nightly."""
    try:
        rule, floor, tmpl = _PRUNE_RULE_WORDS.get(rule_key, ("unknown", PRUNE_RS_HARD, "pruned by RS rule"))
        await log_audit_event(
            THEME_MEMBER_PRUNED_RS,
            f"'{theme}': {ticker} pruned — RS {rs_now:.1f} " + tmpl.format(floor=floor),
            f"theme={theme} ticker={ticker} rs_now={rs_now:.1f} rule={rule} floor={floor:.0f}")
    except Exception:  # loud-ok: audit row is a record only; the prune already happened and must not fail
        logger.warning(f"Theme '{theme}': prune audit row for {ticker} failed", exc_info=True)


def prune_warnings_for_members(members_rs: dict, history: dict) -> list[dict]:
    """Pure. Members the nightly RS prune would cut tonight, by the SAME rule it applies (hard: latest RS
    < PRUNE_RS_HARD; soft: latest < PRUNE_RS_SOFT AND >= 3 readings all below it; both spared when
    `_rs_rising`). `members_rs`: ticker -> latest rs_composite (None = no current reading; mirrors the
    prune's no-current-data arm: last 5 readings all below the hard floor). `history`: ticker -> newest-first
    readings. Honours PRUNE_MIN_TICKERS like the prune (keeps the highest-RS candidates back).
    Returns [{ticker, rs, rule}] ordered by RS ascending."""
    out = []
    for tk, rs in members_rs.items():
        hist = history.get(tk, [])
        if rs is None:
            h5 = hist[:5]
            if h5 and all(v < PRUNE_RS_HARD for v in h5):
                out.append({"ticker": tk, "rs": h5[0], "rule": "hard"})
            continue
        if rs < PRUNE_RS_HARD:
            if not _rs_rising(hist):
                out.append({"ticker": tk, "rs": rs, "rule": "hard"})
        elif rs < PRUNE_RS_SOFT:
            if len(hist) >= 3 and all(v < PRUNE_RS_SOFT for v in hist[:3]) and not _rs_rising(hist):
                out.append({"ticker": tk, "rs": rs, "rule": "soft"})
    out = sorted(out, key=lambda w: w["rs"])
    cap = max(len(members_rs) - PRUNE_MIN_TICKERS, 0)   # the prune's floor keeps the least-bad back
    return out[:cap]


def render_prune_warning(warnings: list) -> str:
    """Plain-words promotion-confirm warning ('' when none)."""
    hard = [w for w in warnings if w["rule"] == "hard"]
    soft = [w for w in warnings if w["rule"] == "soft"]
    lines = []
    if hard:
        names = ", ".join(f"{w['ticker']} (RS {w['rs']:.1f})" for w in hard)
        lines.append(f"⚠ {names} {'is' if len(hard) == 1 else 'are'} below RS {PRUNE_RS_HARD:.0f} — "
                     f"the nightly cut will likely drop {'it' if len(hard) == 1 else 'them'} tomorrow.")
    if soft:
        names = ", ".join(f"{w['ticker']} (RS {w['rs']:.1f})" for w in soft)
        lines.append(f"⚠ {names} {'is' if len(soft) == 1 else 'are'} below RS {PRUNE_RS_SOFT:.0f} for "
                     f"3 days — the nightly cut may drop {'it' if len(soft) == 1 else 'them'}.")
    return "\n".join(lines)


async def _rescore_existing_theme(
    theme: dict,
    stocks_by_ticker: dict[str, dict],
    today: date,
    theme_exclusions: dict[str, set[str]] | None = None,
    protected: set[tuple[str, str]] | None = None,
    operator_exempt: "OperatorExempt | None" = None,
    operator_rename_to: "dict | None" = None,
    operator_named: bool = False,
    weekly_strong: "set[str] | None" = None,
) -> tuple[dict | None, list[dict]]:
    """
    Re-score an existing theme using today's RS data.
    weekly_strong (weekly seeds F1(b), 2026-12-03): tonight's weekly top-50 tickers, passed ONLY for a
    SEED-BORN theme while `theme_weekly_seeds` is ON (None otherwise = the pre-F1 call, byte-identical).
    A member in it counts as strong for the coverage test and is not RS-pruned tonight; a theme that
    passes coverage ONLY through it is pinned at Nascent (it can never pay on weekly strength alone).
    SSoT: docs/architecture/theme_engine.md 2026-12-03 (weekly seeds F1(b)).
    operator_rename_to (#651 pages, 2026-12-03): his pending rename request for this theme
    ({id, new_name, ...}); applied right AFTER the Mon/Wed/Fri validation block (so it works on
    any weekday and at any member count), through `renamed_from`. operator_named: the theme
    already wears a name he chose. Either one keeps the #214 mass-flag rename off this theme.
    Both default to today's behaviour.
    operator_exempt (#727): a theme whose exact name is in `operator_exempt.nights_left` (his
    promotion, first 3 nights) is validated with dissolve_flagged_pair=False — ADR 0025 Arm A
    cannot dissolve it inside the window. None = today's behaviour.
    Returns (theme_or_None, changelog_entries). None means retired.
    theme_exclusions: mapping of theme_name → set of tickers permanently excluded from it.
    """
    name = theme["name"]
    tickers = list(theme.get("tickers") or [])
    changelog: list[dict] = []
    # #214 (2026-08-26): set when the mass-eviction signature renames this theme mid-run.
    # Carried onto the returned dict so `_save_themes` reads the OLD name's continuity
    # counters instead of restarting the theme at days_active=1.
    renamed_from: str | None = None

    # --- Enforce persistent exclusions FIRST — before any pruning or validation ---
    # Uses fuzzy name matching so exclusions survive theme renames by Claude.
    if theme_exclusions:
        excluded_for_theme = _get_excluded_tickers_for_theme(name, theme_exclusions)
        if excluded_for_theme:
            excluded_present = [t for t in tickers if t in excluded_for_theme]
            if excluded_present:
                logger.info(
                    f"Theme '{name}': stripping persistently excluded tickers: {excluded_present}"
                )
                tickers = [t for t in tickers if t not in excluded_for_theme]
                for tk in excluded_present:
                    changelog.append({
                        "type": "ticker_excluded",
                        "theme": name,
                        "ticker": tk,
                        "reason": "persistent exclusion (DB)",
                    })

    # --- Pruning: remove weak stocks before scoring ---
    prune_candidates: list[tuple[str, float, str]] = []  # (ticker, rs, reason)
    hard_check: list[tuple[str, float]] = []   # sub-PRUNE_RS_HARD today — trajectory-checked below
    soft_check_tickers: list[str] = []
    missing_rs_tickers: list[str] = []   # in theme but absent from today's RS data
    prune_rule: dict[str, str] = {}      # ticker -> arm that queued it (audit row only; never read by the prune)

    # F1(b): members of a seed-born theme on tonight's weekly top 50 count as strong tonight, so they
    # are exempt from the RS prune below (a weekly leader off lows scores < 25 at any price — QNT 2-24).
    _weekly_set = {str(w).upper() for w in weekly_strong} if weekly_strong else set()
    weekly_members = [t for t in tickers if str(t).upper() in _weekly_set]
    for tk in weekly_members:
        _rs_w = (stocks_by_ticker.get(tk) or {}).get("rs_composite")
        if _rs_w is not None and _rs_w < PRUNE_RS_SOFT:   # a scored member the prune would have read
            changelog.append({
                "type": "ticker_prune_held_weekly", "theme": name, "ticker": tk,
                "rs": _rs_w,
                "reason": "on tonight's weekly top 50 (seed-born theme) — not RS-pruned tonight",
            })

    for tk in tickers:
        if tk in weekly_members:
            continue   # F1(b) hold — see above
        stock = stocks_by_ticker.get(tk)
        if not stock:
            missing_rs_tickers.append(tk)  # collect for history check instead of blindly keeping
            continue
        rs_now = stock.get("rs_composite")
        if rs_now is None:
            missing_rs_tickers.append(tk)
            continue
        if rs_now < PRUNE_RS_HARD:
            hard_check.append((tk, rs_now))
        elif rs_now < PRUNE_RS_SOFT:
            soft_check_tickers.append(tk)

    # Stocks missing today's RS: check recent history — if consistently weak, prune them too.
    # Prevents tickers from hiding in themes by occasionally dropping out of the RS engine.
    if missing_rs_tickers:
        missing_history = await get_recent_rs_batch(missing_rs_tickers, today, days=5)
        for tk in missing_rs_tickers:
            hist = missing_history.get(tk, [])
            if hist and all(v < PRUNE_RS_HARD for v in hist):
                prune_candidates.append((tk, hist[0], f"RS {hist[0]:.0f} consistently < {PRUNE_RS_HARD:.0f} (no current data)"))
                prune_rule[tk] = "hard_no_current_data"

    # Hard + soft prune share one trajectory fetch (#368 rising-recovery hold):
    # a sub-floor member whose RS is RISING over the window is held, not pruned —
    # see the PRUNE_HOLD_* constants for the derivation pointer. Falling or
    # data-poor members prune exactly as before.
    if hard_check or soft_check_tickers:
        traj_history = await get_recent_rs_batch(
            [tk for tk, _ in hard_check] + soft_check_tickers,
            today, days=PRUNE_HOLD_WINDOW_SESSIONS)

        for tk, rs_now in hard_check:
            hist = traj_history.get(tk, [])
            if _rs_rising(hist):
                changelog.append({
                    "type": "ticker_prune_held_rising", "theme": name, "ticker": tk,
                    "rs": rs_now,
                    "reason": (f"RS {rs_now:.0f} < {PRUNE_RS_HARD:.0f} but rising "
                               f"({hist[-1]:.0f} → {hist[0]:.0f} over {len(hist)} sessions) — held"),
                })
                logger.info(
                    f"Theme '{name}': held {tk} (RS {rs_now:.0f} sub-floor but rising "
                    f"{hist[-1]:.0f} → {hist[0]:.0f}) — #368 rising-recovery hold")
                continue
            prune_candidates.append((tk, rs_now, f"RS {rs_now:.0f} < {PRUNE_RS_HARD:.0f} (hard)"))
            prune_rule[tk] = "hard"

        # Soft prune: 3 consecutive days below the soft floor (most-recent-first
        # history — hist[:3] is exactly the old 3-day window), unless rising.
        for tk in soft_check_tickers:
            hist = traj_history.get(tk, [])
            if len(hist) >= 3 and all(v < PRUNE_RS_SOFT for v in hist[:3]):
                if _rs_rising(hist):
                    changelog.append({
                        "type": "ticker_prune_held_rising", "theme": name, "ticker": tk,
                        "rs": hist[0],
                        "reason": (f"RS below {PRUNE_RS_SOFT:.0f} for 3 days but rising "
                                   f"({hist[-1]:.0f} → {hist[0]:.0f} over {len(hist)} sessions) — held"),
                    })
                    logger.info(
                        f"Theme '{name}': held {tk} (soft-floor but rising "
                        f"{hist[-1]:.0f} → {hist[0]:.0f}) — #368 rising-recovery hold")
                    continue
                rs_now = hist[0]
                prune_candidates.append((tk, rs_now, f"RS below {PRUNE_RS_SOFT:.0f} for 3 consecutive days"))
                prune_rule[tk] = "soft"

    # Enforce minimum ticker count
    if prune_candidates:
        remaining_count = len(tickers) - len(prune_candidates)
        if remaining_count < PRUNE_MIN_TICKERS:
            # Sort by RS descending to keep the least-bad ones
            prune_candidates.sort(key=lambda x: x[1], reverse=True)
            keep_count = PRUNE_MIN_TICKERS - remaining_count
            kept_back = prune_candidates[:keep_count]
            prune_candidates = prune_candidates[keep_count:]
            if kept_back:
                logger.info(f"Theme '{name}': kept {[k[0] for k in kept_back]} to maintain min {PRUNE_MIN_TICKERS} tickers")

    # Apply pruning
    pruned_tickers = {p[0] for p in prune_candidates}
    if pruned_tickers:
        tickers = [t for t in tickers if t not in pruned_tickers]
        for tk, rs, reason in prune_candidates:
            changelog.append({"type": "ticker_pruned", "theme": name, "ticker": tk, "rs": rs, "reason": reason})
            logger.info(f"Theme '{name}': pruned {tk} — {reason}")
            await _audit_member_pruned_rs(name, tk, rs, prune_rule.get(tk, "unknown"))

    # Re-validation: remove stocks whose description clearly doesn't match the theme.
    # Runs Mon/Wed/Fri only (original design). With correct descriptions loaded from DB
    # (get_ticker_overrides now filters NULL rows), Haiku works from accurate data.
    today_weekday_val = today.weekday()  # 0=Mon, 2=Wed, 4=Fri
    if len(tickers) >= 2 and today_weekday_val in (0, 2, 4):
        _dissolve_arm = merge_arm_enabled()  # ADR 0025 Arm A (#274); False = legacy path
        _promo_left = (operator_exempt.nights_left.get(name)
                       if operator_exempt is not None else None)
        _promo_exempt = bool(_dissolve_arm and _promo_left)
        _pre_validation = list(tickers)
        _mass_flag: dict = {}
        _flag_seen: dict = {}
        tickers = await _validate_theme_membership(
            name, tickers, changelog, protected=protected,
            dissolve_flagged_pair=_dissolve_arm and not _promo_exempt,
            thesis=theme.get("description"),
            mass_flag_out=_mass_flag,
            flagged_out=_flag_seen if _promo_exempt else None)
        if _promo_exempt and _flag_seen.get("flagged") and len(_pre_validation) == 2:
            await _log_dissolve_exempt(operator_exempt, name, _promo_left, _flag_seen["flagged"], "validation")

        # ── #214: the NAME was too narrow — rename, don't evict (2026-08-26) ──
        if _mass_flag:
            _old_name = name
            _op_kw = {"operator_named": True} if (operator_named or operator_rename_to) else {}
            name = await _apply_mass_flag_rename(
                name, tickers, theme, _mass_flag, changelog, **_op_kw)
            if name != _old_name:
                renamed_from = _old_name
        if _dissolve_arm and len(_pre_validation) == 2 and len(tickers) < PRUNE_MIN_TICKERS:
            # ADR 0025 Arm A: validation flagged a member of a 2-member theme →
            # the theme DISSOLVES (evidence-triggered, never a bare count). The
            # flagged member already got its 14d cooldown + ticker_revalidated_out
            # rows inside the validator; the survivor gets NO cooldown and is
            # released to the discovery pools. Returning None drops the theme
            # from emission → the engine-drop path synthesizes its Retired row
            # (theme_auto_retired, parent_theme=NULL).
            flagged = sorted(set(_pre_validation) - set(tickers))
            survivors = list(tickers)
            changelog.append({
                "type": "theme_dissolved_flagged_pair",
                "theme": name,
                "flagged": flagged,
                "survivors": survivors,
                "via": "validation",
            })
            await log_audit_event(
                "theme_dissolved_flagged_pair",
                summary=(f"Arm A dissolve: '{name}' — validation flagged "
                         f"{', '.join(flagged)} at 2 members"),
                detail=(f"via=validation flagged={flagged} survivors={survivors} "
                        f"(survivor released, no cooldown — ADR 0025 Arm A)"),
            )
            logger.info(f"Theme '{name}': dissolved on flagged pair (ADR 0025 Arm A)")
            return None, changelog

    # ── His rename request (2026-12-03) — after validation, on any weekday ──
    if operator_rename_to:
        _old_name = name
        name = await _apply_operator_rename(name, tickers, operator_rename_to, changelog)
        if name != _old_name:
            renamed_from = _old_name

    # Check how many constituent stocks still show strong RS today
    strong_stocks = [t for t in tickers if t in stocks_by_ticker
                     and stocks_by_ticker[t].get("rs_composite", 0) >= THEME_RS_MIN]
    # F1(b): the unchanged test reads `rs_strong` (real scores only — elite pair, the pay pin below);
    # the coverage count reads `strong_stocks`, which adds tonight's weekly-strong members (scored or
    # not). Without `weekly_strong` the two lists are the same list: the pre-F1 path exactly.
    rs_strong = strong_stocks
    if weekly_members:
        _rs_set = set(rs_strong)
        strong_stocks = rs_strong + [t for t in tickers if t in weekly_members and t not in _rs_set]

    # Sanitize existing description — don't carry forward Haiku garbage or Perplexity failures
    existing_desc = theme.get("description", "")
    if _is_garbage(existing_desc):
        existing_desc = ""

    # A theme is Fading if it lacks strong stocks — but 2 elite stocks (RS 80+) is enough
    avg_strong_rs = (sum(stocks_by_ticker[t]["rs_composite"] for t in rs_strong) / len(rs_strong)) if rs_strong else 0
    is_elite_pair = len(rs_strong) >= 2 and avg_strong_rs >= 80
    # F1(b): passes coverage ONLY through weekly-strong members -> alive but pinned at Nascent below.
    held_by_weekly = (len(rs_strong) < THEME_COVERAGE_MIN and not is_elite_pair
                      and len(strong_stocks) >= THEME_COVERAGE_MIN)

    if len(strong_stocks) < THEME_COVERAGE_MIN and not is_elite_pair:
        fading_days = await _count_consecutive_fading(name, tickers=tickers)
        if fading_days >= FADING_RETIRE_AFTER:
            logger.info(f"Theme '{name}' retired after {fading_days} fading days")
            return None, changelog  # retire it

        pct_breadth = await get_ticker_breadth_above_sma20(tickers, today)
        return {
            "theme_date": today,
            "name": name,
            "stage": "Fading",
            "score": max(0.0, (theme.get("score") or 0) * 0.8),
            "rs_avg": None,
            "description": existing_desc,
            "tickers": tickers,
            "pct_above_20sma": pct_breadth,
            # #471: carry the sub-theme link forward — this function rebuilds
            # the dict from scratch, so a copied-over `existing` field is the
            # only way it survives past birth day. `_restore_sub_theme_links`
            # (run_theme_engine, right before _save_themes) is still the final
            # authority on whether the link is genuinely still live; this is
            # belt-and-suspenders so intermediate stages (e.g. the
            # "never split a sub-theme further" guard below) see it too.
            "parent_theme": theme.get("parent_theme"),
            "renamed_from": renamed_from,   # #214 — see _apply_mass_flag_rename
            **({"seed_born": True} if theme.get("seed_born") else {}),   # F1(b) marker carry
        }, changelog

    # Momentum score (50%): trimmed mean RS composite of strong constituents.
    # F1(b): REAL scores only — an unscored weekly-strong member (absent from stocks_by_ticker, or
    # None) is left out, never RS 0 and never a KeyError; none scored -> momentum 0 and rs_avg 0.0,
    # the value `_score_new_theme` writes on night 1 for the same theme. NULL stays reserved for the
    # weak-Fading branch above (`_count_consecutive_fading` and #655 rule B key on it).
    if weekly_members:
        rs_scores = [stocks_by_ticker[t]["rs_composite"] for t in strong_stocks
                     if t in stocks_by_ticker and stocks_by_ticker[t].get("rs_composite") is not None]
    else:
        rs_scores = [stocks_by_ticker[t].get("rs_composite", 0) for t in strong_stocks]
    momentum = trimmed_mean(rs_scores)
    momentum_score = min(momentum / 100 * 50, 50)

    prev_score = theme.get("score") or 0
    history = await _get_theme_history(name, days=7, tickers=tickers)
    age_days = len(history)

    # Estimate delta using assumed news_score=30 to decide if refresh is needed
    estimated_delta = (momentum_score + 30) - prev_score
    prev_stage = theme.get("stage", "Nascent")

    # Refresh description on Mon/Wed/Fri, or when something material changes
    today_weekday = today.weekday()  # 0=Mon, 2=Wed, 4=Fri
    is_refresh_day = today_weekday in (0, 2, 4)
    should_refresh = (
        not existing_desc
        or is_refresh_day
        or abs(estimated_delta) > 10
        or (prev_stage == "Fading" and estimated_delta >= 0)  # recovering
    )

    if should_refresh:
        news_score, fresh_desc, api_err = await _news_check(name, strong_stocks)
        if api_err:
            # Perplexity is down/rate-limited — don't penalize the theme with score=0.
            # Use neutral news_score (15, half credit) and keep existing description.
            # A 401/network error tells us nothing about whether catalysts are active.
            news_score = 15
            description = existing_desc
        else:
            description = fresh_desc
    else:
        news_score = 30
        # Not a refresh day — keep sanitized existing description
        description = existing_desc

    total_score = round(momentum_score + news_score, 1)

    # Use 3-day smoothed previous score for stage transitions.
    # Raw daily delta is too noisy: news_score swings ±30 when Perplexity finds/loses news,
    # and tiny RS shifts (delta > 3) would flip themes every day.
    history_scores = [h.get("score", 0) for h in history[-3:]] if history else []
    smoothed_prev = sum(history_scores) / len(history_scores) if history_scores else prev_score
    smooth_delta = total_score - smoothed_prev

    if smooth_delta > 8:
        stage = "Accelerating"
    elif smooth_delta < -8:
        stage = "Fading"
    elif age_days >= 5 and total_score >= 50:
        stage = "Mainstream"
    else:
        stage = prev_stage
        if stage == "Fading" and smooth_delta > 5:   # require real recovery, not noise
            stage = "Accelerating"

    # Hysteresis: require yesterday's smooth_delta to also flag the same
    # flip direction. Suppresses 1-run noise spikes — observed 5 themes
    # oscillating ≥2× in 7d. Mainstream is age-driven, not smooth_delta-driven,
    # so it's exempt. The Fading→Accelerating recovery special case (>5) is
    # also gated for symmetry. history is DESC-ordered (newest first), so
    # history[0] is yesterday's row. The shift between today's and yesterday's
    # smoothed_prev windows is one day at the tail — close enough to use today's
    # smoothed_prev as the reference for yesterday too.
    if (
        stage != prev_stage
        and stage in ("Accelerating", "Fading")
        and len(history) >= 1
    ):
        y_score = history[0].get("score") or 0
        y_delta = y_score - smoothed_prev
        confirmed = (
            (stage == "Accelerating" and y_delta > 5)
            or (stage == "Fading" and y_delta < -8)
        )
        if not confirmed:
            logger.info(
                f"Theme '{name}': flip to {stage} unconfirmed by yesterday "
                f"(y_Δ={y_delta:+.1f}); holding {prev_stage}"
            )
            await log_audit_event(
                "theme_stage_flip_held",
                f"{name}: {prev_stage}→{stage} held; y_Δ={y_delta:+.1f}",
            )
            stage = prev_stage

    # F1(b) pay pin: a theme alive ONLY through weekly-strong members is pinned at Nascent — never
    # Fading by score (the point of the rule) and never a paying stage (Accelerating / Mainstream):
    # a theme pays only through 3+ SCORED members at 50+ (or 2 at 80+). Breadth decay below still acts.
    if held_by_weekly and stage != "Nascent":
        logger.info(f"Theme '{name}': {stage} → Nascent (held by weekly-strong members only, F1(b))")
        stage = "Nascent"

    # Breadth decay override — two days below threshold forces Fading regardless
    # of RS signal. Catches themes where members have rolled over even though
    # smoothed score still looks healthy.
    # #580 (2026-10-03, his yes 09-30): the prior reading is read with an explicit
    # None test. It was `(prev or 1.0) < threshold`, so a stored 0.0 — every member
    # below its 20-day average, the WORST reading — was falsy, read as 1.0, and the
    # theme could never fade (9 Mainstream themes sat at 0% on 09-29 still paying
    # the EP +10). None still means "never measured" and does not count toward the
    # two nights (unchanged); 0.0 now means 0%.
    pct_breadth = await get_ticker_breadth_above_sma20(tickers, today)
    prev_breadth = theme.get("pct_above_20sma")
    if (
        pct_breadth is not None
        and pct_breadth < _BREADTH_DECAY_THRESHOLD
        and prev_breadth is not None
        and prev_breadth < _BREADTH_DECAY_THRESHOLD
        and stage != "Fading"
    ):
        logger.info(
            f"Theme '{name}': breadth decay {pct_breadth:.0%} (prev {prev_breadth:.0%}) — forcing Fading"
        )
        await log_audit_event(
            "theme_breadth_fade",
            f"{name}: breadth {pct_breadth:.0%}, members {len(tickers)}",
        )
        stage = "Fading"

    # Description-quality cap (#125, 2026-05-26): if Sonnet-generated
    # description fails validation (ticker concat / no member mention /
    # empty), cap stage at Nascent. Don't downgrade score — get_active_themes
    # will naturally fade Nascent themes via the 7d recency cap.
    final_tickers = list(set(tickers) | set(strong_stocks))
    descr_ok, descr_reason = _check_description_quality(name, final_tickers, description)
    if not descr_ok and stage in ("Accelerating", "Mainstream"):
        await log_audit_event(
            "theme_low_quality_description",
            f"Theme '{name}': capped {stage} → Nascent ({descr_reason})",
            f"prior_stage={stage} reason={descr_reason} "
            f"tickers={sorted(final_tickers)} description_excerpt="
            f"{(description or '')[:200]!r}",
        )
        logger.info(
            f"Theme '{name}': stage capped {stage} → Nascent "
            f"(description quality: {descr_reason})"
        )
        stage = "Nascent"

    if stage != prev_stage:
        changelog.append({
            "type": "stage_change",
            "theme": name,
            "old_stage": prev_stage,
            "new_stage": stage,
            "score": total_score,
            "smooth_delta": smooth_delta,
            "age_days": age_days,
            "ticker_count": len(tickers),
        })
        logger.info(f"Theme '{name}': {prev_stage} → {stage} (score {total_score:.1f}, Δ {smooth_delta:+.1f})")

    return {
        "theme_date": today,
        "name": name,
        "stage": stage,
        "score": total_score,
        "rs_avg": round(momentum, 1),
        "description": description,
        "tickers": final_tickers,
        "pct_above_20sma": pct_breadth,
        # #471: see the Fading-branch return above — same carry-forward.
        "parent_theme": theme.get("parent_theme"),
        "renamed_from": renamed_from,   # #214 — see _apply_mass_flag_rename
        **({"seed_born": True} if theme.get("seed_born") else {}),   # F1(b) marker carry
    }, changelog


# ── Assignment LLM batching (2026-08-10) — bound the OUTPUT by construction ──
#
# The assignment prompt demands one scratchpad line per candidate stock, so the
# response length scales LINEARLY with the pool. #534 D2 (operator-signed
# 2026-08-05) widened the pool 75-97 → 341-373 overnight and every call since
# pegged its ceiling (22/22 calls in the 21 days to 08-10 censored at-cap;
# ceilings were raised 4000→8000 on 08-07 and pegged again — the cap was never
# the constraint). No ceiling can bound an output that grows with an unbounded
# input, so the input is chunked instead: each LLM call sees the FULL theme
# list (input-side context, no output cost) but at most _ASSIGN_LLM_BATCH_SIZE
# stocks, which caps that call's output demand below the registry ceiling.
#
# BATCH-SIZE DERIVATION (measured, not round — capture in the 2026-08-10 session):
#   * The 16 UNtruncated sonnet-4-6 assignment calls (06-25→07-17, pools 12-22;
#     api_usage joined to assignment_llm_proposed.candidate_pool_size) fit
#       output_tokens ≈ 274 + 73.4 × pool_size   (max positive residual +416).
#   * CENSORING: no untruncated sonnet-5 assignment call EXISTS — every call
#     07-18→08-10 sat exactly at its then-cap, so the sonnet-5 tail cannot be
#     read from assignment data. The cross-model growth factor is imported from
#     the nearest freeform-scratchpad pair with completed samples on BOTH
#     models: narrative_theme_discovery 355 → 1249 = 3.5x (output_ceilings.py
#     evidence, measured 2026-08-09; the largest freeform growth measured —
#     catalyst_metrics_extractor was ≥2.7x).
#   * Bound each batch's worst-case predicted output under the registry's own
#     pre-failure threshold (NEAR_CEILING_FRACTION = 0.90 of the 8000 ceiling):
#       3.5 × (274 + 416 + 73.4 × N) ≤ 7200  →  N ≤ 18.6  →  N = 18.
# Every constant above is traceable: 274/73.4/416 from the untruncated fit,
# 3.5x from the registry's measured completed-sample growth, 0.90 × 8000 from
# shared/output_ceilings.py. Re-derive if THEME_MODEL moves tiers again.
# The #543 live truncation alarm (`llm_truncation_live`) fires per truncated call, so every
# caller that degrades on truncation says so the same way. It was worded four different ways
# across the five sites, which is how a rename of that event would go half-applied.
_TRUNCATION_ALARM_NOTE = "the llm_truncation_live alarm already fired for this call"

_ASSIGN_LLM_BATCH_SIZE = 18

# ── Discovery LLM batching (2026-08-10) — same class of fix ──────────────────
#
# Discovery output scales with the merged candidate population (uncovered +
# velocity + turners + elite). On 2026-08-10 the live pool rendered 63 stocks
# (23+14+9+17, container log 21:10:42Z) and sonnet-5 truncated 5 of 6 calls at
# 8000; the single completed (forced) report ran 7375 tokens.
#
# BATCH-SIZE DERIVATION (measured):
#   * Only untruncated sonnet-5 sample: 7375 tokens / 63 rendered stocks
#     = 117 tok/stock amortized (theses + scratchpad + overhead included).
#   * Its truncated siblings on the SAME pool prove demand ≥ 8000/63
#     = 127 tok/stock — a censored FLOOR; the true tail is unreadable from
#     at-cap samples. Tail allowance: the max/median per-stock ratio measured
#     on the assignment caller's 16 untruncated calls (the nearest same-engine
#     freeform-scratchpad population) = 130.9/87.4 = 1.5 → design cost
#     127 × 1.5 ≈ 190 tok/stock.
#   * Cross-check: sonnet-4-6 completed discovery reports ran ~1.9-4.0K over
#     July pools of ~90-120 rendered stocks ≈ 25-35 tok/stock; × the 3.5x
#     freeform growth ≈ 90-120 tok/stock — brackets the 117 measured, and 190
#     sits above the band.
#   * N ≤ NEAR_CEILING_FRACTION × 8000 / 190 = 7200 / 190 = 37.9 → N = 37.
#
# 2026-08-18 TIGHTEN — the 08-10 batching fix held for 7 clean days, then one
# batch tipped over at N=37 (api_usage, caller theme_discovery, daily max
# output vs the 8000 cap):
#   08-11   4 calls  0 truncated  max_out 5792
#   08-12  11 calls  0 truncated  max_out 6726
#   08-13   8 calls  0 truncated  max_out 6550
#   08-14   7 calls  0 truncated  max_out 5638
#   08-17  10 calls  0 truncated  max_out 6597
#   08-18  22 calls  1 truncated  max_out 8000   <- 2x the usual call volume
#   * The 5 clean days imply 152-182 tok/stock (max_out / 37): 5792/37=156.5,
#     6726/37=181.8, 6550/37=177.0, 5638/37=152.4, 6597/37=178.3 — bracketing
#     the 190 design value above. 08-18 is CENSORED (true output ≥ 8000, i.e.
#     ≥ 216.2 tok/stock at N=37) — above every clean day AND above the 190
#     design cost that was meant to cover the tail. At ~2x the typical call
#     count, one batch sampled further into the per-batch output distribution
#     than any clean day had reached; the old 1.5x tail allowance (applied to
#     the 127 tok/stock censored floor measured on 08-10) did not cover it.
#   * Re-derive the SAME way, off the new censored floor: 8000/37 = 216.2
#     tok/stock (floor) × 1.5 (same tail-allowance ratio as above — still the
#     best available cross-caller estimate of single-batch skew) ≈ 324.3
#     design tok/stock.
#   * N ≤ NEAR_CEILING_FRACTION × 8000 / 324.3 = 7200 / 324.3 = 22.2 → N = 22.
#   COST TRADE-OFF: smaller batches mean more calls for the same candidate
#   pool — ratio 37/22 ≈ 1.7x, so a day that ran 22 calls at N=37 runs roughly
#   37 calls at N=22 (11 calls -> ~18-19, 7 calls -> ~12). Each extra call
#   resends the full existing-themes block + prompt overhead as INPUT tokens.
#   Total OUTPUT stays ≈ FLAT, not exactly flat (mirrors the 08-10 hedge on
#   this same claim): it is set mainly by the candidate pool size, but each
#   call also pays fixed per-call overhead (scratchpad framing, tool
#   boilerplate) now amortized over fewer stocks — a shade more total output,
#   absorbed by the 1.5x tail-allowance slack above, not a re-opening of the
#   ceiling risk this fixes. Roughly +70% more discovery calls/night and +70%
#   more repeated theme-list input tokens; input is billed far below
#   output-price on sonnet-5, so the dollar cost of this trade is small
#   relative to the truncation it prevents. Smaller batches also raise the
#   cross-sector-cohort-straddles-a-boundary residual risk already flagged at
#   _partition_discovery_pools by roughly the same 1.7x (more boundaries per
#   run) — narrower than a truncation (costs one cohort, not the whole call).
_DISCOVERY_LLM_BATCH_STOCKS = 22

# #486 (2026-09-09): correlation-cluster members are rendered WITH RS, sector and
# description like every other pool (they were the only block shown as bare
# tickers). At most this many members per cluster get the full line — the top
# by member RS — and the rest are listed bare on a "+K more" tail, so a 33-name
# cluster (the precious-metals block on 09-08) cannot add 33 rendered stocks to
# one call. _partition_discovery_pools counts the described lines toward the
# batch weight, which is what keeps _DISCOVERY_LLM_BATCH_STOCKS honest: a
# described cluster member costs the same output as a pool stock (the
# scratchpad narrates rendered names), a bare tail ticker costs ~1 token.
_CLUSTER_DESCRIBED_CAP = 12


def _chunk_list(items: list, size: int) -> list[list]:
    """Contiguous chunks of at most `size` (pure; order-preserving)."""
    return [items[i:i + size] for i in range(0, len(items), size)]


_THEME_ASSIGNMENT_TOOL = {
    "name": "assign_stocks_to_themes",
    "description": "Assign uncovered RS leader stocks to existing themes where they clearly fit.",
    "input_schema": {
        "type": "object",
        "properties": {
            # 2026-09-29: NO reasoning field before the verdict. claude-sonnet-5-5 refuses a
            # prompt that makes it write its reasoning out (4 of 5 batches refused with it, 15 of
            # 15 answered without); the model reasons in its own thinking instead, and the WHY
            # survives as the per-fit `rationale` and the per-stock `no_fit` reason AFTER it.
            # tests/test_no_reasoning_first_prompts.py keeps it out.
            "assignments": {
                "type": "array",
                "description": "List of stock-to-theme assignments. Empty array if nothing fits.",
                "items": {
                    "type": "object",
                    "properties": {
                        "ticker": {"type": "string"},
                        "theme": {"type": "string", "description": "Exact existing theme name"},
                        "rationale": {"type": "string", "description": "One sentence why this stock fits"},
                    },
                    "required": ["ticker", "theme", "rationale"],
                },
            },
            "no_fit": {
                "type": "array",
                "description": "Every uncovered stock NOT assigned, each with a short reason.",
                "items": {
                    "type": "object",
                    "properties": {
                        "ticker": {"type": "string"},
                        "reason": {"type": "string", "description": "<=8 words: why no listed theme fits"},
                    },
                    "required": ["ticker", "reason"],
                },
            },
        },
        "required": ["assignments", "no_fit"],
    },
}


def _assignment_stock_line(s: dict) -> str:
    """ONE rendering of a candidate stock for the assignment prompt. The nightly pass and
    the EP-time fit judgement (`judge_theme_fit`, called by ep_theme_belonging) both go
    through it, so a stock reads the same to the model whichever path asks. A `description`
    on the dict wins over TICKER_DESC (the EP path carries the FMP profile text for a name
    the universe has no one-liner for); RS is rendered only when the caller has one — the
    nightly pool always does, so its line is byte-identical to the pre-2026-09-13 form."""
    from agents.market_intelligence.universe import TICKER_DESC
    ticker = s["ticker"]
    desc = s.get("description") or TICKER_DESC.get(ticker, "")
    rs = s.get("rs_composite")
    rs_part = f"RS {rs:.0f}, " if rs is not None else ""
    # #491 re-homing pass (2026-10-03): a candidate's current home + tape evidence rides on ITS
    # line only — set by `_rehome_through_funnel`, never by the nightly pool or the EP path, so
    # every other line (and the prompt body, a scoring input) is byte-identical.
    note = f" [{s['_rehome_note']}]" if s.get("_rehome_note") else ""
    return f"- {ticker} ({rs_part}sector: {s.get('sector', 'Unknown')} — {desc}){note}"


def _assignment_theme_line(t: dict) -> str:
    """ONE rendering of an existing theme for the assignment prompt (name, a [Fading] stage
    label the model is told to echo — see `_strip_stage_label` — members, description)."""
    stage_note = " [Fading]" if t.get("stage") == "Fading" else ""
    return (f"- {t['name']}{stage_note}: {', '.join(t.get('tickers') or [])} — "
            f"{(t.get('description') or '')[:120]}")


def assignment_shared_prefix(themes: list[dict]) -> str:
    """The assignment prompt's shared prefix: intro + the theme list the model may assign
    to. The nightly pass renders the FULL board through it (every batch sees every theme);
    the EP-time fit judgement renders only a stock's correlation SHORTLIST through it. Same
    words either way — that is the point: there is ONE definition of "fits a theme"."""
    return f"""You are a market intelligence analyst. Assign uncovered stocks to existing themes ONLY when the fit is obvious.

EXISTING THEMES:
{chr(10).join(_assignment_theme_line(t) for t in themes)}
"""


# ── The assignment LLM call, split at a SEAM (#661, 2026-09-20) ──────────────
#
# Two callers ask the model the SAME fit question: the nightly assignment pass
# (`_propose_assignment_batch` — a multi-turn loop that may consult the Opus
# advisor, with batch-numbered telemetry) and the EP-time fit judgement
# (`judge_theme_fit` — ONE forced-tool call on the path that decides whether an
# EP alert gets its +10 and can cross into HIGH). Until 2026-09-20 the second RAN
# THROUGH the first via four bolt-on kwargs (allow_advisor / caller /
# audit_prefix / sink), so any edit made for the nightly's advisor loop, its
# truncation handling or its telemetry naming landed on the money path — dead
# code there under the forced tool, but one edit away from a silent fork.
#
# What the two callers share is EXACTLY the three functions below, and nothing
# above them:
#   _assignment_body(...)      the prompt body, rendered ONE way (byte-identical
#                              to the pre-seam form; the EP path passes no batch
#                              note and no cooldown note, which is what it sent)
#   _assignment_messages(...)  the cache-split block list the call sends
#   _assignment_turn(...)      ONE bounded call + parse of the tool result, with
#                              tools / tool_choice / cost-meter caller REQUIRED
#                              keyword arguments — no default for a later edit
#                              to flip one caller onto the other's setting
# The nightly wrapper owns the advisor paragraph, the advisor loop, its
# batch-numbered log lines and its `assignment_*` audit rows. The EP caller owns
# its forced tool_choice and its `ep_theme_fit_*` rows and never enters the
# loop — a `consult_advisor` block arriving there (impossible under the forced
# tool) is "no verdict", never an advisor call. tests/test_ep_theme_fit.py pins
# both; scripts/probes/_661_assignment_seam_replay.py is the old-vs-new replay.

_ASSIGNMENT_ADVISOR_NOTE = """

Consult the advisor ONLY if either of these apply:
- A stock could plausibly fit 2 different themes and you're not sure which is more specific
- A stock's description is ambiguous — it could be in this theme or something unrelated
In every other case, skip the advisor and call `assign_stocks_to_themes` immediately."""

# The EP caller's tool_choice — the assign tool is the ONLY tool and it is forced.
_ASSIGN_TOOL_FORCED: dict = {"type": "tool", "name": _THEME_ASSIGNMENT_TOOL["name"]}


def _assignment_body(batch_stocks: list[dict], cooldown_note: str = "",
                     batch_note: str = "") -> str:
    """The assignment prompt BODY (everything after the shared prefix): the stock lines,
    the optional batch/cooldown notes, the rules and the output-format contract. Pure.
    ⚠ This text is a SCORING input on the EP money path (theme_engine.md 2026-09-13):
    edit it as a detection-criterion change, never as a nightly-only tweak."""
    stock_lines = [_assignment_stock_line(s) for s in batch_stocks]
    return f"""UNCOVERED STOCKS (not in any active theme; each line shows its RS):
{chr(10).join(stock_lines)}
{batch_note}{cooldown_note}
Rules:
- Only assign if the stock's business CLEARLY matches the theme's thesis
- When in doubt, do NOT assign — the stock will get a chance to form its own theme
- Pick the most specific theme if multiple could fit
- Return empty array if nothing fits — that is the correct answer
- Use the EXACT theme name from the list above

OUTPUT FORMAT — IMPORTANT:
Do NOT write any free text outside the tool call. `assignments` holds only the actual fits, each with a one-sentence rationale. `no_fit` lists every other stock with a short reason (<=8 words)."""


def _assignment_messages(shared_prefix: str, body: str) -> list[dict]:
    """The opening user turn: shared prefix (cache-marked) + body, as two text blocks."""
    return [{
        "role": "user",
        "content": [
            # The shared prefix (intro + full theme list) is byte-identical
            # across every batch of a run, so it carries a cache_control
            # breakpoint: batches 2..N (and advisor turns) re-read it at the
            # cached-input rate instead of re-billing ~6-8K tokens per call.
            # Pattern precedent: core/orchestrator.py::_tools_with_cache_control.
            {"type": "text", "text": shared_prefix,
             "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": body},
        ],
    }]


@dataclass(frozen=True)
class _AssignmentTurn:
    """What ONE assignment call came back as. `outcome` is one of:
      proposed     — the model called assign_stocks_to_themes: `assignments`, `no_fit`
                     (ticker -> its short reason for no theme)
      truncated    — cut at max_tokens; NOT an answer (the partial tool input is never read)
      silent_stop  — no tool_use at all; `stop_text` is what the model said instead
      consult      — tool_use(s) but no assign block (the nightly's advisor turn): `tool_uses`
    `response` is the raw message — the nightly loop appends its content as the assistant turn."""
    outcome: str
    response: Any
    assignments: list = field(default_factory=list)
    no_fit: dict = field(default_factory=dict)
    stop_text: str = ""
    tool_uses: list = field(default_factory=list)


def _parse_assignment_response(response) -> _AssignmentTurn:
    """Read ONE assignment response into an _AssignmentTurn (pure; no I/O, no logging).

    TRUNCATION HONESTY (2026-08-10): a stop_reason='max_tokens' response is a
    FAILED call, never "proposed 0 assignments". A truncated tool call parses
    with keys missing (assignments → []), which is exactly how the 07-28→08-07
    total outage read as ten quiet nights. The #543 live alarm
    (spend_tracker._maybe_alert_truncation → llm_truncation_live audit row +
    Telegram) has already fired by the time we see the response here — this
    parser's only extra job is to NOT convert the cut into a fake empty result."""
    if is_truncated(response):
        return _AssignmentTurn("truncated", response)

    tool_uses = [b for b in response.content if b.type == "tool_use"]
    if not tool_uses:
        # Silent-drop path — the model returned text only (the 5/4 MXL case:
        # advisor verdicted "add to optical" but Sonnet never called
        # assign_stocks_to_themes). Keep what it said so the caller can log it.
        text_blocks = [
            getattr(b, "text", "")[:500] for b in response.content
            if getattr(b, "type", "") == "text"
        ]
        stop_text = " | ".join(t for t in text_blocks if t)[:1500] or "(no text)"
        return _AssignmentTurn("silent_stop", response, stop_text=stop_text)

    assign_block = next((b for b in tool_uses if b.name == "assign_stocks_to_themes"), None)
    if assign_block is None:
        return _AssignmentTurn("consult", response, tool_uses=tool_uses)
    return _AssignmentTurn(
        "proposed", response,
        assignments=assign_block.input.get("assignments", []),
        no_fit={str(x.get("ticker") or "").upper(): str(x.get("reason") or "")
                for x in (assign_block.input.get("no_fit") or []) if isinstance(x, dict)},
        tool_uses=tool_uses,
    )


async def _assignment_turn(client, messages: list[dict], *, tools: list[dict],
                           tool_choice: dict, caller: str) -> _AssignmentTurn:
    """THE primitive both callers share: ONE bounded assignment call, metered, parsed.
    Every knob a caller could differ on is a REQUIRED keyword — the tool list, the
    tool_choice and the cost-meter caller name — so neither caller can inherit the
    other's setting by omission. No audit rows and no log lines live here: those are
    the callers' own (batch-numbered for the nightly, `ep_theme_fit_*` for EP time)."""
    response = await client.messages.create(
        model=THEME_MODEL,
        # Bumped 1000 → 4000 (2026-05-13): silent_stop on 5/12 and 5/13
        # were caused by Sonnet exhausting max_tokens on inline analysis
        # text before reaching the tool call. Prompt restructured to push
        # reasoning into analysis_scratchpad instead of pre-tool free text.
        #
        # 🔴 THAT FIX REGRESSED, AND THE OUTAGE WAS TOTAL (2026-08-07).
        # api_usage: EVERY theme_assignment call from 07-28 to 08-07
        # returned EXACTLY 4000 output tokens — the wall, not a natural
        # stop. Outcome on every one of them: 11x
        # `assignment_llm_proposed` "proposed 0 assignment(s)" and 2x
        # `assignment_silent_stop` (08-06, 08-07). **Not one successful
        # assignment in the window.** The component that puts stocks
        # INTO themes had produced nothing for at least ten days, while
        # the board showed 91 themes averaging 3.2 members and an entire
        # gapping software cohort belonged to none (#471).
        #   * tool_choice `any` (2026-08-07) — it MUST call one of the two
        #     tools (assign or advisor), so free text can no longer
        #     consume the budget. That fix held; what pegged the raised
        #     8000 ceiling next was the tool call ITSELF.
        # 🔴 THE CEILING PEGGED AGAIN AT 8000 (2026-08-10, 3/3 calls):
        # #534 D2 widened the pool to ~373 stocks and the scratchpad's
        # one-line-per-ticker contract makes output LINEAR in the pool.
        # Raising the cap a third time was explicitly ruled out ("if
        # at-cap% does NOT fall at 8000, the cap was never the
        # constraint"). The 2026-08-10 fix is structural: the pool is
        # BATCHED (_ASSIGN_LLM_BATCH_SIZE, derivation at its definition)
        # so a single call's output demand cannot reach the ceiling.
        # ⚠ SILENT BY CONSTRUCTION: "proposed 0 assignments" is a
        # TELEMETRY line, not an error — detection is #543's live
        # truncation alarm plus the is_truncated() gate in the parser.
        max_tokens=max_tokens_for("theme_assignment"),
        # thinking ON (2026-09-29, was DISABLED under #575): the analysis_scratchpad it
        # duplicated is gone (sonnet-5-5 refuses to write reasoning out), so the model's own
        # thinking is now the only place it reasons. The ceiling carries thinking headroom
        # (output_ceilings.py) — thinking shares max_tokens, the #575 truncation lesson.
        tools=tools,
        tool_choice=tool_choice,
        messages=messages,
    )
    # #377 cost meter — per-turn (each loop iter is a billed call).
    # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe.
    # Imported HERE, not at module top: tests patch the spend_tracker attribute.
    from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
    await log_anthropic_call_safe(model=THEME_MODEL, caller=caller, response=response)
    return _parse_assignment_response(response)


async def _propose_assignment_batch(
    client,
    batch_stocks: list[dict],
    shared_prefix: str,
    cooldown_note: str,
    advisor_state: dict,
    batch_no: int,
    n_batches: int,
    pool_size: int,
) -> list[dict]:
    """ONE nightly assignment batch: the FULL theme list rides in `shared_prefix`
    (input-side context, costs no output), the stock list is capped at
    _ASSIGN_LLM_BATCH_SIZE by the caller. Returns the raw proposal dicts
    (possibly []); validation/apply stays with the caller so batching cannot
    change WHAT gets accepted, only how many stocks one call narrates.

    This is the NIGHTLY wrapper around `_assignment_turn`: it adds the advisor
    paragraph, offers both tools with tool_choice=any, loops on advisor
    consultations and writes the `assignment_llm_proposed` /
    `assignment_silent_stop` rows that data_gated_reviews.yaml and
    health_checks read as the nightly pass's health. The EP-time fit judgement
    (`judge_theme_fit`) does NOT come through here (#661) — it calls the
    primitive directly with the assign tool forced.

    `advisor_state` carries the RUN-level advisor budget across batches —
    _MAX_ADVISOR_CALLS was always a per-run cost bound and batching must not
    multiply it by the batch count.

    A truncated batch (see `_parse_assignment_response`) is a FAILED batch,
    never "proposed 0": no assignment_llm_proposed row is written for it.
    """
    batch_note = ""
    if n_batches > 1:
        batch_note = (
            f"\n(This is batch {batch_no} of {n_batches} — other batches handle the rest of the "
            f"{pool_size}-stock candidate pool. Assess ONLY the stocks listed above.)\n"
        )
    messages = _assignment_messages(
        shared_prefix,
        _assignment_body(batch_stocks, cooldown_note, batch_note) + _ASSIGNMENT_ADVISOR_NOTE,
    )

    while True:
        turn = await _assignment_turn(
            client, messages,
            tools=[_THEME_ASSIGNMENT_TOOL, _ADVISOR_TOOL],
            tool_choice={"type": "any"},
            caller="theme_assignment",
        )

        if turn.outcome == "truncated":
            # Failed batch, surfaced by #543's live alarm — do NOT read the
            # partial tool input as a genuine empty proposal list.
            logger.warning(
                f"Theme assignment batch {batch_no}/{n_batches} TRUNCATED at max_tokens "
                f"({len(batch_stocks)} stocks) — batch skipped; its stocks stay uncovered "
                f"this run. {_TRUNCATION_ALARM_NOTE.capitalize()}."
            )
            return []

        if turn.outcome == "silent_stop":
            # Silent-drop path — Sonnet returned text only after (often) an
            # advisor consultation. Log the response text so we can see
            # what reasoning the LLM offered for stopping.
            logger.warning(
                f"Theme assignment: model stopped without calling assign_stocks_to_themes "
                f"(batch {batch_no}/{n_batches}, advisor_calls={advisor_state['calls']}). "
                f"Response: {turn.stop_text[:300]}"
            )
            await log_audit_event(
                "assignment_silent_stop",
                summary=(f"Sonnet stopped without proposing assignments after "
                         f"{advisor_state['calls']} advisor call(s) (batch {batch_no}/{n_batches})"),
                detail=json.dumps({
                    "advisor_calls": advisor_state["calls"],
                    "response_text": turn.stop_text,
                    "batch_no": batch_no,
                    "n_batches": n_batches,
                    "batch_size": len(batch_stocks),
                    "candidate_pool_size": pool_size,
                    "candidate_tickers": [s["ticker"] for s in batch_stocks][:20],
                }),
            )
            return []

        if turn.outcome == "proposed":
            if advisor_state["calls"] == 0:
                logger.info(f"Theme assignment batch {batch_no}/{n_batches}: Sonnet went direct (no advisor needed)")
            else:
                logger.info(f"Theme assignment batch {batch_no}/{n_batches}: advisor used {advisor_state['calls']}x so far this run")
            assignments = turn.assignments
            # Telemetry — log every proposal so we can compare LLM intent
            # vs final state and diagnose silent-skip filters.
            proposals = [
                {"ticker": a.get("ticker", ""), "theme": a.get("theme", "")}
                for a in assignments
            ]
            await log_audit_event(
                "assignment_llm_proposed",
                summary=(f"Sonnet proposed {len(proposals)} assignment(s) "
                         f"(batch {batch_no}/{n_batches}, advisor_calls={advisor_state['calls']})"),
                detail=json.dumps({
                    "advisor_calls": advisor_state["calls"],
                    "proposals": proposals,
                    "batch_no": batch_no,
                    "n_batches": n_batches,
                    "batch_size": len(batch_stocks),
                    "candidate_pool_size": pool_size,
                    "candidate_tickers": [s["ticker"] for s in batch_stocks][:30],
                }),
            )
            return assignments

        # outcome == "consult": handle advisor calls, then go round again
        messages.append({"role": "assistant", "content": turn.response.content})
        tool_results = []
        for block in turn.tool_uses:
            if block.name == "consult_advisor":
                question = block.input.get("question", "")
                context = block.input.get("context", "")
                if advisor_state["calls"] >= _MAX_ADVISOR_CALLS:
                    advice = "Advisor call limit reached — use your best judgment and proceed."
                    logger.warning(f"Theme assignment: advisor call limit reached — question was: {question[:120]}")
                else:
                    advisor_state["calls"] += 1
                    logger.info(
                        f"Theme assignment: advisor call {advisor_state['calls']}/{_MAX_ADVISOR_CALLS}\n"
                        f"  Q: {question}\n"
                        f"  Context snippet: {context[:200]}"
                    )
                    advice = await _call_advisor(question, context, caller="assignment")
                    logger.info(f"Theme assignment: advisor verdict: {advice[:300]}")
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": advice,
                })
        messages.append({"role": "user", "content": tool_results})


# ONE definition, imported rather than restated — ep_theme_belonging.resolve_fit compares its own
# copies against what judge_theme_fit returns, and two hand-synced literals that happen to coincide
# is the drift THEME_BONUS_STAGES' own comment forbids ("same values, one name, never two
# literals"). Direction is forced: ep_theme_belonging._UNJUDGED is built at module load, so it
# cannot pull from here; ep_theme_belonging imports only db + numpy + stdlib +
# market_adjusted_correlation (a leaf), so this does not cycle. The module alias is for ONE
# thing — `etb.fetch_closes`, the mi_daily_closes read `_load_comove_context` shares with the EP
# scan (I/O, not maths; looked up on the module at call time so tests can patch it there).
from agents.market_intelligence import ep_theme_belonging as etb  # noqa: E402
from agents.market_intelligence.ep_theme_belonging import (  # noqa: E402
    FIT_CONFIRMED, FIT_FAILED, FIT_REJECTED)


async def judge_theme_fit(
    ticker: str,
    *,
    description: str,
    sector: str | None,
    themes: list[dict],
    rs_composite: float | None = None,
    client=None,
) -> tuple[str, str | None, str]:
    """THE fit judgement, asked at EP time (ep_theme_belonging, 2026-09-13): does `ticker`
    CLEARLY fit one of `themes`? Same prompt body, same tool, same rules and same model as
    the nightly assignment pass — through the SAME primitive (`_assignment_turn`, #661) —
    deliberately not a second prompt, so "fits a theme" has ONE definition in the codebase.
    The nightly pass shows the model the whole board; this shows it only the themes the
    caller shortlisted (correlation narrows ~100 themes to a few, the judgement decides
    which one, or none).

    Returns (status, theme_name | None, rationale):
      FIT_CONFIRMED — the model assigned `ticker` to a theme IN `themes` (stage label
                      stripped, the `_strip_stage_label` idiom); `rationale` is its sentence.
      FIT_REJECTED  — the model returned no fit for this ticker, or named a theme that was
                      not offered (an echo is not a fit); `rationale` is its scratchpad line.
      FIT_FAILED    — no verdict: the call truncated or the model stopped without calling
                      the tool. NOT "rejected" — the caller must fall back, never conclude.
    API errors RAISE (the caller owns the timeout / fail-open policy). ONE bounded call with
    the assign tool as the ONLY tool and FORCED (`_ASSIGN_TOOL_FORCED`); the nightly's
    advisor loop is never entered — a `consult_advisor` block, impossible under the forced
    tool, would be "no verdict", not an Opus call. Telemetry lands on `ep_theme_fit_*` audit
    rows and the `ep_theme_fit` cost-meter caller, never on the nightly pass's rows
    (data_gated_reviews.yaml reads those as the NIGHTLY pass's health)."""
    tk = (ticker or "").upper()
    if not tk or not themes:
        return FIT_REJECTED, None, "nothing to judge"
    if not (description or "").strip():
        # The nightly pass refuses to cluster blind ("clustering blind produces bogus theme
        # assignments"); the same refusal applies here.
        return FIT_FAILED, None, "no description"
    stock = {"ticker": tk, "sector": sector or "Unknown", "description": description.strip()}
    if rs_composite is not None:
        stock["rs_composite"] = rs_composite
    turn = await _assignment_turn(
        client or _get_anthropic_client(),
        _assignment_messages(assignment_shared_prefix(themes), _assignment_body([stock])),
        tools=[_THEME_ASSIGNMENT_TOOL],
        tool_choice=_ASSIGN_TOOL_FORCED,
        caller="ep_theme_fit",
    )
    # The EP rows keep the shape the 2026-09-13 build gave them (batch 1/1 of a 1-stock pool,
    # no advisor) so anything written against them since keeps reading — #661 moved the
    # writer, not the row.
    if turn.outcome == "silent_stop":
        await log_audit_event(
            "ep_theme_fit_silent_stop",
            summary="Sonnet stopped without proposing assignments after 0 advisor call(s) (batch 1/1)",
            detail=json.dumps({
                "advisor_calls": 0,
                "response_text": turn.stop_text,
                "batch_no": 1,
                "n_batches": 1,
                "batch_size": 1,
                "candidate_pool_size": 1,
                "candidate_tickers": [tk],
            }),
        )
    if turn.outcome != "proposed":
        logger.warning(f"ep theme fit: {tk} — no verdict ({turn.outcome}); the caller falls back")
        return FIT_FAILED, None, f"no verdict ({turn.outcome})"
    proposals = [
        {"ticker": a.get("ticker", ""), "theme": a.get("theme", "")}
        for a in turn.assignments
    ]
    await log_audit_event(
        "ep_theme_fit_llm_proposed",
        summary=f"Sonnet proposed {len(proposals)} assignment(s) (batch 1/1, advisor_calls=0)",
        detail=json.dumps({
            "advisor_calls": 0,
            "proposals": proposals,
            "batch_no": 1,
            "n_batches": 1,
            "batch_size": 1,
            "candidate_pool_size": 1,
            "candidate_tickers": [tk],
        }),
    )
    no_fit_reason = (turn.no_fit.get(tk) or "").strip()
    offered = {(t.get("name") or ""): t for t in themes}
    for a in turn.assignments:
        if (a.get("ticker") or "").upper() != tk:
            continue
        name = _strip_stage_label(a.get("theme") or "")
        if name in offered:
            return FIT_CONFIRMED, name, (a.get("rationale") or "")[:500]
        logger.info(f"ep theme fit: {tk} → '{name}' was not on the shortlist — not a fit")
        return FIT_REJECTED, None, f"named a theme not offered: {name}"[:500]
    return FIT_REJECTED, None, (no_fit_reason or "no fit")[:500]


async def _sector_identity_gate(ticker: str, theme_name: str, theme: dict,
                                stocks_by_ticker: dict[str, dict]) -> bool:
    """TODAY's sector test, extracted VERBATIM from the assignment apply-loop on 2026-09-13
    (pure refactor — the sector-identity rejection, the sector-keyword fallback with its
    description rescue, and the Unknown-sector description-overlap check, with the same audit
    events). Returns True to admit, False to skip. It is now the FAIL-SAFE branch: the
    co-movement test in `_assign_uncovered_to_themes` runs first wherever the tape can judge
    the pair, and this decides only when it cannot (or the toggle is off)."""
    from agents.market_intelligence.universe import TICKER_DESC

    # Sector outlier check: reject if stock's sector is outlier vs theme
    stock_sector = stocks_by_ticker.get(ticker, {}).get("sector", "Unknown")
    theme_tickers = theme.get("tickers") or []
    theme_sectors = [stocks_by_ticker.get(tk, {}).get("sector", "Unknown") for tk in theme_tickers]
    known_sectors = [s for s in theme_sectors if s and s != "Unknown"]
    if stock_sector and stock_sector != "Unknown":
        if known_sectors and stock_sector not in known_sectors:
            logger.info(f"Assignment skipped: {ticker} sector '{stock_sector}' is outlier in '{theme_name}'")
            await log_audit_event(
                "assignment_skipped_sector_outlier",
                f"{ticker} ({stock_sector}) → '{theme_name}' (members: {sorted(set(known_sectors))})",
                json.dumps({
                    "ticker": ticker, "theme": theme_name,
                    "stock_sector": stock_sector,
                    "theme_known_sectors": sorted(set(known_sectors)),
                }),
            )
            return False
        elif not known_sectors:
            # Theme members all have unknown sectors (e.g. oil stocks outside top-300 RS).
            # The normal sector gate is blind — fall back to keyword overlap between the
            # stock's sector and the theme name+description. Zero overlap = obvious
            # cross-sector hallucination (e.g. "Electronic Technology" → "Crude Oil E&P").
            # KNOWN WEAKNESS (#46): broad sector labels like "Technology" rarely overlap
            # with specific theme keywords ("Optical", "Memory", etc.) — false-positive
            # rejections of valid Tech matches. Description-overlap fallback below is
            # the better gate; this branch should be deprecated once #46 ships the fix.
            sector_words = set(re.findall(r'\b\w{4,}\b', stock_sector.lower()))
            theme_text = (theme_name + " " + (theme.get("description") or "")).lower()
            theme_words = set(re.findall(r'\b\w{4,}\b', theme_text))
            if sector_words and theme_words and not sector_words.intersection(theme_words):
                # Try description-overlap as a second-chance gate before rejecting.
                # If the stock's description shares ≥2 keywords with the theme
                # description, treat the sector-keyword check as a false rejection.
                stock_desc = (TICKER_DESC.get(ticker) or "").lower()
                theme_desc = (theme.get("description") or "").lower()
                desc_words = set(re.findall(r'\b\w{4,}\b', stock_desc))
                theme_desc_words = set(re.findall(r'\b\w{4,}\b', theme_desc))
                desc_overlap = desc_words & theme_desc_words
                if len(desc_overlap) >= 2:
                    logger.info(
                        f"Assignment retained: {ticker} sector '{stock_sector}' lacks theme-name "
                        f"keyword overlap but description overlaps {sorted(desc_overlap)[:5]} — "
                        f"sector-keyword check overridden by description-overlap rescue"
                    )
                    await log_audit_event(
                        "assignment_sector_kw_overridden_by_desc",
                        f"{ticker} → '{theme_name}' (desc rescue: {sorted(desc_overlap)[:5]})",
                        json.dumps({
                            "ticker": ticker, "theme": theme_name,
                            "stock_sector": stock_sector,
                            "desc_overlap_words": sorted(desc_overlap)[:10],
                        }),
                    )
                else:
                    logger.info(
                        f"Assignment skipped: {ticker} sector '{stock_sector}' has zero keyword "
                        f"overlap with theme '{theme_name}' — likely cross-sector hallucination"
                    )
                    await log_audit_event(
                        "assignment_skipped_sector_kw",
                        f"{ticker} ({stock_sector}) → '{theme_name}' (zero kw overlap, no desc rescue)",
                        json.dumps({
                            "ticker": ticker, "theme": theme_name,
                            "stock_sector": stock_sector,
                            "theme_words_sample": sorted(theme_words)[:10],
                            "desc_overlap_words": sorted(desc_overlap)[:10] if desc_words else [],
                        }),
                    )
                    return False
    else:
        # Stock sector unknown — fall back to description keyword overlap as a sanity check.
        stock_desc = (TICKER_DESC.get(ticker) or "").lower()
        theme_desc = (theme.get("description") or "").lower()
        if stock_desc and theme_desc:
            desc_words = set(re.findall(r'\b\w{4,}\b', stock_desc))
            theme_words = set(re.findall(r'\b\w{4,}\b', theme_desc))
            if not desc_words.intersection(theme_words):
                logger.info(
                    f"Assignment skipped: {ticker} has Unknown sector and zero "
                    f"description overlap with '{theme_name}'"
                )
                await log_audit_event(
                    "assignment_skipped_desc_overlap",
                    f"{ticker} → '{theme_name}' (Unknown sector + zero desc overlap)",
                    json.dumps({"ticker": ticker, "theme": theme_name}),
                )
                return False

    return True


async def _assign_uncovered_to_themes(
    uncovered_stocks: list[dict],
    existing_themes: list[dict],
    stocks_by_ticker: dict[str, dict],
    theme_exclusions: dict[str, set[str]] | None = None,
    globally_banned: set[str] | None = None,
    cooldown_set: set[tuple[str, str]] | None = None,
    protected: set[tuple[str, str]] | None = None,
    comove_ctx: ComoveContext | None = None,
    rehome: "dict[str, RehomeCandidate] | None" = None,
    per_theme_cap: int | None = None,
    rehome_state: dict | None = None,
) -> tuple[list[dict], list[dict]]:
    """
    Ask Claude to assign uncovered stocks to existing themes where they clearly fit.
    Returns (remaining_uncovered, changelog_entries).
    theme_exclusions: mapping of theme_name → set of tickers permanently excluded from it.
    globally_banned: tickers that have been validation-removed from ≥ N distinct themes
        in the lookback window — filtered out before reaching the LLM.
    comove_ctx: the run's price context (2026-09-13). With it, each proposed pair is judged by
        market-adjusted co-movement at ASSIGN_COMOVE_BAR; a pair the tape cannot judge — and
        every pair when it is None — goes through today's sector test (`_sector_identity_gate`).
    rehome / per_theme_cap / rehome_state (#491 re-homing pass, 2026-10-03): the names in
        `rehome` are RE-HOMING candidates — a proposal for one is additionally refused when the
        target is Fading, when `per_theme_cap` admissions have already landed on that theme this
        run (counted on APPLY, so the two-pass deferral cannot double-count), or when the tape
        cannot judge the pair (NO sector fallback: the tape is the only trigger for a move).
        `rehome_state` collects the skip counters + per-theme counts across calls. All three
        None = byte-identical to the pre-2026-10-03 funnel.
    """
    if not uncovered_stocks or not existing_themes:
        return uncovered_stocks, []
    rehome = rehome or {}
    if rehome_state is None:
        rehome_state = {}
    from collections import Counter as _Counter
    _rh_per_theme: dict = rehome_state.setdefault("per_theme", _Counter())
    _rh_skipped: dict = rehome_state.setdefault("skipped", _Counter())
    # Which re-homing names the model ACTUALLY judged (their batch returned proposals) and which a
    # wall refused before apply (Fading / cap / unreadable pair / cooldown / exclusion). The 14-day
    # re-judge memory is written only for judged-minus-refused: a cap-deferred name waits a night, a
    # name whose batch failed is not frozen as "stays" for two weeks.
    _rh_judged: set = rehome_state.setdefault("judged", set())
    _rh_blocked: set = rehome_state.setdefault("blocked", set())

    async def _rh_refuse(kind: str, ticker: str, theme_name: str, why: str, **extra) -> None:
        """A wall refused a re-homing move: remember it, count it, audit `rehome_skipped_<kind>`."""
        _rh_blocked.add(ticker)
        _rh_skipped[kind] += 1
        await log_audit_event(f"rehome_skipped_{kind}", f"{ticker} → '{theme_name}' {why}",
                              json.dumps({"ticker": ticker, "theme": theme_name, **extra}))

    from agents.market_intelligence.universe import TICKER_DESC

    client = _get_anthropic_client()

    # Exclude stocks with no description — clustering blind produces bogus theme assignments.
    no_desc = [s["ticker"] for s in uncovered_stocks if not TICKER_DESC.get(s["ticker"])]
    if no_desc:
        logger.warning(
            f"[theme assign] Excluding {len(no_desc)} stocks with no description from assignment: {no_desc}. "
            f"Check _ensure_descriptions — yfinance may have returned no data for these tickers."
        )
    uncovered_stocks = [s for s in uncovered_stocks if TICKER_DESC.get(s["ticker"])]

    # Global ban filter — keeps untrusted tickers out of the prompt entirely.
    if globally_banned:
        banned_in_pool = [s["ticker"] for s in uncovered_stocks if s["ticker"] in globally_banned]
        if banned_in_pool:
            logger.info(
                f"[theme assign] Globally banned tickers excluded from assignment: {banned_in_pool}"
            )
        uncovered_stocks = [s for s in uncovered_stocks if s["ticker"] not in globally_banned]

    if not uncovered_stocks:
        return [], []

    # Load active cooldowns and inject as a hard constraint in the prompt.
    # #217: run_theme_engine passes its post-rescore fetch; fallback for direct calls.
    if cooldown_set is None:
        cooldown_set = await get_cooldown_set()
    cooldown_note = ""
    if cooldown_set:
        pairs = [f"{tk} from '{th}'" for tk, th in sorted(cooldown_set)]
        cooldown_note = (
            "\n\nCOOLDOWN CONSTRAINT — DO NOT assign these stocks to these themes "
            "(recently removed by validation, 14-day cooldown active):\n"
            + "\n".join(f"- {p}" for p in pairs)
            + "\n"
        )

    # Shared prefix: intro + FULL theme list. Every batch sees every theme, so
    # a stock's best home can never sit in "another batch" — only the STOCKS
    # are chunked. (The theme list is input-side context; input does not count
    # against the output ceiling that was truncating.)
    shared_prefix = assignment_shared_prefix(existing_themes)

    # ── Batch loop (2026-08-10): chunk the STOCKS, never the theme list ──────
    # Derivation of _ASSIGN_LLM_BATCH_SIZE at its definition. Chunk order is
    # the pool's RS order (assignment judges each stock against the full theme
    # list independently — unlike discovery there is no cross-stock clustering,
    # so contiguous slicing loses nothing).
    batches = _chunk_list(uncovered_stocks, _ASSIGN_LLM_BATCH_SIZE)
    n_batches = len(batches)
    if n_batches > 1:
        logger.info(
            f"Theme assignment: {len(uncovered_stocks)} candidates → {n_batches} "
            f"batches of ≤{_ASSIGN_LLM_BATCH_SIZE} stocks (output-bounding batching)"
        )
    # RUN-level advisor budget shared across batches — _MAX_ADVISOR_CALLS was
    # always a per-run cost bound and batching must not multiply it.
    advisor_state = {"calls": 0}
    assignments: list[dict] = []

    for batch_no, batch in enumerate(batches, 1):
        try:
            batch_props = await _propose_assignment_batch(
                client, batch, shared_prefix, cooldown_note,
                advisor_state, batch_no, n_batches, len(uncovered_stocks),
            )
            if rehome:
                _rh_judged.update(s["ticker"] for s in batch if s["ticker"] in rehome)
        except Exception as e:
            # #273: a credit-exhaustion BadRequestError is an APIError subclass, so
            # it would otherwise be MISLABELED transient and retry forever silently.
            # Detect + alert (deduped) at the top, before any branch.
            from agents.market_intelligence.llm_health import maybe_alert_credit_exhausted
            await maybe_alert_credit_exhausted("theme assignment", e)
            # Transient Anthropic failures (5xx, network, timeout) resolve next run —
            # route to a non-`_error` event_type so they don't trip the L1 invariant.
            # Proposals already collected from EARLIER batches are still applied
            # below (paid-for work is never dropped); the failed batch's stocks —
            # and all later batches' — simply stay uncovered this run.
            if isinstance(e, _THEME_TRANSIENT_EXC) and not isinstance(e, _THEME_RATELIMIT_EXC):
                logger.warning(
                    f"Claude theme assignment transient failure at batch {batch_no}/{n_batches} "
                    f"({type(e).__name__}: {e}) — remaining batches skipped, will retry next run."
                )
                await log_audit_event(
                    "assignment_api_failure",
                    summary=f"Theme assignment API failure at batch {batch_no}/{n_batches} — remaining batches skipped",
                    detail=f"{type(e).__name__}: {e}",
                )
            elif _THEME_RATELIMIT_EXC and isinstance(e, _THEME_RATELIMIT_EXC):
                logger.error(f"Claude theme assignment rate-limited at batch {batch_no}/{n_batches} — remaining batches skipped")
                await log_audit_event(
                    "assignment_rate_limited",
                    summary=f"Theme assignment rate-limited at batch {batch_no}/{n_batches} — remaining batches skipped",
                    detail=str(e),
                )
            else:
                logger.error(f"Claude theme assignment FAILED ({type(e).__name__}: {e}) — remaining batches skipped")
                await log_audit_event(
                    "assignment_error",
                    summary=f"Theme assignment error at batch {batch_no}/{n_batches} — remaining batches skipped",
                    detail=f"{type(e).__name__}: {e}",
                )
            break
        # Partition guarantee: a proposal only counts against the batch that
        # carried the stock, so a cross-batch echo (the model naming a ticker
        # it was not shown) can neither duplicate nor steal an assignment —
        # the batches partition the pool disjointly.
        batch_tickers = {s["ticker"] for s in batch}
        assignments.extend(a for a in batch_props if a.get("ticker", "") in batch_tickers)

    # Validate and apply assignments
    theme_by_name = {t["name"]: t for t in existing_themes}
    assigned_tickers: set[str] = set()
    changelog: list[dict] = []
    # The run summary the verify-live reads (a POSITIVE observable, not "no sector events").
    # `rejected_over_sector` is the MIRROR of `admitted_over_sector` and exists because the swap
    # is SYMMETRIC: the tape can also throw out a pair the sector label would have kept. Without
    # both directions on the same line, "member count rose" cannot be read as evidence either
    # way — a working change and an inert one produce the same net number (operator 2026-09-14,
    # replacing pre-registration P1 with a falsifiable pair).
    comove_stats = {"judged": 0, "admitted": 0, "rejected": 0, "admitted_over_sector": 0,
                    "rejected_over_sector": 0, "unjudgeable": 0}

    # TWO PASSES (2026-09-13). The apply-loop appends each admit to theme["tickers"] as it goes,
    # so whether a proposal to a 2-member theme meets a 3-member basket depends on where the
    # LLM's batches happened to put it: IREN on 2026-09-08 was proposed BEFORE BTDR in the same
    # batch, was judged against CIFR+CORZ alone, could not be judged, and fell to the sector
    # test — which rejected the headline case of the whole change. A pair the tape cannot judge
    # ONLY for want of members is deferred to a second pass, after this run's other admits have
    # landed; a pair still thin on the second pass takes the sector test (fail SAFE, unchanged).
    # Every other check re-runs on the deferred pair and is idempotent (no event on a pass).
    pending: list[dict] = list(assignments)
    for attempt in (1, 2):
        deferred: list[dict] = []
        for a in pending:
            ticker = a.get("ticker", "")
            theme_name = a.get("theme", "")
            rationale = a.get("rationale", "")

            # Validate theme exists. The prompt says "use the EXACT theme name from
            # the list above" — and that list renders Fading themes as
            # "Name [Fading]" (stage_note), so Sonnet faithfully echoes the suffix
            # (2026-06-10: BOT + OUST → 'Physical AI & Robotics [Fading]' both
            # silently dropped here). Strip a trailing bracketed stage label and
            # retry before giving up.
            theme = theme_by_name.get(theme_name)
            if not theme:
                stripped_name = _strip_stage_label(theme_name)
                theme = theme_by_name.get(stripped_name)
                if theme:
                    theme_name = stripped_name
            if not theme:
                # AUDIT, not just a rotating log line — a dropped proposal is a
                # silent assignment failure (feedback_no_silent_failures class).
                logger.warning(f"Assignment skipped: theme '{theme_name}' not found")
                await log_audit_event(
                    "assignment_theme_not_found",
                    f"{ticker} → '{theme_name}' dropped: no live theme by that name",
                    json.dumps({"ticker": ticker, "proposed_theme": theme_name}),
                )
                continue

            # Validate ticker is in uncovered pool
            if ticker not in {s["ticker"] for s in uncovered_stocks}:
                continue
            is_rehome = ticker in rehome   # #491 re-homing candidate (2026-10-03)

            # Honor persistent exclusions — uses fuzzy match so renames don't bypass it
            if theme_exclusions and ticker in _get_excluded_tickers_for_theme(theme_name, theme_exclusions):
                logger.info(f"Assignment blocked: {ticker} is permanently excluded from '{theme_name}'")
                await log_audit_event(
                    "assignment_skipped_exclusion",
                    f"{ticker} → '{theme_name}' blocked: persistent exclusion",
                    json.dumps({"ticker": ticker, "theme": theme_name}),
                )
                if is_rehome:
                    _rh_blocked.add(ticker)
                continue

            # ── #491 re-homing candidates (2026-10-03): never INTO a Fading theme; at most
            # per_theme_cap admissions into one theme per run (counted on apply, below) ──
            if is_rehome:
                if (theme.get("stage") or "") == "Fading":
                    await _rh_refuse("fading_target", ticker, theme_name,
                                     "refused: a re-homing move never targets a Fading theme")
                    continue
                if per_theme_cap is not None and _rh_per_theme[theme_name] >= per_theme_cap:
                    await _rh_refuse("cap", ticker, theme_name,
                                     f"deferred: {per_theme_cap} re-homing admissions already "
                                     f"landed on this theme tonight", cap=per_theme_cap)
                    continue

            # ── Membership test (2026-09-13, OPERATOR-SIGNED): the tape decides where it can ──
            # Market-adjusted co-movement of the candidate with the theme's members over the
            # sessions strictly before the run date, admitted at >= ASSIGN_COMOVE_BAR. A pair the
            # tape cannot judge (no history / thin basket / context missing / toggle off) falls to
            # today's sector test — `_sector_identity_gate`, verbatim — never to a silent admit.
            stock_sector = stocks_by_ticker.get(ticker, {}).get("sector", "Unknown")
            theme_tickers = theme.get("tickers") or []
            known_sectors = [
                sec for sec in (stocks_by_ticker.get(tk, {}).get("sector", "Unknown") for tk in theme_tickers)
                if sec and sec != "Unknown"
            ]
            cv = _comove_verdict(ticker, theme_tickers, comove_ctx)
            if cv is not None and cv.admit is not None:
                sector_says = _sector_identity_counterfactual(stock_sector, known_sectors)
                cv_detail = {
                    "ticker": ticker, "theme": theme_name, "corr": cv.corr,
                    "overlap_sessions": cv.overlap, "basket_n": cv.basket_n, "bar": ASSIGN_COMOVE_BAR,
                    "stock_sector": stock_sector, "theme_known_sectors": sorted(set(known_sectors)),
                    "sector_verdict": sector_says,
                }
                comove_stats["judged"] += 1
                if not cv.admit:
                    comove_stats["rejected"] += 1
                    if sector_says == "admit":
                        comove_stats["rejected_over_sector"] += 1
                    logger.info(f"Assignment skipped: {ticker} → '{theme_name}' co-moves at {cv.corr} "
                                f"< {ASSIGN_COMOVE_BAR} over {cv.overlap} sessions (sector test would "
                                f"have said: {sector_says})")
                    await log_audit_event(
                        "assignment_skipped_comove_below_bar",
                        f"{ticker} → '{theme_name}' rejected: co-movement {cv.corr} < {ASSIGN_COMOVE_BAR} "
                        f"(sector test: {sector_says})",
                        json.dumps(cv_detail),
                    )
                    continue
                comove_stats["admitted"] += 1
                if sector_says == "reject":
                    # The pre-registration's P4 observable: the pairs the sector label alone
                    # would have thrown out, admitted because they move with the theme.
                    comove_stats["admitted_over_sector"] += 1
                    await log_audit_event(
                        "assignment_comove_admitted_over_sector",
                        f"{ticker} ({stock_sector}) → '{theme_name}' admitted on co-movement {cv.corr} "
                        f"(members: {sorted(set(known_sectors))})",
                        json.dumps(cv_detail),
                    )
            else:
                if is_rehome:
                    # the tape is the ONLY trigger for a move — an unreadable pair is refused,
                    # never deferred to the sector label (#491 re-homing pass, 2026-10-03)
                    await _rh_refuse("unjudgeable", ticker, theme_name,
                                     f"refused: the tape cannot judge the pair "
                                     f"({cv.reason if cv else 'no context'}) — no sector fallback "
                                     f"for a re-homing move",
                                     reason=cv.reason if cv else "no_context")
                    continue
                if attempt == 1 and cv is not None and cv.reason == "thin_basket":
                    # Not enough MEMBERS yet — maybe because this run's other proposals to the
                    # same theme are still in the queue. Judge it again after they have landed.
                    # The sector counterfactual travels with it: on the second pass the label's
                    # own yeses land FIRST, so the tape gets the largest basket the night allows.
                    deferred.append({**a, "_sector_says": _sector_identity_counterfactual(stock_sector, known_sectors)})
                    continue
                if comove_ctx is not None:
                    comove_stats["unjudgeable"] += 1
                    logger.info(f"Assignment: {ticker} → '{theme_name}' cannot be judged by the tape "
                                f"({cv.reason if cv else 'no context'}) — sector test decides")
                if not await _sector_identity_gate(ticker, theme_name, theme, stocks_by_ticker):
                    continue

            # Hard cooldown filter — safety net in case Claude ignored the prompt constraint
            if (ticker, theme_name) in cooldown_set:
                logger.info(f"Assignment blocked by cooldown: {ticker} → '{theme_name}'")
                await log_audit_event(
                    "cooldown_blocked_assignment",
                    summary=f"Cooldown prevented {ticker} → '{theme_name}'",
                    detail="Claude ignored cooldown constraint — hard filter applied",
                )
                if is_rehome:
                    _rh_blocked.add(ticker)
                continue

            # Apply assignment
            if "tickers" not in theme:
                theme["tickers"] = []
            if ticker not in theme["tickers"]:
                theme["tickers"].append(ticker)
                if is_rehome:
                    _rh_per_theme[theme_name] += 1   # the per-theme cap counts landed admissions only
            assigned_tickers.add(ticker)
            changelog.append({
                "type": "ticker_assigned",
                "theme": theme_name,
                "ticker": ticker,
                "rationale": rationale,
            })
            logger.info(f"Assigned {ticker} → '{theme_name}': {rationale}")

        if not deferred:
            break
        # Second pass, ordered: pairs the sector test would admit first (they land on the theme
        # whether or not the tape can see them), then the fallbacks, then the label's rejections
        # — so a cross-sector co-mover proposed BEFORE a same-sector name in the same batch is
        # judged against the full basket, not against the batch order (IREN/BTDR 2026-09-08).
        _rank = {"admit": 0, "fallback": 1, "reject": 2}
        pending = sorted(deferred, key=lambda a: _rank.get(a.get("_sector_says"), 1))
        logger.info(f"Theme membership test: {len(pending)} pair(s) deferred for want of members — "
                    f"second pass against this run's admits")

    if comove_ctx is not None:
        logger.info(
            f"Theme membership test (co-movement, bar {ASSIGN_COMOVE_BAR}): judged {comove_stats['judged']} "
            f"proposed pair(s) — admitted {comove_stats['admitted']} "
            f"({comove_stats['admitted_over_sector']} the sector label would have rejected), "
            f"rejected {comove_stats['rejected']} "
            f"({comove_stats['rejected_over_sector']} the sector label would have ADMITTED), "
            f"{comove_stats['unjudgeable']} left to the sector test")
        if comove_stats["judged"] or comove_stats["unjudgeable"]:
            await log_audit_event(
                "assignment_comove_summary",
                summary=(f"Co-movement test: {comove_stats['admitted']} admitted "
                         f"({comove_stats['admitted_over_sector']} over the sector label), "
                         f"{comove_stats['rejected_over_sector']} rejected the label would have kept, "
                         f"{comove_stats['rejected']} rejected, {comove_stats['unjudgeable']} unjudgeable"),
                detail=json.dumps({**comove_stats, "bar": ASSIGN_COMOVE_BAR,
                                   "before_date": str(comove_ctx.before_date),
                                   "n_sessions": comove_ctx.n_sessions}),
            )

    # Immediately validate net-new assignments — don't wait for Mon/Wed/Fri scheduled run.
    # This catches LLM hallucinations before they ever hit the database.
    if assigned_tickers:
        for theme in existing_themes:
            newly_added = [tk for tk in (theme.get("tickers") or []) if tk in assigned_tickers]
            if not newly_added:
                continue
            # Run membership validation (THEME_MODEL) on just the new additions in context of this theme
            # #368's thesis-aware rule reached rescore, birth and Arm-B on 2026-08-04 and MISSED this
            # fourth caller, which kept judging a new member's static description against the theme
            # NAME alone — the 7/27 WULF/CORZ eviction class, sitting on the re-homing pass's critical
            # path (a converted miner lands in 'Emerging AI Compute…' and is evicted the same run on
            # "bitcoin miner"). Enforcing the signed rule here (2026-10-03), not a new criterion:
            # SSoT docs/architecture/theme_engine.md "Thesis-aware since #368".
            validated = await _validate_theme_membership(theme["name"], theme.get("tickers") or [], changelog,
                                                         protected=protected, thesis=theme.get("description"))
            removed = set(theme.get("tickers") or []) - set(validated)
            if removed:
                logger.info(f"Post-assignment validation removed {removed} from '{theme['name']}'")
                theme["tickers"] = validated
                assigned_tickers -= removed

    remaining = [s for s in uncovered_stocks if s["ticker"] not in assigned_tickers]
    return remaining, changelog


_THEME_DISCOVERY_TOOL = {
    "name": "report_themes",
    "description": "Report newly discovered investment themes from RS leader stocks.",
    "input_schema": {
        "type": "object",
        "properties": {
            # 2026-09-29: the pre-verdict analysis_scratchpad is gone (sonnet-5-5 refuses to
            # write reasoning out); `declined` AFTER the themes keeps the #486 "why did it
            # decline?" record. Also rename's tool (_rename_theme_to_fit_cluster).
            "themes": {
                "type": "array",
                "description": "List of newly discovered themes. Empty array if none found.",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": (
                                "Specific theme name e.g. 'Edge AI Inference', not 'Technology'. "
                                "Breadth must MATCH the members: every listed ticker must "
                                "individually fit this name — if a specific label excludes some "
                                "members, broaden the name or drop those members (#214)."
                            ),
                        },
                        "thesis": {
                            "type": "string",
                            "description": "2-3 sentences on what's driving this theme and why now.",
                        },
                        "tickers": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Ticker symbols belonging to this theme (minimum 3 — do not include stocks that don't clearly fit).",
                        },
                    },
                    "required": ["name", "thesis", "tickers"],
                },
            },
            "declined": {
                "type": "array",
                "description": "Candidate groups you did NOT report as themes, each with a short reason.",
                "items": {
                    "type": "object",
                    "properties": {
                        "tickers": {"type": "array", "items": {"type": "string"}},
                        "reason": {"type": "string", "description": "<=10 words"},
                    },
                    "required": ["tickers", "reason"],
                },
            },
        },
        "required": ["themes", "declined"],
    },
}

_ADVISOR_TOOL = {
    "name": "consult_advisor",
    "description": (
        "Consult the senior advisor (Opus) for a hard judgment call. Use sparingly — "
        "only when genuinely uncertain: e.g. borderline cluster coherence, ambiguous sub-theme split, "
        "or whether stocks truly share the same catalyst vs. superficial similarity. "
        "Do NOT use for obvious decisions. Advisor gives a direct verdict."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "The specific decision you need a second opinion on — be precise",
            },
            "context": {
                "type": "string",
                "description": "Relevant stocks, descriptions, RS scores, and your current thinking",
            },
        },
        "required": ["question", "context"],
    },
}

# Maximum advisor (Opus) calls per theme engine run — prevents runaway cost on edge cases
_MAX_ADVISOR_CALLS = 3


async def _call_advisor(question: str, context: str, caller: str = "") -> str:
    """Call Opus as a senior advisor for hard theme-clustering judgment calls."""
    client = _get_anthropic_client()
    try:
        resp = await client.messages.create(
            model=THEME_ADVISOR_MODEL,
            # 2026-08-13 (#479): do NOT raise this cap for at-cap pressure. This is a
            # FREEFORM-PROSE caller and it fills whatever cap it gets (p50 = exactly 600
            # at the old 600 cap on opus-4-8; the first opus-5 call pegged 1500) — the
            # same demand-unbounded class the 2026-08-10 theme fixes diagnosed. The fix
            # is the brevity contract in the system prompt below (bounds the demand);
            # verdict-first ordering means any residual cut clips tail reasoning only.
            max_tokens=max_tokens_for("theme_advisor_discovery"),  # one ceiling serves all 3 phase callers
            system=(
                "You are a senior market intelligence analyst (Qullamaggie/O'Neil methodology). "
                "Give direct, decisive answers. State your conclusion first, reasoning second. No hedging. "
                "KEEP IT SHORT: verdict on the first line, then at most 6 terse sentences of reasoning. "
                "Do not restate the question or the context; do not enumerate stock-by-stock."
            ),
            messages=[{"role": "user", "content": f"{question}\n\nContext:\n{context}"}],
        )
        verdict = first_text(resp)  # #544: never content[0]
        # Truncation honesty (#575): thinking is left ON for this call deliberately —
        # it's a genuinely freeform judgment call, not a fixed schema (see
        # shared/llm_thinking.py) — which means it can still consume the whole
        # (shared) ceiling and come back with verdict="" (blocks=['thinking'], zero
        # text — the exact shape that hit theme_validation 2026-08-19; this caller
        # itself tripped the live truncation alarm on 2026-08-12). Previously an
        # empty verdict fell through silently and a caller could read "" as "no
        # objection" rather than "the advisor never actually answered." Route it
        # through the SAME explicit fallback the except-path below already uses.
        if is_truncated(resp) or not verdict.strip():
            logger.warning(
                f"Advisor call for [{caller}] truncated or empty "
                f"(stop_reason={stop_reason(resp)}, blocks={content_block_types(resp)})"
                " — falling back to 'use your best judgment'")
            verdict = "Advisor unavailable — use your best judgment."
        await log_audit_event(
            "advisor_call",
            summary=f"[{caller}] {question[:120]}",
            detail=f"Q: {question}\n\nContext: {context[:500]}\n\nVerdict: {verdict}",
        )
        # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
        from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
        await log_anthropic_call_safe(
            model=THEME_ADVISOR_MODEL,
            caller=f"theme_advisor_{caller}",
            response=resp,
        )
        return verdict
    except Exception as e:
        logger.warning(f"Advisor call failed: {e}")
        return "Advisor unavailable — use your best judgment."


_SPLIT_TOOL = {
    "name": "propose_split",
    "description": (
        "Propose splitting one coherent sub-group out of a large theme, OR decline. "
        "Set split=null if the theme is already coherent and no clean sub-group exists."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            # 2026-09-29: pre-verdict analysis_scratchpad removed (sonnet-5-5 refuses to write
            # reasoning out); `reason` AFTER `split` keeps the why.
            "split": {
                "description": "null if no split warranted; otherwise the sub-theme to carve out.",
                "oneOf": [
                    {"type": "null"},
                    {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "Sub-theme name — must individually fit every ticker in the sub-group; never narrower than the members (#214)"},
                            "tickers": {"type": "array", "items": {"type": "string"}},
                            "thesis": {"type": "string", "description": "1-2 sentence thesis"},
                        },
                        "required": ["name", "tickers", "thesis"],
                    },
                ],
            },
            "reason": {"type": "string", "description": "One line (<=15 words): why this carve, or why none."},
        },
        "required": ["split", "reason"],
    },
}

# Minimum stocks for a valid sub-theme split
_SPLIT_MIN_STOCKS = 3
# Maximum stocks that can be split off at once (keeps the parent coherent)
_SPLIT_MAX_STOCKS = 8
# Theme must exceed this size to be eligible for splitting
MAX_THEME_STOCKS = 20


async def _split_fat_theme(
    theme: dict,
    stocks_by_ticker: dict[str, dict],
    advisor_calls_used: int,
    reason_line: str | None = None,
) -> tuple[dict | None, int]:
    """
    Ask Sonnet (with optional Opus escalation) whether a fat theme (>MAX_THEME_STOCKS)
    has a coherent sub-group worth splitting off.

    reason_line (ADR 0032 Phase 2 Route B): optional replacement for the default
    "has grown too broad (N stocks)" opening phrase — a template arg, not a
    second prompt. None (all pre-Phase-2 callers) ⇒ the prompt is byte-identical
    to today's.

    Returns (sub_theme_dict_or_None, total_advisor_calls_used).
    The sub_theme dict has keys: name, tickers, thesis, parent_theme.
    Failures return (None, advisor_calls_used) — never block the run.
    """
    from agents.market_intelligence.universe import TICKER_DESC

    tickers = list(theme.get("tickers") or [])
    name = theme["name"]

    stock_lines = []
    for tk in sorted(tickers):
        desc = TICKER_DESC.get(tk, "")
        rs_val = (stocks_by_ticker.get(tk) or {}).get("rs_composite")
        rs_str = f" RS {int(rs_val)}" if rs_val is not None else ""
        stock_lines.append(f"  {tk}{rs_str}: {desc[:100]}")

    reason = reason_line or f"has grown too broad ({len(tickers)} stocks)"
    prompt = f"""You are analyzing a theme that {reason}.
Your job: identify ONE coherent sub-group to split off as a more specific sub-theme.

Parent theme: {name}
Stocks:
{chr(10).join(stock_lines)}

SPLIT RULES:
- Propose at most ONE split
- Sub-group must have {_SPLIT_MIN_STOCKS}–{_SPLIT_MAX_STOCKS} stocks, all ideally RS >= 70
- Must represent a TIGHTER sub-industry (e.g. "compound semi wafer fabs" within a broad photonic semi theme)
- The sub-theme NAME must fit EVERY stock in the sub-group — never a label narrower than its members (#214)
- Must NOT split by market cap, geography, or vague similarity
- Parent theme must remain coherent after the split (at least 5 stocks remaining)
- If the theme is already tight/coherent → propose split=null

Self-check before calling propose_split WITHOUT advisor:
□ Is the sub-group a clearly distinct, named sub-industry?
□ Does the parent remain coherent after the split?
□ Would a momentum trader track these separately?
If any answer is "no" or "unsure" → call consult_advisor first.

OUTPUT FORMAT — IMPORTANT:
Do NOT write any free text outside the tool call. Put the carve (or null) in `split` and a one-line reason in `reason`. Free text outside the tool call wastes the output budget and can cause the response to truncate before `split` is emitted."""

    client = _get_anthropic_client()
    messages = [{"role": "user", "content": prompt}]
    advisor_calls = advisor_calls_used

    try:
        while True:
            response = await client.messages.create(
                model=THEME_MODEL,
                max_tokens=max_tokens_for("theme_split"),
                # thinking ON (2026-09-29): same as theme_assignment — the written-reasoning
                # field is gone, so the model's own thinking is where it reasons.
                tools=[_SPLIT_TOOL, _ADVISOR_TOOL],
                # `any` (2026-08-10, was `auto`): the assignment path's proven
                # recipe — the model MUST call propose_split or consult_advisor,
                # so pre-tool free text can never eat the output budget (the
                # 5/12-13 silent-stop class). The advisor path survives because
                # consult_advisor is itself a tool.
                tool_choice={"type": "any"},
                messages=messages,
            )
            # #377 cost meter — per-turn (each loop iter is a billed call).
            # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
            from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
            await log_anthropic_call_safe(model=THEME_MODEL, caller="theme_split",
                                           response=response)

            # TRUNCATION HONESTY (2026-08-10): a stop_reason='max_tokens'
            # response is NOT a verdict. Twice on 2026-08-10 a truncated split
            # response parsed as propose_split with the `split` key missing and
            # was logged as "Sonnet found theme already coherent" — an
            # affirmative lie. The #543 live alarm (llm_truncation_live +
            # Telegram) has already fired via the safe wrapper above; here we
            # just refuse to read the cut as a decline. No split this run —
            # the theme is still fat next run and gets re-attempted.
            if is_truncated(response):
                logger.warning(
                    f"[fat-theme split] '{name}': response TRUNCATED at max_tokens — NOT a "
                    f"decline; skipping split this run ({_TRUNCATION_ALARM_NOTE})")
                return None, advisor_calls

            tool_uses = [b for b in response.content if b.type == "tool_use"]

            if not tool_uses:
                # No tool called — treat as "no split"
                logger.info(f"[fat-theme split] '{name}': Sonnet returned no tool call → no split")
                return None, advisor_calls

            messages.append({"role": "assistant", "content": response.content})
            tool_results = []

            for block in tool_uses:
                if block.name == "propose_split":
                    split = block.input.get("split")
                    if not split:
                        logger.info(f"[fat-theme split] '{name}': Sonnet declined split")
                        await log_audit_event(
                            "fat_theme_no_split",
                            summary=f"No split: {name} ({len(tickers)} stocks)",
                            detail="Sonnet found theme already coherent.",
                        )
                        return None, advisor_calls

                    sub_tickers = [t.upper() for t in split.get("tickers", [])]
                    # Validate: tickers must be in parent, count in range
                    valid_tickers = [t for t in sub_tickers if t in tickers]
                    if len(valid_tickers) < _SPLIT_MIN_STOCKS:
                        logger.warning(f"[fat-theme split] '{name}': proposed split has too few valid tickers ({valid_tickers})")
                        return None, advisor_calls

                    sub_theme = {
                        "name": split["name"],
                        "tickers": valid_tickers,
                        "thesis": split.get("thesis", ""),
                        "parent_theme": name,
                    }
                    logger.info(
                        f"[fat-theme split] '{name}' → sub-theme '{sub_theme['name']}' "
                        f"({len(valid_tickers)} stocks: {valid_tickers})"
                    )
                    await log_audit_event(
                        "theme_split",
                        summary=f"Split: '{sub_theme['name']}' from '{name}' ({len(valid_tickers)} stocks)",
                        detail=f"Tickers: {valid_tickers}\nThesis: {sub_theme['thesis']}",
                    )
                    return sub_theme, advisor_calls

                elif block.name == "consult_advisor":
                    question = block.input.get("question", "")
                    context_str = block.input.get("context", "")
                    if advisor_calls >= _MAX_ADVISOR_CALLS:
                        advice = "Advisor call limit reached — use your best judgment."
                        logger.warning(f"[fat-theme split] advisor limit reached for '{name}'")
                    else:
                        advisor_calls += 1
                        logger.info(f"[fat-theme split] advisor call {advisor_calls}/{_MAX_ADVISOR_CALLS} for '{name}'")
                        advice = await _call_advisor(question, context_str, caller="split")
                        logger.info(f"[fat-theme split] advisor verdict: {advice[:300]}")

                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": advice,
                    })

            if tool_results:
                messages.append({"role": "user", "content": tool_results})
            else:
                break

    except Exception as e:
        # #376: credit exhaustion silently skips the split — alert it (deduped).
        from agents.market_intelligence.llm_health import maybe_alert_credit_exhausted
        await maybe_alert_credit_exhausted("theme split", e)
        logger.warning(f"[fat-theme split] '{name}': failed ({e}) — skipping split")

    return None, advisor_calls


async def _nominate_dominant_split_themes(
    all_themes: list[dict],
    stocks_by_ticker: dict[str, dict],
    *,
    arm_enabled: bool,
) -> list[dict]:
    """ADR 0032 Phase 2 Route B — bounded deliberate split nomination for a
    sole-sub-theme ecosystem-dominant theme (design doc §1.2). Behind
    THEME_SUBTHEME_ARM: arm OFF → [] with NO DB access (byte-identical engine).

    Eligibility (all illustrative pins — the §1.4 Part-2 grid sets them):
      stage not Fading/Retired AND no parent_theme (existing conditions)
      AND mapped to a real ecosystem (not None / E-UNASSIGNED)
      AND the ONLY active theme mapped to that ecosystem tonight  ← self-disarms:
          after a successful split the eco has 2 themes next night
      AND ≥ SPLIT_DOM_MIN_MEMBERS members AND ≥ SPLIT_DOM_MIN_STRONG RS-80+ members
      AND not already over MAX_THEME_STOCKS (that is the existing fat trigger's job)

    Returns ≤ DOM_SPLITS_PER_NIGHT themes (≤1 split/theme is structural — one
    `_split_fat_theme` call per theme in the caller's loop). Emits
    `theme_dominant_split_eligible` per nominee BEFORE the LLM runs — the
    trigger telemetry fires even when Sonnet declines the split. Never raises."""
    if not arm_enabled:
        return []
    try:
        from agents.market_intelligence.db import get_all_theme_ecosystems
        eco_map = await get_all_theme_ecosystems()
    except Exception as e:
        logger.warning(f"[dominant split] eco mapping fetch failed — Route B skipped: {e}")
        return []
    try:
        active = [t for t in all_themes if t.get("stage") not in ("Fading", "Retired")]
        from collections import Counter
        eco_counts = Counter(
            eco_map[t["name"]] for t in active if eco_map.get(t["name"])
        )
        nominees: list[dict] = []
        for t in active:
            if len(nominees) >= DOM_SPLITS_PER_NIGHT:
                break
            if t.get("parent_theme"):
                continue  # never split a sub-theme further
            eco = eco_map.get(t["name"])
            if not eco or eco == "E-UNASSIGNED":
                continue
            if eco_counts.get(eco, 0) != 1:
                continue  # sole-sub-theme only — the self-disarm predicate
            tickers = t.get("tickers") or []
            if len(tickers) < SPLIT_DOM_MIN_MEMBERS:
                continue
            if len(tickers) > MAX_THEME_STOCKS:
                continue  # already fat — the existing >20 trigger owns it
            strong = sum(
                1 for tk in tickers
                if ((stocks_by_ticker.get(tk) or {}).get("rs_composite") or 0) >= 80
            )
            if strong < SPLIT_DOM_MIN_STRONG:
                continue  # missing RS = not strong
            nominees.append(t)
            await log_audit_event(
                "theme_dominant_split_eligible",
                summary=f"Route B: '{t['name']}' is ecosystem-dominant ({eco}) — split nominee",
                detail=(
                    f"eco={eco} members={len(tickers)} rs80_plus={strong} "
                    f"pins: members>={SPLIT_DOM_MIN_MEMBERS} strong>={SPLIT_DOM_MIN_STRONG} "
                    f"cap={DOM_SPLITS_PER_NIGHT}/night"
                ),
            )
        return nominees
    except Exception as e:
        logger.warning(f"[dominant split] Route B nomination failed — skipped: {e}")
        return []


async def _apply_carryforward_deterministic_filter(
    themes: list[dict],
    globally_banned: set[str],
    cooldown_set: set[tuple[str, str]],
    stocks_by_ticker: dict[str, dict],
    comove_ctx: ComoveContext | None = None,
    as_of=None,
    operator_exempt: "OperatorExempt | None" = None,
) -> int:
    """Daily strip-only filter for theme carryforward members (2026-05-15).

    #727 (a) (2026-11-16) — THE SECTOR ARM (arm 3: `sector_outlier` + `comove_below_bar`, both start
    from the singleton-sector label) STANDS DOWN FOR A THEME, removing nothing, in two cases:
      * FLOOR — it can never take a theme under PRUNE_MIN_TICKERS (2). Counted on what the hard arms
        (ban / cooldown / deal pin) leave: if `members - hard removals - sector removals` < 2, the
        sector arm removes NOBODY from that theme tonight. "Odd one out" needs a group to be odd
        against; where every member carries a different sector every member is the odd one, and
        the arm emptied his 11-02 promotion (ROL / RTO / SMG, three sectors) on 11-03 and 11-05.
        A theme with a real majority is untouched by this rule: 2 + 1 still loses the 1.
      * HIS PROMOTION — a theme whose exact name is in `operator_exempt.nights_left` (the #655 (c)
        3-engine-night window, the SAME set Pass 1.5 reads; None = nothing exempt) is not judged
        by the sector arm at all; from night 4 it is filtered like any other theme.
    The hard arms are unaffected by both (a banned name still leaves his promotion, and bans can
    still empty a theme — STRIP-ONLY below). One audit row per theme per run, only when the arm
    WOULD have removed someone: `theme_sector_filter_floor_kept` / `theme_sector_filter_operator_exempt`.

    2026-09-13 (operator-signed): arm 3 is no longer a sector-IDENTITY test when `comove_ctx`
    is given. A singleton-sector member is KEPT when it co-moves with the rest of the theme
    at >= ASSIGN_COMOVE_BAR (leave-one-out, market-adjusted, sessions strictly before the run
    date) and stripped when it does not; a member the tape cannot judge is stripped exactly
    as before (fail SAFE). Without this the assignment change would churn: a name admitted on
    co-movement tonight would be stripped here tomorrow, before the LLM ever saw the board.
    `comove_ctx=None` is the pre-change filter, byte-for-byte.

    Closes the adds/removes asymmetry — the bug class that let 4 oncology
    biotechs (RVMD/AVBP/DAWN/AJRD) cycle through Satellite-named themes for
    ~3 weeks despite Fix B global ban + validation cooldowns. The theme
    engine ADDS daily (assignment + discovery) but historically only REMOVED
    semantically via LLM validation on Mon/Wed/Fri. Deterministic removes
    (banned tickers, active cooldowns, sector outliers) never ran against
    carryforward members at all — they survived every non-validation day.

    This filter runs daily, BEFORE assignment + discovery. For each
    carryforward theme, strip members that fail any of:
      1. Ticker is in Fix B's globally_banned set
      2. (ticker, theme_name) has an active validation cooldown
      3. Ticker is a sector outlier (singleton sector when ≥3 members)
      4. Ticker's price is PINNED BY AN ANNOUNCED DEAL (#671, `as_of` given)

    ARM 4 — WHY IT EXISTS, and it was found by an expectation that was WRONG. #671 filtered
    deal-pinned names out of all six RS pools on 2026-09-17 and its verify predicted that
    CBZ would therefore LEAVE `Management & Business Advisory Consulting Firms`. It did not,
    and could not: the pools gate what ENTERS discovery and assignment, while a theme's
    existing roster is carried forward through THIS function — which had no deal-pin arm at
    all. So a stock could be filtered out of every pool and still sit in a theme indefinitely.
    His complaint was a bought-out name reaching him; a theme is one of the surfaces it
    reaches him on. Measured 2026-09-18: 54 names deal-pinned, 0 in any pool, and FOUR still
    inside themes — CBZ, TECH, SAFT, UTZ.
    ⚠ `as_of=None` is the pre-change path byte-for-byte, so every existing caller and test is
    unaffected; the arm only runs when a date is supplied.

    STRIP-ONLY: never retires themes here. Themes with 0 members may be
      a) refilled by assignment LLM (uncovered ticker fits the thesis), OR
      b) caught by existing retirement logic AFTER assignment+discovery
         (recency-cap, PRUNE_MIN_TICKERS, etc.)
    Deferring retirement avoids the "theme dies before LLM can refill it"
    bug class.

    Emits one aggregate audit event per affected theme; reuses existing
    primitives (no new schema, no new LLM call, no new write authorities).
    Returns the count of tickers stripped across all themes.
    """
    from collections import Counter

    # ONE query for every theme's members, not one per theme — the pin classifier is a single
    # scan and calling it 130 times a night would be the cost mistake, not the correctness one.
    deal_pinned: set[str] = set()
    if as_of is not None:
        all_members = sorted({t for th in themes for t in (th.get("tickers") or [])})
        if all_members:
            try:
                from agents.market_intelligence.db import get_deal_pinned_tickers
                deal_pinned = await get_deal_pinned_tickers(as_of, all_members)
            except Exception as e:   # loud-ok: a classifier failure must not stop the nightly
                logger.error(f"Carryforward deal-pin arm skipped ({type(e).__name__}: {e}) — "
                             f"members kept; this is a MISSED strip, not a wrong one",
                             exc_info=True)

    stripped_total = 0
    for theme in themes:
        tickers = list(theme.get("tickers") or [])
        if not tickers:
            continue
        theme_name = theme["name"]

        banned_hits = [t for t in tickers if t in globally_banned]
        cooldown_hits = [
            t for t in tickers if (t, theme_name) in cooldown_set
        ]

        # Sector outliers: reuse _strip_sector_outliers logic (singleton sector
        # when ≥3 members + at least one non-Unknown sector). The existing
        # function operates per-merge; here we apply the same logic per-theme
        # without that gate.
        sector_outliers: list[str] = []
        comove_below_bar: list[str] = []
        comove_kept: list[str] = []
        if len(tickers) >= 3:
            sector_of = {
                t: stocks_by_ticker.get(t, {}).get("sector") or "Unknown"
                for t in tickers
            }
            known = [s for s in sector_of.values() if s != "Unknown"]
            if known:
                counts = Counter(known)
                singleton_sectors = {
                    s for s, n in counts.items() if n == 1 and len(counts) > 1
                }
                for t in tickers:
                    if sector_of[t] not in singleton_sectors:
                        continue
                    # 2026-09-13: the tape decides where it can; the label only where it cannot.
                    cv = _comove_verdict(t, tickers, comove_ctx)
                    if cv is not None and cv.admit is True:
                        comove_kept.append(t)
                    elif cv is not None and cv.admit is False:
                        comove_below_bar.append(t)
                    else:
                        sector_outliers.append(t)

        if comove_kept:
            logger.info(
                f"Carryforward filter: '{theme_name}' keeps cross-sector member(s) {comove_kept} — "
                f"co-move with the theme at >= {ASSIGN_COMOVE_BAR}")
        pinned_hits = [t for t in tickers if t in deal_pinned]

        # #727 (a): the sector arm stands down (see the docstring). Promotion first — it is the
        # stronger statement and the row then says whose theme it is.
        hard = set(banned_hits) | set(cooldown_hits) | set(pinned_hits)
        sector_arm = set(sector_outliers) | set(comove_below_bar)
        if sector_arm:
            left = (operator_exempt.nights_left.get(theme_name)
                    if operator_exempt is not None else None)
            would_remain = len(tickers) - len(hard | sector_arm)
            stood_down = (
                f"theme={theme_name}\npre_size={len(tickers)}\n"
                f"would_have_removed={sorted(sector_arm)}\n"
                f"sector_outlier={sorted(sector_outliers)}\n"
                f"comove_below_bar={sorted(comove_below_bar)}\n"
                f"would_have_remained={would_remain} floor={PRUNE_MIN_TICKERS}\n"
                f"hard_arm_removals={sorted(hard)}"
            )
            if left:
                k = OPERATOR_PASS1_5_EXEMPT_NIGHTS - left + 1
                logger.info(
                    f"Carryforward filter: '{theme_name}' sector arm SKIPPED — operator-promoted, "
                    f"night {k} of {OPERATOR_PASS1_5_EXEMPT_NIGHTS}; kept {sorted(sector_arm)}")
                await log_audit_event(
                    THEME_SECTOR_FILTER_OPERATOR_EXEMPT,
                    summary=(f"{theme_name}: sector filter skipped (operator-promoted, night {k} of "
                             f"{OPERATOR_PASS1_5_EXEMPT_NIGHTS}); kept {len(sector_arm)} member(s)"),
                    detail=stood_down + f"\nnight={k} of {OPERATOR_PASS1_5_EXEMPT_NIGHTS}",
                )
                sector_outliers, comove_below_bar = [], []
            elif would_remain < PRUNE_MIN_TICKERS:
                logger.info(
                    f"Carryforward filter: '{theme_name}' sector arm STOOD DOWN — removing "
                    f"{sorted(sector_arm)} would leave {would_remain} member(s) "
                    f"(floor {PRUNE_MIN_TICKERS})")
                await log_audit_event(
                    THEME_SECTOR_FILTER_FLOOR_KEPT,
                    summary=(f"{theme_name}: sector filter kept {len(sector_arm)} member(s) — "
                             f"removing them would leave {would_remain} "
                             f"(floor {PRUNE_MIN_TICKERS})"),
                    detail=stood_down,
                )
                sector_outliers, comove_below_bar = [], []

        to_remove = (set(banned_hits) | set(cooldown_hits) | set(sector_outliers)
                     | set(comove_below_bar) | set(pinned_hits))
        if not to_remove:
            continue

        new_tickers = [t for t in tickers if t not in to_remove]
        theme["tickers"] = new_tickers
        stripped_total += len(to_remove)

        # One aggregate audit per affected theme (mirrors theme_pass1_protect_strip
        # pattern). Per-ticker rows would balloon the audit log without adding
        # signal beyond what the reason buckets already convey.
        reason_parts = []
        if pinned_hits:
            reason_parts.append(f"deal_pinned={sorted(pinned_hits)}")
        if banned_hits:
            reason_parts.append(f"banned={sorted(banned_hits)}")
        if cooldown_hits:
            reason_parts.append(f"cooldown={sorted(cooldown_hits)}")
        if sector_outliers:
            reason_parts.append(f"sector_outlier={sorted(sector_outliers)}")
        if comove_below_bar:
            reason_parts.append(f"comove_below_bar={sorted(comove_below_bar)}")
        if comove_kept:
            reason_parts.append(f"comove_kept={sorted(comove_kept)}")
        await log_audit_event(
            "theme_carryforward_filter_stripped",
            summary=(
                f"{theme_name}: stripped {len(to_remove)} ticker(s) "
                f"({', '.join(p.split('=')[0] for p in reason_parts)})"
            ),
            detail=(
                f"theme={theme_name}\n"
                f"pre_size={len(tickers)} post_size={len(new_tickers)}\n"
                + "\n".join(reason_parts)
            ),
        )

    if stripped_total > 0:
        logger.info(
            f"Carryforward deterministic filter: stripped {stripped_total} "
            f"ticker(s) across themes (banned + cooldown + sector outliers)"
        )
    return stripped_total


def _strip_stage_label(name: str) -> str:
    """'Name [Fading]' → 'Name'. The assignment prompt renders Fading themes
    with a trailing stage label AND tells Sonnet to copy the EXACT name from
    that list — so the echo is the model following instructions, and the
    lookup must tolerate it (2026-06-10 BOT/OUST silent-drop class). Trailing
    alphabetic bracket groups only; bracketed years/figures mid-name survive."""
    return re.sub(r"\s*\[[A-Za-z]+\]\s*$", "", name or "")


# ═══════════════════════════════════════════════════════════════════════════════════════════
# MEMBERSHIP TEST — market-adjusted CO-MOVEMENT replaces the sector-identity test
# (2026-09-13, OPERATOR-SIGNED — SSoT: docs/architecture/theme_engine.md change log 2026-09-13;
#  evidence: docs/analysis/cross_industry_themes_2026-09-13.md)
#
# WHAT WAS WRONG WITH THE SECTOR TEST. Three sites asked the same question — "does this name's
# top-level sector label match the theme's?" — at assignment (`_sector_identity_gate`), at birth
# (`_strip_sector_outliers`) and every night on carryforward members
# (`_apply_carryforward_deterministic_filter`). Measured on 389 accepted and 83 rejected
# name↔theme pairs with price history: the names it ADMITS move with their themes at 0.65 and the
# names it REJECTS at 0.61 (a random board stock ≈ 0.05). The label was testing the data vendor's
# filing cabinet, not the tape — IREN sits at 0.70-0.83 with CIFR/CORZ/BTDR (as tight as they sit
# with each other) and was excluded from the theme named after it solely because mi_stock_scores
# files it as Financial Services and them as Technology.
#
# THE REPLACEMENT is the question the sector label was a proxy for, asked directly: the
# candidate's market-adjusted (SPY-subtracted) daily returns over the ASSIGN-lookback sessions
# STRICTLY BEFORE the run date, correlated with the equal-weight basket of the theme's members
# (leave-one-out when the candidate is itself a member). The maths is
# `market_adjusted_correlation`'s (#660, 2026-09-18: moved out of `ep_theme_belonging`, a PEER
# both import) — imported, never re-derived — so the EP scan and the nightly engine cannot
# disagree about what "co-moves" means.
#
# FAIL DIRECTION (explicit): a pair the tape CANNOT judge — no price history, fewer than
# BELONGING_MIN_OVERLAP_SESSIONS overlapping sessions, a basket with fewer than
# BELONGING_MIN_BASKET_MEMBERS members that have history, the closes read failing, or the toggle
# OFF — falls back to TODAY's sector test at that site, byte-for-byte. It is never silently
# admitted. `comove_ctx=None` is that fallback, structurally: every site's pre-change code path
# is the `None` branch.
#
# THE TOGGLE (`theme_assign_comove`, mi_safeguard_state / env THEME_ASSIGN_COMOVE_ENABLED,
# DEFAULT ON — he signed it). Revert with NO redeploy (~60s cache lag):
#     INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at)
#     VALUES ('theme_assign_comove', 'global', 'off', NOW(), NOW())
#     ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW();
# Nothing in this module writes to mi_safeguard_state.
# ═══════════════════════════════════════════════════════════════════════════════════════════
from dataclasses import dataclass

# THE BAR. Derivation (docs/analysis/cross_industry_themes_2026-09-13.md, 60 sessions,
# SPY-subtracted): real theme members sit 0.5-0.8, a random board stock ≈ 0.05; 0.35 separates
# every case measured — admits IREN 0.70+, MSTR 0.65, CMC 0.60, GPN 0.54; rejects OTTR -0.14,
# ECO -0.11, SEDG 0.16, AGX 0.29. ⚠ THIS IS A PER-PAIR TEST: the LLM has already nominated ONE
# (stock, theme) pair and this judges that pair. The same number used to pick the BEST of ~119
# themes admits nonsense (Dominion Energy matched a fracking theme at 0.45) — that is a different
# use with its own bar (`ep_theme_belonging.BELONGING_CORR_BAR`, same value today, free to
# diverge). Do not raise this bar to fix the best-of-many problem. Registered in
# scripts/gate_provenance_registry.py (plain assignment on purpose — the provenance parser reads
# `NAME = <literal>`).
ASSIGN_COMOVE_BAR = 0.35
ASSIGN_COMOVE_TOGGLE: tuple[str, str] = ("theme_assign_comove", "THEME_ASSIGN_COMOVE_ENABLED")
ASSIGN_COMOVE_DEFAULT_ON: bool = True


@dataclass
class ComoveContext:
    """The nightly run's price context, built ONCE per run by `_load_comove_context`:
    market-adjusted log returns per ticker over the sessions STRICTLY BEFORE `before_date` (the
    run date — no lookahead). Passed down to the three membership-test sites (and, since
    2026-09-25, to the sector cap's re-homing — `_admit_rehomed_members`); `None` at any site
    means "cannot judge" and that site runs its fallback (the sector test; the validator for a
    re-homed member)."""
    before_date: date
    excess: dict[str, Any]        # ticker -> np.ndarray, aligned to the N return sessions
    n_sessions: int               # N
    n_rows: int                   # mi_daily_closes rows read (cost telemetry)


@dataclass(frozen=True)
class ComoveVerdict:
    """One pair's verdict. `admit` True/False = the tape decided; None = cannot judge -> the
    caller MUST fall back to the sector test (never admit on None)."""
    admit: bool | None
    corr: float | None
    overlap: int                  # sessions the correlation was read on
    basket_n: int                 # members (with history) in the basket, after leave-one-out
    reason: str                   # comoves | below_bar | no_history | thin_basket


async def _read_assign_comove_toggle() -> bool:
    """The reversion toggle, default ON. DB row > env > default; a DB error -> env/default
    (grade-quality toggle, not capital — db.get_runtime_toggle's own fail direction)."""
    from agents.market_intelligence.db import get_runtime_toggle
    # Literals on purpose: scripts/live_rules.py discovers runtime toggles by regex over
    # `get_runtime_toggle("<name>", "<ENV>")`; a tuple-unpack call is invisible to the nightly
    # docs-vs-prod drift check. ASSIGN_COMOVE_TOGGLE stays the one name tests and docs use, and
    # tests/test_theme_assign_comove.py pins the two to each other through the real discoverer.
    return bool(await get_runtime_toggle("theme_assign_comove", "THEME_ASSIGN_COMOVE_ENABLED",
                                         default=ASSIGN_COMOVE_DEFAULT_ON))


async def _build_comove_context(tickers: "set[str] | list[str]", before_date: date) -> ComoveContext:
    """ONE mi_daily_closes read: `tickers` + SPY over the calendar window that covers
    BELONGING_LOOKBACK_SESSIONS sessions, all STRICTLY before `before_date` (the fetch asks for
    `< before_date` AND `session_index` re-applies it — the no-lookahead guarantee never rests on a
    WHERE clause alone). RAISES on any failure and writes nothing: `_load_comove_context` is the
    fail-safe wrapper the membership-test sites use; the #655 fold calls this directly because its
    failed read must not write `theme_comove_context_failed` ("the membership-test sites fell back
    to the sector test" — which a failed fold read does not cause); the fold records its own skip."""
    syms = {(t or "").upper() for t in tickers if t} | {mac.MARKET_TICKER}
    closes, n_rows = await etb.fetch_closes(
        syms, before_date - timedelta(days=mac.CALENDAR_DAYS_FOR_LOOKBACK), before_date)
    sessions = mac.session_index(closes.get(mac.MARKET_TICKER, {}), before_date,
                                 mac.BELONGING_LOOKBACK_SESSIONS)
    if len(sessions) < 2:
        raise RuntimeError(f"no {mac.MARKET_TICKER} closes before {before_date} — nothing to adjust against")
    market = mac.log_returns(closes.get(mac.MARKET_TICKER, {}), sessions)
    excess = mac.excess_returns(closes, sessions, market)
    ctx = ComoveContext(before_date=before_date, excess=excess,
                        n_sessions=len(sessions) - 1, n_rows=n_rows)
    logger.info(
        f"Theme membership test: co-movement context ready — {len(excess)} tickers with returns "
        f"over {ctx.n_sessions} sessions before {before_date} ({n_rows} close rows)")
    return ctx


async def _load_comove_context(tickers: "set[str] | list[str]", before_date: date) -> ComoveContext | None:
    """The nightly run's price context, built ONCE per run by `_build_comove_context`. Returns None
    on ANY failure — the callers then run today's sector test (fail SAFE), loudly: an audit row
    records why."""
    try:
        return await _build_comove_context(tickers, before_date)
    except Exception as e:  # loud-ok: the membership test fails SAFE to the sector test, and says so
        logger.warning(f"Theme membership test: co-movement context FAILED ({type(e).__name__}: {e}) "
                       f"— every site runs the sector test tonight")
        await log_audit_event(
            "theme_comove_context_failed",
            summary=f"Co-movement context failed — sector test used tonight ({type(e).__name__})",
            detail=f"before_date={before_date} tickers={len(tickers)} error={e}",
        )
        return None


def _comove_verdict(ticker: str, member_tickers: "list[str] | tuple[str, ...]",
                    ctx: ComoveContext | None) -> ComoveVerdict | None:
    """THE per-pair test: `ticker` against the equal-weight basket of `member_tickers`
    (leave-one-out if it is among them), admitted at >= ASSIGN_COMOVE_BAR. Pure and sync — the
    birth strip is called synchronously. Returns None when there is no context (toggle OFF or
    the read failed) and a verdict with `admit=None` when THIS pair cannot be judged; both mean
    "run the sector test". Never admits on missing data."""
    if ctx is None:
        return None
    t = (ticker or "").upper()
    vec = ctx.excess.get(t)
    if vec is None:
        return ComoveVerdict(admit=None, corr=None, overlap=0, basket_n=0, reason="no_history")
    # One basket, this theme only. build_baskets keys on stage so the EP scan can skip Fading —
    # here the stage is whatever the theme's is (assignment offers Fading themes too), so a
    # sentinel stage selects exactly this one theme and no other rule leaks in.
    others = [m for m in member_tickers if (m or "").upper() != t]
    baskets = mac.build_baskets([{"name": "_pair", "stage": "_pair", "tickers": others}],
                                ctx.excess, stages=("_pair",))
    if not baskets:
        with_history = sum(1 for m in others if (m or "").upper() in ctx.excess)
        return ComoveVerdict(admit=None, corr=None, overlap=0, basket_n=with_history, reason="thin_basket")
    corr, overlap, used = mac.correlate(vec, baskets[0], exclude=t)
    if corr is None:
        return ComoveVerdict(admit=None, corr=None, overlap=overlap, basket_n=used,
                             reason=_comove_reason(corr, used))
    return ComoveVerdict(admit=corr >= ASSIGN_COMOVE_BAR, corr=round(corr, 4), overlap=overlap,
                         basket_n=used, reason=_comove_reason(corr, used))


def _comove_reason(corr: float | None, used: int) -> str:
    """The one reading of a `mac.correlate` result, shared by the assignment pair test and the
    re-homing pass: unjudgeable → thin_basket (too few members with history) / no_history;
    judged → comoves at >= ASSIGN_COMOVE_BAR, else below_bar."""
    if corr is None:
        return "thin_basket" if used < mac.BELONGING_MIN_BASKET_MEMBERS else "no_history"
    return "comoves" if corr >= ASSIGN_COMOVE_BAR else "below_bar"


def _hard_guard_refusal(ticker: str, theme_name: str, excluded: "set[str]",
                        cooldown_set: "set[tuple[str, str]] | None") -> "str | None":
    """PURE: the two HARD guards on a (ticker, theme) pair, in their one order — "exclusion" (an
    operator ban on the theme, `_get_excluded_tickers_for_theme`), then "cooldown" (a live
    validation / re-homing cooldown FROM that theme, `db.get_cooldown_set`); None = neither bars it.
    The ONE definition: `_membership_path` (sector-cap re-homing, the #655 fold) and the nightly
    shadow promotion (`_strip_guarded_promotion_members`, #491 U2) all call it, so the wall cannot
    be copied wrong in one of them."""
    if ticker in excluded:
        return "exclusion"
    if cooldown_set and (ticker, theme_name) in cooldown_set:
        return "cooldown"
    return None


def _membership_path(ticker: str, target_name: str, target_tickers: "list[str]",
                     ctx: ComoveContext | None, excluded: "set[str]",
                     cooldown_set: "set[tuple[str, str]] | None") -> "tuple[str, ComoveVerdict | None]":
    """PURE: the ONE 'may this ticker join that theme' rule the sector cap's re-homing
    (`_admit_rehomed_members`) and the #655 fold (`_small_fold_member_verdict`) both apply: the two
    hard guards first (`_hard_guard_refusal` — an operator exclusion; a live validation cooldown from
    the target), then the tape (`_comove_verdict`). A pair the tape cannot judge never passes. Returns
    (path, verdict): "exclusion" / "cooldown" with no verdict, "tape" with the judged `ComoveVerdict`
    (admit or reject), "unjudgeable" with the unjudged verdict (None = no context at all). Each caller
    builds its OWN audit-row shape from this — those rows are operator-queried and stay byte-identical."""
    refusal = _hard_guard_refusal(ticker, target_name, excluded, cooldown_set)
    if refusal:
        return refusal, None
    cv = _comove_verdict(ticker, target_tickers, ctx)
    if cv is not None and cv.admit is not None:
        return "tape", cv
    return "unjudgeable", cv


def _sector_identity_counterfactual(stock_sector: str | None, known_sectors: list[str]) -> str:
    """What the sector-identity test WOULD have said about this pair — recorded on every
    co-movement audit row so the change's effect is readable in prod without a new instrument
    (pre-registration row P4). 'reject' = the singleton-sector rejection; 'admit' = same sector;
    'fallback' = the keyword/description paths (stock or theme sector unknown)."""
    if not stock_sector or stock_sector == "Unknown" or not known_sectors:
        return "fallback"
    return "admit" if stock_sector in known_sectors else "reject"


def _strip_sector_outliers(theme: dict, stocks_by_ticker: dict[str, dict],
                           comove_ctx: ComoveContext | None = None) -> dict:
    """
    Remove tickers whose sector is a lone outlier vs the rest of the theme.

    Logic: find the majority sector group. Any ticker in a completely different
    top-level sector (e.g. Consumer Cyclical in a metals theme) gets dropped —
    unless it's Unknown (no sector data), in which case it's kept.

    A ticker is an outlier if its sector doesn't appear in the majority and it's
    the only one with that sector.

    2026-09-13 (operator-signed): with `comove_ctx`, a singleton-sector member is KEPT when
    it co-moves with the rest of the new theme at >= ASSIGN_COMOVE_BAR (leave-one-out) and
    dropped when it does not; a member the tape cannot judge is dropped exactly as before
    (fail SAFE). `comove_ctx=None` is the pre-change function, byte-for-byte.
    """
    tickers = list(theme.get("tickers", []))
    if len(tickers) < 3:
        return theme

    from collections import Counter
    sector_of = {t: stocks_by_ticker.get(t, {}).get("sector") or "Unknown" for t in tickers}
    known = [s for s in sector_of.values() if s != "Unknown"]
    if not known:
        return theme

    counts = Counter(known)
    # A sector is "minority of 1" if it appears exactly once and there are other sectors
    singleton_sectors = {s for s, n in counts.items() if n == 1 and len(counts) > 1}

    kept_by_tape: list[str] = []
    for t in tickers:
        if sector_of[t] not in singleton_sectors:
            continue
        cv = _comove_verdict(t, tickers, comove_ctx)
        if cv is not None and cv.admit is True:
            kept_by_tape.append(t)
        elif cv is not None:
            logger.info(f"Theme '{theme.get('name')}': {t} ({sector_of[t]}) not kept by the tape — "
                        f"{cv.reason} corr={cv.corr} overlap={cv.overlap} basket={cv.basket_n}")

    clean_tickers = [t for t in tickers if sector_of[t] not in singleton_sectors or t in kept_by_tape]
    if kept_by_tape:
        logger.info(f"Theme '{theme.get('name')}': kept cross-sector member(s) {kept_by_tape} — "
                    f"co-move with the theme at >= {ASSIGN_COMOVE_BAR}")
    if len(clean_tickers) < len(tickers):
        dropped = [t for t in tickers if t not in clean_tickers]
        logger.info(f"Theme '{theme['name']}': dropped sector outliers {dropped}")

    return {**theme, "tickers": clean_tickers}


# ═══════════════════════════════════════════════════════════════════════════════════════════
# RE-HOMING PASS — custody by the tape (#491, 2026-10-03, OPERATOR-SIGNED "Rec on all";
#  SSoT: docs/architecture/theme_engine.md change log 2026-10-03; design:
#  docs/analysis/491_pivot_migration_proposal_2026-10-03.md §2)
#
# THE GAP. A stock whose business pivoted (the ex-bitcoin-miners now selling AI compute) had
# no way to LEAVE its legacy theme: a covered member is never offered to another theme
# (covered-exclusivity, run_theme_engine Step 2), and the only exits were an RS prune, a
# validation removal, a strip, the 2-theme cap or the theme dying. Measured on prod
# 2026-10-03: all 7 pivoted miners co-move with 'Emerging AI Compute & Cloud Infrastructure
# Platforms' at 0.57-0.75 while 2 sat in a 2-stock Fading miners theme they could not leave.
#
# THE VERB. A nightly pass over the standing board, AFTER the carryforward strip and BEFORE
# assignment, feeding the SAME assignment funnel (`_assign_uncovered_to_themes`) with members
# the tape says are misfiled. Two-stage, the shape ep_theme_belonging adopted after one-stage
# correlation admitted a utility into a fracking theme: the TAPE FILTERS (>= ASSIGN_COMOVE_BAR
# to the proposed theme, never a sector fallback for these names), the assignment JUDGEMENT
# DECIDES (same prompt, same tool, same rules as every other assignment). A confirmed fit
# MOVES the member: appended to the target (the funnel's own append), stripped from every
# current home the same run, a REHOME_COOLDOWN_DAYS (name, home) cooldown written so the
# carryforward strip blocks a bounce-back mechanically, one `theme_member_rehomed` audit row
# per (name, home) and one `ticker_rehomed` changelog line for the nightly themes message.
#
# FEEDERS (each price-action-anchored; the orphan reach D2 was ruled NO 2026-10-03 — a name in
# no theme waits for its RS or a Lane-2 seed, exactly as before):
#   (i)   a covered member misfiled on #655 G2's signed shape — own tie < bar AND another
#         live non-Fading theme >= bar AND >= own + REHOME_G2_MARGIN — PLUS the unjudgeable-
#         home arm (D3): a home the tape cannot read (2-member theme -> leave-one-out basket
#         of 1) AND another theme >= bar. Without that arm the headline case (CIFR/HUT in a
#         2-stock theme) can never move — the IREN/BTDR 2026-09-08 shape.
#   (iii) the NOVEL uncovered members of a Lane-1 newborn the birth gate suppressed as `join`
#         (run_theme_engine Step 3a.5) — offered to the join target instead of discarded (the
#         08-05 design's M1). A JOIN, not a move: no home to leave, no cooldown.
#
# WALLS. Never INTO a Fading theme (the pass offers non-Fading themes only and the funnel
# re-checks). Operator rulings outrank the tape: a /bypass-protected (name, home) pair is never
# a candidate and never stripped; an exclusion on the target blocks the pair in the funnel.
# One JUDGEMENT per name per REHOME_REJUDGE_DAYS (its own `theme_rehome_judged` rows), so a
# rejected name is not re-asked nightly. At most REHOME_PER_TARGET_CAP admissions INTO one
# theme per night (seven ex-miners into a 4-member theme in one night would make it a miners
# theme by count and invite the #214 rename). At most REHOME_MAX_CANDIDATES candidates per
# night (one assignment batch), ranked by target tape; the PRE-cap count is audited so the
# pre-registration's volume tripwire stays falsifiable. The rehome cooldown carries the
# REHOME_REASON_PREFIX and db.get_globally_banned_tickers EXCLUDES it — a cohort that left
# three churned homes must not be banned from its destination by its own moves.
#
# ⚠ KNOWN, ACCEPTED (db.add_validation_cooldown's ON CONFLICT): writing a rehome cooldown onto
# an EXISTING (name, home) validation row overwrites its reason (that row then leaves the global
# ban count) and resets `bypassed` — which is why a protected pair is excluded at selection AND
# re-checked before the write. A later validation removal on the same pair overwrites the
# `rehome:` reason the other way. Neither is engineered around; both are stated in the SSoT.
#
# MONEY-ADJACENT, STATED. A member moved INTO an Accelerating/Mainstream theme becomes LISTED
# and carries the +10 EP theme bonus on its next alert (ep_theme_belonging THEME_BONUS_STAGES).
# The audit row and the message line say so in plain words the night it happens (U1).
#
# TOGGLE `theme_rehome_pass` (mi_safeguard_state / env THEME_REHOME_PASS_ENABLED), DEFAULT ON
# (operator standing rule: themes / detectors = no money -> ship full). OFF = the pass never
# runs: byte-identical engine. `comove_ctx=None` (tape toggle off / closes read failed) also
# skips it — the tape is the only trigger, so no tape means no move. Revert, no redeploy:
#     INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at)
#     VALUES ('theme_rehome_pass', 'global', 'off', NOW(), NOW())
#     ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW();
# ═══════════════════════════════════════════════════════════════════════════════════════════
REHOME_TOGGLE: tuple[str, str] = ("theme_rehome_pass", "THEME_REHOME_PASS_ENABLED")
REHOME_DEFAULT_ON: bool = True
# = theme_correctness.G2_MARGIN, the operator-signed "misfiled" margin (#655, 2026-09-27).
# theme_correctness never imports this module (it keeps G1_BAR a literal for that reason), so
# only the engine side could import the value; it stays a literal because
# tests/test_theme_rehome_pass.py pins the two equal.
REHOME_G2_MARGIN = 0.20
REHOME_PER_TARGET_CAP = 3        # admissions INTO one theme per night (moves + join carries)
REHOME_MAX_CANDIDATES = 18       # one assignment batch (_ASSIGN_LLM_BATCH_SIZE) a night; pre-cap count audited
REHOME_REJUDGE_DAYS = 14         # a judged name (moved OR stayed) is not re-offered inside this window
REHOME_COOLDOWN_DAYS = 14        # the (name, old home) cooldown a move writes — the bounce-back wall
REHOME_REASON_PREFIX = "rehome:"  # db.get_globally_banned_tickers excludes rows with this prefix
REHOME_MOVED_EVENT = "theme_member_rehomed"


@dataclass(frozen=True)
class RehomeCandidate:
    """One name the pass offers to the assignment judgement, with the tape evidence that
    nominated it. `homes` is () for a join-suppressed newborn's novel member (feeder iii)."""
    ticker: str
    homes: tuple[str, ...]
    own_corr: float | None            # best judgeable tie to a current home; None = none readable
    own_reason: str                   # comoves | below_bar | thin_basket | no_history | uncovered
    target: str                       # the best-tape non-Fading theme (feeder i) or the join target
    target_corr: float
    arm: str                          # g2_misfiled | own_unjudgeable:<reason> | join_carry
    shortlist: tuple[tuple[str, float], ...] = ()   # top non-Fading themes >= bar, best first


def _rehome_trigger(own_corr: float | None, own_reason: str | None,
                    best_other_corr: float | None) -> tuple[bool, str]:
    """The LEAVE trigger for a covered member — #655 G2's signed shape plus the D3 arm.
      judgeable:   own < ASSIGN_COMOVE_BAR AND other >= bar AND other >= own + REHOME_G2_MARGIN
      unjudgeable: no home the tape can read (thin basket / no history) AND other >= bar
    Pure. Returns (fires, arm)."""
    if best_other_corr is None or best_other_corr < ASSIGN_COMOVE_BAR:
        return False, "other_below_bar" if best_other_corr is not None else "other_unjudgeable"
    if own_corr is None:
        return True, f"own_unjudgeable:{own_reason or 'unknown'}"
    if own_corr < ASSIGN_COMOVE_BAR and best_other_corr >= own_corr + REHOME_G2_MARGIN:
        return True, "g2_misfiled"
    if own_corr >= ASSIGN_COMOVE_BAR:
        return False, "own_at_or_above_bar"
    return False, "margin_not_met"


def _rehome_pair_tie(ticker: str, basket: "mac.ThemeBasket | None",
                     ctx: ComoveContext) -> tuple[float | None, str, int]:
    """One (name, theme) tie through a PRE-BUILT basket — the same maths as `_comove_verdict`
    (leave-one-out happens in `mac.correlate`'s `exclude`; fewer than
    BELONGING_MIN_BASKET_MEMBERS others is its `thin_basket`), built once per theme so the pass
    can read every member against every theme without rebuilding ~100 baskets per name.
    Returns (corr | None, reason, basket members used)."""
    t = (ticker or "").upper()
    vec = ctx.excess.get(t)
    if vec is None:
        return None, "no_history", 0
    if basket is None:
        return None, "thin_basket", 0
    corr, _overlap, used = mac.correlate(vec, basket, exclude=t)
    return (None if corr is None else round(corr, 4)), _comove_reason(corr, used), used


def _rehome_baskets(themes: list[dict], ctx: ComoveContext) -> dict[str, "mac.ThemeBasket"]:
    """One basket per theme with >= BELONGING_MIN_BASKET_MEMBERS members that have history —
    every stage on the board (the pass reads Fading HOMES; it only offers non-Fading TARGETS)."""
    stages = tuple(sorted({(t.get("stage") or "").strip() for t in themes if t.get("stage")}))
    return {b.name: b for b in mac.build_baskets(themes, ctx.excess, stages=stages)}


def _rehome_candidates(
    themes: list[dict],
    ctx: ComoveContext,
    *,
    protected: "set[tuple[str, str]] | None" = None,
    skip_tickers: "frozenset[str] | set[str]" = frozenset(),
    max_candidates: int = REHOME_MAX_CANDIDATES,
) -> tuple[list[RehomeCandidate], int]:
    """Feeder (i), PURE: every covered member whose tape fires `_rehome_trigger` against the
    best non-Fading theme it is not already in. Skips operator-protected (name, home) pairs
    (a /bypass ruling is permanent) and `skip_tickers` (judged inside REHOME_REJUDGE_DAYS,
    globally banned). Returns (candidates ranked by target tape, best first, capped at
    `max_candidates`; the PRE-cap count) — the pre-cap count is the audited volume reading.
    Names in NO theme are never reached here: this is the LEAVE feeder, not an admission."""
    protected = protected or set()
    baskets = _rehome_baskets(themes, ctx)
    homes_of: dict[str, list[str]] = {}
    for t in themes:
        for tk in (t.get("tickers") or []):
            homes_of.setdefault((tk or "").upper(), []).append(t["name"])
    non_fading = [t for t in themes if (t.get("stage") or "") != "Fading"]
    out: list[RehomeCandidate] = []
    for tk, homes in homes_of.items():
        if tk in skip_tickers or tk not in ctx.excess:
            continue
        if any((tk, h) in protected for h in homes):
            continue
        own_reads = [_rehome_pair_tie(tk, baskets.get(h), ctx) for h in homes]
        judgeable = [c for c, _r, _n in own_reads if c is not None]
        own_corr = max(judgeable) if judgeable else None
        own_reason = ("comoves" if own_corr is not None and own_corr >= ASSIGN_COMOVE_BAR
                      else "below_bar" if own_corr is not None
                      else own_reads[0][1] if own_reads else "uncovered")
        others: list[tuple[str, float]] = []
        for t in non_fading:
            if t["name"] in homes:
                continue
            corr, _r, _n = _rehome_pair_tie(tk, baskets.get(t["name"]), ctx)
            if corr is not None and corr >= ASSIGN_COMOVE_BAR:
                others.append((t["name"], corr))
        others.sort(key=lambda x: -x[1])
        best = others[0] if others else None
        fires, arm = _rehome_trigger(own_corr, own_reason, best[1] if best else None)
        if not fires or best is None:
            continue
        out.append(RehomeCandidate(
            ticker=tk, homes=tuple(homes), own_corr=own_corr, own_reason=own_reason,
            target=best[0], target_corr=best[1], arm=arm,
            shortlist=tuple(others[:3])))
    out.sort(key=lambda c: (-c.target_corr, c.ticker))
    return out[:max_candidates], len(out)


def _rehome_stock_note(c: RehomeCandidate) -> str:
    """The plain-words evidence carried on the candidate's prompt line (the prompt BODY and the
    theme list are untouched — they are a scoring input on the EP money path)."""
    own = (f"with its current theme at {c.own_corr:.2f}" if c.own_corr is not None
           else "its current theme is too small for the tape to read")
    short = "; ".join(f"'{n}' at {corr:.2f}" for n, corr in c.shortlist[:3]) or f"'{c.target}' at {c.target_corr:.2f}"
    if c.homes:
        return (f"re-homing candidate: currently in {', '.join(repr(h) for h in c.homes)}; on the "
                f"market-adjusted tape it moves with {short}, {own} — assign it ONLY if its CURRENT "
                f"business clearly fits; otherwise leave it in no_fit (it stays where it is)")
    return (f"carried from a suppressed newborn that joined '{c.target}' — on the market-adjusted "
            f"tape it moves with {short}; assign it ONLY if its business clearly fits")


async def _read_rehome_toggle() -> bool:
    """The reversion toggle, DEFAULT ON (operator 2026-10-03, "Rec on all"). DB row > env >
    default; a DB error -> env/default (a grade-quality toggle, not capital). Literal strings
    on purpose: scripts/live_rules.py discovers runtime toggles by regex over
    `get_runtime_toggle("<name>", "<ENV>")`."""
    from agents.market_intelligence.db import get_runtime_toggle
    return bool(await get_runtime_toggle("theme_rehome_pass", "THEME_REHOME_PASS_ENABLED",
                                         default=True))


async def _rehome_through_funnel(
    cands: list[RehomeCandidate],
    offered: list[dict],
    all_themes: list[dict],
    stocks_by_ticker: dict[str, dict],
    *,
    theme_exclusions: dict[str, set[str]] | None,
    globally_banned: set[str] | None,
    cooldown_set: set[tuple[str, str]],
    protected: set[tuple[str, str]] | None,
    comove_ctx: ComoveContext,
    changelog: list[dict],
    rehome_state: dict,
) -> dict:
    """Offer `cands` to the assignment judgement against `offered` (non-Fading themes only),
    then apply the VERB for every candidate that landed in a theme it did not already hold:
    strip from every home (feeder i), write the rehome cooldown per (name, home), add the pairs
    to the run's in-memory cooldown_set, emit one audit row per (name, home) — or one join row
    when there is no home — and one `ticker_rehomed` changelog line. The funnel's own
    `ticker_assigned` entries for these names are replaced, never duplicated. Every judged
    candidate gets a `theme_rehome_judged` row (the REHOME_REJUDGE_DAYS memory). Returns counts."""
    counts = {"offered": len(cands), "moved": 0, "joined": 0, "stayed": 0}
    if not cands or not offered:
        return counts
    rehome_map = {c.ticker: c for c in cands}
    stocks: list[dict] = []
    for c in cands:
        base = stocks_by_ticker.get(c.ticker) or {"ticker": c.ticker, "rs_composite": None, "sector": "Unknown"}
        stocks.append({**base, "ticker": c.ticker, "_rehome_note": _rehome_stock_note(c)})
    _remaining, funnel_log = await _assign_uncovered_to_themes(
        stocks, offered, stocks_by_ticker,
        theme_exclusions=theme_exclusions, globally_banned=globally_banned,
        cooldown_set=cooldown_set, protected=protected, comove_ctx=comove_ctx,
        rehome=rehome_map, per_theme_cap=REHOME_PER_TARGET_CAP, rehome_state=rehome_state,
    )
    rationale_by_tk = {e["ticker"]: e.get("rationale", "") for e in funnel_log
                       if e.get("type") == "ticker_assigned"}
    # the funnel's assignment lines for these names are superseded by the move/join line below
    changelog.extend(e for e in funnel_log
                     if not (e.get("type") == "ticker_assigned" and e.get("ticker") in rehome_map))
    by_name = {t["name"]: t for t in all_themes}
    # The re-judge memory covers only names the model actually saw AND no wall refused: a cap-deferred,
    # Fading-refused, unreadable, cooled-down or excluded name — and every name on a night the model
    # call failed or that was dropped before the call — is NOT frozen for 14 days.
    judged_ok = set(rehome_state.get("judged") or ()) - set(rehome_state.get("blocked") or ())
    f4_removed = {e.get("ticker") for e in funnel_log if e.get("type") == "ticker_revalidated_out"}
    counts["unjudged"] = 0
    for c in cands:
        landed = [t for t in offered if c.ticker in (t.get("tickers") or []) and t["name"] not in c.homes]
        if not landed:
            if c.ticker not in judged_ok:
                counts["unjudged"] += 1
                logger.info(f"Re-homing: {c.ticker} not judged tonight (model call failed, dropped before "
                            f"the call, or a wall refused the pair) — re-offerable, no memory row")
                continue
            counts["stayed"] += 1
            why = (f"landed in a theme and was removed by post-assignment validation"
                   if c.ticker in f4_removed else "the judgement did not place it")
            await log_audit_event(
                REHOME_JUDGED_EVENT,
                summary=f"{c.ticker} stays — {why} (offered on tape "
                        f"{c.target_corr:.2f} to '{c.target}', {c.arm})",
                detail=json.dumps({"ticker": c.ticker, "homes": list(c.homes), "target": c.target,
                                   "target_corr": c.target_corr, "own_corr": c.own_corr, "arm": c.arm,
                                   "verdict": "stay", "removed_by_validation": c.ticker in f4_removed}),
            )
            continue
        target = landed[0]
        paying = (target.get("stage") or "") in etb.THEME_BONUS_STAGES
        pay_note = " — a paying theme: +10 on its next EP" if paying else ""
        own_txt = f"{c.own_corr:.2f}" if c.own_corr is not None else "unreadable"
        for home_name in c.homes:
            home = by_name.get(home_name)
            if (c.ticker, home_name) in (protected or set()):
                # excluded at selection; re-checked here because add_validation_cooldown resets `bypassed`
                logger.warning(f"Re-homing: {c.ticker} is operator-protected in '{home_name}' — not stripped")
                continue
            if home is not None:
                home["tickers"] = [t for t in (home.get("tickers") or []) if t != c.ticker]
            try:
                await add_validation_cooldown(
                    c.ticker, home_name,
                    reason=f"{REHOME_REASON_PREFIX} moved to '{target['name']}' on the tape "
                           f"({c.target_corr:.2f} vs own {own_txt})",
                    days=REHOME_COOLDOWN_DAYS)
            except Exception as e:  # loud-ok: the move already happened in memory; a missing cooldown is a MISSED wall, logged
                logger.error(f"Re-homing: cooldown write failed for ({c.ticker}, '{home_name}') — "
                             f"bounce-back wall missing for 14d: {type(e).__name__}: {e}", exc_info=True)
            cooldown_set.add((c.ticker, home_name))
            await log_audit_event(
                REHOME_MOVED_EVENT,
                summary=f"Rehome: '{home_name}' -> '{target['name']}' {c.ticker} moved on the tape "
                        f"({c.target_corr:.2f} vs own {own_txt}; {c.arm}){pay_note}",
                detail=json.dumps({"ticker": c.ticker, "from": home_name, "to": target["name"],
                                   "target_stage": target.get("stage"), "paying": paying,
                                   "target_corr": c.target_corr, "own_corr": c.own_corr, "arm": c.arm,
                                   "rationale": rationale_by_tk.get(c.ticker, "")[:300]}),
            )
        if not c.homes:
            await log_audit_event(
                REHOME_MOVED_EVENT,
                summary=f"Rehome: {c.ticker} joined '{target['name']}' from a suppressed newborn "
                        f"(tape {c.target_corr:.2f}){pay_note}",
                detail=json.dumps({"ticker": c.ticker, "from": None, "to": target["name"],
                                   "target_stage": target.get("stage"), "paying": paying,
                                   "target_corr": c.target_corr, "arm": c.arm,
                                   "rationale": rationale_by_tk.get(c.ticker, "")[:300]}),
            )
        counts["moved" if c.homes else "joined"] += 1
        changelog.append({
            "type": "ticker_rehomed", "ticker": c.ticker, "from": list(c.homes),
            "theme": target["name"], "stage": target.get("stage"), "paying": paying,
            "corr": c.target_corr, "own_corr": c.own_corr, "arm": c.arm,
            "rationale": rationale_by_tk.get(c.ticker, ""),
        })
        logger.info(f"Re-homing: {c.ticker} {', '.join(c.homes) or '(newborn)'} -> '{target['name']}' "
                    f"(tape {c.target_corr:.2f}, own {own_txt}; {c.arm}){pay_note}")
        await log_audit_event(
            REHOME_JUDGED_EVENT,
            summary=f"{c.ticker} moved -> '{target['name']}' (tape {c.target_corr:.2f}, {c.arm})",
            detail=json.dumps({"ticker": c.ticker, "homes": list(c.homes), "target": target["name"],
                               "target_corr": c.target_corr, "own_corr": c.own_corr, "arm": c.arm,
                               "verdict": "move"}),
        )
    return counts


async def _run_rehome_pass(
    updated_themes: list[dict],
    stocks_by_ticker: dict[str, dict],
    comove_ctx: ComoveContext,
    *,
    theme_exclusions: dict[str, set[str]] | None,
    globally_banned: set[str] | None,
    cooldown_set: set[tuple[str, str]],
    protected: set[tuple[str, str]] | None,
    changelog: list[dict],
    rehome_state: dict,
) -> dict:
    """Feeder (i) end to end: select on the tape, offer to the judgement, apply the verb, write
    the `theme_rehome_pass_ran` heartbeat (the positive observable the verify reads, with the
    PRE-cap candidate count so the volume tripwire can fail)."""
    try:
        judged_recent = await get_recent_rehome_judged_tickers(REHOME_REJUDGE_DAYS)
    except Exception as e:  # loud-ok: fail OPEN to re-offering (a re-ask costs a prompt line, a skipped run costs the night)
        logger.warning(f"Re-homing: judged-memory read failed — names may be re-offered tonight: {e}")
        judged_recent = set()
    skip = set(judged_recent) | set(globally_banned or ())
    cands, pre_cap = _rehome_candidates(updated_themes, comove_ctx, protected=protected, skip_tickers=skip)
    offered = [t for t in updated_themes if (t.get("stage") or "") != "Fading"]
    counts = {"candidates_pre_cap": pre_cap, "offered": 0, "moved": 0, "joined": 0, "stayed": 0}
    if cands:
        logger.info(f"Re-homing pass: {pre_cap} candidate(s) on the tape, offering {len(cands)} "
                    f"(cap {REHOME_MAX_CANDIDATES}): "
                    + ", ".join(f"{c.ticker} {'/'.join(c.homes)}->{c.target} {c.target_corr:.2f} [{c.arm}]"
                                for c in cands))
        counts.update(await _rehome_through_funnel(
            cands, offered, updated_themes, stocks_by_ticker,
            theme_exclusions=theme_exclusions, globally_banned=globally_banned,
            cooldown_set=cooldown_set, protected=protected, comove_ctx=comove_ctx,
            changelog=changelog, rehome_state=rehome_state))
    skipped = dict(rehome_state.get("skipped") or {})
    await log_audit_event(
        "theme_rehome_pass_ran",
        summary=(f"Re-homing pass: {pre_cap} candidate(s) on the tape, {counts['offered']} offered, "
                 f"{counts['moved']} moved, {counts['stayed']} stayed"
                 + (f", skipped {skipped}" if skipped else "")
                 + (f" ⚠ {pre_cap} candidates exceeds the {REHOME_MAX_CANDIDATES}-per-night offer cap"
                    if pre_cap > REHOME_MAX_CANDIDATES else "")),
        detail=json.dumps({**counts, "skipped": skipped, "judged_recent": len(judged_recent),
                           "offer_cap": REHOME_MAX_CANDIDATES, "per_target_cap": REHOME_PER_TARGET_CAP,
                           "candidates": [c.ticker for c in cands]}),
    )
    return counts


def _join_carry_candidates(
    join_carry: dict[str, list[str]],
    themes: list[dict],
    ctx: ComoveContext,
    *,
    skip_tickers: "frozenset[str] | set[str]" = frozenset(),
) -> list[RehomeCandidate]:
    """Feeder (iii), PURE: the novel members of a join-suppressed newborn, as candidates for the
    join target — only where the tape reads them >= the bar against the target's members (the
    filter), and only for a non-Fading target. A 2-member target is unreadable (leave-one-out
    basket of 1 is not the issue here — the candidate is not a member — but a basket under
    BELONGING_MIN_BASKET_MEMBERS is), so nothing is carried into it; stated, not hidden."""
    by_name = {t["name"]: t for t in themes}
    out: list[RehomeCandidate] = []
    for target_name, members in join_carry.items():
        target = by_name.get(target_name)
        if target is None or (target.get("stage") or "") == "Fading":
            continue
        for tk in members:
            tk = (tk or "").upper()
            if tk in skip_tickers:
                continue
            cv = _comove_verdict(tk, list(target.get("tickers") or []), ctx)
            if cv is None or cv.admit is not True or cv.corr is None:
                continue
            out.append(RehomeCandidate(
                ticker=tk, homes=(), own_corr=None, own_reason="uncovered",
                target=target_name, target_corr=cv.corr, arm="join_carry",
                shortlist=((target_name, cv.corr),)))
    out.sort(key=lambda c: (-c.target_corr, c.ticker))
    return out


async def _run_join_carry(
    join_carry: dict[str, list[str]],
    updated_themes: list[dict],
    stocks_by_ticker: dict[str, dict],
    comove_ctx: ComoveContext,
    *,
    theme_exclusions: dict[str, set[str]] | None,
    globally_banned: set[str] | None,
    cooldown_set: set[tuple[str, str]],
    protected: set[tuple[str, str]] | None,
    changelog: list[dict],
    rehome_state: dict,
) -> dict:
    """Feeder (iii) end to end — one funnel call per join target, offering ONLY that target (the
    birth gate already said the cohort IS that theme; the judgement decides each member). Shares
    the per-theme cap counter with feeder (i) through `rehome_state`."""
    try:
        judged_recent = await get_recent_rehome_judged_tickers(REHOME_REJUDGE_DAYS)
    except Exception as e:  # loud-ok: fail OPEN to re-offering, never to skipping the carry
        logger.warning(f"Re-homing join-carry: judged-memory read failed — names may be re-offered: {e}")
        judged_recent = set()
    skip = set(judged_recent) | set(globally_banned or ())
    cands = _join_carry_candidates(join_carry, updated_themes, comove_ctx, skip_tickers=skip)
    totals = {"candidates": len(cands), "offered": 0, "joined": 0, "stayed": 0}
    by_name = {t["name"]: t for t in updated_themes}
    for target_name in sorted({c.target for c in cands}):
        group = [c for c in cands if c.target == target_name]
        counts = await _rehome_through_funnel(
            group, [by_name[target_name]], updated_themes, stocks_by_ticker,
            theme_exclusions=theme_exclusions, globally_banned=globally_banned,
            cooldown_set=cooldown_set, protected=protected, comove_ctx=comove_ctx,
            changelog=changelog, rehome_state=rehome_state)
        for k in ("offered", "joined", "stayed"):
            totals[k] += counts.get(k, 0)
    await log_audit_event(
        "theme_rehome_join_carry_ran",
        summary=(f"Re-homing join-carry: {sum(len(v) for v in join_carry.values())} novel member(s) from "
                 f"{len(join_carry)} suppressed newborn(s); {totals['candidates']} on the tape, "
                 f"{totals['joined']} joined, {totals['stayed']} stayed"),
        detail=json.dumps({"join_carry": join_carry, **totals}),
    )
    return totals


def _seed_together_batches(batches: list[dict], seeds: list[dict], cap: int) -> list[dict]:
    """#793 F3 (2026-12-04): EXTRA discovery call(s) holding all of tonight's weekly seeds together,
    when the sector-sorted partition spread them across calls. Pure.

    Why an extra call and not one seed atom: the 12-04 dry run (10 nights, 10 seed themes) found
    two shapes. All-seed groups across sector labels (PQC quantum LAES/QNT/XNDU; AI power; battery
    storage x2) were split by the sector sort — 4 of 10. Seed + same-sector candidate groups
    (KYMR+LYCA+KRSA biotech; AVEX+RCAT+AADX drones) were kept whole BY the sector sort; forcing
    every seed into one atom pulls them off their peers and split 6 of 10. Seeds therefore keep
    their sector place AND meet each other here: 0 of 10 split. A group proposed in both calls is
    folded by the member-overlap merge downstream. Seeds render twice (output-bound: each extra
    call holds <= cap names)."""
    if not seeds:
        return []
    if sum(1 for b in batches if b.get("weekly_seeds")) <= 1:
        return []
    keys = [k for k in batches[0] if k != "clusters"]   # >= 2 seeded batches, so batches[0] exists
    n_calls = -(-len(seeds) // cap)
    size = -(-len(seeds) // n_calls)          # even halves, never a 22 + 1 split
    out = []
    for chunk in _chunk_list(seeds, size):
        b = {k: [] for k in keys}
        b["weekly_seeds"] = list(chunk)
        b["clusters"] = []
        out.append(b)
    return out


def _drop_redundant_seed_call_themes(themes: list[dict], already_proposed: list[dict]) -> tuple[list[dict], list[dict]]:
    """An extra seeds-together call exists for groups the regular calls could NOT form, so a theme
    from it that repeats an already-proposed group is dropped; that version, with its sector peers,
    stands. Pure. Returns (kept, dropped).

    Repeat = a DIFFERENT-named theme in `already_proposed` sharing >= 2 members AND more than half of
    this theme's own members. A larger group a regular call only fragmented is kept. Needed because
    the overlap merge wants 3 shared names, so a 3-name pair sharing 2 would survive as a
    near-duplicate newborn. A same-NAME theme is left to the driver's union. The driver passes the
    themes merged so far: the regular calls' and, from a second extra call on, the earlier extra
    calls' too."""
    prior = [(str(t.get("name") or "").strip().lower(), set(t.get("tickers") or [])) for t in already_proposed]
    kept: list[dict] = []
    dropped: list[dict] = []
    for t in themes:
        name = str(t.get("name") or "").strip().lower()
        mem = set(t.get("tickers") or [])
        if any(n != name and (s := len(mem & m)) >= 2 and s * 2 > len(mem) for n, m in prior):
            dropped.append(t)
        else:
            kept.append(t)
    return kept, dropped


def _partition_discovery_pools(
    pools: dict[str, list[dict]],
    correlation_clusters: list[dict],
    batch_cap: int,
) -> list[dict]:
    """Partition the discovery candidate pools into batches of ≤ `batch_cap`
    rendered stocks (pure — unit-tested directly in tests/test_theme_batching.py).

    Guarantees:
      * every pool entry lands in exactly ONE batch — nothing lost, nothing
        duplicated (the aggregation invariant);
      * a ticker appearing in several pools keeps ALL its pool renderings in
        the same batch (the single-call prompt showed them together);
      * a correlation cluster's pool members stay in ONE batch and the cluster
        block is passed to that batch only — a statistical cluster split
        across calls could never be proposed by either half;
      * atoms are sector-sorted before slicing so batch boundaries fall
        between sectors wherever possible — thematic cohorts overwhelmingly
        share a sector. Cross-sector catalyst cohorts (the HBM maker +
        equipment-co case) can still straddle a boundary; that residual risk
        is documented in docs/architecture/theme_engine.md, not silently
        accepted.

    Returns [{"uncovered": [...], "velocity": [...], "turner": [...],
    "elite": [...], "clusters": [...]}, ...].
    """
    pool_keys = ("uncovered", "velocity", "turner", "elite")
    if "weekly_seeds" in pools:
        # Weekly-leader seeds (2026-12-03): a fifth pool, present ONLY when the seed toggle is ON,
        # so every batch dict is byte-identical to the pre-seed shape when it is OFF.
        pool_keys = pool_keys + ("weekly_seeds",)

    # ticker → its pool renderings (a ticker can legitimately sit in 2 pools).
    by_ticker: dict[str, list[tuple[str, dict]]] = {}
    first_seen: list[str] = []
    for key in pool_keys:
        for s in pools.get(key) or []:
            tk = s["ticker"]
            if tk not in by_ticker:
                by_ticker[tk] = []
                first_seen.append(tk)
            by_ticker[tk].append((key, s))

    # Atoms: correlation-cluster members merge into one indivisible unit
    # (union-find-lite — a ticker bridging two clusters merges them); every
    # other ticker is a singleton atom.
    atoms: list[dict] = []
    atom_of: dict[str, int] = {}

    def _new_atom() -> int:
        atoms.append({"tickers": [], "clusters": []})
        return len(atoms) - 1

    for c in correlation_clusters or []:
        members = [tk for tk in (c.get("tickers") or []) if tk in by_ticker]
        hit = sorted({atom_of[tk] for tk in members if tk in atom_of})
        if hit:
            ai = hit[0]
            for other in hit[1:]:
                for tk in atoms[other]["tickers"]:
                    atom_of[tk] = ai
                atoms[ai]["tickers"].extend(atoms[other]["tickers"])
                atoms[ai]["clusters"].extend(atoms[other]["clusters"])
                atoms[other] = {"tickers": [], "clusters": []}
        else:
            ai = _new_atom()
        atoms[ai]["clusters"].append(c)
        for tk in members:
            if tk not in atom_of:
                atom_of[tk] = ai
                atoms[ai]["tickers"].append(tk)

    for tk in first_seen:
        if tk not in atom_of:
            ai = _new_atom()
            atom_of[tk] = ai
            atoms[ai]["tickers"].append(tk)

    def _weight(a: dict) -> int:
        n = sum(len(by_ticker[tk]) for tk in a["tickers"])
        # #486: cluster members outside every pool are rendered with a full
        # description line too (up to _CLUSTER_DESCRIBED_CAP per cluster), so
        # they count as rendered stocks. Members that ARE in a pool were
        # already counted above (their cluster line reuses the pool's data).
        for c in a["clusters"]:
            outside = [tk for tk in (c.get("tickers") or []) if tk not in by_ticker]
            n += min(len(outside), _CLUSTER_DESCRIBED_CAP)
        return n

    def _sector(a: dict) -> str:
        for tk in a["tickers"]:
            for _key, s in by_ticker[tk]:
                sec = s.get("sector")
                if sec and sec != "Unknown":
                    return sec
        return "~cluster-only" if a["clusters"] else "~unknown"

    live = [a for a in atoms if a["tickers"] or a["clusters"]]
    live.sort(key=lambda a: (_sector(a), a["tickers"][0] if a["tickers"] else ""))

    def _empty_batch() -> dict:
        # ONE definition of a batch's shape. It was written out twice (init + _flush),
        # so adding a pool key meant remembering to edit both.
        return {**{k: [] for k in pool_keys}, "clusters": [], "_w": 0}

    batches: list[dict] = []
    cur: dict = _empty_batch()

    def _flush() -> None:
        nonlocal cur
        if cur["_w"] or cur["clusters"]:
            del cur["_w"]
            batches.append(cur)
        cur = _empty_batch()

    for a in live:
        w = _weight(a)
        if cur["_w"] and cur["_w"] + w > batch_cap:
            _flush()
        for tk in a["tickers"]:
            for key, s in by_ticker[tk]:
                cur[key].append(s)
        cur["clusters"].extend(a["clusters"])
        cur["_w"] += w
    _flush()

    # Restore each batch's pool lists to original pool order (RS-ranked
    # display order — the sector sort was for boundary placement only).
    # The indexes describe `pools`, which does not change across batches, so they
    # are built ONCE rather than rebuilt per batch per key (was B x len(pool_keys)
    # full rebuilds of the same dicts).
    pool_index = {
        key: {id(s): i for i, s in enumerate(pools.get(key) or [])}
        for key in pool_keys
    }
    for b in batches:
        for key in pool_keys:
            index = pool_index[key]
            b[key].sort(key=lambda s: index.get(id(s), 0))
    return batches


def _render_cluster_block(
    relevant: "list[dict]",
    existing_themes: "list[dict]",
    stocks_by_ticker: "dict[str, dict]",
) -> str:
    """The CORRELATION CLUSTERS block of the discovery prompt (pure; #486, 2026-09-09).

    PARITY, not a new rule. Every other pool renders a stock as
    `TICKER (RS, sector — description)`; the cluster block rendered bare tickers,
    so a cluster whose members sit outside the top-40 leaders (RS 90 = rank ~240
    of ~2,400 — hotel REITs at RS 94, truckers at RS 92) reached the model as
    five symbols and nothing else. Now:
      * clusters are ordered strongest-first by avg RS (the BFS order was
        arbitrary, so 'Cluster A' meant nothing);
      * each member carries its RS (cluster `member_rs` from the engine, else
        the pool lookup), sector when known, and description when known;
      * a member already in an active theme is tagged `[in: <theme>]`, so a
        cluster that is already named several times over (the 33-name
        precious-metals block, held by five themes on 09-08) is self-evident;
      * at most _CLUSTER_DESCRIBED_CAP members (top by RS) get the full line;
        the rest are listed bare on a '+K more' tail — bounded rendering.
    The three rule sentences at the end are VERBATIM from before this change
    (the disposition is the criterion; the rendering is context).
    """
    from agents.market_intelligence.universe import TICKER_DESC

    # ticker → (theme name, stage). The stage matters: the one split that DID
    # work in the history (tankers, cluster 09-01 → named 09-02) came out of a
    # FADING 41-name energy blob, and a bare `[in: X]` on a dying parent would be
    # a stronger "skip" signal than the bare ticker the model used to see. So a
    # Fading parent is named as such in the tag and split out in the header.
    ticker_theme: dict[str, tuple[str, str]] = {}
    for t in existing_themes or []:
        for tk in (t.get("tickers") or []):
            ticker_theme.setdefault(tk, (t.get("name") or "", str(t.get("stage") or "")))

    def _tag(tk: str) -> str:
        if tk not in ticker_theme:
            return ""
        name, stage = ticker_theme[tk]
        return f" [in: {name} (Fading)]" if stage == "Fading" else f" [in: {name}]"

    def _rs_of(c: dict, tk: str) -> "float | None":
        mrs = c.get("member_rs") or {}
        if tk in mrs and mrs[tk] is not None:
            return float(mrs[tk])
        s = stocks_by_ticker.get(tk) or {}
        v = s.get("rs_composite", s.get("rs_now"))
        return float(v) if v is not None else None

    ordered = sorted(relevant, key=lambda c: -float(c.get("avg_rs") or 0.0))
    lines: list[str] = []
    for i, c in enumerate(ordered):
        members = list(c.get("tickers") or [])
        n_in = sum(1 for tk in members if tk in ticker_theme)
        n_fading = sum(1 for tk in members if tk in ticker_theme and ticker_theme[tk][1] == "Fading")
        by_rs = sorted(members, key=lambda tk: -(_rs_of(c, tk) if _rs_of(c, tk) is not None else -1.0))
        described, tail = by_rs[:_CLUSTER_DESCRIBED_CAP], by_rs[_CLUSTER_DESCRIBED_CAP:]
        covered_note = ""
        if n_in:
            covered_note = f", {n_in} of {len(members)} already in a theme"
            if n_fading:
                covered_note += f" ({n_fading} of those in a Fading one)"
        head = (f"- Cluster {chr(65 + i)} ({c.get('member_count', len(members))} stocks, "
                f"corr {float(c.get('mean_corr') or 0):.2f}, avg RS {float(c.get('avg_rs') or 0):.0f}"
                f"{covered_note}):")
        lines.append(head)
        for tk in described:
            rs = _rs_of(c, tk)
            parts = [f"RS {rs:.0f}" if rs is not None else "RS ?"]
            sec = (stocks_by_ticker.get(tk) or {}).get("sector")
            if sec and sec != "Unknown":
                parts.append(f"sector: {sec}")
            desc = TICKER_DESC.get(tk, "")
            meta = ", ".join(parts) + (f" — {desc}" if desc else "")
            lines.append(f"    · {tk} ({meta}){_tag(tk)}")
        if tail:
            tail_txt = ", ".join(f"{tk}{_tag(tk)}" for tk in tail)
            lines.append(f"    · +{len(tail)} more: {tail_txt}")
    cluster_lines = "\n".join(lines)
    return f"""
CORRELATION CLUSTERS (beta-adjusted residual correlation ≥ 0.85, 20-day window; strongest avg RS first):
These stocks have been moving together statistically before any narrative crystallized — potential emerging themes.
Each member shows its own RS and description; [in: X] marks a member already in the active theme X (listed above); "(Fading)" means that theme is fading.
{cluster_lines}

If a cluster maps to a clear business thesis, propose it as a Nascent theme.
If the correlation reason is unclear, do NOT force a theme — leave the stocks uncovered.
IMPORTANT: If a cluster forms a valid theme, invent a specific descriptive business name (e.g., 'Optical Networking', 'Uranium Miners'). Do NOT name it 'Cluster A', 'Cluster B', or any placeholder — those labels are internal identifiers only.
"""


async def _log_discovery_shown_and_declined(
    pools: "dict[str, list[dict]]",
    correlation_clusters: "list[dict] | None",
    proposed: "list[dict]",
    *,
    recall_mode: bool,
    existing_themes: "list[dict] | None" = None,
    scratchpads: "list[str] | None" = None,
) -> None:
    """SHADOW recorder (#486, 2026-09-07) — record what discovery was SHOWN and what it DECLINED.

    WHY THIS EXISTS. Step 3 measured that **140 of 398 themes had at least half their founders
    sitting in a stored correlation cluster a median 26 sessions before the theme was born**
    (`docs/analysis/step3_theme_runway_2026-09-07.md`). `_discover_new_themes` is already handed
    `correlation_clusters`, so those groups were in front of the model and it passed on them —
    naming is the lag, not detection. Nothing recorded that: `theme_discovery_llm_call` carries
    only token counts (`stop=... out_tok=...`) and `mi_theme_candidates_shadow` records what WAS
    proposed, never what was shown or skipped. So "why did it decline?" cannot be asked of history
    at all. This row makes it askable going forward.

    ⚖ THE LINE: writes ONE `mi_audit_log` row and nothing else. It cannot change what discovery
    returns — the caller has already computed `proposed` — is never read by a live path, and never
    raises (`log_audit_event` swallows, and the body is wrapped besides).
    """
    try:
        claimed = {
            str(tk).upper()
            for th in (proposed or [])
            for tk in (th.get("tickers") or [])
        }
        shown: "dict[str, list[str]]" = {}
        for pool_name, rows in (pools or {}).items():
            shown[pool_name] = sorted({
                str(s.get("ticker", "")).upper()
                for s in (rows or []) if s.get("ticker")
            })
        declined = {
            pool_name: [tk for tk in tks if tk not in claimed]
            for pool_name, tks in shown.items()
        }

        # What the PROMPT counted as covered — the same set the model saw (all
        # active themes, Fading included), so the row reads what it read.
        ticker_theme: "dict[str, str]" = {}
        for th in (existing_themes or []):
            for tk in (th.get("tickers") or []):
                ticker_theme.setdefault(str(tk).upper(), str(th.get("name") or ""))

        # A cluster is DECLINED when not one of its members reached a proposed theme.
        # Partly-claimed clusters are the interesting middle and are counted apart.
        # ALREADY_NAMED (2026-09-09): a cluster with no member claimed AND at least
        # half its members already inside an active theme was not declined — the
        # model was told not to re-create those. On 09-08 this class held the
        # three clusters the 17:07 nightly had just named (the 17:15 shadow read
        # them back as existing) and the 33-name precious-metals block held by
        # five themes; all four read as "declined". Kept apart so the declined
        # list is the class the naming lag is actually about.
        cl_declined, cl_already, cl_partial, cl_taken = [], [], 0, 0
        for c in (correlation_clusters or []):
            members = {str(tk).upper() for tk in (c.get("tickers") or [])}
            if not members:
                continue
            hit = len(members & claimed)
            if hit == 0:
                in_theme = [tk for tk in sorted(members) if tk in ticker_theme]
                by_theme: "dict[str, int]" = {}
                for tk in in_theme:
                    by_theme[ticker_theme[tk]] = by_theme.get(ticker_theme[tk], 0) + 1
                row = {
                    "cluster_hash": c.get("cluster_hash"),
                    "tickers": sorted(members),
                    "mean_corr": round(float(c.get("mean_corr") or 0.0), 3),
                    "avg_rs": round(float(c.get("avg_rs") or 0.0), 1),
                    "covered_share": round(len(in_theme) / len(members), 2),
                    "covered_by": sorted(by_theme, key=lambda k: -by_theme[k])[:3],
                }
                (cl_already if len(in_theme) * 2 >= len(members) else cl_declined).append(row)
            elif hit < len(members):
                cl_partial += 1
            else:
                cl_taken += 1

        n_shown = sum(len(v) for v in shown.values())
        n_declined = sum(len(v) for v in declined.values())
        summary = (
            f"shown={n_shown} declined={n_declined} proposed={len(proposed or [])} "
            f"clusters shown={len(correlation_clusters or [])} "
            f"declined={len(cl_declined)} already_named={len(cl_already)} "
            f"partial={cl_partial} taken={cl_taken} "
            f"recall_mode={recall_mode}"
        )
        detail = json.dumps({
            "shown": shown,
            "declined": declined,
            "proposed": [
                {"name": th.get("name"),
                 "tickers": sorted({str(tk).upper() for tk in (th.get("tickers") or [])})}
                for th in (proposed or [])
            ],
            "clusters_declined": cl_declined,
            "clusters_already_named": cl_already,
            "clusters_partial": cl_partial,
            "clusters_taken": cl_taken,
            "recall_mode": recall_mode,
            # The model's own one-line-per-cluster reasoning, per batch — the
            # instrument the 09-07 entry said was still missing ("why did it
            # decline?"). Bounded per batch so the row stays under the cap.
            "scratchpads": [str(s)[:2000] for s in (scratchpads or [])][:12],
        }, default=str)[:60000]
        await log_audit_event("theme_discovery_shown_declined", summary, detail)
    except Exception as e:  # loud-ok: a recorder must never break discovery
        logger.warning(f"[theme discovery recorder] skipped: {e}")


async def _discover_new_themes(
    uncovered_stocks: list[dict],
    existing_themes: list[dict],
    stocks_by_ticker: dict[str, dict],
    velocity_leaders: list[dict] | None = None,
    turners: list[dict] | None = None,
    elite_covered: list[dict] | None = None,
    theme_exclusions: dict[str, set[str]] | None = None,
    correlation_clusters: list[dict] | None = None,
    globally_banned: set[str] | None = None,
    recall_mode: bool = False,
    comove_ctx: ComoveContext | None = None,
    weekly_seeds: list[dict] | None = None,
) -> list[dict]:
    """Batching driver (2026-08-10) — bounds each discovery call's OUTPUT by
    construction. The response narrates every rendered stock (scratchpad) plus
    a thesis per proposed theme, so output scales with the candidate
    population; on 2026-08-10 sonnet-5 truncated 5 of 6 calls at the 8000
    ceiling over a 63-stock pool. Chunking the STOCKS (full existing-themes
    list in every call) caps a single call's demand below the ceiling —
    derivation at _DISCOVERY_LLM_BATCH_STOCKS.

    Fast path: ≤ _DISCOVERY_LLM_BATCH_STOCKS rendered stocks ⇒ ONE call with
    behaviour identical to the pre-batching engine. Both callers (the live
    engine and run_theme_discovery_shadow) route through here unchanged.
    """
    # Mirror the single-call renderer's hard caps BEFORE partitioning — the
    # prompt only ever showed the first 20 velocity/turner names, and batching
    # must not quietly widen coverage.
    uncovered_stocks = list(uncovered_stocks or [])
    velocity_leaders = list(velocity_leaders or [])[:20]
    turners = list(turners or [])[:20]
    elite_covered = list(elite_covered or [])
    # Weekly seeds (2026-12-03): None = toggle OFF = every line below this one is the pre-seed
    # engine. A list (even empty) = toggle ON: the pool is shown, counted and recorded.
    _seeds_on = weekly_seeds is not None
    weekly_seeds = list(weekly_seeds or [])

    total = (len(uncovered_stocks) + len(velocity_leaders)
             + len(turners) + len(elite_covered) + len(weekly_seeds))
    # RUN-level advisor budget shared across batches — _MAX_ADVISOR_CALLS was
    # always a per-run cost bound and batching must not multiply it.
    advisor_state = {"calls": 0}
    _pools_shown = {"uncovered": uncovered_stocks, "velocity": velocity_leaders,
                    "turner": turners, "elite": elite_covered}
    if _seeds_on:
        _pools_shown["weekly_seeds"] = weekly_seeds
    if total <= _DISCOVERY_LLM_BATCH_STOCKS:
        _out = await _discover_new_themes_single(
            uncovered_stocks, existing_themes, stocks_by_ticker,
            velocity_leaders, turners, elite_covered,
            theme_exclusions=theme_exclusions,
            correlation_clusters=correlation_clusters,
            globally_banned=globally_banned, recall_mode=recall_mode,
            advisor_state=advisor_state, comove_ctx=comove_ctx,
            weekly_seeds=weekly_seeds if _seeds_on else None)
        await _log_discovery_shown_and_declined(
            _pools_shown, correlation_clusters, _out, recall_mode=recall_mode,
            existing_themes=existing_themes,
            scratchpads=advisor_state.get("scratchpads") or [])
        return _out

    _pools_in = {"uncovered": uncovered_stocks, "velocity": velocity_leaders,
                 "turner": turners, "elite": elite_covered}
    if _seeds_on:
        _pools_in["weekly_seeds"] = weekly_seeds
    batches = _partition_discovery_pools(
        _pools_in, correlation_clusters or [], _DISCOVERY_LLM_BATCH_STOCKS)
    n_regular = len(batches)
    extra = (_seed_together_batches(batches, weekly_seeds, _DISCOVERY_LLM_BATCH_STOCKS)
             if _seeds_on else [])
    batches = batches + extra
    logger.info(
        f"Theme discovery: {total} candidates → {len(batches)} batches of "
        f"≤{_DISCOVERY_LLM_BATCH_STOCKS} rendered stocks (output-bounding batching)")

    merged: dict[str, dict] = {}
    extra_redundant: list[dict] = []
    for bi, b in enumerate(batches):
        themes = await _discover_new_themes_single(
            b["uncovered"], existing_themes, stocks_by_ticker,
            b["velocity"], b["turner"], b["elite"],
            theme_exclusions=theme_exclusions,
            correlation_clusters=b["clusters"],
            globally_banned=globally_banned, recall_mode=recall_mode,
            advisor_state=advisor_state, comove_ctx=comove_ctx,
            weekly_seeds=b.get("weekly_seeds", []) if _seeds_on else None)
        if bi >= n_regular:
            themes, redundant = _drop_redundant_seed_call_themes(themes, list(merged.values()))
            extra_redundant.extend(redundant)
        for t in themes:
            key = (t.get("name") or "").strip().lower()
            if key in merged:
                # Same theme surfaced from two batches — union the members and
                # keep the first thesis (dropping either half would lose
                # stocks; downstream validation still gates every member).
                seen = set(merged[key].get("tickers") or [])
                merged[key]["tickers"] = list(merged[key].get("tickers") or []) + [
                    tk for tk in (t.get("tickers") or []) if tk not in seen]
            else:
                merged[key] = dict(t)
    _out = list(merged.values())
    if extra:
        await log_audit_event(
            THEME_WEEKLY_SEEDS_EXTRA_CALL,
            summary=(f"weekly seeds: spread over {sum(1 for b in batches[:n_regular] if b.get('weekly_seeds'))} "
                     f"of {n_regular} discovery calls -> {len(extra)} extra call(s) with all "
                     f"{sum(len(b['weekly_seeds']) for b in extra)} seeds together; "
                     f"{len(extra_redundant)} redundant theme(s) dropped"),
            detail=json.dumps({"n_regular": n_regular,
                               "extra_seeds": [[s["ticker"] for s in b["weekly_seeds"]] for b in extra],
                               "redundant": [{"name": t.get("name"), "tickers": t.get("tickers")}
                                             for t in extra_redundant]}, default=str),
        )
    # ⚠ scratchpads MUST be passed here too. The single-batch path above passed them
    # and this one did not, so the #486 instrument recorded an empty list on every
    # production run — `_DISCOVERY_LLM_BATCH_STOCKS` is 22 and the nightly pool is
    # 60-70 names, so the single-batch branch never executes in prod and the ONLY
    # live path was the one missing the argument. Found 2026-09-10 verifying #486:
    # the summary line looked healthy (`declined=6 already_named=0`) while the
    # "why did it decline?" field it was built to fill was `[]` every night.
    await _log_discovery_shown_and_declined(
        _pools_shown, correlation_clusters, _out, recall_mode=recall_mode,
        existing_themes=existing_themes,
        scratchpads=advisor_state.get("scratchpads") or [])
    return _out


async def _alarm_discovery_batch_lost(reason: str) -> None:
    """2026-09-23 — ONE shared alarm for BOTH ways a discovery batch can lose its themes
    silently, so they cannot drift apart the way they already had: the loop_guard>8 give-up
    (many iterations, nothing ever committed) always Telegrammed; the FORCED schema-bounded
    retry ALSO truncating only ever logged a `logger.warning` nobody reads — the exact
    backwards shape (silent failure, loud recovery) the loop_guard path itself was built on
    2026-09-01 to fix, recreated one branch over. Same event name both paths use
    (`discovery_recovery_error`) so the existing nightly-silent-errors sweep and `/audit`
    still catch it — see the loop_guard call site's own comment on why that name is
    load-bearing. Never raises — a health guard that breaks the return path is worse than one
    silent batch."""
    try:
        await log_audit_event(
            "discovery_recovery_error",
            f"theme discovery gave up — NO THEMES from this batch ({reason})",
        )
        from agents.market_intelligence.briefing import send_telegram_message
        await send_telegram_message(
            f"🔴 *Theme discovery gave up* — {reason}. The engine is dark for that batch; "
            "tonight's theme set is incomplete.")
    except Exception as _e:  # loud-ok: never let the alarm break the return path
        logger.warning(f"theme discovery give-up alarm failed: {_e}")


async def _discover_new_themes_single(
    uncovered_stocks: list[dict],
    existing_themes: list[dict],
    stocks_by_ticker: dict[str, dict],
    velocity_leaders: list[dict] | None = None,
    turners: list[dict] | None = None,
    elite_covered: list[dict] | None = None,
    theme_exclusions: dict[str, set[str]] | None = None,
    correlation_clusters: list[dict] | None = None,
    globally_banned: set[str] | None = None,
    recall_mode: bool = False,
    advisor_state: dict | None = None,
    comove_ctx: ComoveContext | None = None,
    weekly_seeds: list[dict] | None = None,
) -> list[dict]:
    """
    Ask Claude to identify new themes from uncovered RS leaders + velocity accelerators + turners.
    Also receives elite covered stocks (RS 80+) that may need sub-theme splits.
    Uses structured tool use — output is schema-guaranteed, no JSON parsing.
    theme_exclusions: mapping of theme_name → set of tickers excluded from it.
    Exclusions are applied as a post-filter: if Claude places an excluded ticker in a
    theme whose name is semantically related to the original exclusion theme (fuzzy match),
    the ticker is silently stripped before the theme is returned. This prevents excluded
    tickers from sneaking back in via newly-discovered themes with different names.
    advisor_state: run-level advisor budget shared across batches (2026-08-10);
    None (direct/test callers) keeps a private budget.
    """
    client = _get_anthropic_client()
    if advisor_state is None:
        advisor_state = {"calls": 0}

    from agents.market_intelligence.universe import TICKER_DESC

    # Exclude stocks with no description — clustering blind produces bogus themes.
    no_desc = [s["ticker"] for s in uncovered_stocks if not TICKER_DESC.get(s["ticker"])]
    if no_desc:
        logger.warning(
            f"[theme discover] Excluding {len(no_desc)} stocks with no description from discovery: {no_desc}. "
            f"Check _ensure_descriptions — yfinance may have returned no data for these tickers."
        )
    uncovered_stocks = [s for s in uncovered_stocks if TICKER_DESC.get(s["ticker"])]
    # Weekly seeds (2026-12-03): same undescribed-name drop. None/[] = toggle OFF = nothing changes.
    if weekly_seeds:
        _seed_no_desc = [s["ticker"] for s in weekly_seeds if not TICKER_DESC.get(s["ticker"])]
        if _seed_no_desc:
            logger.warning(f"[theme discover] Excluding {len(_seed_no_desc)} weekly seeds with no "
                           f"description from discovery: {_seed_no_desc}.")
        weekly_seeds = [s for s in weekly_seeds if TICKER_DESC.get(s["ticker"])]

    # Global ban filter — strip untrusted tickers from every input pool the prompt sees.
    # Velocity/turner pools come from separate data paths, so banned tickers can re-enter
    # discovery even when assignment already filtered them out of `uncovered`.
    if globally_banned:
        def _drop_banned(pool: list[dict] | None, label: str) -> list[dict]:
            if not pool:
                return pool or []
            banned_hit = [s["ticker"] for s in pool if s["ticker"] in globally_banned]
            if banned_hit:
                logger.info(
                    f"[theme discover] Globally banned tickers excluded from {label}: {banned_hit}"
                )
            return [s for s in pool if s["ticker"] not in globally_banned]

        uncovered_stocks = _drop_banned(uncovered_stocks, "uncovered")
        velocity_leaders = _drop_banned(velocity_leaders, "velocity")
        turners = _drop_banned(turners, "turners")
        if weekly_seeds:
            weekly_seeds = _drop_banned(weekly_seeds, "weekly seeds")
        # elite_covered is "stocks already in themes" — they passed historical validation,
        # don't strip them; sub-theme analysis on existing assignments stays useful.

    def _stock_line(s: dict, theme_label: str = "") -> str:
        ticker = s["ticker"]
        desc = TICKER_DESC.get(ticker, "")
        theme_part = f" [in: {theme_label}]" if theme_label else ""
        return f"- {ticker} (RS {s.get('rs_composite', 0):.0f}, rank #{s.get('rs_rank', '?')}, sector: {s.get('sector', 'Unknown')} — {desc}){theme_part}"

    stock_lines = "\n".join(_stock_line(s) for s in uncovered_stocks)

    # Elite covered stocks (RS 80+) shown with their current theme
    elite_block = ""
    if elite_covered:
        elite_lines = "\n".join(_stock_line(s, s.get("_current_theme", "")) for s in elite_covered)
        elite_block = f"""
ELITE RS LEADERS ALREADY IN THEMES (RS 80+, shown for sub-theme analysis):
These stocks are assigned to existing themes but may belong to a MORE SPECIFIC sub-theme.
Example: MU in "AI Infrastructure" might actually belong to a distinct "AI Memory & Storage" theme.
If you see a cluster of 2+ stocks here that share a specific sub-thesis different from their current theme, propose the sub-theme.
{elite_lines}
"""

    existing_block = ""
    if existing_themes:
        existing_lines = "\n".join(
            f"- {t['name']} [{t.get('stage')}] (score {t.get('score', 0):.0f}): {', '.join(t.get('tickers') or [])}"
            for t in existing_themes
        )
        existing_block = f"\nEXISTING ACTIVE THEMES (for context — do NOT re-create these, but you MAY propose sub-themes that split off a more specific cluster):\n{existing_lines}\n"

    velocity_block = ""
    if velocity_leaders:
        def _vel_profile(s: dict) -> str:
            ticker = s["ticker"]
            desc = TICKER_DESC.get(ticker, "")
            desc_part = f" — {desc}" if desc else ""
            parts = [f"RS {s.get('rs_now', 0):.0f}"]
            for wk, key in [(1, "v1w"), (2, "v2w"), (3, "v3w"), (4, "v4w")]:
                v = s.get(key)
                if v is not None:
                    parts.append(f"wk{wk}:{'+' if v >= 0 else ''}{v:.1f}")
            consistent = all(
                s.get(k, 0) >= 0 for k in ["v1w", "v2w", "v3w", "v4w"]
                if s.get(k) is not None
            )
            flag = " ↑SUSTAINED" if consistent else ""
            return f"- {ticker} ({', '.join(parts)}, sector: {s.get('sector', 'Unknown')}{desc_part}){flag}"

        vel_lines = "\n".join(_vel_profile(s) for s in velocity_leaders[:20])
        velocity_block = f"""
STOCKS WITH SUSTAINED MULTI-WEEK RS ACCELERATION (not yet in any theme):
These stocks have been quietly rising in relative strength over multiple consecutive weeks.
This is the early signal — the market may be accumulating these before the move is obvious.
wk1/wk2/wk3/wk4 = RS change each week (wk1 = most recent). ↑SUSTAINED = rising all weeks.
{vel_lines}
"""

    turners_block = ""
    if turners:
        def _turner_profile(s: dict) -> str:
            ticker = s["ticker"]
            desc = TICKER_DESC.get(ticker, "")
            desc_part = f" — {desc}" if desc else ""
            rs_now = s.get("rs_now", 0)
            rs_earliest = s.get("rs_earliest", 0)
            weeks = s.get("consecutive_up_weeks", 0)
            return f"- {ticker} (RS {rs_now:.0f}, was {rs_earliest:.0f} → {weeks}wk streak, sector: {s.get('sector', 'Unknown')}{desc_part})"

        turner_lines = "\n".join(_turner_profile(s) for s in turners[:20])
        turners_block = f"""
ROTATION CANDIDATES — TURNING FROM WEAK TO IMPROVING (not yet in any theme):
These stocks had weak RS (below 30) but have been rising for 3+ consecutive weeks.
This is the earliest rotation signal — a sector quietly turning before anyone notices.
Look for CLUSTERS here — if 3+ stocks from the same sector are all turning, that's a potential emerging theme.
{turner_lines}
"""

    weekly_block = ""
    weekly_rule = ""
    if weekly_seeds:
        weekly_lines = "\n".join(_weekly_seed_line(s, TICKER_DESC.get(s["ticker"], "")) for s in weekly_seeds)
        weekly_block = f"""
WEEKLY LEADERS NOT IN ANY ACTIVE THEME (top 50 stocks by one-week price return on two sessions running; the price may be under $5; "unscored" means no long-window strength score exists yet, NOT that the stock is weak):
These are the strongest one-week movers the strength board cannot see. Look for 3+ that share one specific business driver.
{weekly_lines}
"""
        weekly_rule = (
            f"\n- A theme that includes any WEEKLY LEADER above needs at least {WEEKLY_SEED_MIN_MEMBERS} stocks "
            f"(one-week price move alone is thin evidence); a smaller group is dropped"
        )

    # Build correlation cluster block if any clusters are relevant (have uncovered tickers)
    covered_in_themes = {tk for t in existing_themes for tk in (t.get("tickers") or [])}
    cluster_block = ""
    if correlation_clusters:
        relevant = [
            c for c in correlation_clusters
            if any(t not in covered_in_themes for t in c["tickers"])
        ]
        if relevant:
            cluster_block = _render_cluster_block(relevant, existing_themes, stocks_by_ticker)

    # Disposition rules — PRECISION for the live engine (default), RECALL for the ADR-0007
    # shadow. The shadow is a human-reviewed candidate table, not live themes; instructing
    # "return zero / exclude when in doubt" (live's precision bias) made it report nothing
    # even for clean uncovered clusters (#173). recall_mode flips that for the shadow only.
    recall_disposition = (
        "- RECALL PASS — this is a shadow candidate-generation run reviewed by a human, NOT live themes.\n"
        "  Bias toward PROPOSING: surface EVERY plausible nascent cohort, including 2-stock clusters and\n"
        "  cross-sector narrative/policy themes (e.g. a drone/defense cohort on a govt-funding catalyst).\n"
        "  Over-surfacing is expected and desired here — a human prunes later.\n"
        "- Do NOT default to zero — report no themes ONLY if the stocks are genuinely unrelated."
        if recall_mode else
        "- When in doubt whether a stock belongs — exclude it. A smaller, correct theme beats a larger, wrong one.\n"
        "- Return zero themes if no clear cluster exists — that is the correct answer"
    ) + weekly_rule
    # ── PROMPT-CACHE SPLIT (2026-09-08) ────────────────────────────────────────
    # `theme_discovery` is our LARGEST LLM caller ($3.78 MTD, 70 calls, ~9.8K input
    # tokens each) and had NO cache_control, while its sibling `theme_assignment`
    # has carried one since it was written and shows 572,983 cached reads against
    # 57,430 creations this month — a 10x return on the identical pattern. The code
    # existed next door and this path simply never got it.
    #
    # The cacheable prefix is the intro + the FULL EXISTING-THEMES block: byte-
    # identical across every batch of a run (and across the run's advisor turns),
    # and the single biggest chunk of the input. Everything after it varies by
    # batch, so it cannot sit inside the breakpoint — a cache prefix must be an
    # exact prefix. Same shape as _build_assign_prompt's shared_prefix/batch_body.
    cache_prefix = f"""You are a market intelligence analyst using Marios Stamatoudis's theme discovery methodology.

Themes emerge BOTTOM-UP from price action. The real alpha is finding sub-themes BEFORE they become common knowledge.
{existing_block}"""

    prompt_body = f"""{elite_block}{velocity_block}{turners_block}{cluster_block}{weekly_block}
RS LEADERS NOT YET IN ANY ACTIVE THEME:
{stock_lines}

Task: Identify NEW distinct investment themes from ALL the stocks above. You have two jobs:

1. DISCOVER new themes from uncovered stocks, velocity accelerators, and rotation candidates
2. SPLIT sub-themes from the elite covered stocks — if 2+ elite stocks share a specific thesis DIFFERENT from their current theme assignment, propose a new sub-theme

Use the company descriptions to understand what each stock actually does. Two stocks in the same "sector" may serve completely different markets. Conversely, stocks in different sectors may share a specific catalyst (e.g., a memory chip maker and an equipment company both driven by HBM demand).

Prioritize the VELOCITY ACCELERATORS and ROTATION CANDIDATES — a stock rising in RS for 3-4 consecutive weeks is a stronger signal than a stock with high but static RS.

Rules:
- A theme REQUIRES at least 2 stocks — a 2-stock cluster is valid as a "Nascent" early signal
- Every stock must clearly operate in the SAME specific sub-industry or share the SAME business driver
  - GOOD: DRAM/NAND memory makers, optical networking equipment, uranium miners, AI inference chips
  - BAD: mixing a REIT with a commodity stock, adding a consumer name to an industrial theme
  - BAD: grouping by vague similarity ("they're both tech", "both benefit from AI")
- Name themes specifically ("AI Memory & HBM" not "Technology" or "Semiconductors")
- NAME-BREADTH RULE: the name must be exactly as broad as the members — EVERY ticker you list must individually fit the name. If your best specific label excludes some members (e.g. "Pure-Play Hydraulic Fracturing" while the list holds XOM/CVX integrated majors), either broaden the name to what the members actually share ("Oil & Gas E&P") or drop/split the non-fitting members. Membership validation later treats the NAME as ground truth and evicts every member that doesn't match it — a name narrower than its members guarantees the cluster gets shredded.
- A stock CAN move from an existing theme to a new sub-theme if the sub-theme is more specific
- A stock should appear in at most 2 themes. Do NOT include a stock in a new theme if it already appears in 2+ existing themes (check the list above)
{recall_disposition}
- Focus on what the market is pricing in RIGHT NOW based on price action, not macro narratives

OUTPUT FORMAT — IMPORTANT:
Do NOT write any free text outside the tool call. Report each theme in `themes`; list each candidate group you did not report in `declined` with a short reason (<=10 words). Free text outside the tool call wastes the output budget and can cause the response to truncate before the themes array is emitted — that is exactly the bug that produced zero new themes 6/22-24.

Consult the advisor ONLY if one of these genuinely applies:
- A stock fits multiple possible themes and you're not sure which is the better home
- You have a borderline cluster and aren't confident it's a real theme vs. coincidence
- Stocks share a sector label but their actual business drivers feel different to you
In every other case, skip the advisor and call `report_themes` immediately."""

    try:
        client = _get_anthropic_client()
        messages: list[dict] = [{
            "role": "user",
            "content": [
                {"type": "text", "text": cache_prefix,
                 "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": prompt_body},
            ],
        }]
        force_report = False   # once True, compel report_themes so the model commits its
                               # best judgment instead of dithering on the advisor or
                               # stopping silently — the #173 shadow-death class (a real
                               # drone/UAS cluster was discovered, deliberated, then lost).
        loop_guard = 0         # hard ceiling — defense in depth against a runaway loop.

        # #325 (2026-06-18): bumped 1500→4000 — INFRA CAPACITY, not a criterion change. The
        # per-call telemetry below makes the stop_reason DURABLE (the funnel was logs-only and
        # died on container recreate).
        #
        # ROOT FIX (2026-06-25): the cap bump alone did NOT cure the truncation — telemetry showed
        # stop=max_tokens out_tok=4000 on the FORCED retry too (forced=True), so the budget was
        # being consumed INSIDE the bounded tool output, not just on pre-tool deliberation. Two
        # drivers, both now fixed by mirroring the proven assignment path (line ~2117, which had
        # the identical 5/12-13 silent_stop and stayed fixed):
        #   (1) the old `report_themes.analysis_scratchpad` demanded a HEAVY per-group 3-part
        #       structured essay; over five input pools it alone overflowed 4000 inside the tool
        #       call → truncated, unparseable themes → 0. Now a TERSE one-line-per-cluster scratchpad
        #       (schema ~2445) keeps the emitted JSON bounded.
        #   (2) the old prompt's "ask yourself… Consult the advisor FIRST" framing INDUCED pre-tool
        #       free-reasoning text on the tool_choice=auto call → it burned the budget and stopped
        #       with tool_uses=0. Replaced with assignment's recipe: a no-free-text-before-tool guard
        #       + advisor-only-on-genuine-ambiguity + reason-in-scratchpad.
        # tool_choice stays AUTO (not forced-from-start) so the #173 advisor path survives; the
        # existing force_report fallback now actually LANDS because the forced call's output is
        # bounded. Criterion is UNCHANGED — the Rules block + #214 breadth + _validate_theme_membership
        # / _strip_sector_outliers gates own rejection; only narration verbosity changed.
        # 8000 (was 4000, 2026-08-07 #543): 29% of discovery calls in the last 7 days still
        # ended at EXACTLY 4000 output tokens despite the 6/25 root fix above — that fix cut
        # the truncation rate, it did not end it. This loop is tool_choice=AUTO (deliberately,
        # so the #173 advisor path survives), which means free reasoning text can still consume
        # the budget before the tool call lands. Headroom is the only lever that does not
        # trade against the advisor path.
        _DISCOVERY_MAX_TOKENS = max_tokens_for("theme_discovery")

        while True:
            loop_guard += 1
            if loop_guard > 8:
                # THE REAL FAILURE, and it must be LOUD. Discovery returning no themes is the
                # engine going dark for the night — it was a logger.warning nobody reads, while
                # the HEALTHY half of this same loop (a truncation that recovers on the forced
                # retry) Telegrammed every time. That is backwards, and it is why
                # `theme_discovery` moved to TRUNCATION_BY_DESIGN on 2026-09-01: the alarm now
                # sits on the failure instead of the recovery.
                logger.warning("Theme discovery: loop guard tripped (>8 iterations) — returning no themes")
                # EVENT NAME IS LOAD-BEARING (renamed 2026-09-02). The nightly sweep
                # `_check_nightly_silent_errors` matches event_type LIKE '%error%' /
                # '%rate_limited%' / '%api_failure%', and so do `/audit` and
                # `show errors 7d`. `theme_discovery_recovery_failed` matched NONE of them,
                # so this failure was invisible everywhere except the Telegram send — which is
                # presumably why the send had to exist at all. The sibling failures in this
                # same function (discovery_api_failure / discovery_rate_limited /
                # discovery_error, ~200 lines down) are named deliberately so transient ones do
                # NOT trip the L1 invariant and hard ones DO; this is a hard one.
                # 2026-09-23: extracted into `_alarm_discovery_batch_lost` (module level, above
                # `_discover_new_themes_single`) — a second give-up path (forced retry ALSO
                # truncating, below) needed the identical alarm and had only ever logged a
                # warning; one helper so the two cannot drift apart again.
                await _alarm_discovery_batch_lost(
                    f"gave up after {loop_guard - 1} iterations — the forced schema-bounded "
                    f"retry did not land either")
                return []
            response = await client.messages.create(
                model=THEME_MODEL,
                max_tokens=_DISCOVERY_MAX_TOKENS,
                tools=[_THEME_DISCOVERY_TOOL, _ADVISOR_TOOL],
                tool_choice=({"type": "tool", "name": "report_themes"} if force_report else {"type": "auto"}),
                # thinking (#575): left on the model default while tool_choice=auto —
                # deciding whether to consult the advisor is genuinely open-ended
                # judgment, not a fixed schema, so thinking may be earning its keep.
                # Once force_report has fired (reachable only after a truncation or a
                # no-tool-call stop, below), the call is schema-bounded exactly like
                # theme_assignment/theme_split, so thinking is disabled on the retry —
                # this doubles as the truncation-recovery path, reusing the existing loop.
                **({"thinking": llm_thinking.DISABLED} if force_report else {}),
                messages=messages,
            )

            tool_uses = [b for b in response.content if b.type == "tool_use"]

            # DURABLE per-call diagnostic (mi_audit_log survives container recreate, unlike the
            # logs). stop_reason='max_tokens' = truncated before the tool call (capacity); 'end_turn'
            # with 0 tool_uses = the model chose to stop/answer in prose (criterion). The #325 fork.
            try:
                await log_audit_event(
                    "theme_discovery_llm_call",
                    summary=(f"stop={response.stop_reason} out_tok={response.usage.output_tokens} "
                             f"forced={force_report} tool_uses={len(tool_uses)} iter={loop_guard}"),
                    detail=json.dumps({
                        "stop_reason": response.stop_reason,
                        "output_tokens": response.usage.output_tokens,
                        "max_tokens": _DISCOVERY_MAX_TOKENS,
                        "force_report": force_report,
                        "n_tool_uses": len(tool_uses),
                        "tool_names": [b.name for b in tool_uses],
                        "iteration": loop_guard,
                    }),
                )
            except Exception as _audit_err:
                # telemetry must never break the run
                logger.warning("theme_discovery_llm_call audit row NOT written: %s", _audit_err)

            # COST METER (#377). Log this turn's token cost to api_usage. Each
            # iteration of this multi-turn loop is a separate billed call, so we
            # log per-turn (not once at the end). A logging/DB failure must NEVER
            # alter discovery output (the HARD CONSTRAINT): logging is additive
            # observability only. S2/F9: safe wrapper — see
            # spend_tracker.log_anthropic_call_safe. We deliberately do NOT route
            # this loop through invoke_forced_tool / a forced-tool transport —
            # that would change tool_choice and break the #173 advisor/
            # force_report path. ADDITIVE is the correct shape for the loop.
            from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
            await log_anthropic_call_safe(
                model=THEME_MODEL,
                caller="theme_discovery",
                response=response,
            )

            # TRUNCATION HONESTY (2026-08-10): a stop_reason='max_tokens'
            # response is NOT a report. The partial tool_use input can parse
            # with the `themes` key missing, which used to read as a genuine
            # "0 new themes" (observed live 2026-08-10 21:13Z: iter=1
            # stop=max_tokens with a parsed report_themes block — the run
            # returned truncated results as if complete). The #543 live alarm
            # (llm_truncation_live + Telegram) has already fired via the safe
            # wrapper above; here we discard the partial, retry ONCE in forced
            # mode (whose output batching now bounds), then give up LOUDLY.
            if is_truncated(response):
                if not force_report:
                    logger.warning(
                        "Theme discovery: response TRUNCATED at max_tokens — discarding the "
                        "partial and forcing a bounded report")
                    force_report = True
                    continue
                # 2026-09-23 — THE REAL GAP this alarm plugs: until now, the FORCED retry ALSO
                # truncating only ever hit `logger.warning` two lines up + this comment's own
                # "give up LOUDLY" claim, which the code never did — the batch's themes were
                # lost with nothing in mi_audit_log and no Telegram. Same shared alarm the
                # loop_guard>8 give-up path uses (`_alarm_discovery_batch_lost`, defined above
                # `_discover_new_themes_single`) — the llm_truncation_live alarm noted below
                # says the CALL truncated; this says the BATCH lost its themes because of it,
                # which llm_truncation_live does not say on its own.
                logger.warning(
                    "Theme discovery: FORCED report also truncated — returning no themes for "
                    f"this call ({_TRUNCATION_ALARM_NOTE})")
                # No literal "max_tokens" (or any other single-underscore token) in this
                # string — it rides straight into a Markdown V1 Telegram send (no md_to_html
                # here, unlike the catalyst lattice monitor), and ONE unmatched underscore is
                # exactly the #477/#647 400 class ("magna53_ep.md" did this for months).
                await _alarm_discovery_batch_lost(
                    f"a forced schema-bounded retry also hit the output cap on iteration "
                    f"{loop_guard}")
                return []

            # Model produced no tool call. Don't silently discard the whole discovery
            # pass (#173: the ADR-0007 shadow wrote 0 rows for days this way) — compel one
            # final report_themes so the model commits its best judgment first. A forced
            # report can still return themes=[] when there's genuinely no cluster, so this
            # recovers lost themes without inventing any.
            if not tool_uses:
                if not force_report:
                    logger.warning("Theme discovery: model stopped without calling report_themes — forcing a final report")
                    force_report = True
                    continue
                logger.warning("Theme discovery: no themes even when report_themes was forced — returning empty")
                return []

            # If report_themes was called, we're done
            report_block = next((b for b in tool_uses if b.name == "report_themes"), None)
            if report_block:
                if advisor_state["calls"] == 0:
                    logger.info("Theme discovery: Sonnet went direct (no advisor needed)")
                else:
                    logger.info(f"Theme discovery: Sonnet used advisor {advisor_state['calls']}x before reporting")
                raw_themes = report_block.input.get("themes", [])
                # #486: keep the model's per-group decline reasons for the
                # shown/declined recorder (run-level, one entry per batch). The key
                # stays "scratchpads" for its readers; since 2026-09-29 it holds the
                # `declined` list ("TICKERS: reason"), the pre-verdict scratchpad
                # being gone. Additive telemetry only — never touches what is returned.
                _dec = report_block.input.get("declined") if isinstance(
                    report_block.input, dict) else None
                _dec_lines = "; ".join(
                    f"{'/'.join(str(t) for t in (d.get('tickers') or []))}: {d.get('reason') or ''}"
                    for d in (_dec or []) if isinstance(d, dict))
                advisor_state.setdefault("scratchpads", []).append(_dec_lines[:2000])
                # The tool schema says themes is a list of objects, but the model
                # occasionally emits a list of bare NAME STRINGS instead. That used
                # to raise AttributeError: 'str' object has no attribute 'get' out
                # of the comprehension below, which the caller turned into a
                # discovery_error and DROPPED THE WHOLE RUN — one malformed entry
                # cost every theme discovered that night (2026-08-19). Drop the
                # malformed entries, keep the well-formed ones, and say so.
                if not isinstance(raw_themes, list):
                    logger.warning(
                        f"Theme discovery: 'themes' was {type(raw_themes).__name__}, not a list — "
                        f"treating as empty")
                    raw_themes = []
                malformed = [t for t in raw_themes if not isinstance(t, dict)]
                if malformed:
                    logger.warning(
                        f"Theme discovery: dropped {len(malformed)} malformed theme entr"
                        f"{'y' if len(malformed) == 1 else 'ies'} (not objects): {malformed[:3]} — "
                        f"kept the {len(raw_themes) - len(malformed)} well-formed one(s)")
                    raw_themes = [t for t in raw_themes if isinstance(t, dict)]
                valid = [t for t in raw_themes if len(t.get("tickers", []) or []) >= NEW_THEME_MIN_STOCKS]
                result_themes = []
                for t in valid:
                    # #657 SHAPE A (2026-09-25, OPERATOR-SIGNED "Yes to both"): the birth strip now
                    # gets the run's comove_ctx too. This can ONLY re-judge a SINGLETON-sector
                    # member (the only member `_strip_sector_outliers` ever touches) — it can never
                    # evict a same-sector member, so it strips at most what the label already
                    # strips tonight. The 95-eviction number from 2026-09-13 ("would evict MSFT
                    # 0.30, HOOD -0.01, ORCL 0.04, PYPL 0.08") is Shape B (every judgeable member,
                    # sector ignored) — a different, NOT-adopted rule; it never bears on this arm.
                    # `comove_ctx=None` (toggle off / context load failed) is the byte-identical
                    # pre-change path. See docs/architecture/theme_engine.md change log 2026-09-25.
                    t = _strip_sector_outliers(t, stocks_by_ticker, comove_ctx=comove_ctx)
                    # Post-LLM ban filter — catches banned tickers reintroduced via
                    # correlation_clusters or LLM ignoring the absent input.
                    if globally_banned:
                        tickers_in = t.get("tickers", [])
                        banned_hit = [tk for tk in tickers_in if tk in globally_banned]
                        if banned_hit:
                            logger.info(
                                f"Discovery post-filter: stripped globally-banned {banned_hit} "
                                f"from new theme '{t.get('name')}'"
                            )
                            t = {**t, "tickers": [tk for tk in tickers_in if tk not in globally_banned]}
                    # Post-filter: strip tickers that are excluded from any semantically
                    # related theme — catches CAR sneaking into a renamed data-center theme
                    if theme_exclusions:
                        theme_name = t.get("name", "")
                        excluded_here = _get_excluded_tickers_for_theme(theme_name, theme_exclusions)
                        if excluded_here:
                            tickers_in = t.get("tickers", [])
                            removed = [tk for tk in tickers_in if tk in excluded_here]
                            if removed:
                                logger.info(
                                    f"Discovery post-filter: stripped {removed} from new theme "
                                    f"'{theme_name}' — active exclusions match (fuzzy)"
                                )
                                t = {**t, "tickers": [tk for tk in tickers_in if tk not in excluded_here]}
                    if len(t.get("tickers", [])) >= NEW_THEME_MIN_STOCKS:
                        result_themes.append(t)
                return result_themes

            # Handle advisor calls — Opus is consulted, result returned as tool result
            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for block in tool_uses:
                if block.name == "consult_advisor":
                    question = block.input.get("question", "")
                    context = block.input.get("context", "")
                    if advisor_state["calls"] >= _MAX_ADVISOR_CALLS:
                        advice = "Advisor call limit reached — use your best judgment and proceed."
                        logger.warning(f"Theme discovery: advisor call limit reached — question was: {question[:120]}")
                    else:
                        advisor_state["calls"] += 1
                        logger.info(
                            f"Theme discovery: advisor call {advisor_state['calls']}/{_MAX_ADVISOR_CALLS}\n"
                            f"  Q: {question}\n"
                            f"  Context snippet: {context[:200]}"
                        )
                        advice = await _call_advisor(question, context, caller="discovery")
                        logger.info(f"Theme discovery: advisor verdict: {advice[:300]}")
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": advice,
                    })
            messages.append({"role": "user", "content": tool_results})
            # Advisor budget spent → compel a commit on the next turn rather than let the
            # model loop on "limit reached, proceed" and ultimately report nothing (#173).
            if advisor_state["calls"] >= _MAX_ADVISOR_CALLS:
                force_report = True

    except Exception as e:
        # #273: a credit-exhaustion BadRequestError is an APIError subclass, so
        # it would otherwise be MISLABELED transient and retry forever silently.
        # Detect + alert (deduped) at the top, before any branch.
        from agents.market_intelligence.llm_health import maybe_alert_credit_exhausted
        await maybe_alert_credit_exhausted("theme discovery", e)
        # Transient Anthropic failures (5xx, network, timeout) resolve next run —
        # route to a non-`_error` event_type so they don't trip the L1 invariant.
        if isinstance(e, _THEME_TRANSIENT_EXC) and not isinstance(e, _THEME_RATELIMIT_EXC):
            logger.warning(
                f"Claude new theme discovery transient failure ({type(e).__name__}: {e}) — no new themes this run, will retry next run."
            )
            await log_audit_event(
                "discovery_api_failure",
                summary="Theme discovery API failure — no new themes discovered this run",
                detail=f"{type(e).__name__}: {e}",
            )
            return []
        if isinstance(e, anthropic.RateLimitError):
            logger.error("Claude new theme discovery rate-limited — no new themes this run")
            await log_audit_event(
                "discovery_rate_limited",
                summary="Theme discovery rate-limited — no new themes discovered this run",
                detail=str(e),
            )
            return []
        logger.error(f"Claude new theme discovery FAILED ({type(e).__name__}: {e}) — no new themes this run")
        await log_audit_event(
            "discovery_error",
            summary="Theme discovery error — no new themes discovered this run",
            detail=f"{type(e).__name__}: {e}",
        )
        return []


async def _score_new_theme(
    theme: dict,
    stocks_by_ticker: dict[str, dict],
    today: date,
) -> dict:
    """Score a newly discovered theme."""
    tickers = theme.get("tickers", [])

    # An UNSCORED member (a weekly seed under the $5 scoring floor, 2026-12-03) is left OUT of the
    # strength mean — it is not "RS 0". Byte-identical for every stock that has a score, which is
    # every entry the pre-seed engine ever put here.
    rs_scores = [stocks_by_ticker[t].get("rs_composite", 0) for t in tickers
                 if t in stocks_by_ticker
                 and not (stocks_by_ticker[t].get("weekly_seed")
                          and stocks_by_ticker[t].get("rs_composite") is None)]
    momentum = trimmed_mean(rs_scores) if rs_scores else 0
    momentum_score = min(momentum / 100 * 50, 50)

    news_score, fresh_desc, _api_err = await _news_check(theme["name"], tickers)
    # For brand-new themes, API error → use thesis as description, neutral score
    if _api_err:
        news_score = 15

    # #580 (2026-10-03): born WITH breadth — the SAME call the nightly rescore makes
    # (`get_ticker_breadth_above_sma20(tickers, today)`, this run's date), so tomorrow's
    # breadth-decay check has a real prior reading instead of NULL ("unknown"). A lookup
    # failure stores NULL — today's behaviour — and never aborts the birth: discovery scores
    # every survivor inside one asyncio.gather, so a raise here would lose the night's births.
    try:
        pct_breadth = await get_ticker_breadth_above_sma20(tickers, today)
    except Exception as e:
        logger.warning(
            f"Theme '{theme['name']}': birth breadth lookup failed "
            f"({type(e).__name__}: {e}) — stored NULL")
        pct_breadth = None

    return {
        "theme_date": today,
        "name": theme["name"],
        "stage": "Nascent",
        "score": round(momentum_score + news_score, 1),
        "rs_avg": round(momentum, 1),
        "description": fresh_desc or theme.get("thesis", ""),
        "tickers": tickers,
        "pct_above_20sma": pct_breadth,
    }


# Sentinel cap: ONE theme per Stage-A stem family within the group (plus one
# shared slot for unstemmed names), containment-canonicalized before the cap
# (#476). Int caps behave exactly as before.
PER_FAMILY_CAP = -1

# Keyword groups for sector-level theme consolidation.
# Themes whose names match the same group are capped at MAX_THEMES_PER_SECTOR.
_SECTOR_KEYWORD_GROUPS: list[tuple[str, list[str], int]] = [
    # (group_key, keywords, max_themes)
    ("oil_gas", ["oil", "gas", "lng", "e&p", "oilfield", "petroleum", "crude",
                 "permian", "drilling", "refin", "upstream", "downstream",
                 "midstream", "completion", "pumping"], 2),
    # #476 (operator-signed 2026-07-17, replay-validated — docs/analysis/
    # 476_optionA_backtest_2026-07-16.md): biotech was cap 0 ("exclude
    # entirely", 2026-03-20) which SILENTLY killed every biotech-named theme
    # nightly while the shadow-promote resurrected the cohort — the elite-
    # orphan churn loop. Now PER_FAMILY_CAP: one keyword-theme per Stage-A
    # stem family (oncology/autoimmune/gene_cell_therapy/diagnostics/...,
    # ≤6 total incl. ONE shared unstemmed slot), with containment
    # canonicalization BEFORE the cap so daily re-cuts converge instead of
    # churning. Cross-family merges structurally refused (family-keyed).
    ("biotech", ["biotech", "clinical", "orphan drug", "gene edit", "crispr",
                 "mrna", "therapeutics", "pharma", "drug"], PER_FAMILY_CAP),
    ("satellite", ["satellite", "space", "earth observation"], 2),
    ("optical", ["optical", "photonic"], 2),
    ("agriculture", ["agri", "fertilizer", "crop", "nitrogen", "nutrient",
                      "agricultural", "herbicide", "pesticide"], 2),
    ("chemicals", ["chemical", "polymer", "acetyl", "specialty chem",
                    "petrochemical"], 2),
    ("ip_licensing", ["ip licensing", "patent", "royalty software"], 1),
]
MAX_THEMES_PER_SECTOR_DEFAULT = 2


def _build_theme_pools(
    leaders: list[dict],
    covered_tickers: set[str],
    revalidated_out: set[str],
) -> tuple[list[dict], list[dict]]:
    """Split the two candidate pools (#476, 2026-07-17). Pure — no I/O.

    - DISCOVERY pool (`uncovered`): the top-40 leaders (unchanged). New-theme
      discovery stays narrow — it has velocity/turners/correlation-clusters for
      genuinely-emerging names and shouldn't force-cluster static-strong
      singletons from a wider pool (advisor 7/17).
    - ASSIGNMENT pool: names with RS ≥ ASSIGN_POOL_RS_FLOOR among the top
      ASSIGN_POOL_CEILING leaders — a CONSISTENT quality bar, not a fixed count
      that floats with how crowded the RS top is (the top-40 bug: needed RS 98.4
      on a bunched day). It is a SUPERSET of the discovery pool (the union tail
      guards quiet days where a top-40 name sits below the floor).

    Returns (uncovered_discovery, assignment_pool).
    """
    def _ok(s):
        return s["ticker"] not in covered_tickers and s["ticker"] not in revalidated_out

    uncovered = [
        s for s in leaders[:40]
        if _ok(s) and (s.get("rs_composite", 0) or 0) >= THEME_RS_MIN
    ]
    assignment_pool = [
        s for s in leaders[:ASSIGN_POOL_CEILING]
        if _ok(s) and (s.get("rs_composite", 0) or 0) >= ASSIGN_POOL_RS_FLOOR
    ]
    seen = {s["ticker"] for s in assignment_pool}
    assignment_pool.extend(s for s in uncovered if s["ticker"] not in seen)
    return uncovered, assignment_pool



def _comove_universe_for(leaders, velocity_all, turners_all, updated_themes, clusters,
                         assignment_pool, weekly_seeds=None) -> set[str]:
    """Every ticker the night's membership tests may judge, so the co-movement test can price it.

    2026-09-28: the ASSIGNMENT POOL was missing. It holds names past the RS floor and the #491 M2
    seeded names (the crypto-to-AI converts), which are in none of the other sets — so the signed
    co-movement test had no prices for them, called them unjudgeable, and handed them back to the
    sector label it was signed to replace. Measured on prod: 8 cross-sector rejections by the sector
    test after the 09-14 swap went live, including IREN 09-17 into 'Bitcoin Miners Pivoting to AI/HPC
    Data Center Hosting' and CIFR 09-21/09-28 into the miners theme (CIFR co-moves with it at 0.875).
    """
    universe: set[str] = {s["ticker"] for s in leaders}
    for pool in (velocity_all, turners_all, assignment_pool or []):
        universe.update(s["ticker"] for s in pool)
    for t in updated_themes:
        universe.update(t.get("tickers") or [])
    for c in (clusters or []):
        universe.update(c.get("tickers") or [])
    # Weekly seeds (2026-12-03): a seed missing here is unjudgeable by the tape (the 09-28 bug
    # again) and the birth strip would hand it back to the sector label. No price floor here.
    universe.update(s["ticker"] for s in (weekly_seeds or []))
    return universe

def _seeded_pool_admissions(
    seeded_triggers: dict[str, dict],
    covered_tickers: set[str],
    revalidated_out: set[str],
    pool_tickers: set[str],
) -> list[str]:
    """#491 M2 (2026-08-05, operator-approved D1) — the PURE admission decision for
    the seeded assignment-pool exemption. Pure — no I/O, no RS input BY DESIGN.

    A business-model pivot is a crash-recovery cohort: RS is a 1/3/6-month lookback,
    so the pivot has low trailing RS by construction and can never clear the
    assignment pool's RS floor (B2 — on 2026-08-04 every one of the ten ex-miner
    names sat under the 70 floor while the correct live AI theme was 3 members
    wide). The price-action lanes are the only signal with no RS lag and they
    already carry the cohort's names — so a SEEDED ticker is admitted regardless of
    RS floor and fetch rank.

    Fork F-D (operator-ruled): seeded = named in an ACTIVE Lane-2 narrative row or
    an ecosystem-reactivation seed (db.SEEDED_ASSIGN_SOURCES) — NEVER a raw RS band.
    That is why this function takes NO RS argument: admission is membership in
    `seeded_triggers`, full stop. Adding an RS parameter here widens the ruled
    scope and must fail tests/test_seeded_pool_exemption.py.

    Never admitted, in order of the checks below:
    - covered names (any stage incl. Fading) — covered-exclusivity (B1) is the
      custody verb's territory (M-CORE), deliberately NOT bypassed here;
    - names validation-removed THIS run (same-run re-assignment guard);
    - names already in the pool (they made it on merit; no duplicate rows).

    Returns admitted tickers, sorted for deterministic prompts/logs. Bounded by
    construction (~15/night at current lane volume — §4.4); the caller logs a
    loud warning if a fat lane night ever exceeds that, rather than capping."""
    return sorted(
        tk for tk in seeded_triggers
        if tk not in covered_tickers
        and tk not in revalidated_out
        and tk not in pool_tickers
    )


def _weekly_seed_admissions(
    tonight: list[dict],
    previous: list[dict],
    covered: set[str],
    revalidated_out: set[str],
    globally_banned: set[str],
    already_pooled: set[str],
) -> list[dict]:
    """Operator ruling 2026-12-03 (PQC flagged) — the PURE admission decision for the weekly-leader
    seed pool. Pure — no I/O, and NO strength-score argument BY DESIGN: a weekly leader coming off
    lows scores low on the long-window RS (QNT 2-24, IONQ 3-9, RGTI 1-3 the week before the quantum
    news) and the stocks under $5 are never scored at all, so a score gate here would reopen the
    exact blind spot the pool exists to close. The 2-session guard is the quality bar instead.

    Admits a name that sits in tonight's top-50 weekly-return list AND the previous session's, and
    is not:
    - covered by any theme (every stage incl. Fading — same set the discovery pools use);
    - removed by membership validation THIS run (same-run re-assignment guard);
    - globally banned (untrusted description);
    - already in a discovery pool (uncovered / velocity / turners). A name in the ASSIGNMENT pool
      only stays a seed until the assignment pass places it (run_theme_engine drops it then).

    Returns tonight's rows (rank, close, ret_1w, ...) sorted by rank then ticker, so prompts and
    audit rows are deterministic. Rows lacking a ticker are ignored."""
    prev_tickers = {str(r.get("ticker") or "").upper() for r in (previous or [])}
    prev_tickers.discard("")
    skip = {str(t).upper() for t in (covered or set())}
    skip |= {str(t).upper() for t in (revalidated_out or set())}
    skip |= {str(t).upper() for t in (globally_banned or set())}
    skip |= {str(t).upper() for t in (already_pooled or set())}
    out: list[dict] = []
    seen: set[str] = set()
    for r in (tonight or []):
        tk = str(r.get("ticker") or "").upper()
        if not tk or tk in seen or tk not in prev_tickers or tk in skip:
            continue
        seen.add(tk)
        out.append(r)
    out.sort(key=lambda r: (r.get("rank") if r.get("rank") is not None else 10**9,
                            str(r.get("ticker") or "")))
    return out


def _weekly_seed_stock(row: dict, score_row: dict | None) -> dict:
    """The discovery-pool dict for one admitted weekly leader. `rs_composite` is set ONLY when the
    name has a real strength score; an unscored name (every stock under the $5 scoring floor, plus
    any too new for 60 sessions) carries NO such key, so nothing downstream can read it as RS 0 —
    `_weekly_seed_line` prints "unscored" and `_score_new_theme` leaves it out of the average."""
    stock: dict = {
        "ticker": row["ticker"],
        "sector": row.get("sector") or "Unknown",
        "close": row.get("close"),
        "ret_1w": row.get("ret_1w"),
        "weekly_rank": row.get("rank"),
        "dollar_volume": row.get("dollar_volume"),
        "weekly_seed": True,
    }
    if score_row and score_row.get("rs_composite") is not None:
        stock["rs_composite"] = float(score_row["rs_composite"])
        for k in ("rs_1m", "rs_3m", "rs_6m"):
            if score_row.get(k) is not None:
                stock[k] = score_row[k]
    return stock


def _weekly_seed_line(s: dict, desc: str) -> str:
    """One prompt line for a weekly seed. An unscored name says so in words — never "RS 0"."""
    rs = s.get("rs_composite")
    strength = "strength: unscored" if rs is None else f"strength: RS {rs:.0f}"
    close = s.get("close")
    ret = s.get("ret_1w")
    close_part = f"close ${close:.2f}, " if close is not None else ""
    ret_part = f"1-week {'+' if (ret or 0) >= 0 else ''}{ret:.0f}%, " if ret is not None else ""
    return (f"- {s['ticker']} ({close_part}{ret_part}weekly rank #{s.get('weekly_rank', '?')}, "
            f"on the weekly list 2 sessions running, {strength}, "
            f"sector: {s.get('sector', 'Unknown')} — {desc})")


def _drop_thin_seed_themes(themes: list[dict], seed_tickers: set[str]) -> tuple[list[dict], list[dict]]:
    """A theme holding ANY weekly seed needs >= WEEKLY_SEED_MIN_MEMBERS members after the birth
    strips (they ran inside discovery). Pure. Returns (kept, dropped); a theme with no seed is
    kept untouched whatever its size — the pre-seed rule (discovery's own floor) still governs it."""
    seeds = {str(t).upper() for t in (seed_tickers or set())}
    kept: list[dict] = []
    dropped: list[dict] = []
    for t in themes:
        members = list(t.get("tickers") or [])
        if any(str(m).upper() in seeds for m in members) and len(members) < WEEKLY_SEED_MIN_MEMBERS:
            dropped.append(t)
        else:
            kept.append(t)
    return kept, dropped


async def _apply_weekly_seed_guard(themes: list[dict], seed_tickers: set[str], where: str) -> list[dict]:
    """`_drop_thin_seed_themes` + its log/audit row. Called twice per run: right after discovery
    (before scoring: a dropped group costs no news call) and again after the LAST newborn-only member
    strip (`_validate_new_themes_at_birth` and `_strip_commodity_contradictions` can each cut a
    member, so a 3-name seed theme can reach persistence at 2 unless it is re-checked)."""
    kept, thin = _drop_thin_seed_themes(themes, seed_tickers)
    if thin:
        logger.info(f"Theme engine: dropped {len(thin)} seed-holding theme(s) under "
                    f"{WEEKLY_SEED_MIN_MEMBERS} members ({where}): {[t.get('name') for t in thin]}")
        await log_audit_event(
            THEME_WEEKLY_SEEDS_DROPPED_THIN,
            summary=f"weekly seeds: {len(thin)} seed-holding theme(s) dropped under "
                    f"{WEEKLY_SEED_MIN_MEMBERS} members ({where})",
            detail=json.dumps([{"name": t.get("name"), "tickers": t.get("tickers")}
                               for t in thin], default=str),
        )
    return kept


async def _load_weekly_seeds(
    today_str: str,
    covered: set[str],
    revalidated_out: set[str],
    globally_banned: set[str],
    already_pooled: set[str],
    stocks_by_ticker: dict[str, dict],
    tonight_prefetched: list[dict] | None = None,
) -> list[dict]:
    """Build tonight's weekly-leader seed pool (toggle `theme_weekly_seeds` ON only). Two reads of
    the SAME list (tonight, and the session before), the pure admission rule, then the enrichment a
    discovery candidate needs: a score where one exists, a sector, a description (an undescribed
    name is silently dropped by discovery). Seeds go to DISCOVERY ONLY: never the assignment pool,
    never `elite_covered`. FAIL-OPEN: any error costs the night its seeds (audited), never the run."""
    try:
        if tonight_prefetched is not None:   # read once before the rescore (F1(b)) — same list
            tonight = list(tonight_prefetched)
            previous = await get_rs_weekly_leaders(today_str, sessions_back=1)
        else:
            tonight, previous = await asyncio.gather(
                get_rs_weekly_leaders(today_str),
                get_rs_weekly_leaders(today_str, sessions_back=1),
            )
        admitted = _weekly_seed_admissions(
            tonight, previous, covered, revalidated_out, globally_banned, already_pooled)
        tickers = [r["ticker"] for r in admitted]
        stocks: list[dict] = []
        if tickers:
            from agents.market_intelligence.db import get_rs_for_tickers
            scores = await get_rs_for_tickers(today_str, tickers)
            for r in admitted:
                stocks.append(_weekly_seed_stock(r, scores.get(r["ticker"])))

            async def _fill_sector(st: dict) -> None:
                if not st.get("sector") or st["sector"] == "Unknown":
                    async with _SECTOR_SEM:
                        st["sector"] = await _get_sector(st["ticker"])

            await asyncio.gather(*[_fill_sector(st) for st in stocks])
            await _ensure_descriptions(tickers)
            for st in stocks:
                stocks_by_ticker.setdefault(st["ticker"], st)
        from agents.market_intelligence.rs_engine import MIN_PRICE as _RS_MIN_PRICE
        n_under5 = sum(1 for st in stocks if (st.get("close") or 0) < _RS_MIN_PRICE)
        n_unscored = sum(1 for st in stocks if st.get("rs_composite") is None)
        await log_audit_event(
            THEME_WEEKLY_SEEDS_ADMITTED,
            summary=(f"weekly seeds: {len(stocks)} admitted ({n_under5} under $5, {n_unscored} unscored) "
                     f"from {len(tonight)} tonight / {len(previous)} previous-session leaders"),
            detail=json.dumps({
                "admitted": [{"ticker": st["ticker"], "rank": st.get("weekly_rank"),
                              "close": st.get("close"), "ret_1w": st.get("ret_1w"),
                              "rs": st.get("rs_composite")} for st in stocks],
                "n_tonight": len(tonight), "n_previous": len(previous),
                # Which sessions the two lists really are (a late close load would make "tonight"
                # silently yesterday's list — the verify reads these against the run date).
                "as_of_tonight": (tonight[0].get("as_of") if tonight else None),
                "as_of_previous": (previous[0].get("as_of") if previous else None),
            }, default=str),
        )
        return stocks
    except Exception as e:  # loud-ok: fail-open — a broken seed read costs one night of seeds, audited below
        logger.warning(f"Theme engine: weekly seeds failed — none tonight: {type(e).__name__}: {e}")
        await log_audit_event(
            THEME_WEEKLY_SEEDS_FAILED,
            summary=f"weekly seeds raised — no seeds tonight ({type(e).__name__})",
            detail=f"{type(e).__name__}: {e}",
        )
        return []


def _sector_group(theme_name: str) -> tuple[str, int] | None:
    """Return (group_key, max_themes) if the theme name matches any keyword group."""
    low = theme_name.lower()
    for group_key, keywords, max_themes in _SECTOR_KEYWORD_GROUPS:
        if any(kw in low for kw in keywords):
            return group_key, max_themes
    return None


def _strip_commodity_contradictions(themes: list[dict]) -> list[dict]:
    """
    Strip members whose descriptions obviously contradict the theme's commodity.
    Prevents gold miners ending up in uranium themes and vice versa.
    Deterministic — no Claude call needed.
    """
    from agents.market_intelligence.universe import TICKER_DESC

    # (theme_keywords_that_trigger, member_description_keywords_that_contradict)
    COMMODITY_RULES: list[tuple[list[str], list[str]]] = [
        (["uranium", "nuclear fuel", "nuclear energy"],
         ["gold", "silver", "precious metal", "gold miner", "silver miner", "zinc miner", "copper miner"]),
        (["gold miner", "silver miner", "precious metal", "gold & silver"],
         ["uranium", "nuclear", "lithium", "cobalt", "rare earth"]),
    ]

    for theme in themes:
        name_lower = theme["name"].lower()
        desc_lower = (theme.get("description") or "").lower()

        for theme_kws, contra_kws in COMMODITY_RULES:
            if not any(kw in name_lower or kw in desc_lower for kw in theme_kws):
                continue
            clean, stripped = [], []
            for tk in (theme.get("tickers") or []):
                tk_desc = (TICKER_DESC.get(tk) or "").lower()
                if any(ckw in tk_desc for ckw in contra_kws):
                    stripped.append(tk)
                else:
                    clean.append(tk)
            if stripped:
                logger.info(
                    f"[commodity filter] '{theme['name']}': stripped {stripped} "
                    f"(descriptions contradict theme commodity)"
                )
                theme["tickers"] = clean

    return themes


# ═══ ADR 0032 Phase 2 Route A — protect-strip → PARENT_CHILD adjudication ═══
# Behind THEME_SUBTHEME_ARM (default OFF). With the arm off (ctx None or
# disabled) every branch below is skipped and the merge passes are
# byte-identical to pre-Phase-2 behavior — pinned by
# tests/test_theme_subtheme_routing.py. Fail-closed everywhere: any
# non-PARENT_CHILD verdict, adjudicator error, or exception falls through to
# today's strip (never a silent coexist).
# Spec: docs/analysis/theme_ecosystem_phase23_design_2026-07-14.md §1.1.


def make_subtheme_route_ctx(
    enabled: bool,
    *,
    sectors_by_ticker: dict[str, str] | None = None,
    adjudicate=None,
    client=None,
    route_cap: int = SUBTHEME_ROUTE_CAP,
) -> dict:
    """Per-RUN Route-A context, shared across both `_merge_overlapping_themes`
    calls so the nightly adjudication budget (T7) is a single counter.
    `adjudicate`/`client` are test seams — production leaves them None and the
    router resolves the real corpus-cleared Arm-B adjudicator lazily."""
    return {
        "enabled": bool(enabled),
        "route_cap": route_cap,
        "routed": 0,               # adjudications consumed this run (any verdict)
        "sectors_by_ticker": sectors_by_ticker or {},
        "adjudicate": adjudicate,  # None → theme_merge_arm.adjudicate_merge_pair
        "client": client,          # None → _get_anthropic_client() on first route
        "routed_children": {},     # child name → parent name (this run) — merge_2 protection
    }


def _subtheme_set_match(a: set, b: set) -> bool:
    """Ticker-set identity for child canonicalization (fork F-2): the same
    sub-theme is re-discovered under a DAILY-CHURNING LLM name, so the child's
    identity is its TICKER SET, not its name. Match = containment of the
    SMALLER set in the larger ≥ SUBTHEME_C_MIN with ≥ MIN_SHARED_FOR_MERGE
    shared members (7/13 fixture: {TENB,RPD,QLYS} vs {TENB,RPD,QLYS,VRNS} →
    3/3 = 1.0 → same child)."""
    if not a or not b:
        return False
    inter = len(a & b)
    if inter < MIN_SHARED_FOR_MERGE:
        return False
    return inter / min(len(a), len(b)) >= SUBTHEME_C_MIN


async def _canonicalize_newborn_into_child(
    i: int, k: int, themes: list[dict], merged_into: dict[int, int],
) -> None:
    """Fold a re-discovered newborn (i) into the EXISTING canonical child (k):
    UPDATE the existing child (ticker union — the child keeps its name and its
    `parent_theme` link) and retire the newborn via the normal merged_into
    mechanism. Never creates a 2nd child for the same ticker set; no LLM call —
    the parent/child relationship was already adjudicated when the child was
    born."""
    newborn_tickers = set(themes[i].get("tickers") or [])
    pre = set(themes[k].get("tickers") or [])
    union = pre | newborn_tickers
    themes[k]["tickers"] = list(union)
    merged_into[i] = k
    logger.info(
        f"[subtheme route] canonicalized re-discovered child: '{themes[i]['name']}' "
        f"folded into existing child '{themes[k]['name']}' ({len(pre)}->{len(union)})"
    )
    await log_audit_event(
        "theme_subtheme_canonicalized",
        summary=(
            f"Route A: re-discovery '{themes[i]['name']}' folded into existing "
            f"child '{themes[k]['name']}' (ticker-set canonicalization)"
        ),
        detail=(
            f"newborn='{themes[i]['name']}' newborn_tickers={sorted(newborn_tickers)} "
            f"child='{themes[k]['name']}' parent='{themes[k].get('parent_theme')}' "
            f"child_size {len(pre)}->{len(union)}"
        ),
    )


def _sole_parent_of(
    i: int,
    themes: list[dict],
    merged_into: dict[int, int],
    protected_names: set[str],
    sub_theme_parents: dict[str, str],
) -> str | None:
    """T5 — the newborn's argmax-containment protected incumbent P: returns P's
    name iff containment(P) ≥ SUBTHEME_C_MIN AND every OTHER protected incumbent
    sits at containment ≤ SUBTHEME_C_MULTI or shares < MIN_SHARED_FOR_MERGE
    members (members spread across two parents ≠ a coherent subset of ONE).
    Existing CHILDREN are excluded from the disqualifier scan: a Route-A child's
    members coexist inside its parent, so counting the child as a competing
    parent would double-count the same overlap and block its own parent (the
    canonicalization path handles re-discoveries of the child itself)."""
    tickers_i = set(themes[i].get("tickers") or [])
    if not tickers_i:
        return None
    candidates: list[tuple[str, float, int]] = []  # (name, containment, |∩|)
    for m in range(len(themes)):
        if m == i or m in merged_into:
            continue
        name_m = themes[m]["name"]
        if name_m not in protected_names:
            continue
        if name_m in sub_theme_parents or themes[m].get("parent_theme"):
            continue  # children are never competing parents
        inter = len(tickers_i & set(themes[m].get("tickers") or []))
        candidates.append((name_m, inter / len(tickers_i), inter))
    if not candidates:
        return None
    candidates.sort(key=lambda c: (-c[1], c[0]))
    best_name, best_c, _ = candidates[0]
    if best_c < SUBTHEME_C_MIN:
        return None
    for name_m, c, inter in candidates[1:]:
        if inter >= MIN_SHARED_FOR_MERGE and c > SUBTHEME_C_MULTI:
            return None  # multi-parent — not a coherent subset of ONE
    return best_name


async def _route_a_subtheme(
    i: int,
    j: int,
    themes: list[dict],
    merged_into: dict[int, int],
    protected_names: set[str],
    sub_theme_parents: dict[str, str],
    ctx: dict,
) -> str | None:
    """Route A trigger + verdict handling, called at the Pass1 protect-strip
    site with a THIS-RUN pair (i, j) where j is protected and the overlap gates
    already fired. Returns:

      "coexist"       — PARENT_CHILD accepted: themes[i] persisted as a child of
                        themes[j] (parent_theme set + sub_theme_parents mutated —
                        the live dict → coexistence + Pass1.5 exemption for the
                        rest of this run). Caller skips the strip for this pair.
      "canonicalized" — themes[i] is a ticker-set re-discovery of an EXISTING
                        child (F-2): folded into it; caller breaks i's pair loop.
      None            — fall through to TODAY'S STRIP (the fail-closed default:
                        trigger not met, cap exhausted, MERGE/DISTINCT/inverted/
                        ERROR verdict, or any exception).

    NEVER raises — an exception audits theme_subtheme_route_error and returns
    None (today's strip)."""
    try:
        name_i = themes[i]["name"]
        name_j = themes[j]["name"]
        tickers_i = set(themes[i].get("tickers") or [])
        tickers_j = set(themes[j].get("tickers") or [])

        # T2 — i must be a THIS-RUN newborn, not an incumbent: leaves all 153
        # historical BOTH_PROTECTED established-pair strips untouched (G2).
        if protected_names and name_i in protected_names:
            return None
        # T3 — no chains: a child is never re-routed (mirrors "never split a
        # sub-theme further").
        if name_i in sub_theme_parents or themes[i].get("parent_theme"):
            return None
        # T6 — newborn member floor.
        if len(tickers_i) < SUBTHEME_MIN_MEMBERS:
            return None

        # ── F-2 ticker-set canonicalization (deterministic, no LLM, no cap) ──
        # Case 1: the protected theme j IS an existing child and the newborn is
        # a set-match → fold i into j.
        if name_j in sub_theme_parents:
            if _subtheme_set_match(tickers_i, tickers_j):
                await _canonicalize_newborn_into_child(i, j, themes, merged_into)
                return "canonicalized"
            return None  # j is a child but not a set-match — today's strip
        # Case 2: j is a potential parent — if an existing child OF j elsewhere
        # in the list is a set-match, fold i into it (handles the pair-order
        # case where (newborn, parent) is processed before (newborn, child)).
        for k in range(len(themes)):
            if k in (i, j) or k in merged_into:
                continue
            if sub_theme_parents.get(themes[k]["name"]) != name_j:
                continue
            if _subtheme_set_match(tickers_i, set(themes[k].get("tickers") or [])):
                await _canonicalize_newborn_into_child(i, k, themes, merged_into)
                return "canonicalized"

        # T4 — containment of the newborn in THIS protected incumbent.
        containment = len(tickers_i & tickers_j) / len(tickers_i)
        if containment < SUBTHEME_C_MIN:
            return None
        # T5 — sole parent, and the pair being processed must BE that parent
        # (a newborn overlapping a second incumbent first falls through to the
        # normal strip for THAT pair).
        sole = _sole_parent_of(i, themes, merged_into, protected_names, sub_theme_parents)
        if sole is None or sole != name_j:
            return None
        # T7 — nightly adjudication budget (shared across both merge calls).
        if ctx.get("routed", 0) >= ctx.get("route_cap", SUBTHEME_ROUTE_CAP):
            return None

        ctx["routed"] = ctx.get("routed", 0) + 1  # every routed call consumes cap
        adjudicate = ctx.get("adjudicate")
        if adjudicate is None:
            adjudicate = adjudicate_merge_pair  # the REAL corpus-cleared Arm-B adjudicator
            if ctx.get("client") is None:
                ctx["client"] = _get_anthropic_client()
        try:
            verdict = await adjudicate(
                themes[j], themes[i],  # parent = theme A, newborn = theme B
                client=ctx.get("client"),
                semaphore=_VALIDATION_SEMAPHORE,
                sectors_by_ticker=ctx.get("sectors_by_ticker") or {},
                log_spend=True,
            )
        except Exception as e:  # adjudicate returns ERROR dicts; belt-and-braces
            logger.warning(
                f"[subtheme route] adjudication raised for '{name_j}' × '{name_i}': {e}"
            )
            verdict = {"verdict": "ERROR", "reason": f"{type(e).__name__}: {e}"[:300]}

        v = verdict.get("verdict")
        scratch = str(verdict.get("analysis_scratchpad") or "")[:400]
        pair_detail = (
            f"parent='{name_j}' newborn='{name_i}' containment={containment:.2f} "
            f"newborn_tickers={sorted(tickers_i)} verdict={v!r} "
            f"reason={str(verdict.get('reason') or '')[:200]!r} scratchpad={scratch!r}"
        )

        if v == "PARENT_CHILD" and verdict.get("child", "B") != "A":
            # The D2 mechanism: members coexist in parent + child (the
            # MAX_THEMES_PER_STOCK=2 "primary + sub-theme" seat).
            themes[i]["parent_theme"] = name_j
            sub_theme_parents[name_i] = name_j
            ctx.setdefault("routed_children", {})[name_i] = name_j
            logger.info(
                f"[subtheme route] PARENT_CHILD: '{name_i}' persisted as child of "
                f"'{name_j}' (containment {containment:.2f}) — strip averted"
            )
            await log_audit_event(
                "theme_subtheme_routed",
                summary=f"Route A: '{name_i}' → child of '{name_j}' (PARENT_CHILD, strip averted)",
                detail=pair_detail,
            )
            return "coexist"
        if v == "PARENT_CHILD":
            # Inverted child claim (incumbent-as-child on a high-containment
            # pair) is a prompt failure — fail-closed, weekly review.
            await log_audit_event(
                "theme_subtheme_route_inverted",
                summary=f"Route A: inverted PARENT_CHILD (child='A') for '{name_i}' — strip as today",
                detail=pair_detail,
            )
            return None
        if v == "MERGE":
            # v2 slice-rule: the newborn is a redundant slice; the strip IS the
            # merge (its members are already inside the parent).
            await log_audit_event(
                "theme_subtheme_route_merge",
                summary=f"Route A: MERGE verdict for '{name_i}' — strip as today",
                detail=pair_detail,
            )
            return None
        if v == "DISTINCT":
            # Fail-closed (fork F-3): high-containment + different-drivers is a
            # contradiction for human eyes, not an auto-coexist.
            await log_audit_event(
                "theme_subtheme_route_distinct",
                summary=f"Route A: DISTINCT verdict for '{name_i}' — strip as today (weekly review)",
                detail=pair_detail,
            )
            return None
        await log_audit_event(
            "theme_subtheme_route_error",
            summary=f"Route A: adjudication error for '{name_i}' — strip as today",
            detail=pair_detail,
        )
        return None
    except Exception as e:
        # The arm must never break the merge pass (0025 pattern) — audit loud,
        # then fall through to today's strip.
        logger.warning(f"[subtheme route] Route A failed — fail-closed to strip: {e}")
        try:
            await log_audit_event(
                "theme_subtheme_route_error",
                summary="Route A: internal error — strip as today",
                detail=f"{type(e).__name__}: {e}"[:500],
            )
        except Exception as audit_err:  # loud-ok: audit-of-the-audit; nothing above can handle it
            logger.warning(f"[subtheme route] error-audit write failed: {audit_err}")
        return None


# #655 (a) (operator ruling 2026-10-05, "yes" 2026-10-09; replay scripts/probes/_655a/replay.py): how
# many members the co-movement test must have JUDGED before "none of them moves with the top theme" is
# evidence rather than silence.
SECTOR_CAP_KEEP_MIN_JUDGED = 3


class _RehomeResult(NamedTuple):
    """What `_admit_rehomed_members` decided: the members admitted into the target, and
    `kept_distinct` — the source provably does not move with the target and the cap keeps it."""
    admitted: list[str]
    kept_distinct: bool = False


def _tape_judged(verdicts: dict[str, dict]) -> int:
    """Members the co-movement tape actually JUDGED (path "tape" — a reject counts; an
    unjudgeable / cooldown / exclusion member does not)."""
    return sum(1 for v in verdicts.values() if v.get("path") == "tape")


def _cooldown_refused(verdicts: dict[str, dict]) -> int:
    """#655 move paths (2026-10-24 review fix): members carrying a live 14-day cooldown FROM THIS
    TARGET (path "cooldown" — `_membership_path` keys the pair on the target's name). A cooldown is a
    refusal on record — the description check refused the move, the target's rescore evicted the
    stock, or the assignment funnel refused it as a new member — so for the keep rule it is a judged
    "does not belong", not an unjudged pair."""
    return sum(1 for v in verdicts.values() if v.get("path") == "cooldown")


def _cap_keep_distinct(judged: int, admitted: list[str], already: list[str]) -> bool:
    """#655 (a) — pure. The replay's keep rule: at least `SECTOR_CAP_KEEP_MIN_JUDGED` members JUDGED,
    NONE admitted, and none already sitting in the target. Since 2026-10-24 `admitted` is what
    survives BOTH tests (tape, then the description check): a theme the tape would move but the
    description check refuses whole is kept as its own theme — it keeps its home instead of being
    glued in and stripped out (the 10-15 apparel shape). `judged` = `_tape_judged` + `_cooldown_refused`
    (the 2026-10-24 review fix, a WIDENING of the 10-09 wording "judged by the tape"): the refusal
    writes a 14-day cooldown on the pair, so on merge 2 of a split night and on every night after,
    the same members reach the cap on the 'cooldown' path and the tape never sees them — counting
    tape verdicts alone dropped the kept theme homeless one pass later (the outcome the 10-21 ruling
    "keeps its current home" forbids). Side effect, declared: a cohort whose members all carry
    cooldowns from a PRIOR rescore eviction by the target is now kept distinct instead of dropped."""
    # His ruling 2026-12-09 ("Yes"): "none admitted" widened to "fewer than half of the judged admitted".
    # On 12-09 'LNG Liquefaction & Export Infrastructure' had 16 tape admits, 15 refused by the description
    # check and ONE admitted: the one mover made it "absorbed", the source retired, and the other 17 members
    # were left with no theme. A theme most of whose judged members do not move now keeps its home.
    return judged >= SECTOR_CAP_KEEP_MIN_JUDGED and not already and 2 * len(admitted) < judged


# ── #655 DIRECTION (his ruling 2026-10-21, "Ok"): a theme is NEVER absorbed into its own sub-theme ──
# The rule, named: "A SUB-THEME SITS UNDER ITS PARENT IN THE SECTOR CAP; THE PARENT HOLDS THE SLOT THE
# FAMILY EARNED." In Pass 2 a theme whose `sub_theme_parents` parent falls in the SAME keyword group
# (a) is processed directly AFTER that parent: a parent listed BELOW its child is pulled UP to the
# child's index (the family competes at its best member's rank and the PARENT takes the slot the child
# would have held — "the parent keeps the group slot"; never the child pushed DOWN to the parent's
# rank, which on review let two unrelated themes take both slots and the whole family be absorbed
# into a peer); (b) holds no cap slot while its parent is kept with a roster (the child rides under
# it — the routing verdict's own picture — whatever its own rank, so a cap-2 group carries its kept
# themes PLUS their sub-themes; before this a child ranked past the cap was absorbed into the group's
# TOP theme, its parent only by coincidence); and (c) is never a capped theme's target — not its own
# parent's, not anyone's. Only when the parent is NOT kept (absorbed, or an empty shell) is the child
# an ordinary theme, judged at the family's rank. Pass 1 already coexists parent/child (both
# directions), Pass 1.5 never absorbs a child and now never absorbs a parent into its child, the
# fail-only fold never dissolves a parent into its own sub-theme (`plan_small_theme_folds`), and Arm B
# refuses parent/child pairs (theme_merge_arm gate 3a) — so every absorption path honours the
# direction. The per-family (biotech) branch is byte-identical: `_cap_parent_in_group` returns None
# for a `PER_FAMILY_CAP` group, so neither the reorder nor the sits-under branch reaches it (it has no
# absorption target — its analogue is a drop, which the ruling did not cover).
#
# THE 10-19 CASE: 'Petroleum Refiners (Independent Refining & Marketing)' (CVI, DINO, MPC, PSX) was
# born and routed PARENT_CHILD under 'Oil & Gas Price Rally…' (containment 1.00) in Pass 1, then
# out-scored its parent in Pass 2's score-ordered slot race (oil_gas, cap 2): the child took slot 1,
# another theme slot 2, and the PARENT was capped and absorbed into its own child (`theme_orphan_sub`
# then logged the parent gone); drillers / E&Ps / tankers followed it in on tape co-movement over the
# next two nights and Wednesday's description check removed 18 of them (`cooldowns_per_day` 36 vs
# median 11, 10-21). Tests: tests/test_655_move_paths.py (the replay, RED on the parent commit).

def _cap_parent_in_group(name: str, group: str, sub_theme_parents: "dict[str, str] | None") -> str | None:
    """PURE. The parent this theme SITS UNDER for the cap: its `sub_theme_parents` parent, when that
    parent's name falls in the same keyword group. A parent in another group (or in none) competes
    in its own group, so its child is an ordinary theme here. Keyed on `sub_theme_parents` alone —
    the dict Pass 1 and 1.5 already read, which Route A mutates live in the same merge call."""
    parent = (sub_theme_parents or {}).get(name)
    if not parent or parent == name:
        return None
    pg = _sector_group(parent)
    if pg is None or pg[0] != group or pg[1] == PER_FAMILY_CAP:
        return None   # per-family (biotech) groups keep pure score order — the branch is untouched
    return parent


def _cap_order_children_after_parents(themes: list[dict], sub_theme_parents: "dict[str, str] | None") -> list[dict]:
    """PURE. Pass 2's processing order: score order (the input), except that a same-group parent
    listed LATER than its sub-theme is pulled UP to the child's index, the child directly after it
    (ancestors first along a chain), so the family competes at its best member's rank and the parent
    takes the slot the child would have held. A child whose parent is absent, in another group or
    already ahead keeps its place. Index-based, not name-based (a re-minted namesake can share a name
    — the 10-07 shape): the FIRST occurrence of the parent's name is the parent. Every theme is
    emitted exactly once — a link cycle cannot lose or duplicate a theme (an emitted index is never
    placed again, and the `visiting` set stops a link cycle from recursing, so the walk terminates)."""
    first_idx: dict[str, int] = {}
    for i, t in enumerate(themes):
        first_idx.setdefault(t["name"], i)
    emitted: set[int] = set()        # indices already placed
    out: list[dict] = []

    def _emit(i: int, anchor: int, visiting: set[int]) -> None:
        # `anchor` = the index the loop is placing: every ancestor listed AFTER it is pulled ahead, so a
        # grandparent ranked between the grandchild and the parent comes first too (2026-10-22 review:
        # comparing against the current node instead left the middle theme ahead of its own parent);
        # `visiting` stops a link cycle from recursing.
        if i in emitted or i in visiting:
            return
        visiting.add(i)
        t = themes[i]
        sg = _sector_group(t["name"])
        parent = _cap_parent_in_group(t["name"], sg[0], sub_theme_parents) if sg else None
        if parent is not None and parent in first_idx and first_idx[parent] > anchor:
            _emit(first_idx[parent], anchor, visiting)   # the later parent (and its later ancestors) first
        if i not in emitted:
            emitted.add(i)
            out.append(t)

    for i in range(len(themes)):
        _emit(i, i, set())
    return out


async def _description_refused_movers(target_name: str, roster: "list[str]", movers: "list[str]", changelog: list,
                                      *, protected, thesis, cooldown_set) -> "set[str]":
    """#655: the ONE description check both move paths (the sector cap's absorb and the small-theme fold) run on the stocks
    they move: the validator in moved-stock mode (`removable` = the movers, so no existing member can be removed), the
    movers it refused returned, and each refusal added to the in-memory cooldown so a later merge the same night does not
    re-check the same pair (the F1 fix). SSoT: docs/architecture/theme_engine.md (#655)."""
    validated = await _validate_theme_membership(
        target_name, roster + movers, changelog, protected=protected, thesis=thesis, removable=set(movers),
    )
    kept = set(validated)
    refused = {tk for tk in movers if tk not in kept}
    if refused and isinstance(cooldown_set, set):
        cooldown_set.update((tk, target_name) for tk in refused)
    return refused


async def _admit_rehomed_members(
    target: dict,
    source: dict,
    group: str,
    comove_ctx: ComoveContext | None,
    changelog: list[dict] | None,
    protected: set[tuple[str, str]] | None,
    cooldown_set: set[tuple[str, str]] | None,
    theme_exclusions: dict[str, set[str]] | None,
) -> _RehomeResult:
    """The membership test for a member the SECTOR CAP would move from `source` into `target`
    (2026-09-25 bug fix — SR/ATO). Returns the members admitted; `target["tickers"]` is NOT
    mutated here (#655: the description check runs in moved-stock mode, so it cannot remove an existing member).

    The 09-24 defect: Pass 2 unioned the whole roster of a theme whose NAME matched a keyword
    group into the group's top theme — no ticker overlap, no verdict, no validator, no audit row.
    Two regulated gas utilities landed in a tanker theme reading 0.105 and 0.2665 against it (bar
    0.35). Every other admission in this engine passes a membership test; this one did not.

    The test: the two hard guards first (an operator exclusion, a live validation cooldown from
    the target — a merge must not bypass either), then the tape (`_comove_verdict`,
    market-adjusted co-movement with the target's CURRENT members at ASSIGN_COMOVE_BAR). **A pair
    the tape cannot judge (no context, no history, thin basket) is NOT moved — fail closed.**
    ⚠ Revised the same night after review (2026-09-25): the first cut sent unjudged pairs to
    `_validate_theme_membership`, which (a) returns its input unchanged on any LLM error, so an
    outage re-created the blind union it was meant to end, and (b) judged and cooled down the
    TARGET's existing members and wrote per-name removal rows under the target's name that the
    #214 mass-eviction check reads as a mass eviction (blocking its name for 30 days). A member
    not moved here is not lost for good: the normal assignment funnel can still admit it on a
    later night, through the full test. With no context at all, nothing moves.

    **Then the description check (#655 move paths, 2026-10-24 — his ruling 2026-10-21 "Yes").**
    Every member the TAPE admits also passes the same description check an ordinary new member
    gets: ONE batched `_validate_theme_membership` call per absorb (the target's roster plus the
    admitted movers, `removable` = the movers — the same function, in its moved-stock mode), never
    a call per stock. A mover the check refuses is NOT moved: it stays with its source, which is
    then kept-distinct / dropped exactly as a tape reject leaves it today, and it carries the
    ordinary 14-day cooldown on the target (added to the run's `cooldown_set` too, so merge 2 and
    the fold do not re-judge the pair tonight). Neither 09-25 objection applies: unjudged pairs
    still never reach the validator, and the fail-open on an LLM error keeps the tape's admits,
    which is tonight's tape-only behaviour, not a blind union; the moved-stock mode refuses only
    the movers and writes no eviction record under the target's name.

    Writes ONE audit row per absorb: `theme_sector_cap_absorbed` (>= 1 member admitted; the
    summary carries the `'source' -> 'target'` pointer the engine-drop retire path reads),
    `theme_sector_cap_kept_distinct` (#655 (a): >= 3 members judged, none passed, none already in
    the target — the result's `kept_distinct` is True and the CALLER keeps the source as its own
    theme; no successor pointer) or
    `theme_sector_cap_not_absorbed` (no member admitted and none already in the target — the
    source was absorbed BY nothing, so it gets no successor). The detail carries every member's verdict, reading and path, so a
    re-homing is a SQL query, not a grep over rotating container logs.
    """
    target_name = target["name"]
    source_name = source["name"]
    existing: list[str] = list(target.get("tickers") or [])
    existing_set = set(existing)
    candidates = [tk for tk in (source.get("tickers") or []) if tk not in existing_set]
    already = [tk for tk in (source.get("tickers") or []) if tk in existing_set]
    excluded = _get_excluded_tickers_for_theme(target_name, theme_exclusions)

    if not candidates:
        # Nothing to judge. Either the source was stripped empty upstream (Pass 1 protect
        # strip — "0 tickers absorbed" in the old log line) → it was absorbed BY nothing, or
        # every member already sits in the target → the target IS its successor.
        if already:
            await log_audit_event(
                "theme_sector_cap_absorbed",
                summary=(f"Pass2: '{source_name}' -> '{target_name}': all {len(already)} member(s) "
                         f"already in the target (sector group '{group}')"),
                detail=json.dumps({"source": source_name, "target": target_name, "group": group,
                                   "already_in_target": already, "admitted": [], "rejected": [],
                                   "members": {}}),
            )
        else:
            await log_audit_event(
                "theme_sector_cap_not_absorbed",
                summary=(f"Pass2: '{source_name}' dropped — empty at the cap, nothing to move into "
                         f"'{target_name}' (sector group '{group}')"),
                detail=json.dumps({"source": source_name, "target": target_name, "group": group,
                                   "already_in_target": [], "admitted": [], "rejected": [],
                                   "members": {}}),
            )
        return _RehomeResult([])

    verdicts: dict[str, dict] = {}
    admitted: list[str] = []
    for tk in candidates:
        path, cv = _membership_path(tk, target_name, existing, comove_ctx, excluded, cooldown_set)
        if path == "tape":
            verdicts[tk] = {"path": "tape", "corr": cv.corr, "overlap": cv.overlap,
                            "basket_n": cv.basket_n, "verdict": "admit" if cv.admit else "reject"}
            if cv.admit:
                admitted.append(tk)
        elif path == "unjudgeable":
            verdicts[tk] = {"path": "unjudgeable", "reason": cv.reason if cv else "no_context",
                            "verdict": "reject"}
        else:   # exclusion / cooldown
            verdicts[tk] = {"path": path, "verdict": "reject"}

    # #655 move paths: the description check on the tape's admits (docstring). ONE call per absorb.
    tape_admitted = list(admitted)
    desc_rejected: list[str] = []
    if admitted:
        refused_set = await _description_refused_movers(
            target_name, existing, admitted, changelog if changelog is not None else [],
            protected=protected, thesis=target.get("description"), cooldown_set=cooldown_set,
        )
        desc_rejected = [tk for tk in admitted if tk in refused_set]
        for tk in admitted:
            refused = tk in refused_set
            verdicts[tk]["description"] = "reject" if refused else "admit"
            if refused:
                verdicts[tk]["verdict"] = "reject"
        admitted = [tk for tk in admitted if tk not in refused_set]

    detail = json.dumps({
        "source": source_name, "target": target_name, "group": group,
        "bar": ASSIGN_COMOVE_BAR, "context": comove_ctx is not None,
        "already_in_target": already, "admitted": admitted,
        "rejected": [tk for tk in candidates if tk not in admitted],
        "tape_admitted": tape_admitted, "description_rejected": desc_rejected,
        "members": verdicts,
    })
    judged_tape, judged_cooldown = _tape_judged(verdicts), _cooldown_refused(verdicts)
    judged_n = judged_tape + judged_cooldown   # a refusal on record counts (`_cap_keep_distinct`)
    if _cap_keep_distinct(judged_n, admitted, already):
        # #655 (a): enough of this theme's members were judged (the tape, or a refusal on record
        # from this target) and not one moves with the group's top theme — the cap's "same sector"
        # premise is a keyword coincidence, so the theme is KEPT (the caller leaves it out of the
        # group's slot count). ONE row per merge pass (two on a split night, when the merge re-runs
        # — count distinct themes), replacing the not_absorbed row; no "'a' -> 'b'" arrow, so no
        # retire path reads it as a successor. Since 2026-10-24 "none admitted" counts the
        # description check, and "judged" counts a cooldown from the target (`_cap_keep_distinct`).
        await log_audit_event(
            THEME_SECTOR_CAP_KEPT_DISTINCT,
            summary=(f"Pass2: '{source_name}' kept distinct from '{target_name}' — {judged_n} of "
                     f"{len(candidates)} member(s) judged, {len(admitted)} admitted, under half (tape passed "
                     f"{len(tape_admitted)}, description check refused {len(desc_rejected)}, "
                     f"on cooldown {judged_cooldown}; sector group '{group}')"),
            detail=json.dumps({
                "source": source_name, "target": target_name, "group": group,
                "judged": judged_n, "judged_tape": judged_tape, "judged_cooldown": judged_cooldown,
                "passed": len(admitted), "not_moved": admitted, "bar": ASSIGN_COMOVE_BAR,
                "tape_admitted": tape_admitted, "description_rejected": desc_rejected,
                "members": verdicts,
            }),
        )
        return _RehomeResult([], kept_distinct=True)
    if admitted or already:
        # A source some of whose members already sit in the target has the target as its
        # successor whether or not any NEW member passed — the same pointer the all-already
        # branch above writes (review 2026-09-25: the two cases used to disagree).
        await log_audit_event(
            "theme_sector_cap_absorbed",
            summary=(f"Pass2: '{source_name}' -> '{target_name}': admitted {len(admitted)} of "
                     f"{len(candidates)} member(s) (sector group '{group}')"),
            detail=detail,
        )
    else:
        await log_audit_event(
            "theme_sector_cap_not_absorbed",
            summary=(f"Pass2: '{source_name}' dropped — 0 of {len(candidates)} member(s) passed the "
                     f"membership test for '{target_name}' (sector group '{group}')"),
            detail=detail,
        )
    return _RehomeResult(admitted)


_SUCCESSOR_RE = re.compile(r"'([^']+)' -> '([^']+)'")
_CAP_REJECTED_RE = re.compile(r"^Pass2: '([^']+)' dropped — 0 of \d+ member\(s\) passed the membership test for '([^']+)'")


def _successor_pointers_from_audit_rows(rows) -> tuple[dict[str, str], dict[str, str]]:
    """Pure. From today's merge-machinery audit rows, (lost theme -> successor) for the retire
    rows the engine-drop path synthesizes, and (lost theme -> the cap target that rejected every
    member) for the retire NOTE. First pointer wins (setdefault). Rows: dicts/records with
    event_type / summary / detail."""
    successor_by_lost: dict[str, str] = {}
    cap_rejected_by_lost: dict[str, str] = {}
    for r in rows:
        et = r["event_type"]
        if et in ("theme_pass1_5_absorption", "theme_sector_cap_absorbed"):
            m = _SUCCESSOR_RE.search(r["summary"] or "")
            if m:
                successor_by_lost.setdefault(m.group(1), m.group(2))
        elif et == "theme_sector_cap_not_absorbed":
            m = _CAP_REJECTED_RE.search(r["summary"] or "")
            if m:
                cap_rejected_by_lost.setdefault(m.group(1), m.group(2))
        elif et == REHOME_MOVED_EVENT:
            # #491 re-homing (2026-10-03): "Rehome: '<home>' -> '<target>' TICKER moved ..." — a home
            # emptied by its members leaving points at where they went. A join row ("TICKER joined
            # '<target>' ...") carries no '->' and is skipped by the regex, never mis-parsed.
            m = _SUCCESSOR_RE.search(r["summary"] or "")
            if m:
                successor_by_lost.setdefault(m.group(1), m.group(2))
        else:  # theme_pass1_protect_strip
            im = re.search(r"i='([^']+)'", r["detail"] or "")
            jm = re.search(r"j='([^']+)'", r["detail"] or "")
            if im and jm:
                successor_by_lost.setdefault(jm.group(1), im.group(1))
    return successor_by_lost, cap_rejected_by_lost


# ── #655 (c): a theme the OPERATOR promotes is not absorbed by Pass 1.5 for its first 3 theme nights ──
# (his ruling 2026-10-17, "go with rec"). Evidence (scripts/probes/_655_churn_1017/q4_named_cases.out):
# his 10-12 promotion 'Capital Markets & Deal-Flow Re-Rating' (PWP, PAX, CBOE) was absorbed by Pass 1.5
# on 10-13 into a theme it shares CBOE with, re-graduated by the nightly step on 10-14, absorbed again
# 10-15; by 10-16 PWP and PAX sat in no theme. Base rate: 4 of 9 operator promotions since 09-01 were
# absorbed by Pass 1.5 within 3 nights.
#
# ⚠ THE AUDIT ROW IS THE ONLY SIGNAL. `mi_themes.source` is 'shadow_promoted' for BOTH his /promotetheme
# and the nightly graduation (`_upsert_promoted_theme` is the one shared write path), so the table cannot
# say whose promotion a row is. `theme_operator_promoted` is written only by `promote_candidate_by_name`.
# That row's summary is "Operator promoted '<name>' (N members)" (+ " — already a live theme, left
# intact" when nothing was written); a noop row COUNTS — the operator asked for the name, and the ruling
# is keyed on the exact name, not on whether the write landed.
#
# NIGHTS ARE ENGINE NIGHTS, NOT CALENDAR DAYS: the window is the 3 distinct `mi_themes.theme_date`s
# (source='live' = the engine's own nightly board; his weekend /promotetheme of ANOTHER theme writes a
# 'shadow_promoted' row on a non-engine date and must not use up this window) STRICTLY AFTER the
# promotion's ET date and STRICTLY BEFORE tonight's (a same-night engine re-run has tonight's rows
# already). A promotion at 18:36 ET on Mon 10-12 lands after that night's run, so night 1 = Tue 10-13,
# night 3 = Thu 10-15, and Fri 10-16 is absorbed as today; a Friday promotion's night 1 is Monday.
# A promotion made BEFORE that day's own run also covers that run (the first run that sees the theme
# must not absorb it), so the window is then 4 runs; a same-evening re-run is covered either way.
OPERATOR_PASS1_5_EXEMPT_NIGHTS = 3
OPERATOR_PROMOTE_LOOKBACK_DAYS = 30   # >= any 3-night window incl. a long weekend + a holiday
# The audit event and the summary shape `promote_candidate_by_name` WRITES and the exemption READS BACK (it keys on
# the theme name inside the summary): one definition each, and the regex is built FROM the format, so a reworded
# summary can no longer silently empty the exemption (tests/test_655c_operator_promoted_exempt.py round-trips them).
_OPERATOR_PROMOTED_EVENT = "theme_operator_promoted"
_OPERATOR_PROMOTED_SUMMARY = "Operator promoted '{name}' ({n} members)"
_OPERATOR_PROMOTED_SUMMARY_RE = re.compile(
    "^" + re.escape(_OPERATOR_PROMOTED_SUMMARY).replace(re.escape("{name}"), "(.+)").replace(re.escape("{n}"), r"\d+"))

# ONE query for the whole run (not per theme, not per merge pass): the recent promotion rows ('promo',
# summary + ET date) UNION the distinct engine-night dates ('night'). The counting is done in
# `_operator_exempt_nights_left` (pure, unit-tested on dates) so the window rule is not buried in SQL.
# $1 = tonight's theme date, $2 = the lookback start.
_OPERATOR_EXEMPT_SQL = f"""
    SELECT 'promo' AS kind, a.summary,
           (a.created_at AT TIME ZONE 'America/New_York')::date AS d
      FROM mi_audit_log a
     WHERE a.event_type = '{_OPERATOR_PROMOTED_EVENT}'
       AND (a.created_at AT TIME ZONE 'America/New_York')::date >= $2
       AND (a.created_at AT TIME ZONE 'America/New_York')::date <= $1
    UNION ALL
    SELECT 'night' AS kind, NULL::text AS summary, t.theme_date AS d
      FROM mi_themes t
     WHERE t.source = 'live' AND t.theme_date >= $2 AND t.theme_date < $1
     GROUP BY t.theme_date
"""


@dataclass
class OperatorExempt:
    """Tonight's exemption set, built ONCE per run by `_load_operator_exempt` and handed to every
    `_merge_overlapping_themes` call (merge 1 and merge 2). `nights_left` maps an exact theme name to
    the number of exempt nights remaining INCLUDING tonight (3 = his first engine night, 1 = his last).
    `logged` is the run's written-set: the exempt audit row is one per theme per run, not one per merge
    pass. `dissolve_logged` is the same for the #727 Arm A exempt row (validation + retro sweep share it)."""
    nights_left: dict[str, int] = field(default_factory=dict)
    logged: set[str] = field(default_factory=set)
    dissolve_logged: set[str] = field(default_factory=set)


async def _log_dissolve_exempt(operator_exempt: "OperatorExempt", name: str, left: int,
                               flagged: list[str], via: str) -> None:
    """#727: ONE `theme_dissolve_operator_exempt` row per theme per run (the validation path and the retro
    sweep can both hold the same pair off in one run). Fail-open: an audit write error never fails the run."""
    if name in operator_exempt.dissolve_logged:
        return
    operator_exempt.dissolve_logged.add(name)
    try:
        await log_audit_event(
            THEME_DISSOLVE_OPERATOR_EXEMPT,
            summary=(f"Arm A: '{name}' not dissolved (operator-promoted, night "
                     f"{OPERATOR_PASS1_5_EXEMPT_NIGHTS - left + 1} of "
                     f"{OPERATOR_PASS1_5_EXEMPT_NIGHTS}); validation flagged {', '.join(flagged)}"),
            detail=f"via={via} flagged={flagged} pair kept intact (#727)",
        )
    except Exception as e:
        logger.warning(f"[#727] dissolve-exempt audit failed for '{name}': {e}")


def _operator_exempt_nights_left(
    promos, night_dates, today: date, window: int = OPERATOR_PASS1_5_EXEMPT_NIGHTS,
) -> dict[str, int]:
    """Pure. `promos`: (summary, promoted_et_date) per `theme_operator_promoted` row. `night_dates`:
    the distinct engine-night dates (`mi_themes.theme_date`, source='live'). Returns
    {exact theme name: exempt nights left INCLUDING tonight} for every promotion still inside
    `window`. Engine nights completed since a promotion = the dates STRICTLY after its ET date and
    STRICTLY before `today`; tonight is the next one. A promotion dated after `today` (a back-dated
    re-run) has not happened yet and exempts nothing. A name promoted twice keeps the LATEST
    promotion (the most nights left — re-promoting renews the window). A summary that does not parse
    is skipped, never guessed at; a name must match EXACTLY."""
    nights = set(night_dates)
    out: dict[str, int] = {}
    for summary, promoted_et in promos:
        m = _OPERATOR_PROMOTED_SUMMARY_RE.match(summary or "")
        if not m or promoted_et > today:
            continue
        left = window - sum(1 for d in nights if promoted_et < d < today)
        if left >= 1:
            out[m.group(1)] = max(out.get(m.group(1), 0), left)
    return out


async def _load_operator_exempt(today: date) -> OperatorExempt:
    """ONE read of the night's exemption set. Fail-open to TODAY's behaviour: any error -> nothing is
    exempt tonight, a `theme_pass1_5_operator_exempt_error` row says so (the nightly never goes down,
    and a silent empty set would read as "nobody promoted anything")."""
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                _OPERATOR_EXEMPT_SQL, today, today - timedelta(days=OPERATOR_PROMOTE_LOOKBACK_DAYS))
        promos = [(r["summary"], r["d"]) for r in rows if r["kind"] == "promo"]
        night_dates = [r["d"] for r in rows if r["kind"] == "night"]
        return OperatorExempt(nights_left=_operator_exempt_nights_left(promos, night_dates, today))
    except Exception as e:
        logger.warning(f"#655 (c) operator Pass 1.5 exemption read failed (nothing exempt tonight): {e}")
        await log_audit_event(
            THEME_PASS1_5_OPERATOR_EXEMPT_ERROR,
            summary="#655 (c): exemption read failed — no operator-promoted theme is exempt from Pass 1.5 tonight",
            detail=str(e)[:500])
        return OperatorExempt()


async def _merge_overlapping_themes(
    themes: list[dict],
    stocks_by_ticker: dict[str, dict],
    protected_names: set[str] | None = None,
    sub_theme_parents: dict[str, str] | None = None,
    subtheme_ctx: dict | None = None,
    comove_ctx: ComoveContext | None = None,
    changelog: list[dict] | None = None,
    protected: set[tuple[str, str]] | None = None,
    cooldown_set: set[tuple[str, str]] | None = None,
    theme_exclusions: dict[str, set[str]] | None = None,
    operator_exempt: OperatorExempt | None = None,
) -> list[dict]:
    """
    Two-pass theme consolidation:
    1. Ticker overlap: merge themes with Jaccard >= 0.6, subset, or 60%+ overlap
    2. Sector cap: limit themes per broad sector (oil/gas, biotech, etc.) to top 2

    protected_names: existing theme names that must not be absorbed by new clusters.
    When a protected theme would be absorbed, the overlapping stocks are stripped from
    the new cluster instead — the existing theme keeps its identity.

    sub_theme_parents: mapping of sub-theme name → parent theme name. A sub-theme is
    allowed to overlap with its parent — never merged back in. #655 direction (2026-10-24):
    a theme is never absorbed into its own sub-theme either — Pass 1.5 skips such a target, and
    in the Pass-2 sector cap a sub-theme sits UNDER its same-group parent (processed after it,
    no slot while the parent is kept, never a target) — the section at `_cap_parent_in_group`.

    subtheme_ctx: ADR 0032 Phase 2 Route A context (make_subtheme_route_ctx).
    None or disabled (THEME_SUBTHEME_ARM off — the default) ⇒ every Route-A
    branch is skipped and this function is byte-identical to pre-Phase-2
    behavior.

    comove_ctx / changelog / protected / cooldown_set / theme_exclusions (2026-09-25): the
    run's membership-test inputs, handed to `_admit_rehomed_members` for every member the
    Pass-2 sector cap would move into a group's top theme. Without a context nothing is moved
    (fail closed). Since 2026-10-24 a tape-admitted member also passes the description check
    (`_validate_theme_membership`, moved-stock mode; `changelog` and `protected` feed it) —
    a member is never moved on a blind union again.

    operator_exempt (#655 (c), 2026-10-17): Pass 1.5 does not absorb a theme whose exact name is in
    `operator_exempt.nights_left` (the operator promoted it within its last 3 theme nights). None
    (every pre-existing caller) = no exemption, byte-identical to before. Pass 1, the sector cap and
    every later step are untouched.
    """
    if len(themes) <= 1:
        return themes

    # Diagnostic snapshot of merge inputs — logged for every merge call so
    # save-time dedup fires can be traced back to the merge state.
    merge_input = [
        {
            "name": t["name"],
            "n": len(t.get("tickers") or []),
            "tickers": sorted(t.get("tickers") or []),
            "score": round(float(t.get("score") or 0), 1),
            "protected": bool(protected_names and t["name"] in protected_names),
        }
        for t in themes
    ]
    logger.info(f"[theme merge input] {json.dumps(merge_input, separators=(',', ':'))}")

    # Sort by score desc, name asc as deterministic tiebreaker. Without the
    # secondary key, ties resolve by Python sort stability against insertion
    # order, which differs run-to-run when DB returns rows in non-deterministic
    # order — caused 5+3 score-tie groups in 24h post-pipeline-diagnostic.
    themes = sorted(themes, key=lambda t: (-(t.get("score") or 0), t.get("name") or ""))

    # --- Pass 1: Ticker overlap merge ---
    merged_into: dict[int, int] = {}

    for i in range(len(themes)):
        if i in merged_into:
            continue
        tickers_i = set(themes[i].get("tickers") or [])
        if not tickers_i:
            continue

        for j in range(i + 1, len(themes)):
            if j in merged_into:
                continue
            tickers_j = set(themes[j].get("tickers") or [])
            if not tickers_j:
                continue

            intersection = tickers_i & tickers_j
            union = tickers_i | tickers_j

            jaccard = len(intersection) / len(union) if union else 0
            is_subset = tickers_j <= tickers_i or tickers_i <= tickers_j
            smaller_size = min(len(tickers_i), len(tickers_j))
            overlap_ratio = len(intersection) / smaller_size if smaller_size else 0

            # Floor on absolute intersection size — overlap_ratio and is_subset both
            # collapse to noise on tiny themes (a 1-ticker theme sharing its 1 ticker
            # is 100% overlap AND a subset, but says nothing about thematic kinship).
            # Mirror of `min_shared` gate in rs-theme-dash/data.py::dedup_themes.
            if len(intersection) < MIN_SHARED_FOR_MERGE:
                continue

            if jaccard >= 0.6 or is_subset or overlap_ratio >= 0.6:
                # Sub-theme coexistence: a sub-theme is allowed to overlap with its parent
                j_is_subtopic_of_i = (
                    sub_theme_parents
                    and sub_theme_parents.get(themes[j]["name"]) == themes[i]["name"]
                )
                # §1.1-D symmetric fix (ADR 0032 Phase 2, fork F-4 — ALWAYS ON,
                # not toggle-gated): when the child out-scores its parent it
                # sorts as i and the parent lands as j; without the reverse
                # check the carve-out never fires and the BOTH_PROTECTED
                # tiebreaker guts the child the night after it is created (G4).
                # Inert until a parent_theme link exists; also protects the
                # ADR-0025 Arm-B PARENT_CHILD children once THEME_MERGE_ARM flips.
                i_is_subtopic_of_j = (
                    sub_theme_parents
                    and sub_theme_parents.get(themes[i]["name"]) == themes[j]["name"]
                )
                if j_is_subtopic_of_i or i_is_subtopic_of_j:
                    continue  # coexistence — never re-absorb a sub-theme into its parent

                j_protected = protected_names and themes[j]["name"] in protected_names
                if j_protected:
                    # ── ADR 0032 Phase 2 Route A hook (behind THEME_SUBTHEME_ARM).
                    # ctx None/disabled ⇒ skipped ⇒ the strip below runs
                    # byte-identically to pre-Phase-2. Fail-closed: any outcome
                    # other than an accepted PARENT_CHILD / canonicalization
                    # returns None and falls through to today's strip.
                    if (
                        subtheme_ctx
                        and subtheme_ctx.get("enabled")
                        and sub_theme_parents is not None
                    ):
                        routed = await _route_a_subtheme(
                            i, j, themes, merged_into, protected_names or set(),
                            sub_theme_parents, subtheme_ctx,
                        )
                        if routed == "coexist":
                            continue  # child persisted alongside its parent — no strip
                        if routed == "canonicalized":
                            break  # newborn folded into the existing child — i is retired
                    # Protected existing theme (j) would be absorbed by new cluster (i).
                    # Default: strip the overlap from i to preserve j's identity.
                    #
                    # BOTH-PROTECTED tiebreaker (2026-05-14 SNDK incident): when
                    # i is ALSO protected, both themes are returning from prior
                    # days and the iteration order shouldn't decide ownership.
                    # The more established theme (larger membership) keeps the
                    # intersection; the smaller one gets stripped.
                    #
                    # SNDK example: AI Memory & Storage (i, 8 tickers, established)
                    # vs Semiconductor Front-End Interconnect & Wafer Processing
                    # Equipment (j, 3 tickers, new-ish). Old behavior stripped i
                    # → SNDK went to the smaller new theme. New behavior: i has
                    # more members → strip from j instead, preserving SanDisk
                    # in AI Memory & Storage.
                    i_protected = bool(protected_names and themes[i]["name"] in protected_names)
                    strip_from = "i"
                    if i_protected and len(tickers_i) >= len(tickers_j):
                        # Both protected, i is the larger/equal theme → strip from j
                        strip_from = "j"

                    if strip_from == "i":
                        pre_size = len(tickers_i)
                        tickers_i = tickers_i - intersection
                        themes[i]["tickers"] = list(tickers_i)
                        post_size = len(tickers_i)
                        stripped_name = themes[i]["name"]
                        kept_name = themes[j]["name"]
                    else:
                        pre_size = len(tickers_j)
                        tickers_j = tickers_j - intersection
                        themes[j]["tickers"] = list(tickers_j)
                        post_size = len(tickers_j)
                        stripped_name = themes[j]["name"]
                        kept_name = themes[i]["name"]

                    logger.info(
                        f"Theme protect: stripped {sorted(intersection)} from "
                        f"'{stripped_name}' to preserve '{kept_name}'"
                        + (f" (BOTH_PROTECTED tiebreaker, kept larger)" if i_protected else "")
                    )
                    await log_audit_event(
                        "theme_pass1_protect_strip",
                        summary=(
                            f"Pass1: stripped {len(intersection)} ticker(s) from "
                            f"'{stripped_name}' (protect '{kept_name}')"
                        ),
                        detail=(
                            f"i='{themes[i]['name']}' i_protected={i_protected} "
                            f"i_size={len(themes[i].get('tickers') or [])} "
                            f"j='{themes[j]['name']}' j_protected=True "
                            f"j_size={len(themes[j].get('tickers') or [])} "
                            f"intersection={sorted(intersection)} "
                            f"stripped='{stripped_name}' {pre_size}->{post_size}"
                            + (" EMPTY_AFTER_STRIP" if post_size == 0 else "")
                            + (" BOTH_PROTECTED" if i_protected else "")
                            + (f" tiebreaker=size_kept_{kept_name}" if i_protected else "")
                        ),
                    )
                else:
                    logger.info(
                        f"Theme merge (overlap): '{themes[j]['name']}' → '{themes[i]['name']}' "
                        f"(Jaccard {jaccard:.2f}, {len(intersection)} shared tickers)"
                    )
                    tickers_i = tickers_i | tickers_j
                    themes[i]["tickers"] = list(tickers_i)
                    merged_into[j] = i

    after_overlap = [t for idx, t in enumerate(themes) if idx not in merged_into]

    # --- Pass 1.5: Small-theme absorption ---
    # A theme with <= 3 stocks where only 0-1 are unique (not in any other theme)
    # is not a distinct theme — absorb into the highest-scoring overlapping theme.
    # Protected existing themes were originally exempt; now allowed to absorb when
    # they're small + non-unique, but only into a higher-scored protected target —
    # this lets two near-duplicate existing themes consolidate (e.g. AI Datacenter
    # Silicon ⊃ Custom AI Silicon) without letting new clusters dissolve established
    # themes.
    from collections import Counter
    ticker_membership = Counter()
    for t in after_overlap:
        for tk in (t.get("tickers") or []):
            ticker_membership[tk] += 1

    absorbed = set()
    for idx, t in enumerate(after_overlap):
        if sub_theme_parents and t["name"] in sub_theme_parents:
            continue  # never absorb a sub-theme in pass 1.5
        tickers = set(t.get("tickers") or [])
        if len(tickers) > 3 or not tickers:
            continue
        unique_count = sum(1 for tk in tickers if ticker_membership[tk] == 1)
        if unique_count > 1:
            continue

        t_protected = bool(protected_names and t["name"] in protected_names)
        t_score = t.get("score", 0)

        # Track skipped candidates so we can audit "would-have-merged-but-for-guard"
        # cases — the strongest signal for diagnosing why two near-duplicate themes
        # survived a merge call.
        skipped_targets: list[tuple[str, str]] = []  # (target_name, reason)

        # Find highest-scoring overlapping theme to absorb into
        for target in after_overlap:
            if target["name"] == t["name"] or target["name"] in absorbed:
                continue
            target_tickers = set(target.get("tickers") or [])
            if not (tickers & target_tickers):
                continue
            # Direction guard: keep the more established theme. Without this,
            # processing order (score desc) absorbs the higher-scored theme
            # into the lower-scored one when it lands as `t` first.
            if target.get("score", 0) < t_score:
                skipped_targets.append((target["name"], f"direction:target_score={target.get('score',0)}<t_score={t_score}"))
                continue
            # #655 direction (his ruling 2026-10-21): a theme is never absorbed into its OWN
            # sub-theme — a child that out-scores a small parent is not its absorber (a child
            # itself is never absorbed here: the `continue` at the top of this loop).
            if sub_theme_parents and sub_theme_parents.get(target["name"]) == t["name"]:
                skipped_targets.append((target["name"], "direction:target_is_own_subtheme"))
                continue
            # When t is an existing protected theme, only dissolve it into
            # another existing protected theme. New clusters must not absorb
            # established themes (the original protection contract).
            if t_protected and not (
                protected_names and target["name"] in protected_names
            ):
                skipped_targets.append((target["name"], "protection:t_protected_target_not"))
                continue
            # #655 (c): an operator-promoted theme inside its first 3 theme nights is NOT absorbed.
            # Sited here, past every guard, so the row names the target that WOULD have taken it —
            # a promoted theme that was not eligible tonight writes nothing (the exemption did not
            # fire). `break` skips the for-else, so no `theme_pass1_5_skip` row either.
            if operator_exempt is not None and t["name"] in operator_exempt.nights_left:
                if t["name"] not in operator_exempt.logged:
                    operator_exempt.logged.add(t["name"])
                    left = operator_exempt.nights_left[t["name"]]
                    k = OPERATOR_PASS1_5_EXEMPT_NIGHTS - left + 1
                    logger.info(
                        f"Theme merge (small-theme absorption): '{t['name']}' EXEMPT — operator-promoted, "
                        f"night {k} of {OPERATOR_PASS1_5_EXEMPT_NIGHTS}; would have joined '{target['name']}'")
                    await log_audit_event(
                        THEME_PASS1_5_OPERATOR_EXEMPT,
                        summary=(f"Pass1.5: '{t['name']}' exempt (operator-promoted, night {k} of "
                                 f"{OPERATOR_PASS1_5_EXEMPT_NIGHTS}); would have joined '{target['name']}'"),
                        detail=(
                            f"t='{t['name']}' would_be_absorber='{target['name']}' "
                            f"night={k} of {OPERATOR_PASS1_5_EXEMPT_NIGHTS} nights_left_after_tonight={left - 1} "
                            f"t_score={t_score} t_protected={t_protected} t_size={len(tickers)} "
                            f"unique_count={unique_count} target_score={target.get('score', 0)}"
                        ),
                    )
                break
            target["tickers"] = list(target_tickers | tickers)
            absorbed.add(t["name"])
            logger.info(
                f"Theme merge (small-theme absorption): '{t['name']}' → '{target['name']}' "
                f"({len(tickers)} stocks, {unique_count} unique"
                f"{', protected' if t_protected else ''})"
            )
            await log_audit_event(
                "theme_pass1_5_absorption",
                summary=f"Pass1.5: '{t['name']}' -> '{target['name']}'",
                detail=(
                    f"t='{t['name']}' t_score={t_score} t_protected={t_protected} "
                    f"t_size={len(tickers)} unique_count={unique_count} "
                    f"target='{target['name']}' target_score={target.get('score', 0)} "
                    f"target_protected={bool(protected_names and target['name'] in protected_names)}"
                ),
            )
            break
        else:
            # No target passed all guards — log if there were rejected candidates
            # (silent "skip" is the failure mode that lets duplicates survive).
            if skipped_targets:
                await log_audit_event(
                    "theme_pass1_5_skip",
                    summary=(
                        f"Pass1.5: '{t['name']}' eligible but no target passed "
                        f"({len(skipped_targets)} candidate(s) skipped)"
                    ),
                    detail=(
                        f"t='{t['name']}' t_score={t_score} t_protected={t_protected} "
                        f"t_size={len(tickers)} unique_count={unique_count}\n"
                        + "\n".join(f"  skip target='{n}' reason={r}" for n, r in skipped_targets)
                    ),
                )

    if absorbed:
        after_overlap = [t for t in after_overlap if t["name"] not in absorbed]

    # --- Pass 2: Sector cap — keep top N per broad sector group ---
    sector_counts: dict[str, int] = {}
    final: list[dict] = []
    # #655 direction (the section header above `_cap_parent_in_group`): a sub-theme sits UNDER its
    # same-group parent — processed after it, holding no slot, never a target.
    under_parent: set[str] = set()   # children kept under a parent this pass (never a top-theme target)

    for t in _cap_order_children_after_parents(after_overlap, sub_theme_parents):  # score order, children after parents
        result = _sector_group(t["name"])
        if result is None:
            final.append(t)
            continue

        group, max_for_group = result

        if max_for_group == PER_FAMILY_CAP:
            # #476 per-family mode (biotech): ONE slot per Stage-A stem family
            # (unstemmed names share one). Convergence needs no code here —
            # Pass 1 merges at containment ≥0.6 with ≥3 shared, which SUBSUMES
            # the replay's 0.8 canonicalization rule, so daily re-cuts have
            # already converged upstream by the time they reach this cap; the
            # historical bug was purely that cap-0 then KILLED the converged
            # survivor. Family-keyed slots also mean this branch never runs the
            # int-cap absorb-into-top below — a biotech theme can never be
            # blind-absorbed across families (the mush guard).
            fam = family_of(t["name"]) or "_unstemmed"
            fam_key = f"{group}:{fam}"
            if sector_counts.get(fam_key, 0) < 1:
                final.append(t)
                sector_counts[fam_key] = 1
            else:
                # slot taken + Pass 1 didn't converge it = a genuinely
                # different cut of the same family — dropping matches the
                # replay's validated semantics; the audit keeps it visible.
                await log_audit_event(
                    "theme_sector_cap_dropped",
                    summary=(f"'{t['name']}' dropped by sector cap "
                             f"(group '{group}', family '{fam}' slot taken)"),
                    detail=f"tickers={','.join(t.get('tickers') or [])}",
                )
            continue

        parent = _cap_parent_in_group(t["name"], group, sub_theme_parents)
        if parent is not None and any(f["name"] == parent and f.get("tickers") for f in final):
            # #655 direction: the parent is kept (a slot, or kept distinct) with a roster -> the
            # child sits under it: no slot of its own, never a target, roster untouched — whatever
            # the child's own rank (a child past the cap is no longer absorbed into the group's
            # top; the section header above `_cap_parent_in_group`). A child whose parent was NOT
            # kept (absorbed / an empty shell) falls through as an ordinary theme, judged at the
            # family's rank against the group's real kept top like any other.
            final.append(t)
            under_parent.add(t["name"])
            logger.info(
                f"Theme merge (sector cap): '{t['name']}' sits under its parent '{parent}' "
                f"(sector group '{group}') — no cap slot, never a target (#655 direction)"
            )
            await log_audit_event(
                THEME_SECTOR_CAP_CHILD_UNDER_PARENT,
                summary=(f"Pass2: '{t['name']}' sits under its parent '{parent}' "
                         f"(sector group '{group}') — no cap slot, never a target"),
                detail=json.dumps({"child": t["name"], "parent": parent, "group": group,
                                   "child_tickers": list(t.get("tickers") or []),
                                   "child_score": t.get("score", 0)}),
            )
            continue

        count = sector_counts.get(group, 0)
        if count < max_for_group:
            final.append(t)
            # #655 (a) bug fix (2026-10-09): an EMPTY roster holds no slot. On 2026-10-07 Pass 1's
            # protect-strip emptied a re-minted namesake of a protected theme and left the shell in
            # the list; it out-scored the group, took a cap slot and became the "top theme", and the
            # real 19-member namesake was capped and tested against an empty basket (19 of 19
            # thin_basket, source == target). The shell is still passed through exactly as before
            # (the downstream empty-roster / below-minimum drop removes it); it just no longer
            # displaces a real theme. A shell that lands PAST the cap is capped as today.
            if t.get("tickers"):
                sector_counts[group] = count + 1
        else:
            # Absorb into the top theme of this sector group (if any kept): the first kept group
            # member that HAS a roster and is not this theme's own name — a capped theme is never
            # its own target, and an empty shell is no basket to be judged against. #655 direction:
            # a child sitting under its parent is never a target, and a theme is never absorbed
            # into its own sub-theme (the ordering already puts a child after its parent; the
            # guard states the rule so no later reordering can break it).
            top_theme = next(
                (f for f in final
                 if f.get("tickers") and f["name"] != t["name"]
                 and f["name"] not in under_parent
                 and (sub_theme_parents or {}).get(f["name"]) != t["name"]
                 and (sg := _sector_group(f["name"])) is not None and sg[0] == group),
                None,
            )
            if top_theme:
                # 2026-09-25 bug fix: the members the cap moves pass the membership test
                # (tape where it can judge, validator otherwise) — never a blind union.
                # Until then this branch was `existing | extra` with no test and no
                # audit row: two gas utilities in a tanker theme (SR 0.105, ATO 0.2665),
                # 470 such absorptions in five months of prod logs (most members stripped
                # again within a day and re-absorbed the next night), and the mass-flag
                # rename then generalised the target's NAME to fit the mush.
                extra = [tk for tk in (t.get("tickers") or [])]
                rehome = await _admit_rehomed_members(
                    top_theme, t, group,
                    comove_ctx=comove_ctx, changelog=changelog, protected=protected,
                    cooldown_set=cooldown_set, theme_exclusions=theme_exclusions,
                )
                admitted = rehome.admitted
                current = list(top_theme.get("tickers") or [])
                top_theme["tickers"] = current + [tk for tk in admitted if tk not in current]
                if rehome.kept_distinct:
                    # #655 (a): kept as its own theme, outside the group's slot count (appended
                    # after the top theme, so it is never a later capped theme's target).
                    final.append(t)
                    logger.info(
                        f"Theme merge (sector cap): '{t['name']}' KEPT distinct from "
                        f"'{top_theme['name']}' (sector group '{group}', {len(extra)} tickers, none "
                        f"co-moves with the top theme)"
                    )
                    continue
                logger.info(
                    f"Theme merge (sector cap): '{t['name']}' → '{top_theme['name']}' "
                    f"(sector group '{group}', {len(admitted)} of {len(extra)} tickers admitted "
                    f"by the membership test)"
                )
            else:
                # cap-0 groups (biotech since 2026-03-20) have NO survivor to
                # absorb into — every group member lands HERE and vanishes.
                # This was a bare silent drop for 4 months; #476 (2026-07-16)
                # traced the elite-biotech orphan churn to exactly this branch
                # (the shadow-promote resurrects the cohort nightly, this kills
                # it again — source alternates shadow_promoted↔live). Pure
                # observability: the drop still happens; it is now visible.
                # log_audit_event never raises (its own contract) — no wrapper.
                await log_audit_event(
                    "theme_sector_cap_dropped",
                    summary=(f"'{t['name']}' dropped by sector cap "
                             f"(group '{group}', cap {max_for_group})"),
                    detail=f"tickers={','.join(t.get('tickers') or [])}",
                )

    return final


async def _enforce_max_themes_per_stock(themes: list[dict]) -> list[dict]:
    """
    Hard cap: a stock can appear in at most MAX_THEMES_PER_STOCK themes.
    Themes must be sorted by score descending (highest-scored = primary).
    Removes stocks from lower-scored themes when they exceed the cap.
    Drops themes that fall below PRUNE_MIN_TICKERS after removals.

    Each strip + drop emits an audit row so post-cap state changes are
    reconstructable from `mi_audit_log` alone.
    """
    from collections import defaultdict

    ticker_assignments: dict[str, list[str]] = defaultdict(list)
    theme_by_name = {t["name"]: t for t in themes}
    pre_sizes = {t["name"]: len(t.get("tickers") or []) for t in themes}

    for t in themes:  # iterate in score order (already sorted)
        for tk in (t.get("tickers") or []):
            ticker_assignments[tk].append(t["name"])

    strip_events: list[tuple[str, str, int, int]] = []  # (ticker, theme, pre, post)
    for tk, assigned_themes in ticker_assignments.items():
        if len(assigned_themes) <= MAX_THEMES_PER_STOCK:
            continue
        # Keep the top N by score (already in score order)
        excess = assigned_themes[MAX_THEMES_PER_STOCK:]
        for theme_name in excess:
            theme = theme_by_name[theme_name]
            pre = len(theme["tickers"])
            theme["tickers"] = [t for t in theme["tickers"] if t != tk]
            post = len(theme["tickers"])
            logger.info(
                f"Theme cap: removed {tk} from '{theme_name}' "
                f"(was in {len(assigned_themes)} themes, keeping top {MAX_THEMES_PER_STOCK})"
            )
            strip_events.append((tk, theme_name, pre, post))

    if strip_events:
        logger.info(f"Theme cap enforced: {len(strip_events)} ticker-theme removals")
        detail = "\n".join(
            f"removed {tk} from '{tn}' size {pre}->{post}"
            + (" EMPTY_AFTER_CAP" if post == 0 else "")
            for tk, tn, pre, post in strip_events
        )
        await log_audit_event(
            "theme_cap_strip",
            summary=f"Cap: {len(strip_events)} ticker-theme removal(s)",
            detail=detail,
        )

    # Drop themes that fell below minimum
    result = []
    drops: list[tuple[str, int, int]] = []  # (name, pre_size, post_size)
    for t in themes:
        tickers = t.get("tickers") or []
        if len(tickers) >= PRUNE_MIN_TICKERS:
            result.append(t)
        else:
            drops.append((t["name"], pre_sizes.get(t["name"], 0), len(tickers)))
            logger.info(f"Theme '{t['name']}' dropped: only {len(tickers)} ticker(s) after cap enforcement")
    if drops:
        detail = "\n".join(
            f"dropped '{n}' size {pre}->{post}" for n, pre, post in drops
        )
        await log_audit_event(
            "theme_cap_drop",
            summary=f"Cap: {len(drops)} theme(s) dropped below PRUNE_MIN_TICKERS={PRUNE_MIN_TICKERS}",
            detail=detail,
        )
    return result


async def _retro_sweep_flagged_pairs(
    updated_themes: list[dict],
    changelog: list[dict],
    operator_exempt: "OperatorExempt | None" = None,
) -> list[dict]:
    """ADR 0025 Arm A retro-sweep (#274) — behind THEME_MERGE_ARM, nightly.

    Dissolve any active 2-member theme where a member carries a LIVE validation
    cooldown FROM THAT SAME THEME: validation already adjudicated the member OUT
    of this exact theme (the evidence), but the min-survivor guard kept the pair
    alive — the 2-member-immortality loop the evidence pack found (7 themes).
    Fires only on validation evidence, never a bare member count.

    Mechanics: the flagged member's 14d (ticker, theme) cooldown is refreshed so
    the pair can't instantly re-form; the SURVIVOR gets no cooldown (it did
    nothing wrong — released to the discovery pools next run). Dissolved themes
    drop from emission → the engine-drop path synthesizes their Retired rows
    (theme_auto_retired, parent_theme=NULL). Fail-open: any error leaves the
    themes untouched.
    """
    if not merge_arm_enabled():
        return updated_themes
    try:
        cooldown_pairs = await get_cooldown_set()
    except Exception as e:
        logger.warning(f"[Arm A sweep] cooldown fetch failed — sweep skipped: {e}")
        return updated_themes
    dissolved: set[str] = set()
    for t in updated_themes:
        tks = list(t.get("tickers") or [])
        if len(tks) != 2:
            continue
        flagged = [tk for tk in tks if (tk, t["name"]) in cooldown_pairs]
        if not flagged:
            continue
        _left = (operator_exempt.nights_left.get(t["name"])
                 if operator_exempt is not None else None)
        if _left:
            # #727: his promotion inside its 3-night window is not dissolved, no cooldown refresh
            await _log_dissolve_exempt(operator_exempt, t["name"], _left, flagged, "retro_sweep")
            continue
        survivors = [tk for tk in tks if tk not in flagged]
        try:
            for tk in flagged:
                await add_validation_cooldown(
                    tk, t["name"],
                    reason="ADR 0025 Arm A retro-sweep — flagged-pair theme dissolved",
                )
            await log_audit_event(
                "theme_dissolved_flagged_pair",
                summary=(f"Arm A retro-sweep dissolve: '{t['name']}' — member(s) "
                         f"{', '.join(flagged)} carry a live validation cooldown from this theme"),
                detail=(f"via=retro_sweep flagged={flagged} survivors={survivors} "
                        f"(survivor released, no cooldown — ADR 0025 Arm A)"),
            )
        except Exception as e:
            logger.warning(f"[Arm A sweep] dissolve bookkeeping failed for '{t['name']}' — kept: {e}")
            continue
        changelog.append({
            "type": "theme_dissolved_flagged_pair",
            "theme": t["name"],
            "flagged": flagged,
            "survivors": survivors,
            "via": "retro_sweep",
        })
        dissolved.add(t["name"])
    if dissolved:
        logger.info(f"[Arm A sweep] dissolved {len(dissolved)} flagged-pair theme(s): {sorted(dissolved)}")
        updated_themes = [t for t in updated_themes if t["name"] not in dissolved]
    return updated_themes


# ═══════════════════════════════════════════════════════════════════════════════════════════
# #655 RULE B — a WEAK-Fading theme under 3 members retires the night it is weak (2026-10-04,
# operator ruling "aligned": rule 1 YES, rule 2 WAIT, bug E fix).
#
# THE RULE. A theme whose emitted row tonight is weak-Fading — stage 'Fading' AND rs_avg None,
# the shape ONLY `_rescore_existing_theme`'s weak branch writes (fewer than THEME_COVERAGE_MIN
# strong members and not an elite pair; the scored path always writes a numeric rs_avg, even
# when it shows Fading for display) — with fewer than SMALL_FADING_RETIRE_MIN_MEMBERS (3)
# members is RETIRED tonight instead of after FADING_RETIRE_AFTER (5) weak nights. Themes with
# >= 3 members keep the 5-night grace unchanged. A Fading row WITH rs_avg (a healthy pair the
# score-delta or hysteresis shows Fading — 'Cruise & Expedition Travel Operators', RS 81) is the
# #368 guard's case and is NEVER touched.
#
# ONE-NIGHT WAIT (operator ruling 2026-10-05, after the first live night). The rule retired 20
# themes on Mon 10-05; 10 of them had >= 3 members the night BEFORE and were emptied that same
# night ('US Regional Bank Laggards Rate-Curve Basket' 9 -> 2, 'Legacy Telecom & Pay-TV…' 3 -> 2
# after a wrong validator removal) — they got no night to recover. So a theme is retired by this
# rule only if it was ALREADY under 3 members on its PREVIOUS persisted night (its latest
# mi_themes row before tonight's theme_date, any stage): `prior_member_counts`, read off the
# `existing` snapshot Step 1 already loads — no extra DB read. NO previous row (or only a row dated
# tonight, a same-day "rerun theme engine") -> NOT retired tonight. A theme this spares is
# retired the next night if it is still under 3 (its row tonight is then the previous night). NOT
# changed: a theme emptied to 0 or 1 member is still dropped the same night by Step 4's cap
# (PRUNE_MIN_TICKERS = 2, older than this rule) — the wait only reaches the 3+ -> 2 shape.
#
# WHY. #655's signed G4 bar (theme_correctness: themes under 3 members <= 10% of the board)
# failed 18 of 19 rebuilt nights 2026-09-08..10-02; replaying this rule over the same nights
# passes 19/19 (study `655_study/verify_b.txt`, 2026-10-04). Cost, measured: 579 weak-small
# rows in 60 days (~13.8 a night); 48 regrew into a theme (8.3% of shell-nights), 12 of them
# after exactly ONE shell night — those 12 restart under a new name instead of resuming.
#
# SITING. The stage decision runs in Step 1 (`_rescore_existing_theme`, BEFORE the pools are
# built), so this is a SEPARATE pass right AFTER Step 2a.5 (#491 re-homing) and before Step
# 2b: re-homing moves members OUT of a weak home first and only what it could not place is
# retired, so #491's pre-registered checks read its moves. Mechanics are the 5-night path's:
# the theme is dropped from `updated_themes`, the engine-drop block synthesizes its Retired
# tombstone (`theme_auto_retired`, tickers []) and the `theme_retired` changelog line it
# appends here (`via: small_fading`, tickers = the members AT retirement) feeds the nightly
# message, the funnel count and the `theme_retired` audit row exactly as a 5-night retirement
# does. TOMBSTONE LINEAGE (review fix 2026-10-04): because this pass runs AFTER re-homing, a
# `theme_member_rehomed` "'<home>' -> '<target>'" row for ONE member leaving must NOT become
# the tombstone's successor — the members still in the theme were released, not absorbed. The
# engine-drop block reads the `via: small_fading` lines and writes parent_theme NULL plus a
# "#655 rule B" note with tonight's count; the re-homing target is kept as successor ONLY when
# re-homing emptied the home to 0 members (#491's designed pointer, identical to what the Step 4
# cap drop writes for that theme with this toggle OFF). TWO differences from the 5-night path,
# stated: (1) `covered_tickers` and the pools were built at Step 2, so the members are released
# to assignment/discovery NEXT run, not tonight (the Step 1.5 retro-sweep accepts the same lag);
# (2) a released name is OUTSIDE the #491 leave feeder (it reaches covered names only) — it
# returns through discovery, so #491's P2 can pass on a judged "stay" while the name sits in no
# theme for one night, and a re-discovered crypto/AI name can meet P3 (name inheritance).
#
# TOGGLE `theme_small_fading_retire` (mi_safeguard_state / env THEME_SMALL_FADING_RETIRE_ENABLED),
# DEFAULT ON (operator standing rule: themes / detectors = no money -> ship full). OFF = the
# pass retires nothing: byte-identical engine. Read only on a night with a candidate. Revert,
# no redeploy:
#     INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at)
#     VALUES ('theme_small_fading_retire', 'global', 'off', NOW(), NOW())
#     ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW();
# ═══════════════════════════════════════════════════════════════════════════════════════════
SMALL_FADING_RETIRE_TOGGLE: tuple[str, str] = (
    "theme_small_fading_retire", "THEME_SMALL_FADING_RETIRE_ENABLED")
# = theme_correctness.G4's "under 3 members" (the operator-signed shape bar, 2026-09-27). A
# literal because tests/test_theme_small_fading_retire.py pins it to THEME_COVERAGE_MIN and to
# G4's wording (theme_correctness never imports this module, so the pin is the only link).
SMALL_FADING_RETIRE_MIN_MEMBERS = 3


async def _read_small_fading_retire_toggle() -> bool:
    """The reversion toggle, DEFAULT ON (operator 2026-10-04, "aligned"). DB row > env >
    default; a DB error -> env/default (a grade-quality toggle, not capital). Literal strings
    on purpose: scripts/live_rules.py discovers runtime toggles by regex over
    `get_runtime_toggle("<name>", "<ENV>")`."""
    from agents.market_intelligence.db import get_runtime_toggle
    return bool(await get_runtime_toggle("theme_small_fading_retire",
                                         "THEME_SMALL_FADING_RETIRE_ENABLED", default=True))


def _prior_member_counts(existing: list[dict], today: date) -> dict[str, int]:
    """PURE: theme name -> member count on its PREVIOUS persisted night, off the `existing`
    snapshot (`get_active_themes`: latest row per name). Only rows dated BEFORE `today` count: on a
    same-day "rerun theme engine" the latest row is tonight's own first pass, not last night's, so
    it is left out and the theme reads as having no previous row (-> kept, the wait's default)."""
    counts: dict[str, int] = {}
    for t in existing:
        td = t.get("theme_date")
        if type(td) is date and td < today:
            counts[t["name"]] = len(t.get("tickers") or [])
    return counts


def _is_weak_fading_shape(theme: dict) -> bool:
    """PURE: tonight's emitted row is the weak branch's (stage 'Fading' AND rs_avg None — a
    numeric rs_avg is the scored path, never retired here) with fewer than
    SMALL_FADING_RETIRE_MIN_MEMBERS members."""
    return (theme.get("stage") == "Fading"
            and theme.get("rs_avg") is None
            and len(theme.get("tickers") or []) < SMALL_FADING_RETIRE_MIN_MEMBERS)


def _waited_a_night(prior_members: int | None) -> bool:
    """PURE: the one-night wait (section header above) — under SMALL_FADING_RETIRE_MIN_MEMBERS on
    the previous persisted night; None (no previous row) never qualifies."""
    return prior_members is not None and prior_members < SMALL_FADING_RETIRE_MIN_MEMBERS


def _is_weak_fading_small(theme: dict, prior_members: int | None) -> bool:
    """PURE: retire-tonight test = `_is_weak_fading_shape` AND `_waited_a_night`."""
    return _is_weak_fading_shape(theme) and _waited_a_night(prior_members)


async def _retire_small_fading_themes(
    updated_themes: list[dict],
    changelog: list[dict],
    prior_member_counts: dict[str, int],
) -> list[dict]:
    """#655 rule B (section header above). Returns `updated_themes` minus the weak-Fading
    themes under 3 members that passed the one-night wait (`prior_member_counts`, from
    `_prior_member_counts`); each retirement writes ONE `theme_retired_small_fading` audit row and
    ONE `theme_retired` changelog line (the 5-night path's own line — the Step 1 loop that writes it
    already ran), then takes the engine-drop path like any 5-night retirement. A theme RENAMED this
    run (`renamed_from` set) is skipped for one night: its old name is already tombstoned with the
    new name as successor. Toggle OFF, or no candidate -> the list is returned untouched (no toggle
    read without a candidate)."""
    candidates: list[tuple[dict, int]] = []
    held: list[str] = []
    for t in updated_themes:
        if not _is_weak_fading_shape(t) or t.get("renamed_from"):
            continue
        prior = prior_member_counts.get(t["name"])
        if _waited_a_night(prior):
            candidates.append((t, prior))
        else:
            held.append(f"'{t['name']}' {'no prior row' if prior is None else prior}"
                        f" -> {len(t.get('tickers') or [])}")
    if held:
        logger.info(f"Small-Fading retire (#655 B): {len(held)} weak-Fading theme(s) under "
                    f"{SMALL_FADING_RETIRE_MIN_MEMBERS} members kept tonight — not under "
                    f"{SMALL_FADING_RETIRE_MIN_MEMBERS} the night before (one-night wait): "
                    + ", ".join(held))
    if not candidates:
        return updated_themes
    if not await _read_small_fading_retire_toggle():
        logger.info(f"Small-Fading retire (#655 B): toggle OFF — {len(candidates)} weak-Fading "
                    f"theme(s) under {SMALL_FADING_RETIRE_MIN_MEMBERS} members keep the "
                    f"{FADING_RETIRE_AFTER}-night grace tonight")
        return updated_themes
    retired: set[str] = set()
    for t, prior in candidates:
        tickers = list(t.get("tickers") or [])
        n = len(tickers)
        try:
            await log_audit_event(
                THEME_RETIRED_SMALL_FADING,
                summary=(f"{t['name']}: retired — weak Fading at {n} members "
                         f"(< {SMALL_FADING_RETIRE_MIN_MEMBERS}), #655"),
                detail=json.dumps({
                    "theme": t["name"], "members": n, "tickers": tickers,
                    "prior_members": prior,
                    "rule": "weak-Fading (rs_avg None) under 3 members, and already under 3 the "
                            "night before (one-night wait), retires tonight, not after "
                            f"{FADING_RETIRE_AFTER} nights",
                    "score": t.get("score"),
                }, default=str),
            )
        except Exception as e:  # loud-ok: the audit row IS the live check's evidence — a theme whose row cannot be written is KEPT tonight (old behaviour for it), logged
            logger.warning(f"Small-Fading retire (#655 B): audit row failed for '{t['name']}' — "
                           f"kept tonight: {type(e).__name__}: {e}")
            continue
        changelog.append({"type": "theme_retired", "theme": t["name"], "tickers": tickers,
                          "via": "small_fading"})
        logger.info(f"Theme '{t['name']}' retired — weak Fading at {n} members "
                    f"(< {SMALL_FADING_RETIRE_MIN_MEMBERS}), #655 rule B")
        retired.add(t["name"])
    return [t for t in updated_themes if t["name"] not in retired]


def _synthetic_retired_row(name: str, today: date, successor: str | None, note: str) -> dict:
    """Retired-row shape for themes removed outside the lifecycle (mirrors the
    engine-drop retire_rows in run_theme_engine — keep the two in lockstep)."""
    return {
        "theme_date": today,
        "name": name,
        "stage": "Retired",
        "score": 0.0,
        "rs_avg": None,
        "description": note,
        "tickers": [],
        "parent_theme": successor,
        "pct_above_20sma": None,
    }


# ═══════════════════════════════════════════════════════════════════════════════════════════
# #655 FAIL-ONLY FOLD OF SMALL THEMES (2026-10-10, operator "ok" — option (iii) with #505's
# minimum, docs/analysis/655_scope_small_themes_churn_2026-10-10.md incl. its verifier corrections).
#
# THE RULE. A theme with 2-3 members that FAILS G3 tonight (theme_correctness.compute_g3: its
# cohesion does not beat a size-matched random basket's p95) is dissolved. Its members are tested
# against every OTHER live theme in the SAME ecosystem (mi_theme_ecosystems e_code, never
# E-UNASSIGNED) that has >= 4 members, >= 3 of them with price history; any stage. A member passes
# a candidate home when it already sits in it, or co-moves with the home's basket at
# >= ASSIGN_COMOVE_BAR (the membership test `_admit_rehomed_members` uses, `_comove_verdict`), and
# is not barred from the home by an operator exclusion or a live validation cooldown (the two hard
# guards every admission honours). A home qualifies when at least HALF the members pass — for a
# 2-member theme that is ONE of the two — and it clears #505's minimum (shares a member, or
# industry overlap >= PARENT_PASS_MIN_INDUSTRY_OVERLAP). Among qualifying homes the CLOSEST wins,
# by #505's closeness key (-shared members, -industry overlap, -word similarity, -size, name;
# `_closeness_rank`, the ONE definition the parent pass ranks by too) — never the biggest by
# default. Passing members move into the home; the rest are RELEASED (they leave this theme and
# come back through assignment/discovery like any uncovered name). No qualifying home -> the
# theme is left as it is tonight. Themes with >= 4 members never fold;
# a 2-3-member theme that PASSES G3 (or cannot be judged) is never touched.
#
# Every decision is taken against the board as it stood BEFORE any fold tonight (the replay's
# per-night shape — `scripts/probes/_655_scope/a4_fold.py --min505`): two small themes folding
# into one home are each judged against the home's pre-fold members.
#
# SITING (run_theme_engine Step 4d): right after Arm B (Step 4c), before the engine-drop retire
# block. Membership is final there — merge passes, the sector cap, splits and Arm B have all run
# (Arm B gets first call on its pairs) — so G3 is computed on the board the 17:30 correctness
# check will read, minus what the shadow-promote lane adds after the engine. A folded INCUMBENT
# gets its own Retired row here (`parent_theme` = the home), so the engine-drop block never
# double-retires it (Arm B's contract); a theme born tonight that folds gets no row (it never
# existed). Before #505's parent pass (a folded theme is on neither side of it; a home's new
# members count) and before `_restore_sub_theme_links` (an orphaned child is cleared).
#
# G3 INSIDE THE ENGINE. `compute_g3` draws its controls from the WHOLE scored universe
# (mi_stock_scores at its latest date <= tonight, ~2,400 names), so the engine's assignment-pool
# price context (a few hundred strength-selected names) cannot serve it — controls drawn from
# leaders co-move more and would fail far more small themes than the replay. The fold therefore
# makes ONE more read through the engine's own loader (`_build_comove_context`, the raising core
# of `_load_comove_context`: same date, same strictly-before-tonight sessions) over that universe
# plus the board — the read the 17:30 check already pays; the scored universe itself comes from
# `theme_correctness.load_scored_universe`, the check's own loader — and uses that one context for
# both G3 and the members' membership test. The other membership-test sites keep their own
# context untouched; if this read fails only the fold skips.
# G3 runs over the live board sorted by name (get_active_themes' order); each verdict is the
# engine's own draw, not the 17:30 row's — a theme sitting right at its p95 can read differently.
#
# NOT IN THE REPLAY (each can only reduce folds): the two hard guards above; a theme holding an
# operator-protected member (`get_operator_protected_set`) is never folded, and with no readable
# protected set nothing folds tonight; a theme renamed this run is skipped for a night (rule B's
# idiom); a theme born tonight has no ecosystem row until after save, so it is judged next night
# unless its name was already mapped.
#
# TOGGLE `theme_small_fold` (mi_safeguard_state / env THEME_SMALL_FOLD_ENABLED), DEFAULT ON —
# rule B's convention (operator standing rule: themes = no money -> ship full). Read only on a
# night with a 2-3-member theme. OFF = nothing folds, no extra read: byte-identical engine.
#     INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at)
#     VALUES ('theme_small_fold', 'global', 'off', NOW(), NOW())
#     ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW();
# Audit: ONE `theme_small_folded` row per fold (theme, home, moved, released, the theme's G3),
# ONE `theme_small_fold_ran` row per night with a small theme (the counts — what tells a quiet
# night from a pass that never ran), `theme_small_fold_error` when the pass raises (nothing folds).
# ═══════════════════════════════════════════════════════════════════════════════════════════
SMALL_FOLD_TOGGLE: tuple[str, str] = ("theme_small_fold", "THEME_SMALL_FOLD_ENABLED")
SMALL_FOLD_MIN_MEMBERS = 2        # the population: themes of 2-3 members (#655 scope Q-A — 144 of
SMALL_FOLD_MAX_MEMBERS = 3        # the 152 G3 fails over 10 nights were 2-3-member themes)
SMALL_FOLD_HOME_MIN_MEMBERS = 4   # a home holds >= 4 members ...
SMALL_FOLD_HOME_MIN_HISTORY = mac.BELONGING_MIN_BASKET_MEMBERS   # ... >= 3 of them with price history (the membership test's own basket minimum)


def _is_small_fold_candidate(theme: dict) -> bool:
    """The fold's population: a theme of SMALL_FOLD_MIN_MEMBERS..SMALL_FOLD_MAX_MEMBERS members.
    ONE test for the runner (does tonight need the toggle read?) and the planner (what folds)."""
    return SMALL_FOLD_MIN_MEMBERS <= len(theme.get("tickers") or []) <= SMALL_FOLD_MAX_MEMBERS


async def _read_small_fold_toggle() -> bool:
    """The reversion toggle, DEFAULT ON (operator 2026-10-10, "ok"). DB row > env > default; a DB
    error -> env/default (a grade-quality toggle, not capital). Literal strings on purpose:
    scripts/live_rules.py discovers runtime toggles by regex over `get_runtime_toggle("<name>", "<ENV>")`."""
    from agents.market_intelligence.db import get_runtime_toggle
    return bool(await get_runtime_toggle("theme_small_fold", "THEME_SMALL_FOLD_ENABLED", default=True))


@dataclass
class SmallFold:
    """One fold decision (pure output of `plan_small_theme_folds`)."""
    theme: str
    home: str
    e_code: str
    members: list[str]
    moved: list[str]              # passed AND not already in the home -> appended to the home
    already_in_home: list[str]    # passed by already sitting in the home
    released: list[str]           # did not pass -> leave the theme, go back to the pool
    verdicts: dict[str, dict]
    shared: int
    industry_overlap: float
    word_similarity: float
    home_members: int
    description_refused: list[str] = field(default_factory=list)   # #655 move paths: movers the description check refused (now in `released`)


def _small_fold_need(n_members: int) -> int:
    """The fold's own bar, one definition: at least half the members pass — 1 of 2, 2 of 3."""
    return (n_members + 1) // 2


def _small_fold_member_verdict(tk: str, home: dict, ctx: "ComoveContext",
                               excluded: set[str], cooldown_set) -> dict:
    """PURE: one member against one candidate home. Already a member -> pass, untested (the
    replay's rule). Otherwise the two hard guards, then the tape; an unjudgeable pair never passes."""
    home_tk = list(home.get("tickers") or [])
    if tk in home_tk:
        return {"path": "already_in_home", "pass": True}
    path, cv = _membership_path(tk, home["name"], home_tk, ctx, excluded, cooldown_set)
    if path == "tape":
        return {"path": "tape", "corr": cv.corr, "basket_n": cv.basket_n, "pass": bool(cv.admit)}
    if path == "unjudgeable":
        return {"path": "unjudgeable", "reason": cv.reason if cv else "no_context", "pass": False}
    return {"path": path, "pass": False}   # exclusion / cooldown


def plan_small_theme_folds(
    board: list[dict],
    g3_fail: "set[str] | frozenset",
    ctx: "ComoveContext",
    usable: "set[str] | frozenset",
    eco_map: dict[str, str],
    industry_by_ticker: dict[str, str],
    *,
    theme_exclusions: "dict[str, set[str]] | None" = None,
    cooldown_set: "set[tuple[str, str]] | None" = None,
    protected: "set[tuple[str, str]] | frozenset" = frozenset(),
    skip_names: "set[str] | frozenset" = frozenset(),
    sub_theme_parents: "dict[str, str] | None" = None,
) -> tuple[list[SmallFold], dict[str, int]]:
    """PURE, deterministic, no DB: the #655 fail-only fold decision (section header above), ported
    from `scripts/probes/_655_scope/a4_fold.py` (`--min505`, scope 'fail', mode 'majority').
    `board` = tonight's live themes (non-Retired, with members) in a fixed order; `g3_fail` = the
    names whose G3 verdict tonight is a FAIL (an unjudgeable theme is not in it); `usable` = tickers
    with a real price reading (theme_correctness.usable_set). Every decision reads the PRE-fold
    board. Returns (folds, counts) — counts by outcome over the 2-3-member population.

    sub_theme_parents (#655 direction, 2026-10-24 review fix): the night's sub-theme links (child
    name -> parent name). A theme is NEVER dissolved into its own sub-theme — the fold is a move path
    too, and a child holding the parent's members ranks FIRST by shared members. Keyed on this dict,
    not on the child's `parent_theme` (a prior-night child does not carry it mid-pipeline, #471).
    A theme whose only homes are its own sub-themes counts under `no_home_own_subtheme`; the other
    direction (a child folding into its parent) stays allowed — the ruling's "folds into it"."""
    from agents.market_intelligence.theme_ecosystems import E_UNASSIGNED  # cycle: function-level
    counts = {"small": 0, "g3_fail": 0, "folded": 0, "skipped_renamed": 0,
              "skipped_protected": 0, "no_ecosystem": 0, "no_home": 0, "no_home_own_subtheme": 0,
              "members_fail_test": 0}
    links = sub_theme_parents or {}
    folds: list[SmallFold] = []
    for s in board:
        if not _is_small_fold_candidate(s):
            continue
        s_tk = list(s["tickers"])
        counts["small"] += 1
        if s["name"] not in g3_fail:
            continue
        counts["g3_fail"] += 1
        if s["name"] in skip_names:
            counts["skipped_renamed"] += 1
            continue
        if protected and any((tk, s["name"]) in protected for tk in s_tk):
            counts["skipped_protected"] += 1
            continue
        code = eco_map.get(s["name"])
        if not code or code == E_UNASSIGNED:
            counts["no_ecosystem"] += 1
            continue
        homes = [h for h in board
                 if h["name"] != s["name"] and eco_map.get(h["name"]) == code
                 and len(h.get("tickers") or []) >= SMALL_FOLD_HOME_MIN_MEMBERS
                 and sum(1 for m in h["tickers"] if m in usable) >= SMALL_FOLD_HOME_MIN_HISTORY]
        own_children = any(links.get(h["name"]) == s["name"] for h in homes)
        homes = [h for h in homes if links.get(h["name"]) != s["name"]]   # #655 direction (docstring)
        if not homes:
            counts["no_home_own_subtheme" if own_children else "no_home"] += 1
            continue
        need = _small_fold_need(len(s_tk))   # at least half: 1 of 2, 2 of 3
        best = None
        for h in homes:
            excluded = _get_excluded_tickers_for_theme(h["name"], theme_exclusions)
            verdicts = {tk: _small_fold_member_verdict(tk, h, ctx, excluded, cooldown_set) for tk in s_tk}
            passed = [tk for tk in s_tk if verdicts[tk]["pass"]]
            if len(passed) < need:
                continue
            shared = len(set(s_tk) & set(h["tickers"]))
            picked = _closeness_rank(s, h, industry_by_ticker, shared)
            if picked is None:
                continue  # #505's minimum (his 10-09 yes): nothing shared, industries do not line up
            key, ind, wsim = picked
            if best is None or key < best[0]:
                best = (key, h, passed, verdicts, shared, ind, wsim)
        if best is None:
            counts["members_fail_test"] += 1
            continue
        _, h, passed, verdicts, shared, ind, wsim = best
        home_set = set(h["tickers"])
        folds.append(SmallFold(
            theme=s["name"], home=h["name"], e_code=code, members=s_tk,
            moved=[tk for tk in passed if tk not in home_set],
            already_in_home=[tk for tk in passed if tk in home_set],
            released=[tk for tk in s_tk if tk not in passed],
            verdicts=verdicts, shared=shared, industry_overlap=ind, word_similarity=wsim,
            home_members=len(h["tickers"]),
        ))
        counts["folded"] += 1
    return folds, counts


async def _apply_fold_description_check(
    folds: list[SmallFold],
    by_name: dict[str, dict],
    changelog: list[dict],
    protected: "set[tuple[str, str]] | None",
    cooldown_set: "set[tuple[str, str]] | None",
) -> tuple[list[SmallFold], dict[str, int]]:
    """#655 move paths (his ruling 2026-10-20, "yes"): every stock the fold would MOVE first passes
    the same description check an ordinary new member gets — `_validate_theme_membership` in its
    moved-stock mode, ONE batched call per HOME (the home's roster plus every mover bound for it
    tonight, `removable` = those movers), never a call per stock or per fold. A mover the check
    refuses is RELEASED instead of moved (it goes back to the pool exactly as a tape reject does) and
    carries the ordinary 14-day cooldown on that home (added to the run's `cooldown_set` too). The
    fold's own rule is then re-read with the refusal counted — "at least half pass" (`_small_fold_need`)
    now means pass the tape AND the description check — and a theme left under the bar is NOT
    dissolved tonight: it keeps its home (`desc_check_unfolded`); no second-best home is tried (that
    would be a second call). The validator's fail-open (an LLM error keeps every input) leaves
    tonight's fold the tape-only fold, as before this check. Returns (folds, counts)."""
    movers_by_home: dict[str, list[str]] = {}
    for f in folds:
        if not f.moved:
            continue                     # nothing moves (passers already sit in the home): nothing to check
        bound = movers_by_home.setdefault(f.home, [])
        bound.extend(tk for tk in f.moved if tk not in bound)
    counts = {"desc_checked": sum(len(v) for v in movers_by_home.values()),
              "desc_refused": 0, "desc_check_unfolded": 0}
    refused_by_home: dict[str, set[str]] = {}
    for home_name, movers in movers_by_home.items():
        home = by_name[home_name]
        roster = list(home.get("tickers") or [])
        refused_by_home[home_name] = await _description_refused_movers(
            home_name, roster, movers, changelog, protected=protected,
            thesis=home.get("description"), cooldown_set=cooldown_set,
        )
    out: list[SmallFold] = []
    for f in folds:
        refused = [tk for tk in f.moved if tk in refused_by_home.get(f.home, set())]
        for tk in f.moved:
            f.verdicts[tk]["description"] = "reject" if tk in refused else "admit"
            if tk in refused:
                f.verdicts[tk]["pass"] = False
        if not refused:
            out.append(f)
            continue
        counts["desc_refused"] += len(refused)
        moved = [tk for tk in f.moved if tk not in refused]
        if len(moved) + len(f.already_in_home) < _small_fold_need(len(f.members)):
            counts["desc_check_unfolded"] += 1
            logger.info(f"Small-theme fold (#655): '{f.theme}' NOT folded into '{f.home}' — the description "
                        f"check refused {refused}, under the half bar; it keeps its home tonight")
            continue
        out.append(replace(f, moved=moved, released=f.released + refused, description_refused=refused))
    return out, counts


async def _load_small_fold_g3_context(board: list[dict], today: date):
    """The fold's ONE extra read: the scored universe (`tc.load_scored_universe` — the very loader
    the 17:30 check uses) and, through the engine's own `_build_comove_context`, the price context
    over that universe + the board. Returns (ctx, scores, sector), or None when there are no
    scores or the price read fails (the fold then skips tonight). A failed SCORES read raises —
    to the caller's `theme_small_fold_error` row."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        scores, sector = await tc.load_scored_universe(conn, today)
    if not scores:
        logger.warning("Small-theme fold (#655): no mi_stock_scores rows on or before tonight — no G3 tonight")
        return None
    universe = set(scores) | {tk for t in board for tk in (t.get("tickers") or [])}
    try:
        ctx = await _build_comove_context(universe, today)
    except Exception as e:  # loud-ok: only the fold skips tonight; the caller's RAN row records it
        logger.warning(f"Small-theme fold (#655): price context FAILED ({type(e).__name__}: {e}) — "
                       f"no fold tonight; the membership-test sites are unaffected")
        return None
    return ctx, scores, sector


async def _fold_small_failing_themes(
    all_themes: list[dict],
    persisted_names: set[str],
    changelog: list[dict],
    today: date,
    *,
    theme_exclusions: "dict[str, set[str]] | None",
    cooldown_set: "set[tuple[str, str]] | None",
    protected: "set[tuple[str, str]] | None",
    sub_theme_parents: "dict[str, str] | None" = None,
) -> list[dict]:
    """#655 fail-only fold (section header above). Returns `all_themes` with each folded theme
    removed, its moved members appended to its home, and — for an incumbent — a synthetic Retired
    row pointing at the home. No 2-3-member theme on the board, or toggle OFF -> the list is
    returned untouched with no read. Any unreadable input -> nothing folds, said in the RAN row.
    `sub_theme_parents` = the night's sub-theme links, so a theme is never dissolved into its own
    sub-theme (`plan_small_theme_folds`); None = no links known (every pre-existing test caller)."""
    live = [t for t in all_themes if t.get("stage") != "Retired" and (t.get("tickers") or [])]
    small = [t for t in live if _is_small_fold_candidate(t)]
    if not small:
        return all_themes
    if not await _read_small_fold_toggle():
        logger.info(f"Small-theme fold (#655): toggle OFF — {len(small)} theme(s) of 2-3 members untouched")
        return all_themes

    async def _ran(status: str, counts: dict | None = None, **extra) -> None:
        await log_audit_event(
            THEME_SMALL_FOLD_RAN,
            summary=(f"Small-theme fold: {status} — {len(small)} theme(s) of 2-3 members"
                     + (f", {counts['g3_fail']} failed G3, {counts['folded']} folded" if counts else "")),
            detail=json.dumps({"status": status, "small": len(small), "counts": counts, **extra},
                              default=str),
        )

    if protected is None:
        try:
            protected = await get_operator_protected_set()   # the module-level import (no local re-import: deploy gate 5d)
        except Exception as e:  # loud-ok: his placements cannot be read -> nothing folds tonight, RAN row says so
            logger.warning(f"Small-theme fold (#655): operator-protected set unreadable ({e}) — nothing folds tonight")
            await _ran("skipped: operator-protected set unreadable")
            return all_themes

    from agents.market_intelligence.theme_ecosystems import load_ecosystem_assignments
    eco_map = await load_ecosystem_assignments()
    if not eco_map:
        await _ran("skipped: ecosystem mapping unavailable")
        return all_themes

    board = sorted(live, key=lambda t: t["name"])   # get_active_themes' order (ORDER BY name)
    loaded = await _load_small_fold_g3_context(board, today)
    if loaded is None:
        await _ran("skipped: price/score context unavailable")
        return all_themes
    ctx, scores, sector = loaded
    usable = tc.usable_set(ctx.excess)
    g3 = await asyncio.to_thread(tc.compute_g3, board, ctx.excess, usable, scores, sector)
    g3_by_name = {r["name"]: r for r in g3["themes"]}   # the audit rows' cohesion / p95 lookups
    g3_fail = set(g3["fail_list"])                      # the check's own definition of "fails G3"

    industries = await _read_parent_pass_industries(board)
    folds, counts = plan_small_theme_folds(
        board, g3_fail, ctx, usable, eco_map, industries or {},
        theme_exclusions=theme_exclusions, cooldown_set=cooldown_set, protected=protected,
        skip_names={t["name"] for t in board if t.get("renamed_from")},
        sub_theme_parents=sub_theme_parents,
    )

    by_name = {t["name"]: t for t in live}
    # #655 move paths: the description check on every mover, one call per home (the helper's docstring).
    folds, desc_counts = await _apply_fold_description_check(folds, by_name, changelog, protected, cooldown_set)
    counts.update(desc_counts)
    removed: set[str] = set()
    retired_rows: list[dict] = []
    for f in folds:
        g = g3_by_name.get(f.theme) or {}
        try:
            await log_audit_event(
                THEME_SMALL_FOLDED,
                summary=(f"'{f.theme}' -> '{f.home}': moved {len(f.moved)}, released {len(f.released)} "
                         f"of {len(f.members)} (G3 fail, cohesion {g.get('cohesion')} vs random "
                         f"p95 {g.get('c1_p95')}), #655 fold"),
                detail=json.dumps({
                    "theme": f.theme, "home": f.home, "e_code": f.e_code, "members": f.members,
                    "moved": f.moved, "already_in_home": f.already_in_home, "released": f.released,
                    "g3": {"cohesion": g.get("cohesion"), "c1_p95": g.get("c1_p95"),
                           "pass_g3": g.get("pass_g3")},
                    "home_pick": {"shared": f.shared, "industry_overlap": f.industry_overlap,
                                  "word_similarity": f.word_similarity, "home_members": f.home_members},
                    "bar": ASSIGN_COMOVE_BAR, "verdicts": f.verdicts,
                    "description_refused": f.description_refused,
                }, default=str),
            )
        except Exception as e:  # loud-ok: the row IS the fold's evidence — a fold that cannot be recorded does not happen tonight
            logger.warning(f"Small-theme fold (#655): audit row failed for '{f.theme}' — not folded "
                           f"tonight: {type(e).__name__}: {e}")
            continue
        home = by_name[f.home]
        home["tickers"] = list(home["tickers"]) + [tk for tk in f.moved if tk not in home["tickers"]]
        removed.add(f.theme)
        if f.theme in persisted_names:
            retired_rows.append(_synthetic_retired_row(
                f.theme, today, successor=f.home,
                note=(f"Auto-retired {today}: folded into '{f.home}' — {len(f.members)} members "
                      f"failing the random-basket test (G3); moved {', '.join(f.moved) or 'none'}"
                      f"{' (already there: ' + ', '.join(f.already_in_home) + ')' if f.already_in_home else ''}"
                      f"; released {', '.join(f.released) or 'none'}"
                      f"{' (description check refused: ' + ', '.join(f.description_refused) + ')' if f.description_refused else ''}"
                      f" (#655 fold).")))
        changelog.append({"type": "theme_retired", "theme": f.theme, "tickers": f.members,
                          "via": "small_fold", "into": f.home, "moved": f.moved, "released": f.released})
        logger.info(f"Theme '{f.theme}' folded into '{f.home}' (#655): moved {f.moved}, released {f.released}")
    counts["folded"] = len(removed)
    await _ran("ran", counts, g3_rate_pct=g3.get("rate_pct"), folded=sorted(removed),
               industries_read=bool(industries))   # False = shared stocks only tonight (review 10-10)
    if not removed:
        return all_themes
    return [t for t in all_themes if t["name"] not in removed] + retired_rows


# #655 (d): `_validate_theme_membership` shows the model `thesis[:_VALIDATOR_THESIS_CHARS]`. A merged theme has no
# description of its own (the adjudicator returns a merged_name only), so the validation thesis is
# the two themes' own descriptions side by side; each half gets half of that window (less the ' | ' joiner).
_MERGE_THESIS_HALF_CHARS = (_VALIDATOR_THESIS_CHARS - len(" | ")) // 2          # (300 - 3) // 2 = 148


def _merged_validation_thesis(winner: dict, absorbed: dict) -> str | None:
    """The thesis the post-merge validation judges the union against when the merge RENAMES the
    winner (#655 d): the winner's own description and the absorbed theme's, each capped to half of
    the validator's 300-character window, joined with ' | '. Why both: the winner's description was
    written for its OLD, narrower name, so on its own it would pull the apparel names back out of a
    theme now named for apparel too. A garbage description is left out (the validator's rule - a bad
    Perplexity/Haiku blurb must never shield bad members); with none usable the result is None and
    the validator judges the merged name alone. Nothing is invented: both halves are text the
    two themes already carry."""
    halves = []
    for t in (winner, absorbed):
        d = (t.get("description") or "").strip()
        if d and not _is_garbage(d):
            halves.append(d[:_MERGE_THESIS_HALF_CHARS].rstrip())
    return " | ".join(halves) or None


async def _carry_protection_to_merged_name(
    protected: set[tuple[str, str]] | None, old_names: list[str], target_name: str,
) -> set[tuple[str, str]] | None:
    """#655 (d): the operator-protection shield matches `(ticker, theme_name)` against the name the
    validator is called with. Validating under the merged name would silently drop every `/bypass`
    ruling filed under the winner's old name for THIS night's post-merge validation: the Arm B rename
    is only recorded in the #601 lineage (`mi_theme_renames`, which `get_operator_protected_set`
    expands) when `_save_themes` lands the merged theme's row, which is AFTER this validation runs.
    So the pairs filed under ANY of `old_names` are also filed under `target_name` for this one
    validation call. `old_names` is every name the winner has held tonight (a winner can win twice in
    a night: the second validation must still honour a ruling filed under its ORIGINAL name, which
    the lineage has not yet recorded either). From the next night on the lineage row carries them
    (his ruling 2026-10-17: the merge pass stages `arm_b_renamed_from` on the theme and
    `_save_themes` writes the old -> merged edge); before that fix a ruling filed under the old name
    stopped protecting from the next Mon/Wed/Fri rescore on. Operator rulings outrank the validator.
    `protected=None` (the run-level prefetch failed) is fetched here; a failed fetch returns None -
    the same fail-open the validator's own fallback has."""
    sources = set(old_names)
    if protected is None:
        try:
            protected = await get_operator_protected_set()
        except Exception as e:
            logger.warning(f"[merge arm] operator-protected set fetch failed for '{target_name}' - "
                           f"validator falls back to its own lookup: {e}")
            return None
    return set(protected) | {(tk, target_name) for (tk, nm) in protected if nm in sources}


async def _run_thesis_merge_pass(
    all_themes: list[dict],
    persisted_names: set[str],
    changelog: list[dict],
    protected: set[tuple[str, str]] | None,
    today: date,
    stocks_by_ticker: dict[str, dict] | None = None,
) -> list[dict]:
    """ADR 0025 Arm B (#274) — nightly thesis-coherence merge pass. Behind
    THEME_MERGE_ARM (default OFF → returns the list untouched).

    Runs AFTER the final Pass1/1.5/cap sequence, BEFORE the engine-drop Retired-row
    synthesis. Stage A: deterministic pairing (theme_merge_arm.propose_merge_pairs —
    the pure logic the 7/11 replay validated; ≤8 pairs/night). Stage B: Haiku
    adjudicator (temp=0, verdict-first tool schema, negative exemplars). Mechanics:
      MERGE        → union members into the higher-scoring theme (winner); the
                     absorbed theme gets a synthetic Retired row with
                     parent_theme=successor; the merged theme immediately
                     re-validates (#266 birth-style) so a bad union self-corrects
                     tonight; a gutted union (<2 survivors) dissolves instead of
                     merging (Arm A composition). Name = adjudicator-proposed (F1,
                     operator-signed) with a collision guard. ≤3 executed/night.
                     The re-validation judges the union against the MERGED name
                     (#655 d, 2026-10-17) - decided before it runs - not the winner's
                     old one; with no usable merged name it falls back to the
                     winner's name exactly as before. When the merged name IS adopted
                     (his ruling 2026-10-17, "Yes"): the merged theme STORES the
                     validation thesis as its description - only if it passes the
                     #125 description-quality check the #214 rename applies (None or
                     a failing text -> the winner's old one stays, outcome in the
                     audit row) - and stages `arm_b_renamed_from` so `_save_themes`
                     writes the old -> merged #601 lineage edge.
      DISTINCT     → 30d (A,B) merge_distinct cooldown + theme_merge_distinct audit.
      PARENT_CHILD → existing sub-theme machinery (child.parent_theme = parent),
                     no dissolution.
    Fail-open per pair AND for the whole pass — the arm must never break the run.
    """
    if not merge_arm_enabled():
        return all_themes
    removed: set[str] = set()
    retired_rows: list[dict] = []
    try:
        candidates = [t for t in all_themes if t.get("stage") != "Retired" and t.get("tickers")]
        try:
            cooldown_pairs = await get_merge_distinct_pairs()
        except Exception as e:
            logger.warning(f"[merge arm] distinct-cooldown fetch failed — pass skipped: {e}")
            return all_themes
        sectors_by_ticker = {
            tk: s.get("sector") for tk, s in (stocks_by_ticker or {}).items()
            if s.get("sector") and s.get("sector") != "Unknown"
        }
        pairs = propose_merge_pairs(
            candidates, cooldown_pairs=cooldown_pairs, sectors_by_ticker=sectors_by_ticker,
        )
        if not pairs:
            return all_themes
        await log_audit_event(
            "theme_merge_pairs_proposed",
            summary=f"Arm B Stage A: {len(pairs)} candidate pair(s) for adjudication",
            detail="\n".join(f"'{o['name']}' × '{a['name']}'" for a, o in pairs),
        )
        client = _get_anthropic_client()
        merges_executed = 0
        for anchor, other in pairs:
            if anchor["name"] in removed or other["name"] in removed:
                continue
            try:
                verdict = await adjudicate_merge_pair(
                    anchor, other, client=client, semaphore=_VALIDATION_SEMAPHORE,
                    sectors_by_ticker=sectors_by_ticker, log_spend=True,
                )
            except Exception as e:  # adjudicate returns ERROR dicts; belt-and-braces
                logger.warning(
                    f"[merge arm] adjudication raised for '{other['name']}' × '{anchor['name']}': {e}"
                )
                verdict = {"verdict": "ERROR", "reason": f"{type(e).__name__}: {e}"}
            v = verdict.get("verdict")

            if v == "DISTINCT":
                try:
                    await add_merge_distinct_cooldown(
                        anchor["name"], other["name"],
                        reason=(verdict.get("reason") or "")[:200],
                        days=MERGE_DISTINCT_COOLDOWN_DAYS,
                    )
                except Exception as e:
                    logger.warning(f"[merge arm] distinct-cooldown write failed: {e}")
                await log_audit_event(
                    "theme_merge_distinct",
                    summary=f"Arm B: '{other['name']}' vs '{anchor['name']}' DISTINCT — 30d pair cooldown",
                    detail=(f"driver_a={verdict.get('driver_a', '')!r} driver_b={verdict.get('driver_b', '')!r} "
                            f"reason={verdict.get('reason', '')!r}"),
                )

            elif v == "PARENT_CHILD":
                child, parent = (other, anchor) if verdict.get("child", "B") != "A" else (anchor, other)
                if child.get("parent_theme"):
                    continue  # already a sub-theme — leave the existing relationship alone
                child["parent_theme"] = parent["name"]
                changelog.append({
                    "type": "theme_merge_parent_child",
                    "theme": child["name"],
                    "parent": parent["name"],
                })
                await log_audit_event(
                    "theme_merge_parent_child",
                    summary=f"Arm B: '{child['name']}' → sub-theme of '{parent['name']}'",
                    detail=f"reason={verdict.get('reason', '')!r}",
                )

            elif v == "MERGE":
                if merges_executed >= MAX_MERGES_PER_NIGHT:
                    await log_audit_event(
                        "theme_merge_cap_deferred",
                        summary=(f"Arm B: nightly merge cap ({MAX_MERGES_PER_NIGHT}) reached — "
                                 f"deferred '{other['name']}' × '{anchor['name']}'"),
                        detail=f"reason={verdict.get('reason', '')!r}",
                    )
                    continue
                winner, absorbed = (
                    (anchor, other)
                    if float(anchor.get("score") or 0) >= float(other.get("score") or 0)
                    else (other, anchor)
                )
                winner_tickers = list(winner.get("tickers") or [])
                union = winner_tickers + [
                    tk for tk in (absorbed.get("tickers") or []) if tk not in winner_tickers
                ]
                # #655 (d), his ruling 2026-10-17: the merged name is decided FIRST, as a LOCAL
                # (the theme dict keeps its old name until the gutted-union check below has
                # passed - that branch retires the winner by its current name), and the combined
                # list is validated against IT, not the winner's old narrower name. On 10-15 the
                # old name was 'Commercial, Office & Home Furniture ...': 17 of 22 apparel
                # members were stripped for not being furniture, then the survivor was renamed
                # 'Consumer Discretionary Cyclical Rebound: Apparel & Home Furnishings'.
                old_winner_name = winner["name"]
                merged_name = (verdict.get("merged_name") or "").strip()
                taken = ({t["name"] for t in all_themes} | persisted_names) - {old_winner_name}
                adopt_merged = bool(merged_name) and merged_name != old_winner_name and merged_name not in taken
                # EVERY name this winner has held tonight (a winner can win twice in a night): its
                # earlier Arm B names are staged on the theme, but the lineage edges for them are not
                # written until `_save_themes`, so a `/bypass` filed under its ORIGINAL name is
                # visible to this validation only if it is carried here. Empty on a first win.
                prior_names = list(winner.get("arm_b_renamed_from") or [])
                if adopt_merged:
                    validate_name = merged_name
                    validate_basis = "merged name"
                    validate_thesis = _merged_validation_thesis(winner, absorbed)
                    validate_protected = await _carry_protection_to_merged_name(
                        protected, prior_names + [old_winner_name], merged_name)
                else:
                    # Today's behaviour, byte for byte: no new name to judge against.
                    validate_name = old_winner_name
                    validate_thesis = winner.get("description")
                    # ...except a winner that ALREADY renamed itself tonight is validated under
                    # that name, which no ruling was filed under: carry the earlier names to it.
                    validate_protected = (
                        await _carry_protection_to_merged_name(protected, prior_names, old_winner_name)
                        if prior_names else protected)
                    if not merged_name:
                        validate_basis = "winner name (adjudicator proposed no merged name)"
                    elif merged_name == old_winner_name:
                        validate_basis = "winner name (merged name is the winner's own)"
                    else:
                        validate_basis = "winner name (merged name collides with an existing theme)"
                    if merged_name != old_winner_name:  # the missing / colliding case; an unchanged name is not news
                        logger.info(
                            f"[merge arm] '{absorbed['name']}' -> '{old_winner_name}': {validate_basis}; "
                            f"validating the union against the winner's name as before (#655 d)")
                # Post-merge validation (#266 birth-style): a bad union self-corrects
                # tonight; dissolve_flagged_pair composes Arm A for a 2-member union.
                validated = await _validate_theme_membership(
                    validate_name, union, changelog, protected=validate_protected,
                    dissolve_flagged_pair=True,
                    thesis=validate_thesis,
                )
                merges_executed += 1  # a gutted merge still consumed the night's action
                if len(validated) < PRUNE_MIN_TICKERS:
                    # Arm A composition: validation gutted the union → dissolve, don't merge.
                    for nm in (winner["name"], absorbed["name"]):
                        removed.add(nm)
                        if nm in persisted_names:
                            retired_rows.append(_synthetic_retired_row(
                                nm, today, successor=None,
                                note=(f"Auto-retired {today}: Arm B merge of '{absorbed['name']}' into "
                                      f"'{winner['name']}' gutted by post-merge validation — dissolved "
                                      f"(ADR 0025)."),
                            ))
                    await log_audit_event(
                        "theme_merge_dissolved_post_validation",
                        summary=(f"Arm B: merge '{absorbed['name']}' → '{winner['name']}' gutted by "
                                 f"post-merge validation — both dissolved (Arm A composition)"),
                        detail=f"union={union} validated={validated} validated_against={validate_name!r} ({validate_basis})",
                    )
                    continue
                _adopted_note = ""
                if adopt_merged:
                    winner["name"] = merged_name  # F1 (operator-signed): adjudicator-proposed name
                    # His ruling 2026-10-17 ("Yes"): the merged theme stores the SAME text the
                    # union was just validated against, so the next Mon/Wed/Fri rescore and the
                    # EP theme judge read the merged description, not the winner's old narrow
                    # one. No new LLM call, nothing invented; no usable text (both descriptions
                    # missing/garbage) leaves the winner's description exactly as it was.
                    # Persisted by `_save_themes` (INSERT ... description = t["description"]).
                    #
                    # GUARDED by the same description-quality check (#125) the #214 rename path
                    # applies before it adopts a fresh thesis (`_apply_mass_flag_rename`): the
                    # check caps an Accelerating/Mainstream theme to Nascent when the description
                    # names no member, which costs every member the in-theme +10 on the EP score,
                    # and the stored text is two halves cut at 148 chars that can drop the only
                    # ticker mention. A text that fails keeps the winner's existing description
                    # (the pre-ruling behaviour) - the merge, the members and the rename are
                    # untouched; the verdict is recorded in the `theme_thesis_merged` audit row.
                    # Same call shape as #214's: (new name, the members, the candidate text). No usable
                    # text (None) reads `empty_description`, the check's own rule for it.
                    _desc_ok, _desc_fail = _check_description_quality(
                        merged_name, list(validated), validate_thesis)
                    if _desc_ok:
                        winner["description"] = validate_thesis
                    else:
                        logger.info(f"[merge arm] '{merged_name}': merged description not stored "
                                    f"({_desc_fail}) - keeping the winner's own description")
                    # The #601 lineage edge old winner -> merged name. Staged here, written by
                    # `_save_themes` when the merged theme's row lands (same connection) - see
                    # the comment there. A LIST: one winner can win twice in a night, and
                    # overwriting would lose the name the operator actually ruled under.
                    winner.setdefault("arm_b_renamed_from", []).append(old_winner_name)
                    # Evidence for the verify-live read; the non-adopt paths add nothing (byte-for-byte).
                    _adopted_note = (f" description_stored={_desc_ok} "
                                     f"(description quality check: {'ok' if _desc_ok else _desc_fail}) "
                                     f"lineage_staged={old_winner_name!r}->{merged_name!r}")
                    if old_winner_name in persisted_names:
                        retired_rows.append(_synthetic_retired_row(
                            old_winner_name, today, successor=winner["name"],
                            note=(f"Auto-retired {today}: renamed to '{winner['name']}' by Arm B "
                                  f"thesis merge (ADR 0025)."),
                        ))
                winner["tickers"] = validated
                removed.add(absorbed["name"])
                if absorbed["name"] in persisted_names:
                    retired_rows.append(_synthetic_retired_row(
                        absorbed["name"], today, successor=winner["name"],
                        note=(f"Auto-retired {today}: thesis-merged into '{winner['name']}' "
                              f"(ADR 0025 Arm B)."),
                    ))
                changelog.append({
                    "type": "theme_thesis_merged",
                    "theme": absorbed["name"],
                    "into": winner["name"],
                    "tickers": validated,
                })
                await log_audit_event(
                    "theme_thesis_merged",
                    summary=f"Arm B: '{absorbed['name']}' merged into '{winner['name']}' ({len(validated)} members)",
                    detail=(f"driver_a={verdict.get('driver_a', '')!r} driver_b={verdict.get('driver_b', '')!r} "
                            f"reason={verdict.get('reason', '')!r} merged_name={merged_name!r} "
                            f"validated_against={validate_name!r} ({validate_basis}) "
                            f"scratchpad={(verdict.get('analysis_scratchpad') or '')[:400]!r}"
                            f"{_adopted_note}"),
                )
                logger.info(f"[merge arm] '{absorbed['name']}' merged into '{winner['name']}'")

            else:  # ERROR / unknown — fail-open per pair, next night retries
                await log_audit_event(
                    "theme_merge_adjudication_error",
                    summary=f"Arm B: adjudication failed for '{other['name']}' × '{anchor['name']}'",
                    detail=str(verdict)[:500],
                )
    except Exception as e:
        logger.error(f"[merge arm] thesis-merge pass failed — completed actions kept, rest skipped: {e}")
        try:
            await log_audit_event(
                "theme_merge_arm_error",
                summary="Arm B pass failed mid-run — completed actions kept, rest skipped",
                detail=f"{type(e).__name__}: {e}",
            )
        except Exception:  # loud-ok: audit-of-audit fallback — the pass failure is already logger.error'd above
            pass
    if removed:
        all_themes = [t for t in all_themes if t["name"] not in removed]
    return all_themes + retired_rows


# ═════════════════════════════════════════════════════════════════════════════
# #505 — nightly PARENT PASS: parent-child holds on EVERY discovery path
# (operator 2026-07-27: "parent child relationship must work regardless on how
# themes are discovered, if not then it's broken"). Behind `theme_parent_pass`
# (DB toggle, fail-closed OFF). Design of record: ruling (5) 2026-07-27 —
# ecosystem is the default parent, so a theme is either a CHILD of a real theme
# or a ROOT directly under its ecosystem (E-UNASSIGNED = the catch-all); this
# pass only adds the CHILD links. It runs over the FINAL board, so it is
# path-agnostic by construction: it never asks how a theme was born.
# ═════════════════════════════════════════════════════════════════════════════

def _name_tokens(name: str) -> set[str]:
    """Lowercase alnum tokens of >= PARENT_PASS_NAME_TOKEN_MIN chars — the same
    edge rule `ecosystem_discovery` pre-clusters themes on."""
    return {tok for tok in re.split(r"[^a-z0-9]+", (name or "").lower())
            if len(tok) >= PARENT_PASS_NAME_TOKEN_MIN}


def _containment_ancestors(name: str, parent_of: dict[str, str]) -> set[str]:
    """Every ancestor of `name` through live containment links (cycle-safe)."""
    seen: set[str] = set()
    cur = parent_of.get(name)
    while cur and cur not in seen:
        seen.add(cur)
        cur = parent_of.get(cur)
    return seen


def _closeness_stem(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 5 and tok.endswith("ing"):
        return tok[:-3]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def _closeness_tokens(theme: dict) -> set[str]:
    """Subject words of a theme's name + description (stop words, common theme words,
    numbers and <3-letter words dropped; light stemming). #505 closeness pick."""
    text = f"{theme.get('name') or ''} {theme.get('description') or ''}".lower()
    out: set[str] = set()
    for tok in re.split(r"[^a-z0-9]+", text):
        if len(tok) < 3 or tok.isdigit() or tok in _CLOSENESS_SKIP:
            continue
        stem = _closeness_stem(tok)
        if stem in _CLOSENESS_SKIP:
            continue
        out.add(stem)
    return out


def parent_word_similarity(child: dict, parent: dict) -> float:
    """Jaccard of the two themes' subject-word sets; 0.0 if either set is empty."""
    a, b = _closeness_tokens(child), _closeness_tokens(parent)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def parent_industry_overlap(child: dict, parent: dict, industry_by_ticker: dict) -> float:
    """Share of the child's members (those WITH an industry) whose industry appears among
    the candidate parent's members' industries. 0.0 when no child member has an industry."""
    c_ind = [industry_by_ticker.get(tk) for tk in (child.get("tickers") or [])]
    c_ind = [i for i in c_ind if i]
    if not c_ind:
        return 0.0
    p_ind = {industry_by_ticker.get(tk) for tk in (parent.get("tickers") or [])} - {None, ""}
    return sum(1 for i in c_ind if i in p_ind) / len(c_ind)


def _closeness_rank(child: dict, cand: dict, industry_by_ticker: dict, shared: int
                    ) -> "tuple[tuple, float, float] | None":
    """THE #505 closeness pick for one (child, candidate home) pair — the ONE definition the parent
    pass (`propose_parent_candidates`) and the #655 fold (`plan_small_theme_folds`) both rank by:
    shared member stocks desc, industry overlap, word similarity, breadth, name (lower sorts
    first). `shared` = member stocks the two themes have in common. None = under THE MINIMUM
    (his 10-09 yes): nothing shared and industry overlap < PARENT_PASS_MIN_INDUSTRY_OVERLAP.
    Otherwise (rank, industry_overlap, word_similarity), the last two rounded as ranked."""
    ind = round(parent_industry_overlap(child, cand, industry_by_ticker), 6)
    if shared == 0 and ind < PARENT_PASS_MIN_INDUSTRY_OVERLAP:
        return None
    wsim = round(parent_word_similarity(child, cand), 6)
    return (-shared, -ind, -wsim, -len(cand["tickers"]), cand["name"]), ind, wsim


def propose_parent_candidates(
    themes: list[dict],
    eco_map: dict[str, str],
    *,
    cooldown_pairs: "set[tuple[str, str]] | frozenset" = frozenset(),
    arm_b_pairs: "set[tuple[str, str]] | frozenset" = frozenset(),
    cap: "int | None" = PARENT_PASS_CAP_PER_NIGHT,
    industry_by_ticker: "dict[str, str] | None" = None,
) -> list[dict]:
    """PURE, deterministic, no DB, no LLM — the ONE definition of "what the
    parent pass would ask tonight". `scripts/probes/_505_parent_pass_dry_run.py`
    imports this so the dry run and the armed night cannot drift.

    For every CHILDLESS live theme (non-Retired, non-Fading, has members, no
    `parent_theme`) mapped to a real ecosystem, pick its ONE best candidate
    parent among the same-ecosystem live themes that are strictly BROADER
    (more members), then rank the children. Skipped candidates:
      - pair under a live cooldown in the shared `mi_theme_merge_cooldowns` table
        (a DISTINCT/MERGE verdict from Arm B, or a PEERS/UNRELATED/INVERTED verdict
        from this pass's own containment adjudicator, already stands — move on to
        the next candidate),
      - the child is already an ANCESTOR of the candidate (no cycles; chains
        such as materials → components → primes are allowed and were seen live).
    Arm B's territory (`propose_merge_pairs` uncapped — every pair its Stage-A
    pairing would ever propose) gets FIRST RIGHT OF REFUSAL: if the child's
    BEST candidate is such a pair, the child is DEFERRED tonight — not offered
    its second-best. Asking a weaker parent instead would either
    double-adjudicate the real pair or nest the child under the wrong theme
    before Arm B rules on the right one (the 2026-09-26 dry run showed exactly
    that: the one ticker-contained pair on the board is Arm-B territory, and
    the fallback candidate shared nothing with the child). Arm B's own verdict
    then unblocks it: DISTINCT → cooldown → next candidate tomorrow; MERGE →
    gone; PARENT_CHILD → parented.
    A theme in E-UNASSIGNED (or unmapped) is a catch-all ROOT — nothing to nest
    under, never a candidate on either side. Fading themes are left alone on
    both sides: a struck-through parent nests nothing useful and the theme is
    on its way out.

    Priority (why THIS parent), #505 CLOSENESS pick (his yes 2026-10-09), when
    `industry_by_ticker` is supplied: shared tickers desc — measured 2026-09-26 as
    the rarest and strongest signal (1 pair on the whole board) — then industry
    overlap of the member stocks, then name+description word similarity, then
    parent breadth, then name. THE MINIMUM: a candidate with industry overlap
    < PARENT_PASS_MIN_INDUSTRY_OVERLAP that shares NO member stock is never asked;
    a child left with no candidate is simply not asked tonight (no cooldown).
    `industry_by_ticker` None (NOT SUPPLIED — the offline probes and legacy callers) -> the
    pre-closeness ranking (shared tickers, shared name tokens, breadth, name), no minimum.
    An EMPTY dict (the armed night when industries could not be read, `_run_parent_pass`)
    keeps the closeness rules with every overlap 0, so only pairs that share a member stock
    are asked — the minimum he ruled still holds on a bad night (review 2026-10-09).
    The minimum is applied BEFORE Arm B's deferral below: a child whose best pair is Arm B's
    but falls under the minimum is asked its next pair instead of waiting (not seen on the
    10-08 board). Children are ordered by shared tickers / shared name tokens
    / child size so the nightly cap spends adjudications on the surest pairs
    first (unchanged). Returns [{child, parent, e_code, shared_tickers, shared_tokens,
    child_members, parent_members, child_source, why}] capped at `cap`
    (None = uncapped, the probe's whole-board view).
    """
    from agents.market_intelligence.theme_ecosystems import E_UNASSIGNED  # cycle: function-level

    live = [
        t for t in themes
        if t.get("stage") not in ("Retired", "Fading") and (t.get("tickers") or [])
    ]
    parent_of = {t["name"]: t["parent_theme"] for t in live if t.get("parent_theme")}
    out: list[dict] = []
    closeness = industry_by_ticker is not None
    for c in live:
        if c.get("parent_theme"):
            continue
        code = eco_map.get(c["name"])
        if not code or code == E_UNASSIGNED:
            continue  # catch-all / unmapped tonight → a root by ruling (5)
        c_tk = set(c["tickers"])
        c_tok = _name_tokens(c["name"])
        best = None
        for p in live:
            if p is c or p["name"] == c["name"] or eco_map.get(p["name"]) != code:
                continue
            if len(p["tickers"]) <= len(c_tk):
                continue  # a parent must be BROADER than its child
            key = pair_key(c["name"], p["name"])
            if key in cooldown_pairs:
                continue
            if c["name"] in _containment_ancestors(p["name"], parent_of):
                continue  # would close a cycle
            shared_tk = len(c_tk & set(p["tickers"]))
            shared_tok = len(c_tok & _name_tokens(p["name"]))
            if closeness:
                picked = _closeness_rank(c, p, industry_by_ticker, shared_tk)
                if picked is None:
                    continue  # THE MINIMUM (his 10-09 yes): nothing shared, industries don't line up
                rank, ind, wsim = picked
            else:
                ind = wsim = None
                rank = (-shared_tk, -shared_tok, -len(p["tickers"]), p["name"])
            if best is None or rank < best[0]:
                best = (rank, p, shared_tk, shared_tok, key, ind, wsim)
        if best is None:
            continue
        _, p, shared_tk, shared_tok, key, ind, wsim = best
        if key in arm_b_pairs:
            continue  # Arm B's pair, Arm B's call — the child waits, see docstring
        out.append({
            "child": c["name"], "parent": p["name"], "e_code": code,
            "shared_tickers": shared_tk, "shared_tokens": shared_tok,
            "child_members": len(c_tk), "parent_members": len(p["tickers"]),
            "child_source": c.get("source") or "live",
            "industry_overlap": ind, "word_similarity": wsim,
            "why": (f"same ecosystem {code}; parent {len(p['tickers'])} vs child "
                    f"{len(c_tk)} members; shared tickers {shared_tk}; "
                    f"shared name tokens {shared_tok}"
                    + (f"; industry overlap {ind:.2f}; word similarity {wsim:.3f}" if closeness else "")),
        })
    out.sort(key=lambda r: (-r["shared_tickers"], -r["shared_tokens"],
                            -r["child_members"], r["child"]))
    return out if cap is None else out[:cap]


async def _read_parent_pass_industries(themes: list[dict]) -> "dict[str, str] | None":
    """ONE batched read of `mi_ticker_overrides.industry` for every member of `themes` (the
    engine's existing batch lookup - no per-ticker query). None when it cannot be read or comes
    back empty -> `_run_parent_pass` passes {} instead, so every overlap reads 0 and only pairs
    that share a member stock are asked that night (fail safe, never crashes the pass)."""
    try:
        tickers = sorted({tk for t in themes if t.get("stage") != "Retired" for tk in (t.get("tickers") or [])})
        if not tickers:
            return None
        pool = await get_pool()
        async with pool.acquire() as conn:
            industries = await get_industries_for_tickers(conn, tickers)
        if not industries:
            logger.warning("[parent pass] industries came back empty - tonight only pairs that share "
                           "a member stock are asked")
        return industries or None
    except Exception as e:  # loud-ok: one warning line, tonight only shared-stock pairs are asked
        logger.warning(f"[parent pass] industries unreadable ({e}) - tonight only pairs that share "
                       f"a member stock are asked")
        return None


async def _parent_pass_cooldown(child: dict, parent: dict, reason: str, days: int, verdict: str) -> None:
    """Pair cooldown write for a non-linking verdict — loud on failure, never fatal
    (Arm B's own idiom). Shares mi_theme_merge_cooldowns with Arm B on purpose (operator
    call, not a technical necessity — the two passes ask DIFFERENT adjudicators DIFFERENT
    questions since 2026-09-26): a live row from EITHER pass blocks the pair from BOTH,
    so a pair one already ruled on isn't re-asked by the other for `days` either.
    `get_merge_distinct_pairs` is pair-EXISTENCE only — it never reads which pass or
    verdict wrote the row."""
    try:
        await add_merge_distinct_cooldown(
            parent["name"], child["name"], reason=reason, days=days, verdict=verdict,
        )
    except Exception as e:  # loud-ok: a missed cooldown costs one re-ask, never the run
        logger.warning(f"[parent pass] cooldown write failed for '{child['name']}' × '{parent['name']}': {e}")


async def _run_parent_pass(
    all_themes: list[dict],
    sub_theme_parents: dict[str, str],
    *,
    enabled: bool,
    stocks_by_ticker: "dict[str, dict] | None" = None,
    eco_map: "dict[str, str] | None" = None,
    cap: int = PARENT_PASS_CAP_PER_NIGHT,
) -> list[dict]:
    """#505 — the nightly parent pass. Mutates `all_themes` (child `parent_theme`)
    and `sub_theme_parents` (so `_restore_sub_theme_links`, the final authority
    right before `_save_themes`, re-sets the link against the truly final list)
    for every CHILD_OF verdict. Runs AFTER the auto-retire block and Arm B
    (`_run_thesis_merge_pass`) — Arm B adjudicates its own territory first, and
    a theme it absorbed is a Retired row here, never a candidate.

    Asks `adjudicate_containment_pair` (theme_merge_arm, Sonnet tier) — its OWN
    CONTAINMENT question ("does the child sit inside the parent?"), never Arm B's
    same-catalyst MERGE question (`adjudicate_merge_pair`). Built 2026-09-26 after a
    paid preview (`scripts/probes/_505_parent_pass_preview_2026-09-26.txt`) showed the
    merge question is the wrong one for parenting: 3 PARENT_CHILD / 5 MERGE / 29
    DISTINCT of 37 pairs, DISTINCT on pairs that ARE containment (e.g. 'Pure-Play
    NAND/DRAM Memory Chip Makers' vs 'AI-Driven Memory & Storage Supply Shortage').

    `enabled=False` (the default, any read error) returns [] BEFORE any I/O:
    the engine is byte-identical to pre-#505. When ON:
      CHILD_OF            → link set + THEME_PARENT_PASS_LINKED
      INVERTED            → the labels were backwards for this pair (the candidate
                             PARENT actually sits inside the candidate CHILD) — NO
                             link (a broader theme is never nested under a narrower
                             one), PARENT_PASS_INVERTED_COOLDOWN_DAYS (7d) cooldown
      PEERS / UNRELATED    → NO link, 30d pair cooldown (MERGE_DISTINCT_COOLDOWN_DAYS
                             — the same cooldown table and duration the old DISTINCT
                             verdict wrote; verdict label carried through unchanged
                             so `get_merge_distinct_pairs` keeps working on either)
      ERROR / raised       → audited, no cooldown (re-asked next night)
    Fail-open per pair AND for the whole pass: the pass must never break the
    run (2026-07-28: a crashing add-on took the whole nightly pull down — a
    crash is not a parity failure any parity test can catch). Emits ONE
    THEME_PARENT_PASS_RAN heartbeat per armed run so "it fired" is visible.
    Returns the candidate records annotated with `verdict` (tests + logs).
    """
    if not enabled:
        return []
    cands: list[dict] = []
    counts = {"linked": 0, "no_containment": 0, "inverted": 0, "error": 0}
    try:
        if eco_map is None:
            from agents.market_intelligence.theme_ecosystems import load_ecosystem_assignments
            eco_map = await load_ecosystem_assignments()
        if not eco_map:
            logger.warning("[parent pass] no ecosystem mapping available — nothing to nest under tonight")
            await log_audit_event(
                THEME_PARENT_PASS_RAN,
                summary="Parent pass: skipped — ecosystem mapping unavailable",
                detail="load_ecosystem_assignments returned {}",
            )
            return []
        cooldown_pairs = await get_merge_distinct_pairs()
        sectors_by_ticker = {
            tk: s.get("sector") for tk, s in (stocks_by_ticker or {}).items()
            if s.get("sector") and s.get("sector") != "Unknown"
        }
        live = [t for t in all_themes if t.get("stage") != "Retired" and t.get("tickers")]
        arm_b_pairs = {
            pair_key(a["name"], o["name"])
            for a, o in propose_merge_pairs(
                live, cooldown_pairs=cooldown_pairs, sectors_by_ticker=sectors_by_ticker,
                max_pairs=None,
            )
        }
        industry_by_ticker = await _read_parent_pass_industries(live)
        industries_unreadable = industry_by_ticker is None
        if industries_unreadable:
            industry_by_ticker = {}   # every overlap 0 -> only shared-stock pairs pass the minimum
        cands = propose_parent_candidates(
            all_themes, eco_map, cooldown_pairs=cooldown_pairs, arm_b_pairs=arm_b_pairs, cap=cap,
            industry_by_ticker=industry_by_ticker,
        )
        by_name = {t["name"]: t for t in all_themes}
        client = _get_anthropic_client() if cands else None
        for cand in cands:
            child, parent = by_name[cand["child"]], by_name[cand["parent"]]
            try:
                verdict = await adjudicate_containment_pair(
                    child, parent,
                    client=client, semaphore=_VALIDATION_SEMAPHORE,
                    sectors_by_ticker=sectors_by_ticker, log_spend=True,
                )
            except Exception as e:  # loud-ok: surfaced as an ERROR verdict → theme_parent_pass_error audit row + warning below
                logger.warning(
                    f"[parent pass] adjudication raised for '{child['name']}' × '{parent['name']}': {e}"
                )
                verdict = {"verdict": "ERROR", "reason": f"{type(e).__name__}: {e}"[:300]}
            v = verdict.get("verdict")
            cand["verdict"] = v
            reason = str(verdict.get("reason") or "")[:200]
            detail = (f"child='{child['name']}' parent='{parent['name']}' {cand['why']} "
                      f"verdict={v!r} reason={reason!r}")
            if v == "CHILD_OF":
                child["parent_theme"] = parent["name"]
                sub_theme_parents[child["name"]] = parent["name"]
                counts["linked"] += 1
                await log_audit_event(
                    THEME_PARENT_PASS_LINKED,
                    summary=f"Parent pass: '{child['name']}' → sub-theme of '{parent['name']}'",
                    detail=detail,
                )
            elif v == "INVERTED":
                counts["inverted"] += 1
                await _parent_pass_cooldown(child, parent, reason,
                                            PARENT_PASS_INVERTED_COOLDOWN_DAYS, "INVERTED")
                await log_audit_event(
                    THEME_PARENT_PASS_INVERTED,
                    summary=(f"Parent pass: adjudicator says the BROADER '{parent['name']}' actually "
                             f"sits inside '{child['name']}' — no link written"),
                    detail=detail,
                )
            elif v in ("PEERS", "UNRELATED"):
                counts["no_containment"] += 1
                await _parent_pass_cooldown(child, parent, reason, MERGE_DISTINCT_COOLDOWN_DAYS, v)
                await log_audit_event(
                    THEME_PARENT_PASS_DISTINCT,
                    summary=(f"Parent pass: '{child['name']}' vs '{parent['name']}' {v} — no "
                             f"containment, {MERGE_DISTINCT_COOLDOWN_DAYS}d pair cooldown"),
                    detail=detail,
                )
            else:
                counts["error"] += 1
                await log_audit_event(
                    THEME_PARENT_PASS_ERROR,
                    summary=f"Parent pass: adjudication failed for '{child['name']}' × '{parent['name']}'",
                    detail=str(verdict)[:500],
                )
        await log_audit_event(
            THEME_PARENT_PASS_RAN,
            summary=(f"Parent pass: {len(cands)} candidate(s) adjudicated — {counts['linked']} linked, "
                     f"{counts['no_containment']} no containment (peers/unrelated), "
                     f"{counts['inverted']} inverted, {counts['error']} error"
                     + (" · industries unreadable: only shared-stock pairs asked"
                        if industries_unreadable else "")),
            detail="\n".join(
                f"'{c['child']}' → '{c['parent']}' [{c.get('verdict')}] {c['why']}" for c in cands
            ) or "no childless theme had an eligible same-ecosystem candidate tonight",
        )
    except Exception as e:
        logger.error(f"[parent pass] failed — completed links kept, rest skipped: {e}")
        try:
            await log_audit_event(
                THEME_PARENT_PASS_ERROR,
                summary="Parent pass failed mid-run — completed links kept, rest skipped",
                detail=f"{type(e).__name__}: {e}",
            )
        except Exception:  # loud-ok: audit-of-audit fallback — the failure is already logger.error'd
            pass
    return cands


async def run_theme_engine(
    trade_date: date | None = None,
    clusters: list[dict] | None = None,
) -> tuple[list[dict], list[dict]]:
    """
    Run the full theme update cycle:
    1. Re-score existing active themes (with pruning)
    2. Assign uncovered stocks to existing themes
    3. Discover new themes from remaining uncovered RS leaders
    4. Persist results

    Returns (themes, changelog) where changelog tracks all membership changes.
    """
    today = trade_date or et_today()
    today_str = today.strftime("%Y-%m-%d")
    changelog: list[dict] = []

    # --- Preflight: verify Perplexity is reachable before touching any theme data ---
    # A 401/402 from Perplexity causes news_score=0 for EVERY theme, which produces
    # smooth_delta ≈ -30 and flips all themes to Fading in a single run.
    # Abort early and alert rather than silently corrupting the theme state.
    try:
        await _preflight_perplexity()
    except PerplexityUnavailableError as e:
        error_msg = str(e)
        logger.error(f"[theme engine] ABORTING — {error_msg}")
        # Surface to Telegram immediately — this is a critical, actionable failure
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            await send_telegram_message(
                f"🚨 *Theme Engine ABORTED*\n\n"
                f"{error_msg}\n\n"
                f"No theme data was updated. Add API credits then send *rerun theme engine* to retry."
            )
        except Exception as _tg_err:
            logger.warning("Theme Engine ABORTED Telegram NOT sent: %s", _tg_err)
        await log_audit_event(
            "theme_engine_aborted",
            summary=f"Theme engine aborted — Perplexity unavailable",
            detail=error_msg,
        )
        raise  # propagate to caller (scheduler adds to failures, _handle_theme_only shows error)

    logger.info("Theme engine: fetching top RS stocks + velocity + turners...")
    leaders, velocity_all, turners_all = await asyncio.gather(
        get_rs_leaders(today_str, limit=ASSIGN_POOL_CEILING),  # #476: 60→200 so the RS-floor assignment pool has candidates (discovery still uses [:40])
        get_rs_velocity(today_str, min_rs=THEME_RS_MIN, limit=30),
        get_rs_turners(today_str, max_rs_4w_ago=30.0, min_consecutive_weeks=3, limit=30),
    )

    if not leaders:
        logger.warning("Theme engine: no RS data — run RS engine first")
        return [], []

    # ── Theme consolidation Phase 1 (operator-ruled 2026-07-27): resolve the
    # birth-gate mode ONCE per run (mi_safeguard_state, fail-closed 'off' —
    # db.BIRTH_GATE_MODES; 4 states since the 2026-09-13 split). 'off' ⇒ every
    # branch below is skipped and the run is byte-identical to today (pinned by
    # tests/test_theme_birth_gate.py). 'observe' ⇒ the gate COMPUTES + RECORDS
    # its verdict on every new birth but acts on nothing — themes are born
    # exactly as today (also pinned; the a/a2 fold below is an ACT, so it is
    # 'on'-only). 'dedup_only' ⇒ the gate acts on `join` verdicts ONLY (Step
    # 3a.5); the a/a2 fold stays OFF because shadow_v2 still runs in that mode
    # and supplies those cohorts — folding too would double-discover them.
    # 'on' ⇒ (a) the ADR-0007 a/a2 selectors (accelerators + recovery-slope) —
    # which previously existed ONLY in the retired shadow_v2 pass — feed Lane-1
    # discovery (the port ships BEFORE the stream retirement so nothing is
    # lost), and (b) every NEW discovered theme must clear the ONE birth gate
    # before it can persist.
    birth_gate_mode = await get_theme_birth_gate_mode()
    birth_gate_on = birth_gate_mode == "on"   # the a/a2 fold — 'on' ONLY (see above)
    accelerators: list[dict] = []
    recovery: list[dict] = []
    if birth_gate_on:
        from agents.market_intelligence.db import (
            get_rs_accelerators, get_rs_recovery_slope,
        )
        accelerators, recovery = await asyncio.gather(
            get_rs_accelerators(today_str),
            get_rs_recovery_slope(today_str),
        )

    # Enrich with sector data (concurrent, rate-limited by semaphore)
    async def _enrich_sector(stock: dict) -> None:
        if not stock.get("sector"):
            async with _SECTOR_SEM:
                stock["sector"] = await _get_sector(stock["ticker"])

    # ADR 0007 (c): enrich sector for ALL discovery candidate pools (uncovered/
    # velocity/turners + future accelerators), not just the top-60 `leaders`. A
    # candidate with a blank sector is unclusterable — the drone/software leaders
    # below the top-60 cut were all blank-sector on 5/28. _enrich_sector no-ops on
    # already-set sectors, so this only fetches the genuinely-blank ones.
    _enrich_pool = _all_candidate_pool(leaders, velocity_all, turners_all)
    if birth_gate_on:
        # a/a2 port: enrich sector + (below) descriptions for the selector pools
        # too — same shape run_theme_discovery_shadow used (an undescribed or
        # blank-sector candidate is silently unclusterable). No-op when OFF.
        _enrich_pool = _enrich_pool + list(accelerators) + list(recovery)
    logger.info(f"Theme engine: enriching sector for {len(_enrich_pool)} candidate-pool stocks...")
    await asyncio.gather(*[_enrich_sector(s) for s in _enrich_pool])

    stocks_by_ticker = {s["ticker"]: s for s in leaders}

    # --- Step 0.5: Ensure every discovery candidate has a description before clustering ---
    # Fetches from yfinance + Claude Haiku for any stock missing one, persists to DB.
    # Stocks that still have no description after this step are excluded from clustering.
    # ADR 0007 (c2): cover ALL candidate pools, not just leaders — a velocity/turner/
    # accelerator candidate with no description is silently dropped from discovery
    # (`_discover_new_themes` ~line 2356), so an igniting name below the top-60 leader
    # cut (RCAT/AVAV/ONDS on 5/28) never reaches clustering. `_ensure_descriptions`
    # dedups + early-returns on already-described, so the wider list is cheap.
    await _ensure_descriptions(
        list({s["ticker"] for s in _enrich_pool})  # same pool the sector-enrich above built
    )

    # --- Step 1: Re-score existing themes (concurrent, Tavily rate-limited by semaphore) ---
    existing = await get_active_themes()
    await _emit_load_diagnostic(existing, today)
    # #655 rule B one-night wait (2026-10-05): last night's member counts, snapshotted BEFORE the
    # rescore gather below — Step 2a.6 retires only a theme that was already under 3 then.
    prior_member_counts = _prior_member_counts(existing, today)

    # --- Step 1.1: Ensure existing theme members also have descriptions ---
    # _ensure_descriptions above only covers top RS leaders. Stocks already in themes
    # are excluded from uncovered_stocks and never get described — so _validate_theme_membership
    # silently skips them (no description = not validated = never removed even if wrong).
    existing_theme_tickers = list({tk for t in existing for tk in (t.get("tickers") or [])})
    await _ensure_descriptions(existing_theme_tickers)

    # Fetch RS data for existing theme tickers not in top leaders
    # This prevents strong themes (Optical, AI Memory) from going Fading
    # just because their constituents aren't in the top 60 by RS composite.
    from agents.market_intelligence.db import get_rs_for_tickers, get_sectors_batch
    existing_tickers = set()
    for t in existing:
        existing_tickers.update(t.get("tickers") or [])
    missing_tickers = [tk for tk in existing_tickers if tk not in stocks_by_ticker]
    if missing_tickers:
        theme_rs = await get_rs_for_tickers(today_str, missing_tickers)
        # Use persistent sector cache (mi_ticker_overrides) so the sector outlier check
        # works even when a stock dips below the RS engine's top-300 enrichment cutoff.
        cached_sectors = await get_sectors_batch(list(theme_rs.keys()))
        for tk, rs_data in theme_rs.items():
            stocks_by_ticker[tk] = {
                "ticker": tk,
                "rs_composite": rs_data.get("rs_composite", 0),
                "rs_1m": rs_data.get("rs_1m", 0),
                "rs_3m": rs_data.get("rs_3m", 0),
                "rs_6m": rs_data.get("rs_6m", 0),
                "sector": cached_sectors.get(tk, "Unknown"),
            }
        logger.info(f"Theme engine: fetched RS for {len(theme_rs)} existing theme tickers not in top leaders")

    logger.info(f"Theme engine: re-scoring {len(existing)} existing themes...")

    # Load persistent exclusions once — passed to rescore + assign to prevent re-entry
    theme_exclusions = await get_all_theme_exclusions()
    if theme_exclusions:
        total_excl = sum(len(v) for v in theme_exclusions.values())
        logger.info(f"Theme engine: loaded {total_excl} persistent ticker exclusions across {len(theme_exclusions)} themes")

    # #217: fetch the operator-protected set ONCE per run (was one DB query per
    # theme inside validation's shield). Safe to fetch early — protection never
    # expires and nothing in this run adds protected pairs (only the operator's
    # /bypass does). Fail-open: on error pass None so the per-theme fallback
    # (and its own fail-open) behaves exactly as before.
    try:
        protected_set: set[tuple[str, str]] | None = await get_operator_protected_set()
    except Exception as e:
        logger.warning(f"Theme engine: operator-protected set prefetch failed — per-theme fallback will retry: {e}")
        protected_set = None

    # #727: his promotions inside their 3-night window are exempt from the Arm A dissolve, so the
    # exemption set is read ONCE here, BEFORE the rescore, and reused by the sector filter + merges.
    operator_exempt = await _load_operator_exempt(today)

    # #651 pages (2026-12-03): his pending "rename our theme" requests + the names he already
    # chose, read ONCE. A theme with neither gets exactly the call it got before.
    operator_renames = await _load_operator_renames()

    def _operator_rename_kw(theme_name: str) -> dict:
        kw: dict = {}
        if theme_name in operator_renames.requests:
            kw["operator_rename_to"] = operator_renames.requests[theme_name]
        if operator_renames.protects(theme_name, today):
            kw["operator_named"] = True
        return kw

    # Weekly seeds (toggle `theme_weekly_seeds`, ships OFF, fail-closed) — read ONCE, here, because
    # F1(b) (2026-12-03) needs tonight's weekly top 50 in the rescore below: a SEED-BORN theme's
    # members on it count as strong. The same list is reused by the seed pool (Step 1.9). OFF = no
    # query and every rescore gets the pre-F1 call. A failed read is audited; seed-born themes are
    # then staged as before for the night (and the seed pool retries its own read).
    weekly_seeds_on = await get_theme_weekly_seeds_enabled()
    weekly_tonight: list[dict] | None = None
    weekly_strong: set[str] | None = None
    if weekly_seeds_on:
        try:
            weekly_tonight = list(await get_rs_weekly_leaders(today_str))
            weekly_strong = {str(r.get("ticker") or "").upper() for r in weekly_tonight} - {""}
        except Exception as e:  # loud-ok: fail-open — seed-born themes staged pre-F1 tonight, audited
            logger.warning(f"Theme engine: weekly top-50 read for F1 staging failed: {type(e).__name__}: {e}")
            await log_audit_event(
                THEME_WEEKLY_SEEDS_FAILED,
                summary=f"weekly top-50 read for seed-born staging raised ({type(e).__name__}) — staged pre-F1 tonight",
                detail=f"{type(e).__name__}: {e}",
            )
            weekly_tonight, weekly_strong = None, None

    def _weekly_kw(theme: dict) -> dict:
        if weekly_strong is not None and theme.get("seed_born"):
            return {"weekly_strong": weekly_strong}
        return {}

    rescore_results = await asyncio.gather(*[
        _rescore_existing_theme(theme, stocks_by_ticker, today, theme_exclusions=theme_exclusions,
                                protected=protected_set, operator_exempt=operator_exempt,
                                **_operator_rename_kw(theme["name"]), **_weekly_kw(theme))
        for theme in existing
    ])

    updated_themes: list[dict] = []
    covered_tickers: set[str] = set()
    for theme_result, prune_log in rescore_results:
        changelog.extend(prune_log)
        if theme_result is not None:
            updated_themes.append(theme_result)
            # Cover tickers from ALL stages including Fading — prevents a stock
            # removed by validation from being immediately re-assigned as "uncovered"
            # in the same run. Fading tickers shouldn't attract new assignment either.
            covered_tickers.update(theme_result.get("tickers") or [])

    # #214 (2026-08-26): themes the rescore pass deliberately RENAMED. Their old names
    # drop out of `updated_names` and would otherwise read as retirements everywhere
    # downstream — a false "theme retired" line in the operator's nightly state message,
    # and an engine-drop tombstone with no successor pointer. Map old -> new once here and
    # use it for both.
    renamed_map: dict[str, str] = {
        e["old_name"]: e["new_name"] for e in changelog
        if e.get("type") in ("theme_renamed_on_mass_flag", "theme_renamed_by_operator")
    }
    # His renames applied tonight (new -> old): `_save_themes` writes these edges with the
    # `operator_rename` mechanism, and the tombstone note below says whose rename it was.
    operator_renames.tonight = {
        e["new_name"]: e["old_name"] for e in changelog
        if e.get("type") == "theme_renamed_by_operator"
    }

    # Log retirements
    existing_names = {t["name"] for t in existing}
    updated_names = {t["name"] for t in updated_themes}
    for name in existing_names - updated_names:
        if name in renamed_map:
            continue   # #214 — renamed, not retired
        orig = next((t for t in existing if t["name"] == name), None)
        if orig:
            changelog.append({
                "type": "theme_retired",
                "theme": name,
                "tickers": list(orig.get("tickers") or []),
            })

    # --- Step 1.5 (ADR 0025 Arm A, #274): retro-sweep flagged 2-member pairs ---
    # Behind THEME_MERGE_ARM (no-op when off). Dissolved themes drop from
    # emission here and get their synthetic Retired row in the engine-drop pass
    # below. Their tickers stay in covered_tickers this run, so the survivor is
    # released to the discovery pools NEXT run (per the ADR).
    updated_themes = await _retro_sweep_flagged_pairs(updated_themes, changelog, operator_exempt)

    # --- Step 2: Find uncovered RS leaders + elite covered for sub-theme splits ---

    # Build theme membership lookup: ticker → theme name
    ticker_to_theme: dict[str, str] = {}
    for t in updated_themes:
        if t["stage"] != "Fading":
            for tk in (t.get("tickers") or []):
                ticker_to_theme[tk] = t["name"]

    # Tickers just removed by validation this run — don't re-assign them to any theme
    # in the same run or they'll be immediately put back where they were just kicked from.
    revalidated_out = {e["ticker"] for e in changelog if e.get("type") == "ticker_revalidated_out"}
    if revalidated_out:
        logger.info(f"Theme engine: excluding {revalidated_out} from uncovered pool (just revalidated out)")

    uncovered, assignment_pool = _build_theme_pools(
        leaders, covered_tickers, revalidated_out)
    logger.info(f"Theme engine: {len(uncovered)} uncovered RS leaders (discovery) · "
                f"{len(assignment_pool)} assignment candidates (RS≥{ASSIGN_POOL_RS_FLOOR:.0f}, #476)")

    # ── #491 M2: seeded assignment-pool exemption (2026-08-05, operator-approved D1) ──
    # Admission decision + scope rationale live in _seeded_pool_admissions (pure) and
    # db.SEEDED_ASSIGN_SOURCES (fork F-D: two seeded sources, never a raw RS band).
    # ASSIGNMENT pool only — discovery stays top-40 untouched; downstream walls
    # (global ban filter, pair-cooldown prompt constraint, post-assignment F4
    # validation, exclusions) all apply unchanged because admitted names enter the
    # standard pool. Window = LANE2_WINDOW_TRADING_DAYS trading days, PRIOR sessions
    # only (tonight's lane rows are written after this run — scheduler step 5c).
    # Fail-open on the fetch: a broken read costs one night of the exemption, never
    # the run.
    try:
        seeded_triggers = await get_seeded_assignment_tickers(
            _lane2_window_start(today), today)
    except Exception as e:
        logger.warning(f"Theme engine: seeded-pool fetch failed — "
                       f"no M2 exemption this run (#491): {e}")
        seeded_triggers = {}
    if seeded_triggers:
        m2_candidates = _seeded_pool_admissions(
            seeded_triggers, covered_tickers, revalidated_out,
            {s["ticker"] for s in assignment_pool})
        m2_admitted: list[str] = []
        if m2_candidates:
            # The exemption's whole point: the score row is fetched EXPLICITLY from
            # mi_stock_scores — a seeded name needs no leaders-fetch rank and no
            # floor clearance. No score row at all ⇒ nothing to show the LLM ⇒ skip.
            m2_rs = await get_rs_for_tickers(today_str, m2_candidates)
            m2_sectors = await get_sectors_batch(
                [tk for tk in m2_candidates if tk in m2_rs and tk not in stocks_by_ticker])
            for tk in m2_candidates:
                rs_row = m2_rs.get(tk)
                if not rs_row:
                    continue
                stock = stocks_by_ticker.get(tk) or {
                    "ticker": tk,
                    "rs_composite": rs_row.get("rs_composite", 0) or 0,
                    "rs_1m": rs_row.get("rs_1m", 0) or 0,
                    "rs_3m": rs_row.get("rs_3m", 0) or 0,
                    "rs_6m": rs_row.get("rs_6m", 0) or 0,
                    "sector": m2_sectors.get(tk, "Unknown"),
                }
                stocks_by_ticker.setdefault(tk, stock)
                assignment_pool.append(stock)
                m2_admitted.append(tk)
        if m2_admitted:
            _m2_lines = []
            for tk in m2_admitted:
                trg = seeded_triggers.get(tk) or {}
                _m2_lines.append(
                    f"{tk} (RS {(m2_rs.get(tk) or {}).get('rs_composite', 0) or 0:.0f}) "
                    f"← {trg.get('source', '?')} '{trg.get('name', '?')}' {trg.get('run_date', '?')}")
            logger.info(f"Theme engine: #491 M2 admitted {len(m2_admitted)} seeded "
                        f"ticker(s) to the assignment pool past the RS floor: {m2_admitted}")
            if len(m2_admitted) > 15:
                # §4.4's "~15/night by construction" bound — a fat lane night is a
                # finding to surface, never a reason to silently cap or drop names.
                logger.warning(f"Theme engine: #491 M2 admissions ({len(m2_admitted)}) "
                               f"exceed the design's ~15/night bound — investigate lane volume")
            await log_audit_event(
                "seeded_pool_admission",
                summary=f"#491 M2: {len(m2_admitted)} seeded ticker(s) admitted to the "
                        f"assignment pool past the RS floor",
                detail="\n".join(_m2_lines),
            )

    # ── a/a2 selector port (Phase 1, flag ON only): fold accelerators +
    # recovery-slope candidates into the DISCOVERY pool — the same
    # covered/revalidated/THEME_RS_MIN filters the shadow pass applied
    # (run_theme_discovery_shadow step 4). They deliberately do NOT join the
    # assignment pool (discovery-only, matching the shadow's semantics: these
    # selectors exist to surface igniting cohorts, not to force-assign
    # singletons). OFF ⇒ this block is dead and `uncovered` is byte-identical.
    if birth_gate_on and (accelerators or recovery):
        _seen_unc = {s["ticker"] for s in uncovered}
        _n_folded = 0
        for s in [*accelerators, *recovery]:
            tk = s["ticker"]
            if tk in covered_tickers or tk in revalidated_out or tk in _seen_unc:
                continue
            if (s.get("rs_composite") or s.get("rs_now") or 0) >= THEME_RS_MIN:
                _seen_unc.add(tk)
                uncovered.append(s)
                stocks_by_ticker.setdefault(tk, s)
                _n_folded += 1
        logger.info(
            f"Theme engine: a/a2 port folded {_n_folded} selector candidate(s) into discovery "
            f"(accelerators={len(accelerators)}, recovery_slope={len(recovery)}; birth-gate ON)")

    # Elite covered: RS 80+ stocks already in themes — sent to Claude for
    # sub-theme analysis. These are strong enough to warrant checking if
    # their current theme assignment is the best fit.
    elite_covered = []
    for s in leaders[:40]:
        if (s["ticker"] in covered_tickers
                and s.get("rs_composite", 0) >= 80):
            s_copy = dict(s)
            s_copy["_current_theme"] = ticker_to_theme.get(s["ticker"], "")
            elite_covered.append(s_copy)
    logger.info(f"Theme engine: {len(elite_covered)} elite covered stocks for sub-theme analysis")

    # Filter velocity to stocks not already covered by active themes
    velocity_leaders = [s for s in velocity_all if s["ticker"] not in covered_tickers]
    logger.info(f"Theme engine: {len(velocity_leaders)} velocity accelerators for discovery")

    # Filter turners to stocks not already covered by active themes
    turners = [s for s in turners_all if s["ticker"] not in covered_tickers]
    logger.info(f"Theme engine: {len(turners)} rotation candidates (turners) for discovery")

    # Merge uncovered pools — velocity/turners may overlap with uncovered RS leaders
    all_uncovered_tickers = {s["ticker"] for s in uncovered}
    for s in [*velocity_leaders, *turners]:
        if s["ticker"] not in all_uncovered_tickers:
            stocks_by_ticker.setdefault(s["ticker"], {
                "ticker": s["ticker"],
                "rs_composite": s.get("rs_now", 0),
                "sector": s.get("sector", "Unknown"),
            })

    # Global ticker ban — pulled once and reused for both assignment + discovery.
    # Tickers that have been validation-removed from ≥ N distinct themes in the
    # last D days are treated as untrusted: their description has been pattern-
    # matching into hallucinated themes faster than per-(theme, ticker) cooldowns
    # can fence them off.
    globally_banned_map = await get_globally_banned_tickers(
        min_distinct_themes=_GLOBAL_BAN_THRESHOLD,
        lookback_days=_GLOBAL_BAN_LOOKBACK_DAYS,
    )
    globally_banned: set[str] = set(globally_banned_map.keys())
    if globally_banned:
        logger.info(
            f"Theme engine: {len(globally_banned)} globally-banned tickers "
            f"(≥{_GLOBAL_BAN_THRESHOLD} theme rejections in {_GLOBAL_BAN_LOOKBACK_DAYS}d): "
            f"{sorted(globally_banned)}"
        )
        # One roll-up audit row per run, not one per ticker — banned set changes slowly
        # and per-ticker rows would balloon mi_audit_log without adding signal.
        detail_lines = [
            f"{tk}: {', '.join(sorted(themes))}"
            for tk, themes in sorted(globally_banned_map.items())
        ]
        await log_audit_event(
            "global_ticker_ban_active",
            summary=f"{len(globally_banned)} tickers globally banned from theme assignment",
            detail="\n".join(detail_lines),
        )

    # --- Weekly-leader SEED POOL (operator ruling 2026-12-03, PQC flagged; toggle
    # `theme_weekly_seeds`, ships OFF, fail-closed) ---
    # The dashboard's unthemed one-week leaders, under $5 included, become extra DISCOVERY
    # candidates behind the 2-session / 3-name guard. Discovery ONLY: they never enter
    # `assignment_pool` or `elite_covered`, the $5 scoring floor (rs_engine.MIN_PRICE) is
    # untouched, and OFF leaves `weekly_seeds=None` — no query, no pool, no prompt block, no
    # audit key: the run is byte-identical. Placed BEFORE the co-movement context load so the
    # tape prices the seeds. SSoT: docs/architecture/theme_engine.md 2026-12-03 (weekly seeds).
    weekly_seeds: list[dict] | None = None
    if weekly_seeds_on:   # read once before the rescore (F1(b))
        weekly_seeds = await _load_weekly_seeds(
            today_str, covered_tickers, revalidated_out, globally_banned,
            {s["ticker"] for s in [*uncovered, *velocity_leaders, *turners]},
            stocks_by_ticker, tonight_prefetched=weekly_tonight)
        logger.info(f"Theme engine: {len(weekly_seeds)} weekly-leader seeds for discovery")

    # --- Step 2a: Carryforward deterministic-remove pass (2026-05-15) ---
    # Closes the adds/removes asymmetry. The theme engine ADDS daily
    # (assignment + discovery) but previously only REMOVED via LLM validation
    # on Mon/Wed/Fri. Banned/cooldown/outlier tickers in carryforward
    # survived every non-validation day, letting wrong members persist for
    # weeks (Satellite-biotech 2026-05-15 incident, 4 tickers cycling for
    # ~3 weeks). Strip those members here, EVERY run, BEFORE assignment.
    #
    # STRIP-ONLY: retirement deferred to existing post-assignment logic so
    # a theme can be refilled by the LLM in this same run.
    #
    # #217 note: this fetch is deliberately NOT hoisted next to the
    # protected-set prefetch — it must run AFTER the rescore pass, whose
    # Mon/Wed/Fri validation ADDS cooldowns that this filter and the
    # assignment prompt below must see (same-run re-assignment guard).
    cooldown_set = await get_cooldown_set()

    # ── Membership test context (2026-09-13, OPERATOR-SIGNED): ONE closes read per run ──
    # The toggle is read once and the price context built once, then handed to the three
    # sites that used to ask the sector label (carryforward strip, assignment, birth strip).
    # `comove_ctx=None` — toggle OFF or the read failed — is the pre-change engine at every
    # site (fail SAFE to the sector test; the loader already audited why).
    comove_ctx: ComoveContext | None = None
    if await _read_assign_comove_toggle():
        comove_ctx = await _load_comove_context(
            _comove_universe_for(leaders, velocity_all, turners_all, updated_themes, clusters,
                                 assignment_pool, weekly_seeds),
            today)
    else:
        logger.info("Theme membership test: co-movement toggle OFF — sector test decides tonight")

    # #657 SHAPE A (2026-09-25, OPERATOR-SIGNED "Yes to both") — operator 2026-09-13 was "swap
    # job 1 and leave job 2"; #657 measured the consequence he asked to be filed: 16 of 21
    # cross-sector names the tape admitted since 09-13 were stripped by this filter's sector-label
    # arm within 7 days (observed 1-3), a loop. Passing comove_ctx here can ONLY re-judge a
    # SINGLETON-sector member — it can never evict a same-sector member, so it strips at most
    # what the label already strips tonight; on the 09-25 board it keeps 7 of 8 singleton-sector
    # members and removes 1 (AGRO, 0.09, which the label removes anyway). `comove_ctx=None`
    # (toggle off / context load failed) is the byte-identical pre-change path. See
    # docs/architecture/theme_engine.md change log 2026-09-25.
    #
    # #655 (c) + #727 (a): the names the operator promoted within their first 3 theme nights, read
    # ONCE per run before the rescore (hoisted again 2026-11-26 for the Arm A exemption) and shared by this
    # filter's sector arm and both merge passes (Pass 1.5 does not absorb them). Fail-open: a read
    # error = nothing exempt tonight + a `theme_pass1_5_operator_exempt_error` row.
    await _apply_carryforward_deterministic_filter(
        updated_themes, globally_banned, cooldown_set, stocks_by_ticker,
        comove_ctx=comove_ctx,
        as_of=today,          # #671 arm 4: a bought-out name leaves the themes it is ALREADY in
        operator_exempt=operator_exempt,   # #727 (a): his promotion's first 3 nights skip the sector arm
    )

    # --- Step 2a.5: RE-HOMING PASS (#491, 2026-10-03, operator-signed "Rec on all") ---
    # Custody by the tape: a covered member the tape says is misfiled (G2's signed shape, or a
    # home too thin to read + another theme >= the bar) is offered to the assignment judgement
    # against the non-Fading board; a confirmed fit MOVES it (append + strip + 14d cooldown on
    # the old home). Runs on the strip-cleaned board, BEFORE Step 2b so a moved name is covered
    # by its new home when the pool is judged. The tape is the only trigger: no context ->
    # no pass (checked FIRST, before the toggle read). Toggle `theme_rehome_pass` DEFAULT ON;
    # OFF = this block is dead and the run is byte-identical. The section header above
    # `_rehome_candidates` carries the design; SSoT docs/architecture/theme_engine.md 2026-10-03.
    rehome_on = False
    rehome_state: dict = {}
    if comove_ctx is not None:
        rehome_on = await _read_rehome_toggle()
        if rehome_on:
            try:
                await _run_rehome_pass(
                    updated_themes, stocks_by_ticker, comove_ctx,
                    theme_exclusions=theme_exclusions, globally_banned=globally_banned,
                    cooldown_set=cooldown_set, protected=protected_set, changelog=changelog,
                    rehome_state=rehome_state)
            except Exception as e:  # loud-ok: a failed pass must not take the nightly down; audited + logged, nothing moved
                logger.error(f"Re-homing pass FAILED — no moves tonight: {type(e).__name__}: {e}", exc_info=True)
                await log_audit_event(
                    "theme_rehome_pass_error",
                    summary=f"Re-homing pass raised — no moves tonight ({type(e).__name__})",
                    detail=f"{type(e).__name__}: {e}",
                )
        else:
            logger.info("Re-homing pass: toggle OFF — no moves tonight")

    # --- Step 2a.6: SMALL-FADING RETIRE (#655 rule B, 2026-10-04, operator "aligned") ---
    # AFTER re-homing (2a.5) on purpose: only what re-homing could not place is retired. The rule,
    # evidence and toggle are in the section header above `_retire_small_fading_themes`.
    try:
        updated_themes = await _retire_small_fading_themes(
            updated_themes, changelog, prior_member_counts)
    except Exception as e:  # loud-ok: a failed pass must not take the nightly down; audited + logged, nothing retired
        logger.error(f"Small-Fading retire pass FAILED — nothing retired by it tonight: "
                     f"{type(e).__name__}: {e}", exc_info=True)
        await log_audit_event(
            THEME_SMALL_FADING_RETIRE_ERROR,
            summary=f"Small-Fading retire pass raised — nothing retired by it tonight ({type(e).__name__})",
            detail=f"{type(e).__name__}: {e}",
        )

    # --- Step 2b: Assign uncovered stocks to existing themes ---
    # #476: assignment runs on the WIDER assignment_pool (RS-floor); discovery
    # below keeps the narrow top-40 `uncovered` MINUS whatever got assigned
    # (assignment-only widen — the wider pool never leaks into discovery).
    # The wider pool reaches below the top-60 the enrich pass described, so
    # ensure descriptions here (dedup + early-return makes it cheap) — the
    # assignment fn SILENTLY DROPS undescribed names, so this is load-bearing.
    if assignment_pool:
        await _ensure_descriptions([s["ticker"] for s in assignment_pool])
    if assignment_pool and updated_themes:
        _remaining, assign_log = await _assign_uncovered_to_themes(
            assignment_pool, updated_themes, stocks_by_ticker,
            theme_exclusions=theme_exclusions,
            globally_banned=globally_banned,
            cooldown_set=cooldown_set,
            protected=protected_set,
            comove_ctx=comove_ctx,
        )
        changelog.extend(assign_log)
        _assigned = {c["ticker"] for c in assign_log if c.get("type") == "ticker_assigned"}
        uncovered = [s for s in uncovered if s["ticker"] not in _assigned]
        if weekly_seeds:
            # A weekly leader that ALSO clears the assignment pool's RS floor (it has started to score)
            # was just placed in an existing theme: it is covered now, so it is no longer a seed.
            weekly_seeds = [s for s in weekly_seeds if s["ticker"] not in _assigned]
        logger.info(f"Theme engine: {len(assign_log)} stocks assigned to existing themes "
                    f"({len(_assigned)} distinct), {len(uncovered)} remaining uncovered (discovery)")

    # --- Step 3: Discover new themes ---
    new_raw: list[dict] = []
    has_enough = (len(uncovered) >= NEW_THEME_MIN_STOCKS
                  or len(velocity_leaders) >= NEW_THEME_MIN_STOCKS
                  or len(turners) >= NEW_THEME_MIN_STOCKS
                  or len(elite_covered) >= NEW_THEME_MIN_STOCKS
                  or len(weekly_seeds or []) >= NEW_THEME_MIN_STOCKS)
    if has_enough:
        await _ensure_cluster_member_descriptions(clusters)
        new_raw = await _discover_new_themes(
            uncovered, updated_themes, stocks_by_ticker,
            velocity_leaders, turners, elite_covered,
            theme_exclusions=theme_exclusions,
            correlation_clusters=clusters,
            globally_banned=globally_banned,
            comove_ctx=comove_ctx,
            weekly_seeds=weekly_seeds,
        )
        logger.info(f"Theme engine: {len(new_raw)} new themes discovered")
        if weekly_seeds:
            # 3-name guard (the ruling's): a theme holding any seed needs >= 3 members AFTER the
            # birth strips ran inside discovery. Before scoring, so a dropped group costs no news call.
            new_raw = await _apply_weekly_seed_guard(
                new_raw, {s["ticker"] for s in weekly_seeds}, "after discovery")

    new_themes: list[dict] = await asyncio.gather(*[
        _score_new_theme(raw, stocks_by_ticker, today)
        for raw in new_raw
    ])

    # Phase 1: Name inheritance — if a newly discovered theme's tickers closely match a
    # recently retired theme (Jaccard >= 0.4), inherit the old name so themes don't drift
    # after a brief retirement. _get_theme_history already implements the Jaccard fallback.
    #
    # #214 GUARD (2026-06-09, residual fired night one): do NOT inherit a name that was
    # recently MASS-EVICTED by validation — that signature means the NAME was narrower
    # than the cluster it labeled (validation correctly stripped members the name
    # excluded). Inheriting it resurrects the defect: on 6/9 the first run on the
    # breadth-rule prompt discovered 'U.S. Shale & Onshore E&P' (correct), but Jaccard
    # inheritance renamed the cohort back to 'Pure-Play Hydraulic Fracturing &
    # Completion Services' (12 majors evicted 6/8), restarting the eviction churn.
    # Fail-open: a guard error never blocks inheritance.
    for nt in new_themes:
        history = await _get_theme_history(nt["name"], days=30, tickers=list(nt.get("tickers") or []))
        if history:
            old_name = history[0]["name"]
            # 2026-12-03: a name the operator renamed AWAY is never brought back — inherit
            # the name he ended on instead (unless that theme is on tonight's board already).
            _his_name = operator_renames.final_name(old_name)
            if _his_name != old_name:
                if _his_name in {t["name"] for t in updated_themes}:
                    logger.info(f"[name inheritance] '{nt['name']}': '{old_name}' was renamed "
                                f"by the operator to '{_his_name}', which is live — keeping the new name")
                    continue
                old_name = _his_name
            if old_name != nt["name"]:
                if await _name_recently_mass_evicted(old_name):
                    logger.info(
                        f"[name inheritance] BLOCKED '{nt['name']}' ← '{old_name}': "
                        f"donor name was recently mass-evicted (#214) — keeping the new name"
                    )
                    await log_audit_event(
                        "name_inheritance_blocked",
                        summary=(f"Kept '{nt['name']}' — inheritance from mass-evicted "
                                 f"'{old_name}' blocked (#214 name-narrower-than-cluster)"),
                        detail=f"Tickers: {', '.join(nt.get('tickers') or [])}",
                    )
                    continue
                logger.info(f"[name inheritance] '{nt['name']}' → '{old_name}' (Jaccard match with retired theme)")
                nt["name"] = old_name

    # --- Step 3a.5: ONE BIRTH GATE (theme consolidation Phase 1; mode observe|dedup_only|on) ---
    # Runs AFTER name-inheritance (gate the FINAL name) and BEFORE the #266
    # birth validation (deterministic + cheap first; the LLM validator only
    # sees gate-passers). Join-or-new vs today's board + the 14d candidate
    # ledger, two-sighting bar, derived RS floor (level-OR-rising) — see
    # theme_birth_gate.py. Names already live on the board are RE-EMISSIONS,
    # not births — they pass through untouched (the merge passes own them),
    # which is one leg of the existing-live-themes-are-untouched guarantee.
    # Mode semantics: 'off' ⇒ this block is dead and new_themes is
    # byte-identical. 'observe' ⇒ every verdict is computed + recorded (ledger
    # + audit) but new_themes is NEVER filtered — the forward-evidence state.
    # 'dedup_only' ⇒ only `join` verdicts are filtered out (the cohort already
    # lives on the board under another name); held verdicts are born exactly as
    # in observe. 'on' ⇒ only gate-passing births persist. Which verdicts act
    # per mode is the ONE table theme_birth_gate.BIRTH_GATE_ACTED_OUTCOMES,
    # shared with promote_shadow_themes.
    if birth_gate_mode != "off" and new_themes:
        from agents.market_intelligence.theme_birth_gate import (
            BIRTH_GATE_LEDGER_DAYS, audit_gate_outcomes, evaluate_birth, gate_acts_on,
        )
        from agents.market_intelligence.db import get_recent_birth_candidates
        _gate_ledger = await get_recent_birth_candidates(days=BIRTH_GATE_LEDGER_DAYS)
        _rs_map = {
            tk: s.get("rs_composite") for tk, s in stocks_by_ticker.items()
            if s.get("rs_composite") is not None
        }
        _live_names = {t["name"] for t in updated_themes}
        _gate_passed: list[dict] = []
        _gate_outcomes: list[dict] = []
        _join_carry: dict[str, list[str]] = {}   # #491 feeder (iii): join target -> novel uncovered members
        _seed_set = {s["ticker"] for s in (weekly_seeds or [])}   # empty when the seed toggle is OFF
        for nt in new_themes:
            if nt["name"] in _live_names:
                _gate_passed.append(nt)  # re-emission of a live name, not a birth
                continue
            res = await evaluate_birth(
                nt["name"], list(nt.get("tickers") or []), "live", today,
                updated_themes, mode=birth_gate_mode,
                covered_tickers=covered_tickers,
                ledger=_gate_ledger, rs_by_ticker=_rs_map)
            res["name"] = nt["name"]
            _gate_outcomes.append(res)
            _suppress = gate_acts_on(birth_gate_mode, res["outcome"])
            if not _suppress:
                # observe: the theme is born exactly as it would have been;
                # dedup_only: every non-join verdict is born too — the verdict
                # lives in the ledger/audit rows only.
                _gate_passed.append(nt)
            else:
                changelog.append({
                    "type": "theme_birth_gated",
                    "theme": nt["name"],
                    "outcome": res["outcome"],
                    "join_target": res.get("join_target"),
                    "tickers": list(nt.get("tickers") or []),
                })
                if res["outcome"] == "join" and res.get("join_target"):
                    # #491 feeder (iii) (2026-10-03): the suppressed newborn's NOVEL, UNCOVERED
                    # members are carried to the join target through the assignment funnel
                    # below instead of being discarded. Covered novel members are not offered —
                    # feeder (i) owns a covered name's leaving.
                    _tgt = res["join_target"]
                    _tgt_members = set(next((t.get("tickers") or [] for t in updated_themes
                                             if t["name"] == _tgt), []))
                    # A weekly seed is never carried into a LIVE theme (it is a discovery-only
                    # candidate; the carry is the assignment funnel and would put a possibly
                    # sub-$5 name into a theme that may already pay — THE LINE, ruling 2026-12-03).
                    _novel = [tk for tk in (nt.get("tickers") or [])
                              if tk not in _tgt_members and tk not in covered_tickers
                              and tk not in _seed_set]
                    if _novel:
                        _join_carry.setdefault(_tgt, [])
                        _join_carry[_tgt].extend(tk for tk in _novel if tk not in _join_carry[_tgt])
            if res["outcome"] != "birth":
                logger.info(
                    f"[birth gate/{birth_gate_mode}] '{nt['name']}' → {res['outcome']}"
                    + (f" (target: {res['join_target']})" if res.get("join_target") else "")
                    + f" rs={res['rs_avg']} traj5={res['traj5']} sightings={res['sightings']}")
        if _join_carry and rehome_on and comove_ctx is not None:
            try:
                await _run_join_carry(
                    _join_carry, updated_themes, stocks_by_ticker, comove_ctx,
                    theme_exclusions=theme_exclusions, globally_banned=globally_banned,
                    cooldown_set=cooldown_set, protected=protected_set, changelog=changelog,
                    rehome_state=rehome_state)
            except Exception as e:  # loud-ok: a failed carry must not take the nightly down; audited + logged, nothing joined
                logger.error(f"Re-homing join-carry FAILED — novel members discarded as before: "
                             f"{type(e).__name__}: {e}", exc_info=True)
                await log_audit_event(
                    "theme_rehome_pass_error",
                    summary=f"Re-homing join-carry raised — newborn members discarded ({type(e).__name__})",
                    detail=f"{type(e).__name__}: {e}",
                )
        new_themes = _gate_passed
        if _gate_outcomes:
            await audit_gate_outcomes("lane1", _gate_outcomes, today, mode=birth_gate_mode)

    # --- Step 3b (#266, operator-signed 2026-06-17): validate DISCOVERED themes AT BIRTH ---
    # Run AFTER name-inheritance (the validator judges members against the FINAL name) and
    # BEFORE persist. Extracted to _validate_new_themes_at_birth for unit coverage; same
    # #213-tuned validator the Mon/Wed/Fri pass uses — changes WHEN it runs, not WHAT it checks.
    await _validate_new_themes_at_birth(new_themes, changelog, protected_set)

    # --- Birth-FUNNEL telemetry (#325, 2026-06-17) ---
    # The stage-by-stage discovery funnel was only ever in the container logs, which die on
    # every container recreate — so a 16-day birth drought (active themes 42→15) was dismissed
    # "benign retirement drift" across FOUR L2 fires because nobody could see WHERE births
    # collapsed. The only durable signal was `theme_discovered` (survivors only = 0). Emit the
    # whole funnel to mi_audit_log so the failing stage is pinnable from durable state. PURE
    # observability — no behaviour change. (Diagnosis: 28/40 top RS-100 leaders uncovered, all
    # with descriptions, NOT cooled down → not regime/desc/cooldown; the collapse is in
    # discovery-LLM → score → birth-validate, which this now makes visible.)
    try:
        _retired_n = sum(1 for e in changelog if e.get("type") == "theme_retired")
        await log_audit_event(
            "theme_engine_funnel",
            summary=(f"births: uncovered={len(uncovered)} v/t/e="
                     f"{len(velocity_leaders)}/{len(turners)}/{len(elite_covered)} "
                     f"discovery={'ON' if has_enough else 'OFF'} → LLM={len(new_raw)} "
                     f"→ survived={len(new_themes)} | retired={_retired_n}"),
            detail=json.dumps({
                "uncovered": len(uncovered), "velocity": len(velocity_leaders),
                "turners": len(turners), "elite_covered": len(elite_covered),
                "discovery_called": bool(has_enough), "new_raw_llm": len(new_raw),
                "new_themes_survived": len(new_themes), "retired": _retired_n,
                "survived_names": [nt.get("name") for nt in new_themes],
            }),
        )
    except Exception as _audit_err:
        # telemetry must never break the run
        logger.warning("theme_engine_funnel audit row NOT written: %s", _audit_err)

    # Log new themes + write to audit log
    for nt in new_themes:
        tickers = list(nt.get("tickers") or [])
        changelog.append({
            "type": "theme_new",
            "theme": nt["name"],
            "tickers": tickers,
        })
        await log_audit_event(
            "theme_discovered",
            summary=f"New theme: {nt['name']} ({len(tickers)} stocks)",
            detail=f"Tickers: {', '.join(tickers)}\nThesis: {nt.get('description', nt.get('thesis', ''))}",
        )

    # Write retirements to audit log
    for entry in changelog:
        if entry.get("type") == "theme_retired":
            await log_audit_event(
                "theme_retired",
                summary=f"Retired: {entry['theme']}",
                detail=f"Last tickers: {', '.join(entry.get('tickers') or [])}",
            )

    # Write stage changes to audit log — enriched detail enables oscillation analysis
    # (transitions per theme, days_between_transitions, score-Δ at flip) via SQL tomorrow.
    for entry in changelog:
        if entry.get("type") == "stage_change":
            score = entry.get("score")
            smooth_delta = entry.get("smooth_delta")
            age_days = entry.get("age_days")
            ticker_count = entry.get("ticker_count")
            detail_parts = [
                f"score={score:.1f}" if isinstance(score, (int, float)) else f"score={score}",
                f"Δ={smooth_delta:+.1f}" if isinstance(smooth_delta, (int, float)) else None,
                f"age_days={age_days}" if age_days is not None else None,
                f"tickers={ticker_count}" if ticker_count is not None else None,
            ]
            await log_audit_event(
                "stage_change",
                summary=f"{entry['theme']}: {entry.get('old_stage')} → {entry.get('new_stage')}",
                detail=", ".join(p for p in detail_parts if p),
            )

    # --- Step 4: Deduplicate overlapping themes, merge, cap, sort, persist ---
    # Strip commodity contradictions from new clusters before merge (e.g. gold miners in uranium theme)
    new_themes = _strip_commodity_contradictions(new_themes)
    if weekly_seeds:
        # The 3-name guard again, after the last newborn-only strip (birth validation + the
        # commodity strip above can each cut a member). Merges/caps below act on the whole board.
        new_themes = await _apply_weekly_seed_guard(
            new_themes, {s["ticker"] for s in weekly_seeds}, "after birth strips")
    # Pass existing theme names so they can't be absorbed by new clusters
    existing_names: set[str] = {t["name"] for t in updated_themes}

    # Load sub-theme parent relationships from yesterday's DB snapshot so sub-themes
    # created in prior runs are still exempt from re-absorption by their parent.
    prior_sub_parents: dict[str, str] = {}
    for t in existing:
        pt = t.get("parent_theme")
        if pt:
            prior_sub_parents[t["name"]] = pt

    # ── ADR 0032 Phase 2: resolve THEME_SUBTHEME_ARM once per run (DB toggle,
    # fail-closed). OFF (default / any read error) ⇒ the ctx is disabled ⇒
    # every Route-A/B branch is skipped and the passes below are byte-identical
    # to pre-Phase-2 behavior.
    subtheme_arm_on = await get_theme_subtheme_arm_enabled()
    subtheme_ctx = make_subtheme_route_ctx(
        subtheme_arm_on,
        sectors_by_ticker=(
            {
                tk: s.get("sector") for tk, s in stocks_by_ticker.items()
                if s.get("sector") and s.get("sector") != "Unknown"
            }
            if subtheme_arm_on else None
        ),
    )

    # #655 (c): `operator_exempt` (his promotions inside their first 3 theme nights) was read ONCE
    # above Step 2a and is shared by both merge passes — Pass 1.5 does not absorb them.
    all_themes = await _merge_overlapping_themes(
        updated_themes + new_themes,
        stocks_by_ticker,
        protected_names=existing_names,
        sub_theme_parents=prior_sub_parents,
        subtheme_ctx=subtheme_ctx,
        # 2026-09-25: the sector cap's re-homed members pass the run's membership test
        comove_ctx=comove_ctx, changelog=changelog, protected=protected_set,
        cooldown_set=cooldown_set, theme_exclusions=theme_exclusions,
        operator_exempt=operator_exempt,
    )
    await _emit_pipeline_diagnostic(all_themes, "after_merge_1", sub_theme_parents=prior_sub_parents)
    all_themes.sort(key=lambda t: (-(t.get("score") or 0), t.get("name") or ""))
    all_themes = await _enforce_max_themes_per_stock(all_themes)
    await _emit_pipeline_diagnostic(all_themes, "after_cap_1", sub_theme_parents=prior_sub_parents)

    # --- Step 4b: Fat-theme sub-theme splitting ---
    # For themes that grew too broad, ask Sonnet (+ optional Opus) to split off one sub-group.
    advisor_calls_used = 0
    fat_themes = [
        t for t in all_themes
        if len(t.get("tickers") or []) > MAX_THEME_STOCKS
        and t.get("stage") not in ("Fading",)
        and not t.get("parent_theme")  # never split a sub-theme further
    ]
    # ── ADR 0032 Phase 2 Route B (behind THEME_SUBTHEME_ARM; arm OFF ⇒ []
    # with no DB access): a sole-sub-theme ecosystem-dominant theme qualifies
    # for ONE deliberate split even below the >20 fat trigger. Same mechanics
    # (`_split_fat_theme`, removal semantics per fork F-5) — only the
    # eligibility gate widens.
    dominant_names: set[str] = set()
    for t in await _nominate_dominant_split_themes(
        all_themes, stocks_by_ticker, arm_enabled=subtheme_arm_on,
    ):
        if t["name"] not in {f["name"] for f in fat_themes}:
            fat_themes.append(t)
            dominant_names.add(t["name"])

    if fat_themes:
        logger.info(f"[fat-theme split] {len(fat_themes)} fat theme(s) eligible for splitting")

    new_sub_themes: list[dict] = []
    this_run_sub_parents: dict[str, str] = {}

    for fat in fat_themes:
        sub_raw, advisor_calls_used = await _split_fat_theme(
            fat, stocks_by_ticker, advisor_calls_used,
            reason_line=(
                f"is ecosystem-dominant with no sub-theme structure "
                f"({len(fat.get('tickers') or [])} stocks)"
                if fat["name"] in dominant_names else None
            ),
        )
        if sub_raw is None:
            continue

        valid_tickers = [tk for tk in sub_raw["tickers"] if tk in (fat.get("tickers") or [])]
        if len(valid_tickers) < _SPLIT_MIN_STOCKS:
            continue

        # Remove sub-group from parent
        fat["tickers"] = [tk for tk in (fat.get("tickers") or []) if tk not in valid_tickers]

        # Score and stage the sub-theme
        sub_scored = await _score_new_theme(
            {"name": sub_raw["name"], "tickers": valid_tickers, "thesis": sub_raw["thesis"]},
            stocks_by_ticker,
            today,
        )
        sub_scored["parent_theme"] = fat["name"]
        new_sub_themes.append(sub_scored)
        this_run_sub_parents[sub_raw["name"]] = fat["name"]
        logger.info(
            f"[fat-theme split] applied: '{sub_raw['name']}' ({len(valid_tickers)} stocks) "
            f"split from '{fat['name']}'"
        )

    # Fold today's newborn links into the running parent map regardless of
    # whether the `if new_sub_themes` block below runs — `_restore_sub_theme_links`
    # (called just before `_save_themes`) needs the union of prior-day links +
    # today's splits to reconcile every continuing child, not just ones merged
    # again this run.
    prior_sub_parents.update(this_run_sub_parents)
    # #655 direction: the links the fold (Step 4d) reads. Merge 2 below takes a NEW dict and Route A
    # mutates THAT one live, so after a split night the complete set is `combined_sub_parents`.
    tonight_sub_parents: dict[str, str] = prior_sub_parents

    if new_sub_themes:
        combined_sub_parents = {**prior_sub_parents, **this_run_sub_parents}
        tonight_sub_parents = combined_sub_parents
        await _emit_pipeline_diagnostic(
            all_themes + new_sub_themes, "after_split", sub_theme_parents=combined_sub_parents
        )
        # Merge sub-themes into all_themes, protecting them from re-absorption.
        # Route-A children born in merge_1 join the protected set here (they are
        # incumbents-of-this-run, like split children); with the arm off
        # routed_children is empty and the set is byte-identical to pre-Phase-2.
        all_themes = await _merge_overlapping_themes(
            all_themes + new_sub_themes,
            stocks_by_ticker,
            protected_names=(
                existing_names
                | set(this_run_sub_parents.keys())
                | set(subtheme_ctx.get("routed_children") or {})
            ),
            sub_theme_parents=combined_sub_parents,
            subtheme_ctx=subtheme_ctx,
            comove_ctx=comove_ctx, changelog=changelog, protected=protected_set,
            cooldown_set=cooldown_set, theme_exclusions=theme_exclusions,
            operator_exempt=operator_exempt,
        )
        await _emit_pipeline_diagnostic(all_themes, "after_merge_2", sub_theme_parents=combined_sub_parents)
        all_themes.sort(key=lambda t: (-(t.get("score") or 0), t.get("name") or ""))
        all_themes = await _enforce_max_themes_per_stock(all_themes)
        await _emit_pipeline_diagnostic(all_themes, "after_cap_2", sub_theme_parents=combined_sub_parents)

    # --- Step 4c (ADR 0025 Arm B, #274): thesis-coherence merge pass ---
    # Behind THEME_MERGE_ARM (no-op when off). Runs after the final Pass1/1.5/cap
    # sequence and BEFORE the engine-drop Retired-row synthesis: absorbed themes
    # carry their own Retired rows (parent_theme=successor), so they are in
    # final_names below and never double-retire.
    all_themes = await _run_thesis_merge_pass(
        all_themes, {t["name"] for t in existing}, changelog, protected_set, today,
        stocks_by_ticker=stocks_by_ticker,
    )

    if weekly_seeds:
        # The 3-name guard a THIRD and last time, on tonight's NEWBORNS only, once membership is final
        # (Pass-1 protect-strip, the per-stock cap and Arm B ran above; the cap can strip a non-seed
        # member from a 3-name seed theme, leaving a seed pair PRUNE_MIN_TICKERS (2) keeps). BEFORE the
        # #655 fold below: a seed pair that should not exist must not be folded into a live home.
        # A theme already on the board before discovery (`existing_names`) is never dropped here.
        # A newborn has no persisted row, so dropping it needs no Retired row.
        _nb = [t for t in all_themes if t["name"] not in existing_names]
        _nb_kept = await _apply_weekly_seed_guard(
            _nb, {s["ticker"] for s in weekly_seeds}, "after merges and caps")
        if len(_nb_kept) != len(_nb):
            _nb_drop = {id(t) for t in _nb} - {id(t) for t in _nb_kept}
            all_themes = [t for t in all_themes if id(t) not in _nb_drop]
        # F1(b) (2026-12-03): mark the surviving NEWBORNS that hold a seed as seed-born — persisted
        # (`mi_themes.seed_born`) so from night 2 their weekly-top-50 members count as strong. Only a
        # newborn: a live theme that absorbed a seed is never marked (it keeps its own staging).
        _seed_tk = {s["ticker"].upper() for s in weekly_seeds}
        for t in _nb_kept:
            if any(str(m).upper() in _seed_tk for m in (t.get("tickers") or [])):
                t["seed_born"] = True

    # --- Step 4d (#655, 2026-10-10, operator "ok"): FAIL-ONLY FOLD of 2-3-member themes ---
    # Here because membership is final (merges, cap, splits, Arm B done) and nothing is saved yet:
    # G3 is judged on the board the 17:30 check reads; a folded incumbent's own Retired row (successor
    # = its home) lands in `final_names` below so the engine-drop block never double-retires it; and
    # #505's parent pass + `_restore_sub_theme_links` then see the folded board. The rule, the G3
    # context and the toggle are in the section header above `_fold_small_failing_themes`.
    try:
        all_themes = await _fold_small_failing_themes(
            all_themes, {t["name"] for t in existing if t.get("stage") != "Retired"}, changelog, today,
            theme_exclusions=theme_exclusions, cooldown_set=cooldown_set, protected=protected_set,
            sub_theme_parents=tonight_sub_parents,   # #655 direction: never into its own sub-theme
        )
    except Exception as e:  # loud-ok: a failed pass must not take the nightly down; audited + logged, nothing folded
        logger.error(f"Small-theme fold pass FAILED — nothing folded tonight: {type(e).__name__}: {e}",
                     exc_info=True)
        await log_audit_event(
            THEME_SMALL_FOLD_ERROR,
            summary=f"Small-theme fold pass raised — nothing folded tonight ({type(e).__name__})",
            detail=f"{type(e).__name__}: {e}",
        )

    # Synthesize Retired rows for previously-active themes that were dropped
    # during merge passes (Pass1 protect_strip → cap_drop, or Pass1.5
    # absorption). Without this, themes silently vanish from emission with
    # their last row stuck at Mainstream/Accelerating — trips the L1
    # zombie_theme invariant in system_audit.py.
    #
    # Lifecycle note: these jump directly Mainstream/Accelerating → Retired
    # (skip Fading). The normal 5-day Fading→Retired transition can't
    # complete here because once the theme stops being re-emitted, the 7d
    # recency cap in get_active_themes ages it out of `existing` before
    # day 5 of Fading can be reached. Engine-side equivalent of what
    # canonicalization (R3) would do; until R3 ships, this stub keeps
    # the lifecycle ledger consistent.
    final_names = {t["name"] for t in all_themes}
    lost = [
        t for t in existing
        if t.get("stage") != "Retired" and t["name"] not in final_names
    ]
    if lost:
        # Recover successor pointers from today's audit log so the Retired
        # row carries parent_theme. theme_pass1_5_absorption summary format:
        # "Pass1.5: '<lost>' -> '<successor>'". theme_pass1_protect_strip
        # detail format: "i='<protector>' ... j='<lost>' ...".
        # #214 (2026-08-26): a deliberately renamed theme's OLD name is "lost" by design.
        # Seeding it here is what makes the tombstone a lineage record rather than an
        # unexplained death: the Retired row carries parent_theme = the new name, and
        # `get_active_themes` stops counting the old name instead of keeping the same
        # cohort alive under two names for the rest of its 7-day recency window.
        successor_by_lost: dict[str, str] = dict(renamed_map)
        pool = await get_pool()
        async with pool.acquire() as conn:
            # 2026-09-25: the sector-cap absorb now writes its own row (it wrote nothing
            # before — every cap-dropped theme retired to parent='(unknown)'), so the
            # successor pointer covers all three merge mechanisms.
            rows = await conn.fetch("""
                SELECT event_type, summary, detail
                FROM mi_audit_log
                WHERE event_type IN ('theme_pass1_5_absorption', 'theme_pass1_protect_strip',
                                     'theme_sector_cap_absorbed', 'theme_sector_cap_not_absorbed',
                                     'theme_member_rehomed')
                  AND (created_at AT TIME ZONE 'America/New_York')::date
                      = (NOW() AT TIME ZONE 'America/New_York')::date
            """)
        _succ, cap_rejected_by_lost = _successor_pointers_from_audit_rows(rows)
        for _lost_name, _succ_name in _succ.items():
            successor_by_lost.setdefault(_lost_name, _succ_name)

        # #655 rule B (2026-10-04 review fix): a theme the small-Fading pass retired tonight IS on
        # the board when #491 re-homing runs (the pass is sited right after it), so a
        # `theme_member_rehomed` "'<home>' -> '<target>'" row for ONE member leaving would read
        # as a successor pointer here and the tombstone would claim the whole theme was
        # "absorbed/superseded" by the target — false: the members still in it were RELEASED.
        # The pass's own `theme_retired` changelog line (`via: small_fading`, tickers = the
        # members AT retirement) is the record; the pointer is kept only when re-homing emptied
        # the home to 0 members (#491's designed case — the same pointer the Step 4 cap drop
        # writes for it with the toggle OFF), otherwise parent_theme is NULL and the note names
        # the rule and tonight's count (not `existing`'s, which is last night's).
        small_fading_retired: dict[str, list[str]] = {
            e["theme"]: list(e.get("tickers") or []) for e in changelog
            if e.get("type") == "theme_retired" and e.get("via") == "small_fading"
        }

        retire_rows = []
        for t in lost:
            successor = successor_by_lost.get(t["name"])
            cap_target = cap_rejected_by_lost.get(t["name"])
            if t["name"] in small_fading_retired:
                _b_members = small_fading_retired[t["name"]]
                _b_n = len(_b_members)
                if _b_n > 0:
                    successor = None
                note = (
                    f"Auto-retired {today_str}: retired — weak Fading at {_b_n} members "
                    f"(< {SMALL_FADING_RETIRE_MIN_MEMBERS}), #655 rule B"
                    + (f" — emptied by re-homing into '{successor}'" if successor
                       else f" — members released: {', '.join(_b_members)}")
                    + f" (prior stage {t.get('stage', 'Unknown')}, {_b_n} tickers at retirement)."
                )
            else:
                note = (
                    f"Auto-retired {today_str}: "
                    + (f"renamed to '{successor}' at the operator's request"
                       if t["name"] in operator_renames.tonight.values() else
                       f"renamed to '{successor}' — name was narrower than the cluster (#214)"
                       if t["name"] in renamed_map else
                       f"absorbed/superseded by '{successor}'" if successor
                       else f"dropped by the sector cap — no member passed the membership test for "
                            f"'{cap_target}'" if cap_target
                       else f"dropped during merge/absorption (no successor found)")
                    + f" (prior stage {t.get('stage', 'Unknown')}, "
                    + f"{len(t.get('tickers') or [])} tickers)."
                )
            retire_rows.append({
                "theme_date": today,
                "name": t["name"],
                "stage": "Retired",
                "score": 0.0,
                "rs_avg": None,
                "description": note,
                "tickers": [],
                "parent_theme": successor,
                "pct_above_20sma": None,
            })
        all_themes = all_themes + retire_rows
        with_successor = sum(1 for r in retire_rows if r["parent_theme"])
        await log_audit_event(
            "theme_auto_retired",
            summary=f"Auto-retired {len(lost)} theme(s) dropped during merge passes ({with_successor} with successor pointer)",
            detail="\n".join(
                f"'{r['name']}' -> parent='{r.get('parent_theme') or '(unknown)'}'"
                for r in retire_rows
            ),
        )
        logger.info(f"Theme engine: auto-retired {len(lost)} dropped theme(s), {with_successor} with successor")

    # --- #505: nightly PARENT PASS (behind `theme_parent_pass`, fail-closed OFF) ---
    # Over the FINAL board — every childless theme regardless of how it was born
    # (Lane-1, a split, shadow_promoted picked up as tonight's incumbent, /promotetheme).
    # After the auto-retire block (a dropped parent is a Retired row here) and after
    # Arm B; before `_restore_sub_theme_links`, which then re-sets the new links against
    # the truly final list. OFF ⇒ returns [] before any I/O (byte-identical engine).
    parent_pass_on = await get_theme_parent_pass_enabled()
    await _run_parent_pass(
        all_themes, prior_sub_parents, enabled=parent_pass_on, stocks_by_ticker=stocks_by_ticker,
    )

    # #471: reconcile parent_theme against the truly final list right before
    # save — see _restore_sub_theme_links docstring. Must run after the
    # auto-retire block above (retire_rows can drop a parent from `all_themes`
    # too) and after _run_thesis_merge_pass, so it's the last mutation.
    # #214: re-key the parent map across any deliberate rename, so a renamed PARENT keeps
    # its children and a renamed CHILD keeps its parent. `_restore_sub_theme_links` matches
    # on names and would otherwise read both sides as genuine orphans and clear the link.
    if renamed_map:
        prior_sub_parents = {
            renamed_map.get(child, child): renamed_map.get(parent, parent)
            for child, parent in prior_sub_parents.items()
        }
    _restore_sub_theme_links(all_themes, prior_sub_parents)

    if all_themes:
        if operator_renames.active:
            await _save_themes(all_themes, operator_renames=operator_renames)
        else:
            await _save_themes(all_themes)

    # Close his rename requests AFTER the save and BEFORE the ecosystem mapper (an applied
    # rename copies the old name's ecosystem row, so the mapper finds it already mapped).
    await _resolve_operator_rename_requests(
        operator_renames, existing, changelog,
        {t["name"] for t in all_themes if t.get("stage") != "Retired"}, today)

    if all_themes:
        # ADR 0032 Phase 1 — theme→ecosystem mapping (read-model only; no
        # lifecycle effect). Assign any theme in today's snapshot that has no
        # mi_theme_ecosystems row yet: new births get mapped at birth, renamed
        # themes self-heal next run, and a partial backfill converges.
        await _map_ecosystems_nonfatal(
            [t for t in all_themes if t.get("stage") != "Retired"],
            "theme ecosystems")

    # Post-save: detect constituent churn (P13). Flag (theme, ticker) pairs
    # that have re-entered the theme 2+ times in the last 10 days — symptom
    # of validation-induced flip-flop or assignment indecision.
    await _detect_theme_constituent_churn()

    logger.info(
        f"Theme engine complete: {len(updated_themes)} updated, {len(new_themes)} new, "
        f"{len(existing) - len(updated_themes)} retired — {today_str}"
    )
    return all_themes, changelog


async def _detect_theme_constituent_churn() -> None:
    """P13 — flag tickers entering a theme 2+ times in 10 days.

    Each "reentry" is a night the ticker is back in the theme after being
    out of it on at least one theme NIGHT in between — a Mon-Fri `theme_date`
    with a `source='live'` row (2026-12-28; it used to count any calendar gap
    over a day, so every weekend was a re-entry and Mondays flagged nearly
    every pair). Both conditions keep out days the engine did not run:
    `/promotetheme` writes 'shadow_promoted' rows on any day, holidays
    included, and `/teach` writes 'live' ones on weekends too. A ticker that's
    been re-added 2+ times inside the rolling window is high-churn — usually a
    Haiku validation flip-flop or an assignment-then-strip cycle. Auto-suggests review.

    Emits `theme_constituent_churn` audit event with (theme, ticker,
    reentry_count) for each high-churn pair. Daily nightly run; the
    review action_when_ready then surfaces the audit log.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            WITH expanded AS (
                SELECT name, unnest(tickers) AS ticker, theme_date
                FROM mi_themes
                WHERE theme_date >= CURRENT_DATE - INTERVAL '10 days'
            ),
            nights AS (
                SELECT DISTINCT theme_date AS night
                FROM mi_themes
                WHERE theme_date >= CURRENT_DATE - INTERVAL '10 days'
                  AND source = 'live' AND EXTRACT(ISODOW FROM theme_date) < 6
            ),
            with_gaps AS (
                SELECT name, ticker, theme_date,
                       LAG(theme_date) OVER (
                           PARTITION BY name, ticker ORDER BY theme_date
                       ) AS prev_date
                FROM expanded
            )
            SELECT name, ticker, COUNT(*) AS reentries
            FROM with_gaps
            WHERE prev_date IS NOT NULL
              AND EXISTS (SELECT 1 FROM nights WHERE night > prev_date AND night < theme_date)
            GROUP BY name, ticker
            HAVING COUNT(*) >= 2
            ORDER BY 3 DESC
        """)
    if not rows:
        return
    sample = ", ".join(f"{r['ticker']}↔{r['name'][:20]}({r['reentries']})" for r in rows[:5])
    detail_lines = [f"{r['name']} | {r['ticker']} | reentries={r['reentries']}" for r in rows]
    await log_audit_event(
        "theme_constituent_churn",
        f"{len(rows)} high-churn (theme,ticker) pair(s) in last 10d — sample: {sample}",
        "\n".join(detail_lines)[:2000],
    )


async def get_today_themes(d: "str | date | None" = None) -> list[dict]:
    """Fetch today's themes from DB."""
    from datetime import date as date_type
    if d is None:
        target = date_type.today()
    elif isinstance(d, str):
        target = date_type.fromisoformat(d)
    else:
        target = d

    pool = await get_pool()
    async with pool.acquire() as conn:
        # Fall back to most recent date if no theme data for requested date
        count = await conn.fetchval(
            "SELECT COUNT(*) FROM mi_themes WHERE theme_date = $1", target
        )
        if not count:
            latest = await conn.fetchval("SELECT MAX(theme_date) FROM mi_themes")
            if latest is not None:
                target = latest
        rows = await conn.fetch(
            "SELECT * FROM mi_themes WHERE theme_date = $1 ORDER BY score DESC",
            target,
        )
        return [dict(r) for r in rows]
