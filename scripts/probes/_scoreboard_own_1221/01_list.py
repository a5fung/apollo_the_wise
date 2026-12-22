"""OWN-BUYS frame, step 1, OUTCOME-FREE: the live list for every night 2017-03-01 .. 2021-12-30 (E = the next session), ONE row per listed name with the
live buy level, narrow reading, rank, ADR20, and E's daily bar facts needed to know whether the level could have been touched. No fill, stop or R.
Usage: 01_list.py <part> <parts>. Never opens apollo_data/cb702/ (era_a_wide refuses it)."""
import bisect, csv, os, sys, time
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_scoreboard_wide_1221"))
import era_a_wide as X
S1, A, AR, cb = X.S1, X.A, X.AR, X.cb; part, parts = int(sys.argv[1]), int(sys.argv[2]); t0 = time.time()
from agents.market_intelligence.broker.breakout_v1_entry import narrow_of
from agents.market_intelligence.setup_versions import BREAKOUT_V1, current_setup_version
assert current_setup_version(BREAKOUT_V1) == S1.SETUP_VERSION
PAR = X._load(S1.PARITY_PATH, "_717_parity_driver"); st, _ = PAR.P.setup(); facts, rows_at = PAR.P.G["facts"], PAR.P.G["rows_at"]; cal = st.D.cal
sic2 = {}
for line in open(S1.SIC):
    f = line.rstrip("\n").split("|"); s = cb.sic2(f[3]) if len(f) > 3 else None
    if s is not None: sic2[f[0]] = s
done, _ = A.load_done(A.FILES["done_A"]); guard = AR.load_breaks(A.FILES["guard_A"]); cal_ord = [d.toordinal() for d in cal]
frame = {}
for r in X.tsv(X.HERE + "/capture_wide.tsv"): frame.setdefault(r["E"], set()).add(r["ticker"])
Es = [i for i, d in enumerate(cal) if date(2017, 3, 2) <= d <= date(2021, 12, 31)][part::parts]
C = "E D ticker list_rank listed_n sessions narrow narrow_ratio grade pick_score level adr20 vol_bar open_E high_E low_E close_E vol_E identity_break minutes_have in_tl_frame gate_keys".split()
out = csv.writer(open(f"part_{part}.tsv", "w", newline=""), delimiter="\t", lineterminator="\n")
if part == 0: out.writerow(C)
for ci in Es:
    E = cal[ci].isoformat(); rows, *_ = PAR.live_night(st, facts, rows_at, sic2, ci - 1); lo = cal_ord[max(0, ci - A.BREAK_PRE)]
    for r in rows:
        t = r["ticker"]; n = narrow_of({"narrow": r["gates"].get("narrow")}); bars, cidx = AR.bars_for(st.D, st.D.tid[t]); j = bisect.bisect_left(cidx, ci)
        b = [f"{x:.6g}" for x in (bars.o[j], bars.h[j], bars.l[j], bars.c[j], bars.v[j])] if j < len(cidx) and cidx[j] == ci else [""] * 5
        adr = r.get("adr20"); adr = adr if adr is not None else ((r["gates"].get("adr") or {}).get("value") or {}).get("adr20")
        out.writerow([E, cal[ci - 1].isoformat(), t, r["list_rank"], len(rows), ci, int(bool(n["ok"])), "" if n["ratio"] is None else f"{n['ratio']:.4f}", r.get("grade") or "",
                      "" if r.get("pick_score") is None else f"{r['pick_score']:.6f}", repr(float(r["level"])), "" if adr is None else repr(float(adr)), "" if r.get("vol_bar") is None else repr(float(r["vol_bar"])), *b,
                      int(bool(A.break_in(guard.get(t), lo, cal_ord[ci]))), done.get((E, t), ""), int(t in frame.get(E, ())), "" if ci != Es[0] else ",".join(sorted(r))])
print("part", part, "nights", len(Es), f"{time.time() - t0:.0f}s")
