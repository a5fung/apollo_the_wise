# Scoreboard M1 — learn Qullamaggie's eye from his chart examples (prereg, before any build or read)

⛔ STOPPED 2026-11-29 at Gate 1: the pick model plus the learned chart score puts 100 of his 212 fit buys in the top 5 out of fold vs 97 for the live pick model (+1.4 points, 95% -2.6 to +5.4; needs +10); the chart score alone 64. It leans on tight, not-stretched charts (the right traits), but they add nothing the pick model lacks. Blind Opus verify: CONFIRMED, no leak. Nothing frozen; 2021-24 not read. `scripts/probes/_scoreboard_m1_1129/m1_fit.txt`.

**Scoreboard row:** M1, layer: selection (a learned chart score that orders our list; nothing changes in live) — on `docs/analysis/breakout_scoreboard.md`.

- **Why:** S2, S3, N1, W3 and F1 all stopped: hand-written daily-bar rules cannot reproduce how he reads "tight", "late", "rested". The goal stays: our list picks the charts Qullamaggie would buy (his 757 buys are the target; memory `breakout-target-is-qullamaggies-buys`).
- **What is learned:** a score from the chart itself — the last 60 sessions of each list name's daily bars, normalised to the name's own breakout level and daily range (no ticker, no date, no outcome) — trained to put his buy above the other eligible names of the same night.
- **Training data, 2017-20 only:** his fit-year buys that reach our narrow list (212) against the other eligible names of their nights (narrow + break the next day). The W1/W2 stream remarks of 2017-20 may add weight (liked = positive, agreed rejections = negative) if the build shows they help out of fold.
- **Metric (same as S2):** of his buys that reach our narrow list, the share whose rank among the night's eligible names is in the top 5. Baseline B0 = the live pick model: 97 of 212 (45.8%) on 2017-20.
- **Gate 1, fit years, out of fold** (5 night-blocked folds in time order, S2's machinery): the new order (the chart score alone, or the pick model plus it) must reach >= +10 points over B0 out of fold. Below that: STOP, 2021-24 not read.
- **Gate 2, check, once:** the frozen model on his 2021-24 buys (era A to the seam, the sealed era-B copy after, < 2025 asserted): >= +10 points over B0 on the same buys, with the night-clustered 95% interval above zero. A miss = stopped.
- **The live slot rule:** live buys the first narrow name to break, at any rank, so no ordering reaches live trades. A model that passes Gate 2 goes to him WITH the rank limit that makes it act (only the top N may take a slot; N from the 11-13 slot study) as one change for his sign-off. No separate ask.
- 2025-26 stays sealed (#710). No outcome (R) is read in either gate.

## Method and population

- Bars: era A store (`s2_core.ctx_a`), sealed era-B copy for 2022-04..2024 (`s2_core.ctx_b`). Nights and eligibility exactly as S2 (`build_nights`, `choose_night`, `rank_among_eligible`, `b0_score`). Fit capture `fit_nights_capture.parquet` (2017-20).

## What this does not answer

- Whether picking his charts pays on our entry and exit: a later row.
- A model that learns liquidity or a date pattern instead of chart shape would pass on recall; the build reports what the score leans on.
