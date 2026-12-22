"""After the fact, deciding nothing: (1) what the REST names at 4%+ daily range are; (2) where the bridge's other-fill trades part."""
import csv, gzip, glob, pickle, collections
import numpy as np, era_a_wide as X
import pandas as pd
A = X.A; T = {}
for f in sorted(glob.glob("trades_20*.pkl")): T.update({k: A.Trade(*v) for k, v in pickle.load(open(f, "rb")).items()})
T = {k: t for k, t in T.items() if t.mature}
c = pd.read_csv(A.FILES["cand_A"], sep="\t", dtype=str, keep_default_na=False, usecols=["ticker", "E", "K", "adr20"]); c = c[c.K == "tl"].drop_duplicates(["ticker", "E"]); adr = {(a, b): float(d) for a, b, d in zip(c.ticker, c.E, c.adr20)}
rows = [r for r in X.tsv("capture_wide.tsv") if r["keep"] == "1" and r["year"] <= "2021"]; call = {r["E"] for r in X.tsv(X.S1DIR + "/picks_nights.tsv")}
key = lambda r: (r["ticker"], r["E"])
def cmp(lab, a, b):
    da, db = collections.defaultdict(list), collections.defaultdict(list)
    for r in a:
        if key(r) in T: da[r["E"]].append(T[key(r)].realized_r)
    for r in b:
        if key(r) in T: db[r["E"]].append(T[key(r)].realized_r)
    ds = sorted(set(da) & set(db)); n = np.array([len(da[d]) for d in ds], float); s = np.array([np.mean(da[d]) - np.mean(db[d]) for d in ds]) * n
    u = sorted({d[:7] for d in ds}); N, Q = np.zeros(len(u)), np.zeros(len(u))
    for d, x, y in zip(ds, n, s): N[u.index(d[:7])] += x; Q[u.index(d[:7])] += y
    W = np.random.default_rng(702).multinomial(len(u), np.full(len(u), 1 / len(u)), size=2000); lo, hi = np.percentile((W @ Q) / (W @ N), [2.5, 97.5])
    f = lambda z: (sum(map(len, z.values())), np.mean(sum(z.values(), [])))
    print(f"  {lab:46s} filled {f(da)[0]:5d} / {f(db)[0]:5d}  mean {f(da)[1]:+.3f} / {f(db)[1]:+.3f}  day-matched {s.sum() / n.sum():+.3f} [{lo:+.3f}, {hi:+.3f}]")
for nm, rs in (("other days 2017-20", [r for r in rows if r["E"] not in call and r["year"] <= "2020"]), ("other days 2021", [r for r in rows if r["E"] not in call and r["year"] == "2021"])):
    L = [r for r in rs if r["elig_rank"]]; Q = [r for r in rs if not r["elig_rank"]]; q4 = [r for r in Q if adr[key(r)] >= .04]
    ln = [r for r in Q if r["on_list"] == "1"]; off4 = [r for r in q4 if r["on_list"] == "0"]
    print(nm, "| REST at 4%+:", len(q4), "of which on our list, not narrow:", sum(r["on_list"] == "1" for r in q4), "| listed names under 4%:", sum(adr[key(r)] < .04 for r in L + ln))
    cmp("LIST vs REST at 4%+", L, q4); cmp("LIST vs OFF-list at 4%+", L, off4); cmp("LIST vs listed, not narrow", L, ln); cmp("all listed vs OFF-list at 4%+", L + ln, off4); cmp("OFF-list at 4%+ vs OFF-list under 4%", off4, [r for r in Q if r["on_list"] == "0" and adr[key(r)] < .04])
old = {}
with gzip.open(X.REPO + "/scripts/probes/_breakout_v1_replay_1101/out/trades.tsv.gz", "rt") as fh:
    for r in csv.DictReader(fh, delimiter="\t"):
        if "2017-03-02" <= r["E"] <= "2021-12-31" and r["filled"] == "True" and r["mature"] == "True" and r["realized_r"]: old[(r["ticker"], r["E"])] = r
both = [k for k in old if k in T]; F = lambda k: float(old[k]["fill"]); ST = lambda k: float(old[k]["stop"])
g = {"same fill": [k for k in both if abs(T[k].fill / F(k) - 1) < .01], "here LOWER": [k for k in both if T[k].fill / F(k) - 1 <= -.01], "here HIGHER": [k for k in both if T[k].fill / F(k) - 1 >= .01]}
print("BRIDGE shared fills by fill price")
for n, ks in g.items():
    if ks: print(f"  {n:12s} n {len(ks):4d}  there {np.mean([float(old[k]['realized_r']) for k in ks]):+.3f}  here {np.mean([T[k].realized_r for k in ks]):+.3f} | median fill here/there {np.median([T[k].fill / F(k) for k in ks]):.4f} | median stop distance there {np.median([1 - ST(k) / F(k) for k in ks]):.4f} here {np.median([T[k].width for k in ks]):.4f} | median fill minute there {np.median([float(old[k]['fill_minute']) for k in ks]):.0f} here {np.median([T[k].fill_minute for k in ks]):.0f}")
