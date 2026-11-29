"""
Trade postmortem: joined narrative of a single closed trade.

Merges EP alert, trade execution, forward returns, theme context, and regime
into one LLM-synthesized recap. Falls back to structured text if Sonnet is
unreachable so the command always returns something usable.

Entry points:
  build_postmortem_context(ticker, alert_date) -> dict | None
  generate_postmortem_narrative(ticker, alert_date) -> str
"""
from __future__ import annotations

from agents.market_intelligence.ep_rubric import old_scale_mark, shown_score
import json
import logging
import os
from datetime import date
from typing import Any

import anthropic
from shared.llm_client import make_async_anthropic

from agents.market_intelligence.db import get_pool

logger = logging.getLogger(__name__)

# 1500 (was 800, 2026-08-09 #543 nightly truncation check): the ask itself is bounded (the
# system prompt below says "350 words max total") and the old cap was RESPECTED for 9/9 calls
# on claude-sonnet-4-6 — output ranged 493-563 tokens, i.e. ~1.6 tokens/word including markdown,
# ~1.42x headroom over the observed max. That headroom was too thin to survive a model swap: the
# POSTMORTEM_MODEL role auto-resolved to claude-sonnet-5 (RESOLVED_ROLES, "sonnet" tier) and its
# first 2 calls (8/9) BOTH hit exactly 800 — 100% truncation, immediately. This is the same
# verbosity jump already measured on ep_catalyst_grade (avg 228->284 on the model swap) and
# ep_grade_judge, not a growing/unbounded ask — so raising is the right fix here, not bounding
# the prompt further. 1500 = ~2.5x the compliant-response anchor (560 = 350 words * 1.6
# tok/word), matching the headroom ep_catalyst_grade/ep_grade_judge were raised to in the same
# incident. Both sonnet-5 samples are CENSORED (cut off at 800, true need unknown beyond
# "more than 800") — this is the best data-derived estimate, not a measured true need for the
# new model. WATCH: next weekly-review run (Sun 8:00 ET) fires 2 postmortem calls; if either
# still lands at exactly 1500, the cap was not the constraint and the fix becomes bounding the
# 350-word ask instead of raising again.
from shared.llm_models import POSTMORTEM_MODEL as _MODEL
from shared.output_ceilings import max_tokens_for
_MAX_TOKENS = max_tokens_for("postmortem")

_SYSTEM_PROMPT = """You review a single closed momentum/EP trade for Apollo the Wise, a trader who follows Qullamaggie/Pradeep Bonde methodology.

Output exactly 4 sections with these exact Markdown headers, in this order:

*Setup*
One short paragraph: was the alert legitimate at trigger time? Cite catalyst quality, gap %, regime fit, and theme context if any.

*Execution*
One short paragraph: did the ORB entry, stop, and partial rules fire correctly? Any skips, timing issues, or broker friction?

*Outcome*
One short paragraph: what happened? Cite realized P&L vs forward 1d/1w/1m returns. Did price follow through or fade? Compare to SPY where relevant.

*Lesson*
One sentence. Actionable. No hedging.

Rules: 350 words max total. Plain prose, no bullets except where listed above. Telegram Markdown (*bold*, `code`). No filler, no restating the data blob verbatim — interpret it.
"""


async def build_postmortem_context(
    ticker: str, alert_date: date | None = None
) -> dict[str, Any] | None:
    """
    Join EP alert, trade, forward outcomes, themes, and regime for a single trade.

    If alert_date is None, uses the most recent closed trade for ticker.
    Returns None if no trade data exists.
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        if alert_date is None:
            trade = await conn.fetchrow("""
                SELECT * FROM mi_live_trades
                WHERE ticker = $1 AND status IN ('closed', 'filled')
                ORDER BY alert_date DESC LIMIT 1
            """, ticker)
            if not trade:
                trade = await conn.fetchrow("""
                    SELECT * FROM mi_paper_trades
                    WHERE ticker = $1 AND status = 'closed'
                    ORDER BY alert_date DESC LIMIT 1
                """, ticker)
        else:
            trade = await conn.fetchrow("""
                SELECT * FROM mi_live_trades
                WHERE ticker = $1 AND alert_date = $2
            """, ticker, alert_date)
            if not trade:
                trade = await conn.fetchrow("""
                    SELECT * FROM mi_paper_trades
                    WHERE ticker = $1 AND alert_date = $2
                """, ticker, alert_date)

        if not trade:
            return None

        ad = trade["alert_date"]

        alert = await conn.fetchrow("""
            SELECT catalyst, catalyst_quality, ep_score, ep_score_scale, alert_date, score_tier,
                   gap_pct, rel_volume, claude_analysis, gemini_validation,
                   vol_percentile
            FROM mi_ep_alerts
            WHERE ticker = $1 AND alert_date = $2
              AND COALESCE(source, 'live') = 'live'  -- #268: a replay twin (fixed ep_score=80) must not shadow the live alert
            ORDER BY ep_score DESC
            LIMIT 1
        """, ticker, ad)

        outcome = await conn.fetchrow("""
            SELECT fwd_1d_pct, fwd_1w_pct, fwd_1m_pct, spy_fwd_1m_pct
            FROM mi_signal_outcomes
            WHERE signal_type = 'ep_alert'
              AND identifier = $1
              AND signal_date = $2
        """, ticker, ad)

        themes = await conn.fetch("""
            SELECT name, stage, rs_avg
            FROM mi_themes
            WHERE theme_date = $1 AND $2 = ANY(tickers)
        """, ad, ticker)

        regime = await conn.fetchrow("""
            SELECT regime, ep_threshold, qqq_ema_bullish, spy_vs_50ma,
                   breadth_pct_above_40ma, vix, description
            FROM mi_market_regime
            WHERE regime_date <= $1
            ORDER BY regime_date DESC
            LIMIT 1
        """, ad)

        # The HIGH bar that ACTED on that tick (#533: the uniform separation bar while the toggle
        # was ON, the regime row's per-regime bar before / while OFF). A postmortem is historical,
        # so today's toggle is the wrong source — the scan log recorded the bar per tick.
        scan_bar = await conn.fetchrow("""
            SELECT ep_bar, score_side, scan_date FROM mi_ep_scan_log
            WHERE ticker = $1 AND scan_date = $2 AND ep_bar IS NOT NULL
            ORDER BY scan_time_et DESC NULLS LAST, id DESC
            LIMIT 1
        """, ticker, ad)

    regime_clean = _clean(regime)
    if regime_clean is not None and scan_bar is not None:
        # Replace the stored regime row's (legacy-side) threshold so neither the narrative nor
        # the LLM reads it as the bar that decided this alert.
        regime_clean.pop("ep_threshold", None)
        # ...and on TODAY'S score scale, like the score beside it (below): a postmortem of a
        # pre-switch alert must not print a new-scale score against an old-scale bar.
        regime_clean["ep_bar"] = float(shown_score(scan_bar, "ep_bar"))

    trade_clean = _clean(trade)
    # #228: a CLOSED/FILLED trade's skip_reason is a LATER re-entry block (the trade
    # entered AND exited), NOT the entry gate — and irrelevant to its own outcome.
    # Raw in the json.dumps(ctx) prompt (the live path) it made the postmortem LLM
    # invent a phantom "blocked yet filled anyway ~4 min later" enforcement gap
    # (recurring false RLAY/DY/DELL/RUM; verified false on RUM 6/4 — fill 9:44
    # PRECEDED the re-entry block 9:49). Drop it for entered trades so the LLM can't
    # misread it; a genuinely skipped (never-entered) signal keeps it (entry gate).
    if trade_clean:
        _entered = (trade_clean.get("status") in ("filled", "closed")
                    or trade_clean.get("entry_price") is not None)
        if _entered:
            trade_clean.pop("skip_reason", None)

    return {
        "ticker": ticker,
        "alert_date": ad.isoformat() if hasattr(ad, "isoformat") else str(ad),
        "trade": trade_clean,
        "alert": _alert_on_todays_scale(alert),
        "outcome": _clean(outcome),
        "themes": [_clean(t) for t in themes] if themes else [],
        "regime": regime_clean,
    }


def _alert_on_todays_scale(alert: Any) -> dict[str, Any] | None:
    """The alert row for the postmortem, with its STORED score converted to today's scale
    (design §4.4). This dict is both rendered and handed to the narrative model as JSON, so
    the conversion happens once, here: `ep_score` = the number on today's scale,
    `ep_score_old_scale` = True for a pre-2026-08-22 row (a different rubric, shown as
    written). The scale tag itself is dropped — it is plumbing, not context."""
    out = _clean(alert)
    if out is None:
        return None
    mark = old_scale_mark(alert)
    out["ep_score"] = shown_score(alert)
    out.pop("ep_score_scale", None)
    out.pop("alert_date", None)
    if mark:
        out["ep_score_old_scale"] = True
    return out


def _clean(row: Any) -> dict[str, Any] | None:
    """Convert asyncpg Record → JSON-serializable dict."""
    if row is None:
        return None
    out: dict[str, Any] = {}
    for k, v in dict(row).items():
        if v is None or isinstance(v, (str, int, float, bool)):
            out[k] = v
        elif hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        elif isinstance(v, (list, dict)):
            out[k] = v
        else:
            out[k] = str(v)
    return out


async def generate_postmortem_narrative(
    ticker: str, alert_date: date | None = None
) -> str:
    """Build context + synthesize via Sonnet. Falls back to structured text on failure."""
    ctx = await build_postmortem_context(ticker, alert_date)
    if ctx is None:
        return f"No trade data found for *{ticker}*."

    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        logger.warning(f"Postmortem: no ANTHROPIC_API_KEY — using fallback for {ticker}")
        return _fallback_narrative(ctx)

    try:
        client = make_async_anthropic(api_key=api_key)
        user_prompt = f"TRADE CONTEXT:\n{json.dumps(ctx, default=str, indent=2)}"
        resp = await client.messages.create(
            model=_MODEL,
            max_tokens=_MAX_TOKENS,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )
        # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
        from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
        await log_anthropic_call_safe(model=_MODEL, caller="postmortem",
                                       response=resp)
        narrative = "".join(
            b.text for b in resp.content if hasattr(b, "text")
        ).strip()
        header = f"📋 *Postmortem — {ctx['ticker']} {ctx['alert_date']}*"
        return f"{header}\n\n{narrative}"
    except Exception as e:
        # #376: alert on credit exhaustion (deduped) before the fallback.
        from agents.market_intelligence.llm_health import maybe_alert_credit_exhausted
        await maybe_alert_credit_exhausted("postmortem", e)
        logger.warning(f"Postmortem LLM failed for {ticker}: {e} — using fallback")
        return _fallback_narrative(ctx)


def _fmt(v: Any, prec: int = 2, suffix: str = "") -> str:
    if v is None:
        return "n/a"
    if isinstance(v, (int, float)):
        return f"{v:.{prec}f}{suffix}"
    return f"{v}{suffix}"


def _fallback_narrative(ctx: dict) -> str:
    trade = ctx.get("trade") or {}
    alert = ctx.get("alert") or {}
    outcome = ctx.get("outcome") or {}
    themes = ctx.get("themes") or []
    regime = ctx.get("regime") or {}

    lines = [
        f"📋 *Postmortem — {ctx['ticker']} {ctx['alert_date']}*",
        "",
        "*Setup*",
        f"• Catalyst: {alert.get('catalyst') or 'n/a'} ({alert.get('catalyst_quality') or '—'})",
        f"• Score: {_fmt(alert.get('ep_score'), 0)}"
        f"{' (old scale)' if alert.get('ep_score_old_scale') else ''} ({alert.get('score_tier') or '—'}) · "
        f"Gap {_fmt(alert.get('gap_pct'), 1, '%')} · RVOL {_fmt(alert.get('rel_volume'), 1, 'x')}",
        f"• Regime: {regime.get('regime') or 'n/a'} (EP bar {_fmt(regime.get('ep_bar', regime.get('ep_threshold')), 0)}, "
        f"QQQ bullish={regime.get('qqq_ema_bullish')})",
    ]
    if themes:
        theme_strs = [f"{t['name']} ({t.get('stage')})" for t in themes]
        lines.append(f"• Themes: {', '.join(theme_strs)}")

    lines += [
        "",
        "*Execution*",
        f"• Status: `{trade.get('status') or '—'}` · entry ${_fmt(trade.get('entry_price'))} "
        f"stop ${_fmt(trade.get('stop_price'))} · {_fmt(trade.get('entry_shares'), 0)} sh",
        f"• ORB H=${_fmt(trade.get('orb_high'))} L=${_fmt(trade.get('orb_low'))} · "
        f"ATR14 ${_fmt(trade.get('atr_14'))}",
        f"• Partial: {trade.get('partial_taken')} · Breakeven: {trade.get('breakeven_active')} · "
        f"Held {_fmt(trade.get('hold_days'), 0)}d",
    ]
    # #228: a CLOSED/FILLED trade's skip_reason is necessarily a LATER re-entry block
    # (the trade entered AND exited), NOT the entry gate — and it's irrelevant to the
    # trade's own outcome. Feeding it to the postmortem LLM made it invent a phantom
    # "blocked yet filled anyway ~4 min later" enforcement gap (recurring false:
    # RLAY/DY/DELL/RUM; verified false on RUM 6/4 — fill 9:44 PRECEDED the re-entry
    # block 9:49). A relabel didn't stop the LLM (it re-inferred), so SUPPRESS the
    # field entirely for entered trades; surface it only for a genuinely skipped
    # (never-entered) signal, where it IS the entry gate.
    _entered = (trade.get("status") in ("filled", "closed")
                or trade.get("entry_price") is not None)
    if trade.get("skip_reason") and not _entered:
        from agents.market_intelligence.broker.skip_reasons import humanize
        lines.append(f"• Skip reason: {humanize(trade['skip_reason'])}")

    pnl = trade.get("total_pnl")
    pnl_str = f"${pnl:+,.2f}" if isinstance(pnl, (int, float)) else "n/a"
    lines += [
        "",
        "*Outcome*",
        f"• Realized P&L: {pnl_str}",
        f"• Fwd returns — 1d: {_fmt(outcome.get('fwd_1d_pct'), 2, '%')} · "
        f"1w: {_fmt(outcome.get('fwd_1w_pct'), 2, '%')} · "
        f"1m: {_fmt(outcome.get('fwd_1m_pct'), 2, '%')} "
        f"(SPY 1m {_fmt(outcome.get('spy_fwd_1m_pct'), 2, '%')})",
        "",
        "*Lesson*",
        "— (LLM synthesis unavailable; review data above)",
    ]
    return "\n".join(lines)
