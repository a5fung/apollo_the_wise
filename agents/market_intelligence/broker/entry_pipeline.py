"""
Unified trade-entry pipeline.

Single code path for every ORB bracket entry (MAGNA53 EP and 9M Day 2).
Strategy differences (stop source, position sizing) are injected via the
`spec_builder` callback; everything else — duplicate check, safeguards,
bar-fetch-with-retry, fade guard, DB insert, Alpaca submit, audit log,
Telegram — lives here exactly once.

Contract: every terminal failure state sends a Telegram message. No
silent skips. If a monitored candidate fails to enter, the user finds
out in real time.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import date
from typing import Any, Awaitable, Callable

from agents.market_intelligence.broker import alpaca_client as alpaca
from agents.market_intelligence.setup_versions import current_setup_version  # pure (stdlib only); top-level so a missing file fails at boot
from agents.market_intelligence.broker.skip_reasons import (
    BLOCK_ACCOUNT_MODE_MISMATCH,
    BLOCK_PAPER_STRATEGY_ON_LIVE,
    BLOCK_STRATEGY_DISABLED,
    BLOCK_STRATEGY_IN_SHADOW,
    BLOCK_STRATEGY_DEPRECATED,
    BLOCK_MAX_POSITIONS,
    BLOCK_STRATEGY_POSITION_CAP,
    cap_block_reason,
    strategy_cap_block_reason,
    INFRA_NO_BAR,
    INFRA_ORDER_SUBMIT_FAILED,
    INFRA_STRATEGY_UNREADABLE,
    SETUP_CHASE_CAP_EXCEEDED,
    SETUP_FADED_FROM_ORB,
    SETUP_GAP_BELOW_FLOOR,
    SETUP_OPEN_BELOW_GAP_FLOOR,
    WINDOW_DUPLICATE,
    BLOCK_TICKER_OPEN_POSITION,
    humanize,
)
from agents.market_intelligence.briefing import send_telegram_message
from shared.telegram_format import md_to_html   # #647: money-path pages go out on the HTML layer
from agents.market_intelligence.constants import (
    MAX_CONCURRENT_LIVE_POSITIONS,
    current_account_mode,
    get_strategy_account_mode,
    mode_prefix,
    resolve_account_mode_for_strategy,
    strategy_mode_prefix,
)
from agents.market_intelligence.audit_events import STRATEGY_MODE_RESOLVE_ERROR
from agents.market_intelligence.db import get_pool, log_audit_event
from agents.market_intelligence.ep_rubric import scale_tag_of_copy
import math

logger = logging.getLogger(__name__)

# 2026-10-29 (GKOS, operator "go"): REST attempts 3 -> 6, so the wait for the opening bar is ~50 s
# of sleeps instead of ~20 s, and the in-memory stream cache is re-read every BAR_CACHE_POLL_SEC
# during each sleep instead of once per attempt. GKOS's own 09:30 bar reached the stream about one
# second after the old budget gave up; the skip row then blocked the stream's own retry. REST keeps
# its 10 s cadence (rate limits); only the cache read is fast.
BAR_RETRY_MAX = 6
BAR_RETRY_DELAY_SEC = 10
BAR_CACHE_POLL_SEC = 1
FADE_MIDPOINT_RATIO = 0.5

# ── #461 per-account_mode position-cap lock (advisory, xact-scoped, DB-global) ─
# Namespace for the STEP-6 atomic cap recheck (design:
# docs/decisions/461_toctou_cap_design_2026-07-18.md, operator-approved).
# DISTINCT from order_manager._TRADE_LOCK_NAMESPACE = 0x504152 ("PAR" —
# session-level, per-trade, guards the partial-vs-reconciler EXIT path); the
# two locks live in different namespaces and are never held together, so no
# collision and no deadlock ordering concern. Two-int form
# pg_advisory_xact_lock(classid, objid): classid = this constant, objid =
# hashtext(account_mode) → per-MODE serialization only — paper never
# serializes against live (#66 isolation). Xact-scoped: auto-releases at
# commit/rollback/error/connection-death — no unlock bookkeeping.
_CAP_LOCK_NAMESPACE = 0x434150  # "CAP" — fits int4; arbitrary fixed namespace

# Bounded action vocabulary for `submit_trade_entry` return dicts.
# Callers pattern-match on these (see live_tracker.process_new_alerts_live
# success/skip counters and submit_9m_day2_trade sugar-baby status mapping).
ACTION_AUTO_ENTERED = "auto_entered"
ACTION_PROPOSED = "proposed"
ACTION_AUTO_ENTER_FAILED = "auto_enter_failed"
# REGN 2026-10-30: submit_entry returned None because the #500 chase cap DELIBERATELY skipped the
# entry (and paged for it). Not a failure (lowcap_paper_entry counts AUTO_ENTER_FAILED as one) and
# not in the ORB skip digest's SKIPPED set (live_tracker would add a second message) - its own action.
ACTION_CHASE_CAP_SKIPPED = "chase_cap_skipped"
ACTION_PROPOSAL_SEND_FAILED = "proposal_send_failed"
ACTION_SKIPPED = "skipped"
ACTION_BLOCKED = "blocked"


# ── Bar fetch ────────────────────────────────────────────────────────────────

async def fetch_orb_bar_with_retry(
    ticker: str,
    today: date,
    strategy_label: str,
) -> dict | None:
    """Fetch first 1-min bar, retrying every BAR_RETRY_DELAY_SEC up to
    BAR_RETRY_MAX attempts.

    PRIMARY source: the 09:30 bar the WebSocket stream already delivered
    (bar_stream.get_cached_first_bar). 2026-08-13: three HIGH alerts
    (HLIT/CRMD/CGEM) skipped infra:no_bar because this function re-fetched
    over REST a bar the stream had already pushed — REST minute aggregation
    can lag bar close by more than the whole retry budget. The cache is
    consulted on EVERY attempt (a stream bar can land during a retry sleep)
    and only ever holds the true 09:30 ET minute, so the ORB definition is
    unchanged.

    FALLBACK: REST get_first_bar, exactly today's behaviour — the REST
    endpoint can take a few seconds after bar close (9:31:00) to return the
    settled bar; single-attempt callers miss any candidate that hits the gap.

    2026-10-29: between REST attempts the cache is re-read every
    BAR_CACHE_POLL_SEC (`_sleep_until_stream_bar`), so a bar the stream
    delivers mid-wait is served within about a second, not at the next
    attempt. The audit row carries the seconds since the first attempt.
    """
    bar: dict | None = None
    started = asyncio.get_running_loop().time()
    for attempt in range(1, BAR_RETRY_MAX + 1):
        stream_bar = _stream_cached_bar(ticker, today)
        if stream_bar:
            waited = asyncio.get_running_loop().time() - started
            logger.info(
                f"{strategy_label} {ticker}: ORB bar from stream cache "
                f"(attempt {attempt}, {waited:.1f}s after the first) O={stream_bar['open']:.2f} "
                f"H={stream_bar['high']:.2f} L={stream_bar['low']:.2f}"
            )
            try:
                await log_audit_event(
                    "orb_bar_stream_used",
                    f"{strategy_label} {ticker} attempt {attempt} — "
                    f"O={stream_bar['open']:.2f} H={stream_bar['high']:.2f} "
                    f"L={stream_bar['low']:.2f} waited={waited:.1f}s",
                )
            except Exception:  # loud-ok: log_audit_event() never raises — self-catches + logs internally (db.py); logger.info already fired immediately above
                pass
            return stream_bar
        bar = await alpaca.get_first_bar(ticker, today)
        if bar:
            return bar
        if attempt < BAR_RETRY_MAX:
            logger.info(
                f"{strategy_label} {ticker}: no bar attempt {attempt}/{BAR_RETRY_MAX}, "
                f"retry in {BAR_RETRY_DELAY_SEC}s"
            )
            try:
                await log_audit_event(
                    "orb_bar_miss",
                    f"{strategy_label} {ticker} attempt {attempt}/{BAR_RETRY_MAX} — "
                    f"bar not available, retry {BAR_RETRY_DELAY_SEC}s",
                )
            except Exception:  # loud-ok: log_audit_event() never raises — self-catches + logs internally (db.py); logger.info already fired immediately above
                pass
            await _sleep_until_stream_bar(ticker, today, BAR_RETRY_DELAY_SEC)
    return None


async def _sleep_until_stream_bar(ticker: str, today: date, seconds: float) -> None:
    """Sleep up to `seconds`, re-reading the stream cache every BAR_CACHE_POLL_SEC and returning
    early once it holds the bar (the caller's next attempt serves it). Always yields at least once."""
    polls = max(1, math.ceil(seconds / BAR_CACHE_POLL_SEC))
    for _ in range(polls):
        await asyncio.sleep(seconds / polls)
        if _stream_cached_bar(ticker, today):
            return


def _stream_cached_bar(ticker: str, today: date) -> dict | None:
    """Error-wrapped lookup of the stream-delivered 09:30 bar. ANY failure
    (import, lookup, bad state) returns None so the REST fallback runs —
    this path may narrow the bar sources to zero under no circumstances."""
    try:
        from agents.market_intelligence.broker import bar_stream
        return bar_stream.get_cached_first_bar(ticker, today)
    except Exception as e:  # loud-ok: fallback path — REST fetch proceeds identically; a cache failure must never block the entry
        logger.warning(f"stream bar-cache lookup failed for {ticker} (non-fatal): {e}")
        return None


# ── Fade guard ───────────────────────────────────────────────────────────────

async def check_fade_guard(
    ticker: str, orb_bar: dict, ratio: float | None = FADE_MIDPOINT_RATIO,
) -> tuple[bool, str | None]:
    """Return (ok, skip_reason). If the latest trade is below
    `orb_low + (orb_high - orb_low) * ratio`, the gap-and-go has lost
    momentum. Silent-on-data-failure: if `get_latest_trade` returns None,
    we let the bracket through — don't block on feed flakiness.

    `ratio=None` skips the check entirely. MAGNA53 EP HIGH passes None
    because Sonnet+Perplexity validation + ATR stop width + 10:00 ET
    cleanup already cover the dead-cat-fill case. 9M Day 2 (no LLM) passes
    a smaller ratio (e.g. 0.25) to keep some fade protection.
    """
    if ratio is None:
        return True, None

    orb_high = orb_bar["high"]
    orb_low = orb_bar["low"]
    orb_midpoint = orb_low + (orb_high - orb_low) * ratio

    latest = await alpaca.get_latest_trade(ticker)
    if not latest or not latest.get("price"):
        return True, None

    last_price = float(latest["price"])
    if last_price >= orb_midpoint:
        return True, None

    fade_pct = (orb_high - last_price) / orb_high * 100 if orb_high > 0 else 0
    reason = (
        f"{SETUP_FADED_FROM_ORB}: last ${last_price:.2f} < threshold "
        f"${orb_midpoint:.2f} (ratio={ratio:.2f}, ORB H=${orb_high:.2f} "
        f"L=${orb_low:.2f}, faded {fade_pct:.1f}%)"
    )
    return False, reason


async def check_rt_gap_floor(
    ticker: str, alert_context: dict, floor_pct: float | None = None,
) -> tuple[bool, str | None]:
    """#490 — re-check the gap against REAL-TIME price at submission. Return (ok, skip_reason).

    **This is a bug fix, not a new filter** (operator ruling 2026-08-01: *"the blocking live path is
    in fact correct given the price retreated from the 10% gap, so in a way the current path is a
    bug"*). `MIN_GAP_PCT` is an existing, signed detection criterion (10.0 at the time of this fix;
    9.0 since 2026-08-19, see docs/setups/magna53_ep.md). The alert row is written
    on whichever scan tick first scored it HIGH — often hours before the open — and
    `live_tracker.process_new_alerts_live` then selects that ROW at 09:31 without re-reading price.
    So a name that retreated below the floor in between was entered anyway, in violation of the
    system's own criterion. Measured: FTNT 2026-07-30 was logged at 7.77% at 09:30:05, one minute
    before entry, and entered; WKC, QBTS and FTNT all faded below the floor pre-entry and all lost.

    **FAIL OPEN — a bad tick must never kill a good entry.** Identical posture to
    `check_fade_guard`'s silent-on-data-failure rule. We block ONLY on a positive, trustworthy read
    that is below the floor. Every other path returns ok: toggle off, no `prev_close` on the alert,
    no/zero/negative latest trade, or any exception at all.

    Toggle-gated by `ep_rt_entry_gap_recheck` (default OFF) so it ships inert and reverts in ~60s
    with no deploy.
    """
    if floor_pct is None:
        return True, None      # strategy did not opt in — see rt_gap_floor_pct
    try:
        from agents.market_intelligence.db import get_prev_close, get_runtime_toggle
        if not await get_runtime_toggle(
            "ep_rt_entry_gap_recheck", "EP_RT_ENTRY_GAP_RECHECK", default=False):
            return True, None

        # `mi_ep_alerts` carries no prev_close column, so it is fetched from mi_daily_closes —
        # the SAME Polygon denominator the detector uses, so the scan and this guard cannot
        # disagree about one name on one day. (An earlier draft read `alert_context["prev_close"]`,
        # which does not exist: the guard would have silently failed open and done nothing.)
        alert_date = alert_context.get("alert_date")
        if alert_date is None:
            return True, None
        prev_close = await get_prev_close(ticker, alert_date)
        if not prev_close or prev_close <= 0:
            return True, None          # no denominator → cannot judge → let it through

        latest = await alpaca.get_latest_trade(ticker)
        if not latest or not latest.get("price"):
            return True, None          # feed flakiness → let it through (fade-guard rule)
        price = float(latest["price"])
        if price <= 0:
            return True, None

        rt_gap = (price - prev_close) / prev_close * 100
        if rt_gap >= floor_pct:
            return True, None

        alert_gap = alert_context.get("gap_pct")
        alert_txt = f"{float(alert_gap):.1f}%" if alert_gap is not None else "n/a"
        return False, (
            f"{SETUP_GAP_BELOW_FLOOR}: rt {rt_gap:.1f}% < {floor_pct:.0f}% floor "
            f"(alert said {alert_txt}, last ${price:.2f} vs prev close ${prev_close:.2f})"
        )
    except Exception as e:
        # loud-ok: this guard may only ever REMOVE entries. Any failure inside it must land on
        # today's behaviour, never on a block — an exception here must not become a silent halt.
        logger.warning(f"rt gap re-check failed for {ticker} (non-fatal, entry proceeds): {e}")
        return True, None


# ── #715 — the flip-up open rule (2026-10-31, operator "Take all recs") ──────────────────────
#
# A MAGNA53 alert ADMITTED BY THE REAL-TIME FLIP-UP — the opening gap read UNDER the floor, the
# live price over it minutes later (`ep_rt_floor_flip_up`) — is not entered when its 09:30 bar
# OPENED below the gap floor price, `prev_close × (1 + MIN_GAP_PCT/100)`. His own definition: the
# gap must exist at the open (REGN 2026-10-30). Evidence: the #715 replay of the 51 flip-ups that
# became HIGH since 08-02 (`scripts/probes/_715_study_1031/RESULTS.md`, option (b)) — it removes 4
# of today's 16 entries (HOOD −1.44R, PENG −1.26R, CEG −1.08R, CLS +0.80R) and no big winner. The
# SSoT, the sign-off and the fragility (CEG's open 0.20% under the line): docs/setups/magna53_ep.md
# change log 2026-10-31.
#
# THREE MODES, one `mi_safeguard_state` row (safeguard `magna53_open_below_floor`, account_mode
# 'global'): 'shadow' (the DEPLOY DEFAULT — the row absent, unreadable or any other value): the
# entry proceeds exactly as today and `magna53_open_below_floor_would_skip` records what the rule
# WOULD have done; 'on': the entry is skipped with `setup:open_below_gap_floor` through `_skip`
# (one page, like every other setup skip); 'off': nothing is read. The flip shadow → on is HIS.
#
# FAIL OPEN, like `check_rt_gap_floor`: the rule may only ever REMOVE entries, so an unreadable
# toggle, an unreadable flip-up row, a missing denominator or bar, a timeout or any exception lands
# on today's behaviour (the entry proceeds), never on a block.

OPEN_FLOOR_TOGGLE = "magna53_open_below_floor"
OPEN_FLOOR_MODES = ("shadow", "on", "off")
OPEN_FLOOR_DEFAULT_MODE = "shadow"
# Each DB read on this stage is bounded (the #621 posture): the stage sits on the 09:31 money path.
OPEN_FLOOR_READ_TIMEOUT_S = 5.0  # asyncpg's own timeout= on the acquire and the query (#621) — never asyncio.wait_for around a pooled call

# "Admitted by the real-time flip-up" = the study's population test, VERBATIM
# (`scripts/probes/_regn_1030/q3_flipups.sql`, re-run as `c1_population.sql` POPCOUNT): a
# `mi_audit_log` row of event_type 'ep_rt_floor_flip_up' on the alert's ET date whose summary leads
# with the ticker. The earliest such row (the first flip-up tick) is returned. Deliberately NOT
# `mi_ep_alerts.price_source` (set on every authoritative real-time read, agreeing ones included)
# and NOT `ep_rt_admit` (the AGREE class — real-time and delayed both over the floor).
FLIP_UP_ADMISSION_SQL = """
    SELECT created_at, summary, detail
    FROM mi_audit_log
    WHERE event_type = 'ep_rt_floor_flip_up'
      AND created_at >= ($2::date - INTERVAL '1 day')
      AND (created_at AT TIME ZONE 'America/New_York')::date = $2
      AND substring(summary from '^([A-Z.]{1,6}) ') = $1
    ORDER BY created_at, id
    LIMIT 1
"""


async def get_open_floor_mode() -> str:
    """'shadow' | 'on' | 'off' from `mi_safeguard_state('magna53_open_below_floor', 'global')`.

    Exactly 'on' → on; exactly 'off' → off; NO row, any other state, a timeout or any error →
    'shadow' (the entry proceeds, the rule records). The literal name is passed so
    `scripts/live_rules.py::discover_runtime_toggles` sees the toggle. Flip SQL is in the SSoT."""
    try:
        from agents.market_intelligence.db import get_safeguard_state
        row = await get_safeguard_state("magna53_open_below_floor", "global", timeout=OPEN_FLOOR_READ_TIMEOUT_S)
    except Exception as e:  # loud-ok: fail toward shadow — never toward a block (see module note)
        logger.warning(f"{OPEN_FLOOR_TOGGLE} toggle read failed → '{OPEN_FLOOR_DEFAULT_MODE}': {e}")
        return OPEN_FLOOR_DEFAULT_MODE
    state = str(row["state"]).strip().lower() if row is not None and row["state"] is not None else ""
    if state in ("on", "off"):
        return state
    if state and state != "shadow":
        logger.warning(f"{OPEN_FLOOR_TOGGLE} row carries unknown state {state!r} → '{OPEN_FLOOR_DEFAULT_MODE}'")
    return OPEN_FLOOR_DEFAULT_MODE


async def find_flip_up_admission(ticker: str, alert_date: date) -> dict | None:
    """The first `ep_rt_floor_flip_up` audit row for (ticker, ET alert date), or None when the name
    was NOT admitted by the flip-up. Returns {tick_et, rt_gap, delayed_gap, authoritative,
    created_at} parsed from the row's JSON detail (each None when absent). Raises on a DB error or
    the timeout — the caller fails open."""
    pool = await get_pool()
    async with pool.acquire(timeout=OPEN_FLOOR_READ_TIMEOUT_S) as conn:
        row = await conn.fetchrow(FLIP_UP_ADMISSION_SQL, ticker, alert_date, timeout=OPEN_FLOOR_READ_TIMEOUT_S)
    if not row:
        return None
    out = {"tick_et": None, "rt_gap": None, "delayed_gap": None, "authoritative": None,
           "created_at": row["created_at"]}
    detail = row["detail"]
    if isinstance(detail, str) and detail.lstrip().startswith("{"):
        try:
            d = json.loads(detail)
            for k in ("tick_et", "rt_gap", "delayed_gap", "authoritative"):
                out[k] = d.get(k)
        except Exception:  # loud-ok: the detail is telemetry; the row's existence is the decision
            pass
    return out


async def check_flip_up_open_floor(
    ticker: str, alert_context: dict, orb_bar: dict | None, floor_pct: float | None,
) -> tuple[bool, str | None]:
    """#715 — return (ok, skip_reason). (False, reason) ONLY while the toggle is 'on' AND the alert
    was admitted by the real-time flip-up AND its 09:30 bar's open is strictly below the floor
    price. Every other path returns (True, None):

    - `floor_pct` None: the strategy did not opt in (the default — see `flip_up_open_floor_pct`).
    - mode 'off': nothing else is read.
    - not a flip-up admit: the rule is not read; no audit row.
    - no alert_date / prev close / usable open: `magna53_open_floor_unreadable` audit row, proceed.
    - open ≥ floor price: `magna53_open_floor_checked` (verdict clear), proceed.
    - open < floor price, 'shadow': `magna53_open_floor_checked` (verdict would_skip) +
      `magna53_open_below_floor_would_skip`, proceed — the entry is exactly today's.
    - open < floor price, 'on': `magna53_open_floor_checked` (verdict skip) + (False, reason).
    - any exception / timeout: a warning, proceed.

    The comparison is the study's: `orb_bar["open"] < prev_close × (1 + floor_pct/100)` (CEG
    2026-10-06 turned on 0.20%), the floor rounded to 6 decimals only to strip binary float noise
    so a true tie reads "at the floor". `prev_close` is `db.get_prev_close` — the detector's own
    Polygon denominator and the 4b re-check's — so the scan, 4a and 4b cannot disagree on one name
    on one day. The bar is the SAME 09:30 bar every later stage reads; no new data source.
    """
    if floor_pct is None:
        return True, None      # strategy did not opt in — see flip_up_open_floor_pct
    try:
        from agents.market_intelligence.db import _coerce_date, get_prev_close
        mode = await get_open_floor_mode()
        if mode == "off":
            return True, None
        alert_date = _coerce_date(alert_context.get("alert_date"))
        if alert_date is None:
            return True, None
        flip = await find_flip_up_admission(ticker, alert_date)
        if flip is None:
            return True, None      # not admitted by the flip-up — the rule is not read
        tick_et = flip.get("tick_et") or "?"
        # Bounded like the two reads above it, by asyncpg's own acquire + query `timeout=` (#621 —
        # never an external wait_for around a pooled call, which can hand a cancelled connection back
        # to the pool). A TimeoutError is an Exception → the outer handler → the entry proceeds. The
        # audit writes below are already 5 s-bounded and never raise (`db.log_audit_event`, #621).
        prev_close = await get_prev_close(ticker, alert_date, timeout=OPEN_FLOOR_READ_TIMEOUT_S)
        open_px = None
        try:
            open_px = float(orb_bar["open"]) if orb_bar and orb_bar.get("open") is not None else None
        except (TypeError, ValueError):
            open_px = None
        if not prev_close or prev_close <= 0 or open_px is None or open_px <= 0:
            await log_audit_event(
                "magna53_open_floor_unreadable",
                f"ORB {ticker} {alert_date} flip-up admit (tick {tick_et} ET) but prev close "
                f"{prev_close!r} / 09:30 open {open_px!r} — cannot judge, entry proceeds (mode={mode})",
                json.dumps({"ticker": ticker, "alert_date": str(alert_date), "mode": mode,
                            "prev_close": prev_close, "open": open_px, "floor_pct": floor_pct}),
            )
            return True, None
        # The study's arithmetic, with float noise removed: 100 × 1.09 is 109.00000000000001 in
        # binary, which would call an open of exactly $109.00 "below". Prices are cents and the
        # floor has at most 4 decimals, so rounding to 6 moves no real comparison (none of the 51
        # sat within 0.19% of the line) and makes a true tie read "at the floor" = enters.
        floor_price = round(prev_close * (1 + floor_pct / 100.0), 6)
        gap_at_open = (open_px - prev_close) / prev_close * 100.0
        below = open_px < floor_price
        verdict = "clear" if not below else ("skip" if mode == "on" else "would_skip")
        detail = json.dumps({
            "ticker": ticker, "alert_date": str(alert_date), "mode": mode, "verdict": verdict,
            "open": open_px, "floor_price": round(floor_price, 4), "prev_close": prev_close,
            "floor_pct": floor_pct, "gap_at_open_pct": round(gap_at_open, 4),
            "flip_up_tick_et": flip.get("tick_et"), "flip_up_rt_gap": flip.get("rt_gap"),
            "flip_up_delayed_gap": flip.get("delayed_gap"),
            "flip_up_authoritative": flip.get("authoritative"),
        })
        numbers = (f"09:30 open ${open_px:.2f} {'<' if below else '>='} floor ${floor_price:.2f} "
                   f"(prev close ${prev_close:.2f} × {1 + floor_pct / 100.0:.2f}; gap at open "
                   f"{gap_at_open:+.2f}% vs {floor_pct:g}%; flip-up tick {tick_et} ET)")
        await log_audit_event(
            "magna53_open_floor_checked",
            f"ORB {ticker} {numbers} — mode={mode}, verdict={verdict}", detail)
        if not below:
            return True, None
        if mode != "on":
            await log_audit_event(
                "magna53_open_below_floor_would_skip",
                f"ORB {ticker} {numbers} — SHADOW: would skip {SETUP_OPEN_BELOW_GAP_FLOOR}, "
                f"entry proceeds exactly as today", detail)
            return True, None
        return False, (
            f"{SETUP_OPEN_BELOW_GAP_FLOOR}: 09:30 open ${open_px:.2f} < floor ${floor_price:.2f} "
            f"({gap_at_open:+.1f}% vs {floor_pct:g}% floor, prev close ${prev_close:.2f}; "
            f"admitted by the real-time flip-up at {tick_et} ET)"
        )
    except Exception as e:
        # loud-ok: this rule may only ever REMOVE entries. Any failure inside it must land on
        # today's behaviour, never on a block — an exception here must not become a silent halt.
        logger.warning(f"flip-up open-floor rule failed for {ticker} (non-fatal, entry proceeds): {e}")
        return True, None


# ── Main pipeline ────────────────────────────────────────────────────────────

SpecBuilder = Callable[
    [dict, dict, dict | None, str], Awaitable[tuple[dict | None, str | None]]
]
# 4th positional arg is account_mode ('paper' | 'live'), threaded so the
# spec_builder can fetch equity from the correct Alpaca account when sizing.
# Added 2026-05-10 (#66 dual-account).
SkipHook = Callable[[str], Awaitable[None]]


def _should_auto_enter(account_mode: str, live_real_enabled: bool) -> bool:
    """Auto-submit the bracket immediately (True) vs. send a manual-confirm Telegram
    proposal (False).

    - paper                              -> True  (paper always auto-confirms)
    - live + live_real_enabled=True      -> True  (REAL-money auto-entry; operator-signed
                                                   2026-06-20, START-SMALL launch)
    - live + live_real_enabled=False     -> False (staged-paper ramp: proposal only)

    Live auto-entry has NO per-trade human gate, so it leans on the upstream
    `_check_safeguards` (LIVE_TRADING_ENABLED, /pause halt, max-positions, daily-loss,
    drawdown breaker) + `submit_entry`'s #345 /pause re-check + START-SMALL sizing
    (position_size_multiplier) + the position cap. live_real_enabled gates real money;
    safeguards.md HARD-gates it on /pause being verified-live.
    """
    return account_mode == "paper" or (account_mode == "live" and bool(live_real_enabled))


def _apply_composite_multiplier(baseline_shares: int, composite_multiplier: float) -> tuple[int, bool]:
    """Step-5b sizing arithmetic, pure → (shares, clamped).

    RED-3 safeguard clamp (operator-ruled 2026-07-12, rulings-pack R5): a multiplier sizes
    DOWN freely but may NEVER push size past the builder's baseline — the spec's shares are
    by construction cap-MAXIMAL under the 20%-capital + VIX-scaled-risk safeguards (both
    builders size AT risk_pct, clamped to 20% equity), so clamping to baseline re-imposes
    both caps with zero duplicated cap math. Raising the caps is a CHANGE_PROCESS on
    RISK_PCT / the 20% cap — never a multiplier backdoor. Pre-clamp, a >1.0 allocator step
    (ADR 0022) would have sized straight through the safeguards
    (composition_redteam_2026-07-12.md RED-3).
    """
    new_shares = math.floor(baseline_shares * composite_multiplier)
    if new_shares > baseline_shares:
        return baseline_shares, True
    return new_shares, False


def _phase_gate_skip_reason(strategy) -> str | None:
    """Field-only strategy-registry gate: disabled / shadow / deprecated.

    Returns the skip_reasons constant to block on, or None to proceed.
    Deliberately excludes the "paper phase on a live account" check (needs
    `current_account_mode()` at call time) so this stays a pure, easily
    testable predicate over the strategy row alone.

    'deprecated' (#424, ADR 0022 §1 — terminal, operator-signed 2026-07-05/06:
    9m_day2 retired as "9M is a condition not a setup"; flag_continuation
    retired as "replaced by HTF + Anticipation") is treated exactly like
    'shadow' here: no new paper/live entries, ever. Without this, a
    deprecated strategy would fall through to `resolve_account_mode_for_strategy`,
    which raises ValueError for any phase other than 'paper'/'live' — a crash
    instead of a clean skip.
    """
    from agents.market_intelligence.constants import NO_SUBMIT_PHASES
    if not strategy.enabled:
        return BLOCK_STRATEGY_DISABLED
    # NO_SUBMIT_PHASES (constants) is the SSoT for "never fires an order"; the
    # per-phase skip reason below is display only. A new no-submit phase added to
    # the set is blocked here automatically (2026-07-06 /simplify altitude).
    if strategy.phase in NO_SUBMIT_PHASES:
        return BLOCK_STRATEGY_DEPRECATED if strategy.phase == "deprecated" else BLOCK_STRATEGY_IN_SHADOW
    return None


async def _entry_ended_by_chase_cap(pool, trade_id, account_mode: str) -> bool:
    """True when `submit_entry` returned None because the #500 chase cap deliberately stopped
    this entry. The cap records it on the trade row (`_skip_chase_capped`: status 'cancelled', or
    'order_failed' on the post-retry branch, with a `setup:chase_cap_exceeded: ...` skip_reason) and
    sends its own page, so the row - not the bare None - is how a deliberate skip is told from a
    failed submit. Anything unreadable is NOT a chase-cap skip: the caller then pages as a failure,
    so an unknown None is never swallowed."""
    try:
        async with pool.acquire() as conn:
            reason = await conn.fetchval(
                "SELECT skip_reason FROM mi_live_trades WHERE id = $1 AND account_mode = $2",
                trade_id, account_mode,
            )
    except Exception as e:
        logger.warning(f"trade {trade_id}: chase-cap lookup after submit_entry=None failed "
                       f"({e}) - treating it as a failed submit")
        return False
    return isinstance(reason, str) and reason.startswith(SETUP_CHASE_CAP_EXCEEDED)


async def submit_trade_entry(
    *,
    alert_context: dict,
    spec_builder: SpecBuilder,
    regime_record: dict | None,
    strategy_label: str,
    signal_type: str,
    today: date,
    atr_14: float | None = None,
    success_title: str = "Order placed",
    stop_label: str = "Stop",
    on_skip: SkipHook | None = None,
    fade_midpoint_ratio: float | None = FADE_MIDPOINT_RATIO,
    # #490 — the real-time gap floor to re-check at submission, per STRATEGY.
    # None = skip (the DEFAULT, deliberately): `submit_trade_entry` is the shared funnel for
    # MAGNA53 *and* 9M Day 2, and MIN_GAP_PCT is MAGNA53's own criterion (9.0% since 2026-08-19,
    # was 10.0%). 9M Day 2's own bar is 3% gap OR 4% intraday gain (`ninem_detector._MIN_GAP_PCT`),
    # so enforcing MAGNA53's floor there would silently rewrite ANOTHER strategy's entry
    # discipline. Same idiom as fade_midpoint_ratio.
    rt_gap_floor_pct: float | None = None,
    # #715 (2026-10-31, operator "Take all recs") — the gap floor (percent) the flip-up OPEN rule
    # measures against, per STRATEGY: a name admitted by the real-time flip-up whose 09:30 bar
    # opened below `prev_close × (1 + floor/100)` is skipped (`setup:open_below_gap_floor`) while
    # the `magna53_open_below_floor` toggle is 'on'; recorded only in 'shadow' (the deploy default).
    # None = the rule is NEVER read (the DEFAULT, deliberately — same idiom as rt_gap_floor_pct):
    # the small-cap paper lane and breakout v1 pass nothing, and 9M has no caller. Not keyed on
    # `rt_gap_floor_pct`, which the paper lane also passes. MAGNA53 passes `_MAGNA53_MIN_GAP_PCT`
    # from live_tracker.py — the day's floor, the same one the scan and stage 4b use.
    flip_up_open_floor_pct: float | None = None,
    aggregate_skips: bool = False,
    # #624 small-cap PAPER lane (2026-10-10): the ONE account this caller may submit to. When
    # set, the entry is BLOCKED (fail closed, before any bar fetch, sizing, row or order) unless
    # the strategy row resolves to exactly this mode — so a lane strategy whose phase was
    # changed can never reach the live account through this funnel. None (every existing
    # caller) = no check, byte-identical.
    require_account_mode: str | None = None,
    # #624: the #197 "CAP+1 CANDIDATE — consider acting manually" page is about the LIVE book;
    # the paper lane passes False so a paper small-cap never prompts a manual real-money trade.
    page_cap_plus_one: bool = True,
    # Breakout v1 PAPER (2026-10-30): the caller's own opening-range source, same signature as
    # `fetch_orb_bar_with_retry(ticker, today, strategy_label) -> dict | None`. Breakout v1 buys
    # the 5-MINUTE opening range (`orh5`), measured by its own job before it calls the funnel, so
    # it hands that range in here. None (every existing caller: MAGNA53 and the small-cap lane) =
    # `fetch_orb_bar_with_retry`, looked up at call time exactly as before — byte-identical.
    bar_fetcher: Callable[[str, date, str], Awaitable[dict | None]] | None = None,
) -> dict:
    """Single entry-submission pipeline.

    Required `alert_context` keys: ticker, ep_score, catalyst_quality, gap_pct.

    `spec_builder(alert_context, orb_bar, regime_record)` returns
    `(order_spec, skip_reason)`. The spec dict must contain orb_high, orb_low,
    entry_price, stop_loss_price, shares, position_size, risk_dollars.

    Every terminal skip/block/failure state calls `send_telegram_message`.
    No silent drops. The auto-enter SUCCESS path is log+audit only (#475,
    2026-07-15) — the WS FILLED alert is the single per-trade Telegram.
    """
    from agents.market_intelligence.broker.live_tracker import (
        _check_safeguards,
        _insert_skipped_trade,
        count_open_positions,
    )
    from agents.market_intelligence.broker.order_manager import submit_entry
    from agents.market_intelligence.broker.telegram_confirm import send_trade_proposal

    ticker = alert_context["ticker"]
    pool = await get_pool()

    # The strategy row `_skip` attributes a skipped signal to (its account_mode picks the skip row's
    # book AND the page's tag/chat). Since the #312 review (2026-11-07) there is ONE strategy read,
    # fresh, at step 0 below, and every skip after it labels from that row. Bound HERE, before
    # `_skip`, so the step-0 failure skip never reads a name that is not yet assigned.
    _skip_strategy = None
    # True only when the step-0 fresh read FAILED: that skip's ROW still lands (under the process
    # mode, the only book left to name) but its PAGE says "mode unknown" (#699), never a guessed book.
    _skip_mode_lookup_failed = False

    async def _skip(
        reason: str,
        icon: str = "⏭️",
        audit_event: str = "orb_skipped",
        action: str = ACTION_SKIPPED,
    ) -> dict:
        if on_skip:
            try:
                await on_skip(reason)
            except Exception as e:
                logger.warning(f"{strategy_label} {ticker}: on_skip hook raised — {e}")
        # #444: bound BEFORE the try so a resolve failure leaves this None rather than unbound.
        # strategy_mode_prefix(None) says "mode unknown" (main chat) — the skip and CAP+1 alerts
        # below degrade to that instead of silently vanishing into the except below them (a NameError
        # here would have been swallowed). Pre-#699 the fallback was the legacy-global PAPER tag, which
        # now also picks the chat, so a failed lookup would have sent a LIVE entry's page to Apollo Paper.
        _skip_mode = None
        try:
            # Attribute the filtered trade to the OWNING strategy's account so the EOD summary
            # shows a live-strategy skip under LIVE, not paper (operator 7/8). Resolved here
            # (skip path only) to avoid touching the main flow; the helper phase-guards + falls
            # back to the global mode, so no silent except.
            _skip_mode = get_strategy_account_mode(_skip_strategy)
            await _insert_skipped_trade(
                ticker, today, alert_context, regime_record, reason,
                signal_type=signal_type, account_mode=_skip_mode,
            )
        except Exception as e:
            # This swallow is WHY the #465 constraint drift ran unnoticed from 2026-08-01 to
            # 2026-08-03: the insert raised on every skip, the ERROR went to the container log,
            # and nothing operator-facing changed until the missing row let a duplicate Telegram
            # through. Keep failing OPEN (a recording failure must never alter entry behaviour)
            # but make it VISIBLE -- an *_error audit row is on the alerting path.
            logger.error(f"{strategy_label} {ticker}: _insert_skipped_trade raised — {e}")
            try:
                # REUSE the event the scheduler's out-of-ORB path already emits
                # (scheduler.py ~1005) rather than minting a second name for the same class --
                # two names for one failure make any aggregation over it quietly wrong.
                await log_audit_event(
                    "skip_row_write_error",
                    f"{ticker} {today} entry-pipeline skip row NOT persisted — "
                    f"{type(e).__name__}: {e}",
                )
            except Exception:  # loud-ok: log_audit_event self-catches; the logger.error above already fired
                pass
        try:
            await log_audit_event(audit_event, f"{strategy_label} {ticker} — {reason}")
        except Exception:  # loud-ok: log_audit_event() never raises — self-catches + logs internally (db.py); a Telegram skip/block alert always follows below (its own try/except is loud)
            pass
        # #699 review: label with the OWNING strategy's account (`_skip_mode`, resolved above), never
        # the bare default - that is `current_account_mode()` = paper in every prod container, so an
        # infra:* page for a LIVE entry (INFRA_NO_BAR ...) would have moved to the paper chat.
        # One tag for the skip page and the CAP+1 page below: both name the same signal's book.
        _tag = strategy_mode_prefix(None if _skip_mode_lookup_failed else _skip_mode)
        # aggregate_skips=True: caller emits one grouped digest after gather().
        # infra:* always pings immediately (no-silent-failures rule); filter /
        # setup / block reasons stay aggregated.
        is_infra = isinstance(reason, str) and reason.startswith("infra:")
        if not aggregate_skips or is_infra:
            try:
                await send_telegram_message(
                    f"{_tag}{icon} *{ticker}* {strategy_label} skipped — {humanize(reason)}"
                )
            except Exception as e:
                logger.error(f"{strategy_label} {ticker}: telegram skip alert failed — {e}")
        # #197: a game_changer blocked by the FLAT global max-positions cap is a
        # CAP+1 CANDIDATE. Surface it IMMEDIATELY + actionably (independent of skip
        # aggregation) so the operator can take it manually — the cap+1 rule is
        # SHADOW-only, Apollo will NOT auto-enter it. Additive Telegram; no
        # decision/trade-state change. Scoped to BLOCK_MAX_POSITIONS only (not the
        # per-strategy slot cap) to stay consistent with the policy ("bend the flat
        # 5-slot cap to a 6th") AND with the durable ledger, whose skip_category
        # 'cap_blocked' maps from block:max_positions alone — alert ↔ ledger parity.
        try:
            _cq = (alert_context.get("catalyst_quality") or "")
            _is_cap = isinstance(reason, str) and reason.startswith(BLOCK_MAX_POSITIONS)
            if page_cap_plus_one and _is_cap and _cq == "game_changer":
                await send_telegram_message(
                    f"{_tag}🌟🚫 *CAP+1 CANDIDATE — {ticker}*\n"
                    f"game\\_changer · score {alert_context.get('ep_score', '?')} · "
                    f"blocked by full position cap.\n"
                    f"_Would auto-enter under the cap+1 rule (SHADOW — not live). "
                    f"Apollo will NOT take it; consider acting manually._"
                )
        except Exception as e:
            logger.error(f"{strategy_label} {ticker}: cap+1 candidate alert failed — {e}")
        return {"ticker": ticker, "action": action, "reason": reason}

    # 0. THE strategy row — ONE FRESH READ, before anything else, reused by every stage below:
    # the dedup book (1), the open-position guard (1b), the phase gate (1a), the lane bind (1c),
    # the safeguards' account (2), the spec builder's account (5), the sizing knob (5b) and
    # `live_real_enabled` (6). #312 review (2026-11-07): the registry cache is PER PROCESS —
    # his Demote press and the typed `/strategy <id> demote|disable` run in the market agent and
    # invalidate THAT cache; this funnel runs in apollo-execution, whose cache learned nothing, so
    # a cached read here routed a NEW entry on the OLD phase (a LIVE bracket the morning after a
    # live→paper demote) until the container's next restart. `get_strategy_fresh` is a primary-key
    # SELECT of the committed row; the press's one-transaction commit is therefore visible to the
    # very next entry. In-flight entries that read the row before the press commits still submit
    # on the old phase — inherent, and said on the press's answer.
    #
    # A read that FAILS skips FAIL-CLOSED (`infra:strategy_unreadable`, an immediate page — infra
    # reasons are never batched) — never a cached row, never the process-mode guess the pre-#312
    # dedup step degraded to (#444/#465): that guess decided only a LABEL then, because the phase
    # gate re-read the row; with one read it would decide WHICH ACCOUNT TRADES. A DB that cannot
    # answer this SELECT cannot answer the dedup SELECT two lines down either, so no entry that
    # would have reached an order is lost to this. `_skip_mode_lookup_failed` tags the page
    # "mode unknown" (main chat, #699) and the skip row lands under the process mode, exactly as
    # the failed-lookup page and row did before.
    #
    # #465 (money-path audit R4): the two pre-checks below and the ON CONFLICT target had NO
    # account_mode filter, violating dual-account invariant 3 ("account_mode filter on every
    # trade query"). A PAPER row therefore suppressed a LIVE entry on the same ticker/day —
    # fail-safe in direction (skip, never double-order) but a REAL entry silently dropped and
    # mislabeled `window:duplicate`. Fail-safe: if the strategy is unknown (legacy path /
    # pre-seed), fall back to the process-wide mode — which reproduces exactly the pre-#465
    # behaviour for that case rather than inventing a new one.
    from agents.market_intelligence.strategies import registry as _registry
    try:
        strategy = await _registry.get_strategy_fresh(signal_type)
    except Exception as e:  # loud-ok: FAIL CLOSED — skipped + paged + audited; never a cached phase
        logger.error(f"{strategy_label} {ticker}: the strategy row could not be read fresh ({e}) — "
                     f"entry skipped (fail-closed), never routed on a cached phase")
        _skip_mode_lookup_failed = True
        # The one name the other label-resolve failures already use (constants.resolve_strategy_mode_nonfatal):
        # its `_error` suffix lands it in the morning error banner beside the skip's own page.
        await log_audit_event(
            STRATEGY_MODE_RESOLVE_ERROR,
            f"{signal_type}: the strategy row could not be read fresh in the entry funnel for {ticker} - "
            f"entry skipped {INFRA_STRATEGY_UNREADABLE} (fail-closed; the skip row lands under the "
            f"process mode, the page says mode unknown)",
            detail=str(e)[:400],
        )
        return await _skip(f"{INFRA_STRATEGY_UNREADABLE}: {type(e).__name__}: {str(e)[:160]}", icon="⚠️")
    _skip_strategy = strategy    # every skip from here on labels from the one fresh row
    # #444 pins that a LABEL-resolver failure must not break the entry path. The row is in hand;
    # `get_strategy_account_mode` is a pure function over it (phase-guarded, never raises in prod),
    # and if it did the dedup BOOK degrades to the process mode exactly as before — that is the
    # pre-#465 behaviour for a label miss, not a cached phase: the gate, the safeguards and the
    # sizing below still read the fresh row directly.
    try:
        _dedup_mode = (get_strategy_account_mode(strategy)
                       if strategy is not None else current_account_mode())
    except Exception as e:  # loud-ok: falls back to the pre-#465 behaviour; logged + audited, never silent
        logger.warning(f"{strategy_label} {ticker}: dedup mode resolve failed ({e}) — "
                       f"falling back to process mode")
        _dedup_mode = current_account_mode()
        _skip_mode_lookup_failed = True
        await log_audit_event(
            STRATEGY_MODE_RESOLVE_ERROR,
            f"{signal_type}: account-mode label resolve failed in the entry funnel for {ticker} - "
            f"dedup/skip book falls back to the process mode, any page says mode unknown",
            detail=str(e)[:400],
        )
    # 1. Duplicate check — trade row already exists for this ticker+date.
    async with pool.acquire() as conn:
        exists = await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM mi_live_trades "
            "WHERE ticker=$1 AND alert_date=$2 AND account_mode=$3)",
            ticker, today, _dedup_mode,
        )
    if exists:
        logger.debug(f"{strategy_label} {ticker}: trade row already exists")
        try:
            await log_audit_event(
                "orb_duplicate", f"{strategy_label} {ticker} — {WINDOW_DUPLICATE}"
            )
        except Exception:  # loud-ok: log_audit_event() never raises — self-catches + logs internally (db.py); logger.debug already fired above, and the underlying trade row already exists from a prior telemetered pass
            pass
        # Not a failure — silent is correct here. It's already been handled once.
        return {"ticker": ticker, "action": ACTION_SKIPPED, "reason": WINDOW_DUPLICATE}

    # 1b. Open-position guard — block if we already hold this ticker from any
    # prior alert_date. Prevents cross-strategy / cross-day double exposure
    # (e.g. TEAM 5/04: 9M Day 2 placed bracket while MAGNA53 5/01 fill still
    # open). Same-day dedup above handles the within-day case; this catches
    # multi-day. `status='filled' AND remaining_shares > 0` is the canonical
    # "we own shares" signal (matches update_open_positions_live).
    async with pool.acquire() as conn:
        already_open = await conn.fetchval(
            """
            SELECT alert_date FROM mi_live_trades
            WHERE ticker = $1
              AND status = 'filled'
              AND remaining_shares > 0
              AND alert_date != $2
              AND account_mode = $3
            ORDER BY alert_date DESC
            LIMIT 1
            """,
            ticker, today, _dedup_mode,
        )
    if already_open is not None:
        reason = f"{BLOCK_TICKER_OPEN_POSITION}: open since {already_open.isoformat()}"
        return await _skip(
            reason, icon="🚫",
            audit_event="orb_blocked", action=ACTION_BLOCKED,
        )

    # 1a. Strategy phase gate — on the row read FRESH at step 0 (no second read: one row decides
    # the dedup book, the gate, the account and the size, so they cannot disagree). Fail-open if
    # the strategy isn't in the registry (legacy code path / pre-deploy state). Once seeded, the
    # gate is the single per-strategy enable/disable surface.
    if strategy is not None:
        _phase_block = _phase_gate_skip_reason(strategy)
        if _phase_block is not None:
            return await _skip(
                _phase_block, icon="🚫",
                audit_event="orb_blocked", action=ACTION_BLOCKED,
            )
        if strategy.phase == "paper" and current_account_mode() == "live":
            return await _skip(
                BLOCK_PAPER_STRATEGY_ON_LIVE, icon="🚫",
                audit_event="orb_blocked", action=ACTION_BLOCKED,
            )

    # 1c. #624 — a caller bound to ONE account (the small-cap PAPER lane) refuses any strategy
    # row that does not resolve to it, BEFORE safeguards / bar fetch / sizing / the trade row /
    # any order. It runs AFTER steps 1, 1b and 1a above, and 1b / 1a can already have written a
    # skipped-trade row (through `_skip`) into the book the phase resolves to — 1c's guarantee is
    # no ORDER and no placed-trade row in the wrong book, not "no row at all". 1c itself is
    # deliberately NOT through `_skip`, which would add one more skipped row to that book. Audit
    # row here; the caller pages (it knows which lane it is).
    if require_account_mode is not None:
        try:
            _bound_mode = (resolve_account_mode_for_strategy(strategy)
                           if strategy is not None else None)
        except Exception:  # loud-ok: an unresolvable phase IS a mismatch — fail closed below
            _bound_mode = None
        if _bound_mode != require_account_mode:
            _mm_reason = (f"{BLOCK_ACCOUNT_MODE_MISMATCH}: {signal_type} resolves to "
                          f"{_bound_mode!r}, this entry path submits only to "
                          f"{require_account_mode!r}")
            try:
                await log_audit_event("orb_blocked", f"{strategy_label} {ticker} — {_mm_reason}")
            except Exception:  # loud-ok: log_audit_event() self-catches; the caller pages on ACTION_BLOCKED
                pass
            return {"ticker": ticker, "action": ACTION_BLOCKED, "reason": _mm_reason}

    # 2. Safeguards — position cap / daily loss / circuit breaker.
    # Resolve account_mode from strategy here (pre-spec-builder) so safeguards
    # filter by the correct mode AND so spec_builder can route alpaca calls
    # to the correct account for equity sizing.
    if strategy is not None:
        _safeguard_mode = resolve_account_mode_for_strategy(strategy)
    else:
        _safeguard_mode = current_account_mode()
    ok, sg_reason, drawdown_multiplier = await _check_safeguards(
        account_mode=_safeguard_mode, signal_type=signal_type,
    )
    if not ok:
        return await _skip(sg_reason, icon="🚫", audit_event="orb_blocked", action=ACTION_BLOCKED)

    # 2b. #452 exposure-family SHADOW (premortem R1, sitting-ruled 7/12 B3): observe-only —
    # emits audit + Telegram when this entry would lift same-family (active-theme) exposure
    # above the threshold. NEVER blocks; error-wrapped so it can never affect the entry
    # (the #94-hook pattern). Blocking = the operator fork after ~2 clean weeks
    # (exposure_family_cap_promotion review).
    try:
        from agents.market_intelligence.exposure_family import shadow_check_and_emit
        await shadow_check_and_emit(ticker, _safeguard_mode, strategy_label)
    except Exception as _fe:
        logger.warning(f"exposure_family shadow check failed for {ticker} (non-fatal): {_fe}")

    # 3. Bar fetch with retry (or the caller's own opening-range source — breakout v1's 5-minute range).
    _fetch_bar = bar_fetcher if bar_fetcher is not None else fetch_orb_bar_with_retry
    orb_bar = await _fetch_bar(ticker, today, strategy_label)
    if not orb_bar:
        return await _skip(
            f"{INFRA_NO_BAR}: {BAR_RETRY_MAX} retries exhausted",
            icon="⚠️",
        )
    try:
        await log_audit_event(
            "orb_bar_fetched",
            f"{strategy_label} {ticker} O={orb_bar['open']:.2f} "
            f"H={orb_bar['high']:.2f} L={orb_bar['low']:.2f} "
            f"range={orb_bar['high']-orb_bar['low']:.2f}",
        )
    except Exception:  # loud-ok: log_audit_event() never raises — self-catches + logs internally (db.py); pipeline proceeds identically regardless (audit-only OHLC record for /why)
        pass

    # 4. Fade guard.
    fade_ok, fade_reason = await check_fade_guard(ticker, orb_bar, fade_midpoint_ratio)
    if not fade_ok:
        return await _skip(fade_reason, audit_event="orb_faded")

    # 4a. #715 flip-up open rule (2026-10-31, operator "Take all recs") — a MAGNA53 alert admitted
    # by the real-time flip-up is not entered when its 09:30 bar OPENED below the gap floor price.
    # Placed BEFORE 4b exactly as the study replayed option (b): the open test first, then today's
    # mechanics (the live-price re-check, sizing, the #500 submit). Reads the bar stage 3 already
    # fetched; opt-in per strategy via `flip_up_open_floor_pct` (MAGNA53 only); three-mode toggle,
    # 'shadow' by default = the entry proceeds and an audit row says what the rule would have done.
    # Fails open on every non-answer; see check_flip_up_open_floor.
    open_ok, open_reason = await check_flip_up_open_floor(
        ticker, alert_context, orb_bar, flip_up_open_floor_pct)
    if not open_ok:
        return await _skip(open_reason, audit_event="orb_open_below_gap_floor")

    # 4b. #490 real-time gap re-check — enforce MIN_GAP_PCT at SUBMISSION, not just at the scan
    # tick that wrote the alert row hours earlier. Placed here, beside the fade guard, because it
    # is the same class of gate (setup quality read off live price) and it must run BEFORE sizing
    # and submission. Fails open on every non-answer; see check_rt_gap_floor.
    gap_ok, gap_reason = await check_rt_gap_floor(ticker, alert_context, rt_gap_floor_pct)
    if not gap_ok:
        return await _skip(gap_reason, audit_event="orb_gap_below_floor")

    # 5. Strategy-specific spec build. Pass account_mode so the builder
    # fetches equity from the correct Alpaca account when sizing.
    order_spec, spec_reason = await spec_builder(
        alert_context, orb_bar, regime_record, _safeguard_mode,
    )
    if not order_spec:
        msg = spec_reason or "order spec failed"
        return await _skip(msg, audit_event="orb_skipped")

    # 5b. Composite sizing multiplier:
    #     final = per_strategy_multiplier (#65) × drawdown_tier_multiplier (2026-05-18)
    #
    # Per-strategy (#65): 9M Day 2 ramps at e.g. 0.5× without touching its
    # builder. Drawdown tier (2026-05-18): REDUCE = 0.5×, WATCH/OK = 1.0×.
    # Composition is methodology-correct — bleed weeks compound conservative
    # sizing across both axes (e.g. 9M Day 2 0.5× × REDUCE 0.5× = 0.25×).
    #
    # #628 (2026-09-07): the field is read DIRECTLY. The prior
    # `getattr(strategy, "position_size_multiplier", None) or 1.0` defaulted on EVERY entry
    # because registry.Strategy never carried the field — the #65 knob sat at 1.0 for four
    # months while the column, the drift check and the docs all said it acted. A missing
    # attribute is now an AttributeError (loud), never a silent 1.0. `strategy is None`
    # (unregistered / pre-seed strategy) keeps 1.0 = today's full sizing — the only answer
    # that does not change a position size on a config gap (THE LINE). A registry read that
    # RAISES has already skipped this entry at step 0 (fail-closed, `infra:strategy_unreadable`);
    # a NULL / non-finite cell resolves to 1.0 in registry._coerce_position_size_multiplier.
    # The knob is read from the row fetched FRESH at step 0 (#312): a `/strategy <id>` change
    # committed in the market agent sizes the very next entry here, with no restart.
    strategy_multiplier = 1.0
    if strategy is not None:
        strategy_multiplier = float(strategy.position_size_multiplier)
    composite_multiplier = strategy_multiplier * drawdown_multiplier
    if composite_multiplier != 1.0 and order_spec.get("shares"):
        baseline_shares = int(order_spec["shares"])
        new_shares, clamped = _apply_composite_multiplier(baseline_shares, composite_multiplier)
        if clamped:
            try:
                await log_audit_event(
                    "sizing_multiplier_clamped",
                    f"{strategy_label} {ticker}: composite {composite_multiplier:.2f}x would size "
                    f"past builder baseline {baseline_shares} — clamped to baseline "
                    f"(20%/risk caps re-imposed)",
                )
            except Exception:  # loud-ok: log_audit_event() self-catches; the clamp already applied above
                pass
        if new_shares < 1:
            return await _skip(
                f"setup:size_too_small: post-multiplier ({composite_multiplier:.2f}x "
                f"= strategy {strategy_multiplier:.2f}x × drawdown {drawdown_multiplier:.2f}x) "
                f"shares < 1",
                audit_event="orb_skipped",
            )
        risk_per_share = float(order_spec.get("risk_per_share") or 0)
        entry_price = float(order_spec.get("entry_price") or 0)
        order_spec["shares"] = new_shares
        order_spec["position_size"] = round(new_shares * entry_price, 2)
        order_spec["risk_dollars"] = round(new_shares * risk_per_share, 2)
        # #571: keep risk_dollars_actual (the dollar risk actually placed) in
        # lockstep with this further reduction — same formula as risk_dollars
        # just above, so the pair stays consistent (both now reflect the
        # 20%-cap AND the composite multiplier). This step's own reduction is
        # already separately audited (sizing_multiplier_clamped /
        # per_strategy_sizing_applied below); this line only prevents
        # risk_dollars_actual from going stale relative to the final shares.
        order_spec["risk_dollars_actual"] = order_spec["risk_dollars"]
        try:
            await log_audit_event(
                "per_strategy_sizing_applied",
                f"{strategy_label} {ticker} composite={composite_multiplier:.2f}x "
                f"(strategy {strategy_multiplier:.2f}x × drawdown {drawdown_multiplier:.2f}x) → "
                f"shares={new_shares} risk=${order_spec['risk_dollars']:.0f}",
            )
        except Exception:  # loud-ok: log_audit_event() never raises — self-catches + logs internally (db.py); sizing math (order_spec) already mutated above this block, unaffected by the audit write
            pass

    # 6. Insert trade row — ATOMIC recount + insert (+ auto-enter confirm flip)
    # under the per-mode advisory cap lock (#461 TOCTOU fix, operator-approved
    # design docs/decisions/461_toctou_cap_design_2026-07-18.md).
    #
    # STEP 2's _check_safeguards is the cheap EARLY gate; between it and here
    # sit multiple awaits (exposure shadow, bar-fetch retry up to ~30s, fade
    # guard, spec build), so its count can be stale by insert time — concurrent
    # candidates (the ORB monitor's Semaphore(5)+gather) could all pass STEP 2
    # on the same count and overshoot the cap. This ONE transaction is the
    # AUTHORITATIVE check: pg_advisory_xact_lock serializes every entry funnel
    # in the same account_mode (coroutines, overlapping ORB triggers, AND
    # processes — EXECUTION_MODE=http; the lock lives in Postgres, the #151
    # lesson), the recount reads committed state via the SAME
    # count_open_positions SQL as STEP 2 (single SoT, zero drift), and the
    # insert + confirm flip commit BEFORE the lock releases — the next
    # waiter's recount necessarily sees this row. Paper never serializes
    # against live: hashtext('paper') != hashtext('live') (#66). No external
    # I/O inside the lock — the Alpaca submit stays post-commit (step 7); lock
    # hold time = recount + insert + update = single-digit ms. An error inside
    # the txn rolls back (lock auto-releases) and takes the existing
    # orb_pipeline_crash path. Cap VALUE, counting vocabulary (#436), and
    # skip-reason formats are UNCHANGED — only WHEN the count is read moved.
    account_mode = _safeguard_mode
    is_paper = account_mode == "paper"
    live_real_enabled = bool(strategy.live_real_enabled) if strategy else False
    # Auto-enter vs. staged-paper proposal (see _should_auto_enter): paper
    # auto-confirms; a phase=live strategy auto-enters REAL money only when
    # live_real_enabled=True (operator-signed 2026-06-20). Computable pre-txn —
    # both inputs already in scope.
    auto_enter = _should_auto_enter(account_mode, live_real_enabled)

    # #687 B (2026-10-01): the EXIT RULE this trade is entered under, stamped on the row inside
    # the same transaction as the insert and kept for life. 'depth' only for a MAGNA53 or
    # small-cap-lane (`magna53_smallcap`, 2026-10-10) entry while
    # `mi_safeguard_state('magna53_depth_exit', <THIS ROW'S account_mode>)` is on (fails CLOSED →
    # today's rule). Read here, OUTSIDE the cap lock (no I/O inside it beyond the row writes); a
    # toggle flip after this moment never touches this trade.
    from agents.market_intelligence.broker.order_manager import resolve_exit_rule_stamp
    exit_rule_stamp = await resolve_exit_rule_stamp(signal_type, account_mode)
    # Setup (buy-rule) version stamp (operator 2026-11-25; setup_versions.py): a pure lookup, None for
    # every strategy without a version registry (MAGNA53 and the rest — no extra statement for them).
    setup_version_stamp = current_setup_version(signal_type)

    cap_reason: str | None = None
    trade_id = None
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.fetchval(
                "SELECT pg_advisory_xact_lock($1, hashtext($2))",
                _CAP_LOCK_NAMESPACE, account_mode,
            )
            open_count = await count_open_positions(conn, account_mode)
            # #576 (2026-08-19, MRNA): a same-ticker/alert_date/account_mode
            # racer can commit its row in the gap between STEP 1's dedup
            # check (run OUTSIDE this lock — the exact TOCTOU window #461
            # fixed for the CAP count) and this recheck. When that racer is
            # THIS candidate's own sibling (the dual bar_stream/cron ORB
            # trigger, #475), the row that pushed open_count to/past the cap
            # can be this ticker's OWN just-filled entry — the operator then
            # reads "max positions reached" on a name already in the book,
            # which looks like a missed trade on a stock we hold. A same-
            # ticket race that lands BEFORE the cap is full already resolves
            # correctly via the INSERT's own `ON CONFLICT DO NOTHING` below
            # (silent WINDOW_DUPLICATE — proven by
            # test_same_ticker_conflict_still_window_duplicate_no_lock_leak);
            # the ONLY gap is when the cap check fires FIRST and never lets
            # that ON CONFLICT branch run. Checking for a same-key row before
            # the cap short-circuit closes that gap without loosening the cap
            # for anyone else's genuinely-new candidacy — a real cap block
            # for a DIFFERENT ticker is completely unaffected.
            _self_row_exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM mi_live_trades "
                "WHERE ticker=$1 AND alert_date=$2 AND account_mode=$3)",
                ticker, today, account_mode,
            )
            if _self_row_exists:
                pass  # let the INSERT below hit ON CONFLICT DO NOTHING -> WINDOW_DUPLICATE
            elif open_count >= MAX_CONCURRENT_LIVE_POSITIONS:
                # Byte-identical reason format to the STEP-2 gate — the
                # ledger's 'cap_blocked' mapping + the #197 CAP+1 alert both
                # match on it.
                cap_reason = cap_block_reason(
                    open_count, MAX_CONCURRENT_LIVE_POSITIONS, account_mode,
                )
            else:
                # Per-strategy cap (#65) — identical TOCTOU shape, covered by
                # the same per-mode lock. NULL = share global cap, no gate.
                strat_cap = await conn.fetchval(
                    "SELECT max_concurrent_positions FROM mi_strategies WHERE strategy_id = $1",
                    signal_type,
                )
                if strat_cap is not None:
                    strat_open = await count_open_positions(
                        conn, account_mode, signal_type,
                    )
                    if strat_open >= int(strat_cap):
                        cap_reason = strategy_cap_block_reason(
                            signal_type, strat_open, strat_cap, account_mode,
                        )
            if cap_reason is None:
                trade_id = await conn.fetchval(
                    """
                    INSERT INTO mi_live_trades
                        (ticker, alert_date, ep_score, catalyst_quality, gap_pct, regime,
                         status, orb_high, orb_low, atr_14,
                         entry_price, entry_shares, stop_price, hard_stop,
                         position_size, risk_dollars, signal_type, account_mode,
                         risk_dollars_actual, proposed_at, ep_score_scale)
                    VALUES ($1,$2,$3,$4,$5,$6,'pending_confirmation',$7,$8,$9,
                            $10,$11,$12,$12,$13,$14,$15,$16,$17,NOW(),$18)
                    ON CONFLICT (ticker, alert_date, account_mode) DO NOTHING
                    RETURNING id
                    """,
                    ticker, today,
                    alert_context.get("ep_score", 0),
                    alert_context.get("catalyst_quality"),
                    alert_context.get("gap_pct"),
                    regime_record.get("regime") if regime_record else None,
                    order_spec["orb_high"], order_spec["orb_low"], atr_14,
                    order_spec["entry_price"], float(order_spec["shares"]),
                    order_spec["stop_loss_price"],
                    order_spec["position_size"], order_spec["risk_dollars"],
                    signal_type, account_mode,
                    # #571: nullable — the pre-cap `risk_dollars` budget above is
                    # unaffected; this is the dollar risk actually placed by the
                    # final (possibly cap-truncated) share count. .get() because
                    # this key postdates some historical spec_builder shapes.
                    order_spec.get("risk_dollars_actual"),
                    # the alert's own scale, copied with its score (design C4):
                    # appended last so the pinned positions above do not move.
                    scale_tag_of_copy(alert_context, today),
                )
                if trade_id and exit_rule_stamp:
                    # #687 B: the exit-rule stamp, atomic with the row's creation. The INSERT
                    # above is untouched (its positional parameters are pinned); NULL — every
                    # row the toggle did not stamp — is today's rule.
                    await conn.execute(
                        "UPDATE mi_live_trades SET exit_rule = $2 WHERE id = $1",
                        trade_id, exit_rule_stamp,
                    )
                if trade_id and setup_version_stamp:
                    # The buy-rule version this row was entered under, atomic with its creation
                    # (same shape as the exit-rule stamp; the INSERT's pinned parameters untouched).
                    await conn.execute(
                        "UPDATE mi_live_trades SET setup_version = $2 WHERE id = $1",
                        trade_id, setup_version_stamp,
                    )
                if trade_id and auto_enter:
                    # Auto-enter confirm flip INSIDE the same transaction: the
                    # row becomes countable (OPEN_POSITION_STATUSES includes
                    # 'confirmed', not 'pending_confirmation' — #436)
                    # atomically with the recount, closing the former sub-ms
                    # pending→confirmed gap as well.
                    await conn.execute(
                        "UPDATE mi_live_trades SET status='confirmed', confirmed_at=NOW() WHERE id=$1",
                        trade_id,
                    )
        # Transaction committed here → advisory xact lock released.

    if cap_reason is not None:
        # The race actually fired: STEP 2 passed on a then-current count that
        # went stale before insert. Observe-only telemetry — this event is the
        # #461 verify-live signal (a fired event in prod = the fix working).
        try:
            await log_audit_event(
                "cap_recheck_blocked",
                f"{strategy_label} {ticker} — insert-time cap recheck blocked: {cap_reason}",
            )
        except Exception:  # loud-ok: log_audit_event() never raises — self-catches + logs internally (db.py); the _skip below Telegrams + ledgers the block itself
            pass
        return await _skip(
            cap_reason, icon="🚫", audit_event="orb_blocked", action=ACTION_BLOCKED,
        )

    if not trade_id:
        logger.debug(f"{strategy_label} {ticker}: trade row insert hit unique conflict")
        # #734 (AII 2026-11-11): a sibling path (bar_stream vs cron, #475) wrote this
        # ticker-day's row AFTER this path passed STEP 1, so the attempt ended here after
        # bar fetch and sizing with no row at all. Same outcome as STEP 1's dedupe; the
        # audit row makes the stop readable in /why. Audit only — behaviour unchanged.
        try:
            await log_audit_event(
                "orb_duplicate",
                f"{strategy_label} {ticker} — {WINDOW_DUPLICATE} (insert-time: a sibling "
                f"entry path wrote this ticker-day's row first)",
            )
        except Exception:  # loud-ok: log_audit_event() never raises — self-catches + logs internally (db.py); the return below is identical either way
            pass
        return {"ticker": ticker, "action": ACTION_SKIPPED, "reason": WINDOW_DUPLICATE}

    # 7. Submit bracket. All _check_safeguards rules ran at STEP 2 + the cap
    # recheck above; submit_entry re-checks the /pause halt (defense in depth).
    if auto_enter:
        _mode_label = "paper" if is_paper else "LIVE real-$"
        logger.info(f"{strategy_label} {_mode_label} auto-enter: {ticker} (trade_id={trade_id})")
        order = await submit_entry(trade_id)
        if not order and await _entry_ended_by_chase_cap(pool, trade_id, account_mode):
            # REGN 2026-10-30 (message-only): the chase cap skipped this entry ON PURPOSE and has
            # already sent its own page ("No entry for X: ..."); its audit row is
            # `entry_chase_cap_skipped`, written by submit_entry. The old tail read the None as a
            # failed submit and paged "auto-enter failed" a second time, plus an `orb_order_failed`
            # row (which the weekly review counts as a failure). A genuine failure still pages below.
            logger.info(f"{strategy_label} {ticker}: entry skipped by the chase cap "
                        f"(trade_id={trade_id}) - no failure page")
            return {"ticker": ticker, "action": ACTION_CHASE_CAP_SKIPPED,
                    "reason": SETUP_CHASE_CAP_EXCEEDED, "trade_id": trade_id}
        if not order:
            logger.error(
                f"{strategy_label} {ticker}: submit_entry returned None "
                f"(trade_id={trade_id}) — check mi_live_trades.skip_reason"
            )
            try:
                await log_audit_event(
                    "orb_order_failed",
                    f"{strategy_label} {ticker} — submit_entry returned None "
                    f"(trade_id={trade_id})",
                )
            except Exception:  # loud-ok: log_audit_event() never raises — self-catches + logs internally (db.py); logger.error already fired above, and the failure Telegram below is unconditional (not gated on this try)
                pass
            # #647: HTML layer — `trade_id` is one bare `_`, so this page 400'd legacy Markdown
            # (IONQ 2026-09-08) and reached the operator only through the plain retry.
            await send_telegram_message(md_to_html(
                f"{mode_prefix(account_mode)}⚠️ *{ticker}* {strategy_label} auto-enter failed — "
                f"check logs (trade_id={trade_id})"
            ), parse_mode="HTML")
            return {"ticker": ticker, "action": ACTION_AUTO_ENTER_FAILED}

        try:
            await log_audit_event(
                "orb_order_placed",
                f"{strategy_label} {ticker} entry=${order_spec['entry_price']:.2f} "
                f"stop=${order_spec['stop_loss_price']:.2f} "
                f"shares={order_spec['shares']} "
                f"risk=${order_spec['risk_dollars']:.0f} trade_id={trade_id}",
            )
        except Exception:  # loud-ok: log_audit_event() never raises — self-catches + logs internally (db.py); trade already durable in mi_live_trades + submitted to Alpaca before this line, and the success Telegram below is unconditional
            pass
        # #475 (2026-07-15, noise reduction): the "order placed (pending trigger)"
        # Telegram is DROPPED — a pending stop-limit is not yet a trade. The WS
        # FILLED alert (trade_stream._process_entry_fill: entry price, shares,
        # stop) is the sole per-trade Telegram. Placement stays observable via
        # this log line + the orb_order_placed audit row above. The former
        # theme-membership Telegram append (C8) went with the message; theme
        # context lives in the EP alert/briefing surfaces.
        logger.info(
            f"{strategy_label} {success_title} [{account_mode}]: {ticker} "
            f"stop-limit BUY @${order_spec['entry_price']:.2f} (pending trigger) | "
            f"{stop_label}: ${order_spec['stop_loss_price']:.2f} | "
            f"shares={order_spec['shares']} risk=${order_spec['risk_dollars']:.0f} | "
            f"cancels 10:00 ET if unfilled (trade_id={trade_id})"
        )
        return {"ticker": ticker, "action": ACTION_AUTO_ENTERED, "trade_id": trade_id}

    # Live + NOT live_real_enabled — staged-paper ramp: Telegram proposal, manual confirm.
    sent = await send_trade_proposal(
        alert_context, order_spec, trade_id,
        live_real_enabled=live_real_enabled,
        account_mode=account_mode,
    )
    if sent:
        logger.info(f"{strategy_label} trade proposal sent: {ticker} (id={trade_id})")
        return {"ticker": ticker, "action": ACTION_PROPOSED, "trade_id": trade_id}
    await send_telegram_message(md_to_html(          # #647: same `trade_id` class as above
        f"{mode_prefix(account_mode)}⚠️ *{ticker}* {strategy_label} proposal send failed — "
        f"check logs (trade_id={trade_id})"
    ), parse_mode="HTML")
    return {"ticker": ticker, "action": ACTION_PROPOSAL_SEND_FAILED}
