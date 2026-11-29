#!/usr/bin/env python3
"""Scoreboard S2 — the shared core (imported by s2_run.py and s2_explore.py; pinned as `s2_core`).

Builds, per watch night, OUR LIVE breakout list through the SAME driver S1 uses (`_717_pick_live_1114/01_parity.py::
live_night`, loaded through `s1_run._load`) and the live modules, and reads, per Qullamaggie buy, where each ranking
puts it among that night's ELIGIBLE names. Nothing about a trade (fill, stop, exit, R) exists in this folder.

DEFINITIONS (written before any B0 number existed; registration: docs/analysis/scoreboard_s2_ranking_fix_prereg_2026-11-29.md)
  buys        his 757 breakout buys: tests/fixtures/qm_breakout_scorecard/buys.tsv (269 dated, window = the day E) and
              buys_undated_widened.tsv (488, window lo..hi). A buy dated 2025-01-01 or later is DROPPED at read and
              the drop is asserted empty of survivors.
  years       FIT = 2017-2020, CHECK = 2021-2024, assigned on a FIXTURE FIELD alone: the dated buy's E, the widened
              buy's `hi`. No bar decides membership.
  night       a session E of the buy's window; the night is D = the session before E.
  eligible    on night D: a name on our list that reads NARROW (`narrow_of`) and FIRES on E by the live trigger
              (`breakout_v1.breakout_triggered`: high(E) > the list level; E must be the name's next bar).
  the buy's night (ranking-free): the FIRST E of its window on which the buy is on our list, narrow and fires; else the
              first E on which it is on our list and narrow; else it is not in the metric's base.
  rank        1 + the number of that night's eligible names, other than the buy, that the ranking puts above it.
  M           of the buys on our list and narrow on their night: the share with rank <= 5. Beside: rank <= 10, median.
"""
from __future__ import annotations

import bisect
import csv
import gzip
import os
import sys
from datetime import date

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
if REPO not in sys.path:
    sys.path.insert(0, REPO)
S1_PATH = os.path.join(REPO, "scripts", "probes", "_scoreboard_s1_1129", "s1_run.py")
BUYS_DATED = os.path.join(REPO, "tests", "fixtures", "qm_breakout_scorecard", "buys.tsv")
BUYS_WIDE = os.path.join(REPO, "tests", "fixtures", "qm_breakout_scorecard", "buys_undated_widened.tsv")
SEALED_B = "/Users/alvinfung/apollo_data/cb702/sealed/cb702_daily_lt2025.csv.gz"
SIC_B = "/Users/alvinfung/apollo_data/cb702/cb702_sic.psv"
SEAL_ISO = "2025-01-01"
FIT_YEARS, CHECK_YEARS = (2017, 2020), (2021, 2024)
SEAM_A_LAST = "2022-06-29"          # nights D <= this (E <= 2022-06-30, the era-A store's last session): the era-A store, S1's own,
                                    # with its full history; later nights: the sealed era-B copy (it starts 2021-09-27). v1_replay's
                                    # 2022-03-31 seam exists for its FORWARD bars; S2 reads no bar after E, so the store that holds the
                                    # longer history serves the night (8 buys of 2022-04/05 sit between the two seams).
LAMBDA = 2.0                        # the chosen ranking's ONE knob (fit years 2017-20; the plateau is 0.75 .. 5, 2 its geometric middle)
SLOTS = 5

import importlib.util


def _load_s1():
    if "_s1_run" in sys.modules:
        return sys.modules["_s1_run"]
    spec = importlib.util.spec_from_file_location("_s1_run", S1_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_s1_run"] = mod
    spec.loader.exec_module(mod)
    return mod


S1 = _load_s1()                      # s1_run.py: `_load`, the parity-driver path, the live-module pin list, the anchor's `sha`
A = S1.A


# ═════════════════════════════════════════════════════════════════════════════════════════════
# the buys (fixture fields only)
# ═════════════════════════════════════════════════════════════════════════════════════════════
def load_buys() -> list:
    """His 757 buys -> [{set, eid, ticker, sym, lo, hi, year, part}]. `part` = 'fit' | 'check' | 'outside' on the
    fixture's own date (dated: E; widened: hi). Buys dated >= 2025-01-01 are dropped at read (asserted)."""
    out, dropped = [], 0
    with open(BUYS_DATED) as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["E"] >= SEAL_ISO:
                dropped += 1
                continue
            out.append({"set": "dated", "eid": r["eid"], "ticker": r["ticker"], "sym": r["sym"], "lo": r["E"], "hi": r["E"],
                        "big": int(r["big_winner"] or 0)})
    with open(BUYS_WIDE) as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["hi"] >= SEAL_ISO or r["lo"] >= SEAL_ISO:
                dropped += 1
                continue
            out.append({"set": "widened", "eid": r["eid"], "ticker": r["ticker"], "sym": r["sym"], "lo": r["lo"], "hi": r["hi"],
                        "big": 0})
    assert all(b["hi"] < SEAL_ISO and b["lo"] < SEAL_ISO for b in out), "a 2025+ buy survived the read"
    for b in out:
        y = int(b["hi"][:4])
        b["year"] = y
        b["part"] = "fit" if FIT_YEARS[0] <= y <= FIT_YEARS[1] else "check" if CHECK_YEARS[0] <= y <= CHECK_YEARS[1] else "outside"
    load_buys.dropped = dropped
    return out


# ═════════════════════════════════════════════════════════════════════════════════════════════
# the stores and the live night
# ═════════════════════════════════════════════════════════════════════════════════════════════
class Ctx:
    def __init__(self, era, S, facts, rows_at, sic2, PAR):
        self.era, self.S, self.facts, self.rows_at, self.sic2, self.PAR = era, S, facts, rows_at, sic2, PAR
        self.cal = S.D.cal
        self.cal_iso = [d.isoformat() for d in self.cal]


def _sic2(path: str, cb) -> dict:
    out = {}
    with open(path) as fh:
        for line in fh:
            f = line.rstrip("\n").split("|")
            s = cb.sic2(f[3]) if len(f) > 3 else None
            if s is not None:
                out[f[0]] = s
    return out


_PAR = None


def parity_driver():
    global _PAR
    if _PAR is None:
        _PAR = S1._load(S1.PARITY_PATH, "_717_parity_driver")
    return _PAR


def assert_live_version():
    from agents.market_intelligence import breakout_v1_list as bl
    from agents.market_intelligence.setup_versions import BREAKOUT_V1, current_setup_version
    ver = current_setup_version(BREAKOUT_V1)
    assert ver == S1.SETUP_VERSION, f"the live breakout version is {ver}, S2 was registered for {S1.SETUP_VERSION}"
    assert bl.DEFAULT_RANKING == bl.RANKING_PICK_MODEL
    return ver


def ctx_a() -> Ctx:
    """Era A exactly as S1's picks stage builds it: `P.setup()` (the cb702_pre_v2 store, 2016-01-04 .. 2022-06-30)."""
    PAR = parity_driver()
    P = PAR.P
    S, _ = P.setup()
    assert S.D.cal[-1].isoformat() == S1.SEAL
    return Ctx("A", S, P.G["facts"], P.G["rows_at"], _sic2(S1.SIC, S1.cb), PAR)


def ctx_b() -> Ctx:
    """Era B composed from `v1_replay`'s own pieces on the SEALED copy (never `load_store('B')`: that hashes and may
    re-stream the unsealed cb702 export). Every row is asserted < 2025-01-01 on its date column before any bar is
    parsed, and again on the loaded calendar. Other era-B inputs and how each stays sealed:
      cb702_splits.psv   `load_splits_sealed`: a row dated >= 2025 is skipped on its date column alone
      small_pulls.psv    `load_types`: the `sectype` rows only (undated security types); the dated regime rows are not read
      pre_v2 raw closes  era A's file (ends 2022-06-30), for the raw-price bridge
      cb702_sic.psv      industry codes as of 2026 (undated), as era A's are
      the ETV name list  the committed 2026-10-28 fixture"""
    PAR = parity_driver()
    R, runner = PAR.R, PAR.runner
    from pathlib import Path
    n = 0
    with gzip.open(SEALED_B, "rt") as fh:
        for ln in fh:
            d = ln.split(",", 2)[1]
            assert d < SEAL_ISO, f"the sealed copy holds a row dated {d}"
            n += 1
    D = runner.load_daily(Path(SEALED_B))
    assert D.cal[-1] < R.SEAL, D.cal[-1]
    splits, n_skipped = R.load_splits_sealed(R.CB / "cb702_splits.psv")
    factor, src, notes = R.era_b_raw_factor(D, splits)
    types = R.load_types(R.CB / "small_pulls.psv")
    cal_ord = np.array([d.toordinal() for d in D.cal], dtype=np.int64)
    S = R.Store("B", D, factor, src, types, R.load_etv_names(), {}, cal_ord,
                {"rows_checked_lt_2025": n, "splits_rows_skipped_sealed": n_skipped, **notes})
    facts = [R.ticker_facts(S, k) for k in range(len(D.tickers))]
    row_tid = np.repeat(np.arange(len(D.tickers), dtype=np.int64), (D.stop - D.start).astype(np.int64))
    order = np.argsort(D.ci, kind="stable")
    return Ctx("B", S, facts, R._RowsAt(order, D.ci[order], row_tid), _sic2(SIC_B, S1.cb), PAR)


def night_table(ctx: Ctx, ci: int) -> list:
    """Our live list on night ci (the session cal[ci]) -> one dict per LIST row: the three live ranks and scores, the
    narrow reading, whether it fires on E = cal[ci + 1], the 16 raw pick-model inputs (`in_*`) and the 15 within-night
    ranks the pick model itself reads (`f_*`: `bl.pct_rank` over the listed names + the context-removed names)."""
    from agents.market_intelligence import breakout_v1 as bv
    from agents.market_intelligence import breakout_v1_list as bl
    from agents.market_intelligence import breakout_v1_pick_model as pm
    from agents.market_intelligence.broker.breakout_v1_entry import narrow_of
    PAR = ctx.PAR
    D = ctx.S.D
    assert ci + 1 < len(ctx.cal), "the night has no next session in the store"
    assert ctx.cal_iso[ci + 1] < SEAL_ISO
    rows, removed, pick, members, _groups, _live, summary = PAR.live_night(ctx.S, ctx.facts, ctx.rows_at, ctx.sic2, ci)
    assert summary["ranked_by"] == bl.RANKING_PICK_MODEL or not rows, summary
    assert all(r["gates"].get("setup_version") == S1.SETUP_VERSION for r in rows)
    pop = [r.get("pick_inputs") or {} for r in rows] + list(pick["extra"])
    franks = {f: bl.pct_rank([x.get(f) for x in pop]) for f in pm.PCT_FEATURES}
    mem = {m["ticker"]: m for m in members}
    out = []
    for j, r in enumerate(rows):
        t = r["ticker"]
        m = mem[t]
        bars, cidx = PAR.runner.bars_for(D, m["k"])
        Di = m["i"] - ctx.facts[m["k"]]["a"]
        has_e = Di + 1 < len(bars) and int(cidx[Di + 1]) == ci + 1
        fired = bool(has_e and bv.breakout_triggered({"h": float(bars.h[Di + 1]), "v": float(bars.v[Di + 1])}, r["gates"])["fired"])
        nr = narrow_of({"narrow": r["gates"].get("narrow")})
        pin = r.get("pick_inputs") or {}
        row = {"era": ctx.era, "ci": ci, "D": ctx.cal_iso[ci], "E": ctx.cal_iso[ci + 1], "ticker": t, "listed_n": len(rows),
               "narrow": bool(nr["ok"]), "narrow_ratio": nr["ratio"], "has_e": bool(has_e), "fired": fired,
               "rank_pm": r["rank_pick_model"], "rank_os": r["rank_order_score"], "rank_dv": r["rank_dollar_volume"],
               "list_rank": r["list_rank"], "pick_score": r["pick_score"], "order_score": r["order_score"],
               "dollar_vol20": r.get("dollar_vol20"), "rs_best": r["rs_best"], "level": r["level"], "close": r["close"],
               "security_type": r["security_type"], "store_sessions": ci + 1}
        for f in pm.FEATURES:
            row["in_" + f] = pin.get(f)
        for f in pm.PCT_FEATURES:
            row["f_" + f] = franks[f][j]
        out.append(row)
    qn = bl.pct_rank([r["narrow_ratio"] for r in out])          # the narrow ratio's rank inside tonight's LIST (small = narrow)
    for r, q in zip(out, qn):
        r["q_narrow"] = q
    return out


_G = {}


def _work(chunk):
    ctx = _G["ctx"]
    out = []
    for ci in chunk:
        out.extend(night_table(ctx, ci))
    return out


def build_nights(ctx: Ctx, cis: list, workers: int = 6) -> pd.DataFrame:
    """`night_table` over many nights (fork workers; the store is shared copy-on-write)."""
    cis = sorted(set(int(c) for c in cis))
    if not cis:
        return pd.DataFrame()
    _G["ctx"] = ctx
    if workers <= 1 or len(cis) < 8:
        rows = _work(cis)
    else:
        from multiprocessing import get_context
        chunks = [cis[i::workers * 4] for i in range(workers * 4)]
        with get_context("fork").Pool(workers) as pool:
            parts = pool.map(_work, [c for c in chunks if c])
        rows = [r for p in parts for r in p]
    df = pd.DataFrame(rows)
    return df.sort_values(["ci", "list_rank"]).reset_index(drop=True) if len(df) else df


# ═════════════════════════════════════════════════════════════════════════════════════════════
# buys -> nights -> ranks
# ═════════════════════════════════════════════════════════════════════════════════════════════
def window_sessions(cal_iso: list, lo: str, hi: str) -> list:
    """The calendar indexes of the sessions E with lo <= E <= hi (E index >= 1 so the night before exists)."""
    a, b = bisect.bisect_left(cal_iso, lo), bisect.bisect_right(cal_iso, hi)
    return [k for k in range(max(a, 1), b)]


def era_of_night(d_iso: str) -> str:
    return "A" if d_iso <= SEAM_A_LAST else "B"


def nights_needed(buys: list, cal_iso: list, era: str) -> dict:
    """{buy index: [night ci]} for the buys whose windows this era's store serves (night D on this era's side of the seam)."""
    out = {}
    for bi, b in enumerate(buys):
        cis = [e - 1 for e in window_sessions(cal_iso, b["lo"], b["hi"]) if era_of_night(cal_iso[e - 1]) == era]
        if cis:
            out[bi] = cis
    return out


def choose_night(tab_by_ci: dict, ticker: str, cis: list) -> tuple:
    """The buy's night, ranking-free -> (ci or None, state). `tab_by_ci[ci]` = {ticker: row} of that night's list."""
    listed = [c for c in cis if ticker in tab_by_ci.get(c, {})]
    nar = [c for c in listed if tab_by_ci[c][ticker]["narrow"]]
    fire = [c for c in nar if tab_by_ci[c][ticker]["fired"]]
    if fire:
        return fire[0], "narrow_fired"
    if nar:
        return nar[0], "narrow_not_fired"
    if listed:
        return listed[0], "listed_not_narrow"
    return None, "not_listed"


def rank_among_eligible(night: pd.DataFrame, ticker: str, score: np.ndarray) -> int:
    """1 + the eligible names (narrow, fired, not the buy) ordered above the buy. Order: score descending, a missing
    score last, ties by ticker (the live `_rank_desc` rule)."""
    tk = night["ticker"].to_numpy()
    i = int(np.flatnonzero(tk == ticker)[0])
    el = (night["narrow"].to_numpy() & night["fired"].to_numpy())
    el[i] = False
    s = np.where(np.isnan(score), -np.inf, score)
    above = el & ((s > s[i]) | ((s == s[i]) & (tk < ticker)))
    return 1 + int(above.sum())


def rank_among_narrow(night: pd.DataFrame, ticker: str, score: np.ndarray) -> int:
    """The no-E sensitivity: the same rank among ALL narrow list names of the night (no bar of E read)."""
    tk = night["ticker"].to_numpy()
    i = int(np.flatnonzero(tk == ticker)[0])
    el = night["narrow"].to_numpy().copy()
    el[i] = False
    s = np.where(np.isnan(score), -np.inf, score)
    return 1 + int((el & ((s > s[i]) | ((s == s[i]) & (tk < ticker)))).sum())


def b0_score(night: pd.DataFrame) -> np.ndarray:
    """B0 = the live order: the pick model's score; a name with no score is ordered by the order score after every
    scored name (`_rank_desc`). Encoded as -rank_pm so the generic ranker reproduces `rank_pick_model` exactly."""
    return -night["rank_pm"].to_numpy(dtype=float)


def quiet_score(night: pd.DataFrame, lam: float, parts=("q_narrow", "f_vs_ema21_adr")) -> np.ndarray:
    """THE S2 RANKING FAMILY: the live pick score - lam x the mean of the named within-night ranks (each 0..1; a blank
    rank reads 0.5). The chosen ranking = both parts at lam = LAMBDA:
        q_narrow         the rank of the narrow reading's ratio inside tonight's list (`bl.pct_rank`; an unscored chart 0.5)
        f_vs_ema21_adr   the rank of (close - the 21-day EMA) in daily ranges inside the pick model's own population —
                         the SAME rank the pick model already computes for its `vs_ema21_adr` input
    A name with no pick score has no S2 score and is ordered after every scored name, by ticker."""
    pmv = night["pick_score"].to_numpy(dtype=float)
    q = np.column_stack([np.nan_to_num(night[c].to_numpy(dtype=float), nan=0.5) for c in parts]).mean(axis=1)
    return pmv - lam * q


def summarize(ranks: np.ndarray) -> dict:
    r = np.asarray(ranks, dtype=float)
    n = len(r)
    return {"n": n, "top5": int((r <= 5).sum()), "top10": int((r <= 10).sum()),
            "share5": float((r <= 5).mean()) if n else float("nan"), "share10": float((r <= 10).mean()) if n else float("nan"),
            "median": float(np.median(r)) if n else float("nan")}


def cluster_boot_diff(night_id: np.ndarray, hit_a: np.ndarray, hit_b: np.ndarray, draws: int, seed: int) -> tuple:
    """The night-clustered paired bootstrap of share(hit_b) - share(hit_a): resample NIGHTS with replacement, each draw
    recomputes both shares on the same resampled buys. -> (point, lo 2.5%, hi 97.5%)."""
    ids, inv = np.unique(night_id, return_inverse=True)
    k = len(ids)
    na = np.bincount(inv, minlength=k).astype(float)
    sa = np.bincount(inv, weights=hit_a.astype(float), minlength=k)
    sb = np.bincount(inv, weights=hit_b.astype(float), minlength=k)
    rng = np.random.default_rng(seed)
    w = rng.multinomial(k, np.full(k, 1.0 / k), size=draws).astype(float)
    den = w @ na
    d = (w @ sb - w @ sa) / den
    point = float(hit_b.mean() - hit_a.mean())
    return point, float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))
