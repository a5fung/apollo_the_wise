# Scoreboard F1 — two list filters at OUR buy night: not stretched (late) and liquid — prereg, before any read

**Scoreboard row:** F1, layer: selection (list filters; nothing changes in live) — on `docs/analysis/breakout_scoreboard.md`.

- **Why:** his direction 2026-11-29 ("setup filter ... Then liquidity"); W3 found his buys are bought from inside the base the night before, while the late names he rejects are already run up. Live fills the first 5 names to break, so a FILTER (fewer, better names) reaches live trades; a ranking change does not.
- **F1a not stretched:** keep a name only if (close / EMA21 - 1) / ADR20 <= a on the night D. Grid: a in {0.5, 0.75, 1.0, 1.25, 1.5}.
- **F1b liquid:** keep a name only if its 20-day median dollar volume >= f. Grid: f in {$20M, $30M, $50M, $75M, $100M}.
- **Bars, each filter alone (both must hold):** keeps >= 90% of his 212 fit-year buys that reach our narrow list (2017-20); cuts the other eligible names (narrow + break the next day) on those nights by >= 30%.
- **Choice:** the passing value cutting most, only if a grid neighbour also passes. Then the two chosen values together are reported (no new bar).
- **Check, once, on 2021-24** (his buys there, the same capture code on era A to the seam and the sealed era-B copy, < 2025 asserted): the same two bars. A miss = stopped. Beside it, informational: the share of his buys in the live top 5, before vs after.
- **Stop rule:** a filter with no passing plateau cell on 2017-20 stops; 2021-24 is not read for it.

## Method and population

- Fit: `scripts/probes/_scoreboard_s2_1129/fit_nights_capture.parquet` (the live list on every night of his 2017-20 buy windows, version `breakout_v1.5-narrow`); his buys = `s2_core.load_buys` part fit, night chosen by `choose_night`; the 212 = state narrow_fired or narrow_not_fired. Values: `in_vs_ema21_adr`, `dollar_vol20` as the live list computes them.

## What this does not answer

- Whether the filtered list earns more: no outcome read here; the R test is a later row on the first-to-break replay.
- Account size: his liquidity need is partly his size.
