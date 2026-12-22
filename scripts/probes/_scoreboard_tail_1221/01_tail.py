"""Where does OUR funnel lose Qullamaggie's few big trades? Published outcomes only: row 0 (his 236) and row S1 (our 236 picks)."""
import collections, era_a as X
A = X.A
s1 = X.tsv(X.S1DIR + "/s1_trades.tsv"); hisrows = {(r["ticker"], r["E"]): r for r in X.tsv(X.S1DIR + "/his_calls_on_our_list.tsv")}
S = X.load({(r["ticker"], r["E"]) for r in s1})
res, _ = A.walk_all(S, lambda *a, **k: None); T = A.trades_for(S, res, A.ENTRY, A.PRIMARY_ARM)
ev = {(e.ticker, e.E): e for e in S["evs"]}
R = {(k[1], k[2]): t for k, t in T.items()}
his = [k for k in ev if ev[k].his and ev[k].keep]; start = min(k[1] for k in his)
def mean(x): return sum(x) / len(x) if x else float("nan")
ht = {k: R[k] for k in his if k in R}
print(f"ROW 0 parity: calls {len(his)} filled {len(ht)} mean R {mean([t.realized_r for t in ht.values()]):+.3f} account {X.account(S, list(ht.values()), start)['final']:.3f}  (published 236 / 174 / +0.639 / 1.850)")
st = {(r["ticker"], r["E"]): R.get((r["ticker"], r["E"])) for r in s1}; st = {k: t for k, t in st.items() if t}
print(f"S1 parity: filled {len(st)} mean R {mean([t.realized_r for t in st.values()]):+.3f} account {X.account(S, list(st.values()), start)['final']:.3f}  (published 175 / +0.174 / 1.111)")
def stage(k):
    r = hisrows[k]
    return ("1 not on our list" if r["on_list"] != "True" else "2 listed, not narrow" if r["narrow"] != "True" else
            "3 narrow, not walkable" if not r["rank_among_eligible"] else "5 PICKED" if r["picked"] == "True" else "4 eligible, ranked below K")
print("\nHis trades at 5R or better")
for k, t in sorted(ht.items(), key=lambda kv: -kv[1].realized_r):
    if t.realized_r < 5: break
    r = hisrows[k]; print(f"  {k[1]} {k[0]:6s} {t.realized_r:+7.2f}R  stop width {t.width*100:.2f}%  fill min {t.fill_minute}  {stage(k)}  list_rank {r['list_rank'] or '-'} / {r['listed_n']}  elig_rank {r['rank_among_eligible'] or '-'} K {r['k']}")
print("\nHis calls by funnel stage: calls / filled / sum R / mean R / >=5R / mean R without its best trade")
g = collections.defaultdict(list)
for k in his: g[stage(k)].append(k)
for s, ks in sorted(g.items()):
    rr = sorted([ht[k].realized_r for k in ks if k in ht], reverse=True)
    print(f"  {s:28s} {len(ks):4d} {len(rr):4d} {sum(rr):+8.1f} {mean(rr):+.3f} {sum(x >= 5 for x in rr):3d}  {mean(rr[1:]):+.3f}")
print("\nRow 0 and S1 with the top 1 / 2 / 3 trades removed: mean R, account")
for name, d in (("row 0", ht), ("S1", st)):
    o = sorted(d.values(), key=lambda t: -t.realized_r)
    for n in range(4): print(f"  {name} -{n}: {mean([t.realized_r for t in o[n:]]):+.3f}  {X.account(S, o[n:], start)['final']:.3f}x")
print("\nby year: row 0 vs S1 (filled, mean R, sum R)")
for y in range(2017, 2022):
    a = [t.realized_r for k, t in ht.items() if k[1][:4] == str(y)]; b = [t.realized_r for k, t in st.items() if k[1][:4] == str(y)]
    print(f"  {y}: {len(a):3d} {mean(a):+.3f} {sum(a):+7.1f} | {len(b):3d} {mean(b):+.3f} {sum(b):+7.1f}")
