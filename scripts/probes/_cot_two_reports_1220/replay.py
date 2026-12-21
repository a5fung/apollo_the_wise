"""Evidence for the 2026-12-20 two-reports fix (docs/setups/cot_family.md change log). OLD = cot_family.py at d2ac563d
(read from git), NEW = this checkout. Reads the private lab data read-only (~/cmr_lab: the CFTC history and his workbook
as numbers); writes nothing. Run:  python3 scripts/probes/_cot_two_reports_1220/replay.py "DOW JONES=DOW" '$ DOLLAR INDEX=DOLLAR INDEX'
(the two arguments map his workbook's market names onto ours)."""
import sys, csv, importlib.util
from datetime import date, timedelta
from collections import Counter
WT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))))
sys.path.insert(0, WT)
from agents.market_intelligence import cot_family as new
import subprocess, tempfile, os
_old = os.path.join(tempfile.mkdtemp(), "cot_family_old.py")
open(_old, "w").write(subprocess.run(["git", "-C", WT, "show", "d2ac563d:agents/market_intelligence/cot_family.py"], capture_output=True, text=True, check=True).stdout)
spec = importlib.util.spec_from_file_location("agents.market_intelligence.cot_family_old", _old)
old = importlib.util.module_from_spec(spec); sys.modules[spec.name] = old; spec.loader.exec_module(old)
assert "normalised Tuesday" in old.build_series.__doc__ and "report date" in new.build_series.__doc__

nets = {}
with open(__import__("os").path.expanduser("~/cmr_lab/") + "data/cftc/legacy_fut.csv") as f:
    for r in csv.DictReader(f):
        d = date.fromisoformat(r["date"][:10]); g = lambda k: int(float(r[k]))
        nets.setdefault(r["code"], {})[d] = (g("c_long")-g("c_short"), g("nc_long")-g("nc_short"), g("nr_long")-g("nr_short"))
codes = {c for v in new.MARKETS.values() for c in v[1]}
nets = {c: v for c, v in nets.items() if c in codes}
CUT = date(2026, 12, 14)
cut = {c: {d: v for d, v in rows.items() if d < CUT} for c, rows in nets.items()}
rel_all = new.release_dates(nets); hist = [d for d in rel_all if d < CUT]
print("releases held", len(rel_all), rel_all[0], rel_all[-1], "| before 12-14:", len(hist), "weekdays", Counter(d.strftime('%a') for d in hist))

KEYS = ("comm", "lspec", "sspec", "setup", "close_setup", "report_date", "nets", "lookback")
def same(a, b): return all(a[k] == b[k] for k in KEYS)

# (a1) index + flags: OLD on data cut before 12-14 vs NEW on (i) the same cut data and (ii) the FULL data (both new reports present)
t_old = old.index_table(cut, [old.tuesday_of(d) for d in hist])
for label, data in (("cut data", cut), ("full data", nets)):
    t_new = new.index_table(data, hist)
    n = diff = miss = 0
    for d in hist:
        o, w = t_old[old.tuesday_of(d)], t_new[d]
        if set(o) != set(w): miss += len(set(o) ^ set(w))
        for m in set(o) & set(w):
            n += 1
            if not same(o[m], w[m]): diff += 1; print("DIFF", d, m, o[m], w[m])
    print(f"(a1) {label}: reports {len(hist)}, market-reports compared {n}, differing {diff}, present in one only {miss}")
    print("     set ups", sum(1 for d in hist for r in t_new[d].values() if r['setup']), "close", sum(1 for d in hist for r in t_new[d].values() if r['close_setup']))

# (a2) what each run derives from the trail: previous report, the 'new' main list, the exit signals
n = bad = 0
for d in hist[27:]:
    cw = old.tuesday_of(d); c = {k: {x: v for x, v in rows.items() if x <= d} for k, rows in cut.items()}
    wo = [cw - timedelta(days=7 * i) for i in range(old.TRAIL_WEEKS + 1)][::-1]; to = old.index_table(c, wo)
    po = next((w for w in reversed(wo[:-1]) if to[w]), None); prevo = to[po] if po else {}
    nmo = sorted(m for m, r in to[cw].items() if r["setup"] and (prevo.get(m) or {}).get("setup") != r["setup"])
    exo = old.exit_signals(to, [w for w in wo if to[w]])
    wn = [x for x in new.release_dates(c) if new.tuesday_of(x) >= cw - timedelta(days=7 * new.TRAIL_WEEKS)]; tn = new.index_table(c, wn)
    pn = next((w for w in reversed(wn[:-1]) if tn[w]), None); prevn = tn[pn] if pn else {}
    nmn = sorted(m for m, r in tn[d].items() if r["setup"] and (prevn.get(m) or {}).get("setup") != r["setup"])
    exn = new.exit_signals(tn, [w for w in wn if tn[w]])
    n += 1
    if (nmo, exo, {m: same(prevo[m], prevn[m]) for m in prevo}) != (nmn, exn, {m: True for m in prevn}): bad += 1; print("RUN DIFF", d)
print(f"(a2) runs replayed {n} ({hist[27]}..{hist[-1]}): new-main list / exit signals / previous report differing in {bad}")

# (b) vs his workbook
NAME = {v[0]: k for k, v in new.MARKETS.items()}
off = {}
with open(__import__("os").path.expanduser("~/cmr_lab/") + "data/official_index_weekly.csv") as f:
    for r in csv.DictReader(f):
        if r["date"] in ("2026-12-16", "2026-12-18", "2026-12-11"): off.setdefault(r["date"], {})[r["market"]] = tuple(None if r[k] == "" else int(float(r[k])) for k in ("comm", "lspec", "sspec"))
unm = sorted(set(off["2026-12-18"]) - set(NAME)); print("workbook names not in MARKETS:", unm)
ALIAS = dict(a.split("=") for a in sys.argv[1:])
def score(col, table_row, label):
    eq = cells = 0; d = []
    for name, his in off[col].items():
        m = NAME.get(ALIAS.get(name, name))
        if m is None: continue
        r = table_row.get(m); ours = (r["comm"], r["lspec"], r["sspec"]) if r else (None, None, None)
        for a, b in zip(ours, his): cells += 1; eq += a == b
        if ours != his: d.append((m, ours, his))
    print(f"(b) {label}: {eq} of {cells} cells equal; differing markets: {d}")
    return d
R14, R16, R08 = date(2026, 12, 14), date(2026, 12, 16), date(2026, 12, 8)
tn = new.index_table(nets, [R08, R14, R16])
to = old.index_table(nets, [old.tuesday_of(R16)])[old.tuesday_of(R16)]
to_last = old.index_table({c: dict(sorted(rows.items())) for c, rows in nets.items()}, [old.tuesday_of(R16)])[old.tuesday_of(R16)]
print("old code, both reports held: report_date kept per market:", Counter(str(r["report_date"]) for r in to.values()))
score("2026-12-18", to, "OLD code report 12-16 vs his 12/18 column")
score("2026-12-18", tn[R16], "NEW code report 12-16 vs his 12/18 column")
score("2026-12-16", tn[R14], "NEW code report 12-14 (12-16 also held) vs his 12/16 column")
score("2026-12-11", tn[R08], "NEW code report 12-08 vs his 12/11 column")
for lab, t in (("OLD 12-16", to), ("NEW 12-14", tn[R14]), ("NEW 12-16", tn[R16])):
    print(lab, "set ups", sorted((m, r["setup"]) for m, r in t.items() if r["setup"]), "close", sorted((m, r["close_setup"]) for m, r in t.items() if r["close_setup"]))
print("what a recompute of report 12-16 changes vs the old code's rows:")
for m in sorted(tn[R16]):
    a, b = to.get(m), tn[R16][m]
    if not a or not same(a, b): print("  ", m, a and (a["comm"], a["lspec"], a["sspec"], a["setup"], a["close_setup"]), "->", (b["comm"], b["lspec"], b["sspec"], b["setup"], b["close_setup"]))
# per-market row-count alternative (not built): how history would differ
n = diff = flips = 0
for m, (_n, cs, L, _t, _s) in new.MARKETS.items():
    ser = new.build_series(cut, cs)
    for d in ser:
        a, b = new.index_at(ser, d, L, hist), new.index_at(ser, d, L, sorted(ser))
        if a is None and b is None: continue
        n += 1
        if a != b:
            diff += 1; flips += (a is None or b is None) or new.classify(m, *a) != new.classify(m, *b); print("  alt differs", m, d, a, b)
print(f"alternative (count each market's own rows): {diff} of {n} differ, flag changes {flips}")

# (c) the two live runs of the pair: which set ups each code calls NEW (= gets the Friday check), against the Friday
#     alert rows prod stored (lab export of mi_cot_alerts, read-only)
def new_main(t_cur, t_prev): return sorted(m for m, r in t_cur.items() if r["setup"] and (t_prev.get(m) or {}).get("setup") != r["setup"])
cut14 = {c: {d: v for d, v in rows.items() if d <= R14} for c, rows in nets.items()}
o08 = old.index_table(cut14, [old.tuesday_of(R08)])[old.tuesday_of(R08)]; o14 = old.index_table(cut14, [old.tuesday_of(R14)])[old.tuesday_of(R14)]
print("(c) run 12-16 (report 12-14): new main, OLD", new_main(o14, o08), "NEW", new_main(new.index_table(cut14, [R14])[R14], new.index_table(cut14, [R08])[R08]))
print("(c) run 12-18 (report 12-16): new main, OLD (previous = report 12-08)", new_main(to, o08), "NEW (previous = report 12-14)", new_main(tn[R16], tn[R14]))
with open(os.path.expanduser("~/cmr_lab/data/apollo_alerts_week_1214.csv")) as f:
    for r in csv.DictReader(f):
        if r["kind"] != "friday": continue
        rd = date.fromisoformat(r["report_date"]); prev = {R14: R08, R16: R14}[rd]
        t = new.index_table(nets if rd == R16 else cut14, [prev, rd])
        print(f"    alert id {r['id']} {r['alert_date']} {r['market']} report {r['report_date']} failure day {r['failure_day']}: new code would check it: {r['market'] in new_main(t[rd], t[prev])}")
