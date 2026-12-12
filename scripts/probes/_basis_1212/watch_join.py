"""Join stored judged news-watch rows (watch.out) to the basis rows: would the verdict's against/not flip on 5 pm-to-5 pm?"""
import sys, io, json
sys.path.insert(0, "../../..")
import pandas as pd
import agents.market_intelligence.cot_family as cf
w = pd.read_csv(io.StringIO("\n".join(l for l in open("watch.out").read().splitlines() if "|" in l)), sep="|")
b = pd.read_csv("basis_rows.csv")
j = w.merge(b, left_on=["event_date", "market"], right_on=["day", "market"], how="left")
def against(z, d): return None if pd.isna(z) else (z < 0 if cf.crowd_sign(d) == 1 else z > 0)
j["stored_against"] = [against(z, d) for z, d in zip(j.close_z, j.direction)]
j["pm5_against"] = [against(z, d) for z, d in zip(j.pm5, j.direction)]
j["settle_against"] = [against(z, d) for z, d in zip(j.settle, j.direction)]
m = j[j.pm5.notna()]
fl = m[m.stored_against != m.pm5_against]
out = {"stored_rows": len(w), "matched_to_minutes": len(m), "stored_vs_recomputed_live_median_absdiff": round(float((m.close_z - m.live).abs().median()), 3),
       "against_flips_on_5pm_basis": len(fl), "against_flips_on_settle_basis": int((m.stored_against != m.settle_against).sum()),
       "flipped_rows": fl[["event_date", "market", "direction", "close_z", "pm5", "settle", "verdict", "mix"]].round(3).to_dict("records")}
json.dump(out, open("watch_join.json", "w"), indent=1, default=str); print(json.dumps(out, indent=1, default=str))
