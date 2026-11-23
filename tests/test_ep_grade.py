"""The EP letter grade (operator "Ok" 2026-11-22) — design docs/design/ep_score_0_100_scale_2026-11-22.md §11.

A >= 75 · B 60-74.9 · C 50-59.9 · D < 50, from the SHOWN 0-100 score, by ONE helper
(`shared.ep_scale.ep_grade`); a stored score is converted by its own scale tag first
(`ep_rubric.row_grade`). DISPLAY + REVIEW FIELD ONLY.

What this file pins:
  - the six boundaries, and that C starts exactly at the alert bar;
  - stored history: convert, then grade; no grade for the old rubric / an unknown scale / the
    "not EP-scored" placeholder 0;
  - the number printed beside a grade never contradicts it (74.9 is not printed as "75");
  - the SQL twin (the dashboard export's `ep_grade` column) gives the Python answer;
  - where it shows: alert, briefing line, /why, the trade renders, the orchestrator's renders;
  - NO DECISION PATH READS IT — the decision modules are DERIVED (every broker module, plus
    every module that defines or calls a money-path anchor) and must not name the grade at all;
    everywhere else a grade may only be formatted into text.
"""
from __future__ import annotations

import ast
import pathlib
import re
import sqlite3
import sys
from datetime import date

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from agents.market_intelligence import ep_rubric as er  # noqa: E402
from agents.market_intelligence.ep_rubric import (  # noqa: E402
    OUTPUT_SCALE_V2, SCALE_V1, SCALE_V1B, SCALE_V2, SCALE_V3, SEPARATION_BAR, apply_output_scale,
)
from shared import ep_scale  # noqa: E402
from shared.ep_scale import ep_grade, fmt_graded_score  # noqa: E402

# ── the letter ──────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("shown,letter", [
    (49.9, "D"), (50, "C"), (50.0, "C"), (59.9, "C"), (60, "B"), (60.0, "B"), (74.9, "B"),
    (75, "A"), (75.0, "A"), (97.5, "A"), (126.0, "A"), (0.0, "D"), (35.0, "D"),
])
def test_the_six_boundaries(shown, letter):
    assert ep_grade(shown) == letter


def test_no_score_no_grade():
    assert ep_grade(None) is None
    assert ep_grade("n/a") is None
    assert ep_grade(float("nan")) is None


def test_c_starts_exactly_at_the_alert_bar_and_the_bands_tile():
    """C's floor IS the bar (D = scanned, not alerted) — read from the constant, never typed
    twice. On the 0.1 grid every score has exactly one letter and the letters never go back."""
    floors = dict(ep_scale.EP_GRADE_FLOORS)
    assert floors == {"A": 75, "B": 60, "C": ep_scale.EP_ALERT_BAR}
    assert floors["C"] == SEPARATION_BAR == 50
    order = "DCBA"
    last = 0
    for tenth in range(0, 1300):
        g = ep_grade(tenth / 10)
        assert g in order and order.index(g) >= last, tenth
        last = order.index(g)
    # an alert (score at or over the bar) is never a D; a sub-bar score always is
    assert ep_grade(SEPARATION_BAR) == "C" and ep_grade(SEPARATION_BAR - 0.1) == "D"


# ── stored history: convert first, then grade ───────────────────────────────────────────────


@pytest.mark.parametrize("row,letter", [
    ({"ep_score": 75.0, "ep_score_scale": SCALE_V3}, "A"),
    ({"ep_score": 74.9, "ep_score_scale": SCALE_V3}, "B"),
    ({"ep_score": 90.0, "ep_score_scale": SCALE_V2}, "A"),      # 90 old = 75 today
    ({"ep_score": 89.9, "ep_score_scale": SCALE_V2}, "B"),      # 74.9 today
    ({"ep_score": 75.0, "ep_score_scale": SCALE_V2}, "B"),      # 75 OLD is 60 today, not an A
    ({"ep_score": 74.9, "ep_score_scale": SCALE_V2}, "C"),
    ({"ep_score": 65.0, "ep_score_scale": SCALE_V2}, "C"),      # the old bar = today's 50
    ({"ep_score": 64.9, "ep_score_scale": SCALE_V2}, "D"),
    ({"ep_score": 40.0, "ep_score_scale": SCALE_V1B}, "C"),     # internal 40 = 50 today
    ({"ep_score": 60.0, "ep_score_scale": SCALE_V1B}, "A"),     # internal 60 = 75 today
    ({"ep_score": 96.2, "alert_date": date(2026, 9, 1)}, "A"),  # no tag: by its date (v2)
    ({"ep_score": 62.0, "alert_date": date(2026, 12, 1)}, "B"),  # no tag: by its date (v3)
    ({"ep_score": 141.0, "scan_date": date(2026, 8, 26)}, "A"),  # agreement-boost days: 126
])
def test_a_stored_score_is_converted_by_its_own_scale_then_graded(row, letter):
    assert er.row_grade(row) == letter
    assert er.grade_mark(row) == f" · EP grade {letter}"
    assert er.attach_shown_score(dict(row))["ep_grade"] == letter
    assert ep_grade(er.shown_score(row)) == letter          # the letter of the SHOWN number


@pytest.mark.parametrize("row", [
    None,
    {"ep_score": None, "ep_score_scale": SCALE_V3},
    {"ep_score": 82.0, "ep_score_scale": SCALE_V1},             # old rubric: a different rubric
    {"ep_score": 82.0, "alert_date": date(2026, 7, 1)},         # ... also when resolved by date
    {"ep_score": 82.0, "ep_bar": 70, "score_side": "legacy"},   # a separation-OFF tick
    {"ep_score": 82.0},                                          # scale unknown: never guessed
    {"ep_score": 0, "ep_score_scale": SCALE_V2},                # "not EP-scored" placeholder
    {"ep_score": 0.0, "ep_score_scale": SCALE_V3},
], ids=["no-row", "no-score", "old-rubric", "old-by-date", "legacy-side", "unknown-scale",
        "placeholder-v2", "placeholder-v3"])
def test_rows_that_carry_no_grade(row):
    assert er.row_grade(row) is None
    assert er.grade_mark(row) == ""
    if row is not None:
        assert er.attach_shown_score(dict(row))["ep_grade"] is None


def test_the_row_date_is_used_only_when_the_row_has_no_stamp():
    row = {"ep_score": 90.0}
    assert er.row_grade(row) is None
    assert er.row_grade(row, row_date=date(2026, 9, 1)) == "A"       # 75 today
    assert er.row_grade(row, row_date=date(2026, 12, 1)) == "A"
    assert er.row_grade(row, row_date=date(2026, 7, 1)) is None      # old rubric
    assert er.row_grade({"live_ep_score": 80.0, "ep_score_scale": 2}, "live_ep_score") == "B"


# ── the number beside the grade ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("shown,text", [
    (74.9, "74.9"), (59.6, "59.6"), (49.5, "49.5"), (49.9, "49.9"),     # would cross a floor
    (74.4, "74"), (75.0, "75"), (75.4, "75"), (81.2, "81"), (60.0, "60"), (50.0, "50"),
    (59.4, "59"), (97.5, "98"), (62.5, "62"),
])
def test_rounding_never_carries_the_printed_number_across_a_grade_floor(shown, text):
    assert fmt_graded_score(shown) == text
    assert ep_grade(float(text)) == ep_grade(shown)


def test_the_whole_score_text_of_a_render_line():
    t = er.score_with_marks
    assert t({"ep_score": 96.2, "ep_score_scale": 2}) == "81 · EP grade A"
    assert t({"ep_score": 89.9, "ep_score_scale": 2}) == "74.9 · EP grade B"
    assert t({"ep_score": 70.0, "ep_score_scale": 1}) == "70 (old scale)"    # as before, no grade
    assert t({"ep_score": 74.9, "ep_score_scale": 1}) == "75 (old scale)"    # ungraded: plain :.0f
    assert t({"ep_score": 0, "ep_score_scale": 2}) == "0"
    assert t({"ep_score": None}) == "?"
    assert er.shown_score_text({"ep_score": 81.2}) == "81"                   # no stamp: as written


# ── the SQL twin (the dashboard export) ─────────────────────────────────────────────────────


def _sqlite(expr: str, **cols):
    expr = re.sub(r"::(SMALLINT|numeric|float8)", "", expr)
    expr = re.sub(r"DATE '(\d{4}-\d{2}-\d{2})'", r"'\1'", expr)
    con = sqlite3.connect(":memory:")
    con.create_function("ROUND", 1, lambda v: None if v is None else float(round(v)))
    names = list(cols)
    con.execute(f"CREATE TABLE t ({', '.join(names)})")
    con.execute(f"INSERT INTO t VALUES ({', '.join('?' for _ in names)})",
                [c.isoformat() if isinstance(c, date) else c for c in cols.values()])
    return con.execute(f"SELECT {expr} FROM t").fetchone()[0]


_EXPORT_VER = er.scale_version_sql("ep_score_scale", "alert_date")
_EXPORT_NOW = er.score_on_current_scale_sql("ep_score", _EXPORT_VER)
_EXPORT_GRADE = er.ep_grade_sql(_EXPORT_NOW, _EXPORT_VER, "ep_score")


@pytest.mark.parametrize("tag,d", [
    (None, date(2026, 7, 1)), (None, date(2026, 8, 26)), (None, date(2026, 11, 27)),
    (None, date(2026, 11, 28)), (1, date(2026, 9, 9)), (2, date(2026, 12, 20)),
    (3, date(2026, 9, 1)), (10, date(2026, 8, 22)), (None, None),
])
def test_the_sql_twin_grades_every_row_as_the_python_helper_does(tag, d):
    for score in (None, 0.0, 35.0, 49.9, 50.0, 59.9, 60.0, 64.9, 65.0, 74.9, 75.0, 89.9, 90.0,
                  96.2, 141.0):
        row = {"ep_score": score, "ep_score_scale": tag, "alert_date": d}
        got = _sqlite(_EXPORT_GRADE, **row)
        assert got == er.row_grade(row), (tag, d, score)


def test_the_trades_export_ships_the_grade_derived_not_stored():
    """The dashboard reads `ep_grade` off the export. The SQL file is static, so its expression
    is pinned to the Python twin; and the grade is NOT a database column anywhere — it is
    derived from the stored score and its tag on every read, so it cannot go stale."""
    # source-pin-ok: a static .sql file and the schema DDL have no behaviour a test can call;
    # the expression itself is run against the Python helper in the test above
    sql = (REPO / "scripts" / "export_trades_snapshot.sql").read_text()
    assert f"{_EXPORT_GRADE} AS ep_grade," in sql
    db_src = (REPO / "agents" / "market_intelligence" / "db.py").read_text()
    assert not re.search(r"\bep_grade\s+(TEXT|VARCHAR|CHAR)", db_src, re.I)
    assert "ADD COLUMN IF NOT EXISTS ep_grade" not in db_src


# ── where it shows ──────────────────────────────────────────────────────────────────────────


def _alert(score, tag=SCALE_V3, **kw):
    return {"ticker": "AAA", "score_tier": "HIGH", "gap_pct": 12.0, "ep_score": score,
            "ep_score_scale": tag, "catalyst_quality": "strong", "rel_volume": 5.0, **kw}


def test_the_briefing_line_shows_the_grade_beside_the_score():
    from agents.market_intelligence.briefing import _format_ep_ticker_block
    line = _format_ep_ticker_block(_alert(81.2))[0]
    assert "score *81* · EP grade A" in line
    assert "score *74.9* · EP grade B" in _format_ep_ticker_block(_alert(74.9))[0]
    bull = _format_ep_ticker_block(_alert(90.0, regime_multiplier=1.2))[0]
    assert "score *90* · EP grade A (Bull x1.2)" in bull
    mod = _format_ep_ticker_block(_alert(55.0, score_tier="MODERATE"))[0]
    assert "score 55 · EP grade C" in mod
    # a separation-OFF tick's alert is on the old rubric: the number as before, no grade
    legacy = _format_ep_ticker_block(_alert(82.0, tag=SCALE_V1))[0]
    assert "score *82*" in legacy and "EP grade" not in legacy


def test_the_why_verdict_line_shows_the_grade():
    from agents.market_intelligence.agent import _why_verdict_line
    day = date(2026, 12, 1)
    alerted = _why_verdict_line("AAA", day, {"score_tier": "HIGH", "ep_score": 81.2,
                                               "ep_score_scale": 3}, None, None, None)
    assert "HIGH 81.2 · EP grade A" in alerted
    missed = _why_verdict_line("AAA", day, None, {"filter_reason": "score 42 < bar 50",
                                                   "ep_score": 42.0, "ep_bar": 50,
                                                   "score_side": "separation"}, None, None)
    assert "(score 42 · EP grade D)" in missed
    old = _why_verdict_line("AAA", date(2026, 7, 1), {"score_tier": "HIGH", "ep_score": 81.0},
                            None, None, None)
    assert "81 (old scale)" in old and "EP grade" not in old


@pytest.mark.asyncio
async def test_the_why_catalyst_grade_record_carries_its_scale_tag(monkeypatch):
    """`/why`'s graded-name record (mi_catalyst_tier_shadow) stores `ep_score_scale`; its reader
    must return it, or the grade block and the verdict line resolve the score by DATE alone and
    a separation-OFF tick (tagged old rubric, on a new-scale date) prints a letter it has none of."""
    from agents.market_intelligence import db
    from agents.market_intelligence.agent import _format_catalyst_grade_block, _why_verdict_line
    seen = {}

    class _Conn:
        async def fetchrow(self, sql, *args):
            seen["sql"] = sql
            return None

    class _Acq:
        async def __aenter__(self):
            return _Conn()

        async def __aexit__(self, *exc):
            return False

    class _Pool:
        def acquire(self):
            return _Acq()

    async def _pool():
        return _Pool()

    monkeypatch.setattr(db, "get_pool", _pool)
    await db.get_catalyst_grade_record("AAA", date(2026, 12, 1))
    select_list = seen["sql"].split("FROM", 1)[0]
    assert re.search(r"\bep_score_scale\b", select_list)
    # what the tag decides, on the two renders that read this row
    day = date(2026, 12, 1)
    off_tick = {"scan_date": day, "live_ep_score": 82.0, "live_tier": "HIGH",
                "ep_score_scale": SCALE_V1}
    assert "EP grade" not in " ".join(_format_catalyst_grade_block(off_tick))
    assert "EP grade" not in _why_verdict_line("AAA", day, None, None, off_tick, None)
    tagged = {**off_tick, "ep_score_scale": SCALE_V3}
    assert "EP grade A" in " ".join(_format_catalyst_grade_block(tagged))


@pytest.mark.asyncio
async def test_the_ep_alert_itself_shows_the_grade(monkeypatch):
    """The alert that goes to Telegram, through the real sender. The dict is shaped like the
    live scan's result (ep_detector puts `ep_score_scale` on it; a row re-read from
    mi_ep_alerts carries the column too) — a dict with NO tag gets the number and no grade."""
    from unittest.mock import AsyncMock, patch
    from agents.market_intelligence import briefing
    from tests.test_647_machine_text_alerts_on_html_layer import _sent_html
    from tests.test_ep_alert_two_axes import OKTA

    async def sent(**kw):
        tg = AsyncMock(return_value=True)
        with patch.object(briefing, "send_telegram_message", tg):
            await briefing.send_ep_alert(dict(OKTA, gap_pct=8.0, rel_volume=2.0, **kw))
        return _sent_html(tg)

    assert "Score: <b>90</b> · EP grade A" in await sent(ep_score=90.0, ep_score_scale=SCALE_V3)
    assert "Score: <b>74.9</b> · EP grade B" in await sent(ep_score=74.9, ep_score_scale=SCALE_V3)
    assert "Score: <b>90</b> · EP grade A (Bull x1.2)" in await sent(
        ep_score=90.0, ep_score_scale=SCALE_V3, regime_multiplier=1.2)
    legacy = await sent(ep_score=82.0, ep_score_scale=SCALE_V1)          # separation OFF
    assert "Score: <b>82</b>" in legacy and "EP grade" not in legacy
    untagged = await sent(ep_score=82.0)
    assert "Score: <b>82</b>" in untagged and "EP grade" not in untagged


def test_the_closed_trade_line_shows_the_grade():
    from agents.market_intelligence.closed_trade_line import fmt_closed_line
    row = {"ticker": "AAA", "total_pnl": 120.0, "exits": [{"price": 11.0, "reason": "stop_hit"}],
           "entry_price": 10.0, "hold_days": 2, "ep_score": 96.2, "ep_score_scale": 2}
    assert "· score 81 · EP grade A" in fmt_closed_line(row)[1]
    assert fmt_closed_line({**row, "ep_score": 0})[1].endswith("· score 0")
    assert fmt_closed_line({**row, "ep_score": None})[1].endswith("· score 0")


def test_the_orchestrator_renders_the_grade_the_market_agent_attached():
    """channels/telegram.py cannot import the rubric: the market agent attaches the letter."""
    from channels.telegram import _ep_score_text
    row = er.attach_shown_score({"ep_score": 96.2, "ep_score_scale": 2})
    assert _ep_score_text(row) == "81 · EP grade A"
    assert _ep_score_text(er.attach_shown_score({"ep_score": 89.9, "ep_score_scale": 2})) == (
        "74.9 · EP grade B")
    assert _ep_score_text(er.attach_shown_score({"ep_score": 70.0, "ep_score_scale": 1})) == (
        "70 (old scale)")
    assert _ep_score_text({"ep_score": 71.0}) == "71"            # an older market agent: as before
    assert _ep_score_text({}) == "0"


# ── NO DECISION PATH READS THE GRADE ────────────────────────────────────────────────────────

_TREES = ("agents", "channels", "core", "shared")
# The functions that ARE a decision (design §11: alert, entry, slot rank, safeguard — plus the
# cross-strategy allocator and the load-bearing tier judge). The MODULES are derived from
# these: whoever defines one or calls one. A rename fails the "anchor still exists" check.
_DECISION_ANCHORS = {
    "_score_ep": "the EP score itself",
    "run_ep_scan": "the scan that decides what alerts",
    "assemble_judge_inputs": "what the tier judge is given",
    "submit_trade_entry": "the single entry funnel",
    "_check_safeguards": "every portfolio safeguard",
    "rank_board_by_rs": "the ACTING slot order (the SSoT's name for it)",
    "slot_rank_key": "the slot ranking",
    "compute_slot_rank_rows": "the slot ranking board",
    "rank_candidates": "the cross-strategy allocator",
    "select_top_n": "the cross-strategy allocator",
}
# The names that ARE the grade: the helper module's and the rubric wrapper's own names. Import
# aliases of them (`import x as y`) are followed, and so is the dict key the orchestrator reads.
_GRADE_NAMES = {"ep_grade", "ep_grade_mark", "fmt_graded_score", "EP_GRADE_FLOORS",
                "EP_GRADE_BELOW", "row_grade", "grade_mark", "shown_score_text",
                "score_with_marks", "ep_grade_sql", "_graded_value"}
_GRADE_KEY = "ep_grade"
# Functions that may HANDLE a grade outside an f-string, each named with its reason.
_GRADE_HANDLERS = {
    ("shared/ep_scale.py", "<module>"): "the definition (floors)",
    ("shared/ep_scale.py", "ep_grade"): "the definition",
    ("shared/ep_scale.py", "fmt_graded_score"): "the number printed beside a grade",
    ("shared/ep_scale.py", "ep_grade_mark"): "the text mark",
    ("agents/market_intelligence/ep_rubric.py", "_graded_value"): "convert, then grade",
    ("agents/market_intelligence/ep_rubric.py", "row_grade"): "the stored-row wrapper",
    ("agents/market_intelligence/ep_rubric.py", "grade_mark"): "the text mark of a row",
    ("agents/market_intelligence/ep_rubric.py", "shown_score_text"): "the number beside it",
    ("agents/market_intelligence/ep_rubric.py", "score_with_marks"): "the render text",
    ("agents/market_intelligence/ep_rubric.py", "ep_grade_sql"): "the SQL twin (export)",
    ("agents/market_intelligence/ep_rubric.py", "attach_shown_score"):
        "attaches the letter for the orchestrator's renders (it cannot import the rubric)",
    ("channels/telegram.py", "_ep_score_text"):
        "the orchestrator's render of a trade row's score text",
}


def _parents(tree: ast.AST) -> dict:
    out = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            out[child] = parent
    return out


_GRADE_MODULE = "shared.ep_scale"


def _imports_grade_module(node) -> bool:
    """`import shared.ep_scale [as x]` / `from shared import ep_scale` — the grade's own module
    imported WHOLE (its names then reach the code as attributes of an alias the name walk
    cannot follow, e.g. `getattr(x, ...)`). A name-import of EP_ALERT_BAR alone is not this."""
    if isinstance(node, ast.Import):
        return any(a.name == _GRADE_MODULE for a in node.names)
    pkg, _, leaf = _GRADE_MODULE.rpartition(".")
    return node.module == pkg and any(a.name == leaf for a in node.names)


def _grade_refs(tree: ast.AST) -> list[tuple[str, int, str]]:
    """Every place a module names the grade: (enclosing function, line, kind) where kind is
    'import' (an import line), 'text' (inside an f-string — formatted into a message) or
    'code' (anything else: an assignment, a comparison, a sort key, a call argument...)."""
    names = set(_GRADE_NAMES)
    for node in ast.walk(tree):                     # follow `import x as y`
        if isinstance(node, (ast.ImportFrom, ast.Import)):
            for alias in node.names:
                if alias.name.split(".")[-1] in _GRADE_NAMES and alias.asname:
                    names.add(alias.asname)
    parents = _parents(tree)
    refs = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.ImportFrom, ast.Import)):
            if any(a.name.split(".")[-1] in _GRADE_NAMES for a in node.names) or (
                    _imports_grade_module(node)):
                refs.append(("<module>", node.lineno, "import"))
            continue
        ident = None
        if isinstance(node, ast.Name):
            ident = node.id
        elif isinstance(node, ast.Attribute):
            ident = node.attr
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            ident = node.name
        elif isinstance(node, ast.keyword):
            ident = node.arg
        elif isinstance(node, ast.arg):
            ident = node.arg
        elif isinstance(node, ast.Constant) and node.value == _GRADE_KEY:
            ident = _GRADE_KEY
        if ident not in names:
            continue
        fn, in_text, cur = "<module>", False, node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn = node.name
        while cur in parents:
            cur = parents[cur]
            if isinstance(cur, ast.JoinedStr):
                in_text = True
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn == "<module>":
                fn = cur.name
        refs.append((fn, node.lineno, "text" if in_text else "code"))
    return refs


def _modules() -> dict[str, ast.AST]:
    out = {}
    for top in _TREES:
        for path in sorted((REPO / top).rglob("*.py")):
            out[str(path.relative_to(REPO))] = ast.parse(path.read_text())
    return out


def _decision_modules(mods: dict[str, ast.AST]) -> dict[str, set[str]]:
    """DERIVED: every module under a `broker/` folder, plus every module that defines or calls
    a decision anchor -> {module: the reasons it is one}."""
    out: dict[str, set[str]] = {}
    for rel, tree in mods.items():
        why = set()
        if "broker" in pathlib.PurePosixPath(rel).parts:
            why.add("broker module")
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                    node.name in _DECISION_ANCHORS):
                why.add(f"defines {node.name}")
            elif isinstance(node, ast.Call):
                f = node.func
                called = f.id if isinstance(f, ast.Name) else (
                    f.attr if isinstance(f, ast.Attribute) else None)
                if called in _DECISION_ANCHORS:
                    why.add(f"calls {called}")
        if why:
            out[rel] = why
    return out


# Derived decision modules that ALSO render operator messages, each named with its reason.
_MIXED_MODULES = {
    "agents/market_intelligence/agent.py":
        "the command router: one handler starts a scan on request (calls run_ep_scan); every "
        "other function is a Telegram render. It defines no decision.",
}


def _functions_calling_an_anchor(tree: ast.AST) -> set[str]:
    out = set()
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(fn):
            if isinstance(node, ast.Call):
                f = node.func
                called = f.id if isinstance(f, ast.Name) else (
                    f.attr if isinstance(f, ast.Attribute) else None)
                if called in _DECISION_ANCHORS:
                    out.add(fn.name)
    return out


def test_no_decision_module_names_the_grade_at_all():
    """An alert, an entry, a slot rank, a safeguard and the allocator can only read the grade
    if their module names it. None may — not in an import, not in a message, not as a dict key."""
    # source-pin-ok: "which modules decide, and does any of them name the grade" is a population
    # over source — a decision that started reading the grade would be in code no behavioural
    # test calls yet; the AST walk below is exercised on planted violations in the next test
    mods = _modules()
    decision = _decision_modules(mods)
    # every anchor still exists (a rename must not quietly empty the population) ...
    defined = {w.split(" ", 1)[1] for why in decision.values() for w in why if w.startswith("defines")}
    assert defined == set(_DECISION_ANCHORS), set(_DECISION_ANCHORS) ^ defined
    # ... and the population holds the members it exists for, BY NAME (not by count)
    mi = "agents/market_intelligence/"
    for must in ("broker/entry_pipeline.py", "broker/live_tracker.py", "broker/order_manager.py",
                 "broker/telegram_confirm.py", "broker/breakout_v1_entry.py",
                 "broker/lowcap_paper_entry.py", "ep_detector.py", "ep_slot_rank_shadow.py",
                 "cross_strategy_allocator.py", "ep_grade_judge.py", "scheduler.py"):
        assert mi + must in decision, f"{must} dropped out of the derived decision modules"
    # A module that only STARTS a decision from a command handler and also renders messages is
    # named here; its rule is per FUNCTION: the function that calls the anchor never names the
    # grade, and the rest of the module only formats it into text (the next test).
    for rel, reason in _MIXED_MODULES.items():
        why = decision[rel]
        assert all(w.startswith("calls ") for w in why), (
            f"{rel} now DEFINES a decision ({sorted(why)}) — it can no longer render the grade")
        calling_fns = _functions_calling_an_anchor(mods[rel])
        assert calling_fns, rel
        named_in = {fn for fn, _ln, _k in _grade_refs(mods[rel])}
        assert not (calling_fns & named_in), (
            f"{rel}: {sorted(calling_fns & named_in)} calls a decision anchor AND names the "
            "EP grade — split the render out of the deciding function")
        assert not [r for r in _grade_refs(mods[rel]) if r[2] == "code"], rel
    offenders = {rel: refs for rel in decision
                 if rel not in _MIXED_MODULES and (refs := _grade_refs(mods[rel]))}
    assert not offenders, (
        "a decision module names the EP letter grade — the grade is display + review only "
        "(design §11); render it in a module that decides nothing:\n  "
        + "\n  ".join(f"{rel} ({', '.join(sorted(decision[rel]))}): {refs}"
                      for rel, refs in offenders.items()))


def test_outside_its_own_helpers_a_grade_is_only_ever_formatted_into_text():
    """Everywhere else in the four shipped trees: a grade may be imported and formatted into a
    message (an f-string), nothing more — never assigned, compared, sorted on, stored or
    passed along. The few functions that handle it as a value are NAMED, with a reason."""
    # source-pin-ok: the property is about every use site in four trees, including ones no test
    # calls; an AST walk with named exceptions is the only decidable form (as test 13 of the
    # 0-100 invariant file)
    mods = _modules()
    code_sites = {(rel, fn) for rel, tree in mods.items()
                  for fn, _ln, kind in _grade_refs(tree) if kind == "code"}
    unexpected = code_sites - set(_GRADE_HANDLERS)
    assert not unexpected, (
        "the EP grade is handled as a VALUE here (not just formatted into text) — read the "
        f"site, then name it in _GRADE_HANDLERS with its reason: {sorted(unexpected)}")
    stale = set(_GRADE_HANDLERS) - code_sites
    assert not stale, f"_GRADE_HANDLERS names sites that no longer exist: {sorted(stale)}"
    # no handler lives in a decision module
    assert not {rel for rel, _fn in _GRADE_HANDLERS} & set(_decision_modules(mods))
    # the render sites exist (the walk is seeing text uses, not nothing)
    text_mods = {rel for rel, tree in mods.items()
                 if any(kind == "text" for _f, _l, kind in _grade_refs(tree))}
    mi = "agents/market_intelligence/"
    assert {mi + "briefing.py", mi + "agent.py", mi + "closed_trade_line.py",
            mi + "scanned_report.py", mi + "db.py"} <= text_mods


@pytest.mark.parametrize("snippet,kind", [
    ("from shared.ep_scale import ep_grade", "import"),
    ("import shared.ep_scale", "import"),
    ("import shared.ep_scale as _sc", "import"),
    ("from shared import ep_scale", "import"),
    ("from agents.market_intelligence.ep_rubric import row_grade as _rg\nx = _rg(a)", "code"),
    ("if row_grade(alert) == 'A':\n    size = 2", "code"),
    ("alerts.sort(key=lambda a: a['ep_grade'])", "code"),
    ("ok = alert.get('ep_grade') in ('A', 'B')", "code"),
    ("tier = er.row_grade(alert)", "code"),
    ("record = {'ep_grade': g}", "code"),
    ("def f(a):\n    return grade_mark(a)", "code"),
    ("msg = f'score {s}{grade_mark(a)}'", "text"),
])
def test_the_gate_can_see_what_it_is_for(snippet, kind):
    """Not vacuous: the same walk flags each shape a decision could take, and tells a message
    from a value."""
    kinds = {k for _fn, _ln, k in _grade_refs(ast.parse(snippet))}
    assert kind in kinds, (snippet, kinds)


def test_a_planted_decision_module_is_caught():
    mods = {"agents/market_intelligence/broker/x.py": ast.parse("a = 1"),
            "agents/market_intelligence/y.py": ast.parse(
                "async def go(c):\n    await submit_trade_entry(c)\n    return f'{grade_mark(c)}'"),
            "agents/market_intelligence/z.py": ast.parse("print(f'{grade_mark(r)}')")}
    decision = _decision_modules(mods)
    assert set(decision) == {"agents/market_intelligence/broker/x.py",
                             "agents/market_intelligence/y.py"}
    assert _functions_calling_an_anchor(mods["agents/market_intelligence/y.py"]) == {"go"}
    assert {fn for fn, _l, _k in _grade_refs(mods["agents/market_intelligence/y.py"])} == {"go"}
    assert _grade_refs(mods["agents/market_intelligence/y.py"])      # text use still counts
    assert not _grade_refs(mods["agents/market_intelligence/broker/x.py"])
