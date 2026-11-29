#!/usr/bin/env python3
"""#737 - OUTCOME-FREE pre-freeze counts for the revised pre-registration (critique items 9, 10, 11).

READS ONLY: the stage-1f feature table (features knowable at D; sha asserted by s2lib), the era-A calendar file, and the KEY
columns (key / ticker / E / rule) of two earlier trade files - never a fill, a stop, an R, an exit or any other column.
PRINTS COUNTS ONLY: (1) the trailing daily-range cut for each F1 option (the 2/3 quantile of ADR20(D) over the option's CHOOSE
events, every third) and how many confirm events it admits; (2) the F1(b) split with its own embargo; (3) how many volatile-third
events share a (ticker, break day) with the 11-01 breakout-v1 replay and with the template grid's trade file.
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1] / "_breakout_winner_study_1124"
sys.path.insert(0, str(STUDY / "stage2"))
import s2lib as L                                      # noqa: E402

OUT = []


def P(s=""):
    print(s, flush=True); OUT.append(s)


T = L.load()
K, D, C = L.kept_events(T)
cal = [l.strip() for l in open("/Users/alvinfung/apollo_data/cb702/bws1124_eraA_list_ctx.cal.txt")]
cix = {d: i for i, d in enumerate(cal)}


def last_e_with_window_inside(year_end):
    """the last calendar session E whose 60-session window ends on or before the last session of `year_end`'s year"""
    last = max(i for i, d in enumerate(cal) if d <= year_end)
    return cal[last - 60]


EMB_A = last_e_with_window_inside("2020-12-31")
EMB_B = last_e_with_window_inside("2019-12-31")
assert EMB_A == "2020-10-06", EMB_A
for X in (D, C):
    X["t"] = L.assign_thirds(X.f01.to_numpy(float), [X.era.to_numpy(), X.month.to_numpy()], L.MIN_MONTH)
assert tuple(int((C.t == q).sum()) for q in (0, 1, 2)) == (2105, 2088, 2070)
P("# #737 pre-freeze counts - OUTCOME-FREE (feature table, calendar, key columns of two earlier trade files)")
P(f"embargo dates (last E whose 60-session window ends inside the year): F1(a) choose E <= {EMB_A}; F1(b) choose E <= {EMB_B}")
P("")
P("## F1 options - n by set and third (f01 thirds, the study's)")
SETS = {"a": {"choose": D[D.E <= EMB_A], "confirm": C},
        "b": {"choose": D[D.E <= EMB_B], "confirm": D[(D.E >= "2020-01-01") & (D.E <= EMB_A)]}}
for fk, S in SETS.items():
    for nm, X in S.items():
        V = X[X.t == 2]
        mon = V.groupby("era").month.nunique().to_dict()
        P(f"F1({fk}) {nm:7s}: E {X.E.min()}..{X.E.max()} | all n = {len(X)}, VOL n = {len(V)}, REST n = {int(X.t.isin([0, 1]).sum())}, unassigned {int((X.t < 0).sum())}"
          f" | VOL tickers {V.ticker.nunique()}, break days {V.E.nunique()}, months per era {mon}, 3-month blocks {sum(int(np.ceil(m / 3)) for m in mon.values())}")
    if fk == "b":
        X = D[(D.E > EMB_B) & (D.E < "2020-01-01")]
        P(f"F1(b) embargoed out (window runs into 2020): all n = {len(X)}, VOL n = {int((X.t == 2).sum())}")
P("")
P("## the trailing daily-range cut (knowable at D): ADR20(D) >= the 2/3 quantile of ADR20(D) over the option's CHOOSE events, all thirds")
for fk, S in SETS.items():
    cut = float(np.quantile(S["choose"].f01.to_numpy(float), 2 / 3))
    Xc = S["confirm"]
    adm = Xc.f01.to_numpy(float) >= cut
    vol = (Xc.t == 2).to_numpy()
    P(f"F1({fk}): cut = ADR20 >= {cut:.4f}% (f01 is in percent) | admits on choose n = {int((S['choose'].f01 >= cut).sum())} of {len(S['choose'])}"
      f" | on confirm n = {int(adm.sum())} of {len(Xc)} ({100 * adm.mean():.0f}%); in VOL {int((adm & vol).sum())} of {int(vol.sum())} VOL; admitted but not VOL {int((adm & ~vol).sum())}")
    if fk == "a":
        for e in ("A", "B"):
            m = (Xc.era == e).to_numpy()
            P(f"   era {e}: admits n = {int((adm & m).sum())} of {int(m.sum())}; in VOL {int((adm & vol & m).sum())} of {int((vol & m).sum())}")
P("")
P("## overlap with earlier exit reads (KEYS ONLY - no fill, stop, R or exit column is read)")
V_all = pd.concat([D[D.t == 2], C[C.t == 2]])[["ticker", "E"]].assign(k=lambda x: x.ticker + "|" + x.E)
vk = {"choose (E <= 2020-10-06)": set(V_all.k[V_all.E <= EMB_A]), "confirm 2021-24": set(V_all.k[V_all.E >= "2021-01-01"])}
R1 = pd.read_csv(HERE.parents[1] / "_breakout_v1_replay_1101/out/trades.tsv.gz", sep="\t", usecols=["key", "E", "filled"], dtype=str)   # `filled` = did the order fill (a yes/no, not an outcome)
tk = R1.key.str.split("|").str[-1]
P(f"11-01 breakout-v1 replay trades.tsv.gz: {len(R1)} rows; key format example ticker part only: {tk.iloc[0] if len(tk) else ''}")
r1 = set(tk + "|" + R1.E)
r1f = set((tk + "|" + R1.E)[R1.filled == "True"])
R2 = pd.read_csv(HERE.parents[1] / "_breakout_v1_replay_1101/template_grid_1101/out/trades_grid.tsv.gz", sep="\t", usecols=["rule", "ticker", "E"], dtype=str)
r2 = set(R2.ticker + "|" + R2.E)
for nm, s in vk.items():
    P(f"VOL {nm}: n = {len(s)} | same ticker and break day among the v1 replay's orders: {len(s & r1)} (filled: {len(s & r1f)}) | in the template grid's trade file (any rule): {len(s & r2)}")
P(f"template grid rules on file: {sorted(R2.rule.unique())[:40]}")
(HERE / "vx_prefreeze_counts.txt").write_text("\n".join(OUT) + "\n")
