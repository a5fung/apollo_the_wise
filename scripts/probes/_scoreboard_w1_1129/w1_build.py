"""W1 build (2017-20 only, outcome-free): on each DATED buy day E of Qullamaggie's, the other names our list had
breaking out (narrow + the day's high above our level), and every stream moment where he names one of them
(stream uploaded E-1..E+3). Writes w1_mentions.jsonl (one item per (E, ticker) with his caption text) + w1_days.tsv."""
import os, re, sys, json, glob, csv
from datetime import date, timedelta
import pandas as pd
R = os.getcwd(); HERE = os.path.join(R, "scripts/probes/_scoreboard_w1_1129")
QS = os.path.expanduser("~/apollo_data/cb702/qm_streams")
cap = pd.read_parquet(os.path.join(R, "scripts/probes/_scoreboard_s2_1129/fit_nights_capture.parquet"))
assert (cap.E <= "2020-12-31").all()
buys = [r for r in csv.DictReader(open(os.path.join(R, "tests/fixtures/qm_breakout_scorecard/buys.tsv")), delimiter="\t")]
dcol = [k for k in buys[0] if k.lower() in ("e", "date", "buy_date", "lo")][0]
allb = buys + [r for r in csv.DictReader(open(os.path.join(R, "tests/fixtures/qm_breakout_scorecard/buys_undated_widened.tsv")), delimiter="\t")]
his = {}
for r in buys:
    if r[dcol] <= "2020-12-31": his.setdefault(r[dcol], set()).add(r["ticker"])
def his_near(t, e, k=10):   # any of his 757 buys of t within k days (dated E or a widened window)
    d = date.fromisoformat(e)
    for r in allb:
        if r["ticker"] != t: continue
        lo = r.get(dcol) or r.get("lo"); hi = r.get("hi") or lo
        if date.fromisoformat(lo) - timedelta(k) <= d <= date.fromisoformat(hi) + timedelta(k): return True
    return False
E_days = sorted(e for e in his if e in set(cap.E))
br = cap[cap.fired & cap.narrow & cap.E.isin(E_days)]
m = pd.read_csv(os.path.join(QS, "stream_moments.tsv"), sep="\t", dtype=str,
                usecols=["video", "upload_date", "t", "t_end", "ticker", "tier"])
def vtt(vid):
    p = glob.glob(os.path.join(QS, "subs", vid + "*.vtt"))
    if not p: return []
    out, cur, prev = [], 0.0, None
    for ln in open(p[0], encoding="utf-8", errors="ignore"):
        ln = ln.strip()
        mt = re.match(r"(\d+):(\d+):(\d+)\.(\d+) -->", ln)
        if mt: cur = int(mt[1]) * 3600 + int(mt[2]) * 60 + int(mt[3]); continue
        if not ln or ln.startswith(("WEBVTT", "Kind:", "Language:")): continue
        txt = re.sub(r"<[^>]*>", "", ln).replace("&nbsp;", " ")
        if txt != prev: out.append((cur, txt)); prev = txt
    return out
VC = {}
items, days = [], []
for e in E_days:
    d = date.fromisoformat(e); win = {(d + timedelta(k)).isoformat() for k in (-1, 0, 1, 2, 3)}
    names = br[br.E == e]
    others = names[~names.ticker.isin(his[e])]
    mm = m[m.upload_date.isin(win) & m.ticker.isin(set(others.ticker))]
    days.append({"E": e, "his_buys": ",".join(sorted(his[e])), "narrow_breakouts": len(names), "others": len(others),
                 "others_mentioned": mm.ticker.nunique(), "streams": m[m.upload_date.isin(win)].video.nunique()})
    for t, g in mm.groupby("ticker"):
        if his_near(t, e): continue            # he bought it near this date: not a pass
        row = others[others.ticker == t].iloc[0]
        texts = []
        for _, x in g.drop_duplicates(["video", "t"]).head(4).iterrows():
            if x.video not in VC: VC[x.video] = vtt(x.video)
            t0, t1 = float(x.t) - 40, float(x.t_end) + 50
            texts.append({"video": x.video, "upload_date": x.upload_date, "at_s": round(float(x.t)),
                          "text": " ".join(s for c, s in VC[x.video] if t0 <= c <= t1)})
        items.append({"id": f"{e}:{t}", "E": e, "ticker": t, "his_buys_that_day": sorted(his[e]),
                      "our_rank": int(row.rank_pm), "narrow_ratio": None if pd.isna(row.narrow_ratio) else round(float(row.narrow_ratio), 2),
                      "excerpts": texts})
json.dump  # noqa
with open(os.path.join(HERE, "w1_mentions.jsonl"), "w") as f:
    for it in items: f.write(json.dumps(it) + "\n")
pd.DataFrame(days).to_csv(os.path.join(HERE, "w1_days.tsv"), sep="\t", index=False)
dd = pd.DataFrame(days)
print(f"dated buy days {len(E_days)}; his buys on them {sum(len(his[e]) for e in E_days)}; narrow breakouts {dd.narrow_breakouts.sum()} "
      f"(median {dd.narrow_breakouts.median():.0f} a day); others he names on stream {len(items)} on {sum(dd.others_mentioned>0)} days")
