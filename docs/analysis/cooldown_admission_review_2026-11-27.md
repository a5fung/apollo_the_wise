# Should the 60-day EP cooldown let some blocked names through? — first + second read (2026-11-27)

**Second-read verdict (q2, same day): still keep the cooldown, no rule now — but the low run-up
lead survived its decisive control.** Cut the same way, live alerts barely separate (about 3
points against 12, rank correlation +0.02 against −0.23), so on this evidence it is NOT a general
EP-ranking trait (the difference is borderline: one interval touches zero). It looks specific to blocked re-fires, most likely because a blocked name's 50-session run-up
contains the prior EP's own move. Era B, the November bear cohort and a stopped replay are still
open, so it stays a hypothesis. Details: §Second read (q2).

**First-read verdict: keep the cooldown as it is. One factor separates, but not where the decision is made.**
Names that had NOT already run up over the prior 50 sessions did better than names that had. The
gap holds across every threshold (on the pooled population), month-adjusted, on the tradeable subset, with the biggest names
removed, and in a ticker-clustered bootstrap — but NOT in era B (from 08-27), where the median edge is ~1 point on a 7-name remainder and the 0% cut inverts. The "13 vs 3" closers are ticker-days (10 distinct tickers on the ≤25% side). It **fails three tests that matter**:

- In the current admission era (since 08-27) the remainder is n=7, and at the strictest cut the
  result inverts.
- It moves the 20-day close tail (13 vs 3 names at +20%) but not the peak tail (6 vs 6 names
  peaking at +50%).
- Every cohort loses money in absolute terms on an unstopped 20-day hold.

It is a **hypothesis**, found after the fact across about 12 factors, so no admission rule follows
from it. Gap ≥15%, the discriminator the 07-26 read found, **did not replicate**.

Regime tag: **Nov 2026 bear / correction phase.** None of the November blocks (44 ticker-days)
have a 20-day outcome yet, so this read cannot see the current tape. Nothing here says the EP setup
is dead.

⚖ **THE LINE.** Any admission rule is a detection-criterion change on the money path. It needs
CHANGE_PROCESS, the EP SSoT, his sign-off and shadow-first. This document recommends; nothing was
changed.

---

## The question

From `data_gated_reviews.yaml::cooldown_admission_unassumed` (operator 2026-07-26): *should the
60-day EP cooldown admit some suppressed candidates, and if so on WHAT criterion?* Deliberately
unassumed. The 07-26 read found that the shipped re-setup label (≥10 days since the prior alert
plus a gap ≥15%) steered toward the worst bucket, and that gap ≥15% looked like it separated on
n=24.

- **Decision served:** admit a defined subset of cooldown-blocked candidates, or not.
- **What would change it:** a subset defined in advance that beats the suppressed remainder on
  BOTH mean and median (the review's ship bar), with the tail no worse, and holding in the current
  admission era.
- **What would make this wrong:** a population defect (wrong rows), a market-timing confound (the
  factor just marks a month), or a factor that is generic to all gappers rather than specific to
  cooldown blocks.

## Method and population

**Population:** `mi_ep_scan_log WHERE filter_reason ILIKE 'EP cooldown%'`.

| | count |
|---|---|
| scan rows (one per 5-min tick) | 2,102 |
| distinct ticker-days (**the unit**) | 201, 116 tickers, 2026-04-20 → 2026-11-27 |
| with a 20-session outcome (scan_date ≤ 10-21) | 156 (ELPW 05-05 dropped: reverse-split artifact, open 4,500% over prev close) |
| of those, with a 50-session run-up computable | 151 |
| no 20-day outcome yet | 44, all November (the bear-phase cohort, unmeasured) |
| with a LIVE prior alert found in the 60-day window | 147 of 201 |
| no live prior alert found | 54, all ≤ 06-29 (see limits) |
| admission era A (< 08-27) / B (≥ 08-27), with outcomes | 125 / 31 |
| gapped ≥9% at the open (plausibly tradeable) | 63 of 156 |

- **Monthly blocks** (all / gap ≥15%): Apr 7/0 · May 45/20 · Jun 46/15 · Jul 15/6 · Aug 13/3 ·
  Sep 24/1 · Oct 7/1 · Nov 44/12.
- **Composition:** clustered by ticker (AEHR 9, VCX 6, SHAZ/BE/COHR 5 each).
- **Prior alert:** traded (filled/closed) in 28 of the 201; 17 of the 156 with outcomes (14 lost, 3 won).
- **Cooldown rule read from code** (`ep_detector.py:279, 7023-7080`): `EP_COOLDOWN_DAYS = 60` on
  any live prior alert. Bypassed only by gap ≥15% on an earnings day. It runs after the gap floor
  and pre-market volume gates and before the extension cap.

**Measurement — a RETURNS JOIN, not a pipeline replay (mandatory caveat).** Features are per
ticker-day: the max gap across ticks, the first tick time and the logged fields. Outcomes come from
`mi_daily_closes`:

- `r5`, `r20` = close 5 or 20 sessions after day 0, measured against the **day-0 open** (the
  nearest daily proxy for an ORB entry).
- `peak20` = highest high over the 20 sessions from day 0, against the open.
- `run-up50` = prev close against the close 50 sessions earlier. This is a variable I built,
  **not** the system's `extension_pct` (prev close against the 5-day min), which is logged on only
  31 rows with outcomes.

These are the STOCK's moves with **no stop and no grading**. They do not say whether the name
would have scored, graded HIGH, filled at the ORB or been stopped. A stop clips the losers this
table counts at −20% to −40%. **Any cost or benefit claim needs a pipeline replay.**

Tests: every factor as Spearman against r20 and peak20, plus a bucket table with the tail first. The
one factor that separated was then put through a threshold sweep, a time split (H1 04-20→06-17,
H2 06-18→10-21), an admission-era split, month-demeaned returns, the open-gap ≥9% subset, a
drop-one-ticker check, first-block-per-ticker and a ticker-clustered bootstrap. Files:
`scripts/probes/_cooldown_review_1127/q0_schema.*`, `q1_population.*`.

## Results

### Whole population (n=156, 20-session outcome)

| mean r20 | median r20 | mean r5 | median r5 | peaked ≥+20% | peaked ≥+50% | closed ≥+20% at 20d |
|---|---|---|---|---|---|---|
| −12.5% | −15.4% | −0.1% | −1.8% | 40% (62) | 10% (15) | 10% (16) |

The blocked pool loses on average over 20 sessions in both eras (A −12.3% / B −13.4% mean). Only
July (n=15) was positive. Era B has **no** name peaking at +50%.

### Every factor, ranked against the 20-day close (Spearman ρ, permutation p)

| factor | n | ρ vs r20 | ρ vs peak20 | separates? |
|---|---|---|---|---|
| **50-session run-up** | 151 | **−0.23 (p<0.001)** | +0.05 | **yes on the close, not on the peak** |
| gap (max tick) | 156 | +0.03 | +0.12 | no |
| gap at the open | 156 | −0.06 | −0.13 | no |
| days since the prior alert | 103 | +0.03 | −0.19 (p=0.05) | no on r20; the shortest gaps peak higher |
| logged extension (5-day) | 31 | −0.04 | +0.06 | untestable (n=31, none peaked +50%) |
| pre-market RVOL | 146 | 0.00 | −0.13 | no |
| scan-tick RVOL | 156 | +0.02 | +0.13 | no |
| ADV (log) | 149 | −0.12 | −0.11 | no (smaller names lean better, p=0.15) |
| price | 156 | −0.12 | −0.04 | no |
| ticks blocked that morning | 156 | −0.12 | −0.19 (p=0.02) | weak; more ticks peak lower |
| rank by gap | 149 | −0.07 | +0.11 | no |
| prior alert's catalyst grade | 156 | — | — | no: game_changer −9.2/−14.2, strong −13.3/−15.4, routine −13.6/−15.5 (mean/median r20) |
| prior alert traded? | 156 | — | — | traded n=17: −17.4/−15.3, **0 peaked +50%**, 1 closed +20%; not traded n=139 (= 61 with a live prior alert not traded + the 54 with no live prior alert + the rest; the trade join has no account_mode filter, so paper and live are mixed): −11.9/−15.4, 15 / 15 |
| market cap | 0 | — | — | null on every row |
| regime / current catalyst / earnings day | — | — | — | regime: see §Second read; catalyst, 3-month change, float: **null on every blocked row** (q2 b); earnings day: not observable |
| day-0 open→close | 156 | +0.22 | +0.55 | excluded: not known at scan time (this is the entry/exit layer) |

- The prior-traded result replicates 07-26: a re-fire on a name already held has never produced a
  big peak (0 of 17).
- **Gap ≥15% did not replicate:** n=45 at −10.3% / −14.0% against n=111 at −13.4% / −16.0%. It
  is slightly better pooled, and its H2 median inverts (−20.6% vs −15.8%).

### The one factor that separated: 50-session run-up ≤25% vs >25%

| cut | n | mean r20 | median r20 | closed ≥+20% | peaked ≥+50% | mean r5 | median r5 |
|---|---|---|---|---|---|---|---|
| **run-up ≤25%** (based / pulled back) | 64 | **−5.3%** | **−8.9%** | **13** | 6 | +0.5% | −1.8% |
| run-up >25% (already extended) | 87 | −17.3% | −20.8% | 3 | 6 | −1.6% | −2.3% |

All robustness rows below use the same 151 rows. Three of the 15 big peaks (VCX 05-06/07/08)
have no 50-session history, which is why the peak split reads 6 vs 6 rather than 15 in total.

| robustness check | admit cohort (mean / median) | remainder (mean / median) | holds? |
|---|---|---|---|
| time split H1 | n=17: +1.0 / +1.1 | n=53: −15.4 / −19.8 | yes |
| time split H2 | n=47: −7.6 / −11.8 | n=34: −20.3 / −21.8 | yes |
| month-demeaned r20 | +6.0 / +4.4 | −4.4 / −4.9 | yes (6 of 7 months on mean; August inverts) |
| gapped ≥9% at the open | n=24: −6.2 / −10.1 | n=35: −20.5 / −23.2 | yes |
| real live prior alert only | n=51: −6.1 / −11.8 | n=52: −18.1 / −19.3 | yes |
| first block per ticker | n=43: −7.7 / −9.2 | n=55: −12.3 / −13.6 | yes, smaller |
| drop AEHR / TE / ALOY | −6.8/−10.0 · −6.5/−10.8 · −6.1/−9.2 | −17.2/−20.7 · −17.3/−21.0 · −17.0/−20.6 | yes |
| ticker-clustered bootstrap (2,000) | mean diff 90% CI +4.0 to +19.4; median diff +1.5 to +23.5 | | both >0 in 97% of draws |
| threshold sweep (0 / 10 / 40 / 60 %) | −5.3/−10.8 · −6.8/−10.9 · −7.1/−10.8 · −8.4/−11.5 | −14.4/−16.4 · −14.6/−16.9 · −18.7/−22.9 · −19.9/−22.9 | yes at every cut |
| **admission era A (< 08-27)** | n=40: −1.3 / +0.4 | n=80: −17.2 / −21.3 | yes |
| **admission era B (≥ 08-27)** | n=24: −11.9 / −14.4 | **n=7**: −18.6 / −15.5 | barely; remainder too small |
| era B at run-up ≤0% | n=15: −19.4 / −21.2 | n=16: −7.7 / −8.2 | **inverts** |

**The winners each cut would never catch:**

- **A cohort of run-up ≤25% misses** the biggest peaks: HQ +137%, FCEL +88%, WYFI +58%, HIMX +63% and FLY +61%
  all ran up 60-160% first. Of the ≥+20% closers it misses only HIMX (+30%), CMPS (+22%) and PGY
  (+29%, run-up 26%).
- **A cohort of run-up >25% misses** most of the names that held (all of these ran up ≤25%): ALOY +49%, AEHR ×3 (+48%, +34%, +26%), SHAZ
  +30%, TE ×2 (+29%), IREN +25%, BTDR +27%, DRTS +43% and LIND +26%.

## What separates winners

- **Only one thing, and only for the 20-day close:** whether the name had already run up a lot over
  the prior 50 sessions. Names that were based or pulled back held their gap more often. Names
  already up >60% produced **zero** of the 16 closes ≥+20%.
- **Nothing separates the peak tail** (the +50% spikes), which is what the 07-26 trigger list
  (FCEL, AEHR, SLS) was ranked on. Those spikes sit about equally on both sides and mostly give the
  move back by day 20.
- **Nothing else tested separates:** gap size, days since the prior alert, volume, size, price or
  the prior alert's grade.
- **This is the review's original "is it still extended" idea,** measured on a 50-session window
  rather than the system's 5-day one. That makes it a lead the data named, but also a hypothesis
  the 07-26 framing already held, so treat it with the same suspicion.

## Recommendation against the goal

**Goal:** catch the rare EP tail winner without admitting a pool that loses.

**Rec: no admission rule now. Keep the cooldown, and treat "low 50-session run-up" as the leading
hypothesis for a re-read.** Three reasons:

- It clears the literal ship bar (beats the remainder on both mean and median, pooled and in both
  eras), but it is unproven in era B, where the remainder is n=7 and the ≤0% cut inverts.
- It moves the close tail but not the peak tail.
- Every cohort is negative on an unstopped hold, so a returns join cannot say whether admitting 64
  more names a half-year would pay after stops.

| option | what it buys | what it costs | verdict |
|---|---|---|---|
| keep the cooldown as is | no added losers (pool −12.5% mean on 20d) | misses ~13 names a half-year that closed ≥+20% (in the low run-up cut) | **recommended for now** |
| admit run-up ≤25% (about 64 per half-year) | 13 of 16 durable 20d winners | 64 more alerts: five slots, grading budget, a cohort still −5.3% mean unstopped | not yet: era B unproven, needs a replay |
| admit gap ≥15% (the 07-26 lead) | 6 of 15 big peaks | n=45, separation gone | **reject**: did not replicate |
| admit on days since the prior alert (#170's ≥10d) | nothing | steers toward worse names again | **reject**: no separation, consistent with 07-26 |
| never re-fire a name already traded | nothing lost (0 of 17 big peaks) | none | consistent with today's rule; no change needed |

**Next steps (all $0):**

1. ~~Run `q2_factors_control.sql`~~ — **done 2026-11-27, see §Second read (q2).** The control
   passed (the factor is cooldown-specific); regime and market adjustment did not break it.
2. **Re-read once the November cohort matures,** about 12-22 for the 11-23 cluster. That gives the
   first bear-phase cut and grows era B past n=7 on the remainder.
   - Test **run since the prior alert** alongside the 50-session run-up at that re-read (q2 shows
     it carries the same signal; >25% since the prior alert had zero 20-day closers in 14).
3. **If both hold, run a pipeline replay** on the run-up ≤25% blocks (would they have scored,
   graded HIGH, filled at the ORB, and what R under today's `entry − 2R` stop). That replay is the
   only evidence that could carry a shadow proposal to him.

## Second read (q2) — 2026-11-27

**Population:** the same 156 blocked ticker-days (151 with a run-up) from q1, joined to
`scripts/probes/_cooldown_review_1127/q2_factors_control.out`. **Control** = q2(e): every
`mi_ep_alerts` row with `source = 'live'` (or null), alert dates 2026-04-20 → 2026-11-27. The
table holds **no live alert before 2026-05-11**, so the control actually runs 05-11 → 11-24: 365
rows, 314 with a 20-session outcome, 310 with a run-up. Same measures as q1 (`r20` from the day-0
open, `run-up50` = prev close against the close 50 sessions earlier), same 25% cut, no stop.
Analysis ($0, local): `q2_analysis.py` → `q2_analysis.out` in the same folder.

### 1. The decisive control: does low run-up separate ordinary live alerts too?

| cohort | n | mean r20 | median r20 | closed ≥+20% | peaked ≥+50% |
|---|---|---|---|---|---|
| **blocked, from 05-11 (window-matched), run-up ≤25%** | 60 | −6.0% | −10.9% | 13 (22%) | 6 (10%) |
| blocked, from 05-11, run-up >25% | 78 | −19.0% | −21.3% | 1 (1%) | 4 (5%) |
| blocked, all dates, run-up ≤25% (first read) | 64 | −5.3% | −8.9% | 13 (20%) | 6 (9%) |
| blocked, all dates, run-up >25% (first read) | 87 | −17.3% | −20.8% | 3 (3%) | 6 (7%) |
| **live alerts, run-up ≤25%** | 239 | −2.4% | −4.9% | 32 (13%) | 12 (5%) |
| **live alerts, run-up >25%** | 71 | −5.3% | −7.2% | 7 (10%) | 7 (10%) |
| live alerts excluding every ticker ever blocked, ≤25% / >25% | 178 / 48 | −4.0 / −4.6 | −5.1 / −8.6 | 20 / 4 | 4 / 4 |

| gap between the two sides (≤25% minus >25%) | n | mean | median | rank correlation run-up vs r20 |
|---|---|---|---|---|
| blocked, window-matched | 138 | **+13.0 pts** | **+10.4 pts** | — |
| blocked, all dates | 151 | +12.0 pts | +11.9 pts | −0.23 |
| live alerts | 310 | **+2.8 pts** | **+2.4 pts** | **+0.02** |
| live alerts, ticker-clustered bootstrap 90% CI (n=310) | 310 | −2.7 to +7.9 | −3.9 to +9.6 | — |
| blocked minus live (difference of the gaps), 90% CI, window-matched (n=138 vs 310) | 448 | **+1.1 to +19.1** (above zero in 97% of draws) | — | — |
| same, all dates (n=151 vs 310) | 461 | −0.1 to +18.3 (95%) | −3.0 to +21.8 | — |

- **Plain answer: low run-up does NOT separate live alerts by a similar margin.** It is not a
  general EP-ranking trait on this evidence; it is specific to cooldown-blocked re-fires.
- **Likely why:** for a blocked name the 50-session window usually contains the prior EP itself.
  Median run-up is 34% for blocked names against 3% for live alerts. A high reading on a blocked
  name mostly means "the last EP already moved".
- **Run since the prior alert carries the same signal** (n=103 with a live prior): ≤10% gives
  −9.5% / −13.9% with 12 closers ≥+20%; >10% gives −18.9% / −19.8% with 1; >25% (n=14) has zero
  closers and zero +50% peaks.
- **The admit side is worse than an ordinary live alert:** about 3 points on the mean and 6 on the
  median (−6.0% / −10.9% against live −3.2% / −5.1% overall, n=314). The high run-up side is far worse than anything live.
- **Limits on the control, which stop this upgrading the verdict:**
  - The control is alerts that passed scoring and the extension cap (which runs after the
    cooldown), so it is range-restricted; it is not "every gapper at the cooldown stage".
  - The difference of the gaps is borderline: the all-dates interval touches zero.
  - Live alerts do separate at the extremes (>40%: −8.2% / −10.3%, n=44; >60%: −8.2% / −15.1%,
    n=29) and in the Choppy regime, so very extended names are weak everywhere.
  - In era B the live-alert split inverts too (≤25% n=42: −8.3% / −10.9%; >25% n=8: −6.3% / −3.8%).

### 2. Market-adjusted and month-demeaned

| measure | admit run-up ≤25% (mean / median) | remainder >25% (mean / median) | holds? |
|---|---|---|---|
| blocked, minus SPY over the same 20 sessions (n=64 / 87) | −5.8 / −8.2 | −17.6 / −20.3 | yes |
| blocked, minus QQQ (n=64 / 87) | −5.4 / −7.7 | −16.5 / −17.6 | yes |
| blocked, month-demeaned (n=64 / 87) | +6.0 / +4.4 | −4.4 / −4.9 | yes (matches the first read) |
| live alerts, minus SPY (n=154 / 55, only the 213 alerts on dates that also had a block) | −1.4 / −4.5 | −3.2 / −6.0 | small gap |
| live alerts, month-demeaned (n=239 / 71) | +0.6 / −1.0 | −2.0 / −5.3 | small gap |

- Market moves explain none of it: SPY and QQQ over the same windows shift each side by under a
  point. SPY/QQQ were pulled for blocked dates only, so the live-alert adjustment covers 213 of 314.

### 3. Regime split (the label from the session BEFORE day 0, `mi_market_regime`)

| regime | blocked ≤25% (n · mean / median) | blocked >25% (n · mean / median) | live ≤25% (n · mean / median) | live >25% (n · mean / median) |
|---|---|---|---|---|
| Bull | 24 · −4.6 / −0.1 | 54 · −16.0 / −17.6 | 138 · −1.9 / −4.9 | 48 · −3.0 / −4.7 |
| Choppy | 17 · −12.3 / −15.3 | 20 · −22.7 / −25.1 | 44 · +0.3 / −3.4 | 13 · −15.6 / −17.9 |
| Correcting | 11 · **+8.9 / +4.0** | 10 · −20.9 / −21.2 | 46 · −6.6 / −10.4 | 9 · −3.6 / −9.6 |
| Crisis | 12 · −9.6 / −15.8 | 3 · +7.4 / −2.5 | 11 · −2.7 / +0.1 | 1 · +4.4 |

- The blocked split holds in Bull, Choppy and Correcting. Crisis inverts on a remainder of n=3,
  which is no reading at all.
- Correcting is the strongest cell (5 of 11 closed ≥+20%), but n=11 vs 10 is too small to carry
  a regime rule, and November's Crisis/Correcting blocks have no outcome yet.

### 4. Day-0 low as a stop proxy — what the field can and cannot say

| cohort | n | median depth of the day-0 low below the open | mean depth | day-20 close below the day-0 low |
|---|---|---|---|---|
| blocked run-up ≤25% | 64 | −2.7% | −3.8% | 35 (55%) |
| blocked run-up >25% | 87 | −4.2% | −5.3% | 63 (72%) |
| all blocked | 156 | −3.9% | −5.0% | 102 (65%) |

- The low run-up names held their day-0 low more often (55% against 72% finishing below it).
- **This is not a stopped outcome.** A stop at the day-0 low is hit on day 0 by construction, and
  only the day-0 low and the 20-day high were pulled, so no stopped return can be computed here.
  That needs the daily path or the pipeline replay (Next 3).

### 5. Candidate-day fields and the 54 blocks with no live prior

- **Candidate-day catalyst, score, 3-month change, float, ATR, ADV$:** null on all 201 blocked rows
  (q2 b); only the theme flag is set (7 rows). Untestable — the cooldown drops the row before
  these are computed.
- **The 54 blocks with no live prior alert — cause NOT confirmed (a null).** q2(c) found no alert
  of ANY source in their 60-day windows, so "armed by replay rows" cannot be shown from what
  survives. Two candidates, which the files cannot separate:
  - **Alert history before 05-11 is gone from `mi_ep_alerts`.** The earliest surviving live alert is
    05-11; all 54 are dated 04-20 → 06-29 (Apr 7 · May 31 · Jun 16), and every one of their windows
    reaches back before 05-11 (06-29 minus 60 days = 04-30). No block after 06-29 lacks a live
    prior. This fits cleanly, and if true these were real repeat names, not a defect.
  - **Replay rows since deleted** (`db.delete_historical_alerts` removes `historical_scan` rows on
    re-runs). But 12 of the 54 fall after the 06-11 live-only filter commit (`27e3ca57`), which this
    story explains only if the deploy lagged.
  - The scan log's own days-since-prior field cannot break the tie: it is populated only from
    09-03, so it is empty on all 54.
  - The first-read headline already holds on the 103 with a real prior alert, so neither cause
    changes the verdict.

### Revised recommendation

- **Keep the cooldown as it is; no admission rule now.** Same as the first read.
- **Upgrade:** low run-up (and run since the prior alert) is now the leading *cooldown-specific*
  hypothesis, not a generic EP trait, so it stays in this review rather than moving to the EP
  score review.
- **Still open:** era B (remainder n=7), the November bear cohort, and any stopped return.
- **Any rule remains a recommendation to the operator** (THE LINE): CHANGE_PROCESS, EP SSoT, his
  sign-off, shadow first.

## Third read — 2026-12-23 PT (new blocks only): no verdict, keep the cooldown

Rule written before the new outcomes were read: `scripts/probes/_cooldown_review_1224/PREREG.md`. Same measures and cut as above
(the old cohort reproduces exactly: 64 at −5.3 / −8.9, 87 at −17.3 / −20.8). New cohort = blocks from 10-22 with a 20-session
close: 36 ticker-days, 21 tickers, 11-03 → 11-23.

| cohort, same dates | n | mean r20 | median r20 | closed ≥+20% | peaked ≥+50% |
|---|---|---|---|---|---|
| **new blocks, run-up ≤25%** | 36 | −2.5% | +1.3% | 2 | 0 |
| **new blocks, run-up >25%** | **0** | — | — | — | — |
| live alerts, all | 56 | +0.8% | +0.1% | 10 | 3 |

- **No verdict:** the rule needed at least 10 on each side. In the bear phase every blocked name was below, or barely above, its
  price 50 sessions earlier, so the comparison has nothing to compare. The run-since-prior cut (10%) has the same problem (34 vs 2).
- **What it does show:** in this tape "low run-up" picks everything, so as an admission rule it would have switched the cooldown off.
  The 36 names it would have let in had fewer strong finishers than ordinary live alerts (2 of 36 closed ≥+20%, against 10 of 56).
- **Era B, pooled:** ≤25% n=60 at −6.2 / −8.1; >25% still n=7 at −18.6 / −15.5.
- **Recommendation unchanged:** keep the cooldown, no rule, no replay yet.
- **Next read:** the review now fires when 10 blocks with a run-up above 25% have matured since 10-22 (0 today, 3 maturing), or on
  2027-06-30 at whatever count exists.
- **Data note:** SITM 09-17 looked like +169% because a later split restated the stored closes but not the scan log's previous close;
  corrected in `an.py`. No stop, grade or fill in any of this (returns join, as before).

## What this does not answer

- **Trades:** this is a returns join from the day-0 open with no stop, no grade and no fill check.
  It says nothing about R or expectancy.
- **Regime:** split in q2 on the prior session's label (§Second read 3); cells are n=3 to 54, too
  small for a regime rule. November's 44 blocks, the bear phase, still have no 20-day outcome.
- **Whether the factor is cooldown-specific:** q2 says yes against live alerts, but the control is
  post-scoring alerts (range-restricted), not every gapper at the cooldown stage, and the
  difference-of-gaps interval only just clears zero.
- **The system's own extension measure:** n=31 with outcomes, untestable. `run-up50` is a proxy I
  built.
- **The current catalyst:** blocked candidates are dropped before grading, so the only catalyst
  grade available is the PRIOR alert's.
- **Earnings day:** not observable here. Gap ≥15% on an earnings day already bypasses the cooldown
  live, so those names are absent from this population.
- **54 unexplained blocks:** these ticker-days (all ≤ 06-29) were blocked with no live prior alert
  in the window. q2(c) found no alert of any source either, so the cause is unconfirmed: most likely
  alert history before 05-11 missing from `mi_ep_alerts`, possibly replay rows since deleted
  (§Second read 5). The headline holds on the 103 with a real prior alert (above).
- **Look-ahead in gap:** the gap feature is the max across the morning's ticks, which slightly
  flatters gap-based cuts. It did not separate anyway.
- **Multiple testing:** about 12 factors were tested. The run-up result (permutation p<0.001,
  clustered CI excluding zero) survives a Bonferroni correction, but it was found after the fact and
  needs the out-of-sample November read.
- **Recall of operator-labelled EPs:** none of the eight was blocked by the cooldown on its EP date.
  PENG was blocked 11-06 and 11-11, after its 10-07 EP, and has no outcome yet.
- **Not touched:** the sealed 2025-26 research data (#710).
