"""Breakout rule variants side by side (2026-11-29) - the nightly RECORDER (`breakout_variant_recorder.py`).

Run end to end against an in-memory store carrying the SAME write guards the SQL has (a written row is only
replaced while it is retryable; a forward update only touches an open recorded row):
  * a name that trades through its level gets its minutes + the daily bars before; one that does not gets a light row;
  * the forward daily bars are appended night after night until 121 are stored (the setup's 120-session horizon
    + the next open), and a path is NOT complete on the night it holds exactly 120;
  * a MISSED NIGHT is recovered by the next run; a raised minute batch writes nothing and is asked again; an empty
    answer is a retryable `no_minutes` row;
  * a split between the list night and the breakout day voids the row; so does a split AFTER the breakout day that
    has already moved the stored bars when the row is written late; a split after a written row stops its path;
  * what is recorded scores (the recorder's rows are the scorer's input);
  * the job is registered, intelligence-owned, silent, and its SQL is in the deploy gate.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from agents.market_intelligence import breakout_variant_recorder as rec
from agents.market_intelligence import breakout_variant_scorer as sc
from agents.market_intelligence import db

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent.parent


def _sessions(start: dt.date, n: int) -> list:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


CAL = _sessions(dt.date(2026, 9, 14), 200)
D = CAL[60]                 # the list night
E = CAL[61]                 # the breakout day
NARROW = {"pass": True, "value": {"ratio": 0.4, "window": 40, "max": 0.6, "scored": True}}


def _minutes(day: dt.date) -> list:
    """Alpaca-shaped minutes (UTC `ts`): range high 9.90 / low 9.70, the 09:36 bar trades through 10.00."""
    out = []
    for k in range(390):
        o, h, l, c = ((9.80, 9.90, 9.70, 9.80) if k < 5 else (9.80, 9.95, 9.80, 9.95) if k == 5
                      else (9.95, 10.20, 9.90, 10.10) if k == 6 else (10.10, 10.15, 10.05, 10.10))
        ts = dt.datetime(day.year, day.month, day.day, 9, 30, tzinfo=ET) + dt.timedelta(minutes=k)
        out.append({"ts": ts.astimezone(dt.timezone.utc), "open": o, "high": h, "low": l, "close": c, "volume": 1000})
    return out


class World:
    """mi_daily_closes / mi_breakout_v1_list / mi_splits / the Alpaca minutes, and the path table with its guards."""

    def __init__(self):
        self.bars = {}                  # ticker -> {date: (o, h, l, c, v)}
        self.lists = {}                 # scan_date -> [list rows]
        self.splits = {}                # ticker -> [split rows]
        self.paths = {}                 # (scan_date, ticker) -> row
        self.audit = []
        self.minute_calls = []          # (day, tickers)
        self.minute_mode = "ok"         # ok | raise | empty
        for t, e_bar in (("AAA", (9.80, 10.20, 9.70, 10.10, 390000.0)), ("BBB", (9.50, 9.90, 9.40, 9.60, 1e6))):
            self.bars[t] = {d: (9.0, 9.1, 8.9, 9.0, 1e6) for d in CAL[:61]}
            self.bars[t][E] = e_bar
            px = e_bar[3]
            for d in CAL[62:]:
                px = round(px * 1.002, 4)
                self.bars[t][d] = (px, px * 1.01, px * 0.99, px, 1e6)
        self.lists[D] = [self._lrow("AAA", 1), self._lrow("BBB", 2)]

    @staticmethod
    def _lrow(t, rank):
        return {"scan_date": D, "ticker": t, "level": 10.0, "vol_bar": 1e6, "adr20": 0.10, "rs_best": 90.0,
                "close": 9.0, "list_rank": rank, "order_score": 0.5, "pick_score": -4.0, "dollar_vol20": 30e6,
                "rank_pick_model": rank, "rank_order_score": rank, "rank_dollar_volume": rank,
                "ranked_by": "pick_model", "grade": "A",
                "gates": {"narrow": NARROW, "adr": {"pass": True, "value": 0.10}}}

    # ── the db surface ──
    async def cb_get_calendar(self, upto, limit=400):
        return [d for d in CAL if d <= upto][-limit:]

    async def cb_get_ticker_bars(self, tickers, start, end):
        return [(t, d, *self.bars[t][d]) for t in sorted(tickers) for d in sorted(self.bars.get(t, {}))
                if start <= d <= end]

    async def cb_get_splits_after(self, tickers, after, upto):
        return {t: [s for s in self.splits.get(t, []) if after < s["execution_date"] <= upto] for t in tickers
                if any(after < s["execution_date"] <= upto for s in self.splits.get(t, []))}

    async def bvp_get_list_rows(self, scan_date):
        return [dict(r) for r in self.lists.get(scan_date, [])]

    async def bvp_get_states(self, scan_date):
        return {t: r["status"] for (sd, t), r in self.paths.items() if sd == scan_date}

    async def bvp_upsert_paths(self, rows):
        for r in rows:
            assert set(db.BVP_PATH_COLS) <= set(r), set(db.BVP_PATH_COLS) - set(r)
            json.dumps({k: r[k] for k in ("narrow", "gates", "e_bar", "minutes", "pre_bars")})    # plain JSON
            k = (r["scan_date"], r["ticker"])
            old = self.paths.get(k)
            if old is None:
                self.paths[k] = dict(r, fwd_bars=None, fwd_n=0, fwd_cut=None, complete=False)
            elif old["status"] in db.BVP_RETRYABLE_STATUSES:                     # the SQL's WHERE
                old.update(r)
        return len(rows)

    async def bvp_get_open_paths(self, stale_before):
        return [{"scan_date": r["scan_date"], "ticker": r["ticker"], "break_date": r["break_date"], "fwd_n": r["fwd_n"]}
                for r in self.paths.values()
                if r["status"] == "recorded" and not r["complete"] and r["break_date"] >= stale_before]

    async def bvp_update_forward(self, rows):
        for u in rows:
            r = self.paths[(u["scan_date"], u["ticker"])]
            if r["status"] == "recorded" and not r["complete"]:
                r.update({k: u[k] for k in ("fwd_bars", "fwd_n", "fwd_cut", "complete", "last_bar_date")})
        return len(rows)

    async def bvp_cut_forward(self, scan_date, ticker, reason):
        r = self.paths[(scan_date, ticker)]
        if r["status"] == "recorded" and not r["complete"]:
            r.update(fwd_cut=reason, complete=True)

    async def log_audit_event(self, event_type, summary, detail="", **_kw):
        self.audit.append((event_type, summary, detail))
        return True

    async def minute_window(self, tickers, start_et, end_et, timeout_s=6.0, *, raise_on_error=False):
        self.minute_calls.append((start_et.date(), tuple(tickers)))
        assert start_et.tzinfo is not None and (start_et.hour, start_et.minute) == (9, 30)
        if self.minute_mode == "raise":
            raise RuntimeError("alpaca down")
        if self.minute_mode == "empty":
            return {}
        return {t: _minutes(start_et.date()) for t in tickers}


@pytest.fixture
def world(monkeypatch):
    w = World()
    for name in ("cb_get_calendar", "cb_get_ticker_bars", "cb_get_splits_after", "bvp_get_list_rows",
                 "bvp_get_states", "bvp_upsert_paths", "bvp_get_open_paths", "bvp_update_forward",
                 "bvp_cut_forward", "log_audit_event"):
        monkeypatch.setattr(rec, name, getattr(w, name))
    from agents.market_intelligence import collector
    monkeypatch.setattr(collector, "get_alpaca_minute_bars_window", w.minute_window)
    return w


def run(day: dt.date) -> dict:
    return asyncio.run(rec.run_breakout_variant_recorder(day))


class TestTheNight:
    def test_a_breaking_name_gets_its_bars_and_a_quiet_one_a_light_row(self, world):
        out = run(E)
        a, b = world.paths[(D, "AAA")], world.paths[(D, "BBB")]
        assert a["status"] == "recorded" and a["broke"] is True and a["break_date"] == E
        assert a["minutes"]["m"] == list(range(390)) and a["minutes"]["h"][6] == 10.20
        assert len(a["pre_bars"]["c"]) == rec.PRE_SESSIONS and a["pre_bars"]["d"][-1] == D.isoformat()
        assert a["e_bar"] == {"o": 9.80, "h": 10.20, "l": 9.70, "c": 10.10, "v": 390000.0}
        # the list row rides along: rank, scores, the narrow reading, every gate, the setup version
        assert (a["list_rank"], a["pick_score"], a["dollar_vol20"], a["ranked_by"]) == (1, -4.0, 30e6, "pick_model")
        assert a["narrow"] == NARROW and a["gates"]["adr"]["value"] == 0.10
        from agents.market_intelligence.setup_versions import BREAKOUT_V1, setup_version_as_of
        assert a["setup_version"] == setup_version_as_of(BREAKOUT_V1, D) is not None     # no stamp: the version by date
        stamped = dict(world.lists[D][0], gates={"setup_version": "breakout_v9-test"})
        assert rec.list_fields(stamped, E)["setup_version"] == "breakout_v9-test"         # the row's own stamp wins
        assert b["status"] == "no_break" and b["broke"] is False
        assert b["minutes"] is None and b["pre_bars"] is None and b["e_bar"]["h"] == 9.90 and b["list_rank"] == 2
        # only the breaking name's minutes were asked for, for day E
        assert world.minute_calls == [(E, ("AAA",))]
        # ONE audit row, no error row; the summary names the counts
        assert [a_[0] for a_ in world.audit] == [rec.AUDIT_RUN_EVENT]
        assert out["status"] == {"recorded": 1, "no_break": 1} and out["path_rows"] == 2 and out["skipped"] is None

    def test_a_rerun_overwrites_nothing(self, world):
        run(E)
        before = json.dumps(sorted(world.paths.items()), default=str, sort_keys=True)
        world.bars["AAA"][E] = (1.0, 2.0, 0.5, 1.5, 9.0)        # even if the inputs changed underneath
        out = run(E)
        assert json.dumps(sorted(world.paths.items()), default=str, sort_keys=True) == before
        assert out["path_rows"] == 0 and world.minute_calls == [(E, ("AAA",))]

    def test_the_forward_bars_are_appended_until_121(self, world):
        H = rec.FWD_SESSIONS
        assert H == sc.HORIZON == rec.cb.EXIT_HORIZON == 120 and rec.FWD_STORE == H + 1     # ONE horizon, the setup's
        run(E)
        assert world.paths[(D, "AAA")]["fwd_n"] == 0
        run(CAL[62])
        a = world.paths[(D, "AAA")]
        assert a["fwd_n"] == 1 and a["fwd_bars"]["d"] == [CAL[62].isoformat()] and a["complete"] is False
        run(CAL[70])
        assert a["fwd_n"] == 9 and a["last_bar_date"] == CAL[70]
        # NIGHT BY NIGHT across the boundary: the night the path holds exactly the horizon's bars it is NOT complete
        # (a trail sale signalled on the horizon session fills at the NEXT open - `cb.walk_exit`'s contract)
        run(CAL[61 + H - 1])
        assert a["fwd_n"] == H - 1 and a["complete"] is False
        run(CAL[61 + H])
        assert a["fwd_n"] == H and a["complete"] is False and a["last_bar_date"] == CAL[61 + H]
        run(CAL[61 + H + 1])
        assert a["fwd_n"] == rec.FWD_STORE and a["complete"] is True
        assert a["fwd_bars"]["d"][0] == CAL[62].isoformat() and a["fwd_bars"]["d"][-1] == CAL[61 + H + 1].isoformat()
        run(CAL[61 + H + 4])                                      # complete: never touched again
        assert a["fwd_n"] == rec.FWD_STORE and a["fwd_bars"]["d"][-1] == CAL[61 + H + 1].isoformat()
        assert world.paths[(D, "BBB")]["fwd_n"] == 0              # a light row never grows

    def test_a_missed_night_is_recovered_by_the_next_run(self, world):
        out = run(CAL[62])                                        # the job did not run on E
        a = world.paths[(D, "AAA")]
        assert a["status"] == "recorded" and a["break_date"] == E and a["minutes"]["m"][-1] == 389
        assert (E, ("AAA",)) in world.minute_calls                # E's minutes, asked a day late
        assert a["fwd_n"] == 1 and world.paths[(D, "BBB")]["status"] == "no_break"
        assert out["status"]["recorded"] == 1

    def test_a_night_older_than_the_lookback_is_not_rebuilt(self, world):
        run(CAL[61 + rec.LOOKBACK_SESSIONS])
        assert (D, "AAA") not in world.paths

    def test_a_raised_minute_batch_writes_no_row_and_is_asked_again(self, world):
        world.minute_mode = "raise"
        out = run(E)
        assert (D, "AAA") not in world.paths and world.paths[(D, "BBB")]["status"] == "no_break"
        assert out["minutes_deferred"] == 1
        world.minute_mode = "ok"
        run(CAL[62])
        assert world.paths[(D, "AAA")]["status"] == "recorded"

    def test_a_feed_that_never_answers_leaves_a_counted_gap_on_the_last_lookback_night(self, world):
        world.minute_mode = "raise"
        run(E)
        run(CAL[62])
        assert (D, "AAA") not in world.paths                      # still inside the look-back: asked again
        run(CAL[63])                                              # E is now the OLDEST look-back day
        a = world.paths[(D, "AAA")]
        assert a["status"] == "no_minutes" and a["broke"] is True and a["minutes"] is None
        res = sc.score(list(world.paths.values()))
        assert res["variants"][0]["counts"]["unscorable:no_minutes"] == 1

    def test_an_empty_answer_is_a_retryable_row(self, world):
        world.minute_mode = "empty"
        run(E)
        a = world.paths[(D, "AAA")]
        assert a["status"] == "no_minutes" and a["broke"] is True and a["minutes"] is None
        world.minute_mode = "ok"
        run(CAL[62])
        assert a["status"] == "recorded" and a["minutes"]["m"][0] == 0

    def test_no_bar_today_skips_the_run(self, world):
        out = run(CAL[61] + dt.timedelta(days=2) if CAL[61].weekday() == 4 else dt.date(2026, 9, 12))
        assert out["skipped"] == "no_spy_bar_for_today" and world.paths == {}

    def test_a_split_between_the_list_night_and_the_breakout_voids_the_row(self, world):
        world.splits["AAA"] = [{"execution_date": E, "split_from": 1, "split_to": 2, "adjustment_applied": True,
                                "adjustment_outcome": "applied", "applied_factor": 0.5}]
        run(E)
        assert world.paths[(D, "AAA")]["status"] == "void_split" and world.paths[(D, "AAA")]["minutes"] is None
        assert world.minute_calls == []

    def test_a_split_after_the_breakout_voids_a_row_written_late(self, world):
        """The job missed night E. A 2-for-1 split executed on E+1 and the nightly pull applied it: E's stored bar
        and the bars before it are now HALVED while the list level (10.00) is still in the old frame. Read as they
        stand, AAA's high (5.10) is under its level -> a `no_break` row, which is never retried. The row is void."""
        for d in list(world.bars["AAA"]):
            if d <= E:
                o, h, l, c, v = world.bars["AAA"][d]
                world.bars["AAA"][d] = (o / 2, h / 2, l / 2, c / 2, v * 2)
        assert rec.classify(world.lists[D][0], (E, *world.bars["AAA"][E])) == rec.STATUS_NO_BREAK   # the wrong reading
        world.splits["AAA"] = [{"execution_date": CAL[62], "split_from": 1, "split_to": 2, "adjustment_applied": True,
                                "adjustment_outcome": "applied", "applied_factor": 0.5}]
        out = run(CAL[62])
        a = world.paths[(D, "AAA")]
        assert a["status"] == "void_split" and a["broke"] is False and a["minutes"] is None
        assert out["status"]["void_split"] == 1 and world.paths[(D, "BBB")]["status"] == "no_break"
        assert all(t != ("AAA",) for _d, t in world.minute_calls)

    def test_a_split_after_the_breakout_does_not_touch_a_row_written_on_time(self, world):
        run(E)                                                     # written on E: nothing after E had executed
        world.splits["AAA"] = [{"execution_date": CAL[62], "split_from": 1, "split_to": 2, "adjustment_applied": True,
                                "adjustment_outcome": "applied", "applied_factor": 0.5}]
        run(CAL[62])
        a = world.paths[(D, "AAA")]
        assert a["status"] == "recorded" and a["fwd_cut"].startswith("split_1:2_on_")    # the path stops, the row stays

    def test_a_split_after_the_breakout_stops_the_path_and_keeps_what_was_read(self, world):
        run(E)
        run(CAL[64])
        a = world.paths[(D, "AAA")]
        assert a["fwd_n"] == 3
        world.splits["AAA"] = [{"execution_date": CAL[65], "split_from": 1, "split_to": 2, "adjustment_applied": True,
                                "adjustment_outcome": "applied", "applied_factor": 0.5}]
        out = run(CAL[66])
        assert a["complete"] is True and a["fwd_cut"].startswith("split_1:2_on_") and a["fwd_n"] == 3
        assert out["fwd_cut_split"] == 1

    def test_a_missing_session_cuts_the_forward_window(self, world):
        run(E)
        del world.bars["AAA"][CAL[64]]
        run(CAL[66])
        a = world.paths[(D, "AAA")]
        assert a["fwd_n"] == 2 and a["fwd_cut"] == "missing_session" and a["complete"] is False

    def test_what_is_recorded_scores(self, world):
        run(E)
        run(CAL[70])
        res = sc.score(list(world.paths.values()))
        live = res["variants"][0]
        assert res["n_days"] == 1 and live["key"] == "a_live"
        assert [(t["ticker"], t["fill_minute"]) for t in live["trade_rows"]] == [("AAA", 6)]
        assert live["trade_rows"][0]["stop"] == 9.70 and live["counts"]["eligible"] == 2


class TestWiring:
    def test_the_job_is_registered_intelligence_owned_at_1759(self, monkeypatch):
        """What `start_scheduler` ACTUALLY registers (the #672 capture), not the file's text."""
        from agents.market_intelligence import scheduler as sched
        from tests.test_672_missed_job_recovery import _real_job_list
        _s, jobs = _real_job_list(monkeypatch)
        mine = [j for j in jobs if j.id == rec.JOB_ID]
        assert len(mine) == 1
        trig = str(mine[0].trigger)
        assert "hour='17'" in trig and "minute='59'" in trig and "day_of_week='mon-fri'" in trig
        assert str(mine[0].trigger.timezone) == "America/New_York"
        assert rec.JOB_ID in sched.INTELLIGENCE_OWNED_JOB_IDS and rec.JOB_ID not in sched.EXECUTION_OWNED_JOB_IDS
        # imported INSIDE the job function: the scheduler module itself never binds the recorder
        assert not hasattr(sched, "run_breakout_variant_recorder")

    def test_its_sql_is_in_the_deploy_gate_and_matches_the_ddl(self):
        sys_path_added = str(ROOT / "scripts")
        import sys
        if sys_path_added not in sys.path:
            sys.path.insert(0, sys_path_added)
        import preflight_db_updates as gate
        gated = {sql for _label, sql in gate.SHADOW_WRITER_STATEMENTS}
        for name in ("BVP_PATH_UPSERT_SQL", "BVP_FWD_UPDATE_SQL", "BVP_FWD_CUT_SQL", "BVP_LIST_ROWS_SQL",
                     "BVP_OPEN_PATHS_SQL", "BVP_SCORER_SQL", "BVP_STATES_SQL", "BVP_BREAK_DATES_SQL"):
            assert getattr(db, name) in gated, name
        assert "CREATE TABLE IF NOT EXISTS mi_breakout_variant_path" in db._BREAKOUT_VARIANT_DDL
        # (the boot's `conn.execute(_BREAKOUT_VARIANT_DDL)` is proven by this same gate at deploy: it PREPAREs the
        # statements above against the booted schema, so a boot without the table fails the deploy)
        # every column the writer sends / the scorer reads exists in the DDL; a row is replaced only while retryable
        for col in db.BVP_PATH_COLS + db.BVP_SCORER_COLS:
            assert re.search(rf"^\s+{col}\s", db._BREAKOUT_VARIANT_DDL, re.M), col
        assert "WHERE mi_breakout_variant_path.status IN ('no_minutes', 'no_daily_bar')" in db.BVP_PATH_UPSERT_SQL
        assert set(db.BVP_RETRYABLE_STATUSES) == {rec.STATUS_NO_MINUTES, rec.STATUS_NO_DAILY_BAR}

    def test_the_recorder_writes_only_its_own_table(self):
        """The db functions the module binds are its own six + the shared READERS + the audit helper; every write
        statement names only `mi_breakout_variant_path`; it binds no Telegram sender."""
        bound = {n for n, v in vars(rec).items() if callable(v) and getattr(v, "__module__", "") == db.__name__}
        assert bound == {"bvp_cut_forward", "bvp_get_list_rows", "bvp_get_open_paths", "bvp_get_states",
                         "bvp_update_forward", "bvp_upsert_paths", "cb_get_calendar", "cb_get_splits_after",
                         "cb_get_ticker_bars", "log_audit_event", "scale_from_split_rows", "scale_unmoved"}
        for sql in (db.BVP_PATH_UPSERT_SQL, db.BVP_FWD_UPDATE_SQL, db.BVP_FWD_CUT_SQL):
            assert re.findall(r"(?:INSERT INTO|UPDATE)\s+(mi_\w+)", sql) == ["mi_breakout_variant_path"]
        for sql in (db.BVP_LIST_ROWS_SQL, db.BVP_OPEN_PATHS_SQL, db.BVP_SCORER_SQL):
            assert sql.lstrip().upper().startswith("SELECT") and not re.search(r"\b(INSERT|UPDATE|DELETE)\b", sql)
        assert not any("telegram" in n.lower() or n.startswith("notify") for n in vars(rec))


class TestWeeklyReviewSection:
    def test_the_block_lists_every_variant_and_has_no_pipe_table(self, monkeypatch):
        from agents.market_intelligence import system_review as sr
        from tests.test_breakout_variant_scorer import fixture_rows

        seen = []

        async def days(start, end):
            return sorted({r["break_date"] for r in fixture_rows()})

        async def fake(start, end):
            assert start == end                                   # one recorded day in memory at a time
            seen.append(start)
            return [r for r in fixture_rows() if r["break_date"] == start]
        monkeypatch.setattr(db, "bvp_get_break_dates", days)
        monkeypatch.setattr(db, "bvp_get_paths", fake)
        block, phrase = asyncio.run(sr._breakout_variants_section(dt.date(2026, 12, 20)))
        lines = block.splitlines()
        assert "3 recorded days" in lines[0] and lines[1] == "```" and lines[-2] == "```"
        assert len(lines) == 1 + 1 + 1 + len(sc.REGISTRY) + 1 + 1 and "|" not in block
        table = lines[2:-2]
        assert [ln.split()[0] for ln in table[1:]] == [v.key for v in sc.REGISTRY]
        assert table[0].split() == ["variant", "n", "R/tr", "totR", "capR"]
        assert max(len(ln) for ln in table) <= 46                       # fits a phone's monospace line
        assert phrase == f"breakout variants: {len(sc.REGISTRY)} rule sets on 3 recorded days"
        assert seen == sorted(seen) and len(seen) == 3

    def test_no_recorded_day_prints_no_block_and_a_failed_read_says_so(self, monkeypatch):
        from agents.market_intelligence import system_review as sr

        async def empty(start, end):
            return []

        async def boom(start, end):
            raise RuntimeError("db down")
        monkeypatch.setattr(db, "bvp_get_break_dates", empty)
        assert asyncio.run(sr._breakout_variants_section(dt.date(2026, 12, 20))) == \
            ("", "breakout variants: no recorded day yet")
        monkeypatch.setattr(db, "bvp_get_break_dates", boom)
        block, phrase = asyncio.run(sr._breakout_variants_section(dt.date(2026, 12, 20)))
        assert block == "" and phrase.startswith("breakout variants: unavailable: ")

    def test_the_section_is_fold_only_and_never_an_ask(self, monkeypatch):
        """The whole review assembled: the block lands in the fold, its phrase on the checked line, and it raises
        nothing in the head's action lists."""
        from unittest.mock import AsyncMock
        from agents.market_intelligence import system_review as sr
        from tests.test_weekly_review_report_layout import _assemble
        monkeypatch.setattr(sr, "_breakout_variants_section", AsyncMock(
            return_value=("BV-BLOCK a_live 4 -0.17", "breakout variants: 8 rule sets on 3 recorded days")))
        base_head, _f, base_meta = _assemble(monkeypatch)
        assert "BV-BLOCK" in _f and "BV-BLOCK" not in base_head
        assert "breakout variants: 8 rule sets on 3 recorded days" in base_head
        monkeypatch.setattr(sr, "_breakout_variants_section", AsyncMock(return_value=("", "breakout variants: no recorded day yet")))
        head2, fold2, meta2 = _assemble(monkeypatch)
        assert (meta2["needs_you"], meta2["needs_me"]) == (base_meta["needs_you"], base_meta["needs_me"])
        assert "BV-BLOCK" not in fold2 and "breakout variants: no recorded day yet" in head2
        monkeypatch.setattr(sr, "_breakout_variants_section", AsyncMock(side_effect=RuntimeError("boom")))
        head3, _fold3, _m3 = _assemble(monkeypatch)                # a crash costs its own lines, never the review
        assert head3 and "breakout variants" not in head3
