# Stockbee momentum list vs our RS list on Qullamaggie's buys — pre-registered 2026-12-18 (before any number)

Question (operator 12-18 "let's do it"): would a Stockbee-style short-term momentum list have held Qullamaggie's
breakout buys before he bought, more often than our RS ranking does? ONE layer swapped: the ranking. Same universe,
same nights, same list size.

- Population P1: the 269 dated buys (`tests/fixtures/qm_breakout_scorecard/buys.tsv`), night = D (the session before
  his buy E). Era A bars only (`apollo_data/cb702_pre_v2`, daily 2016-01-04..2022-06-30); buys with D past the bars or
  < 126 sessions of history are dropped and counted. P2 (secondary): the 488 undated-widened positions, night = lo-1.
  No sealed data, nothing in apollo_data/cb702.
- Universe each night: raw close > $3 and the minimum volume of the last 3 sessions >= 100,000 (his TC2000 filter).
- Arms (each ranks the universe that night, descending):
  S10 / S20 / S40 = close / mean close of the last 10 / 20 / 40 sessions (his preferred form);
  P20 = close / close 20 sessions back (his simple form);
  RS = our live composite: 0.4 x pct-rank(21-session return) + 0.3 x pct-rank(63) + 0.3 x pct-rank(126).
- Readings per arm, list sizes 50 and 100:
  (a) ON THE NIGHT: buy ticker in the top N on night D;
  (b) WATCHLIST: in the top N on any night within the 30 sessions ending D (his use: momentum list → wait for the base);
  plus the average number of DISTINCT names a 30-session watchlist holds (the cost of (b)).
- Decision rule (stated now): the Stockbee arm is worth building as a feed if its best S-arm beats RS on (b) at the
  same N by >= 10 percentage points of P1 with a watchlist no more than 1.5x RS's size; otherwise report and stop.
- Caveat stated in advance: his buys were chosen by a trader already watching momentum lists, so every arm should
  score high; the comparison between arms is the read, not the level.

## RESULT (run once, `run.out`, below the marker)
- P1 (259 scored): best Stockbee arm S10 watchlist-50 54.4% vs RS 42.5% (+11.9 points) but its watchlist holds 486 names vs RS 196 (2.5x > the 1.5x cap) → rule FAILS. At matched watchlist size RS wins: RS top-100 (364 names) 57.1% vs S20 top-50 (345) 47.5%; RS top-50 (196) 42.5% vs S40 top-50 (244) 40.5%. On the night itself RS holds 2x more of his buys (top-50 10.8% vs <=5.4%). P2 the same shape.
- Verdict: our RS ranking already finds his buys at least as well per name watched; the Stockbee list buys its extra hits with a bigger list. Report and stop (no build).

## ADDENDUM 2026-12-18 (operator: "is there a portion we can borrow") — union arm, stated before its run
From the saved P1 rows: 33 of his buys were on the close/10-day top-50 watchlist but on NO RS top-100 night (early movers RS misses).
Arm U = RS top-50 plus S10 top-50 names (the union, each night). Compare U's 30-session watchlist hit rate with RS top-K where K is
chosen so RS's watchlist is the SAME average size as U's. Same pass rule: U beats size-matched RS by >= 10 points of P1. One run (`run2.out`).
- RESULT: union watchlist 546 names holds 62.5% of his 259 buys; RS top-160 at the same size (549) holds 67.6% → union FAILS. Widening RS beats adding the momentum list's names.
