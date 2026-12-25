"""The latest flag night skips weekday market holidays (2026-12-24 bug fix).

The 17:25 ET flag scan also ran on holidays and left a few junk rows (11-26: 2 rows, 0 flags, against ~500 on a
session), so on the next session every intraday scan read MAX(scan_date) < CURRENT_DATE = the holiday night and
watched nothing. Real case pinned here: flags on Thu 12-24, junk on Fri 12-25, today Mon 12-28.

The pool is a fake that answers each pick the way Postgres would (newest night under the SQL's own date bounds,
minus the bound holiday list). The SQL itself was also run against a real Postgres when this was built.
"""
import ast
import asyncio
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from agents.market_intelligence import collector, db, flag_detector, friday_watchlist, trading_calendar

_ET = ZoneInfo("America/New_York")
_ROOT = Path(__file__).resolve().parents[1]
D = date.fromisoformat

INTRADAY = (
    "run_intraday_flag_break_scan",
    "run_intraday_support_test_scan",
    "run_intraday_undercut_rally_scan",
    "run_intraday_ma_pullback_scan",
    "run_intraday_low_vol_rest_scan",
)
ALL_PICKS = INTRADAY + ("get_flag_watchlist", "friday_flag")


@pytest.fixture(autouse=True)
def _fresh_calendar_cache():
    """The closed-day list is cached per day; a patched calendar must not leak between tests."""
    cache = getattr(flag_detector, "_closed_weekdays", None)
    if cache:
        cache.cache_clear()
    yield
    if cache:
        cache.cache_clear()


class _Pool:
    def __init__(self, nights, current_date):
        self.nights, self.current_date, self.picked = nights, current_date, []

    def acquire(self):
        pool = self

        class _Ctx:
            async def __aenter__(self):
                return pool

            async def __aexit__(self, *a):
                return False

        return _Ctx()

    def _pick(self, sql, args):
        nights = list(self.nights)
        if "scan_date < CURRENT_DATE" in sql:
            nights = [n for n in nights if n < self.current_date]
        if "scan_date >= $1 AND scan_date <= $2" in sql:
            nights = [n for n in nights if args[0] <= n <= args[1]]
        excl = re.search(r"NOT \(scan_date = ANY\(\$(\d)::date\[\]\)\)", sql)
        if excl:
            closed = args[int(excl.group(1)) - 1]
            assert isinstance(closed, list), "NOT (x = ANY(NULL)) is NULL and would pick nothing"
            nights = [n for n in nights if n not in closed]
        self.picked.append(max(nights, default=None))
        return self.picked[-1]

    async def fetch(self, sql, *args):
        if "MAX(scan_date)" in sql:
            self._pick(sql, args)
        return []

    async def fetchval(self, sql, *args):
        return self._pick(sql, args)


def _chosen(monkeypatch, name, nights, today, current_date=None):
    today = D(today)
    pool = _Pool([D(n) for n in nights], D(current_date) if current_date else today)

    async def _get_pool():
        return pool

    monkeypatch.setattr(db, "get_pool", _get_pool)
    monkeypatch.setattr(friday_watchlist, "get_pool", _get_pool)
    monkeypatch.setattr(collector, "et_today", lambda: today)
    monkeypatch.setattr(friday_watchlist, "et_today", lambda: today)
    if name in INTRADAY:
        coro = getattr(flag_detector, name)(datetime(today.year, today.month, today.day, 11, 0, tzinfo=_ET))
    elif name == "get_flag_watchlist":
        coro = flag_detector.get_flag_watchlist()
    else:
        coro = friday_watchlist._fetch_flag(7)
    asyncio.run(coro)
    assert pool.picked, f"{name} never picked a night"
    return pool.picked[0]


@pytest.mark.parametrize("name", ALL_PICKS)
@pytest.mark.parametrize("nights, today, expected", [
    # the real case: junk rows on the Christmas holiday
    (["2026-12-23", "2026-12-24", "2026-12-25"], "2026-12-28", "2026-12-24"),
    (["2026-12-31", "2027-01-01"], "2027-01-04", "2026-12-31"),
    (["2027-01-15", "2027-01-18"], "2027-01-19", "2027-01-15"),
])
def test_the_session_after_a_holiday_reads_the_last_real_night(monkeypatch, name, nights, today, expected):
    assert _chosen(monkeypatch, name, nights, today) == D(expected)


@pytest.mark.parametrize("name", INTRADAY + ("get_flag_watchlist",))
@pytest.mark.parametrize("nights, today, current_date, expected", [
    (["2026-12-11", "2026-12-14"], "2026-12-15", None, "2026-12-14"),          # Tuesday after Monday
    (["2026-12-10", "2026-12-11"], "2026-12-14", None, "2026-12-11"),          # Monday after a normal Friday
    (["2026-12-14", "2026-12-15"], "2026-12-15", "2026-12-16", "2026-12-15"),  # evening, UTC date rolled: tonight's
    (["2026-12-11", "2026-12-14"], "2026-12-16", None, "2026-12-14"),          # the scan did not run on 12-15
])
def test_ordinary_stretches_choose_what_they_chose_before(monkeypatch, name, nights, today, current_date, expected):
    assert _chosen(monkeypatch, name, nights, today, current_date) == D(expected)


@pytest.mark.parametrize("today", ["2026-12-25", "2026-12-26", "2026-12-27"])
def test_friday_list_on_the_holiday_and_weekend_shows_the_last_session(monkeypatch, today):
    got = _chosen(monkeypatch, "friday_flag", ["2026-12-24", "2026-12-25"], today)
    assert got == D("2026-12-24")


def test_an_ordinary_stretch_excludes_nothing():
    assert flag_detector.recent_non_trading_days(D("2026-12-16")) == []
    assert flag_detector.recent_non_trading_days(D("2026-12-28")) == [D("2026-12-25")]


@pytest.mark.parametrize("name", ALL_PICKS)
def test_a_broken_calendar_is_the_old_behaviour(monkeypatch, name):
    def _boom():
        raise RuntimeError("no calendar")

    monkeypatch.setattr(trading_calendar, "_get_nyse_calendar", _boom)
    assert _chosen(monkeypatch, name, ["2026-12-24", "2026-12-25"], "2026-12-28") == D("2026-12-25")


@pytest.mark.parametrize("closed", ["2026-12-25", "2026-11-26", "2027-01-01", "2026-12-26"])
def test_the_scan_does_nothing_on_a_closed_day(monkeypatch, closed):
    async def _touched(*a, **k):
        raise AssertionError("the database was touched on a closed day")

    for reader in ("get_pool", "get_flag_universe", "insert_flag_candidate", "log_audit_event"):
        monkeypatch.setattr(db, reader, _touched)
    out = asyncio.run(flag_detector.run_flag_scan(D(closed)))
    assert out == {s: [] for s in ("TRIGGERED", "COILED", "TIGHTENING", "WATCH", "INVALIDATED", "unqualified")}


def test_the_scan_still_runs_on_a_half_day(monkeypatch):
    seen = []

    async def _universe(d):
        seen.append(d)
        return {}

    monkeypatch.setattr(db, "get_flag_universe", _universe)
    asyncio.run(flag_detector.run_flag_scan(D("2026-12-24")))
    assert seen == [D("2026-12-24")]


# ── gate: every "latest flag night" pick in agents/ carries the shared exclusion ──────────────

_PARENS = r"\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)"  # a balanced (...) group, three deep
_LATEST_NIGHT = re.compile(
    # MAX(scan_date), whatever else is selected beside it, up to the next FROM
    r"MAX\s*\(\s*(?:\w+\.)?scan_date\s*\)(?:(?!\bFROM\b)[^;])*?\bFROM\s+mi_flag_candidates\b"
    # newest row first; parentheses in the WHERE are allowed, an unmatched ")" (subquery end) is not
    r"|FROM\s+mi_flag_candidates\b(?:[^;()]|" + _PARENS + r")*?ORDER\s+BY\s+(?:\w+\.)?scan_date\s+DESC\s+LIMIT\s+1\b",
    re.I,
)
# (file, function) -> why this pick may see a holiday night
_EXCEPTIONS = {
    ("agents/market_intelligence/agent.py", "_handle_flag_query"):
        "/flags display only; agent.py is loaded by the execution service, and no holiday rows are written now",
    ("agents/market_intelligence/health_checks.py", "_missed_break_sql"):
        "freshness read (has the scan run lately), not a choice of which night to watch",
}
_MUST_CARRY = {("agents/market_intelligence/flag_detector.py", n) for n in INTRADAY + ("get_flag_watchlist",)} | {
    ("agents/market_intelligence/friday_watchlist.py", "_fetch_flag")}


def _picks_in(src: str) -> dict[str, list[str]]:
    """owner -> latest-night picks in one module: a function, or a module constant keyed by its name."""
    found: dict[str, list[str]] = {}

    def walk(node, owner):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            owner = node.name
        elif owner == "<module>" and isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            owner = getattr(target, "id", owner)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return  # a docstring, not a query
        if isinstance(node, ast.JoinedStr):
            # the SQL as written, not the source segment: f"..." f"..." would leave quotes mid-statement
            text = "".join(v.value if isinstance(v, ast.Constant) else
                           "{" + ast.get_source_segment(src, v.value) + "}" for v in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        else:
            for child in ast.iter_child_nodes(node):
                walk(child, owner)
            return
        for m in _LATEST_NIGHT.finditer(text):
            # the exclusion must sit with THIS pick, not merely somewhere in the same statement
            found.setdefault(owner, []).append(text[m.start():m.end() + 160])

    walk(ast.parse(src), "<module>")
    return found


def _picks() -> dict[tuple[str, str], list[str]]:
    found = {}
    for path in sorted((_ROOT / "agents").rglob("*.py")):
        src = path.read_text()
        if "mi_flag_candidates" in src:
            rel = path.relative_to(_ROOT).as_posix()
            found.update({(rel, owner): tails for owner, tails in _picks_in(src).items()})
    return found


def test_every_latest_night_pick_skips_holidays():
    # source-pin-ok: a structural gate over every pick in agents/; a pick nobody wrote a behaviour test for
    picks = _picks()
    assert _MUST_CARRY <= set(picks), f"the gate no longer sees: {_MUST_CARRY - set(picks)}"
    assert set(_EXCEPTIONS) <= set(picks), f"stale exception: {set(_EXCEPTIONS) - set(picks)}"
    bare = [key for key, tails in picks.items()
            if key not in _EXCEPTIONS and not all("session_night_sql(" in t for t in tails)]
    assert not bare, (f"latest-night pick without flag_detector.session_night_sql: {bare} - add it, "
                      "or list it in _EXCEPTIONS with a reason")


# ── #340 row-count drift: the scan's deliberate 0 rows on a holiday is not a collapse ─────────

@pytest.mark.parametrize("job_id, ran, rows, flagged", [
    ("flag_continuation_scan", datetime(2027, 1, 1, 17, 25, tzinfo=_ET), 0, False),   # holiday, deliberate
    ("flag_continuation_scan", datetime(2026, 12, 31, 17, 25, tzinfo=_ET), 0, True),  # a session: real collapse
    ("flag_continuation_scan", datetime(2027, 1, 1, 17, 25, tzinfo=_ET), 40, True),   # rows written: still judged
    ("some_other_job", datetime(2027, 1, 1, 17, 25, tzinfo=_ET), 0, True),
])
def test_a_holiday_with_no_flag_rows_does_not_page_the_drift_sweep(monkeypatch, job_id, ran, rows, flagged):
    from tests.test_340_row_count_drift import _run, _runs, _wire

    runs = _runs(job_id, [rows, 500, 495, 505, 490, 510, 500])
    runs[0]["started_at"] = ran
    for i, r in enumerate(runs[1:], 1):
        r["started_at"] = ran.replace(year=2026, month=12, day=20 - i)
    _wire(monkeypatch, runs)
    assert bool(_run()["drops"]) is flagged


def test_the_gate_reads_module_level_sql():
    module = 'NEW_SQL = "SELECT MAX(scan_date) FROM mi_flag_candidates WHERE scan_date < CURRENT_DATE"\n'
    assert list(_picks_in(module)) == ["NEW_SQL"]


@pytest.mark.parametrize("module", [
    'def f():\n    q = (f"SELECT MAX(scan_date) " f"FROM mi_flag_candidates WHERE {x}")\n',
    'def f():\n    q = "SELECT MAX(scan_date) AS d, COUNT(*) AS n FROM mi_flag_candidates"\n',
    'def f():\n    q = ("SELECT scan_date FROM mi_flag_candidates WHERE stage IN (\'COILED\') "\n'
    '         "ORDER BY scan_date DESC LIMIT 1")\n',
    # only the rebuilt text matches this one: on the source segment the quote seam splits the table from FROM
    'def f():\n    q = (f"SELECT MAX(scan_date) FROM " f"mi_flag_candidates WHERE {x}")\n',
], ids=["joined-fstrings", "max-beside-other-columns", "order-by-with-parens", "fstring-split-before-table"])
def test_the_gate_reads_other_pick_shapes(module):
    assert list(_picks_in(module)) == ["f"]
