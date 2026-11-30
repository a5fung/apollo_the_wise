"""W3 chart pages: Qullamaggie's NOT TIGHT and LATE rejections (both readers agree, 2017-20) beside his own buys of
nearby dates. Each chart ends on the day judged (rejection: the last session <= the stream date; his buy: the night
before he bought). Daily candles, EMA10 blue, EMA21 red, SMA50 green; dashed = our breakout level that night."""
import os, sys, json, csv, bisect
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import ScalarFormatter, NullFormatter
sys.path.insert(0, os.getcwd()); sys.path.insert(0, "scripts/probes/_scoreboard_s2_1129")
import s2_core as C
from agents.market_intelligence import breakout_v1 as bv
W1 = "scripts/probes/_scoreboard_w1_1129"; OUT = "scripts/probes/_scoreboard_w3_1129"
ctx = C.ctx_a(); D = ctx.S.D; R = ctx.PAR.runner; cal = ctx.cal_iso
T = json.load(open(f"{W1}/w2_traits.json")); B = {x["rid"]: x for x in T["blind"]}
def agreed(x, keys): return x["usable"] and bool(set(x["traits"]) & set(B.get(x["rid"], {}).get("traits", [])) & set(keys))
tight = [x for x in T["main"] if agreed(x, ["NOT_TIGHT"])]
late = [x for x in T["main"] if agreed(x, ["WRONG_TIMING_ENTRY_WAS_EARLIER", "EXTENDED_FROM_BASE", "STRAIGHT_UP_NO_BASE"]) and x not in tight]
buys = []
for b in csv.DictReader(open("tests/fixtures/qm_breakout_scorecard/buys.tsv"), delimiter="\t"):
    e = b.get("E") or b.get("date") or b.get("lo")
    if e <= "2020-12-31" and e in cal: buys.append((e, b["ticker"]))
buys.sort()
def series(t, ci):
    k = D.tid[t]; bars, cidx = R.bars_for(D, k); j = np.where(np.asarray(cidx) == ci)[0]
    if not len(j): return None
    Di = int(j[0]); g = bv.v1_gates(bars, Di, rs_best=None, cidx=cidx)
    s = slice(0, Di + 1)
    return {k2: np.asarray(getattr(bars, k2), float)[s] for k2 in ("o", "h", "l", "c", "v")} | {"level": g.get("level"), "date": cal[ci]}
def ema(x, n):
    a, o = 2 / (n + 1), np.empty(len(x)); o[0] = x[0]
    for i in range(1, len(x)): o[i] = a * x[i] + (1 - a) * o[i - 1]
    return o
def draw(ax, axv, s, title, color):
    n = 90; o, h, l, c, v = (s[k][-n:] for k in "ohlcv"); off = len(s["c"]) - len(c)
    for i in range(len(c)):
        col = "#26a69a" if c[i] >= o[i] else "#ef5350"
        ax.vlines(i, l[i], h[i], color=col, lw=0.7)
        ax.add_patch(plt.Rectangle((i - 0.3, min(o[i], c[i])), 0.6, max(abs(c[i] - o[i]), 1e-9), color=col)); axv.bar(i, v[i], color=col, width=0.7)
    full = s["c"]
    for arr, col in ((ema(full, 10), "#1f77b4"), (ema(full, 21), "#d62728")):
        ax.plot(range(len(c)), arr[off:], color=col, lw=0.9)
    sma = np.convolve(full, np.ones(50) / 50, "valid"); sma = np.r_[np.full(49, np.nan), sma]; ax.plot(range(len(c)), sma[off:], color="#2ca02c", lw=0.9)
    if s["level"]: ax.hlines(s["level"], len(c) - 25, len(c) - 1, colors="black", linestyles="dashed", lw=1.0)
    ax.set_yscale("log"); ax.yaxis.set_major_formatter(ScalarFormatter()); ax.yaxis.set_minor_formatter(NullFormatter())
    ax.set_title(title, fontsize=9.5, loc="left", color=color); ax.tick_params(labelsize=6); axv.tick_params(labelsize=5); ax.set_xticks([]); axv.set_xticks([])
def nearest_buy(day, used):
    i = bisect.bisect_left([b[0] for b in buys], day)
    for d in sorted(range(len(buys)), key=lambda j: abs(j - i)):
        if buys[d] not in used: used.add(buys[d]); return buys[d]
def sheet(rej, name, label, k=8):
    rej = sorted(rej, key=lambda x: x["rid"])[:k]
    fig = plt.figure(figsize=(26, 19)); gs = fig.add_gridspec(8, 4, height_ratios=[3, 1] * 4, hspace=0.5, wspace=0.12)
    used, cells = set(), []
    for x in rej:
        day, t = x["rid"].split(":")[:2]
        cells.append((series(t, bisect.bisect_right(cal, day) - 1), f'{t} {day} — REJECTED\n"{x["quote"][:60]}"', "#b71c1c"))
        e, bt = nearest_buy(day, used)
        cells.append((series(bt, cal.index(e) - 1), f"{bt} night before {e}\nQullamaggie BOUGHT", "#1b5e20"))
    for n, (s, title, col) in enumerate(cells):
        r, cc = divmod(n, 4); ax = fig.add_subplot(gs[2 * r, cc]); axv = fig.add_subplot(gs[2 * r + 1, cc], sharex=ax)
        if s: draw(ax, axv, s, title, col)
    fig.suptitle(f"{label}: red title = a breakout on our list Qullamaggie rejected, green = his buy of a nearby date. ~4 months daily; "
                 "blue EMA10, red EMA21, green SMA50; dashed = our breakout level. What makes the red ones not a setup?", fontsize=12)
    p = f"{OUT}/{name}.png"; fig.savefig(p, dpi=90, bbox_inches="tight"); print(p, len(rej))
sheet(tight, "sheet_not_tight", "NOT TIGHT"); sheet(late, "sheet_late", "LATE / EXTENDED / NO BASE")
json.dump({"tight": [x["rid"] for x in tight], "late": [x["rid"] for x in late]}, open(f"{OUT}/sheet_members.json", "w"))
