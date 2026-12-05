"""#794 — the 0.25xADR retry chain (2026-12-05). SHADOW ONLY: these tests pin that the
chain re-arms off the 0.25 leg's OWN trail-arm stop-out (never the incumbent's), stops at 3
attempts, fetches day-0 minutes whenever an attempt's own stop is touched on its fire day,
and leaves every pre-#794 write path unchanged. Module-level db functions are replaced by a
small in-memory store so every assertion checks VALUES computed from the bars.
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.market_intelligence import db as dbmod
from agents.market_intelligence import delayed_entry_shadow as des
from tests.test_delayed_entry_shadow import _b5, _daily, _member, _wire

_EP = date(2026, 8, 24)            # Monday — the EP day (low 9.8 / close 11.0 / high 12.0)
_TUE, _WED, _THU, _FRI = (date(2026, 8, 25), date(2026, 8, 26), date(2026, 8, 27),
                          date(2026, 8, 28))
_ADR = 0.8                          # EP-anchored ADR$ -> the 0.25 stop sits 0.20 under entry


def _pre_ep_window():
    days = des._trading_days(_EP - timedelta(days=45), _EP - timedelta(days=1))[-25:]
    return [_daily(d, 10.0, 10.1, 9.9, 10.0) for d in days]


def _undercut_reclaim(m0=570):
    """A fresh undercut of the EP low 9.8 then a 5-min close back above it (buy 9.9),
    then a post-fire bar that touches 9.65 — under the 0.25 stop 9.70, above 9.50."""
    return [_b5(m0, 9.85, 9.9, 9.6, 9.7), _b5(m0 + 5, 9.7, 9.95, 9.7, 9.9),
            _b5(m0 + 10, 9.9, 9.92, 9.65, 9.75)]


# every session Tue-Fri: undercut, reclaim at 9.9, stop-out of the tight stop the same day
_WINDOW = _pre_ep_window() + [
    _daily(_EP, 10.5, 12.0, 9.8, 11.0, 5_000_000),
    _daily(_TUE, 9.85, 9.95, 9.6, 9.75),
    _daily(_WED, 9.85, 9.95, 9.6, 9.75),
    _daily(_THU, 9.85, 9.95, 9.6, 9.75),
    _daily(_FRI, 9.85, 9.95, 9.6, 9.75),
]
_MINUTES = {d: _undercut_reclaim() for d in (_TUE, _WED, _THU, _FRI)}


def _first_trigger(**over):
    """The reentry_shape='first' ep_low_reclaim trigger the chain seeds from: Tuesday's
    9:35 reclaim at 9.9, incumbent stop = the undercut low 9.6, 0.25 stop 9.7."""
    t = {"id": 41, "ticker": "TST", "ep_date": _EP, "rung": "ep_low_reclaim",
         "reentry_shape": "first", "fire_date": _TUE, "fire_minute_et": 575,
         "resolution": "minute_5", "entry_price": 9.9, "stop_price": 9.6,
         "ep_adr20_dollar": _ADR, "stop_price_025": 9.9 - 0.25 * _ADR,
         "day_high": 9.95, "day_low": 9.6, "day_close": 9.75,
         "prior_missing_sessions": 0,
         "gap_day_low": 9.8, "gap_day_close": 11.0, "gap_day_high": 12.0,
         "outcome": None}
    t.update(over)
    return t


class _Store:
    """In-memory mi_delayed_entry_chain + the trigger rows the seed/heads reads join."""

    def __init__(self, triggers):
        self.triggers = {t["id"]: t for t in triggers}
        self.rows = []
        self.fetches = []

    def install(self, monkeypatch, minutes_by_day):
        async def _seeds():
            have = {r["campaign_trigger_id"] for r in self.rows if r["attempt_no"] == 1}
            return [dict(t) for t in self.triggers.values()
                    if t["reentry_shape"] == "first" and t["rung"] == "ep_low_reclaim"
                    and t.get("stop_price_025") is not None
                    and t.get("ep_adr20_dollar") is not None and t["id"] not in have]

        async def _insert(row):
            key = (row["campaign_trigger_id"], row["chain_arm"], row["attempt_no"])
            assert 1 <= row["attempt_no"] <= 3                      # the schema CHECK
            if any((r["campaign_trigger_id"], r["chain_arm"], r["attempt_no"]) == key
                   for r in self.rows):
                return False
            r = {c: row.get(c) for c in dbmod._DELAYED_CHAIN_INSERT_COLS}
            r.update({"id": 900 + len(self.rows), "outcome": None, "chain_next": None})
            self.rows.append(r)
            return True

        async def _settle(row_id, fields):
            r = next(x for x in self.rows if x["id"] == row_id)
            if r["outcome"] is not None:
                return False
            r.update({c: fields.get(c) for c in dbmod._DELAYED_CHAIN_SETTLE_COLS})
            return True

        async def _next(row_id, status):
            r = next(x for x in self.rows if x["id"] == row_id)
            if r["chain_next"] is not None or r["outcome"] is None:
                return False
            r["chain_next"] = status
            return True

        async def _open():
            return [dict(r) for r in self.rows if r["outcome"] is None]

        async def _heads():
            out = []
            for r in self.rows:
                if r["outcome"] is not None and r["chain_next"] is None:
                    t = self.triggers[r["campaign_trigger_id"]]
                    out.append({**r, "gap_day_low": t["gap_day_low"],
                                "gap_day_close": t["gap_day_close"],
                                "gap_day_high": t["gap_day_high"]})
            return out

        async def _minutes(ticker, day):
            self.fetches.append(day)
            return list(minutes_by_day.get(day, []))

        monkeypatch.setattr(des, "get_delayed_entry_chain_seeds", _seeds)
        monkeypatch.setattr(des, "insert_delayed_entry_chain_attempt", _insert)
        monkeypatch.setattr(des, "settle_delayed_entry_chain_attempt", _settle)
        monkeypatch.setattr(des, "set_delayed_entry_chain_next", _next)
        monkeypatch.setattr(des, "get_delayed_entry_chain_open", _open)
        monkeypatch.setattr(des, "get_delayed_entry_chain_heads", _heads)
        monkeypatch.setattr(des, "_fetch_minute_5", _minutes)

    def chain(self, trig_id=41):
        return sorted((r for r in self.rows if r["campaign_trigger_id"] == trig_id),
                      key=lambda r: r["attempt_no"])


def _run(monkeypatch, *, triggers, window=_WINDOW, minutes=_MINUTES, today=_FRI):
    watch, trig_writes, audits = _wire(monkeypatch, member=_member(session_idx=20),
                                       window=window, minute_bars=[])

    async def _no_lane(min_ep, lane_sessions):
        return []

    monkeypatch.setattr(des, "get_delayed_entry_open_lane", _no_lane)
    store = _Store(triggers)
    store.install(monkeypatch, minutes)
    return store, trig_writes


# ── pure pieces ──────────────────────────────────────────────────────────────────────


def test_chain_next_after_rearms_only_on_a_trail_stop_with_attempts_left():
    assert des.chain_next_after(1, "stop") is None
    assert des.chain_next_after(2, "stop") is None
    assert des.chain_next_after(3, "stop") == "capped"
    assert des.chain_next_after(1, "trail_exit") == "exit"
    assert des.chain_next_after(1, "time_exit") == "exit"
    assert des.chain_next_after(2, "unscoreable") == "unscoreable"


def test_either_policy_takes_the_earliest_fire_and_a_tie_goes_to_same_pattern():
    same = {"shape": des.SHAPE_SAME, "fire_date": _THU}
    newh = {"shape": des.SHAPE_NEWHIGH, "fire_date": _WED}
    assert des.pick_reentry([same, newh]) == (newh, False)
    tie_same = {"shape": des.SHAPE_SAME, "fire_date": _WED}
    assert des.pick_reentry([newh, tie_same]) == (tie_same, True)
    assert des.pick_reentry([None]) == (None, False)


def test_level_touch_is_derived_only_from_a_contiguous_series():
    bars = [_b5(570, 10, 10.2, 9.9, 10.1), _b5(575, 10.1, 10.6, 10.0, 10.5)]
    assert des.locate_level_touch(bars, 10.5) == 575
    holed = [_b5(570, 10, 10.2, 9.9, 10.1), _b5(585, 10.1, 10.6, 10.0, 10.5)]
    assert des.locate_level_touch(holed, 10.5) is None       # hole -> daily-grade, pess
    late_open = [_b5(575, 10.1, 10.6, 10.0, 10.5)]
    assert des.locate_level_touch(late_open, 10.5) is None   # must start at 9:30
    assert des.locate_level_touch([], 10.5) is None


# ── the chain ────────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_chain_arms_off_the_025_stop_out_and_stops_at_three(monkeypatch):
    """The incumbent (stop 9.6) is NEVER hit — every post-fire low is 9.65 — while the
    0.25 stop (9.7) is hit on every fire day. The chain must re-arm off the 0.25 leg's
    own stop-out (a re-entry the trigger table can never record: its re-entry pass keys
    off the incumbent's stop), re-enter on the next session's fresh undercut-and-reclaim,
    and stop at attempt 3 even though Friday offers a fourth identical setup."""
    store, trig_writes = _run(monkeypatch, triggers=[_first_trigger()])
    out = await des.run_delayed_entry_shadow(_FRI)
    chain = store.chain()
    assert [r["attempt_no"] for r in chain] == [1, 2, 3]
    assert [r["fire_date"] for r in chain] == [_TUE, _WED, _THU]
    assert [r["reentry_shape"] for r in chain] == ["first", "same_pattern", "same_pattern"]
    for r in chain:
        assert r["entry_price"] == 9.9
        assert r["stop_price"] == pytest.approx(9.9 - 0.25 * _ADR)
        assert r["stop_width_pct"] == pytest.approx(0.2 / 9.9 * 100)
        assert r["outcome_trail"] == "stop" and r["realized_r_trail"] == -1.0
        assert r["stop_hit_date"] == r["fire_date"]            # day-0 stop-out
        assert r["day0_minutes_fetched"] is True
        assert r["chain_version"] == des.CHAIN_VERSION and r["chain_arm"] == "trail"
    assert chain[1]["prior_chain_id"] == chain[0]["id"]
    assert chain[2]["prior_chain_id"] == chain[1]["id"]
    assert [r["chain_next"] for r in chain] == ["reentered", "reentered", "capped"]
    assert out["chain_seeded"] == 1 and out["chain_attempts"] == 2
    assert out["chain_settled"] == 3 and out["errors"] == 0
    # SHADOW: the chain never writes the trigger table
    assert trig_writes == []


@pytest.mark.asyncio
async def test_chain_does_not_arm_off_an_incumbent_only_stop_out(monkeypatch):
    """The 0.25 stop is WIDER than the incumbent here (entry 9.9, incumbent 9.8, 0.25
    stop 9.7 — it happens on ~9 of 23 fires): post-fire lows of 9.75 stop the incumbent
    but never the 0.25 leg, which stays open. The trigger row even says outcome='stop'
    — and the chain must still write no attempt 2."""
    minutes = {d: [_b5(570, 9.85, 9.9, 9.6, 9.7), _b5(575, 9.7, 9.95, 9.7, 9.9),
                   _b5(580, 9.9, 9.92, 9.75, 9.8)] for d in (_TUE, _WED, _THU, _FRI)}
    window = _pre_ep_window() + [_daily(_EP, 10.5, 12.0, 9.8, 11.0, 5_000_000),
                                 _daily(_TUE, 9.85, 9.95, 9.6, 9.8)] + [
        _daily(d, 9.85, 9.95, 9.75, 9.8) for d in (_WED, _THU, _FRI)]
    trig = _first_trigger(stop_price=9.8, outcome="stop", stop_hit_date=_TUE)
    store, _ = _run(monkeypatch, triggers=[trig], window=window, minutes=minutes)
    out = await des.run_delayed_entry_shadow(_FRI)
    (only,) = store.chain()
    assert only["attempt_no"] == 1 and only["outcome"] is None     # still in its hold
    assert out["chain_attempts"] == 0 and out["chain_abstained"] == 1


@pytest.mark.asyncio
async def test_a_trail_exit_ends_the_campaign_even_when_m_none_stops_later(monkeypatch):
    """The arms diverge: the fire-day close is under the SMA trail (trail exits on day 0
    at +0.25R) and Wednesday's low takes out the 0.25 stop for M-none. A harvest is not
    a shake-out: the chain ends 'exit' and records no re-entry despite Wednesday's and
    Thursday's fresh undercut-and-reclaims."""
    minutes = {_TUE: [_b5(570, 9.85, 9.9, 9.6, 9.7), _b5(575, 9.7, 9.95, 9.7, 9.9),
                      _b5(580, 9.9, 9.96, 9.8, 9.95)],
               _WED: _undercut_reclaim(), _THU: _undercut_reclaim()}
    window = _pre_ep_window() + [
        _daily(_EP, 10.5, 12.0, 9.8, 11.0, 5_000_000),
        _daily(_TUE, 9.85, 9.96, 9.6, 9.95),       # close 9.95 < the ~10.0 SMA trail
        _daily(_WED, 9.85, 9.95, 9.6, 9.75),       # low 9.6 <= 9.7: M-none stops
        _daily(_THU, 9.85, 9.95, 9.6, 9.75),
    ]
    trig = _first_trigger(day_high=9.96, day_close=9.95)
    store, _ = _run(monkeypatch, triggers=[trig], window=window,
                    minutes=minutes, today=_THU)
    await des.run_delayed_entry_shadow(_THU)
    (only,) = store.chain()
    assert only["outcome"] == "stop" and only["outcome_trail"] == "trail_exit"
    assert only["realized_r_trail"] == pytest.approx((9.95 - 9.9) / 0.2)
    assert only["chain_next"] == "exit"


@pytest.mark.asyncio
async def test_day0_minutes_are_fetched_when_the_025_stop_is_touched_and_abstain_if_absent(
        monkeypatch):
    """The censoring hole (DFTX/ERO/SRRK/CIFR/ACN/SMCI): the fire-day low reached the
    0.25 stop but not the incumbent's. The chain FETCHES the fire day's minutes (one
    call, the fire day); an empty fetch abstains — never a daily-bar verdict — and the
    row stays open for the next run."""
    store, _ = _run(monkeypatch, triggers=[_first_trigger()], minutes={}, today=_TUE)
    out = await des.run_delayed_entry_shadow(_TUE)
    (only,) = store.chain()
    assert store.fetches == [_TUE] and out["chain_day0_fetched"] == 1
    assert only["outcome"] is None and out["chain_abstained"] == 1


@pytest.mark.asyncio
async def test_no_minute_fetch_when_the_fire_day_never_reached_the_025_stop(monkeypatch):
    window = _pre_ep_window() + [_daily(_EP, 10.5, 12.0, 9.8, 11.0, 5_000_000),
                                 _daily(_TUE, 9.85, 9.95, 9.75, 9.9)]
    trig = _first_trigger(day_low=9.75, stop_price=9.75)
    store, _ = _run(monkeypatch, triggers=[trig], window=window, minutes={}, today=_TUE)
    out = await des.run_delayed_entry_shadow(_TUE)
    assert store.fetches == [] and out["chain_day0_fetched"] == 0


@pytest.mark.asyncio
async def test_the_chain_seeds_only_ep_low_reclaim_first_attempts_with_a_025_stop(
        monkeypatch):
    others = [_first_trigger(id=50, rung="ep_close_reclaim"),
              _first_trigger(id=51, reentry_shape="same_pattern"),
              _first_trigger(id=52, stop_price_025=None, ep_adr20_dollar=None)]
    store, _ = _run(monkeypatch, triggers=others)
    out = await des.run_delayed_entry_shadow(_FRI)
    assert store.rows == [] and out["chain_seeded"] == 0


@pytest.mark.asyncio
async def test_a_chain_failure_never_costs_the_run(monkeypatch):
    store, _ = _run(monkeypatch, triggers=[_first_trigger()])

    async def _boom():
        raise RuntimeError("chain read failed")

    monkeypatch.setattr(des, "get_delayed_entry_chain_seeds", _boom)
    monkeypatch.setattr(des, "get_delayed_entry_chain_open", _boom)
    out = await des.run_delayed_entry_shadow(_FRI)
    assert out["errors"] == 2                     # counted + audited, run completes


# ── the narrow #616 amendment: the 0.25 leg's day-0 fetch on the variant pass ────────


def _pending_row(**over):
    """An incumbent-SETTLED ep_low_reclaim row whose day-0 low (9.6) reached the 0.25
    stop (9.7) and the 0.75/1.00 stops' neighbourhood is untouched; no day-0 cache."""
    r = {"id": 77, "ticker": "TST", "ep_date": _EP, "rung": "ep_low_reclaim",
         "fire_date": _TUE, "fire_minute_et": 575, "resolution": "minute_5",
         "entry_price": 9.9, "day_high": 9.95, "day_low": 9.6, "day_close": 9.75,
         "ep_adr20_n": 20, "stop_price_025": 9.7, "stop_price_075": 9.3,
         "stop_price_100": 9.1, "outcome_025": None, "outcome_075": None,
         "outcome_100": None, "day0_resolved": None, "day0_post_low": None,
         "day0_post_high": None}
    r.update(over)
    return r


async def _variant_run(monkeypatch, pending, minutes):
    _wire(monkeypatch, member=_member(session_idx=20), window=_WINDOW, minute_bars=[])
    writes, fetches = [], []

    async def _pending():
        return [dict(pending)]

    async def _vsettle(row_id, sfx, fields):
        writes.append((sfx, dict(fields)))
        return True

    async def _day0(row_id, lo, hi):
        raise AssertionError("the #794 fetch must never write the shared day-0 cache")

    async def _minutes(ticker, day):
        fetches.append(day)
        return list(minutes.get(day, []))

    async def _no_lane(min_ep, lane_sessions):
        return []

    monkeypatch.setattr(des, "get_delayed_entry_open_lane", _no_lane)
    monkeypatch.setattr(des, "get_delayed_entry_variant_pending", _pending)
    monkeypatch.setattr(des, "settle_delayed_entry_trigger_variant", _vsettle)
    monkeypatch.setattr(des, "record_delayed_entry_trigger_day0", _day0)
    monkeypatch.setattr(des, "_fetch_minute_5", _minutes)
    out = await des.run_delayed_entry_shadow(_FRI)
    return out, writes, fetches


@pytest.mark.asyncio
async def test_variant_pass_settles_the_025_leg_from_fetched_minutes_and_075_100_unchanged(
        monkeypatch):
    """With the fetch the 0.25 leg settles (a post-fire 9.65 touch -> day-0 stop);
    the 0.75/1.00 legs write EXACTLY what they write when no minutes exist at all."""
    out_f, with_fetch, fetches = await _variant_run(
        monkeypatch, _pending_row(), {_TUE: _undercut_reclaim()})
    assert fetches == [_TUE] and out_f["variant_day0_fetched"] == 1
    got = dict(with_fetch)
    assert got["025"]["outcome"] == "stop" and got["025"]["realized_r_trail"] == -1.0

    monkeypatch.undo()
    out_n, without, _ = await _variant_run(monkeypatch, _pending_row(), {})
    assert "025" not in dict(without)                       # empty fetch: abstains as before
    assert [w for w in with_fetch if w[0] != "025"] == without


@pytest.mark.asyncio
async def test_variant_pass_never_fetches_for_other_rungs_or_an_untouched_025_stop(
        monkeypatch):
    for row in (_pending_row(rung="ep_close_reclaim"),
                _pending_row(day_low=9.75),                    # 0.25 stop never reached
                _pending_row(fire_minute_et=None, resolution="daily"),
                _pending_row(outcome_025="stop"),
                _pending_row(day0_resolved=True, day0_post_low=9.8, day0_post_high=9.9)):
        out, _, fetches = await _variant_run(monkeypatch, row, {_TUE: _undercut_reclaim()})
        assert fetches == [] and out["variant_day0_fetched"] == 0, row
        monkeypatch.undo()


# ── mechanical pins ──────────────────────────────────────────────────────────────────


def test_schema_caps_the_chain_and_the_writes_are_guarded():
    src = Path(dbmod.__file__).read_text()
    assert "CREATE TABLE IF NOT EXISTS mi_delayed_entry_chain (" in src
    assert "CHECK (attempt_no BETWEEN 1 AND 3)" in src
    assert "ON mi_delayed_entry_chain(campaign_trigger_id, chain_arm, attempt_no)" in src
    assert "ON CONFLICT (campaign_trigger_id, chain_arm, attempt_no) DO NOTHING" in \
        dbmod.DELAYED_CHAIN_INSERT_SQL
    assert dbmod.DELAYED_CHAIN_SETTLE_SQL.endswith("WHERE id = $1 AND outcome IS NULL")
    assert "chain_next IS NULL AND outcome IS NOT NULL" in dbmod.DELAYED_CHAIN_NEXT_SQL
    assert des.CHAIN_MAX_ATTEMPTS == 3 and des.CHAIN_STOP_MULT == 0.25
    for sql in (dbmod.DELAYED_CHAIN_INSERT_SQL, dbmod.DELAYED_CHAIN_SETTLE_SQL,
                dbmod.DELAYED_CHAIN_NEXT_SQL):
        assert "mi_delayed_entry_trigger" not in sql and "mi_live" not in sql


def test_chain_writes_are_registered_with_the_deploy_prepare_gate():
    """The deploy gate PREPAREs every registered statement against prod — the chain's
    three writes must be in the list it walks (the real statements, not copies)."""
    from scripts import preflight_db_updates as pf
    registered = {sql for _label, sql in pf.SHADOW_WRITER_STATEMENTS}
    for sql in (dbmod.DELAYED_CHAIN_INSERT_SQL, dbmod.DELAYED_CHAIN_SETTLE_SQL,
                dbmod.DELAYED_CHAIN_NEXT_SQL):
        assert sql in registered


def test_the_chain_imports_nothing_from_broker():
    src = Path(des.__file__).read_text()
    assert "from agents.market_intelligence.broker" not in src
    assert "import broker" not in src
