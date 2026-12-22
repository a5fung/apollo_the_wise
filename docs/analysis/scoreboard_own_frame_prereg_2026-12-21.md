# Breakout scoreboard, Apollo's own buys: the frame and its baseline — pre-registration (2026-12-21)

**Scoreboard row:** A0, layer: anchor — on `docs/analysis/breakout_scoreboard.md`, the first row of the OWN-BUYS frame. #710.
**Status: registered at the commit that adds this file; no outcome read.** Research only: no strategy, entry, stop, exit, size or safeguard changes (THE LINE).
His rulings: *"ok"* (test on every day) and *"Yes"* (rebuild on Apollo's own buys), chat 2026-12-21.

## In plain words
- **Question:** what would Apollo's breakout paper lane, exactly as it buys and sells today, have made over 2017-20?
- **Why:** every later rule is one change against this number. The two older frames trade a trendline, not Apollo's level.
- **It is a measurement.** There is no pass or fail for the baseline; the checks below say whether it can judge a rule.

## Method and population
- **List:** the live nightly list `breakout_v1.5-narrow`, rebuilt for all 1,219 sessions 2017-03-02 .. 2021-12-31 (n = 299,570 rows, `list_all.tsv.gz`).
  It equals the earlier capture on all 31,945 shared rows.
- **Population:** narrow names that traded above Apollo's level on the day, no identity break: n = 58,729 (39,706 in 2017-20, 19,023 in 2021). Paper buys only these.
- **Minutes:** 19,861 already held, 38,868 downloaded 2026-12-21 (Alpaca SIP, all answered, 75 with no trades).
- **Entry, stop, exit:** today's live rules through the live functions (`own_engine.py`): no volume gate, an order only in a minute after a bar traded through the level, the
  stop at the day's low, the live sell rule `pp`. Costs: 2 cents a share on every buy and sell (primary), 0 cents beside.
- **Two books:** (a) **the paper book**, 5 slots, names breaking in the same minute seated by the live ranking; (b) every name on its own, one position per stock.
- **Sealed:** 2025-26 is never opened. **2021 is held back:** its trades are not walked until a rule passes on 2017-20.

## Choices fixed before any outcome was read
- **Primary number per trade:** profit after 2 cents a share each way, over the risk the order was SIZED on (level minus the stop placed). `cut_rs_2c`.
  Not over the fill's own risk: a buy that fills on one low print has almost none, and books many R on a few cents. That reading is printed beside (`cut_r_2c`).
- **Which book does what:** A0's headline is the **paper book** (5 slots), because that is what Apollo would have made. Later **selection** rules are judged on the **no-slot book** (kept against
  dropped names; it has the numbers), with the paper book printed beside.
- **A different unit from the older rows:** rows 0, S1, V1 and L1 divide by the fill's own risk on another entry. A0 is not comparable with them; the row says so.
- **Neither is account money:** the 20% position cap binds whenever the stop is closer than 10%, nearly every row. So "% of account per trade" is printed too, and the account line uses it.
- **Ticker changed company after the buy** (29 fills in the no-slot book, 2017-21, from a count-only run): the primary number stops the walk at the break, as row 0 does; the uncut number is beside.
  The slot book frees slots by the uncut walk.
- **A stock whose bars end** (bought out, delisted) counts at its last close. Dropping it would drop buyouts, which are not random.
- **All fills count:** also stopped in the fill minute, sold one minute after, and filled at or under the stop.
- **Trades bought late in 2020** are sold on 2021 daily bars. No 2021 buy is walked.

## What is reported, 2017-20 (`03_read.py`, written and crash-tested on invented results before this commit)
1. Both books: n filled, mean R, win rate, share at 5R and 10R, best trade, mean without the best 1 and best 3, 95% interval (whole months, 2,000 draws, seed 702), by year, years weighted equally.
2. The paper book's account multiple at the live sizing (2% risk, 20% cap) on closed-trade equity, its deepest closed-trade drawdown, and both without the best trade.
3. Outcomes by reason, and how many breaks found no free slot.
4. **Qullamaggie's calls at Apollo's level and rules**, each on its own whether or not the list held the name: n = 170 calls on 104 days, 2017-20 (all four years' counts known before
   the run: 101 fill, 31 never reach the level that day, the rest are stopped by the entry rules). His 66 calls in 2021 wait with that year.

## Can this frame judge a rule? (fixed now)
- **Concentration:** mean R without the best trade must keep the sign of the full mean, tested on the no-slot book and reported for the paper book; if not, that is stated as a limit on every later row.
- **2020 is 60% of the rows** (2017 3,689 · 2018 5,913 · 2019 6,163 · 2020 23,941; n = 39,706). So a later rule must help in at least 3 of the 4 years, not only in total.
- **Smallest gain it can show:** measured as the interval a random half-and-half split of the trades gives. If a real gain of 0.20R between halves would usually be missed (the "8 times in 10"
  number is above 0.20) in the no-slot book, the frame cannot judge selection rules on mean R alone, and the next registration must say what it uses instead.
- **Agreement with the 11-01 replay:** same-fill share, same-stop share and the reasons for the rest, checked before the result goes out.

## Where the simulator stands in for the broker or the live job
Full list with directions: the header of `02_walk_own.py`. The ones that could matter:

| Stand-in | Leans |
|---|---|
| A buy above the level fills at the next minute's open; one low print in a thin name counts as a fill | flatters |
| A resting buy fills at its level in full: no queue, no partial fill, no broker rejection | flatters |
| A touch of +2R sells there (live places that order by a check every 5 minutes) | flatters |
| The nightly ranking was fitted on Qullamaggie's 2017-20 buys | flatters the 5-slot book |
| Other lanes' slots, the daily-loss limit and the drawdown breakers are not modelled | more trades than live |
| A later-day exit frees its slot at the end of that day | fewer trades than live |

Checked blind, on the final code: the replay equals the real live entry job on 2,100 invented days (0 differences; with the broker's stop switched off it differs only on the fill-minute stops,
`parity_live_entry.py`), it reads no later minute, and 58,564 of 58,729 rows have usable minutes (90 disagree with the daily bar, 75 had no trades).

## What this does not answer
- Whether any rule is better. That is the next row, registered separately, one change.
- What names off the list, or listed but not narrow, would do: their minutes are only partly held and are not walked.
- 2021 and later. Industry codes, fund flags and stock types are as of 2026.
- Live frictions the simulator approximates; each is listed with its direction before the run.
