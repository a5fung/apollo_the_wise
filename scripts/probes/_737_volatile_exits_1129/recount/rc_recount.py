#!/usr/bin/env python3
"""#737 BLIND SECOND READER - recount of the CONFIRM headline (2021-24), population 1 (f01 thirds), from the frozen doc's TEXT.

Doc: docs/analysis/volatile_breakout_exits_prereg_DRAFT_2026-11-29.md (sha256 b8b8ee38...). The first run's code and outputs
(run/vx_*.py, run/out, run/*.out, run/simlog, design/critique.md) were NOT opened. Walkers V0/V1/V2/V3/V6 are hand-coded here
from the doc's words (sec 2-4); V0 is ALSO walked by the registered `consolidation_breakout_pp.walk_pp` (the doc says V0 IS it)
and V1 by `consolidation_breakout.walk_exit` on HIS_EXIT_ARMS["r2_p33_tspd"], as cross-checks only.

READINGS FIXED BEFORE THE RUN
 R1 population: feature table set == CHECK & kept (6,266); f01 thirds within (era, month), min 6 (s2lib.assign_thirds);
    VOL = top third, REST = bottom + middle; asserted against design/layout_confirm_f01.tsv.
 R2 bars: era A cb702_pre_v2/daily_closes_all.csv.gz, era B apollo_data/cb702/sealed/cb702_daily_lt2025.csv.gz (sha asserted),
    every row asserted <= 2024-12-31. O2 truncation copied from stage7/s7_outcomes.py (reads daily_raw_close, the guard files,
    cb702_splits.psv; date-filtered at parse). Window = ticker bars with era calendar index in [ci(E), ci(E)+60], truncated.
    Loader proof: nbars, big, first_hit equal stage7/check_outcomes.tsv.gz on every event.
 R3 day 0 (E0): fill = max(level, oE); stop = fill*(1 - adr20); R = fill - stop. lE <= stop -> -1R all. Else hE >= target ->
    part sold AT the target on E; stop -> fill from session 1. hE is the day-0 peak for the +1R stall test.
 R4 sessions = the ticker's own bars after E inside the window (session j = j-th forward bar).
 R5 per session from E+1: (0) open >= target and no part yet -> part at the OPEN; (1) open <= stop or low <= stop -> remainder at
    open (if open <= stop) else at stop (gap part first); (2) else high >= target -> part AT target; (3) stall test: high >= fill+1R
    on day 0..j marks reached; not reached at the close of session 3 -> all sold at that close; (4) session leg (V0/V2/V3/V6):
    session 3 close > fill and no part yet -> part at that close; any part -> stop = max(stop, fill) from the next session;
    (5) trail: close < SMA(N) of closes incl. today -> remainder at the NEXT open (if none in the walk, falls through);
    (6) j == horizon -> remainder marked at that close. Window ends early -> marked at the last close ("degraded"), counted.
 R6 trail-live: V0/V2/V3/V6 PRIMARY = the doc's literal words "live from session 3" (j >= 3); ALT = walk_pp's code (a part sold
    OR j >= 3). V1 = live only once the third is sold (tested on the session it sells, from E+1; E's close never tested).
    N = 20 for V0/V2/V3/V6; V1: 10 when adr20 > 0.0479 (strict) else 20.
 R7 horizon 60 with E+1..E+60 only (a session-60 trail signal marks at that close). V6: horizon 20, the same bars, so a
    session-20 trail signal fills at the open of session 21.
 R8 A = R * min(1, 0.20*adr20/0.01). Every E0 event trades.
 R9 +50% winners: big == 1 (stage-7 flag, recomputed and asserted). Held = remaining position >= 1/3 - 1e-9 at the close of
    session first_hit, PRIMARY counting every exit at or before that close (a same-session stop / cut / mark counts as sold; a
    trail signal that close sells next open, so still held). ALT: exits AT that session's close (cut / session part / mark) not
    deducted.
"""
import gzip, hashlib, json, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
STUDY = REPO / "scripts/probes/_breakout_winner_study_1124"
sys.path.insert(0, str(STUDY / "stage2"))
sys.path.insert(0, str(REPO))
import s2lib as L  # noqa: E402

DOC = REPO / "docs/analysis/volatile_breakout_exits_prereg_DRAFT_2026-11-29.md"
DOC_SHA = "b8b8ee385cb35c4eaabd2fd0ba1d7e5db1da58cf5de479c46008beaf3c9cb747"
DATA = Path("/Users/alvinfung/apollo_data")
PRE = DATA / "cb702_pre_v2"
SEALED = DATA / "cb702/sealed/cb702_daily_lt2025.csv.gz"
SEALED_SHA = "7ba967a14af4416ce5f1e6052c7e05056256d61a64289feec7982a5f255b49a8"
PRE_SHA = "0d5d2d0eb027abc06e4186ddec7d1e8b1234fd86f92c26798a8e15f113db668d"
CUT = "2024-12-31"
TOL = 0.005
OUT = HERE / "rc_recount.out"
EVT = HERE / "rc_events.tsv.gz"
LOG = []


def P(s=""):
    print(s, flush=True); LOG.append(str(s))


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


t0 = time.time()
assert not OUT.exists(), "captured once - read rc_recount.out"
assert sha(DOC) == DOC_SHA
assert sha(SEALED) == SEALED_SHA and sha(PRE / "daily_closes_all.csv.gz") == PRE_SHA
L.assert_docs()

# ------------------------------------------------------------------ population + thirds
T = L.load()
T = T[(T.set == "CHECK") & (T.kept == True)].reset_index(drop=True)  # noqa: E712
assert len(T) == 6266 and T.E.min() >= "2021-01-04" and T.E.max() <= "2024-10-04"
th = L.assign_thirds(T.f01.to_numpy(float), [T.era.to_numpy(), T.month.to_numpy()], 6)
T["third"] = th
lay = pd.read_csv(HERE.parent / "design/layout_confirm_f01.tsv", sep="\t")
for r in lay.itertuples(index=False):
    m = (T.era == r.era) & (T.month == r.month)
    assert int((T.third[m] == 2).sum()) == r.vol and int(T.third[m].isin([0, 1]).sum()) == r.rest, (r, )
assert (T.third == 2).sum() == 2070 and T.third.isin([0, 1]).sum() == 4193
assert ((T.third == 2) & (T.era == "A")).sum() == 963
P(f"population: {len(T)} confirm events; VOL {int((T.third == 2).sum())} (A 963 / B 1107), REST {int(T.third.isin([0, 1]).sum())}, unassigned {int((T.third < 0).sum())}; layout file matched on all {len(lay)} strata")

EV = pd.read_parquet(DATA / "cb702/bws1124_events_postdrop.parquet", columns=["era", "ci", "ticker", "level", "adr20", "close", "oE", "hE", "lE", "E", "D", "last_ci"])
EV = EV[EV.E >= "2021-01-01"]
X = T[["era", "ci", "D", "E", "ticker", "month", "f01", "third"]].merge(EV, on=["era", "ci", "ticker", "D", "E"], how="left", validate="1:1")
assert X.level.notna().all() and len(X) == len(T)
assert np.allclose(X.f01.to_numpy(float), 100 * X.adr20.to_numpy(float), rtol=1e-8, atol=1e-10), "f01 != 100 x adr20"
P(f"f01 equals 100 x the events parquet adr20 on all events; median adr20 VOL {X.adr20[X.third == 2].median():.4f} REST {X.adr20[X.third.isin([0, 1])].median():.4f}")

# ------------------------------------------------------------------ bars (loader copied from stage7/s7_outcomes.py)
CAL, CIX, CUTCI, LOCI = {}, {}, {}, {}
for e, fn in (("A", "bws1124_eraA_list_ctx.cal.txt"), ("B", "bws1124_eraB_list_ctx.cal.txt")):
    cal = [l.strip() for l in open(DATA / "cb702" / fn)]
    assert cal == sorted(cal) and cal[-1] <= CUT
    CAL[e] = cal; CIX[e] = {d: i for i, d in enumerate(cal)}
    x = X[X.era == e]
    assert all(cal[c] == d and cal[c + 1] == ee for c, d, ee in zip(x.ci, x.D, x.E))
    CUTCI[e] = int(x.ci.max()) + 1 + 60; LOCI[e] = max(int(x.ci.min()) - 60, 0)
    assert CUTCI[e] < len(cal) and cal[CUTCI[e]] <= CUT
need = {e: set(X.ticker[X.era == e]) for e in ("A", "B")}


def read_bars(e, path):
    lo, hi = CAL[e][LOCI[e]], CAL[e][CUTCI[e]]
    rows = {t: [] for t in need[e]}
    n_after = 0
    with gzip.open(path, "rt") as fh:
        for ln in fh:
            t, rest = ln.split(",", 1)
            d = rest[:10]
            if d > CUT:
                n_after += 1
            if t not in rows or d < lo or d > hi:
                continue
            rows[t].append(rest)
    assert n_after == 0, f"{path}: {n_after} rows dated after {CUT} - STOP"
    P(f"era {e} bars {path.name}: every row <= {CUT}; kept {sum(len(v) for v in rows.values()):,} rows ({lo}..{hi})")
    return rows


def arrays(e, rs, raw=None):
    a = sorted((r.rstrip("\n").split(",") for r in rs), key=lambda r: r[0])
    d = [r[0] for r in a]
    assert len(set(d)) == len(d)
    ci = np.array([CIX[e][x] for x in d], dtype=np.int64)
    o, h, l, c = (np.array([float(r[k]) for r in a]) for k in (1, 2, 3, 4))
    F = np.array([raw.get(x, np.nan) for x in d]) / c if raw is not None else np.full(len(d), np.nan)
    return d, ci, o, h, l, c, F


rowsA = read_bars("A", PRE / "daily_closes_all.csv.gz")
rawA = {t: {} for t in need["A"]}
loA, hiA = CAL["A"][LOCI["A"]], CAL["A"][CUTCI["A"]]
with gzip.open(PRE / "daily_raw_close.csv.gz", "rt") as fh:
    for ln in fh:
        t, d, c = ln.rstrip("\n").split(",")
        if t in rawA and loA <= d <= hiA:
            rawA[t][d] = float(c)
rowsB = read_bars("B", SEALED)
BARS = {"A": {t: arrays("A", rowsA[t], rawA[t]) for t in need["A"]}, "B": {t: arrays("B", rowsB[t]) for t in need["B"]}}
del rowsA, rowsB, rawA

GUARD = {"A": {}, "B": {}}
for e, path in (("A", PRE / "symbol_guard.tsv"), ("B", REPO / "scripts/backtest_data_audit/runs_2026-10-23/universe/symbol_guard_B.tsv")):
    gl = path.read_text().splitlines()
    hd = gl[0].split("\t"); ks, kb = hd.index("symbol"), hd.index("breaks")
    for ln in gl[1:]:
        f = ln.split("\t")
        if len(f) > kb and f[kb] and f[ks] in need[e]:
            keep = sorted(x.split(":")[0] for x in f[kb].split(";") if x.split(":")[0] <= CUT)
            if keep:
                GUARD[e][f[ks]] = keep
SPLIT = {}
for ln in (DATA / "cb702/cb702_splits.psv").read_text().splitlines():
    f = ln.split("|")
    if len(f) < 4 or f[1] > CUT:
        continue
    if f[0] in need["B"]:
        SPLIT.setdefault(f[0], set()).add(f[1])


def window(e, t, iE, W=60):
    d, ci, o, h, l, c, F = BARS[e][t]
    i = int(np.searchsorted(ci, iE)); assert ci[i] == iE
    j = int(np.searchsorted(ci, iE + W, side="right"))
    lo, hi = CAL[e][iE + 1], CAL[e][iE + W]
    for g in GUARD[e].get(t, ()):
        if lo <= g <= hi:
            jj = next((p for p in range(i, j) if d[p] >= g), j)
            if jj < j:
                j = jj
            break
    sd = SPLIT.get(t, set()) if e == "B" else None
    for p in range(i + 1, j):
        step = (d[p] in sd) if e == "B" else (np.isfinite(F[p]) and np.isfinite(F[p - 1]) and abs(F[p] / F[p - 1] - 1) > TOL)
        if step:
            mv = c[p] / c[p - 1] - 1
            if mv >= 0.70 or mv <= -0.50:
                j = p
                break
    return i, j


# ------------------------------------------------------------------ own walker (R3-R7)
def walk(*, fill, stop, oE, hE, lE, cb, o, h, l, c, frac, tgt_r, sess_leg, stall, trail, live, horizon, adr20, gap_at_open=True):
    """returns (R, list of (session, frac_sold, at_close))."""
    risk = fill - stop
    ev = []
    if lE <= stop:                                     # day 0 rule 1
        return -1.0, [(0, 1.0, False)]
    target = fill + tgt_r * risk
    cut_lvl = fill + 1.0 * risk
    pnl, rem, part, stop_now = 0.0, 1.0, False, stop
    if hE >= target:                                   # day 0 rule 2
        pnl += (target - fill) * frac; rem -= frac; part = True; ev.append((0, frac, False))
        stop_now = max(stop_now, fill)
    reached = hE >= cut_lvl
    N = 10 if (trail == "speed" and adr20 > 0.0479) else 20
    closes = np.concatenate((np.asarray(cb, float)[-N:], c))
    nb = len(closes) - len(c)
    n = len(c)
    for j in range(1, min(horizon, n) + 1):
        oj, hj, lj, cj = o[j - 1], h[j - 1], l[j - 1], c[j - 1]
        sj = stop_now
        gap = (not part) and oj >= target
        if oj <= sj or lj <= sj:
            if gap:
                px0 = oj if gap_at_open else target
                pnl += (px0 - fill) * frac; rem -= frac; ev.append((j, frac, False))
            px = oj if oj <= sj else sj
            pnl += (px - fill) * rem; ev.append((j, rem, False))
            return pnl / risk, ev
        if gap:
            px0 = oj if gap_at_open else target
            pnl += (px0 - fill) * frac; rem -= frac; part = True; ev.append((j, frac, False)); stop_now = max(stop_now, fill)
        elif (not part) and hj >= target:
            pnl += (target - fill) * frac; rem -= frac; part = True; ev.append((j, frac, False)); stop_now = max(stop_now, fill)
        if stall:
            if not reached and j <= 3 and hj >= cut_lvl:
                reached = True
            if not reached and j == 3:
                pnl += (cj - fill) * rem; ev.append((j, rem, True))
                return pnl / risk, ev
        if sess_leg and (not part) and j == 3 and cj > fill:
            pnl += (cj - fill) * frac; rem -= frac; part = True; ev.append((j, frac, True)); stop_now = max(stop_now, fill)
        if live == "s3":
            tl = j >= 3
        elif live == "pp":
            tl = part or j >= 3
        else:                                          # "part"
            tl = part
        if tl:
            pos = nb + j
            if pos - N >= 0:
                sma = closes[pos - N:pos].mean()
                if cj < sma and j < n:
                    pnl += (o[j] - fill) * rem; ev.append((j + 1, rem, False))
                    return pnl / risk, ev
        if j == horizon:
            pnl += (cj - fill) * rem; ev.append((j, rem, True))
            return pnl / risk, ev
    last = c[n - 1] if n else cb[-1]
    pnl += (last - fill) * rem; ev.append((n, rem, True))
    return pnl / risk, ev


VAR = {  # name: (frac, tgt_r, sess_leg, stall, trail, live, horizon)
    "V0": (1 / 3, 2.0, True, True, "20", "s3", 60),
    "V0_ppcode": (1 / 3, 2.0, True, True, "20", "pp", 60),
    "V0_gaptgt": (1 / 3, 2.0, True, True, "20", "s3", 60),
    "V1": (1 / 3, 2.0, False, False, "speed", "part", 60),
    "V2": (1 / 3, 1.0, True, True, "20", "s3", 60),
    "V2_ppcode": (1 / 3, 1.0, True, True, "20", "pp", 60),
    "V3": (1 / 2, 1.0, True, True, "20", "s3", 60),
    "V3_ppcode": (1 / 2, 1.0, True, True, "20", "pp", 60),
    "V6": (1 / 3, 2.0, True, True, "20", "s3", 20),
    "V6_ppcode": (1 / 3, 2.0, True, True, "20", "pp", 20),
}

# registered walkers (cross-check only)
from agents.market_intelligence import consolidation_breakout as cbm  # noqa: E402
from agents.market_intelligence import consolidation_breakout_pp as ppm  # noqa: E402
assert ppm._BASE is cbm.CUT_EXIT_ARMS["c3_p33_t20_cut3"]
ARM_V1 = cbm.HIS_EXIT_ARMS["r2_p33_tspd"]

CHK = pd.read_csv(STUDY / "stage7/check_outcomes.tsv.gz", sep="\t", dtype={"ticker": str}, keep_default_na=False)
X = X.merge(CHK[["era", "ci", "ticker", "big", "first_hit", "nbars", "truncated"]], on=["era", "ci", "ticker"], how="left", validate="1:1")
assert X.big.notna().all()

rows = []
for r in X.itertuples(index=False):
    iE = int(r.ci) + 1
    i, j = window(r.era, r.ticker, iE)
    d, ci, o, h, l, c, F = BARS[r.era][r.ticker]
    assert d[i] == r.E and abs(o[i] - r.oE) < 1e-9 * max(1, r.oE) and abs(h[i] - r.hE) < 1e-9 * max(1, r.hE) and abs(l[i] - r.lE) < 1e-9 * max(1, r.lE)
    fill = max(float(r.level), float(r.oE)); adr = float(r.adr20); stop = fill * (1 - adr)
    w = c[i:j]
    bg = int(w.max() >= 1.5 * fill)
    q = int(np.argmax(w >= 1.5 * fill)) if bg else -1
    assert j - i == int(r.nbars) and bg == int(r.big) and q == int(r.first_hit), (r.ticker, r.E, j - i, r.nbars, bg, r.big, q, r.first_hit)
    cbf = c[max(0, i - 25):i + 1]                       # closes through E (E's close last)
    assert len(cbf) >= 21
    fo, fh, fl, fc = o[i + 1:j], h[i + 1:j], l[i + 1:j], c[i + 1:j]
    assert len(fc) <= 60
    out = dict(era=r.era, ticker=r.ticker, E=r.E, month=r.month, third=int(r.third), adr20=adr, fill=fill, big=bg, q=q,
               nfwd=len(fc), A_mult=min(1.0, 0.20 * adr / 0.01))
    for nm, (fr, tr, sl, st, trl, lv, hz) in VAR.items():
        R, ev = walk(fill=fill, stop=stop, oE=float(r.oE), hE=float(r.hE), lE=float(r.lE), cb=cbf, o=fo, h=fh, l=fl, c=fc,
                     frac=fr, tgt_r=tr, sess_leg=sl, stall=st, trail=trl, live=lv, horizon=hz, adr20=adr,
                     gap_at_open=(nm != "V0_gaptgt"))
        out[nm] = R
        if bg:
            sold = sum(f for s, f, _ in ev if s <= q)
            sold_alt = sum(f for s, f, ac in ev if s < q or (s == q and not ac))
            out[nm + "_hold"] = int(1 - sold >= 1 / 3 - 1e-9)
            out[nm + "_hold_alt"] = int(1 - sold_alt >= 1 / 3 - 1e-9)
    # registered walk_pp for V0
    risk = fill - stop
    if float(r.lE) <= stop:
        out["V0_walkpp"] = -1.0; out["V1_walkexit"] = -1.0
    else:
        tgt = fill + 2 * risk
        d0 = tgt if float(r.hE) >= tgt else None
        fwd = cbm.DailyBars(list(d[i + 1:j]), fo, fh, fl, fc, np.zeros(len(fc)))
        res = ppm.walk_pp(fill=fill, stop=stop, closes_before=cbf, fwd=fwd, arm_name="pp", adr20=adr, horizon=60,
                          day0_partial_px=d0, day0_peak=float(r.hE))
        out["V0_walkpp"] = res["realized_r"]
        res1 = cbm.walk_exit(fill=fill, stop=stop, closes_before=cbf, fwd=fwd, arm=ARM_V1, adr20=adr, horizon=60, day0_partial_px=d0)
        out["V1_walkexit"] = res1["realized_r"]
    rows.append(out)

Rz = pd.DataFrame(rows)
Rz.to_csv(EVT, sep="\t", index=False, float_format="%.10g", compression={"method": "gzip", "mtime": 0})
P(f"loader proof: nbars, big (+50% flag), first_hit equal stage7/check_outcomes.tsv.gz on all {len(Rz)} events")
P(f"forward bars < 60 (degraded/truncated): VOL {int(((Rz.third == 2) & (Rz.nfwd < 60)).sum())}, REST {int(((Rz.third.isin([0, 1])) & (Rz.nfwd < 60)).sum())}")

names = list(VAR) + ["V0_walkpp", "V1_walkexit"]
grp = {"VOL": Rz.third == 2, "REST": Rz.third.isin([0, 1])}
P("")
P("TABLE - mean A (R after the 20% cap at 1% risk; every event trades), confirm 2021-24, population 1 (f01)")
P(f"{'variant':<12}{'VOL n':>7}{'VOL mean A':>12}{'VOL mean R':>12}{'REST n':>8}{'REST mean A':>13}{'REST mean R':>13}")
for nm in names:
    line = f"{nm:<12}"
    for g, m in grp.items():
        A = Rz[nm][m] * Rz.A_mult[m]
        line += f"{int(m.sum()):>{7 if g == 'VOL' else 8}}{A.mean():>{12 if g == 'VOL' else 13}.4f}{Rz[nm][m].mean():>{12 if g == 'VOL' else 13}.4f}"
    P(line)
m = grp["VOL"]
P("")
for a, b in (("V1", "V0"), ("V1", "V0_ppcode"), ("V2", "V0"), ("V3", "V0"), ("V6", "V0"), ("V2_ppcode", "V0_ppcode"), ("V3_ppcode", "V0_ppcode"), ("V6_ppcode", "V0_ppcode")):
    dlt = (Rz[a] - Rz[b])[m] * Rz.A_mult[m]
    dr = (Rz[a] - Rz[b])[grp["REST"]] * Rz.A_mult[grp["REST"]]
    P(f"{a} - {b}: VOL {dlt.mean():+.4f} A (n {int(m.sum())}) | REST {dr.mean():+.4f} A")
P("")
P(f"own V0 (literal 's3' trail) vs walk_pp: events differing > 1e-9: {int((np.abs(Rz.V0 - Rz.V0_walkpp) > 1e-9).sum())}; own V0_ppcode vs walk_pp: {int((np.abs(Rz.V0_ppcode - Rz.V0_walkpp) > 1e-9).sum())}")
P(f"own V1 vs walk_exit(r2_p33_tspd): events differing > 1e-9: {int((np.abs(Rz.V1 - Rz.V1_walkexit) > 1e-9).sum())}")
P(f"V0 target-at-gap-open vs target-price reading, VOL events differing: {int((np.abs(Rz.V0 - Rz.V0_gaptgt)[m] > 1e-9).sum())}")
P("")
B = Rz[m & (Rz.big == 1)]
P(f"+50% winners in VOL: n {len(B)} ({len(B) / m.sum():.1%} of VOL)")
for nm in ("V0", "V0_ppcode", "V1", "V2", "V3", "V6"):
    P(f"  {nm:<10} holds >= 1/3 at the first +50% close: {int(B[nm + '_hold'].sum())}/{len(B)} = {B[nm + '_hold'].mean():.1%}   (alt reading, same-close exits not deducted: {B[nm + '_hold_alt'].mean():.1%})")
P(f"\nscript sha256 {sha(__file__)} | {time.time() - t0:.0f}s")
OUT.write_text("\n".join(LOG) + "\n")
