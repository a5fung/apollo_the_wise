"""EP score on a 0-100 scale (operator-signed 2026-11-22) — THE PROOF AND THE GATES.

Design: docs/design/ep_score_0_100_scale_2026-11-22.md (mapping D: shown = 1.25 x internal, the
"+15" dropped; bar 50 = the same internal 40). The tests are numbered as in the design's §3.3
table (1-15) plus the critic's three (16-18).

What this file PROVES:
  - the alerting set, the tiers and every sort order are unchanged by the new scale (1-4, 7, 15);
  - the range stays inside 0-100, including the multiplier that is no longer live (5, C6);
  - the revert side is untouched (6, 18);
  - a STORED score is always read on its own scale: the convert-on-read helper, `/why`, the
    prevented-alert recompute, the near-miss band, the theme-grouping population (8-12);
  - no new hard-coded bar, no unstamped or mis-stamped row, no model that sees a changed
    number (13, 14, 16, 17).

"Before" in this file is the scale that shipped 2026-08-22 (`OUTPUT_SCALE_V2`, bar 65), which
test_533_rescale_invariant.py separately proves identical to the raw bar-40 policy.
"""
from __future__ import annotations

import ast
import json
import pathlib
import re
import sqlite3
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from agents.market_intelligence import ep_rubric as er  # noqa: E402
from agents.market_intelligence import rule_eras  # noqa: E402
from agents.market_intelligence.ep_detector import _score_ep  # noqa: E402
from agents.market_intelligence.ep_rubric import (  # noqa: E402
    CURRENT_SCALE_VERSION, OUTPUT_SCALE_V2, OUTPUT_SCALE_V3, SCALE_V1, SCALE_V1B, SCALE_V2,
    SCALE_V3, SCORE_WEIGHTS, SCORE_WEIGHTS_LEGACY, SEPARATION_BAR, SEPARATION_BAR_RAW,
    SEPARATION_BAR_V2, apply_output_scale, score_on_current_scale,
)
from tests.fixtures import must_not_miss_eps as fx  # noqa: E402

MI = REPO / "agents" / "market_intelligence"
_FIXTURE = json.loads((REPO / "tests" / "fixtures" / "ep_score_stage2_baseline.json").read_text())

# the three scorers: raw (no transform), the 2026-08-22 scale, and the live table
_RAW_W = {**SCORE_WEIGHTS, "output_scale": None}
_V2_W = {**SCORE_WEIGHTS, "output_scale": OUTPUT_SCALE_V2}
_LIVE = SCORE_WEIGHTS["output_scale"]


def _tier(score: float, bar: float) -> str:
    return "HIGH" if score >= bar else "skip"


def _same_decision(case_id: str, kwargs: dict) -> tuple[float, float, float]:
    """Score one candidate raw / old scale / new scale: same decision on all three, and the new
    number is exactly the old one minus 15."""
    raw, bd_raw = _score_ep(**kwargs, weights=_RAW_W)
    old, bd_old = _score_ep(**kwargs, weights=_V2_W)
    new, bd_new = _score_ep(**kwargs, weights=SCORE_WEIGHTS)
    assert bd_raw == bd_old == bd_new, f"{case_id}: the parts must not change — presentation only"
    decisions = (_tier(raw, SEPARATION_BAR_RAW), _tier(old, SEPARATION_BAR_V2),
                 _tier(new, SEPARATION_BAR))
    assert len(set(decisions)) == 1, (
        f"{case_id}: DECISION FLIPPED raw/old/new = {decisions} (scores {raw}/{old}/{new})")
    assert new == round(old - 15, 1), f"{case_id}: new {new} is not old {old} minus 15"
    return raw, old, new


# ── the constants ───────────────────────────────────────────────────────────────────────────


def test_the_live_scale_is_mapping_d_and_the_bar_is_the_same_internal_40():
    assert _LIVE == {**_LIVE, "mult": 1.25, "offset": 0}
    assert {k: _LIVE[k] for k in ("mult", "offset")} == OUTPUT_SCALE_V3
    assert OUTPUT_SCALE_V2 == {"mult": 1.25, "offset": 15} and SEPARATION_BAR_V2 == 65
    assert SEPARATION_BAR_RAW == 40                      # the signed policy did not move
    assert SEPARATION_BAR == 50 == apply_output_scale(40.0, _LIVE)
    assert isinstance(SEPARATION_BAR, int)               # mi_ep_score_shadow.sep_bar is INT
    assert CURRENT_SCALE_VERSION == SCALE_V3
    assert er.SEPARATION_BAR_BY_VERSION == {SCALE_V1B: 40, SCALE_V2: 65, SCALE_V3: 50}


def test_the_orchestrator_mirror_of_the_bar_matches_the_rubric():
    """channels/telegram.py cannot import the rubric (the orchestrator image does not ship
    agents/market_intelligence), so its help text reads shared.ep_scale — pinned equal here."""
    from shared.ep_scale import EP_ALERT_BAR
    assert EP_ALERT_BAR == SEPARATION_BAR


# ── 1. same alert set on the three #533 cohorts ─────────────────────────────────────────────


@pytest.mark.parametrize("case_name", sorted(_FIXTURE))
def test_01_same_alert_set_on_the_69_case_boundary_cohort(case_name):
    _same_decision(case_name, _FIXTURE[case_name]["kwargs"])


_MEMBERS = [m for m in fx.MUST_NOT_MISS if m.gap_pct is not None]


def test_01_the_cohorts_are_the_full_ones():
    assert len(_FIXTURE) == 69
    assert len(_MEMBERS) >= 25


@pytest.mark.parametrize("member", _MEMBERS, ids=lambda m: f"{m.ticker}_{m.alert_date}")
def test_01_same_alert_set_on_every_labelled_real_ep(member):
    for grade in ("routine", "strong", "game_changer"):
        for mult in (1.0, 1.2, 1.44):          # flat / Bull / Bull x the retired agreement boost
            for adv in (None, 600_000_000):
                _same_decision(
                    f"{member.ticker} {member.alert_date} @{grade} x{mult}",
                    dict(gap_pct=member.gap_pct, rel_volume=1.8, catalyst_quality=grade,
                         profile={}, regime_multiplier=mult, adv_dollar=adv))


_GAPS = (5.0, 7.9, 8.0, 8.5, 9.5, 9.99, 10.0, 10.04, 12.0, 14.9, 15.0, 19.9, 20.0, 25.0, 35.0)
_CATALYSTS = ("routine", "strong", "game_changer", "mna", "unrecognized")
_ADVS = (None, 60_000_000, 600_000_000)
_MULTS = (1.0, 1.2, 1.44)


def _grid():
    for gap in _GAPS:
        for cat in _CATALYSTS:
            for adv in _ADVS:
                for mult in _MULTS:
                    for theme in (False, True):
                        for float_sh in (30_000_000, 100_000_000):
                            yield (f"g{gap} {cat} adv{adv} x{mult} t{theme} f{float_sh}",
                                   dict(gap_pct=gap, rel_volume=3.0, catalyst_quality=cat,
                                        profile={"floatShares": float_sh},
                                        regime_multiplier=mult, adv_dollar=adv,
                                        vol_percentile=92.0 if theme else 40.0,
                                        in_active_theme=theme))


def test_01_same_alert_set_on_the_full_grid():
    n = sum(1 for case_id, kw in _grid() if _same_decision(case_id, kw))
    assert n == len(_GAPS) * len(_CATALYSTS) * len(_ADVS) * len(_MULTS) * 4 == 2700


def test_01_the_reference_ep_reads_as_the_design_says():
    """MRNA at its operational read: 90 -> 75 flat, 105 -> 90 on a Bull day."""
    kw = dict(gap_pct=10.04, rel_volume=1.8, catalyst_quality="game_changer", profile={},
              adv_dollar=600_000_000)
    assert _same_decision("MRNA bull", dict(kw, regime_multiplier=1.2)) == (72.0, 105.0, 90.0)
    assert _same_decision("MRNA flat", dict(kw, regime_multiplier=1.0)) == (60.0, 90.0, 75.0)


# ── 2-4. the numeric sweep ──────────────────────────────────────────────────────────────────

_GRID_01 = [round(i / 10, 1) for i in range(0, 1301)]


def test_02_no_boundary_flip_and_strictly_increasing_on_the_0p1_grid():
    assert len(_GRID_01) == 1301
    prev = None
    for r in _GRID_01:
        p = apply_output_scale(r, _LIVE)
        assert (r >= SEPARATION_BAR_RAW) == (p >= SEPARATION_BAR), f"flip at internal {r}: {p}"
        assert prev is None or p > prev, f"not strictly increasing at internal {r}"
        prev = p


def test_03_the_knife_edge_by_value():
    assert apply_output_scale(39.9, _LIVE) == 49.9
    assert apply_output_scale(40.0, _LIVE) == 50.0
    assert apply_output_scale(40.1, _LIVE) == 50.1
    # the reachable Bull score the critic named (raw 33 x 1.2): 49.5, under the bar (C3)
    assert apply_output_scale(round(33 * 1.2, 1), _LIVE) == 49.5 < SEPARATION_BAR


def test_04_new_is_old_minus_15_everywhere():
    """A constant shift: every additive sort key (briefing composite, allocator) keeps its
    order. Holds on the whole grid, not just the reachable scores."""
    for r in _GRID_01:
        assert apply_output_scale(r, _LIVE) == round(apply_output_scale(r, OUTPUT_SCALE_V2) - 15, 1)


# ── 5. the range guard (+ C6: the multiplier that is no longer live) ────────────────────────


def _max_raw(w: dict) -> float:
    """The largest raw total the weight table can produce, DERIVED from the table: the sum of
    each additive part's top points, or the highest conviction floor if that is larger."""
    parts = [
        max(p for _, p in w["gap"]["tiers"]),
        max([p for _, p in w["liquidity"].get("adv_tiers", [])]
            + [p for _, p in w["liquidity"].get("fallback_tiers", [])]),
        max(w["catalyst"]["points"].values()),
        w["float"].get("points") or 0,
        max(p for _, p in w["vol_conviction"]["tiers"]),
        w["theme_bonus"]["points"],
    ]
    floors = [r["floor"] for r in w["conviction_floor"]["rules"]]
    return max(sum(parts), max(floors))


def _multipliers_in_the_scan() -> dict:
    """Every constant the scan can use as `regime_multiplier` / `confidence_multiplier`, read
    from ep_detector's own source (never typed here)."""
    tree = ast.parse((MI / "ep_detector.py").read_text())
    found = {"regime_multiplier": set(), "confidence_multiplier": set()}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        tgt = node.targets[0]
        if isinstance(tgt, ast.Name) and tgt.id in found:
            for c in ast.walk(node.value):
                if isinstance(c, ast.Constant) and isinstance(c.value, (int, float)) \
                        and not isinstance(c.value, bool):
                    found[tgt.id].add(float(c.value))
    return found


def test_05_range_guard_the_whole_scale_stays_inside_0_to_100():
    """A future rubric change that breaks 0-100 FAILS THE BUILD and forces a decision — there
    is deliberately no cap (#42: a cap tied three names at 100). Today the Bull top is 97.5,
    so one new +5 part would trip this."""
    # source-pin-ok: the multipliers are assigned inline inside run_ep_scan (no callable seam
    # returns them), and the guard must cover every value the scan CAN assign, including a
    # revived agreement boost that no behavioural run on today's inputs would ever exercise
    mults = _multipliers_in_the_scan()
    assert mults["regime_multiplier"] == {1.0, 1.2}, mults
    # the scorer receives regime_multiplier * confidence_multiplier: the agreement boost must
    # stay pinned at 1.0 (#233), or 1.44 x the top raw would present far above 100 unseen
    assert mults["confidence_multiplier"] == {1.0}, (
        "a confidence_multiplier other than 1.0 is assigned in ep_detector — the range guard "
        f"below no longer covers the top of the scale: {mults['confidence_multiplier']}")
    top_mult = max(mults["regime_multiplier"]) * max(mults["confidence_multiplier"])
    max_raw = _max_raw(SCORE_WEIGHTS)
    assert max_raw == 65
    top = apply_output_scale(round(max_raw * top_mult, 1), _LIVE)
    assert top == 97.5 and top <= 100
    assert apply_output_scale(round(max_raw * 1.0, 1), _LIVE) == 81.2   # the top outside Bull
    assert apply_output_scale(0.0, _LIVE) == 0.0                        # the bottom


def test_05_c6_stored_rows_from_the_agreement_boost_days_convert_above_100_unclamped():
    """08-22..08-27 rows carry the retired x1.2 agreement boost on top of Bull x1.2, and the
    +5 float points: raw 70 x 1.44 = 100.8 internal = 141 on the old scale = 126 today. That is
    correct history — the helper must not clamp it and must not assume a multiplier."""
    old_top = apply_output_scale(round(70 * 1.44, 1), OUTPUT_SCALE_V2)
    assert old_top == 141.0
    assert score_on_current_scale(old_top, SCALE_V2) == (126.0, True)
    for mult in (1.0, 1.2, 1.44, 1.728):
        internal = round(55 * mult, 1)
        old = apply_output_scale(internal, OUTPUT_SCALE_V2)
        assert score_on_current_scale(old, SCALE_V2) == (apply_output_scale(internal, _LIVE), True)


# ── 6. the revert side ──────────────────────────────────────────────────────────────────────


def test_06_the_legacy_side_carries_no_transform():
    assert SCORE_WEIGHTS_LEGACY["output_scale"] is None
    assert er.resolve_moderate_cutline(False) == er.LEGACY_MODERATE_CUTLINE == 50
    assert er.resolve_ep_bar(False, 75) == 75 and er.resolve_ep_bar(True, 75) == SEPARATION_BAR
    score, _ = _score_ep(gap_pct=20.5, rel_volume=1.8, catalyst_quality="strong", profile={},
                         regime_multiplier=1.2, adv_dollar=300_000_000,
                         weights=SCORE_WEIGHTS_LEGACY)
    assert score == 96.0          # floor 80 x 1.2, untransformed — exactly as before


def test_06_a_separation_off_tick_is_never_stamped_as_the_current_scale():
    assert er.scale_version_for_side(True) == SCALE_V3
    assert er.scale_version_for_side(False) == SCALE_V1


# ── 7. sort orders (the slot order is ACTING: a money-path test, critic C7) ─────────────────

_BOARD = [  # (ticker, internal score, prior-day RS, theme stage)
    ("AAA", 62.4, 91.0, "Accelerating"), ("BBB", 48.0, 91.0, ""), ("CCC", 78.0, None, "Nascent"),
    ("DDD", 40.0, 55.0, "Mainstream"), ("EEE", 48.0, None, ""), ("FFF", 52.8, 99.0, ""),
    ("GGG", 65.0, 70.5, "Mainstream"), ("HHH", 41.2, 70.5, "Accelerating"),
]


def _board(scale: dict) -> list[dict]:
    return [{"ticker": t, "ep_score": apply_output_scale(i, scale), "gap_pct": 12.0,
             "alert_date": date(2026, 11, 30)} for t, i, _rs, _st in _BOARD]


def test_07_briefing_and_slot_rank_orders_are_identical_old_vs_new():
    from agents.market_intelligence.briefing import _ep_composite_key
    from agents.market_intelligence.ep_slot_rank_shadow import (
        compute_slot_rank_rows, rank_board_by_rs)
    rs = {t: {"rs_composite": r} for t, _i, r, _st in _BOARD if r is not None}
    stages = {t: st for t, _i, _rs, st in _BOARD if st}
    old, new = _board(OUTPUT_SCALE_V2), _board(_LIVE)

    def briefing_order(board):
        rows = [{**a, "rs_composite": rs.get(a["ticker"], {}).get("rs_composite", 50.0)}
                for a in board]
        return [a["ticker"] for a in sorted(
            rows, key=lambda ep: _ep_composite_key(ep, stages), reverse=True)]

    assert briefing_order(old) == briefing_order(new)
    assert rank_board_by_rs(old, rs) == rank_board_by_rs(new, rs)       # the ACTING slot order
    keys = ("rank_rs", "rank_ep_score", "rank_composite", "rank_adv", "rank_alpha")
    r_old = compute_slot_rank_rows(old, rs, date(2026, 11, 27), stages, "rs", "cron")
    r_new = compute_slot_rank_rows(new, rs, date(2026, 11, 27), stages, "rs", "cron")
    assert [{k: r[k] for k in keys} | {"t": r["ticker"]} for r in r_old] == \
           [{k: r[k] for k in keys} | {"t": r["ticker"]} for r in r_new]
    # and the order is a real one, not a degenerate all-ties board
    assert len({r["rank_rs"] for r in r_new}) == len(_BOARD)


# ── 8 + 18. the near-miss band ──────────────────────────────────────────────────────────────


def _skip_row(ticker: str, internal: float, version: int) -> dict:
    """A scan-log skip row as the detector writes it, on the scale named by `version`."""
    scale, bar = er.OUTPUT_SCALE_BY_VERSION[version], er.SEPARATION_BAR_BY_VERSION[version]
    return {"ticker": ticker, "ep_score": apply_output_scale(internal, scale), "score_tier": None,
            "ep_bar": float(bar), "score_side": "separation", "gap_pct": 11.0,
            "catalyst_quality": "strong",
            "scan_date": date(2026, 11, 20) if version == SCALE_V2 else date(2026, 11, 30),
            "filter_reason": f"score x < bar {bar} (catalyst=strong)"}


@pytest.mark.parametrize("version", [SCALE_V2, SCALE_V3], ids=["old-scale rows", "new-scale rows"])
def test_08_near_miss_band_is_internal_28_up_to_the_bar_on_either_scale(version):
    assert (er.NEAR_MISS_LO_RAW, er.NEAR_MISS_LO) == (28, 35)
    assert er.near_miss_band(True) == (35, 50)
    for internal, inside in ((27.9, False), (28.0, True), (33.0, True), (39.6, True),
                             (39.9, True), (40.0, False), (55.0, False)):
        row = _skip_row("NM", internal, version)
        assert er.in_near_miss_band(row) is inside, (version, internal, row["ep_score"])
    # an ALERTED row is never a near-miss, whatever its score
    assert not er.in_near_miss_band({**_skip_row("NM", 33.0, version), "score_tier": "HIGH"})


def test_08_the_band_did_not_vanish_from_the_briefing_and_never_prints_score_50_under_bar_50():
    """Left alone the band would have become [50, 50) — the count silently gone. And the
    reachable 49.5 (C3) must not round up to "50" under a "35-50" label."""
    from agents.market_intelligence.briefing import _format_ep_section
    rows = [_skip_row("OLD", 33.0, SCALE_V2), _skip_row("NEW", 39.6, SCALE_V3),
            _skip_row("LOW", 20.0, SCALE_V3)]
    text = _format_ep_section([], scan_log=rows)
    assert "2 near-miss" in text
    assert "Near-miss (35-50, recorded only" in text
    assert "`NEW` score 49.5" in text and "score 50 " not in text
    assert "`OLD` score 41.2" in text          # stored 56.2 on the old scale = 41.2 today
    assert "`LOW`" not in text.split("Near-miss (35-50")[1].split("_Near misses")[0]


def test_18_with_separation_off_the_near_miss_band_is_empty():
    """Revert side stays byte-identical ON SCREEN (critic C2): a legacy skip row is a raw score
    under 50, which a numeric [35, 50) band would list — the briefing never showed those."""
    from agents.market_intelligence.briefing import _format_ep_section
    assert er.near_miss_band(False) is None
    legacy_rows = [{"ticker": f"L{n}", "ep_score": float(s), "score_tier": None,
                    "ep_bar": 70.0, "score_side": "legacy", "gap_pct": 10.0,
                    "catalyst_quality": "routine", "scan_date": date(2026, 12, 1),
                    "filter_reason": f"score {s} < 50 (catalyst=routine)"}
                   for n, s in enumerate((36, 42, 48, 49))]
    for row in legacy_rows:
        assert not er.in_near_miss_band(row, separation_enabled=False)
        assert not er.in_near_miss_band(row, separation_enabled=True)   # the row's own side
    text = _format_ep_section([], scan_log=legacy_rows, separation_on=False)
    assert "near-miss" not in text and "Near-miss (" not in text
    # a separation-side row is not listed either while the switch is OFF
    assert "Near-miss (" not in _format_ep_section(
        [], scan_log=[_skip_row("SEP", 33.0, SCALE_V3)], separation_on=False)


def test_08_c3_the_skip_reason_keeps_the_decimal_and_every_parser_still_reads_it():
    assert er.fmt_sub_bar_score(49.5) == "49.5" and er.fmt_sub_bar_score(45.0) == "45"
    assert er.fmt_sub_bar_score(49.875) == "49.9"
    from agents.market_intelligence.ep_detector import _score_skip_reason
    reason = _score_skip_reason(49.5, 50, "routine", None)
    assert reason == "score 49.5 < bar 50 (catalyst=routine)"       # never "score 50 < bar 50"
    assert _score_skip_reason(45.0, 50, "strong", None) == "score 45 < bar 50 (catalyst=strong)"
    # the legacy (revert) side text is the historical one, byte for byte
    assert _score_skip_reason(48.4, 70, "routine", 50) == "score 48 < 50 (catalyst=routine)"
    from agents.market_intelligence import missed_outcomes, scanned_report, theme_axis_shadow
    assert scanned_report._SCORE_REASON_RE.match(reason).group(1, 2, 3) == ("49.5", "50", "routine")
    for text in (reason, "score 45 < bar 50 (catalyst=strong)", "score 48 < 50 (catalyst=routine)"):
        assert [name for name, rx in theme_axis_shadow._LEGACY_FILTER_REASON_PATTERNS
                if rx.match(text)] == ["score_bar"], text
    # the missed-outcomes bucket: the Python twin and the SQL CASE both key on "< bar"
    assert "'%< bar%'" in missed_outcomes._SKIP_CATEGORY_CASE_SQL
    assert "< bar" in reason
    # the briefing's short form ("s49.5 cat=rout")
    from agents.market_intelligence.briefing import _format_ep_section
    row = {"ticker": "ZZZ", "filter_reason": reason.replace("routine", "strong"),
           "gap_pct": 9.0, "ep_score": 12.0, "score_tier": None, "ep_bar": 50.0,
           "score_side": "separation"}
    assert "`ZZZ` s49.5 cat=stro" in _format_ep_section([], scan_log=[row])


# ── 9. theme lane-2 population ──────────────────────────────────────────────────────────────


def test_09_lane2_qualifying_set_is_unchanged_on_a_mixed_scale_list():
    from agents.market_intelligence.theme_engine import _lane2_qualifies
    assert er.LANE2_MIN_EP_SCORE == 50.0
    internals = (40.0, 44.0, 52.8, 60.0, 78.0)
    old = [{"ticker": f"O{n}", "ep_score": apply_output_scale(i, OUTPUT_SCALE_V2),
            "ep_score_scale": SCALE_V2, "catalyst": "c"} for n, i in enumerate(internals)]
    new = [{"ticker": f"N{n}", "ep_score": apply_output_scale(i, _LIVE),
            "ep_score_scale": SCALE_V3, "catalyst": "c"} for n, i in enumerate(internals)]
    legacy_moderate = [{"ticker": "LM", "ep_score": 50.0, "ep_score_scale": SCALE_V1,
                        "catalyst": "c"}]
    mixed = old + new + legacy_moderate
    # every stored ALERT sits at or above its own bar, so all of them qualify — as today
    assert [a["ticker"] for a in mixed if _lane2_qualifies(a)] == [a["ticker"] for a in mixed]
    assert not _lane2_qualifies({"ticker": "X", "ep_score": 49.9, "catalyst": "c"})
    assert not _lane2_qualifies({"ticker": "X", "ep_score": 90.0})          # no text to group on


# ── 10. the history helper ──────────────────────────────────────────────────────────────────


def test_10_convert_on_read_by_version():
    assert score_on_current_scale(81.2, SCALE_V3) == (81.2, True)          # unchanged
    assert score_on_current_scale(96.2, SCALE_V2) == (81.2, True)          # minus 15
    assert score_on_current_scale(65.0, SCALE_V2) == (50.0, True)
    assert score_on_current_scale(40.0, SCALE_V1B) == (50.0, True)         # x 1.25
    assert score_on_current_scale(55.3, SCALE_V1B) == (apply_output_scale(55.3, _LIVE), True)
    assert score_on_current_scale(70.0, SCALE_V1) == (70.0, False)         # old rubric: flagged
    assert score_on_current_scale(70.0, None) == (70.0, False)
    assert score_on_current_scale(None, SCALE_V2) == (None, False)
    for r in _GRID_01:                                                     # exact on the grid
        assert score_on_current_scale(apply_output_scale(r, OUTPUT_SCALE_V2), SCALE_V2) == (
            apply_output_scale(r, _LIVE), True)
    assert er.fmt_stored_score(96.2, SCALE_V2) == "81"
    assert er.fmt_stored_score(70.0, SCALE_V1) == "70 (old scale)"
    assert er.old_scale_mark({"ep_score": 70.0, "alert_date": date(2026, 7, 1)}) == " (old scale)"
    assert er.old_scale_mark({"ep_score": 70.0, "alert_date": date(2026, 9, 1)}) == ""
    assert er.shown_score({"ep_score": 96.2, "alert_date": date(2026, 9, 1)}) == 81.2
    assert er.shown_score({"ep_score": 81.2, "alert_date": date(2026, 12, 1)}) == 81.2
    assert er.shown_score({"ep_score": 81.2}) == 81.2          # no stamp at all: as written


def test_10_which_version_a_row_is_on():
    v = er.scale_version_from_stamp
    assert v(65, "legacy") == SCALE_V1            # bar 65 + legacy side = the legacy Bull bar
    assert v(65, "separation") == SCALE_V2
    assert v(65, None) is None                    # bar 65 ALONE is ambiguous
    assert v(40, "separation") == v(40, None) == SCALE_V1B
    assert v(50, "separation") == v(50, None) == SCALE_V3
    assert v(70, None) == v(75, None) == v(80, None) == SCALE_V1
    assert v(50, "legacy") == SCALE_V1
    r = er.resolve_scale_version
    assert r(None, date(2026, 8, 21)) == SCALE_V1
    assert r(None, date(2026, 8, 22)) == SCALE_V2
    assert r(None, "2026-11-27") == SCALE_V2
    assert r(None, date(2026, 11, 28)) == SCALE_V3
    assert r(None, datetime(2026, 12, 1, 9, 30, tzinfo=ZoneInfo("America/New_York"))) == SCALE_V3
    assert r(None, None) is None                  # NULL tag + no date: unknown, NEVER "current"
    assert r(2, date(2026, 12, 25)) == SCALE_V2   # the tag outranks the date
    assert r(None, date(2026, 12, 25), ep_bar=65, score_side="legacy") == SCALE_V1


def test_10_the_switch_has_its_own_era_table():
    """Critic C5: neither an admission era nor an exit era."""
    assert rule_eras.SCORE_SCALE_SWITCHES == (
        (rule_eras.SEP_SCORE_DATE, 2, rule_eras.SCORE_SCALE_SWITCHES[0][2]),
        (rule_eras.SCORE_SCALE_0_100_FROM, 3, rule_eras.SCORE_SCALE_SWITCHES[1][2]),
    )
    assert rule_eras.SCORE_SCALE_0_100_FROM == date(2026, 11, 28)
    assert rule_eras.SCORE_SCALE_0_100_FROM.weekday() >= 5, "the switch must be a market-shut day"
    assert er.SCALE_V3_SWITCH_DATE is rule_eras.SCORE_SCALE_0_100_FROM
    assert er.SCALE_V2_START_DATE is rule_eras.SEP_SCORE_DATE
    assert not any(d == rule_eras.SCORE_SCALE_0_100_FROM for d, *_ in rule_eras.ADMISSION_SWITCHES)
    assert not any(d == rule_eras.SCORE_SCALE_0_100_FROM for d, *_ in rule_eras.EXIT_SWITCHES)
    for d in (date(2026, 11, 27), date(2026, 11, 30)):   # both labels unmoved across the switch
        assert rule_eras.admission_era_as_of(d) == rule_eras.admission_era_as_of(date(2026, 11, 27))


def _sqlite(expr: str, **cols):
    """Run a Postgres scale expression in SQLite (casts and DATE literals stripped) — enough to
    check the SQL twins give the SAME answer as the Python helpers on the same row."""
    expr = re.sub(r"::(SMALLINT|numeric|float8)", "", expr)
    expr = re.sub(r"DATE '(\d{4}-\d{2}-\d{2})'", r"'\1'", expr)
    con = sqlite3.connect(":memory:")
    # Postgres float8 ROUND rounds a tie to even (as Python does); SQLite's rounds it away
    # from zero — give SQLite the Postgres behaviour so the twin is run as it will run.
    con.create_function("ROUND", 1, lambda v: None if v is None else float(round(v)))
    names = list(cols)
    con.execute(f"CREATE TABLE t ({', '.join(names)})")
    con.execute(f"INSERT INTO t VALUES ({', '.join('?' for _ in names)})",
                [c.isoformat() if isinstance(c, date) else c for c in cols.values()])
    return con.execute(f"SELECT {expr} FROM t").fetchone()[0]


_TWIN_ROWS = [  # (tag, date, bar, side)
    (None, date(2026, 7, 1), None, None), (None, date(2026, 8, 22), None, None),
    (None, date(2026, 11, 27), None, None), (None, date(2026, 11, 28), None, None),
    (2, date(2026, 12, 20), None, None), (3, date(2026, 9, 1), None, None),
    (None, date(2026, 8, 22), 40.0, "separation"), (None, date(2026, 9, 9), 65.0, "separation"),
    (None, date(2026, 9, 9), 65.0, "legacy"), (None, date(2026, 12, 2), 70.0, "legacy"),
    (None, date(2026, 12, 2), 50.0, "separation"), (None, date(2026, 12, 2), 80.0, None),
]


@pytest.mark.parametrize("tag,d,bar,side", _TWIN_ROWS)
def test_10_the_sql_twins_agree_with_the_python_helpers(tag, d, bar, side):
    ver_sql = er.scale_version_sql("tag", "d", bar_col="bar", side_col="side")
    py_ver = er.resolve_scale_version(tag, d, bar, side)
    assert _sqlite(ver_sql, tag=tag, d=d, bar=bar, side=side) == py_ver
    for score in (0.0, 49.9, 65.0, 96.2, 141.0):
        got = _sqlite(er.score_on_current_scale_sql("score", ver_sql),
                      tag=tag, d=d, bar=bar, side=side, score=score)
        assert got == pytest.approx(score_on_current_scale(score, py_ver)[0], abs=1e-9)


# ── 11. /why ────────────────────────────────────────────────────────────────────────────────

_SCAN_AT = datetime(2026, 11, 20, 8, 5, tzinfo=ZoneInfo("America/New_York"))


def _why_row(version: int, *, mult=1.0, quality="strong", gap=10.76, theme=False,
             with_bar=True) -> dict:
    w = {**SCORE_WEIGHTS, "output_scale": er.OUTPUT_SCALE_BY_VERSION[version]}
    score, breakdown = _score_ep(
        gap_pct=gap, rel_volume=2.0, catalyst_quality=quality,
        profile={"floatShares": 120_000_000}, regime_multiplier=mult, vol_percentile=40.0,
        adv_dollar=300_000_000, in_active_theme=theme, weights=w)
    row = {"scan_time_et": _SCAN_AT, "ep_score": score, "score_breakdown": breakdown,
           "score_side": "separation", "catalyst_quality": quality, "gap_pct": gap,
           "adv": 300_000_000 / 100.0, "prev_close": 100.0, "float_shares": 120_000_000,
           "vol_percentile": 40.0, "rel_volume": 2.0, "projected_vol_multiple": None,
           "scan_date": date(2026, 11, 20) if version == SCALE_V2 else date(2026, 11, 30)}
    if with_bar:
        row["ep_bar"] = float(er.SEPARATION_BAR_BY_VERSION[version])
    return row


@pytest.mark.parametrize("version", [SCALE_V1B, SCALE_V2, SCALE_V3])
@pytest.mark.parametrize("mult", [1.0, 1.2, 1.44])
@pytest.mark.parametrize("with_bar", [True, False])
def test_11_why_rebuilds_the_stored_score_on_the_rows_own_scale(version, mult, with_bar):
    from agents.market_intelligence.ep_score_math import score_math_lines, score_short_lines
    if version == SCALE_V1B and not with_bar:
        pytest.skip("a pre-rescale row is only identifiable by its bar-40 stamp")
    row = _why_row(version, mult=mult, quality="game_changer", theme=True, with_bar=with_bar)
    text = "\n".join(score_math_lines(row))
    assert "does NOT reconcile" not in text
    assert f"SCORE — {row['ep_score']:.1f}" in text
    bar = er.SEPARATION_BAR_BY_VERSION[version]
    assert f"HIGH bar {bar:g}" in text                      # the ROW's bar, not today's constant
    if version == SCALE_V2:
        assert "+ 15 =" in text and "stored on an earlier score scale" in text
        now = score_on_current_scale(row["ep_score"], SCALE_V2)[0]
        assert f"{row['ep_score']:g} there = {now:g} on today's 0-100 scale, its bar 65 = 50" in text
    if version == SCALE_V3:
        assert "+ 15" not in text and "+ 0" not in text and "earlier score scale" not in text
    if mult == 1.44:
        assert "regime and older agreement boosts combined" in text   # C6: not only 1.0 / 1.2
    # the short form reaches the same raw bar on every scale: raw 40 / mult, rounded up
    short = "\n".join(score_short_lines(row))
    need = next(r for r in range(0, 200) if round(r * mult, 1) >= SEPARATION_BAR_RAW)
    assert f"HIGH bar {need}" in short


def test_11_an_old_scale_row_with_no_stamp_is_resolved_by_its_date_not_todays_table():
    """The fallback bar and scale are per ROW: an unstamped September row is a version-2 row."""
    from agents.market_intelligence.ep_score_math import row_scale, score_math_lines
    row = _why_row(SCALE_V2, with_bar=False)
    assert row_scale(row, SCORE_WEIGHTS) == (OUTPUT_SCALE_V2, SCALE_V2)
    assert "HIGH bar 65" in "\n".join(score_math_lines(row))
    assert row_scale({"ep_score": 1.0}, SCORE_WEIGHTS) == (OUTPUT_SCALE_V3, SCALE_V3)
    assert row_scale({"ep_bar": 65.0}, SCORE_WEIGHTS_LEGACY) == (None, SCALE_V1)


# ── 12. the prevented-alert recompute ───────────────────────────────────────────────────────


class _Conn:
    def __init__(self, rows):
        self.rows = rows

    async def fetch(self, sql, *args):
        return self.rows


@pytest.mark.asyncio
@pytest.mark.parametrize("version", [SCALE_V1B, SCALE_V2, SCALE_V3], ids=["bar40", "bar65", "bar50"])
async def test_12_prevented_alerts_recompute_on_rows_stamped_each_bar(version):
    """`strong` acted (raw 10 + 5 + 15 = 30, under the bar); the raw `game_changer` grade would
    have paid 25 and lifted the total to the floor 60. Same candidate on all three scales: the
    counterfactual must come out on the ROW'S scale, or the regime multiplier backs out wrong."""
    from agents.market_intelligence import health_checks as hc
    scale, bar = er.OUTPUT_SCALE_BY_VERSION[version], er.SEPARATION_BAR_BY_VERSION[version]
    for mult in (1.0, 1.2):
        acted = apply_output_scale(round(30 * mult, 1), scale)
        expect = apply_output_scale(round(60 * mult, 1), scale)
        row = {"scan_date": date(2026, 9, 10), "ticker": "ABCD",
               "live_quality_last": "game_changer", "shadow_tier_last": "strong",
               "gap_pct": 12.0, "ep_score": acted, "ep_bar": float(bar),
               "score_side": "separation", "acted_catalyst_quality": "strong",
               "score_breakdown": {"gap": 10, "liquidity": 5, "catalyst": 15, "float": 0,
                                   "vol_conviction": 0, "theme_bonus": 0}}
        out = await hc._lattice_prevented_alerts(_Conn([row]), [date(2026, 9, 10)])
        assert out["uncountable"] == 0 and out["caused"] == []
        assert [p["counterfactual_score"] for p in out["prevented"]] == [expect], (version, mult)


# ── 13. the literal gate ────────────────────────────────────────────────────────────────────

_SCORE_NAMES = ("ep_score", "_cf_score", "sep_score", "legacy_score", "live_ep_score",
                "rank_ep_score", "setup_quality")
# Sites that MAY compare a score-named value to a number, each NAMED with its reason. Not a
# count: a new site fails until it is read and added here on purpose.
_LITERAL_ALLOWED = {
    # (file relative to repo, enclosing function): reason
    ("agents/market_intelligence/ep_score_math.py", "score_math_lines"):
        "abs(rebuilt - stored) > 0.05 — a reconcile tolerance on a DIFFERENCE of two scores "
        "(same scale by construction), not a bar or a band edge",
}


def _score_named(node: ast.AST) -> bool:
    """Is this expression a score-named value: a name / attribute / subscript / .get() whose
    identifier contains one of the score names?"""
    for sub in ast.walk(node):
        ident = None
        if isinstance(sub, ast.Name):
            ident = sub.id
        elif isinstance(sub, ast.Attribute):
            ident = sub.attr
        elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            ident = sub.value          # r["ep_score"], r.get("ep_score")
        if ident and any(n in ident for n in _SCORE_NAMES):
            return True
    return False


def _bar_like(node: ast.AST) -> bool:
    """A numeric literal that could be a bar or a band edge. 0 / 0.0 are truthiness checks
    (`score > 0`), not bars."""
    return (isinstance(node, ast.Constant) and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool) and node.value != 0)


def _literal_sites() -> list[tuple[str, str, int, str]]:
    hits = []
    for top in ("agents", "channels", "core", "shared"):
        for path in sorted((REPO / top).rglob("*.py")):
            rel = str(path.relative_to(REPO))
            try:
                tree = ast.parse(path.read_text())
            except SyntaxError:      # pragma: no cover
                continue
            parents = {}
            for parent in ast.walk(tree):
                for child in ast.iter_child_nodes(parent):
                    parents[child] = parent

            def _fn(node):
                while node in parents:
                    node = parents[node]
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        return node.name
                return "<module>"

            for node in ast.walk(tree):
                if isinstance(node, ast.Compare):
                    sides = [node.left] + list(node.comparators)
                    if any(_bar_like(s) for s in sides) and any(
                            _score_named(s) for s in sides if not _bar_like(s)):
                        hits.append((rel, _fn(node), node.lineno, "compare"))
                elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                      and node.func.id in ("max", "min") and len(node.args) >= 2
                      and any(_bar_like(a) for a in node.args)
                      and any(_score_named(a) for a in node.args if not _bar_like(a))):
                    hits.append((rel, _fn(node), node.lineno, node.func.id))
    return hits


def test_13_no_score_is_compared_to_a_typed_number():
    """The proof protects a score compared to a bar that went through the SAME map. A typed
    number does not go through it — this is how the near-miss band, the theme `>= 50.0` and the
    floor telemetry would each have broken. Derived by walking the AST of the four shipped
    trees; every permitted site is NAMED."""
    # source-pin-ok: the property IS about source — "no typed bar exists anywhere in the four
    # shipped trees" is a population no behavioural test can enumerate (a new literal is in
    # code no test calls yet); an AST walk with named exceptions is the only decidable form
    hits = _literal_sites()
    unexpected = [h for h in hits if (h[0], h[1]) not in _LITERAL_ALLOWED]
    assert not unexpected, (
        "a score-named value is compared to a numeric literal — read the bar from ep_rubric "
        "(or name the site in _LITERAL_ALLOWED with its reason):\n  "
        + "\n  ".join(f"{f}:{ln} in {fn} ({kind})" for f, fn, ln, kind in unexpected))
    stale = set(_LITERAL_ALLOWED) - {(h[0], h[1]) for h in hits}
    assert not stale, f"_LITERAL_ALLOWED names sites that no longer exist: {sorted(stale)}"


def test_13_the_gate_can_see_what_it_is_for():
    """Not vacuous: the same walk flags the three shapes it exists to catch."""
    for snippet in ("x = a.get('ep_score') >= 50.0", "ok = ep_score < 65",
                    "y = max(ep_score, 55) >= bar", "z = row['live_ep_score'] > 70"):
        tree = ast.parse(snippet)
        found = any(
            (isinstance(n, ast.Compare) and any(_bar_like(s) for s in [n.left] + n.comparators)
             and any(_score_named(s) for s in [n.left] + n.comparators if not _bar_like(s)))
            or (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "max"
                and any(_bar_like(a) for a in n.args) and any(_score_named(a) for a in n.args))
            for n in ast.walk(tree))
        assert found, snippet
    assert not _bar_like(ast.parse("0").body[0].value)


# ── 14. the stamp gate ──────────────────────────────────────────────────────────────────────


def _tagged_tables() -> dict[str, str]:
    from agents.market_intelligence import db, missed_outcomes
    return {t: col for t, col, _d in db.EP_SCORE_SCALE_TABLES + missed_outcomes.EP_SCORE_SCALE_TABLES}


def test_14_the_tagged_tables_are_the_designs_list():
    assert set(_tagged_tables()) == {
        "mi_ep_alerts", "mi_live_trades", "mi_paper_trades", "mi_lowcap_paper_lane_alerts",
        "mi_live_fill_counterfactuals", "mi_catalyst_tier_shadow", "mi_ep_slot_rank_shadow",
        "mi_theme_axis_shadow", "mi_delayed_entry_watch", "mi_delayed_entry_trigger",
        "mi_cap_plus_one_shadow", "mi_ep_missed_outcomes", "mi_ep_theme_belonging_shadow"}


def test_14_the_column_has_no_default_anywhere():
    """NULL must mean "not stamped: resolve by date", never "current"."""
    # source-pin-ok: DDL is only observable as text without a database in the unit suite; a
    # DEFAULT on this column would silently stamp every forgetful writer as the current scale
    n = 0
    for path in (MI / "db.py", MI / "missed_outcomes.py", MI / "backtester" / "tracker.py"):
        for line in path.read_text().splitlines():
            code = line.split("--")[0]
            if re.search(r"\bep_score_scale\s+SMALLINT\b", code):
                n += 1
                assert "DEFAULT" not in code.upper(), f"{path.name}: {line.strip()}"
    assert n >= 2 * 11 + 4      # CREATE + ALTER for the 11 db.py tables, + the two in missed_outcomes
    assert ("ep_score_scale", "SMALLINT", None) in [
        tuple(c.value if isinstance(c, ast.Constant) else None for c in t.elts)
        for t in ast.walk(ast.parse((MI / "backtester" / "tracker.py").read_text()))
        if isinstance(t, ast.Tuple) and len(t.elts) == 3]


_INSERT_RE = re.compile(r"INSERT INTO\s+(mi_\w+)\s*\(([^)]*)\)", re.S)


def _inline_inserts() -> list[tuple[str, str, list[str]]]:
    """Every `INSERT INTO <tagged table> (<literal column list>)` in the shipped agents tree."""
    out = []
    tagged = _tagged_tables()
    for path in sorted((REPO / "agents").rglob("*.py")):
        for table, cols in _INSERT_RE.findall(path.read_text()):
            if table in tagged and "{" not in cols:
                out.append((str(path.relative_to(REPO)), table,
                            [c.strip() for c in cols.split(",") if c.strip()]))
    return out


def test_14_every_insert_that_writes_a_score_also_writes_its_scale_tag():
    # source-pin-ok: the stamp gate's population is every INSERT statement in the tree,
    # derived from source so a NEW writer fails here before it ever runs (the SQL is executed
    # against a mocked pool in every behavioural test, which cannot see a missing column)
    tagged = _tagged_tables()
    inserts = _inline_inserts()
    seen = {t for _f, t, _c in inserts}
    # the walk really finds the writers it is for (cannot pass on an empty population)
    assert {"mi_ep_alerts", "mi_live_trades", "mi_paper_trades", "mi_catalyst_tier_shadow",
            "mi_ep_slot_rank_shadow", "mi_theme_axis_shadow", "mi_cap_plus_one_shadow",
            "mi_ep_missed_outcomes", "mi_ep_theme_belonging_shadow"} <= seen
    assert sum(1 for _f, t, _c in inserts if t == "mi_live_trades") == 2
    assert sum(1 for _f, t, _c in inserts if t == "mi_ep_missed_outcomes") == 2
    for rel, table, cols in inserts:
        score_cols = [c for c in cols if c == tagged[table]
                      or (table == "mi_ep_theme_belonging_shadow" and c.startswith("ep_score_"))]
        if score_cols:
            assert "ep_score_scale" in cols, f"{rel}: INSERT INTO {table} writes a score, no tag"
    # the four writers whose column list is a tuple, not a literal
    from agents.market_intelligence import db
    assert {"ep_score", "ep_score_scale"} <= set(db.LIVE_FILL_CF_COLS)
    assert {"ep_score", "ep_score_scale"} <= set(db.LOWCAP_PAPER_LANE_COLS)
    assert {"ep_score", "ep_score_scale"} <= set(db._DELAYED_WATCH_UPSERT_COLS)
    src = (MI / "db.py").read_text()
    trig = src[src.index("async def insert_delayed_entry_trigger"):]
    trig = trig[:trig.index("sql = (")]
    assert '"ep_score"' in trig and '"ep_score_scale"' in trig
    # ...and no writer TYPES a version number: every tag comes from ep_rubric (the one
    # constant for a fresh score, the source row for a copy)
    for path in (REPO / "agents").rglob("*.py"):
        assert not re.search(r"ep_score_scale[\"']?\s*[:=]\s*[0-9]", path.read_text()), (
            f"{path.name} types a scale version instead of reading ep_rubric")


@pytest.mark.asyncio
async def test_14_a_fresh_alert_is_stamped_from_the_one_constant(monkeypatch):
    """insert_ep_alert binds the record's own tag (the detector stamps the ACTING side's
    version) and falls back to CURRENT_SCALE_VERSION only for a caller that scored with the
    live table and did not say so; an explicit None (a placeholder score) stays NULL."""
    from unittest.mock import AsyncMock, MagicMock
    from agents.market_intelligence import db
    conn = MagicMock()
    conn.execute = AsyncMock()
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(db, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(db, "_ensure_ep_alert_columns", AsyncMock())
    base = {"ticker": "AAA", "alert_date": date(2026, 12, 1), "gap_pct": 12.0,
            "ep_score": 81.2, "score_tier": "HIGH"}
    for record, expect in ((dict(base), CURRENT_SCALE_VERSION),
                           ({**base, "ep_score_scale": SCALE_V1}, SCALE_V1),
                           ({**base, "ep_score_scale": None}, None)):
        conn.execute.reset_mock()
        await db.insert_ep_alert(record)
        sql, *args = conn.execute.call_args.args
        assert "ep_score_scale)" in sql and "$24" in sql and len(args) == 24
        assert args[-1] == expect and args[4] == 81.2


def test_14_the_tag_backfill_touches_the_tag_only_and_only_pre_switch_rows():
    from agents.market_intelligence import db
    for table, score_col, date_col in db.EP_SCORE_SCALE_TABLES:
        carve, by_date = db.ep_score_scale_backfill_sql(table, score_col, date_col)
        for sql in (carve, by_date):
            assert sql.lstrip().startswith(f"UPDATE {table} t SET ep_score_scale =")
            assert sql.count("SET ") == 1                                      # never the score
            assert not re.search(rf"SET (t\.)?{score_col}\s*=", sql)
            assert "t.ep_score_scale IS NULL" in sql                            # idempotent
            assert f"t.{score_col} IS NOT NULL" in sql
        assert "FROM mi_ep_scan_log s" in carve and "s.score_side = 'legacy' THEN 1" in carve
        assert "DATE '2026-08-22'" in carve and "DATE '2026-11-28'" in carve
        assert f"t.{date_col} < DATE '2026-11-28'" in by_date


@pytest.mark.parametrize("day", [date(2026, 8, 24), date(2026, 8, 25), date(2026, 8, 26),
                                 date(2026, 8, 27), date(2026, 8, 28)])
def test_14_a_side_less_scored_scan_row_from_08_24_to_08_28_is_the_separation_era_by_date(day):
    """Precondition query Q1 (design §12): 326 SCORED mi_ep_scan_log rows dated 08-24..08-28
    carry NO `score_side` and NO `ep_bar` (both columns arrived 08-31). They are the separation
    era — version 2, the 1.25x+15 scale, including the retired x1.2 agreement boost (C6) — and
    the only thing that can say so is their DATE. Checked on every path such a row takes:

      - read in Python (the scan log has no tag column: bar stamp, else date);
      - read in SQL (the same resolution, the fragment db.py uses for scan-log copies);
      - the tag back-fill of the tables that DO carry a tag: the scan-log carve-out must SKIP
        a stamp-less scan row (it has nothing to say) so the by-date step tags that ticker's
        alert / trade rows as version 2."""
    from agents.market_intelligence import db
    row = {"scan_date": day, "ticker": "AAA", "ep_score": 96.2, "ep_bar": None,
           "score_side": None}
    assert er.scale_version_from_stamp(None, None) is None           # the stamp cannot say
    assert er.row_scale_version(row) == SCALE_V2                     # the date does
    assert er.resolve_scale_version(None, day, None, None) == SCALE_V2
    assert er.shown_score(row) == 81.2 and er.old_scale_mark(row) == ""
    assert er.model_prompt_score(row) == 96.2                        # a model reads it as stored
    # the agreement-boost top of those days: 141 there = 126 today, unclamped
    assert er.shown_score({**row, "ep_score": 141.0}) == 126.0
    # SQL: the scan-log fragment (aliased `s`), run on the same row
    frag = db._SCANLOG_SCALE_SQL.replace("s.", "")
    assert _sqlite(frag, scan_date=day, ep_bar=None, score_side=None) == SCALE_V2
    assert _sqlite(er.score_on_current_scale_sql("ep_score", frag), scan_date=day, ep_bar=None,
                   score_side=None, ep_score=96.2) == pytest.approx(81.2)
    # the back-fill: the carve-out's own predicate excludes the row, its version expression
    # has no answer for it anyway, and the by-date step gives version 2
    carve, by_date = db.ep_score_scale_backfill_sql("mi_ep_alerts", "ep_score", "alert_date")
    assert "AND (s.ep_bar IS NOT NULL OR s.score_side IS NOT NULL)" in carve
    assert "v.ver IS NOT NULL" in carve
    from_log = er.scale_version_sql(None, None, bar_col="ep_bar", side_col="score_side")
    assert _sqlite(from_log, ep_bar=None, score_side=None) is None
    assert _sqlite("(ep_bar IS NOT NULL OR score_side IS NOT NULL)", ep_bar=None,
                   score_side=None) == 0
    by_date_expr = er.scale_version_sql(None, "t.alert_date")
    assert f"SET ep_score_scale = {by_date_expr}" in " ".join(by_date.split())
    assert _sqlite(by_date_expr.replace("t.", ""), alert_date=day) == SCALE_V2
    # a LATER stamped row of the same era agrees with the date answer (no seam at 08-31)
    assert er.resolve_scale_version(None, date(2026, 8, 31), 65, "separation") == SCALE_V2


def test_14_08_22_and_08_23_hold_no_trading_day_so_the_date_rule_has_no_split_day_to_misread():
    """Q1 also found no rows on 08-22 / 08-23: a weekend. The first separation-era trading day
    is Monday 08-24, so "by date" never has to split a day between two rubrics."""
    assert rule_eras.SEP_SCORE_DATE == date(2026, 8, 22)
    assert date(2026, 8, 22).weekday() == 5 and date(2026, 8, 23).weekday() == 6
    assert er.resolve_scale_version(None, date(2026, 8, 21)) == SCALE_V1
    assert er.resolve_scale_version(None, date(2026, 8, 24)) == SCALE_V2


# ── 16. a copied score keeps its source row's scale (critic C4) ─────────────────────────────


def test_16_a_copy_takes_the_source_rows_tag_never_the_current_one():
    copy = er.scale_tag_of_copy
    assert CURRENT_SCALE_VERSION == SCALE_V3
    # a pre-switch alert copied days AFTER the switch
    assert copy({"ep_score": 96.2, "ep_score_scale": 2, "alert_date": date(2026, 11, 25)},
                date(2026, 12, 3)) == SCALE_V2
    # no tag on the source: ITS date decides, not the copy date and not "current"
    assert copy({"ep_score": 96.2, "alert_date": date(2026, 11, 25)}, date(2026, 12, 3)) == SCALE_V2
    assert copy({"ep_score": 70.0, "alert_date": date(2026, 6, 1)}, date(2026, 12, 3)) == SCALE_V1
    assert copy({"ep_score": 44.0, "ep_bar": 50.0, "score_side": "separation"}) == SCALE_V3
    assert copy({"ep_score": 44.0, "ep_bar": 70.0, "score_side": "legacy"}, date(2026, 12, 3)) == SCALE_V1
    assert copy({"ep_score": 80.0}, date(2026, 11, 30)) == SCALE_V3     # only the fallback date
    assert copy({"ep_score": None, "ep_score_scale": 2}) is None        # no score, no tag
    assert copy(None) is None


_COPY_MODULES = (
    "broker/entry_pipeline.py", "broker/live_tracker.py", "broker/order_manager.py",
    "delayed_entry_shadow.py", "live_fill_counterfactuals.py", "lowcap_paper_lane.py",
    "ep_slot_rank_shadow.py", "missed_outcomes.py", "theme_axis_shadow.py",
    "backtester/tracker.py",
)


@pytest.mark.parametrize("module", _COPY_MODULES)
def test_16_no_copy_site_reaches_for_the_current_scale_constant(module):
    src = (MI / module).read_text()
    assert "CURRENT_SCALE_VERSION" not in src and "scale_version_for_side" not in src, (
        f"{module} copies a stored score: its tag comes from the source row")
    assert "ep_score_scale" in src or "scale_tag_of_copy" in src


def test_16_the_copy_sites_carry_the_tag_end_to_end():
    from agents.market_intelligence.delayed_entry_shadow import _member_context
    from agents.market_intelligence.ep_slot_rank_shadow import compute_slot_rank_rows
    old_alert = {"ticker": "OLD", "ep_score": 96.2, "ep_score_scale": 2, "gap_pct": 12.0,
                 "alert_date": date(2026, 11, 25)}
    new_alert = {"ticker": "NEW", "ep_score": 81.2, "ep_score_scale": 3, "gap_pct": 12.0,
                 "alert_date": date(2026, 11, 30)}
    rows = compute_slot_rank_rows([old_alert, new_alert], {}, None, {}, "rs", "cron")
    assert {r["ticker"]: r["ep_score_scale"] for r in rows} == {"OLD": 2, "NEW": 3}
    assert _member_context({"ep_score": 96.2, "ep_score_scale": 2})["ep_score_scale"] == 2
    # SQL copies: the tag is derived from the source table's own row in the same statement
    from agents.market_intelligence import db, missed_outcomes
    assert "a.ep_score_scale IS NOT NULL THEN a.ep_score_scale" in db._ALERT_SCALE_SQL
    assert "s.score_side = 'legacy' THEN 1" in db._SCANLOG_SCALE_SQL
    assert "ep_score_scale" in db._EP_ALERT_ADMISSION_STAMP_SQL        # "copied VERBATIM"
    frag = missed_outcomes._MISSED_SCALE_TAG_SQL
    assert "wr.source = 'scan_filter'" in frag and "FROM mi_ep_scan_log s" in frag
    assert "FROM mi_ep_alerts a" in frag and "WHEN wr.ep_score IS NULL THEN NULL" in frag


# ── 17. no model sees a changed number (critic C1 + §9.3) ───────────────────────────────────

_MODEL_BOARD = [("NVDA", 52.8, 14.2), ("AMD", 40.0, 9.1), ("MRNA", 72.0, 10.04),
                ("TOP", 78.0, 22.5), ("FLT", 44.0, 8.8)]


def _alerts(version: int) -> list[dict]:
    scale = er.OUTPUT_SCALE_BY_VERSION[version]
    return [{"ticker": t, "gap_pct": gap, "ep_score": apply_output_scale(i, scale),
             "ep_score_scale": version, "alert_date": date(2026, 12, 1),
             "catalyst": f"{t} raised guidance on data-center demand",
             "claude_analysis": f"{t}: beat and raise", "grounded_text": None,
             "score_tier": "HIGH", "catalyst_quality": "strong"}
            for t, i, gap in _MODEL_BOARD]


def test_17_lane2_grouping_prompts_are_byte_identical_before_and_after():
    """The Lane-2 cohorts reach the load-bearing judge, which sets alert tiers: the number the
    grouping model reads must not move. "Before" = the old-scale board through the prompt;
    "after" = the SAME candidates stored on the new scale."""
    from agents.market_intelligence.theme_engine import (
        _build_lane2_registry_prompt, _lane2_v1_stock_lines)
    old, new = _alerts(SCALE_V2), _alerts(SCALE_V3)
    assert [a["ep_score"] for a in old] != [a["ep_score"] for a in new]      # the store DID move
    v2_old = _build_lane2_registry_prompt(old, [], [])
    v2_new = _build_lane2_registry_prompt(new, [], [])
    assert v2_old == v2_new
    assert _lane2_v1_stock_lines(old) == _lane2_v1_stock_lines(new)
    # and "before" really is what the pre-change code printed: the stored float, verbatim
    for a in old:
        assert f"- {a['ticker']} (gap {a['gap_pct']}%, ep {a['ep_score']}): " in v2_old
    assert "ep 81.0)" in v2_old and "ep 105.0)" in v2_old and "ep 112.5)" in v2_old
    assert _lane2_v1_stock_lines(old)[1].startswith("- AMD (gap 9.1%, ep 65.0): ")
    # the mixed window the critic named (old and new rows in one prompt) reads on ONE scale
    mixed = _build_lane2_registry_prompt(old[:2] + new[2:], [], [])
    assert mixed == v2_old


def test_17_an_old_rubric_or_unstamped_row_is_printed_exactly_as_stored():
    assert er.model_prompt_score({"ep_score": 70, "ep_score_scale": 1}) == 70
    assert repr(er.model_prompt_score({"ep_score": 70, "ep_score_scale": 2})) == "70"
    assert er.model_prompt_score({"ep_score": 88.5}) == 88.5
    assert er.model_prompt_score({"ep_score": None}) is None
    assert er.model_prompt_score({"ep_score": 50.0, "ep_score_scale": 3}) == 65.0


def test_17_the_management_judge_prompt_is_byte_identical_before_and_after():
    from agents.market_intelligence.mgmt_judge import _build_mgmt_prompt, assemble_mgmt_inputs
    position = {"ticker": "MRNA", "hold_days": 4, "entry_price": 100.0, "remaining_shares": 10,
                "account_mode": "live", "orb_low": 97.0, "stop_price": 99.0,
                "partial_taken": False, "alert_date": date(2026, 12, 1)}

    def prompt(version, where):
        a = _alerts(version)[2]
        thesis = {"catalyst": a["catalyst"], "score_tier": "HIGH", "ep_score": a["ep_score"],
                  "ep_score_scale": version, "alert_date": a["alert_date"],
                  "catalyst_quality": "game_changer"}
        if where == "thesis":
            return _build_mgmt_prompt(assemble_mgmt_inputs(dict(position), 104.0, thesis))
        pos = {**position, "ep_score": a["ep_score"], "ep_score_scale": version}
        return _build_mgmt_prompt(assemble_mgmt_inputs(pos, 104.0, None))

    for where in ("thesis", "position"):
        assert prompt(SCALE_V2, where) == prompt(SCALE_V3, where)
        assert "EP score: 105.0  |" in prompt(SCALE_V3, where)      # the old-scale number


# Every shipped module that BOTH calls a language model AND reads an EP score, each named with
# what its prompt does with the number. Derived below from source; a new module fails the test
# until it is read and added here on purpose.
_MODEL_CALLERS_THAT_READ_A_SCORE = {
    "theme_engine.py": "PROMPT PRINTS IT — Lane-2 grouping (v1 + v2); cohorts reach the tier-"
                       "setting judge. Kept on the 08-22 scale via model_prompt_score (C1).",
    "mgmt_judge.py": "PROMPT PRINTS IT — the shadow management judge. Kept on the 08-22 scale "
                     "via model_prompt_score (design §9.3).",
    "ep_grade_judge.py": "the load-bearing judge: ep_score rides in its payload dict only; "
                         "_build_judge_prompt prints none of it (asserted below).",
    "ep_detector.py": "the catalyst grader runs BEFORE the score exists; ep_score appears in "
                      "scoring, scan-log rows and audit JSON, never in the grader prompt.",
    "postmortem.py": "NARRATIVE model (operator-facing prose, no grade, no order): reads the "
                     "alert as JSON context — today's-scale score, with the bar converted too.",
    "system_review.py": "NARRATIVE model (the weekly review): its loser list carries the score "
                        "on today's scale (helper on read, design §9.3).",
    "agent.py": "the free-form chat reply (_handle_general): its context prints the ACTING BAR "
                "and the alert COUNT, no score. Every other ep_score use is a Telegram render.",
    "scheduler.py": "two model calls (stock descriptions, the chart-axis shadow): neither "
                    "prompt carries a score; ep_score is in the ep_alert audit summary only.",
}
# how a module reaches a model here: the shared client / models modules, the judge transport,
# or a raw client call
_MODEL_CALL_MARKERS = ("from shared.llm", "import shared.llm", "judge_transport",
                       "make_async_anthropic", "_get_anthropic_client", "messages.create")


def test_17_the_population_of_model_inputs_is_derived_and_every_member_is_named():
    """Critic C1 was a model input the inventory missed. This derives the population —
    every module under agents/market_intelligence that calls a model AND reads `ep_score` —
    so the next one cannot be missed the same way."""
    # source-pin-ok: a population check — "which modules both call a model and read a score"
    # can only be derived from source; the two that PRINT it are exercised behaviourally by
    # the byte-identity tests above
    import inspect
    found = set()
    for path in sorted(MI.rglob("*.py")):
        if "backtester" in path.parts:
            continue
        src = path.read_text()
        code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("#"))
        if any(m in code for m in _MODEL_CALL_MARKERS) and re.search(r"[\"']ep_score[\"']", code):
            found.add(path.name)
    assert found == set(_MODEL_CALLERS_THAT_READ_A_SCORE), (
        "the set of modules that call a model and read an EP score changed — read the new "
        "one's prompt, then name it with what its prompt does with the number: "
        f"{sorted(found ^ set(_MODEL_CALLERS_THAT_READ_A_SCORE))}")
    # the two whose prompt PRINTS the score are exactly the two routed through the helper
    routed = {p.name for p in MI.glob("*.py")
              if "model_prompt_score" in p.read_text() and p.name != "ep_rubric.py"}
    assert routed == {n for n, why in _MODEL_CALLERS_THAT_READ_A_SCORE.items()
                      if why.startswith("PROMPT PRINTS IT")}
    from agents.market_intelligence import ep_grade_judge
    assert "ep_score" in inspect.getsource(ep_grade_judge.assemble_judge_inputs)
    assert "ep_score" not in inspect.getsource(ep_grade_judge._build_judge_prompt)


def test_17_the_narrative_models_get_one_scale_score_and_bar_together():
    """The postmortem model reads the alert as JSON. A pre-switch alert's score and the bar
    beside it are both converted, so the narrative never sets a new-scale score against an
    old-scale bar; the scale tag itself is not passed to the model."""
    from agents.market_intelligence.postmortem import _alert_on_todays_scale
    old = {"catalyst": "c", "catalyst_quality": "strong", "ep_score": 96.2, "ep_score_scale": 2,
           "alert_date": date(2026, 10, 30), "score_tier": "HIGH"}
    out = _alert_on_todays_scale(old)
    assert out["ep_score"] == 81.2 and "ep_score_scale" not in out and "alert_date" not in out
    assert "ep_score_old_scale" not in out
    legacy = _alert_on_todays_scale({**old, "ep_score": 88.0, "ep_score_scale": 1})
    assert legacy["ep_score"] == 88.0 and legacy["ep_score_old_scale"] is True
    assert _alert_on_todays_scale(None) is None
    assert er.shown_score({"ep_bar": 65.0, "score_side": "separation"}, "ep_bar") == 50.0
    assert er.shown_score({"ep_bar": 75.0, "score_side": "legacy"}, "ep_bar") == 75.0


# ── 15. the independent rebuild ─────────────────────────────────────────────────────────────


def test_15_the_shown_score_and_the_raw_rubric_agree_without_the_scale():
    """For every grid candidate: sum the stored raw parts (the breakdown already holds the floor
    lift), multiply, decide at internal 40 — never touching the scale. That set must equal the
    rows whose SHOWN score is at or above 50. This is the live verify's rebuild, run here."""
    rebuilt, shown = set(), set()
    for case_id, kw in _grid():
        score, breakdown = _score_ep(**kw)
        internal = round(sum(breakdown.values()) * kw["regime_multiplier"], 1)
        if internal >= SEPARATION_BAR_RAW:
            rebuilt.add(case_id)
        if score >= SEPARATION_BAR:
            shown.add(case_id)
    assert rebuilt == shown
    assert 200 < len(shown) < 2500          # both outcomes are well represented


# ── the notice, the Bull tag, the allocator label, the telemetry flags ──────────────────────


@pytest.mark.asyncio
async def test_the_scale_notice_goes_out_once_per_surface(monkeypatch):
    from agents.market_intelligence import briefing, db
    sent: set[str] = set()

    async def exists(event_type, summary):
        return (event_type, summary) in sent

    async def log(event_type, summary, *a, **k):
        sent.add((event_type, summary))

    monkeypatch.setattr(db, "audit_event_exists", exists)
    monkeypatch.setattr(db, "log_audit_event", log)
    first = await briefing.score_scale_notice_once("alert")
    assert first == briefing.SCORE_SCALE_NOTICE
    assert "0-100" in first and "bar is 50 (was 65)" in first and "15 lower" in first
    assert await briefing.score_scale_notice_once("alert") == ""
    assert await briefing.score_scale_notice_once("briefing") == briefing.SCORE_SCALE_NOTICE
    assert await briefing.score_scale_notice_once("briefing") == ""

    async def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(db, "audit_event_exists", boom)
    assert await briefing.score_scale_notice_once("alert") == ""       # never raises


def test_the_bull_multiplier_stays_inside_the_score_and_is_named_in_words():
    from agents.market_intelligence.briefing import _format_ep_ticker_block, _regime_boost_tag
    assert _regime_boost_tag({"regime_multiplier": 1.2}) == " (Bull x1.2)"
    assert _regime_boost_tag({"regime_multiplier": 1.0}) == ""
    assert _regime_boost_tag({}) == ""
    ep = {"ticker": "MRNA", "score_tier": "HIGH", "gap_pct": 10.0, "ep_score": 90.0,
          "catalyst_quality": "game_changer", "rel_volume": 3.0}
    assert "score *90* (Bull x1.2) " in _format_ep_ticker_block({**ep, "regime_multiplier": 1.2})[0]
    assert "(Bull" not in _format_ep_ticker_block(ep)[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("separation_on,expect", [(True, "eligible"), (False, "ineligible")])
async def test_the_allocator_label_compares_to_the_acting_bar(monkeypatch, separation_on, expect):
    """Fork 6: `legacy_eligible` compares the score to the bar that ACTS. A score of 55 is over
    the separation bar (50) and under the Choppy regime row's bar (70): eligible while the
    separation switch is ON, ineligible on the revert side. Before, it read the regime row's 70
    on both sides."""
    from unittest.mock import AsyncMock
    from agents.market_intelligence import cross_strategy_allocator as alloc
    from agents.market_intelligence import db, regime
    target = date(2026, 12, 1)
    rows = [{"id": 1, "ticker": "AAA", "alert_date": target, "strategy": "magna53",
             "composite_score": 0, "status": "pending",
             "raw_dimensions": {"ep_score": 55.0, "catalyst_quality": "strong", "pm_rvol": 3.0,
                                "gap_pct": 12.0, "regime": "Choppy"}}]
    monkeypatch.setattr(db, "get_pending_allocations_for_date", AsyncMock(return_value=rows))
    monkeypatch.setattr(db, "get_open_position_count", AsyncMock(return_value=0))
    monkeypatch.setattr(db, "get_deprecated_strategy_signal_types", AsyncMock(return_value=set()))
    monkeypatch.setattr(db, "mark_pending_allocations_evaluated", AsyncMock())
    audit = AsyncMock()
    monkeypatch.setattr(db, "log_audit_event", audit)
    monkeypatch.setattr(regime, "get_current_regime",
                        AsyncMock(return_value={"regime": "Choppy", "ep_threshold": 70}))
    monkeypatch.setattr(er, "read_separation_toggle", AsyncMock(return_value=separation_on))
    await alloc.run_shadow_allocation(target)
    detail = json.loads(audit.call_args.kwargs["detail"])
    assert [w["legacy_eligible"] for w in detail["winners"]] == [expect]


def test_the_floor_telemetry_flags_are_legacy_side_only():
    from agents.market_intelligence.ep_detector import _conviction_floor_flags
    assert _conviction_floor_flags(52.0, 70.0) == {
        "would_be_high_at_55": False, "would_be_high_at_58": False, "would_be_high_at_60": False}
    assert _conviction_floor_flags(52.0, 58.0) == {
        "would_be_high_at_55": False, "would_be_high_at_58": True, "would_be_high_at_60": True}


# ── the dashboard export (portfolio-app2 reads it) ──────────────────────────────────────────


def test_the_trades_export_ships_the_converted_score_and_the_tag():
    """§4.4: the trades export carries the converted score plus the tag, so the dashboard's
    Score column reads on today's scale. The SQL file is static, so its expression is pinned
    to the Python twin — a version added to ep_rubric fails here until the export follows."""
    sql = (REPO / "scripts" / "export_trades_snapshot.sql").read_text()
    ver = er.scale_version_sql("ep_score_scale", "alert_date")
    now = er.score_on_current_scale_sql("ep_score", ver)
    assert f"COALESCE({now}, 0)::float8 AS ep_score," in sql
    assert "COALESCE(ep_score, 0)::float8 AS ep_score_stored," in sql
    assert f"{ver} AS ep_score_scale," in sql


@pytest.mark.asyncio
async def test_14_the_backfill_runs_every_table_once_and_is_a_cheap_no_op_afterwards(monkeypatch):
    """First boot: 13 tables, two UPDATEs each. Every boot after: one EXISTS per table and no
    UPDATE at all. One table failing never stops the rest (and is reported, not swallowed)."""
    from unittest.mock import AsyncMock, MagicMock
    from agents.market_intelligence import db
    conn = MagicMock()
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(db, "get_pool", AsyncMock(return_value=pool))

    conn.fetchval = AsyncMock(return_value=True)

    async def execute(sql, *a):
        if "UPDATE mi_ep_slot_rank_shadow" in sql:
            raise RuntimeError("relation busy")
        return "UPDATE 4"

    conn.execute = AsyncMock(side_effect=execute)
    out = await db.backfill_ep_score_scale()
    assert len(out) == 13 and set(out) == set(_tagged_tables())
    assert out["mi_ep_alerts"] == 8 and out["mi_cap_plus_one_shadow"] == 8
    assert str(out["mi_ep_slot_rank_shadow"]).startswith("FAILED: relation busy")
    assert conn.fetchval.await_args.args[1] == er.SCALE_V3_SWITCH_DATE

    conn.fetchval = AsyncMock(return_value=False)          # nothing left to tag
    conn.execute = AsyncMock()
    assert await db.backfill_ep_score_scale() == {t: 0 for t in _tagged_tables()}
    conn.execute.assert_not_awaited()


# ── the two writers on the money path copy the alert's own tag ──────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("alert,expect", [
    ({"ep_score": 86.0, "ep_score_scale": 2, "alert_date": date(2026, 11, 25)}, SCALE_V2),
    ({"ep_score": 71.0, "ep_score_scale": 3}, SCALE_V3),
    ({"ep_score": 71.0, "ep_score_scale": 1}, SCALE_V1),     # a separation-OFF day's alert
    ({"ep_score": 71.0}, "by the insert date"),               # no tag on the dict: ITS day
    ({"ep_score": None}, None),                               # no score, no tag
    (None, None),
], ids=["tag2", "tag3", "legacy-side", "untagged", "no-score", "no-alert"])
async def test_16_the_skipped_trade_row_carries_the_alerts_own_tag(monkeypatch, alert, expect):
    from unittest.mock import AsyncMock
    from agents.market_intelligence.broker import live_tracker as lt
    from tests.conftest import make_mock_pool
    pool, conn = make_mock_pool()
    conn.execute = AsyncMock()
    monkeypatch.setattr(lt, "get_pool", AsyncMock(return_value=pool))
    day = date(2026, 12, 3)
    await lt._insert_skipped_trade("AAA", day, alert, None, "block:max_positions",
                                   signal_type="magna53", account_mode="live")
    sql, *args = conn.execute.await_args.args
    assert "account_mode, ep_score_scale)" in sql and len(args) == 10
    assert args[-1] == (er.scale_version_for_date(day) if expect == "by the insert date" else expect)
    assert args[2] == (alert or {}).get("ep_score")           # the score itself is untouched


@pytest.mark.asyncio
@pytest.mark.parametrize("ctx_extra,expect", [
    ({"ep_score": 86.0, "ep_score_scale": 2}, SCALE_V2),
    ({"ep_score": 71.0, "ep_score_scale": 1}, SCALE_V1),
    ({"ep_score": 71.0}, "by the entry date"),
], ids=["tag2", "legacy-side", "untagged"])
async def test_16_the_entry_row_carries_the_alerts_own_tag(monkeypatch, ctx_extra, expect):
    """The REAL submit_trade_entry against the fake book of the cap-race test: the
    `INSERT INTO mi_live_trades` binds the alert's own scale tag last ($18), never the
    current constant — and every earlier position is where it was."""
    from tests import test_461_cap_toctou_race as cap
    db = cap.FakeDB()
    cap._wire(monkeypatch, db)
    seen: list[tuple] = []
    real = cap.FakeConn.fetchval

    async def spy(self, sql, *args):
        if "INSERT INTO mi_live_trades" in " ".join(sql.split()):
            seen.append(args)
        return await real(self, sql, *args)

    monkeypatch.setattr(cap.FakeConn, "fetchval", spy)
    await cap.ep.submit_trade_entry(
        alert_context={"ticker": "AAA", "catalyst_quality": "strong", "gap_pct": 10.0, **ctx_extra},
        spec_builder=cap._spec_builder, regime_record=None, strategy_label="ORB",
        signal_type="magna53", today=cap._TODAY, atr_14=1.0, fade_midpoint_ratio=None)
    assert len(seen) == 1, "the entry INSERT did not run"
    args = seen[0]
    assert len(args) == 18
    assert args[-1] == (er.scale_version_for_date(cap._TODAY) if expect == "by the entry date"
                        else expect)
    assert (args[0], args[2], args[14], args[15]) == ("AAA", ctx_extra["ep_score"], "magna53", "live")


def test_a_placeholder_zero_is_never_converted_into_a_negative_score():
    """The entry pipeline stores 0 when an alert carries no score. On a scale-2 row that 0 is
    below the scale's own floor (15): it is shown as written, not as "-15"."""
    assert score_on_current_scale(0, SCALE_V2) == (0.0, True)
    assert score_on_current_scale(14.9, SCALE_V2) == (14.9, True)
    assert score_on_current_scale(15.0, SCALE_V2) == (0.0, True)       # the scale's real floor
    assert score_on_current_scale(15.1, SCALE_V2) == (0.1, True)
    assert er.shown_score({"ep_score": 0, "alert_date": date(2026, 10, 1)}) == 0.0


def test_the_backfill_statements_are_in_the_deploy_time_prepare_gate():
    """A back-fill statement Postgres rejects is only a logged warning at boot. The deploy gate
    prepares every one of them against the production schema instead — derived from db.py's own
    table list, so a 14th tagged table is prepared without anyone remembering to add it."""
    import scripts.preflight_db_updates as pf
    from agents.market_intelligence import db
    stmts = db.ep_score_scale_backfill_statements()
    assert len(stmts) == 3 * len(_tagged_tables()) == 39
    registered = {sql for _label, sql in pf.SHADOW_WRITER_STATEMENTS}
    assert all(sql in registered for _label, sql in stmts)
    for table in _tagged_tables():
        assert sum(1 for label, _ in stmts if f": {table} " in label) == 3


# ── review fixes (2026-11-22 adversarial review) ─────────────────────────────────────────────


def test_every_module_level_statement_naming_the_tag_is_in_the_deploy_prepare_gate():
    """The tag column is added by the market-agent's boot; the execution service reads it at
    09:31 (the HIGH-alert SELECT). A statement that names the column and is not prepared at
    deploy time first runs in the market — so the population is DERIVED (every module-level SQL
    string under agents/market_intelligence that names `ep_score_scale`) and each member must be
    registered, by identity, in the gate."""
    import importlib
    import scripts.preflight_db_updates as pf
    registered = {id(sql) for _l, sql in (*pf.TRADE_LIFECYCLE_UPDATES, *pf.SHADOW_WRITER_STATEMENTS)}
    found, missing = [], []
    for path in sorted(MI.rglob("*.py")):
        # the offline backtester is not on the deployed entry path (and is stubbed by other tests)
        if "backtester" in path.parts:
            continue
        # the module's VALUES are read (what it would send to Postgres), never its text
        mod = importlib.import_module(".".join(path.relative_to(REPO).with_suffix("").parts))
        for name, val in list(vars(mod).items()):
            if (isinstance(val, str) and "ep_score_scale" in val
                    and re.match(r"\s*(--[^\n]*\n\s*)*(WITH|SELECT|INSERT|UPDATE)\b", val, re.I)):
                found.append(f"{mod.__name__}.{name}")
                if id(val) not in registered:
                    missing.append(f"{mod.__name__}.{name}")
    assert "agents.market_intelligence.broker.live_tracker._HIGH_ALERT_SELECT_SQL" in found
    assert not missing, f"not prepared at deploy time: {missing}"


def test_the_paper_lane_high_read_carries_the_tag_the_paper_entry_copies():
    """The lowcap paper order step copies the lane row's score into mi_live_trades and tags it
    with `scale_tag_of_copy`. Without the column in the read, the tag falls back to the date —
    which marks a separation-OFF day's old-rubric score as the current scale."""
    from agents.market_intelligence import db
    assert re.search(r"\bep_score_scale\b", db._LOWCAP_PAPER_LANE_HIGHS_SQL)
    row = {"ticker": "SMLL", "ep_score": 72.0, "ep_score_scale": SCALE_V1,
           "alert_date": date(2026, 12, 1)}
    assert er.scale_tag_of_copy(row, date(2026, 12, 1)) == SCALE_V1


def test_a_placeholder_zero_reaches_a_model_as_zero_not_fifteen():
    """The entry pipeline writes 0 when an alert carries no score. Before the switch the
    management judge read "0" for such a position; mapping a new-scale 0 back (+15) would make it
    read "15.0" — a changed model input with no real score behind it."""
    assert er.model_prompt_score({"ep_score": 0.0, "ep_score_scale": SCALE_V3}) == 0.0
    assert er.model_prompt_score({"ep_score": 0.0, "ep_score_scale": SCALE_V2}) == 0.0
    # a real new-scale score still maps back exactly
    assert er.model_prompt_score({"ep_score": 50.0, "ep_score_scale": SCALE_V3}) == 65.0
