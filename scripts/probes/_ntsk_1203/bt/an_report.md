# NTSK 12-03 — a softer revenue score for fast growers whose growth is easing: no variant earns a change yet; nothing in the data favours one (2026-12-03 PT)

Research only. No code, config or threshold changed. Driver `an_run.py`, full output `an_results.txt`, flipped rows `an_rows.tsv` (all in `scripts/probes/_ntsk_1203/bt/`).

## Answer

- **Recommendation: none of V1 / V2 / V3 yet.** The rows each variant would restore gain no operator-named EP, show no big winner where one can be measured, and did worse on day 0 than the rows left routine. 12 of the 13 recent flips are too new for a 20-session reading, so this is "not shown", not "disproved".
- **NTSK itself passes under every variant, but only on the edge:** revenue score 2 -> 3 lifts the scorecard from 20.0 to exactly 22.0, and the gate is "under 22". With the grade back its score would be 37.5 + 18.75 = 56.25 against the bar of 50 (arithmetic only, not replayed). NTSK is not on the operator-named EP list, so it is not counted as a gain.
- **The sector-news question is still open — it is not testable on this data.** The only stored sector flag counts other stocks gapping the same morning, not news; on it the readings are thin, bunched on one date, and disagree between horizons.
- **One defect found on the way:** six names since 10-28 scored revenue 1 of 5 with growth of 18% to 257% (SITM +257%). The scorer returns 1 when its acceleration input is not-a-number. Shown below as V4. Fork for the operator: bug fix or rule change — rec: bug fix.

## What this run could and could not use

| Limit | Effect |
|---|---|
| Prod read was denied again (auto-mode classifier). Not worked around. | Used the local read-only capture of 2026-11-19 (`scripts/probes/_b6_backtest_1119/`). Nothing after 2026-11-18 is in it, so NTSK and the last two weeks are not replayed. |
| Acceleration is not stored. | Inferred from the stored revenue score plus stored growth. Exact at growth >= 25% (a score of 2 there can only mean "decelerating"); ambiguous at 15-25%. |
| Daily bars end 11-18. | 12 of the 13 post-era flipped names are from 10-28 onward and have fewer than 20 sessions. A 10-session high is shown beside the 20-session one. |
| Pass-side axis scores were not in the capture. | "Already strong" rows are used for outcomes only. |

Regime: every primary-era flip but one falls 10-28 to 11-10, inside the bear phase the operator expects momentum to fail in. Day-0 and tail readings below carry that tag and are not a verdict on the idea.

Era used: scorer and the 22 floor unchanged since 2026-05-19; the scorer's input builder changed on 07-16, inside the earlier era, which affects how often acceleration was known there. **Primary = 2026-08-22 to 11-18** (current score ladder; 176 downgraded names, 72 never downgraded). 05-19 to 08-21 (150 / 57) is shown separately, outcomes only, never pooled into score-vs-bar. Scores are on today's 0-100 scale (stored minus 15; bar 50), with the low-float bonus at 0 as it has been since 11-22.

## Checks before any outcome

| Check | Result |
|---|---|
| Scorecard total rebuilt from stored axis scores | 326 of 326 |
| Stored score rebuilt from stored parts | 3,089 of 3,089 scored ticks |
| Prior study's count (grade restored, 11-19 rules) | 176 -> 64, reproduced. Under today's rules: 52 |
| Axis scores differing between a day's events | 0 of 326 |
| Stored revenue score reachable from stored growth | 320 of 326 (the six misfits are the V4 rows) |

## Results per variant

Variants are nested (V1 inside V3 inside V2), so three similar sets are not three confirmations.

**Primary era, 2026-08-22 to 11-18 (176 downgraded names)**

| Variant | Names re-scored | Flip routine -> restored grade | Would-be score at or over 50 | Operator-named EPs gained | Flipped, not named |
|---|---|---|---|---|---|
| V0 current | 0 | 0 | 0 | 0 | 0 |
| V1 (growth >= 25%, easing -> 3) | 26 | 8 | 2 (OUST 52.5, SEZL 75.0) | 0 | 8 |
| V3 (no easing penalty; >= 50% -> 4) | 26 | 9 (+SIMO 11-06) | 3 (+SIMO 50.0) | 0 | 9 |
| V2 (>= 25% at least 3, >= 50% at least 4) | 35 | 13 (+APP, FLEX, SIMO 10-29, SITM) | 4 (+APP 50.0) | 0 | 13 |
| V4 own (not-a-number acceleration scored as unknown) | 6 | 2 (FLEX, SITM) | 0 (both 43.8-46.2) | 0 | 2 |

Earlier era, 05-19 to 08-21 (150 downgraded): V1 flips 6, V3 8, V2 8, V4 0. Zero named EPs.

Why most flips still do not alert: with the grade back, 9 of 13 score 40.0 to 46.2 against the bar of 50. SIMO 11-06 and APP land on exactly 50.0.

**Every flipped row** (axes = revenue, EPS, margin, beat, guidance, milestone; "-" = not scored; `*` = fewer than 20 sessions, high is over the sessions available)

| Era | Name | Date | Restored grade | Growth | Axes | Scorecard now | V1 | V3 | V2 | Would-be score vs 50 | Gap | Day-0 open->close | Max high vs open | Sector confirmed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| primary | IOT | 09-04 | strong | +30% | 2 3 2 4 3 1 | 20.0 | 22.0 | 22.0 | 22.0 | 43.8 no | 15.2% | -10.5% | +0.5% | no |
| primary | FLEX | 10-28 | strong | +25% | 1 5 - 3 3 0 | 18.4 | 18.4 | 18.4 | 22.9 | 46.2 no | 9.2% | +3.9% | +6.4%* | no |
| primary | SIMO | 10-29 | strong | +131% | 3 2 2 4 3 0 | 20.0 | 20.0 | 20.0 | 22.0 | 43.8 no | 9.3% | +0.8% | +4.9%* | no |
| primary | COHU | 10-29 | strong | +37% | 2 3 2 4 3 1 | 20.0 | 22.0 | 22.0 | 22.0 | 40.0 no (gap under the floor) | 11.6% | +0.5% | +9.0%* | no |
| primary | MDGL | 11-03 | strong | +50% | 2 5 2 4 - 1 | 21.5 | 24.2 | 26.9 | 26.9 | 43.8 no | 10.2% | -11.8% | +7.4%* | no |
| primary | OUST | 11-04 | strong | +50% | 2 3 2 4 3 1 | 20.0 | 22.0 | 24.0 | 24.0 | **52.5 yes** | 13.5% | +0.8% | +21.4%* | no |
| primary | FLYW | 11-04 | strong | +25% | 2 5 2 4 3 0 | 21.0 | 23.0 | 23.0 | 23.0 | 43.8 no | 10.0% | +4.4% | +8.1%* | no |
| primary | GCT | 11-05 | strong | +27% | 2 4 3 4 3 0 | 21.0 | 23.0 | 23.0 | 23.0 | 43.8 no | 10.5% | -2.9% | +3.8%* | no |
| primary | APP | 11-05 | strong | +56% | 3 4 2 - 3 0 | 20.6 | 20.6 | 20.6 | 22.9 | **50.0 yes** (on the bar) | 20.0% | +1.8% | +19.7%* | no |
| primary | SEZL | 11-05 | game changer | +43% | 2 4 3 3 3 0 | 20.0 | 22.0 | 22.0 | 22.0 | **75.0 yes** | 26.6% | -10.3% | +3.4%* | no |
| primary | SIMO | 11-06 | strong | +131% | 2 5 2 - - 0 | 17.9 | 21.1 | 24.4 | 24.4 | **50.0 yes** (on the bar) | 9.4% | -3.7% | +11.8%* | yes |
| primary | SITM | 11-06 | strong | +257% | 1 5 - 3 3 0 | 18.4 | 18.4 | 18.4 | 25.2 | 43.8 no (top-20 shortlist) | 10.1% | +2.7% | +22.0%* | yes |
| primary | AAON | 11-10 | strong | +84% | 2 2 3 5 3 0 | 20.0 | 22.0 | 24.0 | 24.0 | 40.0 no | 18.5% | +4.7% | +20.0%* | no |
| earlier | SNDK | 06-25 | strong | +251% | 2 5 2 - - 1 | 19.5 | 22.8 | 26.0 | 26.0 | not comparable | 14.9% | +4.3% | +4.9% | n/a |
| earlier | AVAV | 06-30 | game changer | +133% | 2 - 3 4 - 0 | 17.9 | 21.1 | 24.4 | 24.4 | not comparable | 25.3% | -6.5% | +13.5% | n/a |
| earlier | ALNY | 07-09 | strong | +96% | 2 5 2 3 - 1 | 20.2 | 22.9 | 25.6 | 25.6 | not comparable | 17.5% | -17.4% | +0.4% | n/a |
| earlier | FORM | 07-30 | game changer | +32% | 2 5 2 4 3 0 | 21.0 | 23.0 | 23.0 | 23.0 | not comparable | 21.0% | +3.4% | +37.1% | n/a |
| earlier | NVT | 07-31 | game changer | +53% | 2 4 2 4 3 0 | 20.0 | 22.0 | 24.0 | 24.0 | not comparable | 11.6% | -6.2% | +8.2% | n/a |
| earlier | FN | 08-04 | strong | +39% | 2 2 2 3 5 0 | 21.0 | 23.0 | 23.0 | 23.0 | not comparable | 14.2% | +1.1% | +14.9% | n/a |
| earlier | PGEN | 08-05 | game changer | +145% | 2 3 2 5 - 1 | 20.2 | 22.9 | 25.6 | 25.6 | not comparable | 12.2% | -1.9% | +9.9% | n/a |
| earlier | AMPX | 08-05 | game changer | +126% | 2 3 3 2 3 1 | 19.0 | 21.0 | 23.0 | 23.0 | not comparable | 12.3% | -5.5% | +8.2% | n/a |

A variant flips a row when its column reads 22.0 or more. FLEX and SITM flip under V2 only because of the V4 defect below.

**Operator-named EPs:** none of the nine was downgraded by the scorecard total. PLTR, HTFL, PENG passed it; BFLY and TEAM were downgraded for other reasons (missing revenue, extraction outage); ABNB, MRNA, CHPT, ONT never reached it. The label set therefore cannot separate the variants — every variant gains 0.

## Outcome tail (max high vs the day-0 open; N<10 = anecdotal)

| Group | Names | +20% in 20 sessions | +50% in 20 sessions | +20% in 10 sessions | Day-0 open->close >= +5% | Day-0 negative |
|---|---|---|---|---|---|---|
| V1 flipped, primary era | 8 | 0 of 1 (anecdotal) | 0 of 1 | 1 of 7 (anecdotal) | 0 of 8 | 4 of 8 |
| V3 flipped, primary era | 9 | 0 of 1 (anecdotal) | 0 of 1 | 1 of 7 (anecdotal) | 0 of 9 | 5 of 9 |
| V2 flipped, primary era | 13 | 0 of 1 (anecdotal) | 0 of 1 | 1 of 10 | 0 of 13 | 5 of 13 |
| V2 flipped and would alert | 4 | none measurable | — | 1 of 3 (anecdotal) | 0 of 4 | 2 of 4 |
| Kept routine, primary era | 163 | 9 of 34 (26%) | 1 of 34 | 18 of 121 (15%) | 53 of 162 (33%) | 61 of 162 |
| Already strong, primary era | 72 | 0 of 8 (anecdotal) | 0 of 8 | 6 of 46 (13%) | 20 of 72 (28%) | 36 of 72 |
| V1 flipped, both eras | 14 | 1 of 7 (anecdotal) | 0 | 2 of 13 (15%) | 0 of 14 | 7 of 14 |
| V3 flipped, both eras | 17 | 1 of 9 (anecdotal) | 0 | 2 of 15 (13%) | 0 of 17 | 10 of 17 |
| V2 flipped, both eras | 21 | 1 of 9 (anecdotal) | 0 | 2 of 18 (11%) | 0 of 21 | 10 of 21 |
| Kept routine, both eras | 305 | 43 of 176 (24%) | 3 of 176 | 42 of 263 (16%) | 95 of 304 (31%) | 118 of 304 |
| Already strong, both eras | 129 | 11 of 65 (17%) | 0 of 65 | 13 of 103 (13%) | 35 of 129 (27%) | 69 of 129 |

Single best flipped name: FORM 07-30, +37% in 20 sessions (earlier era). No flipped name reached +50%.

Fast growers with easing growth as a whole (revenue score 2, growth >= 25%; 26 primary + 22 earlier): +20% in 10 sessions on 5 of 19 and 4 of 22. Anecdotal: more of those sat among the names still under 22 after the lift (4 of 12 and 3 of 14) than among the lifted ones (1 of 7 and 1 of 6).

## Plateau check (ADR 0023)

Sweeping the V1 growth cut 15 / 20 / 25 / 30 / 35 / 40 / 50%: primary-era flips 9 / 9 / 8 / 6 / 5 / 4 / 3, would-alert 3 / 3 / 2 / 2 / 2 / 2 / 1. No cut produces a tail (at most 1 name over +20%, at the 15-30% cuts, earlier era). There is no peak to sit on; it is flat at nothing. And the flips are knife-edge: 5 of the 8 primary-era V1 flips land on exactly 22.0, as NTSK does. Cuts under 25% are an upper bound (acceleration unknown also scores 2 there).

## Sector confirmation (primary era, sector rows exist from 08-26)

| Cell (downgraded names) | Names | +20% in 10 sessions | +20% in 20 sessions | Day-0 >= +5% |
|---|---|---|---|---|
| Sector confirmed, fast and easing | 3 | 0 of 1 | 1 of 1 | 0 of 3 |
| Sector confirmed, other | 17 | 0 of 8 | 1 of 2 | 3 of 17 |
| Not confirmed, fast and easing | 23 | 5 of 18 | 3 of 5 | 4 of 23 |
| Not confirmed, other | 120 | 11 of 96 | 3 of 26 | 40 of 120 |

- Of the 8 downgraded names that reached +20% in 20 sessions, 2 had sector confirmation, against 3 of 34 among all measurable ones. On 10 sessions it is 0 of 9 confirmed against 16 of 114 not. No lean either way; every confirmed cell is under 10.
- 10 of the 20 confirmed downgrades sit on one date (11-06), a day when many names gapped — the flag counts other gappers on the board, not news.
- The two horizons disagree (2 of 3 confirmed names ran on 20 sessions, 0 of 9 on 10 sessions), so there is no reading here.
- So: on the stored flag, nothing shows sector confirmation explaining the downgraded names that ran, with or without the revenue axis — but the flag is not sector news, so the operator's point (material sector news is part of the move) is not tested by this.

## V4 — the misfit rows (a finding, not a proposal)

| Name | Growth | Revenue score given | Scorecard | With acceleration treated as unknown |
|---|---|---|---|---|
| FLEX 10-28 | +25% | 1 | 18.4 | 22.9 (passes; would-be score 46.2, no alert) |
| CVCO 10-30 | +18% | 1 | 11.4 | 14.6 |
| SITM 11-06 | +257% | 1 | 18.4 | 25.2 (passes; 43.8, cut by the top-20 shortlist anyway) |
| MKSI 11-06 | +43% | 1 | 14.9 | 19.5 |
| MTSI 11-06 | +63% | 1 | 13.8 | 20.6 |
| CECO 11-11 | +105% | 1 | 10.3 | 17.2 |

- Confirmed in code: `score_axis_1_revenue` returns 1 ("low growth") for +257% when `rev_accel` is not-a-number (`catalyst_rubric.py:78-103`); `_yoy` in `catalyst_rubric_runtime.py` can produce one from a blank newest quarter.
- Inferred, not verified: that these six rows actually carried a not-a-number. All six also have no margin score, and none exists before 10-28.
- No alert would have changed on these six.
- Fork: bug fix (score a not-a-number acceleration through the existing "acceleration unknown" path) or a rule change under CHANGE_PROCESS. Rec: bug fix — the unknown path already exists and is the signed rule; verify the cause on prod first.

## What it means against the goal

- Goal = catch operator-named EPs and big winners. The variants catch neither: 0 named EPs, 0 names over +50%, and the restored names closed up 5% or more on day 0 zero times in 21, against about 3 in 10 for the names left routine.
- The NTSK miss is one name sitting 2 points under the floor. 34 primary-era names sit at 20 or 21; a revenue tweak picks 8 of them, with no sign they are the better ones.
- The wider reading matches the 11-19 study: names the scorecard downgrades reach +20% about as often as names it passes (24% vs 17%). The revenue axis is not where that is decided.

## What the data cannot see

- NTSK, and anything after 11-18.
- Whether NTSK-type moves are driven by news the scorecard has no input for. The 12-02/12-03 cybersecurity item is still not identified (the news corpus is on prod).
- 20-session outcomes for the late-October and November earnings wave (12 of 13 primary-era flips).
- True acceleration values; pass-side axis scores; anything about entries or exits (this is selection only).

## Next step

- Re-run `an_run.py` on a fresh capture once the prod read is allowed (the 10-28 to 11-10 flips will then have 20 sessions, and NTSK its own row). Decide nothing on the revenue axis before that.
- Operator ruling wanted on V4 only (fork and rec above).
- The sector-news question needs the prod news corpus: identify the 12-02/12-03 cybersecurity item, then test dated sector-news days, not the gapper-count flag.
