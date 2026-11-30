# Scoreboard W3 — two setup checks from his chart read: LATE (no rest) and WIDE END (needs to tighten) — prereg, before any score

⛔ STOPPED 2026-11-29 on the 2017-20 labels: no cell of either grid passes. LATE catches at most 24% of his late rejections (bar 50%); WIDE END reaches 57% only by also dropping 17% of his buys and 43% of the names he liked. Diagnostic after the stop: on the stream day his late rejections and the names he liked look alike (both already at or above the prior 10-day high, about 0.8 daily ranges over the 10-day average); his buys, the night before, sit 0.5 daily ranges UNDER the prior 10-day high. The stream-day labels cannot separate late from liked; what differs is that he buys from inside the base before the run. 2021 not read. `scripts/probes/_scoreboard_w3_1129/w3_score.{py,txt}`.

**Scoreboard row:** W3, layer: selection (two candidate list checks, scored on labels; nothing changes in live) — on `docs/analysis/breakout_scoreboard.md`.

- **His definitions (2026-11-29, on the W3 pages):** late = "extended with multi day up with no rest and digestion"; not tight = "ended with a wider bar the previous days, so needs to tighten up again perhaps".
- **LATE(k, m):** fails when, over the last k sessions ending the night D, the close rose on at least k-1 of them AND close(D) / close(D-k) - 1 >= m x ADR20. Grid fixed now: k in {3, 4, 5}, m in {2, 3, 4}.
- **WIDE END(j, r):** fails when the mean daily range (high - low) of the last j sessions >= r x the median daily range of the 10 sessions before them. Grid fixed now: j in {1, 2, 3}, r in {1.3, 1.6, 2.0}.
- **Bars, per check (all three must hold):** rejects >= 50% of its own agreed rejections (late: 42, wide end: 21); keeps >= 90% of his 162 dated buys 2017-20 (night before he bought); keeps >= 80% of the 94 names he liked but did not buy.
- **Choice:** among passing cells, the one rejecting most, and only if a grid neighbour (one step in one parameter) also passes (no single-point peak). No cell passes = that check stops.
- **Then, once:** the chosen cell is checked on his 2021 stream remarks (read the same way as W1/W2, not read yet), same three bars. A miss = stopped. A pass goes to him as a proposed list check (his sign-off + CHANGE_PROCESS).

## Method and population

- Labels 2017-20: W2's agreed faults (`scripts/probes/_scoreboard_w1_1129/w2_traits.json`, both readers), the chart on the last session at or before the stream date; his 162 dated buys on the night before; the 94 liked remarks (W1, re-keyed) on the stream day. Bars: era A store via `s2_core.ctx_a`.

## What this does not answer

- Whether either check pays: no outcome read.
- Timing: rejections are judged on the stream day, often after the first breakout day; his buys the night before. A check that keys on that gap would look good here and be useless live; the 2021 check uses the same framing, so this risk is stated, not removed.
- Wide end rests on 21 cases and his own "perhaps".
