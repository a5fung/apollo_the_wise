"""Stage 8 score — WRITTEN BEFORE THE KEY IS OPENED (2026-11-29). His grade ordered ok/good=2 > maybe=1 > bad=0.
Per member: P = chance a TOP-third chart gets a higher grade than a BOTTOM-third chart (ties count 0.5),
over all 6x6 = 36 top/bottom pairs per sheet (72 per member). 0.5 = his eye does not separate the thirds;
a lean, never a verdict (prereg §7B, A4). Also reported: share graded ok per third. The key's sha256 is
checked first."""
import csv, hashlib, pathlib
D = pathlib.Path(__file__).parent
key = D / "_key/answer_key.tsv"
want = (D / "_key/answer_key.sha256").read_text().split()[0]
assert hashlib.sha256(key.read_bytes()).hexdigest() == want, "answer key changed after hashing"
G = {"good": 2, "ok": 2, "maybe": 1, "bad": 0}
grades = {}
for f in sorted((D / "grades").glob("*.tsv")):
    for r in csv.DictReader(open(f), delimiter="\t"):
        grades[(r["sheet"], int(r["tile"]))] = G[r["grade"]]
rows = list(csv.DictReader(open(key), delimiter="\t"))
print("key rows", len(rows), "graded", len(grades))
for member in ("combo", "f01", "f09"):
    top, bot = [], []
    for r in rows:
        if r["member"] != member: continue
        sheet = r["sheet"] if r["sheet"].startswith(member) else f"{member}_sheet{r['sheet']}"
        g = grades[(sheet, int(r["tile"]))]
        (top if r["third"].lower().startswith("top") else bot).append((sheet, g))
    pairs = [(a, b) for a in top for b in bot if a[0] == b[0]]
    p = sum(1.0 if a[1] > b[1] else 0.5 if a[1] == b[1] else 0.0 for a, b in pairs) / len(pairs)
    ok = lambda xs: sum(1 for _, g in xs if g == 2)
    print(f"{member:5s} P={p:.3f} over {len(pairs)} pairs | ok: top {ok(top)}/{len(top)} bottom {ok(bot)}/{len(bot)} | "
          f"bad: top {sum(1 for _,g in top if g==0)}/{len(top)} bottom {sum(1 for _,g in bot if g==0)}/{len(bot)}")
