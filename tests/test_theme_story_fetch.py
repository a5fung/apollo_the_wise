"""Theme-only story fetch for gappers the EP trade filters reject (operator 2026-12-13).

Pins: WHO is fetched (the 12-03 case — LSCC on cooldown is, a name under the floor passed in and
a name that already has a story are not; the CSCO case — a 7.3% gapper under the 9% EP floor is
fetched at the 5% theme floor, ranked by RS after the trade rejects), that the step spends nothing on a night with no narrative, that a
provider outage is never stored as a story, and that the module can only WRITE its own table.
"""
import ast
import re
from pathlib import Path

import pytest

from agents.market_intelligence import theme_story_fetch as tsf

_SRC = Path(tsf.__file__).read_text()


def _rows():
    # The 12-03 shape: gap = the day's max recorded gap, stages = every reject seen.
    return [
        {"ticker": "LSCC", "gap_pct": 19.42, "stages": ["cooldown"]},
        {"ticker": "PANW", "gap_pct": 14.61, "stages": ["cooldown", "gap_floor"]},
        {"ticker": "ARQQ", "gap_pct": 51.4, "stages": ["extension"]},
        {"ticker": "CRWD", "gap_pct": 13.53, "stages": ["gap_floor", "score_bar"]},   # has a story
        {"ticker": "LAES", "gap_pct": 46.9, "stages": ["universe_floor"]},            # under $5
        {"ticker": "CCTG", "gap_pct": 107.7, "stages": ["quality_filter"]},
        {"ticker": "AKAM", "gap_pct": 7.61, "stages": ["gap_floor"]},                 # under the gap floor
        {"ticker": "NET", "gap_pct": 12.67, "stages": ["gap_floor", "duplicate"]},    # alerted
        {"ticker": "BTQ", "gap_pct": 31.4, "stages": ["cooldown"]},                   # not scored
    ]


def _select(**kw):
    args = dict(min_gap_pct=9.0, scored={"LSCC", "PANW", "ARQQ", "CRWD", "CCTG", "AKAM", "NET"},
                have_story={"CRWD"}, alerted={"NET"})
    args.update(kw)
    return tsf.select_story_fetch_candidates(_rows(), **args)


def test_selects_the_trade_filter_rejects_without_a_story_largest_gap_first():
    assert [c["ticker"] for c in _select()] == ["ARQQ", "LSCC", "PANW"]
    assert _select()[2]["stages"] == ["cooldown", "gap_floor"]


def test_never_reaches_below_the_universe_rules():
    picked = {c["ticker"] for c in _select()}
    # under the $5 floor / quality filter (not trade-entry rejects) and unscored names stay out
    assert not picked & {"LAES", "CCTG", "BTQ"}
    # even if such a name were somehow scored, its reject is not a trade-entry reject
    assert "LAES" not in {c["ticker"] for c in _select(scored={"LAES", "LSCC"})}


def test_skips_names_with_a_story_an_alert_or_a_sub_floor_gap():
    picked = {c["ticker"] for c in _select()}
    assert not picked & {"CRWD", "NET", "AKAM"}


def test_cap_bounds_the_night_and_zero_disables():
    assert [c["ticker"] for c in _select(cap=2)] == ["ARQQ", "LSCC"]
    assert _select(cap=0) == []


def test_the_question_is_the_scans_own_wording():
    det = Path(tsf.__file__).with_name("ep_detector.py").read_text()
    assert 'What caused {ticker} stock to gap up? Latest catalyst and news.' in det
    assert tsf.story_query("LSCC") == "What caused LSCC stock to gap up? Latest catalyst and news."


@pytest.mark.asyncio
async def test_no_narrative_tonight_spends_nothing(monkeypatch):
    called = []

    async def _boom(*a, **k):
        called.append(a)
        raise AssertionError("must not read or fetch on a night with no narrative")

    monkeypatch.setattr(tsf, "_read_day", _boom)
    monkeypatch.setattr(tsf, "_ensure_schema", _boom)
    out = await tsf.run_theme_story_fetch("2026-12-02", narratives_tonight=0)
    assert out["skipped"] == "no_narrative_tonight" and out["fetched"] == 0 and not called


@pytest.mark.asyncio
async def test_fetches_stores_and_never_stores_an_outage(monkeypatch):
    from agents.market_intelligence import collector, db

    writes, audits = [], []

    class _Conn:
        async def execute(self, sql, *args):
            writes.append((" ".join(sql.split()), args))

    class _Acq:
        async def __aenter__(self):
            return _Conn()

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _Acq()

    async def _pool():
        return _Pool()

    async def _noop():
        return None

    async def _day(_d):
        return (_rows(), {"LSCC", "PANW", "ARQQ", "CRWD"}, {"CRWD"}, {"NET"})

    async def _search(query, recency="month", **k):
        assert recency == "week"
        if "PANW" in query:
            return collector.NewsAnswer(provider_failed=True, failure_reason="http_5xx")
        if "ARQQ" in query:
            return collector.NewsAnswer("")
        return collector.NewsAnswer("Lattice rose after the   NSA post-quantum advisory. " + "x" * 900)

    async def _audit(event, summary=None, detail=None, **k):
        audits.append((event, summary, detail))

    monkeypatch.setattr(db, "get_pool", _pool)
    monkeypatch.setattr(db, "log_audit_event", _audit)
    monkeypatch.setattr(collector, "search_news_perplexity", _search)
    monkeypatch.setattr(tsf, "_ensure_schema", _noop)
    monkeypatch.setattr(tsf, "_read_day", _day)

    out = await tsf.run_theme_story_fetch("2026-12-03", narratives_tonight=2)
    assert (out["candidates"], out["fetched"], out["failed"], out["empty"]) == (3, 1, 1, 1)
    assert len(writes) == 1
    sql, args = writes[0]
    assert sql.startswith("INSERT INTO mi_theme_story_fetch")
    assert args[1] == "LSCC" and len(args[2]) == tsf.STORY_MAX_CHARS
    assert "the NSA post-quantum" in args[2]            # whitespace collapsed
    assert audits and audits[0][0] == "theme_story_fetch_ran"


@pytest.mark.asyncio
async def test_a_failure_is_swallowed_and_reported(monkeypatch):
    from agents.market_intelligence import db
    audits = []

    async def _raise(_d):
        raise RuntimeError("db down")

    async def _noop():
        return None

    async def _audit(event, summary=None, detail=None, **k):
        audits.append(event)

    monkeypatch.setattr(tsf, "_ensure_schema", _noop)
    monkeypatch.setattr(tsf, "_read_day", _raise)
    monkeypatch.setattr(db, "log_audit_event", _audit)
    out = await tsf.run_theme_story_fetch("2026-12-03", narratives_tonight=1)
    assert out["error"] == "db down" and audits == ["theme_story_fetch_failed"]


def test_module_writes_only_its_own_table_and_imports_no_trading_code():
    """THEME-ONLY wall: every write statement in the module targets mi_theme_story_fetch, and
    nothing is imported from broker/ or the entry / order code."""
    writes = re.findall(r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS)\s+(\w+)",
                        _SRC, flags=re.I)
    assert writes, "expected the module's own write statements"
    assert {t for _, t in writes} == {"mi_theme_story_fetch"}
    mods = set()
    for node in ast.walk(ast.parse(_SRC)):
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
    assert not [m for m in mods if m.startswith("broker") or "order" in m or "entry" in m]


def test_reject_stages_are_the_trade_entry_rejects_only():
    assert tsf.STORY_FETCH_REJECT_STAGES == ("cooldown", "gap_floor", "extension")
    # 40 since the theme floor dropped under the EP floor (CSCO, 2026-12-13): ~$0.44 a night.
    assert tsf.STORY_FETCH_MAX_PER_NIGHT == 40
    assert tsf.THEME_STORY_MIN_GAP_PCT == 5.0


def test_cisco_case_a_sub_ep_floor_gapper_is_fetched_after_the_trade_rejects_by_rs():
    """12-03: CSCO gapped 7.3% on the post-quantum advisory and was cut at the 9% EP floor.
    At the 5% theme floor it is fetched; names under the EP floor rank after the trade rejects,
    highest RS first, so a timeout or the cap drops the weakest first."""
    rows = _rows() + [{"ticker": "CSCO", "gap_pct": 7.33, "stages": ["gap_floor"]},
                      {"ticker": "LOWRS", "gap_pct": 8.9, "stages": ["gap_floor"]}]
    scored = {"LSCC", "PANW", "ARQQ", "AKAM", "CSCO", "LOWRS"}
    rs = {"CSCO": 66.1, "AKAM": 80.0, "LOWRS": 12.0}
    picked = tsf.select_story_fetch_candidates(
        rows, min_gap_pct=5.0, scored=scored, have_story=set(), alerted=set(),
        ep_floor_pct=9.0, rs=rs)
    assert [c["ticker"] for c in picked] == ["ARQQ", "LSCC", "PANW", "AKAM", "CSCO", "LOWRS"]
    capped = tsf.select_story_fetch_candidates(
        rows, min_gap_pct=5.0, scored=scored, have_story=set(), alerted=set(),
        ep_floor_pct=9.0, rs=rs, cap=5)
    assert "LOWRS" not in [c["ticker"] for c in capped]


@pytest.mark.asyncio
async def test_the_step_cannot_hold_the_nightly_pull_up(monkeypatch):
    """It runs ahead of promotion and the evening themes message: a hung provider costs at
    most the overall budget, and the pending names are dropped, not waited for."""
    import asyncio
    from agents.market_intelligence import collector, db
    writes = []

    class _Conn:
        async def execute(self, sql, *args):
            writes.append(args)

    class _Acq:
        async def __aenter__(self):
            return _Conn()

        async def __aexit__(self, *a):
            return False

    class _Pool:
        def acquire(self):
            return _Acq()

    async def _pool():
        return _Pool()

    async def _noop(*a, **k):
        return None

    async def _day(_d):
        return (_rows(), {"LSCC", "PANW", "ARQQ"}, set(), set())

    async def _search(query, recency="month", **k):
        if "LSCC" in query:
            return collector.NewsAnswer("Lattice story")
        await asyncio.sleep(30)

    monkeypatch.setattr(db, "get_pool", _pool)
    monkeypatch.setattr(db, "log_audit_event", _noop)
    monkeypatch.setattr(collector, "search_news_perplexity", _search)
    monkeypatch.setattr(tsf, "_ensure_schema", _noop)
    monkeypatch.setattr(tsf, "_read_day", _day)
    monkeypatch.setattr(tsf, "STORY_FETCH_TOTAL_TIMEOUT_S", 0.2)
    out = await asyncio.wait_for(
        tsf.run_theme_story_fetch("2026-12-03", narratives_tonight=1), timeout=5)
    assert out["fetched"] == 1 and out["timed_out"] == 2 and out["error"] is None
    assert [w[1] for w in writes] == ["LSCC"]
