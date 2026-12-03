"""
Telegram channel — receives messages from users and sends responses.
Uses python-telegram-bot in webhook mode (no polling).
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import TYPE_CHECKING, Optional

from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ExtBot,
    MessageHandler,
    filters,
)

from core.confirmations import parse_confirmation_reply, resolve_confirmation
from shared.llm_models import HEALTHCHECK_MODEL
from shared.output_ceilings import max_tokens_for
from shared.models import MemoryEntry
from shared.secrets import get_secrets
from shared.dates import et_hhmm
from shared.ep_scale import EP_ALERT_BAR, ep_grade_mark, fmt_graded_score
from shared import telegram_format as tf
from shared.telegram_format import chunk_html, md_to_html, to_plain

# ── Onboarding states ─────────────────────────────────────────────────────────
# Stored in Redis as apollo:onboarding:{user_id}
_ONBOARD_AWAITING_NAME = "awaiting_name"
_ONBOARD_AWAITING_PERSONA = "awaiting_persona"

if TYPE_CHECKING:
    from core.orchestrator import Apollo

logger = logging.getLogger(__name__)

# How long (seconds) to wait between "typing..." indicator updates
TYPING_INTERVAL = 4

# ── Which BOOK a command answers from (2026-11-19) ────────────────────────────
# The "Apollo Paper" group (env TELEGRAM_PAPER_CHAT_ID, the same variable the market agent's sender
# routes paper alerts with — agents/market_intelligence/constants.PAPER_CHAT_ENV, kept equal by a
# test) answers book-reading commands from the PAPER book; every other chat is the live book,
# exactly as before. Unset / blank / malformed variable -> live, never an exception.
PAPER_CHAT_ENV = "TELEGRAM_PAPER_CHAT_ID"
BOOK_PAPER = "paper"
BOOK_LIVE = "live"
# trailing callback_data token that carries the book (a button pressed in the paper chat stays paper)
_PAPER_CB_SUFFIX = ":paper"


def paper_chat_id() -> Optional[int]:
    """The paper chat's id from the environment, or None when unset/blank/not a plain number."""
    import os
    raw = (os.environ.get(PAPER_CHAT_ENV) or "").strip()
    try:
        return int(raw) if raw else None
    except ValueError:
        return None


def book_for_chat(chat_id: Optional[int]) -> str:
    """'paper' iff `chat_id` is the configured paper chat, else 'live'."""
    paper = paper_chat_id()
    return BOOK_PAPER if (paper is not None and chat_id is not None and chat_id == paper) else BOOK_LIVE


_LIVE_ONLY_COMMANDS = frozenset({"/timestop", "/partialnow"})


def book_for_update(update) -> str:
    chat = getattr(update, "effective_chat", None)
    return book_for_chat(getattr(chat, "id", None))


def _trades_keyboard(today_str: str, book: str, with_summary: bool = False,
                     nav: Optional[dict] = None, scope: Optional[str] = None) -> InlineKeyboardMarkup:
    """The /trades drill-down buttons. In the paper book every callback_data carries the `:paper`
    suffix (<=64 bytes: the longest is `trades:scanned:YYYY-MM-DD:paper`, 31). Single builder for the
    command and the in-place drill-down so the two can never drift.

    By STRATEGY (operator 2026-11-24), driven by `nav` (the market agent's `/trades_detail nav` JSON):
      * `scope is None` + nav lists strategies -> LEVEL 1: one button per active strategy (+ [Retired]).
      * `scope` = a strategy / `retired`      -> LEVEL 2: [Closed][Skipped] / [Scanned] scoped to it,
        plus [← Summary] (level 1; in the skip-rule book that is the strategy page itself).
      * no `nav` (agent unreachable / old callers) -> the legacy unscoped buttons, byte-for-byte.
    New callback_data (all kept <=64 bytes; a button that would exceed it is dropped, never truncated):
    `trades:st:<id>[:paper]`, `trades:sc:<id>:<date>[:paper]`, `trades:ss:<id>[:paper]`,
    `trades:sn:<id>:<date>[:paper]`. Every OLD form still answers (pinned messages)."""
    sfx = _PAPER_CB_SUFFIX if book == BOOK_PAPER else ""

    def _btn(label: str, data: str):
        if len(data.encode()) > 64:
            logger.warning(f"/trades button dropped, callback_data > 64 bytes: {data!r}")
            return None
        return InlineKeyboardButton(label, callback_data=data)

    if nav and nav.get("strategies") is not None and scope is None and not nav.get("skip") \
            and (nav.get("strategies") or nav.get("retired")):
        row, rows = [], []
        for sid in nav["strategies"]:
            b = _btn(sid, f"trades:st:{sid}{sfx}")
            if b:
                row.append(b)
                if len(row) == 2:
                    rows.append(row)
                    row = []
        if nav.get("retired"):
            row.append(_btn("Retired", f"trades:st:retired{sfx}"))
        row = [b for b in row if b]
        if row:
            rows.append(row)
        if rows:
            return InlineKeyboardMarkup(rows)
    if nav and nav.get("strategies") is not None and (scope or nav.get("skip")):
        sid = scope or nav["skip"]
        rows = [
            [_btn("Closed Trades", f"trades:sc:{sid}:{today_str}{sfx}"), _btn("Skipped", f"trades:ss:{sid}{sfx}")],
            [_btn("Scanned (what was cut)", f"trades:sn:{sid}:{today_str}{sfx}")],
        ]
        rows = [[b for b in r if b] for r in rows]
        # the way back: level 1, or (skip-rule book: no level 1) the strategy page itself
        back = f"trades:st:{nav['skip']}{sfx}" if nav.get("skip") else f"trades:summary{sfx}"
        rows.append([_btn("← Summary", back)])
        rows = [r for r in rows if r and all(r)]
        if rows:
            return InlineKeyboardMarkup(rows)
    rows = [
        [
            InlineKeyboardButton("Closed Trades", callback_data=f"trades:closed:{today_str}{sfx}"),
            InlineKeyboardButton("Skipped", callback_data=f"trades:skipped{sfx}"),
        ],
        [
            # Paper (legacy) button removed 2026-08-24 (1 paper trade in 45 days) — the
            # trades:paper view itself is retained so old pinned messages still answer.
            InlineKeyboardButton("Scanned (what was cut)", callback_data=f"trades:scanned:{today_str}{sfx}"),
        ],
    ]
    if with_summary:
        rows.append([InlineKeyboardButton("← Summary", callback_data=f"trades:summary{sfx}")])
    return InlineKeyboardMarkup(rows)

# ── Webhook registration at boot (#312 re-review 2026-11-07, finding 3) ──────
# `channels/webhooks.py` drops every update without the secret header that `set_webhook` registers.
# So in WEBHOOK mode a `set_webhook` that fails at boot is no longer harmless: Telegram keeps posting
# to the OLD, secret-less registration and the bot is deaf — `/pause` and the ladder's Demote button
# included. `main.py` therefore retries, and if Telegram still refuses it FAILS THE BOOT (the lifespan
# raises, the container exits non-zero, compose restarts it — visible) rather than run deaf. INERT IN
# PROD: the server runs POLLING mode (WEBHOOK_BASE_URL unset in its .env, checked read-only 11-07).
SET_WEBHOOK_ATTEMPTS = 3
SET_WEBHOOK_RETRY_DELAYS = (2.0, 5.0)     # seconds between attempts 1→2 and 2→3


async def set_webhook_or_fail(channel, webhook_url: str, *, attempts: int = SET_WEBHOOK_ATTEMPTS,
                              delays: tuple[float, ...] | None = None) -> None:
    """`channel.set_webhook(webhook_url)` with `attempts` tries; re-raises the LAST error once they
    are spent (the caller — the boot — must not swallow it). `delays` defaults to the module's
    `SET_WEBHOOK_RETRY_DELAYS` at call time (tests zero it)."""
    delays = SET_WEBHOOK_RETRY_DELAYS if delays is None else delays
    for attempt in range(1, attempts + 1):
        try:
            await channel.set_webhook(webhook_url)
            return
        except Exception as e:
            if attempt >= attempts:
                logger.error(f"Telegram set_webhook failed {attempts}x ({e}) — refusing to boot deaf")
                raise
            pause = delays[min(attempt - 1, len(delays) - 1)] if delays else 0.0
            logger.warning(f"Telegram set_webhook attempt {attempt}/{attempts} failed ({e}); retrying in {pause:g}s")
            await asyncio.sleep(pause)

# ── Polling-health heartbeat (#153) ──────────────────────────────────────────
# A persistent NetworkError can wedge PTB's long-poll loop silently — updates
# stop arriving with no error surfaced (the 2026-05-22→05-29 7-day outage). The
# market-agent watchdog (separate container) alarms if this Redis key goes
# stale. The signal is written on each SUCCESSFUL get_updates return — an empty
# poll still returns successfully, so the heartbeat advances even with zero user
# traffic, and it stays stale if the poll loop wedges/retries-forever (which a
# plain event-loop timer would NOT catch). Missing key (webhook mode / pre-boot)
# is treated as "not polling" by the watchdog, never an alarm.
POLL_HEARTBEAT_KEY = "apollo:telegram:poll_heartbeat"


async def _write_poll_heartbeat() -> None:
    """Fire-and-forget Redis heartbeat. Swallows every error so a Redis blip
    can never break the poll loop."""
    try:
        import time
        from core.confirmations import get_redis
        r = await get_redis()
        await r.set(POLL_HEARTBEAT_KEY, int(time.time()))
    except Exception:  # loud-ok: heartbeat write — a failed write leaves the key stale, which scheduler._telegram_poll_watchdog_job (#153) alarms on
        pass


class HeartbeatExtBot(ExtBot):
    """ExtBot that records a polling-liveness heartbeat on each successful
    get_updates return (#153). Class-level override (PTB 22.x Bot uses
    __slots__, so instance monkeypatch is blocked). Injected via
    ApplicationBuilder().bot(...) in build_application."""

    async def get_updates(self, *args, **kwargs):
        updates = await super().get_updates(*args, **kwargs)
        try:
            asyncio.create_task(_write_poll_heartbeat())
        except Exception:  # loud-ok: fire-and-forget heartbeat scheduling — a missed beat goes stale and trips the same #153 watchdog
            pass
        return updates


def _safe(s: str) -> str:
    """Strip Markdown special chars from dynamic/error strings."""
    return re.sub(r"[*_`\[\]]", "", s)


def _ep_score_text(row: dict) -> str:
    """Score text of a trade row from the market agent: the number on today's scale
    (`ep_score_shown`), " (old scale)" where it applies, and the EP letter grade the market
    agent derived (`ep_grade`, None for an ungraded row). This container cannot import the
    rubric, so the market agent attaches all three. Display only."""
    score = row.get("ep_score_shown") or row.get("ep_score") or 0
    letter = row.get("ep_grade")
    number = fmt_graded_score(score) if letter else f"{score:.0f}"
    return f"{number}{row.get('ep_score_mark', '')}{ep_grade_mark(letter)}"


def _format_market_pipeline(status: dict) -> str:
    """Format the market pipeline section for /status."""
    from zoneinfo import ZoneInfo
    from datetime import date, datetime as dt, timedelta

    REGIME_EMOJI = {"Bull": "🟢", "Choppy": "🟡", "Correcting": "🔴", "Crisis": "🚨", "Unknown": "⚫"}

    et = ZoneInfo("America/New_York")
    pt = ZoneInfo("America/Los_Angeles")
    now_et = dt.now(et)

    jobs = status.get("jobs", {})
    data = status.get("data", {})
    scheduler = status.get("scheduler", {})

    _JOB_DISPLAY = {
        "nightly_data_pull": "Data pull",
        "evening_briefing":  "Evening brief",
        "morning_briefing":  "Morning brief",
    }

    def _last_expected_run_date() -> date:
        """Most recent weekday where jobs should have completed.
        Before 5 PM ET, use previous weekday (today's jobs haven't run yet)."""
        d = now_et.date()
        if now_et.hour < 17:  # before 5 PM ET — today's jobs haven't fired
            d -= timedelta(days=1)
        while d.weekday() >= 5:  # skip weekends
            d -= timedelta(days=1)
        return d

    def _fmt_time(iso: str) -> str:
        """Return time string in PT, e.g. '1:32 PM PT'."""
        d = dt.fromisoformat(iso).astimezone(pt)
        return d.strftime("%I:%M %p PT").lstrip("0")

    def _job_line(job_name: str, extra: str = "") -> str:
        label = f"{_JOB_DISPLAY.get(job_name, job_name)}:".ljust(14)
        job = jobs.get(job_name)
        if not job:
            return f"{label} ⚠️ never run"
        last_ran = dt.fromisoformat(job["last_ran"])
        last_ran_date = last_ran.astimezone(et).date()
        expected = _last_expected_run_date()
        # Healthy if it ran on the last expected weekday (or more recently)
        healthy = last_ran_date >= expected
        icon = "✅" if healthy else "⚠️"
        time_str = _fmt_time(job["last_ran"])
        return f"{label} {icon} {time_str}{extra}"

    lines = ["*Market Pipeline*"]

    # Data pull line — include data freshness summary
    extra = ""
    if data.get("stocks_scored"):
        regime = data.get("regime", "?")
        regime_icon = REGIME_EMOJI.get(regime, "⚪")
        extra = f" · {data['stocks_scored']} stocks · {regime_icon} {regime} · {data['active_themes']} themes"
    lines.append(_job_line("nightly_data_pull", extra))
    lines.append(_job_line("evening_briefing"))
    lines.append(_job_line("morning_briefing"))

    # EP scan — healthy if scheduler is running (scan activates automatically during market hours)
    scheduler_running = scheduler.get("scheduler_running", False)
    if scheduler_running:
        lines.append(f"{'EP scan:'.ljust(14)} ✅ scheduled · 4–6:30 AM PT weekdays")
    else:
        lines.append(f"{'EP scan:'.ljust(14)} 🔴 scheduler offline")

    # Next scheduled job
    next_jobs = scheduler.get("next_jobs", [])
    if next_jobs:
        nj = next_jobs[0]
        next_label = _JOB_DISPLAY.get(nj["id"], nj["id"])
        nj_dt = dt.fromisoformat(nj["next_run"]).astimezone(pt)
        day_str = nj_dt.strftime("%a")
        time_str = nj_dt.strftime("%I:%M %p PT").lstrip("0")
        lines.append(f"{'Next:'.ljust(14)} {next_label} {day_str} {time_str}")

    return "\n".join(lines)


class TelegramChannel:
    """Telegram bot interface for Apollo."""

    def __init__(self, apollo: "Apollo") -> None:
        self._apollo = apollo
        self._secrets = get_secrets()
        self._app: Optional[Application] = None

    def _is_allowed(self, user_id: int) -> bool:
        """Check if a user is in the allowlist."""
        return user_id in self._secrets.telegram_allowed_user_ids

    async def send_message(self, user_id: int, text: str) -> None:
        """Send a message to a user. Called by the orchestrator for confirmations.

        HTML layer (#121, 2026-10-01): the caller writes legacy Markdown; it is converted ONCE
        (`md_to_html`) and sent as HTML, split tag-aware (`chunk_html`). On a failed send the
        chunk is re-sent as plain words (`to_plain`) — never the old `[*_`[]]` strip, which
        deleted every underscore from an identifier."""
        if self._app is None:
            logger.error("Telegram app not initialized — cannot send message")
            return
        for chunk in chunk_html(md_to_html(text)):
            try:
                await self._app.bot.send_message(
                    chat_id=user_id,
                    text=chunk,
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                logger.error(f"Failed to send Telegram message to {user_id}: {e}")
                # Fallback: try without markup
                try:
                    await self._app.bot.send_message(chat_id=user_id, text=to_plain(chunk))
                except Exception as e2:
                    logger.error(f"Fallback send also failed: {e2}")

    async def send_plain_message(self, user_id: int, text: str) -> None:
        """Send a plain-text message (no Markdown parsing)."""
        if self._app is None:
            return
        await self._app.bot.send_message(chat_id=user_id, text=text)

    # ── Handlers ──────────────────────────────────────────────────────────────

    async def _handle_message(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle incoming user messages."""
        if not update.message or not update.effective_user:
            return

        user_id = update.effective_user.id
        text = update.message.text or ""

        if not self._is_allowed(user_id):
            logger.warning(f"Unauthorized access attempt from user_id={user_id}")
            await update.message.reply_text("Unauthorized.")
            return

        if not text.strip():
            return

        logger.info(f"Message from {user_id}: {text[:80]}")

        # Check if we're mid-onboarding
        onboarding_state = await self._get_onboarding_state(user_id)
        if onboarding_state:
            await self._handle_onboarding_reply(update, user_id, text, onboarding_state)
            return

        # Check if this is a YES/NO confirmation reply
        confirmation_result = parse_confirmation_reply(text)
        if confirmation_result is not None:
            handled = await self._try_resolve_confirmation(
                user_id, confirmation_result, update
            )
            if handled:
                return

        # Fast-path: known market commands bypass the LLM router entirely
        fast_response = await self._try_fast_path(text)
        if fast_response is not None:
            await self._reply(update, fast_response)
            return

        # Send typing indicator while processing
        typing_task = asyncio.create_task(
            self._send_typing_indicator(update, context)
        )

        try:
            response = await self._apollo.handle_message(
                user_id=user_id,
                text=text,
                conversation_id=str(user_id),
            )
        except Exception as e:
            logger.exception(f"Error handling message from {user_id}")
            response = "Sorry, I encountered an unexpected error. Please try again."
        finally:
            typing_task.cancel()

        await self._reply(update, response)

    async def _try_fast_path(self, text: str) -> str | None:
        """
        Bypass the LLM router for known market commands.
        Returns a response string if handled, None if the message should go through Claude.
        """
        from core.router import get_agent_url
        import httpx

        t = text.strip().lower()

        # Evening brief
        if any(k in t for k in ["send brief", "send evening brief", "evening brief", "send briefing"]):
            url = get_agent_url("market_intelligence")
            if url:
                try:
                    secret = get_secrets().internal_api_secret
                    async with httpx.AsyncClient(timeout=5) as client:
                        await client.post(f"{url}/briefing/evening", headers={"X-Apollo-Secret": secret})
                except Exception as _brief_err:
                    logger.warning("telegram 'send brief' shortcut: POST /briefing/evening failed: %s", _brief_err)
            return "Check Telegram. 🐢"

        return None

    async def _handle_start(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /start — launch onboarding if not yet configured, else greet."""
        if not update.effective_user:
            return
        user_id = update.effective_user.id

        if not self._is_allowed(user_id):
            await update.message.reply_text("Unauthorized.")
            return

        # Check if persona is already configured
        if await self._is_persona_configured(user_id):
            assistant_name, persona = await self._load_persona(user_id)
            await update.message.reply_text(
                f"Hey, I'm {assistant_name}. What do you need?"
            )
        else:
            await self._start_onboarding(update, user_id)

    async def _handle_setup(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """`/setup TICKER [days]` — reverse-lookup detector chronology.

        Forwards to the market agent, which sends the timeline directly via
        Bot API and returns a status ack.
        """
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        args = " ".join(context.args) if context.args else ""
        if not args.strip():
            await update.message.reply_text(
                md_to_html("Usage: `/setup TICKER [days | YYYY-MM-DD | full]`"), parse_mode=ParseMode.HTML)
            return

        # 2026-12-02: typed in the paper chat, the timeline comes back here instead of being posted to the
        # main chat (operator: "it replied in main chat").
        ctx = {"reply_in_place": True} if book_for_update(update) == BOOK_PAPER else None
        ack = await self._post_market_task_or_reply(
            update, f"/setup {args}", update.effective_user.id, "(no response)", context=ctx
        )
        if ack is None:
            return

        # Market agent sends the timeline itself; only echo the ack if it's
        # a fallback body (delivery failed) or a usage hint.
        if not ack.startswith("📬"):
            await self._reply_with_fallback(update, ack)

    # ── Onboarding helpers ────────────────────────────────────────────────────

    async def _start_onboarding(self, update: Update, user_id: int) -> None:
        """Begin the name+persona setup flow."""
        await self._set_onboarding_state(user_id, _ONBOARD_AWAITING_NAME)
        await update.message.reply_text(
            md_to_html(
                "👋 Let's get set up.\n\n"
                "What would you like to call your assistant?\n\n"
                "_(Default: Apollo — just send a period to keep it)_"),
            parse_mode=ParseMode.HTML,
        )

    async def _handle_onboarding_reply(
        self, update: Update, user_id: int, text: str, state: str
    ) -> bool:
        """
        Handle a reply during the onboarding flow.
        Returns True if the message was consumed by onboarding.
        """
        from core.memory import save_memory, search_memories

        if state == _ONBOARD_AWAITING_NAME:
            name = text.strip() if text.strip() not in {".", "-", ""} else "Apollo"

            # Save name as a special persona memory
            await save_memory(MemoryEntry(
                user_id=user_id,
                category="persona:name",
                content=name,
            ))

            await self._set_onboarding_state(user_id, _ONBOARD_AWAITING_PERSONA)
            # HTML layer (#121): `name` is typed by the operator, so it goes through the
            # helper (escaped) — a name with a `_` or `*` in it can no longer 400 this reply.
            await update.message.reply_text(
                f"Got it — I'm {tf.b(name)}. ✅\n\n"
                + md_to_html(
                    "Now, how should I behave? Describe my personality and tone.\n\n"
                    "_Examples:_\n"
                    "• `Concise and direct. No filler words.`\n"
                    "• `Detailed and thorough. Explain your reasoning.`\n"
                    "• `Casual and friendly, like talking to a smart friend.`\n"
                    "• `Professional and formal at all times.`\n\n"
                    "_(Send a period to use the default: concise and proactive)_"),
                parse_mode=ParseMode.HTML,
            )
            return True

        if state == _ONBOARD_AWAITING_PERSONA:
            default_persona = "Precise, concise, and proactive. Lead with the answer. No padding."
            persona = text.strip() if text.strip() not in {".", "-", ""} else default_persona

            # Load the name we just saved
            from core.memory import search_memories
            memories = await search_memories(user_id, category="persona:name", limit=1)
            assistant_name = memories[0].content if memories else "Apollo"

            # Save personality
            await save_memory(MemoryEntry(
                user_id=user_id,
                category="persona:personality",
                content=persona,
            ))

            await self._clear_onboarding_state(user_id)

            await update.message.reply_text(
                f"✅ All set.\n\n"
                f"{tf.b('Name:')} {tf.esc(assistant_name)}\n"
                f"{tf.b('Personality:')} {tf.esc(persona)}\n\n"
                f"I'm ready. What do you need?",
                parse_mode=ParseMode.HTML,
            )
            return True

        return False

    async def _is_persona_configured(self, user_id: int) -> bool:
        """Return True if name + personality have been saved for this user."""
        try:
            from core.memory import search_memories
            name_memories = await search_memories(user_id, category="persona:name", limit=1)
            return len(name_memories) > 0
        except Exception as _persona_err:
            logger.warning("telegram _is_persona_configured: memory lookup failed for user %s — reporting not configured: %s", user_id, _persona_err)
            return False

    async def _load_persona(self, user_id: int) -> tuple[str, str | None]:
        """Load (assistant_name, persona) from memory."""
        try:
            from core.memory import search_memories
            name_mems = await search_memories(user_id, category="persona:name", limit=1)
            persona_mems = await search_memories(user_id, category="persona:personality", limit=1)
            name = name_mems[0].content if name_mems else "Apollo"
            persona = persona_mems[0].content if persona_mems else None
            return name, persona
        except Exception as _persona_err:
            logger.warning("telegram _load_persona: memory lookup failed for user %s — using the default persona: %s", user_id, _persona_err)
            return "Apollo", None

    # ── Onboarding state (Redis) ──────────────────────────────────────────────

    async def _get_onboarding_state(self, user_id: int) -> str | None:
        try:
            from core.confirmations import get_redis
            r = await get_redis()
            return await r.get(f"apollo:onboarding:{user_id}")
        except Exception as _onb_err:
            logger.warning("telegram _get_onboarding_state: Redis read failed for user %s — treating as no state: %s", user_id, _onb_err)
            return None

    async def _set_onboarding_state(self, user_id: int, state: str) -> None:
        try:
            from core.confirmations import get_redis
            r = await get_redis()
            await r.setex(f"apollo:onboarding:{user_id}", 3600, state)
        except Exception as _onb_err:
            logger.warning("telegram _set_onboarding_state: Redis write failed for user %s: %s", user_id, _onb_err)

    async def _clear_onboarding_state(self, user_id: int) -> None:
        try:
            from core.confirmations import get_redis
            r = await get_redis()
            await r.delete(f"apollo:onboarding:{user_id}")
        except Exception as _onb_err:
            logger.warning("telegram _clear_onboarding_state: Redis delete failed for user %s: %s", user_id, _onb_err)

    async def _handle_help(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /help — full capabilities and command reference."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        assistant_name, _ = await self._load_persona(update.effective_user.id)

        # HTML layer (#121): `assistant_name` is operator-typed, so the title goes through the
        # helper (escaped); the static reference below is converted from its Markdown source.
        title = tf.b(f"{assistant_name} — Quick Reference")
        text = (
            "\n"
            "*Daily commands*\n"
            "/hud — pinned snapshot; buttons for Regime/Themes/9M/Clusters/Watchlist\n"
            "/pregame — trade-ready shortlist (themes, HIGH EPs, MA pullbacks, sugar babies)\n"
            "/ep — EP alerts today (MAGNA53) · buttons: [HIGH] [MODERATE]\n"
            "/trades — P&L by strategy, then positions & lists inside each · `/trades breakout` jumps to one (typed in the Apollo Paper chat: the PAPER book)\n"
            "/status — system health + API spend\n"
            "/help — this reference\n"
            "\n"
            "*Diagnostics*\n"
            "`/why TICKER [YYYY-MM-DD]` — detection + entry diagnosis (alert, skip-reason, fill)\n"
            "`/trade TICKER [YYYY-MM-DD]` — full trade anatomy (entries, stops, exits)\n"
            "`/missed [days]` — top EPs we didn't enter, ranked by forward return\n"
            "`/missed by reason` — same data, grouped by skip category\n"
            "`show errors 7d` — recent engine errors (validation, broker, feed)\n"
            "`weekly review` — on-demand system self-audit (also Sun 8 AM)\n"
            "\n"
            "*Ask naturally*\n"
            '• "EPs today" · "9M alerts" · "sugar babies"\n'
            '• "Market regime" · "top RS stocks" · "active themes"\n'
            '• "Score AXTI" · "Fundamentals CIEN" · "RS history LITE COHR"\n'
            '• "Optical stocks near 20MA" · "Screen RS>70 EPS growth>25"\n'
            "\n"
            "*Briefings & jobs*\n"
            '📊 `Send evening briefing` — regime + RS + themes + pullbacks\n'
            '☀️ `Send morning briefing` — EPs + overnight + regime\n'
            '🔄 `Run data refresh` — nightly pull (RS, regime, themes, 9M EOD)\n'
            '⚡ `Run theme engine` — themes only (no RS/regime recompute)\n'
            "\n"
            "*Trading journal*\n"
            '📝 `journal: <note>` — log a trade observation\n'
            '📖 `show journal` / `journal this week`\n'
            "\n"
            "*Theme management*\n"
            '🚫 `exclude CAR from [exact theme name]` — permanent ban\n'
            '📋 `list exclusions` · ↩️ `remove exclusion CAR from [theme]`\n'
            '🧊 `show cooldowns` — 14d soft blocks from validation removals\n'
            '   `bypass cooldown TICKER [theme] [reason]` — override\n'
            "\n"
            "*Overnight watchlist* (macro instruments — oil, BTC, gold, VIX…)\n"
            '🔔 `show watchlist` · 📌 `track bitcoin with 5%` · ❌ `drop oil`\n'
            "\n"
            "*EP Trading Rules (Qullamaggie v2)*\n"
            f"• Filters: score >= {EP_ALERT_BAR} bar = HIGH (scores run 0-100) · ADV >= $1M · ATR% <= 15% · MCap >= $500M\n"
            "• Entry: 1-min ORB at 9:31 ET · Stop = ORB low · bracket auto-submitted\n"
            "• Skip if ORB range > 1.5x ATR-14 or ORB high never broken\n"
            "• Day 1: hold full · Day 2+: trail 10/20-SMA · stop floor = Day 1 low\n"
            "• Partial 1/3 Day 3-5; stop → breakeven after partial\n"
            "• 9M Day 2: prior-day-low stop; shape-tag filter (uptrend/pullback)\n"
            "• Safeguards: max 4 open · 2% daily loss · 5-loss circuit breaker\n"
            "_Full doc: EP_TRADING_RULES.md_\n"
            "\n"
            "_Still-working but off-menu: /9m /themes /clusters /spend /rules /eps_"
        )
        await update.message.reply_text(title + "\n" + md_to_html(text), parse_mode=ParseMode.HTML)

    async def _handle_rules(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /rules — EP trading rules summary."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        text = (
            "*EP Trading Rules (Qullamaggie v2)*\n"
            "\n"
            "*Pre-Trade Filters*\n"
            f"• EP Score >= {EP_ALERT_BAR} (HIGH tier, scores run 0-100)\n"
            "• ADV >= $1M · ATR% <= 15% · MCap >= $500M\n"
            "\n"
            "*Entry — Opening Range Breakout*\n"
            "• Opening Range = first 5-min bar (9:30-9:35)\n"
            "• Buy when price breaks above ORB High\n"
            "• Entry price = ORB High · Stop = ORB Low\n"
            "• Skip if ORB range > 1.5x ATR-14 (stop too wide)\n"
            "• Skip if ORB High never broken (no breakout)\n"
            "• Max 3 entry attempts per day\n"
            "\n"
            "*Day 1*\n"
            "• Hold full position through close (no partial)\n"
            "• Hard stop = ORB Low (bar low breach)\n"
            "\n"
            "*Day 2+ Position Management*\n"
            "• Hard stop floor = Day 1 intraday low (never raised)\n"
            "• Trail: 10-SMA if 10 > 20, else 20-SMA\n"
            "• Exit on daily close < effective stop\n"
            "• effective stop = max(hard stop, SMA, breakeven)\n"
            "\n"
            "*Partial Profit (Day 3-5)*\n"
            "• Day 3-4: sell 1/3 if in profit\n"
            "• Day 5: sell 1/3 regardless\n"
            "• After partial: stop floor moves to breakeven\n"
            "\n"
            "Full doc: EP_TRADING_RULES.md"
        )
        await update.message.reply_text(md_to_html(text), parse_mode=ParseMode.HTML)

    async def _handle_trades(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /trades — show live (Alpaca) + paper trade positions and P&L."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        try:
            from core.router import get_agent_url
            import httpx

            url = get_agent_url("market_intelligence")
            if not url:
                await update.message.reply_text("Market agent not available.")
                return

            secret = self._secrets.internal_api_secret
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(
                    f"{url}/trades/summary",
                    headers={"X-Apollo-Secret": secret},
                )
                resp.raise_for_status()
                data = resp.json()

            lines = []

            # ── Live (Alpaca) trades ──
            live = data.get("live")
            if live and not live.get("error"):
                lines.append("*Alpaca Paper Trading*")
                lines.append("")

                # Open positions
                open_pos = live.get("open_positions", [])
                if open_pos:
                    lines.append(f"*Open ({len(open_pos)}):*")
                    for p in open_pos:
                        ticker = p["ticker"]
                        entry = p.get("entry_price")
                        current = p.get("current_price")
                        stop = p.get("stop_price")
                        shares = p.get("remaining_shares", 0)
                        hold = p.get("hold_days", 0)
                        unrealized = p.get("unrealized_pnl", 0)
                        mkt_val = p.get("market_value", 0)
                        realized = p.get("total_pnl", 0)
                        partial = " (partial taken)" if p.get("partial_taken") else ""

                        entry_str = f"${entry:.2f}" if entry else "?"
                        current_str = f"${current:.2f}" if current else "?"
                        pnl_emoji = "🟢" if unrealized > 0 else "🔴" if unrealized < 0 else "⚪"

                        lines.append(
                            f"  {pnl_emoji} *{ticker}* · {hold}d{partial}\n"
                            f"      Entry: {entry_str} → Now: {current_str}\n"
                            f"      {shares:.0f} shares · ${mkt_val:,.0f} position\n"
                            f"      Stop: ${stop:.2f} · Unreal: ${unrealized:+,.2f}"
                        )
                        if realized:
                            lines[-1] += f" · Real: ${realized:+,.2f}"
                    lines.append("")
                else:
                    lines.append("No open positions\n")

                # Last 3 closed
                closed_trades = live.get("recent_closed", [])
                if closed_trades:
                    lines.append("*Last 3 closed:*")
                    for t in closed_trades:
                        pnl = t.get("total_pnl", 0)
                        emoji = "✅" if pnl > 0 else "❌"
                        entry = t.get("entry_price")
                        hold = t.get("hold_days", 0)
                        # the market agent converts a stored score to today's scale
                        # (ep_score_shown); this container cannot import its rubric.
                        score_txt = _ep_score_text(t)
                        # Get exit price from exits JSON
                        exits = t.get("exits", [])
                        if isinstance(exits, str):
                            import json
                            exits = json.loads(exits or "[]")
                        last_exit = exits[-1] if exits else {}
                        exit_price = last_exit.get("price")
                        exit_reason = last_exit.get("reason", "?")

                        entry_str = f"${entry:.2f}" if entry else "?"
                        exit_str = f"${exit_price:.2f}" if exit_price else "?"
                        lines.append(
                            f"  {emoji} *{t['ticker']}* ${pnl:+,.2f} ({hold}d)\n"
                            f"      {entry_str} → {exit_str} · {exit_reason} · score {score_txt}"
                        )
                    lines.append("")

                # Totals
                closed_count = live.get("winners", 0) + live.get("losers", 0)
                lines.append("*Totals:*")
                lines.append(f"  Trades: {live.get('total', 0)} ({live.get('open_count', 0)} open)")
                if closed_count > 0:
                    lines.append(f"  W/L: {live['winners']}/{live['losers']} ({live['win_rate']:.0f}% win)")
                    lines.append(f"  Realized P&L: ${live['realized_pnl']:+,.2f}")
            elif live and live.get("error"):
                lines.append(f"*Alpaca:* error — {live['error']}\n")

            # ── Paper (backtester) trades ──
            paper = data.get("paper")
            if paper and not paper.get("error"):
                has_activity = (paper.get("closed_trades", 0) > 0
                                or paper.get("open_positions", 0) > 0)
                if has_activity:
                    lines.append("")
                    lines.append("━━━━━━━━━━━━━━━━━━━━")
                    lines.append("*Paper Trades (EOD sim)*")
                    lines.append("")

                    # Open positions
                    p_open = paper.get("open_details", [])
                    if p_open:
                        lines.append(f"*Open ({len(p_open)}):*")
                        for p in p_open:
                            ticker = p.get("ticker", "?")
                            entry = p.get("last_entry_price")
                            stop = p.get("stop_price")
                            shares = p.get("remaining_shares", 0)
                            hold = p.get("hold_days", 0)
                            score_txt = _ep_score_text(p)
                            pnl = p.get("total_pnl", 0)
                            pnl_emoji = "🟢" if pnl > 0 else "🔴" if pnl < 0 else "⚪"

                            entry_str = f"${entry:.2f}" if entry else "?"
                            stop_str = f"${stop:.2f}" if stop else "?"
                            lines.append(
                                f"  {pnl_emoji} *{ticker}* · {hold}d\n"
                                f"      Entry: {entry_str} · Stop: {stop_str}\n"
                                f"      {shares:.0f} shares · Score: {score_txt}\n"
                                f"      Unreal P&L: ${pnl:+,.2f}"
                            )
                        lines.append("")
                    else:
                        lines.append("No open positions\n")

                    # Recent closed
                    p_recent = paper.get("recent_trades", [])
                    p_closed_list = [t for t in p_recent if t.get("status") == "closed"]
                    if p_closed_list:
                        def _parse_json_list(raw) -> list:
                            import json
                            try:
                                return json.loads(raw) if isinstance(raw, str) else (raw or [])
                            except Exception:  # loud-ok: optional-parse fallback — a malformed stored attempts blob renders as "no attempts"
                                return []
                        def _attempt_count(entries_raw) -> int:
                            entries = _parse_json_list(entries_raw)
                            if not entries:
                                return 0
                            return max(e.get("attempt", i + 1) for i, e in enumerate(entries))
                        def _fmt_attempts(entries_raw, exits_raw, prefix="      ") -> list:
                            entries = _parse_json_list(entries_raw)
                            exits = _parse_json_list(exits_raw)
                            if not entries:
                                return []
                            out = []
                            e0 = entries[0]
                            ep = e0.get("price", e0.get("entry_price", 0))
                            es = e0.get("stop", e0.get("stop_price", 0))
                            out.append(f"{prefix}ORB entry=${ep:.2f} stop=${es:.2f}")
                            # Two fixes, 2026-08-08, both already made on the market-agent copy
                            # in backtester/tracker.py — this orchestrator-side duplicate still
                            # had both:
                            #  (1) TIME WAS UTC. `[11:16]` slices the stored ISO string raw, so
                            #      a 09:35 ET fill printed as 13:35. `et_hhmm` (shared.dates) is
                            #      the one helper; three surfaces across two containers each had
                            #      this same slice.
                            #  (2) LEGS COLLIDED. A dict keyed on `attempt` dropped the earlier
                            #      leg: a partial profit-take carries no `attempt` (defaults to
                            #      1) and the stop carries an explicit `attempt: 1`, so the stop
                            #      silently overwrote the profit-take — the operator saw a plain
                            #      loss on a trade that had banked money first.
                            exits_by_att: dict = {}
                            for i, ex in enumerate(exits):
                                exits_by_att.setdefault(ex.get("attempt", i + 1), []).append(ex)
                            for e in entries:
                                att = e.get("attempt", "?")
                                in_str = et_hhmm(e.get("time")) or "?"
                                legs = exits_by_att.get(att) or [{}]
                                for j, ex in enumerate(legs):
                                    out_str = et_hhmm(ex.get("time")) or "open"
                                    reason = ex.get("reason", "open")
                                    pnl = ex.get("pnl", 0)
                                    lead = (f"{prefix}#{att} {in_str}→" if j == 0
                                            else f"{prefix}    ↳ ")
                                    out.append(f"{lead}{out_str} ({reason}) ${pnl:+.0f}")
                                if len(legs) > 1:
                                    net = sum(float(x.get("pnl") or 0) for x in legs)
                                    out.append(f"{prefix}    = net ${net:+.0f}")
                            return out
                        lines.append("*Last closed:*")
                        for t in p_closed_list[:3]:
                            pnl = t.get("total_pnl", 0)
                            emoji = "✅" if pnl > 0 else "❌"
                            score_txt = _ep_score_text(t)
                            gap = t.get("gap_pct")
                            gap_str = f" +{gap:.1f}%" if gap else ""
                            num_att = _attempt_count(t.get("entries"))
                            att_str = f" {num_att}x" if num_att > 1 else ""
                            lines.append(
                                f"  {emoji} *{t['ticker']}*{gap_str} score={score_txt}{att_str} "
                                f"${pnl:+,.2f} ({t.get('hold_days', 0)}d)"
                            )
                            lines += _fmt_attempts(t.get("entries"), t.get("exits"))
                        lines.append("")

                    # Totals
                    p_closed_count = paper.get("closed_trades", 0)
                    lines.append("*Totals:*")
                    lines.append(f"  Trades: {paper['total_trades']} ({paper['open_positions']} open)")
                    if p_closed_count > 0:
                        lines.append(f"  W/L: {paper['winners']}/{paper['losers']} ({paper['win_rate']:.0f}% win)")
                        lines.append(f"  Realized P&L: ${paper['realized_pnl']:+,.2f}")
                    skipped = paper.get("skipped", 0)
                    if skipped:
                        lines.append(f"  Filtered: {skipped}")

            if not lines:
                lines.append("No trades yet.")

            await self._reply(update, "\n".join(lines))
        except Exception as e:
            logger.error(f"/trades failed: {e}")
            await update.message.reply_text(f"Error loading trades: {e}")

    # ── Market-intelligence slash commands ───────────────────────────────────

    _MARKET_SLASH_COMMANDS = {
        "/hud", "/ep", "/eps", "/9m", "/themes", "/clusters", "/regime",
    }

    # /ideas front door (ADR 0004): per-strategy buttons, each drilling into the
    # strategy's existing board as an edit-in-place deep-dive. SINGLE source for the
    # keyboard AND the callback task-map so they can never drift (key, label, task).
    # #270's /anticipation (Pradeep anticipation play) is in. No "Stocks in Play" button — the summary's
    # Stocks-in-Play SECTION already shows the substrate (the button just re-showed it); the
    # full board stays reachable via the standalone /watch command. As ADR-0004 Phase 2-5
    # migrate the other detectors into mi_stocks_in_play, each line reads from the substrate.
    _IDEAS_STRATEGIES = [
        ("magna53",  "🎯 MAGNA53",   "/eps"),
        ("9m",       "🏦 9M",        "/9m"),
        ("flags",    "🚩 HTF",       "/htf"),
        ("anticipation", "⏱️ Anticipation", "/anticipation"),
    ]

    # ── S3/F13: single funnel for AgentRequest -> POST {url}/task -> reply ─────
    # This boilerplate used to be hand-copied at 6+ call sites (/setup, /ep,
    # /themes [both branches], /trades, /hud, /ideas, /dispatch_market_slash) and
    # had already diverged: the /themes-arg lookup had NO plain-text retry on a
    # Telegram Markdown-400 (an underscore-heavy theme name -> hard "Error:"
    # reply) while /ideas degraded gracefully. These two helpers are the single
    # source now; callers keep their own site-specific defaults/timeouts/error
    # text, only the POST + the Markdown->plain fallback are shared.
    async def _post_market_task(
        self, task: str, user_id: int, timeout: float = 30, context: Optional[dict] = None,
    ) -> Optional[str]:
        """POST an AgentRequest to the market agent, return the result text.
        `context` rides on the request as-is; the typed slash-command path passes the
        operator origin marker through it (`_dispatch_market_slash`, #312 round 3) and
        nothing else needs to.
        Delegates the actual POST + error handling to `core.router.call_agent`
        (simplify GROUP 3, 2026-07-03 — this used to hand-roll its own
        POST {url}/task + headers, duplicating what call_agent already does for
        the orchestrator). Returns None if the market agent isn't registered
        (caller shows its own "Market agent not available." message — kept out
        of this helper so callers preserve their exact pre-refactor text).
        Raises RuntimeError on transport/HTTP/agent-side failure — every
        existing call site already catches broadly and surfaces
        `f"Error: {e}"`, so this simply funnels into that existing path."""
        from core.router import call_agent
        from shared.models import AgentName, AgentRequest
        from shared.registry import get_agent_url

        if not get_agent_url("market_intelligence"):
            return None

        req = AgentRequest(task=task, context=dict(context or {}), user_id=user_id,
                           conversation_id=str(user_id))
        resp = await call_agent(AgentName.MARKET_INTELLIGENCE, req, timeout=timeout)
        if not resp.success:
            raise RuntimeError(resp.error or "market agent call failed")
        return resp.result or ""

    async def _post_market_task_or_reply(
        self, update: Update, task: str, user_id: int, default_text: str,
        context: Optional[dict] = None,
    ) -> Optional[str]:
        """Second-layer funnel over `_post_market_task` (simplify GROUP 3,
        2026-07-03) — 6 call sites (/ep, /themes [both branches], /trades,
        /hud, /ideas) each pasted the same try/except -> None-check ->
        default-text boilerplate around `_post_market_task`. This sends the
        "Error: {e}" / "Market agent not available." replies itself and
        returns None (caller should return immediately without sending
        anything else); on success it returns the result text — substituted
        with `default_text` if empty — for the caller to send with its own
        formatting (`_reply_with_fallback` + any keyboard). Restores the
        None-check the /hud site had silently dropped (it showed "No
        response." instead of "Market agent not available.")."""
        try:
            result = await self._post_market_task(task, user_id, context=context)
        except Exception as e:
            logger.error(f"{task} failed: {e}")
            await update.message.reply_text(f"Error: {e}")
            return None
        if result is None:
            await update.message.reply_text("Market agent not available.")
            return None
        return result or default_text

    async def _reply_with_fallback(
        self,
        update: Update,
        text: str,
        *,
        reply_markup: Optional[InlineKeyboardMarkup] = None,
    ):
        """Send a market-agent result on the HTML layer, retrying as PLAIN TEXT on a
        Telegram 400. The market agent writes legacy Markdown; it is converted ONCE
        (`md_to_html`, #121 2026-10-01) so an underscore-heavy ticker or theme name no
        longer makes Telegram reject the message in the first place — the retry is now
        the backstop, not the common path, and it strips tags (`to_plain`) rather than
        re-sending raw text with its markers showing. Mirrors /ideas' pre-existing
        degrade-gracefully pattern so every market-slash site gets it, not just the
        ones that happened to add it by hand. Returns the sent Message (callers like
        /hud need the message_id to pin/store).

        The body is split tag-aware AFTER conversion (`_html_chunks`): the market agent holds
        a body under ~3900 chars as Markdown, but the HTML is longer (a `*x*` gains 5), and an
        over-4096 send would be rejected and retried as unformatted words — bold lost, a size-
        dependent regression. The keyboard rides the LAST chunk only (never duplicated) and the
        LAST Message is returned, mirroring `briefing.send_telegram_message`. A body that fits
        is one chunk, so the common path is byte-for-byte the single send it always was."""
        chunks = self._html_chunks(text)
        sent = None
        for idx, html in enumerate(chunks):
            markup = reply_markup if idx == len(chunks) - 1 else None
            try:
                sent = await update.message.reply_text(
                    html, parse_mode=ParseMode.HTML, reply_markup=markup
                )
            except Exception as e:
                logger.warning(f"HTML send failed, retrying plain text: {e}")
                sent = await update.message.reply_text(to_plain(html), reply_markup=markup)
        return sent

    async def _dispatch_market_slash(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Generic handler for all market-intelligence slash commands."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return
        # Extract command + any trailing args. e.g. "/crypto AI" -> task="/crypto AI"
        # so handlers like _handle_crypto_query can route on the category arg.
        # Strip the @botname suffix from the command token only.
        full = (update.message.text or "").strip()
        parts = full.split(maxsplit=1)
        cmd = parts[0].split("@")[0].lower()
        args = parts[1] if len(parts) > 1 else ""
        task = (cmd + " " + args).strip() if args else cmd

        # THE OPERATOR MARKER (#312 round 3, his ruling 2026-11-07 "Close it"): this handler is
        # reached only by a slash command HE TYPED (a CommandHandler, never the LLM — the chat
        # path is `_handle_message` → the orchestrator, whose tool call stamps "chat_tool" over
        # any origin). A market-agent handler that moves a strategy's phase or switch acts on
        # this marker alone and refuses everything else, so `/strategy <id> promote` typed here
        # still moves and the same text from the chat assistant does not.
        from shared.models import ORIGIN_OPERATOR_COMMAND, REQUEST_ORIGIN_KEY
        _ctx = {REQUEST_ORIGIN_KEY: ORIGIN_OPERATOR_COMMAND}
        # 2026-11-19: /trade and /why are book-aware. The paper chat stamps context['book']='paper'
        # (absent = live); /trade ALWAYS (and /why when typed in the paper chat) asks for the answer to be
        # RETURNED so it lands in the chat it was typed in — the agent used to post them itself to the
        # first allowed user's chat. The keyword-router / chat-assistant routes never set these.
        _book = book_for_update(update)
        # Manual trade overrides are real-money tools; paper trades run on their own. In the paper
        # chat they refuse instead of acting on whichever book holds the ticker (his ruling 2026-11-19).
        if _book == BOOK_PAPER and cmd in _LIVE_ONLY_COMMANDS:
            await update.message.reply_text(
                f"{cmd} is not available in the paper chat — paper trades run on their own. "
                "Use it in the main chat for a real-money position.")
            return
        if cmd in ("/trade", "/why"):
            if _book == BOOK_PAPER:
                _ctx["book"] = BOOK_PAPER
            if cmd == "/trade" or _book == BOOK_PAPER:
                _ctx["reply_in_place"] = True
        try:
            result = await self._post_market_task(
                task, update.effective_user.id, context=_ctx)
        except Exception as e:
            logger.error(f"{cmd} failed: {e}")
            result = f"Error: {e}"
        else:
            # None = market agent not registered; "" (result key present but
            # empty) is the deliberate /why, /setup already-delivered signal
            # (body sent through send_telegram_message + inline keyboard) —
            # preserved below so we don't echo a redundant trailer.
            if result is None:
                result = "Market agent not available."

        # Handlers that already delivered the response via Telegram (e.g.
        # /why, /setup — body sent through send_telegram_message + inline
        # keyboard) return result="" so we don't echo a redundant
        # "Lifecycle for X sent." trailer.
        if not result.strip():
            return
        await self._reply(update, result)

    async def _handle_ep_command(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """/ep — all EP alerts in one message (2026-05-29: dropped the summary +
        [View HIGH]/[View MODERATE] drill-down step per operator; the extra tap
        wasn't needed). Renders via the shared EP block (`/eps_detail ALL`).
        (/eps routes here too as a silent alias for back-compat with pinned messages.)"""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        from shared.dates import last_trading_day

        today_str = last_trading_day().isoformat()
        ep_text = await self._post_market_task_or_reply(
            update, f"/eps_detail ALL {today_str}", update.effective_user.id, "No EP data."
        )
        if ep_text is None:
            return

        await self._reply_with_fallback(update, ep_text)

    async def _handle_themes_command(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """/themes — full ecosystem board (ADR 0032); with an arg, two-way
        ticker/theme lookup via /themes_lookup."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        # Two-way lookup: `/themes TICKER` (its themes) or `/themes <name>` (its stocks). With an
        # arg, forward it for the lookup + reply directly (no drill-down buttons); bare `/themes`
        # falls through to the stage-summary below.
        _args = " ".join(context.args).strip() if context.args else ""
        if _args:
            lookup_text = await self._post_market_task_or_reply(
                update, f"/themes_lookup {_args}", update.effective_user.id, "No match."
            )
            if lookup_text is None:
                return
            # S3/F13 fix: this used to send Markdown with no fallback — an
            # underscore-heavy theme name 400'd Telegram and fell straight into
            # a hard "Error: ..." reply. _reply_with_fallback gives it the same
            # plain-text retry /ideas already had.
            await self._reply_with_fallback(update, lookup_text)
            return

        # ADR 0032 (operator 2026-07-14): bare /themes shows the full ecosystem
        # board directly — no stage drill-down buttons. Forwards "/themes" -> the
        # market agent's _handle_theme_query (format_ecosystem_board: ecosystems
        # ranked by boosted D3 score, sub-themes nested). _reply splits across
        # messages since the hierarchical board exceeds Telegram's 4096-char limit.
        board_text = await self._post_market_task_or_reply(
            update, "/themes", update.effective_user.id, "No theme data."
        )
        if board_text is None:
            return
        await self._reply(update, board_text)

    async def _handle_trades_command(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """/trades — compact summary with [Live Positions] [Paper Trades] [Closed Today] buttons."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        from shared.dates import last_trading_day

        today_str = last_trading_day().isoformat()
        book = book_for_update(update)           # paper chat -> the paper book; anywhere else -> live
        book_arg = f" {BOOK_PAPER}" if book == BOOK_PAPER else ""

        # `/trades FIGS` — a TICKER argument (operator 2026-08-08: *"the /trades FIGS command
        # just return /trades"*). This handler HARDCODED the summary task and never read
        # `context.args`, so the ticker was discarded here, in the Telegram layer, before the
        # agent could ever see it. The agent-side routing for `/trades TICKER` was added and
        # verified earlier the same day by calling `execute_task` directly — which passes the
        # string straight through and therefore could not catch this. The command a human types
        # was still broken.
        # ⚠ That is the verify-the-operator-facing-surface rule: the only proof that a command
        # works is the command, not the function behind it.
        _args = getattr(context, "args", None) or []
        _tk = _args[0].strip().upper() if _args else ""
        _arg = _args[0].strip().lower() if _args else ""

        # By STRATEGY (operator 2026-11-24): a typed `/trades breakout` | `breakout_v1` | `ep` |
        # `retired` jumps to that strategy's page. Matched BEFORE the ticker path (the agent says
        # whether the word names a strategy of THIS book; a miss -> the ticker path below, so
        # `/trades FIGS` is unchanged).
        _nav = await self._trades_nav(update.effective_user.id, _arg if re.fullmatch(r"[a-z0-9_]{1,40}", _arg) else "-", book)
        if _nav and _nav.get("match"):
            sid = _nav["match"]
            page = await self._post_market_task_or_reply(
                update, f"/trades_detail strat {sid} summary {today_str}{book_arg}", update.effective_user.id,
                f"No {sid} trades found.",
            )
            if page is not None:
                await self._reply_with_fallback(
                    update, page, reply_markup=_trades_keyboard(today_str, book, nav=_nav, scope=sid))
            return

        if _tk.isalpha() and 2 <= len(_tk) <= 5:
            detail = await self._post_market_task_or_reply(
                update, f"/trades_detail {_tk} {today_str}{book_arg}", update.effective_user.id,
                f"No trades found for {_tk}.",
            )
            if detail is not None:
                # No drill-down keyboard here: those buttons are summary views, and attaching
                # them to a single-ticker answer would offer navigation that ignores the ticker.
                await self._reply_with_fallback(update, detail)
            return

        summary_text = await self._post_market_task_or_reply(
            update, f"/trades_detail summary {today_str}{book_arg}", update.effective_user.id, "No trade data."
        )
        if summary_text is None:
            return

        keyboard = _trades_keyboard(today_str, book, nav=_nav)
        # Any unmatched `_` or `*` in dynamic content (e.g. exit reasons like `stop_hit`)
        # makes Telegram reject the whole message; _reply_with_fallback retries plain
        # text so the user always sees something instead of silence.
        await self._reply_with_fallback(update, summary_text, reply_markup=keyboard)

    async def _trades_nav(self, user_id: int, arg: str, book: str) -> Optional[dict]:
        """The market agent's by-strategy navigation data for `/trades` (JSON): active strategies,
        whether retired ones exist, the skip-rule strategy, and `match` = the strategy `arg` names.
        None on ANY failure (agent unreachable, non-JSON, empty) -> callers use the legacy unscoped
        buttons, so a nav hiccup can never blank /trades."""
        import json
        book_arg = f" {BOOK_PAPER}" if book == BOOK_PAPER else ""
        try:
            raw = await self._post_market_task(f"/trades_detail nav {arg or '-'}{book_arg}", user_id)
            data = json.loads(raw) if raw else None
        except Exception as e:  # loud-ok: display only — legacy buttons are the fallback
            logger.warning(f"/trades nav failed, legacy buttons: {e}")
            return None
        return data if isinstance(data, dict) and data.get("strategies") is not None else None

    async def _handle_hud_command(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """/hud — sends HUD, pins it, and stores the message ID for hourly auto-refresh."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        import httpx
        from shared.registry import get_agent_url

        # url is still needed below for the separate /hud/pin store POST
        # (a different endpoint/payload shape than the AgentRequest funnel).
        url = get_agent_url("market_intelligence")
        if not url:
            await update.message.reply_text("Market agent not available.")
            return

        # #hud parity fix (simplify GROUP 3, 2026-07-03): routing through the shared
        # helper restores the "Market agent not available." reply this site had
        # silently dropped (it fell back to "No response." for BOTH the unregistered
        # case and an empty result, losing the distinction).
        result = await self._post_market_task_or_reply(
            update, "/hud", update.effective_user.id, "No response."
        )
        if result is None:
            return

        # Drill-down buttons: one tap per /hud section. Survive the hourly
        # refresh because editMessageText without reply_markup leaves the
        # existing keyboard intact.
        hud_keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("Regime",    callback_data="hud:regime"),
                InlineKeyboardButton("Themes",    callback_data="hud:themes"),
                InlineKeyboardButton("EP",        callback_data="hud:ep"),
            ],
            [
                InlineKeyboardButton("9M",        callback_data="hud:9m"),
                InlineKeyboardButton("Clusters",  callback_data="hud:clusters"),
                InlineKeyboardButton("Watchlist", callback_data="hud:watchlist"),
            ],
        ])
        sent_msg = await self._reply_with_fallback(update, result, reply_markup=hud_keyboard)

        # Pin the message (shows system notification in chat — expected)
        try:
            await self._app.bot.pin_chat_message(
                update.effective_chat.id, sent_msg.message_id, disable_notification=True
            )
        except Exception as e:
            logger.warning(f"/hud pin failed (non-fatal): {e}")

        # Store IDs in market agent so hourly job can edit the message
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                await client.post(
                    f"{url}/hud/pin",
                    json={"chat_id": update.effective_chat.id, "message_id": sent_msg.message_id},
                    headers={"X-Apollo-Secret": self._secrets.internal_api_secret},
                )
        except Exception as e:
            logger.warning(f"/hud/pin store failed (non-fatal): {e}")

    def _ideas_keyboard(self) -> InlineKeyboardMarkup:
        """Per-strategy drill-down grid for /ideas, built from _IDEAS_STRATEGIES so it
        can't drift from the callback task-map. Each taps to an edit-in-place deep-dive
        (callback ideas:<key>). Mirrors the /hud keyboard pattern."""
        btns = [InlineKeyboardButton(label, callback_data=f"ideas:{key}")
                for key, label, _task in self._IDEAS_STRATEGIES]
        # 3 per row
        rows = [btns[i:i + 3] for i in range(0, len(btns), 3)]
        return InlineKeyboardMarkup(rows)

    async def _handle_ideas_command(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """/ideas — unified trade-ideas front door (substrate Stocks-in-Play + top NAMED
        ideas per strategy) with per-strategy drill-down buttons. On-demand (no pin)."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        result = await self._post_market_task_or_reply(
            update, "/ideas", update.effective_user.id, "No response."
        )
        if result is None:
            return

        await self._reply_with_fallback(update, result, reply_markup=self._ideas_keyboard())

    async def _handle_agents(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /agents — alias for /status."""
        await self._handle_status(update, context)

    async def _handle_status(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /status — system-level health (DB, Redis, agents, market pipeline)."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        from core.router import health_check_all_agents, get_market_pipeline_status
        # return_exceptions=True so a single sub-check raising doesn't kill
        # the entire /status response (2026-05-13 incident: _check_account_mode
        # raised ModuleNotFoundError in orchestrator container that lacks
        # market-agent code; whole /status returned nothing).
        results = await asyncio.gather(
            health_check_all_agents(),
            get_market_pipeline_status(),
            self._check_db(),
            self._check_redis(),
            self._check_claude(),
            self._check_account_mode(),
            return_exceptions=True,
        )
        def _unwrap(idx, default):
            r = results[idx]
            if isinstance(r, BaseException):
                logger.warning(f"/status sub-check {idx} raised: {r!r}")
                return default
            return r

        agent_health = _unwrap(0, {})
        market_status = _unwrap(1, None)
        db_ok, db_err = _unwrap(2, (False, "check failed"))
        redis_ok, redis_err = _unwrap(3, (False, "check failed"))
        claude_ok, claude_err = _unwrap(4, (False, "check failed"))
        account_info = _unwrap(5, ["⚠️ Account check failed"])

        lines = ["*System Status*\n"]

        # Infrastructure
        lines.append("*Infrastructure*")
        lines.append(f"{'🟢' if db_ok else '🔴'} PostgreSQL — {'ok' if db_ok else f'down: {_safe(db_err)} — is Docker running?'}")
        lines.append(f"{'🟢' if redis_ok else '🔴'} Redis — {'ok' if redis_ok else f'down: {_safe(redis_err)} — is Docker running?'}")
        lines.append(f"{'🟢' if claude_ok else '🔴'} Claude API — {'ok' if claude_ok else _safe(claude_err)}")

        # Agents
        lines.append("\n*Agents*")
        agent_hints = {
            "market_intelligence": "restart: bash start.sh",
        }
        for agent_name, (is_healthy, reason) in agent_health.items():
            display = agent_name.replace("_", " ").title()
            if is_healthy:
                lines.append(f"🟢 {display} Agent — running")
            else:
                hint = agent_hints.get(agent_name, "")
                lines.append(f"🔴 {display} Agent — {_safe(reason)}" + (f"\n    {hint}" if hint else ""))

        # Account (paper vs live $, equity)
        if account_info:
            lines.append("")
            lines.append("*Account*")
            for line in account_info:
                lines.append(line)

        # Market pipeline
        if market_status:
            lines.append("")
            lines.append(_format_market_pipeline(market_status))

        # API spend (merged from retired /spend)
        try:
            from core.spend import get_spend_summary
            spend_text = await get_spend_summary()
            if spend_text:
                lines.append("")
                lines.append(spend_text)
        except Exception as e:
            logger.warning(f"Spend section in /status failed (non-fatal): {e}")

        # HTML layer (#121): the spend section carries caller and model ids (ep_grade_judge,
        # claude-opus-5-5) whose underscores 400'd this send with no retry behind it.
        await self._reply_with_fallback(update, "\n".join(lines))

    async def _check_db(self) -> tuple[bool, str]:
        try:
            from core.memory import get_pool
            pool = await get_pool()
            async with pool.acquire() as conn:
                await conn.fetchval("SELECT 1")
            return True, ""
        except Exception as e:  # loud-ok: health probe — the failure IS the return value ((False, reason)), rendered by /status
            return False, str(e)[:120]

    async def _check_redis(self) -> tuple[bool, str]:
        try:
            from core.confirmations import get_redis
            r = await get_redis()
            await r.ping()
            return True, ""
        except Exception as e:  # loud-ok: health probe — the failure IS the return value ((False, reason)), rendered by /status
            return False, str(e)[:120]

    async def _check_claude(self) -> tuple[bool, str]:
        # `anthropic` was never imported here, so any exception reaching the APIStatusError clause
        # raised NameError and /status's Claude probe crashed instead of returning (False, reason)
        # (found 2026-10-03 by the #466 sweep).
        import anthropic
        try:
            from shared.llm_client import make_anthropic
            from shared.secrets import get_secrets
            client = make_anthropic(api_key=get_secrets().anthropic_api_key)
            resp = client.messages.create(
                model=HEALTHCHECK_MODEL,
                # registry: truncation BY DESIGN on this liveness ping
                max_tokens=max_tokens_for("healthcheck"),
                messages=[{"role": "user", "content": "ping"}],
            )
            try:  # #377 cost meter — additive, never alters the health verdict.
                # ORCHESTRATOR container: use core.spend (market-agent's
                # spend_tracker imports agents.market_intelligence.db, which is
                # NOT in the orchestrator image — that import would silently fail).
                from core.spend import log_api_usage
                await log_api_usage(
                    model=HEALTHCHECK_MODEL, caller="healthcheck", response=resp,
                )
            except Exception as _meter_err:
                logger.warning("telegram _check_claude: cost-meter write failed: %s", _meter_err)
            return True, ""
        except anthropic.APIStatusError as e:
            if e.status_code == 529:
                return False, "Overloaded — Anthropic is having an outage, check status.anthropic.com"
            if e.status_code == 401:
                return False, "Invalid API key — check ANTHROPIC_API_KEY in .env"
            if e.status_code == 400 and "credit" in str(e).lower():
                return False, "Out of credits — add credits at console.anthropic.com"
            return False, f"API error {e.status_code}: {str(e)[:100]}"
        except Exception as e:  # loud-ok: health probe — the failure IS the return value ((False, reason)), rendered by /status
            return False, str(e)[:120]

    async def _check_account_mode(self) -> list[str]:
        """Render per-mode account block for /status.

        Calls market-agent's GET /account/status endpoint via HTTP. The
        orchestrator container can't import agents.market_intelligence
        directly (only agents/base.py is bundled per Dockerfile.orchestrator),
        so all account/strategy info routes through the market-agent
        service the same way all other market-side data does.
        """
        import httpx
        from shared.registry import get_agent_url
        from shared.secrets import get_secrets

        url = get_agent_url("market_intelligence")
        if not url:
            return ["⚠️ Account block unavailable — market-agent URL not set"]

        try:
            secret = get_secrets().internal_api_secret
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"{url}/account/status",
                    headers={"X-Apollo-Secret": secret},
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as e:  # loud-ok: in-band — the failure is the returned "⚠️ Account fetch failed" line, rendered by /status
            return [f"⚠️ Account fetch failed: {str(e)[:120]}"]

        if not data.get("live_trading_enabled", False):
            return ["⚪ Trading: DISABLED (LIVE_TRADING_ENABLED=false)"]

        lines: list[str] = []
        for block in data.get("modes", []):
            mode = block.get("mode", "?")
            icon = "📄" if mode == "paper" else "💰"
            label = "PAPER" if mode == "paper" else "LIVE-$ (real money)"
            routed_strats = block.get("routed_strategies", [])
            # Wrap each strategy ID in backticks — IDs like "9m_day2" contain
            # underscores that Telegram MarkdownV1 interprets as italic start
            # markers. Backticks render as monospace AND skip Markdown parsing
            # inside, so any underscore-containing strategy_id is safe.
            if routed_strats:
                routed = " · routed: " + ", ".join(f"`{s}`" for s in routed_strats)
            else:
                routed = " · (no strategies routed)"
            lines.append(f"{icon} *{label}*{routed}")

            account = block.get("account")
            err = block.get("error")
            if account:
                equity = account.get("equity", 0.0)
                buying_power = account.get("buying_power", 0.0)
                lines.append(f"  Equity: ${equity:,.2f}")
                lines.append(f"  Buying power: ${buying_power:,.2f}")
            elif err:
                lines.append(f"  ⚠️ Account fetch failed: {err[:100]}")
            lines.append("")

        while lines and not lines[-1]:
            lines.pop()
        return lines

    async def _handle_memory(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /memory command — show stored memories."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        try:
            user_id = update.effective_user.id
            from core.memory import search_memories
            memories = await search_memories(user_id, limit=20)

            if not memories:
                await update.message.reply_text("No memories stored yet.")
                return

            lines = ["**Your memories**\n"]
            for m in memories:
                lines.append(f"[{m.category}] {m.content}")

            await update.message.reply_text("\n".join(lines))
        except Exception as e:
            logger.error(f"/memory command failed: {e}")
            await update.message.reply_text(f"Error loading memories: {e}")

    async def _handle_spend(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle /spend command — show API spend summary."""
        if not update.effective_user or not self._is_allowed(update.effective_user.id):
            return

        try:
            from core.spend import get_spend_summary
            summary = await get_spend_summary()
            # HTML, not legacy Markdown (#647): the summary carries caller and model ids
            # (ep_grade_judge, claude-opus-5-5) whose underscores 400 a Markdown send.
            from shared.telegram_format import md_to_html
            await update.message.reply_text(md_to_html(summary), parse_mode="HTML")
        except Exception as e:  # loud-ok: in-band — the failure is sent straight back to the operator as "Error fetching spend data"
            await update.message.reply_text(f"Error fetching spend data: {e}")

    # ── Trade callback handler ────────────────────────────────────────────────

    async def _handle_callback_query(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
    ) -> None:
        """Handle inline keyboard button presses (drill-downs)."""
        query = update.callback_query
        if not query or not query.data:
            return

        user_id = query.from_user.id if query.from_user else None
        if user_id not in self._secrets.telegram_allowed_user_ids:
            await query.answer("Unauthorized")
            return

        # Acknowledge immediately — Telegram times out the spinner after ~5s
        await query.answer()

        callback_data = query.data

        # trade_confirm:/trade_skip: branch REMOVED 2026-07-03 (#364/F17): the
        # staged-proposal buttons are gone — that branch imported broker code
        # DIRECTLY into this orchestrator process (execution-seam violation) and
        # wedged trades at 'confirmed' on the creds-less container. A stale
        # button press on an old message now just gets the answer() ack above.
        # themes:* branch REMOVED 2026-07-16 (#473): its only producer (the
        # /themes stage drill-down buttons) died in 393b980; a stale button
        # press on an old message falls through to the `else: pass` below.
        if callback_data.startswith(("eps:", "trades:")):
            await self._handle_drill_down_callback(query, callback_data)

        elif callback_data.startswith("hud:"):
            await self._handle_hud_drill_down(query, callback_data)

        elif callback_data.startswith("ideas:"):
            await self._handle_ideas_drill_down(query, callback_data)

        elif callback_data.startswith("tpromo:"):
            await self._handle_theme_promote_callback(query, callback_data)

        elif callback_data.startswith("ladder:"):
            await self._handle_ladder_callback(query, callback_data)

        else:
            pass  # query already answered above

    # ── Inline keyboard drill-down callbacks ──────────────────────────────────

    async def _handle_drill_down_callback(self, query, callback_data: str) -> None:
        """Handle eps:/trades: drill-down button presses."""
        import httpx
        from shared.models import AgentRequest
        from shared.registry import get_agent_url

        url = get_agent_url("market_intelligence")
        if not url:
            await query.edit_message_text("Market agent not available.")
            return

        # The book rides as a trailing `:paper` token (set by `_trades_keyboard`); a press in the paper
        # chat is paper regardless (an old unsuffixed button there must not flip to the live book).
        book = BOOK_LIVE
        if callback_data.startswith("trades:"):
            if callback_data.endswith(_PAPER_CB_SUFFIX):
                book = BOOK_PAPER
                callback_data = callback_data[: -len(_PAPER_CB_SUFFIX)]
            elif book_for_chat(getattr(getattr(query, "message", None), "chat_id", None)) == BOOK_PAPER:
                book = BOOK_PAPER
        parts = callback_data.split(":", 2)
        prefix = parts[0]  # eps, trades
        # By-strategy buttons (operator 2026-11-24): `trades:st:<id>` (page), `trades:sc:<id>:<date>`
        # (closed), `trades:ss:<id>` (skipped), `trades:sn:<id>:<date>` (scanned). `scope` is the strategy
        # (or `retired`) the in-place keyboard stays scoped to.
        scope: Optional[str] = None
        _strat_views = {"st": "summary", "sc": "closed", "ss": "skipped", "sn": "scanned"}
        if prefix == "trades" and len(parts) > 2 and parts[1] in _strat_views:
            _sid, _, _dt = parts[2].partition(":")
            scope = _sid
            if not re.match(r"\d{4}-\d{2}-\d{2}$", _dt or ""):
                from shared.dates import last_trading_day
                _dt = last_trading_day().isoformat()
            parts = ["trades", "strat", f"{scope} {_strat_views[parts[1]]} {_dt}"]

        # Determine the sub-command task to send to the market agent
        if prefix == "eps":
            tier = parts[1] if len(parts) > 1 else "HIGH"
            date_str = parts[2] if len(parts) > 2 else ""
            task = f"/eps_detail {tier} {date_str}".strip()
        else:  # trades
            view = parts[1] if len(parts) > 1 else "summary"
            date_str = parts[2] if len(parts) > 2 else ""
            task = f"/trades_detail {view} {date_str}".strip()
            if book == BOOK_PAPER:
                if not date_str:       # `trades:summary` / `trades:skipped` carry no date: keep the token positional
                    from shared.dates import last_trading_day
                    date_str = last_trading_day().isoformat()
                task = f"/trades_detail {view} {date_str} {BOOK_PAPER}"
            if scope is not None:          # `view` is "strat", `date_str` the "<id> <view> <date>" tail
                task = f"/trades_detail strat {date_str}" + (f" {BOOK_PAPER}" if book == BOOK_PAPER else "")

        user_id = query.from_user.id if query.from_user else 0
        req = AgentRequest(task=task, user_id=user_id, conversation_id=str(user_id))
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(
                    f"{url}/task",
                    json=req.model_dump(),
                    headers={"X-Apollo-Secret": self._secrets.internal_api_secret},
                )
                resp.raise_for_status()
                result = resp.json().get("result") or "No data."
        except Exception as e:
            logger.error(f"Drill-down callback failed: {e}")
            result = f"Error: {e}"

        # Keep full button set on drill-downs so user can switch views in-place.
        if prefix == "trades":
            from shared.dates import et_today
            today_str = et_today().isoformat()  # ET trading day (UTC date is tomorrow after 8pm ET)
            # By strategy: rebuild the keyboard from the agent's nav data (None -> legacy buttons).
            # An OLD unscoped press (trades:closed:...) keeps its old keyboard, so pinned messages
            # behave as they always did; only the summary / scoped presses get the new ones.
            _is_summary_press = (parts[1] == "summary") if len(parts) > 1 else True
            nav = await self._trades_nav(user_id, "-", book) if (scope is not None or _is_summary_press) else None
            markup = _trades_keyboard(today_str, book, with_summary=True, nav=nav, scope=scope)
        elif prefix == "eps" and parts[1] != "SUMMARY":
            date_str = parts[2] if len(parts) > 2 else ""
            back_data = f"eps:SUMMARY:{date_str}"
            markup = InlineKeyboardMarkup([[InlineKeyboardButton("← Summary", callback_data=back_data)]])
        else:
            markup = None

        await self._edit_or_resend(query, result, markup)

    async def _edit_or_resend(self, query, result: str, markup) -> None:
        """Edit the callback's message in place with `result` on the HTML layer (#121,
        2026-10-01; `result` is the market agent's legacy Markdown, converted ONCE). If the
        edit fails, send it as a NEW HTML message; if that fails too, as plain words —
        covers both edit-failed (message deleted/old) and parse-error cases. Plain text is
        better than silence. Shared by the eps:/trades: and ideas: drill-downs, which had
        two byte-identical copies of this ladder."""
        html = md_to_html(result)
        try:
            await query.edit_message_text(html, parse_mode=ParseMode.HTML, reply_markup=markup)
        except Exception as e:
            logger.warning(f"edit_message_text failed, sending new: {e}")
            try:
                await query.message.reply_text(html, parse_mode=ParseMode.HTML, reply_markup=markup)
            except Exception as _html_err:
                logger.warning("telegram callback reply: HTML send failed, falling back to plain text: %s", _html_err)
                await query.message.reply_text(to_plain(html), reply_markup=markup)

    async def _handle_hud_drill_down(self, query, callback_data: str) -> None:
        """Handle hud: drill-down button presses — sends a new message per section
        so the pinned /hud snapshot stays intact and auto-refreshes."""
        import httpx
        from shared.models import AgentRequest
        from shared.registry import get_agent_url

        url = get_agent_url("market_intelligence")
        if not url:
            await query.message.reply_text("Market agent not available.")
            return

        section = callback_data.split(":", 1)[1]
        task_map = {
            "regime":    "/regime",
            "themes":    "/themes_detail All",
            "ep":        "/eps",
            "9m":        "/9m",
            "clusters":  "/clusters",
            "watchlist": "show watchlist",
        }
        task = task_map.get(section)
        if not task:
            return

        user_id = query.from_user.id if query.from_user else 0
        req = AgentRequest(task=task, user_id=user_id, conversation_id=str(user_id))
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(
                    f"{url}/task",
                    json=req.model_dump(),
                    headers={"X-Apollo-Secret": self._secrets.internal_api_secret},
                )
                resp.raise_for_status()
                result = resp.json().get("result") or "No data."
        except Exception as e:
            logger.error(f"HUD drill-down ({section}) failed: {e}")
            result = f"Error: {e}"

        # Split long sections (the Themes ecosystem board exceeds Telegram's
        # 4096-char limit, #473) — short results stay a single message.
        # Converted FIRST, then split tag-aware (#121): the HTML is longer than the Markdown it
        # came from, and a seam inside a <pre>/<b> would 400 both halves.
        for chunk in self._html_chunks(result):
            try:
                await query.message.reply_text(chunk, parse_mode=ParseMode.HTML)
            except Exception as html_err:
                logger.warning(f"HUD drill-down HTML send failed, retrying plain: {html_err}")
                await query.message.reply_text(to_plain(chunk))

    async def _handle_ideas_drill_down(self, query, callback_data: str) -> None:
        """ideas: drill-down — edit the SAME message in place into a strategy's board
        with a ← Ideas back button; ideas:summary re-renders the front door + restores
        the strategy keyboard. Mirrors _handle_drill_down_callback (edit + back), so the
        operator stays on one message instead of a growing stack."""
        import httpx
        from shared.models import AgentRequest
        from shared.registry import get_agent_url

        url = get_agent_url("market_intelligence")
        if not url:
            await query.edit_message_text("Market agent not available.")
            return

        key = callback_data.split(":", 1)[1]
        task_map = {key: task for key, _label, task in self._IDEAS_STRATEGIES}
        task_map["summary"] = "/ideas"
        task = task_map.get(key)
        if not task:
            return

        user_id = query.from_user.id if query.from_user else 0
        req = AgentRequest(task=task, user_id=user_id, conversation_id=str(user_id))
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(
                    f"{url}/task",
                    json=req.model_dump(),
                    headers={"X-Apollo-Secret": self._secrets.internal_api_secret},
                )
                resp.raise_for_status()
                result = resp.json().get("result") or "No data."
        except Exception as e:
            logger.error(f"ideas drill-down ({key}) failed: {e}")
            result = f"Error: {e}"

        # summary restores the full strategy grid; a deep-dive carries ← Ideas back.
        if key == "summary":
            markup = self._ideas_keyboard()
        else:
            markup = InlineKeyboardMarkup(
                [[InlineKeyboardButton("← Ideas", callback_data="ideas:summary")]]
            )
        await self._edit_or_resend(query, result, markup)

    async def _handle_theme_promote_callback(self, query, callback_data: str) -> None:
        """tpromo: one-tap promote — the 🔭 Emerging-theme synthesis alert's button (operator
        2026-08-17: "is it possible make this even easier like with one-click"); since
        2026-09-12 also the 🧭 judge-named-group alert's button (#651, judge_named_themes.py —
        a second PRODUCER, the same callback and the same resolution path). Forwards the
        short id to the market agent's /promotetheme_id, which resolves it back to the
        candidate name and promotes through the SAME promote_candidate_by_name the typed
        /promotetheme command calls (agent.py) — no promotion logic duplicated here, this is
        delivery-mechanism only. Authorization is the shared gate in _handle_callback_query
        above (this method is only ever reached after that check passes).

        Replies with a NEW message (mirrors _handle_hud_drill_down) rather than editing the
        alert — the alert can carry several candidate buttons (one per cohort) and an edit
        would blow away the OTHER candidates' buttons along with this one's, so a still-open
        candidate must stay tappable after a sibling is promoted."""
        short_id = callback_data.split(":", 1)[1]
        await self._forward_press(query, f"/promotetheme_id {short_id}", "Theme-promote")

    async def _forward_press(self, query, task: str, label: str) -> None:
        """A button press forwarded to the market agent as `task`, with the pressing user's id,
        answered with a NEW message (HTML, then a plain-words retry) — the shared tail of the
        `tpromo:` and `ladder:` callbacks, which each keep their own parsing and validation.
        `label` names the button in the log lines."""
        user_id = query.from_user.id if query.from_user else 0
        try:
            result = await self._post_market_task(task, user_id)
        except Exception as e:
            logger.error(f"{label} callback failed: {e}")
            result = f"Error: {e}"
        if result is None:
            result = "Market agent not available."
        html = md_to_html(result)
        try:
            await query.message.reply_text(html, parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.warning(f"{label} reply HTML send failed, retrying plain: {e}")
            await query.message.reply_text(to_plain(html))

    async def _handle_ladder_callback(self, query, callback_data: str) -> None:
        """ladder:<demote|noaction>:<page id>:<token> — the #312 ladder breach page's two buttons
        (ADR 0022 §1, ruled 2026-11-04: demotion is HIS one click). Same shape as `tpromo:` above:
        this is delivery only. Authorization is the shared gate in `_handle_callback_query` (this
        method is reached only after that check passes); the decision itself — lock the page,
        check the page's own TOKEN (#312 review: the button data is the only thing that carries it,
        so a `/ladder_press` typed by the orchestrator's LLM or anyone else is refused), compare
        the rung it showed with the registry, move ONE rung through
        `strategies/registry.update_strategy` or record No action, audit — runs in the market agent
        (`/ladder_press`, `ladder_press.py`), which also re-checks the pressing user against the
        allowlist. The press is forwarded with the pressing user's id so the audit row names who
        pressed. Replies with a NEW message (mirrors the tpromo path) so the page and its stats stay
        readable above the answer; a second press on a decided page is refused by the market agent,
        not by hiding the buttons."""
        parts = callback_data.split(":")
        token = parts[3] if len(parts) == 4 else ""
        token_ok = 8 <= len(token) <= 64 and token.replace("-", "").replace("_", "").isalnum()
        if len(parts) != 4 or parts[1] not in ("demote", "noaction") or not parts[2].isdigit() or not token_ok:
            logger.warning(f"ladder callback: malformed button data {callback_data!r}")
            await query.message.reply_text("Malformed ladder button — nothing was changed.")
            return
        await self._forward_press(query, f"/ladder_press {parts[1]} {parts[2]} {token}", "Ladder press")

    # ── Confirmation resolution ────────────────────────────────────────────────

    async def _try_resolve_confirmation(
        self,
        user_id: int,
        approved: bool,
        update: Update,
    ) -> bool:
        """
        Try to resolve a pending confirmation with this YES/NO reply.
        Returns True if a confirmation was found and resolved.
        """
        from core.memory import get_pending_confirmations_for_user
        pending = await get_pending_confirmations_for_user(user_id)

        if not pending:
            return False

        # Resolve the most recent pending confirmation
        latest = pending[0]
        confirmation_id = latest["confirmation_id"]

        resolved = await resolve_confirmation(confirmation_id, approved)
        if resolved:
            action = "approved ✅" if approved else "cancelled ❌"
            await update.message.reply_text(f"Action {action}.")
            return True

        return False

    # ── Helpers ───────────────────────────────────────────────────────────────

    async def _reply(self, update: Update, text: str) -> None:
        """Send a reply on the HTML layer, split into ≤4000-char chunks (Telegram's ceiling is
        4096)."""
        for chunk in self._html_chunks(text, strip_headings=True):
            await self._send_chunk(update, chunk)

    @staticmethod
    def _html_chunks(text: str, *, strip_headings: bool = False) -> list[str]:
        """Convert legacy-Markdown `text` to Telegram HTML ONCE, then split TAG-AWARE.

        Order matters (#121, 2026-10-01, the #652 lesson): the HTML is longer than the
        Markdown it came from (every `*x*` gains 5 chars, every `&` four), so splitting the
        Markdown at 4000 and converting each half could put a chunk over Telegram's 4096; and
        a blind split inside a `<pre>`/`<b>` leaves BOTH halves malformed. `chunk_html` closes
        what is open at the seam and reopens it in the next chunk.

        `strip_headings` drops `# ` markers — Telegram doesn't render them (`_reply` always
        did this per chunk; the HUD drill-down never did, so it stays opt-in)."""
        if strip_headings:
            text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
        return chunk_html(md_to_html(text))

    async def _send_chunk(self, update: Update, html: str) -> None:
        """Send one HTML chunk, falling back to plain words if Telegram rejects the markup."""
        try:
            await update.message.reply_text(html, parse_mode=ParseMode.HTML)
        except Exception:
            # Parse error — strip the TAGS (not the underscores) and retry
            try:
                await update.message.reply_text(to_plain(html))
            except Exception as e:
                logger.error(f"Failed to send reply: {e}")

    # The ONE converter — shared/telegram_format.md_to_html. This class used to carry its own
    # near-copy (no code-span stash, no link or backslash-escape handling); #121 is the
    # consolidation. The name stays so callers/tests that reach for `TelegramChannel._md_to_html`
    # keep working.
    _md_to_html = staticmethod(md_to_html)

    async def _send_typing_indicator(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
    ) -> None:
        """Periodically send 'typing...' indicator while processing."""
        chat_id = update.effective_chat.id
        while True:
            try:
                await context.bot.send_chat_action(chat_id=chat_id, action="typing")
            except asyncio.CancelledError:
                return
            except Exception:  # loud-ok: typing-indicator tick — cosmetic, retried at the next interval
                pass  # Non-fatal — skip this tick, try again next interval
            try:
                await asyncio.sleep(TYPING_INTERVAL)
            except asyncio.CancelledError:
                return

    # ── Application setup ─────────────────────────────────────────────────────

    def build_application(self) -> Application:
        """Build and configure the python-telegram-bot Application."""
        # Inject the heartbeat-writing bot so the poll loop emits a liveness
        # signal the market-agent watchdog can monitor (#153). Behaviour is
        # otherwise identical to a default-token ExtBot.
        app = (
            Application.builder()
            .bot(HeartbeatExtBot(self._secrets.telegram_bot_token))
            .build()
        )

        app.add_handler(CommandHandler("start", self._handle_start))
        app.add_handler(CommandHandler("help", self._handle_help))
        app.add_handler(CommandHandler("agents", self._handle_agents))
        app.add_handler(CommandHandler("setup", self._handle_setup))
        app.add_handler(CommandHandler("status", self._handle_status))
        app.add_handler(CommandHandler("spend", self._handle_spend))
        app.add_handler(CommandHandler("rules", self._handle_rules))
        app.add_handler(CommandHandler("trades", self._handle_trades_command))
        # /hud gets a specialized handler — it pins the message and stores the ID
        app.add_handler(CommandHandler("hud", self._handle_hud_command))
        # /ideas — unified trade-ideas front door (summary + per-strategy drill-down buttons)
        app.add_handler(CommandHandler("ideas", self._handle_ideas_command))
        # /ep (primary) + /eps (silent alias for back-compat) and /themes send summary + drill-down
        app.add_handler(CommandHandler("ep", self._handle_ep_command))
        app.add_handler(CommandHandler("eps", self._handle_ep_command))
        app.add_handler(CommandHandler("themes", self._handle_themes_command))
        # Other market-intelligence slash commands — bypass orchestrator LLM.
        # Kept as handlers so old pinned messages and muscle memory still work,
        # but removed from the bot menu to keep the command surface lean.
        for _cmd in ("9m", "clusters", "regime", "pregame", "audit", "crypto", "altseason", "parabolic",
                     "strategy", "watchlist", "why", "setup", "htf", "flags", "flag", "dryrun",
                     "missed", "trade",
                     # 2026-05-22+ new commands — must be registered here AND have a
                     # BotCommand entry above. Missing this list = silent drop in Telegram
                     # (BotCommand only affects autocomplete; CommandHandler is the actual route).
                     "timestop",
                     # 5 shadow entry-technique detectors consolidated into /detectors
                     # (#218, operator command review 2026-06-06).
                     "detectors", "unknownrate",
                     # /breadth retired 2026-06-14 → merged into /regime (operator).
                     "watch", "rubric",
                     # 2026-05-28 #138 operator-confirm commands
                     "partialnow", "syncnow",
                     # 2026-06-09 #254 operator ground-truth corpus
                     "review", "reviews", "spotted",
                     # 2026-06-16 #54 Prong B data-gated-review board
                     "datareviews",
                     # 2026-07-16 #378 cost board (variable LLM + flat subs vs budget)
                     "cost", "credits",
                     # 2026-06-16 #270 anticipation play board (SHADOW, Pradeep)
                     "anticipation",
                     # 2026-08-24 rejection-visibility funnel (/scanned)
                     "scanned",
                     # 2026-06-29 operator one-tap theme promotion (decision-alerts carry the action)
                     "promotetheme",
                     # 2026-09-12 #471 ADR 0032 Phase 3 — one-tap veto / retire of an
                     # auto-promoted ecosystem (the 🆕 alert carries the command)
                     "vetoecosystem",
                     # 2026-06-19 #345 one-command real-money trading halt
                     "pause", "resume",
                     # 2026-10-29 breakout v1 PAPER phase 1 — his grade on a list name (a label, never a gate)
                     "bgrade"):
            app.add_handler(CommandHandler(_cmd, self._dispatch_market_slash))
        app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_message)
        )
        app.add_handler(CallbackQueryHandler(self._handle_callback_query))

        self._app = app
        return app

    async def set_webhook(self, webhook_url: str) -> None:
        """Register the webhook URL with Telegram and set the bot command menu."""
        if self._app is None:
            raise RuntimeError("Application not built yet. Call build_application() first.")
        await self._app.bot.set_webhook(
            url=webhook_url,
            allowed_updates=["message", "callback_query"],
            # #312 review (2026-11-07): Telegram echoes this in X-Telegram-Bot-Api-Secret-Token on
            # every POST; channels/webhooks.py drops any update without it (a forged callback_query
            # from inside the compose network used to pass both allowlist gates).
            secret_token=self._secrets.telegram_webhook_secret_token,
        )
        await self._register_commands()
        logger.info(f"Telegram webhook set to: {webhook_url}")

    async def _register_commands(self) -> None:
        """Register bot commands with BotFather so they appear in the / menu."""
        from telegram import BotCommand
        # AGGRESSIVE CULL 2026-07-20 (operator: "too confusing, remove as many as
        # possible, add back later"). Menu trimmed 33 → 11: safety + core-trade +
        # ONE front door (/hud). All the removed commands' HANDLERS still work if
        # typed (this only hides them from the / menu) — re-adding any is a one-line
        # BotCommand entry. Hidden-but-working: ideas, pregame, watch (/watch all =
        # the mi_stocks_in_play board, operator ruled it garbage), watchlist, setup,
        # themes, promotetheme, why(=setup dup), trade, htf, anticipation, detectors,
        # unknownrate, regime, review, spotted, datareviews,
        # cost, missed, start(=help dup). RS accel / rotation-recovery move back into
        # the evening brief (#492), NOT a new command.
        commands = [
            BotCommand("hud",          "Snapshot: regime, EPs, 9M, themes — the one front door, drill-down buttons"),
            BotCommand("ep",           "EP alerts (MAGNA53 + 9M) — tap to drill down"),
            BotCommand("trades",       "Positions + P&L — tap to drill down"),
            BotCommand("scanned",      "What got rejected today — the funnel, plus who got graded"),
            BotCommand("strategy",     "Strategy registry — phases, KPIs, enable/disable/promote"),
            BotCommand("timestop",     "/timestop TICKER — confirm time-stop exit of 9M Day 2 meanderer"),
            BotCommand("partialnow",   "/partialnow TICKER — operator-confirm immediate partial exit (1/3 sell)"),
            BotCommand("syncnow",      "/syncnow [paper|live] — operator-confirm DB↔broker sync_positions"),
            BotCommand("pause",        "⏸️ HALT all new real-money entries (instant kill switch)"),
            BotCommand("resume",       "▶️ Resume real-money entries after /pause"),
            # #471 ADR 0032 Phase 3 — in the menu because the alert's tappable form is the
            # bare command; an operator who missed the alert can still find it here.
            BotCommand("vetoecosystem", "🚫 Veto an auto-promoting ecosystem (or retire a live auto one)"),
            # #513 (operator-approved 2026-08-02). 32 commands were DISPATCHED but absent from
            # this list, so they worked only if you already knew to type them — the May-2026
            # invisible-command class at 5x the size. Curated, not exhaustive: a 40-item menu is
            # the same overwhelm #513 exists to fix. Aliases deduped (/flag, /reviews,
            # /trade). Continuation surfaces (/watch, /flags) deliberately EXCLUDED —
            # Continuation Flag is phase=deprecated, and it is a FAMILY not a setup (see the
            # SETUP vs FAMILY definition in CLAUDE.md). /positions excluded too: it maps to
            # _handle_watchlist, so its NAME lies — /trades is the real positions+P&L surface.
            BotCommand("crypto",       "Crypto RS — alt-season state + big/small-cap boards"),
            BotCommand("audit",        "/audit <topic> — full backward-check tables on demand"),
            BotCommand("why",          "/why TICKER — one day deep: detection → entry → exit"),
            BotCommand("setup",        "/setup TICKER — every detector hit, dated timeline"),
            BotCommand("regime",       "Market regime + breadth"),
            BotCommand("themes",       "Active themes — what is leading"),
            BotCommand("htf",          "Higher-timeframe flag bases (watch only)"),
            # Breakout v1 PAPER phase 1 (2026-10-29): the nightly list message names the command; in the menu so a
            # missed night can be caught up from here.
            BotCommand("bgrade",       "/bgrade TICKER A+|A|B|C|skip — grade a breakout v1 list name"),
            BotCommand("credits",      "/credits <usd> - record Anthropic balance; bare /credits shows the estimate"),
            BotCommand("status",       "System health + API spend"),
            BotCommand("help",         "Capabilities, rules, command reference"),
        ]
        await self._app.bot.set_my_commands(commands)
        logger.info("Bot commands registered with Telegram")
