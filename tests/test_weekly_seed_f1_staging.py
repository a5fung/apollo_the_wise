"""Weekly seeds F1(b) (operator ruling 2026-12-03 "Aligned, go"): a SEED-BORN theme's members on
tonight's weekly top 50 count as strong in the night-2+ rescore.

WHY: the replay (scripts/probes/_pqc_1203/replay_p1.md §3) showed a seed-born theme reads Nascent one
night and Fading from night 2 — the night-2 test counts only members scoring 50+ on the long-window
score, and a weekly mover off lows scores low (QNT 2-24) or is never scored (under $5).

Pinned here (SSoT docs/architecture/theme_engine.md 2026-12-03, weekly seeds F1(b), rules 1-6):
  * the realistic night-2 mix (one scored-low, NON-rising member + two unscored) survives with F1 and
    Fades without it — the prune hold is what makes that true;
  * an unscored strong member no longer KeyErrors the strength read; no scored strong member ->
    momentum 0 and rs_avg NULL;
  * a theme held ONLY by weekly strength is pinned at Nascent (cannot pay, cannot fade by score);
  * F1 changes nothing for a theme the unchanged test already covers, and nothing when not passed;
  * engine: weekly_strong reaches seed-born themes only, OFF reads nothing, newborns with seeds are
    marked; the marker survives the rescore, a rename and a same-night re-run in `_save_themes`.
"""
from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import AsyncMock

import pytest

from agents.market_intelligence import theme_engine as te
from tests.test_theme_birth_gate import _EX_THEME, _MON, _drive_engine
from tests.test_theme_rename_on_mass_flag import _SaveConn, _save_env, _theme_row
from tests.test_weekly_seed_pool import _row, _wire_seeds

TUESDAY = date(2026, 12, 8)   # not Mon/Wed/Fri: no membership re-validation
NAME = "Quantum Pure-Plays"
DESC = "Quantum computing pure-plays LAES, XNDU and QNT on a weekly breakout."


def _wire(monkeypatch, *, history_scores=(40.0,), rs_hist=None, breadth=0.9):
    events: list[tuple] = []

    async def fake_history(name, days=7, tickers=None):
        return [{"name": name, "score": s, "theme_date": TUESDAY - timedelta(days=i + 1)}
                for i, s in enumerate(history_scores)]

    async def fake_news(name, tickers=None):
        return 30, DESC, False

    async def fake_breadth(tickers, today):
        return breadth

    async def fake_rs_batch(tickers, today, days=3):
        return {t: list((rs_hist or {}).get(t, [])) for t in tickers if (rs_hist or {}).get(t)}

    async def fake_audit(event_type, summary="", detail=None, *a, **k):
        events.append((event_type, summary))

    monkeypatch.setattr(te, "_get_theme_history", fake_history)
    monkeypatch.setattr(te, "_news_check", fake_news)
    monkeypatch.setattr(te, "get_ticker_breadth_above_sma20", fake_breadth)
    monkeypatch.setattr(te, "get_recent_rs_batch", fake_rs_batch)
    monkeypatch.setattr(te, "_count_consecutive_fading", AsyncMock(return_value=0))
    monkeypatch.setattr(te, "log_audit_event", fake_audit)
    return events


def _theme(tickers, *, stage="Nascent", score=40.0, seed_born=True):
    return {"name": NAME, "tickers": list(tickers), "score": score, "stage": stage,
            "description": DESC, "pct_above_20sma": 0.9, "seed_born": seed_born}


# QNT scored 24 and FALLING (newest-first) -> the hard prune (< 25) takes it unless F1 holds it.
QNT_FALLING = {"QNT": [24.0, 30.0, 40.0, 45.0, 50.0]}
MIX = ["LAES", "XNDU", "QNT"]
MIX_STOCKS = {"QNT": {"ticker": "QNT", "rs_composite": 24.0}}   # LAES / XNDU: no score row at all


@pytest.mark.asyncio
async def test_the_realistic_night_two_mix_survives_with_f1_and_fades_without_it(monkeypatch):
    """MUTATION: drop the prune hold (`if tk in weekly_members: continue`) -> QNT is hard-pruned,
    the theme falls to 2 and Fades -> red."""
    _wire(monkeypatch, rs_hist=QNT_FALLING)
    with_f1, log = await te._rescore_existing_theme(
        _theme(MIX), dict(MIX_STOCKS), TUESDAY, protected=set(), weekly_strong={"LAES", "XNDU", "QNT"})
    assert with_f1 is not None and with_f1["stage"] == "Nascent"
    assert sorted(with_f1["tickers"]) == sorted(MIX)
    assert with_f1["rs_avg"] == 24.0                 # the one REAL score; unscored left out
    assert with_f1["seed_born"] is True               # marker carried on the normal branch
    held = [e for e in log if e["type"] == "ticker_prune_held_weekly"]
    assert [e["ticker"] for e in held] == ["QNT"]

    _wire(monkeypatch, rs_hist=QNT_FALLING)
    without, log0 = await te._rescore_existing_theme(
        _theme(MIX), dict(MIX_STOCKS), TUESDAY, protected=set())
    assert without["stage"] == "Fading" and "QNT" not in without["tickers"]
    assert without["seed_born"] is True               # marker carried on the Fading branch too
    assert [e for e in log0 if e["type"] == "ticker_pruned" and e["ticker"] == "QNT"]


@pytest.mark.asyncio
async def test_an_unscored_strong_member_is_no_keyerror_and_the_mean_reads_real_scores_only(monkeypatch):
    """The pre-F1 `stocks_by_ticker[t]["rs_composite"]` over strong members raised KeyError once an
    unscored member counted as strong. Two scored (60, 70) + one unscored weekly member."""
    _wire(monkeypatch)
    stocks = {"A": {"ticker": "A", "rs_composite": 60.0}, "B": {"ticker": "B", "rs_composite": 70.0}}
    res, _ = await te._rescore_existing_theme(
        _theme(["A", "B", "LAES"]), stocks, TUESDAY, protected=set(), weekly_strong={"LAES"})
    assert res["stage"] == "Nascent"
    assert res["rs_avg"] == 65.0
    assert res["score"] == round(min(65.0 / 100 * 50, 50) + 30, 1)


@pytest.mark.asyncio
async def test_no_scored_strong_member_scores_momentum_zero_like_night_one(monkeypatch):
    """rs_avg 0.0 — what `_score_new_theme` writes on night 1 for the same all-unscored theme. NULL
    is the weak-Fading branch's mark (`_count_consecutive_fading` / #655 rule B read it), so a held
    Nascent row must not carry it."""
    _wire(monkeypatch)
    res, _ = await te._rescore_existing_theme(
        _theme(["LAES", "XNDU", "INFQ"]), {}, TUESDAY, protected=set(),
        weekly_strong={"LAES", "XNDU", "INFQ"})
    assert res["stage"] == "Nascent"
    assert res["rs_avg"] == 0.0
    assert res["score"] == 30.0                       # momentum 0 + news 30


@pytest.mark.asyncio
async def test_a_theme_held_only_by_weekly_strength_never_reaches_a_paying_stage(monkeypatch):
    """History [30, 0] -> smoothed 15, tonight 30: delta +15 confirmed by yesterday (+15) -> the
    stage machine says Accelerating (a PAYING stage) on news alone. The pin holds Nascent.
    MUTATION: delete the pin -> Accelerating -> red."""
    _wire(monkeypatch, history_scores=(30.0, 0.0))
    res, _ = await te._rescore_existing_theme(
        _theme(["LAES", "XNDU", "INFQ"], score=30.0), {}, TUESDAY, protected=set(),
        weekly_strong={"LAES", "XNDU", "INFQ"})
    assert res["stage"] == "Nascent"
    _wire(monkeypatch, history_scores=(30.0, 0.0))
    stocks = {t: {"ticker": t, "rs_composite": 60.0} for t in ("A", "B", "C")}
    control, _ = await te._rescore_existing_theme(        # the same history with RS coverage: pays
        _theme(["A", "B", "C"], score=30.0), stocks, TUESDAY, protected=set())
    assert control["stage"] == "Accelerating"


@pytest.mark.asyncio
async def test_the_held_theme_still_fades_on_breadth_decay(monkeypatch):
    _wire(monkeypatch, breadth=0.1)
    th = _theme(["LAES", "XNDU", "INFQ"])
    th["pct_above_20sma"] = 0.2
    res, _ = await te._rescore_existing_theme(
        th, {}, TUESDAY, protected=set(), weekly_strong={"LAES", "XNDU", "INFQ"})
    assert res["stage"] == "Fading"


@pytest.mark.asyncio
async def test_f1_changes_nothing_for_a_theme_the_unchanged_test_already_covers(monkeypatch):
    """All three members score 50+: the weekly list must not move score, stage, rs_avg or members."""
    stocks = {t: {"ticker": t, "rs_composite": rs} for t, rs in (("A", 91.0), ("B", 72.0), ("C", 55.0))}
    _wire(monkeypatch)
    base, log_b = await te._rescore_existing_theme(_theme(["A", "B", "C"]), dict(stocks), TUESDAY, protected=set())
    _wire(monkeypatch)
    f1, log_f = await te._rescore_existing_theme(
        _theme(["A", "B", "C"]), dict(stocks), TUESDAY, protected=set(), weekly_strong={"A", "B", "C", "ZZZ"})
    assert {k: v for k, v in f1.items() if k != "tickers"} == {k: v for k, v in base.items() if k != "tickers"}
    assert sorted(f1["tickers"]) == sorted(base["tickers"]) and log_f == log_b


@pytest.mark.asyncio
async def test_without_weekly_strong_the_rescore_output_is_the_pre_f1_output(monkeypatch):
    """A non-seed theme (no marker) gets `weekly_strong=None`: no `seed_born` key, the Fading verdict
    for a sub-coverage theme, exactly the pre-F1 dict shape."""
    _wire(monkeypatch, rs_hist=QNT_FALLING)
    res, _ = await te._rescore_existing_theme(
        _theme(MIX, seed_born=False), dict(MIX_STOCKS), TUESDAY, protected=set())
    assert res["stage"] == "Fading" and "seed_born" not in res
    assert sorted(res) == sorted(["theme_date", "name", "stage", "score", "rs_avg", "description",
                                  "tickers", "pct_above_20sma", "parent_theme", "renamed_from"])


# ═══ engine wiring ════════════════════════════════════════════════════════════════════════════

def _capture_rescore(monkeypatch):
    calls: list[tuple[str, dict]] = []

    async def _rs(theme, *a, **k):
        calls.append((theme["name"], dict(k)))
        return dict(theme), []
    monkeypatch.setattr(te, "_rescore_existing_theme", AsyncMock(side_effect=_rs))
    return calls


@pytest.mark.asyncio
async def test_engine_on_passes_the_weekly_list_to_seed_born_themes_only(monkeypatch):
    seed_born = {"name": "Seed Born", "stage": "Nascent", "score": 40.0, "tickers": ["LAES", "XNDU", "QNT"],
                 "description": "d", "rs_avg": None, "seed_born": True}
    _drive_engine(monkeypatch, mode="off", discovered=[])
    monkeypatch.setattr(te, "get_active_themes", AsyncMock(return_value=[dict(_EX_THEME), seed_born]))
    calls = _capture_rescore(monkeypatch)
    names = [_row("LAES", 1), _row("XNDU", 2), _row("QNT", 3, 44.0)]
    weekly = _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)
    await te.run_theme_engine(trade_date=_MON)
    kw = dict(calls)
    assert kw["Seed Born"]["weekly_strong"] == {"LAES", "XNDU", "QNT"}
    assert "weekly_strong" not in kw["Existing Live Theme"]
    assert weekly.await_count == 2                     # tonight's list read ONCE, reused by the seed pool


@pytest.mark.asyncio
async def test_engine_off_reads_no_list_and_no_theme_gets_the_weekly_kwarg(monkeypatch):
    seed_born = {"name": "Seed Born", "stage": "Nascent", "score": 40.0, "tickers": ["LAES", "XNDU", "QNT"],
                 "description": "d", "rs_avg": None, "seed_born": True}
    _drive_engine(monkeypatch, mode="off", discovered=[])
    monkeypatch.setattr(te, "get_active_themes", AsyncMock(return_value=[dict(_EX_THEME), seed_born]))
    calls = _capture_rescore(monkeypatch)
    weekly = _wire_seeds(monkeypatch, on=False, tonight=[_row("LAES", 1)], previous=[_row("LAES", 1)])
    await te.run_theme_engine(trade_date=_MON)
    weekly.assert_not_awaited()
    assert all("weekly_strong" not in k for _n, k in calls)


@pytest.mark.asyncio
async def test_engine_on_a_failed_weekly_read_stages_seed_born_themes_pre_f1(monkeypatch):
    seed_born = {"name": "Seed Born", "stage": "Nascent", "score": 40.0, "tickers": ["LAES", "XNDU", "QNT"],
                 "description": "d", "rs_avg": None, "seed_born": True}
    _s, _d, _a, audits = _drive_engine(monkeypatch, mode="off", discovered=[])
    monkeypatch.setattr(te, "get_active_themes", AsyncMock(return_value=[seed_born]))
    calls = _capture_rescore(monkeypatch)
    _wire_seeds(monkeypatch, on=True, tonight=[], previous=[])
    monkeypatch.setattr(te, "get_rs_weekly_leaders", AsyncMock(side_effect=RuntimeError("db down")))
    await te.run_theme_engine(trade_date=_MON)
    assert "weekly_strong" not in dict(calls)["Seed Born"]
    assert [c for c in audits.await_args_list if c.args and c.args[0] == "theme_weekly_seeds_error"]


@pytest.mark.asyncio
async def test_engine_on_a_newborn_holding_seeds_is_marked_and_a_seed_free_newborn_is_not(monkeypatch):
    names = [_row("LAES", 1, 3.01), _row("XNDU", 5, 2.56), _row("QNT", 9, 44.0)]
    saved, _d, _a, _au = _drive_engine(
        monkeypatch, mode="off",
        discovered=[{"name": "Quantum Pure-Plays", "tickers": ["LAES", "XNDU", "QNT"], "thesis": "t"},
                    {"name": "Plain", "tickers": ["L00", "L01"], "thesis": "t"}])
    _wire_seeds(monkeypatch, on=True, tonight=names, previous=names)
    await te.run_theme_engine(trade_date=_MON)
    born = {t["name"]: t for t in saved}
    assert born["Quantum Pure-Plays"].get("seed_born") is True
    assert not born["Plain"].get("seed_born")
    assert not born["Existing Live Theme"].get("seed_born")


# ═══ the marker's persistence (`_save_themes`) ════════════════════════════════════════════════

def _row_for_save(name, **extra):
    return {"theme_date": TUESDAY, "name": name, "stage": "Nascent", "score": 30.0, "rs_avg": None,
            "description": DESC, "tickers": ["LAES", "XNDU", "QNT"], **extra}


@pytest.mark.asyncio
async def test_save_writes_the_marker_and_on_conflict_never_clears_it(monkeypatch):
    conn = _SaveConn()
    _save_env(monkeypatch, conn)
    await te._save_themes([_row_for_save(NAME, seed_born=True), _row_for_save("Other", tickers=["A", "B"])])
    assert _theme_row(conn, NAME)[11] is True
    assert _theme_row(conn, "Other")[11] is False
    sql = next(s for s, _a in conn.executed if s.startswith("INSERT INTO mi_themes"))
    assert "seed_born = mi_themes.seed_born OR EXCLUDED.seed_born" in sql   # same-night re-run keeps TRUE


@pytest.mark.asyncio
async def test_save_carries_the_marker_from_the_prior_row_by_name_and_through_a_rename(monkeypatch):
    """A dict rebuilt without the flag (any pass) keeps it from the name's prior row; a #214 rename
    keeps it through `renamed_from` — the same lookup that carries days_active."""
    y = TUESDAY - timedelta(days=1)
    conn = _SaveConn(prior_counters=[
        {"name": NAME, "days_active": 1, "consecutive_accelerating": 0, "stage": "Nascent",
         "seed_born": True, "theme_date": y},
        {"name": "Old Q", "days_active": 2, "consecutive_accelerating": 0, "stage": "Nascent",
         "seed_born": True, "theme_date": y},
    ])
    _save_env(monkeypatch, conn)
    await te._save_themes([_row_for_save(NAME),
                           _row_for_save("New Q", tickers=["X1", "X2", "X3"], renamed_from="Old Q")])
    assert _theme_row(conn, NAME)[11] is True
    assert _theme_row(conn, "New Q")[11] is True


@pytest.mark.asyncio
async def test_a_later_theme_reusing_the_name_of_a_retired_or_stale_seed_born_theme_is_not_marked(monkeypatch):
    """The marker is for themes BORN with seeds only. A name whose last row is a Retired tombstone,
    or a seed-born row older than the board window, passes nothing on. MUTATION: drop either guard
    in `_save_themes` -> red."""
    conn = _SaveConn(prior_counters=[
        {"name": "Reborn After Retire", "days_active": 3, "consecutive_accelerating": 0, "stage": "Retired",
         "seed_born": True, "theme_date": TUESDAY - timedelta(days=2)},
        {"name": "Reused Months Later", "days_active": 3, "consecutive_accelerating": 0, "stage": "Fading",
         "seed_born": True, "theme_date": TUESDAY - timedelta(days=te.SEED_BORN_CARRY_DAYS + 1)},
    ])
    _save_env(monkeypatch, conn)
    await te._save_themes([_row_for_save("Reborn After Retire"),
                           _row_for_save("Reused Months Later", tickers=["Y1", "Y2", "Y3"])])
    assert _theme_row(conn, "Reborn After Retire")[11] is False
    assert _theme_row(conn, "Reused Months Later")[11] is False
