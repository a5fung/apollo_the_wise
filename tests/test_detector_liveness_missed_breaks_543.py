"""PLAN #543 (2026-12-24): the two flag-break tables page on a MISSED break, not on a quiet market.

The pool is mocked, so these rows are what `_missed_break_sql` returns; the SQL's own filters are pinned by text.
"""
from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta

import pytest

from agents.market_intelligence import db
from agents.market_intelligence import flag_detector as fd
from agents.market_intelligence import health_checks as hc
from tests.conftest import make_mock_pool
from tests.test_detector_liveness_543 import _ET, _days_ending, _wire

_NOW = datetime(2026, 12, 24, 17, 30, tzinfo=_ET)
_TODAY = _NOW.date()
_BREAKS, _SHADOW = "mi_flag_breaks", "mi_htf_breakout_shadow"
_LAST = date(2026, 11, 24)  # 30 days silent

# scripts/probes/_verify_1225/quiet_flags.out (ran on the server 2026-12-24), section 2:
# scan, ticker, base_high, next session, close, volume, normal volume, recorded
_REAL = """
11-24 KOD 112.79 11-25 110.38 765147 895644 f
11-24 REPL 23.54 11-25 21.67 1763083 2994022 f
12-09 FIGS 24.26 12-10 21.22 2261209 2860840 f
12-10 LFTO 27.49 12-11 26.88 2976942 2183842 f
12-10 VRDN 39.90 12-11 37.95 5327540 1893425 f
12-11 FIGS 24.26 12-14 21.41 2461388 2860840 f
12-11 LFTO 27.49 12-14 27.91 2604781 2428198 f
12-14 CBIO 25.48 12-15 22.75 668325 517147 f
12-14 LFTO 27.49 12-15 28.665 3185031 2428198 f
12-15 CBIO 25.48 12-16 22.85 714459 575630 f
12-15 LFTO 27.98 12-16 28.98 1742576 2428198 f
12-16 CBIO 25.48 12-17 23.88 932224 610536 f
12-16 SMMT 29.15 12-17 23.44 6617764 6734771 f
12-17 CBIO 25.48 12-18 22.81 905606 652778 f
12-17 SMMT 29.15 12-18 23.44 7650977 6465122 f
12-17 XNCR 43.29 12-18 38.7 3494880 1203620 f
12-18 CBIO 25.48 12-21 22.44 654889 690420 f
12-18 SMMT 29.15 12-21 22.51 4476642 6465122 f
12-21 CBIO 25.48 12-22 23.55 374847 690420 f
12-22 CBIO 25.48 12-23 21.69 888903 690420 f
12-22 SMMT 29.15 12-23 22.73 3107696 6309076 f
12-23 CBIO 25.48 12-24 21.3 223092 713290 f
"""


def _d(mmdd: str) -> date:
    return date.fromisoformat(f"2026-{mmdd}")


def _row(ticker="ABC", session=date(2026, 12, 14), high=10.0, close=10.17, volume=1800, normal=1000.0,
         scan_close=9.5, recorded=False, unpaired=False, newest_scan=_TODAY, newest_close=_TODAY,
         newest_flag=_TODAY):
    return {"ticker": ticker, "session": session, "base_high": high, "close": close, "volume": volume,
            "normal": normal, "scan_close": scan_close, "recorded": recorded, "unpaired": unpaired,
            "newest_scan": newest_scan, "newest_close": newest_close, "newest_flag": newest_flag}


def _real_rows():
    # KOD's close on 11-24, the last write: the 11-23 row that carried it is below the SQL's scan_date >= $1
    rows, closes = [], {("KOD", "11-24"): 114.68}
    for line in _REAL.split("\n")[1:-1]:
        scan, t, high, nxt, close, vol, adv, rec = line.split()
        # the scan-date close is the same name's close from the row whose next session was this scan date
        rows.append(_row(t, _d(nxt), float(high), float(close), int(vol), float(adv),
                         closes.get((t, scan)), rec == "t"))
        closes[(t, nxt)] = float(close)
    return rows


def _run(monkeypatch, rows, tables=(_BREAKS,), said=()):
    """Run the check with `tables` silent 30d and the probe returning `rows` (or raising, if an exception).
    `said` = the alert rows still inside the weekly window."""
    dark = (_LAST, [{"d": d} for d in _days_ending(_LAST, 8, 3)], None)
    conn, logged, sent = _wire(monkeypatch, per_table={t: dark for t in tables}, dedupe_rows=list(said))
    monkeypatch.setattr(hc, "_now_et", lambda: _NOW)
    base, seen = conn.fetch, []

    async def _fetch(sql, *a):
        if "newest_scan" not in sql:
            return await base(sql, *a)
        seen.append((sql, a))
        if isinstance(rows, Exception):
            raise rows
        return rows

    conn.fetch = _fetch
    out = asyncio.run(hc.run_detector_liveness_check())
    # tables not in `tables` error out of the mock; drop those so `errors` is the probe's alone
    out["errors"] = [e for e in out["errors"] if "probe_error" in e]
    return out, logged, sent, seen


def test_real_server_rows_read_quiet_with_lfto_the_only_close_call(monkeypatch):
    out, logged, sent, seen = _run(monkeypatch, _real_rows(), (_BREAKS, _SHADOW))
    assert out["flags"] == [] and sent == [] and out["errors"] == []
    assert [q["table"] for q in out["quiet"]] == [_BREAKS, _SHADOW]
    for q in out["quiet"]:
        assert q["kind"] == "quiet_nothing_missed" and q["was_kind"] == "cadence"
        assert [(c["ticker"], c["date"], round(c["volume_x"], 2)) for c in q["close_calls"]] == [
            ("LFTO", "2026-12-14", 1.07)]
        assert q["flags_judged"] == 19  # 22 rows less 3 already closed over the high on the scan date
    assert [a for _s, a in seen] == [(_LAST,), (_LAST,)]
    _ev, summary, detail = logged[0]
    assert "0 dark, 2 quiet (nothing missed)" in summary
    assert json.loads(detail)[0]["close_calls"][0]["date"] == "2026-12-14"


def test_clear_miss_pages_and_names_it(monkeypatch):
    out, logged, sent, _s = _run(monkeypatch, [_row()])
    assert out["quiet"] == [] and len(sent) == 1
    assert ("flag breaks (mi_flag_breaks): 1 break not recorded: "
            "ABC 12-14 closed 1.7% over its high on 1.8x normal volume") in sent[0]
    alert = next(x for x in logged if x[0] == "detector_liveness_alert")
    assert alert[1] == "mi_flag_breaks: silent"
    assert json.loads(alert[2])["misses"][0]["ticker"] == "ABC"


@pytest.mark.parametrize("kw, misses, close_calls", [
    ({"volume": 1500}, 1, 0),
    ({"volume": 1499}, 0, 1),
    ({"volume": 1000}, 0, 1),
    ({"volume": 999}, 0, 0),
    ({"close": 10.0}, 0, 0),                              # closing AT the high is not over it
    ({"recorded": True}, 0, 0),
    ({"scan_close": 10.01}, 0, 0),                        # already closed over on the scan date
    ({"scan_close": 10.0}, 1, 0),
    ({"scan_close": None}, 1, 0),                         # same NULL handling as the scan
])
def test_what_counts_as_a_miss(kw, misses, close_calls):
    v = hc._missed_break_verdict([_row(**kw)], _TODAY)
    assert (len(v["misses"]), len(v["close_calls"]), v["blind"]) == (misses, close_calls, None)


def test_long_list_is_capped_and_counts_the_rest():
    v = hc._missed_break_verdict([_row(ticker=f"T{i}") for i in range(7)], _TODAY)
    line = hc._format_liveness_flag({**v, "table": _BREAKS, "label": "flag breaks", "kind": "cadence"})
    assert "7 breaks not recorded" in line and "T4 12-14" in line and "T5" not in line
    assert line.endswith("; and 2 more")


def test_names_are_listed_oldest_first():
    rows = [_row("B", date(2026, 12, 15)), _row("Z", date(2026, 12, 14)), _row("A", date(2026, 12, 15))]
    assert [m["ticker"] for m in hc._missed_break_verdict(rows, _TODAY)["misses"]] == ["Z", "A", "B"]


def test_never_fired_skips_the_probe_and_keeps_its_page(monkeypatch):
    """No last write = no $1: probing would read an empty pool as quiet and drop the grace history."""
    conn, _logged, sent = _wire(monkeypatch, per_table={_BREAKS: (None, [], None)},
                                history_rows=[{"d": _TODAY - timedelta(days=46), "detail": json.dumps(
                                    [{"kind": "never_fired", "table": _BREAKS}])}])
    monkeypatch.setattr(hc, "_now_et", lambda: _NOW)
    base, seen = conn.fetch, []

    async def _fetch(sql, *a):
        if "newest_scan" not in sql:
            return await base(sql, *a)
        seen.append(a)
        return [_row(ticker=None, session=None)]

    conn.fetch = _fetch
    out = asyncio.run(hc.run_detector_liveness_check())
    assert seen == [] and out["quiet"] == []
    assert len(sent) == 1 and "flag breaks (mi_flag_breaks): 0 rows ever" in sent[0]


def test_shadow_missing_while_the_break_row_exists_pages(monkeypatch):
    rows = [_row(recorded=False, close=9.0),
            _row(high=None, close=None, volume=None, normal=None, scan_close=None, unpaired=True)]
    out, _l, sent, _s = _run(monkeypatch, rows, (_SHADOW,))
    assert out["quiet"] == [] and len(sent) == 1
    assert "1 break not recorded: ABC 12-14 has a flag-break row but no shadow row" in sent[0]


@pytest.mark.parametrize("rows, why", [
    ([_row(close=9.0, newest_scan=_TODAY - timedelta(days=6))],
     "the flag scan's newest night is 12-18, 6 days old"),
    ([_row(close=9.0, newest_scan=None)], "the flag scan's newest night is missing"),
    ([_row(close=9.0, newest_close=_TODAY - timedelta(days=6))],
     "the latest day of daily prices is 12-18, 6 days old"),
    ([_row("A", close=None), _row("B", volume=0), _row("C", close=9.0)],
     "no usable daily price or volume for 2 of 3 flags"),
    ([], "its database read failed"),
    (RuntimeError("db down"), "its database read failed"),
])
def test_blindness_pages_and_says_why(monkeypatch, rows, why):
    out, _l, sent, _s = _run(monkeypatch, rows)
    assert out["quiet"] == [] and len(sent) == 1
    assert f"silent 30d and missed breaks could not be checked: {why}" in sent[0]
    assert bool(out["errors"]) == (why == "its database read failed")


@pytest.mark.parametrize("rows", [
    [_row(close=9.0, newest_scan=_TODAY - timedelta(days=5))],          # 5 days old is still alive
    [_row("A", close=None), _row("B", close=9.0)],                      # exactly half unjudgeable
    [_row(ticker=None, session=None)],                                  # live scan, zero flags
    [_row(session=None, close=None, volume=None, normal=None)],         # next session not happened
])
def test_a_quiet_market_stays_quiet(monkeypatch, rows):
    out, _l, sent, _s = _run(monkeypatch, rows)
    assert sent == [] and [q["kind"] for q in out["quiet"]] == ["quiet_nothing_missed"]


def test_probe_pool_is_the_scans_pool(monkeypatch):
    """The stage list is a literal in both queries: compare the SQL the break scan actually sends."""
    stages = "c.stage IN ('TIGHTENING', 'COILED', 'TRIGGERED')"
    pool, conn = make_mock_pool()
    sent_sql = []

    async def _fetch(sql, *a):
        sent_sql.append(sql)
        return []

    async def _pool():
        return pool

    conn.fetch = _fetch
    monkeypatch.setattr(db, "get_pool", _pool)
    assert asyncio.run(fd.run_intraday_flag_break_scan(datetime(2026, 12, 24, 10, 30, tzinfo=_ET))) == 0
    scan = sent_sql[0]
    assert stages in scan and "c.base_high > 0" in scan and "dc.close <= c.base_high" in scan
    for table in hc._MISSED_BREAK_TABLES:
        sql = hc._missed_break_sql(table)
        assert stages in sql and "c.base_high > 0" in sql and "c.scan_date >= $1" in sql
        assert "trade_date > c.scan_date" in sql and "ORDER BY ticker, session, scan_date DESC" in sql
        assert "LIMIT 20" in sql and "f.session - 40" in sql and "x.volume > 0" in sql
        assert "x.trade_date < f.session" in sql and f"FROM {table} t" in sql and "$2" not in sql
    assert "UNION ALL" not in hc._missed_break_sql(_BREAKS)
    shadow = hc._missed_break_sql(_SHADOW)
    assert "UNION ALL" in shadow and "FROM mi_flag_breaks b" in shadow and "b.break_date > $1" in shadow
    for table in hc._MISSED_BREAK_TABLES:  # freshness, next session, joins, normal volume, empty-pool row
        flat = " ".join(hc._missed_break_sql(table).split())
        for fragment in (
            "(SELECT MAX(scan_date) FROM mi_flag_candidates) AS newest_scan",
            "(SELECT MAX(trade_date) FROM mi_daily_closes) AS newest_close",
            # ALL of the table, not bounded by $1: when did the scan last mark any flag at all
            "(SELECT MAX(scan_date) FROM mi_flag_candidates WHERE stage IN ('TIGHTENING', 'COILED', 'TRIGGERED') "
            "AND base_high > 0) AS newest_flag",
            "SELECT m.newest_scan, m.newest_close, m.newest_flag, found.*",
            "(SELECT MIN(trade_date) FROM mi_daily_closes WHERE trade_date > c.scan_date) AS session",
            "dc.trade_date = c.scan_date", "d.trade_date = f.session", "t.break_date = f.session",
            "PERCENTILE_CONT(0.5)", "LEFT JOIN found ON TRUE",
        ):
            assert fragment in flat, (table, fragment)
    flat = " ".join(shadow.split())
    assert "FALSE, TRUE" in flat and "b.break_date > $1" in flat


# ── 2026-12-25: a dead labeller is not a quiet market ─────────────────────────────────────────

@pytest.mark.parametrize("flag", [
    {"ticker": None, "session": None},   # empty pool
    {"close": 9.0},                      # an older flag was judged: that count never falls back to zero
])
def test_no_flag_marked_for_over_45_days_pages(monkeypatch, flag):
    def run(newest_flag):
        out, _l, sent, _s = _run(monkeypatch, [_row(**flag, newest_flag=newest_flag)])
        return out, sent

    out, sent = run(_TODAY - timedelta(days=45))
    assert sent == [] and [q["kind"] for q in out["quiet"]] == ["quiet_nothing_missed"]
    assert out["quiet"][0]["flags_judged"] == (1 if "close" in flag else 0)
    for newest, why in ((_TODAY - timedelta(days=46), "the flag scan has marked no flag as watchable since 11-08, 46 days"),
                        (None, "the flag scan has never marked a flag as watchable")):
        out, sent = run(newest)
        assert out["quiet"] == [] and len(sent) == 1
        assert f"missed breaks could not be checked: {why}" in sent[0]


# ── 2026-12-25: the weekly mute is per break and per blindness, not per table ─────────────────

def _alerts(logged):
    """The alert rows a run wrote, as the next night's mute query reads them back."""
    return [{"t": summary.split(":")[0], "detail": detail}
            for ev, summary, detail in logged if ev == "detector_liveness_alert"]


def _nightly(logged):
    return json.loads(next(d for ev, _s, d in logged if ev == "detector_liveness_check"))


_BLIND_ROW = {"newest_close": _TODAY - timedelta(days=6)}
_BLIND_WHY = "the latest day of daily prices is 12-18, 6 days old"


def test_a_miss_after_a_blind_page_still_pages(monkeypatch):
    _o, logged, sent, _s = _run(monkeypatch, RuntimeError("db down"))
    assert len(sent) == 1 and "could not be checked" in sent[0]
    out, logged2, sent, _s = _run(monkeypatch, [_row()], said=_alerts(logged))
    assert out["spoke"] and len(sent) == 1 and "1 break not recorded: ABC 12-14" in sent[0]
    # a second blindness inside the window stays muted, whatever its reason (the reason carries a changing age)
    out, _l, sent, _s = _run(monkeypatch, [_row(**_BLIND_ROW)], said=_alerts(logged) + _alerts(logged2))
    assert sent == [] and len(out["flags"]) == 1


def test_only_the_new_miss_is_named_and_the_nightly_row_keeps_both(monkeypatch):
    a, b = _row("AAA"), _row("BBB", date(2026, 12, 15))
    _o, day1, _sent, _s = _run(monkeypatch, [a])
    out, day2, sent, _s = _run(monkeypatch, [a, b], said=_alerts(day1))
    assert len(sent) == 1 and "1 break not recorded: BBB 12-15" in sent[0] and "AAA" not in sent[0]
    [alert] = _alerts(day2)
    assert alert["t"] == _BREAKS and [m["ticker"] for m in json.loads(alert["detail"])["misses"]] == ["BBB"]
    assert [m["ticker"] for m in _nightly(day2)[0]["misses"]] == ["AAA", "BBB"]
    assert [m["ticker"] for m in out["flags"][0]["misses"]] == ["AAA", "BBB"]
    # both named inside the window: silent; day 1's alert out of the window: only AAA may speak again
    _o, day3, sent, _s = _run(monkeypatch, [a, b], said=_alerts(day1) + _alerts(day2))
    assert sent == [] and _alerts(day3) == []
    _o, _l, sent, _s = _run(monkeypatch, [a, b], said=_alerts(day2))
    assert len(sent) == 1 and "AAA 12-14" in sent[0] and "BBB" not in sent[0]


def test_the_same_break_with_no_shadow_row_is_a_different_miss(monkeypatch):
    _o, day1, _sent, _s = _run(monkeypatch, [_row()], (_SHADOW,))
    unpaired = _row(high=None, close=None, volume=None, normal=None, unpaired=True)
    _o, day2, sent, _s = _run(monkeypatch, [unpaired], (_SHADOW,), said=_alerts(day1))
    assert len(sent) == 1 and "ABC 12-14 has a flag-break row but no shadow row" in sent[0]
    _o, _l, sent, _s = _run(monkeypatch, [unpaired], (_SHADOW,), said=_alerts(day2))
    assert sent == []


def test_one_tables_page_does_not_mute_the_other(monkeypatch):
    _o, day1, _sent, _s = _run(monkeypatch, [_row()])
    _o, _l, sent, _s = _run(monkeypatch, [_row(), _row("NEW")], (_BREAKS, _SHADOW), said=_alerts(day1))
    lines = sent[0].splitlines()
    assert "1 break not recorded: NEW 12-14" in next(x for x in lines if _BREAKS in x)
    assert "2 breaks not recorded: ABC 12-14" in next(x for x in lines if _SHADOW in x)


def test_one_tables_blindness_does_not_mute_the_other(monkeypatch):
    _o, day1, _sent, _s = _run(monkeypatch, [_row(close=9.0, **_BLIND_ROW)])
    assert [a["t"] for a in _alerts(day1)] == [_BREAKS]
    _o, day2, sent, _s = _run(monkeypatch, [_row(close=9.0, **_BLIND_ROW)], (_BREAKS, _SHADOW), said=_alerts(day1))
    assert len(sent) == 1 and _SHADOW in sent[0] and _BREAKS not in sent[0]
    assert f"missed breaks could not be checked: {_BLIND_WHY}" in sent[0]
    assert [a["t"] for a in _alerts(day2)] == [_SHADOW]


def test_newly_blind_after_a_named_miss_pages_the_blindness_only(monkeypatch):
    _o, day1, _sent, _s = _run(monkeypatch, [_row()])
    _o, day2, sent, _s = _run(monkeypatch, [_row(**_BLIND_ROW)], said=_alerts(day1))
    assert len(sent) == 1 and f"missed breaks could not be checked: {_BLIND_WHY}" in sent[0]
    assert "ABC" not in sent[0]
    assert json.loads(_alerts(day2)[0]["detail"])["misses"] == []
    assert [m["ticker"] for m in _nightly(day2)[0]["misses"]] == ["ABC"]


def test_a_miss_and_a_blindness_together_say_both(monkeypatch):
    _o, day1, sent, _s = _run(monkeypatch, [_row(**_BLIND_ROW)])
    assert ("1 break not recorded: ABC 12-14 closed 1.7% over its high on 1.8x normal volume; "
            f"other missed breaks could not be checked: {_BLIND_WHY}") in sent[0]
    # both are now announced; a new miss speaks without repeating the blindness, which keeps its own clock
    _o, day2, sent, _s = _run(monkeypatch, [_row(**_BLIND_ROW), _row("NEW", **_BLIND_ROW)], said=_alerts(day1))
    assert "1 break not recorded: NEW 12-14" in sent[0] and "could not be checked" not in sent[0]
    assert json.loads(_alerts(day2)[0]["detail"])["blind"] is None and _nightly(day2)[0]["blind"] == _BLIND_WHY


def test_many_old_misses_do_not_hide_a_new_one(monkeypatch):
    old = [_row(f"T{i}") for i in range(7)]
    _o, day1, _sent, _s = _run(monkeypatch, old)
    _o, _l, sent, _s = _run(monkeypatch, old + [_row("ZNEW", date(2026, 12, 21))], said=_alerts(day1))
    assert len(sent) == 1 and "1 break not recorded: ZNEW 12-21" in sent[0] and "more" not in sent[0]


@pytest.mark.parametrize("detail", [
    json.dumps({"kind": "cadence", "table": _BREAKS, "silence_days": 30}),   # as the 12-24 pages were written
    None, "", "{not json", "[1, 2]", "7", json.dumps({"misses": "ABC"}), json.dumps({"misses": 3}),
    json.dumps({"misses": [{"ticker": "ABC"}], "blind": "x"}), json.dumps({"misses": [{"ticker": [], "date": "d"}]}),
])
def test_an_old_style_or_malformed_alert_row_mutes_nothing(monkeypatch, detail):
    bad = {"t": _BREAKS, "detail": detail}
    out, _l, sent, _s = _run(monkeypatch, [_row(**_BLIND_ROW)], said=[bad])
    assert len(sent) == 1 and "ABC 12-14" in sent[0] and _BLIND_WHY in sent[0] and out["errors"] == []
    # and it does not lose the good row beside it
    _o, good, _sent, _s = _run(monkeypatch, [_row()])
    _o, _l, sent, _s = _run(monkeypatch, [_row(), _row("NEW")], said=[bad] + _alerts(good) + [bad])
    assert "1 break not recorded: NEW 12-14" in sent[0]


def test_a_failed_mute_read_still_announces(monkeypatch):
    dark = (_LAST, [{"d": d} for d in _days_ending(_LAST, 8, 3)], None)
    conn, _logged, sent = _wire(monkeypatch, per_table={_BREAKS: dark})
    monkeypatch.setattr(hc, "_now_et", lambda: _NOW)
    base, mute_sql = conn.fetch, []

    async def _fetch(sql, *a):
        if "newest_scan" in sql:
            return [_row(**_BLIND_ROW)]
        if "detector_liveness_alert" in sql:
            mute_sql.append(sql)
            raise RuntimeError("db down")
        return await base(sql, *a)

    conn.fetch = _fetch
    assert asyncio.run(hc.run_detector_liveness_check())["spoke"] is True
    assert len(sent) == 1 and "ABC 12-14" in sent[0] and _BLIND_WHY in sent[0]
    # the mute reads what each alert SAID: without `detail` every row would mute nothing and page nightly
    assert mute_sql[0].startswith("SELECT split_part(summary, ':', 1) AS t, detail FROM mi_audit_log ")


def test_every_other_page_keeps_the_per_table_mute(monkeypatch):
    """A never_fired flag table, and a table with no missed-break probe, are muted by the table name alone."""
    dark = (_LAST, [{"d": d} for d in _days_ending(_LAST, 8, 3)], None)
    ages = [{"d": _TODAY - timedelta(days=46), "detail": json.dumps([{"kind": "never_fired", "table": _BREAKS}])}]
    for said, pages in (([], 1), ([{"t": _BREAKS, "detail": ""}, {"t": "mi_exit_path_shadow", "detail": None}], 0)):
        _c, _l, sent = _wire(monkeypatch, per_table={_BREAKS: (None, [], None), "mi_exit_path_shadow": dark},
                             history_rows=ages, dedupe_rows=said)
        monkeypatch.setattr(hc, "_now_et", lambda: _NOW)
        out = asyncio.run(hc.run_detector_liveness_check())
        assert len(sent) == pages and len(out["flags"]) == 2
