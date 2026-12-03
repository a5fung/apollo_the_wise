"""2026-12-03 (operator "ship") — the MARKET-MOVING NAMED EVENT rule in the live catalyst grader
prompt, and the guard shipped with it: a signed, price-fixed TARGET keeps its 'mna' grade.

The rule's wording is the V3 text that was replayed (scripts/probes/_mktnews_1203/replay/). The
replay's own output header carries the exact rule-4 anchor and the inserted block, so these tests
read the wording from that DATA file and assert on the prompt the real builder SENDS.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from agents.market_intelligence import audit_events, ep_detector
from agents.market_intelligence.ma_filter import DealAnswer

_REPO = Path(__file__).resolve().parents[1]
_REPLAY_HEADER = json.loads(
    (_REPO / "scripts" / "probes" / "_mktnews_1203" / "replay" / "out_v3.jsonl")
    .open().readline())
RULE4 = _REPLAY_HEADER["rule4_anchor"]
BLOCK = _REPLAY_HEADER["v1_block"]


def _grade(tool_input, *, sink=True, audit=None):
    """Run the REAL `_classify_catalyst_claude` against a stub client that answers `tool_input`.
    Returns (returned tuple, deal sink, request kwargs sent, audit rows written)."""
    calls, audits = [], []

    async def create(**kw):
        calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input=tool_input)],
                               stop_reason="tool_use")

    async def log_audit_event(event_type, summary, detail=""):   # the real positional signature
        audits.append((event_type, summary, detail))
        return True

    deal_sink = {} if sink else None

    async def run():
        out = await ep_detector._classify_catalyst_claude(
            "MFIC", [], {"companyName": "MidCap Financial", "marketCap": 1.2e9},
            grounded_text="8-K text", deal_sink=deal_sink)
        # the guard's audit write is fire-and-forget: let it land before the loop closes
        await asyncio.gather(*list(ep_detector._PENDING_MNA_GUARD_NOTES))
        return out

    with patch.object(ep_detector, "_get_claude",
                      return_value=SimpleNamespace(messages=SimpleNamespace(create=create))), \
         patch.object(ep_detector, "log_audit_event", new=audit or log_audit_event), \
         patch("agents.market_intelligence.spend_tracker.log_anthropic_call_safe",
               new=AsyncMock(return_value=None)):
        out = asyncio.run(run())
    return out, deal_sink, calls, audits


def _answer(quality, role, status, consideration, merit="strong"):
    return {"quality": quality, "deal_role": role, "deal_status": status,
            "deal_consideration": consideration, "deal_counterparty": "Ares Capital",
            "quality_if_no_deal": merit, "analysis": "why"}


# ── the prompt ───────────────────────────────────────────────────────────────────────────────

def test_sent_prompt_carries_the_replayed_block_once_right_after_rule_4():
    _, _, calls, _ = _grade(_answer("routine", "none", "none", "none"))
    prompt = calls[0]["messages"][0]["content"]
    assert BLOCK.startswith("   MARKET-MOVING NAMED EVENT") and len(BLOCK) > 900   # the header is not empty
    assert prompt.count(RULE4) == 1 and prompt.count(BLOCK) == 1
    assert prompt.count(RULE4 + BLOCK + "5. MATERIALITY") == 1
    # nothing else moved: taking the block out leaves rule 4 running straight into rule 5
    assert prompt.replace(BLOCK, "").count(RULE4 + "5. MATERIALITY") == 1


def test_prompt_version_names_the_new_rule():
    assert ep_detector.CATALYST_GRADE_PROMPT_VERSION.startswith("v5-2026-12-03")


# ── the guard ────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("consideration", ["cash", "mixed", "unknown"])
@pytest.mark.parametrize("wrote", ["strong", "game_changer", "routine"])
def test_signed_price_fixed_target_is_returned_as_mna_and_logged(consideration, wrote):
    out, sink, _, audits = _grade(_answer(wrote, "target", "signed", consideration))
    assert out == ("mna", "why")
    assert sink["deal_answer"] == DealAnswer("target", "signed", consideration, "Ares Capital")
    assert sink["quality_if_no_deal"] == "strong"          # the merit grade is left alone
    assert [a[0] for a in audits] == [audit_events.MNA_GRADE_RESTORED_SIGNED_TARGET]
    detail = json.loads(audits[0][2])
    assert (detail["ticker"], detail["from"], detail["to"]) == ("MFIC", wrote, "mna")
    assert detail["consideration"] == consideration


def test_guard_acts_for_a_caller_that_passes_no_sink():
    out, sink, _, audits = _grade(_answer("strong", "target", "signed", "mixed"), sink=False)
    assert out[0] == "mna" and sink is None and len(audits) == 1


@pytest.mark.parametrize("role,status,consideration", [
    ("none", "none", "none"),            # the named-event lift itself (CRWD 12-03)
    ("target", "signed", "stock"),       # all-stock merger: the price floats (his CSR ruling)
    ("target", "proposed", "cash"),      # not signed
    ("target", "speculation", "unknown"),
    ("target", "completed", "cash"),
    ("buyer", "signed", "cash"),         # this company is the acquirer
    ("shell", "signed", "stock"),        # deal_pins_price is True for a shell — the guard is target-only
    ("target", "signed", "none"),        # signed target, no consideration answered: not pinning
])
def test_every_other_deal_answer_keeps_the_graders_grade(role, status, consideration):
    out, _, _, audits = _grade(_answer("strong", role, status, consideration))
    assert out == ("strong", "why") and audits == []


def test_out_of_vocabulary_deal_fields_leave_the_grade_alone():
    out, sink, _, audits = _grade({"quality": "strong", "deal_role": "acquiree",
                                   "deal_status": "signed", "deal_consideration": "cash",
                                   "analysis": "why"})
    assert out == ("strong", "why") and "deal_answer" not in sink and audits == []


def test_a_grade_that_is_already_mna_writes_no_row():
    out, _, _, audits = _grade(_answer("mna", "target", "signed", "cash", merit="routine"))
    assert out == ("mna", "why") and audits == []


def test_a_failing_audit_write_cannot_cost_the_grade():
    """The guard runs inside the grader's fail-open `try`: a raising audit write must not turn a
    signed target into the 'routine' failure sentinel."""
    async def boom(event_type, summary, detail=""):
        raise RuntimeError("pool down")
    out, _, _, _ = _grade(_answer("strong", "target", "signed", "mixed"), audit=boom)
    assert out == ("mna", "why")
