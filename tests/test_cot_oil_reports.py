"""COT family — the monthly oil agency reports (2026-12-13): OPEC's Monthly Oil Market Report and the IEA's Oil Market
Report are watched news days for crude oil, heating oil and unleaded gas.

Offline: every network and model call here is a fake.
"""
from datetime import date, datetime, timedelta

from agents.market_intelligence import cot_family as cf
from shared.dates import _ET
from tests.test_cot_family import FakeIo, _ix, _no_real_send, _run, bars_to  # noqa: F401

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


def test_the_opec_report_day_is_on_the_watch_the_night_it_ships_and_reads_unknown_without_a_read():
    io = _oil_io()
    res = _run(cf.run_daily(MON, io, MON_CLOSE))
    assert (MON, "OPEC_MOMR") in {(r["event_date"], r["event_type"]) for r in io.cal}
    row = io.watch[(MON, "OPEC_MOMR", "crude_oil")]
    assert row["news_class"] == "UNKNOWN" and row["surprise_z"] is None          # never INLINE without a read
    assert row["verdict"] == "against_unread" and row["strict"] is False and row["close_against"] is True
    assert row["release_et"] is None and row["read"] == "mapped" and row["direction"] == "long"
    assert "bearish for oil" in row["crowd_outcome"]
    alert = io.alerts[(MON, "crude_oil", "long", "news")]                        # the live rule: an event + a close against
    assert alert["events"] == "OPEC_MOMR" and alert["news_class"] == "UNKNOWN"
    assert res["alerts"] == 1 and "News unread, closed the way a failure would: Crude Oil long" in io.sent[0]
