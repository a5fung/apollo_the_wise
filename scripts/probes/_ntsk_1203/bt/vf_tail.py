"""Verifier: re-count the +20% / +50% tail treating a censored window that ALREADY hit the
threshold as a hit (max high is monotone in the window length). Read-only, offline, $0.
    python scripts/probes/_ntsk_1203/bt/vf_tail.py > scripts/probes/_ntsk_1203/bt/vf_tail.out
"""
import contextlib
import io
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    g = runpy.run_path(str(HERE / "an_run.py"))
D, PASS, FL, rows, daily, CF = g["D"], g["PASS"], g["FL"], g["rows"], g["daily"], g["CF"]
from datetime import date


def hits(k, n, t):
    """'y' if the max high over the first min(n, available) sessions >= t; 'n' if n sessions
    are complete and it did not; 'u' (unresolved) otherwise."""
    bars = daily.get(k[0], {})
    d0 = date.fromisoformat(k[1])
    days = sorted(d for d in bars if d >= d0)
    if not days or days[0] != d0 or not bars[d0]["o"]:
        return "x"
    o = bars[d0]["o"]
    w = days[:n]
    mx = max(bars[d]["h"] for d in w) / o - 1
    if mx >= t:
        return "y"
    return "n" if len(w) == n else "u"


def line(keys, label):
    out = [f"  {label:38} names {len(keys):3}"]
    for n, t in ((20, .20), (20, .50), (10, .20)):
        c = [hits(k, n, t) for k in keys]
        y, nn, u = c.count("y"), c.count("n"), c.count("u")
        res = y + nn
        rate = f"{y / res * 100:.0f}%" if res else "-"
        out.append(f"| {n}s +{int(t*100)}%: hit {y}, miss {nn}, open {u} (hit rate on resolved {rate})")
    print(" ".join(out))


for e in ("post", "pre"):
    print(f"-- era {e} --")
    for v in ("V1", "V3", "V2", "V4"):
        line(FL[(v, e)], f"{v} flipped")
    f2 = set(FL[("V2", e)])
    line([k for k in D[e] if k not in f2], "kept routine (not V2-flipped)")
    fd = [k for k in D[e] if rows[k]["ax"].get("a1") == 2 and (rows[k]["yoy"] or 0) >= 25]
    line(fd, "all fast+easing (a1=2, yoy>=25)")
    line(PASS[e], "already strong (never downgraded)")
print("-- pooled --")
for v in ("V1", "V3", "V2"):
    line(FL[(v, "post")] + FL[(v, "pre")], f"{v} flipped")
line([k for e in ("pre", "post") for k in D[e] if k not in set(FL[("V2", e)])], "kept routine")
line(PASS["pre"] + PASS["post"], "already strong")
print("-- per flipped name (post) --")
for k in sorted(set(FL[("V2", "post")]) | set(FL[("V3", "post")]), key=lambda x: x[1]):
    print(f"  {k[0]:5} {k[1]}  20s+20% {hits(k, 20, .2)}  10s+20% {hits(k, 10, .2)}  would-alert {CF[k]['high']}")
print("-- sector cells (post, downgraded, tier row) --")
tier = g["tier"]
Dt = [k for k in D["post"] if k in tier]
for sc in ("t", "f"):
    line([k for k in Dt if tier[k]["sector_confirm"] == sc], f"downgraded sector_confirm={sc}")
    print("    hits 10s+20%:", [k for k in Dt if tier[k]["sector_confirm"] == sc and hits(k, 10, .2) == "y"][:20] if sc == "t" else "")
print("-- 11-06 vs other dates, 10s +20% (downgraded, post, tier row) --")
for sc in ("t", "f"):
    for on in (True, False):
        ks = [k for k in Dt if tier[k]["sector_confirm"] == sc and (k[1] == "2026-11-06") == on]
        c = [hits(k, 10, .2) for k in ks]
        print(f"  sector={sc} {'on 11-06' if on else 'other dates'}: names {len(ks)} hit {c.count('y')} miss {c.count('n')} open {c.count('u')}")
print("-- hits over ALL names, 10s +20% (post) --")
for lab, ks in (("V2 flipped", FL[("V2", "post")]), ("kept routine", [k for k in D["post"] if k not in set(FL[("V2", "post")])]), ("already strong", PASS["post"])):
    c = [hits(k, 10, .2) for k in ks]
    print(f"  {lab}: {c.count('y')} of {len(ks)} hit, {c.count('n')} miss, {c.count('u')} open, {c.count('x')} no bar")
