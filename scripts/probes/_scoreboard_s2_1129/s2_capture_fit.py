#!/usr/bin/env python3
"""S2 — capture OUR live list on every night of his FIT-YEAR buys (2017-2020 only; era A). Outcome-free of 2021+:
asserts no captured night has E after 2020-12-31. Writes the capture outside git + the S1 bridge to s2_bridge.txt.
    python3 scripts/probes/_scoreboard_s2_1129/s2_capture_fit.py
"""
import csv, os, sys, time
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s2_core as C

CAP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fit_nights_capture.parquet")

def main():
    t0 = time.time()
    say = C.A.Say()
    ver = C.assert_live_version()
    buys = C.load_buys()
    say(f"# S2 fit capture — live version {ver}; buys {len(buys)} (dropped at read for >= 2025: {C.load_buys.dropped})")
    fit = [b for b in buys if b["part"] == "fit"]
    ctx = C.ctx_a()
    need = C.nights_needed(fit, ctx.cal_iso, "A")
    assert len(need) == len(fit), (len(need), len(fit))
    cis = sorted({c for v in need.values() for c in v})
    assert all(ctx.cal_iso[c + 1] <= "2020-12-31" for c in cis)
    # the bridge nights: S1's own 2017-20 call days (already published, outcome-free)
    s1 = [r for r in csv.DictReader(open(os.path.join(os.path.dirname(C.S1_PATH), "his_calls_on_our_list.tsv")), delimiter="\t") if r["E"] <= "2020-12-31"]
    bridge_cis = sorted({ctx.cal_iso.index(r["E"]) - 1 for r in s1})
    say(f"- fit buys {len(fit)}; their nights {len(cis)}; S1 bridge nights (2017-20) {len(bridge_cis)}, {len(set(bridge_cis) - set(cis))} of them extra")
    df = C.build_nights(ctx, sorted(set(cis) | set(bridge_cis)), workers=6)
    assert (df.E <= "2020-12-31").all()
    df["buy_night"] = df.ci.isin(cis)
    df.to_parquet(CAP, index=False)
    say(f"- capture: {len(df):,} list rows on {df.ci.nunique()} nights -> {CAP} ({time.time() - t0:.0f}s)")
    # bridge: list membership, narrow, list rank and list size must equal S1's published file on every 2017-20 call
    by = {(r.E, r.ticker): r for r in df.itertuples()}
    n_by = df.groupby("E").size().to_dict()
    bad = []
    for r in s1:
        g = by.get((r["E"], r["ticker"]))
        on = g is not None
        if on != (r["on_list"] == "True") or (on and (g.narrow != (r["narrow"] == "True") or int(g.list_rank) != int(r["list_rank"])
                                                  or int(g.listed_n) != int(r["listed_n"]))):
            bad.append((r["E"], r["ticker"]))
        if not on and int(n_by.get(r["E"], 0)) != int(r["listed_n"]):
            bad.append((r["E"], r["ticker"], "listed_n"))
    say(f"- BRIDGE to S1 (his_calls_on_our_list.tsv, calls with E <= 2020-12-31, n = {len(s1)}): on-list flag, narrow flag, "
        f"list rank and list size identical on {len(s1) - len(bad)} of {len(s1)}; mismatches {bad}")
    assert not bad
    say.write(os.path.join(C.HERE, "s2_bridge.txt"))

if __name__ == "__main__":
    main()
