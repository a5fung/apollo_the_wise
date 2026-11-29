"""#533 Change 6 — the catalyst-tier FLIP MONITOR (2026-08-22, operator-signed).

The flip is a negative test (operator: "flip now and revert when wrong ... and have a
condition to test if we're right or not and monitor"), so the monitor IS the safety story:
these tests pin the three revert triggers, the acting-side resolution (never inferred from
dates), the once-per-member P1 dedupe, the stand-down when the revert flag is off, and that
the alert message names the trigger, the numbers, and the EXACT revert command.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.market_intelligence import health_checks as hc
from agents.market_intelligence import db as _db
from agents.market_intelligence import briefing as _brief

_FRI = date(2026, 8, 21)  # a Friday


def _weekday(d: date) -> bool:
    return d.weekday() < 5


# ── pure evaluators ──────────────────────────────────────────────────────────────────


def test_high_drop_fires_only_when_fall_exceeds_50_pct():
    assert hc._evaluate_lattice_high_drop(0.9, 2.0) is not None      # 55% fall -> fire
    assert hc._evaluate_lattice_high_drop(1.0, 2.0) is None          # exactly 50% -> no
    assert hc._evaluate_lattice_high_drop(1.5, 2.0) is None          # 25% fall -> no
    f = hc._evaluate_lattice_high_drop(0.5, 2.0)
    assert f["drop_pct"] == 75.0 and f["recent_avg"] == 0.5 and f["prior_avg"] == 2.0


def test_high_drop_never_fires_from_a_zero_baseline():
    """Nothing to fall FROM — a cold lane is trigger (c)'s job, not (b)'s."""
    assert hc._evaluate_lattice_high_drop(0.0, 0.0) is None


def test_acting_tier_is_decided_by_live_side_never_by_date():
    assert hc._lattice_acting_tier("lattice", "strong", "routine") == "routine"
    assert hc._lattice_acting_tier("llm", "routine", "strong") == "routine"
    assert hc._lattice_acting_tier(None, "routine", "strong") == "routine"  # pre-column rows = llm era


def test_fixture_loader_returns_members_and_skips_excluded():
    members = hc._load_must_not_miss_members()
    assert members is not None
    assert ("MRNA", "2026-08-19") in members
    assert all(t != "TDIC" for t, _ in members)  # excluded=True member stays out


def test_fixture_loader_returns_None_not_empty_on_import_failure(monkeypatch):
    """None (never []) so the caller can tell 'P1 trigger DARK' from 'no members'."""
    import types
    monkeypatch.setitem(sys.modules, "tests.fixtures.must_not_miss_eps",
                        types.ModuleType("tests.fixtures.must_not_miss_eps"))
    assert hc._load_must_not_miss_members() is None


# ── trigger (b) era-scope fix (2026-08-24) — pure helpers ──────────────────────────────


def test_era_windows_self_heal_once_flip_is_outside_the_lookback_span():
    """Flip far before the whole 37-day lookback -> byte-identical to the pre-fix windows
    (the fix must not permanently narrow trigger (b)), and scoped=False so the post-flip
    floor at the call site is correctly bypassed too (see the holiday-week test below)."""
    day = date(2026, 9, 1)
    recent, prior, scoped = hc._lattice_era_windows(day, date(2026, 1, 1))
    recent_orig = hc._lattice_trading_days(day, hc._LATTICE_RECENT_DAYS)
    prior_orig = [d for d in hc._lattice_trading_days(
        day, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS) if d not in set(recent_orig)]
    assert recent == recent_orig
    assert prior == prior_orig
    assert scoped is False


def test_era_windows_split_at_the_flip_drop_not_move(monkeypatch):
    """Flip lands inside the lookback span: 'recent' keeps only trading days on/after it,
    'prior' keeps only trading days before it, and a day on the wrong side of its ORIGINAL
    bucket is dropped rather than reassigned (see _lattice_era_windows docstring)."""
    monkeypatch.setattr(hc, "_is_trading_day", _weekday)
    day = date(2026, 8, 24)          # Monday
    flip = date(2026, 8, 22)         # Saturday -- first trading day on/after it is 08-24
    recent, prior, scoped = hc._lattice_era_windows(day, flip)
    assert recent == [date(2026, 8, 24)]
    assert all(d < flip for d in prior)
    assert date(2026, 8, 21) not in recent and date(2026, 8, 21) not in prior
    assert scoped is True


class _FlipDateConn:
    """Isolated fake for _lattice_flip_date's own source-priority tests."""

    def __init__(self, safeguard_row=None, shadow_row=None, raise_on=()):
        self.safeguard_row = safeguard_row
        self.shadow_row = shadow_row
        self.raise_on = set(raise_on)

    async def fetchrow(self, sql, *args):
        if "mi_safeguard_state" in sql:
            if "safeguard_state" in self.raise_on:
                raise RuntimeError("boom")
            return self.safeguard_row
        if "mi_catalyst_tier_shadow" in sql:
            if "shadow" in self.raise_on:
                raise RuntimeError("boom")
            return self.shadow_row
        raise AssertionError(f"unexpected query: {sql}")


@pytest.mark.asyncio
async def test_flip_date_prefers_the_safeguard_state_transition():
    conn = _FlipDateConn(safeguard_row={"flip_date": date(2026, 8, 22)},
                          shadow_row={"flip_date": date(2026, 8, 24)})
    d, source = await hc._lattice_flip_date(conn)
    assert (d, source) == (date(2026, 8, 22), "safeguard_state")


@pytest.mark.asyncio
async def test_flip_date_falls_back_to_the_shadow_acting_record():
    """No safeguard_state row (the expected case — the flip shipped via a code default,
    never an explicit toggle write) -> the acting-record MIN, not a guess."""
    conn = _FlipDateConn(safeguard_row=None, shadow_row={"flip_date": date(2026, 8, 22)})
    d, source = await hc._lattice_flip_date(conn)
    assert (d, source) == (date(2026, 8, 22), "shadow_acting_record")


@pytest.mark.asyncio
async def test_flip_date_falls_back_to_the_hardcoded_constant_when_both_are_empty():
    conn = _FlipDateConn(safeguard_row=None, shadow_row=None)
    d, source = await hc._lattice_flip_date(conn)
    assert (d, source) == (hc._LATTICE_FLIP_DATE_FALLBACK, "hardcoded_fallback")


def test_the_fallback_constant_IS_the_shared_rule_eras_boundary_not_a_private_copy():
    """#665: `_LATTICE_FLIP_DATE_FALLBACK` used to carry its own `date(2026, 8, 22)` literal —
    the exact #533 score-separation date `rule_eras.SEP_SCORE_DATE` already names. `is` (not
    `==`) proves it is the SAME object, not a coincidentally-equal duplicate that could drift
    the next time either date is touched. MUTATION: revert the fallback assignment to its own
    `date(2026, 8, 22)` literal instead of `SEP_SCORE_DATE` — `==` below still holds (the VALUE
    is unchanged) but `is` fails, since `date(2026, 8, 22) is date(2026, 8, 22)` constructs a
    second object rather than reusing the one `rule_eras.py` defines."""
    from agents.market_intelligence.rule_eras import SEP_SCORE_DATE
    assert hc._LATTICE_FLIP_DATE_FALLBACK is SEP_SCORE_DATE
    assert hc._LATTICE_FLIP_DATE_FALLBACK == date(2026, 8, 22)


@pytest.mark.asyncio
async def test_flip_date_falls_through_a_query_error_to_the_next_source():
    conn = _FlipDateConn(raise_on={"safeguard_state"},
                          shadow_row={"flip_date": date(2026, 8, 24)})
    d, source = await hc._lattice_flip_date(conn)
    assert (d, source) == (date(2026, 8, 24), "shadow_acting_record")


# ── the runner ───────────────────────────────────────────────────────────────────────


class _FakeConn:
    """Routes by SQL substring; fetchrow (audit dedupe) returns None unless set.

    `flip_date`: when set, answers the trigger-(b) flip-date lookup via the
    mi_catalyst_tier_shadow MIN(scan_date) route (source 2). `safeguard_transition`: when
    set, answers it via the mi_safeguard_state route (source 1, preferred). Neither set ->
    both flip-date queries return no row -> `_lattice_flip_date` falls through to the
    hardcoded fallback, exactly like a fresh/never-toggled DB."""

    def __init__(self, shadow_rows=None, alert_rows=None, dedupe_hit=False,
                 flip_date=None, safeguard_transition=None, supply=None,
                 prevented_rows=None, unknown_rows=None, market_gap=None, breach=None,
                 cs_supply=None):
        # #736 (2026-11-28): `market_gap` = {date: SPY open gap %} answered in the supply
        # query's `market_gap_pct` column (a date absent from it reads an ordinary +0.1%;
        # an explicit None = SPY had no usable row). `breach` = {date: rows missing a prior
        # close} answered by the mi_audit_log read, or an Exception to make that read fail.
        # Both default to "no day is excluded", so every older test judges what it always did.
        self.market_gap = market_gap or {}
        self.cs_supply = cs_supply or {}   # REPORTED-ONLY common-stock count per day
        self.breach = breach
        self.saw_args = []
        self.shadow_rows = shadow_rows or []
        self.alert_rows = alert_rows or []
        self.dedupe_hit = dedupe_hit
        self.flip_date = flip_date
        self.safeguard_transition = safeguard_transition
        # #666 (2026-09-19): rows for `_lattice_prevented_alerts`' join query — pre-joined
        # (mi_catalyst_tier_shadow x mi_ep_scan_log) result rows, never simulating the JOIN
        # itself. None -> [] (no named preventions), the conservative default every OTHER
        # trigger-(b) test in this file relies on.
        self.prevented_rows = prevented_rows or []
        # #666 half (b), 2026-09-21: grouped rows for `_lattice_unknown_share`, shaped
        # [{"looking": <expct_looking|"(unwritten)">, "n": int}]. None -> [], i.e. the
        # fact-check made NO grade changes in the window, which withholds the revert SQL —
        # the same conservative default `prevented_rows` keeps.
        self.unknown_rows = unknown_rows or []
        # `supply` (trigger (b)'s denominator, 2026-08-26): None -> a FLAT tape, which makes
        # the supply-normalised statistic mathematically identical to the old per-trading-day
        # one (constant supply cancels), so every pre-existing trigger-(b) assertion keeps
        # measuring what it was written to measure. Pass a {date: gapping-stock-count} dict to
        # vary the tape; a date ABSENT from that dict is 'not measured' (no row at all), which
        # is NOT the same as a zero-supply day.
        self.supply = supply
        self.saw_sql = []

    _FLAT_SUPPLY = 20

    async def fetch(self, sql, *args):
        self.saw_sql.append(sql)
        # #666: checked BEFORE the generic "mi_catalyst_tier_shadow" branch below — the
        # prevented-alerts query joins that table too, so it would otherwise be swallowed by
        # the (unrelated) `shadow_rows` dispatch and returned in the WRONG shape.
        if "score_breakdown" in sql:
            return self.prevented_rows
        # #666 half (b): must also be checked BEFORE the generic shadow branch — it groups
        # the same table and would otherwise be answered in the wrong shape.
        if "expct_looking" in sql:
            return self.unknown_rows
        if "mi_daily_closes" in sql:
            span_start, span_end = args[2], args[1]
            if self.supply is None:
                days, d = [], span_start
                while d <= span_end:
                    days.append((d, self._FLAT_SUPPLY))
                    d += timedelta(days=1)
            else:
                days = [(d, n) for d, n in sorted(self.supply.items())
                        if span_start <= d <= span_end]
            self.saw_args.append(args)
            return [{"trade_date": d, "rows_with_open": 12_300, "supply": n,
                     "supply_common_stock": self.cs_supply.get(d, n // 2),
                     "market_gap_pct": self.market_gap.get(d, 0.1)}
                    for d, n in days]
        if "mi_audit_log" in sql:
            if isinstance(self.breach, Exception):
                raise self.breach
            return [{"d": d, "n_missing": n} for d, n in (self.breach or {}).items()]
        if "mi_catalyst_tier_shadow" in sql:
            return self.shadow_rows
        if "mi_ep_alerts" in sql:
            return self.alert_rows
        return []

    async def fetchrow(self, sql, *args):
        if "mi_safeguard_state" in sql:
            if self.safeguard_transition is None:
                return None
            return {"flip_date": self.safeguard_transition}
        if "mi_catalyst_tier_shadow" in sql:
            if self.flip_date is None:
                return None
            return {"flip_date": self.flip_date}
        return {"?": 1} if self.dedupe_hit else None


def _patch_common(monkeypatch, toggle=True):
    audit = AsyncMock()
    tg = AsyncMock(return_value=True)
    monkeypatch.setattr(_db, "get_runtime_toggle", AsyncMock(return_value=toggle))
    monkeypatch.setattr(_db, "log_audit_event", audit)
    monkeypatch.setattr(_brief, "send_telegram_message", tg)
    monkeypatch.setattr(hc, "_is_trading_day", _weekday)
    return audit, tg


def _alert_rows(day, recent_high, prior_high, zero_last_n=0):
    """Weekday rows over the 37-day span: prior window prior_high HIGHs/day, recent window
    recent_high HIGHs/day; the last zero_last_n trading days get 0 rows entirely."""
    rows, zeroed = [], 0
    d, i = day, 0
    while i < hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS:
        if _weekday(d):
            in_recent = i < hc._LATTICE_RECENT_DAYS
            if in_recent and zeroed < zero_last_n:
                zeroed += 1  # no row at all — a genuinely silent day
            else:
                high = recent_high if in_recent else prior_high
                rows.append({"alert_date": d, "n": max(high, 1), "high_n": high})
        from datetime import timedelta
        d -= timedelta(days=1)
        i += 1
    return rows


@pytest.mark.asyncio
async def test_stands_down_when_the_revert_flag_is_off(monkeypatch):
    audit, tg = _patch_common(monkeypatch, toggle=False)
    out = await hc.run_catalyst_lattice_monitor(conn=_FakeConn(), today=_FRI)
    assert out["enabled"] is False and out["triggers"] == []
    tg.assert_not_called()
    audit.assert_not_called()


@pytest.mark.asyncio
async def test_healthy_day_is_totally_silent(monkeypatch):
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=3, prior_high=3))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert out["triggers"] == [] and out["errors"] == []
    tg.assert_not_called()
    audit.assert_not_called()


@pytest.mark.asyncio
async def test_trigger_a_member_graded_routine_by_the_acting_side(monkeypatch):
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(
        shadow_rows=[{"scan_date": date(2026, 8, 19), "ticker": "MRNA",
                      "live_quality_last": "strong", "shadow_tier_last": "routine",
                      "live_side": "lattice"}],
        alert_rows=_alert_rows(_FRI, recent_high=3, prior_high=3))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    kinds = [t["kind"] for t in out["triggers"]]
    assert kinds == ["p1_member_routine"]
    msg = tg.call_args[0][0]
    assert "MRNA" in msg and "P1 MISS" in msg
    assert hc._LATTICE_REVERT_SQL in msg          # the EXACT revert command
    events = [c.args[0] for c in audit.call_args_list]
    assert "catalyst_lattice_monitor_alert" in events
    assert "catalyst_lattice_p1_miss" in events


@pytest.mark.asyncio
async def test_trigger_a_same_side_llm_row_uses_llm_grade_and_dedupe_holds(monkeypatch):
    audit, tg = _patch_common(monkeypatch)
    # live_side='llm': the LLM grade acted; lattice saying routine must NOT fire
    conn = _FakeConn(
        shadow_rows=[{"scan_date": date(2026, 8, 19), "ticker": "MRNA",
                      "live_quality_last": "strong", "shadow_tier_last": "routine",
                      "live_side": "llm"}],
        alert_rows=_alert_rows(_FRI, recent_high=3, prior_high=3))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert out["triggers"] == []
    # and an ALREADY-announced miss stays announced-once (dedupe row present)
    conn = _FakeConn(
        shadow_rows=[{"scan_date": date(2026, 8, 19), "ticker": "MRNA",
                      "live_quality_last": "strong", "shadow_tier_last": "routine",
                      "live_side": "lattice"}],
        alert_rows=_alert_rows(_FRI, recent_high=3, prior_high=3),
        dedupe_hit=True)
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert out["triggers"] == []


@pytest.mark.asyncio
async def test_trigger_b_high_collapse_names_the_numbers(monkeypatch):
    """A genuine halving, with the flip well outside the whole lookback span (self-healed —
    see _lattice_era_windows), MUST still fire exactly as before the era-scope fix.

    2026-09-23 (operator noise triage): this fixture has no hard evidence alongside it, so
    since the SEND gate (below) it no longer pages — it's the exact shape that paged three
    nights running (09-21/22/23) with the same "revert NOT indicated" verdict. Message-text
    assertions moved to test_trigger_b_unexplained_does_not_block_a_hard_evidence_revert,
    which keeps a P1 alongside (b) so the message still gets sent and can still be read;
    this test now only pins that the trigger data + the withhold reason are unchanged and
    that nothing pages for a correlation-only, no-hard-evidence finding."""
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=1, prior_high=4),
                      flip_date=date(2026, 1, 1))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert [t["kind"] for t in out["triggers"]] == ["high_conversion_drop"]
    t = out["triggers"][0]
    # a FLAT tape makes the supply-normalised statistic identical to the old per-day one —
    # the halving is still a halving, and the raw per-day figures are still reported.
    assert t["recent_avg"] == 1.0 and t["prior_avg"] == 4.0 and t["drop_pct"] == 75.0
    assert t["recent_supply"] > 0 and t["prior_supply"] > 0
    assert t["flip_date"] == "2026-01-01" and t["flip_date_source"] == "shadow_acting_record"
    # #666 (2026-09-19): a RATE comparison alone — no named prevented alerts recorded — must
    # no longer print the revert SQL. This is the exact case that tripped 2026-09-15 at
    # p=0.086: printing revert SQL here would be exactly the WOULD-FAIL-IF this fix exists for.
    assert t["shortfall"] == 15.0 and t["prevented"] == [] and t["accounts_for_shortfall"] is False
    assert out["revert_withheld_reason"] == "correlation_unexplained"
    # MUTATION PROVEN (2026-09-23): removing the SEND gate's `reason is None` check made this
    # withheld-and-no-hard-evidence case page again; restored before commit.
    assert tg.called is False
    # the audit row is unconditional — still written with the withhold reason (also pinned in
    # test_the_withhold_reason_is_in_the_audit_row).
    assert any(c.args[0] == "catalyst_lattice_monitor_alert" for c in audit.call_args_list)


@pytest.mark.asyncio
async def test_trigger_b_prints_sql_when_named_preventions_account_for_the_shortfall(monkeypatch):
    """The complement of the test above: when the fact-check's OWN named preventions (real
    rows, by ticker and date) cover the whole shortfall, a revert IS grounded in evidence and
    the SQL prints again — naming exactly what it prevented, not a rate.

    MUTATION PROVEN: hardcoding the trigger dict's `"accounts_for_shortfall"` to `False`
    (bypassing `_lattice_b_accounts_for_shortfall` entirely) made
    `len(t["prevented"]) == 5 and t["accounts_for_shortfall"] is True` fail on the second half
    (`False is True`) while `len == 5` still held — proving this test exercises the WIRING
    (the trigger dict actually carries the helper's verdict), not just the helper itself
    (which is unit-tested separately); restored before commit."""
    audit, tg = _patch_common(monkeypatch)
    recent = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS)
    assert len(recent) == 5          # this fixture's shortfall (5.0) assumes exactly 5 days
    # one prevented alert per recent trading day — real recorded rows, not a rate: a `strong`
    # verdict (acted) that would have scored `game_changer` (raw) and cleared the 70 bar.
    prevented_rows = [
        {"scan_date": d, "ticker": f"TICK{i}", "live_quality_last": "game_changer",
         "shadow_tier_last": "strong", "gap_pct": 12.0, "ep_score": 65.0, "ep_bar": 70.0,
         "score_side": "separation", "acted_catalyst_quality": "strong",
         "score_breakdown": {"gap": 15, "liquidity": 10, "catalyst": 15, "float": 0,
                             "vol_conviction": 0, "theme_bonus": 0}}
        for i, d in enumerate(recent)]
    # #666 half (b), added 2026-09-21: the SQL now needs BOTH halves — the count must account
    # for the shortfall AND the decisions must not have rested mostly on an `unknown` input.
    # 1 unknown of 5 (20%) is qualified, so this test's original intent is preserved.
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=0, prior_high=1),
                      flip_date=date(2026, 1, 1), prevented_rows=prevented_rows,
                      unknown_rows=[{"looking": "forward", "n": 4},
                                    {"looking": "unknown", "n": 1}])
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    t = [x for x in out["triggers"] if x["kind"] == "high_conversion_drop"][0]
    assert t["shortfall"] == 5.0
    assert len(t["prevented"]) == 5 and t["accounts_for_shortfall"] is True
    assert {p["ticker"] for p in t["prevented"]} == {f"TICK{i}" for i in range(5)}
    assert all(p["acted_score"] == 65.0 and p["counterfactual_score"] == 90.0
               for p in t["prevented"])
    msg = tg.call_args[0][0]
    assert "PREVENTED 5 alert(s)" in msg
    assert "TICK0" in msg and "65.0 -&gt; 90.0" in msg   # HTML-escaped "->" (Telegram HTML mode)
    assert hc._LATTICE_REVERT_SQL in msg
    assert out["revert_withheld_reason"] is None


@pytest.mark.asyncio
async def test_trigger_b_unexplained_does_not_block_a_hard_evidence_revert(monkeypatch):
    """The withhold is scoped to trigger (b) ALONE. A real P1 miss (a labelled EP graded
    routine) is hard evidence, not a correlation — its SQL must still print even while (b)
    fires unexplained alongside it.

    MUTATION PROVEN: hardcoding `_hard_evidence_present = False` in the source (ignoring the
    P1/zero-day check) made `hc._LATTICE_REVERT_SQL in msg` fail — the SQL was withheld even
    with a real named EP miss present; restored before commit."""
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(
        shadow_rows=[{"scan_date": date(2026, 8, 19), "ticker": "MRNA",
                      "live_quality_last": "strong", "shadow_tier_last": "routine",
                      "live_side": "lattice"}],
        alert_rows=_alert_rows(_FRI, recent_high=1, prior_high=4),
        flip_date=date(2026, 1, 1))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    kinds = {t["kind"] for t in out["triggers"]}
    assert kinds == {"p1_member_routine", "high_conversion_drop"}
    b = [t for t in out["triggers"] if t["kind"] == "high_conversion_drop"][0]
    assert b["accounts_for_shortfall"] is False          # (b) alone is still unexplained...
    # Same fixture as test_trigger_b_high_collapse_names_the_numbers (recent_high=1,
    # prior_high=4) — a genuine halving, still reported by name even though the SQL prints
    # for a different reason (P1) than the halving itself would justify alone.
    assert b["recent_avg"] == 1.0 and b["prior_avg"] == 4.0 and b["drop_pct"] == 75.0
    assert b["shortfall"] == 15.0 and b["prevented"] == []
    msg = tg.call_args[0][0]
    assert "CONVERTING LESS OF WHAT THE TAPE OFFERS" in msg
    assert "75.0%" in msg and "2026-01-01" in msg
    assert "ZERO alerts it prevented" in msg and "shortfall of 15.0" in msg
    assert hc._LATTICE_REVERT_SQL in msg                 # ...but the P1 miss still prints it
    assert out["revert_withheld_reason"] is None
    assert tg.called is True                             # hard evidence present -> still pages


@pytest.mark.asyncio
async def test_a_withheld_correlation_only_finding_does_not_page(monkeypatch):
    """2026-09-23 (operator noise triage): a same-day triage of four noise alerts found this
    one — `revert_withheld_reason == "correlation_unexplained"` with nothing else to act on —
    paged three nights running (09-21/22/23) with the identical verdict "revert NOT
    indicated" (the other three noise alerts were unrelated: the retired-detector watch,
    this monitor's overdue-review nag, and the truncation check). The audit row is the
    permanent record either way; only the Telegram SEND is gated on there being something to
    act on (a hard trigger, or a revert actually indicated).

    MUTATION PROVEN: reverting the `if _hard_evidence_present or reason is None:` guard back
    to an unconditional send makes `tg.called is False` fail (`True is False`); restored
    before commit."""
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=1, prior_high=4),
                      flip_date=date(2026, 1, 1))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert out["revert_withheld_reason"] == "correlation_unexplained"
    assert tg.called is False
    payloads = [c.args for c in audit.call_args_list if c.args[0] == "catalyst_lattice_monitor_alert"]
    assert len(payloads) == 1  # the audit row is unconditional — unaffected by the SEND gate


@pytest.mark.asyncio
async def test_the_withhold_reason_is_in_the_audit_row(monkeypatch):
    """The 2026-09-11 lesson pinned in test_lattice_revert_needs_evidence_638.py — a decision
    surface must record its own input — extended to the SECOND withholding reason (#666).

    MUTATION PROVEN: hardcoding the audit payload's `"revert_withheld_reason"` key to `None`
    in the source made `payloads[0]["revert_withheld_reason"] == "correlation_unexplained"`
    fail (`None == "correlation_unexplained"`); restored before commit."""
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=1, prior_high=4),
                      flip_date=date(2026, 1, 1))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert out["revert_withheld_reason"] == "correlation_unexplained"
    import json as _json
    payloads = [_json.loads(c.args[2]) for c in audit.call_args_list
                if c.args[0] == "catalyst_lattice_monitor_alert"]
    assert len(payloads) == 1
    assert payloads[0]["revert_withheld_reason"] == "correlation_unexplained"


# (the pure `_lattice_b_accounts_for_shortfall` threshold is pinned once, in
# tests/test_666_prevented_alerts_not_correlation.py, alongside the rest of #666's new logic)


# ── the actual 2026-08-24 incident: collapse predates the flip ─────────────────────────

# The real prod HIGH-alert series that misfired trigger (b) on 2026-08-24 (see the module
# header comment above _LATTICE_FLIP_DATE_FALLBACK). The collapse starts 08-17, five trading
# days before the flip (08-22, a Saturday -- the first trading day it could act on is 08-24).
# 08-03 is filled in at a level consistent with the rest of that week (not verified prod data)
# purely so the 30-trading-day prior window has no phantom zero-count day at its edge.
_REAL_INCIDENT_HIGH = {
    date(2026, 8, 3): 9,
    date(2026, 8, 4): 10, date(2026, 8, 5): 8, date(2026, 8, 6): 8, date(2026, 8, 7): 10,
    date(2026, 8, 10): 4, date(2026, 8, 11): 4, date(2026, 8, 12): 6, date(2026, 8, 13): 5,
    date(2026, 8, 14): 4,
    date(2026, 8, 17): 1, date(2026, 8, 18): 1, date(2026, 8, 19): 3, date(2026, 8, 20): 2,
    date(2026, 8, 21): 1,
    date(2026, 8, 24): 0,   # "today had zero alerts" — the only trading day so far ON/AFTER
                            # the flip, per the incident description
}
_REAL_INCIDENT_ROWS = [{"alert_date": d, "n": n, "high_n": n}
                       for d, n in _REAL_INCIDENT_HIGH.items()]


@pytest.mark.asyncio
async def test_trigger_b_does_not_fire_on_the_real_pre_flip_collapse(monkeypatch):
    """The actual 2026-08-24 incident, reproduced: the collapse is entirely pre-flip and
    there is only 1 post-flip trading day so far (today, zero alerts) -- must NOT fire, and
    the fix must not have silently made the OLD (unscoped) code fail to fire on the same
    numbers -- prove the old math genuinely would have (the bug was real, not a test
    artifact). Also pins the interaction requirement 5 flags: today's zero alerts must NOT
    trip trigger (c) alone -- 08-21 (the prior trading day) was non-zero, so (c) correctly
    waits for a SECOND consecutive silent day, exactly as it must."""
    audit, tg = _patch_common(monkeypatch)
    today = date(2026, 8, 24)   # Monday -- the first trading day on/after the Sat 08-22 flip
    flip = date(2026, 8, 22)
    conn = _FakeConn(alert_rows=_REAL_INCIDENT_ROWS, flip_date=flip)
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=today)
    assert all(t["kind"] != "high_conversion_drop" for t in out["triggers"])
    assert all(t["kind"] != "zero_alert_days" for t in out["triggers"])   # only 1 silent day
    tg_calls = [c.args[0] for c in tg.call_args_list]
    assert not any("CONVERTING LESS OF WHAT THE TAPE OFFERS" in m for m in tg_calls)

    # the OLD, unscoped math on these exact numbers WOULD have fired -- this is what tonight's
    # alert said before the fix (the transcript's "66.6% drop"), confirming the fix changed a
    # real false positive, not a no-op.
    old_recent = hc._lattice_trading_days(today, hc._LATTICE_RECENT_DAYS)
    old_prior = [d for d in hc._lattice_trading_days(
        today, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS) if d not in set(old_recent)]
    old_recent_avg = sum(_REAL_INCIDENT_HIGH.get(d, 0) for d in old_recent) / len(old_recent)
    old_prior_avg = sum(_REAL_INCIDENT_HIGH.get(d, 0) for d in old_prior) / len(old_prior)
    assert hc._evaluate_lattice_high_drop(old_recent_avg, old_prior_avg) is not None


@pytest.mark.asyncio
async def test_trigger_b_suppressed_when_too_few_post_flip_trading_days(monkeypatch):
    """Isolates the floor from window-scoping: a real-looking collapsed ratio in the 3
    trading days since the flip must NOT fire -- there simply isn't enough post-flip data
    yet to judge a halving (below _LATTICE_MIN_POST_FLIP_TRADING_DAYS)."""
    audit, tg = _patch_common(monkeypatch)
    flip = date(2026, 8, 10)     # Monday
    today = date(2026, 8, 12)    # Wednesday -- 3 trading days on/after the flip
    rows = []
    d, i = today, 0
    while i < hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS:
        if _weekday(d):
            high = 1 if d >= flip else 4   # a real-looking halving if it were allowed to fire
            rows.append({"alert_date": d, "n": high, "high_n": high})
        d -= timedelta(days=1)
        i += 1
    conn = _FakeConn(alert_rows=rows, flip_date=flip)
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=today)
    assert all(t["kind"] != "high_conversion_drop" for t in out["triggers"])


@pytest.mark.asyncio
async def test_trigger_b_not_blocked_by_a_holiday_week_once_the_flip_is_old(monkeypatch):
    """The post-flip floor must gate ONLY an ACTUAL partial post-flip window (scoped=True at
    the call site). A routine NYSE holiday week -- _lattice_trading_days(day, 7) returns 4,
    not 5, ~9-10x/yr -- must never permanently silence trigger (b) once the flip is old
    enough that _lattice_era_windows returns scoped=False. Without the scoped guard at the
    call site, this genuine halving would go unreported every holiday week, forever."""
    audit, tg = _patch_common(monkeypatch)
    today = date(2026, 9, 4)      # Friday
    holiday = date(2026, 9, 3)    # a Thursday inside the recent-7-day window, dropped as a
                                  # weekday holiday so the recent trading-day count is 4

    def _is_td(d):
        return _weekday(d) and d != holiday

    monkeypatch.setattr(hc, "_is_trading_day", _is_td)
    flip = date(2026, 1, 1)       # long before the whole lookback span -> scoped=False
    conn = _FakeConn(alert_rows=_alert_rows(today, recent_high=1, prior_high=4),
                      flip_date=flip)
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=today)
    assert [t["kind"] for t in out["triggers"]] == ["high_conversion_drop"]
    assert out["triggers"][0]["recent_days"] == 4


@pytest.mark.asyncio
async def test_trigger_c_two_consecutive_zero_alert_trading_days(monkeypatch):
    audit, tg = _patch_common(monkeypatch)
    # last 2 trading days silent; earlier recent days busy enough that (b) stays quiet
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=4, prior_high=4, zero_last_n=2))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert [t["kind"] for t in out["triggers"]] == ["zero_alert_days"]
    assert out["triggers"][0]["days"] == ["2026-08-21", "2026-08-20"]
    msg = tg.call_args[0][0]
    assert "ZERO-ALERT DAYS" in msg and "2026-08-21" in msg
    assert hc._LATTICE_REVERT_SQL in msg


@pytest.mark.asyncio
async def test_trigger_c_still_fires_with_a_live_post_flip_era(monkeypatch):
    """Requirement 5, pinned directly: trigger (c) is untouched by the era-scope fix, checked
    with `today` actually INSIDE the post-flip era (unlike the test above, whose `today`
    predates even the hardcoded fallback flip date, so trigger (b) is inert throughout it and
    never exercises the era-scoping code alongside (c) in the same run)."""
    audit, tg = _patch_common(monkeypatch)
    today = date(2026, 8, 25)   # Tuesday, 1 trading day after the flip's first acting day
    flip = date(2026, 8, 22)
    conn = _FakeConn(alert_rows=_alert_rows(today, recent_high=4, prior_high=4, zero_last_n=2),
                      flip_date=flip)
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=today)
    assert [t["kind"] for t in out["triggers"]] == ["zero_alert_days"]
    assert out["triggers"][0]["days"] == ["2026-08-25", "2026-08-24"]


@pytest.mark.asyncio
async def test_one_zero_day_does_not_fire_trigger_c(monkeypatch):
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=4, prior_high=4, zero_last_n=1))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert all(t["kind"] != "zero_alert_days" for t in out["triggers"])


@pytest.mark.asyncio
async def test_unreachable_fixture_is_loud_never_silent(monkeypatch):
    """P1 trigger going DARK is itself alert-worthy — a warning fires (3-day dedupe),
    an error is recorded, and the other two triggers still run."""
    audit, tg = _patch_common(monkeypatch)
    monkeypatch.setattr(hc, "_load_must_not_miss_members", lambda: None)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=3, prior_high=3))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert {"fixture": "unreachable"} in out["errors"]
    assert out["triggers"] == []
    warn = tg.call_args[0][0]
    assert "DARK" in warn and "must_not_miss" in warn


def test_revert_sql_targets_the_one_flag():
    """The command the operator gets must flip exactly the `catalyst_tier_lattice`
    safeguard row the runtime toggle reads — the documented #400a idiom."""
    assert "'catalyst_tier_lattice'" in hc._LATTICE_REVERT_SQL
    assert "'global'" in hc._LATTICE_REVERT_SQL and "'off'" in hc._LATTICE_REVERT_SQL
    assert "ON CONFLICT (safeguard, account_mode)" in hc._LATTICE_REVERT_SQL


# ── trigger (b) SUPPLY NORMALISATION (2026-08-26) ──────────────────────────────────────
#
# Alert volume is a function of SUPPLY, and supply is seasonal (operator, after the second
# false fire in two days: "we are at the tail end of earnings season, so gap-ups (and downs)
# shrink naturally"). These tests pin the redefinition: the trigger fires on a fall in the
# share of available gap supply we CONVERT, never on a fall in raw alert count. Nothing here
# encodes an expected EP rate — the operator explicitly forbade assuming one.
#
# Real production series, 2026-07-06 -> 2026-08-24, captured once and read many
# (scripts/probes/_alertdrop_capture_out.psv, Q10 alert counts + Q5 tape breadth; the study is
# docs/analysis/alert_volume_collapse_2026-08-24.md). HIGH alerts, live source only, and the
# number of stocks whose open gapped >=10% past the D-1 universe floors that day.
_REAL_HIGH = {
    (7, 6): 1, (7, 7): 1, (7, 8): 1, (7, 9): 0, (7, 10): 2,
    (7, 13): 0, (7, 14): 2, (7, 15): 3, (7, 16): 0, (7, 17): 0,
    (7, 20): 2, (7, 21): 1, (7, 22): 2, (7, 23): 1, (7, 24): 2,
    (7, 27): 2, (7, 28): 1, (7, 29): 2, (7, 30): 7, (7, 31): 6,
    (8, 3): 2, (8, 4): 10, (8, 5): 8, (8, 6): 8, (8, 7): 10,
    (8, 10): 4, (8, 11): 4, (8, 12): 6, (8, 13): 5, (8, 14): 4,
    (8, 17): 1, (8, 18): 1, (8, 19): 3, (8, 20): 2, (8, 21): 1,
    (8, 24): 0,
}
_REAL_SUPPLY = {
    (7, 6): 27, (7, 7): 10, (7, 8): 5, (7, 9): 47, (7, 10): 16,
    (7, 13): 5, (7, 14): 49, (7, 15): 10, (7, 16): 14, (7, 17): 11,
    (7, 20): 17, (7, 21): 56, (7, 22): 8, (7, 23): 12, (7, 24): 9,
    (7, 27): 19, (7, 28): 14, (7, 29): 17, (7, 30): 133, (7, 31): 82,
    (8, 3): 8, (8, 4): 79, (8, 5): 38, (8, 6): 46, (8, 7): 60,
    (8, 10): 10, (8, 11): 17, (8, 12): 82, (8, 13): 19, (8, 14): 24,
    (8, 17): 11, (8, 18): 16, (8, 19): 21, (8, 20): 36, (8, 21): 25,
    (8, 24): 19,
}
_REAL_HIGH_D = {date(2026, m, d): n for (m, d), n in _REAL_HIGH.items()}
_REAL_SUPPLY_D = {date(2026, m, d): n for (m, d), n in _REAL_SUPPLY.items()}
_REAL_ROWS = [{"alert_date": d, "n": n, "high_n": n} for d, n in _REAL_HIGH_D.items()]
_OLD_FLIP = date(2026, 1, 1)   # flip far outside the lookback -> era scoping self-heals off,
                               # so the STATISTIC itself is what these tests judge


@pytest.mark.asyncio
async def test_trigger_b_stays_quiet_on_the_real_earnings_trough(monkeypatch):
    """THE FALSE FIRE THIS CHANGE EXISTS FOR. On the real 2026-08-24 series the raw
    per-trading-day form fires (1.4 alerts/day vs 4.19 — the alert that actually went out),
    but the tape had thinned from ~36 to ~23 gapping stocks a day and our conversion of it
    barely moved. The supply-normalised form must NOT fire — and the old math on the SAME
    numbers must, or this test proves nothing."""
    audit, tg = _patch_common(monkeypatch)
    today = date(2026, 8, 24)
    conn = _FakeConn(alert_rows=_REAL_ROWS, flip_date=_OLD_FLIP, supply=_REAL_SUPPLY_D)
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=today)
    assert all(t["kind"] != "high_conversion_drop" for t in out["triggers"])
    assert out["errors"] == []          # quiet because it MEASURED, not because it stalled

    recent = hc._lattice_trading_days(today, hc._LATTICE_RECENT_DAYS)
    prior = [d for d in hc._lattice_trading_days(
        today, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS) if d not in set(recent)]
    # the OLD statistic on these exact numbers WOULD have fired
    assert hc._evaluate_lattice_high_drop(
        sum(_REAL_HIGH_D.get(d, 0) for d in recent) / len(recent),
        sum(_REAL_HIGH_D.get(d, 0) for d in prior) / len(prior)) is not None
    # ...and the new one does not, by 1 HIGH alert — it is NOT a mute
    r_sup = sum(_REAL_SUPPLY_D[d] for d in recent)
    p_rate = (sum(_REAL_HIGH_D.get(d, 0) for d in prior)
              / sum(_REAL_SUPPLY_D[d] for d in prior))
    assert sum(_REAL_HIGH_D.get(d, 0) for d in recent) == 7
    assert int(hc._LATTICE_HIGH_DROP_FRACTION * p_rate * r_sup) == 6   # 7 would have to be <=6


@pytest.mark.asyncio
async def test_trigger_b_fires_when_conversion_breaks_on_the_same_thin_tape(monkeypatch):
    """The property that matters: a genuinely broken funnel still trips it on a THIN tape.
    Identical supply to the test above (the real, thinned 2026-08 tape) — only our alerts are
    gone. Must fire, or the change is a mute dressed as a fix."""
    audit, tg = _patch_common(monkeypatch)
    today = date(2026, 8, 24)
    broken = dict(_REAL_HIGH_D)
    for d in (date(2026, 8, 18), date(2026, 8, 19), date(2026, 8, 20), date(2026, 8, 21)):
        broken[d] = 0
    rows = [{"alert_date": d, "n": n, "high_n": n} for d, n in broken.items()]
    conn = _FakeConn(alert_rows=rows, flip_date=_OLD_FLIP, supply=_REAL_SUPPLY_D)
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=today)
    t = [x for x in out["triggers"] if x["kind"] == "high_conversion_drop"]
    assert t, "a conversion collapse on a thin tape MUST fire"
    assert t[0]["recent_high_n"] == 0 and t[0]["recent_supply"] == 117
    assert t[0]["prior_high_n"] == 88 and t[0]["prior_supply"] == 761
    assert t[0]["drop_pct"] == 100.0
    msg = tg.call_args[0][0]
    assert "CONVERTING LESS OF WHAT THE TAPE OFFERS" in msg
    assert "117" in msg and "761" in msg          # the tape is named, not hidden
    assert hc._LATTICE_REVERT_SQL in msg


@pytest.mark.asyncio
async def test_a_supply_only_collapse_does_not_fire_but_a_conversion_one_does(monkeypatch):
    """The clean A/B, and the whole point of the change. The ALERT series is identical in
    both halves — 4 HIGH/day falling to 1 HIGH/day, a 75% raw collapse that the old form
    fires on either way. Only the tape differs. Tape falls 75% too -> conversion is flat ->
    silent. Tape unchanged -> conversion falls 75% -> fires."""
    audit, tg = _patch_common(monkeypatch)
    span = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS)
    recent = set(hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS))

    thin = {d: (10 if d in recent else 40) for d in span}
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=1, prior_high=4),
                      flip_date=_OLD_FLIP, supply=thin)
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert all(t["kind"] != "high_conversion_drop" for t in out["triggers"])

    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=1, prior_high=4),
                      flip_date=_OLD_FLIP, supply={d: 40 for d in span})
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert [t["kind"] for t in out["triggers"]] == ["high_conversion_drop"]
    assert out["triggers"][0]["drop_pct"] == 75.0


@pytest.mark.asyncio
async def test_the_2026_08_22_scan_log_logging_boundary_cannot_create_a_signal(monkeypatch):
    """#570 made the two silent D-1 universe floors log a row from 2026-08-22, so
    `mi_ep_scan_log`'s distinct-ticker count jumps ~18/day to ~222/day across that date for
    logging reasons alone. The DENOMINATOR must be immune: the supply query it runs applies
    the $5 / 50k-share universe floors inside SQL, so the sub-$5 names that class consists of
    are excluded identically on BOTH sides of the boundary.

    ⚠ Scoped to the denominator deliberately (#666, 2026-09-19): a HEALTHY day (recent_high ==
    prior_high, no drop) never calls `_lattice_prevented_alerts`, so `mi_ep_scan_log` is still
    untouched HERE — but on a day trigger (b) actually fires, the monitor DOES read it (via a
    join against mi_catalyst_tier_shadow, filtered to the LATTICE's own acting rows), to name
    the alerts the fact-check prevented. That is a separate, attributed read, not the
    unfiltered ticker-count this test guards against — see
    tests/test_666_prevented_alerts_not_correlation.py."""
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=3, prior_high=3),
                      flip_date=_OLD_FLIP)
    await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert not any("mi_ep_scan_log" in s for s in conn.saw_sql)
    supply_sql = [s for s in conn.saw_sql if "mi_daily_closes" in s]
    assert len(supply_sql) == 1
    assert "prev_close >= $4" in supply_sql[0] and "prev_volume >= $5" in supply_sql[0]
    assert hc._LATTICE_SUPPLY_MIN_PREV_CLOSE == 5.0
    assert hc._LATTICE_SUPPLY_MIN_PREV_VOLUME == 50_000


@pytest.mark.asyncio
async def test_trigger_b_suppressed_when_the_tape_cannot_be_measured(monkeypatch):
    """No denominator -> no conversion judgement. Silent (and recorded as an error) rather
    than falling back to raw counts: falling back is the false fire this change removes."""
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=1, prior_high=4),
                      flip_date=_OLD_FLIP, supply={})
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert out["triggers"] == []
    assert {"supply": "unmeasurable"} in out["errors"]
    tg.assert_not_called()


@pytest.mark.asyncio
async def test_a_day_with_no_supply_row_is_dropped_from_BOTH_windows(monkeypatch):
    """An unmeasured day must never be read as zero supply — that would inflate the other
    window's rate and manufacture a fire. Here the whole RECENT window is unmeasured while
    the alerts on it collapse; with 'absent == 0 supply' this would fire."""
    audit, tg = _patch_common(monkeypatch)
    span = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS)
    recent = set(hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS))
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=0, prior_high=4),
                      flip_date=_OLD_FLIP,
                      supply={d: 30 for d in span if d not in recent})
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert all(t["kind"] != "high_conversion_drop" for t in out["triggers"])
    assert {"supply": "unmeasurable"} in out["errors"]


@pytest.mark.asyncio
async def test_a_partial_close_ingest_is_not_a_measured_day():
    """A day whose mi_daily_closes rows are missing their open price would score as zero
    supply and inflate the other window's rate. It must be dropped as UNMEASURED instead."""
    class _Conn:
        async def fetch(self, sql, *args):
            return [{"trade_date": date(2026, 8, 20), "rows_with_open": 12_300, "supply": 36},
                    {"trade_date": date(2026, 8, 21), "rows_with_open": 12, "supply": 0}]

    got = await hc._lattice_supply_by_date(_Conn(), date(2026, 8, 1), date(2026, 8, 21))
    assert got == {date(2026, 8, 20): 36}


@pytest.mark.asyncio
async def test_supply_read_failure_is_empty_not_an_exception():
    class _Conn:
        async def fetch(self, sql, *args):
            raise RuntimeError("boom")

    assert await hc._lattice_supply_by_date(_Conn(), date(2026, 8, 1), date(2026, 8, 21)) == {}


@pytest.mark.asyncio
async def test_trigger_c_message_carries_the_tape_context_but_still_fires(monkeypatch):
    """Trigger (c) is deliberately NOT supply-normalised — two silent days on a live money
    path is worth a look even when the tape is the cause. What changed is that the message now
    carries each day's gap supply and the trailing conversion rate, so it can be dismissed at
    a glance. It must still fire, and it must not print a forecast."""
    audit, tg = _patch_common(monkeypatch)
    span = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=4, prior_high=4, zero_last_n=2),
                      flip_date=_OLD_FLIP, supply={d: 30 for d in span})
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    t = [x for x in out["triggers"] if x["kind"] == "zero_alert_days"]
    assert t and t[0]["days"] == ["2026-08-21", "2026-08-20"]
    assert t[0]["supply"] == [30, 30]
    assert t[0]["trailing_per_100"] is not None
    msg = tg.call_args[0][0]
    assert "ZERO-ALERT DAYS" in msg and "opened" in msg.lower()
    assert "per 100" in msg and "not a verdict" in msg
    assert hc._LATTICE_REVERT_SQL in msg


@pytest.mark.asyncio
async def test_trigger_c_still_fires_when_the_tape_is_unmeasurable(monkeypatch):
    """The one thing trigger (c) must never do is go quiet. No supply data -> it still fires,
    with the context marked unknown rather than omitted."""
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=4, prior_high=4, zero_last_n=2),
                      flip_date=_OLD_FLIP, supply={})
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert [t["kind"] for t in out["triggers"]] == ["zero_alert_days"]
    assert out["triggers"][0]["supply"] == [None, None]
    assert "?" in tg.call_args[0][0]


def test_the_supply_floors_in_the_message_follow_the_constants():
    """MUTATION TARGET: moving _LATTICE_SUPPLY_MIN_PREV_CLOSE / _MIN_PREV_VOLUME and leaving the
    alert text saying "$5+ / 50k+".

    This whole alert was rewritten because its words described a different measure than the one
    it computed ("gapping" for what is really an OPEN vs the prior close). Retyping the floors as
    literal text left the identical trap one line down: the comment beside those constants
    already says they mirror ep_detector "as of 2026-08-26", i.e. they are expected to move.
    """
    from agents.market_intelligence import health_checks as hc

    assert hc._lattice_supply_floors({}) == (
        f"prior close ${hc._LATTICE_SUPPLY_MIN_PREV_CLOSE:.0f}+, prior-day volume "
        f"{hc._LATTICE_SUPPLY_MIN_PREV_VOLUME / 1000:.0f}k+ shares")
    moved = {"supply_min_prev_close": 8.0, "supply_min_prev_volume": 250_000}
    assert hc._lattice_supply_floors(moved) == "prior close $8+, prior-day volume 250k+ shares"
    assert hc._lattice_supply_floors({"supply_min_prev_close": 3.0,
                                      "supply_min_prev_volume": 500}) == (
        "prior close $3+, prior-day volume 500+ shares")

    src = __import__("pathlib").Path(
        "agents/market_intelligence/health_checks.py").read_text(encoding="utf-8")
    render = src[src.index('elif t["kind"] == "high_conversion_drop":'):]
    render = render[:render.index("out[\"lines\"]") if "out[\"lines\"]" in render else len(render)]
    assert "prior close $5+" not in render, (
        "a supply floor is hardcoded in the operator-facing text again — render it from the "
        "trigger's own values via _lattice_supply_floors")


# ── #666 half (b) — the share of decisions taken on an `unknown` input ────────────────────
#
# Half (a) says what the fact-check DID. Half (b) says whether it was ENTITLED to. His question
# on 2026-09-15 was "is the fact checking good or bad? Help us decide" — and a demotion taken
# because the forward-guidance read came back `unknown` is the monitor acting on an ABSENCE, not
# finding anything. Measured by hand that day: `unknown` on 4 of the 9 game_changer cases since
# 2026-08-22, so ~44% of what mattered was decided without the input.


@pytest.mark.asyncio
async def test_the_message_states_the_unknown_share_and_names_the_mix(monkeypatch):
    """2026-09-23: this fixture is correlation-only (no prevented rows) and would now be
    withheld from SEND on its own — a P1 shadow row is added purely so the message still
    gets composed and sent, so this test can keep reading it; that hard-evidence trigger is
    incidental to what's being pinned here (the unknown-share wording), not the point."""
    audit, tg = _patch_common(monkeypatch)
    conn = _FakeConn(
        shadow_rows=[{"scan_date": date(2026, 8, 19), "ticker": "MRNA",
                      "live_quality_last": "strong", "shadow_tier_last": "routine",
                      "live_side": "lattice"}],
        alert_rows=_alert_rows(_FRI, recent_high=0, prior_high=1),
        flip_date=date(2026, 1, 1),
        unknown_rows=[{"looking": "unknown", "n": 4},
                      {"looking": "forward", "n": 4},
                      {"looking": "mixed_fwd", "n": 1}])
    await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    msg = tg.call_args[0][0]
    assert "9 grade change(s)" in msg, msg
    assert "4 (44%)" in msg, msg          # the hand-measured share, reproduced by the code
    assert "unknown 4" in msg and "forward 4" in msg, msg


@pytest.mark.asyncio
async def test_a_majority_unknown_WITHHOLDS_the_revert_sql(monkeypatch):
    """THE DoD's second half: the SQL is withheld when EITHER the count cannot account for the
    shortfall OR the decisions were mostly taken without the input. Here the count accounts
    fully — so only half (b) can be withholding it."""
    audit, tg = _patch_common(monkeypatch)
    recent = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS)
    prevented_rows = [
        {"scan_date": d, "ticker": f"TICK{i}", "live_quality_last": "game_changer",
         "shadow_tier_last": "routine", "acted_catalyst_quality": "routine",
         "gap_pct": 12.0, "ep_score": 65.0, "ep_bar": 70.0, "score_side": "separation",
         "score_breakdown": {"catalyst": 15, "gap": 20, "rvol": 10, "float_rotation": 5,
                             "vol_conviction": 0, "theme_bonus": 0}}
        for i, d in enumerate(recent)]
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=0, prior_high=1),
                     flip_date=date(2026, 1, 1), prevented_rows=prevented_rows,
                     unknown_rows=[{"looking": "unknown", "n": 4},
                                   {"looking": "forward", "n": 1}])
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    t = [x for x in out["triggers"] if x["kind"] == "high_conversion_drop"][0]
    assert len(t["prevented"]) == 5, "half (a) must still account for the shortfall here"
    assert t["accounts_for_shortfall"] is False, "80% unknown must withhold"
    assert out["revert_withheld_reason"] == "correlation_unexplained"
    # 2026-09-23 (operator noise triage): withheld + no hard evidence alongside it -> nothing
    # to act on, so the SEND itself is gated too now (the audit row stays unconditional).
    assert tg.called is False
    assert any(c.args[0] == "catalyst_lattice_monitor_alert" for c in audit.call_args_list)


@pytest.mark.asyncio
async def test_an_unreadable_share_withholds_rather_than_reading_as_fine(monkeypatch):
    """'Could not check' must never read as 'checked and fine' — the same contract
    _lattice_prevented_alerts keeps with uncountable=None."""
    audit, tg = _patch_common(monkeypatch)

    class _Boom(_FakeConn):
        async def fetch(self, sql, *args):
            if "expct_looking" in sql:
                raise RuntimeError("db down")
            return await super().fetch(sql, *args)

    conn = _Boom(alert_rows=_alert_rows(_FRI, recent_high=0, prior_high=1),
                 flip_date=date(2026, 1, 1))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    t = [x for x in out["triggers"] if x["kind"] == "high_conversion_drop"][0]
    assert t["accounts_for_shortfall"] is False
    assert out["revert_withheld_reason"] == "correlation_unexplained"
    # 2026-09-23 (operator noise triage): withheld + no hard evidence -> the SEND is gated
    # too (the "Could NOT read" wording is still composed into the audit-logged verdict's
    # withhold reason; it just no longer pages on its own).
    assert tg.called is False
    assert any(c.args[0] == "catalyst_lattice_monitor_alert" for c in audit.call_args_list)


@pytest.mark.asyncio
async def test_a_malformed_row_cannot_take_the_nightly_page_down(monkeypatch):
    """The first draft built the value map OUTSIDE the try, so a row missing `looking` raised
    KeyError straight out of a function whose contract is that it cannot break the monitor.
    Caught by the existing suite going red, not by review."""
    audit, tg = _patch_common(monkeypatch)

    class _Junk(_FakeConn):
        async def fetch(self, sql, *args):
            if "expct_looking" in sql:
                return [{"nope": 1}]
            return await super().fetch(sql, *args)

    conn = _Junk(alert_rows=_alert_rows(_FRI, recent_high=0, prior_high=1),
                 flip_date=date(2026, 1, 1))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert any(x["kind"] == "high_conversion_drop" for x in out["triggers"])
    # 2026-09-23: the page-down check is that it doesn't CRASH, not that it pages — this
    # fixture is withheld + no hard evidence (same as the other correlation-only cases
    # above), so since the SEND gate it correctly stays silent; the audit row is the proof
    # the monitor still ran to completion and recorded a verdict.
    assert out["revert_withheld_reason"] == "correlation_unexplained"
    assert tg.called is False
    assert any(c.args[0] == "catalyst_lattice_monitor_alert" for c in audit.call_args_list)


def test_the_qualifier_treats_no_decisions_and_no_read_alike():
    """Both mean 'nothing here justifies a revert', and both must withhold."""
    assert hc._lattice_b_unknown_qualifies({"n": 4, "unknown": 1, "share": 0.25}) is True
    assert hc._lattice_b_unknown_qualifies({"n": 4, "unknown": 3, "share": 0.75}) is False
    assert hc._lattice_b_unknown_qualifies({"n": 2, "unknown": 1, "share": 0.5}) is True
    assert hc._lattice_b_unknown_qualifies({"n": 0, "unknown": 0, "share": None}) is False
    assert hc._lattice_b_unknown_qualifies({"n": None, "share": None}) is False
    assert hc._lattice_b_unknown_qualifies(None) is False


@pytest.mark.asyncio
async def test_rows_that_never_recorded_the_read_are_counted_APART_from_unknown():
    """NULL is not `unknown`. NULL means the column was never written for that row; `unknown`
    means the read RAN and came back empty-handed. Folding them together would inflate the
    share with rows that never asked the question.

    ⚠ THIS COVERS THE SHAPING HALF ONLY, and the gap is stated rather than papered over: the
    SQL maps NULL -> '(unwritten)' via COALESCE, and mutating that COALESCE to 'unknown' leaves
    the whole suite GREEN, because the fake routes by SQL substring and cannot exercise a
    WHERE/COALESCE clause. Same for the `shadow_tier_last IS DISTINCT FROM live_quality_last`
    restriction that makes this the DECISIONS rather than every row looked at — mutating it away
    is also green. Both are verified against prod by hand instead (2026-09-21: `unknown` 39 of
    148 shadow rows since 08-22), and a DB-backed test is the only thing that would pin them."""
    class _C:
        async def fetch(self, sql, *args):
            return [{"looking": "unknown", "n": 2}, {"looking": "forward", "n": 2},
                    {"looking": "(unwritten)", "n": 6}]
    got = await hc._lattice_unknown_share(_C(), [date(2026, 9, 21)])
    assert got["n"] == 4, "the unwritten rows leaked into the denominator"
    assert got["unknown"] == 2 and got["share"] == 0.5
    assert got["unwritten"] == 6
    assert "(unwritten)" not in got["by_value"]


@pytest.mark.asyncio
async def test_an_empty_window_reads_as_no_decisions_not_as_a_failure():
    got = await hc._lattice_unknown_share(object(), [])
    assert got == {"n": 0, "unknown": 0, "share": None, "unwritten": 0, "by_value": {}}


@pytest.mark.asyncio
async def test_zero_alert_days_do_not_page_when_the_tier_change_could_not_have_caused_them(monkeypatch):
    """2026-09-30 (operator: "Yes, reduce noise"): two quiet days on a quiet tape paged a message
    that cancelled itself ("A revert is NOT indicated"). When the check shows the #533 change
    lowered no scored grade in the window, the zero-alert-days trigger goes to the audit row only.
    MUTATION: restoring the old `_hard_evidence_present or reason is None` send gate makes
    `tg.called is False` fail."""
    audit, tg = _patch_common(monkeypatch)
    monkeypatch.setattr(hc, "_lattice_retier_rows", AsyncMock(return_value=[{"row": 1}]))
    monkeypatch.setattr(hc, "lattice_lowered_nothing", lambda rows: True)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=4, prior_high=4, zero_last_n=2))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert [t["kind"] for t in out["triggers"]] == ["zero_alert_days"]
    assert out["revert_withheld_reason"] == "lattice_inert"
    assert tg.called is False
    assert any(c.args[0] == "catalyst_lattice_monitor_alert" for c in audit.call_args_list)


@pytest.mark.asyncio
async def test_zero_alert_days_still_page_when_the_tier_change_acted(monkeypatch):
    """The other side: the change DID lower a scored grade in the window, so a revert could
    matter — the page goes out with the revert command."""
    audit, tg = _patch_common(monkeypatch)
    monkeypatch.setattr(hc, "_lattice_retier_rows", AsyncMock(return_value=[{"row": 1}]))
    monkeypatch.setattr(hc, "lattice_lowered_nothing", lambda rows: False)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=4, prior_high=4, zero_last_n=2))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert out["revert_withheld_reason"] is None
    assert tg.called is True and hc._LATTICE_REVERT_SQL in tg.call_args[0][0]


# ── #736 (2026-11-28) — trigger (b)'s yardstick: two kinds of day that are not judged, and a
# REPORTED-ONLY common-stock supply (supply itself counts ALL tickers) ────────────────────
#
# The 17:30 run recorded `high_conversion_drop` five evenings running, 11-23..11-27, while
# the lattice lowered one name all week. Two causes, both in the YARDSTICK (operator ruling
# 'Aligned': keep the lattice, fix the monitor): one market-wide gap day (11-23, SPY +5.0%)
# carrying most of the window's supply, and a day the scan lost the prior close on 2,414
# tickers (11-27). A common-stock-only supply was tried and DROPPED (the replay showed it
# fires MORE); supply counts every ticker and the common-stock count is reported only. Replay of every weekday since the flip:
# scripts/probes/_lattice_fix_1128/replay_out.md.
#
# Real production series 2026-10-22 -> 2026-11-27, captured once (history.out in that folder):
# ALL-TICKER supply (anything opening 10%+ past the floors), live HIGH alerts, SPY open gap.
_NOV_ALL_SUPPLY = {
    (10, 22): 10, (10, 23): 7, (10, 26): 8, (10, 27): 15, (10, 28): 16, (10, 29): 24,
    (10, 30): 37, (11, 2): 6, (11, 3): 19, (11, 4): 45, (11, 5): 50, (11, 6): 113,
    (11, 9): 19, (11, 10): 15, (11, 11): 79, (11, 12): 25, (11, 13): 12, (11, 16): 22,
    (11, 17): 5, (11, 18): 8, (11, 19): 15, (11, 20): 4, (11, 23): 524, (11, 24): 13,
    (11, 25): 45, (11, 27): 43,
}
# the same days counted over common stocks / ADRs only — REPORTED ONLY, no decision rests on it
_NOV_STOCK_SUPPLY = {
    (10, 22): 3, (10, 23): 6, (10, 26): 8, (10, 27): 11, (10, 28): 8, (10, 29): 18,
    (10, 30): 10, (11, 2): 4, (11, 3): 15, (11, 4): 25, (11, 5): 36, (11, 6): 39,
    (11, 9): 9, (11, 10): 10, (11, 11): 15, (11, 12): 4, (11, 13): 12, (11, 16): 4,
    (11, 17): 4, (11, 18): 5, (11, 19): 1, (11, 20): 1, (11, 23): 244, (11, 24): 5,
    (11, 25): 1, (11, 27): 12,
}
_NOV_HIGH = {
    (10, 23): 0, (10, 26): 0, (10, 27): 3, (10, 28): 2, (10, 29): 1, (10, 30): 1,
    (11, 3): 4, (11, 4): 3, (11, 5): 3, (11, 6): 1, (11, 9): 1, (11, 11): 4, (11, 12): 1,
    (11, 13): 0, (11, 16): 1, (11, 17): 1, (11, 19): 2, (11, 23): 2, (11, 24): 2,
}
_NOV_SUPPLY_D = {date(2026, m, d): n for (m, d), n in _NOV_ALL_SUPPLY.items()}
_NOV_CS_D = {date(2026, m, d): n for (m, d), n in _NOV_STOCK_SUPPLY.items()}
_NOV_ROWS = [{"alert_date": date(2026, m, d), "n": max(n, 1), "high_n": n}
             for (m, d), n in _NOV_HIGH.items()]
_NOV_23, _NOV_27 = date(2026, 11, 23), date(2026, 11, 27)
_NOV_MARKET_GAP = {_NOV_23: 5.00, _NOV_27: 1.28}
_NOV_BREACH = {_NOV_27: 2414}


def _nov_weekday(d):   # Thanksgiving 2026-11-26 is a weekday with no session
    return d.weekday() < 5 and d != date(2026, 11, 26)


def _b(out):
    return [t for t in out["triggers"] if t["kind"] == "high_conversion_drop"]


@pytest.mark.asyncio
async def test_736_the_real_11_27_evening_is_silent_and_says_which_days_it_dropped(
        monkeypatch, caplog):
    """THE FALSE PAGE THIS CHANGE EXISTS FOR, on the real series. With the market-wide gap
    day and the blind-scan day left out of both sides, 11-24/11-25 converted 2 HIGH out of 58
    gapping tickers against 28 out of 554 before — conversion ROSE. MUTATION (second
    half): the SAME numbers with neither day dropped fire, or this proves nothing."""
    _patch_common(monkeypatch)
    monkeypatch.setattr(hc, "_is_trading_day", _nov_weekday)
    conn = _FakeConn(alert_rows=_NOV_ROWS, flip_date=_OLD_FLIP, supply=_NOV_SUPPLY_D,
                     market_gap=_NOV_MARKET_GAP, breach=_NOV_BREACH, cs_supply=_NOV_CS_D)
    with caplog.at_level("INFO", logger=hc.logger.name):
        out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_NOV_27)
    assert _b(out) == []
    # the log line the 17:30 verify reads (positive record), with no read-failure warning
    line = next(r.getMessage() for r in caplog.records if "trigger (b) judged" in r.getMessage())
    assert line.startswith(
        "catalyst_lattice_monitor: trigger (b) judged 2 recent + 22 prior day(s); dropped from "
        "both sides: 2026-11-23 (the whole market gapped: SPY opened +5.0%); "
        "2026-11-27 (the scan was missing the prior close on 2414 tickers)"), line
    assert "reported only: common-stock supply recent" in line
    assert not [r for r in caplog.records if "supply read failed" in r.getMessage()]
    # the POSITIVE record — present on a silent run, so "no page" is never the only evidence
    assert out["trigger_b_excluded_days"] == {
        "recent": [
            {"date": "2026-11-23", "reason": "market_wide_gap", "spy_open_gap_pct": 5.0},
            {"date": "2026-11-27", "reason": "scan_prev_close_missing",
             "rows_missing_prev_close": 2414}],
        "prior": []}

    _patch_common(monkeypatch)
    monkeypatch.setattr(hc, "_is_trading_day", _nov_weekday)
    conn = _FakeConn(alert_rows=_NOV_ROWS, flip_date=_OLD_FLIP, supply=_NOV_SUPPLY_D)
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_NOV_27)
    t = _b(out)
    assert len(t) == 1, "with nothing dropped the 11-23 gap day swamps the window and fires"
    assert t[0]["recent_supply"] == 625 and t[0]["recent_high_n"] == 4


@pytest.mark.asyncio
async def test_736_a_real_conversion_drop_on_ordinary_days_still_fires(monkeypatch):
    """NOT A MUTE. A dropped day sits in the window and the ordinary days around it lose
    three quarters of their conversion: it fires, on the ordinary days only, and the payload
    and the audit row both name the day that was left out."""
    audit, tg = _patch_common(monkeypatch)
    span = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS)
    recent = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS)
    gap_day = recent[2]
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=1, prior_high=4),
                     flip_date=_OLD_FLIP, supply={d: 40 for d in span},
                     market_gap={gap_day: 3.4})
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    t = _b(out)
    assert len(t) == 1 and t[0]["drop_pct"] == 75.0
    assert t[0]["recent_days"] == len(recent) - 1
    assert t[0]["recent_supply"] == 40 * (len(recent) - 1)
    assert t[0]["recent_high_n"] == len(recent) - 1
    assert t[0]["excluded_days"]["recent"] == [
        {"date": gap_day.isoformat(), "reason": "market_wide_gap", "spy_open_gap_pct": 3.4}]
    assert t[0]["supply_security_types"] == ["CS", "ADRC"]
    # REPORTED ONLY: the common-stock supply of the judged days; the decision supply is all
    # tickers (40 a day here), the fake answers half of that for the common-stock column
    assert t[0]["supply_common_stock"]["recent"] == 20 * (len(recent) - 1)
    assert t[0]["recent_supply"] == 40 * (len(recent) - 1)
    assert gap_day.isoformat() not in out["lattice_days_checked"]
    logged = [c for c in audit.call_args_list if c.args[0] == "catalyst_lattice_monitor_alert"]
    assert '"excluded_days"' in logged[0].args[2] and "market_wide_gap" in logged[0].args[2]


@pytest.mark.asyncio
async def test_736_the_page_names_what_was_counted_and_the_days_left_out(monkeypatch):
    """The operator-facing text, on a run that actually pages (the tier change acted and the
    named preventions cover the shortfall are not needed here: zero-alert days + an acting
    change page, and trigger (b)'s lines ride the same message)."""
    audit, tg = _patch_common(monkeypatch)
    monkeypatch.setattr(hc, "_lattice_retier_rows", AsyncMock(return_value=[{"row": 1}]))
    monkeypatch.setattr(hc, "lattice_lowered_nothing", lambda rows: False)
    span = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS)
    recent = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS)
    gap_day = recent[3]
    rows = [r for r in _alert_rows(_FRI, recent_high=1, prior_high=4, zero_last_n=2)]
    conn = _FakeConn(alert_rows=rows, flip_date=_OLD_FLIP, supply={d: 40 for d in span},
                     market_gap={gap_day: 5.0}, breach={recent[4]: 2414})
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert {t["kind"] for t in out["triggers"]} == {"high_conversion_drop", "zero_alert_days"}
    assert tg.called is True
    text = tg.call_args[0][0]
    assert "Counted: common stocks" not in text      # supply counts every ticker again
    assert "Left out of both sides" in text
    assert f"{gap_day.isoformat()} (the whole market gapped: SPY opened +5.0%)" in text
    assert (f"{recent[4].isoformat()} (the scan was missing the prior close on 2414 tickers)"
            in text)


@pytest.mark.asyncio
async def test_736_a_market_wide_gap_day_leaves_BOTH_sides(monkeypatch):
    """The day carries a huge supply and no alerts. The rest of the recent window converts
    at exactly the prior rate, so the answer is silent ONLY if the day's supply left the
    denominator. One hundredth of a percent under the line it is judged, swamps the window
    and fires."""
    _patch_common(monkeypatch)
    span = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS)
    recent = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS)
    gap_day = recent[1]
    rows = [r for r in _alert_rows(_FRI, recent_high=2, prior_high=2)
            if r["alert_date"] != gap_day]          # zero alerts on the gap day
    supply = {d: 20 for d in span}
    supply[gap_day] = 500
    conn = _FakeConn(alert_rows=rows, flip_date=_OLD_FLIP, supply=supply,
                     market_gap={gap_day: 2.0})      # exactly AT the line -> dropped
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert _b(out) == []

    _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=rows, flip_date=_OLD_FLIP, supply=supply,
                     market_gap={gap_day: 1.99})     # just under -> judged -> swamps -> fires
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert len(_b(out)) == 1 and _b(out)[0]["recent_supply"] == 500 + 20 * (len(recent) - 1)


@pytest.mark.asyncio
async def test_736_a_dropped_days_ALERTS_leave_the_numerator_too(monkeypatch):
    """The other half of 'both sides': a gap day with a burst of HIGH alerts must not prop up
    the recent rate once its supply is gone. The ordinary recent days convert nothing; only
    the gap day alerted. Dropped from both sides -> 0 of 80 -> fires at a 100% fall."""
    _patch_common(monkeypatch)
    span = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS)
    recent = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS)
    gap_day = recent[1]
    rows = [r for r in _alert_rows(_FRI, recent_high=0, prior_high=2)]
    for r in rows:
        if r["alert_date"] == gap_day:
            r["n"], r["high_n"] = 30, 30
    conn = _FakeConn(alert_rows=rows, flip_date=_OLD_FLIP, supply={d: 20 for d in span},
                     market_gap={gap_day: 6.0})
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    t = _b(out)
    assert len(t) == 1 and t[0]["recent_high_n"] == 0 and t[0]["drop_pct"] == 100.0


@pytest.mark.asyncio
async def test_736_a_blind_scan_day_in_the_PRIOR_window_is_dropped_too(monkeypatch):
    """From 12-04 the 11-27 blind day sits in the PRIOR window. A day the scan could not see
    carries supply and no alerts — left in, it DILUTES the prior rate and hides a real drop.
    Here the drop is real and only fires once the blind day is out."""
    _patch_common(monkeypatch)
    span = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS)
    recent = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS)
    prior = [d for d in span if d not in recent]
    blind = prior[0]
    rows = [r for r in _alert_rows(_FRI, recent_high=1, prior_high=2)
            if r["alert_date"] != blind]
    for r in rows:
        if r["alert_date"] == prior[1]:
            r["high_n"] = 3                 # prior ex-blind: just over 2x the recent rate
    supply = {d: 20 for d in span}
    supply[blind] = 60                      # with it in: prior rate falls under 2x recent
    args = dict(alert_rows=rows, flip_date=_OLD_FLIP, supply=supply)

    out = await hc.run_catalyst_lattice_monitor(conn=_FakeConn(**args), today=_FRI)
    assert _b(out) == [], "blind day left in the prior window: the real drop is hidden"

    _patch_common(monkeypatch)
    out = await hc.run_catalyst_lattice_monitor(
        conn=_FakeConn(breach={blind: 2414}, **args), today=_FRI)
    t = _b(out)
    assert len(t) == 1 and t[0]["prior_days"] == len(prior) - 1
    assert t[0]["excluded_days"] == {"recent": [], "prior": [
        {"date": blind.isoformat(), "reason": "scan_prev_close_missing",
         "rows_missing_prev_close": 2414}]}


def test_736_which_days_are_dropped_is_decided_by_the_named_lines_only():
    d1, d2, d3, d4, d5 = (date(2026, 11, n) for n in (16, 17, 18, 19, 20))
    got = hc._lattice_b_excluded_days(
        [d5, d1, d2, d3, d4],
        {d1: 2.0, d2: 1.99, d3: -5.0, d4: None},          # d5 has no index reading at all
        {d2: 999, d3: 1000, d1: 5000})
    assert list(got) == [d1, d3]
    assert got[d1]["reason"] == "market_wide_gap"          # both rules hit -> the gap is named
    assert got[d3] == {"date": "2026-11-18", "reason": "scan_prev_close_missing",
                       "rows_missing_prev_close": 1000}
    # a DOWN gap is not dropped (the supply measure counts up-gaps), an unknown gap is not
    # evidence of one, and an unreadable breach list drops nothing on its own
    assert hc._lattice_b_excluded_days([d3, d4], {d3: -5.0, d4: None}, None) == {}
    assert hc._LATTICE_MARKET_GAP_SPY_PCT == 2.0
    assert hc._LATTICE_PREV_CLOSE_BREACH_MIN_ROWS == 1000
    assert hc._LATTICE_HIGH_DROP_FRACTION == 0.5, "THE LINE: the signed 50% did not move"


@pytest.mark.asyncio
async def test_736_breach_days_take_the_days_worst_tick_and_ignore_small_ones():
    """10-07 lost 139 rows (~1% of the universe) and is deliberately KEPT; 11-27 lost 2,414."""
    class _Conn:
        async def fetch(self, sql, *args):
            self.sql, self.args = sql, args
            return [{"d": date(2026, 10, 7), "n_missing": 139},
                    {"d": _NOV_27, "n_missing": 2414},
                    {"d": date(2026, 11, 3), "n_missing": None}]   # summary did not match

    c = _Conn()
    got = await hc._lattice_prev_close_breach_days(c, date(2026, 10, 1), _NOV_27)
    assert got == {_NOV_27: 2414}
    assert c.args[0] == "ep_candidate_parse_error"
    assert "max(substring(summary" in c.sql and "America/New_York" in c.sql

    class _Down:
        async def fetch(self, sql, *args):
            raise RuntimeError("db down")
    assert await hc._lattice_prev_close_breach_days(_Down(), date(2026, 10, 1), _NOV_27) is None


def test_736_the_breach_count_regex_reads_the_real_audit_summary():
    """The SQL regex must match the summary ep_detector actually writes. Pinned against the
    real 11-27 row AND against the emitter's own f-string, so a reworded summary fails here
    instead of silently never matching (which would un-drop every blind day)."""
    import re
    src = Path(hc.__file__).read_text()
    m = re.search(r"substring\(summary from '([^']+)'\)", src)
    pattern = m.group(1).replace("\\\\", "\\")
    real = ("2414 of 13267 snapshot rows dropped in the EP candidate build (0 raised, 2414 "
            "with prev_close 0/missing; first error: None); sample ['BDN', ")
    assert re.search(pattern, real).group(1) == "2414"
    emitter = (Path(hc.__file__).parent / "ep_detector.py").read_text()
    assert "{_parse_drops.n_no_prev_close} with prev_close 0/missing" in emitter
    assert f'"{hc._LATTICE_PREV_CLOSE_BREACH_EVENT}"' in emitter


@pytest.mark.asyncio
async def test_736_an_unreadable_breach_list_does_not_mute_the_trigger(monkeypatch):
    """The breach read is auxiliary. If it fails, trigger (b) still judges (a real drop still
    fires), nothing is dropped for that reason, and both the error list and the payload say
    the read failed — never a silent 'no blind days'."""
    _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=1, prior_high=4),
                     flip_date=_OLD_FLIP, breach=RuntimeError("audit log down"))
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    t = _b(out)
    assert len(t) == 1 and t[0]["prev_close_breach_days_read"] is False
    assert {"prev_close_breach_days": "unreadable"} in out["errors"]


@pytest.mark.asyncio
async def test_736_the_supply_query_reports_common_stocks_but_decides_on_all_tickers(monkeypatch):
    """SPY is an ETF. An INNER join on CS/ADRC would delete the row the index gap is read
    from — the market-gap exclusion would silently never fire — and would shrink the
    ingest-completeness count to the typed universe. So: LEFT JOIN, the type test inside the
    REPORTED-ONLY common-stock column alone (never the decision `supply`), the types passed
    from the ONE constant the EP scan's pools use."""
    _patch_common(monkeypatch)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=3, prior_high=3),
                     flip_date=_OLD_FLIP)
    await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    sql = [s for s in conn.saw_sql if "mi_daily_closes" in s]
    assert len(sql) == 1
    sql = sql[0]
    assert "LEFT JOIN mi_security_types s ON s.ticker = b.ticker" in sql
    assert sql.count("JOIN") == 1
    supply_filter = sql[sql.index("AND prev_close >= $4"):sql.index(") AS supply,")]
    assert "security_type" not in supply_filter, "the DECISION supply counts every ticker"
    cs_filter = sql[sql.index("AND prev_close >= $4", sql.index(") AS supply,")):
                    sql.index(") AS supply_common_stock")]
    assert "s.security_type = ANY($7::text[])" in cs_filter
    assert sql.count("s.security_type") == 1, "the type test must not reach rows_with_open / SPY"
    assert "FILTER (WHERE b.ticker = $8) AS market_gap_pct" in sql
    args = conn.saw_args[0]
    assert args[6] == list(_db.COMMON_STOCK_TYPES) == ["CS", "ADRC"]
    assert args[7] == "SPY"


@pytest.mark.asyncio
async def test_736_a_missing_SPY_reading_is_unknown_not_a_gap_day():
    class _Conn:
        async def fetch(self, sql, *args):
            return [{"trade_date": date(2026, 11, 23), "rows_with_open": 12_694, "supply": 244,
                     "market_gap_pct": 5.0},
                    {"trade_date": date(2026, 11, 24), "rows_with_open": 12_496, "supply": 5,
                     "market_gap_pct": None},
                    {"trade_date": date(2026, 11, 25), "rows_with_open": 12_483, "supply": 1},
                    {"trade_date": date(2026, 11, 27), "rows_with_open": 40, "supply": 0,
                     "market_gap_pct": 9.9}]       # partial ingest: not measured at all

    supply, gaps, cs = await hc._lattice_supply_read(_Conn(), date(2026, 11, 20), _NOV_27)
    assert set(cs) == set(supply)
    assert supply == {date(2026, 11, 23): 244, date(2026, 11, 24): 5, date(2026, 11, 25): 1}
    assert gaps == {date(2026, 11, 23): 5.0, date(2026, 11, 24): None,
                    date(2026, 11, 25): None}
    assert hc._lattice_b_excluded_days(list(supply), gaps, {}).keys() == {date(2026, 11, 23)}

    class _Down:
        async def fetch(self, sql, *args):
            raise RuntimeError("db down")
    assert await hc._lattice_supply_read(_Down(), date(2026, 11, 20), _NOV_27) == ({}, {}, {})


@pytest.mark.asyncio
async def test_736_trigger_c_still_shows_the_supply_of_a_day_trigger_b_dropped(monkeypatch):
    """The exclusions belong to trigger (b) alone. Two silent days still fire trigger (c),
    and its context still prints each day's supply even when (b) left that day out."""
    _patch_common(monkeypatch)
    span = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS + hc._LATTICE_PRIOR_DAYS)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=4, prior_high=4, zero_last_n=2),
                     flip_date=_OLD_FLIP, supply={d: 30 for d in span},
                     market_gap={_FRI: 4.0}, breach={_FRI - timedelta(days=1): 3000})
    out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    c = [t for t in out["triggers"] if t["kind"] == "zero_alert_days"]
    assert len(c) == 1 and c[0]["supply"] == [30, 30]


@pytest.mark.asyncio
async def test_736_when_the_exclusions_empty_a_window_the_log_says_all_days_excluded(
        monkeypatch, caplog):
    """Nit 6: every recent day is a market-wide gap day -> nothing left to judge. The log and
    `errors` say 'all days excluded', not the misleading 'gap supply unmeasurable'; a plain
    unmeasured window (no supply rows at all) keeps the old wording."""
    _patch_common(monkeypatch)
    recent = hc._lattice_trading_days(_FRI, hc._LATTICE_RECENT_DAYS)
    conn = _FakeConn(alert_rows=_alert_rows(_FRI, recent_high=1, prior_high=4),
                     flip_date=_OLD_FLIP, market_gap={d: 3.0 for d in recent})
    with caplog.at_level("INFO", logger=hc.logger.name):
        out = await hc.run_catalyst_lattice_monitor(conn=conn, today=_FRI)
    assert _b(out) == []
    assert {"supply": "all days excluded"} in out["errors"]
    assert any("suppressed — all days excluded" in r.getMessage() for r in caplog.records)
