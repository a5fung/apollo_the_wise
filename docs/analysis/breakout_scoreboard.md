# Breakout scoreboard — one fixed frame, one layer changed per row (2026-11-29)

His ruling 2026-11-29: *"we either get better or get it right, anything else must be stopped immediately."* Every
breakout study from today is ONE row here. A study on a different population, or one that changes two layers at once,
does not run. Gate: `scripts/check_analysis_doc.py` check 4.

**Ruling 2026-12-21, amends the line above:** asked *"Shall I replace the one-test-set rule with this wider set and run that first test?"*, he answered
*"ok"*. New selection rows run on the WIDE FRAME below. Still one layer per row, still one fixed frame; the 236-call rows stay as they are.

## Method and population
**The frame (fixed):** Qullamaggie's 236 stream calls, 2017-21, replayed from stored minute and daily bars on the
first-replay account (`tests/705_qm_replay_his_calls.md`, Apollo `docs/analysis/cb_qm_replay_prereg_2026-10-23.md`). n = 236 calls,
174 filled. Unit: mean R per filled trade and the account multiple, same account settings on every row.
**The wide frame (from 2026-12-21):** every candidate breakout 2017-03-02 .. 2021-12-31 in `cb702_pre_v2`, 80,930 rows on 1,218 days, same entry, stop,
exit and account. Build on 2017-20, check once on 2021. Every row also reports how many of his 236 calls it keeps. The sealed 2025-26 data stays shut
until he rules on a trigger for this frame.
⚠ **2026-12-21, found by L1:** this frame is TRENDLINE breaks. It holds 27% of the times a list name traded above Apollo's own buy level, so a result here is not a result for
what Apollo buys. No further row runs on it until he rules on the frame.
**The own-buys frame (2026-12-21, his "Yes" to rebuilding the test set on Apollo's own buys):** the live nightly list rebuilt for 1,219 sessions, narrow names that trade above Apollo's own level, today's live
entry, stop and exit on minute bars; n = 39,706 in 2017-20, 19,023 in 2021 (unread). Unit: R on the risk the order was sized on, 2c a share: **not comparable with the rows above A0**. Selection rows are judged on the
no-slot book (it sees 0.11R between two even halves, only 0.3-0.4R for a day-matched 27% group: measure each rule's detectable gain blind before registering it); a rule must help in 3 of 4 years, then once on 2021. Doc: `scoreboard_own_frame_prereg_2026-12-21.md`.
Layers: **selection** (which names), **entry** (buy point + stop), **exit** (sells). A row names the ONE layer it swaps.

## Rows
| # | Layer changed | Selection | Entry | Exit | n | R per trade | Account | Source |
|---|---|---|---|---|---|---|---|---|
| 0 | — (anchor) | his calls | ours (ORB) | ours (live) | 174 filled | **+0.64** | **1.85x** | 705_qm_replay_his_calls |
| 0c | selection → random same-day breakouts (control) | random | ours | ours | 17,939 | +0.12 | 1.11x median | same |
| E1 | entry → buy-stop at the level | his | buy-stop | ours | 216 filled | — | 1.27x (worse) | 705_qm_replay_execution_fixes |
| E2 | entry → up to two re-entries | his | + re-entries | ours | — | — | 1.63x (worse) | same |
| X1 | exit → 30% position cap | his | ours | + cap | — | — | **2.04x (better: new anchor for exit rows)** | same |
| X2 | exit → speed trail (on X1) | his | ours | speed trail | — | — | **2.20x (better)** | 705_qm_replay_round3 |
| X3 | stop → base low (on X1) | his | base-low stop | ours | — | — | 1.43x (worse) | same |
| S1 | selection → OUR live ranking on the same days (upper bound: model fitted on his 2017-20 buys) | ours | ours | ours | 175 filled of 236 | **+0.17** (2021: +0.03) | **1.11x = the random median** | scoreboard_s1_our_selection_prereg_2026-11-29 |
| S2 | selection → a ranking fix (narrow + less extended), judged on keeping his buys in our top 5 | fix | ours | ours | 212 of his 462 fit-year buys reach the ranking | — | — | **STOPPED before the check: best fit-year gain +5 points (in-sample, ~50 variants tried) vs the +10 bar** — scoreboard_s2_ranking_fix_prereg_2026-11-29 |
| G | selection → which list gates drop his 2017-20 buys (count only, no outcomes) | — | — | — | 250 dropped buys | — | — | daily range >= 4% blocks 70 (34 alone); narrow blocks 71 listed buys alone — scoreboard_list_gates_2026-11-29 |
| S3 | selection → measure the 4% daily range over the 60 sessions before the base (not the base itself) | gate | ours | ours | his 462 fit-year buys | — | — | **STOPPED before the freeze: free ceiling +2.4 points (21.0% → 23.4% at best; frees 15, drops 9 listed, 4 of them picked)**; Qullamaggie's own ADR is 20 days — scoreboard_list_gates_2026-11-29 §Follow-up |
| N1 | selection → a looser narrow limit (0.65-1.00 vs 0.60) | gate | ours | ours | his 462 fit-year buys | — | — | **STOPPED before the freeze: best +2.2 points in-sample (L 0.80) vs the +10 bar** — eligible names a night rise 108 → 156, so freed buys mostly miss the top 5 — scoreboard_n1_narrow_limit_prereg_2026-11-29 |
| W1 | selection → why he passed on the other breakouts of his buy days (his stream words; diagnosis) | — | — | — | 466 names he discussed on 118 days | — | — | a quarter 'not a setup', a quarter liked but not bought, 10% extended, 7% thin; his buys trade $158M a day vs $24M for the rest — scoreboard_w1_why_he_passed_RESULT_2026-11-29 |
| W2 | selection → what his 'not a setup' means and whether our checks see it (diagnosis) | — | — | — | 95 usable remarks | — | — | mostly LATE (broke out days ago / straight up / extended, 42) and NOT TIGHT (21); all 21 not-tight pass our narrow + tightness checks — scoreboard_w2_not_a_setup_traits_2026-11-29 |
| W3 | selection → his chart read as two checks: LATE (multi-day up, no rest) and WIDE END (wider bars at the end) | check | — | — | 42 late + 21 not-tight rejections, 162 buys, 94 liked | — | — | **STOPPED on the fit labels: late catches at most 24% (bar 50%); wide end costs 17% of his buys** — stream-day rejections look like the names he liked; his buys are bought inside the base — scoreboard_w3_late_and_wide_prereg_2026-11-29 |
| F1 | selection → not-stretched and liquidity filters at our buy night | filter | ours | ours | his 212 fit buys | — | — | **STOPPED on 2017-20 (no passing plateau)**; found: live has NO rank cap, so its buys come from deep in the list (ranks 21-253) — the 11-13 study puts that at the random floor (~4 of 138 his buys) vs 28 with a top-10 cap — scoreboard_f1_setup_filters_prereg_2026-11-29 |
| M1 | selection → a chart score learned from his buys (60 normalised daily bars) | model | ours | ours | his 212 fit buys | — | — | **STOPPED at Gate 1: +1.4 points out of fold (needs +10); blind check confirmed** — the 9th selection attempt to top out at +1 to +6 points on daily bars — scoreboard_m1_chart_model_prereg_2026-11-29 |
| B1 | selection → a FLAT-BASE reading (swing highs in one band AND swing lows in one band, band in ADR20) and WEEKLY readings, each alone and OR'd with narrow (#790, his 12-02 BB correction) | reading | ours | ours | his 462 fit-year buys; 100,033 list rows on 266 nights | — | — | **below the +10-point bar on every cell: best +1.5 points** (narrow OR weekly swings, 16 weeks); chosen daily flat (40 sessions, 2.5 ADR, plateau 2.0-3.0) narrow-OR-flat = 101 of 462 (+0.9), his buys on the narrow list 212 → 240, eligible names on his buy nights 108 → 138; flat admits his not-narrow buys at the same rate as other not-narrow names (lift ~1); BB 12-01 reads flat, so does VOR — `scripts/probes/_790_flat_base_1204/`. ⚠ The 269-dated-buy columns (`fixtures.py`) include 107 buys from 2021-23, read AFTER the band was chosen: the check years are now LOOKED AT for these readings (not spent on a choice). Blind recompute (Opus, own code) matched every cell; the 30-session 2.5-vs-2.0 pick is a near tie (2.0 → 101, +0.9) |
| B2 | selection → WEEKLY swings reading, PRE-REGISTERED grid (coverage-only choice, commit 0d1ee01c before scoring): 26 weekly bars, 2-week pivots, primary; 5.7% of list rows unscored (#790 reopened) | reading | ours | ours | same frame | — | — | **below the bar: +2.2 points** (narrow OR weekly at 0.7 = 107 of 462; his buys on the list 212 → 268, big winners 22 → 25 of 26, eligible names on his buy nights 108 → 155); alone 89 (−1.7); lift 1.10 (barely selects). BB reads on all 13 list sessions 11-12..12-01 (ratio 0.36-0.46, passes) — `scripts/probes/_790_weekly_widestop_1205/`. Blind recount (Opus, own code) matched every cell |
| B3 | selection → WEEKLY flat reading, pre-registered: 16 weekly bars, 1-week pivots, primary; 9.8% unscored (⚠ this cell's family was already seen on 12-04; the 20/26-week cells were not) | reading | ours | ours | same frame | — | — | **+0.0 points** (narrow OR flat at 2.0 = 97; on the list 241; eligible on his nights 134); alone 44 (−11.5). BB reads flat on all 13 sessions. Recount matched |
| R1 | refusal → the live STOP-TOO-WIDE skip (level − E's low > ADR20) applied to his firing buys (his 12-02 BB note) | refusal | ours | ours | his 169 buys that fire on their night | — | — | **refuses 15 of 169 (9 of the 97 picked; 0 big winners); 6 names refused a night of 54 eligible; buys we would place 67 → 60** — level lifted to E's open (closer to live's opening-range-high level). Minute check (exact live rule, 116 of 169 buys, not a random sample) against the LIST-LEVEL width proxy (11 refused): agree on 109 (6 both refuse, 103 both pass), 2 proxy-only, 1 minutes-only, 4 never broke. The list-level version reads 42, but 31 of those are gap-ups whose low stayed above the list level — adding that zero-range abstain moves 23 covered buys to 'daily refuses, minutes pass' and only 1 to 'both refuse': an artifact, not a row. Frame = his buys that FIRE on their night, so BB's own five refusals (never traded above its level) sit outside it. Not pre-registered (stated). Recount reproduced both |
| V1 | selection → our list ordered by its first-5-minute volume (share of the 20-day average) instead of the live ranking | order | ours | ours | 2017-20: 108 filled of 170 | +0.183 (S1 same years +0.235) | 1.156x (S1 1.055x) | **STOPPED at Gate A (2017-20), 2021 not read:** fastest third vs the rest +0.239R, 95% [-0.021, +0.544]. Beside: the narrow rule earns nothing among listed names (-0.007R). Blind recount matches — scoreboard_v1_opening_volume_prereg_2026-12-21 |
| L1 | WIDE FRAME: selection → our list vs every other breakout of the same day, 2017-21 (measurement) | ours vs rest | ours | ours | other days 2017-20: 7,978 vs 24,940 filled | -0.011 vs -0.021 | top 5 a day, all days 1.98x vs random median 0.99x (8% of draws at or above) | **FAIL: +0.062R, 95% [-0.039, +0.145], 2 of 4 years. After the fact: the narrow rule again earns nothing (-0.18 [-0.37, +0.03] against listed names that fail it). The ranking adds nothing proven (+0.110 [-0.221, +0.413]).** The frame holds only 27% of the breaks Apollo's own level would buy — scoreboard_l1_list_vs_random_prereg_2026-12-21 |
| A0 | OWN-BUYS FRAME anchor: Apollo's paper lane with today's list, entry, stop and exit, 2017-20, no breakers, full size (measurement) | ours (live list, narrow) | live | live `pp` | 1,094 filled (paper book); 16,385 (every name) | +0.055; +0.074 (treat both as zero) | **0.74x**, 71% drawdown | Qullamaggie's calls under the same level and rules +1.37R, n = 101, against +0.17R for same-day names: difference +1.20 [-0.04, +2.81], a lean only, three trades carry it — scoreboard_own_frame_prereg_2026-12-21 |
| V2 | OWN-BUYS FRAME: selection → only names whose first 5 minutes trade at least 3.3% of a normal day | A0 + busy open | live | live `pp` | days without his calls, 2017-20: 3,162 vs 8,621 filled | +0.122 vs -0.051 | every-name book, no account | **FAIL on 1 of 5 bars, STOPPED, 2021 not read:** +0.215R, 95% [-0.042, +0.511]; above zero in all 4 years; keeps 59% of his calls against 27% of all — scoreboard_v2_opening_volume_own_frame_prereg_2026-12-22 |

## What S1 says (2026-11-29)
- Our selection is worth what random same-day picks are worth: 1.11x against his 1.85x, +0.17R against +0.64R.
- The loss is the big winners: his calls hold trades up to +72R; our picks top out at +9.8R, with none at 10R or more.
- When our list picked one of his calls (39 of 236) those made +0.66R; the names it picked instead made −0.13R.
- Next row: fix the ranking so it keeps his calls (and their big winners) on the same frame; it must beat S1.

## What S2 says (2026-11-29, fit years 2017-20 only; 2021-24 not spent)
- Of his 462 buys in 2017-20, our list never shows 179 (39%), shows 71 but not narrow (15%), and ranks 115 of the remaining 212 outside the top 5 (25%): 97 of 462 (21%) would be picked.
- The ranking is the smallest of the three losses; the list gates drop more of his buys than the ranking does.

## What the anchor rests on (2026-12-21, `scripts/probes/_scoreboard_tail_1221/01_tail.txt`)
- One trade: SOL 2020-12-14, +71.6R. Without it row 0 reads +0.228R and 1.303x (n = 173), and S1 without its best +0.119R and 1.011x (n = 174).
- One year: 2020 holds 112 of the 174 filled calls and all of the net gain; 2021 (n = 50) lost 0.20R a trade.
- Our ranking is not where his winners are lost: his calls we would pick made +0.66R (n = 30), those ranked too low -0.11R (n = 79). SOL was listed but not narrow; SHOP 2017 and RCL were not on our list.

## The stop rule
- A row that is meant as an IMPROVEMENT and reads worse than the row it builds on is STOPPED: it does not ship and the
  line of work behind it ends there, recorded as a row.
- A row that swaps one of OUR layers in (S1) is a measurement of what that layer costs, not an improvement; the next
  row must fix that layer and beat it.
- Nothing ships to paper or live that has not beaten its row here.

## What this does not answer
- The 236 calls are 2017-21; 2022-24 has 9 calls only, so the frame cannot speak for the recent regime.
- Rows E1-X3 are copied from earlier registered replays; their n per row is in the source notes, not re-derived.
- The 262 panel buys (+263.5% under the written rules) are a different frame and are not mixed into this table.
