"""#178 — /setup + /why merged into ONE observability command.

/setup is the single entry: a bare ticker (or day-count) → the multi-day detector
TIMELINE; a DATE arg → delegates to the /why per-day entry-diagnosis view. /why stays
as a back-compat alias. Pins the delegation branch (the new behavior) both ways."""
import asyncio

import pytest

from agents.market_intelligence.agent import MarketIntelligenceAgent
from shared.models import AgentRequest


@pytest.fixture
def agent():
    return MarketIntelligenceAgent()


def _req(task):
    return AgentRequest(task=task, user_id=1, conversation_id="t")


def test_setup_with_date_delegates_to_why(agent):
    # /setup TICKER YYYY-MM-DD → the deep single-day view via the proven /why handler.
    seen = {}

    async def _fake_why(request):
        seen["task"] = request.task
        return {"handler": "why"}

    agent._handle_why_query = _fake_why
    res = asyncio.run(agent._handle_setup_query(_req("/setup CRCL 2026-07-10")))
    assert res == {"handler": "why"}
    assert seen.get("task") == "/setup CRCL 2026-07-10"


def test_setup_without_date_does_not_delegate(agent, monkeypatch):
    # bare /setup TICKER → the timeline path; must NOT reach /why. Stub the timeline
    # fetch empty so the handler returns the "no hits" message with zero DB I/O.
    called = {"why": False}

    async def _fake_why(request):
        called["why"] = True
        return {}

    async def _empty_timeline(ticker, days=180):
        return {"events": [], "rs_context": None, "raw_count": 0, "cap": 0}

    agent._handle_why_query = _fake_why
    monkeypatch.setattr(
        "agents.market_intelligence.db.get_ticker_setup_timeline", _empty_timeline
    )
    asyncio.run(agent._handle_setup_query(_req("/setup CRCL")))
    assert called["why"] is False


def test_cap_summary_word_boundary():
    from agents.market_intelligence.agent import _cap_summary
    s = "TeraWulf announced two transformative transactions today reshaping its balance sheet"
    out = _cap_summary(s, n=40)
    assert out.endswith("…")
    assert not out[:-1].endswith(" ")          # cut on a word boundary, no dangling space
    assert _cap_summary("short one", 40) == "short one"   # under the cap → untouched


def test_collapse_flag_runs():
    from datetime import date
    from agents.market_intelligence.agent import _collapse_flag_runs
    evs = [
        {"date": date(2026, 7, 10), "source": "EP-MAGNA", "summary": "HIGH score 96"},
        {"date": date(2026, 6, 15), "source": "FLAG", "summary": "WATCH — base 8d"},
        {"date": date(2026, 6, 12), "source": "FLAG", "summary": "WATCH — base 7d"},
        {"date": date(2026, 6, 10), "source": "FLAG", "summary": "INVALIDATED — base 5d"},
        {"date": date(2026, 5, 22), "source": "FLAG", "summary": "WATCH — base 11d"},
        {"date": date(2026, 5, 20), "source": "THEME", "summary": "Crypto (Nascent)"},
    ]
    out = _collapse_flag_runs(evs)
    assert len(out) == 3                        # 4 FLAG rows → 1; EP + THEME untouched
    assert out[0]["source"] == "EP-MAGNA" and out[2]["source"] == "THEME"
    flag = out[1]
    assert flag["source"] == "FLAG" and flag["date"] == date(2026, 6, 15)
    assert "2026-05-22→2026-06-15" in flag["summary"]
    assert "4 states: WATCH/INVALIDATED" in flag["summary"]


def test_collapse_single_flag_untouched():
    from datetime import date
    from agents.market_intelligence.agent import _collapse_flag_runs
    evs = [{"date": date(2026, 6, 15), "source": "FLAG", "summary": "WATCH — base 8d"}]
    assert _collapse_flag_runs(evs) == evs


def test_strip_lifecycle_summary():
    from agents.market_intelligence.agent import _strip_lifecycle_summary as s
    # order-placed line: ticker + ORB prefix + trade_id/shares/risk scaffolding stripped, signal kept
    assert s("ORB CRCL entry=$70.66 stop=$69.29 shares=14 risk=$24 trade_id=250", "CRCL") == \
        "entry=$70.66 stop=$69.29"
    # stop line: ticker, UUID, "for N sh" gone; the stop price stays
    assert s("CRCL: stop now $69.29 (e37ec14a-be2c-4311-b711-d03436385907) for 14 sh", "CRCL") == \
        "stop now $69.29"
    # detection line: gap/score are signal, not scaffolding — must survive
    assert s("HIGH EP: CRCL gap=10.8% score=60", "CRCL") == "HIGH EP: gap=10.8% score=60"


def test_why_skip_set_picks_ticker_not_setup_keyword():
    # the delegation passes the raw "/setup TICKER DATE" text to /why, so /why must skip
    # the SETUP keyword and resolve the real ticker (regression guard on the skip-set).
    import re
    from agents.market_intelligence.agent import _PREPOSITION_SKIP

    raw = "/setup CRCL 2026-07-10"
    cands = re.findall(r"\b([A-Z]{2,5})\b", raw.upper())
    skip = _PREPOSITION_SKIP | {"WHY", "TRACE", "THE", "FOR", "AND", "WHAT",
                                "ENTRY", "EXIT", "TRADE", "EP", "ORB", "WE", "DID", "SETUP"}
    ticker = next((t for t in cands if t not in skip), None)
    assert ticker == "CRCL"


# 2026-12-02 (operator "/setup bb" in the paper chat): it answered in the MAIN chat, named no breakout-list day, and
# mi_live_trades' paper breakout skips read as live trades.
@pytest.mark.asyncio
async def test_setup_timeline_shows_breakout_list_days_and_labels_each_trade_by_its_book(monkeypatch):
    from datetime import date
    from unittest.mock import AsyncMock
    from agents.market_intelligence import db
    from tests.conftest import make_mock_pool
    pool, conn = make_mock_pool()
    rows = {
        "FROM mi_breakout_v1_list": [{"scan_date": date(2026, 12, 1), "list_rank": 98, "grade": "C", "level": 10.06,
                                      "close": 10.04}],
        "FROM mi_audit_log": [{"d": date(2026, 12, 2), "event_type": "breakout_v1_original_would_buy",
                               "summary": "BB: ORIGINAL LIST ONLY — broke its level $10.18 in the 09:37 minute"}],
        "FROM mi_live_trades": [{"alert_date": date(2026, 11, 25), "status": "skipped", "entry_price": None,
                                 "stop_price": None, "total_pnl": 0, "skip_reason": "setup:stop_too_wide: x",
                                 "closed_at": None, "account_mode": "paper", "strategy": "breakout_v1"}],
    }

    async def _fetch(sql, *a, **kw):
        return next((v for k, v in rows.items() if k in sql), [])
    conn.fetch = AsyncMock(side_effect=_fetch)
    conn.fetchrow = AsyncMock(return_value=None)
    monkeypatch.setattr(db, "get_pool", AsyncMock(return_value=pool))
    tl = await db.get_ticker_setup_timeline("BB", 30)
    ev = {(e["date"], e["source"]): e["summary"] for e in tl["events"]}
    assert ev[(date(2026, 12, 1), "BREAKOUT")] == "on the breakout list #98, grade C · level $10.06"
    assert ev[(date(2026, 12, 2), "BREAKOUT")].startswith("original would buy: ORIGINAL LIST ONLY — broke its level")
    assert ev[(date(2026, 11, 25), "TRADE-PAPER")].startswith("breakout_v1 · status=skipped")
    assert (date(2026, 11, 25), "TRADE-LIVE") not in ev


def test_setup_typed_in_the_paper_chat_answers_in_place(agent, monkeypatch):
    async def _tl(ticker, days=180):
        return {"events": [{"date": __import__("datetime").date(2026, 12, 1), "source": "BREAKOUT",
                            "summary": "on the breakout list #98", "priority": 2}],
                "rs_context": None, "raw_count": 1, "cap": 60}
    monkeypatch.setattr("agents.market_intelligence.db.get_ticker_setup_timeline", _tl)
    sent = []

    async def _never(*a, **k):
        sent.append(a)
        return True
    from unittest.mock import AsyncMock, MagicMock
    import agents.market_intelligence.agent as ag
    import agents.market_intelligence.db as dbm
    monkeypatch.setattr(ag, "_send_plain_with_keyboard", _never)
    monkeypatch.setattr(dbm, "get_ep_scan_log_for_ticker", AsyncMock(return_value=[]))
    monkeypatch.setattr(dbm, "get_security_exchange_map", AsyncMock(return_value={}))
    pool = MagicMock()
    conn = MagicMock(); conn.fetchrow = AsyncMock(return_value=None)
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(dbm, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr("agents.market_intelligence.db.get_latest_ep_alert_judge", AsyncMock(return_value=None))
    req = AgentRequest(task="/setup BB", user_id=1, conversation_id="t", context={"reply_in_place": True})
    res = asyncio.run(agent._handle_setup_query(req))
    text = res.result if hasattr(res, "result") else res["result"]
    assert "🚀 BREAKOUT · on the breakout list #98" in text and "chart: https://www.tradingview.com" in text
    assert sent == []                                    # nothing posted to the main chat
