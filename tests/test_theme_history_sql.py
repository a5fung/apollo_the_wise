"""The reads over `mi_themes` HISTORY: the two churn counters and the canonicalizer's "was this
donor absorbed into us" read (fixes of 2026-12-28).

The SQL is the behaviour here, so it is executed for REAL. Those tests are SKIPPED unless
`THEME_HISTORY_TEST_PG_DSN` names a throwaway Postgres (same opt-in as tests/test_cb_shadow_pg.py;
each test works in its own schema, dropped at the end):

    THEME_HISTORY_TEST_PG_DSN='postgresql://postgres@127.0.0.1:5499/postgres' \
        python -m pytest tests/test_theme_history_sql.py

Dates are relative to the server's CURRENT_DATE, because both churn queries are.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import os
import uuid

import pytest

from agents.market_intelligence import db, system_review
from agents.market_intelligence import theme_engine as te

PG_DSN = os.environ.get("THEME_HISTORY_TEST_PG_DSN")
real_pg = pytest.mark.skipif(
    not PG_DSN, reason="set THEME_HISTORY_TEST_PG_DSN to a throwaway Postgres to run the SQL for real")

# The columns of db.initialize_schema's mi_themes that these reads and `_theme` below touch.
DDL = """
CREATE TABLE mi_themes (id SERIAL PRIMARY KEY, theme_date DATE NOT NULL, name TEXT NOT NULL,
    stage TEXT NOT NULL, tickers TEXT[], parent_theme TEXT, source TEXT NOT NULL DEFAULT 'live');
CREATE UNIQUE INDEX idx_themes_date_name ON mi_themes(theme_date, name);
"""


# ── the weekly review's number: the count is the full count, the list stays short ────────────

def _churn_row(i, total=None):
    row = {"ticker": f"T{i:02d}", "theme_name": "X", "add_count": 1, "remove_count": 1, "event_count": 2}
    return row if total is None else {**row, "total_pairs": total}


@pytest.mark.parametrize("rows,expected", [
    ([_churn_row(i, total=57) for i in range(20)], 57),     # capped list, true count
    ([], 0),
])
def test_weekly_review_reports_the_uncapped_pair_count(monkeypatch, rows, expected):
    async def _rows(days):
        return rows
    monkeypatch.setattr(system_review, "get_weekly_theme_churn", _rows)
    out = asyncio.run(system_review._aggregate_theme_churn(7))
    assert out["total_high_churn_pairs"] == expected
    assert len(out["top"]) == min(10, len(rows))
    assert all(set(t) == {"ticker", "theme", "adds", "removes", "events"} for t in out["top"])


# ── the SQL, run for real ────────────────────────────────────────────────────────────────────

class _Env:
    def __init__(self, loop, pool, today):
        self.loop, self.pool, self.today = loop, pool, today

    def run(self, coro):
        return self.loop.run_until_complete(coro)

    def weekdays_back(self, n):
        """The last `n` Mon-Fri dates up to and including CURRENT_DATE, oldest first."""
        out, d = [], self.today
        while len(out) < n:
            if d.isoweekday() < 6:
                out.append(d)
            d -= dt.timedelta(days=1)
        return out[::-1]

    def theme(self, day, name, tickers, stage="Mainstream", parent=None, source="live"):
        async def go():
            async with self.pool.acquire() as c:
                await c.execute(
                    "INSERT INTO mi_themes (theme_date, name, stage, tickers, parent_theme, source) "
                    "VALUES ($1,$2,$3,$4,$5,$6)", day, name, stage, list(tickers), parent, source)
        self.run(go())


@pytest.fixture
def env(monkeypatch):
    asyncpg = pytest.importorskip("asyncpg")
    loop = asyncio.new_event_loop()
    schema = "tht_" + uuid.uuid4().hex[:10]

    async def setup():
        admin = await asyncpg.connect(PG_DSN)
        await admin.execute(f"CREATE SCHEMA {schema}")
        pool = await asyncpg.create_pool(PG_DSN, min_size=1, max_size=2,
                                         server_settings={"search_path": schema})
        async with pool.acquire() as c:
            await c.execute(DDL)
            today = await c.fetchval("SELECT CURRENT_DATE")
        return admin, pool, today

    admin, pool, today = loop.run_until_complete(setup())

    async def _gp():
        return pool
    monkeypatch.setattr(db, "get_pool", _gp)
    monkeypatch.setattr(te, "get_pool", _gp)
    yield _Env(loop, pool, today)

    async def teardown():
        await pool.close()
        await admin.execute(f"DROP SCHEMA {schema} CASCADE")
        await admin.close()
    loop.run_until_complete(teardown())
    loop.close()


def _weekly(env):
    return env.run(db.get_weekly_theme_churn(7))


@real_pg
def test_a_theme_retiring_and_returning_is_not_ticker_churn(env):
    """The airline shape: the name is live, tombstoned, live, tombstoned. Nobody joined or left."""
    for i, d in enumerate(env.weekdays_back(5)):
        env.theme(d, "Airlines", *((["AAL", "DAL"],) if i % 2 == 0 else ([], "Retired", "Carriers")))
    assert _weekly(env) == []


@real_pg
def test_the_rows_either_side_of_a_tombstone_are_not_compared_with_each_other(env):
    """The theme came back with C in B's place, then with B again. Skipping only the tombstone
    ROWS would compare across them and count B and C twice each."""
    for d, tk in zip(env.weekdays_back(5), (["A", "B"], None, ["A", "C"], None, ["A", "B"])):
        env.theme(d, "Airlines", *((tk,) if tk else ([], "Retired", "Carriers")))
    assert _weekly(env) == []


@real_pg
def test_a_ticker_that_really_flips_is_still_counted_beside_a_tombstone(env):
    days = env.weekdays_back(5)
    for d, tk in zip(days, (["A", "B"], ["A"], ["A", "B"], ["A"])):
        env.theme(d, "Flips", tk)
    env.theme(days[4], "Flips", [], "Retired")          # the end of the theme adds no event for A or B
    rows = _weekly(env)
    assert [(r["ticker"], r["add_count"], r["remove_count"], r["event_count"]) for r in rows] == [("B", 1, 2, 3)]


@real_pg
def test_the_list_is_capped_at_20_and_the_count_is_not(env):
    flappers = [f"T{i:02d}" for i in range(27)]
    for i, d in enumerate(env.weekdays_back(4)):
        env.theme(d, "Big", ["KEEP"] + (flappers if i % 2 else []))
    rows = _weekly(env)
    assert len(rows) == 20
    assert {r["total_pairs"] for r in rows} == {27}
    review = env.run(system_review._aggregate_theme_churn(7))
    assert review["total_high_churn_pairs"] == 27 and len(review["top"]) == 10


def _nightly(env, monkeypatch):
    events = []

    async def _audit(event_type, summary="", detail=""):
        events.append((event_type, summary, detail))
    monkeypatch.setattr(te, "log_audit_event", _audit)
    env.run(te._detect_theme_constituent_churn())
    return events


def _market_nights(env):
    """Every Mon-Fri date in the counter's 10-day window: 7 to 9 nights around one or two weekends,
    depending on the day the suite runs."""
    return [d for d in (env.today - dt.timedelta(days=k) for k in range(10, -1, -1)) if d.isoweekday() < 6]


def _midweek_night(nights):
    """A night with a theme night on the calendar day either side of it."""
    one = dt.timedelta(days=1)
    return next(d for d in nights[1:-1] if d - one in nights and d + one in nights)


@real_pg
def test_a_steady_theme_is_not_churn_across_weekends_and_holidays(env, monkeypatch):
    """The Monday flood: 25 members that never moved. A weekend plus one market holiday (no theme
    row at all that day) gives at least two calendar gaps whatever day the suite runs."""
    nights = _market_nights(env)
    holiday = _midweek_night(nights)
    for d in nights:
        if d != holiday:
            env.theme(d, "Steady", [f"S{i:02d}" for i in range(25)])
    assert _nightly(env, monkeypatch) == []


@real_pg
def test_real_flips_are_still_flagged_and_counted(env, monkeypatch):
    nights = _market_nights(env)[-5:]
    for i, d in enumerate(nights):
        env.theme(d, "Flips", ["STAY"] + (["FLIP"] if i % 2 == 0 else []))
    [(event, summary, detail)] = _nightly(env, monkeypatch)
    assert event == "theme_constituent_churn" and summary.startswith("1 high-churn")
    assert detail == "Flips | FLIP | reentries=2"


@real_pg
def test_a_night_the_theme_was_a_tombstone_counts_as_absent(env, monkeypatch):
    """Stated limit, pinned: this counter says 'was the ticker in the theme that night', so a
    theme that keeps dying and returning still shows here (the weekly count above drops it)."""
    for i, d in enumerate(_market_nights(env)[-5:]):
        env.theme(d, "Airlines", *((["AAL"],) if i % 2 == 0 else ([], "Retired", "Carriers")))
    [(_, _, detail)] = _nightly(env, monkeypatch)
    assert detail == "Airlines | AAL | reentries=2"


@real_pg
@pytest.mark.parametrize("on_a_holiday", [False, True])
def test_his_promotion_does_not_make_a_day_a_theme_night(env, monkeypatch, on_a_holiday):
    """`/promotetheme` or `/teach` on a day the engine did not run writes a mi_themes row dated
    that day. ONCE is absent for one real night (one re-entry, under the bar of 2); a weekend, or a
    weekday market holiday holding only his promoted row, counted as a theme night would make two."""
    nights = _market_nights(env)
    out = _midweek_night(nights)
    # the holiday: inside the window, with ONCE present on a night between it and `out`
    holiday = next(d for j, d in enumerate(nights)
                   if 0 < j < len(nights) - 1 and abs(j - nights.index(out)) >= 2)
    for k in range(10, -1, -1):
        d = env.today - dt.timedelta(days=k)
        if d in nights and not (on_a_holiday and d == holiday):
            env.theme(d, "Steady", ["S1"] + (["ONCE"] if d != out else []))
        elif d in nights:
            env.theme(d, "Promoted by him", ["P1"], "Nascent", source="shadow_promoted")
        else:
            env.theme(d, "Taught by him", ["P2"], "Nascent")     # /teach rows carry source='live'
    assert _nightly(env, monkeypatch) == []


# ── the canonicalizer's donor reads against the same table ───────────────────────────────────

_AIR = ["AAL", "ALK", "DAL", "UAL"]


@real_pg
@pytest.mark.parametrize("last_row,tonights_row,expected", [
    (("Retired", "Major Airlines"), None, "Major Airlines"),    # absorbed into us: never re-adopted
    (("Retired", None), None, "US Carriers"),                   # retired, nobody named: converge (#59)
    (("Retired", "Something Else"), None, "US Carriers"),       # absorbed elsewhere: as before
    (("Mainstream", None), None, "US Carriers"),                # not retired: as before
    (("Mainstream", "Major Airlines"), None, "US Carriers"),    # a live sub-theme of ours: as before
    # a re-run on the night of the absorption: the tombstone run 1 wrote tonight counts
    (("Mainstream", None), ("Retired", "Major Airlines"), "Major Airlines"),
    (("Mainstream", None), ("Retired", "Something Else"), "US Carriers"),
])
def test_canonicalize_reads_the_donors_latest_row(env, monkeypatch, last_row, tonights_row, expected):
    async def _evicted(name, days=30, conn=None):
        return False

    async def _audit(*a, **k):
        return None
    monkeypatch.setattr(te, "_name_recently_mass_evicted", _evicted)
    monkeypatch.setattr(te, "log_audit_event", _audit)
    d = [env.today - dt.timedelta(days=k) for k in range(6, -1, -1)]
    env.theme(d[0], "US Carriers", _AIR)
    env.theme(d[1], "Major Airlines", _AIR)
    env.theme(d[2], "US Carriers", [], "Retired", "Major Airlines")   # an OLDER tombstone never decides
    env.theme(d[3], "US Carriers", _AIR)
    for day, row in ((d[5], last_row), (d[6], tonights_row)):
        if row:
            env.theme(day, "US Carriers", [] if row[0] == "Retired" else _AIR, *row)
    themes = [{"name": "Major Airlines", "tickers": list(_AIR)}]

    async def go():
        async with env.pool.acquire() as c:
            return await te._canonicalize_theme_names(c, themes, env.today)
    assert env.run(go()) == (0 if expected == "Major Airlines" else 1)
    assert themes[0]["name"] == expected
