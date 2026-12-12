"""Replay the keyword fallback on live themes: substring (pre-12-11) vs strict whole-word (12-11) vs word-start rule."""
import re, sys
sys.path.insert(0, ".")
import agents.market_intelligence.theme_ecosystems as te
rows = [l.rstrip("\n").split("|") for l in open(sys.argv[1]) if l.count("|") == 4 and not l.startswith("name|")]
eco = te.get_ecosystems()
rules = {
    "substring": lambda s, t: s in t,
    "strict": lambda s, t: re.search(r"(?<![a-z0-9])" + re.escape(s) + r"(?:s|es)?(?![a-z0-9])", t) is not None,
    "current": te._stem_hit,
}
out = {}
for k, f in rules.items():
    te._stem_hit = f
    out[k] = {r[0]: te.keyword_fallback_ecosystem(r[0], r[1], r[2].split(), eco)[0] for r in rows}
te._stem_hit = rules["current"]
print("live themes", len(rows))
for n in out["substring"]:
    a, b, c = out["substring"][n], out["strict"][n], out["current"][n]
    if len({a, b, c}) > 1:
        print(f"{n} | substring {a} | strict {b} | current {c}")
