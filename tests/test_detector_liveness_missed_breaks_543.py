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
         scan_close=9.5, recorded=False, unpaired=False, newest_scan=_TODAY, newest_close=_TODAY):
    return {"ticker": ticker, "session": session, "base_high": high, "close": close, "volume": volume,
            "normal": normal, "scan_close": scan_close, "recorded": recorded, "unpaired": unpaired,
            "newest_scan": newest_scan, "newest_close": newest_close}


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


def _run(monkeypatch, rows, tables=(_BREAKS,)):
    """Run the check with `tables` silent 30d and the probe returning `rows` (or raising, if an exception)."""
    dark = (_LAST, [{"d": d} for d in _days_ending(_LAST, 8, 3)], None)
    conn, logged, sent = _wire(monkeypatch, per_table={t: dark for t in tables})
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
            "(SELECT MIN(trade_date) FROM mi_daily_closes WHERE trade_date > c.scan_date) AS session",
            "dc.trade_date = c.scan_date", "d.trade_date = f.session", "t.break_date = f.session",
            "PERCENTILE_CONT(0.5)", "LEFT JOIN found ON TRUE",
        ):
            assert fragment in flat, (table, fragment)
    flat = " ".join(shadow.split())
    assert "FALSE, TRUE" in flat and "b.break_date > $1" in flat
