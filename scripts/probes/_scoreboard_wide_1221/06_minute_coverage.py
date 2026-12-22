"""OUTCOME-FREE: for live-style breaks (narrow list name above its live level on E) on the 40 sampled days, do we already hold minute bars?"""
import re
s = open("05_live_coverage.py").read()
s = s.replace('C = collections.Counter(); Y', 'done, _ = A.load_done(A.FILES["done_A"]); import gzip\nC = collections.Counter(); Y')
s = s.replace("    for r in rows:\n        if not narrow_of", "    p = S1.AR.minute_date_files(A.MINUTES['A']).get(E); have = {l.split('|', 1)[0] for l in gzip.open(p, 'rt')} if p else set()\n    for r in rows:\n        if not narrow_of")
s = s.replace('c["in_frame"] += inn;', 'c["in_frame"] += inn; c["breaks_have_minutes"] += brk and r["ticker"] in have; c["vol_have_minutes"] += brk and vol and r["ticker"] in have;')
exec(compile(s, "06", "exec"))
print(f"live-level breaks with minute bars on disk: {C['breaks_have_minutes'] / C['breaks']:.1%}; on 1.2x volume {C['vol_have_minutes'] / C['breaks_vol']:.1%}; breaks a day {C['breaks'] / 40:.0f}")
