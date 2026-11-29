# Breakout big-winner study — pre-registration amendment A4 (2026-11-29): which three get blind sheets

Read with the frozen pre-registration, A1, A2, A3 and the stage-6 freeze; this file wins where they differ. Written
AFTER the stage-7 check verdicts and BEFORE any stage-8 sheet is drawn or rendered.

## The gap it fills
§7B says blind sheets go to "each PICKS THE TAIL feature or read (at most 3)". Stage 7
(`scripts/probes/_breakout_winner_study_1124/stage7/7_check.txt`, recount `stage7_recount/`) put SIX members over the
line — f01 ADR20, f09 6-month move, f04 strength rank, f02 price, the combination, gr1 (V into the breakout) — and the
pre-registration names no rule for choosing three. This is that rule, fixed before a sheet exists.

## Rule
The three members with the highest stage-7 check ratio (big-winner rate, top third ÷ bottom third), ties by Holm p:
1. **combo** — the combination of f01, f02, f04, f09 (ratio 4.09)
2. **f01** — daily range, ADR20 (3.97)
3. **f09** — 6-month move (3.09)

Not drawn: f02 price (2.67), f04 strength rank (2.12, check years partly seen), gr1 the V read (1.27). Every Holm p
ties at 0.0006 except gr1, so the ratio decides alone.

## Method and population
Population: the seed-1124 CHECK events (6,266 kept, era A + era B) with their stage-7 thirds per member, from
`stage7/check_outcomes.tsv.gz`; the draw reads only identity, D and the member's third — no outcome column. Ratios
quoted are the stage-7 verdict table, reproduced by the blind recount (`stage7_recount/rc_result.json`).

## Sheets (unchanged from §7B)
Per member: 2 sheets × 12 = 6 top-third + 6 bottom-third CHECK events, seed 1124, shuffled; bars end at D, the level
drawn, no ticker / date / value / axis labels, random file names, the answer key hashed before any sheet is shown.
Excluded from the draw: every ticker-window of Qullamaggie's 757 buys, every name-night he has graded or been shown,
every identity on gallery A, any identity with ≥ 3 check events, and (new here, so the three members never share a
chart) any event already drawn for an earlier member in the order above.

## What this does not answer
- combo contains f01, so their top thirds overlap; the no-shared-chart rule keeps the sheets distinct but the two
  scores are not independent.
- His eye on a member is a lean (0.5 = nothing), never a verdict on the member (`charts-support-never-decide`).

## RESULT (stage 8, 2026-11-29) — his eye leans AWAY from the high-volatility third; not significant
n = 72 blind charts (n = 24 per member: 12 top-third, 12 bottom-third), all graded by him (none recognised), scored by `stage8_blind/s8_score.py`, committed before the key
was opened (`600431ea`); key sha256 verified. P = chance a top-third chart gets a better grade than a bottom-third one
on the same sheet (0.5 = no separation). Shuffle p added after scoring, descriptive only (`s8_perm.py`).

| Member | P | Shuffle p (two-sided) | Graded ok, top third vs bottom | Graded no, top vs bottom |
|---|---|---|---|---|
| combo | 0.326 | 0.15 | 3 of 12 vs 7 of 12 | 8 vs 4 |
| f01 daily range | 0.340 | 0.17 | 1 of 12 vs 4 of 12 | 8 vs 5 |
| f09 6-month move | 0.562 | 0.59 | 4 of 12 vs 3 of 12 | 5 vs 6 |

- On the combination and the daily range, he graded the top third (where the +50% winners concentrate, 4x) WORSE
  than the bottom third: his reasons on those charts are "choppy, gappy, wide range, extended". Not significant at
  12 v 12, so a lean only.
- The 6-month move: no separation.
- What it cannot say: the tail is not a trade's P&L (no stop or exit), so "his eye avoids the volatile third" may be
  right about tradeability while the third still holds the big winners. The question it raises — is the tail in the
  volatile third reachable with a stop he would accept — is #720 / exit-replay work, not a verdict here.
