"""#651 — the judge names groups on EP alerts that our theme engine does not have; capture them,
then MEASURE HOW LATE THE ENGINE IS (recurrence across >=2 tickers before a matching theme).

Groups:
  1. Pure read logic: key normalisation, recurrence (>=2 distinct tickers, no threshold), theme
     matching (deterministic, rename-lineage aware, never on one generic shared token), lead time.
  2. The extraction call (fake client): structured tool output in, rows out; fail-open on error /
     truncation; no call at all on an empty rationale (no spend).
  3. The nightly sweep: writes one row per named group + a sentinel row when nothing is named (so
     the same alert is never re-billed), skips the write on failure (retry next night), captures
     raw output to JSONL BEFORE touching the DB.
  4. Wiring gates: shadow-writer registration (identity), CREATE carries the idempotency key,
     job classified INTELLIGENCE + scheduled off the alert hot path, registry role/label/ceiling.
  5. THE LINE + anti-circularity: the new table is read by NOTHING that grades, promotes, or
     feeds the judge's own inputs — it is a recorder for the operator's ruling only.
  6. The SURFACE (the second half, 2026-09-12): when a judge-named group reaches its SECOND
     distinct ticker and matches no theme the engine ever had, seed a SHADOW CANDIDATE
     (source 'judge_named', walled off from auto-promote / the judge feed / the assignment
     pool) and page ONCE with the EXISTING one-tap promote button — the tap is HIS, the
     module never promotes; a nightly "evaluated" audit row is the liveness signal so a dead
     trigger never reads like a quiet month.
"""
from __future__ import annotations

import asyncio
import datetime as _dt
import json
import re
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from tests.conftest import make_mock_pool

from agents.market_intelligence import db as dbmod
from agents.market_intelligence import judge_named_themes as jnt

_REPO = Path(__file__).resolve().parent.parent
_D = _dt.date


def _run(coro):
    return asyncio.run(coro)


def _row(ticker, day, key, name=None, evidence="", untracked=None):
    return {
        "ticker": ticker, "alert_date": _D(2026, 8, day), "canonical_key": key,
        "group_name": name or key, "evidence": evidence, "judge_says_untracked": untracked,
    }


# ════════════════════════════════════════════════════════════════════════════════════
# 1. Pure read logic

def test_normalize_key_collapses_phrasings_of_the_same_group():
    assert jnt.normalize_key("the live AI infrastructure theme") == "ai-infrastructure"
    assert jnt.normalize_key("AI-Infrastructure") == "ai-infrastructure"
    assert jnt.normalize_key("LNG export cohorts") == "lng-export"
    assert jnt.normalize_key("AI data-center power buildout") == "ai-data-center-power-buildout"


def test_normalize_key_is_empty_for_noise_only_input():
    assert jnt.normalize_key("the theme") == ""
    assert jnt.normalize_key("") == ""
    assert jnt.normalize_key(None) == ""


def test_recurring_groups_requires_two_distinct_tickers_not_two_mentions():
    rows = [
        _row("AAA", 1, "ai-infrastructure"), _row("AAA", 3, "ai-infrastructure"),  # same ticker twice
        _row("BBB", 2, "lng-export"), _row("CCC", 5, "LNG export"),               # two tickers
        _row("DDD", 6, jnt.NONE_KEY),                                              # sentinel
    ]
    groups = jnt.recurring_groups(rows)
    assert [g["key"] for g in groups] == ["lng-export"]
    g = groups[0]
    assert g["n_tickers"] == 2 and g["n_alerts"] == 2
    assert g["first_named_date"] == _D(2026, 8, 2)
    assert g["tickers"] == ["BBB", "CCC"]
    assert sorted(g["variants"]) == ["LNG export", "lng-export"]


def test_recurring_groups_ignores_the_sentinel_even_across_tickers():
    rows = [_row("AAA", 1, jnt.NONE_KEY), _row("BBB", 2, jnt.NONE_KEY)]
    assert jnt.recurring_groups(rows) == []


def _history(*items):
    """(name, first_date) -> the theme-history rows shape the read consumes."""
    return [{"name": n, "theme_date": d} for n, d in items]


def test_lead_time_is_positive_when_the_judge_named_it_before_the_engine():
    rows = [_row("AAA", 1, "ai-data-center-power"), _row("BBB", 4, "AI data center power")]
    hist = _history(("AI Data Center Power", _D(2026, 8, 15)), ("AI Data Center Power", _D(2026, 8, 16)))
    rep = jnt.lead_time_report(rows, hist)
    assert rep["n_recurring"] == 1
    g = rep["groups"][0]
    assert g["match"]["theme_name"] == "AI Data Center Power"
    assert g["match"]["theme_first_date"] == _D(2026, 8, 15)
    assert g["lead_days"] == 14
    assert g["verdict"] == "judge_earlier"


def test_lead_time_is_already_existed_when_the_engine_was_first():
    rows = [_row("AAA", 10, "ai-data-center-power"), _row("BBB", 12, "ai-data-center-power")]
    hist = _history(("AI Data Center Power", _D(2026, 7, 1)))
    g = jnt.lead_time_report(rows, hist)["groups"][0]
    assert g["verdict"] == "already_existed"
    assert g["lead_days"] == -40


def test_lead_time_never_matched_when_no_theme_ever_resembled_it():
    rows = [_row("AAA", 1, "lng-export"), _row("BBB", 2, "lng-export")]
    hist = _history(("AI Data Center Power", _D(2026, 7, 1)))
    g = jnt.lead_time_report(rows, hist)["groups"][0]
    assert g["verdict"] == "never_matched"
    assert g["match"] is None and g["lead_days"] is None


def test_theme_match_follows_rename_lineage_to_the_earliest_name():
    rows = [_row("AAA", 20, "grid-power"), _row("BBB", 22, "grid-power")]
    hist = _history(("Grid Power", _D(2026, 9, 1)), ("Utility Grid Power", _D(2026, 7, 15)))
    edges = [("Utility Grid Power", "Grid Power")]
    g = jnt.lead_time_report(rows, hist, rename_edges=edges)["groups"][0]
    assert g["match"]["theme_first_date"] == _D(2026, 7, 15)
    assert g["verdict"] == "already_existed"


def test_theme_match_never_fires_on_a_single_generic_shared_token():
    # "ai-chip" vs "AI Data Center Power": one shared token ('ai') is not a match — but it IS
    # listed as a near-miss so the operator can eyeball it.
    rows = [_row("AAA", 1, "ai-chip"), _row("BBB", 2, "ai-chip")]
    hist = _history(("AI Data Center Power", _D(2026, 7, 1)))
    g = jnt.lead_time_report(rows, hist)["groups"][0]
    assert g["match"] is None
    assert [m["theme_name"] for m in g["near_misses"]] == ["AI Data Center Power"]


def test_theme_match_accepts_containment_of_two_or_more_tokens():
    rows = [_row("AAA", 1, "ai-infrastructure"), _row("BBB", 2, "ai-infrastructure")]
    hist = _history(("AI Infrastructure Buildout", _D(2026, 8, 20)))
    g = jnt.lead_time_report(rows, hist)["groups"][0]
    assert g["match"]["theme_name"] == "AI Infrastructure Buildout"
    assert g["lead_days"] == 19


def test_report_counts_carry_n_for_every_number():
    rows = [
        _row("AAA", 1, "ai-infrastructure"), _row("BBB", 2, "ai-infrastructure"),
        _row("CCC", 3, "lng-export"), _row("DDD", 4, jnt.NONE_KEY),
    ]
    rep = jnt.lead_time_report(rows, _history(("AI Infrastructure", _D(2026, 8, 30))))
    assert rep["n_alerts_extracted"] == 4
    assert rep["n_alerts_naming_a_group"] == 3
    assert rep["n_distinct_keys"] == 2
    assert rep["n_recurring"] == 1
    assert rep["n_singletons"] == 1
    assert rep["n_judge_earlier"] == 1 and rep["n_already_existed"] == 0 and rep["n_never_matched"] == 0


def test_format_report_leads_with_the_answer():
    rows = [_row("AAA", 1, "ai-infrastructure"), _row("BBB", 2, "ai-infrastructure")]
    text = jnt.format_report(jnt.lead_time_report(rows, _history(("AI Infrastructure", _D(2026, 8, 30)))))
    first = text.splitlines()[0]
    assert first.startswith("MEASURED") and "1 group" in first and "29d" in first
    null_text = jnt.format_report(jnt.lead_time_report([_row("AAA", 1, "x")], []))
    assert null_text.splitlines()[0].startswith("NULL")


# ════════════════════════════════════════════════════════════════════════════════════
# 2. The extraction call

class _Block:
    type = "tool_use"

    def __init__(self, inp):
        self.input = inp


class _Resp:
    def __init__(self, inp, stop="tool_use", usage=(300, 60)):
        self.content = [_Block(inp)]
        self.stop_reason = stop
        self.usage = type("U", (), {"input_tokens": usage[0], "output_tokens": usage[1]})()


class _FakeClient:
    def __init__(self, inp=None, raise_exc=None, stop="tool_use"):
        self.calls = []

        async def _create(**kw):
            self.calls.append(kw)
            if raise_exc:
                raise raise_exc
            return _Resp(inp, stop=stop)

        self.messages = type("M", (), {"create": staticmethod(_create)})()


@pytest.fixture
def no_spend_log(monkeypatch):
    async def _noop(**_kw):
        return None
    monkeypatch.setattr("agents.market_intelligence.spend_tracker.log_anthropic_call_safe", _noop)


_RATIONALE = ("AGX gaps on a strong print. The stock trades with the ag re-rating and the LNG "
              "export cohorts; no active theme matched.")


def test_extract_returns_structured_groups_from_the_tool_output(monkeypatch, no_spend_log):
    client = _FakeClient({"groups": [
        {"name": "ag re-rating", "canonical_key": "ag-re-rating",
         "evidence": "The stock trades with the ag re-rating", "judge_says_untracked": True},
        {"name": "LNG export cohorts", "canonical_key": "lng-export",
         "evidence": "x" * 400, "judge_says_untracked": True},
    ]})
    monkeypatch.setattr(jnt, "_get_client", lambda: client)
    out = _run(jnt.extract_named_themes("AGX", _D(2026, 9, 3), _RATIONALE))
    assert out is not None
    assert [g["canonical_key"] for g in out["groups"]] == ["ag-re-rating", "lng-export"]
    assert len(out["groups"][1]["evidence"]) == jnt.MAX_EVIDENCE_LEN
    assert out["input_tokens"] == 300 and out["output_tokens"] == 60
    kw = client.calls[0]
    assert kw["tool_choice"] == {"type": "tool", "name": jnt.EXTRACT_TOOL["name"]}
    assert _RATIONALE in kw["messages"][0]["content"]


def test_extract_drops_groups_with_no_usable_key(monkeypatch, no_spend_log):
    client = _FakeClient({"groups": [
        {"name": "the theme", "canonical_key": "", "evidence": "", "judge_says_untracked": False},
        {"name": "bitcoin miners", "canonical_key": "bitcoin-miner", "evidence": "e"},
    ]})
    monkeypatch.setattr(jnt, "_get_client", lambda: client)
    out = _run(jnt.extract_named_themes("X", _D(2026, 9, 3), _RATIONALE))
    assert [g["canonical_key"] for g in out["groups"]] == ["bitcoin-miner"]


def test_extract_is_none_on_a_client_error_and_never_raises(monkeypatch, no_spend_log):
    monkeypatch.setattr(jnt, "_get_client", lambda: _FakeClient(raise_exc=RuntimeError("boom")))
    assert _run(jnt.extract_named_themes("X", _D(2026, 9, 3), _RATIONALE)) is None


def test_extract_is_none_on_truncation(monkeypatch, no_spend_log):
    monkeypatch.setattr(jnt, "_get_client", lambda: _FakeClient({"groups": []}, stop="max_tokens"))
    assert _run(jnt.extract_named_themes("X", _D(2026, 9, 3), _RATIONALE)) is None


def test_extract_makes_no_call_on_an_empty_rationale(monkeypatch, no_spend_log):
    client = _FakeClient({"groups": []})
    monkeypatch.setattr(jnt, "_get_client", lambda: client)
    out = _run(jnt.extract_named_themes("X", _D(2026, 9, 3), "   "))
    assert out == {"groups": [], "rejected": [], "input_tokens": 0, "output_tokens": 0, "model": None}
    assert client.calls == []


# ════════════════════════════════════════════════════════════════════════════════════
# 3. The nightly sweep

def _pending(*items):
    return [{"id": i, "ticker": t, "alert_date": _D(2026, 9, d), "judge_rationale": r}
            for i, (t, d, r) in enumerate(items, start=1)]


def test_sweep_writes_named_rows_plus_a_sentinel_and_captures_first(monkeypatch, tmp_path):
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=_pending(("AGX", 3, _RATIONALE), ("SNOW", 3, "no group here")))
    conn.execute = AsyncMock()
    monkeypatch.setattr(jnt, "get_pool", AsyncMock(return_value=pool))

    async def _fake_extract(ticker, alert_date, rationale):
        if ticker == "AGX":
            return {"groups": [
                {"name": "ag re-rating", "canonical_key": "ag-re-rating", "evidence": "e1", "judge_says_untracked": True},
                {"name": "LNG export", "canonical_key": "lng-export", "evidence": "e2", "judge_says_untracked": True},
            ], "input_tokens": 300, "output_tokens": 60, "model": "m"}
        return {"groups": [], "input_tokens": 200, "output_tokens": 20, "model": "m"}
    monkeypatch.setattr(jnt, "extract_named_themes", _fake_extract)
    cap = tmp_path / "cap.jsonl"

    out = _run(jnt.extract_pending(limit=10, capture_path=cap))

    assert out["n_alerts"] == 2 and out["n_rows_written"] == 3 and out["n_failed"] == 0
    keys = [c.args[5] for c in conn.execute.call_args_list if c.args and c.args[0] is dbmod.JUDGE_NAMED_THEME_INSERT_SQL]
    assert keys == ["ag-re-rating", "lng-export", jnt.NONE_KEY]
    lines = [json.loads(l) for l in cap.read_text().splitlines()]
    assert [l["ticker"] for l in lines] == ["AGX", "SNOW"]
    assert lines[0]["groups"][0]["canonical_key"] == "ag-re-rating"
    assert out["input_tokens"] == 500 and out["output_tokens"] == 80
    # at the sonnet tier's rate (2027-01-01: $2.00 / $10.00)
    assert out["est_cost_usd"] == pytest.approx(500 * 2.00 / 1e6 + 80 * 10.00 / 1e6)


def test_the_declared_concurrency_budget_is_ACTUALLY_USED(monkeypatch, tmp_path):
    """`_SEM = asyncio.Semaphore(4)` shipped 2026-09-12 and did nothing: the sweep awaited one
    extraction at a time, so at most ONE was ever in flight. A declared capacity nothing holds
    reads exactly like a real one — this week's own defect class, in a constant.

    WOULD-FAIL-IF: the gather is reverted to a sequential `await` per row -> max in-flight 1."""
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=_pending(
        ("AGX", 3, _RATIONALE), ("SNOW", 3, _RATIONALE), ("NET", 3, _RATIONALE)))
    conn.execute = AsyncMock()
    monkeypatch.setattr(jnt, "get_pool", AsyncMock(return_value=pool))

    state = {"now": 0, "max": 0}

    async def _slow(ticker, alert_date, rationale):
        state["now"] += 1
        state["max"] = max(state["max"], state["now"])
        await asyncio.sleep(0)          # yield, so a sequential loop cannot overlap
        await asyncio.sleep(0)
        state["now"] -= 1
        return {"groups": [], "input_tokens": 1, "output_tokens": 1, "model": "m"}
    monkeypatch.setattr(jnt, "extract_named_themes", _slow)

    out = _run(jnt.extract_pending(limit=10, capture_path=tmp_path / "c.jsonl"))

    assert out["n_alerts"] == 3 and out["n_failed"] == 0
    assert state["max"] > 1, "the calls ran one at a time — the semaphore is decoration"


def test_one_raising_extraction_does_not_cancel_its_siblings(monkeypatch, tmp_path):
    """`return_exceptions=True`: a raise lands as that alert's own failure and leaves it pending,
    exactly as a returned None does. Without it, gather cancels the whole batch and a single bad
    rationale costs the night's other extractions — money already spent, thrown away.

    WOULD-FAIL-IF: the flag is dropped -> the raise propagates and n_alerts never reaches 2."""
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=_pending(("AGX", 3, _RATIONALE), ("SNOW", 3, _RATIONALE)))
    conn.execute = AsyncMock()
    monkeypatch.setattr(jnt, "get_pool", AsyncMock(return_value=pool))

    async def _one_bad(ticker, alert_date, rationale):
        if ticker == "AGX":
            raise RuntimeError("boom")
        return {"groups": [], "input_tokens": 5, "output_tokens": 5, "model": "m"}
    monkeypatch.setattr(jnt, "extract_named_themes", _one_bad)

    out = _run(jnt.extract_pending(limit=10, capture_path=tmp_path / "c.jsonl"))

    assert out["n_alerts"] == 2, "the sibling was cancelled by its neighbour's raise"
    assert out["n_failed"] == 1
    assert out["n_rows_written"] == 1, "SNOW still wrote its sentinel row"


def test_sweep_skips_the_write_on_a_failed_extraction_so_it_retries_next_night(monkeypatch, tmp_path):
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=_pending(("AGX", 3, _RATIONALE)))
    conn.execute = AsyncMock()
    monkeypatch.setattr(jnt, "get_pool", AsyncMock(return_value=pool))

    async def _fail(*_a, **_k):
        return None
    monkeypatch.setattr(jnt, "extract_named_themes", _fail)

    out = _run(jnt.extract_pending(limit=10, capture_path=tmp_path / "c.jsonl"))
    assert out["n_failed"] == 1 and out["n_rows_written"] == 0
    assert not any(c.args and c.args[0] is dbmod.JUDGE_NAMED_THEME_INSERT_SQL for c in conn.execute.call_args_list)


def test_sweep_dry_run_spends_nothing_and_writes_nothing(monkeypatch):
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=_pending(("AGX", 3, _RATIONALE)))
    conn.execute = AsyncMock()
    monkeypatch.setattr(jnt, "get_pool", AsyncMock(return_value=pool))
    called = []

    async def _spy(*a, **k):
        called.append(a)
        return {"groups": [], "input_tokens": 1, "output_tokens": 1, "model": "m"}
    monkeypatch.setattr(jnt, "extract_named_themes", _spy)

    out = _run(jnt.extract_pending(limit=10, commit=False))
    assert out["n_alerts"] == 1 and called == [] and conn.execute.call_count == 0


def test_pending_query_excludes_already_extracted_alerts_and_bounds_the_batch():
    sql = dbmod.JUDGE_NAMED_THEMES_PENDING_SQL
    assert "judge_rationale IS NOT NULL" in sql
    assert "NOT EXISTS" in sql and "mi_judge_named_themes" in sql
    assert "LIMIT $2" in sql
    # a duplicate mi_ep_alerts row for one (ticker, alert_date) is billed once, not twice
    assert "DISTINCT ON (a.ticker, a.alert_date)" in sql


def test_writer_keeps_the_ticker_exactly_as_the_alert_holds_it():
    """The pending query joins j.ticker = a.ticker EXACTLY. Uppercasing on write would make a
    non-uppercase alert ticker pending — and billed — every single night."""
    pool, conn = make_mock_pool()
    conn.execute = AsyncMock()
    _run(dbmod.insert_judge_named_theme_row(conn, "brk.b", _D(2026, 9, 3), 7, "x", "x", None, None, "m"))
    assert conn.execute.call_args.args[1] == "brk.b"


# ════════════════════════════════════════════════════════════════════════════════════
# 4. Wiring gates

def test_insert_is_registered_as_a_shadow_writer_by_identity():
    from scripts.preflight_db_updates import SHADOW_WRITER_STATEMENTS
    assert any(sql is dbmod.JUDGE_NAMED_THEME_INSERT_SQL for _, sql in SHADOW_WRITER_STATEMENTS)


def test_create_table_declares_the_idempotency_key_and_no_alter_exists():
    src = (_REPO / "agents" / "market_intelligence" / "db.py").read_text()
    start = src.index("CREATE TABLE IF NOT EXISTS mi_judge_named_themes")
    block = src[start:src.index(");", start)]
    assert "UNIQUE (ticker, alert_date, canonical_key)" in block
    assert "canonical_key TEXT NOT NULL" in block
    assert "evidence TEXT" in block
    assert "ALTER TABLE mi_judge_named_themes" not in src
    assert "ON CONFLICT (ticker, alert_date, canonical_key) DO NOTHING" in dbmod.JUDGE_NAMED_THEME_INSERT_SQL


def test_job_is_intelligence_owned_and_scheduled_off_the_alert_hot_path():
    from agents.market_intelligence import scheduler as sched
    assert "judge_named_themes_extract" in sched.INTELLIGENCE_OWNED_JOB_IDS
    assert "judge_named_themes_extract" not in sched.EXECUTION_OWNED_JOB_IDS
    src = (_REPO / "agents" / "market_intelligence" / "scheduler.py").read_text()
    m = re.search(r'CronTrigger\(hour=(\d+), minute=(\d+), day_of_week="mon-fri"[^)]*\)\s*,\s*\n\s*'
                  r'id="judge_named_themes_extract"', src)
    assert m, "job not registered with a mon-fri CronTrigger"
    hour, minute = int(m.group(1)), int(m.group(2))
    assert (hour, minute) == (18, 20), "runs after the day's alerts, clear of both deploy windows"
    # NOT in the alert path: the scan tick never waits on a Haiku call for this.
    ep = (_REPO / "agents" / "market_intelligence" / "ep_detector.py").read_text()
    assert "judge_named_themes" not in ep


def test_registry_role_label_and_ceiling_are_wired():
    from shared import llm_models, output_ceilings as oc
    assert llm_models.RESOLVED_ROLES["JUDGE_NAMED_THEMES_MODEL"] == "sonnet"
    assert "JUDGE_NAMED_THEMES_MODEL" in llm_models.ROLE_LABELS
    assert llm_models.tier_of(llm_models.JUDGE_NAMED_THEMES_MODEL) == "sonnet"
    assert oc.CEILINGS["judge_named_themes"].role == "JUDGE_NAMED_THEMES_MODEL"
    assert jnt.JUDGE_NAMED_THEMES_MODEL == llm_models.JUDGE_NAMED_THEMES_MODEL


# ════════════════════════════════════════════════════════════════════════════════════
# 5. THE LINE + anti-circularity

def test_the_table_feeds_nothing_that_grades_or_informs_the_judge_and_the_module_never_promotes():
    """A judge-named group must never become the judge's own corroborating evidence (#322's
    wall), never auto-create a theme, and never touch a grade/entry/exit/size path.

    Rewritten with the surface (group 6): the module now seeds a SHADOW CANDIDATE through
    db.py's source-guarded upsert — the sanctioned pre-promotion shape (`persist_reactivation_seed`)
    — so the old literal pin ("never mentions mi_theme_candidates_shadow") is replaced by the
    walls that actually matter: never mi_themes, never the judge's alert rows, and NEVER a
    promotion call — only the operator's tap promotes."""
    mi = _REPO / "agents" / "market_intelligence"
    for rel in ("ep_grade_judge.py", "theme_engine.py", "ep_detector.py", "entry_pipeline.py"):
        p = mi / rel
        if p.exists():
            assert "mi_judge_named_themes" not in p.read_text(), rel
    # the judge's own narrative feed never selects from it
    import inspect
    assert "mi_judge_named_themes" not in inspect.getsource(dbmod.get_narrative_theme_candidates)
    src = (mi / "judge_named_themes.py").read_text()
    for verb in ("INSERT INTO mi_themes", "UPDATE mi_themes", "DELETE FROM mi_themes"):
        assert verb not in src, verb
    assert "UPDATE mi_ep_alerts" not in src
    # the tap is HIS: nothing in the module CALLS promotion, auto or otherwise (the docstring
    # may name the chain; a call is the thing that must not exist)
    assert "promote_candidate_by_name(" not in src and "promote_shadow_themes(" not in src
    assert "_upsert_promoted_theme" not in src


# ════════════════════════════════════════════════════════════════════════════════════
# 6. The surface — seed a shadow candidate, page once with the EXISTING promote button

from types import SimpleNamespace  # noqa: E402
from unittest.mock import MagicMock  # noqa: E402

from agents.market_intelligence import theme_synthesis as ts  # noqa: E402


def _row_on(ticker, day, key, name=None, evidence=""):
    """Like _row but with an explicit date (the refresh tests are relative to a 'today')."""
    return {
        "ticker": ticker, "alert_date": day, "canonical_key": key,
        "group_name": name or key, "evidence": evidence, "judge_says_untracked": None,
    }


def _sep(d):
    return _D(2026, 9, d)


def _surface_fixture(monkeypatch, rows, hist, *, surfaced=frozenset(), send_ok=True,
                     pages=(), live=None, news=None, pct=None, visibility=None,
                     exclusions=None, cooldowns=(), refusals=(), edges=()):
    """Wire every read/write the surface touches to recorders; returns the event list.
    The scenario-page reads (2026-12-03) default to EMPTY — no live themes, no news, no
    prices — which is the pre-change world, so the original surface tests run unchanged.
    `live` = {theme: [members]}; `news` = {date: [rows]}; `pct` = {date: {ticker: %}};
    `visibility` = None means every ticker is scored and above the leaders floor."""
    from agents.market_intelligence import briefing
    pool, conn = make_mock_pool()
    monkeypatch.setattr(jnt, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(jnt, "get_judge_named_theme_rows", AsyncMock(return_value=rows))
    monkeypatch.setattr(jnt, "get_theme_name_history", AsyncMock(return_value=hist))
    monkeypatch.setattr(jnt, "get_theme_rename_edges", AsyncMock(return_value=list(edges)))
    monkeypatch.setattr(jnt, "get_judge_named_surfaced_keys", AsyncMock(return_value=set(surfaced)))
    events: list = []
    page_ids = iter(range(101, 999))

    async def _pages(conn_):
        return [dict(p) for p in pages]

    async def _live():
        return [{"name": n, "tickers": list(t)} for n, t in (live or {}).items()]

    async def _news(conn_, day, lookback):
        return [dict(r, scan_date=day) for r in (news or {}).get(day, [])]

    async def _moves(conn_, tickers, day):
        return {t: v for t, v in ((pct or {}).get(day) or {}).items() if t in set(tickers)}

    async def _vis(conn_, tickers):
        if visibility is None:
            return {t: {"close": 50.0, "adv_dollar": 5e7} for t in tickers}
        return {t: visibility[t] for t in tickers if t in visibility}

    async def _insert_page(conn_, **kw):
        events.append(("page", kw))
        return next(page_ids)

    async def _mark_sent(conn_, page_id):
        events.append(("sent", page_id))

    async def _reported(conn_, ids):
        events.append(("reported", list(ids)))

    monkeypatch.setattr(jnt, "get_judge_named_pages", _pages)
    monkeypatch.setattr(jnt, "get_active_themes", _live)
    monkeypatch.setattr(jnt, "get_catalyst_news_rows", _news)
    monkeypatch.setattr(jnt, "get_day_pct_moves", _moves)
    monkeypatch.setattr(jnt, "get_score_visibility", _vis)
    monkeypatch.setattr(jnt, "get_all_theme_exclusions", AsyncMock(return_value=dict(exclusions or {})))
    monkeypatch.setattr(jnt, "get_cooldown_set", AsyncMock(return_value=set(cooldowns)))
    monkeypatch.setattr(jnt, "insert_judge_named_page", _insert_page)
    monkeypatch.setattr(jnt, "mark_judge_named_page_sent", _mark_sent)
    monkeypatch.setattr(jnt, "get_unreported_theme_rename_refusals", AsyncMock(return_value=list(refusals)))
    monkeypatch.setattr(jnt, "mark_theme_rename_refusals_reported", _reported)

    async def _seed(conn_, run_date, name, tickers, thesis):
        events.append(("seed", run_date, name, list(tickers), thesis))

    async def _send(text, **kw):
        events.append(("send", text, kw))
        return send_ok

    async def _audit(event_type, summary, detail=""):
        events.append(("audit", event_type, summary, detail))

    monkeypatch.setattr(jnt, "persist_judge_named_seed", _seed)
    monkeypatch.setattr(briefing, "send_telegram_message", _send)
    monkeypatch.setattr(jnt, "log_audit_event", _audit)
    return events


def _two_ticker_unmatched_rows():
    return [
        _row_on("BBB", _sep(9), "lng-export", name="LNG export",
                evidence="BBB trades with the LNG export cohort & no active theme matched"),
        _row_on("CCC", _sep(11), "lng-export", name="LNG Export Cohort",
                evidence="CCC is an LNG export name"),
    ]


def test_seed_name_is_the_judges_most_frequent_phrasing_not_the_slug():
    rows = [
        _row_on("AAA", _sep(1), "lng-export", name="LNG export"),
        _row_on("BBB", _sep(2), "lng-export", name="LNG Export Cohort"),
        _row_on("CCC", _sep(3), "lng-export", name="LNG export"),
    ]
    g = jnt.recurring_groups(rows)[0]
    assert jnt.seed_name_for(g) == "LNG export"


def test_seed_name_ties_break_deterministically_and_are_capped():
    # equal counts: the SHORTER phrasing wins ("Zeta phrasing" is 13 chars, "Alpha phrasing" 14)
    rows = [_row_on("AAA", _sep(1), "k", name="Zeta phrasing"),
            _row_on("BBB", _sep(2), "k", name="Alpha phrasing")]
    assert jnt.seed_name_for(jnt.recurring_groups(rows)[0]) == "Zeta phrasing"
    # equal counts AND equal length: alphabetical
    rows = [_row_on("AAA", _sep(1), "k3", name="Zeta phrasing"),
            _row_on("BBB", _sep(2), "k3", name="Beta phrasing")]
    assert jnt.seed_name_for(jnt.recurring_groups(rows)[0]) == "Beta phrasing"
    long = "x" * 200
    rows = [_row_on("AAA", _sep(1), "k2", name=long), _row_on("BBB", _sep(2), "k2", name=long)]
    assert len(jnt.seed_name_for(jnt.recurring_groups(rows)[0])) <= jnt.MAX_SEED_NAME_LEN


def test_new_candidates_are_recurring_unmatched_and_not_yet_surfaced():
    rows = [
        _row_on("BBB", _sep(2), "lng-export"), _row_on("CCC", _sep(5), "lng-export"),                # fires
        _row_on("DDD", _sep(2), "ai-infrastructure"), _row_on("EEE", _sep(3), "ai-infrastructure"),  # matched
        _row_on("FFF", _sep(4), "quantum-computing"),                                                # one ticker
        _row_on("GGG", _sep(4), "gold-miner"), _row_on("HHH", _sep(6), "gold-miner"),                # surfaced
    ]
    rep = jnt.lead_time_report(rows, [{"name": "AI Infrastructure", "theme_date": _sep(1)}])
    new = jnt.find_new_candidates(rep, surfaced={"gold-miner"})
    assert [g["key"] for g in new] == ["lng-export"]


def test_candidate_alert_carries_name_tickers_the_judges_words_and_says_we_have_no_theme():
    g = jnt.recurring_groups(_two_ticker_unmatched_rows())[0]
    g["match"] = None
    g["near_misses"] = [{"theme_name": "LNG Shipping", "theme_first_date": _sep(1),
                         "jaccard": 0.33, "contained": False}]
    text = jnt.format_candidate_alert(g, "LNG export", promote_min=3)
    assert "LNG export" in text
    assert "BBB" in text and "CCC" in text
    assert "&amp; no active theme matched" in text        # the judge's own words, HTML-escaped
    assert "no theme" in text.lower()
    assert "LNG Shipping" in text                          # closest name we ever had, for the eye
    # 2 names, bar is 3: say so plainly instead of offering a tap that must fail
    assert "2 names" in text and "third" in text


def test_candidate_alert_offers_the_tap_once_the_bar_is_met():
    rows = _two_ticker_unmatched_rows() + [
        _row_on("DDD", _sep(12), "lng-export", name="LNG export", evidence="DDD too")]
    g = jnt.recurring_groups(rows)[0]
    g["match"], g["near_misses"] = None, []
    text = jnt.format_candidate_alert(g, "LNG export", promote_min=3)
    assert "third" not in text
    assert "nothing is created until you tap" in text.lower()


@pytest.mark.asyncio
async def test_surface_seeds_then_pages_with_the_existing_promote_button_then_dedupes(monkeypatch):
    events = _surface_fixture(monkeypatch, _two_ticker_unmatched_rows(), [])

    out = await jnt.surface_new_candidates(today=_sep(12))

    assert out["n_fired"] == 1 and out["fired"][0]["key"] == "lng-export"
    kinds = [e[0] for e in events]
    assert kinds.index("seed") < kinds.index("send"), "the seed must exist before the button can be tapped"
    seed = next(e for e in events if e[0] == "seed")
    assert seed[1] == _sep(12) and seed[2] == "LNG export" and seed[3] == ["BBB", "CCC"]
    assert "LNG export cohort" in seed[4]                   # the judge's words ride in the thesis
    send = next(e for e in events if e[0] == "send")
    assert send[2]["parse_mode"] == "HTML"
    btn = send[2]["reply_markup"]["inline_keyboard"][0][0]
    assert btn["callback_data"] == f"{ts.PROMOTE_CALLBACK_PREFIX}{ts.theme_candidate_short_id('LNG export')}"
    assert "LNG export" in btn["text"]
    audits = [e for e in events if e[0] == "audit"]
    cand = [e for e in audits if e[1] == dbmod.JUDGE_NAMED_CANDIDATE_EVENT]
    assert len(cand) == 1 and cand[0][2].startswith("lng-export:")   # the dedupe state, split_part-able
    assert [e for e in audits if e[1] == dbmod.JUDGE_NAMED_EVALUATED_EVENT], "the liveness row"


@pytest.mark.asyncio
async def test_surface_does_not_dedupe_a_page_that_failed_to_send(monkeypatch):
    """A lost page must retry next night (fail LOUD with a duplicate, never silently lost)."""
    events = _surface_fixture(monkeypatch, _two_ticker_unmatched_rows(), [], send_ok=False)
    out = await jnt.surface_new_candidates(today=_sep(12))
    assert out["n_fired"] == 0 and out["n_send_failed"] == 1
    assert not any(e[0] == "audit" and e[1] == dbmod.JUDGE_NAMED_CANDIDATE_EVENT for e in events)
    assert any(e[0] == "audit" and e[1] == dbmod.JUDGE_NAMED_EVALUATED_EVENT for e in events)


@pytest.mark.asyncio
async def test_surface_pages_once_but_refreshes_the_seed_while_the_judge_keeps_naming_it(monkeypatch):
    """A 3rd/4th ticker never re-pages (design). But the seed IS the button's target and the
    promote bar is 3, so while the group is still being named the candidate is re-seeded
    nightly with the CURRENT ticker set — the original alert's button resolves to it."""
    rows = _two_ticker_unmatched_rows() + [_row_on("DDD", _sep(12), "lng-export", name="LNG export")]
    events = _surface_fixture(monkeypatch, rows, [], surfaced={"lng-export"})
    out = await jnt.surface_new_candidates(today=_sep(12))
    assert out["n_fired"] == 0 and out["n_refreshed"] == 1
    assert not any(e[0] == "send" for e in events)
    seed = next(e for e in events if e[0] == "seed")
    assert seed[3] == ["BBB", "CCC", "DDD"]


@pytest.mark.asyncio
async def test_surface_stops_refreshing_a_seed_the_judge_stopped_naming(monkeypatch):
    events = _surface_fixture(monkeypatch, _two_ticker_unmatched_rows(), [], surfaced={"lng-export"})
    later = _sep(11) + _dt.timedelta(days=jnt.SEED_REFRESH_DAYS + 1)
    out = await jnt.surface_new_candidates(today=later)
    assert out["n_refreshed"] == 0 and not any(e[0] == "seed" for e in events)


@pytest.mark.asyncio
async def test_surface_writes_the_evaluated_row_even_when_nothing_fires(monkeypatch):
    """THE observability point: a month of no pages must NOT read the same as a dead trigger.
    Every night writes a row with counts; the broken system writes nothing."""
    rows = [_row_on("DDD", _sep(2), "ai-infrastructure"), _row_on("EEE", _sep(3), "ai-infrastructure")]
    events = _surface_fixture(monkeypatch, rows, [{"name": "AI Infrastructure", "theme_date": _sep(1)}])
    out = await jnt.surface_new_candidates(today=_sep(12))
    assert out["n_fired"] == 0 and out["n_recurring"] == 1 and out["n_matched"] == 1
    assert not any(e[0] in ("seed", "send") for e in events)
    ev = next(e for e in events if e[0] == "audit" and e[1] == dbmod.JUDGE_NAMED_EVALUATED_EVENT)
    assert "1 recurring" in ev[2] and "0 fired" in ev[2]
    assert "ai-infrastructure" in ev[3] and "AI Infrastructure" in ev[3]   # which theme suppressed it


@pytest.mark.asyncio
async def test_surface_dry_run_writes_nothing_sends_nothing_and_lists_what_would_fire(monkeypatch):
    events = _surface_fixture(monkeypatch, _two_ticker_unmatched_rows(), [])
    out = await jnt.surface_new_candidates(today=_sep(12), dry_run=True)
    assert out["dry_run"] is True and [g["key"] for g in out["would_fire"]] == ["lng-export"]
    assert events == []


def test_seed_source_is_walled_off_from_auto_promote_the_judge_feed_and_the_assignment_pool():
    import inspect
    assert dbmod.JUDGE_NAMED_SEED_SOURCE == "judge_named"
    assert dbmod.JUDGE_NAMED_SEED_SOURCE not in dbmod.AUTO_PROMOTE_THEME_SOURCES      # never auto-promotes
    assert dbmod.JUDGE_NAMED_SEED_SOURCE not in dbmod.SEEDED_ASSIGN_SOURCES           # F-D ruling untouched
    assert dbmod.JUDGE_NAMED_SEED_SOURCE not in inspect.getsource(dbmod.get_narrative_theme_candidates)
    assert dbmod.JUDGE_NAMED_SEED_SOURCE not in inspect.getsource(dbmod.get_lane2_active_narratives)
    src = inspect.getsource(dbmod.persist_judge_named_seed)
    assert "_upsert_theme_candidate_shadow" in src
    for verb in ("INSERT INTO mi_themes", "UPDATE mi_themes", "DELETE FROM mi_themes"):
        assert verb not in src


def test_seed_writer_goes_through_the_source_guarded_upsert():
    pool, conn = make_mock_pool()
    conn.execute = AsyncMock()
    _run(dbmod.persist_judge_named_seed(conn, _sep(12), "LNG export", ["BBB", "CCC"], "why"))
    sql, *args = conn.execute.call_args.args
    assert "ON CONFLICT (run_date, name)" in sql and "WHERE mi_theme_candidates_shadow.source = $5" in sql
    assert args[-1] == "judge_named" and args[1] == "LNG export"


def test_the_dedupe_is_a_forever_set_over_the_candidate_event():
    import inspect
    src = inspect.getsource(dbmod.get_judge_named_surfaced_keys)
    assert "split_part" in src and "JUDGE_NAMED_CANDIDATE_EVENT" in src
    assert "NOW() -" not in src, "forever by design: a 3rd/4th ticker must never re-page"


@pytest.mark.asyncio
async def test_the_button_resolves_a_judge_named_seed_through_the_same_promote_path(monkeypatch):
    """END TO END: the seed row (source 'judge_named') is what the existing tpromo: button
    resolves, and the promotion call is the SAME promote_candidate_by_name the typed
    /promotetheme uses — no second creation path exists."""
    from agents.market_intelligence import theme_engine as te
    from agents.market_intelligence.agent import MarketIntelligenceAgent
    seed = {"name": "LNG export", "tickers": ["BBB", "CCC", "DDD"], "thesis": "t", "source": "judge_named"}
    monkeypatch.setattr(dbmod, "get_shadow_theme_candidates", AsyncMock(return_value=[seed]))
    promote = AsyncMock(return_value={"status": "promoted", "name": "LNG export",
                                      "tickers": seed["tickers"], "n_members": 3, "canonicalized": False})
    monkeypatch.setattr(te, "promote_candidate_by_name", promote)
    kb = ts.build_synthesis_keyboard([{"name": seed["name"]}])
    short_id = kb["inline_keyboard"][0][0]["callback_data"].split(":", 1)[1]

    class _Agent:
        def _ok(self, request, *, result):
            return SimpleNamespace(success=True, result=result, error=None)

        def _error(self, request, error):
            return SimpleNamespace(success=False, result=None, error=error)

    req = MagicMock()
    req.task = f"/promotetheme_id {short_id}"
    resp = await MarketIntelligenceAgent._handle_promotetheme_id(_Agent(), req)
    promote.assert_awaited_once()
    assert promote.await_args.args[0] == "LNG export"
    assert "✅ Promoted" in resp.result


def test_the_nightly_job_surfaces_after_extracting_and_is_no_longer_documented_as_silent():
    src = (_REPO / "agents" / "market_intelligence" / "scheduler.py").read_text()
    start = src.index("async def _judge_named_themes_extract_job")
    body = src[start:src.index("\nasync def ", start + 10)]
    assert "extract_pending" in body and "surface_new_candidates" in body
    assert body.index("extract_pending(") < body.index("surface_new_candidates(")
    census = next(line for line in src.splitlines() if '"judge_named_themes_extract",' in line)
    assert "SILENT" not in census and "RECORDS ONLY" not in census
    assert "never creates a theme" in census.lower()


def test_the_runner_has_a_zero_dollar_surface_preview():
    src = (_REPO / "scripts" / "judge_named_themes_651.py").read_text()
    assert "--surface" in src and "--dry-run" in src and "surface_new_candidates" in src


# ════════════════════════════════════════════════════════════════════════════════════
# 8. MEMBERSHIP match (2026-12-03) — NET/NTSK "cybersecurity sector rally" false page

def _mhist(*items):
    """(name, date, [tickers]) -> history rows WITH members."""
    return [{"name": n, "theme_date": d, "tickers": t} for n, d, t in items]


_CYBER = "Network Security & Zero-Trust Edge"


def _cyber_rows():
    return [
        {"ticker": "NTSK", "alert_date": _D(2026, 11, 19), "canonical_key": "cybersecurity-sector-rally",
         "group_name": "cybersecurity sector rally", "evidence": "x", "judge_says_untracked": True},
        {"ticker": "NET", "alert_date": _D(2026, 12, 3), "canonical_key": "cybersecurity-sector-rally",
         "group_name": "cybersecurity sector rally", "evidence": "y", "judge_says_untracked": True},
    ]


def test_membership_matches_when_names_share_nothing():
    hist = _mhist((_CYBER, _D(2026, 9, 1), ["CRWD", "PANW"]),
                  (_CYBER, _D(2026, 11, 20), ["NET", "NTSK", "CRWD", "PANW", "ZS"]),
                  ("Korean Financial Sector Recovery", _D(2026, 7, 22), ["KB", "SHG"]))
    g = jnt.lead_time_report(_cyber_rows(), hist)["groups"][0]
    assert g["verdict"] == "already_existed"
    assert g["match"]["rule"] == "members" and g["match"]["theme_name"] == _CYBER
    assert g["match"]["shared_tickers"] == ["NET", "NTSK"]
    assert g["match"]["theme_first_date"] == _D(2026, 9, 1)   # first-ever date stays the anchor
    assert "[members]" in jnt.format_report(jnt.lead_time_report(_cyber_rows(), hist))


def test_membership_is_case_insensitive_and_beats_name():
    rows = [_row("AAA", 1, "ai-data-center-power"), _row("BBB", 4, "ai-data-center-power")]
    hist = _mhist(("AI Data Center Power", _D(2026, 8, 1), ["zzz"]),
                  ("Grid Buildout", _D(2026, 8, 2), ["aaa", "bbb", "ccc"]))
    g = jnt.lead_time_report(rows, hist)["groups"][0]
    assert g["match"]["rule"] == "members" and g["match"]["theme_name"] == "Grid Buildout"


def test_name_only_match_still_works_without_members():
    rows = [_row("AAA", 1, "ai-data-center-power"), _row("BBB", 4, "AI data center power")]
    hist = _history(("AI Data Center Power", _D(2026, 8, 15)))
    g = jnt.lead_time_report(rows, hist)["groups"][0]
    assert g["match"]["rule"] == "name"


def test_tickers_in_different_themes_stay_unmatched_and_near_misses_show_shared():
    hist = _mhist(("Theme One", _D(2026, 11, 20), ["NET", "AAPL"]),
                  ("Theme Two", _D(2026, 11, 20), ["NTSK", "MSFT"]),
                  ("Korean Financial Sector Recovery", _D(2026, 7, 22), ["KB"]))
    g = jnt.lead_time_report(_cyber_rows(), hist)["groups"][0]
    assert g["verdict"] == "never_matched"
    assert {m["theme_name"] for m in g["near_misses"][:2]} == {"Theme One", "Theme Two"}
    assert all(m["shared_tickers"] for m in g["near_misses"][:2])


def test_membership_outside_window_does_not_match():
    hist = _mhist((_CYBER, _D(2026, 10, 1), ["NET", "NTSK"]))   # >7d before first naming
    assert jnt.lead_time_report(_cyber_rows(), hist)["groups"][0]["verdict"] == "never_matched"


def test_membership_needs_half_of_the_group():
    rows = [_row(t, d, "big-group") for t, d in
            (("AA", 1), ("BB", 2), ("CC", 3), ("DD", 4), ("EE", 5))]
    hist = _mhist(("Other", _D(2026, 8, 3), ["AA", "BB"]))      # 2 of 5 < half
    assert jnt.lead_time_report(rows, hist)["groups"][0]["verdict"] == "never_matched"


def test_member_matched_group_with_nothing_theme_sized_stays_silent_and_is_never_reseeded(monkeypatch):
    """Scenario "matched, nothing theme-sized today" (2026-12-03 rewrite of the old "matched =
    never paged" pin): one event name on the day and 2 named in all is not theme-sized, so no
    page of any kind goes out and no seed is written — and the audit row says why."""
    hist = _mhist((_CYBER, _D(2026, 9, 1), ["NET", "NTSK", "CRWD"]),
                  (_CYBER, _D(2026, 11, 20), ["NET", "NTSK", "CRWD"]))
    for surfaced in (frozenset(), frozenset({"cybersecurity-sector-rally"})):
        events = _surface_fixture(monkeypatch, _cyber_rows(), hist, surfaced=surfaced)
        out = asyncio.run(jnt.surface_new_candidates(today=_D(2026, 12, 3)))
        assert out["n_fired"] == 0 and out["n_refreshed"] == 0 and out["n_matched"] == 1
        assert not [e for e in events if e[0] in ("send", "seed", "page")]
        audit = [e for e in events if e[0] == "audit"][-1]
        assert "[members]" in audit[3]
        assert "silent" in audit[3] and "nothing theme-sized" in audit[3]


# ════════════════════════════════════════════════════════════════════════════════════
# 9. SCENARIO PAGES (2026-12-03) — which page a judge-named group gets, by how much of the
#    theme moved that day; add / rename / sub-theme only on his tap (judge_named_press)

_FIX = json.loads((_REPO / "tests" / "fixtures" / "651_same_event_1203.json").read_text())
_D1203 = _D(2026, 12, 3)
_QUANTUM = "Quantum Computing Hardware Pure-Plays"
_CYBER16 = ["RBRK", "CHKP", "OKTA", "ATEN", "PANW", "RDWR", "CRWD", "TENB", "QLYS", "SAIL",
            "S", "NET", "RPD", "NTSK", "ZS", "VRNS"]
# FIXTURE prices, NOT the real 12-03 closes (the prod read was not available when this was
# written): 9 of the 16 members count as moved — NET and CRWD as event names, 7 more up 3%+.
_PCT_RALLY = {"NET": 9.8, "CRWD": 5.6, "PANW": 4.9, "ZS": 4.4, "OKTA": 4.1, "S": 3.9, "QLYS": 3.6,
              "SAIL": 3.4, "NTSK": 3.2, "RBRK": 2.1, "TENB": 1.8, "VRNS": 1.2, "CHKP": 0.9,
              "RPD": 0.4, "ATEN": -0.3, "RDWR": -0.8,
              "FFIV": 4.7, "FTNT": 5.2, "QNT": 11.3, "IONQ": 8.9, "RGTI": 10.4}
# Same day, but only the two event names + PANW moved: 3 of 16.
_PCT_NARROW = {**{t: 0.4 for t in _CYBER16}, "NET": 9.8, "CRWD": 5.6, "PANW": 4.9,
               "FFIV": 4.7, "FTNT": 5.2, "QNT": 11.3, "IONQ": 8.9, "RGTI": 10.4}
_LIVE_1203 = {_CYBER: _CYBER16, _QUANTUM: ["INFQ", "RGTI", "IONQ", "QBTS"]}


def _hist_1203():
    return _mhist((_CYBER, _D(2026, 9, 1), _CYBER16), (_CYBER, _D(2026, 12, 2), _CYBER16),
                  (_QUANTUM, _D(2026, 11, 28), ["INFQ", "RGTI", "IONQ", "QBTS"]))


def _real_news(monkeypatch):
    """The real 12-03 gap-board rows; rarity from the fixture's prior-90-day document counts."""
    monkeypatch.setattr(jnt, "background_doc_freq",
                        lambda rows: (_FIX["background_df"], _FIX["background_n"]))
    return {_D1203: [dict(r) for r in _FIX["rows"]]}


def _g(rows, key=None):
    gs = jnt.recurring_groups(rows, min_tickers=1)
    return gs[0] if key is None else next(g for g in gs if g["key"] == key)


def _named(key, *pairs, name=None):
    """(ticker, date) pairs -> recorded rows for one key."""
    return [{"ticker": t, "alert_date": d, "canonical_key": key, "group_name": name or key,
             "evidence": f"{t} moved with {name or key}", "judge_says_untracked": None}
            for t, d in pairs]


def _classify(group, *, today=_D1203, same_news=(), match=None, live_match="same", echo=False,
              live=None, pct=None):
    live = live if live is not None else {}
    return jnt.classify_group(
        group, today=today, same_news=list(same_news), match_name=match,
        match_live_name=(match if live_match == "same" else live_match), echo=echo,
        live_themes=live, pct=pct or {})


def test_theme_sized_bar_is_the_engines_promote_bar_and_the_member_cap_is_its_own():
    from agents.market_intelligence import theme_engine as te
    assert jnt.THEME_SIZED_MIN == te._PROMOTE_MIN_MEMBERS
    assert jnt.MAX_THEME_MEMBERS == te.MAX_THEME_STOCKS


# ── the same-event matcher (widening the stock list) ──

def test_matcher_on_the_real_1203_rows_finds_the_six_named_and_none_of_the_silent_five():
    assert len(_FIX["rows"]) == 23
    for seeds in (["NET"], ["NET", "NTSK"]):
        got = jnt.same_event_names(seeds, _FIX["rows"], _FIX["background_df"], _FIX["background_n"])
        assert sorted(e["ticker"] for e in got) == ["CRWD", "FFIV", "FTNT", "IONQ", "QNT", "RGTI"]
        assert all(e["seed"] == "NET" and len(e["shared"]) >= 3 for e in got)
        assert not {e["ticker"] for e in got} & {"NTSK", "SAIL", "QLYS", "OKTA", "QBTS"}
    # NTSK's own row (earnings) carries nothing the others share
    assert jnt.same_event_names(["NTSK"], _FIX["rows"], _FIX["background_df"], _FIX["background_n"]) == []


def test_matcher_returns_nothing_for_a_single_name_event():
    day = [{"ticker": "AAA", "news_summary": "Zorbitol phase three readout crushed the placebo arm",
            "claude_analysis": "zorbitol approval path cleared"},
           {"ticker": "BBB", "news_summary": "Quarterly revenue beat and guidance raise", "claude_analysis": ""}]
    assert jnt.same_event_names(["AAA"], day, {}, 400) == []


def test_matcher_rarity_bar_is_two_rows_or_one_and_a_half_percent():
    words = "zorbitol quantaflux nebulon"
    day = [{"ticker": "AAA", "news_summary": words, "claude_analysis": ""},
           {"ticker": "BBB", "news_summary": words, "claude_analysis": ""}]
    # a token in 5% of 400 background rows (20) is not rare: nothing left to share
    common = {"zorbitol": 20, "quantaflux": 20, "nebulon": 20}
    assert jnt.same_event_names(["AAA"], day, common, 400) == []
    # 1.5% of 400 = 6 rows: at the bar it is still rare
    assert [e["ticker"] for e in jnt.same_event_names(["AAA"], day, dict.fromkeys(common, 6), 400)] == ["BBB"]
    # a background under 134 rows uses the 2-row floor (1.5% of 133 rounds down to 1)
    assert [e["ticker"] for e in jnt.same_event_names(["AAA"], day, dict.fromkeys(common, 2), 100)] == ["BBB"]
    assert jnt.same_event_names(["AAA"], day, dict.fromkeys(common, 3), 100) == []


def test_matcher_needs_three_shared_rare_words_with_one_seed_and_caps_the_list():
    seed = {"ticker": "AAA", "news_summary": "zorbitol quantaflux nebulon", "claude_analysis": ""}
    two = {"ticker": "BBB", "news_summary": "zorbitol quantaflux only", "claude_analysis": ""}
    assert jnt.same_event_names(["AAA"], [seed, two], {}, 400) == []
    many = [seed] + [{"ticker": f"T{i:02d}", "news_summary": "zorbitol quantaflux nebulon",
                      "claude_analysis": ""} for i in range(20)]
    assert len(jnt.same_event_names(["AAA"], many, {}, 400)) == jnt.SAME_EVENT_CAP


# ── event labels and the rename offer ──

def test_event_labels_are_told_from_durable_names():
    assert jnt.is_event_label("cybersecurity sector rally") is True
    assert jnt.is_event_label("chip stocks sell off") is True
    assert jnt.is_event_label("AI server upgrades") is True
    assert jnt.is_event_label("post-quantum cryptography") is False
    assert jnt.is_event_label("Korean Financial Sector Recovery") is False   # "recovery" is durable


def test_rename_is_offered_only_for_a_durable_name_that_can_work():
    live = [_CYBER, "LNG Export"]
    assert jnt.rename_offer("cybersecurity sector rally", _CYBER, jnt.BUCKET_SAME_MOVE, live) == (
        False, "event-style name")
    assert jnt.rename_offer("cybersecurity", _CYBER, jnt.BUCKET_SAME_MOVE, live) == (False, "one-word name")
    assert jnt.rename_offer("Cybersecurity & Zero-Trust Platforms", _CYBER, jnt.BUCKET_SAME_MOVE, live) == (True, "")
    # operator ruling 2026-12-03 R3: a durable name is offered on a new-driver page too; an
    # event label is not, on either page
    assert jnt.rename_offer("post-quantum cryptography", _CYBER, jnt.BUCKET_SUB_DRIVER, live) == (True, "")
    assert jnt.rename_offer("AI server upgrades", _CYBER, jnt.BUCKET_SUB_DRIVER, live) == (
        False, "event-style name")
    # never offered where it cannot work, whatever the toggle says
    assert jnt.rename_offer("network security zero-trust edge", _CYBER, jnt.BUCKET_SAME_MOVE, live)[0] is False
    assert jnt.rename_offer("lng export", _CYBER, jnt.BUCKET_SAME_MOVE, live) == (False, "already a live theme")
    assert jnt.rename_offer("x" * 81 + " platforms", _CYBER, jnt.BUCKET_SAME_MOVE, live)[0] is False


def test_with_the_toggle_off_every_matched_page_offers_the_rename(monkeypatch):
    """The toggle (ruled kept ON 2026-12-03, R3): flipped off, the rename is offered on event
    labels too — still never where it cannot work."""
    monkeypatch.setattr(jnt, "RENAME_HIDE_EVENT_LABELS", False)
    assert jnt.rename_offer("cybersecurity sector rally", _CYBER, jnt.BUCKET_SAME_MOVE, [_CYBER])[0] is True
    assert jnt.rename_offer("post-quantum cryptography", _CYBER, jnt.BUCKET_SUB_DRIVER, [_CYBER])[0] is True
    assert jnt.rename_offer(_CYBER, _CYBER, jnt.BUCKET_SAME_MOVE, [_CYBER])[0] is False


# ── classification (pure) ──

def _pqc_rows():
    """The 12-03 shape under a DURABLE name: the same tickers and dates as `_cyber_rows`."""
    return [dict(r, canonical_key="post-quantum-cryptography", group_name="post-quantum cryptography")
            for r in _cyber_rows()]


def test_1203_rally_is_the_same_move_and_three_of_sixteen_is_a_narrow_driver():
    w = ["RGTI", "CRWD", "FFIV", "FTNT", "IONQ", "QNT"]
    for rows in (_cyber_rows(), _pqc_rows()):
        rally = _classify(_g(rows), same_news=w, match=_CYBER, live=_LIVE_1203, pct=_PCT_RALLY)
        assert rally["bucket"] == jnt.BUCKET_SAME_MOVE and rally["theme"] == _CYBER
        assert (rally["participation"]["n_moved"], rally["participation"]["n_priced"]) == (9, 16)
    narrow = _classify(_g(_pqc_rows()), same_news=w, match=_CYBER, live=_LIVE_1203, pct=_PCT_NARROW)
    assert narrow["bucket"] == jnt.BUCKET_SUB_DRIVER and narrow["theme"] == _CYBER
    assert narrow["participation"]["n_moved"] == 3


def test_an_event_label_group_is_never_a_sub_driver_however_few_members_moved():
    """Review fix 2026-12-03 — THE triggering case. 'cybersecurity sector rally' claims the
    theme moved; as built, 3 of 16 closing up 3%+ paged a SUB-THEME PROMOTE named after one
    day's move — the outcome he ruled out (it would duplicate the theme). It is the rally page,
    with the honest count."""
    w = ["RGTI", "CRWD", "FFIV", "FTNT", "IONQ", "QNT"]
    dec = _classify(_g(_cyber_rows()), same_news=w, match=_CYBER, live=_LIVE_1203, pct=_PCT_NARROW)
    assert dec["bucket"] == jnt.BUCKET_SAME_MOVE and dec["theme"] == _CYBER
    assert dec["participation"]["n_moved"] == 3 and "a day's move" in dec["reason"]


def test_a_narrow_driver_whose_name_carries_an_event_word_keeps_its_sub_theme_page():
    """The other direction (ruling 2): an event word alone does not make a group 'the sector's
    day' — two durable words ('AI server upgrades') is a narrower story and keeps its promote."""
    assert jnt.is_sector_day_label("cybersecurity sector rally") is True
    assert jnt.is_sector_day_label("Nvidia earnings") is True
    assert jnt.is_sector_day_label("AI server upgrades") is False
    assert jnt.is_sector_day_label("post-quantum cryptography") is False
    rows = [dict(r, canonical_key="ai-server-upgrades", group_name="AI server upgrades") for r in _cyber_rows()]
    w = ["RGTI", "CRWD", "FFIV", "FTNT", "IONQ", "QNT"]
    dec = _classify(_g(rows), same_news=w, match=_CYBER, live=_LIVE_1203, pct=_PCT_NARROW)
    assert dec["bucket"] == jnt.BUCKET_SUB_DRIVER and dec["participation"]["n_moved"] == 3


def test_post_quantum_inside_cyber_is_a_sub_driver_of_cyber():
    rows = _named("post-quantum-cryptography", ("NET", _D1203), ("CRWD", _D1203), ("LAES", _D1203),
                  name="post-quantum cryptography")
    flat = {t: 0.2 for t in _CYBER16} | {"NET": 6.0, "CRWD": 4.0, "LAES": 30.0}
    dec = _classify(_g(rows), match=_CYBER, live=_LIVE_1203, pct=flat)
    assert dec["bucket"] == jnt.BUCKET_SUB_DRIVER and dec["theme"] == _CYBER
    assert dec["sets"]["G"] == {"NET", "CRWD", "LAES"}          # the seed = every event name


def test_an_echo_of_our_own_theme_name_is_never_a_sub_driver():
    rows = _named("network-security-zero-trust-edge", ("NET", _D1203), ("CRWD", _D1203), ("ZS", _D1203))
    dec = _classify(_g(rows), match=_CYBER, echo=True, live=_LIVE_1203, pct=_PCT_NARROW)
    assert dec["bucket"] == jnt.BUCKET_SAME_MOVE
    assert dec["participation"]["share"] < jnt.SAME_MOVE_SHARE


def test_matched_with_one_event_name_is_silent_with_the_reason():
    dec = _classify(_g(_cyber_rows()), match=_CYBER, live=_LIVE_1203, pct=_PCT_RALLY)
    assert dec["bucket"] == jnt.BUCKET_SILENT
    assert "nothing theme-sized" in dec["reason"] and _CYBER in dec["reason"]


def test_one_name_from_the_judge_still_finds_the_theme_in_motion():
    """Only NET named; the news gives 7 event names; cyber holds 2 of them and most of it
    moved; no other theme holds any -> the rally page for cyber, by the theme-in-motion rule."""
    g = _g(_named("cybersecurity-sector-rally", ("NET", _D1203)))
    dec = _classify(g, same_news=["RGTI", "CRWD", "FFIV", "FTNT", "IONQ", "QNT"],
                    live={_CYBER: _CYBER16}, pct=_PCT_RALLY)
    assert dec["bucket"] == jnt.BUCKET_SAME_MOVE and dec["theme"] == _CYBER
    assert "theme in motion" in dec["reason"]


def test_one_name_from_the_judge_and_four_in_the_news_with_no_theme_is_a_promote_page():
    g = _g(_named("humanoid-robot", ("AAA", _D1203)))
    dec = _classify(g, same_news=["BBB", "CCC", "DDD"])
    assert dec["bucket"] == jnt.BUCKET_NONE and dec["gated"] is True
    assert dec["sets"]["G"] == {"AAA", "BBB", "CCC", "DDD"}
    # ... and with fewer than 3 event names a one-name key says nothing
    assert _classify(g, same_news=["BBB"])["bucket"] == jnt.BUCKET_SILENT


def test_a_group_across_two_themes_that_did_not_move_is_a_spans_page():
    g = _g(_named("post-quantum", ("AA", _D1203), ("BB", _D1203), ("CC", _D1203), ("DD", _D1203)))
    live = {"Theme A": ["AA", "BB", "A3", "A4", "A5", "A6"], "Theme B": ["CC", "DD", "B3", "B4", "B5", "B6"]}
    flat = {t: 0.1 for m in live.values() for t in m}
    dec = _classify(g, live=live, pct=flat)
    assert dec["bucket"] == jnt.BUCKET_SPANS
    assert [n for n, tk in dec["held"] if len(tk) >= 2] == ["Theme A", "Theme B"]


def test_a_match_on_a_retired_theme_is_its_own_page():
    g = _g(_named("lng-export", ("AA", _D1203), ("BB", _D1203), ("CC", _D1203)))
    dec = _classify(g, match="LNG Export", live_match=None)
    assert dec["bucket"] == jnt.BUCKET_RETIRED and dec["theme"] == "LNG Export"


def test_under_seventy_percent_priced_is_deferred_not_judged():
    g = _g(_cyber_rows())
    w = ["CRWD", "FFIV", "FTNT"]
    eleven = {t: _PCT_RALLY[t] for t in _CYBER16[:11]}                 # 11 of 16 = 69%
    assert _classify(g, same_news=w, match=_CYBER, live=_LIVE_1203, pct=eleven)["bucket"] == jnt.BUCKET_DEFERRED
    twelve = {t: _PCT_RALLY[t] for t in _CYBER16[:12]}                 # 75%
    assert _classify(g, same_news=w, match=_CYBER, live=_LIVE_1203, pct=twelve)["bucket"] != jnt.BUCKET_DEFERRED


def test_the_page_window_is_three_days_inclusive():
    """A Friday naming deferred for prices lands on Monday — day 3 must still page."""
    fri = _D(2026, 11, 27)
    g = _g(_named("cybersecurity-sector-rally", ("NET", fri), ("CRWD", fri), ("ZS", fri)))
    kw = dict(match=_CYBER, live=_LIVE_1203, pct=_PCT_RALLY)
    assert _classify(g, today=fri + _dt.timedelta(days=3), **kw)["bucket"] == jnt.BUCKET_SAME_MOVE
    assert _classify(g, today=fri + _dt.timedelta(days=4), **kw)["bucket"] == jnt.BUCKET_SILENT


def test_reaching_three_names_counts_only_on_the_day_it_happens():
    d1, d2, d3 = _D(2026, 11, 20), _D(2026, 11, 25), _D1203
    third = jnt.group_day_sets(_g(_named("k", ("AA", d1), ("BB", d2), ("CC", d3))))
    assert jnt.is_theme_sized(third)
    fourth = jnt.group_day_sets(_g(_named("k", ("AA", d1), ("BB", d1), ("CC", d2), ("DD", d3))))
    assert not jnt.is_theme_sized(fourth)          # it was already 3 before D; one new name today


# ── the add list ──

def test_add_list_keeps_only_names_that_can_be_added_and_respects_the_member_cap():
    live = {_CYBER: _CYBER16, _QUANTUM: ["IONQ", "RGTI"]}
    vis = {t: {"close": 50.0, "adv_dollar": 5e7} for t in ("FFIV", "FTNT", "QNT", "EXCL", "COOL", "X1", "X2", "X3")}
    vis["THIN"] = {"close": 6.0, "adv_dollar": 5e7}                    # below the leaders floor
    add, where = jnt.addable_names(
        _CYBER, _CYBER16, ["FFIV", "IONQ", "EXCL", "COOL", "PENNY", "THIN", "FTNT", "QNT", "X1", "X2", "X3", "NET"],
        live_themes=live, exclusions={_CYBER: {"EXCL"}}, cooldowns={("COOL", _CYBER)}, visibility=vis)
    assert add == ["FFIV", "FTNT", "QNT", "X1"]                        # 16 members + 4 = the cap of 20
    assert where["IONQ"] == "in " + _QUANTUM
    assert "excluded" in where["EXCL"] and "cooldown" in where["COOL"]
    assert where["PENNY"] == "not scored" and where["THIN"] == "below the leaders floor"
    assert "at 20 members" in where["X2"] and "NET" not in where       # a member is never offered


# ── end to end through the nightly surface ──

def _sends(events):
    return [e for e in events if e[0] == "send"]


def _buttons(send):
    kb = send[2].get("reply_markup") or {"inline_keyboard": []}
    return [btn for row in kb["inline_keyboard"] for btn in row]


def test_1203_net_ntsk_pages_rally_inside_our_theme_with_add_buttons_and_no_promote(monkeypatch):
    events = _surface_fixture(monkeypatch, _cyber_rows(), _hist_1203(), live=_LIVE_1203,
                              news=_real_news(monkeypatch), pct={_D1203: _PCT_RALLY})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["n_fired"] == 1 and out["fired"][0]["bucket"] == jnt.BUCKET_SAME_MOVE
    send = _sends(events)[0]
    text = send[1]
    assert "Rally inside our theme: Network Security &amp; Zero-Trust Edge" in text
    assert "9 of 16 members moved on 12-03" in text
    for tk in _CYBER16 + ["FFIV", "FTNT", "QNT", "IONQ", "RGTI"]:
        assert tk in text
    assert "in " + _QUANTUM in text and "No promote button" in text
    assert "|" not in text and "<pre>" in text                 # monospace block, never a pipe table
    btns = _buttons(send)
    assert [b["text"] for b in btns[:3]] == ["➕ Add FFIV", "➕ Add FTNT", "➕ Add QNT"]
    assert btns[3]["callback_data"].endswith(".a") and "Add all 3" in btns[3]["text"]
    assert len(btns) == 4                                       # no promote, no rename (event label)
    assert all(b["callback_data"].startswith("tpromo:add.101.") for b in btns)
    # the page row is written before the send and marked sent after; no seed, no theme write
    kinds = [e[0] for e in events]
    assert kinds.index("page") < kinds.index("send") < kinds.index("sent")
    assert "seed" not in kinds
    page = next(e for e in events if e[0] == "page")[1]
    assert page["bucket"] == jnt.BUCKET_SAME_MOVE and page["theme_name"] == _CYBER
    assert page["add_tickers"] == ["FFIV", "FTNT", "QNT"] and page["rename_to"] is None
    assert page["trigger_date"] == _D1203 and re.fullmatch(r"[0-9a-f]{16}", page["token"])
    # a rally page is NOT the forever-dedupe candidate event
    audits = [e for e in events if e[0] == "audit"]
    assert not [e for e in audits if e[1] == dbmod.JUDGE_NAMED_CANDIDATE_EVENT]
    assert [e for e in audits if e[1] == dbmod.JUDGE_NAMED_PAGE_EVENT]
    assert "same_move PAGED P=9/16" in audits[-1][3]


def test_1203_with_three_of_sixteen_moving_still_pages_the_rally_with_no_promote(monkeypatch):
    """Whatever the real 12-03 closes turn out to be, the NET/NTSK page reads as ruled."""
    events = _surface_fixture(monkeypatch, _cyber_rows(), _hist_1203(), live=_LIVE_1203,
                              news=_real_news(monkeypatch), pct={_D1203: _PCT_NARROW})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["n_fired"] == 1 and out["fired"][0]["bucket"] == jnt.BUCKET_SAME_MOVE
    text = _sends(events)[0][1]
    assert "Rally inside our theme: Network Security &amp; Zero-Trust Edge" in text
    assert "3 of 16 members moved on 12-03" in text and "No promote button" in text
    btns = _buttons(_sends(events)[0])
    assert btns and all(b["callback_data"].startswith("tpromo:add.101.") for b in btns)
    assert "seed" not in [e[0] for e in events]


def test_1203_with_three_of_sixteen_moving_pages_a_sub_driver_with_the_sub_theme_button(monkeypatch):
    events = _surface_fixture(monkeypatch, _pqc_rows(), _hist_1203(), live=_LIVE_1203,
                              news=_real_news(monkeypatch), pct={_D1203: _PCT_NARROW})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["fired"][0]["bucket"] == jnt.BUCKET_SUB_DRIVER
    send = _sends(events)[0]
    assert "New driver inside Network Security &amp; Zero-Trust Edge" in send[1]
    assert "3 of 16 members of the theme moved" in send[1]
    btns = _buttons(send)
    assert btns[0]["callback_data"].startswith("tpromo:sub.101.") and "sub-theme" in btns[0]["text"]
    # operator ruling 2026-12-03 R3: a durable name offers the rename on the new-driver page too
    assert len(btns) == 2 and btns[1]["callback_data"].startswith("tpromo:ren.101.")
    assert "Rename our theme to post-quantum cryptography" in btns[1]["text"]
    assert "applied at the next theme run" in send[1]
    page = next(e for e in events if e[0] == "page")[1]
    assert page["rename_to"] == "post-quantum cryptography" and page["add_tickers"] == []
    seed = next(e for e in events if e[0] == "seed")
    assert seed[3] == sorted({"NET", "NTSK", "CRWD", "FFIV", "FTNT", "IONQ", "QNT", "RGTI"})
    assert "narrower driver inside" in seed[4]
    # a sub-driver page is a promote page: forever-by-key, like the original one
    assert [e for e in events if e[0] == "audit" and e[1] == dbmod.JUDGE_NAMED_CANDIDATE_EVENT]


def test_ruling_r3_a_new_driver_page_hides_the_rename_for_an_event_label(monkeypatch):
    """R3 (2026-12-03): the rename shows on new-driver pages, but never for an event-style
    name — 'AI server upgrades' (an event word, two durable words: still a narrow driver)."""
    rows = [dict(r, canonical_key="ai-server-upgrades", group_name="AI server upgrades")
            for r in _cyber_rows()]
    events = _surface_fixture(monkeypatch, rows, _hist_1203(), live=_LIVE_1203,
                              news=_real_news(monkeypatch), pct={_D1203: _PCT_NARROW})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["fired"][0]["bucket"] == jnt.BUCKET_SUB_DRIVER
    send = _sends(events)[0]
    btns = _buttons(send)
    assert len(btns) == 1 and btns[0]["callback_data"].startswith("tpromo:sub.101.")
    assert "No rename offered (event-style name)." in send[1]
    assert next(e for e in events if e[0] == "page")[1]["rename_to"] is None


def test_a_one_name_key_with_four_news_names_and_no_theme_pages_with_the_widened_seed(monkeypatch):
    day = [{"ticker": t, "news_summary": "zorbitol quantaflux nebulon humanoid", "claude_analysis": ""}
           for t in ("AAA", "BBB", "CCC", "DDD")]
    events = _surface_fixture(monkeypatch, _named("humanoid-robot", ("AAA", _D1203), name="humanoid robots"),
                              [], news={_D1203: day}, pct={_D1203: {"AAA": 12.0, "BBB": 7.0}},
                              visibility={"AAA": {"close": 40.0, "adv_dollar": 9e7}})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["n_recurring"] == 0 and out["n_fired"] == 1      # the report's counts do not move
    send = _sends(events)[0]
    assert "no theme of ours matches" in send[1] and "One day so far." in send[1]
    assert "Tap below to create it as a live theme (4 members)" in send[1]
    assert "not scored" in send[1]                               # BBB/CCC/DDD: the engine cannot see them
    seed = next(e for e in events if e[0] == "seed")
    assert seed[2] == "humanoid robots" and seed[3] == ["AAA", "BBB", "CCC", "DDD"]
    assert _buttons(send)[0]["callback_data"] == (
        f"{ts.PROMOTE_CALLBACK_PREFIX}{ts.theme_candidate_short_id('humanoid robots')}")


def test_one_name_keys_stay_silent_when_his_toggle_is_off(monkeypatch):
    monkeypatch.setattr(jnt, "PAGE_ONE_NAME_KEYS", False)
    day = [{"ticker": t, "news_summary": "zorbitol quantaflux nebulon", "claude_analysis": ""}
           for t in ("AAA", "BBB", "CCC", "DDD")]
    events = _surface_fixture(monkeypatch, _named("humanoid-robot", ("AAA", _D1203)), [], news={_D1203: day})
    assert asyncio.run(jnt.surface_new_candidates(today=_D1203))["n_fired"] == 0
    assert not _sends(events)


def test_a_retired_match_pages_under_the_groups_own_name(monkeypatch):
    rows = _named("lng-export", ("AA", _D1203), ("BB", _D1203), ("CC", _D1203), name="LNG exporters")
    hist = _mhist(("LNG Export", _D(2026, 11, 27), ["AA", "BB", "ZZ"]))     # in the match window; not live now
    events = _surface_fixture(monkeypatch, rows, hist, live={"Other": ["QQ"]})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["fired"][0]["bucket"] == jnt.BUCKET_RETIRED
    send = _sends(events)[0]
    assert "New move in a group we retired: LNG Export (last live 2026-11-27)" in send[1]
    assert next(e for e in events if e[0] == "seed")[2] == "LNG exporters"   # never the retired name


def test_prices_not_in_defers_without_a_page_row_and_pages_the_next_night(monkeypatch):
    kw = dict(live=_LIVE_1203)
    events = _surface_fixture(monkeypatch, _cyber_rows(), _hist_1203(), news=_real_news(monkeypatch),
                              pct={_D1203: {"NET": 9.8}}, **kw)
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["n_fired"] == 0 and out["n_deferred"] == 1
    assert not [e for e in events if e[0] in ("send", "page", "seed")]
    assert "deferred: prices" in [e for e in events if e[0] == "audit"][-1][3]
    events = _surface_fixture(monkeypatch, _cyber_rows(), _hist_1203(), news=_real_news(monkeypatch),
                              pct={_D1203: _PCT_RALLY}, **kw)
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203 + _dt.timedelta(days=1)))
    assert out["n_fired"] == 1 and out["fired"][0]["bucket"] == jnt.BUCKET_SAME_MOVE


def test_first_run_after_deploy_pages_nothing_from_history(monkeypatch):
    """30 old matched groups + 10 old one-name keys whose day had 3-name news: zero pages."""
    old = _D(2026, 10, 1)
    rows, hist, live, news = [], [], {}, {old: []}
    for i in range(30):
        tks = [f"M{i}A", f"M{i}B", f"M{i}C"]
        rows += _named(f"matched-group-{i}", *[(t, old) for t in tks])
        hist += _mhist((f"Theme {i}", old, tks + [f"M{i}D"]))
        live[f"Theme {i}"] = tks + [f"M{i}D"]
    for i in range(10):
        rows += _named(f"single-key-{i}", (f"S{i}A", old))
        news[old] += [{"ticker": t, "news_summary": f"zorb{i} quanta{i} nebu{i}", "claude_analysis": ""}
                      for t in (f"S{i}A", f"S{i}B", f"S{i}C")]
    events = _surface_fixture(monkeypatch, rows, hist, live=live, news=news,
                              pct={old: {t: 9.0 for m in live.values() for t in m}})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["n_fired"] == 0 and out["n_recurring"] == 30 and out["n_matched"] == 30
    assert not [e for e in events if e[0] in ("send", "page", "seed")]


def _page(key, day, bucket=None, theme=_CYBER, add=(), pid=7):
    return {"id": pid, "group_key": key, "trigger_date": day, "bucket": bucket or jnt.BUCKET_SAME_MOVE,
            "theme_name": theme, "seed_name": None, "event_tickers": [], "add_tickers": list(add),
            "sent_at": "sent"}


def test_two_keys_on_one_theme_the_same_day_make_one_page(monkeypatch):
    rows = _cyber_rows() + _named("zero-trust-rally", ("ZS", _D1203), ("OKTA", _D1203), ("S", _D1203))
    events = _surface_fixture(monkeypatch, rows, _hist_1203(), live=_LIVE_1203,
                              news=_real_news(monkeypatch), pct={_D1203: _PCT_RALLY})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["n_fired"] == 1 and len(_sends(events)) == 1
    assert "already paged for 2026-12-03" in [e for e in events if e[0] == "audit"][-1][3]


def test_a_theme_is_paged_again_inside_seven_days_only_for_a_never_offered_name(monkeypatch):
    earlier = _D(2026, 11, 30)
    for offered, fired in ((["FFIV", "FTNT", "QNT"], 0), (["FFIV"], 1)):
        events = _surface_fixture(
            monkeypatch, _cyber_rows(), _hist_1203(), live=_LIVE_1203, news=_real_news(monkeypatch),
            pct={_D1203: _PCT_RALLY}, pages=[_page("other-key", earlier, add=offered)])
        out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
        assert out["n_fired"] == fired, offered
    # ... and past seven days the theme pages again whatever was offered
    events = _surface_fixture(
        monkeypatch, _cyber_rows(), _hist_1203(), live=_LIVE_1203, news=_real_news(monkeypatch),
        pct={_D1203: _PCT_RALLY}, pages=[_page("other-key", _D(2026, 11, 26), add=["FFIV", "FTNT", "QNT"])])
    assert asyncio.run(jnt.surface_new_candidates(today=_D1203))["n_fired"] == 1


def test_a_key_paged_once_for_a_day_is_not_paged_again_for_that_day(monkeypatch):
    events = _surface_fixture(
        monkeypatch, _cyber_rows(), _hist_1203(), live=_LIVE_1203, news=_real_news(monkeypatch),
        pct={_D1203: _PCT_RALLY}, pages=[_page("cybersecurity-sector-rally", _D1203)])
    assert asyncio.run(jnt.surface_new_candidates(today=_D1203))["n_fired"] == 0
    assert not _sends(events)


def test_a_key_paged_as_a_rally_never_later_pages_no_theme_matches(monkeypatch):
    """The theme-in-motion rule can page an UNMATCHED 2-ticker key as a rally. When the judge
    uses the key again on a quiet day (one name, nothing theme-sized) the original trigger —
    recurring on 2+ tickers, never matched, never surfaced — would fire "no theme of ours
    matches" for the same key, contradicting the page he already got. It must not."""
    later = _D1203 + _dt.timedelta(days=10)
    # CC/DD/EE sit in no theme: Theme A holds 2 of 5 names, under half, so it is not the
    # group's live holder and the quiet day reaches the original trigger (and this guard).
    rows = _named("ai-capex-rally", ("AA", _D1203), ("BB", _D1203), ("CC", _D1203), ("DD", _D1203),
                  ("EE", _D1203), ("AA", later))
    live = {"Theme A": ["AA", "BB", "A3", "A4"]}
    events = _surface_fixture(monkeypatch, rows, [], live=live,
                              pages=[_page("ai-capex-rally", _D1203, theme="Theme A")])
    out = asyncio.run(jnt.surface_new_candidates(today=later))
    assert out["n_fired"] == 0 and not _sends(events)
    assert "already paged as a rally" in [e for e in events if e[0] == "audit"][-1][3]
    # the same holds once the naming has aged out of the page window
    events = _surface_fixture(monkeypatch, rows, [], live=live,
                              pages=[_page("ai-capex-rally", _D1203, theme="Theme A")])
    assert asyncio.run(jnt.surface_new_candidates(today=later + _dt.timedelta(days=5)))["n_fired"] == 0
    # without that earlier page the original trigger still fires, as it always did
    events = _surface_fixture(monkeypatch, rows, [], live=live)
    assert asyncio.run(jnt.surface_new_candidates(today=later))["n_fired"] == 1


def test_refresh_keeps_the_page_buttons_name_and_its_widened_tickers(monkeypatch):
    rows = _named("humanoid-robot", ("AAA", _D1203), name="humanoid robots")
    prior = dict(_page("humanoid-robot", _D1203, bucket=jnt.BUCKET_NONE, theme=None),
                 seed_name="humanoid robots", event_tickers=["AAA", "BBB", "CCC", "DDD"])
    events = _surface_fixture(monkeypatch, rows, [], surfaced={"humanoid-robot"}, pages=[prior])
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203 + _dt.timedelta(days=2)))
    assert out["n_fired"] == 0 and out["n_refreshed"] == 1
    seed = next(e for e in events if e[0] == "seed")
    assert seed[2] == "humanoid robots" and seed[3] == ["AAA", "BBB", "CCC", "DDD"]


def test_a_failed_send_leaves_the_page_unsent_and_writes_no_dedupe_state(monkeypatch):
    events = _surface_fixture(monkeypatch, _cyber_rows(), _hist_1203(), live=_LIVE_1203, send_ok=False,
                              news=_real_news(monkeypatch), pct={_D1203: _PCT_RALLY})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["n_fired"] == 0 and out["n_send_failed"] == 1
    assert [e[0] for e in events if e[0] in ("page", "sent")] == ["page"]
    assert not [e for e in events if e[0] == "audit" and e[1] == dbmod.JUDGE_NAMED_PAGE_EVENT]


def test_refused_renames_are_reported_once_by_the_nightly_job(monkeypatch):
    refusals = [{"id": 4, "theme_name": _CYBER, "new_name": "Cyber Platforms", "resolved_on": _D1203,
                 "outcome": "'Cyber Platforms' is already a live theme"}]
    events = _surface_fixture(monkeypatch, [], [], refusals=refusals)
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert out["n_renames_reported"] == 1
    assert "Theme rename not applied" in _sends(events)[0][1] and "already a live theme" in _sends(events)[0][1]
    assert ("reported", [4]) in events


def test_every_button_string_fits_telegrams_64_bytes_with_a_six_digit_page_id():
    token = "f" * 16
    long = "Resilient PNT: GPS-Alternative Timing & Navigation Infrastructure"
    kbs = [
        jnt.build_page_keyboard(jnt.BUCKET_SAME_MOVE, page_id=999999, token=token, seed_name=None,
                                theme_name=long, add=[f"TK{i:03d}" for i in range(12)], rename_to=long),
        jnt.build_page_keyboard(jnt.BUCKET_SUB_DRIVER, page_id=999999, token=token, seed_name=long,
                                theme_name=long, rename_to=long),
        jnt.build_page_keyboard(jnt.BUCKET_NONE, page_id=999999, token=token, seed_name=long),
    ]
    data = [b["callback_data"] for kb in kbs for row in kb["inline_keyboard"] for b in row]
    assert len(data) == 12 + 2 + 2 + 1
    assert all(len(d.encode()) <= 64 and d.startswith("tpromo:") for d in data)
    # the plain promote stays the bare 12-hex id the existing handler resolves
    assert re.fullmatch(r"tpromo:[0-9a-f]{12}", data[-1])
    # a rally page with nothing to add and no rename carries no keyboard at all
    assert jnt.build_page_keyboard(jnt.BUCKET_SAME_MOVE, page_id=1, token=token, seed_name=None,
                                   theme_name=long) is None


# ── the press: add / rename / sub-theme, only on a tap that holds the page's token ──

from agents.market_intelligence import judge_named_press as jnp  # noqa: E402

_TOKEN = "0123456789abcdef"
_USER = 4242


class _Tx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _PressConn:
    """A stand-in connection for the press: answers each of the press's own statements (matched
    by identity) from a page dict it also mutates, so a second press sees the first one's write."""

    def __init__(self, page, theme_row=None, nightly_running=False, request_status=None):
        self.page, self.theme_row, self.nightly_running = page, theme_row, nightly_running
        self.request_status = request_status
        self.writes: list = []

    def transaction(self):
        return _Tx()

    async def fetchrow(self, sql, *args):
        if sql is jnp.PAGE_FOR_UPDATE_SQL or sql is jnp.PAGE_STATE_SQL:
            return dict(self.page) if self.page and args[0] == self.page["id"] else None
        if sql is jnp.THEME_LATEST_ROW_SQL:
            return dict(self.theme_row) if self.theme_row and args[0] == self.theme_row["name"] else None
        raise AssertionError(f"unexpected fetchrow: {sql}")

    async def fetchval(self, sql, *args):
        if sql is jnp.NIGHTLY_RUNNING_SQL:
            assert args == (jnp.NIGHTLY_PULL_JOB_ID,)
            return 1 if self.nightly_running else None
        if sql is jnp.PAGE_LAST_REQUEST_STATUS_SQL:
            return self.request_status
        if sql is dbmod.THEME_RENAME_REQUEST_INSERT_SQL:
            self.writes.append(("request", args))
            return 55
        raise AssertionError(f"unexpected fetchval: {sql}")

    async def execute(self, sql, *args):
        if sql is jnp.PAGE_ADD_DONE_SQL:
            self.page["added_tickers"], self.page["add_done_at"] = list(args[1]), "now"
        elif sql is jnp.PAGE_RENAME_DONE_SQL:
            self.page["rename_done_at"] = "now"
        elif sql is jnp.PAGE_SUB_DONE_SQL:
            self.page["sub_done_at"] = "now"
        else:
            raise AssertionError(f"unexpected execute: {sql}")
        self.writes.append(("page", sql, args))


def _press_page(**over):
    page = {"id": 101, "group_key": "cybersecurity-sector-rally", "trigger_date": _D1203,
            "bucket": jnt.BUCKET_SAME_MOVE, "theme_name": _CYBER, "group_name": "cybersecurity sector rally",
            "seed_name": None, "event_tickers": ["NET"], "add_tickers": ["FFIV", "FTNT", "QNT"],
            "rename_to": None, "token": _TOKEN, "sent_at": "sent", "added_tickers": [],
            "add_done_at": None, "rename_done_at": None, "sub_done_at": None}
    page.update(over)
    return page


def _press_env(monkeypatch, conn):
    """Pool, allowlist, audit recorder and an `assign_ticker_to_theme` recorder for the press."""
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=conn)
    cm.__aexit__ = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=cm)
    monkeypatch.setattr(dbmod, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", str(_USER))
    audits, assigns = [], []

    async def _audit(event_type, summary, detail="", *, conn=None, strict=False):
        audits.append((event_type, summary, strict))
        return True

    async def _assign(ticker, theme_name, scan_date=None, *, conn=None):
        assigns.append((ticker, theme_name, scan_date, conn))
        before = list(conn.theme_row["tickers"])
        conn.theme_row["tickers"] = sorted(set(before) | {ticker})
        return {"matched": True, "before": before, "after": conn.theme_row["tickers"],
                "lifted_cooldown": ticker == "FTNT"}

    monkeypatch.setattr(dbmod, "log_audit_event", _audit)
    monkeypatch.setattr(dbmod, "assign_ticker_to_theme", _assign)
    return audits, assigns


def _theme_row(day=_D(2026, 12, 3), tickers=None, stage="Mainstream", parent=None, name=_CYBER):
    return {"name": name, "theme_date": day, "stage": stage,
            "tickers": list(tickers if tickers is not None else _CYBER16), "parent_theme": parent}


def test_press_payloads_parse_strictly():
    assert jnp.parse_payload(f"add.101.{_TOKEN}.a") == ("add", 101, _TOKEN, "a")
    assert jnp.parse_payload(f"add.101.{_TOKEN}.2") == ("add", 101, _TOKEN, "2")
    assert jnp.parse_payload(f"ren.101.{_TOKEN}") == ("ren", 101, _TOKEN, None)
    assert jnp.parse_payload(f"sub.101.{_TOKEN}") == ("sub", 101, _TOKEN, None)
    for bad in (f"add.101.{_TOKEN}", f"ren.101.{_TOKEN}.a", "add.101..a", f"del.101.{_TOKEN}",
                "a1b2c3d4e5f6", f"add.x.{_TOKEN}.a", f"add.101.{_TOKEN.upper()}.a"):
        assert jnp.parse_payload(bad) is None, bad


def test_the_press_knows_the_nightly_pulls_real_job_id():
    from agents.market_intelligence import scheduler as sched
    assert jnp.NIGHTLY_PULL_JOB_ID == sched.JOB_NIGHTLY_DATA_PULL


def test_add_the_next_morning_lands_on_the_themes_latest_row_and_a_second_tap_is_a_no_op(monkeypatch):
    yesterday = _D(2026, 12, 3)                       # no row dated "today" exists before the evening run
    conn = _PressConn(_press_page(), _theme_row(day=yesterday))
    audits, assigns = _press_env(monkeypatch, conn)
    msg = _run(jnp.handle_press(f"add.101.{_TOKEN}.1", user_id=_USER))
    assert msg.startswith("Added FTNT to Network Security & Zero-Trust Edge (17 members)")
    assert "cooldown lifted for FTNT" in msg
    assert assigns == [("FTNT", _CYBER, yesterday, conn)]          # the latest row, on THIS connection
    assert conn.page["added_tickers"] == ["FTNT"]
    assert [a for a in audits if a[0] == jnp.ADD_EVENT and a[2] is True]   # raising write, in the transaction
    again = _run(jnp.handle_press(f"add.101.{_TOKEN}.1", user_id=_USER))
    assert again.startswith("Already added: FTNT") and len(assigns) == 1
    # "Add all" then adds only what is left
    rest = _run(jnp.handle_press(f"add.101.{_TOKEN}.a", user_id=_USER))
    assert rest.startswith("Added FFIV, QNT to") and [a[0] for a in assigns] == ["FTNT", "FFIV", "QNT"]
    assert conn.page["added_tickers"] == ["FFIV", "FTNT", "QNT"]


@pytest.mark.parametrize("payload,user,why", [
    (f"add.101.{'f' * 16}.a", _USER, "token did not match"),       # the chat assistant cannot know a token
    (f"add.101.{_TOKEN}.a", 999, "not authorized"),
    (f"add.999.{_TOKEN}.a", _USER, "no such page"),
    (f"add.101.{_TOKEN}.7", _USER, "no name #7"),
])
def test_a_press_without_the_pages_token_or_right_is_refused_and_audited(monkeypatch, payload, user, why):
    conn = _PressConn(_press_page(), _theme_row())
    audits, assigns = _press_env(monkeypatch, conn)
    msg = _run(jnp.handle_press(payload, user_id=user))
    assert msg.startswith("Not done") and why in msg
    assert assigns == [] and conn.page["added_tickers"] == []
    assert [a for a in audits if a[0] == jnp.REFUSED_EVENT]


@pytest.mark.parametrize("page_over,payload,why", [
    # a page row whose send was never confirmed: its buttons never (knowingly) reached him
    (dict(sent_at=None), f"add.101.{_TOKEN}.a", "never confirmed as sent"),
    # an Add press against a promote-type page (sub-driver) — even if the row carried names
    (dict(bucket=jnt.BUCKET_SUB_DRIVER, seed_name="post-quantum cryptography"),
     f"add.101.{_TOKEN}.a", "offers no name to add"),
    # a sub-theme press against a rally page (no promote on a same-move page — ruling 1)
    (dict(), f"sub.101.{_TOKEN}", "not a sub-theme page"),
])
def test_a_press_the_page_never_offered_changes_nothing(monkeypatch, page_over, payload, why):
    """Review 2026-12-03: these guards survived mutation — a broken press would act on an
    unsent page, or add names / promote from a page whose scenario offers no such button."""
    conn = _PressConn(_press_page(**page_over), _theme_row())
    audits, assigns = _press_env(monkeypatch, conn)
    msg = _run(jnp.handle_press(payload, user_id=_USER))
    assert msg.startswith("Not done") and why in msg
    assert assigns == [] and conn.page["added_tickers"] == [] and conn.page["sub_done_at"] is None
    assert [a for a in audits if a[0] == jnp.REFUSED_EVENT]


def test_add_is_refused_while_the_nightly_pull_runs_when_the_theme_is_gone_and_past_the_cap(monkeypatch):
    for kw, why in ((dict(nightly_running=True), "nightly theme run is in progress"),
                    (dict(theme_row=_theme_row(stage="Retired")), "no longer a live theme"),
                    (dict(theme_row=_theme_row(tickers=[f"T{i}" for i in range(19)])), "cap is 20")):
        conn = _PressConn(_press_page(), **{"theme_row": _theme_row(), **kw})
        audits, assigns = _press_env(monkeypatch, conn)
        msg = _run(jnp.handle_press(f"add.101.{_TOKEN}.a", user_id=_USER))
        assert msg.startswith("Not done") and why in msg, kw
        assert assigns == [] and conn.page["added_tickers"] == []


def test_a_write_that_did_not_commit_never_answers_added(monkeypatch):
    """An audit write that fails inside the transaction aborts it; the COMMIT is then a silent
    ROLLBACK. The answer is built from a re-read of the page, so it says Not done."""
    conn = _PressConn(_press_page(), _theme_row())
    _press_env(monkeypatch, conn)
    real = conn.execute

    async def _lost(sql, *args):          # the page UPDATE "succeeds" but nothing is stored
        if sql is jnp.PAGE_ADD_DONE_SQL:
            return None
        return await real(sql, *args)

    conn.execute = _lost
    msg = _run(jnp.handle_press(f"add.101.{_TOKEN}.0", user_id=_USER))
    assert msg.startswith("Not done — the write did not commit")


def test_rename_tap_files_a_request_and_renames_nothing(monkeypatch):
    conn = _PressConn(_press_page(rename_to="Cybersecurity & Zero-Trust Platforms"), _theme_row())
    audits, assigns = _press_env(monkeypatch, conn)
    msg = _run(jnp.handle_press(f"ren.101.{_TOKEN}", user_id=_USER))
    assert msg.startswith("Queued") and "next theme run" in msg
    assert ("request", (_CYBER, "Cybersecurity & Zero-Trust Platforms", jnp.RENAME_REQUEST_SOURCE, 101, _USER)) in conn.writes
    assert assigns == [] and conn.theme_row["name"] == _CYBER       # nothing renamed at tap time
    assert _run(jnp.handle_press(f"ren.101.{_TOKEN}", user_id=_USER)).startswith("Already queued")
    assert len([w for w in conn.writes if w[0] == "request"]) == 1
    # a refused request may be filed again from the same page
    conn.request_status = "refused"
    assert _run(jnp.handle_press(f"ren.101.{_TOKEN}", user_id=_USER)).startswith("Queued")
    # a page that offered no rename has nothing to file
    bare = _PressConn(_press_page(), _theme_row())
    _press_env(monkeypatch, bare)
    assert "offered no rename" in _run(jnp.handle_press(f"ren.101.{_TOKEN}", user_id=_USER))


def test_ruling_r3_the_rename_tap_on_a_new_driver_page_files_the_request(monkeypatch):
    """R3 (2026-12-03) end to end: the Rename button a new-driver page now carries is accepted
    by the press (no rally-page-only gate) and files the request; nothing is promoted or added."""
    conn = _PressConn(_press_page(bucket=jnt.BUCKET_SUB_DRIVER, seed_name="post-quantum cryptography",
                                  rename_to="post-quantum cryptography", add_tickers=[]), _theme_row())
    audits, assigns = _press_env(monkeypatch, conn)
    msg = _run(jnp.handle_press(f"ren.101.{_TOKEN}", user_id=_USER))
    assert msg.startswith("Queued") and "post-quantum cryptography" in msg
    assert ("request", (_CYBER, "post-quantum cryptography", jnp.RENAME_REQUEST_SOURCE, 101, _USER)) in conn.writes
    assert assigns == [] and conn.page["sub_done_at"] is None and conn.page["rename_done_at"] == "now"


def test_sub_theme_tap_promotes_through_the_one_promote_path_with_the_parent_link(monkeypatch):
    from agents.market_intelligence import theme_engine as te
    page = _press_page(bucket=jnt.BUCKET_SUB_DRIVER, seed_name="post-quantum cryptography", add_tickers=[])
    conn = _PressConn(page, _theme_row())
    audits, _ = _press_env(monkeypatch, conn)
    promote = AsyncMock(return_value={"status": "promoted", "name": "post-quantum cryptography",
                                      "tickers": ["NET", "CRWD", "LAES"], "n_members": 3})
    monkeypatch.setattr(te, "promote_candidate_by_name", promote)
    msg = _run(jnp.handle_press(f"sub.101.{_TOKEN}", user_id=_USER,
                                render_promote=lambda res, name: f"Promoted {res['name']}"))
    assert promote.await_args.args[0] == "post-quantum cryptography"
    assert promote.await_args.kwargs == {"parent_theme": _CYBER}
    assert msg.startswith("Promoted post-quantum cryptography") and "Sub-theme of " + _CYBER in msg
    assert conn.page["sub_done_at"] and [a for a in audits if a[0] == jnp.SUB_PROMOTED_EVENT]
    assert _run(jnp.handle_press(f"sub.101.{_TOKEN}", user_id=_USER)).startswith("Already promoted")
    assert promote.await_count == 1
    # too few members: the page stays pressable (nothing marked)
    conn2 = _PressConn(_press_page(bucket=jnt.BUCKET_SUB_DRIVER, seed_name="x y", add_tickers=[]), _theme_row())
    _press_env(monkeypatch, conn2)
    monkeypatch.setattr(te, "promote_candidate_by_name",
                        AsyncMock(return_value={"status": "too_few", "name": "x y", "n_members": 2}))
    _run(jnp.handle_press(f"sub.101.{_TOKEN}", user_id=_USER, render_promote=lambda res, name: "too few"))
    assert conn2.page["sub_done_at"] is None


def test_without_his_parent_link_toggle_the_sub_theme_tap_is_a_plain_promote(monkeypatch):
    from agents.market_intelligence import theme_engine as te
    monkeypatch.setattr(jnt, "SUBTHEME_PARENT_LINK", False)
    conn = _PressConn(_press_page(bucket=jnt.BUCKET_SUB_DRIVER, seed_name="pqc names", add_tickers=[]), _theme_row())
    _press_env(monkeypatch, conn)
    promote = AsyncMock(return_value={"status": "promoted", "name": "pqc names", "tickers": [], "n_members": 3})
    monkeypatch.setattr(te, "promote_candidate_by_name", promote)
    msg = _run(jnp.handle_press(f"sub.101.{_TOKEN}", user_id=_USER, render_promote=lambda r, n: "ok"))
    assert promote.await_args.kwargs == {"parent_theme": None} and "may be folded" in msg


@pytest.mark.asyncio
async def test_a_dotted_button_payload_goes_to_the_press_and_a_bare_id_still_promotes(monkeypatch):
    """The ONE callback (`tpromo:`) carries both: `/promotetheme_id <12 hex>` is the unchanged
    promote; a payload with a dot is a page press and never reaches the candidate lookup."""
    from agents.market_intelligence.agent import MarketIntelligenceAgent
    seen = {}

    async def _press(payload, *, user_id, render_promote=None):
        seen.update(payload=payload, user_id=user_id, render=render_promote)
        return "Added FFIV"

    monkeypatch.setattr(jnp, "handle_press", _press)
    lookup = AsyncMock(return_value=[])
    monkeypatch.setattr(dbmod, "get_shadow_theme_candidates", lookup)

    class _Agent:
        def _ok(self, request, *, result):
            return SimpleNamespace(success=True, result=result, error=None)

        def _error(self, request, error):
            return SimpleNamespace(success=False, result=None, error=error)

    req = MagicMock()
    req.task, req.user_id = f"/promotetheme_id add.101.{_TOKEN}.0", _USER
    resp = await MarketIntelligenceAgent._handle_promotetheme_id(_Agent(), req)
    assert resp.result == "Added FFIV" and seen["payload"] == f"add.101.{_TOKEN}.0"
    assert seen["user_id"] == _USER and callable(seen["render"])
    lookup.assert_not_awaited()
    req.task = "/promotetheme_id a1b2c3d4e5f6"
    resp = await MarketIntelligenceAgent._handle_promotetheme_id(_Agent(), req)
    lookup.assert_awaited_once()
    assert "no longer in the 7-day shadow window" in resp.result


def test_assign_runs_on_the_callers_connection_when_given_one(monkeypatch):
    """The Add press must write the membership and its page row together: `conn=` means no
    second connection is taken."""
    monkeypatch.setattr(dbmod, "get_pool", AsyncMock(side_effect=AssertionError("took its own connection")))
    monkeypatch.setattr(dbmod, "log_audit_event", AsyncMock(return_value=True))
    conn = MagicMock()
    conn.transaction = MagicMock(return_value=_Tx())
    conn.fetchrow = AsyncMock(return_value={"id": 9, "tickers": ["NET"]})
    conn.fetchval = AsyncMock(return_value=None)
    conn.execute = AsyncMock()
    res = _run(dbmod.assign_ticker_to_theme("ffiv", _CYBER, _D1203, conn=conn))
    assert res["after"] == ["FFIV", "NET"] and conn.fetchrow.await_args.args[1:] == (_CYBER, _D1203)


# ── walls: a page never writes a theme; only the press does ──

def test_new_writers_are_registered_for_the_deploy_time_prepare():
    from scripts.preflight_db_updates import SHADOW_WRITER_STATEMENTS
    registered = [sql for _, sql in SHADOW_WRITER_STATEMENTS]
    for sql in (dbmod.JUDGE_NAMED_PAGE_INSERT_SQL, dbmod.JUDGE_NAMED_PAGE_MARK_SENT_SQL,
                dbmod.JUDGE_NAMED_NEWS_ROWS_SQL, dbmod.JUDGE_NAMED_DAY_MOVES_SQL,
                dbmod.THEME_RENAME_REQUEST_INSERT_SQL, dbmod.THEME_RENAME_REQUEST_RESOLVE_SQL,
                dbmod.THEME_RENAME_REQUEST_REPORTED_SQL, dbmod.THEME_ECOSYSTEM_COPY_SQL,
                jnp.PAGE_FOR_UPDATE_SQL, jnp.PAGE_ADD_DONE_SQL, jnp.PAGE_RENAME_DONE_SQL,
                jnp.PAGE_SUB_DONE_SQL, jnp.NIGHTLY_RUNNING_SQL, jnp.THEME_LATEST_ROW_SQL):
        assert any(s is sql for s in registered), sql[:60]


def test_the_surface_takes_no_theme_writer_and_the_press_is_the_only_caller_of_them():
    """Behavioural wall: across every scenario above the surface was handed no theme writer.
    Here: the module does not even import one — `assign_ticker_to_theme`, the rename request
    writer and the promotion live behind `judge_named_press`."""
    for name in ("assign_ticker_to_theme", "promote_candidate_by_name", "resolve_theme_rename_request",
                 "record_theme_rename", "THEME_RENAME_REQUEST_INSERT_SQL"):
        assert not hasattr(jnt, name), name



# ── two groups paging the same day split the day's same-news names (12-03 dry run) ──

def _quantum_rows():
    return _named("quantum-computing-sector", ("RGTI", _D(2026, 11, 30)), ("IONQ", _D1203),
                  name="quantum-sector rebound")


def _hist_two_groups():
    # quantum's matched theme is RETIRED (not in `live`); it held IONQ, RGTI and QNT
    return _mhist((_CYBER, _D(2026, 9, 1), _CYBER16), (_CYBER, _D(2026, 12, 2), _CYBER16),
                  ("Quantum Computing Pure-Plays", _D(2026, 11, 27), ["IONQ", "RGTI", "QNT"]))


def _two_group_run(monkeypatch):
    events = _surface_fixture(monkeypatch, _cyber_rows() + _quantum_rows(), _hist_two_groups(),
                              live={_CYBER: _CYBER16}, news=_real_news(monkeypatch),
                              pct={_D1203: _PCT_RALLY})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    return events, out


def test_1203_two_groups_one_event_each_name_stays_on_its_own_groups_page(monkeypatch):
    events, out = _two_group_run(monkeypatch)
    fired = {f["key"]: f for f in out["fired"]}
    assert fired["cybersecurity-sector-rally"]["bucket"] == jnt.BUCKET_SAME_MOVE
    assert fired["quantum-computing-sector"]["bucket"] == jnt.BUCKET_RETIRED
    # the quantum seed is quantum's own: no cyber stock
    seed = next(e for e in events if e[0] == "seed")
    assert seed[3] == ["IONQ", "QNT", "RGTI"]
    assert not {"CRWD", "FFIV", "FTNT", "NET", "NTSK"} & set(seed[3])
    assert fired["quantum-computing-sector"]["tickers"] == ["IONQ", "QNT", "RGTI"]
    sends = {("same" if "Rally inside" in e[1] else "quantum"): e for e in _sends(events)}
    cyber_text, q_text = sends["same"][1], sends["quantum"][1]
    # cyber page: members unchanged; quantum names (T-owned by quantum) are NOT listed there
    for tk in _CYBER16:
        assert tk in cyber_text
    for tk in ("IONQ", "QNT", "RGTI"):
        assert tk not in cyber_text
    # unowned same news (FFIV, FTNT: no named group, no matched theme holds them): operator
    # ruling 2026-12-03 R1 — an Add button on the rally page that found them, never a seed
    assert "FFIV" in cyber_text and "same news, no theme of ours" in cyber_text
    page = next(e for e in events if e[0] == "page" and e[1]["bucket"] == jnt.BUCKET_SAME_MOVE)[1]
    assert page["add_tickers"] == ["FFIV", "FTNT"]
    assert not {"IONQ", "QNT", "RGTI", "FFIV", "FTNT"} & set(page["event_tickers"])
    btns = _buttons(sends["same"])
    assert [b["text"] for b in btns][:2] == ["➕ Add FFIV", "➕ Add FTNT"] and len(btns) == 3   # + "Add all"
    assert [b["callback_data"] for b in btns[:2]] == [f"tpromo:add.101.{page['token']}.0",
                                                      f"tpromo:add.101.{page['token']}.1"]
    assert all(len(b["callback_data"].encode()) <= 64 and b["callback_data"].startswith("tpromo:add.")
               for b in btns)
    assert "Tap to add FFIV, FTNT" in cyber_text
    # quantum page: its own names only in the table-of-record; cyber stocks only as display, not in
    # the seed, and no Add button (a non-rally page never offers one)
    qpage = next(e for e in events if e[0] == "page" and e[1]["bucket"] == jnt.BUCKET_RETIRED)[1]
    assert qpage["event_tickers"] == ["IONQ", "QNT", "RGTI"] and qpage["add_tickers"] == []
    assert not [b for b in _buttons(sends["quantum"]) if b["callback_data"].startswith("tpromo:add.")]
    for tk in ("CRWD", "NET"):
        assert tk not in q_text
    assert "FFIV" in q_text and "same news, not in this group" in q_text
    audit = [e for e in events if e[0] == "audit"][-1][3]
    assert "same-day split: off=" in audit and "unowned=FFIV,FTNT" in audit


def test_ruling_r1_the_press_adds_an_unowned_name_offered_by_the_rally_page(monkeypatch):
    """R1 end to end: the page row the two-group surface writes is what the press reads — its
    Add button for the unowned FTNT lands FTNT in the rally page's theme."""
    events, _ = _two_group_run(monkeypatch)
    page = next(e for e in events if e[0] == "page" and e[1]["bucket"] == jnt.BUCKET_SAME_MOVE)[1]
    send = next(e for e in _sends(events) if "Rally inside" in e[1])
    ftnt = next(b for b in _buttons(send) if b["text"] == "➕ Add FTNT")
    payload = ftnt["callback_data"].split(":", 1)[1]
    conn = _PressConn(_press_page(add_tickers=page["add_tickers"], token=page["token"],
                                  event_tickers=page["event_tickers"]), _theme_row())
    _, assigns = _press_env(monkeypatch, conn)
    msg = _run(jnp.handle_press(payload, user_id=_USER))
    assert msg.startswith("Added FTNT to Network Security & Zero-Trust Edge")
    assert [a[:2] for a in assigns] == [("FTNT", _CYBER)] and conn.page["added_tickers"] == ["FTNT"]


def test_assign_same_news_rules_and_single_group_is_unchanged():
    one = [{"key": "a", "N": {"X"}, "S": {"X"}, "T": set(), "W": ["P", "Q"]}]
    assert jnt.assign_same_news(one) == {"a": {"W": ["P", "Q"], "X": [], "off": []}}
    a = {"key": "a", "N": {"NET", "OWN"}, "S": {"NET"}, "T": {"CRWD", "BOTH"}, "W": ["CRWD", "IONQ", "OWN", "BOTH", "NEW"]}
    b = {"key": "b", "N": {"IONQ"}, "S": {"IONQ"}, "T": {"BOTH", "QNT"}, "W": ["CRWD", "QNT", "BOTH", "NEW"]}
    got = jnt.assign_same_news([a, b])
    assert got["a"]["W"] == ["CRWD", "OWN", "BOTH"] and got["a"]["off"] == ["IONQ"]
    assert got["b"]["W"] == ["BOTH", "QNT"] and got["b"]["off"] == ["CRWD"]
    assert got["a"]["X"] == got["b"]["X"] == ["NEW"]              # unowned: shown on every page
    # (1) beats (2): named by a, held by b's theme -> a only
    c = {"key": "c", "N": {"ZZ"}, "S": set(), "T": {"OWN"}, "W": ["OWN"]}
    assert jnt.assign_same_news([a, c])["c"]["W"] == [] and jnt.assign_same_news([a, c])["c"]["off"] == ["OWN"]


def test_unowned_same_news_stays_only_where_its_own_matcher_found_it():
    """An unowned name is never pushed onto another key's page or into its gate (review of
    22034694: a one-name key with NO same-news of its own got the other event's five names,
    became theme-sized and paged a Promote)."""
    a = {"key": "a", "N": {"AAA"}, "S": {"AAA"}, "T": set(), "W": ["P", "Q"]}
    b = {"key": "b", "N": {"BBB"}, "S": {"BBB"}, "T": set(), "W": []}
    c = {"key": "c", "N": {"CCC"}, "S": {"CCC"}, "T": set(), "W": ["Q"]}
    got = jnt.assign_same_news([a, b, c])
    assert got["a"] == {"W": [], "X": ["P", "Q"], "off": []}
    assert got["b"] == {"W": [], "X": [], "off": []}
    assert got["c"] == {"W": [], "X": ["Q"], "off": []}


def test_unowned_same_news_sizes_the_page_and_holds_its_theme_but_is_never_seeded():
    """Split vs unsplit for the SAME names: E (the gate), `held` and the bucket are unchanged —
    only G (seed / Add) loses them."""
    g = _g(_named("k", ("AAA", _D1203), ("BBB", _D1203)))
    live = {"Grid": ["XX", "YY", "G1", "G2"]}
    pct = {"XX": 6.0, "YY": 5.0, "G1": 4.0, "G2": 0.1}
    whole = jnt.classify_group(g, today=_D1203, same_news=["XX", "YY"], match_name=None,
                               match_live_name=None, echo=False, live_themes=live, pct=pct)
    split = jnt.classify_group(g, today=_D1203, same_news=[], match_name=None, match_live_name=None,
                               echo=False, live_themes=live, pct=pct, same_news_other=["XX", "YY"])
    assert whole["bucket"] == split["bucket"] == jnt.BUCKET_SAME_MOVE and split["theme"] == "Grid"
    assert split["held"] == whole["held"] == [("Grid", ["XX", "YY"])]
    assert split["sets"]["E"] == whole["sets"]["E"] and split["gated"]
    assert split["sets"]["G"] == {"AAA", "BBB"} and split["sets"]["X"] == ["XX", "YY"]


def _silent_matched_rows():
    # a 2-name key last named on 12-03 whose matched (retired) theme holds FFIV; BBB has no news,
    # so it has no same-news of its own and is not theme-sized: silent on its own run
    return _named("network-hardware", ("AAA", _D(2026, 11, 30)), ("BBB", _D1203),
                  name="network hardware")


def test_a_silent_key_on_the_same_day_takes_nothing_from_the_page_and_gains_nothing(monkeypatch):
    """Only keys that PAGE split the day (review of 22034694: a silent matched key took FFIV off
    the cyber page, the rest went 'unowned', the cyber page lost every Add button and the silent
    key paged a retired-theme page built from the cyber event's names)."""
    hist = _hist_1203() + _mhist(("Networking Hardware", _D(2026, 11, 29), ["AAA", "BBB", "FFIV"]))
    events = _surface_fixture(monkeypatch, _cyber_rows() + _silent_matched_rows(), hist,
                              live=_LIVE_1203, news=_real_news(monkeypatch), pct={_D1203: _PCT_RALLY})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert [(f["key"], f["bucket"]) for f in out["fired"]] == [
        ("cybersecurity-sector-rally", jnt.BUCKET_SAME_MOVE)]
    assert len(_sends(events)) == 1 and "seed" not in [e[0] for e in events]
    btns = _buttons(_sends(events)[0])                       # = the single-group 12-03 page
    assert [b["text"] for b in btns[:3]] == ["➕ Add FFIV", "➕ Add FTNT", "➕ Add QNT"] and len(btns) == 4
    page = next(e for e in events if e[0] == "page")[1]
    assert page["add_tickers"] == ["FFIV", "FTNT", "QNT"]
    audit = [e for e in events if e[0] == "audit"][-1][3]
    assert "same-day split" not in audit and "unowned=" not in audit
    assert "network-hardware" in audit and "matched [members] 'Networking Hardware'" in audit


def test_a_group_that_paged_only_on_the_other_events_names_goes_silent_and_hands_them_back(monkeypatch):
    """Quantum is theme-sized only on the cyber event's names: once they leave its list it is
    silent — and the cyber page is then the single-group page again, IONQ/RGTI included."""
    live = {_CYBER: _CYBER16 + ["FFIV", "FTNT", "QNT"]}
    hist = _mhist((_CYBER, _D(2026, 9, 1), live[_CYBER]), (_CYBER, _D(2026, 12, 2), live[_CYBER]),
                  ("Quantum Computing Pure-Plays", _D(2026, 11, 27), ["IONQ", "RGTI"]))
    events = _surface_fixture(monkeypatch, _cyber_rows() + _quantum_rows(), hist, live=live,
                              news=_real_news(monkeypatch), pct={_D1203: _PCT_RALLY})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert [(f["key"], f["bucket"]) for f in out["fired"]] == [
        ("cybersecurity-sector-rally", jnt.BUCKET_SAME_MOVE)]
    assert "seed" not in [e[0] for e in events] and len(_sends(events)) == 1
    text = _sends(events)[0][1]
    for tk in ("IONQ", "RGTI"):
        assert tk in text
    audit = [e for e in events if e[0] == "audit"][-1][3]
    # Since the live-holder fix (2026-12-03) the live cyber theme, holding 5 of quantum's 7 event
    # names, is quantum's theme: the rally page for cyber already went out, so quantum is silent
    # before any split — the same outcome, reached earlier.
    assert "quantum-computing-sector" in audit
    assert "historical match 'Quantum Computing Pure-Plays' is retired" in audit
    assert "already paged for 2026-12-03" in audit


def _two_group_next_night(monkeypatch, **kw):
    events = _surface_fixture(monkeypatch, _cyber_rows() + _quantum_rows(), _hist_two_groups(),
                              live={_CYBER: _CYBER16}, news=_real_news(monkeypatch),
                              pct={_D1203: _PCT_RALLY}, **kw)
    return events, asyncio.run(jnt.surface_new_candidates(today=_D(2026, 12, 4)))


def test_a_group_paged_on_an_earlier_night_still_owns_its_names_that_day(monkeypatch):
    """Cyber paged for 12-03 on 12-03; quantum (12-03 too) pages the next night: its seed is
    still quantum's own — the paged key owns its names on D, it is not re-decided."""
    events, out = _two_group_next_night(monkeypatch, pages=[_page("cybersecurity-sector-rally", _D1203)])
    assert [(f["key"], f["tickers"]) for f in out["fired"]] == [
        ("quantum-computing-sector", ["IONQ", "QNT", "RGTI"])]
    assert [e[3] for e in events if e[0] == "seed"] == [["IONQ", "QNT", "RGTI"]]


def test_a_refresh_only_seed_drops_the_paging_groups_names_and_takes_nothing_off_its_page(monkeypatch):
    """Quantum is already surfaced (silent tonight, its seed refreshed); cyber pages. The
    refreshed seed holds no cyber stock, and the cyber page is the single-group page."""
    events, out = _two_group_next_night(
        monkeypatch, surfaced={"quantum-computing-sector"},
        pages=[_page("quantum-computing-sector", _D(2026, 11, 30), bucket=jnt.BUCKET_RETIRED,
                     theme="Quantum Computing Pure-Plays")])
    assert [e[3] for e in events if e[0] == "seed"] == [["IONQ", "QNT", "RGTI"]]
    page = next(e for e in events if e[0] == "page")[1]
    alone = _surface_fixture(monkeypatch, _cyber_rows(), _hist_two_groups(), live={_CYBER: _CYBER16},
                             news=_real_news(monkeypatch), pct={_D1203: _PCT_RALLY})
    asyncio.run(jnt.surface_new_candidates(today=_D(2026, 12, 4)))
    page_alone = next(e for e in alone if e[0] == "page")[1]
    assert page["bucket"] == jnt.BUCKET_SAME_MOVE and {"IONQ", "RGTI"} <= set(page["add_tickers"])
    assert page["add_tickers"] == page_alone["add_tickers"] and _sends(events)[0][1] == _sends(alone)[0][1]


# ── a live theme holding the day's names beats a retired historical match (12-03 prod) ──

_LIVE_Q_1203 = ["INFQ", "RGTI", "IONQ", "QBTS", "QNT"]      # the live Fading theme on prod 12-03
_PCT_Q = {**_PCT_RALLY, "INFQ": 6.1, "QBTS": 7.4}            # FIXTURE prices for the two unnamed members


def _quantum_live_run(monkeypatch, rows, live):
    events = _surface_fixture(monkeypatch, rows, _hist_two_groups(), live=live,
                              news=_real_news(monkeypatch), pct={_D1203: _PCT_Q})
    return events, asyncio.run(jnt.surface_new_candidates(today=_D1203))


def _no_promote(events):
    assert "seed" not in [e[0] for e in events]
    for send in _sends(events):
        assert "Promote" not in send[1]
        assert all(b["callback_data"].startswith("tpromo:add.") for b in _buttons(send))
    assert not [e for e in events if e[0] == "page" and e[1]["bucket"] in jnt.PROMOTE_BUCKETS]


def test_1203_quantum_with_a_live_theme_holding_its_names_is_a_rally_page_not_a_retired_promote(monkeypatch):
    """Prod 12-03: the quantum key matched the RETIRED 'Quantum Computing Pure-Plays' (its names
    recur since October) while the live Fading 'Quantum Computing Hardware Pure-Plays' held
    IONQ/QNT/RGTI. The retired page offered Promote — a duplicate of a theme we hold."""
    live = {_CYBER: _CYBER16, _QUANTUM: _LIVE_Q_1203}
    events, out = _quantum_live_run(monkeypatch, _cyber_rows() + _quantum_rows(), live)
    fired = {f["key"]: f for f in out["fired"]}
    assert fired["quantum-computing-sector"]["bucket"] == jnt.BUCKET_SAME_MOVE
    assert fired["quantum-computing-sector"]["theme"] == _QUANTUM
    _no_promote(events)
    q_text = next(s[1] for s in _sends(events) if _QUANTUM in s[1])
    assert f"Rally inside our theme: {_QUANTUM}" in q_text and "5 of 5 members moved" in q_text
    assert "retired" not in q_text
    audit = [e for e in events if e[0] == "audit"][-1][3]
    assert "historical match 'Quantum Computing Pure-Plays' is retired" in audit
    # the cyber page is the one the same night paged before the fix (split unchanged)
    cyber = next(s for s in _sends(events) if "Network Security" in s[1])
    for tk in ("IONQ", "QNT", "RGTI"):
        assert tk not in cyber[1]
    assert "9 of 16 members moved" in cyber[1]
    # ruling 2026-12-03 R1: the unowned same-news names get Add on the rally page that found them
    assert [b["text"] for b in _buttons(cyber)][:2] == ["➕ Add FFIV", "➕ Add FTNT"]
    pages = {e[1]["theme_name"]: e[1] for e in events if e[0] == "page"}
    assert pages[_CYBER]["add_tickers"] == ["FFIV", "FTNT"]
    # both rally pages' own matchers found them, so both offer Add (the ruling as written; which
    # page should keep it when two found it is open — docs/architecture/theme_engine.md)
    assert pages[_QUANTUM]["add_tickers"] == ["FFIV", "FTNT"]
    assert not {"FFIV", "FTNT"} & set(pages[_CYBER]["event_tickers"] + pages[_QUANTUM]["event_tickers"])
    before, _ = _two_group_run(monkeypatch)                      # no live quantum theme
    assert cyber[1] == next(s[1] for s in _sends(before) if "Network Security" in s[1])


def test_1203_quantum_alone_on_its_day_still_finds_its_live_theme(monkeypatch):
    """Alone, quantum's E carries the cyber event's names (7, of which the live theme holds 3):
    the bar on N — the judge's own names, both held — is what finds the live theme."""
    events, out = _quantum_live_run(monkeypatch, _quantum_rows(), {_CYBER: _CYBER16, _QUANTUM: _LIVE_Q_1203})
    assert [(f["key"], f["bucket"], f["theme"]) for f in out["fired"]] == [
        ("quantum-computing-sector", jnt.BUCKET_SAME_MOVE, _QUANTUM)]
    _no_promote(events)


def test_live_holder_rule_bar_and_tie():
    sets = {"E": {"A", "B", "C", "D"}, "G": {"A", "B", "C", "D"}, "N": {"A", "B"}}
    assert jnt.live_holder(sets, {"T": {"A", "B", "X"}}) == ("T", ["A", "B"])       # 2 of 4 = half
    assert jnt.live_holder(sets, {"T": {"A", "X"}}) is None                          # one name
    assert jnt.live_holder({**sets, "N": {"A", "B", "C", "D", "E"}}, {"T": {"A", "B", "X"}}) == ("T", ["A", "B"])
    assert jnt.live_holder({**sets, "N": {"A", "E", "F"}}, {"T": {"A", "B", "X"}}) == ("T", ["A", "B"])
    five = {"E": set("ABCDE"), "G": set("ABCDE"), "N": {"A", "E"}}
    assert jnt.live_holder(five, {"T": {"A", "B"}}) is None                          # 2 of 5, N 1 of 2
    # two themes at the bar tie -> no holder (the spans page)
    assert jnt.live_holder(sets, {"T": {"A", "B"}, "U": {"C", "D"}}) is None
    # a retired match never wins over the holder
    g = _g(_named("lng-export", ("AA", _D1203), ("BB", _D1203), ("CC", _D1203)))
    live = {"LNG Live": ["AA", "BB", "L3"]}
    dec = _classify(g, match="LNG Export", live_match=None, live=live, pct={"AA": 5, "BB": 5, "L3": 0})
    assert dec["bucket"] == jnt.BUCKET_SAME_MOVE and dec["theme"] == "LNG Live"
    assert "historical match 'LNG Export' is retired" in dec["reason"]


def test_an_unmatched_quiet_key_whose_names_sit_in_one_live_theme_never_pages_no_theme_matches(monkeypatch):
    """Row 1 under the live-holder rule: the original trigger (2 names, never matched, nothing
    theme-sized) no longer pages Promote when one live theme holds both names."""
    later = _D1203 + _dt.timedelta(days=10)
    rows = _named("ai-capex-rally", ("AA", _D1203), ("BB", _D1203), ("AA", later))
    events = _surface_fixture(monkeypatch, rows, [], live={"Theme A": ["AA", "BB", "A3", "A4"]})
    assert asyncio.run(jnt.surface_new_candidates(today=later))["n_fired"] == 0 and not _sends(events)
    assert "silent: matched 'Theme A'; nothing theme-sized" in [e for e in events if e[0] == "audit"][-1][3]
    assert "(live theme holds AA, BB)" in [
        e for e in events if e[0] == "audit"][-1][3]


def test_a_group_that_paged_only_on_the_other_events_names_is_pinned_silent_by_the_split(monkeypatch):
    """The split loop's drop-and-pin path, with no live theme holding quantum's names: the cyber
    key's judge named FFIV/FTNT/QNT/CRWD earlier, so after the split quantum keeps IONQ/RGTI only,
    is not theme-sized, goes silent, and the cyber page is the single-group page again."""
    early = _D(2026, 12, 1)
    cyber = _cyber_rows() + _named("cybersecurity-sector-rally", ("FFIV", early), ("FTNT", early),
                                   ("QNT", early), ("CRWD", early), name="cybersecurity sector rally")
    events = _surface_fixture(monkeypatch, cyber + _quantum_rows(), _hist_two_groups(),
                              live={_CYBER: _CYBER16}, news=_real_news(monkeypatch),
                              pct={_D1203: _PCT_RALLY})
    out = asyncio.run(jnt.surface_new_candidates(today=_D1203))
    assert [(f["key"], f["bucket"]) for f in out["fired"]] == [
        ("cybersecurity-sector-rally", jnt.BUCKET_SAME_MOVE)]
    assert "seed" not in [e[0] for e in events] and len(_sends(events)) == 1
    for tk in ("IONQ", "RGTI"):
        assert tk in _sends(events)[0][1]
    audit = [e for e in events if e[0] == "audit"][-1][3]
    assert "quantum-computing-sector[2t]" in audit and "same-day split: off=" in audit
    assert "silent: matched 'Quantum Computing Pure-Plays'; nothing theme-sized" in audit


# ════════════════════════════════════════════════════════════════════════════════════
# 10. A group the judge names only to REJECT is not the stock's group (bug fix 2026-12-31,
#     single-case trigger FCX: "the story does not match the active China ADR cohort" stored
#     China ADR as FCX's group). The model says which; code drops only an answer of set_apart.

_FCX_SENTENCE = "the story does not match the active China ADR cohort."


def _grp(key, relation="absent", evidence="e"):
    g = {"name": key.replace("-", " "), "canonical_key": key, "evidence": evidence}
    if relation != "absent":
        g["relation"] = relation
    return g


def _extract_with(monkeypatch, groups):
    monkeypatch.setattr(jnt, "_get_client", lambda: _FakeClient({"groups": groups}))
    return _run(jnt.extract_named_themes("FCX", _D(2026, 12, 31), _FCX_SENTENCE))


def test_the_tool_requires_the_model_to_say_how_the_stock_relates_to_the_group():
    item = jnt.EXTRACT_TOOL["input_schema"]["properties"]["groups"]["items"]
    assert item["properties"]["relation"]["enum"] == ["own_story", "joins", "set_apart"]
    assert "relation" in item["required"]
    for answer in jnt.RELATIONS:
        assert answer in item["properties"]["relation"]["description"] and answer in jnt._SYSTEM


def test_a_group_set_apart_is_dropped_and_returned_as_rejected(monkeypatch, no_spend_log):
    out = _extract_with(monkeypatch, [_grp("china-adr", "set_apart", _FCX_SENTENCE), _grp("copper-miner", "own_story")])
    assert [g["canonical_key"] for g in out["groups"]] == ["copper-miner"]
    assert [g["canonical_key"] for g in out["rejected"]] == ["china-adr"]
    assert out["rejected"][0]["evidence"] == _FCX_SENTENCE


def test_only_set_apart_drops_a_group_and_an_unusable_answer_is_marked(monkeypatch, no_spend_log):
    """A missing, null or unknown answer is not an answer: the group is kept, but counted."""
    out = _extract_with(monkeypatch, [_grp("alpha"), _grp("bravo", None), _grp("charlie", "Set_Apart "),
                                      _grp("delta", False), _grp("echo", "joins"), _grp("foxtrot", "own_story")])
    assert [g["canonical_key"] for g in out["rejected"]] == ["charlie"]
    assert {g["canonical_key"]: bool(g.get("flag_unusable")) for g in out["groups"]} == {
        "alpha": True, "bravo": True, "delta": True, "echo": False, "foxtrot": False}


def test_the_absence_of_a_group_is_never_recorded_as_a_group(monkeypatch, no_spend_log):
    """Two stocks that each "match no active theme" must not recur into a group called that."""
    absent = {"name": "No active theme match", "canonical_key": "no-active-theme", "evidence": "e", "relation": "own_story"}
    real = {"name": "No-code software", "canonical_key": "no-code-software", "evidence": "e", "relation": "own_story"}
    out = _extract_with(monkeypatch, [absent, real])
    assert [g["name"] for g in out["groups"]] == ["No-code software"]
    assert [g["name"] for g in out["rejected"]] == ["No active theme match"]   # dropped, and visible


def test_rejected_groups_never_crowd_a_real_one_out_of_the_cap(monkeypatch, no_spend_log):
    rejected = [_grp(f"rejected-{i}", "set_apart") for i in range(jnt.MAX_GROUPS_PER_ALERT)]
    kept = [_grp(f"kept-{i}", "joins") for i in range(jnt.MAX_GROUPS_PER_ALERT + 1)]
    out = _extract_with(monkeypatch, rejected + kept)
    assert [g["canonical_key"] for g in out["groups"]] == [g["canonical_key"] for g in kept[:-1]]
    assert len(out["rejected"]) == len(rejected)
    schema = jnt.EXTRACT_TOOL["input_schema"]["properties"]["groups"]
    assert schema["maxItems"] >= 2 * jnt.MAX_GROUPS_PER_ALERT


def test_sweep_records_dropped_groups_in_the_audit_row_and_capture(monkeypatch, tmp_path, no_spend_log):
    """All dropped = the sentinel path (never re-billed), and the drop is visible."""
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=_pending(("FCX", 3, _FCX_SENTENCE)))
    conn.execute = AsyncMock()
    monkeypatch.setattr(jnt, "get_pool", AsyncMock(return_value=pool))
    audit = AsyncMock()
    monkeypatch.setattr(jnt, "log_audit_event", audit)
    monkeypatch.setattr(jnt, "_get_client", lambda: _FakeClient(
        {"groups": [_grp("china-adr", "set_apart", "x" * 300)]}))
    cap = tmp_path / "c.jsonl"

    out = _run(jnt.extract_pending(limit=10, capture_path=cap))

    assert out["n_rejected"] == 1 and out["n_named"] == 0 and out["n_rows_written"] == 1
    keys = [c.args[5] for c in conn.execute.call_args_list
            if c.args and c.args[0] is dbmod.JUDGE_NAMED_THEME_INSERT_SQL]
    assert keys == [jnt.NONE_KEY]
    assert audit.await_args.args[0] == "judge_named_themes_extracted"
    summary, detail = audit.await_args.args[1], audit.await_args.args[2]
    assert "1 group(s) dropped" in summary and "0 kept with no usable answer" in summary
    assert "FCX" in detail and "china adr" in detail and "x" * 300 in detail   # the whole sentence, not its start
    assert json.loads(cap.read_text())["rejected"][0]["canonical_key"] == "china-adr"


def _rally_page(add=(), rename_to=None):
    group = {"tickers": ["FCX"], "mentions": [(_D(2026, 12, 31), "FCX")], "evidence": []}
    decision = {"theme": "Copper Miners", "participation": {"n_moved": 1, "n_priced": 1, "n_members": 1},
                "sets": {"D": _D(2026, 12, 31), "S": {"FCX"}, "W": [], "X": [], "N": {"FCX"}, "G": {"FCX"}}}
    return jnt.format_theme_rally_alert(group, decision, group_name="metals complex", pct={},
                                        members=["FCX"], where={}, add=list(add), rename_to=rename_to)


def test_rally_page_says_the_rename_happens_only_on_his_tap():
    text = _rally_page(rename_to="Base Metals Complex")
    assert ("Tap Rename to rename it to Base Metals Complex; it is applied at the next theme run. "
            "Nothing changes until you tap.") in text
    assert "The rename is applied at the next theme run." not in text


def test_rally_page_with_add_and_rename_says_nothing_changes_once():
    text = _rally_page(add=["HBM"], rename_to="Base Metals Complex")
    tail = text.splitlines()[-1]
    assert ("Tap to add HBM to it, or tap Rename to rename it to Base Metals Complex "
            "(applied at the next theme run). Nothing changes until you tap.") in tail
    assert tail.lower().count("until you tap") == 1
    # the add-only page is unchanged
    assert "Tap to add HBM to it — nothing is added until you tap." in _rally_page(add=["HBM"])


def test_new_driver_page_says_the_rename_happens_only_on_his_tap():
    group = {"tickers": ["FCX"], "mentions": [(_D(2026, 12, 31), "FCX")], "evidence": []}
    decision = {"theme": "Copper Miners", "participation": {"n_moved": 1, "n_priced": 4, "n_members": 4},
                "sets": {"D": _D(2026, 12, 31), "S": {"FCX"}, "W": [], "X": [], "N": {"FCX"}, "G": {"FCX"}}}
    text = jnt.format_sub_driver_alert(group, decision, name="copper tariffs", pct={}, members=["FCX"],
                                       n_seed=3, promote_min=3, rename_to="Copper Tariff Plays")
    assert ("Or tap Rename to rename Copper Miners to Copper Tariff Plays; it is applied at the next "
            "theme run. Nothing changes until you tap.") in text
    assert text.count("until you tap") == 1
