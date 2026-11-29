# Volatile breakouts — which entry / stop / profit-taking makes the high-daily-range third PAY? (pre-registration DRAFT, #737)

**DRAFT rev 2 — design only, NOT frozen.** Written Sun 2026-11-29 PT; revised the same day against the adversarial critique
(`scripts/probes/_737_volatile_exits_1129/design/critique.md`, response table at the end). Nothing here has read a realized
R, return or exit outcome of a real event: the helper scripts read features knowable at the list night D and SIMULATE every
price after D (`…/design/`, `…/run/vx_sim.py`, `…/run/vx_prefreeze_counts.py`). 2025-26 is not opened (#710). No live or
paper change (THE LINE): this measures, and at most PROPOSES a named setup for his sign-off.

**The freeze needs three rulings from the operator (F1, F2, F5). The run script reads these three lines and REFUSES to
start while any of them says PENDING** (the sha256 of this file with the rulings filled in is the freeze). Fork F4 has no
line: the risk per trade is fixed at 1% unless he amends it before the freeze.

**F1 RULING (operator):** (a) — choose 2017 to 2020-10-06, confirm once on 2021-24 (his pick in chat, 2026-11-29)
**F2 RULING (operator):** (a) — daily bars now; minute bars for the breakout day are a later step (his pick in chat, 2026-11-29)
**F5 RULING (operator):** 0.05 — the minimum gain for V2 and V3 (his pick in chat, 2026-11-29)

**The decision it serves — his words, 2026-11-29** (`docs/methodology/operator_shared_notes.md`): *"maybe there's a
different way to trade those volatile stocks, maybe taking profits earlier to protect downside, etc. if they do in fact
produce large gains, we shouldn't discard them but figure out how to profit from it, it could be a variation of breakout
setup we have yet to discover/create rules for"*.

**What would change the decision.** One exit (or the close-of-day entry) beating the live exit rules on the volatile third,
on years it was not chosen on, by at least the minimum gain, positive after slippage, and holding on a daily-range cut he
could actually trade → a NAMED setup proposal (own buy point and stop, CLAUDE.md SETUP vs FAMILY) goes to him. The live
exit rules already paying there → "trade them as they are". Neither → a written null that lists what was not tried. A null
is our measurement of eight exits, never "no edge" (Qullamaggie's breakouts paid him for years).

## Forks for the operator (each with a one-line recommendation; nothing below pre-decides them)
| # | Fork | Options, with what each costs | Recommendation |
|---|---|---|---|
| F1 | Which years choose and which confirm | **(a)** choose 2017 to 2020-10-06 (VOL n = 1,487), confirm ONCE on 2021-24 (VOL n = 2,070, 17 three-month blocks). **(b)** as PLAN #737 says, discovery years only: choose 2017 to 2019-10-04 (VOL n = 732 — 76 more are embargoed because their 60 sessions run into 2020), confirm on 2020 to 10-06 (VOL n = 679, 4 three-month blocks, one freak market). | **(a).** Under (b) the confirm has 4 blocks, so the test needs a gain about 3 to 4 times larger to be found (§6) — in the simulated world where earlier profits truly add a tenth of the risk per trade, (b) reaches a "pays" verdict once in 400 runs against 91 in 400 under (a). What 2021-24 already showed (§0) is which third holds the winners, not which EXIT is better. **Cost of (a): the confirm prints every variant on 2021-24, so afterwards no opened year is clean for breakout exit work** — only the sealed 2025-26 would be. |
| F2 | The breakout day itself | **(a)** daily bars only, as drafted: every exit is judged at a stop one full daily range under the fill, which live never uses (live's stop is the day's low at the fill, at most one daily range). **(b)** first fetch the breakout day's minute bars (free; about 3,000 ticker-days for the volatile third, about 10,000 with the rest) — then the LIVE stop is the true baseline and the tight stops can be judged. Needs its own loader and an amendment; the run script refuses (b). | **(a) now** — it answers profit-taking, the stall cut, the time stop and the close-of-day entry; **(b) next** if a result here is worth the fetch. A proposal out of (a) carries a one-daily-range stop and says so. |
| F4 | Risk per trade assumed for the 20% position cap | 1% (drafted) · another figure (an amendment) | **1%**, with 0.5% printed beside; it only matters for stops tighter than 5% of price. |
| F5 | The minimum gain for the two profit-taking variants (V2 a third at +1R, V3 half at +1R) | **0.10** of the risk per trade, like every other variant · **0.05** | **0.05.** Even in a simulated world BUILT for early profits (§6 world 2) their true gain is only 0.09 to 0.11, because the live rules already sell a third at the session-3 close and move the stop to the fill; at 0.10 a real gain of that size is thrown out about half the time at the choose step. 0.05 is still outside what a no-edge world reads (−0.01 to −0.02), and the no-edge world still reaches a "pays" row 0 times in 400 at 0.05 under (a) (not run at 0.05 under (b)). It is about the smallest size the test can find for V2 (0.04 to 0.07) and BELOW it for V3 (0.07 to 0.12) — so at 0.05 a V3 pick can clear the bar and still fail its test. Whether a 0.05 gain is worth a new named setup is his call. |

Dropped from the first draft: fork F3 (keep the close-of-day entry in the grid) — it is in the grid.

## 0. What is already known (prior looks, counted)
The full table of earlier breakout reads is §0 of `docs/analysis/breakout_winner_study_prereg_DRAFT_2026-11-24.md` and is
not repeated; no result file was re-opened to write this. What bears on THIS design:
| Earlier look | Years | What was seen | Bearing here |
|---|---|---|---|
| Big-winner study stage 3 (11-26) | discovery 2017-20, n = 5,330 | +50% rate by third of every feature; "clean winner" (no low under the breakout day's low before the +50% close); the 8-daily-ranges tail | The volatile third was CHOSEN because it holds more +50% winners. Any let-it-run exit looks better there than in the rest by construction. |
| Stage 7 check (11-26, `stage7/7_check.txt`) | 2021-24, n = 6,266 | f01 top third 17.3% big winners vs 4.4% bottom (3.97x); combination 4.09x; **clean-winner ratio 3.52; the 8-daily-ranges tail ratio 0.81** | Three things are therefore partly foreseen on the confirm years: (i) measured in daily ranges — which is what R is under a one-daily-range stop — the volatile third is NOT richer (0.81), so **T1 is partly foreseen and leans to "not met"**; (ii) clean winners are 3.5x, slightly under the 4x of all winners, so a day-low stop (V9, B) loses a few more winners in the volatile third; (iii) T4's sign for let-run exits. Disclosed, not used to pick anything. |
| Stage 8 (11-29) | 72 blind charts from 2021-24 | his eye grades the top third worse (P 0.33-0.34, not significant) | The reason for this study. |
| #702 exit arms, stop variants, stall cut (10-18/19) | 2017-24, trendline fills, other populations | realized R by exit arm; the original-stop version of the breakeven rule lost −0.12R on both eras (`docs/setups/consolidation_breakout.md`, 10-19 entry) | Why V0 moves the stop to the FILL after a third (§3). No variant below was picked from those files. |
| 11-01 breakout-v1 paper replay (`breakout_v1_paper_replay_prereg_2026-11-01.md`) | 2017-24, the live buy and the live exit, 5 slots | n = 1,639 trades, −0.245R; 2017-21 −0.153R, 2022-24 −0.412R | **The live exit's sign on this list is SEEN on every opened year, at the live stop** — another reason T1 is partly foreseen. Not the same trades: of the volatile-third events, 247 of the 1,487 choose events and 316 of the 2,070 confirm events share a ticker and break day with one of that replay's orders (73 and 126 with a FILLED trade) — counted on keys only, `run/vx_prefreeze_counts.txt`. |
| 11-01 template grid, arm C (`breakout_v1_template_grid_prereg_2026-11-01.md` §RESULTS) | picked on 2017-21, judged on 2022-24 | arm C = no third, the 10-day trail when the daily range is above 4.79% (the same names as VOL): 2017-21 −0.158R vs today's −0.153R; 2022-24 −0.438R vs −0.412R; "no exit beats today's beyond noise" | **Close to V1's trail on the same kind of names, on both the choose and the confirm years.** V1 is kept because it is his recorded rule, but it is NOT a fresh idea here and that read leans against it. 111 choose and 187 confirm volatile-third events share a ticker and break day with a row of that grid's trade file. |
| This draft's own reads (11-29) | — | feature table; `level`, `adr20`, `close(D)`, `open(E)` of the events parquet; file keys of the stored minute folders; key columns (ticker, break day, filled yes/no) of the two trade files above | Outcome-free. `high(E)`, `low(E)`, `close(E)` and later bars were not read. |

**So "volatile vs the rest" is contaminated and is never the primary test.** The primary is the paired difference between
a variant and the live exit rules ON THE SAME EVENTS inside the volatile third. "vs the rest" is used one way only: as the
interaction (§5 T4).

## 1. Method and population
**Rows.** The breakout big-winner study's kept events, seed 1124 (`stage1f/feature_table.tsv.gz`, sha `d629ef0a…`,
asserted): a name on breakout v1's nightly list at D under the rules pinned on 11-26 whose level was taken out on the
next session E; one event per identity per 60 sessions, thinned by hash (about 1 break row in 15 kept). **These are list
names whose level broke next day, NOT what live buys** (live buys the break of max(first-five-minute high, level), skips
a stop wider than one daily range, and holds 5 slots). 2025-26 is sealed and never opened.

**The volatile third** = the study's own thirds (`s2lib.assign_thirds`, within era × calendar month, groups under 6
events unassigned), re-derived by the run and ASSERTED equal to the stage-7 layout.
- **Population 1 (primary): f01, daily range (ADR20) — top third = VOL, bottom + middle = REST.**
- **Population 2 (replication, no verdict of its own): the combination** of f01 high, f02 price low, f04 strength high,
  f09 6-month move high (equal-weight mean of within-month percentile ranks, §5.6 of the study) — top third vs the rest.
  It shares about three-quarters of its events with population 1, so it is a second look at mostly the same trades.

| Set | F1(a): rule | F1(a): VOL n | F1(a): REST n | F1(b): rule | F1(b): VOL n | F1(b): REST n |
|---|---|---|---|---|---|---|
| **CHOOSE** | E ≤ 2020-10-06 (the 60-session window ends inside 2020) | n = 1,487 (2017-19: 808 · 2020: 679); 900 tickers, 617 break days, 16 blocks | n = 3,012 | E ≤ 2019-10-04 (window ends inside 2019) | n = 732; 452 tickers, 410 break days, 12 blocks | n = 1,492 |
| embargoed out | E 2020-10-07 .. 12-31 | n = 275 | n = 556 | E 2019-10-05 .. 12-31 | n = 76 | n = 163 |
| **CONFIRM** | E 2021-01-04 .. 2024-10-04 | n = 2,070 (era A 2021-22Q1: 963 · era B 2022Q2-24: 1,107); 1,156 tickers, 683 break days, 17 blocks | n = 4,193 | E 2020-01-02 .. 2020-10-06 | n = 679; 562 tickers, 164 break days, 4 blocks | n = 1,357 |
| halves (the sign rule, §5) | choose: 2017-19 / 2020 · confirm: era A / era B | | | choose: to 2018-06 / after · confirm: to 2020-05 / after | | |
| trailing daily-range cut (below) | ADR20 ≥ 5.885% | admits n = 2,291 of the 6,266 confirm events | | ADR20 ≥ 5.275% | admits n = 1,187 of 2,036 | |
| sealed | 2025-26 | not opened | | 2021-24 | **never opened under (b)** (asserted) | |

Combination, F1(a): choose VOL n = 1,484, confirm VOL n = 1,977 (unassigned on confirm n = 279: price NULL in era B,
amendment A1).

**Composition (stated first, per the standard).** VOL (f01, 2021-24, n = 2,070): median ADR20 7.7% (10th-90th percentile
6.1%-13.2%) against 4.7% in REST; median price $13 against $30; 17% under $5 against 4%; 83% common stock; 31% are a
first break after 10 quiet sessions; 24% open above the level. Up to 16 events share a break day and up to 137 a month;
229 tickers appear 3 or more times. Nothing here is surprising for "the high-daily-range third of a breakout list" —
cheaper, wider, gappier names.

**A tradeable definition of "volatile" (pre-registered now).** The thirds are within-month ranks, so they are not knowable
at D and cannot be a buy rule. The trailing cut is: **ADR20(D) ≥ the 2/3 quantile of ADR20(D) over the option's CHOOSE
events, all thirds** — fixed from features only, before any outcome: **5.885% under F1(a), 5.275% under F1(b)**
(`run/vx_prefreeze_counts.txt`; the run recomputes and asserts it). Under (a) it admits 2,291 of the 6,266 confirm events:
1,968 of the 2,070 VOL events plus 323 that are not in the third. Under (b) it admits all 679 VOL events plus 508 others
(58% of the set) — 2020's ranges were wider than 2017-19's, which is one more cost of (b). The pick is printed on that cut
and a NAMED SETUP verdict REQUIRES it to keep its sign there (§5).

**Bars.** The study's adjusted daily bars, era files never stitched, read by the study's own loader (copied from
`stage7/s7_outcomes.py`, the window width a parameter). Era A: `apollo_data/cb702_pre_v2/daily_closes_all.csv.gz`
(sha256 `0d5d2d0e…668d`). **Era B: the sealed copy `apollo_data/cb702/sealed/cb702_daily_lt2025.csv.gz`, sha256
`7ba967a1…49a8`, rows before 2025-01-01 only** — copied on 11-29 out of a session scratch folder (where stage 7 read it)
so that a later session finds the SAME file; the run asserts the sha and never regenerates it. Every row of each bar file
is checked against the seal (a row dated after 2024-12-31 anywhere in the file stops the run) and nothing after the
set's own cap date is kept (choose: 2020-12-31 under (a), 2019-12-31 under (b); confirm under (b): 2020-12-31).
- **Window** = calendar sessions ci(E) .. ci(E)+60; the study's truncation rule O2 (a guard break or a split-date jump
  ends the window the session before) is inherited unchanged. **Horizon = 60 sessions** — the only horizon every event is
  guaranteed. **The walk is handed exactly those 60 sessions and never reads session 61**, so a trail signal on session 60
  is marked at that close (the registered walkers would use the next open; that bar would cross the embargo).
- **Unsettled windows.** A window that is truncated or whose bars end early (a delisting) is marked at its last close by
  the walkers' own rule (status "degraded") and COUNTED in every number; its share is printed per third, with the same
  table over settled events only beside it. The study's tag is carried: **2017-18 have few delisted names on file**, so
  the first choose half leans on survivors.
- **The +50% flag** is recomputed from the run's own windows and asserted equal to the study's stage files on every
  event — the proof that this loader is the study's.

## 2. Entry
- **E0 (every variant but V9): stop-buy at the level on E.** Fill = max(level(D), open(E)); every event fills (its
  high took out the level by construction). The fill is LOWER than live's on gap days (the study's §2 caveat); the
  slippage reading (§4) is the bound.
- **EC (V9 only) — the one alternative: buy the CLOSE of E, only when close(E) ≥ level.** Fill = close(E); an event that
  closed back under the level is NOT traded and counts 0. Justification, from his own sheet notes (11-29): the volatile
  charts are "choppy", "random bars", "gappy" — a break that cannot hold the level to the close is the chop, and this
  entry skips it. It is also the only entry on daily bars where the day's low is known when the order goes in, so the
  tight stop is exact. Cost: a higher buy on strong days. (A close buy is a different buy point and stop — a different
  SETUP, which is the point.)

## 3. The grid — one baseline, seven candidates, five description cells (R = fill − initial stop)
**Initial stop for E0 = fill − 1.0 × ADR20(D) × fill** ("one daily range") — the widest stop the live rule allows and the
only kind knowable at the fill on daily bars. **Live's own stop is the day's low at the fill, which is tighter, so its
+2R target and +1R stall level sit closer than here: V0 is the live exit RULES at a one-daily-range stop, not the live
exit.** **Day 0 on daily bars (E0), fixed:**
1. low(E) ≤ stop → the whole position is stopped on E at the stop, −1R, even when the low came before the fill and
   even when the day also reached a target (stop before target, always).
2. otherwise high(E) is after the fill (price has to cross the level to get there): a +kR target reached on E sells
   that part AT the target on E, and high(E) is the day's peak for the stall test.
3. after a day-0 partial the stop moves to the fill from the next session (the daily walker's own rule; live moves it
   the same minute).
**The OPTIMISTIC day-0 reading (V0opt):** when open(E) is under the level, a low at the stop counts on E only if E also
CLOSED at or under the stop; everything else as above. It is V0 flattered — and it is **the baseline V9 is judged
against**, so that the day-0 rule (which books about 4% of events stopped although the low came before the fill, §6)
works against the close-of-day entry, not for it.
From E+1 every variant uses the registered walkers' order per session: the stop in force first (an open through it
fills at the open — a loss worse than −1R), then the target (a bar touching both books the STOP unless it opened above
the target), then the stall test, the session rule, the trail (a close under the average sells at the NEXT open).
**The walkers are CALLED, not re-coded**: `consolidation_breakout_pp.walk_pp` (the live `pp` exit; its module constant
`_BASE` is swapped per variant inside a try/finally that asserts the registered value before and after every walk) and
`consolidation_breakout.walk_exit`.

| # | Name | Exactly | Source |
|---|---|---|---|
| **V0** | **Baseline — the live exit RULES (`pp`) at a one-daily-range stop** | sell 1/3 at +2R, or at the close of session 3 when that close is above the fill; **after any third the stop rests at the FILL** (the version that kept the original stop lost −0.12R on 10-19 and was not adopted); the rest trails the first close under the 20-day (sold next open), live from session 3; the stall cut: no high at +1R by the close of session 3 → all sold at that close | `docs/setups/consolidation_breakout.md` `pp` row; `breakout_pp_rules.py` |
| V1 | Qullamaggie's sell rule at a one-daily-range stop | 1/3 at +2R → stop to breakeven → trail the rest on the first close under the **10-day when the daily range is above 4.79%, else the 20-day** (his "10d for faster stocks"), sold next open; trail live only after the third; no session rule, no stall cut (`HIS_EXIT_ARMS["r2_p33_tspd"]`) | vault ruling 2026-10-18. On VOL this is the 10-day for all but a handful; on REST slow names get his 20-day, so T4 compares his rule with itself. His own stop is the day's low, not one daily range. |
| V2 | Earlier third | V0 with the third at **+1R** | his 11-29 "taking profits earlier to protect downside" |
| V3 | Earlier and bigger | V0 with **half** sold at **+1R** | same |
| V5 | No stall cut | V0 without the session-3 cut | vault ruling 2026-10-19 (stalled breakouts) — tested, not assumed, on these names |
| V6 | Time stop | V0 walked 20 sessions: anything left is sold at the close of session **20** — or at the OPEN of session 21 when session 20 itself closed under the 20-day (the trail's own fill) | the task's time stop; one month is the trail's own length |
| V7 | All out at a target | everything sold at **+3R**, else at the close of session 12 (`ARMS["fixed_3r_12"]`, a registered control) | the extreme of "take profits earlier" |
| V9 | Close-of-day entry, tight stop | entry EC; stop = the HIGHER of low(E) and fill − one daily range (skipped if not under the fill); exit = V0's rules from E+1 with nothing happening on day 0. **Judged against V0opt.** | §2; "Stop is always lows of the day" (Qullamaggie, the setup doc) |
| V4 (description) | Later third | V0 with the third at **+3R** | nearly V0 (the session-3 close sells the third first; in simulation its per-event difference from V0 has a fifth of the others' spread) — printed, never picked |
| V8 (description) | Tight ADR stop | V0 with the stop at fill − **0.5** daily range | **cannot be judged on daily bars** (§6): printed with that warning, never picked |
| B (description) | Day-low stop, optimistic bound | V0 with stop = low(E), assumed to survive E | look-ahead (the stop is not known at the fill); an upper bound only |
| D1 (description) | V0 with his faster trail | V0 with the 10-day when the daily range is above 4.79%, else the 20-day | one of V1's four changes on its own, so a V1 result can be partly traced |
| V1c (description) | Qullamaggie's rule with "the day thing" | V1 with the third at +2R OR the session-3 close, whichever first (`c3_p33_tspd`) | his follow-up, vault 10-18: *"The day thing is also correct, it may be a combo"* |

**Stated exactly, because the first draft did not:**
- V0 moves the stop to the fill after a third; "the stop where the pattern fails" (ruling 2026-10-19) is NOT what the
  registered `pp` exit does.
- In V2 and V3 the session-3 leg can never fire: a trade that touched +1R has already sold its part, and one that did not
  is sold in full by the stall cut. So V3 is "half at +1R", nothing more.
- V1 changes four things at once against V0 (the trail's length, when it goes live, no session leg, no stall cut). D1 and
  V5 isolate two of them; "V0 without the session leg" cannot be built without re-coding the walker and is on the untried
  list.

## 4. Measures (the tail first, never the median alone)
- **Units.** R = P&L ÷ (fill − initial stop), each variant's own. **A = R after the 20% position cap at 1% risk a trade**
  (A = R × min(1, 0.20 × stop distance ÷ 0.01); equal to R whenever the stop is 5% of price or wider), **per EVENT** — an
  event a variant does not trade counts 0. A is the decision unit for T1-T3. **U = P&L in daily ranges** (P&L ÷ (fill ×
  ADR20)); for V0-V7 it IS their own R, with no cap. U is T4's unit: the cap shrinks REST's numbers (median daily range
  4.7%) and never VOL's, so in A an equal gain on every name would read as "only on volatile names".
- **Per variant, per set, VOL and REST:** n traded; mean A with a 95% interval; mean R and mean U; A at 0.5% risk; the
  paired difference from its baseline with an interval; **the worst-loss tail = share of events worse than −1.5 A** (the
  own-R share beside); share stopped on E; share still open at session 60 (not for V6); win rate, median, 90th percentile.
- **The +50% winners** (the study's flag): for each variant, (i) the share still holding at least a third of the
  position at the first +50% close, and (ii) gain kept = the sum of their P&L in % of the fill ÷ the sum of (highest close
  in the window − fill) in %.
- **Standard error, interval and test.** Bootstrap over circular blocks of 3 consecutive calendar months within era (eras
  never stitched), 10,000 draws, statistic = sum ÷ count. **Seeds, for the recount:** the tables use one generator
  `default_rng(737)` in print order; the step-1 pick uses `default_rng(738)`; the step-2 tests use `default_rng(739)`;
  the two tag re-verdicts use `default_rng(739)` with 2,000 draws. **The SE used = the LARGER of 1.35 × that
  bootstrap SE and the two-way (ticker, break day) cluster-robust SE.** **p = one-sided Student-t on estimate ÷ SE with
  (number of blocks − number of eras) degrees of freedom** — 15 on the F1(a) confirm set, 3 on F1(b)'s — and the interval
  uses the same t.
- **Halves.** Choose: 2017-19 and 2020-to-10-06. Confirm: era A and era B (F1(b): by date, table in §1). Per year too.
- **Readings printed beside the primary** (each can change a tag, the slippage one is a requirement):
  - **slippage** — a STATED ARITHMETIC ADJUSTMENT, not a re-walk: the buy and every stop fill each cost 0.05 × ADR20 ×
    fill per share traded (**0.10 when the price at D is under $5** — the raw price f02, or the adjusted close(D)
    where f02 is NULL); targets, the stall level and R's denominator stay at
    the planned fill and stop.
  - **same-day breakeven** — after a day-0 partial the rest is sold at the fill on E when E closed under the fill, or on
    a gap day whose low reached the fill (live moves the stop the same minute).
  - **target-first** — a BOUND computed outside the walkers: where the whole position was stopped at the stop (not on a
    gap open through it) on a bar whose high also reached the variant's target, the target part is booked at the target
    and the rest at the fill. The share of events it touches is printed per variant. Stop-first penalises the near
    targets (V2, V3, V7) more than V0, so this is the reading that shows how much.
  - **settled only**, and **120 sessions** on the events whose 120 sessions end inside the set's own cap date
    (description: the 60-session mark trims only the let-run exits' tails).
- **Single names.** The three largest (variant − baseline) trades are named and the difference is shown without them.

## 5. The decision rule (fixed now)
**Step 1 — CHOOSE (choose set, VOL of population 1).** Among V1, V2, V3, V5, V6, V7 and V9, a variant QUALIFIES when
(i) its paired difference from its baseline (V0; V0opt for V9) is at least its minimum gain — **0.10 A; V2 and V3 per the
F5 ruling; V9 0.13 (0.10 plus the 0.03 it reads in a no-edge world, §6)** — and positive in BOTH choose halves, (ii) its
share of events worse than −1.5 A is not more than 1 point above V0's, (iii) its mean A is above 0. The PICK is the
qualifier with the largest difference ÷ SE. No variant qualifies → there is no pick. Exactly one pick; no second try
after confirm; the pick is written to a hashed file before the confirm set is loaded.

**Step 2 — CONFIRM, run ONCE (confirm set). One family of m = 4, Holm step-down, one-sided, family alpha 0.05:**
- **T1** the live exit rules at a one-daily-range stop pay: mean A of V0 on VOL > 0.
- **T2** the pick pays: mean A of the pick on VOL > 0.
- **T3** the pick beats its baseline: mean (pick − baseline) on VOL > 0, same events.
- **T4** only on volatile names: (pick − baseline) on VOL minus (pick − baseline) on REST > 0, **in U**.
"Passes" always means: rejected inside that one Holm step-down — T4 included. With no pick, T2-T4 take p = 1 and m stays 4.

**The pick is PROVEN when all of:** T2 and T3 pass · the T3 estimate is at least the pick's minimum gain · the pick's mean
A and its difference are above 0 in BOTH confirm halves · the tail guard (ii) holds on confirm · **the pick's mean A is
above 0 under the slippage reading**.

**The verdict is the FIRST row that matches, top to bottom — every outcome lands in exactly one row:**
| Order | Condition | Verdict (frozen words) |
|---|---|---|
| 1 | the pick is PROVEN · T4 passes · on the trailing daily-range cut (§1) the pick's mean A and its difference are both above 0 | **PAYS — NAMED SETUP PROPOSAL**: buy point, stop and exit of the pick, for names at or above the trailing cut, put to him for sign-off |
| 2 | the pick is PROVEN · T4 passes · the trailing cut fails | **PAYS ON THE VOLATILE THIRD ONLY — NO TRADEABLE DAILY-RANGE CUT YET, NO PROPOSAL**; the cut is the next question |
| 3 | the pick is PROVEN · T4 does not pass | **A BETTER EXIT, NOT SHOWN TO BE SPECIFIC TO VOLATILE NAMES** — not a new setup; handed to the periodic trade review (#720) |
| 4 | T1 passes · V0's mean A is above 0 in both halves and under the slippage reading | **ALREADY PAYS UNDER THE LIVE EXIT RULES AT A ONE-DAILY-RANGE STOP** — keep them; nothing new to name; whether the LIVE stop does the same is fork F2(b) |
| 5 | the pick's mean A and difference are above 0 overall and in both halves — or V0's mean A is | **DIRECTIONAL, NOT PROVEN** — no proposal; says which |
| 6 | anything else | **WRITTEN NULL**: "None of these exits is shown to make the volatile third pay on daily bars with a one-daily-range stop. That is a measurement of eight exits, not a verdict on the stocks." + the untried list (§8) |

Tags, never verdicts: "depends on the breakout day's order — needs minutes" (the row changes under the same-day
breakeven reading) · "depends on bar order" (the row changes under the target-first bound) · "one half only". Population
2 is printed beside as a replication; it has no verdict words.

## 6. Calibration of the whole rule on synthetic price paths (no real price after D)
`run/vx_sim.py` → `run/sim_world{0,1,2,3}_fork{a,b}.txt` (+ `_barpt0.05`, `_steps104`). Real inputs, all knowable at D: every
kept event's era, break day, month, ticker, ADR20, level ÷ close(D), its third and price. E's bar and everything after it
are simulated (26 intraday steps, fat-tailed, a shared market factor, the break day redrawn until it takes out the level)
and then put through **the run's own code** (`vx_lib`: day 0 → the registered walkers → A / U / slippage → step 1 pick →
step 2 tests, Holm, the ordered list). 400 replications per world and fork, seed 1129; **300 bootstrap draws per test
inside the simulation, not the run's 10,000** (each SE there carries about 4% of extra noise). Four worlds, each a stated guess, none fitted to anything:
- **World 0, no edge** — no drift.
- **World 1, planted tail** — 17% of events run to about +90% over 45 sessions (the same % move for every name), the rest fade.
- **World 2, pop and fade (his hypothesis as a world)** — 60% of events pop +1.3 daily ranges the session after E and then
  fade 0.6 a session for 5 sessions (a +1R touch that is back under the fill by the session-3 close); 8% run to about +60%;
  32% have no drift.
- **World 3, uniform gain** — the planted tail in each name's OWN daily ranges (17% run +12 daily ranges, moves in units of
  level × daily range), so every name lives the same path in its own unit and T4 must read about 0.

**A. How often each verdict is reached (the full chain; n = 400 replications per cell).**
| World (what is TRUE there, confirm VOL, in A) | F1(a): rows 1 / 2 / 3 / 4 / 5 / 6, n of 400 | F1(a): any "pays" row | F1(b): rows 1 / 2 / 3 / 4 / 5 / 6, n of 400 | F1(b): any "pays" row |
|---|---|---|---|---|
| 0 — no edge (V0 −0.05; nothing beats it) | 0 / 0 / 0 / 0 / 24 / 376 | **n = 0 of 400** | 0 / 0 / 0 / 0 / 59 / 341 | **n = 0 of 400** |
| 1 — planted tail (V0 +0.18 pays; every early exit LOSES to it: V2 −0.03, V3 −0.09, V6 −0.13, V7 −0.20) | 0 / 0 / 0 / 28 / 279 / 93 | n = 28 of 400, all row 4 (true) | 0 / 0 / 0 / 3 / 172 / 225 | n = 3 of 400 |
| 2 — pop and fade (V0 +0.06, negative after slippage; V3 beats it by +0.11, V2 by +0.09) | 20 / 0 / 58 / 13 / 219 / 90 | n = 91 of 400 | 0 / 0 / 0 / 1 / 245 / 154 | n = 1 of 400 |
| 2 again, with F5 = 0.05 | 23 / 0 / 157 / 5 / 193 / 22 | n = 185 of 400 | 0 / 0 / 0 / 2 / 280 / 118 | n = 2 of 400 |
| 3 — uniform gain (V0 +0.29 pays; V5 beats it by +0.05 on every name alike) | 0 / 0 / 0 / 224 / 166 / 10 | n = 224 of 400, all row 4 (true) | 0 / 0 / 0 / 16 / 293 / 91 | n = 16 of 400 |

**B. What a correct pipeline reads with no edge, and the smallest true size each test finds 4 times in 5** (confirm set;
first Holm step; the range is across the four worlds; n = 400 replications each).
| Reading | No edge reads | F1(a) (VOL n = 2,070, 17 blocks): smallest size found | F1(b) (VOL n = 679, 4 blocks): smallest size found |
|---|---|---|---|
| T1 / T2 — mean A of an exit | V0 **−0.05** (−0.14 after slippage) | **0.24 to 0.37** | 0.77 to 1.24 |
| T3 — third at +1R (V2) minus V0 | −0.01 | 0.04 - 0.07 | 0.14 - 0.20 |
| T3 — half at +1R (V3) | −0.02 | 0.07 - 0.12 | 0.23 - 0.36 |
| T3 — no stall cut (V5) | 0.00 | 0.04 - 0.08 | 0.10 - 0.25 |
| T3 — time stop (V6) | 0.00 | 0.06 - 0.17 | 0.18 - 0.47 |
| T3 — Qullamaggie's rule (V1) | +0.01 | 0.12 - 0.18 | 0.29 - 0.48 |
| T3 — all out at +3R (V7) | −0.01 | 0.11 - 0.23 | 0.36 - 0.65 |
| T3 — close entry (V9) minus V0opt | **+0.03** | 0.14 - 0.23 | 0.46 - 0.64 |
| T4 — the interaction, in U | 0.00 for every variant | V2, V3, V5, V6: 0.04 - 0.20 · V1, V7, V9: 0.12 - 0.28 | 0.12 - 0.55 |

What the calibration says:
1. **A no-edge world never reaches a "pays" verdict** — 0 of 400 under either fork, against a family alpha of 0.05. It
   reads DIRECTIONAL 24 times in 400 under (a) and 59 in 400 under (b), so "directional" on its own is weak evidence.
2. **The absolute leg is weak.** An exit must truly make about a quarter to a third of the risk per trade to be shown
   positive (T1, T2). In world 1 the live rules truly pay +0.18 and the rule says so only 28 times in 400; in world 3
   (+0.29) 224 times in 400. A true but modest payer most often lands in DIRECTIONAL.
3. **His hypothesis, as a world, is found about 1 time in 4.** In world 2 the half at +1R truly adds 0.11 and the rule
   reaches a "pays" row 91 times in 400 at a 0.10 minimum gain and 185 in 400 at 0.05 (fork F5) — mostly row 3 (a better
   exit, not specific to volatile names), because in that world the gain is nearly the same on quiet names (T4 truly +0.01
   to +0.03). NAMED SETUP is reached 20 to 23 times in 400 there. **Why the gain is small even in a world built for it: the
   live rules already sell a third at the session-3 close and move the stop to the fill** — "taking profits earlier" only
   helps on trades that touch +1R and are back under the fill within three sessions.
4. **F1(b) cannot find anything of realistic size**: 4 blocks leave 3 degrees of freedom, the smallest size found is 3 to
   4 times (a)'s, and world 2's true +0.11 is found once in 400.
5. **T4's unit.** In world 3 T4 in U reads 0.00 for every same-rule variant (−0.002 to +0.006), as it must. In A the
   close entry reads +0.04 there for no reason but the cap — the bias the critique named. **V1 reads −0.08 in that uniform
   world** because his rule itself switches trail between fast and slow names: a T4 for V1 measures his switch, not the
   third. In world 1 early exits read +0.05 to +0.39 on T4 while LOSING to V0 in both groups (the same % move is more R on
   a quiet name) — which is why T4 only counts after T3 has passed and the two differences are printed side by side.
6. **The close-of-day entry reads +0.03 against V0opt with no edge** (it read +0.08 against V0 in the first draft). A 4x
   finer simulation grid (104 steps, n = 100 replications) moved every variant down by 0.02 to 0.03 alike — V0 −0.05 →
   −0.08, V0opt −0.01 → −0.03, V9 +0.02 → +0.01 — and left the difference at +0.03 (+0.031 → +0.035). So the first
   draft's "grid artefact" was wrong: the coarse grid flatters every variant equally and cancels in every difference; the
   +0.03 is a leftover of the daily-bar conventions that V0 carries and V9 does not (its cause was not isolated). It is
   added to V9's bar: **0.13**.
7. **A tight stop from the level cannot be judged on daily bars:** at half a daily range the day-0 rule books 49% of
   events stopped on E, 23% of all events wrongly (the low came before the fill), and a no-edge world reads −0.22. At one
   daily range it books 11%, 4% wrongly. That is why V8 is description only and why fork F2 exists.
8. **Is the SE honest?** Under (a) the SE the rule uses is 0.96 to 1.31 of the true spread in worlds 0, 1 and 3. It is
   thin in two places: the time stop V6 (in world 2 the SE is 0.77 of the truth and its centred test fires 12% of the
   time at a nominal 5%; 7% to 9% in worlds 0 and 1), and the skewed profit-taking differences (V2, V3: 5% to 8% at a
   nominal 5%). Under (b) it is 0.67 to 0.84 for T1, V3 and
   V6 — too small, on top of 3 degrees of freedom. The false-"pays" rate of item 1 is held by the whole rule (the minimum
   gain, both halves, the tail guard, slippage), not by the p-value alone.
9. **The tail is measured after the cap.** With no edge V9 reads 0.66% of events worse than −1.5 A against V0's 0.68%, so
   a no-edge V9 passes guard (ii); in its own R the same trades would read about three times the tail.
The path model is a stated guess (volatility clustering, gaps, how much names move together); the figures size the
rule's error rates and the order of the detectable gains, they are not a promise.

## 7. Order of work and cost
**$0 paid; local files only** (fork F2(b) would add one free minute-bar fetch and an amendment). Steps: his rulings on
F1, F2, F4, F5 written into the three ruling lines → FREEZE (sha256 of this file into PLAN #737) → `gate` → `choose`,
once → the pick written and hashed → `confirm`, once → a blind recount by a second reader → the report: one table
(variants × mean A, share of +50% winners kept, worst-loss tail; VOL vs REST) and the verdict words.
```
python3 scripts/probes/_737_volatile_exits_1129/run/vx_run.py gate    --freeze <sha256 of this file>
python3 scripts/probes/_737_volatile_exits_1129/run/vx_run.py choose  --freeze <sha256 of this file>
python3 scripts/probes/_737_volatile_exits_1129/run/vx_run.py confirm --freeze <sha256 of this file>
```
**The synthetic gate** (`gate`, and `python3 …/run/test_vx_synthetic.py`): (1) hand-built bars with the expected R of
each variant typed in by hand — a plain stop, a gap through the stop, a bar touching stop and target, a day-0 stop and
target with the optimistic reading, a day-0 partial then a close under the fill, the session-3 third and the early
partials, the stall cut, the time stop with the trail firing at the open of session 21, slippage, the cap, a truncated
window, `_BASE` restored after an error, the statistics and the ordered verdict list; (2) a made-up universe written in
the real file formats and pushed through the RUN's own loader → day 0 → walkers → tables, where every table of §9 must
appear; (3) the refusals: a wrong sha, an unruled doc, F2 ruled (b), an event dated 2025-01-02, a bar dated 2025-01-02,
confirm without a pick, a second run. `choose` refuses without a gate stamp for this exact doc and code; `confirm`
refuses without the hashed pick; neither overwrites its output.

## 8. What this does not answer
- **Tight stops from the level and the live stop itself** (the day's low at the fill): not testable on daily bars; only
  V9 answers a tight stop. Stored minute bars cover 13% (era A) to 40% (era B) of the events' break days. **Every result
  here, V0 included, is at a one-daily-range stop that live never uses** (fork F2).
- **Whether it survives the live entry**: live buys above the first-five-minute high, skips wide stops, has 5 slots and
  a daily-loss limit. This is every list break, one position each, no book.
- **Beyond 60 sessions**: the 20-day trail on a long winner is cut at session 60 and marked; the 120-session reading is a
  description on the events whose bars allow it, not the live 120.
- **The trailing cut is one number**, the choose years' 2/3 quantile; no other cut is tried, and under F1(b) it admits 58%
  of the confirm set.
- **Costs**: no commission, borrow or liquidity limit; slippage is one arithmetic reading (0.05 of a daily range, 0.10
  under $5), not a fill model. 17% of VOL is under $5.
- **Untried variants** (the null must list them): gap-day skip; buy the first pullback after the break; V0 without the
  session-3 leg; a two-step ladder (1/3 at +1R and 1/3 at +2R); no breakeven move; partials at +1.5R or +4R; stops at the
  base low or level − ½ daily range; a volatility-scaled target; a different session for the stall cut; position size cut
  instead of an exit change; V9's entry with Qullamaggie's exit; any exit at the live day-low stop (fork F2(b)).
- **The check years are not untouched** (§0): the confirm is clean for "which exit", not for "is the third richer", and
  T1 and V1 are partly foreseen.
- **The combination is not independent** of the daily range (about three-quarters shared).
- **The synthetic worlds are a stated guess** (§6): they size the rule's error rates, they do not predict the result.
- **2025-26**: sealed; a proposal that passes here still has no out-of-sample test after 2024.

## 9. Tables the run prints (the gate checks each title appears)
- TABLE 1 - population and composition (n per third and half; tickers, break days, months; truncated and unsettled shares)
- TABLE 2 - variants on the volatile third and on the rest (mean A with its interval first, the tail beside)
- TABLE 3 - halves and years
- TABLE 4 - readings: day 0, slippage, bar order, unsettled windows, 120 sessions
- TABLE 5 - the +50% winners: held and kept
- TABLE 6 - single names
- TABLE 7 - STEP 1: qualification and the pick (choose) · STEP 2: tests, Holm and the verdict, with its tags (confirm)
- TABLE 8 - the trailing daily-range cut
- TABLE 9 - population 2 (the combination), replication only

⚖ **THE LINE.** Entry, stop, profit-taking and any new setup are the operator's alone. This document produces a grid
and, at most, a proposal for his sign-off under `docs/setups/CHANGE_PROCESS.md`; nothing here changes live or paper.

## Critique response (23 items, `…/design/critique.md`)
| # | Sev | Decision | What changed, or why not |
|---|---|---|---|
| 1 | BLOCKER | accepted | §5: family alpha 0.05 one-sided, Holm over T1-T4; "passes" means rejected inside that step-down, T4 included. |
| 2 | BLOCKER | accepted | §5: the verdict is an ordered list, first match wins; "T1 passes, pick under its bar" now lands in row 4, not the null (tested: `test_the_ordered_verdict_list`). A row was added for "proven and specific, but fails the trailing cut". |
| 3 | BLOCKER | accepted | §6: the full chain (choose → pick → confirm → Holm → list) was run 400 times per world and fork; the no-edge world reaches a "pays" row 0 of 400 times under (a) and 0 of 400 under (b). |
| 4 | MAJOR | accepted | §6 world 2 (pop and fade) is his hypothesis as a world. Finding: even there V2 / V3 truly gain only 0.09 / 0.11 → new fork F5. |
| 5 | MAJOR | accepted | V0 is renamed "the live exit rules at a one-daily-range stop" in §3, T1 and verdict row 4; F2(b) stays his fork and the script refuses it. |
| 6 | MAJOR | accepted | V1 = `r2_p33_tspd` (his faster / slower switch), labelled "at a one-daily-range stop"; his combination is printed as V1c (description). |
| 7 | MAJOR | accepted | T4 is tested in U (P&L in daily ranges, no cap); §6 world 3 (uniform gain) reads T4 ≈ 0 for every same-rule variant, and shows V1's own switch reads −0.08 there. |
| 8 | MAJOR | partly | V9 is judged against V0opt (optimistic day 0) at both steps, which cut its no-edge reading from +0.08 to +0.03. The leftover +0.03 was checked on a 4x finer grid and is NOT a grid artefact; **its cause was not isolated**, so V9's bar (0.13 = 0.10 + 0.03) rests on a measured, unexplained offset. |
| 9 | MAJOR | accepted | §0: three rows added (template-grid arm C, the 11-01 replay by era, the stage-7 clean-winner and 8-daily-range ratios) with the ticker / break-day overlap counted on keys only. T1 and V1 marked partly foreseen. |
| 10 | MAJOR | accepted | F1 is a real fork: both columns in §1, both calibrated in §6; (b) got its own embargo (E ≤ 2019-10-04, VOL n = 732, not 808). The script refuses to run until the ruling line is filled. |
| 11 | MAJOR | accepted | §1: the trailing cut is pre-registered from choose features (5.885% / 5.275%); a NAMED SETUP needs the pick's sign on it (row 1), else row 2. |
| 12 | MAJOR | accepted | Positive-after-slippage is a requirement of "proven" and of row 4; 0.10 of a daily range for names under $5. |
| 13 | MAJOR | accepted | §7: the gate is hand-built cases with typed-in answers plus a synthetic universe pushed through the run's own loader; the simulation uses the run's own library, not the design script's walk. |
| 14 | MAJOR | accepted | The sealed era-B file was copied to `apollo_data/cb702/sealed/`, path and sha256 pinned in the run, max date asserted on every row, never regenerated. |
| 15 | MINOR | accepted | §3 corrected: V0 moves the stop to the fill; the −0.12R test is cited. The vault's 10-19 page still reads as if the original stop was adopted — flagged to the operator, not edited here (outside this task's files). |
| 16 | MINOR | partly | V4 is description only; D1 (V0 with his faster trail) and V5 isolate two of V1's four changes. "V0 without the session leg" is NOT built — the registered walker cannot express it without being re-coded; it is on the untried list. |
| 17 | MINOR | accepted, corrected | In V2 / V3 the session-3 leg can never fire (a +1R touch has already sold the part; no touch means the stall cut sells all), so there is no half-sized session leg to disclose. Stated in §3. |
| 18 | MINOR | accepted | V6's exit is stated exactly (close of session 20, or the open of 21 on a session-20 trail signal); V6 is left out of "open at 60". |
| 19 | MINOR | accepted | Unsettled windows: how they are booked, their share per third, a settled-only reading; the "few delisted names" tag is carried to the first choose half. |
| 20 | MINOR | accepted | Student-t with (blocks − eras) degrees of freedom; SE = the larger of 1.35 × the block bootstrap and the two-way clustered SE. |
| 21 | MINOR | accepted | A target-first bound and the share of events it touches are printed per variant; a verdict that changes under it is tagged "depends on bar order". |
| 22 | MINOR | accepted | `_BASE` is swapped inside a try/finally that asserts the registered arm before and after each walk (tested with a walker that raises). |
| 23 | MINOR | accepted | Share open at 60 per variant, and a 120-session description reading on the events whose bars allow it inside the set's cap. |

## Judgment calls still open for the freeze review
1. Confirm on 2021-24 (F1a) although their big-winner flags per third, the live exit's sign and arm C were seen (§0).
2. The one-daily-range stop as the anchor for every exit comparison (F2).
3. The minimum gain: 0.10, 0.13 for V9 (0.10 plus an offset that was measured but not explained), and F5's 0.05 for V2 / V3.
4. The slippage reading as an arithmetic adjustment rather than a re-walk with shifted fills.
5. The trailing cut as the choose years' 2/3 quantile (one number, not a search).
6. The 1.35 multiplier and the t reference rest on a guessed path model (§6 item 8 shows where the SE is thin: V6, and everything under F1(b)).
