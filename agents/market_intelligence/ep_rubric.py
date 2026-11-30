"""MAGNA53 EP score rubric — Stage 2 of the score-tunability plan (2026-08-22).

Pure refactor: `_score_ep` in `ep_detector.py` used to have every weight as an
inline literal buried inside if/elif ladders — nothing could be tuned without
editing scoring logic, and nothing could be swept. `SCORE_WEIGHTS` below is
the SAME values, named and centralized so a future weight sweep (Stage 5 of
the plan) can vary them without touching control flow.

⚠ SINCE THE #533 SEPARATION CHANGE (2026-08-22, OPERATOR-SIGNED) THIS FILE
CARRIES TWO TABLES, AND WHICH ONE ACTS IS ONE RUNTIME FLAG:

- `SCORE_WEIGHTS` (LIVE side, flag ON): the gap ladder is FLAT (every
  qualifying gap = 10 pts) and the conviction floor is trimmed to the single
  gap>=10 + game_changer -> 60 rescue (branch 4). Ships WITH the uniform
  HIGH bar `SEPARATION_BAR` — three coupled parts, one change. Since the
  #533 RESCALE (2026-08-22) the live side also carries `output_scale` and the
  bar is expressed on that presented scale — a presentation change with a
  proven-identical alerting set, see `apply_output_scale` below. THE 0-100
  SCALE (operator-signed 2026-11-22, live from rule_eras.SCORE_SCALE_0_100_FROM):
  presented = 1.25 x internal (the +15 dropped), range 0 to 97.5, bar 50 =
  the same internal 40. Before it: 1.25 x internal + 15, bar 65
  (`OUTPUT_SCALE_V2`, kept so old rows can be rebuilt). Stored scores carry a
  scale tag and are converted on read — see SCORE SCALE VERSIONS below.
- `SCORE_WEIGHTS_LEGACY` (revert side, flag OFF): the pre-change table,
  byte-identical to what `_score_ep` computed before 2026-08-22 — proven by
  `tests/test_ep_score_stage2_refactor.py`, which pins `_score_ep`'s outputs
  across a boundary sweep captured from the pre-refactor code and re-asserts
  them against the LEGACY table (the revert flag restores exactly the old
  scoring).

THE ONE REVERT FLAG: `ep_score_separation` runtime toggle /
`EP_SCORE_SEPARATION_ENABLED` env, default ON — read once per scan tick in
`run_ep_scan` via `db.get_runtime_toggle` (the catalyst_tier_lattice
pattern; instant no-redeploy revert, ~60s cache lag). OFF -> the LEGACY
table + the per-regime bar (65/70/75/80, regime.py) act — all three parts
revert together. `resolve_score_weights` / `resolve_ep_bar` below are the
ONLY switch points. Operator sign-off + evidence:
docs/setups/magna53_ep.md change log 2026-08-22 +
docs/analysis/score_separation_533_2026-08-22.md. Any further criterion
change: CHANGE_PROCESS + operator sign-off (THE LINE).

Shape follows the house precedent, `catalyst_rubric.py:66-68`
(`AXIS_MAX`/`AXIS_WEIGHT`/`MAX_COMPOSITE`): tunable values live in a plain
dict, not scattered through function bodies. `_score_ep`'s components are
heterogeneous (ordered tier ladders, categorical maps, boolean bonuses, a
multi-condition floor) rather than catalyst_rubric's uniform per-axis
max/weight, so each `SCORE_WEIGHTS[component]` entry carries whatever shape
that component needs — a `tiers` list of `(threshold, points)` pairs read
by `tier_points()` below for the ladders, a flat map for `catalyst`, a
single threshold for `float`, an ordered `rules` list for `conviction_floor`
(first match wins, mirroring the original elif chain).

Provenance: the full original inline comments (evidence, dates, operator
sign-offs, doc citations) move here with their literals rather than staying
behind in `ep_detector.py` pointing at nothing — this file is now the single
place a tunable value and the evidence for it live together. Each entry also
carries a short `"source"` one-liner for at-a-glance citation.

NOT included here (out of scope for this refactor):
- The regime multiplier (Bull=1.2x / else=1.0x) is computed at
  `ep_detector.py:2516`, OUTSIDE `_score_ep`'s body, and is already passed
  into `_score_ep` as the `regime_multiplier` parameter — i.e. already
  externalized/tunable at the call site. Per this stage's explicit scope
  ("do not touch anything outside `_score_ep`'s body"), that literal is left
  where it is. `_score_ep` itself does nothing but `raw_score *
  regime_multiplier` — there is no inline literal there to extract.
SINCE 2026-08-22 (the SHORTLIST PRE-SCORE flip, operator-directed) this file
ALSO carries `SHORTLIST_WEIGHTS` — the second table the plan promised: the
shortlist answers "who is worth paying to grade", the score answers "how good
is it". Both tables live in this one file so they cannot drift into two
conventions. See the SHORTLIST section at the bottom of the module.
"""
from __future__ import annotations

import datetime as _dt
import logging

logger = logging.getLogger(__name__)


def tier_points(value: float, tiers: list[tuple[float, int]], default: int = 0) -> int:
    """Return the points for the first tier whose threshold `value` clears.

    `tiers` must be sorted descending by threshold (highest tier first) —
    every ladder below is authored in that order, matching the original
    if/elif ... else chains it replaces (first-match-wins, same as elif).
    """
    for threshold, points in tiers:
        if value >= threshold:
            return points
    return default


def resolve_conviction_floor(
    gap_pct: float, catalyst_quality: str, rules: list[dict],
) -> int | None:
    """First matching rule wins — mirrors the original if/elif/elif/elif
    chain exactly (order in `rules` IS the precedence, not just documentation).
    Returns None when no rule matches (the original left `conviction_floor`
    out of the breakdown dict entirely in that case)."""
    for rule in rules:
        if gap_pct >= rule["min_gap"] and catalyst_quality == rule["catalyst"]:
            return rule["floor"]
    return None


def apply_output_scale(final_score: float, scale: dict | None) -> float:
    """#533 RESCALE (2026-08-22) — the ONE presentation transform. Since the
    0-100 switch (2026-11-22 ruling) the live scale is mult 1.25, offset 0 and
    the bar is T(40) = 50; every number in the proof below that reads 65 / +15
    describes the 2026-08-22 scale (`OUTPUT_SCALE_V2`), and the SAME argument
    holds with offset 0: 39.9 -> 49.875 -> 49.9 (< 50), 40.0 -> exactly 50.0
    (tests/test_ep_score_0_100_invariant.py).

    presented = round(mult x final + offset, 1), applied to the ALREADY-ROUNDED
    final score (raw x regime multiplier, 1 decimal) as the LAST step of
    `_score_ep`. `scale` is `weights["output_scale"]` — a dict on the
    separation table, None on the legacy table (no-op).

    WHY THIS CANNOT CHANGE WHAT ALERTS (the order-of-operations proof):
    - It sits AFTER the conviction floor (which forces a raw value BEFORE the
      regime multiplier) and AFTER the multiplier — so it acts on the single
      final number, whatever branch produced it. An affine map with mult > 0
      is strictly increasing: s1 >= s2 <-> T(s1) >= T(s2), floor-forced or not.
    - The bar goes through the SAME function (SEPARATION_BAR = T(40) = 50 since #731 part 2; 65 under the old +15 map), so
      `score >= bar` is decided identically on either scale.
    - Rounding cannot flip the boundary: the input is already rounded to one
      decimal, so with mult=1.25 (exactly 5/4 in binary) the largest sub-bar
      input 39.9 maps to 64.875 -> rounds to 64.9 < 65, while 40.0 maps to
      exactly 65.0. Pinned exhaustively by tests/test_533_rescale_invariant.py.

    WHY: the separation change made the score's ORDERING right but left the
    NUMBERS unreadable — every score fell, the bar dropped to 40 (below the
    legacy 50 cutline), and the bands went incoherent. Operator: "the proper
    fix ... is to increase score of EPs, lower score of non EPs and keep bar
    at reasonable level". This transform does exactly that without touching a
    single weight: on the measured #533 corpus, graded real EPs present
    ~67-105 (the four alerting @known members: 67.5 / 67.5 / 90 / 105),
    routine-graded ordinary gappers present ~30-52 (median 40.5), the
    observable scale floor (a qualifying gap and nothing else) is 27.5, and
    the bar returns to a round 65. Weights, tier cuts, and the raw bar (40)
    are untouched in raw terms — ordering and the alerting set are preserved
    by construction and proven by test.
    """
    if not scale:
        return final_score
    return round(final_score * scale["mult"] + scale["offset"], 1)


SCORE_WEIGHTS = {
    # Gap magnitude — FLAT since #533 (2026-08-22, operator-signed): a
    # qualifying gap is ADMISSION EVIDENCE, not ranking points. The old
    # 25/20/15/10 ladder paid gap SIZE, and gap size runs BACKWARDS on real
    # EPs (AUC 0.34; real EPs' median gap is 9.9% vs ordinary gappers' 12%+)
    # — 30 of an ordinary HIGH's raw points came from this ladder. Flat 10 =
    # the modal real EP's gap credit. The 8% cut matches the old lowest tier:
    # WHAT qualifies is unchanged, what a bigger gap PAYS is.
    # Evidence: docs/analysis/score_separation_533_2026-08-22.md Result 3.
    "gap": {
        "tiers": [
            (8, 10),
        ],
        "default": 0,
        "source": "flat-10, #533 separation change, operator-signed "
                   "2026-08-22 (score_separation_533_2026-08-22.md); the "
                   "old 25/20/15/10 ladder lives in SCORE_WEIGHTS_LEGACY",
    },

    # LIQUIDITY — operator-signed 2026-08-22, replaces the RVOL tiers.
    # WHY: the old tiers scored "how unusual is today's volume vs this stock's own
    # normal". Real EPs do not look like that — the labelled cohort's MEDIAN is
    # 1.8x, which earned ZERO under the old ladder, while a sleepy micro-cap at 3x
    # scored 10. Measured on 26 labelled real EPs vs 1,074 ordinary gap days:
    # ex-ante 20-day ADV$ separates at AUC 0.72 vs day-RVOL's 0.31 (0.5 = a coin
    # flip; the old component ran BACKWARDS). It also needs no intraday projection
    # and is already computed per scan row. Evidence + tier derivation:
    # docs/analysis/score_redesign_proposal_533_2026-08-22.md. SSoT: magna53_ep.md.
    # ⚠ The separate 2.0x session-RVOL GATE is untouched — this changes RANKING only.
    #
    # ADV unknown (new listing, thin history): fall back to the OLD RVOL ladder
    # rather than award 0 — a data gap must never silently sink a candidate (P1:
    # a false exclusion is invisible). Mirrors `_check_adv_dollar_volume`, which
    # also lets an unknown-ADV name through rather than dropping it. Fallback
    # signal is `projected_vol_multiple` when known (post-open), else
    # `rel_volume` (premarket, `projected_vol_multiple is None`).
    "liquidity": {
        "adv_tiers": [
            (500_000_000, 15),
            (250_000_000, 12),
            (100_000_000, 10),
            (50_000_000, 7),
        ],
        "adv_default": 0,
        "fallback_tiers": [
            (10, 15),
            (5, 12),
            (3, 10),
            (2, 7),
        ],
        "fallback_default": 0,
        "source": "docs/analysis/score_redesign_proposal_533_2026-08-22.md; "
                   "operator-signed 2026-08-22; AUC 0.72 vs old RVOL ladder's 0.31",
    },

    # Catalyst quality — the single most important EP signal.
    # "mna" should never reach scoring (hard-filtered above), but treat as 0
    # if it does — same for any other unrecognized label (falls to else -> 0).
    "catalyst": {
        "points": {
            "game_changer": 25,
            "strong": 15,
        },
        "default": 0,
        "source": "point values date to commit 77179405, 2026-03-20 "
                   "('rebalance MAGNA53 scoring'); unchanged since "
                   "(git log -S verified)",
    },

    # Low float bonus — DROPPED to 0 points 2026-11-22 (operator ruling "go with rec", #714 re-read:
    # the stored-era lean did not replicate on the fresh block — low float ran 4 of 31 vs the rest
    # 12 of 71, one-sided p 0.86 — and removing the points flipped 0 of 103 alerts). The key stays so
    # the breakdown, the stored rows and /why keep one shape; it simply pays nothing.
    "float": {
        "max_shares": 50_000_000,
        "points": 0,
        "default": 0,
        "source": "present since the original Market Intelligence Agent POC "
                   "commit (cb289116); threshold unchanged since "
                   "(git log -S verified)",
    },

    # Volume conviction: pre-market volume vs stock's own historical ADV
    # distribution (percentile, 0-100; see `_volume_percentile`).
    "vol_conviction": {
        "tiers": [
            (90, 5),
            (70, 3),
        ],
        "default": 0,
        "source": "added commit 5c2a1dc2, 2026-03-14 ('Add pre-market volume "
                   "percentile to EP scoring'); tiers unchanged since "
                   "(git log -S verified)",
    },

    # R4 in-theme bonus (2026-05-17 ship). +10 when ticker is in an
    # Accelerating or Mainstream theme on alert_date. Env-flagged
    # (`R4_THEME_BONUS_ENABLED`, checked in `_score_ep` — control flow, not a
    # tunable value, stays there) for fast rollback. Under current
    # ep_threshold=70 this is decorative — verified via pre-ship SQL (0
    # MODERATE-in-theme alerts in 60d would cross HIGH with +10). Shipped for
    # telemetry/visibility: score breakdown surfaces the theme context, and
    # Phase 5 meta-rubric will compose theme_context as a separate scoring
    # input with its own calibrated weights. Evidence: in-theme alerts had
    # 67% WR vs 40% uncovered in label cross-tab; +27pp lift.
    "theme_bonus": {
        "points": 10,
        "default": 0,
        "source": "R4 ship 2026-05-17 — +27pp WR lift, in-theme vs uncovered",
    },

    # Conviction floor — TRIMMED to the single branch-4 rescue by #533
    # (2026-08-22, operator-signed). Branches 1-3 (15%+gc->80, 20%+strong->80,
    # 15%+strong->70) were built 2026-03-20 (77179405/63eda07a) explicitly so
    # a 20% gapper scores >=70 on its own — the back door that kept paying gap
    # size after the ladder flattened: they bound on 28% of ordinary
    # admissible gappers vs 8% of real EPs (mean lift +9.9 vs +2.1 pts), and
    # 93% of ordinary HIGHs needed a floor to clear their bar. DELETED.
    # ⚠ Branch 4 (gap>=10 + game_changer -> 60) SURVIVES BY DESIGN: added
    # 2026-04-14 (ed3e514e) as the scoring-dead-zone fix FOR a real EP (BE),
    # and it is what fires MRNA HIGH at its operational 10% gap read
    # (floor 60 x1.2 Bull = 72). Deleting it too gains 0.008 AUC and re-kills
    # the reference EP — pinned by tests/test_533_separation_flip.py.
    # Evidence: docs/analysis/score_separation_533_2026-08-22.md Results 2+6.
    "conviction_floor": {
        "rules": [
            {"min_gap": 10, "catalyst": "game_changer", "floor": 60},
        ],
        "source": "branches 1-3 deleted, #533 separation change, operator-"
                   "signed 2026-08-22; branch 4 kept (ed3e514e 2026-04-14, "
                   "the dead-zone fix for a real EP — the MRNA guard case); "
                   "the full old chain lives in SCORE_WEIGHTS_LEGACY",
    },

    # Output scale — #533 RESCALE (2026-08-22): PRESENTATION ONLY, applied by
    # `apply_output_scale` as the last step of `_score_ep`. NOT a component:
    # it adds no points and re-weights nothing — a single strictly-increasing
    # affine map on the final score, with the bar (SEPARATION_BAR) expressed
    # through the same function, so the alerting set is unchanged by
    # construction (proof + measured distributions: apply_output_scale
    # docstring; identical-alert-set test: test_533_rescale_invariant.py).
    # mult=1.25 is exactly 5/4 (binary-exact — the rounding proof depends on
    # it). offset=0 since the 0-100 switch (operator-signed 2026-11-22,
    # docs/design/ep_score_0_100_scale_2026-11-22.md mapping D): scores run 0
    # to 97.5 (81.2 outside Bull) and the bar reads 50. It was 15 from
    # 2026-08-22 (bar 65) — that dict lives on as OUTPUT_SCALE_V2 below.
    # ⚠ Headroom is 2.5 points: a new rubric component can push the Bull top
    # past 100 — tests/test_ep_score_0_100_invariant.py (range guard) fails the
    # build and forces a decision; there is deliberately NO cap (#42).
    "output_scale": {
        "mult": 1.25,
        "offset": 0,
        "source": "0-100 scale, operator-signed 2026-11-22 (mapping D: the +15 "
                   "dropped) — presentation transform, alerting set proven "
                   "identical (tests/test_ep_score_0_100_invariant.py; the "
                   "2026-08-22 scale's proof: test_533_rescale_invariant.py); "
                   "legacy side is None (old raw scale, byte-identical revert)",
    },
}


# ─── #533 SEPARATION — the revert side + the only switch points (2026-08-22) ───
#
# SCORE_WEIGHTS_LEGACY is the flag-OFF side: byte-identical to the pre-change
# rubric (pinned by the stage-2 boundary-sweep baseline —
# tests/test_ep_score_stage2_refactor.py re-asserts all 69 captured cases
# against it). Only the two components the operator-signed separation change
# touched differ; every other component is the SAME dict object as the live
# table (read-only at runtime — sharing keeps the two sides from drifting on
# components the change never ruled on).

SCORE_WEIGHTS_LEGACY = {
    **SCORE_WEIGHTS,
    # The revert side reproduces the TRUE pre-2026-08-22 behaviour, so it keeps the +5 low-float
    # bonus the live table dropped on 2026-11-22 (tests/test_ep_score_stage2_refactor.py).
    "float": {**SCORE_WEIGHTS["float"], "points": 5,
              "source": "pre-2026-11-22 +5 under 50M — the ep_score_separation revert side"},
    # Pre-2026-08-22 gap ladder: paid gap size 25/20/15/10 at 20/15/10/8%
    # (tier cuts from commit 77179405, 2026-03-20).
    "gap": {
        "tiers": [
            (20, 25),
            (15, 20),
            (10, 15),
            (8, 10),
        ],
        "default": 0,
        "source": "pre-#533 ladder (77179405, 2026-03-20) — the "
                   "ep_score_separation revert side",
    },
    # Pre-2026-08-22 floor chain: all four rules, first match wins (order is
    # precedence). Rules 1-3: 77179405 + 63eda07a (2026-03-20). Rule 4:
    # ed3e514e (2026-04-14, the BE dead-zone fix).
    "conviction_floor": {
        "rules": [
            {"min_gap": 15, "catalyst": "game_changer", "floor": 80},
            {"min_gap": 20, "catalyst": "strong", "floor": 80},
            {"min_gap": 15, "catalyst": "strong", "floor": 70},
            {"min_gap": 10, "catalyst": "game_changer", "floor": 60},
        ],
        "source": "pre-#533 chain (77179405 + 63eda07a 2026-03-20; ed3e514e "
                   "2026-04-14) — the ep_score_separation revert side",
    },
    # No output transform on the revert side — flag OFF must present the OLD
    # RAW SCALE byte-identically (the 69-case stage-2 baseline pins it).
    # Explicit None: without this override the {**SCORE_WEIGHTS} spread would
    # silently inherit the live side's transform.
    "output_scale": None,
}

# The uniform HIGH bar that ships WITH the flat ladder + trimmed floor — the
# three parts are ONE change and revert together on the one flag. The bar is
# RAW 40, picked because it is the ONLY setting that holds today's alert
# volume (1.78 modeled HIGH/day vs 1.81 today; about one FEWER alert a month)
# while making all 18 floor-alive real EPs reachable at a top catalyst grade
# (45 cuts alerts ~55%, 50 cuts ~77%: the priced table,
# docs/analysis/score_separation_533_2026-08-22.md Result 5). Since the #533
# RESCALE (2026-08-22) the bar is EXPRESSED on the presented scale — 65 is
# exactly the raw 40 mapped through the live table's output_scale
# (1.25 x 40 + 15); the raw policy did NOT move, only its numeric expression
# (the constant below and the raw anchor are cross-pinned by
# tests/test_533_rescale_invariant.py). If the operator wants fewer alerts
# the raw 45/50 rows present as 71.25/77.5 — set the bar via
# SEPARATION_BAR_RAW and this derives. While the flag is ON this replaces the
# per-regime 65/70/75/80 (regime.py — untouched, the revert side; the
# numeric coincidence with Bull's 65 is just that — different scales).
# 2026-11-22 (0-100 scale): the SAME raw 40 now presents as 50 (1.25 x 40, the
# +15 dropped). Not a new bar — the internal policy did not move.
SEPARATION_BAR_RAW = 40
SEPARATION_BAR = 50  # int (mi_ep_score_shadow.sep_bar is INT); derivation pinned:
assert SEPARATION_BAR == apply_output_scale(
    float(SEPARATION_BAR_RAW), SCORE_WEIGHTS["output_scale"]
), "SEPARATION_BAR must be exactly the raw bar through the live output_scale"


# ─── SCORE SCALE VERSIONS — which scale a STORED score is on (2026-11-22) ───
#
# Design + his ruling: docs/design/ep_score_0_100_scale_2026-11-22.md (§4, §10).
# A stored `ep_score` is one of four kinds. Stored numbers are NEVER rewritten;
# every table with a bare score carries `ep_score_scale` and readers convert
# through `score_on_current_scale` below.
#
#   1   legacy rubric, old raw numbers, per-regime bars (before 2026-08-22, and
#       any later tick the separation switch was OFF). A DIFFERENT RUBRIC, not a
#       different scale: never converted, rendered as "old scale".
#   10  ("1b") separation rubric written BEFORE the +15 rescale: the internal
#       score, stamped bar 40. Only scan-log / score-shadow rows.
#   2   1.25 x internal + 15, bar 65 (2026-08-22 up to the switch).
#   3   1.25 x internal, bar 50 (from the switch): 0 to 97.5.
SCALE_V1 = 1
SCALE_V1B = 10
SCALE_V2 = 2
SCALE_V3 = 3

OUTPUT_SCALE_V2 = {"mult": 1.25, "offset": 15}
OUTPUT_SCALE_V3 = {"mult": 1.25, "offset": 0}
SEPARATION_BAR_V2 = 65
SEPARATION_BAR_V3 = 50
# version -> the transform that produced it from the internal score (None = the
# number IS the internal score). Version 1 is absent on purpose (no transform
# exists between the two rubrics).
OUTPUT_SCALE_BY_VERSION = {
    SCALE_V1B: None,
    SCALE_V2: OUTPUT_SCALE_V2,
    SCALE_V3: OUTPUT_SCALE_V3,
}
# bar stamp -> version, for the tables that stamp a bar instead of a tag
# (mi_ep_scan_log.ep_bar + score_side, mi_ep_score_shadow.sep_bar).
_SEPARATION_BAR_TO_VERSION = {
    SEPARATION_BAR_RAW: SCALE_V1B,
    SEPARATION_BAR_V2: SCALE_V2,
    SEPARATION_BAR_V3: SCALE_V3,
}

SEPARATION_BAR_BY_VERSION = {v: b for b, v in _SEPARATION_BAR_TO_VERSION.items()}

# THE ONE WRITER CONSTANT. Every INSERT of a fresh score stamps this (through
# `scale_version_for_side`, so a separation-OFF tick stamps 1); a score COPIED
# from an earlier row carries that row's tag instead (design C4). Rollback =
# set this to SCALE_V2 together with the offset and the bar (design §6); the
# asserts below keep the three from drifting.
CURRENT_SCALE_VERSION = SCALE_V3
assert OUTPUT_SCALE_BY_VERSION[CURRENT_SCALE_VERSION] == {
    k: SCORE_WEIGHTS["output_scale"][k] for k in ("mult", "offset")
}, "CURRENT_SCALE_VERSION must name the live output_scale"
assert _SEPARATION_BAR_TO_VERSION[SEPARATION_BAR] == CURRENT_SCALE_VERSION, (
    "SEPARATION_BAR must be the bar of CURRENT_SCALE_VERSION")

# Dated switches for rows with NO stamp (tag NULL). ONE place:
# rule_eras.SCORE_SCALE_SWITCHES (its own table — neither an admission nor an
# exit era). The tag back-fill in db.py and `scale_version_for_date` read it
# through the names below. ⚠ The switch date is the PLANNED deploy day (Sat
# 2026-11-28); if the deploy slips, change rule_eras.SCORE_SCALE_0_100_FROM.
from agents.market_intelligence.rule_eras import (  # noqa: E402
    SCORE_SCALE_0_100_FROM as SCALE_V3_SWITCH_DATE,
    SEP_SCORE_DATE as SCALE_V2_START_DATE,
    score_scale_as_of as _score_scale_as_of,
)


def scale_version_for_side(separation_enabled: bool) -> int:
    """The tag a FRESH score gets this tick: the current scale on the
    separation side, 1 on the legacy (revert) side — a separation-OFF tick
    writes old-rubric numbers and must never be marked as the current scale."""
    return CURRENT_SCALE_VERSION if separation_enabled else SCALE_V1


def scale_version_from_stamp(ep_bar, score_side=None) -> int | None:
    """Version from a row's own bar stamp (+ side). `score_side` 'legacy' is
    ALWAYS version 1 — bar 65 alone is ambiguous (the version-2 bar AND the
    legacy Bull bar). None when the stamp cannot say (no bar, or bar 65 with
    no side recorded)."""
    if score_side == "legacy":
        return SCALE_V1
    if ep_bar is None:
        return None
    try:
        bar = float(ep_bar)
    except (TypeError, ValueError):
        return None
    ver = _SEPARATION_BAR_TO_VERSION.get(int(bar)) if bar == int(bar) else None
    if score_side == "separation":
        return ver
    # No side recorded: 40 and 50 are unambiguous (no legacy regime bar is 40
    # or 50); 70/75/80 are legacy-only; 65 cannot be told apart.
    if ver in (SCALE_V1B, SCALE_V3):
        return ver
    if bar in (70.0, 75.0, 80.0):
        return SCALE_V1
    return None


def scale_version_for_date(row_date) -> int | None:
    """Fallback for an UNSTAMPED row: resolve by date. A date cannot split
    2026-08-22 itself or a separation-OFF day — rows with a stamp must use it."""
    if row_date is None:
        return None
    if isinstance(row_date, _dt.datetime):
        row_date = row_date.date()
    if isinstance(row_date, str):
        try:
            row_date = _dt.date.fromisoformat(row_date[:10])
        except ValueError:
            return None
    return _score_scale_as_of(row_date)


def resolve_scale_version(tag=None, row_date=None, ep_bar=None, score_side=None) -> int | None:
    """Which scale a stored row's score is on: its tag, else its bar stamp,
    else its date. NULL tag means "not stamped: resolve by date", never
    "current"."""
    if tag is not None:
        try:
            return int(tag)
        except (TypeError, ValueError):
            pass
    ver = scale_version_from_stamp(ep_bar, score_side)
    if ver is not None:
        return ver
    return scale_version_for_date(row_date)


def row_scale_version(row, date_key: str | None = None) -> int | None:
    """`resolve_scale_version` for a dict-like stored row: reads the row's
    `ep_score_scale`, then `ep_bar` / `score_side`, then its date (`date_key`,
    else alert_date / scan_date / entry_date / trade_date)."""
    if row is None:
        return None
    get = row.get if hasattr(row, "get") else (lambda k, d=None: row[k] if k in row.keys() else d)
    row_date = None
    for key in ((date_key,) if date_key else ()) + (
            "alert_date", "scan_date", "entry_date", "trade_date"):
        if get(key) is not None:
            row_date = get(key)
            break
    return resolve_scale_version(
        get("ep_score_scale"), row_date, get("ep_bar"), get("score_side"))


def scale_tag_of_copy(row, row_date=None, key: str = "ep_score") -> int | None:
    """The tag for a score COPIED from an earlier row (design C4 / test 16): the
    SOURCE row's own scale — its tag, else its bar stamp, else ITS date — and
    never `CURRENT_SCALE_VERSION`. A pre-switch score copied days later
    (delayed entry, counterfactuals, re-entries, missed outcomes) must keep its
    own scale. None when there is no score to tag."""
    if row is None:
        return None
    get = row.get if hasattr(row, "get") else (lambda k, d=None: row[k] if k in row.keys() else d)
    if get(key) is None:
        return None
    ver = row_scale_version(row)
    if ver is None and row_date is not None:
        ver = scale_version_for_date(row_date)
    return ver


def _internal_score(score: float, scale_version) -> float | None:
    """Undo a version's transform -> the internal score (raw x multiplier).
    None for version 1 / unknown (no transform exists)."""
    if scale_version not in OUTPUT_SCALE_BY_VERSION:
        return None
    sc = OUTPUT_SCALE_BY_VERSION[scale_version]
    if sc is None:
        return float(score)
    return (float(score) - sc["offset"]) / sc["mult"]


def _score_on_version(score, scale_version, target_version) -> tuple[float | None, bool]:
    if score is None:
        return None, False
    if scale_version == target_version:
        return float(score), True
    internal = _internal_score(score, scale_version)
    if internal is None:
        return float(score), False
    if internal < 0:
        # Below the scale's own floor: no real score on the 1.25x+15 scale is under 15
        # (internal 0). A stored 0 there is a PLACEHOLDER ("not EP-scored": the entry
        # pipeline writes 0 when an alert carries no score) — pass it through as written
        # rather than print "score -15".
        return float(score), True
    return apply_output_scale(round(internal, 6), OUTPUT_SCALE_BY_VERSION[target_version]), True


def score_on_current_scale(score, scale_version) -> tuple[float | None, bool]:
    """THE convert-on-read helper: a stored score -> today's scale.

    Returns (value, converted_ok). Current-version rows pass through; version 2
    is exactly -15 and version 1b exactly x1.25 while the current scale is 3.
    Version 1 (old rubric) and unknown versions come back UNCONVERTED with
    converted_ok=False — renders say "old scale". No clamp: a converted
    historical score can read above 100 (the pre-11-22 float points, and the
    08-22..08-27 x1.2 agreement boost: up to 141 old = 126 new) — that is
    correct history. Any multiplier is accepted; none is assumed.
    """
    return _score_on_version(score, scale_version, CURRENT_SCALE_VERSION)


def score_on_model_scale(score, scale_version) -> float | None:
    """The number a MODEL PROMPT prints (design C1 / §9.3): always the
    version-2 number (1.25 x internal + 15), whatever scale the row is stored
    on, so the theme-grouping (Lane-2) and management-judge prompts read the
    same numbers they read before 2026-11-28. Showing a model the new numbers
    is a grading-input change: his sign-off + the ADR 0030 judge-eval gate.
    Version-1 rows pass through unchanged (as they always did)."""
    value, _ok = _score_on_version(score, scale_version, SCALE_V2)
    return value


def row_score_current(row, date_key: str | None = None, key: str = "ep_score"
                      ) -> tuple[float | None, bool]:
    """`score_on_current_scale` for a dict-like stored row."""
    get = row.get if hasattr(row, "get") else (lambda k, d=None: row[k] if k in row.keys() else d)
    return score_on_current_scale(get(key), row_scale_version(row, date_key))


def _row_get(row):
    return row.get if hasattr(row, "get") else (lambda k, d=None: row[k] if k in row.keys() else d)


def shown_score(row, key: str = "ep_score", row_date=None) -> float | None:
    """A STORED row's score on today's scale, for a render or a cross-day sort.
    The row's own scale decides (its tag, bar stamp, or date; `row_date` when the
    row carries none). A version-1 (old rubric) or unresolvable row comes back
    as written — pair with `old_scale_mark` wherever the number is printed."""
    if row is None:
        return None
    score = _row_get(row)(key)
    if score is None:
        return None
    ver = row_scale_version(row)
    if ver is None and row_date is not None:
        ver = scale_version_for_date(row_date)
    value, _ok = score_on_current_scale(score, ver)
    return value


def old_scale_mark(row, key: str = "ep_score", row_date=None) -> str:
    """" (old scale)" for a row whose score is on the pre-2026-08-22 rubric
    (version 1: shown as written, never converted); "" otherwise."""
    if row is None or _row_get(row)(key) is None:
        return ""
    ver = row_scale_version(row)
    if ver is None and row_date is not None:
        ver = scale_version_for_date(row_date)
    return " (old scale)" if ver == SCALE_V1 else ""


def attach_shown_score(row: dict, key: str = "ep_score") -> dict:
    """For rows handed to a renderer that CANNOT import this module (the
    orchestrator's channels/telegram.py): adds `ep_score_shown` (today's scale),
    `ep_score_mark` ("" or " (old scale)") and `ep_grade` (the letter, or None)
    beside the untouched stored score. Mutates and returns `row`."""
    row["ep_score_shown"] = shown_score(row, key)
    row["ep_score_mark"] = old_scale_mark(row, key)
    row["ep_grade"] = row_grade(row, key)     # display only (design §11); None = no grade
    return row


# ─── The EP letter grade for a STORED row (design §11; the letter itself: shared.ep_scale) ───
# ⚠ DISPLAY + REVIEW FIELD ONLY — never read by a decision (tests/test_ep_grade.py). Derived
# on read: convert the stored score by its own scale tag, THEN grade. No grade (None / "")
# for: no score · the old rubric (version 1 — a different rubric, never converted) · a row
# whose scale cannot be resolved · the entry pipeline's "not EP-scored" placeholder 0.
from shared.ep_scale import (  # noqa: E402
    ep_grade as _ep_grade, ep_grade_mark as _ep_grade_mark, fmt_graded_score as _fmt_graded,
    EP_GRADE_FLOORS as _EP_GRADE_FLOORS, EP_GRADE_BELOW as _EP_GRADE_BELOW,
)


def _graded_value(row, key: str = "ep_score", row_date=None) -> tuple[float | None, str | None]:
    """(score on today's scale, its letter) for a stored row — (value, None) when ungraded."""
    if row is None:
        return None, None
    score = _row_get(row)(key)
    if score is None:
        return None, None
    ver = row_scale_version(row)
    if ver is None and row_date is not None:
        ver = scale_version_for_date(row_date)
    value, ok = score_on_current_scale(score, ver)
    if not ok or not float(score):
        return value, None
    return value, _ep_grade(value)


def row_grade(row, key: str = "ep_score", row_date=None) -> str | None:
    """A stored row's EP letter grade (A/B/C/D), or None when it has none (see above)."""
    return _graded_value(row, key, row_date)[1]


def grade_mark(row, key: str = "ep_score", row_date=None) -> str:
    """" · EP grade A" for a render, "" when the row has no grade."""
    return _ep_grade_mark(row_grade(row, key, row_date))


def shown_score_text(row, key: str = "ep_score", row_date=None, spec: str = ".0f") -> str:
    """The NUMBER a render prints for a stored row's score, on today's scale ("?" for none).
    A graded row keeps one decimal where rounding would carry it across a grade floor
    (74.9 never prints as "75" beside a B); an ungraded row prints exactly as `spec` says."""
    value, grade = _graded_value(row, key, row_date)
    if value is None:
        return "?"
    return _fmt_graded(value, spec) if grade else format(float(value), spec)


def score_with_marks(row, key: str = "ep_score", row_date=None, spec: str = ".0f") -> str:
    """Number + " (old scale)" + " · EP grade X" — the whole score text of a render line."""
    return (shown_score_text(row, key, row_date, spec) + old_scale_mark(row, key, row_date)
            + grade_mark(row, key, row_date))


def ep_grade_sql(shown_expr: str, version_expr: str, stored_col: str) -> str:
    """SQL twin of `row_grade`: `shown_expr` is the score already on today's scale
    (`score_on_current_scale_sql`), `version_expr` the row's scale version, `stored_col` the
    stored score. NULL for no score, the placeholder 0, the old rubric and an unknown
    version — the same rows the Python helper leaves ungraded."""
    convertible = ", ".join(str(v) for v in sorted(OUTPUT_SCALE_BY_VERSION))
    whens = " ".join(f"WHEN ({shown_expr}) >= {floor} THEN '{letter}'"
                     for letter, floor in _EP_GRADE_FLOORS)
    return (f"(CASE WHEN ({stored_col}) IS NULL OR ({stored_col}) = 0 THEN NULL "
            f"WHEN {version_expr} IN ({convertible}) THEN "
            f"(CASE {whens} ELSE '{_EP_GRADE_BELOW}' END) ELSE NULL END)")


def model_prompt_score(row, key: str = "ep_score"):
    """The score a MODEL PROMPT prints for a stored row (design C1 / §9.3): the
    version-2 number. A row already on that scale — or on the old rubric, or
    with no resolvable scale — is returned EXACTLY as stored (same object, so
    the prompt text is byte-identical to before 2026-11-28); a current-scale
    row is mapped back (+15). See `score_on_model_scale`."""
    if row is None:
        return None
    score = _row_get(row)(key)
    if score is None:
        return None
    ver = row_scale_version(row)
    if ver in (None, SCALE_V1, SCALE_V2):
        return score
    if float(score) == 0.0:
        # the entry pipeline's "no score" PLACEHOLDER (it writes 0 when an alert carries no
        # score): the model read "0" before the switch, so it reads "0" after — never the
        # "15.0" the +15 would make of it (the same rule as `_score_on_version` the other way)
        return score
    return score_on_model_scale(score, ver)


def fmt_stored_score(score, scale_version, spec: str = ".0f") -> str:
    """Render a STORED score on today's scale; a version-1 (old rubric) row is
    shown as written with an "old scale" mark, never passed off as current."""
    if score is None:
        return "?"
    value, ok = score_on_current_scale(score, scale_version)
    text = format(value, spec)
    return text if ok else f"{text} (old scale)"


def fmt_sub_bar_score(score: float) -> str:
    """A score printed NEXT TO the bar it missed (design C3). `:.0f` rounds a
    reachable 49.5 up to "50" and the line would read "score 50 < bar 50"; this
    keeps one decimal unless the score is a whole number."""
    value = round(float(score), 1)
    return f"{value:.0f}" if value == int(value) else f"{value:.1f}"


# SQL twins of the helpers above, for sorts / copies done in the database.
# Kept beside the Python so a version added to one is added to the other
# (tests/test_ep_score_0_100_invariant.py pins both to the same answers).
def scale_version_sql(tag_col: str | None, date_col: str | None,
                      bar_col: str | None = None, side_col: str | None = None) -> str:
    """SQL expression -> the row's scale version (tag, else bar stamp, else date)."""
    parts = []
    if tag_col:
        parts.append(f"WHEN {tag_col} IS NOT NULL THEN {tag_col}")
    if side_col:
        parts.append(f"WHEN {side_col} = 'legacy' THEN {SCALE_V1}")
    if bar_col:
        if side_col:
            parts.append(
                f"WHEN {side_col} = 'separation' AND {bar_col} = {SEPARATION_BAR_V2} "
                f"THEN {SCALE_V2}")
        parts.append(f"WHEN {bar_col} = {SEPARATION_BAR_RAW} THEN {SCALE_V1B}")
        parts.append(f"WHEN {bar_col} = {SEPARATION_BAR_V3} THEN {SCALE_V3}")
        parts.append(f"WHEN {bar_col} IN (70, 75, 80) THEN {SCALE_V1}")
    if date_col:
        parts.append(f"WHEN {date_col} < DATE '{SCALE_V2_START_DATE.isoformat()}' THEN {SCALE_V1}")
        parts.append(f"WHEN {date_col} < DATE '{SCALE_V3_SWITCH_DATE.isoformat()}' THEN {SCALE_V2}")
        parts.append(f"WHEN {date_col} IS NOT NULL THEN {SCALE_V3}")
    return "(CASE " + " ".join(parts) + " END)::SMALLINT"


def score_on_current_scale_sql(score_col: str, version_expr: str) -> str:
    """SQL expression -> the score on today's scale (version 1 / unknown rows
    unchanged, exactly like the Python helper). For ORDER BY across days."""
    whens = []
    cur = OUTPUT_SCALE_BY_VERSION[CURRENT_SCALE_VERSION]
    for ver, sc in OUTPUT_SCALE_BY_VERSION.items():
        if ver == CURRENT_SCALE_VERSION:
            continue
        mult, off = (sc["mult"], sc["offset"]) if sc else (1.0, 0.0)
        # float8 ROUND rounds a tie to EVEN, like Python's round() in apply_output_scale
        # (numeric ROUND rounds a tie away from zero: 81.25 -> 81.3 where Python says 81.2)
        # a number under the scale's own floor is a placeholder, not a score: as written
        # (the same rule as _score_on_version — a stored 0 must not read -15)
        whens.append(
            f"WHEN {ver} THEN (CASE WHEN ({score_col}) < {off} THEN ({score_col}) ELSE "
            f"ROUND((((({score_col}) - {off}) / {mult} * {cur['mult']} "
            f"+ {cur['offset']}) * 10)::float8) / 10 END)")
    return f"(CASE {version_expr} {' '.join(whens)} ELSE ({score_col}) END)"


# The MODERATE cutline, per side (#533 rescale, 2026-08-22). Legacy (flag
# OFF): the historical score>=50 briefing band under the per-regime bars —
# byte-identical revert. Separation (flag ON): None — NO MODERATE band. The
# old 50 was left over from the old scale and sat ABOVE the bar (40), so the
# band was already EMPTY every day; None states that honestly instead of
# keeping a dead number ("it goes" rather than presenting as 77.5 — behaviour
# is identical either way, proven in test_533_rescale_invariant.py).
# ⚠ Re-arming a MODERATE band on the presented scale (e.g. [50, 65)) is NOT a
# presentation change: it would create a new briefing population AND re-arm
# the earnings-day MODERATE->HIGH override on names that today skip silently
# (~2.3/day on the #533 corpus) — a detection-criteria change, operator-only.
LEGACY_MODERATE_CUTLINE = 50


# ─── Near-miss band (visibility only) — design §5 group 2 + critic C2 ────────
# The briefing's "close but missed" block: sub-bar scan rows scoring from
# INTERNAL 28 up to the bar (internal 40). Anchored on the internal score so
# the band cannot vanish or move when the presentation scale does: it was
# typed as [LEGACY_MODERATE_CUTLINE 50, SEPARATION_BAR 65) on the 1.25x+15
# scale, i.e. T(28)..T(40), and reads [35, 50) once the +15 is dropped.
# ⚠ SEPARATION SIDE ONLY. With the switch OFF the band is EMPTY: a legacy
# sub-bar score in the old band is already a MODERATE alert, and a numeric
# [35, 50) band would list legacy skip rows the revert briefing never showed
# (C2 — the revert side stays byte-identical on screen).
NEAR_MISS_LO_RAW = 28
NEAR_MISS_LO = apply_output_scale(float(NEAR_MISS_LO_RAW), SCORE_WEIGHTS["output_scale"])
NEAR_MISS_LO = int(NEAR_MISS_LO) if NEAR_MISS_LO == int(NEAR_MISS_LO) else NEAR_MISS_LO


def near_miss_band(separation_enabled: bool) -> tuple[float, float] | None:
    """[lo, hi) of the near-miss band on today's scale, or None when no band
    exists (separation OFF)."""
    return (NEAR_MISS_LO, SEPARATION_BAR) if separation_enabled else None


def in_near_miss_band(row, separation_enabled: bool = True) -> bool:
    """Is a stored scan-log skip row inside the near-miss band? The row's score
    is read on TODAY'S scale by its own stamp (bar / side / tag / date), so
    old-scale and new-scale rows land in the same band. A legacy-side row
    (version 1) is never in it; a row carrying no stamp at all is taken as
    written today."""
    band = near_miss_band(separation_enabled)
    get = _row_get(row)
    if band is None or get("score_tier") is not None or get("ep_score") is None:
        return False
    ver = row_scale_version(row)
    if ver is None:
        ver = CURRENT_SCALE_VERSION
    value, ok = score_on_current_scale(get("ep_score"), ver)
    return bool(ok and band[0] <= value < band[1])


# The Lane-2 theme-grouping population cut (theme_engine `_format_ep_for_lane2`
# and its v2 twin): alerts "at or above the acting bar or the legacy MODERATE
# cutline". Every stored alert already sits at or above its own bar (65 on the
# 1.25x+15 scale, 50 since, legacy MODERATE >= 50), so this named floor keeps
# the SAME population on a mixed-scale window (design §5, test 9). Named so no
# bare score literal lives in the theme engine (the literal gate, test 13).
LANE2_MIN_EP_SCORE = float(min(SEPARATION_BAR_V3, LEGACY_MODERATE_CUTLINE))


def resolve_score_weights(separation_enabled: bool) -> dict:
    """Which weight table ACTS this scan tick: the separation table (flag ON)
    or the legacy pre-2026-08-22 revert side. The ONLY weight switch point."""
    return SCORE_WEIGHTS if separation_enabled else SCORE_WEIGHTS_LEGACY


def resolve_ep_bar(separation_enabled: bool, regime_ep_threshold: int) -> float | int:
    """Which HIGH bar ACTS this scan tick: the uniform SEPARATION_BAR (flag
    ON, presented scale) or the per-regime bar from the regime row (flag OFF:
    65/70/75/80 on the old raw scale). The ONLY bar switch point. Each bar is
    on the same scale as the scores the matching weight table produces."""
    return SEPARATION_BAR if separation_enabled else regime_ep_threshold


async def read_separation_toggle() -> bool:
    """The `ep_score_separation` toggle exactly as `run_ep_scan` reads it
    (runtime toggle / `EP_SCORE_SEPARATION_ENABLED`, default ON; a read error
    fails open to ON, the shipped default). For DISPLAY surfaces — the scan
    keeps its own read. Lazy db import: this module stays pure at import time."""
    try:
        from agents.market_intelligence.db import get_runtime_toggle
        return await get_runtime_toggle(
            "ep_score_separation", "EP_SCORE_SEPARATION_ENABLED", default=True)
    except Exception as e:  # loud-ok: display-only; same fail-open-to-ON as ep_detector's scan read
        logger.warning(f"ep_score_separation toggle read failed — display assumes separation ON: {e}")
        return True


async def acting_ep_bar(regime_ep_threshold) -> tuple[float | int, bool]:
    """(bar, separation_on): the HIGH bar that ACTS right now — for DISPLAY surfaces.

    Same toggle as the scanner (`read_separation_toggle`), resolved through
    `resolve_ep_bar`, so a surface can never print a bar the scanner is not
    using. The stored regime row's `ep_threshold` is the LEGACY-side bar: it
    acts only while the toggle is OFF (2026-10-06: the operator saw "Choppy,
    EP bar 75" while a score-65 EP traded — the bar that acted was 65).
    Display only: nothing here gates, scores or sizes.
    """
    separation_on = await read_separation_toggle()
    return resolve_ep_bar(separation_on, regime_ep_threshold), separation_on


async def annotate_acting_bar(regime: dict) -> dict:
    """Copy of a stored regime row carrying `acting_ep_bar` + `separation_on`.

    The sync formatters (briefing / delta brief / HUD) read these two keys; a
    bare regime dict with neither key renders the legacy per-regime bar, which
    is exactly the toggle-OFF side. Never mutates `regime` (it is a DB row)."""
    bar, separation_on = await acting_ep_bar((regime or {}).get("ep_threshold", 70))
    return {**(regime or {}), "acting_ep_bar": bar, "separation_on": separation_on}


def acting_bar_of(regime: dict) -> tuple[float | int | None, bool]:
    """(bar, separation_on) for a SYNC formatter, from a row `annotate_acting_bar`
    stamped. A bare row (no stamp — tests, a caller that never annotated) reads as
    the legacy per-regime bar, i.e. the toggle-OFF rendering."""
    regime = regime or {}
    if regime.get("separation_on"):
        return regime.get("acting_ep_bar", SEPARATION_BAR), True
    return regime.get("ep_threshold", 70), False


def resolve_moderate_cutline(separation_enabled: bool) -> int | None:
    """Which MODERATE cutline ACTS this scan tick: None while separation is ON
    (no MODERATE band — the legacy 50 was dead letter below-the-bar anyway) or
    the historical 50 on the revert side. The ONLY cutline switch point."""
    return None if separation_enabled else LEGACY_MODERATE_CUTLINE


# ═══ SHORTLIST PRE-SCORE — who is worth paying to GRADE (2026-08-22, operator-directed) ═══
#
# WHY: `run_ep_scan` grades only the top `SHORTLIST_SIZE` candidates each tick (the
# LLM/FMP budget), and until 2026-08-22 that shortlist was ordered by GAP SIZE — the
# exact measure the same-day separation change deleted from the score for running
# BACKWARDS on real EPs (AUC 0.34). Operator, on finding gap still deciding who gets
# looked at: "how are we still using it after all this work… that's like saying this
# is completely wrong for weeks and fixing it for weeks and then say we still use it."
# The pre-score replaces gap as the shortlist sort key (`ep_shortlist_prescore`
# runtime toggle in run_ep_scan, default ON — OFF restores gap ordering exactly).
#
# HONEST SCOPE (Stage 0, docs/analysis/shortlist_survival_stage0_2026-08-22.md):
# re-ranking recovers AT MOST ONE of the 16 cap-attributed real EPs to a possible
# entry (SNOW 05-07, conditional on an ungraded catalyst) — the wall behind the cap
# is the score bar, not the cap. The justification is COHERENCE (a measure proven
# backwards must not decide who is looked at) and FUTURE-PROOFING (#584-class
# admission widening pushes more names into the same slots), NOT retention recovery.
# What it demonstrably improves: the liquidity axis ranks all five of the killed
# set's biggest R-winners (MU/SNDK/BE/ARM/SNOW) inside the top 20, where gap ranked
# them 20th to 100th+.
#
# ONLY THREE TERMS, deliberately. `extension`, `prior_3m`, `adv_trend` and
# `cooldown_proximity` stay OUT: the prior-momentum penalty was DELETED the same day
# for firing on real EPs and junk at identical rates (31% vs 32%), extension's
# unique kills are 15 rows in four months and 91% redundant with ADV/ATR/mcap, and
# the other two are wholly unmeasured. Adding them would re-import noise. A term
# enters this table only with a measured direction against the real-EP set.
# Excluded because they cost money per name: float, market cap, pm_rvol, catalyst.
#
# #694: term 1's volume is LAST NIGHT'S completed 20-day average on every tick (full
# account: `ep_detector._last_night_adv_map`). Names with NO record at all (new
# listings, thin names) still tie at 32.5 (65 in a theme); `shortlist_sort_key` orders
# THOSE by pre-market dollar volume.

SHORTLIST_WEIGHTS = {
    # component:   (max_points, weight)
    "liquidity":   (15, 3),   # 45 of 65 — deliberately dominant; ex-ante 20d ADV$ AUC 0.72
    "gap":         (10, 1),   # 10 of 65 — FLAT: presence, not magnitude (gap size AUC 0.34)
    "theme_bonus": (10, 1),   # 10 of 65 — mirrors the live score's R4 in-theme bonus
}
# Max points mirror the live score's values so the two tables stay legible side by
# side; the WEIGHTS are what encode the measured separation. A defensible starting
# point, NOT a fitted one — the Stage-5 sweep harness exists to tune them.
SHORTLIST_MAX_COMPOSITE = sum(mx * w for mx, w in SHORTLIST_WEIGHTS.values())
assert SHORTLIST_MAX_COMPOSITE == 65, "the shortlist table's documented scale"

# The ADV$ ladder for the liquidity axis. Values mirror the live score's
# SCORE_WEIGHTS["liquidity"]["adv_tiers"] as of 2026-08-22 (AUC 0.72 evidence:
# docs/analysis/score_redesign_proposal_533_2026-08-22.md) — deliberately its OWN
# constant, NOT a reference to that dict, so a future sweep can tune the shortlist
# without silently moving the score, and vice versa.
SHORTLIST_LIQUIDITY_TIERS: list[tuple[float, int]] = [
    (500_000_000, 15),
    (250_000_000, 12),
    (100_000_000, 10),
    (50_000_000, 7),
]

# How many candidates get GRADED each tick (the LLM/FMP budget) — the shortlist
# cap `run_ep_scan` applies after the sort. Cohort-shaping: registered in
# scripts/gate_provenance_registry.py (the MIN_PREV_CLOSE / EP_COOLDOWN_DAYS /
# MAX_EXTENSION_PCT class). Named 2026-08-22, replacing three bare `20` literals.
SHORTLIST_SIZE = 20


def shortlist_prescore(
    *,
    adv_dollar: "float | None",
    gap_pct: "float | None",
    in_active_theme: bool,
) -> dict:
    """The cheap pre-grading composite for ONE candidate — free inputs only.

    Missing-input handling reuses `catalyst_rubric.composite_with_scaling`'s
    shape (weighted sum of the AVAILABLE axes, rescaled to the full
    MAX_COMPOSITE by the available maximum): an unknown input must never
    silently sink a candidate (P1 — a false exclusion is invisible), the same
    contract as the score's liquidity fallback and `_check_adv_dollar_volume`.

    - `adv_dollar` = 20-day ADV shares × prev_close, or None when no REAL ADV
      exists at sort time (`adv_source == "pending"` — the prevDay.v placeholder
      must NOT be scored as liquidity evidence). Since #694 "real" includes LAST
      NIGHT'S completed `mi_stock_scores.adv_20` (`adv_source='rs_prev_complete'`,
      see `ep_detector._last_night_adv_map`). None → the liquidity axis is missing
      and the composite rescales from gap + theme.
    - `gap_pct` — FLAT: any qualifying gap earns full points (every candidate at
      the sort has already passed the acting gap floor). Presence, not
      magnitude. None → axis missing (defensive; cannot happen live).
    - `in_active_theme` is always decidable (in the Accelerating/Mainstream set
      or not), so the theme axis is never "missing" — 0 is a real reading.

    Returns {"composite", "raw", "max_available"} — composite on the 0..65
    scale. Pure, no I/O.
    """
    raw: dict[str, "int | None"] = {
        "liquidity": (None if adv_dollar is None
                      else tier_points(adv_dollar, SHORTLIST_LIQUIDITY_TIERS)),
        "gap": None if gap_pct is None else SHORTLIST_WEIGHTS["gap"][0],
        "theme_bonus": SHORTLIST_WEIGHTS["theme_bonus"][0] if in_active_theme else 0,
    }
    available = [k for k, v in raw.items() if v is not None]
    if not available:
        return {"composite": 0.0, "raw": raw, "max_available": 0}
    weighted = sum(raw[k] * SHORTLIST_WEIGHTS[k][1] for k in available)
    max_available = sum(
        SHORTLIST_WEIGHTS[k][0] * SHORTLIST_WEIGHTS[k][1] for k in available)
    composite = weighted * SHORTLIST_MAX_COMPOSITE / max(1, max_available)
    return {"composite": round(composite, 2), "raw": raw,
            "max_available": max_available}


def shortlist_sort_key(
    ticker: str, composite: float, adv_dollar: "float | None",
    pm_dollar: "float | None" = None,
) -> tuple:
    """The TOTAL ORDER the shortlist ranks by — composite desc, then the
    TIE-BREAK. Stage 0 measured a 9-way tie at the rank-20 cut on the 04-08
    flood board (the bucketed composite is coarse), so the boundary would be
    an arbitrary lottery without one. Policy, in order:

    1. composite DESC — the three-term pre-score.
    2. continuous ADV$ DESC — the SAME measured axis (AUC 0.72) at full
       resolution, not a new term: within a tie, the more liquid name gets the
       grading slot. Chosen over gap (would re-import the proven-backwards
       key exactly at the margin) and over any unmeasured term. Tick-stable —
       ADV$ is fixed the night before, so the boundary cannot churn between
       ticks. Unknown-ADV names (None → 0 here) lose ties to names whose
       liquidity is verified — within a tie, evidence beats absence.
    3. pre-market dollar volume DESC — ONLY among the names with NO volume
       record (`adv_dollar is None`); a name WITH a record gets 0.0 here, so
       `pm_dollar` can never reorder two known-ADV names (#694, his option 2 on
       2026-10-08). Without it the no-record names all tie at 32.5 (65 in a
       theme) and fall to ticker A→Z. ⚠ `pm_dollar` is `today_volume ×
       current_price` AS THE SORT SEES THEM: the sort runs before the
       real-time volume swap (`_apply_rt_volume`, in the grading loop), so the
       volume is the 15-MINUTE-DELAYED snapshot, not real-time volume. None /
       missing → 0.
    4. ticker ASC — final determinism guarantee: identical inputs produce
       identical ranks. ⚠ No replay reproduces the no-record tie-break exactly
       (the delayed volume the sort used is never stored): SSoT
       docs/setups/magna53_ep.md "Known limitation — delayed pre-market volume".
    """
    return (-composite, -(adv_dollar or 0.0),
            -(pm_dollar or 0.0) if adv_dollar is None else 0.0, ticker)
