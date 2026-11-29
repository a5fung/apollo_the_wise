"""W2 (2017-20, outcome-free): the live gates + the unenforced SHAPE gates + the narrow reading for every W1 remark
(chart as of the last session <= the stream date) and every dated 2017-20 buy of Qullamaggie's (the night before E)."""
import os, sys, json, csv, bisect
import numpy as np
sys.path.insert(0, os.getcwd()); sys.path.insert(0, "scripts/probes/_scoreboard_s2_1129")
import s2_core as C
from agents.market_intelligence import breakout_v1 as bv
HERE = "scripts/probes/_scoreboard_w1_1129"
ctx = C.ctx_a(); D = ctx.S.D; R = ctx.PAR.runner
cal = ctx.cal_iso
def feats(t, ci):
    if t not in D.tid: return {"err": "no ticker"}
    k = D.tid[t]; bars, cidx = R.bars_for(D, k)
    j = np.where(np.asarray(cidx) == ci)[0]
    if not len(j): return {"err": "no bar that night"}
    Di = int(j[0])
    g = bv.v1_gates(bars, Di, rs_best=None, cidx=cidx)
    out = {"night": cal[ci], "failed_ex_rs": [x for x in g.get("failed", []) if x != "rs"], "adr20": g.get("adr20"),
           "narrow": (g.get("narrow") or {}).get("pass"), "narrow_ratio": ((g.get("narrow") or {}).get("value") or {}).get("ratio")}
    c = np.asarray(bars.c, float); v = np.asarray(bars.v, float)
    out["dollar_vol20"] = float(np.median((c * v)[max(0, Di - 19):Di + 1]))
    if g.get("pole_idx") is not None and g.get("adr20"):
        sg = bv.shape_gates(bars, Di, P=int(g["pole_idx"]), adr20=g["adr20"])
        out["shape"] = {kk: bool(vv["pass"]) for kk, vv in sg.items() if isinstance(vv, dict) and "pass" in vv}
        out["shape_val"] = {kk: vv.get("value") for kk, vv in sg.items() if isinstance(vv, dict)}
    return out
def night_le(day):   # last session <= day
    return bisect.bisect_right(cal, day) - 1
rows = []
for r in json.load(open(f"{HERE}/w1_remarks.json")):
    if r["stream_date"] > "2020-12-31": continue
    rows.append({"kind": "remark", "cls": r["cls"], "ticker": r["ticker"], "rid": f'{r["stream_date"]}:{r["ticker"]}:{r["video"]}',
                 **feats(r["ticker"], night_le(r["stream_date"]))})
for b in csv.DictReader(open("tests/fixtures/qm_breakout_scorecard/buys.tsv"), delimiter="\t"):
    e = b.get("E") or b.get("date") or b.get("lo")
    if e > "2020-12-31" or e not in cal: continue
    rows.append({"kind": "his_buy", "cls": "HIS_BUY", "ticker": b["ticker"], "rid": f'{e}:{b["ticker"]}', **feats(b["ticker"], cal.index(e) - 1)})
json.dump(rows, open(f"{HERE}/w2_features.json", "w"), default=str)
print(len(rows), sum(1 for r in rows if "err" in r), "errors")
