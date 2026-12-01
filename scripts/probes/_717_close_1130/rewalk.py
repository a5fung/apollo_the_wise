"""#717 DoD (3): the first pp-exit events on paper (CBRL #785, CAKE #788, thirds sold 11-18) re-walked with
consolidation_breakout_pp.walk_pp_arms on their fill, ORIGINAL stop, stored day-0 facts and prod daily bars (bars.out)."""
import json, sys
from datetime import date
sys.path.insert(0, ".")
from agents.market_intelligence import consolidation_breakout as cb, consolidation_breakout_pp as cpp
rows = {}
for ln in open("scripts/probes/_717_close_1130/bars.out"):
    p = ln.strip().split("|")
    if len(p) == 7 and p[0] in ("CBRL", "CAKE"):
        rows.setdefault(p[0], []).append((date.fromisoformat(p[1]), *map(float, p[2:])))
T = {"CBRL": dict(fill=68.84, stop=67.35, entry=date(2026, 11, 17), adr=0.04118840427628808,
                  live=[("2026-11-18", "partial_profit", 72.05, 83)]),
     "CAKE": dict(fill=111.86, stop=109.63, entry=date(2026, 11, 17), adr=0.04636127415904802,
                  live=[("2026-11-18", "partial_profit", 116.39, 51), ("2026-11-19", "stop_hit", 111.8, 103)])}
D0 = {"v": 1, "peak": None, "stopped": False, "exit_price": None, "exit_minute": None, "partial_price": None,
      "stop_in_force": None, "partial_minute": None}
for tk, t in T.items():
    r = rows[tk]; E = [i for i, x in enumerate(r) if x[0] == t["entry"]][0]
    cols = list(zip(*r)); bars = cb.daily_bars_from_arrays(cols[0], *cols[1:])
    fwd = bars.slice(E + 1, len(r)); facts = dict(D0, peak={"CBRL": 70.0, "CAKE": 113.67}[tk])
    res = cpp.walk_pp_arms({"fill": t["fill"], "stop": t["stop"]}, facts, closes_before=list(bars.c[:E + 1]), fwd=fwd,
                           adr20=t["adr"], arms=(cpp.PP_ARM,))[cpp.PP_ARM]
    ev = [(j, k, round(px, 4), round(fr, 4), str(fwd.dates[j - 1]) if 0 < j <= len(fwd) else None) for j, k, px, fr in res["events"]]
    print(tk, "fill", t["fill"], "stop", t["stop"], "target +2R", round(t["fill"] + 2 * (t["fill"] - t["stop"]), 4))
    print("  walk:", res.get("outcome") or res.get("status"), ev)
    print("  live:", t["live"])
