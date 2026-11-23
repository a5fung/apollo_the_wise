"""Build a ready-to-apply patch for ~/portfolio-app2 WITHOUT touching that checkout:
copy the three files into the scratchpad, edit the copies, write a unified diff."""
import difflib, os, pathlib
SRC = pathlib.Path(os.path.expanduser("~/portfolio-app2"))
OUT = pathlib.Path(__file__).parent / "portfolio_app2_ep_score_0_100.patch"

def sub(s, old, new, count=1):
    assert s.count(old) == count, (old[:70], s.count(old))
    return s.replace(old, new)

edits = {}

s = (SRC / "pages/Apollo_Trades.py").read_text()
s2 = sub(s, '''    drill_disp["ep_score"] = drill_disp["ep_score"].apply(
        lambda v: f"{v:.0f}" if pd.notna(v) and v > 0 else "—")  # 0 = not EP-scored (9m)
''', '''    # EP score 0-100 (Apollo 2026-11-28): the export ships `ep_score` already converted to
    # TODAY'S scale, plus `ep_score_scale` (the tag of the stored number). A scale-1 row is the
    # pre-2026-08-22 rubric: not convertible, shown as written and marked. Older snapshots
    # carry no tag column — then every row renders as before.
    # EP letter grade (Apollo 2026-11-22): the export also ships `ep_grade` (A >= 75 · B 60-74.9
    # · C 50-59.9 · D < 50 on that same converted score; None for an ungraded row). Display
    # only. Beside a grade the score keeps its decimal, so 74.9 never reads "75 · B".
    _scale = (drill["ep_score_scale"] if "ep_score_scale" in drill.columns
              else pd.Series([None] * len(drill), index=drill.index))
    _grade = (drill["ep_grade"] if "ep_grade" in drill.columns
              else pd.Series([None] * len(drill), index=drill.index))
    drill_disp["ep_score"] = [
        "—" if not (pd.notna(v) and v > 0)          # 0 = not EP-scored (9m)
        else (f"{v:g} · {g}" if isinstance(g, str) and g
              else f"{v:.0f}" + (" (old scale)" if pd.notna(sc) and int(sc) == 1 else ""))
        for v, sc, g in zip(drill_disp["ep_score"], _scale, _grade)
    ]
''')
edits["pages/Apollo_Trades.py"] = (s, s2)

s = (SRC / "apollo_data.py").read_text()
s2 = sub(s, '''    ep_score           FLOAT      0-115 (post-uncap)
''', '''    ep_score           FLOAT      0-100 scale (Apollo 2026-11-28: 1.25 x internal, alert bar 50).
                                  The export converts every stored score to TODAY'S scale, so
                                  this column is one scale across the switch. A row whose
                                  ep_score_scale is 1 is the pre-2026-08-22 rubric: as written.
    ep_score_stored    FLOAT      optional — the number exactly as Apollo stored it
    ep_score_scale     INT        optional — the stored number's scale tag (1 / 10 / 2 / 3)
    ep_grade           TEXT       optional — the EP letter grade of the converted score
                                  ('A' >= 75 | 'B' 60-74.9 | 'C' 50-59.9 | 'D' < 50; NULL =
                                  ungraded: not EP-scored, or the old rubric). Display only.
''')
s2 = sub(s2, '''    # ep_score: post-uncap range 70-115 in Bull, 70-95 elsewhere
    ep_score = round(rng.uniform(70.0, 115.0 if regime == "Bull" else 95.0), 1)
''', '''    # ep_score: the 0-100 scale — alerts sit at or above the bar 50; the top is 97.5 on a
    # Bull day and 81.2 elsewhere (Apollo ep_rubric, 2026-11-28)
    ep_score = round(rng.uniform(50.0, 97.5 if regime == "Bull" else 81.2), 1)
''')
edits["apollo_data.py"] = (s, s2)

s = (SRC / "funnel_data.py").read_text()
s2 = sub(s, '''    "below_bar": ("the alert bar held constant at \\"score < 50\\" through the "
                  "whole clean window (no threshold change) — this rise is "
                  "real: scored names increasingly landing under that fixed bar."),''',
'''    "below_bar": ("the alert bar held constant through the whole clean window "
                  "(no threshold change) — it read \\"score < 50\\" on the old rubric "
                  "there. That 50 is NOT today's bar 50: from 2026-11-28 Apollo's "
                  "scores run 0-100 and reasons read \\"score N < bar 50\\", the same "
                  "internal bar that read 65 from 2026-08-22. This rise is real: "
                  "scored names increasingly landing under that fixed bar."),''')
edits["funnel_data.py"] = (s, s2)

patch = []
for rel, (a, b) in edits.items():
    patch += list(difflib.unified_diff(a.splitlines(True), b.splitlines(True),
                                       fromfile=f"a/{rel}", tofile=f"b/{rel}"))
OUT.write_text("".join(patch))
print(OUT, len(patch), "lines")
