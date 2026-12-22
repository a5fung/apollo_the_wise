"""OUTCOME-FREE: of the names on OUR list (narrow) that traded above their own live level on day E, how many are rows of the wide frame?  40 random nights, 8 a year."""
import bisect, collections, random, sys, time
from datetime import date
import era_a_wide as X
S1, A, AR, cb = X.S1, X.A, X.AR, X.cb; t0 = time.time()
from agents.market_intelligence.broker.breakout_v1_entry import narrow_of
PAR = X._load(S1.PARITY_PATH, "_717_parity_driver"); st, _ = PAR.P.setup(); facts, rows_at = PAR.P.G["facts"], PAR.P.G["rows_at"]; cal = st.D.cal
sic2 = {}
for line in open(S1.SIC):
    f = line.rstrip("\n").split("|"); s = cb.sic2(f[3]) if len(f) > 3 else None
    if s is not None: sic2[f[0]] = s
frame = collections.defaultdict(set)
for r in X.tsv("capture_wide.tsv"): frame[r["E"]].add(r["ticker"])
rnd = random.Random(702); days = [d for y in "2017 2018 2019 2020 2021".split() for d in sorted(rnd.sample(sorted(e for e in frame if e[:4] == y), 8))]
C = collections.Counter(); Y = collections.defaultdict(collections.Counter)
for E in days:
    ci = bisect.bisect_left(cal, date.fromisoformat(E)); rows, *_ = PAR.live_night(st, facts, rows_at, sic2, ci - 1)
    for r in rows:
        if not narrow_of({"narrow": r["gates"].get("narrow")})["ok"]: continue
        bars, cidx = AR.bars_for(st.D, st.D.tid[r["ticker"]]); j = bisect.bisect_left(list(cidx), ci)
        c = Y[E[:4]]; c["listed"] += 1
        if j >= len(cidx) or cidx[j] != ci: c["no_bar"] += 1; continue
        inn = r["ticker"] in frame[E]; brk = bars.h[j] > float(r["level"]); vol = j >= 50 and bars.v[j] >= 1.2 * bars.v[j - 50:j].mean()
        c["breaks"] += brk; c["breaks_in_frame"] += brk and inn; c["breaks_vol"] += brk and vol; c["breaks_vol_in_frame"] += brk and vol and inn; c["in_frame"] += inn; c["in_frame_no_break"] += inn and not brk
for y, c in sorted(Y.items()): print(y, dict(c)); C.update(c)
print("ALL", dict(C)); print(f"share of live-level breaks that are in the frame: {C['breaks_in_frame'] / C['breaks']:.1%}; on 1.2x volume: {C['breaks_vol_in_frame'] / C['breaks_vol']:.1%}; frame rows that also broke the live level: {1 - C['in_frame_no_break'] / C['in_frame']:.1%}  ({time.time() - t0:.0f}s)")
