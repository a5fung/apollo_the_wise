"""W3 score on the 2017-20 labels (prereg docs/analysis/scoreboard_w3_late_and_wide_prereg_2026-11-29.md)."""
import os, sys, json, csv, bisect
import numpy as np
sys.path.insert(0, os.getcwd()); sys.path.insert(0, "scripts/probes/_scoreboard_s2_1129")
import s2_core as C
W1 = "scripts/probes/_scoreboard_w1_1129"; OUT = open("scripts/probes/_scoreboard_w3_1129/w3_score.txt", "w")
def w(s=""): print(s); OUT.write(s + "\n")
ctx = C.ctx_a(); D = ctx.S.D; R = ctx.PAR.runner; cal = ctx.cal_iso
def bars(t, ci):
    if t not in D.tid: return None
    b, cidx = R.bars_for(D, D.tid[t]); j = np.where(np.asarray(cidx) == ci)[0]
    if not len(j): return None
    i = int(j[0]) + 1
    return {k: np.asarray(getattr(b, k), float)[:i] for k in "hlc"}
def adr20(b): return float(((b["h"] - b["l"]) / b["c"])[-20:].mean())
def late(b, k, m):
    c = b["c"]; up = int((np.diff(c[-k - 1:]) > 0).sum())
    return up >= k - 1 and (c[-1] / c[-k - 1] - 1) >= m * adr20(b)
def wide(b, j, r):
    rg = b["h"] - b["l"]; return rg[-j:].mean() >= r * np.median(rg[-j - 10:-j])
T = json.load(open(f"{W1}/w2_traits.json")); Bl = {x["rid"]: x for x in T["blind"]}
def agreed(x, keys): return x["usable"] and bool(set(x["traits"]) & set(Bl.get(x["rid"], {}).get("traits", [])) & set(keys))
night = lambda day: bisect.bisect_right(cal, day) - 1
def load(xs): return [b for b in (bars(x["rid"].split(":")[1], night(x["rid"].split(":")[0])) for x in xs) if b is not None]
L = load([x for x in T["main"] if agreed(x, ["WRONG_TIMING_ENTRY_WAS_EARLIER", "EXTENDED_FROM_BASE", "STRAIGHT_UP_NO_BASE"])])
Wd = load([x for x in T["main"] if agreed(x, ["NOT_TIGHT"])])
liked = [b for b in (bars(r["ticker"], night(r["stream_date"])) for r in json.load(open(f"{W1}/w1_remarks.json"))
                     if r["cls"] == "LIKED_NO_BUY" and r["stream_date"] <= "2020-12-31") if b is not None]
buys = []
for x in csv.DictReader(open("tests/fixtures/qm_breakout_scorecard/buys.tsv"), delimiter="\t"):
    e = x.get("E") or x.get("date") or x.get("lo")
    if e <= "2020-12-31" and e in cal:
        b = bars(x["ticker"], cal.index(e) - 1)
        if b is not None: buys.append(b)
w(f"# W3 score 2017-20 | late rejections {len(L)} | wide-end rejections {len(Wd)} | his buys {len(buys)} | liked {len(liked)}")
def grid(name, fn, P1, P2, rej):
    res = {}
    w(f"\n## {name}: rejects / keeps his buys / keeps liked  (bar >=50% / >=90% / >=80%)")
    for a in P1:
        for bb in P2:
            r = np.mean([fn(x, a, bb) for x in rej]); kb = 1 - np.mean([fn(x, a, bb) for x in buys]); kl = 1 - np.mean([fn(x, a, bb) for x in liked])
            ok = r >= .5 and kb >= .9 and kl >= .8; res[(a, bb)] = (ok, r)
            w(f"  {a},{bb}: {r:.0%} / {kb:.0%} / {kl:.0%} {'PASS' if ok else ''}")
    pas = [k for k, v in res.items() if v[0]]
    def nb(k): i, j = P1.index(k[0]), P2.index(k[1]); return [(P1[a], P2[b]) for a, b in ((i-1, j), (i+1, j), (i, j-1), (i, j+1)) if 0 <= a < len(P1) and 0 <= b < len(P2)]
    plat = [k for k in pas if any(res[n][0] for n in nb(k))]
    ch = max(plat, key=lambda k: res[k][1]) if plat else None
    w(f"  -> passing cells {len(pas)}, on a plateau {len(plat)}; CHOSEN {ch}" if ch else f"  -> STOPPED: passing {len(pas)}, none on a plateau")
grid("LATE(k, m)", late, [3, 4, 5], [2, 3, 4], L)
grid("WIDE END(j, r)", wide, [1, 2, 3], [1.3, 1.6, 2.0], Wd)
# --- diagnostic after the stop (no new cell is chosen from this) ---
def desc(b):
    c = b["c"]; a = adr20(b); ema = c[-1]
    e10 = c[0]
    for x in c[1:]: e10 = 2/11 * x + 9/11 * e10
    return (int((np.diff(c[-6:]) > 0).sum()), (c[-1] / c[-6] - 1) / a, (c[-1] / e10 - 1) / a, (c[-1] / c[-11:-1].max() - 1) / a)
w("\n## after the stop, diagnostic medians: up days of last 5 | 5-day gain in daily ranges | close over EMA10 in daily ranges | close over prior 10-day high in daily ranges")
for name, S in (("late rejections", L), ("wide-end rejections", Wd), ("his buys", buys), ("liked", liked)):
    d = np.array([desc(b) for b in S]); w(f"  {name:20s} " + " | ".join(f"{np.median(d[:, i]):.2f}" for i in range(4)))
