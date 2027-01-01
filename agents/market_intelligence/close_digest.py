"""Market Close Digest — the one post-close message, 16:55 ET (#479 half-1, operator-ruled).

Render target = the mock in docs/analysis/479_telegram_noise_proposal_2026-07-17.md §2: one monospace
block, sections in `SECTION_ORDER` (then any others), empty sections OMITTED — a quiet day is a few
lines. Deprecated strategies get NO line (contributors already suppress them).

Two sources (docs/design/alert_noise_2027-01-01.md row 3):
  * READ AT 16:55 FROM THE DATABASE by `build_and_send`: BOOK (`close_book.py`) and the 16:18
    concentration flag (`book_concentration.todays_flag_line`). The trade jobs run in the execution
    container, so nothing of theirs can reach this process through memory.
  * BUFFERED IN THIS PROCESS by the 16:00–16:30 intelligence jobs via `contribute(section, text)`,
    including the 16:02 management judge (POSITIONS). A restart between 16:00 and 16:55 empties the
    buffer, and the message then says so.

`flush_and_send` assembles, sends, clears the buffer and writes ONE `market_close_digest_sent` audit
row (json detail lists the included sections). Nothing to say → nothing sent, no audit row. A section
that cannot be read, and a message that cannot be sent, each page.

On a closed day there is no close: no BOOK, no concentration line. What another job buffered still goes.

Scope: observability only — no strategy / trade-state / entry-path change. Real-time alerts (fills,
stops, errors, L1/L2, spend, graduation) are NOT routed here.

Every dynamic token lives inside the ``` block; `_strip_md` strips contributed Markdown decoration so
it cannot break the block. Over 4000 characters the sender splits it into messages that each carry a
whole block (`shared.telegram_format.chunk_html`).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, time
from zoneinfo import ZoneInfo

_ET = ZoneInfo("America/New_York")

logger = logging.getLogger(__name__)

# Canonical section order (the mock's shape). Unknown sections (e.g. NEWS)
# render after these, in first-contribution order.
SECTION_ORDER = ("NOTE", "BOOK", "CONCENTRATION", "POSITIONS", "EP", "9M", "JUDGE", "SIGNALS")

SEND_AT = time(16, 55)          # the close_digest cron slot (ET)
_FIRST_CONTRIBUTOR = time(16, 0)

# section -> list of contributed render texts (verbatim from the folded jobs).
_buffer: dict[str, list[str]] = {}
# ET calendar date the buffer belongs to — a contribution on a NEW date drops
# any stale leftovers (e.g. the 16:55 flush never ran because the container
# was down), so yesterday's book state can't leak into today's digest.
_buffer_date: str | None = None


def _now() -> datetime:
    return datetime.now(_ET)


def closed_today() -> bool:
    from agents.market_intelligence.trading_calendar import get_market_status
    from shared.dates import et_today
    return not get_market_status(et_today()).is_trading_day      # fails OPEN to 'trading day'


def still_to_come() -> bool:
    """Will today's close message still carry what is handed over now? False on a recovery re-run of
    an earlier day's job too: its text belongs to that day, not to tonight's message."""
    from shared.dates import et_today
    now = _now()
    return now.time() < SEND_AT and now.date() == et_today() and not closed_today()


def contribute(section: str, text: str) -> bool:
    """Buffer one section contribution for the 16:55 close digest. True when it was buffered.

    Called by the folded 16:00–16:30 jobs with the exact text they previously
    sent via send_telegram_message. Empty/whitespace text is ignored (the
    contributors already suppress their empty days; this is belt-and-braces).
    Never raises — a digest-buffer problem must not fail the contributing job.
    """
    global _buffer_date
    try:
        if not text or not text.strip():
            return False
        from shared.dates import et_today
        today = et_today().isoformat()     # #672: the digest's DAY — a recovery re-run contributes to its slot's day
        if _buffer_date != today:
            if _buffer:
                logger.warning(
                    f"close_digest: dropping {sum(len(v) for v in _buffer.values())} "
                    f"stale contribution(s) from {_buffer_date} (unflushed)"
                )
            _buffer.clear()
            _buffer_date = today
        _buffer.setdefault(section, []).append(text.rstrip())
        logger.info(f"close_digest: buffered {section} contribution ({len(text)} chars)")
        return True
    except Exception as e:  # loud-ok: never break the contributing job
        logger.error(f"close_digest: contribute({section}) failed: {e}")
        return False


def clear() -> None:
    """Drop all buffered contributions (flush does this after assembling)."""
    _buffer.clear()


def _strip_md(text: str) -> str:
    """Strip Markdown V1 decoration for the monospace block.

    The contributed texts carry legacy-Markdown tokens (*bold*, `code`,
    _italic_). Inside a ``` pre-block those render as literal characters
    (noise), and stray backticks can terminate the fence early. Remove
    * and ` outright; remove _ only at word boundaries so snake_case
    machine tokens (e.g. audit event names) survive.
    """
    text = text.replace("*", "").replace("`", "")
    return re.sub(r"(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])", "", text)


def _ordered_sections() -> list[str]:
    return [s for s in SECTION_ORDER if s in _buffer] + [
        s for s in _buffer if s not in SECTION_ORDER
    ]


def _render(now_et: datetime) -> str:
    """Assemble the single digest message (buffer must be non-empty)."""
    parts = [f"🔔 CLOSE — {now_et.strftime('%a')} {now_et.month}/{now_et.day}"]
    for section in _ordered_sections():
        parts.append("")
        parts.append(section)
        for text in _buffer[section]:
            parts.append(_strip_md(text))
    body = "\n".join(parts)
    return f"```\n{body}\n```"


async def _page(what: str, error, consequence: str) -> None:
    """`what` keeps the pages apart: one id pages once an hour, and an unreadable book must not
    silence the page for a message that then could not be sent."""
    from core.job_audit import record_job_failure
    await record_job_failure(f"close_digest_{what}", error, consequence=consequence)


async def build_and_send(booted_at: "datetime | None" = None) -> int:
    """16:55 ET job body. Reads the book and the concentration flag from the database, adds them to
    what the jobs buffered, and sends. `booted_at` = when this process registered its jobs."""
    from shared.dates import et_today
    if not closed_today():
        from agents.market_intelligence.book_concentration import todays_flag_line
        from agents.market_intelligence.close_book import build_book
        for section, what, read in (
            ("BOOK", "the book", lambda: build_book(et_today())),
            ("CONCENTRATION", "the concentration check", todays_flag_line),
        ):
            try:
                text = await read()
                if text and not contribute(section, text):
                    raise RuntimeError("could not be added to the message")
            except Exception as e:
                logger.error(f"close_digest: {section} failed: {e}", exc_info=True)
                contribute("NOTE", f"⚠️ {what.capitalize()} could not be read tonight.")
                await _page(section.lower(), e, f"the close message is missing {what};")
        now = _now()
        if booted_at is not None and booted_at.date() == now.date() and booted_at.time() >= _FIRST_CONTRIBUTOR:
            contribute("NOTE", f"⚠️ The app restarted at {booted_at:%H:%M} ET; anything gathered "
                               "between 16:00 and then is missing below.")
    return await flush_and_send()


async def flush_and_send() -> int:
    """Send the assembled digest, clear the buffer, write ONE
    market_close_digest_sent audit row, page if the send failed. Empty buffer
    → send nothing.

    Returns the number of contributions flushed (audit_wrap rows_written).
    """
    from agents.market_intelligence.briefing import send_telegram_message
    from agents.market_intelligence.db import log_audit_event
    from shared.telegram_hold import withholding

    if not _buffer:
        logger.info("close_digest: buffer empty — no digest sent")
        return 0

    now_et = _now()
    sections = _ordered_sections()
    n_contribs = sum(len(v) for v in _buffer.values())
    msg = _render(now_et)
    clear()  # clear before the network call — a retry must not double-send

    sent = await send_telegram_message(msg)
    if not sent:
        logger.error("close_digest: Telegram send failed (send returned False)")

    await log_audit_event(
        "market_close_digest_sent",
        f"Market Close Digest: {n_contribs} contribution(s) across "
        f"{len(sections)} section(s)",
        json.dumps({
            "sections": sections,
            "contributions": n_contribs,
            "sent": bool(sent) and not withholding(),   # a missed-job re-run withholds it
            "chars": len(msg),
        }),
    )
    if not sent:
        await _page("send", "Telegram send failed",
                    f"tonight's close message ({', '.join(sections)}) did NOT reach you;")
    logger.info(
        f"close_digest: flushed {n_contribs} contribution(s) "
        f"[{', '.join(sections)}] sent={bool(sent)}"
    )
    return n_contribs
