#!/usr/bin/env python3
"""OWN-BUYS frame, step 3: the baseline read, 2017-20, exactly as `docs/analysis/scoreboard_own_frame_prereg_2026-12-21.md` fixes it.
  python3 -B 03_read.py                 the registered read: walk_2017_2018_2019_2020.tsv.gz (its .txt must say REGISTERED)
  python3 -B 03_read.py --fake          the same code on INVENTED results (random numbers on count_* rows): a crash test, no market outcome
Primary number per trade: cut_rs_2c = profit / the risk the order was SIZED on (level - placed stop), 2c a share each way, forward bars cut
at an identity break; open marks count at their last close. The other readings are printed beside it."""
import bisect, collections, csv, gzip, importlib.util, os, random, sys
from datetime import date
from pathlib import Path
import numpy as np
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
EXTRA = "/Users/alvinfung/apollo_data/bv1_own_1221/minutes"
YEARS = ("2017", "2018", "2019", "2020"); DRAWS, SEED = 2000, 702
RISK, CAP = 0.02, 0.20
f = lambda x: float(x) if x not in ("", None) else None

def rows_of(path):
    with gzip.open(path, "rt") as fh: return [r for r in csv.DictReader(fh, delimiter="\t") if r["E"][:4] in YEARS]

def fake(rows):
    rng = random.Random(1)
    for r in rows:
        for a in ("u", "s"):
            if not r[f"{a}_fill_minute"]: continue
            x = rng.choice([-1.0] * 7 + [1.5, 3.0, 9.0]); r.update({f"{a}_{k}": str(x) for k in ("r_0c", "r_2c", "rs_0c", "rs_2c", "cut_r_0c", "cut_r_2c", "cut_rs_0c", "cut_rs_2c")})
            r.update({f"{a}_level": "10", f"{a}_placed_stop": "9.7", f"{a}_fill": "10", f"{a}_stop": "9.7", f"{a}_free_date": r["E"], f"{a}_mature": "True", f"{a}_exit_kind": "x", f"{a}_sessions_held": "3"})
    return rows

def boot(vals, months, stat):
    """95% interval of stat(rows index) over whole months, 2,000 draws."""
    by = collections.defaultdict(list)
    for i, m in enumerate(months): by[m].append(i)
    ms = sorted(by); idx = [np.array(by[m]) for m in ms]; rng = np.random.default_rng(SEED); out = []
    for _ in range(DRAWS):
        out.append(stat(np.concatenate([idx[j] for j in rng.integers(0, len(ms), len(ms))])))
    return np.nanpercentile(out, [2.5, 97.5]), np.nanstd(out)

def line(name, v, months=None):
    v = np.array(v, float)
    if len(v) < 5: return f"{name:34s} n {len(v)} (too few to average)"
    s = np.sort(v)[::-1]; k = min(len(v) - 1, 3)
    t = f"{name:34s} n {len(v):6d}  mean {v.mean():+.3f}  win {np.mean(v > 0):.0%}  5R+ {np.mean(v >= 5):.1%}  10R+ {np.mean(v >= 10):.1%}  best {s[0]:+.1f}  w/o best {s[1:].mean():+.3f}  w/o best 3 {s[k:].mean():+.3f}"
    if months is not None:
        (lo, hi), _ = boot(v, months, lambda i: v[i].mean()); t += f"  95% [{lo:+.3f}, {hi:+.3f}]"
    return t

def frac(r, a, unit="cut_rs_2c"):
    lv, st = f(r[f"{a}_level"]), f(r[f"{a}_placed_stop"]); return f(r[f"{a}_{unit}"]) * min(RISK, CAP * (lv - st) / lv)

def account(tr, skip=None):
    """The 5-slot book on closed-trade equity: size on the equity realised before the buy day, book the trade on the day its last share leaves."""
    q = sorted(((r["E"], r["s_free_date"], frac(r, "s")) for r in tr if r is not skip)); eq, peak, dd, open_ = 1.0, 1.0, 0.0, []
    def book(upto):
        nonlocal eq, peak, dd, open_
        due = sorted(x for x in open_ if x[0] < upto); open_ = [x for x in open_ if x[0] >= upto]
        for _, p in due:
            eq += p; peak = max(peak, eq); dd = max(dd, 1 - eq / peak)
    for e, fr, w in q:
        book(e); open_.append((fr, w * eq))
    book("9999"); return eq, dd

def arm(rows, a, name):
    T = [r for r in rows if r.get(f"{a}_fill_minute")]
    v = [f(r[f"{a}_cut_rs_2c"]) for r in T]; m = [r["E"][:7] for r in T]
    print(f"\n=== {name} ===")
    print("outcomes:", dict(collections.Counter(r[f"{a}_outcome"] or r["minutes"] for r in rows).most_common()))
    print(line("ALL (primary number)", v, m))
    ym = []
    for y in YEARS:
        w = [x for x, r in zip(v, T) if r["E"][:4] == y]; print(line("  " + y, w, [k for k in m if k[:4] == y])); ym.append(np.mean(w) if w else np.nan)
    print(f"  every year weighted equally: {np.nanmean(ym):+.3f}")
    for lab, col in (("0 cents", "cut_rs_0c"), ("through identity breaks", "rs_2c"), ("over the fill's own risk", "cut_r_2c")):
        print(line("  beside: " + lab, [f(r[f"{a}_{col}"]) for r in T if r[f"{a}_{col}"] != ""]))
    print(line("  beside: closed trades only", [x for x, r in zip(v, T) if r[f"{a}_mature"] == "True"]))
    print(line("  beside: % of account per trade", [100 * frac(r, a) for r in T]))
    print("  exits:", dict(collections.Counter(r[f"{a}_exit_kind"] for r in T).most_common()))
    b = max(range(len(T)), key=lambda i: v[i]); print(f"  best trade: {T[b]['ticker']} {T[b]['E']} {v[b]:+.1f}; ten best hold {sum(sorted(v)[::-1][:10]) / max(1e-9, sum(x for x in v if x > 0)):.0%} of all gains")
    va = np.array(v); half = np.random.default_rng(SEED).random(len(va)) < .5
    def d(i): h = half[i]; return va[i][h].mean() - va[i][~h].mean()
    _, se = boot(va, m, d); print(f"  smallest gain a half-and-half selection rule could show: {1.96 * se:.3f} (interval clears zero half the time), {2.8 * se:.3f} (8 times in 10)")
    return T, v

def bridge(T):
    old = {}
    with gzip.open(os.path.join(HERE, "../_breakout_v1_replay_1101/out/trades.tsv.gz"), "rt") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["E"][:4] in YEARS and r["E"] >= "2017-03-02" and r["filled"] == "True" and r["r_2c"]: old[(r["ticker"], r["E"])] = r
    new = {(r["ticker"], r["E"]): r for r in T}; both = sorted(set(old) & set(new))
    near = lambda k, a, b: abs(f(new[k][a]) / f(old[k][b]) - 1) < .001
    same = [k for k in both if near(k, "u_fill", "fill") and near(k, "u_stop", "stop")]
    print(f"\n=== Against the 11-01 replay of the first paper rules, 2017-20 ===\nfilled there {len(old)}, here {len(new)}, both {len(both)}; same fill {sum(near(k, 'u_fill', 'fill') for k in both)}, same stop {sum(near(k, 'u_stop', 'stop') for k in both)}, same both {len(same)}")
    for nm, ks in (("shared trades", both), ("same fill and stop", same)):
        print(line(f"  {nm}: there", [f(old[k]["r_2c"]) for k in ks])); print(line(f"  {nm}: here, own risk", [f(new[k]["u_r_2c"] or new[k]["u_rs_2c"]) for k in ks]))
    print(line("  only there: there", [f(old[k]["r_2c"]) for k in old if k not in new])); print(line("  only here: here", [f(new[k]["u_cut_rs_2c"]) for k in new if k not in old]))
    g = [k for k in same if new[k]["u_r_2c"] and abs(f(new[k]["u_r_2c"]) - f(old[k]["r_2c"])) > .02]; print(f"  same fill and stop but R differs by more than 0.02: {len(g)}", g[:8])

def calls(is_fake):
    """Qullamaggie's calls, each on its own at Apollo's level and rules, whether or not the list would have held the name."""
    s = importlib.util.spec_from_file_location("walk_own", os.path.join(HERE, "02_walk_own.py")); W = importlib.util.module_from_spec(s); s.loader.exec_module(W); E, X, VR = W.E, W.X, W.VR
    with open(os.path.join(HERE, "his_calls_levels.tsv")) as fh: C = [r for r in csv.DictReader(fh, delimiter="\t") if r["E"][:4] in YEARS]
    S = VR.load_store("A"); pos = {d: i for i, d in enumerate(S.D.cal)}; M = W.Minutes([W.PRE_MINUTES, Path(EXTRA)]); ex = W.make_exit_fn(False, S.breaks); G = collections.defaultdict(list); why = collections.Counter()
    for r in C:
        g = "on the list, narrow" if r["on_list"] == "1" and r["narrow_gate"] == "1" else "on the list, not narrow" if r["on_list"] == "1" else "not on the list"
        e, t = r["E"], r["ticker"]; mb, state, _ = M.get(e, [t])[t]; dl = W.daily_of(S, pos, t, date.fromisoformat(e)); res = None
        if not r["level"] or not f(r["high_E"]) > f(r["level"]): out = "never reached the level"
        elif state != "ok" or dl is None: out = "no minute bars"
        else:
            cm = E.HALF_DAY_CLOSE if e in X.A.EARLY_CLOSE else E.N; mins = {m: b for m, b in VR.minutes_to_dict(mb).items() if m < cm}
            ratio, st = E.split_factor(max(b["high"] for b in mins.values()), min(b["low"] for b in mins.values()), float(dl[0].h[dl[2]]), float(dl[0].l[dl[2]]))
            if st == "rescaled": mins = E.rescale(mins, ratio)
            nd = E.NameDay(t, mins, list_level=f(r["level"]), adr20=f(r["adr20"]), vol_bar=f(r["vol_bar"]) or 0.0, list_rank=1, close_minute=cm); nd.daily = dl
            E.run_day(e, [nd], slots=None, carried=[], exit_fn=ex, close_minute=cm); out = nd.tr["outcome"] if st != "minute_daily_mismatch" else st
            if nd.tr["fill_minute"] is not None and st != "minute_daily_mismatch":
                res = W.arm_cells(nd, False)["cut_rs_2c"]; assert res is not None, (e, t)
                if is_fake: res = 0.0                        # the crash test runs the real path and throws the number away
        why[(g, out)] += 1; G[g].append((e, t, res))
    print(f"\n=== Qullamaggie's calls 2017-20 at Apollo's level and rules (n = {len(C)}, {len({r['E'] for r in C})} days) ===")
    for (g, o), n in sorted(why.items()): print(f"  {g:26s} {o:28s} {n}")
    for g, L in G.items(): print(line("  " + g, [x for _, _, x in L if x is not None]))
    A = [(x, t, e) for L in G.values() for e, t, x in L if x is not None]; print(line("  all filled", [a[0] for a in A], [a[2][:7] for a in A])); print("  best five:", [(t, e, round(x, 1)) for x, t, e in sorted(A, reverse=True)[:5]])

def preflight(rows):
    """Every fill row must carry what the read needs; counts only. A fill whose cost is 2c on a real price always has a sized-risk number."""
    need = [f"{a}_{k}" for a in ("u", "s") for k in ("cut_rs_0c", "cut_rs_2c", "rs_2c", "level", "placed_stop", "fill", "stop", "free_date", "mature", "exit_kind")]
    bad = collections.Counter(c for r in rows for c in need if r.get(c[0] + "_fill_minute") and r.get(c) in ("", None)); neg = sum(1 for r in rows for a in "us" if r.get(a + "_fill_minute") and not f(r[a + "_level"]) > f(r[a + "_placed_stop"]))
    return {"fills u": sum(bool(r["u_fill_minute"]) for r in rows), "fills s": sum(bool(r["s_fill_minute"]) for r in rows), "blank cells": dict(bad), "stop not under the level": neg}

def main():
    fk = "--fake" in sys.argv
    if fk: rows = fake(rows_of(next(a for a in sys.argv[1:] if a.endswith(".gz"))))
    else:
        stem = os.path.join(HERE, "walk_2017_2018_2019_2020"); assert "REGISTERED at" in open(stem + ".txt").read(); rows = rows_of(stem + ".tsv.gz")
    P = preflight(rows); print("PREFLIGHT", P, file=sys.stderr); assert not P["blank cells"] and not P["stop not under the level"], "preflight failed: nothing read"
    print("INVENTED RESULTS - crash test" if fk else "REGISTERED READ, 2017-20"); print("days", len({r["E"] for r in rows}), "rows", len(rows), "minutes", dict(collections.Counter(r["minutes"] for r in rows)))
    U, _ = arm(rows, "u", "Every name on its own"); T, v = arm(rows, "s", "The paper book: 5 slots")
    eq, dd = account(T); b = T[int(np.argmax(v))]; e2, d2 = account(T, b); print(f"  account {eq:.3f}x, deepest closed-trade drawdown {dd:.0%}; without the best trade {e2:.3f}x, {d2:.0%}"); print(f"  breaks that found no free slot: {sum(r['s_missed_slot'] == 'True' for r in rows)}")
    bridge(U); calls(fk)

if __name__ == "__main__":
    import contextlib, io                                    # nothing is shown unless every part ran
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): main()
    print(buf.getvalue(), end="")
