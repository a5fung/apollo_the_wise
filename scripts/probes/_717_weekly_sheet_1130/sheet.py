"""Draw the blind 12-chart sheet per README.md (offline; reads picks.json + bars.out)."""
import json, io, pandas as pd, numpy as np, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
p = json.load(open("picks.json"))
b = pd.read_csv(io.StringIO(open("bars.out").read().split("\n", 1)[1]), sep="|", parse_dates=["trade_date"])
fig, axes = plt.subplots(3, 4, figsize=(28, 16)); key = []
for n, (r, ax) in enumerate(zip(p, axes.flat), 1):
    d = b[b.ticker == r["ticker"]].sort_values("trade_date").tail(189).reset_index(drop=True)
    x = np.arange(len(d)); up = d.close >= d.open_price
    ax.vlines(x, d.low_price, d.high_price, color=np.where(up, "#2a7", "#c33"), lw=1)
    ax.vlines(x, np.minimum(d.open_price, d.close), np.maximum(d.open_price, d.close), color=np.where(up, "#2a7", "#c33"), lw=3.5)
    for s, c in ((d.close.ewm(span=10, adjust=False).mean(), "#1f5fd1"), (d.close.ewm(span=21, adjust=False).mean(), "#d12a1f"), (d.close.rolling(50).mean(), "#2a8a2a")):
        ax.plot(x, s, color=c, lw=1.1)
    ax.axhline(float(r["level"]), ls="--", color="#333", lw=1); ax.set_yscale("log")
    ax.set_title(f"#{n}", fontsize=18, fontweight="bold"); ax.set_xticks([]); ax.tick_params(labelsize=8)
    key.append(f"#{n} {r['ticker']} list night {r['scan_date']} grade {r['grade']} bars {len(d)} last {d.trade_date.iloc[-1].date()}")
fig.suptitle("Breakout list, week of 11-23 — grade each chart ok / maybe / no (buy level dashed)", fontsize=20)
fig.tight_layout(rect=[0, 0, 1, 0.96]); fig.savefig("sheet_week_1123.png", dpi=80)
open("key_do_not_show.txt", "w").write("\n".join(key) + "\n")
