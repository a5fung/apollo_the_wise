"""Breakout RULE-VARIANT scorer (2026-11-29) - no network, no clock, no order path; the scoring is PURE and the
one DB read is `score_recorded_days` (read-only, its import inside the call).

Scores any number of candidate rule sets ("variants") against the SAME recorded days
(`mi_breakout_variant_path`, written by `breakout_variant_recorder.py`). Owner doc:
`docs/setups/consolidation_breakout.md` §"Rule variants side by side".

A VARIANT IS DATA (`Variant`, one `REGISTRY` entry - adding one is a registry line, never code):
  list filter   conditions on the list row that night (`filters`: (field, op, value) triples; `narrow_ok` = the
                narrow reading passes, exactly the paper book's rule)
  ranking       which of the night's stored ranks orders the names (`list_rank` = the live order; `pick_model`,
                `order_score`, `dollar_volume` = the three rankings every list row carries)
  rank cap      only the top N by that rank may buy (`rank_cap`; `rank_cap_scope` "list" = N of the whole list,
                "eligible" = N of the names that pass the filter)
  slot rule     `slot_order` "first_to_break" = the day's breaks take slots in time order, rank breaking a tie in
                the same minute; a name that breaks with every slot taken is HELD and seats in the first later
                minute its bar is through the level again with a slot free (the live rule: `breakout_v1_entry`
                PASS 2 / `_hold_for_slot` / `break_this_minute`); "by_rank" = the day's breaks take slots best rank
                first whatever the minute (it knows the day's breaks in advance, and never re-seats a name once
                the slots are full). `max_slots` = positions open at once (None = no limit)
  entry         one of `cb.ENTRY_VARIANTS` (`orh1` / `orh5` / `orh60` / `pivot`)
  stop          `lod` = the low of the day at the fill (the entry's own), or a `cb.stop_variants` reading
                (`lod_cap05`, `lod_floor05`, `level_m05`)
  exit          `pp` (the live paper exit, `consolidation_breakout_pp`) or any arm name in `cb.ARMS`,
                `cb.HIS_EXIT_ARMS`, `cb.CUT_EXIT_ARMS`
  sizing        `risk_pct` and `position_cap` (share of the account): a position is min(risk / stop width, cap) of
                the account (`position_share`). WITHOUT `max_exposure` they do not change which trades happen, only
                `r_sized` - R weighted by how much of the 1-risk position the cap lets through,
                min(1, cap x stop width / risk), the account replay's `min(r / width, cap)` in R units.
  funds         `max_exposure` (None = no limit, every variant before the position-count rows): the most the open
                positions may add up to, as a share of the account (1.0 = a cash account). A break whose position
                would take the total over it is HELD exactly as for a full slot (seated when a breakout-day stop-out
                frees enough, else `missed_by_funds`) - so WITH it, sizing does change which trades happen.

NEVER RE-IMPLEMENTED. Every price decision is a call into the pure functions the forward shadow and the backtests
already use: `cb.entry_variants` (the opening-range entry, the stop at the day's low at the fill, the one-ADR width
rule), `cb.stop_variants`, `cb.day0_walk`, `cb.walk_his_arms` (-> `cb.walk_exit`), `consolidation_breakout_pp`
(`day0_facts`, `walk_pp_arms`), `cb.is_mature`. The paper book's own functions live in `broker/` and import the order
client, so this module does NOT import them (THE LINE; deploy gate 5j): `tests/test_breakout_variant_scorer.py` pins
variant (a) against them on the same bars (`breakout_v1_entry.evaluate` / `first_break` / `stop_at_fill_decision` /
`narrow_of`, `breakout_pp_rules`).

WHAT THE MODEL DOES NOT SEE (the same for every variant; stated so a number is not over-read):
  * the fill is booked in the break minute at the level (or that minute's open if it gapped through) plus the
    module's slippage; the paper book places its order the minute AFTER the break, and above the level buys at
    latest x 1.002 inside a 1.5x chase cap;
  * breakout is given the slots to itself; the paper book shares its 5 with every paper strategy;
  * A NAME HELD FOR A SLOT seats at the first bar strictly AFTER the minute a slot frees whose high is through the
    level, at `cb.entry_variants`' own price for that bar (`minutes_from`): the level (or that bar's open when it opens through it) plus slippage,
    the stop the day's low through that bar, the one-ADR width rule at that fill (too wide = no trade, as live's
    terminal skip). The paper book reads its last TWO completed bars, so it can seat one minute earlier on a bar
    that broke as the slot freed; and a held name that has run pays latest x 1.002 only inside the 1.5x chase cap -
    the scorer applies no chase cap, so a re-seated trade (`held_from_minute` set on its trade row, counted in
    `seated_after_hold`) can be one the paper book refused. `missed_by_slots` = held at least once and never
    seated (the live 15:55 record's definition). "by_rank" does not re-seat;
  * THE HORIZON. A trade still open after `HORIZON` (= `cb.EXIT_HORIZON`, 120) sessions is marked at that close,
    counted SETTLED (status `censored`; `closed_at_horizon` per variant) and frees its slot. The paper book has no
    time limit: it would still hold the trade and the slot. 120 is the setup's registered horizon (SSoT §Entry,
    stop, exits); it was 60 until 2026-11-29, which cut the trailing variants' longest winners short;
  * one position per ticker per variant; a slot frees the session after a stop / cut (the minute is unknown on
    daily bars), at the open on a trail sale, at the exit minute on a breakout-day stop-out (a name held that day
    can then take it, above); an open mark holds its slot through its last recorded bar;
  * `cb.entry_variants` ABSTAINS (`minute_daily_mismatch`) when the minute bars' high / low differ from the daily
    bar's by more than 1% - the paper book has no such check, so on a feed whose minutes disagree with the daily
    bars a variant can drop a name the paper book bought. Read `abstain:minute_daily_mismatch` in a variant's
    counts before trusting its trade count;
  * the paper book places no NEW order from 15:55 ET; the scorer still fills a break in the last minutes;
  * sized R uses a flat `risk_pct` (the paper book's is regime-keyed);
  * FUNDS (`max_exposure`) are counted at each position's size AT ITS ENTRY against a flat account: a position is
    not marked to market, a partial sale frees no funds until the whole trade's slot frees, and the account does
    not grow or shrink with the trades. A stop narrower than risk / cap sits at the position cap (20% -> five
    positions fill a 100% account), so the 10 / 15 / 20 / no-count rows only differ from 5 on days of wider stops;
  * a trade whose path is not finished is an OPEN MARK: counted and marked, never in R per trade / total R.

THE LINE: reads only its own recorded table (`score_recorded_days`), writes nothing, imports nothing from `broker/`;
no live decision path reads it.
"""
from __future__ import annotations

import heapq
import json
import operator
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date
from typing import Optional

import numpy as np

from agents.market_intelligence import consolidation_breakout as cb
from agents.market_intelligence import consolidation_breakout_pp as ppx

HORIZON = cb.EXIT_HORIZON          # sessions after E an exit may run: the setup's REGISTERED horizon (120), never a
#                                    second number (= breakout_variant_recorder.FWD_SESSIONS, test-pinned)
BIG_WINNER_R = 5.0                 # a settled trade at or above this many R is a "big winner"
RANK_COLS = {"list_rank": "list_rank", "pick_model": "rank_pick_model", "order_score": "rank_order_score",
             "dollar_volume": "rank_dollar_volume"}
SLOT_ORDERS = ("first_to_break", "by_rank")
RANK_CAP_SCOPES = ("list", "eligible")
STOP_RULES = ("lod", "lod_cap05", "lod_floor05", "level_m05")     # `base_low` needs the base low: not on a list row
_OPS = {">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt, "==": operator.eq,
        "!=": operator.ne, "in": lambda a, b: a in b}
_LAST_MINUTE = 390                 # "after the close" for a slot freed on an unknown minute


def exit_rule(name: str):
    """('pp', arm name) | ('cb', cb.Arm) for an exit name; KeyError when it is not a known arm."""
    if name in ppx.PP_ARMS:
        return "pp", name
    for reg in (cb.ARMS, cb.HIS_EXIT_ARMS, cb.CUT_EXIT_ARMS):
        if name in reg:
            return "cb", reg[name]
    raise KeyError(f"unknown exit {name!r}")


@dataclass(frozen=True)
class Variant:
    key: str
    label: str
    filters: tuple = ()
    ranking: str = "list_rank"
    rank_cap: Optional[int] = None
    rank_cap_scope: str = "list"
    slot_order: str = "first_to_break"
    max_slots: Optional[int] = 5
    entry: str = "orh5"
    stop: str = "lod"
    exit: str = "pp"
    risk_pct: float = 0.01
    position_cap: float = 0.20
    slippage: Optional[float] = None        # None = the module's `ENTRY_SLIPPAGE_PCT`
    max_exposure: Optional[float] = None    # most the open positions may total, share of the account; None = no limit
    note: str = ""

    def __post_init__(self):
        if self.ranking not in RANK_COLS:
            raise ValueError(f"variant {self.key!r}: ranking must be one of {tuple(RANK_COLS)}")
        if self.rank_cap_scope not in RANK_CAP_SCOPES or self.slot_order not in SLOT_ORDERS:
            raise ValueError(f"variant {self.key!r}: bad rank_cap_scope / slot_order")
        if self.entry not in cb.ENTRY_VARIANTS or self.stop not in STOP_RULES:
            raise ValueError(f"variant {self.key!r}: entry must be one of {cb.ENTRY_VARIANTS}, stop one of {STOP_RULES}")
        exit_rule(self.exit)
        for f in self.filters:
            if len(f) != 3 or f[1] not in _OPS:
                raise ValueError(f"variant {self.key!r}: a filter is (field, op, value) with op in {tuple(_OPS)}")
        if not (self.risk_pct > 0 and self.position_cap > 0):
            raise ValueError(f"variant {self.key!r}: risk_pct and position_cap must be positive")
        if self.max_exposure is not None and not self.max_exposure > 0:
            raise ValueError(f"variant {self.key!r}: max_exposure must be positive (None = no limit)")


# ── THE STARTING REGISTRY (operator 2026-11-29) ─────────────────────────────────────────────────────────────────
# Sources: (a) the paper book as wired - `broker/breakout_v1_entry.py` (narrow names only, slots on an actual break
# in list-rank order, 5 slots, level = max(5-minute opening-range high, list level), stop = the day's low at the fill,
# the one-ADR width rule) and its `breakout_pp` exit; setup version `breakout_v1.5-narrow`. (b)-(d) the rank cap the
# F1 scoreboard row found live lacks (`docs/analysis/breakout_scoreboard.md` row F1) and the liquidity read of W1.
# (e) Qullamaggie's own rule, `docs/setups/consolidation_breakout.md` §"Entry, stop, exits" (his article, verbatim in
# `docs/methodology/operator_shared_notes.md` §"2026-10-17 - Qullamaggie's BREAKOUT setup"): buy the opening-range
# high ("the highs of the first 1-minute candle, the 5-minute candle or the 60-minute candle"), stop the low of the
# day no wider than the ADR, "sell 1/3 to 1/2 of the position after 3-5 days", trail the rest on the 10-day = the
# registered arm `p33_s3_t10` (`cb.PRIMARY_ARM`). (f) scoreboard row X1 = the account replay's `cap_30`
# (`scripts/probes/_705_qm_replay_1023/01_replay.py` `Config("cap_30", cap=0.30)`: 1% risk, position cap 30% of the
# account instead of 20%). (g) scoreboard row X2 = X1 + the speed trail `cb.HIS_EXIT_ARMS["d3_p33_tspd"]`
# (`03_round3.py` W2: a third at the close of session 3, then the 10-day when ADR20 at D is above 4.79%, else the
# 20-day). The scoreboard measured X1 / X2 on the `p33_s3_t10` exit, not on the paper book's `pp`.
_NARROW = (("narrow_ok", "==", True),)


def _narrow(key: str, label: str, note: str, **kw) -> Variant:
    """A variant on the paper book's names (the narrow filter); everything else is the keyword that differs."""
    return Variant(key, label, note=note, **{"filters": _NARROW, **kw})


def _top20(key: str, label: str, note: str, **kw) -> Variant:
    """(b) - the narrow names, top 20 of the night's list - with the one layer that differs."""
    return _narrow(key, label, note, **{"rank_cap": 20, **kw})


_BY_FUNDS = ", limited by funds at 100% of equity, like a cash account"

REGISTRY: tuple = (
    _narrow("a_live", "live as wired",
            "breakout_v1.5-narrow: narrow names, first to break at any rank, 5 slots, live entry / stop / exit"),
    _top20("b_top20", "live + top 20 only", "(a) where only the top 20 of the night's list may buy"),
    _narrow("c_top10", "live + top 10 only", "(a) where only the top 10 of the night's list may buy", rank_cap=10),
    _top20("d_top20_liquid", "top 20 + $20M a day", "(b) and a 20-day median dollar volume of at least $20M",
           filters=_NARROW + (("dollar_vol20", ">=", 20_000_000.0),)),
    _top20("e_qm_rules", "top 20, Qullamaggie's exit",
           "(b)'s names with his article rule: opening-range high, low of day, 1/3 at session 3, 10-day trail",
           exit=cb.PRIMARY_ARM),
    Variant("e2_qm_original", "original list, Qullamaggie's exit", rank_cap=20, exit=cb.PRIMARY_ARM,
            note="(e) on the ORIGINAL list (no narrow filter) - the closest to Qullamaggie"),
    _top20("f_top20_cap30", "top 20 + 30% position cap",
           "(b) with scoreboard X1: position cap 30% of the account (changes sized R only)", position_cap=0.30),
    _top20("g_top20_cap30_speed", "top 20 + 30% cap + speed trail",
           "(f) with scoreboard X2: 1/3 at session 3, then the 10-day for fast stocks, else the 20-day",
           position_cap=0.30, exit="d3_p33_tspd"),
    # His two later readings of Qullamaggie's sell rule (operator_shared_notes.md 10-18 and 11-22) run beside the
    # article's, so "closest to Qullamaggie" is measured, not chosen (review 11-29).
    _top20("e3_qm_plus2r", "top 20, 1/3 at +2R",
           "(e) with the first third sold at +2R instead of session 3 (his 10-18 reading)", exit="r2_p33_t10"),
    _top20("e4_qm_combo", "top 20, 1/3 at +2R or session 3",
           "(e) with the first third at +2R or session 3, whichever comes first (10-18, 'a combination')",
           exit="c3_p33_t10"),
    _top20("e5_qm_ifprofit", "top 20, 1/3 at session 3 if in profit",
           "(e) selling the third at session 3 only when in profit (his 11-22 reading)", exit="p33_s3_t10_ifprofit"),
    # Position count (operator 11-29: Qullamaggie runs 10-20 positions in strong markets and "doesn't really have
    # position # limits, although of course limit by funds") - so each of these is ALSO limited by funds, or the
    # wider books would win total R on leverage.
    _top20("h_top20_10pos", "top 20, 10 positions",
           "(b) with 10 positions open at once" + _BY_FUNDS, max_slots=10, max_exposure=1.0),
    _top20("h_top20_15pos", "top 20, 15 positions",
           "(b) with 15 positions open at once" + _BY_FUNDS, max_slots=15, max_exposure=1.0),
    _top20("h_top20_20pos", "top 20, 20 positions",
           "(b) with 20 positions open at once" + _BY_FUNDS, max_slots=20, max_exposure=1.0),
    _narrow("h_live_20pos", "live, 20 positions",
            "(a) - first to break at any rank - with 20 positions" + _BY_FUNDS, max_slots=20, max_exposure=1.0),
    _top20("h_top20_nolimit", "top 20, no position count",
           "(b) with no position count" + _BY_FUNDS, max_slots=None, max_exposure=1.0),
    # Same counts with smaller positions (cap = 1 / count): at a 20% cap five positions already fill the account,
    # so the rows above differ from 5 only on wide-stop days; these spread the same funds over the count.
    _top20("h_top20_10pos_cap10", "top 20, 10 positions of 10%",
           "(b) with 10 positions, each capped at 10%" + _BY_FUNDS, max_slots=10, position_cap=0.10, max_exposure=1.0),
    _top20("h_top20_15pos_cap7", "top 20, 15 positions of 6.7%",
           "(b) with 15 positions, each capped at 6.7%" + _BY_FUNDS, max_slots=15, position_cap=1 / 15, max_exposure=1.0),
    _top20("h_top20_20pos_cap5", "top 20, 20 positions of 5%",
           "(b) with 20 positions, each capped at 5%" + _BY_FUNDS, max_slots=20, position_cap=0.05, max_exposure=1.0),
)


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 1. The list row
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _json(v):
    if isinstance(v, (str, bytes, bytearray)):
        try:
            return json.loads(v)
        except (ValueError, TypeError):      # not JSON: no reading (a filter on it then fails closed)
            return None
    return v


def narrow_ok(narrow) -> bool:
    """The paper book's narrow rule for one stored reading: True ONLY when it is a dict whose `pass` is exactly True
    (a missing / unparsable reading is NOT narrow - the fail-safe). Pinned against `breakout_v1_entry.narrow_of`."""
    narrow = _json(narrow)
    return isinstance(narrow, dict) and narrow.get("pass") is True


def field(row: dict, name: str):
    """A filter's field: `narrow_ok`, `narrow_ratio`, else the path row's own column."""
    if name == "narrow_ok":
        return narrow_ok(row.get("narrow"))
    if name == "narrow_ratio":
        n = _json(row.get("narrow"))
        v = n.get("value") if isinstance(n, dict) else None
        return v.get("ratio") if isinstance(v, dict) else None
    return row.get(name)


def passes(row: dict, filters: tuple) -> bool:
    """Every condition holds; a missing value FAILS its condition (never admitted on a blank)."""
    for name, op, want in filters:
        got = field(row, name)
        if got is None:
            return False
        try:
            if not _OPS[op](got, want):
                return False
        except TypeError:
            return False
    return True


def _rank(row: dict, v: Variant) -> float:
    r = row.get(RANK_COLS[v.ranking])
    return float(r) if r is not None else float("inf")


def eligible(day_rows: list, v: Variant) -> list:
    """The day's list rows this variant may buy: the filter, then the rank cap. Sorted by the variant's rank."""
    ok = sorted((r for r in day_rows if passes(r, v.filters)), key=lambda r: (_rank(r, v), r["ticker"]))
    if v.rank_cap is None:
        return ok
    if v.rank_cap_scope == "eligible":
        return ok[:int(v.rank_cap)]
    return [r for r in ok if _rank(r, v) <= int(v.rank_cap)]


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 2. One recorded path -> entry -> exit (every price decision is cb's / ppx's)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
@dataclass(frozen=True, eq=False)
class Path:
    minutes: "cb.MinuteBars"
    closes_before: np.ndarray      # closes up to D, then E's close (the walk's caller contract: the last one is E's)
    fwd: "cb.DailyBars"
    day_high: float
    day_low: float


def parse_path(row: dict) -> Path:
    m, pre, eb, fb = _json(row["minutes"]), _json(row.get("pre_bars")) or {}, _json(row["e_bar"]), _json(row.get("fwd_bars")) or {}
    minutes = cb.minute_bars_from_lists(m["m"], m["o"], m["h"], m["l"], m["c"], m["v"])
    closes = np.asarray(list(pre.get("c") or []) + [float(eb["c"])], dtype=float)
    dates = [x if isinstance(x, date) else date.fromisoformat(str(x)) for x in (fb.get("d") or [])]
    fwd = cb.daily_bars_from_arrays(dates, fb.get("o") or [], fb.get("h") or [], fb.get("l") or [],
                                    fb.get("c") or [], fb.get("v") or [])
    return Path(minutes, closes, fwd, float(eb["h"]), float(eb["l"]))


def _abstain(reason: str) -> dict:
    return {"status": "abstain", "reason": reason, "fill": None, "stop": None, "fill_minute": None,
            "width_pct": None, "level": None, "day0": {"stopped": False, "exit_price": None, "exit_minute": None}}


def minutes_from(minutes: "cb.MinuteBars", level: float, first_minute: int, from_minute: int) -> "cb.MinuteBars":
    """The day's minute bars as a name HELD since its first break (`first_minute`) presents them to the entry rule
    when it may not buy before `from_minute`: the highs of the bars in [first_minute, from_minute) are capped AT the
    level, so none of them reads as a break (`cb._entry_one` wants a high strictly above it). Nothing else moves -
    every low (the stop is the day's low through the fill bar), every open, the opening range (so the level), and
    every bar from `from_minute` on. `cb.entry_variants` on these bars is then ITS OWN rule from that minute: the
    first bar through the level, the fill, the stop, the width rule. (`consolidation_breakout.py` is a sealed module
    - `tests/test_cb_v2_rerun.py` registers its hash - so the rule is reached this way, not by a new argument.)"""
    held = (minutes.minute >= int(first_minute)) & (minutes.minute < int(from_minute))
    return replace(minutes, h=np.where(held, np.minimum(minutes.h, float(level)), minutes.h))


def entry_for(row: dict, path: Path, v: Variant, from_minute: Optional[int] = None) -> dict:
    """The variant's entry on this path, in `cb.entry_variants`' row shape (status filled | no_trigger | abstain).
    `from_minute` (a name held for a slot) = the entry may not happen before that minute: the same `cb` rule on
    `minutes_from`'s bars. Only meaningful after the first-break entry filled; otherwise that entry is returned."""
    adr, level = row.get("adr20"), row.get("level")
    if adr is None or not float(adr) > 0 or level is None:
        return _abstain("adr_or_level_unknown")
    kw = {} if v.slippage is None else {"slippage": float(v.slippage)}
    ent = dict(cb.entry_variants(path.minutes, pivot=float(level), adr20=float(adr), day_high=path.day_high,
                                 day_low=path.day_low, **kw)[v.entry])
    if from_minute is not None and ent["fill_minute"] is not None and int(from_minute) > int(ent["fill_minute"]):
        held = minutes_from(path.minutes, ent["level"], ent["fill_minute"], from_minute)
        ent = dict(cb.entry_variants(held, pivot=float(level), adr20=float(adr), day_high=float(held.h.max()),
                                     day_low=path.day_low, **kw)[v.entry])
        if ent["reason"] == "minute_high_below_pivot":           # no bar through the level from that minute on
            ent = dict(ent, status="no_trigger", reason="no_minute_above_level")
    if v.stop == "lod":
        return ent
    if ent["fill"] is None or ent["fill_minute"] is None or not (ent["status"] == "filled" or ent["reason"] == "too_wide"):
        return ent
    sv = cb.stop_variants(fill=ent["fill"], lod_stop=ent["stop"], pivot=float(level), base_low=ent["fill"],
                          adr20=float(adr))[v.stop]
    if sv["reason"] is not None:
        return dict(ent, status="abstain", reason=sv["reason"], stop=sv["stop"], width_pct=sv["width_pct"])
    return dict(ent, status="filled", reason=None, stop=sv["stop"], width_pct=sv["width_pct"],
                day0=cb.day0_walk(path.minutes, fill_minute=ent["fill_minute"], stop=sv["stop"]))


def exit_for(row: dict, path: Path, ent: dict, v: Variant) -> dict:
    """`cb.walk_exit`'s result shape for a FILLED entry under the variant's exit, plus `day0_exit_minute`."""
    kind, arm = exit_rule(v.exit)
    adr = float(row["adr20"])
    if kind == "pp":
        facts = ppx.day0_facts(path.minutes, fill=ent["fill"], stop=ent["stop"], fill_minute=ent["fill_minute"])
        res = ppx.walk_pp_arms(ent, facts, closes_before=path.closes_before, fwd=path.fwd, adr20=adr,
                               horizon=HORIZON, arms=(arm,))[arm]
        return dict(res, day0_exit_minute=facts.get("exit_minute"))
    res = cb.walk_his_arms(ent, closes_before=path.closes_before, fwd=path.fwd, adr20=adr, minutes=path.minutes,
                           horizon=HORIZON, arms={arm.name: arm})[arm.name]
    if arm.partial_trigger == "session":
        return dict(res, day0_exit_minute=ent["day0"].get("exit_minute"))
    # A +R target / combo arm: `walk_his_arms` walked day 0 against the stop AND the target (a breakeven stop after
    # the partial can end the day ABOVE the original stop, which `ent["day0"]` never sees) but returns no minute - so
    # the same walk is asked for it when the trade ended on the breakout day. None = it did not end there.
    minute = None
    if int(res["sessions_held"]) == 0:
        fill, stop = float(ent["fill"]), float(ent["stop"])
        minute = cb.day0_walk_target(path.minutes, fill=fill, fill_minute=ent["fill_minute"], stop=stop,
                                     target=fill + float(arm.partial_r) * (fill - stop),
                                     partial_frac=arm.partial_frac, breakeven=arm.breakeven)["exit_minute"]
    return dict(res, day0_exit_minute=minute)


def sized_factor(width_pct: float, v: Variant) -> float:
    """The share of a full 1-risk position the position cap lets through: min(1, cap x stop width / risk)."""
    return min(1.0, float(v.position_cap) * float(width_pct) / float(v.risk_pct))


def position_share(width_pct: float, v: Variant) -> float:
    """The position as a share of the account: min(risk / stop width, cap) - what `max_exposure` adds up."""
    return min(float(v.risk_pct) / float(width_pct), float(v.position_cap))


def release_moment(res: dict, path: Path, break_date: date, mature: bool) -> tuple:
    """(date, minute) from which the trade's slot is free. An OPEN MARK holds its slot through the last forward bar
    recorded for it: a trade still running has bars through the newest recorded night, so it keeps the slot; a path
    that stopped growing (a split cut, a delisted name, a hole gone stale) frees it the session after its last bar
    instead of blocking the slot - and the ticker - for the rest of the record."""
    if not mature:
        return (path.fwd.dates[-1] if len(path.fwd) else break_date), _LAST_MINUTE
    j = int(res["sessions_held"])
    if j <= 0:
        m = res.get("day0_exit_minute")
        return break_date, (int(m) if m is not None else _LAST_MINUTE)
    d = path.fwd.dates[j - 1]
    return (d, -1) if res["events"] and res["events"][-1][1] == "trail" else (d, _LAST_MINUTE)


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 3. The walk over the recorded days (the same days for every variant), ONE DAY AT A TIME
# ═══════════════════════════════════════════════════════════════════════════════════════════════
class _Cache:
    """One day's parsed paths, entries and exits, shared by the variants (most share an entry; many an exit)."""

    def __init__(self):
        self.paths, self.entries, self.exits = {}, {}, {}

    def path(self, row: dict) -> Path:
        k = (row["scan_date"], row["ticker"])
        if k not in self.paths:
            self.paths[k] = parse_path(row)
        return self.paths[k]

    def entry(self, row: dict, v: Variant, from_minute: Optional[int] = None) -> dict:
        k = (row["scan_date"], row["ticker"], v.entry, v.stop, v.slippage, from_minute)
        if k not in self.entries:
            self.entries[k] = entry_for(row, self.path(row), v, from_minute)
        return self.entries[k]

    def exit(self, row: dict, ent: dict, v: Variant) -> dict:
        """The exit of THIS entry (`ent`): a name seated late has a different fill than its first break, so the
        fill minute is part of the key - two variants share an exit only when they share the entry."""
        k = (row["scan_date"], row["ticker"], v.entry, v.stop, v.slippage, v.exit, ent["fill_minute"])
        if k not in self.exits:
            self.exits[k] = exit_for(row, self.path(row), ent, v)
        return self.exits[k]


class Book:
    """Every variant's running state over the recorded days. Feed it one breakout day at a time, OLDEST FIRST
    (`add_day`): everything a trade needs - its entry, its whole exit walk, the day its slot frees - is read off its
    own path row on its breakout day, so a day's rows (the minute bars) can be dropped as soon as it is added. A year
    of days costs one day of memory."""

    def __init__(self, variants: tuple = REGISTRY):
        self.variants = tuple(variants)
        self.days: list = []
        self.rows = 0
        self.status: Counter = Counter()
        self._counts = {v.key: Counter() for v in self.variants}
        self._open = {v.key: [] for v in self.variants}          # (ticker, release moment, share of the account)
        self._trades = {v.key: [] for v in self.variants}

    def add_day(self, e: date, day_rows: list) -> None:
        if self.days and e <= self.days[-1]:
            raise ValueError(f"days must be added oldest first, once each: {e} after {self.days[-1]}")
        self.days.append(e)
        self.rows += len(day_rows)
        for r in day_rows:
            self.status[r.get("status")] += 1
        cache = _Cache()
        for v in self.variants:
            self._day(e, day_rows, v, cache)

    def _day(self, e: date, day_rows: list, v: Variant, cache: _Cache) -> None:
        counts, trades = self._counts[v.key], self._trades[v.key]
        open_slots = self._open[v.key]
        cands = []
        for row in eligible(day_rows, v):
            counts["eligible"] += 1
            if not row.get("broke"):
                continue
            counts["broke"] += 1
            if row.get("status") != "recorded":
                counts[f"unscorable:{row.get('status')}"] += 1
                continue
            try:
                ent = cache.entry(row, v)
            except Exception as ex:  # loud-ok: counted by name in the summary; one bad path never hides the others
                counts[f"unscorable:{type(ex).__name__}"] += 1
                continue
            if ent["status"] != "filled":
                counts[f"{ent['status']}:{ent['reason']}"] += 1
                continue
            cands.append((row, ent))
        # THE SLOTS, in event order. first_to_break: (minute, rank) - the live tick takes the names that broke in a
        # minute in list-rank order, and a name it could not seat is judged again in every later minute. `held` is
        # the minute of the name's FIRST break when it was held at least once (None = never held).
        ftb = v.slot_order == "first_to_break"
        heap: list = []
        for n, (row, ent) in enumerate(cands):
            heapq.heappush(heap, ((int(ent["fill_minute"]) if ftb else 0, _rank(row, v), row["ticker"]), n, row, ent, None))
        while heap:
            (minute, _rk, _t), n, row, ent, held = heapq.heappop(heap)
            now = (e, minute)
            open_slots[:] = [s for s in open_slots if not s[1] < now]
            if any(s[0] == row["ticker"] for s in open_slots):
                counts["skipped:already_held"] += 1
                continue
            share = position_share(ent["width_pct"], v)
            no_slot = v.max_slots is not None and len(open_slots) >= int(v.max_slots)
            no_funds = (not no_slot and v.max_exposure is not None       # 1e-9: five 20% positions are exactly 100%
                        and sum(s[2] for s in open_slots) + share > float(v.max_exposure) + 1e-9)
            if no_slot or no_funds:
                # HELD - for a slot or for funds, ONE path. A position that ends later TODAY at a known minute (a
                # breakout-day stop-out) frees both, and can still seat it: the first bar through the level strictly
                # after that minute (judged again there, at that bar's own stop width). Nothing ends today = missed.
                frees = [s[1][1] for s in open_slots if s[1][0] == e and s[1][1] < _LAST_MINUTE]
                again = cache.entry(row, v, max(minute, min(frees)) + 1) if (ftb and frees) else None
                if again is not None and again["status"] == "filled":
                    heapq.heappush(heap, ((int(again["fill_minute"]), _rank(row, v), row["ticker"]), n, row, again,
                                          minute if held is None else held))
                    continue
                counts["missed_by_slots" if no_slot else "missed_by_funds"] += 1
                if again is not None and again["status"] == "abstain":
                    counts[f"held_then_abstain:{again['reason']}"] += 1    # live: a terminal skip at the seat attempt
                continue
            path = cache.path(row)
            res = cache.exit(row, ent, v)
            mature = cb.is_mature(res["status"], len(path.fwd), HORIZON)
            open_slots.append((row["ticker"], release_moment(res, path, e, mature), share))
            if held is not None:
                counts["seated_after_hold"] += 1
            r = float(res["realized_r"])
            trades.append({"ticker": row["ticker"], "scan_date": row["scan_date"], "break_date": e,
                           "rank": row.get(RANK_COLS[v.ranking]), "fill": ent["fill"], "stop": ent["stop"],
                           "fill_minute": ent["fill_minute"], "held_from_minute": held,
                           "width_pct": ent["width_pct"], "status": res["status"],
                           "sessions_held": int(res["sessions_held"]), "mature": bool(mature), "r": r,
                           "r_sized": r * sized_factor(ent["width_pct"], v)})

    def _summary(self, v: Variant) -> dict:
        trades, counts = self._trades[v.key], self._counts[v.key]
        settled = [t for t in trades if t["mature"]]
        marks = [t for t in trades if not t["mature"]]
        rs = [t["r"] for t in settled]
        n = len(rs)
        return {"key": v.key, "label": v.label, "note": v.note, "trades": n, "open": len(marks),
                "r_per_trade": (sum(rs) / n) if n else None, "total_r": sum(rs),
                "win_rate": (sum(1 for x in rs if x > 0) / n) if n else None,
                "big_winners": sum(1 for x in rs if x >= BIG_WINNER_R), "best_r": max(rs) if rs else None,
                "total_r_sized": sum(t["r_sized"] for t in settled), "open_mark_r": sum(t["r"] for t in marks),
                "missed_by_slots": counts["missed_by_slots"], "missed_by_funds": counts["missed_by_funds"],
                "seated_after_hold": counts["seated_after_hold"],
                "closed_at_horizon": sum(1 for t in settled if t["status"] == "censored"),
                "counts": dict(counts), "trade_rows": list(trades)}

    def result(self) -> dict:
        ds = self.days
        return {"n_days": len(ds), "first_day": ds[0] if ds else None, "last_day": ds[-1] if ds else None,
                "rows": self.rows, "status": dict(self.status), "horizon": HORIZON, "big_winner_r": BIG_WINNER_R,
                "variants": [self._summary(v) for v in self.variants]}


def score(rows: list, variants: tuple = REGISTRY) -> dict:
    """Every variant on the same recorded days. `rows` = `mi_breakout_variant_path` rows (dicts), any order."""
    days: dict = defaultdict(list)
    for r in rows:
        days[r["break_date"]].append(r)
    book = Book(variants)
    for e in sorted(days):
        book.add_day(e, days[e])
    return book.result()


async def score_recorded_days(since: date, until: date, variants: tuple = REGISTRY, *, off_loop: bool = False) -> dict:
    """The ONE read-and-score loop (the weekly review and `scripts/breakout_variant_scores.py`): the recorded
    breakout days in [since, until], oldest first, one day's minute bars in memory at a time. READ-ONLY - the only
    I/O in this module, and its `db` import is inside the call so importing the scorer still binds none.
    `off_loop` runs each day's scoring in a worker thread (the review shares its event loop with live jobs)."""
    import asyncio
    from agents.market_intelligence import db
    book = Book(variants)
    for d in await db.bvp_get_break_dates(since, until):
        rows = await db.bvp_get_paths(d, d)
        if off_loop:
            await asyncio.to_thread(book.add_day, d, rows)
        else:
            book.add_day(d, rows)
    return book.result()


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 4. The table (monospace; the script prints it, the weekly review folds it)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _r(x, w: int = 7) -> str:
    return f"{'-':>{w}}" if x is None else f"{x:>+{w}.2f}"


def format_table(result: dict, *, label_width: int = 30, compact: bool = False) -> list:
    """Fixed-width lines, one per variant. Full: label, settled trades, R per trade, total R, total R after the
    position cap, win rate, big winners, still open, breaks missed for funds (`max_exposure`). `compact` (the weekly review, phone width): the variant's key,
    trades, R per trade, total R, total R after the cap."""
    if compact:
        w = max([len(s["key"]) for s in result["variants"]] + [7])
        lines = [f"{'variant':<{w}} {'n':>3} {'R/tr':>6} {'totR':>6} {'capR':>6}"]
        for s in result["variants"]:
            lines.append(f"{s['key']:<{w}} {s['trades']:>3} {_r(s['r_per_trade'], 6)} {_r(s['total_r'], 6)} "
                         f"{_r(s['total_r_sized'], 6)}")
        return lines
    lines = [f"{'variant':<{label_width}} {'trades':>6} {'R/trade':>7} {'total R':>7} {'cap R':>7} {'win':>4} "
             f"{'big':>3} {'open':>4} {'no $':>4}"]
    for s in result["variants"]:
        win = "-" if s["win_rate"] is None else f"{100 * s['win_rate']:.0f}%"
        lines.append(f"{s['label'][:label_width]:<{label_width}} {s['trades']:>6} {_r(s['r_per_trade'])} "
                     f"{_r(s['total_r'])} {_r(s['total_r_sized'])} {win:>4} {s['big_winners']:>3} {s['open']:>4} "
                     f"{s['missed_by_funds']:>4}")
    return lines


def with_slippage(v: Variant, slippage: float) -> Variant:
    return replace(v, slippage=float(slippage))
