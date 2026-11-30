# #333 STEP-0 — does projected revenue growth split the big winners among real EP alerts? (prereg, FROZEN before any data)

- **The question (PLAN #333, review `analyst_estimates_60d_accrual_333`):** Pradeep's durable catalyst is at least 2 quarters of realized high revenue growth plus at least 4 quarters of PROJECTED high revenue growth. The rubric already scores the realized leg. On real EP alerts, do names whose stored analyst forecasts showed high projected growth on the alert day produce big winners more often than the rest?
- **Status:** every rule below is frozen in this commit together with the probe `scripts/probes/_333_step0_1130/` (`q_pop.sql`, `q_est.sql`, `q_closes.sql`, `analyze.py`). No prod row has been read to write this: the author cannot reach prod, and the only facts used are the coverage counts in the task brief (checked 2026-11-30) and the code. Before the freeze `analyze.py` ran its inline selftest and one end-to-end pass on made-up rows. Frozen in two commits, both before any data: the first held the full definitions; the second (a pre-data review fix) scoped the judged tables to alerts on or after the first stored estimate day and guarded a zero close.
- **THE LINE:** read-only evidence, $0, no LLM call, no new fetch. Nothing in `agents/` changes. The durability axis is a detection-criterion change: his sign-off and CHANGE_PROCESS come before anything ships, shadow included, whatever this reads.
- **The tail is the target, never the median** (`measure-the-tail-not-the-median`). Medians are printed as a secondary line and decide nothing.

## What is stored, and what is not (this shapes every definition)

| Need | Where it lives | Usable? |
|---|---|---|
| EP alert population | `mi_ep_alerts`, live rows (`db.LIVE_SOURCE_SQL`) — the same population the recorder follows (`db.get_analyst_estimate_population`) | yes |
| Forecast revenue, with analyst count | `mi_analyst_estimates`, source `yfinance`: two quarters per read since 09-03, two fiscal years per read since 10-19 | yes |
| Forecast revenue, Finnhub | same table, source `finnhub_calendar` | no analyst count, so `estimate_for_scoring` returns None on every row: never an arm, printed as a cross-check only |
| Year-ago actual quarterly revenue | **not stored anywhere.** The recorder drops yfinance's `yearAgoRevenue` and `growth` on purpose (`normalize_yfinance_quarterly_estimate` docstring); the rubric's older quarters come from a live yfinance call that is never persisted (`catalyst_rubric_runtime._augment_with_yfinance_historical`) | **no — a projected year-over-year rate for a quarter cannot be computed from stored rows** |
| Realized growth, just-reported quarter | `mi_ep_catalyst_metrics.q_revenue_yoy_pct` (percent; written only for earnings-day HIGH alerts graded strong or game-changer; extracted by a model from news) | partial coverage; descriptive only |
| Realized growth, quarter before | `mi_fundamental_flags.sales_yoy_latest`, newest row dated before the alert day | partial coverage; descriptive only |
| Forward prices | `mi_daily_closes` (open, high, low, close), `mi_splits` | yes |

Consequence: projected growth here is always **one forecast divided by another forecast from the same source**. That needs no year-ago actual and no currency.

## Population (fixed before any outcome)

- **Judged population (in-window):** every live-source row of `mi_ep_alerts` dated on or after the first stored estimate day (the smallest `as_of_date` in the table, 09-03 per the brief), one per (ticker, alert day), newest id (the table has no unique key on the pair). Every fresh-read table, its unknown arm and both verdicts use these alerts only.
- **Earlier alerts (06-01 up to that day)** are pulled too and appear in the wide-read tables only, where a later read can honestly reach back to the last filing. They can never have a fresh read, so they are kept out of the judged tables and out of the judged unknown arm (a June alert is a different period, not a coverage hole).
- **Safeguard-blocked alerts are INCLUDED** (`real-eps-regardless-of-safeguards`): no join to trades, orders, breakers or tiers. No tier or catalyst filter.
- A repeat alert on the same ticker within 21 calendar days of a kept alert is dropped and counted (its window overlaps the first one's). The rule runs on in-window alerts first, so an earlier alert that cannot be judged never drops one that can.
- His labelled EPs in the window (CHPT 2026-09-03, PENG 2026-10-07, `docs/methodology/operator_labelled_eps.md`) are printed with the arm each lands in. Two names decide nothing.

## The read (frozen)

- **The only read used:** `valid_from_date <= alert day <= as_of_date`, and per (period type, period end, source) the **earliest** read on or after the alert day. This mirrors the SQL of `db.get_analyst_estimates_asof` (`ORDER BY ... as_of_date ASC`). Its docstring says "newest read wins"; the code does the opposite and the code is what is mirrored, because the earliest read is the one closest to what was known on the alert day.
- **Thin coverage:** a row with fewer than 3 revenue analysts, no count, or a source that never reports a count is dropped (`estimate_for_scoring`, mirrored). The alert is then **unknown**, never "not durable".
- **Fresh read (primary):** both forecasts of a pair were read within 3 calendar days of the alert day. In the normal case that is the 18:12 ET read on the alert day itself.
- **Wide read (reported, not judged):** any read inside the honest window, however late. The honest window assumes a forecast stands unchanged from the last filing to the read. Analysts revise between filings, and they revise up after a stock runs, so a late read can carry the outcome into the forecast. A wide-read split that the fresh read does not show is treated as that leak, not as a finding.
- A forecast of zero, negative or missing revenue makes the alert unknown (`zero_or_missing_forecast`), counted. How a $0 forecast should read on a live axis stays his call.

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
- Excluded and listed by name: a close that triples or thirds from one bar to the next, or a split row marked not applied, anywhere from the 20 prior bars to the window end. No alert-day bar or under 10 prior bars: no outcome, counted.

## Statistic and pass bar (frozen)

Judged once per test, on: **fresh read, 25% line, 15 sessions.** Declared direction: durable holds MORE big winners.

- Winner rate in durable and in rest; lift = durable rate / rest rate; one-sided Fisher exact p.
- **SPLIT** needs all of: at least 8 durable alerts; at least 3 winners among them; lift ≥ 2; p < 0.05; and with the ISO week holding the most winners removed, still at least 2 durable winners and lift ≥ 1.5. Below the NULL floors it prints as "SPLIT (thin)".
- **NULL** needs all of: at least 30 durable alerts, at least 60 rest alerts, at least 10 winners across the two arms, and lift under 1.5.
- **UNREADABLE** is everything else: too few alerts or winners, or a lift between 1.5 and 2 that the sample cannot call.
- Two judged tests. Under no real difference the SPLIT rule fires about 2–3% of the time per test (table below), so roughly 1 in 20 across both.

What the sample can see (chance the SPLIT rule fires; exact binomial enumeration, made-up rates, run before the freeze):

| durable / rest alerts | base winner rate | no difference | true lift 2x | 3x | 4x |
|---|---|---|---|---|---|
| n = 8 / n = 22 | 10% | 1% | 9% | 23% | 40% |
| n = 20 / n = 60 | 10% | 2% | 21% | 54% | 82% |
| n = 30 / n = 90 | 10% | 3% | 31% | 73% | 94% |
| n = 60 / n = 180 | 10% | 3% | 50% | 92% | 100% |
| n = 20 / n = 60 | 6% | 2% | 13% | 32% | 55% |

- So **a NULL at the floors rules out a lift of about 3x or more, not a 2x one.** A 2x lift needs roughly 60 durable and 180 rest alerts to be seen half the time.

## Expected n, stated before the pull (estimates; stage 1 prints the truth before any price is read)

- Alerts 09-03 to about 11-05 (the last day with 15 sessions behind it): about 80–110 after de-duplication, from the brief's 137 covered tickers over 09-03..11-27.
- **Test Q:** about 60–80 known, of which roughly 15–20 durable and 45–60 rest; at a 6–10% base rate that is about 5–8 winners in all and 1–2 expected in the durable arm. Below the NULL floors: it can show only a lift of about 4x or more.
- **Test A:** annual rows exist only from 10-19, so fresh reads cover about 14 sessions of alerts (10-19..11-05): about 20–30 alerts, perhaps 15–20 known, a handful durable. **Test A is expected to read UNREADABLE on this pull**, whatever the data say.
- Coverage hole, all counted as unknown: tickers the recorder never stored, names with fewer than 3 analysts (the neglected names), every Finnhub-only name, alerts whose 10-Q landed after the alert day with no read before it, and alerts before 09-03.

## What each outcome means

| Test A (annual) | Test Q (2-quarter) | Meaning for the axis | Meaning for the recorder |
|---|---|---|---|
| SPLIT | any | goes to him with the calls the DoD lists (the bar, flag vs exclude, the $0 forecast, which source wins); nothing ships before sign-off + CHANGE_PROCESS | keeps running |
| NULL | not SPLIT | **the axis dies at STEP-0** | re-evaluated for retirement (his call) |
| NULL | SPLIT | conflict: to him as one table, no verdict from me | keeps running until he rules |
| UNREADABLE | SPLIT | a lead only (the proxy cannot exclude seasonality); the axis is not decided | keeps running |
| UNREADABLE | NULL or UNREADABLE | **no verdict; an unreadable sample is not a NULL and kills nothing** | keeps running; stage 1 (counts only, no price) is re-run monthly and stage 2 only once the NULL floors are met for test A |

- A NULL on test Q alone says the two-quarter leg does not separate winners at 3x; whether the recorder then keeps only the annual rows is his call.
- At about 1–1.5 known alerts a session, test A reaches its NULL floors (30 durable + 60 rest, settled) no earlier than roughly late February 2027. That date is an estimate; the gate is the stage-1 count.

## Limits, known before the run

- The same-evening read (18:12 ET) is taken about nine hours after a 09:35–09:45 alert. On an earnings-day gap it can already hold analysts' first revisions to the print. A live axis would read at grade time, in the morning. Stage 1 prints the read-lag spread; this gap cannot be closed from stored rows.
- Fiscal-year position differs by name: for one company "next fiscal year" starts next month, for another in eleven months. Test A compares names at different distances from the projected year.
- yfinance period ends are rebuilt, not vendor-stated, for most quarter rows. The gap rules turn a mislabelled pair into unknown rather than a wrong ratio; the count is printed.
- All of the window sits in the bear phase he called in November 2026 (`bear-market-regime-nov-2026`): big winners are scarcer than #684's 1 in 10, and a read here is a read on this regime.
- One period, about 45 alert sessions, one earnings season. Winners cluster by week; the drop-a-week check is the only guard.
- The realized leg rests on a model's extraction from news and covers only strong earnings alerts; it is printed, never judged.
- Whether `mi_daily_closes` is split-adjusted for every name is not known to the author; the suspect-bar rule is the guard, and every exclusion is listed by name.

## How to run (orchestrator, read-only)

```
cd scripts/probes/_333_step0_1130
psql -A -F '|' -f q_pop.sql    > q_pop_out.txt
psql -A -F '|' -f q_est.sql    > q_est_out.txt
psql -A -F '|' -f q_closes.sql > q_closes_out.txt
python3 analyze.py --selftest
python3 analyze.py            > stage1_out.txt    # composition; no price read
python3 analyze.py --outcomes > stage2_out.txt    # the one outcome run
```

## RESULT

(empty — written after the run, below this line, with any crash or change after the freeze listed first)
