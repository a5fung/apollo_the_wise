"""Alert-stage scarcity per regime (same measure as the 10-31 read): mi_alert_rank_shadow rows since 2026-08-17, 5-day best high
from the EP-day open in ADR20 multiples, regime = mi_market_regime on the alert date. Matured = >= 6 sessions of bars from d0."""
import os
D = os.path.dirname(os.path.abspath(__file__))
reg = {}
for ln in open(os.path.join(D, "q3_regime.out")):
    p = ln.strip().split("|")
    if len(p) == 2 and p[0][:2] == "20": reg[p[0]] = p[1]
cells = {}
for ln in open(os.path.join(D, "q2_alerts.out")):
    p = ln.rstrip("\n").split("|")
    if len(p) < 18 or not p[1][:2] == "20": continue
    tk, d, adr, filled, sess, mh5 = p[0], p[1], p[2], p[4] == "t", int(p[12] or 0), p[13]
    c = cells.setdefault(reg.get(d, "(none)"), {"n": 0, "filled": 0, "mat": 0, "x3": [], "x8": 0})
    c["n"] += 1; c["filled"] += filled
    if sess >= 6 and mh5 and adr and float(adr) > 0:
        c["mat"] += 1; x = float(mh5) / float(adr)
        if x >= 3: c["x3"].append(f"{tk} {x:.1f}x")
        if x >= 8: c["x8"] += 1
print("regime        alerts filled matured  >=3x ADR       >=8x  names")
for k in ("Bull", "Choppy", "Correcting", "Crisis", "(none)"):
    if k in cells:
        c = cells[k]; pct = f"{len(c['x3'])/c['mat']*100:.0f}%" if c["mat"] else "-"
        print(f"{k:12s} {c['n']:6d} {c['filled']:6d} {c['mat']:7d}  {len(c['x3']):3d} ({pct:>4s})  {c['x8']:5d}  {c['x3']}")
