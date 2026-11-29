"""Descriptive only (added after scoring): two-sided shuffle p for each member's P (labels shuffled within sheet, 20,000 draws)."""
import csv, random, pathlib
D = pathlib.Path(__file__).parent
G = {"good": 2, "ok": 2, "maybe": 1, "bad": 0}
gr = {}
for f in (D / "grades").glob("*.tsv"):
    for r in csv.DictReader(open(f), delimiter="\t"): gr[(r["sheet"], int(r["tile"]))] = G[r["grade"]]
rows = list(csv.DictReader(open(D / "_key/answer_key.tsv"), delimiter="\t"))
def P(items):
    s = n = 0
    for sh in {x[0] for x in items}:
        t = [g for (s_, g, top) in items if s_ == sh and top]; b = [g for (s_, g, top) in items if s_ == sh and not top]
        for a in t:
            for c in b: s += 1 if a > c else .5 if a == c else 0; n += 1
    return s / n
rnd = random.Random(1124)
for m in ("combo", "f01", "f09"):
    it = [(f"{m}_sheet{r['sheet']}", gr[(f"{m}_sheet{r['sheet']}", int(r["tile"]))], r["third"] == "top") for r in rows if r["member"] == m]
    p0 = P(it); ext = 0
    for _ in range(20000):
        sh = []
        for s in {x[0] for x in it}:
            sub = [x for x in it if x[0] == s]; lab = [x[2] for x in sub]; rnd.shuffle(lab)
            sh += [(x[0], x[1], l) for x, l in zip(sub, lab)]
        if abs(P(sh) - .5) >= abs(p0 - .5) - 1e-12: ext += 1
    print(f"{m:5s} P={p0:.3f} two-sided shuffle p={ext/20000:.3f}")
