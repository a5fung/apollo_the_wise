# HTF candidates: Leif Soreide's flag definition against our detector's, same entries and exits (prereg, FROZEN before any result)

**Scoreboard row:** none on the 236-call frame — layer: selection (the one layer changed: which flags are candidates). High tight flag is a separate setup from the breakout rows on `docs/analysis/breakout_scoreboard.md`; the scoreboard file is not edited. The fixed frame here is the previous study's (`docs/analysis/htf_inside_day_entry_prereg_2026-11-29.md`): its three entries and two exits, imported unchanged.

- **Why:** the previous study found no entry makes money on the candidates OUR detector admits (flag-high buy −0.03R, inside-day buy −0.28R, 2021-24). The open question is the candidate definition. This study swaps in Leif Soreide's definition (source: `docs/methodology/operator_shared_notes.md`, entry "2026-11-29 — Leif Soreide's HTF guide", the definition table and "His other rules"; third party, NOT Qullamaggie) and changes nothing else.
- **Status:** rules below are frozen in this commit together with the probe `scripts/probes/_htf_soreide_def_1129/run.py`. No outcome has been computed or seen. Before the freeze: a structure-only smoke of the scan on the first 1,500 tickers (gate counts and candidate counts, below) and a dry run of the read stage with the settle function replaced by a constant (plumbing only).
- **THE LINE:** read-only evidence, $0. Nothing in `agents/` changes. A new candidate definition is a detection-criterion change needing his sign-off and CHANGE_PROCESS regardless of the result.

## Method and population

- **Bars:** the previous study's pull of `mi_daily_closes` (read-only, 2026-11-29, n = 14.2M rows, 2021-09-07 to 2026-11-27), same files, same scratchpad.
- **Population A (reference, ours):** the previous study's — every (ticker, day) the shipped detector reads TIGHTENING or COILED, from its `out/scan.pkl` (read-only, not rewritten).
- **Population L (his):** every (ticker, day i) passing ALL the rules below, read from bars up to and including day i only.
- **Universe (both):** the #610 chain's organic floors via `_610_htf_replay.ticker_masks` — close >= $5, 20-session mean dollar volume >= $5M, 60 sessions inside 90 calendar days, common stock / ADR or unknown type.
- **Era:** by ENTRY date. Fit 2021-09-07 .. 2024-12-31. Confirm 2025-01-01 .. latest, read ONCE after the fit verdict is committed. The probe keeps only the asked era's entries before settling anything.

### Population L — the frozen rules (guide line cited from the shared-notes table)

| # | Rule on day i | His guide says |
|---|---|---|
| 1 | **Pole top P** = the latest session with the highest HIGH of sessions i−65 .. i | "Pole … in ≤8 weeks" + "Flag length 3–5 weeks" (40 + 25 sessions) |
| 2 | **Flag length** i − P is 15 .. 25 sessions | "Flag length: 3–5 weeks; longer = caution" |
| 3 | **Pole low** = the latest session with the lowest LOW of the 40 sessions before P (P−40 .. P−1); pole top / pole low >= 1.90 | "up 90%+ … in ≤8 weeks" |
| 4 | **From a base high (primary):** base high = the highest CLOSE of the 20 sessions before the pole low; pole top / base high >= 1.90. Fewer than 20 sessions before the pole low = not a candidate | "from a clear base high" |
| 5 | **No deep pullback inside the pole:** walking from the pole low to P, once the running high is >= 25% above the pole low, no session's low gives back more than 50% of the gain so far (running high − pole low) | "no >50% pullback inside the pole" |
| 6 | **Flag depth** <= 25%: 1 − (lowest low of P+1 .. i) / pole-top high | "≤25% high-to-low" |
| 7 | **Volume dries up:** mean volume of the flag (P+1 .. i) < mean volume of the pole (pole low + 1 .. P) | "big in the pole, drying up through the flag" |
| 8 | **Not a rising wedge:** NOT (the last 5 sessions i−4 .. i have both a higher highest-high and a higher lowest-low than the 5 before them, i−9 .. i−5) | "avoid a flag that wedges up (higher highs + higher lows) into the buy point" |
| 9 | **Trend:** 50-day average close > 150-day > 200-day, and the 200-day higher than 21 sessions ago | "50-day > 150-day > 200-day, 200-day rising ≥1 month" |
| 10 | **Liquidity:** the universe floors above | ours, so the universes match |

- **Rule 5's two numbers are mine** (gain so far, and the 25% guard that stops a first-week wiggle counting as a pullback); the guide gives only "no >50% pullback". Reported: L without rule 5.
- **What the entries read on an L day** follows the detector's convention so the frozen arms see the same quantities as on A: flag high and flag low = highest high / lowest low of P+1 .. i−1 (the top and today excluded); depth for Arm H's 15% split = 1 − flag low / pole-top high; flag identity = ticker + pole-top date; the 10- and 20-day averages are the detector's own `_sma`. Each L row carries the label TIGHTENING only because the imported arms skip other labels; it is a placeholder, not a detector read.
- **Not gates** (too subjective or no data): overhead supply, something new (the N in CANSLIM), earnings dates, the second stacked flag, "drifting lower to the right". The Nasdaq rule is not a gate; reported as a split (QQQ above both its 50- and 200-day average the session before entry, or not).
- **Trend warm-up:** rule 9 needs 221 bars, so no L day can exist before the 221st session of the data (late July 2022) and a stock needs about 10.5 months of history. A is judged on its full fit era as frozen; A restricted to entries after that date is reported beside it, not judged.

### Entries and exits — held fixed, imported from the previous probe

- **Arm B** (ours): first break of the flag high per flag — next session's high > flag high on volume >= the 20-session median, order from `prepare_htf_breakout_order` (entry = flag high, stop = tightest of flag low / 10-day / 20-day average within 8%), takeable and fillable. On L the parent day is flag session 15–25, so fills fall on sessions 16–26 after the top.
- **Arm S** (Soreide's inside day on dead volume) and **Arm H** (his hybrid: <= 15% deep takes B, deeper takes S): `arm_s_trades`, `arm_h_trades` unchanged. On L an inside day only counts on a day that is itself an L day.
- **Exits:** E1 (+3R / −1R, 12 sessions) and E2 (primary: the sourced management — sell 40% on day 3–5, stop to breakeven, 10/20-day EMA trail — 120 sessions, entry-day stop = −1R), `settle` unchanged. A trade needs 12 forward sessions.

### Reported, not judged

- **LL** = L with rule 4 dropped (pole measured from the low only — the looser version; L sits inside LL).
- **LA** = L, with depth allowed up to 30% when the pole is >= 300% from the base high (the ASTS allowance: "allowed just over 25% on a huge pole").
- **LP** = L with rule 5 off. Added after the structure smoke showed the gate counts; reported only.
- Overlap of A and L: candidate-days by (ticker, day) and trades by (ticker, entry date) per arm — pole tops differ from our pivot dates, so flag keys are not compared.
- Per population × arm × exit: n, mean R, median R, win rate, share >= +3R, share >= +5R, sum R, mean R without the top 5 trades, best trade; E2 as shipped (no entry-day rule); a bootstrap 95% interval on the L−A gap (10,000 resamples, seed 1129).
- **Sanity draw (fit era only):** the L trades of Arms B and S, one per (ticker, flag), sorted by ticker / entry date / arm, shuffled with seed 1129, first three. If none of the three is a non-stop-out (E2 not an entry-day stop and R above −0.9), the third is replaced by the next non-stop-out in the shuffled order. Pole, flag and trend values are recomputed from the raw csv with separate code, not the probe's functions.

## The bar (frozen)

- **WIN (fit era, E2):** any of Arms B / S / H on L has mean R >= +0.25 with n >= 30 trades AND its mean R exceeds the same arm on A by >= +0.25R.
- **HOLDS (confirm era, E2, read once):** that arm's mean R on L > 0.
- **Anything else is NULL.** Two kinds, named now: "NULL — too few to read" when no arm on L reaches n = 30, and "NULL — no edge" when an arm has the trades and misses the returns bar. Three arms are judged, so one passing by chance is more likely than one of one.
- **Expected before the run:** thin. The structure smoke (first 1,500 of 20,507 tickers, all eras, no outcomes) found n = 49 L candidate-days on 12 flags and one break row; scaled up that is on the order of 150 flags and a dozen flag-high breaks across both eras. No rule was changed after seeing these counts.

Smoke gate counts (first 1,500 tickers; first failed gate per pre-screened universe day, structure only): not enough history n = 4,242; flag length outside 15–25 n = 15,660; pole under 90% from the low n = 510; flag deeper than 25% n = 2,192; flag volume not below the pole's n = 77; rising wedge n = 116; trend stack n = 129; pullback inside the pole n = 48; pole under 90% from the base high n = 49; passes all n = 49.

## What this does not answer

- Whether these rules are Soreide's flags as he would pick them: rules 4, 5 and 8 are my daily-bar readings of one-line statements in his guide, and his judgement calls (overhead supply, a new story, earnings, the second stacked flag) are not modelled. The guide PDF is summarised in the shared notes, not held in the repo.
- His own stop and sell rules: entries and exits are ours as the previous study froze them (his stop is about 5% under a recent low; he sells into strength and rides the 21-day EMA).
- 2021 and early 2022: the 200-day rule cannot be computed before late July 2022, so L has about 2.4 years of fit era against A's 3.3.
- The flag-high entry is the break of the flag's own high (below the pole top), as in our detector; his "breakout to new highs" on shallow flags may be the pole top.
- Intraday truth: fills, the entry-day stop and dead volume are read from daily bars.
- Small samples: with a dozen-odd trades per arm a mean R is a description of those trades, not an estimate of the setup.
- Fit-era trades entered late in 2024 use 2025 bars for their exits.
- A flag whose high was already crossed before session 15 can still be an L day; "first break" means the first while the flag is an L candidate.

## RESULT

### Fit era 2021-09-07 .. 2024-12-31 — NULL, too few to read (written before the confirm era was read)

- **Verdict against the frozen bar: NULL — too few to read.** His definition, as frozen here, admits so few flags that no entry reaches the 30 trades the bar needs: 3 flag-high buys, 4 inside-day buys, 3 hybrid buys in the whole fit era.
- **What little there is does not point up:** every L arm lost on the sourced management (flag-high buy −0.60R, inside-day buy −1.00R, hybrid −1.00R), no trade reached +3R, and the best was +0.2R.
- **Where the candidates went:** 37 flags qualified in the fit era (78 across both eras, on 72 stocks), against 235 stocks with a candidate day under our detector. Of the 78, only 16 ever broke their flag high while 15–25 sessions old, and 6 of those 16 needed a stop wider than 8% and were refused; only 10 inside-day signals fired and 5 were cancelled by a trade under the inside day's low.
- **The two lists barely overlap:** 8 of L's 194 fit-era candidate-days are also ours (A has 1,207); 18 of L's 35 fit-era stocks appear in A at some point; no trade is shared.

| population / arm | exit | n | mean R | median R | win (R>0) | >=3R | >=5R | sum R | mean R without top 5 | best |
|---|---|---|---|---|---|---|---|---|---|---|
| A (ours) / B flag-high | E2 (primary) | n = 55 | −0.03 | −0.29 | 33% | 2% | 2% | −1.8 | −0.38 | +9.6 |
| A (ours) / S inside day | E2 (primary) | n = 63 | −0.28 | −1.00 | 19% | 5% | 2% | −17.4 | −0.69 | +10.3 |
| A (ours) / H hybrid | E2 (primary) | n = 59 | −0.19 | −1.00 | 22% | 3% | 2% | −11.1 | −0.60 | +10.3 |
| L (his) / B flag-high | E2 (primary) | n = 3 | −0.60 | −1.00 | 33% | 0% | 0% | −1.8 | n/a (under 6 trades) | +0.2 |
| L (his) / S inside day | E2 (primary) | n = 4 | −1.00 | −1.00 | 0% | 0% | 0% | −4.0 | n/a | −1.0 |
| L (his) / H hybrid | E2 (primary) | n = 3 | −1.00 | −1.00 | 0% | 0% | 0% | −3.0 | n/a | −1.0 |
| A (ours) / B flag-high | E1 (+3R/−1R) | n = 55 | −0.18 | −1.00 | 27% | 9% | 0% | −10.1 | −0.50 | +3.0 |
| A (ours) / S inside day | E1 (+3R/−1R) | n = 63 | −0.13 | −1.00 | 24% | 19% | 0% | −8.0 | −0.40 | +3.0 |
| A (ours) / H hybrid | E1 (+3R/−1R) | n = 59 | −0.18 | −1.00 | 25% | 12% | 0% | −10.7 | −0.48 | +3.0 |
| L (his) / B flag-high | E1 (+3R/−1R) | n = 3 | −0.56 | −1.00 | 33% | 0% | 0% | −1.7 | n/a | +0.3 |
| L (his) / S inside day | E1 (+3R/−1R) | n = 4 | −1.00 | −1.00 | 0% | 0% | 0% | −4.0 | n/a | −1.0 |
| L (his) / H hybrid | E1 (+3R/−1R) | n = 3 | −1.00 | −1.00 | 0% | 0% | 0% | −3.0 | n/a | −1.0 |

- A reproduces the previous study exactly (n = 55 / 63 / 59, same means), so the imported entries and exits are the same code path.
- Not judged, fit era, E2: the looser pole from the low (LL) n = 11 / 12 / 14 trades for B / S / H, mean −0.72R / −0.62R / −0.84R, best trade +1.2R; the ASTS depth allowance (LA) adds one inside-day trade, a −1R; without the pullback rule (LP) n = 6 / 5 / 6, mean −0.23R / −0.81R / −0.52R. No looser version reaches 30 trades or a positive mean.
- Not judged: A restricted to entries after L's first possible day (2022-08-11) reads n = 48 / 59 / 53, mean +0.06R / −0.29R / −0.17R — the missing early months do not explain the gap.
- Not judged: on the management replay as shipped (no entry-day stop rule) the L inside-day buy reads +0.40R on n = 4, all of it one +4.6R trade whose entry day traded through its stop.
- Nasdaq split (not judged): 6 of the 7 L trades were entered with QQQ above both its 50- and 200-day average; too few to split.
- Gate counts, all eras (first failed gate per pre-screened universe day): not enough history n = 42,414; flag length outside 15–25 n = 142,296; pole under 90% from the low n = 4,599; flag deeper than 25% n = 19,504; flag volume not below the pole's n = 1,147; rising wedge n = 1,317; trend stack n = 1,156; pullback inside the pole n = 427; pole under 90% from the base high n = 634; passes all n = 349.

Three L candidates drawn with seed 1129 from the 7 fit-era flags traded by Arm B or S (the third is a non-stop-out by the draw itself, no replacement needed). Every value was recomputed from the raw csv with separate pandas code (`<scratchpad>/htf_inside/out_soreide/verify/check3.py`) and agrees with the probe:

| ticker, candidate day | pole | flag | trend (50 / 150 / 200-day, 200-day 21 sessions ago) | trade |
|---|---|---|---|---|
| VKTX 2023-06-21 | low 8.86 on 2023-03-27, base high 11.83, top 25.7199 on 2023-05-23: 2.90x the low, 2.17x the base high; worst give-back 23% of the gain | 19 sessions, high 25.57, low 20.05, depth 22.0%; mean volume 2.37M vs 6.07M in the pole | 21.84 / 13.24 / 10.79, was 8.78 | inside day 21.90 / 21.43; filled 21.90 on 06-22, that day's low 21.34 under the stop: entry-day stop, −1R |
| ARVN 2024-01-23 | low 14.0244 on 2023-11-10, base high 17.79, top 42.84 on 2023-12-28: 3.05x the low, 2.41x the base high; worst give-back 35% | 16 sessions, high 42.8325, low 35.415, depth 17.3%; 0.57M vs 1.03M | 31.69 / 25.59 / 25.54, was 24.38 | inside day 37.60 / 36.11; filled 37.60 on 01-24, low 35.802 under the stop: entry-day stop, −1R |
| LQDA 2024-03-13 | low 6.90 on 2023-12-13, base high 7.42, top 15.15 on 2024-02-12: 2.20x the low, 2.04x the base high; worst give-back 40% | 21 sessions, high 15.09, low 12.80, depth 15.5%; 0.71M vs 1.58M | 13.50 / 9.21 / 8.94, was 8.25 | flag-high buy 15.09 on 03-14 (low 14.8629, fillable), stop 14.22 (the 20-day average); trail exit 03-27, +0.20R |

### Crashes and changes after the freeze

- No crash. No frozen rule changed. Two structure-only reads were added after the fit run and before the confirm read: the order-flow counts above (flags, first breaks, refusals, signals) and the independent hand-check script.

### Confirm era 2025-01-01 .. 2026-11-27 — read once, after the fit verdict was committed (`dc99eb54`)

- **Nothing to hold: the fit era was a null, and the confirm era agrees.** L again yields a handful of trades (6 flag-high buys, 1 inside-day buy, 2 hybrid buys) and every one lost: −0.89R / −1.00R / −0.68R on the sourced management, best trade −0.4R.
- **Final verdict against the frozen bar: NULL — too few to read.** Soreide's definition, as frozen here, is too rare on daily bars to test an entry on: 78 flags in 4.3 years across the whole liquid universe, 9 flag-high buys and 5 inside-day buys in total. Across both eras one of those 14 trades made money (+0.2R). It is not evidence his setup has no edge; it is evidence that this reading of his rules, with our entries and stops, gives nothing to trade.

| population / arm | exit | n | mean R | median R | win (R>0) | >=3R | >=5R | sum R | mean R without top 5 | best |
|---|---|---|---|---|---|---|---|---|---|---|
| A (ours) / B flag-high | E2 (primary) | n = 68 | −0.06 | −1.00 | 21% | 4% | 3% | −4.0 | −0.56 | +13.1 |
| A (ours) / S inside day | E2 (primary) | n = 47 | −0.09 | −1.00 | 21% | 4% | 2% | −4.4 | −0.72 | +16.5 |
| A (ours) / H hybrid | E2 (primary) | n = 64 | −0.09 | −1.00 | 20% | 5% | 3% | −6.0 | −0.68 | +16.5 |
| L (his) / B flag-high | E2 (primary) | n = 6 | −0.89 | −1.00 | 0% | 0% | 0% | −5.4 | −1.00 (one trade left) | −0.4 |
| L (his) / S inside day | E2 (primary) | n = 1 | −1.00 | −1.00 | 0% | 0% | 0% | −1.0 | n/a | −1.0 |
| L (his) / H hybrid | E2 (primary) | n = 2 | −0.68 | −0.68 | 0% | 0% | 0% | −1.4 | n/a | −0.4 |
| A (ours) / B flag-high | E1 (+3R/−1R) | n = 68 | −0.11 | −1.00 | 28% | 13% | 0% | −7.8 | −0.36 | +3.0 |
| A (ours) / S inside day | E1 (+3R/−1R) | n = 47 | −0.15 | −1.00 | 21% | 21% | 0% | −7.0 | −0.52 | +3.0 |
| A (ours) / H hybrid | E1 (+3R/−1R) | n = 64 | −0.24 | −1.00 | 22% | 16% | 0% | −15.5 | −0.52 | +3.0 |
| L (his) / B flag-high | E1 (+3R/−1R) | n = 6 | −1.00 | −1.00 | 0% | 0% | 0% | −6.0 | −1.00 | −1.0 |
| L (his) / S inside day | E1 (+3R/−1R) | n = 1 | −1.00 | −1.00 | 0% | 0% | 0% | −1.0 | n/a | −1.0 |
| L (his) / H hybrid | E1 (+3R/−1R) | n = 2 | −1.00 | −1.00 | 0% | 0% | 0% | −2.0 | n/a | −1.0 |

- **Overlap, confirm era:** 9 of L's 155 candidate-days are also ours (A has 1,355); 31 of L's 40 stocks appear in A; 2 of the 6 L flag-high buys are the same trade as an A buy and all 6 are in stocks A also traded.
- Not judged, confirm era, E2: the looser pole from the low (LL) n = 12 / 6 / 8, mean −0.74R / −1.00R / −0.61R, best +1.5R; the ASTS allowance and the no-pullback version add no winner (`read_confirm.txt`).
- Not judged: the entry-day stop rule decides most of these. 4 of the 7 confirm-era L entries (and 3 of the 7 fit-era ones) traded through the stop on the entry day and are booked −1R; on the replay as shipped the one inside-day buy reads +3.0R and the flag-high buys −0.26R (n = 6). Minute bars would say which came first.
- Nasdaq split (not judged): 6 of the 7 confirm-era L trades were entered with QQQ above both averages; all lost.
- Per-trade files: `<scratchpad>/htf_inside/out_soreide/trades_fit.csv` and `trades_confirm.csv`; logs `scan_log.txt`, `read_fit.txt`, `read_confirm.txt`; the hand-check `verify/check3.py` and `verify/check3_out.txt`. The previous study's `out/` folder was read, not written.

### What is left untested (for whoever picks HTF up next)

- **A flag-length rule that keeps his own buys.** See the recall check below: measuring 3–5 weeks from the highest high rejects all three of his in-window example buys. The gate counts say flag length is the first gate most days fail, but they are first-failed counts in one fixed order, so they do not rank the gates.
- **His entry as he draws it:** an inside day anywhere in a 3–5 week flag, bought with his ~5% stop under a recent low, not only on days the full definition holds and not with the inside day's own low as the stop.
- **Minute bars for the entry day** — the same gap the previous study named; here it decides half the trades.

### Recall check on his own examples — added after both eras were read, not judged, no rule or verdict changed

- **This reading of his rules rejects all three of his in-window example buys, every time at the flag-length rule.** So the result above tests MY daily-bar reading of "flag 3–5 weeks", not his setup as he trades it.
- The cause: rule 1 anchors the pole top at the highest high of the last 65 sessions and rule 2 counts 15–25 sessions from it. His buys come sooner after the highest high than that: the stock keeps printing marginal new highs inside what he draws as one flag, and each one restarts my count.

| his example buy | highest high before it | sessions since that high | result on the buy day | any L day in the 15 sessions before |
|---|---|---|---|---|
| ASTS 2024-07-23 | 14.03 on 2024-07-17 (a new high almost every week of July) | n = 3 (the buy day itself made a new high) | fails flag length | none |
| CDNA 2026-08-19 | 49.76 on 2026-08-03 | n = 12 | fails flag length | none |
| CDNA 2026-09-04 | 53.67 on 2026-08-27 | n = 6 | fails flag length | one: 2026-08-24, session 15 after the 08-03 high; our flag-high entry bought the next day (a loser in the confirm table) |

- CELH 2020-06-18 is before the first bar and could not be checked. Output: `<scratchpad>/htf_inside/out_soreide/recall_examples.txt`.
- **What this changes in how to read the verdict:** "NULL — too few to read" stands against the frozen bar, but the rarity (78 flags in 4.3 years) belongs to this reading, not to Soreide's definition. A fair test of his definition needs a flag-length and pole-top rule that first keeps ASTS and CDNA — scored on his examples before any returns are read.

### Corrections to lines above (found in review, no number in a results table changed)

- **Warm-up date:** the prereg said "late July 2022". The gate runs on each stock's own 221st bar; for a stock with bars from the start of the pull that is 2022-08-11 (the date the run printed and used for the restricted A row).
- **Gate count:** "pole under 90% from the base high n = 634" is 609 days that fail only that rule plus 25 that pass only on the ASTS depth allowance.
- **One trade not counted:** 16 first breaks of an L flag high less 6 refused leaves 10; 9 settled. The tenth (CDTX, entered 2026-01-02) has 2 forward sessions in the data, under the 12 a trade needs.
