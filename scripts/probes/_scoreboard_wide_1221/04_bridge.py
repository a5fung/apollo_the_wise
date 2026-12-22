"""Bridge to the 11-01 paper replay (2017-21 rows of its committed trades file). Same trades, two engines; what is in only one."""
import csv, gzip, glob, pickle, collections
import numpy as np, era_a_wide as X
A = X.A; T = {}
for f in sorted(glob.glob("trades_20*.pkl")): T.update({k: A.Trade(*v) for k, v in pickle.load(open(f, "rb")).items()})
T = {k: t for k, t in T.items() if t.mature}
cap = {(r["ticker"], r["E"]): r for r in X.tsv("capture_wide.tsv") if r["keep"] == "1"}
old = {}
with gzip.open(X.REPO + "/scripts/probes/_breakout_v1_replay_1101/out/trades.tsv.gz", "rt") as fh:
    for r in csv.DictReader(fh, delimiter="\t"):
        if "2017-03-02" <= r["E"] <= "2021-12-31": old[(r["ticker"], r["E"])] = r
fil = {k: r for k, r in old.items() if r["filled"] == "True" and r["mature"] == "True" and r["realized_r"]}
print("filled there but no result recorded:", sum(r["filled"] == "True" and not r["realized_r"] for r in old.values()), "| rows", len(old), "| filled", sum(r["filled"] == "True" for r in old.values()))
m = lambda v: f"n {len(v):5d} mean {np.mean(v):+.3f} without best {(np.sum(v) - np.max(v)) / (len(v) - 1):+.3f}" if len(v) > 1 else f"n {len(v)}"
r0 = lambda ks: [float(fil[k]["realized_r"]) for k in ks]; r2 = lambda ks: [float(fil[k]["r_2c"]) for k in ks]
print("11-01 replay, filled+mature, 2017-03..2021-12:", m(r0(fil)), "| at 2c", m(r2(fil)))
cp = [k for k in fil if fil[k]["adm_cap"] == "True"]; print("  its 5-slot book:", m(r0(cp)), "| at 2c", m(r2(cp)))
sh = [k for k in fil if k in cap]; print("its fills that are rows of the wide frame:", len(sh), "of", len(fil), "| on LIST here", sum(bool(cap[k]["elig_rank"]) for k in sh))
both = [k for k in sh if k in T]
print("filled in both: its engine", m(r0(both)), "| this engine", m([T[k].realized_r for k in both]))
print("  same fill price (1%):", np.mean([abs(T[k].fill / float(fil[k]["fill"]) - 1) < .01 for k in both]).round(3), " same stop (1%):", np.mean([abs(T[k].stop / float(fil[k]["stop"]) - 1) < .01 for k in both]).round(3))
no = [k for k in fil if k not in cap]; print("its fills NOT in the wide frame:", m(r0(no)))
L = [k for k, r in cap.items() if r["elig_rank"] and k in T and r["year"] != "2022"]
print("LIST fills here:", m([T[k].realized_r for k in L]), "| of them filled there too", len(set(L) & set(fil)), "| not there", m([T[k].realized_r for k in L if k not in fil]))
print("reasons there for LIST fills it did not fill:", collections.Counter((old[k]["reason"] or "?").split(":")[1][:28] if k in old and ":" in (old[k]["reason"] or "") else ("in its list, " + str(old[k]["outcome"]) if k in old else "not on its list") for k in L if k not in fil).most_common(8))

# where the shared trades part: same stop or not; and the exits on identical entries
same = [k for k in both if abs(T[k].stop / float(fil[k]["stop"]) - 1) < .01 and abs(T[k].fill / float(fil[k]["fill"]) - 1) < .01]
print("same fill and stop: its engine", m(r0(same)), "| this engine", m([T[k].realized_r for k in same]))
w = lambda ks, f: np.median([f(k) for k in ks]); print("median stop distance, shared fills: there", round(w(both, lambda k: 1 - float(fil[k]["stop"]) / float(fil[k]["fill"])), 4), "here", round(w(both, lambda k: T[k].width), 4))
lk = [k for k in L if k in fil]; print("LIST fills filled there too: its engine", m(r0(lk)), "| here", m([T[k].realized_r for k in lk]))
