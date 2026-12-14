"""COT family — reading the monthly oil agency reports (2026-12-13; operator 2026-12-09: "we need actual news to go
with the price action").

SSoT: docs/setups/cot_family.md ("The oil report read"). On an OPEC Monthly Oil Market Report day and an IEA Oil Market
Report day the news watch reads what the report CHANGED against last month's and ONE model call says bullish / bearish /
neutral for oil, with a short reason. `cot_family` stores it on the news-watch rows (the `fed_read` column, `kind` =
"oil_report") and maps it to the three oil markets through the sign table. Alerts only: no order, no sizing.

WHAT IS READ — news headlines, NOT the report. Both agencies refuse a scripted read (checked 2026-12-13 from a laptop:
opec.org's report page and its PDF, publications.opec.org, and iea.org's report, schedule and event pages all answered
HTTP 403), so the report itself cannot be fetched on release day. The reachable public summary is the day's news
headlines about the report, from the Google News RSS search (https://news.google.com/rss/search, HTTP 200 the same
day; one GET, no key). A headline carries the revision itself ("IEA cuts 2027 oil supply forecast by 1.3M bpd",
"OPEC keeps oil demand growth forecast unchanged"). ⚠ NOT checked from the production server's address: a refusal
there shows as `status = "not read"` with the HTTP code, never as a stance.

Three guards, because a confident stance on nothing would break the 12-09 ruling; each one is a failed read (UNKNOWN):
  1. fewer than MIN_HEADLINES same-day headlines that name the agency;
  2. the model's fourth answer, UNCLEAR ("the headlines do not say how the forecasts changed");
  3. a verdict the model's own reason does not support. The answer ends with a CONFIRM line repeating the verdict
     AFTER the reason; a mismatch discards the answer. Found by the 2026-12-13 replay
     (scripts/probes/_oil_read_1213/): on a three-headline set two of three answers opened "VERDICT: BEARISH" and
     then reasoned that a smaller surplus is bullish. Verdict-first is kept (a reasoning-first prompt was refused by
     the model on 2026-09-29); the confirm line catches the verdict that was written before the thinking.

Pure parsing and the prompt are tested offline on stored feeds (tests/fixtures/cot_oil_read/). The two I/O functions
(`fetch_headlines`, `classify`) are reached only through `cot_family.Io`.
"""
from __future__ import annotations

import html as _html
import logging
import os
import re
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Callable, Optional

from shared.dates import _ET

logger = logging.getLogger(__name__)

NEWS_URL = "https://news.google.com/rss/search"
CALLER = "cot_oil_read"                     # shared/output_ceilings.py + the spend table
STANCES = ("bullish", "bearish", "neutral")
REASON_MAX_CHARS = 320                      # the stored reason: it rides on a Telegram line and a card
MIN_HEADLINES = 5                           # fewer same-day headlines naming the agency = not read (the 12-13 replay:
                                            # a 3-headline set gave a verdict against its own reason 2 times in 3;
                                            # the stored report days carry 10 and 30)
MAX_HEADLINES = 40                          # what one prompt carries (the feed returns up to ~100)
REPORT_NOT_READ = "not read (the agency's site refuses a scripted read)"

# event type -> (the agency as printed, the search words, the pattern a headline must match to count as the agency's)
AGENCIES: dict[str, tuple[str, str, str]] = {
    "OPEC_MOMR": ("OPEC", "OPEC monthly oil market report demand forecast", r"\bOPEC\b"),
    "IEA_OMR": ("IEA", "IEA oil market report demand supply forecast", r"\bIEA\b|International Energy Agency"),
}
# a headline must also be about the oil balance, not a price move or a country story that merely names the agency
_TOPIC = re.compile(r"demand|supply|supplies|forecast|outlook|surplus|deficit|glut|balance|stocks|inventor|output|"
                    r"production|market report|monthly report", re.I)


class OilReadError(RuntimeError):
    """The headlines could not be fetched or read, or the model's answer could not be used."""


def search_params(event_type: str) -> dict:
    """The one request: the agency's search words over the last two days (the day filter is applied to each item)."""
    return {"q": f"{AGENCIES[event_type][1]} when:2d", "hl": "en-US", "gl": "US", "ceid": "US:en"}


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# Parsing (pure)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def parse_feed(xml: str) -> list[dict]:
    """Every item of a Google News RSS answer: [{title, source, published (aware datetime, ET)}], feed order. The
    publisher rides on the title after ' - ' and in <source>; the title is given without it."""
    out = []
    for item in re.findall(r"<item>(.*?)</item>", xml or "", re.S):
        t = re.search(r"<title>(.*?)</title>", item, re.S)
        d = re.search(r"<pubDate>(.*?)</pubDate>", item, re.S)
        if not t or not d:
            continue
        try:
            when = parsedate_to_datetime(d.group(1).strip()).astimezone(_ET)
        except (TypeError, ValueError):
            continue
        src = re.search(r"<source[^>]*>(.*?)</source>", item, re.S)
        source = _html.unescape(src.group(1)).strip() if src else ""
        title = re.sub(r"\s+", " ", _html.unescape(_html.unescape(t.group(1)))).strip()
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3].rstrip()
        if title:
            out.append({"title": title, "source": source, "published": when})
    return out


def pick_headlines(items: list[dict], event_type: str, day: date, now: Optional[datetime] = None) -> list[dict]:
    """The headlines one read is built on: published on `day` (ET) and not after `now`, naming the agency, about the
    oil balance, one per distinct title, oldest first, at most MAX_HEADLINES. A headline from another day is never
    used: yesterday's story is not today's report."""
    agency = re.compile(AGENCIES[event_type][2])
    seen, out = set(), []
    for it in sorted(items, key=lambda x: x["published"]):
        if it["published"].date() != day or (now is not None and it["published"] > now):
            continue
        if not agency.search(it["title"]) or not _TOPIC.search(it["title"]):
            continue
        key = re.sub(r"[^a-z0-9]+", " ", it["title"].lower()).strip()
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out[:MAX_HEADLINES]


def fetch_headlines(day: date, event_type: str, get: Callable, now: Optional[datetime] = None) -> dict:
    """Everything one oil-report read needs: {event_type, day, headlines, sources, documents}. `get(url, params)` ->
    an object with .status_code and .text. Raises OilReadError when the feed does not answer 200 or holds fewer than
    MIN_HEADLINES usable headlines for the day."""
    if event_type not in AGENCIES:
        raise OilReadError(f"no oil report read for event type {event_type}")
    r = get(NEWS_URL, search_params(event_type))
    if r.status_code != 200:
        raise OilReadError(f"the news feed answered {r.status_code}")
    items = parse_feed(r.text)
    picked = pick_headlines(items, event_type, day, now)
    if len(picked) < MIN_HEADLINES:
        raise OilReadError(f"only {len(picked)} headline(s) about the {AGENCIES[event_type][0]} report dated {day} "
                           f"(of {len(items)} in the feed; {MIN_HEADLINES} needed)")
    return {"event_type": event_type, "day": day.isoformat(), "headlines": picked, "sources": [NEWS_URL],
            "documents": {"report": REPORT_NOT_READ, "headlines": f"read ({len(picked)} news headlines of the day)"}}


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# The one model call. Same prompt rules as the Fed read: the VERDICT comes first and the reason after (a
# scratchpad-first prompt was refused by Sonnet 5.5 on 2026-09-29); no tool, so no forced tool_choice.
# ═══════════════════════════════════════════════════════════════════════════════════════════════
SYSTEM = (
    "You read the day's news headlines about a monthly oil market report for a futures research desk and say how the "
    "oil market should take the REPORT.\n"
    "The report has no consensus forecast. What counts is what it CHANGED against last month's report:\n"
    "- world oil demand growth forecasts: raised = bullish for oil, cut = bearish;\n"
    "- supply forecasts (supply outside the producer group, or world supply): raised = bearish, cut = bullish;\n"
    "- the implied balance (the call on the producer group's crude, a surplus or a deficit, stocks): a tighter "
    "balance, a smaller surplus or a bigger deficit = bullish; a looser balance or a bigger surplus = bearish.\n"
    "BULLISH or BEARISH: the stated revisions point that way on balance. NEUTRAL: the headlines say the forecasts "
    "were left unchanged, or the revisions offset. UNCLEAR: the headlines do not say how the forecasts changed "
    "against last month (only output figures, price moves, one country's story, or commentary). Do not guess: "
    "UNCLEAR is the right answer when the revisions are not stated.\n"
    "Use only the headlines given. Ignore a headline about a different agency's report, about the price move itself "
    "or about politics.\n"
    "Answer in exactly this form, the verdict line FIRST and nothing before it:\n"
    "VERDICT: BULLISH | BEARISH | NEUTRAL | UNCLEAR\n"
    "REASON: one or two plain sentences naming the specific revisions that decide it.\n"
    "CONFIRM: the one verdict word your reason supports (an answer whose two verdict words differ is discarded)."
)


def build_prompt(docs: dict) -> str:
    """The user message for one day's headlines."""
    agency = AGENCIES[docs["event_type"]][0]
    out = [f"{agency} monthly oil market report, released {docs['day']}.",
           f"\nNEWS HEADLINES OF THE DAY ABOUT IT ({len(docs['headlines'])}, oldest first):"]
    for h in docs["headlines"]:
        out.append(f"- {h['title']}" + (f" ({h['source']})" if h.get("source") else ""))
    out.append("\nThe report itself is not included.")
    return "\n".join(out)


def parse_answer(text: str) -> tuple[str, str]:
    """(stance, reason) from the model's answer. The FIRST non-empty line must be the verdict line and the LAST the
    confirm line carrying the same word; anything else, and the answer UNCLEAR, is an unusable answer (OilReadError),
    never read as neutral."""
    lines = [ln.strip() for ln in (text or "").strip().splitlines() if ln.strip()]
    if not lines:
        raise OilReadError("the model gave no text answer")
    m = re.fullmatch(r"\**VERDICT\**\s*:\s*\**\s*(BULLISH|BEARISH|NEUTRAL|UNCLEAR)\s*\**\.?", lines[0], re.I)
    if not m:
        raise OilReadError(f"the model's answer did not open with a verdict line: {lines[0][:80]!r}")
    c = re.fullmatch(r"\**CONFIRM\**\s*:\s*\**\s*(BULLISH|BEARISH|NEUTRAL|UNCLEAR)\b.*", lines[-1], re.I) if len(lines) > 1 else None
    if "UNCLEAR" in (m.group(1).upper(), c.group(1).upper() if c else ""):
        raise OilReadError("the headlines do not say how the report's forecasts changed")
    if not c:
        raise OilReadError("the model's answer did not end with a confirm line")
    if c.group(1).upper() != m.group(1).upper():
        raise OilReadError(f"the model's verdict ({m.group(1).upper()}) and its own reason ({c.group(1).upper()}) disagree")
    rest = " ".join(lines[1:-1])
    reason = re.sub(r"^\**REASON\**\s*:\s*", "", rest, flags=re.I).strip()
    reason = reason.replace("`", "'")           # it is printed inside a Telegram code block
    if len(reason) > REASON_MAX_CHARS:          # keep whole sentences
        cut = reason[:REASON_MAX_CHARS]
        end = max(cut.rfind(". "), cut.rfind("; "))
        reason = cut[:end + 1].rstrip(";") if end > REASON_MAX_CHARS // 3 else cut[:-1].rstrip() + "…"
    return m.group(1).lower(), reason


_client = None


def _get_client():
    global _client
    if _client is None:
        from shared.llm_client import make_async_anthropic
        _client = make_async_anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
    return _client


async def classify(docs: dict, client=None) -> dict:
    """ONE model call for one day's headlines -> {stance, reason, model, input_tokens, output_tokens}. Raises on any
    failure (client error, truncation, refusal, no verdict line, UNCLEAR): the caller records it on the row."""
    from shared.llm_models import COT_OIL_REPORT_READ_MODEL
    from shared.llm_response import first_text, is_truncated, usage_tokens
    from shared.output_ceilings import max_tokens_for
    resp = await (client or _get_client()).messages.create(
        model=COT_OIL_REPORT_READ_MODEL,
        max_tokens=max_tokens_for(CALLER),
        system=SYSTEM,
        messages=[{"role": "user", "content": build_prompt(docs)}],
    )
    from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
    await log_anthropic_call_safe(model=COT_OIL_REPORT_READ_MODEL, caller=CALLER, response=resp)
    if is_truncated(resp):
        raise OilReadError("the model's answer was cut off at its output ceiling")
    stance, reason = parse_answer(first_text(resp))
    usage = usage_tokens(resp) or {}
    return {"stance": stance, "reason": reason, "model": COT_OIL_REPORT_READ_MODEL,
            "input_tokens": int(usage.get("input_tokens") or 0), "output_tokens": int(usage.get("output_tokens") or 0)}


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# The stored read (`mi_cot_news_watch.fed_read` with kind = "oil_report", and on an alert's news item)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _what(event_type: str) -> str:
    return f"{AGENCIES[event_type][0]} monthly report"


def read_ok(event_type: str, docs: dict, answer: dict, now: datetime) -> dict:
    n = len(docs.get("headlines") or [])
    head = f"{_what(event_type)} read {answer['stance'].upper()} from {n} news headlines"
    text = f"{head}: {answer['reason']}".rstrip(": ")
    if not text.endswith("."):
        text += "."
    text += " The report itself was not read."
    # `text` = the full sentence (the card; once per Telegram message); `line` = the short form each market's line carries
    return {"kind": "oil_report", "status": "ok", "stance": answer["stance"], "reason": answer["reason"],
            "documents": dict(docs.get("documents") or {}), "sources": list(docs.get("sources") or []),
            "headlines": [h["title"] for h in (docs.get("headlines") or [])][:MAX_HEADLINES],
            "model": answer.get("model"), "read_at": now.astimezone(_ET).isoformat(), "text": text, "line": head}


def read_failed(event_type: str, error: str, now: datetime, documents: Optional[dict] = None) -> dict:
    """A read that did not happen: visible on the row, and never a stance."""
    text = f"{_what(event_type)} not read ({error[:120]})".replace("`", "'")
    return {"kind": "oil_report", "status": "not read", "stance": None, "reason": "", "error": error[:200],
            "documents": dict(documents or {}), "read_at": now.astimezone(_ET).isoformat(), "text": text, "line": text}
