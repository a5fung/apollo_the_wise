"""Weekly-leader discovery SEEDS (operator ruling 2026-12-03, PQC flagged; toggle `theme_weekly_seeds`).

WHY: on 12-02 the dashboard already showed SEALSQ (LAES) as the #1 one-week mover while the theme
engine could not see it (the $5 scoring floor, and discovery reads the long-window score). The ruling:
feed the unthemed weekly leaders into DISCOVERY as extra candidates, stocks under $5 allowed, behind
the existing 2-day / 3-name guard. NOT in scope and pinned untouched: the $5 scoring floor
(`rs_engine.MIN_PRICE`), the sub-theme split toggle, `theme_ecosystems.yaml`.

What is pinned here, one block each:
  1. the producer is the export's 1-week leg (SQL parity), a derived RS pool carrying its written
     universe exception, and its argument order;
  2. the PURE admission rule (2-session guard, covered/banned/pooled out, no strength-score argument);
  3. the 3-name guard, and the sub-$5 scenario: nothing day 1, a 3-name group day 2;
  4. the prompt renders an unscored seed as "unscored", never "RS 0"; OFF adds nothing at all;
  5. `_score_new_theme` leaves an unscored member out of the strength mean;
  6. engine wiring: seeds reach DISCOVERY only (never the assignment pool), the co-movement universe
     holds them, OFF is the pre-seed run;
  7. THE LINE: a sub-$5 name cannot become an EP candidate (floor skips before every candidate list).
"""
from __future__ import annotations

import ast
import asyncio
import datetime as _dt
import inspect
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agents.market_intelligence import db as dbmod
from agents.market_intelligence import theme_engine as te
from tests.test_theme_birth_gate import _drive_engine, _MON

REPO = Path(__file__).resolve().parent.parent


def _row(tk, rank, close=3.0, ret=40.0, sector="Technology"):
    return {"ticker": tk, "rank": rank, "close": close, "ret_1w": ret,
            "dollar_volume": 8_000_000.0, "sector": sector, "name": tk, "as_of": _MON}


# ═══ 1. the producer ══════════════════════════════════════════════════════════════════════════

def _norm(sql: str) -> str:
    return " ".join(sql.split())


def test_the_pool_sql_carries_every_number_the_export_carries():
    """PARITY. The pool is the export's 1-week leg; both files must hold the same universe, liquidity
    and deal-pin numbers, so one cannot move alone. MUTATION: change 5000000 / 15 / 1.00 / 0.02 / 180
    / 'ADRC' in db._WEEKLY_LEADERS_SQL or the .sql alone and this reddens."""
    export = _norm((REPO / "scripts" / "export_rs_leaders_snapshot.sql").read_text())
    pool = _norm(dbmod._WEEKLY_LEADERS_SQL)
    for token in (
        "t.security_type IN ('CS', 'ADRC')",      # universe: common stock + ADR
        "d.close >= 1.00",                        # price floor, the dashboard's $1
        "p.n_dv >= 15",                           # liquid on >= 15 of the 20 sessions
        "p.dv20 >= 5000000",                      # median dollar volume floor
        "percentile_cont(0.5) WITHIN GROUP (ORDER BY d.close * d.volume)",   # median, not mean
        "HAVING count(*) >= 3000",                # a session = 3,000 CS/ADRC rows
        "rn <= 4",                                # deal pin: last 4 sessions ...
        "< 0.02",                                 # ... inside 2% of the close
        "pct >= 15",                              # announcement: up >= 15% ...
        "rvol >= 10",                             # ... on >= 10x its own average volume
        "k.as_of - 180",                          # within 180 calendar days
        "ROWS BETWEEN 21 PRECEDING AND 1 PRECEDING",
        "(l.c0 / l.c5) DESC, l.ticker",           # ranked by the 5-session return, ties by ticker
    ):
        assert token in pool, f"pool SQL lost {token!r}"
    # The export's own copies of the same numbers (the 1w leg ranks l.c0 / v.base).
    for token in ("d.close >= 1.00", "p.n_dv >= 15", "p.dv20 >= 5000000", "rn <= 4", "< 0.02",
                  "pct >= 15", "rvol >= 10", "- 180", "ROWS BETWEEN 21 PRECEDING AND 1 PRECEDING",
                  "('1w', 5, l.c5)"):
        assert token in export, f"export SQL lost {token!r} — update the pool in step"
    # The 5-session offset is the same number on both sides.
    assert "w.ridx = 5" in pool and "w.idx = 5" in export
    # 20-session liquidity window: idx 0..19 in the export, ridx 0..19 here.
    assert "w.ridx <= 19" in pool and "w.idx <= 19" in export


def test_the_pool_is_a_derived_rs_pool_with_its_written_universe_exception():
    """`get_rs_` + `limit` makes tests/test_deal_pinned_not_a_coverage_gap.py derive it as a pool: it
    must be able to drop deal-pinned names (default off) and say in writing why it reads a wider
    universe than the scored one."""
    params = inspect.signature(dbmod.get_rs_weekly_leaders).parameters
    assert params["limit"].default == 50
    assert params["include_deal_pinned"].default is False
    assert params["sessions_back"].default == 0
    assert "conn" not in params and "tickers" not in params
    assert "UNIVERSE-EXCEPTION:" in (dbmod.get_rs_weekly_leaders.__doc__ or "")


@pytest.mark.asyncio
async def test_the_pool_binds_asof_sessions_back_limit_and_pin_flag_in_order(monkeypatch):
    seen = {}

    class _Conn:
        async def fetch(self, sql, *args):
            seen["sql"], seen["args"] = sql, args
            return [{"rank": 1, "ticker": "LAES", "name": "SEALSQ", "close": 3.01, "ret_1w": 209.0,
                     "dollar_volume": 6_100_000.0, "sector": None, "as_of": _MON}]

    class _Ctx:
        async def __aenter__(self): return _Conn()
        async def __aexit__(self, *a): return False

    monkeypatch.setattr(dbmod, "get_pool", AsyncMock(return_value=SimpleNamespace(acquire=lambda: _Ctx())))
    rows = await dbmod.get_rs_weekly_leaders("2026-12-02", limit=7, include_deal_pinned=True, sessions_back=1)
    assert seen["sql"] is dbmod._WEEKLY_LEADERS_SQL
    assert seen["args"] == (_dt.date(2026, 12, 2), 1, 7, True)
    assert rows[0]["ticker"] == "LAES" and rows[0]["close"] == 3.01
    with pytest.raises(ValueError):
        await dbmod.get_rs_weekly_leaders("2026-12-02", sessions_back=-1)


@pytest.mark.asyncio
async def test_the_seed_toggle_is_fail_closed(monkeypatch):
    """Missing row, an 'off' row and a read error all read OFF; only an 'on' row turns it on."""
    for row, want in ((None, False), ({"state": "off"}, False), ({"state": "on"}, True)):
        monkeypatch.setattr(dbmod, "get_safeguard_state", AsyncMock(return_value=row))
        assert await dbmod.get_theme_weekly_seeds_enabled() is want
    monkeypatch.setattr(dbmod, "get_safeguard_state", AsyncMock(side_effect=RuntimeError("db down")))
    assert await dbmod.get_theme_weekly_seeds_enabled() is False


# ═══ 2. the pure admission rule ═══════════════════════════════════════════════════════════════

def _adm(tonight, previous, covered=(), revalidated=(), banned=(), pooled=()):
    return te._weekly_seed_admissions(tonight, previous, set(covered), set(revalidated),
                                      set(banned), set(pooled))


def test_a_name_on_one_session_only_is_out():
    assert _adm([_row("LAES", 1)], []) == []
    assert _adm([_row("LAES", 1)], [_row("QNT", 3)]) == []


def test_a_name_on_two_sessions_running_is_in_sorted_by_rank():
    tonight = [_row("QNT", 9, 44.0), _row("LAES", 1), _row("XNDU", 5, 2.56)]
    previous = [_row("XNDU", 40, 2.56), _row("LAES", 2), _row("QNT", 30, 39.0)]
    assert [r["ticker"] for r in _adm(tonight, previous)] == ["LAES", "XNDU", "QNT"]


def test_covered_names_are_out_whatever_their_stage():
    """`covered` is every theme's tickers incl. Fading — the same set discovery's own pools use."""
    t = [_row("LAES", 1), _row("QNT", 2)]
    assert [r["ticker"] for r in _adm(t, t, covered={"QNT"})] == ["LAES"]


def test_validation_removed_banned_and_already_pooled_names_are_out_and_never_duplicated():
    t = [_row("A", 1), _row("B", 2), _row("C", 3), _row("D", 4), _row("D", 5)]
    out = _adm(t, t, revalidated={"A"}, banned={"B"}, pooled={"C"})
    assert [r["ticker"] for r in out] == ["D"]          # the repeated D row is admitted once


def test_the_admission_rule_takes_no_strength_score():
    """A score gate would reopen the blind spot (QNT scored 2-24 the week it led; under $5 is never
    scored). MUTATION: add an rs/score parameter and this reddens."""
    params = list(inspect.signature(te._weekly_seed_admissions).parameters)
    assert params == ["tonight", "previous", "covered", "revalidated_out", "globally_banned",
                      "already_pooled"]
    assert not [p for p in params if "rs" in p.split("_") or "score" in p]


# ═══ 3. the 3-name guard; the sub-$5 scenario ═════════════════════════════════════════════════

def test_a_sub_5_seed_reaches_a_three_name_group_after_two_days():
    """The 12-02 shape: LAES ($3.01) and XNDU ($2.56) are under the $5 scoring floor. Day 1 they lead
    the weekly list; the guard admits nothing. Day 2 they are still there: admitted, and a proposed
    3-name group {LAES, XNDU, QNT} is KEPT; the same group cut to 2 by the birth strips is DROPPED."""
    day1 = [_row("LAES", 2, 1.74), _row("XNDU", 40, 2.56), _row("QNT", 27, 37.0)]
    day2 = [_row("LAES", 1, 3.01), _row("XNDU", 23, 2.56), _row("QNT", 12, 44.0)]
    assert _adm(day1, []) == []                                  # day 1: no previous session list
    seeds = _adm(day2, day1)                                     # day 2: both sessions hold all three
    assert {r["ticker"] for r in seeds} == {"LAES", "XNDU", "QNT"}
    assert any(r["close"] < 5.0 for r in seeds)                  # sub-$5 names ARE admitted
    seed_tickers = {r["ticker"] for r in seeds}
    kept, dropped = te._drop_thin_seed_themes(
        [{"name": "Quantum Pure-Plays", "tickers": ["LAES", "XNDU", "QNT"]}], seed_tickers)
    assert [t["name"] for t in kept] == ["Quantum Pure-Plays"] and dropped == []
    kept, dropped = te._drop_thin_seed_themes(
        [{"name": "Quantum Pure-Plays", "tickers": ["LAES", "XNDU"]}], seed_tickers)
    assert kept == [] and [t["name"] for t in dropped] == ["Quantum Pure-Plays"]


def test_the_three_name_guard_touches_only_seed_holding_themes():
    """A 2-member theme with NO seed keeps today's rule (discovery's own floor of 2)."""
    kept, dropped = te._drop_thin_seed_themes(
        [{"name": "Plain Pair", "tickers": ["AAA", "BBB"]},
         {"name": "Seed Pair", "tickers": ["LAES", "BBB"]}], {"LAES"})
    assert [t["name"] for t in kept] == ["Plain Pair"]
    assert [t["name"] for t in dropped] == ["Seed Pair"]
    assert te.WEEKLY_SEED_MIN_MEMBERS == 3


# ═══ 4. the prompt ════════════════════════════════════════════════════════════════════════════

def _prompt_text(content):
    return content if isinstance(content, str) else "".join(b.get("text", "") for b in content)


class _Block:
    def __init__(self, type, name=None, input=None, id="b1"):
        self.type, self.name, self.input, self.id = type, name, input or {}, id


def _client(themes):
    calls = []

    async def _create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(content=[_Block("tool_use", "report_themes", {"themes": themes})])

    return SimpleNamespace(messages=SimpleNamespace(create=_create)), calls


def _desc(monkeypatch, *tickers):
    from agents.market_intelligence import universe
    for tk in tickers:
        monkeypatch.setitem(universe.TICKER_DESC, tk, f"{tk} quantum security company")


def test_an_unscored_seed_prints_as_unscored_never_rs_0(monkeypatch):
    _desc(monkeypatch, "LAES", "QNT", "UMAC")
    client, calls = _client([])
    monkeypatch.setattr(te, "_get_anthropic_client", lambda: client)
    seeds = [te._weekly_seed_stock(_row("LAES", 1, 3.01, 209.0), None),
             te._weekly_seed_stock(_row("QNT", 12, 44.0, 45.0), {"rs_composite": 24.0})]
    uncovered = [{"ticker": "UMAC", "rs_composite": 99, "sector": "Industrials"}]
    asyncio.run(te._discover_new_themes(uncovered, [], {s["ticker"]: s for s in seeds + uncovered},
                                        weekly_seeds=seeds))
    text = _prompt_text(calls[0]["messages"][0]["content"])
    laes = next(l for l in text.splitlines() if l.startswith("- LAES"))
    qnt = next(l for l in text.splitlines() if l.startswith("- QNT"))
    assert "strength: unscored" in laes and "RS 0" not in laes and "close $3.01" in laes
    assert "strength: RS 24" in qnt
    assert "WEEKLY LEADERS NOT IN ANY ACTIVE THEME" in text
    assert f"at least {te.WEEKLY_SEED_MIN_MEMBERS} stocks" in text


def test_toggle_off_adds_nothing_to_the_prompt_or_the_batches(monkeypatch):
    """OFF = `weekly_seeds=None`: no block, no rule, no pool key, no batch key."""
    _desc(monkeypatch, "UMAC", "RCAT")
    client, calls = _client([])
    monkeypatch.setattr(te, "_get_anthropic_client", lambda: client)
    unc = [{"ticker": "UMAC", "rs_composite": 99, "sector": "Industrials"},
           {"ticker": "RCAT", "rs_composite": 95, "sector": "Industrials"}]
    asyncio.run(te._discover_new_themes(unc, [], {s["ticker"]: s for s in unc}))
    text = _prompt_text(calls[0]["messages"][0]["content"])
    assert "WEEKLY" not in text and "weekly" not in text.lower()
    batches = te._partition_discovery_pools({"uncovered": unc, "velocity": [], "turner": [], "elite": []},
                                            [], 22)
    assert all(set(b) == {"uncovered", "velocity", "turner", "elite", "clusters"} for b in batches)


def test_seed_pool_survives_batching_in_exactly_one_batch():
    unc = [{"ticker": f"U{i:02d}", "sector": "Tech"} for i in range(30)]
    seeds = [{"ticker": f"S{i:02d}", "sector": "Tech", "weekly_seed": True} for i in range(10)]
    batches = te._partition_discovery_pools(
        {"uncovered": unc, "velocity": [], "turner": [], "elite": [], "weekly_seeds": seeds}, [], 22)
    got = [s["ticker"] for b in batches for s in b["weekly_seeds"]]
    assert sorted(got) == sorted(s["ticker"] for s in seeds)
    assert sum(len(b["uncovered"]) for b in batches) == 30


def test_the_seeded_batches_are_recorded_in_pools_shown(monkeypatch):
    _desc(monkeypatch, "LAES", "QNT")
    client, _calls = _client([])
    monkeypatch.setattr(te, "_get_anthropic_client", lambda: client)
    rec = AsyncMock()
    monkeypatch.setattr(te, "_log_discovery_shown_and_declined", rec)
    seeds = [te._weekly_seed_stock(_row("LAES", 1), None), te._weekly_seed_stock(_row("QNT", 2), None)]
    asyncio.run(te._discover_new_themes([], [], {s["ticker"]: s for s in seeds}, weekly_seeds=seeds))
    assert set(rec.await_args.args[0]) >= {"uncovered", "weekly_seeds"}
    assert [s["ticker"] for s in rec.await_args.args[0]["weekly_seeds"]] == ["LAES", "QNT"]


# ═══ 5. the strength average ══════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_an_unscored_member_is_left_out_of_the_strength_average(monkeypatch):
    monkeypatch.setattr(te, "_news_check", AsyncMock(return_value=(30, "desc", False)))
    monkeypatch.setattr(te, "get_ticker_breadth_above_sma20", AsyncMock(return_value=0.5))
    sbt = {"AAA": {"ticker": "AAA", "rs_composite": 80.0},
           "BBB": {"ticker": "BBB", "rs_composite": 60.0},
           "CCC": {"ticker": "CCC", "rs_composite": 70.0},
           "LAES": te._weekly_seed_stock(_row("LAES", 1), None)}
    with_seed = await te._score_new_theme({"name": "T", "tickers": ["AAA", "BBB", "CCC", "LAES"]}, sbt, _MON)
    without = await te._score_new_theme({"name": "T", "tickers": ["AAA", "BBB", "CCC"]}, sbt, _MON)
    from agents.market_intelligence.constants import trimmed_mean
    assert with_seed["rs_avg"] == without["rs_avg"] == round(trimmed_mean([80.0, 60.0, 70.0]), 1)  # not dragged toward 0
    only_seeds = await te._score_new_theme({"name": "T", "tickers": ["LAES"]}, sbt, _MON)
    assert only_seeds["rs_avg"] == 0 and only_seeds["tickers"] == ["LAES"]    # no crash, no scored member


def test_a_seed_with_no_score_row_carries_no_rs_key():
    s = te._weekly_seed_stock(_row("LAES", 1), None)
    assert "rs_composite" not in s and s["weekly_seed"] is True
    assert te._weekly_seed_stock(_row("QNT", 2), {"rs_composite": 24.0})["rs_composite"] == 24.0
    assert "rs_composite" not in te._weekly_seed_stock(_row("X", 3), {"rs_composite": None})


# ═══ 6. engine wiring ═════════════════════════════════════════════════════════════════════════

def _wire_seeds(monkeypatch, *, on, tonight, previous, scores=None):
    monkeypatch.setattr(te, "get_theme_weekly_seeds_enabled", AsyncMock(return_value=on))

    async def _weekly(as_of, limit=50, include_deal_pinned=False, sessions_back=0):
        return list(previous if sessions_back else tonight)
    weekly = AsyncMock(side_effect=_weekly)
    monkeypatch.setattr(te, "get_rs_weekly_leaders", weekly)
    monkeypatch.setattr(dbmod, "get_rs_for_tickers", AsyncMock(return_value=scores or {}))
    monkeypatch.setattr(te, "_get_sector", AsyncMock(return_value="Technology"))
    return weekly


@pytest.mark.asyncio
async def test_engine_off_never_reads_the_weekly_list_and_passes_none(monkeypatch):
    saved, discover, _a, audits = _drive_engine(
        monkeypatch, mode="off", discovered=[{"name": "Plain", "tickers": ["L00", "L01"], "thesis": "t"}])
    weekly = _wire_seeds(monkeypatch, on=False, tonight=[_row("LAES", 1)], previous=[_row("LAES", 1)])
    await te.run_theme_engine(trade_date=_MON)
    weekly.assert_not_awaited()
    assert discover.await_args.kwargs["weekly_seeds"] is None
    assert "Plain" in [t["name"] for t in saved]
    assert not [c for c in audits.await_args_list if c.args and str(c.args[0]).startswith("theme_weekly_seeds")]


@pytest.mark.asyncio
async def test_engine_on_seeds_reach_discovery_only_and_a_three_name_seed_theme_is_born(monkeypatch):
    names = [_row("LAES", 1, 3.01), _row("XNDU", 5, 2.56), _row("QNT", 9, 44.0)]
    saved, discover, _a, audits = _drive_engine(
        monkeypatch, mode="off",
        discovered=[{"name": "Quantum Pure-Plays", "tickers": ["LAES", "XNDU", "QNT"], "thesis": "t"}])
    assign = te._assign_uncovered_to_themes
    weekly = _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)
    monkeypatch.setattr(te, "_ensure_descriptions", AsyncMock())
    await te.run_theme_engine(trade_date=_MON)
    assert weekly.await_count == 2                       # tonight and the session before
    assert {c.kwargs.get("sessions_back", 0) for c in weekly.await_args_list} == {0, 1}
    seeds = discover.await_args.kwargs["weekly_seeds"]
    assert [s["ticker"] for s in seeds] == ["LAES", "XNDU", "QNT"]
    assert all("rs_composite" not in s for s in seeds)    # no score rows -> unscored, not RS 0
    # DISCOVERY ONLY: the assignment pool (first positional arg) holds no seed.
    pool = assign.await_args.args[0]
    assert not {s["ticker"] for s in pool} & {"LAES", "XNDU", "QNT"}
    assert "Quantum Pure-Plays" in [t["name"] for t in saved]       # 3 members: kept
    rows = [c for c in audits.await_args_list if c.args and c.args[0] == "theme_weekly_seeds_admitted"]
    assert len(rows) == 1 and "3 admitted (2 under $5, 3 unscored)" in rows[0].kwargs["summary"]
    # The row names the sessions the two lists are (a late close load must be visible).
    assert '"as_of_tonight": "2026-07-27"' in rows[0].kwargs["detail"]


@pytest.mark.asyncio
async def test_engine_on_a_two_name_seed_theme_is_dropped_before_it_is_scored(monkeypatch):
    names = [_row("LAES", 1, 3.01), _row("XNDU", 5, 2.56)]
    saved, discover, _a, audits = _drive_engine(
        monkeypatch, mode="off",
        discovered=[{"name": "Quantum Pair", "tickers": ["LAES", "XNDU"], "thesis": "t"},
                    {"name": "Plain Pair", "tickers": ["L00", "L01"], "thesis": "t"}])
    _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)
    await te.run_theme_engine(trade_date=_MON)
    born = [t["name"] for t in saved]
    assert "Quantum Pair" not in born and "Plain Pair" in born
    assert [c for c in audits.await_args_list if c.args and c.args[0] == "theme_weekly_seeds_dropped_thin"]


@pytest.mark.asyncio
async def test_engine_on_a_seed_read_failure_costs_the_night_its_seeds_not_the_run(monkeypatch):
    saved, discover, _a, audits = _drive_engine(
        monkeypatch, mode="off", discovered=[{"name": "Plain", "tickers": ["L00", "L01"], "thesis": "t"}])
    _wire_seeds(monkeypatch, on=True, tonight=[], previous=[])
    monkeypatch.setattr(te, "get_rs_weekly_leaders", AsyncMock(side_effect=RuntimeError("db down")))
    await te.run_theme_engine(trade_date=_MON)
    assert "Plain" in [t["name"] for t in saved]
    assert discover.await_args.kwargs["weekly_seeds"] == []
    assert [c for c in audits.await_args_list if c.args and c.args[0] == "theme_weekly_seeds_error"]


@pytest.mark.asyncio
async def test_engine_on_a_member_cut_by_birth_validation_re_triggers_the_three_name_guard(monkeypatch):
    """Birth validation (#266) and the commodity strip run AFTER discovery and can each cut a member:
    a 3-name seed theme that falls to 2 there must not reach persistence. MUTATION: delete the second
    `_apply_weekly_seed_guard` call (after `_strip_commodity_contradictions`) and this reddens."""
    names = [_row("LAES", 1, 3.01), _row("XNDU", 5, 2.56), _row("QNT", 9, 44.0)]
    saved, discover, _a, audits = _drive_engine(
        monkeypatch, mode="off",
        discovered=[{"name": "Quantum Pure-Plays", "tickers": ["LAES", "XNDU", "QNT"], "thesis": "t"}])
    _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)

    async def _validate(new_themes, changelog, protected):
        for nt in new_themes:
            nt["tickers"] = [t for t in nt["tickers"] if t != "XNDU"]      # the validator cuts one
        return new_themes
    monkeypatch.setattr(te, "_validate_new_themes_at_birth", _validate)
    await te.run_theme_engine(trade_date=_MON)
    assert "Quantum Pure-Plays" not in [t["name"] for t in saved]
    thin = [c for c in audits.await_args_list if c.args and c.args[0] == "theme_weekly_seeds_dropped_thin"]
    assert thin and "after birth strips" in thin[-1].kwargs["summary"]


@pytest.mark.asyncio
async def test_engine_on_the_real_per_stock_cap_cutting_a_seed_theme_to_two_re_triggers_the_guard(monkeypatch):
    """Review fix 2026-12-03: the per-stock cap (MAX_THEMES_PER_STOCK = 2) runs AFTER the second guard
    and strips EX1 from the two lowest-scored themes holding it; the seed theme {LAES, XNDU, EX1}
    falls to the seed PAIR {LAES, XNDU}, which PRUNE_MIN_TICKERS (2) keeps. The REAL cap runs here
    (the harness stubs it as identity). The seed-free pair the same cap leaves ("Beta") is kept —
    today's rule. MUTATION: delete the third `_apply_weekly_seed_guard` call and this reddens."""
    real_cap = te._enforce_max_themes_per_stock
    names = [_row("LAES", 1, 3.01), _row("XNDU", 5, 2.56)]
    saved, _d, _a, audits = _drive_engine(
        monkeypatch, mode="off",
        discovered=[{"name": "Alpha", "tickers": ["EX1", "L00", "L01"], "thesis": "t"},
                    {"name": "Beta", "tickers": ["EX1", "L02", "L03"], "thesis": "t"},
                    {"name": "Quantum Trio", "tickers": ["LAES", "XNDU", "EX1"], "thesis": "t"}])
    monkeypatch.setattr(te, "_enforce_max_themes_per_stock", real_cap)
    _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)
    await te.run_theme_engine(trade_date=_MON)
    born = {t["name"]: t["tickers"] for t in saved}
    assert "Quantum Trio" not in born
    assert born.get("Beta") == ["L02", "L03"]            # the cap really ran; a seed-free pair stays
    thin = [c for c in audits.await_args_list if c.args and c.args[0] == "theme_weekly_seeds_dropped_thin"]
    assert thin and "after merges and caps" in thin[-1].kwargs["summary"]


@pytest.mark.asyncio
async def test_a_seed_pair_left_by_the_cap_is_dropped_before_the_fold_can_move_it_into_a_live_home(monkeypatch):
    """The #655 fold takes 2-3-member themes (newborns too) and moves their members into a live home.
    A seed pair the cap left must be gone BEFORE the fold runs, or its sub-$5 seeds land in a live
    theme. MUTATION: move the third guard below the fold and this reddens."""
    real_cap = te._enforce_max_themes_per_stock
    names = [_row("LAES", 1, 3.01), _row("XNDU", 5, 2.56)]
    saved, _d, _a, _au = _drive_engine(
        monkeypatch, mode="off",
        discovered=[{"name": "Alpha", "tickers": ["EX1", "L00", "L01"], "thesis": "t"},
                    {"name": "Beta", "tickers": ["EX1", "L02", "L03"], "thesis": "t"},
                    {"name": "Quantum Trio", "tickers": ["LAES", "XNDU", "EX1"], "thesis": "t"}])
    monkeypatch.setattr(te, "_enforce_max_themes_per_stock", real_cap)
    _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)
    seen_by_fold: list = []

    async def _fold(themes, *a, **k):        # folds any seed-holding 2-member newborn into the live theme
        seen_by_fold.extend(t["name"] for t in themes)
        out = []
        for t in themes:
            if t["name"] == "Quantum Trio" and len(t["tickers"]) == 2:
                live = next(x for x in themes if x["name"] == "Existing Live Theme")
                live["tickers"] = live["tickers"] + t["tickers"]
                continue
            out.append(t)
        return out
    monkeypatch.setattr(te, "_fold_small_failing_themes", AsyncMock(side_effect=_fold))
    await te.run_theme_engine(trade_date=_MON)
    assert "Quantum Trio" not in seen_by_fold
    live = {t["name"]: t["tickers"] for t in saved}["Existing Live Theme"]
    assert not {"LAES", "XNDU"} & set(live)


@pytest.mark.asyncio
async def test_engine_on_a_seed_with_no_sector_gets_one_from_the_lookup(monkeypatch):
    """Real sub-$5 rows mostly carry a NULL sector (the score table holds only the scored names):
    the `_fill_sector` branch (semaphore + `_get_sector`) must run, not raise into the fail-open and
    cost the night every seed."""
    names = [_row("LAES", 1, 3.01, sector=None), _row("XNDU", 5, 2.56, sector=None)]
    _s, discover, _a, audits = _drive_engine(monkeypatch, mode="off", discovered=[])
    _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)
    await te.run_theme_engine(trade_date=_MON)
    seeds = discover.await_args.kwargs["weekly_seeds"]
    assert [s["sector"] for s in seeds] == ["Technology", "Technology"]
    assert te._get_sector.await_count == 2
    assert not [c for c in audits.await_args_list if c.args and c.args[0] == "theme_weekly_seeds_error"]


@pytest.mark.asyncio
async def test_the_last_guard_never_drops_a_theme_that_was_on_the_board_before_discovery(monkeypatch):
    """The third guard is for tonight's NEWBORNS only: a live theme that a merge left holding a seed
    under 3 members is not dropped by it (dropping a live theme would retire it). MUTATION: run the
    guard over the whole board and this reddens."""
    names = [_row("LAES", 1, 3.01), _row("XNDU", 5, 2.56)]
    saved, _d, _a, _au = _drive_engine(
        monkeypatch, mode="off",
        discovered=[{"name": "Quantum Trio", "tickers": ["LAES", "XNDU", "L00"], "thesis": "t"}])
    _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)

    async def _absorb(themes, *a, **k):     # a merge folds the newborn into the live theme, which
        out = [t for t in themes if t["name"] != "Quantum Trio"]   # is then left at 2 members
        for t in out:
            if t["name"] == "Existing Live Theme":
                t["tickers"] = ["EX1", "LAES"]
        return out
    monkeypatch.setattr(te, "_merge_overlapping_themes", AsyncMock(side_effect=_absorb))
    await te.run_theme_engine(trade_date=_MON)
    assert {t["name"]: t["tickers"] for t in saved}.get("Existing Live Theme") == ["EX1", "LAES"]


def _wide_board(monkeypatch, *, assigned):
    """A board whose rank-46 leader (QNT, RS 75) clears the ASSIGNMENT pool's RS floor but is outside
    the top-40 discovery pool — the shape of a weekly leader that has started to score."""
    fillers = [{"ticker": f"F{i:02d}", "rs_composite": 99.0 - i * 0.1, "rs_rank": i + 1, "sector": "Tech"}
               for i in range(45)]
    qnt = {"ticker": "QNT", "rs_composite": 75.0, "rs_rank": 46, "sector": "Technology"}
    monkeypatch.setattr(te, "get_rs_leaders", AsyncMock(return_value=fillers + [qnt]))
    log = ([{"type": "ticker_assigned", "ticker": "QNT", "theme": "Existing Live Theme"}]
           if assigned else [])
    monkeypatch.setattr(te, "_assign_uncovered_to_themes", AsyncMock(return_value=([], log)))


@pytest.mark.asyncio
async def test_engine_on_a_scored_weekly_leader_in_the_assignment_pool_is_still_a_seed(monkeypatch):
    """The admission rule excludes only the three DISCOVERY pools. A weekly leader that clears the
    assignment pool's RS floor (QNT scored 93.7 on 12-03) must still be offered to discovery — until
    the assignment pass places it in an existing theme."""
    names = [_row("QNT", 9, 44.0), _row("LAES", 1, 3.01)]
    _s, discover, _a, _au = _drive_engine(monkeypatch, mode="off", discovered=[])
    _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)
    _wide_board(monkeypatch, assigned=False)
    await te.run_theme_engine(trade_date=_MON)
    assert {s["ticker"] for s in discover.await_args.kwargs["weekly_seeds"]} == {"QNT", "LAES"}
    # ... and its score is carried (it is not "unscored").
    qnt = next(s for s in discover.await_args.kwargs["weekly_seeds"] if s["ticker"] == "QNT")
    assert qnt.get("weekly_seed") is True


@pytest.mark.asyncio
async def test_engine_on_a_seed_the_assignment_pass_placed_is_no_longer_a_seed(monkeypatch):
    names = [_row("QNT", 9, 44.0), _row("LAES", 1, 3.01)]
    _s, discover, _a, _au = _drive_engine(monkeypatch, mode="off", discovered=[])
    _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)
    _wide_board(monkeypatch, assigned=True)
    await te.run_theme_engine(trade_date=_MON)
    assert [s["ticker"] for s in discover.await_args.kwargs["weekly_seeds"]] == ["LAES"]


@pytest.mark.asyncio
async def test_a_seed_is_never_carried_into_a_live_theme_by_the_birth_gate_join(monkeypatch):
    """THE LINE: the join-carry would put a (possibly sub-$5) seed into a live theme that may already
    pay. A suppressed newborn's novel members are carried; its SEEDS are not. MUTATION: drop
    `and tk not in _seed_set` from the `_novel` filter and this reddens."""
    from tests.test_theme_rehome_pass import _ctx, _tape
    from tests.test_theme_birth_gate import _EX_THEME
    names = [_row("LAES", 1, 3.01)]
    _drive_engine(monkeypatch, mode="dedup_only",
                  discovered=[{"name": "Newborn Hosts", "tickers": ["EX1", "EX2", "L00", "LAES"], "thesis": "t"}])
    _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)
    monkeypatch.setattr(te, "_read_assign_comove_toggle", AsyncMock(return_value=True))
    monkeypatch.setattr(te, "_load_comove_context", AsyncMock(return_value=_ctx(_tape())))
    monkeypatch.setattr(te, "_read_rehome_toggle", AsyncMock(return_value=True))
    monkeypatch.setattr(te, "_run_rehome_pass", AsyncMock(return_value={}))
    carry = AsyncMock(return_value={})
    monkeypatch.setattr(te, "_run_join_carry", carry)
    await te.run_theme_engine(trade_date=_MON)
    assert carry.await_count == 1
    assert carry.await_args.args[0] == {_EX_THEME["name"]: ["L00"]}      # LAES stays out


def test_the_comove_universe_holds_the_seeds_so_the_tape_can_price_them():
    seeds = [te._weekly_seed_stock(_row("LAES", 1), None)]
    base = te._comove_universe_for([], [], [], [], [], [])
    assert "LAES" not in base                                        # OFF universe unchanged
    assert "LAES" in te._comove_universe_for([], [], [], [], [], [], seeds)


# ═══ 7. THE LINE: a sub-$5 name never becomes an EP candidate ═════════════════════════════════

def test_a_sub_5_member_fails_the_ep_prior_close_floor_with_a_recorded_reason():
    """LAES closed $3.53 on 12-03. The EP scan's prior-close floor is $5 and this is the function
    its loop calls: the name is recorded as universe-floor-skipped, never admitted."""
    from agents.market_intelligence import ep_detector
    assert ep_detector.MIN_PREV_CLOSE == 5.0
    skip = ep_detector._universe_floor_skip("LAES", 3.53, 4_000_000, 4.50)
    assert skip is not None and skip["reject_stage"] == "universe_floor"
    assert ep_detector.FILTER_UNIVERSE_PREV_CLOSE_TOO_LOW in skip["filter_reason"]
    # A $5.01 name does not trip the price floor (it may still fail others).
    assert ep_detector._universe_floor_skip("OK", 5.01, 4_000_000, 6.0) is None


def test_the_floor_skips_the_name_before_any_ep_candidate_list_is_built():
    # source-pin-ok: the floor is an inline `continue` inside run_ep_scan's ~2000-line loop with no callable seam; an AST walk proves ORDER (skip first), which no behavioural call can reach
    """The floor is the first thing between a name and every EP candidate list. The listed set / baskets / paper lane / grade judge read membership, but a name the loop skips
    here is never a candidate, never graded, never alerted, never entered. MUTATION: move the
    floor below `candidates.append` (or drop its `continue`) and this reddens."""
    tree = ast.parse((REPO / "agents" / "market_intelligence" / "ep_detector.py").read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "run_ep_scan")
    guard = None
    appended = {}
    for node in ast.walk(fn):
        if (isinstance(node, ast.If) and "MIN_PREV_CLOSE" in ast.unparse(node.test)
                and "prev_close" in ast.unparse(node.test) and guard is None):
            guard = node
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "append" and isinstance(node.func.value, ast.Name)
                and node.func.value.id in ("candidates", "_rt_universe")):
            appended[node.func.value.id] = min(appended.get(node.func.value.id, node.lineno), node.lineno)
    assert guard is not None, "the MIN_PREV_CLOSE guard was not found in run_ep_scan"
    assert isinstance(guard.body[-1], ast.Continue), "the floor no longer skips the name"
    assert set(appended) == {"candidates", "_rt_universe"}
    assert guard.lineno < min(appended.values()), "a candidate list is built BEFORE the price floor"


# ── #793 F3 fix (2026-12-04): seeds spread across calls also meet in one extra call ─────────────

def _f3_pools(seeds=("LAES", "QNT", "XNDU"), seed_secs=("Basic Materials", "Industrials", "Utilities")):
    secs = ["Basic Materials", "Energy", "Healthcare", "Technology", "Utilities"]
    unc = [{"ticker": f"U{i:02d}", "sector": secs[i % len(secs)]} for i in range(40)]
    sd = [{"ticker": t, "sector": seed_secs[i % len(seed_secs)], "weekly_seed": True}
          for i, t in enumerate(seeds)]
    return {"uncovered": unc, "velocity": [], "turner": [], "elite": [], "weekly_seeds": sd}


def test_spread_seeds_get_one_extra_call_together_and_keep_their_sector_place():
    """The 12-04 dry-run PQC case: LAES / QNT / XNDU carry three sector labels, so the sector sort
    spreads them. Each keeps its place (seed + same-sector peers stay whole) AND all three meet."""
    pools = _f3_pools()
    batches = te._partition_discovery_pools(pools, [], te._DISCOVERY_LLM_BATCH_STOCKS)
    assert sum(1 for b in batches if b["weekly_seeds"]) > 1
    extra = te._seed_together_batches(batches, pools["weekly_seeds"], te._DISCOVERY_LLM_BATCH_STOCKS)
    assert len(extra) == 1
    assert [s["ticker"] for s in extra[0]["weekly_seeds"]] == ["LAES", "QNT", "XNDU"]
    assert set(extra[0]) == set(batches[0]) and not any(extra[0][k] for k in extra[0] if k != "weekly_seeds")


def test_no_extra_call_when_seeds_already_share_one_call():
    pools = _f3_pools(seed_secs=("Technology",))
    batches = te._partition_discovery_pools(pools, [], te._DISCOVERY_LLM_BATCH_STOCKS)
    assert sum(1 for b in batches if b["weekly_seeds"]) == 1
    assert te._seed_together_batches(batches, pools["weekly_seeds"], te._DISCOVERY_LLM_BATCH_STOCKS) == []


def test_extra_seed_calls_never_exceed_the_cap():
    cap = te._DISCOVERY_LLM_BATCH_STOCKS
    seeds = tuple(f"S{i:02d}" for i in range(cap + 5))
    pools = _f3_pools(seeds=seeds, seed_secs=("Technology", "Utilities"))
    batches = te._partition_discovery_pools(pools, [], cap)
    extra = te._seed_together_batches(batches, pools["weekly_seeds"], cap)
    assert [len(b["weekly_seeds"]) for b in extra] == [14, 13]  # 27 seeds -> even halves


def test_discovery_runs_the_extra_seed_call_and_off_runs_none(monkeypatch):
    seen = []

    async def _single(unc, existing, sbt, vel, tur, eli, **kw):
        seen.append([s["ticker"] for s in (kw.get("weekly_seeds") or [])])
        return []
    monkeypatch.setattr(te, "_discover_new_themes_single", _single)
    monkeypatch.setattr(te, "_log_discovery_shown_and_declined", AsyncMock())
    audit = AsyncMock()
    monkeypatch.setattr(te, "log_audit_event", audit)
    pools = _f3_pools()
    sbt = {s["ticker"]: s for k in pools for s in pools[k]}
    asyncio.run(te._discover_new_themes(pools["uncovered"], [], sbt, weekly_seeds=pools["weekly_seeds"]))
    assert ["LAES", "QNT", "XNDU"] in seen
    rows = [c for c in audit.await_args_list if c.args and c.args[0] == "theme_weekly_seeds_extra_call"]
    assert len(rows) == 1 and "3 seeds together" in rows[0].kwargs["summary"]
    n_on = len(seen)
    audit.reset_mock()
    seen.clear()
    asyncio.run(te._discover_new_themes(pools["uncovered"], [], sbt))
    assert len(seen) == n_on - 1 and all(x == [] for x in seen)
    assert not audit.await_args_list


def test_the_extra_call_prompt_really_shows_all_seeds_together(monkeypatch):
    """Through the real single-call renderer (fake client): the extra call is a real discovery call
    whose prompt lists LAES, QNT and XNDU in the weekly-leaders block — not an early return."""
    pools = _f3_pools()
    _desc(monkeypatch, *[s["ticker"] for k in pools for s in pools[k]])
    client, calls = _client([])
    monkeypatch.setattr(te, "_get_anthropic_client", lambda: client)
    monkeypatch.setattr(te, "_log_discovery_shown_and_declined", AsyncMock())
    monkeypatch.setattr(te, "log_audit_event", AsyncMock())
    sbt = {s["ticker"]: s for k in pools for s in pools[k]}
    asyncio.run(te._discover_new_themes(pools["uncovered"], [], sbt, weekly_seeds=pools["weekly_seeds"]))
    texts = [_prompt_text(c["messages"][0]["content"]) for c in calls]
    together = [t for t in texts if all(f"- {tk} (" in t for tk in ("LAES", "QNT", "XNDU"))]
    assert together and "WEEKLY LEADERS NOT IN ANY ACTIVE THEME" in together[0]


def test_an_extra_call_theme_repeating_a_regular_group_is_dropped():
    regular = [{"name": "Protein Degraders", "tickers": ["KYMR", "LYCA", "KRSA"]}]
    extra = [{"name": "Degrader Biotech", "tickers": ["LYCA", "KRSA", "CBLL"]},
             {"name": "Quantum Security", "tickers": ["LAES", "QNT", "XNDU"]},
             {"name": "Protein Degraders", "tickers": ["LYCA", "KRSA", "NEW1"]},
             {"name": "Degrader Platform Wave", "tickers": ["LYCA", "KRSA", "N1", "N2"]}]
    kept, dropped = te._drop_redundant_seed_call_themes(extra, regular)
    assert [t["name"] for t in dropped] == ["Degrader Biotech"]
    assert [t["name"] for t in kept] == ["Quantum Security", "Protein Degraders", "Degrader Platform Wave"]
