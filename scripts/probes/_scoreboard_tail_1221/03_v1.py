"""Scoreboard V1 (registration docs/analysis/scoreboard_v1_opening_volume_prereg_2026-12-21.md). `fit` reads 2017-20 outcomes only.
`check` reads 2021 and refuses unless the fit file says Gate A PASS."""
import collections, math, os, sys
import numpy as np
import era_a as X
A = X.A; stage = sys.argv[1]; assert stage in ("fit", "check")
if stage == "check": assert "GATE A: PASS" in open("03_v1_fit.txt").read(), "Gate A did not pass: 2021 is not read"
yr = (lambda y: y <= 2020) if stage == "fit" else (lambda y: y == 2021)
cap = [r for r in X.tsv("capture.tsv") if r["keep"] == "1" and yr(int(r["year"]))]
S = X.load(); S["evs"] = [e for e in S["evs"] if yr(e.year)]
res, _ = A.walk_all(S, lambda *a, **k: None)
T = {(k[1], k[2]): t for k, t in A.trades_for(S, res, A.ENTRY, A.PRIMARY_ARM).items() if t.mature}
key = lambda r: (r["ticker"], r["E"])
days = sorted({r["E"] for r in cap}); di = {d: i for i, d in enumerate(days)}
def pace_order(rows): return sorted(rows, key=lambda r: (-float(r["pace5"]), r["ticker"]))
def fast(rows):
    f, s = [], []; by = collections.defaultdict(list)
    for r in rows: by[r["E"]].append(r)
    for d, rr in by.items():
        if len(rr) < 3: continue
        o = pace_order(rr); n = math.ceil(len(o) / 3); f += o[:n]; s += o[n:]
    return f, s
def compare(name, a, b):
    rng = np.random.default_rng(702); W = rng.multinomial(len(days), np.full(len(days), 1 / len(days)), size=2000)
    out = []
    for g in (a, b):
        x = [(di[r["E"]], T[key(r)].realized_r) for r in g if key(r) in T]
        s = np.zeros(len(days)); c = np.zeros(len(days))
        for i, v in x: s[i] += v; c[i] += 1
        v = np.array([v for _i, v in x]); out.append((len(g), len(v), v.mean(), (v.sum() - v.max()) / (len(v) - 1), v.max(), (v >= 5).mean() * 100, (v >= 10).mean() * 100, (v > 0).mean() * 100, (W @ s) / (W @ c)))
    dd = out[0][-1] - out[1][-1]; lo, hi = np.percentile(dd, [2.5, 97.5])
    print(f"\n{name}")
    for lab, o in zip(("first ", "second"), out): print(f"  {lab}: names {o[0]:6d} filled {o[1]:6d} mean R {o[2]:+.3f} | without best {o[3]:+.3f} | best {o[4]:+.1f} | >=5R {o[5]:.1f}% >=10R {o[6]:.1f}% win {o[7]:.1f}%")
    d, dt = out[0][2] - out[1][2], out[0][3] - out[1][3]
    print(f"  difference {d:+.3f}R  95% [{lo:+.3f}, {hi:+.3f}]  without best on each side {dt:+.3f}")
    return d, lo, hi, dt
el = [r for r in cap if r["elig_rank"]]
print(f"stage {stage}: rows {len(cap)}, eligible {len(el)}, days {len(days)}, filled+mature {len(T)}")
f, s = fast(el); d, lo, hi, dt = compare("GATE A - eligible names: FAST third (first) against REST (second)", f, s)
K = {r["E"]: int(r["k_his"]) for r in X.tsv(X.S1DIR + "/picks_nights.tsv")}
by = collections.defaultdict(list)
for r in el: by[r["E"]].append(r)
v1 = [r for E, rr in by.items() for r in pace_order(rr)[:K[E]]]
s1 = [r for E, rr in by.items() for r in sorted(rr, key=lambda r: int(r["elig_rank"]))[:K[E]]]
his = [r for r in cap if r["his"] == "1"]
def acct(rows): 
    tr = [T[key(r)] for r in rows if key(r) in T]; v = np.array([t.realized_r for t in tr]); o = sorted(tr, key=lambda t: -t.realized_r)[1:]
    return len(rows), len(tr), v.mean(), X.account(S, tr, days[0])["final"], np.mean([t.realized_r for t in o]), X.account(S, o, days[0])["final"], v.max()
R = {}
print("\npicks (K a day): n / filled / mean R / account / without best: mean R, account / best trade")
for n, g in (("row 0 his calls", his), ("S1 live ranking", s1), ("V1 pace", v1)):
    R[n] = acct(g); a = R[n]; print(f"  {n:16s} {a[0]:4d} {a[1]:4d} {a[2]:+.3f} {a[3]:.3f}x | {a[4]:+.3f} {a[5]:.3f}x | {a[6]:+.1f}")
print("  V1 picks that are his calls:", sum(r["his"] == "1" for r in v1), " S1:", sum(r["his"] == "1" for r in s1))
a, b = R["V1 pace"], R["S1 live ranking"]
if stage == "fit":
    c = (lo > 0, dt > 0, a[2] > b[2] and a[3] > b[3])
    print(f"\n(1) interval above 0: {c[0]}  (2) without best: {c[1]}  (3) picks beat S1 in R and account: {c[2]}\nGATE A: {'PASS' if all(c) else 'FAIL - STOPPED, 2021 not read'}")
    hp = collections.Counter()
    for E, rr in by.items():
        po = {key(r): i for i, r in enumerate(pace_order(rr), 1)}
        for r in rr:
            if r["his"] == "1": hp["n"] += 1; hp["pace5"] += po[key(r)] <= 5; hp["live5"] += int(r["elig_rank"]) <= 5; hp["fast"] += po[key(r)] <= math.ceil(len(rr) / 3)
    print("\nBESIDE - his eligible calls:", dict(hp))
    compare("BESIDE - every candidate row: FAST third against REST", *fast(cap))
    compare("BESIDE - ON our list (first) against OFF it (second)", [r for r in cap if r["on_list"] == "1"], [r for r in cap if r["on_list"] == "0"])
    li = [r for r in cap if r["on_list"] == "1"]
    compare("BESIDE - listed names: NARROW (first) against NOT narrow (second)", [r for r in li if r["narrow"] == "1"], [r for r in li if r["narrow"] == "0"])
else:
    print(f"\nCHECK 2021: {'PASS' if d > 0 and dt > 0 and a[2] > 0.025 else 'FAIL'}")
