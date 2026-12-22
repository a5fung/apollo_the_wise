"""Wide-frame capture, OUTCOME-FREE (same fields as _scoreboard_tail_1221/02_capture.py). Usage: 01_capture.py <part> <parts>"""
import bisect, csv, gzip, collections, sys, time
from datetime import date
import era_a_wide as X
S1, A, cb = X.S1, X.A, X.cb; part, parts = int(sys.argv[1]), int(sys.argv[2]); t0 = time.time()
from agents.market_intelligence.broker.breakout_v1_entry import narrow_of
from agents.market_intelligence.setup_versions import BREAKOUT_V1, current_setup_version
assert current_setup_version(BREAKOUT_V1) == S1.SETUP_VERSION
import pandas as pd
c = pd.read_csv(A.FILES["cand_A"], sep="\t", dtype=str, keep_default_na=False, usecols=["ticker", "D", "E", "adv20_vol_D", "gap_open_pct"]).drop_duplicates(["ticker", "E"])
days = set(sorted(c.E.unique())[part::parts]); c = c[c.E.isin(days)]
adv = {(r.ticker, r.E): float(r.adv20_vol_D or 0) for r in c.itertuples()}; Dof = {}
for r in c.itertuples(): assert Dof.setdefault(r.E, r.D) == r.D
S = X.load(days_in=days); by = collections.defaultdict(list)
for e in S["evs"]: by[e.E].append(e)
PAR = X._load(S1.PARITY_PATH, "_717_parity_driver"); st, _ = PAR.P.setup(); facts, rows_at = PAR.P.G["facts"], PAR.P.G["rows_at"]; cal = st.D.cal
sic2 = {}
for line in open(S1.SIC):
    f = line.rstrip("\n").split("|"); s = cb.sic2(f[3]) if len(f) > 3 else None
    if s is not None: sic2[f[0]] = s
out = csv.writer(open(f"part_{part}.tsv", "w", newline=""), delimiter="\t", lineterminator="\n")
if part == 0: out.writerow("E ticker his year keep on_list narrow list_rank elig_rank listed_n sessions first5_sh adv20 pace5".split())
for n, (E, evs) in enumerate(sorted(by.items()), 1):
    ci = bisect.bisect_left(cal, date.fromisoformat(E)) - 1
    assert cal[ci].isoformat() == Dof[E], (E, Dof[E])
    rows, *_ = PAR.live_night(st, facts, rows_at, sic2, ci)
    on = {r["ticker"]: r for r in rows}; nar = {r["ticker"]: narrow_of({"narrow": r["gates"].get("narrow")})["ok"] for r in rows}
    want = {e.ticker for e in evs}; keep = {e.ticker for e in evs if e.keep}
    er = {t: i for i, t in enumerate([r["ticker"] for r in rows if r["ticker"] in keep and nar[r["ticker"]]], 1)}
    f5 = collections.Counter(); p = S["files"]["A"].get(E)
    if p:
        with gzip.open(p, "rt") as fh:
            for line in fh:
                if line.split("|", 1)[0] in want:
                    q = line.rstrip("\n").split("|")
                    if 0 <= int(q[1]) < 5: f5[q[0]] += float(q[6])
    for e in evs:
        a = adv[(e.ticker, E)]; r = on.get(e.ticker)
        out.writerow([E, e.ticker, int(e.his), e.year, int(e.keep), int(r is not None), int(bool(r and nar[e.ticker])), r["list_rank"] if r else "", er.get(e.ticker, ""),
                      len(rows), ci + 1, f5[e.ticker], a, f"{f5[e.ticker] / a:.6g}" if a > 0 else ""])
print("part", part, "days", len(by), f"{time.time() - t0:.0f}s")
