# Scoreboard N1 — a looser narrow limit (prereg, written BEFORE any read)

⛔ STOPPED 2026-11-29 BEFORE THE FREEZE: no limit on the grid reaches the +10-point bar in-sample; best is L 0.80 at +2.2 points (107 of 462). Loosening frees up to 69 of his buys onto the narrow list, but the eligible names a night grow from a median 108 to 156, so most freed buys rank outside the top 5 and up to 12 of today's picks are pushed out. 2021-24 not spent. `scripts/probes/_scoreboard_n1_1129/n1_fit.{py,txt}`.

**Scoreboard row:** N1, layer: selection (the narrow limit, one number) — on `docs/analysis/breakout_scoreboard.md`.

- **His go:** 2026-11-29 ("Go", after row G showed narrow is the sole blocker of 71 of his 2017-20 buys).
- **What changes:** a list name counts as narrow when the live reading passes (ratio <= 0.6, or unscored) OR its swings ratio <= L. Nothing else: same list, same gates, same pick-model ranking, same top 5.
- **Grid, fixed now:** L in {0.65, 0.70, 0.75, 0.80, 0.90, 1.00}. No other values, no other knob.
- **Metric:** of Qullamaggie's 462 fit-year buys (2017-20), the share whose night (the S2 `choose_night` rule, recomputed under L) is in our top 5 of eligible names (narrow under L AND breaks out the next day). Today: 97 of 462 = 21.0%.
- **Bar, fixed now (same as S2):** +10 points (>= 143 of 462). Fit years first, in-sample.
- **Stop rule:** if no L reaches +10 points in-sample on 2017-20, N1 stops before the freeze; 2021-24 stays unspent.
- **If one does:** the smallest L reaching the bar on a plateau (its neighbour also reaches it) is frozen, then checked ONCE on 2021-24: share must rise >= +10 points AND the per-trade R of our top-5 picks on his 236 call days (S1 replay) must not fall. Either miss = stopped.
- **No outcomes are read in the fit stage.** Capture reused: `scripts/probes/_scoreboard_s2_1129/fit_nights_capture.parquet` (2017-20 only, asserted).
- Changing the live limit is his sign-off + CHANGE_PROCESS regardless of the result.

## Method and population

- Rows: every list row on the 266 nights of his 2017-20 buy windows, captured by S2 under the live version (`breakout_v1.5-narrow`), era A store; 100,033 rows. Population: his 757 buys from `s2_core.load_buys`, the 462 with part = fit.
- Ranking: the live pick model's order (`s2_core.b0_score`), rank among eligible names (`rank_among_eligible`), top 5 = picked.

## What this does not answer

- Whether the freed buys make money: the fit stage reads no outcome; only the one check-year R guard does.
- Intraday entry: "breaks out" is the daily-bar proxy (the day's high above our level).
- Whether 0.6 was right for HIS eye: the narrow limit is his 2026-11-25 ruling; this only measures how many of Qullamaggie's buys it costs.
