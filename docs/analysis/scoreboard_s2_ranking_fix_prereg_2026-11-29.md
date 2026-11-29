# Scoreboard S2 — a changed order for our breakout list, judged on Qullamaggie's buys: pre-registration (2026-11-29)

⛔ STOPPED 2026-11-29 BEFORE THE FREEZE: the best fit-year gain (+5 points, in-sample, after ~50 variants) cannot reach the +10 bar, so the check years 2021-24 were not spent (his ruling: anything that does not get better is stopped). Recorded as row S2 on docs/analysis/breakout_scoreboard.md.

**Scoreboard row:** S2 — layer: selection, on docs/analysis/breakout_scoreboard.md

**Status: REGISTERED, NOT FROZEN, NOT RUN.** Every number below was computed on 2017-2020 only. No night that holds
one of his 2021-2024 buys has been built, ranked or counted beyond the fixture's own buy dates. Three check-year
nights that hold NO buy of his were built to prove the stores load (`s2_smoke_b.txt`: list sizes only). Research only: nothing here
changes or proposes a live ranking, entry, stop, exit, size or safeguard (THE LINE). His ruling 2026-11-29: *"we either
get better or get it right, anything else must be stopped immediately."*

## In plain words

- **The question:** the night before each of Qullamaggie's buys, does a changed order of our list put his buy inside
  the first 5 names that break out the next day more often than the live order does? 5 = the paper slots.
- **Why not an R number:** row 0's +0.64R rests on one trade (SOL 2020-12-14, +71.6R; without it +0.23R; without the
  top three +0.10R against random +0.12R). An R number on the 236 calls cannot judge a ranking, so S2 is judged on
  selection directly.
- **The live order on 2017-20 (B0):** 97 of his 212 listed, narrow buys are in the first 5 (45.8%), 133 in the first 10,
  median rank 6 among a median 108 eligible names.
- **The chosen order on 2017-20:** 108 of 212 (50.9%), 141 in the first 10, median rank 5: +5.2 points, and that
  number is flattered (the two inputs and the knob were picked on these same 212 buys). The honest fit-year read is the
  plateau's range, +2.8 to +5.7 points.
- **Ranked among ALL narrow names instead of only the ones that break out, the chosen order is WORSE than the live one**
  (49 against 57 of 212 in the first 5).
- **Stated before the check: the fit years do not show the +10 points the decision needs.** No candidate did. The check
  is run once anyway, because the rule is the rule; the expected result on this evidence is STOP.
- **Action from him: none now.** The main loop freezes this doc and runs the check once.

## Method and population

- **Population:** his 757 breakout buys — `tests/fixtures/qm_breakout_scorecard/buys.tsv` (n = 269 dated, the buy day
  E) and `buys_undated_widened.tsv` (n = 488, a window `lo..hi` of 1-5 sessions), the two files
  `docs/analysis/cb_qm_buy_confidence_2026-11-11.md` names. A buy dated 2025-01-01 or later is dropped at read and the
  drop is asserted (0 dropped: the latest buy is 2023-12-14). 2025-26 is sealed and is not opened.
- **Years, on a fixture field alone** (dated: E; widened: `hi`): FIT 2017-2020 n = 462; CHECK 2021-2024 n = 295
  (2021: 254, 2022: 33, 2023: 8, 2024: 0); outside 2017-24: 0.
- **The list each night** = our live list, built by the live code through S1's own driver
  (`scripts/probes/_scoreboard_s1_1129/s1_run.py` is imported; its `live_night` driver, `breakout_v1.v1_gates`,
  `breakout_v1_list.night_cross_section` / `evaluate_members` / `rank_all`, the pick model, `narrow_of`), version
  `breakout_v1.5-narrow` asserted at run time. Bridge: on S1's 170 calls of 2017-20 the on-list flag, the narrow flag,
  the list rank and the list size are identical to S1's published file (`s2_bridge.txt`, n = 170, 0 mismatches).
- **Stores:** era A (`cb702_pre_v2`, 2016-01-04 .. 2022-06-30) for every night whose breakout day it holds; the sealed
  era-B copy `apollo_data/cb702/sealed/cb702_daily_lt2025.csv.gz` for later nights (every row asserted before
  2025-01-01 on its date column, 8,619,626 rows). The unsealed cb702 export is never opened.
- **Script:** `scripts/probes/_scoreboard_s2_1129/s2_run.py` (`fit`, `smoke-b`, `--dry-run`, the check) on
  `s2_core.py`. Fit-year numbers: `s2_fit.txt`.

## Definitions (written before any B0 number existed)

| term | definition |
|---|---|
| night | D = the session before a session E of the buy's window |
| eligible that night | a name on our list that reads narrow AND breaks out on E by the live trigger (`breakout_triggered`: the day's high above the list level; E must be the name's next bar) |
| the buy's night | ranking-free: the FIRST E of its window on which the buy is on our list, narrow and breaks out; else the first E on which it is on our list and narrow; else the buy is not in the base |
| rank | 1 + the eligible names, other than the buy, that the order puts above it (ties by ticker, a name with no score last) |
| base | his buys on our list and narrow on their night (v1.5-narrow buys narrow names only) |
| **M** | the share of the base with rank 5 or better. Beside: rank 10 or better, median rank |
| intervals | paired by night: nights resampled with replacement, 10,000 draws, seed 1129, 2.5 / 97.5 percentiles |

## Baseline B0 — the live order, 2017-20

B0 = `breakout_v1_pick_model` (prod's ranking switch has no row = the pick model; read-only query 2026-11-29, S1's
record). It was fitted on his 2017-20 buys, so its fit-year M is in-sample.

| slice | n | B0 first 5 | share | B0 first 10 | median rank |
|---|---|---|---|---|---|
| all | 212 | 97 | 45.8% | 133 | 6 |
| dated | 112 | 50 | 44.6% | 70 | 6 |
| widened | 100 | 47 | 47.0% | 63 | 6 |
| broke out next day | 169 | 67 | 39.6% | 98 | 8 |
| did not break out | 43 | 30 | 69.8% | 35 | 3 |
| 2020 alone | 192 | 89 | 46.4% | 121 | 6 |
| big winners | 14 | 7 | 50.0% | 10 | 6 |

- His 462 fit-year buys: 212 on our list and narrow (169 broke out, 43 did not), 71 on the list but not narrow, 179 not
  on our list. Nights: 130.
- On the same base, n = 212: dollar volume puts 85 in the first 5, the order score 45.

## What separates his buys from the names B0 puts above them (2017-20, n = 115 buys outside the first 5)

- The names above his buys are more extended: further over the 21-day average (within-night rank 0.60 against his
  0.48), stronger over 1-3 months (0.60-0.77 against 0.48-0.60), nearer the 52-week high.
- They are also less narrow (narrow-ratio rank 0.28 against his 0.22). The pick model does not read the narrow ratio
  at all, and its weight on the 21-day-average distance is -0.07, near zero.
- With the live score held fixed, the inputs that still separate his buys from the eligible names are the 21-day-average
  distance, the distance to the level and the narrow ratio (`s2_explore2.txt`).

## The three candidates (one knob each; 2017-20 only; n = 212, B0 = 97 in the first 5)

**More than three things were looked at before these three were named** (all on the same 212 fit-year buys;
`s2_explore2.txt` .. `s2_explore4.txt`): 20 single inputs each tested for signal beyond the live score, 15 of them as a
one-knob term, 7 mixes of one to four inputs, 4 refit input sets and 3 refits of correction terms on the live score. The three below are what was kept. So C1 and
C2 are POST-SELECTION numbers: their inputs were chosen in-sample, and their fold rows are not out-of-fold tests.
Only C3's row is out of fold.

| candidate | knob | range that beats B0 | best | first 5 at the pick | vs B0 (C1, C2: in-sample, post-selection; C3: out of fold) |
|---|---|---|---|---|---|
| C1: live score − knob × narrow rank | 0.25 .. 8 | 0.75 .. 2.5 | 106 at 1.5 | — | +2.8 to +4.2 points (n = 212) |
| **C2: live score − knob × mean(narrow rank, 21-day-average-distance rank)** | 0.25 .. 8 | 0.25 .. 6 | 109 at 5 | **108 at 2** | **+5.2 points (95% +1.0 .. +9.4)** |
| C3: refit on the eligible names (the model's 16 inputs + narrow rank), out of fold | L2 0.3 .. 30 | 0.3 .. 3 | 106 at 0.3 and 1 | — | +4.2 points (95% −1.5 .. +10.1) |

- **The pick: C2 at knob 2.** Its plateau is the widest (0.75 .. 5 all read +2.8 to +5.7 points, n = 212), it also
  lifts the first 10 (141 against 133), and it has one free number.
- **Knob 2 is a local high, not a neutral middle:** its neighbours 1.5 and 2.5 read 105 and 103 against its 108. The
  knob was first set at 3 (107) and moved to 2 after the all-narrow reading below was seen (at 3 that reading is 45
  against B0's 57; at 2 it is 49). Read the fit-year gain as the plateau's +2.8 to +5.7, not as +5.2.
- Per time-ordered
  fold of nights (5 folds, about 42 buys each) it reads 25 / 19 / 19 / 24 / 21 against B0's 21 / 20 / 15 / 21 / 20.
- C3's row is out of fold while B0's is in-sample, so that comparison leans against C3; it still does not reach +10.

## The chosen ranking, exactly

`S2 score = pick_score − 2.0 × ( q_narrow + q_ema21 ) / 2`, highest first, ties by ticker.

| piece | definition |
|---|---|
| `pick_score` | the live pick model's score for the name tonight (`breakout_v1_list.rank_all`) |
| `q_narrow` | the rank, 0..1, of the name's narrow ratio (`breakout_v1.narrow_reading`) inside tonight's list, by `breakout_v1_list.pct_rank` (small ratio = small rank); an unscored chart reads 0.5 |
| `q_ema21` | the rank, 0..1, of the name's `vs_ema21_adr` (close minus the 21-day EMA, in daily ranges) inside the pick model's own rank population (tonight's list + the context-removed names) — the same rank the pick model already computes; blank reads 0.5 |
| no pick score | no S2 score; ordered after every scored name, by ticker |

Code: `s2_core.quiet_score(night, 2.0)`; the knob is `s2_core.LAMBDA`.

## The decision (written now)

- **PASS** = on 2021-24 the chosen order's first-5 share beats B0's by 10 points or more, AND the night-clustered 95%
  interval of the difference is clear of zero, AND on 2017-20 the chosen order is not worse than B0 (108 against 97:
  holds).
- **Anything else = STOP:** S2 is recorded as a stopped row on the scoreboard and nothing ships.
- **If PASS (a separate, later, registered step):** one R row on the 236-call frame, reported with and without SOL.
- The check is run ONCE. **Crash rule (S1's):** a crash before any check-year number prints → the trace is committed,
  the code-only fix is disclosed, the STOPPED file is kept as `s2_run.STOPPED.1.txt`, and the run is repeated once. A
  crash after a number prints → no rerun.

## Power (fit-year data and fixture counts only)

- 295 check-year buys; at the fit years' base rate (212 of 462) about 135 buys on about 83 nights.
- At that size the 95% half-width of the paired difference is about 5 points, so an observed +10 would clear zero.
- The fit-year gain itself is +5.2 points, n = 212.

## Judgment calls for the main loop to accept or change BEFORE the freeze

| # | call | why | reach |
|---|---|---|---|
| 1 | "eligible" = narrow list names that break out on E by the live trigger | S1's eligible set (the anchor's trendline rows) does not exist for the widened buys or for era B; this is the 11-12 / 11-13 studies' own "fire row" | median 108 eligible a night here against S1's 41 |
| 2 | the base keeps buys that did not break out by our trigger (n = 43 of 212) | the task's base is "on our list and narrow"; their rank is where they would sit among that day's breakers | B0 without them: 67 of 169 (39.6%) |
| 3 | a widened buy's night = the first window day it is listed, narrow and breaks out | needs no ranking, so B0 and the candidate read the same night | 100 widened buys in the fit base |
| 4 | era A serves every night it holds (to 2022-06-29), not `v1_replay`'s 2022-03-31 seam | that seam exists for forward bars; S2 reads none, and era B has under 200 sessions of history in 2022-04/05 | 8 check buys (2022-04/05) move to era A; 10 stay in era B, 2 of them on a night with 287 sessions (the pick model loads 300) |
| 5 | fit / check year of a widened buy = its `hi` | a fixture field; no bar decides membership | 2 windows straddle the 2020-21 year end and are check buys |

## Seen before this registration (disclosed)

- `scripts/probes/_717_rank2_1114/01_rank2.out`: on 2021-01..2022-03 the pick model put 41 of his buys in the daily
  first 5, dollar volume 47 (a different base: every fire, not narrow-only).
- S1's outcome-free table: his 2021 calls sat at a median rank of 8 among eligible names, 17 of 37 in the first 5.
- Neither was used to design a candidate: every candidate number above is 2017-20.

## What this does not answer

- **The gain depends on reading only the names that break out.** Ranked among ALL narrow names of the night (no bar
  of E read), the chosen order puts 49 of 212 in the first 5 against B0's 57 (n = 212, 2017-20): worse. Being less
  extended marks his buys among the names that break, not among the whole list. The check prints this reading beside.
- **Live slots fill in the order names break during the day**, not by list rank; S2, like S1, takes rank among the
  day's breakers. It is not a replay of the live slot order.
- **The fit years are B0's own fit years**, and 192 of the 212 base buys are 2020. One regime carries the design.
- **Only buys we already list are scored:** 179 of 462 fit-year buys are not on our list and 71 are listed but not
  narrow; no order can reach them. S2 does not measure the list rules.
- **The trigger is a daily-bar proxy** (the day's high above our level), not the intraday entry.
- **Not point-in-time:** security types, fund names and industry codes are as of 2026 (S1's table gives the reach).
- **2022-24 holds 41 of the 295 check buys and 2024 none**, so the check speaks mostly for 2021.
- **No return is read.** A PASS says the order keeps more of his buys, not that it pays.

<!-- FREEZE -->
## Freeze record

Empty until the freeze commit. The main loop pastes below this line every pin `s2_run.py --dry-run` prints under
"## Pins (sha256)", including `fit_numbers` and `doc_body`, commits, then runs
`python3 scripts/probes/_scoreboard_s2_1129/s2_run.py` once. Any edit above the marker, to `s2_fit.txt`, to a fixture,
a store or a module after that changes a pin and the run refuses before any check-year night is loaded.
