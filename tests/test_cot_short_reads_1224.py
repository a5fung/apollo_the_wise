"""A daily-bar read that comes back SHORT (1..MIN_BARS-1 bars) is asked again and recorded (2026-12-24, cocoa).
A retry and a recorder: no rule, threshold, message or paging path moves (docs/setups/cot_family.md, change log)."""
import json
import logging
import sys
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from agents.market_intelligence import cot_family as cf
from tests.test_cot_family import (AFTER_CLOSE, FRI, REPORT, WED, FakeIo, _daily_io, _fx, _ix, _no_real_send,  # noqa: F401
                                   _run, _wheat_week_io, bars_to)

THU = date(2026, 11, 12)
FULL = bars_to(WED, 99.0)
SHORT = FULL[-3:]


def _script(io, ticker, answers, sixes=None):
    """`ticker`'s 3-month reads answer `answers` in turn (the last one repeats); an Exception is raised. Records pauses."""
    queue, plain = list(answers), io.daily_bars

    def daily_bars(t):
        if t != ticker:
            return plain(t)
        io.bar_calls.append(t)
        v = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(v, Exception):
            raise v
        return v

    io.daily_bars = daily_bars
    if sixes is not None:
        io.bars_6mo[ticker] = sixes
    io.pauses = []
    io.pause = io.pauses.append
    return io


def _retry_pauses(io):
    return [p for p in io.pauses if p == cf.SHORT_READ_PAUSE]


def test_short_then_full_is_read_and_alerts_normally():
    io = _script(_daily_io(), "GC=F", [SHORT, FULL])
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert res["alerts"] == 1 and res["sent"] is True and res["no_price_data"] == [] and res["problems"] == []
    rec = res["short_reads"]["GC=F"]
    assert rec["recovered"] is True and rec["used"] == len(FULL)
    assert rec["attempts"] == [
        {"request": "3mo", "bars": 3, "first": SHORT[0][0].isoformat(), "last": WED.isoformat()},
        {"request": "3mo", "bars": 30, "first": FULL[0][0].isoformat(), "last": WED.isoformat()}]
    assert _retry_pauses(io) == [15] and io.calls_6mo == []
    assert json.loads(json.dumps(io.audits[0][2]["short_reads"])) == res["short_reads"]      # JSON-safe as it is


def test_short_twice_then_full_on_the_6_month_request_trimmed_to_3_months():
    long = bars_to(WED, 99.0, n=130)
    io = _script(_daily_io(), "GC=F", [SHORT], sixes=long)
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    rec = res["short_reads"]["GC=F"]
    assert res["alerts"] == 1 and res["no_price_data"] == [] and io.calls_6mo == ["GC=F"] and _retry_pauses(io) == [15]
    assert [a["request"] for a in rec["attempts"]] == ["3mo", "3mo", "6mo"] and rec["recovered"] is True
    want = [b for b in long if b[0] >= WED - timedelta(days=91)]
    assert len(want) < len(long) and rec["used"] == len(want)
    assert rec["attempts"][-1]["first"] == want[0][0].isoformat()


def test_short_on_all_three_is_handled_exactly_as_before_and_recorded():
    io = _daily_io()
    io.weeks[REPORT]["rows"]["orange_juice"] = _ix(2, 99, 99, "short")
    io.bars["OJ=F"] = bars_to(WED, 100.0)[-1:]
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert res["no_price_data"] == ["orange_juice"] and res["problems"] == [] and res["no_bar_today"] == []
    assert res["alerts"] == 1 and len(io.sent) == 1
    rec = res["short_reads"]["OJ=F"]
    assert [(a["request"], a["bars"]) for a in rec["attempts"]] == [("3mo", 1), ("3mo", 1), ("6mo", 1)]
    assert rec["used"] == 1 and rec["recovered"] is False


@pytest.mark.parametrize("retry", [RuntimeError("yahoo down"), []])
def test_a_retry_that_raises_or_answers_empty_keeps_the_bars_held_and_never_raises(retry):
    io = _script(FakeIo(), "CC=F", [SHORT, retry])
    io.daily_bars_6mo = lambda t: (_ for _ in ()).throw(ValueError("bad frame"))
    shorts = {}
    assert cf._daily_bars_retried(io, "CC=F", shorts) == SHORT
    rec = shorts["CC=F"]
    assert rec["used"] == 3 and rec["recovered"] is False
    assert rec["attempts"][1] == ({"request": "3mo", "bars": 0} if retry == [] else
                                  {"request": "3mo", "error": "RuntimeError: yahoo down"})
    assert rec["attempts"][2] == {"request": "6mo", "error": "ValueError: bad frame"}


def test_the_longest_answer_is_the_one_kept():
    io = _script(FakeIo(), "CC=F", [FULL[-9:], FULL[-2:]], sixes=FULL[-4:])
    assert cf._daily_bars_retried(io, "CC=F", {}) == FULL[-9:]


@pytest.mark.parametrize("first", [[], FULL, RuntimeError("yahoo down")])
def test_an_empty_full_or_failing_first_answer_is_not_retried(first):
    io = _script(FakeIo(), "CC=F", [first, FULL])
    shorts = {}
    if isinstance(first, Exception):
        with pytest.raises(RuntimeError, match="yahoo down"):
            cf._daily_bars_retried(io, "CC=F", shorts)
    else:
        assert cf._daily_bars_retried(io, "CC=F", shorts) == first
    assert io.bar_calls == ["CC=F"] and io.pauses == [] and io.calls_6mo == [] and shorts == {}


def test_after_three_tickers_stayed_short_later_ones_are_recorded_and_not_retried():
    io = FakeIo()
    io.pauses = []
    io.pause = io.pauses.append
    tickers = ["A", "B", "C", "D", "E"]
    io.bars = {t: SHORT for t in tickers}
    shorts = {}
    for t in tickers:
        assert cf._daily_bars_retried(io, t, shorts) == SHORT
    assert io.bar_calls == ["A", "A", "B", "B", "C", "C", "D", "E"] and io.calls_6mo == ["A", "B", "C"]
    assert io.pauses == [15, 15, 15]
    assert [len(shorts[t]["attempts"]) for t in tickers] == [3, 3, 3, 1, 1]


def test_a_ticker_that_stayed_short_is_not_retried_again_in_the_same_run_and_keeps_its_record():
    io = _script(FakeIo(), "CC=F", [SHORT], sixes=SHORT)
    shorts = {}
    cf._daily_bars_retried(io, "CC=F", shorts)
    cf._daily_bars_retried(io, "CC=F", shorts)
    assert len(io.bar_calls) == 3 and io.pauses == [15] and len(shorts["CC=F"]["attempts"]) == 4


def test_a_full_later_read_is_marked_and_does_not_change_what_the_retry_got():
    io = _script(FakeIo(), "CC=F", [SHORT, SHORT, FULL], sixes=SHORT)
    shorts = {}
    assert cf._daily_bars_retried(io, "CC=F", shorts) == SHORT
    assert cf._daily_bars_retried(io, "CC=F", shorts) == FULL
    rec = shorts["CC=F"]
    assert rec["recovered"] is False and rec["used"] == 3           # the retry's own result, not the later read's
    assert [a["bars"] for a in rec["attempts"]] == [3, 3, 3, 30]
    assert [a.get("later_read", False) for a in rec["attempts"]] == [False, False, False, True]


def test_a_later_short_read_of_a_stuck_ticker_is_not_retried_and_leaves_the_retrys_result():
    io = _script(FakeIo(), "CC=F", [SHORT, SHORT, FULL[-9:]], sixes=SHORT)
    shorts = {}
    cf._daily_bars_retried(io, "CC=F", shorts)
    assert cf._daily_bars_retried(io, "CC=F", shorts) == FULL[-9:]
    rec = shorts["CC=F"]
    assert len(io.bar_calls) == 3 and io.calls_6mo == ["CC=F"] and io.pauses == [15]
    assert rec["used"] == 3 and rec["recovered"] is False and rec["attempts"][-1]["later_read"] is True


def test_an_empty_later_read_leaves_the_record_not_recovered():
    io = _script(FakeIo(), "CC=F", [SHORT, SHORT, []], sixes=SHORT)
    shorts = {}
    cf._daily_bars_retried(io, "CC=F", shorts)
    assert cf._daily_bars_retried(io, "CC=F", shorts) == []
    assert shorts["CC=F"]["recovered"] is False and shorts["CC=F"]["used"] == 3


def test_20_bars_is_retried_and_21_is_not():
    for n, calls in ((20, 2), (21, 1)):
        io = _script(FakeIo(), "CC=F", [FULL[-n:], FULL])
        shorts = {}
        assert len(cf._daily_bars_retried(io, "CC=F", shorts)) == (30 if n == 20 else 21)
        assert len(io.bar_calls) == calls and ("CC=F" in shorts) is (n == 20)


def test_a_longer_retry_answer_without_the_newest_day_held_is_not_taken():
    older = FULL[:-1]                                   # 29 bars, ends the day before the short answer does
    io = _script(FakeIo(), "CC=F", [SHORT, older], sixes=older)
    shorts = {}
    assert cf._daily_bars_retried(io, "CC=F", shorts) == SHORT
    rec = shorts["CC=F"]
    assert rec["recovered"] is False and rec["used"] == 3 and [a["bars"] for a in rec["attempts"]] == [3, 29, 29]


def test_tickers_that_recover_stop_being_paused_for_after_three():
    io = FakeIo()
    io.pauses = []
    io.pause = io.pauses.append
    seen = []

    def daily_bars(t):
        first = t not in seen
        seen.append(t)
        return SHORT if first else FULL

    io.daily_bars = daily_bars
    shorts = {}
    for t in "ABCDE":
        assert cf._daily_bars_retried(io, t, shorts) == FULL
    assert io.pauses == [15, 15, 15] and seen == [t for t in "ABCDE" for _ in (1, 2)]      # D and E still re-asked
    assert all(shorts[t]["recovered"] for t in "ABCDE")


@pytest.mark.parametrize("ticker,others", [("PA=F", "short"), ("PA=F", "healthy")])
def test_a_retry_that_recovers_one_ticker_does_not_excuse_the_rest_in_a_short_daily(ticker, others):
    """Everything short and one peer recovers: the source is not healthy, so gold pages as before. With the others
    healthy (the normal case), a lone short market is still excused."""
    io = _daily_io()
    full = io.bars[ticker]
    if others == "short":
        io.bars = {t: b[-1:] for t, b in io.bars.items()}
        _script(io, ticker, [full[-1:], full])
        with pytest.raises(cf.CotError, match="no set-up market could be read today"):
            _run(cf.run_daily(WED, io, AFTER_CLOSE))
        d = io.audits[0][2]
        assert d["no_price_data"] == [] and d["no_bar_today"] == ["gold"] and d["short_reads"][ticker]["recovered"]
    else:
        io.bars["GC=F"] = io.bars["GC=F"][-1:]
        res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
        assert res["no_price_data"] == ["gold"] and res["problems"] == []


def test_a_retry_that_recovers_one_ticker_does_not_name_the_rest_dead_in_the_weekly():
    io = _wheat_week_io(FRI)
    full = io.bars["ZC=F"]
    io.bars = {t: b[-1:] for t, b in io.bars.items()}
    _script(io, "ZC=F", [full[-1:], full])
    res = _run(cf.run_weekly(FRI, io))
    assert res["short_reads"]["ZC=F"]["recovered"] is True
    assert res["no_price_data"] == [] and "No usable price data" not in io.sent[0]


def test_a_recovered_ticker_does_not_count_toward_the_cap():
    io = _script(FakeIo(), "A", [SHORT, FULL])
    io.bars = {t: SHORT for t in "BCDE"}
    shorts = {}
    for t in "ABCDE":
        cf._daily_bars_retried(io, t, shorts)
    assert io.calls_6mo == ["B", "C", "D"]


def test_the_10_year_notes_read_of_the_news_watch_is_retried_and_recorded():
    io = _daily_io()                                     # a CPI day: the alert path reads no ZN, the news watch does
    io.bars["ZN=F"] = bars_to(WED, 101.0)
    _script(io, "ZN=F", [SHORT, bars_to(WED, 101.0)])
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert io.bar_calls.count("ZN=F") == 2 and res["short_reads"]["ZN=F"]["recovered"] is True
    assert res["news_watch"]["bond"] == io.watch[(WED, "CPI", "gold")]["bond_close"]["move"]
    assert io.audits[0][2]["short_reads"]["ZN=F"]["used"] == 30


def test_the_settlement_audits_own_read_is_retried_and_recorded(monkeypatch):
    monkeypatch.setattr(cf, "SETTLE_AUDIT_FROM", WED)
    io = _daily_io(gold_close=101.0)
    io.fx = [_fx("Inflation Rate MoM", "0.4%", "0.2%")]
    _run(cf.run_daily(WED, io, AFTER_CLOSE))
    io.watch[(WED, "CPI", "corn")] = dict(io.watch[(WED, "CPI", "gold")], market="corn")  # a market not read today
    corn = bars_to(WED, 99.0) + [(THU, 99.0, 100.0, 98.0, 99.0)]
    io.bars["GC=F"] = bars_to(WED, 101.0) + [(THU, 101.0, 102.0, 100.0, 101.0)]
    io.cal = []
    _script(io, "ZC=F", [corn[-3:], corn])
    res = _run(cf.run_daily(THU, io, datetime(2026, 11, 12, 17, 15, tzinfo=cf._ET)))
    assert io.watch[(WED, "CPI", "corn")]["settle_check"]["settle_z"] == -0.5
    assert res["short_reads"]["ZC=F"]["recovered"] is True


def test_the_weekly_friday_check_recovers_a_short_read_and_records_it():
    io = _wheat_week_io(FRI)
    _script(io, "ZW=F", [io.bars["ZW=F"][-1:], io.bars["ZW=F"]])
    res = _run(cf.run_weekly(FRI, io))
    assert res["friday"] == 1 and res["no_price_data"] == [] and res["short_reads"]["ZW=F"]["recovered"] is True
    assert io.audits[0][2]["short_reads"] == res["short_reads"]


def test_the_weekly_scan_of_markets_not_read_for_the_friday_check_is_retried(monkeypatch):
    real = cf.index_table

    def same_set_ups_as_the_report_before(nets, weeks):      # nothing is new: no Friday check, only the scan reads
        table = real(nets, weeks)
        table[weeks[-2]] = table[weeks[-1]]
        return table

    monkeypatch.setattr(cf, "index_table", same_set_ups_as_the_report_before)
    io = _wheat_week_io(FRI)
    _script(io, "ZW=F", [io.bars["ZW=F"][-1:], io.bars["ZW=F"]])
    res = _run(cf.run_weekly(FRI, io))
    assert res["friday"] == 0 and res["no_price_data"] == [] and res["short_reads"]["ZW=F"]["recovered"] is True


def test_the_record_survives_a_failed_weekly_and_a_failed_daily_run():
    io = _wheat_week_io(FRI)
    io.send_ok = False
    _script(io, "ZW=F", [io.bars["ZW=F"][-1:], io.bars["ZW=F"]])
    with pytest.raises(cf.CotError, match="not delivered"):
        _run(cf.run_weekly(FRI, io))
    assert io.audits[0][2]["short_reads"]["ZW=F"]["recovered"] is True
    io = _script(_daily_io(), "GC=F", [SHORT, FULL])

    async def boom(rows):
        raise RuntimeError("db down")

    io.store_alerts = boom
    with pytest.raises(RuntimeError, match="db down"):
        _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert io.audits[0][2]["short_reads"]["GC=F"]["recovered"] is True


def test_the_dailys_catch_up_records_into_the_daily_row():
    mon = date(2026, 11, 9)
    io = _wheat_week_io(mon)
    io.cal = []
    _script(io, "ZW=F", [io.bars["ZW=F"][-1:], io.bars["ZW=F"]])
    res = _run(cf.run_daily(mon, io, datetime(2026, 11, 9, 17, 15, tzinfo=cf._ET)))
    assert res["catch_up"]["status"] == "sent" and res["short_reads"]["ZW=F"]["recovered"] is True


def test_a_healthy_run_has_no_record_and_asks_for_prices_as_often_as_before():
    io = _script(_daily_io(), "none", [[]])
    res = _run(cf.run_daily(WED, io, AFTER_CLOSE))
    assert "short_reads" not in res and "short_reads" not in io.audits[0][2]
    assert sorted(io.bar_calls) == ["GC=F", "PA=F", "PL=F", "SI=F", "ZN=F"] and io.calls_6mo == []
    assert _retry_pauses(io) == []
    io = _wheat_week_io(FRI)
    res = _run(cf.run_weekly(FRI, io))
    assert "short_reads" not in res and io.calls_6mo == []
    assert io.bar_calls == ["ZC=F", "ZM=F", "ZS=F", "ZW=F", "HE=F"]


def test_the_fetcher_warns_when_the_kept_series_is_short_and_the_6_month_read_asks_for_6_months(monkeypatch, caplog):
    import pandas as pd
    asked = []

    def frame(period, **kw):
        asked.append(period)
        nan = float("nan")
        return pd.DataFrame({"Open": [1.0, nan], "High": [2.0, nan], "Low": [0.5, nan], "Close": [1.5, nan]},
                            index=pd.to_datetime(["2026-12-23", "2026-12-24"]))

    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(Ticker=lambda t: SimpleNamespace(history=frame)))
    with caplog.at_level(logging.WARNING):
        assert cf.Io().daily_bars("CC=F") == [(date(2026, 12, 23), 1.0, 2.0, 0.5, 1.5)]
    assert "short daily series for CC=F (3mo): 2 frame rows, 1 bars kept" in caplog.text
    cf.Io().daily_bars_6mo("CC=F")
    assert asked == ["3mo", "6mo"]
