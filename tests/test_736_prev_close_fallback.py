"""#736 (2026-11-27): the morning after Thanksgiving Polygon's snapshot carried prevDay.c = 0 on up
to 3,482 of 13,253 rows (ordinary names: TTC, BG, UFPI) and the EP candidate build dropped every one
of them. A row with NO Polygon prev close is now filled from the KNOWN previous trading date — the
date-keyed Alpaca bar first, else our stored `mi_daily_closes` row for that same date, else it is
dropped and counted exactly as before. Bug fix: no EP rule, threshold or score changes.

Pins (each fails on the pre-#736 code, where every such row was dropped):
  (a) prevDay 0 + an Alpaca bar dated the previous trading day -> candidate, source alpaca;
  (b) prevDay 0, no Alpaca match, stored close for that date -> candidate, source stored;
  (c) prevDay 0 and only an OLDER-date close available -> still dropped (and counted);
  (d) a row WITH a Polygon prev close -> byte-identical candidate dict;
  (e) the stored-close load raising -> today's drop behaviour, the scan does not raise.
  Plus: the incident date itself (11-27, no date argument) resolves to 11-25, not the 11-26
  holiday; a filled row is never 'verified' by the bar it came from.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import sys
from datetime import date, datetime
from pathlib import Path
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.market_intelligence import collector
from agents.market_intelligence import db
from agents.market_intelligence import ep_detector

_ET = ZoneInfo("America/New_York")
SESSION_DATE = date(2026, 11, 27)     # Friday after Thanksgiving (the incident morning)
PREV_SESSION = date(2026, 11, 25)     # the real previous trading day (11-26 was the holiday)
OLDER_SESSION = date(2026, 11, 24)
PRE_OPEN = datetime(2026, 11, 27, 9, 25, 12, tzinfo=_ET)


def _bar_ts(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 0, 0, tzinfo=_ET)   # Alpaca daily bars: midnight ET


def _alpaca(close, d, vol=900_000):
    """Alpaca snapshot dict as collector.get_alpaca_snapshots_batch returns it, pre-open shape:
    daily_bar still holds the previous session, previous_daily_bar the one before."""
    return {"daily_bar_close": close, "daily_bar_ts": _bar_ts(d), "day_volume": vol,
            "prev_close": close * 0.98, "prev_daily_bar_ts": _bar_ts(OLDER_SESSION),
            "prev_daily_bar_volume": 700_000, "price": None}


def _snap(prev_close, price, prev_vol=500_000, today_vol=3_000_000):
    return {"prevDay": {"c": prev_close, "v": prev_vol},
            "min": {"c": price, "av": today_vol},
            "day": {"o": price, "v": today_vol},
            "lastTrade": {"p": price}}


@pytest.fixture(autouse=True)
def _fresh_fill_cache(monkeypatch):
    monkeypatch.setattr(ep_detector, "_prev_close_fill_state", {})
    monkeypatch.setattr(ep_detector, "_corp_action_date", None)
    monkeypatch.setattr(ep_detector, "_corp_action_set", None)


# ── the fill date ─────────────────────────────────────────────────────────────────────

def test_incident_morning_fill_date_is_the_real_previous_session_not_the_holiday():
    # the scan's own _prev_trade_date (last_trading_day) names 11-26 here — the holiday
    assert ep_detector._prev_close_fill_date(SESSION_DATE, None) == PREV_SESSION
    assert ep_detector._prev_close_fill_date(SESSION_DATE, "2026-11-25") == PREV_SESSION
    assert ep_detector._prev_close_fill_date(date(2026, 11, 25), None) == date(2026, 11, 24)


# ── the fill helper ───────────────────────────────────────────────────────────────────

def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _patch_sources(monkeypatch, *, alpaca=None, stored=None, stored_exc=None):
    seen = {"alpaca": [], "stored": []}

    async def _batch(tickers, **kw):
        seen["alpaca"].append(list(tickers))
        return {t: v for t, v in (alpaca or {}).items() if t in tickers}

    async def _stored(d, tickers):
        seen["stored"].append((d, list(tickers)))
        if stored_exc:
            raise stored_exc
        rows = (stored or {}).get(d, {})
        return [{"ticker": t, "close": c, "volume": v} for t, (c, v) in rows.items() if t in tickers]

    monkeypatch.setattr(collector, "get_alpaca_snapshots_batch", _batch)
    monkeypatch.setattr(ep_detector, "_load_stored_daily_closes", _stored)
    return seen


def test_a_alpaca_bar_dated_the_previous_session_fills_close_and_volume(monkeypatch):
    _patch_sources(monkeypatch, alpaca={"TTC": _alpaca(80.0, PREV_SESSION, vol=1_234_000)})
    rows = {"TTC": _snap(0, 90.0, prev_vol=0)}
    patched, counts = _run(ep_detector._fill_missing_prev_closes(rows, SESSION_DATE, PREV_SESSION))
    assert counts == {"alpaca": 1, "stored": 0}
    p = patched["TTC"]
    assert p["prevDay"]["c"] == 80.0 and p["prevDay"]["v"] == 1_234_000
    assert p[ep_detector._PREV_CLOSE_FILL_MARK] == ep_detector.PREV_CLOSE_FILL_SRC_ALPACA
    assert rows["TTC"]["prevDay"]["c"] == 0, "the shared snapshot row is never mutated"


def test_b_no_alpaca_match_falls_to_the_stored_close_for_that_date(monkeypatch):
    seen = _patch_sources(monkeypatch, alpaca={"BG": _alpaca(70.0, OLDER_SESSION)},
                          stored={PREV_SESSION: {"BG": (71.5, 2_000_000)}})
    rows = {"BG": _snap(0, 80.0, prev_vol=0)}
    patched, counts = _run(ep_detector._fill_missing_prev_closes(rows, SESSION_DATE, PREV_SESSION))
    assert counts == {"alpaca": 0, "stored": 1}
    assert patched["BG"]["prevDay"] == {"c": 71.5, "v": 2_000_000}
    assert patched["BG"][ep_detector._PREV_CLOSE_FILL_MARK] == ep_detector.PREV_CLOSE_FILL_SRC_STORED
    assert seen["stored"] == [(PREV_SESSION, ["BG"])], "one batched read, exactly that date"


def test_c_only_an_older_date_close_available_stays_dropped(monkeypatch):
    _patch_sources(monkeypatch, alpaca={"UFPI": _alpaca(100.0, OLDER_SESSION)},
                   stored={OLDER_SESSION: {"UFPI": (100.0, 1_000_000)}})
    rows = {"UFPI": _snap(0, 115.0, prev_vol=0)}
    patched, counts = _run(ep_detector._fill_missing_prev_closes(rows, SESSION_DATE, PREV_SESSION))
    assert patched == {} and counts == {"alpaca": 0, "stored": 0}


def test_a_close_with_no_known_volume_is_not_filled(monkeypatch):
    # never a silent volume-floor reject: an unknown volume keeps the counted drop
    _patch_sources(monkeypatch, alpaca={"TTC": _alpaca(80.0, PREV_SESSION, vol=None)},
                   stored={PREV_SESSION: {"TTC": (80.0, None)}})
    patched, _ = _run(ep_detector._fill_missing_prev_closes(
        {"TTC": _snap(0, 90.0, prev_vol=0)}, SESSION_DATE, PREV_SESSION))
    assert patched == {}


def test_e_stored_load_raising_fails_open_and_retries_a_capped_number_of_ticks(monkeypatch, caplog):
    seen = _patch_sources(monkeypatch, stored_exc=RuntimeError("pool exploded"))
    rows = {"BG": _snap(0, 80.0, prev_vol=0)}
    patched, counts = _run(ep_detector._fill_missing_prev_closes(rows, SESSION_DATE, PREV_SESSION))
    assert patched == {} and counts == {"alpaca": 0, "stored": 0}
    assert "stored-close stage failed" in caplog.text
    for _ in range(5):
        _run(ep_detector._fill_missing_prev_closes(rows, SESSION_DATE, PREV_SESSION))
    # a failed stage is retried, but only EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS times a morning —
    # an outage must not cost every ORB-window tick the stage timeout
    assert len(seen["stored"]) == ep_detector.EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS == 2
    # a new morning starts fresh
    _run(ep_detector._fill_missing_prev_closes(rows, date(2026, 11, 30), SESSION_DATE))
    assert len(seen["stored"]) == 3


def test_a_clean_answer_is_cached_for_the_morning(monkeypatch):
    seen = _patch_sources(monkeypatch, alpaca={"TTC": _alpaca(80.0, PREV_SESSION)})
    rows = {"TTC": _snap(0, 90.0, prev_vol=0), "NOPE": _snap(0, 9.0, prev_vol=0)}
    for _ in range(3):
        patched, counts = _run(ep_detector._fill_missing_prev_closes(rows, SESSION_DATE, PREV_SESSION))
        assert set(patched) == {"TTC"} and counts == {"alpaca": 1, "stored": 0}
    assert len(seen["alpaca"]) == 1 and len(seen["stored"]) == 1, "one fetch per morning"


def test_targets_are_only_rows_without_a_polygon_prev_close():
    snaps = {"HAS": _snap(50.0, 60.0), "ZERO": _snap(0, 60.0), "NOKEY": {"min": {"c": 5}},
             "AB.C": _snap(0, 6.0), "TOOLONG": _snap(0, 6.0), "BADPD": {"prevDay": None}}
    assert set(ep_detector._prev_close_fill_targets(snaps, set(), set())) == {"ZERO", "NOKEY"}


# ── (d) byte-identity on a Polygon row ───────────────────────────────────────────────

def test_d_snap_candidate_on_a_polygon_row_is_byte_identical_to_the_pre_736_shape():
    snap = _snap(50.0, 60.0)
    got = ep_detector._snap_candidate("HAS", snap, 50.0, 60.0, 20.0, {"HAS": 1_000_000.0}, 30)
    want = {"ticker": "HAS", "prev_close": 50.0, "current_price": 60.0, "gap_pct": 20.0,
            "today_volume": got["today_volume"], "prev_day_volume": 500_000, "adv": 1_000_000.0,
            "adv_source": "rs_universe", "rel_volume": got["rel_volume"],
            "projected_vol_multiple": got["projected_vol_multiple"], "gap_pct_delayed": 20.0,
            "price_source": "polygon_delayed"}
    assert got == want and list(got) == list(want)
    assert "prev_close_source" not in got


# ── run_ep_scan end to end on the incident morning ───────────────────────────────────

async def _drive(monkeypatch, snaps, *, alpaca=None, stored=None, stored_exc=None, fill=True,
                 splits=frozenset()):
    """One run_ep_scan, no date argument (as prod calls it), on 2026-11-27 pre-open. Captures the
    scan-log rows (one per candidate that reaches the graded loop) and the parse-drop audit."""
    from agents.market_intelligence import minute_volume as mv
    from tests.conftest import make_mock_pool

    scan_log, audits = [], []

    async def _toggle(name, env, default=True, **kw):
        return default

    async def _rvol(ticker, now_et, today_premkt_vol, today_session_vol):
        return {"anchor": "session", "rvol_at_time": 0.0, "baseline_n": mv.MIN_BASELINE_N_FOR_GATE,
                "today_cum_vol": int(today_session_vol), "baseline_mean": 1.0}

    async def _log_scan(rows):
        scan_log.extend(rows)

    async def _audit(event, *a, **k):
        audits.append((event, a))

    async def _noop(*a, **k):
        return None

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return PRE_OPEN.astimezone(tz) if tz else PRE_OPEN.replace(tzinfo=None)

    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=[])
    conn.fetchval = AsyncMock(return_value=None)
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock(return_value="INSERT 0 1")

    _patch_sources(monkeypatch, alpaca=alpaca, stored=stored, stored_exc=stored_exc)
    monkeypatch.setattr(collector, "get_splits_today",
                        AsyncMock(return_value=None if splits is None else set(splits)))
    if not fill:   # the pre-#736 path: nothing is ever filled
        monkeypatch.setattr(ep_detector, "_fill_missing_prev_closes",
                            AsyncMock(return_value=({}, {"alpaca": 0, "stored": 0})))
    monkeypatch.setattr(ep_detector, "get_snapshot_all", AsyncMock(return_value=snaps))
    monkeypatch.setattr(ep_detector, "get_latest_regime",
                        AsyncMock(return_value={"regime": "Bull", "ep_threshold": 70}))
    monkeypatch.setattr(ep_detector, "get_adv_map", AsyncMock(return_value={}))
    monkeypatch.setattr(ep_detector, "latest_complete_score_date", AsyncMock(return_value=None))
    monkeypatch.setattr(ep_detector, "get_volume_history", AsyncMock(return_value={}))
    monkeypatch.setattr(ep_detector, "get_volume_history_daily_closes", AsyncMock(return_value={}))
    monkeypatch.setattr(ep_detector, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(ep_detector, "get_runtime_toggle", _toggle)
    monkeypatch.setattr(ep_detector, "log_ep_scan_candidates", _log_scan)
    monkeypatch.setattr(ep_detector, "insert_ep_alert", _noop)
    monkeypatch.setattr(ep_detector, "log_audit_event", _audit)
    monkeypatch.setattr(ep_detector, "compute_rvol_at_time", _rvol)
    monkeypatch.setattr(ep_detector, "_compute_adv_from_polygon", AsyncMock(return_value=None))
    monkeypatch.setattr(ep_detector, "_rt_miss_watchdog", _noop)
    monkeypatch.setattr(ep_detector, "et_today", lambda: SESSION_DATE)
    monkeypatch.setattr(ep_detector, "datetime", _FrozenDatetime)
    monkeypatch.setattr(db, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(db, "get_active_themes", AsyncMock(return_value=[]))
    monkeypatch.setattr(db, "get_narrative_theme_candidates", AsyncMock(return_value=[]))
    monkeypatch.setattr(db, "get_holistic_judge_enabled", AsyncMock(return_value=False))
    monkeypatch.setattr(db, "get_composite_authority_enabled", AsyncMock(return_value=False))
    from agents.market_intelligence import universe_floor_shadow, catalyst_tier_shadow
    from agents.market_intelligence import ep_shortlist_shadow as esls
    monkeypatch.setattr(universe_floor_shadow, "record_universe_floor_shadow", AsyncMock(return_value=0))
    monkeypatch.setattr(esls, "record_ep_shortlist_shadow", AsyncMock(return_value=0))
    monkeypatch.setattr(catalyst_tier_shadow, "fetch_board_sectors", AsyncMock(return_value={}))
    from agents.market_intelligence import setup_class_classifier as _scc
    monkeypatch.setattr(_scc, "get_recent_upgrade_events", AsyncMock(return_value=[]))
    from agents.market_intelligence import lowcap_lane as lane
    monkeypatch.setattr(lane, "should_run", AsyncMock(return_value=False))

    ep_detector._catalyst_cache_date = None
    ep_detector._catalyst_cache = {}
    await ep_detector.run_ep_scan()
    for _ in range(5):
        pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
        if not pending:
            break
        await asyncio.gather(*pending, return_exceptions=True)
    return {r["ticker"]: r for r in scan_log}, audits


def _incident_snaps():
    snaps = {"HAS": _snap(50.0, 60.0)}                       # an ordinary Polygon row
    snaps["TTC"] = _snap(0, 96.0, prev_vol=0)                # (a) Alpaca dated 11-25
    snaps["BG"] = _snap(0, 88.0, prev_vol=0)                 # (b) stored 11-25
    snaps["UFPI"] = _snap(0, 130.0, prev_vol=0)              # (c) only an 11-24 close exists
    return snaps


_INCIDENT_ALPACA = {"TTC": _alpaca(80.0, PREV_SESSION), "UFPI": _alpaca(100.0, OLDER_SESSION)}
_INCIDENT_STORED = {PREV_SESSION: {"BG": (73.0, 2_000_000)},
                    OLDER_SESSION: {"UFPI": (100.0, 1_000_000)}}


@pytest.mark.asyncio
async def test_run_ep_scan_on_the_incident_morning_builds_the_filled_candidates(monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=ep_detector.logger.name)
    rows, _ = await _drive(monkeypatch, _incident_snaps(),
                           alpaca=_INCIDENT_ALPACA, stored=_INCIDENT_STORED)
    assert rows["TTC"]["prev_close"] == 80.0          # (a)
    assert rows["BG"]["prev_close"] == 73.0           # (b)
    assert "UFPI" not in rows                         # (c) older-date close never used
    assert "HAS" in rows
    line = [r.getMessage() for r in caplog.records if "candidate build dropped" in r.getMessage()]
    assert line and "1 with prev_close 0/missing" in line[0]
    assert "prev_close filled 2 (1 alpaca, 1 stored, date 2026-11-25)" in line[0]


@pytest.mark.asyncio
async def test_d_the_polygon_row_is_byte_identical_with_and_without_the_fill(monkeypatch):
    with_fill, _ = await _drive(monkeypatch, _incident_snaps(),
                                alpaca=_INCIDENT_ALPACA, stored=_INCIDENT_STORED)
    with monkeypatch.context() as m:
        without, _ = await _drive(m, _incident_snaps(), alpaca=_INCIDENT_ALPACA,
                                  stored=_INCIDENT_STORED, fill=False)
    assert set(without) == {"HAS"}, "pre-#736: every prevDay-0 row dropped"

    def _strip(r):
        # wall-clock stamps, and the two COHORT ranks (they move only because the filled names
        # now share the cohort — the row's own values must not move at all)
        r = copy.deepcopy(r)
        for k in ("seen_at", "created_at", "scan_ts", "rank_by_prescore", "rank_by_gap"):
            r.pop(k, None)
        return r
    assert _strip(with_fill["HAS"]) == _strip(without["HAS"])


@pytest.mark.asyncio
async def test_e_stored_load_raising_in_the_scan_keeps_todays_drop(monkeypatch):
    rows, _ = await _drive(monkeypatch, _incident_snaps(), alpaca={},
                           stored_exc=RuntimeError("pool exploded"))
    assert set(rows) == {"HAS"}


@pytest.mark.asyncio
async def test_a_split_effective_today_row_is_not_filled_and_stays_counted(monkeypatch, caplog):
    # a filled close is a RAW pre-split close; on a reverse-split ex-date it would mint a phantom
    # gap on the delayed path (no Q3, no split check) — so a split name keeps today's drop
    caplog.set_level(logging.INFO, logger=ep_detector.logger.name)
    rows, _ = await _drive(monkeypatch, _incident_snaps(), alpaca=_INCIDENT_ALPACA,
                           stored=_INCIDENT_STORED, splits={"TTC"})
    assert "TTC" not in rows
    assert rows["BG"]["prev_close"] == 73.0, "a non-split name still fills"
    line = [r.getMessage() for r in caplog.records if "candidate build dropped" in r.getMessage()]
    assert line and "2 with prev_close 0/missing" in line[0]


@pytest.mark.asyncio
async def test_an_unreadable_split_reference_skips_the_fill_for_the_tick(monkeypatch):
    rows, _ = await _drive(monkeypatch, _incident_snaps(), alpaca=_INCIDENT_ALPACA,
                           stored=_INCIDENT_STORED, splits=None)
    assert set(rows) == {"HAS"}


def test_a_failing_split_read_is_retried_on_at_most_the_capped_ticks(monkeypatch):
    calls = []
    st = ep_detector._prev_close_fill_state_for((SESSION_DATE, PREV_SESSION))

    async def _splits(d):
        calls.append(d)
        return None
    monkeypatch.setattr(collector, "get_splits_today", _splits)
    for _ in range(5):
        assert _run(ep_detector._prev_close_fill_split_holds(SESSION_DATE, st)) is None
    assert len(calls) == ep_detector.EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS


def test_the_retry_cap_is_ONE_counter_shared_by_the_split_read_and_the_fill_stages(monkeypatch, caplog):
    """#736 cleanup: one failed-tick counter. A failed split read and a failed fill stage draw on the SAME
    budget, and the 'skipped for the rest of the morning' warning is logged once, on the crossing tick."""
    calls = {"splits": 0}

    async def _splits(d):
        calls["splits"] += 1
        return None
    monkeypatch.setattr(collector, "get_splits_today", _splits)
    seen = _patch_sources(monkeypatch, stored_exc=RuntimeError("pool exploded"))
    st = ep_detector._prev_close_fill_state_for((SESSION_DATE, PREV_SESSION))
    rows = {"BG": _snap(0, 80.0, prev_vol=0)}
    # tick 1: the fill stage fails (failed=1); tick 2: the split read fails (failed=2 = the cap)
    _run(ep_detector._fill_missing_prev_closes(rows, SESSION_DATE, PREV_SESSION))
    assert st["failed"] == 1
    assert _run(ep_detector._prev_close_fill_split_holds(SESSION_DATE, st)) is None
    assert st["failed"] == 2 == ep_detector.EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS
    # capped: no further split read, no further stored read, no counter growth, no repeated warning
    for _ in range(4):
        assert _run(ep_detector._prev_close_fill_split_holds(SESSION_DATE, st)) is None
    assert calls["splits"] == 1 and len(seen["stored"]) == 1 and st["failed"] == 2
    crossing = [r for r in caplog.records if "stay on today's drop path" in r.getMessage()]
    assert len(crossing) == 1, "the cap-crossing warning is logged once, not every tick"


def test_a_filled_volume_comes_from_the_same_bar_as_the_close(monkeypatch):
    # prevDay.c 0 but prevDay.v set: Polygon's prevDay may be dated another day — never pair it
    _patch_sources(monkeypatch, alpaca={"TTC": _alpaca(80.0, PREV_SESSION, vol=1_234_000)},
                   stored={PREV_SESSION: {"BG": (71.5, 2_000_000)}})
    rows = {"TTC": _snap(0, 90.0, prev_vol=55_000), "BG": _snap(0, 80.0, prev_vol=66_000)}
    patched, _ = _run(ep_detector._fill_missing_prev_closes(rows, SESSION_DATE, PREV_SESSION))
    assert patched["TTC"]["prevDay"]["v"] == 1_234_000
    assert patched["BG"]["prevDay"]["v"] == 2_000_000


# ── a filled denominator is never verified by its own bar ────────────────────────────

@pytest.mark.asyncio
async def test_pass2_never_verifies_an_alpaca_filled_prev_close(monkeypatch):
    monkeypatch.setattr(ep_detector, "EP_RT_PASS2_ENABLED", True)

    async def _toggle(name, env, default=True, **kw):
        return default
    monkeypatch.setattr(ep_detector, "get_runtime_toggle", _toggle)
    monkeypatch.setattr(ep_detector, "log_audit_event", AsyncMock(return_value=None))
    sn = {**_alpaca(80.0, PREV_SESSION), "price": 96.0, "price_ts": PRE_OPEN}
    filled = ep_detector._snap_candidate(
        "TTC", {**_snap(80.0, 96.0), ep_detector._PREV_CLOSE_FILL_MARK:
                ep_detector.PREV_CLOSE_FILL_SRC_ALPACA}, 80.0, 96.0, 20.0, {}, None)
    plain = ep_detector._snap_candidate("HAS", _snap(80.0, 96.0), 80.0, 96.0, 20.0, {}, None)
    out = await ep_detector._apply_realtime_pass2(
        [filled, plain], PRE_OPEN, prev_trade_date=PREV_SESSION,
        snaps={"TTC": sn, "HAS": dict(sn)})
    by_t = {c["ticker"]: c for c in out}
    assert by_t["TTC"]["prev_close_source"] == ep_detector.PREV_CLOSE_FILL_SRC_ALPACA
    assert by_t["TTC"]["prev_close_verified"] is False
    assert by_t["HAS"]["prev_close_verified"] is True    # unchanged for a Polygon row


# ── telemetry (2026-11-28): one non-paging summary row per morning + the source on the scan-log row ──

@pytest.mark.asyncio
async def test_one_fill_summary_audit_row_with_counts_by_source_and_the_source_on_the_scan_row(monkeypatch):
    import json
    rows, audits = await _drive(monkeypatch, _incident_snaps(),
                                alpaca=_INCIDENT_ALPACA, stored=_INCIDENT_STORED)
    summ = [a for a in audits if a[0] == "ep_prev_close_fill_summary"]
    assert len(summ) == 1
    d = json.loads(summ[0][1][1])
    assert d["alpaca_ref"] == 1 and d["stored_daily_close"] == 1 and d["not_found"] == 1   # TTC / BG / UFPI
    assert d["fill_date"] == "2026-11-25" and d["n_unanswered"] == 0
    # the stored scan-log row names where a FILLED denominator came from; Polygon rows carry none
    assert rows["TTC"]["prev_close_source"] == ep_detector.PREV_CLOSE_FILL_SRC_ALPACA
    assert rows["BG"]["prev_close_source"] == ep_detector.PREV_CLOSE_FILL_SRC_STORED
    assert rows["HAS"]["prev_close_source"] is None


def test_the_summary_event_is_not_a_paging_event_and_the_scan_log_insert_persists_the_source():
    ev = "ep_prev_close_fill_summary"
    assert not ev.endswith("_error")            # the L1 silent_audit_error_window counts `*_error` rows only
    from pathlib import Path
    db_src = (Path(ep_detector.__file__).parent / "db.py").read_text()
    assert "ADD COLUMN IF NOT EXISTS prev_close_source TEXT" in db_src
    assert 'r.get("prev_close_source")' in db_src and "$40, $41)" in db_src


def test_the_summary_is_written_once_a_morning_even_across_ticks(monkeypatch):
    sent = []

    async def _audit(event, *a, **k):
        sent.append(event)
    monkeypatch.setattr(ep_detector, "log_audit_event", _audit)
    _patch_sources(monkeypatch, alpaca={"TTC": _alpaca(80.0, PREV_SESSION)})
    rows = {"TTC": _snap(0, 90.0, prev_vol=0)}

    async def _ticks():
        for _ in range(3):
            await ep_detector._fill_missing_prev_closes(rows, SESSION_DATE, PREV_SESSION)
            st = ep_detector._prev_close_fill_state_for((SESSION_DATE, PREV_SESSION))
            ep_detector._prev_close_fill_summary_once(st, rows, SESSION_DATE, PREV_SESSION)
        await asyncio.sleep(0)
    _run(_ticks())
    assert sent == ["ep_prev_close_fill_summary"]


@pytest.mark.asyncio
async def test_a_filled_row_killed_by_the_universe_floor_still_stores_its_prev_close_source(monkeypatch):
    """Review fix 1: the pre-candidate scan-log row builder (universe-floor / gap-floor / pass-2 drop)
    used to omit prev_close_source, storing a filled prev_close with a NULL source."""
    snaps = {"CHEAP": _snap(0, 4.2, prev_vol=0)}          # filled close $3.0 < the $5 floor, gap +40%
    rows, _ = await _drive(monkeypatch, snaps, alpaca={"CHEAP": _alpaca(3.0, PREV_SESSION)})
    assert rows["CHEAP"]["prev_close"] == 3.0
    assert rows["CHEAP"]["prev_close_source"] == ep_detector.PREV_CLOSE_FILL_SRC_ALPACA


@pytest.mark.asyncio
async def test_a_filled_row_below_the_gap_floor_stores_its_prev_close_source(monkeypatch):
    # filled $80 -> +7%: inside the capture band [EP_CAPTURE_GAP_FLOOR, MIN_GAP_PCT), so the row IS
    # captured (real-time pass 2 off — with it on both floors are 5.0 and the band is empty). The
    # old +2.5% row was below the capture floor too and the assert could never run (review S4).
    monkeypatch.setattr(ep_detector, "EP_RT_PASS2_ENABLED", False)
    assert ep_detector.EP_CAPTURE_GAP_FLOOR <= 7.0 < ep_detector.MIN_GAP_PCT
    snaps = {"FLAT": _snap(0, 85.6, prev_vol=0)}
    rows, _ = await _drive(monkeypatch, snaps, alpaca={"FLAT": _alpaca(80.0, PREV_SESSION)})
    assert "FLAT" in rows
    assert rows["FLAT"]["prev_close"] == 80.0
    assert rows["FLAT"]["prev_close_source"] == ep_detector.PREV_CLOSE_FILL_SRC_ALPACA


@pytest.mark.asyncio
async def test_a_filled_row_killed_by_the_volume_floor_still_stores_its_prev_close_source(monkeypatch):
    """Review N2: the VOLUME-floor site sets the source too (only the price-floor site was pinned)."""
    thin = ep_detector.MIN_PREV_DAY_VOLUME - 1
    snaps = {"THIN": _snap(0, 96.0, prev_vol=0)}          # filled $80 (above $5), +20%, thin D-1 volume
    rows, _ = await _drive(monkeypatch, snaps, alpaca={"THIN": _alpaca(80.0, PREV_SESSION, vol=thin)})
    assert rows["THIN"]["prev_close"] == 80.0
    assert rows["THIN"]["prev_close_source"] == ep_detector.PREV_CLOSE_FILL_SRC_ALPACA


def test_a_cap_crossed_by_the_split_read_keeps_the_fill_off_for_the_day(monkeypatch):
    """Review fix 2 (strict, as main): once the split read itself crosses the shared cap, a later
    successful split read does NOT switch the fill back on."""
    st = ep_detector._prev_close_fill_state_for((SESSION_DATE, PREV_SESSION))
    results = [None, None, {"XYZ"}]

    async def _splits(d):
        return results.pop(0)
    monkeypatch.setattr(collector, "get_splits_today", _splits)
    assert _run(ep_detector._prev_close_fill_split_holds(SESSION_DATE, st)) is None
    assert _run(ep_detector._prev_close_fill_split_holds(SESSION_DATE, st)) is None
    assert st["split_capped"] is True
    # another reader has since cached today's split set: WITHOUT the flag the gate
    # (`failed >= cap and _corp_action_date != today`) would let this call through and return it
    # (review N1 — with _corp_action_date None the old gate also returned None, pinning nothing)
    monkeypatch.setattr(ep_detector, "_corp_action_date", SESSION_DATE)
    monkeypatch.setattr(ep_detector, "_corp_action_set", {"XYZ"})
    assert _run(ep_detector._prev_close_fill_split_holds(SESSION_DATE, st)) is None
    assert results == [{"XYZ"}]                                                       # and was never read
    st["split_capped"] = False                    # the flag is what holds it: lift it -> the cached set
    assert _run(ep_detector._prev_close_fill_split_holds(SESSION_DATE, st)) == {"XYZ"}


@pytest.mark.asyncio
async def test_the_summary_is_also_written_on_the_capped_path_with_the_prefilter_target_count(monkeypatch):
    """Review fix 4: a morning whose fill was capped off by split-read failures still gets its row."""
    import json
    ep_detector._prev_close_fill_state_for((SESSION_DATE, PREV_SESSION))["failed"] = \
        ep_detector.EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS - 1
    rows, audits = await _drive(monkeypatch, _incident_snaps(), alpaca=_INCIDENT_ALPACA,
                                stored=_INCIDENT_STORED, splits=None)
    summ = [a for a in audits if a[0] == "ep_prev_close_fill_summary"]
    assert len(summ) == 1
    d = json.loads(summ[0][1][1])
    assert d["n_targets"] == 3 and d["n_unanswered"] == 3 and d["failed_ticks"] == \
        ep_detector.EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS


# ── review 2026-11-29: ONE budget for new tickers too (S1) + the summary row (S2) ────────────

def test_once_the_shared_cap_is_reached_a_new_ticker_is_marked_answered_without_a_fetch(monkeypatch):
    """S1: the cap was strict only for the split read. A ticker that first appears AFTER the cap
    is not fetched (no Alpaca call, no stored read) and stays on today's drop; a close already in
    the map is still applied."""
    seen = _patch_sources(monkeypatch, alpaca={"TTC": _alpaca(80.0, PREV_SESSION),
                                               "LATE": _alpaca(50.0, PREV_SESSION)})
    st = ep_detector._prev_close_fill_state_for((SESSION_DATE, PREV_SESSION))
    first = {"TTC": _snap(0, 90.0, prev_vol=0)}
    patched, _ = _run(ep_detector._fill_missing_prev_closes(first, SESSION_DATE, PREV_SESSION))
    assert set(patched) == {"TTC"} and len(seen["alpaca"]) == 1
    st["failed"] = ep_detector.EP_PREV_CLOSE_FILL_MAX_FAILED_TICKS          # the budget is spent
    later = {**first, "LATE": _snap(0, 60.0, prev_vol=0)}
    for _ in range(3):
        patched, counts = _run(ep_detector._fill_missing_prev_closes(later, SESSION_DATE, PREV_SESSION))
        assert set(patched) == {"TTC"} and counts == {"alpaca": 1, "stored": 0}
    assert len(seen["alpaca"]) == 1 and seen["stored"] == [], "no fetch after the cap"
    assert st["map"]["LATE"] is None
    # below the cap the same late ticker IS fetched (the check above is not vacuous)
    st2 = ep_detector._prev_close_fill_state_for((date(2026, 11, 30), SESSION_DATE))
    assert st2["failed"] == 0
    _run(ep_detector._fill_missing_prev_closes(later, date(2026, 11, 30), SESSION_DATE))
    assert len(seen["alpaca"]) == 2


@pytest.mark.asyncio
async def test_a_morning_with_no_missing_prev_close_still_writes_its_summary_row(monkeypatch):
    """S2: 'no targets' must be distinguishable from 'the fill never ran'."""
    import json
    _, audits = await _drive(monkeypatch, {"HAS": _snap(50.0, 60.0), "TOO": _snap(40.0, 41.0)})
    summ = [a for a in audits if a[0] == "ep_prev_close_fill_summary"]
    assert len(summ) == 1
    d = json.loads(summ[0][1][1])
    assert d["n_targets"] == 0 and d["n_snapshots"] == 2 and d["n_unanswered"] == 0
    assert d["alpaca_ref"] == d["stored_daily_close"] == d["not_found"] == 0
    assert d["fill_date"] == "2026-11-25"
    # a second tick the same morning writes no second row, and does not resolve the date again
    assert ep_detector._prev_close_fill_summary_written(SESSION_DATE) is True
    _, audits2 = await _drive(monkeypatch, {"HAS": _snap(50.0, 60.0)})
    assert not [a for a in audits2 if a[0] == "ep_prev_close_fill_summary"]


@pytest.mark.asyncio
async def test_an_empty_snapshot_writes_no_summary_row(monkeypatch):
    _, audits = await _drive(monkeypatch, {})
    assert not [a for a in audits if a[0] == "ep_prev_close_fill_summary"]
    assert ep_detector._prev_close_fill_summary_written(SESSION_DATE) is False


@pytest.mark.asyncio
async def test_a_morning_whose_only_targets_are_split_day_names_still_writes_its_row(monkeypatch):
    import json
    snaps = {"HAS": _snap(50.0, 60.0), "TTC": _snap(0, 96.0, prev_vol=0)}
    _, audits = await _drive(monkeypatch, snaps, alpaca=_INCIDENT_ALPACA, splits={"TTC"})
    summ = [a for a in audits if a[0] == "ep_prev_close_fill_summary"]
    assert len(summ) == 1
    d = json.loads(summ[0][1][1])
    assert d["n_targets"] == 0 and d["n_split_held"] == 1


def test_the_summary_is_marked_done_only_after_its_write_succeeded_and_a_failed_write_is_retried(monkeypatch):
    """S2: summary_done used to be set BEFORE the fire-and-forget write, so a failed write lost the
    morning's row for good. log_audit_event returns False when it swallowed a failure."""
    results = [False, False, True]
    sent = []

    async def _audit(event, *a, **k):
        sent.append(event)
        return results.pop(0)
    monkeypatch.setattr(ep_detector, "log_audit_event", _audit)
    _patch_sources(monkeypatch, alpaca={"TTC": _alpaca(80.0, PREV_SESSION)})
    rows = {"TTC": _snap(0, 90.0, prev_vol=0)}

    async def _ticks():
        await ep_detector._fill_missing_prev_closes(rows, SESSION_DATE, PREV_SESSION)
        st = ep_detector._prev_close_fill_state_for((SESSION_DATE, PREV_SESSION))
        seen = []
        for _ in range(5):
            ep_detector._prev_close_fill_summary_once(st, rows, SESSION_DATE, PREV_SESSION)
            ep_detector._prev_close_fill_summary_once(st, rows, SESSION_DATE, PREV_SESSION)  # same tick
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            seen.append((st["summary_done"], st["summary_inflight"]))
        return seen
    seen = _run(_ticks())
    assert sent == ["ep_prev_close_fill_summary"] * 3          # two failures, then the one that landed
    assert seen == [(False, False), (False, False), (True, False), (True, False), (True, False)]


def test_a_summary_write_that_keeps_failing_stops_after_a_bounded_number_of_tries(monkeypatch):
    sent = []

    async def _audit(event, *a, **k):
        sent.append(event)
        return False
    monkeypatch.setattr(ep_detector, "log_audit_event", _audit)
    st = ep_detector._prev_close_fill_state_for((SESSION_DATE, PREV_SESSION))

    async def _ticks():
        for _ in range(8):
            ep_detector._prev_close_fill_summary_once(st, {}, SESSION_DATE, PREV_SESSION)
            await asyncio.sleep(0)
            await asyncio.sleep(0)
    _run(_ticks())
    assert len(sent) == ep_detector._PREV_CLOSE_FILL_SUMMARY_MAX_TRIES == 3
    assert st["summary_done"] is False


def test_a_summary_write_finishing_after_the_morning_changed_does_not_mark_the_new_morning(monkeypatch):
    gate = asyncio.Event()

    async def _audit(event, *a, **k):
        await gate.wait()
        return True
    monkeypatch.setattr(ep_detector, "log_audit_event", _audit)

    async def _go():
        st = ep_detector._prev_close_fill_state_for((SESSION_DATE, PREV_SESSION))
        ep_detector._prev_close_fill_summary_once(st, {}, SESSION_DATE, PREV_SESSION)
        await asyncio.sleep(0)
        nxt = ep_detector._prev_close_fill_state_for((date(2026, 11, 30), SESSION_DATE))   # same dict, cleared
        gate.set()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return nxt
    nxt = _run(_go())
    assert nxt["summary_done"] is False and nxt["summary_inflight"] is False


# ── 2026-11-29: the §2.1 cross-check date uses the exchange calendar (his "go with rec") ──

def test_cross_check_date_post_holiday_names_the_real_previous_session():
    from agents.market_intelligence.ep_detector import _cross_check_prev_date
    # Fri after Thanksgiving: the old weekends-only walk named Thu 11-26 (the holiday).
    assert _cross_check_prev_date(date(2026, 11, 27), None) == date(2026, 11, 25)
    # Tue after Labor Day.
    assert _cross_check_prev_date(date(2026, 9, 8), None) == date(2026, 9, 4)


def test_cross_check_date_unchanged_on_every_ordinary_morning():
    """WOULD-FAIL-IF the new date ever differs from the old weekends-only walk on a morning whose
    previous weekday was a trading day."""
    from datetime import timedelta
    from shared.dates import last_trading_day
    from agents.market_intelligence.ep_detector import _cross_check_prev_date
    from agents.market_intelligence.trading_calendar import get_market_status
    d, checked = date(2025, 1, 2), 0
    while d <= date(2026, 12, 31):
        if get_market_status(d).is_trading_day:
            old = last_trading_day(d - timedelta(days=1))
            if get_market_status(old).is_trading_day:
                assert _cross_check_prev_date(d, None) == old, d
                checked += 1
        d += timedelta(days=1)
    assert checked > 450


def test_cross_check_date_explicit_prev_close_date_wins():
    from agents.market_intelligence.ep_detector import _cross_check_prev_date
    assert _cross_check_prev_date(date(2026, 11, 27), "2026-11-20") == date(2026, 11, 20)
    # prev_close_date == today is ignored (the old rule too)
    assert _cross_check_prev_date(date(2026, 11, 30), "2026-11-30") == date(2026, 11, 27)
