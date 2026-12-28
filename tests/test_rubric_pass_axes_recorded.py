"""The rubric's audit rows must store the scores the scorer actually gave.

The PASS row (#448) read `axes_scored` off the rubric result, a key `score_ticker` never returns,
so 74 of 74 prod rows stored {} (2026-09-05 to 12-28). The #448 test only looked for the word in
the source. These run the REAL scan (`_run_scan_once`), the REAL runtime wrapper and the REAL
scorer, and compare what reaches `log_audit_event` with the scorer's own a1..a6.
"""
from __future__ import annotations

import json

import pytest

from agents.market_intelligence import catalyst_metrics_extractor as cme
from agents.market_intelligence import catalyst_rubric_runtime as runtime
from agents.market_intelligence import ep_detector
from agents.market_intelligence.catalyst_rubric import AXIS_MAX

# No EPS block and no history -> EPS (a2) is genuinely unscored, so a None is exercised too.
PASSING = {
    "extraction_quality": "high",
    "q_revenue_usd": {"value": 500_000_000, "yoy_pct": 60.0, "beat_vs_est_pct": 6.0},
    "q_margins": {"gross_margin": 0.61, "op_margin": 0.22, "net_margin": 0.17},
    "guidance_change": {"direction": "raised", "raise_pct": 6.0, "confidence": "high"},
}
FAILING = {
    "extraction_quality": "high",
    "q_revenue_usd": {"value": 500_000_000, "yoy_pct": 6.0, "beat_vs_est_pct": 0.1},
    "guidance_change": {"direction": "reaffirmed", "confidence": "high"},
}


async def _scan(monkeypatch, extracted):
    """One real scan on an earnings name with `extracted` as its cached numbers.
    Returns (alerts, {event: [detail, ...]})."""
    from tests.test_624_lowcap_lane import _run_scan_once

    async def _cached(ticker, day):
        return dict(extracted)

    async def _stage(*a, **k):
        return True

    monkeypatch.setattr(cme, "lookup_cached_metrics", _cached)
    monkeypatch.setattr(runtime, "_augment_with_yfinance_historical", lambda ticker, deltas: deltas)
    monkeypatch.setattr(ep_detector, "_claude_text_signals_earnings", lambda text: True)
    monkeypatch.setattr(ep_detector, "is_revenue_stage", _stage)
    sink: list = []
    _, _, alerts, _ = await _run_scan_once(monkeypatch, lane_mode="off", admit=True, audit_sink=sink)
    rows: dict = {}
    for ev, _, detail in sink:
        rows.setdefault(ev, []).append(detail)
    return alerts, rows


def _own_scores(result):
    return {axis: result[f"{axis}_score"] for axis in AXIS_MAX}   # KeyError if the scorer renames one


@pytest.mark.asyncio
@pytest.mark.parametrize("extracted, event", [
    (PASSING, "catalyst_rubric_passed"),
    (FAILING, "catalyst_earnings_revenue_weak_downgrade"),
])
async def test_the_audit_row_stores_the_scorers_own_axis_scores(monkeypatch, extracted, event):
    _, rows = await _scan(monkeypatch, extracted)
    assert len(rows.get(event, [])) == 1, f"expected one {event} row, scan audited {sorted(rows)}"
    row = json.loads(rows[event][0])
    result = runtime.score_ep_with_rubric("BIG00", extracted, None)
    own = _own_scores(result)
    assert any(v for v in own.values()) and None in own.values(), f"fixture too thin: {own}"
    assert row["rubric"]["axes_scored"] == own
    assert row["rubric"]["composite_scaled"] == result["composite_scaled"]


@pytest.mark.asyncio
async def test_a_failing_pass_row_never_costs_the_alert(monkeypatch):
    calls = []

    def _boom(result):
        calls.append(result)
        raise RuntimeError("telemetry down")

    monkeypatch.setattr(ep_detector, "_rubric_axis_scores", _boom)
    alerts, rows = await _scan(monkeypatch, PASSING)
    assert calls and "catalyst_rubric_passed" not in rows          # the write really did fail
    assert "catalyst_earnings_revenue_weak_downgrade" not in rows  # and changed no verdict
    assert len(alerts) == 1 and alerts[0]["catalyst_quality"] == "game_changer"


@pytest.mark.parametrize("extracted", [
    PASSING, FAILING,
    {"q_revenue_usd": {"yoy_pct": -10.0}},      # contracting revenue: a1 is a real 0, not a None
    {"q_revenue_usd": {"yoy_pct": "n/a"}},      # nothing usable but the wrapper still scores
])
def test_every_scored_result_carries_all_six_axis_keys(monkeypatch, extracted):
    monkeypatch.setattr(runtime, "_augment_with_yfinance_historical", lambda ticker, deltas: deltas)
    result = runtime.score_ep_with_rubric("X", extracted, None)
    assert ep_detector._rubric_axis_scores(result) == _own_scores(result)
