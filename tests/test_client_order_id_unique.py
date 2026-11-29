"""Review S3 (2026-11-29): two client order ids built in the SAME millisecond must differ, and the
id keeps the shape order_ingest.parse_coid reads (apollo_{mode}_{strategy}_{ticker}_{digits})."""
from agents.market_intelligence.broker import alpaca_client as alpaca
from agents.market_intelligence.broker.order_ingest import parse_coid

_FROZEN_S = 1795000000.123   # one fixed wall-clock instant


def test_two_ids_built_in_the_same_millisecond_differ(monkeypatch):
    monkeypatch.setattr(alpaca, "_last_coid_ms", 0)
    monkeypatch.setattr(alpaca.time, "time", lambda: _FROZEN_S)
    ids = [alpaca.make_client_order_id("live", "magna53", "KOD") for _ in range(5)]
    assert len(set(ids)) == 5
    ms = [int(i.rsplit("_", 1)[1]) for i in ids]
    assert ms == [1795000000123 + n for n in range(5)]   # first = the wall clock, then +1 each


def test_the_id_follows_the_wall_clock_again_once_it_moves_on(monkeypatch):
    monkeypatch.setattr(alpaca, "_last_coid_ms", 0)
    now = [_FROZEN_S]
    monkeypatch.setattr(alpaca.time, "time", lambda: now[0])
    alpaca.make_client_order_id("paper", "magna53", "KOD")
    alpaca.make_client_order_id("paper", "magna53", "KOD")
    now[0] += 1.0
    assert alpaca.make_client_order_id("paper", "magna53", "KOD").endswith("_1795000001123")


def test_a_clock_that_steps_back_never_reissues_an_id(monkeypatch):
    monkeypatch.setattr(alpaca, "_last_coid_ms", 0)
    now = [_FROZEN_S]
    monkeypatch.setattr(alpaca.time, "time", lambda: now[0])
    first = alpaca.make_client_order_id("live", "magna53", "KOD")
    now[0] -= 5.0
    assert alpaca.make_client_order_id("live", "magna53", "KOD") != first


def test_the_guarded_id_still_parses_with_mode_strategy_ticker_and_all_digit_ms(monkeypatch):
    monkeypatch.setattr(alpaca, "_last_coid_ms", 0)
    monkeypatch.setattr(alpaca.time, "time", lambda: _FROZEN_S)
    alpaca.make_client_order_id("live", "breakout_v1", "KOD")
    p = parse_coid(alpaca.make_client_order_id("live", "breakout_v1", "KOD"))
    assert p and (p["mode"], p["strategy"], p["ticker"], p["ms"]) == (
        "live", "breakout_v1", "KOD", 1795000000124)
