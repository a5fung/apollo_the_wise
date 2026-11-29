"""2026-09-03 — #482 LIVE-FILL COUNTERFACTUAL RECORDER.

WHY (operator, 2026-09-03): *"After every analysis you just give the opposite rec, I don't
trust any of this."* Four stop findings in three days each reversed the last, and each ran
on a different re-slice of history. This module ends the re-slicing: for EVERY MAGNA53 fill
in `mi_live_trades` it records, beside the real outcome and never replacing it, what each
counterfactual stop and harvest rule would have produced ON THE SAME RECORDED BARS, settled
through the SAME exit ladder the live tracker calls. The next stop conclusion comes from
accrual on the population we actually trade, forward, not from another re-slice.

THE ERA STAMP — the operator's design constraint, in his words: *"even if we stop looking
explicitly at entries with the counterfactual, there's still possibility that we'll be
updating our filters, etc. as we observe live EPs, i.e. if I see we miss one I'd suggest it
so we can update to catch it."* The admitted population WILL move under this recorder — that
is correct behaviour (P1: a real EP must never be missed). So every row carries which
admission regime and which exit rule-set produced the trade (`rule_eras.py` + the alert
row's own admission-time stamps), and a later reader SEGMENTS instead of pooling. The
failure this prevents is the exact one that produced the flip-flop: Phase 3's answer
differed from the 08-16 read because the populations differed and nothing said so.

THE ARMS (one row each, per fill — `ARMS` below):
  live_actual           what the real trade did (mi_live_trades.total_pnl / placed risk).
  live_replay           the LIVE rule (entry−2R stop, the CURRENT per-strategy partial +
                        breakeven levels, SMA trail) walked on the same bars — the
                        per-trade FIDELITY CHECK. A counterfactual number is quotable only
                        where live_replay agrees with live_actual (scripts/ep_replay.py
                        validate, made forward).
  stop_orb_low          the stop retired 2026-08-16 (ORB low), live ladder, target pinned.
  stop_adr_050          entry − 0.5 × ADR20$, live ladder, target pinned.
  stop_adr_075          entry − 0.75 × ADR20$, live ladder, target pinned.
  harvest_no_breakeven  live stop; 1/3 off at +2R; the stop does NOT move to entry after
                        the partial (the trail still applies). Tests the +0.33R "unit
                        effect": 26 of 54 partial-takers end at exactly +0.33R because the
                        breakeven stop turns the remaining 2/3 into a scratch.
  harvest_trail_only    live stop; NO partial ever; hard stop + SMA trail on the whole
                        position. Tests whether the partial itself caps the winners (0 of
                        26 closed live trades has ever reached 4R).
  harvest_t3            live stop; 1/3 off at +2R; the remaining 2/3 sold at the close of
                        the 3rd session after the partial (hard stop stays, no breakeven,
                        no trail post-partial — the #2 lineage's rule, mirrored exactly).
                        Phase 3's one direction-only runner (+16R on 55 takers, three
                        names carrying 80%) — the cheap forward test of that claim.
  harvest_legacy_2r     THE RETIRED RULE (2026-09-06, #545 flipped MAGNA53 live to +8R /
                        breakeven-at-+3R): live stop; 1/3 off at +2R; breakeven AT the
                        partial only (no price-armed breakeven); SMA trail — exactly what
                        live_replay itself walked before the flip. Operator: "do we track
                        the old strategy to constantly compare." Fixed forever at 2R/no
                        arm regardless of any future live change, so old-vs-new stays a
                        live comparison, not a one-time snapshot.
  stop_orb_3r           (#631) entry − 3 × (entry − ORB low), live ladder, target pinned.
                        The third rung of the exit-path stop ladder (ORB low = −1R ·
                        live = −2R · this = −3R): the 08-16 read's "−2R pays, −3R does
                        not" claim, checked forward instead of on 43 reconstructed trades.
  trail_pivot_swing     (#631, was mi_pivot_stop_shadow P1 / ADR 0031) live stop, live
                        ladder; the TRAIL is the ratcheting CONFIRMED swing low (fractal
                        k=2, confirmed two sessions later — pivot_analysis.
                        annotate_pivot_stops on the sessions since the fill) instead of
                        max(SMA10, SMA20). Exits on the ladder's close-below semantics.
  trail_character_ma    (#631, was mi_pivot_stop_shadow P2 / ADR 0031) live stop, live
                        ladder; the TRAIL is the stock's own respected MA × (1 − its
                        habitual undercut) from pivot_analysis.character_profile over the
                        260 sessions BEFORE the alert; the trail sees those closes from day
                        one (#548). No profile (short history, nothing respected) →
                        `unscoreable` with the reason named — the old shadow's first-class
                        abstain, kept as an outcome and COUNTED (an abstention rate is a
                        GO/NO-GO input by itself, ADR 0031 §5).
  NOT an arm — the +6%/60% peak-lock giveback (mi_giveback_shadow). Operator 2026-08-11,
  verbatim: "no, we let winners run" — "do not re-propose it" (exit_discipline.md, the
  2026-08-11 ruling). An arm here would put a ruled-out rule in front of him on every
  read. Adding one is HIS call; the recorder does not make it.

  Why these: stop arms vary ONE thing (where the stop sits) against the live ladder; harvest
  arms vary ONE thing each against the live stop. The +2R target is PINNED to the ORB R in
  every stop arm (entry + 2·(entry − orb_low)) because Phase 3 §6 showed the pin is what
  makes any stop tolerable; "own-unit" targets are a mechanism check, not a candidate.
  Each rule is one plain sentence (P15-A). R is reported in each arm's OWN units
  (pnl ÷ (entry − its stop)) so a wider stop is not flattered; realized_pct and pnl_adr
  are size-free.

  #631 (2026-09-09) — ONE RECORDER, ONE READ. Operator: "aren't we logging all entry and
  exit rules together and reviewing them together... stop one off, consolidate." Before
  this, FOUR tables recorded exit counterfactuals on the same live fills (this one,
  mi_pivot_stop_shadow, mi_giveback_shadow, mi_exit_path_shadow) and ~12 gated reviews
  read them one at a time — one question asked twelve times against four populations
  that cannot be compared. The pivot-stop arms now live HERE (recorded on the same fill,
  same bars, same ladder, same era stamp as every other arm); the pivot and giveback
  jobs are unregistered and their tables kept READ-ONLY (history preserved, never
  migrated: the pivot shadow walked the ladder's day-3/5 partial on daily bars with the
  row's share count; the giveback shadow synthesised l=c bars from running_closes —
  neither is this walk, so their rows cannot sit beside these). mi_exit_path_shadow
  KEEPS RUNNING: it records the PATH, not a rule (scored offline by
  scripts/stop_2r_counterfactual.py), and is not an arm table. The single read is
  `data_gated_reviews.yaml` → live_fill_counterfactuals_first_read_482, gated on fills
  under the CURRENT exit era (rule_eras), never a raw count.

  WHICH ARMS TRACK THE LIVE RULE, WHICH ARE FIXED (`ARMS[*].follows_live_rule`, #545,
  2026-09-06): live_actual / live_replay / the stop_* and trail_* arms track whatever
  `mi_strategies.profit_trigger_r` / `.breakeven_arm_r` currently say for the row's
  signal_type (resolve_target_r / resolve_breakeven_arm_r below) — they ARE "the live
  ladder", so when the operator moves it, they move with it (this is the fix: before
  2026-09-06 they were hardcoded to the pre-#545 +2R/no-arm rule and would have silently
  disagreed with live_actual on every fill from here on). harvest_no_breakeven /
  harvest_trail_only / harvest_t3 / harvest_legacy_2r are each a DECLARED, FIXED
  mechanism probe (their own one-sentence rule above never moves) — flexing them to
  "whatever's live" would silently change what their own docstring says they test.

WHAT IT MIRRORS. The walk (`walk_arm`) re-implements `scripts/ep_replay._walk_leg` — the
only mechanics validated per-trade against real fills (stop 44/44 · entered 33/33 ·
exit-class 29/30 · R within 0.25R on 25/30; current-era 4/4 within 0.16R) — because that
harness cannot be imported here (it imports broker/order_manager, and walks to a capture-
bound horizon). Parity is pinned by `tests/test_live_fill_counterfactuals.py` on identical
bars, the `exit_path_shadow._sma_trail` precedent. Day 0: stop-first within a minute bar;
stop AND target in one bar → abstain (order unknowable at 1-min grain); the fill bar
straddling the stop → abstain; a resting stop fills at the OPEN when the open gaps
through it. Sessions after day 0: the live ladder (`exit_logic.apply_daily_exit_step`)
with the broker's raise-only resting-stop overlay; the ladder's day-3/5 partial stood down
(era C); the trail sees the stock's own 40-calendar-day pre-entry closes (#548).
DELIBERATE DEVIATIONS from `_walk_leg`, each stated: (1) a HORIZON of 40 forward sessions
— an arm still open then is written `outcome='horizon'` with a MARK (`mark_r`), never a
return; (2) a missing session BLOCKS the walk (pending, retried nightly through the stored
row then the single-day fallback) instead of being leapt — the #616 lane's abstain rule;
after 5 further sessions with the gap still open the arm is written `abstain` with the gap
named; (3) walked arms use one fractional share (1/3 partials) rather than the row's
integer share count — R and pct are size-free by construction.

#687 (2026-10-11) — THE DEPTH EXIT, ROW-STAMPED (exit_discipline.md 2026-10-01 #687 B; live from
his toggle flip). A trade whose row carries `mi_live_trades.exit_rule = 'depth'` runs a different
exit for life: the resting stop sits one ADR20 under the 10/20-day line (`exit_logic.
depth_stop_price`, raise-only at the broker) and a TRUE close below the line sells at the NEXT
open (live: the opening auction; paper: a DAY market order at the open), the close test itself
unchanged. `walk_arm(depth_exit=True, depth_adr20_pct=…)` walks exactly that, calling the SAME
two pure functions the 16:45 job calls (`depth_stop_price`, `adr20_pct_from_bars` on the same
≤20 pre-entry sessions — live reads 40 calendar days of bars, this recorder 60, both take the
last 20), so a replay cannot diverge from live. Which arms: every follows-live arm on the live
SMA line (live_replay and the four stop_* arms — they ARE "the live ladder", and for a depth
row the live ladder is depth); the two trail_* arms keep resting ON their own line (the depth
rule is defined on the SMA line; one ADR under a swing low or a character MA is a hypothesis
nobody studied) and the four fixed harvest arms keep their declared rule. The era stamp comes
from THE ROW (`exit_era_label(alert_date, sig, row["exit_rule"])` → era_e), never from a date:
a trade entered the same morning before the flip, or one whose stamp failed closed, keeps era D.
DELIBERATE DEVIATION (4): the next-open sale fills at the DAILY bar's open, not live's official
open (live_replay mirrors the live book). A close-below decided on the last settled session is
`pending` until the next session's bar is stored (never settled at the close, never leapt).
DELIBERATE DEVIATION (5): the resting-stop ratchet raises on ANY higher stop; live moves the
broker's stop only on MORE than 1 cent (pre-existing on the non-depth path). Both deviations, with
the measured numbers and the follow-up: docs/setups/exit_discipline.md, 2026-10-11 #687 entry
("Deliberate deviation" / "Second stated deviation").

THE THREE LANES (gap_near_miss / sustain_reject / lowcap) hold no trade row: their era comes from
the `magna53_depth_exit` toggle row for the account mode of the strategy they price, read ONCE
per run (`load_lane_exit_rule`), 'depth' from the FIRST ACTING SESSION after the flip
(`rule_eras.first_acting_session_of` — a noon flip stamps nothing until the next ORB), else
era D exactly as before. No toggle row → era D, byte-identical to today.

THE LINE — read this before touching anything here. This module is a passive OBSERVER:
  - It has EXACTLY ONE write target: `mi_live_fill_counterfactuals` (plus `mi_audit_log`
    via the shared `log_audit_event` helper — never a trade-state table).
  - It NEVER writes to `mi_live_trades`, `mi_live_orders`, or any column any live decision
    reads. It never calls the Alpaca client, `order_manager`, or `live_tracker`; the only
    broker import is `exit_logic` — pure ladder math (the giveback / pivot-stop precedent).
  - It reads `mi_live_trades`, `mi_ep_alerts`, `mi_intraday_bars`, `mi_daily_closes` (+ the
    single-day Polygon daily fallback already used by exit_path_shadow) — all read-only.
    No new per-fill market-data fetch: day-0 minutes come from what the trade lifecycle
    already stored (stream write-through + the 16:22 ET back-fill); ADR from stored daily
    rows; if either is missing the arm records NULL and is COUNTED, never substituted.
  - It is read by NO grading / entry / sizing / ordering / safeguard path — comparison
    telemetry only. The recorder can be completely broken and the live trade is unaffected:
    every arm and every write is wrapped; a failure degrades to a counted error + an
    `mi_audit_log` row, `run_live_fill_counterfactuals` never raises.
  - SILENT. No Telegram, ever, while evidence accrues (operator ruling 2026-08-30 for the
    sibling lane: an unproven signal in his notifications becomes a de-facto trade signal).
  - Write-once: UNIQUE (trade_id, arm) + ON CONFLICT DO NOTHING. A settled arm is never
    rewritten; `SETTLE_VERSION` says which recorder wrote it.

SCOPE. `signal_type = 'magna53'` (the ORB-R target frame is MAGNA53's; 9m_day2 is retired
and must never be cited — operator 2026-08-29), `filled_at` on/after `BACKFILL_FROM` =
2026-08-16, the day the current entry−2R stop went live: era C is the current stop's OWN
population, and anything earlier is the re-slice this task exists to end. Both account
modes are recorded and stamped (`account_mode`); the gated review counts live only.

#545 (2026-09-06) — PER-STRATEGY EXIT LEVELS, RESOLVED ONCE PER RUN, NEVER RE-FRAMED. The
operator flipped MAGNA53's live rule via `mi_strategies.profit_trigger_r` (2.0 → 8.0) and
`.breakeven_arm_r` (NULL → 3.0, a NEW price-armed breakeven independent of the partial —
`order_manager.scan_breakeven_arms`). `TARGET_R` above is a MODULE CONSTANT, not "today's
rule" — before this fix every arm, including live_replay, walked it regardless, so from the
first fill settled after the flip live_replay would walk +2R while live_actual followed
+8R: the fidelity gate this module exists to police would fail on every new row. The fix:
`resolve_target_r` / `resolve_breakeven_arm_r` (below) read `db.get_strategy_exit_overrides`
ONCE per run and are used by every arm whose `follows_live_rule` is True. They are LOCAL and
deviate from THE LINE below on nothing — `order_manager.resolve_profit_trigger_r` /
`.resolve_breakeven_arm_r` compute the identical thing, but this module may import NOTHING
from that broker module (THE LINE), so the logic is duplicated here at ~5 lines each and
pinned byte-for-byte against the originals by `tests/test_live_fill_counterfactuals.py`
(a divergence fails loudly, never silently). A read failure fails TO TODAY ({} — every
resolver then returns the pre-#545 global/OFF values, the same fail-closed idiom
`order_manager._load_strategy_exit_overrides` uses on the live path) — a hiccup degrades
this recorder's OWN numbers for that run only; it never touches anything live. EVERY row,
walked or not, stores the target_r / breakeven_arm_r IT ACTUALLY USED (read once, at the
time THAT row was written, never re-framed on a later run) so old rows (walked under the
retired +2R/no-arm rule) and new rows (walked under whatever is live now) can never be
pooled blindly — the exact discipline the era stamp above already applies to dated rules,
extended to this OPERATOR-TOGGLED one. #631 adds the per-FILL half of that discipline: once a
fill has one follows-live row, every later follows-live arm on that fill (an arm added to
ARMS after the fill settled, or one still pending across a flip) walks the SAME levels that
row stored — never today's — so the pair inside one fill can never disagree on the rule.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any, Optional

from shared.dates import _ET

from agents.market_intelligence.broker.exit_logic import TRAIL_ARM_LIVE_FROM, adr20_pct_from_bars, apply_daily_exit_step, depth_stop_price, seed_exit_state  # exec-boundary-ok: exit_logic is PURE exit-ladder math (no Alpaca client, no trade-state I/O) — the #482 recorder settles every counterfactual through the SAME ladder the live tracker calls instead of re-implementing it (the giveback / pivot-stop shadow precedent); #687: the depth rule's resting stop + ADR20 are the live 16:45 job's own pure functions, so the replay cannot diverge from live; pure compute, no live execution
from agents.market_intelligence.constants import resolve_account_mode_for_strategy
from agents.market_intelligence.ep_rubric import scale_tag_of_copy
from agents.market_intelligence.db import (
    _f,
    get_all_safeguard_states,
    get_all_strategy_summaries,
    get_counterfactual_arms_written,
    get_counterfactual_fills,
    get_daily_bar_with_fallback,
    get_daily_ohlc_range,
    get_ep_alert_admission_stamp,
    get_intraday_bars_window,
    get_pool,
    get_strategy_exit_overrides,
    insert_live_fill_counterfactual,
    log_audit_event,
)
from agents.market_intelligence.pivot_analysis import (  # pure: statistics + exit_logic.ema, no I/O
    annotate_pivot_stops,
    character_profile,
)
from agents.market_intelligence.rule_eras import (
    DEPTH_EXIT_RULE,
    DEPTH_EXIT_SIGNAL_TYPES,
    admission_era_as_of,
    exit_era_label,
    exit_rules_as_of,
    first_acting_session_of,
)
from agents.market_intelligence.trading_calendar import get_market_status

logger = logging.getLogger(__name__)

SETTLE_VERSION = "cf_v2"        # cf_v2 (#631): + trail_rule column, stop_orb_3r / trail_* arms
HORIZON_SESSIONS = 40          # forward sessions after the fill day; open beyond → 'horizon' + mark
GAP_RETRY_SESSIONS = 5         # a data gap older than this many sessions is written 'abstain'
BACKFILL_FROM = date(2026, 8, 16)   # era C: the day the live entry−2R stop went live
TARGET_R = 2.0                 # the +2R partial level, fixed (exit_path_shadow's convention:
                               # this records the rule as SIGNED, not whatever the constant is today)
ADR_WINDOW = 20                # sessions in the ADR mean
ADR_MIN_SESSIONS = 10          # below this ADR is NULL (ep_replay.adr20_pct's floor)
ADR_LOOKBACK_CAL_DAYS = 60     # calendar days read to cover the ADR window
PRIOR_CLOSES_CAL_DAYS = 40     # live_tracker._load_exit_state's trail window (#548)
CHARACTER_HISTORY_BARS = 260   # sessions the character profile reads (pivot_stop_shadow's LIMIT 260)
CHARACTER_LOOKBACK_CAL_DAYS = 400  # calendar days read to cover those 260 sessions
SETTLED_AFTER_ET = time(16, 30)  # today's daily bar is settled only after the close

# (arm, kind, stop_rule, harvest_rule, trail_rule, follows_live_rule) — follows_live_rule=True
# means this arm walks resolve_target_r/resolve_breakeven_arm_r's CURRENT-strategy levels
# (#545); False means it walks the fixed +2R/no-arm premise its own docstring sentence
# declares. trail_rule (#631): 'sma' is the live max(SMA10, SMA20); the two trail_* arms
# vary ONLY that against the live stop + live ladder.
ARMS: tuple[tuple[str, str, str, str, str, bool], ...] = (
    ("live_actual", "control", "live", "live_ladder", "sma", True),
    ("live_replay", "control", "live", "live_ladder", "sma", True),
    ("stop_orb_low", "stop", "orb_low", "live_ladder", "sma", True),
    ("stop_adr_050", "stop", "adr_050", "live_ladder", "sma", True),
    ("stop_adr_075", "stop", "adr_075", "live_ladder", "sma", True),
    ("harvest_no_breakeven", "harvest", "live", "no_breakeven", "sma", False),
    ("harvest_trail_only", "harvest", "live", "trail_only", "sma", False),
    ("harvest_t3", "harvest", "live", "t3", "sma", False),
    ("harvest_legacy_2r", "harvest", "live", "live_ladder", "sma", False),
    # #631 — appended so the first nine keep their order; write-once means an already
    # recorded fill simply gains these three on its next nightly pass.
    ("stop_orb_3r", "stop", "orb_3r", "live_ladder", "sma", True),
    ("trail_pivot_swing", "trail", "live", "live_ladder", "pivot_swing", True),
    ("trail_character_ma", "trail", "live", "live_ladder", "character_ma", True),
)
ARM_NAMES: tuple[str, ...] = tuple(a[0] for a in ARMS)
HARVEST_RULES = ("live_ladder", "no_breakeven", "trail_only", "t3")
STOP_RULES = ("live", "orb_low", "adr_050", "adr_075", "orb_3r")
TRAIL_RULES = ("sma", "pivot_swing", "character_ma")
# The one rule this recorder deliberately does NOT record — see the module docstring.
RULED_OUT_ARMS: dict[str, str] = {
    "giveback_peak_lock": "operator 2026-08-11: 'no, we let winners run' (exit_discipline.md)",
}


# ── #545 (2026-09-06) exit-level resolvers — LOCAL, pinned byte-for-byte against
# broker.order_manager.resolve_profit_trigger_r / .resolve_breakeven_arm_r by
# tests/test_live_fill_counterfactuals.py. Duplicated rather than imported: THE LINE above
# bans importing order_manager into this recorder (it pulls the Alpaca client at import
# time); the parity test is how "reuse, don't re-derive" is honoured without that import.


def resolve_target_r(signal_type: Optional[str], overrides: dict, global_r: float) -> float:
    """The +N×R partial multiple for `signal_type`: its own `profit_trigger_r` override
    when positive, else `global_r` (this module's TARGET_R). No override anywhere →
    `global_r` exactly, byte-identical to before #545."""
    row = (overrides or {}).get(signal_type or "") or {}
    v = row.get("profit_trigger_r")
    if v is not None:
        try:
            if float(v) > 0:
                return float(v)
        except (TypeError, ValueError):
            pass
    return global_r


def resolve_breakeven_arm_r(signal_type: Optional[str], overrides: dict) -> Optional[float]:
    """The price-armed breakeven level for `signal_type`, or None = OFF (no override
    anywhere → None for every strategy, today's pre-#545 behaviour)."""
    row = (overrides or {}).get(signal_type or "") or {}
    v = row.get("breakeven_arm_r")
    if v is not None:
        try:
            if float(v) > 0:
                return float(v)
        except (TypeError, ValueError):
            pass
    return None


async def load_exit_overrides(conn) -> dict[str, dict]:
    """Fresh read of the per-strategy exit-level overrides, ONCE per run (not per fill —
    every fill this run shares the same live rule). FAILS TO TODAY: any read error → {},
    which both resolvers above map to the pre-#545 global/OFF values — a hiccup must
    degrade this recorder's own numbers for the run, never block it, never touch anything
    live (mirrors order_manager._load_strategy_exit_overrides' fail-closed idiom)."""
    try:
        return await get_strategy_exit_overrides(conn=conn)
    except Exception as e:  # loud-ok: logged; every resolver falls back to the globals
        logger.warning(f"live-fill counterfactual: exit overrides unreadable, using globals: {e}")
        return {}


# ── Pure compute (fixture-testable, no IO) ─────────────────────────────────────────────


def compute_adr20_pct(pre_bars: list[dict]) -> tuple[Optional[float], int]:
    """(mean (high−low)/close × 100 over the last ≤ADR_WINDOW bars, n used). Bars ascending
    with high_price/low_price/close; incomplete bars skipped. Below ADR_MIN_SESSIONS →
    (None, n): NULL and counted, never a substitute (ep_replay.adr20_pct's rule)."""
    vals = []
    for b in pre_bars[-ADR_WINDOW:]:
        h, l, c = _f(b.get("high_price")), _f(b.get("low_price")), _f(b.get("close"))
        if h is None or l is None or not c:
            continue
        vals.append((h - l) / c * 100.0)
    if len(vals) < ADR_MIN_SESSIONS:
        return None, len(vals)
    return sum(vals) / len(vals), len(vals)


def orb_r_frame(entry: Optional[float], orb_low: Optional[float]) -> Optional[float]:
    """entry − orb_low: MAGNA53's ORB-R frame (R per share, NOT the placed stop). None when no
    valid frame exists — the ADR 0014 rule: skip, never fabricate."""
    if entry is None or entry <= 0 or orb_low is None or orb_low >= entry:
        return None
    return entry - orb_low


def pinned_target(entry: Optional[float], orb_low: Optional[float],
                  target_r: float = TARGET_R) -> Optional[float]:
    """entry + target_r × (entry − orb_low): the ORB-R frame `order_manager.
    profit_target_r_per_share` pins for MAGNA53. None when no valid frame exists."""
    r = orb_r_frame(entry, orb_low)
    return None if r is None else entry + target_r * r


def stack_walk_inputs(rules: dict, entry: float, orb_low: Optional[float],
                      pre_rows: Optional[list[dict]] = None) -> tuple[Optional[float], dict[str, Any]]:
    """(target, walk_arm kwargs) for walking ONE `rule_eras.exit_rules_as_of` stack on the live
    ladder. A caller that stamps its row with `rules` and walks with these cannot stamp one stack
    and walk another — the 2026-09-22 defect: three replay lanes pinned a +2R partial and never
    passed the breakeven arm, so an era D stamp would have sat on an era C walk.

    `pre_rows` (#687): the pre-entry daily rows the caller already holds for its ATR / prior
    closes. A DEPTH stack takes its ADR20 from them HERE, beside the flag that needs it (a lane
    that set `depth_exit` and forgot the ADR would walk the stop at the hard/breakeven floor and
    still stamp era E); without them that stack walks with no ADR20. Ignored on every other stack."""
    partial_r = rules["intraday_partial_r"]
    target = pinned_target(entry, orb_low, partial_r) if partial_r else None
    kw: dict[str, Any] = {
        "breakeven_at_partial": bool(rules["breakeven_at_partial"]),
        "trail_prior_closes": bool(rules["trail_prior_closes"]),
        "ladder_partial": bool(rules["ladder_partial"]),
        "breakeven_at_r": rules["breakeven_at_r"],
        # None -> walk_arm falls back to entry − stop for the breakeven arm's R
        "r_frame_ps": orb_r_frame(entry, orb_low),
    }
    if rules.get("exit_rule") == DEPTH_EXIT_RULE:
        # #687: a depth stack walks the depth exit — set ONLY on a depth stack so a stamped
        # era D stack produces kwargs byte-identical to before.
        kw["depth_exit"] = True
        if pre_rows is not None:
            kw["depth_adr20_pct"] = depth_adr20_from_rows(pre_rows)
    return target, kw


def depth_adr20_from_rows(pre_rows: list[dict]) -> Optional[float]:
    """The depth rule's ADR20 as a FRACTION, from stored daily rows (high_price/low_price/close,
    oldest first, ending the day before the alert) — through the live 16:45 job's OWN function
    (`exit_logic.adr20_pct_from_bars`), never this module's percent-valued `compute_adr20_pct`:
    `depth_stop_price` multiplies by the fraction, and a ×100 slip would rest the stop at zero."""
    return adr20_pct_from_bars([{"h": _f(r.get("high_price")), "l": _f(r.get("low_price")),
                                 "c": _f(r.get("close"))} for r in pre_rows])


def split_entry_day(rows: list[dict], alert_date: date) -> tuple[list[dict], Optional[float]]:
    """(the rows BEFORE `alert_date`, the alert day's close or None) from one stored-daily read that
    reaches the alert day — the live tracker's own split (`live_tracker._load_exit_state`: the line
    and ADR20 read only the closes before entry; the entry day's close is the trail ARMING's input
    alone, 2026-10-28). Pure; shared by the recorder and `book_geometry_arms`."""
    pre = [r for r in rows if r["trade_date"] < alert_date]
    close = next((r.get("close") for r in rows if r["trade_date"] == alert_date), None)
    return pre, (_f(close) if close is not None else None)


def depth_first_acting_session(last_transition_at: Any) -> Optional[date]:
    """The first session a `magna53_depth_exit` toggle flipped at `last_transition_at` (a
    datetime or an ISO string, as the row stores it) could stamp — the lanes' era boundary.
    None when the timestamp is missing/unparseable (the caller treats that as 'not live')."""
    return first_acting_session_of(last_transition_at,
                                   is_trading_day=lambda d: get_market_status(d).is_trading_day)


def lane_exit_rule(strategy_rows: list, toggle_rows: list, strategy_id: str,
                   run_date: date) -> tuple[Optional[str], str]:
    """PURE: (the exit rule a counterfactual lane walks this run, plain-words evidence) from the
    mi_strategies summaries and the mi_safeguard_state rows. 'depth' iff the `magna53_depth_exit`
    row for the ACCOUNT MODE `strategy_id` trades in (its phase → `resolve_account_mode_for_
    strategy`, never a typed 'live') is 'on' AND `run_date` is on/after the flip's first acting
    session (`depth_first_acting_session`); else None = today's rule, era D. No strategy row, no
    toggle row, an unparseable timestamp → None with the reason — fail TO TODAY."""
    if strategy_id not in DEPTH_EXIT_SIGNAL_TYPES:
        return None, f"{strategy_id}: not a depth-stamped strategy — era D"
    strat = next((r for r in strategy_rows if r["strategy_id"] == strategy_id), None)
    if strat is None:
        return None, f"{strategy_id}: no mi_strategies row — era D"
    try:
        mode = resolve_account_mode_for_strategy(dict(strat))
    except ValueError as e:
        return None, f"{strategy_id}: {e} — era D"
    row = next((r for r in toggle_rows
                if r["safeguard"] == "magna53_depth_exit" and r["account_mode"] == mode), None)
    if row is None or str(row["state"] or "").lower() != "on":
        return None, f"magna53_depth_exit[{mode}] {'absent' if row is None else row['state']} — era D"
    first = depth_first_acting_session(row["last_transition_at"])
    if first is None:
        return None, f"magna53_depth_exit[{mode}] on, last_transition_at unreadable — era D"
    if run_date < first:
        return None, f"magna53_depth_exit[{mode}] on, first acting session {first} is after {run_date} — era D"
    return DEPTH_EXIT_RULE, f"magna53_depth_exit[{mode}] on since {first} — depth"


# A lane's summary clause on a night with nothing to walk: the toggle is read only when there is a
# candidate (inside the lane's `if todo:`), so "not read" is NOT a failure and says nothing about the rule.
LANE_RULE_UNREAD = "exit rule not read (no candidates)"


async def load_lane_exit_rule(conn, strategy_id: str, run_date: date) -> tuple[Optional[str], str]:
    """The DB half of `lane_exit_rule`, read ONCE per run on the lane's own connection (like
    `load_exit_overrides`; the two bulk readers the nightly drift check already uses). FAILS TO
    TODAY: any read error OR a row of an unexpected shape (the pure step is inside the same try —
    review fix 2026-10-11: outside it, a malformed row raised into the runner's outer handler and
    skipped every candidate that night) → (None, why) — the lane stamps era D for this run and its
    recorded summary says so; nothing live is touched."""
    try:
        strategy_rows = await get_all_strategy_summaries(conn)
        toggle_rows = await get_all_safeguard_states(conn)
        return lane_exit_rule(strategy_rows, toggle_rows, strategy_id, run_date)
    except Exception as e:  # loud-ok: the lane walks today's rule for this run and says why
        logger.warning(f"lane exit rule: toggle unreadable for {strategy_id}, era D this run: {e}")
        return None, f"{strategy_id}: toggle unreadable ({type(e).__name__}) — era D"


def arm_stop_price(stop_rule: str, *, entry: Optional[float], orb_low: Optional[float],
                   live_stop: Optional[float], adr_dollar: Optional[float]) -> Optional[float]:
    """This arm's initial protective stop. None = unscoreable (missing input), never a guess."""
    if stop_rule == "live":
        return live_stop
    if stop_rule == "orb_low":
        return orb_low
    if stop_rule in ("adr_050", "adr_075"):
        if not entry or entry <= 0 or adr_dollar is None or adr_dollar <= 0:
            return None
        return entry - (0.5 if stop_rule == "adr_050" else 0.75) * adr_dollar
    if stop_rule == "orb_3r":
        # #631: entry − 3R in the ORB frame (R = entry − orb_low), the rung below the live
        # entry − 2R. Same validity rule as pinned_target: no frame → None, never a guess.
        r = orb_r_frame(entry, orb_low)
        return None if r is None else entry - 3.0 * r
    raise ValueError(f"unknown stop_rule {stop_rule!r}")


def pivot_stops_for_sessions(sessions: list[tuple[date, Optional[dict]]]) -> list[Optional[float]]:
    """(#631, was pivot_stop_shadow's `annotate_pivot_stops(fwd)`) The per-session ratcheting
    confirmed-swing-low stop over the sessions AFTER the fill, aligned to `sessions`. Only
    the contiguous prefix before the first missing bar is annotated — the walk blocks at
    that gap anyway (pending), and a pivot confirmed across a hole would be a fabrication."""
    fwd = []
    for _d, b in sessions:
        if b is None or b.get("l") is None:
            break
        fwd.append({"low_price": b["l"]})
    stops = annotate_pivot_stops(fwd) if fwd else []
    return list(stops) + [None] * (len(sessions) - len(stops))


def character_profile_for(hist_rows: list[dict]) -> Optional[dict]:
    """(#631, was pivot_stop_shadow's `character_profile(hist)`) The per-ticker character
    profile from the last CHARACTER_HISTORY_BARS stored sessions strictly BEFORE the alert
    (the old shadow read through the alert day; the alert day is the gap bar itself and
    must not shape the profile, and a pre-alert window is fixed forever — write-once needs
    a deterministic input). None = ABSTAIN, a first-class outcome the caller records."""
    rows = [r for r in hist_rows
            if r.get("close") is not None and r.get("low_price") is not None
            and r.get("high_price") is not None]
    return character_profile(rows[-CHARACTER_HISTORY_BARS:])


def _fresh_walk() -> dict[str, Any]:
    return {"status": None, "reason": None, "exits": [], "final_reason": None,
            "partial_fired": False, "gap_through": False, "exit_session": None,
            "sessions_walked": 0, "pnl_per_share": None, "mark_pnl_per_share": None,
            "pending_at": None, "remaining": 1.0}


def walk_arm(*, entry: float, stop: float, target: Optional[float],
             day0_bars: Optional[list[dict]], fill_idx: int,
             sessions: list[tuple[date, Optional[dict]]], prior_closes: list[float],
             harvest: str, fill_day: date,
             breakeven_at_partial: bool = True, trail_prior_closes: bool = True,
             ladder_partial: bool = False, horizon: int = HORIZON_SESSIONS,
             breakeven_at_r: Optional[float] = None,
             r_frame_ps: Optional[float] = None,
             trail_mode: str = "sma",
             pivot_stops: Optional[list] = None,
             character: Optional[dict] = None,
             depth_exit: bool = False,
             depth_adr20_pct: Optional[float] = None,
             trail_arm_from: Optional[date] = None,
             entry_day_close: Optional[float] = None) -> dict:
    """Walk ONE arm from the fill bar to settlement, on one fractional share.

    `trail_arm_from` / `entry_day_close` (2026-11-01, the #482 follow-up to the 2026-10-28 CLS
    fix — exit_discipline.md): on every session ON/AFTER `trail_arm_from` the ladder is called
    with `trail_arm_on_close_above=True, entry_day_close=…` — the line governs only once the
    trade was bought at or above it, or a held day (the entry day included) closed at or above
    it — exactly the three calls the live tracker makes since the 2026-10-29 deploy
    (`exit_logic.TRAIL_ARM_LIVE_FROM`). Before that date, and whenever `trail_arm_from` is None
    (the DEFAULT), the ladder call is BYTE-IDENTICAL to before: no kwarg is added, so a walk whose
    sessions all precede the switch (every #705 frozen read: 2016-2022) cannot change. A
    per-SESSION boundary, not a per-fill one, because live applied the fix to every open trade
    from the pass it shipped in (CLS, bought 10-27, got it on 10-29). "sma" line only — the two
    trail_* lines never had the rule (the ladder refuses the flag on them), so on those arms the
    kwargs are never added. `entry_day_close` is the ENTRY day's daily close (live splits it off
    the same history window the line reads); None skips that one arming path, as live does when
    the bar is missing.

    `depth_exit` (#687, 2026-10-11): walk the DEPTH exit a row stamped `exit_rule='depth'` runs
    (module docstring, "#687"). Day 0 is unchanged (the 16:45 job skips the alert day). From
    session 1: the resting stop becomes `exit_logic.depth_stop_price(line=today's effective
    stop, hard_stop=this arm's stop, entry, breakeven_active, depth_adr20_pct)` under the same
    raise-only ratchet (the broker's `update_stop`), so it sits one ADR20 under the line instead
    of on it; a close below the line (the ladder's `sma_trail_stop`, unchanged) books the sale at
    the NEXT session's OPEN — `pending` until that bar is stored. `depth_adr20_pct` is the
    FRACTION from `adr20_pct_from_bars` (None = no ADR20 → the stop rests at the hard/breakeven
    floor, as live does). Only the live ladder on the SMA line hosts it (ValueError otherwise —
    a silent fall-back would record today's exit under a depth stamp). DEFAULT False =
    byte-identical to before.

    `trail_mode` (#631): 'sma' (DEFAULT, byte-identical to before #631 — the live
    max(SMA10, SMA20)); 'pivot_swing' reads `pivot_stops[i]` for session i (from
    pivot_stops_for_sessions) as the trail line; 'character_ma' trails the profile's home
    MA × (1 − undercut_p80) — `character` is REQUIRED for it (ValueError otherwise: a
    silent fall-back to the SMA trail would record the wrong arm under the right name).
    The trail only ever enters the ladder's max() — day 0 (minute walk) is unchanged.

    `day0_bars`: the fill day's 1-min bars {m,o,h,l,c}, `fill_idx` = the fill minute's
    index (None = minutes unavailable → pending). `sessions`: [(date, bar|None)] for the
    trading sessions AFTER the fill day, oldest first, already capped at `horizon`; a None
    bar is a gap and BLOCKS the walk (pending at that date). Mirrors
    scripts/ep_replay._walk_leg for the live rule and the #2 lineage's t3 (module docstring
    lists the three deliberate deviations).

    `breakeven_at_r` (#545, 2026-09-06): the PRICE-ARMED breakeven, independent of the
    partial — the stop raises to entry the first time price trades at
    entry + breakeven_at_r × r_frame_ps, whether or not a partial has fired. Only
    meaningful on harvest="live_ladder" (raises ValueError otherwise — a silent no-op on
    a harvest with no breakeven floor is worse than a loud reject). `r_frame_ps` is the
    SAME R frame the target uses (entry − orb_low for MAGNA53's ORB frame); defaults to
    entry − stop when not given, mirroring ep_replay._walk_leg's `r_frame_ps` exactly.
    AMBIGUITY: a bar that reaches the trigger AND also trades at/below entry while not yet
    armed has two unorderable paths at this grain (armed-then-stopped vs survived-then-
    armed) → abstain, never guessed — the same discipline ep_replay's `be_ambiguous` uses,
    reproduced verbatim here (not imported: ep_replay cannot be imported into the market
    agent, module docstring's WHAT IT MIRRORS).

    status: settled | abstain | horizon | pending. R is left to the caller (pnl_per_share /
    (entry − stop)); `mark_pnl_per_share` is set only at the horizon."""
    if harvest not in HARVEST_RULES:
        raise ValueError(f"unknown harvest rule {harvest!r}")
    if trail_mode not in TRAIL_RULES:
        raise ValueError(f"unknown trail rule {trail_mode!r}")
    if trail_mode == "character_ma" and not character:
        raise ValueError("trail_mode 'character_ma' needs a character profile; "
                         "record the arm unscoreable instead of walking it")
    if trail_mode == "pivot_swing" and pivot_stops is None:
        raise ValueError("trail_mode 'pivot_swing' needs pivot_stops (pivot_stops_for_sessions)")
    if depth_exit and (harvest != "live_ladder" or trail_mode != "sma"):
        raise ValueError(f"depth_exit needs the live ladder on the SMA line, got harvest "
                         f"{harvest!r} / trail_mode {trail_mode!r}")
    out = _fresh_walk()
    if stop is None or entry is None or entry - stop <= 0:
        out.update(status="abstain", reason="nonpositive_risk_per_share")
        return out
    if day0_bars is None or fill_idx is None or fill_idx < 0 or fill_idx >= len(day0_bars):
        out.update(status="pending", reason="no_day0_minute_bars", pending_at=fill_day)
        return out

    remaining = 1.0
    partial_taken = False
    exits: list[dict] = []
    # The live ladder is the only harvest that raises the resting stop to entry after the
    # partial (breakeven). no_breakeven / t3 keep the hard stop; trail_only never partials.
    be_floor = harvest == "live_ladder" and breakeven_at_partial
    if breakeven_at_r is not None and harvest != "live_ladder":
        raise ValueError(f"breakeven_at_r set on harvest {harvest!r}, which has no "
                         "breakeven floor; the arm would silently do nothing")
    be_trigger = None
    if breakeven_at_r is not None:
        r_ps = r_frame_ps if r_frame_ps is not None else (entry - stop)
        be_trigger = entry + breakeven_at_r * r_ps

    def be_ambiguous(bar_low: float, bar_high: float, resting_level: float) -> bool:
        """Verbatim ep_replay._walk_leg.be_ambiguous: a bar reaching the trigger AND
        trading at/below entry, while not yet armed, cannot be ordered at this grain."""
        return (be_trigger is not None and resting_level < entry
                and bar_high >= be_trigger and bar_low <= entry)

    use_target = target is not None and harvest != "trail_only"

    def book(px: float, qty: float, reason: str, when: Any) -> None:
        exits.append({"time": str(when), "price": px, "reason": reason, "shares": qty,
                      "pnl": (px - entry) * qty})

    def pend(reason: str, at: date, left: float) -> dict:
        """The walk is blocked at `at` (a missing session, or a depth sale whose next open is not
        stored yet): pending, with the legs booked so far and `left` still open."""
        out.update(status="pending", reason=reason, pending_at=at)
        out["exits"] = exits
        out["remaining"] = left
        return out

    def take_partial(px: float, when: Any) -> float:
        nonlocal remaining, partial_taken
        qty = remaining / 3
        if qty <= 0:
            return 0.0
        book(px, qty, "partial_profit", when)
        remaining -= qty
        partial_taken = True
        out["partial_fired"] = True
        return qty

    def stopped(px: float, when: Any) -> None:
        nonlocal remaining
        book(px, remaining, "stop_hit", when)
        remaining = 0.0
        out["final_reason"] = "stop_hit"

    # ── Day 0: the minute walk from the fill bar (stop-first; same-bar → abstain) ──
    cur_stop = float(stop)
    closed = False
    fb = day0_bars[fill_idx]
    if fb["l"] <= stop:
        if use_target and fb["h"] >= target:
            out.update(status="abstain", reason="day0_fill_bar_stop_and_target")
            return out
        # The fill is the first touch of the trigger; a close BELOW the stop proves the path
        # descended through it after that touch. A close at/above the stop leaves the order
        # unknowable at 1-min grain → abstain (never guess).
        if fb["c"] < stop:
            stopped(stop, fb["m"])
            closed = True
        else:
            out.update(status="abstain", reason="day0_fill_bar_straddles_stop")
            return out
    if not closed and use_target and fb["h"] >= target and fb["c"] >= stop:
        # target > entry ≥ the trigger, so a target touch inside the fill bar post-dates the
        # fill — orderable (the _walk_leg argument).
        if take_partial(target, fb["m"]) and be_floor:
            cur_stop = max(cur_stop, entry)
    if not closed and be_trigger is not None and fb["h"] >= be_trigger:
        # Same provable ordering the partial uses: the trigger is above entry, so a touch
        # >= trigger necessarily post-dates the fill; the fill bar's low is pre-fill and
        # cannot stop the newly-armed leg (its stop case already returned above).
        cur_stop = max(cur_stop, entry)
    for b in day0_bars[fill_idx + 1:]:
        if closed:
            break
        hit_stop = b["l"] <= cur_stop
        hit_tgt = use_target and not partial_taken and b["h"] >= target
        if hit_stop and hit_tgt:
            out.update(status="abstain", reason="day0_stop_and_target_same_bar")
            return out
        if be_ambiguous(b["l"], b["h"], cur_stop):
            out.update(status="abstain", reason="day0_stop_and_breakeven_same_bar")
            return out
        if be_trigger is not None and b["h"] >= be_trigger:
            # past the ambiguity abstain above, this bar's low is > entry, so the raise
            # cannot stop the leg on this same bar.
            cur_stop = max(cur_stop, entry)
        if hit_stop:
            px = b["o"] if (b["o"] is not None and b["o"] < cur_stop) else cur_stop
            if px != cur_stop:
                out["gap_through"] = True
            stopped(px, b["m"])
            closed = True
        elif hit_tgt:
            if take_partial(target, b["m"]) and be_floor:
                cur_stop = max(cur_stop, entry)
    if closed:
        out["exit_session"] = 0

    # ── Sessions after day 0: the live ladder + the broker's raise-only resting stop ──
    last_close = day0_bars[-1]["c"] if day0_bars else entry
    horizon_reason = "open_at_horizon"
    if not closed:
        state = seed_exit_state(
            alert_date=fill_day, entry_price=entry, hard_stop=stop,
            remaining_shares=remaining, partial_taken=partial_taken,
            breakeven_active=partial_taken and be_floor, exits=list(exits))
        resting = cur_stop
        post_sessions = 0
        for idx, (d, b) in enumerate(sessions, start=1):
            if closed:
                break
            if b is None or b.get("c") is None or b.get("l") is None or b.get("h") is None:
                return pend(f"missing_session:{d.isoformat()}", d, state["remaining_shares"])
            out["sessions_walked"] = idx
            last_close = b["c"]
            if be_ambiguous(b["l"], b["h"], resting):
                out.update(status="abstain", reason=f"fwd_stop_and_breakeven_same_day:{d.isoformat()}")
                return out
            if be_trigger is not None and b["h"] >= be_trigger:
                resting = max(resting, entry)
            hit_tgt = (use_target and not state["partial_taken"] and b["h"] >= target)
            if hit_tgt and b["l"] <= resting:
                out.update(status="abstain", reason=f"fwd_stop_and_target_same_day:{d.isoformat()}")
                return out
            if hit_tgt:
                remaining = state["remaining_shares"]
                partial_taken = state["partial_taken"]
                if take_partial(target, d) and be_floor:
                    resting = max(resting, entry)
                state["remaining_shares"] = remaining
                state["partial_taken"] = True
                state["breakeven_active"] = be_floor
                state["exits"] = list(exits)
                post_sessions = 0
            if harvest == "t3" and state["partial_taken"]:
                # ── the #2 lineage's post-partial walk (_walk_leg runner branch, mirrored):
                # hard stop stays, no breakeven, no trail; sell the runner at the 3rd close
                # after the partial session (the partial session itself is session 0).
                if hit_tgt:
                    continue
                post_sessions += 1
                remaining = state["remaining_shares"]
                if b["l"] <= stop:
                    px = b["o"] if (b["o"] is not None and b["o"] < stop) else stop
                    if px != stop:
                        out["gap_through"] = True
                    stopped(px, d)
                    closed = True
                    out["exit_session"] = idx
                    break
                if post_sessions >= 3:
                    book(b["c"], remaining, "time_close", d)
                    remaining = 0.0
                    out["final_reason"] = "time_close"
                    closed = True
                    out["exit_session"] = idx
                    break
                continue
            state["hard_stop"] = resting
            bar = {"l": b["l"], "c": b["c"]}
            ladder_kw: dict[str, Any] = {}
            if trail_mode == "pivot_swing":
                # the annotated stop for THIS session (idx is 1-based over `sessions`)
                bar["pivot_stop"] = pivot_stops[idx - 1] if idx - 1 < len(pivot_stops) else None
                ladder_kw["trail_mode"] = "pivot_swing"
            elif trail_mode == "character_ma":
                ladder_kw.update(trail_mode="character_ma",
                                 character_ma_window=int(character["home_window"]),
                                 character_ma_kind=str(character["home_kind"]),
                                 character_undercut=float(character["undercut_p80"]))
            elif trail_arm_from is not None and d >= trail_arm_from:
                # the live tracker's call since 2026-10-29 (docstring, `trail_arm_from`); a
                # session before the switch adds NOTHING, so the call stays byte-identical
                ladder_kw.update(trail_arm_on_close_above=True, entry_day_close=entry_day_close)
            step = apply_daily_exit_step(
                state, bar, d,
                integer_partial_shares=False,
                skip_partial_decision=not ladder_partial,
                prior_closes=(list(prior_closes) if trail_prior_closes else None),
                **ladder_kw)
            state.update(remaining_shares=step.new_remaining,
                         partial_taken=step.new_partial_taken,
                         breakeven_active=step.new_breakeven_active,
                         exits=step.new_exits,
                         running_closes=step.new_running_closes)
            if step.closed:
                px, reason, sale_session, sale_leg = step.close_price, step.close_reason, idx, {}
                if depth_exit and reason == "sma_trail_stop":
                    # #687: the depth rule decides on this TRUE close exactly as the ladder did, but
                    # the SALE is the next session's open (live: the 19:01 opening-auction order;
                    # paper: a DAY market order at the open) — `scripts/probes/_687/mechanics.py`
                    # `next_open`. Pending paths below book the legs and size BEFORE the close leg.
                    nxt = sessions[idx] if idx < len(sessions) else None
                    if nxt is None and idx >= horizon:
                        # decided on the last horizon session: the fill lies beyond the walk —
                        # written `horizon` with the mark, like any arm still open there, and
                        # the reason says the sale was decided (never settled at the close).
                        horizon_reason = f"depth_sale_decided_at_horizon:{d.isoformat()}"
                        break
                    if nxt is None:
                        # the next session is not settled yet: retried nightly, never leapt.
                        return pend("depth_next_open_not_yet_settled", d, remaining)
                    nd, nb = nxt
                    if nb is None or nb.get("o") is None:
                        return pend(f"missing_session:{nd.isoformat()}", nd, remaining)
                    px, sale_session, sale_leg = nb["o"], idx + 1, {"time": str(nd), "fill": "next_open"}
                    out["sessions_walked"] = idx + 1
                elif reason == "stop_hit" and b["o"] is not None and b["o"] < px:
                    px = b["o"]           # gap-through honesty: the resting stop fills at the open
                    out["gap_through"] = True
                exits = [dict(e) for e in step.new_exits]
                exits[-1] = {**exits[-1], "price": px,
                             "pnl": (px - entry) * exits[-1]["shares"], **sale_leg}
                out["final_reason"] = reason
                out["exit_session"] = sale_session
                remaining = 0.0
                closed = True
            else:
                exits = [dict(e) for e in step.new_exits]
                remaining = step.new_remaining
                if depth_exit:
                    # #687: the resting stop is the live 16:45 job's own `depth_stop_price` on the
                    # same inputs it passes (today's effective stop = the line; this arm's hard
                    # stop; the row's breakeven flag; ADR20), ratcheted like the broker's
                    # raise-only `update_stop`. No ADR20 → the hard/breakeven floor, as live.
                    resting = max(resting, depth_stop_price(
                        line=step.effective_stop, hard_stop=stop, entry_price=entry,
                        breakeven_active=bool(state["breakeven_active"]),
                        adr20_pct=depth_adr20_pct))
                else:
                    resting = max(resting, step.effective_stop)
        out["partial_fired"] = any(e["reason"] == "partial_profit" for e in exits)

    out["exits"] = exits
    out["remaining"] = remaining
    pnl = sum(e["pnl"] for e in exits)
    if closed:
        out.update(status="settled", pnl_per_share=pnl)
    elif out["sessions_walked"] >= horizon:
        out.update(status="horizon", reason=horizon_reason, final_reason="horizon",
                   mark_pnl_per_share=pnl + (last_close - entry) * remaining)
    else:
        out.update(status="pending", reason="open_walk_not_definitive")
    return out


def live_actual_outcome(trade: dict, *, fill_day: date, entry: float, live_stop: float) -> dict:
    """The `live_actual` arm from the trade row itself — no walk. status: settled |
    pending (still open) | unscoreable. R in the placed stop's units: total_pnl /
    (entry_shares × (entry − hard_stop)) — sell_discipline.trade_risk_per_share's frame."""
    out = _fresh_walk()
    if (trade.get("status") or "") != "closed" or trade.get("total_pnl") is None:
        out.update(status="pending", reason="live_trade_open")
        return out
    shares = _f(trade.get("entry_shares"))
    risk = entry - live_stop
    if not shares or shares <= 0 or risk <= 0:
        out.update(status="unscoreable",
                   reason=f"live_actual_inputs:shares={shares},risk={risk}")
        return out
    total_pnl = float(trade["total_pnl"])
    exits = trade.get("exits")
    if isinstance(exits, str):
        import json
        try:
            exits = json.loads(exits or "[]")
        except Exception:  # loud-ok: the row's legs are display-only here; R comes from total_pnl
            exits = []
    exits = list(exits or [])
    closed_at = trade.get("closed_at")
    closed_day = closed_at.astimezone(_ET).date() if isinstance(closed_at, datetime) else None
    out.update(
        status="settled", exits=exits, pnl_per_share=total_pnl / shares,
        final_reason=(exits[-1].get("reason") if exits and isinstance(exits[-1], dict) else None),
        partial_fired=bool(trade.get("partial_taken")) or any(
            isinstance(e, dict) and e.get("reason") == "partial_profit" for e in exits),
        exit_session=(len(_trading_days(fill_day + timedelta(days=1), closed_day))
                      if closed_day and closed_day > fill_day else 0),
        remaining=0.0,
    )
    return out


def _trading_days(start: date, end: date) -> list[date]:
    out = []
    d = start
    while d <= end:
        if get_market_status(d).is_trading_day:
            out.append(d)
        d += timedelta(days=1)
    return out


def n_trading_days_back(end_date: date, n: int) -> date:
    """The date n TRADING days strictly before end_date — a generous population window,
    computed off the trading calendar rather than a second SQL round trip against
    mi_daily_closes. Shared by sustain_reject_replay.py and gap_near_miss_replay.py (both
    already import this module), consolidated from two byte-identical copies."""
    d = end_date
    counted = 0
    while counted < n:
        d -= timedelta(days=1)
        if get_market_status(d).is_trading_day:
            counted += 1
    return d


def last_settled_session(today: date, now_et: datetime) -> date:
    """The last trading session whose daily bar is SETTLED: today only after the close
    (SETTLED_AFTER_ET), else the previous trading day. A partial day must never settle an
    exit (ep_replay's LAST_SETTLED rule)."""
    d = today
    if now_et.date() == today and now_et.timetz().replace(tzinfo=None) < SETTLED_AFTER_ET:
        d = today - timedelta(days=1)
    while not get_market_status(d).is_trading_day:
        d -= timedelta(days=1)
    return d


# ── Orchestration (DB reads; writes only mi_live_fill_counterfactuals + audit) ─────────


async def _assemble_sessions(conn, ticker: str, fill_day: date,
                             last_session: date) -> list[tuple[date, Optional[dict]]]:
    """[(date, bar|None)] for the trading sessions after `fill_day` through
    `last_session`, capped at HORIZON_SESSIONS. Stored rows first (one ranged read); a
    session missing from the store goes through the single-day fallback; still missing →
    None (the walk blocks there — never leaps a gap, never fabricates)."""
    days = _trading_days(fill_day + timedelta(days=1), last_session)[:HORIZON_SESSIONS]
    if not days:
        return []
    rows = await get_daily_ohlc_range(conn, ticker, days[0], days[-1])
    by = {r["trade_date"]: r for r in rows}
    out: list[tuple[date, Optional[dict]]] = []
    for d in days:
        r = by.get(d)
        bar = None
        if r is not None and r.get("close") is not None:
            bar = {"o": _f(r.get("open_price")), "h": _f(r.get("high_price")),
                   "l": _f(r.get("low_price")), "c": _f(r.get("close"))}
        if bar is None or bar["h"] is None or bar["l"] is None or bar["c"] is None:
            o, h, l, c, _src = await get_daily_bar_with_fallback(conn, ticker, d)
            bar = None if (c is None or h is None or l is None) else {"o": o, "h": h, "l": l, "c": c}
        out.append((d, bar))
    return out


async def _day0_bars(conn, ticker: str, fill_day: date,
                     filled_at: datetime) -> tuple[Optional[list[dict]], Optional[int]]:
    """The fill day's stored 1-min RTH bars + the fill minute's index. (None, None) when
    the fill minute is not stored — pending, then abstain after GAP_RETRY_SESSIONS."""
    start = datetime.combine(fill_day, time(9, 30), tzinfo=_ET)
    end = datetime.combine(fill_day, time(16, 0), tzinfo=_ET)
    bars = await get_intraday_bars_window(conn, ticker, start, end)
    bars = [b for b in bars if b["o"] is not None and b["h"] is not None
            and b["l"] is not None and b["c"] is not None]
    if not bars:
        return None, None
    fill_minute = filled_at.astimezone(_ET).replace(second=0, microsecond=0)
    for i, b in enumerate(bars):
        bm = b["m"].astimezone(_ET) if isinstance(b["m"], datetime) else b["m"]
        if bm == fill_minute:
            return bars, i
    return None, None


def _base_fields(trade: dict, arm: tuple[str, str, str, str, str, bool], *, fill_day: date,
                 inputs: dict, era: dict, stamp: Optional[dict], settled_session: date,
                 target_price: Optional[float], target_r: float,
                 breakeven_arm_r: Optional[float]) -> dict:
    name, kind, stop_rule, harvest_rule, trail_rule, _follows_live_rule = arm
    stamp = stamp or {}
    return {
        "settled_session": settled_session,
        "trade_id": int(trade["id"]), "ticker": trade["ticker"],
        "account_mode": trade.get("account_mode") or "paper",
        "signal_type": trade.get("signal_type"), "entry_attempt": trade.get("entry_attempt"),
        "alert_date": trade["alert_date"], "fill_day": fill_day,
        "arm": name, "arm_kind": kind, "stop_rule": stop_rule, "harvest_rule": harvest_rule,
        "trail_rule": trail_rule,
        "entry_price": inputs["entry"], "orb_high": inputs["orb_high"],
        "orb_low": inputs["orb_low"], "live_stop": inputs["live_stop"],
        # #545: THIS ARM'S own levels, read once at record time — never the module's fixed
        # TARGET_R for an arm whose follows_live_rule is True (see the ARMS table above).
        "target_price": target_price, "target_r": target_r, "breakeven_arm_r": breakeven_arm_r,
        "adr20_pct": inputs["adr20_pct"], "adr20_n": inputs["adr20_n"],
        "adr_dollar": inputs["adr_dollar"],
        "pnl_attribution": trade.get("pnl_attribution"), "regime": trade.get("regime"),
        "exit_era": era["exit_era"], "exit_rules": era["exit_rules"],
        "admission_era": era["admission_era"],
        "rubric_version": stamp.get("rubric_version"), "score_tier": stamp.get("score_tier"),
        "ep_score": _f(stamp.get("ep_score")), "judge_grade": stamp.get("judge_grade"),
        # copied VERBATIM with the score: the alert row's own scale, never today's
        "ep_score_scale": scale_tag_of_copy(stamp, trade.get("alert_date")),
        "judge_tier": stamp.get("judge_tier"),
        "grade_engine_authority": stamp.get("grade_engine_authority"),
        "setup_class": stamp.get("setup_class"),
        "baseline_floor_tier": stamp.get("baseline_floor_tier"),
        "alert_source": stamp.get("alert_source"),
        "settle_version": SETTLE_VERSION,
    }


def _outcome_fields(res: dict, *, entry: float, stop: Optional[float],
                    adr_dollar: Optional[float], outcome: str,
                    day0_bar_count: Optional[int]) -> dict:
    risk = (entry - stop) if (stop is not None and entry) else None
    f: dict[str, Any] = {
        "stop_price": stop, "risk_per_share": risk,
        "stop_width_pct": (risk / entry * 100.0) if (risk and entry) else None,
        "stop_width_adr": (risk / adr_dollar) if (risk and adr_dollar) else None,
        "outcome": outcome, "final_reason": res.get("final_reason") or res.get("reason"),
        "realized_r": None, "realized_pct": None, "pnl_adr": None, "mark_r": None,
        "partial_fired": res.get("partial_fired"), "gap_through": res.get("gap_through"),
        "exit_session": res.get("exit_session"), "sessions_walked": res.get("sessions_walked"),
        "day0_bar_count": day0_bar_count, "exits": list(res.get("exits") or []),
    }
    pnl = res.get("pnl_per_share")
    if outcome == "settled" and pnl is not None and risk:
        f["realized_r"] = pnl / risk
        f["realized_pct"] = pnl / entry * 100.0
        f["pnl_adr"] = (pnl / adr_dollar) if adr_dollar else None
    mark = res.get("mark_pnl_per_share")
    if outcome == "horizon" and mark is not None and risk:
        f["mark_r"] = mark / risk
    return f


async def write_replay_row(
    fields: dict, out: dict, label: str, *,
    upsert, error_event: str, outcome_key=None,
) -> bool:
    """Shared write-and-tally body for the three replay/counterfactual recorders (this
    module, sustain_reject_replay.py, gap_near_miss_replay.py) — each upserts into its own
    table via `upsert` and audits its own `error_event` on failure. `outcome_key`, when
    given, maps `fields` to the tally-dict key to bump (this module translates its outcome
    vocabulary — "abstain" tallies as "abstained"); when omitted, `fields['outcome']` is
    used directly, only when it is already a key `out` tracks."""
    try:
        changed = await upsert(fields)
    except Exception as e:  # loud-ok: counted + audited; nothing live depends on this table
        out["errors"] += 1
        await log_audit_event(error_event, f"{label}: write failed: {e}")
        return False
    if changed:
        out["written"] += 1
        if outcome_key is not None:
            out[outcome_key(fields)] += 1
        else:
            outcome = fields.get("outcome")
            if outcome in out:
                out[outcome] += 1
    return changed


async def _write(fields: dict, out: dict, label: str) -> bool:
    return await write_replay_row(
        fields, out, label,
        upsert=insert_live_fill_counterfactual,
        error_event="live_fill_counterfactual_error",
        outcome_key=lambda f: {
            "settled": "settled", "abstain": "abstained",
            "unscoreable": "unscoreable", "horizon": "horizon",
        }[f["outcome"]],
    )


async def _record_one_fill(conn, trade: dict, last_session: date, out: dict,
                           overrides: dict) -> None:
    trade_id = int(trade["id"])
    ticker = trade["ticker"]
    label = f"{ticker} trade {trade_id}"
    written = await get_counterfactual_arms_written(conn, trade_id)
    todo = [a for a in ARMS if a[0] not in written]
    if not todo:
        return
    out["fills_considered"] += 1
    out["arms_considered"] += len(todo)

    filled_at = trade.get("filled_at")
    if not isinstance(filled_at, datetime):
        raise ValueError("filled_at missing on a filled row")
    fill_day = filled_at.astimezone(_ET).date()
    alert_date = trade["alert_date"]
    entry = _f(trade.get("entry_price"))
    orb_high = _f(trade.get("orb_high"))
    orb_low = _f(trade.get("orb_low"))
    live_stop = _f(trade.get("hard_stop"))          # read ONCE; stored on every row

    # #545 (2026-09-06): the exit era is PER-STRATEGY now — the flip moved `magna53` alone.
    # WITHOUT this signal_type, every post-flip MAGNA53 fill would be stamped `era_c` with
    # `intraday_partial_r: 2.0` and would silently JOIN the era_c cohort, pooling two
    # different exit rules in the one column that exists to keep them apart.
    _sig = trade.get("signal_type")
    # #687 (2026-10-11): the exit era is PER-ROW now — `mi_live_trades.exit_rule` ('depth' or
    # NULL = today's rule), stamped at entry and kept for life. A date cannot tell a depth row
    # from an unstamped one admitted the same morning, so the ROW decides and the date never
    # overrides it (rule_eras.py, the block above DEPTH_EXIT_RULE).
    _rule = trade.get("exit_rule")
    era = {"exit_era": exit_era_label(alert_date, _sig, _rule),
           "exit_rules": exit_rules_as_of(alert_date, _sig, _rule),
           "admission_era": admission_era_as_of(alert_date)}
    rules = era["exit_rules"]
    is_depth = _rule == DEPTH_EXIT_RULE
    stamp = await get_ep_alert_admission_stamp(conn, ticker, alert_date)

    # #545: THIS fill's signal_type resolved against the overrides `overrides` (read ONCE,
    # for the whole run) — the level every follows_live_rule arm below walks (see the ARMS
    # table + module docstring). No override anywhere -> TARGET_R / None, byte-identical
    # to before #545.
    signal_type = trade.get("signal_type")
    live_target_r = resolve_target_r(signal_type, overrides, TARGET_R)
    live_be_r = resolve_breakeven_arm_r(signal_type, overrides)
    # #631 (2026-09-09) — A FILL'S LIVE RULE IS FIXED BY ITS OWN FIRST FOLLOWS-LIVE ROW.
    # Adding an arm to ARMS re-selects every recorded fill (write-once means only the new
    # arm is walked), and "read the CURRENT levels once per run" would then walk it at
    # TODAY's rule beside siblings that walked the rule live AT THE FILL: on 2026-09-09
    # the three new arms would have landed on the seven era-C fills at +8R / +3R beside
    # live_actual / live_replay rows at +2R / none — a broken pair, unrewritable (caught in
    # review before it ran). The same defect waits at every future flip for any arm still
    # pending on an older-era fill. So: if this fill already has a follows-live row, every
    # follows-live arm written from now on uses THAT row's levels — #545's own "never
    # re-framed on a later run", applied per fill instead of per row. A brand-new fill
    # (no follows-live row yet) is framed by today's rule, exactly as before.
    pinned = next((written[a[0]] for a in ARMS
                   if a[5] and a[0] in written and written[a[0]].get("target_r") is not None), None)
    if pinned is not None:
        live_target_r = float(pinned["target_r"])
        _be = pinned.get("breakeven_arm_r")
        live_be_r = float(_be) if _be is not None else None

    # Pre-alert daily rows: ADR (last ≤20 sessions) + the trail's prior closes (40 cal days). The
    # window now reaches the alert day itself and that row is SPLIT OFF as `entry_day_close` (the
    # trail-arming input, read the way the live tracker reads it — `_load_exit_state`); `pre` is
    # the rows BEFORE the alert day, exactly as before, so ADR / prior closes / depth ADR are unchanged.
    pre, entry_day_close = split_entry_day(
        await get_daily_ohlc_range(conn, ticker, alert_date - timedelta(days=ADR_LOOKBACK_CAL_DAYS),
                                   alert_date),
        alert_date)
    adr20_pct, adr20_n = compute_adr20_pct(pre)
    adr_dollar = (adr20_pct / 100.0 * entry) if (adr20_pct is not None and entry) else None
    # #687: the depth rule's ADR20 — a FRACTION, through the live job's own function on the same
    # ≤20 pre-entry sessions (module docstring); None (no depth row) is never passed to a walk.
    depth_adr = depth_adr20_from_rows(pre) if is_depth else None
    prior_cut = alert_date - timedelta(days=PRIOR_CLOSES_CAL_DAYS)
    prior_closes = [float(r["close"]) for r in pre
                    if r.get("close") is not None and r["trade_date"] >= prior_cut]
    # Two target frames sharing the same entry/orb_low validity (target_r never changes
    # whether the frame exists, only where it sits): target_fixed is TARGET_R, the harvest
    # mechanism-check arms' own declared +2R and harvest_legacy_2r's retired rule;
    # target_live is THIS signal_type's current live level, for every follows_live_rule arm.
    target_fixed = pinned_target(entry, orb_low, TARGET_R)
    target_live = pinned_target(entry, orb_low, live_target_r)
    inputs = {"entry": entry, "orb_high": orb_high, "orb_low": orb_low, "live_stop": live_stop,
              "adr20_pct": adr20_pct, "adr20_n": adr20_n, "adr_dollar": adr_dollar}

    missing = [k for k in ("entry", "orb_high", "orb_low", "live_stop") if inputs[k] is None]
    if missing or target_fixed is None or live_stop >= entry:
        reason = f"missing_inputs:{','.join(missing) or 'invalid_frame'}"
        for arm in todo:
            # arm[5] is follows_live_rule; arm[4] is trail_rule, and a non-empty trail rule
            # is TRUTHY — so any trailing arm read as follows-live here regardless of its
            # flag. Harmless while every trailing arm happens to be follows-live, wrong the
            # moment one is not. Found 2026-09-10 while chasing something that turned out
            # not to be a bug at all.
            follows_live = arm[5]
            fields = _base_fields(
                trade, arm, fill_day=fill_day, inputs=inputs, era=era, stamp=stamp,
                settled_session=last_session, target_price=None,
                target_r=(live_target_r if follows_live else TARGET_R),
                breakeven_arm_r=(live_be_r if follows_live else None))
            fields.update(_outcome_fields({"reason": reason}, entry=entry or 0.0, stop=None,
                                          adr_dollar=adr_dollar, outcome="unscoreable",
                                          day0_bar_count=None))
            await _write(fields, out, f"{label} {arm[0]}")
        return

    day0_bars = fill_idx = None
    sessions: Optional[list] = None
    pivot_stops: Optional[list] = None          # #631 trail_pivot_swing, computed once per fill
    character: Optional[dict] = None            # #631 trail_character_ma, read once per fill
    character_prior: Optional[list[float]] = None
    character_loaded = False
    r_frame_ps = entry - orb_low   # MAGNA53's ORB-R frame (order_manager.profit_target_r_per_share) — the only signal_type this recorder ever reads (get_counterfactual_fills)
    for arm in todo:
        name, _kind, stop_rule, harvest, trail_rule, follows_live = arm
        target_r = live_target_r if follows_live else TARGET_R
        target = target_live if follows_live else target_fixed
        breakeven_r = live_be_r if follows_live else None
        try:
            fields = _base_fields(trade, arm, fill_day=fill_day, inputs=inputs, era=era, stamp=stamp,
                                 settled_session=last_session, target_price=target,
                                 target_r=target_r, breakeven_arm_r=breakeven_r)
            if name == "live_actual":
                res = live_actual_outcome(trade, fill_day=fill_day, entry=entry, live_stop=live_stop)
                if res["status"] == "pending":
                    out["pending"] += 1
                    continue
                fields.update(_outcome_fields(res, entry=entry, stop=live_stop, adr_dollar=adr_dollar,
                                              outcome=res["status"], day0_bar_count=None))
                await _write(fields, out, f"{label} {name}")
                continue

            stop = arm_stop_price(stop_rule, entry=entry, orb_low=orb_low,
                                  live_stop=live_stop, adr_dollar=adr_dollar)
            if stop is None:
                res = {"reason": f"no_adr20:{adr20_n}_sessions"}
                fields.update(_outcome_fields(res, entry=entry, stop=None, adr_dollar=adr_dollar,
                                              outcome="unscoreable", day0_bar_count=None))
                await _write(fields, out, f"{label} {name}")
                continue

            if day0_bars is None:
                day0_bars, fill_idx = await _day0_bars(conn, ticker, fill_day, filled_at)
            if sessions is None:
                sessions = await _assemble_sessions(conn, ticker, fill_day, last_session)
            day0_count = (len(day0_bars) - fill_idx) if (day0_bars and fill_idx is not None) else 0

            # #631 — the trail arms' own inputs (each built once per fill, only when needed)
            arm_prior = prior_closes
            if trail_rule == "pivot_swing" and pivot_stops is None:
                pivot_stops = pivot_stops_for_sessions(sessions)
            if trail_rule == "character_ma":
                if not character_loaded:
                    hist = await get_daily_ohlc_range(
                        conn, ticker, alert_date - timedelta(days=CHARACTER_LOOKBACK_CAL_DAYS),
                        alert_date - timedelta(days=1))
                    character = character_profile_for(hist)
                    character_prior = [float(r["close"]) for r in hist
                                       if r.get("close") is not None][-CHARACTER_HISTORY_BARS:]
                    character_loaded = True
                if character is None:
                    # the old shadow's first-class ABSTAIN: recorded + counted, never walked
                    res = {"reason": f"no_character_profile:{len(character_prior or [])}_bars"}
                    fields.update(_outcome_fields(res, entry=entry, stop=stop, adr_dollar=adr_dollar,
                                                  outcome="unscoreable", day0_bar_count=day0_count))
                    await _write(fields, out, f"{label} {name}")
                    continue
                # the stock's OWN moving average from day one (#548) — the profile's home
                # window can exceed the 40-calendar-day SMA window the other arms use
                arm_prior = character_prior or prior_closes

            # #687: on a depth row, every follows-live arm on the live SMA ladder walks the depth
            # exit (live_replay + the stop_* arms — "the live ladder" IS depth for this row); the
            # trail_* arms rest on their own line and the fixed harvest arms keep their declared
            # rule (module docstring, "#687"). Not a depth row → False/None, byte-identical.
            depth_arm = is_depth and follows_live and trail_rule == "sma" and harvest == "live_ladder"
            res = walk_arm(entry=entry, stop=stop, target=target, day0_bars=day0_bars,
                           fill_idx=fill_idx, sessions=sessions, prior_closes=arm_prior,
                           harvest=harvest, fill_day=fill_day,
                           breakeven_at_partial=bool(rules["breakeven_at_partial"]),
                           trail_prior_closes=bool(rules["trail_prior_closes"]),
                           ladder_partial=bool(rules["ladder_partial"]),
                           breakeven_at_r=breakeven_r, r_frame_ps=r_frame_ps,
                           trail_mode=trail_rule, pivot_stops=pivot_stops,
                           character=character,
                           depth_exit=depth_arm,
                           depth_adr20_pct=depth_adr if depth_arm else None,
                           # 2026-11-01: the trail arming on every session from its live date, on
                           # EVERY sma-line arm (the harvest arms are "the live ladder minus ONE
                           # element" and `trail_prior_closes` reaches them the same way); walk_arm
                           # never adds it on the two trail_* lines
                           trail_arm_from=TRAIL_ARM_LIVE_FROM, entry_day_close=entry_day_close)
            status = res["status"]
            if status == "pending":
                gap = res.get("pending_at")
                stale = (gap is not None
                         and len(_trading_days(gap + timedelta(days=1), last_session)) >= GAP_RETRY_SESSIONS)
                if not stale:
                    out["pending"] += 1
                    continue
                status = "abstain"          # the gap never closed: recorded, counted, never leapt
            fields.update(_outcome_fields(res, entry=entry, stop=stop, adr_dollar=adr_dollar,
                                          outcome=status, day0_bar_count=day0_count))
            await _write(fields, out, f"{label} {name}")
        except Exception as e:  # loud-ok: one arm's failure is counted; the others and the live trade proceed
            out["errors"] += 1
            await log_audit_event("live_fill_counterfactual_error",
                                  f"{label} arm {name}: {type(e).__name__}: {e}")


async def run_live_fill_counterfactuals(today: Optional[date] = None, *,
                                        now_et: Optional[datetime] = None) -> dict[str, int]:
    """Nightly entry point (scheduler `live_fill_counterfactuals`, 18:04 ET). NEVER raises:
    every failure is a counted error + an mi_audit_log row. Returns the run's counters."""
    now = now_et or datetime.now(_ET)
    today = today or now.date()
    out: dict[str, int] = {"population": 0, "fills_considered": 0, "arms_considered": 0,
                           "written": 0, "settled": 0, "abstained": 0, "unscoreable": 0,
                           "horizon": 0, "pending": 0, "errors": 0}
    try:
        last_session = last_settled_session(today, now)
        fills = await get_counterfactual_fills(BACKFILL_FROM, len(ARMS))
    except Exception as e:  # loud-ok: the run reports and ends; nothing live depends on it
        out["errors"] += 1
        await log_audit_event("live_fill_counterfactual_error", f"fill query failed: {e}")
        return out
    out["population"] = len(fills)
    if fills:
        try:
            pool = await get_pool()
            async with pool.acquire() as conn:
                # #545: read ONCE per run — every fill this run touches shares the same
                # live rule; a mid-run change would otherwise re-frame later fills against
                # a level the earlier ones in this same run did not use.
                overrides = await load_exit_overrides(conn)
                for trade in fills:
                    try:
                        await _record_one_fill(conn, trade, last_session, out, overrides)
                    except Exception as e:  # loud-ok: per-fill isolation; counted + audited
                        out["errors"] += 1
                        await log_audit_event(
                            "live_fill_counterfactual_error",
                            f"{trade.get('ticker')} trade {trade.get('id')}: {type(e).__name__}: {e}")
        except Exception as e:  # loud-ok: pool-level failure; counted + audited
            out["errors"] += 1
            await log_audit_event("live_fill_counterfactual_error", f"run failed: {e}")
    await log_audit_event(
        "live_fill_counterfactual_recorded",
        f"{out['population']} fill(s) with arms to settle, {out['arms_considered']} arm(s) "
        f"considered: {out['written']} written ({out['settled']} settled, "
        f"{out['abstained']} abstained, {out['unscoreable']} unscoreable, "
        f"{out['horizon']} at horizon), {out['pending']} pending, {out['errors']} error(s)")
    return out
