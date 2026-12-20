# #720 agenda reads — run 2026-12-20 (window 11-22 to 12-20)

Every number below is computed from this run's captured CSVs by `analysis/agenda_calc.py` (output `analysis/agenda_calc.out`,
no database, no network) unless a doc is cited. Regime: 25 of 26 window trades were alerted in Crisis, 1 in Correcting; the
market moved to Correcting this week. He expects momentum not to work in this phase, so no number here is a verdict on a
setup. Nothing in this file changes or proposes a rule; the two stop levels (a, d) are his call (THE LINE).

## (a) The two emergency stops that still go at the opening-range low

**What they are.** `agents/market_intelligence/broker/trade_stream.py:912` (a buy fills and no stop leg came back: a standalone stop is placed) and
`:1025` (the database write after a fill fails: a fallback stop is placed). Both place at the row's `orb_low`. The stop
watchdog stopped using `orb_low` on 11-21 (his ruling 11-20, `docs/setups/safeguards.md:498`): it places at the trade's own
last stop, `orb_low` only when the row carries none.

**The options.** (1) Leave both at `orb_low`. (2) The row's own stop (`stop_price`, written when the row is created), `orb_low`
only when the row has none — the watchdog's rule, so all the re-protect paths agree.

**What the data says.**

| Reading | Number | Meaning |
|---|---|---|
| MAGNA53 live fills in the capture | 26 | every real-money fill since 08-18 |
| `orb_low` above the signed stop | 26 of 26 | the signed stop is two opening ranges under the entry, so `orb_low` is always tighter |
| distance to `orb_low` as a share of the distance to the signed stop | median 0.52 (0.48 to 0.65) | an emergency stop there risks about half what he signed |
| fill-day low went under `orb_low` while the signed stop held that day | 8 of 26 | a stop at `orb_low` would have sold these on day 1: AMLX (+1.26R), MRNA 08-19 (+2.08R), OKTA (+1.36R), IRON (+0.70R) ended winners; SOLS, HUM, CRWV ended losers; XENE is open |
| breakout paper rows: `orb_low` equal to the row's stop | 39 of 45 | for this lane the two options are the same level; on the other 6 the row's stop is 3 to 31 cents under `orb_low` (the fill check kept all 44 stops it read, so that is not the cause; not traced here) |
| times either site fired in the window | 0 seen 11-28 to 12-12; the rest not captured | this run's captures do not pull `entry_fill_stop_remediated`; the 14-day probe of 12-12 (`scripts/probes/_reviews_1212/naked.out`) holds one row, ARQT 12-09 via `update_stop`, a different path (two ids that probe excluded are not visible here); the fallback PLAN #730 records (ARQT 12-10 09:00) is the watchdog |

Daily bars cannot place a low before or after the fill minute; the fills were 09:31 to 09:36 on all but one (review.md, "fill
minutes"), so the 8 of 26 is close to exact but not exact.

**One line for him:** the emergency stop on a fill with no stop attached, and on a failed database write, still goes at the
opening-range low — half the signed distance on every MAGNA53 fill — recommendation: the trade's own signed stop, the rule
he already set for the watchdog; his call.

## (b) Breakout rule variants side by side

`scripts/breakout_variant_scores.py` cannot run offline: it reads `mi_breakout_variant_path` over `DATABASE_URL`, and that
table is not one of the 17 captures. **Read instead from the weekly-review table given to this run** (17 recorded days,
11-25 to 12-18). It names `a_live`, `e`, `e2`, `e5`, `g` and one line for "b / d / f / h top 20"; `c_top10`, `e3_qm_plus2r`,
`e4_qm_combo` and `h_live_20pos` are not in what was given, and which of the `h_` rows the "h top 20" line covers is not stated.

| Variant | Replayed trades | R per trade | What it is |
|---|---|---|---|
| `a_live` | 27 | -0.50 | the paper rules as wired, replayed (narrow names, first to break at any rank, our exit) |
| `b` / `d` / `f` / `h` top 20 | 14 | -0.43 | only the night's top 20 may buy; the liquidity filter, the 30% cap and the more-positions rows read the same |
| `g_top20_cap30_speed` | 14 | -0.28 | top 20 with the speed trail (10-day for fast stocks, else 20-day) |
| `e_qm_rules` | 16 | -0.04 | top 20 with Qullamaggie's article exit (a third after 3 sessions, the rest on the 10-day) |
| `e5_qm_ifprofit` | 16 | -0.04 | the same, the third only when in profit |
| `e2_qm_original` | 17 | -0.06 | the same on the ORIGINAL list (no narrow filter) |

- **The rank cap alone moves little:** -0.50 to -0.43 a trade.
- **More slots bought nothing among the top 20:** the more-positions (`h`) rows read the same 14 trades and -0.43 as 5 slots,
  so inside the top 20 the slot count never bound.
- **The exit is where the rows separate:** the same top-20 names read -0.43 with the paper exit and -0.04 with the article
  exit, on 14 to 16 trades. That is the same direction as the forensic's "reached +2R to +6R and handed back" (6 trades).
- **Not comparable:** `a_live` (27 replayed trades) is a replay of the rules, not the book; the real narrow book closed 13
  trades at -0.78R a trade (-10.15R). Never set the two side by side.
- **No rule change:** 14 to 27 trades, 17 days, one regime (Crisis). The gap of 0.39R a trade on 14 to 16 trades is about 5.5R in
  all — one trade the size of MRNA's +6.2R peak makes or erases it; a reason to keep recording, not a result.

## (c) The narrow paper arm vs the ORIGINAL list's would-buy rows (upper bound)

**NOT CAPTURED:** the per-name `breakout_v1_original_would_buy` rows (break price, stop) are not in this run —
`capture/audit_breakout.sql` filters them out. What the capture does hold is the 15:55 `breakout_v1_entry_day` row, which
lists each day's narrow breakers and original-only breakers by name.

| Reading | Narrow (paper may buy) | Original-only (paper may not) | Meaning |
|---|---|---|---|
| name-days that broke their level, 15 sessions 11-30 to 12-18 | 866 | 741 | 46% of all breaks were names the narrow rule keeps paper out of |
| paper trades actually bought | 13 closed + 4 open | 0 | the arm is judged on its results (his 11-30 ruling): 13 closed, -10.15R, 9 full losses |
| like-for-like replay, top 20, article exit | -0.04R a trade (16) | -0.06R a trade (17, the whole original list) | one trade apart: no difference readable |
| STAND-IN on daily bars, breaks 11-30 to 12-04, 10 sessions after | 418 name-days | 238 of 409 readable | see below |
| - reached +1 daily range before a half-range stop | 36% | 30% | |
| - best high 2 daily ranges or more above the level | 24% | 18% | |
| - best high 4 daily ranges or more above the level | 2.6% (11) | 2.5% (6) | the big-move rate is the same |

- **The stand-in is weak and says so:** no break price or stop exists for these names here, so it buys at the list level (a
  lower bound of the real buy price), uses a stop half a daily range under it, and walks DAILY bars from the session after
  the break. No slots, no fills: an upper bound for both arms.
- **It is a biased sample of the original-only names:** daily bars were captured only for names that were at some point a
  trade or a missed-by-slots record, so 171 of 409 original-only name-days (42%) have no bars. The 238 readable ones are
  names that read narrow on other nights.
- **What can be said:** no sign in this month's data that the names the narrow rule keeps out did better than the names it
  keeps; no sign they did worse on big moves either. The would-buy row stays an upper bound.
- **Capture gap for the next run (not edited here):** add `breakout_v1_original_would_buy` to `audit_breakout.sql` and its
  tickers to `daily_bars.sql`.
- **The agenda's other item (tightening as a RANKING input, his open call of 11-25):** not read. It needs its own
  pre-registration before any read; none exists yet.

## (d) Stop width on the breakout paper book

**The fact on the agenda.** 35 closed paper trades (excluded list removed): median stop 0.52 of the stock's ADR; 26 of 35
ended as a full loss, 13 of them the same session. By version: v1.4 22 trades, median 0.61 ADR, 17 full losses (8 same
day); v1.5-narrow 13 trades, median 0.45 ADR, 9 full losses (5 same day).

**Not like-for-like with MAGNA53.** The MAGNA53 stop (about 1.2 ADR on era E, review.md) is two opening ranges under the
entry by construction; the breakout stop is the day's low at the buy, which is Qullamaggie's own rule. The gap in width is
the two rules, not a defect in one.

**Width against the stop-out rate, real trades (n small, versions apart):**

| Stop width | v1.4: trades / full losses / same day / peaked +2R | v1.5-narrow: trades / full losses / same day / peaked +2R |
|---|---|---|
| under 0.45 ADR | 5 / 5 / 4 / 0 | 6 / 6 / 4 / 0 |
| 0.45 to 0.55 ADR | 5 / 2 / 1 / 3 | 5 / 2 / 1 / 2 |
| 0.55 ADR and wider | 12 / 10 / 3 / 1 | 2 / 1 / 0 / 1 |

On the real trades width changed WHEN the loss came more than WHETHER: 11 of 11 lost under 0.45 ADR (8 the same day), and 11
of 14 still lost at 0.55 ADR and wider (3 the same day). The 10 in the middle band carry 5 of the 7 trades that peaked at
+2R. Ten trades a cell; no shape to read.

**Width against the outcome, 870 breakouts that found the paper book full (would-have rows, daily-bar stand-in, the break
day's own low counted):**

| Stop width | v1.4: rows / out the same day / +2R before the stop / reached +4R | v1.5-narrow: the same | median break minute |
|---|---|---|---|
| under 0.30 ADR | 67 / 45% / 34% / 18% | 88 / 55% / 26% / 17% | 11 (09:41) |
| 0.30 to 0.45 | 113 / 29% / 41% / 28% | 112 / 40% / 26% / 12% | 15 to 19 |
| 0.45 to 0.60 | 98 / 19% / 30% / 15% | 101 / 15% / 29% / 15% | 36 to 62 |
| 0.60 to 1.0 | 177 / 10% / 31% / 8% | 114 / 6% / 27% / 7% | 100 to 103 (about 11:10) |

- **A tight stop is mostly an early break.** The day's low at 09:41 is close; by 11:10 the day has made its range. Width and
  time of day cannot be separated in this table.
- **Same-day stop-outs fall steadily with width:** about half under 0.30 ADR, about 1 in 10 or fewer at 0.60 and wider. The share reaching +4R is lowest for the widest stops (8% and 7%).
- **The share that reaches +2R before the stop does not rise with width:** 26% to 41% in every cell.
- **In R the big moves sit in the tight stops** (8 to 9% reach +4R under 0.30 ADR against 2% at the widest). **In price they
  sit in the wide ones** (a move of 2 daily ranges before the stop: 8% under 0.30 ADR, 12%, 16%, 20% at the widest, both
  versions together). Sizing is by risk, so R is the money unit; the price view is what a fixed share count would see.
- **What the stand-in leaves out:** real fills and stop sales slip, and on a 0.25 ADR stop that is a quarter of the risk
  (the 11 real trades under 0.45 ADR averaged -1.27R, not -1.0R).
- **A 1.0-ADR stop walked on the real full losses (daily bars):** v1.4 — 14 of 17 still stopped, 3 held (KNSA, GKOS, VOR;
  best highs +1.8, +2.1, +3.4 daily ranges). v1.5-narrow — 5 of 9 still stopped, 4 held (SN, RYTM, APP, PEPG), but 8 of the
  9 have fewer than 11 sessions of bars, so that row is immature.

**What the existing studies already say (found before inventing anything):**
- `docs/analysis/cb_his_exit_2026-10-18.md:25-32, 142-146` (8,985 replayed breakouts, 2022-24): *"The wider stops do not
  help"*; flooring the day's-low stop at half an ADR (`lod_floor05`) reads -0.16R / 28% winners against -0.19R / 24% — a
  slightly better average and more winners — with fewer big winners (3.1% against 3.6% at +5R) and slightly less in price
  terms (-0.093 against -0.087 ADR). That replay did not measure the share reaching +2R.
- `docs/methodology/operator_shared_notes.md:2058`: median stop 0.43 to 0.52 ADR and 35 to 38% same-day stop-outs in every
  fifth of base tightness — the paper book's 0.52 ADR and 13 of 35 same-day (37%) are what the 2022-24 replay predicted.
- `scripts/probes/_cb_backtest/out/v2_1025/h60_report_pre.txt:219` (the hourly-entry replay): 6 of the first 8 names on the
  10R-and-more list had stops of 0.13 to 0.48 ADR — the tight stop is where the very big multiples come from.
- **The day's low on Qullamaggie's own buys** (`docs/analysis/cb_intraday_layer_prereg_2026-10-25.md:41, 288, 839`;
  `cb_reverse_engineer_his_rules_prereg_2026-10-24.md:825`): price traded under the buy-day low on 98 of 212 of his
  2021-22 buys (the undated set), and where it did he was still holding on 39 to 44% of them (20 to 33% on the untouched check set). The
  study's verdict on his stop is INCONCLUSIVE — no fixed intraday level is his stop. Our stop is a mechanical touch of the
  day's low; his was not.
- `docs/setups/consolidation_breakout.md:694-699` (test log 12-05, row R1): the one-ADR "stop too wide" refusal turns away
  15 of his 169 firing buys and 0 big winners.

**One line for him:** the paper stop (the day's low at the buy) sits half a daily range away and a tight one is usually out
the same day; on this month's 870 unbought breakouts a wider stop meant fewer quick losses but no larger share reaching 2x
risk, and the 2022-24 replay of a half-range minimum showed more small winners, fewer big ones and about the same money —
recommendation: keep the day's-low stop, and record the already-defined half-daily-range minimum (`lod_floor05`) as a
no-money variant beside the others so January has a real comparison; his call.

## The lens the runner flags: "missed by slots vs seated" (PROPOSE) — does it survive?

**What the runner read** (review.md:61, 82): 870 mature records of names that broke out with the 5 paper slots full, against
26 seated trades on the same days; +2R before the stop 32% against 31%, median best move +1.14R against +0.56R. Both
pre-registered conditions are met, so the verdict ladder prints PROPOSE ("re-examine the slot count / the order").

**It does not earn a proposal: it passes only on the retired rule version.** Each line from `analysis/agenda_calc.out`,
section LENS (the break day's own low counted — a stricter walk than the runner's):

| Cut | Left-out names: rows / +2R before the stop / median best move | Bought: trades / +2R / median | The registered test |
|---|---|---|---|
| both versions pooled (what the runner read) | 870 / 30% / +0.80R | 26 / 27% (7) / +0.56R | still passes |
| v1.4, the retired rules | 455 / 34% / +0.93R | 23 / 22% (5) / +0.54R | passes |
| v1.5-narrow, today's rules | 415 / 27% / +0.63R | 3 / 67% (2) / +2.67R | FAILS, at the plan's minimum of 3 bought trades |

- **The plan never pools versions**, and the runner's lens did: 23 of its 26 bought trades were bought under rules that
  stopped running on 11-30.
- **On today's rules the test fails** — the 3 bought trades did better than the 415 left out — on 3 trades, which is the
  floor the plan allows, not a reading to lean on either way.
- **The tail does not favour the left-out names** (best high before the stop over 10 sessions, corrected 12-20 after the
  verify — the first count stopped at the first +2R day): left out 126 of 870 (14%) reached +4R, bought 5 of 26 (19%); older
  rules 16% vs 17%, today's rules 13% vs 1 of 3. One bought trade is 4 points.
- **What the 870 are:** 426 names, about 48 a day against 5 slots, ranked down past #300 — not a set anyone could have
  bought. Inside the top 20 of the list there are 51 left-out rows (39% to +2R, 10% to +4R): the one cut that looks
  better, on 51 rows.
- **The runner's walk starts the session after the break**, so a name stopped out on its break day is walked as if alive.
  Counting the break day's low stops 25% of the left-out rows (31% of the bought) and takes their median from +1.14R to +0.89R.
- **The slot count is already under test** in the variant recorder: among the top 20, the more-positions rows read the same 14
  trades as 5 slots (section b). The any-rank 20-position row (`h_live_20pos`) is not in the table this run was given.
- **Verdict by inspection: WATCH, no CHANGE_PROCESS proposal this month.** "The names we seated were no better than the
  names we left out" is true of the old rule version in one regime, and not of today's. It becomes readable on the narrow
  rules when about 10 of their seated trades are 10 sessions old (3 today).
