#!/usr/bin/env python3
"""STAGE 8 - BLIND SHEETS, THE DRAW (prereg 7B; A4 is THE rule). Writes _key/answer_key.tsv, _key/answer_key.sha256 and draw_report.txt.
Reads ONLY: the outcome-free feature table (via s2lib.load), exclusion sources (QM buys fixtures, graded/shown key files, must_not_trade fixture,
gallery A identities). NO outcome column, no bar, nothing after 2024-12-31 is opened. Draw is seeded (1124) and never hand-picked.

READINGS FIXED HERE
 R1 population: CHECK, kept (seed 1124) rows = 6,266. Thirds per member exactly as stage 7 (s7_check.py): f01, f09 -> s2lib.assign_thirds(x,[era,month],6);
    combo = equal-weight mean of within-(era,month) average-rank percentiles of f01,f02(1-rank),f04,f09 on rows with all four, thirds of that
    inside (era,month). top = 2, bottom = 0 (all three members are 'HIGH third wins').
 R2 identity = ticker. 'identity with >= 3 check events' counted on the FULL 6,266 check set (before other exclusions).
 R3 QM exclusion: an event is out when its ticker equals a buy's ticker OR sym AND the event's [D,E] intersects the buy's window
    (dated buys.tsv: [D,E]; undated buys_undated_widened.tsv: [lo,hi] - the prereg's 1-5 session window).
 R4 'already graded or shown': every line of every key_do_not_show* file under scripts/probes, the three graded-row files, the ticker/date pairs
    hard-coded in the _717_pairs_1114 scripts, and tests/fixtures/must_not_trade_charts.py rulings. A line gives ticker tokens + the span
    [min date, max date] of ISO dates on it; an event is out when its ticker is a token and [D,E] intersects the span (name-night match).
 R5 gallery A: ticker in stage5_gallery/_key/gallery_A_identities.txt (identity-level, all dates).
 R6 A4: members in order combo, f01, f09; per member 12 top + 12 bottom drawn with random.Random(1124) from the pool, an event used by an earlier member
    is removed from later pools. sheet1 = first 6 top + first 6 bottom, sheet2 = next 6 + 6, each shuffled; tile = position after shuffle.
"""
import hashlib, random, re, sys
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REPO = HERE.parents[3]
PROBES = REPO / "scripts/probes"
sys.path.insert(0, str(ROOT / "stage2"))
import s2lib as L  # noqa: E402

L.assert_docs()
LOG = []
def P(s=""):
    print(s, flush=True); LOG.append(s)

A4 = REPO / "docs/analysis/breakout_winner_study_prereg_amendment_A4_2026-11-29.md"
P(f"# STAGE 8 DRAW - A4 sha256 {hashlib.sha256(A4.read_bytes()).hexdigest()[:16]}; this script sha256 {hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]}")

# ---------------------------------------------------------------- population + thirds (outcome-free table)
T = L.load()
C = T[(T.set == "CHECK") & (T.kept == True)].reset_index(drop=True)      # noqa: E712
del T
assert len(C) == 6266 and C.E.min() >= "2021-01-01" and C.E.max() <= L.CUT
N = len(C)
ERA, MON = C.era.to_numpy(), C.month.to_numpy()
DIR = {"f01": 1, "f02": -1, "f04": 1, "f09": 1}
mask4 = np.ones(N, bool)
for f in DIR:
    mask4 &= C[f].notna().to_numpy()
acc = np.zeros(N); sub = C[mask4]
for f in ("f01", "f02", "f04", "f09"):
    pr = np.full(N, np.nan)
    g = sub.groupby(["era", "month"], sort=False)[f]
    pr[np.flatnonzero(mask4)] = ((g.rank(method="average") - 0.5) / g.transform("size")).to_numpy()
    acc += pr if DIR[f] > 0 else 1.0 - pr
C["combo"] = np.where(mask4, acc / 4, np.nan)
for m in ("combo", "f01", "f09"):
    C["t_" + m] = L.assign_thirds(C[m].to_numpy(float), [ERA, MON], L.MIN_MONTH)
P(f"check events {N} (era A {(C.era=='A').sum()}, era B {(C.era=='B').sum()}); thirds layout bottom/mid/top/unassigned: " +
  " | ".join(f"{m} {int((C['t_'+m]==0).sum())}/{int((C['t_'+m]==1).sum())}/{int((C['t_'+m]==2).sum())}/{int((C['t_'+m]==-1).sum())}" for m in ("combo", "f01", "f09")))

# ---------------------------------------------------------------- exclusions
ISO = re.compile(r"20\d\d-\d\d-\d\d")
TOK = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9.\-]{0,5}(?![A-Za-z0-9])")
spans = {}                       # ticker -> list of (lo, hi, source)
def add(tk, lo, hi, src):
    spans.setdefault(tk, []).append((lo, hi, src))

# QM 757 buys
qm = {}
b1 = pd.read_csv(REPO / "tests/fixtures/qm_breakout_scorecard/buys.tsv", sep="\t", dtype=str, keep_default_na=False)
b2 = pd.read_csv(REPO / "tests/fixtures/qm_breakout_scorecard/buys_undated_widened.tsv", sep="\t", dtype=str, keep_default_na=False)
P(f"QM buys: dated {len(b1)} + undated-widened {len(b2)} = {len(b1)+len(b2)}")
for r in b1.itertuples():
    for tk in {r.ticker, r.sym}:
        qm.setdefault(tk, []).append((r.D, r.E))
for r in b2.itertuples():
    for tk in {r.ticker, r.sym}:
        qm.setdefault(tk, []).append((r.lo, r.hi))

# shown / graded
SHOWN = {}
def addshown(tk, lo, hi, src):
    SHOWN.setdefault(tk, []).append((lo, hi, src))
nfiles = 0
for f in sorted(PROBES.rglob("*key_do_not_show*")):
    if not f.is_file(): continue
    nfiles += 1
    for ln in f.read_text(errors="replace").splitlines():
        ds = ISO.findall(ln)
        if not ds: continue
        for tk in set(TOK.findall(ln)):
            addshown(tk, min(ds), max(ds), f.relative_to(PROBES).as_posix())
P(f"shown-sheet key files read: {nfiles}")
for rel, tcol, dcols in (("_717_rank2_1114/01_graded.tsv", "ticker", ["D"]), ("_717_wideloose_1114/graded_rows.tsv", "ticker", ["D", "E"]),
                         ("_717_extended_1114/01_graded_rows.tsv", "ticker", ["Dd"])):
    g = pd.read_csv(PROBES / rel, sep="\t", dtype=str, keep_default_na=False)
    for r in g.to_dict("records"):
        ds = [r[c] for c in dcols if ISO.fullmatch(r[c])]
        if ds: addshown(r[tcol], min(ds), max(ds), rel)
    P(f"graded file {rel}: {len(g)} rows")
for rel in ("_717_pairs_1114/pairs.py", "_717_pairs_1114/pairs_swing.py", "_717_pairs_1114/pairs_v3.py"):
    for tk, d in re.findall(r'\("([A-Z][A-Z0-9.\-]{0,5})",\s*"(20\d\d-\d\d-\d\d)"', (PROBES / rel).read_text()):
        addshown(tk, d, d, rel)
txt = (REPO / "tests/fixtures/must_not_trade_charts.py").read_text()
nm = 0
for tk, d in re.findall(r'ticker="([A-Z][A-Z0-9.\-]{0,5})",\s*alert_date="(20\d\d-\d\d-\d\d)"', txt):
    addshown(tk, d, d, "tests/fixtures/must_not_trade_charts.py"); nm += 1
P(f"must_not_trade_charts rulings parsed: {nm}")
P(f"shown-set: {sum(len(v) for v in SHOWN.values())} ticker-spans over {len(SHOWN)} tickers")

galA = set((ROOT / "stage5_gallery/_key/gallery_A_identities.txt").read_text().split())
P(f"gallery A identities: {len(galA)}")

def hit(table, tk, D, E):
    for lo, hi, *_ in table.get(tk, []):
        if lo <= E and hi >= D:
            return True
    return False

cnt = C.groupby("ticker").size()
C["n_ident"] = C.ticker.map(cnt)
C["x_qm"] = [hit(qm, t, d, e) for t, d, e in zip(C.ticker, C.D, C.E)]
C["x_shown"] = [hit(SHOWN, t, d, e) for t, d, e in zip(C.ticker, C.D, C.E)]
C["x_gal"] = C.ticker.isin(galA)
C["x_3"] = C.n_ident >= 3
P(f"events removed individually, all 6,266: QM window {int(C.x_qm.sum())}, graded/shown {int(C.x_shown.sum())}, gallery-A identity {int(C.x_gal.sum())}, identity >=3 events {int(C.x_3.sum())}")
P(f"info only (not applied): events whose ticker is any QM buy ticker/sym at ANY date {int(C.ticker.isin(set(qm)).sum())}")

# ---------------------------------------------------------------- pools + draw
rng = random.Random(1124)
used = set()
rows = []
MEM = ["combo", "f01", "f09"]
for m in MEM:
    P(f"\n## member {m}")
    for third, lab in ((2, "top"), (0, "bottom")):
        p = C[(C["t_" + m] == third)]
        s0 = len(p)
        p1 = p[~p.x_qm]; p2 = p1[~p1.x_shown]; p3 = p2[~p2.x_gal]; p4 = p3[~p3.x_3]
        key = lambda df: set(zip(df.era, df.ci, df.ticker))
        p5 = p4[[(a, b, c) not in used for a, b, c in zip(p4.era, p4.ci, p4.ticker)]]
        P(f"   {lab:6s} third: {s0} -> after QM windows {len(p1)} -> after graded/shown {len(p2)} -> after gallery A {len(p3)} -> after identity>=3 {len(p4)} -> after earlier members' draws {len(p5)}")
        pool = p5.sort_values(["era", "ci", "ticker"]).reset_index(drop=True)
        if len(pool) < 12:
            P(f"   SHORTFALL: {lab} pool of {len(pool)} < 12 needed")
        pick = rng.sample(range(len(pool)), min(12, len(pool)))
        for i in pick:
            used.add((pool.era[i], int(pool.ci[i]), pool.ticker[i]))
        rows.append((m, lab, pool.iloc[pick].reset_index(drop=True)))
key = []
for m in MEM:
    tp = [r for mm, lab, r in rows if mm == m and lab == "top"][0]
    bt = [r for mm, lab, r in rows if mm == m and lab == "bottom"][0]
    for sh in (1, 2):
        tiles = [(r.ticker, r.D, "top") for r in tp.iloc[(sh - 1) * 6: sh * 6].itertuples()] + \
                [(r.ticker, r.D, "bottom") for r in bt.iloc[(sh - 1) * 6: sh * 6].itertuples()]
        rng.shuffle(tiles)
        for k, (tk, D, th) in enumerate(tiles, 1):
            key.append((m, sh, k, tk, D, th))
K = pd.DataFrame(key, columns=["member", "sheet", "tile", "identity", "D", "third"])
assert not K.duplicated(["identity", "D"]).any()
P(f"\ncharts drawn {len(K)} (expected 72); repeated identities inside the draw: {int(K.identity.duplicated().sum())}; identities per member: " +
  ", ".join(f"{m} {K[K.member==m].identity.nunique()}" for m in MEM))
P("shortfall: " + ("NONE" if len(K) == 72 else f"{72 - len(K)} charts short"))
kp = HERE / "_key/answer_key.tsv"
assert not kp.exists(), "answer key already written - STOP (drawn once)"
K.to_csv(kp, sep="\t", index=False)
h = hashlib.sha256(kp.read_bytes()).hexdigest()
(HERE / "_key/answer_key.sha256").write_text(h + "  answer_key.tsv\n")
P(f"answer_key.tsv sha256 {h}")
(HERE / "draw_report.txt").write_text("\n".join(LOG) + "\n")
