"""HTF BUY-POINT VARIANT recorder (2026-11-29) - NO money, SILENT.

The operator, 2026-11-29 (chat): "Similar to breakouts, we can test variations" - of the high-tight-flag buy
point, especially an early buy inside the flag off an inside day (Leif Soreide's guide,
`docs/methodology/operator_shared_notes.md`, the two 2026-11-29 entries). The offline studies of that day read
the entry day from DAILY bars and could not say whether the fill or the stop came first
(`docs/analysis/htf_inside_day_entry_prereg_2026-11-29.md`: 36-38% of inside-day entries trade through the
inside low the same day). This module is the breakout rule-variant recorder's twin for HTF: RECORD THE PATH, NOT
THE RULES. For every flag the detector names it stores what the stock did, and the offline scorer
(`htf_variant_scorer.py`) replays ANY buy point / stop / exit against the same recorded flags. A variant thought
of next month is scored on every flag already recorded, with no new capture.

WHAT IS STORED (`mi_htf_variant_path`, ONE row per flag, key (ticker, the detector's pole-top date
`pivot_high_date`) - the flag identity the inside-day study used):
  * created the first night the flag reads TIGHTENING or COILED (an "open night");
  * `nights`: the flag's fields each night, by night (stage, base_high, base_low, base_age, sma_10 / sma_20, the
    pole top ...), as the 17:25 flag scan wrote them - every night of that pole top, whatever its stage;
  * `daily`: the daily bars from 60 sessions before the pole top (the pole's own 40-session window is inside it),
    rewritten whole each night;
  * `minutes`: the regular-hours MINUTE bars of every session an order could be working - session S is recorded
    when the flag had an open night on any of the three sessions before S. That covers a break of the flag high
    (the session after an open night) and Soreide's inside-day buy-stop (valid three sessions). The detector's
    flag is 3-25 sessions old, so at most 28 sessions per flag (`MAX_MINUTE_SESSIONS`);
  * after the flag's last minute session (`minute_end_date` = the last open night + 3 sessions) the daily bars
    keep being appended until 121 sessions past it: the 120-session management horizon of an entry on that last
    session, plus one.
  Statuses: `open` (an order could still be working), `ended` (three sessions with no open night under this
  pole top; `end_reason` break / invalidated / loosened / gone), `void_split` (a split executing after the first
  open night that had already moved the stored bars when the row was first written, so the flag's levels and its
  bars are in different frames). An ended flag that reads TIGHTENING / COILED again under the same pole top
  simply re-opens.

THE NIGHT (18:06 ET mon-fri: after the 17:00 nightly bar pull and the 17:25 flag scan; one job, one audit row).
Plumbing REUSED, not copied: the minute fetch is `consolidation_breakout_shadow.fetch_minutes` (the same Alpaca
window call, batching, retry and feed-down stop the breakout recorders use), the calendar / daily bars / splits
are the `cb_*` readers, the split reading is `scale_from_split_rows` / `scale_unmoved` (#704).
  a. FLAGS. The flag scan's rows of the last `LOOKBACK_SESSIONS` (3) nights: a (ticker, pole top) with an open
     night and no row yet is created, dated at its first open night in the window. So a MISSED NIGHT IS
     RECOVERED by the next run (the scan's rows and Alpaca's past minutes are both still there). A flag that the
     scan already read TIGHTENING / COILED BEFORE that window (every flag under way on the deploy night; any flag
     after more than 3 missed nights) is created with `truncated = TRUE`: its earlier sessions' minutes were
     never stored, so the scorer counts the row and does not score it.
  b. NIGHTS + MINUTES. Every path still being written gets its new nights merged (a night already stored is
     never rewritten) and the minutes of each look-back session it needs and does not hold. A ticker whose
     minute batch RAISED, or that the feed answered with no bars, is asked again on the next nights; on the
     last look-back night the session is stored as `null` - a counted gap, never a silent hole (the scorer
     abstains on it rather than fall back to daily bars).
  c. DAILY. The daily bars are re-read whole from `mi_daily_closes` (cut before a missing session) and stored;
     the path is complete 121 sessions after its last minute session. A split after the first open night that
     moved the stored bars stops the path where it stands (`fwd_cut`), keeping what was read before it.
  No flag scan row for tonight = the run is skipped (`no_flag_scan_for_today`); the next night's look-back
  recovers it.

THE LINE. This module is a passive OBSERVER:
  - It writes ONLY `mi_htf_variant_path` (+ `mi_audit_log` through the shared `log_audit_event`). Never
    `mi_flag_candidates`, `mi_flag_breaks`, `mi_htf_breakout_shadow`, `mi_htf_management_shadow`, a trade table
    or `mi_strategies`. `flag_detector`'s detection is not touched and not imported here.
  - It imports NOTHING from `broker/` (deploy gate 5j) and has no order path. Nothing in any entry / sizing /
    order / safeguard / grading path reads this table.
  - SILENT. No Telegram on any night. A crash propagates to `audit_wrap`, whose `notify_job_failure` is the one
    page.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import Counter, defaultdict
from datetime import date
from typing import Optional

from agents.market_intelligence import consolidation_breakout as cb
from agents.market_intelligence.consolidation_breakout_shadow import _json_safe, _public, fetch_minutes, moved_splits
from agents.market_intelligence.db import (
    HVP_NIGHT_COLS,
    HVP_OPEN_STAGES,
    HVP_STATUS_ENDED,
    HVP_STATUS_OPEN,
    HVP_STATUS_VOID_SPLIT,
    cb_get_calendar,
    cb_get_splits_after,
    cb_get_ticker_bars,
    hvp_cut,
    hvp_get_flag_rows,
    hvp_get_keys,
    hvp_get_live_paths,
    hvp_get_prior_open_keys,
    hvp_insert_paths,
    hvp_merge_minutes,
    hvp_scan_exists,
    hvp_update_paths,
    log_audit_event,
    scale_from_split_rows,
    scale_unmoved,
)
from agents.market_intelligence.execution_client import get_data_feed_name

logger = logging.getLogger(__name__)

JOB_ID = "htf_variant_recorder"
AUDIT_RUN_EVENT = "htf_variant_recorder_run"
AUDIT_ERROR_EVENT = "htf_variant_recorder_error"
BUDGET_S = 600                    # fail open past this; every step is idempotent, the next night continues

LOOKBACK_SESSIONS = 3             # the last 3 nights are re-read (the catch-up of a missed night + the retries)
CALENDAR_SESSIONS = 400
ORDER_SESSIONS = 3                # an order off an open night can work the next 3 sessions (the inside-day buy-stop)
MAX_MINUTE_SESSIONS = 28          # the detector's flag is at most 25 sessions old, + the 3 an order outlives it
FWD_SESSIONS = cb.EXIT_HORIZON    # 120: the management replay's horizon after an entry (= the breakout setup's)
FWD_STORE = FWD_SESSIONS + 1      # daily sessions kept after the last minute session
PRE_SESSIONS = 60                 # daily bars kept before the pole top (its 40-session pole window + the averages)
STALE_MARGIN_SESSIONS = 10        # a path still incomplete this long after its horizon is no longer re-read (a data hole)
TICKER_CHUNK = 200

STATUS_OPEN, STATUS_ENDED, STATUS_VOID_SPLIT = HVP_STATUS_OPEN, HVP_STATUS_ENDED, HVP_STATUS_VOID_SPLIT
OPEN_STAGES = HVP_OPEN_STAGES
END_BREAK, END_INVALIDATED, END_LOOSENED, END_GONE = "break", "invalidated", "loosened", "gone"


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 1. Pure
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def night_fields(frow: dict) -> dict:
    """One night of a flag, as the flag scan wrote it (plain JSON)."""
    return _json_safe({c: frow.get(c) for c in HVP_NIGHT_COLS})


def _nights_of(path: dict) -> dict:
    n = path.get("nights")
    if isinstance(n, (str, bytes, bytearray)):
        n = json.loads(n)
    return {date.fromisoformat(k): v for k, v in (n or {}).items()}


def open_nights(nights: dict) -> list:
    return sorted(d for d, v in nights.items() if (v or {}).get("stage") in OPEN_STAGES)


def minute_sessions(open_days: list, cal: list, cal_index: dict) -> list:
    """Every session an order off an open night could be working: the `ORDER_SESSIONS` sessions after each open
    night, in calendar order (sessions that have not happened yet are simply not in `cal`)."""
    out = set()
    for d in open_days:
        i = cal_index.get(d)
        if i is not None:
            out.update(cal[i + 1:i + 1 + ORDER_SESSIONS])
    return sorted(out)


def end_reason(nights: dict, last_open: date) -> str:
    """Why an ended flag stopped being open, from the nights after its last open one."""
    later = [(v or {}).get("stage") for d, v in sorted(nights.items()) if d > last_open]
    if "TRIGGERED" in later:
        return END_BREAK
    if "INVALIDATED" in later:
        return END_INVALIDATED
    return END_LOOSENED if later else END_GONE       # gone = no row under this pole top (re-anchored / off the universe)


def state_of(nights: dict, today: date, cal: list, cal_index: dict) -> dict:
    """{last_open_date, status, end_reason, minute_end_date} from the nights held so far. The flag is `ended` once
    `ORDER_SESSIONS` sessions have passed since its last open night (one held or missing night is not an end)."""
    last_open = open_nights(nights)[-1]
    i = cal_index[last_open]
    if cal_index[today] - i < ORDER_SESSIONS:
        return {"last_open_date": last_open, "status": STATUS_OPEN, "end_reason": None, "minute_end_date": None}
    return {"last_open_date": last_open, "status": STATUS_ENDED, "end_reason": end_reason(nights, last_open),
            "minute_end_date": cal[i + ORDER_SESSIONS]}


def daily_json(rows: list) -> dict:
    """[(date, o, h, l, c, v), ...] oldest first -> {d, o, h, l, c, v} arrays (plain JSON)."""
    return _json_safe({"d": [r[0] for r in rows], "o": [float(r[1]) for r in rows], "h": [float(r[2]) for r in rows],
                       "l": [float(r[3]) for r in rows], "c": [float(r[4]) for r in rows],
                       "v": [float(r[5]) for r in rows]})


def minutes_json(mb: "cb.MinuteBars") -> dict:
    return _json_safe({"m": [int(x) for x in mb.minute], "o": mb.o.tolist(), "h": mb.h.tolist(), "l": mb.l.tolist(),
                       "c": mb.c.tolist(), "v": mb.v.tolist()})


def _usable(bar) -> bool:
    return bar is not None and all(x is not None for x in bar[1:6])


def daily_window(rows: list, first_scan: date, last_wanted: Optional[date], cal_index: dict) -> tuple:
    """(rows kept, cut) from a ticker's daily rows [(date, o, h, l, c, v), ...]: the usable bars on calendar
    sessions, CUT before the first session missing after the first open night (a hole inside the replay window
    would shift every later bar), and capped at `last_wanted`. Bars before the first open night may have holes
    (they only feed averages)."""
    recs = [r for r in rows if r[0] in cal_index and _usable(r) and (last_wanted is None or r[0] <= last_wanted)]
    out, cut = [], False
    for r in recs:
        if out and r[0] > first_scan and cal_index[r[0]] - cal_index[out[-1][0]] != 1:
            cut = True
            break
        out.append(r)
    return out, cut


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 2. Step a - tonight's new flags
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _group(frows: list, cal_index: dict) -> dict:
    """{(ticker, pole-top date): {night: flag row}}. A row whose night is not a session of the calendar (a scan
    that ran on a holiday) is dropped: it has no place among the sessions an order is counted in."""
    out: dict = defaultdict(dict)
    for r in frows:
        if r["scan_date"] in cal_index:
            out[(r["ticker"], r["pivot_high_date"])][r["scan_date"]] = r
    return out


def ahead_of(path: dict, today: date) -> bool:
    """True when the row already holds something dated AFTER `today` - the job is being re-run for a past night
    (the #672 recovery pin). Such a row is left exactly as it is: tonight's calendar does not reach its nights."""
    last_bar = path.get("last_bar_date")
    if (last_bar is not None and last_bar > today) or path["first_scan_date"] > today:
        return True
    days = list(_nights_of(path)) + [date.fromisoformat(d) for d in (path.get("minute_days") or [])]
    return any(d > today for d in days)


async def create_paths(today: date, look: list, groups: dict, live_keys: set, out: dict) -> list:
    """Insert a row for every (ticker, pole top) with an open night in the look-back window and no row yet.
    Returns the new paths in the live-path shape, ready for the same night's steps b and c."""
    cands = {k: g for k, g in groups.items()
             if k not in live_keys and any(r["stage"] in OPEN_STAGES for r in g.values())}
    if not cands:
        return []
    have = await hvp_get_keys(sorted({k[0] for k in cands}))
    cands = {k: g for k, g in cands.items() if k not in have}
    if not cands:
        return []
    first_of = {k: min(d for d, r in g.items() if r["stage"] in OPEN_STAGES) for k, g in cands.items()}
    # already open before the window (the deploy night; more than LOOKBACK_SESSIONS missed nights): what its orders
    # did then is not on record, so the row is MARKED and the scorer counts it without scoring it.
    prior = await hvp_get_prior_open_keys(sorted({k[0] for k in cands}), look[0])
    splits = await cb_get_splits_after(sorted({k[0] for k in cands}), min(first_of.values()), today)
    rows, new = [], []
    for key, g in sorted(cands.items()):
        ticker, pivot = key
        first = first_of[key]
        # executing in (first open night, TODAY]: the flag's levels are that night's, the bars are read TONIGHT.
        sp = [s for s in splits.get(ticker, []) if s["execution_date"] > first]
        status = STATUS_OPEN
        if sp:
            scale = scale_from_split_rows(sp)
            if scale is None and first != look[0]:
                out["split_deferred"] += 1                      # not applied yet: judged again tomorrow
                continue
            if scale is None or not scale_unmoved(scale):
                status = STATUS_VOID_SPLIT
        nights = {d.isoformat(): night_fields(r) for d, r in sorted(g.items()) if d >= first}
        fr = g[first]
        rows.append({"ticker": ticker, "pivot_high_date": pivot, "first_scan_date": first, "truncated": key in prior,
                     "last_open_date": max(d for d, r in g.items() if r["stage"] in OPEN_STAGES), "status": status,
                     "pivot_high_price": fr.get("pivot_high_price"), "runup_start_date": fr.get("runup_start_date"),
                     "nights": nights})
        out["truncated_flags"] += key in prior
        if status == STATUS_VOID_SPLIT:
            out["void_split"] += 1
        else:
            new.append({"ticker": ticker, "pivot_high_date": pivot, "first_scan_date": first, "status": status,
                        "end_reason": None, "minute_end_date": None, "nights": dict(nights), "daily_n": 0,
                        "fwd_n": 0, "fwd_cut": None, "last_bar_date": None, "minute_days": []})
    out["new_flags"] += await hvp_insert_paths(rows)
    return new


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 3. Steps b and c - nights, minutes, daily bars of every path still being written
# ═══════════════════════════════════════════════════════════════════════════════════════════════
async def _collect_minutes(needs: dict, look: list, out: dict) -> list:
    """`needs` = {session: [path, ...]} -> the `hvp_merge_minutes` rows. One Alpaca read per session."""
    merged: dict = defaultdict(dict)
    feed = get_data_feed_name()
    for s in sorted(needs):
        paths = needs[s]
        tickers = sorted({p["ticker"] for p in paths})
        if out["minutes_feed_down"]:                            # an earlier session of THIS run found the feed down
            got, errored = {}, set(tickers)
        else:
            got, errored = await fetch_minutes(s, tickers, out)
        last_chance = (s == look[0])
        for p in paths:
            t = p["ticker"]
            mb = None if (t in errored or t not in got) else got[t][0]
            if mb is None:
                out["minutes_deferred"] += 1                    # raised, or no bars: asked again tomorrow ...
                if last_chance:                                 # ... unless this was the last look-back night:
                    merged[(t, p["pivot_high_date"])][s.isoformat()] = None    # a stored gap the scorer can COUNT
                    out["minute_gaps"] += 1
                continue
            merged[(t, p["pivot_high_date"])][s.isoformat()] = minutes_json(mb)
            out["minute_sessions"] += 1
    return [{"ticker": k[0], "pivot_high_date": k[1], "minutes": v, "minutes_feed": feed} for k, v in merged.items()]


async def _advance_one(p: dict, today: date, cal: list, cal_index: dict, look: list, ticker_splits: list,
                       ticker_bars: list, groups: dict, out: dict) -> Optional[tuple]:
    """One flag's night: (its state update, the look-back sessions whose minutes it needs), or None when nothing is
    written tonight (an unapplied split; a split that stops the path)."""
    t, pivot = p["ticker"], p["pivot_high_date"]
    later = [s for s in ticker_splits if s["execution_date"] > p["first_scan_date"]]
    if later:
        scale = scale_from_split_rows(later)
        if scale is None:
            out["split_deferred"] += 1                          # not applied yet: nothing written tonight
            return None
        if not scale_unmoved(scale):
            s = (moved_splits(later) or later)[0]
            await hvp_cut(t, pivot, f"split_{s['split_from']}:{s['split_to']}_on_{s['execution_date']}")
            out["cut_split"] += 1
            return None
    stored = _nights_of(p)
    fresh = {d: night_fields(r) for d, r in groups.get((t, pivot), {}).items()
             if d >= p["first_scan_date"] and d not in stored}
    nights = {**fresh, **stored}
    st = state_of(nights, today, cal, cal_index)
    # the minutes this flag needs from the look-back window and does not hold (a stored null is held)
    held = {date.fromisoformat(d) for d in (p.get("minute_days") or [])}
    want = [s for s in minute_sessions(open_nights(nights), cal, cal_index) if s in look and s not in held]
    room = MAX_MINUTE_SESSIONS - len(held)
    if len(want) > room:
        out["minute_cap"] += len(want) - max(room, 0)
        want = want[:max(room, 0)]
    # the daily bars, whole
    p_i = cal_index[pivot] if pivot in cal_index else cal_index[p["first_scan_date"]]
    end_i = None if st["minute_end_date"] is None else cal_index[st["minute_end_date"]] + FWD_STORE
    last_wanted = None if end_i is None or end_i >= len(cal) else cal[end_i]
    rows = [r for r in ticker_bars if r[0] >= cal[max(0, p_i - PRE_SESSIONS)]]
    kept, cut = daily_window(rows, p["first_scan_date"], last_wanted, cal_index)
    upd = {"ticker": t, "pivot_high_date": pivot, "nights": {d.isoformat(): v for d, v in fresh.items()},
           **st, "daily": None, "daily_n": int(p.get("daily_n") or 0), "fwd_n": int(p.get("fwd_n") or 0),
           "fwd_cut": p.get("fwd_cut"), "complete": False, "last_bar_date": p.get("last_bar_date")}
    if len(kept) < upd["daily_n"]:
        out["daily_would_shrink"] += 1                          # never replace a longer stored path with a shorter read
    elif kept:
        fwd_n = 0 if st["minute_end_date"] is None else sum(1 for r in kept if r[0] > st["minute_end_date"])
        upd.update(daily=daily_json(kept), daily_n=len(kept), fwd_n=fwd_n,
                   fwd_cut="missing_session" if cut else None, last_bar_date=kept[-1][0])
    upd["complete"] = st["status"] == STATUS_ENDED and upd["fwd_n"] >= FWD_STORE
    out["status"][st["status"]] += 1
    if st["status"] == STATUS_ENDED and p.get("status") != STATUS_ENDED:
        out["ended"] += 1
    return upd, want


async def advance_paths(today: date, cal: list, cal_index: dict, look: list, paths: list, groups: dict,
                        out: dict) -> None:
    by_ticker: dict = defaultdict(list)
    for p in paths:
        by_ticker[p["ticker"]].append(p)
    tickers = sorted(by_ticker)
    for lo in range(0, len(tickers), TICKER_CHUNK):
        chunk = tickers[lo:lo + TICKER_CHUNK]
        chunk_paths = [p for t in chunk for p in by_ticker[t]]
        first = min(p["first_scan_date"] for p in chunk_paths)
        splits = await cb_get_splits_after(chunk, first, today)
        pre_start = cal[max(0, min(cal_index[p["pivot_high_date"]] if p["pivot_high_date"] in cal_index
                                   else cal_index[p["first_scan_date"]] for p in chunk_paths) - PRE_SESSIONS)]
        bars: dict = defaultdict(list)
        for r in await cb_get_ticker_bars(chunk, pre_start, today):
            bars[r[0]].append(r[1:])
        updates, needs = [], defaultdict(list)
        for p in chunk_paths:
            try:
                got = await _advance_one(p, today, cal, cal_index, look, splits.get(p["ticker"], []),
                                         bars.get(p["ticker"], []), groups, out)
            except Exception as ex:  # loud-ok: counted, logged, audited as an error row by the job; the other flags still record
                out["path_errors"].append(f"{p['ticker']} {p['pivot_high_date']}: {type(ex).__name__}: {ex}")
                logger.error(f"htf_variant_recorder: flag {p['ticker']} {p['pivot_high_date']} failed: "
                             f"{type(ex).__name__}: {ex}", exc_info=True)
                continue
            if got is None:
                continue
            upd, want = got
            updates.append(upd)
            for sess in want:
                needs[sess].append(p)
        out["path_rows"] += await hvp_update_paths(updates)
        out["completed"] += sum(1 for u in updates if u["complete"])
        out["minute_rows"] += await hvp_merge_minutes(await _collect_minutes(needs, look, out))


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 4. The job
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _new_out(today: date) -> dict:
    return {"date": today.isoformat(), "skipped": None, "timed_out": False, "step_errors": [],
            "live_paths": 0, "new_flags": 0, "truncated_flags": 0, "path_rows": 0, "status": Counter(), "void_split": 0, "ended": 0, "completed": 0,
            "split_deferred": 0, "cut_split": 0, "minute_sessions": 0, "minute_rows": 0, "minutes_deferred": 0,
            "minute_gaps": 0, "minute_cap": 0, "minutes_feed_down": False, "daily_would_shrink": 0,
            "ahead_of_today": 0, "path_errors": [], "wall_s": 0.0}


async def _run_steps(today: date, out: dict) -> Optional[BaseException]:
    cal = await cb_get_calendar(today, CALENDAR_SESSIONS)
    if not cal or cal[-1] != today:
        out["skipped"] = "no_spy_bar_for_today"
        return None
    if len(cal) <= LOOKBACK_SESSIONS + ORDER_SESSIONS:
        out["skipped"] = "calendar_too_short"
        return None
    if not await hvp_scan_exists(today):
        out["skipped"] = "no_flag_scan_for_today"
        return None
    cal_index = {d: i for i, d in enumerate(cal)}
    look = cal[-LOOKBACK_SESSIONS:]
    try:
        stale_before = cal[max(0, len(cal) - (FWD_STORE + STALE_MARGIN_SESSIONS))]
        live = await hvp_get_live_paths(stale_before)
        out["ahead_of_today"] = sum(1 for p in live if ahead_of(p, today))
        paths = [p for p in live if not ahead_of(p, today)
                 and p["first_scan_date"] in cal_index]           # older than the calendar read: left alone
        frows = await hvp_get_flag_rows(look[0], today, sorted({p["ticker"] for p in paths}))
        groups = _group(frows, cal_index)
        paths += await create_paths(today, look, groups, {(p["ticker"], p["pivot_high_date"]) for p in paths}, out)
        out["live_paths"] = len(paths)
        await advance_paths(today, cal, cal_index, look, paths, groups, out)
        if out["path_errors"]:
            await log_audit_event(AUDIT_ERROR_EVENT, f"{today}: {len(out['path_errors'])} of {len(paths)} flag path(s) "
                                  f"failed and were left as they were", json.dumps(out["path_errors"][:20]))
            if len(out["path_errors"]) >= len(paths):            # nothing recorded at all: that is a crash, not a bad row
                raise RuntimeError(f"every flag path failed: {out['path_errors'][0]}")
    except Exception as e:
        out["step_errors"].append(f"{type(e).__name__}: {e}")
        logger.error(f"htf_variant_recorder: the night failed: {e}", exc_info=True)
        return e
    return None


async def run_htf_variant_recorder(today: Optional[date] = None) -> dict:
    """The nightly job body. Returns the run summary. Fails OPEN on the time budget; a crash is re-raised after
    the audit row so `audit_wrap` records the failure (its `notify_job_failure` is the one Telegram)."""
    if today is None:
        from agents.market_intelligence.collector import et_today
        today = et_today()
    out = _new_out(today)
    t0 = time.monotonic()
    first_exc: Optional[BaseException] = None
    try:
        first_exc = await asyncio.wait_for(_run_steps(today, out), timeout=BUDGET_S)
    except asyncio.TimeoutError:
        out["timed_out"] = True
        logger.error(f"htf_variant_recorder: exceeded its {BUDGET_S}s budget - fail-open; the next night continues")
        await log_audit_event(AUDIT_ERROR_EVENT, f"{today}: exceeded its {BUDGET_S}s budget (fail-open; partial results kept)",
                              json.dumps({"budget_s": BUDGET_S, "path_rows": out["path_rows"],
                                          "minute_sessions": out["minute_sessions"]}))
    out["wall_s"] = round(time.monotonic() - t0, 1)
    pub = _public(out)
    if out["skipped"]:
        summary = f"{today}: skipped - {out['skipped']}"
    else:
        summary = (f"{today}: {out['live_paths']} flag path(s) being written ({out['new_flags']} new, {out['ended']} "
                   f"ended, {out['completed']} completed); {out['minute_sessions']} minute session(s) stored, "
                   f"{out['minutes_deferred']} waiting on minutes, {out['minute_gaps']} stored as a gap; "
                   f"{out['wall_s']}s"
                   + (f"; {out['truncated_flags']} new flag(s) already open before this window (marked, not scored)"
                      if out["truncated_flags"] else "")
                   + (f"; {out['ahead_of_today']} row(s) newer than this date left alone" if out["ahead_of_today"] else "")
                   + (f"; {len(out['path_errors'])} FLAG PATH ERROR(S)" if out["path_errors"] else "")
                   + (f"; ERROR: {out['step_errors']}" if out["step_errors"] else ""))
    try:
        await log_audit_event(AUDIT_RUN_EVENT, summary, json.dumps(pub))
    except Exception as ex:  # loud-ok: log_audit_event self-catches; the rows are already durable
        logger.warning(f"htf_variant_recorder audit emit failed (non-fatal): {ex}")
    if first_exc is not None:
        raise first_exc
    return pub
