"""
Briefing formatters + Telegram delivery.

Two daily briefings:
- Evening briefing (8 PM ET / 5 PM PT): regime + RS leaders + themes + MA pullbacks
  Delivered after market close for EOD stock review.
- Morning briefing (9 AM ET / 6 AM PT): EP alerts + quick regime context
  Delivered 30 min before open. Thin now, designed to grow.

Both send directly via Telegram Bot API (no dependency on Apollo orchestrator).
"""
from __future__ import annotations

import asyncio
import functools
import time
import logging
import re
import os
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

_ET = ZoneInfo("America/New_York")

import httpx

from agents.market_intelligence.collector import (
    et_today as _et_today,
    get_premarket_snapshot,
    get_overnight_snapshot,
    search_news_perplexity,
)
from agents.market_intelligence.db import (
    get_today_ep_alerts,
    get_ep_scan_log,
    get_rs_leaders,
    get_latest_regime,
    get_ma_pullbacks,
    get_rs_velocity,
    get_rs_turners,
    get_rs_recovery,
    get_crypto_vs_market_pulse,
    get_overnight_watchlist,
    get_fundamental_flags,
    get_rs_for_tickers,
    get_prior_theme_scores,
    get_pool,
    log_audit_event,
)
from agents.market_intelligence.data_quality import get_quality_warnings
from agents.market_intelligence.constants import (
    trimmed_mean as _trimmed_mean, REGIME_EMOJI, TIER_RANK, paper_chat_id_for,
)
from agents.market_intelligence.ep_rubric import (
    SEPARATION_BAR as _NEAR_MISS_HI,
    NEAR_MISS_LO as _NEAR_MISS_LO,
    acting_bar_of,
    annotate_acting_bar,
    fmt_sub_bar_score,
    grade_mark,
    shown_score_text,
    in_near_miss_band,
    shown_score,
)
from agents.market_intelligence import evening_lines
from agents.market_intelligence.theme_engine import get_today_themes
from agents.market_intelligence.audit_events import EVENING_BRIEF_SENT, EVENING_BRIEF_SEND_FAILED
from shared.telegram_format import md_to_html, chunk_html, to_plain

logger = logging.getLogger(__name__)


# Filler patterns Perplexity returns when it has no info on a ticker.
# Without sanitization, the operator sees content like
# "I cannot find information about XYZ, but the nearest match is..."
# in the catalyst field, which is misleading. Item #12 (2026-05-19).
_PERPLEXITY_FILLER_PATTERNS = [
    # "no info found" / "cannot find" prefixes
    r"^(?:I (?:could not|cannot|can't|couldn't|do not have|don't have|am unable to find|was unable to find|don't have any|don't have specific|don't have current)[^.]*\.\s*)",
    r"^(?:Sorry,?\s+(?:but\s+)?I (?:could not|cannot|can't|couldn't)[^.]*\.\s*)",
    r"^(?:Based on (?:available|the) (?:information|data)[^.]*(?:no|cannot|unable|don't have)[^.]*\.\s*)",
    # "nearest match" hedges — these are pure hallucination fuel; always strip
    r"(?:The|A)?\s*nearest match(?:\s+(?:I (?:found|could find)|to your query|appears to be|is))?[^.]*\.\s*",
    r"(?:Closest|Most similar) (?:match|ticker|company)[^.]*\.\s*",
    # "as of my knowledge cutoff" disclaimers
    r"(?:As of my (?:knowledge|training) (?:cutoff|date)|My information (?:may be|is) (?:outdated|limited))[^.]*\.\s*",
    # "for the most current information" tail boilerplate
    r"For (?:the )?(?:most )?(?:current|latest|up-to-date|accurate) (?:information|data|news)[^.]*\.\s*$",
    r"(?:Please|I (?:recommend|suggest)) (?:check|consult|visit|refer to)[^.]*\.\s*$",
]

# Phrases that signal Perplexity's ENTIRE response is unreliable (#130, 2026-05-27).
# CRSR/DY case: Perplexity returns a disclaimer ("I don't have reliable data" /
# "is likely a ticker mismatch") followed by speculative prose ("Given that,
# here's how I'd approach it as an analyst", "If you meant DIDIY..."). The
# per-sentence stripping above removes the disclaimer but lets the
# speculative prose through. When any of these signals appear, replace the
# whole catalyst block with "See news" — hypothetical analysis is worse than
# none.
_PERPLEXITY_WHOLESALE_DISCARD_PATTERNS = [
    r"is likely a ticker mismatch",
    r"don'?t have any reliable",
    r"don'?t have (?:reliable|up[ -]?to[ -]?date|specific|current)\s+(?:news|data|information)",
    r"none of the (?:results|sources|search results) (?:shown |found |returned )?are about (?:the |this )?(?:stock|ticker|company)",
    r"here'?s how I'?d approach it as an analyst",
    # 3+ char minimum: real US tickers start at 3 chars (rare 1-2 char
    # legacy listings aside). Q1/Q2/Q3/Q4 would false-positive at 2-char
    # ("If you meant Q1, the comparison..." is legit analyst prose).
    r"If you meant [A-Z]{3,6}\b",
    r"the search results point to [A-Z][a-zA-Z]+ (?:Global|Inc|Corp)",
]
_PERPLEXITY_WHOLESALE_DISCARD_RE = re.compile(
    "|".join(_PERPLEXITY_WHOLESALE_DISCARD_PATTERNS), re.IGNORECASE
)


def _sanitize_perplexity_filler(text: str) -> str:
    """Strip Perplexity hedge/filler patterns from operator-visible text.

    Returns sanitized text; if everything gets stripped (text was 100%
    filler) OR a wholesale-discard pattern matched anywhere, returns
    "See news" as a clean fallback so the alert line still renders
    meaningfully.

    Examples (input → output):
      "I cannot find specific info on XYZ. The nearest match is ABC..."
        → "" → "See news"
      "AGYS reported Q4 earnings up 12%. As of my knowledge cutoff..."
        → "AGYS reported Q4 earnings up 12%."
      "DY is likely a ticker mismatch here: the search results point to
        DiDi Global..." → "See news"
    """
    if not text:
        return text
    # Wholesale-discard if the text contains any signal that Perplexity
    # didn't actually find the ticker / is speculating (#130).
    if _PERPLEXITY_WHOLESALE_DISCARD_RE.search(text):
        return "See news"
    cleaned = text
    for pattern in _PERPLEXITY_FILLER_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.strip()
    # If sanitization removed everything (or near-everything), fall back
    if len(cleaned) < 15:
        return "See news"
    return cleaned


def _truncate_sentence(text: str, max_len: int) -> str:
    """Truncate at last sentence/word boundary within max_len — never mid-word."""
    if not text or len(text) <= max_len:
        return text
    cut = text[:max_len]
    # Prefer last sentence terminator
    for sep in (". ", "! ", "? "):
        idx = cut.rfind(sep)
        if idx >= max_len * 0.5:
            return cut[: idx + 1]
    # Else fall back to last word boundary
    idx = cut.rfind(" ")
    if idx >= max_len * 0.5:
        return cut[:idx].rstrip(",;:") + "…"
    return cut.rstrip(",;:") + "…"

TIER_EMOJI = {
    "HIGH": "🔥",
    "MODERATE": "⚡",
}

CATALYST_EMOJI = {
    "game_changer": "💎",
    "strong": "✅",
    "routine": "📋",
}

# The CATALYST GRADE in plain words — ONE map, every operator-facing surface (2026-08-27).
# `game_changer` is a raw enum: the underscore breaks Telegram Markdown italics → 400 (see
# _format_ep_ticker_block below), and "game changer" is not how anyone says it. Routing every
# surface through one map is also what stops the alert, the morning brief and the trade
# proposal from wording the same grade three different ways on the same morning.
# "merger/acquisition" NOT "M&A": llm_health sends parse_mode="HTML", where a bare & is invalid.
_CATALYST_GRADE_WORDS = {
    "game_changer": "game-changing",
    "strong": "strong",
    "routine": "routine",
    "mna": "merger/acquisition",
}


def format_catalyst_grade(quality, default: str = "") -> str:
    """Operator-facing words for a catalyst grade ('game_changer' → 'game-changing').

    The catalyst grade is ONE of the two ratings on an EP alert (the other is the alert
    tier). It is set by the Claude catalyst grader plus the correctives/carve-outs — never
    by the judge, never by Perplexity. Unknown value → underscores spaced, never a raw enum.
    """
    q = (quality or "").strip()
    if not q:
        return default
    return _CATALYST_GRADE_WORDS.get(q, q.replace("_", " "))

STAGE_EMOJI = {
    "Nascent": "🌱",
    "Accelerating": "⚡",
    "Mainstream": "📊",
    "Fading": "🔻",
}


def _conviction_suffix(theme: dict) -> str:
    """Return conviction display suffix, e.g. '  d14 🔥×3 brd42%' or ''."""
    days = theme.get("days_active") or 0
    consec = theme.get("consecutive_accelerating") or 0
    breadth = theme.get("pct_above_20sma")
    parts = []
    if days > 1:
        parts.append(f"d{days}")
    if consec >= 2:
        parts.append(f"🔥×{consec}")
    if breadth is not None:
        parts.append(f"brd{int(breadth * 100)}%")
    return ("  " + " ".join(parts)) if parts else ""


def _breadth_phrase(theme: dict) -> str:
    """#580 — plain-words member count + breadth for a theme line, e.g.
    '6 stocks · 67% above 20-day avg' ('' when there is nothing to say).

    `pct_above_20sma` is the theme engine's stored nightly fraction (0-1) of
    members trading above their own 20-day average. MISSING or out-of-range ->
    no breadth clause at all (never a fake number); the member count is a real
    roster length so it shows on its own. Used by EVERY theme surface (the
    /themes board, the evening scorecard and its legacy view) so the wording
    cannot drift between them. `_conviction_suffix` stays for the raw-theme
    callers (legacy theme section, journal) — its 'brd42%' shorthand is not
    what the operator reads."""
    parts = []
    n = theme.get("n_stocks")
    if n is None:
        n = len(theme.get("tickers") or [])
    if n:
        parts.append(f"{n} stock{'s' if n != 1 else ''}")
    breadth = theme.get("pct_above_20sma")
    try:
        b = float(breadth) if breadth is not None else None
    except (TypeError, ValueError):
        b = None
    if b is not None and 0.0 <= b <= 1.0:   # NaN fails the comparison too
        parts.append(f"{int(b * 100 + 0.5)}% above 20-day avg")
    return " · ".join(parts)


# Sentence-split regex: split on "./?/! " followed by uppercase.
# Requires 2+ lowercase/digit chars before the punctuation, which naturally
# avoids splitting after abbreviations like U.S., a.m., Dr., St., etc.
_SENTENCE_SPLIT_RE = re.compile(r'(?<=[a-z0-9][a-z0-9][.!?])\s+(?=[A-Z])')


def _fmt_sign(v: float) -> str:
    return f"+{v:.1f}%" if v >= 0 else f"{v:.1f}%"


def _vix_context(v: float) -> str:
    if v >= 35:
        return "crisis fear 🚨"
    elif v >= 25:
        return "elevated fear, risk-off"
    elif v >= 20:
        return "above-avg vol, caution"
    else:
        return "low fear, risk-on ✓"


def _ep_threshold_context(thresh: int, separation_on: bool = False) -> str:
    # `thresh` is the ACTING bar (ep_rubric.acting_bar_of). With the #533 separation toggle ON
    # (default) the bar is the same in every regime — the per-regime wording below would claim a
    # tightened bar that does not act (operator 2026-10-06: "Choppy, EP bar 75", score-65 EP traded).
    if separation_on:
        return f"≥{thresh} — same bar in every regime"
    # Toggle OFF (revert): bands match the LIVE regime thresholds (regime.py: Bull 65 · Choppy 70 ·
    # Correcting 75 · Crisis 80). The old 90/85/80 cutoffs tracked a stale docstring and mislabelled
    # every non-Bull regime as "standard" (operator 6/26: the brief printed "CORRECTING … standard").
    if thresh >= 80:
        return f"≥{thresh} — crisis, very selective"
    elif thresh >= 75:
        return f"≥{thresh} — correcting, exceptional only"
    elif thresh >= 70:
        return f"≥{thresh} — choppy, raise your bar"
    else:
        return f"≥{thresh} — standard (bull)"


# ── Section formatters ─────────────────────────────────────────────────────────

def _regime_size_multiplier(regime: dict) -> float | None:
    """DISPLAY-only EP size multiplier (#456) — kept in sync with
    order_manager._resolve_regime_risk_pct's flag branch so no briefing surface
    ever shows a multiplier that diverges from what an ORB entry actually sizes
    at. Factored out of _format_regime_section for #479 (the delta brief needs
    the same number on its regime lines). Returns None when not computable."""
    from agents.market_intelligence.constants import REGIME_SIZING_ENABLED
    vix = regime.get("vix")
    if REGIME_SIZING_ENABLED:
        from agents.market_intelligence.constants import regime_risk_multiplier
        return regime_risk_multiplier(regime.get("regime", "Unknown"))
    if vix is not None:
        from agents.market_intelligence.constants import vix_scaled_risk_pct, RISK_PCT
        mult = vix_scaled_risk_pct(vix) / RISK_PCT
        if regime.get("qqq_ema_bullish") is False:
            mult *= 0.5
        return mult
    return None


def _format_regime_section(regime: dict, section_num: int = 1) -> str:
    """Compact regime block (#479 2026-07-17: was ~20 lines with every metric
    stated TWICE — the grouped 'why' description AND a full raw re-dump of the
    same breadth numbers, all of which live on `/regime`). Now: verdict + net-
    score summary + the cluster deterioration alert (only when it FIRES) + one
    trading-actionable EP line. The full breadth matrix is `/regime`."""
    label = regime.get("regime", "Unknown")
    emoji = REGIME_EMOJI.get(label, "⚫")
    vix = regime.get("vix")
    ep_thresh, _sep_on = acting_bar_of(regime)

    lines = [f"*{section_num}. MARKET CONDITION* {emoji} *{label.upper()}*"]

    # Net-score summary line only (the grouped 'why' header from regime.py,
    # operator asked 6/24). The per-driver 🟢/🔴 enumeration + raw matrix → /regime.
    _desc = (regime.get("description") or "").strip()
    _desc_lines = [dl.strip() for dl in _desc.splitlines()[1:] if dl.strip()]
    if _desc_lines:
        lines.append(f"  {_desc_lines[0]}")   # "Net score -1 (3 bullish · 4 bearish)"

    # Cluster deterioration — surfaced ONLY when it fires (the actionable signal);
    # the no-fire status line is dropped (it was pure reassurance noise).
    from agents.market_intelligence.breadth_color_rules import (
        cluster_fires, red_count_in_window, CLUSTER_WINDOW,
    )
    history = regime.get("breadth_history_5d") or []
    if len(history) >= CLUSTER_WINDOW and cluster_fires(history):
        red_n = red_count_in_window(history)
        lines.append(f"  ⚠️ Cluster {red_n}/{CLUSTER_WINDOW} red — deterioration")

    # One trading-actionable line: VIX + EP filter + EP size.
    ep_bits = []
    if vix is not None:
        ep_bits.append(f"VIX {vix:.1f}")
    ep_bits.append(f"filter {_ep_threshold_context(ep_thresh, _sep_on)}")
    # #456: DISPLAY only (not a sizing site) — _regime_size_multiplier stays in
    # sync with order_manager._resolve_regime_risk_pct's flag branch. Under
    # REGIME_SIZING_ENABLED the multiplier no longer depends on VIX, so it is
    # not nested under `if vix is not None` (a VIX-null day must not hide it
    # once regime sizing is live).
    _mult = _regime_size_multiplier(regime)
    if _mult is not None:
        ep_bits.append(f"size ≈{_mult:.2f}×")
    lines.append("  " + " · ".join(ep_bits) + "  ·  `/regime` full matrix")
    return "\n".join(lines)


def _catalyst_type_mark(ct: str | None) -> str:
    """Marker emoji for the catalyst-TYPE 'fire' (Pradeep hierarchy): 🎯 high-
    conviction (theme/policy/shortage) · ❓ unknown (coverage gap) · ▫️ rest;
    "" when unclassified. (NOT 🔥 — that's the HIGH-tier emoji; avoid a double-🔥.)
    SSoT for the high-conviction set is catalyst_type_classifier.HIGH_CONVICTION_TYPES,
    so both EP surfaces (the immediate alert + the /ep block) share one mapping and
    can't drift."""
    if not ct:
        return ""
    from agents.market_intelligence.catalyst_type_classifier import HIGH_CONVICTION_TYPES
    return "🎯" if ct in HIGH_CONVICTION_TYPES else "❓" if ct == "unknown" else "▫️"


def _resolve_ep_rvol(ep: dict) -> tuple[str, bool]:
    """Displayable RVOL string + whether it's the pre-market anchor — SINGLE SOURCE for the
    brief/HUD line (_format_ep_ticker_block) AND the live EP-alert line. Pre-market alerts have
    rel_volume ≈ 0 (today_volume/ADV, the day's barely started), so prefer pm_rvol (pre-market
    relative volume) when rel_volume is tiny/absent. Operator 6/25: SNX/MU showed "rv 0.01x/0.03x"
    pre-market when pm_rvol was 12x/1.5x — the brief got the fix but the alert kept reading raw
    rel_volume. Returns ("12.0x", True) pre-market, ("3x", False) intraday-session."""
    _rel_v = ep.get("rel_volume")
    _pm_v = ep.get("pm_rvol")
    if _pm_v and (_rel_v is None or _rel_v < 1.0):
        return (f"{_pm_v:.1f}x", True)
    return (f"{_rel_v or '?'}x", False)


# ── EP score 0-100: the one-line notice on the FIRST alert and FIRST briefing (2026-11-22) ──
SCORE_SCALE_NOTICE = (
    "ℹ️ Scores now run 0-100: the alert bar is 50 (was 65) and every score reads 15 lower. "
    "Nothing about what alerts has changed.")
_SCORE_SCALE_NOTICE_EVENT = "ep_score_scale_notice"


async def score_scale_notice_once(surface: str) -> str:
    """The 0-100 notice, the FIRST time `surface` ('alert' / 'briefing') goes out after the
    switch; "" every time after (an audit row is the once-ever marker, so a restart cannot
    repeat it) and "" on the revert scale. Never raises: a failed check sends no notice."""
    try:
        from agents.market_intelligence.ep_rubric import CURRENT_SCALE_VERSION, SCALE_V3
        if CURRENT_SCALE_VERSION != SCALE_V3:
            return ""
        from agents.market_intelligence.db import audit_event_exists, log_audit_event
        if await audit_event_exists(_SCORE_SCALE_NOTICE_EVENT, surface):
            return ""
        await log_audit_event(_SCORE_SCALE_NOTICE_EVENT, surface)
        return SCORE_SCALE_NOTICE
    except Exception as e:  # loud-ok: a notice is never worth a failed alert or briefing
        logger.warning(f"score-scale notice check failed for {surface}: {e}")
        return ""


def _regime_boost_tag(ep: dict) -> str:
    """" (Bull x1.2)" when the alert's score carries the Bull-day multiplier — text only
    (operator 2026-11-22, fork 3: the multiplier STAYS inside the score; the tag just says
    so, so a Bull-day 90 is not read as the same thing as a 90 on a flat day). Shown only
    when the alert dict carries `regime_multiplier` (the live scan result does; a row
    re-read from mi_ep_alerts does not store it, so it gets no tag rather than a guess)."""
    m = ep.get("regime_multiplier")
    try:
        return f" (Bull x{float(m):g})" if m is not None and float(m) > 1.0 else ""
    except (TypeError, ValueError):
        return ""


def _format_ep_ticker_block(ep: dict, lead: str = "") -> list[str]:
    """Format ONE EP alert as a list of lines — the single source of truth for
    EP per-ticker rendering, shared by the morning-briefing section AND the HUD
    `/ep` command so they can't drift. The 2026-05-29 wall-of-text was the HUD
    path rendering a raw headline + full untruncated catalyst; this gives both
    paths the code-ticker / bold-gap headline + a truncated italic catalyst
    sub-line. `lead` is the per-line indent prefix (briefing nests under a
    section; the standalone /ep view uses none)."""
    tier = ep.get("score_tier", "")
    tier_e = TIER_EMOJI.get(tier, "")
    cat_e = CATALYST_EMOJI.get(ep.get("catalyst_quality", ""), "")
    # The CATALYST GRADE (one of the two ratings; the tier word beside it is the other).
    # format_catalyst_grade is the shared map — it also sanitizes the underscore so
    # 'game_changer' can't break Markdown italics → 400 → plaintext fallback (the
    # parse-fragility class). cat_e keeps a quick visual.
    quality = format_catalyst_grade(ep.get("catalyst_quality"), default="?")
    # gemini_validation is a MISNOMER — it holds the Perplexity cross-check (#186A).
    gem = " ✓Pplx" if ep.get("gemini_validation") == ep.get("catalyst_quality") else ""
    conf = f" {ep['confidence_multiplier']:.1f}x" if ep.get("confidence_multiplier", 1.0) > 1.0 else ""
    # North Star C1: catalyst TYPE — the "fire" (Pradeep). ADVISORY, shown only
    # when classified. Marker via the shared _catalyst_type_mark helper.
    _ct = ep.get("catalyst_type")
    ct_suffix = f" {_catalyst_type_mark(_ct)}{_ct.replace('_', ' ')}" if _ct else ""
    # Volume display: prefer pre-market pm_rvol when session rel_volume reads ~0 (_resolve_ep_rvol).
    _rv_str, _rv_pm = _resolve_ep_rvol(ep)
    vol_str = f"pm rvol {_rv_str}" if _rv_pm else f"rv {_rv_str}"
    out: list[str] = []
    # Tier WORD on the line (not just the emoji) + a "catalyst" label on the grade, so HIGH (the
    # tier) and game-changer (the catalyst — already a scored COMPONENT of ep_score, not a rival
    # verdict) read as two facets of one call. Operator 6/25: the brief showed only "game changer"
    # per-name, so it looked like a competing classification vs the alert's "HIGH".
    if tier == "HIGH":
        out.append(
            f"{lead}{tier_e} *{tier}* `{ep['ticker']}` gap *{ep['gap_pct']:.1f}%* "
            f"{vol_str} "
            f"score *{shown_score_text(ep)}*{grade_mark(ep)}{_regime_boost_tag(ep)} {cat_e} {quality} catalyst{gem}{conf}{ct_suffix}"
        )
    else:
        out.append(
            f"{lead}{tier_e} {tier} `{ep['ticker']}` gap {ep['gap_pct']:.1f}%  "
            f"{vol_str}  score {shown_score_text(ep)}{grade_mark(ep)}{_regime_boost_tag(ep)} {cat_e} {quality} catalyst{ct_suffix}"
        )
    if ep.get("claude_analysis"):
        out.append(f"{lead}  _{_truncate_sentence(ep['claude_analysis'], 180)}_")
    return out


def format_ep_message(header: str, eps: list[dict]) -> str:
    """Assemble a full EP message: header + one shared block per ticker,
    blank-line separated. Single source for the HUD `/ep`, the `/eps_detail`
    drill-down, and any other full-list EP view so they can't drift."""
    blocks = ["\n".join(_format_ep_ticker_block(ep)) for ep in eps]
    return header + "\n\n" + "\n\n".join(blocks)


def _format_ep_section(
    ep_alerts: list[dict],
    section_num: int = 1,
    scan_log: list[dict] | None = None,
    separation_on: bool = True,
) -> str:
    # #570 (2026-08-22): the two D-1 universe floors now log a filter_reason (previously
    # silent), but they are NOT real scan candidates — they never cleared MIN_PREV_CLOSE /
    # MIN_PREV_DAY_VOLUME to begin with, and they outnumber the real candidate pool 2:1
    # (docs/analysis/silent_universe_floors_570_2026-08-22.md). Counting them here would
    # inflate "gap candidates scanned" and crowd the 5-slot near-miss line with a
    # known-deliberate D-1 floor instead of genuine borderline EPs. Excluded from this
    # operator-facing surface the same way top-20-cap rows are excluded from near-misses
    # below; still fully visible via /setup TICKER, EP scan history, and mi_ep_missed_outcomes.
    filtered = [
        r for r in (scan_log or [])
        if r.get("filter_reason")
        and not (r.get("filter_reason") or "").startswith("filter:universe_")
    ]
    total_scanned = len(ep_alerts) + len(filtered)
    # Also count candidates beyond the top-20 cap
    beyond_cap = [r for r in filtered if "top-20" in (r.get("filter_reason") or "")]
    total_scanned += len(beyond_cap)  # already counted in filtered, just for clarity

    scan_count_str = f"  ({total_scanned} gap candidates scanned)" if total_scanned > 0 else ""

    # #533 follow-on (2026-08-22) — near-miss band, VISIBILITY ONLY. The separation-side
    # rescale (2026-08-22) removed the MODERATE band (`ep_rubric.resolve_moderate_cutline`
    # returns None while the flag is ON), so a candidate scoring presented [50, 65) — close
    # but not a HIGH — used to be recorded nowhere the operator reads. Operator: "we don't
    # need separate alerts but we have a section for close but misses, or moderates, can we
    # put them there? I want them recorded in case we miss real EPs there."
    #
    # These rows are PURE READS of mi_ep_scan_log skip rows `ep_detector.py` already writes
    # (score_tier stays NULL — see `_scan_row`/the score-skip `continue` in `run_ep_scan`).
    # That `continue` fires BEFORE the earnings-day MODERATE→HIGH override and BEFORE the
    # cross-strategy allocator enqueue ever run, so nothing sourced here can reach either —
    # this section is display-only and can never promote a near-miss into a trade. Pinned by
    # tests/test_ep_near_miss_band.py. On the legacy revert side (`ep_score_separation` OFF)
    # this band is always empty here BY CONSTRUCTION: a legacy score in [50, 65) already
    # becomes a real MODERATE tier (mi_ep_alerts, `ep_alerts` above) via the existing
    # cutline-50/per-regime-bar path, never a scan_log skip row — so the two surfaces can't
    # double-count. See docs/setups/magna53_ep.md #533 follow-on change-log entry.
    #
    # 2026-11-22 (EP score 0-100): the band is anchored on the INTERNAL score (28 up to the
    # bar's 40) in `ep_rubric.in_near_miss_band`, so it reads [35, 50) now that the +15 is
    # gone instead of collapsing to [50, 50); each row is read on today's scale by its own
    # stamp. It is SEPARATION-SIDE ONLY (`separation_on`, from `acting_bar_of`): a numeric
    # [35, 50) band would otherwise list legacy skip rows on the revert side, which the
    # paragraph above promises is empty.
    near_miss_band = [r for r in (scan_log or []) if in_near_miss_band(r, separation_on)]
    near_miss_tickers = {r["ticker"] for r in near_miss_band}
    near_miss_str = f"  {len(near_miss_band)} near-miss" if near_miss_band else ""

    if not ep_alerts:
        header = f"*{section_num}. EP ALERTS* — None this morning{near_miss_str}{scan_count_str}"
    else:
        high = [e for e in ep_alerts if e.get("score_tier") == "HIGH"]
        moderate = [e for e in ep_alerts if e.get("score_tier") == "MODERATE"]
        # MODERATE reads as a dead "0" while the #533 separation flag is live (the tier is
        # structurally never assigned — resolve_moderate_cutline returns None) — a live 0
        # sitting next to the new near-miss count is misleading on a phone (the exact
        # "dead number that misleads" reasoning that dropped the old 50 cutline). Only show
        # it when there's something to show, on either side.
        moderate_str = f"  {len(moderate)} MODERATE" if moderate else ""
        header = (
            f"*{section_num}. EP ALERTS* — "
            f"{len(high)} HIGH{moderate_str}{near_miss_str}{scan_count_str}"
        )

    lines = [header]

    for ep in ep_alerts:
        # Shared per-ticker formatter (lead="  " preserves this section's nesting).
        lines.extend(_format_ep_ticker_block(ep, lead="  "))

    if near_miss_band:
        nm_lines = [
            f"  👀 *Near-miss ({_NEAR_MISS_LO}-{_NEAR_MISS_HI}, recorded only — not tradeable)*"
        ]
        for r in near_miss_band[:12]:
            cat = format_catalyst_grade(r.get("catalyst_quality"), default="?")
            gap = r.get("gap_pct")
            gap_str = f"{gap:.1f}%" if gap is not None else "?"
            # one decimal where it matters: a 49.5 must not print as "50" under a
            # "35-50" label (design C3)
            nm_lines.append(
                f"    `{r['ticker']}` score {fmt_sub_bar_score(shown_score(r))}  "
                f"gap {gap_str}  {cat}"
            )
        if len(near_miss_band) > 12:
            nm_lines.append(f"    …{len(near_miss_band) - 12} more")
        lines.append("\n".join(nm_lines))

    # Near-miss line — compact, one per line max 5, skip top-20-cap noise. Excludes the
    # dedicated near-miss band above (own labeled block) so a ticker never renders twice.
    near_misses = [
        r for r in filtered
        if "top-20" not in (r.get("filter_reason") or "")
        and r.get("ticker") not in near_miss_tickers
    ][:5]
    if near_misses:
        parts = []
        for r in near_misses:
            reason = r.get("filter_reason", "")
            # Shorten common reasons — keep full words, never cut mid-token
            if "price" in reason and "<" in reason:
                short = reason.split("—")[0].strip() if "—" in reason else reason
            elif "cooldown" in reason:
                short = "cooldown"
            elif "extended" in reason:
                short = "extended"
            elif "quality" in reason:
                short = "quality filter"
            elif "routine" in reason:
                short = "routine catalyst"
            elif "low rel volume" in reason:
                short = "low rel vol"
            elif reason.startswith("score ") and "catalyst=" in reason:
                # "score 48 < 50 (catalyst=speculative)" → "s48 cat=spec"
                # (legacy form); "score 45 < bar 50 (catalyst=routine)" →
                # "s45 cat=rout" (separation side; one decimal when the score has one)
                import re as _re
                m = _re.match(
                    r"score (\d+(?:\.\d+)?) < (?:bar )?\d+(?:\.\d+)? \(catalyst=(\w+)\)", reason)
                short = f"s{m.group(1)} cat={m.group(2)[:4]}" if m else reason
            else:
                short = reason
            parts.append(f"`{r['ticker']}` {short}")
        lines.append(f"  _Near misses: {',  '.join(parts)}_")

    return "\n".join(lines)


def _eps_flag(ticker: str, fund_flags: dict[str, dict]) -> str:
    """
    Compact EPS flag for briefing display. Informational only — never filters stocks.

    EPS++67%  = accelerating, latest qtr YoY growth shown (strong O'Neil signal)
    EPS+22%   = accelerating, smaller magnitude
    eps+12%   = decelerating (growth rate slowing)
    eps-5%    = decelerating, negative growth
    """
    f = fund_flags.get(ticker)
    if not f:
        return ""
    latest = f.get("eps_yoy_latest")
    if latest is None:
        return ""
    acc = f.get("eps_accelerating")
    pct = f"{latest:+.0f}%"
    arrow = "⬆" if acc is True else ""
    return f" EPS{pct}{arrow}"


def _earnings_flag(ticker: str, fund_flags: dict[str, dict], today: date) -> str:
    """Show earnings proximity flag: 📅 if reporting within 5 trading days."""
    f = fund_flags.get(ticker)
    if not f or not f.get("next_earnings_date"):
        return ""
    ed = f["next_earnings_date"]
    delta = (ed - today).days
    if delta < 0:
        return ""  # already reported
    if delta <= 7:  # ~5 trading days
        return " 📅"
    return ""


def _format_rs_section(
    rs_leaders: list[dict],
    section_num: int = 2,
    fund_flags: dict[str, dict] | None = None,
) -> str:
    if not rs_leaders:
        return f"*{section_num}. RS LEADERS* — No data yet (run data refresh first)"

    fund_flags = fund_flags or {}
    today = _et_today()
    top = rs_leaders[:20]
    header = f"*{section_num}. RS LEADERS* — Top {len(top)} by RS composite"

    from agents.market_intelligence.universe import get_description

    # If we have fundamental flags, use single-column format for readability
    if fund_flags:
        rows = []
        for s in top:
            ticker = s["ticker"]
            rs = int(s.get("rs_composite") or 0)
            eps = _eps_flag(ticker, fund_flags)
            earn = _earnings_flag(ticker, fund_flags, today)
            # Short description: universe desc > sector fallback
            desc = get_description(ticker) or s.get("sector") or ""
            desc_part = f" — {desc}" if desc else ""
            rows.append(f"`{ticker:<6} RS {rs:>3}{eps}{earn}{desc_part}`")
        footer = "_EPS % = latest qtr YoY | ⬆ = accelerating_"
        return header + "\n" + "\n".join(rows) + "\n" + footer

    # Fallback: single-column with description (no fundamental data cached yet)
    rows = []
    for s in top:
        ticker = s["ticker"]
        rs = int(s.get("rs_composite") or 0)
        desc = get_description(ticker) or s.get("sector") or ""
        desc_part = f" — {desc}" if desc else ""
        rows.append(f"`{ticker:<6} RS {rs:>3}{desc_part}`")

    return header + "\n" + "\n".join(rows)


def _format_theme_section(themes: list[dict], section_num: int = 3) -> str:
    """Legacy theme section — used when theme_rs_data is not available."""
    if not themes:
        return f"*{section_num}. THEME HEALTH* — No theme data yet (run data refresh first)"

    # Prioritize Accelerating/Mainstream over Nascent for display order
    _stage_order = {"Accelerating": 0, "Mainstream": 1, "Nascent": 2}
    active = sorted(
        [t for t in themes if t.get("stage") != "Fading"],
        key=lambda t: (_stage_order.get(t.get("stage", ""), 3), -(t.get("score") or 0)),
    )
    fading = [t for t in themes if t.get("stage") == "Fading"]

    lines = [f"*{section_num}. THEME HEALTH* — {len(active)} active"]

    for t in active[:6]:
        stage = t.get("stage", "")
        emoji = STAGE_EMOJI.get(stage, "")
        score = t.get("score", 0)
        tickers = (t.get("tickers") or [])[:6]  # cap at 6 tickers shown
        tickers_str = "  ".join(f"`{tk}`" for tk in tickers)
        conviction = _conviction_suffix(t)
        lines.append("")
        lines.append(f"{emoji} *{t['name']}*{conviction}  _{stage}_ · {score:.0f}")
        lines.append(f"  {tickers_str}")
        if t.get("description"):
            # Strip any residual markdown chars that would break Telegram's parser
            desc = re.sub(r"\*+", "", t["description"]).strip()
            lines.append(f"  _{desc}_")

    if fading:
        lines.append("")
        fading_names = "  ·  ".join(t.get("name", "?") for t in fading[:5])
        lines.append(f"🔻 _Fading:_ {fading_names}")

    return "\n".join(lines)



def _compute_scored_themes(
    themes: list[dict],
    theme_rs_data: dict[str, dict],
    prior_scores: dict[str, float] | None = None,
) -> tuple[list[dict], list[dict]]:
    """
    Compute per-theme RS averages from constituent stock data.
    Returns (scored_themes sorted by composite RS desc then name, fading themes).
    Uses trimmed mean — drops bottom 20% to resist outlier drag.

    #580: Retired rows are excluded explicitly (they used to drop out only
    because their ticker list was empty — 43 historical Retired rows still
    carry tickers). `pct_above_20sma` rides into the scored dict so the render
    can show breadth. The old day-over-day `delta` is GONE: the rows shown are
    the same rows `prior_scores` reads, and it subtracted the strong-only stored
    rs_avg from the all-member comp, so it read ~0 all day. `prior_scores` is
    still accepted so existing callers keep their signature; it is unused.
    """
    active = [t for t in themes if t.get("stage") not in ("Fading", "Retired")]
    fading = [t for t in themes if t.get("stage") == "Fading"]

    scored_themes = []
    for t in active:
        name = t["name"]
        tickers = t.get("tickers") or []
        if not tickers:
            continue

        comps, rs1m, rs3m, rs6m = [], [], [], []
        for tk in tickers:
            rs = theme_rs_data.get(tk)
            if not rs:
                continue
            if rs.get("rs_composite") is not None:
                comps.append(rs["rs_composite"])
            if rs.get("rs_1m") is not None:
                rs1m.append(rs["rs_1m"])
            if rs.get("rs_3m") is not None:
                rs3m.append(rs["rs_3m"])
            if rs.get("rs_6m") is not None:
                rs6m.append(rs["rs_6m"])

        if not comps:
            continue

        avg_comp = _trimmed_mean(comps)
        avg_1m = _trimmed_mean(rs1m) if rs1m else 0
        avg_3m = _trimmed_mean(rs3m) if rs3m else 0
        avg_6m = _trimmed_mean(rs6m) if rs6m else 0

        scored_themes.append({
            "name": name,
            "stage": t.get("stage", ""),
            "comp": avg_comp,
            "rs_1m": avg_1m,
            "rs_3m": avg_3m,
            "rs_6m": avg_6m,
            "tickers": tickers,
            "n_stocks": len(tickers),
            "n_scored": len(comps),
            # #580: the engine's stored nightly breadth (fraction 0-1; None = never
            # computed). Without it the render had nothing to show.
            "pct_above_20sma": t.get("pct_above_20sma"),
            # #505: the containment link rides into the render — without it the
            # /themes board had nothing to nest (four internal files, zero surfaces).
            "parent_theme": t.get("parent_theme"),
        })

    # Ties break by name: stable run to run, and the same order the dashboard uses.
    scored_themes.sort(key=lambda x: (-x["comp"], x["name"]))
    return scored_themes, fading


def _format_theme_scorecard(
    themes: list[dict],
    theme_rs_data: dict[str, dict],
    prior_scores: dict[str, float],
    section_num: int = 3,
    eco_map: dict[str, str] | None = None,
) -> str:
    """
    Theme RS Scorecard. With a theme→ecosystem mapping (#473, ADR 0032):
    compact ECOSYSTEM-grouped view — the same grouping/scoring seam as
    /themes (format_ecosystem_board), sized for the brief. Fail-safe: empty
    mapping / render error → the legacy stage-grouped scorecard below (the
    brief must never break on the ecosystem layer).
    """
    if not themes:
        return f"*{section_num}. THEME SCORECARD* — No data yet"

    scored_themes, fading = _compute_scored_themes(themes, theme_rs_data, prior_scores)

    if eco_map:
        try:
            # Function-level import — briefing must NOT import theme_ecosystems
            # at module scope (theme_ecosystems imports STAGE_EMOJI from here).
            from agents.market_intelligence.theme_ecosystems import (
                format_ecosystem_scorecard_compact,
            )
            body = format_ecosystem_scorecard_compact(
                scored_themes, fading, theme_rs_data, eco_map)
            if body:   # [] = nothing renderable (e.g. all unmapped) → legacy view
                header = (f"*{section_num}. THEME SCORECARD* — "
                          f"{len(scored_themes)} active · by ecosystem")
                return "\n".join([header] + body)
        except Exception as e:
            logger.warning(
                f"Ecosystem scorecard render failed — legacy stage view: {e}")

    # Legacy view — group by stage
    stage_order = ["Accelerating", "Mainstream", "Nascent"]
    stage_groups: dict[str, list] = {s: [] for s in stage_order}
    for st in scored_themes:
        stage_groups.setdefault(st.get("stage", "Nascent"), []).append(st)

    lines = [f"*{section_num}. THEME SCORECARD* — {len(scored_themes)} active"]

    for stage in stage_order:
        group = stage_groups.get(stage, [])
        if not group:
            continue
        emoji = STAGE_EMOJI.get(stage, "")
        lines.append(f"\n{emoji} *{stage.upper()}* ({len(group)})")

        for st in group:
            name = st["name"]

            # Top tickers by RS (only RS 50+) for display
            ticker_rs_pairs = []
            for tk in st["tickers"]:
                rs = theme_rs_data.get(tk)
                if rs and rs.get("rs_composite") is not None and rs["rs_composite"] >= 50:
                    ticker_rs_pairs.append((tk, rs["rs_composite"]))
            ticker_rs_pairs.sort(key=lambda x: -x[1])
            top_tickers = " · ".join(f"{tk} {int(rs)}" for tk, rs in ticker_rs_pairs[:5])

            breadth = _breadth_phrase(st)   # #580 — same wording as every theme surface
            lines.append("")
            lines.append(f"*{name}*")
            lines.append(f"  RS {int(st['comp'])} (1M {int(st['rs_1m'])} | 3M {int(st['rs_3m'])} | 6M {int(st['rs_6m'])})"
                         + (f" · {breadth}" if breadth else ""))
            if top_tickers:
                lines.append(f"  {top_tickers}")

    # Fading: collapsed
    if fading:
        lines.append("")
        fading_names = " · ".join(t.get("name", "?") for t in fading[:5])
        lines.append(f"🔻 _Fading: {fading_names}_")

    return "\n".join(lines)


def _format_velocity_section(velocity: list[dict], section_num: int = 4) -> str:
    """Stocks with sustained multi-week RS acceleration — the early signal."""
    if not velocity:
        return ""

    # Filter: at least 2 consecutive positive weeks (v1w > 0 AND v2w > 0)
    active = [s for s in velocity
              if (s.get("v1w") or 0) > 0 and (s.get("v2w") or 0) > 0]
    if not active:
        return ""

    lines = [f"*{section_num}. RISING* — Sustained RS acceleration (early signal)"]

    for s in active[:6]:
        ticker = s["ticker"]
        rs = int(s.get("rs_now") or 0)

        weeks = []
        for key in ["v1w", "v2w", "v3w", "v4w"]:
            v = s.get(key)
            if v is not None:
                weeks.append(f"{'+' if v >= 0 else ''}{v:.0f}")

        weeks_str = " ← ".join(weeks)

        # Sustained flag: all available weekly deltas positive
        all_positive = all(
            s.get(k, 0) >= 0 for k in ["v1w", "v2w", "v3w", "v4w"] if s.get(k) is not None
        )
        flag = " ↑" if all_positive else ""

        lines.append(f"  `{ticker}` RS {rs}  [{weeks_str}]{flag}")

    lines.append("  _weekly RS Δ (recent←old). ↑ = every week positive_")
    return "\n".join(lines)


def _format_recovery_section(recovery: list[dict], section_num: int = 5) -> str:
    """Fast V-recovery — strong 1M RS still climbing out of a weak base (the crypto-
    proxy case the RISING ≥40 floor deliberately hides). Empty -> omitted (#492)."""
    if not recovery:
        return ""
    lines = [f"*{section_num}. RECOVERY* — Strong 1M RS off a weak base (V-turn)"]
    for s in recovery[:10]:
        ticker = s.get("ticker", "?")
        r1 = s.get("rs_1m")
        r3 = s.get("rs_3m")
        rc = s.get("rs_composite")
        sec = s.get("sector") or ""
        r1s = int(r1) if r1 is not None else "?"
        r3s = int(r3) if r3 is not None else "?"
        rcs = int(rc) if rc is not None else "?"
        tail = f" — {sec}" if sec else ""
        lines.append(f"  `{ticker}` 1M {r1s} · 3M {r3s} · comp {rcs}{tail}")
    lines.append("  _1M RS leading a still-low composite = turning up from the bottom_")
    return "\n".join(lines)


def _format_crypto_pulse_section(pulse: dict) -> str:
    """CRYPTO vs MARKET — cross-asset strength (#493, slice 1 of the Market Strength Map #494):
    trailing 4wk/2wk return, crypto (BTC/ETH/SOL) vs the equity market (QQQ/SPY/IWM), with a
    one-line verdict answering 'is crypto holding up while the market corrects?'. Empty -> omitted."""
    if not pulse or not pulse.get("crypto"):
        return ""

    def _r(v):
        return f"{v:+.1f}" if v is not None else "n/a"

    verdict = pulse.get("verdict", "MIXED")
    emoji = {"LEADING": "🟢", "LAGGING": "🔴"}.get(verdict, "⚪")   # IN LINE / MIXED fall through to ⚪
    eth = next((a for a in pulse["crypto"] if a["sym"] == "ETH"), None)
    btc = next((a for a in pulse["crypto"] if a["sym"] == "BTC"), None)
    qqq = next((m for m in pulse["market"] if m["sym"] == "QQQ"), None)
    bits = [f"{a['sym']} {_r(a['r4'])}" for a in (eth, btc) if a and a.get("r4") is not None]
    tail = f" vs QQQ {_r(qqq['r4'])}" if qqq and qqq.get("r4") is not None else ""
    head = f"*CRYPTO vs MARKET* — {emoji} Crypto {verdict}"
    if bits:
        head += f" ({' / '.join(bits)}{tail}, 4wk)"
    lines = [head,
             "  crypto  " + "  ".join(f"`{a['sym']}` {_r(a['r4'])}/{_r(a['r2'])}" for a in pulse["crypto"]),
             "  market  " + "  ".join(f"`{m['sym']}` {_r(m['r4'])}/{_r(m['r2'])}" for m in pulse["market"]),
             "  _4wk/2wk trailing return_"]
    return "\n".join(lines)


def _format_unanchored_section(
    rs_leaders: list[dict],
    themes: list[dict],
    section_num: int = 4,
) -> str:
    """Flag RS 80+ stocks not belonging to any active theme — potential undiscovered themes."""
    # Build set of all tickers in ANY theme (including Fading — still "anchored")
    themed_tickers: set[str] = set()
    for t in themes:
        themed_tickers.update(t.get("tickers") or [])

    # Find RS 80+ leaders not in any theme
    unanchored = [
        s for s in rs_leaders
        if s.get("rs_composite", 0) >= 80
        and s["ticker"] not in themed_tickers
        and not s["ticker"].startswith("X")  # skip ETFs (XLK, XLE, etc.)
        and s["ticker"] not in ("SPY", "QQQ", "IWM")
    ]

    if not unanchored:
        return ""

    lines = [f"*{section_num}. ⚠️ UNANCHORED LEADERS* — RS 80+ with no theme"]

    from agents.market_intelligence.universe import get_description
    for s in unanchored[:10]:
        ticker = s["ticker"]
        rs = int(s.get("rs_composite") or 0)
        desc = get_description(ticker) or s.get("sector") or ""
        desc_part = f" — {desc}" if desc else ""
        lines.append(f"`{ticker:<6} RS {rs:>3}{desc_part}`")

    return "\n".join(lines)


def _format_turners_section(turners: list[dict], section_num: int = 5) -> str:
    """Sector clusters turning from weak to strengthening — rotation watch."""
    if not turners:
        return ""

    # Group by sector (skip stocks with no sector data)
    by_sector: dict[str, list[dict]] = defaultdict(list)
    for s in turners:
        sector = s.get("sector")
        if not sector:
            continue
        by_sector[sector].append(s)

    # Only show sectors with 2+ stocks turning together (cluster signal)
    clusters = {k: v for k, v in by_sector.items() if len(v) >= 2}
    if not clusters:
        return ""

    lines = [f"*{section_num}. ROTATION WATCH* — Sectors turning from weak to improving"]

    for sector, stocks in sorted(clusters.items(), key=lambda x: -len(x[1])):
        # Sector header with avg RS gain
        avg_gain = sum(s.get("rs_gain", 0) for s in stocks) / len(stocks)
        avg_now = sum(s.get("rs_now", 0) for s in stocks) / len(stocks)
        weeks = max(s.get("consecutive_up_weeks", 0) for s in stocks)
        tickers = ", ".join(s["ticker"] for s in stocks[:6])
        lines.append(
            f"  *{sector}* ({len(stocks)} names, {weeks}wk streak)"
            f" — RS avg {avg_now:.0f}, was {avg_now - avg_gain:.0f}"
        )
        lines.append(f"    {tickers}")

    lines.append("  _Groups rising from weak RS for 3+ consecutive weeks_")
    return "\n".join(lines)


def _format_quality_warnings(warnings: list[str]) -> str:
    """Format data quality warnings for prepending to briefings."""
    if not warnings:
        return ""
    lines = ["⚠️ *DATA QUALITY*"]
    for w in warnings:
        # warnings are free text and can carry snake_case ({step}/{metric}
        # fallbacks in data_quality.py) — one bare `_` flips the entity parity
        # of the WHOLE chunk (#477 class, 2026-07-16). _md_escape is the
        # canonical #148 escaper, defined below.
        lines.append(f"  {_md_escape(w)}")
    return "\n".join(lines)


def _format_signal_quality_section(summary: dict, section_num: int | None = 6) -> str:
    """Format weekly signal quality report (shown on Fridays).
    section_num=None drops the numeric prefix (#479 delta brief appends this
    un-numbered on Friday nights)."""
    has_rs = summary.get("rs_avg_1m") is not None
    has_ep = summary.get("ep_total", 0) > 0

    # Skip entire section if no data yet (early deployment)
    if not has_rs and not has_ep:
        return ""

    prefix = f"{section_num}. " if section_num is not None else ""
    lines = [f"*{prefix}SIGNAL QUALITY (30d)*"]

    rs_avg = summary.get("rs_avg_1m")
    spy_avg = summary.get("spy_avg_1m")
    rs_alpha = summary.get("rs_alpha")
    if rs_avg is not None and spy_avg is not None:
        lines.append(
            f"  RS Top 20: avg {'+' if rs_avg >= 0 else ''}{rs_avg:.1f}% "
            f"vs SPY {'+' if spy_avg >= 0 else ''}{spy_avg:.1f}% "
            f"(alpha {'+' if rs_alpha >= 0 else ''}{rs_alpha:.1f}%)"
        )

    ep_total = summary.get("ep_total", 0)
    ep_profitable = summary.get("ep_profitable", 0)
    ep_hit = summary.get("ep_hit_rate")
    if ep_total > 0:
        lines.append(f"  EP alerts: {ep_profitable}/{ep_total} profitable at 1M ({ep_hit:.0f}%)")

    return "\n".join(lines)


def _format_pullbacks_section(pullbacks: list[dict], section_num: int = 5) -> str:
    if not pullbacks:
        return f"*{section_num}. MA PULLBACKS* — None in range today"

    header = f"*{section_num}. MA PULLBACKS* — Stocks near key MAs"

    lines = [header]
    for s in pullbacks[:12]:
        ticker = s["ticker"]
        close = s.get("close", 0)
        rs = int(s.get("rs_composite") or 0)
        near = s.get("near_mas", [])

        ma_10 = next((m for m in near if m["ma"] == "10MA"), None)
        ma_20 = next((m for m in near if m["ma"] == "20MA"), None)

        def _pct(m: dict) -> str:
            v = m["pct_from_ma"]
            return f"{'+' if v >= 0 else ''}{v:.1f}%"

        ma_parts = []
        if ma_10:
            ma_parts.append(f"10MA {_pct(ma_10)}")
        if ma_20:
            ma_parts.append(f"20MA {_pct(ma_20)}")

        line = f"{ticker:<5} RS {rs:<3} {close:>8.2f}  —  {' | '.join(ma_parts)}"
        lines.append(f"`{line}`")

    return "\n".join(lines)


def _format_ep_outcomes_section(outcomes: list[dict], section_num: int = 6) -> str:
    """
    Summary of today's EP alerts and their terminal states.

    outcomes: rows from get_ep_outcomes(days_back=1, ...) filtered to today.
    Shows HIGH breakdown (entered vs missed with skip-reason prefix) and a
    compact MODERATE tally. Omits the section entirely if no EPs today.
    """
    if not outcomes:
        return ""

    high = [o for o in outcomes if o.get("score_tier") == "HIGH"]
    moderate = [o for o in outcomes if o.get("score_tier") == "MODERATE"]

    if not high and not moderate:
        return ""

    entered_states = {"filled", "closed", "order_placed", "pending_confirmation", "confirmed", "submitting"}

    def _bucket(row: dict) -> str:
        st = row.get("trade_status")
        pt = row.get("pt_status")
        if st == "traded" and pt in entered_states:
            return "entered"
        if st == "filtered":
            return "missed"
        if st == "no_attempt":
            return "no_attempt"
        return "missed"

    lines = [f"*{section_num}. 📊 EP OUTCOMES TODAY*"]

    if high:
        entered = [o for o in high if _bucket(o) == "entered"]
        missed = [o for o in high if _bucket(o) != "entered"]
        lines.append(f"HIGH: {len(high)} detected → {len(entered)} entered · {len(missed)} missed")
        for o in entered[:5]:
            entry = o.get("last_entry_price")
            fwd = o.get("fwd_1d_pct")
            entry_str = f"@${float(entry):.2f}" if entry else "entered"
            fwd_str = f" {float(fwd):+.1f}%" if fwd is not None else ""
            lines.append(f"  • `{o['ticker']}` ({entry_str}{fwd_str})")
        from agents.market_intelligence.broker.skip_reasons import humanize
        for o in missed[:8]:
            label = humanize(o.get("skip_reason"))
            lines.append(f"  • `{o['ticker']}` — {label}")
        dropped = max(0, len(missed) - 8)
        if dropped:
            lines.append(f"  • …{dropped} more missed")

    if moderate:
        entered = [o for o in moderate if _bucket(o) == "entered"]
        lines.append(
            f"MODERATE: {len(moderate)} detected · {len(entered)} auto-entered (manual only)"
        )

    return "\n".join(lines)


# ── Evening briefing ───────────────────────────────────────────────────────────

_COOLDOWN_FOOTER_CAP = 3  # #479: was 8 → a long run-on line; top-3 highest-signal, rest via `show cooldowns`


def _format_cooldown_footer(cooldowns: list[dict]) -> str:
    """Compact cooldown footer: chronic (≥3 removals) + soonest-to-expire.
    `get_active_cooldowns()` already orders by removal_count DESC, cooldown_until ASC,
    so the top _COOLDOWN_FOOTER_CAP entries are the highest-signal ones. Overflow
    collapses to '+N more' — use `show cooldowns` for the full list.
    """
    if not cooldowns:
        return ""
    from datetime import datetime, timezone
    now = datetime.now(tz=timezone.utc)
    visible = cooldowns[:_COOLDOWN_FOOTER_CAP]
    overflow = len(cooldowns) - len(visible)
    parts = []
    for c in visible:
        days_left = max(0, (c["cooldown_until"] - now).days)
        chronic = " ⚠️" if c["removal_count"] >= 3 else ""
        parts.append(f"`{c['ticker']}` → {c['theme_name']} {days_left}d{chronic}")
    footer = "🧊 *Cooldowns:* " + "  •  ".join(parts)
    if overflow > 0:
        footer += f"  •  +{overflow} more (`show cooldowns`)"
    return footer


def _format_evening_briefing(
    regime: dict,
    rs_leaders: list[dict],
    themes: list[dict],
    velocity: list[dict],
    pullbacks: list[dict],
    turners: list[dict] | None = None,
    recovery: list[dict] | None = None,
    crypto_pulse: dict | None = None,
    strength_map: dict | None = None,
    briefing_date: str = "",
    fund_flags: dict[str, dict] | None = None,
    theme_rs_data: dict[str, dict] | None = None,
    prior_theme_scores: dict[str, float] | None = None,
    quality_warnings: list[str] | None = None,
    signal_quality_summary: dict | None = None,
    cooldowns: list[dict] | None = None,
    ep_outcomes: list[dict] | None = None,
    undercut_rallies: list[dict] | None = None,
    eco_map: dict[str, str] | None = None,
) -> str:
    """#479: the MONDAY (weekly reference/anchor) full brief — Tue–Fri render the
    materiality delta via brief_composer.compose_evening_brief instead. Retired
    from this signature 2026-07-26 (operator-ruled): the v1.0 closeout line
    (stale since the 7/24 declaration) and all 9M/sugar-baby params (strategy
    retired; `/9m` stays on demand; /sugarbabies retired 2026-11-09)."""
    # Theme section: use scorecard if RS data available, else legacy format
    if theme_rs_data:
        theme_section = _format_theme_scorecard(
            themes, theme_rs_data, prior_theme_scores or {}, section_num=3,
            eco_map=eco_map,
        )
    else:
        theme_section = _format_theme_section(themes, section_num=3)

    # #492 (operator 2026-07-20): RESTORE the RS-acceleration + rotation-recovery
    # signals — #479 ORPHANED them (built but never appended; the /watch-all
    # destination its comment named renders a different board). RISING (sustained
    # accel) + RECOVERY (fast 1M V-turn off a weak base — the crypto-proxy case the
    # velocity ≥40 floor deliberately hides) + ROTATION WATCH (sectors turning from
    # weak). Unanchored/pullbacks stay off the brief; the on-demand footer is dropped
    # (those commands were culled from the menu the same day).
    velocity_section = _format_velocity_section(velocity, section_num=4)
    recovery_section = _format_recovery_section(recovery or [], section_num=5)
    turners_section = _format_turners_section(turners or [], section_num=6)

    sections = [
        f"*Apollo Evening Briefing — {briefing_date}*",
        "",
    ]

    # Data quality warnings (prepended before section 1 if any)
    if quality_warnings:
        sections.append(_format_quality_warnings(quality_warnings))
        sections.append("")

    sections += [
        _format_regime_section(regime, section_num=1),
        "",
    ]
    # #493 slice-1 of the Market Strength Map: CRYPTO vs MARKET cross-asset pulse, placed
    # right under regime (it's a macro "where's the money" read that pairs with the regime).
    crypto_pulse_section = _format_crypto_pulse_section(crypto_pulse or {})
    if crypto_pulse_section:
        sections.append(crypto_pulse_section)
        sections.append("")
    # #494 slice-2 of the Market Strength Map: the COMPLEX table — each asset next to the
    # equities that express it, plus the SPREAD between them (operator-ruled 2026-08-08:
    # "group them"). Sits directly under the crypto pulse, which is slice 1 of the same map.
    # Fetched by the async caller and passed in, exactly like `crypto_pulse` — this formatter
    # is SYNC and must stay that way.
    from agents.market_intelligence.strength_map import format_strength_map
    strength_map_section = format_strength_map(strength_map or {})
    if strength_map_section:
        sections.append(strength_map_section)
        sections.append("")
    sections += [
        _format_rs_section(rs_leaders[:10], section_num=2, fund_flags=fund_flags),  # top-10 (#479)
        "",
        theme_section,
        "",
    ]
    # RS acceleration / recovery / rotation — restored to the brief (#492).
    for _sec in (velocity_section, recovery_section, turners_section):
        if _sec:
            sections.append(_sec)
            sections.append("")

    # #479: EP outcomes recap + Friday signal quality — previously fetched but
    # silently DISCARDED by this formatter (two of the 11 orphaned params the
    # design gave homes). The delta brief surfaces them Tue–Fri; the Monday
    # anchor gets the same sections here.
    ep_outcomes_section = _format_ep_outcomes_section(ep_outcomes or [], section_num=7)
    if ep_outcomes_section:
        sections.append(ep_outcomes_section)
        sections.append("")
    if signal_quality_summary:
        sq_section = _format_signal_quality_section(signal_quality_summary, section_num=8)
        if sq_section:
            sections.append(sq_section)
            sections.append("")

    cooldown_footer = _format_cooldown_footer(cooldowns or [])
    if cooldown_footer:
        sections.append(cooldown_footer)
        sections.append("")
    sections.append("_Do your review. Pull up charts. Apply your judgment._")
    return "\n".join(sections)


async def _emit_evening_brief_outcome(success: bool, today_str: str, chars: int) -> None:
    """#495: durable send-confirmation for the 18:00 ET evening brief — extracted
    so it's testable without standing up send_evening_briefing's full DB gather.

    send_telegram_message returns False on failure without raising (never raises —
    see its docstring), so without this the send outcome was LOG-ONLY: a same-day
    container restart erased the only record and "did tonight's brief send?" was
    unanswerable from the DB (the 2026-07-20 false-alarm gap). Each log_audit_event
    call is wrapped even though log_audit_event itself never raises — matches the
    idiom used above for ep_catalyst_suppressed/premarket_gap_risk — so a future
    change to that contract can never take down a brief that already sent.
    """
    if success:
        logger.info(f"Evening briefing sent for {today_str}")
        try:
            await log_audit_event(
                EVENING_BRIEF_SENT, f"evening brief sent for {today_str} ({chars} chars)",
                f'{{"date": "{today_str}", "chars": {chars}}}')
        except Exception as e:  # loud-ok: telemetry-of-telemetry; the brief already sent
            logger.warning(f"evening_brief_sent audit emit failed (non-fatal): {e}")
    else:
        logger.error("Failed to send evening briefing")
        # The audit row is written FIRST and unconditionally — durable regardless
        # of whether the best-effort alert below itself lands.
        try:
            await log_audit_event(
                EVENING_BRIEF_SEND_FAILED, f"evening brief FAILED to send for {today_str}",
                f'{{"date": "{today_str}"}}')
        except Exception as e:  # loud-ok: fallback-of-the-fallback — nothing above
            logger.warning(f"evening_brief_send_failed audit emit failed (non-fatal): {e}")
        try:
            # send_telegram_message already strips markup to plain on a 400, so a
            # False return above is a real send failure, not a formatting one —
            # worth flagging. No explicit chat_id: goes to the default operator
            # (first TELEGRAM_ALLOWED_USER_IDS entry) — the right fallback target
            # if a bad chat_id was what caused the original failure.
            await send_telegram_message(
                f"⚠️ Evening brief FAILED to send for {today_str} — it did not reach you; check logs.")
        except Exception:  # loud-ok: the alert is best-effort; the evening_brief_send_failed audit row is durable
            pass


async def _fetch_sizing_blocked_today(today) -> "int | None":
    """#508/#456 — count today's setups skipped by the sizing floor
    (`setup:size_too_small`, i.e. <1 share after the multipliers).

    DISPLAY ONLY. Operator ruled ACCEPT AND FLAG 2026-07-30 — "in crisis, risk
    management comes first": the block itself is CORRECT (Crisis regime at 0.25x
    leaves ~$12 risk/trade, and a $16-29 per-share stop cannot fit in that). What
    was wrong is that it was SILENT — a partially-halted account should never be
    an invisible state. First fired 2026-07-30 (SIMO, EME, PWR); zero occurrences
    before that, lifetime.

    Fail-soft: returns None on error so the brief says "unavailable" rather than
    showing 0, which would be indistinguishable from a genuinely clear day.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT COUNT(*) FROM mi_live_trades "
                "WHERE alert_date = $1::date AND skip_reason LIKE '%size_too_small%'",
                today,
            )
    except Exception as e:  # loud-ok: display-only; None renders as "unavailable"
        logger.warning(f"sizing-blocked count failed (non-fatal): {e}")
        return None


async def _fetch_unanchored_sessions(today: date) -> list[dict]:
    """#479 §1.7b substrate: the last UNANCHORED_SESSIONS_NEEDED distinct
    mi_stock_scores dates on/before today (SESSION-based via
    get_recent_score_dates, so a weekend/holiday gap never breaks the
    5-session streak), each paired with its top-30 RS leader rows
    (get_rs_leaders — the SAME liquidity/ETF filters used everywhere else in
    the brief, reused rather than re-implemented) and that date's theme
    membership.

    Raises on any session date with ZERO mi_themes rows — converted to None
    by the caller's _ok(), which renders a visible "could not run" line. A
    date with no theme rows means the theme engine didn't run that day, so
    membership is UNKNOWABLE, not "nothing was themed"; silently treating it
    as the latter would inflate that session's unanchored set and could
    manufacture a fake persistent-set change."""
    from agents.market_intelligence.brief_composer import UNANCHORED_SESSIONS_NEEDED
    from agents.market_intelligence.db import get_recent_score_dates, get_themed_tickers_on_dates

    dates = await get_recent_score_dates(today, UNANCHORED_SESSIONS_NEEDED)
    if not dates:
        return []
    leaders_lists = await asyncio.gather(*(get_rs_leaders(d, limit=30) for d in dates))
    themed_by_date, dates_with_theme_rows = await get_themed_tickers_on_dates(dates)
    missing = [d for d in dates if d not in dates_with_theme_rows]
    if missing:
        raise RuntimeError(f"no mi_themes rows for session date(s) {missing}")
    return [
        {"date": d, "leaders": leaders, "themed_tickers": themed_by_date.get(d, set())}
        for d, leaders in zip(dates, leaders_lists)
    ]


async def _compose_delta_brief(
    today: date,
    regime: dict,
    rs_leaders: list[dict],
    themes: list[dict],
    scored_themes: list[dict],
    velocity: list[dict],
    turners: list[dict] | None,
    recovery: list[dict] | None,
    crypto_pulse: dict,
    warnings: list[str] | None,
    cooldowns: list[dict] | None,
    ep_outcomes: list[dict] | None,
    undercut_rallies: list[dict] | None,
    signal_quality_summary: dict | None,
) -> str:
    """#479 Tue–Fri path: fetch the prior-trading-day substrate (read-only,
    existing dated tables — zero new persistence) and hand everything to the
    pure composer. Every prior-side fetch degrades to None on failure so the
    composer renders an explicit "Δ skipped / fetch failed" line — silence is
    never ambiguous with "didn't run"."""
    from agents.market_intelligence.brief_composer import (
        BriefData, compose_evening_brief, prior_trading_day,
    )
    from agents.market_intelligence.db import (
        get_regime_recent, get_theme_prior_within, get_theme_first_seen_count,
        get_prior_score_date, get_flag_breaks_count,
    )

    prior_td = prior_trading_day(today)

    # Prior score date resolved EXPLICITLY (never _resolve_score_date's
    # latest-fallback, which would make yesterday == today and zero the diff).
    prior_sd = None
    try:
        prior_sd = await get_prior_score_date(today)
    except Exception as e:
        logger.warning(f"prior score date fetch failed: {e}")

    results = await asyncio.gather(
        get_regime_recent(today, limit=10),
        get_theme_prior_within(today),
        get_theme_first_seen_count(today),
        get_crypto_vs_market_pulse(as_of=prior_td),
        get_flag_breaks_count(today),
        get_rs_leaders(prior_sd, limit=100) if prior_sd else asyncio.sleep(0),
        _fetch_unanchored_sessions(today),
        return_exceptions=True,
    )

    def _ok(value, name):
        if isinstance(value, BaseException):
            logger.warning(f"delta-brief fetch '{name}' failed: {value}")
            return None
        return value

    regime_history = _ok(results[0], "regime_recent")
    theme_prior = _ok(results[1], "theme_prior")
    theme_births = _ok(results[2], "theme_births")
    crypto_prior = _ok(results[3], "crypto_prior") or {}
    flag_breaks = _ok(results[4], "flag_breaks")
    leaders_prior = _ok(results[5], "leaders_prior") if prior_sd else None
    unanchored_sessions = _ok(results[6], "unanchored_sessions")

    # Prior-day theme MEMBERSHIP (for the unanchored delta) is a same-date
    # concept: use only rows at the latest prior theme_date.
    themed_tickers_prior: set | None = None
    if theme_prior:
        latest_prior = max(r["theme_date"] for r in theme_prior.values())
        themed_tickers_prior = set()
        for r in theme_prior.values():
            if r["theme_date"] == latest_prior:
                themed_tickers_prior.update(r.get("tickers") or [])

    themed_tickers_today: set = set()
    for t in themes:
        themed_tickers_today.update(t.get("tickers") or [])

    # Attach display descriptions to today's leader rows (deep-jump lines).
    try:
        from agents.market_intelligence.universe import get_description
        for s in rs_leaders:
            if "desc" not in s:
                s["desc"] = get_description(s.get("ticker")) or s.get("sector") or ""
    except Exception as e:  # display garnish only — never block the brief on it
        logger.warning(f"leader description attach failed: {e}")

    # Cooldowns newly started today (ET day of removed_at).
    cooldowns_new = 0
    for c in cooldowns or []:
        ra = c.get("removed_at")
        if ra is not None and ra.astimezone(_ET).date() == today:
            cooldowns_new += 1

    # Rotation clusters (≥2 names per sector — same rule as the Monday section).
    by_sector: dict[str, int] = {}
    for s in turners or []:
        sec = s.get("sector")
        if sec:
            by_sector[sec] = by_sector.get(sec, 0) + 1
    rotation_clusters = sorted(
        ((k, v) for k, v in by_sector.items() if v >= 2), key=lambda x: -x[1]
    )

    # RISING qualifying count uses the same display filter as the Monday
    # section (2 consecutive positive weeks), on the un-capped fetch.
    velocity_qual = len([
        s for s in velocity if (s.get("v1w") or 0) > 0 and (s.get("v2w") or 0) > 0
    ])

    sq_block = None
    if signal_quality_summary:
        sq_block = _format_signal_quality_section(signal_quality_summary, section_num=None) or None

    data = BriefData(
        briefing_date=today,
        prior_trading_date=prior_td,
        regime=regime,
        regime_history=regime_history,
        size_mult=_regime_size_multiplier(regime),
        crypto_pulse=crypto_pulse or {},
        crypto_pulse_prior=crypto_prior,
        theme_scores=scored_themes,
        theme_prior=theme_prior,
        theme_births_today=theme_births,
        theme_days_active={
            t["name"]: t.get("days_active") for t in themes
            if t.get("name") and t.get("days_active") is not None
        },
        rs_leaders=rs_leaders,
        rs_leaders_prior=leaders_prior,
        prior_leader_depth=100,
        themed_tickers_today=themed_tickers_today,
        themed_tickers_prior=themed_tickers_prior,
        unanchored_sessions=unanchored_sessions,
        ep_outcomes=ep_outcomes,
        sizing_blocked_today=await _fetch_sizing_blocked_today(today),
        undercut_today_count=len(undercut_rallies) if undercut_rallies is not None else None,
        flag_breaks_today=flag_breaks,
        velocity_qual=velocity_qual,
        recovery_qual=len(recovery) if recovery is not None else None,
        recovery_top=(recovery[0].get("ticker") if recovery else None),
        rotation_clusters=rotation_clusters,
        cooldowns_active=len(cooldowns) if cooldowns is not None else None,
        cooldowns_new_today=cooldowns_new,
        quality_block=_format_quality_warnings(warnings) if warnings else None,
        signal_quality_block=sq_block,
        is_friday=today.weekday() == 4,
    )
    return compose_evening_brief(data)


async def send_evening_briefing(
    chat_id: int | None = None, *, dry_run: bool = False,
) -> str:
    """
    Assemble and send the evening briefing. #479 (operator-ruled 2026-07-26):
    Monday = the FULL brief (weekly reference/anchor, legacy section stack);
    Tue–Fri (and weekend runs) = the materiality DELTA brief vs the prior
    trading day, composed by brief_composer.compose_evening_brief.
    Returns the briefing text.
    """
    today = _et_today()
    today_str = today.strftime("%Y-%m-%d")

    from agents.market_intelligence.brief_composer import brief_mode
    from agents.market_intelligence.db import get_active_cooldowns as _get_active_cooldowns

    mode = brief_mode(today)

    # #494 slice 2 — the strength map is fetched OUTSIDE the gather below, deliberately.
    # That gather is the brief's critical path: if one coroutine raises, asyncio.gather kills
    # the whole brief. The map is a READ-ONLY section and must never be able to do that, so it
    # gets its own try/except and degrades to "no section" instead.
    strength_map: dict | None = None
    try:
        from agents.market_intelligence.strength_map import compute_strength_map
        strength_map = await compute_strength_map(today)
    except Exception as e:  # loud-ok: read-only section; the brief matters more than the map
        logger.warning(f"strength map unavailable, brief continues without it: {e}")

    regime, rs_leaders, themes, velocity, pullbacks, turners, recovery, crypto_pulse, fund_flags, prior_theme_scores, warnings, cooldowns = (
        await asyncio.gather(
            get_latest_regime(include_breadth_history=True),
            get_rs_leaders(today_str, limit=30),
            get_today_themes(today_str),
            # limit=200 (was 15): the delta brief's "Rising N qual" state line
            # needs an honest qualifying COUNT, not a capped slice (#479); the
            # Monday RISING section still renders its top-6 only.
            get_rs_velocity(today_str, min_rs=40.0, limit=200),
            get_ma_pullbacks(today_str),
            get_rs_turners(today_str),
            # limit=500 (was 12): "Recovery N qual" is the raw qualifying count
            # (avg ~76/day, design §1.6); Monday's section still shows top-10.
            get_rs_recovery(today_str, limit=500),
            get_crypto_vs_market_pulse(),
            get_fundamental_flags(today_str),
            get_prior_theme_scores(today_str),
            get_quality_warnings(today),
            _get_active_cooldowns(),
        )
    )
    regime = await annotate_acting_bar(regime or {"regime": "Unknown", "ep_threshold": 70})

    # Refresh description overrides so newly enriched tickers show industry names
    try:
        from agents.market_intelligence.db import get_ticker_overrides
        from agents.market_intelligence.universe import apply_overrides
        overrides = await get_ticker_overrides()
        if overrides:
            apply_overrides(overrides)
    except Exception as e:
        # Advisory-only (briefing proceeds with stale/no overrides), but a
        # DB outage here should be visible, not invisible — #381.
        logger.warning(f"Ticker overrides refresh failed: {e}")

    # Collect all theme constituent tickers and fetch their RS data in one query
    all_theme_tickers = []
    for t in themes:
        all_theme_tickers.extend(t.get("tickers") or [])
    all_theme_tickers = list(set(all_theme_tickers))
    theme_rs_data = await get_rs_for_tickers(today_str, all_theme_tickers) if all_theme_tickers else {}

    # ADR 0032 (#473): theme → ecosystem mapping for the compact ecosystem
    # scorecard. Tonight's mappings are written by run_theme_engine (nightly
    # pull, 5 PM ET) before this job (8 PM ET); unmapped names degrade to the
    # ❔ footnote. load_ecosystem_assignments itself degrades to {} on any DB
    # failure → _format_theme_scorecard falls back to the legacy stage view.
    # #479: only the Monday full brief renders the ecosystem scorecard — the
    # delta brief diffs at THEME level (ecosystem grouping is presentational
    # and mi_theme_ecosystems is current-state-only / undiffable, design §2).
    eco_map: dict[str, str] = {}
    if mode == "full":
        from agents.market_intelligence.theme_ecosystems import load_ecosystem_assignments
        eco_map = await load_ecosystem_assignments()

    # Scored themes (trimmed-mean comp per theme) — the delta brief's theme
    # levels AND the theme tweet both use this; computed once here.
    scored_themes: list[dict] = []
    if theme_rs_data and themes:
        scored_themes, _ = _compute_scored_themes(themes, theme_rs_data, prior_theme_scores or {})

    # Weekly signal quality section (Fridays only: weekday 4)
    signal_quality_summary = None
    if today.weekday() == 4:
        try:
            from agents.market_intelligence.outcome_tracker import get_weekly_signal_summary
            signal_quality_summary = await get_weekly_signal_summary()
        except Exception as e:
            logger.warning(f"Signal quality summary failed: {e}")

    # 9M / sugar-baby sections: REMOVED entirely (#479, operator-ruled
    # 2026-07-26 — strategy retired; `/9m` stays on demand; /sugarbabies retired 2026-11-09).
    # v1.0 closeout line: RETIRED (#479 — stale since the 7/24 declaration).

    # U&R (Undercut & Rally, #98) — today's detections. None = fetch FAILED
    # (the delta brief must say "fetch failed", never fake a quiet zero).
    undercut_rallies: list[dict] | None = None
    try:
        from agents.market_intelligence.db import get_undercut_rallies
        undercut_rallies = await get_undercut_rallies(today_str)
    except Exception as e:
        logger.warning(f"U&R fetch failed: {e}")

    # EP outcomes for today — every HIGH detected should have a terminal state.
    # None = fetch failed (distinct from a genuine zero-EP day).
    ep_outcomes: list[dict] | None = None
    try:
        from agents.market_intelligence.db import get_ep_outcomes
        all_outcomes = await get_ep_outcomes(days_back=1)
        ep_outcomes = [o for o in all_outcomes if str(o.get("alert_date")) == today_str]
    except Exception as e:
        logger.warning(f"EP outcomes fetch failed: {e}")

    if mode == "delta":
        text = await _compose_delta_brief(
            today=today,
            regime=regime,
            rs_leaders=rs_leaders,
            themes=themes,
            scored_themes=scored_themes,
            velocity=velocity,
            turners=turners,
            recovery=recovery,
            crypto_pulse=crypto_pulse,
            warnings=warnings,
            cooldowns=cooldowns,
            ep_outcomes=ep_outcomes,
            undercut_rallies=undercut_rallies,
            signal_quality_summary=signal_quality_summary,
        )
    else:
        text = _format_evening_briefing(
            regime=regime,
            rs_leaders=rs_leaders,
            themes=themes,
            velocity=velocity,
            pullbacks=pullbacks,
            turners=turners,
            recovery=recovery,
            crypto_pulse=crypto_pulse,
            strength_map=strength_map,
            briefing_date=today_str,
            fund_flags=fund_flags,
            theme_rs_data=theme_rs_data,
            prior_theme_scores=prior_theme_scores,
            quality_warnings=warnings,
            signal_quality_summary=signal_quality_summary,
            cooldowns=cooldowns,
            ep_outcomes=ep_outcomes,
            undercut_rallies=undercut_rallies,
            eco_map=eco_map,
        )

    hier_line = None
    # THEME-HIERARCHY health line (#506, operator: no operator surface ever rendered
    # `parent_theme` — the 1-of-94-for-11-days blind spot). Isolated OUTSIDE the gather above and
    # its own try/except, mirroring the strength_map pattern in this same function: a health-line
    # failure must never break the operator's primary nightly message. Reads TONIGHT's own
    # `theme_hierarchy_health` audit row (written by `_post_nightly_audit_job` at 17:30 ET,
    # before this 18:00 ET job) — never re-computes.
    try:
        from agents.market_intelligence.health_checks import get_theme_hierarchy_evening_line
        hier_line = await get_theme_hierarchy_evening_line()
    except Exception as e:
        logger.warning(f"Theme-hierarchy evening line unavailable, brief continues without it: {e}")

    # dry_run: COMPOSE ONLY — no Telegram, no audit row, no chart mosaic, no Twitter post.
    # Added 2026-08-04 after I rendered this brief for review by monkey-patching
    # `send_telegram_message` on the module, the patch did not take, and the operator received a
    # SECOND evening brief at 19:45 — a duplicate message, on the day spent removing duplicate
    # messages. There was no supported way to LOOK at this brief without sending it, so the
    # workaround was inevitable and so was the accident. Inspecting is now a supported path;
    # monkey-patching a sender is not a review technique.
    #
    # The stored theme lines (evening_lines.py) are read LAST and under the lock every sender of them
    # holds, so a line stored while this brief was being composed still makes it in, and none goes
    # out twice. Told = marked delivered, only after a True send; on a failed send they stay stored
    # and `_evening_briefing_job` sends them on their own. An explicit chat or a withheld recovery
    # send is not "told", so neither carries them.
    async with evening_lines.LOCK:
        pending: list[evening_lines.Line] = []
        if chat_id is None and not evening_lines.sends_are_held():
            try:
                pending = await evening_lines.undelivered()
            except Exception as e:  # loud-ok: the send of leftovers after the brief reads again and pages
                logger.error(f"Stored theme lines unreadable, brief continues without them: {e}")
        text = evening_lines.add_to_brief(text, hier_line, pending)
        if dry_run:
            return text

        success = await send_telegram_message(text, chat_id)
        if success:
            await evening_lines.mark_delivered(pending, "evening brief")
    await _emit_evening_brief_outcome(success, today_str, len(text))

    # Post the RS leaders chart mosaic + theme table image to Twitter/X. The mosaic is no longer a
    # Telegram message of its own (docs/design/alert_noise_2027-01-01.md row 2).
    mosaic_bytes = None
    try:
        from agents.market_intelligence.charts import (
            build_chart_mosaic, build_theme_table_image,
        )
        from agents.market_intelligence.twitter import post_to_twitter, post_theme_tweet
        chart_tickers = [s["ticker"] for s in rs_leaders[:20]]

        # Build theme table image (pass theme_rs_data for constituent ticker RS)
        theme_img = build_theme_table_image(scored_themes, today_str, theme_rs_data=theme_rs_data) if scored_themes else None

        if chart_tickers:
            mosaic_bytes, _url = await build_chart_mosaic(chart_tickers)
            twitter_tasks = [post_to_twitter(rs_leaders, regime, today_str, mosaic_bytes=mosaic_bytes)]
            if scored_themes:
                twitter_tasks.append(post_theme_tweet(scored_themes, today_str, image_bytes=theme_img))

            results = await asyncio.gather(*twitter_tasks, return_exceptions=True)
            # Log any failures — return_exceptions=True silently swallows them otherwise
            twitter_names = ["rs_leaders_tweet"]
            if scored_themes:
                twitter_names.append("theme_tweet")
            for name, result in zip(twitter_names, results):
                if isinstance(result, Exception):
                    logger.error(f"Twitter/chart task '{name}' failed: {result}")
                elif result is False:
                    logger.warning(f"Twitter/chart task '{name}' returned False (check credentials or rate limits)")
                else:
                    logger.info(f"Twitter/chart task '{name}' OK")
    except Exception as e:
        logger.warning(f"Chart mosaic / Twitter failed (non-critical): {e}")

    return text


# ── Morning briefing ───────────────────────────────────────────────────────────

# Theme bonus for EP composite sort (sort-only — displayed score unchanged)
_THEME_BONUS = {"Accelerating": 15, "Mainstream": 10, "Nascent": 5}


def _ep_composite_key(ep: dict, theme_stage_by_ticker: dict[str, str]) -> float:
    """
    Composite priority score for sorting EP alerts in the morning briefing.
    = EP score + theme bonus + RS rank bonus (capped at 10).

    Theme bonus: Accelerating=15, Mainstream=10, Nascent=5, none=0.
    RS bonus: rs_composite / 10, capped at 10 (RS 100 → +10, RS 50 → +5).

    The displayed ep_score is never modified — this is sort-order only.
    """
    theme_stage = theme_stage_by_ticker.get(ep["ticker"], "")
    theme_bonus = _THEME_BONUS.get(theme_stage, 0)
    rs = ep.get("rs_composite")
    if rs is None:
        # NULL indicates the ticker dropped from the RS universe (delisted,
        # sub-$10, non-CS) between scoring and EP detection. Log as a
        # universe-drift signal and use a neutral bonus so we neither promote
        # nor bury the alert purely because of the missing score.
        logger.warning(
            "EP alert with no RS score — universe drift: ticker=%s alert_date=%s",
            ep.get("ticker"), ep.get("alert_date"),
        )
        rs_bonus = 5.0
    else:
        rs_bonus = min(rs / 10, 10)
    return ep["ep_score"] + theme_bonus + rs_bonus


def _format_overnight_section(
    snapshot: list[dict],
    news: str | None = None,
) -> str:
    """Format the overnight market moves + headline news section."""
    if not snapshot:
        return ""

    lines = ["*OVERNIGHT*"]

    # Price line: SPY -1.8% | QQQ -2.3% | VIX 34 (+18%) | CL $112 (+4.2%)
    parts = []
    for item in snapshot:
        name = item["name"]
        pct = item["pct_change"]
        price = item["price"]
        sign = "+" if pct >= 0 else ""
        if item["category"] == "volatility":
            parts.append(f"{name} {price:.0f} ({sign}{pct:.1f}%)")
        elif item["category"] == "commodity":
            parts.append(f"{name} ${price:.0f} ({sign}{pct:.1f}%)")
        else:
            parts.append(f"{name} *{sign}{pct:.1f}%*")
    lines.append("  " + "  |  ".join(parts))

    # News or no-news signal
    if news:
        # Split into bullet points by sentence.
        # Negative lookbehind avoids splitting after common abbreviations
        # (U.S., a.m., p.m., e.g., i.e., vs., etc., Dr., Mr., Mrs., St., Corp., Inc.)
        # and after single uppercase letters (initials like "J. Powell").
        # Cap at 2 bullets — the prompt asks for ≤2 sentences; this is the safety net
        # that stops a non-compliant Perplexity essay from becoming a wall of text
        # (2026-06-08: "no catalyst" days produced 6 bullets enumerating non-events).
        sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(news) if s.strip()]
        for s in sentences[:2]:
            lines.append(f"  • _{s}_")
    else:
        # Check if any index moved significantly
        index_moves = [i for i in snapshot if i["category"] == "index" and i["triggered"]]
        if index_moves:
            lines.append("  _No clear headline catalyst. Gap in a news vacuum — watch for institutional flow._")

    return "\n".join(lines)


async def _get_economic_calendar() -> str | None:
    """
    Fetch today's key economic events via Perplexity.
    Returns a concise string of events or None.
    """
    today = _et_today()
    day_str = today.strftime("%A, %B %d, %Y")
    query = (
        f"List up to 5 key scheduled US economic events, data releases, or Fed speeches for {day_str}. "
        f"Format EACH on one line as '<time> ET — <event name>', e.g. '8:30 AM ET — Initial Jobless "
        f"Claims'. EVERY line MUST contain the event NAME — never output a time with no event. "
        f"Give all times in US Eastern Time (convert any UTC/GMT to ET; NEVER output UTC/GMT). No preamble."
    )
    try:
        from agents.market_intelligence.theme_engine import _is_garbage
        answer = await search_news_perplexity(query, recency="day")
        if not answer or _is_garbage(answer):
            return None
        # Clean up citation markers and markdown
        clean = re.sub(r"\[\d+\]", "", answer)
        clean = re.sub(r"\*+", "", clean).replace("#", "")

        # Try splitting by newlines first (if Perplexity returned line-separated)
        raw_lines = [l.strip() for l in clean.split("\n") if l.strip()]

        # If single paragraph, split by sentence boundaries
        if len(raw_lines) <= 1 and raw_lines:
            text = raw_lines[0]
            sentences = _SENTENCE_SPLIT_RE.split(text)
            raw_lines = [s.strip() for s in sentences if s.strip()]

        # A line that is ONLY a time (no event name) is content-less — drop it. Guards the
        # 2026-06-18 "bare-times" regression: better to show fewer/no items than meaningless
        # times. Iterate all lines (not [:5]) so dropped bare-time lines don't starve the cap.
        time_only = re.compile(r"^\d{1,2}:\d{2}\s*(?:AM|PM)?\s*ET\b[\s—\-–:.]*$", re.IGNORECASE)
        bullets = []
        for line in raw_lines:
            # Strip leading numbering (1. 2. etc) or bullet chars
            line = re.sub(r"^[\d]+[.)]\s*", "", line)
            line = re.sub(r"^[-•]\s*", "", line).strip()
            if not line or time_only.match(line):
                continue
            bullets.append(f"• {line}")
            if len(bullets) >= 5:
                break
        return "\n".join(bullets) if bullets else None
    except Exception as e:
        logger.warning(f"Economic calendar fetch failed: {e}")
        return None


# ── Fix-2b (2026-07-14) — already-printed scheduled-release signal ────────────
# 2026-07 miss: CPI printed 8:30 AM ET and moved the market, but a Perplexity
# timeout blanked the overnight summary → the brief said "no clear catalyst"
# WHILE its own CALENDAR section showed "8:30 AM ET — CPI". The calendar is
# already-fetched data; this derives a deterministic "this release ALREADY
# printed today" driver signal from it, independent of Perplexity health. It is
# (a) threaded into the overnight-news prompt as context and (b) appended to
# the OVERNIGHT section as a determined-from-data line even when Perplexity
# fully degrades. Happy path with no printed high-impact release: no-op.

# "8:30 AM ET" — the exact shape _get_economic_calendar prompts Perplexity for.
_CAL_TIME_RE = re.compile(r"\b(\d{1,2}):(\d{2})\s*(AM|PM)\s*ET\b", re.IGNORECASE)

# High-impact scheduled US releases/events that plausibly move the whole tape.
# Deliberately curated — a minor weekly print shouldn't add a driver line.
_HIGH_IMPACT_RELEASE_RE = re.compile(
    r"\b(cpi|ppi|pce|fomc|gdp|nonfarm|non-farm|payrolls?|jobs report"
    r"|unemployment rate|jobless claims|retail sales|ism|jolts"
    r"|consumer (?:price|confidence|sentiment)|producer price|michigan"
    r"|rate decision|fed (?:funds|chair|minutes|rate)|powell)\b",
    re.IGNORECASE,
)


def _already_printed_releases(
    econ_calendar: str | None, now_et: datetime | None = None,
) -> list[str]:
    """From the brief's economic-calendar text, return the HIGH-IMPACT lines
    whose ET release time is already in the past (i.e. the data has PRINTED
    before the brief went out). Lines without a parseable '<H>:<MM> AM/PM ET'
    time or without a high-impact keyword are skipped (conservative). Capped
    at 3 lines to keep the brief tight."""
    if not econ_calendar:
        return []
    now_et = now_et or datetime.now(_ET)
    printed: list[str] = []
    for raw in econ_calendar.split("\n"):
        line = raw.lstrip("•").strip()
        if not line:
            continue
        m = _CAL_TIME_RE.search(line)
        if not m or not _HIGH_IMPACT_RELEASE_RE.search(line):
            continue
        hour, minute, ampm = int(m.group(1)), int(m.group(2)), m.group(3).upper()
        if not (1 <= hour <= 12 and 0 <= minute <= 59):
            continue
        hour24 = (hour % 12) + (12 if ampm == "PM" else 0)
        release_dt = now_et.replace(hour=hour24, minute=minute, second=0, microsecond=0)
        if release_dt <= now_et:
            printed.append(line)
        if len(printed) >= 3:
            break
    return printed


def _append_printed_release_line(
    overnight_section: str | None, printed_releases: list[str],
) -> str | None:
    """Append the determined-from-data 'already printed' driver line to the
    OVERNIGHT section — creating the section when Perplexity degradation left
    it empty. No printed releases → section returned unchanged (happy path)."""
    if not printed_releases:
        return overnight_section
    release_line = ("  📊 _Data printed: " + "; ".join(printed_releases)
                    + " — likely market driver._")
    if overnight_section:
        return overnight_section + "\n" + release_line
    return "*OVERNIGHT*\n" + release_line


async def _get_overnight_news(
    snapshot: list[dict] | None = None,
    printed_releases: list[str] | None = None,
) -> str | None:
    """
    Query Perplexity for overnight market news.
    If snapshot has triggered movers, asks about specific moves.
    Otherwise asks for general pre-market headlines.
    printed_releases (Fix-2b): scheduled releases that already printed today —
    threaded into the query so the LLM weighs them as candidate drivers.
    Returns concise news string or None.
    """
    triggered = [i for i in (snapshot or []) if i.get("triggered")]

    release_note = ""
    if printed_releases:
        release_note = (
            " Note: the following scheduled US economic releases have ALREADY "
            "printed today, before this brief: " + "; ".join(printed_releases)
            + ". Weigh them as candidate drivers of the market move."
        )

    if triggered:
        # Build a contextual query based on what moved
        movers = []
        for item in triggered:
            sign = "up" if item["pct_change"] > 0 else "down"
            movers.append(f"{item['name']} {sign} {abs(item['pct_change']):.1f}%")
        movers_str = ", ".join(movers)
        query = (
            f"In one or two sentences, what is the most likely driver of today's move "
            f"({movers_str})? If there is no single fresh news catalyst, say so plainly and "
            f"state whether it looks like a technical bounce / reversion from the prior "
            f"session, plus the single most relevant macro or geopolitical headline if one "
            f"exists. Be concise — do not list everything that did not happen."
            f"{release_note}"
        )
    else:
        today = _et_today()
        day_str = today.strftime("%A, %B %d, %Y")
        query = (
            f"What are the top US stock market headlines for {day_str}? "
            f"Focus on overnight developments, earnings, macro events, geopolitical news "
            f"that will affect today's trading session. Be specific and direct."
            f"{release_note}"
        )

    _OVERNIGHT_SYSTEM = (
        "You are a terse market-desk analyst writing ONE line for a trader's morning brief. "
        "Answer in AT MOST 2 short sentences (≤40 words total). State the single most likely "
        "driver of the move. "
        "A technical bounce or mean-reversion after the prior session's move IS a complete, "
        "valid answer — say it plainly (e.g. 'Bounce after Friday's selloff; no fresh catalyst'). "
        "If a real macro/geopolitical headline is relevant, name it in a few words (the person, "
        "policy, or event). "
        "HARD RULES — do NOT break these: "
        "Do NOT enumerate what did NOT happen (no lists of absent Fed/CPI/data/ceasefire items). "
        "Do NOT speculate about dealer flows, options positioning, or generic 'ongoing AI/tech "
        "optimism' unless that is the specific, sourced reason. "
        "Do NOT give advice on communicating to clients. "
        "No citation numbers. Do NOT restate index prices or percentages — the reader sees those. "
        "Only use news from the last 24 hours; if there is none, the one-line technical read is "
        "the correct and complete answer — do not pad it."
    )

    from agents.market_intelligence.theme_engine import _is_garbage
    answer = await search_news_perplexity(query, recency="day", system_prompt=_OVERNIGHT_SYSTEM)
    if not answer:
        logger.warning("Overnight news: Perplexity returned empty response")
        return None
    if _is_garbage(answer):
        logger.warning(f"Overnight news: filtered as garbage: {answer[:120]}")
        return None

    # Clean up
    clean = re.sub(r"\[\d+\]", "", answer)
    clean = re.sub(r"\*+", "", clean).replace("#", "").replace("\n", " ")
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


def _format_earnings_calendar(
    fundamental_flags: dict[str, dict],
    themes: list[dict] | None,
    rs_scores: dict[str, dict],
    today: date,
) -> str | None:
    """Format earnings-this-week section for morning briefing.

    Returns formatted text block or None if no earnings this week.
    """
    # Determine Mon–Fri of current week
    weekday = today.weekday()  # 0=Mon
    week_start = today - timedelta(days=weekday)
    week_end = week_start + timedelta(days=4)

    # Build ticker → theme name map from themes data
    ticker_theme: dict[str, str] = {}
    for t in (themes or []):
        for tk in (t.get("tickers") or []):
            if tk not in ticker_theme:
                ticker_theme[tk] = t.get("name", "")

    # Filter tickers with earnings this week
    earnings: list[dict] = []
    for ticker, flags in fundamental_flags.items():
        ed = flags.get("next_earnings_date")
        if ed is None:
            continue
        if isinstance(ed, str):
            try:
                ed = date.fromisoformat(ed)
            except (ValueError, TypeError):
                continue
        if week_start <= ed <= week_end:
            rs = rs_scores.get(ticker, {})
            rs_comp = rs.get("rs_composite")
            earnings.append({
                "ticker": ticker,
                "date": ed,
                "rs": round(rs_comp) if rs_comp is not None else None,
                "theme": ticker_theme.get(ticker, ""),
            })

    if not earnings:
        return None

    # Sort by date, then RS descending
    earnings.sort(key=lambda e: (e["date"], -(e["rs"] or 0)))

    # Group by date
    DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    by_date: dict[date, list[dict]] = {}
    for e in earnings:
        by_date.setdefault(e["date"], []).append(e)

    lines = ["📅 *EARNINGS THIS WEEK*"]
    for d in sorted(by_date):
        entries = by_date[d]
        parts = []
        for e in entries:
            label = e["ticker"]
            if e["rs"] is not None:
                label += f" (RS {e['rs']}"
                if e["theme"]:
                    label += f", {e['theme']}"
                label += ")"
            elif e["theme"]:
                label += f" ({e['theme']})"
            parts.append(label)

        ticker_str = " · ".join(parts)
        if d == today:
            lines.append(f"  ⚠️ TODAY: {ticker_str}")
        else:
            lines.append(f"  {DAY_NAMES[d.weekday()]}: {ticker_str}")

    return "\n".join(lines)


def _format_morning_briefing(
    regime: dict,
    ep_alerts: list[dict],
    briefing_date: str,
    premarket: dict[str, float] | None = None,
    themes: list[dict] | None = None,
    overnight_section: str | None = None,
    econ_calendar: str | None = None,
    quality_warnings: list[str] | None = None,
    earnings_calendar: str | None = None,
    ep_scan_log: list[dict] | None = None,
    overnight_errors: list[dict] | None = None,
    tinycap_observed: list[dict] | None = None,
    theme_merges: list[dict] | None = None,
) -> str:
    label = regime.get("regime", "Unknown")
    emoji = REGIME_EMOJI.get(label, "⚫")
    vix = regime.get("vix")
    ep_thresh, _sep_on = acting_bar_of(regime)

    vix_str = f"VIX {vix:.1f}" if vix is not None else ""
    regime_line = f"Market: {emoji} *{label}*"
    if vix_str:
        regime_line += f"  |  {vix_str}"
    regime_line += f"  |  EP filter {_ep_threshold_context(ep_thresh, _sep_on)}"

    sections = [f"*Apollo Morning Briefing — {briefing_date}*"]

    # Class B (#271): pre-open breadth-extreme flag — only when amber/green (suppress neutral
    # so the morning brief stays tight). The exhaustion/washout read is pre-open-useful.
    from agents.market_intelligence.breadth_color_rules import (
        coerce_breadth_monitor, class_b_color, CAUTION, BULL,
    )
    _bm = coerce_breadth_monitor(regime.get("breadth_monitor"))
    _b = class_b_color(_bm.get("up_20_5d_pct"), _bm.get("down_20_5d_pct"))
    if _b == CAUTION:
        sections.append(f"{CAUTION} *Breadth*: 5d up-thrust extreme ({_bm.get('up_20_5d_pct')}%) — exhaustion watch")
    elif _b == BULL:
        sections.append(f"{BULL} *Breadth*: 5d washout extreme ({_bm.get('down_20_5d_pct')}%) — oversold / rally-watch")

    # Engine errors from overnight run — shown prominently so nothing is missed
    if overnight_errors:
        # Bucket into rate-limited / transient API / parse / other so a flood
        # of one category (e.g. Anthropic 5xx burst) collapses to a single line.
        rate_limited_types  = {"validation_rate_limited", "anthropic_rate_limited",
                                "assignment_rate_limited", "discovery_rate_limited"}
        api_failure_types   = {"validation_api_failure", "assignment_api_failure",
                                "discovery_api_failure"}
        parse_error_types   = {"validation_error"}
        # Fix-1 (2026-07-14): data/broker-API failure rows (api_failure_<provider>)
        # whose class is TRANSIENT/self-healing (timeout / connect / transport /
        # per-symbol 402) no longer Telegram at failure time — here in the brief
        # they collapse to ONE quiet 🔵 line instead of per-row 🔴 entries.
        # ACTIONABLE api_failure rows (auth 401/403, 5xx, sustained escalations)
        # keep the loud 🔴 treatment via other_errs below.
        from agents.market_intelligence.llm_health import is_transient_api_failure_row

        def _is_quiet_api_row(r: dict) -> bool:
            return (str(r.get("event_type") or "").startswith("api_failure_")
                    and is_transient_api_failure_row(r))

        rate_limited = [r for r in overnight_errors if r.get("event_type") in rate_limited_types]
        api_failures = [r for r in overnight_errors if r.get("event_type") in api_failure_types]
        validation_errs = [r for r in overnight_errors if r.get("event_type") in parse_error_types]
        transient_api_rows = [r for r in overnight_errors if _is_quiet_api_row(r)]
        other_errs = [r for r in overnight_errors if r.get("event_type") not in
                      (rate_limited_types | api_failure_types | parse_error_types)
                      and not _is_quiet_api_row(r)]
        err_lines = [f"⚠️ *{len(overnight_errors)} engine event(s) overnight* — type 'show errors' for detail"]
        if rate_limited:
            err_lines.append(
                f"  🟠 {len(rate_limited)} Anthropic rate-limited call(s) — tickers unchanged"
            )
        if api_failures:
            err_lines.append(
                f"  🔵 {len(api_failures)} transient Anthropic API failure(s) "
                f"— will retry next run"
            )
        if validation_errs:
            err_lines.append(
                f"  🟡 {len(validation_errs)} theme validation parse error(s) "
                f"— tickers unchanged"
            )
        if transient_api_rows:
            err_lines.append(
                f"  🔵 {len(transient_api_rows)} transient data-API blip(s) "
                f"(timeout/connect/per-symbol 4xx) — self-healing, audit-only"
            )
        for r in other_errs[:3]:
            err_lines.append(f"  🔴 {r['summary']}")
        if len(other_errs) > 3:
            err_lines.append(f"  ... and {len(other_errs) - 3} more")
        sections.append("\n".join(err_lines))

    # Data quality warnings
    if quality_warnings:
        sections.append(_format_quality_warnings(quality_warnings))

    # ADR 0025 Arm B rail (#274): every overnight thesis merge surfaces here.
    # Empty (and absent) unless THEME_MERGE_ARM executed merges overnight.
    if theme_merges:
        merge_lines = [f"🔀 *{len(theme_merges)} theme merge(s) overnight* — thesis-coherence arm"]
        for r in theme_merges[:3]:
            merge_lines.append(f"  • {r.get('summary', '')}")
        if len(theme_merges) > 3:
            merge_lines.append(f"  … and {len(theme_merges) - 3} more")
        sections.append("\n".join(merge_lines))

    sections.append(regime_line)

    # Overnight section (market moves + news) — replaces old futures line
    if overnight_section:
        sections.append("")
        sections.append(overnight_section)
    elif premarket:
        parts = []
        if "spy_pct" in premarket:
            parts.append(f"SPY *{_fmt_sign(premarket['spy_pct'])}*")
        if "qqq_pct" in premarket:
            parts.append(f"QQQ *{_fmt_sign(premarket['qqq_pct'])}*")
        if parts:
            sections.append("Pre-market: " + "  |  ".join(parts))

    # Economic calendar
    if econ_calendar:
        sections.append("")
        sections.append(f"*CALENDAR*\n{econ_calendar}")

    # Earnings this week
    if earnings_calendar:
        sections.append("")
        sections.append(earnings_calendar)

    # Build ticker → theme stage map for composite sort (keep strongest stage per ticker)
    theme_stage_by_ticker: dict[str, str] = {}
    for t in (themes or []):
        stage = t.get("stage", "")
        for ticker in (t.get("tickers") or []):
            existing = theme_stage_by_ticker.get(ticker, "")
            if _THEME_BONUS.get(stage, 0) > _THEME_BONUS.get(existing, 0):
                theme_stage_by_ticker[ticker] = stage

    sorted_eps = sorted(
        ep_alerts,
        key=lambda ep: _ep_composite_key(ep, theme_stage_by_ticker),
        reverse=True,
    )

    sections += [
        "",
        _format_ep_section(sorted_eps, section_num=1, scan_log=ep_scan_log,
                           separation_on=acting_bar_of(regime)[1]),
    ]

    # Tiny-cap observe lane (operator-approved 2026-06-11, the MNTS $74M case):
    # movers that passed every gap/RVOL gate but sit under the $500M auto-trade
    # floor. Eyes-only — the fast-runner class where one pays for ten losers.
    if tinycap_observed:
        tc_lines = [f"🔬 *Tiny-cap movers* ({len(tinycap_observed)}) — observe-only, auto-trade excluded"]
        for t in sorted(tinycap_observed, key=lambda x: -(x.get("gap_pct") or 0))[:6]:
            gap = float(t.get("gap_pct") or 0)
            # skip_reason tail carries the cap: "filter:mcap_too_small: $74M < $500M"
            cap = (t.get("skip_reason") or "").rsplit(":", 1)[-1].strip()
            tc_lines.append(f"  • *{t.get('ticker')}* +{gap:.0f}%  ({cap})")
        if len(tinycap_observed) > 6:
            tc_lines.append(f"  …{len(tinycap_observed) - 6} more")
        sections += ["", "\n".join(tc_lines)]

    sections += [
        "",
        "_EP scan: 4–7 AM PT. HIGH alerts sent in real-time._",
    ]
    return "\n".join(sections)


# Cache Perplexity-sourced content per day to avoid non-deterministic re-rolls
_perplexity_cache: dict[str, dict] = {}  # {date_str: {"overnight_news": str, "econ_calendar": str}}


def _merge_overnight_error_rows(*row_lists: "list[dict] | None") -> list[dict]:
    """Merge the morning briefing's overnight audit-log queries, dedup by row id
    (a pattern-overlap query, e.g. validation_error matching both %error% and no
    other list, must not double-count), and drop probe-origin api_failure rows.

    2026-09-04 alert-sweep fix: an `api_failure_<provider>` row a probe tripped
    (llm_health._is_probe_origin, marker `origin=probe`) never Telegrammed — see
    llm_health.alert_api_failure — but the raw audit-log queries still surface
    it here, which would put a throwaway script's failure in front of the
    operator as a 🔴 overnight engine event. The row itself is kept (queryable
    via `show errors` / a direct audit-log read); it just never enters the
    morning digest, the one surface this fix is actually about."""
    seen: set = set()
    out: list[dict] = []
    for rows in row_lists:
        for r in (rows or []):
            rid = r.get("id")
            if rid is not None and rid in seen:
                continue
            if rid is not None:
                seen.add(rid)
            if "origin=probe" in str(r.get("summary") or ""):
                continue
            out.append(r)
    return out


async def send_morning_briefing(chat_id: int | None = None) -> str:
    """
    Assemble and send the morning briefing.
    Includes overnight market moves + headline news, EP alerts, regime context.
    Perplexity-sourced content (overnight news, calendar) is cached per day.
    """
    today = _et_today()
    today_str = today.strftime("%Y-%m-%d")
    cache = _perplexity_cache.get(today_str, {})

    from agents.market_intelligence.db import get_audit_log as _get_audit_log
    regime, ep_alerts, premarket, themes, watchlist, warnings, fund_flags, ep_scan_log, overnight_err_rows, overnight_api_rows, overnight_rate_rows, theme_merge_rows = await asyncio.gather(
        get_latest_regime(),
        get_today_ep_alerts(today_str),
        get_premarket_snapshot(),
        get_today_themes(today_str),
        get_overnight_watchlist(),
        get_quality_warnings(today),
        get_fundamental_flags(today_str),
        get_ep_scan_log(today_str),
        _get_audit_log(limit=10, event_type_like="%error%", since_hours=18),
        _get_audit_log(limit=10, event_type_like="%api_failure%", since_hours=18),
        _get_audit_log(limit=10, event_type_like="%rate_limited%", since_hours=18),
        # ADR 0025 Arm B rail: overnight thesis merges → info banner. Rows only
        # exist when THEME_MERGE_ARM is on and merges executed; empty otherwise.
        _get_audit_log(limit=6, event_type="theme_thesis_merged", since_hours=18),
    )
    # Merge + dedup by id (pattern overlap, e.g. validation_error matches both
    # %error%, won't double-count) and drop probe-origin api_failure rows.
    overnight_errors = _merge_overnight_error_rows(
        overnight_err_rows, overnight_api_rows, overnight_rate_rows)
    regime = await annotate_acting_bar(regime or {"regime": "Unknown", "ep_threshold": 70})

    # Earnings calendar — get RS scores for tickers with earnings data
    earnings_calendar_text = None
    if fund_flags:
        earnings_tickers = list(fund_flags.keys())
        rs_scores = await get_rs_for_tickers(today_str, earnings_tickers)
        earnings_calendar_text = _format_earnings_calendar(
            fund_flags, themes, rs_scores, today,
        )

    # Economic calendar — use cache if available
    if "econ_calendar" in cache:
        econ_calendar = cache["econ_calendar"]
    else:
        econ_calendar = await _get_economic_calendar()
        cache["econ_calendar"] = econ_calendar

    # Fix-2b: deterministic already-printed-release driver signal, derived from
    # the calendar we ALREADY have — independent of Perplexity health.
    printed_releases = _already_printed_releases(econ_calendar)

    # Fetch overnight snapshot + news (news always fetched, even without watchlist)
    overnight_section = None
    snapshot = []
    if watchlist:
        snapshot = await get_overnight_snapshot(watchlist)
        # Override SPY/QQQ with reliable Polygon data (yfinance is stale pre-market)
        polygon_map = {"SPY": premarket.get("spy_pct"), "QQQ": premarket.get("qqq_pct")}
        for item in snapshot:
            pct = polygon_map.get(item["symbol"])
            if pct is not None:
                item["pct_change"] = round(pct, 2)
                item["triggered"] = abs(pct) >= item["threshold"]
    logger.info(f"Morning briefing: watchlist={len(watchlist)} items, snapshot={len(snapshot)} items")

    if "overnight_news" in cache:
        news = cache["overnight_news"]
        logger.info("Morning briefing: overnight news from cache")
    else:
        news = await _get_overnight_news(snapshot or None, printed_releases=printed_releases)
        cache["overnight_news"] = news
        logger.info(f"Morning briefing: overnight news={'yes' if news else 'none'} ({len(news) if news else 0} chars)")

    if snapshot:
        overnight_section = _format_overnight_section(snapshot, news)
    elif news:
        # No watchlist/snapshot, but we have news — show it standalone
        lines = ["*OVERNIGHT*"]
        # Cap at 2 bullets — the prompt asks for ≤2 sentences; this is the safety net
        # that stops a non-compliant Perplexity essay from becoming a wall of text
        # (2026-06-08: "no catalyst" days produced 6 bullets enumerating non-events).
        sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(news) if s.strip()]
        for s in sentences[:2]:
            lines.append(f"  • _{s}_")
        overnight_section = "\n".join(lines)

    # Fix-2b: determined-from-data driver line — survives Perplexity degrading
    # (creates the OVERNIGHT section if the news/snapshot paths produced none).
    overnight_section = _append_printed_release_line(overnight_section, printed_releases)

    # Store cache for this day
    _perplexity_cache.clear()
    _perplexity_cache[today_str] = cache

    # Tiny-cap observe lane (operator-approved 2026-06-11, MNTS case): movers
    # the $500M floor excluded from auto-trading, surfaced for eyes-only.
    tinycap_observed: list[dict] = []
    try:
        import json as _json
        from agents.market_intelligence.db import get_pool as _gp
        _pool = await _gp()
        async with _pool.acquire() as conn:
            _tc = await conn.fetch("""
                SELECT DISTINCT ON ((detail::jsonb)->>'ticker') detail
                FROM mi_audit_log
                WHERE event_type = 'ep_tinycap_observed' AND created_at > current_date
                ORDER BY (detail::jsonb)->>'ticker', created_at DESC
            """)
        tinycap_observed = [_json.loads(r["detail"]) for r in _tc]
    except Exception as e:
        logger.warning(f"tinycap observe fetch failed: {e}")

    text = _format_morning_briefing(
        regime=regime,
        ep_alerts=ep_alerts,
        briefing_date=today_str,
        premarket=premarket,
        themes=themes,
        overnight_section=overnight_section,
        econ_calendar=econ_calendar,
        quality_warnings=warnings,
        earnings_calendar=earnings_calendar_text,
        ep_scan_log=ep_scan_log,
        overnight_errors=overnight_errors,
        tinycap_observed=tinycap_observed,
        theme_merges=theme_merge_rows,
    )

    _scale_note = await score_scale_notice_once("briefing")
    if _scale_note:
        text += "\n\n" + _scale_note
    success = await send_telegram_message(text, chat_id)
    if success:
        logger.info(f"Morning briefing sent for {today_str}")
    else:
        logger.error("Failed to send morning briefing")

    return text


# ── Telegram delivery ──────────────────────────────────────────────────────────

def _md_escape(s: str) -> str:
    """Escape Telegram Markdown V1 control chars (`_`, `*`) in dynamic content.

    Filed as #148, 2026-05-28: the downgrade digest's reason strings
    (e.g. `news_corpus_sparse_no_q_rev`) and `from_quality` values
    (e.g. `game_changer`) contain `_` which Markdown V1 reads as italic
    delimiters. Unbalanced `_` count → Telegram 400. send_telegram_message
    has a plain-text fallback but the cosmetic gap is visible.

    Backticks deliberately NOT escaped — code spans are useful and
    they're already escaped at template time when present.

    Re-homed off scheduler.py into briefing.py (#121, 2026-06-23): a scheduler
    shouldn't own message formatting, and this lives beside send_telegram_message
    and its Markdown-V1 sibling _strip_markdown_markers. Behavior unchanged.
    """
    if not s:
        return ""
    return s.replace("_", r"\_").replace("*", r"\*")


# Machine reason → human prose map (#143/#148 2026-05-28). Used by the
# downgrade digest so operator-facing lines read as English instead of
# `rubric_composite_11.0_below_22_label_weak`.
_DOWNGRADE_REASON_STATIC = {
    "q_rev_yoy_missing_no_prior_year_comparable": "Q-rev YoY missing (no prior-year comparable)",
    "news_corpus_sparse_no_q_rev": "news corpus sparse, no Q-rev data",
    "extraction_quality_low": "catalyst extraction confidence low",
}

_DOWNGRADE_REASON_RUBRIC_RE = re.compile(
    r"^rubric_composite_(?P<score>[\d.]+)_below_(?P<thresh>\d+)_label_(?P<label>\w+)$"
)


def _humanize_downgrade_reason(reason: str) -> str:
    """Convert machine reason code to operator-facing prose.

    Examples:
    - `rubric_composite_11.0_below_22_label_weak` → `rubric 11/39, below the 22 bar (weak)`
    - `q_rev_yoy_missing_no_prior_year_comparable` → `Q-rev YoY missing (no prior-year comparable)`
    - unrecognized → reason verbatim with underscores spaced

    Re-homed off scheduler.py (#121, 2026-06-23); behavior unchanged.
    """
    if not reason:
        return ""
    if reason in _DOWNGRADE_REASON_STATIC:
        return _DOWNGRADE_REASON_STATIC[reason]
    m = _DOWNGRADE_REASON_RUBRIC_RE.match(reason)
    if m:
        score = m.group("score").rstrip("0").rstrip(".") or m.group("score")
        return f"rubric {score}/39, below the {m.group('thresh')} bar ({m.group('label')})"
    # Fallback: replace underscores with spaces so the raw reason is at
    # least readable, even if we don't have a templated translation.
    return reason.replace("_", " ")


def _build_judge_delta_message(rows, authority_on: bool, date_str: str) -> str:
    """Pure formatter for the judge-delta digest (testable without a DB). `rows`
    are mi_ep_alerts rows (promote/demote, judge_tier non-null) already ordered
    promotes-first. The subtitle reflects whether the deltas were load-bearing AND names the
    axis: this digest is the ALERT TIER only — the judge never sets the catalyst grade.

    Re-homed off scheduler.py (#121, 2026-06-23); behavior unchanged.
    """
    from agents.market_intelligence.ep_grade_judge import format_tier_transition
    # The ARROW IS DERIVED FROM THE TWO TIERS, never from judge_direction (2026-08-27). The
    # rows are SELECTED on judge_direction — the judge's own word — but that word is raw model
    # output and routinely answers on the CATALYST-GRADE axis instead, so a ▲ next to a tier
    # that never moved is the OKTA confusion in a second surface. When the two disagree the
    # judge's word is still printed, labelled as its note.
    moves = [_judge_direction(r["judge_tier"], r["baseline_floor_tier"]) for r in rows]
    n_promote = sum(1 for m in moves if m == "promote")
    n_demote = sum(1 for m in moves if m == "demote")
    n_held = sum(1 for m in moves if m == "hold")
    subtitle = ("_ALERT TIER only — the judge does not set the catalyst grade. "
                "Load-bearing: these DROVE the paper tier + entry._" if authority_on
                else "_ALERT TIER only — the judge does not set the catalyst grade. "
                     "Shadow: drives nothing while the toggle is OFF._")
    parts = [
        f"🧑‍⚖️ *EP Judge deltas — EOD {date_str} "
        f"(▲{n_promote} raised ▼{n_demote} cut ={n_held} held)*",
        subtitle,
    ]
    # Row cap 12 × ~330 chars stays under Telegram's 4096 even on a heavy day.
    for r, move in zip(rows[:12], moves[:12]):
        arrow = {"promote": "▲", "demote": "▼", "hold": "="}.get(move, "·")
        mat = r["judge_materiality_tier"] or "n/a"
        tier_part = format_tier_transition(r["baseline_floor_tier"], r["judge_tier"])
        claimed = (r["judge_direction"] or "").strip().lower()
        note = (f"  ·  judge's note: {claimed}"
                if claimed in _TIER_MOVE_VERB and move and claimed != move else "")
        parts.append(
            f"{arrow} `{r['ticker']}` {tier_part}  "
            f"materiality={mat}  +{(r['gap_pct'] or 0):.1f}%{note}"
        )
        if r["judge_rationale"]:
            # Free-text judge rationale → escape Markdown actives (#148 class) so a
            # stray _/* in the prose doesn't break the legacy-Markdown parse.
            # Truncate at a WORD boundary with an ellipsis (operator 6/12: a hard
            # slice cut the AKTS rationale mid-word with no signal it was cut).
            rationale = r["judge_rationale"]
            if len(rationale) > 280:
                rationale = rationale[:280].rsplit(" ", 1)[0] + " …"
            parts.append(f"   _{_md_escape(rationale)}_")
    if len(rows) > 12:
        parts.append(f"…+{len(rows) - 12} more — full list: /audit judge")
    return "\n".join(parts)


def _strip_markdown_markers(text: str) -> str:
    """Strip Telegram-Markdown control chars so a parse-failure plain-text
    fallback doesn't show literal *Foo* / _bar_ / `code` to the user.

    Preserves the content INSIDE markers (drops only the markers themselves).
    Triple-backtick code blocks are kept as-is (the content inside is
    typically tabular/monospace data the user wants verbatim — we drop the
    fences but leave the body).

    #647 (2026-09-12): the body of a code span or fence is now stashed VERBATIM before
    the emphasis strip runs, and the bold/italic pairs must be word-bounded. The old
    order — drop the fences, THEN strip paired `_` across the whole message — delivered
    the catalyst-lattice revert SQL as `INSERT INTO misafeguardstate (... accountmode ...)`
    and the OKTA exit-failure JSON as `"existingqty"`: a backstop that corrupts the one
    payload the alert exists to carry. Machine text (SQL, JSON, snake_case) survives the
    fallback byte-for-byte now, whether or not the builder fenced it.

    #675 (2026-09-20): `send_telegram_message` no longer calls this directly — folding the
    `parse_mode="Markdown"` opt-in into the HTML-converting path removed its only caller inside
    the sender. Kept (not deleted) because `scripts/probes/_652_render_check.py` imports it as
    the legacy-400-fallback emulator for the rendering-safety corpus, and
    `tests/test_briefing_markdown_fallback.py` / `tests/test_647_machine_text_alerts_on_html_layer.py`
    pin its own behavior directly.
    """
    import re as _re
    keep: list[str] = []

    def _stash(body: str) -> str:
        keep.append(body)
        return f"\x00{len(keep) - 1}\x00"

    # Fenced blocks: drop the fences (+ optional lang tag and the newline after each
    # fence, matching the pre-#647 output shape), keep the body verbatim.
    text = _re.sub(r"```[a-zA-Z]*\n?(.*?)```\n?", lambda m: _stash(m.group(1)), text,
                   flags=_re.DOTALL)
    text = text.replace("```", "")          # an unpaired fence: drop the marker, keep the text
    # Inline code: drop the backticks, keep the body verbatim.
    text = _re.sub(r"`([^`\n]+)`", lambda m: _stash(m.group(1)), text)
    # Bold/italic PAIRS only, word-bounded — `snake_case_name` and `5*3` are left alone.
    text = _re.sub(r"(?<!\w)\*(?=\S)([^*\n]*?)(?<=\S)\*(?!\w)", r"\1", text)
    text = _re.sub(r"(?<!\w)_(?=\S)([^_\n]*?)(?<=\S)_(?!\w)", r"\1", text)
    return _re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], text)


class _ConvertDefault:
    """Sentinel for `send_telegram_message(parse_mode=...)` NOT being passed (#652).

    The default is a sentinel, not the string "HTML", so the sender can tell "the caller
    said nothing — convert the legacy Markdown it wrote" from "the caller built HTML and
    said so" — a truthiness check would run `md_to_html` a SECOND time over an explicit
    HTML body and turn every `<b>` into literal `&lt;b&gt;` (32 of the 44 real explicit-HTML
    bodies in the 2026-09-18 corpus would be mangled that way)."""
    __slots__ = ()

    def __repr__(self) -> str:
        return "<parse_mode not passed: convert Markdown→HTML>"


_CONVERT = _ConvertDefault()


def _chunk_plain(text: str) -> list[str]:
    """The chunker for `parse_mode=None` (plain text, no markup at all — #675, 2026-09-20).

    No tag-awareness needed: plain text carries no `<b>`/`<pre>` to keep balanced across a
    split, and `chunk_html`'s tag tracker is actively unsafe here — a bare `<ticker>`-shaped
    substring in plain prose would be read as a real opening tag and get a bogus `</ticker>`
    closer injected into what Telegram shows verbatim (verified: reusing `chunk_html` on such
    text mismatches this chunker's output). Split at the last blank line before 4000, else
    hard-cut, strip the seam — byte-for-byte the pre-#652 legacy chunker, kept under this name
    because it now serves ONLY the unconverted-plain case; the `parse_mode="Markdown"` opt-in
    it used to also serve was folded into the HTML-converting path (#675) and no longer needs a
    chunker of its own. Zero production callers pass `parse_mode=None` today (documented mode
    only)."""
    if len(text) <= 4000:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > 4000:
        split_at = remaining.rfind("\n\n", 0, 4000)
        if split_at == -1:
            split_at = 4000
        chunks.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


# Transient-failure retry for the Telegram POST (2026-11-19: a HIGH EP alert and its follow-up were
# lost to ConnectTimeout/ReadTimeout). Per chunk: 3 attempts total, backoff 2 s then 5 s. A
# ReadTimeout retry can rarely duplicate a message (Telegram may have accepted the first POST) —
# accepted: a duplicate alert beats a lost one.
_TG_RETRY_BACKOFF: tuple[float, ...] = (1.0, 3.0)
# Per-chunk wall-clock budget (first attempt -> give-up). The money path awaits this sender INLINE
# (trade-stream handler, entry_pipeline, order_manager), so a Telegram outage must not block a
# caller for ~52 s per chunk: a retry happens only if budget remains after the backoff, and each
# attempt's request timeout is min(15, remaining budget). Worst case per chunk ~= this budget.
_TG_RETRY_BUDGET_S = 20.0
_TG_REQUEST_TIMEOUT_S = 15.0
_TG_RETRY_AFTER_CAP = 10.0
_TG_TRANSIENT_ERRORS = (
    httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout,
    httpx.PoolTimeout, httpx.RemoteProtocolError,
)


def _tg_clock() -> float:
    """Patchable monotonic-clock seam so tests can fake elapsed time."""
    return time.monotonic()


async def _tg_retry_sleep(seconds: float) -> None:
    """Patchable seam so tests do not wait."""
    await asyncio.sleep(seconds)


def _tg_retry_delay(resp: "httpx.Response | None", attempt: int) -> float:
    """Backoff before retry number `attempt` (0-based); a 429's retry_after wins, capped."""
    delay = _TG_RETRY_BACKOFF[min(attempt, len(_TG_RETRY_BACKOFF) - 1)]
    if resp is not None and resp.status_code == 429:
        try:
            ra = resp.json()["parameters"]["retry_after"]
            delay = min(float(ra), _TG_RETRY_AFTER_CAP)
        except Exception:  # loud-ok: malformed/absent retry_after — keep the default backoff
            pass
    return delay


_DELIVERIES: "ContextVar[list[bool] | None]" = ContextVar("apollo_deliveries", default=None)


@contextmanager
def noting_deliveries():
    """Collects whether each message sent inside the block was accepted, for a caller that sends through a
    function which does not return it (`parabolic_digest`). Scoped to the calling task."""
    seen: list[bool] = []
    token = _DELIVERIES.set(seen)
    try:
        yield seen
    finally:
        _DELIVERIES.reset(token)


def _noted(send):
    @functools.wraps(send)
    async def _send(*args, **kwargs):
        ok = await send(*args, **kwargs)
        seen = _DELIVERIES.get()
        if seen is not None:
            seen.append(bool(ok))
        return ok
    return _send


@_noted
async def send_telegram_message(
    text: str, chat_id: int | None = None, parse_mode: "str | None" = _CONVERT,
    reply_markup: dict | None = None,
) -> bool:
    """Send a message directly via Telegram Bot API. Splits if over 4000 chars.

    THE ONE PLACE a message picks its chat (#699, 2026-10-11): paper alerts get their own group
    so paper trading adds no noise to the main chat. When NO explicit `chat_id` was passed AND
    the text starts with the paper tag (`constants.mode_prefix("paper")`) AND env
    `TELEGRAM_PAPER_CHAT_ID` is set, the message goes to that chat; if that send fails it falls
    back to the main chat (logged at WARNING, never dropped). Live-tagged and untagged system
    alerts, an explicit `chat_id`, and an unset env var all send exactly as before. Implemented
    as a single re-entry with the paper chat passed EXPLICITLY (an explicit chat never re-routes,
    so it cannot loop); the body below is otherwise unchanged. A multi-chunk message that fails
    part-way in the paper chat is re-sent from its first chunk to the main chat, so the main chat
    can repeat chunks the paper chat already showed - a duplicate is accepted over a lost alert.

    THE DEFAULT IS SAFE (#652, 2026-09-19). A caller that passes no `parse_mode` writes
    legacy Markdown as it always did, and this function converts it ONCE at the send
    boundary (`shared.telegram_format.md_to_html`) and sends it as HTML — so a bare `_`
    inside a table name, a column in revert SQL, a ticker or a verdict like `TRAIL_TIGHTEN`
    can no longer 400 the whole message. Before this, 173 of the 205 sender sites rode a
    `"Markdown"` default: `ep_delayed_residual_scan` 400'd on 11 of 14 firing days and the
    plain retry stripped the underscores out of the SQL it existed to carry. On the
    2026-09-18 corpus of 732 real bodies, 266 that failed on the first send render under
    HTML and none regress the other way (docs/analysis/telegram_html_default_flip_render_check_2026-09-18.md).

    Explicit modes:
      * `parse_mode="HTML"`  — the body is ALREADY HTML (built with the shared helpers or
        converted by the caller). Passed through untouched; never converted twice.
      * `parse_mode="Markdown"` — CONVERTED, same as passing nothing (#675, 2026-09-20). This
        used to be the opt-in for raw legacy Markdown, chunked and backstopped by the pre-#652
        legacy path; by 2026-09-19 every production caller of it had migrated to the default
        (scheduler._backup_health_check_job's three sends were the last, one of them a LIVE 400
        — `"pg_dump is current"` carries a bare `_` outside any backtick span), leaving it a
        documented opt-in nobody used. Folding it into the converting path removes that dead
        branch (`_chunk_legacy` is gone) without changing behavior for any real caller.
      * `parse_mode=None` — plain text, NOT converted: no parse_mode key on the payload at all.

    A long HTML message is split by `chunk_html`, which closes every open tag at the seam
    and reopens it in the next chunk, so a code block or bold span crossing 4000 chars
    renders in both messages instead of failing both. On a 400 the message still lands as
    plain text (markup stripped for the active mode) and a `telegram_markdown_fallback`
    audit row records Telegram's error and the mode — for the default path the row says
    `mode=HTML(default)`, so a converter defect is distinguishable from a hand-built body.

    reply_markup (added for the 🔭 theme-synthesis one-tap-promote buttons, operator
    2026-08-17: "is it possible make this even easier like with one-click") — a plain
    JSON-serializable dict, e.g. {"inline_keyboard": [[{"text": ..., "callback_data":
    ...}]]}. This function talks to the raw Bot HTTP API (not the python-telegram-bot
    Application), so it takes the dict shape directly and JSON-serializes it into the
    payload itself — reply_markup is documented as a JSON-serialized object string,
    the one form the Bot API accepts under every request encoding (a bare nested dict
    only works for a pure application/json body). Default None -> no 'reply_markup'
    key at all, so every pre-existing caller's payload is byte-identical to before
    this param existed. Attached to exactly ONE chunk — the LAST — when a long
    message splits; earlier chunks never carry it (never duplicated)."""
    paper_chat = paper_chat_id_for(text, chat_id)
    if paper_chat is not None:
        if await send_telegram_message(text, paper_chat, parse_mode, reply_markup):
            return True
        logger.warning(
            f"Telegram paper chat {paper_chat} send failed — falling back to the main chat "
            f"(#699): {text[:80]!r}")
    import json as _json
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not chat_id:
        allowed = os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "")
        ids = [x.strip() for x in allowed.split(",") if x.strip()]
        if not ids:
            logger.error("No TELEGRAM_ALLOWED_USER_IDS configured for briefing delivery")
            return False
        chat_id = int(ids[0])

    if not bot_token:
        logger.error("TELEGRAM_BOT_TOKEN not set")
        return False

    # Resolve the mode ONCE. The sentinel converts; so does the explicit "Markdown" opt-in
    # (#675) — only an explicit "HTML" is passed through as already-HTML.
    converted = parse_mode is _CONVERT or parse_mode == "Markdown"
    mode: str | None = "HTML" if converted else parse_mode
    if converted:
        text = md_to_html(text)
    mode_label = f"{mode}(default)" if converted else str(mode)

    # Split into chunks if over Telegram's 4096-char limit — tag-aware for HTML so a seam
    # never leaves an open <pre>/<b> in one half and its closer in the other; plain text
    # (mode=None) has no markup to keep balanced, so it uses the tag-blind splitter.
    chunks: list[str] = chunk_html(text) if mode == "HTML" else _chunk_plain(text)

    def _to_plain(chunk: str) -> str:
        # Plain-text fallback strips the active mode's markup so users don't see
        # literal <b> tags all over the message. Caught 2026-05-25: 400 ("Can't
        # find end of entity") fell back to plain text without stripping the markers.
        if mode == "HTML":
            # Strip tags, then unescape ALL entities (html.unescape covers &quot;,
            # numeric refs, etc — the manual 3-entity replace missed those). The shared
            # `to_plain` is the ONE backstop every direct-bot sender retries with (#121).
            return to_plain(chunk)
        return chunk

    async def _post(client: httpx.AsyncClient, chunk: str, formatted: bool,
                     markup: dict | None, timeout: "httpx.Timeout | None" = None) -> httpx.Response:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": chunk if formatted else _to_plain(chunk),
            "disable_web_page_preview": True,
        }
        if formatted and mode:
            payload["parse_mode"] = mode
        if markup:
            payload["reply_markup"] = _json.dumps(markup)
        extra = {"timeout": timeout} if timeout is not None else {}
        return await client.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage", json=payload, **extra
        )

    max_attempts = len(_TG_RETRY_BACKOFF) + 1
    attempts_used = 0                    # highest attempt count any chunk needed (for the failed row)

    def _budget_left(started: float, attempt: int, resp: "httpx.Response | None") -> bool:
        """True when a retry is still affordable: budget remains AFTER the backoff."""
        return (_tg_clock() - started) + _tg_retry_delay(resp, attempt) < _TG_RETRY_BUDGET_S

    async def _post_retry(client: httpx.AsyncClient, chunk: str, formatted: bool,
                          markup: dict | None) -> httpx.Response:
        """_post with per-chunk retry on transient network errors and 429/5xx. Returns the
        response of the attempt that got through (any status, so the 400 -> plain-text path is
        unchanged); re-raises the last transport error once attempts are exhausted."""
        nonlocal attempts_used
        last_err = ""
        started = _tg_clock()
        for attempt in range(max_attempts):
            req_timeout = max(0.1, min(_TG_REQUEST_TIMEOUT_S,
                                       _TG_RETRY_BUDGET_S - (_tg_clock() - started)))
            attempts_used = max(attempts_used, attempt + 1)
            last_resp: httpx.Response | None = None
            try:
                r = await _post(client, chunk, formatted, markup,
                                timeout=httpx.Timeout(req_timeout) if attempt else None)
            except _TG_TRANSIENT_ERRORS as e:
                if attempt == max_attempts - 1 or not _budget_left(started, attempt, None):
                    raise
                last_err = type(e).__name__
            else:
                if not (r.status_code == 429 or 500 <= r.status_code < 600):
                    if attempt:
                        try:
                            await log_audit_event(
                                "telegram_send_retried",
                                f"Telegram send landed after {attempt + 1} attempts",
                                f"attempts={attempt + 1} | error={last_err} | chat={chat_id}",
                            )
                        except Exception:  # loud-ok: the send itself succeeded; audit is best-effort
                            logger.warning("telegram_send_retried audit write failed")
                    return r
                if attempt == max_attempts - 1 or not _budget_left(started, attempt, r):
                    return r             # caller's raise_for_status reports the final status
                last_err = f"HTTP{r.status_code}"
                last_resp = r
            delay = _tg_retry_delay(last_resp, attempt)
            logger.warning(f"Telegram send transient failure ({last_err}) chat={chat_id} — "
                           f"retry {attempt + 1}/{max_attempts - 1} in {delay:.0f}s")
            await _tg_retry_sleep(delay)
        raise RuntimeError("unreachable")  # pragma: no cover

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            last_idx = len(chunks) - 1
            for idx, chunk in enumerate(chunks):
                # Only the LAST chunk carries the markup — never duplicated across a split.
                chunk_markup = reply_markup if idx == last_idx else None
                r = await _post_retry(client, chunk, formatted=True, markup=chunk_markup)
                if r.status_code == 400:
                    # Likely malformed markup — retry as plain text so the alert
                    # still lands. Parse failures otherwise vanish silently.
                    body = r.text[:500]
                    # Telegram's error names a "byte offset" for the entity opener
                    # it couldn't close. Its API entity offsets are UTF-16 units
                    # (see scripts/probes/_diag_brief_markdown.py) while the error
                    # string reads as UTF-8 bytes — and the two diverge by 2-3
                    # bytes per emoji, so on an emoji-heavy brief a single-
                    # interpretation window can miss the culprit entirely. Log the
                    # window under BOTH interpretations so the audit row always
                    # pinpoints it (2026-07-16: an evening-brief break at byte
                    # 4205 was undiagnosable from chunk[:300] alone).
                    snippet = ""
                    _m = re.search(r"byte offset (\d+)", body)
                    if _m:
                        _off = int(_m.group(1))
                        _u8 = chunk.encode("utf-8")[
                            max(0, _off - 120):_off + 80].decode(
                            "utf-8", errors="replace")
                        _u16 = chunk.encode("utf-16-le")[
                            max(0, (_off - 120) * 2):(_off + 80) * 2].decode(
                            "utf-16-le", errors="replace")
                        snippet = f"u8⟨{_u8}⟩ u16⟨{_u16}⟩"
                    logger.warning(
                        f"Telegram 400 with {mode_label} — retrying plain text. "
                        f"body={body} offset_snippet={snippet!r}"
                    )
                    r2 = await _post_retry(client, chunk, formatted=False, markup=chunk_markup)
                    if r2.status_code >= 400:
                        await log_audit_event(
                            "telegram_send_failed",
                            "Telegram send failed after plain-text retry",
                            f"md_body={body} | mode={mode_label} | attempts={attempts_used} | plain_status={r2.status_code} | plain_body={r2.text[:400]} | offset_snippet={snippet!r} | chunk={chunk[:300]}",
                        )
                        r2.raise_for_status()
                    else:
                        await log_audit_event(
                            "telegram_markdown_fallback",
                            f"{mode_label} parse failed — delivered as plain text",
                            f"md_body={body} | mode={mode_label} | offset_snippet={snippet!r} | chunk={chunk[:300]}",
                        )
                else:
                    r.raise_for_status()
        return True
    except Exception as e:
        logger.error(f"Telegram send failed: {e}")
        try:
            await log_audit_event(
                "telegram_send_failed",
                "Telegram send exception",
                f"{type(e).__name__}: {e} | attempts={attempts_used} | chat={chat_id} | first_chunk={chunks[0][:300] if chunks else ''}",
            )
        except Exception:  # loud-ok: fallback-of-the-fallback — the primary
            pass          # failure is already logger.error'd above; the audit
                          # layer may share the same outage (e.g. DB down).
        return False


async def send_telegram_photo(
    photo_bytes: bytes, caption: str = "", chat_id: int | None = None,
    filename: str = "chart.png",
) -> bool:
    """Send a PNG inline via Telegram sendPhoto. Same token/chat-id resolution as
    send_telegram_message; returns False on any failure, never raises. Used by the #343 chart-axis
    weekly digest so the operator labels a delta seeing the SAME chart the judge saw (a path alone
    is unlabelable). Caption is capped at Telegram's 1024-char sendPhoto limit."""
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not chat_id:
        ids = [x.strip() for x in os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "").split(",") if x.strip()]
        if not ids:
            logger.error("No TELEGRAM_ALLOWED_USER_IDS configured for photo delivery")
            return False
        chat_id = int(ids[0])
    if not bot_token:
        logger.error("TELEGRAM_BOT_TOKEN not set")
        return False
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendPhoto",
                data={"chat_id": str(chat_id), "caption": caption[:1024]},
                files={"photo": (filename, photo_bytes, "image/png")},
            )
            r.raise_for_status()
        return True
    except Exception as e:
        logger.error(f"Telegram photo send failed: {e}")
        return False


async def edit_telegram_message(
    chat_id: int, message_id: int, text: str, parse_mode: "str | None" = _CONVERT
) -> bool:
    """Edit an existing Telegram message in-place. Returns False if the message was deleted.

    SAME MODE CONTRACT AS `send_telegram_message` (#121, 2026-10-01): the default converts the
    caller's legacy Markdown ONCE (`md_to_html`) and edits as HTML; an explicit `"HTML"` is
    passed through as already-HTML; `None` is plain text. This is the hourly refresh of the
    pinned /hud message, whose first send (`channels/telegram._reply_with_fallback`) is HTML
    too — the two halves of one message must not flip between layers every hour. The 4096
    ceiling is applied AFTER conversion and tag-aware (`chunk_html`), so the cut can never
    land inside a `<b>`/`<code>` and 400 the edit — which this function reports as "the
    message was deleted" (`_hud_refresh_job` then forgets the pin)."""
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not bot_token:
        logger.error("TELEGRAM_BOT_TOKEN not set")
        return False
    if parse_mode is _CONVERT:
        text, mode = md_to_html(text), "HTML"
    else:
        mode = parse_mode
    body_text = chunk_html(text, 4096)[0] if mode == "HTML" else text[:4096]
    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": body_text,
        "disable_web_page_preview": True,
    }
    if mode:
        payload["parse_mode"] = mode
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                f"https://api.telegram.org/bot{bot_token}/editMessageText",
                json=payload,
            )
            # "Message is not modified" means content identical — not an error
            if r.status_code == 400 and "not modified" in r.text.lower():
                return True
            r.raise_for_status()
        return True
    except Exception as e:
        logger.error(f"Telegram edit failed (chat={chat_id} msg={message_id}): {e}")
        return False


_TIER_RANK = TIER_RANK  # SSoT: constants.TIER_RANK (ADR 0024 §3 lattice)


# ── TWO AXES, NEVER ONE LADDER (2026-08-27, OKTA alert-coherence fix) ─────────────
# An EP grade lives on two INDEPENDENT scales and the alert used to blur them:
#   • CATALYST GRADE — game_changer / strong / routine / mna. Set by the CLAUDE
#     CATALYST GRADER (_classify_catalyst_claude) plus the correctives/carve-outs. The
#     judge emits its own `grade` on this scale but it is NEVER written to the alert row
#     (update_ep_alert_judge_result writes tier/direction/rationale/materiality/fire_axes
#     only), so it never acts. Perplexity is a recorded second opinion and sets nothing.
#   • ALERT TIER — HIGH / MODERATE / none. Produced by OUR EP SCORE, then reviewed by the
#     judge, which can raise or lower it. What fires the alert and the ORB entry. HIGH is
#     already the TOP of this scale.
# "Demoted from game_changer to HIGH" is a category error, not a demotion. Every
# formatter below therefore states its axis by name, and a score→judge arrow is only
# ever drawn TIER→TIER. Nothing here changes a grade, a tier, a threshold or a
# carve-out — display only.
#
# ⚠ THE WORD "FLOOR" IS BANNED FROM EVERY OPERATOR-FACING STRING (operator 2026-08-27:
# "are you now saying there's two separate ratings here that we combined by accident?").
# It named BOTH the pre-judge alert tier AND the catalyst-grade setter, which is what
# fused two scales into one in his reading. The COLUMN stays `baseline_floor_tier` — the
# ban is on what he reads, not on the identifiers. Say "our score" for the pre-judge tier
# and "the Claude grader" / "the catalyst grader" for the grade's owner.
# tests/test_ep_alert_two_axes.py sweeps every rendered surface for the word.
_TIER_MOVE_VERB = {"promote": "promoted", "hold": "held", "demote": "demoted"}


def _judge_direction(score_tier, base_tier) -> "str | None":
    """DERIVED tier movement — promote / hold / demote of the authoritative tier vs OUR SCORE's
    tier (None if either is unknown), computed from TIER_RANK. This is the FACTUAL axis move.

    ⚠ NOT the same thing as the judge's OWN `direction_vs_floor` (`ep["judge_direction"]`, the
    `dir=` field of the ep_grade_decision audit row). That one is raw model output:
    _normalize_verdict validates it for ENUM MEMBERSHIP ONLY, never for agreement with
    tier-vs-floor_tier, and the model routinely answers it on the CATALYST-GRADE axis instead
    (OKTA 2026-08-27: dir=demote while floor=HIGH and judge=HIGH — nothing moved).
    ep_grade_judge.format_tier_transition's docstring records the same contract. When the two
    disagree, THIS function is what acted and the judge's own word is the opinion —
    format_grade_outcome_lines renders that disagreement explicitly."""
    a, b = _TIER_RANK.get(score_tier), _TIER_RANK.get(base_tier)
    if a is None or b is None:
        return None
    return "promote" if a > b else ("demote" if a < b else "hold")


def _judge_authoritative(ep: dict) -> bool:
    """The judge's tier is load-bearing for this alert (grade_engine_authority='judge'). Extracted
    from three briefing helpers that shared the bare predicate (#338-F). NOT the same as the
    compound scheduler check (judge AND HIGH) or agent.py's truthy-existence check — those stay."""
    return ep.get("grade_engine_authority") == "judge"


def format_tier_verdict(ep: dict) -> str:
    """The ALERT-TIER axis and NOTHING else: 'HIGH (held)' · 'MODERATE→HIGH (promoted)' ·
    'HIGH→MODERATE (demoted)'. An arrow is drawn ONLY when the tier really moved, and both
    sides of it are always tiers — so a catalyst grade can never be rendered as one end of a
    tier transition. Past tense on purpose: it reports what happened, not a recommendation."""
    tier = ep.get("score_tier") or "n/a"
    base = ep.get("baseline_floor_tier")   # column name; NEVER the operator-facing word
    d = _judge_direction(tier, base)
    if d is None:
        return str(tier)
    if d == "hold":
        return f"{tier} (held)"
    return f"{base}→{tier} ({_TIER_MOVE_VERB[d]})"


def resolve_headline_grade(ep: dict) -> tuple:
    """(emoji, label) for the alert's ticker line. RESOLVES TO THE JUDGE when the judge is
    load-bearing (grade_engine_authority='judge') — so a judge-promoted HIGH never headlines a
    contradicted catalyst grade (LZB: grade 'routine' under a judge HIGH). When our score keeps
    authority (or the judge returned no verdict) → the Claude catalyst grade, as before.

    2026-08-27: BOTH branches now NAME their axis ('alert tier HIGH (held)' / 'Strong catalyst').
    The slot used to hold a bare 'HIGH' on one alert and a bare 'Game Changer' on the next —
    two different scales in the same position, which is what let the OKTA prose read as though
    game_changer and HIGH were rungs of one ladder."""
    if _judge_authoritative(ep):
        return (TIER_EMOJI.get(ep.get("score_tier", ""), ""),
                f"Judge: alert tier {format_tier_verdict(ep)}")
    cq = format_catalyst_grade(ep.get("catalyst_quality"))
    label = f"{cq[0].upper()}{cq[1:]} catalyst" if cq else ""
    return CATALYST_EMOJI.get(ep.get("catalyst_quality", ""), ""), label


def format_alert_tier_clause(ep: dict, *, bold: bool = True) -> str:
    """THE single renderer for the ALERT-TIER axis + WHO SET IT — shared by the EP alert,
    /why and /setup (2026-08-27).

    'alert tier HIGH (our score said HIGH; the judge held it)'.

    Those three surfaces each derived this inline and worded it their own way, which is
    exactly how the banned word survived in three places after the first pass. One renderer
    is also what makes "an arrow never joins a tier to a grade" an invariant rather than
    three places that happen to agree today.

    The tier is ONE of the two ratings: HIGH / MODERATE / none, produced by our EP score and
    then reviewed by the judge, which can raise or lower it. The catalyst grade is the OTHER
    rating and NEVER appears in this clause. `bold=False` for the plain-text /why and /setup
    bodies. Reads `grade_engine_authority` — the stored enum still says 'floor'; only the
    words change here (display only)."""
    tier = ep.get("score_tier") or "n/a"
    auth = ep.get("grade_engine_authority") or "floor"   # stored enum, never rendered raw
    t = f"*{tier}*" if bold else str(tier)
    if auth == "judge":
        base = ep.get("baseline_floor_tier")
        d = _judge_direction(tier, base)
        if d:
            return f"alert tier {t} (our score said {base}; the judge {_TIER_MOVE_VERB[d]} it)"
        return f"alert tier {t} (set by the judge)"
    if auth == "fallback":
        return f"alert tier {t} (our score — the judge returned no verdict)"
    return f"alert tier {t} (our score — the judge did not review it)"


def _reason_clause(reason: "str | None") -> str:
    """#602 — render the judge's one-line why as a trailing clause, or nothing.

    Model text: escaped for Markdown (an unescaped `_` or `*` breaks Telegram italics and
    returns a 400 — the `game_changer` class at :331) and clipped so one verbose verdict
    cannot push the alert past Telegram's limit. Empty/missing → "", so every pre-#602 row
    and every fail-open verdict renders exactly as it did before."""
    r = (reason or "").strip()
    if not r:
        return ""
    r = _md_escape(r.rstrip(".")[:160])
    return f" — {r}"


def format_grade_outcome_lines(ep: dict) -> list[str]:
    """The alert's ACTED / DID-NOT-ACT block — the fix for the OKTA 2026-08-27 alert, whose
    header said 'hold', whose prose said 'Demoted from gamechanger', and whose footer said the
    floor was still game_changer.

    Line 1 (always) states, per axis, what actually drove the alert. Line 2+ (only when there is
    something to say) name each recorded-but-inert thing and WHY it was inert. Every item is
    DERIVED from recorded values — a keep-event dict the detector threads from the branch that
    fired, and a comparison of the judge's self-reported direction/grade against the real
    outcome. No item is a hardcoded claim about what happened, so a mechanism that did not fire
    cannot be described as though it had.

    This is also the structural answer to prose we do not control: the judge's rationale is
    model text and will keep saying "demoted" whenever it reasons that way. Line 1 is printed
    ABOVE that rationale in every alert, so the operator reads the outcome before the argument,
    and line 2 names the disagreement when the model's own direction contradicts the tier.

    2026-08-27 correction (operator): the judge's catalyst read used to print in the inert
    block as "advisory only". That was WRONG — the judge weighs the catalyst to reach the tier
    it sets, so its read ACTS through the tier; the only thing it never does is relabel
    `catalyst_quality`. It now prints as an acted line stating the read, the decision, and (via
    the rationale printed below) the reason. See `docs/analysis/judge_authority_2026-08-27.md`."""
    cq = format_catalyst_grade(ep.get("catalyst_quality"), default="n/a")

    # ONE line per rating, each naming who set it. The judge's own catalyst read rides the
    # CATALYST line (it is a read of that axis) rather than taking a sentence of its own —
    # operator 2026-08-27: "crystal clear on all this without adding overall bulk".
    # ONE VOICE PER LINE (operator 2026-08-27: "I want clarity, clear separation and not
    # confusion"). Every party that read this catalyst gets its own labelled line saying what
    # IT said, and the decision gets the last line. Nothing is repeated between lines, and no
    # line mixes two voices — the previous form packed grader + judge + limit-of-authority
    # into one sentence, which is what read as confusion.
    lines = [f"📊 Grader: *{cq}*"]

    pplx_line = format_grade_provenance(ep)
    if pplx_line:
        lines.append(pplx_line)

    jg = format_catalyst_grade(ep.get("judge_grade")) if _judge_authoritative(ep) else None
    if jg:
        # #602 — the judge's own ONE-LINE why, when it gave one. Model text, so it is escaped
        # and clipped; absence just drops the clause (pre-#602 alerts have no reason stored).
        jnote = "disagrees with the grader" if jg != cq else "agrees with the grader"
        lines.append(f"⚖️ Judge: *{jg}* ({jnote})"
                     f"{_reason_clause(ep.get('judge_grade_reason'))}")

    _tier_clause = format_alert_tier_clause(ep)
    lines.append(f"✅ Decision: {_tier_clause}"
                 f"{_reason_clause(ep.get('judge_tier_reason')) if _judge_authoritative(ep) else ''}")

    inert: list[str] = []

    # (a) The catalyst grader's own safety net did not apply — name the mechanism and its
    # reason. EVERY clause is read off the record the detector's decision branch wrote, so the
    # label can only appear when that branch actually ran, only ONE of the three keep-events can
    # be named, and the counterfactual (`effect`) is whatever THAT branch knew: the carve-out and
    # the YoY recovery both averted a cut to routine, while the extraction-failure branch never
    # reached a verdict and must not be rendered as though it had.
    kept = ep.get("floor_grade_kept")
    if isinstance(kept, dict) and kept.get("by"):
        why = (kept.get("why") or "").strip()
        # `grade` is the grade AS PRESERVED at that moment. The unconditional #533 final resolve
        # runs afterwards, so crediting the keep-event with the alert's FINAL catalyst_quality
        # would attribute a value it never set — the same subject/object time-skew as the bug
        # being fixed. When they differ, say both; when they agree, name no value at all (the
        # ⚖️ Acted line one row above already carries the acting grade).
        at_keep = format_catalyst_grade(kept.get("grade"))
        outcome = ("left the catalyst grade unchanged" if not at_keep or at_keep == cq else
                   f"left the catalyst grade at *{at_keep}*, which the catalyst-tier corrective "
                   f"then re-resolved to *{cq}*")
        inert.append(
            f"the catalyst grader's {_md_escape(str(kept.get('gate') or 'safety net'))} "
            f"{_md_escape(str(kept.get('effect') or 'did not apply'))} — "
            f"{_md_escape(str(kept['by']))} {outcome}"
            + (f" ({_md_escape(why)})" if why else "")
        )

    if _judge_authoritative(ep):
        # The judge's SELF-REPORTED direction vs what its tier verdict actually did.
        # `direction_vs_floor` is specified TIER vs TIER (`_RUBRIC`'s closing line), so a
        # disagreement is the model contradicting itself in one field — NOT a second axis.
        # Suppressed when the catalyst line above already prints a differing judge read,
        # which explains the wording without a second note (OKTA: `demote` + tier held).
        tier = ep.get("score_tier")
        derived = _judge_direction(tier, ep.get("baseline_floor_tier"))
        claimed = (ep.get("judge_direction") or "").strip().lower() or None
        if not (jg and jg != cq) and claimed in _TIER_MOVE_VERB and derived and claimed != derived:
            moved = (f"held at {tier}" if derived == "hold"
                     else f"{_TIER_MOVE_VERB[derived]} the tier to {tier}")
            inert.append(
                f"the judge's own direction field says *{claimed}* while the tier it set "
                f"{moved} — that field compares tiers, so the two disagree; the tier is what acted"
            )

    if inert:
        lines.append("↩️ Recorded, did NOT act:")
        lines.extend(f"   • {item}" for item in inert)
    return lines


def format_grade_provenance(ep: dict) -> str:
    """Perplexity's independent second-opinion catalyst read, and WHAT IT DID.

    ⚠ NAME IS HISTORICAL. This was the alert's provenance FOOTER (catalyst grade · Perplexity ·
    judge legs). Since 2026-08-27 it renders exactly one thing — the `🔎 Perplexity:` voice line
    — and it is called from `format_grade_outcome_lines`, NOT appended to the alert body. There
    is no provenance footer any more; do not go looking for one.

    ⚠ 2026-08-27: this line said "second opinion, sets nothing". That was wrong in exactly the
    way the judge's "advisory only" was wrong, one line above it — Perplexity has TWO live
    effects. (1) When its grade MATCHES the Claude grader's, `confidence_multiplier` becomes
    1.2 and multiplies straight into the EP score (`ep_detector._score_ep`'s regime_multiplier
    argument) — 61 of 147 alerts carried that boost in the 60 days to 2026-08-27. (2) When its
    ANSWER TEXT hedges ("couldn't find", "no recent news"), the catalyst grade is cut a notch
    and the boost cancelled — 10 times since 2026-05-05, most recently NESR 2026-08-10. It is
    not a judge input, but "sets nothing" was never true. Replaces the old confidence-multiplier 'Claude + Perplexity
    agree' line, which went STALE when a catalyst was downgraded AFTER the agreement boost was set
    (LZB 6/17: printed 'agree' on routine-vs-strong). Returns "" when there is no second opinion.

    2026-08-27 (operator: "crystal clear … without adding overall bulk"): the catalyst-grade and
    judge legs were REMOVED from this line. Both ratings, and who sets each, are stated once by
    `format_grade_outcome_lines` directly above; repeating them here was the bulk, and two
    independently-worded copies of "who sets what" is how the wrong claim survived in three
    places the first time. Perplexity is the only leg this line uniquely carries."""
    pplx = format_catalyst_grade(ep.get("gemini_validation"))
    if not pplx:
        return ""
    # ⚠ 2026-08-28, caught by verify-live on the SOLS alert. This used to read the boost:
    # >1.2 meant "agreeing lifted the score", and 1.0 under agreement could only mean the
    # hedge-downgrade had cancelled it — so it printed "boost cancelled — its own text found
    # no news". #233 retired the boost the day before, which pinned confidence_multiplier at
    # 1.0 for EVERY row, and that branch then asserted a hedge on every agreement. SOLS
    # printed "its own text found no news" about a read that had found the news and graded it
    # strong. A dead distinction cannot be allowed to keep speaking: with no boost left there
    # is nothing to report but the read itself.
    if ep.get("gemini_validation") == ep.get("catalyst_quality"):
        note = "agrees with the grader"
    else:
        note = "differs from the grader"
    return f"🔎 Perplexity: *{pplx}* — {note}"


def resolve_why_text(ep: dict) -> str:
    """#329-trace: the alert's italic "why" leads with the JUDGE's OWN rationale when the judge is
    authoritative — it was showing the GRADER's analysis (claude_analysis) under an authoritative
    judge, the same coherence gap #319 fixed for the headline. When our score keeps authority (or
    the judge rendered no rationale) → the grader's analysis, as before."""
    if _judge_authoritative(ep):
        jr = (ep.get("judge_rationale") or "").strip()
        if jr:
            return jr
    return ep.get("claude_analysis") or ""


def resolve_why_attribution(ep: dict) -> str:
    """The label the alert prints in front of resolve_why_text — mirrors its branch EXACTLY.

    2026-08-27: the italic used to be unattributed prose. When it is the JUDGE's rationale it
    is an ARGUMENT, not the outcome (OKTA: "Demoted from gamechanger…" under a tier that held
    at HIGH and a catalyst grade that stayed game_changer). We cannot control model wording, so
    the label plus the ⚖️ Acted line printed above it are what keep the outcome unambiguous:
    the reader is told this is reasoning, and has already been told what acted."""
    if _judge_authoritative(ep) and (ep.get("judge_rationale") or "").strip():
        return "Judge's reasoning: "
    return ""


def format_judge_trace_suffix(ep: dict) -> str:
    """#329-trace: the judge's DIVERGENCE signals folded onto the fire line (NOT a new block) —
    materiality tier + whether a DIRECT primary source backed the grade. These are the at-a-glance
    "does this rating align with expectation?" cues alongside the lit fire axes. Empty string when
    neither is present (byte-identical to the pre-change fire line)."""
    bits = []
    mat = ep.get("judge_materiality_tier")
    if mat:
        bits.append(f"materiality {mat}")
    if ep.get("has_direct_source"):
        bits.append("direct-source present")
    return (" · " + " · ".join(bits)) if bits else ""


async def send_ep_alert(ep: dict, chat_id: int | None = None, *,
                        order_note: str | None = None) -> bool:
    """Send an immediate EP alert to Telegram. `order_note` is printed under the header (the ORB-window-closed
    line). Returns whether Telegram accepted the alert."""
    tier_e = TIER_EMOJI.get(ep.get("score_tier", ""), "")
    cat_e = CATALYST_EMOJI.get(ep.get("catalyst_quality", ""), "")
    gem = " ✓Pplx" if ep.get("gemini_validation") == ep.get("catalyst_quality") else ""

    # Sanitize before truncation — disclaimer detection works on full text;
    # truncating first risks cutting before a signal phrase (#130).
    catalyst_text = ep.get("catalyst", "See news") or "See news"
    catalyst_text = re.sub(r"gapped (?:up |down )?[\d.]+%", "gapped up", catalyst_text)
    catalyst_text = _sanitize_perplexity_filler(catalyst_text)
    catalyst_text = _truncate_sentence(catalyst_text, 300)

    # #317 (A) — catalyst-display coherence on the load-bearing alert. ep["catalyst"] is the
    # Perplexity DISCOVERY narrative (news_summary), a different text from claude_analysis (the
    # judge's grounded rationale shown in italics above). When the grade rests on a DIRECT source
    # (SEC filing / press wire → has_direct_source), the grounded catalyst IS the italic, and the
    # discovery line is redundant — and sometimes CONTRADICTS the grade (SWBI 6/18: "positioning/
    # flow move, no clean catalyst" while the judge graded HIGH on the 8-K). Suppress it then.
    # Keep it when there is NO direct source (it's the only catalyst info) or when claude_analysis
    # is empty (never leave the alert with zero catalyst).
    _analysis_stripped = (ep.get("claude_analysis") or "").strip()
    _judge_grounded = bool(ep.get("has_direct_source")) and bool(_analysis_stripped)
    catalyst_block = "" if _judge_grounded else f"Catalyst: {catalyst_text}\n\n"
    if _judge_grounded:
        # #405 fold / #317-verify (2026-07-07): the suppression is DISPLAY-only and has_direct_source
        # is never persisted, so it was un-verifiable post-hoc. Emit an audit row → the next
        # direct-source HIGH verifies the suppress from the log (closes #317's verifiability gap).
        # Observability only — a DB failure here MUST NEVER break the alert (mirror the convergence guard).
        try:
            await log_audit_event(
                "ep_catalyst_suppressed",
                summary=f"{ep.get('ticker')} catalyst discovery line suppressed (grounded direct-source grade)",
                detail=(f"ticker={ep.get('ticker')} tier={ep.get('score_tier')} "
                        f"cat_len={len(ep.get('catalyst') or '')} "
                        f"analysis_len={len(_analysis_stripped)}"))
        except Exception as _se:
            logger.warning("ep_catalyst_suppressed audit emit failed (non-fatal): %s", _se)

    # North Star C1 (2026-05-30): surface catalyst TYPE — the "fire" (Pradeep
    # hierarchy: theme > policy > shortage > operational). ADVISORY — does not
    # gate; complements the magnitude grade (catalyst_quality) above.
    _ct = ep.get("catalyst_type")
    ct_line = f"{_catalyst_type_mark(_ct)} Type: *{_ct.replace('_', ' ').title()}*\n" if _ct else ""

    # Fire axes — JUDGE-owned since #249 (2026-06-10; the #200 theme-gated
    # advisory line retired with it — the judge weighs the theme axis in the
    # grade itself): the holistic judge's verdict names which axes lit
    # (catalyst/theme/narrative). Absent key = judge fail-open (no verdict) →
    # no line; empty list = judge saw no fire.
    # #329-trace (display-only): fold the judge's divergence signals (materiality + direct-source)
    # onto the fire line so the operator can eyeball "does this rating align?" without a new block.
    _trace_suffix = format_judge_trace_suffix(ep)
    fire_line = ""
    _axes = ep.get("fire_axes")
    if _axes:
        fire_line = f"🔥 Fire (judge): {', '.join(_axes)}{_trace_suffix}\n"
    elif _axes is not None:
        fire_line = f"🔥 Fire (judge): *⚠️ none seen* — no axis lit{_trace_suffix}\n"

    # The italic "why" leads with the judge's own rationale when authoritative (see resolve_why_text),
    # ATTRIBUTED (2026-08-27) so model prose reads as an argument rather than as the outcome.
    _why_text = resolve_why_text(ep)
    _why_label = resolve_why_attribution(ep)

    # ⚖️ ACTED / ↩️ DID-NOT-ACT — printed ABOVE the italic on purpose: the operator reads the
    # derived outcome before any model prose. See format_grade_outcome_lines.
    _outcome_block = "\n".join(format_grade_outcome_lines(ep)) + "\n"

    head_e, head_label = resolve_headline_grade(ep)
    _rv_str, _rv_pm = _resolve_ep_rvol(ep)  # pm_rvol pre-market — same SSoT as the brief/HUD line
    text = (
        f"*EP ALERT {tier_e}*\n\n"
        + (f"{order_note}\n\n" if order_note else "")
        + f"*{ep['ticker']}* {head_e} {head_label}\n"
        f"{ct_line}"
        f"Gap: *{ep['gap_pct']:.1f}%* | {'pm RVOL' if _rv_pm else 'RVOL'}: *{_rv_str}*"
        + (f" (intensity *{ep['projected_vol_multiple']:.0f}x*)" if ep.get('projected_vol_multiple') else "")
        + f" | Score: *{shown_score_text(ep)}*{grade_mark(ep)}{_regime_boost_tag(ep)}\n"
        + fire_line
        + _outcome_block + "\n"
        f"_{_why_label}{_why_text}_\n\n"
        # Catalyst line: shown unless the grade rests on a direct source (#317 — then the italic
        # claude_analysis above already carries the grounded catalyst; the discovery line is
        # suppressed to avoid the contradiction/redundancy).
        + catalyst_block
    )

    # Rubric snapshot (2026-05-19 Phase 5): if we have a structured-metrics
    # extraction + rubric score, append a readable summary so the operator
    # sees the methodology assessment alongside the alert. Theme membership
    # (Pradeep #1 catalyst type) surfaced separately as metadata.
    try:
        from agents.market_intelligence.catalyst_metrics_extractor import (
            lookup_cached_metrics,
        )
        from agents.market_intelligence.catalyst_rubric_runtime import (
            score_ep_with_rubric, format_rubric_for_telegram,
            get_theme_membership, format_theme_for_telegram,
        )
        from agents.market_intelligence.collector import et_today as _et_today
        _today = ep.get("alert_date") or _et_today()
        if isinstance(_today, str):
            from datetime import datetime as _dt
            _today = _dt.fromisoformat(_today).date()
        _extracted = await lookup_cached_metrics(ep["ticker"], _today)
        if _extracted:
            _rubric_text = format_rubric_for_telegram(ep["ticker"], _extracted, _today)
            if _rubric_text:
                text += "\n\n" + _rubric_text
            else:
                # Metrics WERE extracted but the rubric couldn't score: its anchor revenue axis
                # needs a prior-year comparable, and the LLM got the quarter but not the YoY
                # (JBL/LZB 6/17 — q_revenue_usd.yoy_pct is None). Surface WHY rather than silently
                # dropping the block. (The deterministic-yfinance-YoY fix is grade-affecting → #149.)
                text += "\n\n🧪 Rubric: not scored (no prior-year revenue comparable extracted)"
        # Theme membership — surface for EVERY EP alert (independent of rubric)
        try:
            _theme = await get_theme_membership(ep["ticker"])
            if _theme:
                # In a tracked engine cohort — the strongest, unambiguous case.
                text += "\n" + format_theme_for_telegram(_theme)
            elif _axes and any(a in ("theme", "narrative") for a in _axes):
                # BLIND-SPOT case (operator 6/18): the judge lit the theme/narrative axis but the
                # ticker is in NO tracked engine cluster (JBL 6/17: judge-inferred AI-infra theme,
                # in_active_theme=False). This is NOT "no theme" — it's "a theme our engine isn't
                # tracking." Pradeep ranks theme as the #1 catalyst, so a COVERAGE blind spot here
                # is materially worse than a true standalone and must be called out as such, not
                # hidden behind a bare "Theme: —". Verify whether a real cohort exists (#325).
                text += (
                    "\nTheme: ⚠️ none tracked — possible BLIND SPOT "
                    "(judge inferred a theme/narrative but the engine has no cohort — verify; #325)"
                )
            elif _axes is not None:
                # STANDS-ALONE case (operator 6/18): the judge DID render a verdict and lit no
                # theme/narrative axis (empty list, or another axis only like catalyst — SWBI).
                # Combined with no engine cohort, the stock is genuinely on its own — a single-name
                # move. Explicitly distinguished from the blind-spot case above so the operator
                # never confuses "we missed the theme" with "there is no theme."
                text += "\nTheme: — none (stock stands alone — no engine cohort, judge lit no theme)"
            else:
                # JUDGE-SILENT case: _axes is None = judge fail-open (no verdict). We only know the
                # engine tracks no cohort; we CANNOT claim "stands alone" because the judge never
                # weighed in. Report the honest unknown rather than overclaiming either way.
                text += "\nTheme: — none tracked (engine has no cohort; judge rendered no verdict)"
        except Exception as _te:
            logger.debug(f"Theme membership lookup failed (non-critical): {_te}")
    except Exception as _e:
        logger.debug(f"Rubric snapshot in EP alert failed (non-critical): {_e}")

    # ── #498 TQS Stage 1 + vol-profile Slice 1 — TAPE/VOL lines + 20-day sparklines
    # (TELEMETRY display only; docs/design/tape_quality_score.md +
    # docs/analysis/volume_profile_alert_context_2026-07-27.md). Reads ONLY the display-only
    # ep['tape_quality'] / ep['vol_profile'] annotations the post-scan shadow attached in
    # run_ep_scan (no recompute, no DB read here) — absent key (annotator failed / older
    # row) → no line. `unknown`/<50-bars renders "unseasoned", never "clean". When BOTH
    # sparklines exist they render as 4-char-labeled rows (`NTR `/`VOL `) that column-align
    # per session — the pair IS the deliverable (the QBTS read is a divergence between the
    # two series); a lone NTR spark keeps the legacy unlabeled render. Guarded like the
    # rubric/theme sections above: any failure renders the alert WITHOUT these lines —
    # never breaks the alert.
    try:
        from agents.market_intelligence.tape_quality import format_tape_line
        from agents.market_intelligence.vol_profile import format_vol_line
        _tqs = ep.get("tape_quality")
        _vp = ep.get("vol_profile")
        if _tqs:
            _tape_line = format_tape_line(_tqs)
            if _tape_line:
                text += "\n" + _tape_line
        if _vp:
            _vol_line = format_vol_line(_vp)
            if _vol_line:
                text += "\n" + _vol_line
        _ntr_spark = _tqs.get("sparkline") if _tqs else None
        _vol_spark = _vp.get("sparkline") if _vp else None
        if _ntr_spark and _vol_spark:
            text += f"\n`NTR {_ntr_spark}`\n`VOL {_vol_spark}`"
        elif _ntr_spark:
            text += f"\n`{_ntr_spark}`"
        elif _vol_spark:
            text += f"\n`VOL {_vol_spark}`"
    except Exception as _tqe:
        logger.debug(f"Tape/vol context lines in EP alert failed (non-critical): {_tqe}")

    # #647: the alert goes out on the HTML layer, converted ONCE at the send boundary. The
    # italic "why" is model prose — 73% of the last 60 days' rationales carry a `_`
    # (game_changer …) — and under legacy Markdown an odd count 400'd the send (IONQ 09-08,
    # HOOD 09-03) while an even count silently toggled italics mid-word. md_to_html leaves an
    # intra-word `_` literal and consumes the `\_` that format_grade_outcome_lines' _md_escape
    # emits, so the ⚖️ Acted block reads as written. Content unchanged — delivery only.
    from shared.telegram_format import md_to_html
    _scale_note = await score_scale_notice_once("alert")
    if _scale_note:
        text += "\n\n" + _scale_note
    delivered = await send_telegram_message(md_to_html(text), chat_id, parse_mode="HTML")

    # Post to Twitter/X
    try:
        from agents.market_intelligence.twitter import post_ep_tweet
        await post_ep_tweet(ep)
    except Exception as e:
        logger.warning(f"EP tweet failed (non-critical): {e}")
    return bool(delivered)


async def premarket_gap_risk_scan() -> int:
    """ADR 0023 Card 5 — 9:00 ET pre-market gap-risk heads-up (telemetry, READ-ONLY).

    For each OPEN position, if the pre-market price is already BELOW its live stop, the
    stop will likely fill WORSE than intended at the open (an overnight gap-THROUGH, the
    SYRE −4.57R / DELL −1.43R class — the stop fires, it's just a market gap). This
    Telegrams a heads-up BEFORE the open so the operator can decide. It changes NOTHING —
    no order action, the stop stands (exit discipline = THE LINE). Per-account (dual-account
    #66): iterates active modes, labels each alert with the owning account. Returns the count
    of at-risk positions alerted."""
    from agents.market_intelligence.constants import active_account_modes, mode_prefix
    from agents.market_intelligence.collector import get_premarket_prices
    pool = await get_pool()
    alerted = 0
    for mode in active_account_modes():
        async with pool.acquire() as conn:
            opens = await conn.fetch("""
                SELECT ticker, entry_price, stop_price, remaining_shares, hold_days
                FROM mi_live_trades
                WHERE status = 'filled' AND remaining_shares > 0
                  AND account_mode = $1 AND stop_price IS NOT NULL
            """, mode)
        if not opens:
            continue
        prices = await get_premarket_prices([o["ticker"] for o in opens])
        for o in opens:
            px, stop = prices.get(o["ticker"]), o["stop_price"]
            if px is None or stop is None or px >= stop:
                continue  # no quote, or holding above the stop → no gap-through risk
            under = (stop - px) / stop * 100
            entry = o["entry_price"]
            from_entry = f", {((px - entry) / entry * 100):+.1f}% vs entry" if entry else ""
            await send_telegram_message(
                f"{mode_prefix(mode)}⚠️ *Gap-risk:* `{o['ticker']}` pre-market "
                f"${px:.2f} is BELOW stop ${stop:.2f} ({under:.1f}% under{from_entry}) — "
                f"may gap THROUGH the stop at the open ({o['hold_days']}d hold). "
                f"Heads-up only; the stop stands."
            )
            try:
                await log_audit_event(
                    "premarket_gap_risk",
                    summary=f"{o['ticker']} pre-market ${px:.2f} < stop ${stop:.2f} ({mode})",
                    detail=f"ticker={o['ticker']} mode={mode} premarket={px:.4f} "
                           f"stop={stop:.4f} under_pct={under:.2f} hold_days={o['hold_days']}",
                )
            except Exception as _e:  # loud-ok: audit is telemetry-of-telemetry; the Telegram above already fired
                logger.warning("premarket_gap_risk audit emit failed (non-fatal): %s", _e)
            alerted += 1
    return alerted
