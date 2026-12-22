"""AFTER THE FACT (not registered): Qullamaggie's calls against the other names on Apollo's list the SAME day, same level, stop, exit, 2017-20.
Also the blind power of a V2-shaped test: labels shuffled within the day, same share."""
import collections, csv, gzip, importlib.util, os, sys
from datetime import date
from pathlib import Path
import numpy as np
sys.dont_write_bytecode = True
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
rows = [r for r in csv.DictReader(gzip.open("walk_2017_2018_2019_2020.tsv.gz", "rt"), delimiter="\t") if r["u_fill_minute"]]
C = [r for r in csv.DictReader(open("his_calls_levels.tsv"), delimiter="\t") if r["E"][:4] in ("2017", "2018", "2019", "2020")]; ck = {(r["E"], r["ticker"]) for r in C}
O = collections.defaultdict(list); inb = []
for r in rows:
    k = (r["E"], r["ticker"]); (inb.append((*k, float(r["u_cut_rs_2c"]))) if k in ck else O[r["E"]].append(float(r["u_cut_rs_2c"])))
s = importlib.util.spec_from_file_location("walk_own", "02_walk_own.py"); W = importlib.util.module_from_spec(s); s.loader.exec_module(W); E, X, VR = W.E, W.X, W.VR
S = VR.load_store("A"); pos = {d: i for i, d in enumerate(S.D.cal)}; M = W.Minutes([W.PRE_MINUTES, Path("/Users/alvinfung/apollo_data/bv1_own_1221/minutes")]); ex = W.make_exit_fn(False, S.breaks); alone = []
for r in C:
    e, t = r["E"], r["ticker"]; mb, st, _ = M.get(e, [t])[t]; dl = W.daily_of(S, pos, t, date.fromisoformat(e))
    if st != "ok" or dl is None or not r["level"] or not float(r["high_E"]) > float(r["level"]): continue
    cm = E.HALF_DAY_CLOSE if e in X.A.EARLY_CLOSE else E.N; m = {k: b for k, b in VR.minutes_to_dict(mb).items() if k < cm}
    ratio, st = E.split_factor(max(b["high"] for b in m.values()), min(b["low"] for b in m.values()), float(dl[0].h[dl[2]]), float(dl[0].l[dl[2]]))
    if st == "minute_daily_mismatch": continue
    if st == "rescaled": m = E.rescale(m, ratio)
    nd = E.NameDay(t, m, list_level=float(r["level"]), adr20=float(r["adr20"]), vol_bar=float(r["vol_bar"] or 0), list_rank=1, close_minute=cm); nd.daily = dl
    E.run_day(e, [nd], slots=None, carried=[], exit_fn=ex, close_minute=cm)
    if nd.tr["fill_minute"] is not None: alone.append((e, t, W.arm_cells(nd, False)["cut_rs_2c"]))
def cmp(n, L):
    q = [(e, t, x) for e, t, x in L if O[e]]; m = collections.defaultdict(lambda: [0.0, 0]); d = np.array([x - np.mean(O[e]) for e, t, x in q])
    for (e, t, x), v in zip(q, d): m[e[:7]][0] += v; m[e[:7]][1] += 1
    ms = np.array([m[k] for k in sorted(m)]); g = np.random.default_rng(702); b = [(lambda y: y[:, 0].sum() / y[:, 1].sum())(ms[g.integers(0, len(ms), len(ms))]) for _ in range(4000)]
    print(f"{n:52s} n {len(q):3d} (of {len(L)}) days {len({e for e,_,_ in q}):3d} months {len(ms):2d} | his {np.mean([x for *_, x in q]):+.2f}  same-day others {np.mean([np.mean(O[e]) for e, *_ in q]):+.2f}  difference {d.mean():+.2f}  95% [{np.percentile(b,2.5):+.2f}, {np.percentile(b,97.5):+.2f}]  share <= 0: {np.mean(np.array(b)<=0):.1%}")
nb = lambda L, k=1: sorted(L, key=lambda z: -z[2])[k:]
print("101 fills, each call on its own:"); assert len(alone) == 101, len(alone); cmp("all", alone); cmp("without the best (SOL)", nb(alone)); cmp("without the best three", nb(alone, 3))
print("in the every-name book (listed, narrow, not already held):"); cmp("all", inb); cmp("without the best", nb(inb)); cmp("without the best three", nb(inb, 3))
# blind power: shuffle the FAST label within day on non-call days
cd = {r["E"] for r in C}; D = collections.defaultdict(list)
P = {(r["E"], r["ticker"]): float(r["pace5"]) >= .033 for f in ("pace5_2017_2018_2019.tsv", "pace5_2020.tsv") for r in csv.DictReader(open(f), delimiter="\t")}
for r in rows:
    if r["E"] not in cd: D[r["E"]].append((float(r["u_cut_rs_2c"]), P[(r["E"], r["ticker"])]))
g = np.random.default_rng(702); dd = [(np.array([x for x, _ in v]), sum(p for _, p in v)) for v in D.values()]; dd = [(x, n) for x, n in dd if 0 < n < len(x)]; out = []
for _ in range(2000):
    a = b = 0
    for x, n in dd:
        i = g.permutation(len(x))[:n]; y = x[i].sum(); a += n * (y / n - (x.sum() - y) / (len(x) - n)); b += n
    out.append(a / b)
print(f"V2-shaped test, shuffled labels: sd {np.std(out):.3f}; a real gain is seen 8 times in 10 from {2.8*np.std(out):+.2f}R (V2 read +0.215: {np.mean(np.array(out)>=.215):.1%} of shuffles as high)")
