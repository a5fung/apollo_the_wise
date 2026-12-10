"""2026-12-09: a close against the crowd on a news day whose news had no read (FOMC, rate in line) was summarised as
"No failure" while its own card said "a failure by the live rule only". Display only: which alerts fire is unchanged."""
from datetime import date

from agents.market_intelligence import cot_family as cf


def _alert(market, z, fm_move, news_class="INLINE"):
    return {"market": market, "direction": "long", "kinds": ["news"], "z": z, "news_class": news_class,
            "first_minute": {"status": "ok", "move": fm_move}, "news_detail": [], "events": [],
            "close": 1.0, "stop_rule": "a close below 0.9", "level": "main"}


def test_unread_close_against_the_crowd_gets_its_own_summary_line():
    aud = _alert("australian_dollar", 0.44, 0.34)        # 12-09: first minute down big, closed up
    crude = _alert("crude_oil", 0.02, 0.03)               # small first minute
    held = _alert("gold", -0.5, 0.0)                      # closed the set up's way: no failure
    assert cf.alert_verdict(aud)[0] == "2" and cf.alert_verdict(crude)[0] == "2"
    assert cf.alert_verdict(held)[0] == "3"
    assert cf.alert_verdict(aud)[1].endswith("the first minute went the other way (big) before the close turned")
    assert "first minute" not in cf.alert_verdict(crude)[1]
    msg = cf.format_daily_message(date(2026, 12, 9), date(2026, 12, 1), [aud, crude, held])
    assert "⚠️ News unread, closed the way a failure would: Australian Dollar long, Crude Oil long" in msg
    assert "➖ No failure: Gold long" in msg


def test_news_failures_keep_rank_zero():
    a = _alert("gold", 0.8, 0.3, news_class="WITH")
    assert cf.alert_verdict(a)[0] == "0"
