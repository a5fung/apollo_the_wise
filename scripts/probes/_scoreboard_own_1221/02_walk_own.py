#!/usr/bin/env python3
"""OWN-BUYS frame, step 2: walk what the breakout v1 PAPER lane would do TODAY on every listed narrow name whose daily
high cleared its list level (identity_break 0), one session at a time, in two books:
  u_  no slot limit: every name on its own, one position per ticker (the same-ticker guard)
  s_  the 5 paper slots: same-minute breaks seated in list-rank order, hold-only, a held name seats in a later minute
      that again reads a break, a slot frees when the order is cancelled or the position's last share leaves
One row per name-day. The engine is `own_engine.py` (the live entry functions, the pp exit through `exit_one`).

OUTCOME BLIND. Without `--count-only` this REFUSES (before any output file is opened) unless:
  * `--registered <commit>` names a commit that holds docs/analysis/scoreboard_own_frame_prereg_2026-12-21.md, and every
    repo file this process loaded (derived from the loaded modules, not a hand list: the live entry / exit code, v1_replay,
    the runner, this file, own_engine), order_manager.py, the list file and pins.json are the files of that commit. If
    other work has moved the tree since, run the walk from a git worktree at that commit;
  * the daily store and the minute folders hash to pins.json (`--write-pins` writes it; the registration should name it);
  * every walk row of the part has been asked for in one of the minute folders (a forgotten --extra-minutes refuses);
  * the part is one unbroken run of the list's days, from its first day or from the `--carry-in` of the registered part
    before it (same commit, code, list and data);
  * no day of 2021 is in it, unless `--release-2021 <commit>` names a LATER commit that releases it. (Trades bought late in
    2020 are still sold on 2021's daily bars.)
It never overwrites an existing output. `--count-only` writes and prints counts and timing only: no fill price, stop
price, exit, leg, session count, free date or R, no carry file in or out, and an error in the exit names only the day, the
ticker and the error type. The exit walk still runs in memory there, ONLY to know when a slot and a ticker free
(`exit_one` works out an R of its own on the way; `exit_trade(with_r=False)` drops it and returns the free point alone).
Even so the slot book's counts lean on exits: seats above 5 a day and a `blocked_ticker` on the next day say a position
closed or stayed open - read a count-only run as a crash check, never as a result.

THE BOOK IS ONE CHAIN. Positions and the ticker guard carry across days, so parts cannot run side by side. `--count-only`
may start cold on any days (stated in its output: seat counts on a cold book are a crash check, not a result).

Never opens apollo_data/cb702/ (era_a_wide refuses it). Minutes: cb702_pre_v2/minutes first, then each `--extra-minutes`
folder, the first whose log holds the (day, ticker) pair.

  python3 -B 02_walk_own.py --count-only --days 2020-06-08,2020-06-09 --tag smoke
  python3 -B 02_walk_own.py --write-pins --extra-minutes <dir>
  python3 -B 02_walk_own.py --registered <commit> --years 2017 --carry-out carry_2017.pkl --extra-minutes <dir>
  python3 -B 02_walk_own.py --registered <commit> --years 2018 --carry-in carry_2017.pkl --carry-out carry_2018.pkl ...

TWO READINGS PER TRADE, NEITHER CHOSEN HERE (the registration must name the primary ones before any outcome is read):
  r_ / rs_     P&L over the fill's own risk (fill - stop) / over the risk the order was SIZED on (level - placed stop). A
               #500 limit that fills on one low print has almost no risk of its own: r_ then books many R on a few cents.
               rs_ has one fixed unit per order, whatever the fill. `risk_ratio` = the first unit / the second. NEITHER is
               dollars: live buys min(2% of equity / (level - placed stop), 20% of equity / level) in shares, and the 20%
               cap binds whenever the stop is closer than 10% (nearly every row here), so the return on the account is
               rs_ x min(2%, 20% x (level - placed_stop) / level), from the columns of the row.
  r_ / cut_r_  the exit walked THROUGH an identity break after the buy day (as the 11-01 paper replay) / the forward bars
               cut at it and the rest marked at the last close before it (as the 10-23 anchor). `break_after_E` names the
               break and its kind; a `jump` can be a real move (GME 2021-01) or new shares on the old ticker (WLL 2020-09, after its bankruptcy).
               The books' slots follow the uncut walk. Where there is no break the two are equal.
  mature       False = an open mark, not a sale: the stock's bars ended (`fwd_end` bars_end = bought out / delisted, `hole`,
               `store_end`) or, for cut_mature, at the break. Dropping these drops buyouts, which are not random.

APPROXIMATIONS (where the replay stands in for the broker or the live job; the direction it could lean):
  1 latest trade = the last completed bar's close (live: the last print ~10 s into the tick's minute)   either way
  2 a #500 limit fills at the next bar's OPEN when that is at or under the limit (live: the ask a few seconds in). Flatters
    fast breaks slightly, and more where the open is one print far under the last trade in a thin name: a buy at the ask
    would hardly get it (17% of the limit fills are below the level)                                    flatters
  3 a stop-limit that trades through its level fills AT the level, in full (no queue, no partial fill, no venue kill when the
    ASK is above the trigger: the QNST / INSM class is terminal live)                                    more fills, better price
  4 the stop leg inside the fill minute: fired (sold AT the placed stop) when the bar's low must have come after the fill (a
    fill at the open, or at a limit reached from above; a print in the seconds before the order went out would count too:
    hurts slightly). When a stop-limit opened under its level the order of low and fill is unknown and the low is NOT read
    as a stop-out: `adverse_stop` counts those days                                                      flatters
  5 the day-0 walk after the fill uses the stop as set at fill minute + 1 from the fill minute on        either way, small
  6 a +2R touch on a bar is a fill at +2R (live rests a limit placed by a 5-minute poll AFTER the touch)   flatters
  7 a stop / stall cut / trail on a later session frees its slot at the END of that day (a trail sale: before the first tick)   fewer seats
  8 a sale one minute after the fill is priced at that minute's open and frees its slot from the next tick   either way / fewer seats
  9 cancel + re-place on a new low is instant, never races a fill, and the share re-size (< 1 share) is not modelled   more fills
 10 sizing is not modelled: no `size_too_small` / 20% notional skip, R is per share. r_ divides by the fill's own risk: a #500
    fill ABOVE the level carries up to 1.5x the sized risk and still counts as 1R (understated, both ways); a fill
    BELOW the level carries as little as a few percent of it and still counts as 1R (overstated, both ways, and
    with no ceiling on a winner). rs_ has neither; for the account see the 20% cap above                                                        more trades; r_ off in both directions
 11 other paper lanes' slots, the daily-loss limit, the circuit and drawdown breakers, the pre-flight, a switched-off day,
    an unreadable bars batch / late bar are not modelled                                                more trades
 12 half days (11 early closes in 2017-03-02 .. 2021-12-31, about 2 a year; column `half_day`, tallied apart): bars from
    13:00 are dropped, the last tick is 12:59, a resting buy dies at the close (live has no half-day rule in this job; a
    13:00+ tick could still order)                                                                       fewer trades on those days
 13 prices are split-adjusted (as of 2026-10-23): the cent grid (stop on the cent, limit rounded to the cent, the half-cent
    re-price step, the $0.02 limit floor) is applied on adjusted prices; costs use the raw scale of day E   either way, small
 14 identity-break rows, rows with no minute bars, rows whose minutes disagree with the daily bar by > 1% after the split
    rescale (90 name-days: bad prints or a missing part of the session), and listed names whose DAILY high never cleared the
    list level are absent from the books (the last group can only abstain; none takes a slot)             more free slots
 15 the same-ticker guard reads the replay's own positions only                                          more trades
 16 a position still open when the stock's bars end (bought out, delisted, a missing session, the store's end 2022-06-30) is
    marked at its last close and frees its slot there; `mature` is False                                 either way
 17 not-narrow names never reach the slots (as live); their would-buy record is not built here           none
 18 a #500 limit filled at or under its own stop (`filled_degenerate`): the stop leg rests above the market and fires at once;
    booked sold at the fill price, rs_ = the cost alone, no r_, the slot free at the next tick (live: the next print, a
    market sale)                                                                                         either way, small
 19 a stop leg fills exactly at the stop, or at the open on a gap under it; the stall cut and the session-3 third at the CLOSE
    (live decides at 15:45); the trail's sale at the next OPEN (live: a DAY market order queued at 19:02); whole shares are
    not modelled (1-2 shares cannot sell a third); a failed sale is never retried                       flatters slightly
 20 120 sessions, then a mark at the close (`mature` False when the store ends first): live has no horizon   either way
 21 the stop-limit triggers on a bar high AT the level (the broker's rule) while the slot needs a high THROUGH it (the live
    rule): both as live, on bars instead of prints                                                      either way, small
 22 list_rank is the pick model's, fitted on Qullamaggie's 2017-20 buys: the 5-slot order is in-sample for 2017-20   flatters s_ in 2017-20
 23 one bars read per tick, always on time: the lookback only matters for a held name the minute after its hold   none / slightly more seats
 24 the minute stores were pulled for other studies: without the extra folder a name with no stored minutes is simply missing
    from the book, not random (a registered walk refuses instead)                                        unknown
 25 on the 63 name-days whose minute prices are scaled UP (a forward split between the two pulls) the minute store's cent is
    2 to 5 adjusted cents, so a touch of the level and a one-cent break cannot be told apart (the first break is that thin on
    11 of them); read as the scaled price says                                                          either way, tiny
 26 a listed identity break after the buy day: see the two readings above                                either way; can be large on one trade
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import pickle
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import own_engine as E  # noqa: E402  (imports era_a_wide first: the sealed-folder guard)

X, VR, cb = E.X, E.VR, E.cb
AR = X.AR                                   # scripts/probes/_cb_backtest/runner.py: the minute-file readers
REPO = E.REPO
DOC_REL = "docs/analysis/scoreboard_own_frame_prereg_2026-12-21.md"
LIST_REL = "scripts/probes/_scoreboard_own_1221/list_all.tsv.gz"
PINS_REL = "scripts/probes/_scoreboard_own_1221/pins.json"
READ_AS_TEXT = ("agents/market_intelligence/broker/order_manager.py",)      # one function ast-extracted, never imported
HELD_BACK_FROM = "2021-01-01"
PRE_MINUTES = Path("/Users/alvinfung/apollo_data/cb702_pre_v2/minutes")
DAILY_FILES = ("daily_closes_all.csv.gz", "daily_raw_close.csv.gz", "small_pulls.psv", "symbol_guard.tsv")
E_FIRST, E_LAST = "2017-03-02", "2021-12-31"
ARMS = (("u", None), ("s", E.SLOTS))
BLIND_COLS = ("outcome", "reason", "break_m", "break_tick", "break_lookback", "seat_m", "seat_break_m", "hold_first_m",
              "holds", "order_kind", "reprices", "cancel_m", "fill_minute", "stop_check", "adverse_stop", "missed_slot", "width", "risk_ratio")
PRICE_COLS = ("level", "fill", "placed_stop", "stop", "sold_px", "status", "exit_kind", "sessions_held", "mature",
              "free_date", "free_minute", "r_0c", "r_2c", "rs_0c", "rs_2c", "legs",
              "cut_status", "cut_mature", "cut_r_0c", "cut_r_2c", "cut_rs_0c", "cut_rs_2c")
BASE_COLS = ("E", "ticker", "list_rank", "minutes", "minutes_dir", "split_ratio", "half_day", "fwd_sessions", "fwd_end", "break_after_E")


def refuse(msg: str) -> None:
    print(f"REFUSED - {msg}", flush=True)
    raise SystemExit(2)


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def git(*a):
    return subprocess.run(["git", "-C", REPO, *a], capture_output=True)


def code_files() -> list:
    """Every repo file this process has loaded, plus the live source read as text: DERIVED, so an import added later is
    held to the registration without anyone remembering to list it."""
    root = os.path.realpath(REPO) + os.sep
    out = set(READ_AS_TEXT)
    for m in list(sys.modules.values()):
        f = getattr(m, "__file__", None)
        if f and os.path.realpath(f).startswith(root):
            rel = os.path.realpath(f)[len(root):]
            if rel != "scripts/probes/_scoreboard_own_1221/test_own_engine.py":
                out.add(rel)
    return sorted(out)


def resolve(commit, what: str) -> str:
    full = git("rev-parse", "--verify", f"{commit}^{{commit}}")
    if full.returncode != 0:
        refuse(f"{what} {commit!r} is not a commit")
    if git("cat-file", "-e", f"{commit}:{DOC_REL}").returncode != 0:
        refuse(f"commit {commit} does not contain {DOC_REL}")
    return full.stdout.decode().strip()


def check_registered(commit) -> tuple:
    """-> (the full commit id, {repo file: sha256}) with every loaded code file, the list and pins.json equal to the commit's."""
    if not commit:
        refuse("the walk needs --registered <commit> (the commit that holds the pre-registration); only --count-only runs without one")
    full = resolve(commit, "--registered")
    shas, bad = {}, []
    for rel in code_files() + [LIST_REL, PINS_REL]:
        blob, path = git("show", f"{commit}:{rel}"), os.path.join(REPO, rel)
        here = sha(open(path, "rb").read()) if os.path.exists(path) else None
        if blob.returncode != 0 or here is None or sha(blob.stdout) != here:
            bad.append(rel)
        shas[rel] = here
    if bad:
        refuse(f"{len(bad)} file(s) in the working copy are not the ones registered at {commit}: {', '.join(bad)} - "
               f"run the walk from a git worktree at that commit")
    return full, shas


def check_release(commit, registered: str) -> str:
    """2021 is held back in the registration: only a LATER commit (a descendant of the registered one) may release it."""
    full = resolve(commit, "--release-2021")
    if full == registered or git("merge-base", "--is-ancestor", registered, full).returncode != 0:
        refuse(f"--release-2021 {commit} is not a later commit than the registration {registered}")
    return full


def check_days(all_days: list, days: list, *, count_only: bool, has_carry: bool, released: bool) -> bool:
    """-> is this a COLD book (count-only on days that are not the list's start). Refuses a registered part that skips a
    session, does not join the part before it, or holds a day of 2021 that no commit has released."""
    if count_only:
        return days != all_days[:len(days)]
    i = all_days.index(days[0])
    if days != all_days[i:i + len(days)]:
        refuse(f"the part {days[0]} .. {days[-1]} skips listed sessions: the book is one chain")
    if i > 0 and not has_carry:
        refuse(f"the part starts on {days[0]}, not the list's first day {all_days[0]}: pass --carry-in from the part before it")
    if i == 0 and has_carry:
        refuse("the part starts on the list's first day: nothing can be carried in")
    if days[-1] >= HELD_BACK_FROM and not released:
        refuse(f"the part reaches {days[-1]}: 2021 is held back in the registration - pass --years up to 2020, or --release-2021 <commit>")
    return False


def check_carry(cin: dict, all_days: list, days: list, stamp: dict) -> None:
    """The carry must be the registered part just before this one, on the same commit, code, list and data, in a chain that
    began on the list's first day."""
    prev = all_days[all_days.index(days[0]) - 1]
    if cin.get("last_day") != prev:
        refuse(f"--carry-in ends on {cin.get('last_day')}, this part needs {prev}")
    if cin.get("first_day") != all_days[0]:
        refuse(f"--carry-in comes from a chain that began on {cin.get('first_day')}, not {all_days[0]}")
    diff = [k for k in stamp if (cin.get("stamp") or {}).get(k) != stamp[k]]
    if diff:
        refuse(f"--carry-in was built on another {' / '.join(diff)}")


def folder_pins(dirs: list) -> list:
    """Per minute folder: the log's hash and one hash over every day file (name + bytes)."""
    out = []
    for d in map(Path, dirs):
        h, files = hashlib.sha256(), sorted(d.glob("*.psv.gz"))
        for f in files:
            h.update(f.name.encode() + b"\0" + f.read_bytes())
        out.append({"dir": str(d), "done_sha256": sha((d / "_done.psv").read_bytes()), "day_files": len(files), "content_sha256": h.hexdigest()})
    return out


def data_pins(dirs: list) -> dict:
    return {"daily": {f: sha((VR.PRE / f).read_bytes()) for f in DAILY_FILES}, "minutes": folder_pins(dirs)}


def pin_problems(want: dict, now: dict) -> list:
    return [k for k in sorted(set(want) | set(now)) if want.get(k) != now.get(k)]


def read_walk_rows(path: str) -> tuple:
    """-> ({E: [row]}, tally). The rows to walk: narrow, identity_break 0, the daily high above the list level."""
    by_e, tally = defaultdict(list), Counter()
    with gzip.open(path, "rt") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if not E_FIRST <= r["E"] <= E_LAST:
                continue
            tally["listed"] += 1
            if r["narrow"] != "1":
                tally["not_narrow"] += 1
            elif r["identity_break"] != "0":
                tally["identity_break"] += 1
            elif r["high_E"] == "":
                tally["no_daily_bar_E"] += 1
            elif not float(r["high_E"]) > float(r["level"]):
                tally["daily_high_not_above_level"] += 1
            else:
                tally["walk"] += 1
                by_e[r["E"]].append(r)
    return by_e, tally


class Minutes:
    """The minute stores in precedence order. `get(day, tickers)` -> {ticker: (MinuteBars | None, state, dir index)}."""

    def __init__(self, dirs: list):
        self.dirs = [(Path(d), AR.minute_date_files(Path(d)), AR.load_done_pairs(Path(d))) for d in dirs]

    def get(self, e: str, tickers: list) -> dict:
        out, left = {}, set(tickers)
        for i, (_d, files, done) in enumerate(self.dirs):
            if not left or e not in files:
                continue
            want = {t for t in left if (e, t) in done} if done is not None else set(left)
            if not want:
                continue
            blocks, _info = AR.read_minute_file(files[e], want)
            for t in want:
                mb, state = AR.minutes_for(blocks, done, e, t)
                if state == "pending":
                    continue
                out[t] = (mb, state, i)
                left.discard(t)
        for t in left:
            out[t] = (None, "missing", None)
        return out


def uncovered(M: Minutes, by_e: dict, days: list) -> list:
    """The walk rows no folder's log has an answer for (an answered 'no trades' is covered)."""
    return [(e, r["ticker"]) for e in days for r in by_e[e]
            if not any(e in files and (done is None or (e, r["ticker"]) in done) for _d, files, done in M.dirs)]


def daily_of(S, cal_pos: dict, ticker: str, ed: date):
    """(bars, cidx, e_i, raw factor on E) from the era-A daily store, or None."""
    k = S.D.tid.get(ticker)
    if k is None or ed not in cal_pos:
        return None
    bars, cidx = AR.bars_for(S.D, k)
    import numpy as np
    j = int(np.searchsorted(cidx, cal_pos[ed]))
    if j >= len(cidx) or int(cidx[j]) != cal_pos[ed]:
        return None
    return bars, cidx, j, float(S.raw_factor[int(S.D.start[k]) + j])


def break_kinds(path) -> dict:
    """{ticker: {date iso: 'jump' | 'hole' | ...}} from symbol_guard.tsv (`runner.load_breaks` keeps the dates only)."""
    with open(path) as fh:
        out = {}
        for r in csv.DictReader(fh, delimiter="\t"):
            for x in filter(None, (r["breaks"] or "").split(";")):
                d, _, k = x.partition(":")
                seen = out.setdefault(r["symbol"], {}).setdefault(d, k)
                if k not in seen.split("+"):
                    out[r["symbol"]][d] = seen + "+" + k
        return out


def fwd_facts(daily: tuple, ords, kinds: dict, store_last: date) -> dict:
    """What the exit has to walk on after E, blind to the trade: how many sessions (121 = all), why they end (`full`,
    `hole` = a missing session, `store_end`, `bars_end` = the stock's own last bar), and the first listed identity break
    among them (`2021-01-27:jump`)."""
    bars, cidx, e_i, _rf = daily
    fwd, hole = cb.forward_window(bars, cidx, e_i, E.HORIZON)
    end = ("full" if len(fwd) == E.HORIZON + 1 else "hole" if hole else "store_end" if bars.dates[-1] >= store_last else "bars_end")
    _f, brk = X.A.cut_at_break(fwd, bars.dates[e_i], ords)
    return {"fwd_sessions": len(fwd), "fwd_end": end, "break_after_E": f"{brk}:{kinds.get(brk, '')}" if brk else ""}


def make_exit_fn(count_only: bool, breaks: dict):
    """`breaks` = {ticker: identity-break ordinals}. The returned exit is the UNCUT walk (it also sets the free point); `cut` =
    the same trade with its forward bars cut at the first break after E (`X.A.cut_at_break`), the same dict when there is none."""
    def walk(nd):
        bars, cidx, e_i, rf = nd.daily
        fwd, _hole = cb.forward_window(bars, cidx, e_i, E.HORIZON)
        kw = dict(closes_before=bars.c[:e_i + 1], raw_factor=rf, with_r=not count_only)
        ex = E.exit_trade(nd, fwd=fwd, **kw)
        ex["free_date"] = bars.dates[min(e_i + ex["free_j"], len(bars) - 1)].isoformat()
        if not count_only:
            short, brk = X.A.cut_at_break(fwd, bars.dates[e_i], breaks.get(nd.ticker))
            ex["cut"] = E.exit_trade(nd, fwd=short, **kw) if brk else ex
        return ex

    def blind(nd):
        try:
            return walk(nd)
        except Exception as err:  # the live and replay errors print fills, stops and exit legs
            raise RuntimeError(f"the exit walk failed on {nd.daily[0].dates[nd.daily[2]].isoformat()} {nd.ticker} ({type(err).__name__})") from None
    return blind if count_only else walk


def arm_cells(nd, count_only: bool) -> dict:
    tr = nd.tr
    c = {k: tr.get(k) for k in BLIND_COLS if k not in ("width", "risk_ratio")}
    c["reason"] = E.reason_key(tr["reason"])
    c["width"] = (None if tr["fill"] is None or tr["stop"] is None or not tr["fill"] > 0
                  else round((tr["fill"] - tr["stop"]) / tr["fill"], 6))
    c["risk_ratio"] = None if tr["fill"] is None else round((tr["fill"] - tr["stop"]) / nd.pos["planned"], 4)
    if not count_only:
        ex = nd.exit or {}
        cut = ex.get("cut") or {}
        c.update(level=tr["level"], fill=tr["fill"], placed_stop=tr["placed_stop"], stop=tr["stop"], sold_px=tr["sold_px"],
                 status=ex.get("status"), exit_kind=ex.get("exit_kind"), sessions_held=ex.get("sessions_held"),
                 mature=ex.get("mature"), free_date=ex.get("free_date"), free_minute=ex.get("free_minute"),
                 legs=json.dumps(ex["events"]) if ex.get("events") is not None else None,
                 cut_status=cut.get("status"), cut_mature=cut.get("mature"))
        for pre, x in (("", ex), ("cut_", cut)):
            for u in ("r", "rs"):
                for cents in (0, 2):
                    c[f"{pre}{u}_{cents}c"] = (x.get(u) or {}).get(cents)
    return c


def risk_bucket(x) -> str:
    return ("at or under the stop" if x <= 0 else "under 0.25" if x < 0.25 else "0.25-0.5" if x < 0.5 else "0.5-0.8" if x < 0.8
            else "0.8-1.2" if x <= 1.2 else "over 1.2")


def bucket(m) -> str:
    if m is None:
        return "-"
    return "09:35-09:59" if m < 30 else "10:00-10:59" if m < 90 else "11:00-12:59" if m < 210 else "13:00-15:55"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", default=os.path.join(HERE, "list_all.tsv.gz"))
    ap.add_argument("--extra-minutes", action="append", default=[])
    ap.add_argument("--registered")
    ap.add_argument("--release-2021", help="a commit LATER than the registration that releases the held-back year")
    ap.add_argument("--write-pins", action="store_true", help="write pins.json for these data folders and stop")
    ap.add_argument("--count-only", action="store_true")
    ap.add_argument("--years", type=int, nargs="*")
    ap.add_argument("--days", help="comma-separated E dates (count-only smokes)")
    ap.add_argument("--carry-in")
    ap.add_argument("--carry-out")
    ap.add_argument("--tag")
    ap.add_argument("--check-slow", action="store_true", help="also run the every-tick engine and assert it equals the fast one")
    a = ap.parse_args(argv)
    t0 = time.time()
    dirs = [PRE_MINUTES] + list(a.extra_minutes)
    if a.write_pins:
        json.dump(data_pins(dirs), open(os.path.join(REPO, PINS_REL), "w"), indent=1)
        print(f"wrote {PINS_REL}")
        return 0
    if a.count_only and (a.registered or a.release_2021 or a.carry_in or a.carry_out):
        refuse("--count-only takes no --registered / --release-2021 / --carry-in / --carry-out: a carry file holds real exit dates")
    if not a.count_only and (a.days or a.check_slow):
        refuse("--days and --check-slow are for --count-only smokes: a registered part is named by --years")
    registered, stamp = None, None
    if not a.count_only:
        registered, code_shas = check_registered(a.registered)
        if a.release_2021:
            check_release(a.release_2021, registered)
        if os.path.realpath(a.list) != os.path.realpath(os.path.join(REPO, LIST_REL)):
            refuse(f"a registered walk reads {LIST_REL} only")
        now = data_pins(dirs)
        bad = pin_problems(json.load(open(os.path.join(REPO, PINS_REL))), now)
        if bad:
            refuse(f"the data is not what pins.json holds ({', '.join(bad)}): check --extra-minutes and the stores")
        stamp = {"registered": registered, "code": code_shas, "list_sha": code_shas[LIST_REL], "data": now}

    by_e, tally = read_walk_rows(a.list)
    all_days = sorted(by_e)
    days = all_days
    if a.years:
        days = [d for d in days if int(d[:4]) in set(a.years)]
    if a.days:
        pick = set(a.days.split(","))
        days = [d for d in days if d in pick]
    if not days:
        refuse("no day to walk")
    tag = a.tag or ("_".join(map(str, sorted(a.years))) if a.years else "all")
    stem = os.path.join(HERE, f"{'count' if a.count_only else 'walk'}_{tag}")
    out_rows, out_txt = stem + ".tsv.gz", stem + ".txt"
    carried = {arm: [] for arm, _ in ARMS}
    slow_carried = {arm: [] for arm, _ in ARMS}
    n_slow_checked = 0
    cold = check_days(all_days, days, count_only=a.count_only, has_carry=bool(a.carry_in), released=bool(a.release_2021))
    M = Minutes(dirs)
    chain_from = days[0]
    if not a.count_only:
        gone = uncovered(M, by_e, days)
        if gone:
            refuse(f"{len(gone)} walk rows were never asked for in the minute folders (first: {gone[:3]})")
        if a.carry_in:
            cin = pickle.load(open(a.carry_in, "rb"))
            check_carry(cin, all_days, days, stamp)
            carried, chain_from = cin["carried"], cin["first_day"]
        for p in (out_rows, out_txt) + ((a.carry_out,) if a.carry_out else ()):
            if os.path.exists(p):
                refuse(f"{p} exists: the walk runs once")

    S = VR.load_store("A")                                      # cb702_pre_v2 only; load_store('B') is never called
    cal_pos = {d: i for i, d in enumerate(S.D.cal)}
    kinds = break_kinds(VR.PRE / "symbol_guard.tsv")
    exit_fn = make_exit_fn(a.count_only, S.breaks)
    cols = list(BASE_COLS) + [f"{arm}_{k}" for arm, _ in ARMS for k in BLIND_COLS + (() if a.count_only else PRICE_COLS)]
    if not a.count_only:
        cols.insert(len(BASE_COLS), "raw_factor")
    T = {"minutes": Counter(), "dir": Counter(), "split": Counter(), **{f"{arm}_{k}": Counter() for arm, _ in ARMS for k in
         ("outcome", "reason", "order_kind", "stop_check", "seat_bucket", "fill_bucket", "holds", "width", "reprices", "lookback", "missed_slot", "risk_ratio", "half_day", "break_after_E")}}
    T["fwd_end"] = Counter()
    cover, n_rows, widths = [], 0, {arm: [] for arm, _ in ARMS}
    fh = gzip.open(out_rows, "wt", newline="")
    w = csv.writer(fh, delimiter="\t", lineterminator="\n")
    w.writerow(cols)
    for n_d, e in enumerate(days):
        ed = date.fromisoformat(e)
        half = e in X.A.EARLY_CLOSE
        cm = E.HALF_DAY_CLOSE if half else E.N
        rows = by_e[e]
        got = M.get(e, [r["ticker"] for r in rows])
        books = {arm: [] for arm, _ in ARMS}
        base, n_ok = {}, 0
        for r in rows:
            t = r["ticker"]
            mb, state, di = got[t]
            ratio, daily = None, None
            if state == "ok":
                daily = daily_of(S, cal_pos, t, ed)
                mins = {m: b for m, b in VR.minutes_to_dict(mb).items() if m < cm}
                if daily is None:
                    state = "no_daily_bar"
                elif not mins:
                    state = "no_rows"
                else:
                    bars, _c, e_i, _rf = daily
                    ratio, state = E.split_factor(max(b["high"] for b in mins.values()), min(b["low"] for b in mins.values()),
                                                  float(bars.h[e_i]), float(bars.l[e_i]))
                    if state == "rescaled":
                        mins = E.rescale(mins, ratio)
            T["minutes"][state] += 1
            base[t] = {"E": e, "ticker": t, "list_rank": r["list_rank"], "minutes": state, "minutes_dir": di,
                       "split_ratio": ratio, "half_day": int(half), "raw_factor": daily[3] if daily else None,
                       **(fwd_facts(daily, S.breaks.get(t), kinds.get(t, {}), S.D.cal[-1]) if daily else {})}
            if state not in ("ok", "rescaled"):
                continue
            n_ok += 1
            T["dir"][di] += 1
            T["split"][ratio] += 1
            T["fwd_end"][base[t]["fwd_end"]] += 1
            for arm, _slots in ARMS:
                nd = E.NameDay(t, mins, list_level=float(r["level"]), adr20=(float(r["adr20"]) if r["adr20"] else None),
                               vol_bar=float(r["vol_bar"] or 0.0), list_rank=int(r["list_rank"]), close_minute=cm)
                nd.daily = daily
                books[arm].append(nd)
        cover.append((e, len(rows), n_ok))
        for arm, slots in ARMS:
            carried[arm] = E.run_day(e, books[arm], slots=slots, carried=carried[arm], exit_fn=exit_fn, close_minute=cm)
            if a.check_slow:
                slow = []
                for x in books[arm]:
                    y = E.NameDay(x.ticker, x.mins_all, list_level=x.list_level, adr20=x.adr20, vol_bar=x.vol_bar,
                                  list_rank=x.list_rank, close_minute=cm, fast=False)
                    y.daily = x.daily
                    slow.append(y)
                slow_carried[arm] = E.run_day(e, slow, slots=slots, carried=slow_carried[arm], exit_fn=exit_fn, close_minute=cm)
                for x, y in zip(sorted(books[arm], key=E.rank_key), sorted(slow, key=E.rank_key)):
                    assert x.tr == y.tr and x.log == y.log, f"fast != slow on {e} {x.ticker} ({arm})"
                n_slow_checked += len(slow)
        cells = {arm: {x.ticker: arm_cells(x, a.count_only) for x in books[arm]} for arm, _ in ARMS}
        for r in rows:
            t = r["ticker"]
            line = dict(base[t])
            for arm, _ in ARMS:
                c = cells[arm].get(t)
                if c is None:
                    continue
                line.update({f"{arm}_{k}": v for k, v in c.items()})
                T[f"{arm}_outcome"][c["outcome"]] += 1
                T[f"{arm}_missed_slot"][c["missed_slot"]] += 1
                if half:
                    T[f"{arm}_half_day"][c["outcome"]] += 1
                if c["reason"]:
                    T[f"{arm}_reason"][f"{c['outcome']} | {c['reason']}"] += 1
                if c["seat_m"] is not None:
                    T[f"{arm}_order_kind"][c["order_kind"]] += 1
                    T[f"{arm}_seat_bucket"][bucket(c["seat_m"])] += 1
                    T[f"{arm}_reprices"][min(c["reprices"], 3)] += 1
                    T[f"{arm}_lookback"][bool(c["seat_m"] - c["seat_break_m"] > 1)] += 1
                if c["fill_minute"] is not None:
                    T[f"{arm}_fill_bucket"][bucket(c["fill_minute"])] += 1
                    T[f"{arm}_stop_check"][c["stop_check"]] += 1
                    T[f"{arm}_width"]["order of low and fill unknown, low at / under the stop" if c["adverse_stop"] else "low read"] += 1
                    T[f"{arm}_risk_ratio"][risk_bucket(c["risk_ratio"])] += 1
                    if base[t]["break_after_E"]:
                        T[f"{arm}_break_after_E"]["filled name-days with an identity break ahead"] += 1
                    if c["width"] is not None:
                        widths[arm].append(c["width"])
                T[f"{arm}_holds"]["held at least once" if c["holds"] else "never held"] += 1
            w.writerow(["" if line.get(k) is None else line[k] for k in cols])
            n_rows += 1
        if n_d % 100 == 0:
            print(f"  day {n_d + 1}/{len(days)} {e}: {n_rows} rows ({time.time() - t0:.0f}s)", flush=True)
    fh.close()
    if a.carry_out:
        pickle.dump({"first_day": chain_from, "last_day": days[-1], "carried": carried, "stamp": stamp}, open(a.carry_out, "wb"))

    L = [f"own-buys walk - {'COUNT ONLY (no price outcome, no R)' if a.count_only else 'REGISTERED at ' + registered}",
         f"list {os.path.basename(a.list)}: {dict(tally)}",
         f"days {len(days)} ({days[0]} .. {days[-1]}), rows written {n_rows}, extra minute folders {len(a.extra_minutes)}, "
         f"{time.time() - t0:.0f}s" + ("  [COLD BOOK: no positions carried in - slot counts are a crash check only]" if cold else ""),
         f"minute bars: {dict(T['minutes'])}; by folder {dict(T['dir'])}; split rescales {dict((k, v) for k, v in T['split'].items() if k != 1.0)}",
         f"split ratios outside the usual table: {sum(v for k, v in T['split'].items() if k in E.EXTRA_RATIOS)} name-days; "
         f"sessions after the buy day end by: {dict(T['fwd_end'])}",
         "coverage by day (walk rows / with usable minutes): " + ", ".join(f"{e} {n}/{k}" for e, n, k in cover[:12]) + (" ..." if len(cover) > 12 else "")]
    for arm, slots in ARMS:
        L.append(f"--- {arm}_ {'no slot limit' if slots is None else str(slots) + ' slots'} ---")
        for k in ("outcome", "reason", "order_kind", "seat_bucket", "fill_bucket", "stop_check", "width", "risk_ratio", "holds", "missed_slot", "reprices", "lookback", "half_day",
                  "break_after_E"):
            L.append(f"  {k}: {dict(sorted(T[f'{arm}_{k}'].items(), key=lambda kv: str(kv[0])))}")
        ws = sorted(widths[arm])
        if ws:
            L.append(f"  stop width at the fill (fill - stop) / fill: n {len(ws)}, median {ws[len(ws) // 2]:.2%}, "
                     f"p10 {ws[len(ws) // 10]:.2%}, p90 {ws[(len(ws) * 9) // 10]:.2%}")
        if not a.count_only:
            L.append(f"  positions open after the last day: {len(carried[arm])}")
    if not a.count_only:
        L += ["held to the commit: " + ", ".join(f"{k} {v[:12]}" for k, v in stamp["code"].items()), "data: " + json.dumps(stamp["data"]),
              f"code loaded after the check: {sorted(set(code_files()) - set(stamp['code']))}"]
    if a.check_slow:
        L.append(f"every-tick engine == fast engine on {n_slow_checked} name-day books (traces and logs)")
    open(out_txt, "w").write("\n".join(L) + "\n")
    print("\n".join(L), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
