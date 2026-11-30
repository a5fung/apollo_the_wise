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

## RESULT

### Fit era 2021-09-07 .. 2024-12-31 — NULL, too few to read; the stop rule fires (written before the confirm era was read)

- **Verdict against the frozen bar: NULL — too few to read.** The re-read definition admits about four times as many candidate-days as round 1 and still no entry reaches the 30 trades the bar needs: 16 flag-high buys, 23 inside-day buys, 23 hybrid buys.
- **STOP RULE: the HTF candidate-definition track stops here.** No round 3 on Soreide's definition. The confirm era is read once below, for the record.
- **The one positive number is his own example.** The inside-day buy reads +0.41R on n = 23, and all of it is ASTS 2024-07-23 at +17.2R — the buy the definition was fitted to keep. Without it the inside-day buy reads −0.36R on n = 22; without the top five, −0.85R. That trade says his ASTS entry worked; it says nothing about the definition.
- **The flag-high buy and the hybrid lose** (−0.31R, −0.35R), with no trade at +3R or better.
- **Population sizes:** L2 candidate-days n = 670 fit / 859 confirm (round 1: 194 / 155; ours: 1,207 / 1,355), on 144 stocks and 200 pole tops across both eras; 60 stocks in the fit era, 33 of them also in ours. Across both eras: 77 first flag-high breaks, of which 31 refused on a stop wider than 8% and 2 unfillable; 70 inside-day signals, 26 cancelled under the inside day's low, 5 replaced by a newer one; 1 trade dropped as the same flag bought twice.

| population / arm | exit | n | mean R | median R | win (R>0) | >=3R | >=5R | sum R | mean R without top 5 | best |
|---|---|---|---|---|---|---|---|---|---|---|
| A (ours) / B flag-high | E2 (primary) | n = 55 | −0.03 | −0.29 | 33% | 2% | 2% | −1.8 | −0.38 | +9.6 |
| A (ours) / S inside day | E2 (primary) | n = 63 | −0.28 | −1.00 | 19% | 5% | 2% | −17.4 | −0.69 | +10.3 |
| A (ours) / H hybrid | E2 (primary) | n = 59 | −0.19 | −1.00 | 22% | 3% | 2% | −11.1 | −0.60 | +10.3 |
| L2 (his, re-read) / B flag-high | E2 (primary) | n = 16 | −0.31 | −1.00 | 19% | 0% | 0% | −5.0 | −1.00 | +2.8 |
| L2 (his, re-read) / S inside day | E2 (primary) | n = 23 | +0.41 | −1.00 | 26% | 9% | 4% | +9.4 | −0.85 | +17.2 |
| L2 / S inside day, without ASTS (not judged) | E2 (primary) | n = 22 | −0.36 | −1.00 | 23% | 5% | 0% | −7.8 | n/a | +3.2 |
| L2 (his, re-read) / H hybrid | E2 (primary) | n = 23 | −0.35 | −1.00 | 22% | 0% | 0% | −8.1 | −0.95 | +2.8 |
| L (round 1) / B flag-high | E2 (primary) | n = 3 | −0.60 | −1.00 | 33% | 0% | 0% | −1.8 | n/a | +0.2 |
| L (round 1) / S inside day | E2 (primary) | n = 4 | −1.00 | −1.00 | 0% | 0% | 0% | −4.0 | n/a | −1.0 |
| L (round 1) / H hybrid | E2 (primary) | n = 3 | −1.00 | −1.00 | 0% | 0% | 0% | −3.0 | n/a | −1.0 |
| A (ours) / B flag-high | E1 (+3R/−1R) | n = 55 | −0.18 | −1.00 | 27% | 9% | 0% | −10.1 | −0.50 | +3.0 |
| A (ours) / S inside day | E1 (+3R/−1R) | n = 63 | −0.13 | −1.00 | 24% | 19% | 0% | −8.0 | −0.40 | +3.0 |
| A (ours) / H hybrid | E1 (+3R/−1R) | n = 59 | −0.18 | −1.00 | 25% | 12% | 0% | −10.7 | −0.48 | +3.0 |
| L2 (his, re-read) / B flag-high | E1 (+3R/−1R) | n = 16 | −0.09 | −1.00 | 25% | 19% | 0% | −1.4 | −1.00 | +3.0 |
| L2 (his, re-read) / S inside day | E1 (+3R/−1R) | n = 23 | +0.06 | −1.00 | 26% | 26% | 0% | +1.3 | −0.76 | +3.0 |
| L2 (his, re-read) / H hybrid | E1 (+3R/−1R) | n = 23 | −0.02 | −1.00 | 26% | 22% | 0% | −0.4 | −0.86 | +3.0 |

- **Verdict inputs (E2, L2 against A):** flag-high buy gap −0.28R (bootstrap 95% −0.98 .. +0.48); inside-day buy gap +0.68R (−0.57 .. +2.52, the width is ASTS); hybrid gap −0.17R (−0.83 .. +0.50). No arm has n >= 30, so none is judged on returns.
- A and round-1 L reproduce the previous studies exactly (n = 55 / 63 / 59 and 3 / 4 / 3, same means).
- **Tail:** in 62 L2 trades across the three entries, two reached +3R (ASTS +17.2R, PRVB +3.2R, both inside-day buys) and one +5R. Take the top five out of any arm and what is left is close to all stop-outs (−1.00R / −0.85R / −0.95R).
- **Not judged — the variants, fit era, E2 (B / S / H):** length 15–25 (L2n) n = 11 / 10 / 13, mean −0.39R / −0.39R / −0.22R; wedge rule on (L2w) n = 10 / 17 / 16, mean −0.32R / −0.32R / −0.33R (it drops ASTS); ASTS depth allowance (L2a) identical to L2; X = 8% n = 17 / 25 / 24, mean −0.46R / +0.30R / −0.52R (ASTS again); X = 3% n = 20 / 20 / 24, mean −0.60R / −0.38R / −0.65R. No variant reaches 30 trades; every positive cell is the ASTS trade.
- Not judged: A restricted to entries after L2's first possible day (2022-08-11) reads n = 48 / 59 / 53, mean +0.06R / −0.29R / −0.17R.
- Not judged: on the management replay as shipped (no entry-day stop rule) L2 reads −0.23R / +0.65R / −0.06R; 6 of 16 flag-high buys, 4 of 23 inside-day buys and 8 of 23 hybrid buys traded through their stop on the entry day.
- Nasdaq split (not judged): 14 of 16 flag-high buys and 17 of 23 inside-day buys were entered with QQQ above both averages; the flag-high buys in that state read −0.45R.
- **Does a frozen entry buy his buy days?** ASTS: yes — the candidate day 07-22 is an inside day on the flag's lowest volume and the inside-day entry buys 07-23 at 13.13 (he bought near $13). CDNA is in the confirm era and is reported there.
- Gate counts, all eras (first failed gate per pre-screened universe day, X = 10%): not enough history n = 42,414; flag length outside 10–25 n = 113,356; pole under 90% from the low n = 12,836; flag deeper than 25% n = 28,299; flag volume not below the pole's n = 5,642; trend stack n = 4,869; pullback inside the pole n = 2,180; pole under 90% from the base high n = 2,718; passes all n = 1,529 (of which n = 616 would fail the dropped wedge rule).

Three L2 candidates drawn with seed 1129 from the 33 fit-era flags traded by Arm B or S (the third is a non-stop-out by the draw itself, no replacement). Every value was recomputed from the raw csv with separate pandas code (`<scratchpad>/htf_inside/out_r2/verify/check3.py`) and agrees with the probe:

| ticker, candidate day (n = 1 each) | pole | flag | trend (50 / 150 / 200-day, 200-day 21 sessions ago) | trade |
|---|---|---|---|---|
| CDXC 2024-11-20 | low 3.16 on 2024-09-11, base high 3.51, top 7.08 on 2024-11-06: 2.24x the low, 2.02x the base high; worst give-back 22% | n = 10 sessions, high 7.67, low 6.22, depth 12.1%; mean volume 1.17M vs 1.39M in the pole | 4.45 / 3.55 / 3.32, was 2.87 | inside day 7.61 / 7.26 on the flag's lowest volume; filled 7.61 on 11-21; 11-22 low 7.09 under the stop: −1R |
| VKTX 2023-01-17 | low 3.54 on 2022-12-12, base high 4.47, top 9.62 on 2022-12-30: 2.72x, 2.15x; worst give-back 19% | n = 10 sessions, high 9.40, low 7.97, depth 17.2%; 2.05M vs 12.55M | 5.72 / 4.07 / 3.67, was 3.16 | inside day 9.25 / 8.72; filled 9.25 on 01-18; 01-19 low 8.70 under the stop: −1R |
| IMVT 2022-12-12 | low 5.09 on 2022-09-30, base high 5.42, top 13.82 on 2022-11-28: 2.71x, 2.55x; worst give-back 31% | n = 10 sessions, high 15.02, low 12.40, depth 10.3%; 1.05M vs 1.36M | 11.63 / 6.90 / 6.48, was 5.68 | flag-high buy 15.02 on 12-13 (high 15.26, low 14.58, fillable), stop 14.18 (the 10-day average); trail exit 01-11, +2.30R (the exit path itself was not recomputed by hand) |

- **What the hand-check shows about the definition:** all three were taken on session 10, and in CDXC and IMVT the "flag high" (7.67, 15.02) is ABOVE the pole top read (7.08, 13.82) — the stock was still making highs inside the 10% tolerance. All three would fail the dropped wedge rule. This reading admits stocks that are still climbing, not only ones resting in a flag.

### Crashes and changes after the freeze

- No crash. No frozen rule changed. Added after the fit run, structure or arithmetic only: the "without ASTS" row, and the hand-check script.

### Confirm era 2025-01-01 .. 2026-11-27 — read once, after the fit verdict was committed (`652da4c7`)

- **Nothing to hold, and the confirm era agrees with the null.** Every L2 entry loses on the sourced management: flag-high buy −0.45R (n = 27), inside-day buy −0.46R (n = 13), hybrid −0.38R (n = 28). All three read worse than the same entry on our detector's candidates (−0.06R / −0.09R / −0.09R).
- **Final verdict against the frozen bar: NULL — too few to read. The stop rule holds: the HTF candidate-definition track stops here.** Across both eras the re-read definition gave 43 flag-high buys, 36 inside-day buys and 51 hybrid buys; three trades reached +3R and one +5R, and that one is his own ASTS example.
- **No tail to speak of in the confirm era:** best trade +3.1R (GLUE, flag-high buy); the inside-day buy's best is +1.7R; without the top five every arm is −0.79R or worse.

| population / arm | exit | n | mean R | median R | win (R>0) | >=3R | >=5R | sum R | mean R without top 5 | best |
|---|---|---|---|---|---|---|---|---|---|---|
| A (ours) / B flag-high | E2 (primary) | n = 68 | −0.06 | −1.00 | 21% | 4% | 3% | −4.0 | −0.56 | +13.1 |
| A (ours) / S inside day | E2 (primary) | n = 47 | −0.09 | −1.00 | 21% | 4% | 2% | −4.4 | −0.72 | +16.5 |
| A (ours) / H hybrid | E2 (primary) | n = 64 | −0.09 | −1.00 | 20% | 5% | 3% | −6.0 | −0.68 | +16.5 |
| L2 (his, re-read) / B flag-high | E2 (primary) | n = 27 | −0.45 | −1.00 | 19% | 4% | 0% | −12.1 | −0.86 | +3.1 |
| L2 (his, re-read) / S inside day | E2 (primary) | n = 13 | −0.46 | −1.00 | 23% | 0% | 0% | −6.0 | −1.00 | +1.7 |
| L2 (his, re-read) / H hybrid | E2 (primary) | n = 28 | −0.38 | −1.00 | 21% | 4% | 0% | −10.7 | −0.79 | +3.1 |
| A (ours) / B flag-high | E1 (+3R/−1R) | n = 68 | −0.11 | −1.00 | 28% | 13% | 0% | −7.8 | −0.36 | +3.0 |
| A (ours) / S inside day | E1 (+3R/−1R) | n = 47 | −0.15 | −1.00 | 21% | 21% | 0% | −7.0 | −0.52 | +3.0 |
| A (ours) / H hybrid | E1 (+3R/−1R) | n = 64 | −0.24 | −1.00 | 22% | 16% | 0% | −15.5 | −0.52 | +3.0 |
| L2 (his, re-read) / B flag-high | E1 (+3R/−1R) | n = 27 | −0.47 | −1.00 | 19% | 7% | 0% | −12.7 | −1.00 | +3.0 |
| L2 (his, re-read) / S inside day | E1 (+3R/−1R) | n = 13 | −0.38 | −1.00 | 15% | 15% | 0% | −5.0 | −1.00 | +3.0 |
| L2 (his, re-read) / H hybrid | E1 (+3R/−1R) | n = 28 | −0.47 | −1.00 | 18% | 11% | 0% | −13.1 | −1.00 | +3.0 |

- **Gap to ours (E2, bootstrap 95%):** flag-high −0.39R (−1.07 .. +0.23); inside-day −0.37R (−1.36 .. +0.48); hybrid −0.29R (−1.07 .. +0.39).
- **Not judged — the variants, confirm era, E2 (B / S / H):** length 15–25 n = 16 / 6 / 16, mean −0.51R / −0.15R / −0.34R; wedge rule on n = 18 / 6 / 17, mean −0.55R / −0.45R / −0.48R; ASTS allowance identical to L2; X = 8% n = 28 / 15 / 27, mean −0.47R / −0.54R / −0.39R; X = 3% n = 25 / 15 / 26, mean −0.56R / −0.43R / −0.54R. Every cell is negative.
- **His CDNA buys under our frozen entries:** 08-19 — the flag-high entry buys that day at 48.29 with the 10-day average as its stop (46.39) and is stopped the next day, −1R (he held, with his own stop). 09-04 — not bought: the flag-high entry had already used that flag, and 09-03 is not an inside day on our bars (its low is one cent under 09-02's).
- **Overlap, confirm era:** 76 of L2's 859 candidate-days are also ours; 58 of L2's 95 stocks appear in ours; 5 of the 27 flag-high buys and 3 of the 13 inside-day buys are the same trade as one of ours.
- Not judged: on the replay as shipped (no entry-day stop rule) L2 reads −0.19R / −0.16R / −0.12R; 6 of 27 flag-high buys and 7 of 13 inside-day buys traded through their stop on the entry day.
- Nasdaq split (not judged): 22 of 27 flag-high buys were entered with QQQ above both averages and read −0.63R; the 5 entered below read +0.36R on one +3.1R trade.
- One L2 trade per entry was still open at the last bar and is marked at the last close; one more (too recent for 12 forward sessions) is not counted.
- Per-trade files: `<scratchpad>/htf_inside/out_r2/trades_fit.csv`, `trades_confirm.csv`; logs `recall.txt`, `scan_log.txt`, `scan_smoke1500.txt`, `read_fit.txt`, `read_confirm.txt`; the hand-check `verify/check3.py`, `verify/check3_out.txt`. The previous studies' folders were read, not written.

### What the two rounds say together

- **Read strictly (round 1), his definition is too rare to trade on daily bars; read loosely enough to keep his own buy days (round 2), it is common enough to count and its trades lose with our entries and stops.** Neither reading reached the bar.
- **This is not evidence his setup has no edge.** The definition here was fitted to three buys, reads only one of his two stocks the way he draws it, misses half the labelled set, and is traded with our stops, not his. It is evidence that a mechanical daily-bar version of his rules plus our frozen entries does not select winners.
- **Stopped, per the frozen rule.** What stays untested is listed in "What this does not answer"; reopening any of it is his call.

### Corrections and disclosures added in review (no number in a results table changed, no verdict changed)

- **The recall grid was scored twice, both before any outcome.** First with the pole top as the first session within X of the window high; then, after seeing that a top could land one session short of the real peak (CDNA at X = 15% read 07-31 instead of 08-03), with the step-forward-to-the-peak rule the prereg froze. Two cells moved between the passes: HTFL at 3% (kept, then not) and CDNA 08-19 at 15% (lost on volume, then kept). The chosen setting scored the same both times. First pass: `<scratchpad>/htf_inside/out_r2/recall_v1.txt`.
- **Labelled-set completeness, re-checked after the result:** every HTF entry in the shared notes, the labelled fixture, `docs/setups/htf.md`, the `docs/analysis/htf_*` and `610_htf_*` files and the vault. No further dated high-tight-flag label inside the bars' range was found (AMRX 2026-10 is a labelled consolidation, the 2020-21 "monster stock" charts are lessons and predate the bars). The set stays n = 6.
- **Wording:** "all six columns" in the grid table means its four columns. "Common enough to count" in the two-round summary should read: still under 30 trades per entry in the fit era, and the trades it gives lose.
- **Trade counts overlap across entries.** The hybrid re-uses flag-high and inside-day trades, so "62 L2 trades" (fit) and "43 / 36 / 51" (both eras) are not distinct trades; the distinct ones are the flag-high and inside-day buys, n = 39 in the fit era and n = 40 in the confirm era.
- **The length floor acts as the entry timer for part of the sample.** Of the 79 flag-high and inside-day buys in both eras, n = 19 were signalled on session 10 (the first eligible day) and n = 36 on sessions 10–12; n = 31 came on session 15 or later (the 15–25 variant, L2n, builds its own first breaks and is negative in both eras).
