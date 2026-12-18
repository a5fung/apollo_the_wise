import sys, yaml, numpy as np, pandas as pd
from pathlib import Path
sys.path.insert(0, "/Users/alvinfung/apollo_the_wise")
from scripts.probes._cb_backtest import runner
HERE = Path(__file__).parent; PRE = Path("/Users/alvinfung/apollo_data/cb702_pre_v2")
D = runner.load_daily(PRE / "daily_closes_all.csv.gz"); raw = runner.load_raw_close(PRE / "daily_raw_close.csv.gz", D)
T = len(D.cal); n = len(D.tickers); codes = np.repeat(np.arange(n), D.stop - D.start)
C = np.full((n, T), np.nan, dtype=np.float32); V = C.copy(); R = C.copy()
C[codes, D.ci] = D.c; V[codes, D.ci] = D.v; R[codes, D.ci] = raw
lab = {}
for line in open(HERE / "labels.out"):
    p = line.rstrip("\n").split("|")
    if len(p) == 2 and p[0] != "ticker": lab[p[0]] = p[1]
rows = yaml.safe_load(open("/Users/alvinfung/apollo_the_wise/sector_groups.yaml"))["sectors"]
ind2row = {ind: k for k, r in enumerate(rows) for ind in r["industries"]}
row_of = np.array([ind2row.get(lab.get(t), -1) for t in D.tickers])
print("tickers with a row:", int((row_of >= 0).sum()))
vmin3 = pd.DataFrame(V.T).rolling(3, min_periods=3).min().to_numpy().T
univ = (R > 3) & (vmin3 >= 100_000) & (row_of[:, None] >= 0)
def shift(k):
    o = np.full_like(C, np.nan); o[:, k:] = C[:, :-k]; return o
def rowmean(X):
    X = np.where(univ & np.isfinite(X), X, np.nan); out = np.full((len(rows), T), np.nan)
    for k in range(len(rows)):
        m = row_of == k
        if m.any():
            cnt = np.isfinite(X[m]).sum(0); s = np.nansum(X[m], 0)
            out[k] = np.where(cnt >= 5, s / np.maximum(cnt, 1), np.nan)
    return out
fwd = rowmean(np.concatenate([C[:, 21:], np.full((n, 21), np.nan, np.float32)], 1) / C - 1)
nights = list(range(130, T - 21, 5))
def evaluate(S, name):
    ex, tops = [], []
    for j in nights:
        s = S[:, j]; f = fwd[:, j]; ok = np.isfinite(s) & np.isfinite(f)
        if ok.sum() < 10: tops.append(set()); continue
        idx = np.where(ok)[0]; top = idx[np.argsort(-s[idx])[:5]]
        ex.append(f[top].mean() - f[idx].mean()); tops.append(set(top.tolist()))
    # whipsaw on daily ranks
    ent = left = 0
    prev = set()
    daily_top = []
    for j in range(130, T):
        s = S[:, j]; ok = np.isfinite(s)
        daily_top.append(set(np.where(ok)[0][np.argsort(-s[ok])[:5]].tolist()) if ok.sum() >= 10 else set())
    for t in range(1, len(daily_top) - 5):
        for r in daily_top[t] - daily_top[t - 1]:
            ent += 1; left += any(r not in daily_top[t + k] for k in range(1, 6))
    turn = np.mean([len(a - b) for a, b in zip(tops[1:], tops[:-1]) if a and b])
    print(f"{name:6} excess {np.mean(ex)*100:6.2f} pts (n={len(ex)}, hit {np.mean(np.array(ex)>0)*100:4.1f}%)  whipsaw {left/max(ent,1)*100:5.1f}% of {ent} entries  turnover {turn:.2f}/5")
for N in (21, 5, 63):
    P = rowmean(C / shift(N) - 1)
    A = rowmean(C / pd.DataFrame(C.T).rolling(N, min_periods=N).mean().to_numpy().T.astype(np.float32) - 1)
    print(f"-- N={N}"); evaluate(P, f"P{N}"); evaluate(A, f"A{N}")
