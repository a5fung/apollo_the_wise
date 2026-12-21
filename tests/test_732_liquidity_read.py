"""#732 — the liquidity block beside market breadth (agents/market_intelligence/liquidity_read.py). Offline.

1. REPRODUCTION: the production code, run the reference script's way (no publication lag), gives the numbers the
   11-22 reference read printed for 2026-11-20 (scripts/probes/_liquidity_1122/current_read_2026-11-22.txt) on the
   same inputs (tests/fixtures/liquidity_1122/ = the reference's own input files, closes only). The two places the
   production rule departs from the reference script are pinned by name, not hidden.
2. PRODUCTION mode (the prereg's publication lags): what moves, and that today's read does not.
3. The rules one at a time: lags + freshness, the turn rule, the caution state.
4. FAIL-SAFE: a failed or stale source = that leg "unavailable"; no source at all = an "unavailable" block; the
   command exits non-zero with EMPTY stdout. (That the breadth FILE still ships is tested by behaviour on the real
   shell script: tests/test_719_export_breadth_sql.py, "#732: the liquidity block's splice".)
5. DISPLAY ONLY: nothing imports this module (derived by walking the repo, never hand-listed).
"""
from __future__ import annotations

import ast
import asyncio
import json
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from agents.market_intelligence import liquidity_read as L

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / "tests" / "fixtures" / "liquidity_1122"
REF = REPO / "scripts" / "probes" / "_liquidity_1122" / "current_read_2026-11-22.txt"
ET = ZoneInfo("America/New_York")


def _inputs(**drop) -> L.Inputs:
    adj = pd.read_csv(FIX / "etf_closes_all.csv", index_col=0, parse_dates=True)
    raw = pd.read_csv(FIX / "etf_closes_raw.csv", index_col=0, parse_dates=True)
    fred = {i: L.parse_fred_csv((FIX / f"{i}.csv").read_text()) for i in L.FRED_IDS}
    for t in drop.get("tickers", ()):
        adj = adj.drop(columns=t)
    for s in drop.get("fred", ()):
        fred.pop(s)
    return L.Inputs(adj=adj, raw=raw, fred=fred)


@pytest.fixture(scope="module")
def ref_text() -> str:
    return REF.read_text()


@pytest.fixture(scope="module")
def ref_block():
    return L.build_block(_inputs(), lags=L.NO_LAGS)


@pytest.fixture(scope="module")
def ref_series():
    return L.compute(_inputs(), L.NO_LAGS)


@pytest.fixture(scope="module")
def prod_block():
    return L.build_block(_inputs(), generated_at=datetime(2026, 11, 20, 18, 30, tzinfo=ET))


# reference row label -> leg id (the reference prints its own short names)
REF_ROWS = {"C3 Baa spread": "C3", "F1 net liquidity": "F1", "F2 funds rate": "F2", "R1 10y real yield": "R1",
            "R2 2y yield": "R2", "D1 dollar (UUP)": "D1", "M1 gold/silver": "M1", "M2 copper/gold": "M2",
            "K1 small/large": "K1", "K5 spec growth": "K5"}


def _ref_legs(text: str) -> dict[str, tuple[str, str, int, str]]:
    out = {}
    for label, lid in REF_ROWS.items():
        m = re.search(re.escape(label) + r"\s+(TIGHT|easy|flat)\s+since (\d{4}-\d\d-\d\d) \(\s*(\d+)\)\s+(\w+)", text)
        assert m, f"reference row not found: {label}"
        out[lid] = (m.group(1).lower(), m.group(2), int(m.group(3)), m.group(4))
    return out


# ───────────────────────────────────────────────────────────────── 1. reproduction of the 11-20 reference read
def test_reference_is_as_of_the_fixture_last_session(ref_text, ref_block):
    assert "AS OF 2026-11-20" in ref_text
    assert ref_block["as_of"] == "2026-11-20" and ref_block["status"] == "ok" and ref_block["unavailable"] == []


@pytest.mark.parametrize("lid", L.LEG_IDS)
def test_every_leg_row_matches_the_reference(lid, ref_text, ref_block):
    trend, since, n, fast = _ref_legs(ref_text)[lid]
    leg = next(l for l in ref_block["legs"] if l["id"] == lid)
    assert (leg["trend"], leg["trend_since"], leg["trend_sessions"], leg["fast"]) == (trend, since, n, fast)


def test_group_count_and_score_match_the_reference(ref_text, ref_block):
    m = re.search(r"GROUPS TIGHT \(channel score > 0\): (\d) of (\d); score S = ([+-][\d.]+)", ref_text)
    assert (ref_block["groups_tight"]["n"], ref_block["groups_tight"]["of"]) == (int(m.group(1)), int(m.group(2)))
    assert ref_block["score"] == float(m.group(3))
    assert sum(g["tight"] for g in ref_block["groups"]) == int(m.group(1))


def test_score_series_is_the_composites_last_126_sessions_ending_on_score(ref_block, ref_series):
    """Display-only history for the dashboard chart: the SAME composite `S` the scalar `score` is cut from, nothing
    re-derived. The last element is `score`; every element is that session's S."""
    ss = ref_block["score_series"]
    assert len(ss) == L.SCORE_SERIES_SESSIONS == 126
    assert ss[-1] == {"date": ref_block["as_of"], "score": ref_block["score"]}
    dates = [x["date"] for x in ss]
    assert dates == sorted(dates) and len(set(dates)) == 126
    S = ref_series.S
    for x in (ss[0], ss[60], ss[-1]):
        assert x["score"] == round(float(S.loc[x["date"]]), 2)


def test_caution_and_composite_trend_match_the_reference(ref_text, ref_block):
    m = re.search(r"composite state .*: (\w+) since (\d{4}-\d\d-\d\d)", ref_text)
    assert m.group(1) == "Draining"
    c = ref_block["caution"]
    assert c["on"] is True and c["since"] == m.group(2) and c["text"] == "Caution — liquidity draining"
    m = re.search(r"composite trend \(20d vs 50d of S\): (\w+) since (\d{4}-\d\d-\d\d)", ref_text)
    assert m.group(1) == "tightening"          # the block says "tight": the legs' own word, and no "easing" ever
    assert (ref_block["composite_trend"]["direction"], ref_block["composite_trend"]["since"]) == ("tight", m.group(2))


# The reference script left Draining / Easing on ONE close back inside the exit line; the rule run 2 judged (prereg
# §4.3, scripts/probes/_liquidity_1122/r2_03_composite_w0_w1.py) needs THREE closes. Production ships the judged rule.
# These are the only month-end rows where the two differ on the reference inputs.
STATE_DEPARTURES = {"2026-05-29": ("Neutral", "E"), "2026-09-30": ("Neutral", "D")}


def test_month_end_history_matches_the_reference(ref_text, ref_series):
    rows = re.findall(r"^\s+(\d{4}-\d\d-\d\d)\s+S ([+-][\d.]+)\s+(\w+)(?:\s+groups tight (\d))?", ref_text, re.M)
    assert len(rows) == 16
    word = {"Draining": "D", "Neutral": "N", "Easing": "E"}
    seen = {}
    for d, s, state, nt in rows:
        ts = pd.Timestamp(d)
        assert round(float(ref_series.S[ts]), 1) == float(s), d
        if nt:
            assert int(ref_series.n_tight[ts]) == int(nt), d
        if ref_series.state[ts] != word[state]:
            seen[d] = (state, ref_series.state[ts])
    assert seen == STATE_DEPARTURES


def test_seed_tiles_hy_spread_and_net_liquidity_match_the_reference(ref_text, ref_block):
    m = re.search(r"SEED JNK .*: ([\d.]+)  vs 20d ([\d.]+)  vs 50d ([\d.]+)  20d slope ([+-][\d.]+)/wk  "
                  r"1-month change ([+-][\d.]+)%", ref_text)
    j = ref_block["seeds"]["jnk"]
    assert [j["latest"], j["ma20"], j["ma50"], j["ma20_slope_wk"], j["chg_1m_pct"]] == [float(x) for x in m.groups()]
    assert (j["vs_ma20"], j["vs_ma50"], j["ma20_vs_ma50"]) == ("below", "below", "below")
    m = re.search(r"SEED gold/silver .*: ([\d.]+)  vs 20d ([\d.]+)  vs 50d ([\d.]+)  1-month change ([+-][\d.]+)%",
                  ref_text)
    g = ref_block["seeds"]["gold_silver"]
    ref = [float(x) for x in m.groups()]       # the reference prints the ETF price ratio; we show the spot ratio
    assert g["chg_1m_pct"] == ref[3]           # a constant scale leaves the percent change alone
    for got, r in zip((g["latest"], g["ma20"], g["ma50"]), ref[:3]):
        assert abs(got - r * L.GS_SPOT_FACTOR) < 0.06
    m = re.search(r"HY spread: ([\d.]+)%  1 month ago ([\d.]+)%  3 months ago ([\d.]+)%", ref_text)
    h = ref_block["hy_spread"]
    assert [h["latest"], h["month_ago"], h["three_months_ago"]] == [float(x) for x in m.groups()]
    m = re.search(r"Net liquidity: \$([\d.]+)T  3 months ago \$([\d.]+)T", ref_text)
    nl = ref_block["net_liquidity_tn"]
    assert [nl["latest"], nl["three_months_ago"]] == [float(x) for x in m.groups()]


# ───────────────────────────────────────────────────────────────── 2. production mode (publication lags applied)
def test_lags_leave_the_market_price_legs_and_todays_read_unchanged(ref_block, prod_block):
    for lid in ("D1", "M1", "M2", "K1", "K5"):          # Alpaca legs: same day, no lag
        a, b = (next(l for l in blk["legs"] if l["id"] == lid) for blk in (ref_block, prod_block))
        assert a == b
    for key in ("as_of", "groups", "score", "caution", "seeds", "net_liquidity_tn", "status"):
        assert prod_block[key] == ref_block[key], key
    assert prod_block["groups_tight"] == {"n": 3, "of": 6, "n_20d_ago": 3, "chg_20d": 0}
    assert [(l["id"], l["trend"]) for l in prod_block["legs"]] == [(l["id"], l["trend"]) for l in ref_block["legs"]]


def test_lags_move_the_fed_series_legs_to_the_session_the_value_was_published(prod_block):
    """A Treasury / Fed value is known the NEXT session, so those legs change side one session later than in the
    reference read; net liquidity (Wednesday level usable Friday) two sessions later on this change."""
    got = {l["id"]: (l["trend"], l["trend_since"], l["trend_sessions"]) for l in prod_block["legs"]}
    assert got["C3"] == ("tight", "2026-11-10", 8)
    assert got["F1"] == ("tight", "2026-11-10", 8)
    assert got["F2"] == ("tight", "2026-07-10", 94)
    assert got["R1"] == ("easy", "2026-11-10", 8)
    assert got["R2"] == ("easy", "2026-11-10", 8)
    assert prod_block["composite_trend"] == {"direction": "tight", "since": "2026-11-03", "sessions": 13}
    hy = prod_block["hy_spread"]
    assert {k: hy[k] for k in ("latest", "obs_date", "month_ago", "chg_1m")} == {
        "latest": 3.52, "obs_date": "2026-11-19", "month_ago": 3.27, "chg_1m": 0.25}


def test_leg_turns_and_composite_turn_markers(prod_block):
    turn = {l["id"]: l["turn"] for l in prod_block["legs"]}
    # K1 changed side on 11-16 and 11-20 is its 5th session there: the turn is confirmed today, dated today
    assert turn["K1"] == {"date": "2026-11-20", "to": "easy", "sessions": 0}
    assert turn["D1"] == {"date": "2026-09-30", "to": "tight", "sessions": 37}
    # C3 changed side 11-10: confirmed on its 5th session, 11-16
    assert turn["C3"] == {"date": "2026-11-16", "to": "tight", "sessions": 4}
    assert prod_block["composite_turns"] == [
        {"date": "2026-06-25", "to": "tight", "sessions": 104},
        {"date": "2026-09-23", "to": "easy", "sessions": 42},
        {"date": "2026-11-09", "to": "tight", "sessions": 9}]
    lo = pd.Timestamp(prod_block["as_of"]) - pd.Timedelta(days=200)
    assert all(pd.Timestamp(t["date"]) > lo for t in prod_block["composite_turns"])


def test_three_legs_and_the_count_recomputed_independently():
    """A second route (pandas rolling means on the fixture, no production helper) for 3 legs + the count."""
    adj = pd.read_csv(FIX / "etf_closes_all.csv", index_col=0, parse_dates=True)
    b = L.build_block(_inputs())
    for lid, x in (("D1", adj["UUP"]), ("M1", adj["GLD"] / adj["SLV"]), ("K5", -(adj["ARKK"] / adj["QQQ"]))):
        sg = np.sign(x.rolling(20).mean() - x.rolling(50).mean()).dropna()
        first = sg[sg != sg.shift()].index[-1]
        leg = next(l for l in b["legs"] if l["id"] == lid)
        assert leg["trend"] == {1: "tight", -1: "easy"}[int(sg.iloc[-1])]
        assert leg["trend_since"] == first.date().isoformat()
        assert leg["trend_sessions"] == int((sg.index > first).sum())
    score = {g["key"]: g["score"] for g in b["groups"]}
    votes = {l["id"]: {"tight": 1, "easy": -1, "flat": 0}[l["trend"]] for l in b["legs"]}
    for g, _ in L.GROUPS:
        mine = [votes[l[0]] for l in L.LEGS if l[2] == g]
        assert score[g] == round(sum(mine) / len(mine), 2)
    assert b["groups_tight"]["n"] == sum(v > 0 for v in score.values()) == 3
    assert b["score"] == sum(score.values())


def test_the_block_is_labelled_and_carries_no_state_word(prod_block):
    assert prod_block["label"] == "context, not validated"
    text = json.dumps(prod_block)
    for banned in ("Neutral", "Easing", "easing", "neutral", '"state"', "bottom", "Bottom", '"top"', "early marker"):
        assert banned not in text, banned
    assert "state" not in prod_block and all("state" not in l for l in prod_block["legs"])
    assert prod_block["caution"]["history"] == L.CAUTION_HISTORY and "33% of 730" in L.CAUTION_HISTORY
    assert prod_block["generated_at"] == "2026-11-20T18:30:00 ET"
    json.dumps(prod_block, allow_nan=False)
    assert len(text) < 25_000      # was 12_000 (6.0k before per-leg raw; raw series add ~9.8k); 20_000 before score_series (+~4.4k, 2026-12-16)


def test_no_caution_when_the_composite_is_not_draining():
    inp = _inputs()
    cut = pd.Timestamp("2026-06-30")          # the reference's month-end row: S +0.0, not draining
    inp.adj, inp.raw = inp.adj[inp.adj.index <= cut], inp.raw[inp.raw.index <= cut]
    inp.fred = {k: v[v.index <= cut] for k, v in inp.fred.items()}
    b = L.build_block(inp)
    assert b["as_of"] == "2026-06-30" and b["caution"] == {"on": False}
    assert "Caution" not in json.dumps({k: v for k, v in b.items() if k != "definitions"})


def test_history_start_is_fixed_not_rolling():
    assert L.HISTORY_START == date(2025, 6, 2)
    assert L.build_block(_inputs())["history_start"] == "2025-06-02"


# ───────────────────────────────────────────────────────────────── 3. the rules one at a time
def _grid(*days):
    return pd.DatetimeIndex([pd.Timestamp(d) for d in days])


def test_a_daily_fed_series_is_usable_only_the_next_session():
    s = pd.Series([1.0, 2.0, 3.0], index=pd.to_datetime(["2026-11-17", "2026-11-18", "2026-11-19"]))
    g = _grid("2026-11-18", "2026-11-19", "2026-11-20", "2026-11-23")
    val, fresh, obs = L.fred_on_grid(s, g, *L.PREREG_LAGS["DGS2"])
    assert list(val) == [1.0, 2.0, 3.0, 3.0] and fresh.all()
    assert pd.Timestamp(obs[-1]) == pd.Timestamp("2026-11-19")
    val, _, _ = L.fred_on_grid(s, g, *L.PREREG_LAGS["RRPONTSYD"])          # same day
    assert list(val) == [2.0, 3.0, 3.0, 3.0]


def test_the_fed_balance_sheet_wednesday_level_is_usable_on_friday():
    s = pd.Series([10.0, 20.0], index=pd.to_datetime(["2026-11-11", "2026-11-18"]))      # Wednesdays
    g = _grid("2026-11-18", "2026-11-19", "2026-11-20")
    val, fresh, _ = L.fred_on_grid(s, g, *L.PREREG_LAGS["WALCL"])
    assert list(val) == [10.0, 10.0, 20.0] and fresh.all()


def test_a_value_older_than_the_freshness_limit_is_stale():
    s = pd.Series([1.0], index=pd.to_datetime(["2026-11-10"]))
    g = _grid("2026-11-17", "2026-11-18")
    _, fresh, _ = L.fred_on_grid(s, g, *L.PREREG_LAGS["DFF"])               # 7 calendar days
    assert list(fresh) == [True, False]
    _, fresh, _ = L.fred_on_grid(s, _grid("2026-11-24", "2026-11-25"), *L.PREREG_LAGS["WALCL"])   # 14
    assert list(fresh) == [True, False]


def test_turn_rule_needs_five_sessions_and_ties_carry():
    nan = float("nan")
    s = np.array([1] * 5 + [-1] * 4 + [1] * 3 + [-1, -1, 0, nan, -1, -1], float)
    #            start=+1    4 only: no turn        -1 held 5 counting the carried tie and gap -> turn at the 5th
    tl, conf = L.turns(s)
    assert tl == [(16, -1)] and conf == -1
    assert L.turns(np.array([1, 1, 1, 1, 1, 1, 1], float)) == ([], 1)        # a starting direction is not a turn
    assert L.turns(np.array([nan, 0, nan])) == ([], None)


def test_draining_needs_three_closes_in_and_three_closes_out():
    S = np.array([0, 2, 2, 1.5, 2, 2, 2, 1, 1.5, 1, 1, 2, 1, 1, 1], float)
    st = "".join(L.draining_series(S))
    #            0  2  2  1.5 2  2  2  1  1.5 1  1  2  1  1  1
    assert st == "NNNNNNDDDDDDDDN"[:len(S)]
    assert "".join(L.draining_series(np.array([-2, -2, -2, 2, 2, 2], float))) == "NNEEED"   # a direct flip
    assert list(L.draining_series(np.array([np.nan, np.nan, 2, 2, 2], float))) == ["", "", "N", "N", "D"]


def test_exact_tie_is_flat_not_a_side():
    a = np.full(60, 3.88)
    assert list(L._side(L._ma(a, 20), L._ma(a, 50))[49:]) == [0.0] * 11
    assert np.isnan(L._side(L._ma(a, 20), L._ma(a, 50))[:49]).all()


# ───────────────────────────────────────────────────────────────── 4. fail-safe
def test_a_failed_fred_series_marks_only_its_leg_unavailable():
    b = L.build_block(_inputs(fred=("DFII10",)))
    assert b["status"] == "partial" and b["unavailable"] == ["R1"]
    r1 = next(l for l in b["legs"] if l["id"] == "R1")
    assert r1 == {"id": "R1", "name": "10-year real yield", "group": "rates", "tight_when": "real yield rising",
                  "status": "unavailable", "reason": "source failed: DFII10"}
    assert sum(l["status"] == "ok" for l in b["legs"]) == 9
    # the missing leg votes 0 and STAYS in its group's mean (never re-weighted over the legs present): R2 easy -> -0.5
    assert next(g for g in b["groups"] if g["key"] == "rates")["score"] == -0.5
    json.dumps(b, allow_nan=False)


def test_one_part_of_net_liquidity_missing_makes_the_leg_unavailable():
    b = L.build_block(_inputs(fred=("WTREGEN",)))
    assert b["unavailable"] == ["F1"] and b["net_liquidity_tn"] is None


def test_a_missing_ticker_marks_every_leg_that_needs_it():
    b = L.build_block(_inputs(tickers=("GLD",)))
    assert b["unavailable"] == ["M1", "M2"]
    assert all("GLD" in l["reason"] for l in b["legs"] if l["id"] in ("M1", "M2"))
    assert b["seeds"]["jnk"] is not None            # the raw-price tiles come from their own fetch


def test_a_stale_source_is_unavailable_not_shown_as_current():
    inp = _inputs()
    inp.fred["DGS2"] = inp.fred["DGS2"][inp.fred["DGS2"].index <= pd.Timestamp("2026-11-05")]
    b = L.build_block(inp)
    assert b["unavailable"] == ["R2"]
    assert next(l for l in b["legs"] if l["id"] == "R2")["reason"].startswith("stale")


def test_the_hy_spread_and_seed_tiles_fail_on_their_own():
    inp = _inputs(fred=("BAMLH0A0HYM2",))
    inp.raw = None
    b = L.build_block(inp)
    assert b["hy_spread"] is None and b["seeds"] == {"jnk": None, "gold_silver": None}
    assert b["status"] == "ok" and b["groups_tight"]["n"] == 3      # no voting leg was touched


def test_no_bars_at_all_is_an_unavailable_block_not_an_exception():
    b = L.build_block(L.Inputs(adj=None, raw=None, fred={}, errors={"alpaca_adj": "Alpaca returned no daily bars"}))
    assert b["status"] == "unavailable" and "legs" not in b and b["label"] == "context, not validated"
    assert L.build_block(L.Inputs(adj=pd.DataFrame(), raw=None))["status"] == "unavailable"


def test_everything_from_fred_failing_still_builds_a_block():
    inp = _inputs(fred=L.FRED_IDS)
    b = L.build_block(inp)
    assert b["unavailable"] == ["C3", "F1", "F2", "R1", "R2"] and b["hy_spread"] is None
    assert b["groups_tight"]["of"] == 6


def test_collect_inputs_records_each_failed_source_and_never_raises(monkeypatch):
    import httpx

    async def no_bars(tickers, start, end, adjustment="all", **_):
        if adjustment == "raw":
            raise RuntimeError("boom")
        assert start.tzinfo is not None and end.tzinfo is not None
        return {"SPY": [(date(2026, 11, 19), 1.0), (date(2026, 11, 20), 2.0)]}

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url, params=None):
            if params["id"] == "DFF":
                return httpx.Response(200, text="observation_date,DFF\n2026-11-19,3.88\n",
                                      request=httpx.Request("GET", url))
            raise httpx.ConnectError("no network in tests")

    monkeypatch.setattr(L, "fetch_daily_closes", no_bars)
    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    inp = asyncio.run(L.collect_inputs(datetime(2026, 11, 20, 18, 30, tzinfo=ET)))
    assert list(inp.adj.columns) == ["SPY"] and len(inp.adj) == 2 and inp.raw is None
    assert list(inp.fred) == ["DFF"]
    assert "alpaca_raw" in inp.errors and "fred_BAA10Y" in inp.errors and "fred_DFF" not in inp.errors
    b = L.build_block(inp)                                   # two sessions of one ticker: still a block, no crash
    assert b["status"] == "partial" and len(b["unavailable"]) == 10 and b["caution"] is None


FAKE_KEY = "fakekey0123456789abcdef"


def _json_resp(url, obs, status=200):
    import httpx
    return httpx.Response(status, json={"observations": obs}, request=httpx.Request("GET", url))


def test_fred_api_path_with_key_parses_values_and_dot_gaps(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", f"  {FAKE_KEY} ")
    seen = {}

    class C:
        async def get(self, url, params=None):
            seen["url"], seen["params"] = url, params
            return _json_resp(url, [{"date": "2026-11-20", "value": "3.9"}, {"date": "2026-11-19", "value": "."},
                                    {"date": "2026-11-18", "value": "3.8"}])
    s = asyncio.run(L._fetch_fred(C(), "DFF", date(2025, 1, 1), date(2026, 11, 20)))
    assert seen["url"] == "https://api.stlouisfed.org/fred/series/observations"
    assert seen["params"] == {"series_id": "DFF", "observation_start": "2025-01-01",
                              "observation_end": "2026-11-20", "file_type": "json", "api_key": FAKE_KEY}
    assert list(s.values) == [3.8, 3.9] and s.index.is_monotonic_increasing
    assert s.index[0] == pd.Timestamp("2026-11-18")


def test_fred_api_error_redacts_the_key(monkeypatch):
    import httpx
    monkeypatch.setenv("FRED_API_KEY", FAKE_KEY)

    class C:
        async def get(self, url, params=None):
            full = f"{url}?series_id=DFF&api_key={FAKE_KEY}"
            return httpx.Response(403, text="no", request=httpx.Request("GET", full))
    with pytest.raises(Exception) as ei:
        asyncio.run(L._fetch_fred(C(), "DFF", date(2025, 1, 1), date(2026, 11, 20)))
    msg = str(ei.value)
    assert FAKE_KEY not in msg and "***" in msg and "403" in msg
    assert ei.value.__cause__ is None and ei.value.__context__ is None


def test_fred_without_key_still_uses_the_csv_path(monkeypatch):
    import httpx
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    seen = {}

    class C:
        async def get(self, url, params=None):
            seen["url"], seen["params"] = url, params
            return httpx.Response(200, text="observation_date,DFF\n2026-11-19,3.88\n",
                                  request=httpx.Request("GET", url))
    s = asyncio.run(L._fetch_fred(C(), "DFF", date(2025, 1, 1), date(2026, 11, 20)))
    assert seen["url"].endswith("fredgraph.csv") and seen["params"]["id"] == "DFF" and "api_key" not in seen["params"]
    assert list(s.values) == [3.88]


def test_collect_inputs_errors_entry_carries_no_key(monkeypatch):
    import httpx
    monkeypatch.setenv("FRED_API_KEY", FAKE_KEY)

    async def bars(tickers, start, end, adjustment="all", **_):
        return {}

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url, params=None):
            if params["series_id"] == "DFF":
                return _json_resp(url, [{"date": "2026-11-19", "value": "3.88"}])
            if params["series_id"] == "DGS2":     # a raw (unredacted) exception carrying the key, as a transport error does
                raise httpx.ConnectError(f"cannot reach {url}?api_key={FAKE_KEY}")
            return httpx.Response(403, text="x", request=httpx.Request("GET", f"{url}?api_key={FAKE_KEY}"))

    monkeypatch.setattr(L, "fetch_daily_closes", bars)
    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    inp = asyncio.run(L.collect_inputs(datetime(2026, 11, 20, 18, 30, tzinfo=ET)))
    assert list(inp.fred) == ["DFF"]
    blob = json.dumps(inp.errors)
    assert FAKE_KEY not in blob and "***" in blob and "403" in inp.errors["fred_BAA10Y"]
    # backstop: the errors-dict site redacts even an exception whose text carries the key
    assert FAKE_KEY not in L.redact_secret(f"ConnectError: x?api_key={FAKE_KEY}&y=1")
    assert FAKE_KEY not in L.redact_secret(f"bare {FAKE_KEY} here")


def test_the_command_fails_closed_with_empty_stdout():
    async def boom(now_et):
        raise RuntimeError("alpaca down")

    code, out, err = L.run_cli(["--splice"], '{"version": 1}\n', collect=boom)
    assert code == 1 and out == "" and "FAILED" in err
    for bad in ("", "not json", "[1, 2]", '{"liquidity": {}}', '{"a": 1}\n\n', '{"a": 1} \n'):
        async def ok(now_et):
            return _inputs()
        code, out, _ = L.run_cli(["--splice"], bad, collect=ok)
        assert code == 1 and out == "", bad


def test_the_command_splices_the_block_without_touching_the_breadth_bytes():
    async def ok(now_et):
        assert now_et.tzinfo is not None
        return _inputs()

    breadth = '{"version": 1, "as_of": "2026-11-20",  "odd  spacing": [1,2,  3], "definitions": {"a": "é"} \t}\n'
    code, out, err = L.run_cli(["--splice"], breadth, collect=ok)
    assert code == 0 and err == ""
    # the nightly script's own check: the first (bytes - 2) bytes of the export are the first bytes of the output
    assert out.encode().startswith(breadth.encode()[:-2]) and out.endswith("}\n")
    assert len(out.encode()) > len(breadth.encode()) and '"liquidity":' in out
    assert L.splice('{"a": 1}', {"x": 1}) == '{"a": 1,"liquidity":{"x":1}}\n'        # no trailing newline is fine too
    doc = json.loads(out)
    assert list(doc)[-1] == "liquidity" and doc["liquidity"]["groups_tight"]["n"] == 3
    assert {k: v for k, v in doc.items() if k != "liquidity"} == json.loads(breadth)
    assert doc["liquidity"]["generated_at"].endswith(" ET")


def test_a_hung_fetch_thread_cannot_keep_the_process_alive():
    """A fetch stuck in an executor thread (alpaca-py has no HTTP timeout): asyncio.run() would join that thread, so
    only the watchdog ends the process. Real process, real exit: code 1, nothing on stdout, well inside the block."""
    import subprocess
    import sys
    import time
    code = (
        "import asyncio, time\n"
        "from agents.market_intelligence import liquidity_read as L\n"
        "async def stuck(now_et):\n"
        "    return await asyncio.get_running_loop().run_in_executor(None, time.sleep, 60)\n"
        "L.collect_inputs = stuck\n"
        "L.RUN_TIMEOUT_S = 1.0\n"
        "L.WATCHDOG_S = 3.0\n"
        "L.main(['--splice'])\n")
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO, input='{"version": 1}\n', capture_output=True,
                       text=True, timeout=45)
    assert r.returncode == 1 and r.stdout == ""
    assert time.monotonic() - t0 < 30


def test_todays_unfinished_bar_is_dropped_before_the_close():
    df = pd.DataFrame({"SPY": [1.0, 2.0]}, index=pd.to_datetime(["2026-11-19", "2026-11-20"]))
    assert len(L.drop_unfinished_session(df, datetime(2026, 11, 20, 13, 0, tzinfo=ET))) == 1
    assert len(L.drop_unfinished_session(df, datetime(2026, 11, 20, 18, 30, tzinfo=ET))) == 2
    assert len(L.drop_unfinished_session(df, datetime(2026, 11, 21, 9, 0, tzinfo=ET))) == 2


def test_the_bar_reader_returns_nothing_without_credentials(monkeypatch):
    for k in ("ALPACA_PAPER_API_KEY", "ALPACA_API_KEY", "ALPACA_PAPER_SECRET_KEY", "ALPACA_SECRET_KEY"):
        monkeypatch.delenv(k, raising=False)
    s = datetime(2025, 6, 2, tzinfo=ET)
    assert asyncio.run(L.fetch_daily_closes(["SPY"], s, s)) == {}
    assert asyncio.run(L.fetch_daily_closes([], s, s)) == {}


# ───────────────────────────────────────────────────────────────── 5. display only: nothing imports it
_SKIP_DIRS = {".git", ".claude", "node_modules", "__pycache__", ".venv", "venv", "tests"}
ALLOWED_IMPORTERS: set[str] = set()      # the nightly export runs it as `python -m`; no Python module may import it
ALLOWED_MENTIONS = {"agents/market_intelligence/liquidity_read.py"}


def _py_files():
    for p in REPO.rglob("*.py"):
        rel = p.relative_to(REPO)
        if not _SKIP_DIRS.intersection(rel.parts):
            yield rel.as_posix(), p


def test_no_module_imports_the_liquidity_read():
    """Display only (THE LINE): the population is DERIVED — every .py in the repo outside tests/ — and the importers
    found must equal the allowlist. A textual sweep backs the AST walk so an importlib / string import is seen too."""
    importers, mentions, n = set(), set(), 0
    for rel, p in _py_files():
        n += 1
        src = p.read_text(errors="replace")
        if "liquidity_read" not in src:
            continue
        mentions.add(rel)
        for node in ast.walk(ast.parse(src)):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [f"{node.module or ''}.{a.name}" for a in node.names] + [node.module or ""]
            if any("liquidity_read" in x for x in names):
                importers.add(rel)
    assert n > 300 and "agents/market_intelligence/collector.py" in dict(_py_files())    # the walk saw the repo
    assert "agents/market_intelligence/liquidity_read.py" in mentions                    # ... and can see the name
    assert importers == ALLOWED_IMPORTERS
    assert mentions == ALLOWED_MENTIONS, f"new mention(s) of liquidity_read: {sorted(mentions - ALLOWED_MENTIONS)}"


def test_importing_the_module_loads_no_other_apollo_module():
    """Behaviour, in a fresh interpreter: the display read pulls in no trade, broker, regime or scheduler code."""
    import subprocess
    import sys
    code = ("import sys, agents.market_intelligence.liquidity_read\n"
            "print(sorted(m for m in sys.modules if m.split('.')[0] in "
            "('agents', 'core', 'shared', 'channels', 'broker')))")
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == str(["agents", "agents.market_intelligence",
                                    "agents.market_intelligence.liquidity_read"])


def test_the_deploy_stays_market_agent_only():
    """collector.py is loaded by the execution service; this feature must not need that service redeployed."""
    loaded = (REPO / "scripts" / "exec_loaded_modules.txt").read_text().split()
    assert "agents/market_intelligence/collector.py" in loaded          # why the reader is not in the collector
    assert "agents/market_intelligence/liquidity_read.py" not in loaded


def test_every_leg_has_the_sources_it_reads():
    assert set(L.NEEDS) == set(L.LEG_IDS)
    known = set(L.FRED_IDS) | set(L.ADJ_TICKERS)
    assert all(v and set(v) <= known for v in L.NEEDS.values())


# ───────────────────────────────────────────────────────────────── 5. per-leg raw (natural units)
def test_every_ok_leg_carries_raw_in_natural_units(prod_block):
    inp = _inputs()
    grid = L.session_grid(inp.adj)
    dff = L.fred_on_grid(inp.fred["DFF"], grid, *L.PREREG_LAGS["DFF"])[0]
    legs = {l["id"]: l for l in prod_block["legs"]}
    for lid, l in legs.items():
        assert l["status"] == "ok"
        r = l["raw"]
        assert set(r) == {"unit", "nd", "latest", "ma20", "ma50", "series", "ma50_series", "series_start"}
        assert 0 < len(r["series"]) <= 63 and len(r["series"]) == len(r["ma50_series"])
        assert r["series"][-1] == r["latest"]
    assert legs["F2"]["raw"]["latest"] == round(float(dff[-1]), 2)
    assert legs["M2"]["raw"]["latest"] > 0 and legs["K1"]["raw"]["latest"] > 0 and legs["K5"]["raw"]["latest"] > 0
    assert legs["F1"]["raw"]["unit"] == "$tn" and legs["F1"]["raw"]["latest"] == prod_block["net_liquidity_tn"]["latest"]
    assert legs["M1"]["raw"]["latest"] > 1 and legs["C3"]["raw"]["unit"] == "%"
    assert legs["C3"]["raw"]["series_start"] == str(L.session_grid(inp.adj)[-len(legs["C3"]["raw"]["series"])].date())
    assert prod_block["version"] == 1 and "raw" in prod_block["definitions"]


def test_an_unavailable_leg_carries_no_raw():
    b = L.build_block(_inputs(fred=("DFII10",)))
    for l in b["legs"]:
        assert ("raw" in l) == (l["status"] == "ok")


def test_the_block_with_raw_is_strict_json(prod_block):
    json.dumps(prod_block, allow_nan=False)


# ───────────────────────────────────────────────────────────────── 6. gold/silver shown as the spot ratio; tile series
def test_gold_silver_is_displayed_as_the_spot_ratio_not_the_etf_price_ratio(prod_block):
    assert abs(L.GS_SPOT_FACTOR - 9.853) < 0.01
    gs = prod_block["seeds"]["gold_silver"]["latest"]
    assert 75 < gs < 95                                      # ~80s, what the operator quotes
    m1 = next(l for l in prod_block["legs"] if l["id"] == "M1")
    assert 75 < m1["raw"]["latest"] < 95 and abs(m1["raw"]["latest"] - gs) < 2   # adj vs raw close differ slightly


def test_the_scale_changes_no_vote_score_or_side():
    base = L.build_block(_inputs())
    saved, saved_f = L.RAW_SPEC["M1"], L.GS_SPOT_FACTOR
    try:
        L.RAW_SPEC["M1"] = (saved[0], saved[1], saved[2], 1.0)       # the old, unscaled display
        L.GS_SPOT_FACTOR = 1.0                                       # ...on the seed tile too
        old = L.build_block(_inputs())
    finally:
        L.RAW_SPEC["M1"], L.GS_SPOT_FACTOR = saved, saved_f
    for key in ("score", "groups", "groups_tight", "composite_turns", "composite_trend", "caution"):
        assert base[key] == old[key], key
    for a, b in zip(base["legs"], old["legs"]):
        for k in ("trend", "trend_since", "trend_sessions", "fast", "turn"):
            assert a[k] == b[k], (a["id"], k)
    # the seed tile's sides are likewise scale-free
    ga, gb = base["seeds"]["gold_silver"], old["seeds"]["gold_silver"]
    for k in ("vs_ma20", "vs_ma50", "ma20_vs_ma50", "ma20_vs_ma50_sessions", "chg_1m_pct"):
        assert ga[k] == gb[k], k
    assert 75 < ga["latest"] < 95 and 7 < gb["latest"] < 11         # scaled vs the raw ETF ratio (factor really off)


def test_compute_never_sees_the_display_factor():
    X = L.compute(_inputs()).X["M1"].values            # the raw GLD/SLV ratio (~8.7): the factor is display-only
    assert 7 < np.nanmean(X) < 11


def test_tiles_carry_series_trend_and_held_sessions(prod_block):
    for t in (prod_block["seeds"]["jnk"], prod_block["seeds"]["gold_silver"], prod_block["hy_spread"]):
        assert len(t["series"]) == len(t["ma50_series"]) == 63 and t["series_start"]
        assert t["series"][-1] == t["latest"]
        assert t["ma20_vs_ma50"] in ("above", "below", "at") and t["ma20_vs_ma50_sessions"] >= 0
    assert prod_block["seeds"]["jnk"]["ma20_vs_ma50"] == "below"
    json.dumps(prod_block, allow_nan=False)


# ───────────────────────────────────────────────────────────────── 7. copper / gold shown as $/lb over $/oz x1000
def _with_copper(inp=None, drop_months=0):
    inp = inp or _inputs()
    cu = L.parse_fred_csv((FIX / "PCOPPUSDM.csv").read_text())
    inp.fred[L.COPPER_FRED_ID] = cu.iloc[:len(cu) - drop_months] if drop_months else cu
    return inp


def test_copper_gold_displays_dollars_per_pound_over_dollars_per_ounce():
    b = L.build_block(_with_copper())
    r = next(l for l in b["legs"] if l["id"] == "M2")["raw"]
    assert r["unit"] == L.CG_UNIT and r["nd"] == 2 and 1.0 < r["latest"] < 2.2
    assert r["series"][-1] == r["latest"] and len(r["series"]) == len(r["ma50_series"]) == 63


def test_copper_gold_calibrates_to_the_months_own_spot_and_carries_the_latest_month_forward():
    inp = _with_copper()
    inp.fred[L.COPPER_FRED_ID] = inp.fred[L.COPPER_FRED_ID].copy()
    grid = L.session_grid(inp.adj)
    cg = L.copper_gold_display(inp, grid)
    cper = inp.adj["CPER"].reindex(grid)
    cu = inp.fred[L.COPPER_FRED_ID]
    m = cper.index.to_period("M")
    mid = pd.Period("2026-08", "M")                      # a month with its own FRED value
    sel = m == mid
    lb = cu[cu.index.to_period("M") == mid].iloc[0] / L.LB_PER_TONNE
    # copper $/lb implied by the display, averaged over that month, equals FRED's spot (the calibration)
    implied_lb = cg[sel] / 1000.0 * (inp.adj["GLD"].reindex(grid)[sel] / L.GLD_OZ_PER_SHARE)
    assert abs(implied_lb.mean() - lb) < 1e-6
    # a month after the last FRED month uses the latest factor (Sept)
    last = cu.index[-1].to_period("M")
    later = m > last
    assert later.any()
    f_last = (cu.iloc[-1] / L.LB_PER_TONNE) / cper[m == last].mean()
    exp = cper[later] * f_last / (inp.adj["GLD"].reindex(grid)[later] / L.GLD_OZ_PER_SHARE) * 1000
    assert np.allclose(cg[later], exp)


def test_copper_gold_falls_back_to_the_etf_ratio_with_no_unit_when_fred_copper_is_missing():
    b = L.build_block(_inputs())
    r = next(l for l in b["legs"] if l["id"] == "M2")["raw"]
    assert r["unit"] == "" and r["nd"] == 4 and r["latest"] < 0.5


def test_the_copper_display_changes_no_vote_score_or_side():
    a, b = L.build_block(_with_copper()), L.build_block(_inputs())
    for key in ("score", "groups", "groups_tight", "composite_turns", "composite_trend", "caution", "unavailable"):
        assert a[key] == b[key], key
    for x, y in zip(a["legs"], b["legs"]):
        for k in ("status", "trend", "trend_since", "trend_sessions", "fast", "turn"):
            assert x.get(k) == y.get(k), (x["id"], k)
    ca, cb = L.compute(_with_copper()), L.compute(_inputs())
    assert ca.X["M2"].equals(cb.X["M2"]) and ca.vote.equals(cb.vote)
    assert -0.5 < ca.X["M2"].dropna().iloc[-1] < 0                  # compute still sees -(CPER/GLD)


def test_fetch_error_keeps_no_context_and_surfaces_fred_reason(monkeypatch):
    import httpx
    monkeypatch.setenv("FRED_API_KEY", FAKE_KEY)

    class C:
        async def get(self, url, params=None):
            return httpx.Response(400, json={"error_message": "The value for variable api_key is not registered."},
                                  request=httpx.Request("GET", f"{url}?api_key={FAKE_KEY}"))
    try:
        asyncio.run(L._fetch_fred(C(), "DFF", date(2025, 1, 1), date(2026, 11, 20)))
        raise AssertionError("should have raised")
    except RuntimeError as e:
        assert FAKE_KEY not in str(e) and "not registered" in str(e) and "400" in str(e)
        assert e.__context__ is None and e.__cause__ is None


def test_collect_inputs_backstop_redacts_an_unredacted_exception(monkeypatch):
    import httpx
    monkeypatch.setenv("FRED_API_KEY", FAKE_KEY)

    async def bars(tickers, start, end, adjustment="all", **_):
        return {}

    async def leaky(client, sid, start, end):
        raise RuntimeError(f"raw https://x?api_key={FAKE_KEY}&a=1")

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False

    monkeypatch.setattr(L, "fetch_daily_closes", bars)
    monkeypatch.setattr(L, "_fetch_fred", leaky)
    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    inp = asyncio.run(L.collect_inputs(datetime(2026, 11, 20, 18, 30, tzinfo=ET)))
    assert inp.errors and FAKE_KEY not in json.dumps(inp.errors) and "***" in json.dumps(inp.errors)


def test_httpx_request_logger_is_not_at_info():
    import logging
    assert logging.getLogger("httpx").level >= logging.WARNING
