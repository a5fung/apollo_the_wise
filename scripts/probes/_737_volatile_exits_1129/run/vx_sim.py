#!/usr/bin/env python3
"""#737 - the decision rule calibrated END TO END on SYNTHETIC price paths (doc s6). NO REAL PRICE AFTER D IS READ.

Real inputs, all knowable at D: each kept event's era, calendar index, month, ticker, ADR20(D), level / close(D), its third and
price - the stage-1f feature table and THREE columns of the events parquet (level, adr20, close). E's bar and every later bar
are SIMULATED. Each replication then runs the frozen rule exactly as the run will, through vx_lib: day 0 -> the registered
walkers -> A / U / slippage -> STEP 1 pick on the choose set -> STEP 2 tests, Holm, the ordered verdict list on the confirm set.

Worlds (a stated guess of a path model, not fitted to anything; 26 intraday steps a session, fat-tailed, a shared market factor,
the break day redrawn until it takes out the level; every world's drift starts the session AFTER E; M = intraday steps):
  0 NO EDGE         no drift.
  1 PLANTED TAIL    17% of events run to about +90% over 45 sessions (a % move, the same for every name); the rest fade.
  2 POP AND FADE    his hypothesis as a world: 60% of events pop for ONE session (+1.3 daily ranges) and then fade for 5
                    (-0.6 a session) - a +1R touch that is back under the fill by the session-3 close; 8% run to about +60% over 45
                    sessions; 32% have no drift.
  3 UNIFORM GAIN    the planted tail in DAILY RANGES (17% run +12 daily ranges over 45 sessions; the rest fade), every move
                    after E in units of the level x the name's daily range: the same world for every name in its own
                    daily-range unit, so T4 must read about 0.
usage: vx_sim.py <world 0|1|2|3> <fork a|b> <reps> <seed> [boot draws, default 300]
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "_breakout_winner_study_1124" / "stage2"))
import s2lib as L          # noqa: E402
import vx_lib as X         # noqa: E402

import os
M, PRE, H = int(os.environ.get('VX_SIM_STEPS', '26')), 25, X.H      # VX_SIM_STEPS: the grid check of doc s6 only
RHO, PWIN, PWIN2, PPOP, POP_UP, POP_DOWN, FADE_N = 0.25, 0.17, 0.08, 0.60, 1.3, 0.6, 5
EMB = {"a": "2020-10-06", "b": "2019-10-04"}
TRAIL_CUT = {"a": 5.8850, "b": 5.2753}            # f01 (ADR20 in percent), vx_prefreeze_counts.txt
BAR_PT = os.environ.get('VX_BAR_PT')                              # fork F5 reading: the V2 / V3 bar (default: vx_lib's)
if BAR_PT:
    X.BAR['V2'] = X.BAR['V3'] = float(BAR_PT)
TAG = ('' if M == 26 else f'_steps{M}') + (f'_barpt{BAR_PT}' if BAR_PT else '')
SIMV = ("V0", "V1", "V2", "V3", "V5", "V6", "V7", "V9", "V8")
WORLD_NAME = {0: "NO EDGE (no drift)", 1: "PLANTED TAIL (17% run to about +90%, a % move)", 2: "POP AND FADE (60% pop one session then fade under the fill, 8% run to about +60%, 32% no drift)",
              3: "UNIFORM GAIN (17% run +12 daily ranges; the same world for every name in its own unit)"}


def load_inputs(fork):
    """OUTCOME-FREE: the feature table + level / adr20 / close(D). Returns one frame: choose VOL events then every confirm event."""
    T = L.load()
    K, D, C = L.kept_events(T)
    for Y in (D, C):
        Y["t"] = L.assign_thirds(Y.f01.to_numpy(float), [Y.era.to_numpy(), Y.month.to_numpy()], L.MIN_MONTH)
    if fork == "a":
        ch, cf = D[D.E <= EMB["a"]], C
        hv_ch = lambda Y: Y.E <= "2019-12-31"
        hv_cf = lambda Y: Y.era == "A"
    else:
        ch, cf = D[D.E <= EMB["b"]], D[(D.E >= "2020-01-01") & (D.E <= EMB["a"])]
        hv_ch = lambda Y: Y.E <= "2018-06-30"
        hv_cf = lambda Y: Y.E <= "2020-05-31"
    ch = ch[ch.t == 2].assign(set="choose"); ch["half"] = hv_ch(ch).to_numpy()
    cf = cf.assign(set="confirm"); cf["half"] = hv_cf(cf).to_numpy()
    Z = pd.concat([ch, cf], ignore_index=True)
    EV = pd.read_parquet("/Users/alvinfung/apollo_data/cb702/bws1124_events_postdrop.parquet", columns=["era", "ci", "ticker", "D", "E", "level", "adr20", "close"])
    Z = Z.merge(EV, on=["era", "ci", "ticker", "D", "E"], how="left", validate="1:1")
    assert Z.level.notna().all() and Z.E.max() <= "2024-12-31"
    Z["price"] = Z.f02.where(Z.f02.notna(), Z.close)
    return Z[["set", "half", "era", "ci", "month", "ticker", "E", "t", "f01", "price", "level", "adr20", "close"]]


def t_unit(rng, size):
    return rng.standard_t(4, size) / np.sqrt(2.0)


def simulate(rng, Z, world):
    """per event: pre closes (PRE, ending at D), E's open/high/low/close + its intraday path, forward O/H/L/C (H sessions)."""
    N = len(Z)
    adr = Z.adr20.to_numpy(float); cD = Z.close.to_numpy(float); tgt = (Z.level / Z.close).to_numpy(float)
    era = (Z.era == "B").to_numpy(int); ci = Z.ci.to_numpy(int)
    s_i = adr / 1.6; s_o = 0.5 * s_i
    cimax = int(ci.max()) + H + 3
    fo = rng.standard_normal((2, cimax)); fi = rng.standard_normal((2, cimax, M))
    volm = np.exp(0.35 * rng.standard_normal((N, H + 1)) - 0.35 ** 2 / 2)
    sq, sq1 = np.sqrt(RHO), np.sqrt(1 - RHO)
    # ---- E: gap then M steps, redrawn until the high reaches the level; the fill is AT the level when the open is under it
    def e_draw(idx):
        k = len(idx)
        g = np.clip(s_o[idx] * volm[idx, 0] * (sq * fo[era[idx], ci[idx] + 1] + sq1 * t_unit(rng, k)), -0.6, 1.5)
        st = np.clip((s_i[idx, None] * volm[idx, 0][:, None] / np.sqrt(M)) * (sq * fi[era[idx], ci[idx] + 1] + sq1 * t_unit(rng, (k, M))), -0.6, 1.5)
        return (1 + g)[:, None] * np.concatenate([np.ones((k, 1)), np.cumprod(1 + st, axis=1)], axis=1)
    allidx = np.arange(N)
    pathE = e_draw(allidx)
    for _ in range(400):
        need = np.flatnonzero(pathE.max(axis=1) < tgt)
        if len(need) == 0:
            break
        pathE[need] = e_draw(need)
    need = np.flatnonzero(pathE.max(axis=1) < tgt)
    if len(need):
        pathE[need] *= (tgt[need] / pathE[need].max(axis=1) * (1 + 1e-9))[:, None]
    j = np.argmax(pathE >= tgt[:, None], axis=1)
    scale = np.where(j > 0, tgt / pathE[allidx, j], 1.0)
    pathE = np.where(np.arange(M + 1)[None, :] >= j[:, None], pathE * scale[:, None], pathE) * cD[:, None]
    # ---- pre closes (no factor needed: only the 20-day average reads them)
    r = np.sqrt(s_i ** 2 + s_o ** 2)[:, None] * rng.standard_normal((N, PRE - 1))
    pre = np.concatenate([cD[:, None] / np.cumprod(1 + np.clip(r, -0.5, 1.0), axis=1)[:, ::-1], cD[:, None]], axis=1)
    # ---- forward sessions, sequential (world 2's pull depends on the price)
    DD = np.zeros((N, H))                                      # per-session drift (a simple return) for sessions E+1..E+H
    if world in (1, 3):
        win = rng.random(N) < PWIN
        DD[:] = (-0.05 * s_i)[:, None]
        DD[win] = 0.0
        DD[win, :45] = (1.9 ** (1 / 45) - 1) if world == 1 else (12.0 * adr[win] / 45)[:, None]
    elif world == 2:
        u = rng.random(N)
        run_ = u < PWIN2
        pop = (u >= PWIN2) & (u < PWIN2 + PPOP)
        DD[run_, :45] = 1.6 ** (1 / 45) - 1
        k = rng.integers(1, 2, N)                              # the pop lasts one session (POP_N = 1), the fade the next FADE_N
        d_ix = np.arange(H)[None, :]
        DD = np.where(pop[:, None] & (d_ix < k[:, None]), (POP_UP * adr)[:, None], DD)
        DD = np.where(pop[:, None] & (d_ix >= k[:, None]) & (d_ix < k[:, None] + FADE_N), (-POP_DOWN * adr)[:, None], DD)
    p = pathE[:, -1].copy()
    lvl = Z.level.to_numpy(float)
    O = np.empty((N, H)); Hh = np.empty((N, H)); Ll = np.empty((N, H)); Cc = np.empty((N, H))
    eo = t_unit(rng, (N, H)); ei = t_unit(rng, (N, H, M)).astype(np.float32)
    add = world == 3                                           # world 3 moves in units of the LEVEL (additive), so every name's path is
    for d in range(1, H + 1):                                  # the same in its own daily-range unit; the others move in % of the price
        cal = ci + 1 + d
        g = np.clip(s_o * volm[:, d] * (sq * fo[era, cal] + sq1 * eo[:, d - 1]), -0.6, 1.5)
        p = np.maximum(p + lvl * g, 0.05 * lvl) if add else p * (1 + g)
        O[:, d - 1] = p
        hi = p.copy(); lo = p.copy()
        sc = s_i * volm[:, d] / np.sqrt(M)
        f = fi[era, cal]
        dr = DD[:, d - 1] / M
        for m in range(M):
            st = np.clip(sc * (sq * f[:, m] + sq1 * ei[:, d - 1, m]) + dr, -0.6, 1.5)
            p = np.maximum(p + lvl * st, 0.05 * lvl) if add else p * (1 + st)
            np.maximum(hi, p, out=hi); np.minimum(lo, p, out=lo)
        Hh[:, d - 1] = hi; Ll[:, d - 1] = lo; Cc[:, d - 1] = p
    return pre, pathE, O, Hh, Ll, Cc, j


def run(world, fork, reps, seed, draws):
    Z = load_inputs(fork)
    N = len(Z)
    is_ch = (Z.set == "choose").to_numpy(); is_cf = ~is_ch
    lay_ch = X.make_layout(Z.era[is_ch], Z.month[is_ch], Z.ticker[is_ch], Z.E[is_ch])
    lay_cf = X.make_layout(Z.era[is_cf], Z.month[is_cf], Z.ticker[is_cf], Z.E[is_cf])
    Zc = Z[is_cf]
    vol = (Zc.t == 2).to_numpy(); rest = Zc.t.isin([0, 1]).to_numpy(); trail = (Zc.f01 >= TRAIL_CUT[fork]).to_numpy()
    halves_cf = (Zc.half.to_numpy(bool), ~Zc.half.to_numpy(bool))
    hc = Z.half[is_ch].to_numpy(bool); halves_ch = (hc, ~hc)
    vol_ch = np.ones(int(is_ch.sum()), bool)
    level = Z.level.to_numpy(float); adr = Z.adr20.to_numpy(float); price = Z.price.to_numpy(float)
    names = SIMV + ("V0opt",)
    out = []
    t0 = time.time()
    for rep in range(reps):
        rng = np.random.default_rng([seed, world, rep])
        pre, pathE, O, Hh, Ll, Cc, jf = simulate(rng, Z, world)
        A = {v: np.zeros(N) for v in names}; U = {v: np.zeros(N) for v in names}; AS = {v: np.zeros(N) for v in names}
        for i in range(N):
            pe = pathE[i]
            ev = X.EvBars(level[i], adr[i], float(pe[0]), max(float(pe.max()), level[i]), float(pe.min()), float(pe[-1]),
                          np.append(pre[i], pe[-1]), X.make_fwd(O[i], Hh[i], Ll[i], Cc[i]))
            for v in names:
                res = X.walk(ev, "V0", day0="optimistic") if v == "V0opt" else X.walk(ev, v)
                _, a, u = X.units(res, adr=adr[i])
                A[v][i] = a; U[v][i] = u
                AS[v][i] = X.units(res, pnl=X.pnl_slippage(ev, res, price[i]), adr=adr[i])[1]
        brng = np.random.default_rng([seed, world, rep, 7])
        ch = X.choose_pick({v: A[v][is_ch] for v in names}, vol_ch, halves_ch, lay_ch, brng, draws)
        Ac = {v: A[v][is_cf] for v in names}; Uc = {v: U[v][is_cf] for v in names}; Sc = {v: AS[v][is_cf] for v in names}
        vd = X.confirm_verdict(ch["pick"], Ac, Uc, Sc, vol, rest, trail, halves_cf, lay_cf, brng, draws)
        gv = np.where(vol, 1, 0); g4 = np.where(vol, 1, np.where(rest, 2, 0))
        rec = {"pick": ch["pick"], "row": vd["row"], "rej": vd["reject"], "qual": {v: ch["rows"][v]["qualifies"] for v in X.CANDIDATES},
               "ch_diff": {v: ch["rows"][v]["diff"] for v in X.CANDIDATES},
               "mean": {v: float(Ac[v][vol].mean()) for v in names}, "mean_rest": {v: float(Ac[v][rest].mean()) for v in names},
               "slip": {v: float(Sc[v][vol].mean()) for v in names},
               "tail": {v: X.tail_share(Ac[v], vol) for v in names},
               "t9": float((Ac["V9"][vol] != 0).mean())}
        # day 0 on the daily bar vs the simulated intraday order (V0's stop and the half-range stop)
        fill = np.maximum(level, pathE[:, 0])
        after_min = np.array([pathE[i, jf[i]:].min() for i in np.flatnonzero(is_cf)])
        for nm, k in (("V0", 1.0), ("V8", 0.5)):
            st = (fill * (1 - k * adr))[is_cf]
            booked = pathE[is_cf].min(axis=1) <= st
            rec["d0_" + nm] = [float(booked[vol].mean()), float((booked & (after_min > st))[vol].mean())]
        st = {}
        st["V0"] = X.stat_test(Ac["V0"], gv, lay_cf, brng, draws)
        for v in X.CANDIDATES:
            b = X.baseline_of(v)
            st["d_" + v] = X.stat_test(Ac[v] - Ac[b], gv, lay_cf, brng, draws)
            st["t4_" + v] = X.stat_test(Uc[v] - Uc[b], g4, lay_cf, brng, draws)
            st["t4A_" + v] = {"est": X.estimate(Ac[v] - Ac[b], g4)}
        rec["st"] = {k: {kk: s[kk] for kk in ("est", "se", "se_boot", "se_2way", "t") if kk in s} for k, s in st.items()}
        rec["df"] = lay_cf.df
        out.append(rec)
        if rep % 10 == 0:
            print(f"rep {rep} {time.time() - t0:.0f}s", file=sys.stderr, flush=True)
    return Z, out, (int(is_ch.sum()), int(vol.sum()), int(rest.sum()), int(trail.sum()), lay_ch, lay_cf), time.time() - t0


def report(world, fork, reps, seed, draws, out, facts, wall):
    nch, nv, nr, ntr, lay_ch, lay_cf = facts
    Pn = []
    P = lambda s="": (print(s, flush=True), Pn.append(s))
    df = lay_cf.df
    z1 = X.t_ppf(1 - X.ALPHA / 4, df) + X.t_ppf(0.80, df)
    P(f"# #737 end-to-end calibration on SYNTHETIC paths - WORLD {world}: {WORLD_NAME[world]} - fork F1({fork})")
    P(f"intraday steps {M}; minimum gain (bar) per candidate {X.BAR}; reps {reps}, seed {seed}, bootstrap draws per test {draws} (the run uses {X.DRAWS}); choose VOL n = {nch}; confirm VOL n = {nv}, REST n = {nr}, trailing cut n = {ntr};"
      f" confirm 3-month blocks {lay_cf.n_blocks}, t reference df = {df}; choose blocks {lay_ch.n_blocks}")
    P("No real price after D was read. A = R after the 20% cap at 1% risk; U = P&L in daily ranges (T4's unit).")
    P("")
    P("## verdict rates - the FULL chain (choose -> pick -> confirm tests -> Holm -> ordered list)")
    rows = np.array([r["row"] for r in out])
    for k in range(1, 7):
        P(f"row {k} {X.VERDICTS[k]:95s} {100 * (rows == k).mean():6.2f}%  (n = {int((rows == k).sum())} of {reps})")
    P(f"ANY 'PAYS' ROW (1-4): {100 * np.isin(rows, X.PAYS_ROWS).mean():.2f}% | a pick was made: {100 * np.mean([r['pick'] is not None for r in out]):.1f}%")
    picks = pd.Series([r["pick"] or "none" for r in out]).value_counts()
    P("picks: " + ", ".join(f"{k} {100 * v / reps:.1f}%" for k, v in picks.items()))
    P("Holm rejections: " + ", ".join(f"{k} {100 * np.mean([r['rej'][k] for r in out]):.1f}%" for k in ("T1", "T2", "T3", "T4")))
    P("qualified on choose: " + ", ".join(f"{v} {100 * np.mean([r['qual'][v] for r in out]):.1f}%" for v in X.CANDIDATES))
    P("")
    P("## confirm VOL: what a CORRECT pipeline reads here (mean across replications) and the spread")
    P(f"{'':6s} {'mean A':>8s} {'SD':>7s} {'after slip':>10s} {'REST mean A':>11s} {'tail<-1.5A':>10s}")
    for v in SIMV + ("V0opt",):
        m = np.array([r["mean"][v] for r in out])
        P(f"{v:6s} {m.mean():8.3f} {m.std():7.3f} {np.mean([r['slip'][v] for r in out]):10.3f} {np.mean([r['mean_rest'][v] for r in out]):11.3f} {100 * np.mean([r['tail'][v] for r in out]):9.2f}%")
    P(f"V9 traded {100 * np.mean([r['t9'] for r in out]):.1f}% of VOL events")
    for nm in ("V0", "V8"):
        x = np.array([r["d0_" + nm] for r in out])
        P(f"day 0, {nm}'s stop: booked stopped on E by the daily rule {100 * x[:, 0].mean():.1f}% of VOL events; booked although the simulated low came BEFORE the fill {100 * x[:, 1].mean():.1f}%")
    P("")
    P(f"## tests on confirm: the reading, its true spread (SD across replications), the SE the rule uses, and the test's size when centred")
    P(f"   smallest true size found 4 times in 5 at the first Holm step = (t {1 - X.ALPHA / 4:.4f} + t 0.80, df {df}) x SD = {z1:.2f} x SD")
    P(f"{'statistic':22s} {'reads':>8s} {'SD':>7s} {'median SE':>9s} {'SE/SD':>6s} {'size@.05':>8s} {'size@.0125':>10s} {'found 4 in 5':>12s} {'choose reads':>12s}")
    keys = ["V0"] + ["d_" + v for v in X.CANDIDATES] + ["t4_" + v for v in X.CANDIDATES]
    for k in keys:
        e = np.array([r["st"][k]["est"] for r in out]); s = np.array([r["st"][k]["se"] for r in out])
        tc = (e - e.mean()) / s
        lab = {"V0": "T1 mean A of V0"}.get(k, ("T3 " + k[2:] + " minus " + X.baseline_of(k[2:])) if k.startswith("d_") else ("T4 (U) " + k[3:]))
        chd = f"{np.mean([r['ch_diff'][k[2:]] for r in out]):12.3f}" if k.startswith("d_") else f"{'':12s}"
        P(f"{lab:22s} {e.mean():8.3f} {e.std():7.3f} {np.median(s):9.3f} {np.median(s) / e.std():6.2f} {100 * (tc > X.t_ppf(0.95, df)).mean():7.1f}% {100 * (tc > X.t_ppf(0.9875, df)).mean():9.1f}% {z1 * e.std():12.3f} {chd}")
    P("")
    P("## T4 in A (after the cap) beside T4 in U - why the unit is U (critique 7)")
    for v in X.CANDIDATES:
        P(f"{v:4s} T4 in U reads {np.mean([r['st']['t4_' + v]['est'] for r in out]):7.3f} | in A reads {np.mean([r['st']['t4A_' + v]['est'] for r in out]):7.3f}")
    P(f"wall {wall:.0f}s")
    (HERE / f"sim_world{world}_fork{fork}{TAG}.txt").write_text("\n".join(Pn) + "\n")
    (HERE / f"sim_world{world}_fork{fork}{TAG}.json").write_text(json.dumps(out))


if __name__ == "__main__":
    world, fork, reps, seed = int(sys.argv[1]), sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    draws = int(sys.argv[5]) if len(sys.argv) > 5 else 300
    assert world in WORLD_NAME and fork in ("a", "b")
    Z, out, facts, wall = run(world, fork, reps, seed, draws)
    report(world, fork, reps, seed, draws, out, facts, wall)
