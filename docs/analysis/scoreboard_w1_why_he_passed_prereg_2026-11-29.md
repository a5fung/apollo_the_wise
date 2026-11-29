# Scoreboard W1 — on his buy days, why Qullamaggie passed on the other breakouts (prereg, before any read)

**Scoreboard row:** W1, layer: selection (diagnosis only; no rule is changed) — on `docs/analysis/breakout_scoreboard.md`.

- **His ask (2026-11-29):** "look at each day he bought breakouts and see all the other ones also seem to break out and see why he didn't select those."
- **Output:** a count of his stated reasons for passing, each with a quote, and for each reason whether a bar feature already captures it. Each reason that a filter could express becomes ONE later scoreboard row; nothing is tested here.

## Method and population

- Days: his 118 DATED breakout buy days 2017-20 that fall on a night of the S2 capture (`fit_nights_capture.parquet`, live version `breakout_v1.5-narrow`). Widened (undated) buys are excluded: their day is not known.
- Other breakouts: list names that read narrow and whose next-day high crossed our level, minus his buys that day: about 104 a day.
- His words: every `stream_moments.tsv` moment naming one of those others in a stream uploaded E-1..E+3, caption text 40 s before to 50 s after; a name he bought within 10 days (dated or widened window) is dropped (not a pass). 466 (day, name) items: `scripts/probes/_scoreboard_w1_1129/w1_build.py` → `w1_mentions.jsonl`.
- Readers: free Sonnet agents, about 58 items each, classes fixed below; a blind second reader re-reads 50 random items; agreement is reported, and a class below 70% agreement is reported as unreliable.
- Classes (fixed now): HELD_OR_BOUGHT, LIKED_NO_BUY, NOT_A_SETUP, EXTENDED, SLOW_LOW_ADR, THIN_ILLIQUID, CATALYST_OR_EARNINGS, SHORT_OR_OTHER_TRADE, NO_VERDICT, OTHER.

## What this does not answer

- The ~96% of other breakouts he never names on stream: he may never have looked at them; their reasons are not in his words. A separate bar contrast (his buys vs unnamed breakouts, same day) covers them.
- Whether a reason pays: no outcome is read.
- 2021-24 is not read (kept for checking any rule this suggests).
- Auto-captions mishear tickers; a misheard name lands in NO_VERDICT.
