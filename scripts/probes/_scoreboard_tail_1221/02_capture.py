"""V1 capture, OUTCOME-FREE: for every candidate row on his 156 call days, is it on OUR list the night before (narrow, eligible, rank) and how fast
did it trade in the first five minutes. Opens minute rows 0..4 only (plus the full-day share count as a units check); no fill, stop, exit or R."""
import bisect, csv, gzip, collections, sys, time
from datetime import date
import era_a as X
S1, A, AR, cb = X.S1, X.A, X.AR, X.cb
t0 = time.time()
from agents.market_intelligence import breakout_v1_list as bl
from agents.market_intelligence.broker.breakout_v1_entry import narrow_of
from agents.market_intelligence.setup_versions import BREAKOUT_V1, current_setup_version
assert current_setup_version(BREAKOUT_V1) == S1.SETUP_VERSION, current_setup_version(BREAKOUT_V1)
S = X.load()
cols = ("ticker", "E", "adv20_vol_D", "vol_E")
extra = {}
import pandas as pd
for ch in pd.read_csv(A.FILES["cand_A"], sep="\t", dtype=str, keep_default_na=False, usecols=["ticker", "E", "split", "adv20_vol_D", "vol_E"], chunksize=200000):
    for r in ch.itertuples(index=False): extra.setdefault((r.ticker, r.E), (r.adv20_vol_D, r.vol_E))
by = collections.defaultdict(list)
for e in S["evs"]: by[e.E].append(e)
PAR = X._load(S1.PARITY_PATH, "_717_parity_driver")
st, _ = PAR.P.setup(); facts, rows_at = PAR.P.G["facts"], PAR.P.G["rows_at"]; cal = st.D.cal
sic2 = {}
for line in open(S1.SIC):
    f = line.rstrip("\n").split("|"); s = cb.sic2(f[3]) if len(f) > 3 else None
    if s is not None: sic2[f[0]] = s
out = csv.writer(open("capture.tsv", "w", newline=""), delimiter="\t", lineterminator="\n")
out.writerow("E ticker his year keep on_list narrow list_rank elig_rank listed_n first5_sh day_sh adv20 vol_E pace5".split())
nights = {r["E"]: r for r in X.tsv(X.S1DIR + "/picks_nights.tsv")}; bad = []
for n, (E, evs) in enumerate(sorted(by.items()), 1):
    ci = bisect.bisect_left(cal, date.fromisoformat(E)) - 1
    rows, *_ , summary = PAR.live_night(st, facts, rows_at, sic2, ci)
    on = {r["ticker"]: r for r in rows}; nar = {r["ticker"]: narrow_of({"narrow": r["gates"].get("narrow")})["ok"] for r in rows}
    want = {e.ticker for e in evs}; keep = {e.ticker for e in evs if e.keep}
    el = [r["ticker"] for r in rows if r["ticker"] in keep and nar[r["ticker"]]]; er = {t: i for i, t in enumerate(el, 1)}
    f5, day = collections.Counter(), collections.Counter()
    p = S["files"]["A"].get(E)
    if p:
        with gzip.open(p, "rt") as fh:
            for line in fh:
                t = line.split("|", 1)[0]
                if t in want:
                    q = line.rstrip("\n").split("|"); m = int(q[1]); v = float(q[6]); day[t] += v
                    if 0 <= m < 5: f5[t] += v
    if len(rows) != int(nights[E]["listed_n"]) or len(el) != int(nights[E]["eligible_n"]): bad.append((E, len(rows), nights[E]["listed_n"], len(el), nights[E]["eligible_n"]))
    for e in evs:
        a, v = extra[(e.ticker, E)]; r = on.get(e.ticker); a = float(a) if a else 0.0
        out.writerow([E, e.ticker, int(e.his), e.year, int(e.keep), int(r is not None), int(bool(r and nar[e.ticker])), r["list_rank"] if r else "", er.get(e.ticker, ""),
                      len(rows), f5[e.ticker], day[e.ticker], a, v, f"{f5[e.ticker] / a:.6g}" if a > 0 else ""])
    if n % 40 == 0: print(n, f"{time.time() - t0:.0f}s", flush=True)
print("nights whose list / eligible count differs from S1's published file:", len(bad), bad[:5], f"{time.time() - t0:.0f}s")
