"""
Market Intelligence Agent — FastAPI service on port 8006.

Handles:
- On-demand queries: "any EPs today?", "what's the market regime?", "top RS stocks?"
- POST /briefing/trigger — manually send morning briefing
- POST /data/refresh — manually run nightly data pull
- Scheduled jobs: nightly RS/regime, pre-market EP scan, morning briefing
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from datetime import date, datetime
from typing import Any

import anthropic
from shared.llm_client import make_async_anthropic
from fastapi import BackgroundTasks, Depends
from shared.env_flags import env_is_true

# Suppress httpx INFO logs — they include full URLs with API keys
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
from pydantic import BaseModel

from agents.base import BaseAgent, verify_internal_secret
from agents.market_intelligence.db import (
    initialize_schema,
    get_today_ep_alerts,
    get_rs_leaders,
    get_latest_regime,
    get_ma_pullbacks,
    get_rs_for_tickers,
    get_ticker_extension_data,
    bulk_track_stocks,
    seed_theme,
    upsert_ticker_override,
    get_ticker_overrides,
    get_rs_history,
    get_theme_history,
    get_prior_theme_scores,
    add_theme_exclusion,
    remove_theme_exclusion,
    list_theme_exclusions,
    assign_ticker_to_theme,
    add_parabolic_exclusion,
    remove_parabolic_exclusion,
    list_parabolic_exclusions,
    get_audit_log,
    get_ticker_sector,
    upsert_ticker_sectors_batch,
    get_sector_rs_rank,
    get_ep_history,
    get_ep_scan_log_history,
    get_ep_scan_log,
    get_pool,
    restore_recently_retired_themes,
    get_ep_outcomes,
    add_journal_entry,
    get_journal_entries,
    get_paper_trade_stats,
    get_active_cooldowns,
    bypass_cooldown,
    log_audit_event,
    get_correlation_clusters,
)
from agents.market_intelligence.briefing import send_morning_briefing, send_evening_briefing, send_telegram_message
from agents.market_intelligence.collector import et_today, search_news_perplexity
from agents.market_intelligence.ep_detector import run_ep_scan, MIN_GAP_PCT, MIN_PREV_CLOSE, MIN_PREMARKET_SHARES, MAX_EXTENSION_PCT, EP_COOLDOWN_DAYS
from agents.market_intelligence.rs_engine import run_rs_engine, score_single_ticker
from agents.market_intelligence.regime import run_regime_engine, get_current_regime
from agents.market_intelligence.trading_calendar import get_market_status
from agents.market_intelligence.ep_rubric import (
    acting_ep_bar, annotate_acting_bar, attach_shown_score, grade_mark, old_scale_mark,
    score_with_marks, shown_score,
)
from agents.market_intelligence.theme_engine import (
    run_theme_engine, get_today_themes, PerplexityUnavailableError,
)
from agents.market_intelligence.scheduler import (
    start_scheduler, stop_scheduler, check_missed_jobs, NIGHTLY_SWEEP_FAILED_LIKE,
)
from shared.models import AgentName, AgentRequest, AgentResponse

logger = logging.getLogger(__name__)

from shared.llm_models import MARKET_AGENT_MODEL
from shared.output_ceilings import max_tokens_for
from shared.llm_response import first_text

# Common short words that match the ticker regex but are never tickers.
# Shared across all three ticker-extraction call sites in execute_task.
_PREPOSITION_SKIP: frozenset[str] = frozenset({
    "OF", "IN", "AT", "ON", "BY", "TO", "AS", "AN", "OR",
    "MY", "ME", "IT", "IS", "IF", "BE", "DO", "SO", "UP",
    "AM", "US", "WE", "NO", "GO", "HI",
})


class TeachRequest(BaseModel):
    tickers: list[str] = []
    theme_name: str = ""
    theme_thesis: str = ""
    observation: str = ""


class ExtensionRequest(BaseModel):
    tickers: list[str]


class UpdateStockInfoRequest(BaseModel):
    ticker: str
    description: str
    notes: str = ""


class TweetRequest(BaseModel):
    text: str


class ScreenerRequest(BaseModel):
    min_rs: float = 60.0
    min_eps_yoy_pct: float | None = None
    min_rev_yoy_pct: float | None = None
    require_acceleration: bool = False
    require_sales_confirms: bool = False
    theme_stage: str | None = None
    max_results: int = 20


# Dispatch keys that exist only for a button's callback and are never a command anyone types — kept
# OUT of the "Available:" list the Unknown-command reply prints, because that reply reaches the
# orchestrator's LLM (its `call_market_agent` tool forwards free text here) and would advertise them
# (#312 review, 2026-11-07: `/ladder_press` is the ladder breach page's Demote / No action; the press
# itself is additionally gated by the page's own token, so advertising it would move nothing — but a
# key that cannot be used by anyone reading the list has no business on it).
_INTERNAL_ONLY_COMMANDS = frozenset({"/ladder_press"})


async def _refuse_unless_typed(request: AgentRequest, command: str, does: str) -> str | None:
    """THE ORIGIN GATE for a command that touches live trade state (#312 round 4, his ruling 2026-11-07: close
    `/resume`, `/partialnow` and `/timestop` to the chat route; keep `/pause`). -> None when the request came by
    his TYPED command — the CommandHandler in `channels/telegram.py::_dispatch_market_slash` is the ONLY path
    that stamps `context.origin = "operator_command"`; the orchestrator's `call_market_agent` tool always
    overwrites the origin to `"chat_tool"`, so the LLM cannot forge it. Anything else — the chat route, a caller
    with no origin — gets the plain refusal text back (nothing has moved) and ONE `operator_command_refused`
    audit row naming the command, the origin that arrived and who asked. `does` is the verb for the answer
    ("lift the real-money trading halt"). The same predicate `/strategy`'s writers sit behind
    (`strategies/telegram.py::handle_strategy_action`). Gate ONLY the action: a usage reply is not one."""
    import json as _json
    from agents.market_intelligence.audit_events import OPERATOR_COMMAND_REFUSED
    from shared.models import ORIGIN_OPERATOR_COMMAND, is_operator_command, request_origin
    origin = request_origin(request.context)
    if is_operator_command(origin):
        return None
    await log_audit_event(
        OPERATOR_COMMAND_REFUSED,
        f"{command} refused — not his typed command (origin {origin or 'missing'}); nothing changed",
        detail=_json.dumps({"command": command, "task": request.task[:200], "origin": origin,
                            "user_id": request.user_id, "required_origin": ORIGIN_OPERATOR_COMMAND}),
    )
    logger.warning(f"{command} refused: origin={origin!r} (user {request.user_id}, task {request.task[:80]!r})")
    return (f"Not done — this needs your typed {command} command. The chat assistant cannot {does}; "
            f"nothing was changed.")


def _normalize_slash_cmd(token: str) -> str:
    """Normalize a raw slash-command token to its canonical dispatch key.

    Strips an @botname suffix and any non-[a-z0-9_] chars (zero-width spaces,
    paste artifacts), then re-prefixes "/". Dispatch keys are "/" +
    lowercase-alnum, with a few legit `_detail` drill-down callbacks
    (/eps_detail, /themes_detail, /trades_detail) — so the UNDERSCORE must be
    kept. Fixes the 2026-06-04 "/syncnow -> Unknown command" (an invisible char
    made the parsed cmd != the dict key) AND the 2026-06-06 "/eps_detail ->
    Unknown command: /epsdetail" — the prior `[^a-z0-9]+` stripped the
    underscore, making all three inline-keyboard detail buttons unreachable.
    """
    import re
    return "/" + re.sub(r"[^a-z0-9_]+", "", (token or "").split("@")[0].lower())


def _render_promote_result(res: dict, query_label: str) -> str:
    """Status -> Telegram-text rendering for a `theme_engine.promote_candidate_by_name`
    result — shared by the typed `/promotetheme <name>` command AND the one-tap button
    (`/promotetheme_id <hash>`, operator 2026-08-17) so the two surfaces can never render
    the SAME status differently. `query_label` is what the operator sees echoed back in
    the not_found/ambiguous edge messages — the typed text for the command path, the
    already-resolved candidate name for the button path (that branch shouldn't fire on
    the button path in practice, since the button always resolves an EXACT name that was
    just read from the same table, but it must still render sanely if it ever does)."""
    st = res["status"]
    if st == "not_found":
        avail = res.get("available") or []
        more = ("\n\nAvailable candidates (last 7d):\n" + "\n".join(f"  • {n}" for n in avail)
                if avail else "\n\n(No emerging-theme candidates in the last 7 days.)")
        return f"No candidate matches `{query_label}`.{more}"
    if st == "ambiguous":
        ms = "\n".join(f"  • {n}" for n in res["matches"])
        return (f"`{query_label}` is ambiguous — {len(res['matches'])} matches:\n{ms}\n\n"
                f"Use the full name.")
    if st == "too_few":
        return f"*{res['name']}* has only {res['n_members']} member(s) — need ≥3. Not promoted."
    if st == "noop":
        return f"*{res['name']}* is already a live theme — left intact (nothing to do)."
    tk = " ".join(res["tickers"])
    rename = (f"\n(canonicalized from \"{res['orig_name']}\" — its ticker-set already matched a "
              f"live theme's name)" if res.get("canonicalized") else "")
    from agents.market_intelligence.theme_engine import render_prune_warning
    try:
        warn = render_prune_warning(res.get("rs_warnings") or [])
    except Exception:  # loud-ok: advisory text only; the confirm still renders
        warn = ""
    warn = f"\n\n{warn}" if warn else ""
    return (f"✅ Promoted *{res['name']}* to a live theme ({res['n_members']} members).\n`{tk}`{rename}\n\n"
            f"It now flows through the normal theme lifecycle — re-discovered daily while the cohort "
            f"co-moves, ages out if it dissolves.{warn}")


# ── Operator ground-truth command parsing (#254) ────────────────────────────────
# Pure, DB-free parsers so the arg-handling is unit-testable in isolation. Both share
# the leading "TICKER [YYYY-MM-DD]" shape; positional after that.
_GT_VERDICTS = frozenset({"agree", "toohigh", "toolow", "notep"})
_GT_GRADES = frozenset({"game_changer", "strong", "routine", "mna", "none", "not_ep"})
# A review verdict implies a root-cause ONLY when unambiguous; over/under-grade causes
# are genuinely multi-valued (don't fabricate a specific tag — leave NULL for a later
# refine pass / Phase-2 nudge). The literal verdict column carries the directional signal.
_GT_VERDICT_ROOT_CAUSE = {"agree": "judge_correct"}


def _gt_strip_cmd_tokens(text: str) -> list[str]:
    """Drop a leading slash-command token; return the remaining whitespace tokens."""
    toks = (text or "").strip().split()
    if toks and toks[0].startswith("/"):
        toks = toks[1:]
    return toks


def _gt_take_ticker_date(toks: list[str]) -> "tuple[str, str | None, list[str]] | None":
    """Consume TICKER [YYYY-MM-DD] off the front. Returns (ticker, date_str|None, rest)
    or None if no valid ticker leads."""
    import re  # agent.py convention: function-local imports (no module-level `re`)
    if not toks:
        return None
    ticker = toks[0].upper()
    if not re.match(r"^[A-Z]{1,5}$", ticker):
        return None
    rest = toks[1:]
    event_date = None
    if rest and re.match(r"^\d{4}-\d{2}-\d{2}$", rest[0]):
        event_date = rest[0]
        rest = rest[1:]
    return ticker, event_date, rest


def _parse_review_args(text: str) -> "dict | None":
    """`/review TICKER [YYYY-MM-DD] <agree|toohigh|toolow|notep> [note...]`
    → {ticker, event_date, verdict, note} or None if unparseable."""
    head = _gt_take_ticker_date(_gt_strip_cmd_tokens(text))
    if head is None:
        return None
    ticker, event_date, rest = head
    if not rest:
        return None
    verdict = rest[0].lower()
    if verdict not in _GT_VERDICTS:
        return None
    note = " ".join(rest[1:]).strip() or None
    return {"ticker": ticker, "event_date": event_date, "verdict": verdict, "note": note}


def _parse_spotted_args(text: str) -> "dict | None":
    """`/spotted TICKER [YYYY-MM-DD] <grade> <narrative...>` (the FSLR-injection path)
    → {ticker, event_date, grade, narrative, source} or None if unparseable.
    source = 'tweet:@handle' if the narrative names an @handle, else 'operator'."""
    head = _gt_take_ticker_date(_gt_strip_cmd_tokens(text))
    if head is None:
        return None
    ticker, event_date, rest = head
    if not rest:
        return None
    grade = rest[0].lower()
    if grade not in _GT_GRADES:
        return None
    narrative = " ".join(rest[1:]).strip() or None
    source = "operator"
    if narrative:
        handle = next((w.rstrip(".,;:!?)") for w in narrative.split()
                       if w.startswith("@") and len(w.rstrip(".,;:!?)")) > 1), None)
        if handle:
            source = f"tweet:{handle}"
    return {"ticker": ticker, "event_date": event_date, "grade": grade,
            "narrative": narrative, "source": source}


async def _send_plain_with_keyboard(text: str, keyboard: list[list[dict]]) -> bool:
    """One Bot API POST with an inline keyboard, PLAIN text (no parse_mode). Dynamic content
    (skip-reasons, catalyst prose, prev_5d) routinely unbalances Telegram Markdown and 400s;
    plain text + emoji/indent carries the structure. Shared by /setup and /why — deduped from
    a byte-identical per-handler closure (#178, the observability-command merge)."""
    import os as _os, httpx as _httpx
    bot_token = _os.environ.get("TELEGRAM_BOT_TOKEN")
    allowed = _os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "")
    ids = [x.strip() for x in allowed.split(",") if x.strip()]
    if not bot_token or not ids:
        return False
    payload = {
        "chat_id": int(ids[0]),
        "text": text,
        "disable_web_page_preview": True,
        "reply_markup": {"inline_keyboard": keyboard},
    }
    try:
        async with _httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json=payload,
            )
            r.raise_for_status()
        return True
    except Exception as e:
        logger.warning(f"plain send-with-keyboard failed: {e}")
        return False


def _cap_summary(s, n: int = 110) -> str:
    """Word-boundary cap so a long catalyst never truncates mid-word in the /setup timeline."""
    s = (s or "").strip()
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip() + "…"


def _collapse_flag_runs(events: list[dict]) -> list[dict]:
    """The continuation-flag detector logs a state most days a base persists — a run of them is
    ONE base evolving, not N events, and it otherwise drowns the /setup timeline (WULF: 10 near-
    identical rows). Collapse each maximal run of consecutive FLAG events (events are date-DESC)
    into a single dated line: span + count + the distinct states seen. Non-FLAG events pass through."""
    from itertools import groupby
    out: list[dict] = []
    for is_flag, grp in groupby(events, key=lambda e: e.get("source") == "FLAG"):
        run = list(grp)
        if not is_flag or len(run) == 1:   # non-FLAG runs + lone flags pass through unchanged
            out.extend(run)
            continue
        latest, earliest = run[0], run[-1]   # date-DESC: [0] newest, [-1] oldest
        seen: list[str] = []
        for e in run:
            # #146: `db.get_ticker_setup_timeline` stamps a licensed TRIGGERED day with its own `state` ("TRIGGERED
            # (from TIGHTENING)") - the breakout is usually adjacent to the base's other days, so without it the run
            # collapses the path away. Every other day is its stage, the first word of the summary.
            w = e.get("state") or (e.get("summary") or "").split(" ")[0]
            if w and w not in seen:
                seen.append(w)
        out.append({
            "date": latest["date"], "source": "FLAG",
            "summary": (f"base watched {earliest['date']}→{latest['date']} "
                        f"({len(run)} states: {'/'.join(seen)})"),
        })
    return out


_SETUP_TAG = {
    "TRADE-LIVE": "💰 LIVE", "TRADE-PAPER": "📝 PAPER", "FLAG": "🏁 FLAG", "EP-MAGNA": "🎯 EP",
    "9M-INTRADAY": "⚡ 9M", "9M-SUGAR": "🍬 SUGAR", "PARABOLIC": "📈 PARA", "THEME": "🎨 THEME",
    "WATCHLIST": "📋 WATCH", "BREAKOUT": "🚀 BREAKOUT",
}


def _setup_date(d) -> "date | None":
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    try:
        return date.fromisoformat(str(d)[:10])
    except ValueError:
        return None


def _setup_span(dates: list) -> str:
    """'MM-DD' / 'MM-DD→MM-DD'; the year is added only when THIS line's dates cross a year boundary."""
    ds = sorted(d for d in (_setup_date(x) for x in dates) if d)
    if not ds:
        return "?"
    cross = ds[0].year != ds[-1].year
    f = (lambda d: d.isoformat()) if cross else (lambda d: d.strftime("%m-%d"))
    return f(ds[0]) if ds[0] == ds[-1] else f"{f(ds[0])}→{f(ds[-1])}"


def _setup_dates_list(dates: list, keep: int = 6) -> str:
    ds = sorted({d for d in (_setup_date(x) for x in dates) if d})
    cross = bool(ds) and ds[0].year != ds[-1].year
    f = (lambda d: d.isoformat()) if cross else (lambda d: d.strftime("%m-%d"))
    shown = [f(d) for d in ds[-keep:]]
    more = f" (+{len(ds) - keep} earlier)" if len(ds) > keep else ""
    return ", ".join(shown) + more


_UNFILLED_TRADE_RE = re.compile(r"status=(skipped|cancelled|rejected)")
_BREAKOUT_LIST_RE = re.compile(r"on the breakout list #(\d+)(?:, grade ([A-Z][+-]?))?(?: · level \$([\d.]+))?")
_REASON_CODE_RE = re.compile(r"\b([a-z]+:[a-z_]+)\b")
_THEME_RE = re.compile(r'^"(.*)" \((.*?)\)(?: — span (\S+)→(\S+))?$')


def _plain_reason(msg: str) -> str:
    """'setup:stop_too_wide: ...' → 'stop too wide for risk budget' (plain words; unknown code kept as-is)."""
    m = _REASON_CODE_RE.search(msg or "")
    if not m:
        return "no reason given"
    code = m.group(1)
    try:
        from agents.market_intelligence.broker.skip_reasons import _HUMAN_LABELS
        label = _HUMAN_LABELS.get(code)
    except Exception as _e:
        logger.warning(f"/setup reason label lookup failed for {code}: {_e}")
        label = None
    if label:
        return label[0].lower() + label[1:]
    return code.split(":", 1)[1].replace("_", " ")


def _condense_breakout(rows: list[dict]) -> list[str]:
    out: list[str] = []
    lst, orig, abstain, other = [], [], [], {}
    for e in rows:
        s = e.get("summary") or ""
        m = _BREAKOUT_LIST_RE.match(s)
        if m:
            lst.append((_setup_date(e["date"]), int(m.group(1)), m.group(2) or "", m.group(3)))
        elif s.startswith("original would buy"):
            orig.append(e["date"])
        elif s.startswith("entry abstain"):
            abstain.append(e)
        else:
            other.setdefault(s.split(":", 1)[0], []).append(e)
    lst = [x for x in lst if x[0]]
    if lst:
        lst.sort(key=lambda x: x[0])
        last = lst[-1]
        best = min(lst, key=lambda x: (x[1], -x[0].toordinal()))
        g = lambda x: f"#{x[1]}" + (f" {x[2]}" if x[2] else "")
        n = len(lst)
        parts = [f"on the list {_setup_span([x[0] for x in lst])} ({n} day{'s' if n != 1 else ''})"]
        if n > 1:
            parts.append(f"now {g(last)}")
            parts.append(f"best {g(best)} ({_setup_span([best[0]])})")
        else:
            parts.append(g(last))
        lv = [x[3] for x in lst if x[3]]
        if lv:
            parts.append(f"level ${lv[0]}" + (f"→${lv[-1]}" if len(lv) > 1 and lv[0] != lv[-1] else ""))
        out.append("  " + " · ".join(parts))
    if orig:
        out.append("  original list only would buy: " + _setup_dates_list(orig))
    by_reason: dict[str, list] = {}
    for e in abstain:
        by_reason.setdefault(_plain_reason(e.get("summary") or ""), []).append(e["date"])
    for reason, ds in by_reason.items():
        out.append(f"  entry refused {len(ds)}× — {reason} ({_setup_span(ds)})")
    for kind, evs in other.items():
        latest = max(evs, key=lambda e: str(e["date"]))
        out.append(f"  {kind} {len(evs)}× ({_setup_span([e['date'] for e in evs])}) · "
                   f"latest: {_cap_summary(latest.get('summary'), 90)}")
    return out


def _condense_themes(rows: list[dict]) -> list[str]:
    by_name: dict[str, list[tuple]] = {}
    for e in rows:
        m = _THEME_RE.match(e.get("summary") or "")
        last = _setup_date(e["date"])
        if not m:
            by_name.setdefault(_cap_summary(e.get("summary"), 60), []).append((last, last, ""))
            continue
        first = _setup_date(m.group(3)) if m.group(3) else last
        by_name.setdefault(m.group(1), []).append((first or last, last, m.group(2)))
    items = []
    for name, spans in by_name.items():
        spans.sort(key=lambda x: x[1])   # by LAST date: the final arrow is the current stage
        seq: list[str] = []
        for _f, _l, st in spans:
            if st and (not seq or seq[-1] != st):
                seq.append(st)
        lo, hi = min(s[0] for s in spans), max(s[1] for s in spans)
        items.append((hi, f"  {name}: {'→'.join(seq)} ({_setup_span([lo, hi])})" if seq
                      else f"  {name} ({_setup_span([lo, hi])})"))
    return [t for _d, t in sorted(items, key=lambda x: x[0], reverse=True)]


def _condense_setup_timeline(events: list[dict]) -> list[str]:
    """The /setup timeline, grouped by source instead of one block per date (operator 12-02: "the info
    is good, but any way to condense it"). Pure — no DB. `events` = raw get_ticker_setup_timeline rows.
    Trades are NEVER merged (money rows stay one line each); sections are ordered newest-activity-first."""
    by_src: dict[str, list[dict]] = {}
    for e in events:
        by_src.setdefault(e["source"], []).append(e)

    def newest(rows):
        return max((_setup_date(r["date"]) or date.min) for r in rows)

    lines: list[str] = []
    skip_dates: set = set()
    for src in ("TRADE-LIVE", "TRADE-PAPER"):
        # A trade that never filled (skipped / cancelled / rejected) is not a position: same-reason rows
        # group into one line. Filled trades stay one line each.
        groups: dict[str, list] = {}
        rows_out: list[tuple] = []
        for e in sorted(by_src.get(src, []), key=lambda r: str(r["date"]), reverse=True):
            s = e.get("summary") or ""
            m = _UNFILLED_TRADE_RE.search(s)
            if m:
                strat = s.split(" · ", 1)[0] if not s.startswith("status=") else ""
                key = " · ".join(x for x in (strat, m.group(1), s[m.end():].lstrip(" ·")) if x)
                groups.setdefault(key, []).append(e["date"])
                skip_dates.add(_setup_date(e["date"]))
                continue
            rows_out.append((_setup_date(e["date"]) or date.min,
                             f"{_SETUP_TAG[src]} {_setup_span([e['date']])} · {_cap_summary(s, 160)}"))
        for key, ds in groups.items():
            n = len(ds)
            rows_out.append((max((_setup_date(x) or date.min) for x in ds),
                             f"{_SETUP_TAG[src]} {_cap_summary(key, 140)} {n}× ({_setup_span(ds)})" if n > 1
                             else f"{_SETUP_TAG[src]} {_setup_span(ds)} · {_cap_summary(key, 160)}"))
        lines.extend(t for _d, t in sorted(rows_out, key=lambda x: x[0], reverse=True))
    if lines:
        lines.insert(0, "")
    sections: list[tuple[date, list[str]]] = []
    # An entry abstain and the skipped trade row it wrote are the same fact: show it once (the trade row).
    brk = [e for e in by_src.get("BREAKOUT", [])
           if not ((e.get("summary") or "").startswith("entry abstain") and _setup_date(e["date"]) in skip_dates)]
    if brk:
        sections.append((newest(brk), [_SETUP_TAG["BREAKOUT"]] + _condense_breakout(brk)))
    th = by_src.get("THEME", [])
    if th:
        sections.append((newest(th), [_SETUP_TAG["THEME"]] + _condense_themes(th)))
    fl = by_src.get("FLAG", [])
    if fl:
        fl_sorted = sorted(fl, key=lambda r: str(r["date"]))
        w = lambda r: r.get("state") or (r.get("summary") or "").split(" ")[0]
        trig = [r["date"] for r in fl_sorted if w(r).startswith("TRIGGERED")]
        txt = (f"{_SETUP_TAG['FLAG']} base on watch {len(fl)} day{'s' if len(fl) != 1 else ''} ({_setup_span([r['date'] for r in fl])}), "
               f"last {w(fl_sorted[-1])}" + (f" · triggered {_setup_dates_list(trig, 3)}" if trig else ""))
        sections.append((newest(fl), [txt]))
    compact: list[tuple[date, str]] = []
    for src in ("EP-MAGNA", "9M-INTRADAY", "9M-SUGAR", "PARABOLIC", "WATCHLIST"):
        rows = by_src.get(src, [])
        if not rows:
            continue
        latest = max(rows, key=lambda r: str(r["date"]))
        if src == "EP-MAGNA":     # real alerts: the latest summary stays visible
            sections.append((newest(rows), [f"{_SETUP_TAG[src]} {_setup_dates_list([r['date'] for r in rows])}"
                                            f" · latest: {_cap_summary(latest['summary'])}"]))
        elif len(rows) == 1:
            sections.append((newest(rows), [f"{_SETUP_TAG[src]} {_setup_span([latest['date']])}"
                                            f" · {_cap_summary(latest['summary'])}"]))
        else:
            compact.append((newest(rows), f"{_SETUP_TAG[src]} {_setup_dates_list([r['date'] for r in rows])}"))
    known = {"TRADE-LIVE", "TRADE-PAPER", "BREAKOUT", "THEME", "FLAG",
             "EP-MAGNA", "9M-INTRADAY", "9M-SUGAR", "PARABOLIC", "WATCHLIST"}
    for src, rows in by_src.items():          # a source db.py adds later must not vanish from the default view
        if src in known or not rows:
            continue
        latest = max(rows, key=lambda r: str(r["date"]))
        sections.append((newest(rows), [f"{_SETUP_TAG.get(src, src)} {_setup_dates_list([r['date'] for r in rows])}"
                                        f" · latest: {_cap_summary(latest.get('summary'))}"]))
    if compact:
        sections.append((max(d for d, _ in compact), [" · ".join(t for _d, t in sorted(compact, reverse=True))]))
    for _d, block in sorted(sections, key=lambda x: x[0], reverse=True):
        lines.append("")
        lines.extend(block)
    return lines


_EP_DROP_CLASSES = [
    (re.compile(r"universe_below_gap_floor|gap.*(floor|<)", re.I), "gap under floor"),
    (re.compile(r"^score -?\d"), "score under bar"),
    (re.compile(r"outside top-\d+"), "outside top-20"),
    (re.compile(r"cooldown", re.I), "EP cooldown"),
    (re.compile(r"already scored", re.I), "already scored today"),
    (re.compile(r"already up \d+%", re.I), "already extended"),
    (re.compile(r"volume|rvol", re.I), "volume too low"),
    (re.compile(r"universe_", re.I), "outside universe floors"),
]
_EP_EX_RE = re.compile(r"(\d+(?:\.\d+)?%\s*<\s*\d+(?:\.\d+)?%|score -?\d+(?:\.\d+)? < (?:bar )?\d+(?:\.\d+)?)")


def _condense_ep_scan(scan_rows: list[dict], scored_text) -> list[str]:
    """EP-scan outcomes as ONE drops line (count by reason class, latest example) + scored rows listed."""
    drops: dict[str, list] = {}
    scored: list[str] = []
    for r in scan_rows:
        sd = _setup_date(r["scan_date"])
        fr = r.get("filter_reason")
        if fr:
            cls = next((lab for rx, lab in _EP_DROP_CLASSES if rx.search(fr)), "other")
            drops.setdefault(cls, []).append((sd, fr))
            continue
        scored.append(f"  {_setup_span([sd])} · {scored_text(r)}")
    out: list[str] = []
    if drops:
        n = sum(len(v) for v in drops.values())
        parts = []
        for cls, v in sorted(drops.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            v.sort(key=lambda x: x[0] or date.min)
            ex = _EP_EX_RE.search(v[-1][1])
            tail = f" (latest {_setup_span([v[-1][0]])}{', ' + ex.group(1) if ex else ''})" if len(v) > 1 or ex \
                else f" ({_setup_span([v[-1][0]])})"
            parts.append(f"{cls} ×{len(v)}{tail}")
        out.append(f"🎯 EP scan: dropped {n}× — " + " · ".join(parts))
    out.extend(scored)
    return out


# Corpus source stamps, as `build_grounded_text` writes them into the grade corpus
# (primary-first: SEC filing → Benzinga wires → web synthesis). Reading them back gives
# the operator "what news we read" in one line without dumping the corpus at him.
_CORPUS_SRC_RE = re.compile(
    r"\[(SEC [0-9A-Za-z\-]+)[^\]]*\]|\[(Benzinga) (\d{4}-\d{2}-\d{2})\]|\[(Web summary)\]")


def _corpus_sources(grounded_head: "str | None") -> list[str]:
    """Human list of the source classes present in the stored corpus prefix, e.g.
    ['SEC 8-K', 'Benzinga x2 (2026-08-21)', 'web summary']. Empty when there is no
    corpus — which is itself the answer ('graded with no news corpus')."""
    if not grounded_head:
        return []
    sec: list[str] = []
    benz_dates: list[str] = []
    web = False
    for m in _CORPUS_SRC_RE.finditer(grounded_head):
        if m.group(1):
            if m.group(1) not in sec:
                sec.append(m.group(1))
        elif m.group(2):
            benz_dates.append(m.group(3))
        elif m.group(4):
            web = True
    out = list(sec)
    if benz_dates:
        newest = max(benz_dates)
        out.append(f"Benzinga x{len(benz_dates)} ({newest})" if len(benz_dates) > 1
                   else f"Benzinga ({newest})")
    if web:
        out.append("web summary")
    return out


# The catalyst STRENGTH ladder, strongest first. The LLM grader emits the first three;
# the deterministic methodology rubric emits all four (`weak` is one step below routine —
# a level the grader has no word for, but the same ordinal axis). `mna` is the one label
# NOT on this ladder: it is a deal CLASS, not a strength, so no agree/disagree verdict is
# claimable against it and both labels are shown side by side instead.
_GRADE_LADDER = ("game_changer", "strong", "routine", "weak")

# Legacy label aliases seen on old rows (catalyst_rubric_runtime._LABEL_EMOJI carries
# `routine_correct` for pre-2026-05-20 raw_json). Normalised before comparing so an old
# cached extraction reads as a real agreement rather than falling into the
# not-comparable branch.
_GRADE_LABEL_ALIASES = {"routine_correct": "routine"}


def _grade_agreement(rubric_label: str, grader_label: str) -> str:
    """One plain-words line: does the deterministic methodology rubric BACK the grade the
    system acted on? DISPLAY ONLY — states the comparison, changes neither side."""
    _rl = _GRADE_LABEL_ALIASES.get(rubric_label, rubric_label)
    _gl = _GRADE_LABEL_ALIASES.get(grader_label, grader_label)
    if _rl not in _GRADE_LADDER or _gl not in _GRADE_LADDER:
        # `mna` is the expected case (a deal CLASS, not a strength); name whichever label
        # actually fell off the ladder so a future unknown label never prints a wrong reason.
        _odd = _rl if _rl not in _GRADE_LADDER else _gl
        return (f"⚖️ Rubric says {rubric_label}, the grader said {grader_label} — not "
                f"comparable ('{_odd}' is not a strength level on the same ladder)")
    rubric_label, grader_label = _rl, _gl
    if rubric_label == grader_label:
        return f"⚖️ Rubric says {rubric_label} too — it AGREES with the grade"
    _steps = abs(_GRADE_LADDER.index(rubric_label) - _GRADE_LADDER.index(grader_label))
    _dir = ("weaker" if _GRADE_LADDER.index(rubric_label)
            > _GRADE_LADDER.index(grader_label) else "stronger")
    return (f"⚖️ Rubric says {rubric_label}, the grader said {grader_label} — it "
            f"DISAGREES, reading the catalyst {_steps} step{'s' if _steps > 1 else ''} "
            f"{_dir}")


def _deal_answer_line(grade: dict) -> str | None:
    """#692 — one plain-words line for the grader's M&A answer (deal_role / deal_status /
    deal_consideration / deal_counterparty on the tier-shadow row). None when unanswered or
    when no deal involves this company. The pin verdict comes from ma_filter.deal_pins_price —
    the same function the filter runs — so the line can never disagree with the filter."""
    role, status = grade.get("deal_role"), grade.get("deal_status")
    if not role or (role == "none" and status in (None, "none")):
        return None
    from agents.market_intelligence.ma_filter import DealAnswer, deal_nominates, deal_pins_price
    cons = grade.get("deal_consideration") or "unknown"
    who = (grade.get("deal_counterparty") or "").strip()
    part = {"target": "being bought", "buyer": "the buyer", "shell": "a reverse-merger shell",
            "none": "not a party"}.get(role, role)
    stage = {"signed": "signed deal", "proposed": "proposal / talks", "speculation": "speculation",
             "completed": "closed deal", "none": "no deal"}.get(status or "none", status)
    answer = DealAnswer(role, status or "none", cons)
    # 2026-10-03: a nominated TARGET is decided by the open price (ma_filter.pin_verdict); only a
    # signed shell blocks on the news alone. The row carries no price, so say which it is.
    if deal_nominates(answer):
        verdict = " → deal-nominated: the M&A filter blocks it unless the open price shows it free"
    elif deal_pins_price(answer):
        verdict = " → price pinned, the M&A filter blocks it"
    else:
        verdict = " → not a price pin, the M&A filter lets it through"
    return (f"   deal: this company is {part} — {stage}"
            + (f" with {who}" if who else "")
            + (f", paid in {cons}" if role in ("target", "shell") and cons not in ("none",) else "")
            + verdict)


def _format_catalyst_grade_block(grade: dict, analysis_cap: int = 400) -> list[str]:
    """#593 — the '/why' CATALYST GRADE section: what the system graded this name, which
    grader ACTED, why (the grader's own rationale), and what news it read.

    DISPLAY ONLY. Renders a telemetry row; changes no grade, threshold or rule. Plain
    text (no Markdown) — `/why` sends with no parse_mode because dynamic prose routinely
    unbalances Telegram markup. Returns [] for an empty/None row so the caller can
    unconditionally extend."""
    if not grade:
        return []
    llm = grade.get("live_quality_last") or grade.get("live_quality_first") or "n/a"
    lat = grade.get("shadow_tier_last") or grade.get("shadow_tier_first")
    side = (grade.get("live_side") or "llm").strip()
    acting = lat if side == "lattice" and lat else llm
    lines: list[str] = ["", f"🧠 CATALYST GRADE — {acting}"]

    # Which grader produced the acting grade, and what the other one said. Both sides are
    # always recorded, so the operator never has to infer which one acted from the date.
    # Plain words: 'llm' is the news grader, 'lattice' is the tier correction.
    _who = "the tier correction" if side == "lattice" else "the news grader"
    _rule = grade.get("rule_last") or "n/a"
    if side == "lattice":
        _second = (f"the news grader said {llm}" if lat != llm
                   else f"the news grader also said {llm}")
        lines.append(f"   set by {_who} (rule {_rule}) · {_second}")
    else:
        _second = (f"the tier correction would have said {lat}" if lat and lat != llm
                   else "the tier correction agreed")
        lines.append(f"   set by {_who} · {_second}")

    # When it was graded + whether the grade moved intraday (the pinned-grade failure).
    _t0, _t1 = grade.get("first_seen_et"), grade.get("last_seen_et")
    _bits: list[str] = []
    if _t0 is not None and _t1 is not None:
        try:
            from agents.market_intelligence.collector import _ET as _et_tz
            _s, _e = _t0.astimezone(_et_tz), _t1.astimezone(_et_tz)
            _bits.append(f"graded {_s.strftime('%H:%M')}"
                         + (f"–{_e.strftime('%H:%M')} ET" if _e != _s else " ET"))
        except Exception as _tze:
            # Display-only: a clock quirk drops the timestamp, never the section — but
            # it is logged, because a tz error here would be a real bug upstream.
            logger.debug(f"/why catalyst-grade timestamp render failed: {_tze}")
    _rc = grade.get("regrade_count") or 0
    _bits.append("grade held all day" if not _rc else f"grade changed {_rc}x intraday")
    if grade.get("live_ep_score") is not None:
        _tier = grade.get("live_tier")
        _bits.append(f"score {score_with_marks(grade, 'live_ep_score')} "
                     + (f"({_tier} — alerted)" if _tier == "HIGH"
                        else f"({_tier} — briefing only)" if _tier
                        else "(under the alert bar — no alert)"))
    else:
        _bits.append("never scored — killed by a post-grade filter")
    lines.append("   " + " · ".join(_bits))

    # THE ANSWER TO 'WHY' — the grader's own words.
    _an = (grade.get("claude_analysis") or "").strip()
    if _an:
        lines.append(f"   \"{_cap_summary(_an, analysis_cap)}\"")
    else:
        lines.append("   (no rationale recorded — graded before this was captured)")

    # WHAT IT READ.
    _srcs = _corpus_sources(grade.get("grounded_head"))
    _glen = grade.get("grounded_len")
    if _srcs:
        _tail = f" — {int(_glen):,} chars" if _glen else ""
        lines.append(f"   read: {' · '.join(_srcs)}{_tail}")
    elif _glen:
        lines.append(f"   read: news corpus, {int(_glen):,} chars (no source stamps)")
    else:
        lines.append("   read: NO news corpus — graded on headlines only")
    _ns = (grade.get("news_summary") or "").strip()
    if _ns:
        lines.append(f"   news: {_cap_summary(_ns, 240)}")

    # #692 — the grader's answer to the M&A question, in plain words, only when a deal was
    # involved. Says whether the M&A filter treats the price as pinned by it.
    _deal = _deal_answer_line(grade)
    if _deal:
        lines.append(_deal)

    # The expectedness read the grade was judged against (plain words, not axis names).
    _sched = grade.get("expct_sched") or "unknown"
    _sched_txt = {"scheduled": "on the earnings calendar",
                  "unscheduled": "not on the calendar"}.get(_sched, "calendar unknown")
    _ev = []
    _ev.append("beat language found" if grade.get("expct_beat") else "no beat language")
    _comb = grade.get("expct_combined")
    _ev.append({"forward": "forward-looking content (guidance / outlook)",
                "backward": "backward-looking content only",
                }.get(_comb, "content direction unclassified"))
    if grade.get("sector_confirm"):
        _ev.append(f"sector confirmed ({grade.get('sector_n')} peers on the board)")
    else:
        _ev.append("no sector confirmation")
    lines.append(f"   news was {_sched_txt} · " + " · ".join(_ev))
    return lines


# The scan-log row a /why score section describes (#713, shared with the short layout #716): the
# row the alert actually carried (closest stored score to the alert's), else the day's
# best-scoring one. One statement for both layouts so they cannot read different ticks.
_WHY_SCORE_ROW_SQL = """
            SELECT scan_time_et, ep_score, score_tier, score_breakdown, score_side, ep_bar,
                   catalyst_quality, gap_pct, adv, prev_close, projected_vol_multiple,
                   rel_volume, float_shares, vol_percentile
            FROM mi_ep_scan_log
            WHERE ticker = $1 AND scan_date = $2 AND ep_score IS NOT NULL
            ORDER BY (score_breakdown IS NULL),
                     CASE WHEN $3::float8 IS NOT NULL THEN ABS(ep_score - $3::float8) END
                         ASC NULLS LAST,
                     ep_score DESC, scan_time_et DESC NULLS LAST, id DESC
            LIMIT 1
        """


async def _why_score_row(conn, ticker: str, target_date, alert_score=None):
    return await conn.fetchrow(
        _WHY_SCORE_ROW_SQL, ticker, target_date,
        float(alert_score) if alert_score is not None else None)


async def _why_score_block(pool, ticker: str, target_date, alert_score=None) -> list[str]:
    """#713 — the '/why' SCORE section: how the EP score was built (each part, what the next
    tier pays, the multiplier, the rescale, the raw-point gap to the HIGH bar), plus the theme
    read for a name that got no theme points.

    DISPLAY ONLY. Picks the scan-log row the alert actually carried (closest stored score to
    `alert_score`), else the day's best-scoring row; a row scored but with no stored parts says
    so. Every failure degrades to no section, never to a broken /why. Renderer + wording:
    `ep_score_math` (pure, tested without a DB)."""
    from agents.market_intelligence.ep_score_math import _breakdown_of, score_math_lines, theme_read_lines
    async with pool.acquire() as conn:
        row = await _why_score_row(conn, ticker, target_date, alert_score)
        if not row:
            return []
        out = score_math_lines(dict(row))
        bd = _breakdown_of(row.get("score_breakdown"))
        if bd and "theme_bonus" in bd and not (bd.get("theme_bonus") or 0):
            try:
                shadow = await conn.fetchrow("""
                    SELECT listed, best_theme, best_stage, best_corr, shortlist, fit_status,
                           fit_theme, fit_stage, fit_rationale, belongs_paying, reason,
                           acting_in_theme, shortlist_bar
                    FROM mi_ep_theme_belonging_shadow
                    WHERE ticker = $1 AND scan_date = $2
                """, ticker, target_date)
                out.extend(theme_read_lines(dict(shadow) if shadow else None))
            except Exception as _tre:   # the theme read is a bonus on a bonus — never the score
                logger.debug(f"/why {ticker}: theme read failed: {_tre}")
    return out


def _why_order_placed(trade) -> bool:
    """True when an entry order for this trade was ever recorded. `entry_order_id` is written when
    `submit_entry` stores the accepted order, and it is the predicate `cancel_unfilled_entries`
    selects resting orders by. A trade the chase cap stopped, or one declined before submit, has
    none: no order existed, so there is nothing to fill and no tape check to run (#716)."""
    return bool(trade and trade.get("entry_order_id"))


async def _why_fill_diagnosis_lines(trade, ticker: str, target_date) -> list[str]:
    """The '/why' FILL DIAGNOSIS section, as lines (moved out of `_handle_why_query` unchanged
    for #716 so the short layout can reuse its verdict line). Only meaningful for a trade that
    was cancelled / rejected / skipped after an entry price was set; it fetches the minute bars
    in the order's lifetime so the operator can see what the tape did vs the limit — the "chart
    shows price went above ORB high, why didn't it fill?" class of question (TWLO 5/01).

    #716 DEFECT FIX: with no order ever placed (REGN 2026-10-30 — the chase cap stopped the entry
    before any order) the old section described a resting order that never existed and told a
    false "price moved past limit too fast" story. Now it says no order was placed.

    On an exception the lines gathered so far are returned and the failure is logged — the exact
    behaviour the inline block had."""
    diagnosis_states = ("cancelled", "rejected", "skipped")
    if not (
        trade
        and (trade.get("status") or "") in diagnosis_states
        and trade.get("entry_price")
        and trade.get("proposed_at")
    ):
        return []
    if not _why_order_placed(trade):
        return ["", "🔍 Fill diagnosis",
                "   No order was placed — there was nothing to fill."]

    lines: list[str] = []
    try:
        from agents.market_intelligence.collector import get_minute_bars, _ET
        from datetime import datetime as _dt, timedelta as _td

        limit = float(trade["entry_price"])
        stop = float(trade.get("stop_price") or 0)
        orb_h = trade.get("orb_high")
        orb_l = trade.get("orb_low")
        t0 = trade["proposed_at"].astimezone(_ET)
        # Window upper bound = order's actual lifetime. Use closed_at
        # only — `confirmed_at` is the placement timestamp (often
        # equal to proposed_at), which collapses the window to zero
        # bars. If closed_at is NULL, default to ORB cleanup at
        # 10:00 ET (the system's actual cancellation deadline).
        if trade.get("closed_at"):
            t1 = trade["closed_at"].astimezone(_ET)
        else:
            t1 = _dt.combine(target_date, _dt.min.time(), tzinfo=_ET) + _td(hours=10)
        d_str = target_date.isoformat()
        bars = await get_minute_bars(ticker, d_str, d_str)
        in_window = []
        for b in bars:
            bar_t = _dt.fromtimestamp(b["t"] / 1000, tz=_ET)
            if t0 <= bar_t <= t1:
                in_window.append((bar_t, float(b["h"]), float(b["l"])))

        lines.append("")
        lines.append("🔍 Fill diagnosis")
        ctx_bits = []
        if orb_h is not None: ctx_bits.append(f"ORB H ${float(orb_h):.2f}")
        if orb_l is not None: ctx_bits.append(f"L ${float(orb_l):.2f}")
        ctx_bits.append(f"limit ${limit:.2f}")
        if stop: ctx_bits.append(f"stop ${stop:.2f}")
        lines.append("   " + " · ".join(ctx_bits))
        lines.append(
            f"   window {t0.strftime('%H:%M:%S')}–{t1.strftime('%H:%M:%S')} "
            f"({len(in_window)} bars)"
        )

        if not in_window:
            lines.append("   ⚠️ No price data for this window — feed gap.")
        else:
            max_h = max(h for _, h, _ in in_window)
            trigger = float(orb_h) if orb_h is not None else limit
            touches_limit = [(t, h) for t, h, _ in in_window if h >= limit]
            touched_trigger = max_h >= trigger

            if not touched_trigger:
                # Price never reached the buy trigger — clean no-fire.
                lines.append(
                    f"   🟢 Price topped at ${max_h:.2f}, never reached trigger "
                    f"${trigger:.2f} — order correctly didn't fire."
                )
            elif not touches_limit:
                # Trigger fired but price stayed below limit — rare; either the
                # order activated and oscillated in the trigger-to-limit band
                # without a seller, or the trigger is the limit (no buffer).
                lines.append(
                    f"   🟡 Trigger ${trigger:.2f} touched but price stayed below "
                    f"limit ${limit:.2f} (window max ${max_h:.2f}) — no seller "
                    f"at limit price."
                )
            else:
                first = touches_limit[0]
                lines.append(
                    f"   🔴 Trigger ${trigger:.2f} hit at "
                    f"{first[0].strftime('%H:%M')}, price ran to ${max_h:.2f}."
                )
                lines.append(
                    f"   Price moved past limit ${limit:.2f} too fast — after "
                    f"the trigger fired, it never came back to the limit so no "
                    f"seller matched. (Wider buffer or stop-market would catch "
                    f"this; current buffer is 0.5%.)"
                )
    except Exception as e:
        logger.warning(f"why fill-diagnosis failed for {ticker}: {e}")
    return lines


# ─── #716 — the SHORT /why layout (the default; `/why TICKER full` keeps every line) ──────────
#
# Operator, 2026-10-30, on /why REGN: "Can we make it more readable, now it's a wall of text."
# DISPLAY ONLY: it re-renders rows the long layout already reads. It decides nothing, and every
# "out of" figure comes from the live score table (`ep_score_math.part_maxima`), never a typed
# number. Plain text, no Markdown, no pipe table (Telegram cannot render them).

# The decisive events only. Anything not listed — the judge / rubric / provenance rows, every
# *_shadow row, tracing, the ORB bookkeeping — stays in the long LIFECYCLE. `orb_order_failed` is
# deliberately absent: it is the pipeline's bookkeeping row, never a fact about the trade.
# value = (plain label, append the cleaned event summary?)
_WHY_KEY_EVENTS: dict[str, tuple[str, bool]] = {
    "ep_rt_floor_flip_up":      ("Real-time prices lifted the gap over the floor", False),
    "ep_alert":                 ("Alert sent", False),
    "orb_order_placed":         ("Order placed", True),
    "orb_filled":               ("Filled", True),
    "entry_chase_cap_skipped":  ("Entry skipped by the chase cap", False),
    "orb_cancelled":            ("Cancelled", True),
    "orb_skipped":              ("Skipped", True),
    "orb_blocked":              ("Blocked", True),
    "orb_unfilled_cancelled":   ("Unfilled at the 10:00 cleanup, order cancelled", False),
    "eod_unfilled_cancelled":   ("Unfilled at the close, order cancelled", False),
    "stop_updated":             ("Stop moved", True),
    "partial_exit_committed":   ("Partial exit", True),
    "trade_closed":             ("Trade closed", True),
}
_WHY_KEY_TIMES_MAX = 5

_CHASE_CAP_RE = re.compile(
    r"limit \$([\d,]+(?:\.\d+)?) risk \$([\d,]+(?:\.\d+)?)/sh vs planned "
    r"\$([\d,]+(?:\.\d+)?)/sh \(cap ([\d.]+)x")


def _chase_cap_plain(reason) -> str | None:
    """The stored chase-cap skip reason in plain words, or None when it is some other reason or
    does not parse (the caller then falls back to the stored text via `humanize`)."""
    from agents.market_intelligence.broker.skip_reasons import SETUP_CHASE_CAP_EXCEEDED
    if not isinstance(reason, str) or not reason.startswith(SETUP_CHASE_CAP_EXCEEDED):
        return None
    m = _CHASE_CAP_RE.search(reason)
    if not m:
        return None
    limit, risk, planned, cap = m.groups()
    return (f"price had run past the buy point; chasing it at ${limit} would have risked "
            f"${risk} a share against ${planned} planned (cap {float(cap):g}x)")


def _lower_first(s: str) -> str:
    return s[:1].lower() + s[1:] if len(s) > 1 and s[0].isalpha() and s[1].islower() else s


def _why_reason_label(reason) -> str:
    """The skip reason's plain label with no detail tail ('Ran too far past ORB high to chase')."""
    from agents.market_intelligence.broker.skip_reasons import humanize
    if not reason:
        return ""
    return humanize(":".join(str(reason).split(":", 2)[:2]))


def _usd_signed(v) -> str:
    f = float(v or 0)
    return f"{'+' if f >= 0 else '-'}${abs(f):,.2f}"


_WHY_NOT_BOUGHT_STATES = ("skipped", "cancelled", "rejected", "order_failed")


def _why_bought_phrase(trade) -> str:
    """The right-hand half of the verdict header: bought, or not bought and why."""
    if not trade:
        return "NOT BOUGHT — no trade record"
    status = trade.get("status") or "?"
    if status == "closed":
        return f"BOUGHT — closed {_usd_signed(trade.get('total_pnl'))}"
    if status == "filled":
        return "BOUGHT — position open"
    if status == "order_placed":
        return "ORDER PLACED — not filled yet"
    if status == "pending_confirmation":
        return "WAITING on your confirmation"
    if status == "confirmed":
        return "CONFIRMED — order being placed"
    if status in _WHY_NOT_BOUGHT_STATES:
        label = _lower_first(_why_reason_label(trade.get("skip_reason")))
        return f"NOT BOUGHT — {label or status.replace('_', ' ')}"
    return status.replace("_", " ").upper()


def _why_verdict_line(ticker: str, target_date, alert, scan, grade, trade) -> str:
    if alert:
        # stored rows: each on TODAY'S scale by its own stamp (design §4.4)
        what = (f"{alert.get('score_tier') or 'alert'} "
                f"{float(shown_score(alert, row_date=target_date) or 0):g}"
                f"{old_scale_mark(alert, row_date=target_date)}"
                f"{grade_mark(alert, row_date=target_date)}")
    elif scan and scan.get("filter_reason"):
        sc = shown_score(scan, row_date=target_date)
        what = "not alerted" + (
            f" (score {float(sc):g}{grade_mark(scan, row_date=target_date)})"
            if sc is not None else "")
    elif grade:
        gs = shown_score(grade, "live_ep_score", row_date=target_date)
        what = "graded, never alerted" + (
            f" (score {float(gs):g}{grade_mark(grade, 'live_ep_score', row_date=target_date)})"
            if gs is not None else "")
    else:
        what = "no alert"
    # A name that never alerted and never traded has nothing to be "not bought": say only that.
    bought = f" · {_why_bought_phrase(trade)}" if (alert or trade) else ""
    return f"📋 {ticker} {target_date} — {what}{bought}"


def _why_catalyst_line(alert, grade) -> str | None:
    """The catalyst in ONE line plus where it was read. Prefers the grader's own news summary (what
    happened); the alert's discovery blurb is skipped when the judge is authoritative — the long
    layout suppresses it there for the same reason (#317/#336)."""
    text = ""
    if grade:
        text = (grade.get("news_summary") or "").strip()
    if not text and alert and not alert.get("grade_engine_authority"):
        text = (alert.get("catalyst") or "").strip()
    if not text and grade:
        text = (grade.get("claude_analysis") or "").strip()
    if not text and alert:
        text = (alert.get("judge_rationale") or "").strip()
    if not text and not grade:
        return None
    body = _cap_summary(text, 150) if text else "no catalyst text on record"
    srcs = _corpus_sources((grade or {}).get("grounded_head"))
    if srcs:
        src = " · ".join(srcs)
    elif grade and grade.get("grounded_len"):
        src = "news corpus (no source stamps)"
    elif grade:
        src = "headlines only, no news corpus"
    else:
        src = ""
    return f"   {body}" + (f" — read: {src}" if src else "")


def _why_grade_note(alert, grade) -> str | None:
    """ONE line: the catalyst grade, who set it, whether it held, and the grader's reason.
    None when there is no grade record and the alert carries no grade either."""
    from agents.market_intelligence.briefing import format_catalyst_grade
    if grade:
        llm = grade.get("live_quality_last") or grade.get("live_quality_first") or "n/a"
        lat = grade.get("shadow_tier_last") or grade.get("shadow_tier_first")
        lattice = (grade.get("live_side") or "llm").strip() == "lattice" and bool(lat)
        acting = lat if lattice else llm
        _rc = grade.get("regrade_count") or 0
        bits = [format_catalyst_grade(acting, default="n/a"),
                "set by the tier correction" if lattice else "set by the news grader",
                "held all day" if not _rc else f"changed {_rc}x intraday"]
        line = " · ".join(bits)
        why = (grade.get("claude_analysis") or "").strip()
        if why:
            first = re.split(r"(?<=[.!?])\s", why, maxsplit=1)[0]
            line += f' — "{_cap_summary(first, 110)}"'
        return "   " + line
    return _scored_grade_line((alert or {}).get("catalyst_quality"))


_RUBRIC_AXIS_PLAIN = (("a1", "revenue", 5), ("a5", "guidance", 5), ("a4", "beat", 5),
                      ("a2", "EPS", 5), ("a3", "margins", 5), ("a6", "milestone", 4))


def _why_rubric_downgrade_lines(events) -> list[str]:
    """When the earnings scorecard marked the grade down to routine, say THAT — it is the rule
    that zeroed the catalyst, not the grader or the tier correction (NTSK 12-03: the grader wrote
    'strong', the scorecard scored 20 of 39 against a 22 floor). Display only; [] when absent."""
    import json
    for ev in events or []:
        if ev["event_type"] != "catalyst_earnings_revenue_weak_downgrade":
            continue
        try:
            d = ev["detail"]
            d = json.loads(d) if isinstance(d, str) else (d or {})
        except Exception as e:   # display-only: an unreadable detail keeps the headline line
            logger.warning(f"/why rubric-downgrade detail unreadable: {e}")
            d = {}
        rub = d.get("rubric") or {}
        comp = rub.get("composite_scaled")
        m = re.search(r"below_(\d+(?:\.\d+)?)", d.get("reason") or "")
        head = (f"   marked down {d.get('from_quality', '?')} → routine by the earnings scorecard"
                + (f": {float(comp):.0f} of 39, needs {float(m.group(1)):.0f}" if comp is not None and m else ""))
        out = [head]
        axes = rub.get("axes_scored") or {}
        parts = [f"{name} {axes[k]}/{mx}" for k, name, mx in _RUBRIC_AXIS_PLAIN
                 if axes.get(k) is not None]
        extra = []
        if d.get("q_revenue_yoy_pct") is not None:
            extra.append(f"revenue {float(d['q_revenue_yoy_pct']):+.0f}% vs a year ago")
        if parts:
            out.append("   " + " · ".join(parts) + " (revenue and guidance count double)")
        if extra:
            out.append("   " + " · ".join(extra))
        return out
    return []


def _scored_grade_line(raw) -> str | None:
    """The catalyst grade as SCORED — after the rules ran (revenue gate, earnings boost), not the
    grader's own answer. None when there is no grade."""
    from agents.market_intelligence.briefing import format_catalyst_grade
    q = format_catalyst_grade(raw, default="")
    return f"   catalyst graded {q} when scored (after the grade rules)" if q else None


def _why_fill_verdicts(diag_lines: list[str]) -> list[str]:
    """The one-line tape verdict(s) of the Fill diagnosis (🟢 / 🟡 / 🔴 / ⚠️), nothing else."""
    return [ln for ln in diag_lines if ln.strip().startswith(("🟢", "🟡", "🔴", "⚠️"))]


def _why_entry_lines(trade, diag_lines: list[str]) -> list[str]:
    """ENTRY: the plan (buy / stop / risk) and what happened. An outcome with no order says so."""
    if not trade:
        return ["   no trade was proposed — nothing reached the entry stage"]
    from agents.market_intelligence.broker.skip_reasons import humanize
    out: list[str] = []
    buy = trade.get("orb_high") if trade.get("orb_high") is not None else trade.get("entry_price")
    stop = trade.get("stop_price")
    if buy is not None and stop:
        out.append(f"   plan: buy ${float(buy):.2f} · stop ${float(stop):.2f} · "
                   f"risk ${float(buy) - float(stop):.2f} a share")
    status = trade.get("status") or "?"
    reason = trade.get("skip_reason")
    placed = _why_order_placed(trade)
    if status in _WHY_NOT_BOUGHT_STATES and not placed:
        why = _chase_cap_plain(reason) or (humanize(reason) if reason else "")
        out.append("   result: no order was placed" + (f" — {why}" if why else ""))
    elif status in _WHY_NOT_BOUGHT_STATES:
        out.append("   result: order placed, never filled"
                   + (f" — {humanize(reason)}" if reason else ""))
        out.extend(_why_fill_verdicts(diag_lines))
    elif status == "closed":
        out.append(f"   result: bought, closed {_usd_signed(trade.get('total_pnl'))}")
    elif status == "filled":
        out.append("   result: filled, position open")
    elif status == "order_placed":
        out.append("   result: order resting, not filled yet")
    else:
        out.append(f"   result: {status.replace('_', ' ')}")
    return out


def _why_key_times(events, ticker: str) -> list[str]:
    """KEY TIMES: the 3-5 decisive events, in time order, as `HH:MM  label`. Shadow, trace and
    bookkeeping rows are not in `_WHY_KEY_EVENTS` so they never appear. Past the cap the first two
    and last three stay and the middle collapses to one line."""
    from agents.market_intelligence.collector import _ET
    items: list[tuple[str, str]] = []
    for ev in events or []:
        spec = _WHY_KEY_EVENTS.get(ev["event_type"])
        if not spec:
            continue
        label, with_summary = spec
        tail = _strip_lifecycle_summary((ev["summary"] or "").strip(), ticker) if with_summary else ""
        text = f"{label} — {_cap_summary(tail, 70)}" if tail else label
        items.append((ev["created_at"].astimezone(_ET).strftime("%H:%M"), text))
    collapsed: list[tuple[str, str]] = []
    i = 0
    while i < len(items):
        n = 1
        while i + n < len(items) and items[i + n][1] == items[i][1]:
            n += 1
        collapsed.append((items[i][0], items[i][1] + (f" ×{n}" if n > 1 else "")))
        i += n
    rows = [f"   {t}  {txt}" for t, txt in collapsed]
    if len(rows) > _WHY_KEY_TIMES_MAX:
        hidden = len(rows) - _WHY_KEY_TIMES_MAX
        rows = rows[:2] + [f"   … {hidden} more in the full view"] + rows[-3:]
    return rows


def build_why_short_lines(ticker: str, target_date, *, alert, trade, scan, grade, events,
                          score_row, diag_lines) -> list[str]:
    """The SHORT `/why` body: verdict header, WHY, GRADE NOTE, ENTRY, KEY TIMES, a pointer to the
    full view. Pure: every input is a row the long layout already reads."""
    from agents.market_intelligence.ep_score_math import score_short_lines
    lines = [_why_verdict_line(ticker, target_date, alert, scan, grade, trade)]

    lines.append("")
    if alert:
        lines.append(f"🎯 WHY {alert.get('score_tier') or 'ALERTED'}")
    elif scan and scan.get("filter_reason"):
        lines.append("🎯 WHY NOT ALERTED")
        lines.append(f"   {_cap_summary(scan['filter_reason'], 160)}")
    else:
        lines.append("🎯 WHAT WE SAW")
    cat = _why_catalyst_line(alert, grade)
    if cat:
        lines.append(cat)
    score_lines = score_short_lines(score_row)
    if score_lines:
        lines.extend(score_lines)
    elif score_row:
        lines.append("   score parts were not stored for this row")

    note = _why_grade_note(alert, grade)
    if not note and score_row:
        # A scanned-not-alerted name has no alert and often no grade record: the scan row still
        # carries the grade the score used, which is the answer to "why was the catalyst 0".
        note = _scored_grade_line(score_row.get("catalyst_quality"))
    rubric_lines = _why_rubric_downgrade_lines(events)
    if note or rubric_lines:
        lines.append("")
        lines.append("🧠 GRADE NOTE")
        lines.extend(rubric_lines)
        if note and rubric_lines:
            # the grader's own words, labelled as such — they can disagree with the scorecard
            note = ('   the news grader wrote: "' + note.split(' — "', 1)[1]
                    if ' — "' in note else None)
        if note:
            lines.append(note)

    if alert or trade:
        lines.append("")
        lines.append("💰 ENTRY")
        lines.extend(_why_entry_lines(trade, diag_lines))

    key_times = _why_key_times(events, ticker)
    if key_times:
        lines.append("")
        lines.append("⏱ KEY TIMES")
        lines.extend(key_times)

    lines.append("")
    lines.append(f"Every section and event: /why {ticker} {target_date} full")
    return lines


async def _why_short_body(pool, ticker: str, target_date, alert, trade, scan, grade, events) -> str:
    """Gather what the short layout needs beyond the handler's rows (the scored scan row and the
    fill-diagnosis verdict) and render it."""
    score_row = None
    try:
        async with pool.acquire() as conn:
            score_row = await _why_score_row(
                conn, ticker, target_date, alert.get("ep_score") if alert else None)
    except Exception as e:   # display-only: a failed read drops the score lines, not the answer
        logger.debug(f"/why {ticker}: short-layout score read failed: {e}")
    diag_lines = await _why_fill_diagnosis_lines(trade, ticker, target_date)
    return "\n".join(build_why_short_lines(
        ticker, target_date, alert=alert, trade=trade, scan=scan, grade=grade, events=events,
        score_row=dict(score_row) if score_row else None, diag_lines=diag_lines))


def _strip_lifecycle_summary(summary: str, ticker: str) -> str:
    """Strip the redundant ticker + internal scaffolding (order ids / UUIDs / live tags /
    share-qty / trade_id) from a /why LIFECYCLE event summary, keeping the signal
    (gap / score / entry / stop / price). The lifecycle is a milestone trail, not an audit dump —
    /trade TICKER is the forensic view. #178 polish."""
    import re as _r
    s = summary or ""
    s = _r.sub(r"^\[[^\]]+\]\s*", "", s)                       # [bar_stream] tracer prefix
    s = _r.sub(rf"\b{_r.escape(ticker)}\b:?", "", s)           # the redundant ticker (view is scoped)
    s = _r.sub(r"\b(trade_id|range|risk|shares|order|attempt)=\S+", "", s)
    s = _r.sub(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", "", s)  # UUIDs
    s = _r.sub(r"\((?:live|paper)\)", "", s)                   # account-mode tag
    s = _r.sub(r"\bfor \d+ sh\b|\bx\d+\b|\(\d+ of \d+ after \d+ held\)", "", s)  # share-qty noise
    s = _r.sub(r"^ORB\s+", "", s)                              # leading "ORB " once the ticker's gone
    s = _r.sub(r"\s+", " ", s)
    return s.strip(" -—:·()")


def _request_book(request) -> str:
    """The book a typed command answers from: 'paper' only when the orchestrator stamped
    context['book']='paper' (the Apollo Paper chat, channels/telegram.py::book_for_update); every
    other route (other chats, the keyword router, the chat assistant) is 'live' (2026-11-19)."""
    ctx = getattr(request, "context", None)
    return "paper" if isinstance(ctx, dict) and ctx.get("book") == "paper" else "live"


def _request_books(request) -> list[str]:
    """The books a typed /trade or /why READS: the paper chat is paper-only; every other route reads
    BOTH, each row tagged by its account_mode (every breakout v1 / small-cap lane trade is paper, so a
    live-only read would lose answers those routes gave before 2026-11-19). Always bound explicitly."""
    return ["paper"] if _request_book(request) == "paper" else ["live", "paper"]


def _book_tag(account_mode) -> str:
    """'📄 PAPER ' / '💰 LIVE-$ ' for a row (the existing mode_prefix, trailing space)."""
    from agents.market_intelligence.constants import mode_prefix
    return mode_prefix("paper" if account_mode == "paper" else "live")


def _reply_in_place(request) -> bool:
    """True when the typed command wants its answer RETURNED (the orchestrator replies in the chat
    it was typed in) instead of posted by the agent to the first allowed user's chat."""
    ctx = getattr(request, "context", None)
    return isinstance(ctx, dict) and ctx.get("reply_in_place") is True


PAPER_BOOK_BADGE = "📄 PAPER — not real money"


class MarketIntelligenceAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(AgentName.MARKET_INTELLIGENCE)
        self._claude = make_async_anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
        self._refresh_lock = asyncio.Lock()
        self._register_extra_routes()

    def _register_extra_routes(self) -> None:
        """Register additional endpoints beyond the base /task and /health."""

        # apollo-execution HTTP routes (#256 W2 5a) — served only when this
        # process owns execution (combined/execution role). The intelligence
        # service is the CLIENT and never registers these.
        from agents.market_intelligence.constants import runs_execution_jobs
        if runs_execution_jobs():
            from agents.market_intelligence.execution_routes import (
                register_execution_routes,
            )
            register_execution_routes(self.app)

        @self.app.get("/account/status")
        async def account_status(
            _: str = Depends(verify_internal_secret),
        ):
            """Per-mode Alpaca account block for orchestrator `/status` rendering.

            The orchestrator container doesn't ship market-agent modules
            (see Dockerfile.orchestrator — only agents/base.py is copied).
            This endpoint is the architectural bridge: orchestrator calls
            us via HTTP, we return JSON, telegram.py renders.

            Returns:
                {
                    "live_trading_enabled": bool,    # LIVE_TRADING_ENABLED env
                    "dual_mode_enabled": bool,       # ENABLE_LIVE_MODE env
                    "modes": [
                        {
                            "mode": "paper" | "live",
                            "routed_strategies": [str, ...],
                            "account": {            # null on failure
                                "equity": float,
                                "buying_power": float,
                            },
                            "error": str | null,
                        },
                        ...
                    ],
                }
            """
            import os
            from agents.market_intelligence.constants import (
                ENABLE_LIVE_MODE, LIVE_TRADING_ENABLED, active_account_modes,
                resolve_account_mode_for_strategy,
            )
            from agents.market_intelligence.strategies.registry import load_strategies
            from agents.market_intelligence import execution_client as alpaca  # facade (#256 W1-s2): same read names, body unchanged

            # ⚠ THE BOOT-READ CONSTANT, not a fresh env read (2026-09-21). This is a STATUS
            # REPORT, and the kill switch is boot-read by contract (CLAUDE.md; `/pause` is the
            # runtime halt). Re-reading the environment here made this the SECOND reader of
            # LIVE_TRADING_ENABLED and let the report disagree with what the system acts on —
            # it would have said live trading was enabled while the acting constant said off.
            live_enabled = LIVE_TRADING_ENABLED
            if not live_enabled:
                return {
                    "live_trading_enabled": False,
                    "dual_mode_enabled": ENABLE_LIVE_MODE,
                    "modes": [],
                }

            modes_to_show = active_account_modes()

            strat_by_mode: dict[str, list[str]] = {"paper": [], "live": []}
            try:
                strategies = await load_strategies()
                for sid, s in sorted(strategies.items()):
                    if not s.enabled or s.phase == "shadow":
                        continue
                    try:
                        strat_by_mode[resolve_account_mode_for_strategy(s)].append(sid)
                    except Exception as e:
                        logger.warning(f"/account/status: mode resolution failed for strategy {sid}: {e}")
            except Exception as e:
                logger.warning(f"/account/status: strategy routing fetch failed: {e}")

            result_modes = []
            for mode in modes_to_show:
                block: dict = {
                    "mode": mode,
                    "routed_strategies": strat_by_mode.get(mode, []),
                    "account": None,
                    "error": None,
                }
                try:
                    account = await alpaca.get_account(account_mode=mode)
                    block["account"] = {
                        "equity": float(account.get("equity", 0.0)),
                        "buying_power": float(account.get("buying_power", 0.0)),
                    }
                except Exception as e:
                    logger.warning(f"/account/status: account fetch failed for mode={mode}: {e}")
                    block["error"] = str(e)[:200]
                result_modes.append(block)

            return {
                "live_trading_enabled": True,
                "dual_mode_enabled": ENABLE_LIVE_MODE,
                "modes": result_modes,
            }

        @self.app.post("/briefing/morning")
        async def trigger_morning_briefing(
            background: BackgroundTasks,
            _: str = Depends(verify_internal_secret),
        ):
            background.add_task(send_morning_briefing)
            return {"status": "morning briefing queued"}

        @self.app.post("/briefing/trigger")  # legacy alias
        async def trigger_briefing(
            background: BackgroundTasks,
            _: str = Depends(verify_internal_secret),
        ):
            background.add_task(send_morning_briefing)
            return {"status": "morning briefing queued"}

        @self.app.post("/briefing/evening")
        async def trigger_evening_briefing(
            background: BackgroundTasks,
            _: str = Depends(verify_internal_secret),
        ):
            background.add_task(send_evening_briefing)
            return {"status": "evening briefing queued"}

        @self.app.post("/data/refresh")
        async def refresh_data(
            background: BackgroundTasks,
            _: str = Depends(verify_internal_secret),
        ):
            async def _refresh():
                await run_regime_engine()
                await run_rs_engine()
                await run_theme_engine()
            background.add_task(_refresh)
            return {"status": "data refresh queued"}

        @self.app.post("/theme/run")
        async def run_themes_only(
            background: BackgroundTasks,
            _: str = Depends(verify_internal_secret),
        ):
            """Re-run just the theme engine (uses existing RS data). Fast — no Polygon calls.
            Runs asynchronously and sends result via Telegram when complete.
            Prefer the /task endpoint (which uses _handle_theme_only) for synchronous results.
            """
            async def _run_and_notify():
                try:
                    themes, changelog = await run_theme_engine()
                    active = [t for t in themes if t.get("stage") != "Fading"]
                    revalidated = [e for e in changelog if e.get("type") == "ticker_revalidated_out"]
                    pruned = [e for e in changelog if e.get("type") == "ticker_pruned"]
                    summary = f"Theme engine complete — {len(active)} active themes"
                    if revalidated:
                        removed = ", ".join(f"{e['ticker']} from {e['theme']}" for e in revalidated)
                        summary += f"\nRemoved mismatched: {removed}"
                    if pruned:
                        summary += f"\nPruned {len(pruned)} weak stock(s)"
                    await send_telegram_message(summary)
                except Exception as e:
                    logger.error(f"Background theme run failed: {e}", exc_info=True)
                    await send_telegram_message(f"Theme engine failed: {e}")
            background.add_task(_run_and_notify)
            return {"status": "theme engine queued"}

        @self.app.post("/hud/pin")
        async def hud_pin(
            body: dict,
            _: str = Depends(verify_internal_secret),
        ):
            """Store chat_id + message_id for the pinned HUD so the hourly refresh can edit it."""
            from agents.market_intelligence.db import set_hud_state
            chat_id = body.get("chat_id")
            message_id = body.get("message_id")
            if chat_id is None or message_id is None:
                return {"error": "chat_id and message_id required"}
            await set_hud_state("hud_chat_id", str(chat_id))
            await set_hud_state("hud_message_id", str(message_id))
            return {"status": "ok"}

        @self.app.post("/tweet")
        async def post_tweet(
            body: TweetRequest,
            _: str = Depends(verify_internal_secret),
        ):
            """Post a custom tweet to @Apollo_Trends."""
            from agents.market_intelligence.twitter import post_custom_tweet
            result = await post_custom_tweet(body.text)
            return result

        @self.app.post("/teach")
        async def teach(
            body: TeachRequest,
            _: str = Depends(verify_internal_secret),
        ):
            today = et_today()
            results: dict[str, str] = {}

            if body.tickers:
                tickers_upper = [t.upper() for t in body.tickers]
                count = await bulk_track_stocks(tickers_upper, today)
                results["tracked"] = (
                    f"Added {count} ticker(s) to RS tracking: {', '.join(tickers_upper)}. "
                    f"Scores will appear after next data refresh."
                )
                logger.info(f"Teach: tracked {tickers_upper}")

            if body.theme_name:
                tickers_for_theme = [t.upper() for t in body.tickers]
                await seed_theme(body.theme_name, body.theme_thesis, tickers_for_theme, today)
                results["theme"] = (
                    f"Seeded theme '{body.theme_name}' with {len(tickers_for_theme)} stock(s). "
                    f"Will be scored on next data refresh."
                )
                logger.info(f"Teach: seeded theme '{body.theme_name}' — {tickers_for_theme}")

            if not results:
                return {"status": "nothing to do — provide tickers or theme_name"}

            return {"status": "ok", **results}

        @self.app.post("/stocks/update_info")
        async def update_stock_info(
            body: UpdateStockInfoRequest,
            _: str = Depends(verify_internal_secret),
        ):
            """Update a stock's description — overrides static universe.py."""
            ticker = body.ticker.upper()
            await upsert_ticker_override(ticker, body.description, body.notes or None)
            # Apply immediately to in-memory lookup
            from agents.market_intelligence.universe import apply_overrides
            apply_overrides({ticker: body.description})
            logger.info(f"Stock info updated: {ticker} → {body.description}")
            return {
                "status": "ok",
                "ticker": ticker,
                "description": body.description,
            }

        @self.app.post("/ep/scan")
        async def manual_ep_scan(_: str = Depends(verify_internal_secret)):
            # Closed day: the snapshot is stale, and any row written starts a 60-day cooldown.
            status = get_market_status(et_today())
            if not status.is_trading_day:
                logger.info(f"EP scan: skipping - {status.reason}")
                return {"ep_count": 0, "results": [], "skipped": status.reason}
            results = await run_ep_scan()
            return {"ep_count": len(results), "results": results}

        @self.app.post("/stocks/extension")
        async def check_extension(
            body: ExtensionRequest,
            _: str = Depends(verify_internal_secret),
        ):
            """Return 20MA extension % for each ticker + current regime."""
            data = await get_ticker_extension_data(body.tickers)
            regime = await get_latest_regime() or {}
            return {
                "extensions": data,
                "regime": regime.get("regime", "Unknown"),
            }

        @self.app.get("/market/status")
        async def market_pipeline_status(_: str = Depends(verify_internal_secret)):
            """Return pipeline health: job run times, data freshness, scheduler state."""
            from agents.market_intelligence.db import get_pipeline_status
            from agents.market_intelligence.scheduler import get_scheduler_status
            pipeline = await get_pipeline_status()
            return {**pipeline, "scheduler": get_scheduler_status()}

        @self.app.post("/screener")
        async def run_screener_endpoint(
            body: ScreenerRequest,
            _: str = Depends(verify_internal_secret),
        ):
            from agents.market_intelligence.screener import (
                ScreenerFilters,
                run_screener,
                format_screener_results,
            )
            filters = ScreenerFilters(
                min_rs=body.min_rs,
                min_eps_yoy_pct=body.min_eps_yoy_pct,
                min_rev_yoy_pct=body.min_rev_yoy_pct,
                require_acceleration=body.require_acceleration,
                require_sales_confirms=body.require_sales_confirms,
                theme_stage=body.theme_stage,
                max_results=body.max_results,
            )
            results = await run_screener(filters)
            return {"result": format_screener_results(results, filters)}

        @self.app.get("/trades/summary")
        async def trades_summary(_: str = Depends(verify_internal_secret)):
            """Return combined trade summary: live (Alpaca) + paper trades."""
            from agents.market_intelligence.db import get_pool
            from agents.market_intelligence import execution_client as alpaca  # facade (#256 W1-s2): same read names, body unchanged
            from agents.market_intelligence.trade_stats import read_open_position_stats, trade_return_pct

            pool = await get_pool()
            result = {"live": None, "paper": None}

            # ── Live (Alpaca) trades ──
            try:
                async with pool.acquire() as conn:
                    stats = await conn.fetchrow("""
                        SELECT
                            COUNT(*) FILTER (WHERE status NOT IN ('skipped','cancelled','order_failed')) as total,
                            COUNT(*) FILTER (WHERE status = 'filled' AND remaining_shares > 0) as open_count,
                            COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl > 0) as winners,
                            COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl <= 0) as losers,
                            COALESCE(SUM(total_pnl) FILTER (WHERE status = 'closed'), 0) as realized_pnl
                        FROM mi_live_trades
                    """)
                    open_trades = await conn.fetch("""
                        SELECT id, ticker, alert_date, ep_score, entry_price,
                               remaining_shares, stop_price, hard_stop, hold_days,
                               position_size, risk_dollars, total_pnl,
                               partial_taken, breakeven_active, catalyst_quality,
                               account_mode  -- #706: each position is read from + sized against ITS account
                        FROM mi_live_trades
                        WHERE status = 'filled' AND remaining_shares > 0
                        ORDER BY alert_date ASC
                    """)
                    recent_closed = await conn.fetch("""
                        SELECT ticker, alert_date, entry_price, total_pnl,
                               hold_days, exits, catalyst_quality, ep_score, ep_score_scale,
                               entry_shares  -- #706: the % win/loss frame
                        FROM mi_live_trades
                        WHERE status = 'closed'
                        ORDER BY closed_at DESC LIMIT 3
                    """)

                # Top-level `equity`: the legacy no-arg account, exactly as before #706 (field meaning
                # unchanged). It is NOT the denominator of the per-position %.
                try:
                    account = await alpaca.get_account()
                    equity = account["equity"]
                except Exception as e:
                    logger.warning(f"/trades/summary: account equity fetch failed: {e}")
                    equity = None

                # Current prices + the #706 stats. This table holds BOTH books, so each position is
                # read from — and its market value divided by the equity of — ITS OWN account
                # (`account_mode`), one account read per distinct mode, fresh per request. (The
                # no-arg get_position/get_account resolve to the legacy global mode = paper on prod:
                # a real-money row would have been read against the paper book.)
                open_trades = [dict(t) for t in open_trades]
                _items, equity_by_mode = await read_open_position_stats(
                    open_trades, get_position=alpaca.get_position, get_account=alpaca.get_account,
                    default_mode=None,   # a NULL account_mode keeps the legacy default
                )
                open_details = []
                for t, _it in zip(open_trades, _items):
                    pos = _it["pos"]
                    if pos:
                        t["current_price"] = pos.get("current_price")
                        t["unrealized_pnl"] = pos.get("unrealized_pl")
                        t["market_value"] = pos.get("market_value")
                    else:
                        t["current_price"] = None
                        t["unrealized_pnl"] = 0
                        t["market_value"] = 0
                    t["side"] = _it["stats"]["side"]
                    t["position_pct_of_equity"] = _it["stats"]["position_pct"]
                    t["stop_pct"] = _it["stats"]["stop_pct"]   # % lost if stopped from the current price
                    open_details.append(t)
                recent_closed_out = []
                for _r in recent_closed:
                    _rd = dict(_r)
                    _rd["return_pct"] = trade_return_pct(_rd)  # #706
                    attach_shown_score(_rd)   # the channel renders ep_score_shown
                    recent_closed_out.append(_rd)

                closed_count = (stats["winners"] or 0) + (stats["losers"] or 0)
                result["live"] = {
                    "total": stats["total"] or 0,
                    "open_count": stats["open_count"] or 0,
                    "winners": stats["winners"] or 0,
                    "losers": stats["losers"] or 0,
                    "win_rate": (stats["winners"] / closed_count * 100) if closed_count > 0 else 0,
                    "realized_pnl": float(stats["realized_pnl"] or 0),
                    "equity": equity,
                    # #706: the denominators the position %s used (a NULL account_mode row = the legacy default)
                    "equity_by_mode": {(k or "default"): v for k, v in equity_by_mode.items()},
                    "open_positions": open_details,
                    "recent_closed": recent_closed_out,
                }
            except Exception as e:
                logger.warning(f"/trades/summary: live trades summary failed: {e}")
                result["live"] = {"error": str(e)}

            # ── Paper (backtester) trades ──
            try:
                from agents.market_intelligence.backtester.tracker import get_paper_trading_summary
                result["paper"] = await get_paper_trading_summary()
            except Exception as e:
                logger.warning(f"/trades/summary: paper trading summary failed: {e}")
                result["paper"] = {"error": str(e)}

            return result

        @self.app.post("/broker/test")
        async def broker_test(_: str = Depends(verify_internal_secret)):
            """Sanity test: verify Alpaca connectivity, account info, and order placement."""
            results = {}
            try:
                from agents.market_intelligence import execution_client as alpaca  # facade (#256 W1-s2): same read names, body unchanged
                # 1. Account info
                account = await alpaca.get_account()
                from agents.market_intelligence.constants import current_account_mode
                results["account"] = {
                    "connected": True,
                    "trading_blocked": account["trading_blocked"],
                    "paper": current_account_mode() == "paper",
                }
                # 2. Get a market data bar (AAPL one week back — reliably
                # closed even across weekends/holidays. ET-anchored so the
                # post-8-PM-ET UTC rollover doesn't shift the date.)
                from datetime import timedelta
                from agents.market_intelligence.collector import et_today
                target = et_today() - timedelta(days=7)
                bar = await alpaca.get_first_bar("AAPL", target)
                results["market_data"] = {"AAPL_bar": bar}
                # 3. Check positions
                positions = await alpaca.get_all_positions()
                results["positions"] = len(positions)
                # 4. Check open orders
                orders = await alpaca.get_open_orders()
                results["open_orders"] = len(orders)
                results["status"] = "ok"
            except Exception as e:
                logger.warning(f"/broker/test failed: {e}")
                results["status"] = "error"
                results["error"] = str(e)
            return results

        # /broker/callback route REMOVED 2026-07-03 (#364/F17): the trade-confirm
        # buttons are gone; nothing ever POSTed here (the button press went via a
        # direct import in channels/telegram.py — also removed).

    async def execute_task(self, request: AgentRequest) -> AgentResponse:
        task = request.task.lower()

        # Slash command fast-path — exact dispatch, bypasses NLP substring matching
        if task.strip().startswith("/"):
            return await self._handle_slash_command(request)

        # Route by intent
        # Friday curated watchlist — must come before generic "watchlist" overnight-tracker
        # route since both share the keyword. Specific NLP terms only.
        if any(k in task for k in [
            "weekly watchlist", "friday watchlist", "curated watchlist",
            "show watchlist", "weekend watchlist",
        ]):
            return await self._handle_friday_watchlist(request)

        # Data refresh must be checked first — combined requests like "refresh then send brief"
        # would otherwise match "brief" and skip the refresh entirely.
        if any(k in task for k in ["track ", "untrack ", "drop ", "watchlist", "overnight watch"]):
            return await self._handle_watchlist(request)

        # Parabolic exclusions — must come before generic theme-exclusion route
        # because both share the "exclude " keyword.
        if "parabolic" in task and any(k in task for k in [
            "exclude", "include", "unexclude", "exclusions", "remove",
        ]):
            return await self._handle_parabolic_exclusion(request)

        # Two-way theme lookup (distinct command so a ticker arg doesn't fall into the
        # industry-RS branch below). `/themes_lookup TICKER` → its themes; `<name>` → its stocks.
        if task.startswith("/themes_lookup"):
            return await self._handle_theme_lookup(request)

        if any(k in task for k in ["exclude ", "ban from theme", "remove from theme", "kick from theme", "list exclusions", "show exclusions", "theme exclusions"]):
            return await self._handle_theme_exclusion(request)

        if task.startswith("/theme assign ") or task.startswith("theme assign "):
            return await self._handle_theme_assign(request)

        if any(k in task for k in ["restore retired themes", "restore themes", "unretire themes", "recover themes"]):
            return await self._handle_restore_themes(request)

        if any(k in task for k in ["theme engine", "rerun theme", "re-run theme", "run theme", "refresh theme"]):
            return await self._handle_theme_only(request)

        if any(k in task for k in ["refresh", "data pull", "nightly pull", "rerun", "re-run", "repull"]):
            return await self._handle_data_refresh(request)

        if any(k in task for k in ["weekly review", "system review", "self audit", "self-audit"]):
            return await self._handle_system_review(request)

        # On-demand audit scan — `audit cooldowns`, `audit themes`, `audit all`, etc.
        # Bare "audit" (no topic) treated as `audit all`. "audit log" stays
        # routed to _handle_audit_log below (different feature).
        if (task.startswith("audit ") or task == "audit") and "audit log" not in task:
            return await self._handle_audit_topic(request)

        # Strategy maturity registry — list, detail, enable/disable/promote/demote.
        # Bare `/strategy` → list. `/strategy <id> [action]` → detail/mutate.
        if task in ("strategy", "/strategy") or task.startswith(("strategy ", "/strategy ", "strategy:")):
            return await self._handle_strategy_command(request)

        # Manual real-money trading halt (#345): /pause halts, /resume lifts.
        # EXACT match only — never startswith — so bare "pause"/"resume" can't
        # swallow unrelated natural-language messages (the #260 cascade hazard).
        if task in ("pause", "/pause", "resume", "/resume"):
            return await self._handle_pause_command(request)

        # Journal — add (colon disambiguates from query) or query
        if any(k in task for k in ["journal:", "log trade", "note trade", "add journal"]):
            return await self._handle_journal_add(request)
        if any(k in task for k in ["show journal", "my journal", "journal this week",
                                     "journal today", "journal last", "journal entries"]):
            return await self._handle_journal_query(request)

        # Trade postmortem — joined narrative (EP alert + execution + fwd returns + theme + regime).
        # Must come before trades_query (which grabs any "trade" substring).
        if any(k in task for k in ["postmortem", "post mortem", "post-mortem", "trade review"]):
            return await self._handle_postmortem(request)

        if any(k in task for k in ["audit log", "show logs", "recent logs", "advisor log", "what happened", "engine log", "orb log", "show orb"]):
            return await self._handle_audit_log(request)

        if any(k in task for k in ["my trades", "show trades", "trade history", "paper trade", "paper trading", "paper p&l",
                                    "trade p&l", "trades today", "recent trades", "open trades", "closed trades",
                                    "trade summary", "trading summary", "entry exit", "entries exits",
                                    "filtered trades", "skipped trades", "all trades", "ep trades"]):
            return await self._handle_trades_query(request)

        # Single-ticker trade lookup — "entry/exit for TVTX", "TVTX trade".
        # (NOT "what happened with X trade" — "what happened" is caught by the
        # audit-log rule above; pinned in test_execute_task_routing.)
        # SHOW added to the skip 2026-06-10 (#260): "show 9m trades" was
        # extracting SHOW as the ticker here and never reaching the 9M rule.
        if any(k in task for k in ["entry", "exit", "trade"]):
            import re as _re
            _cands = _re.findall(r'\b([A-Z]{2,5})\b', request.task.upper())
            _skip = _PREPOSITION_SKIP | {"ENTRY", "EXIT", "TRADE", "THE", "FOR", "AND", "WHAT", "WITH", "SHOW"}
            _trade_ticker = next((t for t in _cands if t not in _skip), None)
            if _trade_ticker:
                return await self._handle_trades_query(request, ticker=_trade_ticker)

        # History must be checked before theme/RS — "when did metals theme peak?" has "theme" in it
        if any(k in task for k in ["history", "historical", "when did", "when was", "over time", "timeline", "peak", "peaked", "faded", "fade"]):
            return await self._handle_history_query(request)

        # EP history — must come before general EP route. "ep history" itself
        # routes to the history rule above (#260, pinned in test_execute_task_routing);
        # these are the eps-without-"history" phrasings.
        if any(k in task for k in ["recent eps", "past eps", "eps last", "ep last", "ep log", "previous eps", "eps this week", "eps today and"]):
            return await self._handle_ep_history(request)

        # Correlation clusters
        if any(k in task for k in ["show clusters", "correlation clusters", "cluster report"]):
            return await self._handle_correlation_clusters(request)

        # Validation cooldowns
        if any(k in task for k in ["show cooldowns", "cooldown list", "validation cooldowns", "active cooldowns"]):
            return await self._handle_cooldown_query(request)
        if any(k in task for k in ["bypass cooldown", "clear cooldown"]):
            return await self._handle_cooldown_bypass(request)

        # Paper trade validation report (P3)
        if any(k in task for k in ["validation report", "paper performance",
                                     "paper report", "ep validation"]):
            return await self._handle_validation_report(request)

        # 9M EP outcomes — must come before 9M query and before general "ep" route
        if any(k in task for k in ["9m outcome", "9m performance", "9m result",
                                    "9m track", "sugar outcome"]):
            return await self._handle_9m_ep_outcomes(request)

        # 9M trades — live/paper trade log for 9M system
        if any(k in task for k in ["9m trade", "9m position", "trade 9m", "show 9m trade"]):
            return await self._handle_9m_trades(request)

        # 9M EP query — specific phrases avoid false match on e.g. "9 months of history"
        if (
            any(k in task for k in ["9m ep", "sugar baby", "sugar babies", "nine million"])
            or task.strip() == "9m"
            or "show 9m" in task
        ):
            return await self._handle_9m_ep_query(request)

        # Continuation Flag detector — must come BEFORE the generic theme route
        # because "coiled" / "flag" are unique enough to skip the theme keyword
        # net. Routes /flags slash, NLP variants, and bare 'flags'/'coiled'.
        if (
            any(k in task for k in [
                "show flags", "flag candidate", "flag scanner",
                "coiled stock", "coiled setup", "tightening flag",
                "continuation flag",
            ])
            or task.strip() in ("flags", "flag", "coiled")
        ):
            return await self._handle_flag_query(request)

        # /setup TICKER — reverse-lookup detector chronology across ~10 tables.
        # Slash-prefixed gate avoids "setup order" / "setup complete" collisions.
        if task.startswith("/setup ") or task.startswith("setup ") or task.strip() == "/setup":
            return await self._handle_setup_query(request)

        # EP outcome table — forward returns per alert; before general "ep" route
        if any(k in task for k in ["ep outcome", "ep performance", "how are my ep",
                                     "ep returns", "ep results", "ep track"]):
            return await self._handle_ep_outcomes(request)

        # Missed EPs — opportunity-cost lookup. Must be before generic "missed ep"
        # diagnostic route (which is single-ticker "why wasn't X flagged").
        if (task.startswith("/missed") or task.strip() == "/missed"
            or "missed opportunit" in task or "missed winner" in task
            or "missed eps" in task or "what did we miss" in task
            or "what are we missing" in task or "missed list" in task):
            return await self._handle_missed_query(request)

        # Lifecycle trace: "trace TICKER" or "why didn't we enter TICKER" — execution-side diagnostic.
        # Distinct from `_handle_ep_diagnostic` (detection-side: "why wasn't X an EP at all?").
        if "trace " in task or "why didn't we enter" in task or "why didn't we trade" in task:
            return await self._handle_why_query(request)

        # "why not EP / why wasn't X flagged" — diagnostic must come before general EP route
        if any(k in task for k in ["why not ep", "why no ep", "why wasn't", "why was not", "not flagged", "not an ep", "missed ep", "why didn't", "why did not"]):
            import re as _re
            _cands = _re.findall(r'\b([A-Z]{2,5})\b', request.task.upper())
            _skip = _PREPOSITION_SKIP | {"WHY", "NOT", "NO", "EP", "WAS", "DID", "AN", "THE", "FOR"}
            _ticker = next((t for t in _cands if t not in _skip), None)
            if _ticker:
                return await self._handle_ep_diagnostic(_ticker, request)

        if any(k in task for k in ["ep", "episodic", "gap", "pivot", "gapper"]):
            return await self._handle_ep_query(request)

        # Theme must be checked before regime and RS — "top themes by RS strength" or
        # "regime and active themes" should route to themes (the more specific intent).
        # Exception: "industry" with a ticker means single-ticker industry RS context
        # (the single-score handler already includes industry-relative RS).
        _has_ticker_for_industry = False
        if "industry" in task and "theme" not in task and "sector" not in task:
            import re as _re2
            _ind_candidates = _re2.findall(r'\b([A-Z]{2,5})\b', request.task.upper())
            _ind_skip = _PREPOSITION_SKIP | {"RS", "FOR", "THE", "AND", "ITS", "VS", "VERSUS",
                         "INDUSTRY", "SECTOR", "RELATIVE", "STRENGTH", "COMPARED", "TO",
                         "WHAT", "HOW", "DOES", "SHOW", "GET", "CHECK"}
            _has_ticker_for_industry = any(t for t in _ind_candidates if t not in _ind_skip)

        if not _has_ticker_for_industry and any(k in task for k in ["theme", "sector", "industry"]):
            logger.info(f"Routing to theme handler: {task[:80]}")
            return await self._handle_theme_query(request)

        # Crypto routing must precede regime/RS — keywords like "btc dominance"
        # contain "btc" which would otherwise be ticker-extracted in _handle_single_score.
        if any(k in task for k in ["crypto", "altseason", "alt season", "btc dominance",
                                    "btc.d", "stablecoin flow", "total3", "/crypto", "/altseason"]):
            return await self._handle_crypto_query(request)

        if any(k in task for k in ["regime", "market condition", "spy", "breadth", "vix", "risk"]):
            return await self._handle_regime_query(request)

        if any(k in task for k in ["rs", "relative strength", "leader", "momentum", "top stock",
                                     "score ", "rank "]):
            # If a specific ticker is detected, route to single-ticker score
            import re as _re
            _candidate = _re.findall(r'\b([A-Z]{2,5})\b', request.task.upper())
            _skip = _PREPOSITION_SKIP | {"RS", "FOR", "SCORE", "RANK", "WHAT", "THE", "AND", "NOW",
                      "TOP", "PULL", "GET", "SHOW", "LIST", "CHECK", "FIND",
                      "STOCK", "STOCKS", "LEADER", "LEADERS"}
            _candidate = [t for t in _candidate if t not in _skip]
            if _candidate:
                return await self._handle_single_score(request)
            return await self._handle_rs_query(request)

        if any(k in task for k in ["brief", "morning", "evening", "summary", "overview"]):
            return await self._handle_briefing_query(request)

        if any(k in task for k in ["pullback", "pull back", "10ma", "20ma", "50ma", "ema", "sma", "moving average", "testing ma", "near ma"]):
            return await self._handle_pullback_query(request)

        if any(k in task for k in [
            "fundamental", "earnings growth", "eps growth", "sales growth",
            "revenue growth", "canslim", "o'neil", "oneill", "quarterly eps",
            "quarterly revenue", "gross margin", "income statement",
        ]):
            return await self._handle_fundamentals_query(request)

        # "research MRNA" / "look up AAPL" — single-ticker full analysis via market agent
        if any(k in task for k in ["research ", "look up ", "lookup ", "analyse ", "analyze "]):
            import re as _re
            _cands = _re.findall(r'\b([A-Z]{2,5})\b', request.task.upper())
            _skip = _PREPOSITION_SKIP | {"RS", "FOR", "AND", "THE", "GET", "SHOW",
                                         "LOOK", "ANALYSE", "ANALYZE", "RESEARCH"}
            if any(t for t in _cands if t not in _skip):
                return await self._handle_single_score(request)

        if any(k in task for k in [
            "screener", "screen for", "find top", "best stocks with",
            "filter stocks", "composite score", "quality stocks", "fundamental stocks",
        ]):
            return await self._handle_screener_query(request)

        # Trading config — position sizing, safeguards, account parameters
        if any(k in task for k in [
            "position size", "max position", "position sizing", "risk per trade",
            "trading config", "trading rules", "trading parameters", "trading setup",
            "account size", "how much risk", "risk amount", "dollar risk",
            "safeguard", "circuit breaker", "daily loss limit", "loss limit",
            "how many positions", "max concurrent", "entry slippage",
            "how does trading work", "trading system", "what are the rules",
        ]):
            return await self._handle_trading_config(request)

        # General: let Claude decide what data to pull
        return await self._handle_general(request)

    async def _handle_trading_config(self, request: AgentRequest) -> AgentResponse:
        """Return live trading configuration drawn directly from constants.py and the DB."""
        from agents.market_intelligence.constants import (
            ACCOUNT_SIZE, RISK_PCT, MAX_POSITION_PCT,
            MAX_CONCURRENT_LIVE_POSITIONS, DAILY_LOSS_LIMIT_PCT,
            CIRCUIT_BREAKER_CONSEC_LOSSES,
            LIVE_TRADING_ENABLED, current_account_mode,
        )
        from agents.market_intelligence import execution_client as alpaca  # facade (#256 W1-s2): same read names, body unchanged
        from agents.market_intelligence.db import get_latest_regime

        regime = await get_latest_regime()
        qqq_bullish = regime.get("qqq_ema_bullish") if regime else None
        active_risk_pct = RISK_PCT if qqq_bullish is not False else RISK_PCT * 0.5

        # Display equity sourced from the live broker — what the gates ACTUALLY
        # use (sizing path reads alpaca.get_account()["equity"] at order-prep
        # time, not the ACCOUNT_SIZE constant). On a $10K live account, the old
        # constant-based display read $100K — wrong by 10×.
        equity = ACCOUNT_SIZE
        equity_source = "constant (broker fetch failed)"
        try:
            account = await alpaca.get_account()
            equity = float(account["equity"])
            equity_source = "broker (live)"
        except Exception as e:
            logger.warning(f"trading_config: broker equity fetch failed, falling back to constant: {e}")

        risk_dollars = round(equity * active_risk_pct)
        max_pos_dollars = round(equity * MAX_POSITION_PCT)
        daily_loss_dollars = round(equity * DAILY_LOSS_LIMIT_PCT)

        is_paper = current_account_mode() == "paper"
        if not LIVE_TRADING_ENABLED:
            mode = "DISABLED"
        elif is_paper:
            mode = "PAPER"
        else:
            mode = "LIVE-$"
        qqq_gate = "full risk" if qqq_bullish is not False else "half risk (QQQ 10EMA < 20EMA)"

        lines = [
            f"*Trading Configuration — {mode} mode*\n",
            "*Account*",
            f"  Equity:             ${equity:,.2f} _{equity_source}_",
            f"  Mode:               {'💰 LIVE-$' if (LIVE_TRADING_ENABLED and not is_paper) else ('📄 Paper (Alpaca)' if LIVE_TRADING_ENABLED else '⚫ Trading disabled')}",
            "",
            "*Position Sizing (per trade)*",
            f"  Risk per trade:     {RISK_PCT*100:.0f}% = ${risk_dollars:,}",
            f"  QQQ EMA gate:       {qqq_gate}",
            f"  Active risk:        ${round(equity * active_risk_pct):,}/trade right now",
            f"  Max position size:  {MAX_POSITION_PCT*100:.0f}% = ${max_pos_dollars:,}",
            f"  Sizing formula:     shares = risk_$ / (entry - stop)",
            "",
            "*Safeguards*",
            f"  Max open positions: {MAX_CONCURRENT_LIVE_POSITIONS} (shared MAGNA53 + 9M EP)",
            f"  Daily loss limit:   {DAILY_LOSS_LIMIT_PCT*100:.0f}% = ${daily_loss_dollars:,}",
            f"  Circuit breaker:    pause after {CIRCUIT_BREAKER_CONSEC_LOSSES} consecutive losses",
            "",
            "*MAGNA53 EP Entry Filters*",
            "  Min gap:            8%",
            "  Min price:          $5.00",
            "  Min ADV:            $1M median 20-day",
            "  Max ATR%:           15%",
            "  Min market cap:     $500M",
            "  Max stop width:     1.5× ATR-14",
            "  EP cooldown:        60 days same ticker",
            "",
            "*9M EP Entry Filters*",
            "  Volume threshold:   8.9M actual / 12M projected",
            "  Min price:          $3.00",
            "  Stop anchor:        prior day's low (breakout wall)",
            "  Max stop width:     15% of entry price",
            "  Sugar baby gate:    close in top 25% of range + green",
        ]
        return self._ok(request, "\n".join(lines))

    async def _handle_system_review(self, request: AgentRequest) -> AgentResponse:
        """Run the weekly self-audit on demand. Sends Telegram digest + persists row."""
        from agents.market_intelligence.system_review import run_weekly_review
        try:
            review = await run_weekly_review(window_days=7)
            suggestions = review.get("suggestions") or []
            summary = (
                f"System review sent — regime={review.get('regime')}, "
                f"{len(suggestions)} suggestion(s). See Telegram for full digest."
            )
            return self._ok(request, result=summary)
        except Exception as e:
            logger.exception(f"System review failed: {e}")
            return self._error(request, f"System review failed: {e}")

    async def _handle_audit_topic(self, request: AgentRequest) -> AgentResponse:
        """`/audit <topic>` — on-demand invariant + metric scan for a slice.

        Topics: `cooldowns`, `themes`, `skips`, `positions`, `feed`, `9m`,
        `job_runs`, `all`. Bare `/audit` defaults to `all`. Same diagnostic
        body as the scheduled scans; results emit Telegram on L1/L2 breach,
        audit-only on L3. `job_runs` returns a text report (no L1/L2 emission).
        """
        from agents.market_intelligence.system_audit import run_topic_audit
        raw = request.task.strip()
        parts = raw.split(maxsplit=1)
        topic = parts[1].strip().lower() if len(parts) == 2 else "all"
        try:
            result = await run_topic_audit(topic)
            if result.get("error"):
                valid = ", ".join(result.get("valid") or [])
                return self._ok(
                    request,
                    result=f"Unknown audit topic `{topic}`. Valid topics: `{valid}`.",
                )
            if result.get("report"):
                return self._ok(request, result=result["report"])
            l1 = result.get("l1", 0)
            l2 = result.get("l2", 0)
            l3 = result.get("l3", 0)
            summary = (
                f"Audit `{topic}` complete — {l1} L1 / {l2} L2 / {l3} L3 drift. "
                f"L1/L2 alerts (if any) sent to Telegram."
            )
            return self._ok(request, result=summary)
        except Exception as e:
            logger.exception(f"Audit topic failed: {e}")
            return self._error(request, f"Audit failed: {e}")

    async def _handle_dryrun(self, request: AgentRequest) -> AgentResponse:
        """`/dryrun` — pre-flight check.

        Surfaces broker account block (mode/equity) plus, for
        every trade row inserted today, the stored spec recomputed against
        current equity. The recompute exposes sizing drift if the account
        has moved since the row was written — the moment that matters most
        is the day after a flip, when stored specs were sized at $100K
        paper but live equity is now $10K.

        Read-only: never submits. Idempotent.
        """
        import math
        from datetime import date as _date

        from agents.market_intelligence import execution_client as alpaca  # facade (#256 W1-s2): same read names, body unchanged
        from agents.market_intelligence.constants import (
            current_account_mode, mode_prefix,
        )
        from agents.market_intelligence.db import get_pool
        from zoneinfo import ZoneInfo

        _ET = ZoneInfo("America/New_York")
        from datetime import datetime as _dt
        today = _dt.now(_ET).date()
        mode = current_account_mode()

        # Account block — fail-soft so /dryrun stays useful even if broker
        # is unreachable (e.g. weekend Alpaca maintenance).
        equity: float | None = None
        buying_power: float | None = None
        broker_err: str | None = None
        try:
            account = await alpaca.get_account()
            equity = float(account["equity"])
            buying_power = float(account["buying_power"])
        except Exception as e:
            logger.warning(f"/dryrun: broker account fetch failed: {e}")
            broker_err = str(e)

        # mode-ok (#444 mode-label sweep): this is a boot/status-style audit
        # header spanning ALL strategies/rows for the day, not one owning
        # strategy's signal — legitimately global, like /status. Each row
        # below already renders its OWN stored account_mode (`row_mode`,
        # see the `[{sig}/{row_mode}]` head a few lines down), so per-trade
        # mode is never lost — only the header banner stays global.
        lines = [f"{mode_prefix()}*Pre-flight `/dryrun` — {today.isoformat()}*", ""]
        lines.append("*Account*")
        lines.append(f"  Mode:           `{mode}`")
        if broker_err:
            lines.append(f"  Equity:         _broker fetch failed: {broker_err}_")
        else:
            lines.append(f"  Equity:         ${equity:,.2f}")
            lines.append(f"  Buying power:   ${buying_power:,.2f}")
        lines.append("")

        # Today's trades — any status, including pending/skipped/blocked rows
        # (skipped rows still show why a candidate didn't enter).
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, ticker, signal_type, status, entry_price, stop_price,
                       entry_shares, risk_dollars, position_size, account_mode,
                       skip_reason
                FROM mi_live_trades
                WHERE alert_date = $1
                ORDER BY id ASC
                """,
                today,
            )

        if not rows:
            lines.append("_No alert rows today yet._")
            return self._ok(request, "\n".join(lines))

        lines.append(f"*Today's trade rows ({len(rows)})*")
        # Risk pct read at compute time (matches prepare_orb_order). 1% default;
        # halved when QQQ EMA bearish — surface that gate in the output.
        from agents.market_intelligence.constants import RISK_PCT
        from agents.market_intelligence.db import get_latest_regime
        regime = await get_latest_regime()
        qqq_bullish = regime.get("qqq_ema_bullish") if regime else None
        active_risk_pct = RISK_PCT if qqq_bullish is not False else RISK_PCT * 0.5
        if equity is not None:
            lines.append(
                f"  _Recompute basis: equity=${equity:,.0f} × "
                f"{active_risk_pct*100:.2f}% = ${equity*active_risk_pct:,.0f} risk/trade_"
            )
        lines.append("")
        for r in rows:
            ticker = r["ticker"]
            status = r["status"]
            entry = r["entry_price"]
            stop = r["stop_price"]
            stored_shares = int(r["entry_shares"] or 0)
            stored_risk = float(r["risk_dollars"] or 0)
            stored_pos = float(r["position_size"] or 0)
            row_mode = r["account_mode"] or "?"
            sig = r["signal_type"] or "?"

            head = f"  `{ticker}` [{sig}/{row_mode}] {status}"
            lines.append(head)
            if entry and stop and entry > stop:
                lines.append(
                    f"      stored: entry=${entry:.2f} stop=${stop:.2f} "
                    f"shares={stored_shares} risk=${stored_risk:,.0f} "
                    f"pos=${stored_pos:,.0f}"
                )
                if equity is not None:
                    risk_per_share = float(entry) - float(stop)
                    hyp_risk = equity * active_risk_pct
                    hyp_shares = math.floor(hyp_risk / risk_per_share) if risk_per_share > 0 else 0
                    # 20% of equity position cap
                    cap_shares = math.floor((equity * 0.20) / float(entry)) if entry > 0 else 0
                    if cap_shares > 0:
                        hyp_shares = min(hyp_shares, cap_shares)
                    hyp_pos = hyp_shares * float(entry)
                    diff = hyp_shares - stored_shares
                    diff_str = f"{diff:+d}" if diff else "0"
                    lines.append(
                        f"      @ now:  shares={hyp_shares} ({diff_str}) "
                        f"risk=${hyp_shares * risk_per_share:,.0f} pos=${hyp_pos:,.0f}"
                    )
            elif r["skip_reason"]:
                lines.append(f"      skip: {r['skip_reason']}")

        return self._ok(request, "\n".join(lines))

    async def _handle_strategy_command(self, request: AgentRequest) -> AgentResponse:
        """`/strategy` (list) or `/strategy <id> [action]` (detail / mutate).

        Actions: enable, disable, promote, demote. Promote enforces
        verdict.eligible — see strategies/telegram.py.

        A MUTATION ACTS ONLY ON HIS TYPED COMMAND (#312 round 3, his ruling 2026-11-07
        "Close it"). This handler is reached by the slash dispatch AND the plain-text route
        (`strategy <id> demote`, `strategy: <id> enable`), and both are reachable from the
        orchestrator's `call_market_agent` tool with his user id — so the request's origin
        marker decides, not the text or the user: the typed CommandHandler stamps
        `context.origin = "operator_command"`, the orchestrator's tool path always overwrites
        it to `"chat_tool"`, and `handle_strategy_action` refuses anything else (a missing
        marker included), moving nothing and writing `strategy_command_refused`. The list
        and detail views answer every route.
        """
        from agents.market_intelligence.strategies.telegram import (
            handle_strategies_command,
            handle_strategy_action,
        )
        from shared.models import request_origin
        import re as _re
        raw = request.task.strip()
        # Strip leading `/strategy` or `strategy` (colon or whitespace) and dispatch on body.
        # Empty body → list view; otherwise → detail/mutate.
        body = _re.sub(r'^\s*/?strategy(?:[:\s]+|$)', '', raw, count=1, flags=_re.IGNORECASE).strip()
        try:
            if not body:
                return self._ok(request, result=await handle_strategies_command())
            return self._ok(request, result=await handle_strategy_action(
                body, origin=request_origin(request.context), user_id=request.user_id))
        except Exception as e:
            logger.exception(f"Strategy command failed: {e}")
            return self._error(request, f"Strategy command failed: {e}")

    async def _handle_pause_command(self, request: AgentRequest) -> AgentResponse:
        """`/pause` halts ALL new real-money entries; `/resume` lifts it (#345).

        DB-backed runtime halt (mi_safeguard_state) — read per-entry by
        `_check_safeguards`, so it takes effect on the NEXT entry with no redeploy.
        Sets the state, then READS IT BACK and reports the ACTUAL stored value — a
        silent upsert failure must never be reported as success (advisor 2026-06-19).

        `/resume` ACTS ONLY ON HIS TYPED COMMAND (#312 round 4, his ruling 2026-11-07): lifting the
        halt lets real money move again, so the chat assistant's `call_market_agent` tool — which
        reaches this handler by `/resume` AND by the bare word `resume` (the exact-match route in
        `execute_task`) with his user id — is refused on the request's origin
        (`_refuse_unless_typed`): nothing changes, an `operator_command_refused` row is written.
        `/pause` stays open to every route: halting is the safe direction.
        """
        from agents.market_intelligence.db import set_trading_halted, get_manual_halt_state
        # The same normalizer the dispatch uses (a hidden character after the slash must not flip pause into
        # resume — final review 2026-11-08 F1).
        want_halt = _normalize_slash_cmd((request.task.split() or [""])[0]) == "/pause"
        if not want_halt:
            refused = await _refuse_unless_typed(request, "/resume", "lift the real-money trading halt")
            if refused:
                return self._ok(request, result=refused)
        expected = "on" if want_halt else "off"
        try:
            await set_trading_halted(want_halt)
            state = await get_manual_halt_state()  # read-back: report what is ACTUALLY stored
        except Exception as e:
            logger.exception(f"pause/resume command failed: {e}")
            return self._error(
                request,
                f"⚠️ Could not change the trading-halt state: {e}\nState is UNCHANGED — "
                f"re-check with /pause or /resume.",
            )
        if state != expected:
            return self._error(
                request,
                f"⚠️ Halt state did NOT change as expected (wanted `{expected}`, reads "
                f"`{state}`). If unreadable, the real-money path is failing SAFE (blocked). "
                f"Re-check with /pause or /resume.",
            )
        if want_halt:
            # Cancel resting (unfilled) real-money entry brackets so a mid-morning
            # /pause stops fills-already-in-flight, not just NEW orders (#345 advisor
            # #2). Reuses the proven 10:00/EOD cancel path, scoped to the live account;
            # the 10:00 ET cleanup remains the backstop. If the cancel fails, the halt
            # is still ON (new entries blocked) — surfaced honestly, not silent.
            cancelled = None
            try:
                from agents.market_intelligence import execution_client as _ec
                cancelled = await _ec.cancel_unfilled_entries(
                    reason="manual /pause", account_mode="live"
                )
            except Exception as e:
                logger.error(f"/pause: resting-entry cancel failed (halt still ON): {e}")
            cancel_line = (
                f"Cancelled {cancelled} resting real-money entry order(s)."
                if cancelled is not None else
                "⚠️ Resting-entry cancel FAILED — halt is ON (new entries blocked); "
                "cancel manually or rely on the 10:00 ET cleanup backstop."
            )
            return self._ok(request, result=(
                "⏸️ *Real-money trading PAUSED* (#345).\n"
                f"{cancel_line}\n"
                "Blocks ALL new LIVE-account entries (incl. staged-paper proposals). "
                "Open positions are untouched — they keep their resting broker stops.\n"
                "Send `/resume` to lift."
            ))
        return self._ok(request, result=(
            "▶️ *Real-money trading RESUMED.*\n"
            "New LIVE-account entries can fire again (subject to all other safeguards)."
        ))

    async def _handle_data_refresh(self, request: AgentRequest) -> AgentResponse:
        """Kick off regime + RS + theme engines in the background and return immediately."""
        task_lower = request.task.lower()
        wants_brief = any(k in task_lower for k in ["brief", "send", "briefing"])
        wants_morning = any(k in task_lower for k in ["morning", "pre-market"])

        async def _run():
            try:
                logger.info("Background data refresh starting...")
                await run_regime_engine()
                await run_rs_engine()
                await run_theme_engine()
                logger.info("Background data refresh complete")
                if wants_brief:
                    if wants_morning:
                        await send_morning_briefing()
                    else:
                        await send_evening_briefing()
            except Exception as e:
                logger.error(f"Background data refresh failed: {e}")

        asyncio.create_task(_run())

        if wants_brief:
            return self._ok(request, result="Data refresh running — briefing will arrive in Telegram in a few minutes.")
        return self._ok(request, result="Data refresh running — RS, regime, and themes will be updated in a few minutes.")

    async def _handle_watchlist(self, request: AgentRequest) -> AgentResponse:
        """Manage the overnight watchlist — track/untrack instruments."""
        from agents.market_intelligence.db import (
            get_overnight_watchlist,
            upsert_watchlist_item,
            deactivate_watchlist_item,
        )
        task = request.task.lower()

        # Show watchlist
        if "watchlist" in task or "overnight watch" in task:
            items = await get_overnight_watchlist(active_only=False)
            if not items:
                return self._ok(request, result="Overnight watchlist is empty.")
            lines = ["*Overnight Watchlist*"]
            for i in items:
                status = "✓" if i["active"] else "✗"
                lines.append(f"{status} `{i['symbol']}` {i['display_name']} — threshold {i['threshold_pct']}% ({i['category']}) {i.get('notes', '')}")
            return self._ok(request, result="\n".join(lines))

        # Drop/untrack
        if any(k in task for k in ["untrack", "drop "]):
            # Extract symbol — use Claude to parse, or simple heuristic
            # Look for known symbols or uppercase words
            words = request.task.upper().split()
            symbol = None
            # Common mappings
            name_to_symbol = {
                "OIL": "CL=F", "CRUDE": "CL=F", "BITCOIN": "BTC-USD", "BTC": "BTC-USD",
                "GOLD": "GC=F", "VIX": "^VIX", "SPY": "SPY", "NASDAQ": "QQQ",
            }
            for w in words:
                if w in name_to_symbol:
                    symbol = name_to_symbol[w]
                    break
                if "=" in w or w.startswith("^") or "-" in w:
                    symbol = w
                    break
            if symbol:
                found = await deactivate_watchlist_item(symbol)
                if found:
                    return self._ok(request, result=f"Removed `{symbol}` from overnight watchlist.")
                return self._ok(request, result=f"Symbol `{symbol}` not found in watchlist.")
            return self._ok(request, result="Couldn't identify which instrument to remove. Try: 'drop oil' or 'untrack BTC-USD'")

        # Track new instrument
        if "track " in task:
            words = request.task.split()
            name_to_symbol = {
                "oil": ("CL=F", "Crude Oil", 3.0, "commodity"),
                "crude": ("CL=F", "Crude Oil", 3.0, "commodity"),
                "bitcoin": ("BTC-USD", "Bitcoin", 5.0, "crypto"),
                "btc": ("BTC-USD", "Bitcoin", 5.0, "crypto"),
                "gold": ("GC=F", "Gold", 2.0, "commodity"),
                "silver": ("SI=F", "Silver", 3.0, "commodity"),
                "bonds": ("^TNX", "10Y Treasury Yield", 3.0, "rates"),
                "treasury": ("^TNX", "10Y Treasury Yield", 3.0, "rates"),
                "dollar": ("DX-Y.NYB", "US Dollar Index", 1.0, "currency"),
                "euro": ("EURUSD=X", "EUR/USD", 1.0, "currency"),
                "natural gas": ("NG=F", "Natural Gas", 5.0, "commodity"),
                "gas": ("NG=F", "Natural Gas", 5.0, "commodity"),
            }
            # Try to find threshold in the message (e.g., "track bitcoin with 5% threshold")
            import re
            threshold_match = re.search(r'(\d+(?:\.\d+)?)\s*%', request.task)
            custom_threshold = float(threshold_match.group(1)) if threshold_match else None

            # Try to match a known name
            task_lower = task
            matched = None
            for name, info in name_to_symbol.items():
                if name in task_lower:
                    matched = info
                    break

            if matched:
                symbol, display, default_thresh, cat = matched
                thresh = custom_threshold or default_thresh
                # Extract notes if "because" or "note:" is in the message
                notes = ""
                for marker in ["because ", "note: ", "reason: "]:
                    if marker in task_lower:
                        notes = request.task[task_lower.index(marker) + len(marker):].strip()
                        break
                await upsert_watchlist_item(symbol, display, thresh, cat, notes)
                return self._ok(request, result=f"Added `{symbol}` ({display}) to overnight watchlist — threshold {thresh}%{' — ' + notes if notes else ''}")

            return self._ok(request, result="Couldn't identify the instrument. Try: 'track bitcoin', 'track gold', 'track oil', or specify a Yahoo Finance symbol.")

        return self._ok(request, result="Use: 'show watchlist', 'track bitcoin with 5% threshold', or 'drop oil'")

    async def _handle_theme_exclusion(self, request: AgentRequest) -> AgentResponse:
        """
        Manage persistent theme-level ticker exclusions.
        Once excluded, a ticker will never re-enter that theme regardless of RS or Haiku decisions.

        Commands:
          "exclude CAR from [theme name]" — add exclusion
          "remove exclusion CAR from [theme name]" — undo exclusion
          "list exclusions" / "show theme exclusions" — list all
        """
        import re as _re
        task = request.task.lower()
        task_orig = request.task

        # List exclusions
        if any(k in task for k in ["list exclusions", "show exclusions", "theme exclusions"]):
            rows = await list_theme_exclusions()
            if not rows:
                return self._ok(request, result="No theme exclusions set.")
            lines = ["*Persistent Theme Exclusions*"]
            for r in rows:
                lines.append(f"• `{r['ticker']}` excluded from _{r['theme_name']}_ — {r['reason'] or 'manual'}")
            return self._ok(request, result="\n".join(lines))

        # Extract ticker — first 2-5 letter uppercase word that looks like a ticker
        tickers_found = _re.findall(r'\b([A-Z]{2,5})\b', task_orig.upper())
        skip = _PREPOSITION_SKIP | {"EXCLUDE", "REMOVE", "FROM", "THEME", "BAN", "KICK", "LIST", "SHOW"}
        ticker = next((t for t in tickers_found if t not in skip), None)
        if not ticker:
            return self._ok(request, result="Couldn't identify a ticker. Try: 'exclude CAR from [theme name]'")

        # Check if this is a removal
        is_removal = any(k in task for k in ["remove exclusion", "unexclude", "allow back", "undo exclusion"])

        # Extract theme name — everything after "from" (or "from theme")
        theme_name = ""
        m = _re.search(r'\bfrom(?:\s+theme)?\s+(.+)', task_orig, _re.IGNORECASE)
        if m:
            theme_name = m.group(1).strip()
            # Remove any trailing punctuation
            theme_name = theme_name.rstrip(".,!?")

        if not theme_name:
            return self._ok(request, result=f"Couldn't extract theme name. Try: 'exclude {ticker} from [exact theme name]'")

        if is_removal:
            removed = await remove_theme_exclusion(ticker, theme_name)
            if removed:
                return self._ok(request, result=f"Exclusion lifted: `{ticker}` can now re-enter _{theme_name}_.")
            return self._ok(request, result=f"No exclusion found for `{ticker}` in _{theme_name}_.")
        else:
            reason = f"manually excluded by user"
            await add_theme_exclusion(ticker, theme_name, reason)
            return self._ok(
                request,
                result=(
                    f"Done. `{ticker}` is now permanently excluded from _{theme_name}_.\n"
                    f"It will be stripped on the next theme engine run and can never re-enter that theme.\n"
                    f"To undo: 'remove exclusion {ticker} from {theme_name}'"
                ),
            )

    async def _handle_theme_assign(self, request: AgentRequest) -> AgentResponse:
        """Manual theme membership override — /theme assign TICKER THEME_NAME.

        Bypasses the assignment LLM + post-validation. Used when the automated
        pipeline misses obvious matches (5/9 incident: MU/SNDK/MRAM/SIMO not
        anchored to AI Memory & Storage despite top-30 RS, MXL not anchored
        to optical theme despite advisor verdict). DISTINCT-merges into
        today's mi_themes row, lifts any active cooldown for that pair,
        emits theme_manual_assignment audit event.

        Usage:
          /theme assign MU AI Memory & Storage
          theme assign MXL AI Datacenter Optical Transceivers & Components
        """
        import re as _re
        task_orig = request.task

        # Strip the leading command, leaving "TICKER THEME_NAME"
        body = _re.sub(r'^\s*/?theme\s+assign\s+', '', task_orig, count=1, flags=_re.IGNORECASE).strip()
        if not body:
            return self._ok(request, result=(
                "Usage: `/theme assign TICKER THEME_NAME`\n"
                "Example: `/theme assign MU AI Memory & Storage`"
            ))

        # First token = ticker, rest = theme name
        parts = body.split(None, 1)
        if len(parts) < 2:
            return self._ok(request, result=(
                "Need both a ticker and a theme name.\n"
                "Example: `/theme assign MU AI Memory & Storage`"
            ))
        ticker_raw, theme_name = parts
        ticker = ticker_raw.upper().strip(",.'\"")
        theme_name = theme_name.strip().rstrip(".,!?")

        if not _re.fullmatch(r'[A-Z]{1,6}', ticker):
            return self._ok(request, result=f"Couldn't parse ticker `{ticker_raw}` — expected 1-6 uppercase letters.")

        try:
            result = await assign_ticker_to_theme(ticker, theme_name)
        except Exception as e:
            logger.warning(f"/assigntheme: assign_ticker_to_theme({ticker}, {theme_name!r}) failed: {e}")
            return self._ok(request, result=f"Assignment failed: {type(e).__name__}: {e}")

        if not result["matched"]:
            return self._ok(request, result=(
                f"No active theme named _{theme_name}_ for today. Check the exact name "
                f"via `themes` or `/themes` — must match including punctuation."
            ))
        before = result["before"]
        after = result["after"]
        if ticker in before:
            return self._ok(request, result=f"`{ticker}` is already in _{theme_name}_.")
        lifted_note = " (active cooldown lifted)" if result["lifted_cooldown"] else ""
        return self._ok(request, result=(
            f"Done. `{ticker}` added to _{theme_name}_{lifted_note}.\n"
            f"Members now: {', '.join(after)} ({len(after)} stocks)\n"
            f"Tomorrow's nightly Haiku validation will revalidate; if it strips "
            f"`{ticker}`, that's a Haiku validator misfire — reassign or file the "
            f"audit row."
        ))

    async def _handle_parabolic_exclusion(self, request: AgentRequest) -> AgentResponse:
        """Manage parabolic-short exclusions (manual operator overrides).

        Commands (slash or natural):
          /parabolic exclude OGN buyout
          /parabolic include OGN
          /parabolic exclusions
          parabolic exclude OGN buyout
        """
        import re as _re
        task_orig = request.task
        # Strip leading slash command if present.
        body = _re.sub(r'^\s*/?parabolic\s*', '', task_orig, count=1, flags=_re.IGNORECASE).strip()
        body_lower = body.lower()

        # List
        if not body_lower or body_lower in {"exclusions", "list", "list exclusions", "show exclusions"}:
            rows = await list_parabolic_exclusions()
            if not rows:
                return self._ok(request, result="No parabolic-short exclusions set.")
            from agents.market_intelligence.collector import et_today
            today = et_today()
            lines = ["*Parabolic-short Exclusions*"]
            for r in rows:
                until = r.get("excluded_until")
                if until is None:
                    status = "permanent"
                elif until < today:
                    status = f"expired {until.isoformat()}"
                else:
                    status = f"until {until.isoformat()}"
                lines.append(
                    f"• `{r['ticker']}` [{r['source']}] — {r['reason']} _({status})_"
                )
            return self._ok(request, result="\n".join(lines))

        # Match "include" / "unexclude" / "remove" as either bare keyword or
        # prefix-with-args. `startswith("include ")` alone misses bare-form.
        is_removal = (
            body_lower in {"include", "unexclude", "remove"}
            or body_lower.startswith(("include ", "unexclude ", "remove "))
        )
        if is_removal:
            cands = _re.findall(r'\b([A-Z]{2,5})\b', body.upper())
            skip = _PREPOSITION_SKIP | {"INCLUDE", "UNEXCLUDE", "REMOVE", "EXCLUSION"}
            ticker = next((t for t in cands if t not in skip), None)
            if not ticker:
                return self._ok(request, result="Usage: `/parabolic include TICKER`")
            removed = await remove_parabolic_exclusion(ticker)
            # Write a `manual_keep` sentinel so the next news_check skips this
            # ticker entirely instead of re-running Perplexity and re-excluding
            # under `news_check`. Without this, `/parabolic include` would only
            # silence the alert until the next nightly scan.
            await add_parabolic_exclusion(
                ticker, source="manual_keep",
                reason="operator override — do not auto-exclude",
                excluded_until=None,
            )
            base = f"Removed `{ticker}` from parabolic exclusions." if removed \
                else f"No active exclusion was set for `{ticker}`."
            return self._ok(
                request,
                result=(
                    f"{base}\n"
                    f"Future news-checks will skip `{ticker}` (manual override).\n"
                    f"To re-enable auto-exclusion: `/parabolic exclude {ticker} <reason>`"
                ),
            )

        # Add — first uppercase ticker, rest of message is the reason
        if body_lower.startswith("exclude "):
            body = body[len("exclude "):].strip()
        cands = _re.findall(r'\b([A-Z]{2,5})\b', body.upper())
        skip = _PREPOSITION_SKIP | {"EXCLUDE", "PARABOLIC"}
        ticker = next((t for t in cands if t not in skip), None)
        if not ticker:
            return self._ok(
                request,
                result="Usage: `/parabolic exclude TICKER reason` (e.g. `/parabolic exclude OGN buyout by Bidder Inc`)",
            )
        # Reason = body with the ticker token stripped
        reason = _re.sub(rf'\b{ticker}\b', '', body, flags=_re.IGNORECASE).strip()
        reason = reason or "manual exclusion"
        # Clear any prior `manual_keep` so this manual ban actually takes effect
        # (manual_keep has higher precedence than manual in the active lookup).
        await remove_parabolic_exclusion(ticker, source="manual_keep")
        await add_parabolic_exclusion(
            ticker, source="manual", reason=reason, excluded_until=None,
        )
        return self._ok(
            request,
            result=(
                f"Excluded `{ticker}` from parabolic-short scans (permanent).\n"
                f"Reason: {reason}\n"
                f"To undo: `/parabolic include {ticker}`"
            ),
        )

    async def _handle_restore_themes(self, request: AgentRequest) -> AgentResponse:
        """
        Full recovery from auto-validation accumulating exclusions and retiring themes.
        Clears all auto-generated exclusions + unretires recently retired themes.
        Follow with 'rerun theme engine' to re-score.
        """
        from datetime import timedelta
        today = et_today()
        # Look back 5 days to catch all nightly validation damage since feature was added
        since = today - timedelta(days=5)
        result = await restore_recently_retired_themes(since)
        themes = result["themes_restored"]
        exclusions = result["exclusions_cleared"]
        if themes == 0 and exclusions == 0:
            return self._ok(request, result="Nothing to restore — no retired themes or auto-exclusions found in the last 5 days.")
        return self._ok(
            request,
            result=(
                f"Recovery complete:\n"
                f"• {exclusions} auto-generated theme exclusions cleared\n"
                f"• {themes} incorrectly retired themes restored to prior state\n\n"
                f"Run 'rerun theme engine' to re-score everything with today's RS data."
            ),
        )

    async def _handle_audit_log(self, request: AgentRequest) -> AgentResponse:
        """
        Fetch and display recent critical events from the audit log.
        Commands:
          "audit log" / "show logs" — last 20 events (48h)
          "advisor log" — only advisor_call events
          "show logs 7d" — last 7 days
        """
        import re as _re
        task = request.task.lower()

        # Parse optional time window (e.g. "7d", "24h")
        since_hours = 48
        m = _re.search(r'(\d+)\s*d\b', task)
        if m:
            since_hours = int(m.group(1)) * 24
        else:
            m = _re.search(r'(\d+)\s*h\b', task)
            if m:
                since_hours = int(m.group(1))

        # Filter by event type if specified
        event_type = None
        if "advisor" in task:
            event_type = "advisor_call"
        elif "discover" in task or "new theme" in task:
            event_type = "theme_discovered"
        elif "retire" in task:
            event_type = "theme_retired"
        elif "stage" in task:
            event_type = "stage_change"
        elif "exclusion" in task or "excluded" in task:
            event_type = "theme_excluded"
        elif "deterior" in task:
            # #479: per-name RS deterioration collapsed out of the nightly
            # state-change message — "audit log deterioration" is its on-demand home.
            event_type = "rs_deterioration"
        elif "ma break" in task or "ma_break" in task:
            # #479: MA breaks collapsed the same way — "audit log ma breaks".
            event_type = "ma_break"
        elif "churn" in task:
            # #479: composition adds/prunes + nascent churn roll-up.
            event_type = "theme_composition_churn"
        elif "orb" in task:
            event_type = "orb_triggered"
        event_type_like = None
        if "error" in task or "fail" in task:
            event_type_like = "%error%"  # matches validation_error, assignment_error, discovery_error
        # Transient LLM API failures (validation_api_failure / assignment_api_failure /
        # discovery_api_failure) don't end in `_error` so they don't match above —
        # they're visible in the morning-briefing banner instead. Data/broker-API
        # failure rows (api_failure_<provider>) are merged in below (Fix-1).

        rows = await get_audit_log(limit=25, event_type=event_type, event_type_like=event_type_like, since_hours=since_hours)
        if event_type_like == "%error%":
            # RED-3b follow-up (2026-07-13): `drawdown_check_unavailable` carries no "error"
            # substring, so the fail-open drawdown-breaker marker was invisible to `show errors`
            # (the nightly alert path fetches it exact-type; this mirrors that here). Merge + resort.
            dd_rows = await get_audit_log(
                limit=25, event_type="drawdown_check_unavailable", since_hours=since_hours)
            # Fix-1 (2026-07-14): data/broker-API failure rows (api_failure_<provider>,
            # #380) carry no "error" substring either. Now that TRANSIENT ones are
            # audit-only (no Telegram), `show errors` is the on-demand pull surface
            # for them — merge them in so the downgrade never hides a failure.
            api_rows = await get_audit_log(
                limit=25, event_type_like="api_failure_%", since_hours=since_hours)
            # #635 F5 (2026-09-30): the nightly digest now names `*_failed` events that have no
            # page of their own and tells the operator to type `show errors` — which never
            # listed them (no "error" in the name). Merge them here so that line is followable.
            failed_rows = await get_audit_log(
                limit=25, event_type_like=NIGHTLY_SWEEP_FAILED_LIKE, since_hours=since_hours)
            if dd_rows or api_rows or failed_rows:
                merged = {r["id"]: r for r in rows + dd_rows + api_rows + failed_rows}
                rows = sorted(merged.values(), key=lambda r: r["created_at"], reverse=True)[:25]

        if not rows:
            filter_label = event_type or event_type_like or ""
            label = f"last {since_hours}h" + (f" [{filter_label}]" if filter_label else "")
            return self._ok(request, result=f"No audit log entries in {label}.")

        _TYPE_EMOJI = {
            "advisor_call":          "🤖",
            "theme_discovered":      "🌱",
            "theme_retired":         "🪦",
            "stage_change":          "📈",
            "theme_excluded":        "🚫",
            "ticker_revalidated_out":"🗑️",
            "rs_deterioration":      "📉",
            "ma_break":              "🔻",
            "theme_composition_churn": "🔄",
            "validation_error":      "🔴",
            "assignment_error":      "🔴",
            "discovery_error":       "🔴",
            "theme_engine_aborted":  "🔴",
            "ep_alert":              "⚡",
            "orb_triggered":         "🎯",
            "orb_filtered":          "⊘",
            "orb_bar_miss":          "⏳",
            "orb_bar_fetched":       "📊",
            "orb_no_bar":            "❌",
            "orb_order_placed":      "✅",
            "orb_order_failed":      "🚨",
        }

        filter_label = event_type or event_type_like or ""
        lines = [f"*Audit Log* — last {since_hours}h{' · ' + filter_label if filter_label else ''}"]
        for r in rows:
            ts = r["created_at"].strftime("%m/%d %H:%M")
            emoji = _TYPE_EMOJI.get(r["event_type"], "•")
            lines.append(f"{emoji} `{ts}` {r['summary']}")

        # If asking for advisor log, show detail for each entry
        if event_type == "advisor_call" and len(rows) <= 10:
            lines = [f"*Advisor Log* — last {since_hours}h"]
            for r in rows:
                ts = r["created_at"].strftime("%m/%d %H:%M")
                detail = r.get("detail", "")
                # Extract verdict from detail (after "Verdict:")
                verdict = ""
                if "Verdict:" in detail:
                    verdict = detail.split("Verdict:")[-1].strip()[:300]
                lines.append(f"\n`{ts}` 🤖 *{r['summary'][:80]}*")
                if verdict:
                    lines.append(f"_{verdict}_")

        return self._ok(request, result="\n".join(lines))

    async def _handle_9m_ep_query(self, request: AgentRequest) -> AgentResponse:
        """Show today's 9M EP intraday detections and pending Day 2 sugar babies."""
        import asyncio as _asyncio
        from datetime import timedelta
        from agents.market_intelligence.db import (
            get_today_9m_ep_alerts,
            get_all_9m_sugar_babies,
            get_eod_9m_sugar_babies,
        )
        from agents.market_intelligence.collector import et_today, prev_trading_days, last_trading_day

        today = et_today()
        query_date = last_trading_day(today)
        today_str = query_date.isoformat()
        yesterday = prev_trading_days(1, from_date=query_date)[0]
        weekend_note = "" if query_date == today else f"  _(last trading day)_"

        alerts, yday_day2, today_babies = await _asyncio.gather(
            get_today_9m_ep_alerts(today_str),
            get_all_9m_sugar_babies(yesterday),
            get_eod_9m_sugar_babies(today_str),
        )

        lines = [f"*9M EP — {today_str}*{weekend_note}\n"]

        if alerts:
            lines.append(f"*Intraday Detections ({len(alerts)})*")
            for a in alerts:
                vol_m = a["today_volume"] / 1_000_000
                proj = f" (proj {a['projected_vol']/1_000_000:.1f}M)" if a.get("projected_vol") else ""
                kind = " _(pace)_" if a.get("is_anticipation") else ""
                lines.append(
                    f"  🏦 `{a['ticker']}` — {vol_m:.1f}M{proj}{kind} | "
                    f"${a['current_price']:.2f} | +{a['gap_pct']:.1f}%"
                )
        else:
            lines.append(f"No 9M EP detections for {today_str}.")

        from agents.market_intelligence.ninem_detector import _shape_tag

        def _shape_suffix(b: dict) -> str:
            p5 = b.get("prev_5d_pct")
            p20 = b.get("prev_20d_pct")
            tag = _shape_tag(b)
            parts = []
            if p5 is not None:
                parts.append(f"5d {p5:+.0f}%")
            if p20 is not None:
                parts.append(f"20d {p20:+.0f}%")
            if tag:
                parts.append(tag)
            return f" | {' / '.join(parts)}" if parts else ""

        if today_babies:
            lines.append(f"\n*Today's Sugar Babies — Day 2 ORB Candidates ({len(today_babies)})*")
            for b in today_babies:
                vol_m = b["volume"] / 1_000_000
                rp = int(b["close_in_range_pct"] * 100)
                lines.append(
                    f"  🍬 `{b['ticker']}` Vol {vol_m:.1f}M | "
                    f"Close ${b['close_price']:.2f} | Range {rp}% | Stop ${b['low_price']:.2f}"
                    f"{_shape_suffix(b)}"
                )

        if yday_day2:
            status_icon = {"pending": "⏳", "traded": "✅", "skipped": "⏭️"}
            lines.append(f"\n*Yesterday's Day 2 Sugar Babies ({len(yday_day2)})*")
            for b in yday_day2:
                vol_m = b["volume"] / 1_000_000
                icon = status_icon.get(b.get("day2_status") or "", "❓")
                lines.append(
                    f"  🍬 {icon} `{b['ticker']}` Vol {vol_m:.1f}M | "
                    f"Stop ${b['low_price']:.2f}{_shape_suffix(b)}"
                )

        return self._ok(request, result="\n".join(lines))

    async def _handle_flag_query(self, request: AgentRequest) -> AgentResponse:
        """Continuation Flag detector — combined daily stage digest.

        Two modes (2026-05-11 consolidation):
          /flags             → ALL stages (TRIGGERED + COILED + TIGHTENING +
                               WATCH names) for latest scan date
          /flags TICKER      → 14-day stage history for one ticker

        Pre-2026-05-11 had a separate `/flags watch` command for WATCH +
        TIGHTENING; merged into the single default digest since users were
        running both commands consecutively. Backward-compat: "/flags watch"
        still parses (the keyword is ignored — same combined output).

        Scan-date fallback (2026-05-11): if today's scan hasn't run yet
        (flag detector runs at 5:25 PM ET Mon-Fri), the query falls back to
        the most recent scan date that actually has data, tagged in the
        header. Mirrors the latest_market_data_date pattern from /pregame
        and /ep (2026-05-07).

        Trade-idea radar — does NOT auto-enter. User charts and decides.
        """
        import re as _re
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.db import (
            get_flag_candidates_window, get_ticker_flag_history, get_pool,
        )
        # Function-local ON PURPOSE: agent.py is loaded by apollo-execution, flag_detector is not —
        # a module-level import would make the execution container load it (preflight [5n/7]).
        from agents.market_intelligence.flag_detector import (
            board_tightness, post_breakout_label, triggered_bucket_summary, triggered_close_phrase,
            triggered_from_label,
        )

        task = request.task.lower()
        # Single-ticker history mode: `/flags XNDU` or `flags XNDU`
        cands = _re.findall(r'\b([A-Z]{2,5})\b', request.task.upper())
        skip = _PREPOSITION_SKIP | {"FLAGS", "FLAG", "HTF", "COILED", "WATCH",
                                     "SHOW", "TIGHTENING", "TIGHT"}
        ticker = next((t for t in cands if t not in skip), None)
        if ticker:
            rows = await get_ticker_flag_history(ticker, days=14)
            if not rows:
                return self._ok(request, result=f"No flag-detector rows for `{ticker}` in last 14d.")
            lines = [f"🚩 *{ticker} — HTF History (14d)*\n"]
            for r in rows:
                # A base of 5 days or fewer compares its own bars with themselves (r1.00 v1.00).
                tight_s = board_tightness(r, compact=True)
                held = f" (held from {r['held_from_stage']})" if r.get("held_from_stage") else ""
                # #146: which path licensed a RAW TRIGGERED read (a held row carries none)
                via = triggered_from_label(r)
                via_s = f" · {via}" if via else ""
                # #697 item 4: the night after a close above the pole the pivot re-anchors and the row reads age 0 -
                # say which flag it broke out of and how many sessions ago instead of leaving a bare age 0
                post = post_breakout_label(r)
                post_s = f" · {post}" if post else ""
                lines.append(
                    f"  {r['scan_date']}  `{r['stage']:<11}` "
                    f"age {r.get('base_age') or '—':<3}  {tight_s}{held}{via_s}{post_s}"
                )
            return self._ok(request, result="\n".join(lines))

        today = et_today()
        # Latest-scan-date fallback: flag scan runs 5:25 PM ET Mon-Fri.
        # Pre-scan weekday queries (e.g. 10 AM Monday) and weekends both
        # fall back to the most recent date with actual scan data.
        # asyncpg's prepare-time type inference rejects both
        # `scan_date >= $1 - INTERVAL '14 days'` (date vs timestamp) AND
        # `scan_date >= $1 - 14` (date vs integer mid-expression).
        # Compute the cutoff in Python so both bind params are plain dates.
        from datetime import timedelta
        cutoff_date = today - timedelta(days=14)
        pool = await get_pool()
        async with pool.acquire() as conn:
            query_date = await conn.fetchval(
                """
                SELECT MAX(scan_date)
                FROM mi_flag_candidates
                WHERE scan_date >= $1
                  AND scan_date <= $2
                """,
                cutoff_date, today,
            )
        if query_date is None:
            return self._ok(
                request,
                result="_No flag-scanner data in last 14 days._",
            )
        date_note = "" if query_date == today else f"  _(data: {query_date.isoformat()})_"

        # Pull ALL stages in one shot — consolidated digest replaces the
        # old separate /flags vs /flags watch split.
        rows = await get_flag_candidates_window(
            query_date,
            stages=["TRIGGERED", "COILED", "TIGHTENING", "WATCH"],
        )
        triggered = [r for r in rows if r["stage"] == "TRIGGERED"]
        coiled = [r for r in rows if r["stage"] == "COILED"]
        tightening = [r for r in rows if r["stage"] == "TIGHTENING"]
        watch = [r for r in rows if r["stage"] == "WATCH"]

        if not (triggered or coiled or tightening or watch):
            return self._ok(
                request,
                result=f"_No flags in any stage on {query_date.isoformat()}.{date_note}_",
            )

        lines = [f"🚩 *Flag Scanner — {query_date.isoformat()}*{date_note}\n"]

        if triggered:
            # #146: say which path licensed each breakout (COILED / TIGHTENING / re-trigger) and how many of each
            by_path = triggered_bucket_summary(triggered)
            lines.append(f"🎯 *TRIGGERED ({len(triggered)})*" + (f" _{by_path}_" if by_path else ""))
            for r in triggered:
                age = r.get("base_age")
                runup = r.get("runup_pct")
                bvr = r.get("breakout_volume_ratio")
                close = r.get("breakout_close")
                bh = r.get("base_high")
                ru_s = f"{float(runup)*100:+.0f}%" if runup is not None else "—"
                via = triggered_from_label(r)
                lead = f"{via} · " if via else ""
                if close is not None and bh is not None:
                    # worded against the level the gate tests (the base's highest CLOSE), not `base_high` - the old
                    # `close > base_high` was false on ~a third of reads (flag_detector.triggered_close_phrase)
                    lines.append(
                        f"  • `{r['ticker']}` — {lead}base {age}d · runup {ru_s} · "
                        f"vol {float(bvr):.2f}× · {triggered_close_phrase(r)}"
                    )
                else:
                    lines.append(f"  • `{r['ticker']}` — {lead}base {age}d · runup {ru_s}")

        def _tightness_block(header: str, block_rows: list, age_label: str) -> None:
            """COILED and TIGHTENING share one row shape (first 15, then '…N more'); only the
            header and the age wording (`— base 5d ·` vs `age 5d ·`) differ."""
            lines.append("")
            lines.append(header)
            for r in block_rows[:15]:
                lines.append(f"  • `{r['ticker']}` {age_label.format(age=r.get('base_age'))} "
                             f"· {board_tightness(r)}")
            if len(block_rows) > 15:
                lines.append(f"  …{len(block_rows) - 15} more")

        if coiled:
            _tightness_block(f"🌀 *COILED — tightest bases, watch only ({len(coiled)})*",
                             coiled, "— base {age}d")
        if tightening:
            _tightness_block(f"🔧 *TIGHTENING ({len(tightening)})*", tightening, "age {age}d")

        if watch:
            lines.append("")
            lines.append(f"👀 *WATCH ({len(watch)})*")
            names = ", ".join(r["ticker"] for r in watch[:30])
            more = f" …+{len(watch) - 30}" if len(watch) > 30 else ""
            lines.append(f"  {names}{more}")

        # HTF breakout-entry SHADOW readout (#356 Phase 3) — the would-be breakout edge, split by the
        # stage the flag was in at the break. Only renders once rows accrue; never an entry.
        try:
            from agents.market_intelligence.db import get_htf_breakout_shadow_summary
            _s = await get_htf_breakout_shadow_summary()
            _o = _s.get("overall") or {}
            if (_o.get("open_n") or 0) or (_o.get("settled_n") or 0):
                _set = _o.get("settled_n") or 0
                _cap = _o.get("capture_n") or 0
                _caprate = f"{round(100 * _cap / _set)}%" if _set else "—"
                lines.append("")
                # #667: name the unbookable rows on the SAME line. Without this the capture
                # rate simply drops (CDNA 2026-07-31 was the only capture and its fill was
                # impossible) and a reader has no way to see why.
                _unb = _o.get("unbookable_n") or 0
                _unbs = f" · {_unb} unbookable" if _unb else ""
                lines.append(f"🚩 *Breakout-entry shadow* — {_o.get('open_n') or 0} open · "
                             f"{_set} settled ({_caprate} capture){_unbs}")
                for _bs in (_s.get("by_stage") or []):
                    _bset = _bs.get("settled_n") or 0
                    if _bset:
                        _mr = _bs.get("med_realized_r")
                        _mrs = f" · med {_mr:+.1f}R" if _mr is not None else ""
                        lines.append(f"  {_bs.get('parent_stage') or '—'}: "
                                     f"{_bs.get('capture_n') or 0}/{_bset} capture{_mrs}")
                lines.append("_SHADOW — no money; flip gated on N≥10 + sign-off (#397)._")
        except Exception as _e:   # loud-ok: shadow-summary footer, must not break the /htf board
            logger.debug(f"htf shadow summary footer skipped: {_e}")

        lines.append("")
        lines.append("_Drill-down: `/flags TICKER` for 14-day history_")
        return self._ok(request, result="\n".join(lines))

    async def _handle_stocks_in_play_query(self, request: AgentRequest) -> AgentResponse:
        """`/inplay` — unified Stocks-in-Play surface (#99, ADR 0004 Phase 1).

        Surfaces active mi_stocks_in_play rows (expires_at > NOW()) grouped
        by automation_class. Today's only source is the anticipation re-entry
        detector (the Sugar Babies cohort source was retired 2026-11-09).
        """
        from agents.market_intelligence.db import get_stocks_in_play

        rows = await get_stocks_in_play(active_only=True)
        if not rows:
            return self._ok(
                request,
                result=(
                    "_No active Stocks-in-Play entries._\n\n"
                    "Fed by the anticipation re-entry detector; other "
                    "detector sources migrate in future ships."
                ),
            )

        # Group by automation_class
        from collections import defaultdict
        by_class: dict[str, list[dict]] = defaultdict(list)
        # Track distinct tickers to surface multi-detector convergence
        ticker_sources: dict[str, list[str]] = defaultdict(list)
        for r in rows:
            by_class[r["automation_class"]].append(r)
            ticker_sources[r["ticker"]].append(r["source_detector"])

        n_unique_tickers = len(ticker_sources)
        n_multi = sum(1 for srcs in ticker_sources.values() if len(srcs) > 1)

        class_emoji = {
            "apollo_eligible": "🚨",
            "operator_only": "👤",
            "informational": "ℹ️",
        }
        class_label = {
            "apollo_eligible": "*apollo_eligible*",
            "operator_only": "*operator_only* — needs your judgment",
            "informational": "*informational* — context only",
        }

        lines = [
            f"🎯 *Stocks in Play* ({n_unique_tickers} unique tickers, "
            f"{len(rows)} rows{', ' + str(n_multi) + ' multi-detector' if n_multi else ''})",
            "",
        ]

        for cls in ("apollo_eligible", "operator_only", "informational"):
            cls_rows = by_class.get(cls, [])
            if not cls_rows:
                continue
            lines.append(f"{class_emoji[cls]} {class_label[cls]} ({len(cls_rows)})")
            # Show up to 20 rows per class (cap noise for big informational tier)
            for r in cls_rows[:20]:
                src_short = r["source_detector"].replace("_", " ")
                lines.append(f"  `{r['ticker']:<6}` {src_short} — {r['reason']}")
            if len(cls_rows) > 20:
                lines.append(f"  _…{len(cls_rows) - 20} more_")
            lines.append("")

        lines.append(
            "_Source: anticipation re-entry. Future ships add flag stages, "
            "convergence, EP, intraday breaks._"
        )
        return self._ok(request, result="\n".join(lines))

    async def _handle_watchlist_query(self, request: AgentRequest) -> AgentResponse:
        """`/watch` — the 'stocks to watch' surface (#220, merged with /inplay).

        Two modes (one command):
          /watch       — today's ACTIONABLE tight-range watchlist: TIGHTENING/
                         COILED/TRIGGERED from the latest EOD flag scan, with
                         entry-technique annotations per ticker:
                           🎯 breakout-near (price within 3% of base_high)
                           🛡 support-test (price within 3% of base_low)
                           📉 MA-pullback (price near MA10/MA20 inside range)
                           💤 low-vol-rest (vol <50% ADV + price mid-range)
          /watch all   — the full methodology-wide universe (the old /inplay /
                         mi_stocks_in_play union, ADR 0004). #167/#168 will add
                         the actionability filter that defines the default view.

        (#93 / ADR 0005 §3 + memory/user_tight_range_entry_techniques. The old
        /inplay command was retired 2026-06-06; its mi_stocks_in_play substrate
        is unchanged — only the command surface merged.)
        """
        # #220: /watch all → full universe (old /inplay). Bare /watch = actionable.
        tokens = request.task.lower().split()
        if any(t in ("all", "universe", "inplay") for t in tokens):
            return await self._handle_stocks_in_play_query(request)

        from agents.market_intelligence.flag_detector import (
            get_flag_watchlist, triggered_bucket_summary, triggered_from_label,
        )

        watchlist = await get_flag_watchlist()
        if not watchlist:
            return self._ok(
                request,
                result=(
                    "_No tight-range watchlist available._\n\n"
                    "EOD flag scan runs 5:25 PM ET Mon-Fri. Try again after market close."
                ),
            )

        scan_date = watchlist[0]["scan_date"]
        n_total = len(watchlist)
        n_with_annot = sum(1 for w in watchlist if w["annotations"])
        n_breakout = sum(1 for w in watchlist
                         if any(a[0] == "breakout_near" for a in w["annotations"]))
        n_support = sum(1 for w in watchlist
                        if any(a[0] == "support_test" for a in w["annotations"]))
        n_ma = sum(1 for w in watchlist
                   if any(a[0].startswith("ma_pullback") for a in w["annotations"]))
        n_lowvol = sum(1 for w in watchlist
                       if any(a[0] == "lowvol_rest" for a in w["annotations"]))

        lines = [
            f"🎯 *Tight-Range Watchlist* ({scan_date})",
            f"_{n_total} tickers · {n_with_annot} with actionable entry annotations_",
            f"_Eligible: {n_breakout} breakout-near · {n_support} support-test · "
            f"{n_ma} MA-pullback · {n_lowvol} low-vol-rest_",
            "",
        ]

        # Group by stage for display
        stage_emoji = {"TRIGGERED": "🎯", "COILED": "🌀", "TIGHTENING": "🔧"}
        for stage in ["TRIGGERED", "COILED", "TIGHTENING"]:
            stage_rows = [w for w in watchlist if w["stage"] == stage]
            if not stage_rows:
                continue
            # Surface tickers WITH annotations first within each stage
            stage_rows.sort(key=lambda w: (not w["annotations"], -w["base_age"]))
            # #146: a TRIGGERED group says where its breakouts came from (header split + per-row path)
            by_path = triggered_bucket_summary(stage_rows) if stage == "TRIGGERED" else ""
            lines.append(
                f"*{stage_emoji[stage]} {stage} ({len(stage_rows)})*" + (f" _{by_path}_" if by_path else "")
            )
            for w in stage_rows[:15]:  # cap per stage
                annot_str = ""
                if w["annotations"]:
                    annot_str = " " + " ".join(
                        f"{emoji} {detail}" for _, emoji, detail in w["annotations"]
                    )
                via = triggered_from_label(w) if stage == "TRIGGERED" else ""
                via_s = f" · {via}" if via else ""
                lines.append(
                    f"  `{w['ticker']:<5}` ${w['current_price']:.2f} "
                    f"(base {w['base_age']}d{via_s}){annot_str}"
                )
            if len(stage_rows) > 15:
                lines.append(f"  _…{len(stage_rows) - 15} more (no annotations or older base)_")
            lines.append("")

        lines.append(
            "_Annotation legend_: 🎯 breakout-near · 🛡 support-test · "
            "📉 MA-pullback · 💤 low-vol-rest"
        )
        lines.append(
            "_Detector for breakout-near = intraday flag-break (#94, shadow). "
            "Other entries = operator judgment until #95-#98 ship._"
        )
        return self._ok(request, result="\n".join(lines))

    async def _handle_detectors_query(self, request: AgentRequest) -> AgentResponse:
        """`/detectors` — ONE roll-up for the 5 shadow entry-technique detectors
        (#218; replaces per-detector /flagbreaks /supporttests /mapullbacks
        /lowvolrests /undercutrally — operator command review 2026-06-06).

        Modes:
          /detectors         — today + 7d counts per detector, one screen
          /detectors TICKER  — 30-day hits per detector for one ticker

        Shadow phase — telemetry only, no entries submitted. Data COLLECTION is
        unchanged (the scan jobs + DB writes are untouched); this is purely the
        consolidated read surface that replaced 5 noisy commands.
        """
        import re as _re
        from agents.market_intelligence.db import get_pool

        # Each table carries its OWN date column (the scan jobs named them
        # differently) — count per-table with the right column, never a
        # same-name UNION. (table, date_col, label, task_tag)
        detectors = [
            ("mi_flag_breaks",         "break_date",    "🎯 Flag-breaks",   "#94"),
            ("mi_flag_support_tests",  "test_date",     "🛡 Support-tests", "#95"),
            ("mi_flag_ma_pullbacks",   "pullback_date", "📉 MA-pullbacks",  "#96"),
            ("mi_flag_low_vol_rests",  "rest_date",     "😴 Low-vol rests", "#97"),
            ("mi_flag_undercut_rally", "ur_date",       "🪤 U&R",           "#98"),
        ]

        cands = _re.findall(r'\b([A-Z]{2,5})\b', request.task.upper())
        skip = _PREPOSITION_SKIP | {"DETECTORS", "DETECTOR"}
        ticker = next((t for t in cands if t not in skip), None)

        pool = await get_pool()
        async with pool.acquire() as conn:
            if ticker:
                lines = [f"🔭 *Detectors — {ticker}* (30d, shadow)", ""]
                any_hit = False
                for table, col, label, tag in detectors:
                    rows = await conn.fetch(f"""
                        SELECT {col} AS d, parent_invalidated_eod AS inval
                        FROM {table}
                        WHERE ticker = $1 AND {col} >= CURRENT_DATE - INTERVAL '30 days'
                        ORDER BY {col} DESC
                    """, ticker)
                    if rows:
                        any_hit = True
                        shown = ", ".join(
                            f"{r['d']:%m-%d}{'⚠️' if r['inval'] else ''}" for r in rows[:6]
                        )
                        more = f" +{len(rows) - 6}" if len(rows) > 6 else ""
                        lines.append(f"{label} {tag}: {len(rows)} — {shown}{more}")
                if not any_hit:
                    lines.append(f"No detector hits for {ticker} in the last 30 days.")
                lines.append("")
                lines.append("_⚠️ = parent invalidated EOD. Shadow phase — telemetry only._")
                return self._ok(request, result="\n".join(lines))

            # Default: today + 7d roll-up across all 5 detectors.
            lines = ["🔭 *Intraday entry-technique detectors* (shadow roll-up)", ""]
            total_today = 0
            for table, col, label, tag in detectors:
                row = await conn.fetchrow(f"""
                    SELECT
                      COUNT(*) FILTER (WHERE {col} = CURRENT_DATE) AS today,
                      COUNT(*) FILTER (WHERE {col} BETWEEN CURRENT_DATE - INTERVAL '7 days'
                                                      AND CURRENT_DATE - INTERVAL '1 day') AS last7,
                      COUNT(*) FILTER (WHERE {col} BETWEEN CURRENT_DATE - INTERVAL '7 days'
                                                      AND CURRENT_DATE - INTERVAL '1 day'
                                                      AND parent_invalidated_eod) AS inval7
                    FROM {table}
                    -- Bound the scan to the rows any counter can use (date-indexed);
                    -- the FILTERs above only ever touch the last 7 days.
                    WHERE {col} >= CURRENT_DATE - INTERVAL '7 days'
                """)
                today = row["today"] or 0
                last7 = row["last7"] or 0
                inval7 = row["inval7"] or 0
                total_today += today
                inval_note = f" ({inval7} inval)" if inval7 else ""
                lines.append(f"{label} {tag}: *{today}* today | {last7} 7d{inval_note}")
            lines.append("")
            if total_today == 0:
                lines.append("_No detector fires today yet._")
            lines.append("_Drill-down: `/detectors TICKER` (30d per ticker)._")
            lines.append("_Shadow phase — telemetry only, no entries (pre-graduation)._")
            return self._ok(request, result="\n".join(lines))

    async def _handle_unknown_rate_query(self, request: AgentRequest) -> AgentResponse:
        """`/unknownrate` — source-coverage KPI (#211): of real EP movers, what
        fraction could NOT have a catalyst confirmed from our direct feeds?

        A persistent UNKNOWN on a real mover = a SOURCE we're missing (operator
        direction 6/5: catalyst sourcing is a DATA problem — find where it was
        reported, onboard that source). The richest signal is "no fire seen":
        heuristic fire_status rows 6/8–6/10, judge fire_axes = '{}' after #249
        (2026-06-10). Read-only telemetry.
        """
        import re as _re
        # Unknown-signal predicates: SHARED composition (db.EP_UNKNOWN_* — also
        # consumed by the weekly source-gap finder #235). Edit in db.py, not inline.
        from agents.market_intelligence.db import (
            EP_UNKNOWN_ANY_SQL as _ANY_UNK,
            EP_UNKNOWN_MISS_SQL as _MISS,
            EP_UNKNOWN_NONFIRE_SQL as _NONFIRE,
            LIVE_SOURCE_SQL,
            get_pool,
        )

        m = _re.search(r'\b(\d{1,3})\b', request.task)
        days = max(1, min(int(m.group(1)), 365)) if m else 30

        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(f"""
                SELECT
                    COUNT(*) AS total,
                    COUNT(*) FILTER (WHERE catalyst_type = 'unknown') AS type_unknown,
                    COUNT(*) FILTER (WHERE {_NONFIRE}) AS fire_nonfire,
                    COUNT(*) FILTER (WHERE {_MISS}) AS sourcing_miss,
                    COUNT(*) FILTER (WHERE {_ANY_UNK}) AS any_unknown
                FROM mi_ep_alerts
                WHERE alert_date >= current_date - ($1)::int
                  AND {LIVE_SOURCE_SQL}
            """, days)
            recent = await conn.fetch(f"""
                SELECT ticker, alert_date, catalyst_quality, catalyst_type,
                       CASE WHEN fire_axes = '{{}}' THEN 'none'
                            ELSE COALESCE(fire_status,
                                          NULLIF(array_to_string(fire_axes, '+'), ''))
                       END AS fire_sig
                FROM mi_ep_alerts
                WHERE alert_date >= current_date - ($1)::int
                  AND {LIVE_SOURCE_SQL}
                  AND ({_ANY_UNK})
                ORDER BY alert_date DESC LIMIT 8
            """, days)

        total = row["total"] or 0
        any_unk = row["any_unknown"] or 0
        rate = (any_unk / total * 100.0) if total else 0.0
        lines = [
            f"🕳 *Source-coverage KPI ({days}d)* — #211",
            f"Unknown rate: *{rate:.1f}%* ({any_unk}/{total} EP movers)",
            "",
            "_A persistent unknown on a real mover = a direct source we're missing._",
            f"  • catalyst_type=unknown: {row['type_unknown'] or 0}",
            f"  • no fire seen: {row['fire_nonfire'] or 0}  _(judge fire_axes since 6/10; heuristic before)_",
            f"  • sourcing-miss disclaimer: {row['sourcing_miss'] or 0}",
        ]
        if recent:
            lines += ["", "*Recent unknowns (adjudicate vs the filing — RUM lesson):*"]
            for r in recent:
                lines.append(
                    f"  `{r['ticker']}` {r['alert_date']} — {r['catalyst_quality'] or '?'}"
                    f" / type={r['catalyst_type'] or '—'} / fire={r['fire_sig'] or '—'}")
        lines += ["", "_Read-only telemetry (#211). LLM finds WHERE it was reported → onboard that direct source (#210)._"]
        return self._ok(request, result="\n".join(lines))

    async def _render_breadth_matrix(self) -> str | None:
        """Stockbee cluster-matrix breadth view — folded into `/regime` (operator 6/14:
        "merge /breadth into /regime"). Returns the monospace block string, or None if no
        breadth history yet.

        Renders last 10 trading days × 6 column matrix in Telegram
        monospace, colored per breadth_color_rules.py SSoT:
          - daily 4% counts (paired up/down)
          - 5d ratio
          - 1M ±25% paired
          - 1M ±50% paired
          - T2108 (contrarian)

        Cluster signal status reported at the bottom: ≥3 red days in
        last 5 with recency filter → 'cluster deterioration' note.

        Uses existing data computed nightly; missing thrust metrics (up
        20%+/5d, up 13%+/34d) filed as separate follow-ups.
        """
        from agents.market_intelligence.db import get_breadth_history
        from agents.market_intelligence.breadth_color_rules import (
            paired_color, t2108_color, cluster_fires,
            red_count_in_window, secondary_first_red,
            CLUSTER_WINDOW, CLUSTER_RED_THRESHOLD,
        )

        monitors = await get_breadth_history(limit=10)
        if not monitors:
            return None

        # Header — Telegram monospace block with fixed-width columns.
        # Paired counts allotted 4 digits each side (handles spikes like
        # 1090 down-4% days). Format: "emoji 1234/1234".
        header = "Date    4%   ↑/↓        5d    1M±25%       1M±50%       T2108"
        sep = "─" * len(header)
        lines = [
            "📊 *Breadth Matrix — last 10 trading days*",
            "",
            "```",
            header,
            sep,
        ]

        def _paired_cell(up, down):
            if up is None or down is None:
                return " " * 11  # width: emoji(1) + " "(1) + "1234/1234"(9) = 11
            emoji = paired_color(up, down) or " "
            return f"{emoji} {up:>4}/{down:<4}"

        def _t2108_cell(value):
            if value is None:
                return "  -  "
            emoji = t2108_color(value) or " "
            return f"{emoji} {value:>3.0f}%"

        for m in monitors:
            d_str = m["date"].strftime("%m/%d")
            today_cell = _paired_cell(m.get("today_up4"), m.get("today_down4"))
            r5 = m.get("ratio_5d")
            r5_cell = f"{r5:>4.2f}" if r5 is not None else "  - "
            m25_cell = _paired_cell(m.get("up_25_1m"), m.get("down_25_1m"))
            m50_cell = _paired_cell(m.get("up_50_1m"), m.get("down_50_1m"))
            t_cell = _t2108_cell(m.get("t2108"))

            lines.append(f"{d_str:6}  {today_cell}  {r5_cell}  {m25_cell}  {m50_cell}  {t_cell}")

        lines.append("```")
        lines.append("")

        # Cluster signal status
        red_count = red_count_in_window(monitors)
        if cluster_fires(monitors):
            lines.append(
                f"⚠️ *Cluster deterioration*: {red_count} red days in last "
                f"{CLUSTER_WINDOW} (threshold ≥{CLUSTER_RED_THRESHOLD}, recent)"
            )
            if secondary_first_red(monitors):
                lines.append("⚠️ *First red in secondary today* — signal-of-signals")
        else:
            lines.append(f"_Cluster status: {red_count}/{CLUSTER_WINDOW} red days (no fire)_")

        return "\n".join(lines)

    async def _handle_time_stop_command(self, request: AgentRequest) -> AgentResponse:
        """`/timestop TICKER` — operator-confirm exit of a 9M Day 2 meanderer.

        The EOD scan job (#91, 2026-05-23) flags 9M Day 2 positions held
        ≥5 trading days with highest_price_seen excursion <+3%. Operator
        reviews the alert + chart and confirms via this command, which:

        1. Re-fetches the trade row from DB (defensive: don't trust the
           alert payload; ensures highest_price_seen reflects any
           overnight WebSocket fills since the EOD alert composed)
        2. Re-checks the discriminator (defensive against stale alerts —
           if the position rallied since the alert, we DON'T exit)
        3. Submits TimeInForce.OPG market sell via alpaca_client; fills
           at next regular-session open (Alpaca queues across weekends/
           holidays — Friday submit on Memorial Day weekend fills Tuesday)
        4. Tags the exit jsonb row with reason='time_stop'
        5. Emits time_stop_executed audit event for the
           time_stop_9m_day2_effectiveness_n10 data-gated review

        ACTS ONLY ON HIS TYPED COMMAND (#312 round 4, his ruling 2026-11-07): it sells a position,
        so once a ticker is named the request's origin decides (`_refuse_unless_typed`) — the chat
        assistant's tool is refused before the position is even read; a bare `/timestop` is not an
        action and gets the usage text on every route.
        """
        import re as _re
        from agents.market_intelligence.db import get_pool

        # Parse ticker from task. Strip /timestop prefix, take the first
        # 2-5 char uppercase token.
        task_text = request.task.strip()
        cands = _re.findall(r'\b([A-Z]{2,5})\b', task_text.upper())
        skip = _PREPOSITION_SKIP | {"TIMESTOP"}
        ticker = next((t for t in cands if t not in skip), None)
        if not ticker:
            return self._ok(
                request,
                result=(
                    "Usage: `/timestop TICKER`\n\n"
                    "Exits a flagged 9M Day 2 meanderer at next market open. "
                    "Candidates are surfaced via the daily 4:55 PM ET EOD scan."
                ),
            )
        refused = await _refuse_unless_typed(request, "/timestop", "exit a position")
        if refused:
            return self._ok(request, result=refused)

        pool = await get_pool()
        async with pool.acquire() as conn:
            # Re-fetch trade row fresh at command time (not from alert payload).
            row = await conn.fetchrow("""
                SELECT id, ticker, alert_date, filled_at::date AS filled_d,
                       entry_price, stop_price, remaining_shares,
                       highest_price_seen, signal_type, account_mode, status,
                       (SELECT COUNT(*)::int FROM generate_series(
                            filled_at::date + 1, CURRENT_DATE, '1 day') s
                        WHERE EXTRACT(DOW FROM s) BETWEEN 1 AND 5) AS trading_days
                FROM mi_live_trades
                WHERE ticker = $1
                  AND status = 'filled'
                  AND signal_type = '9m_day2'
                ORDER BY filled_at DESC LIMIT 1
            """, ticker)

        if row is None:
            return self._ok(
                request,
                result=(
                    f"_No open 9M Day 2 position for `{ticker}`._\n\n"
                    "`/timestop` only operates on currently-filled 9m_day2 trades. "
                    "Check `/trades` for current open positions."
                ),
            )

        if row["highest_price_seen"] is None or row["entry_price"] is None:
            return self._ok(
                request,
                result=f"_`{ticker}` has incomplete excursion tracking; cannot evaluate time-stop. Manual exit recommended._",
            )

        entry = float(row["entry_price"])
        high = float(row["highest_price_seen"])
        high_excur_pct = (high - entry) / entry * 100.0
        trading_days = row["trading_days"] or 0

        # Defensive re-check: if position rallied since the alert, DON'T exit.
        # Soft warning rather than hard reject — operator may still want to
        # exit a position that briefly rallied then died.
        if trading_days < 5 or high_excur_pct >= 3.0:
            return self._ok(
                request,
                result=(
                    f"⚠️ `{ticker}` no longer meets time-stop criteria:\n"
                    f"  • trading days held: {trading_days} (need ≥5)\n"
                    f"  • peak excursion: {high_excur_pct:+.2f}% (need <+3%)\n\n"
                    f"Position rallied since the EOD alert OR is too fresh. "
                    f"Not exiting. Re-check tomorrow if the meander resumes."
                ),
            )

        # Submit market-on-open sell via alpaca_client.
        shares = float(row["remaining_shares"]) if row["remaining_shares"] else 0
        if shares <= 0:
            return self._ok(
                request,
                result=f"_`{ticker}` has zero remaining shares — already exited?_",
            )

        try:
            from agents.market_intelligence.execution_client import place_timestop_sell
            account_mode = row["account_mode"] or "paper"
            order = await place_timestop_sell(
                ticker, qty=shares, account_mode=account_mode,
            )
        except Exception as e:
            logger.error("/timestop: market-on-open sell submit failed for %s: %s", ticker, e, exc_info=True)
            return self._ok(
                request,
                result=(
                    f"❌ Market-on-open sell submit failed for `{ticker}`: {e}\n\n"
                    f"Common causes: outside OPG submission window "
                    f"(7 PM ET prior day → 9:25 AM ET next day), or Alpaca API issue. "
                    f"Try again pre-market or submit a manual exit during market hours."
                ),
            )

        # Audit event — load-bearing for the
        # time_stop_9m_day2_effectiveness_n10 data-gated review.
        from agents.market_intelligence.db import log_audit_event
        await log_audit_event(
            "time_stop_executed",
            f"{ticker} 9m_day2 — "
            f"trading_days={trading_days} "
            f"high_excur={high_excur_pct:+.2f}% "
            f"entry=${entry:.2f} "
            f"shares={shares:.0f} "
            f"order_id={order.get('id', '?')}",
        )

        return self._ok(
            request,
            result=(
                f"✅ *Time-stop submitted for `{ticker}`*\n\n"
                f"  • Trading days held: {trading_days}\n"
                f"  • Peak excursion: {high_excur_pct:+.2f}%\n"
                f"  • Shares: {shares:.0f} · entry ${entry:.2f}\n"
                f"  • Order: TimeInForce.OPG market sell (id `{order.get('id', '?')}`)\n"
                f"  • Account mode: {account_mode}\n\n"
                f"_Fills at next regular-session open. Slot freed once filled._"
            ),
        )

    async def _handle_review_command(self, request: AgentRequest) -> AgentResponse:
        """`/review TICKER [YYYY-MM-DD] <agree|toohigh|toolow|notep> [note...]`

        Operator review-label on a system grade → mi_ep_ground_truth (kind='review',
        point-in-time-clean). Snapshots what the system graded that day, stores the
        operator's verdict + optional note. READ-ONLY re trade state — pure annotation
        feeding the judge debug/tuning/persona corpus (#254). UPSERT (re-review updates
        in place). Default date = ticker's most recent alert, else today.

        Bare `/review` (or `/review list [N]`, `/review <N>`) reads the recent corpus —
        merged so there's no confusable singular/plural `/review` vs `/reviews` split.
        """
        from datetime import date as _date
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.db import (
            get_pool, snapshot_system_tier, upsert_ep_ground_truth,
        )

        # Read path: no args, or an explicit list/recent/count token → show the corpus.
        toks = _gt_strip_cmd_tokens(request.task)
        if not toks or toks[0].lower() in {"list", "recent", "ls"} or toks[0].isdigit():
            return await self._handle_reviews_query(request)

        parsed = _parse_review_args(request.task)
        if parsed is None:
            return self._ok(request, result=(
                "Usage: `/review TICKER [YYYY-MM-DD] <agree|toohigh|toolow|notep> [note]`\n\n"
                "Label a system EP grade as ground truth. Verdicts:\n"
                "  • `agree` — system tier was right\n"
                "  • `toohigh` — over-graded (should be lower)\n"
                "  • `toolow` — under-graded (missed a real EP's strength)\n"
                "  • `notep` — shouldn't have been an EP at all\n\n"
                "Optional date defaults to the ticker's most recent alert. "
                "Anything after the verdict is stored as the note.\n"
                "Bare `/review` (or `/review N`) lists the recent corpus."
            ))

        ticker = parsed["ticker"]
        verdict = parsed["verdict"]
        note = parsed["note"]

        # Resolve event_date: explicit arg → most-recent alert → today.
        event_date = None
        if parsed["event_date"]:
            try:
                event_date = _date.fromisoformat(parsed["event_date"])
            except ValueError:
                return self._ok(request, result=f"_Invalid date `{parsed['event_date']}` — use YYYY-MM-DD._")
        if event_date is None:
            pool = await get_pool()
            async with pool.acquire() as conn:
                r = await conn.fetchrow(
                    "SELECT MAX(alert_date) AS d FROM mi_ep_alerts WHERE ticker = $1 "
                    "AND COALESCE(source, 'live') = 'live'", ticker)
            event_date = (r and r["d"]) or et_today()

        system_tier = await snapshot_system_tier(ticker, event_date)
        root_cause = _GT_VERDICT_ROOT_CAUSE.get(verdict)  # only 'agree'→judge_correct; else None
        row = await upsert_ep_ground_truth(
            ticker=ticker, event_date=event_date, kind="review",
            verdict=verdict, system_tier=system_tier, root_cause=root_cause,
            narrative=note, source="review", reviewed_by="operator",
        )

        sys_str = system_tier or "—(uncaught)"
        cause_str = f" · root_cause={row['root_cause']}" if row.get("root_cause") else ""
        note_str = f"\n  • Note: {note}" if note else ""
        return self._ok(request, result=(
            f"✅ *Review logged: `{ticker}` {event_date}*\n\n"
            f"  • Verdict: `{verdict}` (system graded `{sys_str}`){cause_str}{note_str}\n\n"
            f"_Stored in the ground-truth corpus (review). `/reviews` to see recent._"
        ))

    async def _handle_bgrade_command(self, request: AgentRequest) -> AgentResponse:
        """`/bgrade TICKER A+|A|B|C|skip [note]` — his grade on a breakout v1 list name (PAPER phase 1, 2026-10-29)
        -> mi_breakout_v1_grades, scan_date = the latest list night carrying the ticker (upsert: a re-grade replaces).
        Bare `/bgrade` lists the ungraded names of the last 5 list nights ("if I miss a day or two I'll catch up").
        A grade is a LABEL: nothing reads it to gate, size or place anything. Imports are local: this module is on the
        execution image's list and execution must not load the breakout modules."""
        from agents.market_intelligence.breakout_v1_list import (
            BGRADE_USAGE, UNGRADED_NIGHTS, format_ungraded, parse_bgrade,
        )
        from agents.market_intelligence.db import bv1_latest_list_date_for, bv1_ungraded, bv1_upsert_grade

        p = parse_bgrade(request.task)
        if p is None:
            return self._ok(request, result=BGRADE_USAGE)
        if p["list"]:
            return self._ok(request, result=format_ungraded(await bv1_ungraded(UNGRADED_NIGHTS)))
        night = await bv1_latest_list_date_for(p["ticker"])
        if night is None:
            return self._ok(request, result=f"_`{p['ticker']}` is not on any breakout v1 list — nothing to grade._")
        await bv1_upsert_grade(night, p["ticker"], p["grade"], p["note"])
        note = f" — {p['note']}" if p["note"] else ""
        return self._ok(request, result=f"✅ `{p['ticker']}` graded {p['grade']} (list of {night.isoformat()}){note}")

    async def _handle_spotted_command(self, request: AgentRequest) -> AgentResponse:
        """`/spotted TICKER [YYYY-MM-DD] <grade> <narrative...>` — inject an externally-
        spotted real EP (e.g. a tweet from a good trader — the FSLR case) as ground truth.

        kind='injected' → a RECALL / coverage-gap + persona signal, NOT a grade-calibration
        exemplar (injected names are outcome-selected — hindsight; see #167 segregation).
        Snapshots whether the system caught it (system_tier) so a NULL = a coverage miss.
        READ-ONLY re trade state; labeled data, never a trade trigger (#254).
        """
        from datetime import date as _date
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.db import snapshot_system_tier, upsert_ep_ground_truth

        parsed = _parse_spotted_args(request.task)
        if parsed is None:
            return self._ok(request, result=(
                "Usage: `/spotted TICKER [YYYY-MM-DD] <grade> <narrative...>`\n\n"
                "Inject a real EP you spotted externally (e.g. a trader's tweet) as a\n"
                "ground-truth datapoint — even if the system already caught it.\n"
                f"Grades: {', '.join(sorted(_GT_GRADES))}\n\n"
                "Example: `/spotted FSLR 2026-04-15 game_changer solar policy tailwind, "
                "huge backlog beat — flagged by @trader`\n"
                "Date defaults to today; an @handle in the narrative tags the source."
            ))

        ticker = parsed["ticker"]
        grade = parsed["grade"]
        narrative = parsed["narrative"]
        source = parsed["source"]

        event_date = et_today()
        if parsed["event_date"]:
            try:
                event_date = _date.fromisoformat(parsed["event_date"])
            except ValueError:
                return self._ok(request, result=f"_Invalid date `{parsed['event_date']}` — use YYYY-MM-DD._")

        system_tier = await snapshot_system_tier(ticker, event_date)
        await upsert_ep_ground_truth(
            ticker=ticker, event_date=event_date, kind="injected",
            operator_grade=grade, system_tier=system_tier, narrative=narrative,
            source=source, reviewed_by="operator",
        )

        if system_tier:
            caught = f"system caught it (`{system_tier}`) — adds to the narrative corpus"
        else:
            caught = "⚠️ system did NOT alert that day — a *coverage gap* (recall signal)"
        nar_str = f"\n  • Narrative: {narrative}" if narrative else ""
        return self._ok(request, result=(
            f"✅ *EP injected: `{ticker}` {event_date}*\n\n"
            f"  • Operator grade: `{grade}` · source: `{source}`\n"
            f"  • {caught}{nar_str}\n\n"
            f"_Stored as injected ground truth (recall/persona corpus — not a grade exemplar)._"
        ))

    async def _handle_reviews_query(self, request: AgentRequest) -> AgentResponse:
        """`/reviews [N]` — recent operator ground-truth rows (reviews + injected EPs)."""
        import re as _re
        from agents.market_intelligence.db import get_recent_ground_truth

        m = _re.search(r"\b(\d{1,3})\b", request.task)
        n = max(1, min(int(m.group(1)), 50)) if m else 15
        rows = await get_recent_ground_truth(n)
        if not rows:
            return self._ok(request, result=(
                "_No ground-truth rows yet._\n\n"
                "`/review TICKER <verdict>` to label a system grade · "
                "`/spotted TICKER <grade> <narrative>` to inject a real EP you spotted."
            ))

        lines = ["📒 *Operator ground-truth corpus* (recent)", ""]
        for r in rows:
            tag = "🔎" if r["kind"] == "review" else "📥"
            sys_str = r["system_tier"] or "—"
            if r["kind"] == "review":
                detail = f"{r['verdict'] or '?'} vs sys={sys_str}"
                if r["root_cause"]:
                    detail += f" · {r['root_cause']}"
            else:
                detail = f"grade={r['operator_grade'] or '?'} sys={sys_str} ({r['source'] or 'operator'})"
            line = f"{tag} `{r['ticker']:<5}` {r['event_date']} — {detail}"
            if r["narrative"]:
                nar = r["narrative"][:90]
                line += f"\n      _{nar}_"
            lines.append(line)
        lines.append("")
        lines.append(f"_{len(rows)} row(s). Capture-only corpus (#254) — no judge effect yet._")
        return self._ok(request, result="\n".join(lines))

    async def _handle_credits_command(self, request: AgentRequest) -> AgentResponse:
        """`/credits [usd]` - record the Console balance (ledger) or show the current estimate.
        Not money-path state (it only feeds a warning), so no origin gate. See credit_ledger.py."""
        from agents.market_intelligence import credit_ledger as cl
        mode, val = cl.parse_credits_arg(request.task)
        try:
            if mode == "error":
                return self._ok(request, result=val)
            if mode == "set":
                detail = await cl.record_balance(val)
                got = await cl.current_estimate()
                tail = cl.format_estimate(got[0]) if got else f"Recorded ${val:.2f}."
                return self._ok(request, result=f"Recorded ${val:.2f} as of {detail['as_of'][:16]} ET. {tail}")
            got = await cl.current_estimate()
            if got is None:
                return self._ok(request, result="No Anthropic balance recorded yet. Read it off the Console and send /credits <usd>.")
            return self._ok(request, result=cl.format_estimate(got[0], got[1]["as_of"].strftime("%Y-%m-%d %H:%M ET")))
        except Exception as e:
            logger.error("/credits failed: %s", e, exc_info=True)
            return self._ok(request, result=f"Could not read or write the credit ledger: {type(e).__name__}")

    async def _handle_cost_query(self, request: AgentRequest) -> AgentResponse:
        """`/cost` — the FULL operating total (#378 Phase 2): metered variable
        LLM spend (api_usage, #377) + the flat subscriptions, MTD + projection
        vs ANTHROPIC_MONTHLY_BUDGET. Read-only; the daily 17:52 ET alarm is the
        push half (fires only on budget breach / 2× daily anomaly)."""
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.cost_board import (
            compute_cost_board, compute_cost_watchdog, render_cost_board,
            render_cost_watchdog,
        )
        today = et_today()
        d = await compute_cost_board(today)
        out = render_cost_board(d)
        # #379 Phase 3 watchdog appendix — per-caller anomaly + reduction
        # opportunities. render_cost_watchdog returns "" when there's
        # nothing to report, so the happy-path board stays unchanged.
        w = await compute_cost_watchdog(today)
        appendix = render_cost_watchdog(w)
        if appendix:
            out += "\n" + appendix
        return self._ok(request, result=out)

    async def _handle_data_reviews_query(self, request: AgentRequest) -> AgentResponse:
        """`/datareviews` — the DATA-GATED review board (data_gated_reviews.yaml): which evidence-
        gated reviews are READY (date + threshold met), ERRORING (predicate broken — the #54 class),
        or still PENDING, with how long each has been ready. On-demand companion to the deterministic
        post-nightly escalation, so surfacing never depends on the LLM Sunday digest firing (Prong B,
        #54). Distinct from `/reviews` (operator ground-truth corpus)."""
        from agents.market_intelligence.data_gated_reviews import check_pending_reviews
        from agents.market_intelligence.db import get_review_escalation_state
        from agents.market_intelligence.collector import et_today

        today = et_today()
        res = await check_pending_reviews(today)
        state = await get_review_escalation_state()

        def _age(rid, key):
            d = (state.get(rid) or {}).get(key)
            return (today - d).days if d else None

        # Legacy-Markdown-safe: review_ids + blocked_by are underscore-heavy, which desyncs
        # Telegram's parser (italic on '_') — escape the free-text fields via the canonical
        # _md_escape (#148; re-homed to briefing.py #121) and avoid inline backtick/italic.
        # Shared with the post-nightly escalation.
        from agents.market_intelligence.briefing import _md_escape as _esc

        lines = [f"📅 *Data-gated reviews — {today.isoformat()}*", ""]
        ready, errored = res.get("ready", []), res.get("errored", [])
        if ready:
            lines.append(f"✅ *READY ({len(ready)})* — run it or update the entry:")
            for r in ready:
                age = _age(r["review_id"], "first_ready_date")
                aged = f" · ready {age}d" if age else ""
                cnt = r.get("current_count")
                meta = (f"date-gated{aged}" if cnt is None
                        else f"count {cnt}≥{r.get('threshold')}{aged}")
                lines.append(f"  • {_esc(r['review_id'])} ({meta})")
                title = (r.get("title") or "")[:80]
                if title:
                    lines.append(f"      {_esc(title)}")
                # #517 2026-08-17 — readiness sanity check: a ready item can still be unanswerable
                # (date-only predicate, or a table read without filtering a column that separates
                # different questions). Surface both in the SAME place a ready item already
                # renders, rather than a separate board nobody checks.
                flags = r.get("evidence_flags") or {}
                if flags.get("date_fire"):
                    lines.append("      ⚠️ date-only predicate — not evidence-gated")
                for col_tag in (flags.get("population_mismatch") or []):
                    rows = (r.get("population_breakdown") or {}).get(col_tag)
                    detail = (" (" + ", ".join(f"{_esc(str(v))}={n}" for v, n in rows) + ")"
                              if rows else "")
                    lines.append(f"      ⚠️ `{_esc(col_tag)}` not filtered{detail}")
                if r.get("last_run_inconclusive_on"):
                    lines.append(f"      ↻ already ran {r['last_run_inconclusive_on']}, "
                                  f"inconclusive — not a fresh look")
        if errored:
            lines.append("")
            lines.append(f"🛑 *PREDICATE ERRORING ({len(errored)})* — broken locked query (#54 class):")
            for r in errored:
                age = _age(r["review_id"], "first_error_date")
                aged = f" · {age}d" if age else ""
                lines.append(f"  • {_esc(r['review_id'])} ({_esc(r.get('blocked_by'))}{aged})")
                title = (r.get("title") or "")[:60]
                if title:
                    lines.append(f"      {_esc(title)}")
        pend = res.get("pending_count", 0) - len(errored)
        lines.append("")
        lines.append(f"⏳ {max(pend, 0)} still accumulating / date-gated.")
        if not ready and not errored:
            lines.append("Nothing ready or broken right now.")
        return self._ok(request, result="\n".join(lines))

    async def _handle_anticipation_query(self, request: AgentRequest) -> AgentResponse:
        """`/anticipation` — the ONE Family-A "consolidation plays post a runup" board (ADR 0013,
        SHADOW, #270/#327). The whole lifecycle in one place (operator 6/18 — consolidate, don't add
        surfaces): an edge-so-far header (the forward readout) → 🎯 entries fired → 🪙 coiling →
        👁 post-runup → 📐 recently settled. A name runs up (≥+15% over a rolling 10 sessions), COILS
        tight, the entry signal fires (N≥3 tight days), then settles capture/stop forward. Ordering-
        only, tightest-first — never an auto-selected top-N. No catalyst required; no trades."""
        import asyncio
        from agents.market_intelligence.anticipation import (
            format_consolidation_row, format_entry_fired_row, format_entry_settled_row)
        from agents.market_intelligence.db import (
            get_consolidation_board, get_consolidation_entry_shadows,
            get_consolidation_entry_shadow_summary, get_open_shadow_tickers)

        # independent reads → one round-trip batch
        board, fired, settled, summ, graduated = await asyncio.gather(
            get_consolidation_board(),
            get_consolidation_entry_shadows(status="open", limit=12),
            get_consolidation_entry_shadows(status="settled", limit=8),
            get_consolidation_entry_shadow_summary(),
            get_open_shadow_tickers())
        # leveraged / general ETFs off the board too (display only; operator 11-17 "Fngd is a levered etf")
        from agents.market_intelligence.anticipation import listable_tickers
        _ok = await listable_tickers([r["ticker"] for r in (*board, *fired, *settled)])
        board = [r for r in board if r["ticker"] in _ok]
        fired = [r for r in fired if r["ticker"] in _ok]
        settled = [r for r in settled if r["ticker"] in _ok]

        if not (board or fired or settled):
            return self._ok(request, result=(
                "⏱️ *Anticipation plays* (Family A) — nothing in the lifecycle yet "
                "(the 17:35 ET shadow recorder seeds it)."))

        out = ["⏱️ *Anticipation plays* (Family A · SHADOW — observe, ordering-only)"]
        # edge-so-far header = the forward readout (folds the would-be /readout in)
        if summ["settled_n"]:
            cap_pct = round(summ["capture_n"] / summ["settled_n"] * 100)
            med = summ["med_realized_r"]
            med_s = f"{med:+.1f}R median" if med is not None else "–R median"
            out.append(f"_edge so far: {summ['settled_n']} settled · {cap_pct}% capture · {med_s}_")
        else:
            out.append(f"_edge so far: 0 settled (first results ~7/7) · {summ['open_n']} watching_")
        out.append("")

        if fired:
            # BOTH modes surface, SEPARATELY tagged (#327 shadow-fix §3, operator-signed 7/14:
            # the Confirm control arm is RE-WIRED — reverses the 6/29 anticipate-only un-wire;
            # ADR 0013 §1 "modes never blended" still holds: two sections, never one pool).
            antic = [r for r in fired if r.get("entry_mode") == "anticipate"]
            confs = [r for r in fired if r.get("entry_mode") == "confirm"]
            if antic:
                out.append(f"🎯 *Entry fired* ({len(antic)}) — Anticipate, in-coil")
                out += [format_entry_fired_row(r["ticker"], r["entry_price"], r["stop_price"],
                                               r.get("origin")) for r in antic]
                out.append("")
            if confs:
                out.append(f"✅ *Entry fired* ({len(confs)}) — Confirm, base-high breakout (control arm)")
                out += [format_entry_fired_row(r["ticker"], r["entry_price"], r["stop_price"],
                                               r.get("origin")) for r in confs]
                out.append("")

        # a name with an open entry-shadow has GRADUATED past the watch lists — show it once, in its
        # furthest-along stage only (else it reads as "we'd enter this" + "still just watching" at
        # once; the entry signal and the coiled-state run on different tightness axes). `graduated`
        # is the UNCAPPED open-shadow set, not the display-capped `fired` list (advisor + altitude 6/18).
        labels = {"coiled": "🪙 *Coiling* — tightest first",
                  "post_runup": "👁 *Post-runup* — ran up, not coiled yet"}
        by_state: dict[str, list] = {}
        for r in board:
            if r["ticker"] in graduated:
                continue
            by_state.setdefault(r["state"], []).append(r)
        for st in ("coiled", "post_runup"):
            grp = by_state.get(st)
            if not grp:
                continue
            out.append(f"{labels[st]} ({len(grp)})")
            out += [format_consolidation_row(r["ticker"], r.get("runup_ratio"),
                    r.get("coil_days", 0), rmv_5d=r.get("rmv_5d"),
                    fresh_tightening=r.get("fresh_tightening"), coiled=(st == "coiled"),
                    orderliness=r.get("orderliness"))        # #394 Phase 1: display only
                    for r in grp[:12]]
            out.append("")

        if settled:
            out.append(f"📐 *Settled* (recent {len(settled)})")
            out += [format_entry_settled_row(r["ticker"], r["outcome"], r["realized_r"])
                    for r in settled]
            out.append("")

        out.append("_SHADOW — surfaced for judgment, no trades._")
        return self._ok(request, result="\n".join(out).strip())

    async def _handle_partial_now_command(self, request: AgentRequest) -> AgentResponse:
        """`/partialnow TICKER [CONFIRM]` — operator-confirm immediate partial exit.

        Post-IBM-cascade follow-up (#138, 2026-05-28). Pre-fix: operator
        had to manually trigger partial exits via `docker exec python -c`
        which bypassed the credential bootstrap — caused the 2026-05-27
        sync_positions mass-close cascade. This command goes through the
        agent process + existing `execute_partial_exit` (which has the
        post-#136 atomic replace_order + same-window retry).

        After-hours guard (#141, 2026-05-28): The IBM cascade R4 root
        cause was Alpaca paper share-reservation quirks on after-hours
        retries. Outside the safe 9:30-16:50 ET window, the command
        requires explicit `CONFIRM` suffix to proceed.

        ACTS ONLY ON HIS TYPED COMMAND (#312 round 4, his ruling 2026-11-07): it sells a third of
        a filled position on whichever account holds it (live included), so once a ticker is named
        the request's origin decides (`_refuse_unless_typed`) — the chat assistant's tool is refused
        before the after-hours guard and before the position is read; a bare `/partialnow` is not
        an action and gets the usage text on every route.
        """
        import re as _re
        from agents.market_intelligence.db import get_pool, log_audit_event
        from agents.market_intelligence.execution_client import execute_partial_exit
        from agents.market_intelligence.trading_calendar import is_market_hours_now_et

        task_text = request.task.strip()
        upper = task_text.upper()
        confirmed = "CONFIRM" in upper
        cands = _re.findall(r'\b([A-Z]{2,5})\b', upper)
        skip = _PREPOSITION_SKIP | {"PARTIALNOW", "PARTIAL", "CONFIRM"}
        ticker = next((t for t in cands if t not in skip), None)
        if not ticker:
            return self._ok(
                request,
                result=(
                    "Usage: `/partialnow TICKER [CONFIRM]`\n\n"
                    "Immediate partial exit (1/3 sell) for a filled position. "
                    "Goes through existing execute_partial_exit safeguards (atomic "
                    "stop replace, same-window retry, dedup against pending exits). "
                    "Replaces the docker-exec workaround that caused the 2026-05-27 cascade.\n\n"
                    "Outside 9:30-16:50 ET, append `CONFIRM` to acknowledge "
                    "the after-hours Alpaca paper share-reservation risk class "
                    "(IBM cascade R4)."
                ),
            )
        refused = await _refuse_unless_typed(request, "/partialnow", "sell part of a position")
        if refused:
            return self._ok(request, result=refused)

        # After-hours guard (#141): /partialnow needs the 16:50 ET tail
        # buffer so the 16:45 ET scheduled partial-take still fits inside
        # the safe window. Outside that, Alpaca paper's share-reservation
        # quirks deadlock partial-exit retries (IBM cascade R4).
        if not is_market_hours_now_et(end_buffer_minutes=50) and not confirmed:
            from zoneinfo import ZoneInfo
            now_et = datetime.now(ZoneInfo("America/New_York"))
            return self._ok(
                request,
                result=(
                    f"⚠️ *`/partialnow {ticker}` blocked — outside safe window*\n\n"
                    f"Current ET: `{now_et.strftime('%a %H:%M')}`\n"
                    f"Safe window: Mon-Fri 09:30–16:50 ET\n\n"
                    f"Outside this window, Alpaca paper's share-reservation "
                    f"system can deadlock partial-exit retries (IBM cascade R4 "
                    f"root cause). Steady-state cron at 16:45 ET fills cleanly; "
                    f"random late-night attempts hit the quirk.\n\n"
                    f"Either:\n"
                    f"  • Wait for next market open\n"
                    f"  • Append `CONFIRM` if you accept the risk: "
                    f"`/partialnow {ticker} CONFIRM`"
                ),
            )

        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow("""
                SELECT id, ticker, remaining_shares, partial_taken,
                       entry_price, stop_price, signal_type, account_mode
                FROM mi_live_trades
                WHERE ticker = $1 AND status = 'filled'
                ORDER BY filled_at DESC LIMIT 1
            """, ticker)

        if row is None:
            return self._ok(
                request,
                result=f"_No open filled position for `{ticker}`. Check `/trades`._",
            )
        if row["partial_taken"]:
            return self._ok(
                request,
                result=(
                    f"_`{ticker}` already has partial_taken=TRUE._\n\n"
                    f"This position has already had its 1/3 sell. Use Alpaca web "
                    f"UI for additional exits if needed."
                ),
            )

        remaining = int(row["remaining_shares"] or 0)
        if remaining < 3:
            return self._ok(
                request,
                result=(
                    f"_`{ticker}` has only {remaining} shares — too few for 1/3 partial._"
                ),
            )
        sell_qty = remaining // 3

        try:
            # force=True: operator-confirmed attended action bypasses the #151c
            # circuit breaker (which exists to pause UNATTENDED cron retries).
            ok = await execute_partial_exit(int(row["id"]), sell_qty, force=True)
        except Exception as e:
            logger.error("/partialnow %s raised: %s: %s", ticker, type(e).__name__, e, exc_info=True)
            return self._ok(
                request,
                result=f"❌ `/partialnow {ticker}` raised: {type(e).__name__}: {e}",
            )

        from agents.market_intelligence.audit_events import PARTIAL_NOW_OPERATOR_CONFIRMED
        await log_audit_event(
            PARTIAL_NOW_OPERATOR_CONFIRMED,
            f"{ticker} trade_id={row['id']} qty={sell_qty} success={ok}",
        )

        if ok:
            return self._ok(
                request,
                result=(
                    f"✅ *Partial exit submitted for `{ticker}`*\n\n"
                    f"  • Sell: {sell_qty} of {remaining} shares (1/3)\n"
                    f"  • Strategy: `{row['signal_type']}` · mode: `{row['account_mode']}`\n"
                    f"  • Stop pre-replaced on remaining {remaining - sell_qty} shares\n\n"
                    f"_Watch Telegram for fill confirmation._"
                ),
            )
        return self._ok(
            request,
            result=(
                f"❌ Partial exit returned False for `{ticker}`. "
                f"Check `/audit positions` for the position's current state."
            ),
        )

    async def _handle_sync_now_command(self, request: AgentRequest) -> AgentResponse:
        """`/syncnow [mode]` — operator-confirm DB↔Alpaca sync_positions.

        Post-IBM-cascade follow-up (#138, 2026-05-28). The 2026-05-27
        incident had Claude running sync_positions via `docker exec` to
        investigate, which bypassed the credential bootstrap; Alpaca
        returned [] and 3 trades got mass-closed before the safety guard
        was added (commit fa49304 / #137).

        This command runs the same code path through the agent process,
        with the #137 safety guard intact. Optional mode arg restricts
        to paper or live; default = both.
        """
        import re as _re
        from agents.market_intelligence.execution_client import (
            sync_positions, sync_positions_for_mode as _sync_positions_for_mode,
        )
        from agents.market_intelligence.db import log_audit_event

        task_text = request.task.lower()
        if " paper" in task_text:
            modes = ["paper"]
        elif " live" in task_text:
            modes = ["live"]
        else:
            modes = None  # use sync_positions() default

        try:
            if modes is None:
                messages = await sync_positions()
                mode_label = "all modes"
            else:
                messages = []
                for m in modes:
                    msgs = await _sync_positions_for_mode(m)
                    messages.extend([f"[{m}] {x}" for x in (msgs or [])])
                mode_label = ", ".join(modes)
        except Exception as e:
            logger.error("/syncnow raised: %s: %s", type(e).__name__, e, exc_info=True)
            return self._ok(
                request,
                result=f"❌ `/syncnow` raised: {type(e).__name__}: {e}",
            )

        from agents.market_intelligence.audit_events import SYNC_NOW_OPERATOR_CONFIRMED
        await log_audit_event(
            SYNC_NOW_OPERATOR_CONFIRMED,
            f"mode={mode_label} discrepancies={len(messages)}",
        )

        if not messages:
            return self._ok(
                request,
                result=f"✅ `/syncnow {mode_label}` — no DB↔broker discrepancies.",
            )
        body = "\n".join(f"  • {m}" for m in messages[:20])
        more = (
            f"\n\n_…and {len(messages) - 20} more (truncated)_"
            if len(messages) > 20 else ""
        )
        return self._ok(
            request,
            result=(
                f"⚠️ *`/syncnow {mode_label}` — {len(messages)} discrepancies handled*\n\n"
                f"{body}{more}\n\n"
                f"_Safety guard intact (won't mass-close on broker [] when DB has active trades)._"
            ),
        )

    async def _handle_setup_query(self, request: AgentRequest) -> AgentResponse:
        """`/setup TICKER [days]` — reverse-lookup detector chronology.

        Merges every detector hit (EP/9M/parabolic/flag/themes/trades/
        watchlist) into a single dated timeline. Read-only.
        """
        import re as _re
        from agents.market_intelligence.db import (
            get_ticker_setup_timeline, get_security_exchange_map, get_pool,
            get_ep_scan_log_for_ticker,
        )
        from agents.market_intelligence.friday_watchlist import (
            _TV_EXCHANGE_MAP, _TG_SAFE_LIMIT,
        )
        from agents.market_intelligence.briefing import send_telegram_message
        # _send_plain_with_keyboard: shared module-level helper (deduped, #178).

        raw = request.task.strip()
        # /setup TICKER DATE → the deep single-day lifecycle (the /why view). One observability
        # command: bare/day-count → detector timeline; a date → the per-day entry diagnosis (#178).
        if any(_re.fullmatch(r"\d{4}-\d{2}-\d{2}", t) for t in raw.split()):
            return await self._handle_why_query(request)
        # Strip leading slash command if present.
        if raw.lower().startswith("/setup"):
            raw_args = raw[len("/setup"):].strip()
        elif raw.lower().startswith("setup"):
            raw_args = raw[len("setup"):].strip()
        else:
            raw_args = raw

        tokens = raw_args.split()
        skip = _PREPOSITION_SKIP | {"SETUP", "SHOW", "FOR", "THE", "FULL"}
        ticker: str | None = None
        days = 180
        full = any(t.upper() == "FULL" for t in tokens)   # '/setup BB full' = the old per-day view
        for tok in tokens:
            up = tok.upper()
            if tok.isdigit():
                days = max(1, min(int(tok), 730))
            elif up in skip:
                continue
            elif up.replace(".", "").isalpha() and 1 <= len(up) <= 8:
                if ticker is None:
                    ticker = up
        if not ticker:
            return self._ok(request, result="Usage: `/setup TICKER [days | YYYY-MM-DD | full]` — a date shows that day's entry diagnosis; full lists every day")

        result = await get_ticker_setup_timeline(ticker, days=days)
        raw_events = result["events"]
        events = _collapse_flag_runs(raw_events)
        rs_ctx = result["rs_context"]
        raw_count = result["raw_count"]
        cap = result["cap"]

        if not events and not rs_ctx:
            return self._ok(
                request,
                result=f"🔍 *{ticker}* — no detector hits in last {days}d. "
                       f"Try `/setup {ticker} 365`.",
            )

        # Compact source tags with emoji for visual scan.
        SRC_TAG = {
            "TRADE-LIVE":  "💰 LIVE",
            "TRADE-PAPER": "📝 PAPER",
            "FLAG":        "🏁 FLAG",
            "EP-MAGNA":    "🎯 EP",
            "9M-INTRADAY": "⚡ 9M",
            "9M-SUGAR":    "🍬 SUGAR",
            "PARABOLIC":   "📈 PARA",
            "THEME":       "🎨 THEME",
            "WATCHLIST":   "📋 WATCH",
            "BREAKOUT":    "🚀 BREAKOUT",
        }

        # Render in plain text — dynamic content (skip-reason details, theme
        # names, prev_5d, etc.) routinely contains underscores/asterisks that
        # unbalance Telegram Markdown and force a fallback that prints raw `*`
        # and `_`. Emojis + indentation already provide the visual structure.

        # Prefer the LLM-generated description from mi_ticker_overrides; fall
        # back to sector from mi_stock_scores or mi_ticker_overrides; omit the
        # blurb entirely when neither exists (LAC-class names that aren't in
        # any theme universe yet).
        pool = await get_pool()
        async with pool.acquire() as conn:
            ov = await conn.fetchrow(
                "SELECT description, sector FROM mi_ticker_overrides WHERE ticker = $1",
                ticker,
            )
        ov_desc = (ov["description"] if ov else None) or None
        ov_sector = (ov["sector"] if ov else None) or None
        score_sector = rs_ctx.get("sector") if rs_ctx else None
        blurb = ov_desc or ov_sector or score_sector  # description preferred

        lines = [f"🔍 {ticker} — last {days}d"]
        if rs_ctx:
            rank = rs_ctx.get("rs_rank")
            ctx_bits = []
            if rank is not None:
                ctx_bits.append(f"RS #{rank}")
            ctx_bits.append(f"{raw_count} events")
            lines.append(" · ".join(ctx_bits))
        else:
            lines.append(f"{raw_count} events")
        if blurb:
            # Label it as the company's business (🏢) so the description never reads as a theme
            # membership (operator 6/28 missed RS #19 because the blurb looked like plain text).
            lines.append(f"🏢 {blurb}")

        if full:
            # Group events by date so the reader sees daily clusters at a glance.
            # Events are already date-DESC sorted.
            current_date = None
            for ev in events:
                d = ev["date"]
                ds = d.isoformat() if hasattr(d, "isoformat") else str(d)
                if ds != current_date:
                    lines.append("")
                    lines.append(f"📅 {ds}")
                    current_date = ds
                tag = SRC_TAG.get(ev["source"], ev["source"])
                lines.append(f"  {tag} · {_cap_summary(ev['summary'])}")
        else:
            lines.extend(_condense_setup_timeline(raw_events))

        if raw_count > cap:
            lines.append("")
            lines.append(
                f"…{raw_count - cap} more events truncated — "
                f"narrow with /setup {ticker} 30."
            )

        # EP scan outcomes (#171) — surface WHY a ticker did/didn't alert
        # (cooldown drops etc.). The detector-hit timeline above can't show this:
        # a dropped ticker leaves no hit, so "why didn't X alert?" was a dead end.
        try:
            scan_rows = await get_ep_scan_log_for_ticker(ticker, limit=6)
        except Exception as _e:
            scan_rows = []
            logger.warning(f"/setup scan-log fetch failed for {ticker}: {_e}")
        if scan_rows and not full:
            lines.append("")
            def _scored_text(r):
                sc = shown_score(r)   # a stored row, on today's scale
                return (f"scored {int(sc)}{grade_mark(r)} {r.get('score_tier') or ''}".rstrip()
                        if sc is not None else "evaluated")
            lines.extend(_condense_ep_scan(scan_rows, _scored_text))
        elif scan_rows:
            lines.append("")
            lines.append("📋 EP scan (recent days evaluated):")
            for r in scan_rows:
                sd = r["scan_date"]
                sds = sd.isoformat() if hasattr(sd, "isoformat") else str(sd)
                fr = r.get("filter_reason")
                sc = shown_score(r)   # a stored row, on today's scale
                tier = r.get("score_tier")
                if fr:
                    lines.append(f"  {sds} · dropped — {fr}")
                elif sc is not None:
                    lines.append(
                        f"  {sds} · scored {int(sc)}{grade_mark(r)} {tier or ''}".rstrip())
                else:
                    lines.append(f"  {sds} · evaluated")

        # Holistic Grade Judge trace (#243 / ADR 0011 logging clause) — the ALERT TIER that
        # acted, who set it, and the load-bearing rationale. Fail-open: a fetch error never
        # breaks /setup.
        try:
            from agents.market_intelligence.db import get_latest_ep_alert_judge
            jr = await get_latest_ep_alert_judge(ticker)
            if jr:
                # 2026-08-27: ONE renderer for the tier axis (briefing.format_alert_tier_clause),
                # shared with /why and the EP alert. It derives the move from the TIERS, never
                # from the judge's self-reported judge_direction — that field is raw model output
                # and can contradict the very tiers printed beside it (OKTA: dir=demote while our
                # score said HIGH and the judge said HIGH). The old line also dumped the raw
                # `grade_engine_authority` enum in brackets; the clause says it in words.
                from agents.market_intelligence.briefing import (
                    format_alert_tier_clause, format_catalyst_grade,
                )
                _auth = jr.get("grade_engine_authority") or "floor"
                lines.append("")
                lines.append(f"🧠 Grade judge ({jr['alert_date']}):")
                lines.append("  " + format_alert_tier_clause({
                    "score_tier": jr.get("score_tier"),
                    "baseline_floor_tier": jr.get("baseline_floor_tier"),
                    "grade_engine_authority": _auth,
                }, bold=False))
                # The judge's own tier read when it did NOT act — recorded, advisory, and
                # labelled as such rather than printed as though it had set the tier.
                if _auth != "judge" and jr.get("judge_tier"):
                    lines.append(
                        f"  the judge read the alert tier as {jr['judge_tier']} — "
                        f"advisory, it did not act")
                if jr.get("catalyst_quality"):
                    lines.append(
                        "  catalyst grade: "
                        f"{format_catalyst_grade(jr['catalyst_quality'])} "
                        "(set by the Claude grader — the judge does not set it)")
                if jr.get("judge_materiality_tier"):
                    lines.append(f"  materiality: {jr['judge_materiality_tier']}")
                if jr.get("judge_rationale"):
                    lines.append(f"  {jr['judge_rationale'][:300]}")
        except Exception as _je:
            logger.warning(f"/setup judge-trace fetch failed for {ticker}: {_je}")

        body_text = "\n".join(lines)

        # TradingView chart button — single button since digest is ticker-scoped.
        try:
            ex_map = await get_security_exchange_map([ticker])
            tv_prefix = _TV_EXCHANGE_MAP.get(ex_map.get(ticker, ""), "NASDAQ")
            tv_url = f"https://www.tradingview.com/chart/?symbol={tv_prefix}:{ticker}"
            keyboard = [[{"text": f"📈 {ticker} chart", "url": tv_url}]]
            if _reply_in_place(request):      # typed in the paper chat: answer there (as /why does)
                return self._ok(request, result=body_text + f"\n📈 {ticker} chart: {tv_url}")

            # _send_with_keyboard is a single Bot API POST (no auto-split);
            # send_telegram_message auto-splits at 4000 chars but can't attach
            # reply_markup. If the body fits, send body+keyboard in one shot;
            # otherwise send body via the auto-splitter and trail a tiny
            # button-only message.
            if len(body_text) <= _TG_SAFE_LIMIT:
                delivered = await _send_plain_with_keyboard(body_text, keyboard)
            else:
                body_ok = await send_telegram_message(body_text)
                btn_ok = await _send_plain_with_keyboard(f"📈 {ticker} chart →", keyboard)
                delivered = bool(body_ok and btn_ok)

            if delivered:
                # Empty result string makes the orchestrator's LLM loop
                # produce "(no response)" — see core/orchestrator.py:254.
                # Return a short delivery confirmation so Claude has
                # something to acknowledge instead of falling through to
                # the empty-block fallback.
                return self._ok(
                    request,
                    result=f"`/setup {ticker}` digest delivered to Telegram.",
                )
            logger.warning(f"setup delivery returned False for {ticker}")
            return self._ok(request, result=body_text)
        except Exception as e:
            logger.warning(f"setup keyboard send failed for {ticker}: {e}")
            return self._ok(request, result=body_text)

    async def _handle_9m_ep_outcomes(self, request: AgentRequest) -> AgentResponse:
        """Show 9M sugar baby history and Day 2 trade status."""
        import re as _re
        from agents.market_intelligence.db import get_9m_ep_history

        task = request.task.lower()
        m = _re.search(r'(\d+)\s*d(?:ay)?s?', task)
        days = min(int(m.group(1)), 180) if m else 90

        babies = await get_9m_ep_history(days=days)

        if not babies:
            return self._ok(request, f"No 9M EP sugar baby records in the last {days}d.")

        traded = [b for b in babies if b.get("day2_status") == "traded"]
        pending = [b for b in babies if b.get("day2_status") == "pending"]

        lines = [f"*9M EP Sugar Babies — last {days}d*\n"]
        lines.append(f"Total: {len(babies)} | Traded: {len(traded)} | Pending: {len(pending)}\n")

        from agents.market_intelligence.ninem_detector import _shape_tag

        for b in babies[:25]:
            status_icon = {"traded": "✅", "pending": "⏳", "skipped": "⏭️"}.get(
                b.get("day2_status", ""), "❓"
            )
            vol_m = b["volume"] / 1_000_000
            rp = int(b["close_in_range_pct"] * 100)
            tag = _shape_tag(b)
            p20 = b.get("prev_20d_pct")
            extra_bits = []
            if p20 is not None:
                extra_bits.append(f"20d {p20:+.0f}%")
            if tag:
                extra_bits.append(tag)
            extra = f" | {' / '.join(extra_bits)}" if extra_bits else ""
            lines.append(
                f"{status_icon} `{b['ticker']}` {b['alert_date']} — "
                f"Vol {vol_m:.1f}M | Range {rp}% | {b.get('day2_status', 'unknown')}{extra}"
            )

        return self._ok(request, result="\n".join(lines))

    async def _handle_9m_trades(self, request: AgentRequest) -> AgentResponse:
        """
        Show the 9M Day 2 ORB trade LOG (historical — the strategy is retired, #515 2026-08-02).
        Commands:
          '9m trades [Nd]'    — show recent 9M trades
          'trade 9m TICKER'   — retired; answers with a pointer, never submits
        """
        import re as _re
        from agents.market_intelligence.db import get_9m_live_trades

        task = request.task.lower()

        # Manual Day-2 trigger REMOVED 2026-08-02 (#515) — the 9M Day 2 ENTRY strategy is
        # retired. The 9M trade LOG below stays: those trades happened and remain readable.
        manual_match = __import__('re').search(r'trade\s+9m\s+([A-Z]{1,5})', request.task.upper())
        if manual_match:
            return self._ok(
                request,
                "9M Day 2 entries are retired (#515, 2026-08-02) — the strategy was deprecated "
                "and its entry path removed. 9M *detection* is unaffected: use `/9m` for current "
                "characters, or `9m trades` for the historical log.",
            )

        # Trade log view
        m = _re.search(r'(\d+)\s*d(?:ay)?s?', task)
        days = min(int(m.group(1)), 180) if m else 30

        trades = await get_9m_live_trades(days=days)

        if not trades:
            return self._ok(request, f"No 9M EP trades in the last {days}d.")

        open_t = [t for t in trades if t["status"] == "filled"]
        closed_t = [t for t in trades if t["status"] == "closed"]
        total_pnl = sum(t["total_pnl"] or 0 for t in closed_t)
        winners = sum(1 for t in closed_t if (t["total_pnl"] or 0) > 0)

        lines = [f"*9M EP Trades — last {days}d*\n"]
        lines.append(
            f"Total: {len(trades)} | Open: {len(open_t)} | Closed: {len(closed_t)} | "
            f"Winners: {winners} | P&L: ${total_pnl:+.0f}\n"
        )

        for t in trades[:20]:
            status_icon = {"filled": "🟢", "closed": "⚪", "skipped": "⏭️",
                           "cancelled": "❌"}.get(t["status"], "❓")
            pnl_str = f" P&L: ${t['total_pnl']:+.0f}" if t.get("total_pnl") else ""
            lines.append(
                f"{status_icon} `{t['ticker']}` {t['alert_date']} — "
                f"Entry ${t['entry_price'] or 0:.2f} | Stop ${t['stop_price'] or 0:.2f}"
                f"{pnl_str} | {t['status']}"
            )

        return self._ok(request, result="\n".join(lines))

    async def _handle_ep_outcomes(self, request: AgentRequest) -> AgentResponse:
        """
        Show EP outcomes grouped by what actually happened: traded, filtered by rule, or not attempted.
        Purpose: audit whether our entry filters are correctly calibrated.
        Excludes pre-Claude 'unknown' catalyst records (Jan-Feb 2026 early scans).
        """
        import re as _re
        from statistics import mean
        task = request.task.lower()

        tier = None
        if "high" in task:
            tier = "HIGH"
        elif "moderate" in task or "mod" in task:
            tier = "MODERATE"

        days = 90
        m = _re.search(r'(\d+)\s*d(?:ay)?s?', task)
        if m:
            days = min(int(m.group(1)), 180)

        include_unknown = "all" in task or "unknown" in task

        rows = await get_ep_outcomes(days_back=days, tier=tier, include_unknown=include_unknown)

        if not rows:
            return self._ok(
                request,
                result=(
                    "*EP Outcomes* — no Claude-scored alerts in window\n"
                    "_Early records (Jan-Feb) used a placeholder scorer and are excluded.\n"
                    "Add 'all' to include them: 'ep outcomes all'_"
                ),
            )

        def _pct(v, w=6) -> str:
            if v is None:
                return "—".rjust(w)
            return f"{'+'if v>=0 else ''}{v:.1f}%".rjust(w)

        def _pnl(v) -> str:
            if v is None:
                return "—"
            return f"${v:+.0f}"

        traded     = [r for r in rows if r["trade_status"] == "traded"]
        filtered   = [r for r in rows if r["trade_status"] == "filtered"]
        no_attempt = [r for r in rows if r["trade_status"] == "no_attempt"]

        tier_label = f" ({tier})" if tier else ""
        lines = [f"*EP Outcomes — last {days}d{tier_label}*"]
        lines.append("Traded = ORB entered. Filtered = rule rejected at gate. D1/D5 = fwd returns.")
        lines.append("")

        # ── Section 1: Traded ──────────────────────────────────────────────────
        lines.append(f"*TRADED ({len(traded)})*")
        if not traded:
            lines.append("None yet.")
        else:
            lines.append("```")
            lines.append("Ticker  Date        P&L      D1      D5")
            lines.append("------  ----------  -------  ------  ------")
            for r in traded:
                ticker_s = r["ticker"].ljust(6)
                dt       = str(r["alert_date"])[:10]
                pnl_s    = _pnl(r.get("total_pnl")).rjust(7)
                d1       = _pct(r.get("fwd_1d_pct"))
                d5       = _pct(r.get("fwd_1w_pct"))
                lines.append(f"{ticker_s}  {dt}  {pnl_s}  {d1}  {d5}")
            lines.append("```")
            pnl_vals = [r["total_pnl"] for r in traded if r.get("total_pnl") is not None]
            if pnl_vals:
                wins = sum(1 for v in pnl_vals if v > 0)
                lines.append(f"Win rate: {wins}/{len(pnl_vals)} · Total P&L: {_pnl(sum(pnl_vals))}")
        lines.append("")

        # ── Section 2: Filtered by rule ────────────────────────────────────────
        lines.append(f"*FILTERED ({len(filtered)})*")
        lines.append("ORB gate ran but rejected — check D1 to see if we missed good entries.")
        if not filtered:
            lines.append("None in this window.")
        else:
            from agents.market_intelligence.broker.skip_reasons import humanize
            lines.append("```")
            lines.append("Ticker  Date        Skip reason                     D1      D5")
            lines.append("------  ----------  ------------------------------  ------  ------")
            for r in filtered:
                ticker_s = r["ticker"].ljust(6)
                dt       = str(r["alert_date"])[:10]
                reason_s = (humanize(r.get("skip_reason")) or "?")[:30].ljust(30)
                d1       = _pct(r.get("fwd_1d_pct"))
                d5       = _pct(r.get("fwd_1w_pct"))
                lines.append(f"{ticker_s}  {dt}  {reason_s}  {d1}  {d5}")
            lines.append("```")
            filter_d1 = [r for r in filtered if r.get("fwd_1d_pct") is not None]
            if filter_d1:
                avg = mean(r["fwd_1d_pct"] for r in filter_d1)
                wins = sum(1 for r in filter_d1 if r["fwd_1d_pct"] > 0)
                flag = " — rules may be too strict" if avg > 3 else ""
                lines.append(f"Filtered avg D1: {'+'if avg>=0 else ''}{avg:.1f}% ({wins}/{len(filter_d1)} up){flag}")
        lines.append("")

        # ── Section 3: No ORB attempt ──────────────────────────────────────────
        if no_attempt:
            moderate = [r for r in no_attempt if r.get("score_tier") == "MODERATE"]
            high_missed = [r for r in no_attempt if r.get("score_tier") == "HIGH"]
            lines.append(f"*NO ORB ATTEMPT ({len(no_attempt)})*")
            if moderate:
                tickers = ", ".join(r["ticker"] for r in moderate)
                lines.append(f"MODERATE ({len(moderate)}): {tickers}")
                lines.append("  By design — system only enters HIGH alerts. MODERATE are morning briefing only.")
            if high_missed:
                tickers = ", ".join(r["ticker"] for r in high_missed)
                lines.append(f"HIGH missed ({len(high_missed)}): {tickers}")
                lines.append("  Paper tracker wasn't running on these dates (early setup period).")

        return self._ok(request, result="\n".join(lines))

    async def _handle_missed_query(self, request: AgentRequest) -> AgentResponse:
        """Top missed EPs ranked by forward return — opportunity-cost surface.

        Routes:
          /missed              → 30d window, 5d return
          /missed 60           → 60d window, 5d return
          /missed 20d          → 30d window, 20d return horizon
          /missed by reason    → per-category roll-up
        """
        import re as _re
        from agents.market_intelligence.missed_outcomes import (
            top_missed_winners, missed_by_category,
            format_missed_telegram,
        )
        task = request.task.lower()

        # Window (days back to scan source tables): default 30, max 90
        m = _re.search(r'(?<!\d)(\d{1,3})\s*d?\b', task)
        window_days = 30
        if m:
            window_days = min(int(m.group(1)), 90)

        # Horizon (forward-return column)
        horizon = "5d"
        if "20d" in task or "20 d" in task or "month" in task:
            horizon = "20d"
        elif "1d" in task or "next day" in task:
            horizon = "1d"

        if "by reason" in task or "by category" in task or "breakdown" in task:
            cats = await missed_by_category(window_days=window_days)
            if not cats:
                return self._ok(request, result=f"🔍 No missed-EP data in last {window_days}d.")
            from agents.market_intelligence.missed_outcomes import (
                _humanize_category, _CATEGORY_KIND, _KIND_LABELS,
            )
            lines = [
                f"🔍 *Missed EPs by skip reason (last {window_days}d)*",
                "_kind: operational=we never evaluated · signal=trade-time weak ·_",
                "_       tier=scored but not entered · structural=outside trade universe_",
                "",
                "```",
                "reason                    kind          n    avg    ≥10%  top",
            ]
            for c in cats:
                cat = c.get("skip_category") or "filter_other"
                n = c.get("n") or 0
                avg = c.get("avg_ret_5d")
                avg_s = (f"{avg*100:+3.0f}%" if avg is not None else "  —").rjust(5)
                n10 = c.get("n_10pct_plus") or 0
                top_t = (c.get("top_ticker") or "—")[:5]
                top_r = c.get("top_ret_5d")
                top_s = (f"{top_r*100:+3.0f}%" if top_r is not None else "  —").rjust(5)
                label = _humanize_category(cat)[:24].ljust(24)
                kind = _KIND_LABELS.get(_CATEGORY_KIND.get(cat, "other"), "—")[:12].ljust(12)
                lines.append(f"{label}  {kind}  {n:>3}  {avg_s}  {n10:>3}   {top_t} {top_s}")
            lines.append("```")
            return self._ok(request, result="\n".join(lines))

        include_untradeable = "all" in task or "untradeable" in task or "microcap" in task
        rows = await top_missed_winners(
            window_days=window_days, horizon=horizon, per_category=3,
            include_untradeable=include_untradeable,
        )
        return self._ok(
            request,
            result=format_missed_telegram(
                rows, horizon, window_days,
                include_untradeable=include_untradeable,
            ),
        )

    async def _handle_correlation_clusters(self, request: AgentRequest) -> AgentResponse:
        """Show today's correlation clusters."""
        from agents.market_intelligence.collector import last_trading_day
        today = et_today()
        query_date = last_trading_day(today)
        today_str = query_date.strftime("%Y-%m-%d")
        weekend_note = "" if query_date == today else f"  _(last trading day)_"
        clusters = await get_correlation_clusters(today_str)
        if not clusters:
            return self._ok(
                request,
                result=f"No correlation clusters for {today_str}{weekend_note} — run nightly pipeline first, or no groups of 4+ stocks hit the 0.85 residual threshold today.",
            )
        lines = [f"*Correlation Clusters — {today_str}*{weekend_note}", f"{len(clusters)} clusters  •  20d beta-adjusted window", "```"]
        for i, c in enumerate(clusters):
            label = chr(65 + i)
            tickers_str = "  ".join(c["tickers"])
            lines.append(
                f"{label}  {tickers_str:<40}  corr {c['mean_corr']:.2f}  avg RS {c['avg_rs']:.0f}"
            )
        lines.append("```")
        return self._ok(request, result="\n".join(lines))

    async def _handle_cooldown_query(self, request: AgentRequest) -> AgentResponse:
        """Show active validation cooldowns."""
        from datetime import datetime, timezone
        cooldowns = await get_active_cooldowns()
        if not cooldowns:
            return self._ok(request, result="No active cooldowns — all stocks eligible for assignment.")

        now = datetime.now(tz=timezone.utc)
        lines = [f"*Validation Cooldowns — {len(cooldowns)} active*", "```"]
        for c in cooldowns:
            days_left = max(0, (c["cooldown_until"] - now).days)
            chronic = " ⚠️ chronic" if c["removal_count"] >= 3 else ""
            lines.append(
                f"{c['ticker']:<6} {c['theme_name'][:30]:<30} {days_left:2}d left  "
                f"removed {c['removal_count']}×{chronic}"
            )
        lines.append("```")
        return self._ok(request, result="\n".join(lines))

    async def _handle_cooldown_bypass(self, request: AgentRequest) -> AgentResponse:
        """Bypass a validation cooldown: 'bypass cooldown TICKER [theme] [reason]'."""
        import re as _re
        task = request.task

        # Extract ticker — first ALL-CAPS word after the trigger phrase
        m = _re.search(r'(?:bypass|clear)\s+cooldown\s+([A-Z]{2,5})', task.upper())
        if not m:
            return self._ok(request, result="Usage: `bypass cooldown TICKER [theme name] [reason]`")

        ticker = m.group(1)

        # Extract optional theme name — quoted or next words before any lowercase text
        theme_name: str | None = None
        reason = ""
        after = task[m.end():].strip()
        quoted = _re.match(r'"([^"]+)"', after)
        if quoted:
            theme_name = quoted.group(1)
            reason = after[quoted.end():].strip()
        elif after:
            # Heuristic: if next word(s) are uppercase/title-case, treat as theme prefix
            reason = after

        count = await bypass_cooldown(ticker, theme_name, reason=reason)
        if count == 0:
            return self._ok(request, result=f"No active cooldown found for `{ticker}`{' in ' + theme_name if theme_name else ''}.")

        scope = f"'{theme_name}'" if theme_name else "all themes"
        await log_audit_event(
            "validation_cooldown_bypassed",
            summary=f"{ticker} cooldown bypassed ({scope})",
            detail=f"reason={reason or 'none'}",
        )

        # Check if chronic — warn user
        from datetime import datetime, timezone
        cooldowns = await get_active_cooldowns()
        chronic_note = ""
        # Check bypassed row (now marked bypassed, won't show in active list)
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT removal_count FROM mi_validation_cooldowns WHERE ticker=$1"
                + (" AND theme_name=$2" if theme_name else ""),
                *(( ticker, theme_name) if theme_name else (ticker,))
            )
        if row and row["removal_count"] >= 3:
            chronic_note = f"\n⚠️ Note: removed {row['removal_count']}× — consider `exclude {ticker}` for a permanent ban if this keeps happening."

        return self._ok(
            request,
            result=f"✅ Bypass set — `{ticker}` eligible for {scope} reassignment on next nightly run.{chronic_note}"
        )

    async def _handle_validation_report(self, request: AgentRequest) -> AgentResponse:
        """
        P3 — Aggregate paper trade performance report.
        Scaffold mode (N < 10): raw trade list + "collecting data" message.
        Full mode (N >= 10): win rate, avg P&L, breakdowns by regime/catalyst/gap.
        """
        from collections import defaultdict
        trades = await get_paper_trade_stats()
        n = len(trades)
        header = f"*Paper Trade Validation — {n} closed trade{'s' if n != 1 else ''}*"

        if n == 0:
            return self._ok(request, result=(
                f"{header}\n_No closed trades yet. ORB entries accumulate automatically._"
            ))

        if n < 10:
            lines = [header, f"_Collecting data — need ~10 for meaningful stats._\n"]
            for t in trades:
                pnl = t["total_pnl"] or 0
                sign = "+" if pnl >= 0 else ""
                lines.append(
                    f"`{t['ticker']}` {t['alert_date']}  "
                    f"{sign}{pnl:.1f}%  {t['regime'] or '?'}  "
                    f"{t['catalyst_quality'] or '?'}"
                )
            return self._ok(request, result="\n".join(lines))

        # Full report
        wins = [t for t in trades if (t["total_pnl"] or 0) > 0]
        losses = [t for t in trades if (t["total_pnl"] or 0) <= 0]
        avg_pnl = sum(t["total_pnl"] or 0 for t in trades) / n
        avg_hold = sum(t["hold_days"] or 0 for t in trades) / n

        lines = [
            header,
            "```",
            f"Win rate  {len(wins)/n*100:.0f}%  ({len(wins)}W / {len(losses)}L)",
            f"Avg P&L   {avg_pnl:+.1f}%",
            f"Avg hold  {avg_hold:.1f} days",
            "```",
        ]

        def _section(label, grouped):
            out = [f"\n*{label}*", "```"]
            for key, pnls in sorted(grouped.items()):
                w = sum(1 for p in pnls if p > 0)
                out.append(f"{key:<14} {w}/{len(pnls)} wins  avg {sum(pnls)/len(pnls):+.1f}%")
            out.append("```")
            return out

        def gap_bucket(g):
            g = g or 0
            if g < 10: return "<10%"
            if g < 15: return "10-15%"
            if g < 20: return "15-20%"
            return "20%+"

        by_regime: dict = defaultdict(list)
        by_cat: dict = defaultdict(list)
        by_gap: dict = defaultdict(list)
        for t in trades:
            pnl = t["total_pnl"] or 0
            by_regime[t["regime"] or "Unknown"].append(pnl)
            by_cat[t["catalyst_quality"] or "unknown"].append(pnl)
            by_gap[gap_bucket(t["gap_pct"])].append(pnl)

        lines += _section("By Regime", by_regime)
        lines += _section("By Catalyst", by_cat)

        gap_order = ["<10%", "10-15%", "15-20%", "20%+"]
        ordered_gap = {k: by_gap[k] for k in gap_order if k in by_gap}
        lines += _section("By Gap Size", ordered_gap)

        return self._ok(request, result="\n".join(lines))

    async def _handle_journal_add(self, request: AgentRequest) -> AgentResponse:
        """Log a trade observation with auto-enriched market context."""
        import re as _re
        task = request.task

        # Strip routing prefix to get the user's note
        entry_text = _re.sub(
            r'^(?:journal[:\s]+|log trade[:\s]+|note trade[:\s]+|add journal[:\s]+)',
            '', task, flags=_re.IGNORECASE
        ).strip()

        if not entry_text:
            return self._ok(
                request,
                result="Include your note after the command — e.g.\n`journal: bought NVDA at 142, EP breakout`",
            )

        today_str = et_today().strftime("%Y-%m-%d")
        regime_data, ep_alerts, themes = await asyncio.gather(
            get_current_regime(),
            get_today_ep_alerts(today_str),
            get_today_themes(today_str),
        )

        regime_str = (regime_data or {}).get("regime", "Unknown")

        ep_context = None
        if ep_alerts:
            ep_context = [
                {
                    "ticker": a["ticker"],
                    "ep_score": a.get("ep_score"),
                    "tier": a.get("score_tier"),
                    "catalyst": a.get("catalyst_quality"),
                    "gap_pct": a.get("gap_pct"),
                }
                for a in ep_alerts
            ]

        theme_context = None
        accel = [t for t in (themes or []) if t.get("stage") == "Accelerating"]
        if accel:
            from agents.market_intelligence.briefing import _conviction_suffix
            parts = []
            for t in accel[:5]:
                suffix = _conviction_suffix(t)
                parts.append(f"{t['name']}{suffix}")
            theme_context = "Accelerating: " + ", ".join(parts)

        entry_id = await add_journal_entry(
            text=entry_text,
            regime=regime_str,
            ep_context=ep_context,
            theme_context=theme_context,
        )

        lines = [f"*Journal #{entry_id} saved*", f"_{entry_text}_", ""]
        lines.append(f"*Regime:* {regime_str}")
        if ep_context:
            tickers = ", ".join(f"`{e['ticker']}`" for e in ep_context)
            lines.append(f"*EPs today:* {tickers}")
        else:
            lines.append("*EPs today:* None")
        if theme_context:
            lines.append(f"*Themes:* {theme_context}")

        return self._ok(request, result="\n".join(lines))

    async def _handle_journal_query(self, request: AgentRequest) -> AgentResponse:
        """Show recent journal entries."""
        import re as _re
        task = request.task.lower()

        days = 7
        if "today" in task:
            days = 1
        elif "this week" in task or "week" in task:
            days = 7
        elif "this month" in task or "month" in task:
            days = 30
        else:
            m = _re.search(r'(\d+)\s*d(?:ay)?s?', task)
            if m:
                days = min(int(m.group(1)), 90)

        entries = await get_journal_entries(days_back=days, limit=20)

        if not entries:
            period = "today" if days == 1 else f"the last {days} days"
            return self._ok(
                request,
                result=(
                    f"No journal entries for {period}.\n"
                    "Add one with: `journal: bought NVDA at 142, EP breakout`"
                ),
            )

        lines = [f"*Journal — last {days} day(s)* ({len(entries)} entries)"]
        for e in entries:
            created = e["created_at"]
            ts = created.strftime("%b %d %H:%M") if hasattr(created, "strftime") else str(created)[:16]
            lines.append(f"\n*#{e['id']}* _{ts}_")
            lines.append(e["entry_text"])
            meta = []
            if e.get("regime"):
                meta.append(f"Regime: {e['regime']}")
            if e.get("ep_context"):
                ep_tickers = [ep["ticker"] for ep in e["ep_context"] if ep.get("ticker")]
                if ep_tickers:
                    meta.append(f"EPs: {', '.join(ep_tickers)}")
            if e.get("theme_context"):
                meta.append(e["theme_context"])
            if meta:
                lines.append(f"  _{'  |  '.join(meta)}_")

        return self._ok(request, result="\n".join(lines))

    async def _handle_filtered_trades_grouped(self, request: AgentRequest) -> AgentResponse:
        """Filtered trades grouped by strategy → skip-reason category → tickers.

        Default scope: today (last_trading_day). Override with `Nd` in task
        ("filtered trades 7d"). Live path uses mi_live_trades.signal_type;
        the EOD-sim path falls back to bucketing every row under magna53
        (mi_paper_trades pre-dates the strategy framework).
        """
        import re as _re
        from collections import defaultdict
        from agents.market_intelligence.constants import LIVE_TRADING_ENABLED
        from agents.market_intelligence.collector import last_trading_day, et_today
        from agents.market_intelligence.broker.skip_reasons import humanize

        task = request.task.lower()
        m = _re.search(r"\b(\d+)d\b", task)
        window_days = int(m.group(1)) if m else 1

        today = last_trading_day(et_today())
        start = today if window_days == 1 else (
            today.fromordinal(today.toordinal() - (window_days - 1))
        )

        if LIVE_TRADING_ENABLED:
            sql = """
                SELECT ticker, alert_date, signal_type, skip_reason
                FROM mi_live_trades
                WHERE alert_date BETWEEN $1 AND $2
                  AND status IN ('skipped', 'cancelled', 'order_failed')
                ORDER BY alert_date DESC, ticker
            """
        else:
            sql = """
                SELECT ticker, alert_date, NULL::text AS signal_type, skip_reason
                FROM mi_paper_trades
                WHERE alert_date BETWEEN $1 AND $2
                  AND status = 'skipped'
                ORDER BY alert_date DESC, ticker
            """

        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, start, today)

        scope_label = today.strftime("%b %d") if window_days == 1 else f"last {window_days}d"
        if not rows:
            return self._ok(
                request,
                result=f"*Filtered Trades — {scope_label}*\n\nNo filtered trades.",
            )

        # Group: signal_type → category → list[(ticker, code)]
        strategy_emoji = {
            "magna53": "📈",
            "magna53_smallcap": "🧪",  # #624 paper lane
            "breakout_v1": "🧱",  # breakout v1 paper (2026-10-30)
            "9m_day2": "🍬",
            "shadow_orb_5m": "📐",
            "parabolic_short": "🔻",
        }
        strategy_label = {
            "magna53": "MAGNA53 EP",
            "magna53_smallcap": "MAGNA53 small-cap (paper)",  # #624 — no raw underscore in Markdown
            "breakout_v1": "Breakout v1 (paper)",  # no raw underscore in Markdown
            "9m_day2": "9M Day 2",
            "shadow_orb_5m": "Shadow ORB 5m",
            "parabolic_short": "Parabolic Short",
        }
        # signal_type → category → list[(ticker, reason_code)]
        grouped: dict[str, dict[str, list[tuple[str, str]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for r in rows:
            sig = r["signal_type"] or "magna53"
            reason = r["skip_reason"] or ""
            parts = reason.split(":", 2)
            category = parts[0] if len(parts) >= 2 else "other"
            code = parts[1] if len(parts) >= 2 else (reason or "unknown")
            grouped[sig][category].append((r["ticker"], code))

        total = len(rows)
        collapsed = total >= 6  # threshold for compact rendering

        lines = [f"*Filtered Trades — {scope_label} ({total})*"]
        sig_order = ["magna53", "9m_day2", "shadow_orb_5m",
                     "parabolic_short"]
        seen = list(grouped.keys())
        for sig in sig_order + [s for s in seen if s not in sig_order]:
            buckets = grouped.get(sig)
            if not buckets:
                continue
            n = sum(len(v) for v in buckets.values())
            emoji = strategy_emoji.get(sig, "•")
            label = strategy_label.get(sig, sig)
            lines.append(f"\n{emoji} *{label}* ({n})")
            for category in ("filter", "setup", "block", "infra", "window", "other"):
                items = buckets.get(category)
                if not items:
                    continue
                if collapsed:
                    by_code: dict[str, list[str]] = defaultdict(list)
                    for tk, code in items:
                        by_code[code].append(tk)
                    bits = [
                        f"{code} ({len(tks)}): {', '.join(tks)}" if len(tks) > 1
                        else f"{code}: {tks[0]}"
                        for code, tks in by_code.items()
                    ]
                    lines.append(f"  • _{category}_ — {' · '.join(bits)}")
                else:
                    for tk, _code in items:
                        # Find original row to humanize the full reason
                        full = next(
                            (r["skip_reason"] for r in rows
                             if r["ticker"] == tk and (r["signal_type"] or "magna53") == sig),
                            None,
                        )
                        lines.append(f"  • `{tk}` — {humanize(full)}")

        lines.append("\n_Use `/why TICKER` for the full reason + lifecycle._")
        return self._ok(request, result="\n".join(lines))

    async def _handle_trades_query(self, request: AgentRequest, ticker: str | None = None,
                                   book: str | None = None) -> AgentResponse:
        """
        Show paper trade history with entry/exit prices, P&L, stops.
        'my trades' / 'show trades'     — recent 20 trades (all statuses)
        'open trades'                   — only open positions
        'closed trades'                 — only closed
        'paper p&l'                     — running totals only
        'entry/exit for TVTX'           — single ticker detail

        When LIVE_TRADING_ENABLED=true, queries mi_live_trades. The LIST views and the TOTALS
        footer are the LIVE (real-money) book only. A TICKER query (`/trades TICKER`) shows that
        ticker's rows from BOTH books, each tagged with its book (`mode_prefix`), because the
        low-cap paper lane (`magna53_smallcap`, paper since 2026-10-11) keeps its positions in
        mi_live_trades with account_mode='paper' (#624) and would otherwise be unreachable.
        When false, queries mi_paper_trades (EOD sim).

        `book="paper"` (2026-11-19, typed in the Apollo Paper chat) narrows EVERYTHING — the ticker
        rows, the totals footer, the broker reads — to the paper book and badges the page paper.
        Anything else is the unchanged live behaviour.
        """
        from agents.market_intelligence.constants import LIVE_TRADING_ENABLED, strategy_mode_prefix
        task = request.task.lower()
        pool = await get_pool()

        # Structured grouped view for "filtered/skipped trades" — by strategy
        # then by skip_reason category. Single-ticker drill-downs still use
        # the per-row view below.
        if (("filtered" in task or "skipped" in task) and ticker is None
                and "open" not in task and "closed" not in task):
            return await self._handle_filtered_trades_grouped(request)

        where_clauses = ["1=1"]
        params: list = []
        paper_book = bool(LIVE_TRADING_ENABLED and book == "paper")

        if LIVE_TRADING_ENABLED:
            # mi_live_trades: "open" = filled + remaining_shares > 0
            table = "mi_live_trades"
            entry_col = "entry_price"
            if paper_book:
                # the PAPER chat's book: one named mode, bound as a parameter (never an absent condition)
                where_clauses.append(f"account_mode = ${len(params)+1}")
                params.append("paper")
                if ticker:
                    where_clauses.append(f"ticker = ${len(params)+1}")
                    params.append(ticker.upper())
            elif ticker:
                # both books, named explicitly (never an absent condition) — see the docstring.
                where_clauses.append("account_mode IN ('live', 'paper')")
                where_clauses.append(f"ticker = ${len(params)+1}")
                params.append(ticker.upper())
            else:
                # The LIST views stay the real-money book (#447).
                where_clauses.append("account_mode = 'live'")   # mode-ok: #447 list views = the real-money book
            if "open" in task and "closed" not in task:
                where_clauses.append("status IN ('filled', 'order_placed') AND remaining_shares > 0")
            elif "closed" in task and "open" not in task:
                where_clauses.append(f"status = ${len(params)+1}")
                params.append("closed")
            elif "skipped" in task or "filtered" in task:
                where_clauses.append("status IN ('skipped', 'cancelled', 'order_failed')")
            open_statuses = ("filled", "order_placed", "pending_confirmation", "confirmed")
            label = ("Trade History (live + paper books · totals = live book)" if ticker
                     else "Live Trade History (Alpaca · real money)")
            if paper_book:
                label = "📄 PAPER — not real money · Trade History (paper book)"
        else:
            table = "mi_paper_trades"
            entry_col = "last_entry_price"
            if ticker:
                where_clauses.append(f"ticker = ${len(params)+1}")
                params.append(ticker.upper())
            if "open" in task and "closed" not in task:
                where_clauses.append(f"status = ${len(params)+1}")
                params.append("open")
            elif "closed" in task and "open" not in task:
                where_clauses.append(f"status = ${len(params)+1}")
                params.append("closed")
            elif "skipped" in task or "filtered" in task:
                where_clauses.append(f"status = ${len(params)+1}")
                params.append("skipped")
            open_statuses = ("open",)
            label = "Paper Trade History (EOD sim)"

        where = " AND ".join(where_clauses)

        # mi_paper_trades has entries column; mi_live_trades has entry_attempt int instead
        entries_col = "entries" if not LIVE_TRADING_ENABLED else "NULL::jsonb AS entries"
        attempt_col = "entry_attempt" if LIVE_TRADING_ENABLED else "NULL::int AS entry_attempt"
        # A ticker view spans both books: tag each row with its own (#624).
        tag_rows = bool(LIVE_TRADING_ENABLED and ticker)
        mode_col = ", account_mode" if tag_rows else ""
        async with pool.acquire() as conn:
            # entry_shares pulled for live-mode timeline rendering (paper has
            # the column too via entries[0].shares, but living off the
            # mi_paper_trades column directly is simpler if it exists).
            shares_col = "entry_shares" if LIVE_TRADING_ENABLED else "NULL::float AS entry_shares"
            rows = await conn.fetch(f"""
                SELECT ticker, alert_date, ep_score, ep_score_scale, gap_pct, catalyst_quality, regime,
                       status, skip_reason,
                       {entry_col} AS entry_price, orb_high, orb_low, stop_price,
                       total_pnl, hold_days,
                       exits, {entries_col}, {attempt_col}, {shares_col}{mode_col}
                FROM {table}
                WHERE {where}
                ORDER BY alert_date DESC
                LIMIT 20
            """, *params)

            # Running totals
            if LIVE_TRADING_ENABLED:
                # the book literal comes from a closed two-value choice (never user text); #447: live
                # unless the paper chat asked
                _totals_book = "paper" if paper_book else "live"
                totals = await conn.fetchrow(f"""
                    SELECT
                        COUNT(*) FILTER (WHERE status NOT IN ('skipped','cancelled','order_failed')) as total,
                        COUNT(*) FILTER (WHERE status IN ('filled','order_placed') AND remaining_shares > 0) as open_count,
                        COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl > 0)  as winners,
                        COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl <= 0) as losers,
                        COALESCE(SUM(total_pnl) FILTER (WHERE status = 'closed'), 0) as realized_pnl,
                        COUNT(*) FILTER (WHERE status IN ('skipped','cancelled','order_failed')) as filtered_count
                    FROM mi_live_trades
                    WHERE account_mode = '{_totals_book}'  -- mode-ok: #447 one named book, chosen by the chat
                """)
            else:
                totals = await conn.fetchrow("""
                    SELECT
                        COUNT(*) FILTER (WHERE status NOT IN ('skipped')) as total,
                        COUNT(*) FILTER (WHERE status = 'open')           as open_count,
                        COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl > 0)  as winners,
                        COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl <= 0) as losers,
                        COALESCE(SUM(total_pnl) FILTER (WHERE status = 'closed'), 0) as realized_pnl,
                        COUNT(*) FILTER (WHERE status = 'skipped') as filtered_count
                    FROM mi_paper_trades
                """)

        if not rows and not ticker:
            return self._ok(request, result="No paper trades recorded yet.")
        if not rows and ticker:
            if paper_book:
                return self._ok(request, result=f"📄 PAPER — no trades found for {ticker.upper()} in the paper book.")
            if tag_rows:
                return self._ok(request, result=f"No trades found for {ticker.upper()} in the live or paper book.")
            return self._ok(request, result=f"No paper trades found for {ticker.upper()}.")

        from agents.market_intelligence.backtester.tracker import (
            parse_json_list, format_trade_attempts, format_trade_attempts_live,
            _attempt_count,
        )

        lines = [f"*{label}*\n"]

        is_skipped = lambda r: r["status"] not in ("open", "closed", "filled", "order_placed", "pending_confirmation", "confirmed")

        # #706: size-of-equity + stop % for every FILLED live row, each read from and measured
        # against ITS OWN account (the ticker view mixes the live and paper books, so the row's
        # `account_mode`; the list views are the live book by their WHERE). One account read per
        # distinct mode, fresh, never cached. The EOD-sim paper table has no broker -> no stats.
        from agents.market_intelligence.trade_stats import (
            fmt_return_suffix, fmt_stat_line, read_open_position_stats,
        )
        _stat_idx = [i for i, r in enumerate(rows) if LIVE_TRADING_ENABLED and r["status"] == "filled"]
        _stats_by_idx: dict[int, tuple[dict, float | None]] = {}
        if _stat_idx:
            from agents.market_intelligence import execution_client as alpaca  # facade (#256 W1-s2)
            _items, _eq_by_mode = await read_open_position_stats(
                [{"ticker": rows[i]["ticker"], "stop_price": rows[i]["stop_price"],
                  "account_mode": (rows[i]["account_mode"] if tag_rows else ("paper" if paper_book else "live"))} for i in _stat_idx],
                get_position=alpaca.get_position, get_account=alpaca.get_account, default_mode="live",
            )
            for i, _it in zip(_stat_idx, _items):
                _stats_by_idx[i] = (_it["stats"], _eq_by_mode.get(_it["mode"]))

        for _i, r in enumerate(rows):
            is_open = r["status"] in open_statuses
            pnl_positive = (r["total_pnl"] or 0) > 0
            status_emoji = "🟡" if is_open else ("✅" if pnl_positive else ("⊘" if is_skipped(r) else "❌"))
            date_str = r["alert_date"].strftime("%b %d")
            score = (f"score={score_with_marks(r)}"
                     if r["ep_score"] else "")
            gap = f"gap={r['gap_pct']:.1f}%" if r["gap_pct"] else ""

            num_attempts = r.get("entry_attempt") or _attempt_count(r.get("entries"))
            att_str = f" {num_attempts}x" if num_attempts > 1 else ""

            # mode_prefix already carries its trailing space; the book tag sits between the status
            # emoji and the ticker so a mixed ticker view reads row by row. Never at the START of
            # the message: the sender routes a paper-tagged message to the paper chat.
            book_tag = strategy_mode_prefix(r["account_mode"]) if tag_rows else ""
            header = f"{status_emoji} {book_tag}*{r['ticker']}* {date_str} {gap} {score}{att_str}"
            lines.append(header)

            if is_skipped(r):
                from agents.market_intelligence.broker.skip_reasons import humanize
                lines.append(f"  Filtered: {humanize(r['skip_reason']) or 'unknown'}")
                continue

            # Live trades: rebuild timeline from entry_attempt + exits[]
            # (mi_live_trades has no `entries` JSONB). Paper trades: use
            # the legacy entries-based formatter against mi_paper_trades.
            if LIVE_TRADING_ENABLED:
                lines += format_trade_attempts_live(dict(r), prefix="  ")
            else:
                lines += format_trade_attempts(r.get("entries"), r.get("exits"), prefix="  ")

            # Summary
            if not is_open:
                # #706: the trade's % win/loss beside the $ (omitted when there is no entry/shares
                # frame — e.g. the EOD-sim paper table — never a made-up one).
                _ret_str = fmt_return_suffix(r)
                lines.append(f"  *Total P&L: ${r['total_pnl']:+,.2f}*{_ret_str} ({r['hold_days']}d)")
            else:
                stop_str = f"  Stop: ${r['stop_price']:.2f}" if r["stop_price"] else ""
                lines.append(f"  Open — {r['hold_days']}d{stop_str}")
                _st = _stats_by_idx.get(_i)
                if _st is not None:
                    lines.append(fmt_stat_line(stats=_st[0], equity=_st[1]))

        # Totals footer
        t = totals
        closed_count = (t["winners"] or 0) + (t["losers"] or 0)
        win_rate = (t["winners"] / closed_count * 100) if closed_count > 0 else 0
        lines.append(
            f"\n*Totals:* {t['total']} traded · {t['open_count']} open · "
            f"{closed_count} closed ({win_rate:.0f}% win) · "
            f"P&L ${float(t['realized_pnl']):+,.2f} · {t['filtered_count']} filtered"
        )

        return self._ok(request, result="\n".join(lines))

    async def _handle_theme_only(self, request: AgentRequest) -> AgentResponse:
        """Re-run just the theme engine using existing RS data. No Polygon calls — fast.

        Awaits the full theme engine run (no background task) so the result flows back
        through the normal orchestrator→Telegram channel. Orchestrator timeout is 360s.
        Returns the hierarchical ecosystem board — same shared renderer as /themes
        (ADR 0032; flat comp-ranked fallback when no mapping exists).
        """
        from agents.market_intelligence.briefing import _compute_scored_themes
        from agents.market_intelligence.theme_ecosystems import (
            format_ecosystem_board, load_ecosystem_assignments,
        )

        task_lower = request.task.lower()
        wants_brief = any(k in task_lower for k in ["brief", "send", "briefing"])
        today_str = et_today().strftime("%Y-%m-%d")

        try:
            logger.info("Theme-only run starting...")
            themes, changelog = await run_theme_engine()
            logger.info("Theme-only run complete")

            # Get RS data for all theme tickers + prior scores (for delta)
            all_tickers = list({tk for t in themes for tk in (t.get("tickers") or [])})
            if all_tickers:
                theme_rs_data, prior_scores = await asyncio.gather(
                    get_rs_for_tickers(today_str, all_tickers),
                    get_prior_theme_scores(today_str),
                )
            else:
                theme_rs_data, prior_scores = {}, {}

            scored_themes, fading = _compute_scored_themes(themes, theme_rs_data, prior_scores or {})

            lines = [f"*THEME ENGINE — {len(scored_themes)} active*"]

            # Changelog notes (removals/pruning)
            revalidated = [e for e in changelog if e.get("type") == "ticker_revalidated_out"]
            pruned = [e for e in changelog if e.get("type") == "ticker_pruned"]
            if revalidated:
                removed = ", ".join(f"{e['ticker']} from {e['theme']}" for e in revalidated)
                lines.append(f"_Removed: {removed}_")
            if pruned:
                lines.append(f"_Pruned {len(pruned)} weak stock(s)_")

            # ADR 0032 Phase 1 — same hierarchical board as /themes (one shared
            # renderer; the two surfaces disagreeing on ordering was itself a
            # litmus finding). Flat comp-ranked fallback when no mapping exists.
            eco_map = await load_ecosystem_assignments()
            lines += format_ecosystem_board(scored_themes, fading, theme_rs_data, eco_map)

            if wants_brief:
                asyncio.create_task(send_evening_briefing())
                lines.append("\n_Evening briefing sending..._")

            return self._ok(request, result="\n".join(lines))
        except PerplexityUnavailableError as e:
            # Hard abort — Perplexity is down (401/402). Already sent Telegram alert from
            # run_theme_engine. Surface the error explicitly — no silent fallback.
            return self._error(
                request,
                error=(
                    f"🚨 Theme engine ABORTED — Perplexity API unavailable.\n\n"
                    f"{e}\n\n"
                    f"No theme data was changed. Add API credits then retry."
                ),
            )
        except Exception as e:
            logger.error(f"Theme-only run failed: {e}", exc_info=True)
            return self._error(request, error=f"Theme engine failed: {e}")

    async def _handle_ep_query(self, request: AgentRequest) -> AgentResponse:
        from agents.market_intelligence.db import latest_market_data_date
        today = et_today()
        # Resolve to most recent date with EP scan data — covers weekends, holidays,
        # AND the post-midnight pre-scan window on weekdays (today exists per the
        # calendar but no scan has run yet, so strict alert_date=today is empty).
        query_date = await latest_market_data_date(today) or today
        query_str = query_date.strftime("%Y-%m-%d")
        if query_date == today:
            data_tag = ""
        else:
            data_tag = f" _(data: {query_date.strftime('%a %b %-d').lstrip('0')})_"
        alerts = await get_today_ep_alerts(query_str)
        regime = await get_current_regime()
        _acting_bar, _ = await acting_ep_bar(regime.get("ep_threshold"))   # the bar that ACTS (#533), not the regime row's

        if not alerts:
            result = (
                f"No EP alerts for {query_str}.{data_tag}\n"
                f"Market regime: {regime.get('regime')} (EP bar: {_acting_bar}+).\n"
                f"EP scanning runs every 5 min from 7:00–9:30 AM ET."
            )
        else:
            high = [e for e in alerts if e.get("score_tier") == "HIGH"]
            moderate = [e for e in alerts if e.get("score_tier") == "MODERATE"]
            # Shared EP message builder so the HUD /ep view, the /eps_detail
            # drill-down, and the briefing all render identically (code-ticker /
            # bold-gap headline + truncated italic catalyst, blank-line separated).
            from agents.market_intelligence.briefing import format_ep_message
            header = f"*EP alerts for {query_str}*{data_tag} — {len(high)} HIGH, {len(moderate)} MODERATE"
            result = format_ep_message(header, alerts)

        return self._ok(request, result=result, data={"ep_alerts": alerts})

    async def _handle_ep_diagnostic(self, ticker: str, request: AgentRequest) -> AgentResponse:
        """
        Diagnose why a specific ticker was not flagged as an EP.
        Checks scan log first (definitive), then reconstructs from current data.
        Fetches real news so the answer is specific — not generic.
        """
        from datetime import timedelta

        today = et_today()
        today_str = today.strftime("%Y-%m-%d")

        lines = [f"`{ticker}` — EP Diagnostic\n"]
        root_cause = None

        # ── Check scan log first — definitive if we have it ──────────────────
        scan_entry = None
        try:
            day_log = await get_ep_scan_log(today_str)
            scan_entry = next((r for r in day_log if r["ticker"] == ticker), None)
            if not scan_entry:
                # Check yesterday too (gap may have been yesterday's event)
                yesterday_log = await get_ep_scan_log((today - timedelta(days=1)).strftime("%Y-%m-%d"))
                scan_entry = next((r for r in yesterday_log if r["ticker"] == ticker), None)
        except Exception as e:
            logger.warning(f"/why {ticker}: scan-log lookup failed: {e}")

        if scan_entry:
            if scan_entry.get("filter_reason"):
                root_cause = scan_entry["filter_reason"]
                lines.append(f"❌ *Scan log says*: {root_cause}")
                if scan_entry.get("gap_pct"):
                    lines.append(f"   Gap at scan time: {scan_entry['gap_pct']:.1f}%")
            elif scan_entry.get("ep_score"):
                score = shown_score(scan_entry)
                tier = scan_entry.get("score_tier") or "below threshold"
                lines.append(f"✅ Passed all filters — scored {score:.0f} ({tier})")
                if tier not in ("HIGH", "MODERATE"):
                    # Side-agnostic since the #533 rescale: separation side has
                    # no MODERATE cutline (skip = below the presented bar);
                    # legacy side's cutline is 50. The skip row's filter_reason
                    # (handled above) carries the exact acting number.
                    root_cause = f"score {score:.0f} was below the alert bar"
            lines.append("")

        # ── Reconstruct from current data if no scan log entry ───────────────
        if not scan_entry:
            lines.append("_(No scan log entry found — reconstructing from current data)_\n")

        # `_pool` was never defined in this module — the reconstruct path raised NameError whenever no
        # scan-log row existed (found 2026-10-03 by the #466 sweep). `get_pool` is imported at module top.
        pool = await get_pool()

        async def _get_recent_closes():
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """SELECT trade_date, close, volume FROM mi_daily_closes
                       WHERE ticker = $1 ORDER BY trade_date DESC LIMIT 10""",
                    ticker,
                )
            return [dict(r) for r in rows]

        async def _get_recent_ep():
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """SELECT alert_date, ep_score, score_tier, gap_pct
                       FROM mi_ep_alerts WHERE ticker = $1
                       ORDER BY alert_date DESC LIMIT 3""",
                    ticker,
                )
            return [dict(r) for r in rows]

        closes_data, recent_ep, rs_result, regime, news = await asyncio.gather(
            _get_recent_closes(),
            _get_recent_ep(),
            score_single_ticker(ticker),
            get_current_regime(),
            search_news_perplexity(
                f"What happened with {ticker} stock recently? Why did it move? Latest catalyst.",
                recency="week", fresh=True,  # a human asked; never serve cached news
            ),
            return_exceptions=True,
        )

        if isinstance(closes_data, Exception):
            closes_data = []
        if isinstance(recent_ep, Exception):
            recent_ep = []
        if isinstance(rs_result, Exception):
            rs_result = {}
        if isinstance(regime, Exception):
            regime = {}
        if isinstance(news, Exception):
            news = ""

        # The bar that ACTS (#533): the uniform separation bar while the toggle is ON, else the
        # regime row's per-regime bar — never the stored regime bar alone (it does not act when ON).
        ep_threshold, _sep_on = await acting_ep_bar(
            regime.get("ep_threshold", 70) if isinstance(regime, dict) else 70)
        regime_label = regime.get("regime", "Unknown") if isinstance(regime, dict) else "Unknown"

        # ── Run filters in order, same as ep_detector.py ─────────────────────

        # 1. Price filter
        prev_close = closes_data[0]["close"] if closes_data else None
        if prev_close is not None:
            if prev_close < MIN_PREV_CLOSE:
                root_cause = f"Price ${prev_close:.2f} is below the ${MIN_PREV_CLOSE:.0f} minimum — sub-${MIN_PREV_CLOSE:.0f} stocks are filtered before any other checks."
                lines.append(f"❌ *Price filter*: ${prev_close:.2f} < ${MIN_PREV_CLOSE:.0f} minimum\n   → {root_cause}")
            else:
                lines.append(f"✅ Price: ${prev_close:.2f} (≥ ${MIN_PREV_CLOSE:.0f})")
        else:
            lines.append("⚠️ Price: no data in universe — ticker not tracked in mi_daily_closes")
            root_cause = f"{ticker} has no price history in the system. It was never scored by the RS engine and can't be evaluated by the EP scanner."

        # 2. Extension filter (already up 50%+ in prior 5 days before the gap)
        if root_cause is None and len(closes_data) >= 6:
            close_5d_ago = closes_data[5]["close"]
            prev = closes_data[0]["close"]
            if close_5d_ago and close_5d_ago > 0:
                extension_pct = (prev - close_5d_ago) / close_5d_ago * 100
                if extension_pct >= MAX_EXTENSION_PCT:
                    root_cause = f"Already up {extension_pct:.0f}% in the prior 5 days — the EP scanner skips stocks that have already run ≥{MAX_EXTENSION_PCT:.0f}% before the gap day."
                    lines.append(f"❌ *Extension filter*: up {extension_pct:.0f}% in last 5 days (max {MAX_EXTENSION_PCT:.0f}%)\n   → {root_cause}")
                else:
                    lines.append(f"✅ Extension: +{extension_pct:.1f}% over 5 days (< {MAX_EXTENSION_PCT:.0f}% limit)")

        # 3. EP cooldown (prior alert within 60 days)
        if root_cause is None and recent_ep:
            days_since = (today - recent_ep[0]["alert_date"]).days if hasattr(recent_ep[0]["alert_date"], "day") else 999
            if days_since < EP_COOLDOWN_DAYS:
                root_cause = f"EP alert was triggered {days_since} days ago (cooldown is {EP_COOLDOWN_DAYS} days). Same ticker won't re-alert until the cooldown expires."
                lines.append(f"❌ *Cooldown*: EP alert {days_since}d ago — cooldown is {EP_COOLDOWN_DAYS}d\n   → {root_cause}")
            else:
                lines.append(f"✅ Cooldown: last EP was {days_since}d ago (> {EP_COOLDOWN_DAYS}d)")
        elif root_cause is None:
            lines.append(f"✅ Cooldown: no prior EP alerts")

        # 4. RS vs regime threshold (informational — RS is not a hard filter but affects score)
        if root_cause is None:
            if isinstance(rs_result, dict) and "rs_composite" in rs_result:
                rs = rs_result["rs_composite"]
                lines.extend(_rs_vs_bar_lines(rs, ep_threshold, regime_label, _sep_on))
            else:
                lines.append(f"⚠️ RS: no score available — ticker may not be in the RS universe")

        # 5. Gap size check (if we can infer from recent closes)
        if root_cause is None and len(closes_data) >= 2:
            # Best estimate: today's close vs yesterday's close
            today_close = closes_data[0]["close"]
            prev = closes_data[1]["close"]
            implied_gap = (today_close - prev) / prev * 100 if prev else 0
            if implied_gap < MIN_GAP_PCT:
                root_cause = f"Implied gap {implied_gap:.1f}% is below the {MIN_GAP_PCT:.0f}% minimum. This may reflect a within-day move rather than an overnight gap."
                lines.append(f"❌ *Gap size*: ~{implied_gap:.1f}% (minimum is {MIN_GAP_PCT:.0f}%)\n   → {root_cause}")
            else:
                lines.append(f"✅ Gap: ~{implied_gap:.1f}% (≥ {MIN_GAP_PCT:.0f}%)")

        # ── Summary ───────────────────────────────────────────────────────────
        lines.append("")
        if root_cause:
            lines.append(f"*Root cause*: {root_cause}")
        else:
            lines.append(
                f"*No hard filter failure found.* {ticker} may have been:\n"
                f"• Ranked outside the top-20 gap candidates at scan time (only top 20 by gap% are scored)\n"
                f"• EP score below {ep_threshold} after MAGNA53 scoring (catalyst classified as routine)\n"
                f"• The gap happened after the 9:30 AM ET scan window closed"
            )

        # ── News context ──────────────────────────────────────────────────────
        if news and isinstance(news, str) and len(news) > 20:
            lines.append(f"\n*What happened*: {news[:600].strip()}")
        elif not news:
            lines.append("\n*News*: no recent catalyst found via search")

        return self._ok(request, result="\n".join(lines))

    async def _handle_ep_history(self, request: AgentRequest) -> AgentResponse:
        """Show EP alerts + filtered candidates from the past N days grouped by date."""
        import re as _re
        task = request.task.lower()

        # Parse optional day window — "last 7 days", "7d", "past 30 days"
        days = 14
        m = _re.search(r'(\d+)\s*d(?:ay)?s?', task)
        if m:
            days = min(int(m.group(1)), 90)

        alerts, scan_log = await asyncio.gather(
            get_ep_history(days),
            get_ep_scan_log_history(days),
            return_exceptions=True,
        )
        if isinstance(alerts, Exception):
            alerts = []
        if isinstance(scan_log, Exception):
            scan_log = {}

        if not alerts and not scan_log:
            return self._ok(request, result=f"No EP scan data in the past {days} days.")

        # Build per-date alert index
        from collections import defaultdict
        alerts_by_date: dict = defaultdict(list)
        for a in (alerts or []):
            alerts_by_date[str(a["alert_date"])].append(a)

        # All dates with any activity
        all_dates = sorted(set(list(alerts_by_date.keys()) + list(scan_log.keys())), reverse=True)

        lines = [f"*EP Scan Log — last {days} days*\n"]
        for dt in all_dates:
            day_alerts = alerts_by_date.get(dt, [])
            day_scan = scan_log.get(dt, [])
            # Filtered = in scan log with a filter_reason (not None)
            filtered = [r for r in day_scan if r.get("filter_reason")]

            high = [a for a in day_alerts if a.get("score_tier") == "HIGH"]
            mod  = [a for a in day_alerts if a.get("score_tier") == "MODERATE"]
            header = f"*{dt}*"
            parts = []
            if high or mod:
                parts.append(f"{len(high)} HIGH  {len(mod)} MODERATE")
            if filtered:
                parts.append(f"{len(filtered)} filtered")
            lines.append(f"{header} — " + ("  |  ".join(parts) if parts else "no activity"))

            for a in day_alerts:
                tier_icon = "🔥" if a.get("score_tier") == "HIGH" else "⚡"
                rs_str = f"  RS {a['rs_composite']:.0f}" if a.get("rs_composite") else ""
                lines.append(
                    f"  {tier_icon} `{a['ticker']}` score {score_with_marks(a, row_date=dt)}"
                    f"  gap {a['gap_pct']:.1f}%  {a.get('catalyst_quality','?')}{rs_str}"
                )

            for r in filtered:
                lines.append(
                    f"  ✗ `{r['ticker']}` gap {r['gap_pct']:.1f}%"
                    f"  — {r['filter_reason']}"
                )
            lines.append("")

        return self._ok(request, result="\n".join(lines).strip(), data={"ep_alerts": alerts})

    async def _handle_crypto_query(self, request: AgentRequest) -> AgentResponse:
        """Route crypto sub-commands. Telegram surfaces are gated by CRYPTO_RS_ENABLED."""
        from agents.market_intelligence.crypto.briefing import (
            render_crypto_top, render_alt_season_status,
        )

        task = (request.task or "").strip().lower()

        # /altseason or "alt season" -> trigger status
        if "altseason" in task or "alt season" in task or "btc dominance" in task \
                or "btc.d" in task or "stablecoin flow" in task or "total3" in task:
            body = await render_alt_season_status()
            return self._ok(request, result=body, data={})

        # /crypto <category> -> top RS within category
        # /crypto -> top 10 overall
        category: str | None = None
        cleaned = (
            task.replace("/crypto", "")
                .replace("crypto", "")
                .strip()
        )
        if cleaned:
            # Map common phrasings to CG category slugs.
            cleaned = cleaned.split()[0]  # first remaining word
            slug_aliases = {
                "ai": "artificial-intelligence",
                "memes": "meme-token",
                "meme": "meme-token",
                "privacy": "privacy-coins",
                "defi": "decentralized-finance-defi",
                "depin": "depin",
                "rwa": "real-world-assets-rwa",
                "solana": "solana-ecosystem",
                "base": "base-ecosystem",
            }
            category = slug_aliases.get(cleaned, cleaned)

        body = await render_crypto_top(category=category, limit=10)
        return self._ok(request, result=body, data={"category": category})

    async def _handle_regime_query(self, request: AgentRequest) -> AgentResponse:
        from agents.market_intelligence.briefing import _format_regime_section

        regime = await get_current_regime()
        # Use the same rich traffic-light formatter as the evening brief —
        # SPY/QQQ MAs, VIX context, Stockbee breadth (primary + secondary),
        # momentum counts, T2108, EP filter. One source of truth for regime
        # display across briefings and on-demand queries.
        # NB: _format_regime_section already embeds the grouped-why description
        # (briefing.py) — appending it again here double-printed it (7/2 review fix).
        result = _format_regime_section(await annotate_acting_bar(regime), section_num=1)
        # /breadth merged into /regime (operator 6/14: "keep it simple") — append the
        # full Stockbee 10-day cluster matrix after the regime summary. Degrade gracefully:
        # a matrix-render failure must not error the whole /regime (the regime section is
        # the load-bearing answer; the matrix is the appended detail).
        try:
            matrix = await self._render_breadth_matrix()
            if matrix:
                result += "\n\n" + matrix
        except Exception as e:
            logger.warning(f"/regime breadth matrix render failed (regime section unaffected): {e}")
        return self._ok(request, result=result, data=regime)

    async def _handle_rs_query(self, request: AgentRequest) -> AgentResponse:
        today_str = et_today().strftime("%Y-%m-%d")
        leaders = await get_rs_leaders(today_str, limit=20)

        if not leaders:
            return self._ok(
                request,
                result="No RS data yet. Run `/data/refresh` or wait for the nightly 6 AM pull.",
            )

        # Group by sector
        by_sector: dict[str, list] = {}
        no_sector = []
        for s in leaders:
            sector = s.get("sector")
            if sector:
                by_sector.setdefault(sector, []).append(s)
            else:
                no_sector.append(s)

        lines = [f"Top RS leaders ({today_str}):"]
        if by_sector:
            for sector, stocks in list(by_sector.items())[:8]:
                top = stocks[:3]
                tickers = ", ".join(f"{s['ticker']} ({(s.get('rs_composite') or 0):.0f})" for s in top)
                lines.append(f"*{sector}*: {tickers}")
        else:
            for s in no_sector[:15]:
                lines.append(f"#{s.get('rs_rank')} {s['ticker']} — RS {(s.get('rs_composite') or 0):.0f}")

        return self._ok(request, result="\n".join(lines), data={"leaders": leaders})

    async def _handle_briefing_query(self, request: AgentRequest) -> AgentResponse:
        task_lower = request.task.lower()
        wants_morning = any(k in task_lower for k in ["morning", "pre-market", "premarket", "pre market"])
        wants_evening = any(k in task_lower for k in ["evening", "eod", "end of day", "after close", "nightly"])
        if wants_evening and not wants_morning:
            await send_evening_briefing()
        else:
            await send_morning_briefing()
        return self._ok(request, result="Briefing sent.")

    async def _handle_theme_query(self, request: AgentRequest) -> AgentResponse:
        from agents.market_intelligence.briefing import _compute_scored_themes
        from agents.market_intelligence.theme_ecosystems import (
            format_ecosystem_board, load_ecosystem_assignments,
        )

        today_str = et_today().strftime("%Y-%m-%d")
        themes = await get_today_themes(today_str)

        if not themes:
            return self._ok(
                request,
                result="No theme data yet — themes are generated during the nightly data pull (6 AM ET) or via /data/refresh.",
            )

        data_date = themes[0].get("theme_date", today_str)
        if hasattr(data_date, "isoformat"):
            data_date = data_date.isoformat()

        all_tickers = list({tk for t in themes for tk in (t.get("tickers") or [])})
        # load_ecosystem_assignments rides the gather (#473) — independent of
        # the RS/regime fetches, and fail-safe ({} on any DB error).
        theme_rs_data, prior_scores, regime, eco_map = await asyncio.gather(
            get_rs_for_tickers(data_date, all_tickers) if all_tickers else asyncio.sleep(0),
            get_prior_theme_scores(today_str),
            get_current_regime(),
            load_ecosystem_assignments(),
        )
        if theme_rs_data is None:
            theme_rs_data = {}

        scored_themes, fading = _compute_scored_themes(themes, theme_rs_data, prior_scores or {})

        regime_str = ""
        if regime:
            regime_str = f" — Regime: {regime.get('regime', '?')} | VIX {regime.get('vix', '?')}"

        # ADR 0032 Phase 1 — hierarchical ecosystem board: ecosystems ranked
        # by boosted D3 score, sub-themes nested with global rank, Fading
        # struck-through inside its ecosystem, stage as a per-line tag. This
        # replaces the stage-grouped render whose ["Accelerating","Nascent",
        # "Mainstream"] order buried the strongest MATURE themes below the
        # Nascent 2-member noise (verified litmus FAIL, ADR 0032 §Context).
        # Empty mapping (pre-backfill / DB hiccup) → flat comp-ranked list.
        lines = [f"*{len(scored_themes)} Active Themes — {data_date}{regime_str}*"]
        lines += format_ecosystem_board(scored_themes, fading, theme_rs_data, eco_map)

        # #167 nascent narrative themes (shadow/advisory) — cross-sector / govt-policy
        # themes the RS+correlation engine structurally misses, grouped from
        # catalyst-narrative (e.g. the 5/28 drone cohort). NOT live; accruing toward a
        # promote-gate. Error-wrapped: advisory only, must never break /themes.
        try:
            from agents.market_intelligence.theme_engine import evaluate_narrative_themes
            narr = await evaluate_narrative_themes(days=5)
            if narr:
                lines.append("\n🌱 *Nascent narrative themes* _(shadow — experimental, not live)_")
                for n in narr[:6]:
                    tks = " · ".join((n.get("tickers") or [])[:6])
                    recall = "live-missed ✓" if not n.get("live_unified") else "in-live"
                    if n.get("pending"):
                        act = "ret pending"
                    elif n.get("avg_return_pct") is not None:
                        act = f"ret {n['avg_return_pct']:+.1f}%"
                    else:
                        act = "ret n/a"
                    lines.append(f"  • *{n['name']}* ({n['run_date']}): {tks}")
                    lines.append(f"      _{recall} · {act}_")
        except Exception as e:
            logger.warning(f"/themes: nascent narrative-themes section failed (non-fatal): {e}")

        # #322 judge-inferred theme gaps (shadow/advisory) — a PROACTIVE surface,
        # deliberately reading `get_shadow_theme_candidates` (NOT
        # `get_narrative_theme_candidates`, which feeds the judge's OWN
        # active_narratives input) so display stays fully separate from the
        # anti-circularity wall (judge_theme_gap.py). These are single-name
        # judge classifications neither theme lane tracked (the JBL AI-infra
        # class) — below the 3-member /promotetheme bar until same-sector/day
        # fires accrue a cohort; shown here so the gap is visible today instead
        # of only via a reactive /themes <name> lookup (verify-operator-facing-
        # surface: correct DB rows are not the same as an operator-visible
        # surface). Error-wrapped: advisory only, must never break /themes.
        try:
            from agents.market_intelligence.db import get_shadow_theme_candidates
            jtg_cands = [
                c for c in await get_shadow_theme_candidates(days=7, include_probe=True)
                if c.get("source") == "judge_inferred"
            ]
            if jtg_cands:
                lines.append("\n🔎 *Judge-inferred theme gaps* _(shadow — neither lane tracked)_")
                for c in jtg_cands[:6]:
                    tks = " · ".join((c.get("tickers") or [])[:6])
                    n_members = len(c.get("tickers") or [])
                    bar = "" if n_members >= 3 else f" ({n_members}/3 toward /promotetheme)"
                    lines.append(f"  • *{c['name']}*: {tks}{bar}")
        except Exception as e:
            logger.warning(f"/themes: judge-inferred theme-gap section failed (non-fatal): {e}")

        return self._ok(request, result="\n".join(lines), data={"themes": themes})

    async def _handle_promotetheme(self, request: AgentRequest) -> AgentResponse:
        """Promote an emerging-theme synthesis CANDIDATE (mi_theme_candidates_shadow) into a LIVE
        mi_themes theme — the one-tap action for the 🔭 Emerging-theme synthesis alert (operator 6/29:
        decision-alerts must carry the action). The promoted theme behaves like ANY other (verified):
        daily discovery re-writes it while its cohort co-moves; the 7d recency cap ages it out if the
        cohort dissolves. No special treatment, no pinning. Themes are advisory (no money path).
        Usage: `/promotetheme <name>` — case-insensitive substring; an exact name disambiguates."""
        import re as _re
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.theme_engine import promote_candidate_by_name
        body = _re.sub(r'^\s*/?promotetheme\b\s*', '', request.task or '', count=1,
                       flags=_re.IGNORECASE).strip()
        if not body:
            return self._ok(request, result=(
                "Usage: `/promotetheme <name>` — promote an emerging-theme candidate to a live theme.\n"
                "Example: `/promotetheme Rare & Orphan Disease Biotech Re-Rating`\n"
                "(substring match; the name is in the 🔭 Emerging-theme synthesis alert)."))
        try:
            res = await promote_candidate_by_name(body, et_today())
        except Exception as e:
            logger.exception(f"promotetheme failed: {e}")
            return self._error(request, f"Promote failed: {e}")
        return self._ok(request, result=_render_promote_result(res, body))

    async def _handle_vetoecosystem(self, request: AgentRequest) -> AgentResponse:
        """#471 ADR 0032 Phase 3 — the one-tap opt-out for an auto-promoting ecosystem
        (and the retro-retire of a live auto bucket). Usage: bare `/vetoecosystem` vetoes
        the ONE pending proposal (the tappable form in the 🆕 alert); `/vetoecosystem
        E-CODE` names one when several are pending, or retires a LIVE auto-promoted
        bucket (its themes go back to E-UNASSIGNED). Curated YAML buckets are refused.
        Theme STRUCTURE only — no money path (ecosystem_discovery.veto_ecosystem)."""
        import re as _re
        from agents.market_intelligence.ecosystem_discovery import (
            render_veto_result, veto_ecosystem,
        )
        body = _re.sub(r'^\s*/?vetoecosystem(@\w+)?\b\s*', '', request.task or '', count=1,
                       flags=_re.IGNORECASE).strip()
        try:
            res = await veto_ecosystem(body or None)
        except Exception as e:
            logger.exception(f"vetoecosystem failed: {e}")
            return self._error(request, f"Veto failed: {e}")
        return self._ok(request, result=render_veto_result(res))

    async def _handle_promotetheme_id(self, request: AgentRequest) -> AgentResponse:
        """One-tap button target for the 🔭 Emerging-theme synthesis alert (operator ask
        2026-08-17: "is it possible make this even easier like with one-click" — typing the
        long theme name by hand) and, since 2026-09-12, the 🧭 judge-named-group alert (#651:
        the seed row carries source 'judge_named'; include_probe=True below is what lets a
        non-allowlisted source resolve here, exactly as for 'coverage_probe' /
        'ecosystem_reactivation'). Internal-only dispatch key — never a user-typed/registered
        command (like /eps_detail, /trades_detail, /themes_detail); only the Telegram callback
        button (channels/telegram.py `tpromo:` prefix) ever sends it.

        Telegram's callback_data is capped at 64 BYTES — far too small for a name like
        "Resilient PNT: GPS-Alternative Timing & Navigation Infrastructure" — so the button
        carries a short deterministic hash of the name instead (`theme_synthesis.
        theme_candidate_short_id`, computed identically at alert-build time and here). This
        resolves the hash back to a name against the SAME `get_shadow_theme_candidates(days=7,
        include_probe=True)` window `promote_candidate_by_name` itself re-reads, then calls
        THAT function — zero promotion-logic duplication, byte-identical outcome to typing
        `/promotetheme <name>`.

        Stale taps: if the hash matches no candidate in the current 7-day window (aged out,
        or the row's name changed under a re-run), we refuse with a clear message rather than
        guess — never silently promote a different candidate. If the hash DOES resolve, the
        cohort's ticker set may have drifted since the alert was sent (the shadow lane
        upserts in place); that's identical to the typed command's own behavior — it promotes
        current membership, not a snapshot — and `_render_promote_result` echoes the actual
        tickers that landed, so the operator sees exactly what happened rather than assuming
        the alert's original list.

        Double taps: no dedup here — a second tap re-resolves the same hash to the same name
        and re-calls `promote_candidate_by_name`, which is itself idempotent (re-upserts the
        same row; `noop` fires once the row is a native live theme). Not this function's
        concern to alter (THE LINE: promotion behavior itself is off-limits).

        2026-12-03 (#651 scenario pages): the same `tpromo:` callback also carries the
        judge-named pages' three token-bearing buttons — `add.<page>.<token>.<i|a>`,
        `ren.<page>.<token>`, `sub.<page>.<token>`. A payload containing a DOT is one of those
        and goes to `judge_named_press.handle_press` (lock the page row, check its token, act,
        audit); a bare 12-hex payload is the promote above, unchanged. No channel change: the
        orchestrator forwards whatever followed `tpromo:` verbatim."""
        import re as _re
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.db import get_shadow_theme_candidates
        from agents.market_intelligence.theme_engine import promote_candidate_by_name
        from agents.market_intelligence.theme_synthesis import theme_candidate_short_id

        short_id = _re.sub(r'^\s*/?promotetheme_id\b\s*', '', request.task or '', count=1,
                            flags=_re.IGNORECASE).strip()
        if not short_id:
            return self._ok(request, result="Missing candidate id.")
        if "." in short_id:
            from agents.market_intelligence.judge_named_press import handle_press
            try:
                text = await handle_press(short_id, user_id=request.user_id,
                                          render_promote=_render_promote_result)
            except Exception as e:
                logger.exception(f"judge-named page press failed: {e}")
                return self._error(request, f"Press failed: {e}")
            return self._ok(request, result=text)
        try:
            cands = await get_shadow_theme_candidates(days=7, include_probe=True)
        except Exception as e:
            logger.exception(f"promotetheme_id candidate lookup failed: {e}")
            return self._error(request, f"Promote failed: {e}")
        matches = [c for c in cands if theme_candidate_short_id(c.get("name") or "") == short_id]
        if not matches:
            return self._ok(request, result=(
                "🔭 This candidate is no longer in the 7-day shadow window — it aged out, was "
                "renamed, or was already handled. `/themes` for current candidates."))
        name = matches[0]["name"]
        try:
            res = await promote_candidate_by_name(name, et_today())
        except Exception as e:
            logger.exception(f"promotetheme_id failed: {e}")
            return self._error(request, f"Promote failed: {e}")
        return self._ok(request, result=_render_promote_result(res, name))

    async def _handle_ladder_press(self, request: AgentRequest) -> AgentResponse:
        """`/ladder_press <demote|noaction> <page id>` — the #312 ladder breach page's two buttons
        (ADR 0022 §1: demotion is HIS one click). Internal-only dispatch key, never a user-typed or
        registered command — only `channels/telegram.py`'s `ladder:` callback sends it, after the
        shared authorization gate, carrying the pressing user's id as `request.user_id`. The whole
        decision (lock the page, compare the phase it showed with the row, move one rung through
        `update_strategy` or record No action, audit) is `ladder_press.handle_ladder_press`; this
        is delivery only."""
        import re as _re
        from agents.market_intelligence.ladder_press import handle_ladder_press
        # The third field is the page's own button TOKEN (#312 review): optional in the grammar so a
        # tokenless press (the orchestrator's LLM reaching this key through `call_market_agent`, or
        # anyone typing it) is REFUSED and audited by the press handler rather than answered
        # "malformed" — the refusal is the record.
        m = _re.match(r'^\s*/?ladder_press\s+([a-z_]+)\s+(\d+)(?:\s+([A-Za-z0-9_\-]+))?\s*$',
                      request.task or '', _re.IGNORECASE)
        if not m:
            return self._ok(request, result="Malformed ladder press — expected `<demote|noaction> <page id> <token>`.")
        try:
            text = await handle_ladder_press(m.group(1).lower(), int(m.group(2)), user_id=request.user_id,
                                             token=m.group(3))
        except Exception as e:
            logger.exception(f"ladder press failed: {e}")
            return self._error(request, f"Ladder press failed: {e}")
        return self._ok(request, result=text)

    async def _handle_theme_lookup(self, request: AgentRequest) -> AgentResponse:
        """Two-way theme lookup. `/themes TICKER` → the themes it's in; `/themes <name>` → the
        stocks in matching themes. Searches BOTH lanes — live mi_themes AND the #167 narrative
        shadow (`get_narrative_theme_candidates`, the SAME table the dashboard exports) — each
        tagged live vs 🌱 shadow so they're never conflated."""
        import re as _re
        from agents.market_intelligence.db import get_shadow_theme_candidates
        # get_today_themes is already module-level (agent.py:73) — do NOT re-import from db (not there).
        # get_shadow_theme_candidates = the FULL shadow lane (incl 'shadow_v2', where most cohorts
        # live) — get_narrative_theme_candidates silently drops shadow_v2 (the gene-synthesis bug).

        arg = _re.sub(r'^\s*/themes_lookup\b', '', request.task, flags=_re.I).strip()
        if not arg:
            return self._ok(request, result="Usage: `/themes TICKER` (its themes) · `/themes <name>` (its stocks).")

        today_str = et_today().strftime("%Y-%m-%d")
        live = await get_today_themes(today_str) or []
        try:
            # include_probe=True (S3 coverage loop): coverage_probe cohorts are carved out of
            # the nightly auto-promote but MUST stay operator-visible here — /themes + the
            # /promotetheme one-tap are their only surfaces (fork F-C surface-only).
            shadow_raw = await get_shadow_theme_candidates(days=7, include_probe=True) or []
        except Exception as _e:
            logger.warning(f"theme-lookup shadow fetch failed (degrading to live-only): {_e}")
            shadow_raw = []
        # get_shadow_theme_candidates returns DISTINCT ON (name) — already one
        # row per name (latest run), no re-dedup needed (7/2 review fix).
        shadow = shadow_raw

        tok = arg.split()
        tk = tok[0].upper() if len(tok) == 1 and 2 <= len(tok[0]) <= 5 and tok[0].isalpha() else None
        if tk:
            live_hits = [t.get("name") for t in live if tk in (t.get("tickers") or [])]
            shad_hits = [(s.get("name"), s.get("tickers") or []) for s in shadow if tk in (s.get("tickers") or [])]
            if live_hits or shad_hits:
                lines = [f"🔭 *{tk} — themes*", f"  LIVE: {' · '.join(live_hits) if live_hits else '—'}"]
                for nm, tks in shad_hits:
                    lines.append(f"  🌱 _shadow_: *{nm}*")
                    lines.append(f"      {' · '.join(tks)}")
                return self._ok(request, result="\n".join(lines))
            return self._ok(request, result=f"🔭 *{tk}* — in no live or shadow theme. (`/setup {tk}` for its RS + detectors.)")

        pat = _re.compile(_re.escape(arg), _re.I)
        out = [f'🔭 *Themes matching "{arg}"*']
        for t in live:
            if pat.search(t.get("name") or ""):
                out.append(f"\n*{t.get('name')}* _(live)_\n  {' · '.join((t.get('tickers') or [])[:15])}")
        for s in shadow:
            if pat.search(s.get("name") or ""):
                out.append(f"\n🌱 *{s.get('name')}* _(shadow)_\n  {' · '.join((s.get('tickers') or [])[:15])}")
        if len(out) == 1:
            out.append("_no live or shadow theme matches — try a broader word, or `/themes` for the full list._")
        return self._ok(request, result="\n".join(out))

    async def _handle_postmortem(self, request: AgentRequest) -> AgentResponse:
        """
        Trade postmortem — joins EP alert, execution, forward returns, theme, regime
        into an LLM-synthesized recap per ticker.
          `postmortem TICKER`            → most recent closed trade
          `postmortem TICKER YYYY-MM-DD` → specific alert date
        No ticker → list 5 most recent closed trades as hints.
        """
        import re as _re
        from datetime import date as _date
        from agents.market_intelligence.postmortem import generate_postmortem_narrative

        task = request.task
        cands = _re.findall(r'\b([A-Z]{2,5})\b', task.upper())
        skip = _PREPOSITION_SKIP | {
            "POSTMORTEM", "POST", "MORTEM", "TRADE", "REVIEW",
            "FOR", "THE", "WITH", "AND", "WHAT",
        }
        ticker = next((t for t in cands if t not in skip), None)

        if not ticker:
            pool = await get_pool()
            async with pool.acquire() as conn:
                rows = await conn.fetch("""
                    SELECT ticker, alert_date, total_pnl
                    FROM mi_live_trades
                    WHERE status = 'closed'
                    ORDER BY closed_at DESC NULLS LAST LIMIT 5
                """)
                if not rows:
                    rows = await conn.fetch("""
                        SELECT ticker, alert_date, total_pnl
                        FROM mi_paper_trades
                        WHERE status = 'closed'
                        ORDER BY alert_date DESC LIMIT 5
                    """)
            if not rows:
                return self._ok(
                    request,
                    result="No closed trades yet. Use `postmortem TICKER` after a trade closes.",
                )
            lines = ["*Recent closed trades — use `postmortem TICKER`:*"]
            for r in rows:
                pnl = f"${r['total_pnl']:+,.0f}" if r['total_pnl'] is not None else "—"
                lines.append(f"• *{r['ticker']}* {r['alert_date']} {pnl}")
            return self._ok(request, result="\n".join(lines))

        date_m = _re.search(r'(\d{4}-\d{2}-\d{2})', task)
        alert_date = _date.fromisoformat(date_m.group(1)) if date_m else None

        narrative = await generate_postmortem_narrative(ticker, alert_date)
        return self._ok(request, result=narrative)

    async def _handle_history_query(self, request: AgentRequest) -> AgentResponse:
        """Handle historical RS and theme queries — 'when did metals peak?', 'RS history CIEN'."""
        import re
        from datetime import timedelta

        task = request.task
        context = request.context or {}
        today = et_today()

        # Extract tickers from task text
        tickers = re.findall(r'\b([A-Z]{2,5})\b', task.upper())
        skip_words = {
            "RS", "FOR", "SCORE", "RANK", "WHAT", "THE", "AND", "NOW", "WHEN",
            "DID", "WAS", "SHOW", "HOW", "HAS", "THEME", "HISTORY", "OVER",
            "TIME", "PEAK", "FADE", "LAST", "MONTHS", "WEEKS",
        }
        tickers = [t for t in tickers if t not in skip_words]

        # Also accept tickers from context (orchestrator may pass them structured)
        ctx_tickers = context.get("tickers") or []
        if ctx_tickers:
            tickers = [t.upper() for t in ctx_tickers]

        # Extract date range from context or default to 90 days
        from_date = context.get("from_date") or (today - timedelta(days=90)).isoformat()
        to_date = context.get("to_date") or today.isoformat()

        # Theme name from context (explicit)
        theme_name = context.get("theme_name") or ""

        # If we have tickers, always do RS history (even if task mentions "gold", "metal", etc.)
        # Only do theme history if no tickers and task looks theme-oriented
        if tickers:
            return await self._format_rs_history(request, tickers[:10], from_date, to_date)

        # Theme history — only when no explicit tickers
        if theme_name:
            return await self._format_theme_history(request, theme_name, from_date, to_date)

        # Try to detect theme name from task keywords
        for kw in ["metals", "miners", "mining", "gold", "oil", "gas",
                    "optical", "memory", "semiconductor", "solar",
                    "nuclear", "defense", "crypto", "ai memory",
                    "photonics", "satellite", "energy"]:
            if kw in task.lower():
                return await self._format_theme_history(request, kw, from_date, to_date)

        # Check for generic theme keywords
        if any(kw in task.lower() for kw in ["theme", "sector"]):
            quoted = re.findall(r'"([^"]+)"', task)
            if quoted:
                return await self._format_theme_history(request, quoted[0], from_date, to_date)

        return self._ok(request, result="Please specify tickers (e.g. 'RS history CIEN LITE') or a theme name (e.g. 'when did metals theme peak?').")

    async def _format_rs_history(
        self, request: "AgentRequest", tickers: list[str], from_date: str, to_date: str,
    ) -> "AgentResponse":
        """Format RS history as a clean monospace table per ticker."""
        history = await get_rs_history(tickers, from_date, to_date, interval="weekly")

        if not history:
            return self._ok(request, result=f"No RS history found for {', '.join(tickers)}. RS data retained 1 year.")

        lines: list[str] = []
        for tk, snapshots in history.items():
            if not snapshots:
                continue
            # Find peak
            peak = max(snapshots, key=lambda s: s["rs_composite"] or 0)
            latest = snapshots[-1]
            peak_rs = peak["rs_composite"] or 0
            curr_rs = latest["rs_composite"] or 0
            arrow = "↑" if curr_rs >= peak_rs - 5 else "↓"

            lines.append(f"*{tk}*  Peak RS {peak_rs:.0f} ({peak['date']}) → Current RS {curr_rs:.0f} {arrow}")
            lines.append("```")
            lines.append(f"{'Date':>10}  {'RS':>3}  {'1M':>3}  {'3M':>3}  {'6M':>3}  {'Price':>8}")
            for s in snapshots:
                price = f"${s['close']:.2f}" if s.get("close") else "    —"
                rs = s["rs_composite"] or 0
                r1 = s["rs_1m"] or 0
                r3 = s["rs_3m"] or 0
                r6 = s["rs_6m"] or 0
                lines.append(
                    f"{s['date']:>10}  {rs:3.0f}  "
                    f"{r1:3.0f}  {r3:3.0f}  {r6:3.0f}  "
                    f"{price:>8}"
                )
            lines.append("```")
            lines.append("")

        return self._ok(request, result="\n".join(lines), data={"rs_history": history})

    async def _format_theme_history(
        self, request: "AgentRequest", theme_name: str, from_date: str, to_date: str,
    ) -> "AgentResponse":
        """Format theme history showing stage transitions and peak."""
        history = await get_theme_history(theme_name, from_date, to_date)

        if not history:
            return self._ok(
                request,
                result=f"No theme history found matching '{theme_name}'. Theme data retained 1 year (history starts 2026-03-19).",
            )

        from collections import defaultdict
        by_name: dict[str, list[dict]] = defaultdict(list)
        for h in history:
            by_name[h["name"]].append(h)

        lines: list[str] = []
        for name, snapshots in by_name.items():
            if not snapshots:
                continue
            peak = max(snapshots, key=lambda s: s["score"] or 0)
            latest = snapshots[-1]
            peak_score = peak["score"] or 0
            latest_score = latest["score"] or 0

            lines.append(f"*{name}*")
            lines.append(f"Peak: score {peak_score:.0f} on {peak['date']} ({peak['stage']})")
            lines.append(f"Current: score {latest_score:.0f} ({latest['stage']})")

            # Stage transitions
            prev_stage = None
            lines.append("")
            lines.append("```")
            lines.append(f"{'Date':>10}  {'Stage':<13}  {'Score':>5}")
            for s in snapshots:
                score = s["score"] or 0
                marker = " ←" if s["stage"] != prev_stage and prev_stage else ""
                lines.append(f"{s['date']:>10}  {s['stage']:<13}  {score:5.0f}{marker}")
                prev_stage = s["stage"]
            lines.append("```")

            if peak.get("tickers"):
                lines.append(f"Tickers at peak: {', '.join(peak['tickers'][:10])}")
            lines.append("")

        return self._ok(request, result="\n".join(lines), data={"theme_history": history})

    async def _handle_single_score(self, request: AgentRequest) -> AgentResponse:
        """Score a single ticker on demand — RS + fundamentals + theme context."""
        import re
        from agents.market_intelligence.fundamentals import get_fundamentals, format_fundamentals

        # Extract ticker from task — look for uppercase word 2-5 chars
        tickers = re.findall(r'\b([A-Z]{2,5})\b', request.task.upper())
        # Filter out common non-ticker words
        skip = _PREPOSITION_SKIP | {"RS", "FOR", "SCORE", "RANK", "WHAT", "THE", "AND", "NOW",
                "PULL", "GET", "SHOW", "CHECK", "FIND", "FUNDAMENTAL",
                "FUNDAMENTALS", "STOCK", "ANALYSIS"}
        tickers = [t for t in tickers if t not in skip]

        if not tickers:
            return self._ok(request, result="Please specify a ticker — e.g. 'score AXTI'")

        ticker = tickers[0]

        # Fetch RS, fundamentals, theme context, cached sector, and news in parallel
        today_str = et_today().strftime("%Y-%m-%d")
        is_research = any(k in request.task.lower() for k in ["research", "look up", "lookup", "analyse", "analyze"])
        rs_task = score_single_ticker(ticker)
        fund_task = get_fundamentals(ticker)
        themes_task = get_today_themes(today_str)
        sector_task = get_ticker_sector(ticker)
        news_task = (
            search_news_perplexity(f"What is happening with {ticker} stock? Recent news, catalyst, or business developments.", recency="month",
                                   fresh=True)  # a human asked; never serve cached news
            if is_research else asyncio.sleep(0)
        )
        rs_result, fund_result, themes, sector_cache, news_result = await asyncio.gather(
            rs_task, fund_task, themes_task, sector_task, news_task, return_exceptions=True,
        )
        if isinstance(sector_cache, Exception):
            sector_cache = {}
        news_text = news_result if isinstance(news_result, str) and len(news_result) > 20 else None

        sections: list[str] = []

        # Log raw results for debugging
        logger.info(f"RS result type={type(rs_result).__name__}: {rs_result if isinstance(rs_result, dict) else repr(rs_result)}")

        # RS section
        if isinstance(rs_result, dict) and "error" not in rs_result:
            rank = rs_result["rs_rank"]
            n = rs_result["universe_size"]
            composite = rs_result["rs_composite"]
            close = rs_result["close"]
            ma_str = "  ".join(rs_result.get("ma_context", [])) or "No MA data"
            sections.append(
                f"`{ticker}` — RS Score\n"
                f"  Composite: *{rs_result['rs_composite']:.0f}*  (#{rank} of {n})\n"
                f"  1M: {rs_result['rs_1m']:.0f}  3M: {rs_result['rs_3m']:.0f}  6M: {rs_result['rs_6m']:.0f}\n"
                f"  Raw: 1M {rs_result['raw_1m']:+.1f}%  3M {rs_result['raw_3m']:+.1f}%  6M {rs_result['raw_6m']:+.1f}%\n"
                f"  Close: {close:.2f}  |  {ma_str}"
            )
        elif isinstance(rs_result, dict):
            sections.append(f"`{ticker}` — RS: {rs_result.get('error', 'unavailable')}")
        else:
            sections.append(f"`{ticker}` — RS: unavailable")

        # Fundamentals section
        if isinstance(fund_result, dict) and "error" not in fund_result:
            sections.append("\n" + format_fundamentals(fund_result))
        elif isinstance(fund_result, dict):
            sections.append(f"\nFundamentals: {fund_result.get('error', 'unavailable')}")

        # ── Relative strength context (theme + industry layers) ──────────────
        rs_context_lines: list[str] = []

        # Layer 1: Theme RS rank (tightest peer group)
        theme_match = None
        if isinstance(themes, list):
            for t in themes:
                if ticker in (t.get("tickers") or []):
                    theme_match = t
                    break

        if theme_match:
            theme_tickers = theme_match.get("tickers") or []
            theme_name = theme_match["name"]
            stage = theme_match.get("stage", "?")
            # Rank this ticker within the theme by RS
            if isinstance(rs_result, dict) and "rs_composite" in rs_result:
                ticker_rs = rs_result["rs_composite"]
                # Fetch RS for all theme members
                try:
                    peer_rs = await get_rs_for_tickers(today_str, theme_tickers)
                    composites = [v["rs_composite"] for v in peer_rs.values() if v.get("rs_composite") is not None]
                    if composites:
                        rank_in_theme = sum(1 for c in composites if c > ticker_rs) + 1
                        rs_context_lines.append(
                            f"  Theme: *{theme_name}* ({stage})  →  "
                            f"#{rank_in_theme} of {len(composites)}"
                        )
                except Exception as e:
                    logger.debug(f"theme peer-RS rank lookup failed for {theme_name}: {e}")
                    rs_context_lines.append(f"  Theme: *{theme_name}* ({stage})")

        # Layer 2: Industry RS (always shown; fetches sector on-demand if not cached)
        industry = sector_cache.get("industry", "")
        sector = sector_cache.get("sector", "")

        # If not cached, try fetching on-demand from yfinance and persist
        if not industry:
            try:
                from agents.market_intelligence.collector import get_fmp_profile
                profile = await get_fmp_profile(ticker)
                industry = profile.get("industry", "")
                sector = profile.get("sector", "")
                if industry or sector:
                    await upsert_ticker_sectors_batch(
                        {ticker: {"sector": sector, "industry": industry}}
                    )
            except Exception as e:
                logger.debug(f"on-demand sector/industry fetch failed for {ticker}: {e}")

        if industry or sector:
            try:
                from datetime import date as _date
                score_date = None
                if isinstance(rs_result, dict) and "score_date" in rs_result:
                    sd = rs_result["score_date"]
                    score_date = _date.fromisoformat(sd) if isinstance(sd, str) else sd
                if score_date is None:
                    # #554: was raw MAX(score_date) — this is Telegram-facing and
                    # runs whenever the operator asks, including weekends, so it
                    # could pick a stray single-row day and silently return no
                    # sector-RS peers.
                    from agents.market_intelligence.db import latest_complete_score_date
                    pool = await get_pool()
                    async with pool.acquire() as conn:
                        score_date = await latest_complete_score_date(conn)

                if score_date and isinstance(rs_result, dict) and "rs_composite" in rs_result:
                    rank_data = await get_sector_rs_rank(
                        ticker,
                        industry=industry or sector,
                        score_date=score_date,
                        sector=sector,
                        ticker_rs=rs_result["rs_composite"],
                    )
                    if rank_data:
                        label = rank_data["label"]
                        rank = rank_data["rank"]
                        total = rank_data["total"]
                        pct = rank_data["pct"]
                        fallback = rank_data.get("fallback", False)
                        suffix = " (sector)" if fallback else ""
                        rs_context_lines.append(
                            f"  {label}{suffix}  →  {pct}th pct  (#{rank} of {total} tracked)"
                        )
                    elif industry:
                        rs_context_lines.append(f"  {industry}  →  not enough peers tracked yet")
            except Exception as e:
                logger.debug(f"Sector RS rank failed for {ticker}: {e}")

        if rs_context_lines:
            sections.append("\n*RS context*\n" + "\n".join(rs_context_lines))

        # News section — only for explicit research queries
        if news_text:
            sections.append(f"\n*Recent news*\n{news_text[:700].strip()}")

        return self._ok(request, result="\n".join(sections), data=rs_result if isinstance(rs_result, dict) else {})

    async def _handle_pullback_query(self, request: AgentRequest) -> AgentResponse:
        today_str = et_today().strftime("%Y-%m-%d")

        # Check if filtering to a specific theme's tickers
        tickers = None
        task_lower = request.task.lower()
        themes = await get_today_themes(today_str)
        for t in themes:
            theme_name_lower = t["name"].lower()
            # Check if any word from the theme name appears in the task
            words = [w for w in theme_name_lower.split() if len(w) > 4]
            if any(w in task_lower for w in words):
                tickers = t.get("tickers")
                break

        pullbacks = await get_ma_pullbacks(today_str, tickers=tickers)

        if not pullbacks:
            scope = f"stocks in {tickers}" if tickers else "RS leaders"
            return self._ok(
                request,
                result=f"No MA pullbacks found among {scope} today. Either no data yet (run /data refresh) or all stocks are extended.",
            )

        lines = [f"*MA Pullbacks* ({today_str})"]
        if tickers:
            lines[0] += f" — filtered to theme"

        for s in pullbacks[:15]:
            ticker = s["ticker"]
            close = s.get("close", 0)
            rs = s.get("rs_composite", 0)
            near = s.get("near_mas", [])
            ma_parts = []
            for m in near:
                sign = "+" if m["pct_from_ma"] >= 0 else ""
                ma_parts.append(f"{m['ma']} {sign}{m['pct_from_ma']:.1f}%")
            lines.append(
                f"  `{ticker}` RS {rs:.0f}  close {close:.2f}  —  {' | '.join(ma_parts)}"
            )

        return self._ok(request, result="\n".join(lines), data={"pullbacks": pullbacks})

    async def _handle_fundamentals_query(self, request: AgentRequest) -> AgentResponse:
        import re
        from agents.market_intelligence.fundamentals import get_fundamentals, format_fundamentals

        # Extract tickers — uppercase words 2-5 chars, skip common non-tickers
        skip = _PREPOSITION_SKIP | {"EPS", "YOY", "GET", "THE", "FOR", "AND", "NET", "REV", "ROI",
                "CEO", "IPO", "ETF", "SPY", "QQQ", "IWM", "GDP", "CPI"}
        found = re.findall(r'\b([A-Z]{2,5})\b', request.task.upper())
        tickers = [t for t in found if t not in skip]

        # Prefer tickers from context if provided
        ctx_tickers = (request.context or {}).get("tickers", [])
        all_tickers = ctx_tickers or tickers

        if not all_tickers:
            return self._ok(request, result="Please specify a ticker — e.g. 'fundamentals AXTI'")

        # Cap at 3 tickers to avoid runaway yfinance calls
        targets = all_tickers[:3]

        if len(targets) == 1:
            # Single ticker → use unified handler (RS + fundamentals + theme)
            return await self._handle_single_score(request)
        else:
            results = await asyncio.gather(*[get_fundamentals(t) for t in targets])
            text = "\n\n---\n\n".join(format_fundamentals(r) for r in results)

        return self._ok(request, result=text)

    async def _handle_screener_query(self, request: AgentRequest) -> AgentResponse:
        """Run the composite screener with filters parsed from natural language."""
        import re
        from agents.market_intelligence.screener import (
            ScreenerFilters,
            run_screener,
            format_screener_results,
        )

        task = request.task
        ctx = request.context or {}

        # Parse filters from context (set by orchestrator) or natural language fallback
        def _num(key: str, default: float | None = None) -> float | None:
            val = ctx.get(key)
            if val is not None:
                return float(val)
            # Attempt regex extraction from task text (e.g. "RS > 70", "EPS > 25%")
            patterns = {
                "min_rs": r"rs\s*[>≥]\s*(\d+)",
                "min_eps_yoy_pct": r"eps\s*(?:yoy|growth)?\s*[>≥]\s*(\d+)%?",
                "min_rev_yoy_pct": r"rev(?:enue)?\s*(?:yoy|growth)?\s*[>≥]\s*(\d+)%?",
            }
            m = re.search(patterns.get(key, ""), task, re.IGNORECASE)
            return float(m.group(1)) if m else default

        filters = ScreenerFilters(
            min_rs=_num("min_rs", 60.0),
            min_eps_yoy_pct=_num("min_eps_yoy_pct"),
            min_rev_yoy_pct=_num("min_rev_yoy_pct"),
            require_acceleration=bool(ctx.get("require_acceleration", False)),
            require_sales_confirms=bool(ctx.get("require_sales_confirms", False)),
            theme_stage=ctx.get("theme_stage"),
            max_results=int(ctx.get("max_results", 20)),
        )

        results = await run_screener(filters)
        text = format_screener_results(results, filters)
        return self._ok(request, result=text)

    async def _handle_slash_command(self, request: AgentRequest) -> AgentResponse:
        parts = request.task.strip().split()
        cmd = _normalize_slash_cmd(parts[0])  # strip hidden chars / @botname (see helper)
        dispatch = {
            "/hud":            self._handle_hud,
            "/eps":            self._handle_ep_query,
            "/9m":             self._handle_9m_ep_query,
            "/themes":         self._handle_theme_query,
            "/promotetheme":   self._handle_promotetheme,
            "/promotetheme_id": self._handle_promotetheme_id,
            # #312 (2026-11-07) — the ladder breach page's two buttons (internal-only, never a menu
            # command; channels/telegram.py's `ladder:` callback is the only sender)
            "/ladder_press":   self._handle_ladder_press,
            # #471 ADR 0032 Phase 3 — veto / retire an auto-promoted ecosystem
            "/vetoecosystem":  self._handle_vetoecosystem,
            "/clusters":       self._handle_correlation_clusters,
            "/regime":         self._handle_regime_query,
            "/positions":      self._handle_watchlist,
            "/pregame":        self._handle_pregame,
            "/trades":         self._handle_trades_detail,
            "/trade":          self._handle_trade_query,
            "/why":            self._handle_why_query,
            # #513 follow-up 2026-08-02: /crypto was reachable ONLY via the keyword router,
            # which the slash dispatcher never reaches — so it answered "Unknown command".
            # /altseason is deliberately NOT registered: it folded into /crypto's header
            # (operator: "fold it"); the keyword router still answers the phrase.
            "/crypto":         self._handle_crypto_query,
            # alias (muscle memory) — folded into /crypto's header, so it is dispatched
            # but NOT registered in the menu: surface count stays flat, and anyone who
            # typed /altseason yesterday gets the board instead of a wall of commands.
            "/altseason":      self._handle_crypto_query,
            "/audit":          self._handle_audit_topic,
            "/parabolic":      self._handle_parabolic_exclusion,
            "/htf":            self._handle_flag_query,   # primary (renamed flag→HTF, #356)
            "/flags":          self._handle_flag_query,   # alias (muscle memory)
            "/flag":           self._handle_flag_query,   # alias
            "/timestop":       self._handle_time_stop_command,
            "/partialnow":     self._handle_partial_now_command,
            "/syncnow":        self._handle_sync_now_command,
            # 5 shadow entry-technique detectors consolidated into /detectors (#218,
            # operator command review 2026-06-06). The per-detector _handle_*_query
            # methods are retained for now (drill-down lives in /detectors TICKER);
            # their individual commands + singular aliases were removed.
            "/detectors":      self._handle_detectors_query,
            "/unknownrate":    self._handle_unknown_rate_query,
            # /breadth merged into /regime (operator 6/14) — matrix now appended to /regime
            # via _render_breadth_matrix(); the standalone command is retired.
            "/watch":          self._handle_watchlist_query,
            # /inplay retired 2026-06-06 (#220) — merged into "/watch all".
            # _handle_stocks_in_play_query retained (the "all" view delegates to it).
            "/setup":          self._handle_setup_query,
            "/dryrun":         self._handle_dryrun,
            "/strategy":       self._handle_strategy_command,
            "/pause":          self._handle_pause_command,
            "/resume":         self._handle_pause_command,
            "/watchlist":      self._handle_friday_watchlist,
            "/missed":         self._handle_missed_query,
            # /scanned (2026-08-24) — rejection-visibility funnel: what got
            # cut and why (counts), what got graded (names, outcome-ranked).
            "/scanned":        self._handle_scanned_query,
            "/eps_detail":     self._handle_eps_detail,
            "/themes_detail":  self._handle_themes_detail,
            "/trades_detail":  self._handle_trades_detail,
            "/rubric":         self._handle_rubric_query,
            "/review":         self._handle_review_command,
            "/spotted":        self._handle_spotted_command,
            "/bgrade":         self._handle_bgrade_command,   # breakout v1 PAPER phase 1 (2026-10-29) — his grade, a label
            "/reviews":        self._handle_reviews_query,
            "/datareviews":    self._handle_data_reviews_query,
            "/cost":           self._handle_cost_query,
            "/credits":        self._handle_credits_command,
            "/anticipation":   self._handle_anticipation_query,
            "/ideas":          self._handle_ideas_query,
        }
        handler = dispatch.get(cmd)
        if handler:
            return await handler(request)
        available = "  ".join(sorted(k for k in dispatch
                                     if not k.endswith("_detail") and k not in _INTERNAL_ONLY_COMMANDS))
        return self._ok(request, result=f"Unknown command: `{cmd}`\n\nAvailable:\n`{available}`")

    async def _handle_why_query(self, request: AgentRequest) -> AgentResponse:
        """`/why TICKER [YYYY-MM-DD]` — per-ticker lifecycle timeline.

        Joins mi_ep_alerts (detection) + mi_live_trades (execution) +
        mi_audit_log (lifecycle events, bounded to the trading-day window in
        America/New_York to avoid pulling unrelated prior-setup events), plus the
        CATALYST GRADE record (#593) — the grader's own rationale and the news it read,
        which is the only place that survives for a name that was graded and never
        alerted (no mi_ep_alerts row exists for that cohort at all).

        Render style mirrors `/setup`: plain text + emoji tags + TV chart
        button. Markdown asterisks/underscores break on dynamic content
        (skip-reason details, catalyst sentences) and force ugly fallback.
        """
        import re as _re
        from datetime import date as _date
        from agents.market_intelligence.collector import et_today, _ET
        from agents.market_intelligence.db import (
            get_catalyst_grade_record, get_latest_catalyst_grade_date, get_pool,
        )
        # _send_plain_with_keyboard + the chart button: `_why_deliver` (shared, #178 / #716).

        raw = request.task.strip()
        tokens = raw.split()
        cands = _re.findall(r'\b([A-Z]{2,5})\b', raw.upper())
        skip = _PREPOSITION_SKIP | {"WHY", "TRACE", "THE", "FOR", "AND", "WHAT",
                                     "ENTRY", "EXIT", "TRADE", "EP", "ORB", "WE", "DID",
                                     "SETUP",   # /setup TICKER DATE delegates here (#178)
                                     "FULL"}    # #716: `/why TICKER full` is a flag, not a ticker
        ticker = next((t for t in cands if t not in skip), None)
        if not ticker:
            return self._ok(request, result="Usage: /why TICKER [YYYY-MM-DD] [full]")
        # #716: the SHORT layout is the default; `full` keeps every line of the long one.
        want_full = any(t.lower() == "full" for t in tokens[1:])

        target_date: _date | None = None
        for tok in tokens[1:]:
            try:
                target_date = _date.fromisoformat(tok)
                break
            except ValueError:
                continue

        book = _request_book(request)     # 'paper' only in the paper chat (badge wording)
        books = _request_books(request)   # paper chat -> ['paper']; elsewhere both books, rows tagged
        pool = await get_pool()
        if target_date is None:
            # No date given → resolve to the most-recent activity for this
            # ticker (alert / trade / audit) instead of et_today(). User asks
            # `/why TWLO` days after the alert; today's date returns empty.
            async with pool.acquire() as conn:
                # The audit arm matches the ticker as a WHOLE WORD (the same regex the events
                # query below uses): a substring ILIKE made /why APP land on days that only
                # mentioned APPN / "approved" / "happened" (11-09: showed 11-06 with nothing while
                # APP was scanned and dropped 11-05). The scan-log arm is what makes a
                # scanned-but-not-alerted day resolvable at all.
                latest = await conn.fetchrow(r"""
                    SELECT MAX(d) AS d FROM (
                        SELECT MAX(alert_date) AS d FROM mi_ep_alerts WHERE ticker = $1
                        UNION ALL
                        SELECT MAX(alert_date) FROM mi_live_trades WHERE ticker = $1 AND account_mode = ANY($2)
                        UNION ALL
                        SELECT MAX((created_at AT TIME ZONE 'America/New_York')::date)
                          FROM mi_audit_log WHERE summary ~* ('\m' || $1 || '\M')
                        UNION ALL
                        SELECT MAX(scan_date) FROM mi_ep_scan_log WHERE ticker = $1
                    ) u
                """, ticker, books)
            _resolved = latest["d"] if latest else None
            # #593 — a name that was GRADED but never ALERTED has no alert row, no trade
            # row and (often) no audit row, so the union above returns nothing and the
            # bare command lands on today with "nothing found". That cohort is exactly
            # the one the CATALYST GRADE section exists to answer for (NSSC 2026-08-24),
            # so the last day we graded the name counts as activity too.
            try:
                _graded_day = await get_latest_catalyst_grade_date(ticker)
            except Exception as _gde:   # telemetry gap must never break /why
                logger.debug(f"/why {ticker}: graded-day lookup failed: {_gde}")
                _graded_day = None
            if _graded_day and (_resolved is None or _graded_day > _resolved):
                _resolved = _graded_day
            target_date = _resolved or et_today()
        async with pool.acquire() as conn:
            alert = await conn.fetchrow("""
                SELECT ticker, alert_date, score_tier, ep_score, ep_score_scale, gap_pct,
                       catalyst, catalyst_quality, rel_volume,
                       grade_engine_authority, baseline_floor_tier, judge_tier,
                       judge_direction, judge_materiality_tier, judge_rationale,
                       fire_axes, rubric_version
                FROM mi_ep_alerts
                WHERE ticker = $1 AND alert_date = $2
                ORDER BY ep_score DESC
                LIMIT 1
            """, ticker, target_date)
            trade = await conn.fetchrow("""
                SELECT status, skip_reason, orb_high, orb_low, entry_price,
                       stop_price, entry_shares, total_pnl, proposed_at,
                       confirmed_at, closed_at, entry_order_id, account_mode
                FROM mi_live_trades
                WHERE ticker = $1 AND alert_date = $2 AND account_mode = ANY($3)
                ORDER BY id DESC
                LIMIT 1
            """, ticker, target_date, books)
            events = await conn.fetch(r"""
                SELECT created_at, event_type, summary, detail
                FROM mi_audit_log
                WHERE created_at >= ($1::date AT TIME ZONE 'America/New_York')
                  AND created_at <  (($1::date + INTERVAL '1 day') AT TIME ZONE 'America/New_York')
                  AND summary ~* ('\m' || $2 || '\M')
                ORDER BY created_at ASC
            """, target_date, ticker)
            # #171 — was it scanned but not alerted (cooldown etc.)? answers
            # "why didn't X alert?" when there's no mi_ep_alerts row.
            scan = await conn.fetchrow("""
                SELECT filter_reason, ep_score, gap_pct, score_tier,
                       ep_bar, score_side, scan_date
                FROM mi_ep_scan_log
                WHERE ticker = $1 AND scan_date = $2
                ORDER BY scan_time_et DESC NULLS LAST, id DESC
                LIMIT 1
            """, ticker, target_date)

        # #593 — the catalyst-grade record, fetched outside the connection block above
        # because it is DISPLAY-ONLY telemetry: it must be able to fail without touching
        # the diagnosis. It is the only surviving record of the grader's reasoning for a
        # graded name that never alerted.
        try:
            grade = await get_catalyst_grade_record(ticker, target_date)
        except Exception as _ge:
            logger.debug(f"/why {ticker}: catalyst-grade record lookup failed: {_ge}")
            grade = None

        if not alert and not trade and not events and not scan and not grade:
            return self._ok(
                request,
                result=(f"{PAPER_BOOK_BADGE}\n" if book == "paper" else "")
                + f"🔍 {ticker} — no alert / trade / audit events on {target_date}.",
            )

        if not want_full:
            # #716: a failed short render must never cost the operator the answer — it falls
            # through to the long layout below, which is exactly today's output.
            try:
                short_body = await _why_short_body(
                    pool, ticker, target_date, alert, trade, scan, grade, events)
            except Exception as _se:
                logger.warning(f"/why {ticker}: short layout failed, using the full view: {_se}")
            else:
                if book != "paper" and trade and trade.get("account_mode") == "paper":
                    # both books are read outside the paper chat: a PAPER row says so (a live row keeps the #716 layout)
                    short_body = f"📒 Book: {_book_tag(trade.get('account_mode')).strip()}\n{short_body}"
                return await self._why_deliver(request, ticker, short_body)

        from agents.market_intelligence.broker.skip_reasons import humanize

        lines = [f"📋 {ticker} — lifecycle {target_date}"]

        # 🎯 Detection
        lines.append("")
        if alert:
            _judge_auth = bool(alert.get("grade_engine_authority"))
            from agents.market_intelligence.briefing import format_catalyst_grade
            # TWO ratings, each named for what it is and who sets it (2026-08-27). The tier
            # line used to be a bare "HIGH" and the grade a raw `game_changer` enum, which is
            # both an underscore in a Markdown surface and the fusion the operator hit.
            lines.append(
                f"🎯 DETECTED — alert tier {alert['score_tier']} · "
                f"score {int(shown_score(alert) or 0)}{old_scale_mark(alert)}{grade_mark(alert)}"
            )
            lines.append(
                f"   gap {float(alert.get('gap_pct') or 0):+.1f}% · catalyst grade "
                f"{format_catalyst_grade(alert.get('catalyst_quality'), default='n/a')} "
                f"(set by the Claude grader)"
            )
            # Discovery-catalyst blurb: show ONLY when the judge is not authoritative. When it
            # is, the judge's grounded rationale (its own section below) is the real "why" and
            # the discovery narrative is the contradicting noise we suppress (#317/#336).
            cat_full = alert.get("catalyst") or ""
            if cat_full and not _judge_auth:
                cat = cat_full if len(cat_full) <= 140 else cat_full[:140].rsplit(" ", 1)[0] + "…"
                lines.append(f"   {cat}")
            # ⚖️ JUDGE — the load-bearing decision gets its OWN section (not crammed under
            # Detected). Shows HOW the authoritative ALERT TIER was reached so it is
            # reconstructable: tier + who set it, materiality, axes, rationale (#329/#336).
            if _judge_auth:
                lines.append("")
                _jt = alert.get("judge_tier") or alert.get("score_tier")
                _base = alert.get("baseline_floor_tier") or "n/a"
                # 2026-08-27: ONE renderer (briefing.format_alert_tier_clause), shared with
                # /setup and the EP alert. The move is DERIVED from the two tiers; it used to
                # print alert["judge_direction"] — the judge's own unvalidated word — which can
                # contradict the tiers on the same line (OKTA: dir=demote, our score HIGH,
                # judge HIGH). The judge's word is reported below, labelled as its note.
                from agents.market_intelligence.briefing import (
                    _judge_direction as _derive_tier_dir, _TIER_MOVE_VERB,
                    format_alert_tier_clause,
                )
                _dir = _derive_tier_dir(_jt, _base)
                lines.append("⚖️ JUDGE — " + format_alert_tier_clause({
                    "score_tier": _jt, "baseline_floor_tier": _base,
                    "grade_engine_authority": "judge",
                }, bold=False))
                _claimed = (alert.get("judge_direction") or "").strip().lower()
                if _claimed in _TIER_MOVE_VERB and _dir and _claimed != _dir:
                    lines.append(
                        f"   note: the judge's own direction field reads \"{_claimed}\" — the "
                        f"alert tier above is what acted. The catalyst grade is the OTHER "
                        f"rating, on its own scale, and the judge does not set it.")
                _fa = alert.get("fire_axes")
                _fa_txt = ", ".join(_fa) if isinstance(_fa, (list, tuple)) and _fa else "—"
                _bits = []
                if alert.get("judge_materiality_tier"):
                    _bits.append(f"materiality {alert['judge_materiality_tier']}")
                _bits.append(f"axis {_fa_txt}")
                _rv = alert.get("rubric_version")
                if _rv:
                    _rvp = _rv.split("-")
                    _rv_short = (
                        f"{_rvp[0]} ({int(_rvp[2])}/{int(_rvp[3])})"
                        if len(_rvp) >= 4 and _rvp[2].isdigit() and _rvp[3].isdigit()
                        else _rv
                    )
                    _bits.append(f"rubric {_rv_short}")
                lines.append("   " + " · ".join(_bits))
                _jr = (alert.get("judge_rationale") or "").strip()
                if _jr:
                    _jr = _jr if len(_jr) <= 220 else _jr[:220].rsplit(" ", 1)[0] + "…"
                    lines.append(f"   \"{_jr}\"")
        else:
            if scan and scan.get("filter_reason"):
                # #171 — it WAS scanned, just not alerted; show why (e.g. cooldown).
                lines.append(f"🎯 DETECTED — scanned, NOT alerted — {scan['filter_reason']}")
                scan_bits = [f"gap {float(scan.get('gap_pct') or 0):+.1f}%"]
                if scan.get("ep_score") is not None:
                    scan_bits.append(
                        f"scan score {int(shown_score(scan))}{grade_mark(scan)} "
                        f"{scan.get('score_tier') or ''}".rstrip()
                    )
                lines.append("   " + ", ".join(scan_bits))
            else:
                lines.append("🎯 DETECTED — no mi_ep_alerts row (not a recognised EP)")

        # 🧠 Catalyst grade (#593) — what the grader decided, in its own words, and the
        # news it read. Rendered for EVERY graded name, alerting or not; the section
        # simply doesn't appear when the name was never graded that day.
        try:
            lines.extend(_format_catalyst_grade_block(grade))
        except Exception as _gfe:   # display-only — never break the diagnosis
            logger.debug(f"/why {ticker}: catalyst-grade render failed: {_gfe}")

        # 🧮 Score math (#713) — how the EP score was built: each part, the multiplier, the
        # rescale and the raw-point gap to the HIGH bar. Display only, fail-open.
        try:
            lines.extend(await _why_score_block(
                pool, ticker, target_date, alert.get("ep_score") if alert else None))
        except Exception as _sme:
            logger.debug(f"/why {ticker}: score-math render failed: {_sme}")

        # 💰 Outcome
        lines.append("")
        if trade:
            if book != "paper" and trade.get("account_mode") == "paper":
                lines.append(f"📒 Book: {_book_tag(trade.get('account_mode')).strip()}")   # both books are read here
            status = trade.get("status") or "?"
            reason = trade.get("skip_reason")
            ep_pr = trade.get("entry_price")
            sp = trade.get("stop_price")
            pnl = trade.get("total_pnl")
            if status == "skipped" and reason:
                lines.append(f"💰 OUTCOME — skipped — {humanize(reason)}")
            elif status in ("cancelled", "rejected") and reason:
                lines.append(f"💰 OUTCOME — {status} — {humanize(reason)}")
                if ep_pr and sp:
                    if _why_order_placed(trade):
                        lines.append(f"   limit ${float(ep_pr):.2f}, stop ${float(sp):.2f}")
                    else:
                        # #716: with no order ever placed there was no limit — show the plan as a plan
                        lines.append(f"   planned buy ${float(ep_pr):.2f}, stop ${float(sp):.2f} — no order was placed")
            elif status == "closed":
                pnl_v = float(pnl or 0)
                lines.append(f"💰 OUTCOME — closed P&L ${pnl_v:+,.2f}")
                if ep_pr:
                    lines.append(f"   entry ${float(ep_pr):.2f} · stop ${float(sp or 0):.2f}")
            elif status in ("filled", "order_placed", "pending_confirmation", "confirmed"):
                lines.append(f"💰 OUTCOME — {status.replace('_', ' ')}")
                if ep_pr:
                    lines.append(f"   entry ${float(ep_pr):.2f} · stop ${float(sp or 0):.2f}")
            else:
                tail = f" — {humanize(reason)}" if reason else ""
                lines.append(f"💰 OUTCOME — {status.replace('_', ' ')}{tail}")
        else:
            lines.append("💰 OUTCOME — no paper trade row (the paper book never took it — see lifecycle)"
                         if book == "paper"
                         else "💰 OUTCOME — no mi_live_trades row (silent drop — see lifecycle)")

        # 🔍 Fill diagnosis — cancelled/rejected/skipped trades with an entry price. Moved into
        # `_why_fill_diagnosis_lines` for #716 (the short layout reuses its verdict line); the
        # rendering is unchanged except that a trade with NO order now says so.
        lines.extend(await _why_fill_diagnosis_lines(trade, ticker, target_date))

        # 📅 Lifecycle — filter noise + humanize per-event summary.
        # Drop multi-ticker batch summaries (where this ticker is incidental)
        # and strip machine-readable scaffolding from per-event summary.
        if events:
            # Map event_type -> short human label; fall back to event_type
            # itself for unknown types.
            _EV_LABEL = {
                "ep_alert":         "EP detected",
                "orb_triggered":    "ORB armed",
                "orb_bar_fetched":  "ORB bar in",
                "orb_order_placed": "Order placed",
                "orb_filled":       "Filled",
                "orb_cancelled":    "Cancelled",
                "orb_skipped":      "Skipped",
                "orb_blocked":      "Blocked",
                "orb_unfilled_cancelled":  "ORB unfilled (10:00 cleanup)",
                "eod_unfilled_cancelled":  "EOD cleanup",
                "stop_updated":     "Stop updated",
                "partial_exit_committed":  "Partial exit",
                "trade_closed":     "Trade closed",
                "9m_ep_detected":   "9M detected",
                "r3_day1_reentry_blocked": "Re-entry blocked",
            }

            # Internal breadcrumbs the LIFECYCLE should NOT show — the grade decision lives in the
            # JUDGE section above; the DB<->Alpaca reconcile sync, the stop-refresh cancel/replace
            # transient (start/fail/retry — the terminal `stop_updated` is what matters), the
            # per-bar fetch, and the system-wide allocation are execution forensics → /trade TICKER.
            _EXEC_NOISE_TYPES = {
                "entry_partial_fill", "partial_exit_sell_placed", "partial_exit_stop_replaced",
                "ep_catalyst_provenance", "earnings_override_no_match", "ep_grade_decision",
                "ep_catalyst_suppressed", "orb_bar_miss", "orb_bar_fetched",
                "trade_lifecycle_telegram_attempted", "order_status_reconciled",
                "stop_update_started", "stop_update_failed", "stop_update_retry_succeeded",
                "stop_update_retry_triggered",  # #607 (2026-09-04): the renamed attempt-1 half
                "unified_allocation_decided",
            }

            def _clean(ev) -> str | None:
                """Return one clean milestone line, or None to drop the event."""
                summary = (ev["summary"] or "").strip()
                etype = ev["event_type"]
                if etype in _EXEC_NOISE_TYPES:
                    return None
                # Drop batch-summary events that just mention this ticker in a list
                # ("[bar_stream] 2 alerts: [TEAM, TWLO]").
                if summary.startswith("[") and "alerts:" in summary:
                    return None
                summary = _strip_lifecycle_summary(summary, ticker)
                label = _EV_LABEL.get(etype, etype.replace("_", " "))
                if summary:
                    return f"{label} — {_cap_summary(summary, 90)}"
                return label

            # Collapse consecutive-duplicate events (the same step logged twice ~1s apart) into
            # one "×N" line, and use HH:MM (seconds are noise on a forensic read, not signal).
            _items: list[tuple[str, str]] = []
            for ev in events:
                line = _clean(ev)
                if line is None:
                    continue
                ts = ev["created_at"].astimezone(_ET).strftime("%H:%M")
                _items.append((ts, line))
            _collapsed: list[str] = []
            _i = 0
            while _i < len(_items):
                _ts, _lbl = _items[_i]
                _n = 1
                while _i + _n < len(_items) and _items[_i + _n][1] == _lbl:
                    _n += 1
                _suffix = f" ×{_n}" if _n > 1 else ""
                _collapsed.append(f"   {_ts}  {_lbl}{_suffix}")
                _i += _n
            if _collapsed:
                lines.append("")
                lines.append("📅 LIFECYCLE")
                lines.extend(_collapsed[:25])
                if len(_collapsed) > 25:
                    lines.append(f"   …{len(_collapsed) - 25} more")

        # Rubric snapshot (Phase 5, 2026-05-19) — append if cached
        # Theme membership (C8, 2026-05-19) — append for every /why
        try:
            from agents.market_intelligence.catalyst_metrics_extractor import (
                lookup_cached_metrics,
            )
            from agents.market_intelligence.catalyst_rubric_runtime import (
                format_rubric_for_telegram,
                get_theme_membership, format_theme_for_telegram,
            )
            _ru_extracted = await lookup_cached_metrics(ticker, target_date)
            if _ru_extracted:
                _ru_text = format_rubric_for_telegram(ticker, _ru_extracted, target_date)
                if _ru_text:
                    lines.append("")
                    lines.append(_ru_text)
                    # #593 — the operator's question is whether the deterministic
                    # methodology rubric BACKS the grade the system acted on. Both
                    # labels were already computed; only the comparison was missing.
                    # DISPLAY ONLY — states agreement, changes neither side.
                    try:
                        from agents.market_intelligence.catalyst_rubric_runtime import (
                            score_ep_with_rubric,
                        )
                        _rr = score_ep_with_rubric(ticker, _ru_extracted, target_date)
                        _rl = (_rr or {}).get("label")
                        _gl = None
                        if grade:
                            _gl = ((grade.get("shadow_tier_last")
                                    or grade.get("live_quality_last"))
                                   if (grade.get("live_side") or "llm") == "lattice"
                                   else grade.get("live_quality_last"))
                        _gl = _gl or (alert.get("catalyst_quality") if alert else None)
                        if _rl and _gl:
                            lines.append(_grade_agreement(_rl, _gl))
                    except Exception as _cmp_e:
                        logger.debug(f"/why rubric-vs-grade line failed for {ticker}: {_cmp_e}")
                    lines.append(f"_Full breakdown: `/rubric {ticker}`_")
            # Theme line — independent of rubric
            try:
                _theme = await get_theme_membership(ticker)
                lines.append(format_theme_for_telegram(_theme))
            except Exception as _te:
                logger.debug(f"why theme block failed for {ticker}: {_te}")
        except Exception as _ru_e:
            logger.debug(f"why rubric block failed for {ticker}: {_ru_e}")

        return await self._why_deliver(request, ticker, "\n".join(lines))

    async def _why_deliver(self, request: AgentRequest, ticker: str, body_text: str) -> AgentResponse:
        """Send a `/why` body with the TradingView chart button — shared by the short and the full
        layout (#716). Returns result="" when Telegram delivered it, else the text for the caller."""
        from agents.market_intelligence.db import get_security_exchange_map
        from agents.market_intelligence.friday_watchlist import (
            _TV_EXCHANGE_MAP, _TG_SAFE_LIMIT,
        )
        from agents.market_intelligence.briefing import send_telegram_message

        if _request_book(request) == "paper":
            body_text = f"{PAPER_BOOK_BADGE}\n{body_text}"
        # TradingView chart button — matches /setup.
        try:
            ex_map = await get_security_exchange_map([ticker])
            tv_prefix = _TV_EXCHANGE_MAP.get(ex_map.get(ticker, ""), "NASDAQ")
            tv_url = f"https://www.tradingview.com/chart/?symbol={tv_prefix}:{ticker}"
            keyboard = [[{"text": f"📈 {ticker} chart", "url": tv_url}]]
            if _reply_in_place(request):
                return self._ok(request, result=body_text + f"\n📈 {ticker} chart: {tv_url}")

            if len(body_text) <= _TG_SAFE_LIMIT:
                delivered = await _send_plain_with_keyboard(body_text, keyboard)
            else:
                body_ok = await send_telegram_message(body_text)
                btn_ok = await _send_plain_with_keyboard(f"📈 {ticker} chart →", keyboard)
                delivered = bool(body_ok and btn_ok)

            if delivered:
                return self._ok(request, result="")
            logger.warning(f"why delivery returned False for {ticker}")
            return self._ok(request, result=body_text)
        except Exception as e:
            logger.warning(f"why keyboard send failed for {ticker}: {e}")
            return self._ok(request, result=body_text)

    async def _handle_trade_query(self, request: AgentRequest) -> AgentResponse:
        """`/trade TICKER [YYYY-MM-DD]` — full trade anatomy.

        Buys / sells / stop edits chronologically, sourced from
        mi_live_orders (every order placed), mi_live_trades.exits[]
        (committed exits), and mi_audit_log (stop_update failures +
        naked-position windows that aren't in the orders table).

        Differs from /why: /why is detection + entry diagnosis
        ("why didn't this fire / why did it skip"). /trade is
        execution anatomy ("what happened to my money").
        """
        import re as _re
        import json as _json
        from datetime import date as _date, datetime as _dt
        from agents.market_intelligence.collector import _ET
        from agents.market_intelligence.db import get_pool, get_security_exchange_map
        from agents.market_intelligence.friday_watchlist import (
            _TV_EXCHANGE_MAP, _TG_SAFE_LIMIT,
        )
        from agents.market_intelligence.briefing import send_telegram_message
        import os as _os, httpx as _httpx

        async def _send_plain_with_keyboard(text: str, keyboard: list[list[dict]]) -> bool:
            bot_token = _os.environ.get("TELEGRAM_BOT_TOKEN")
            allowed = _os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "")
            ids = [x.strip() for x in allowed.split(",") if x.strip()]
            if not bot_token or not ids:
                return False
            payload = {
                "chat_id": int(ids[0]),
                "text": text,
                "disable_web_page_preview": True,
                "reply_markup": {"inline_keyboard": keyboard},
            }
            try:
                async with _httpx.AsyncClient(timeout=15) as client:
                    r = await client.post(
                        f"https://api.telegram.org/bot{bot_token}/sendMessage",
                        json=payload,
                    )
                    r.raise_for_status()
                return True
            except Exception as e:
                logger.warning(f"trade plain send failed: {e}")
                return False

        raw = request.task.strip()
        tokens = raw.split()
        cands = _re.findall(r'\b([A-Z]{2,5})\b', raw.upper())
        skip = _PREPOSITION_SKIP | {"TRADE", "THE", "FOR", "AND", "MY"}
        ticker = next((t for t in cands if t not in skip), None)
        if not ticker:
            return self._ok(request, result="Usage: /trade TICKER [YYYY-MM-DD]")

        target_date: _date | None = None
        for tok in tokens[1:]:
            try:
                target_date = _date.fromisoformat(tok)
                break
            except ValueError:
                continue

        book = _request_book(request)     # 'paper' only in the paper chat (badge wording)
        books = _request_books(request)   # paper chat -> ['paper']; elsewhere both books, rows tagged
        pool = await get_pool()
        async with pool.acquire() as conn:
            if target_date:
                trade = await conn.fetchrow("""
                    SELECT id, ticker, alert_date, status, entry_price,
                           stop_price, entry_shares, remaining_shares,
                           total_pnl, hold_days, exits, closed_at, entry_attempt, account_mode
                    FROM mi_live_trades
                    WHERE ticker=$1 AND alert_date=$2 AND account_mode = ANY($3)
                    ORDER BY id DESC LIMIT 1
                """, ticker, target_date, books)
            else:
                # Prefer the most recent trade that actually entered (not skipped/
                # cancelled with zero shares). Falls back to most-recent if none
                # entered — preserves the old behaviour for ticker that only has
                # skip rows. Without this, `/trade SMCI` on a day SMCI also has
                # a skipped alert returns the empty row.
                trade = await conn.fetchrow("""
                    SELECT id, ticker, alert_date, status, entry_price,
                           stop_price, entry_shares, remaining_shares,
                           total_pnl, hold_days, exits, closed_at, entry_attempt, account_mode
                    FROM mi_live_trades
                    WHERE ticker=$1 AND account_mode = ANY($2)
                      AND status NOT IN ('skipped','cancelled','rejected')
                    ORDER BY alert_date DESC, id DESC LIMIT 1
                """, ticker, books)
                if not trade:
                    trade = await conn.fetchrow("""
                        SELECT id, ticker, alert_date, status, entry_price,
                               stop_price, entry_shares, remaining_shares,
                               total_pnl, hold_days, exits, closed_at, entry_attempt, account_mode
                        FROM mi_live_trades
                        WHERE ticker=$1 AND account_mode = ANY($2)
                        ORDER BY alert_date DESC, id DESC LIMIT 1
                    """, ticker, books)
            if not trade:
                tail = f" on {target_date}" if target_date else ""
                return self._ok(
                    request,
                    result=(f"{PAPER_BOOK_BADGE}\n" if book == "paper" else "")
                    + f"📋 {ticker} — no {'paper ' if book == 'paper' else ''}trade row{tail}. Try /why for skip/cancel diagnosis.",
                )

            orders = await conn.fetch("""
                SELECT id, alpaca_order_id, side, order_type, qty, filled_qty,
                       filled_avg_price, status, purpose, exit_reason,
                       stop_price, limit_price, submitted_at, filled_at,
                       cancelled_at
                FROM mi_live_orders
                WHERE trade_id=$1
                ORDER BY submitted_at ASC, id ASC
            """, trade["id"])

            # Audit events not represented in mi_live_orders: stop-update
            # attempts that failed before producing an order row, and the
            # naked-position window detection. Bounded to alert_date → close.
            #
            # #607 (2026-09-04): `stop_update_retry_succeeded` is now IN this
            # list. Before, a first-attempt place_stop_order failure (the
            # #433 OTO-leg-vs-refresh transient — retried 3s later and usually
            # wins, protection never lapsing) rendered here as a bare
            # `stop_update_failed` with no counterpart row to contradict it —
            # a healthy self-heal read as an open alarm (AMLX 08-24..28: 5 of
            # 5 "failures" were retries that won). `detail` is now selected
            # too so the bridge below can tell a pre-rename attempt-1 row
            # apart from a genuinely terminal one.
            window_end = trade.get("closed_at") or _dt.now(tz=_ET)
            events = await conn.fetch(r"""
                SELECT created_at, event_type, summary, detail
                FROM mi_audit_log
                WHERE created_at >= ($1::date - INTERVAL '1 day')
                  AND created_at <= ($2::timestamptz + INTERVAL '1 day')
                  AND summary ~* ('\m' || $3 || '\M')
                  AND event_type IN (
                      'stop_update_started','stop_update_failed',
                      'stop_update_retry_succeeded','naked_position_detected'
                  )
                ORDER BY created_at ASC
            """, trade["alert_date"], window_end, ticker)

        from agents.market_intelligence.closed_trade_line import parse_exits
        exits = parse_exits(trade.get("exits"))

        entry_date = trade["alert_date"]
        closed_at = trade.get("closed_at")
        close_str = closed_at.astimezone(_ET).strftime("%m/%d") if closed_at else "open"
        pnl_v = float(trade.get("total_pnl") or 0)
        pnl_emoji = "✅" if pnl_v > 0 else ("❌" if pnl_v < 0 else "⚪")
        status = trade.get("status") or "?"
        entry_sh = int(trade.get("entry_shares") or 0)
        remaining = int(trade.get("remaining_shares") or 0)
        attempt = trade.get("entry_attempt") or 1

        attempt_tag = f" · attempt {attempt}" if attempt and attempt > 1 else ""
        lines = ([PAPER_BOOK_BADGE] if book == "paper" else []) + [
            f"📋 {'' if book == 'paper' else _book_tag(trade.get('account_mode'))}{ticker} — trade #{trade['id']} · {entry_date.strftime('%m/%d')} → {close_str}{attempt_tag}",
            f"   {pnl_emoji} P&L ${pnl_v:+,.2f}  ·  status={status}  ·  {entry_sh} sh entered, {remaining} remaining",
        ]

        # ENTRY — buy orders chronologically
        entry_orders = [o for o in orders if (o["side"] or "").lower() == "buy"]
        lines.append("")
        lines.append("ENTRY")
        if not entry_orders:
            lines.append("  (no entry orders recorded)")
        for o in entry_orders:
            sub = o["submitted_at"].astimezone(_ET) if o["submitted_at"] else None
            fil = o["filled_at"].astimezone(_ET) if o["filled_at"] else None
            qty = int(o["qty"] or 0)
            fq = int(o["filled_qty"] or 0)
            avg = o["filled_avg_price"]
            trig = o["stop_price"]
            lim = o["limit_price"]
            spec_bits = []
            if trig is not None:
                spec_bits.append(f"trigger ${float(trig):.2f}")
            if lim is not None:
                spec_bits.append(f"limit ${float(lim):.2f}")
            spec = " / ".join(spec_bits) if spec_bits else (o["order_type"] or "?")
            sub_s = sub.strftime("%m/%d %H:%M:%S") if sub else "—"
            lines.append(f"  {sub_s}  placed   {qty} sh  {spec}")
            st = (o["status"] or "").lower().split(".")[-1]
            if "fill" in st and fq > 0:
                avg_s = f"${float(avg):.2f}" if avg else "?"
                elapsed = ""
                if sub and fil:
                    secs = int((fil - sub).total_seconds())
                    elapsed = f"  ({secs // 60}m {secs % 60}s)" if secs >= 60 else f"  ({secs}s)"
                fil_s = fil.strftime("%m/%d %H:%M:%S") if fil else "—"
                lines.append(f"  {fil_s}  filled   {fq} sh @ {avg_s}{elapsed}")
            elif "cancel" in st:
                cx = o["cancelled_at"].astimezone(_ET) if o["cancelled_at"] else None
                cx_s = cx.strftime("%m/%d %H:%M:%S") if cx else "—"
                lines.append(f"  {cx_s}  cancelled")

        # STOPS — sell-side stop orders + audit events (failures, naked windows)
        stop_orders = [
            o for o in orders
            if o["purpose"] == "stop_loss"
            or ((o["side"] or "").lower() == "sell"
                and (o["order_type"] or "").lower().endswith("stop"))
        ]
        stop_items: list[tuple] = []
        for o in stop_orders:
            sub = o["submitted_at"].astimezone(_ET) if o["submitted_at"] else None
            cx = o["cancelled_at"].astimezone(_ET) if o["cancelled_at"] else None
            fil = o["filled_at"].astimezone(_ET) if o["filled_at"] else None
            sp = o["stop_price"]
            qty = int(o["qty"] or 0)
            fq = int(o["filled_qty"] or 0)
            avg = o["filled_avg_price"]
            sp_s = f"${float(sp):.2f}" if sp is not None else "?"
            st = (o["status"] or "").lower().split(".")[-1]
            if "fill" in st and fq > 0:
                avg_s = f"${float(avg):.2f}" if avg else "?"
                t = fil or sub
                stop_items.append((
                    t,
                    f"  {t.strftime('%m/%d %H:%M:%S')}  🔴 STOP HIT  {fq} sh @ {avg_s} (stop was {sp_s})",
                ))
            elif "cancel" in st:
                if sub:
                    stop_items.append((
                        sub,
                        f"  {sub.strftime('%m/%d %H:%M:%S')}  placed   {qty} sh @ {sp_s}",
                    ))
                if cx:
                    stop_items.append((
                        cx,
                        f"  {cx.strftime('%m/%d %H:%M:%S')}  cancelled (was {sp_s})",
                    ))
            else:
                t = sub
                stop_items.append((
                    t,
                    f"  {t.strftime('%m/%d %H:%M:%S') if t else '—'}  placed   {qty} sh @ {sp_s}  [{st}]",
                ))
        for e in events:
            ts = e["created_at"].astimezone(_ET)
            summary = (e["summary"] or "").strip()
            # Strip the "TICKER:" prefix and other tracer scaffolding
            summary = _re.sub(rf"^\s*{ticker}:\s*", "", summary)
            if e["event_type"] == "stop_update_failed":
                # #607 DATED BRIDGE (2026-09-04): before this date, one type
                # covered BOTH the transient attempt-1 hiccup (retried 3s
                # later and usually won — order_manager.py's #433 note) and
                # the genuinely terminal both-attempts-failed case. A
                # pre-rename attempt-1 row is superseded by its own
                # `stop_update_retry_succeeded` row (selected below) telling
                # the true, recovered outcome — rendering this one too would
                # just repeat "FAILED" over a healthy self-heal, which is the
                # AMLX bug this fix closes. New rows are always terminal (the
                # transient case now logs as `stop_update_retry_triggered`,
                # which this query does not select), so this attempt check is
                # dead once no pre-rename attempt-1 rows remain in the
                # retention window — remove it then, not before.
                try:
                    attempt = _json.loads(e["detail"] or "{}").get("attempt")
                except (ValueError, TypeError, AttributeError) as parse_err:
                    # NARROW + LOUD, deliberately (same rule system_review.py's
                    # _recovered uses for this exact shape). Fail direction:
                    # an unreadable detail must never buy silence on the stop
                    # path — treat it as the terminal (real-alarm) shape.
                    logger.warning(
                        "/trade %s: could not read `attempt` from a stop_update_failed "
                        "row (%s: %s) — rendering as terminal FAILED rather than "
                        "assuming it self-healed", ticker, type(parse_err).__name__, parse_err)
                    attempt = None
                if attempt == 1:
                    continue
                stop_items.append((
                    ts,
                    f"  {ts.strftime('%m/%d %H:%M:%S')}  ⚠️ update FAILED — {summary[:90]}",
                ))
            elif e["event_type"] == "stop_update_retry_succeeded":
                stop_items.append((
                    ts,
                    f"  {ts.strftime('%m/%d %H:%M:%S')}  ✅ update recovered — {summary[:90]}",
                ))
            elif e["event_type"] == "naked_position_detected":
                stop_items.append((
                    ts,
                    f"  {ts.strftime('%m/%d %H:%M:%S')}  ⚠️ NAKED window (no broker stop active)",
                ))
            elif e["event_type"] == "stop_update_started":
                stop_items.append((
                    ts,
                    f"  {ts.strftime('%m/%d %H:%M:%S')}  update started — {summary[:60]}",
                ))
        stop_items.sort(key=lambda x: x[0] or _dt.min.replace(tzinfo=_ET))
        lines.append("")
        lines.append("STOPS")
        if not stop_items:
            lines.append("  (no stop orders or stop-update events)")
        for _, s in stop_items:
            lines.append(s)

        # EXITS — prefer the canonical exits[] JSONB; fall back to deriving
        # from mi_live_orders sell-side fills when that JSONB is empty but
        # broker orders show real fills (SMCI 5/06: partial + stop-hit
        # filled but never committed to exits[] — known data-integrity bug).
        lines.append("")
        lines.append("EXITS")
        if exits:
            for ex in exits:
                t_raw = ex.get("time") or ex.get("filled_at")
                try:
                    t = _dt.fromisoformat(t_raw).replace(tzinfo=_ET) if t_raw else None
                except Exception as e:
                    logger.debug(f"/trade {ticker}: malformed exit timestamp {t_raw!r}: {e}")
                    t = None
                price = ex.get("price")
                shares = int(ex.get("shares") or 0)
                reason = (ex.get("reason") or "?").replace("_", " ")
                ex_pnl = ex.get("pnl")
                pnl_s = f"${float(ex_pnl):+,.2f}" if ex_pnl is not None else "?"
                price_s = f"${float(price):.2f}" if price is not None else "?"
                ts_s = t.strftime("%m/%d %H:%M:%S") if t else "—"
                lines.append(f"  {ts_s}  {reason}   {shares} sh @ {price_s}   {pnl_s}")
        else:
            # Fallback: derive from filled sell orders. Estimate pnl per leg
            # using entry_price (best available — actual cost basis may differ
            # per partial). Mark "[derived]" so the user knows this came from
            # the orders table, not the canonical commit log.
            entry_basis = trade.get("entry_price")
            derived_exits = [
                o for o in orders
                if (o["side"] or "").lower() == "sell"
                and "fill" in (o["status"] or "").lower().split(".")[-1]
                and (o["filled_qty"] or 0) > 0
            ]
            if not derived_exits:
                lines.append("  (no exits committed)")
            else:
                lines.append("  [derived from mi_live_orders — exits[] JSONB is empty]")
                for o in derived_exits:
                    t = o["filled_at"].astimezone(_ET) if o["filled_at"] else None
                    fq = int(o["filled_qty"] or 0)
                    avg = o["filled_avg_price"]
                    reason = (o["exit_reason"] or o["purpose"] or "?").replace("_", " ")
                    price_s = f"${float(avg):.2f}" if avg else "?"
                    ts_s = t.strftime("%m/%d %H:%M:%S") if t else "—"
                    if entry_basis and avg:
                        leg_pnl = (float(avg) - float(entry_basis)) * fq
                        pnl_s = f"${leg_pnl:+,.2f}"
                    else:
                        pnl_s = "?"
                    lines.append(f"  {ts_s}  {reason}   {fq} sh @ {price_s}   {pnl_s}")

        body_text = "\n".join(lines)

        try:
            ex_map = await get_security_exchange_map([ticker])
            tv_prefix = _TV_EXCHANGE_MAP.get(ex_map.get(ticker, ""), "NASDAQ")
            tv_url = f"https://www.tradingview.com/chart/?symbol={tv_prefix}:{ticker}"
            keyboard = [[{"text": f"📈 {ticker} chart", "url": tv_url}]]
            if _reply_in_place(request):
                # typed in a chat: the orchestrator replies THERE (no direct post to the first allowed
                # user's chat). The chart button cannot ride a returned string, so the link is a plain line.
                return self._ok(request, result=body_text + f"\n📈 {ticker} chart: {tv_url}")
            if len(body_text) <= _TG_SAFE_LIMIT:
                delivered = await _send_plain_with_keyboard(body_text, keyboard)
            else:
                body_ok = await send_telegram_message(body_text)
                btn_ok = await _send_plain_with_keyboard(f"📈 {ticker} chart →", keyboard)
                delivered = bool(body_ok and btn_ok)
            if delivered:
                return self._ok(request, result="")
            return self._ok(request, result=body_text)
        except Exception as e:
            logger.warning(f"trade keyboard send failed for {ticker}: {e}")
            return self._ok(request, result=body_text)

    async def _handle_hud(self, request: AgentRequest) -> AgentResponse:
        msg = await _build_hud_text()
        return self._ok(request, result=msg)

    async def _handle_ideas_query(self, request: AgentRequest) -> AgentResponse:
        """`/ideas` — unified trade-ideas front door: substrate-backed Stocks in Play
        + top NAMED ideas per strategy (ADR 0004 consolidation). The per-strategy
        drill-down buttons + edit-in-place ← back nav live in channels/telegram.py
        (orchestrator), mirroring /hud; this returns the summary TEXT only. SHADOW-safe
        — read-only aggregation, no trades."""
        from agents.market_intelligence.ideas_board import build_ideas_text
        return self._ok(request, result=await build_ideas_text())

    async def _handle_friday_watchlist(self, request: AgentRequest) -> AgentResponse:
        """Curated weekly watchlist — sends Telegram digest, returns ack."""
        from agents.market_intelligence.friday_watchlist import run_friday_watchlist
        try:
            result = await run_friday_watchlist(window_days=7, persist=False)
        except Exception as e:
            logger.warning(f"/watchlist friday: run_friday_watchlist failed: {e}")
            return self._ok(request, result=f"Friday watchlist failed: `{e}`")
        if result["delivered"]:
            return self._ok(
                request,
                result=f"📬 Watchlist sent — {result['row_count']} tickers.",
            )
        return self._ok(
            request,
            result=f"Watchlist generated ({result['row_count']} tickers) but Telegram delivery failed — check logs.",
        )

    async def _handle_pregame(self, request: AgentRequest) -> AgentResponse:
        """Compact trade-ready shortlist: regime, Accelerating themes, HIGH EPs, watchlist MAs, 9M."""
        import asyncio as _aio
        from agents.market_intelligence.db import (
            get_active_themes,
            get_overnight_watchlist,
            get_today_9m_ep_alerts,
            get_all_9m_sugar_babies,
            latest_market_data_date,
        )
        from agents.market_intelligence.collector import et_today, prev_trading_days

        today = et_today()
        # Roll back to most recent date with EP/9M scan data — covers post-midnight
        # pre-scan window AND weekends/holidays in one shot. If today has data
        # (post 7 AM scan), data_date == today and the tag below stays empty.
        data_date = await latest_market_data_date(today) or today
        data_date_str = data_date.isoformat()
        yesterday = prev_trading_days(1, from_date=data_date)[0]

        watchlist_rows = await get_overnight_watchlist()
        watchlist_tickers = [r["symbol"] for r in watchlist_rows]

        # Sugar babies for the next open: if data_date's EOD sweep has already run,
        # data_date's confirmed babies are what we'll trade next session. Otherwise
        # fall back to the prior trading day (regardless of day2_status — so
        # traded ones stay visible after their ORB orders fire).
        regime, ep_alerts, themes, ma_rows, ninem_alerts, sugar_today, sugar_yday = await _aio.gather(
            get_latest_regime(),
            get_today_ep_alerts(data_date_str),
            get_active_themes(),
            get_ma_pullbacks(data_date_str, tickers=watchlist_tickers or None),
            get_today_9m_ep_alerts(data_date_str),
            get_all_9m_sugar_babies(data_date),
            get_all_9m_sugar_babies(yesterday),
            return_exceptions=True,
        )
        sugar_babies = sugar_today if isinstance(sugar_today, list) and sugar_today else sugar_yday

        sep = "━━━━━━━━━━━━━━━━━━━━━"
        now_et = today.strftime("%a %b %-d %I:%M %p ET").lstrip("0")
        # Tag the data date when it's not today (weekend, holiday, or pre-scan window).
        if data_date != today:
            data_tag = f" _(data: {data_date.strftime('%a %b %-d').lstrip('0')})_"
        else:
            data_tag = ""
        lines = [f"📋 *Pregame — {now_et}*{data_tag}", sep]

        # Regime
        r = regime if isinstance(regime, dict) else {}
        regime_name = r.get("regime", "Unknown")
        qqq_ok = r.get("qqq_ema_bullish")
        qqq_icon = "✅" if qqq_ok else ("❌" if qqq_ok is False else "❓")
        ep_bar, _ = await acting_ep_bar(r.get("ep_threshold", "?"))   # the bar that ACTS (#533)
        lines.append(f"📈 Regime: *{regime_name}* | QQQ {qqq_icon} | EP bar: {ep_bar}")

        # Accelerating themes only — sort by rs_avg desc (was alphabetical from DB)
        if isinstance(themes, list):
            accel = [t for t in themes if t.get("stage") == "Accelerating"]
            accel.sort(key=lambda t: t.get("rs_avg") or 0, reverse=True)
            if accel:
                lines.append("")
                lines.append("🔥 *Accelerating Themes:*")
                for t in accel[:5]:
                    tks = " ".join((t.get("tickers") or [])[:4])
                    rs = t.get("rs_avg")
                    rs_str = f" (RS {rs:.0f})" if rs is not None else ""
                    lines.append(f"  {t['name']}{rs_str}  {tks}")

        # HIGH EPs only
        if isinstance(ep_alerts, list):
            high_eps = [e for e in ep_alerts if e.get("score_tier") == "HIGH"]
            if high_eps:
                lines.append("")
                lines.append(f"🎯 *HIGH EPs today ({len(high_eps)}):*")
                for ep in high_eps[:6]:
                    lines.append(
                        f"  *{ep['ticker']}*  {ep.get('gap_pct', 0):+.1f}%  score {ep['ep_score']:.0f}"
                    )
            else:
                lines.append("")
                lines.append("🎯 No HIGH EPs today yet.")

        # Watchlist MA pullbacks
        if isinstance(ma_rows, list) and ma_rows:
            lines.append("")
            lines.append("📍 *Watchlist near MAs:*")
            for row in ma_rows[:5]:
                pct = row.get("pct_from_ma", 0)
                lines.append(f"  {row['ticker']}  {row.get('ma_label','?')}  {pct:+.1f}%")

        # 9M sugar babies
        if isinstance(sugar_babies, list) and sugar_babies:
            icon = {"pending": "⏳", "traded": "✅", "skipped": "⏭️"}
            lines.append("")
            lines.append(f"🏦 *9M Day 2 ({len(sugar_babies)}):* " +
                         " ".join(f"{icon.get(b.get('day2_status') or '', '❓')}{b['ticker']}"
                                  for b in sugar_babies[:4]))
        else:
            lines.append("")
            lines.append("🏦 No 9M sugar babies.")

        return self._ok(request, result="\n".join(lines))

    async def _handle_rubric_query(self, request: AgentRequest) -> AgentResponse:
        """`/rubric TICKER [YYYY-MM-DD]` — full catalyst rubric breakdown.

        Surfaces the 6-axis methodology score + per-axis reasoning + source
        attribution + extraction quality. Use after an EP alert to dig into
        the methodology assessment, or to inspect an already-downgraded
        catalyst.
        """
        import re as _re
        from datetime import date as _date, datetime as _datetime
        from agents.market_intelligence.collector import et_today
        from agents.market_intelligence.catalyst_metrics_extractor import (
            lookup_cached_metrics, extract_earnings_metrics,
        )
        from agents.market_intelligence.catalyst_rubric_runtime import (
            format_rubric_full_breakdown,
        )
        from agents.market_intelligence.collector import (
            get_fmp_news, search_news_perplexity,
        )

        raw = request.task.strip()
        cands = _re.findall(r'\b([A-Z]{2,5})\b', raw.upper())
        skip = _PREPOSITION_SKIP | {"RUBRIC"}
        ticker = next((t for t in cands if t not in skip), None)
        if not ticker:
            return self._ok(request, result="Usage: /rubric TICKER [YYYY-MM-DD]")

        target_date: _date | None = None
        for tok in raw.split():
            try:
                target_date = _datetime.strptime(tok, "%Y-%m-%d").date()
                break
            except ValueError:
                continue
        if target_date is None:
            target_date = et_today()

        # Try cache first
        extracted = await lookup_cached_metrics(ticker, target_date)
        if extracted is None:
            # No cache for this ticker+date — run fresh extraction
            try:
                fmp_news = await get_fmp_news(ticker, limit=5)
                perplexity_text = await search_news_perplexity(
                    f"What caused {ticker} stock to gap up? Latest catalyst.",
                    recency="week",
                )
                extracted = await extract_earnings_metrics(
                    ticker, target_date,
                    claude_analysis=None,
                    perplexity_text=perplexity_text,
                    fmp_news=fmp_news,
                )
            except Exception as e:
                logger.warning(f"earnings-metrics extraction failed for {ticker}: {e}")
                return self._ok(
                    request,
                    result=f"{ticker}: extraction failed — {e}",
                )

        text = format_rubric_full_breakdown(ticker, extracted, target_date)
        # Theme membership (C8) — append for /rubric command
        try:
            from agents.market_intelligence.catalyst_rubric_runtime import (
                get_theme_membership, format_theme_for_telegram,
            )
            _theme = await get_theme_membership(ticker)
            text += "\n\n" + format_theme_for_telegram(_theme)
        except Exception as _te:
            logger.debug(f"/rubric theme block failed for {ticker}: {_te}")
        return self._ok(request, result=text)

    async def _handle_eps_detail(self, request: AgentRequest) -> AgentResponse:
        """Inline keyboard detail: /eps_detail {tier} {date_str}"""
        from agents.market_intelligence.collector import last_trading_day
        parts = request.task.strip().split()
        # parts: ['/eps_detail', tier, date_str]
        tier = parts[1].upper() if len(parts) > 1 else "HIGH"
        date_str = parts[2] if len(parts) > 2 else last_trading_day().isoformat()

        alerts = await get_today_ep_alerts(date_str)
        # Shared EP message builder so this drill-down matches the HUD/keyword
        # `_handle_ep_query` and the morning briefing exactly.
        from agents.market_intelligence.briefing import format_ep_message

        high = [a for a in alerts if a.get("score_tier") == "HIGH"]
        mod = [a for a in alerts if a.get("score_tier") == "MODERATE"]

        if tier == "SUMMARY":
            return self._ok(request, result=f"🎯 *EP Alerts — {date_str}*\n{len(high)} HIGH · {len(mod)} MODERATE")

        if tier == "ALL":
            # Unified single-message view (2026-05-29): /ep shows ALL EPs at once
            # instead of a summary + [View HIGH]/[View MODERATE] drill-down step.
            # HIGH first, then MODERATE; the block's tier emoji (🔥/⚡) marks each.
            if not (high or mod):
                return self._ok(request, result=f"No EP alerts for {date_str}.")
            header = f"🎯 *EP Alerts — {date_str}* — {len(high)} HIGH, {len(mod)} MODERATE"
            return self._ok(request, result=format_ep_message(header, high + mod))

        filtered = [a for a in alerts if a.get("score_tier") == tier]
        if not filtered:
            return self._ok(request, result=f"No {tier} EP alerts for {date_str}.")

        header = f"🎯 *{tier} EPs — {date_str}* ({len(filtered)})"
        return self._ok(request, result=format_ep_message(header, filtered))

    async def _handle_themes_detail(self, request: AgentRequest) -> AgentResponse:
        """HUD "Themes" drill-down (hud:themes → fixed task `/themes_detail All`):
        the full hierarchical ecosystem board — same shared renderer as /themes
        (#473, ADR 0032). Any argument is ignored — the SUMMARY/stage-filter
        variants died with the `themes:*` callback pathway (393b980 + #473)."""
        from agents.market_intelligence.briefing import _compute_scored_themes
        from agents.market_intelligence.theme_ecosystems import (
            format_ecosystem_board, load_ecosystem_assignments,
        )

        today_str = et_today().isoformat()
        themes = await get_today_themes(today_str)

        if not themes:
            return self._ok(request, result="No theme data yet.")

        all_tickers = list({tk for t in themes for tk in (t.get("tickers") or [])})
        theme_rs_data, prior_scores, eco_map = await asyncio.gather(
            get_rs_for_tickers(today_str, all_tickers) if all_tickers else asyncio.sleep(0),
            get_prior_theme_scores(today_str),
            load_ecosystem_assignments(),   # fail-safe: {} → flat board
        )
        if theme_rs_data is None:
            theme_rs_data = {}

        scored_themes, fading = _compute_scored_themes(themes, theme_rs_data, prior_scores or {})
        if not (scored_themes or fading):
            return self._ok(request, result="No scored themes yet.")

        lines = [f"*{len(scored_themes)} Active Themes — {today_str}*"]
        lines += format_ecosystem_board(scored_themes, fading, theme_rs_data, eco_map)
        return self._ok(request, result="\n".join(lines))

    async def _handle_scanned_query(self, request: AgentRequest) -> AgentResponse:
        """`/scanned [YYYY-MM-DD]` — the rejection-visibility surface.

        One screen, two halves (operator-agreed 2026-08-24, after "how do I
        see what's rejected?" had no answer): the funnel as counts-only lines
        in scan order (zero stages still print), then the graded names ranked
        by what they did afterwards. READ-ONLY — reports what already
        happened, changes no rule (THE LINE). Also reachable via the /trades
        [Scanned] button (routes here through /trades_detail scanned).
        """
        import re as _re
        from datetime import date as _date
        from agents.market_intelligence.collector import last_trading_day
        from agents.market_intelligence.db import get_ep_scanned_day
        from agents.market_intelligence.scanned_report import render_scanned_day

        m = _re.search(r"(\d{4}-\d{2}-\d{2})", request.task)
        if m:
            try:
                query_date = _date.fromisoformat(m.group(1))
            except ValueError:
                return self._ok(
                    request,
                    result="Usage: `/scanned` (today) or `/scanned YYYY-MM-DD`",
                )
        else:
            # Default = the current trading day (today on a market day; the
            # last one on weekends/holidays, when no scan ran).
            query_date = last_trading_day()

        data = await get_ep_scanned_day(query_date)
        return self._ok(request, result=render_scanned_day(query_date, data))

    async def _trades_nav(self, request: AgentRequest, parts: list[str], book: str) -> AgentResponse:
        """`/trades_detail nav <arg|-> [paper]` — the data channels/telegram.py builds the /trades
        buttons from (JSON): the active strategies of the book, whether any retired ones exist, the
        SKIP-RULE strategy (one active, none retired), and `match` = the strategy a typed arg names
        (checked BEFORE the ticker path). A read failure returns `{}` so the keyboard falls back to the
        legacy buttons rather than showing none."""
        import json as _json
        from agents.market_intelligence import trades_by_strategy as tbs
        arg = parts[2] if len(parts) > 2 and parts[2].lower() != "paper" else "-"
        try:
            async with (await get_pool()).acquire() as conn:
                bs = await tbs.load_book_strategies(conn, book)
            match = tbs.resolve_arg(bs, arg) if arg != "-" else None
            payload = tbs.nav_payload(bs, match)
        except Exception as e:  # loud-ok: display only — legacy buttons are the fallback
            logger.warning(f"/trades nav unavailable, legacy buttons shown: {e}")
            payload = {}
        return self._ok(request, result=_json.dumps(payload))

    async def _handle_trades_detail(self, request: AgentRequest) -> AgentResponse:
        """Inline keyboard detail: /trades_detail {view} [{date}] [paper|live]

        The optional trailing `paper` token (2026-11-19) is how a command typed in the Apollo Paper
        chat asks for the PAPER book (channels/telegram.py appends it); absent = the live book,
        byte-for-byte the old behaviour. The legacy `/trades_detail paper` VIEW (parts[1], the dead
        EOD-sim table) is a different thing and is untouched."""
        from agents.market_intelligence.collector import last_trading_day
        from agents.market_intelligence.closed_trade_line import fmt_closed_line, parse_exits
        from agents.market_intelligence.trade_stats import fmt_size_stop_lines, read_open_position_stats

        parts = request.task.strip().split()
        view = parts[1].lower() if len(parts) > 1 else "summary"
        # internal forms match the exact lowercase token: Telegram uppercases a typed ticker, so
        # `/trades NAV` can never reach them
        internal = parts[1] if len(parts) > 1 and parts[1] in ("nav", "strat") else None
        date_str = parts[2] if len(parts) > 2 else last_trading_day().isoformat()
        # the book: ONLY a literal trailing `paper` token flips it; anything else (incl. a date) = live
        book = "paper" if (len(parts) > 2 and parts[-1].lower() == "paper") else "live"
        if book == "paper" and not re.match(r"\d{4}-\d{2}-\d{2}$", date_str):
            date_str = last_trading_day().isoformat()   # `/trades_detail summary paper` (no date)

        # ── /trades by STRATEGY (operator 2026-11-24; trades_by_strategy.py) ──────────────────
        # Two extra task forms, both internal to channels/telegram.py:
        #   /trades_detail nav <arg|-> [paper]                          -> JSON the keyboard is built from
        #   /trades_detail strat <scope> <view> <date> [paper]          -> that view scoped to a strategy
        # `scope` = a signal_type or `retired` (the folded group). Everything else is unchanged.
        from agents.market_intelligence import trades_by_strategy as tbs
        scope_tok: str | None = None
        if internal == "strat" and len(parts) >= 5:
            scope_tok, view, date_str = parts[2].lower(), parts[3].lower(), parts[4]
            if not re.match(r"\d{4}-\d{2}-\d{2}$", date_str):
                date_str = last_trading_day().isoformat()
        if internal == "nav":
            return await self._trades_nav(request, parts, book)

        async def _book_strategies() -> dict:
            """The book's strategies (active / retired), or an empty board when the registry or the
            stats read fails — the old unscoped pages then render exactly as before."""
            try:
                async with (await get_pool()).acquire() as _c:
                    return await tbs.load_book_strategies(_c, book)
            except Exception as e:  # loud-ok: display only — the unscoped legacy page is the fallback
                logger.warning(f"/trades strategy board unavailable, legacy page shown: {e}")
                return {"active": [], "retired": [], "all_ids": set()}

        async def _version_lines(sig: str) -> str:
            """The strategy's split by setup (buy-rule) version, as a block ending in a newline; '' for a
            strategy with no version registry, the retired group, or a failed read (the page as before)."""
            if sig == tbs.RETIRED or not tbs.has_versions(sig):
                return ""                     # no registry (MAGNA53 today): no connection, no query
            try:
                async with (await get_pool()).acquire() as _c:
                    block = tbs.render_versions(await tbs.load_version_stats(_c, book, sig))
            except Exception as e:  # loud-ok: display only — the strategy page renders without the split
                logger.warning(f"/trades version split unavailable for {sig}: {e}")
                return ""
            return block + "\n" if block else ""

        scope_bs: dict | None = None
        scope_sigs: list[str] | None = None
        if scope_tok is not None:
            # the board is needed only to expand `retired` into its ids or for the summary header;
            # a single-strategy Closed / Skipped / Scanned tap scopes to the token alone
            if scope_tok == tbs.RETIRED or view == "summary":
                scope_bs = await _book_strategies()
                scope_sigs = tbs.scope_sigs(scope_bs, scope_tok)
            else:
                scope_sigs = [scope_tok]
        # bound `$2` scope filter (only when scoped); the book stays `$1` in every query
        def _scope_clause(n: int) -> str:   # the bound scope filter at placeholder $n ('' when unscoped)
            return f" AND COALESCE(signal_type, 'unlabelled') = ANY(${n}::text[])" if scope_sigs is not None else ""
        scope_sql = _scope_clause(2)
        scope_args = (scope_sigs,) if scope_sigs is not None else ()
        tbs_scope_label = ("retired strategies" if scope_tok == tbs.RETIRED else f"`{scope_tok}`") if scope_tok else ""

        # /trades [Scanned] button → the /scanned screen. Checked before the
        # pool acquire — this view has its own data path (_handle_scanned_query
        # picks the date out of request.task).
        if view == "scanned":
            scanned = await self._handle_scanned_query(request)
            if scope_tok is not None and scanned.result:
                # the scan has no strategy column: say so rather than show unscoped data silently
                # the scan is the EP gap scan (MAGNA53's); breakout_v1's own list is not in it
                if scope_tok != "magna53":
                    scanned.result = (f"_This is the EP gap scan — {'retired-strategy' if scope_tok == tbs.RETIRED else scope_tok} candidates are not in it._\n\n"
                                      + scanned.result)
            return scanned

        pool = await get_pool()


        async def _build_summary() -> str:
            """Open positions (with live Alpaca prices) + last 5 closed + totals."""
            from agents.market_intelligence import execution_client as alpaca  # facade (#256 W1-s2): same read names, body unchanged

            async with pool.acquire() as conn:
                # #447: the MAIN /trades summary is the REAL-MONEY (live) book — every block
                # filters account_mode='live'. Without it these mixed the historical PAPER book
                # in and the realized total read paper-dominated (operator 7/10). Paper-lane rows
                # are reached per ticker (`_handle_trades_query`, #624), never blended in here. The
                # separate 'Paper (legacy)' button reads the dead mi_paper_trades EOD-sim table.
                open_rows = await conn.fetch(f"""
                    SELECT ticker, alert_date, entry_price, remaining_shares,
                           stop_price, hard_stop, total_pnl, hold_days,
                           partial_taken, breakeven_active, ep_score,
                           catalyst_quality, exits, stop_order_id
                    FROM mi_live_trades
                    WHERE status = 'filled' AND remaining_shares > 0
                      AND account_mode = $1  -- the book (#447: live unless the paper chat asked)
                      {scope_sql}
                    ORDER BY alert_date ASC
                """, book, *scope_args)
                pending_rows = await conn.fetch(f"""
                    SELECT ticker, alert_date, status, entry_shares, orb_high,
                           orb_low, stop_price, ep_score, catalyst_quality
                    FROM mi_live_trades
                    WHERE status IN ('order_placed', 'pending_confirmation')
                      AND account_mode = $1  -- the book
                      {scope_sql}
                    ORDER BY alert_date ASC, ticker
                """, book, *scope_args)
                closed_rows = await conn.fetch(f"""
                    SELECT ticker, entry_price, total_pnl, hold_days,
                           exits, ep_score, ep_score_scale, alert_date, closed_at,
                           hard_stop, orb_low, entry_shares  -- #696: the R frame
                    FROM mi_live_trades
                    WHERE status = 'closed'
                      AND account_mode = $1  -- the book
                      {scope_sql}
                    ORDER BY closed_at DESC NULLS LAST
                    LIMIT 5
                """, book, *scope_args)
                stats = await conn.fetchrow(f"""
                    SELECT
                        COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl > 0) AS winners,
                        COUNT(*) FILTER (WHERE status = 'closed' AND total_pnl <= 0) AS losers,
                        COALESCE(SUM(total_pnl) FILTER (WHERE status = 'closed'), 0) AS realized
                    FROM mi_live_trades
                    WHERE account_mode = $1  -- the book
                      {scope_sql}
                """, book, *scope_args)
                # Per-ticker closed-attempt history — feeds the open-row "prior
                # P&L" suffix (closed rows no longer show attempts, #696). Bounded
                # query over the open tickers.
                relevant_tickers = list({r["ticker"] for r in open_rows})
                ticker_history: dict[str, dict] = {}
                if relevant_tickers:
                    hist_rows = await conn.fetch(f"""
                        SELECT ticker,
                               COALESCE(SUM(entry_attempt), 0)::int AS attempts,
                               COALESCE(SUM(total_pnl), 0) AS realized
                        FROM mi_live_trades
                        WHERE status = 'closed' AND ticker = ANY($1)
                          AND account_mode = $2  -- the book
                          {_scope_clause(3)}
                        GROUP BY ticker
                    """, relevant_tickers, book, *scope_args)
                    ticker_history = {h["ticker"]: dict(h) for h in hist_rows}

            # #706: every open position is read from the LIVE account (this page is the real-money
            # book, #447) and divided by that account's equity — ONE account read per render, fresh
            # and never cached (the no-arg form resolves to the legacy global mode = paper). A failed
            # read -> None -> that position's % prints "—", never a number off a guessed denominator.
            _items, _equity_by_mode = await read_open_position_stats(
                [dict(r) for r in open_rows],
                get_position=alpaca.get_position, get_account=alpaca.get_account, default_mode=book,
            )
            equity = _equity_by_mode.get(book)

            enriched = []
            unreal_total = 0.0
            for r, _it in zip(open_rows, _items):
                d = dict(r)
                pos = _it["pos"]
                if pos:
                    d["current_price"] = pos.get("current_price")
                    d["unrealized_pnl"] = pos.get("unrealized_pl") or 0
                    d["market_value"] = pos.get("market_value") or 0
                else:
                    d["current_price"] = None
                    d["unrealized_pnl"] = 0
                    d["market_value"] = 0
                # The broker's own side / market value / price (via the shared reader). A position the
                # broker did not return has none of them, so its stats are "—" (not 0%).
                d["stats"] = _it["stats"]
                unreal_total += float(d["unrealized_pnl"] or 0)
                enriched.append(d)

            lines: list[str] = []
            if book == "paper":
                lines.append(f"📊 *Positions — {date_str}* · 📄 PAPER — not real money")   # the paper chat's book; never the LIVE badge
            else:
                lines.append(f"📊 *Positions — {date_str}* · 💰 LIVE (real money)")  # the live badge every page uses (mode_prefix), not a P&L colour

            if enriched:
                lines.append("")
                _eq_str = f"${equity:,.0f}" if equity is not None else "—"
                lines.append(f"*Open ({len(enriched)})* · unreal ${unreal_total:+,.0f} · equity {_eq_str}")
                for p in enriched:
                    ticker = p["ticker"]
                    entry = p.get("entry_price")
                    current = p.get("current_price")
                    stop = p.get("stop_price")
                    shares = p.get("remaining_shares") or 0
                    hold = p.get("hold_days") or 0
                    unreal = float(p.get("unrealized_pnl") or 0)
                    mkt_val = float(p.get("market_value") or 0)
                    realized = float(p.get("total_pnl") or 0)
                    pnl_emoji = "🟢" if unreal > 0 else "🔴" if unreal < 0 else "⚪"
                    flags = []
                    if p.get("partial_taken"):
                        flags.append("partial")
                    if p.get("breakeven_active"):
                        flags.append("BE")
                    # NAKED indicator — stop_order_id IS NULL with live shares means
                    # update_stop / partial-exit / sync_positions cleared it after a
                    # placement failure and the next sync_positions hasn't remediated
                    # yet. Surface so the operator can sanity-check the broker side.
                    if p.get("stop_order_id") is None and shares > 0:
                        flags.append("⚠️ NAKED")
                    flag_str = f" ({', '.join(flags)})" if flags else ""

                    entry_str = f"${entry:.2f}" if entry else "?"
                    current_str = f"${current:.2f}" if current else "?"
                    pct_str = ""
                    if entry and current:
                        pct = (current - entry) / entry * 100
                        pct_str = f" ({pct:+.1f}%)"
                    # #706: size as % of equity + the stop's % from here (two plain lines).
                    size_stop = "\n".join(fmt_size_stop_lines(
                        shares=shares, market_value=mkt_val, stop_price=stop, stats=p["stats"],
                    ))

                    hist = ticker_history.get(ticker)
                    prior_bits: list[str] = []
                    # Day 1 re-entry pattern: prior-attempt stop-outs live in
                    # this row's `exits` JSONB (same trade_id), not as separate
                    # closed rows. Sum stop_hit exits — those belong to closed
                    # prior attempts since the current attempt is still open.
                    in_row_exits = parse_exits(p.get("exits"))
                    in_row_prior_pnl = sum(
                        float(e.get("pnl") or 0)
                        for e in in_row_exits
                        if (e.get("reason") or "").lower() == "stop_hit"
                    )
                    in_row_prior_n = sum(
                        1 for e in in_row_exits
                        if (e.get("reason") or "").lower() == "stop_hit"
                    )
                    if in_row_prior_n:
                        prior_bits.append(
                            f"in-trade {in_row_prior_n} prior "
                            f"${in_row_prior_pnl:+,.0f}"
                        )
                    if hist and hist["attempts"]:
                        prior_bits.append(
                            f"prior {hist['attempts']} closed "
                            f"${float(hist['realized']):+,.0f}"
                        )
                    prior_str = (" · " + " · ".join(prior_bits)) if prior_bits else ""
                    lines.append(
                        f"  {pnl_emoji} *{ticker}* · {hold}d{flag_str}\n"
                        f"      Entry {entry_str} → Now {current_str}{pct_str}\n"
                        f"{size_stop}\n"
                        f"      Unreal ${unreal:+,.0f}"
                        + (f" · Real ${realized:+,.0f}" if realized else "")
                        + prior_str
                    )
            else:
                lines.append("")
                lines.append("_No paper positions._" if book == "paper" else "_No open positions._")

            if pending_rows:
                lines.append("")
                lines.append(f"*Pending Entry ({len(pending_rows)})*")
                for pr in pending_rows:
                    shares = pr.get("entry_shares") or 0
                    buy_at = pr.get("orb_high")
                    # stop_price FIRST: since the 2026-08-16 2R-stop change the
                    # placed stop is entry − 2R, NOT the ORB low — orb_low is
                    # only a fallback for legacy rows missing stop_price.
                    stop_at = pr.get("stop_price") or pr.get("orb_low")
                    buy_str = f"${buy_at:.2f}" if buy_at else "?"
                    stop_str = f"${stop_at:.2f}" if stop_at else "?"
                    state_icon = "⏳" if pr["status"] == "order_placed" else "📝"
                    state_label = "order placed" if pr["status"] == "order_placed" else "awaiting confirm"
                    lines.append(
                        f"  {state_icon} *{pr['ticker']}* · {state_label}\n"
                        f"      Buy stop {buy_str} · Stop {stop_str} · {shares:.0f} sh"
                    )

            if closed_rows:
                lines.append("")
                lines.append(f"*Last {len(closed_rows)} Closed*")
                for r in closed_rows:
                    lines += fmt_closed_line(dict(r))

            winners = stats["winners"] or 0
            losers = stats["losers"] or 0
            realized = float(stats["realized"] or 0)
            closed_count = winners + losers
            if closed_count > 0:
                win_rate = winners / closed_count * 100
                lines.append("")
                lines.append("*Totals*")
                lines.append(
                    f"  W/L {winners}/{losers} ({win_rate:.0f}%) · Realized ${realized:+,.0f}"
                )

            return "\n".join(lines)

        if view == "summary":
            if scope_tok is not None:
                # LEVEL 2: one strategy's (or the retired group's) page — its stat line under the title
                body = await _build_summary()
                head, _, rest = body.partition("\n")
                return self._ok(request, result=head + "\n" + tbs.scope_header(scope_bs, scope_tok) + "\n"
                                + await _version_lines(scope_tok) + rest)
            bs = await _book_strategies()
            sole = tbs.single_strategy_sig(bs)
            if (bs["active"] or bs["retired"]) and sole is None:
                # LEVEL 1: several strategies (or any retired one) in this book -> the by-strategy board
                return self._ok(request, result=tbs.render_level1(bs, book, date_str))
            body = await _build_summary()
            if sole is not None:
                # SKIP RULE: one active strategy, none retired -> the page it always was, plus its stat line
                head, _, rest = body.partition("\n")
                body = head + "\n" + tbs.scope_header(bs, sole) + "\n" + await _version_lines(sole) + rest
            return self._ok(request, result=body)

        # Retained for backwards compat — callback no longer surfaces this button,
        # but the route remains so older pinned messages still work.
        if view == "live":
            return self._ok(request, result=await _build_summary())

        if view == "paper":
            async with pool.acquire() as conn:
                rows = await conn.fetch("""
                    SELECT ticker, alert_date, last_entry_price, status, total_pnl, catalyst_quality
                    FROM mi_paper_trades
                    WHERE status != 'skipped'
                    ORDER BY alert_date DESC LIMIT 15
                """)
            if not rows:
                return self._ok(request, result="No paper trades recorded yet.")
            lines = [
                "📋 *Paper Trades* (legacy EOD sim — not updating; live trading is on Alpaca)",
                "",
            ]
            for r in rows:
                pnl_str = f"  P&L ${r['total_pnl']:+,.0f}" if r['status'] == 'closed' and r['total_pnl'] else ""
                lines.append(
                    f"  {r['alert_date']}  *{r['ticker']}*  {r['status']}{pnl_str}"
                )
            return self._ok(request, result="\n".join(lines))

        if view == "skipped":
            async with pool.acquire() as conn:
                rows = await conn.fetch(f"""
                    SELECT ticker, alert_date, ep_score, ep_score_scale, gap_pct, catalyst_quality,
                           status, skip_reason, orb_high, orb_low, atr_14
                    FROM mi_live_trades
                    WHERE status IN ('skipped', 'cancelled', 'order_failed')
                      AND account_mode = $1   -- the book (#447 live unless the paper chat asked)
                      {scope_sql}
                    ORDER BY alert_date DESC, ticker
                    LIMIT 15
                """, book, *scope_args)
            if not rows:
                return self._ok(request, result=("📄 PAPER — no skipped trades recorded." if book == "paper" else "No skipped trades recorded.")
                                + (f" ({tbs_scope_label})" if scope_tok is not None else ""))
            from agents.market_intelligence.broker.skip_reasons import humanize
            lines = [f"⊘ *Skipped Trades* (last {len(rows)})" + (f" · {PAPER_BOOK_BADGE}" if book == "paper" else "")
                     + (f" · {tbs_scope_label}" if scope_tok is not None else "")]
            for r in rows:
                d_str = r["alert_date"].strftime("%b %d")
                gap = f" gap={r['gap_pct']:.1f}%" if r['gap_pct'] else ""
                score = (f" score={score_with_marks(r)}"
                         if r['ep_score'] else "")
                reason = humanize(r['skip_reason']) or "unknown"
                orb_hint = ""
                if r['orb_high'] and r['orb_low']:
                    orb_hint = f"  ORB H=${r['orb_high']:.2f} L=${r['orb_low']:.2f}"
                lines.append(f"\n*{r['ticker']}* {d_str}{gap}{score}")
                lines.append(f"  {reason}{orb_hint}")
            return self._ok(request, result="\n".join(lines))

        if view == "closed":
            # Show the last 20 closed trades — simpler than splitting today vs older,
            # and sidesteps any UTC/ET date-compare edge cases.
            async with pool.acquire() as conn:
                rows = await conn.fetch(f"""
                    SELECT ticker, entry_price, total_pnl, hold_days,
                           exits, ep_score, ep_score_scale, alert_date, closed_at,
                           hard_stop, orb_low, entry_shares  -- #696: the R frame
                    FROM mi_live_trades
                    WHERE status = 'closed'
                      AND account_mode = $1   -- the book (#447 live unless the paper chat asked)
                      {scope_sql}
                    ORDER BY closed_at DESC NULLS LAST
                    LIMIT 20
                """, book, *scope_args)
            if not rows:
                return self._ok(request, result=("📄 PAPER — no closed trades recorded yet." if book == "paper" else "No closed trades recorded yet.")
                                + (f" ({tbs_scope_label})" if scope_tok is not None else ""))

            net = sum(float(r["total_pnl"] or 0) for r in rows)
            wins = sum(1 for r in rows if float(r["total_pnl"] or 0) > 0)
            losses = len(rows) - wins
            lines = [
                f"📊 *Closed Trades* (last {len(rows)})" + (f" · {PAPER_BOOK_BADGE}" if book == "paper" else "")
                + (f" · {tbs_scope_label}" if scope_tok is not None else ""),
                f"  W/L {wins}/{losses} · net ${net:+,.0f}",
                "",
            ]
            for r in rows:
                lines += fmt_closed_line(dict(r))

            return self._ok(request, result="\n".join(lines))

        # `/trades FIGS` — a TICKER, not a view (operator 2026-08-08: *"this should belong to
        # /trades FIGS"*). It used to answer "Unknown view: figs", and the only way to reach the
        # per-ticker trade timeline was the undiscoverable phrase "FIGS trade" — which for him
        # routed to fundamentals instead. The obvious thing to type now does the obvious thing.
        # Checked LAST so it can never shadow a real view name.
        if view.isalpha() and 2 <= len(view) <= 5:
            if book == "paper":
                return await self._handle_trades_query(request, ticker=view.upper(), book="paper")
            return await self._handle_trades_query(request, ticker=view.upper())

        return self._ok(request, result=f"Unknown view: {view}")

    async def _handle_general(self, request: AgentRequest) -> AgentResponse:
        import re as _re
        from agents.market_intelligence.fundamentals import get_fundamentals, format_fundamentals

        today_str = et_today().strftime("%Y-%m-%d")
        regime = await get_current_regime()
        ep_alerts = await get_today_ep_alerts(today_str)
        rs_leaders = await get_rs_leaders(today_str, limit=10)

        _acting_bar, _ = await acting_ep_bar(regime.get("ep_threshold"))   # the bar that ACTS (#533)
        context = (
            f"Market regime: {regime.get('regime')} (EP bar: {_acting_bar})\n"
            f"EP alerts today: {len(ep_alerts)}\n"
            f"Top RS stocks: {', '.join(s['ticker'] for s in rs_leaders[:5])}\n"
        )

        # Detect tickers in the query and fetch their RS + fundamentals
        candidate_tickers = _re.findall(r'\b([A-Z]{2,5})\b', request.task.upper())
        skip = {"FOR", "SCORE", "RANK", "WHAT", "THE", "AND", "NOW", "HOW",
                "TOP", "PULL", "GET", "SHOW", "LIST", "CHECK", "FIND", "ANY",
                "GIVE", "YOUR", "ANALYSIS", "ABOUT", "TELL", "INFO"}
        candidate_tickers = [t for t in candidate_tickers if t not in skip][:3]

        if candidate_tickers:
            # Fetch RS scores and fundamentals in parallel
            rs_tasks = [score_single_ticker(t) for t in candidate_tickers]
            fund_tasks = [get_fundamentals(t) for t in candidate_tickers]
            results = await asyncio.gather(*rs_tasks, *fund_tasks, return_exceptions=True)

            n = len(candidate_tickers)
            for i, ticker in enumerate(candidate_tickers):
                rs_result = results[i]
                fund_result = results[n + i]

                context += f"\n--- {ticker} ---\n"
                if isinstance(rs_result, dict) and "error" not in rs_result:
                    context += (
                        f"RS Composite: {rs_result['rs_composite']:.0f} "
                        f"(#{rs_result['rs_rank']} of {rs_result['universe_size']})\n"
                        f"  1M: {rs_result['rs_1m']:.0f}  3M: {rs_result['rs_3m']:.0f}  6M: {rs_result['rs_6m']:.0f}\n"
                        f"  Raw returns: 1M {rs_result['raw_1m']:+.1f}%  3M {rs_result['raw_3m']:+.1f}%  6M {rs_result['raw_6m']:+.1f}%\n"
                        f"  Close: ${rs_result['close']:.2f}  |  {' '.join(rs_result.get('ma_context', []))}\n"
                    )
                elif isinstance(rs_result, dict):
                    context += f"RS: {rs_result.get('error', 'unavailable')}\n"

                if isinstance(fund_result, dict) and "error" not in fund_result:
                    context += format_fundamentals(fund_result) + "\n"

        response = await self._claude.messages.create(
            model=MARKET_AGENT_MODEL,
            max_tokens=max_tokens_for("market_agent_general"),
            system=(
                "You are a market intelligence assistant specializing in momentum/EP trading. "
                "Answer concisely using ONLY the data provided below. Format for Telegram (no markdown tables). "
                "Never invent RS scores or fundamental data — only report what is in the context. "
                "Focus on actionable intelligence, not generic advice."
            ),
            messages=[{
                "role": "user",
                "content": f"Context:\n{context}\n\nQuestion: {request.task}",
            }],
        )
        # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
        from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
        await log_anthropic_call_safe(model=MARKET_AGENT_MODEL, caller="market_agent_general",
                                       response=response)
        return self._ok(request, result=first_text(response))  # #544: never content[0]


def _rs_vs_bar_lines(rs: float, bar, regime_label: str, separation_on: bool) -> list[str]:
    """The /why "RS vs the EP bar" diagnostic lines. `bar` is the ACTING bar
    (ep_rubric.acting_ep_bar): with the #533 separation toggle ON it is the same in
    every regime, so the "for <regime> regime" wording is dropped (it would imply a
    per-regime bar that does not act). Toggle OFF keeps the per-regime wording."""
    out = [f"{'✅' if rs >= bar else '⚠️'} RS: {rs:.0f}  |  Regime: {regime_label} (EP bar: {bar}+)"]
    if rs < bar:
        bar_for = f"{bar} EP bar" if separation_on else f"{bar} threshold for {regime_label} regime"
        out.append(f"   → RS {rs:.0f} is below the {bar_for}. Score could still reach the bar with a strong catalyst and big gap, but it's harder.")
    return out


async def _build_hud_text() -> str:
    """Standalone HUD text builder — returns a plain str. Shared by _handle_hud and _hud_refresh_job."""
    import asyncio as _aio
    from agents.market_intelligence.db import (
        get_active_themes,
        get_today_9m_ep_alerts,
        get_all_9m_sugar_babies,
    )
    from agents.market_intelligence.collector import et_today, prev_trading_days, last_trading_day
    from agents.market_intelligence.scheduler import get_scheduler_status

    today = et_today()
    query_date = last_trading_day(today)
    query_str = query_date.isoformat()
    yesterday = prev_trading_days(1, from_date=query_date)[0]

    regime, ep_alerts, ninem_alerts, sugar_babies, themes, clusters = await _aio.gather(
        get_latest_regime(),
        get_today_ep_alerts(query_str),
        get_today_9m_ep_alerts(query_str),
        get_all_9m_sugar_babies(yesterday),
        get_active_themes(),
        get_correlation_clusters(query_str),
        return_exceptions=True,
    )

    r = regime if isinstance(regime, dict) else {}
    regime_name = r.get("regime", "Unknown")
    qqq_ok = r.get("qqq_ema_bullish")
    qqq_icon = "✅" if qqq_ok else ("❌" if qqq_ok is False else "❓")
    ep_bar, _ = await acting_ep_bar(r.get("ep_threshold", "?"))   # the bar that ACTS (#533)
    regime_date = r.get("regime_date")
    data_age = f" · data {regime_date}" if regime_date else ""
    regime_line = f"📈 Regime: *{regime_name}* | QQQ {qqq_icon} | EP bar: {ep_bar}{data_age}"

    if isinstance(ep_alerts, list):
        high_ct = sum(1 for a in ep_alerts if a.get("score_tier") == "HIGH")
        mod_ct  = sum(1 for a in ep_alerts if a.get("score_tier") == "MODERATE")
        ep_line = f"🎯 MAGNA53: *{high_ct} HIGH* · {mod_ct} MODERATE"
    else:
        ep_line = "🎯 MAGNA53: unavailable"

    ninem_today = len(ninem_alerts) if isinstance(ninem_alerts, list) else "?"
    ninem_d2    = len(sugar_babies)  if isinstance(sugar_babies, list)  else "?"
    ninem_line  = f"🏦 9M EP: {ninem_today} intraday · {ninem_d2} Day 2 pending"

    if isinstance(themes, list):
        active_ct = len(themes)
        accel_ct  = sum(1 for t in themes if t.get("stage") == "Accelerating")
        fading_ct = sum(1 for t in themes if t.get("stage") == "Fading")
        theme_line = f"🗂 Themes: {active_ct} active ({accel_ct} accelerating · {fading_ct} fading)"
    else:
        theme_line = "🗂 Themes: unavailable"

    cluster_ct = len(clusters) if isinstance(clusters, list) else "?"
    cluster_line = f"📊 Clusters: {cluster_ct} today"

    sched = get_scheduler_status()
    health_line = "⚙️ System: scheduler running" if sched.get("scheduler_running") else "⚠️ System: scheduler NOT running"

    sep = "━━━━━━━━━━━━━━━━━━━━━"
    now_et = today.strftime("%a %b %-d")
    if query_date != today:
        header = f"📡 *Apollo HUD* — {now_et} · data {query_date.strftime('%a %b %-d')}"
    else:
        header = f"📡 *Apollo HUD* — {now_et}"
    return "\n".join([
        header,
        sep,
        regime_line,
        sep,
        ep_line,
        ninem_line,
        theme_line,
        cluster_line,
        sep,
        health_line,
    ])


# FastAPI app entry point
_agent = MarketIntelligenceAgent()
app = _agent.app


def _bootstrap_alpaca_credentials() -> tuple[str, bool]:
    """Resolve Alpaca credentials at boot for dual-account architecture (#66).

    Runs BEFORE any alpaca_client import so downstream modules consume only
    the new ALPACA_PAPER_*/ALPACA_LIVE_* env var names. Returns
    (status, fallback_used) where status ∈ {'dual_ready', 'paper_only',
    'fallback_paper'} and fallback_used flags whether the deprecated
    ALPACA_API_KEY/SECRET path was used.

    Three modes:
      ENABLE_LIVE_MODE=true (production default):
        - Hard-require ALPACA_PAPER_API_KEY/SECRET AND ALPACA_LIVE_API_KEY/SECRET.
        - Boot-blocks if either pair is missing.
      ENABLE_LIVE_MODE=false (dev / single-account):
        - Only ALPACA_PAPER_* required.
        - If ALPACA_PAPER_* missing AND legacy ALPACA_API_KEY/SECRET present,
          remap legacy to paper. Warning + audit event emitted post-init.
    """
    import os as _os
    from agents.market_intelligence.constants import ENABLE_LIVE_MODE as _ENABLE_LIVE

    fallback_used = False
    if _ENABLE_LIVE:
        for var in ("ALPACA_PAPER_API_KEY", "ALPACA_PAPER_SECRET_KEY",
                    "ALPACA_LIVE_API_KEY", "ALPACA_LIVE_SECRET_KEY"):
            if var not in _os.environ:
                raise RuntimeError(
                    f"Boot Blocked: ENABLE_LIVE_MODE=true requires {var}. "
                    f"Set ALPACA_PAPER_* and ALPACA_LIVE_* env var pairs, OR "
                    f"set ENABLE_LIVE_MODE=false to opt into single-account "
                    f"dev mode (paper-only)."
                )
        return "dual_ready", False

    # Dev / rollback path: paper-only required
    if "ALPACA_PAPER_API_KEY" not in _os.environ:
        if "ALPACA_API_KEY" in _os.environ:
            # Legacy fallback: map deprecated ALPACA_API_KEY → ALPACA_PAPER_*.
            # Boot-only remap; rest of codebase consumes new names.
            _os.environ["ALPACA_PAPER_API_KEY"] = _os.environ["ALPACA_API_KEY"]
            _os.environ["ALPACA_PAPER_SECRET_KEY"] = _os.environ.get(
                "ALPACA_SECRET_KEY", ""
            )
            fallback_used = True
        else:
            raise RuntimeError(
                "Boot Blocked: ENABLE_LIVE_MODE=false requires ALPACA_PAPER_API_KEY "
                "(or legacy ALPACA_API_KEY for one-cycle rollback fallback)."
            )
    return ("fallback_paper" if fallback_used else "paper_only"), fallback_used


@app.on_event("startup")
async def startup():
    import os
    from logging.handlers import RotatingFileHandler

    # Fail LOUD on an incoherent service-role/execution-mode combo BEFORE any
    # other boot work (#256 W2). A misread SERVICE_ROLE must never fall back to
    # 'combined' (= double execution). Default combined/inprocess always passes.
    from agents.market_intelligence.constants import (
        SERVICE_ROLE as _SVC_ROLE, EXECUTION_MODE as _EXEC_MODE,
        assert_service_role_coherent, runs_execution_jobs,
    )
    assert_service_role_coherent()

    # Resolve Alpaca credentials BEFORE any alpaca_client import.
    # Raises RuntimeError on missing/misconfigured env vars (boot-blocks the
    # container start, surfaces in docker logs immediately).
    # Alpaca credentials are EXECUTION-owned (#256 W2): only a process that runs
    # broker jobs needs them. An intelligence-role container boots WITHOUT Alpaca
    # creds (the "creds live only in apollo-execution" security property) — its
    # broker calls route over HTTP to the execution service.
    if runs_execution_jobs():
        _alpaca_creds_status, _alpaca_creds_fallback = _bootstrap_alpaca_credentials()
    else:
        _alpaca_creds_status, _alpaca_creds_fallback = "intelligence_no_creds", False

    _fmt = logging.Formatter(
        "%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    # Log the booted role AFTER basicConfig so it lands in the configured
    # handler (the assertion above already ran fail-loud, pre-logging).
    logging.getLogger(__name__).info(
        f"Service role: SERVICE_ROLE={_SVC_ROLE} EXECUTION_MODE={_EXEC_MODE} "
        f"(execution_jobs={runs_execution_jobs()})"
    )
    if _alpaca_creds_fallback:
        logging.getLogger(__name__).warning(
            "LEGACY_CREDS_FALLBACK: deprecated ALPACA_API_KEY/SECRET_KEY remapped "
            "to ALPACA_PAPER_*. Migrate to ALPACA_PAPER_API_KEY/SECRET_KEY env "
            "vars within one deploy cycle (see docs/setups/safeguards.md)."
        )
    else:
        logging.getLogger(__name__).info(
            f"Alpaca credentials resolved: status={_alpaca_creds_status}"
        )
    # Persist logs to host-mounted volume so rebuilds don't lose history
    log_dir = "/app/logs"
    try:
        os.makedirs(log_dir, exist_ok=True)
        _fh = RotatingFileHandler(
            f"{log_dir}/market-agent.log",
            maxBytes=50 * 1024 * 1024,   # 50 MB per file
            backupCount=10,               # 500 MB total, ~weeks of history
        )
        _fh.setFormatter(_fmt)
        logging.getLogger().addHandler(_fh)
        logging.getLogger(__name__).info(f"File logging started: {log_dir}/market-agent.log")
    except Exception as _e:
        logging.getLogger(__name__).warning(f"Could not start file logging: {_e}")
    await initialize_schema()
    # Audit-log Alpaca credential resolution outcome (post-DB-init so
    # log_audit_event has a pool to write to).
    try:
        from agents.market_intelligence.db import log_audit_event
        await log_audit_event(
            event_type="dual_account_creds_resolved",
            summary=f"Alpaca creds status={_alpaca_creds_status}",
            detail=(
                "Legacy ALPACA_API_KEY/SECRET fallback used — migrate to "
                "ALPACA_PAPER_API_KEY/SECRET_KEY within one deploy cycle"
                if _alpaca_creds_fallback
                else f"Mode resolution: {_alpaca_creds_status}"
            ),
        )
        if _alpaca_creds_fallback:
            await log_audit_event(
                event_type="legacy_alpaca_creds_fallback",
                summary="ALPACA_API_KEY remapped to ALPACA_PAPER_*",
                detail="One-deploy-cycle rollback safety net — remove after dual-mode is verified stable",
            )
    except Exception as e:
        logger.warning(f"Failed to audit-log alpaca creds status: {e}")
    # Boot smoke test: instantiate per-mode TradingClients, verify each can
    # talk to its Alpaca account. Surfaces credential rot or live-account
    # not-yet-funded scenarios at boot, not on first trade. EXECUTION-only
    # (#256 W2): an intelligence container has no creds/clients to verify.
    if runs_execution_jobs():
        try:
            from agents.market_intelligence.execution_client import verify_accounts
            from agents.market_intelligence.db import log_audit_event
            verify_result = await verify_accounts()
            ok_modes = [m for m, r in verify_result.items() if r.get("ok")]
            bad_modes = [m for m, r in verify_result.items() if not r.get("ok")]
            if bad_modes:
                await log_audit_event(
                    event_type="dual_account_boot_failed",
                    summary=f"Alpaca client init failed for modes: {bad_modes}",
                    detail=str(verify_result),
                )
                logger.error(f"DUAL_ACCOUNT_BOOT_FAILED: {verify_result}")
            else:
                equities = {m: r.get("equity") for m, r in verify_result.items()}
                await log_audit_event(
                    event_type="dual_account_boot_verified",
                    summary=f"Alpaca clients verified for modes={ok_modes}",
                    detail=f"Equities by mode: {equities}",
                )
                logger.info(f"Dual-account boot verified: {equities}")
        except Exception as e:
            logger.warning(f"Failed to verify dual-account clients at boot: {e}")

    # Strategy / mode consistency check — prevents the 2026-05-13 incident
    # where magna53 + 9m_day2 seeded as phase='live' (legacy default) but
    # ENABLE_LIVE_MODE=false meant ALPACA_LIVE_API_KEY was never set →
    # KeyError on every entry attempt. Hard-block boot if any enabled
    # strategy's phase requires a TradingClient whose credentials are
    # missing. Auto-downgrade is tempting but silent — fail loud instead.
    try:
        from agents.market_intelligence.constants import ENABLE_LIVE_MODE as _ENABLE_LIVE
        from agents.market_intelligence.db import get_pool
        pool = await get_pool()
        async with pool.acquire() as conn:
            mismatched = await conn.fetch("""
                SELECT strategy_id, phase, live_real_enabled
                FROM mi_strategies
                WHERE enabled = TRUE AND phase = 'live'  -- mode-ok: the creds boot-gate is ABOUT the live phase itself
            """)
        # EXECUTION-concern (#256 W2): the missing-live-creds risk applies only
        # to a process that actually places orders. An intelligence container
        # has no Alpaca creds by design and must not boot-block on this.
        if mismatched and not _ENABLE_LIVE and runs_execution_jobs():
            ids = ", ".join(r["strategy_id"] for r in mismatched)
            msg = (
                f"BOOT BLOCKED: strategies at phase='live' with ENABLE_LIVE_MODE=false: "  # mode-ok: prose in an error message, not a filter
                f"[{ids}]. The dual-account architecture routes phase='live' through "  # mode-ok: prose in an error message, not a filter
                f"the LIVE Alpaca client, but ALPACA_LIVE_API_KEY is not set under "
                f"ENABLE_LIVE_MODE=false. Fix: either set ENABLE_LIVE_MODE=true + "
                f"provide ALPACA_LIVE_API_KEY/SECRET_KEY, OR downgrade these "
                f"strategies via: UPDATE mi_strategies SET phase='paper' "  # mode-ok: suggested operator SQL in an error message, not a filter
                f"WHERE strategy_id IN ({ids})"
            )
            await log_audit_event(
                event_type="strategy_phase_mode_mismatch",
                summary=msg[:200],
                detail=msg,
            )
            logger.error(msg)
            raise RuntimeError(msg)
    except RuntimeError:
        raise
    except Exception as e:
        logger.warning(f"Strategy phase consistency check failed (non-fatal): {e}")

    # Load description overrides from DB into in-memory TICKER_DESC
    try:
        from agents.market_intelligence.universe import apply_overrides
        overrides = await get_ticker_overrides()
        if overrides:
            apply_overrides(overrides)
            logger.info(f"Loaded {len(overrides)} ticker description override(s)")
    except Exception as e:
        logger.warning(f"Failed to load ticker overrides: {e}")
    start_scheduler()
    asyncio.create_task(check_missed_jobs())  # Run in background — data pull can take 30+ min
    # Start WebSocket streams — EXECUTION-OWNED (#256 W2). Trade/bar streams run
    # in EXACTLY ONE service; two consumers = duplicate fill mutations (cutover
    # risk #1). combined/execution start them; intelligence skips them entirely.
    if runs_execution_jobs():
        from agents.market_intelligence.broker.trade_stream import start_trade_stream  # exec-boundary-ok: moves-with-job (W2 boot wiring)
        from agents.market_intelligence.broker.bar_stream import start_bar_stream  # exec-boundary-ok: moves-with-job (W2 boot wiring)
        asyncio.create_task(start_trade_stream())   # fill/stop detection
        asyncio.create_task(start_bar_stream())     # real-time first-bar ORB entry
    else:
        logger.info("SERVICE_ROLE=intelligence — trade/bar streams NOT started "
                    "(execution service owns them)")
    logger.info("Market Intelligence Agent ready on port 8006")
    asyncio.create_task(_report_boot())


# A restart loop: this many boots of one service inside an hour (alert noise row 7). The container
# watchdog only pages a service that stays down across two 5-minute checks, so a service that boots,
# reports healthy and dies again is invisible to it; the old boot ping was the only sign.
_CRASH_LOOP_BOOTS = 3


async def _report_boot() -> None:
    """Record this boot; page once an hour while the service keeps restarting. A deploy is silent.
    A boot that cannot be counted is announced, as every boot was before."""
    from agents.market_intelligence.constants import SERVICE_ROLE
    key = f"{SERVICE_ROLE} boot"
    try:
        if not await log_audit_event("service_boot", key):
            raise RuntimeError("boot row not written")
        pool = await get_pool()
        async with pool.acquire() as conn:
            sql = ("SELECT COUNT(*) FROM mi_audit_log WHERE event_type = $1 AND summary = $2 "
                   "AND created_at > NOW() - INTERVAL '1 hour'")
            boots = await conn.fetchval(sql, "service_boot", key)
            paged = await conn.fetchval(sql, "crash_loop_paged", key)
    except Exception as e:
        logger.warning(f"boot report: restart count unreadable: {e}")
        await send_telegram_message(f"🔄 Market agent online ({SERVICE_ROLE}; restart count unreadable)")
        return
    if boots >= _CRASH_LOOP_BOOTS and not paged:
        if await send_telegram_message(
                f"🚨 The {SERVICE_ROLE} service restarted {boots} times in the last hour. "
                "If that was not deploys, it is crashing."):
            await log_audit_event("crash_loop_paged", key)


@app.on_event("shutdown")
async def shutdown():
    from agents.market_intelligence.constants import runs_execution_jobs
    if runs_execution_jobs():
        from agents.market_intelligence.broker.trade_stream import stop_trade_stream  # exec-boundary-ok: moves-with-job (W2 boot wiring)
        from agents.market_intelligence.broker.bar_stream import stop_bar_stream  # exec-boundary-ok: moves-with-job (W2 boot wiring)
        await stop_trade_stream()
        await stop_bar_stream()
    from agents.market_intelligence.execution_client import aclose_execution_client  # F10: shared HTTP client cleanup
    await aclose_execution_client()
    stop_scheduler()
