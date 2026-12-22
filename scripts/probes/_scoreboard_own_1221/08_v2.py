"""Scoreboard V2, exactly as docs/analysis/scoreboard_v2_opening_volume_own_frame_prereg_2026-12-22.md fixes it. Outcomes 2017-20 only."""
import collections, csv, gzip, sys
import numpy as np
CUT, Y = 0.033, ("2017", "2018", "2019", "2020")
pace = {(r["E"], r["ticker"]): float(r["pace5"]) for f in ("pace5_2017_2018_2019.tsv", "pace5_2020.tsv") for r in csv.DictReader(open(f), delimiter="\t")}
rows = [r for r in csv.DictReader(gzip.open("walk_2017_2018_2019_2020.tsv.gz", "rt"), delimiter="\t") if r["E"][:4] in Y]
C = [r for r in csv.DictReader(open("his_calls_levels.tsv"), delimiter="\t") if r["E"][:4] in Y]; his = {(r["E"], r["ticker"]) for r in C}; cd = {r["E"] for r in C}
k = lambda r: (r["E"], r["ticker"]); R = lambda r: float(r["u_cut_rs_2c"]); F = [r for r in rows if r["u_fill_minute"]]; assert all(k(r) in pace for r in F)
fast = lambda r: pace[k(r)] >= CUT
def dm(a, b):
    """day-matched: (sum of n_fast x day difference, sum of n_fast) by month"""
    A, B = collections.defaultdict(list), collections.defaultdict(list)
    for r in a: A[r["E"]].append(R(r))
    for r in b: B[r["E"]].append(R(r))
    m = collections.defaultdict(lambda: [0.0, 0])
    for d in A.keys() & B.keys(): m[d[:7]][0] += len(A[d]) * (np.mean(A[d]) - np.mean(B[d])); m[d[:7]][1] += len(A[d])
    return m
val = lambda m, ks=None: sum(m[x][0] for x in (ks or m)) / max(1, sum(m[x][1] for x in (ks or m)))
def drop(L): b = max(L, key=R); return [r for r in L if r is not b]
def read(name, L):
    a, b = [r for r in L if fast(r)], [r for r in L if not fast(r)]; m = dm(a, b); ms = sorted(m); g = np.random.default_rng(702)
    lo, hi = np.percentile([val(m, [ms[j] for j in g.integers(0, len(ms), len(ms))]) for _ in range(2000)], [2.5, 97.5]); d = val(m); dn = val(dm(drop(a), drop(b)))
    yr = {y: val(dm([r for r in a if r["E"][:4] == y], [r for r in b if r["E"][:4] == y])) for y in Y if any(r["E"][:4] == y for r in a)}
    f = lambda q: f"n {len(q)} mean {np.mean([R(r) for r in q]):+.3f} without best {np.mean([R(r) for r in drop(q)]):+.3f} win {np.mean([R(r) > 0 for r in q]):.0%} 5R+ {np.mean([R(r) >= 5 for r in q]):.1%}"
    print(f"\n{name}\n  FAST {f(a)}\n  SLOW {f(b)}\n  difference (day-matched) {d:+.3f}  95% [{lo:+.3f}, {hi:+.3f}]  without best each side {dn:+.3f}  by year " + " ".join(f"{y}:{v:+.3f}" for y, v in yr.items()))
    print("  mean by year FAST / SLOW: " + " ".join(f"{y}: {np.mean([R(r) for r in a if r['E'][:4]==y]):+.2f} ({sum(r['E'][:4]==y for r in a)}) / {np.mean([R(r) for r in b if r['E'][:4]==y]):+.2f}" for y in yr))
    return a, d, lo, dn, yr
a, d, lo, dn, yr = read("DECIDING: days without a Qullamaggie call, 2017-20", [r for r in F if r["E"] not in cd])
read("beside: his call days", [r for r in F if r["E"] in cd]); read("beside: every day", F)
af = np.mean([fast(r) for r in F]); 
# his filled calls: each on its own (03_read.calls: 101 fill); here those of them in the book, plus the pace of all his calls that broke the level
hf = [r for r in F if k(r) in his]; hs = np.mean([fast(r) for r in hf]); hb = [r for r in rows if k(r) in his and k(r) in pace]
print(f"\nhis filled calls in the book: {sum(fast(r) for r in hf)} of {len(hf)} FAST ({hs:.0%}); all fills {af:.0%} FAST; his calls that broke the level: {sum(fast(r) for r in hb)} of {len(hb)} FAST; mean R of his FAST {np.mean([R(r) for r in hf if fast(r)]):+.2f}, SLOW {np.mean([R(r) for r in hf if not fast(r)]):+.2f}")
s = [r for r in rows if r["s_fill_minute"]]; q = lambda L: f"n {len(L)} mean {np.mean([float(r['s_cut_rs_2c']) for r in L]):+.3f}"
print("beside: paper book as seated, FAST", q([r for r in s if fast(r)]), "| SLOW", q([r for r in s if not fast(r)]))
ma, mb = np.mean([R(r) for r in a]), np.mean([R(r) for r in drop(a)])
bars = (lo > 0, dn > 0, sum(v > 0 for v in yr.values()) >= 3, ma > 0 and mb > 0, hs >= af)
print("\n1 interval above 0:", bars[0], "| 2 without best:", bars[1], "| 3 at least 3 of 4 years:", bars[2], "| 4 FAST makes money:", bars[3], "| 5 keeps his names:", bars[4], "\nV2:", "PASS" if all(bars) else "FAIL - STOPPED, 2021 not read")
