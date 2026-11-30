# HTF candidates, round 2: Leif Soreide's flag definition re-read so it keeps his own buys, same entries and exits (prereg, FROZEN before any result)

**Scoreboard row:** none on the 236-call frame — layer: selection (the one layer changed: which flags are candidates). High tight flag is a separate setup from the breakout rows on `docs/analysis/breakout_scoreboard.md`; that file is not edited. The fixed frame is the two previous studies' (`htf_inside_day_entry_prereg_2026-11-29.md`, `htf_soreide_definition_prereg_2026-11-29.md`): three entries, two exits, two eras, one bar — imported unchanged.

- **Why:** round 1 read "NULL — too few to read", and its own recall check showed the frozen rules rejected all three of Soreide's in-window example buys at the flag-length rule. This round scores the definition on the labelled examples FIRST (no returns), fixes the pole-top / flag-start reading on that score alone, then runs the same test once.
- **Status:** the definition, the recall table, the bar and the stop rule are frozen in this commit with the probe `scripts/probes/_htf_soreide_def_r2_1129/run.py`. No outcome of any round-2 candidate has been computed or seen. Before the freeze: the recall stage (bars up to each label day, gates only), a structure-only scan of the first 1,500 tickers run AFTER the definition was chosen (counts below), and a dry run of the read stage with the settle function replaced by a constant (plumbing only).
- **THE LINE:** read-only evidence, $0. Nothing in `agents/` changes. A new candidate definition is a detection-criterion change needing his sign-off and CHANGE_PROCESS regardless of the result.
- **Third party:** Leif Soreide's definition, NOT Qullamaggie's. Source: `docs/methodology/operator_shared_notes.md`, "2026-11-29 — Leif Soreide's HTF guide".

## Method and population

- **Bars:** the previous studies' pull of `mi_daily_closes` (read-only, 2026-11-29, n = 14.2M rows, 2021-09-07 to 2026-11-27), same files.
- **Labelled set (recall only):** every dated high-tight-flag example the repo holds inside the bars' range, n = 6 (table below), plus n = 5 "not a high tight flag" names. Searched: `docs/methodology/operator_shared_notes.md` (HTF entries 2026-06-22 onward), `docs/setups/htf.md`, `tests/fixtures/htf_labelled.py`, `docs/analysis/htf_surfacing_gap_2026-08-25.md`, `~/trading_vault` (grep "HTF" / "high tight").
- **Population A (reference, ours):** the first study's — every (ticker, day) the shipped detector reads TIGHTENING or COILED (`out/scan.pkl`, read-only).
- **Population L (round 1, reference):** `out_soreide/scan_l.pkl`, read-only.
- **Population L2 (judged):** every (ticker, day i) passing the rules below, read from bars up to and including day i only.
- **Universe, eras:** unchanged — the #610 organic floors; era by ENTRY date, fit 2021-09-07 .. 2024-12-31, confirm 2025-01-01 .. latest read ONCE after the fit verdict is committed.

## Step 1 — recall on the labelled examples (no returns read)

### The labelled set

| # | example | label day | kind | source | in his hands? |
|---|---|---|---|---|---|
| 1 | ASTS | 2024-07-23 | Soreide buy | his guide (shared notes 2026-11-29) | n = 1 buy |
| 2 | CDNA | 2026-08-19 | Soreide buy | his guide + his 08-25 post (`htf_surfacing_gap_2026-08-25.md`) | n = 1 buy |
| 3 | CDNA | 2026-09-04 | Soreide buy (re-buy after a failed breakout) | his guide | n = 1 buy |
| 4 | MRNA | 2026-09-17 | Soreide called it a high tight flag (chart dated 09-16), no dated buy | shared notes 2026-09-17; a second trader's post 09-24 names the same flag | n = 1 call |
| 5 | HNGE | 2026-08-24 | a trader (not Soreide) called it | `tests/fixtures/htf_labelled.py`, shared notes | n = 1 call |
| 6 | HTFL | 2026-10-20 | the operator's own words ("htf breakout") | shared notes 2026-10-20 | n = 1 call |

- Outside the bars: CELH 2020-06-18 (his guide), not scoreable. Not labels: GH and HNGE 2026-06-27 (labelled consolidation, not HTF), HPE (a pointer).
- **Scoring rule, written before scoring:** an example is KEPT when the session BEFORE its label day is a candidate day (both frozen entries act on the session after a candidate day).
- **The set is thin: n = 6, four of them Soreide's (three buys). Everything chosen on it is exploratory.**

### The pole-top reading that was fixed

- **Round 1:** pole top = the highest high of the last 65 sessions, so any new high inside the flag restarts the count.
- **Round 2:** take M = the highest high of sessions i−65 .. i. The pole top P is the first session of that window whose high is within X of M (high >= M / (1 + X)), stepped forward while the next session's high is higher (so P is a peak, not a session part-way up the pole). Highs up to X above the pole top do not restart the flag.
- **Grid, fixed before scoring:** X = 0%, 3%, 5%, 8%, 10%, 15%; flag length 15–25 and 10–25 sessions from P.

Examples kept per setting (of n = 6 labelled; all six columns use every other round-1 rule; "wedge off" drops round 1's rising-wedge rule):

| X | 15–25, wedge on | 15–25, wedge off | 10–25, wedge on | 10–25, wedge off |
|---|---|---|---|---|
| 0% (round 1) | n = 0 | n = 0 | n = 1 (CDNA 08-19) | n = 1 |
| 3% | n = 0 | n = 0 | n = 1 (CDNA 08-19) | n = 1 |
| 5% | n = 0 | n = 0 | n = 1 (CDNA 08-19) | n = 1 |
| 8% | n = 1 (CDNA 09-04) | n = 1 | n = 2 (both CDNA) | n = 3 (both CDNA, ASTS) |
| 10% | n = 1 (CDNA 09-04) | n = 1 | n = 2 (both CDNA) | n = 3 (both CDNA, ASTS) |
| 15% | n = 1 (CDNA 09-04) | n = 1 | n = 2 (both CDNA) | n = 2 (ASTS fails the pullback and depth rules) |

### The choice, made on recall only

- **X = 10%, flag length 10–25 sessions, rising-wedge rule off.** It is the only family on the grid that keeps all three of his buys (8% scores the same; CDNA 09-04 needs 7.9%, so 8% keeps it by a tenth of a point and 10% is taken; 8% is reported).
- **It keeps n = 3 of 6 labelled examples — under the 70% target, and no setting on the grid reaches it.** MRNA misses on depth and volume, HNGE on length, HTFL on length and base high. No rule was loosened to pick those up.
- **ASTS is kept on a flag he did not draw.** He marks the flag from the 06-18 top (about 25% deep); this reading takes the 07-08 high as the top (10 sessions, 12.8% deep), exactly on the 10-session floor. Reading his marked flag (X = 15%) fails two more rules. So "keeps his three buy days" is true; "reads his three flags as he draws them" is true for CDNA only.
- **All n = 5 "not a high tight flag" names stay rejected** on each of the 5 sessions to their label date (NCI, ATAI, OUST, SHAZ, REPL), wedge rule off.

Per-gate table at the chosen setting (candidate day = session before the label day):

| example (n = 1 each) | pole top read | flag length | length 10–25 | pole >= 90% from low | >= 90% from base high | pullback in pole | depth <= 25% | volume dries up | trend stack | wedge rule (OFF, shown only) | kept | reads his marked flag |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ASTS 2024-07-22 | 07-08 at 13.09 | n = 10 sessions | pass | pass (6.2x) | pass (5.3x) | pass (48% give-back) | pass (12.8%) | pass (0.36) | pass | FAIL | yes | no (he: 06-18 top, ~25% deep) |
| CDNA 2026-08-18 | 08-03 at 49.76 | n = 11 sessions | pass | pass (2.3x) | pass (2.2x) | pass (32%) | pass (10.4%) | pass (0.80) | pass | pass | yes | yes (he: 08-03 top, 11 bars, 9.5%) |
| CDNA 2026-09-03 | 08-03 at 49.76 | n = 23 sessions | pass | pass | pass | pass | pass (13.0%) | pass (0.93) | pass | pass | yes | yes (same flag, after the failed 08-25 breakout) |
| MRNA 2026-09-16 | 08-19 at 176.66 | n = 19 sessions | pass | pass (3.4x) | pass (2.2x) | pass | FAIL (27.2%) | FAIL (1.24) | pass | pass | no | yes (he: 26%, "a touch deep") |
| HNGE 2026-08-21 | 07-01 at 86.66 | n = 36 sessions | FAIL | pass (1.93x) | pass (1.91x) | pass | pass (22%) | pass (0.73) | pass | pass | no | n/a |
| HTFL 2026-10-19 | 08-25 at 51.19 | n = 38 sessions | FAIL | pass (2.1x) | FAIL (1.44x) | pass | pass (14.4%) | pass (0.88) | pass | pass | no | n/a |

- **Misses per gate (of n = 6):** length n = 2, depth n = 1, volume n = 1, base high n = 1, every other gate n = 0; the wedge rule would have missed n = 1 (ASTS).
- Output: `<scratchpad>/htf_inside/out_r2/recall.txt` (every grid cell, every gate).

## Step 2 — the frozen definition (Population L2)

| # | Rule on day i | Change from round 1 |
|---|---|---|
| 1 | **Pole top P** as above, X = 10%, window i−65 .. i | CHANGED (was: the highest high, no tolerance) |
| 2 | **Flag length** i − P is 10 .. 25 sessions | CHANGED (was 15 .. 25); his own CDNA chart marks an 11-bar flag |
| 3 | **Pole low** = latest lowest LOW of P−40 .. P−1; P's high / pole low >= 1.90 | same |
| 4 | **Base high** = highest CLOSE of the 20 sessions before the pole low; P's high / base high >= 1.90 | same |
| 5 | **No pullback inside the pole** giving back more than 50% of the gain so far, judged once the pole is 25% off its low | same |
| 6 | **Flag depth** <= 25%: the deepest fall inside the flag from the highest high so far (P included) | CHANGED in measure only (was: lowest low against P's high); identical when no later high tops P |
| 7 | **Volume dries up:** mean volume of P+1 .. i < mean volume of pole low+1 .. P | same |
| 8 | ~~Not a rising wedge~~ | DROPPED from the judged definition (it rejects his ASTS buy at every X); reported with it on |
| 9 | **Trend:** 50-day average close > 150-day > 200-day, 200-day higher than 21 sessions ago | same |
| 10 | **Liquidity:** the universe floors | same |

- **One flag, one trade per entry.** A flag is ticker + pole-top date, as before. Because the top can now move later as new highs come in, a later trade by the same entry on the same stock is dropped when its pole top is dated on or before the earlier trade's entry day. n counts trades after that drop; the number dropped is reported.
- **What the entries read on an L2 day** (imported convention, unchanged): flag high / flag low = highest high / lowest low of P+1 .. i−1; the hybrid's 15% depth split = 1 − flag low / P's high (the imported function — not rule 6's running-high measure); the 10- and 20-day averages are the detector's own.
- **Entries and exits — held fixed, imported:** Arm B (first break of the flag high on volume, `prepare_htf_breakout_order`), Arm S (Soreide's inside day on dead volume, on an L2 day), Arm H (his hybrid); E1 (+3R / −1R, 12 sessions) and E2 (primary: sell 40% on day 3–5, stop to breakeven, 10/20-day EMA trail, 120 sessions, entry-day stop = −1R). A trade needs 12 forward sessions.

### Reported, not judged

- **L2n** = L2 with length 15–25. **L2w** = L2 with the wedge rule on. **L2a** = L2 with depth up to 30% when the pole is >= 300% from the base high. **L2x8**, **L2x3** = L2 at X = 8% and 3%.
- A and round-1 L beside L2; A restricted to entries after L2's first possible day (the 200-day rule needs 221 bars).
- Per population × arm × exit: n, mean R, median R, win rate, share >= +3R, share >= +5R, sum R, mean R without the top 5 trades, best trade; E2 as shipped (no entry-day rule); bootstrap 95% interval on the L2−A gap (10,000 resamples, seed 1129); overlap of L2 with A; the Nasdaq split; order-flow counts; whether a frozen entry buys his three buy days.
- **Sanity draw (fit era):** the L2 trades of Arms B and S, one per (ticker, flag), sorted by ticker / entry date / arm, shuffled with seed 1129, first three; if none is a non-stop-out (E2 not an entry-day stop and R above −0.9) the third is replaced by the next non-stop-out in the shuffled order. Values recomputed from the raw csv with separate code.

## The bar (frozen — the previous prereg's, unchanged)

- **WIN (fit era, E2):** any of Arms B / S / H on L2 has mean R >= +0.25 with n >= 30 trades AND its mean R exceeds the same arm on A by >= +0.25R.
- **HOLDS (confirm era, E2, read once):** that arm's mean R on L2 > 0.
- **Anything else is NULL:** "too few to read" when no arm on L2 reaches n = 30; "no edge" when an arm has the trades and misses the returns bar. Three arms are judged, so one passing by chance is more likely than one of one.
- **STOP RULE (frozen):** if the fit era reads NULL of either kind, **the HTF candidate-definition track stops here** — no round 3 on this definition, and the result section will say so. The confirm era is still read once, for the record.
- **Expected before the run:** still thin. The structure scan of the first 1,500 of 20,507 tickers (all eras, run after the choice above, no outcomes) found n = 217 L2 candidate-days on 25 pole tops (round 1's same smoke: n = 49 on 12), n = 11 first flag-high breaks of which 5 are refused on stop width, n = 12 inside-day signals; in the fit era that is n = 1 / 2 / 1 trades for B / S / H on those tickers. Scaled up: roughly 15–30 fit-era trades per entry — at or under the 30 the bar needs. No rule was changed after seeing these counts.

Smoke gate counts (first 1,500 tickers, X = 10%; first failed gate per pre-screened universe day, in this order): not enough history n = 4,242; flag length outside 10–25 n = 12,355; pole under 90% from the low n = 1,436; flag deeper than 25% n = 3,167; flag volume not below the pole's n = 557; trend stack n = 562; pullback inside the pole n = 254; pole under 90% from the base high n = 282; passes all n = 217 (of which n = 89 would fail the dropped wedge rule).

## What this does not answer

- **Whether this is Soreide's flag as he would pick it.** The definition was fitted to three buys in two stocks, and it reads only CDNA the way he draws it. Rules 4, 5 and 7 are still my daily-bar readings of one-line statements; his judgement calls (overhead supply, a new story, earnings, the second stacked flag) are not modelled.
- **A 10% tolerance is not "marginal".** It also covers a failed breakout that falls back into the flag (his own CDNA and ASTS re-buys), and it lets the pole top sit up to 10% under the window's high.
- **The length floor of 10 sessions is under his stated 3–5 weeks**; it is there because his own textbook example was bought on session 12.
- **MRNA, HNGE and HTFL stay missed**, so half the labelled set is outside this definition.
- **His own stop and sell rules:** entries and exits are ours as the first study froze them.
- **Intraday truth:** fills, the entry-day stop and dead volume are read from daily bars.
- **2021 and early 2022:** the 200-day rule cannot be computed before 2022-08-11 for a stock with bars from the start of the pull.
- **Small samples:** under 30 trades a mean R describes those trades, not the setup.
- Fit-era trades entered late in 2024 use 2025 bars for their exits.
