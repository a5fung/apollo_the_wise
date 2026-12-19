"""Draw the picks per README.md: usage  python pick.py <rows.out> <seed> > picks.json"""
import sys, io, json, numpy as np, pandas as pd
rows = pd.read_csv(io.StringIO("\n".join(l for l in open(sys.argv[1]).read().splitlines() if "|" in l)), sep="|")
rows = rows[~rows.ticker.isin(open("exclude.txt").read().split())]  # sheet 3: tickers already shown excluded (README)
rng = np.random.default_rng(int(sys.argv[2]))
def group(g):
    d = rows[rows.grade.isin(g)].sort_values(["scan_date", "ticker"]).drop_duplicates("ticker").reset_index(drop=True)
    return d.iloc[rng.permutation(len(d))]
a = group(["A+"]).head(6)
bc = group(["B", "C"]); bc = bc[~bc.ticker.isin(a.ticker)].head(6)
allp = pd.concat([a, bc]).reset_index(drop=True)
allp = allp.iloc[rng.permutation(len(allp))]
print(json.dumps([{k: (str(v) if k != "level" else float(v)) for k, v in r.items()} for r in allp[["scan_date","ticker","grade","level"]].to_dict("records")], indent=0))
