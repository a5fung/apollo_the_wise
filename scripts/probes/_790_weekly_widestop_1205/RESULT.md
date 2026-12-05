# #790 (2026-12-05) — weekly reading (pre-registered) and the wide-stop refusal, on the fixed scoreboard

Research only, $0, era-A bars (< 2025 asserted). No live change. Frame = row B1 / N1: Qullamaggie's 462 fit-year buys 2017-20, 266 nights, 100,033 list rows; bar +10 points (>= 143 picked). Today (live narrow): 97 picked, 212 of his buys on the list, big winners 14 of 17 (fit) / 22 of 26 (269-dated fixture), median eligible names on his buy nights 108.

## Rows (scoreboard format)

| # | change | layer | buy | exit | sample | result | file |
|---|---|---|---|---|---|---|---|
| B2 | selection → WEEKLY swings ratio, PRIMARY 26 weeks k=2 (pre-registered on coverage alone, commit 0d1ee01c; 5.7% of list rows unscored); plateau picks T 0.7 | reading | ours | ours | his 462 fit-year buys | **below the +10 bar: narrow-OR-weekly 107 of 462 (+2.2 points)**; alone 89 (-1.7). His buys on the list 212 → 268 (alone 210); big winners 17 of 17 fit / 25 of 26 fixture (alone 12 / 18); eligible names on his buy nights 108 → 155 (alone 147). Admits 71% of not-narrow list rows (lift 1.10, ~not selective). BB reads it on all 13 fixture sessions 11-12..12-01 (ratio 0.36-0.46; 0.452 on 12-01), incl. the nights before its 5 refusals | `scripts/probes/_790_weekly_widestop_1205/` |
| B3 | selection → WEEKLY flat base, PRIMARY 16 weeks k=1 (9.83% unscored); plateau picks band 2.0 weekly ranges | reading | ours | ours | his 462 fit-year buys | **below the bar: narrow-OR-flat 97 (+0.0)**; alone 44 (-11.5). His buys on the list 212 → 241 (alone 83); big winners 14 of 17 / 22 of 26 (alone 2 / 4); eligible on buy nights 108 → 134 (alone 85). BB reads flat on all 13 sessions 11-12..12-01 (bands 0.16 high / 0.50 low on 12-01) | same |
| R1a | entry → the live STOP-TOO-WIDE refusal ((level − day low) / level > ADR20), AS SPECIFIED: the capture's list level, whole-day low of E | entry gate | ours | ours | his 169 narrow buys that fire on their night | **drops 42 of 169 (11 too wide, 31 zero-range: day low above the list level on a gap-up); 16 of the 97 picked; buyable picks 67 → 56; big winners dropped NVAX, PDD, SHOP (3 of 17 fit; 4 of 26 fixture, + BE)**; names refused a night 8 of 54 eligible (12 of 92 on his buy nights), 14 of 100 firing list names. Original list (no narrow): 57 of his 225 firing buys refused, 14 of 104 picked, 4 big (+JMIA) | `scripts/probes/_790_weekly_widestop_1205/` |
| R1b | the same refusal with level = max(list level, open of E) — closer to live, which lifts the level to the 5-minute opening-range high on a gap-up, so the 31 zero-range cases above do not arise live | entry gate | ours | ours | same | **drops 15 of 169 (all too wide); 9 of the 97 picked; buyable picks 67 → 60; no big winner (0 of 17, 0 of 26)**; names refused a night 6 of 54 eligible (8 of 92 on his buy nights), 12 of 100 firing names. Original list: 28 of 225 refused, 9 of 104 picked, 1 big (JMIA 2020-11-18) | same |

## Other weekly cells (grid frozen in `prereg.md`; not primary)
- WN 16 k1 (T 0.6): OR 103 (+1.3), alone 94; WN 20 k1 (T 0.7): OR 105 (+1.7), alone 104; WN 26 k1 (T 0.6): OR 101 (+0.9), alone 94.
- WF 20 k1 (band 2.0): OR 100 (+0.6), alone 31; WF 26 k1: no plateau.
- No cell anywhere in the grid reaches +10 points. Best is +2.2.

## Notes
- k=1 at 16 weeks was already scored on 12-04 as a post-hoc row. The 20- and 26-week cells, and k=2 at 26 weeks, were not seen before.
- Bridges held. The narrow ratio, ADR20 and fired-on-E (high(E) > capture level) recomputed from era-A bars equal the capture row for row (100,033 of 100,033). Coverage reproduces the 12-04 unscored counts exactly.
- R1 covers only buys that FIRE on their night (narrow list; an original-list line is given). The 71 listed-not-narrow buys are counted only in that line. The "92 eligible on his buy nights" is the nights where a buy fires — a different night set from the baseline 108.
- R1 proxy vs live: on BB's 5 live refusals (11-17, 11-19, 11-20, 11-24, 11-25) the proxy list level equals the live level to the cent and ADR20 is within 0.02 points; both variants refuse all 5. BB never traded above its level on those days, so they fall outside the frame's firing-only count. Live refuses at 09:35 on the running low, terminal for the day.
- R1 limits: the daily bar's whole-day low overstates refusals compared with the live running low. The open-of-E proxy for the opening range high understates the live level. "Picked" on the scoreboard is a ranking count only. "Buyable picks" is the row that reflects the refusal.
- The 26-big-winner column uses the 269-dated fixture, which includes buys from 2021-23. Those check years have already been looked at for these readings.
