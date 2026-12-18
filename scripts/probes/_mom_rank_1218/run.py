"""Stockbee momentum list vs our RS on Qullamaggie's buys. PREREG.md is the spec."""
import sys, numpy as np, pandas as pd
from datetime import date
sys.path.insert(0, "/Users/alvinfung/apollo_the_wise")
from scripts.probes._cb_backtest import runner
PRE = "/Users/alvinfung/apollo_data/cb702_pre_v2"
FX = "/Users/alvinfung/apollo_the_wise/tests/fixtures/qm_breakout_scorecard"
D = runner.load_daily(__import__("pathlib").Path(PRE) / "daily_closes_all.csv.gz")
raw = runner.load_raw_close(__import__("pathlib").Path(PRE) / "daily_raw_close.csv.gz", D)
cal = D.cal; T = len(cal); n = len(D.tickers)
# dense matrices [ticker, session]; NaN where no bar
codes = np.repeat(np.arange(n), D.stop - D.start)
C = np.full((n, T), np.nan); V = np.full((n, T), np.nan); R = np.full((n, T), np.nan)
C[codes, D.ci] = D.c; V[codes, D.ci] = D.v; R[codes, D.ci] = raw
Cs = pd.DataFrame(C.T)
def roll_mean(k): return Cs.rolling(k, min_periods=k).mean().to_numpy().T
vmin3 = pd.DataFrame(V.T).rolling(3, min_periods=3).min().to_numpy().T
univ = (R > 3) & (vmin3 >= 100_000)
def shift(k):
    out = np.full_like(C, np.nan); out[:, k:] = C[:, :-k]; return out
scores = {"S10": C / roll_mean(10), "S20": C / roll_mean(20), "S40": C / roll_mean(40), "P20": C / shift(20)}
def pr(x):  # per-session percentile rank within universe
    x = np.where(univ, x, np.nan); return pd.DataFrame(x).rank(axis=0, pct=True).to_numpy()
scores["RS"] = 0.4 * pr(C / shift(21) - 1) + 0.3 * pr(C / shift(63) - 1) + 0.3 * pr(C / shift(126) - 1)
ranks = {}
for k, s in scores.items():
    s = np.where(univ & np.isfinite(s), s, np.nan)
    ranks[k] = pd.DataFrame(s).rank(axis=0, ascending=False, method="first").to_numpy()  # 1 = best
tid = {t: i for i, t in enumerate(D.tickers)}; cix = {d: i for i, d in enumerate(cal)}
def night_idx(d):
    d = pd.Timestamp(d).date(); i = np.searchsorted(np.array(cal), d, side="right") - 1
    return int(i) if i >= 0 else None
def evaluate(pop, name):
    rows, drop = [], {"no_ticker": 0, "past_bars": 0, "short_history": 0, "no_bar_on_night": 0}
    for tk, nd in pop:
        if tk not in tid: drop["no_ticker"] += 1; continue
        if pd.Timestamp(nd).date() > cal[-1]: drop["past_bars"] += 1; continue
        j = night_idx(nd); i = tid[tk]
        if j is None or j < 156: drop["short_history"] += 1; continue
        if np.isnan(C[i, j]): drop["no_bar_on_night"] += 1; continue
        r = {"ticker": tk, "night": cal[j], "in_univ": bool(univ[i, j])}
        for k, rk in ranks.items():
            r[f"{k}_rank"] = rk[i, j]
            w = rk[i, max(0, j - 29): j + 1]
            for N in (50, 100):
                r[f"{k}_on{N}"] = bool(rk[i, j] <= N); r[f"{k}_wl{N}"] = bool(np.nanmin(w) <= N) if np.isfinite(w).any() else False
        rows.append(r)
    df = pd.DataFrame(rows)
    print(f"\n== {name}: {len(df)} buys scored; dropped {drop}; in universe on the night {df.in_univ.sum()}")
    print(f"{'arm':4} {'on50':>6} {'on100':>6} {'wl50':>6} {'wl100':>6}  median rank")
    for k in ranks:
        print(f"{k:4} " + " ".join(f"{df[f'{k}_{m}'].mean()*100:5.1f}%" for m in ("on50","on100","wl50","wl100"))
              + f"  {np.nanmedian(df[f'{k}_rank']):.0f}")
    return df
# watchlist cost: distinct names in a 30-session window, averaged over sessions spaced 10 apart
print("\nwatchlist size (distinct names over 30 sessions), mean over sampled nights:")
for k, rk in ranks.items():
    for N in (50, 100):
        top = rk <= N; sizes = [int(top[:, j-29:j+1].any(axis=1).sum()) for j in range(186, T, 10)]
        print(f"  {k} top{N}: {np.mean(sizes):.0f}")
b = pd.read_csv(f"{FX}/buys.tsv", sep="\t")
p1 = evaluate(list(zip(b.ticker, b.D)), "P1 dated buys (night D)")
w = pd.read_csv(f"{FX}/buys_undated_widened.tsv", sep="\t")
print("\nP2 columns:", list(w.columns)[:12])
lo = w["lo"] if "lo" in w else None
if lo is not None:
    nights = [cal[max(0, night_idx(x) - (1 if cal[night_idx(x)] == pd.Timestamp(x).date() else 0))] if night_idx(x) is not None else x for x in lo]
    p2 = evaluate(list(zip(w.ticker, nights)), "P2 undated widened (night lo-1)")
    p2.to_csv("/Users/alvinfung/apollo_the_wise/scripts/probes/_mom_rank_1218/p2_rows.tsv", sep="\t", index=False)
p1.to_csv("/Users/alvinfung/apollo_the_wise/scripts/probes/_mom_rank_1218/p1_rows.tsv", sep="\t", index=False)
