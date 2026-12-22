"""Blind capture: first-5-minute volume / 20-session average daily volume at D (V1's `pace5`) for every walked row 2017-20. Reads no outcome column.
Usage: 07_pace5.py YEAR...  -> pace5_<years>.tsv"""
import csv, gzip, importlib.util, os, sys
from datetime import date
from pathlib import Path
import numpy as np
sys.dont_write_bytecode = True
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
s = importlib.util.spec_from_file_location("walk_own", os.path.join(H, "02_walk_own.py")); W = importlib.util.module_from_spec(s); s.loader.exec_module(W); E, X, VR = W.E, W.X, W.VR
Y = sys.argv[1:]; assert all(y in ("2017", "2018", "2019", "2020") for y in Y)
by, _ = W.read_walk_rows(os.path.join(H, "list_all.tsv.gz")); S = VR.load_store("A"); pos = {d: i for i, d in enumerate(S.D.cal)}
M = W.Minutes([W.PRE_MINUTES, Path("/Users/alvinfung/apollo_data/bv1_own_1221/minutes")])
with open(os.path.join(H, f"pace5_{'_'.join(Y)}.tsv"), "w") as fh:
    fh.write("E\tticker\tpace5\n")
    for e in sorted(d for d in by if d[:4] in Y):
        got = M.get(e, [r["ticker"] for r in by[e]])
        for r in by[e]:
            t = r["ticker"]; mb, st, _ = got[t]; dl = W.daily_of(S, pos, t, date.fromisoformat(e)) if st == "ok" else None
            if dl is None: continue
            cm = E.HALF_DAY_CLOSE if e in X.A.EARLY_CLOSE else E.N; m = {k: b for k, b in VR.minutes_to_dict(mb).items() if k < cm}   # as the walk
            if not m: continue
            ratio, st = E.split_factor(max(b["high"] for b in m.values()), min(b["low"] for b in m.values()), float(dl[0].h[dl[2]]), float(dl[0].l[dl[2]]))
            if st not in ("ok", "rescaled"): continue
            if st == "rescaled": m = E.rescale(m, ratio)
            j = dl[2]; a = float(np.mean(dl[0].v[j - 20:j])); fh.write(f"{e}\t{t}\t{sum(m[k]['volume'] for k in range(5) if k in m) / a if a > 0 else 0:.6f}\n")
