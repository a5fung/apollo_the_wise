"""Breakout RULE-VARIANT recorder (2026-11-29) - NO money, SILENT.

The operator, 2026-11-29 (chat):

    "instead of going in circles, we should run parellel paper trades ... multiple variations of the rules, the best
    ones we have and run them all in parallel and refine them in parallel so we cna collect data for multiple
    candidates and improve until we settle on one; instead of keep testing and updating one paper setup."

Real paper orders cannot do that: ONE paper account, 5 slots shared by every paper strategy, one buying power. So
the variants run on RECORDED PRICES instead. This module follows `exit_path_shadow.py`'s principle - RECORD THE PATH,
NOT THE RULES: for every name on last night's breakout v1 list it stores what the stock did, and the offline scorer
(`breakout_variant_scorer.py`) replays ANY variant (which names, what order, how many slots, where it buys, where it
stops, how it sells) against the same recorded days. A variant thought of next month is scored on every day already
recorded, with no new capture.

WHAT IS STORED (`mi_breakout_variant_path`, one row per list night D x list name, key (scan_date, ticker)):
  * the list row as it stood that night: list_rank, the three scores and their ranks, dollar_vol20, level, adr20,
    the narrow reading, every gate (`gates`), and the setup version it was listed under;
  * a name whose next session E traded THROUGH its list level (`cb.breaks_out`: E's daily high above the level - a
    superset of every entry variant, whose level is max(opening-range high, list level)): status `recorded`, with
    E's regular-hours MINUTE bars, the daily bars up to D (the trails' averages need them) and, appended every night
    after, the daily bars after E up to 121 sessions (the setup's 120-session horizon `cb.EXIT_HORIZON` + the next open a trail sale on
    session 120 fills at);
  * a name that did not break: status `no_break`, E's daily bar, NO minute or forward bars - the selection variants
    still see the whole field that night.
  Other statuses: `no_minutes` (Alpaca answered with no bars; retried on the look-back nights), `no_daily_bar` (no
  bar for E in mi_daily_closes yet; retried), `void_split` (a split executing after D that has moved the
  stored bars by the night the row is written - between D and E, or after E on a catch-up / retry night - so the
  level and the bars are in different frames).

THE NIGHT (17:59 ET mon-fri, after the close, the 17:00 nightly bar pull and the 17:48 / 17:55 breakout jobs; one job,
one audit row). Plumbing REUSED, not copied: the minute fetch is `consolidation_breakout_shadow.fetch_minutes`
(`collector.get_alpaca_minute_bars_window`, batched, a raised batch asked once more, a down feed not asked again), the
calendar / daily bars / splits are the `cb_*` readers that shadow uses, the split reading is
`scale_from_split_rows` / `scale_unmoved` (#704).
  a. PATHS. For each of the last `LOOKBACK_SESSIONS` (3) sessions E: the list of the session before it. Names with no
     row yet, or a retryable one, are judged and written. So a MISSED NIGHT IS RECOVERED by the next run (Alpaca
     serves past days' minutes), and a good row is never overwritten (`BVP_PATH_UPSERT_SQL`'s WHERE).
     A ticker whose minute batch RAISED gets no row tonight (it is asked again tomorrow); on the last look-back
     night it is written `no_minutes`, so a name the feed never served is a counted gap, not a missing row.
  b. FORWARD. Every `recorded` row not yet complete: its daily bars after E are re-read whole from mi_daily_closes
     (`cb.forward_window`: cut before a missing session) and stored; complete at 121. A split after E that moved the
     stored bars stops the path where it stands (`fwd_cut`), keeping the forward bars read before it.

THE LINE. This module is a passive OBSERVER:
  - It writes ONLY `mi_breakout_variant_path` (+ `mi_audit_log` through the shared `log_audit_event`). Never a trade
    table, never `mi_strategies`, never `mi_breakout_v1_list`.
  - It imports NOTHING from `broker/` (deploy gate 5j) and has no order path. The paper breakout book
    (`broker/breakout_v1_entry.py`) does not read this table; nothing in any entry / sizing / order / safeguard /
    grading path does.
  - SILENT. No Telegram on any night. A crash propagates to `audit_wrap`, whose `notify_job_failure` is the one page.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Optional

import numpy as np

from agents.market_intelligence import consolidation_breakout as cb
from agents.market_intelligence.consolidation_breakout_shadow import _json_safe, fetch_minutes, moved_splits
from agents.market_intelligence.db import (
    BVP_RETRYABLE_STATUSES,
    BVP_STATUS_RECORDED,
    bvp_cut_forward,
    bvp_get_list_rows,
    bvp_get_open_paths,
    bvp_get_states,
    bvp_update_forward,
    bvp_upsert_paths,
    cb_get_calendar,
    cb_get_splits_after,
    cb_get_ticker_bars,
    log_audit_event,
    scale_from_split_rows,
    scale_unmoved,
)
from agents.market_intelligence.execution_client import get_data_feed_name
from agents.market_intelligence.setup_versions import BREAKOUT_V1, setup_version_for_row

logger = logging.getLogger(__name__)

JOB_ID = "breakout_variant_recorder"
AUDIT_RUN_EVENT = "breakout_variant_recorder_run"
AUDIT_ERROR_EVENT = "breakout_variant_recorder_error"
BUDGET_S = 600                    # fail open past this; every step is idempotent, the next night continues

LOOKBACK_SESSIONS = 3             # E = each of the last 3 sessions (the catch-up of a missed night + the retries)
CALENDAR_SESSIONS = 400
FWD_SESSIONS = cb.EXIT_HORIZON    # the scorer's horizon = the setup's registered one (120): sessions after E an exit may run
FWD_STORE = FWD_SESSIONS + 1      # + the next open a trail sale on the horizon session fills at (`cb.walk_exit`'s contract)
PRE_SESSIONS = 60                 # daily bars up to D kept on the row (the 20-day trail needs 20 closes ending at E's)
PRE_BACK_DAYS = 100               # calendar days read to get them (the shadow's `EXIT_CLOSES_BACK_DAYS`)
STALE_MARGIN_SESSIONS = 10        # a path still incomplete this long after its horizon is no longer re-read (a data hole)
FWD_TICKER_CHUNK = 200

STATUS_RECORDED = BVP_STATUS_RECORDED
STATUS_NO_BREAK = "no_break"
STATUS_NO_MINUTES = "no_minutes"
STATUS_NO_DAILY_BAR = "no_daily_bar"
STATUS_VOID_SPLIT = "void_split"
LIST_COPY_COLS = ("list_rank", "level", "adr20", "vol_bar", "close", "rs_best", "pick_score", "order_score",
                  "dollar_vol20", "rank_pick_model", "rank_order_score", "rank_dollar_volume", "ranked_by", "grade")


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 1. Pure
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _gates_of(lrow: dict) -> dict:
    g = lrow.get("gates")
    if isinstance(g, (str, bytes, bytearray)):
        try:
            g = json.loads(g)
        except Exception:  # loud-ok: an unparsable gates blob is stored as empty; the row still records its prices
            g = None
    return g if isinstance(g, dict) else {}


def list_fields(lrow: dict, e: date) -> dict:
    """The path row's copy of one list row (the night's ranks, scores, level, narrow reading, gates, setup version)."""
    gates = _gates_of(lrow)
    out = {"scan_date": lrow["scan_date"], "ticker": lrow["ticker"], "break_date": e, "broke": False,
           "narrow": gates.get("narrow") if isinstance(gates.get("narrow"), dict) else None, "gates": gates,
           "setup_version": setup_version_for_row(BREAKOUT_V1, gates.get("setup_version"), lrow["scan_date"]),
           "e_bar": None, "minutes": None, "minutes_feed": None, "pre_bars": None}
    out.update({c: lrow.get(c) for c in LIST_COPY_COLS})
    return out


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


def classify(lrow: dict, e_bar) -> str:
    """`no_daily_bar` | `no_break` | `broke` for one list row against E's daily bar (date, o, h, l, c, v)."""
    if not _usable(e_bar) or lrow.get("level") is None:
        return STATUS_NO_DAILY_BAR
    return "broke" if cb.breaks_out(float(e_bar[2]), float(lrow["level"])) else STATUS_NO_BREAK


def forward_from(rows: list, break_date: date, cal_index: dict) -> tuple:
    """(fwd rows, cut) for a ticker's daily rows [(date, o, h, l, c, v), ...] from E on: the sessions AFTER E, at most
    `FWD_STORE`, cut before the first missing session (`cb.forward_window`). Raises LookupError when E's own bar is
    not the first usable row."""
    recs = [r for r in rows if r[0] >= break_date and r[0] in cal_index and _usable(r)]
    if not recs or recs[0][0] != break_date:
        raise LookupError(f"break-day bar {break_date} missing")
    bars = cb.daily_bars_from_arrays([r[0] for r in recs], *[[r[k] for r in recs] for k in (1, 2, 3, 4, 5)])
    cidx = np.asarray([cal_index[d] for d in bars.dates], dtype=np.int64)
    fwd, cut = cb.forward_window(bars, cidx, 0, FWD_SESSIONS)
    return recs[1:1 + len(fwd)], cut


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 2. Step a - the paths of one breakout day
# ═══════════════════════════════════════════════════════════════════════════════════════════════
async def record_day(e: date, d: date, today: date, out: dict, *, oldest: bool) -> None:
    lrows = await bvp_get_list_rows(d)
    if not lrows:
        out["days_without_list"].append(e.isoformat())
        return
    states = await bvp_get_states(d)
    todo = [r for r in lrows if states.get(r["ticker"]) is None or states[r["ticker"]] in BVP_RETRYABLE_STATUSES]
    out["list_rows"] += len(lrows)
    if not todo:
        return
    tickers = sorted({r["ticker"] for r in todo})
    e_bars = {r[0]: r[1:] for r in await cb_get_ticker_bars(tickers, e, e)}
    # executing in (D, TODAY]: the level is D's, the bars are read TONIGHT. On a catch-up / retry night (E before
    # today) a split that executed AFTER E has already re-scaled E's stored bar and the bars before it, so the
    # window must run to the night of the read, not to E (review 2026-11-29: a wrong, permanent `no_break`).
    splits = await cb_get_splits_after(tickers, d, today)
    rows, broke = [], []
    for lrow in todo:
        t = lrow["ticker"]
        row = list_fields(lrow, e)
        sp = splits.get(t) or []
        if sp:
            scale = scale_from_split_rows(sp)
            if scale is None and not oldest:
                out["split_deferred"] += 1                      # not applied yet: judged again tomorrow
                continue
            if scale is None or not scale_unmoved(scale):
                rows.append(dict(row, status=STATUS_VOID_SPLIT))
                continue
        bar = e_bars.get(t)
        verdict = classify(lrow, bar)
        if verdict == STATUS_NO_DAILY_BAR:
            rows.append(dict(row, status=STATUS_NO_DAILY_BAR))
            continue
        row["e_bar"] = _json_safe({"o": float(bar[1]), "h": float(bar[2]), "l": float(bar[3]), "c": float(bar[4]),
                                   "v": float(bar[5])})
        if verdict == STATUS_NO_BREAK:
            rows.append(dict(row, status=STATUS_NO_BREAK))
            continue
        row["broke"] = True
        broke.append(row)
    if broke:
        b_tickers = sorted({r["ticker"] for r in broke})
        if out["minutes_feed_down"]:                            # an earlier day of THIS run found the feed down
            minutes, errored = {}, set(b_tickers)
        else:
            minutes, errored = await fetch_minutes(e, b_tickers, out)
        pre: dict = defaultdict(list)
        for r in await cb_get_ticker_bars(b_tickers, d - timedelta(days=PRE_BACK_DAYS), d):
            if _usable(r[1:]):
                pre[r[0]].append(r[1:])
        feed = get_data_feed_name()
        for row in broke:
            t = row["ticker"]
            if t in errored or t not in minutes:
                out["minutes_deferred"] += 1                    # the batch raised: asked again tomorrow ...
                if oldest:                                      # ... unless this was the last look-back night:
                    rows.append(dict(row, status=STATUS_NO_MINUTES))    # a row, so the scorer can COUNT the gap
                continue
            mb, _state = minutes[t]
            if mb is None:
                rows.append(dict(row, status=STATUS_NO_MINUTES))
                continue
            rows.append(dict(row, status=STATUS_RECORDED, minutes=minutes_json(mb), minutes_feed=feed,
                             pre_bars=daily_json(pre[t][-PRE_SESSIONS:])))
    for r in rows:
        out["status"][r["status"]] += 1
    out["path_rows"] += await bvp_upsert_paths(rows)


async def record_paths(today: date, cal: list, cal_index: dict, out: dict) -> None:
    days = [(cal[i], cal[i - 1]) for i in range(max(1, len(cal) - LOOKBACK_SESSIONS), len(cal))]
    for k, (e, d) in enumerate(days):
        await record_day(e, d, today, out, oldest=(k == 0))


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 3. Step b - the forward daily bars
# ═══════════════════════════════════════════════════════════════════════════════════════════════
async def append_forward(today: date, cal: list, cal_index: dict, out: dict) -> None:
    stale_before = cal[max(0, len(cal) - (FWD_STORE + STALE_MARGIN_SESSIONS))]
    paths = await bvp_get_open_paths(stale_before)
    out["fwd_open"] = len(paths)
    by_ticker: dict = defaultdict(list)
    for p in paths:
        by_ticker[p["ticker"]].append(p)
    tickers = sorted(by_ticker)
    for lo in range(0, len(tickers), FWD_TICKER_CHUNK):
        chunk = tickers[lo:lo + FWD_TICKER_CHUNK]
        first = min(p["break_date"] for t in chunk for p in by_ticker[t])
        bars: dict = defaultdict(list)
        for r in await cb_get_ticker_bars(chunk, first, today):
            bars[r[0]].append(r[1:])
        splits = await cb_get_splits_after(chunk, first, today)
        updates = []
        for t in chunk:
            for p in by_ticker[t]:
                later = [s for s in splits.get(t, []) if s["execution_date"] > p["break_date"]]
                if later:
                    scale = scale_from_split_rows(later)
                    if scale is None:
                        out["fwd_split_deferred"] += 1          # not applied yet: nothing appended tonight
                        continue
                    if not scale_unmoved(scale):
                        s = (moved_splits(later) or later)[0]
                        await bvp_cut_forward(p["scan_date"], t,
                                              f"split_{s['split_from']}:{s['split_to']}_on_{s['execution_date']}")
                        out["fwd_cut_split"] += 1
                        continue
                try:
                    fwd, cut = forward_from(bars.get(t, []), p["break_date"], cal_index)
                except Exception as ex:  # loud-ok: counted + logged; the path keeps what it has and is re-read tomorrow
                    out["fwd_errors"] += 1
                    logger.error(f"breakout_variant_recorder: forward bars {t} E={p['break_date']} failed: "
                                 f"{type(ex).__name__}: {ex}")
                    continue
                if len(fwd) < int(p.get("fwd_n") or 0):
                    out["fwd_would_shrink"] += 1                # never replace a longer stored path with a shorter read
                    continue
                updates.append({"scan_date": p["scan_date"], "ticker": t, "fwd_bars": daily_json(fwd),
                                "fwd_n": len(fwd), "fwd_cut": "missing_session" if cut else None,
                                "complete": len(fwd) >= FWD_STORE,
                                "last_bar_date": fwd[-1][0] if fwd else p["break_date"]})
        out["fwd_rows"] += await bvp_update_forward(updates)
        out["fwd_completed"] += sum(1 for u in updates if u["complete"])


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# 4. The job
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _new_out(today: date) -> dict:
    return {"date": today.isoformat(), "skipped": None, "timed_out": False, "step_errors": [],
            "days_without_list": [], "list_rows": 0, "path_rows": 0, "status": Counter(), "split_deferred": 0,
            "minutes_deferred": 0, "minutes_feed_down": False,
            "fwd_open": 0, "fwd_rows": 0, "fwd_completed": 0, "fwd_cut_split": 0, "fwd_split_deferred": 0,
            "fwd_would_shrink": 0, "fwd_errors": 0, "wall_s": 0.0}


async def _run_steps(today: date, out: dict) -> Optional[BaseException]:
    """Paths first (tonight's minutes), then the forward bars; each step isolated, the FIRST failure returned so the
    caller re-raises it after the audit row."""
    cal = await cb_get_calendar(today, CALENDAR_SESSIONS)
    if not cal or cal[-1] != today:
        out["skipped"] = "no_spy_bar_for_today"
        return None
    cal_index = {d: i for i, d in enumerate(cal)}
    first_exc: Optional[BaseException] = None
    for name, step in (("paths", record_paths), ("forward", append_forward)):
        try:
            await step(today, cal, cal_index, out)
        except Exception as e:
            out["step_errors"].append(f"{name}: {type(e).__name__}: {e}")
            logger.error(f"breakout_variant_recorder: step '{name}' failed: {e}", exc_info=True)
            first_exc = first_exc or e
    return first_exc


def _public(out: dict) -> dict:
    return _json_safe({k: (dict(v) if isinstance(v, Counter) else v) for k, v in out.items()})


async def run_breakout_variant_recorder(today: Optional[date] = None) -> dict:
    """The nightly job body. Returns the run summary. Fails OPEN on the time budget; a step's crash is re-raised
    after the audit row so `audit_wrap` records the failure (its `notify_job_failure` is the one Telegram)."""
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
        logger.error(f"breakout_variant_recorder: exceeded its {BUDGET_S}s budget - fail-open; the next night continues")
        await log_audit_event(AUDIT_ERROR_EVENT, f"{today}: exceeded its {BUDGET_S}s budget (fail-open; partial results kept)",
                              json.dumps({"budget_s": BUDGET_S, "path_rows": out["path_rows"], "fwd_rows": out["fwd_rows"]}))
    out["wall_s"] = round(time.monotonic() - t0, 1)
    pub = _public(out)
    if out["skipped"]:
        summary = f"{today}: skipped - {out['skipped']}"
    else:
        summary = (f"{today}: {out['path_rows']} path row(s) {dict(out['status'])} from {out['list_rows']} list row(s) "
                   f"over the last {LOOKBACK_SESSIONS} sessions; {out['minutes_deferred']} waiting on minutes; forward bars "
                   f"refreshed on {out['fwd_rows']} of {out['fwd_open']} open path(s), {out['fwd_completed']} completed; "
                   f"{out['wall_s']}s" + (f"; STEP ERRORS: {out['step_errors']}" if out["step_errors"] else ""))
    try:
        await log_audit_event(AUDIT_RUN_EVENT, summary, json.dumps(pub))
    except Exception as ex:  # loud-ok: log_audit_event self-catches; the rows are already durable
        logger.warning(f"breakout_variant_recorder audit emit failed (non-fatal): {ex}")
    if first_exc is not None:
        raise first_exc
    return pub
