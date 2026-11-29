# Scoreboard W2 — what Qullamaggie means by "not a setup", and whether our checks see it

**Scoreboard row:** W2, layer: selection (diagnosis only; no rule is changed) — on `docs/analysis/breakout_scoreboard.md`. Follows W1; his direction 2026-11-29: "setup filter we need to improve ... Then liquidity".

- **Answer:** his "not a setup" is mostly two things: the chart is LATE (it broke out days ago, ran straight up with no sideways base, or is extended: 42 agreed cases) and the base is NOT TIGHT in his eye (21 agreed cases).
- **Our checks do not see "not tight":** every one of the 21 passes our narrow reading and our 10-day tightness check (100%), more often than the names he liked (84%, 85%).
- **Our checks barely see "late":** 52% are still inside the base by our measure against 69% of the names he liked; no existing shape check separates them by more than about 15 points.
- **W1 shares hold after re-keying** each remark to its own stream date and counting each remark once (340 remarks): not a setup 25%, liked but not bought 28%.

## Method and population

- 113 remarks W1 read as not a setup or extended, 2017-20 (`scripts/probes/_scoreboard_w1_1129/w1_remarks.json`, one per (ticker, stream)); 2 Sonnet readers coded the chart faults he names from a fixed list, a blind reader re-coded all 113 (usable/unusable agree 104 of 113; NOT_TIGHT 88%, ENTRY_WAS_EARLIER 92%, EXTENDED 73%, STRAIGHT_UP 69%). Only faults both readers agree on are counted above. Reads: `w2_traits.json`.
- Faults among the 95 usable: not tight 24, entry was earlier 24, extended 22, straight up with no base 17, random or low-price stock 15, below falling averages 8, other 17.
- Chart checks: the live list gates, the narrow reading and the 18 unenforced shape checks of `breakout_v1.shape_gates`, on the last session at or before the stream date (`w2_features.py` → `w2_features.json`); his 162 dated buys on the night before.

## What this does not answer

- His buys are measured the night before the breakout and the remarks on the stream day, so the two are at different moments; the like-for-like comparison is the names he liked (same moment).
- 21 not-tight cases are thin for fitting a measure; 2021 remarks (not read) are the check set.
- No outcome is read.
