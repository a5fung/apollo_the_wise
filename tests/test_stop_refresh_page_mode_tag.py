"""The 09:35 "No stop on X" page must carry the TRADE ROW's mode tag (#699: the tag picks the chat).
Bug 2026-11-30: a paper trade's page (TENB, trade 1579) went untagged to the live chat. Every case runs
the real refresh pass (`_stop_refresh`) with nothing able to place a stop."""
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from agents.market_intelligence.broker import live_tracker as lt
from agents.market_intelligence.broker import order_manager as om
from agents.market_intelligence.constants import UNRESOLVED_MODE_TAG, is_paper_message
from tests.conftest import make_mock_pool


async def _pages(pairs):
    rows = [{"id": i + 1, "ticker": t, "remaining_shares": 10, "stop_price": 43.26,
             "stop_order_id": None, "account_mode": m} for i, (t, m) in enumerate(pairs)]
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=rows)
    send = AsyncMock(return_value=True)
    with patch.object(lt, "get_pool", AsyncMock(return_value=pool)), \
         patch.object(lt, "et_today", lambda: date(2026, 11, 30)), \
         patch.object(lt, "log_audit_event", AsyncMock()), \
         patch.object(lt, "send_telegram_message", send), \
         patch.object(lt, "move_stop_price_only", AsyncMock(return_value=False)), \
         patch.object(om, "_resting_exits_cover_position", AsyncMock(return_value=False)), \
         patch.object(om, "_regular_session_open_now", lambda *a, **k: False):
        await lt._stop_refresh(include_same_day=True, label="Morning")
    return [c.args[0] for c in send.call_args_list if "No stop on" in c.args[0]]


@pytest.mark.asyncio
async def test_paper_only_routes_to_paper_chat():
    pages = await _pages([("TENB", "paper")])
    assert len(pages) == 1 and is_paper_message(pages[0]) and "TENB" in pages[0]


@pytest.mark.asyncio
async def test_live_only_stays_in_main_chat_and_is_tagged_live():
    pages = await _pages([("EVER", "live")])
    assert len(pages) == 1 and not is_paper_message(pages[0]) and pages[0].startswith("💰 LIVE-$ ")


@pytest.mark.asyncio
async def test_mixed_list_splits_one_page_per_mode_without_leaking():
    pages = await _pages([("TENB", "paper"), ("EVER", "live"), ("ABC", "paper")])
    paper = [p for p in pages if is_paper_message(p)]
    other = [p for p in pages if not is_paper_message(p)]
    assert len(pages) == 2 and len(paper) == 1 and len(other) == 1
    assert "TENB" in paper[0] and "ABC" in paper[0] and "EVER" not in paper[0]
    assert "EVER" in other[0] and "TENB" not in other[0] and "ABC" not in other[0]


@pytest.mark.asyncio
async def test_unknown_mode_is_never_guessed_paper():
    pages = await _pages([("ZZZ", None)])
    assert pages[0].startswith(UNRESOLVED_MODE_TAG) and not is_paper_message(pages[0])


@pytest.mark.asyncio
@pytest.mark.parametrize("order", [("live", "paper"), ("paper", "live")])
async def test_same_ticker_in_both_books_pages_each_book_to_its_own_chat(order):
    """Review 2026-11-30: a map keyed by ticker let the last row's mode win — the LIVE page went to paper."""
    pages = await _pages([("TENB", m) for m in order])
    paper = [p for p in pages if is_paper_message(p)]
    live = [p for p in pages if p.startswith("💰 LIVE-$ ")]
    assert len(pages) == 2 and len(paper) == 1 and len(live) == 1, pages
