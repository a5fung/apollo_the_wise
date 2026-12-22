#!/usr/bin/env python3
"""OWN-BUYS frame, OUTCOME-FREE: the live buy level, ADR20 and volume bar for ALL 236 of Qullamaggie's calls
(scripts/probes/_scoreboard_s1_1129/his_calls_on_our_list.tsv), the 36 that are not on our list included.

The level is what the LIVE gate function `breakout_v1.v1_gates` returns on the bars of the night before E, sliced the way
the nightly job slices them (the last `breakout_v1_list.HISTORY_SESSIONS` calendar sessions to the night, D = the last bar;
`_717_pick_live_1114/01_parity.live_night`). The level exists whether or not a gate fails; only a failed history gate (or
no bar that night) leaves none - those rows are NAMED. `rs_best` is not needed for the level and is not computed here, so
the rs gate is left out of `gates_failed`. For the calls that ARE on the list the three numbers are asserted equal to
list_all.tsv.gz. No fill, stop or R. Never opens apollo_data/cb702/.

  python3 -B his_calls.py        -> his_calls_levels.tsv
"""
import csv
import gzip
import os
import sys
from datetime import date

import numpy as np

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import own_engine as E  # noqa: E402  (imports era_a_wide first: the sealed-folder guard)

X, VR, bve = E.X, E.VR, E.bve
bv, bl, runner = VR.bv, VR.bvl, VR.runner
OUT = os.path.join(HERE, "his_calls_levels.tsv")
COLS = ("E", "D", "ticker", "on_list", "narrow_file", "narrow_gate", "narrow_ratio", "level", "level_source", "adr20", "vol_bar",
        "equals_list", "history_ok", "gates_failed", "open_E", "high_E", "low_E", "close_E", "vol_E", "note")


def main() -> int:
    calls = X.tsv(os.path.join(X.S1DIR, "his_calls_on_our_list.tsv"))
    assert len(calls) == 236
    want = {(r["E"], r["ticker"]) for r in calls}
    listed = {}
    with gzip.open(os.path.join(HERE, "list_all.tsv.gz"), "rt") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if (r["E"], r["ticker"]) in want:
                listed[(r["E"], r["ticker"])] = r
    S = VR.load_store("A")                                   # cb702_pre_v2 only
    D = S.D
    cal_pos = {d: i for i, d in enumerate(D.cal)}
    out, n_eq, no_level, n_gate_err = [], 0, [], 0
    for r in calls:
        e, t = r["E"], r["ticker"]
        on_list = r["on_list"] == "True"
        row = dict.fromkeys(COLS, "")
        row.update(E=e, ticker=t, on_list=int(on_list), narrow_file=int(r["narrow"] == "True"))
        ci = cal_pos.get(date.fromisoformat(e))
        k = D.tid.get(t)
        if ci is None or ci == 0 or k is None:
            row["note"] = "E not a session of the store" if ci is None or ci == 0 else "ticker not in the daily store"
            no_level.append((e, t, row["note"])); out.append(row); continue
        night = ci - 1
        row["D"] = D.cal[night].isoformat()
        bars, cidx = runner.bars_for(D, k)
        j = int(np.searchsorted(cidx, ci))
        if j < len(cidx) and int(cidx[j]) == ci:
            row.update(open_E=repr(float(bars.o[j])), high_E=repr(float(bars.h[j])), low_E=repr(float(bars.l[j])),
                       close_E=repr(float(bars.c[j])), vol_E=repr(float(bars.v[j])))
        Di = int(np.searchsorted(cidx, night))
        if Di >= len(cidx) or int(cidx[Di]) != night:
            row["note"] = "no daily bar on the night before E"
            no_level.append((e, t, row["note"])); out.append(row); continue
        lo = int(np.searchsorted(cidx, night - bl.HISTORY_SESSIONS + 1))                 # the job's `start` = cal[n - 200]
        sb, sc = bars.slice(lo, Di + 1), np.asarray(cidx[lo:Di + 1], dtype=np.int64)
        raw_close = float(bars.c[Di]) * float(S.raw_factor[int(D.start[k]) + Di])        # the $ floor reads the RAW close
        try:
            g = bv.v1_gates(sb, len(sb) - 1, rs_best=None, raw_close=raw_close, cidx=sc)
        except Exception as ex:  # noqa: BLE001 - the live list job counts a gate error and lists nothing for the name
            n_gate_err += 1
            row["note"] = f"live gate function raised {type(ex).__name__}: {str(ex)[:80]}"
            no_level.append((e, t, row["note"])); out.append(row); continue
        hist = bool(g["gates"]["history"]["pass"])
        nr = bve.narrow_of({"narrow": g.get("narrow")})
        row.update(history_ok=int(hist), gates_failed=",".join(x for x in g["failed"] if x != "rs"),
                   narrow_gate=int(bool(nr["ok"])), narrow_ratio="" if nr["ratio"] is None else f"{nr['ratio']:.4f}",
                   level_source=g.get("level_source") or "")
        if g["level"] is None:
            row["note"] = "the live gate function yields no level (history gate: fewer than the needed consecutive bars)"
            no_level.append((e, t, row["note"])); out.append(row); continue
        row.update(level=repr(float(g["level"])), adr20="" if g["adr20"] is None else repr(float(g["adr20"])),
                   vol_bar=repr(float(g["vol_bar"])))
        if on_list:
            lr = listed.get((e, t))
            same = lr is not None and (lr["level"], lr["adr20"], lr["vol_bar"]) == (row["level"], row["adr20"], row["vol_bar"])
            row["equals_list"] = int(bool(same))
            n_eq += bool(same)
            if not same:
                row["note"] = "ON THE LIST but the gate call differs from list_all: " + (
                    "no list row" if lr is None else f"list {lr['level']} / {lr['adr20']} / {lr['vol_bar']}")
        out.append(row)
    with open(OUT, "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(COLS)
        for row in out:
            w.writerow([row[c] for c in COLS])
    n_on = sum(r["on_list"] for r in out)
    off = [r for r in out if not r["on_list"]]
    print(f"rows {len(out)}; on the list {n_on}, of which level / adr20 / vol_bar equal list_all.tsv.gz exactly: {n_eq}; "
          f"not on the list {len(off)}, with a level {sum(1 for r in off if r['level'])}; gate errors {n_gate_err}")
    print(f"narrow reading, file vs gate call: {sum(1 for r in out if r['narrow_gate'] != '' and r['narrow_file'] == r['narrow_gate'])} agree of "
          f"{sum(1 for r in out if r['narrow_gate'] != '')}")
    print(f"NO LEVEL ({len(no_level)}):")
    for e, t, why in no_level:
        print(f"  {e} {t}: {why}")
    bad = [r for r in out if r["on_list"] and r["equals_list"] != 1]
    for r in bad:
        print(f"  MISMATCH {r['E']} {r['ticker']}: {r['note']}")
    print("wrote", OUT)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
