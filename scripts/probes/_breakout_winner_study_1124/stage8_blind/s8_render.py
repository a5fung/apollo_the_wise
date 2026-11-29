#!/usr/bin/env python3
"""STAGE 8 - BLIND SHEETS, RENDER (prereg 7B; A4). Verifies _key/answer_key.sha256 first, then draws 2 sheets x 12 per member.
Bars END AT D (no bar after D is read into a chart: rows with date > D are dropped at parse, asserted). Daily candles + volume, level(D) dashed,
EMA10 / EMA21 / SMA50 / SMA200 (computed on bars <= D), log price axis. NO ticker / date / value / axis labels, no feature text; a tile number only.
Era A bars: cb702_pre_v2/daily_closes_all.csv.gz; era B bars: the sealed (< 2025-01-01) copy used by stage 7. Level: events_postdrop parquet,
columns era/ci/ticker/level/D/E only (no hE/lE)."""
import gzip, hashlib, sys
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
DATA = Path("/Users/alvinfung/apollo_data")
SEALED = Path("/private/tmp/claude-501/-Users-alvinfung-apollo-the-wise/d30e3944-e07e-4b44-97de-010acba78d0b/scratchpad/bws1124/pop/cb702_daily_lt2025.csv.gz")
kp = HERE / "_key/answer_key.tsv"
want = (HERE / "_key/answer_key.sha256").read_text().split()[0]
assert hashlib.sha256(kp.read_bytes()).hexdigest() == want, "answer key differs from its hash - STOP"
K = pd.read_csv(kp, sep="\t", dtype={"identity": str})
EV = pq.read_table(DATA / "cb702/bws1124_events_postdrop.parquet", columns=["era", "ci", "ticker", "level", "D", "E"], filters=[("E", ">=", "2021-01-01")]).to_pandas()
K = K.merge(EV[["era", "ticker", "D", "level", "ci"]].rename(columns={"ticker": "identity"}), on=["identity", "D"], how="left", validate="1:1")
assert K.level.notna().all() and len(K) == 72
CAL = {e: [l.strip() for l in open(DATA / "cb702" / f"bws1124_era{e}_list_ctx.cal.txt")] for e in "AB"}
CIX = {e: {d: i for i, d in enumerate(c)} for e, c in CAL.items()}
for r in K.itertuples():
    assert CAL[r.era][r.ci] == r.D
need = {e: {r.identity: r.D for r in K[K.era == e].itertuples()} for e in "AB"}
S = {}
for e, path in (("A", DATA / "cb702_pre_v2/daily_closes_all.csv.gz"), ("B", SEALED)):
    rows = {t: [] for t in need[e]}
    with gzip.open(path, "rt") as fh:
        for ln in fh:
            t, rest = ln.split(",", 1)
            if t in rows and rest[:10] <= need[e][t]:          # nothing after D is kept
                rows[t].append(rest.rstrip("\n").split(","))
    for t, rs in rows.items():
        a = pd.DataFrame(rs, columns=["d", "o", "h", "l", "c", "v"])
        a[["o", "h", "l", "c", "v"]] = a[["o", "h", "l", "c", "v"]].astype(float)
        a = a.drop_duplicates("d").sort_values("d")
        assert a.d.max() <= need[e][t]
        a = a[a.d.isin(CIX[e])].copy()
        a["ci"] = a.d.map(CIX[e])
        a["e10"] = a.c.ewm(span=10, adjust=False).mean(); a["e21"] = a.c.ewm(span=21, adjust=False).mean()
        a["s50"] = a.c.rolling(50).mean(); a["s200"] = a.c.rolling(200).mean()
        S[(e, t)] = a.set_index("ci")

def chart(ax, axv, r, tile):
    lo = int(r.ci) - 250
    b = S[(r.era, r.identity)]
    b = b[(b.index >= lo) & (b.index <= r.ci)]
    assert b.index.max() <= r.ci and len(b) > 100, (r.identity, r.D, len(b))
    x = b.index.values - lo
    up = b.c >= b.o
    col = np.where(up, "#2a8a4a", "#c0392b")
    ax.vlines(x, b.l, b.h, colors=col, linewidth=0.6)
    ax.bar(x, (b.c - b.o).abs().clip(lower=1e-9), bottom=np.minimum(b.o, b.c), width=0.75, color=col, linewidth=0)
    for k, c_, lw in (("e10", "#e0a000", .7), ("e21", "#1f77b4", .7), ("s50", "#8e44ad", .8), ("s200", "#555", .9)):
        ax.plot(x, b[k].values, color=c_, lw=lw)
    ax.axhline(r.level, color="k", ls="--", lw=.6)
    ax.set_xlim(-2, 252); ax.set_yscale("log")
    ymin, ymax = float(min(b.l.min(), r.level)), float(max(b.h.max(), r.level))
    ax.set_ylim(ymin * .96, ymax * 1.04)
    ax.set_xticks([]); ax.set_yticks([]); ax.minorticks_off(); ax.tick_params(left=False, bottom=False)
    for s_ in ax.spines.values(): s_.set_color("#999"); s_.set_linewidth(1.0)
    ax.text(.012, .975, str(tile), transform=ax.transAxes, ha="left", va="top", fontsize=22, fontweight="bold", color="#222",
            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="#999", lw=.8))
    axv.bar(x, b.v.values, width=.75, color=col, linewidth=0)
    axv.set_xlim(-2, 252); axv.set_xticks([]); axv.set_yticks([])
    for s_ in axv.spines.values(): s_.set_color("#bbb")

(HERE / "sheets").mkdir(exist_ok=True)
for (m, sh), g in K.groupby(["member", "sheet"], sort=False):
    fig = plt.figure(figsize=(26, 19.5), dpi=80)
    gs = fig.add_gridspec(3, 4, left=.01, right=.99, top=.99, bottom=.01, wspace=.05, hspace=.06)
    g = g.sort_values("tile")
    for j, r in enumerate(g.itertuples()):
        sub = gs[j // 4, j % 4].subgridspec(2, 1, height_ratios=[4, 1], hspace=.02)
        chart(fig.add_subplot(sub[0]), fig.add_subplot(sub[1]), r, int(r.tile))
    fig.savefig(HERE / f"sheets/{m}_sheet{sh}.png"); plt.close(fig)
    print("wrote", m, sh, flush=True)
lv = (K.level / K.apply(lambda r: S[(r.era, r.identity)].c.iloc[-1], axis=1))
print(f"level / close(D): min {lv.min():.2f} median {lv.median():.2f} max {lv.max():.2f}")
