"""BOOK — the day's trades and open positions for the 16:55 ET close message, read from the database.

Until 2027-01-01 `broker/live_tracker.send_live_trade_summary` built this text in the execution
container and buffered it there, while the message is assembled in the intelligence container: BOOK was
in 0 of December's 22 close messages. The layout is that function's, unchanged; what it asked the
broker for now comes from what the execution jobs wrote down today:

  price, open profit   last regular-session minute bar in `mi_intraday_bars` (the path recorder keeps
                       every open position of both books; its final sweep is 16:10 ET)
  account              `mi_account_equity_snapshots` (16:12 ET), dated when it is not today's

An unknown price prints as "?" with no profit figure. Every query is filtered by `account_mode`.
Read-only: nothing here writes trade state or talks to the broker.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, time, timedelta

from agents.market_intelligence.broker.skip_reasons import SETUP_ACCOUNT_FETCH_FAILED, humanize
from agents.market_intelligence.db import get_pool
from shared.dates import _ET

logger = logging.getLogger(__name__)

# The 16:45 trade update moves stops, advances day counts and can book a close, so BOOK waits for it.
# 16:55 + 5 minutes is the longest the close message is held.
UPDATE_WAIT_S = 300
UPDATE_POLL_S = 15
STALE_BAR = timedelta(minutes=30)       # an older last bar prints with its time
MAX_FILTERED_ROWS = 6       # above this, routine filtered stocks are counted per reason instead of listed
MAX_FAULT_ROWS = 12         # faults keep their full text up to here; past it every ticker is still named
_ROUTINE_CATEGORIES = ("filter", "setup", "window", "block")


async def trade_update_note(run_day: date) -> "str | None":
    """None once today's 16:45 trade update has completed; otherwise the line that says it has not."""
    from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
    if not LIVE_TRADING_ENABLED:
        return "⚠️ Trading is switched off, so the 16:45 trade update did not run."
    day_start = datetime.combine(run_day, time(0), tzinfo=_ET)
    waited = 0
    while True:
        pool = await get_pool()
        async with pool.acquire() as conn:
            run = await conn.fetchrow("""
                SELECT status, rows_written FROM mi_job_runs
                WHERE job_id = 'live_position_update' AND started_at >= $1 AND started_at < $2
                ORDER BY started_at DESC LIMIT 1
            """, day_start, day_start + timedelta(days=1))
        if run is None or run["status"] != "running" or waited >= UPDATE_WAIT_S:
            break
        await asyncio.sleep(UPDATE_POLL_S)
        waited += UPDATE_POLL_S
    stale = "day counts, stops and closes below may be from before it."
    if run is None:
        return f"⚠️ The 16:45 trade update did not run today; {stale}"
    if run["status"] == "running":
        return f"⚠️ The 16:45 trade update is still running; {stale}"
    # the job handles (and pages) its own failure, so "success" without a count is a failed update
    if run["status"] != "success" or run["rows_written"] is None:
        return f"⚠️ The 16:45 trade update did not complete; {stale}"
    return None


async def _gather_mode(conn, mode: str, today: date) -> dict:
    """One account's slice of the day. Every query is filtered by account_mode so paper and live
    never bleed together."""
    stats = await conn.fetchrow("""
        SELECT
            COUNT(*) FILTER (WHERE status NOT IN ('skipped','cancelled','order_failed')) as total,
            COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl > 0) as winners,
            COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl <= 0) as losers,
            COALESCE(SUM(total_pnl) FILTER (WHERE status = 'closed'), 0) as realized_pnl
        FROM mi_live_trades WHERE account_mode = $1
    """, mode)
    open_trades = await conn.fetch("""
        SELECT ticker, entry_price, remaining_shares, stop_price, hold_days,
               partial_taken, total_pnl
        FROM mi_live_trades
        WHERE status = 'filled' AND remaining_shares > 0 AND account_mode = $1
        ORDER BY alert_date ASC
    """, mode)
    closes = await conn.fetch("""
        SELECT ticker, total_pnl, hold_days FROM mi_live_trades
        WHERE status = 'closed' AND account_mode = $2
          AND (closed_at AT TIME ZONE 'America/New_York')::date = $1
    """, today, mode)
    entries = await conn.fetch("""
        SELECT ticker, entry_price, entry_shares FROM mi_live_trades
        WHERE alert_date = $1 AND account_mode = $2 AND status IN ('filled', 'order_placed')
    """, today, mode)
    skipped = await conn.fetch("""
        SELECT ticker, skip_reason, status FROM mi_live_trades
        WHERE alert_date = $1 AND account_mode = $2
          AND status IN ('skipped', 'cancelled', 'order_failed')
    """, today, mode)
    equity = await conn.fetchrow("""
        SELECT equity, snapshot_date FROM mi_account_equity_snapshots
        WHERE account_mode = $1 AND snapshot_date <= $2
        ORDER BY snapshot_date DESC LIMIT 1
    """, mode, today)
    return {"stats": stats, "open": open_trades, "closes": closes,
            "entries": entries, "skipped": skipped, "equity": equity}


async def _last_bars(conn, tickers: list[str], today: date, session_close: datetime) -> dict:
    """{ticker: last regular-session minute bar of `today`}. Bounded by the session's own close: on a
    half day the recorder keeps storing after-hours bars until 16:00."""
    if not tickers:
        return {}
    rows = await conn.fetch("""
        SELECT DISTINCT ON (ticker) ticker, close, bar_time FROM mi_intraday_bars
        WHERE ticker = ANY($1::text[]) AND bar_time >= $2 AND bar_time < $3
        ORDER BY ticker, bar_time DESC
    """, tickers, datetime.combine(today, time(9, 30), tzinfo=_ET), session_close)
    return {r["ticker"]: r for r in rows}


def _has_activity(d: dict) -> bool:
    return bool(d["entries"] or d["closes"] or d["skipped"] or d["open"]
                or (d["stats"]["total"] and d["stats"]["total"] > 0))


def _equity(d: dict, today: date) -> "str | None":
    row = d["equity"]
    if row is None:
        return None
    dated = "" if row["snapshot_date"] == today else f" (as of {row['snapshot_date']:%m-%d})"
    return f"${float(row['equity']):,.0f}{dated}"


def _open_line(t: dict, bar: "dict | None", session_close: datetime) -> str:
    entry_str = f"${t['entry_price']:.2f}" if t["entry_price"] else "?"
    partial = " ½" if t["partial_taken"] else ""
    if bar is None or not t["entry_price"]:
        return f"  ⚪ {t['ticker']} {entry_str}→? · {t['hold_days']}d{partial}"
    price = float(bar["close"])
    at = ("" if bar["bar_time"] >= session_close - STALE_BAR
          else f" (at {bar['bar_time'].astimezone(_ET):%H:%M} ET)")
    unrealized = (price - float(t["entry_price"])) * float(t["remaining_shares"])
    emoji = "🟢" if unrealized > 0 else "🔴" if unrealized < 0 else "⚪"
    return (f"  {emoji} {t['ticker']} {entry_str}→${price:.2f}{at} "
            f"${unrealized:+,.0f} · {t['hold_days']}d{partial}")


def _record(stats: dict) -> "str | None":
    closed = (stats["winners"] or 0) + (stats["losers"] or 0)
    if not closed:
        return None
    return (f"{stats['winners']}W/{stats['losers']}L ({stats['winners'] / closed * 100:.0f}%) · "
            f"${float(stats['realized_pnl']):+,.2f}")


def _is_routine(t) -> bool:
    """A rule turned the stock down. Anything else (an order that failed, a broker or data fault, a reason
    we do not recognise) is a fault and is always named."""
    reason = t["skip_reason"] or ""
    return (t["status"] != "order_failed" and not reason.startswith(SETUP_ACCOUNT_FETCH_FAILED)
            and (not reason or reason.split(":", 1)[0] in _ROUTINE_CATEGORIES))


def _filtered_lines(skipped: list) -> list[str]:
    """Each stock with its full reason while the list is short. On a busy day (182 rows across both books on
    2026-12-31) faults are still listed one by one and only the routine rows become one line per reason."""
    def line(t) -> str:
        return f"  ⊘ {t['ticker']}: {humanize(t['skip_reason'])}"
    if len(skipped) <= MAX_FILTERED_ROWS:
        return ["*Filtered today:*"] + [line(t) for t in skipped]
    faults = [t for t in skipped if not _is_routine(t)]
    lines = [f"*Filtered today ({len(skipped)}):*"] + [line(t) for t in faults[:MAX_FAULT_ROWS]]
    if faults[MAX_FAULT_ROWS:]:
        lines.append(f"  ⊘ {len(faults) - MAX_FAULT_ROWS} more that failed: "
                     + ", ".join(dict.fromkeys(t["ticker"] for t in faults[MAX_FAULT_ROWS:])))
    groups: dict[str, list[str]] = {}
    for t in skipped:
        if _is_routine(t):      # category:code only - the detail after it differs per stock
            label = humanize(":".join((t["skip_reason"] or "").split(":", 2)[:2]))
            groups.setdefault(label, []).append(t["ticker"])
    for label, names in sorted(groups.items(), key=lambda g: -len(g[1])):
        unique = list(dict.fromkeys(names))
        more = f" +{len(unique) - 3}" if len(unique) > 3 else ""
        lines.append(f"  ⊘ {len(names)} · {label}: {', '.join(unique[:3])}{more}")
    return lines


def render_book(data: dict, bars: dict, today: date, session_close: datetime) -> str:
    """The live book in full, the paper book folded into one tagged line (operator 7/8). On a
    paper-only deployment the paper book is the full block."""
    from agents.market_intelligence.constants import mode_prefix
    primary = "live" if "live" in data else "paper"
    prim = data[primary]
    lines = [f"{mode_prefix(primary)}📊 *Live Trade Update (Alpaca — {primary.capitalize()})*\n"]
    if prim["entries"]:
        lines.append("*Entered today:*")
        for t in prim["entries"]:
            # an order still resting has no fill yet; one unpriced row must not cost the whole book
            price = f"${t['entry_price']:.2f}" if t["entry_price"] else "? (not filled)"
            lines.append(f"  ▶ {t['ticker']} @{price} × {float(t['entry_shares'] or 0):.0f}")
        lines.append("")
    if prim["skipped"]:
        lines += _filtered_lines(prim["skipped"])
        lines.append("")
    if prim["closes"]:
        lines.append("*Closed today:*")
        for t in prim["closes"]:
            if t["total_pnl"] is None:
                lines.append(f"  ⚪ {t['ticker']} result not recorded ({t['hold_days']}d)")
                continue
            emoji = "✅" if t["total_pnl"] > 0 else "❌"
            lines.append(f"  {emoji} {t['ticker']} ${t['total_pnl']:+,.2f} ({t['hold_days']}d)")
        lines.append("")
    if prim["open"]:
        lines.append(f"*Open positions ({len(prim['open'])}):*")
        for t in prim["open"]:
            lines.append(_open_line(t, bars.get(t["ticker"]), session_close))
        lines.append("")

    equity = _equity(prim, today)
    if equity:
        lines.append(f"*Account:* {equity}")
    record = _record(prim["stats"])
    if record:
        lines.append(f"*Record:* {record}")
    elif prim["stats"]["total"]:
        lines.append(f"*Trades:* {prim['stats']['total']} (no closes yet)")

    # Only when paper traded today or holds something - never for its dormant history alone.
    pap = data.get("paper") if primary == "live" else None
    if pap and (pap["entries"] or pap["closes"] or pap["skipped"] or pap["open"]):
        seg = [s for s in (_equity(pap, today), _record(pap["stats"])) if s]
        act = [f"{len(pap[k])} {word}" for k, word in
               (("entries", "entered"), ("skipped", "filtered"), ("closes", "closed"), ("open", "open"))
               if pap[k]]
        lines.append("\n— 📄 *Paper (shadow book):* " + (" · ".join(seg) or "—")
                     + f"  ·  today: {', '.join(act)}")
    return "\n".join(lines)


async def build_book(run_day: date) -> "str | None":
    """The BOOK section, or None when neither account has ever traded. Raises on a failed read —
    the caller pages and says so in the message."""
    from agents.market_intelligence.constants import active_account_modes
    from agents.market_intelligence.trading_calendar import session_close_time
    session_close = datetime.combine(run_day, session_close_time(run_day), tzinfo=_ET)
    note = await trade_update_note(run_day)
    pool = await get_pool()
    async with pool.acquire() as conn:
        data = {m: await _gather_mode(conn, m, run_day) for m in active_account_modes()}
        if not any(_has_activity(d) for d in data.values()):
            return None
        bars = await _last_bars(
            conn, sorted({t["ticker"] for d in data.values() for t in d["open"]}), run_day, session_close)
    text = render_book(data, bars, run_day, session_close)
    return f"{note}\n{text}" if note else text
