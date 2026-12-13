"""COT family — reading the Fed decision itself (#727 part 6, operator 2026-12-09: "we need actual news to go with the
price action. We need to interpret Fed action in this case").

SSoT: docs/setups/cot_family.md ("The Fed read"). On an FOMC decision day and on a Fed-minutes release day the news
watch reads the Fed's own documents from federalreserve.gov and ONE model call says hawkish / dovish / neutral, with a
short reason. `cot_family` stores it on the news-watch rows (`fed_read`) and maps it to each market through the same
sign table every other release uses. Alerts only: no order, no sizing.

DOCUMENTS (public, federalreserve.gov; URL patterns read off the site 2026-12-13):
  the meetings page   /monetarypolicy/fomccalendars.htm         (which statements / minutes exist, and their dates)
  statement           /newsevents/pressreleases/monetary<YYYYMMDD>a.htm       (14:00 ET on the decision day)
  projections         /monetarypolicy/fomcprojtabl<YYYYMMDD>.htm              (14:00 ET; only some meetings; its
                      Table 1 carries the PRIOR projection's medians itself, so no second read is needed)
  minutes             /monetarypolicy/fomcminutes<MEETING YYYYMMDD>.htm       (14:00 ET, about three weeks later)
  press conference    /mediacenter/files/FOMCpresconf<YYYYMMDD>.pdf is the only official text, and it is NOT there on
                      the day: for the meetings of 2026-09-16, 10-28 and 12-09 it was posted 8, 13 and 1 days later
                      (Last-Modified read 2026-12-13). No dependable same-day source: the read says so.

Pure parsing and the prompt are tested offline on stored Fed pages (tests/fixtures/cot_fed_read/). The two I/O
functions (`fetch_documents`, `classify`) are reached only through `cot_family.Io`.
"""
from __future__ import annotations

import difflib
import html as _html
import logging
import os
import re
from datetime import date, datetime
from typing import Callable, Optional

from shared.dates import _ET

logger = logging.getLogger(__name__)

FED_BASE = "https://www.federalreserve.gov"
CALENDAR_URL = FED_BASE + "/monetarypolicy/fomccalendars.htm"
CALLER = "cot_fed_read"                     # shared/output_ceilings.py + the spend table
STANCES = ("hawkish", "dovish", "neutral")
PRESS_CONFERENCE_NOT_READ = "not read (the official transcript is posted a day or more after the meeting)"
REASON_MAX_CHARS = 320                      # the stored reason: it rides on a Telegram line and a card
MINUTES_MAX_CHARS = 30000                  # the policy discussion of one meeting's minutes runs 15-25k characters
MINUTES_LAG = (14, 35)                      # minutes come out about three weeks (21 days) after their meeting
MINUTES_MAX_AGE_DAYS = 3                    # a minutes page released more than this before the day is not "today's"


class FedReadError(RuntimeError):
    """A Fed document could not be fetched or read, or the model's answer could not be used."""


def statement_url(day: date) -> str:
    return f"{FED_BASE}/newsevents/pressreleases/monetary{day:%Y%m%d}a.htm"


def projections_url(day: date) -> str:
    return f"{FED_BASE}/monetarypolicy/fomcprojtabl{day:%Y%m%d}.htm"


def minutes_url(meeting: date) -> str:
    return f"{FED_BASE}/monetarypolicy/fomcminutes{meeting:%Y%m%d}.htm"


def press_conference_url(day: date) -> str:
    return f"{FED_BASE}/mediacenter/files/FOMCpresconf{day:%Y%m%d}.pdf"


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# Parsing (pure)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _text(fragment: str) -> str:
    """Tags out, entities decoded, whitespace folded."""
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", fragment, flags=re.S | re.I)
    s = re.sub(r"<!--.*?-->", " ", s, flags=re.S)
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _ymd(s: str) -> date:
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def parse_calendar(page: str) -> dict:
    """The meetings page: {statements: [decision days with a statement, ascending], projections: [days],
    minutes: {meeting day: release day}}. A statement is the link labelled HTML under "Statement:" — the page also
    links other press releases under the same file pattern (the 2025-08-22 longer-run goals statement), which are not
    meeting statements and are not taken."""
    st = sorted({_ymd(m) for m in re.findall(r'pressreleases/monetary(\d{8})a\.htm"\s*>\s*HTML\s*<', page)})
    pr = sorted({_ymd(m) for m in re.findall(r"/monetarypolicy/fomcprojtabl(\d{8})\.htm", page)})
    mins: dict[date, date] = {}
    for m in re.finditer(r'/monetarypolicy/fomcminutes(\d{8})\.htm"[^(]{0,200}\(\s*Released\s+([A-Za-z]+ \d{1,2}, \d{4})', page, re.S):
        try:
            mins[_ymd(m.group(1))] = datetime.strptime(m.group(2), "%B %d, %Y").date()
        except ValueError:
            continue
    if not st:
        raise FedReadError("the Fed meetings page lists no statement (the page changed)")
    return {"statements": st, "projections": pr, "minutes": mins}


def parse_statement(page: str) -> list[str]:
    """The statement's paragraphs, in order: everything in the release's article up to the media-inquiries line,
    without the date / title / release-time head."""
    a = page.find('<div id="article"')
    if a < 0:
        raise FedReadError("statement page: no article block (the page changed)")
    body = page[a:]
    end = min([i for i in (body.find("For media inquiries"), body.find("Implementation Note issued"),
                           body.find("Last Update")) if i > 0] or [len(body)])
    out = []
    # a paragraph runs to the next <p>, its own </p> or the end of its block: the release-time <p> is left unclosed
    # on the Fed's page, and a pair-wise match would swallow the statement's first paragraph with it
    for m in re.finditer(r"<p\b([^>]*)>(.*?)(?=<p\b|</p>|</div>)", body[:end], re.S | re.I):
        if re.search(r'class="[^"]*(article__time|releaseTime)', m.group(1)):
            continue
        t = _text(m.group(2))
        if t and not t.lower().startswith(("for release at", "share")):
            out.append(t)
    if not out:
        raise FedReadError("statement page: no paragraph found (the page changed)")
    return out


def statement_diff(prior: list[str], now: list[str]) -> dict:
    """Sentence-level changes between two statements: {added, removed, unchanged}. Sentences, not paragraphs: a
    statement keeps most of a paragraph and changes one clause."""
    def sentences(paras):
        # not after a single capital initial ("Lisa D. Cook")
        return [s.strip() for p in paras for s in re.split(r"(?<![ ][A-Z]\.)(?<=[.;])\s+(?=[A-Z])", p) if s.strip()]
    a, b = sentences(prior), sentences(now)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    added, removed, same = [], [], 0
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            same += i2 - i1
        else:
            removed += a[i1:i2]
            added += b[j1:j2]
    return {"added": added, "removed": removed, "unchanged": same}


_SEP_VARIABLES = ("Change in real GDP", "Unemployment rate", "PCE inflation", "Core PCE inflation", "Federal funds rate")


def parse_projections(page: str) -> dict:
    """Table 1 of the projection materials: {columns: ['2026', ..., 'Longer run'], rows: [{variable, median: [...],
    prior_label: 'September projection', prior: [...]}]} — the MEDIAN block only (the first columns)."""
    for tm in re.finditer(r"<table\b.*?</table>", page, re.S | re.I):
        rows = [[_text(c) for c in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", r, re.S | re.I)]
                for r in re.findall(r"<tr\b[^>]*>(.*?)</tr>", tm.group(0), re.S | re.I)]
        if len(rows) < 4 or not rows[0] or not any(c.startswith("Median") for c in rows[0]):
            continue
        groups = max(1, sum(1 for c in rows[0][1:] if c))          # Median / Central Tendency / Range
        n = len(rows[1]) // groups
        cols = rows[1][:n]
        out, cur = [], None
        for r in rows[2:]:
            if len(r) < 1 + n:
                continue
            name = re.sub(r"\s*\d+$", "", r[0]).strip()            # a footnote mark rides on the name
            if name in _SEP_VARIABLES:
                cur = {"variable": name, "median": r[1:1 + n], "prior_label": None, "prior": None}
                out.append(cur)
            elif cur is not None and name.lower().endswith("projection") and cur["prior"] is None:
                cur["prior_label"], cur["prior"] = name, r[1:1 + n]
        if out:
            return {"columns": cols, "rows": out}
    raise FedReadError("projections page: no median table found (the page changed)")


def projections_lines(proj: dict) -> list[str]:
    """'Federal funds rate — median 2026 4.1 (was 4.1), 2027 4.6 (was 4.1), ...' one line per variable."""
    out = []
    for r in proj["rows"]:
        bits = []
        for i, c in enumerate(proj["columns"]):
            now = r["median"][i] if i < len(r["median"]) else ""
            was = r["prior"][i] if r.get("prior") and i < len(r["prior"]) else ""
            if now:
                bits.append(f"{c} {now}" + (f" (was {was})" if was else ""))
        label = f" vs the {r['prior_label']}" if r.get("prior_label") else ""
        out.append(f"{r['variable']} — median{label}: " + ", ".join(bits))
    return out


_MINUTES_START = ("Participants' Views on Current Conditions", "Policymakers' Discussion of Current Conditions",
                  "Participants' Views")
_MINUTES_END = ("Voting for this action", "Notation Vote", "Attendance")


def parse_minutes(page: str) -> dict:
    """{title, text}: the policy discussion of the minutes (from the participants' / policymakers' discussion heading
    through the committee's policy action), capped at MINUTES_MAX_CHARS. The staff reviews before it are left out; a
    page with no such heading gives its whole text, capped (`section` says which)."""
    a = page.find('id="article"')
    if a < 0:
        raise FedReadError("minutes page: no article block (the page changed)")
    body = page[a:]
    end = body.find("Last Update")
    paras = [t for t in (_text(m) for m in re.findall(r"<(?:p|h[2-5])\b[^>]*>(.*?)</(?:p|h[2-5])>",
                                                      body[:end if end > 0 else len(body)], re.S | re.I)) if t]
    if len(paras) < 5:
        raise FedReadError("minutes page: no text found (the page changed)")
    title = " ".join(paras[:2])[:160]
    start = next((i for i, p in enumerate(paras) if p.startswith(_MINUTES_START)), None)
    stop = next((i for i, p in enumerate(paras) if p.startswith(_MINUTES_END) and (start is None or i > start)), len(paras))
    section = "policy discussion" if start is not None else "whole page"
    text = "\n".join(paras[start if start is not None else 0:stop])
    return {"title": title, "section": section, "text": text[:MINUTES_MAX_CHARS], "truncated": len(text) > MINUTES_MAX_CHARS}


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# The documents of one day (I/O through `get`: url -> an object with .status_code and .text)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _page(get: Callable, url: str, what: str, missing_ok: bool = False) -> Optional[str]:
    r = get(url)
    if r.status_code == 404 and missing_ok:
        return None
    if r.status_code != 200:
        raise FedReadError(f"{what}: federalreserve.gov answered {r.status_code}")
    return r.text


def fetch_documents(day: date, event_type: str, get: Callable, pause: Callable[[float], None] = lambda s: None,
                    known_meetings: tuple = ()) -> dict:
    """Everything one Fed read needs, parsed. FOMC: the day's statement (required; its URL needs only the date), the
    previous meeting's statement (for the diff), the projections when the meeting published them. FED_MINUTES: the
    minutes released on the day (required) and that meeting's statement as context. Raises FedReadError when the
    REQUIRED document is missing; everything else that fails is named in `documents` and the read goes on.
    The meetings page is a helper, never a gate: it names the previous meeting and the minutes' release day. When it
    cannot be read (or does not show today's minutes yet) `known_meetings` (decision days we hold in a table) stands in:
    the previous meeting = the newest earlier one; the minutes = those of the meeting MINUTES_LAG days back, taken
    when their page answers 200."""
    docs = {"event_type": event_type, "day": day.isoformat(), "sources": [],
            "documents": {"press_conference": PRESS_CONFERENCE_NOT_READ}}
    status = docs["documents"]
    cal, cal_error = None, ""
    try:
        cal = parse_calendar(_page(get, CALENDAR_URL, "the Fed meetings page"))
        docs["sources"].append(CALENDAR_URL)
    except Exception as e:  # loud-ok: named on the row (`documents.meetings_page`); the table of known days stands in
        cal_error = f"{type(e).__name__}: {e}"[:120]
        status["meetings_page"] = f"not read: {cal_error}"
    meetings = sorted(set((cal or {}).get("statements") or ()) | set(known_meetings))
    if event_type == "FOMC":
        pause(1.0)
        page = _page(get, statement_url(day), "the statement", missing_ok=True)
        if page is None:
            raise FedReadError(f"no statement is posted for {day} (federalreserve.gov answered 404)")
        docs["statement"] = parse_statement(page)
        docs["sources"].append(statement_url(day))
        status["statement"] = "read"
        prior = max((d for d in meetings if d < day), default=None)
        docs["prior_day"] = prior.isoformat() if prior else None
        try:
            if prior is None:
                raise FedReadError("no earlier meeting is known" + (f" (the meetings page: {cal_error})" if cal_error else ""))
            pause(1.0)
            docs["prior_statement"] = parse_statement(_page(get, statement_url(prior), "the previous statement"))
            docs["diff"] = statement_diff(docs["prior_statement"], docs["statement"])
            docs["sources"].append(statement_url(prior))
            status["prior_statement"] = f"read ({prior})"
        except Exception as e:  # loud-ok: named on the row; the read goes on without the diff
            status["prior_statement"] = f"not read: {type(e).__name__}: {e}"[:160]
        try:
            pause(1.0)
            page = _page(get, projections_url(day), "the projections", missing_ok=True)
            if page is None:
                status["projections"] = "none published for this meeting"
            else:
                docs["projections"] = parse_projections(page)
                docs["sources"].append(projections_url(day))
                status["projections"] = "read"
        except Exception as e:  # loud-ok: named on the row; the read goes on without the projections
            status["projections"] = f"not read: {type(e).__name__}: {e}"[:160]
    elif event_type == "FED_MINUTES":
        del status["press_conference"]
        listed = [(rel, mtg) for mtg, rel in ((cal or {}).get("minutes") or {}).items()
                  if 0 <= (day - rel).days <= MINUTES_MAX_AGE_DAYS]
        page, meeting = None, None
        if listed:
            meeting = max(listed)[1]
            pause(1.0)
            page = _page(get, minutes_url(meeting), "the minutes")
        else:       # the page does not list today's release (or was not read): the meeting about three weeks back
            lo, hi = MINUTES_LAG
            for cand in sorted((d for d in meetings if lo <= (day - d).days <= hi), reverse=True):
                pause(1.0)
                page = _page(get, minutes_url(cand), "the minutes", missing_ok=True)
                if page is not None:
                    meeting = cand
                    break
        if page is None:
            raise FedReadError(f"no minutes found for {day}" + (f" (the meetings page: {cal_error})" if cal_error
                                                                 else " (the meetings page lists none released today)"))
        docs["minutes"] = parse_minutes(page)
        docs["meeting_day"] = meeting.isoformat()
        docs["sources"].append(minutes_url(meeting))
        status["minutes"] = (f"read (meeting of {meeting}, {docs['minutes']['section']}"
                             + ("" if listed else "; found by date, not on the meetings page") + ")")
        try:
            pause(1.0)
            docs["statement"] = parse_statement(_page(get, statement_url(meeting), "that meeting's statement"))
            docs["sources"].append(statement_url(meeting))
            status["meeting_statement"] = "read"
        except Exception as e:  # loud-ok: named on the row; context only
            status["meeting_statement"] = f"not read: {type(e).__name__}: {e}"[:160]
    else:
        raise FedReadError(f"no Fed read for event type {event_type}")
    return docs


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# The one model call. Prompt rules from this repo's history: the VERDICT comes first and the reason after (a
# scratchpad-first prompt was refused by Sonnet 5.5 on 2026-09-29); no tool, so no forced tool_choice
# (Opus 5.5 rejects it).
# ═══════════════════════════════════════════════════════════════════════════════════════════════
SYSTEM = (
    "You read Federal Reserve documents for a futures research desk and say how the market should take them.\n"
    "Judge the documents AS A WHOLE against what was expected going in: HAWKISH (tighter policy or a higher rate path "
    "than expected, more concern about inflation), DOVISH (easier policy or a lower rate path than expected, more "
    "concern about growth or jobs) or NEUTRAL (no meaningful shift, or the shifts offset).\n"
    "What counts as the surprise: the decided rate against the forecast rate when one is given (a decision that "
    "matches the forecast is not itself a surprise); what the statement ADDS, DROPS or rewords against the previous "
    "statement; dissents and which way they lean; and how the projection medians moved against the previous "
    "projections, the federal funds rate path first. For meeting minutes: whether the discussion leans tighter or "
    "easier than the statement the market already has.\n"
    "Use only the text given. Do not guess at a press conference or at anything not shown.\n"
    "Answer in exactly this form, the verdict line FIRST and nothing before it:\n"
    "VERDICT: HAWKISH | DOVISH | NEUTRAL\n"
    "REASON: one or two plain sentences naming the specific changes that decide it."
)


def build_prompt(docs: dict, rate_text: str = "") -> str:
    """The user message for one document set."""
    out = []
    if docs["event_type"] == "FOMC":
        out.append(f"FOMC decision of {docs['day']}.")
        out.append(f"Rate against forecast: {rate_text}" if rate_text else "Rate against forecast: no forecast available.")
        out.append("\nTHE STATEMENT:\n" + "\n".join(docs["statement"]))
        if docs.get("diff") is not None:
            d = docs["diff"]
            out.append(f"\nCHANGES AGAINST THE PREVIOUS STATEMENT ({docs.get('prior_day')}):")
            out.append("Added or reworded:\n" + ("\n".join(f"+ {s}" for s in d["added"]) or "(nothing)"))
            out.append("Dropped:\n" + ("\n".join(f"- {s}" for s in d["removed"]) or "(nothing)"))
            out.append(f"Unchanged sentences: {d['unchanged']}")
        else:
            out.append("\nThe previous statement could not be read: judge the statement on its own words.")
        if docs.get("projections"):
            out.append("\nPROJECTION MEDIANS (this meeting, with the previous projection in brackets):\n"
                       + "\n".join(projections_lines(docs["projections"])))
        else:
            out.append("\nNo projections were published with this decision.")
        out.append("\nThe press conference is not included.")
    else:
        out.append(f"Minutes of the FOMC meeting of {docs.get('meeting_day')}, released {docs['day']}.")
        if docs.get("statement"):
            out.append("\nTHE STATEMENT OF THAT MEETING (already known to the market):\n" + "\n".join(docs["statement"]))
        out.append("\nTHE MINUTES (" + docs["minutes"]["section"] + "):\n" + docs["minutes"]["text"])
    return "\n".join(out)


def parse_answer(text: str) -> tuple[str, str]:
    """(stance, reason) from the model's answer. The FIRST non-empty line must be the verdict line; anything else is
    an unusable answer (FedReadError), never read as neutral."""
    lines = [ln.strip() for ln in (text or "").strip().splitlines() if ln.strip()]
    if not lines:
        raise FedReadError("the model gave no text answer")
    m = re.fullmatch(r"\**VERDICT\**\s*:\s*\**\s*(HAWKISH|DOVISH|NEUTRAL)\s*\**\.?", lines[0], re.I)
    if not m:
        raise FedReadError(f"the model's answer did not open with a verdict line: {lines[0][:80]!r}")
    rest = " ".join(lines[1:])
    reason = re.sub(r"^\**REASON\**\s*:\s*", "", rest, flags=re.I).strip()
    reason = reason.replace("`", "'")           # it is printed inside a Telegram code block
    if len(reason) > REASON_MAX_CHARS:          # the 12-13 replay's reasons ran 3-5 sentences: keep whole sentences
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


async def classify(docs: dict, rate_text: str = "", client=None) -> dict:
    """ONE model call for one document set -> {stance, reason, model, input_tokens, output_tokens}. Raises on any
    failure (client error, truncation, refusal, an answer with no verdict line): the caller records it on the row."""
    from shared.llm_models import COT_FED_READ_MODEL
    from shared.llm_response import first_text, is_truncated, usage_tokens
    from shared.output_ceilings import max_tokens_for
    resp = await (client or _get_client()).messages.create(
        model=COT_FED_READ_MODEL,
        max_tokens=max_tokens_for(CALLER),
        system=SYSTEM,
        messages=[{"role": "user", "content": build_prompt(docs, rate_text)}],
    )
    from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
    await log_anthropic_call_safe(model=COT_FED_READ_MODEL, caller=CALLER, response=resp)
    if is_truncated(resp):
        raise FedReadError("the model's answer was cut off at its output ceiling")
    stance, reason = parse_answer(first_text(resp))
    usage = usage_tokens(resp) or {}
    return {"stance": stance, "reason": reason, "model": COT_FED_READ_MODEL,
            "input_tokens": int(usage.get("input_tokens") or 0), "output_tokens": int(usage.get("output_tokens") or 0)}


# ═══════════════════════════════════════════════════════════════════════════════════════════════
# The stored read (`mi_cot_news_watch.fed_read`, and `fed_read` on an alert's news item)
# ═══════════════════════════════════════════════════════════════════════════════════════════════
def _what_was_read(event_type: str, documents: dict) -> str:
    if event_type == "FED_MINUTES":
        return "Fed minutes"
    parts = ["statement"] + (["projections"] if documents.get("projections") == "read" else [])
    return "Fed " + " and ".join(parts)


def read_ok(event_type: str, docs: dict, answer: dict, now: datetime) -> dict:
    documents = dict(docs.get("documents") or {})
    head = f"{_what_was_read(event_type, documents)} read {answer['stance'].upper()}"
    text = f"{head}: {answer['reason']}".rstrip(": ")
    if not text.endswith("."):
        text += "."
    if event_type == "FOMC":
        text += " Press conference not read."
    # `text` = the full sentence (the card; once per Telegram message); `line` = the short form each market's line carries
    return {"status": "ok", "stance": answer["stance"], "reason": answer["reason"], "documents": documents,
            "sources": list(docs.get("sources") or []), "model": answer.get("model"),
            "read_at": now.astimezone(_ET).isoformat(), "text": text,
            "line": head}


def read_failed(event_type: str, error: str, now: datetime, documents: Optional[dict] = None) -> dict:
    """A read that did not happen: visible on the row, and never a stance."""
    what = "Fed minutes" if event_type == "FED_MINUTES" else "Fed statement"
    text = f"{what} not read ({error[:120]})".replace("`", "'")
    return {"status": "not read", "stance": None, "reason": "", "error": error[:200],
            "documents": dict(documents or {}), "read_at": now.astimezone(_ET).isoformat(), "text": text, "line": text}
