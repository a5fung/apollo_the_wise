"""The EP alert bar as SHOWN to the operator — the one number the orchestrator's help text needs.

The orchestrator container does not ship `agents/market_intelligence` (docker/Dockerfile.orchestrator),
so `channels/telegram.py` cannot import `ep_rubric.SEPARATION_BAR`. Its help text used to carry
typed numbers instead ("score >= 65 bar", and a stale "EP Score >= 70"), which is how they went
out of date. This module is the mirror it CAN import; `tests/test_ep_score_0_100_invariant.py`
fails the build if it ever differs from `ep_rubric.SEPARATION_BAR`. Change the bar in `ep_rubric`
and this constant in the same commit.
"""
from __future__ import annotations

EP_ALERT_BAR = 50

# ─── THE EP LETTER GRADE (operator "Ok" 2026-11-22, design §11) ──────────────────────────────
# One letter from the SHOWN 0-100 score: A >= 75 · B 60-74.9 · C 50-59.9 · D < 50. C starts at
# the alert bar (50), so D = scanned, not alerted.
#
# ⚠ DISPLAY + REVIEW FIELD ONLY. No alert, entry, slot-rank, safeguard or allocator path may
# read it — tests/test_ep_grade.py derives the decision modules and fails the build on any
# reference. It is DERIVED ON READ from the stored score and its scale tag (never a column of
# its own), so it cannot drift from the score it describes; a re-weight of the rubric
# (CHANGE_PROCESS + sign-off) re-grades nothing stored.
#
# Lives here (not in ep_rubric) because the orchestrator renders it and cannot import the
# rubric. `ep_rubric.row_grade` is the wrapper for a STORED row: convert first, then grade.
EP_GRADE_FLOORS = (("A", 75), ("B", 60), ("C", EP_ALERT_BAR))
EP_GRADE_BELOW = "D"


def ep_grade(shown) -> str | None:
    """The letter for a score ALREADY on the shown 0-100 scale; None for no score.

    Graded on the score to one decimal — the precision every score is stored and shown at —
    so the bands tile with no gap: 74.9 is B, 75.0 is A. A stored score must be converted
    first (`ep_rubric.row_grade`); an old-rubric score has no grade at all."""
    if shown is None:
        return None
    try:
        value = round(float(shown), 1)
    except (TypeError, ValueError):
        return None
    if value != value:      # NaN
        return None
    for letter, floor in EP_GRADE_FLOORS:
        if value >= floor:
            return letter
    return EP_GRADE_BELOW


def fmt_graded_score(shown, spec: str = ".0f") -> str:
    """The number printed BESIDE its grade. `:.0f` alone rounds 74.9 to "75" and the line
    would read "75 · EP grade B" (the published A floor); 49.5 reads "50" beside a D. When
    rounding would carry the number across a grade floor this keeps one decimal instead."""
    value = float(shown)
    text = format(value, spec)
    try:
        crossed = ep_grade(float(text)) != ep_grade(value)
    except ValueError:
        crossed = False
    return f"{round(value, 1):.1f}" if crossed else text


def ep_grade_mark(grade) -> str:
    """" · EP grade A" (or "" for no grade). Named "EP grade": a bare "grade" on these
    surfaces already means the CATALYST grade."""
    return f" · EP grade {grade}" if grade else ""
