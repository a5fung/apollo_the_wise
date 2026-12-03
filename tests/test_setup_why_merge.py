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
    assert "🚀 BREAKOUT\n  on the list 12-01 (1 day) · #98" in text and "chart: https://www.tradingview.com" in text
    assert sent == []                                    # nothing posted to the main chat


# ── 2026-12-02 /setup condensed view (operator: "the info is good, but any way to condense it") ──
def _bb_events():
    from datetime import date, timedelta
    ev = []
    d0 = date(2026, 11, 12)
    for i in range(15):
        d = d0 + timedelta(days=i)
        if d.month == 11 and d.day == 16:
            rk, g = 19, "A+"
        else:
            rk, g = 60 + i, "B"
        lv = 9.38 if i == 0 else (10.75 if i == 14 else 10.0)
        ev.append({"date": d, "source": "BREAKOUT",
                   "summary": f"on the breakout list #{rk}, grade {g} · level ${lv:.2f}"})
    for d in (date(2026, 11, 27), date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)):
        ev.append({"date": d, "source": "BREAKOUT", "summary": "original would buy: ORIGINAL LIST ONLY — broke its level"})
    for d in (date(2026, 11, 17), date(2026, 11, 18), date(2026, 11, 19), date(2026, 11, 24), date(2026, 11, 25)):
        ev.append({"date": d, "source": "BREAKOUT", "summary": "entry abstain: setup:stop_too_wide: ORB $1.2 vs ATR"})
    ev += [
        {"date": date(2026, 10, 8), "source": "THEME", "summary": '"Autonomous Vehicle & ADAS" (Fading)'},
        {"date": date(2026, 10, 1), "source": "THEME", "summary": '"Autonomous Vehicle & ADAS" (Mainstream) — span 2026-09-28→2026-10-01'},
        {"date": date(2026, 9, 25), "source": "THEME", "summary": '"Autonomous Vehicle & ADAS" (Nascent) — span 2026-09-24→2026-09-25'},
        {"date": date(2026, 7, 29), "source": "THEME", "summary": '"Network Security" (Mainstream)'},
        {"date": date(2026, 7, 1), "source": "THEME", "summary": '"Network Security" (Nascent) — span 2026-06-29→2026-07-01'},
        {"date": date(2026, 9, 28), "source": "9M-SUGAR", "summary": "day2=pending"},
        {"date": date(2026, 9, 24), "source": "9M-SUGAR", "summary": "day2=pending"},
        {"date": date(2026, 9, 25), "source": "WATCHLIST", "summary": "sources: THEME"},
        {"date": date(2026, 7, 17), "source": "FLAG", "summary": "INVALIDATED — base 9d r0.5 v0.4"},
        {"date": date(2026, 6, 20), "source": "FLAG", "summary": "TIGHTENING — base 5d r0.5 v0.4"},
        {"date": date(2026, 6, 10), "source": "FLAG", "summary": "WATCH — base 2d r0.5 v0.4"},
    ]
    ev.sort(key=lambda e: e["date"], reverse=True)
    return ev


def test_condensed_setup_keeps_every_fact_class_in_20_lines():
    from agents.market_intelligence.agent import _condense_setup_timeline
    out = _condense_setup_timeline(_bb_events())
    text = "\n".join(out)
    print(text)
    assert len([l for l in out if l.strip()]) <= 20
    assert "on the list 11-12→11-26 (15 days)" in text and "best #19 A+ (11-16)" in text and "level $9.38→$10.75" in text
    assert "now #74 B" in text
    assert "original list only would buy: 11-27, 11-30, 12-01, 12-02" in text
    assert "entry refused 5× — stop too wide for risk budget (11-17→11-25)" in text
    assert "Autonomous Vehicle & ADAS: Nascent→Mainstream→Fading (09-24→10-08)" in text
    assert "Network Security: Nascent→Mainstream (06-29→07-29)" in text
    assert "🍬 SUGAR 09-24, 09-28" in text and "📋 WATCH 09-25" in text
    assert "🏁 FLAG base on watch 3 days (06-10→07-17), last INVALIDATED" in text
    assert "📅" not in text                                   # no per-day blocks


def test_condensed_setup_never_merges_trades_and_year_only_when_crossed():
    from datetime import date
    from agents.market_intelligence.agent import _condense_setup_timeline
    ev = [{"date": date(2026, 11, 25), "source": "TRADE-PAPER", "summary": "breakout_v1 · status=skipped · stop too wide"},
          {"date": date(2026, 11, 20), "source": "TRADE-PAPER", "summary": "breakout_v1 · status=closed · P&L $+50"},
          {"date": date(2026, 12, 20), "source": "TRADE-LIVE", "summary": "status=filled"},
          {"date": date(2025, 12, 30), "source": "9M-SUGAR", "summary": "x"},
          {"date": date(2026, 1, 5), "source": "9M-SUGAR", "summary": "x"}]
    out = _condense_setup_timeline(ev)
    paper = [l for l in out if l.startswith("📝 PAPER")]
    assert len(paper) == 2 and "skipped" in paper[0] and "closed" in paper[1]
    assert any(l.startswith("💰 LIVE") for l in out)
    assert out.index(paper[0]) < max(i for i, l in enumerate(out) if "SUGAR" in l)   # trades first
    assert "2025-12-30, 2026-01-05" in "\n".join(out)


def test_condensed_ep_scan_groups_drops_and_keeps_scored_rows():
    from datetime import date
    from agents.market_intelligence.agent import _condense_ep_scan
    rows = [{"scan_date": date(2026, 11, 23), "filter_reason": "filter:universe_below_gap_floor 6.2% < 9.0%"},
            {"scan_date": date(2026, 11, 20), "filter_reason": "filter:universe_below_gap_floor 3.0% < 9.0%"},
            {"scan_date": date(2026, 6, 25), "filter_reason": "score 40 < bar 50 (catalyst=x)"},
            {"scan_date": date(2026, 5, 26), "filter_reason": "outside top-20"},
            {"scan_date": date(2026, 11, 2), "filter_reason": None, "ep_score": 70, "score_tier": "HIGH"}]
    out = _condense_ep_scan(rows, lambda r: f"scored {int(r['ep_score'])} {r['score_tier']}")
    assert out[0].startswith("🎯 EP scan: dropped 4×") and "gap under floor ×2 (latest 11-23, 6.2% < 9.0%)" in out[0]
    assert "score under bar ×1" in out[0] and "outside top-20 ×1" in out[0]
    assert out[1].strip() == "11-02 · scored 70 HIGH"


def _run_setup(agent, monkeypatch, task):
    from unittest.mock import AsyncMock, MagicMock
    import agents.market_intelligence.db as dbm
    evs = _bb_events()

    async def _tl(ticker, days=180):
        return {"events": evs, "rs_context": {"rs_rank": 101}, "raw_count": len(evs), "cap": 60}
    monkeypatch.setattr(dbm, "get_ticker_setup_timeline", _tl)
    monkeypatch.setattr(dbm, "get_ep_scan_log_for_ticker", AsyncMock(return_value=[]))
    monkeypatch.setattr(dbm, "get_security_exchange_map", AsyncMock(return_value={}))
    monkeypatch.setattr(dbm, "get_latest_ep_alert_judge", AsyncMock(return_value=None))
    pool = MagicMock(); conn = MagicMock(); conn.fetchrow = AsyncMock(return_value=None)
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(dbm, "get_pool", AsyncMock(return_value=pool))
    req = AgentRequest(task=task, user_id=1, conversation_id="t", context={"reply_in_place": True})
    res = asyncio.run(agent._handle_setup_query(req))
    return res.result if hasattr(res, "result") else res["result"]


_FULL_BB_LINES = [
    '🔍 BB — last 180d',
    'RS #101 · 35 events',
    '',
    '📅 2026-12-02',
    '  🚀 BREAKOUT · original would buy: ORIGINAL LIST ONLY — broke its level',
    '',
    '📅 2026-12-01',
    '  🚀 BREAKOUT · original would buy: ORIGINAL LIST ONLY — broke its level',
    '',
    '📅 2026-11-30',
    '  🚀 BREAKOUT · original would buy: ORIGINAL LIST ONLY — broke its level',
    '',
    '📅 2026-11-27',
    '  🚀 BREAKOUT · original would buy: ORIGINAL LIST ONLY — broke its level',
    '',
    '📅 2026-11-26',
    '  🚀 BREAKOUT · on the breakout list #74, grade B · level $10.75',
    '',
    '📅 2026-11-25',
    '  🚀 BREAKOUT · on the breakout list #73, grade B · level $10.00',
    '  🚀 BREAKOUT · entry abstain: setup:stop_too_wide: ORB $1.2 vs ATR',
    '',
    '📅 2026-11-24',
    '  🚀 BREAKOUT · on the breakout list #72, grade B · level $10.00',
    '  🚀 BREAKOUT · entry abstain: setup:stop_too_wide: ORB $1.2 vs ATR',
    '',
    '📅 2026-11-23',
    '  🚀 BREAKOUT · on the breakout list #71, grade B · level $10.00',
    '',
    '📅 2026-11-22',
    '  🚀 BREAKOUT · on the breakout list #70, grade B · level $10.00',
    '',
    '📅 2026-11-21',
    '  🚀 BREAKOUT · on the breakout list #69, grade B · level $10.00',
    '',
    '📅 2026-11-20',
    '  🚀 BREAKOUT · on the breakout list #68, grade B · level $10.00',
    '',
    '📅 2026-11-19',
    '  🚀 BREAKOUT · on the breakout list #67, grade B · level $10.00',
    '  🚀 BREAKOUT · entry abstain: setup:stop_too_wide: ORB $1.2 vs ATR',
    '',
    '📅 2026-11-18',
    '  🚀 BREAKOUT · on the breakout list #66, grade B · level $10.00',
    '  🚀 BREAKOUT · entry abstain: setup:stop_too_wide: ORB $1.2 vs ATR',
    '',
    '📅 2026-11-17',
    '  🚀 BREAKOUT · on the breakout list #65, grade B · level $10.00',
    '  🚀 BREAKOUT · entry abstain: setup:stop_too_wide: ORB $1.2 vs ATR',
    '',
    '📅 2026-11-16',
    '  🚀 BREAKOUT · on the breakout list #19, grade A+ · level $10.00',
    '',
    '📅 2026-11-15',
    '  🚀 BREAKOUT · on the breakout list #63, grade B · level $10.00',
    '',
    '📅 2026-11-14',
    '  🚀 BREAKOUT · on the breakout list #62, grade B · level $10.00',
    '',
    '📅 2026-11-13',
    '  🚀 BREAKOUT · on the breakout list #61, grade B · level $10.00',
    '',
    '📅 2026-11-12',
    '  🚀 BREAKOUT · on the breakout list #60, grade B · level $9.38',
    '',
    '📅 2026-10-08',
    '  🎨 THEME · "Autonomous Vehicle & ADAS" (Fading)',
    '',
    '📅 2026-10-01',
    '  🎨 THEME · "Autonomous Vehicle & ADAS" (Mainstream) — span 2026-09-28→2026-10-01',
    '',
    '📅 2026-09-28',
    '  🍬 SUGAR · day2=pending',
    '',
    '📅 2026-09-25',
    '  🎨 THEME · "Autonomous Vehicle & ADAS" (Nascent) — span 2026-09-24→2026-09-25',
    '  📋 WATCH · sources: THEME',
    '',
    '📅 2026-09-24',
    '  🍬 SUGAR · day2=pending',
    '',
    '📅 2026-07-29',
    '  🎨 THEME · "Network Security" (Mainstream)',
    '',
    '📅 2026-07-17',
    '  🏁 FLAG · INVALIDATED — base 9d r0.5 v0.4',
    '',
    '📅 2026-07-01',
    '  🎨 THEME · "Network Security" (Nascent) — span 2026-06-29→2026-07-01',
    '',
    '📅 2026-06-20',
    '  🏁 FLAG · base watched 2026-06-10→2026-06-20 (2 states: TIGHTENING/WATCH)',
    '📈 BB chart: https://www.tradingview.com/chart/?symbol=NASDAQ:BB',
]


def test_setup_default_is_condensed_and_full_is_the_old_per_day_view(agent, monkeypatch):
    short = _run_setup(agent, monkeypatch, "/setup BB")
    assert "📅" not in short and "🔍 BB" in short and "on the list" in short
    for t in ("/setup BB full", "/setup full bb"):
        full = _run_setup(agent, monkeypatch, t)
        assert full.splitlines() == _FULL_BB_LINES      # the old per-day renderer, line for line
        assert len(full.splitlines()) > 2 * len(short.splitlines())


def test_condensed_themes_current_stage_is_last_and_unknown_source_kept():
    from agents.market_intelligence.agent import _condense_themes, _condense_setup_timeline
    from datetime import date
    rows = [{"date": date(2026, 7, 10), "source": "THEME", "summary": '"X" (Accelerating) — span 2026-06-29→2026-07-10'},
            {"date": date(2026, 7, 1), "source": "THEME", "summary": '"X" (Nascent)'}]
    assert "X: Nascent→Accelerating" in _condense_themes(rows)[0]
    out = _condense_setup_timeline([{"date": date(2026, 7, 1), "source": "FOO", "summary": "hello"}])
    assert any("FOO" in l and "hello" in l for l in out)


def test_condensed_groups_unfilled_trades_and_drops_duplicate_abstains():
    """12-02 BB: five paper breakout skips (stop too wide) render as ONE trade line, and the five
    breakout 'entry abstain' audit rows for the same days are not repeated. A filled trade stays its own line."""
    from datetime import date
    from agents.market_intelligence.agent import _condense_setup_timeline
    days = [date(2026, 11, d) for d in (17, 19, 20, 24, 25)]
    ev = [{"date": d, "source": "TRADE-PAPER",
           "summary": "breakout_v1 · status=skipped · Stop too wide for risk budget"} for d in days]
    ev += [{"date": d, "source": "BREAKOUT",
            "summary": "entry abstain: setup:stop_too_wide: level $9 - day low $8 = 7% > ADR20 6%"} for d in days]
    ev += [{"date": date(2026, 11, 30), "source": "TRADE-PAPER",
            "summary": "breakout_v1 · status=closed · entry $10.00 · stop $9.50 · P&L $+120"},
           {"date": date(2026, 12, 1), "source": "TRADE-PAPER",
            "summary": "breakout_v1 · status=closed · entry $10.50 · stop $10.00 · P&L $-80"}]
    text = "\n".join(_condense_setup_timeline(ev))
    assert "📝 PAPER breakout_v1 · skipped · Stop too wide for risk budget 5× (11-17→11-25)" in text
    assert "entry refused" not in text
    assert text.count("status=closed") == 2


def _live_trades_schema_columns() -> set[str]:
    """mi_live_trades' columns as db.py's schema creates them (CREATE TABLE + every ADD COLUMN)."""
    import re
    from pathlib import Path
    txt = (Path(__file__).resolve().parents[1] / "agents/market_intelligence/db.py").read_text()
    body = re.search(r"CREATE TABLE IF NOT EXISTS mi_live_trades \((.*?)\n\s*\);", txt, re.S).group(1)
    cols = {m.group(1) for m in re.finditer(r"^\s*([a-z_]+)\s+[A-Z]", body, re.M)}
    cols |= set(re.findall(r"ALTER TABLE mi_live_trades\s+ADD COLUMN IF NOT EXISTS ([a-z_]+)", txt))
    return cols


@pytest.mark.asyncio
async def test_setup_live_query_only_selects_columns_the_table_has(monkeypatch):
    # source-pin-ok: reads db.py only to build the fake DB's column set (the schema has no other source in tests); the assertions exercise the query through that fake.
    """12-02 prod: the live-trades query selected `strategy`, which mi_live_trades does not have
    (the column is signal_type) — the query failed and every trade silently dropped out of /setup.
    The fake DB here rejects an unknown column the way Postgres does."""
    import re
    from datetime import date
    from unittest.mock import AsyncMock
    from agents.market_intelligence import db
    from tests.conftest import make_mock_pool
    cols = _live_trades_schema_columns()
    assert {"signal_type", "account_mode", "skip_reason"} <= cols and "strategy" not in cols
    pool, conn = make_mock_pool()
    row = {"alert_date": date(2026, 11, 25), "status": "skipped", "entry_price": None, "stop_price": None,
           "total_pnl": 0, "skip_reason": "setup:stop_too_wide: x", "closed_at": None,
           "account_mode": "paper", "strategy": "breakout_v1"}

    async def _fetch(sql, *a, **kw):
        if "FROM mi_live_trades" not in sql:
            return []
        sel = re.search(r"SELECT(.*?)FROM mi_live_trades", sql, re.S).group(1)
        for item in sel.split(","):
            col = item.strip().split()[0]
            if col not in cols:
                raise RuntimeError(f'column "{col}" does not exist')
        return [row]
    conn.fetch = AsyncMock(side_effect=_fetch)
    conn.fetchrow = AsyncMock(return_value=None)
    monkeypatch.setattr(db, "get_pool", AsyncMock(return_value=pool))
    tl = await db.get_ticker_setup_timeline("BB", 30)
    ev = {(e["date"], e["source"]): e["summary"] for e in tl["events"]}
    assert ev[(date(2026, 11, 25), "TRADE-PAPER")].startswith("breakout_v1 · status=skipped")
