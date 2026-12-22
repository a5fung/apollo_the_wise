# Scoreboard V1 — order our list by its first five minutes of volume: pre-registration (2026-12-21)

**Scoreboard row:** V1, layer: selection — on `docs/analysis/breakout_scoreboard.md`. His "yes, start the breakout rule test" (2026-12-21, #710).
**Status: RUN ONCE on 2017-20 (2026-12-21): GATE A FAIL - STOPPED, 2021 not read. Result at the end. Registered in commit 5c8751df before any V1 outcome was read.** Research only: no strategy, entry, stop, exit, size or safeguard changes (THE LINE).

## In plain words
- **Question:** on Qullamaggie's 156 call days, do the names on OUR list that trade fastest in the first five minutes make more than the others?
- **Why this one:** the nine selection attempts so far (S2, S3, N1, W3, F1, M1, B1-B3) all read daily bars from the night before. Nothing has read the open.
- **It can be known in time:** the entry is the 5-minute opening range, so no fill happens before minute 5.

## What was seen before this was written (published outcomes only, `scripts/probes/_scoreboard_tail_1221/01_tail.txt`)
- Row 0 (n = 174 filled) rests on one trade: SOL 2020-12-14, +71.6R. Without it: +0.228R a trade, account 1.303x. S1 (n = 175) without its best: +0.119R, 1.011x.
- His filled calls by where our funnel leaves them: picked n = 30, +0.659R; eligible but ranked below K n = 79, −0.112R; listed not narrow n = 41, +1.924R
  (+0.182R without SOL); not on our list n = 24, +0.888R (+0.355R without SHOP 2017). So the ranking is not where his winners are lost; the list gates are.
- S1's 2021 numbers and the control's all-year mean were already public. No opening volume has been joined to any outcome.

## Method and population
- **Population:** the candidate rows of `cb702_pre_v2/out/candidates_tl_com.tsv` on his 156 call days, n = 23,834. Eligible = on our list the night
  before (`breakout_v1.5-narrow`), narrow, walkable: n = 6,835 (2017-20: 4,270; 2021: 2,565). All 156 nights reproduce S1's published list and eligible counts.
- **Engine:** rows 0 / S1's, imported (`walk_event`, ORH5 entry, exit `p33_s3_t10`, `simulate` primary). Row 0 and S1 reproduce exactly through this driver.
- **Data:** `cb702_pre_v2` only (2016-01-04 .. 2022-06-30). `apollo_data/cb702/` is never opened: the driver (`era_a.py`) raises on any open under it; his 236 calls
  come from the repo file `_scoreboard_s1_1129/his_calls_on_our_list.tsv`.
- **The one feature:** `pace5` = shares traded in minutes 0-4 of day E divided by the 20-session average daily volume at D. No variant, no threshold search.
- **Fast** = the top third of the day's eligible names by `pace5` (ceil(n/3); ties by ticker; days with fewer than 3 eligible names left out), split before knowing who fills.

## The bars
- **Gate A (2017-20 only):** mean R of filled FAST minus filled REST, eligible names. PASS needs all three: (1) 95% interval above 0 (2,000 resamples of whole
  days, seed 702); (2) the difference stays above 0 with the best trade removed from each side; (3) V1's own picks (top K by `pace5`, K = his calls that
  day) beat S1's picks on the same years, in mean R and in account.
- **Fail = STOPPED.** 2021 is not read for V1.
- **Check (2021, once, only after a Gate A pass):** the FAST minus REST difference is above 0, also with the best trade removed from each side, and V1's
  picks beat S1's 2021 mean R (+0.025).
- **Beats the anchor** (#710's trigger): all years, V1 above +0.639R and 1.850x, AND without its best trade above row 0 without its best (+0.228R,
  1.303x). A pass through one trade only is reported as that, not as a pass.

## Beside, 2017-20 only (deciding nothing)
- Where his eligible calls sit by `pace5` against the live ranking (share in the day's top 5).
- The same FAST / REST split over every candidate row, on the list or not.
- What our gates earn on the whole pool: on the list against off it; narrow against not narrow among listed names. Same day-resampled intervals.

## What this does not answer
- The 156 days are days HE called something, mostly 2020: a day-selection we do not have live. A pass is about names within a day, not about which days to trade.
- Industry codes, fund flags and names are as of 2026 (S1's stated approximations). The pick model was fitted on his 2017-20 buys, so S1's fit-year numbers flatter it.
- Whether live could act on it: a fill in minute 5 needs the volume read within seconds. Not modelled.
- 2022 onward, and anything in the sealed 2025-26 data.

## RESULT (2026-12-21, 2017-20 only; `scripts/probes/_scoreboard_tail_1221/03_v1_fit.txt`)
| Read | n filled (first / second) | mean R (first / second) | difference [95%] | without the best trade on each side |
|---|---|---|---|---|
| **Gate A: eligible, FAST vs REST** | 1,083 / 2,266 | +0.357 / +0.118 | **+0.239 [-0.021, +0.544]** | +0.206 |
| beside: every candidate row, FAST vs REST | 3,747 / 8,184 | +0.262 / +0.019 | +0.242 [+0.068, +0.435] | +0.228 |
| beside: on our list vs off it | 4,802 / 7,129 | +0.197 / +0.027 | +0.171 [-0.028, +0.359] | +0.161 |
| beside: listed names, narrow vs not narrow | 3,349 / 1,453 | +0.195 / +0.202 | -0.007 [-0.211, +0.182] | +0.026 |

- Picks (K a day): V1 n = 108 filled, +0.183R, 1.156x; S1 n = 124, +0.235R, 1.055x; row 0 n = 124, +0.976R, 1.862x (+0.402R, 1.306x without SOL).
- **Gate A: (1) interval above 0 NO, (2) without the best trades YES, (3) picks beat S1 in both NO (account yes, mean R no). FAIL.**
- `pace5` does not find his names: 31 of his 110 eligible calls sit in the day's top 5 by pace against 66 by the live ranking.
- **Blind recount (own code, `recount/`): every figure matches.** Its fills are 1-5 higher because it kept the 5 trades whose bars stop early
  (`degraded`: APY x3, CSFL, IMMU) that this read leaves out. No fill before minute 5.
- **The whole-pool lean is not established either:** 2020 is 96% of the fit rows (14,860 of 15,547). Without 2020 Q2 it reads +0.133 [-0.048, +0.341], and
  outside 2020 FAST is worse. It clears 0 only in the top third of opening gap and of daily range.
- **What it says about the frame:** one trade (SOL) and one year (2020) carry it, so it cannot separate a decent rule from luck. The same store holds
  57,181 more candidate rows of this breakout definition on 1,063 other days 2017-22 (106,934 with both definitions in the file) that no scoreboard row has used; using them needs his word (his 11-29 one-frame ruling).
- Data note: AMTD and SVC minute prices sit 5-60x off their daily prices (22 flagged rows incl. large gaps); dropping them changes nothing.
