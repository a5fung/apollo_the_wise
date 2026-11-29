#!/usr/bin/env python3
"""Breakout scoreboard row S1 — layer: SELECTION (docs/analysis/breakout_scoreboard.md;
registration docs/analysis/scoreboard_s1_our_selection_prereg_2026-11-29.md).

Row 0 (the anchor) = Qullamaggie's 236 stream calls 2017-21 walked by scripts/probes/_705_qm_replay_1023/01_replay.py:
174 filled, +0.64R a filled trade, account 1.85x; row 0c = 200 same-day random picks, median 1.11x.
S1 = the SAME engine, entry, stop, exit, account, dates and candidate rows — only the NAMES change: on each of his 156
call days the names are OUR live breakout list of the night before (`breakout_v1.5-narrow`: the list rules of
`breakout_v1.v1_gates`, the pick model's order, narrow names only), top K where K = his calls that day.

NOTHING about the trade is written here. Every fill, stop, exit, R and account number comes from the anchor module's
own functions, imported (`walk_all`, `walk_event`, `trades_for`, `make_trade`, `simulate`, `sample_control`,
`band_summary`, `stat_row`); the list comes from the live modules, imported (`breakout_v1`, `breakout_v1_list`,
`breakout_v1_pick_model`, the entry module's `narrow_of`) through the 2026-11-14 parity driver `live_night`.

ERA A ONLY. Bars = cb702_pre_v2 (2016-01-04 .. 2022-06-30). The cb702 DAILY EXPORT, CANDIDATES and MINUTES (era B; the
export holds 2025-26 rows) are NEVER opened: the anchor's `load_all` reads them for era B, so this module composes the
era-A half from the anchor's own loaders instead. What IS read under `cb702/qm_streams/`: the three label files (his
stream labels; latest date in them 2023-06-20) and the anchor's published outputs. No DB, no network, no subagent.

Stages
  picks       OUTCOME-FREE. Builds the live list on the night before each of his 156 days, intersects it with that
              day's candidate rows, writes picks.tsv (no price after D, no fill, no R) + picks_nights.tsv and prints
              the counts. Opens no minute file and calls no entry / exit function.
  parity      Row 0 and row 0c rebuilt through the imported anchor and compared with the PUBLISHED files at full
              precision (allowed to read outcomes: they are already published). Never loads picks.tsv.
  --dry-run   parity + the counts of an existing picks.tsv; prints the pins. Computes no S1 outcome.
  (no flag)   THE REAL RUN, once: refuses (exit 2) unless every pin is written under <!-- FREEZE --> in the
              registration, or if an output exists.

    python3 scripts/probes/_scoreboard_s1_1129/s1_run.py picks
    python3 scripts/probes/_scoreboard_s1_1129/s1_run.py --dry-run
    python3 scripts/probes/_scoreboard_s1_1129/s1_run.py
"""
from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import hashlib
import importlib.util
import json
import os
import sys
import time
import zlib
from collections import Counter, defaultdict
from datetime import date

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

ANCHOR_PATH = os.path.join(REPO, "scripts", "probes", "_705_qm_replay_1023", "01_replay.py")
PARITY_PATH = os.path.join(REPO, "scripts", "probes", "_717_pick_live_1114", "01_parity.py")
DOC = os.path.join(REPO, "docs", "analysis", "scoreboard_s1_our_selection_prereg_2026-11-29.md")
PICKS = os.path.join(HERE, "picks.tsv")
NIGHTS = os.path.join(HERE, "picks_nights.tsv")
PICKS_OUT = os.path.join(HERE, "s1_picks.txt")
DRY_OUT = os.path.join(HERE, "s1_dryrun.txt")
RUN_OUT = os.path.join(HERE, "s1_run.txt")
RUN_TRADES = os.path.join(HERE, "s1_trades.tsv")
STOPPED = os.path.join(HERE, "s1_run.STOPPED.txt")
SIC = "/Users/alvinfung/apollo_data/cb702_pre_v2/cb702_sic.psv"
SETUP_VERSION = "breakout_v1.5-narrow"
FIT_LAST_YEAR = 2020            # the pick model was fitted on his 2017-2020 buys: 2017-20 is in-sample for the order
SEAL = "2022-06-30"             # the era-A store's last session; nothing later exists in it

# the live modules whose rules ARE the selection (hashed into the pins)
LIVE = {
    "live_breakout_v1": "agents/market_intelligence/breakout_v1.py",
    "live_breakout_v1_list": "agents/market_intelligence/breakout_v1_list.py",
    "live_pick_model": "agents/market_intelligence/breakout_v1_pick_model.py",
    "live_setup_versions": "agents/market_intelligence/setup_versions.py",
    "live_entry_narrow_of": "agents/market_intelligence/broker/breakout_v1_entry.py",
    "live_cb_module": "agents/market_intelligence/consolidation_breakout.py",
    "replay_store": "scripts/probes/_breakout_v1_replay_1101/v1_replay.py",
    "list_driver": "scripts/probes/_717_pick_live_1114/01_parity.py",
    "list_driver_setup": "scripts/probes/_717_precision_1112/01_precision.py",
    "anchor_module": "scripts/probes/_705_qm_replay_1023/01_replay.py",
    "anchor_runner": "scripts/probes/_cb_backtest/runner.py",
    "anchor_constants": "agents/market_intelligence/constants.py",
}
# the anchor's PUBLISHED row 0 / 0c (docs/analysis/breakout_scoreboard.md; 01_replay.txt)
ROW0 = {"events": 236, "filled": 174, "mature": 174, "mean_r": "+0.639", "final": "1.850", "entered": 146,
        "ctl_events": 23188, "ctl_mature": 17939, "ctl_mean_r": "+0.120", "band_p5": "+0.847", "band_p50": "+1.111",
        "band_p95": "+1.441"}
PICK_COLS = ["E", "D", "k_his", "pick_n", "ticker", "cls", "on_his_base", "list_rank", "rank_among_eligible", "pick_score", "grade",
             "narrow_ratio", "rank_no_sic", "security_type", "base_id", "retrigger", "pivot", "adr20"]


def _load(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


A = _load(ANCHOR_PATH, "_705_qm_replay_anchor")          # the anchor engine, imported read-only (never `main` / `run_replay`:
cb, AR = A.cb, A.R                                       # `run_replay` WRITES the published files)


# ═════════════════════════════════════════════════════════════════════════════════════════════
# era A through the anchor's own loaders (the era-A half of `load_all`, line for line; era B is never opened)
# ═════════════════════════════════════════════════════════════════════════════════════════════
def era_a_stream():
    """The era-A tl candidate stream with the FROZEN Track A classes (pos = his 236, neg = the control, excl)."""
    ls = A.label_sets_from_files()
    candA, _ = A.read_tsv(A.FILES["cand_A"], A.CAND_COLS, keep=A.cand_keep_A)
    ns = A.era_stream("A", candA, ls)
    return ns, candA


def pool_classes(ns) -> dict:
    """{(ticker, E): ('his' | 'control' | 'labelled', row index)} for every tl candidate row on one of his 156 call days.
    'labelled' = the 410 rows the control leaves out (the anchor's rule: the stock's BASE carries a matched label of any
    grade said on or before that row's own E, and the row is not one of the 236) — 314 of them are another crossing of a
    base that holds one of his calls, so 'labelled' is NOT "he passed on it"."""
    c = ns.cls
    out = {}
    for i in np.flatnonzero(c["pos"] | c["neg"] | c["excl"]):
        out[(str(ns.ticker[i]), str(ns.E[i]))] = ("his" if c["pos"][i] else "control" if c["neg"][i] else "labelled", int(i))
    return out


def stamp_event_facts(evs: list, DA, guard: dict, doneA: dict, files: dict, qqq: tuple) -> None:
    """The outcome-free per-event facts, exactly as `load_all` stamps them (QQQ at D, identity break, minute coverage, keep)."""
    qb, qc = qqq
    for ev in evs:
        e_ci = bisect.bisect_left(DA.cal, date.fromisoformat(ev.E))
        assert DA.cal[e_ci].isoformat() == ev.E
        d_ci = e_ci - 1
        p = int(np.searchsorted(qc, d_ci))
        ev.qqq = A.qqq_state_at(qb.c, p) if (p < len(qc) and int(qc[p]) == d_ci) else ""
        lo, eo, _hi = A.window_ords(DA.cal, e_ci, A.BREAK_PRE, A.BREAK_POST)
        ev.break_pre = A.break_in(guard.get(ev.ticker), lo, eo)
        st = doneA.get((ev.E, ev.ticker))
        ev.minutes_state = "ok" if (st == "ok" and ev.E in files) else ("empty" if st == "empty" else "missing")
        ev.keep = ev.minutes_state != "missing" and not ev.break_pre


def load_era_a(say, extra_keys: "list | None" = None) -> dict:
    """The anchor's S for ERA A ONLY. `extra_keys` = (ticker, E) of pool rows outside the anchor's event set (the
    'labelled' rows our list picked): each becomes an `A.Event` built from its candidate row exactly as `build_events`
    builds one, his / ctl / post all False, so it is in no anchor group and no parity number."""
    ns, _cand = era_a_stream()
    c = ns.cls
    got = {"pos_A": int(c["pos"].sum()), "neg_A": int(c["neg"].sum()), "excl_A": int(c["excl"].sum()),
           "post_A": int(c["post"].sum()), "strict_A": int(c["strict"].sum()), "stream_A": len(ns.E),
           "graded_dates_A": int(c["n_gdates"][0])}
    bad = [f"{k}: {v} (registered {A.EXPECT[k]})" for k, v in got.items() if A.EXPECT[k] != v]
    assert not bad, bad
    evs = A.build_events({"A": ns})
    assert sum(x.his for x in evs) == 236 and sum(x.ctl for x in evs) == 23188
    extras = []
    if extra_keys:
        pc = pool_classes(ns)
        have = {(x.ticker, x.E) for x in evs}
        for (t, E) in extra_keys:
            assert (t, E) in pc, (t, E)
            if (t, E) in have:            # a spoken-of row the anchor already walks (its post-E-only events, beside)
                continue
            i = pc[(t, E)][1]
            extras.append(A.Event(era="A", ticker=t, D=str(ns.D[i]), E=E, base_id=str(ns.base_id[i]), retrigger=int(ns.retrigger[i]),
                                  pivot=float(ns.pivot[i]), adr20=float(ns.adr20[i]), year=int(E[:4]), month=E[:7],
                                  early_close=E in A.EARLY_CLOSE))
    need = {ev.ticker for ev in evs + extras} | {"QQQ"}
    t0 = time.time()
    DA, info = A.load_daily_subset(A.FILES["export_A"], keep=need)
    assert DA.cal[-1].isoformat() == SEAL, DA.cal[-1]
    assert len(DA.cal) == A.EXPECT["cal_A"]
    with open(A.FILES["sessions_A"]) as fh:
        assert [ln.strip() for ln in fh if ln.strip()] == [d.isoformat() for d in DA.cal]
    say(f"- era A daily export: {info['rows_kept']:,} of {info['rows_read']:,} rows kept ({len(DA.tickers):,} tickers, "
        f"{DA.cal[0]}..{DA.cal[-1]}) in {time.time() - t0:.0f}s; `cb702/` (era B, holds 2025-26 rows) NOT opened")
    doneA, _ = A.load_done(A.FILES["done_A"])
    guard = AR.load_breaks(A.FILES["guard_A"])
    files = AR.minute_date_files(A.MINUTES["A"])
    qqq = AR.bars_for(DA, DA.tid["QQQ"])
    stamp_event_facts(evs + extras, DA, guard, doneA, files, qqq)
    return dict(evs=evs + extras, extras=extras, Ds={"A": DA, "B": None}, guards={"A": guard, "B": {}},
                files={"A": files, "B": {}}, ns=ns)


# ═════════════════════════════════════════════════════════════════════════════════════════════
# pins
# ═════════════════════════════════════════════════════════════════════════════════════════════
def pins() -> dict:
    p = {k: A.sha(os.path.join(REPO, v)) for k, v in LIVE.items()}
    for k in ("labels_joined", "matched_events", "moments", "cand_A", "export_A", "sessions_A", "guard_A", "done_A"):
        p[k] = A.sha(A.FILES[k])
    p["sic_A"] = A.sha(SIC)
    p["s1_module"] = A.sha(os.path.abspath(__file__))
    p["picks"] = A.sha(PICKS) if os.path.exists(PICKS) else "MISSING (run the picks stage)"
    p["doc_body"] = A.doc_body_sha(DOC) if os.path.exists(DOC) else "MISSING"
    return p


def anchor_pin_drift() -> tuple:
    """(hard, soft). HARD = the anchor's own `PINNED` (its inputs, the frozen fit module, the cb module that holds the
    entry and exit walkers; era-B files left unopened) + the replay module itself (`simulate`, `walk_event`): any drift
    refuses. SOFT = `runner.py` and `constants.py`, which other work has edited since the anchor's 2026-10-23 freeze
    (the 2017-21 re-run scaffold, unrelated constants): reported, and settled by the full-precision parity below —
    every published trade's R, the account's last equity and the band's percentiles must reproduce exactly."""
    tail = open(A.DOC).read().split(A.FREEZE_MARKER, 1)[1]
    hard, soft = [], []
    for k, want in A.PINNED.items():
        if k.endswith("_B"):
            continue                      # era B: never opened here
        path = A.FILES.get(k) or A.CODE.get(k)
        got = A.sha(path)
        if got != want:
            hard.append(f"{k}: {got[:12]} (pinned {want[:12]})")
    for k, into in (("replay_module", hard), ("cb_module", hard), ("runner", soft), ("constants", soft)):
        got = A.sha(A.CODE[k])
        if got not in tail:
            into.append(f"{k}: {got[:12]} is not the hash in the anchor's freeze record")
    return hard, soft


# ═════════════════════════════════════════════════════════════════════════════════════════════
# STAGE picks — outcome-free
# ═════════════════════════════════════════════════════════════════════════════════════════════
def stage_picks() -> int:
    say = A.Say()
    t0 = time.time()
    say("# Scoreboard S1 — the picks (OUTCOME-FREE: bars <= the watch night D only; no minute file, no entry / exit function)")
    from agents.market_intelligence import breakout_v1 as bv
    from agents.market_intelligence import breakout_v1_list as bl
    from agents.market_intelligence import breakout_v1_pick_model as pm
    from agents.market_intelligence.broker.breakout_v1_entry import narrow_of
    from agents.market_intelligence.setup_versions import BREAKOUT_V1, current_setup_version
    ver = current_setup_version(BREAKOUT_V1)
    assert ver == SETUP_VERSION, f"the live breakout version is {ver}, this row was registered for {SETUP_VERSION}"
    assert bl.DEFAULT_RANKING == bl.RANKING_PICK_MODEL
    say(f"- live version {ver}; list order = {bl.DEFAULT_RANKING} (the switch's default; the switch itself is a prod DB row, not read)")
    PAR = _load(PARITY_PATH, "_717_parity_driver")           # `live_night`: the live list code on one era-A night
    P, RS = PAR.P, PAR.R
    S, _nights = P.setup()
    assert S.D.cal[-1].isoformat() == SEAL
    facts, rows_at = P.G["facts"], P.G["rows_at"]
    sic2 = {}
    with open(SIC) as fh:
        for line in fh:
            f = line.rstrip("\n").split("|")
            s = cb.sic2(f[3]) if len(f) > 3 else None
            if s is not None:
                sic2[f[0]] = s
    cal = S.D.cal
    ns, _cand = era_a_stream()
    pc = pool_classes(ns)
    his_by_date = Counter(str(ns.E[i]) for i in np.flatnonzero(ns.cls["pos"]))
    assert len(his_by_date) == 156 and sum(his_by_date.values()) == 236
    pool_by_date = defaultdict(dict)
    for (t, E), (cls, i) in pc.items():
        pool_by_date[E][t] = (cls, i)
    # the anchor's keep rule for every pool row (minute coverage from the fetch log + identity break), outcome-free
    doneA, _ = A.load_done(A.FILES["done_A"])
    guard = AR.load_breaks(A.FILES["guard_A"])
    mfiles = AR.minute_date_files(A.MINUTES["A"])
    cal_ord = [d.toordinal() for d in cal]

    def keep_of(t: str, E: str, e_ci: int) -> bool:
        lo = cal[max(0, e_ci - A.BREAK_PRE)].toordinal()
        st = doneA.get((E, t))
        ms = "ok" if (st == "ok" and E in mfiles) else ("empty" if st == "empty" else "missing")
        return ms != "missing" and not A.break_in(guard.get(t), lo, cal_ord[e_ci])

    picks, nights = [], []
    his_rank_rows = []
    tally = Counter()
    for n_done, E in enumerate(sorted(his_by_date), 1):
        e_ci = bisect.bisect_left(cal, date.fromisoformat(E))
        assert cal[e_ci].isoformat() == E
        ci = e_ci - 1
        D = cal[ci].isoformat()
        pool = pool_by_date[E]
        # the list night IS the candidate rows' own watch night: every pool row's D is the session before E
        assert all(str(ns.D[i]) == D for _c, i in pool.values()), (E, D)
        rows, removed, pick, members, _groups, live_members, summary = PAR.live_night(S, facts, rows_at, sic2, ci)
        assert summary["ranked_by"] == bl.RANKING_PICK_MODEL, summary
        assert all(r["gates"].get("setup_version") == SETUP_VERSION for r in rows)
        # sensitivity: the same night's order with the industry-group input blank on every name (SIC codes are as of 2026)
        alt = bl.pick_scores([dict(r.get("pick_inputs") or {}, group_strength=None) for r in rows]
                             + [dict(x, group_strength=None) for x in pick["extra"]])[:len(rows)]
        on_list = {r["ticker"]: r for r in rows}
        nar = {r["ticker"]: narrow_of({"narrow": r["gates"].get("narrow")}) for r in rows}
        elig = [r for r in rows if r["ticker"] in pool and nar[r["ticker"]]["ok"] and keep_of(r["ticker"], E, e_ci)]
        elig_alt = sorted(((a, r["ticker"]) for r, a in zip(rows, alt) if r["ticker"] in pool and nar[r["ticker"]]["ok"]
                           and keep_of(r["ticker"], E, e_ci) and a is not None), key=lambda x: (-x[0], x[1]))
        alt_rank = {t: k for k, (_a, t) in enumerate(elig_alt, 1)}
        k = his_by_date[E]
        chosen = elig[:k]
        st_of = {m["ticker"]: m.get("st", "") for m in members}
        for j, r in enumerate(chosen, 1):
            t = r["ticker"]
            cls, i = pool[t]
            picks.append([E, D, k, j, t, cls, int(bool(ns.cls["bpos"][i])), r["list_rank"], j, f"{r['pick_score']:.6f}" if r["pick_score"] is not None else "",
                          r.get("grade") or "", "" if nar[t]["ratio"] is None else f"{nar[t]['ratio']:.4f}", alt_rank.get(t, ""),
                          st_of.get(t, ""), str(ns.base_id[i]), int(ns.retrigger[i]), str(ns.pivot[i]), str(ns.adr20[i])])
        chosen_alt = {t for _a, t in elig_alt[:k]}
        tally["picks_changed_with_sic_blank"] += len({r["ticker"] for r in chosen} - chosen_alt)
        his_t = [t for t, (cls, _i) in pool.items() if cls == "his"]
        elig_rank = {r["ticker"]: j for j, r in enumerate(elig, 1)}
        for t in sorted(his_t):
            r = on_list.get(t)
            his_rank_rows.append({"E": E, "ticker": t, "on_list": r is not None, "narrow": bool(r is not None and nar[t]["ok"]),
                                  "list_rank": r["list_rank"] if r else None, "listed_n": len(rows),
                                  "rank_among_eligible": elig_rank.get(t), "picked": t in {x["ticker"] for x in chosen},
                                  "k": k, "year": int(E[:4])})
        n_pool_list = sum(1 for r in rows if r["ticker"] in pool)
        nights.append([E, D, k, len(members), len(rows), sum(1 for r in rows if nar[r["ticker"]]["ok"]), len(pool), n_pool_list,
                       len(elig), len(chosen), sum(1 for t in his_t if t in on_list), sum(1 for t in his_t if t in elig_rank),
                       int(ci + 1 < pm.HISTORY_SESSIONS), int(ci + 1 < pm.YEAR)])
        if n_done % 20 == 0:
            print(f"  {n_done}/156 nights ({time.time() - t0:.0f}s)", flush=True)
    with open(PICKS, "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(PICK_COLS)
        w.writerows(picks)
    NC = ["E", "D", "k_his", "rs_pool_n", "listed_n", "listed_narrow_n", "pool_n", "pool_on_list_n", "eligible_n", "picked_n",
          "his_on_list_n", "his_eligible_n", "store_under_300_sessions", "store_under_252_sessions"]
    with open(NIGHTS, "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(NC)
        w.writerows(nights)
    with open(os.path.join(HERE, "his_calls_on_our_list.tsv"), "w", newline="") as fh:
        cols = ["E", "ticker", "on_list", "narrow", "list_rank", "listed_n", "rank_among_eligible", "picked", "k", "year"]
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(cols)
        for r in his_rank_rows:
            w.writerow(["" if r[c] is None else r[c] for c in cols])
    report_picks(say, tally)
    say(f"\n({time.time() - t0:.0f}s)")
    say.write(PICKS_OUT)
    return 0


def read_tsv_rows(path: str) -> list:
    with open(path) as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def report_picks(say, tally: "Counter | None" = None) -> None:
    """The outcome-free counts of picks.tsv / picks_nights.tsv / his_calls_on_our_list.tsv."""
    picks, nights, his = read_tsv_rows(PICKS), read_tsv_rows(NIGHTS), read_tsv_rows(os.path.join(HERE, "his_calls_on_our_list.tsv"))
    assert len(nights) == 156 and sum(int(n["k_his"]) for n in nights) == 236 and len(his) == 236
    assert all(c not in PICK_COLS for c in ("fill", "stop", "realized_r", "close_E", "high_E"))
    say("\n## The picks (outcome-free)")
    say(f"- picks: {len(picks)} of 236 slots on 156 days (K = his calls that day; a day with fewer eligible names takes what "
        f"exists, never topped up)")
    short = [n for n in nights if int(n["picked_n"]) < int(n["k_his"])]
    say(f"- days short of K: {len(short)} (slots unfilled {sum(int(n['k_his']) - int(n['picked_n']) for n in short)}); "
        f"days with NO eligible name: {sum(1 for n in nights if int(n['picked_n']) == 0)}")
    by_cls = Counter(p["cls"] for p in picks)
    lab_base = sum(1 for p in picks if p["cls"] == "labelled" and p["on_his_base"] == "1")
    say(f"- picks by class: his calls {by_cls['his']}, control rows {by_cls['control']}, rows the control leaves out "
        f"{by_cls['labelled']} (a label of any grade on that base on or before E, not one of the 236; {lab_base} of them are "
        f"another crossing of a base that holds one of his calls; walked by the same `walk_event` in the real run)")
    say(f"- picks on a base that holds one of his calls: {by_cls['his'] + lab_base} of {len(picks)} ({by_cls['his']} the call itself)")
    by_year = Counter(p["E"][:4] for p in picks)
    ky = Counter()
    for n in nights:
        ky[n["E"][:4]] += int(n["k_his"])
    say("- picks by year (his calls that year): " + ", ".join(f"{y} {by_year[y]} ({ky[y]})" for y in sorted(ky)))
    say(f"- picks by security type: " + ", ".join(f"{k or 'unknown'} {v}" for k, v in sorted(Counter(p["security_type"] for p in picks).items())))
    med = lambda xs: float(np.median(xs)) if xs else float("nan")
    say(f"- per night (median over 156): RS pool {med([int(n['rs_pool_n']) for n in nights]):.0f}, on our list "
        f"{med([int(n['listed_n']) for n in nights]):.0f}, of them narrow {med([int(n['listed_narrow_n']) for n in nights]):.0f}; "
        f"that day's candidate rows {med([int(n['pool_n']) for n in nights]):.0f}, of them on our list "
        f"{med([int(n['pool_on_list_n']) for n in nights]):.0f}, eligible (on the list, narrow, walkable) "
        f"{med([int(n['eligible_n']) for n in nights]):.0f}")
    say(f"- nights where the store holds under 300 sessions (the job's 52-week load): "
        f"{sum(int(n['store_under_300_sessions']) for n in nights)}; under 252: {sum(int(n['store_under_252_sessions']) for n in nights)}")
    say("\n## His 236 calls on OUR list the night before (outcome-free)")
    on = [h for h in his if h["on_list"] == "True"]
    nar = [h for h in on if h["narrow"] == "True"]
    el = [h for h in his if h["rank_among_eligible"]]
    pk = [h for h in his if h["picked"] == "True"]
    say(f"- on our list: {len(on)} of 236; of them narrow: {len(nar)}; eligible (narrow + walkable): {len(el)}; "
        f"PICKED (inside our top K that day): {len(pk)}")
    rows = []
    for y in sorted({h["year"] for h in his}) + ["all"]:
        hh = [h for h in his if y == "all" or h["year"] == y]
        o = [h for h in hh if h["on_list"] == "True"]
        e = [h for h in hh if h["rank_among_eligible"]]
        lr = [int(h["list_rank"]) for h in o]
        er = [int(h["rank_among_eligible"]) for h in e]
        rows.append([y, len(hh), len(o), sum(1 for h in o if h["narrow"] == "True"), len(e), sum(1 for h in hh if h["picked"] == "True"),
                     f"{med(lr):.0f}" if lr else "-", f"{med([int(h['listed_n']) for h in o]):.0f}" if o else "-",
                     f"{med(er):.0f}" if er else "-", sum(1 for x in er if x <= 5), sum(1 for x in er if x <= 20)])
    for ln in A.table(["year of E", "his calls n", "on our list", "of them narrow", "eligible", "picked", "median list rank",
                       "median list size", "median rank among eligible", "eligible rank <= 5", "eligible rank <= 20"], rows):
        say(ln)
    if tally is not None:
        say(f"\n- sensitivity (outcome-free): picks that change when the industry-group input is blanked on every name "
            f"(SIC codes are as of 2026, not point-in-time): {tally['picks_changed_with_sic_blank']} of {len(picks)}")


# ═════════════════════════════════════════════════════════════════════════════════════════════
# parity — row 0 and row 0c through the imported anchor, against the PUBLISHED files
# ═════════════════════════════════════════════════════════════════════════════════════════════
def band_draws(T: dict, his_by_date: dict, ctl_by_date: dict) -> list:
    """The anchor's registered band: `run_replay.band_draws` with the registered label (the one line copied: it is a
    nested function there). 200 draws, seed 702; the published percentiles prove the copy."""
    rng = np.random.default_rng([A.SEED, zlib.crc32(f"qm_replay|band|A|{A.BAND_REGISTERED}".encode())])
    out = []
    for _ in range(A.BAND_DRAWS):
        ids, _c = A.sample_control(his_by_date, ctl_by_date, rng, mix=None)
        out.append([T[k] for k in ids if k in T])
    return out


def run_parity(S: dict, say) -> dict:
    """Walk the anchor's event set (+ any extras already in S), rebuild row 0 / 0c, compare with the published files."""
    t0 = time.time()
    res, _tally = A.walk_all(S, lambda *_a, **_k: None)
    T = A.trades_for(S, res, A.ENTRY, A.PRIMARY_ARM)
    evs = S["evs"]
    his = [x for x in evs if x.his and x.keep]
    ctl = [x for x in evs if x.ctl and x.keep]
    calA = S["Ds"]["A"].cal
    row_his, row_ctl = A.stat_row("his", his, T), A.stat_row("control", ctl, T)
    startA = bisect.bisect_left(calA, date.fromisoformat(min(x.E for x in his + ctl)))
    his_trades = [T[(x.era, x.ticker, x.E)] for x in his if (x.era, x.ticker, x.E) in T]
    sim = A.simulate(his_trades, A.PRIMARY_CONFIG, calA, startA)
    his_by_date = Counter(x.E for x in his)
    ctl_by_date = defaultdict(list)
    for x in ctl:
        ctl_by_date[x.E].append((x.era, x.ticker, x.E))
    draws = band_draws(T, his_by_date, ctl_by_date)
    sims = [A.simulate(tr, A.PRIMARY_CONFIG, calA, startA) for tr in draws]
    finals = [s["final"] for s in sims]
    bs = A.band_summary(finals)
    ok = []

    def chk(name, got, want):
        ok.append((name, str(got), str(want), str(got) == str(want)))
    chk("his events n", row_his[1], ROW0["events"])
    chk("his filled n", row_his[2], ROW0["filled"])
    chk("his mature n", row_his[3], ROW0["mature"])
    chk("his mean R per filled trade", row_his[10], ROW0["mean_r"])
    chk("his account, final equity", f"{sim['final']:.3f}", ROW0["final"])
    chk("his account, trades entered", sim["counts"]["entered"], ROW0["entered"])
    chk("control events n", row_ctl[1], ROW0["ctl_events"])
    chk("control mature n", row_ctl[3], ROW0["ctl_mature"])
    chk("control mean R per filled trade", row_ctl[10], ROW0["ctl_mean_r"])
    chk("band final equity 5th pct", A.fmt(bs[5], 3), ROW0["band_p5"])
    chk("band final equity median", A.fmt(bs[50], 3), ROW0["band_p50"])
    chk("band final equity 95th pct", A.fmt(bs[95], 3), ROW0["band_p95"])
    # full precision against the published files
    pub = {}
    with gzip.open(os.path.join(A.OUT_DIR, "trades.tsv.gz"), "rt") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["era"] == "A" and r["variant"] == A.ENTRY and r["arm"] == A.PRIMARY_ARM:
                pub[(r["ticker"], r["E"])] = r["realized_r"]
    mine = {(k[1], k[2]): f"{t.realized_r:.10g}" for k, t in T.items() if not any(k == (x.era, x.ticker, x.E) for x in S.get("extras", []))}
    chk("published trade rows (ORH5, primary exit, era A): same keys", len(set(mine) ^ set(pub)), 0)
    chk("published trade rows: realized R identical (10 significant digits)", sum(1 for k in mine if pub.get(k) != mine[k]), 0)
    last = {}
    with open(os.path.join(A.OUT_DIR, "account_his.tsv")) as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["config"] == "primary":
                last = r
    chk("published account curve, last equity (10 decimals)", f"{sim['final']:.10f}", last.get("equity"))
    with open(os.path.join(A.OUT_DIR, "account_band.tsv")) as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["band"] == A.BAND_REGISTERED and r["config"] == "primary" and r["measure"] == "final":
                for q, c in ((5, "p5"), (50, "p50"), (95, "p95")):
                    chk(f"published band file, final equity {c} (full precision)", bs[q], r[c])
                chk("published band file, share of draws >= his", sum(1 for v in finals if v >= sim["final"]) / len(finals), r["share_ge_his"])
    say("\n## Parity — row 0 and row 0c rebuilt here through the imported anchor, against what is published")
    for ln in A.table(["number", "rebuilt", "published", "same"], [[a, b, c, "yes" if d else "NO"] for a, b, c, d in ok]):
        say(ln)
    allok = all(d for *_x, d in ok)
    say(f"- PARITY: {'EXACT — every number above reproduces' if allok else 'FAILED — the engine at HEAD is not the one that produced row 0; S1 must not run'}"
        f" ({time.time() - t0:.0f}s)")
    return dict(ok=allok, res=res, T=T, his=his, ctl=ctl, calA=calA, startA=startA, sim=sim, sims=sims, finals=finals, bs=bs,
                row_his=row_his, row_ctl=row_ctl)


# ═════════════════════════════════════════════════════════════════════════════════════════════
# main
# ═════════════════════════════════════════════════════════════════════════════════════════════
def print_pins(say) -> tuple:
    p = pins()
    say("\n## Pins (sha256) — every value below goes under `<!-- FREEZE -->` in the registration before the real run")
    for k, v in p.items():
        say(f"- {k}: {v}")
    txt = open(DOC).read() if os.path.exists(DOC) else ""
    tail = txt.split(A.FREEZE_MARKER, 1)[1] if A.FREEZE_MARKER in txt else ""
    miss = [k for k, v in p.items() if v not in tail]
    say(f"- freeze record: {'every pin above is written under the FREEZE marker' if not miss else 'NOT YET under the FREEZE marker: ' + ', '.join(miss)}")
    return p, miss


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("stage", nargs="?", choices=("picks", "parity"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true", help="the real-run code fed HIS calls as the picks: must print row 0 again")
    a = ap.parse_args(argv)
    if a.stage == "picks":
        if os.path.exists(RUN_OUT) or os.path.exists(STOPPED):
            print("REFUSED: the real run already happened; the picks are frozen", file=sys.stderr)
            return 2
        return stage_picks()
    say = A.Say()
    t0 = time.time()
    dry = a.dry_run or a.stage == "parity"
    if a.selftest:
        say("# Scoreboard S1 — SELFTEST: the real-run code fed HIS 236 calls as the picks (published outcomes only; no S1 pick is joined)")
        real_run(say, selftest=True)
        say.write(os.path.join(HERE, "s1_selftest.txt"))
        return 0
    say(f"# Scoreboard S1 — {'DRY RUN (row-0 parity + the outcome-free pick counts; NO S1 outcome computed)' if dry else 'THE REGISTERED RUN'}")
    say(f"# registration: {os.path.relpath(DOC, REPO)}")
    drift, soft = anchor_pin_drift()
    say("- anchor pins (its inputs, the frozen fit module, the cb module with the entry / exit walkers, the replay module): "
        + ("no drift" if not drift else "DRIFT: " + "; ".join(drift)))
    say("- edited since the anchor's freeze (settled by the full-precision parity below, never by this line): "
        + ("; ".join(soft) if soft else "nothing"))
    if drift:
        say("REFUSED: the anchor's pinned engine or inputs changed.")
        say.write(DRY_OUT if dry else STOPPED)
        return 2
    if dry:
        S = load_era_a(say)
        par = run_parity(S, say)
        del par["res"], par["T"]                               # nothing below may touch an outcome
        if a.stage != "parity" and os.path.exists(PICKS):
            report_picks(say)
        print_pins(say)
        say(f"\n## DRY RUN ends here: no S1 pick was joined to a fill, an exit, an R or the account. ({time.time() - t0:.0f}s)")
        say.write(DRY_OUT)
        return 0 if par["ok"] else 3
    # ---------------------------------------------------------------- THE REAL RUN
    if os.path.exists(RUN_OUT) or os.path.exists(STOPPED) or os.path.exists(RUN_TRADES):
        print("REFUSED: an output already exists (the run happens once)", file=sys.stderr)
        return 2
    _p, miss = print_pins(say)
    if miss:
        say("REFUSED: the real run needs every pin above under the FREEZE marker of the registration.")
        print("\n".join(say.lines[-2:]), file=sys.stderr)
        return 2
    try:
        real_run(say)
    except Exception:
        import traceback
        say("\nCRASHED (any outcome printed above is recorded as seen):\n" + traceback.format_exc())
        say.write(STOPPED)
        return 3
    say(f"\n({time.time() - t0:.0f}s)")
    say.write(RUN_OUT)
    return 0


def real_run(say, selftest: bool = False) -> None:
    """The S1 numbers. `selftest` = the SAME code fed HIS 236 calls as the picks (row 0's own, published outcomes): it
    must print row 0 again. It also builds the Events of the real picks' spoken-of rows and checks, on bars <= E only,
    that `walk_event`'s two history asserts will hold for them — then drops them, so no unpublished outcome is computed."""
    real_picks = read_tsv_rows(PICKS)
    extra = [(p["ticker"], p["E"]) for p in real_picks if p["cls"] == "labelled"]
    S = load_era_a(say, extra_keys=extra)
    picks = real_picks
    evmap = {(x.ticker, x.E): x for x in S["evs"]}
    for p in real_picks:                                       # the entry inputs are the CANDIDATE ROW's, never our list's level
        ev = evmap[(p["ticker"], p["E"])]
        assert ev.keep and str(ev.pivot) == str(float(p["pivot"])) and str(ev.adr20) == str(float(p["adr20"])) and ev.D == p["D"], p
    if selftest:
        say(f"- selftest: every one of the {len(real_picks)} real picks maps to a candidate-row Event with the same level, daily range "
            f"and watch night, and is walkable (outcome-free)")
        DA = S["Ds"]["A"]
        for x in S["extras"]:
            bars, cidx = AR.bars_for(DA, DA.tid[x.ticker])
            e = AR.locate_breakout_index(DA.cal, cidx, x.E)
            assert x.keep and bars.dates[e].isoformat() == x.E and e >= cb.MIN_HISTORY \
                and int(cidx[e]) - int(cidx[e - cb.MIN_HISTORY]) == cb.MIN_HISTORY, (x.ticker, x.E)
        say(f"- selftest: the {len(S['extras'])} picks outside the anchor's walked set build as anchor Events, are walkable (minute bars "
            f"fetched, no symbol break, {cb.MIN_HISTORY} consecutive sessions before E) and are then DROPPED: nothing of theirs is walked")
        S["evs"] = [x for x in S["evs"] if not any(x is y for y in S["extras"])]
        S["extras"] = []
        picks = [{"ticker": x.ticker, "E": x.E, "D": x.D, "cls": "his", "list_rank": "", "pivot": str(x.pivot), "adr20": str(x.adr20)}
                 for x in S["evs"] if x.his]
    keys = [(p["ticker"], p["E"]) for p in picks]
    assert len(set(keys)) == len(keys)
    evmap = {(x.ticker, x.E): x for x in S["evs"]}
    par = run_parity(S, say)
    if not par["ok"]:
        raise RuntimeError("row-0 parity failed: S1 is not computed")
    T, calA, startA = par["T"], par["calA"], par["startA"]
    s1_evs = [evmap[k] for k in keys]
    row_s1 = A.stat_row("S1 our selection", s1_evs, T)
    s1_tr = [T[("A", t, E)] for t, E in keys if ("A", t, E) in T]
    sim = A.simulate(s1_tr, A.PRIMARY_CONFIG, calA, startA)
    finals = par["finals"]
    share_ge = sum(1 for v in finals if v >= sim["final"]) / len(finals)
    say("\n## S1 — our selection on his days (the SAME entry, stop, exit and account as row 0)")
    for ln in A.table(A.STAT_HDR, [par["row_his"], par["row_ctl"], row_s1]):
        say(ln)
    hdr = ["row", "picks n", "filled n", "mean R per filled trade", "account (final equity)", "entered", "skipped no room",
           "max drawdown"] + [f"{y} return" for y in A.FORK_YEARS]

    def acc(name, n, row, s):
        return [name, n, row[2], row[10], f"{s['final']:.3f}", s["counts"]["entered"], s["counts"]["skipped_no_room"], A.pct(s["max_dd"])] \
            + [A.pct(s["yearly"].get(y)) for y in A.FORK_YEARS]
    for ln in A.table(hdr, [acc("0 his calls", 236, par["row_his"], par["sim"]), acc("S1 our selection", len(keys), row_s1, sim)]):
        say(ln)
    bs = par["bs"]
    say(f"- where S1 sits in the 200 same-day random-pick accounts (5th {bs[5]:.3f} / median {bs[50]:.3f} / 95th {bs[95]:.3f}): "
        f"S1 {sim['final']:.3f}; {A.pct(share_ge)} of the draws end at or above S1 [NOT like-for-like: S1's pool adds his calls and the "
        f"labelled rows the band never draws] (his calls: "
        f"{A.pct(sum(1 for v in finals if v >= par['sim']['final']) / len(finals))})")
    say("\n## Beside (decides nothing) — in-sample vs out-of-sample for the pick model (fitted on his 2017-2020 buys)")
    rows = []
    for nm, f in ((f"2017-{FIT_LAST_YEAR} (the model's fit years)", lambda x: x.year <= FIT_LAST_YEAR),
                  ("2021 (never fitted on)", lambda x: x.year > FIT_LAST_YEAR)):
        rows.append(A.stat_row("his calls " + nm, [x for x in par["his"] if f(x)], T))
        rows.append(A.stat_row("S1 " + nm, [x for x in s1_evs if f(x)], T))
    for ln in A.table(A.STAT_HDR, rows):
        say(ln)
    y21 = [s["yearly"].get(2021) for s in par["sims"]]
    b21 = A.band_summary(y21)
    say(f"- 2021 account return: S1 {A.pct(sim['yearly'].get(2021))}, his calls {A.pct(par['sim']['yearly'].get(2021))}, the random "
        f"picks 5th {A.pct(b21.get(5))} / median {A.pct(b21.get(50))} / 95th {A.pct(b21.get(95))} (each account compounds from 2017, "
        f"so the 2021 return is on a different base per row)")
    say("\n## Beside — S1 by the class of the picked row")
    rows = [A.stat_row(f"S1 picks that are {nm}", [evmap[(p['ticker'], p['E'])] for p in picks if p["cls"] == c], T)
            for c, nm in (("his", "his calls"), ("control", "control rows"), ("labelled", "rows the control leaves out"))]
    for ln in A.table(A.STAT_HDR, rows):
        say(ln)
    with open(os.devnull if selftest else RUN_TRADES, "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(["E", "ticker", "cls", "list_rank", "entry_status", "entry_reason", "fill", "stop", "status", "mature", "realized_r"])
        for p in picks:
            k = ("A", p["ticker"], p["E"])
            en = par["res"][k][A.ENTRY]["entry"]
            t = T.get(k)
            w.writerow([p["E"], p["ticker"], p["cls"], p["list_rank"], en["status"], en["reason"] or "", en["fill"], en["stop"],
                        t.status if t else "", int(t.mature) if t else "", f"{t.realized_r:.10g}" if t else ""])
    r21 = A.stat_row("S1 2021", [x for x in s1_evs if x.year > FIT_LAST_YEAR], T)
    say("\n## The scoreboard line (2017-20 is in-sample for the pick model: the all-years number is an UPPER BOUND; 2021 is the clean read)")
    say(f"| S1 | selection → OUR live ranking on the same days (UPPER BOUND, pick model fitted on his 2017-20 buys) | ours | ours | ours | "
        f"{row_s1[2]} filled of {len(keys)} picks | {row_s1[10]} (2021 only: {r21[10]}, {r21[2]} filled) | {sim['final']:.2f}x | "
        f"scoreboard_s1_our_selection |")


if __name__ == "__main__":
    sys.exit(main())
