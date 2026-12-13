"""#727, his 12-12 ruling ("5pm"): every market's close is read 5 pm to 5 pm from its minute bars, and each judged
news-watch row is audited the next day against the settlement-to-settlement move ("audit with settlement to see if
we're off"). Owner doc: docs/setups/cot_family.md."""
import asyncio
from datetime import date, datetime, timedelta

from agents.market_intelligence import cot_family as cf
from tests.test_cot_family import (AFTER_CLOSE, REPORT, WED, _daily_io, _fx, _nfp_io, _no_real_send, _t,  # noqa: F401
                                   bars_to, weekdays_to)  # noqa: F401 (autouse send patch)

TUE = date(2026, 11, 10)
THU = date(2026, 11, 12)


def _m(h, mi, c, day=WED):
    return (datetime(day.year, day.month, day.day, h, mi, tzinfo=cf._ET), c)


def _run(coro):
    return asyncio.run(coro)


def test_every_market_reads_its_last_trade_before_5pm_on_both_days():
    daily = bars_to(WED, 101.0)                               # daily (settlement basis) says UP 0.5
    f = cf.close_feat(daily, [_m(16, 59, 100.0, TUE), _m(16, 58, 99.0), _m(17, 0, 103.0)], WED, "gold")
    assert (f["close"], f["prev_close"], f["z"], f["close_source"]) == (99.0, 100.0, -0.5, "5 pm minute")
    assert f["atr"] == cf.features_at(daily, WED)["atr"] and f["low"] == 99.0   # ATR stays the daily one; the range holds the close


def test_a_market_that_stops_early_takes_its_own_last_trade_and_a_dead_afternoon_keeps_the_daily_bar():
    daily = bars_to(WED, 101.0)
    f = cf.close_feat(daily, [_m(14, 19, 100.0, TUE), _m(14, 19, 102.0)], WED, "wheat")      # grains end ~14:20 ET
    assert f["close_source"] == "5 pm minute" and f["z"] == 1.0
    f = cf.close_feat(daily, [_m(11, 0, 100.0, TUE), _m(11, 0, 102.0)], WED, "wheat")         # nothing from 12:30 ET on
    assert f["close_source"] == "daily bar" and f["z"] == 0.5
    f = cf.close_feat(daily, [_m(14, 19, 100.0, TUE), _m(14, 19, 102.0)], WED, cf.BOND_MARKET)  # the notes keep 16:45
    assert f["close_source"] == "daily bar"


def test_the_alert_follows_the_5pm_read_not_the_settlement_mix():
    io = _daily_io(gold_close=101.0)                          # daily: gold UP -> no failure for a long crowd
    io.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]
    io.minutes["GC=F"] = [_m(16, 59, 100.0, TUE), _m(16, 59, 99.0)]   # 5 pm to 5 pm: DOWN 0.5 -> a failure
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert res["alerts"] == 1 and res["closes"]["gold"]["source"] == "5 pm minute"
    assert res["closes"]["gold"]["z"] == -0.5 and "gold" in res["close_sources"]["5 pm minute"]
    assert io.watch[(WED, "CPI", "gold")]["close_z"] == -0.5


def test_a_failed_minute_pull_keeps_the_daily_close_and_is_recorded():
    io = _daily_io(gold_close=99.0)
    io.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]

    def boom(ticker):
        raise RuntimeError("yahoo minutes down")
    io.minute_bars = boom
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert res["alerts"] == 1 and res["closes"]["gold"]["source"] == "daily bar"
    assert "gold" in res["minute_errors"] and "gold" in res["close_sources"]["daily bar"]


def _row(close_z, against, market="gold", direction="short"):
    return {"event_date": WED, "event_type": "CPI", "market": market, "direction": direction,
            "close_z": close_z, "close_against": against}


def test_settle_check_says_whether_the_settlement_agrees_and_flags_a_contract_mix():
    now = datetime(2026, 11, 12, 17, 15, tzinfo=cf._ET)
    daily = bars_to(WED, 101.0)                               # settlement: UP 0.5
    c = cf.settle_check(_row(-0.5, True), daily, [_m(16, 59, 99.0)], now)
    assert c["agrees"] is False and c["settle_z"] == 0.5 and c["contract_mix"] is False   # 99 vs 101: one range apart
    c = cf.settle_check(_row(0.3, False), daily, [_m(16, 59, 95.0)], now)
    assert c["agrees"] is True and c["contract_mix"] is True                            # 4 apart: another contract
    assert cf.settle_check(_row(None, None), daily, [], now) is None                    # an unjudged row is skipped


def test_the_next_day_audit_writes_each_row_once_and_names_disagreements_without_touching_the_verdict(monkeypatch):
    monkeypatch.setattr(cf, "SETTLE_AUDIT_FROM", WED)
    io = _daily_io(gold_close=101.0)
    io.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]
    io.minutes["GC=F"] = [_m(16, 59, 100.0, TUE), _m(16, 59, 99.0)]
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    before = dict(io.watch[(WED, "CPI", "gold")])
    assert before["settle_check"] is None                     # not on the day itself
    io.bars["GC=F"] = bars_to(WED, 101.0) + [(THU, 101.0, 102.0, 100.0, 101.0)]
    io.cal = []
    res = _run(cf.run_daily(THU, io, datetime(2026, 11, 12, 17, 15, tzinfo=cf._ET)))
    row = io.watch[(WED, "CPI", "gold")]
    assert row["settle_check"]["agrees"] is False and row["settle_check"]["settle_z"] == 0.5
    assert row["settle_check"]["basis"] == "5 pm minute"
    assert {k: v for k, v in row.items() if k != "settle_check"} == {k: v for k, v in before.items() if k != "settle_check"}
    assert res["news_watch"]["settle_audit"]["disagree"] == ["11-11 gold CPI"]
    stamp = row["settle_check"]["checked_at"]
    _run(cf.run_daily(THU, io, datetime(2026, 11, 12, 17, 20, tzinfo=cf._ET)))
    assert io.watch[(WED, "CPI", "gold")]["settle_check"]["checked_at"] == stamp   # once only


def test_rows_judged_before_the_5pm_basis_shipped_are_never_audited(monkeypatch):
    monkeypatch.setattr(cf, "SETTLE_AUDIT_FROM", THU)          # WED's row was judged on the old read
    io = _daily_io(gold_close=101.0)
    io.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    io.bars["GC=F"] = bars_to(WED, 101.0) + [(THU, 101.0, 102.0, 100.0, 101.0)]
    io.cal = []
    res = _run(cf.run_daily(THU, io, datetime(2026, 11, 12, 17, 15, tzinfo=cf._ET)))
    assert io.watch[(WED, "CPI", "gold")]["settle_check"] is None and "settle_audit" not in res["news_watch"]


def test_a_market_that_left_the_set_up_list_is_still_audited_from_its_own_daily_bars(monkeypatch):
    monkeypatch.setattr(cf, "SETTLE_AUDIT_FROM", WED)
    io = _daily_io(gold_close=101.0)
    io.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    row = dict(io.watch[(WED, "CPI", "gold")], market="corn")  # a stored row for a market not read today
    io.watch[(WED, "CPI", "corn")] = row
    io.bars["ZC=F"] = bars_to(WED, 99.0) + [(THU, 99.0, 100.0, 98.0, 99.0)]
    io.bars["GC=F"] = bars_to(WED, 101.0) + [(THU, 101.0, 102.0, 100.0, 101.0)]
    io.cal = []
    _run(cf.run_daily(THU, io, datetime(2026, 11, 12, 17, 15, tzinfo=cf._ET)))
    assert io.watch[(WED, "CPI", "corn")]["settle_check"]["settle_z"] == -0.5


def test_the_friday_check_judges_each_day_on_the_5pm_read_when_minutes_reach_it():
    fri, report = date(2026, 11, 13), date(2026, 11, 10)
    days = weekdays_to(fri, 30)
    bars = [(d, 100.0, 101.0, 99.0, 100.0) for d in days]
    bars[days.index(WED)] = (WED, 100.0, 101.0, 99.0, 100.5)  # daily (settlement): Wednesday UP -> no failure
    cpi = {WED: ["CPI"]}
    assert cf.friday_confirmation("gold", "short", bars, report, fri, cpi, {}) is None
    mins = [_m(16, 59, 100.0, TUE), _m(16, 59, 99.5, WED)]     # 5 pm to 5 pm: Wednesday DOWN -> a failure
    hit = cf.friday_confirmation("gold", "short", bars, report, fri, cpi, {}, mins)
    assert hit["failure_day"] == WED and hit["z"] == -0.25


def test_a_pending_row_is_rejudged_on_the_5pm_read_from_the_runs_minutes():
    io = _nfp_io()
    tue, mon = WED - timedelta(days=1), WED - timedelta(days=2)
    io.bars["GC=F"] = [b if b[0] != tue else (tue, 100.0, 101.0, 99.0, 98.0) for b in io.bars["GC=F"]]   # daily: DOWN
    io.minutes["GC=F"] = [_m(16, 59, 100.0, mon), _m(16, 59, 100.6, tue)]                              # 5 pm: UP
    pend = cf.judged_watch_row({"event_date": tue, "event_type": "CPI", "release_et": _t(8, 30, tue)}, "gold", "short",
                               "main", REPORT, {"series": []}, None, {"cls": "WITH", "z": 0.5, "text": ""},
                               {"status": "ok", "move": 0.4, "big": True}, None, True, _t(17, 15, tue))
    io.watch[(tue, "CPI", "gold")] = pend
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    row = io.watch[(tue, "CPI", "gold")]
    assert res["news_watch"]["rejudged"] == 1 and row["close_against"] is False and row["close_z"] > 0
