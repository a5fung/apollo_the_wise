# Quarterly review of the news grades — PRE-REGISTRATION (written 2026-12-28 PT, before the pull)

First run of `catalyst_rubric_quarterly` (protocol: `docs/setups/catalyst_rubric.md` "Quarterly Review Protocol"). His "yes" 12-29 KST to
one read-only pull. Measurement only: any change to a grade, cap or cutoff is his (THE LINE + CHANGE_PROCESS).

**Purpose, in his words of the protocol:** know what we filter and why. Not tuning.

## Already seen (disclosed)
- The composite's cutoff of 22 was tested twice and closed for good 2026-12-07 (`b6_gate_inversion_post_rescale`): names it cut did not
  trade better. **Not re-opened here**; this review reports its counts and does not judge the cutoff.
- 11-10 / 11-19 reads: PASS 2 of 65 vs DOWNGRADE 12 of 164 reached +20% in 5 sessions. General base rate: about 1 alert in 10 reached 5
  daily ranges (#684), 0 of 20 in late August. #333's look today: 5 of 69 since 10-19.
- NOT seen: any outcome by the acting grade over all graded names, or by axis on the full composite range (the pass side is stored only since 09-05).

## Population
- One row per (ticker, day) in `mi_catalyst_tier_shadow`: every name the grader graded, alerted or not, scan days 2026-08-24 (first
  session after the 08-22 rule set) to the last day with the full window behind it. Expected size, a guess: n = 1,000 to 1,800 graded ticker-days before the repeat rule. Holiday 12-25 is dropped.
- A repeat of the same ticker within 21 calendar days of its previous kept row is dropped.
- ⚠ Names dropped BEFORE grading (gap, size, volume, extension) are not in it: this reviews the grades, not the whole scan.
- Composition is printed before any price: rows by month, by grade, alerted share, price and daily-range mix, live_side (`llm` = the corrector
  was not acting). Era lines, shown separately: before / from 2026-10-03 (#692 takeover rules); before / from 2026-12-22 (new grader model).

## The grades
| Name | Column | What it is |
|---|---|---|
| Acting grade | `shadow_tier_last` when `live_side='lattice'`, else `live_quality_last` | the grade the score and filters used. **Judged** |
| Model's own grade | `live_quality_last` | before the corrector; reported |
| Judge's grade | `mi_ep_alerts.judge_grade` | alerts only; reported |
| Fundamentals composite + axes 1-6 | audit rows `catalyst_rubric_passed` and `catalyst_earnings_revenue_weak_downgrade` | earnings names only |

`mna` and ungraded rows are their own lines, never merged into a grade.

## Outcome
- **Big winner (judged):** in sessions +1..+15 the high reaches the graded day's close + 5 average daily ranges (20 prior bars, at least 10). Same
  definition as #684 and #333. Split rows and bad prints handled as in `_333_step0_1130/analyze.py`; exclusions listed by name.
- Reported, not judged: best high within 21 sessions in % and in daily ranges (the protocol's measure), +20% and +50% shares, the same from the
  graded day's OPEN, worst low within 21 sessions.

## Questions and pass marks (frozen)
| # | Question | Reads YES | Reads NO | Else |
|---|---|---|---|---|
| 1 | Does the acting grade put the winners on top? (game_changer + strong vs routine + weak) | lift >= 1.5 and one-sided Fisher p < 0.05 | at least 100 names a side, 30 winners in all, lift <= 1.0 | CAN'T TELL |
| 2 | Is game_changer better than strong? | lift >= 1.5, p < 0.05 | at least 100 a side, 30 winners, lift <= 1.0 | CAN'T TELL |
| 3 | Does the corrector help? Names it moved UP vs names left at the same model grade; names it moved DOWN likewise | direction right, p < 0.05 | direction wrong, p < 0.05 | CAN'T TELL |
| 4 | Does any single axis (1-6) sort the best high in daily ranges? Spearman, n >= 30 | \|rho\| >= 0.20 and p < 0.05 after Benjamini-Hochberg over the 6 | n >= 100 and \|rho\| < 0.10 | CAN'T TELL |

- Q1 is also shown with the best ISO week removed and inside each daily-range tercile (a grade that only picks wild stocks would show there).
  If the YES dies in either, it is reported as "yes, but it leans on ...", not a clean YES.
- What a working grade reads (made-up rates, 3,000 draws): with 300 to 500 names on top, 5-6% winners below and a true 1.5x or 2x lift, the NO line fires at the rates in `scripts/probes/_rubric_q4_1229/calibration.txt`.
- Four questions at p < 0.05: about 1 in 5 that some YES is luck. A YES is a lead for him, never a change.
- **Names, not scores (protocol 3 and 4):** every game_changer that failed (best high under 1 daily range in 21 sessions) and every
  routine / weak name that became a big winner, listed with the stored reason. No verdict on any single name.
- Coverage: share of earnings names where each axis was scored; share of graded names with no news text (`grounded_len` 0).
- Drift candidates (protocol 6): only an axis band or grade with n >= 30, and only named as "worth a backtest".

## Checks before any figure is quoted
1. Every alert since 08-24 with a live source appears in the graded table; misses listed.
2. Big-winner outcomes for the names shared with today's #333 pull must match that script's outcomes exactly.
3. A second, independent script written from this page alone reproduces every judged count.

## Regime
All of it sits in the bear phase he called in November plus the weeks before it. A read here is a read on this market.

## What this does not answer
- Whether the names dropped BEFORE grading held winners (size, volume, gap and extension filters).
- Whether trading a grade makes money: no entry, stop or exit is applied, only how far the stock went.
- Whether the composite's cutoff of 22 is right (closed 2026-12-07), or how the new grader model of 12-22 grades (too few settled days).
- What a grade would read in a healthy market.
