#!/usr/bin/env python3
"""#737 design - POWER / smallest-detectable-effect and CORRECT-PIPELINE calibration on SYNTHETIC price paths.

NO REAL PRICE AFTER D IS READ. Real inputs (all knowable at D): each volatile-third event's era, calendar index of E, month,
ADR20(D) and level / close(D) - from the stage-1f feature table and three columns of the stage-1e events parquet
(level, adr20, close). open(E), high(E), low(E), close(E) and every later bar are SIMULATED here.

What it answers, at the REAL n and the real month / day layout of the f01 volatile third:
  1. what a CORRECT pipeline reads when there is NO edge (driftless paths): mean R per variant and each variant minus the
     baseline - the conservative daily-bar conventions make these non-zero, so the decision lines must sit outside them;
  2. the standard error of each statistic (SD across replications), hence the smallest effect found 4 times in 5 at the
     first Holm step of a family of 4 (one-sided 0.0125) and at an unadjusted 0.05;
  3. whether the block bootstrap's standard error (blocks of 1, 3 or 6 consecutive months) matches the across-replication SD (the interval is honest);
  4. how often the daily-bar day-0 rule books a stop-out that the simulated intraday order says did not happen after the fill.

The walkers are the LIVE / registered ones, called not re-coded: consolidation_breakout_pp.walk_pp (the live `pp` exit; its
module constant _BASE is swapped for the partial-size / partial-R / no-cut variants) and consolidation_breakout.walk_exit
(Qullamaggie's r2_p33_t10, the registered fixed_3r_12 control).

Path model (a stated guess, not fitted to anything): 26 intraday steps of SIMPLE returns (a no-drift price is a martingale; the fill
is placed exactly at the level) a session; intraday sd = ADR20 / 1.6 (a random walk's
expected range is about 1.6 sd); overnight sd = half of that; Student-t(4) shocks; a per-day lognormal(0, 0.35) volatility
multiplier; a common market factor per (era, calendar day) carrying RHO of the variance; E's path redrawn until its high
reaches the level (the events' own selection). WORLD 0: no drift. WORLD 1 (a planted tail): PWIN of events drift up
ln(1.9) over 45 sessions, the rest drift down 0.05 daily sd a day.
usage: power_sim_synthetic_paths.py <world 0|1> <reps> <seed>
"""
import sys, time, dataclasses
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(HERE.parents[1] / "_breakout_winner_study_1124" / "stage2"))
import s2lib as L                                                              # noqa: E402
import agents.market_intelligence.consolidation_breakout as cb                 # noqa: E402
import agents.market_intelligence.consolidation_breakout_pp as pp              # noqa: E402

WORLD, REPS, SEED = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
M, PRE, H = 26, 25, 60
RHO, PWIN = 0.25, 0.17
RISK, CAP = 0.01, 0.20
EMBARGO = "2020-10-06"
BASE0 = pp._BASE
VARIANTS = ["V0", "V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "V9"]
QM = cb.HIS_EXIT_ARMS["r2_p33_t10"]
FIX = cb.ARMS["fixed_3r_12"]
PPB = {"V0": BASE0, "V2": dataclasses.replace(BASE0, partial_r=1.0), "V3": dataclasses.replace(BASE0, partial_r=1.0, partial_frac=0.5),
       "V4": dataclasses.replace(BASE0, partial_r=3.0), "V5": dataclasses.replace(BASE0, stall_cut_session=10 ** 6),
       "V6": BASE0, "V8": BASE0, "V9": BASE0}
OUTF = HERE / f"power_sim_world{WORLD}.txt"
LOG = []


def P(s=""):
    print(s, flush=True); LOG.append(s)


# ---------------------------------------------------------------- real, D-side inputs
T = L.load()
K, D, C = L.kept_events(T)
EV = pd.read_parquet("/Users/alvinfung/apollo_data/cb702/bws1124_events_postdrop.parquet", columns=["era", "ci", "ticker", "D", "E", "level", "adr20", "close"])
rows = []
for X, tag in ((D[D.E <= EMBARGO], "choose"), (C, "confirm")):
    X = X.copy()
    X["t"] = L.assign_thirds(X.f01.to_numpy(float), [X.era.to_numpy(), X.month.to_numpy()], L.MIN_MONTH) if tag == "confirm" else None
    if tag == "choose":
        full = D.copy()
        full["t"] = L.assign_thirds(full.f01.to_numpy(float), [full.era.to_numpy(), full.month.to_numpy()], L.MIN_MONTH)
        X = full[full.E <= EMBARGO]
    V = X[X.t == 2].merge(EV, on=["era", "ci", "ticker", "D", "E"], how="left", validate="1:1")
    V["set"] = tag
    rows.append(V[["set", "era", "ci", "month", "ticker", "level", "adr20", "close"]])
    if tag == "confirm":                                                        # the REST of the confirm set, for T4 (the interaction)
        Rr = X[X.t.isin([0, 1])].merge(EV, on=["era", "ci", "ticker", "D", "E"], how="left", validate="1:1")
        Rr["set"] = "confirm_rest"
        rows.append(Rr[["set", "era", "ci", "month", "ticker", "level", "adr20", "close"]])
Z = pd.concat(rows, ignore_index=True)
N = len(Z)
assert (Z.set == "confirm").sum() == 2070 and (Z.set == "choose").sum() == 1487 and (Z.set == "confirm_rest").sum() == 4193, Z.set.value_counts()
adr = Z.adr20.to_numpy(float)
lvl_ratio = (Z.level / Z.close).to_numpy(float)
era_code = (Z.era == "B").to_numpy(int)
ci = Z.ci.to_numpy(int)
blk = pd.factorize(Z.set + "|" + Z.era + "|" + Z.month)[0]
is_conf, is_ch, is_rest = (Z.set == "confirm").to_numpy(), (Z.set == "choose").to_numpy(), (Z.set == "confirm_rest").to_numpy()
SETS = {"choose": is_ch, "confirm": is_conf, "confirm era A": is_conf & (era_code == 0), "confirm era B": is_conf & (era_code == 1),
        "choose 2017-19": is_ch & (Z.month.to_numpy() <= "2019-12"), "choose 2020": is_ch & (Z.month.to_numpy() > "2019-12"),
        "confirm REST (bottom + middle thirds)": is_rest}
CI_MAX = int(ci.max()) + H + 2
DATES = list(range(H))


def t_unit(rng, size):
    return rng.standard_t(4, size) / np.sqrt(2.0)                                  # unit variance


def simulate(rng):
    """returns per event: pre closes (PRE, ending at D), E's intraday path (M+1 points incl. open), fwd O/H/L/C (H sessions), winner flag."""
    s_i = adr / 1.6
    s_o = 0.5 * s_i
    fac_i = rng.standard_normal((2, CI_MAX + PRE + 2, M))                           # (era, calendar day, step)
    fac_o = rng.standard_normal((2, CI_MAX + PRE + 2))
    win = rng.random(N) < PWIN if WORLD == 1 else np.zeros(N, bool)
    ndays = PRE + 1 + H                                                             # D-24..D, E, E+1..E+60  (index PRE = E)
    day_idx = ci[:, None] - (PRE - 1) + np.arange(ndays)[None, :] + PRE            # calendar position, shifted to stay >= 0
    volm = np.exp(0.35 * rng.standard_normal((N, ndays)) - 0.35 ** 2 / 2)
    f_i = fac_i[era_code[:, None], day_idx]                                         # (N, ndays, M)
    f_o = fac_o[era_code[:, None], day_idx]
    e_i = t_unit(rng, (N, ndays, M))
    e_o = t_unit(rng, (N, ndays))
    drift = np.zeros((N, ndays))
    if WORLD == 1:
        drift[:, PRE:] = (-0.05 * s_i)[:, None]
        drift[win, PRE:PRE + 45] = 1.9 ** (1 / 45) - 1
    step = (s_i[:, None, None] * volm[:, :, None] / np.sqrt(M)) * (np.sqrt(RHO) * f_i + np.sqrt(1 - RHO) * e_i) + drift[:, :, None] / M
    gap = (s_o[:, None] * volm) * (np.sqrt(RHO) * f_o + np.sqrt(1 - RHO) * e_o)
    # SIMPLE returns (price multiplies by 1 + r, r mean zero, clipped at -0.6 / +1.5): with no drift the price is a martingale
    step = np.clip(step, -0.6, 1.5); gap = np.clip(gap, -0.6, 1.5)
    tgt = lvl_ratio                                                                # level / close(D)
    def e_path(idx):
        return (1 + gap[idx, PRE])[:, None] * np.concatenate([np.ones((len(idx), 1)), np.cumprod(1 + step[idx, PRE, :], axis=1)], axis=1)
    allidx = np.arange(N)
    pathE = e_path(allidx)
    for _ in range(400):                                                           # E redrawn until its high reaches the level
        need = np.flatnonzero(pathE.max(axis=1) < tgt)
        k = len(need)
        if k == 0:
            break
        step[need, PRE, :] = np.clip((s_i[need, None] * volm[need, PRE][:, None] / np.sqrt(M)) * (np.sqrt(RHO) * f_i[need, PRE, :] + np.sqrt(1 - RHO) * t_unit(rng, (k, M))) + drift[need, PRE][:, None] / M, -0.6, 1.5)
        gap[need, PRE] = np.clip((s_o[need] * volm[need, PRE]) * (np.sqrt(RHO) * f_o[need, PRE] + np.sqrt(1 - RHO) * t_unit(rng, k)), -0.6, 1.5)
        pathE[need] = e_path(need)
    need = np.flatnonzero(pathE.max(axis=1) < tgt)
    if len(need):                                                                  # rare: lift the open so the day touches
        gap[need, PRE] = (1 + gap[need, PRE]) * (tgt[need] / pathE[need].max(axis=1)) * (1 + 1e-9) - 1
        pathE[need] = e_path(need)
    # the fill is AT the level when the open is under it: the first intraday point at/above the level is set to the level exactly
    # and everything after it is rescaled (else the discrete path jumps past the level and the entry is flattered)
    j = np.argmax(pathE >= tgt[:, None], axis=1)
    scale = np.where(j > 0, tgt / pathE[allidx, j], 1.0)
    after = np.arange(M + 1)[None, :] >= j[:, None]
    pathE = np.where(after, pathE * scale[:, None], pathE)
    day_mult = (1 + gap) * np.prod(1 + step, axis=2)                               # close / previous close
    day_mult[:, PRE] *= scale
    rel_c = np.cumprod(day_mult, axis=1)
    rel_c = rel_c / rel_c[:, PRE - 1][:, None]                                     # close(D) = 1
    prev = np.concatenate([(rel_c[:, 0] / day_mult[:, 0])[:, None], rel_c[:, :-1]], axis=1)
    o_rel = prev * (1 + gap)
    path = o_rel[:, :, None] * np.concatenate([np.ones((N, ndays, 1)), np.cumprod(1 + step, axis=2)], axis=2)
    path[:, PRE, :] = pathE
    Zc = Z.close.to_numpy(float)
    o, h, l, c = Zc[:, None] * o_rel, Zc[:, None] * path.max(axis=2), Zc[:, None] * path.min(axis=2), Zc[:, None] * path[:, :, -1]
    return o, h, l, c, Zc[:, None] * pathE, win


def walk_event(i, o, h, l, c, pathE):
    """R (own stop) and A (R after the 20% notional cap at 1% risk) for each variant; flags."""
    level = float(Z.level.iat[i]); a = float(adr[i])
    oE, hE, lE, cE = o[i, PRE], h[i, PRE], l[i, PRE], c[i, PRE]
    cb_before = c[i, :PRE + 1]
    fwd = cb.DailyBars(DATES, o[i, PRE + 1:], h[i, PRE + 1:], l[i, PRE + 1:], c[i, PRE + 1:], np.zeros(H))
    fill = max(level, oE)
    out = {}
    flags = {}
    for v in VARIANTS:
        if v == "V9":                                                             # close-confirm entry
            if cE < level:
                out[v] = (0.0, 0.0, 0); continue
            f9 = cE; s9 = max(lE, f9 * (1 - a))
            if not s9 < f9:
                out[v] = (0.0, 0.0, 0); continue
            pp._BASE = PPB[v]
            r = pp.walk_pp(fill=f9, stop=s9, closes_before=cb_before, fwd=fwd, arm_name="pp", adr20=a, horizon=H, day0_partial_px=None, day0_peak=float("-inf"))["realized_r"]
            d = (f9 - s9) / f9
            out[v] = (r, r * min(1.0, CAP * d / RISK), 1); continue
        k = 0.5 if v == "V8" else 1.0
        stop = fill * (1 - k * a)
        d = (fill - stop) / fill
        capf = min(1.0, CAP * d / RISK)
        if lE <= stop:                                                            # day 0: the stop first, always
            out[v] = (-1.0, -capf, 1)
            if v in ("V0", "V8"):
                j = int(np.argmax(pathE[i] >= fill - 1e-12))                       # first intraday point at/after the fill
                flags[v] = (1, int(pathE[i][j:].min() <= stop))
            continue
        if v in ("V0", "V8"):
            flags[v] = (0, 0)
        if v == "V7":
            tgt = fill + FIX.target_r * (fill - stop)
            if hE >= tgt:
                out[v] = (FIX.target_r, FIX.target_r * capf, 1); continue
            r = cb.walk_exit(fill=fill, stop=stop, closes_before=cb_before, fwd=fwd, arm=FIX, adr20=a, horizon=H)["realized_r"]
        elif v == "V1":
            tgt = fill + QM.partial_r * (fill - stop)
            r = cb.walk_exit(fill=fill, stop=stop, closes_before=cb_before, fwd=fwd, arm=QM, adr20=a, horizon=H, day0_partial_px=(tgt if hE >= tgt else None))["realized_r"]
        else:
            base = PPB[v]
            pp._BASE = base
            tgt = fill + base.partial_r * (fill - stop)
            r = pp.walk_pp(fill=fill, stop=stop, closes_before=cb_before, fwd=fwd, arm_name="pp", adr20=a, horizon=(20 if v == "V6" else H),
                           day0_partial_px=(tgt if hE >= tgt else None), day0_peak=float(hE))["realized_r"]
        out[v] = (r, r * capf, 1)
    pp._BASE = BASE0
    return out, flags


MONTHS = {e: sorted(set(Z.month[(Z.set == "confirm") & (Z.era == e)])) for e in ("A", "B")}
MPOS = np.array([MONTHS[e].index(m) if st == "confirm" else -1 for e, m, st in zip(Z.era, Z.month, Z.set)])


def block_boot_se(x, mask, rng, draws=400, span=1):
    """ratio-of-sums bootstrap of the mean over the confirm set. span = 1: (era, month) blocks drawn independently. span = 3: circular
    moving blocks of 3 CONSECUTIVE months, drawn within each era (eras never stitched), enough blocks to cover the era's months."""
    tot_s = np.zeros(draws); tot_n = np.zeros(draws)
    for e_code, e in ((0, "A"), (1, "B")):
        mm = mask & (era_code == e_code)
        nm = len(MONTHS[e])
        s = np.bincount(MPOS[mm], weights=x[mm], minlength=nm); n = np.bincount(MPOS[mm], minlength=nm).astype(float)
        nb = int(np.ceil(nm / span))
        start = rng.integers(0, nm, (draws, nb))
        idx = (start[:, :, None] + np.arange(span)[None, None, :]) % nm
        idx = idx.reshape(draws, -1)[:, :nm]
        tot_s += s[idx].sum(1); tot_n += n[idx].sum(1)
    return float((tot_s / tot_n).std())


t0 = time.time()
rng = np.random.default_rng(SEED)
rng_boot = np.random.default_rng(SEED + 7)          # its own stream: the paths do not move when the calibration changes
stat = {s: {v: [] for v in VARIANTS} for s in SETS}            # mean A per event
statR = {s: {v: [] for v in VARIANTS} for s in SETS}
diff = {s: {v: [] for v in VARIANTS[1:]} for s in SETS}        # mean (A_v - A_V0) per event
tail = {s: {v: [] for v in VARIANTS} for s in SETS}            # share of events worse than -1.5R (own R)
tailA = {s: {v: [] for v in VARIANTS} for s in SETS}           # share of events worse than -1.5 in A (after the cap)
t4 = {v: [] for v in VARIANTS[1:]}                             # (A_v - A_V0) on confirm VOL minus the same on confirm REST
traded = {v: [] for v in VARIANTS}
d0 = {"V0": [], "V8": []}
keep = {v: [] for v in VARIANTS}
boot = {(v, sp): [] for v in ("V0", "V3", "d_V3", "d_V1") for sp in (1, 3, 6)}
sd_trade = {v: [] for v in VARIANTS}
sd_diff = {v: [] for v in VARIANTS[1:]}
for rep in range(REPS):
    o, h, l, c, pathE, win = simulate(rng)
    A = np.zeros((N, len(VARIANTS))); R = np.zeros((N, len(VARIANTS))); TR = np.zeros((N, len(VARIANTS)), bool)
    f0 = np.zeros((N, 2), int); f8 = np.zeros((N, 2), int)
    for i in range(N):
        out, flags = walk_event(i, o, h, l, c, pathE)
        for q, v in enumerate(VARIANTS):
            R[i, q], A[i, q], TR[i, q] = out[v]
        f0[i] = flags["V0"]; f8[i] = flags["V8"]
    for s, m in SETS.items():
        for q, v in enumerate(VARIANTS):
            stat[s][v].append(A[m, q].mean()); statR[s][v].append(R[m, q].mean()); tail[s][v].append((R[m, q] < -1.5).mean()); tailA[s][v].append((A[m, q] < -1.5).mean())
            if q:
                diff[s][v].append((A[m, q] - A[m, 0]).mean())
    for q, v in enumerate(VARIANTS[1:], 1):
        t4[v].append((A[is_conf, q] - A[is_conf, 0]).mean() - (A[is_rest, q] - A[is_rest, 0]).mean())
    for q, v in enumerate(VARIANTS):
        traded[v].append(TR[is_conf, q].mean()); sd_trade[v].append(A[is_conf, q].std())
        if q:
            sd_diff[v].append((A[is_conf, q] - A[is_conf, 0]).std())
        if WORLD == 1 and win[is_conf].any():
            keep[v].append(A[is_conf & win, q].sum() / max(A[is_conf & win, 0].sum(), 1e-9))
    d0["V0"].append((f0[is_conf, 0].mean(), (f0[is_conf, 0] & (1 - f0[is_conf, 1])).mean()))
    d0["V8"].append((f8[is_conf, 0].mean(), (f8[is_conf, 0] & (1 - f8[is_conf, 1])).mean()))
    if rep < 100:
        for sp in (1, 3, 6):
            boot[("V0", sp)].append(block_boot_se(A[:, 0], is_conf, rng_boot, span=sp)); boot[("V3", sp)].append(block_boot_se(A[:, 3], is_conf, rng_boot, span=sp))
            boot[("d_V3", sp)].append(block_boot_se(A[:, 3] - A[:, 0], is_conf, rng_boot, span=sp)); boot[("d_V1", sp)].append(block_boot_se(A[:, 1] - A[:, 0], is_conf, rng_boot, span=sp))
    if rep % 10 == 0:
        print(f"rep {rep} {time.time() - t0:.0f}s", file=sys.stderr, flush=True)

Z1, Z2 = 2.2414 + 0.8416, 1.6449 + 0.8416                        # one-sided 0.0125 (first Holm step of 4) / 0.05, power 0.80
P(f"# #737 power / calibration on SYNTHETIC paths - WORLD {WORLD} ({'no drift: NO EDGE' if WORLD == 0 else f'planted tail: {PWIN:.0%} of events drift to about +90% in 45 sessions, the rest fade'})")
P(f"reps {REPS}, seed {SEED}; real layout: f01 volatile third, choose n = {int(is_ch.sum())} (E <= {EMBARGO}), confirm n = {int(is_conf.sum())} (era A {int(SETS['confirm era A'].sum())}, era B {int(SETS['confirm era B'].sum())}), confirm REST n = {int(is_rest.sum())}; horizon {H} sessions")
P("unit: A = R after the 20% notional cap at 1% risk a trade, per EVENT (a skipped event = 0). No real price after D was read.")
P("")
for s in SETS:
    P(f"## {s} (n = {int(SETS[s].sum())})")
    P(f"{'variant':8s} {'mean A':>8s} {'SE':>7s} {'mean R':>8s} {'worse than -1.5R':>17s} {'worse than -1.5 A':>18s} | {'A minus V0':>10s} {'SE':>7s} {'smallest found 4 in 5: Holm step 1':>36s} {'unadjusted':>11s}")
    for v in VARIANTS:
        a = np.array(stat[s][v]); r = np.array(statR[s][v]); tl = np.array(tail[s][v])
        line = f"{v:8s} {a.mean():8.3f} {a.std():7.3f} {r.mean():8.3f} {100 * tl.mean():16.2f}% {100 * np.mean(tailA[s][v]):17.2f}% |"
        if v != "V0":
            dd = np.array(diff[s][v])
            line += f" {dd.mean():10.3f} {dd.std():7.3f} {Z1 * dd.std():36.3f} {Z2 * dd.std():11.3f}"
        P(line)
    a0 = np.array(stat[s]["V0"])
    P(f"   absolute leg (mean A > 0): SE of V0 {a0.std():.3f} -> smallest true mean found 4 in 5 = {Z1 * a0.std():.3f} (Holm step 1) / {Z2 * a0.std():.3f} (unadjusted), ABOVE the no-edge reading in this table")
    P("")
P("## T4 - the interaction on confirm: (variant - V0) on VOL minus (variant - V0) on REST (n = 2070 vs n = 4193)")
for v in VARIANTS[1:]:
    x = np.array(t4[v])
    P(f"{v:8s} reads {x.mean():7.3f} | SE {x.std():.3f} | smallest found 4 in 5: Holm step 1 {Z1 * x.std():.3f}, unadjusted {Z2 * x.std():.3f}")
P("")
P("## confirm set, per-trade facts")
for v in VARIANTS:
    extra = f" | per-event SD of (A - A_V0) {np.mean(sd_diff[v]):.2f}" if v != "V0" else ""
    k = f" | A summed over planted winners / V0's: {np.mean(keep[v]):.2f}" if WORLD == 1 else ""
    P(f"{v:8s} traded {100 * np.mean(traded[v]):5.1f}% of events | per-event SD of A {np.mean(sd_trade[v]):.2f}{extra}{k}")
for v in ("V0", "V8"):
    x = np.array(d0[v])
    P(f"day 0, {v}: booked stopped on E by the daily rule {100 * x[:, 0].mean():.1f}% of events; of all events, booked stopped although the simulated low came BEFORE the fill {100 * x[:, 1].mean():.1f}%")
P("")
P("## block bootstrap SE (400 draws, first 100 reps; blocks of 1 / 3 / 6 consecutive months within era) vs the SD across replications, confirm set")
for nm, ref in (("V0", np.array(stat["confirm"]["V0"]).std()), ("V3", np.array(stat["confirm"]["V3"]).std()), ("d_V3", np.array(diff["confirm"]["V3"]).std()), ("d_V1", np.array(diff["confirm"]["V1"]).std())):
    P(f"{nm:6s} across-replication SD {ref:.3f} | " + " | ".join(f"{sp}-month blocks: median SE {np.median(boot[(nm, sp)]):.3f}, ratio {np.median(boot[(nm, sp)]) / ref:.2f}" for sp in (1, 3, 6)))
P(f"wall {time.time() - t0:.0f}s")
OUTF.write_text("\n".join(LOG) + "\n")
