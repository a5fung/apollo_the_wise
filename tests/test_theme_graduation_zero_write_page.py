"""The 'graduation wrote 0 rows' page fires only when a cohort is actually LOST.

2026-12-30 false page: 10 cohorts qualified, 3 were held at the birth gate and the other 7 already had
their own `mi_themes` row for tonight (source='live', some Retired), so the upsert's ON CONFLICT guard
wrote nothing. Real `promote_shadow_themes`, mocked pool; no DB, no network.
"""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from agents.market_intelligence import theme_birth_gate as tbg
from tests.test_491_u2_promotion_cooldown import _TODAY, _cand, _wire, te

NAMES = [f"Cohort {i}" for i in range(10)]


def _setup(monkeypatch, names, tonight):
    """Every upsert writes nothing; `tonight` = the 4th fetch (rows by name) or an exception."""
    cands = [_cand(nm, [f"A{i}", f"B{i}", f"C{i}"]) for i, nm in enumerate(names)]
    conn, audit, tele, _ = _wire(monkeypatch, cands, execute="INSERT 0 0")
    rows = tonight if isinstance(tonight, Exception) else [{"name": n} for n in tonight]
    conn.fetch = AsyncMock(side_effect=[[], [], [], rows])
    return conn, audit, tele


def _events(audit, event):
    return [c for c in audit.await_args_list if c.args and c.args[0] == event]


@pytest.mark.asyncio
async def test_seven_already_there_and_three_held_at_the_gate_is_silent(monkeypatch):
    held = set(NAMES[:3])

    async def _evaluate(name, *a, **k):
        return {"outcome": "join" if name in held else "birth", "join_target": "Board",
                "rs_avg": None, "traj5": None, "sightings": 1}

    conn, audit, tele = _setup(monkeypatch, NAMES, NAMES[3:])
    monkeypatch.setattr(te, "get_theme_birth_gate_mode", AsyncMock(return_value="dedup_only"))
    monkeypatch.setattr(te, "get_active_themes", AsyncMock(return_value=[]))
    monkeypatch.setattr(tbg, "evaluate_birth", _evaluate)
    monkeypatch.setattr(tbg, "audit_gate_outcomes", AsyncMock())
    from agents.market_intelligence import db as dbmod
    monkeypatch.setattr(dbmod, "get_recent_birth_candidates", AsyncMock(return_value=[]))

    assert await te.promote_shadow_themes(_TODAY) == 0
    tele.assert_not_awaited()
    assert not _events(audit, "shadow_promotion_silent_failure")
    summary = _events(audit, "shadow_themes_promoted")[0].kwargs["summary"]
    assert summary == ("Graduated 0 shadow cohort(s) into live mi_themes (0 new) — 3 held at the "
                       "birth gate — 7 already had their own row tonight")
    sql, today, asked = conn.fetch.await_args_list[3].args
    assert "theme_date=$1" in sql and today == _TODAY and asked == NAMES[3:]


@pytest.mark.asyncio
async def test_a_cohort_with_no_row_is_paged_by_name_and_counted_alone(monkeypatch):
    _, audit, tele = _setup(monkeypatch, NAMES[:3], [NAMES[0], NAMES[2]])
    await te.promote_shadow_themes(_TODAY)
    tele.assert_awaited_once()
    text = tele.await_args.args[0]
    assert "1 cohort(s) have no theme row for tonight: Cohort 1." in text
    assert "Cohort 0" not in text and "Cohort 2" not in text
    assert "missing=['Cohort 1']" in _events(audit, "shadow_promotion_silent_failure")[0].kwargs["detail"]


@pytest.mark.asyncio
async def test_the_page_names_six_and_counts_the_rest(monkeypatch):
    _, _, tele = _setup(monkeypatch, NAMES[:8], [])
    await te.promote_shadow_themes(_TODAY)
    text = tele.await_args.args[0]
    assert "8 cohort(s)" in text and "Cohort 5 +2 more" in text and "Cohort 6" not in text


@pytest.mark.asyncio
async def test_a_failed_table_read_still_pages_and_says_so(monkeypatch):
    _, audit, tele = _setup(monkeypatch, NAMES[:2], RuntimeError("db down"))
    await te.promote_shadow_themes(_TODAY)
    tele.assert_awaited_once()
    assert "could not read the theme table" in tele.await_args.args[0]
    assert "Cohort 0, Cohort 1" in tele.await_args.args[0]
    assert _events(audit, "shadow_promotion_silent_failure")
