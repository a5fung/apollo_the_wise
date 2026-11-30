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
