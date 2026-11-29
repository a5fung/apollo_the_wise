#!/usr/bin/env python3
"""#737 volatile-breakout exits - THE RUN (single entry point). Implements the frozen design of
docs/analysis/volatile_breakout_exits_prereg_DRAFT_2026-11-29.md through vx_lib (the registered walkers are called, not re-coded).

usage:  vx_run.py gate    --freeze <sha256 of the doc>      the hand-built synthetic cases; writes the gate stamp
        vx_run.py choose  --freeze <sha256 of the doc>      STEP 1 on the choose set, ONCE; writes the pick (hashed)
        vx_run.py confirm --freeze <sha256 of the doc>      STEP 2 on the confirm set, ONCE; prints the verdict
        (--config <fixture.json> = a SYNTHETIC fixture, used only by test_vx_synthetic.py; every seal assert stays on)

IT REFUSES TO RUN unless: the doc's sha256 equals --freeze; the doc carries the operator's rulings on F1 ((a) or (b)), F2 ((a) -
(b) needs the minute-bar path and an amendment) and F5 (the minimum gain for the two profit-taking variants); the gate stamp matches
the code about to run (choose); the hashed pick exists (confirm); its own output does not exist yet (run once).
SEAL (#710): no event and no bar dated after 2024-12-31 is accepted - asserted on every event and on EVERY row of each bar file
(the era-B file is the sealed copy, path and sha256 pinned below; it is never regenerated here). Each mode reads ONLY its own set:
choose never builds the confirm loader, and under F1(b) nothing dated after 2020-12-31 is read at all.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
STUDY = HERE.parents[1] / "_breakout_winner_study_1124"
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(STUDY / "stage2"))
import s2lib as L          # noqa: E402   (thirds helper only - its loaders are not used here)
import vx_lib as X         # noqa: E402

SEAL = "2024-12-31"
DATA = Path("/Users/alvinfung/apollo_data")
REAL = {
    "synthetic": False,
    "doc": str(REPO / "docs/analysis/volatile_breakout_exits_prereg_DRAFT_2026-11-29.md"),
    "out": str(HERE / "out"),
    "table": str(STUDY / "stage1f/feature_table.tsv.gz"),
    "events": str(DATA / "cb702/bws1124_events_postdrop.parquet"),
    "cal": {"A": str(DATA / "cb702/bws1124_eraA_list_ctx.cal.txt"), "B": str(DATA / "cb702/bws1124_eraB_list_ctx.cal.txt")},
    "bars": {"A": str(DATA / "cb702_pre_v2/daily_closes_all.csv.gz"), "B": str(DATA / "cb702/sealed/cb702_daily_lt2025.csv.gz")},
    "raw_close_A": str(DATA / "cb702_pre_v2/daily_raw_close.csv.gz"),
    "guard": {"A": str(DATA / "cb702_pre_v2/symbol_guard.tsv"), "B": str(REPO / "scripts/backtest_data_audit/runs_2026-10-23/universe/symbol_guard_B.tsv")},
    "splits": str(DATA / "cb702/cb702_splits.psv"),
    "outcomes": {"DISC": str(STUDY / "stage3/discovery_outcomes.tsv.gz"), "CHECK": str(STUDY / "stage7/check_outcomes.tsv.gz")},
    "sha": {"table": "d629ef0af85f0ed3404d0e9cffcc6545627fa3dec6230eb4da94cb3ed95bf53c",
            "events": "35c347355d269e3df7224bfb69835f9c6c55346c7671ba871f1026eb7c41e85c",
            "bars_A": "0d5d2d0eb027abc06e4186ddec7d1e8b1234fd86f92c26798a8e15f113db668d",
            "bars_B": "7ba967a14af4416ce5f1e6052c7e05056256d61a64289feec7982a5f255b49a8",
            "raw_close_A": "f978db45074e9109178a1755c232fa1e684a6f83dab96ab007a26b12008f1444",
            "outcomes_DISC": "89f590d6e64d13ac992dcd695111086ef3aea024077b617319f662b05e2cb201",
            "outcomes_CHECK": "c9fb4ee6953902a7f4ccafd512c7d71f97e43e5d46d1faacd7d911aa603bfa0f"},
}
EMB = {"a": "2020-10-06", "b": "2019-10-04"}                 # last E whose 60-session window ends inside the choose years
CAP = {("a", "choose"): "2020-12-31", ("a", "confirm"): SEAL, ("b", "choose"): "2019-12-31", ("b", "confirm"): "2020-12-31"}
HALF = {("a", "choose"): ("E", "2019-12-31", "2017-19", "2020 to 10-06"), ("a", "confirm"): ("era", "A", "era A 2021-22Q1", "era B 2022Q2-24"),
        ("b", "choose"): ("E", "2018-06-30", "2017 to 2018-06", "2018-07 to 2019-10-04"), ("b", "confirm"): ("E", "2020-05-31", "2020-01..05", "2020-06..10-06")}
TRAIL_CUT = {"a": 5.8850, "b": 5.2753}                       # f01 (ADR20 %), vx_prefreeze_counts.txt; recomputed and asserted
N_REAL = {("a", "choose"): (1487, 3012), ("a", "confirm"): (2070, 4193), ("b", "choose"): (732, 1492), ("b", "confirm"): (679, 1357)}
COMBO_DIR = {"f01": 1, "f02": -1, "f04": 1, "f09": 1}
TOL = 0.005
TITLES = ["TABLE 1 - population and composition", "TABLE 2 - variants on the volatile third and on the rest",
          "TABLE 3 - halves and years", "TABLE 4 - readings: day 0, slippage, bar order, unsettled windows, 120 sessions",
          "TABLE 5 - the +50% winners: held and kept", "TABLE 6 - single names", "TABLE 7 - ", "TABLE 8 - the trailing daily-range cut",
          "TABLE 9 - population 2 (the combination), replication only"]
LOG = []


def P(s=""):
    print(s, flush=True); LOG.append(s)


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def refuse(msg):
    print(f"REFUSED: {msg}", file=sys.stderr, flush=True)
    sys.exit(2)


# ------------------------------------------------------------------ the freeze and the rulings
def read_rulings(doc_path, freeze):
    got = sha(doc_path)
    if got != freeze:
        refuse(f"the doc's sha256 is {got}, not the --freeze value {freeze}")
    text = Path(doc_path).read_text()
    out = {}
    for key, pat in (("F1", r"\(([ab])\)"), ("F2", r"\(([ab])\)"), ("F5", r"(0\.\d+)")):
        m = re.search(r"^\*\*" + key + r" RULING \(operator\):\*\*\s*" + pat, text, re.M)
        if not m:
            refuse(f"the frozen doc carries no operator ruling on {key} (line '**{key} RULING (operator):** ...' is missing or PENDING)")
        out[key] = m.group(1)
    if out["F2"] != "a":
        refuse("F2 is ruled (b): the breakout day's minute bars need their own loader and an amendment - this script is the daily-bar run")
    bar = float(out["F5"])
    if bar not in (0.05, 0.10):
        refuse(f"F5 ruling {bar} is not one of the two pre-registered values (0.10, 0.05)")
    X.BAR["V2"] = X.BAR["V3"] = bar
    return out["F1"], bar


def code_shas():
    return {"vx_lib.py": sha(HERE / "vx_lib.py"), "vx_run.py": sha(HERE / "vx_run.py"),
            "consolidation_breakout.py": sha(REPO / "agents/market_intelligence/consolidation_breakout.py"),
            "test_vx_synthetic.py": sha(HERE / "test_vx_synthetic.py"),
            "consolidation_breakout_pp.py": sha(REPO / "agents/market_intelligence/consolidation_breakout_pp.py")}


# ------------------------------------------------------------------ population (outcome-free part)
def combo(Y):
    m = np.ones(len(Y), bool)
    for f in COMBO_DIR:
        m &= Y[f].notna().to_numpy()
    acc = np.zeros(len(Y))
    sub = Y[m]
    for f, d in COMBO_DIR.items():
        pr = np.full(len(Y), np.nan)
        g = sub.groupby(["era", "month"], sort=False)[f]
        pr[np.flatnonzero(m)] = ((g.rank(method="average") - 0.5) / g.transform("size")).to_numpy()
        acc += pr if d > 0 else 1.0 - pr
    return np.where(m, acc / 4, np.nan)


def load_population(cfg, fork, mode):
    real = not cfg["synthetic"]
    if real:
        assert sha(cfg["table"]) == cfg["sha"]["table"], "feature table sha256 differs - STOP"
        assert sha(cfg["events"]) == cfg["sha"]["events"], "events parquet sha256 differs - STOP"
    T = pd.read_csv(cfg["table"], sep="\t", keep_default_na=False, na_values=[""], dtype={"ticker": str}, low_memory=False)
    assert T.E.max() <= SEAL and T.D.max() <= SEAL, "an event dated after the seal - STOP"
    K = T[T.kept == True].reset_index(drop=True)                 # noqa: E712
    D = K[K.set == "DISC"].reset_index(drop=True)
    C = K[K.set == "CHECK"].reset_index(drop=True)
    if real:
        assert len(D) == 5330 and len(C) == 6266 and D.E.max() <= "2020-12-31"
    frames = [D] if (mode == "choose" or fork == "b") else [C]   # the other set's rows are dropped before anything is assigned
    Y = frames[0].copy()
    Y["t"] = L.assign_thirds(Y.f01.to_numpy(float), [Y.era.to_numpy(), Y.month.to_numpy()], L.MIN_MONTH)
    Y["combo"] = combo(Y)
    Y["t2"] = L.assign_thirds(Y["combo"].to_numpy(float), [Y.era.to_numpy(), Y.month.to_numpy()], L.MIN_MONTH)
    lay = tuple(int((Y.t == q).sum()) for q in (0, 1, 2))
    if real:
        assert lay == ((1793, 1775, 1762) if frames[0] is D else (2105, 2088, 2070)), lay
    choose_all = D[D.E <= EMB[fork]]
    cut = float(np.quantile(choose_all.f01.to_numpy(float), 2 / 3))  # features only: knowable before any outcome
    if real:
        assert abs(cut - TRAIL_CUT[fork]) < 5e-4, (cut, TRAIL_CUT[fork])
    if mode == "choose":
        S = Y[Y.E <= EMB[fork]]
    elif fork == "a":
        S = Y
    else:
        S = Y[(Y.E >= "2020-01-01") & (Y.E <= EMB["a"])]
    S = S.reset_index(drop=True)
    cap = CAP[(fork, mode)]
    assert len(S) and S.E.max() <= cap <= SEAL, (S.E.max(), cap)
    if fork == "b":
        assert S.E.max() <= "2020-10-06", "F1(b) must never open 2021-24"
    col, edge, n1, n2 = HALF[(fork, mode)]
    S["h1"] = (S.era == edge) if col == "era" else (S.E <= edge)
    S["trail"] = S.f01 >= cut
    if real:
        got = (int((S.t == 2).sum()), int(S.t.isin([0, 1]).sum()))
        assert got == N_REAL[(fork, mode)], (got, N_REAL[(fork, mode)])
    EV = pd.read_parquet(cfg["events"], columns=["era", "ci", "ticker", "D", "E", "level", "adr20", "close", "oE", "hE", "lE", "last_ci"])
    assert EV.E.max() <= SEAL, "an event dated after the seal in the events file - STOP"
    S = S.merge(EV, on=["era", "ci", "ticker", "D", "E"], how="left", validate="1:1")
    assert S.level.notna().all()
    S["price"] = S.f02.where(S.f02.notna(), S.close)
    return S, {"cut": cut, "cap": cap, "half_names": (n1, n2), "set_name": "DISC" if frames[0] is D else "CHECK"}


# ------------------------------------------------------------------ bars (the study's loader, O1 / O2, with a W parameter)
class Bars:
    def __init__(self, cfg, S, cap):
        self.cfg, self.cap = cfg, cap
        self.CAL, self.CIX, self.HI, self.B, self.GUARD = {}, {}, {}, {}, {}
        self.SPLIT = {}
        for e in sorted(set(S.era)):
            x = S[S.era == e]
            cal = [l.strip() for l in open(cfg["cal"][e]) if l.strip()]
            assert cal == sorted(cal)
            cix = {d: i for i, d in enumerate(cal)}
            assert all(cal[c] == d and cal[c + 1] == ee for c, d, ee in zip(x.ci, x.D, x.E)), f"calendar index does not match D / E, era {e}"
            last_ok = max(i for i, d in enumerate(cal) if d <= cap)          # nothing after the set's cap date is ever kept
            main_end = int(x.ci.max()) + 1 + X.H
            assert main_end <= last_ok and cal[main_end] <= cap <= SEAL, (e, cal[min(main_end, len(cal) - 1)], cap)
            hi = min(int(x.ci.max()) + 1 + 120, last_ok)
            lo = max(int(x.ci.min()) - 60, 0)
            self.CAL[e], self.CIX[e], self.HI[e] = cal, cix, hi
            need = set(x.ticker)
            if not cfg["synthetic"]:
                assert sha(cfg["bars"][e]) == cfg["sha"]["bars_" + e], f"era-{e} bar file sha256 differs from the pinned one - STOP (never regenerate it here)"
            rows = {t: [] for t in need}
            mx = ""
            with gzip.open(cfg["bars"][e], "rt") as fh:
                for ln in fh:
                    t, rest = ln.split(",", 1)
                    d = rest[:10]
                    if d > mx:
                        mx = d
                    if t in rows and cal[lo] <= d <= cal[hi]:
                        rows[t].append(rest)
            assert mx <= SEAL, f"era-{e} bar file holds a row dated {mx}, after the seal {SEAL} - STOP"
            raw = None
            if e == "A":
                if not cfg["synthetic"]:
                    assert sha(cfg["raw_close_A"]) == cfg["sha"]["raw_close_A"]
                raw = {t: {} for t in need}
                with gzip.open(cfg["raw_close_A"], "rt") as fh:
                    for ln in fh:
                        t, d, c = ln.rstrip("\n").split(",")
                        if t in raw and cal[lo] <= d <= cal[hi]:
                            raw[t][d] = float(c)
            self.B[e] = {t: self._arrays(e, rows[t], None if raw is None else raw[t]) for t in need}
            held = max((b[0][-1] for b in self.B[e].values() if len(b[0])), default="")
            assert held <= cal[hi] <= cap <= SEAL
            g = {}
            gl = Path(cfg["guard"][e]).read_text().splitlines()
            hd = gl[0].split("\t"); ks, kb = hd.index("symbol"), hd.index("breaks")
            for ln in gl[1:]:
                f = ln.split("\t")
                if len(f) > kb and f[kb] and f[ks] in need:
                    keep = sorted(z for z in (y.split(":")[0] for y in f[kb].split(";")) if z <= cap)
                    if keep:
                        g[f[ks]] = keep
            self.GUARD[e] = g
            if e == "B":
                for ln in Path(cfg["splits"]).read_text().splitlines():
                    f = ln.split("|")
                    if len(f) >= 4 and f[1] <= cap and f[0] in need:
                        self.SPLIT.setdefault(f[0], set()).add(f[1])
            P(f"era {e}: {len(x)} events, E {x.E.min()}..{x.E.max()}; bars kept {cal[lo]}..{cal[hi]} (cap {cap}; latest bar held {held}; latest row in the file {mx}, ASSERT <= {SEAL})")

    def _arrays(self, e, rs, raw):
        a = sorted((r.rstrip("\n").split(",") for r in rs), key=lambda r: r[0])
        d = [r[0] for r in a]
        assert len(set(d)) == len(d)
        ci = np.array([self.CIX[e][x] for x in d], dtype=np.int64)
        o, h, l, c = (np.array([float(r[k]) for r in a]) for k in (1, 2, 3, 4))
        F = np.array([raw.get(x, np.nan) for x in d]) / c if raw is not None else np.full(len(d), np.nan)
        return d, ci, o, h, l, c, F

    def window(self, e, t, iE, W):
        d, ci, o, h, l, c, F = self.B[e][t]
        i = int(np.searchsorted(ci, iE)); assert ci[i] == iE
        j = int(np.searchsorted(ci, iE + W, side="right"))
        reason = ""
        lo, hi = self.CAL[e][iE + 1], self.CAL[e][iE + W]
        for g in self.GUARD[e].get(t, ()):
            if lo <= g <= hi:
                jj = next((p for p in range(i, j) if d[p] >= g), j)
                if jj < j:
                    j, reason = jj, "guard"
                break
        sd = self.SPLIT.get(t, set()) if e == "B" else None
        for p in range(i + 1, j):
            step = (d[p] in sd) if e == "B" else (np.isfinite(F[p]) and np.isfinite(F[p - 1]) and abs(F[p] / F[p - 1] - 1) > TOL)
            if step:
                mv = c[p] / c[p - 1] - 1
                if mv >= 0.70 or mv <= -0.50:
                    j, reason = p, (reason + "+split" if reason else "split")
                    break
        return i, j, reason

    def event(self, r):
        """(EvBars for the 60-session window, truncation reason, bars in the window, EvBars-forward for 120 sessions or None)"""
        iE = int(r.ci) + 1
        d, ci, o, h, l, c, F = self.B[r.era][r.ticker]
        i, j, reason = self.window(r.era, r.ticker, iE, X.H)
        assert d[i] == r.E and d[j - 1] <= self.cap
        for a_, b_ in ((o[i], r.oE), (h[i], r.hE), (l[i], r.lE)):
            assert abs(a_ - b_) <= 1e-9 * max(1.0, abs(b_)), (r.era, r.ticker, r.E, a_, b_)
        assert i > 0 and ci[i - 1] == iE - 1 and abs(c[i - 1] - r.close) <= 1e-9 * max(1.0, r.close), (r.era, r.ticker, r.D)
        ev = X.EvBars(float(r.level), float(r.adr20), float(o[i]), float(h[i]), float(l[i]), float(c[i]), c[max(0, i - 24):i + 1].copy(),
                      X.make_fwd(o[i + 1:j], h[i + 1:j], l[i + 1:j], c[i + 1:j]))
        f120 = None
        if iE + 120 <= self.HI[r.era]:
            i2, j2, _ = self.window(r.era, r.ticker, iE, 120)
            f120 = X.make_fwd(o[i2 + 1:j2], h[i2 + 1:j2], l[i2 + 1:j2], c[i2 + 1:j2])
        return ev, reason, j - i, f120


# ------------------------------------------------------------------ the walk of every event under every variant
READ = ("R", "A", "A05", "U", "Aslip", "Asame", "Atf")


def walk_all(S, bars, out_path):
    n = len(S)
    names = X.ALL_VARIANTS + ("V0opt",)
    Mx = {k: {v: np.zeros(n) for v in names} for k in READ + ("A120", "A60s")}
    Fl = {k: {v: np.zeros(n, bool) for v in names} for k in ("traded", "d0stop", "open", "degraded", "tf", "hold")}
    kept = {v: np.zeros(n) for v in names}
    big = np.zeros(n, bool); fh = np.full(n, -1); mxc = np.zeros(n); prox = np.zeros(n)
    trunc = np.zeros(n, bool); short = np.zeros(n, bool); has120 = np.zeros(n, bool)
    for k, r in enumerate(S.itertuples(index=False)):
        assert r.E <= SEAL
        ev, reason, nb, f120 = bars.event(r)
        trunc[k] = reason != ""; short[k] = nb < X.H + 1; has120[k] = f120 is not None
        big[k], fh[k], mxc[k], prox[k] = X.winner_facts(ev)
        for v in names:
            res = X.walk(ev, "V0", day0="optimistic") if v == "V0opt" else X.walk(ev, v)
            a = float(r.adr20)
            Mx["R"][v][k], Mx["A"][v][k], Mx["U"][v][k] = X.units(res, adr=a)
            Mx["A05"][v][k] = X.units(res, adr=a, risk_pct=X.RISK_ALT)[1]
            Mx["Aslip"][v][k] = X.units(res, pnl=X.pnl_slippage(ev, res, float(r.price)), adr=a)[1]
            Mx["Asame"][v][k] = X.units(res, pnl=X.pnl_pessimistic(ev, res), adr=a)[1]
            ptf, app = X.target_first(ev, res)
            Mx["Atf"][v][k] = X.units(res, pnl=ptf, adr=a)[1]
            Fl["tf"][v][k] = app
            Fl["traded"][v][k] = res["traded"]
            Fl["d0stop"][v][k] = res["status"] == "stopped_day0"
            Fl["open"][v][k] = X.open_at_horizon(res)
            Fl["degraded"][v][k] = res["status"] == "degraded"
            if big[k]:
                Fl["hold"][v][k] = X.remaining_after(res, int(fh[k])) >= 1 / 3 - 1e-9
                kept[v][k] = (res["pnl"] / res["fill"]) if res["traded"] else 0.0
            if f120 is not None and v != "V0opt":
                r120 = X.walk(ev, v, fwd=f120, horizon=(None if v in ("V6", "V7") else 120))
                Mx["A120"][v][k] = X.units(r120, adr=a)[1]
                Mx["A60s"][v][k] = Mx["A"][v][k]
    return {"M": Mx, "F": Fl, "kept": kept, "big": big, "first_hit": fh, "maxc": mxc, "proxy": prox, "trunc": trunc, "short": short, "has120": has120}


def check_winner_flags(cfg, S, W, set_name):
    """the +50% flag recomputed from the run's own windows must equal the study's stage file - proves the loader is the study's"""
    if not cfg["synthetic"]:
        assert sha(cfg["outcomes"][set_name]) == cfg["sha"]["outcomes_" + set_name]
    O = pd.read_csv(cfg["outcomes"][set_name], sep="\t", dtype={"ticker": str}, usecols=["era", "ci", "ticker", "kept", "big", "first_hit", "maxc", "proxy"])
    O = O[O.kept == True].drop(columns="kept")                   # noqa: E712
    J = S[["era", "ci", "ticker"]].merge(O, on=["era", "ci", "ticker"], how="left", validate="1:1")
    assert J.big.notna().all(), "an event is missing from the study's outcome file"
    assert (J.big.to_numpy(int) == W["big"].astype(int)).all() and (J.first_hit.to_numpy(int) == W["first_hit"]).all(), "+50% flags differ from the study's stage file - STOP"
    assert np.allclose(J.maxc.to_numpy(float), W["maxc"], rtol=1e-8) and np.allclose(J.proxy.to_numpy(float), W["proxy"], rtol=1e-9)
    P(f"+50% winner flags recomputed from this run's windows equal the study's stage file on all {len(S)} events (big, first hit, max close, proxy)")


# ------------------------------------------------------------------ tables
def fmt(ts):
    return f"{ts['est']:7.3f} [{ts['lo']:6.3f}, {ts['hi']:6.3f}]"


def table2(S, W, lay, vol, rest, rng, title):
    A, R, U = W["M"]["A"], W["M"]["R"], W["M"]["U"]
    P(f"## {title}")
    P("   unit A = R after the 20% position cap at 1% risk, per EVENT (not traded = 0); interval = estimate +- t(blocks - eras) x SE, SE = larger of 1.35 x the 3-month block bootstrap and the two-way (ticker, break day) clustered one")
    for gname, g in (("VOL (top third)", vol), ("REST (bottom + middle)", rest)):
        if not g.any():
            continue
        P(f"-- {gname}, n = {int(g.sum())}")
        P(f"{'variant':7s} {'traded':>6s} {'mean A [95%]':>24s} {'mean R':>7s} {'mean U':>7s} {'A at 0.5% risk':>14s} {'minus baseline [95%]':>24s} {'tail<-1.5A':>10s} {'tail<-1.5R':>10s} {'stopped on E':>12s} {'open at 60':>10s} {'win':>5s} {'median A':>8s} {'p90 A':>7s}")
        gg = np.where(g, 1, 0)
        for v in X.ALL_VARIANTS:
            ts = X.stat_test(A[v], gg, lay, rng)
            line = f"{v:7s} {int(W['F']['traded'][v][g].sum()):6d} {fmt(ts):>24s} {R[v][g].mean():7.3f} {U[v][g].mean():7.3f} {W['M']['A05'][v][g].mean():14.3f} "
            if v != "V0":
                b = "V0opt" if v == "V9" else "V0"
                line += f"{fmt(X.stat_test(A[v] - A[b], gg, lay, rng)):>24s} "
            else:
                line += f"{'(baseline)':>24s} "
            op = "   (n/a)" if v == "V6" else f"{100 * W['F']['open'][v][g].mean():9.1f}%"
            line += (f"{100 * (A[v][g] < X.TAIL_AT).mean():9.2f}% {100 * (R[v][g] < X.TAIL_AT).mean():9.2f}% {100 * W['F']['d0stop'][v][g].mean():11.1f}% {op:>10s} "
                     f"{100 * (A[v][g] > 0).mean():4.0f}% {np.median(A[v][g]):8.3f} {np.quantile(A[v][g], 0.9):7.3f}")
            P(line)
        ts = X.stat_test(A["V0opt"], gg, lay, rng)
        P(f"{'V0opt':7s} {'':6s} {fmt(ts):>24s}   (V0 under the OPTIMISTIC day-0 reading: the baseline V9 is judged against)")
    P("   V9's 'minus baseline' is against V0opt. Description only, never picked: V4, V8, B, D1, V1c. 'open at 60' = still held at the close of session 60 (V6 sells at session 20).")
    P("")


def report_common(S, W, lay, info, rng, mode):
    vol = (S.t == 2).to_numpy(); rest = S.t.isin([0, 1]).to_numpy(); h1 = S.h1.to_numpy(bool)
    A = W["M"]["A"]
    n1, n2 = info["half_names"]
    P(f"## {TITLES[0]}")
    P(f"set = {mode}; events n = {len(S)} (E {S.E.min()}..{S.E.max()}); VOL n = {int(vol.sum())}, REST n = {int(rest.sum())}, no third assigned n = {int((S.t < 0).sum())}")
    for nm, m in ((n1, h1), (n2, ~h1)):
        V = S[vol & m]
        P(f"   {nm}: VOL n = {len(V)}, REST n = {int((rest & m).sum())}; VOL tickers {V.ticker.nunique()}, break days {V.E.nunique()}, months {V.month.nunique()}")
    for nm, g in (("VOL", vol), ("REST", rest)):
        V = S[g]
        P(f"   {nm} n = {len(V)}: median daily range {100 * V.adr20.median():.2f}%, median price ${V.price.median():.2f}, under $5 {100 * (V.price < 5).mean():.0f}%, open above the level {100 * (V.oE > V.level).mean():.0f}%;"
          f" window truncated (guard / split) {100 * W['trunc'][g].mean():.1f}%, fewer than 61 bars {100 * W['short'][g].mean():.1f}%, unsettled under V0 (marked at the last bar) {100 * W['F']['degraded']['V0'][g].mean():.1f}%")
    P(f"   blocks of 3 months: {lay.n_blocks}; t reference degrees of freedom: {lay.df}; the walk never reads past session {X.H}")
    if mode == "choose":
        P("   TAG carried from the study: 2017-18 have few delisted names on file - the first choose half leans on survivors.")
    P("")
    table2(S, W, lay, vol, rest, rng, TITLES[1])
    P(f"## {TITLES[2]}")
    P("   mean A on VOL; 'minus' = variant minus its baseline, same events")
    yrs = sorted(set(S.E.str[:4]))
    P(f"{'variant':7s} " + " ".join(f"{(nm[:18]):>18s} {'minus':>7s}" for nm in (n1, n2)) + " | " + " ".join(f"{y:>7s}" for y in yrs))
    for v in X.ALL_VARIANTS:
        b = "V0opt" if v == "V9" else "V0"
        cells = []
        for m in (h1, ~h1):
            g = vol & m
            cells.append(f"{A[v][g].mean():18.3f} {(A[v][g] - A[b][g]).mean():7.3f}" if g.any() else f"{'n = 0':>18s} {'':7s}")
        ys = " ".join(f"{A[v][vol & (S.E.str[:4] == y).to_numpy()].mean():7.3f}" if (vol & (S.E.str[:4] == y).to_numpy()).any() else f"{'':7s}" for y in yrs)
        P(f"{v:7s} " + " ".join(cells) + " | " + ys)
    P("   n per year, VOL: " + ", ".join(f"{y} n = {int((vol & (S.E.str[:4] == y).to_numpy()).sum())}" for y in yrs))
    P("")
    P(f"## {TITLES[3]}")
    P("   mean A on VOL under each reading. same-day = after a day-0 partial the rest is sold at the fill on E (close under the fill, or a gap day whose low reached it);")
    P("   slippage = buy and every stop fill 0.05 daily range worse (0.10 under $5), a stated arithmetic adjustment; target-first = a BOUND computed outside the walkers;")
    P("   settled = events whose walk did not end on a truncated / missing window; 120 = the same events walked to 120 sessions where the bars allow (description).")
    ok120 = vol & W["has120"]
    P(f"{'variant':7s} {'primary':>8s} {'same-day':>9s} {'slippage':>9s} {'target-first':>12s} {'both-touch bars':>15s} {'settled only':>12s} {'n settled':>9s} {'at 60 (120-able)':>16s} {'at 120':>8s} {'n':>6s}")
    for v in X.ALL_VARIANTS:
        st = vol & ~W["F"]["degraded"][v]
        a120 = f"{W['M']['A60s'][v][ok120].mean():16.3f} {W['M']['A120'][v][ok120].mean():8.3f} {int(ok120.sum()):6d}" if ok120.any() else f"{'':16s} {'':8s} {'n = 0':>6s}"
        P(f"{v:7s} {A[v][vol].mean():8.3f} {W['M']['Asame'][v][vol].mean():9.3f} {W['M']['Aslip'][v][vol].mean():9.3f} {W['M']['Atf'][v][vol].mean():12.3f} {100 * W['F']['tf'][v][vol].mean():14.2f}% "
          f"{A[v][st].mean():12.3f} {int(st.sum()):9d} {a120}")
    P(f"V0opt   {A['V0opt'][vol].mean():8.3f}   (optimistic day 0: with the open under the level, a low at the stop counts on E only if E closed at or under the stop)")
    P("")
    P(f"## {TITLES[4]}")
    for nm, g in (("VOL", vol), ("REST", rest)):
        w = g & W["big"]
        if not w.any():
            P(f"-- {nm}: +50% winners n = 0"); continue
        den = float((W["maxc"][w] - 1.0).sum())
        P(f"-- {nm}: +50% winners n = {int(w.sum())} of {int(g.sum())} events")
        P(f"{'variant':7s} {'still holding >= 1/3 at the first +50% close':>44s} {'gain kept (sum of P&L % / sum of best-close gain %)':>52s}")
        for v in X.ALL_VARIANTS:
            P(f"{v:7s} {100 * W['F']['hold'][v][w].mean():43.1f}% {100 * W['kept'][v][w].sum() / den:51.1f}%")
    P("")
    P(f"## {TITLES[5]}")
    P("   the three largest (variant minus baseline) trades on VOL, and the mean difference without them")
    for v in X.CANDIDATES:
        b = "V0opt" if v == "V9" else "V0"
        d = (A[v] - A[b])
        idx = np.flatnonzero(vol)[np.argsort(-d[vol])[:3]]
        rest_mean = float((d[vol].sum() - d[idx].sum()) / max(int(vol.sum()) - len(idx), 1))
        P(f"{v:7s} mean {d[vol].mean():7.3f} | without the top three {rest_mean:7.3f} | " + ", ".join(f"{S.ticker.iat[i]} {S.E.iat[i]} {d[i]:+.2f}" for i in idx))
    P("")
    return vol, rest, h1


def table8(S, W, info, pick):
    tr = S.trail.to_numpy(bool); vol = (S.t == 2).to_numpy()
    A = W["M"]["A"]
    P(f"## {TITLES[7]}")
    P(f"   knowable at D: ADR20(D) >= {info['cut']:.4f}% (the 2/3 quantile of the choose events' daily range, fixed from features before any outcome)")
    P(f"   admits n = {int(tr.sum())} of {len(S)}; inside VOL n = {int((tr & vol).sum())} of {int(vol.sum())} VOL; admitted but not VOL n = {int((tr & ~vol).sum())}")
    P(f"{'variant':7s} {'mean A':>8s} {'minus baseline':>14s}")
    for v in X.ALL_VARIANTS:
        b = "V0opt" if v == "V9" else "V0"
        mark = "  <- the pick" if v == pick else ""
        P(f"{v:7s} {A[v][tr].mean():8.3f} {(A[v][tr] - A[b][tr]).mean():14.3f}{mark}")
    P("")


def table9(S, W, lay, rng):
    v2 = (S.t2 == 2).to_numpy(); r2 = S.t2.isin([0, 1]).to_numpy(); v1 = (S.t == 2).to_numpy()
    P(f"   population 2 shares {int((v1 & v2).sum())} of its {int(v2.sum())} top-third events with population 1 - a second look at mostly the same trades; no verdict words")
    table2(S, W, lay, v2, r2, rng, TITLES[8])


# ------------------------------------------------------------------ modes
def out_dir(cfg):
    p = Path(cfg["out"]); p.mkdir(parents=True, exist_ok=True)
    return p


def header(cfg, mode, fork, bar, freeze):
    P(f"# #737 volatile-breakout exits - {mode.upper()} - fork F1({fork}) - minimum gain for V2 / V3: {bar:.2f} A" + ("   *** SYNTHETIC FIXTURE - NOT A RESULT ***" if cfg["synthetic"] else ""))
    P(f"frozen doc sha256 {freeze}; code {json.dumps(code_shas())}")
    P(f"family alpha {X.ALPHA} one-sided, Holm over T1-T4; bootstrap {X.DRAWS} draws, default_rng({X.BOOT_SEED}); horizon {X.H} sessions; seal {SEAL}")
    P("")


def mode_gate(cfg, fork, bar, freeze):
    import test_vx_synthetic as TS
    fns = [f for n, f in sorted(vars(TS).items()) if n.startswith("test_") and callable(f) and not n.startswith("test_e2e")]
    for f in fns:
        f()
    stamp = {"freeze": freeze, "code": code_shas(), "cases": len(fns)}
    (out_dir(cfg) / f"gate_{fork}.json").write_text(json.dumps(stamp, indent=1))
    print(f"SYNTHETIC GATE: {len(fns)} of {len(fns)} hand-built cases passed; stamp written (gate_{fork}.json)")


def mode_choose(cfg, fork, bar, freeze):
    od = out_dir(cfg)
    gp = od / f"gate_{fork}.json"
    stamp = json.loads(gp.read_text()) if gp.exists() else {}
    if stamp.get("freeze") != freeze or stamp.get("code") != code_shas():
        refuse("no synthetic-gate stamp for this doc and this code - run `vx_run.py gate` first")
    op, pp_ = od / f"choose_{fork}.txt", od / f"pick_{fork}.json"
    if op.exists() or pp_.exists():
        refuse(f"{op.name} / {pp_.name} exist - STEP 1 runs once; read the file")
    header(cfg, "choose (STEP 1)", fork, bar, freeze)
    S, info = load_population(cfg, fork, "choose")
    bars = Bars(cfg, S, info["cap"])
    W = walk_all(S, bars, None)
    check_winner_flags(cfg, S, W, info["set_name"])
    P("")
    lay = X.make_layout(S.era, S.month, S.ticker, S.E)
    rng = np.random.default_rng(X.BOOT_SEED)
    vol, rest, h1 = report_common(S, W, lay, info, rng, "choose")
    ch = X.choose_pick(W["M"]["A"], vol, (h1, ~h1), lay, np.random.default_rng(X.BOOT_SEED + 1))
    P(f"## {TITLES[6]}STEP 1: qualification and the pick (choose set, VOL n = {int(vol.sum())})")
    P(f"{'variant':7s} {'minus baseline':>14s} {'bar':>5s} {'SE':>7s} {'diff / SE':>9s} {'half 1':>7s} {'half 2':>7s} {'mean A':>7s} {'tail':>7s} {'V0 tail':>7s}  (i) (ii) (iii)  qualifies")
    for v in X.CANDIDATES:
        r = ch["rows"][v]
        P(f"{v:7s} {r['diff']:14.3f} {X.BAR[v]:5.2f} {r['se']:7.3f} {r['ratio']:9.2f} {r['halves'][0]:7.3f} {r['halves'][1]:7.3f} {r['mean']:7.3f} {100 * r['tail']:6.2f}% {100 * r['tail0']:6.2f}%"
          f"  {'yes' if r['i'] else 'no':>3s} {'yes' if r['ii'] else 'no':>4s} {'yes' if r['iii'] else 'no':>5s}  {'YES' if r['qualifies'] else 'no'}")
    P(f"THE PICK: {ch['pick'] if ch['pick'] else 'NONE - no candidate qualifies (T2-T4 will count as not met)'}")
    P("")
    table8(S, W, info, ch["pick"])
    table9(S, W, lay, rng)
    op.write_text("\n".join(LOG) + "\n")
    pick = {"pick": ch["pick"], "fork": fork, "freeze": freeze, "bar_v2_v3": bar, "choose_output_sha256": sha(op), "code": code_shas()}
    pp_.write_text(json.dumps(pick, indent=1))
    P(f"wrote {op.name} (sha256 {pick['choose_output_sha256']}) and {pp_.name} (sha256 {sha(pp_)})")


def mode_confirm(cfg, fork, bar, freeze):
    od = out_dir(cfg)
    pp_, op = od / f"pick_{fork}.json", od / f"confirm_{fork}.txt"
    if not pp_.exists():
        refuse(f"{pp_.name} does not exist - STEP 1 (choose) has not written a pick; confirm cannot run")
    pk = json.loads(pp_.read_text())
    if pk["freeze"] != freeze or pk["fork"] != fork or pk["code"] != code_shas() or pk["choose_output_sha256"] != sha(od / f"choose_{fork}.txt"):
        refuse("the pick file does not belong to this doc / fork / code / choose output")
    if op.exists():
        refuse(f"{op.name} exists - STEP 2 runs once; read the file")
    pick = pk["pick"]
    header(cfg, "confirm (STEP 2)", fork, bar, freeze)
    P(f"the pick from STEP 1 (pick file sha256 {sha(pp_)}): {pick if pick else 'NONE'}")
    S, info = load_population(cfg, fork, "confirm")
    bars = Bars(cfg, S, info["cap"])
    W = walk_all(S, bars, None)
    check_winner_flags(cfg, S, W, info["set_name"])
    P("")
    lay = X.make_layout(S.era, S.month, S.ticker, S.E)
    rng = np.random.default_rng(X.BOOT_SEED)
    vol, rest, h1 = report_common(S, W, lay, info, rng, "confirm")
    tr = S.trail.to_numpy(bool)
    Mx = W["M"]
    vd = X.confirm_verdict(pick, Mx["A"], Mx["U"], Mx["Aslip"], vol, rest, tr, (h1, ~h1), lay, np.random.default_rng(X.BOOT_SEED + 2))
    P(f"## {TITLES[6]}STEP 2: tests, Holm and the verdict (confirm set, VOL n = {int(vol.sum())}, REST n = {int(rest.sum())})")
    names = {"T1": "T1 the live exit rules at a 1-daily-range stop pay: mean A of V0 on VOL > 0",
             "T2": "T2 the pick pays: mean A of the pick on VOL > 0",
             "T3": "T3 the pick beats its baseline: mean (pick - baseline) on VOL > 0",
             "T4": "T4 only on volatile names: (pick - baseline) on VOL minus on REST > 0, in U"}
    for k in ("T1", "T2", "T3", "T4"):
        if k in vd["tests"]:
            t = vd["tests"][k]
            P(f"{names[k]}\n      estimate {fmt(t)} | SE {t['se']:.4f} (1.35 x block {X.SE_MULT * t['se_boot']:.4f}, two-way {t['se_2way']:.4f}) | t {t['t']:.2f}, df {t['df']} | p {t['p']:.4f} | Holm p {vd['p_holm'][k]:.4f} | {'PASSES' if vd['reject'][k] else 'not met'}")
        else:
            P(f"{names[k]}\n      no pick: counted not met (p = 1, the family stays 4)")
    f = vd["facts"]
    if pick:
        P(f"pick {pick}: minimum gain {f['bar']:.2f} A {'met' if f['bar_ok'] else 'NOT met'}; halves mean A {f['era_mean'][0]:.3f} / {f['era_mean'][1]:.3f}, halves difference {f['era_diff'][0]:.3f} / {f['era_diff'][1]:.3f} -> both above 0: {f['era_ok']};"
          f" tail {100 * f['tail']:.2f}% vs V0 {100 * f['tail0']:.2f}% -> guard {'holds' if f['tail_ok'] else 'FAILS'}; mean A after slippage {f['slip_mean']:.3f} -> {'above 0' if f['slip_ok'] else 'NOT above 0'};"
          f" trailing cut (n = {f['trail_n']}): mean A {f['trail_mean']:.3f}, difference {f['trail_diff']:.3f} -> {'holds' if f['trail_ok'] else 'FAILS'}")
    P(f"V0: mean A {f['v0_mean']:.3f}; halves {f['v0_era'][0]:.3f} / {f['v0_era'][1]:.3f}; after slippage {f['v0_slip']:.3f}")
    P("")
    P(f"VERDICT (row {vd['row']} of the ordered list, first match wins): {vd['verdict']}")
    if vd["row"] == 6:
        P("   \"None of these exits is shown to make the volatile third pay on daily bars with a one-daily-range stop. That is a measurement of eight exits, not a verdict on the stocks.\" + the untried list (doc s8)")
    tags = []
    for nm, key in (("depends on the breakout day's order - needs minutes", "Asame"), ("depends on bar order", "Atf")):
        alt = X.confirm_verdict(pick, Mx[key], Mx["U"], Mx["Aslip"], vol, rest, tr, (h1, ~h1), lay, np.random.default_rng(X.BOOT_SEED + 2), draws=2000)
        if alt["row"] != vd["row"]:
            tags.append(f"{nm} (row {alt['row']} under that reading)")
    if pick and (f["era_mean"][0] > 0) != (f["era_mean"][1] > 0):
        tags.append("one half only")
    P("TAGS: " + ("; ".join(tags) if tags else "none"))
    P("")
    table8(S, W, info, pick)
    table9(S, W, lay, rng)
    op.write_text("\n".join(LOG) + "\n")
    P(f"wrote {op.name} (sha256 {sha(op)})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("gate", "choose", "confirm"))
    ap.add_argument("--freeze", required=True, help="sha256 of the frozen pre-registration doc")
    ap.add_argument("--config", help="SYNTHETIC fixture config (tests only)")
    a = ap.parse_args()
    cfg = REAL
    if a.config:
        cfg = json.loads(Path(a.config).read_text())
        if cfg.get("synthetic") is not True:
            refuse("--config is for synthetic fixtures only")
    fork, bar = read_rulings(cfg["doc"], a.freeze)
    {"gate": mode_gate, "choose": mode_choose, "confirm": mode_confirm}[a.mode](cfg, fork, bar, a.freeze)


if __name__ == "__main__":
    main()
