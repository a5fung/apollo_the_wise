"""Scoreboard L1 (docs/analysis/scoreboard_l1_list_vs_random_prereg_2026-12-21.md). Usage: 03_l1.py smoke (his 2017-20 call days, already public) | run"""
import collections, glob, os, pickle, sys
import numpy as np
import era_a_wide as X
A = X.A; mode = sys.argv[1]; assert mode in ("smoke", "run")
T = {}
for f in (["trades_calldays.pkl"] if mode == "smoke" else sorted(glob.glob("trades_20*.pkl"))):
    T.update({k: A.Trade(*v) for k, v in pickle.load(open(f, "rb")).items()})
T = {k: t for k, t in T.items() if t.mature}
rows = [r for r in X.tsv("capture_wide.tsv") if r["keep"] == "1" and int(r["year"]) <= (2020 if mode == "smoke" else 2021)]
call = {r["E"] for r in X.tsv(X.S1DIR + "/picks_nights.tsv")}
if mode == "smoke": rows = [r for r in rows if r["E"] in call]
key = lambda r: (r["ticker"], r["E"])
by = collections.defaultdict(list)
for r in rows: by[r["E"]].append(r)
def R(rs): return [(r["E"], T[key(r)].realized_r) for r in rs if key(r) in T]
def matched(a, b):
    """day-matched difference. returns arrays per day: n_a, sum over a, mean_b"""
    da, db = collections.defaultdict(list), collections.defaultdict(list)
    for E, v in a: da[E].append(v)
    for E, v in b: db[E].append(v)
    ds = sorted(set(da) & set(db)); n = np.array([len(da[d]) for d in ds], float)
    return ds, n, np.array([np.mean(da[d]) - np.mean(db[d]) for d in ds]) * n
def drop_best(x):
    if not x: return x
    i = max(range(len(x)), key=lambda i: x[i][1]); return x[:i] + x[i + 1:]
def boot(ds, n, s, unit):
    u = sorted({unit(d) for d in ds}); ix = {q: i for i, q in enumerate(u)}; N, Q = np.zeros(len(u)), np.zeros(len(u))
    for d, a, b in zip(ds, n, s): N[ix[unit(d)]] += a; Q[ix[unit(d)]] += b
    W = np.random.default_rng(702).multinomial(len(u), np.full(len(u), 1 / len(u)), size=2000)
    return np.percentile((W @ Q) / (W @ N), [2.5, 97.5])
def line(lab, x):
    v = np.array([b for _a, b in x]) if x else np.array([np.nan])
    w = np.sort(v)[:-1] if len(v) > 1 else v
    print(f"    {lab:6s} filled {len(x):6d} mean {v.mean():+.3f} | without best {w.mean():+.3f} | best {v.max():+6.1f} | win {100 * (v > 0).mean():.1f}% >=5R {100 * (v >= 5).mean():.1f}% >=10R {100 * (v >= 10).mean():.1f}%")
def compare(title, ra, rb, la="LIST", lb="REST"):
    a, b = R(ra), R(rb); print(f"\n  {title}: names {len(ra)} / {len(rb)}"); line(la, a); line(lb, b)
    ds, n, s = matched(a, b)
    if not ds: print("    no matched day"); return None
    d = s.sum() / n.sum(); m = boot(ds, n, s, lambda q: q[:7]); dd = boot(ds, n, s, lambda q: q)
    x = matched(drop_best(a), drop_best(b)); dt = x[2].sum() / x[1].sum()
    print(f"    day-matched difference {d:+.3f}R on {len(ds)} days  95% months [{m[0]:+.3f}, {m[1]:+.3f}]  days [{dd[0]:+.3f}, {dd[1]:+.3f}]  without best {dt:+.3f}")
    return d, m[0], dt
def split(rs): return [r for r in rs if r["elig_rank"]], [r for r in rs if not r["elig_rank"]]
def order(rs): e = split(rs)[0]; return [r for r in e if int(r["elig_rank"]) <= 5], [r for r in e if int(r["elig_rank"]) > 5]
sets = {"his call days 2017-20": [r for r in rows if r["E"] in call and int(r["year"]) <= 2020]}
if mode == "run":
    sets["OTHER days 2017-20 (deciding)"] = [r for r in rows if r["E"] not in call and int(r["year"]) <= 2020]
    sets["other days 2021"] = [r for r in rows if r["E"] not in call and r["year"] == "2021"]
    sets["his call days 2021"] = [r for r in rows if r["E"] in call and r["year"] == "2021"]
out = {}
for n, rs in sets.items():
    print(f"\n=== {n}: {len({r['E'] for r in rs})} days, {len(rs)} walkable names; under 300 sessions of history: {len({r['E'] for r in rs if int(r['sessions']) < 300})} days")
    out[n, 1] = compare("READ 1 list vs rest", *split(rs)); out[n, 2] = compare("READ 2 top 5 vs rest of list", *order(rs), "TOP5", "OTHERS")
if mode == "run":
    dec = sets["OTHER days 2017-20 (deciding)"]; yrs = {}
    print("\n=== by year, other days")
    for y in "2017 2018 2019 2020 2021".split(): yrs[y] = compare(y, *split([r for r in rows if r["E"] not in call and r["year"] == y]))
    r1, r2 = out["OTHER days 2017-20 (deciding)", 1], out["OTHER days 2017-20 (deciding)", 2]
    c = [r1[1] > 0, r1[2] > 0, sum(yrs[y][0] > 0 for y in "2017 2018 2019 2020".split()) >= 3, out["other days 2021", 1][0] > 0]
    print(f"\nREAD 1: interval above 0 {c[0]} | without best {c[1]} | 3 of 4 years {c[2]} | 2021 above 0 {c[3]} -> {'THE LIST EARNS ITS PLACE' if all(c) else 'FAIL'}")
    print(f"READ 2: interval above 0 {r2[1] > 0} | without best {r2[2] > 0} -> {'THE RANKING ADDS' if r2[1] > 0 and r2[2] > 0 else 'FAIL'}")
his = [r for r in rows if r["his"] == "1"]
print(f"\nhis calls among walkable rows {len(his)}: on LIST {sum(bool(r['elig_rank']) for r in his)}, in the top 5 {sum(bool(r['elig_rank']) and int(r['elig_rank']) <= 5 for r in his)}")
import bisect; from datetime import date
DA, _ = A.load_daily_subset(A.FILES["export_A"], keep={"QQQ"}); S = {"Ds": {"A": DA}}
def acct(rs): return X.account(S, [T[key(r)] for r in rs if key(r) in T], min(by))["final"]
pick = [r for d in by.values() for r in order(d)[0]]; rng = np.random.default_rng(702)
dr = [acct([d[i] for d in by.values() for i in rng.choice(len(d), min(5, len(d)), replace=False)]) for _ in range(20 if mode == "smoke" else 200)]
f = acct(pick); print(f"account, all days of this run: top 5 a day {f:.3f}x | random 5 a day: median {np.median(dr):.3f}x, 5-95% [{np.percentile(dr, 5):.3f}, {np.percentile(dr, 95):.3f}], draws at or above ours {np.mean(np.array(dr) >= f) * 100:.0f}%")
