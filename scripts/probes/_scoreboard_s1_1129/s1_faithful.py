#!/usr/bin/env python3
"""Scoreboard S1 — is the historical list the LIVE list? (OUTCOME-FREE: bars <= the watch night only.)

The picks stage builds each night's list with the live gate / order / narrow code, but the night's RS POOL comes from
`v1_replay.night_members`, a vectorised mirror of the live `breakout_v1_list.scan_members`. This check runs the REAL
`scan_members` on the same nights, on the bars shaped the way the nightly job shapes them (each name's last 200
sessions), and compares the two pools name by name. The mirror differs from the live function by design in two
places, both forced by replaying history: the $2 price floor reads the RAW close of that night (the live job's close
IS that night's raw close; the store's closes are adjusted for later splits), and a reused ticker symbol is dropped
(`identity_break`, the store's guard; live has the unapplied-split drop instead, which has no historical input).

    python3 scripts/probes/_scoreboard_s1_1129/s1_faithful.py > scripts/probes/_scoreboard_s1_1129/s1_faithful.txt
"""
import importlib.util, os, sys
from collections import Counter

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, REPO)
spec = importlib.util.spec_from_file_location("_717_parity_driver", os.path.join(REPO, "scripts/probes/_717_pick_live_1114/01_parity.py"))
PAR = importlib.util.module_from_spec(spec); spec.loader.exec_module(PAR)
from agents.market_intelligence import breakout_v1_list as bl   # noqa: E402

P, RS, runner = PAR.P, PAR.R, PAR.runner
NIGHTS = ("2017-02-07", "2019-06-03", "2020-06-01", "2020-11-23", "2021-02-08")   # one per stretch of his calls; fixed before the run


def main():
    S, _ = P.setup()
    D = S.D
    facts, rows_at = P.G["facts"], P.G["rows_at"]
    types = {t: (S.types.get(t), S.etv_names.get(t)) for t in D.tickers}
    print("# S1 faithfulness — the live `scan_members` vs the replay's `night_members`, same night, same bars")
    tot = Counter()
    for iso in NIGHTS:
        ci = [d.isoformat() for d in D.cal].index(iso)
        mirror, _c = RS.night_members(S, facts, ci, rows_at)
        series = {}
        for k, _i in rows_at.get(ci, []):
            bars, cidx = runner.bars_for(D, k)
            hi = int(np.searchsorted(cidx, ci)) + 1
            lo = int(np.searchsorted(cidx, ci - bl.HISTORY_SESSIONS + 1))
            series[D.tickers[k]] = (bars.slice(lo, hi), np.asarray(cidx[lo:hi], dtype=np.int64))
        live = bl.scan_members(series, today_ci=ci, types=types, unapplied=set())["members"]
        lm, mm = {m["ticker"]: m for m in live}, {m["ticker"]: m for m in mirror}
        only_live, only_mirror = sorted(set(lm) - set(mm)), sorted(set(mm) - set(lm))
        why = Counter()
        for t in only_live:
            k = D.tid[t]; f = facts[k]; li = int(np.searchsorted(f["cidx"], ci))
            why["live only: reused ticker symbol (identity break)" if f["brk"][li] else
                "live only: raw close under $2 that night (adjusted close above it)" if f["raw"][li] < RS.bv.MIN_PRICE else "live only: OTHER"] += 1
        for t in only_mirror:
            k = D.tid[t]; f = facts[k]; li = int(np.searchsorted(f["cidx"], ci))
            c_adj = float(D.c[f["a"] + li])
            why["mirror only: adjusted close under $2 (raw close above it)" if c_adj < RS.bv.MIN_PRICE else "mirror only: OTHER"] += 1
        both = sorted(set(lm) & set(mm))
        diff = sum(1 for t in both if any((lm[t][x] is None) != (mm[t][x] is None) or (lm[t][x] is not None and abs(lm[t][x] - mm[t][x]) > 1e-12)
                                          for x in ("r21", "r63", "r126")) or lm[t]["listable"] != mm[t]["listable"] or lm[t]["history"] != mm[t]["history"])
        print(f"  {iso}: live pool {len(lm):,} | mirror pool {len(mm):,} | in both {len(both):,}, of them with a different return / "
              f"listable / history value {diff} | only live {len(only_live)} | only mirror {len(only_mirror)} | {dict(why)}")
        tot.update(why); tot["both"] += len(both); tot["value_diff"] += diff
    print(f"RESULT over {len(NIGHTS)} nights: names in both pools {tot['both']:,}, value differences {tot['value_diff']}; "
          f"membership differences by cause: { {k: v for k, v in tot.items() if k not in ('both', 'value_diff')} }")


if __name__ == "__main__":
    main()
