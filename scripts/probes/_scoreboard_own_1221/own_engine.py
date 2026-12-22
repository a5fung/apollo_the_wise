"""OWN-BUYS frame: what Apollo's breakout v1 PAPER lane does TODAY (breakout_v1.5-narrow), replayed on minute bars.

PURE: no file is read here except the live source text of `order_manager.py` (one function is ast-extracted, as the
11-01 replay does). `era_a_wide` is imported FIRST: it wraps open() so nothing under apollo_data/cb702/ can be read.

WHAT IS CALLED (live code, never copied):
  breakout_v1_entry.evaluate              ORH5 / level = max(ORH5, list level) / day-low stop / the 1 ADR20 width abstain
  breakout_v1_entry.break_this_minute     a slot only in a minute where one of the last 2 COMPLETED bars traded THROUGH the level
  breakout_v1_entry.narrow_of             paper buys narrow rows only
  breakout_v1_entry.width_at_expected_fill  the width at the fill this order would get (its `alpaca.get_latest_trade` is
                                          answered here with the last completed bar's close: `width_reason`)
  breakout_v1_entry._terminal_reason      why a resting buy dies (15:55 / abstain), called with a narrow list row
  breakout_v1_entry.stop_at_fill_decision one minute after the fill: sell all / lower the stop / keep
  breakout_v1_entry.stop_from_low, STOP_EPS, FIRST_MINUTE, EOD_MINUTE, OR_MINUTES, BREAK_LOOKBACK_MINUTES
  order_manager.stop_limit_buy_price      ast-extracted by the 11-01 replay (`VR.stop_limit_buy_price`)
  breakout_pp_rules.day0_facts            the breakout day after the fill (stop, +2R third, peak)
  v1_replay.exit_one                      the pp exit stepper on the LIVE decision functions, asserted equal event for event
                                          to the definition `consolidation_breakout_pp.walk_pp_arms` (arm pp) on every trade
  v1_replay.r_at_cost                     R with a per-share cost on the entry and on every exit leg, twice: over fill - stop
                                          (`r`) and over the risk the lane SIZED on, level - placed stop (`rs`)
WHAT IS COPIED (nested inside `order_manager.submit_entry`, not callable; pinned to the source text by the tests):
  `pick_entry`        _pick_entry's trade-only branch: latest trade > level -> a limit buy at round(latest x 1.002, 2)
  `chase_cap_reason`  _chase_cap_reason: (limit - stop) <= 1.5 x (level - stop), else no order
WHAT IS RE-IMPLEMENTED (broker I/O; every item is on the approximation list in the walk's header):
  the fill of a stop-limit / limit on minute bars, cancel + re-place, the open count, the same-ticker guard, the 5 slots.

THE TICK ORDER (`run_breakout_v1_entry_tick`): at minute m the job has the bars through m-1. PASS 1, every list name in
list order: a filled row gets its stop-at-the-fill check (once, at fill minute + 1); a resting buy is cancelled / re-priced;
a name with no row is judged (wait / abstain = terminal / no break / BROKE). PASS 2: the names that broke, in list-rank
order, take the free slots (free = slots - open count AFTER pass 1, so a cancel this minute frees its slot this minute for
every rank); with none free the name is HELD and judged again next minute. Then bar m prints and resting buys are checked
for a fill. One row per ticker per day (the funnel's duplicate check): any terminal answer ends the name's day.
"""
from __future__ import annotations

import math
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "_scoreboard_wide_1221"))
import era_a_wide as X  # noqa: E402  FIRST: refuses every open() under apollo_data/cb702/

REPO = X.REPO
VR = sys.modules.get("_bv1_replay_1101") or X._load(
    os.path.join(REPO, "scripts", "probes", "_breakout_v1_replay_1101", "v1_replay.py"), "_bv1_replay_1101")
bve, ppr, cb, cpp = VR.bve, VR.ppr, VR.cb, VR.cpp
stop_limit_buy_price = VR.stop_limit_buy_price

N = bve.N_SESSION_MINUTES            # 390
OR = bve.OR_MINUTES                  # 5
FIRST = bve.FIRST_MINUTE             # the 09:35 tick
EOD = bve.EOD_MINUTE                 # the 15:55 tick: unfilled buys cancelled, nothing new
HALF_DAY_CLOSE = 210                 # 13:00 ET on an early-close session (runner.H60_EARLY_CUT)
CHASE_CAP = 1.5                      # order_manager.CHASE_RISK_INFLATION_CAP's default (copy; test-pinned)
FALLBACK_X = 1.002                   # the #500 fallback limit = latest trade x 1.002 (copy; test-pinned)
SLOTS = VR.CAP_SLOTS                 # constants.MAX_CONCURRENT_LIVE_POSITIONS = 5
COST_CENTS = (0.0, 2.0)              # per share on the RAW price, paid on the entry and on every exit leg
HORIZON = VR.HORIZON                 # 120 sessions
EOD_REASON = f"{bve.WINDOW_BREAKOUT_UNFILLED_EOD}: unfilled at 15:55 ET"
HALF_REASON = f"{bve.WINDOW_BREAKOUT_UNFILLED_EOD}: unfilled at the 13:00 close (half day: the broker's DAY order expired)"
BLOCK_TICKER = "block:ticker_open_position"
_NARROW_ROW = {"narrow": {"pass": True}}
_NOT_NARROW_ROW = {"narrow": {"pass": False}}


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 1. The three order questions
# ═══════════════════════════════════════════════════════════════════════════════════════════════
class _Latest:
    """Answers `alpaca.get_latest_trade` inside `breakout_v1_entry.width_at_expected_fill` with the replay's latest
    trade (the last completed bar's close). Nothing else of the broker client is reachable through it."""
    price = None

    async def get_latest_trade(self, _ticker):
        return {"price": self.price}


_LATEST = _Latest()


def _drive(coro):
    try:
        coro.send(None)
    except StopIteration as e:
        return e.value
    coro.close()
    raise RuntimeError("the live coroutine suspended: it reached real I/O")


def reason_key(reason):
    """'setup:stop_too_wide: level ...' -> 'setup:stop_too_wide' (the reason without its numbers)."""
    if reason is None:
        return None
    f = str(reason).split(":")
    return ":".join(x.strip() for x in f[:2]) if len(f) > 1 else f[0].strip()


def width_reason(level: float, stop: float, adr20, latest: float):
    """`breakout_v1_entry.width_at_expected_fill` itself, with latest trade = `latest`. -> the skip reason or None."""
    prev = bve.alpaca
    _LATEST.price = float(latest)
    bve.alpaca = _LATEST
    try:
        return _drive(bve.width_at_expected_fill("REPLAY", float(level), float(stop), adr20))
    finally:
        bve.alpaca = prev


def pick_entry(level: float, latest: float) -> tuple:
    """COPY of `order_manager.submit_entry._pick_entry` (the trade-only branch; `entry_ask_aware` is OFF by default)."""
    if latest and float(latest) > float(level):
        return "limit", round(float(latest) * FALLBACK_X, 2)
    return "stop_limit", None


def chase_cap_reason(level: float, stop: float, fallback_limit: float):
    """COPY of `order_manager.submit_entry._chase_cap_reason`."""
    planned = float(level) - float(stop)
    actual = float(fallback_limit) - float(stop)
    if planned > 0 and actual <= CHASE_CAP * planned:
        return None
    return (f"setup:chase_cap_exceeded: limit ${fallback_limit:.2f} risk ${actual:.2f}/sh vs planned ${planned:.2f}/sh "
            f"(cap {CHASE_CAP:.2f}x, level ${float(level):.2f})")


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 2. One list name on one day
# ═══════════════════════════════════════════════════════════════════════════════════════════════
TRACE_KEYS = ("outcome", "reason", "level", "orh5", "orl5", "break_m", "break_tick", "break_lookback", "seat_m",
              "seat_break_m", "hold_first_m", "holds", "order_kind", "reprices", "cancel_m", "fill", "fill_minute", "placed_stop",
              "stop", "stop_check", "sold_px", "fill_bar_low", "adverse_stop", "missed_slot", "end_m")
SOLD_OUTCOMES = ("sold_after_fill", "stopped_in_fill_minute", "filled_degenerate")     # one exit leg, never `exit_one`


class NameDay:
    """One list name's breakout day. `mins_all` = {minute 0..389: {open, high, low, close, volume}} (the whole
    session; only bars through the last completed minute are ever shown to a decision).

    outcome (terminal for the day):
      abstain            `evaluate` abstained before any order (no opening range / zero range / stop too wide at the level)
      skipped_at_seat    broke with a slot free, the width at the expected fill failed (the funnel's skipped row)
      chase_capped       broke with a slot free, the #500 limit would risk > 1.5x planned (no order)
      blocked_ticker     broke with a slot free, the same ticker is still held from an earlier day
      cancelled          an order rested and was cancelled (15:55 / the close / too wide on a new low / the re-price's
                         width or chase cap)
      filled
      sold_after_fill    the width at the true low failed: everything sold one minute after the fill
      stopped_in_fill_minute  the stop leg fired inside the fill minute, and the bar proves it came AFTER the fill
      filled_degenerate  a #500 limit filled at or UNDER its own placed stop: the stop leg fires at once, sold at the fill
      original_only_break  a NOT-narrow name broke: no order
      missed_by_slots    broke, held for a slot at least once, never seated, nothing else ended its day
      never_placed       no break was ever read by a tick
    `missed_slot` (beside the outcome) = the LIVE missed-by-slots reading (`_no_order_ever`): held for a slot at least once
    and no order ever placed, however the day ended (missed_by_slots, abstain, skipped_at_seat, chase_capped, blocked)."""

    def __init__(self, ticker, mins_all: dict, *, list_level: float, adr20, vol_bar: float, list_rank=None,
                 narrow: bool = True, close_minute: int = N, fast: bool = True):
        self.ticker, self.list_rank = ticker, list_rank
        self.list_level, self.adr20, self.vol_bar = float(list_level), adr20, float(vol_bar)
        self.close_minute = int(close_minute)
        self.mins_all = mins_all if close_minute >= N else {m: b for m, b in mins_all.items() if m < close_minute}
        self.lrow = _NARROW_ROW if narrow else _NOT_NARROW_ROW
        self.fast = bool(fast)
        self.mins: dict = {}
        self._seen = -1
        self._last = None
        self._low = math.inf
        self.st = None
        self.state = "idle"                  # idle | resting | filled | done
        self.order = None
        self.pos = None
        self.checked = False
        self.free = None                     # (free_date, free_minute, at_open) once the position's end is known
        self.exit = None
        self.log: list = []
        self.tr = dict.fromkeys(TRACE_KEYS)
        self.tr.update(holds=0, reprices=0, adverse_stop=False, missed_slot=False, break_lookback=False)

    # ── what a tick can see ──
    def see(self, m: int) -> bool:
        """The bars through minute m-1 become visible. -> True when a newly visible bar set a new day low."""
        new_low = False
        for k in range(self._seen + 1, m):
            b = self.mins_all.get(k)
            if b is not None:
                self.mins[k] = b
                self._last = k
                if float(b["low"]) < self._low:
                    self._low = float(b["low"])
                    new_low = True
        self._seen = max(self._seen, m - 1)
        return new_low

    def _evaluate(self, m: int) -> dict:
        self.st = bve.evaluate(self.mins, list_level=self.list_level, adr20=self.adr20, vol_bar=self.vol_bar,
                               last_completed=m - 1)
        return self.st

    def _end(self, outcome: str, reason, m: int, **kw) -> None:
        self.state = "done"
        self.tr.update(outcome=outcome, reason=reason, end_m=m, **kw)
        self.log.append((m, "tick", outcome, reason_key(reason)))

    # ── PASS 1 ──
    def pass1(self, m: int, eod_tick: int):
        """-> (st, brk) when the name broke this minute in a state that permits a buy (it goes to the slots), else None."""
        if self.state in ("done", "sold"):
            return None
        if self.state == "filled":
            if not self.checked and m >= self.pos["fill_minute"] + 1:
                self.check_stop_at_fill(m)
            return None
        new_low = self.see(m)
        if self.state == "resting":
            self._manage(m, new_low, eod_tick)
            return None
        if m >= eod_tick:
            return None                                          # 15:55: a name with no row is `never_placed`
        st = self.st
        if not self.fast or st is None or st["status"] == "wait" or new_low:
            st = self._evaluate(m)
        if st["status"] == "wait":
            return None
        if st["status"] == "abstain":
            self.tr.update(level=st["level"], orh5=st["orh5"], orl5=st["orl5"])
            self._end("abstain", st["reason"], m)
            return None
        level = st["level"]
        if self.tr["level"] is None:
            self.tr.update(level=level, orh5=st["orh5"], orl5=st["orl5"])
        if self.fast:
            # the live test needs a completed bar m-1 or m-2 (never an opening-range minute) with its high THROUGH the
            # level; without one `break_this_minute` is None, so it is not called (pinned equal to the slow path by fuzz)
            mins = self.mins
            if not any(k >= OR and k in mins and float(mins[k]["high"]) > level for k in (m - 1, m - 2)):
                return None
            st = self._evaluate(m)
        brk = bve.break_this_minute(self.mins, level=level, vol_bar=self.vol_bar, last_completed=m - 1)
        if brk is None:
            return None
        if self.tr["break_m"] is None:
            self.tr.update(break_m=brk["minute"], break_tick=m, break_lookback=bool(brk.get("lookback")))
            self.log.append((m, "tick", "break", brk["minute"]))
        if not bve.narrow_of(self.lrow)["ok"]:
            self._end("original_only_break", "not_narrow", m)
            return None
        return st, brk

    def hold(self, m: int) -> None:
        if self.tr["hold_first_m"] is None:
            self.tr["hold_first_m"] = m
        self.tr["holds"] += 1
        self.log.append((m, "tick", "hold", None))

    def block_ticker(self, m: int) -> None:
        self._end("blocked_ticker", BLOCK_TICKER, m)

    def _new_order(self, level: float, stop: float, m: int):
        """The funnel's spec + `submit_entry`: width at the expected fill, then the order type, then the chase cap.
        -> (order | None, why). `why` = ('width' | 'chase', reason) when no order goes out."""
        latest = float(self.mins[self._last]["close"])
        wide = width_reason(level, stop, self.adr20, latest)
        if wide:
            return None, ("width", wide)
        kind, lim = pick_entry(level, latest)
        if kind == "limit":
            cap = chase_cap_reason(level, stop, lim)
            if cap:
                return None, ("chase", cap)
            return {"kind": "limit", "level": level, "limit": lim, "stop": stop, "triggered": True, "placed_m": m}, None
        return {"kind": "stop_limit", "level": level, "limit": float(stop_limit_buy_price(level)), "stop": stop,
                "triggered": False, "placed_m": m}, None

    def seat(self, m: int, st: dict, brk: dict) -> bool:
        """PASS 2 with a slot free. -> True when an order went out (the slot is taken)."""
        level, stop = float(st["level"]), float(st["stop"])
        order, why = self._new_order(level, stop, m)
        if order is None:
            self._end("skipped_at_seat" if why[0] == "width" else "chase_capped", why[1], m)
            return False
        self.order, self.state = order, "resting"
        self.tr.update(seat_m=m, seat_break_m=brk["minute"], order_kind=order["kind"], placed_stop=stop)
        self.log.append((m, "tick", "order", (order["kind"], order["limit"], order["stop"])))
        return True

    def _manage(self, m: int, new_low: bool, eod_tick: int) -> None:
        st = self.st
        if not self.fast or new_low:
            st = self._evaluate(m)
        reason = bve._terminal_reason(st, EOD if m >= eod_tick else m, self.lrow)
        if reason is not None:
            self._end("cancelled", reason, m, cancel_m=m)
            return
        if st["status"] == "ok" and float(st["stop"]) < self.order["stop"] - bve.STOP_EPS:
            # `_manage` -> `_replace`: cancel, then the same width + order-type + chase-cap decision at this minute
            order, why = self._new_order(self.order["level"], float(st["stop"]), m)
            if order is None:
                self._end("cancelled", why[1], m, cancel_m=m)
                return
            self.order = order
            self.tr["reprices"] += 1
            self.log.append((m, "tick", "reprice", (order["kind"], order["limit"], order["stop"])))

    def expire(self, m: int) -> None:
        """The session ended with the buy still resting (a half day: the live job has no tick at the 13:00 close)."""
        if self.state == "resting":
            self._end("cancelled", HALF_REASON if self.close_minute < N else EOD_REASON, m, cancel_m=m)

    # ── bar m prints ──
    def bar(self, m: int) -> bool:
        """Is the resting buy filled in bar m? Stop-limit: triggers on a high at the level; fills at the level when
        the bar opened at or under it, at the open when it opened between the level and the limit, at the limit when
        the low came back to it, else rests as a limit. Limit (the #500 fallback): at the open when the bar opens at
        or under it, else at the limit when the low reaches it.
        `low_after_fill` = the bar's low is KNOWN to come at or after the fill: a fill at the open (the whole bar follows),
        or at a limit the price fell to from above (any lower print follows). Only a stop-limit that opened UNDER its level
        leaves the order of the low and the fill unknown: `adverse_stop` marks those whose low is at or under the stop."""
        if self.state != "resting":
            return False
        b = self.mins_all.get(m)
        if b is None:
            return False
        o, h, l = float(b["open"]), float(b["high"]), float(b["low"])
        od, fill, low_after_fill = self.order, None, True
        if od["kind"] == "stop_limit" and not od["triggered"]:
            if h >= od["level"]:
                od["triggered"] = True
                if o <= od["level"]:
                    fill = od["level"]
                    low_after_fill = o == od["level"]
                elif o <= od["limit"]:
                    fill = o
                elif l <= od["limit"]:
                    fill = od["limit"]
        elif o <= od["limit"]:
            fill = o
        elif l <= od["limit"]:
            fill = od["limit"]
        if fill is None:
            return False
        self.state = "filled"
        self.pos = {"fill": float(fill), "fill_minute": m, "placed_stop": od["stop"], "stop": od["stop"],
                    "planned": float(od["level"]) - float(od["stop"]), "bar_low": l, "low_after_fill": low_after_fill}
        self.tr.update(outcome="filled", fill=float(fill), fill_minute=m, placed_stop=od["stop"], stop=od["stop"],
                       order_kind=od["kind"], fill_bar_low=l, adverse_stop=bool(l <= od["stop"] and not low_after_fill), end_m=m)
        self.log.append((m, "bar", "fill", float(fill)))
        return True

    # ── one minute after the fill ──
    def _gone(self, outcome: str, reason: str, px: float, gone_minute: int, m: int) -> None:
        """The whole position left at `px` in minute `gone_minute`; its slot is free for ticks after that minute."""
        self.state = "sold"
        self.pos["gone_minute"] = gone_minute
        self.tr.update(outcome=outcome, reason=reason, sold_px=float(px))
        self.log.append((m, "tick", outcome, None))

    def check_stop_at_fill(self, m: int) -> None:
        p = self.pos
        fm = p["fill_minute"]
        self.checked = True
        # 1. The broker's stop leg first: live, a stop that already fired leaves the step nothing to sell or lower
        #    (`_lower_stop_after_fill` -> 'stopped_before_check').
        if p["fill"] <= p["placed_stop"]:                    # the leg rests at / above the market: it fires at once
            self.tr["stop_check"] = "stopped_before_check"
            self._gone("filled_degenerate", "fill_at_or_under_placed_stop", p["fill"], fm, m)
            return
        if p["low_after_fill"] and p["bar_low"] <= p["placed_stop"]:
            self.tr["stop_check"] = "stopped_before_check"
            self._gone("stopped_in_fill_minute", "stop_hit_after_the_fill_in_its_minute", p["placed_stop"], fm, m)
            return
        # 2. The live decision.
        true_low = min(min(float(b["low"]) for k, b in self.mins_all.items() if k <= fm), p["fill"])
        dec = bve.stop_at_fill_decision(fill=p["fill"], true_low=true_low, adr20=self.adr20, placed_stop=p["placed_stop"])
        self.tr["stop_check"] = dec["action"]
        if dec["action"] == "sell_all":
            later = sorted(k for k in self.mins_all if k >= m)
            px = float(self.mins_all[later[0]]["open"]) if later else float(self.mins_all[max(self.mins_all)]["close"])
            self._gone("sold_after_fill", dec["reason"], px, m, m)
            return
        if dec["action"] == "lower":
            p["stop"] = float(dec["new_stop"])
        self.tr["stop"] = p["stop"]
        assert p["stop"] <= p["placed_stop"] < p["fill"], self.ticker      # a stop is only ever lowered
        self.log.append((m, "tick", "stop_check", (dec["action"], p["stop"])))

    def finish(self) -> None:
        if self.state == "idle":
            self.tr.update(outcome="missed_by_slots" if self.tr["holds"] else "never_placed",
                           reason="slots_full" if self.tr["holds"] else None)
            self.state = "done"
        self.tr["missed_slot"] = bool(self.tr["holds"] and self.tr["seat_m"] is None)

    @property
    def had_slot(self) -> bool:
        return self.tr["seat_m"] is not None


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 3. The book: one chronological loop per day
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def held_at(p: dict, day: str, m: int) -> bool:
    """Does a position still hold shares at tick m of `day`? A day-0 exit in minute x frees it for ticks after x; a
    daily-bar exit (no minute) holds to the end of its day; a trail sale at the open is gone before the first tick."""
    if p["free_date"] > day:
        return True
    if p["free_date"] < day or p.get("at_open"):
        return False
    return p["free_minute"] is None or p["free_minute"] >= m


def rank_key(nd: NameDay) -> tuple:
    return (nd.list_rank is None, nd.list_rank or 0, nd.ticker)


def run_day(day: str, names: list, *, slots, carried: list, exit_fn=None, close_minute: int = N) -> list:
    """ONE session of the paper book, minute by minute. `names` = today's NameDay objects (narrow list names);
    `carried` = positions still open from earlier days [{ticker, free_date, free_minute, at_open}]; `slots` = the cap
    (None = no slot limit: every name on its own, the same-ticker guard still on). `exit_fn(nd) -> {free_date,
    free_minute, at_open, ...}` is called once per fill, at the stop check, and says when the last share leaves
    (None = the position is held past today). -> the positions open after today (the new `carried`)."""
    names = sorted(names, key=rank_key)
    eod_tick = EOD if close_minute >= N else close_minute            # no cancel tick before a half day's close
    last_tick = EOD if close_minute >= N else close_minute - 1
    carried = [p for p in carried if held_at(p, day, FIRST)]
    live: list = []                                                  # today's names holding a slot (resting / filled)

    def settle(nd: NameDay, m: int) -> None:
        """A fill's stop check has run: fix when its slot frees."""
        if nd.state == "sold":
            nd.free = {"ticker": nd.ticker, "free_date": day, "free_minute": nd.pos["gone_minute"], "at_open": False}
            if exit_fn is not None:
                nd.exit = exit_fn(nd)
        else:
            nd.exit = exit_fn(nd) if exit_fn is not None else None
            e = nd.exit or {}
            nd.free = {"ticker": nd.ticker, "free_date": e.get("free_date") or "9999-12-31",
                       "free_minute": e.get("free_minute"), "at_open": bool(e.get("at_open"))}

    def open_count(m: int) -> int:
        n = sum(1 for p in carried if held_at(p, day, m))
        for nd in live:
            if nd.state == "resting" or (nd.state in ("filled", "sold") and (nd.free is None or held_at(nd.free, day, m))):
                n += 1
        return n

    for m in range(FIRST, last_tick + 1):
        eligible = []
        for nd in names:
            was = nd.checked
            got = nd.pass1(m, eod_tick)
            if nd.checked and not was:
                settle(nd, m)
            if got is not None:
                eligible.append((nd, got[0], got[1]))
        if eligible:
            free = None if slots is None else slots - open_count(m)
            for nd, st, brk in eligible:
                if free is not None and free <= 0:
                    nd.hold(m)
                    continue
                if any(p["ticker"] == nd.ticker and held_at(p, day, m) for p in carried):
                    nd.block_ticker(m)                               # the funnel's step 1b: a skipped row, no slot used
                    continue
                if nd.seat(m, st, brk):
                    live.append(nd)
                    if free is not None:
                        free -= 1
        if m < close_minute:
            for nd in live:
                if nd.state == "resting":
                    nd.bar(m)
    for nd in names:
        nd.expire(close_minute if close_minute < N else EOD)
        if nd.state == "filled" and not nd.checked:                  # filled in the session's last bar: the next tick's check
            nd.check_stop_at_fill(nd.pos["fill_minute"] + 1)
            settle(nd, nd.pos["fill_minute"] + 1)
        nd.finish()
    return carried + [nd.free for nd in live if nd.free is not None and nd.free["free_date"] > day]


def simulate_entry_today(minutes: dict, list_level: float, adr20, vol_bar: float, *, close_minute: int = N,
                         fast: bool = True, narrow: bool = True) -> dict:
    """What the paper lane does today with ONE list name on its breakout day, on its own (a slot is always free)."""
    nd = NameDay("X", minutes, list_level=list_level, adr20=adr20, vol_bar=vol_bar, list_rank=1, narrow=narrow,
                 close_minute=close_minute, fast=fast)
    run_day("0000-00-00", [nd], slots=None, carried=[], close_minute=close_minute)
    return dict(nd.tr, log=nd.log)


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 4. The exit (pp) and R on the raw price
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def day0_of(nd: NameDay) -> dict:
    p = nd.pos
    return ppr.day0_facts([(m, b["open"], b["high"], b["low"]) for m, b in sorted(nd.mins_all.items())],
                          fill=p["fill"], stop=p["stop"], fill_minute=p["fill_minute"])


def exit_trade(nd: NameDay, *, closes_before, fwd, raw_factor: float, with_r: bool = True) -> dict:
    """The pp exit of ONE filled name-day and its R at 0 and 2 cents a share on the RAW price (raw = adjusted x
    `raw_factor`, so a cent is 0.01 / raw_factor on the adjusted scale). `closes_before[-1]` = E's close; `fwd` = the
    sessions after E (cb.DailyBars). -> {status, events, sessions_held, day0, exit_kind, free_j (the session index its
    last share leaves: 0 = E), free_minute, at_open, mature, r: {0: , 2: }, rs: {0: , 2: }}.
      r   P&L per share / (fill - the stop in force after the check). None when the fill was at or under its stop.
      rs  P&L per share / (level - placed stop) = in units of the risk the lane SIZED the order on (`size_breakout`): a
          fill far from the level neither shrinks nor grows the unit. (Dollars also need the 20% notional cap: the
          account's return is rs x min(2%, 20% x planned / level).)
    A position gone within a minute of the fill (SOLD_OUTCOMES) is one leg at its price against the PLACED stop's risk.
    `with_r=False` (the count-only walk): only when the slot frees is returned (`exit_one` computes its own R in memory;
    it is dropped here with the events, status and session count)."""
    p = nd.pos
    fill = p["fill"]
    if nd.tr["outcome"] in SOLD_OUTCOMES:
        stop = p["placed_stop"]
        out = {"status": nd.tr["outcome"], "events": [(0, nd.tr["outcome"], nd.tr["sold_px"], 1.0)], "sessions_held": 0,
               "day0": None, "exit_kind": nd.tr["outcome"], "free_j": 0, "free_minute": p["gone_minute"], "at_open": False,
               "mature": True}
    else:
        stop = p["stop"]
        day0 = day0_of(nd)
        res = VR.exit_one(fill=fill, stop=stop, day0=day0, closes_before=closes_before, fwd=fwd, adr20=nd.adr20,
                          horizon=HORIZON)
        events = res["events"]
        kind = events[-1][1] if events else None
        if res["status"] == "stopped_day0":
            free_j, free_minute = 0, day0.get("exit_minute")
        elif res["status"] == "degraded":
            free_j, free_minute = len(fwd), None
        else:
            free_j, free_minute = int(res["sessions_held"]), None
        out = {"status": res["status"], "events": events, "sessions_held": int(res["sessions_held"]), "day0": day0,
               "exit_kind": kind, "free_j": free_j, "free_minute": free_minute, "at_open": kind == "trail",
               "mature": bool(cb.is_mature(res["status"], len(fwd)))}
    if not with_r:
        return {"free_j": out["free_j"], "free_minute": out["free_minute"], "at_open": out["at_open"]}
    adj = {int(cc): cc / 100.0 / float(raw_factor) for cc in COST_CENTS}
    out["r"] = {cc: (VR.r_at_cost(out["events"], fill, stop, c) if stop < fill else None) for cc, c in adj.items()}
    out["rs"] = {cc: VR.r_at_cost(out["events"], fill, fill - p["planned"], c) for cc, c in adj.items()}
    out["risk_stop"] = stop
    return out


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 5. Minute bars against the daily bar: the split rescale
# ═══════════════════════════════════════════════════════════════════════════════════════════════
_SPLIT_PARTS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30, 35, 40, 50, 60, 75, 100)
CLEAN_RATIOS = sorted({a / b for a in _SPLIT_PARTS for b in _SPLIT_PARTS if a != b and not 1 / 1.2 < a / b < 1.2})
# exact ratios outside that table, each seen on this population with the day's high, low, open AND volume agreeing on it
# (30 name-days: OPTT 1:6.6, ENLV 1:16, ABTS 1:22, GOVX 1:24, EVFM 1:1500). A closed list, not "any ratio both ends agree on":
# a narrow day of ANOTHER company under the same ticker would pass that.
EXTRA_RATIOS = (1 / 6.6, 1 / 16, 1 / 22, 1 / 24, 1 / 1500)
PRICE_DECIMALS = 4                              # the finest tick either store carries on these names (sub-penny prints)
MISMATCH_MAX = cb.MINUTE_DAILY_MISMATCH_MAX     # 1%


def split_factor(min_high: float, min_low: float, day_high: float, day_low: float):
    """The minute store and the daily store were adjusted for splits on different dates. -> (factor, state):
    (1.0, 'ok') when the minute day's high and low are within 1% of the daily bar's; (r, 'rescaled') when ONE clean
    split ratio r (a/b from the usual split terms, at least 1.2x either way, or one of EXTRA_RATIOS) brings BOTH within 1% (minute price x r =
    daily price); (None, 'minute_daily_mismatch') otherwise."""
    def ok(r: float) -> bool:
        return (abs(min_high * r - day_high) / day_high <= MISMATCH_MAX
                and abs(min_low * r - day_low) / day_low <= MISMATCH_MAX)
    if ok(1.0):
        return 1.0, "ok"
    if min_high > 0 and min_low > 0:
        want = 0.5 * (day_high / min_high + day_low / min_low)
        for r in sorted(CLEAN_RATIOS + list(EXTRA_RATIOS), key=lambda x: abs(x - want))[:3]:
            if ok(r):
                return r, "rescaled"
    return None, "minute_daily_mismatch"


def rescale(mins: dict, r: float) -> dict:
    """Minute prices x r on the stores' own tick (4 decimals), volume / r. The rounding matters: the live break test is
    strictly THROUGH the level, and 72.70 x 0.1 is 7.270000000000001 in floats - a touch would read as a break."""
    def px(x):
        return round(x * r, PRICE_DECIMALS)
    return {m: {"open": px(b["open"]), "high": px(b["high"]), "low": px(b["low"]), "close": px(b["close"]),
                "volume": b["volume"] / r} for m, b in mins.items()}
