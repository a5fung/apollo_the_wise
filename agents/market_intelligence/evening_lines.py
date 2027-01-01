"""Lines that ride the 18:00 ET evening brief instead of being a message of their own.

Two producers hand text over: the nightly theme state changes (`state_alerts`) and a flagged
theme-hierarchy check (`health_checks`). Design: docs/design/alert_noise_2027-01-01.md row 2.

  * `hand_over` stores the text in the database, then leaves it for the brief when a brief is still to
    come today, or sends it on its own when it is not (18:00 has passed, or the market is closed).
  * The brief reads `undelivered()` just before it sends, and marks a line delivered only after the
    send returned True.
  * `send_leftovers` sends, each on its own, whatever no brief delivered. It runs after every brief
    attempt (sent, failed or raised), at 18:05 and at 09:00, so a line outlives a missed brief, a
    restart or a Telegram outage.

"He has been told" = an `evening_lines_delivered` row carrying the same key as an
`evening_lines_stored` row. Every sender runs in the intelligence process and holds `LOCK` from its
read until its mark, so two of them cannot both send one line. If the mark itself fails, the line can
repeat after a restart: a repeat is accepted over a loss.

A missed-job recovery re-run has its Telegrams withheld and answered with a pretend success
(`shared.telegram_hold`). Nothing is stored or marked on that path: the text takes the plain send, and
the recovery summary names it, as before.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import date, datetime, time
from typing import NamedTuple

from shared.dates import _ET, et_today, recovery_pin

logger = logging.getLogger(__name__)

STORED = "evening_lines_stored"
DELIVERED = "evening_lines_delivered"
BRIEF_AT = time(18, 0)          # the evening_briefing cron slot (ET)
LOOKBACK_HOURS = 96             # a line outlives a long weekend
HIERARCHY_FLAG_TITLE = "*Theme-hierarchy health*"

LOCK = asyncio.Lock()
_sent_here: set[str] = set()    # keys this process sent, in case the delivered row did not land


class Line(NamedTuple):
    key: str
    text: str


def _now() -> datetime:
    return datetime.now(_ET)


def sends_are_held() -> bool:
    """True inside a recovery re-run whose Telegrams are withheld: a send's True means nothing."""
    from shared.telegram_hold import send_late_enabled
    return recovery_pin() is not None and not send_late_enabled()


def brief_still_to_come() -> bool:
    """Will today's 18:00 ET brief still read what is stored now? Never on a closed day."""
    from agents.market_intelligence.trading_calendar import get_market_status
    now = _now()
    return now.time() < BRIEF_AT and get_market_status(now.date()).is_trading_day


async def _store(text: str, run_date: date) -> "str | None":
    """The stored line's key, or None when it could not be stored (or read back whole)."""
    from agents.market_intelligence.db import log_audit_event
    from shared.secret_redaction import redact_secrets
    if len(text) > 30_000 or redact_secrets(text) != text:
        return None             # the audit row would hold something other than the message
    # the same text stored twice in a day (a re-run pull) is one line, not two
    key = f"{run_date.isoformat()} {hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]}"
    return key if await log_audit_event(STORED, key, text) else None


async def undelivered() -> list[Line]:
    """Stored lines he has not been sent, oldest first. Raises when the database cannot be read."""
    from agents.market_intelligence.db import get_audit_log
    stored = await get_audit_log(limit=100, event_type=STORED, since_hours=LOOKBACK_HOURS)
    if not stored:
        return []
    done = {r["summary"] for r in await get_audit_log(
        limit=300, event_type=DELIVERED, since_hours=LOOKBACK_HOURS)} | _sent_here
    lines = {r["summary"]: Line(r["summary"], r["detail"])
             for r in reversed(stored) if r["summary"] not in done}
    return list(lines.values())


def add_to_brief(text: str, hierarchy_line: "str | None", lines: list[Line]) -> str:
    """The brief plus its hierarchy line plus the stored lines. The nightly hierarchy line names the
    flags too; when the flagged message itself is among `lines`, the flags are not printed twice."""
    if hierarchy_line:
        if any(line.text.startswith(HIERARCHY_FLAG_TITLE) for line in lines):
            hierarchy_line = hierarchy_line.split("; FLAGGED: ")[0]
        text += "\n\n" + hierarchy_line
    for line in lines:
        text += "\n\n" + late_label(line) + line.text
    return text


def late_label(line: Line) -> str:
    return "" if line.key.startswith(et_today().isoformat()) else f"(from {line.key[:10]})\n"


async def mark_delivered(lines: list[Line], via: str) -> None:
    """Call only after the send that carried `lines` returned True."""
    from agents.market_intelligence.db import log_audit_event
    for line in lines:
        _sent_here.add(line.key)
        await log_audit_event(DELIVERED, line.key, via)


async def _page(what: str) -> None:
    from core.job_audit import record_job_failure
    await record_job_failure(
        "evening_lines", what,
        consequence="a theme message did NOT reach you; it is retried after the next brief, "
                    "at 18:05 ET and at 09:00 ET;")


async def hand_over(text: str) -> None:
    """Give `text` to the evening brief, or send it now when no brief will carry it."""
    from agents.market_intelligence.briefing import send_telegram_message
    if sends_are_held():
        await send_telegram_message(text)
        return
    key = await _store(text, et_today())
    if key is None:
        logger.error("evening_lines: could not store the text - sending it directly")
        if not await send_telegram_message(text):
            # its own id: a page for a stored line, which IS retried, must not silence this one for an hour
            from core.job_audit import record_job_failure
            await record_job_failure(
                "evening_lines_lost", "could be neither stored nor sent",
                consequence=f"a theme message is LOST and will not be retried. It began: {text[:120]!r};")
        return
    if brief_still_to_come():
        logger.info(f"evening_lines: {key} stored for the 18:00 ET brief")
        return
    await send_leftovers()


async def send_leftovers() -> int:
    """Send every undelivered line as its own message. Returns how many went out. Never raises:
    a failed read or send pages, and the line stays stored for the next attempt."""
    from agents.market_intelligence.briefing import send_telegram_message
    if sends_are_held():
        return 0
    sent = 0
    try:
        async with LOCK:
            for line in await undelivered():
                if await send_telegram_message(late_label(line) + line.text):
                    await mark_delivered([line], "own message")
                    sent += 1
                else:
                    await _page(f"{line.key}: Telegram send failed")
    except Exception as e:
        logger.error(f"evening_lines: sending leftovers failed: {e}", exc_info=True)
        await _page(f"{type(e).__name__}: {e}")
    return sent
