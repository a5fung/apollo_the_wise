"""HTF BUY-POINT VARIANT scorer (2026-11-29) - no network, no clock, no order path; the scoring is PURE and the
one DB read is `score_recorded_flags` (read-only, its import inside the call).

Scores any number of candidate buy point / stop / exit combinations ("variants") against the SAME recorded flags
(`mi_htf_variant_path`, written by `htf_variant_recorder.py`). Owner doc: `docs/setups/htf.md` §"Buy-point
variants (no money)". The rules come from `docs/analysis/htf_inside_day_entry_prereg_2026-11-29.md` (frozen
there for a daily-bar study); what this module adds is the ORDER of events inside a day, read from minute bars.

A VARIANT IS DATA (`Variant`, one `REGISTRY` entry - adding one is a registry line, never code):
  entry   `flag_high_live`  ours, the live shadow rule: the session after a TIGHTENING / COILED / TRIGGERED night
                            whose close was not above that night's flag high trades above it AND the live 5-minute
                            scan's volume test passes that day. The order goes in AT THE TICK THE SCAN FIRST PASSES
                            (never before: until then there is no order) and buys at or under
                            `flag_detector.prepare_htf_breakout_order`'s limit.
          `flag_high`       a buy stop-limit RESTING at the flag high from the open (the same entry and limit), NO
                            volume test, parents TIGHTENING / COILED only (the plain buy stop).
          `inside_day`      Leif Soreide's early buy: a dead-volume inside day inside the flag arms a buy stop at its
                            high for 3 sessions (the prereg's Arm S, rule for rule).
          `double_inside`   the same, only when the day before the inside day was an inside day too.
          `hybrid`          his depth rule: a flag 15% deep or less takes the `flag_high_live` buy, a deeper one
                            the `inside_day` buy; the earlier fill wins, the flag-high one on a tie. The depth
                            split is the prereg's, but this is not the study's Arm H: that arm's flag-high leg was
                            Arm B (TIGHTENING / COILED parents, the day's WHOLE volume against the 20-session
                            median - known only at the close); this one is the live buy (TRIGGERED parents too,
                            the scan's volume test at its tick).
  stop    `ours`  `prepare_htf_breakout_order`'s stop: the tightest of flag low / 10-day / 20-day average within
                  8% of the flag high; an order it would reject (no stop inside 8%) is no trade. Flag-high buys only.
          `s0`    the inside day's low, never more than 8% under the fill. Inside-day buys (in `hybrid` the
                  flag-high leg keeps `ours`).
          `s5`    the lowest low of the 5 sessions ENDING ON THE SIGNAL DAY (the inside day; for a flag-high buy
                  the parent day). Less than 3% under the fill: fill x 0.95. More than 8% under: fill x 0.92.
                  Exactly 3% and exactly 8% keep the low.
          `s5b`   5% under the fill.
          `sf`    the flag's low through the signal day (that night's flag low, which stops the session before,
                  taken with the signal day's own low); more than 8% under the fill: fill x 0.92.
          `s5` / `s5b` / `sf` are the FROZEN rules of `docs/analysis/htf_inside_day_his_stop_prereg_2026-11-29.md`
          (commit be1078bc): every stop uses only bars up to the signal day, plus the fill price.
  exit    `e1`    the shipped +3R / -1R bet over 12 sessions (`flag_detector._htf_settle_from_bars`).
          `e2`    the shipped #396 management (`flag_detector._htf_management_replay`: sell 40% on day 3-5, stop to
                  breakeven, out on a close under the higher of the 10 / 20-day EMA), 120 sessions, a trade still
                  open then marked at that close.

ONE TRADE PER FLAG PER VARIANT - the first fill; a first break that cannot be traded (rejected stop, no fill
inside the limit) uses the flag up, as in the prereg.

WHICH FLAGS, AND TWO TAGS. A row the recorder marked `truncated` (the flag was already TIGHTENING / COILED before
the first night the recorder could see: the deploy night, or after more than 3 missed nights) is COUNTED and NOT
SCORED - its earlier breaks and inside days are not on record, so its "first fill" could be its second. Every
trade carries `pinned`: the stop study's buyout-pinned rule (5 or more of the flag's sessions, the day after the
pole top through the trade's own signal day, with (high - low) / close under 1%). Pinned trades STAY in every
variant's row; each summary also gives their count and the row without them (`*_ex_pinned`), which is the set the
stop study judged.

INTRADAY ORDER (what the daily studies could not see). The fill is the first minute that trades through the
order's level (for `flag_high_live`: the first minute at or after the scan's passing tick that trades at or under
the limit). From the NEXT minute on the entry day is walked bar by bar: under `e2` a minute that touches the
stop books -1R (`cb.day0_walk`); under `e1` the first of stop / +3R wins. Only a day that resolves neither goes
on to the shipped daily functions, with the entry day's bar replaced by its after-the-fill range. This REPLACES
the prereg's worst-case rule ("the entry day's low at or under the stop = -1R"): a low made BEFORE the fill no
longer stops the trade. An inside-day order is cancelled by a trade under the inside low only when that minute
comes BEFORE the fill minute (the prereg, on daily bars, let the fill stand whenever both happened).

NEVER RE-IMPLEMENTED. The order shape, both exits and the day-0 stop walk are calls into the shipped functions
named above; none of them is edited. `flag_detector`'s detection is not called at all - the flag's stage and
levels are the ones the 17:25 scan stored.

WHAT THE MODEL DOES NOT SEE (the same for every variant; stated so a number is not over-read):
  * `flag_high_live` places its order at the first 5-minute tick where the live scan's volume test passes (the
    last completed bar's close above the flag high, the day's volume so far on pace): a marketable limit buy,
    filled at a bar's open when that is at or under the limit, else at the limit when the bar trades down to it,
    else not at all (`unfilled_past_limit`). So its fill is usually ABOVE the flag high, where the live shadow
    table books the flag high itself whenever the scan fires - this is the order a real account could have had.
    The volume test is replayed from minute bars only when the recorded feed is `sip`; on any other feed minute
    volume is one venue's, so the test falls back to the prereg's daily proxy (the day's volume at or above the
    20-session median), which names no minute: the fill is then the resting buy stop's and KEEPS the hindsight
    (a trade chosen on volume known only at the close) - `volume_test` in each variant's counts says which was
    used;
  * the fill minute's own range is not walked (the low of that minute may precede the fill): the stop is checked
    from the next minute;
  * a session whose minute bars were never served (`null` in the path) is an ABSTAIN (`no_minutes`) for a flag
    whose order would have triggered or cancelled that day - never a daily-bar guess;
  * minute bars and the daily bar can disagree (one venue's minutes): a daily high through the level that no
    minute shows is `minute_daily_mismatch` and ends the flag for that entry - for an inside-day order too (the
    day's bar says it filled or was cancelled; it is never carried to a later session);
  * the flag is the detector's (3-25 sessions, our depth and trend rules), not Soreide's 3-5 week flag; a pole
    top that re-anchors is a new flag and can trade again; one order per FLAG, where the prereg kept one per
    ticker;
  * a flag that went straight from WATCH to TRIGGERED never had an open night and is not recorded; and the live
    scan also buys off a TRIGGERED night, but minute bars stop three sessions after the flag's last TIGHTENING /
    COILED night - a `flag_high_live` break later than that is a `no_minutes` abstain;
  * the stop study booked an entry-day low at or under the stop as -1R; here the entry day is ordered by minute,
    and the flags are the recorder's, so its tables are a reference, not a number to reproduce;
  * `e2` exits a gap under the stop at the stop price and starts its EMA trail only after 10 held closes (the
    shipped replay, unchanged); a trade whose path is not finished is an OPEN MARK: counted and marked, never in
    R per trade / total R.

THE LINE: reads only its own recorded table (`score_recorded_flags`), writes nothing, imports nothing from
`broker/`; no live decision path reads it.
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Optional

import numpy as np

from agents.market_intelligence import consolidation_breakout as cb
from agents.market_intelligence import flag_detector as fd

POP_STAGES = ("TIGHTENING", "COILED")                       # the prereg's population (and `flag_high`'s parents)
LIVE_PARENT_STAGES = ("TIGHTENING", "COILED", "TRIGGERED")  # the live break scan's parents
S_VALID_SESSIONS = 3               # the inside-day buy stop lives for the 3 sessions after the inside day
MAX_STOP = fd._HTF_MAX_LOSS_PCT    # 0.08: no stop wider than 8% under the fill
S5_SESSIONS = 5                    # `s5`: the 5 sessions ending on the signal day
S5_MIN_STOP = 0.03                 # a 5-session low narrower than 3% under the fill ...
S5B_STOP = 0.05                    # ... becomes fill x 0.95 (and `s5b` is that flat 5%)
STOP_EPS = 1e-9                    # the stop study's float tolerance: exactly 3% and exactly 8% keep the low
PIN_RANGE, PIN_DAYS = 0.01, 5      # buyout-pinned: >= 5 flag sessions with (high - low) / close under 1%
DEPTH_SPLIT = 0.15 + 1e-9          # 15.0% deep is shallow (the prereg's float tolerance)
E2_HORIZON = cb.EXIT_HORIZON       # 120 sessions after the entry day (= the recorder's FWD_SESSIONS, test-pinned)
SHARES = 1000.0                    # the management replay's share count (R does not depend on it)
TARGET_R = fd._HTF_BREAKOUT_TARGET_R
ADV_SESSIONS, ADV_BACK_DAYS = 20, 40
SCAN_TICKS = range(5, 390, 5)      # the live break scan runs every 5 minutes 09:35..15:55 ET
BIG_R = 3.0

ENTRIES = ("flag_high_live", "flag_high", "inside_day", "double_inside", "hybrid")
STOPS = ("ours", "s0", "s5", "s5b", "sf")
EXITS = ("e1", "e2")
_FLAG_HIGH = ("flag_high_live", "flag_high")
_INSIDE = ("inside_day", "double_inside")


@dataclass(frozen=True)
class Variant:
    key: str
    label: str
    entry: str = "flag_high_live"
    stop: str = "ours"
    exit: str = "e2"
    note: str = ""

    def __post_init__(self):
        if self.entry not in ENTRIES or self.stop not in STOPS or self.exit not in EXITS:
            raise ValueError(f"variant {self.key!r}: unknown entry / stop / exit")
        if self.entry in _FLAG_HIGH and self.stop == "s0":
            raise ValueError(f"variant {self.key!r}: `s0` is the inside day's low - a flag-high buy has none")
        if self.entry not in _FLAG_HIGH and self.stop == "ours":
            raise ValueError(f"variant {self.key!r}: `ours` is the flag-high order's stop - not defined for an inside-day buy")


REGISTRY: tuple = (
    Variant("a_live", "ours: flag high, our stop, +3R/-1R", "flag_high_live", "ours", "e1",
            note="the live shadow's rule (#356 phase 3) as an order: bought when the 5-minute scan's volume test first passes, at or under the limit; our stop, +3R / -1R in 12 sessions"),
    Variant("b_live_mgmt", "ours: flag high, our stop, managed", "flag_high_live", "ours", "e2",
            note="the same buy and stop under the #396 management (sell 40% day 3-5, breakeven, 10/20 EMA close)"),
    Variant("c_fh_novol", "flag high, no volume test", "flag_high", "ours", "e2",
            note="the plain buy stop resting at the flag high from the open: no volume test, so it fills at the first cross"),
    Variant("d_fh_s5", "flag high, 5-session low stop", "flag_high_live", "s5", "e2",
            note="(b) with the stop study's 5-session low (the 5 sessions ending on the parent day; under 3% wide -> 5%, over 8% -> 8%)"),
    Variant("e_fh_s5b", "flag high, flat 5% stop", "flag_high_live", "s5b", "e2", note="(b) with a flat 5% stop"),
    Variant("f_fh_sf", "flag high, flag-low stop", "flag_high_live", "sf", "e2",
            note="(b) with the stop at the flag low (8% at most)"),
    Variant("g_inside", "inside day, its low, managed", "inside_day", "s0", "e2",
            note="Soreide's early buy: break of a dead-volume inside day, stop at its low, #396 management (the prereg's Arm S)"),
    Variant("h_inside_e1", "inside day, its low, +3R/-1R", "inside_day", "s0", "e1",
            note="(g) as the +3R / -1R bet"),
    Variant("i_inside_s5", "inside day, 5-session low stop", "inside_day", "s5", "e2",
            note="(g) with the stop study's 5-session low (the 5 sessions ending on the inside day; under 3% wide -> 5%, over 8% -> 8%)"),
    Variant("j_inside_s5b", "inside day, flat 5% stop", "inside_day", "s5b", "e2",
            note="(g) with a flat 5% stop - his guide's 'about 5%'"),
    Variant("k_inside_sf", "inside day, flag-low stop", "inside_day", "sf", "e2",
            note="(g) with the stop at the flag low (8% at most)"),
    Variant("l_double", "double inside day, its low", "double_inside", "s0", "e2",
            note="(g) only when the day before the inside day was an inside day too"),
    Variant("m_hybrid", "depth hybrid (15%)", "hybrid", "s0", "e2",
            note="flags 15% deep or less take the live flag-high buy (our stop), deeper ones the inside day (its low); the earlier fill"),
    Variant("n_hybrid_s5", "depth hybrid, 5-session low stop", "hybrid", "s5", "e2",
            note="(m) with the 5-session-low stop on both legs"),
)
assert len({v.key for v in REGISTRY}) == len(REGISTRY)


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 1. The recorded flag
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _loads(x):
    return json.loads(x) if isinstance(x, (str, bytes, bytearray)) else x


def _as_date(d) -> date:
    return d if isinstance(d, date) else date.fromisoformat(str(d))


class Flag:
    """One `mi_htf_variant_path` row, parsed once. `bars` is the `db_rows_to_bars` shape the shipped exits take."""

    def __init__(self, row: dict):
        self.ticker = row["ticker"]
        self.pivot = _as_date(row["pivot_high_date"])
        self.first = _as_date(row["first_scan_date"])
        self.feed = row.get("minutes_feed")
        self.truncated = bool(row.get("truncated"))
        daily = _loads(row.get("daily")) or {}
        self.dates = [_as_date(d) for d in daily.get("d", [])]
        self.o, self.h, self.l, self.c, self.v = ([float(x) for x in daily.get(k, [])] for k in "ohlcv")
        self.idx = {d: i for i, d in enumerate(self.dates)}
        self.bars = [{"date": d.isoformat(), "o": o, "h": h, "l": l, "c": c, "v": v}
                     for d, o, h, l, c, v in zip(self.dates, self.o, self.h, self.l, self.c, self.v)]
        self.nights = {_as_date(k): (v or {}) for k, v in (_loads(row.get("nights")) or {}).items()}
        self.minutes: dict = {}
        for k, m in (_loads(row.get("minutes")) or {}).items():
            try:
                self.minutes[_as_date(k)] = None if not m else cb.minute_bars_from_lists(
                    m["m"], m["o"], m["h"], m["l"], m["c"], m["v"])
            except (ValueError, KeyError, TypeError):
                self.minutes[_as_date(k)] = None
        self._cache: dict = {}


def depth_of(night: dict) -> Optional[float]:
    ph, bl = night.get("pivot_high_price"), night.get("base_low")
    if not ph or bl is None or ph <= 0:
        return None
    return 1.0 - float(bl) / float(ph)


def adv20(f: Flag, i: int) -> Optional[int]:
    """The live break scan's volume yardstick for session i: the median of the last 20 sessions with volume in the
    40 calendar days before it."""
    floor = f.dates[i] - timedelta(days=ADV_BACK_DAYS)
    vols = [f.v[k] for k in range(i) if f.dates[k] >= floor and f.v[k] > 0][-ADV_SESSIONS:]
    return int(median(vols)) if vols else None


def _first(mask) -> Optional[int]:
    hit = np.flatnonzero(mask)
    return int(hit[0]) if len(hit) else None


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 2. Entries - each returns (entry | None, why not)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def scan_confirms(f: Flag, i: int, mb: "cb.MinuteBars", level: float) -> tuple:
    """(passed, which test, the FIRST passing tick in minutes since 09:30 | None). The live 5-minute break scan's
    volume test on session i: at a tick, the last price above the flag high and the day's volume so far on pace
    for the 20-session median (and, in the first 30 minutes, at least 15% of it). A tick reads the bars completed
    before it, so an order placed on it can trade from that minute on. Minute volume is only the whole market's on
    the `sip` feed; otherwise the prereg's daily proxy, which names no tick."""
    adv = adv20(f, i)
    if not adv or adv <= 0:
        return False, "no_adv", None
    if f.feed != "sip":
        return f.v[i] >= adv, "daily_proxy", None
    cum = np.cumsum(mb.v)
    for t in SCAN_TICKS:
        k = int(np.searchsorted(mb.minute, t)) - 1          # the last bar completed before the tick
        if k < 0:
            continue
        vol = float(cum[k])
        if not float(mb.c[k]) > level or vol <= 0:
            continue
        if int(vol * (390.0 / t)) < adv:
            continue
        if t < fd._INTRADAY_BREAK_OPENING_WINDOW_MIN and vol < adv * fd._INTRADAY_BREAK_OPENING_MIN_VOL_FRAC:
            continue
        return True, "minute_pace", int(t)
    return False, "minute_pace", None


def order_at_tick_fill(mb: "cb.MinuteBars", tick: int, limit: float) -> Optional[tuple]:
    """(bar index, price) of the live buy placed at `tick`. The scan fires with the last price already above the
    flag high, so the stop-limit is triggered as it arrives and works as a limit buy: the first bar at or after the
    tick that opens at or under the limit fills at its open, one that only trades down to the limit fills at the
    limit, and a stock that stays above the limit all day is no fill. None = never filled."""
    for k in np.flatnonzero(mb.minute >= tick).tolist():
        o, lo = float(mb.o[k]), float(mb.l[k])
        if o <= limit:
            return k, o
        if lo <= limit:
            return k, float(limit)
    return None


def stop_limit_fill(mb: "cb.MinuteBars", level: float, entry: float, limit: float) -> Optional[tuple]:
    """(bar index, price) of a resting buy stop-limit: triggered by the first minute that trades above `level`; in
    that minute it fills at the order's entry price when the bar opened at or under the level, else at the open if
    that is inside the limit; a bar wholly above the limit does not fill and the order waits, as a limit buy, for
    the first later bar that trades at or under the limit. None = never triggered / never filled."""
    t = _first(mb.h > level)
    if t is None:
        return None
    for k in range(t, len(mb)):
        o, lo = float(mb.o[k]), float(mb.l[k])
        if k == t and o <= level:
            return k, float(entry)
        if o <= limit:
            return k, o
        if lo <= limit:
            return k, float(limit)
    return None


def flag_high_entry(f: Flag, *, live: bool) -> tuple:
    parents = LIVE_PARENT_STAGES if live else POP_STAGES
    notes = Counter()
    for i in range(1, len(f.dates)):
        n = f.nights.get(f.dates[i - 1])
        if not n or n.get("stage") not in parents:
            continue
        level = n.get("base_high")
        if not level or level <= 0 or f.c[i - 1] > level or not f.h[i] > level:
            continue
        level = float(level)
        if f.dates[i] not in f.minutes or f.minutes[f.dates[i]] is None:
            return None, "no_minutes", notes
        mb = f.minutes[f.dates[i]]
        tick = None
        if live:
            ok, how, tick = scan_confirms(f, i, mb, level)
            notes[f"volume_test:{how}"] += 1
            if not ok:
                notes["break_without_volume"] += 1
                continue                                        # the live scan records no break: the flag stays open
        spec, reject = fd.prepare_htf_breakout_order(base_high=level, base_low=n.get("base_low"),
                                                     sma_10=n.get("sma_10"), sma_20=n.get("sma_20"))
        if _first(mb.h > level) is None:
            return None, "minute_daily_mismatch", notes
        # the live order exists from the scan's passing tick; with no tick (no volume test, or the daily proxy) it
        # is the buy stop resting at the flag high from the open
        hit = (order_at_tick_fill(mb, tick, spec["limit_price"]) if tick is not None
               else stop_limit_fill(mb, level, spec["entry_price"], spec["limit_price"]))
        if hit is None:
            return None, "unfilled_past_limit", notes
        k, px = hit
        return ({"leg": "flag_high", "i": i, "sig_i": i - 1, "fill": float(px), "fill_minute": int(mb.minute[k]), "night": n,
                 "signal_date": f.dates[i - 1], "level": level, "spec": spec, "reject": reject,
                 "depth": depth_of(n), "inside_low": None, "double_inside": None}, None, notes)
    return None, "no_break", notes


def inside_day_signal(f: Flag, j: int) -> Optional[dict]:
    """The prereg's Arm-S signal on session j (frozen there): its own night reads TIGHTENING / COILED, an inside
    day, a close not above the flag high, and DEAD VOLUME over the flag's sessions (the day after the pole top
    through today): under their median and the lowest or second-lowest of them."""
    n = f.nights.get(f.dates[j])
    if not n or n.get("stage") not in POP_STAGES or j < 2:
        return None
    if not (f.h[j] <= f.h[j - 1] and f.l[j] >= f.l[j - 1]):
        return None
    bh = n.get("base_high")
    if not bh or f.c[j] > float(bh):
        return None
    p = f.idx.get(f.pivot)
    if p is None or p >= j:
        return None
    flag_v = f.v[p + 1: j + 1]
    vi = f.v[j]
    if not vi > 0 or len(flag_v) < 2:
        return None
    if not vi < median(flag_v):
        return None
    if sum(1 for x in flag_v if x < vi) > 1:
        return None
    return {"i": j, "high": f.h[j], "low": f.l[j], "night": n, "depth": depth_of(n),
            "double_inside": bool(f.h[j - 1] <= f.h[j - 2] and f.l[j - 1] >= f.l[j - 2])}


def inside_entry(f: Flag, *, double_only: bool = False, deep_only: bool = False) -> tuple:
    """One pending buy stop per flag; the newest qualifying inside day replaces it; the first fill ends the flag."""
    notes = Counter()
    pending = None
    start = f.idx.get(f.first)
    if start is None:
        return None, "no_daily_bars", notes
    for j in range(start, len(f.dates)):
        if pending is not None:
            if j > pending["i"] + S_VALID_SESSIONS:
                notes["expired"] += 1
                pending = None
            elif f.h[j] > pending["high"] or f.l[j] < pending["low"]:
                if f.dates[j] not in f.minutes or f.minutes[f.dates[j]] is None:
                    return None, "no_minutes", notes
                mb = f.minutes[f.dates[j]]
                t, c = _first(mb.h > pending["high"]), _first(mb.l < pending["low"])
                if t is not None and (c is None or t <= c):     # the same minute: the fill stands (the prereg's tie)
                    px = max(float(mb.o[t]), pending["high"])
                    return ({"leg": "inside_day", "i": j, "sig_i": pending["i"], "fill": px, "fill_minute": int(mb.minute[t]),
                             "night": pending["night"], "signal_date": f.dates[pending["i"]],
                             "level": pending["high"], "spec": None, "reject": None, "depth": pending["depth"],
                             "inside_low": pending["low"], "double_inside": pending["double_inside"]}, None, notes)
                if c is None:                                   # the day's bar says filled or cancelled; no minute shows
                    return None, "minute_daily_mismatch", notes   # either: the order is not carried to a later session
                notes["cancelled_below_inside_low"] += 1
                pending = None
        sig = inside_day_signal(f, j)
        if sig is None:
            continue
        if double_only and not sig["double_inside"]:
            continue
        if deep_only and not (sig["depth"] is not None and sig["depth"] > DEPTH_SPLIT):
            continue
        notes["signals"] += 1
        if pending is not None:
            notes["replaced"] += 1
        pending = sig
    return None, ("no_signal" if not notes["signals"] else "no_fill"), notes


def _entry(f: Flag, kind: str) -> tuple:
    if kind not in f._cache:
        f._cache[kind] = (flag_high_entry(f, live=True) if kind == "flag_high_live"
                          else flag_high_entry(f, live=False) if kind == "flag_high"
                          else inside_entry(f) if kind == "inside_day"
                          else inside_entry(f, double_only=True) if kind == "double_inside"
                          else inside_entry(f, deep_only=True))             # "inside_deep", the hybrid's leg
    return f._cache[kind]


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 3. Stops - (stop | None, why not)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def stop_for(f: Flag, ent: dict, rule: str) -> tuple:
    fill = ent["fill"]
    if rule == "s0" and ent["leg"] == "flag_high":
        rule = "ours"                                           # the hybrid's flag-high leg
    if rule == "ours":
        if ent["reject"] is not None:
            return None, f"reject:{ent['reject']}"
        stop = float(ent["spec"]["stop_loss_price"])
    elif rule == "s0":
        stop = max(float(ent["inside_low"]), fill * (1 - MAX_STOP))
    elif rule == "s5":                                          # the stop study's S5, branch for branch
        sig = ent["sig_i"]
        low5 = min(f.l[max(0, sig - S5_SESSIONS + 1): sig + 1])
        width = (fill - low5) / fill
        if width < S5_MIN_STOP - STOP_EPS:
            stop = fill * (1 - S5B_STOP)
        elif width > MAX_STOP + STOP_EPS:
            stop = fill * (1 - MAX_STOP)
        else:
            stop = low5
    elif rule == "s5b":
        stop = fill * (1 - S5B_STOP)
    else:                                                       # sf: the flag's low through the signal day
        bl = ent["night"].get("base_low")
        if bl is None:
            return None, "no_flag_low"
        flag_low = min(float(bl), f.l[ent["sig_i"]])
        stop = fill * (1 - MAX_STOP) if (fill - flag_low) / fill > MAX_STOP + STOP_EPS else flag_low
    stop = round(stop, 4)
    if not stop < fill:
        return None, "stop_at_or_above_fill"
    return stop, None


def pinned(f: Flag, sig_i: int) -> bool:
    """The stop study's buyout-pinned rule: 5 or more sessions among pole top + 1 .. the signal day (nothing later)
    whose (high - low) / close is under 1%. Any five, not necessarily consecutive."""
    p = f.idx.get(f.pivot)
    if p is None:
        return False
    return sum(1 for x in range(p + 1, sig_i + 1)
               if f.c[x] > 0 and (f.h[x] - f.l[x]) / f.c[x] < PIN_RANGE) >= PIN_DAYS


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 4. Exits - {r, status, mature, same_day_stop}
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _open_mark(f: Flag, ent: dict, stop: float, status: str = "open") -> dict:
    return {"r": (f.c[-1] - ent["fill"]) / (ent["fill"] - stop), "status": status, "mature": False,
            "same_day_stop": False}


def exit_e1(f: Flag, ent: dict, stop: float) -> Optional[dict]:
    """+3R / -1R in 12 sessions. The entry day from the minutes after the fill; the rest by the shipped settler,
    which is handed the entry day's AFTER-THE-FILL range as that day's bar."""
    j, fill, mb = ent["i"], ent["fill"], f.minutes[f.dates[ent["i"]]]
    tgt = fill + TARGET_R * (fill - stop)
    after = mb.minute > ent["fill_minute"]
    for k in np.flatnonzero(after):
        hit_tgt = float(mb.h[k]) >= tgt
        if (float(mb.l[k]) <= stop or float(mb.o[k]) < stop) and not hit_tgt:
            return {"r": -1.0, "status": "stop", "mature": True, "same_day_stop": True}
        if hit_tgt:                                             # a bar spanning both: the target, the shipped tie rule
            return {"r": float(TARGET_R), "status": "capture", "mature": True, "same_day_stop": False}
    bars = list(f.bars)
    bars[j] = dict(bars[j], h=max([fill] + [float(x) for x in mb.h[after]]),
                   l=min([fill] + [float(x) for x in mb.l[after]]))
    res = fd._htf_settle_from_bars(bars, j, entry_price=fill, stop=stop)
    if res is None:
        return _open_mark(f, ent, stop)
    if res.get("outcome") is None:
        return None
    return {"r": float(res["realized_r"]), "status": res["outcome"], "mature": True, "same_day_stop": False}


def exit_e2(f: Flag, ent: dict, stop: float) -> Optional[dict]:
    """The shipped #396 management, 120 sessions. The entry day's stop is read from the minutes after the fill."""
    j, fill, mb = ent["i"], ent["fill"], f.minutes[f.dates[ent["i"]]]
    if cb.day0_walk(mb, fill_minute=ent["fill_minute"], stop=stop)["stopped"]:
        return {"r": -1.0, "status": "entry_day_stop", "mature": True, "same_day_stop": True}
    seg = f.bars[: j + E2_HORIZON + 1]
    mg = fd._htf_management_replay(seg, j, entry_price=fill, initial_stop=stop, shares=SHARES)
    if mg is None:
        return None
    realized = mg["realized_r"] or 0.0
    if mg["status"] != "open":
        return {"r": float(realized), "status": mg["status"], "mature": True, "same_day_stop": False}
    r = realized + (mg["remaining_shares"] / SHARES) * (seg[-1]["c"] - fill) / (fill - stop)
    at_horizon = len(seg) - 1 - j >= E2_HORIZON
    return {"r": float(r), "status": "open_at_horizon" if at_horizon else "open", "mature": at_horizon,
            "same_day_stop": False}


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 5. One flag, one variant
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _leg(f: Flag, kind: str, stop_rule: str, counts: Counter) -> Optional[tuple]:
    ent, why, notes = _entry(f, kind)
    counts.update(notes)
    if ent is None:
        counts[f"no_entry:{why}"] += 1
        return None
    stop, why = stop_for(f, ent, stop_rule)
    if stop is None:
        counts[f"no_trade:{why}"] += 1
        return None
    return ent, stop


def score_flag(f: Flag, v: Variant, counts: Counter) -> Optional[dict]:
    """The variant's one trade on this flag, or None. `counts` collects why not."""
    if v.entry == "hybrid":
        legs = []
        b = _leg(f, "flag_high_live", v.stop, counts)
        if b is not None and b[0]["depth"] is not None and b[0]["depth"] <= DEPTH_SPLIT:
            legs.append(b)
        s = _leg(f, "inside_deep", v.stop, counts)
        if s is not None:
            legs.append(s)
        if not legs:
            return None
        ent, stop = min(legs, key=lambda x: (x[0]["i"], x[0]["leg"] != "flag_high"))   # earlier; flag high on a tie
    else:
        got = _leg(f, v.entry, v.stop, counts)
        if got is None:
            return None
        ent, stop = got
    res = (exit_e1 if v.exit == "e1" else exit_e2)(f, ent, stop)
    if res is None:
        counts["no_trade:exit_abstain"] += 1
        return None
    width = (ent["fill"] - stop) / ent["fill"]
    counts[f"leg:{ent['leg']}"] += 1
    return {"ticker": f.ticker, "pivot_high_date": f.pivot, "leg": ent["leg"], "signal_date": ent["signal_date"],
            "entry_date": f.dates[ent["i"]], "fill": ent["fill"], "fill_minute": ent["fill_minute"], "stop": stop,
            "width_pct": width, "depth": ent["depth"], "double_inside": ent["double_inside"],
            "pinned": pinned(f, ent["sig_i"]),
            "status": res["status"], "mature": bool(res["mature"]), "same_day_stop": bool(res["same_day_stop"]),
            "r": float(res["r"]), "pct": float(res["r"]) * width}


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 6. The book
# ═══════════════════════════════════════════════════════════════════════════════════════════════
class Book:
    def __init__(self, variants: tuple = REGISTRY):
        self.variants = tuple(variants)
        self.flags = 0
        self.truncated = 0             # rows first seen part-way through the flag: counted, never scored
        self.status: Counter = Counter()
        self.nights: list = []
        self._trades = {v.key: [] for v in self.variants}
        self._counts = {v.key: Counter() for v in self.variants}

    def add_flags(self, rows: list) -> None:
        for row in rows:
            self.status[row.get("status")] += 1
            if row.get("status") == "void_split":
                continue
            f = Flag(row)
            if f.truncated:
                self.truncated += 1
                continue
            self.flags += 1
            self.nights.append(f.first)
            if not f.dates:
                for v in self.variants:
                    self._counts[v.key]["no_entry:no_daily_bars"] += 1
                continue
            for v in self.variants:
                t = score_flag(f, v, self._counts[v.key])
                if t is not None:
                    self._trades[v.key].append(t)

    def _summary(self, v: Variant) -> dict:
        trades, counts = self._trades[v.key], self._counts[v.key]
        settled = [t for t in trades if t["mature"]]
        marks = [t for t in trades if not t["mature"]]
        rs = [t["r"] for t in settled]
        n = len(rs)
        clean = [t for t in settled if not t["pinned"]]
        nc = len(clean)
        return {"key": v.key, "label": v.label, "note": v.note, "entry": v.entry, "stop": v.stop, "exit": v.exit,
                "trades": n, "open": len(marks), "r_per_trade": (sum(rs) / n) if n else None,
                "pct_per_trade": (sum(t["pct"] for t in settled) / n) if n else None, "total_r": sum(rs),
                "win_rate": (sum(1 for x in rs if x > 0) / n) if n else None,
                "big_winners": sum(1 for x in rs if x >= BIG_R), "best_r": max(rs) if rs else None,
                "same_day_stops": sum(1 for t in settled if t["same_day_stop"]),
                "pinned": n - nc, "trades_ex_pinned": nc,
                "r_per_trade_ex_pinned": (sum(t["r"] for t in clean) / nc) if nc else None,
                "pct_per_trade_ex_pinned": (sum(t["pct"] for t in clean) / nc) if nc else None,
                "open_mark_r": sum(t["r"] for t in marks), "counts": dict(counts), "trade_rows": list(trades)}

    def result(self) -> dict:
        ns = sorted(self.nights)
        return {"n_flags": self.flags, "truncated": self.truncated, "first_night": ns[0] if ns else None, "last_night": ns[-1] if ns else None,
                "status": dict(self.status), "horizon": E2_HORIZON, "big_r": BIG_R,
                "variants": [self._summary(v) for v in self.variants]}


def score(rows: list, variants: tuple = REGISTRY) -> dict:
    """Every variant on the same recorded flags. `rows` = `mi_htf_variant_path` rows (dicts), any order."""
    book = Book(variants)
    book.add_flags(sorted(rows, key=lambda r: (_as_date(r["first_scan_date"]), r["ticker"])))
    return book.result()


async def score_recorded_flags(since: date, until: date, variants: tuple = REGISTRY, *, off_loop: bool = False) -> dict:
    """The ONE read-and-score loop (the weekly review and `scripts/htf_variant_scores.py`): the flags that began
    in [since, until], one first-night's flags in memory at a time. READ-ONLY - the only I/O in this module, and
    its `db` import is inside the call so importing the scorer still binds none. `off_loop` runs each batch's
    scoring in a worker thread (the review shares its event loop with live jobs)."""
    import asyncio
    from agents.market_intelligence import db
    book = Book(variants)
    for d in await db.hvp_get_first_dates(since, until):
        rows = await db.hvp_get_paths(d, d)
        if off_loop:
            await asyncio.to_thread(book.add_flags, rows)
        else:
            book.add_flags(rows)
    return book.result()


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 7. The table (monospace; the script prints it, the weekly review folds it)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _r(x, w: int = 7) -> str:
    return f"{'-':>{w}}" if x is None else f"{x:>+{w}.2f}"


def _pct(x, w: int = 6) -> str:
    return f"{'-':>{w}}" if x is None else f"{100 * x:>+{w - 1}.1f}%"


def format_table(result: dict, *, label_width: int = 34, compact: bool = False) -> list:
    """Fixed-width lines, one per variant. Full: label, settled trades, R per trade, % per trade, total R, win
    rate, trades of +3R or more, stopped on the entry day, still open. `compact` (the weekly review, phone
    width): the variant's key, trades, R per trade, % per trade, total R."""
    if compact:
        w = max([len(s["key"]) for s in result["variants"]] + [7])
        lines = [f"{'variant':<{w}} {'n':>3} {'R/tr':>6} {'%/tr':>6} {'totR':>6}"]
        for s in result["variants"]:
            lines.append(f"{s['key']:<{w}} {s['trades']:>3} {_r(s['r_per_trade'], 6)} {_pct(s['pct_per_trade'])} "
                         f"{_r(s['total_r'], 6)}")
        return lines
    lines = [f"{'variant':<{label_width}} {'trades':>6} {'R/trade':>7} {'%/trd':>6} {'total R':>7} {'win':>4} "
             f"{'3R+':>3} {'day0':>4} {'open':>4}"]
    for s in result["variants"]:
        win = "-" if s["win_rate"] is None else f"{100 * s['win_rate']:.0f}%"
        lines.append(f"{s['label'][:label_width]:<{label_width}} {s['trades']:>6} {_r(s['r_per_trade'])} "
                     f"{_pct(s['pct_per_trade'])} {_r(s['total_r'])} {win:>4} {s['big_winners']:>3} "
                     f"{s['same_day_stops']:>4} {s['open']:>4}")
    return lines
