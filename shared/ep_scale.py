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
