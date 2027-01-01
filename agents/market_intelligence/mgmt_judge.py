"""P3 Management Judge (ADR 0014) — SHADOW, telemetry-only LLM second-opinion on the EXIT /
position-management decision.

Mirrors the grade-judge (ep_grade_judge): one Opus call per open position, a BOUNDED enum verdict
via a forced tool, fail-open (None on any error/timeout → caller writes nothing / audit-only). It
NEVER submits, cancels, or modifies an order — the mechanical exit system (stop trail, partials,
time-stop) stays the sole authority; P3 only observes and opines, accruing the agree/disagree-with-
mechanical evidence the real (load-bearing) P3 will need. Graduation = post-launch, own evidence +
CHANGE_PROCESS + sign-off.

R-math note (ADR 0014 / advisor 2026-06-17): the R denominator is the ORIGINAL entry risk
`entry − orb_low`, NEVER the trailed `stop_price` (which can sit ABOVE entry once profit is locked →
a negative denominator → garbage R that won't throw). R is None when orb_low is absent or >= entry.
"""
from agents.market_intelligence.ep_rubric import model_prompt_score
import asyncio
import logging
from typing import Optional

from agents.market_intelligence.judge_transport import invoke_forced_tool
from shared.llm_models import JUDGE_MODEL as MODEL
from shared.output_ceilings import max_tokens_for

logger = logging.getLogger(__name__)

# The bounded management-verdict vocabulary (ADR 0014). An out-of-enum answer → fail-open (None).
VERDICTS = ("HOLD", "PARTIAL_TAKE", "TRAIL_TIGHTEN", "FORCE_EXIT")

_MGMT_TOOL = {
    "name": "manage_position",
    "description": "Give a single position-management verdict over the open position's full context.",
    "input_schema": {
        "type": "object",
        "properties": {
            "verdict": {"type": "string", "enum": list(VERDICTS)},
            "rationale": {"type": "string"},
            "confidence": {"type": "number"},
        },
        "required": ["verdict", "rationale"],
    },
}


def compute_position_metrics(position: dict, current_price: Optional[float]) -> dict:
    """Pure, testable. Returns {pct_from_entry, r_multiple, stop_above_entry, trailed_stop, orb_low}.

    r_multiple uses the ORIGINAL ORB-entry risk (entry − orb_low) — NOT the trailed stop_price.
    None when current_price/entry missing, or when orb_low is absent or >= entry (no valid initial
    risk reference; e.g. 9M Day-2 stops on the prior-day low — reconciled in part 2)."""
    def _f(v):
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    entry = _f(position.get("entry_price"))
    orb_low = _f(position.get("orb_low"))
    stop = _f(position.get("stop_price"))
    px = _f(current_price)

    pct = ((px - entry) / entry) if (px is not None and entry not in (None, 0)) else None
    r = None
    if px is not None and entry is not None and orb_low is not None and orb_low < entry:
        r = (px - entry) / (entry - orb_low)
    return {
        "pct_from_entry": round(pct, 4) if pct is not None else None,
        "r_multiple": round(r, 2) if r is not None else None,
        "stop_above_entry": (stop is not None and entry is not None and stop > entry),
        "trailed_stop": stop,
        "orb_low": orb_low,
    }


def assemble_mgmt_inputs(position: dict, current_price: Optional[float],
                         thesis: Optional[dict] = None) -> dict:
    """Pack one open position's signals into the management-judge payload. `thesis` = the original
    entry grade from mi_ep_alerts (catalyst, judge tier, ep_score) — None if not found."""
    m = compute_position_metrics(position, current_price)
    thesis = thesis or {}
    return {
        "ticker": position.get("ticker"),
        "hold_days": position.get("hold_days"),
        "current_price": float(current_price) if current_price is not None else None,
        "entry_price": position.get("entry_price"),
        "remaining_shares": position.get("remaining_shares"),
        "account_mode": position.get("account_mode"),
        **m,
        # mechanical posture — DESCRIPTIVE (agreement assessed at operator label time, not here)
        "partial_taken": bool(position.get("partial_taken")),
        # (time_stop_eligible deferred to part 2 — needs hold_days + peak excursion per #91; a
        #  hold_days-only proxy would falsely flag long WINNERS like FPS, so omit until computed)
        # original entry thesis
        "catalyst": (thesis.get("catalyst") or "")[:800],
        "entry_grade_tier": thesis.get("score_tier"),
        # ⚠ MODEL INPUT (design §9.3, his 11-22 ruling): the prompt keeps printing the
        # OLD-SCALE number (1.25 x internal + 15) whatever scale the row is stored on, so
        # this shadow judge's verdict series does not shift for a reason unrelated to the
        # position. tests/test_ep_score_0_100_invariant.py pins the prompt byte-identical.
        "ep_score": model_prompt_score(thesis) or model_prompt_score(position),
        "catalyst_quality": thesis.get("catalyst_quality") or position.get("catalyst_quality"),
    }


def _b(v):
    return "yes" if v else "no"


def _build_mgmt_prompt(p: dict) -> str:
    r = p.get("r_multiple")
    pct = p.get("pct_from_entry")
    return f"""You are a disciplined momentum/EP swing trader managing an OPEN position at end of day.
Give ONE management verdict from: HOLD, PARTIAL_TAKE, TRAIL_TIGHTEN, FORCE_EXIT.

This is a SHADOW second opinion — it does NOT execute. Judge whether the position should be held,
de-risked, tightened, or exited, weighing: is the original thesis still intact, where is price
relative to entry and to the original risk, how long it has been held, and whether profit is already
protected by a stop above entry.

--- POSITION ---
Ticker: {p.get('ticker')}  |  held {p.get('hold_days')} day(s)  |  shares: {p.get('remaining_shares')}
Entry: {p.get('entry_price')}  |  Current: {p.get('current_price')}
Move from entry: {f'{pct * 100:+.1f}%' if pct is not None else 'n/a'}  |  R (vs original entry risk): {r if r is not None else 'n/a'}
Original entry stop (ORB low): {p.get('orb_low')}  |  Current trailed stop: {p.get('trailed_stop')}  |  Stop above entry (profit locked): {_b(p.get('stop_above_entry'))}
Partial already taken: {_b(p.get('partial_taken'))}

--- ORIGINAL ENTRY THESIS ---
Entry grade tier: {p.get('entry_grade_tier') or 'n/a'}  |  EP score: {p.get('ep_score')}  |  catalyst quality: {p.get('catalyst_quality')}
Catalyst: {p.get('catalyst') or 'n/a'}

Return the verdict + a rationale.

RATIONALE FORMAT — this lands in a Telegram digest the operator scans, not reads:
- **25 words MAX.** Longer gets clipped mid-thought and reads as a wall of prose.
- **Lead with the decisive factor**, not with context. "Stop still at breakeven at +3.8R" — not
  "Thesis is fully intact and the position is up after two days, but...".
- **State the ACTION.** The verdict is the header; the rationale says what to do about it.
- No restating the numbers already in the header (pct, R, hold days) — the operator can see them.
- No hedging clauses. One fact, one action."""


def _normalize_mgmt_verdict(raw: dict) -> Optional[dict]:
    """Validate the tool output: verdict in the bounded enum + a rationale. None → fail-open."""
    if not isinstance(raw, dict):
        return None
    verdict = raw.get("verdict")
    if verdict not in VERDICTS:
        return None
    rationale = (raw.get("rationale") or "").strip()
    if not rationale:
        return None
    out = {"verdict": verdict, "rationale": rationale[:600]}
    conf = raw.get("confidence")
    if isinstance(conf, (int, float)):
        out["confidence"] = float(conf)
    return out


async def manage_holistic(
    client,
    payload: dict,
    *,
    semaphore: Optional[asyncio.Semaphore] = None,
    timeout: float = 25.0,
    model: str = MODEL,
) -> Optional[dict]:
    """One management-judge call. Returns the bounded verdict dict, or None on any error/timeout
    (FAIL-OPEN — the caller writes nothing / audit-only, never executes). Transport (semaphore,
    timeout, tool_use extraction, credit-exhaustion alert + fail-open) is the shared
    judge_transport.invoke_forced_tool; only the prompt/tool/normalizer are management-specific."""
    return await invoke_forced_tool(
        client, _build_mgmt_prompt(payload),
        tool=_MGMT_TOOL, tool_name="manage_position",
        normalize=_normalize_mgmt_verdict, label="management judge",
        subject=payload.get("ticker") or "",
        semaphore=semaphore, timeout=timeout, model=model,
        max_tokens=max_tokens_for("mgmt_judge"),  # registry-explicit (was transport default)
        log_caller="mgmt_judge")  # #377 cost meter


# ── Part 2 (ADR 0014): the 16:00-class daily pass over open positions ─────────

def snapshot_price(snap: Optional[dict]) -> Optional[float]:
    """Current price from a Polygon snapshot dict (ADR 0014 caveat C: a live snapshot, NEVER
    mi_daily_closes — the 16:00 pass runs before the 17:00 nightly pull populates today's close;
    a stale close gave QURE a false −8R/FORCE_EXIT in the part-1 smoke). lastTrade.p (the last
    print) → day.c/o (today so far) → min.c. None if nothing usable."""
    if not isinstance(snap, dict):
        return None
    lt = (snap.get("lastTrade") or {}).get("p")
    if lt:
        return float(lt)
    day = snap.get("day") or {}
    for k in ("c", "o"):
        if day.get(k):
            return float(day[k])
    mc = (snap.get("min") or {}).get("c")
    return float(mc) if mc else None


_VERDICT_EMOJI = {"HOLD": "🟢", "PARTIAL_TAKE": "🟡", "TRAIL_TIGHTEN": "🟡", "FORCE_EXIT": "🔴"}


def _clip(text: str, n: int = 150) -> str:
    """Collapse whitespace + clip to a SENTENCE boundary where possible, else a word boundary.

    ⚠ 2026-08-07: was n=240 and clipped only on words, which produced exactly what the operator
    flags in every report — a prose paragraph truncated mid-thought ("...the decisive action is
    raising the trail to lock in profit on this…"). Two changes: the prompt now caps the rationale
    at 25 words and demands it lead with the decisive factor, and this clips at the last SENTENCE
    end inside the budget so a trimmed line still finishes a thought. Falls back to the word
    boundary when there is no sentence break to cut at.
    """
    text = " ".join((text or "").split())
    if len(text) <= n:
        return text
    window = text[:n]
    cut = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
    if cut >= n // 2:                       # a sentence end late enough to be worth keeping
        return window[:cut + 1]
    return window.rsplit(" ", 1)[0].rstrip(" ,;:—-") + "…"


def format_mgmt_line(payload: dict, verdict: dict) -> str:
    """One shadow-digest BLOCK per position: an at-a-glance head (action emoji · ticker · verdict ·
    pct / R / days) + the one-sentence rationale on its OWN indented line, word-clipped so it never
    cuts mid-word. Pure — fixture-tested."""
    pct, r = payload.get("pct_from_entry"), payload.get("r_multiple")
    pct_s = f"{pct * 100:+.1f}%" if pct is not None else "n/a"
    r_s = f"{r:+.1f}R" if r is not None else "R n/a"
    v = verdict["verdict"]
    head = (f"{_VERDICT_EMOJI.get(v, '•')} {payload.get('ticker')} — {v}   "
            f"{pct_s} / {r_s} / {payload.get('hold_days')}d")
    return f"{head}\n   {_clip(verdict['rationale'])}"


async def _fetch_entry_thesis(ticker, alert_date) -> Optional[dict]:
    """Original entry grade from mi_ep_alerts (catalyst + judge tier + ep_score) — None if absent."""
    from agents.market_intelligence.db import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("""
            SELECT catalyst, score_tier, ep_score, ep_score_scale, alert_date, catalyst_quality
            FROM mi_ep_alerts WHERE ticker = $1 AND alert_date = $2
            ORDER BY ep_score DESC NULLS LAST LIMIT 1
        """, ticker, alert_date)
    return dict(row) if row else None


async def _sell_discipline_tail(positions: list, snaps: dict, today) -> tuple[str, str]:
    """#508 WS1: the sell-discipline sections — (live, paper). The live one rides this
    Telegram surface; the paper one is its own message to the paper chat (operator
    2026-11-18: paper must not be mixed into the live close digest).
    Fail-open LOUDLY (audit + log) — a surface failure must never block the judge digest."""
    from agents.market_intelligence.db import log_audit_event
    try:
        from agents.market_intelligence.sell_discipline import build_sell_discipline_sections
        return await build_sell_discipline_sections(positions, snaps, today)
    except Exception as e:
        logger.error(f"sell-discipline surface failed: {e}", exc_info=True)
        try:
            await log_audit_event(
                "sell_discipline_surface_error", f"{today}: {type(e).__name__}: {e}")
        except Exception:  # loud-ok: audit-of-the-audit; logger.error above already fired
            pass
        return "📼 Sell discipline: surface failed (see audit log).", ""


async def run_position_mgmt_judge(send: bool = False) -> str:
    """ADR 0014 daily pass: one SHADOW management verdict per open live position. DB-sourced ground
    truth (feedback_scheduler_aggregators_db_sourced — no module state), current price from a live
    snapshot, fail-open per position (None verdict → audit `position_mgmt_judge_null`, no row, never
    raises). ZERO execution authority — telemetry + a digest line only. The #508 sell-discipline
    section (reached vs kept, recorder-only) is appended to the SAME text in every branch —
    the operator asked for ONE unified surface. Since 2027-01-01 the live text goes INTO the 16:55 ET
    close message and is its own message only when that one can no longer carry it; an empty book
    adds no line of its own. The paper text stays a separate paper-chat message."""
    from agents.market_intelligence.db import (
        get_open_live_trades, insert_position_mgmt_decision, log_audit_event)
    from agents.market_intelligence.collector import get_snapshot_all, et_today
    from agents.market_intelligence.ep_detector import _get_claude

    today = et_today()
    positions = await get_open_live_trades()
    snaps: dict = {}
    if not positions:
        text = ""
    else:
        snaps = await get_snapshot_all()
        if not snaps:
            # get_snapshot_all swallows errors → {}. If the whole snapshot is empty, EVERY price
            # would be None and the judge would grade EVERY position blind-on-price → a full batch
            # of garbage verdicts in the very telemetry the operator labels. Skip the pass instead
            # (advisor). The discipline tail still renders — records don't need a live snapshot.
            await log_audit_event(
                "position_mgmt_judge_skipped",
                f"{today}: empty snapshot — pass skipped, no rows written")
            text = "🧭 Mgmt-judge (shadow): snapshot empty — pass skipped (no blind-on-price verdicts)."
        else:
            client = _get_claude()
            lines = []
            for pos in positions:
                tk = pos.get("ticker")
                px = snapshot_price(snaps.get(tk))
                if px is None:
                    # Per-ticker missing price: don't write a price-blind verdict — audit + skip.
                    await log_audit_event(
                        "position_mgmt_judge_null",
                        f"{tk} {today}: no live price in snapshot — skipped")
                    lines.append(f"⚠️ {tk} — no live price (skipped)")
                    continue
                thesis = await _fetch_entry_thesis(tk, pos.get("alert_date"))
                payload = assemble_mgmt_inputs(pos, px, thesis)
                verdict = await manage_holistic(client, payload)
                if verdict:
                    await insert_position_mgmt_decision(
                        pos.get("id"), tk, today, account_mode=pos.get("account_mode"),
                        verdict=verdict["verdict"], rationale=verdict["rationale"],
                        confidence=verdict.get("confidence"), payload=payload,
                        hold_days=pos.get("hold_days"), current_price=px, model=MODEL)
                    lines.append(format_mgmt_line(payload, verdict))
                else:
                    await log_audit_event(
                        "position_mgmt_judge_null",
                        f"{tk} {today}: management judge fail-open (no verdict)")
                    lines.append(f"⚠️ {tk} — judge fail-open (no verdict)")

            text = (f"🧭 Mgmt-judge — SHADOW, zero authority · {len(positions)} open\n\n"
                    + "\n\n".join(lines))

    section, paper_section = await _sell_discipline_tail(positions, snaps, today)
    text = "\n\n".join(part for part in (text, section) if part)
    if send:
        from agents.market_intelligence import close_digest
        from agents.market_intelligence.briefing import send_telegram_message
        from shared.telegram_format import md_to_html
        # #647: HTML layer — a verdict like TRAIL_TIGHTEN is one bare `_`, which 400'd the
        # legacy-Markdown send on 4 of the last 14 days. The sell-discipline fence rides <pre>.
        if text and not (close_digest.still_to_come() and close_digest.contribute("POSITIONS", text)):
            await send_telegram_message(md_to_html(text), parse_mode="HTML")
        if paper_section:
            # Its own message, paper-tagged, so the sender routes it to the paper chat.
            from agents.market_intelligence.constants import mode_prefix
            await send_telegram_message(md_to_html(mode_prefix("paper") + paper_section),
                                        parse_mode="HTML")
    return text
