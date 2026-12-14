"""COT family, the 2026-12-06 news-gap fixes, replayed against stored prod answers.

Fixture: scripts/probes/_cot_gaps_1206/replay_1204.json (build_replay.py) = every alert since the family went live (39)
and every news-watch row of 11-27..12-11 (72) as the 12-04 18:30 ET export held them, prod's calendar 11-28..12-12, and
the news_sign / release_label of main BEFORE these changes. Each test checks that EVERYTHING outside the change replays
identically and that the change itself is exactly the derived set (so it fails on the old code).
"""
import json
from datetime import date, datetime
from pathlib import Path

from agents.market_intelligence import cot_family as cf

REPO = Path(__file__).resolve().parent.parent
REPLAY = json.loads((REPO / "scripts/probes/_cot_gaps_1206/replay_1204.json").read_text())

# ── item 1: copper and platinum take gold / silver's sign on US inflation news and the Fed rate ──
RATES_TYPES = frozenset(cf._INFLATION) | {"FOMC"}
RATES_METALS = ("copper", "platinum")


def _changed_pair(et: str, m: str) -> bool:
    return m in RATES_METALS and et in RATES_TYPES


def _cls(et, m, direction, day, z):
    """news_class re-derived from a STORED surprise z (the value the alert / watch row was scored on)."""
    src = cf._EIA_OF.get(m) if et == "EIA_PETRO" else et
    return cf.news_class(et, m, direction, day, {(day, src): {"z": z, "text": ""}})["cls"]


def test_the_sign_table_differs_from_main_in_exactly_the_copper_platinum_rates_pairs():
    old = {tuple(k.split("|")): v for k, v in REPLAY["main_news_sign"].items()}
    changed = {p for p, v in old.items() if cf.news_sign(*p) != v}
    # 2026-12-13 (#727 part 6), on purpose: the Fed minutes are READ now, so they take the Fed decision's sign for every
    # market (main had no mapping for them at all); nothing else moved
    minutes = {p for p in changed if p[0] == "FED_MINUTES"}
    assert minutes == {p for p in old if p[0] == "FED_MINUTES"} and minutes
    assert all(old[p] is None and cf.news_sign(*p) == cf.news_sign("FOMC", p[1]) for p in minutes)
    changed -= minutes
    assert changed == {p for p in old if _changed_pair(*p)}
    assert len(changed) == 2 * len(RATES_TYPES) == 10
    for et, m in changed:
        assert old[(et, m)] == 0 and cf.news_sign(et, m) == cf.news_sign(et, "gold") == -1
    # growth data and palladium keep the research's reading
    for et in cf._GROWTH:
        assert cf.news_sign(et, "copper") == 1 and cf.news_sign(et, "platinum") == 0
    assert all(cf.news_sign(et, "palladium") == 0 for et in RATES_TYPES | set(cf._GROWTH))


def test_replay_every_stored_alert_is_unchanged_outside_copper_and_platinum_rates_items():
    changed_alerts, n_items = set(), 0
    for a in REPLAY["alerts"]:
        day = date.fromisoformat(a["alert_date"])
        new = []
        for it in a["news"]:
            if it["z"] is None:                       # no consensus figure: nothing to re-derive
                new.append(it["class"])
                continue
            c = _cls(it["event"], a["market"], a["direction"], day, it["z"])
            n_items += 1
            if not _changed_pair(it["event"], a["market"]):
                assert c == it["class"], (a["alert_date"], a["market"], it["event"])
            new.append(c)
        if a["news"] and cf.overall_class(new) != a["news_class"]:
            changed_alerts.add((a["alert_date"], a["market"], a["news_class"], cf.overall_class(new)))
    assert n_items >= 40
    # the alert-level label moves on three stored alerts, all copper / platinum. 11-25: hotter core PCE (z 0.31) reads
    # bearish for both, as it already did for gold and silver that day. 12-03: cooler ISM services prices paid reads
    # bullish platinum, so its up close followed the news (it read "no clear read" before).
    assert changed_alerts == {("2026-11-25", "copper", "AGAINST", "WITH"), ("2026-11-25", "platinum", "AMBIG", "WITH"),
                              ("2026-12-03", "platinum", "AMBIG", "AGAINST")}


def test_replay_every_stored_watch_row_is_unchanged_outside_copper_and_platinum_rates_rows():
    moved = set()
    for w in REPLAY["watch"]:
        et, m, d = w["event"], w["market"], w["direction"]
        day = date.fromisoformat(w["event_date"])
        read = cf.watch_read(et, m)
        c = _cls(et, m, d, day, w["surprise_z"]) if w["surprise_z"] is not None else w["news_class"]
        v = cf.watch_verdict(w["close_z"], d, c, w["first_minute"]) if w["verdict"] else (None, None)
        same = read == w["read"] and (not w["verdict"] or (c == w["news_class"] and v == (w["verdict"], w["strict"])))
        if not _changed_pair(et, m):
            assert same, (w["event_date"], et, m)
        elif not same:
            moved.add((w["event_date"], et, m, w["read"], read, w["verdict"], v[0]))
    assert moved == {
        ("2026-12-01", "ISM_PRICES", "copper", "ambiguous", "mapped", "against_unread", "against_unread"),   # in line
        ("2026-12-03", "ISM_PRICES", "copper", "ambiguous", "mapped", "against_unread", "followed_news"),
        ("2026-12-01", "ISM_PRICES", "platinum", "ambiguous", "mapped", "no_failure", "no_failure"),
        ("2026-12-03", "ISM_PRICES", "platinum", "ambiguous", "mapped", "against_unread", "followed_news"),
        ("2026-12-09", "FOMC", "copper", "ambiguous", "mapped", None, None),
        ("2026-12-09", "FOMC", "platinum", "ambiguous", "mapped", None, None),
        ("2026-12-10", "CPI", "copper", "ambiguous", "mapped", None, None),
        ("2026-12-10", "CPI", "platinum", "ambiguous", "mapped", None, None)}
    # the week he said held no metals news failure (12-01..12-04) gains none: no copper / platinum row becomes one
    assert not any(v in ("failure", "failure_full") for *_x, v in moved)


def test_copper_and_platinum_cards_now_carry_the_watch_sentence_for_fomc_and_cpi():
    for m in RATES_METALS:
        for et in ("FOMC", "CPI", "PCE", "ISM_PRICES", "PPI"):
            s = cf.crowd_outcome_words(et, m, "long", [])
            mk = cf.name_of(m).title()
            assert s.split(". A failure")[0].endswith(f"pays no interest and is priced in dollars → bearish {mk}"), (et, m, s)
            assert "then a close UP" in s
        assert cf.why_words("CPI", m, 1.0).endswith(f"→ bearish {cf.name_of(m).title()}")
        assert cf.why_words("CPI", m, -1.0).endswith(f"→ bullish {cf.name_of(m).title()}")
    assert cf.why_words("ISM", "copper", 1.0).endswith("→ bullish Copper")           # growth: unchanged (demand)
    assert cf.why_words("NFP", "platinum", 1.0) == "" and cf.why_words("CPI", "palladium", 1.0) == ""


# ── item 2 (12-06): the FOMC read was the rate only and every surface said "statement not read". REPLACED 2026-12-13
# (#727 part 6): the statement and projections ARE read, the name is "US Fed decision", and "not read" appears only on a
# row whose read failed (tests/test_cot_fed_read.py owns the new behaviour). What stays pinned here: the label change is
# confined to FOMC, and a rate-only item (no read attempted: every alert stored before 12-13) keeps main's classes. ──
FOMC_LABEL = "US Fed decision"
FED = date(2026, 12, 9)


def test_release_labels_differ_from_main_only_for_fomc():
    old = REPLAY["main_release_label"]
    assert {et for et, lab in old.items() if cf.release_label(et) != lab} == {"FOMC"}
    assert old["FOMC"] == "US Fed rate decision" and cf.release_label("FOMC") == FOMC_LABEL


def test_a_rate_only_fomc_item_keeps_mains_classes_and_no_surface_says_rate_only_any_more():
    def fx(actual):
        return cf.surprises_from_fx([{"date": "2026-12-09T19:00:00.000Z", "name": "Fed Interest Rate Decision",
                                      "actual": actual, "forecast": "4.25%", "previous": "4%"}])
    rate, flat = fx("4.5%"), fx("4.25%")
    hot = cf.news_item("FOMC", "gold", "long", cf.news_class("FOMC", "gold", "long", FED, rate), {"status": "ok"})
    inl = cf.news_item("FOMC", "gold", "long", cf.news_class("FOMC", "gold", "long", FED, flat), {"status": "ok"})
    assert hot["text"].startswith(FOMC_LABEL + ": the Fed rate 4.5% vs 4.25% forecast")
    assert inl["text"].startswith(FOMC_LABEL + ":")
    assert inl["text"].endswith("in line with forecast: no read either way for Gold")
    a = {"market": "gold", "direction": "long", "kinds": ["news"], "z": 0.8, "news_class": "WITH",
         "first_minute": {"status": "ok", "move": 0.3}, "news_detail": [hot]}
    assert cf.alert_verdict(a) == ("0", f"NEWS FAILURE: bearish news ({FOMC_LABEL}), first move down, closed UP")
    assert cf.crowd_outcome_words("FOMC", "gold", "long", []).startswith(FOMC_LABEL + ":")
    sql = (REPO / "scripts" / "export_cot_snapshot.sql").read_text()
    assert "('FOMC', 'US', 'Fed decision', 'fed'," in sql
    for text in (hot["text"], inl["text"], cf.crowd_outcome_words("FOMC", "gold", "long", []), cf.release_label("FOMC")):
        assert "rate only" not in text and "statement not read" not in text
    # the export keeps the 12-06 caveat ONLY on a judged FOMC row that carries no Fed read (the rows before 12-13)
    assert sql.count("rate only, statement not read") == 1 and "IS DISTINCT FROM 'object'" in sql
    assert hot["class"] == "WITH" and inl["class"] == "INLINE"


# ── item 3: the 10-year notes' close on an inflation / Fed day, recorded on the card and read by nothing ──
from tests.test_cot_family import (AFTER_CLOSE, WED, FakeIo, _daily_io, _fx, _no_real_send, _run,  # noqa: E402,F401
                                   bars_to)


def _cpi_day(notes_close):
    io = _daily_io()                                    # gold set up short; CPI 08:30 ET; gold closed DOWN (an alert)
    io.minutes["GC=F"] = [(datetime(2026, 11, 11, 8, 29, tzinfo=cf._ET), 100.0),
                          (datetime(2026, 11, 11, 8, 30, tzinfo=cf._ET), 101.0)]
    io.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]
    if notes_close is not None:
        io.bars["ZN=F"] = bars_to(WED, notes_close)
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    return io, res


def _strip_bond(rows):
    return {k: {c: v for c, v in r.items() if c != "bond_close"} for k, r in rows.items()}


def test_the_bond_close_is_recorded_on_the_card_and_changes_nothing_else():
    down, r_down = _cpi_day(99.0)                       # notes price down 0.5 of a range = yields up
    up, r_up = _cpi_day(101.0)
    row_d, row_u = down.watch[(WED, "CPI", "gold")], up.watch[(WED, "CPI", "gold")]
    assert row_d["bond_close"]["text"] == "10-year notes closed down 0.50 of a day's range (yields up)"
    assert row_u["bond_close"]["text"] == "10-year notes closed up 0.50 of a day's range (yields down)"
    assert row_d["bond_close"]["move"] == "down" and row_d["bond_close"]["z"] == -0.5
    # flipping the notes changes no alert, message, class, verdict or audit outcome
    assert down.alerts == up.alerts and down.sent == up.sent and len(down.sent) == 1
    assert _strip_bond(down.watch) == _strip_bond(up.watch)
    assert r_down["alerts"] == r_up["alerts"] == 1 and r_down["problems"] == r_up["problems"] == []
    assert "10-year" not in down.sent[0]                  # Telegram is untouched: the card only


def test_a_notes_read_failure_is_recorded_never_paged_and_the_card_says_not_read():
    io = _daily_io()
    io.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]
    io.bar_fail = {"ZN=F"}
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert res["problems"] == [] and res["alerts"] == 1
    assert "bond" in res["news_watch"]["errors"]
    b = io.watch[(WED, "CPI", "gold")]["bond_close"]
    assert b["status"] == "not read" and b["text"] == "10-year notes: not read today"
    io2 = _daily_io()                                    # no ZN=F bars served at all: an honest "no bar"
    io2.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]
    _run(cf.run_daily(WED, io2, AFTER_CLOSE))
    assert io2.watch[(WED, "CPI", "gold")]["bond_close"]["status"] == "no bar"


def test_only_the_four_rates_types_carry_it_and_other_days_read_no_notes():
    assert cf.BOND_TYPES == {"CPI", "PCE", "ISM_PRICES", "FOMC"}
    io = _daily_io()
    io.cal = [{"event_date": WED, "event_type": "NFP", "release_et": datetime(2026, 11, 11, 8, 30, tzinfo=cf._ET),
               "source": "s"}]
    io.fx = [_fx("Non Farm Payrolls", "250K", "150K")]
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert io.watch[(WED, "NFP", "gold")]["bond_close"] is None and "ZN=F" not in io.bar_calls


def test_a_rejudged_row_keeps_its_stored_bond_close():
    ev = {"event_date": WED, "event_type": "CPI", "release_et": None}
    stored = cf.bond_reaction(cf.features_at(bars_to(WED, 99.0), WED))
    old = {"series": [], "forecast_seen_at": None, "bond_close": stored}
    row = cf.judged_watch_row(ev, "gold", "short", "main", WED, old, None, {"cls": "UNKNOWN", "z": None},
                              {"status": "not read"}, cf.features_at(bars_to(WED, 99.0), WED), False, AFTER_CLOSE)
    assert row["bond_close"] == stored
    nfp = cf.judged_watch_row({**ev, "event_type": "NFP"}, "gold", "short", "main", WED, old, None,
                              {"cls": "UNKNOWN", "z": None}, {"status": "not read"}, None, False, AFTER_CLOSE, stored)
    assert nfp["bond_close"] is None


def test_the_column_is_added_idempotently_to_the_familys_own_table_at_init():
    import re
    from agents.market_intelligence import db
    stmts = [s.strip() for s in db._COT_FAMILY_COLUMNS_DDL.split(";") if s.strip()]
    assert stmts == ["ALTER TABLE mi_cot_news_watch ADD COLUMN IF NOT EXISTS bond_close JSONB",
                     "ALTER TABLE mi_cot_news_watch ADD COLUMN IF NOT EXISTS settle_check JSONB",   # 12-12 (#727)
                     "ALTER TABLE mi_cot_news_watch ADD COLUMN IF NOT EXISTS fed_read JSONB"]       # 12-13 (#727 part 6)
    assert re.search(r"^\s+bond_close\s+JSONB,", db._COT_FAMILY_DDL, re.M)          # a new install has it too


# ── item 4: the USDA monthly fats and oils report (after the grains close) as a watched soybean oil day ──
NASS = json.loads((REPO / "scripts/probes/_cot_gaps_1206/nass_fats_oils_releases.json").read_text())


def test_the_rule_reproduces_every_listed_release_but_the_2025_shutdown():
    listed = {date.fromisoformat(d) for d in NASS["release_dates"]}
    ruled = set(cf.usda_fats_oils_dates(date(2023, 8, 1), date(2026, 12, 31)))
    assert len(listed) == 40 and len(listed & ruled) == 38
    assert listed - ruled == {date(2025, 11, 21), date(2025, 12, 10)}           # the shutdown catch-up releases
    assert ruled - listed == {date(2025, 10, 1), date(2025, 11, 3), date(2025, 12, 1)}
    assert date(2026, 12, 1) in ruled and cf.usda_fats_oils_dates(date(2027, 1, 1), date(2027, 1, 31)) == [date(2027, 1, 4)]


def test_the_12_01_release_is_the_12_02_soybean_oil_session_with_no_read():
    rows = cf.calendar_rows_from_usda_fats_oils(date(2026, 11, 30), date(2026, 12, 6))
    assert [(r["event_date"], r["event_type"], r["release_et"]) for r in rows] == [
        (date(2026, 12, 2), "USDA_FATS_OILS", datetime(2026, 12, 1, 15, 0, tzinfo=cf._ET))]
    assert cf.markets_for_event("USDA_FATS_OILS") == ("soybean_oil",)
    assert cf.news_sign("USDA_FATS_OILS", "soybean_oil") is None
    assert cf.watch_series_names("USDA_FATS_OILS", "soybean_oil") == []
    assert cf.watch_read("USDA_FATS_OILS", "soybean_oil") == "none"
    assert cf.news_class("USDA_FATS_OILS", "soybean_oil", "long", date(2026, 12, 2), {})["cls"] == "UNKNOWN"
    assert cf.release_label("USDA_FATS_OILS") == "US USDA monthly fats and oils stocks report"
    # a Friday release is Monday's session
    fri = cf.calendar_rows_from_usda_fats_oils(date(2026, 5, 1), date(2026, 5, 8))
    assert [r["event_date"] for r in fri] == [date(2026, 5, 4)]
    # the release minute finds the grains shut (last bar 14:19 ET): no first-minute read
    shut = [(datetime(2026, 12, 1, 14, 19, tzinfo=cf._ET), 70.0)]
    assert cf.first_minute(shut, rows[0]["release_et"], 1.0, "long")["status"] == "no bar just before the release"
    # the 12-02 shape: soybean oil long (the crowd short) closes UP on that session -> a news alert (no consensus read)
    feat = cf.features_at(bars_to(date(2026, 12, 2), 101.0), date(2026, 12, 2))
    hit = cf.detect("soybean_oil", "long", feat, ["USDA_FATS_OILS"], {})
    assert hit is not None and hit["kinds"] == ["news"] and hit["events"] == ["USDA_FATS_OILS"]


def test_the_monday_refresh_and_the_past_reader_carry_the_rows():
    io = FakeIo()
    res = _run(cf.refresh_calendar(io, date(2026, 11, 30)))
    assert "usda fats and oils" not in res["errors"]
    assert [(r["event_date"], r["source"]) for r in io.cal if r["event_type"] == "USDA_FATS_OILS"] == [
        (date(2026, 12, 2), cf.USDA_FATS_OILS_SOURCE), (date(2027, 1, 5), cf.USDA_FATS_OILS_SOURCE)]
    past, _failed = _run(cf.read_past_calendar(FakeIo(), date(2026, 12, 1), date(2026, 12, 4)))
    assert [r["event_date"] for r in past if r["event_type"] == "USDA_FATS_OILS"] == [date(2026, 12, 2)]


def test_every_existing_type_keeps_main_keying():
    """The same stored answers and rules through the new builders give main's rows exactly (the new type is keyed by
    its own builder; session_date is unchanged)."""
    probes = REPO / "scripts/probes/_cot_events_1117"
    rows = []
    for country in ("united-states", "australia"):
        rows += cf.calendar_rows_from_fx(json.loads((probes / f"{country}.json").read_text()), country)
    rows += cf.calendar_rows_from_usda_exports(date(2023, 8, 1), date(2027, 3, 31))
    rows += cf.calendar_rows_from_opec((date(2026, 11, 29),))   # the table as recorded in the replay; later dates add rows
    rows += cf.calendar_rows_from_wasde([date(2026, 12, 10), date(2027, 1, 12)])
    got = sorted({(str(r["event_date"]), r["event_type"], r["release_et"].isoformat() if r["release_et"] else None,
                   r["source"]) for r in rows})
    assert [list(k) for k in got] == REPLAY["main_calendar_keying"] and len(got) == 294
    # prod's stored calendar 11-28..12-12: every row's session is the one session_date gives its release time
    n = 0
    for r in REPLAY["calendar"]:
        if r["release_et"] is None:
            continue
        ts = datetime.fromisoformat(r["release_et"].replace("+00", "+00:00")).astimezone(cf._ET)
        assert str(cf.session_date(ts, earnings=r["event_type"].startswith("EARN_"))) == r["event_date"], r
        n += 1
    assert n == 18
    # a 15:00 ET release of any OTHER type stays on its own day (only the new type moves)
    assert cf.session_date(datetime(2026, 12, 1, 15, 0, tzinfo=cf._ET)) == date(2026, 12, 1)


def test_the_export_ships_bond_close_without_needing_the_column():
    sql = (REPO / "scripts" / "export_cot_snapshot.sql").read_text()
    assert "'bond_close', to_jsonb(nw) -> 'bond_close'," in sql and "nw.bond_close" not in sql
    assert "`bond_close`" in (REPO / "docs" / "architecture" / "cot_snapshot.md").read_text()


# ── #727 (7), his 12-10 ruling: the notes' close is 5 pm to 5 pm — both closes from 16:59 ET minute bars ──
TUE = date(2026, 11, 10)


def _m(h, mi, c, day=WED):
    return (datetime(day.year, day.month, day.day, h, mi, tzinfo=cf._ET), c)


def test_the_notes_read_is_1659_to_1659_not_last_trade_against_a_settlement():
    io = _daily_io()
    io.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]
    io.bars["ZN=F"] = bars_to(WED, 100.0)       # the 12-10 shape: daily says flat (prior close = another contract)
    io.minutes["ZN=F"] = [_m(16, 59, 99.5, TUE), _m(16, 58, 99.2), _m(16, 59, 100.5), _m(17, 0, 98.0)]  # 17:00 = next session
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    b = io.watch[(WED, "CPI", "gold")]["bond_close"]
    assert (b["close"], b["prev_close"], b["z"], b["move"]) == (100.5, 99.5, 0.5, "up")
    assert b["close_source"] == "16:59 minute"


def test_without_both_late_minute_bars_the_daily_read_stands_and_says_so():
    daily = bars_to(WED, 99.0)
    feat, src = cf.notes_close_feat(daily, [_m(16, 30, 101.0), _m(16, 59, 100.0, TUE)], WED)  # 16:30 is outside 16:45-16:59
    assert src == "daily bar" and feat["close"] == 99.0 and feat["prev_close"] == 100.0
    feat, src = cf.notes_close_feat(daily, [_m(16, 59, 101.0)], WED)                         # no previous-session minute
    assert src == "daily bar" and feat["close"] == 99.0
    feat, src = cf.notes_close_feat(daily, [_m(16, 50, 100.0, TUE), _m(16, 47, 101.0)], WED)  # thin minutes stand in
    assert src == "16:59 minute" and feat["close"] == 101.0 and feat["prev_close"] == 100.0 and feat["z"] == 0.5
    assert feat["atr"] == cf.features_at(daily, WED)["atr"]                                   # the ATR is the daily one


def test_a_failed_notes_minute_pull_keeps_the_daily_close_and_is_recorded():
    io = _daily_io()
    io.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]
    io.bars["ZN=F"] = bars_to(WED, 99.0)

    def boom(t):
        if t == "ZN=F":
            raise RuntimeError("yahoo minutes down")
        return io.minutes.get(t, [])
    io.minute_bars = boom
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    b = io.watch[(WED, "CPI", "gold")]["bond_close"]
    assert b["close"] == 99.0 and b["close_source"] == "daily bar" and "bond minutes" in res["news_watch"]["errors"]
    assert res["problems"] == []
