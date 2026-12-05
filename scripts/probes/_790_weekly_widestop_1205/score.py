#!/usr/bin/env python3
"""#790 (a) the PRE-REGISTERED weekly reading and (b) the WIDE-STOP refusal, on the fixed scoreboard (2026-12-05;
offline, $0, research only — no list gate, buy rule, exit, size or safeguard changes with this file).

FRAME (fixed, held from row B1 / N1): every list row of the 266 nights of Qullamaggie's 2017-20 buy windows
      (`_scoreboard_s2_1129/fit_nights_capture.parquet`, 100,033 rows); his 462 fit-year buys (`s2_core.load_buys`);
      a buy's night = `s2_core.choose_night`; eligible = reading passes AND fires on E; rank = the live pick model's
      order among eligible; picked = rank <= 5. Bar = +10 points (>= 143 of 462). Baseline: 97 picked, 108.
(a)   grid + primary FROZEN in prereg.md (commit 0d1ee01c, coverage only, before this file existed):
        WN (weekly swings ratio <= T): (16,k1) (20,k1) (26,k1) (26,k2 PRIMARY); T in {0.4, 0.5, 0.6, 0.7}
        WF (weekly flat, both bands <= B mean weekly ranges): (16,k1 PRIMARY) (20,k1) (26,k1); B in {0.25 .. 2.0}
      slice 200 sessions (live HISTORY_SESSIONS); same plateau rule as 12-04. BB read AFTER scoring from the allowed
      yfinance fixture `bb_bars_2026-12-01.psv`.
(b)   the live refusal (`broker/breakout_v1_entry.evaluate`): stop = the day's low floored to the cent; abstain
      when (level - stop) / level > ADR20 (the list row's `adr20` = capture `in_adr20`); stop >= level is a separate
      zero-range abstain. DAILY-BAR PROXY: live level = max(ORH5, list level) and the low is the running low at the
      tick; here the whole-day low of E (overstates refusals) and (P) the capture's list level (understates level on
      gap-ups) / (S) max(list level, open of E) (a floor on ORH5). Applied to names that FIRE on E only.
BARS  era A only (`apollo_data/cb702_pre_v2/daily_closes_all.csv.gz`, asserted < 2025). The sealed 2025-26 data and
      `apollo_data/cb702/` are NOT opened. The 269-dated-buy fixture route (big winners of 26) reads
      `tests/fixtures/qm_breakout_scorecard/` (all rows < 2025 asserted; its 2021-23 buys are already LOOKED AT).

RUN   python3 scripts/probes/_790_weekly_widestop_1205/score.py   (writes score.out.txt beside it)
"""
import csv, gzip, math, os, sys
from collections import defaultdict
from datetime import date
from multiprocessing import get_context

import numpy as np
import warnings
warnings.filterwarnings('ignore', category=RuntimeWarning)
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "scripts/probes/_scoreboard_s2_1129"))
from agents.market_intelligence import breakout_v1 as bv  # noqa: E402
from agents.market_intelligence import consolidation_breakout as cb  # noqa: E402
from agents.market_intelligence.broker.breakout_v1_entry import stop_from_low  # noqa: E402

CAPTURE = os.path.join(REPO, "scripts/probes/_scoreboard_s2_1129/fit_nights_capture.parquet")
BARS_A = "/Users/alvinfung/apollo_data/cb702_pre_v2/daily_closes_all.csv.gz"
FX = os.path.join(REPO, "tests/fixtures/qm_breakout_scorecard")
SLICE = 200
T_GRID = (0.4, 0.5, 0.6, 0.7)
B_GRID = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
WN_CELLS = ((16, 1), (20, 1), (26, 1), (26, 2))
WF_CELLS = ((16, 1), (20, 1), (26, 1))
PRIMARY = {"WN": (26, 2), "WF": (16, 1)}
PLATEAU_TOL, RECOV_MIN, NOT_NARROW_LISTED = 0.15, 10, 71
OUT = open(os.path.join(HERE, "score.out.txt"), "w")


def w(s=""):
    print(s, flush=True); OUT.write(s + "\n"); OUT.flush()


def weekly(ds, o, h, l, c, D):
    a = max(0, D - SLICE + 1)
    out = {}
    for wk, k in sorted(set(WN_CELLS) | set(WF_CELLS)):
        r = bv.weekly_readings(ds[a:], o[a:], h[a:], l[a:], c[a:], D - a, wk, k=k)
        out[("WN", wk, k)], out[("WF", wk, k)] = r["ratio"], r["flat"]
    return out


def wpass(m, fam, wk, k, x):
    v = m[(fam, wk, k)]
    if fam == "WN":
        return v is not None and v <= x
    return bv.flat_base_pass(v, x)


def measures(ds, o, h, l, c, D):
    rng = (h - l) / c
    out = weekly(ds, o, h, l, c, D)
    out["narrow_ratio"] = bv.swings_shrink_ratio(h, l, D)
    out["adr20"] = bv.adr20_at(rng, D)
    if D + 1 < len(ds):
        out["E"], out["oE"], out["hE"], out["lE"] = ds[D + 1], float(o[D + 1]), float(h[D + 1]), float(l[D + 1])
    else:
        out["E"] = None
    return out


_B = {}


def _work(items):
    out = []
    for tk, rows in items:
        ds, o, h, l, c = _B[tk]
        pos = {d: i for i, d in enumerate(ds)}
        for idx, D_iso in rows:
            D = pos.get(D_iso)
            out.append((idx, None if D is None else measures(ds, o, h, l, c, D)))
    return out


def load_bars(tickers):
    keep = set(tickers)
    per = {}
    with gzip.open(BARS_A, "rt") as fh:
        for ln in fh:
            f = ln.rstrip("\n").split(",")
            if f[0] not in keep:
                continue
            assert f[1] < "2025-01-01", f"era-A bars hold a row dated {f[1]}"
            per.setdefault(f[0], []).append(f[1:7])
    out = {}
    for tk, rr in per.items():
        rr.sort(key=lambda x: x[0])
        out[tk] = ([date.fromisoformat(x[0]) for x in rr],) + tuple(np.array([float(x[k]) for x in rr]) for k in range(1, 5))
    return out


def refused_width(level, low, adr):
    """-> 'wide' | 'zero' | None, the live `evaluate` order (zero-range first, then the width)."""
    stop = stop_from_low(low)
    if stop >= level:
        return "zero"
    if adr is None or not math.isfinite(adr) or adr <= 0:
        return "wide"
    return "wide" if (level - stop) / level > adr else None


def main():
    import s2_core as C
    cap = pd.read_parquet(CAPTURE)
    assert (cap.E <= "2020-12-31").all() and len(cap) == 100033
    w("# #790 (a) pre-registered weekly reading + (b) wide-stop refusal, fixed scoreboard (2026-12-05; outcome-free)")
    global _B
    _B = load_bars(cap.ticker.unique())
    by_t = {}
    for idx, tk, D in zip(cap.index, cap.ticker, cap.D):
        by_t.setdefault(tk, []).append((idx, date.fromisoformat(D)))
    items = list(by_t.items())
    with get_context("fork").Pool(8) as pool:
        res = [r for part in pool.map(_work, [items[i::8] for i in range(8)]) for r in part]
    M = dict(res)
    cap["m"] = [M[i] for i in cap.index]
    assert cap.m.notna().all()

    # ── bridges ──
    rr = np.array([np.nan if m["narrow_ratio"] is None else m["narrow_ratio"] for m in cap.m])
    cr = cap.narrow_ratio.to_numpy(dtype=float)
    same = (np.isnan(rr) & np.isnan(cr)) | (np.abs(rr - cr) < 1e-9)
    w(f"bridge narrow ratio: recomputed == capture on {int(same.sum())} of {len(cap)}")
    assert same.all()
    ad = np.array([np.nan if m["adr20"] is None else m["adr20"] for m in cap.m])
    ca = cap.in_adr20.to_numpy(dtype=float)
    adr_ok = np.abs(ad - ca) <= 1e-9 * np.maximum(1, np.abs(ca))
    w(f"bridge ADR20: era-A recompute == capture in_adr20 on {int(adr_ok.sum())} of {len(cap)}; max abs diff "
      f"{np.nanmax(np.abs(ad - ca)):.3g}")
    e_ok = np.array([m["E"] is not None and m["E"].isoformat() == E for m, E in zip(cap.m, cap.E)])
    hasE = cap.has_e.to_numpy()
    w(f"bridge E: next era-A bar is E on {int(e_ok.sum())}; capture has_e {int(hasE.sum())}; agree {int((e_ok == hasE).sum())}")
    fired_b = np.array([bool(ok and m["hE"] > lv) for ok, m, lv in zip(e_ok & hasE, cap.m, cap.level)])
    fired_c = cap.fired.to_numpy()
    w(f"bridge fired: high(E) > capture level == capture fired on {int((fired_b == fired_c).sum())} of {len(cap)} "
      f"(bars-only fired {int(fired_b.sum())}, capture fired {int(fired_c.sum())})")
    assert (fired_b == fired_c).mean() > 0.999 and adr_ok.mean() > 0.999

    buys = C.load_buys(); fit = [b for b in buys if b["part"] == "fit"]; assert len(fit) == 462
    big_fit = {(b["ticker"], b["lo"]) for b in fit if b["big"]}
    cal = [ln.strip() for ln in open("/Users/alvinfung/apollo_data/cb702_pre_v2/sessions.txt")]
    assert all(cal[ci] == D and cal[ci + 1] == E for ci, D, E in zip(cap.ci, cap.D, cap.E)) and cal[-1] < "2025-01-01"
    need = C.nights_needed(fit, cal, "A")
    NAR = cap.narrow.to_numpy()

    def run(narrow_col, fired_col=None):
        d = cap.assign(narrow=narrow_col, fired=fired_c if fired_col is None else fired_col)
        nights = {int(ci): g.reset_index(drop=True) for ci, g in d.groupby("ci")}
        tabs = {ci: {r["ticker"]: r for r in g[["ticker", "narrow", "fired"]].to_dict("records")} for ci, g in nights.items()}
        st, picked, nel, nel_b, rows = {}, 0, [], [], []
        for ci, g in nights.items():
            nel.append(int((g.narrow & g.fired).sum()))
        for bi, cis in need.items():
            b = fit[bi]
            ci, s = C.choose_night(tabs, b["ticker"], cis); st[s] = st.get(s, 0) + 1
            r = None
            if s in ("narrow_fired", "narrow_not_fired"):
                n = nights[ci]; r = C.rank_among_eligible(n, b["ticker"], C.b0_score(n)); picked += r <= 5
                nel_b.append(int((n.narrow & n.fired).sum()))
            rows.append((b["ticker"], b["lo"], s, r, ci))
        reach = st.get("narrow_fired", 0) + st.get("narrow_not_fired", 0)
        bigl = sum(1 for t, lo, s, r, ci in rows if (t, lo) in big_fit and s in ("narrow_fired", "narrow_not_fired"))
        return {"picked": picked, "st": st, "reach": reach, "big": bigl, "ne": float(np.median(nel)),
                "nel_b": float(np.median(nel_b)), "rows": rows}

    base = run(NAR)
    w(f"live narrow: picked {base['picked']} of 462; his buys on the list {base['reach']}; big winners on the list "
      f"{base['big']} of {len(big_fit)} (fit); median eligible a night {base['ne']:.0f}, on buy nights {base['nel_b']:.0f}")
    assert base["picked"] == 97 and base["nel_b"] == 108 and base["reach"] == 212
    brank = {(t, lo): r for t, lo, s, r, ci in base["rows"]}
    not_narrow = ~NAR

    def row(label, col):
        r = run(col)
        lost = sum(1 for t, lo, s, rk, ci in r["rows"] if brank[(t, lo)] is not None and brank[(t, lo)] <= 5
                   and not (rk is not None and rk <= 5))
        r.update(label=label, pts=(r["picked"] - 97) / 462 * 100, lost=lost, recov=r["reach"] - 212,
                 readm=float((col & not_narrow).sum() / not_narrow.sum()))
        return r

    def fmt(r):
        return (f"{r['label']:<30} picked {r['picked']:>3} ({r['pts']:+5.1f} pts) | lost {r['lost']:>2} | his buys on the "
                f"list {r['reach']:>3} (recov {r['recov']:+4d}) | big {r['big']:>2} of {len(big_fit)} | not-narrow admitted "
                f"{r['readm']:6.1%} | median eligible a night {r['ne']:>4.0f}, on buy nights {r['nel_b']:>4.0f}")

    # ═════════════ (a) the weekly reading ═════════════
    chosen, results = {}, {}
    for fam, cells, xs in (("WN", WN_CELLS, T_GRID), ("WF", WF_CELLS, B_GRID)):
        for wk, k in cells:
            prim = PRIMARY[fam] == (wk, k)
            w(f"\n## {fam} {wk} weeks k={k}{' (PRIMARY)' if prim else ''}")
            uns = sum(1 for m in cap.m if (m[(fam, wk, k)] is None if fam == "WN" else
                                           not (m[(fam, wk, k)] and m[(fam, wk, k)]["n_hi"] >= 2 and m[(fam, wk, k)]["n_lo"] >= 2)))
            w(f"unscored rows (count as NO): {uns} of {len(cap)} ({uns / len(cap):.2%})")
            ors = {}
            for x in xs:
                p = np.array([wpass(m, fam, wk, k, x) for m in cap.m])
                a = row(f"{fam}{wk}k{k} {x} alone", p); w(fmt(a))
                o = row(f"narrow OR {fam}{wk}k{k} {x}", NAR | p); w(fmt(o)); ors[x] = o
                results[(fam, wk, k, x)] = (a, o)
            lift = {x: ((o["recov"] / NOT_NARROW_LISTED) / o["readm"]) if o["readm"] > 0 else 0.0 for x, o in ors.items()}
            elig = {x: ors[x]["recov"] >= RECOV_MIN for x in xs}
            plat = [x for i, x in enumerate(xs) if elig[x] and all(
                elig[y] and abs(lift[y] - lift[x]) <= PLATEAU_TOL * lift[x] for y in [xs[j] for j in (i - 1, i + 1) if 0 <= j < len(xs)])]
            w("lift (recov/71 / not-narrow admitted): " + ", ".join(f"{x}: {lift[x]:.2f}{'*' if x in plat else ''}" for x in xs))
            pick = max(plat, key=lambda x: (round(lift[x], 9), -xs.index(x))) if plat else None
            w(f"plateau cells: {plat or 'none'}; chosen: {pick if pick is not None else 'NO PLATEAU'}")
            chosen[(fam, wk, k)] = pick
    w("\n## chosen: " + str(chosen))

    # ── big winners of 26 (the 269-dated-buy fixture route, fixtures.py's columns) ──
    fx_rows = fixture_rows()
    nar = [g["narrow"]["pass"] for _r, g, _m, _e in fx_rows]
    big = [r["big_winner"] == "1" for r, _g, _m, _e in fx_rows]
    w(f"\n## big winners of 26 (269 dated buys, fixture bars; includes 2021-23 buys, already LOOKED AT)")
    w(f"live narrow: big winners narrow {sum(a and b for a, b in zip(nar, big))} of {sum(big)}")
    for (fam, wk, k), x in chosen.items():
        for xx in ([x] if x is not None else []) + ([0.6] if fam == "WN" and x != 0.6 else []) + ([2.0] if fam == "WF" and x != 2.0 else []):
            p = [wpass(m, fam, wk, k, xx) for _r, _g, m, _e in fx_rows]
            o = [a or b for a, b in zip(nar, p)]
            tag = "chosen" if xx == x else "ref, not chosen"
            w(f"{fam}{wk}k{k} {xx} ({tag}): alone big {sum(a and b for a, b in zip(p, big)):>2} of 26 | narrow OR it big "
              f"{sum(a and b for a, b in zip(o, big)):>2} of 26")

    # ── BB at the frozen primary (read AFTER the scores; allowed yfinance fixture) ──
    w("\n## BB (tests/fixtures/qm_breakout_scorecard/bb_bars_2026-12-01.psv, yfinance) at the frozen primary")
    rows_bb = [ln.strip().split("|") for ln in open(os.path.join(FX, "bb_bars_2026-12-01.psv")) if ln[:2] == "20"]
    ds = [date.fromisoformat(r[0]) for r in rows_bb]
    o, h, l, c = (np.array([float(r[k]) for r in rows_bb]) for k in (1, 2, 3, 4))
    for D, dd in enumerate(ds):
        if not (date(2026, 11, 12) <= dd <= date(2026, 12, 1)):      # every fixture session BB was on the list
            continue
        n = dd.isoformat()
        m = weekly(ds, o, h, l, c, D)
        wn, wf = m[("WN", 26, 2)], m[("WF", 16, 1)]
        wfs = ("unscored" if not (wf and wf["n_hi"] >= 2 and wf["n_lo"] >= 2) else
               f"hi band {wf['hi_band']:.2f}, lo band {wf['lo_band']:.2f} (highs {wf['n_hi']}, lows {wf['n_lo']})")
        cz = chosen.get(("WN", 26, 2)); cf = chosen.get(("WF", 16, 1))
        w(f"BB {n}: WN26k2 ratio {'unscored' if wn is None else f'{wn:.3f}'}"
          f"{'' if cz is None or wn is None else (' PASS' if wn <= cz else ' fail') + f' at chosen {cz}'} | WF16k1 {wfs}"
          f"{'' if cf is None else (' PASS' if bv.flat_base_pass(wf, cf) else ' fail') + f' at chosen {cf}'}")

    # ═════════════ (b) the wide-stop refusal ═════════════
    w("\n## (b) wide-stop refusal (daily-bar proxy; applied to names that fire on E)")
    adr = cap.in_adr20.to_numpy(dtype=float)
    lv = cap.level.to_numpy(dtype=float)
    for tag, level_of in (("P list level", lambda i, m: lv[i]), ("S max(list level, open E)", lambda i, m: max(lv[i], m["oE"]))):
        why = np.array([refused_width(level_of(i, m), m["lE"], adr[i]) if fired_c[i] else None for i, m in enumerate(cap.m)],
                       dtype=object)
        wide = np.array([x == "wide" for x in why]); zero = np.array([x == "zero" for x in why])
        refused = wide | zero
        w(f"\n### variant {tag}")
        w(f"fired list rows {int(fired_c.sum())}: width-refused {int(wide.sum())} ({wide.sum() / fired_c.sum():.1%}), "
          f"zero-range {int(zero.sum())}")
        el = NAR & fired_c
        w(f"eligible (narrow & fired) rows {int(el.sum())}: refused {int((el & refused).sum())} ({(el & refused).sum() / el.sum():.1%})")
        dd = cap.assign(el=el, rf=el & refused, fr=fired_c, frf=fired_c & refused)
        g = dd.groupby("ci")[["el", "rf", "fr", "frf"]].sum()
        bn = sorted({ci for t, lo, s, r, ci in base["rows"] if s == "narrow_fired"})
        w(f"names refused a night (median over 266 nights): eligible {g.rf.median():.0f} of {g.el.median():.0f}; all fired "
          f"list names {g.frf.median():.0f} of {g.fr.median():.0f} | on his buy nights: eligible {g.loc[bn].rf.median():.0f} "
          f"of {g.loc[bn].el.median():.0f}")
        # fixed-rank drops: his buys on their (baseline) night
        key = {(int(ci), t): i for i, (ci, t) in enumerate(zip(cap.ci, cap.ticker))}
        fired_b_ = [(t, lo, r, ci) for t, lo, s, r, ci in base["rows"] if s == "narrow_fired"]
        drop_f = [(t, lo, r) for t, lo, r, ci in fired_b_ if refused[key[(ci, t)]]]
        n_wide = sum(1 for t, lo, r, ci in fired_b_ if wide[key[(ci, t)]])
        drop_p = [x for x in drop_f if x[2] <= 5]
        drop_big = [x for x in drop_f if (x[0], x[1]) in big_fit]
        w(f"his buys that fire on their night: {len(fired_b_)}; the refusal drops {len(drop_f)} "
          f"(width {n_wide}, zero-range {len(drop_f) - n_wide}); "
          f"of the {base['picked']} picked: drops {len(drop_p)}; big winners (fit, of {len(big_fit)}) dropped: "
          f"{sorted((t, lo) for t, lo, r in drop_big) or 'none'}")
        rr_ = run(NAR, fired_c & ~refused)
        buy0 = sum(1 for t, lo, s, r, ci in base["rows"] if s == "narrow_fired" and r <= 5)
        buy1 = sum(1 for t, lo, s, r, ci in rr_["rows"] if s == "narrow_fired" and r <= 5)
        w(f"BUYABLE picks (top 5 AND fires AND not refused on that night): {buy0} today -> {buy1} with the refusal "
          f"({buy1 - buy0:+d}); the scoreboard's ranking-only 'picked' below still counts a refused buy it ranks")
        w(f"re-ranked (refused names leave eligible, slots free up; a refused buy may take a later night of its window): "
          f"picked {rr_['picked']} of 462 ({(rr_['picked'] - 97) / 462 * 100:+.1f} pts); states {rr_['st']}; median "
          f"eligible on buy nights {rr_['nel_b']:.0f}")
        w(f"picked buys refused (sample): {sorted(drop_p)[:12]}")
        # the ORIGINAL list (no narrow filter): his listed buys that fire on their night and are refused
        allT = np.ones(len(cap), dtype=bool)
        ro = run(allT)
        fo = [(t, lo, r, ci) for t, lo, s_, r, ci in ro["rows"] if s_ == "narrow_fired"]
        dro = [(t, lo, r) for t, lo, r, ci in fo if refused[key[(ci, t)]]]
        w(f"ORIGINAL list (every listed name eligible): his buys that fire on their night {len(fo)}; refused {len(dro)}; "
          f"of the {ro['picked']} picked on that list: refused {sum(1 for x in dro if x[2] <= 5)}; big (fit) refused "
          f"{sorted((t, lo) for t, lo, r in dro if (t, lo) in big_fit) or 'none'}")
        # the 26 big winners (269-dated fixture route): narrow on the fixture's own v1_gates AND fires on E AND refused
        fb = [(r["sym"], r["E"], refused_width(max(g["level"], e[0]) if tag[0] == "S" else g["level"], e[2], g["adr20"]))
              for r, g, m, e in fx_rows if r["big_winner"] == "1" and g["narrow"]["pass"] and e and g["level"] and e[1] > g["level"]]
        w(f"big winners (of 26, fixture route): narrow and fire on E {len(fb)}; refused {sum(1 for x in fb if x[2])}: "
          f"{[(a, b, x) for a, b, x in fb if x] or 'none'}")


BB_LIVE = {"2026-11-17": (9.38, 0.0624), "2026-11-19": (9.22, 0.0628), "2026-11-20": (8.90, 0.0616),
           "2026-11-24": (8.87, 0.0616), "2026-11-25": (8.59, 0.0605)}   # live level / ADR20 (`_bb_1202/q3.out`)


def bb_refusal_check():
    """Does the daily proxy refuse BB on its 5 live refusal days? Level = v1_gates' list level at D (fixture bars,
    rs_best forced 99: the level does not depend on RS) and max(list, open E); ADR20 = v1_gates'; low = the whole day."""
    rows_bb = [ln.strip().split("|") for ln in open(os.path.join(FX, "bb_bars_2026-12-01.psv")) if ln[:2] == "20"]
    ds = [date.fromisoformat(r[0]) for r in rows_bb]
    o, h, l, c, v = (np.array([float(r[k]) for r in rows_bb]) for k in (1, 2, 3, 4, 5))
    bars = cb.daily_bars_from_arrays(ds, o, h, l, c, v)
    w("\n## BB live refusals vs the daily proxy (only tests the refuse direction)")
    for E, (lv_live, adr_live) in BB_LIVE.items():
        Ei = ds.index(date.fromisoformat(E)); D = Ei - 1
        g = bv.v1_gates(bars, D, rs_best=99.0)
        lvP, lvS = g["level"], max(g["level"], o[Ei])
        w(f"BB E {E}: live level {lv_live} adr {adr_live:.2%} | proxy list level {lvP:.2f} adr {g['adr20']:.2%} open {o[Ei]} "
          f"low {l[Ei]} high {h[Ei]} | P: {refused_width(lvP, l[Ei], g['adr20']) or 'buy'}; S: {refused_width(lvS, l[Ei], g['adr20']) or 'buy'}")


def fixture_rows():
    buys = list(csv.DictReader(open(os.path.join(FX, "buys.tsv")), delimiter="\t"))
    assert len(buys) == 269 and all(r["E"] < "2025-01-01" for r in buys)
    by = defaultdict(list)
    with gzip.open(os.path.join(FX, "bars.psv.gz"), "rt") as f:
        for r in csv.DictReader(f, delimiter="|"):
            assert r["date"] < "2025-01-01"
            by[r["eid"]].append(r)
    rows = []
    for r in buys:
        rr = sorted(by[r["eid"]], key=lambda x: x["date"])
        ds = [date.fromisoformat(x["date"]) for x in rr]
        o, h, l, c, v = (np.array([float(x[k]) for x in rr]) for k in "ohlcv")
        D = ds.index(date.fromisoformat(r["D"]))
        g = bv.v1_gates(cb.daily_bars_from_arrays(ds, o, h, l, c, v), D, rs_best=float(r["rs_best"]),
                        raw_close=float(r["raw_close_D"]))
        eb = (float(o[D + 1]), float(h[D + 1]), float(l[D + 1])) if D + 1 < len(ds) and ds[D + 1].isoformat() == r["E"] else None
        rows.append((r, g, weekly(ds, o, h, l, c, D), eb))
    assert sum(g["narrow"]["pass"] for _r, g, _m, _e in rows) == 203
    return rows


if __name__ == "__main__":
    main()
    bb_refusal_check()
