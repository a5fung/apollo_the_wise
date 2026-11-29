"""#737 volatile-breakout exits - the ONE implementation of the frozen design (pure: no file, no clock, no real bar).

Everything the run (`vx_run.py`), the synthetic worlds (`vx_sim.py`) and the hand-built tests (`test_vx_synthetic.py`) compute goes
through this module, so a day-0 or stop defect cannot sit in one of them only.
Doc: docs/analysis/volatile_breakout_exits_prereg_DRAFT_2026-11-29.md (section numbers below are that doc's).

THE EXIT WALKERS ARE CALLED, NEVER RE-CODED: `consolidation_breakout_pp.walk_pp` (the live `pp` exit rules; its module constant
`_BASE` is swapped inside `pp_base`, a try/finally that asserts the registered value before and after) and
`consolidation_breakout.walk_exit` (Qullamaggie's `r2_p33_tspd`, `c3_p33_tspd`, the `fixed_3r_12` control). What this module adds
is only what the walkers do not own: the breakout day on DAILY bars (s3), the entry, and the readings computed OUTSIDE the walkers
from their event lists (pessimistic day 0, slippage, the target-first bound).
"""
from __future__ import annotations

import dataclasses
import math
from contextlib import contextmanager

import numpy as np

import agents.market_intelligence.consolidation_breakout as cb
import agents.market_intelligence.consolidation_breakout_pp as pp

H = 60                                   # the horizon: sessions after E (s1)
RISK, RISK_ALT, CAP = 0.01, 0.005, 0.20  # 1% risk a trade (0.5% printed beside), 20% position cap (fork F4)
SLIP, SLIP_LOW, LOW_PX = 0.05, 0.10, 5.0  # slippage in daily ranges per buy and per stop fill; 0.10 under $5 (s4)
TAIL_AT, TAIL_SLACK = -1.5, 0.01         # worst-loss tail: share of events worse than -1.5 A; guard = at most 1 point above V0
ALPHA = 0.05                             # one-sided family alpha, Holm over T1-T4 (s5)
SE_MULT, SPAN, DRAWS, BOOT_SEED = 1.35, 3, 10_000, 737
BAR = {"V1": 0.10, "V2": 0.10, "V3": 0.10, "V5": 0.10, "V6": 0.10, "V7": 0.10, "V9": 0.13}   # the minimum gain, in A (s5; V9 = 0.10 + its no-edge reading 0.03)
BASE0 = pp._BASE                         # the registered live arm (c3_p33_t20_cut3 mechanics)
QM, QMC, FIX = cb.HIS_EXIT_ARMS["r2_p33_tspd"], cb.HIS_EXIT_ARMS["c3_p33_tspd"], cb.ARMS["fixed_3r_12"]
_R = dataclasses.replace

# variant -> (walker kind, arm, stop in daily ranges, horizon). "pp" = walk_pp with `_BASE` swapped; "qm"/"fixed" = walk_exit.
SPEC = {
    "V0": ("pp", BASE0, 1.0, H),
    "V1": ("qm", QM, 1.0, H),
    "V2": ("pp", _R(BASE0, partial_r=1.0), 1.0, H),
    "V3": ("pp", _R(BASE0, partial_r=1.0, partial_frac=0.5), 1.0, H),
    "V4": ("pp", _R(BASE0, partial_r=3.0), 1.0, H),
    "V5": ("pp", _R(BASE0, stall_cut_session=10 ** 6), 1.0, H),
    "V6": ("pp", BASE0, 1.0, 20),
    "V7": ("fixed", FIX, 1.0, H),
    "V8": ("pp", BASE0, 0.5, H),
    "V9": ("pp", BASE0, None, H),         # close-of-day entry, own stop
    "B": ("pp", BASE0, None, H),          # day-low stop, assumed to survive E (look-ahead bound)
    "D1": ("pp", None, 1.0, H),           # V0 with the speed trail (10-day above 4.79% daily range, else the 20-day)
    "V1c": ("qm", QMC, 1.0, H),           # Qullamaggie's rule with his "the day thing" combination
}
BASELINE = "V0"
CANDIDATES = ("V1", "V2", "V3", "V5", "V6", "V7", "V9")
DESCRIPTION = ("V4", "V8", "B", "D1", "V1c")
ALL_VARIANTS = (BASELINE,) + CANDIDATES + DESCRIPTION
SELL_KINDS = ("partial_r", "partial", "stop", "stop_gap", "cut", "trail", "target")
STOP_KINDS = ("stop", "stop_gap")


def baseline_of(v: str) -> str:
    """The baseline a candidate is judged against: V9 against V0 under the OPTIMISTIC day-0 reading (s3), the rest against V0."""
    return "V0opt" if v == "V9" else "V0"


@contextmanager
def pp_base(arm):
    """Swap `pp._BASE` for one walk; the registered value is asserted before and restored (and asserted) after, even on an error."""
    assert pp._BASE is BASE0, "pp._BASE was not the registered arm on entry - a leaked variant"
    pp._BASE = arm
    try:
        yield
    finally:
        pp._BASE = BASE0
    assert pp._BASE is BASE0


@dataclasses.dataclass(frozen=True, eq=False)
class EvBars:
    """One event's prices. `closes_before` ends WITH E's close (the walkers' caller contract). `fwd` = sessions E+1.. of the
    window (at most `H`; fewer = truncated / bars ended). Nothing here knows which file the numbers came from."""
    level: float
    adr: float                 # ADR20 at D, a FRACTION (0.05 = 5%)
    oE: float
    hE: float
    lE: float
    cE: float
    closes_before: np.ndarray
    fwd: "cb.DailyBars"

    def __post_init__(self):
        if not abs(float(self.closes_before[-1]) - self.cE) <= 1e-9 * max(1.0, abs(self.cE)):
            raise ValueError("EvBars: closes_before must end with E's close")
        if not self.hE >= self.level * (1.0 - 1e-9):
            raise ValueError("EvBars: E's high did not take out the level - not an event")
        if not self.adr > 0:
            raise ValueError("EvBars: adr must be a positive fraction")


def make_fwd(o, h, l, c) -> "cb.DailyBars":
    o, h, l, c = (np.asarray(x, dtype=float) for x in (o, h, l, c))
    return cb.DailyBars(list(range(len(c))), o, h, l, c, np.zeros(len(c)))


def _skip(v):
    return {"v": v, "traded": False, "fill": float("nan"), "stop": float("nan"), "risk": float("nan"), "pnl": 0.0, "status": "skipped",
            "held": 0, "events": [], "target": None, "target_frac": 0.0}


def _res(v, fill, stop, target, tfrac, status, pnl, held, events):
    return {"v": v, "traded": True, "fill": float(fill), "stop": float(stop), "risk": float(fill - stop), "pnl": float(pnl),
            "status": status, "held": int(held), "events": list(events), "target": target, "target_frac": float(tfrac)}


def _arm_for(v, adr):
    kind, arm, k, hz = SPEC[v]
    if v == "D1":
        arm = _R(BASE0, trail_sma=(cb.SMA_SHORT if adr > cb.TRAIL_SPEED_ADR_CUT else cb.SMA_MID))
    return kind, arm, k, hz


def walk(ev: EvBars, v: str, *, day0: str = "primary", fwd=None, horizon=None) -> dict:
    """One event under one variant. day0: "primary" (s3 rule 1: a low at the stop on E is the stop, always) | "optimistic"
    (when open(E) < level, a low at the stop is booked on E only if E also CLOSED at or under the stop).
    Returns {traded, fill, stop, risk, pnl (price units, whole position = 1), status, held, events[(session, kind, price, frac)],
    target, target_frac}. Not traded -> pnl 0."""
    if day0 not in ("primary", "optimistic"):
        raise ValueError(day0)
    kind, arm, k, hz = _arm_for(v, ev.adr)
    hz = hz if horizon is None else int(horizon)
    fwd = ev.fwd if fwd is None else fwd
    a = ev.adr
    if v == "V9":                                    # s2 EC: buy the close of E when it is at or above the level
        if ev.cE < ev.level:
            return _skip(v)
        fill = ev.cE
        stop = max(ev.lE, fill * (1.0 - a))
        if not stop < fill:
            return _skip(v)
        tgt = fill + float(arm.partial_r) * (fill - stop)
        with pp_base(arm):
            r = pp.walk_pp(fill=fill, stop=stop, closes_before=ev.closes_before, fwd=fwd, arm_name="pp", adr20=a, horizon=hz,
                           day0_partial_px=None, day0_peak=float("-inf"))
        return _res(v, fill, stop, tgt, arm.partial_frac, r["status"], r["realized_r"] * (fill - stop), r["sessions_held"], r["events"])
    fill = max(ev.level, ev.oE)                      # s2 E0: stop-buy at the level; a gap open fills at the open
    if v == "B":
        stop = ev.lE
        if not stop < fill:
            return _skip(v)
    else:
        stop = fill * (1.0 - k * a)
    risk = fill - stop
    if kind == "fixed":
        tgt, tfrac = fill + float(arm.target_r) * risk, 1.0
    else:
        tgt, tfrac = fill + float(arm.partial_r) * risk, float(arm.partial_frac)
    if v != "B" and ev.lE <= stop:                   # s3 day 0, rule 1
        booked = True
        if day0 == "optimistic" and ev.oE < ev.level and ev.cE > stop:
            booked = False
        if booked:
            return _res(v, fill, stop, tgt, tfrac, "stopped_day0", stop - fill, 0, [(0, "stop", stop, 1.0)])
    d0p = tgt if ev.hE >= tgt else None              # s3 day 0, rule 2: the high came after the fill
    if kind == "fixed":
        if d0p is not None:
            return _res(v, fill, stop, tgt, tfrac, "target", tgt - fill, 0, [(0, "target", tgt, 1.0)])
        r = cb.walk_exit(fill=fill, stop=stop, closes_before=ev.closes_before, fwd=fwd, arm=arm, adr20=a, horizon=hz)
    elif kind == "qm":
        r = cb.walk_exit(fill=fill, stop=stop, closes_before=ev.closes_before, fwd=fwd, arm=arm, adr20=a, horizon=hz, day0_partial_px=d0p)
    else:
        with pp_base(arm):
            r = pp.walk_pp(fill=fill, stop=stop, closes_before=ev.closes_before, fwd=fwd, arm_name="pp", adr20=a, horizon=hz,
                           day0_partial_px=d0p, day0_peak=float(ev.hE))
    return _res(v, fill, stop, tgt, tfrac, r["status"], r["realized_r"] * risk, r["sessions_held"], r["events"])


# ------------------------------------------------------------------ units
def units(res: dict, pnl=None, adr=None, risk_pct=RISK) -> tuple:
    """(R, A, U) of a result for a P&L (default its own). R = P&L / (fill - stop); A = R after the position cap
    (x min(1, CAP x stop distance / risk a trade)); U = P&L in daily ranges = P&L / (fill x ADR20). Not traded -> zeros."""
    if not res["traded"]:
        return 0.0, 0.0, 0.0
    pnl = res["pnl"] if pnl is None else pnl
    r = pnl / res["risk"]
    d = res["risk"] / res["fill"]
    return r, r * min(1.0, CAP * d / risk_pct), (pnl / (res["fill"] * adr) if adr is not None else float("nan"))


# ------------------------------------------------------------------ readings computed OUTSIDE the walkers
def pnl_pessimistic(ev: EvBars, res: dict) -> float:
    """Pessimistic day 0 (s3 rule 3): after a day-0 partial the rest is sold AT THE FILL on E when E closed under the fill, or on
    a gap day (open at or above the level) when E's low reached the fill. Any other event: unchanged."""
    e = res["events"]
    if not (res["traded"] and e and e[0][0] == 0 and e[0][1] == "partial_r"):
        return res["pnl"]
    fill = res["fill"]
    if ev.cE < fill or (ev.oE >= ev.level and ev.lE <= fill):
        return (e[0][2] - fill) * e[0][3]
    return res["pnl"]


def slip_rate(price) -> float:
    return SLIP_LOW if (price is not None and math.isfinite(price) and price < LOW_PX) else SLIP


def pnl_slippage(ev: EvBars, res: dict, price) -> float:
    """The slippage reading (s4), a STATED ARITHMETIC ADJUSTMENT, not a re-walk: the buy and every stop fill each cost
    s x ADR20 x fill per share of the fraction traded (s = 0.05; 0.10 when the price at D is under $5). The target, the stall
    level and R's denominator stay at the planned fill and stop."""
    if not res["traded"]:
        return 0.0
    c = slip_rate(price) * ev.adr * res["fill"]
    return res["pnl"] - c * (1.0 + sum(f for (_, kind, _, f) in res["events"] if kind in STOP_KINDS))


def target_first(ev: EvBars, res: dict, fwd=None) -> tuple:
    """The target-first BOUND (s4), computed outside the walkers (they book the stop first, always): when the WHOLE position was
    stopped AT the stop (not on a gap open through it) on a bar whose high also reached the variant's target, book the target
    part at the target and the rest at the fill. Returns (pnl, applied)."""
    if not res["traded"] or res["target"] is None:
        return res["pnl"], False
    fwd = ev.fwd if fwd is None else fwd
    for (j, kind, px, frac) in res["events"]:
        if kind in SELL_KINDS:
            if kind == "stop" and frac >= 1.0 - 1e-9:
                hi = ev.hE if j == 0 else float(fwd.h[j - 1])
                if hi >= res["target"]:
                    return (res["target"] - res["fill"]) * res["target_frac"], True
            return res["pnl"], False
    return res["pnl"], False


def remaining_after(res: dict, q: int) -> float:
    """Fraction of the position still held after every sale booked on a session <= q (E = session 0)."""
    if not res["traded"]:
        return 0.0
    return 1.0 - sum(f for (j, kind, _, f) in res["events"] if kind in SELL_KINDS and j <= q)


def open_at_horizon(res: dict) -> bool:
    return bool(res["traded"] and res["status"] == "censored" and res["events"] and res["events"][-1][1] == "mark")


def winner_facts(ev: EvBars) -> tuple:
    """The study's +50% flag recomputed from the event's own window (O3): proxy = max(level, open(E)); big = some close of the
    window (E's included) >= 1.5 x proxy. Returns (big, first_hit session or -1, max close / proxy, proxy)."""
    proxy = max(ev.level, ev.oE)
    w = np.concatenate(([ev.cE], np.asarray(ev.fwd.c, dtype=float)))
    big = bool(w.max() >= 1.5 * proxy)
    return big, (int(np.argmax(w >= 1.5 * proxy)) if big else -1), float(w.max() / proxy), proxy


# ------------------------------------------------------------------ statistics (s4)
def _betacf(a, b, x):
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = tiny if abs(d) < tiny else d
    d = 1.0 / d
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d; d = tiny if abs(d) < tiny else d
        c = 1.0 + aa / c; c = tiny if abs(c) < tiny else c
        d = 1.0 / d; h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d; d = tiny if abs(d) < tiny else d
        c = 1.0 + aa / c; c = tiny if abs(c) < tiny else c
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < 1e-14:
            break
    return h


def _betai(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_sf(t: float, df: float) -> float:
    """One-sided upper tail of Student's t."""
    if not math.isfinite(t):
        return 0.0 if t > 0 else 1.0
    p = 0.5 * _betai(0.5 * df, 0.5, df / (df + t * t))
    return p if t > 0 else 1.0 - p


def t_ppf(q: float, df: float) -> float:
    lo, hi = -200.0, 200.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if 1.0 - t_sf(mid, df) < q:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


@dataclasses.dataclass(frozen=True, eq=False)
class Layout:
    """The clustering of one set of events: era code, month position within era, ticker code, break-day code."""
    era: np.ndarray
    mpos: np.ndarray
    nmonths: tuple             # months per era code
    tick: np.ndarray
    day: np.ndarray

    @property
    def n_blocks(self) -> int:
        return sum(int(math.ceil(m / SPAN)) for m in self.nmonths if m > 0)

    @property
    def df(self) -> int:
        return max(self.n_blocks - sum(1 for m in self.nmonths if m > 0), 1)


def make_layout(era, month, ticker, day) -> Layout:
    era = np.asarray(era); month = np.asarray(month)
    eras = sorted(set(era.tolist()))
    ecode = np.array([eras.index(e) for e in era.tolist()], dtype=np.int64)
    mpos = np.zeros(len(era), dtype=np.int64); nm = []
    for k, e in enumerate(eras):
        ms = sorted(set(month[ecode == k].tolist()))
        ix = {m: i for i, m in enumerate(ms)}
        mpos[ecode == k] = [ix[m] for m in month[ecode == k].tolist()]
        nm.append(len(ms))
    return Layout(ecode, mpos, tuple(nm), np.unique(np.asarray(ticker), return_inverse=True)[1], np.unique(np.asarray(day), return_inverse=True)[1])


def estimate(x, g) -> float:
    """mean of x over g == 1, minus (when a second group exists) the mean over g == 2. Sum / count."""
    m1 = g == 1
    est = float(x[m1].sum() / m1.sum())
    m2 = g == 2
    if m2.any():
        est -= float(x[m2].sum() / m2.sum())
    return est


def block_boot_se(x, g, lay: Layout, rng, draws=DRAWS) -> float:
    """Circular moving blocks of SPAN consecutive calendar months, drawn within each era (eras never stitched); the statistic is
    recomputed as sum / count on every draw."""
    two = bool((g == 2).any())
    S1 = np.zeros(draws); N1 = np.zeros(draws); S2 = np.zeros(draws); N2 = np.zeros(draws)
    for k, nm in enumerate(lay.nmonths):
        if nm == 0:
            continue
        e = lay.era == k
        nb = int(math.ceil(nm / SPAN))
        idx = ((rng.integers(0, nm, (draws, nb))[:, :, None] + np.arange(SPAN)[None, None, :]) % nm).reshape(draws, -1)[:, :nm]
        m1 = e & (g == 1)
        S1 += np.bincount(lay.mpos[m1], weights=x[m1], minlength=nm)[idx].sum(1)
        N1 += np.bincount(lay.mpos[m1], minlength=nm).astype(float)[idx].sum(1)
        if two:
            m2 = e & (g == 2)
            S2 += np.bincount(lay.mpos[m2], weights=x[m2], minlength=nm)[idx].sum(1)
            N2 += np.bincount(lay.mpos[m2], minlength=nm).astype(float)[idx].sum(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        st = S1 / N1 - (S2 / N2 if two else 0.0)
    return float(np.nanstd(st))


def twoway_se(x, g, lay: Layout) -> float:
    """Cluster-robust standard error, two ways (ticker, break day), of the same statistic: var = V(ticker) + V(day) - V(event)
    on the influence values psi = +-(x - group mean) / group n."""
    psi = np.zeros(len(x))
    for code, sign in ((1, 1.0), (2, -1.0)):
        m = g == code
        if m.any():
            psi[m] = sign * (x[m] - x[m].mean()) / m.sum()
    use = g > 0
    vt = float((np.bincount(lay.tick[use], weights=psi[use]) ** 2).sum())
    vd = float((np.bincount(lay.day[use], weights=psi[use]) ** 2).sum())
    v = vt + vd - float((psi[use] ** 2).sum())
    return math.sqrt(v) if v > 0 else 0.0


def stat_test(x, g, lay: Layout, rng, draws=DRAWS) -> dict:
    """estimate, its standard error = the LARGER of SE_MULT x the 3-month block bootstrap and the two-way clustered one,
    t = estimate / SE with (blocks - eras) degrees of freedom, the one-sided p (estimate > 0) and the two-sided 95% interval."""
    x = np.asarray(x, dtype=float); g = np.asarray(g)
    est = estimate(x, g)
    sb = block_boot_se(x, g, lay, rng, draws)
    s2 = twoway_se(x, g, lay)
    se = max(SE_MULT * sb, s2)
    df = lay.df
    t = est / se if se > 0 else (math.inf if est > 0 else -math.inf if est < 0 else 0.0)
    half = t_ppf(0.975, df) * se
    return {"est": est, "se_boot": sb, "se_2way": s2, "se": se, "t": t, "df": df, "p": t_sf(t, df), "lo": est - half, "hi": est + half,
            "n1": int((g == 1).sum()), "n2": int((g == 2).sum())}


def holm(ps) -> list:
    """Holm step-down adjusted p-values, in the input order."""
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    adj = [0.0] * m
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * ps[i]))
        adj[i] = run
    return adj


# ------------------------------------------------------------------ the decision rule (s5)
def tail_share(a, m) -> float:
    return float((a[m] < TAIL_AT).mean())


def choose_pick(A: dict, vol, halves, lay: Layout, rng, draws=DRAWS) -> dict:
    """STEP 1 on the choose set. A: {name: per-event A array} holding V0, V0opt and every candidate; vol: the volatile-third
    mask; halves: (mask, mask). A candidate QUALIFIES when (i) its paired difference from its baseline is >= its bar and > 0 in
    both halves, (ii) its worst-loss tail is at most 1 point above V0's, (iii) its mean A is above 0. The PICK is the qualifier
    with the largest difference / standard error. Returns {"pick": name or None, "rows": {v: {...}}}."""
    g = np.where(vol, 1, 0)
    tail0 = tail_share(A["V0"], vol)
    rows = {}
    for v in CANDIDATES:
        d = A[v] - A[baseline_of(v)]
        ts = stat_test(d, g, lay, rng, draws)
        hd = [float(d[vol & h].mean()) if (vol & h).any() else float("nan") for h in halves]
        mean = float(A[v][vol].mean())
        tail = tail_share(A[v], vol)
        ok_i = ts["est"] >= BAR[v] and all(x > 0 for x in hd)
        ok_ii = tail <= tail0 + TAIL_SLACK
        ok_iii = mean > 0
        rows[v] = {"diff": ts["est"], "se": ts["se"], "ratio": (ts["est"] / ts["se"] if ts["se"] > 0 else float("nan")), "halves": hd,
                   "mean": mean, "tail": tail, "tail0": tail0, "i": ok_i, "ii": ok_ii, "iii": ok_iii, "qualifies": bool(ok_i and ok_ii and ok_iii)}
    q = [v for v in CANDIDATES if rows[v]["qualifies"]]
    pick = max(q, key=lambda v: (rows[v]["ratio"], -CANDIDATES.index(v))) if q else None
    return {"pick": pick, "rows": rows}


VERDICTS = {
    1: "PAYS - NAMED SETUP PROPOSAL",
    2: "PAYS ON THE VOLATILE THIRD ONLY - NO TRADEABLE DAILY-RANGE CUT YET, NO PROPOSAL",
    3: "A BETTER EXIT, NOT SHOWN TO BE SPECIFIC TO VOLATILE NAMES - TO THE PERIODIC TRADE REVIEW (#720)",
    4: "ALREADY PAYS UNDER THE LIVE EXIT RULES AT A ONE-DAILY-RANGE STOP",
    5: "DIRECTIONAL, NOT PROVEN - NO PROPOSAL",
    6: "WRITTEN NULL",
}
PAYS_ROWS = (1, 2, 3, 4)


def confirm_verdict(pick, A: dict, U: dict, Aslip: dict, vol, rest, trail, halves, lay: Layout, rng, draws=DRAWS) -> dict:
    """STEP 2 on the confirm set, run once. A / U / Aslip: {name: per-event array} (A = the decision unit; U = P&L in daily
    ranges, T4's unit; Aslip = A under the slippage reading). vol / rest / trail: masks (volatile third, the other two thirds,
    the trailing daily-range cut). One family of 4, Holm, one-sided, alpha 0.05; with no pick T2-T4 take p = 1 and m stays 4.
    The verdict is the FIRST matching row of the ordered list."""
    gv = np.where(vol, 1, 0)
    T = {"T1": stat_test(A["V0"], gv, lay, rng, draws)}
    f = {"pick": pick}
    if pick is not None:
        b = baseline_of(pick)
        d = A[pick] - A[b]
        T["T2"] = stat_test(A[pick], gv, lay, rng, draws)
        T["T3"] = stat_test(d, gv, lay, rng, draws)
        T["T4"] = stat_test(U[pick] - U[b], np.where(vol, 1, np.where(rest, 2, 0)), lay, rng, draws)
        f.update(bar=BAR[pick], bar_ok=T["T3"]["est"] >= BAR[pick],
                 era_mean=[float(A[pick][vol & h].mean()) if (vol & h).any() else float("nan") for h in halves],
                 era_diff=[float(d[vol & h].mean()) if (vol & h).any() else float("nan") for h in halves],
                 tail=tail_share(A[pick], vol), tail0=tail_share(A["V0"], vol),
                 slip_mean=float(Aslip[pick][vol].mean()),
                 trail_n=int(trail.sum()), trail_mean=float(A[pick][trail].mean()) if trail.any() else float("nan"),
                 trail_diff=float(d[trail].mean()) if trail.any() else float("nan"))
        f["era_ok"] = all(x > 0 for x in f["era_mean"]) and all(x > 0 for x in f["era_diff"])
        f["tail_ok"] = f["tail"] <= f["tail0"] + TAIL_SLACK
        f["slip_ok"] = f["slip_mean"] > 0
        f["trail_ok"] = f["trail_mean"] > 0 and f["trail_diff"] > 0
    ps = [T[k]["p"] if k in T else 1.0 for k in ("T1", "T2", "T3", "T4")]
    adj = holm(ps)
    rej = {k: adj[i] <= ALPHA for i, k in enumerate(("T1", "T2", "T3", "T4"))}
    f["v0_mean"] = float(A["V0"][vol].mean())
    f["v0_era"] = [float(A["V0"][vol & h].mean()) if (vol & h).any() else float("nan") for h in halves]
    f["v0_slip"] = float(Aslip["V0"][vol].mean())
    p_ok = bool(pick is not None and rej["T2"] and rej["T3"] and f["bar_ok"] and f["era_ok"] and f["tail_ok"] and f["slip_ok"])
    v0_ok = bool(rej["T1"] and all(x > 0 for x in f["v0_era"]) and f["v0_slip"] > 0)
    pick_dir = bool(pick is not None and T["T2"]["est"] > 0 and T["T3"]["est"] > 0 and f["era_ok"])
    v0_dir = bool(f["v0_mean"] > 0 and all(x > 0 for x in f["v0_era"]))
    if p_ok and rej["T4"] and f["trail_ok"]:
        row = 1
    elif p_ok and rej["T4"]:
        row = 2
    elif p_ok:
        row = 3
    elif v0_ok:
        row = 4
    elif pick_dir or v0_dir:
        row = 5
    else:
        row = 6
    return {"row": row, "verdict": VERDICTS[row], "tests": T, "p": dict(zip(("T1", "T2", "T3", "T4"), ps)),
            "p_holm": dict(zip(("T1", "T2", "T3", "T4"), adj)), "reject": rej, "facts": f,
            "p_ok": p_ok, "v0_ok": v0_ok, "pick_dir": pick_dir, "v0_dir": v0_dir}
