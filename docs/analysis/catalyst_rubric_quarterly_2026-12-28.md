# Quarterly review of the news grades — result (2026-12-28 PT)

First run of `catalyst_rubric_quarterly`. Marks were frozen first: `catalyst_rubric_quarterly_prereg_2026-12-28.md`.

## Verdict
- **The grades do not visibly sort the big winners, and this quarter is too small to say they do nothing.** Names we graded
  game_changer or strong became big winners 26 of 258 times (10.1%); names graded routine 43 of 463 (9.3%).
- **The first three questions read CAN'T TELL. The fourth can only be read on half its range, where no single score sorts winners. Nothing reads YES. Nothing is worth a backtest. Keep the grades as they are; look again next quarter.**
- One recording gap must close first, or question 4 will be unanswerable again: the fundamentals scores of names that PASS are saved empty.

| # | Question | Winners, graded higher or moved | Winners, the other side | Lift, chance p | Reads |
|---|---|---|---|---|---|
| 1 | Does the grade put the winners on top? | 26 of n = 258 (10.1%) | 43 of n = 463 (9.3%) | 1.09x, p 0.41 | **CAN'T TELL** |
| 2 | Is game_changer better than strong? | 0 of n = 22 | 26 of n = 236 (11.0%) | 0x, p 1.00 | **CAN'T TELL** (a NO needs 100 a side) |
| 3 up | Do names the corrector moved up do better? | 4 of n = 66 (6.1%) | 64 of n = 622 (10.3%) | 0.64x, p 0.88 | **CAN'T TELL** |
| 3 down | Do names it moved down do worse? | 1 of n = 14 | 0 of n = 19 | none, p 1.00 | **CAN'T TELL** |
| 4 | Does any one fundamentals axis sort the best high? | names the check cut only, n = 115 to 161 per axis | no saved scores for names that passed | rank correlation −0.08 to +0.10 | **Frozen line on the rows that exist: NO on axes 1, 3, 4, 5, 6, CAN'T TELL on axis 2. Over the full range it was written for: CAN'T TELL on all six** |

Lift = winner rate on the first side over the second. In 3, names are compared only inside the same stored model grade.

## The decision it serves
Whether to leave the news grades alone, or name something worth a backtest. The protocol's purpose: "know deeply what we filter and
why", not tuning. Any change to a grade, cap or cutoff is his (THE LINE + CHANGE_PROCESS). Nothing was changed.

## Method and population
- **Population:** one row per stock and day in `mi_catalyst_tier_shadow`, scan days 2026-08-24 to 12-04 (the last day with 15 later sessions).
- **Count:** 985 graded rows, less 8 on the 12-25 holiday and 128 repeats within 21 days, leaves 849. Of those 736 (635 tickers) have 15 later sessions and are judged; 644 have 21.
- **Big winner:** within 15 sessions the high reaches the graded day's close plus 5 average daily ranges. 69 of 736 did (9.4%).
- **Who acted:** the corrector was live on every row, so the acting grade is always its grade.

| Acting grade | n judged | Alerted | Big winners | Reached +20% in 21 sessions | Median daily range | Median dollars traded a day |
|---|---|---|---|---|---|---|
| game_changer | 22 | 21 | 0 (0.0%) | 4 of 22 (18.2%) | 4.6% | $102M |
| strong | 236 | 66 | 26 (11.0%) | 47 of 206 (22.8%) | 5.3% | $59M |
| routine | 463 | 2 | 43 (9.3%) | 88 of 401 (21.9%) | 4.7% | $43M |
| mna | 15 | 0 | 0 (0.0%) | 0 of 15 | 5.2% | $46M |

**Reported, not judged: 21 sessions, medians and counts**

| Acting grade | n | Best high after the close | +20% | +50% | Best high from the graded day's open | +20% | +50% | Worst low |
|---|---|---|---|---|---|---|---|---|
| game_changer | 22 | +8.1%, 1.5 ranges | 4 | 0 | +9.5% | 6 | 1 | −16.5% |
| strong | 206 | +8.8%, 1.9 ranges | 47 | 6 | +11.6% | 56 | 8 | −14.8% |
| routine | 401 | +9.2%, 2.1 ranges | 88 | 8 | +12.5% | 111 | 8 | −12.6% |
| mna | 15 | +2.5%, 0.5 ranges | 0 | 0 | +1.7% | 2 | 0 | −3.5% |

By the stored model grade, big winners: game_changer 1 of 33, strong 21 of 162, routine 47 of 526 (that column is overwritten by later rules, see question 3).
Rows by month, August to December: 36, 134, 199, 308, 59.

**Three traits to know before reading any figure**
1. **The news grader changed inside the window, and the frozen page missed it.** It moved to Sonnet 5.5 on the evening of 09-28 (`docs/HANDOFF.md`, 2026-09-28 close).
   Among names with no fundamentals check, its routine share was 58 of 127 (46%) up to 09-28 and 422 of 523 (81%) from 09-29 to 12-21. The timing fits; no
   same-news regrade was run, so the cause is not proven. The grading prompt changed again for the 12-04 scan (only 14 judged names).
2. **The graded gap is often not the opening gap.** 214 of the 721 names in question 1 opened less than 5% up. 92 of them were first graded before the open, so their
   gap faded; 122 were first graded after it, so they ran up during the morning.
3. **Wins come in clumps.** 69 winners fall on 40 days; 29 of them on just 7 days. Five are IT-services stocks on one day (10-01). The week of 10-26 holds 16.

## Question 1, attacked
| Cut (not judged) | Top | Routine | Lift |
|---|---|---|---|
| Best week out (10-26) | 21 of 227 | 32 of 399 | 1.15x |
| Calm / middle / wild stocks | 9 of 71 / 11 of 94 / 6 of 93 | 17 of 169 / 16 of 146 / 10 of 148 | 1.26x / 1.07x / 0.95x |
| Small / middle / large by dollars traded | 8 of 73 / 6 of 94 / 12 of 91 | 13 of 167 / 17 of 146 / 13 of 150 | 1.41x / 0.55x / 1.52x |
| Old grader, to 09-28 | 10 of 79 | 7 of 69 | 1.25x |
| New grader, 09-29 to 12-04 | 16 of 179 | 36 of 394 | 0.98x |
| Before / from the takeover rules (10-03) | 11 of 85 / 15 of 173 | 12 of 93 / 31 of 370 | 1.00x / 1.03x |
| First grade of the day, not the last | 24 of 257 | 45 of 461 | 0.96x |
| Names the fundamentals check cut left out | 25 of 250 | 29 of 277 | 0.96x |

- **It sits next to the NO line.** NO needs a lift of 1.0 or less; it reads 1.09. Three rows here would read NO: the new grader, the first grade of the day, and the one without fundamentals cuts. The frozen reading is the last grade, so it stays CAN'T TELL.
- **Not one week, month or era.** Leaving out any single week gives 0.93x to 1.16x. By month, August to November: 2.12x, 1.39x, 0.61x, 1.11x; December had no routine winner (2 of 20 against 0 of 39).
- **The grade does not pick wilder or smaller stocks.** Higher grades trade more dollars a day, and their daily ranges are close to routine's.
- **What can be ruled out:** a grade that doubles the winner rate is unlikely (resampling whole days: 0.62x to 1.95x). One that adds half again is not ruled out.
- **Seen by accident, not a finding:** among names that opened less than 5% up, the higher grades won 10 of 55 against 5 of 159; among the rest it ran the other way (16 of 203 against 38 of 304).
  The split was made after the outcomes were known, one of about twenty cuts. It would need freezing in advance next quarter.

## Question 3: it does not compare like with like
- The stored "model's own grade" is not the model's first answer. Four later rules overwrite it:
  - the fundamentals check writes routine;
  - the earnings-day boost writes strong over routine;
  - two wording checks lower it.
- **The fundamentals check made 186 of the 463 routines** the moved-up names are compared with. Without them: 4 of 63 against 29 of 277, still CAN'T TELL.
- The boost's reach cannot be counted; its records were not in the pull. At least three stored strongs carry words that say routine or "no fresh catalyst" (PENG 10-07, PUMP 10-28, COHR 11-06).
- The corrector only moves up names whose news reads like a sector move, so they differ from the ones left alone.
- A downgrade does not always stand: 8 judged names with one ended strong (6 lifted again by the corrector, 2 restored on a later pass).

## Question 4: only half the range was saved
All 74 "passed" records hold an empty axis set. `ep_detector.py` near line 6139 asks for `axes_scored`, which `catalyst_rubric.py` never returns.
So only names the check CUT (composite under 22) can be read. No axis reads YES there. Cutting on the composite squeezes the axes together, so a flat axis here does not mean a flat axis overall.

| Axis | n | Rank correlation with best 21-session high | Frozen line, cut names only | Scored, of 172 names with axes | Floor, of all 274 earnings names |
|---|---|---|---|---|---|
| 1 revenue | 161 | +0.09 | NO | 100% | 63% |
| 2 EPS | 147 | +0.10 | CAN'T TELL | 91% | 57% |
| 3 margins | 149 | −0.03 | NO | 93% | 58% |
| 4 beat vs consensus | 141 | +0.09 | NO | 87% | 55% |
| 5 guidance | 115 | −0.08 | NO | 72% | 45% |
| 6 inflection bonus | 161 | −0.08 | NO | 100% | 63% |

- Every p is 0.47 or higher after the correction for six tests.
- Composite counts only (the cutoff of 22 is closed): 30+ 0 winners of n = 3; 22 to 29.9 6 of 58; 14 to 21.9 10 of 116; under 14 4 of 56.
- No graded name lacked news text (0 of 736).

## Names
**game_changer that failed** (best high under 1 daily range in 21 sessions), 7 of 22, all alerted:

| Name | Day | Best after the close | The news |
|---|---|---|---|
| CHRN | 08-27 | +8.9% | 50-megawatt AI compute deal with Microsoft |
| ROIV | 09-08 | +1.9% | positive Phase 2 lung-disease data |
| DFTX | 09-14 | +0.5% | FDA breakthrough status, six days old |
| SRRK | 09-14 | −0.2% | FDA approval, ahead of the date |
| AKAM | 09-25 | +1.0% | $11.6B AI capacity deal with Anthropic |
| GMAB | 10-28 | +3.0% | Phase 3 cancer trial met both goals |
| AEHR | 11-03 | +5.0% | record revenue, outlook raised |

GMAB and AEHR ran 28% and 14% from open to close on the graded day, which this measure does not count.

**routine that became a big winner**, top 12 of 43 by daily ranges (none of the 12 was cut by the fundamentals check; 14 of the 43 were):

| Name | Day | Best in 15 sessions | Stored reason, short |
|---|---|---|---|
| SLS | 11-13 | +217% | earnings only; trial result still to come (it jumped on 11-17) |
| IQMX | 11-27 | +106% | customer order under 1% of its size |
| SECZ | 09-17 | +90% | sentiment, no dated company news |
| GRAL | 09-21 | +54% | waiting for an FDA panel |
| FER | 10-27 | +16% | payment-schedule clarification |
| DFH | 10-15 | +58% | credit line; deal vote already expected |
| UMC | 08-28 | +30% | convertible bond approval |
| INFY | 10-01 | +17% | small partnerships, sector rebound |
| WEN | 10-28 | +27% | only price-target cuts |
| PNR | 10-27 | +17% | sales down, guidance only repeated |
| PRKS | 11-02 | +32% | no fresh news found |
| CTSH | 10-01 | +21% | no fresh news found |

All 50 with stored reasons: `scripts/probes/_rubric_q4_1229/rec/names.tsv`. No verdict on any single name.

**The judge's grade, alerts only (reported, not judged):** big winners game_changer 1 of 21, strong 4 of 38, routine 3 of 27. Reached +20% in 21 sessions: 2 of 21, 9 of 36, 12 of 24.

## Checks
- **His labelled EPs:** n = 2 in the graded table, too few for any conclusion. PENG 10-07 was strong (its stored words say routine) and reached 2.1 ranges. ONT 11-05 was
  routine and reached 4.7 ranges (+26%), just short of a big winner. CHPT 09-03 was dropped before grading.
- **Alerts:** all 117 live alerts since 08-24 have a graded row, with the same grade.
- **Outcomes:** 117 names are shared with today's #333 run; 108 have an outcome and match exactly, 9 are too recent in both.
- **Three scripts agree:** two analysts' files match on all 849 rows (membership, grades, outcomes, winners); a third count from the raw dump gives the same counts, correlations and n. The combined p in question 3 and the six-test p in question 4 are the analysts' (they agree).
- **Hand-check of 16 against the daily bars:** 8 winners (SLS, IQMX, SECZ, GRAL, EPAM, SMP, APOG, ORKA) and 8 non-winners (CAPR, BUUU, SNDK, LU, FCN, AMAT, GMAB, ROIV); all right.
- **One winner is a rebound, not a run:** RMIX 11-13 closed the graded day down 37%, and its best high stayed under the prior close. It counts by the frozen rule; without it question 1 reads 1.11x.
- **No winner rests on a split or a bad print.** The two unlisted halvings (XP 10-26, CAPR 11-23) would not be winners even if they were missed splits.

**What differed between the two analysts, settled from the dump and the code**

| Item | One | Other | Settled |
|---|---|---|---|
| Grade stored with a fundamentals cut | the model's grade | the acting grade after the corrector | acting grade (code). So "model grade with the cut undone" is not the model's grade and is not quoted here |
| Earnings names | 267 of 849 kept rows, with a pass or cut record | 274 of 736 judged rows, 19 of them with neither | 274, on the judged rows. The other reading gives axis 1 a 67% floor, not 63% |
| Pass records | 70 | 74 | both right: 74 in all, 70 on graded non-holiday rows, 61 judged |
| Median price | $25 | $28 | close before the day against close on the day |
| Why routine rose in October | not raised | not explained | it coincides with the 09-28 grader change (above) |

## Readings chosen where the page was open
- **Question 4 is shown both ways.** Literal: the frozen line on the rows that exist (five NO, one CAN'T TELL). As intended, over the full composite range: CAN'T TELL.
- The 09-28 grader line was added after outcomes were seen. It is context, not a judged split.
- "Full window" = 15 sessions for judged questions. At 21: 24 of 228 against 40 of 401, 1.06x, same verdict.
- Exactly 21 days later counts as a repeat. If not, 1.08x; with no repeat rule, 1.02x. Same verdict.
- Question 3 is ruled up and down apart, inside each stored model grade. Crude pooling reads 0.59x up, same verdict.
- Question 4 uses the 21-session high; 15 sessions gives the same six labels. It is scoped to cut names because the rest was never saved.
- Kept with short windows: GRAL (14 of 15 bars, a winner) and CCXI (1 bar, mna). Without GRAL question 1 also reads 1.11x.
- "Weak" never occurs as an acting grade, so the lower side is routine only.
- Drift candidates: the page asks for n of at least 30 and gives no other rule. None stood out, none is named.

## What this does not answer
- Whether names dropped BEFORE grading (size, volume, gap, extension) held winners.
- Whether trading a grade makes money: no entry, stop or exit is applied.
- Why 2026-09-10 has no graded row, alert or fundamentals record at all, though the market was open.
- 27 fundamentals records from 10-15 on have no graded row. The code fits the small-cap paper lane, which discards its graded rows; not proven from the pull.
- How the current grader (since 12-22) grades: none of its names has settled.
- Whether the axes work above composite 22, or whether that cutoff is right (closed 2026-12-07).
- How the grades read in a healthy market: all of this sits in the November bear phase or the weeks before it.

## What next
| Item | Call |
|---|---|
| The grades, the corrector and the fundamentals check | **Keep** |
| Anything to backtest | **None** |
| Does the grade sort winners; game_changer at 0 of 22; the corrector | **Look again next quarter**, with the grader changes of 09-28 and 12-22 as era lines |
| The six axes | **Look again next quarter**, readable only if passed names' scores are being saved by then |
