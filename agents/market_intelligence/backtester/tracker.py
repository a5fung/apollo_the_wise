"""
Live paper trade tracker — runs daily after market close.

Automatically simulates trades on new EP alerts and manages open positions
with trailing stops. Stores all state in mi_paper_trades for ongoing P&L tracking.

Schedule: 4:45 PM ET Mon-Fri (after nightly data pull completes at ~4:30).
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta, time
from typing import Any

from agents.market_intelligence.backtester.filters import check_filters, compute_atr_14
from agents.market_intelligence.backtester.intraday import ensure_intraday_table, get_intraday_bars
from agents.market_intelligence.backtester.models import BacktestTrade, TradeEntry, TradeExit
from agents.market_intelligence.backtester.engine import _simulate_day1, _bar_date
from agents.market_intelligence.broker.exit_logic import apply_daily_exit_step
from agents.market_intelligence.collector import et_today, get_index_history
from agents.market_intelligence.ep_rubric import attach_shown_score, scale_tag_of_copy
from agents.market_intelligence.db import get_pool, _jsonb_list_param
from shared.dates import et_hhmm

from agents.market_intelligence.constants import ACCOUNT_SIZE, RISK_PCT, MAX_POSITION_PCT

logger = logging.getLogger(__name__)


def parse_json_list(raw) -> list:
    """Parse a DB JSONB column that may be a list, JSON string, or None."""
    if not raw:
        return []
    return raw if isinstance(raw, list) else json.loads(raw or "[]")


def format_trade_attempts(entries_raw, exits_raw, prefix: str = "  ") -> list[str]:
    """
    Format trade entry + per-attempt exit timestamps into display lines.

    Returns:
      - One 'ORB entry=... stop=...' line (same price every attempt)
      - One timestamp line per attempt: '#1 09:31 → 10:00 (stop_hit) P&L $-635'

    Used by paper trades (mi_paper_trades) which have an `entries` JSONB
    column. For live trades (mi_live_trades), use `format_trade_attempts_live`
    instead — that path reconstructs the timeline from `entry_attempt` int
    + `exits` JSONB since `mi_live_trades` doesn't have an `entries` column.
    """
    entries = parse_json_list(entries_raw)
    exits = parse_json_list(exits_raw)
    if not entries:
        return []

    lines: list[str] = []
    e0 = entries[0]
    ep = e0.get("price", e0.get("entry_price", 0))
    es = e0.get("stop", e0.get("stop_price", 0))
    sh = e0.get("shares", "")
    sh_str = f" ×{sh:.0f}" if sh else ""
    lines.append(f"{prefix}ORB entry=${ep:.2f} stop=${es:.2f}{sh_str}")

    num_att = max((e.get("attempt", i + 1) for i, e in enumerate(entries)), default=0)
    # ⚠ ONE ATTEMPT CAN HAVE SEVERAL EXIT LEGS — a partial profit-take and then a stop. This
    # used to be `{ex.get("attempt", i + 1): ex for ...}`, a dict, so two legs of the SAME
    # attempt COLLIDED and the later one silently overwrote the earlier (operator 2026-08-08).
    #
    # The live case that exposed it: FIGS 08-07 took +$6.90 on a +2R partial and then lost
    # $13.74 on the remainder. The partial carries no `attempt` key so it defaulted to 1; the
    # stop carries an explicit `attempt: 1`. The stop won, and the view rendered
    # "→ 13:51 (stop_hit) P&L $-14" — hiding BOTH the profit-take and the true net (-$6.84).
    # His words: *"I completely missed this and never saw the telegram."*
    exits_by_att: dict = {}
    for i, ex in enumerate(exits):
        exits_by_att.setdefault(ex.get("attempt", i + 1), []).append(ex)

    for e in entries:
        att = e.get("attempt", "?")
        in_t = e.get("time", "")
        in_str = et_hhmm(in_t) or (in_t[:10] if in_t else "?")
        legs = exits_by_att.get(att) or [{}]
        att_label = f"#{att} " if num_att > 1 else ""
        for j, ex in enumerate(legs):
            out_t = ex.get("time", "")
            out_str = et_hhmm(out_t) or "open"
            reason = ex.get("reason", "open")
            ex_pnl = ex.get("pnl", 0)
            sh = ex.get("shares")
            px = ex.get("price")
            # Shares/price only on multi-leg exits: on the ordinary one-leg case this line has
            # read the same way for months and there is no reason to churn it.
            detail = ""
            if len(legs) > 1 and sh is not None and px is not None:
                detail = f" {float(sh):g}sh @${float(px):.2f}"
            # Indent continuation legs so the attempt they belong to stays obvious.
            lead = f"{prefix}{att_label}{in_str} → " if j == 0 else f"{prefix}{' ' * len(att_label)}      ↳ "
            lines.append(f"{lead}{out_str} ({reason}){detail} P&L ${ex_pnl:+.0f}")
        if len(legs) > 1:
            net = sum(float(x.get("pnl") or 0) for x in legs)
            lines.append(f"{prefix}{' ' * len(att_label)}      = net P&L ${net:+.0f}")

    return lines


def format_trade_attempts_live(trade: dict, prefix: str = "  ") -> list[str]:
    """
    Live-mode equivalent of format_trade_attempts. mi_live_trades has no
    `entries` JSONB; the per-attempt timeline reconstructs from:
      - trade['entry_attempt'] (int) — total entry attempts within this row
      - trade['exits'] (JSONB) — per-leg exits with `attempt`, `time`,
        `reason`, `price`, `shares`, `pnl` keys

    Each exit in exits[] is one closed leg (stop, partial_profit, full_exit
    reason, etc.). A single attempt may have multiple exits (e.g. attempt 2
    had partial_profit at 09:32 + stop_hit at 09:51).

    Header line uses trade-level columns (entry_price, stop_price,
    entry_shares — overwritten on re-entry, so reflect the LATEST attempt).
    For multi-attempt trades, the header references orb_high as the trigger
    (constant across attempts) and discloses entry_price as the latest fill,
    so per-leg stop_hit lines from earlier attempts no longer read against
    a mismatched header price.

    Returns same shape as format_trade_attempts: header line + per-leg lines.
    Empty list if there's nothing to show (e.g. cancelled before fill).
    """
    exits = parse_json_list(trade.get("exits"))
    entry_attempt = trade.get("entry_attempt") or 0
    entry_price = trade.get("entry_price")
    stop_price = trade.get("stop_price")
    entry_shares = trade.get("entry_shares")
    orb_high = trade.get("orb_high")

    # No fills on this trade — nothing to render.
    if not exits and not entry_price:
        return []

    lines: list[str] = []
    if entry_price and stop_price:
        sh_str = f" ×{int(entry_shares):d}" if entry_shares else ""
        multi_attempt = entry_attempt and entry_attempt > 1
        if multi_attempt and orb_high:
            lines.append(
                f"{prefix}ORB trigger=${orb_high:.2f} stop=${stop_price:.2f}{sh_str} "
                f"(attempt {entry_attempt}, latest fill ${entry_price:.2f})"
            )
        else:
            att_str = f" (attempt {entry_attempt})" if multi_attempt else ""
            lines.append(
                f"{prefix}ORB entry=${entry_price:.2f} stop=${stop_price:.2f}{sh_str}{att_str}"
            )

    if not exits:
        # Filled but no exits yet — open position.
        if entry_price:
            lines.append(f"{prefix}↗ open")
        return lines

    # Render exits in chronological order. Exits already carry attempt /
    # time / reason / pnl / shares / price, so each line is self-contained.
    # Multiple exits per attempt (partial then stop) display as separate lines.
    multi_attempt = entry_attempt and entry_attempt > 1
    for ex in exits:
        att = ex.get("attempt", "?")
        out_t = ex.get("time", "")
        out_str = et_hhmm(out_t) or "?"
        reason = ex.get("reason", "?")
        ex_pnl = ex.get("pnl", 0) or 0
        ex_shares = ex.get("shares", 0) or 0
        ex_price = ex.get("price", 0) or 0
        att_label = f"#{att} " if multi_attempt else ""
        sh_label = f" {int(ex_shares):d}sh @${ex_price:.2f}" if ex_shares and ex_price else ""
        lines.append(
            f"{prefix}{att_label}{out_str} ({reason}){sh_label} P&L ${ex_pnl:+.0f}"
        )

    return lines


def _position_size(
    entry_price: float,
    stop_price: float,
    regime: dict | None = None,
) -> float:
    """
    Risk-based position sizing: target 1% account risk per trade.
    Halve risk when QQQ 10 EMA < 20 EMA (soft regime gate).
    """
    risk_per_share = entry_price - stop_price
    if risk_per_share <= 0:
        return 5_000  # fallback
    base_risk = ACCOUNT_SIZE * RISK_PCT
    if regime and regime.get("qqq_ema_bullish") is False:
        base_risk *= 0.5  # half risk in weak regime
    shares = base_risk / risk_per_share
    position = shares * entry_price
    max_position = ACCOUNT_SIZE * MAX_POSITION_PCT
    return min(position, max_position)


# ── DB helpers ────────────────────────────────────────────────────────────────


async def ensure_paper_trades_table() -> None:
    """Create the mi_paper_trades table if it doesn't exist."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS mi_paper_trades (
                id SERIAL PRIMARY KEY,
                ticker TEXT NOT NULL,
                alert_date DATE NOT NULL,
                ep_score FLOAT NOT NULL,
                ep_score_scale SMALLINT,
                catalyst_quality TEXT,
                gap_pct FLOAT,
                regime TEXT,
                status TEXT NOT NULL DEFAULT 'open',
                entries JSONB NOT NULL DEFAULT '[]',
                exits JSONB NOT NULL DEFAULT '[]',
                remaining_shares FLOAT NOT NULL DEFAULT 0,
                stop_price FLOAT,
                last_entry_price FLOAT,
                total_pnl FLOAT NOT NULL DEFAULT 0,
                hold_days INT NOT NULL DEFAULT 0,
                skip_reason TEXT,
                orb_high FLOAT,
                orb_low FLOAT,
                atr_14 FLOAT,
                day1_low FLOAT,
                partial_taken BOOLEAN NOT NULL DEFAULT FALSE,
                breakeven_active BOOLEAN NOT NULL DEFAULT FALSE,
                running_closes JSONB NOT NULL DEFAULT '[]',
                created_at TIMESTAMPTZ DEFAULT NOW(),
                closed_at TIMESTAMPTZ,
                UNIQUE (ticker, alert_date)
            );
            CREATE INDEX IF NOT EXISTS idx_paper_trades_status
                ON mi_paper_trades(status);
        """)
        # Add columns if table already exists (idempotent)
        for col, typ, default in [
            ("orb_high", "FLOAT", None),
            ("orb_low", "FLOAT", None),
            ("atr_14", "FLOAT", None),
            ("day1_low", "FLOAT", None),
            ("partial_taken", "BOOLEAN", "FALSE"),
            ("breakeven_active", "BOOLEAN", "FALSE"),
            ("running_closes", "JSONB", "'[]'"),
            ("ep_score_scale", "SMALLINT", None),
        ]:
            default_clause = f"DEFAULT {default}" if default else ""
            await conn.execute(f"""
                ALTER TABLE mi_paper_trades ADD COLUMN IF NOT EXISTS
                    {col} {typ} {default_clause}
            """)


async def _get_open_trades() -> list[dict]:
    """Get all open paper trades."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT * FROM mi_paper_trades WHERE status = 'open'
            ORDER BY alert_date ASC
        """)
    return [dict(r) for r in rows]


async def _get_todays_alerts(today: date) -> list[dict]:
    """Get today's HIGH EP alerts (deduped by ticker)."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT DISTINCT ON (ticker)
                   ticker, alert_date, gap_pct, rel_volume, ep_score, ep_score_scale,
                   score_tier, catalyst, catalyst_quality, vol_percentile
            FROM mi_ep_alerts
            WHERE alert_date = $1 AND score_tier = 'HIGH'
            ORDER BY ticker, ep_score DESC
        """, today)
    return [dict(r) for r in rows]


async def _get_regime_record(d: date) -> dict | None:
    """Get full market regime record for a date."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM mi_market_regime WHERE regime_date <= $1 ORDER BY regime_date DESC LIMIT 1",
            d,
        )
    return dict(row) if row else None


async def _trade_already_exists(ticker: str, alert_date: date) -> bool:
    """Check if we already have a paper trade for this ticker+date."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        exists = await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM mi_paper_trades WHERE ticker = $1 AND alert_date = $2)",
            ticker, alert_date,
        )
    return exists


async def _insert_paper_trade(trade: dict) -> None:
    """Insert a new paper trade record."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO mi_paper_trades
                (ticker, alert_date, ep_score, catalyst_quality, gap_pct, regime,
                 status, entries, exits, remaining_shares, stop_price,
                 last_entry_price, total_pnl, hold_days, skip_reason,
                 orb_high, orb_low, atr_14, day1_low,
                 partial_taken, breakeven_active, running_closes, ep_score_scale)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9::jsonb,$10,$11,$12,$13,$14,$15,
                    $16,$17,$18,$19,$20,$21,$22::jsonb,$23)
            ON CONFLICT (ticker, alert_date) DO NOTHING
        """,
            trade["ticker"], trade["alert_date"], trade["ep_score"],
            trade.get("catalyst_quality"), trade.get("gap_pct"), trade.get("regime"),
            trade["status"],
            # #216: get_pool's jsonb codec already encodes these params — pre-dumping
            # here double-encodes them into JSON strings. _jsonb_list_param matches
            # the db.py write-path fix (do NOT json.dumps before binding).
            _jsonb_list_param(trade.get("entries", [])),
            _jsonb_list_param(trade.get("exits", [])),
            trade.get("remaining_shares", 0),
            trade.get("stop_price"),
            trade.get("last_entry_price"),
            trade.get("total_pnl", 0),
            trade.get("hold_days", 0),
            trade.get("skip_reason"),
            trade.get("orb_high"),
            trade.get("orb_low"),
            trade.get("atr_14"),
            trade.get("day1_low"),
            trade.get("partial_taken", False),
            trade.get("breakeven_active", False),
            _jsonb_list_param(trade.get("running_closes", [])),
            # the alert's own scale, copied with its score (never "current")
            trade.get("ep_score_scale"),
        )


async def _update_paper_trade_extras(
    trade_id: int, partial_taken: bool, breakeven_active: bool, running_closes: list[float],
) -> None:
    """Update the new v2 columns on a paper trade."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            UPDATE mi_paper_trades SET
                partial_taken = $2,
                breakeven_active = $3,
                running_closes = $4::jsonb
            WHERE id = $1
        """, trade_id, partial_taken, breakeven_active, _jsonb_list_param(running_closes))


async def _update_paper_trade(trade_id: int, updates: dict) -> None:
    """Update an existing paper trade."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            UPDATE mi_paper_trades SET
                status = $2,
                exits = $3::jsonb,
                remaining_shares = $4,
                stop_price = $5,
                total_pnl = $6,
                hold_days = $7,
                closed_at = $8
            WHERE id = $1
        """,
            trade_id,
            updates["status"],
            _jsonb_list_param(updates["exits"]),
            updates["remaining_shares"],
            updates.get("stop_price"),
            updates["total_pnl"],
            updates["hold_days"],
            updates.get("closed_at"),
        )


# ── Core tracking logic ──────────────────────────────────────────────────────


async def process_new_alerts(today: date) -> list[dict]:
    """
    Simulate Day 1 trades for today's EP alerts (ORB entry + ATR validation).
    Returns list of trade summaries for reporting.
    """
    alerts = await _get_todays_alerts(today)
    if not alerts:
        logger.info("No HIGH EP alerts today")
        return []

    await ensure_intraday_table()
    regime_record = await _get_regime_record(today)
    regime = regime_record.get("regime") if regime_record else None
    results = []

    for alert in alerts:
        ticker = alert["ticker"]

        if await _trade_already_exists(ticker, today):
            logger.debug(f"Paper trade already exists for {ticker} on {today}")
            continue

        # Apply pre-trade filters
        passed, skip_reason = await check_filters(ticker, today)
        if not passed:
            await _insert_paper_trade({
                "ticker": ticker, "alert_date": today,
                "ep_score": alert["ep_score"],
                "ep_score_scale": scale_tag_of_copy(alert, alert.get("alert_date")),
                "catalyst_quality": alert.get("catalyst_quality"),
                "gap_pct": alert.get("gap_pct"),
                "regime": regime,
                "status": "skipped", "skip_reason": skip_reason,
            })
            logger.info(f"Filtered {ticker}: {skip_reason}")
            results.append({"ticker": ticker, "action": "filtered", "reason": skip_reason})
            continue

        # Compute ATR for stop width validation
        atr_14, _atr_pct = await compute_atr_14(ticker, today)

        # Fetch intraday bars and simulate Day 1
        bars = await get_intraday_bars(ticker, today)
        if not bars:
            await _insert_paper_trade({
                "ticker": ticker, "alert_date": today,
                "ep_score": alert["ep_score"],
                "ep_score_scale": scale_tag_of_copy(alert, alert.get("alert_date")),
                "catalyst_quality": alert.get("catalyst_quality"),
                "gap_pct": alert.get("gap_pct"),
                "regime": regime,
                "status": "skipped", "skip_reason": "no_intraday_data",
                "atr_14": atr_14,
            })
            logger.warning(f"No intraday data for {ticker} on {today}")
            results.append({"ticker": ticker, "action": "skipped", "reason": "no_intraday_data"})
            continue

        # Risk-based position sizing: use ORB high/low for entry/stop
        orb_high = bars[0]["high"]
        orb_low = bars[0]["low"]
        pos_size = _position_size(orb_high, orb_low, regime_record)

        trade = _simulate_day1(ticker, bars, pos_size, atr_14=atr_14)
        if trade is None:
            await _insert_paper_trade({
                "ticker": ticker, "alert_date": today,
                "ep_score": alert["ep_score"],
                "ep_score_scale": scale_tag_of_copy(alert, alert.get("alert_date")),
                "catalyst_quality": alert.get("catalyst_quality"),
                "gap_pct": alert.get("gap_pct"),
                "regime": regime,
                "status": "skipped", "skip_reason": "No valid entry",
                "atr_14": atr_14,
            })
            results.append({"ticker": ticker, "action": "skipped", "reason": "No valid entry"})
            continue

        # Day 1 sim may return a skipped trade (No ORB breakout, Stop too wide)
        if trade.skipped:
            await _insert_paper_trade({
                "ticker": ticker, "alert_date": today,
                "ep_score": alert["ep_score"],
                "ep_score_scale": scale_tag_of_copy(alert, alert.get("alert_date")),
                "catalyst_quality": alert.get("catalyst_quality"),
                "gap_pct": alert.get("gap_pct"),
                "regime": regime,
                "status": "skipped", "skip_reason": trade.skip_reason,
                "orb_high": trade.orb_high, "orb_low": trade.orb_low,
                "atr_14": atr_14,
            })
            logger.info(f"Skipped {ticker}: {trade.skip_reason}")
            results.append({"ticker": ticker, "action": "skipped", "reason": trade.skip_reason})
            continue

        remaining = trade.remaining_shares
        last_entry = trade.last_entry
        day1_low = trade.day1_low

        entries_json = [
            {"time": e.entry_time.isoformat(), "price": e.entry_price,
             "stop": e.stop_price, "attempt": e.attempt_number, "shares": e.shares}
            for e in trade.entries
        ]
        exits_json = [
            {"time": e.exit_time.isoformat(), "price": e.exit_price,
             "reason": e.exit_reason, "shares": e.shares_exited, "pnl": e.pnl,
             "attempt": e.attempt_number}
            for e in trade.exits
        ]

        status = "open" if remaining > 0 else "closed"
        stop = day1_low if day1_low else (last_entry.stop_price if last_entry else None)
        entry_price = last_entry.entry_price if last_entry else None

        # Fetch pre-alert closes for SMA warm-up (stored for Day 2+ updates)
        pre_closes: list[float] = []
        try:
            from_str = (today - timedelta(days=35)).strftime("%Y-%m-%d")
            to_str = today.strftime("%Y-%m-%d")
            daily_bars = await get_index_history(ticker, from_str, to_str)
            pre_closes = [
                float(b.get("c", b.get("close", 0)))
                for b in daily_bars
                if _bar_date(b) <= today and b.get("c", b.get("close", 0))
            ]
        except Exception as e:
            logger.debug(f"Failed to fetch pre-alert closes for {ticker}: {e}")

        await _insert_paper_trade({
            "ticker": ticker, "alert_date": today,
            "ep_score": alert["ep_score"],
                "ep_score_scale": scale_tag_of_copy(alert, alert.get("alert_date")),
            "catalyst_quality": alert.get("catalyst_quality"),
            "gap_pct": alert.get("gap_pct"),
            "regime": regime,
            "status": status,
            "entries": entries_json,
            "exits": exits_json,
            "remaining_shares": remaining,
            "stop_price": stop,
            "last_entry_price": entry_price,
            "total_pnl": sum(e.pnl for e in trade.exits),
            "hold_days": 0,
            "orb_high": trade.orb_high,
            "orb_low": trade.orb_low,
            "atr_14": atr_14,
            "day1_low": day1_low,
            "running_closes": pre_closes,
        })

        action = "opened" if remaining > 0 else "closed_day1"
        pnl = sum(e.pnl for e in trade.exits)
        logger.info(f"Paper trade {action}: {ticker} score={alert['ep_score']:.0f} P&L=${pnl:+,.2f}")
        results.append({
            "ticker": ticker, "action": action,
            "ep_score": alert["ep_score"],
                "ep_score_scale": scale_tag_of_copy(alert, alert.get("alert_date")), "pnl": pnl,
            "remaining_shares": remaining, "stop": stop,
            "entry_price": entry_price,
            "orb_high": trade.orb_high,
            "orb_low": trade.orb_low,
            "gap_pct": alert.get("gap_pct"),
            "exits": exits_json,
            "entries": entries_json,
        })

    return results


async def update_open_positions(today: date) -> list[dict]:
    """
    Update open positions: 10/20 SMA trail + Day 3-5 partial profit.
    Returns list of position updates for reporting.
    """
    open_trades = await _get_open_trades()
    if not open_trades:
        return []

    results = []

    for pt in open_trades:
        ticker = pt["ticker"]
        alert_date = pt["alert_date"]
        running_closes_in = pt.get("running_closes", [])
        if isinstance(running_closes_in, str):
            running_closes_in = json.loads(running_closes_in or "[]")

        if pt["remaining_shares"] <= 0 or today <= alert_date:
            continue

        today_str = today.strftime("%Y-%m-%d")
        daily_bars = await get_index_history(ticker, today_str, today_str)
        if not daily_bars:
            logger.debug(f"No daily bar for {ticker} on {today}")
            results.append({"ticker": ticker, "action": "no_data"})
            continue

        state = {
            "alert_date": alert_date,
            "remaining_shares": pt["remaining_shares"],
            "entry_price": pt["last_entry_price"],
            "hard_stop": pt.get("day1_low") or pt["stop_price"],
            "partial_taken": pt.get("partial_taken", False),
            "breakeven_active": pt.get("breakeven_active", False),
            "exits": pt["exits"] if isinstance(pt["exits"], list)
                     else json.loads(pt["exits"] or "[]"),
            "running_closes": running_closes_in,
        }

        step = apply_daily_exit_step(state, daily_bars[0], today,
                                     integer_partial_shares=False)

        if step.action == "stopped_out":
            await _update_paper_trade(pt["id"], {
                "status": "closed",
                "exits": step.new_exits,
                "remaining_shares": 0,
                "stop_price": None,
                "total_pnl": step.new_total_pnl,
                "hold_days": step.hold_days,
                "closed_at": datetime.utcnow(),
            })
            logger.info(f"Hard stop hit: {ticker} @${step.close_price:.2f} P&L=${step.close_pnl:+,.2f}")
            results.append({
                "ticker": ticker, "action": "stopped_out",
                "stop_price": step.close_price, "pnl": step.close_pnl,
                "total_pnl": step.new_total_pnl, "hold_days": step.hold_days,
            })
            continue

        if step.partial_fired:
            logger.info(
                f"Partial profit: {ticker} sold {step.partial_shares:.1f} shares "
                f"@${step.partial_price:.2f} P&L=${step.partial_pnl:+,.2f}"
            )

        if step.action == "sma_stopped":
            await _update_paper_trade(pt["id"], {
                "status": "closed",
                "exits": step.new_exits,
                "remaining_shares": 0,
                "stop_price": None,
                "total_pnl": step.new_total_pnl,
                "hold_days": step.hold_days,
                "closed_at": datetime.utcnow(),
            })
            await _update_paper_trade_extras(pt["id"], step.new_partial_taken,
                                             step.new_breakeven_active,
                                             step.new_running_closes)
            logger.info(f"SMA trail stop: {ticker} @${step.close_price:.2f} P&L=${step.close_pnl:+,.2f}")
            results.append({
                "ticker": ticker, "action": "sma_stopped",
                "stop_price": step.effective_stop, "pnl": step.close_pnl,
                "total_pnl": step.new_total_pnl, "hold_days": step.hold_days,
            })
            continue

        # Still open (action in {'updated','partial_only'})
        await _update_paper_trade(pt["id"], {
            "status": "open",
            "exits": step.new_exits,
            "remaining_shares": step.new_remaining,
            "stop_price": step.effective_stop,
            "total_pnl": step.new_total_pnl,
            "hold_days": step.hold_days,
        })
        await _update_paper_trade_extras(pt["id"], step.new_partial_taken,
                                         step.new_breakeven_active,
                                         step.new_running_closes)

        logger.debug(
            f"Updated {ticker}: eff_stop=${step.effective_stop:.2f}, "
            f"day {step.hold_days}, sma={step.active_sma}"
        )
        results.append({
            "ticker": ticker, "action": "updated",
            "effective_stop": step.effective_stop,
            "hold_days": step.hold_days,
            "partial_taken": step.new_partial_taken,
        })

    return results


async def get_paper_trading_summary() -> dict[str, Any]:
    """Get summary of all paper trades for reporting."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        stats = await conn.fetchrow("""
            SELECT
                COUNT(*) FILTER (WHERE status != 'skipped') as total_trades,
                COUNT(*) FILTER (WHERE status = 'open') as open_positions,
                COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl > 0) as winners,
                COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl <= 0) as losers,
                COALESCE(SUM(total_pnl) FILTER (WHERE status = 'closed'), 0) as realized_pnl,
                COUNT(*) FILTER (WHERE status = 'skipped') as skipped
            FROM mi_paper_trades
        """)

        open_positions = await conn.fetch("""
            SELECT ticker, alert_date, ep_score, ep_score_scale, remaining_shares,
                   stop_price, last_entry_price, total_pnl, hold_days
            FROM mi_paper_trades WHERE status = 'open'
            ORDER BY alert_date ASC
        """)

        recent_trades = await conn.fetch("""
            SELECT ticker, alert_date, ep_score, ep_score_scale, total_pnl, hold_days,
                   status, last_entry_price, orb_high, orb_low, stop_price,
                   catalyst_quality, gap_pct, exits, entries
            FROM mi_paper_trades
            WHERE status IN ('open', 'closed')
            ORDER BY alert_date DESC LIMIT 5
        """)

    total = stats["total_trades"] or 0
    closed = (stats["winners"] or 0) + (stats["losers"] or 0)
    win_rate = (stats["winners"] / closed * 100) if closed > 0 else 0

    return {
        "total_trades": total,
        "open_positions": stats["open_positions"] or 0,
        "closed_trades": closed,
        "winners": stats["winners"] or 0,
        "losers": stats["losers"] or 0,
        "win_rate": win_rate,
        "realized_pnl": float(stats["realized_pnl"] or 0),
        "skipped": stats["skipped"] or 0,
        # ep_score_shown / ep_score_mark: the stored score on today's scale, for the
        # orchestrator's renderer (it cannot import the rubric)
        "open_details": [attach_shown_score(dict(r)) for r in open_positions],
        "recent_trades": [attach_shown_score(dict(r)) for r in recent_trades],
    }


# ── Main entry point (called by scheduler) ───────────────────────────────────


async def run_paper_trade_tracker() -> dict[str, Any]:
    """
    Daily paper trade tracking job.
    1. Create table if needed
    2. Simulate Day 1 for today's new EP alerts
    3. Update trailing stops on open positions
    4. Return summary for Telegram notification
    """
    today = et_today()
    logger.info(f"Paper trade tracker running for {today}")

    await ensure_paper_trades_table()

    # Process new alerts from today
    new_results = await process_new_alerts(today)

    # Update open positions
    position_results = await update_open_positions(today)

    # Build summary
    summary = await get_paper_trading_summary()
    summary["today_new"] = new_results
    summary["today_updates"] = position_results

    return summary


def _attempt_count(entries_raw) -> int:
    entries = parse_json_list(entries_raw)
    if not entries:
        return 0
    return max(e.get("attempt", i + 1) for i, e in enumerate(entries))


def format_tracker_telegram(summary: dict) -> str:
    """Format paper trade summary for Telegram notification."""
    lines = ["📊 *Paper Trade Tracker (EOD sim)*\n"]

    # Today's new trades
    new = summary.get("today_new", [])
    if new:
        lines.append("*New today:*")
        for t in new:
            gap = t.get("gap_pct")
            gap_str = f" gap={gap:.1f}%" if gap else ""
            score_str = f" score={t['ep_score']:.0f}" if t.get("ep_score") else ""
            if t["action"] == "opened":
                attempts = _attempt_count(t.get("entries"))
                att_str = f" {attempts}x" if attempts > 1 else ""
                lines.append(f"  ▶ {t['ticker']}{gap_str}{score_str}{att_str}")
                lines += format_trade_attempts(t.get("entries"), t.get("exits"), prefix="    ")
            elif t["action"] == "closed_day1":
                attempts = _attempt_count(t.get("entries"))
                att_str = f" {attempts}x attempts" if attempts > 1 else ""
                lines.append(f"  ⏹ {t['ticker']}{gap_str}{score_str}{att_str}")
                lines += format_trade_attempts(t.get("entries"), t.get("exits"), prefix="    ")
                lines.append(f"    *Day 1 P&L: ${t['pnl']:+,.2f}*")
            elif t["action"] in ("filtered", "skipped"):
                lines.append(f"  ⊘ {t['ticker']}{gap_str}{score_str}: {t.get('reason', '')}")
        lines.append("")

    # Position updates (stops hit, SMA trails, partials)
    updates = summary.get("today_updates", [])
    stopped = [u for u in updates if u["action"] in ("stopped_out", "sma_stopped")]
    partials = [u for u in updates if u["action"] == "partial_taken"]
    if stopped:
        lines.append("*Stopped out:*")
        for u in stopped:
            reason = "stop" if u["action"] == "stopped_out" else "SMA trail"
            lines.append(
                f"  ✖ {u['ticker']} @${u['stop_price']:.2f} ({reason}) "
                f"P&L=${u['total_pnl']:+,.2f} ({u['hold_days']}d)"
            )
        lines.append("")
    if partials:
        lines.append("*Partial exits:*")
        for u in partials:
            lines.append(f"  ½ {u['ticker']} @${u.get('price', 0):.2f} P&L=${u.get('pnl', 0):+,.2f}")
        lines.append("")

    # Recent trades — same per-attempt format as /trades command
    recent = summary.get("recent_trades", [])
    if recent:
        lines.append("*Recent trades:*")
        for t in recent:
            status_icon = "📍" if t["status"] == "open" else ("✅" if t.get("total_pnl", 0) > 0 else "❌")
            pnl = t.get("total_pnl", 0)
            hold = t.get("hold_days", 0)
            score = t.get("ep_score", 0)
            gap = t.get("gap_pct")
            attempts = _attempt_count(t.get("entries"))
            gap_str = f" +{gap:.1f}%" if gap else ""
            att_str = f" {attempts}x" if attempts > 1 else ""
            lines.append(
                f"  {status_icon} {t['ticker']}{gap_str} score={score:.0f}{att_str} "
                f"{hold}d P&L=${pnl:+,.2f}"
            )
            lines += format_trade_attempts(t.get("entries"), t.get("exits"), prefix="    ")
        lines.append("")

    # Running totals
    lines.append("*Running totals:*")
    lines.append(f"  Trades: {summary['total_trades']} ({summary['open_positions']} open)")
    closed = summary["closed_trades"]
    if closed > 0:
        lines.append(f"  Closed: {closed} ({summary['win_rate']:.0f}% win rate)")
        lines.append(f"  Realized P&L: ${summary['realized_pnl']:+,.2f}")
    if summary.get("skipped"):
        lines.append(f"  Filtered: {summary['skipped']}")

    return "\n".join(lines)
