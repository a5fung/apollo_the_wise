"""HTF buy-point variants side by side (2026-11-29) - the nightly RECORDER (`htf_variant_recorder.py`).

Run end to end against an in-memory store carrying the SAME write guards the SQL has (a flag row is created once and
never replaced; a stored night or minute session is never rewritten; a complete or void row is never touched):
  * a flag gets ONE row the first night it reads TIGHTENING / COILED, with its fields, and its daily bars from 60
    sessions before the pole top;
  * every session an order could be working - the three after each open night - gets its minute bars, and no other;
  * the flag ENDS three sessions after its last open night; the daily bars are then appended night after night
    until 121 are stored past its last minute session (not complete on the night it holds exactly 120);
  * a re-run rewrites nothing; a MISSED NIGHT is recovered by the next run; a raised or empty minute read is asked
    again, and stored as a counted gap on its last look-back night;
  * a split that had already moved the bars when the row is first written voids it; a split after that stops the path;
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

from agents.market_intelligence import db
from agents.market_intelligence import htf_variant_recorder as rec
from agents.market_intelligence import htf_variant_scorer as sc

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent.parent


def _sessions(start: dt.date, n: int) -> list:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


CAL = _sessions(dt.date(2026, 3, 2), 320)
P = 60                       # the pole top
OPEN = (63, 64, 65)          # the nights the flag reads TIGHTENING
BREAK = 66                   # the session it trades through its 10.00 flag high (that night reads TRIGGERED)
END = OPEN[-1] + 3           # 68: the last session an order could be working -> the night the flag ends
KEY = ("AAA", CAL[P])


def _minutes(day: dt.date) -> list:
    """Alpaca-shaped minutes (UTC `ts`): ten quiet bars at 9.60, bar 10 opens 9.90 and trades 10.10 on 100,000
    shares, then the stock sits above 10.00 (each later bar opens at 10.00). The live scan first passes at the 09:45
    tick, so the live order fills at 10.00 in minute 15."""
    out = []
    for k in range(390):
        o, h, l, c, v = ((9.6, 9.7, 9.5, 9.6, 5000) if k < 10 else (9.9, 10.1, 9.9, 10.05, 100000) if k == 10
                         else (10.0, 10.6, 10.0, 10.2, 5000))
        ts = dt.datetime(day.year, day.month, day.day, 9, 30, tzinfo=ET) + dt.timedelta(minutes=k)
        out.append({"ts": ts.astimezone(dt.timezone.utc), "open": o, "high": h, "low": l, "close": c, "volume": v})
    return out


class World:
    """mi_daily_closes / mi_flag_candidates / mi_splits / the Alpaca minutes, and the path table with its guards."""

    def __init__(self):
        self.bars = {"AAA": {}}         # ticker -> {date: (o, h, l, c, v)}
        self.flags = {}                 # (scan_date, ticker) -> flag row
        self.splits = {}                # ticker -> [split rows]
        self.paths = {}                 # (ticker, pivot_high_date) -> row
        self.audit = []
        self.minute_calls = []          # (day, tickers)
        self.minute_mode = "ok"         # ok | raise | empty
        b = self.bars["AAA"]
        for i in range(P):
            b[CAL[i]] = (8.0, 8.1, 7.9, 8.0, 1e6)
        b[CAL[P]] = (9.0, 10.0, 8.9, 9.8, 3e6)
        for i in range(P + 1, BREAK):
            b[CAL[i]] = (9.5, 9.6, 9.3, 9.5, 1e6)
        b[CAL[BREAK]] = (9.6, 10.6, 9.5, 10.5, 2e6)
        b[CAL[BREAK + 1]] = (10.5, 11.0, 10.4, 10.9, 1e6)
        b[CAL[BREAK + 2]] = (10.9, 12.0, 10.8, 11.9, 1e6)
        px = 11.9
        for d in CAL[BREAK + 3:]:
            px = round(px * 1.002, 4)
            b[d] = (px, round(px * 1.01, 4), round(px * 0.99, 4), px, 1e6)
        for i in range(P + 3, len(CAL)):                        # the scan writes a row for the ticker every night
            stage = "TIGHTENING" if i in OPEN else "TRIGGERED" if i == BREAK else "unqualified"
            self.flag(i, stage, pivot=CAL[P] if i <= BREAK + 1 else CAL[BREAK])

    def flag(self, i, stage, *, ticker="AAA", pivot=None, **kw):
        row = {"ticker": ticker, "scan_date": CAL[i], "pivot_high_date": CAL[P] if pivot is None else pivot,
               "runup_start_date": CAL[30], "stage": stage, "held_from_stage": None, "base_high": 10.0,
               "base_low": 9.3, "base_age": i - P, "sma_10": 9.4, "sma_20": 9.0, "pivot_high_price": 10.0,
               "flag_depth_pct": 0.07, "runup_pct": 0.25, "range_contraction_ratio": 0.6,
               "vol_contraction_ratio": 0.5, "triggered_from": None, **kw}
        self.flags[(CAL[i], ticker)] = row
        return row

    # ── the db surface ──
    async def cb_get_calendar(self, upto, limit=400):
        return [d for d in CAL if d <= upto][-limit:]

    async def cb_get_ticker_bars(self, tickers, start, end):
        return [(t, d, *self.bars[t][d]) for t in sorted(tickers) for d in sorted(self.bars.get(t, {}))
                if start <= d <= end]

    async def cb_get_splits_after(self, tickers, after, upto):
        return {t: [s for s in self.splits.get(t, []) if after < s["execution_date"] <= upto] for t in tickers
                if any(after < s["execution_date"] <= upto for s in self.splits.get(t, []))}

    async def hvp_scan_exists(self, scan_date):
        return any(sd == scan_date for sd, _t in self.flags)

    async def hvp_get_flag_rows(self, start, end, tickers):
        return [dict(r) for (sd, t), r in sorted(self.flags.items())
                if start <= sd <= end and r["pivot_high_date"] is not None
                and (r["stage"] in ("TIGHTENING", "COILED") or t in tickers)]

    async def hvp_get_live_paths(self, stale_before):
        return [{**{k: r[k] for k in ("ticker", "pivot_high_date", "first_scan_date", "last_open_date", "status",
                                      "end_reason", "minute_end_date", "daily_n", "fwd_n", "fwd_cut", "last_bar_date")},
                 "nights": json.loads(json.dumps(r["nights"])), "minute_days": sorted(r["minutes"] or {})}
                for r in self.paths.values()
                if not r["complete"] and r["status"] != "void_split"
                and (r["minute_end_date"] is None or r["minute_end_date"] >= stale_before)]

    async def hvp_get_keys(self, tickers):
        return {k for k in self.paths if k[0] in tickers}

    async def hvp_get_prior_open_keys(self, tickers, before):
        return {(t, r["pivot_high_date"]) for (sd, t), r in self.flags.items()
                if t in tickers and sd < before and r["pivot_high_date"] is not None
                and r["stage"] in ("TIGHTENING", "COILED")}

    async def hvp_insert_paths(self, rows):
        for r in rows:
            assert set(db.HVP_PATH_COLS) <= set(r), set(db.HVP_PATH_COLS) - set(r)
            json.dumps(r["nights"])                                              # plain JSON
            k = (r["ticker"], r["pivot_high_date"])
            if k not in self.paths:                                              # ON CONFLICT DO NOTHING
                self.paths[k] = dict(r, end_reason=None, daily=None, daily_n=0, minutes=None, minutes_feed=None,
                                     minute_end_date=None, fwd_n=0, fwd_cut=None, complete=False, last_bar_date=None)
        return len(rows)

    async def hvp_update_paths(self, rows):
        for u in rows:
            json.dumps([u["nights"], u["daily"]])
            r = self.paths[(u["ticker"], u["pivot_high_date"])]
            if r["complete"] or r["status"] == "void_split":                     # the SQL's WHERE
                continue
            r["nights"] = {**u["nights"], **(r["nights"] or {})}                 # `$3 || nights`: the stored night wins
            if u["daily"] is not None:
                r["daily"] = u["daily"]
            r.update({k: u[k] for k in ("last_open_date", "status", "end_reason", "minute_end_date", "daily_n",
                                        "fwd_n", "fwd_cut", "complete", "last_bar_date")})
        return len(rows)

    async def hvp_merge_minutes(self, rows):
        for u in rows:
            json.dumps(u["minutes"])
            r = self.paths[(u["ticker"], u["pivot_high_date"])]
            if r["status"] == "void_split":
                continue
            r["minutes"] = {**u["minutes"], **(r["minutes"] or {})}              # the stored session wins
            r["minutes_feed"] = r["minutes_feed"] or u["minutes_feed"]
        return len(rows)

    async def hvp_cut(self, ticker, pivot, reason):
        r = self.paths[(ticker, pivot)]
        if not r["complete"] and r["status"] != "void_split":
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


DB_NAMES = ("cb_get_calendar", "cb_get_ticker_bars", "cb_get_splits_after", "hvp_scan_exists", "hvp_get_flag_rows",
            "hvp_get_live_paths", "hvp_get_keys", "hvp_get_prior_open_keys", "hvp_insert_paths", "hvp_update_paths", "hvp_merge_minutes",
            "hvp_cut", "log_audit_event")


@pytest.fixture
def world(monkeypatch):
    w = World()
    for name in DB_NAMES:
        monkeypatch.setattr(rec, name, getattr(w, name))
    from agents.market_intelligence import collector
    monkeypatch.setattr(collector, "get_alpaca_minute_bars_window", w.minute_window)
    monkeypatch.setenv("ALPACA_DATA_FEED", "sip")
    return w


def run(i: int) -> dict:
    return asyncio.run(rec.run_htf_variant_recorder(CAL[i]))


def days(path, field="minutes") -> list:
    return sorted(path[field] or {})


def iso(*idx) -> list:
    return [CAL[i].isoformat() for i in idx]


class TestTheNight:
    def test_the_first_open_night_creates_the_flags_row(self, world):
        assert run(62)["new_flags"] == 0 and world.paths == {}                     # not TIGHTENING yet: no row
        out = run(63)
        p = world.paths[KEY]
        assert (p["first_scan_date"], p["last_open_date"], p["status"]) == (CAL[63], CAL[63], "open")
        assert (p["pivot_high_price"], p["runup_start_date"]) == (10.0, CAL[30])
        assert days(p, "nights") == iso(63)
        n = p["nights"][CAL[63].isoformat()]
        assert set(n) == set(db.HVP_NIGHT_COLS)
        assert (n["stage"], n["base_high"], n["base_low"], n["sma_10"], n["sma_20"], n["base_age"]) == \
            ("TIGHTENING", 10.0, 9.3, 9.4, 9.0, 3)
        # the daily bars: 60 sessions before the pole top through tonight
        assert p["daily"]["d"][0] == CAL[0].isoformat() and p["daily"]["d"][-1] == CAL[63].isoformat()
        assert p["daily_n"] == len(p["daily"]["c"]) == 64 and p["daily"]["h"][P] == 10.0
        # no order could have been working yet: no minutes asked
        assert p["minutes"] is None and world.minute_calls == []
        assert [a[0] for a in world.audit][-1] == rec.AUDIT_RUN_EVENT and out["new_flags"] == 1
        assert out["live_paths"] == 1 and out["skipped"] is None

    def test_a_flag_already_open_before_the_first_night_seen_is_marked(self, world):
        """The flag reads TIGHTENING on nights 63, 64, 65. A first run on night 67 (the deploy night, or after more
        than 3 missed nights) sees only night 65 of them: the row is created from there and MARKED, because whatever
        its orders did on 64-65 is not on record. The scorer counts such a row and does not score it."""
        out = run(67)
        p = world.paths[KEY]
        assert (p["first_scan_date"], p["truncated"], out["new_flags"], out["truncated_flags"]) == (CAL[65], True, 1, 1)
        for i in range(68, 72):
            run(i)
        res = sc.score([p])
        assert (res["n_flags"], res["truncated"]) == (0, 1) and all(v["trades"] == 0 for v in res["variants"])

    @pytest.mark.parametrize("first_run", [63, 64, 65])
    def test_a_flag_seen_from_its_first_open_night_is_whole(self, world, first_run):
        out = run(first_run)                       # the 3-night look-back still reaches night 63
        p = world.paths[KEY]
        assert (p["first_scan_date"], p["truncated"], out["truncated_flags"]) == (CAL[63], False, 0)

    def test_a_flag_that_loosened_and_reopened_before_the_window_is_marked_too(self, world):
        """Open on 63, WATCH on 64-65, open again on 66; first run on night 68 (look-back 66-68)."""
        world.flag(64, "WATCH")
        world.flag(65, "WATCH")
        world.flag(66, "TIGHTENING")
        run(68)
        p = world.paths[KEY]
        assert (p["first_scan_date"], p["truncated"]) == (CAL[66], True)

    def test_minutes_are_recorded_for_every_session_an_order_could_work(self, world):
        for i in range(63, 72):
            run(i)
        p = world.paths[KEY]
        # open nights 63-65 -> the sessions 64 .. 68 (65 + 3), and nothing after
        assert days(p) == iso(64, 65, 66, 67, 68)
        assert world.minute_calls == [(CAL[i], ("AAA",)) for i in (64, 65, 66, 67, 68)]
        m = p["minutes"][CAL[BREAK].isoformat()]
        assert m["m"] == list(range(390)) and m["h"][10] == 10.1 and m["v"][10] == 100000.0
        assert p["minutes_feed"] == "sip"
        # every night of this pole top is kept, whatever its stage (the scan re-anchors the pole top after 67)
        assert days(p, "nights") == iso(63, 64, 65, 66, 67)
        assert [p["nights"][d]["stage"] for d in iso(65, 66, 67)] == ["TIGHTENING", "TRIGGERED", "unqualified"]

    def test_the_flag_ends_three_sessions_after_its_last_open_night(self, world):
        for i in range(63, END):
            run(i)
        p = world.paths[KEY]
        assert (p["status"], p["minute_end_date"], p["end_reason"], p["last_open_date"]) == ("open", None, None, CAL[65])
        out = run(END)
        assert (p["status"], p["minute_end_date"], p["end_reason"]) == ("ended", CAL[END], "break")
        assert out["ended"] == 1 and p["fwd_n"] == 0 and p["complete"] is False

    def test_the_end_reasons(self):
        n = {CAL[63]: {"stage": "TIGHTENING"}}
        assert rec.end_reason(n, CAL[63]) == "gone"
        assert rec.end_reason({**n, CAL[64]: {"stage": "WATCH"}}, CAL[63]) == "loosened"
        assert rec.end_reason({**n, CAL[64]: {"stage": "WATCH"}, CAL[65]: {"stage": "INVALIDATED"}}, CAL[63]) == "invalidated"
        assert rec.end_reason({**n, CAL[64]: {"stage": "INVALIDATED"}, CAL[65]: {"stage": "TRIGGERED"}}, CAL[63]) == "break"

    def test_a_held_or_missing_night_is_not_an_end_and_the_flag_reopens(self, world):
        world.flag(64, "WATCH")                                    # one loose night between two open ones
        del world.flags[(CAL[65], "AAA")]                          # and one night the ticker fell off the scan
        world.flag(66, "COILED")
        world.flag(65, "unqualified", ticker="ZZZ", pivot=CAL[40])  # (the scan still ran on night 65)
        for i in range(63, 72):
            run(i)
        p = world.paths[KEY]
        assert p["last_open_date"] == CAL[66] and p["minute_end_date"] == CAL[69] and p["status"] == "ended"
        # sessions after open nights 63 and 66: 64, 65, 66 and 67, 68, 69
        assert days(p) == iso(64, 65, 66, 67, 68, 69)
        # an ENDED flag that reads TIGHTENING again under the same pole top re-opens
        world.flag(72, "TIGHTENING")
        run(72)
        assert (p["status"], p["minute_end_date"], p["last_open_date"]) == ("open", None, CAL[72])
        run(73)
        assert CAL[73].isoformat() in p["minutes"]

    def test_the_daily_bars_are_appended_until_121_past_the_last_minute_session(self, world):
        assert rec.FWD_SESSIONS == sc.E2_HORIZON == rec.cb.EXIT_HORIZON == 120 and rec.FWD_STORE == 121
        for i in range(63, END + 120):
            run(i)
        p = world.paths[KEY]
        assert p["fwd_n"] == 119 and p["complete"] is False
        run(END + 120)
        assert p["fwd_n"] == 120 and p["complete"] is False                        # exactly 120: not complete yet
        out = run(END + 121)
        assert p["fwd_n"] == 121 and p["complete"] is True and out["completed"] == 1
        assert p["daily"]["d"][-1] == CAL[END + 121].isoformat() == p["last_bar_date"].isoformat()
        assert p["daily_n"] == END + 121 + 1
        before = json.dumps(p, default=str, sort_keys=True)
        out = run(END + 122)                                                       # complete: never touched again
        assert json.dumps(p, default=str, sort_keys=True) == before and out["live_paths"] == 0
        # an entry on the LAST minute session still has its 120 managed sessions on the row
        assert len(p["daily"]["d"]) - 1 - p["daily"]["d"].index(CAL[END].isoformat()) >= sc.E2_HORIZON

    def test_a_rerun_rewrites_nothing(self, world):
        for i in range(63, 67):
            run(i)
        before = json.dumps(sorted(world.paths.items(), key=str), default=str, sort_keys=True)
        calls = list(world.minute_calls)
        world.flags[(CAL[65], "AAA")]["base_high"] = 99.0          # even if the scan's row changed underneath
        out = run(66)
        assert json.dumps(sorted(world.paths.items(), key=str), default=str, sort_keys=True) == before
        assert world.minute_calls == calls and out["new_flags"] == 0 and out["minute_sessions"] == 0
        assert world.paths[KEY]["nights"][CAL[65].isoformat()]["base_high"] == 10.0

    def test_a_missed_night_is_recovered(self, world):
        """No run on nights 63 and 64: night 65 creates the flag dated at its FIRST open night and reads the two
        sessions' minutes it missed."""
        out = run(65)
        p = world.paths[KEY]
        assert p["first_scan_date"] == CAL[63] and days(p, "nights") == iso(63, 64, 65) and out["new_flags"] == 1
        assert days(p) == iso(64, 65)
        assert sorted(world.minute_calls) == [(CAL[64], ("AAA",)), (CAL[65], ("AAA",))]
        # a later hole: no run on 66 and 67 -> night 68 reads sessions 66, 67, 68
        run(68)
        assert days(p) == iso(64, 65, 66, 67, 68) and days(p, "nights") == iso(63, 64, 65, 66, 67)

    @pytest.mark.parametrize("mode", ["raise", "empty"])
    def test_minutes_that_do_not_come_are_asked_again_then_stored_as_a_gap(self, world, mode):
        run(63)
        world.minute_mode = mode
        out = run(64)
        p = world.paths[KEY]
        assert p["minutes"] is None and out["minutes_deferred"] == 1 and out["minute_gaps"] == 0
        out = run(65)                                              # session 64 asked again, with 65
        assert p["minutes"] is None and out["minutes_deferred"] == 2
        out = run(66)                                              # 64 is now the oldest look-back session: a gap
        assert p["minutes"] == {CAL[64].isoformat(): None} and out["minute_gaps"] == 1
        world.minute_mode = "ok"
        run(67)                                                    # the feed is back: 65, 66, 67 arrive; 64 stays a gap
        assert days(p) == iso(64, 65, 66, 67) and p["minutes"][CAL[64].isoformat()] is None
        assert p["minutes"][CAL[65].isoformat()]["m"] == list(range(390))
        # the scorer abstains on a gap it needs, never guessing from the daily bar
        gap = dict(p, minutes={**p["minutes"], CAL[BREAK].isoformat(): None})
        s = sc.score([gap], (sc.REGISTRY[0],))["variants"][0]
        assert s["trade_rows"] == [] and s["counts"]["no_entry:no_minutes"] == 1

    def test_no_more_than_28_minute_sessions_per_flag(self, world):
        for i in range(P + 3, P + 3 + 40):                         # a flag the scan keeps open for 40 nights
            world.flag(i, "TIGHTENING")
        outs = [run(i) for i in range(P + 3, P + 3 + 40)]
        assert len(world.paths[KEY]["minutes"]) == rec.MAX_MINUTE_SESSIONS == 28
        assert sum(o["minute_cap"] for o in outs) > 0

    def test_a_second_pole_top_is_a_second_flag(self, world):
        for i in (70, 71):
            world.flag(i, "COILED", pivot=CAL[BREAK])
        for i in range(63, 73):
            run(i)
        assert set(world.paths) == {KEY, ("AAA", CAL[BREAK])}
        q = world.paths[("AAA", CAL[BREAK])]
        assert q["first_scan_date"] == CAL[70] and days(q) == iso(71, 72)
        assert q["daily"]["d"][0] == CAL[BREAK - 60].isoformat()
        assert days(world.paths[KEY]) == iso(64, 65, 66, 67, 68)   # the first flag is untouched by it

    def test_no_scan_tonight_or_no_spy_bar_skips_the_run(self, world):
        run(63)
        del world.flags[(CAL[64], "AAA")]
        out = run(64)
        assert out["skipped"] == "no_flag_scan_for_today" and world.paths[KEY]["minutes"] is None
        assert "skipped" in world.audit[-1][1]
        out = asyncio.run(rec.run_htf_variant_recorder(CAL[64] + dt.timedelta(days=1) if CAL[64].weekday() == 4
                                                       else dt.date(2026, 5, 30)))          # a Saturday
        assert out["skipped"] == "no_spy_bar_for_today"

    def test_a_past_night_run_again_leaves_newer_rows_alone(self, world):
        """The #672 recovery can re-run the job pinned to a PAST date. A row that already holds later nights is not
        re-judged against a calendar that ends before them (that read used to raise on the unknown night)."""
        for i in range(63, 67):
            run(i)
        before = json.dumps(sorted(world.paths.items(), key=str), default=str, sort_keys=True)
        calls = list(world.minute_calls)
        for i in (65, 64, 63):
            out = run(i)
            assert out["ahead_of_today"] == 1 and out["live_paths"] == 0 and out["new_flags"] == 0
            assert out["path_errors"] == [] and out["step_errors"] == []
        assert json.dumps(sorted(world.paths.items(), key=str), default=str, sort_keys=True) == before
        assert world.minute_calls == calls
        run(67)                                                    # and the next real night carries on
        assert days(world.paths[KEY]) == iso(64, 65, 66, 67)

    def test_a_scan_row_dated_off_the_calendar_is_ignored(self, world):
        sat = CAL[64] + dt.timedelta(days=1) if CAL[64].weekday() == 4 else next(
            d + dt.timedelta(days=1) for d in CAL[63:70] if d.weekday() == 4)
        assert sat not in CAL
        world.flags[(sat, "AAA")] = dict(world.flags[(CAL[64], "AAA")], scan_date=sat, stage="COILED")
        for i in range(63, 72):
            assert run(i)["path_errors"] == []
        p = world.paths[KEY]
        assert sat.isoformat() not in p["nights"] and p["last_open_date"] == CAL[65] and p["status"] == "ended"

    def test_one_bad_flag_does_not_cost_the_others_their_night(self, world, monkeypatch):
        world.bars["BBB"] = dict(world.bars["AAA"])
        for i in OPEN:
            world.flag(i, "TIGHTENING", ticker="BBB")
        run(63)
        real = rec.state_of
        calls = {"n": 0}

        def flaky(nights, today, cal, cal_index):
            calls["n"] += 1
            if calls["n"] % 2 == 1:                                # the first flag of each night (AAA, by ticker order)
                raise KeyError("a night the calendar does not hold")
            return real(nights, today, cal, cal_index)
        monkeypatch.setattr(rec, "state_of", flaky)
        out = run(64)                                              # no raise: BBB still records
        assert len(out["path_errors"]) == 1 and out["path_errors"][0].startswith("AAA ")
        assert days(world.paths[("BBB", CAL[P])]) == iso(64) and world.paths[KEY]["minutes"] is None
        assert [a[0] for a in world.audit][-2:] == [rec.AUDIT_ERROR_EVENT, rec.AUDIT_RUN_EVENT]
        assert "1 FLAG PATH ERROR(S)" in world.audit[-1][1]
        monkeypatch.setattr(rec, "state_of", real)
        run(65)                                                    # the flag that failed catches up from the look-back
        assert days(world.paths[KEY]) == iso(64, 65)

        def always(*a, **k):
            raise KeyError("x")
        monkeypatch.setattr(rec, "state_of", always)
        with pytest.raises(RuntimeError, match="every flag path failed"):
            run(66)                                                # nothing recorded at all IS a crash: it pages

    def test_a_crash_is_audited_then_raised(self, world, monkeypatch):
        run(63)

        async def boom(*a, **k):
            raise RuntimeError("db down")
        monkeypatch.setattr(rec, "hvp_update_paths", boom)
        with pytest.raises(RuntimeError):
            run(64)
        assert world.audit[-1][0] == rec.AUDIT_RUN_EVENT and "ERROR" in world.audit[-1][1]


class TestSplits:
    def test_a_split_that_already_moved_the_bars_voids_a_row_written_late(self, world):
        """The flag's first open night is 63; the first run is night 65, after a split executed on 64 had re-scaled
        the stored bars: the night-63 levels and tonight's bars are in different frames."""
        world.splits["AAA"] = [{"ticker": "AAA", "execution_date": CAL[64], "split_from": 1, "split_to": 2,
                                "adjustment_applied": True, "adjustment_outcome": "applied", "applied_factor": 0.5}]
        out = run(65)
        p = world.paths[KEY]
        assert p["status"] == "void_split" and p["daily"] is None and p["minutes"] is None and out["void_split"] == 1
        run(66)
        assert p["status"] == "void_split" and world.minute_calls == []           # never touched again
        assert sc.score([p])["n_flags"] == 0                                       # and never scored

    def test_a_phantom_split_voids_nothing(self, world):
        world.splits["AAA"] = [{"ticker": "AAA", "execution_date": CAL[64], "split_from": 1, "split_to": 2,
                                "adjustment_applied": True, "adjustment_outcome": "phantom", "applied_factor": 1.0}]
        run(65)
        assert world.paths[KEY]["status"] == "open" and days(world.paths[KEY]) == iso(64, 65)

    def test_a_split_after_the_row_exists_stops_the_path(self, world):
        for i in range(63, 67):
            run(i)
        p = world.paths[KEY]
        n_daily = p["daily_n"]
        world.splits["AAA"] = [{"ticker": "AAA", "execution_date": CAL[67], "split_from": 1, "split_to": 3,
                                "adjustment_applied": True, "adjustment_outcome": "applied", "applied_factor": 1 / 3}]
        out = run(67)
        assert out["cut_split"] == 1 and p["complete"] is True and p["fwd_cut"].startswith("split_1:3_on_")
        assert p["daily_n"] == n_daily and days(p) == iso(64, 65, 66)              # what was read before it stays

    def test_an_unapplied_split_waits(self, world):
        run(63)
        world.splits["AAA"] = [{"ticker": "AAA", "execution_date": CAL[64], "split_from": 1, "split_to": 2,
                                "adjustment_applied": False, "adjustment_outcome": None, "applied_factor": None}]
        out = run(64)
        p = world.paths[KEY]
        assert out["split_deferred"] == 1 and p["minutes"] is None and p["complete"] is False


class TestWhatIsRecordedScores:
    def test_the_recorders_rows_are_the_scorers_input(self, world):
        for i in range(63, END + 122):
            run(i)
        p = world.paths[KEY]
        res = sc.score([p])
        by = {s["key"]: s for s in res["variants"]}
        live = by["a_live"]["trade_rows"][0]
        # the flag-high buy on session 66: filled 10.00 in minute 15 (the scan's 09:45 tick), our stop 9.40, +3R on 68
        assert (live["entry_date"], live["fill"], live["fill_minute"], live["stop"]) == (CAL[BREAK], 10.0, 15, 9.4)
        assert (live["status"], live["r"]) == ("capture", 3.0) and by["a_live"]["counts"]["volume_test:minute_pace"] == 1
        assert by["b_live_mgmt"]["trades"] == 1 and by["b_live_mgmt"]["trade_rows"][0]["mature"] is True
        assert by["g_inside"]["trades"] == 0                       # no inside day in this flag
        assert res["n_flags"] == 1 and res["first_night"] == CAL[63]


class TestWiring:
    def test_the_job_is_registered_intelligence_owned_at_1806(self, monkeypatch):
        """What `start_scheduler` ACTUALLY registers (the #672 capture), not the file's text."""
        from agents.market_intelligence import scheduler as sched
        from tests.test_672_missed_job_recovery import _real_job_list
        _s, jobs = _real_job_list(monkeypatch)
        mine = [j for j in jobs if j.id == rec.JOB_ID]
        assert len(mine) == 1
        trig = str(mine[0].trigger)
        assert "hour='18'" in trig and "minute='6'" in trig and "day_of_week='mon-fri'" in trig
        assert str(mine[0].trigger.timezone) == "America/New_York"
        assert rec.JOB_ID in sched.INTELLIGENCE_OWNED_JOB_IDS and rec.JOB_ID not in sched.EXECUTION_OWNED_JOB_IDS
        assert not hasattr(sched, "run_htf_variant_recorder")       # imported INSIDE the job function
        # after the flag scan it reads, and alone on its minute
        flag = [j for j in jobs if j.id == sched.JOB_FLAG_SCAN][0]
        assert "hour='17'" in str(flag.trigger) and "minute='25'" in str(flag.trigger)
        same_minute = [j.id for j in jobs if "hour='18'" in str(j.trigger) and "minute='6'" in str(j.trigger)]
        assert same_minute == [rec.JOB_ID]

    def test_its_sql_is_in_the_deploy_gate_and_matches_the_ddl(self):
        import sys
        if str(ROOT / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT / "scripts"))
        import preflight_db_updates as gate
        gated = {sql for _label, sql in gate.SHADOW_WRITER_STATEMENTS}
        names = [n for n in vars(db) if n.startswith("HVP_") and n.endswith("_SQL")]
        assert len(names) == 11
        for name in names:
            assert getattr(db, name) in gated, name
        assert "CREATE TABLE IF NOT EXISTS mi_htf_variant_path" in db._HTF_VARIANT_DDL
        assert "truncated" in db.HVP_PATH_COLS and "truncated" in db.HVP_SCORER_COLS
        assert re.findall(r"FROM\s+(mi_\w+)", db.HVP_PRIOR_OPEN_SQL) == ["mi_flag_candidates"]
        for col in db.HVP_PATH_COLS + db.HVP_SCORER_COLS + ("minutes", "last_bar_date", "runup_start_date"):
            assert re.search(rf"^\s+{col}\s", db._HTF_VARIANT_DDL, re.M), col
        # a stored night / session wins a merge; a created row is never replaced; a finished one never updated
        assert "$3::jsonb || COALESCE(nights" in db.HVP_STATE_UPDATE_SQL
        assert "$3::jsonb || COALESCE(minutes" in db.HVP_MINUTES_MERGE_SQL
        assert "ON CONFLICT (ticker, pivot_high_date) DO NOTHING" in db.HVP_PATH_INSERT_SQL
        assert "complete = FALSE AND status <> 'void_split'" in db.HVP_STATE_UPDATE_SQL
        assert db.HVP_OPEN_STAGES == rec.OPEN_STAGES == ("TIGHTENING", "COILED")

    # (That the boot EXECUTES `_HTF_VARIANT_DDL`, and that every `mi_flag_candidates` column `HVP_FLAG_ROWS_SQL` names
    # exists, is proven at deploy by the gate above: it PREPAREs each statement against the booted schema, so a boot
    # without the table - or a flag table without a column - fails the deploy.)

    def test_the_recorder_writes_only_its_own_table(self):
        """The db functions the module binds are its own + the shared READERS + the audit helper; every write
        statement names only `mi_htf_variant_path`; the flag scan's table is only ever SELECTed; no Telegram."""
        bound = {n for n, v in vars(rec).items() if callable(v) and getattr(v, "__module__", "") == db.__name__}
        assert bound == set(DB_NAMES) | {"scale_from_split_rows", "scale_unmoved"}
        for sql in (db.HVP_PATH_INSERT_SQL, db.HVP_STATE_UPDATE_SQL, db.HVP_MINUTES_MERGE_SQL, db.HVP_CUT_SQL):
            assert re.findall(r"(?:INSERT INTO|UPDATE)\s+(mi_\w+)", sql) == ["mi_htf_variant_path"]
        for sql in (db.HVP_SCAN_EXISTS_SQL, db.HVP_FLAG_ROWS_SQL, db.HVP_LIVE_PATHS_SQL, db.HVP_KEYS_SQL,
                    db.HVP_PRIOR_OPEN_SQL, db.HVP_FIRST_DATES_SQL, db.HVP_SCORER_SQL):
            assert sql.lstrip().upper().startswith("SELECT") and not re.search(r"\b(INSERT|UPDATE|DELETE)\b", sql)
        assert not any("telegram" in n.lower() or n.startswith("notify") for n in vars(rec))
        assert "flag_detector" not in vars(rec) and "fd" not in vars(rec)          # detection is not even imported


class TestWeeklyReviewSection:
    def _rows(self):
        from tests.test_htf_variant_scorer import fixture_rows
        return fixture_rows()

    def test_the_block_lists_every_variant_and_has_no_pipe_table(self, monkeypatch):
        from agents.market_intelligence import system_review as sr
        rows, seen = self._rows(), []

        async def nights(start, end):
            assert end - start == dt.timedelta(days=sr._HTF_VARIANT_DAYS)
            return sorted({r["first_scan_date"] for r in rows})

        async def fake(start, end):
            assert start == end                                   # one night's flags in memory at a time
            seen.append(start)
            return [r for r in rows if r["first_scan_date"] == start]
        monkeypatch.setattr(db, "hvp_get_first_dates", nights)
        monkeypatch.setattr(db, "hvp_get_paths", fake)
        block, phrase = asyncio.run(sr._htf_variants_section(dt.date(2026, 12, 20)))
        lines = block.splitlines()
        assert "3 recorded flags" in lines[0] and "HTF" in lines[0] and lines[1] == "```" and lines[-2] == "```"
        assert len(lines) == 1 + 1 + 1 + len(sc.REGISTRY) + 1 + 1 and "|" not in block
        table = lines[2:-2]
        assert [ln.split()[0] for ln in table[1:]] == [v.key for v in sc.REGISTRY]
        assert table[0].split() == ["variant", "n", "R/tr", "%/tr", "totR"]
        assert max(len(ln) for ln in table) <= 46                       # fits a phone's monospace line
        assert phrase == f"HTF buy-point variants: {len(sc.REGISTRY)} combinations on 3 recorded flags"
        assert len(seen) == 1
        # a flag first seen part-way is left out of every row and SAID
        rows.append(dict(rows[0], ticker="LATE", truncated=True))
        block, phrase = asyncio.run(sr._htf_variants_section(dt.date(2026, 12, 20)))
        assert "3 recorded flags" in block.splitlines()[0] and "1 more first seen part-way, not scored" in block
        assert phrase == (f"HTF buy-point variants: {len(sc.REGISTRY)} combinations on 3 recorded flags "
                          "(1 more first seen part-way, not scored)")

    def test_no_recorded_flag_prints_no_block_and_a_failed_read_says_so(self, monkeypatch):
        from agents.market_intelligence import system_review as sr

        async def empty(start, end):
            return []

        async def boom(start, end):
            raise RuntimeError("db down")
        monkeypatch.setattr(db, "hvp_get_first_dates", empty)
        assert asyncio.run(sr._htf_variants_section(dt.date(2026, 12, 20))) == \
            ("", "HTF buy-point variants: no recorded flag yet")
        monkeypatch.setattr(db, "hvp_get_first_dates", boom)
        block, phrase = asyncio.run(sr._htf_variants_section(dt.date(2026, 12, 20)))
        assert block == "" and phrase.startswith("HTF buy-point variants: unavailable: ")
        # the deploy night's state: every flag already under way is marked part-way, so there is no whole flag yet
        rows = [dict(r, truncated=True) for r in self._rows()]

        async def nights(start, end):
            return sorted({r["first_scan_date"] for r in rows})

        async def paths(start, end):
            return [r for r in rows if r["first_scan_date"] == start]
        monkeypatch.setattr(db, "hvp_get_first_dates", nights)
        monkeypatch.setattr(db, "hvp_get_paths", paths)
        assert asyncio.run(sr._htf_variants_section(dt.date(2026, 12, 20))) == \
            ("", "HTF buy-point variants: no whole flag yet (3 first seen part-way, not scored)")

    def test_the_section_is_fold_only_and_never_an_ask(self, monkeypatch):
        """The whole review assembled: the block lands in the fold, its phrase on the checked line, and it raises
        nothing in the head's action lists."""
        from unittest.mock import AsyncMock
        from agents.market_intelligence import system_review as sr
        from tests.test_weekly_review_report_layout import _assemble
        monkeypatch.setattr(sr, "_htf_variants_section", AsyncMock(
            return_value=("HV-BLOCK a_live 4 -0.17", "HTF buy-point variants: 14 combinations on 3 recorded flags")))
        base_head, _f, base_meta = _assemble(monkeypatch)
        assert "HV-BLOCK" in _f and "HV-BLOCK" not in base_head
        assert "HTF buy-point variants: 14 combinations on 3 recorded flags" in base_head
        monkeypatch.setattr(sr, "_htf_variants_section", AsyncMock(return_value=("", "HTF buy-point variants: no recorded flag yet")))
        head2, fold2, meta2 = _assemble(monkeypatch)
        assert (meta2["needs_you"], meta2["needs_me"]) == (base_meta["needs_you"], base_meta["needs_me"])
        assert "HV-BLOCK" not in fold2 and "HTF buy-point variants: no recorded flag yet" in head2
        monkeypatch.setattr(sr, "_htf_variants_section", AsyncMock(side_effect=RuntimeError("boom")))
        head3, _fold3, _m3 = _assemble(monkeypatch)                # a crash costs its own lines, never the review
        assert head3 and "HTF buy-point variants" not in head3
