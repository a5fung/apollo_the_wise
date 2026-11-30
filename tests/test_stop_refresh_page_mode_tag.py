"""The 09:35 "No stop on X" page must carry the TRADE ROW's mode tag (#699: the tag picks the chat).
Bug 2026-11-30: a paper trade's page (TENB, trade 1579) went untagged to the live chat."""
from unittest.mock import AsyncMock, patch

import pytest

from agents.market_intelligence.broker import live_tracker as lt
from agents.market_intelligence.constants import UNRESOLVED_MODE_TAG, is_paper_message


async def _pages(unprotected, modes):
    send = AsyncMock(return_value=True)
    with patch.object(lt, "send_telegram_message", send):
        await lt._send_no_stop_pages(unprotected, modes, "Morning stop refresh")
    return [c.args[0] for c in send.call_args_list]


@pytest.mark.asyncio
async def test_paper_only_routes_to_paper_chat():
    pages = await _pages(["TENB"], {"TENB": "paper"})
    assert len(pages) == 1 and is_paper_message(pages[0]) and "TENB" in pages[0]


@pytest.mark.asyncio
async def test_live_only_stays_in_main_chat_and_is_tagged_live():
    pages = await _pages(["EVER"], {"EVER": "live"})
    assert len(pages) == 1 and not is_paper_message(pages[0]) and pages[0].startswith("💰 LIVE-$ ")


@pytest.mark.asyncio
async def test_mixed_list_splits_one_page_per_mode_without_leaking():
    pages = await _pages(["TENB", "EVER", "ABC"], {"TENB": "paper", "EVER": "live", "ABC": "paper"})
    paper = [p for p in pages if is_paper_message(p)]
    other = [p for p in pages if not is_paper_message(p)]
    assert len(pages) == 2 and len(paper) == 1 and len(other) == 1
    assert "TENB" in paper[0] and "ABC" in paper[0] and "EVER" not in paper[0]
    assert "EVER" in other[0] and "TENB" not in other[0] and "ABC" not in other[0]


@pytest.mark.asyncio
async def test_unknown_mode_is_never_guessed_paper():
    pages = await _pages(["ZZZ"], {})
    assert pages[0].startswith(UNRESOLVED_MODE_TAG) and not is_paper_message(pages[0])
