"""COT family — the monthly oil agency reports (2026-12-13): OPEC's Monthly Oil Market Report and the IEA's Oil Market
Report are watched news days for crude oil, heating oil and unleaded gas, and the report is READ (bullish / bearish /
neutral for oil) from the day's news headlines about it.

Offline: the fixtures under tests/fixtures/cot_oil_read/ are two Google News RSS answers (public), fetched 2026-12-13
for the OPEC report of 2026-11-11 and the IEA report of 2026-12-11 and trimmed to title / date / publisher; every
network and model call here is a fake.
"""
import asyncio
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from agents.market_intelligence import cot_family as cf
from agents.market_intelligence import cot_oil_read as orr
from shared.dates import _ET
from tests.test_cot_family import (AFTER_CLOSE, WED, FakeIo, _daily_io, _ix, _no_real_send, _run,  # noqa: F401
                                   bars_to)

OIL = ("crude_oil", "heating_oil", "unleaded_gas")
MON = date(2026, 12, 14)                       # the OPEC report day the 12-13 newsletter named
MON_CLOSE = datetime(2026, 12, 14, 17, 15, tzinfo=_ET)
REPORT_1208, KNOWN_1211 = date(2026, 12, 8), date(2026, 12, 11)


# ── the two dated tables ─────────────────────────────────────────────────────────────────────────
def test_both_reports_are_oil_news_with_a_bullish_positive_sign_and_no_forecast():
    for et in ("OPEC_MOMR", "IEA_OMR"):
        assert cf.markets_for_event(et) == OIL and et in cf.NO_FORECAST_TYPES and et in cf.OIL_REPORT_TYPES
        assert et not in cf.SURPRISE_COMPONENTS
        for m in OIL:
            assert cf.news_sign(et, m) == 1 and cf.watch_read(et, m) == "mapped"
        assert cf.news_sign(et, "natural_gas") is None and cf.news_sign(et, "gold") is None
    # a report that reads bullish favours a LONG crowd: fading it means the set up is short
    assert cf.favoured_z_sign("OPEC_MOMR", "crude_oil", "short") == 1
    assert cf.favoured_z_sign("OPEC_MOMR", "crude_oil", "long") == -1


def test_the_opec_report_row_has_no_release_time_and_the_iea_row_is_ten_paris():
    assert "OPEC_MOMR" not in cf.RELEASE_CONVENTION and cf.RELEASE_CONVENTION["IEA_OMR"] == (10, 0, "Europe/Paris")
    rows = cf.calendar_rows_from_oil_report("OPEC_MOMR")
    assert [(r["event_date"], r["event_type"], r["release_et"], r["source"]) for r in rows] == [
        (MON, "OPEC_MOMR", None, cf.OPEC_MOMR_SOURCE)]
    iea = cf.calendar_rows_from_oil_report("IEA_OMR")
    assert [r["event_date"] for r in iea] == list(cf.IEA_OMR_DATES)
    assert all(r["source"] == cf.IEA_OMR_SOURCE and r["event_type"] == "IEA_OMR" for r in iea)
    by = {r["event_date"]: r["release_et"] for r in iea}
    assert by[date(2027, 1, 20)] == datetime(2027, 1, 20, 4, 0, tzinfo=_ET)       # 10:00 Paris = 04:00 ET
    # 16 March 2027: the US clocks moved on 03-14, Europe's move on 03-28 -> 10:00 Paris = 05:00 ET that week
    assert by[date(2027, 3, 16)] == datetime(2027, 3, 16, 5, 0, tzinfo=_ET)
    assert all(cf.session_date(r["release_et"]) == r["event_date"] for r in iea)   # its own day's session
    got = cf.calendar_rows_from_oil_report("IEA_OMR", date(2027, 2, 1), date(2027, 3, 31))
    assert [r["event_date"] for r in got] == [date(2027, 2, 12), date(2027, 3, 16)]


def test_the_dates_are_the_ones_the_agencies_listed_and_the_sources_are_recorded():
    # the weekday each agency printed beside its date (read 2026-12-13): a mistyped date fails here
    assert MON in cf.OPEC_MOMR_DATES and MON.strftime("%A") == "Monday"
    listed = ["Wednesday 20 January", "Friday 12 February", "Tuesday 16 March", "Wednesday 14 April",
              "Thursday 13 May", "Tuesday 15 June"]
    assert [f"{d:%A} {d.day} {d:%B}" for d in cf.IEA_OMR_DATES] == listed
    assert all(d.year == 2027 for d in cf.IEA_OMR_DATES)
    assert cf.OPEC_MOMR_SOURCE_URL.startswith("https://www.opec.org/")
    assert cf.IEA_OMR_SOURCE_URL.startswith("https://www.iea.org/")
    # each table deletes and writes under its OWN source: never the meetings' source, never each other's
    assert len({cf.OPEC_SOURCE, cf.OPEC_MOMR_SOURCE, cf.IEA_OMR_SOURCE}) == 3
    assert not cf.OPEC_MOMR_SOURCE.startswith("usda.gov") and not cf.IEA_OMR_SOURCE.startswith("usda.gov")


def test_the_tables_are_not_stale():
    """THE GUARD: a table's newest date may not lie more than OIL_REPORT_STALE_DAYS (21) days back (both reports are
    monthly). When this fails, read the agency's page named in cot_family (OPEC_MOMR_SOURCE_URL / IEA_OMR_SOURCE_URL)
    and add the next release dates to that table."""
    today = datetime.now(_ET).date()
    for et, url in (("OPEC_MOMR", cf.OPEC_MOMR_SOURCE_URL), ("IEA_OMR", cf.IEA_OMR_SOURCE_URL)):
        age = cf.oil_report_table_age_days(et, today)
        assert age <= cf.OIL_REPORT_STALE_DAYS, (f"cot_family's {et} table is stale: its newest release was {age} days "
                                                 f"ago. Add the next dates ({url}).")
    assert cf.oil_report_table_age_days("OPEC_MOMR", date(2026, 12, 7)) == -7
    assert cf.oil_report_table_age_days("OPEC_MOMR", date(2027, 1, 5)) == 22


def test_the_weekly_refresh_stores_both_reports_and_flags_a_stale_table_at_runtime():
    io = FakeIo()
    out = _run(cf.refresh_calendar(io, MON))                        # the Monday refresh ON the report day
    have = {(r["event_date"], r["event_type"]): r for r in io.cal}
    assert have[(MON, "OPEC_MOMR")]["release_et"] is None           # today's row is written the same run
    assert all((d, "IEA_OMR") in have for d in cf.IEA_OMR_DATES)
    assert not [k for k in out["errors"] if "opec_momr" in k or "iea_omr" in k]
    # the meetings refresh (its own source) leaves the report rows alone, and a second run does not duplicate them
    _run(cf.refresh_calendar(io, MON))
    assert len([r for r in io.cal if r["event_type"] in cf.OIL_REPORT_TYPES]) == 1 + len(cf.IEA_OMR_DATES)
    late = _run(cf.refresh_calendar(FakeIo(), max(cf.OPEC_MOMR_DATES) + timedelta(days=22)))
    assert late["errors"]["opec_momr table"] == "newest listed release is 22 days old: add the next dates"
    assert "iea_omr table" not in late["errors"]


# ── the words ────────────────────────────────────────────────────────────────────────────────────
def test_the_card_sentence_and_the_chain_name_the_report_and_the_balance():
    s = cf.crowd_outcome_words("OPEC_MOMR", "crude_oil", "long", [])            # crude LONG set up: the crowd is short
    assert s == ("OPEC monthly oil market report: an OPEC report that reads bearish for oil (demand growth revised down, "
                 "or a looser balance) → an OPEC report with a looser oil balance than last month's means more oil supply "
                 "against demand → bearish Crude Oil. A failure: that news, a first move down, then a close UP.")
    assert cf.why_words("IEA_OMR", "heating_oil", 9.0) == ("an IEA report with a tighter oil balance than last month's "
                                                           "means less oil supply against demand → bullish Heating Oil")
    assert cf.release_label("IEA_OMR") == "IEA monthly oil market report"
    # no read of the report = UNKNOWN, said as such: never "in line", never a guess
    nc = cf.news_class("OPEC_MOMR", "crude_oil", "long", MON, {})
    assert nc == {"cls": "UNKNOWN", "z": None, "text": ""}
    item = cf.news_item("OPEC_MOMR", "crude_oil", "long", nc, {"status": "no release time"})
    assert item["text"] == "OPEC monthly oil market report → no clear read for Crude Oil (the report was not read)"
    assert item["read"] == "no clear read" and item["why"] == "" and item["surprise"] == ""


# ── end to end: Monday 2026-12-14, crude oil on the close list LONG (comm 99 / large 0 / small 7) ─
def _oil_io(crude_close=101.0):
    """The Monday run is also the weekly calendar refresh: the OPEC report row is written from the table in this run,
    not seeded. Crude is close to a LONG set up (the crowd is short); it closed UP = against the crowd."""
    io = FakeIo()
    io.weeks[REPORT_1208] = {"known_from": KNOWN_1211, "sent": "x",
                             "rows": {"crude_oil": _ix(99, 0, 7, None, "long"), "corn": _ix(50, 50, 50)}}
    io.bars = {"CL=F": bars_to(MON, crude_close), "HO=F": bars_to(MON, 100.0), "RB=F": bars_to(MON, 100.0)}
    io.cftc_rows = [("067651", REPORT_1208, 1, 2, 3, 4)]
    return io


def test_the_opec_report_day_is_on_the_watch_the_night_it_ships_and_a_failed_read_is_unknown():
    io = _oil_io()                                   # no news feed in this test: the read fails
    res = _run(cf.run_daily(MON, io, MON_CLOSE))
    assert (MON, "OPEC_MOMR") in {(r["event_date"], r["event_type"]) for r in io.cal}
    row = io.watch[(MON, "OPEC_MOMR", "crude_oil")]
    assert row["news_class"] == "UNKNOWN" and row["surprise_z"] is None          # never INLINE without a read
    assert row["verdict"] == "against_unread" and row["strict"] is False and row["close_against"] is True
    assert row["release_et"] is None and row["read"] == "mapped" and row["direction"] == "long"
    assert "bearish for oil" in row["crowd_outcome"]
    assert row["fed_read"]["kind"] == "oil_report" and row["fed_read"]["status"] == "not read"
    assert row["fed_read"]["stance"] is None and "no news feed in this test" in row["fed_read"]["error"]
    alert = io.alerts[(MON, "crude_oil", "long", "news")]                        # the live rule: an event + a close against
    assert alert["events"] == "OPEC_MOMR" and alert["news_class"] == "UNKNOWN"
    assert res["alerts"] == 1 and res["sent"] is True and res["status"] == "ok"  # a failed read never blocks the alert
    assert "News unread, closed the way a failure would: Crude Oil long" in io.sent[0]
    assert "OPEC monthly report not read (" in io.sent[0] and "(the report was not read)" in io.sent[0]
    assert "no news feed" in res["label_errors"]["oil report read OPEC_MOMR"]
    assert "no news feed" in res["news_watch"]["errors"]["oil report read OPEC_MOMR"]


@pytest.mark.parametrize("stance,cls,verdict,headline", [
    # crude is a LONG set up (the crowd is short) and closed UP, against the crowd:
    ("bearish", "WITH", "failure", "✅ NEWS FAILURE: Crude Oil long"),          # bearish news favoured the crowd: it failed
    ("bullish", "AGAINST", "followed_news", "➖ No failure: Crude Oil long"),   # bullish news, a close up: it followed
    ("neutral", "INLINE", "against_unread", "News unread, closed the way a failure would: Crude Oil long"),
])
def test_the_read_is_the_news_class_on_the_alert_and_the_row(stance, cls, verdict, headline):
    io = _oil_io()
    io.oil["OPEC_MOMR"] = stance
    res = _run(cf.run_daily(MON, io, MON_CLOSE))
    alert = io.alerts[(MON, "crude_oil", "long", "news")]
    row = io.watch[(MON, "OPEC_MOMR", "crude_oil")]
    assert alert["news_class"] == row["news_class"] == cls and row["verdict"] == verdict and headline in io.sent[0]
    assert row["surprise_z"] == {"bullish": 9.0, "bearish": -9.0, "neutral": 0.0}[stance]
    assert row["fed_read"]["status"] == "ok" and row["fed_read"]["stance"] == stance
    item = alert["detail"]["news"][0]
    assert item["fed_read"]["stance"] == stance
    assert item["read"] == {"bullish": "bullish", "bearish": "bearish", "neutral": "in line"}[stance]
    assert io.sent[0].count(f"OPEC monthly report read {stance.upper()} from 4 news headlines: fixture reason.") == 1
    assert "The report itself was not read." in io.sent[0]
    if stance == "neutral":
        assert "neutral: no read either way for Crude Oil" in io.sent[0] and "in line with forecast" not in item["text"]
        assert item["surprise"] == "the report read neutral"
    else:
        assert f"→ {stance} Crude Oil" in item["text"]
    assert io.oil_calls == ["OPEC_MOMR"] and io.fed_calls == []                  # ONE call, shared by the label and the row
    assert res["news_watch"]["fed_read"] == {"OPEC_MOMR": stance} and "label_errors" not in res
    _run(cf.run_daily(MON, io, MON_CLOSE))                                       # a re-run reuses the stored read
    assert io.oil_calls == ["OPEC_MOMR"] and io.watch[(MON, "OPEC_MOMR", "crude_oil")]["verdict"] == verdict


def test_a_model_failure_or_an_unclear_answer_is_not_read_and_never_neutral():
    io = _oil_io()
    io.oil["OPEC_MOMR"] = orr.OilReadError("the headlines do not say how the report's forecasts changed")
    res = _run(cf.run_daily(MON, io, MON_CLOSE))
    row = io.watch[(MON, "OPEC_MOMR", "crude_oil")]
    assert row["news_class"] == "UNKNOWN" and row["fed_read"]["status"] == "not read" and row["fed_read"]["stance"] is None
    assert "do not say how" in row["fed_read"]["error"] and res["alerts"] == 1 and res["status"] == "ok"
    assert row["fed_read"]["documents"]["headlines"].startswith("read (4")      # what WAS read stays on the row


def test_a_day_with_no_oil_report_makes_no_oil_call_and_a_fed_stance_is_no_oil_read():
    io = _daily_io()                                 # a CPI day for gold: no oil report on the calendar
    io.oil = {"OPEC_MOMR": "bearish", "IEA_OMR": "bearish"}
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert io.oil_calls == [] and io.watch[(WED, "CPI", "gold")]["fed_read"] is None
    # a hawkish / dovish stance on an oil row (or bullish on a Fed row) is not a read of that kind: UNKNOWN
    odd = {"status": "ok", "stance": "hawkish", "kind": "oil_report"}
    assert cf.fed_news_class("OPEC_MOMR", "crude_oil", "long", odd)["cls"] == "UNKNOWN"
    assert cf.fed_news_class("FOMC", "gold", "long", {"status": "ok", "stance": "bullish"})["cls"] == "UNKNOWN"
    # heating oil and gasoline take the same sign; a market outside the three has no mapping
    ok = {"status": "ok", "stance": "bullish", "kind": "oil_report"}
    assert cf.fed_news_class("IEA_OMR", "heating_oil", "short", ok)["cls"] == "WITH"
    assert cf.fed_news_class("IEA_OMR", "unleaded_gas", "long", ok)["cls"] == "AGAINST"
    assert cf.fed_news_class("IEA_OMR", "natural_gas", "long", ok)["cls"] == "UNKNOWN"


# ── the read itself: the feed, the headlines picked, the prompt, the answer ──────────────────────
FIX = Path(__file__).resolve().parent / "fixtures" / "cot_oil_read"
OPEC_DAY, IEA_DAY = date(2026, 11, 11), date(2026, 12, 11)
FEEDS = {"OPEC_MOMR": "google_news_opec_20261111.xml", "IEA_OMR": "google_news_iea_20261211.xml"}
NOW = datetime(2026, 12, 11, 17, 15, tzinfo=_ET)


def _get(status=200, text=None):
    calls = []

    def get(url, params):
        calls.append((url, params))
        et = "IEA_OMR" if params["q"].startswith("IEA") else "OPEC_MOMR"
        return SimpleNamespace(status_code=status, text=(FIX / FEEDS[et]).read_text() if text is None else text)
    get.calls = calls
    return get


def test_only_the_days_headlines_that_name_the_agency_and_the_balance_are_read():
    items = orr.parse_feed((FIX / FEEDS["IEA_OMR"]).read_text())
    assert len(items) == 38 and all(i["published"].tzinfo is not None for i in items)
    assert items[1]["title"] == "IEA dims hopes for a 2027 oil supply rebound as tanker attacks threaten recovery"
    assert items[1]["source"] == "CNBC"                              # the publisher is split off the title
    picked = orr.pick_headlines(items, "IEA_OMR", IEA_DAY)
    titles = [h["title"] for h in picked]
    assert len(picked) == 32 and all(h["published"].date() == IEA_DAY for h in picked)
    assert "IEA cuts 2027 oil supply forecast as disruptions intensify" in titles
    assert "World oil market to see smaller surplus in 2027, IEA says" in titles
    assert len(set(titles)) == len(titles)                           # one per distinct title (syndicated copies dropped)
    assert picked == sorted(picked, key=lambda h: h["published"])
    # not the day before, not the day after, not the agency's own page title, not a headline that names no agency
    assert not [t for t in titles if "CEOWORLD" in t or t.startswith("Oil Market Report")]
    assert orr.pick_headlines(items, "IEA_OMR", date(2026, 12, 9)) == []
    # nothing published after `now` is read (a clock check: the 17:15 run reads what exists at 17:15)
    early = orr.pick_headlines(items, "IEA_OMR", IEA_DAY, datetime(2026, 12, 11, 6, 0, tzinfo=_ET))
    assert 0 < len(early) < len(picked)
    # the OPEC feed read as the IEA's has no IEA-report headline of 11-11
    opec = orr.parse_feed((FIX / FEEDS["OPEC_MOMR"]).read_text())
    assert orr.pick_headlines(opec, "IEA_OMR", OPEC_DAY) == []
    assert len(orr.pick_headlines(opec, "OPEC_MOMR", OPEC_DAY)) == 10


def test_fetch_is_one_request_and_a_refusal_or_a_thin_feed_is_an_error_not_a_read():
    get = _get()
    docs = orr.fetch_headlines(IEA_DAY, "IEA_OMR", get, NOW)
    assert len(get.calls) == 1 and get.calls[0][0] == "https://news.google.com/rss/search"
    assert get.calls[0][1]["q"] == "IEA oil market report demand supply forecast when:2d"
    assert docs["event_type"] == "IEA_OMR" and docs["day"] == "2026-12-11" and len(docs["headlines"]) == 30      # two more came out after 17:15 ET
    assert docs["documents"] == {"report": orr.REPORT_NOT_READ, "headlines": "read (30 news headlines of the day)"}
    with pytest.raises(orr.OilReadError, match="answered 403"):
        orr.fetch_headlines(IEA_DAY, "IEA_OMR", _get(status=403), NOW)
    with pytest.raises(orr.OilReadError, match=r"only 0 headline\(s\) about the IEA report dated 2026-12-14"):
        orr.fetch_headlines(date(2026, 12, 14), "IEA_OMR", get, datetime(2026, 12, 14, 17, 15, tzinfo=_ET))
    # four on-topic headlines of the day are still too few (the 12-13 replay: a three-headline set gave a verdict
    # against its own reason twice in three runs)
    four = "<rss><channel>" + "".join(
        f"<item><title>IEA cuts oil demand forecast {i} - Wire</title><pubDate>Fri, 11 Dec 2026 12:0{i}:00 GMT</pubDate>"
        "<source>Wire</source></item>" for i in range(4)) + "</channel></rss>"
    with pytest.raises(orr.OilReadError, match=r"only 4 headline\(s\).*5 needed"):
        orr.fetch_headlines(IEA_DAY, "IEA_OMR", _get(text=four), NOW)
    assert orr.MIN_HEADLINES == 5
    with pytest.raises(orr.OilReadError, match="no oil report read"):
        orr.fetch_headlines(IEA_DAY, "FOMC", get, NOW)


def test_the_prompt_carries_the_headlines_and_asks_for_the_verdict_first_with_a_way_to_say_unclear():
    docs = orr.fetch_headlines(IEA_DAY, "IEA_OMR", _get(), NOW)
    prompt = orr.build_prompt(docs)
    assert prompt.startswith("IEA monthly oil market report, released 2026-12-11.")
    assert prompt.count("\n- ") == 30 and "- IEA lowers 2027 oil supply forecast by 1.3M bpd (Breakingthenews.net)" in prompt
    assert prompt.endswith("The report itself is not included.")
    assert orr.SYSTEM.splitlines()[-3] == "VERDICT: BULLISH | BEARISH | NEUTRAL | UNCLEAR"
    assert orr.SYSTEM.splitlines()[-1].startswith("CONFIRM: ")
    assert "verdict line FIRST" in orr.SYSTEM and "Do not guess" in orr.SYSTEM


def test_the_answer_parser_takes_a_verdict_line_first_and_unclear_is_never_a_stance():
    assert orr.parse_answer("VERDICT: BULLISH\nREASON: Supply forecast cut by 1.3M bpd.\nCONFIRM: BULLISH") == (
        "bullish", "Supply forecast cut by 1.3M bpd.")
    assert orr.parse_answer("**VERDICT: bearish**\n\nREASON: Demand growth was cut.\n\n**CONFIRM:** BEARISH")[0] == "bearish"
    assert orr.parse_answer("VERDICT: NEUTRAL\nREASON: Forecasts unchanged.\nCONFIRM: NEUTRAL.")[0] == "neutral"
    for unclear in ("VERDICT: UNCLEAR\nREASON: Only output figures are given.\nCONFIRM: UNCLEAR",
                    "VERDICT: UNCLEAR\nREASON: Only output figures are given.",
                    "VERDICT: BEARISH\nREASON: On reflection nothing states a revision.\nCONFIRM: UNCLEAR"):
        with pytest.raises(orr.OilReadError, match="do not say how"):
            orr.parse_answer(unclear)
    for bad in ("", "The report looks bullish.\nVERDICT: BULLISH\nCONFIRM: BULLISH", "VERDICT: MIXED\nCONFIRM: MIXED"):
        with pytest.raises(orr.OilReadError):
            orr.parse_answer(bad)
    with pytest.raises(orr.OilReadError, match="confirm line"):
        orr.parse_answer("VERDICT: BULLISH\nREASON: Supply forecast cut by 1.3M bpd.")
    long = ("VERDICT: BEARISH\nREASON: " + " ".join(f"Sentence number {i} says demand growth was cut." for i in range(12))
            + "\nCONFIRM: BEARISH")
    assert len(orr.parse_answer(long)[1]) <= orr.REASON_MAX_CHARS and orr.parse_answer(long)[1].endswith("was cut.")


def test_a_verdict_the_models_own_reason_does_not_support_is_discarded():
    """The 12-13 replay, live IEA set of three headlines, run 1 and run 3 (scripts/probes/_oil_read_1213/replay_1213.out):
    the answer opened BEARISH and its reason said a smaller surplus is bullish. The confirm line makes that a failed
    read instead of a false stance."""
    said = ("VERDICT: BEARISH\n\nREASON: The IEA cut its 2027 surplus forecast to 2.5 million barrels a day, which is a "
            "smaller surplus and a tighter balance, so on balance this points bullish rather than bearish.\nCONFIRM: BULLISH")
    with pytest.raises(orr.OilReadError, match=r"verdict \(BEARISH\) and its own reason \(BULLISH\) disagree"):
        orr.parse_answer(said)


class _Client:
    def __init__(self, text="VERDICT: BULLISH\nREASON: Supply forecast cut.\nCONFIRM: BULLISH", stop="end_turn"):
        self.kw, self._text, self._stop = None, text, stop
        self.messages = self

    async def create(self, **kw):
        self.kw = kw
        return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking="..."),
                                        SimpleNamespace(type="text", text=self._text)],
                               stop_reason=self._stop, usage=SimpleNamespace(input_tokens=900, output_tokens=60), model="x")


@pytest.fixture
def _no_spend_log(monkeypatch):
    from agents.market_intelligence import spend_tracker

    async def noop(**kw):
        return None
    monkeypatch.setattr(spend_tracker, "log_anthropic_call_safe", noop)


def test_one_call_no_tool_no_forced_choice_on_a_tracked_role(_no_spend_log):
    from shared import llm_call_sites, llm_models, output_ceilings
    docs = orr.fetch_headlines(IEA_DAY, "IEA_OMR", _get(), NOW)
    c = _Client()
    out = asyncio.run(orr.classify(docs, client=c))
    assert out["stance"] == "bullish" and out["reason"] == "Supply forecast cut." and out["input_tokens"] == 900
    assert set(c.kw) == {"model", "max_tokens", "system", "messages"}          # no tools, no tool_choice
    assert c.kw["model"] == llm_models.COT_OIL_REPORT_READ_MODEL == out["model"]
    assert c.kw["max_tokens"] == output_ceilings.max_tokens_for("cot_oil_read")
    assert llm_models.RESOLVED_ROLES["COT_OIL_REPORT_READ_MODEL"] == "sonnet"
    assert "COT_OIL_REPORT_READ_MODEL" in llm_models.ROLE_LABELS
    assert output_ceilings.CEILINGS["cot_oil_read"].role == "COT_OIL_REPORT_READ_MODEL"
    assert llm_call_sites.CALL_SITES["agents.market_intelligence.cot_oil_read:classify"] == "COT_OIL_REPORT_READ_MODEL"
    with pytest.raises(orr.OilReadError, match="cut off"):
        asyncio.run(orr.classify(docs, client=_Client(stop="max_tokens")))
    with pytest.raises(orr.OilReadError, match="do not say how"):
        asyncio.run(orr.classify(docs, client=_Client(text="VERDICT: UNCLEAR\nREASON: Output figures only.\nCONFIRM: UNCLEAR")))
    with pytest.raises(orr.OilReadError, match="disagree"):
        asyncio.run(orr.classify(docs, client=_Client(text="VERDICT: BEARISH\nREASON: A smaller surplus.\nCONFIRM: BULLISH")))


def test_the_stored_read_says_what_was_read_and_a_failed_one_carries_no_stance():
    docs = orr.fetch_headlines(IEA_DAY, "IEA_OMR", _get(), NOW)
    ok = orr.read_ok("IEA_OMR", docs, {"stance": "bullish", "reason": "The 2027 supply forecast was cut by 1.3M bpd",
                                       "model": "m"}, NOW)
    assert ok["kind"] == "oil_report" and ok["status"] == "ok" and ok["stance"] == "bullish"
    assert ok["line"] == "IEA monthly report read BULLISH from 30 news headlines"
    assert ok["text"] == ("IEA monthly report read BULLISH from 30 news headlines: The 2027 supply forecast was cut by "
                          "1.3M bpd. The report itself was not read.")
    assert len(ok["headlines"]) == 30 and ok["sources"] == [orr.NEWS_URL] and ok["read_at"].startswith("2026-12-11T17:15")
    bad = orr.read_failed("OPEC_MOMR", "OilReadError: the news feed answered 403", NOW)
    assert bad["status"] == "not read" and bad["stance"] is None and bad["kind"] == "oil_report"
    assert bad["text"] == bad["line"] == "OPEC monthly report not read (OilReadError: the news feed answered 403)"
    # through the mapping: not read is UNKNOWN on every oil market, whichever way it is set up
    for m in OIL:
        for d in ("long", "short"):
            assert cf.fed_news_class("OPEC_MOMR", m, d, bad)["cls"] == "UNKNOWN"
