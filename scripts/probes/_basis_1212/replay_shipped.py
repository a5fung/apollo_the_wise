"""Replay of the SHIPPED cf.close_feat (12-12 build) on the prod minute archive + Yahoo daily bars, for the 73 stored
judged news-watch rows: which verdicts flip against / not against? Must match watch_join.py's 5 rows. Also: how often
the 5 pm-to-5 pm read disagrees with settlement-to-settlement (the audit's pair), from basis_rows.csv."""
import sys, io, glob, json, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, "../../..")
import pandas as pd
import agents.market_intelligence.cot_family as cf
m = pd.concat(pd.read_csv(f) for f in sorted(glob.glob("min/*.csv.gz"))).drop_duplicates(["market", "ts_et"])
m["ts"] = pd.to_datetime(m.ts_et, utc=True).dt.tz_convert("America/New_York")
mins = {k: [(t.to_pydatetime(), c) for t, c in zip(g.ts, g.c)] for k, g in m.sort_values("ts").groupby("market")}
w = pd.read_csv(io.StringIO("\n".join(l for l in open("watch.out").read().splitlines() if "|" in l)), sep="|")
w = w[w.close_z.notna()]
daily = {}
rows = []
for r in w.itertuples():
    if r.market not in daily:
        daily[r.market] = cf.fetch_daily_bars(cf.ticker_of(r.market))
    d = pd.Timestamp(r.event_date).date()
    f = cf.close_feat(daily[r.market], mins.get(r.market, []), d, r.market)
    if f is None:
        continue
    sg = cf.crowd_sign(r.direction)
    ag = lambda z: z < 0 if sg == 1 else z > 0
    rows.append(dict(event_date=str(d), market=r.market, verdict=r.verdict,
                     stored_z=round(r.close_z, 3), shipped_z=round(f["z"], 3), source=f["close_source"],
                     flips=ag(r.close_z) != ag(f["z"])))
df = pd.DataFrame(rows)
b = pd.read_csv("basis_rows.csv")
sgn = lambda x: (x > 0).astype(int) - (x < 0).astype(int)
dis = b[sgn(b.pm5) != sgn(b.settle)]
out = {"rows_replayed": len(df), "minute_source": int((df.source == "5 pm minute").sum()),
       "flips": df[df.flips].to_dict("records"),
       "audit_pair_pm5_vs_settle": {"market_days": len(b), "disagree": len(dis), "disagree_pct": round(100 * len(dis) / len(b), 1),
                                    "of_which_contract_mix": int(dis.mix.sum()),
                                    "of_which_near_flat_|pm5|<0.2": int((dis.pm5.abs() < 0.2).sum()),
                                    "clean_and_not_flat": int((~dis.mix & (dis.pm5.abs() >= 0.2)).sum())}}
json.dump(out, open("replay_shipped.json", "w"), indent=1, default=str); print(json.dumps(out, indent=1, default=str))
