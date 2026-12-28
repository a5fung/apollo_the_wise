# #333 STEP-0 — does projected revenue growth split the big winners among real EP alerts? (prereg, FROZEN before any data)

- **The question (PLAN #333, review `analyst_estimates_60d_accrual_333`):** Pradeep's durable catalyst is at least 2 quarters of realized high revenue growth plus at least 4 quarters of PROJECTED high revenue growth. The rubric already scores the realized leg. On real EP alerts, do names whose stored analyst forecasts showed high projected growth on the alert day produce big winners more often than the rest?
- **Status:** every rule below is frozen with the probe `scripts/probes/_333_step0_1130/` (`q_pop.sql`, `q_est.sql`, `q_closes.sql`, `analyze.py`). No prod row has been read to write this: the author cannot reach prod, and the only facts used are the coverage counts in the task brief (checked 2026-11-30), the code, and counts already printed in earlier repo analyses. Frozen in three commits, all before any data: the full definitions; a pre-data review fix (judged tables hold only alerts on or after the first stored estimate day; zero-close guard); and the **amendment of 2026-11-30** below, which answers a second pre-data review. `analyze.py --selftest`, `--power` and an end-to-end pass on made-up dumps ran before each freeze.
- **THE LINE:** read-only evidence, $0, no LLM call, no new fetch. Nothing in `agents/` changes. The durability axis is a detection-criterion change: his sign-off and CHANGE_PROCESS come before anything ships, shadow included, whatever this reads.
- **The tail is the target, never the median** (`measure-the-tail-not-the-median`). Medians are printed as a secondary line and decide nothing.

## AMENDMENT 2026-11-30 — made before any pull (no prod row has been read)

A second pre-data review found five defects. Each rule below replaces the earlier one everywhere in this file; the sections further down already carry the new text.

| # | Rule | Before | Now | Why |
|---|---|---|---|---|
| 1a | NULL (the outcome that kills the axis) | 30 durable + 60 rest + 10 winners + lift under 1.5 | the same, **plus the data must exclude a 2x lift**: the chance of a durable-winner count this low, if the true lift were 2x, is under 10% | under the old rule a real 2x effect read NULL 22% of the time at 30 / 60 and 24% at 30 / 90; now at most 6% on every row of the table |
| 1b | Power table | SPLIT chance only | adds the NULL chance under no difference, a true 2x and a true 3x, and the old rule's NULL chance at 2x | the kill risk was invisible |
| 1c | Looks at prices | stage 2 on the first pull whatever the counts, then re-run monthly once the floors are met, no end date | **one look per floor crossing, two per test at most:** a FIRST look at the first stage-1 count that shows 8 durable alerts settled (the SPLIT floor; a NULL is out of reach), and ONE FINAL look at the first count that shows 30 durable + 60 rest. Under 8 durable no outcome is computed. **Hard stop 2027-06-30:** a test still under 30 + 60 is closed UNREADABLE with no outcome computed, and the recorder question goes to him with the count. A counts-only check on or after 2027-03-31 closes it early when the floors are out of reach | repeated looks raise the false-split rate; a look that can only read UNREADABLE spends a look for nothing; the loop had no end |
| 2 | Judged read | forecasts read within 3 calendar days of the alert | **forecasts read on the alert day itself** (`as_of_date` = alert day). Reads 1–3 days late, and the verdict on non-earnings alerts only, are printed beside it and not judged | a read on day +1 to +3 is taken after the run has started; analysts raise numbers on the move |
| 3 | Suspect bar | any close that triples or thirds against the bar before removes the alert | removed only when the jump bar carries a split row, when a split row is marked not applied, or when the jump gives back at least half within 2 sessions. **Any other large jump counts and is listed by name** | the old rule deleted the biggest winners from every arm |
| 4 | First stored day | one day for both tests (the earliest row of any kind) | **one per test**: the first yfinance row of that period type. The 21-day repeat rule runs per test too | annual rows start 10-19, so alerts 09-03..10-18 were counted as an annual coverage hole |
| 5 | Expected n | 80–110 alerts, from the 137 covered tickers | **about 45–52**, from the repo's own September alert rate | ticker coverage is wider than the alerts in the window |

`q_pop.sql` gains one column (`prior_next_earnings_date`) for the earnings-day proxy of rule 2. Nothing else in the SQL changed.

## What is stored, and what is not (this shapes every definition)

| Need | Where it lives | Usable? |
|---|---|---|
| EP alert population | `mi_ep_alerts`, live rows (`db.LIVE_SOURCE_SQL`) — the same population the recorder follows (`db.get_analyst_estimate_population`) | yes |
| Forecast revenue, with analyst count | `mi_analyst_estimates`, source `yfinance`: two quarters per read since 09-03, two fiscal years per read since 10-19 | yes |
| Forecast revenue, Finnhub | same table, source `finnhub_calendar` | no analyst count, so `estimate_for_scoring` returns None on every row: never an arm, printed as a cross-check only |
| Year-ago actual quarterly revenue | **not stored anywhere.** The recorder drops yfinance's `yearAgoRevenue` and `growth` on purpose (`normalize_yfinance_quarterly_estimate` docstring); the rubric's older quarters come from a live yfinance call that is never persisted (`catalyst_rubric_runtime._augment_with_yfinance_historical`) | **no — a projected year-over-year rate for a quarter cannot be computed from stored rows** |
| Realized growth, just-reported quarter | `mi_ep_catalyst_metrics.q_revenue_yoy_pct` (percent; written only for earnings-day HIGH alerts graded strong or game-changer; extracted by a model from news) | partial coverage; descriptive only |
| Realized growth, quarter before | `mi_fundamental_flags.sales_yoy_latest`, newest row dated before the alert day | partial coverage; descriptive only |
| Was the alert an earnings-day gap | **not stored.** The detector's `is_earnings_day` is a live lookup. Proxy from stored rows: a just-reported-quarter growth row exists (`mi_ep_catalyst_metrics`), or the newest `mi_fundamental_flags.next_earnings_date` dated before the alert falls on the alert day or the session before | a proxy; used for unjudged lines only |
| Forward prices | `mi_daily_closes` (open, high, low, close), `mi_splits` | yes |

Consequence: projected growth here is always **one forecast divided by another forecast from the same source**. That needs no year-ago actual and no currency.

## Population (fixed before any outcome)

- **Judged population, per test:** every live-source row of `mi_ep_alerts` dated on or after **that test's** first stored day — the smallest `as_of_date` among yfinance rows of that period type (quarter rows 09-03, annual rows 10-19 per the brief) — one per (ticker, alert day), newest id (the table has no unique key on the pair). Every same-day table, its unknown arm and the verdict of a test use that test's judged alerts only.
- **Earlier alerts (06-01 up to that day)** are pulled too and appear in that test's wide-read tables only, where a later read can honestly reach back to the last filing. They can never have a same-day read, so they are kept out of the judged tables and out of the judged unknown arm (an alert before the recorder stored that kind of row is a different period, not a coverage hole).
- **Safeguard-blocked alerts are INCLUDED** (`real-eps-regardless-of-safeguards`): no join to trades, orders, breakers or tiers. No tier or catalyst filter.
- A repeat alert on the same ticker within 21 calendar days of a kept alert is dropped and counted (its window overlaps the first one's). The rule runs **once per test**, on that test's judged alerts first, so an alert a test cannot judge never drops one it can (a 10-10 alert does not remove a 10-25 one from the annual test).
- His labelled EPs in the window (CHPT 2026-09-03, PENG 2026-10-07, `docs/methodology/operator_labelled_eps.md`) are printed with the arm each lands in. Two names decide nothing.

## The read (frozen)

- **The only read used:** `valid_from_date <= alert day <= as_of_date`, and per (period type, period end, source) the **earliest** read on or after the alert day. This mirrors the SQL of `db.get_analyst_estimates_asof` (`ORDER BY ... as_of_date ASC`). Its docstring says "newest read wins"; the code does the opposite and the code is what is mirrored, because the earliest read is the one closest to what was known on the alert day.
- **Thin coverage:** a row with fewer than 3 revenue analysts, no count, or a source that never reports a count is dropped (`estimate_for_scoring`, mirrored). The alert is then **unknown**, never "not durable".
- **Same-day read (JUDGED):** both forecasts of a pair were read on the alert day itself (`as_of_date` = alert day): the 18:12 ET read that evening. The recorder's population is every ticker with a live alert, so a first-time name is read the same evening. A read on day +1 to +3 is taken after those sessions have traded and can already hold revisions made on the move, so it is not judged.
- **Late read (reported, not judged):** same-day reads plus reads 1–3 calendar days late (the rule before the amendment), and a separate line for the alerts whose first usable read was 1–3 days late.
- **Wide read (reported, not judged):** any read inside the honest window, however late. The honest window assumes a forecast stands unchanged from the last filing to the read. Analysts revise between filings, and they revise up after a stock runs, so a late read can carry the outcome into the forecast. A wide-read or late-read split that the same-day read does not show is treated as that leak, not as a finding.
- A forecast of zero, negative or missing revenue makes the alert unknown (`zero_or_missing_forecast`), counted. How a $0 forecast should read on a live axis stays his call.
- **Earnings-day check (reported, not judged):** the same-evening read on an earnings-day alert already holds analysts' first revisions to the print, and a big beat moves both the projected growth and the run. The verdict line is printed again for non-earnings alerts only, for earnings alerts only, and for alerts whose earnings status is unknown (never folded into non-earnings). Earnings status is the stored-row proxy in the table above; non-earnings needs a fundamentals row at most 7 calendar days old. A SPLIT that the non-earnings line does not show goes to him flagged as possibly the print, not the forecast.

## Durable (frozen)

Two tests, each with its own verdict.

| Test | Measure, from one alert's read | Durable when | What it stands for |
|---|---|---|---|
| **A — annual (the durability read)** | next fiscal year's forecast revenue / this fiscal year's forecast revenue − 1. The two year ends must be 330–400 days apart and the later one after the alert day | ≥ 25% | four projected quarters of growth, year over year — the closest stored match to Pradeep's shape |
| **Q — 2-quarter proxy (the 09-03 re-test)** | the later forecast quarter / the earlier forecast quarter − 1, compounded over four quarters. Quarter ends 60–130 days apart, the later one after the alert day | ≥ 25% a year (5.7% quarter on quarter) | whether the two-quarter horizon separates winners. **It cannot tell growth from seasonality** (a retailer's holiday quarter passes it), and it is one sequential step, not four quarters |

- Period ends within 20 days of each other are one period (the recorder's rebuilt quarter ends can drift); the earlier read is kept.
- 25% is the rubric's own realized-growth line (`catalyst_rubric.py`: under 25% caps the grade at strong; revenue axis score 3 starts at 25%). **40% is printed beside it and not judged** (his 39%-class example).
- Arms: **durable**, **rest**, **unknown**. Unknown is never merged into rest; its own winner rate is printed, since un-covered names may be exactly the neglected ones that run.
- The realized leg is printed (how many durable alerts also had ≥ 25% realized growth in the just-reported quarter) and is not a condition of any arm: it covers only part of the population and the question here is the projected leg.

## Outcome (frozen)

- **Big winner** = within sessions +1..+15 after the alert day, the highest high reaches the alert-day close plus 5 average daily ranges. Average daily range = mean of (high − low) / close over the 20 bars before the alert day (at least 10 needed) × the alert-day close. This is #684's runner definition (`scripts/probes/_684/study.py`), which read about 1 in 10 on 2026 alerts.
- Printed, not judged: 30 sessions; reach of 8 daily ranges; best close ≥ +50% over the alert-day close; the median reach and median best close per arm.
- **60 sessions is unreadable today and is not run:** the first stored forecast is 09-03 and the bars end about 11-27, roughly 60 sessions in all, so almost no alert has 60 sessions behind it.
- An alert counts when the calendar holds the full window after its day. A name whose own bars stop early stays in with the bars it has (no survivorship drop).
- **Large jumps:** a close that triples or thirds against the bar before it, anywhere from the 20 prior bars to the window end, is checked, never dropped on size. The alert is excluded (and listed by name) only when the jump bar carries a split row, when any bar in the span has a split row marked not applied, or when a close within the next 2 sessions gives back at least half of the jump on a log scale (a bad print; bars after the window end are read for this check only). **Every other large jump counts — a winner if it reaches the bar — and is listed by name** with how many later sessions were checked (0 = no later bar yet, flagged unverified). No alert-day bar or under 10 prior bars: no outcome, counted.

## Statistic and pass bar (frozen; amended 2026-11-30)

Judged per test on: **same-day read, 25% line, 15 sessions.** Declared direction: durable holds MORE big winners.

- Winner rate in durable and in rest; lift = durable rate / rest rate; one-sided Fisher exact p.
- **SPLIT** needs all of: at least 8 durable alerts; at least 3 winners among them; lift ≥ 2; p < 0.05; and with the ISO week holding the most winners removed, still at least 2 durable winners and lift ≥ 1.5. Below the NULL floors it prints as "SPLIT (thin)".
- **NULL** needs all of: at least 30 durable alerts, at least 60 rest alerts, at least 10 winners across the two arms, lift under 1.5, **and a 2x lift excluded**: if the durable arm truly won twice as often, each winner would sit in it with probability 2·n_durable / (2·n_durable + n_rest); the chance of seeing this few durable winners or fewer among the winners found must be under 10%.
- **UNREADABLE** is everything else: too few alerts or winners, a lift between 1.5 and 2, or a flat-looking reading that cannot rule out 2x.

**Looks at prices (frozen).** Stage 1 reads counts only and may run any number of times. Stage 2 reads prices and is limited:

| Look | When | What it can read |
|---|---|---|
| First look (`--look first`) | once per test, at the first stage-1 count (the first pull or a later monthly one) that shows **8 durable** alerts, settled, on the same-day read. Under 8 the test reads UNREADABLE by count and no outcome is computed | SPLIT or UNREADABLE. A NULL needs the 30 + 60 counts; if a test already meets them at its first look, that look is its final one |
| Final look (`--look final`) | once per test, at the first monthly stage-1 count that shows 30 durable + 60 rest, settled, on the same-day read | SPLIT, NULL or UNREADABLE. No stage 2 for that test after it, whatever it reads |
| Stop | the stage-1 count on or after **2027-06-30** with a test still under those counts | that test is **closed UNREADABLE, no price read**; the recorder question goes to him with the count |
| Early stop | a stage-1 count on or after 2027-03-31 whose straight-line projection leaves the floors out of reach by 06-30 | the same close, earlier. A close is final by the ledger even if later counts recover |

- The gates are counts only (the winner floor cannot be seen without prices; it is a condition of the NULL, not of the look). The gate counts alerts before the outcome exclusions (split, bad print, short history) and the verdict counts after them, so a final look taken at exactly 30 + 60 can land just under the NULL floors; it is still that test's final look. "Today" is the last session in the dump, never the wall clock. `analyze.py` computes outcomes only for a test that is due a look; the code cannot see earlier runs, so each look is written in the ledger under RESULT and the ledger is checked before stage 2 runs.
- The two tests share alerts and prices. A verdict line is printed only for the test being looked at.
- **False-split rate:** under no real difference the SPLIT rule fires 1–3% of the time per look (table). Two looks on each of two tests: at most about 1 in 10 that some look somewhere prints a SPLIT by chance. A first-look SPLIT is "thin" and is a lead for him, not a verdict.

What the sample can see — the chance each verdict is read. Exact binomial enumeration of the frozen rule over every (durable winners, rest winners) cell, made-up rates, without the drop-a-week step (it can only lower SPLIT). Reproduce with `python3 analyze.py --power`; the selftest checks the enumerator against the reviewer's figures for the old rule.

| durable / rest alerts | rest-arm winner rate | SPLIT: no difference | SPLIT: true 2x | 3x | 4x | NULL: no difference | **NULL: true 2x** | NULL: true 3x | old rule, NULL at true 2x |
|---|---|---|---|---|---|---|---|---|---|
| 8 / 22 | 10% | 1% | 9% | 23% | 40% | 0% | **0.0%** | 0.0% | 0% |
| 20 / 60 | 10% | 2% | 21% | 54% | 82% | 0% | **0.0%** | 0.0% | 0% |
| 30 / 60 | 10% | 2% | 25% | 65% | 91% | 13% | **3.4%** | 0.4% | 22% |
| 30 / 90 | 10% | 3% | 31% | 73% | 94% | 25% | **4.6%** | 0.5% | 24% |
| 60 / 180 | 10% | 3% | 50% | 92% | 100% | 54% | **5.7%** | 0.2% | 20% |
| 90 / 270 | 10% | 2% | 51% | 95% | 100% | 68% | **5.9%** | 0.1% | 15% |
| 20 / 60 | 6% | 2% | 13% | 32% | 55% | 0% | **0.0%** | 0.0% | 0% |
| 30 / 60 | 6% | 2% | 16% | 41% | 67% | 1% | **0.8%** | 0.3% | 6% |
| 30 / 90 | 6% | 3% | 19% | 48% | 75% | 5% | **1.8%** | 0.5% | 13% |
| 60 / 180 | 6% | 3% | 35% | 78% | 96% | 34% | **5.8%** | 0.6% | 25% |

- **A correct pipeline with a real 2x effect reads NULL at most 6% of the time on this grid** (target: at most 10%).
- **The price of that:** at the look floors a truly flat effect reads NULL only 1–25% of the time. The final look is mostly a detector for a 3x-or-larger split (41–73% at the floors); a NULL needs about 60 durable + 180 rest alerts to be read half the time when nothing is there.
- A 2x lift is seen as a SPLIT at most half the time at any size on this grid (the rule needs the measured lift itself to reach 2).

## Expected n, stated before the pull (estimates, amended 2026-11-30; stage 1 prints the truth before any price is read)

Derived from the repo's own live alert counts, not from ticker coverage (the 137 covered tickers are every name with a live alert since the recorder's rolling start, a wider set than the alerts in the window):

| Fact already in the repo | Source |
|---|---|
| 19 live alerts on 18 market days from 09-01 | `327_delayed_entry_diagnosis_2026-09-26.md` |
| 25 live alerts 08-27 → 09-25, about 25 a month | `327_hypotheses_2026-09-27.md` |
| Big winners by this file's definition: 35 of 306 alerted rows, 11.4% (May 1 – Sep 3); **0 of the 20 alerts** in the 08-15..09-03 block | `684_ep_runner_selection_2026-09-28.md` |

- These are September rates under today's rules: about 1.05–1.2 alerts a session. Whether they held through the bear phase is not known until stage 1.
- The brief's 137 covered tickers do not contradict this: the recorder follows every ticker with a live alert in the trailing 30 days (`POPULATION_LOOKBACK_DAYS`), so rows stored from 09-03 cover alerts back to about 08-04, including the heavier weeks before the 08-22 rule change (93 alerts in August), and forward to 11-27, past the last settled day.
- **Alerts 09-03 to about 11-05** (the last day with 15 sessions behind it; 45 sessions): **about 45–52** after the repeat rule. The earlier 80–110 was about double.
- **Test Q:** if half to two-thirds have a same-day read with at least 3 analysts, about 23–35 known; if a fifth to a third of those are durable, about 5–12 durable and 15–26 rest. At a 0–10% winner rate that is **0–3 winners in all, under 1 expected in the durable arm.** A SPLIT needs 3 durable winners. **Test Q is expected to read UNREADABLE on this pull** — by count with no outcome computed if it has under 8 durable, otherwise at its first look.
- **Test A:** annual rows exist only from 10-19, so 14 sessions of alerts (10-19..11-05): about 15–17 alerts, 8–11 known, 2–4 durable. **Test A is expected to read UNREADABLE by count on this pull, with no outcome computed**; its first look stays unused until a monthly count shows 8 durable (about late December 2026 to late February 2027 at these rates).
- **Reaching the final-look floors (30 durable + 60 rest, settled):** at those shares the durable arm grows by about 0.1–0.3 alerts a session. By the 2027-06-30 stop test A has about 160 settled sessions behind it (about 17–45 durable, 57–102 rest) and test Q about 190 (about 21–53 durable, 68–122 rest). **Roughly an even chance each test meets the floors by the stop, and it turns on the durable share, which stage 1 prints on the first pull.**
- **Reaching a NULL:** even with the floors met, a truly flat effect reads NULL 1–25% of the time. **A NULL on test A by 2027-06-30 is unlikely — on the order of 1 in 10 even if projected growth does nothing.** The realistic outcomes by the stop are a 3x-class SPLIT or UNREADABLE. Whether the recorder runs that long for that read is his call; stage 1 on the first pull replaces these guesses with counts.
- Coverage hole, all counted as unknown: tickers the recorder never stored, names with fewer than 3 analysts (the neglected names), every Finnhub-only name, alerts whose first read came a day or more late, and alerts whose 10-Q landed after the alert day with no read before it.

## What each outcome means

| Test A (annual) | Test Q (2-quarter) | Meaning for the axis | Meaning for the recorder |
|---|---|---|---|
| SPLIT (thin, first look) | any | a LEAD only: not sent to him as a verdict; the test's final look at the NULL floors decides | keeps running |
| SPLIT (final look) | any | goes to him with the calls the DoD lists (the bar, flag vs exclude, the $0 forecast, which source wins); nothing ships before sign-off + CHANGE_PROCESS | keeps running |
| NULL | not SPLIT | **the axis dies at STEP-0** (a NULL now also excludes a 2x lift) | re-evaluated for retirement (his call) |
| NULL | SPLIT | conflict: to him as one table, no verdict from me | keeps running until he rules |
| UNREADABLE | SPLIT | a lead only (the proxy cannot exclude seasonality); the axis is not decided | keeps running |
| UNREADABLE | NULL or UNREADABLE | **no verdict; an unreadable sample is not a NULL and kills nothing** | keeps running; stage 1 (counts only, no price) monthly; one final stage-2 look per test at its floor crossing; closed UNREADABLE at the 2027-06-30 count (or the early stop) if the floors are not met, and the recorder question then goes to him with the count |

- A NULL on test Q alone says the two-quarter leg does not separate winners at 2x; whether the recorder then keeps only the annual rows is his call.
- At about 0.55–0.8 known alerts a session (the September alert rate times an assumed half to two-thirds with a same-day read), test A reaches its floors somewhere between about mid-April 2027 and never before the stop. The gate is the stage-1 count, not a date; the stop is the date.

## Limits, known before the run

- The same-evening read (18:12 ET) is taken about nine hours after a 09:35–09:45 alert. On an earnings-day gap it can already hold analysts' first revisions to the print. A live axis would read at grade time, in the morning. This gap cannot be closed from stored rows; the unjudged non-earnings line is the check, and its earnings flag is a proxy (fundamentals rows can be stale or missing, which reads as unknown).
- Fiscal-year position differs by name: for one company "next fiscal year" starts next month, for another in eleven months. Test A compares names at different distances from the projected year.
- yfinance period ends are rebuilt, not vendor-stated, for most quarter rows. The gap rules turn a mislabelled pair into unknown rather than a wrong ratio; the count is printed.
- All of the window sits in the bear phase he called in November 2026 (`bear-market-regime-nov-2026`): big winners are scarcer than #684's 1 in 10, and a read here is a read on this regime.
- One period, about 45 alert sessions, one earnings season. Winners cluster by week; the drop-a-week check is the only guard.
- The 2x-exclusion number treats each winner as landing in the durable arm with a fixed probability given the winner total. That is exact for rare events and approximate at a 10–20% winner rate; the exact enumeration in the table is the check that the NULL rate at a true 2x stays under 10%.
- The realized leg rests on a model's extraction from news and covers only strong earnings alerts; it is printed, never judged.
- Whether `mi_daily_closes` is split-adjusted for every name is not known to the author. A split with no row in `mi_splits` whose jump holds would be counted as a move; every counted large jump is listed by name so it can be checked by eye before the verdict is reported.

## How to run (orchestrator, read-only)

```
cd scripts/probes/_333_step0_1130
psql -A -F '|' -f q_pop.sql    > q_pop_out.txt
psql -A -F '|' -f q_est.sql    > q_est_out.txt
psql -A -F '|' -f q_closes.sql > q_closes_out.txt
python3 analyze.py --selftest
python3 analyze.py                         > stage1_out.txt   # composition + look gate; no price read
python3 analyze.py --outcomes --look first --test Q > stage2_first_Q.txt   # first look: computed only for a test with 8 durable settled
# later, monthly: re-pull, run stage 1 only; its LOOK GATE line says which look a test is due. Check the ledger, then:
python3 analyze.py --outcomes --look final --test <A|Q> > stage2_final_<test>.txt   # that test's one final look
```

## RESULT

Look ledger (one line per stage-2 run, written the day it runs; a test may appear at most twice: once `first`, once `final` or `closed`):

| Date | Last session in the dump | Test | Look | Settled same-day durable / rest | Verdict |
|---|---|---|---|---|---|
| 2026-11-30 | 2026-11-27 | Q (2-quarter) | first | 16 / 15 | UNREADABLE (floors for a NULL not met) |
| 2026-12-28 | 2026-12-28 | A (annual) | first | 25 / 22 | UNREADABLE (floors for a NULL not met) |

Changes after the freeze: none. No crash. One pull 2026-11-30 (`scripts/probes/_333_step0_1130/q_*_out.txt`, pull stamps beside them); stage 1 `stage1_out.txt`, stage 2 `stage2_first_Q.txt`.

**Stage 1 (counts):** 288 live alerts 06-01..11-24; 166 have any honest-window estimate. Test A (annual, from 10-19): 62 judged alerts, 22 durable / 19 rest / 21 unknown; settled at 15 sessions 7 / 9 — first look NOT open (needs 8 durable). Test Q (2-quarter, from 09-03): 95 judged, 27 / 28 / 40; settled 16 / 15 — first look open. All judged reads were same-day (lag 0). Finnhub and yfinance land on opposite sides of 25% on 4 of 50 alerts. Straight-line projection to 2027-06-30: A about 84 durable / 107 rest, Q about 70 / 66 (Q may not reach 60 rest).

**Stage 2, test Q first look (judged: same-day read, bar 25%, 15 sessions):** durable 1 of 16 reached 5 daily ranges, rest 1 of 15; lift 0.94x, one-sided Fisher p 0.77. **FROZEN VERDICT: UNREADABLE** — kills nothing, decides nothing. Test Q's next and last look is its final look at 30 durable + 60 rest.

Unjudged lines, recorded so they are not re-derived: at 30 sessions durable 2 of 9 vs rest 1 of 11; at the 40% bar 30 sessions 2 of 6 vs 1 of 14 — both too thin to mean anything. ⚠ In the WIDE read the names with NO usable estimate (no coverage, thin analysts) carry most of the big winners: 19 of 162 at 15 sessions (11.7%) against 3 of 87 covered (durable 2 of 50, rest 1 of 37). That is the neglect class the sketch warned never to penalise, seen once and not tested; it is a lead, not a finding.

**2026-12-28 PT, second pull (his "Yes"; `scripts/probes/_333_step0_1229/`, same `analyze.py`, no change after the freeze).** Stage 1: 304 live alerts 06-01..12-23, 81 stored days. Test A 78 judged, settled 25 durable / 22 rest / 22 unknown; test Q settled 28 / 31 / 43, its final look (30 + 60) not due. Test A first look: durable 1 of 25 reached 5 daily ranges, rest 3 of 22; lift 0.29x, one-sided Fisher p 0.96. **FROZEN VERDICT: UNREADABLE**, kills nothing. Unjudged: at 30 sessions durable 4 of 17 vs rest 2 of 12; median best close +15.8% durable vs +6.4% rest at 15 sessions, not the frozen measure. Test A's next and last look is its final one at 30 + 60. Stage 1's own projection: both tests reach 60 rest before the 06-30 stop.

**What it means:** no verdict on the axis; the recorder keeps running. Next: stage 1 counts monthly; test A's first look when it shows 8 settled durable (about mid-December at the current rate); each test's final look at 30 + 60; anything still under the floors at the 2027-06-30 count closes UNREADABLE and the recorder question goes to him with the counts.

## Amendment 2 — 2026-11-30, pre-data (no prod row read)

- `--outcomes` now requires `--test A|Q`: one look on one test per run, so a later look on one test can never print a second verdict for the other (re-check finding 1c).
- A first-look "SPLIT (thin)" on the annual test is a lead only and is not sent to him as a verdict; only a final-look SPLIT goes to him (outcome table and analyze.py's AXIS READ agree).
- Corrections: #684's held-out block is 08-15..09-03; the independent wider sweep's worst NULL rate at a true 2x is 6.9% (120 durable / 180 rest, 5% winner rate), still under the 10% target.
