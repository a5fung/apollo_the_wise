"""Two CFTC reports a week (operator 2026-12-20, "yes, fix": keep both weekly releases and count the lookback in
releases).

From the 2026-12-16 release the CFTC publishes the futures-only report twice a week: Wednesday (data as of Monday) and
Friday (data as of Wednesday). The old code keyed every report by the Tuesday of its week, so the pair collapsed into
one slot: the Monday report fell out of every lookback window, the Friday run compared itself with LAST WEEK's report
and sent the same "new set up" Friday alert a second time. Against that code (d2ac563d) 15 of the 16 cases fail: 7 on
behaviour, 8 only because it lacks a name or argument (release_dates, index_at's release list, the recompute). The one
that passes, the daily known-from case, pins a rule this change leaves alone.
"""
from __future__ import annotations

import math
import random
import re
from datetime import date, timedelta

import pytest

from agents.market_intelligence import cot_family as cf
from tests.test_cot_family import (KNOWN, NETS, REPORT, FakeIo, _nets_by_code, _no_real_send, _run,  # noqa: F401
                                   bars_to, weekdays_to)

MON, WED_R = date(2026, 12, 14), date(2026, 12, 16)      # the first pair: as-of Monday, as-of Wednesday


def _weekly(start: date, n: int) -> list[date]:
    return [start + timedelta(days=7 * i) for i in range(n)]


# ── the series: every report under its own date, in date order ───────────────────────────────────────────────
def test_two_reports_in_one_week_are_both_kept_under_their_own_dates():
    rows = {"X": {date(2026, 12, 8): (1, 1, 1), MON: (2, 2, 2), WED_R: (3, 3, 3)}}
    ser = cf.build_series(rows, ("X",))
    assert list(ser) == [date(2026, 12, 8), MON, WED_R]
    assert [v[0] for v in ser.values()] == [1, 2, 3] and all(v[3] == d for d, v in ser.items())
    assert cf.tuesday_of(MON) == cf.tuesday_of(WED_R)            # the collision the Tuesday key had


def test_the_series_does_not_depend_on_the_order_the_rows_were_read_in():
    """mi_cot_nets_weekly was read with no ORDER BY, and under the Tuesday key the LAST row read won its week: a run
    could have scored Monday's numbers under Wednesday's date. Now every order gives one series, and the read is
    ordered."""
    dates = _weekly(date(2026, 10, 6), 10) + [MON, WED_R]
    vals = {d: (i * 7 % 11, -i, i * i) for i, d in enumerate(dates)}
    want = cf.build_series({"X": dict(sorted(vals.items()))}, ("X",))
    rng = random.Random(1220)
    for _ in range(20):
        order = list(vals.items())
        rng.shuffle(order)
        got = cf.build_series({"X": dict(order)}, ("X",))
        assert list(got.items()) == list(want.items())
        assert cf.index_at(got, WED_R, 5, sorted(got)) == cf.index_at(want, WED_R, 5, sorted(want))
    assert cf._COT_NETS_LOAD_SQL.rstrip().endswith("ORDER BY code, report_date")
    assert cf.release_dates({"A": {WED_R: 0, MON: 0}, "B": {date(2026, 12, 8): 0, MON: 0}}) == [date(2026, 12, 8), MON, WED_R]


# ── the window: the current report plus the L releases before it ─────────────────────────────────────────────
def test_the_window_is_L_plus_one_reports_across_a_two_report_week():
    """L = 3 at the Wednesday report: the window is Wed 12-16, Mon 12-14, Tue 12-08, Tue 12-01 and no wider. The
    extremes sit on the Monday report and on the first report outside the window, so dropping the Monday report (the
    old code) or counting calendar weeks from the Tuesday gives a different number."""
    d = [date(2026, 11, 17), date(2026, 11, 24), date(2026, 12, 1), date(2026, 12, 8), MON, WED_R]
    nets = [0, -1000, 0, 60, 100, 50]                     # d[1] is 4 releases back from d[5]; the max is the Monday report
    ser = cf.build_series({"X": {x: (n, n, n) for x, n in zip(d, nets)}}, ("X",))
    assert cf.index_at(ser, WED_R, 3, sorted(ser)) == (50, 50, 50)     # window d[2..5]: min 0, max 100 (the Monday report)
    assert cf.index_at(ser, WED_R, 4, sorted(ser))[0] == 95            # one release wider takes in the -1000
    assert cf.index_at(ser, WED_R, 2, sorted(ser))[0] == 0             # one narrower loses the 0: min 50 = the current
    assert cf.index_at(ser, MON, 3, sorted(ser)) == (100, 100, 100)    # the Monday report has its own index: window d[1..4]
    assert cf.index_at(ser, MON, 4, sorted(ser)) == (100, 100, 100) and cf.index_at(ser, MON, 5, sorted(ser)) is None
    # the Tuesday both share is not a report
    assert cf.index_at(ser, cf.tuesday_of(WED_R), 3, sorted(ser)) is None


def test_index_table_gives_each_report_of_the_pair_its_own_row():
    codes = cf.MARKETS["wheat"][1]
    d = _weekly(date(2026, 9, 29), 11) + [MON, WED_R]                 # 11 weekly Tuesdays to 12-08, then the pair
    rows = {x: (1000 + 10 * i, -1000 - 10 * i, 50 + i) for i, x in enumerate(d)}
    rows[MON] = (5000, -5000, 500)                                    # the Monday report holds the extreme
    rows[WED_R] = (3000, -3000, 300)
    t = cf.index_table({codes[0]: rows}, [date(2026, 12, 8), MON, WED_R])
    assert t[MON]["wheat"]["report_date"] == MON and t[WED_R]["wheat"]["report_date"] == WED_R
    assert t[MON]["wheat"]["nets"] == (5000, -5000, 500) and t[WED_R]["wheat"]["nets"] == (3000, -3000, 300)
    assert (t[MON]["wheat"]["comm"], t[MON]["wheat"]["setup"]) == (100, None)        # specs at 0 / 100: no main set up
    # Wednesday is measured against a window that HOLDS Monday's extreme (the old code dropped it: Commercials 100)
    w = t[WED_R]["wheat"]
    assert w["comm"] < 100 and w["comm"] == cf._round_half_up(100 * (3000 - rows[d[2]][0]) / (5000 - rows[d[2]][0]))
    assert w["lookback"] == cf.MARKETS["wheat"][2] == 10


# ── history: one report a week gives exactly the old numbers ─────────────────────────────────────────────────
def _old_index(rows: dict, asof: date, lookback: int):
    """The index as it was computed before 2026-12-20: reports keyed by the Tuesday of their week, the window by
    calendar weeks back from that Tuesday (copied from cot_family.py at d2ac563d)."""
    ser = {cf.tuesday_of(rd): v for rd, v in rows.items()}
    asof = cf.tuesday_of(asof)
    start = asof - timedelta(days=7 * lookback)
    if asof not in ser or min(ser) > start:
        return None
    win = [v for d, v in ser.items() if start <= d <= asof]
    out = []
    for g in range(3):
        vals = [v[g] for v in win]
        lo, hi = min(vals), max(vals)
        out.append(int(math.floor(100 * (ser[asof][g] - lo) / (hi - lo) + 0.5)) if hi > lo else None)
    return tuple(out)


@pytest.mark.parametrize("market", sorted(NETS))
def test_history_with_one_report_a_week_is_unchanged(market):
    """Every report of the fixture history, every lookback from 1 up: the new window equals the old one. (The whole
    CFTC history 2015-01-06 .. 2026-12-08 was replayed the same way: 623 reports, 22,075 market-reports, 0 differ;
    docs/setups/cot_family.md 2026-12-20.)"""
    codes = cf.MARKETS[market][1]
    rows = _nets_by_code()[codes[0]]
    releases = cf.release_dates(_nets_by_code())
    ser = cf.build_series(_nets_by_code(), codes)
    n = 0
    for rd in rows:
        for look in range(1, len(rows) + 2):
            assert cf.index_at(ser, rd, look, releases) == _old_index(rows, rd, look), (rd, look)
            n += 1
    assert n >= 10 and cf.index_at(ser, REPORT, cf.MARKETS[market][2], releases) == KNOWN[market]


def test_history_is_unchanged_in_a_holiday_week_and_when_a_market_skips_a_release():
    """Two shapes the real history holds: a holiday report dated Monday (6 of the 623 reports before 2026-12-14), and a market with no row for a
    release every other market has (lumber, at its 2023 contract switch). Both keep the old numbers: the Monday report
    is one release, and the skipped release still counts as a step, so no older report is pulled in."""
    d = _weekly(date(2026, 1, 6), 12)
    d[4] = d[4] - timedelta(days=1)                                   # a holiday week: dated Monday
    full = {x: ((i * 37) % 23, (i * 11) % 7 - i, i % 5) for i, x in enumerate(d)}
    gappy = {x: v for x, v in full.items() if x not in (d[6], d[7])}  # this market skipped two releases
    nets = {"FULL": full, "GAPPY": gappy}
    releases = cf.release_dates(nets)
    for code, rows in nets.items():
        ser = cf.build_series(nets, (code,))
        for rd in rows:
            for look in range(1, 13):
                assert cf.index_at(ser, rd, look, releases) == _old_index(rows, rd, look), (code, rd, look)


# ── the runs: each report is compared with the report immediately before it ──────────────────────────────────
WED, FRI = date(2026, 11, 11), date(2026, 11, 13)                     # the release days of the pair below
R_MON, R_WED = date(2026, 11, 9), date(2026, 11, 11)                  # ... as of Monday, as of Wednesday


def _pair_io():
    """The fixture history to Tue 11-03 with wheat NOT a main set up there, then two reports in one week (as of Mon
    11-09, released Wed; as of Wed 11-11, released Fri) in which wheat IS a main set up long. Wed 11-11 is a WASDE day
    on which wheat closed UP: a failure day for a market set up long."""
    nets = {m: list(rows) for m, rows in NETS.items()}
    nets["wheat"][-1] = ("2026-11-03", 30000, -30000, -100)           # 11-03: Commercials below the 10-27 high: not main
    io = FakeIo()
    rows = lambda ns: [(cf.MARKETS[m][1][0], date.fromisoformat(d), c, l, s, 0) for m, rs in ns.items() for d, c, l, s in rs]  # noqa: E731
    io.cftc_rows = rows(nets)
    io.weeks[REPORT] = {"known_from": date(2026, 11, 6), "sent": "x", "rows": {}}       # last week's report: sent
    mon = {"coffee": (-40000, 38500, 1500), "wheat": (64325, -62538, -1787), "lean_hogs": (70000, -70000, 1000),
           "gold": (-210000, 180000, 30000)}
    wed = {"coffee": (-15500, 14500, 1000), "wheat": (65000, -63000, -2000), "lean_hogs": (70500, -70500, 1000),
           "gold": (-211000, 181000, 30000)}
    io.first = rows({m: [(R_MON.isoformat(), *v)] for m, v in mon.items()})
    io.second = rows({m: [(R_WED.isoformat(), *v)] for m, v in wed.items()})
    io.cal = [{"event_date": WED, "event_type": "WASDE", "release_et": None, "source": "s"}]
    return io


def _bars(io, end):
    days = weekdays_to(end, 30)
    wheat = [(d, 100.0, 101.0, 99.0, 100.0) for d in days]
    i = days.index(WED)
    wheat[i] = (WED, 100.0, 101.5, 99.0, 101.0)                       # Wed 11-11: an UP close in a market set up LONG
    io.bars = {"ZW=F": wheat, **{t: bars_to(end, 100.0) for t in ("ZS=F", "ZM=F", "ZC=F", "HE=F", "LE=F", "KC=F", "GC=F")}}


def test_the_second_report_of_a_week_is_compared_with_the_first_and_sends_no_duplicate_alert():
    """Prod 2026-12-18: the Friday run compared report 12-16 with report 12-08 (last WEEK's), called the set up new
    again and stored a second Friday alert for the same failure day (ids 52 and 58). Now the Friday run's previous
    report is the Monday one."""
    io = _pair_io()
    # Wednesday: the Monday report lands (cot_daily's catch-up path)
    io.cftc_rows += io.first
    _bars(io, WED)
    res = _run(cf.ensure_week(io, WED))
    assert res["status"] == "sent" and res["report_date"] == R_MON and res["setups"] == 1 and res["friday"] == 1
    assert re.search(r"WHEAT\s+long  C100 L  0 S  0  new", io.sent[0])
    assert list(io.alerts) == [(WED, "wheat", "long", "friday")]
    assert io.alerts[(WED, "wheat", "long", "friday")]["failure_day"] == WED
    assert io.alerts[(WED, "wheat", "long", "friday")]["report_date"] == R_MON
    assert "entry: the next open" in io.sent[0]
    # Friday: the Wednesday report lands (cot_weekly)
    io.cftc_rows += io.second
    _bars(io, FRI)
    res = _run(cf.run_weekly(FRI, io))
    assert res["status"] == "sent" and res["report_date"] == R_WED and res["setups"] == 1
    assert res["friday"] == 0                                         # not new: it was main in the Monday report
    assert list(io.alerts) == [(WED, "wheat", "long", "friday")]      # no second alert for the same failure day
    assert len(io.sent) == 2 and re.search(r"WHEAT\s+long  C100 L  0 S  0\n", io.sent[1])   # no "new" tag
    assert "Friday confirmation" not in io.sent[1]
    # both reports are stored, each under its own date with its own numbers and its own first-held day
    assert io.weeks[R_MON]["known_from"] == WED and io.weeks[R_WED]["known_from"] == FRI
    assert io.weeks[R_MON]["rows"]["wheat"]["nets"] == (64325, -62538, -1787)
    assert io.weeks[R_WED]["rows"]["wheat"]["nets"] == (65000, -63000, -2000)
    assert io.weeks[R_MON]["sent"] and io.weeks[R_WED]["sent"]
    # ... and Wednesday's window holds Monday's report: coffee's Commercials are scored against it
    codes = cf.MARKETS["coffee"][1]
    ser = cf.build_series(io.nets, codes)
    with_mon = cf.index_at(ser, R_WED, 8, cf.release_dates(io.nets))[0]
    no_mon = {d: v for d, v in ser.items() if d != R_MON}
    without = cf.index_at(no_mon, R_WED, 8, sorted(no_mon))[0]
    assert R_MON in ser and io.weeks[R_WED]["rows"]["coffee"]["comm"] == with_mon != without
    # the retry slot stays a no-op
    assert _run(cf.run_weekly(FRI, io))["status"] == "no new report" and len(io.sent) == 2


def test_the_daily_job_uses_each_report_from_the_day_after_it_was_first_held():
    io = _pair_io()
    io.cftc_rows += io.first
    _bars(io, WED)
    _run(cf.ensure_week(io, WED))
    io.cftc_rows += io.second
    _bars(io, FRI)
    _run(cf.run_weekly(FRI, io))
    assert _run(io.known_week(WED))[0] == REPORT                      # Wednesday's session: last week's report
    assert _run(io.known_week(date(2026, 11, 12)))[0] == R_MON        # Thursday and Friday: the Monday report
    assert _run(io.known_week(FRI))[0] == R_MON
    assert _run(io.known_week(date(2026, 11, 16)))[0] == R_WED        # Monday: the Wednesday report


def test_both_reports_first_seen_on_one_day_store_both_and_message_the_newest():
    """Wednesday's catch-up missed: Friday's run holds both. The Monday report is stored without a message (as a
    backlog report always was); the Wednesday report is compared with it, not with last week's."""
    io = _pair_io()
    io.cftc_rows += io.first + io.second
    _bars(io, FRI)
    res = _run(cf.run_weekly(FRI, io))
    assert res["status"] == "sent" and res["report_date"] == R_WED and res["friday"] == 0
    assert io.weeks[R_MON]["known_from"] == FRI and io.weeks[R_MON]["sent"] is None and io.weeks[R_MON]["rows"]["wheat"]["setup"] == "long"
    assert len(io.sent) == 1 and re.search(r"WHEAT\s+long  C100 L  0 S  0\n", io.sent[0]) and io.alerts == {}


def test_exit_signals_compare_with_the_previous_report_and_look_back_over_every_report_given():
    row = lambda c, l, s, setup=None, close=None: {"comm": c, "lspec": l, "sspec": s, "setup": setup, "close_setup": close}  # noqa: E731
    w = [date(2026, 12, 1), date(2026, 12, 8), MON, WED_R]
    table = {w[0]: {"gold": row(3, 97, 96, "short"), "sugar": row(2, 99, 99, "short")},
             w[1]: {"gold": row(3, 97, 96, "short"), "sugar": row(20, 80, 80)},
             w[2]: {"gold": row(8, 90, 90, None, "short"), "sugar": row(30, 70, 70)},
             w[3]: {"gold": row(8, 90, 90, None, "short"), "sugar": row(40, 60, 45)}}
    got = {x["market"]: x for x in cf.exit_signals(table, w)}
    assert "gold" not in got                  # it left in the MONDAY report (said then); not said again on Wednesday
    assert got["sugar"]["neutral"]            # first neutral reading since its set up
    assert {x["market"] for x in cf.exit_signals(table, w[:3])} == {"gold"}
    # the trail is whatever the caller passes: a set up 30 reports back is still found
    long = [date(2026, 1, 6) + timedelta(days=3 * i) for i in range(32)]
    t2 = {d: {"sugar": row(30, 70, 70)} for d in long}
    t2[long[0]] = {"sugar": row(2, 99, 99, "short")}
    t2[long[-1]] = {"sugar": row(40, 60, 45)}
    assert [x["market"] for x in cf.exit_signals(t2, long)] == ["sugar"]


# ── the one-off recompute of a stored report ─────────────────────────────────────────────────────────────────
def _stored_pair():
    io = _pair_io()
    io.cftc_rows += io.first + io.second
    _bars(io, FRI)
    _run(cf.run_weekly(FRI, io))
    io.sent.clear()
    io.audits.clear()
    return io


def test_recompute_is_a_dry_run_by_default_and_writes_only_the_index_rows():
    io = _stored_pair()
    good = {m: dict(r) for m, r in io.weeks[R_WED]["rows"].items()}
    # what the old code stored: Wednesday's index measured without the Monday report
    old = cf.index_table({c: {d: v for d, v in rows.items() if d != R_MON} for c, rows in io.nets.items()}, [R_WED])[R_WED]
    assert old["coffee"]["comm"] != good["coffee"]["comm"]
    io.weeks[R_WED]["rows"] = {m: dict(r) for m, r in old.items()}
    weeks_before = {rd: (w["known_from"], w["sent"]) for rd, w in io.weeks.items()}
    alerts_before = dict(io.alerts)
    res = _run(cf.recompute_report_index(io, R_WED))
    assert res["written"] is False and [c["market"] for c in res["changes"]] == sorted(
        m for m in good if any(old[m][k] != good[m][k] for k in ("comm", "lspec", "sspec", "setup", "close_setup")))
    assert "coffee" in {c["market"] for c in res["changes"]}
    assert io.weeks[R_WED]["rows"]["coffee"]["comm"] == old["coffee"]["comm"] and io.audits == []    # nothing written
    res = _run(cf.recompute_report_index(io, R_WED, write=True))
    assert res["written"] is True and all(io.weeks[R_WED]["rows"][m]["comm"] == good[m]["comm"] for m in good)
    assert [a[0] for a in io.audits] == ["cot_index_recompute"] and io.sent == []
    assert {rd: (w["known_from"], w["sent"]) for rd, w in io.weeks.items()} == weeks_before and io.alerts == alerts_before
    # idempotent
    res = _run(cf.recompute_report_index(io, R_WED, write=True))
    assert res["changes"] == [] and res["written"] is False and len(io.audits) == 1
    # the Monday report was stored right: nothing to change
    assert _run(cf.recompute_report_index(io, R_MON))["changes"] == []


def test_recompute_refuses_a_report_that_was_never_stored():
    io = _stored_pair()
    with pytest.raises(cf.CotError, match="nothing to recompute"):
        _run(cf.recompute_report_index(io, date(2026, 11, 10), write=True))
    assert date(2026, 11, 10) not in io.weeks


def test_the_recompute_script_prints_before_and_after():
    from scripts import cot_recompute_index as script
    io = _stored_pair()
    old = cf.index_table({c: {d: v for d, v in rows.items() if d != R_MON} for c, rows in io.nets.items()}, [R_WED])[R_WED]
    io.weeks[R_WED]["rows"] = {m: dict(r) for m, r in old.items()}
    text = script.render(_run(cf.recompute_report_index(io, R_WED)))
    assert "DRY RUN: nothing written" in text and "COFFEE" in text and "->" in text
    assert script.render(_run(cf.recompute_report_index(io, R_MON))).endswith("nothing to change")
    assert "mi_cot_weeks" not in cf._COT_INDEX_UPSERT_SQL and "mi_cot_weeks" not in cf._COT_INDEX_ROWS_SQL
