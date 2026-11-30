"""Breakout rule-variant recorder - its SQL, run for REAL (2026-11-29).

`tests/test_breakout_variant_recorder.py` runs the job against an in-memory store that reproduces the SQL's write
guards. This file proves the reproduction faithful: the DDL, the guarded upsert, the forward update / cut and every
read are executed against a REAL Postgres through the real `db.bvp_*` functions, and the same nights are run on both
stores and compared.

SKIPPED unless `CB_SHADOW_TEST_PG_DSN` names a throwaway Postgres (the same opt-in as `tests/test_cb_shadow_pg.py`;
each run works in its own schema, dropped at the end).
"""
from __future__ import annotations

import asyncio
import os
import uuid

import pytest

from agents.market_intelligence import breakout_variant_recorder as rec
from agents.market_intelligence import breakout_variant_scorer as sc
from agents.market_intelligence import db
from tests.test_breakout_variant_recorder import CAL, D, E, World
from tests.test_cb_shadow_pg import BASE_DDL

PG_DSN = os.environ.get("CB_SHADOW_TEST_PG_DSN")
pytestmark = pytest.mark.skipif(not PG_DSN, reason="set CB_SHADOW_TEST_PG_DSN to a throwaway Postgres to run the SQL for real")

asyncpg = pytest.importorskip("asyncpg")
LIST_COLS = [c for c in db.BV1_LIST_COLS]


@pytest.fixture
def env(monkeypatch):
    holder = {}
    world = World()

    async def setup():
        admin = await asyncpg.connect(PG_DSN)
        schema = "bvp_" + uuid.uuid4().hex[:10]
        await admin.execute(f"CREATE SCHEMA {schema}")

        async def init(conn):
            await conn.set_type_codec("jsonb", encoder=db._json_encoder, decoder=db._json_decoder, schema="pg_catalog")
        pool = await asyncpg.create_pool(PG_DSN, init=init, min_size=1, max_size=4,
                                         server_settings={"search_path": schema})
        async with pool.acquire() as c:
            await c.execute(BASE_DDL)
            for _ in range(2):                                        # idempotent
                await c.execute(db._BREAKOUT_V1_DDL)
                await c.execute(db._BREAKOUT_VARIANT_DDL)
            await c.executemany(
                "INSERT INTO mi_daily_closes (trade_date, ticker, open_price, high_price, low_price, close, volume) "
                "VALUES ($1,$2,$3,$4,$5,$6,$7)",
                [(d, t, b[0], b[1], b[2], b[3], int(b[4])) for t, bars in world.bars.items() for d, b in bars.items()]
                + [(d, "SPY", 500.0, 501.0, 499.0, 500.0, 1) for d in CAL])
            for lrow in world.lists[D]:
                full = {**{c_: None for c_ in LIST_COLS}, **lrow, "security_type": "CS"}
                await c.execute(db.BV1_LIST_INSERT_SQL, *db._row_params(full, db.BV1_LIST_COLS, jsonb_dict={"gates"}))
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


def _fake_run(days) -> World:
    """The same nights on the in-memory store (its own event loop; the module's db names swapped for the fake's)."""
    w = World()
    mp = pytest.MonkeyPatch()
    try:
        for name in ("cb_get_calendar", "cb_get_ticker_bars", "cb_get_splits_after", "bvp_get_list_rows",
                     "bvp_get_states", "bvp_upsert_paths", "bvp_get_open_paths", "bvp_update_forward",
                     "bvp_cut_forward", "log_audit_event"):
            mp.setattr(rec, name, getattr(w, name))
        from agents.market_intelligence import collector
        mp.setattr(collector, "get_alpaca_minute_bars_window", w.minute_window)
        for d in days:
            asyncio.run(rec.run_breakout_variant_recorder(d))
    finally:
        mp.undo()
    return w


def test_every_statement_prepares_against_the_real_schema(env):
    loop, pool, _w = env

    async def go():
        async with pool.acquire() as c:
            n = {}
            for name in ("BVP_PATH_UPSERT_SQL", "BVP_FWD_UPDATE_SQL", "BVP_FWD_CUT_SQL", "BVP_LIST_ROWS_SQL",
                         "BVP_OPEN_PATHS_SQL", "BVP_SCORER_SQL"):
                n[name] = len((await c.prepare(getattr(db, name))).get_parameters())
            return n
    n = loop.run_until_complete(go())
    assert n["BVP_PATH_UPSERT_SQL"] == len(db.BVP_PATH_COLS) and n["BVP_FWD_UPDATE_SQL"] == 7
    assert (n["BVP_FWD_CUT_SQL"], n["BVP_LIST_ROWS_SQL"], n["BVP_OPEN_PATHS_SQL"], n["BVP_SCORER_SQL"]) == (3, 1, 1, 2)


def test_the_job_on_real_postgres_equals_the_in_memory_store(env):
    loop, pool, world = env
    nights = [E, E, CAL[62], CAL[70]]                         # E twice: the re-run must change nothing
    outs = [loop.run_until_complete(rec.run_breakout_variant_recorder(d)) for d in nights]
    assert outs[0]["status"] == {"recorded": 1, "no_break": 1} and outs[1]["path_rows"] == 0
    assert all(not o["step_errors"] and o["skipped"] is None for o in outs)

    async def read():
        days = await db.bvp_get_break_dates(CAL[0], CAL[-1])
        rows = await db.bvp_get_paths(CAL[0], CAL[-1])
        async with pool.acquire() as c:
            gates = await c.fetchval("SELECT gates FROM mi_breakout_variant_path WHERE ticker = 'AAA'")
            audit = await c.fetch("SELECT event_type FROM mi_audit_log ORDER BY id")
        return days, rows, gates, [r["event_type"] for r in audit]
    days, rows, gates, audit = loop.run_until_complete(read())
    assert days == [E] and audit == [rec.AUDIT_RUN_EVENT] * len(nights)
    assert isinstance(gates, dict) and gates["adr"]["value"] == 0.10          # jsonb encoded ONCE (a dict, not a string)
    fake = _fake_run(nights)
    by = {r["ticker"]: r for r in rows}
    for (_sd, t), want in fake.paths.items():
        got = by[t]
        for k in db.BVP_SCORER_COLS:
            if k in want:
                assert got[k] == want[k], (t, k)
    assert by["AAA"]["fwd_n"] == 9 and isinstance(by["AAA"]["minutes"], dict) and by["BBB"]["minutes"] is None
    # and what Postgres holds scores exactly like what the fake holds
    a, b = sc.score(rows), sc.score(list(fake.paths.values()))
    assert [(v["key"], v["trades"], v["open"], v["total_r"]) for v in a["variants"]] == \
        [(v["key"], v["trades"], v["open"], v["total_r"]) for v in b["variants"]]
    assert a["variants"][0]["trade_rows"][0]["ticker"] == "AAA"


def test_a_retryable_row_is_replaced_and_a_good_one_never_is(env):
    loop, pool, world = env
    world.minute_mode = "empty"
    loop.run_until_complete(rec.run_breakout_variant_recorder(E))

    async def status():
        async with pool.acquire() as c:
            return dict(await c.fetchrow(
                "SELECT status, minutes IS NULL AS no_minutes FROM mi_breakout_variant_path WHERE ticker = 'AAA'"))
    assert loop.run_until_complete(status()) == {"status": "no_minutes", "no_minutes": True}
    world.minute_mode = "ok"
    loop.run_until_complete(rec.run_breakout_variant_recorder(CAL[62]))
    assert loop.run_until_complete(status()) == {"status": "recorded", "no_minutes": False}
    # a direct second upsert of a WORSE row must not replace the recorded one
    bad = {**{c: None for c in db.BVP_PATH_COLS}, "scan_date": D, "ticker": "AAA", "break_date": E,
           "status": "no_break", "broke": False}
    loop.run_until_complete(db.bvp_upsert_paths([bad]))
    assert loop.run_until_complete(status()) == {"status": "recorded", "no_minutes": False}


def test_a_split_after_the_breakout_cuts_the_real_row(env):
    loop, pool, world = env
    loop.run_until_complete(rec.run_breakout_variant_recorder(E))
    loop.run_until_complete(rec.run_breakout_variant_recorder(CAL[64]))

    async def split():
        async with pool.acquire() as c:
            await c.execute("INSERT INTO mi_splits (ticker, execution_date, split_from, split_to, adjustment_applied, "
                            "adjustment_outcome, applied_factor) VALUES ('AAA', $1, 1, 2, TRUE, 'applied', 0.5)", CAL[65])
    loop.run_until_complete(split())
    out = loop.run_until_complete(rec.run_breakout_variant_recorder(CAL[66]))

    async def row():
        async with pool.acquire() as c:
            return dict(await c.fetchrow(
                "SELECT fwd_n, fwd_cut, complete FROM mi_breakout_variant_path WHERE ticker = 'AAA'"))
    r = loop.run_until_complete(row())
    assert out["fwd_cut_split"] == 1 and r["fwd_n"] == 3 and r["complete"] is True and r["fwd_cut"].startswith("split_1:2_on_")
