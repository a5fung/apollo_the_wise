"""HTF buy-point variant recorder - its SQL, run for REAL (2026-11-29).

`tests/test_htf_variant_recorder.py` runs the job against an in-memory store that reproduces the SQL's write guards
(a created row is never replaced; a stored night / minute session wins a merge; a complete or void row is never
updated). This file proves the reproduction faithful: the DDL, the insert, the two jsonb merges, the cut and every
read are executed against a REAL Postgres through the real `db.hvp_*` functions, and the same nights are run on
both stores and compared.

SKIPPED unless `CB_SHADOW_TEST_PG_DSN` names a throwaway Postgres (the same opt-in as `tests/test_cb_shadow_pg.py`;
each run works in its own schema, dropped at the end).
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid

import pytest

from agents.market_intelligence import db
from agents.market_intelligence import htf_variant_recorder as rec
from agents.market_intelligence import htf_variant_scorer as sc
from tests.test_cb_shadow_pg import BASE_DDL
from tests.test_htf_variant_recorder import BREAK, CAL, DB_NAMES, END, KEY, World

PG_DSN = os.environ.get("CB_SHADOW_TEST_PG_DSN")
pytestmark = pytest.mark.skipif(not PG_DSN, reason="set CB_SHADOW_TEST_PG_DSN to a throwaway Postgres to run the SQL for real")

asyncpg = pytest.importorskip("asyncpg")
FLAG_COLS = ("ticker", "scan_date", "pivot_high_date", "runup_start_date") + db.HVP_NIGHT_COLS
# the columns of `mi_flag_candidates` the recorder reads, with the production types (db.py's CREATE TABLE)
FLAG_DDL = """
CREATE TABLE mi_flag_candidates (id SERIAL PRIMARY KEY, ticker TEXT NOT NULL, scan_date DATE NOT NULL,
    pivot_high_date DATE, pivot_high_price FLOAT, base_age INT, base_high FLOAT, base_low FLOAT, runup_pct FLOAT,
    runup_start_date DATE, flag_depth_pct FLOAT, range_contraction_ratio FLOAT, vol_contraction_ratio FLOAT,
    sma_10 FLOAT, sma_20 FLOAT, stage TEXT NOT NULL, held_from_stage TEXT, triggered_from TEXT,
    UNIQUE (ticker, scan_date));
"""
COMPARED = ("first_scan_date", "last_open_date", "status", "end_reason", "pivot_high_price", "runup_start_date", "truncated",
            "nights", "daily", "daily_n", "minutes", "minutes_feed", "minute_end_date", "fwd_n", "fwd_cut",
            "complete", "last_bar_date")


@pytest.fixture
def env(monkeypatch):
    holder = {}
    world = World()
    monkeypatch.setenv("ALPACA_DATA_FEED", "sip")

    async def setup():
        admin = await asyncpg.connect(PG_DSN)
        schema = "hvp_" + uuid.uuid4().hex[:10]
        await admin.execute(f"CREATE SCHEMA {schema}")

        async def init(conn):
            await conn.set_type_codec("jsonb", encoder=db._json_encoder, decoder=db._json_decoder, schema="pg_catalog")
        pool = await asyncpg.create_pool(PG_DSN, init=init, min_size=1, max_size=4,
                                         server_settings={"search_path": schema})
        async with pool.acquire() as c:
            await c.execute(BASE_DDL)
            await c.execute(FLAG_DDL)
            for _ in range(2):                                        # idempotent
                await c.execute(db._HTF_VARIANT_DDL)
            await c.executemany(
                "INSERT INTO mi_daily_closes (trade_date, ticker, open_price, high_price, low_price, close, volume) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7)",
                [(d, t, b[0], b[1], b[2], b[3], int(b[4])) for t, bars in world.bars.items() for d, b in bars.items()]
                + [(d, "SPY", 500.0, 501.0, 499.0, 500.0, 1) for d in CAL])
            await c.executemany(
                f"INSERT INTO mi_flag_candidates ({', '.join(FLAG_COLS)}) VALUES "
                f"({', '.join(f'${i + 1}' for i in range(len(FLAG_COLS)))})",
                [tuple(r[c_] for c_ in FLAG_COLS) for r in world.flags.values()])
        holder.update(admin=admin, schema=schema, pool=pool)
        return pool

    loop = asyncio.new_event_loop()
    pool = loop.run_until_complete(setup())

    async def gp():
        return pool
    monkeypatch.setattr(db, "get_pool", gp)
    from agents.market_intelligence import collector
    monkeypatch.setattr(collector, "get_alpaca_minute_bars_window", world.minute_window)
    yield loop, pool, world

    async def teardown():
        await holder["pool"].close()
        await holder["admin"].execute(f"DROP SCHEMA {holder['schema']} CASCADE")
        await holder["admin"].close()
    loop.run_until_complete(teardown())
    loop.close()


def _fake_run(nights) -> World:
    """The same nights on the in-memory store (its own event loop; the module's db names swapped for the fake's)."""
    w = World()
    mp = pytest.MonkeyPatch()
    try:
        for name in DB_NAMES:
            mp.setattr(rec, name, getattr(w, name))
        from agents.market_intelligence import collector
        mp.setattr(collector, "get_alpaca_minute_bars_window", w.minute_window)
        mp.setenv("ALPACA_DATA_FEED", "sip")
        for i in nights:
            asyncio.run(rec.run_htf_variant_recorder(CAL[i]))
    finally:
        mp.undo()
    return w


def _norm(v):
    return json.loads(json.dumps(v, default=str, sort_keys=True))


async def _row(pool, key=KEY) -> dict:
    async with pool.acquire() as c:
        r = await c.fetchrow("SELECT * FROM mi_htf_variant_path WHERE ticker = $1 AND pivot_high_date = $2", *key)
    return dict(r) if r else None


def test_every_statement_prepares_against_the_real_schema(env):
    loop, pool, _w = env

    async def go():
        async with pool.acquire() as c:
            return {n: len((await c.prepare(getattr(db, n))).get_parameters())
                    for n in vars(db) if n.startswith("HVP_") and n.endswith("_SQL")}
    n = loop.run_until_complete(go())
    assert n == {"HVP_PATH_INSERT_SQL": len(db.HVP_PATH_COLS), "HVP_STATE_UPDATE_SQL": 13, "HVP_MINUTES_MERGE_SQL": 4,
                 "HVP_CUT_SQL": 3, "HVP_SCAN_EXISTS_SQL": 1, "HVP_FLAG_ROWS_SQL": 3, "HVP_LIVE_PATHS_SQL": 1,
                 "HVP_KEYS_SQL": 1, "HVP_PRIOR_OPEN_SQL": 2, "HVP_FIRST_DATES_SQL": 2, "HVP_SCORER_SQL": 2}


def test_the_same_nights_on_postgres_and_on_the_fake_agree(env):
    loop, pool, _w = env
    nights = list(range(63, END + 4))
    outs = [loop.run_until_complete(rec.run_htf_variant_recorder(CAL[i])) for i in nights]
    assert outs[0]["new_flags"] == 1 and all(o["skipped"] is None and not o["step_errors"] for o in outs)
    again = loop.run_until_complete(rec.run_htf_variant_recorder(CAL[64]))      # a past night re-run: the row is left alone
    assert again["ahead_of_today"] == 1 and again["live_paths"] == 0 and not again["step_errors"]
    real = loop.run_until_complete(_row(pool))
    fake = _fake_run(nights).paths[KEY]
    for k in COMPARED:
        assert _norm(real[k]) == _norm(fake[k]), k
    assert sorted(real["minutes"]) == [CAL[i].isoformat() for i in range(64, END + 1)]
    assert real["status"] == "ended" and real["fwd_n"] == 3 and real["complete"] is False and real["truncated"] is False

    # the prior-open read: night 63 was open before night 65, nothing was open before night 63
    async def prior():
        return (await db.hvp_get_prior_open_keys(["AAA", "ZZZ"], CAL[65]), await db.hvp_get_prior_open_keys(["AAA"], CAL[63]),
                await db.hvp_get_prior_open_keys([], CAL[65]))
    assert loop.run_until_complete(prior()) == ({KEY}, set(), set())

    # the scorer's two reads return what it scores
    async def read():
        return (await db.hvp_get_first_dates(CAL[0], CAL[-1]), await db.hvp_get_paths(CAL[63], CAL[63]))
    firsts, rows = loop.run_until_complete(read())
    assert firsts == [CAL[63]] and len(rows) == 1 and set(db.HVP_SCORER_COLS) == set(rows[0])
    live = sc.score(rows, (sc.REGISTRY[0],))["variants"][0]["trade_rows"][0]
    assert (live["entry_date"], live["fill"], live["fill_minute"], live["stop"]) == (CAL[BREAK], 10.0, 15, 9.4)


def test_the_guards_hold_in_sql(env):
    loop, pool, world = env
    for i in (63, 64, 65):
        loop.run_until_complete(rec.run_htf_variant_recorder(CAL[i]))
    before = _norm(loop.run_until_complete(_row(pool)))

    async def poke():
        # a second insert of the key changes nothing; a merge never rewrites a stored night or session
        await db.hvp_insert_paths([{**{c: None for c in db.HVP_PATH_COLS}, "ticker": "AAA", "pivot_high_date": KEY[1],
                                    "first_scan_date": CAL[1], "last_open_date": CAL[1], "status": "open",
                                    "truncated": True, "nights": {"x": 1}}])
        await db.hvp_merge_minutes([{"ticker": "AAA", "pivot_high_date": KEY[1], "minutes_feed": "iex",
                                     "minutes": {CAL[64].isoformat(): None, CAL[10].isoformat(): None}}])
        r = await _row(pool)
        await db.hvp_update_paths([{"ticker": "AAA", "pivot_high_date": KEY[1], "nights": {CAL[63].isoformat(): {"stage": "X"}},
                                    "last_open_date": r["last_open_date"], "status": r["status"], "end_reason": None,
                                    "minute_end_date": None, "daily": None, "daily_n": r["daily_n"], "fwd_n": 0,
                                    "fwd_cut": None, "complete": False, "last_bar_date": r["last_bar_date"]}])
        return await _row(pool)
    after = loop.run_until_complete(poke())
    assert after["first_scan_date"] == CAL[63] and after["minutes_feed"] == "sip" and after["truncated"] is False
    assert after["minutes"][CAL[64].isoformat()] is not None and after["minutes"][CAL[10].isoformat()] is None
    assert after["nights"][CAL[63].isoformat()]["stage"] == "TIGHTENING"
    assert _norm(after["daily"]) == before["daily"]                 # `daily` None keeps the stored bars

    # the live read lists the stored sessions without the bars; a cut row leaves it
    async def live():
        return await db.hvp_get_live_paths(CAL[0])
    lp = loop.run_until_complete(live())
    assert len(lp) == 1 and sorted(lp[0]["minute_days"]) == sorted(after["minutes"]) and "minutes" not in lp[0]

    async def cut():
        await db.hvp_cut("AAA", KEY[1], "split_1:2_on_x")
        await db.hvp_update_paths([{"ticker": "AAA", "pivot_high_date": KEY[1], "nights": {}, "last_open_date": CAL[65],
                                    "status": "ended", "end_reason": "gone", "minute_end_date": CAL[68], "daily": None,
                                    "daily_n": 0, "fwd_n": 0, "fwd_cut": None, "complete": False, "last_bar_date": None}])
        return await _row(pool), await db.hvp_get_live_paths(CAL[0]), await db.hvp_get_keys(["AAA", "ZZZ"])
    row, lp, keys = loop.run_until_complete(cut())
    assert row["complete"] is True and row["fwd_cut"] == "split_1:2_on_x" and row["status"] == "open"   # the update did not land
    assert lp == [] and keys == {KEY}
