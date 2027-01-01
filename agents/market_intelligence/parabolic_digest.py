"""The 17:15 ET parabolic message lists NEW or CHANGED names only (alert noise row 4, 2027-01-01).

A separate module because `parabolic_detector.py` is pinned byte-for-byte by the #314 replay's freeze record
(`scripts/probes/_314_replay_build/ps_common.LIVE_MODULES`, "never edited"; #710's sealed run reads it). This
filters the scan's names, then hands them to the detector's own `send_parabolic_digest`, unchanged.
Messaging only: every scanned name is already stored in `mi_parabolic_candidates`."""
from __future__ import annotations

import json
import logging
from typing import Optional

from agents.market_intelligence.flag_detector import prune_told, read_told, told_after

logger = logging.getLogger(__name__)

_SENT_EVENT = "parabolic_digest_sent"
_PRUNED_EVENT = "parabolic_digest_told_pruned"
# How many names `send_parabolic_digest` prints per section: one it does not print has not been told.
_PRINTED = {"climax": 5, "anticipation": 10, "excluded": 5}


def _ranked(by_stage: dict, section: str) -> list[dict]:
    """The section's rows in the order the message prints them."""
    rows = list(by_stage.get(section) or [])
    return rows if section == "excluded" else sorted(
        rows, key=lambda r: r.get("prior_move_pct") or 0, reverse=True)


async def send_new_parabolic_names(by_stage: dict[str, list[dict]], shadow: Optional[dict] = None) -> None:
    """Send the parabolic message with only the names no DELIVERED message has listed in that section since
    they joined it (anticipation → climax is new). One `parabolic_digest_sent` row per send."""
    from agents.market_intelligence import db, parabolic_detector
    from agents.market_intelligence.briefing import noting_deliveries
    from agents.market_intelligence.collector import et_today
    from shared.telegram_hold import withholding

    told = await read_told(_SENT_EVENT, _PRUNED_EVENT)
    rows = {k: _ranked(by_stage, k) for k in _PRINTED}
    listed = {k: set((told or {}).get(k) or []) for k in _PRINTED}
    new = {k: [r for r in rows[k] if r["ticker"] not in listed[k]] for k in _PRINTED}
    if new["excluded"] and not (new["climax"] or new["anticipation"]):
        # A message with filtered names alone ends "No parabolic-short setups today": only when that is true.
        new["climax"], new["anticipation"] = rows["climax"], rows["anticipation"]

    with noting_deliveries() as deliveries:
        await parabolic_detector.send_parabolic_digest(new, shadow=shadow)

    # `{}` = the scan failed (the job still passes it on, for the shadow line): nothing is known to have left.
    there = {k: [r["ticker"] for r in rows[k]] for k in _PRINTED} if by_stage else (told or {})
    if not deliveries:
        await prune_told(told, there, _PRUNED_EVENT, "parabolic digest")
        return
    withheld = withholding()
    outcome = "sent" if deliveries[-1] and not withheld else "not delivered"
    shown = {k: [r["ticker"] for r in new[k][:n]] for k, n in _PRINTED.items()}
    await db.log_audit_event(
        _SENT_EVENT, f"parabolic digest {et_today()} ({outcome})",
        json.dumps({**shown, "telegram": outcome, "told": told_after(told or {}, there, shown)}))
    if not deliveries[-1]:
        from core.notifications import notify_job_failure
        await notify_job_failure("parabolic_scan", "the parabolic-short message was NOT delivered")
