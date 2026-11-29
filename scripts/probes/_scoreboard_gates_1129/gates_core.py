#!/usr/bin/env python3
"""Scoreboard row G (layer: selection) — OUTCOME-FREE per-gate miss table for the 250 fit-year (2017-20) buys of his that
our live list (breakout_v1.5-narrow) does not carry narrow: 179 never on the list + 71 on the list but not narrow.

PRE-DECLARED RULES (written before any count):
  * nights: every session E of the buy's window, night D = the session before (S2's `nights_needed`). Dated buy = 1 night.
  * the buy's night = the window night with the FEWEST failing gates (ties: earliest). For the 71 only nights where it IS listed
    are eligible (so the narrow reading is the one that fails). Sensitivity: the FIRST window night.
  * gates, in live order: pool pre-filters of `night_members` (listable/security type, identity_break, short history) ->
    universe (floors) -> v1_gates GATES (history, universe, pinned, adr, rs, prior_move, base_depth, ema21) -> the three
    CONTEXT gates -> NARROW (the 2026-11-25 reading; not a list gate, the entry test). `rs` for a name the pool never took
    (floors / no r63) = the percentile it WOULD have had (the name added to that night's cross-section, counterfactual).
  * every gate is evaluated through the live code (bv.v1_gates, bv.context_gates via it, bv.security_admitted, narrow_of);
    only `night_members`' silent drops are re-tested with the same functions, and ASSERTED equal to live membership.
  * NO outcome: no bar after D is read by anything here (the S2 fire flag is NOT used).
"""
import os, sys, math
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
S2 = os.path.join(HERE, "..", "_scoreboard_s2_1129")
sys.path.insert(0, S2)
import s2_core as C
from agents.market_intelligence import breakout_v1 as bv, breakout_v1_list as bl, consolidation_breakout as cb
from agents.market_intelligence.broker.breakout_v1_entry import narrow_of

ORDER = ["listable", "identity_break", "history", "universe", "pinned", "adr", "rs", "prior_move", "base_depth", "ema21",
         "sma50_falling_under", "downtrend_6m", "lower_line", "narrow"]
LIST_GATES = ORDER[:-1]


class NightCache:
    def __init__(self, ctx):
        self.ctx, self.n = ctx, {}
        self.R = ctx.PAR.R
        self.runner = ctx.PAR.runner

    def night(self, ci):
        if ci not in self.n:
            ctx = self.ctx
            members, _ = self.R.night_members(ctx.S, ctx.facts, ci, ctx.rows_at)
            groups = [ctx.sic2.get(m["ticker"]) for m in members]
            rs_best, _xs, _ = bl.night_cross_section(members, groups)
            self.n[ci] = {"members": members, "groups": groups, "rs": {m["ticker"]: r for m, r in zip(members, rs_best)},
                          "rows": dict(ctx.rows_at.get(ci, [])), "cf": {}}
        return self.n[ci]

    def rs_counterfactual(self, ci, t, f, li):
        nt = self.night(ci)
        if t in nt["cf"]:
            return nt["cf"][t]
        r = [None if np.isnan(f[h][li]) else float(f[h][li]) for h in ("r21", "r63", "r126")]
        if r[1] is None:
            nt["cf"][t] = None
            return None
        extra = {"ticker": t, "r21": r[0], "r63": r[1], "r126": r[2]}
        rs, _x, _ = bl.night_cross_section(nt["members"] + [extra], nt["groups"] + [self.ctx.sic2.get(t)])
        nt["cf"][t] = float(rs[-1])
        return nt["cf"][t]


def eval_name(cache, ci, t):
    """-> dict {stage, gates: {gate: (pass|None, value-dict)}, fails: [..in ORDER], n_unevaluated}. stage 'no_data' when the
    name has no bar on the night."""
    ctx = cache.ctx
    S, D, facts = ctx.S, ctx.S.D, ctx.facts
    nt = cache.night(ci)
    k = D.tid.get(t)
    if k is None:
        return {"stage": "no_data", "why": "not_in_store", "gates": {}, "fails": []}
    if k not in nt["rows"]:
        return {"stage": "no_data", "why": "no_bar_on_night", "gates": {}, "fails": []}
    i = nt["rows"][k]
    f = facts[k]
    li = i - f["a"]
    st = S.types.get(t)
    ok, why = bv.security_admitted(t, st, S.etv_names.get(t))
    brk = bool(f["brk"][li])
    short = li + 1 < cb.DOLLAR_VOL_WINDOW
    floors_ok = bool(f["raw"][li] >= bv.MIN_PRICE and f["dv"][li] >= bv.MIN_DOLLAR_VOL)
    r63 = not np.isnan(f["r63"][li])
    pool_in = (why != "ticker") and (not brk) and (not short) and floors_ok and r63
    assert pool_in == (t in nt["rs"]), (ci, t, pool_in)                      # live RS-pool membership reproduced
    G = {}
    G["listable"] = (bool(ok), {"security_type": st or "", "why": why})
    G["identity_break"] = (not brk, {})
    bars, cidx = cache.runner.bars_for(D, k)
    lo_s = int(np.searchsorted(cidx, ci - bl.HISTORY_SESSIONS + 1))
    sb, sc = bars.slice(lo_s, li + 1), np.asarray(cidx[lo_s:li + 1], dtype=np.int64)
    hist = (not short) and bool(bv.history_ok(len(sb) - 1, sc))
    G["history"] = (hist, {"bars_to_d": int(li + 1), "need": bv.MIN_BARS})
    rs = nt["rs"].get(t)
    cf = False
    if rs is None:
        rs, cf = cache.rs_counterfactual(ci, t, f, li), True
    g = None
    if hist:
        g = bv.v1_gates(sb, len(sb) - 1, rs_best=rs, cidx=sc)
        for kx in ("universe", "pinned", "adr", "rs", "prior_move", "base_depth", "ema21", "sma50_falling_under",
                   "downtrend_6m", "lower_line"):
            G[kx] = (g["gates"][kx]["pass"], g["gates"][kx]["value"])
        nr = narrow_of({"narrow": g["narrow"]})
        G["narrow"] = (bool(nr["ok"]), {"ratio": nr["ratio"], "max": nr["max"]})
        if cf:
            G["rs"] = (G["rs"][0], dict(G["rs"][1], counterfactual=True))
        # UNIVERSE = the pool's own floors test on the RAW close (the live scan reads the raw close at D). `v1_gates` called with
        # the default raw_close reads the STORED (split-adjusted) close, which in prod IS the raw close; in this store they differ
        # on a name that later reverse-split (FCEL raw $0.69 vs adjusted $20.7), so the raw-close test is the faithful one.
        G["universe"] = (floors_ok, {"raw_close": float(f["raw"][li]), "dollar_vol20": float(f["dv"][li])})
    else:
        G["universe"] = (floors_ok, {"raw_close": float(f["raw"][li]), "dollar_vol20": float(f["dv"][li])})
        for kx in ORDER:
            G.setdefault(kx, (None, None))
    fails = [x for x in ORDER if G[x][0] is False]
    unev = [x for x in ORDER if G[x][0] is None]
    # live listing = in pool AND v1 ok AND listable
    live_listed = bool(pool_in and ok and g is not None and g["ok"])
    return {"stage": "eval", "gates": G, "fails": fails, "unev": unev, "listed_live": live_listed, "rs_cf": cf}
