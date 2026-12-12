"""#727 family-basis measurement (12-12): close_z on three bases per market-day, from the weekly minute archive
(prod logs/cot_minutes) + Yahoo daily bars pulled now (finished days = settlements).
  live   = (5 pm last trade on d - settlement d-1) / atr   <- what the 17:15 run computes
  pm5    = (5 pm last trade d - 5 pm last trade d-1) / atr
  settle = (settlement d - settlement d-1) / atr
'5 pm last trade' = last minute bar starting before 17:00 ET on d. A day where |5pm_d - settle_d| > 1 atr is flagged
as a contract mix (roll lag) and counted separately."""
import sys, glob, gzip, json, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, "../../..")
import pandas as pd
import agents.market_intelligence.cot_family as cf
m = pd.concat(pd.read_csv(f) for f in sorted(glob.glob("min/*.csv.gz")))
m["ts"] = pd.to_datetime(m.ts_et, utc=True).dt.tz_convert("America/New_York")
m = m[m.ts.dt.hour < 17].drop_duplicates(["market", "ts"])
m["d"] = m.ts.dt.date
pm = m.sort_values("ts").groupby(["market", "d"]).c.last()
rows = []
for mk, v in cf.MARKETS.items():
    try:
        daily = cf.fetch_daily_bars(v[3])
    except Exception as e:
        print("fail", mk, e); continue
    dd = {b[0]: b for b in daily}
    days = sorted(d for (k, d) in pm.index if k == mk)
    for i in range(1, len(days)):
        d, p = days[i], days[i - 1]
        if d.weekday() >= 5 or d not in dd: continue
        f = cf.features_at(daily, d)
        if not f or f["prev_close"] is None: continue
        prev_daily = [b for b in daily if b[0] < d][-1]
        if prev_daily[0] != p: continue          # archive gap: skip
        atr, s_d, s_p = f["atr"], f["close"], f["prev_close"]
        a, b = pm[(mk, d)], pm[(mk, p)]
        rows.append(dict(market=mk, day=str(d), live=(a - s_p) / atr, pm5=(a - b) / atr, settle=(s_d - s_p) / atr,
                         mix=abs(a - s_d) / atr > 1 or abs(b - s_p) / atr > 1))
df = pd.DataFrame(rows); df.to_csv("basis_rows.csv", index=False)
sg = lambda x: (x > 0).astype(int) - (x < 0).astype(int)
clean = df[~df.mix]
out = {"market_days": len(df), "markets": df.market.nunique(), "days": f"{df.day.min()}..{df.day.max()}",
       "contract_mix_days": int(df.mix.sum()), "contract_mix_markets": sorted(df[df.mix].market.unique().tolist())}
for name, d in (("clean", clean), ("all", df)):
    out[name] = {"n": len(d),
                 "sign_differs_live_vs_pm5": int((sg(d.live) != sg(d.pm5)).sum()),
                 "sign_differs_live_vs_settle": int((sg(d.live) != sg(d.settle)).sum()),
                 "median_abs_live_minus_pm5": round(float((d.live - d.pm5).abs().median()), 3),
                 "p90_abs_live_minus_pm5": round(float((d.live - d.pm5).abs().quantile(.9)), 3)}
byg = clean.assign(flip=sg(clean.live) != sg(clean.pm5)).groupby(clean.market.map(lambda k: cf.MARKETS[k][4])).flip.agg(["sum", "count"])
out["flips_by_group_clean"] = {k: f"{int(r['sum'])}/{int(r['count'])}" for k, r in byg.iterrows()}
json.dump(out, open("results.json", "w"), indent=1); print(json.dumps(out, indent=1))
