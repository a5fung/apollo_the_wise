"""COT family — the Fed read (#727 part 6, 2026-12-13): on an FOMC decision day and a Fed-minutes day the Fed's own
documents are read as hawkish / dovish / neutral and that read is the news class.

Offline: the fixtures under tests/fixtures/cot_fed_read/ are federalreserve.gov pages (public), fetched 2026-12-13 and
trimmed to their article block; every network and model call here is a fake.
"""
import asyncio
import re
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from agents.market_intelligence import cot_family as cf
from agents.market_intelligence import cot_fed_read as fr
from shared.dates import _ET
from tests.test_cot_family import (AFTER_CLOSE, WED, FakeIo, _daily_io, _fx, _no_real_send, _run, _t,  # noqa: F401
                                   bars_to)

FIX = Path(__file__).resolve().parent / "fixtures" / "cot_fed_read"
FED_DAY, PRIOR, MINUTES_DAY = date(2026, 12, 9), date(2026, 10, 28), date(2026, 11, 18)
PAGES = {
    fr.CALENDAR_URL: "fomccalendars.htm",
    fr.statement_url(FED_DAY): "monetary20261209a.htm",
    fr.statement_url(PRIOR): "monetary20261028a.htm",
    fr.projections_url(FED_DAY): "fomcprojtabl20261209.htm",
    fr.minutes_url(PRIOR): "fomcminutes20261028.htm",
}


def _get(missing=(), broken=()):
    """A fake federalreserve.gov: the fixture pages, 404 for anything else."""
    calls = []

    def get(url):
        calls.append(url)
        if url in broken:
            return SimpleNamespace(status_code=503, text="")
        if url in missing or url not in PAGES:
            return SimpleNamespace(status_code=404, text="")
        return SimpleNamespace(status_code=200, text=(FIX / PAGES[url]).read_text())
    get.calls = calls
    return get


def _docs(day=FED_DAY, et="FOMC", **kw):
    return fr.fetch_documents(day, et, _get(**kw))


# ── the URL patterns and the parsers ─────────────────────────────────────────────────────────────
def test_url_patterns_are_the_ones_read_off_the_site():
    assert fr.statement_url(FED_DAY) == "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm"
    assert fr.projections_url(FED_DAY) == "https://www.federalreserve.gov/monetarypolicy/fomcprojtabl20261209.htm"
    assert fr.minutes_url(PRIOR) == "https://www.federalreserve.gov/monetarypolicy/fomcminutes20261028.htm"
    assert fr.press_conference_url(FED_DAY) == "https://www.federalreserve.gov/mediacenter/files/FOMCpresconf20261209.pdf"


def test_the_meetings_page_gives_meeting_statements_only_and_the_minutes_release_days():
    cal = fr.parse_calendar((FIX / "fomccalendars.htm").read_text())
    assert cal["statements"][-3:] == [date(2026, 9, 16), PRIOR, FED_DAY]
    # 2025-08-22 is a press release under the same file pattern (longer-run goals), not a meeting statement
    assert date(2025, 8, 22) not in cal["statements"] and date(2025, 7, 30) in cal["statements"]
    assert cal["minutes"][PRIOR] == MINUTES_DAY                     # keyed by MEETING day, value = release day
    assert FED_DAY in cal["projections"] and PRIOR not in cal["projections"]
    with pytest.raises(fr.FedReadError):
        fr.parse_calendar("<html>nothing here</html>")


def test_the_statement_keeps_every_paragraph_including_the_one_after_the_unclosed_release_time():
    now = fr.parse_statement((FIX / "monetary20261209a.htm").read_text())
    assert len(now) == 4 and now[0].endswith("12-0 vote:") and "raise the target range" in now[1]
    assert not any(p.lower().startswith("for release") for p in now)
    before = fr.parse_statement((FIX / "monetary20261028a.htm").read_text())
    d = fr.statement_diff(before, now)
    assert any("raise the target range" in s for s in d["added"])
    assert any("maintain the target range" in s for s in d["removed"])
    # a dissent sentence is one sentence: initials do not split it
    assert any(s.startswith("Voting against") and s.endswith("at this meeting.") for s in d["removed"])
    assert d["unchanged"] == 7
    with pytest.raises(fr.FedReadError):
        fr.parse_statement("<html><body>no article</body></html>")


def test_the_projections_table_carries_its_own_prior_medians():
    p = fr.parse_projections((FIX / "fomcprojtabl20261209.htm").read_text())
    assert p["columns"] == ["2026", "2027", "2028", "2029", "Longer run"]
    ffr = next(r for r in p["rows"] if r["variable"] == "Federal funds rate")
    assert ffr["median"] == ["4.1", "4.6", "4.1", "3.6", "3.4"] and ffr["prior"] == ["4.1", "4.1", "3.9", "3.6", "3.2"]
    assert ffr["prior_label"] == "September projection"
    assert [r["variable"] for r in p["rows"]] == list(fr._SEP_VARIABLES)
    line = next(ln for ln in fr.projections_lines(p) if ln.startswith("Federal funds rate"))
    assert "2027 4.6 (was 4.1)" in line and "vs the September projection" in line
    with pytest.raises(fr.FedReadError):
        fr.parse_projections("<table><tr><td>x</td></tr></table>")


def test_the_minutes_are_cut_to_the_policy_discussion():
    m = fr.parse_minutes((FIX / "fomcminutes20261028.htm").read_text())
    assert m["section"] == "policy discussion" and m["text"].startswith("Policymakers' Discussion")
    assert "Committee Policy Actions" in m["text"] and "Staff Review of the Economic Situation" not in m["text"]
    assert 5000 < len(m["text"]) <= fr.MINUTES_MAX_CHARS and not m["truncated"]


# ── the documents of one day ─────────────────────────────────────────────────────────────────────
def test_fomc_day_documents_statement_prior_diff_projections_and_no_press_conference():
    get = _get()
    docs = fr.fetch_documents(FED_DAY, "FOMC", get)
    assert docs["prior_day"] == "2026-10-28" and docs["diff"]["added"] and docs["projections"]["rows"]
    assert docs["documents"] == {"press_conference": fr.PRESS_CONFERENCE_NOT_READ, "statement": "read",
                                 "prior_statement": "read (2026-10-28)", "projections": "read"}
    # the transcript is never asked for: it is not there on the day
    assert not any("presconf" in u.lower() for u in get.calls)
    assert get.calls == [fr.CALENDAR_URL, fr.statement_url(FED_DAY), fr.statement_url(PRIOR), fr.projections_url(FED_DAY)]


def test_the_meetings_page_is_a_helper_not_a_gate():
    """A dead meetings page must not kill the read: the statement's URL needs only the date."""
    # FOMC, no table of known days: the statement and projections are still read; only the diff is lost, and it says so
    docs = _docs(broken=(fr.CALENDAR_URL,))
    assert docs["statement"] and docs["projections"] and "diff" not in docs
    assert docs["documents"]["meetings_page"].startswith("not read: FedReadError") and "503" in docs["documents"]["meetings_page"]
    assert docs["documents"]["prior_statement"].startswith("not read") and docs["documents"]["statement"] == "read"
    # with the table of known decision days the previous meeting is found without the page
    docs = fr.fetch_documents(FED_DAY, "FOMC", _get(broken=(fr.CALENDAR_URL,)), known_meetings=(PRIOR, date(2026, 9, 16)))
    assert docs["prior_day"] == "2026-10-28" and docs["diff"]["added"]
    # minutes: the page down, or not yet showing today's release -> the meeting about three weeks back, by its own URL
    get = _get(broken=(fr.CALENDAR_URL,))
    docs = fr.fetch_documents(MINUTES_DAY, "FED_MINUTES", get, known_meetings=(date(2026, 9, 16), PRIOR, FED_DAY))
    assert docs["meeting_day"] == "2026-10-28" and "found by date, not on the meetings page" in docs["documents"]["minutes"]
    assert fr.minutes_url(date(2026, 9, 16)) not in get.calls            # 63 days back: outside the three-week window
    docs = fr.fetch_documents(date(2026, 11, 17), "FED_MINUTES", _get())  # the page read, but lists nothing for that day
    assert docs["meeting_day"] == "2026-10-28"
    with pytest.raises(fr.FedReadError, match="no minutes found"):
        fr.fetch_documents(MINUTES_DAY, "FED_MINUTES", _get(broken=(fr.CALENDAR_URL,)))      # no page and no table
    assert cf.FED_DECISION_DAYS == (FED_DAY,) + cf.FOMC_MEETINGS


def test_a_meeting_without_projections_says_so_and_a_missing_statement_is_a_failure():
    docs = _docs(missing=(fr.projections_url(FED_DAY),))
    assert docs["documents"]["projections"] == "none published for this meeting" and "projections" not in docs
    docs = _docs(broken=(fr.statement_url(PRIOR),))
    assert docs["documents"]["prior_statement"].startswith("not read") and "diff" not in docs
    with pytest.raises(fr.FedReadError, match="no statement is posted"):
        _docs(missing=(fr.statement_url(FED_DAY),))
    with pytest.raises(fr.FedReadError, match="503"):
        _docs(broken=(fr.statement_url(FED_DAY),))


def test_minutes_day_documents_are_found_by_release_day():
    docs = _docs(MINUTES_DAY, "FED_MINUTES")
    assert docs["meeting_day"] == "2026-10-28" and docs["minutes"]["text"] and docs["statement"]
    assert docs["documents"]["minutes"].startswith("read (meeting of 2026-10-28")
    assert "press_conference" not in docs["documents"]
    with pytest.raises(fr.FedReadError, match="no minutes found"):
        _docs(date(2026, 12, 23), "FED_MINUTES")      # the 12-09 meeting's minutes are not out: its page answers 404
    with pytest.raises(fr.FedReadError, match="no minutes found"):
        _docs(date(2026, 11, 5), "FED_MINUTES")       # 8 days after a meeting: too early to be its minutes
    with pytest.raises(fr.FedReadError):
        _docs(FED_DAY, "CPI")


# ── the prompt and the model call ────────────────────────────────────────────────────────────────
def test_the_prompt_puts_the_verdict_first_and_shows_the_diff_and_the_medians():
    assert fr.SYSTEM.index("VERDICT:") < fr.SYSTEM.index("REASON:") and "nothing before it" in fr.SYSTEM
    for word in ("scratchpad", "step by step", "think through", "<analysis"):       # sonnet-5-5 refused these 09-29
        assert word not in fr.SYSTEM.lower()
    p = fr.build_prompt(_docs(), "Fed Interest Rate Decision 4.25% vs 4.25%")
    assert "Rate against forecast: Fed Interest Rate Decision 4.25% vs 4.25%" in p
    assert "CHANGES AGAINST THE PREVIOUS STATEMENT (2026-10-28)" in p and "+ The Committee decided to raise" in p
    assert "Federal funds rate — median vs the September projection: 2026 4.1 (was 4.1), 2027 4.6 (was 4.1)" in p
    assert "The press conference is not included." in p
    m = fr.build_prompt(_docs(MINUTES_DAY, "FED_MINUTES"))
    assert m.startswith("Minutes of the FOMC meeting of 2026-10-28, released 2026-11-18.") and "THE MINUTES (policy discussion)" in m
    bare = fr.build_prompt(_docs(missing=(fr.projections_url(FED_DAY),), broken=(fr.statement_url(PRIOR),)))
    assert "could not be read: judge the statement on its own words" in bare and "No projections were published" in bare


@pytest.mark.parametrize("text,want", [
    ("VERDICT: HAWKISH\nREASON: The dots moved up.", ("hawkish", "The dots moved up.")),
    ("**VERDICT:** dovish\n\nREASON: A cut, and two more pencilled in.", ("dovish", "A cut, and two more pencilled in.")),
    ("  VERDICT: Neutral.\nREASON: Nothing changed.\nMore.", ("neutral", "Nothing changed. More.")),
])
def test_the_answer_parser_reads_the_verdict_line(text, want):
    assert fr.parse_answer(text) == want


@pytest.mark.parametrize("text", ["", "The statement leans hawkish.\nVERDICT: HAWKISH", "VERDICT: MIXED\nREASON: x",
                                  "REASON: x\nVERDICT: DOVISH", "I can't help with that."])
def test_an_answer_without_a_leading_verdict_is_refused_never_neutral(text):
    with pytest.raises(fr.FedReadError):
        fr.parse_answer(text)


def test_a_long_reason_is_cut_at_a_sentence_end():
    long = "VERDICT: HAWKISH\nREASON: " + " ".join(f"Sentence number {i} says the rate path moved up." for i in range(12))
    stance, reason = fr.parse_answer(long)
    assert stance == "hawkish" and len(reason) <= fr.REASON_MAX_CHARS and reason.endswith("moved up.")
    assert fr.parse_answer("VERDICT: DOVISH\nREASON: " + "x" * 900)[1].endswith("…")


class _Client:
    """A fake Anthropic client: records the request, answers with a thinking block first (as sonnet-5 does)."""

    def __init__(self, text="VERDICT: HAWKISH\nREASON: Rate path up.", stop="end_turn"):
        self.kw, self._text, self._stop = None, text, stop
        self.messages = self

    async def create(self, **kw):
        self.kw = kw
        return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking="..."),
                                        SimpleNamespace(type="text", text=self._text)],
                               stop_reason=self._stop, usage=SimpleNamespace(input_tokens=1500, output_tokens=80),
                               model="x")


@pytest.fixture
def _no_spend_log(monkeypatch):
    from agents.market_intelligence import spend_tracker

    async def noop(**kw):
        return None
    monkeypatch.setattr(spend_tracker, "log_anthropic_call_safe", noop)


def test_one_call_no_tool_no_forced_choice_and_the_tracked_model(_no_spend_log):
    from shared import llm_models, output_ceilings
    c = _Client()
    out = asyncio.run(fr.classify(_docs(), "rate text", client=c))
    assert out["stance"] == "hawkish" and out["reason"] == "Rate path up." and out["input_tokens"] == 1500
    assert set(c.kw) == {"model", "max_tokens", "system", "messages"}          # no tools, no tool_choice, no thinking knob
    assert c.kw["model"] == llm_models.COT_FED_READ_MODEL == out["model"]
    assert c.kw["max_tokens"] == output_ceilings.max_tokens_for("cot_fed_read")
    assert len(c.kw["messages"]) == 1 and c.kw["system"] == fr.SYSTEM
    # the role is tracked like every other one, never a hand-pinned id
    assert llm_models.RESOLVED_ROLES["COT_FED_READ_MODEL"] == "sonnet" and "COT_FED_READ_MODEL" in llm_models.ROLE_LABELS
    assert llm_models.tier_of(llm_models.COT_FED_READ_MODEL) == "sonnet"
    assert output_ceilings.CEILINGS["cot_fed_read"].role == "COT_FED_READ_MODEL"
    src = Path(fr.__file__).read_text()
    assert not re.search(r"claude-(sonnet|opus|haiku)-\d", src) and "tool_choice=" not in src


def test_a_cut_off_or_unusable_answer_raises(_no_spend_log):
    with pytest.raises(fr.FedReadError, match="cut off"):
        asyncio.run(fr.classify(_docs(), client=_Client(stop="max_tokens")))
    with pytest.raises(fr.FedReadError, match="verdict line"):
        asyncio.run(fr.classify(_docs(), client=_Client(text="It depends.")))


# ── the stored read and its mapping to each market ───────────────────────────────────────────────
NOW = datetime(2026, 12, 9, 17, 15, tzinfo=_ET)


def _ok(stance, et="FOMC"):
    return fr.read_ok(et, {"documents": {"statement": "read", "projections": "read"}, "sources": ["u"]},
                      {"stance": stance, "reason": "the rate path moved up", "model": "m"}, NOW)


def test_the_stored_read_says_what_was_read_and_what_was_not():
    ok = _ok("hawkish")
    assert ok["status"] == "ok" and ok["stance"] == "hawkish"
    assert ok["text"] == "Fed statement and projections read HAWKISH: the rate path moved up. Press conference not read."
    assert ok["line"] == "Fed statement and projections read HAWKISH"
    assert fr.parse_answer("VERDICT: DOVISH\nREASON: the `dots` fell")[1] == "the 'dots' fell"      # code-block safe
    assert fr.read_ok("FED_MINUTES", {"documents": {"minutes": "read"}}, {"stance": "dovish", "reason": "r."}, NOW)["text"] \
        == "Fed minutes read DOVISH: r."
    bad = fr.read_failed("FOMC", "CotError: federalreserve.gov answered 503", NOW)
    assert bad["status"] == "not read" and bad["stance"] is None and bad["text"].startswith("Fed statement not read (")


@pytest.mark.parametrize("et", sorted(cf.FED_READ_TYPES))
def test_a_hawkish_read_maps_to_every_market_exactly_as_a_rate_above_forecast_does(et):
    """One sign table: the read goes through news_sign like any class. Hawkish = a positive FOMC surprise."""
    rate_up = {(FED_DAY, "FOMC"): {"z": 9.0, "text": ""}}
    rate_dn = {(FED_DAY, "FOMC"): {"z": -9.0, "text": ""}}
    for m in cf.EVENT_MARKETS[et]:
        assert cf.news_sign(et, m) == cf.news_sign("FOMC", m)
        for d in ("long", "short"):
            want_h = cf.news_class("FOMC", m, d, FED_DAY, rate_up)["cls"]
            want_d = cf.news_class("FOMC", m, d, FED_DAY, rate_dn)["cls"]
            assert cf.fed_news_class(et, m, d, _ok("hawkish", et))["cls"] == want_h, (et, m, d)
            assert cf.fed_news_class(et, m, d, _ok("dovish", et))["cls"] == want_d, (et, m, d)
            neutral = cf.fed_news_class(et, m, d, _ok("neutral", et))["cls"]
            assert neutral == ("AMBIG" if cf.news_sign(et, m) == 0 else "INLINE")


def test_hawkish_is_bearish_metals_and_currencies_and_bullish_the_dollar():
    h = _ok("hawkish")
    # a LONG set up = the crowd is short: bearish news favours the crowd (WITH), the failure is a close UP
    for m in ("gold", "silver", "copper", "platinum", "australian_dollar", "swiss_franc", "notes_10y"):
        nc = cf.fed_news_class("FOMC", m, "long", h)
        assert nc["cls"] == "WITH" and nc["z"] == 9.0 and nc["fed_read"] is h, m
        assert cf.fed_news_class("FOMC", m, "long", _ok("dovish"))["cls"] == "AGAINST"
        assert cf.news_read(nc["cls"], "long") == "bearish"
    assert cf.fed_news_class("FOMC", "dollar_index", "short", h)["cls"] == "WITH"      # bullish the dollar, crowd long
    assert cf.fed_news_class("FOMC", "palladium", "long", h)["cls"] == "AMBIG"         # palladium has no read at all
    assert cf.fed_news_class("FOMC", "corn", "long", h)["cls"] == "UNKNOWN"


def test_a_failed_read_is_never_inline_and_a_rate_surprise_keeps_its_class():
    bad = fr.read_failed("FOMC", "boom", NOW)
    inline = {"cls": "INLINE", "z": 0.0, "text": "Fed Interest Rate Decision 4.25% vs 4.25%"}
    nc = cf.fed_news_class("FOMC", "gold", "long", bad, inline)
    assert nc["cls"] == "UNKNOWN" and nc["z"] is None and nc["fed_read"]["status"] == "not read"
    surprised = {"cls": "WITH", "z": 9.0, "text": ""}
    assert cf.fed_news_class("FOMC", "gold", "long", bad, surprised)["cls"] == "WITH"
    assert cf.fed_news_class("FED_MINUTES", "gold", "long", fr.read_failed("FED_MINUTES", "x", NOW))["cls"] == "UNKNOWN"
    # no read attempted (a row from before 12-13): the rate read stands untouched
    assert cf.fed_news_class("FOMC", "gold", "long", None, inline) == inline
    # a read whose answer is not a known stance is treated as not read
    assert cf.fed_news_class("FOMC", "gold", "long", {"status": "ok", "stance": "mixed"}, inline)["cls"] == "UNKNOWN"


def test_the_news_line_carries_the_read_and_the_reason_chain():
    rate = cf.surprises_from_fx([{"date": "2026-12-09T19:00:00.000Z", "name": "Fed Interest Rate Decision",
                                  "actual": "4.25%", "forecast": "4.25%", "previous": "4%"}])
    base = cf.news_class("FOMC", "australian_dollar", "long", FED_DAY, rate)
    assert base["cls"] == "INLINE"                                   # the rate alone: priced in
    item = cf.news_item("FOMC", "australian_dollar", "long",
                        cf.fed_news_class("FOMC", "australian_dollar", "long", _ok("hawkish"), base), {"status": "ok"})
    assert item["class"] == "WITH" and item["read"] == "bearish" and item["fed_read"]["stance"] == "hawkish"
    assert item["text"] == (
        "US Fed decision: as forecast: the Fed rate 4.25%; Fed statement and projections read HAWKISH "
        "→ a more hawkish Fed than expected lifts US interest rates and the US "
        "dollar against the Australian Dollar → bearish Australian Dollar")
    bad = cf.news_item("FOMC", "gold", "long",
                       cf.fed_news_class("FOMC", "gold", "long", fr.read_failed("FOMC", "CotError: 503", NOW), base),
                       {"status": "ok"})
    assert bad["class"] == "UNKNOWN" and "in line" not in bad["text"]
    assert bad["text"].endswith("Fed statement not read (CotError: 503) → no clear read for Gold (the Fed's own words were not read)")
    neutral = cf.news_item("FOMC", "gold", "long", cf.fed_news_class("FOMC", "gold", "long", _ok("neutral"), base),
                           {"status": "ok"})
    assert neutral["class"] == "INLINE" and neutral["surprise"] == "the Fed read neutral"
    assert neutral["text"].endswith("read NEUTRAL → neutral: no read either way for Gold")
    assert "in line with forecast" not in neutral["text"]
    mins = cf.news_item("FED_MINUTES", "gold", "short",
                        cf.fed_news_class("FED_MINUTES", "gold", "short", _ok("dovish", "FED_MINUTES")), {"status": "ok"})
    assert mins["class"] == "WITH" and mins["text"].endswith(
        "→ Fed minutes more dovish than expected lowers US interest rates and the dollar; Gold pays no interest and is "
        "priced in dollars → bullish Gold")


def test_the_watch_sentences_for_both_fed_types():
    s = cf.crowd_outcome_words("FOMC", "gold", "long", [{"name": "Fed Interest Rate Decision", "forecast": "4.25%"}])
    assert s.startswith("US Fed decision: a hawkish Fed decision (a rate above the 4.25% forecast, or a statement or "
                        "projections tighter than expected) → a more hawkish Fed than expected lifts")
    assert s.endswith("→ bearish Gold. A failure: that news, a first move down, then a close UP.")
    m = cf.crowd_outcome_words("FED_MINUTES", "gold", "short", [])
    assert m.startswith("US Fed meeting minutes: Fed minutes that read dovish → ") and "bullish Gold" in m
    assert cf.watch_read("FED_MINUTES", "gold") == "mapped" and cf.watch_series_names("FED_MINUTES", "gold") == []


# ── the news-watch row: the read wins over the frozen rate read; 12-09's shape ───────────────────
def _row(et="FOMC", market="australian_dollar", direction="long", fed=None, old=None, close_z=0.4, fm_move=0.34):
    ev = {"event_date": FED_DAY, "event_type": et, "release_et": datetime(2026, 12, 9, 14, 0, tzinfo=_ET)}
    stored = {"series": [{"name": "Fed Interest Rate Decision", "forecast": "4.25%", "actual": "4.25%"}], **(old or {})}
    nc = {"cls": "INLINE", "z": 0.0, "text": ""} if et == "FOMC" else {"cls": "UNKNOWN", "z": None, "text": ""}
    if fed is not None:
        nc = {**nc, "fed_read": fed}
    return cf.judged_watch_row(ev, market, direction, "close", date(2026, 12, 1), stored, None, nc,
                               {"status": "ok", "move": fm_move, "big": fm_move >= 0.25},
                               {"z": close_z, "atr": 1.0}, True, NOW)


def test_the_1209_shape_reads_a_full_news_failure_once_the_fed_is_read_hawkish():
    """12-09: rate as forecast, Australian Dollar long set up (crowd short), first minute 0.34 of a range the crowd's
    way, closed up. Rate-only this was `against_unread`; with the Fed read hawkish it is the three-step failure."""
    before = _row()                                  # no read attempted: the frozen rate read stands (INLINE)
    assert (before["news_class"], before["verdict"], before["strict"], before["fed_read"]) == ("INLINE", "against_unread", False, None)
    row = _row(fed=_ok("hawkish"))
    assert (row["news_class"], row["surprise_z"], row["verdict"], row["strict"]) == ("WITH", 9.0, "failure_full", True)
    assert row["fed_read"]["stance"] == "hawkish" and row["read"] == "mapped"
    for m in ("gold", "copper", "platinum", "silver", "swiss_franc"):
        assert _row(market=m, fed=_ok("hawkish"))["verdict"] == "failure_full", m
    # a dovish read with the same tape: the market followed the (bullish) news
    assert _row(fed=_ok("dovish"))["verdict"] == "followed_news"
    assert (_row(fed=_ok("neutral"))["news_class"], _row(fed=_ok("neutral"))["verdict"]) == ("INLINE", "against_unread")


def test_the_stored_1209_fomc_rows_replayed_with_the_hawkish_read():
    """Prod's six judged FOMC rows of 2026-12-09 (scripts/probes/_verify_1209/v727b.out: which markets;
    _basis_1212/watch.out: each one's direction and close). With the read HAWKISH the five long set ups that closed up
    turn from `against_unread` into a news failure, and the short Swiss Franc row (closed up, the crowd's way) from
    `no_failure` into "the news pointed one way and the market closed the other way anyway"."""
    repo = Path(__file__).resolve().parent.parent
    fomc = [ln.split("|") for ln in (repo / "scripts/probes/_verify_1209/v727b.out").read_text().splitlines()
            if "|2026-12-09|" in ln]
    stored = {r[0]: r[3] for r in fomc}
    assert stored == {"australian_dollar": "against_unread", "copper": "against_unread", "gold": "against_unread",
                      "platinum": "against_unread", "silver": "against_unread", "swiss_franc": "no_failure"}
    tape = {r[1]: (r[2], float(r[4])) for r in (ln.split("|") for ln in
            (repo / "scripts/probes/_basis_1212/watch.out").read_text().splitlines() if ln.startswith("2026-12-09|"))}
    got = {}
    for m in stored:
        direction, z = tape[m]
        nc = cf.fed_news_class("FOMC", m, direction, _ok("hawkish"), {"cls": "INLINE", "z": 0.0, "text": ""})
        # the first minute is not in these probe files: judged without it (a `failure`, at least; `failure_full` with it)
        got[m] = (nc["cls"], cf.watch_verdict(z, direction, nc["cls"], None)[0])
        assert cf.watch_verdict(z, direction, "INLINE", None)[0] == stored[m]            # the stored verdict re-derives
    assert got == {**{m: ("WITH", "failure") for m in ("australian_dollar", "copper", "gold", "platinum", "silver")},
                   "swiss_franc": ("AGAINST", "shrugged")}
    # the Australian Dollar's own stored first minute (0.34 of a range the crowd's way): the three-step failure
    assert cf.watch_verdict(tape["australian_dollar"][1], "long", "WITH", {"status": "ok", "move": 0.34}) == ("failure_full", True)


def test_six_fomc_alerts_carry_the_full_reason_once_and_a_short_clause_each():
    reason = ("The Committee hiked 25 bp as forecast, but the projections added tightening: the 2027 funds rate median "
              "jumped to 4.6 from 4.1, 2028 rose to 4.1 from 3.9 and the longer-run rate rose to 3.4 from 3.2, with growth "
              "revised up and the statement dropping its wait-for-more-information language.")
    fed = fr.read_ok("FOMC", {"documents": {"statement": "read", "projections": "read"}},
                     {"stance": "hawkish", "reason": reason, "model": "m"}, NOW)
    rate = cf.surprises_from_fx([{"date": "2026-12-09T19:00:00.000Z", "name": "Fed Interest Rate Decision",
                                  "actual": "4.25%", "forecast": "4.25%", "previous": "4%"}])
    alerts = []
    for m in ("australian_dollar", "copper", "gold", "platinum", "silver", "swiss_franc"):
        nc = cf.fed_news_class("FOMC", m, "long", fed, cf.news_class("FOMC", m, "long", FED_DAY, rate))
        item = cf.news_item("FOMC", m, "long", nc, {"status": "ok", "move": 0.3, "big": True})
        alerts.append({"market": m, "direction": "long", "kinds": ["news"], "events": ["FOMC"], "z": 0.5, "close": 1.2345,
                       "stop_rule": "a daily close below 1.2000", "level": "close", "comm": 100, "lspec": 0, "sspec": 10,
                       "news_class": nc["cls"], "first_minute": {"status": "ok", "move": 0.3}, "news_detail": [item],
                       "news_text": [item["text"]]})
    msg = cf.format_daily_message(FED_DAY, date(2026, 12, 1), alerts)
    assert msg.count(reason) == 1 and msg.count("Press conference not read.") == 1
    assert msg.count("read HAWKISH →") == 6 and msg.count("read HAWKISH: ") == 1
    assert msg.count("✅ NEWS FAILURE:") == 1 and msg.count("NEWS FAILURE: bearish news (US Fed decision)") == 6
    # six alerts were already past one Telegram message before the read (4,692 characters rate-only, 12-09's shape; the
    # sender chunks it). The read may add the one full sentence and a short clause per market, not a paragraph each.
    bare = [dict(a, news_detail=[{k: v for k, v in a["news_detail"][0].items() if k != "fed_read"}],
                 news_text=[t.replace("; Fed statement and projections read HAWKISH", "") for t in a["news_text"]])
            for a in alerts]
    assert 0 < len(msg) - len(cf.format_daily_message(FED_DAY, date(2026, 12, 1), bare)) < 700


def test_a_failed_read_is_stored_on_the_row_and_reads_unknown():
    row = _row(fed=fr.read_failed("FOMC", "CotError: federalreserve.gov answered 503", NOW))
    assert row["news_class"] == "UNKNOWN" and row["surprise_z"] is None and row["verdict"] == "against_unread"
    assert row["fed_read"]["status"] == "not read" and "503" in row["fed_read"]["error"]


def test_a_rejudge_keeps_the_stored_read_and_other_event_types_never_carry_one():
    stored = _row(fed=_ok("hawkish"))
    again = _row(old=stored, close_z=0.2)             # the re-judge passes the stored class, no fresh read
    assert again["fed_read"] == stored["fed_read"] and again["news_class"] == "WITH" and again["verdict"] == "failure_full"
    cpi = cf.judged_watch_row({"event_date": FED_DAY, "event_type": "CPI", "release_et": None}, "gold", "long", "main",
                              date(2026, 12, 1), {"fed_read": _ok("hawkish")}, None,
                              {"cls": "AGAINST", "z": -1.0, "fed_read": _ok("hawkish")}, {"status": "not read"},
                              {"z": 0.4, "atr": 1.0}, False, NOW)
    assert cpi["fed_read"] is None and cpi["news_class"] == "AGAINST"
    assert "fed_read" in cf._COT_WATCH_COLS and "fed_read" in cf._COT_WATCH_JSON


# ── end to end through the daily job (fake Io: no network, no model) ─────────────────────────────
def _fed_io(stance=None, et="FOMC", gold_close=99.0):
    """Wednesday 11-11, GOLD set up short (the crowd is long). A Fed event at 14:00; the rate lands on forecast."""
    io = _daily_io(gold_close)
    io.minutes["GC=F"] = [(_t(13, 59), 100.0), (_t(14, 0), 100.8)]          # first minute up: the crowd's way
    io.cal = [{"event_date": WED, "event_type": et, "release_et": _t(14, 0), "source": "s"}]
    io.fx = ([_fx("Fed Interest Rate Decision", "4.25%", "4.25%", "2026-11-11T19:00:00.000Z")] if et == "FOMC"
             else [_fx("FOMC Minutes", None, "", "2026-11-11T19:00:00.000Z")])
    if stance is not None:
        io.fed[et] = stance
    return io


@pytest.mark.parametrize("et", ["FOMC", "FED_MINUTES"])
def test_a_dovish_fed_with_gold_closing_down_is_a_news_failure_on_the_alert_and_the_row(et):
    io = _fed_io("dovish", et)
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert res["alerts"] == 1 and res["sent"] is True and "label_errors" not in res
    alert = io.alerts[(WED, "gold", "short", "news")]
    assert alert["news_class"] == "WITH"
    item = alert["detail"]["news"][0]
    assert item["fed_read"]["stance"] == "dovish" and item["read"] == "bullish"
    assert "✅ NEWS FAILURE: Gold short" in io.sent[0]
    assert "NEWS FAILURE: bullish news (US Fed " in io.sent[0] and io.sent[0].count("read DOVISH: fixture reason") == 1
    row = io.watch[(WED, et, "gold")]
    assert (row["news_class"], row["verdict"], row["strict"], row["alerted"]) == ("WITH", "failure_full", True, True)
    assert row["fed_read"]["status"] == "ok" and row["fed_read"]["stance"] == "dovish"
    assert res["news_watch"]["fed_read"] == {et: "dovish"} and "errors" not in res["news_watch"]
    # ONE model call for the run: the alert label and the watch share it
    assert len(io.fed_calls) == 1
    if et == "FOMC":
        assert io.fed_calls[0][1] == "Fed Interest Rate Decision 4.25% vs 4.25%"      # the model sees the rate vs forecast
    # a re-run of the day reuses the stored read: no second call, same verdict
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert len(io.fed_calls) == 1 and io.watch[(WED, et, "gold")]["verdict"] == "failure_full"


def test_a_hawkish_fed_with_gold_closing_down_is_the_market_following_the_news():
    io = _fed_io("hawkish")
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert io.alerts[(WED, "gold", "short", "news")]["news_class"] == "AGAINST"
    assert io.watch[(WED, "FOMC", "gold")]["verdict"] == "followed_news"
    assert "➖ No failure: Gold short" in io.sent[0]


@pytest.mark.parametrize("stance,why", [(None, "no Fed page in this test"), (RuntimeError("model down"), "model down")])
def test_a_failed_fetch_or_model_call_never_blocks_the_alert_and_is_visible_everywhere(stance, why):
    io = _fed_io(stance)
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert res["alerts"] == 1 and res["sent"] is True and res["status"] == "ok"
    alert = io.alerts[(WED, "gold", "short", "news")]
    assert alert["news_class"] == "UNKNOWN"                           # never INLINE: neutral is a READ, not a failure
    assert why in res["label_errors"]["fed read FOMC"] and why in res["news_watch"]["errors"]["fed read FOMC"]
    row = io.watch[(WED, "FOMC", "gold")]
    assert row["news_class"] == "UNKNOWN" and row["verdict"] == "against_unread"
    assert row["fed_read"]["status"] == "not read" and why in row["fed_read"]["error"]
    assert "Fed statement not read (" in io.sent[0] and "the Fed's own words were not read" in io.sent[0]
    assert "NEWS WATCH ERRORS" in io.audits[-1][1]


def test_a_neutral_read_is_inline_and_a_day_with_no_fed_event_makes_no_call():
    io = _fed_io("neutral")
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert io.watch[(WED, "FOMC", "gold")]["news_class"] == "INLINE"
    assert io.watch[(WED, "FOMC", "gold")]["fed_read"]["stance"] == "neutral"
    io = _daily_io()                                 # a CPI day
    io.fed = {"FOMC": "hawkish", "FED_MINUTES": "hawkish"}
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert io.fed_calls == [] and io.watch[(WED, "CPI", "gold")]["fed_read"] is None


def test_a_fed_day_with_no_alert_still_reads_once_for_the_watch_row():
    io = _fed_io("hawkish", gold_close=101.0)        # gold closed UP: the way the short set up's crowd wants, no alert
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert res["alerts"] == 0 and len(io.fed_calls) == 1
    row = io.watch[(WED, "FOMC", "gold")]
    assert (row["news_class"], row["verdict"], row["alerted"]) == ("AGAINST", "shrugged", False)


# ── the 2027 FOMC days ───────────────────────────────────────────────────────────────────────────
_MONTHS = {m: i + 1 for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                           "September", "October", "November", "December"])}


def test_the_2027_table_is_the_decision_day_of_every_meeting_on_the_feds_page():
    page = (FIX / "fomccalendars.htm").read_text()
    panel = page[page.index("2027 FOMC Meetings"):]
    panel = panel[:panel.index("panel-footer")]
    rows = re.findall(r"<strong>([A-Za-z]+)</strong></div>\s*<div class=\"fomc-meeting__date[^>]*>(\d+)-(\d+)\*?</div>", panel)
    listed = tuple(date(2027, _MONTHS[m], int(d2)) for m, _d1, d2 in rows)
    assert listed == cf.FOMC_MEETINGS and len(listed) == 8
    assert cf.FOMC_MEETINGS[0] == date(2027, 1, 27) and all(d.weekday() == 2 for d in cf.FOMC_MEETINGS)
    r = cf.calendar_rows_from_fomc(date(2027, 1, 1), date(2027, 3, 31))
    assert [x["event_date"] for x in r] == [date(2027, 1, 27), date(2027, 3, 17)]
    assert all(x["event_type"] == "FOMC" and x["source"] == cf.FOMC_SOURCE for x in r)
    assert r[0]["release_et"] == datetime(2027, 1, 27, 14, 0, tzinfo=_ET)
    assert cf.calendar_rows_from_fomc(date(2027, 12, 1)) == []


def test_the_weekly_refresh_stores_the_fomc_days_and_an_fxempire_row_takes_the_same_key():
    io = FakeIo()
    out = _run(cf.refresh_calendar(io, date(2026, 12, 14)))
    fomc = [r for r in io.cal if r["event_type"] == "FOMC"]
    assert [r["event_date"] for r in fomc] == list(cf.FOMC_MEETINGS) and "fomc table" not in out["errors"]
    # the source's own row for the day lands on the same (event_date, event_type): one row, no duplicate
    _run(io.replace_calendar(date(2027, 1, 24), [{"event_date": date(2027, 1, 27), "event_type": "FOMC",
                                                 "release_et": None, "source": cf.US_SOURCE}], [cf.US_SOURCE],
                             date(2027, 1, 31)))
    assert len([r for r in io.cal if r["event_date"] == date(2027, 1, 27) and r["event_type"] == "FOMC"]) == 1
    # past the last listed day the run says the table needs the next year's dates
    late = _run(cf.refresh_calendar(FakeIo(), date(2027, 11, 22)))
    assert "add the next year's dates" in late["errors"]["fomc table"]


def test_the_export_ships_the_read_and_the_ddl_adds_the_column():
    from agents.market_intelligence import db
    sql = (Path(__file__).resolve().parent.parent / "scripts" / "export_cot_snapshot.sql").read_text()
    assert "'fed_read', to_jsonb(nw) -> 'fed_read'" in sql
    assert "ALTER TABLE mi_cot_news_watch ADD COLUMN IF NOT EXISTS fed_read JSONB" in db._COT_FAMILY_COLUMNS_DDL
    assert re.search(r"^\s+fed_read\s+JSONB,", db._COT_FAMILY_DDL, re.M)
