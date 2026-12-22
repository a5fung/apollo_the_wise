"""Walk every candidate row of the given years once (row 0's entry / stop / exit) and cache the trades. Usage: 02_walk.py 2020 [2021 ...]  |  02_walk.py calldays"""
import os, pickle, sys, time
import era_a_wide as X
A = X.A; t0 = time.time(); arg = sys.argv[1:]
if arg == ["calldays"]:
    S = X.load(years={2017, 2018, 2019, 2020}, days_in={r["E"] for r in X.tsv(X.S1DIR + "/picks_nights.tsv")}); name = "calldays"
else:
    ys = {int(a) for a in arg}; assert ys <= {2017, 2018, 2019, 2020, 2021}; S = X.load(years=ys); name = "_".join(map(str, sorted(ys)))
res, tally = A.walk_all(S, lambda *a, **k: None)
T = {(k[1], k[2]): t for k, t in A.trades_for(S, res, A.ENTRY, A.PRIMARY_ARM).items()}
pickle.dump({k: tuple(getattr(t, f) for f in t.__dataclass_fields__) for k, t in T.items()}, open(f"trades_{name}.pkl", "wb"))
print(name, "events", len(S["evs"]), "kept", sum(e.keep for e in S["evs"]), "filled", len(T), "mature", sum(t.mature for t in T.values()), dict(tally), f"{time.time() - t0:.0f}s")
