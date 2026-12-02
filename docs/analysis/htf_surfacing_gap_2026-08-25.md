# HTF — we had the names and never told him (2026-08-25)

**Both high-tight-flag setups the operator brought in this week came from Twitter, not from us.
In one case we had the right read a day before the trader bought it, sitting in a table nobody
looks at.**

Recorded at his instruction ("keep this record"). Evidence-only; no rule, threshold or toggle
was touched.

---

## CDNA — we were RIGHT, and a day EARLY, and silent

Trader's post (2026-08-25): *"$CDNA long with one of the more textbook High Tight Flags I've seen
in the genomics/diagnostics/medicine theme."* **He bought it on 2026-08-19.**

Our own `mi_flag_candidates` rows for CDNA:

| scan_date | stage | base_age | note |
|---|---|---|---|
| 2026-08-12 | WATCH | 6 | runup 130%, close vs pivot −4.9% |
| 2026-08-13 | WATCH | 7 | −4.8% |
| 2026-08-14 | WATCH | 8 | −8.9% |
| 2026-08-17 | WATCH | 9 | −6.8% |
| **2026-08-18** | **TIGHTENING** | 10 | range 0.95, vol 0.65 |
| **2026-08-19** | **TIGHTENING** | 11 | range 1.00, vol 0.69 — **the day he bought** |
| 2026-08-20 | TIGHTENING | 12 | close vs pivot −5.6% |
| 2026-08-21 | TIGHTENING | 13 | −2.3% |
| 2026-08-24 | TIGHTENING | 14 | −4.5% |
| 2026-08-25 | TIGHTENING | 15 | **+2.1% above pivot** |

Run-up **130%** anchored 2026-06-09, pivot 2026-08-03 at **49.76**, base low **44.57**.
Chart facts from his screenshot agree: 6/22 close 25.05 → 8/3 high 49.76 = **+99% in 30 bars**,
then a **−9.5% over 11 bars** flag. RS 99, 50-day avg dollar volume **$42M**, market cap $2.46B —
liquid enough to be a real name, not a thin flyer.

**It never alerted.** 11 audit rows over 20 days, none of them an alert. The stage board lives in
`mi_flag_candidates` and no operator-facing surface renders it.

## HNGE — the same week, a different failure

The other HTF he brought in. We scan it every day and **reject** it: `runup_41%_below_90%`.
Its real move is 4 May $45.69 → $93.13 = **+104%**. Two defects, both filed as **#592**:
1. `_RUNUP_LOOKBACK_DAYS = 40` — HNGE's pole took ~50 sessions, so a 40-session window ending at
   the pivot starts 18 June at $85.01, two-thirds up the pole, and measures the stub.
2. The pivot is chosen by highest **volume**, not highest price (`flag_detector.py:659`) — it
   picked 11 Aug over 13 July, sliding the window further forward.

The anchor visibly drifts on our own rows: **77%** on 08-17 (anchored 14 May) and **41%** on 08-21
(anchored 18 June). Same stock, same move.

## What the pair proves

**CDNA is the control for HNGE.** Same detector, same code, and it anchors *correctly* on CDNA —
because CDNA's pole (30 bars) fits inside the 40-session window and HNGE's (~50) does not. So
**#592 is a WINDOW problem, not a detector problem.** That is worth more than either case alone.

And CDNA isolates a second, separate gap: **detection is not the binding constraint — surfacing
is.** We had the correct read, in the correct state, a day before an experienced trader acted on
it, and it reached nobody.

## Open, not resolved here

- **#592** — the pole-anchor window and the volume-chosen pivot. Measurement first: how many true
  flags are recovered and how many extra names admitted per day (both directions, P14). Detection
  criteria are THE LINE.
- **Surfacing** — `/flags` exists as a command; whether TIGHTENING/COILED should push rather than
  wait to be asked is the operator's call. Last 30 days: 1,540 names unqualified, 36 reached WATCH,
  11 TIGHTENING, 6 COILED, 1 TRIGGERED — so a push surface would be quiet, not noisy.
- **Not answered**: whether either name would have been *tradeable* by our rules, or what the
  entry and stop would have been. `#354` folds the flag detector into Family A for exactly the
  reason that a stage board is not a setup — a setup needs a defined buy point and stop, and
  WATCH/TIGHTENING/COILED/TRIGGERED are states.

---

## CDNA follow-up, 2026-09-24 — two flags, two breakouts, and our board never reached TRIGGERED

**The trader's update** (Leif Soreide, 2026-09-24 11:37 AM, operator-shared; tweet and his MarketSurge
chart saved in `docs/methodology/operator_shared_charts/2026-09-24_htf_cdna_leif_soreide/`):
*"$CDNA High Tight Flag. Took a first scale after a few risk multiples. Still long. Name is extended
and the greater genomics theme is still hot. This is not the kind of action you typically see when
you should be on the sidelines. Leaders that keep paying while the average stock looks soft are
exactly the kind of follow-through I want on the board for the next high tight flag masterclass."*
His chart on the day: $62.61, **+15.3%** on volume **+144%** over its 50-day average, RS 99,
0.7% off its 52-week high, 50-day average dollar volume $56.6M, market cap $2.81B. His marks: the
pole 6/22 close 25.05 → 8/3 high 49.76 (+99%, 30 bars), the flag 8/3 → 8/17 (−9.5%, 11 bars), a
second shelf with a 53.67 high in late August.

**Method and population:** every `mi_flag_candidates` row for CDNA from 2026-08-25 to 2026-09-23,
read from prod 2026-09-24 (n = 20 scan days). The COILED and TRIGGERED gates were read from
`flag_detector.py` the same day.

| scan dates | our stage | what it saw |
|---|---|---|
| 08-18 → 08-25 | TIGHTENING | first flag under the 49.76 pivot; 08-25 closed **2.1% above it** |
| 08-26 → 09-01 | unqualified | the pivot moved to each new high (51.13, then 53.67 on 08-27); base age 0–2 |
| 09-02 → 09-11 | WATCH | second flag under 53.67; pole re-measured as +96% from 07-08; base low 46.69 |
| 09-14 → 09-17 | TIGHTENING | price range tight (0.60–0.68 of the base's early range), volume not (0.90–1.06) |
| 09-18 → 09-23 | unqualified | new highs 54.49, 54.46, 56.85 moved the pivot again |

**What it shows:**
- **We saw both flags — TIGHTENING twice — and neither breakout could register.** TRIGGERED needs
  COILED within the last 5 sessions (`_COILED_LOOKBACK_DAYS`), and CDNA never reached COILED.
- **What blocked COILED differed each time.** August: price range never contracted (0.95–1.29 against
  a 0.75 bar). September: range did (0.60–0.68), but volume stayed at 0.90–1.06 of the base's early
  volume against a 0.70 bar, and the two-bar fresh-tight path read 1.0 against 0.6.
- **After each breakout the pivot follows the new high**, so the board resets to a young base instead
  of carrying a "broke out" state.
- **The surfacing gap from 08-25 still stands:** even TIGHTENING reached nobody.

## What this does not answer

- **One name, not a verdict.** Whether the 0.70 volume bar is too strict needs both directions measured
  across flags (#592 era); tuning on CDNA alone would be fitting one chart (his own rule for this corpus).
- **Tradeability.** A stage board is not a setup; this says nothing about an entry, stop or result by
  our rules (#354).
- **09-24 itself:** tonight's scan row was not yet written when this was recorded.

## MRNA, 2026-09-24 — a "model book" flag our detector rejected on depth every day (operator-shared)

**The post** (PBA @801010athlete, 2026-09-24 6:50 PM; image `docs/methodology/operator_shared_charts/2026-09-24_htf_mrna_pba/`):
*"Who knows what happens but this is a model book looking HTF. $MRNA"* — his chart: $194.82, +26.4% on
09-24, *"+128% from Pivot in 6 weeks"*, RS 99; the prior base 43.68–59.55 (Mar–Aug), a handle in August,
the 08-19 gap (a labelled real EP in `must_not_miss_eps.py`), then a tight flag in the 150–180 area.

**Method and population:** every `mi_flag_candidates` row for MRNA, 2026-08-17 to 2026-09-25 (n = 29),
read from prod 2026-09-25.

| scan dates | our stage | reason |
|---|---|---|
| 08-20 → 08-24 | unqualified | base 0–2 sessions old |
| 08-25 → 09-22 (not 09-16/17/18) | unqualified | `flag_low_128.61_below_75%_of_pole_176.66` — the flag's low sat 27% under the pole's high, the rule allows 25% |
| 09-16 | INVALIDATED | close 145.62 under the 20-day 145.67 |
| 09-17 → 09-18 | unqualified | moving averages not stacked (the 50-day far below) |
| 09-23 → 09-25 | unqualified | new highs moved the pivot; base 0–1 sessions |

- **A different failure from CDNA and HNGE:** not surfacing (CDNA) and not the pole window (HNGE, #592) —
  the **flag-depth rule** (low ≥ 75% of the pole's high) rejected it on every day of the flag, by about
  two points (27% vs 25%). The pole itself was measured correctly (+235% from 08-03).
- One labelled example; no threshold is changed on it. HTF stays behind EP.


---

## Update 2026-10-04 — #598 built: the digest now opens with the transitions, with numbers

- **Correction to "no operator-facing surface renders the stage board":** read from the code, the 17:25 ET
  digest (`send_flag_digest`, unchanged since 2026-05-01) already carried a `NEW TIGHTENING` roll-call of bare
  tickers, and listed every COILED name daily. So the gap was *numbers and re-entry*, not total silence:
  nothing to chart from (no run-up, pivot or tightness), and a name coming back from `unqualified` or
  INVALIDATED was missed by its `previous in (None, WATCH)` test. Whether the 08-18 digest actually reached him
  was not checked against prod from here.
- **Built** (branch `598-flag-stage-push`, not deployed): a `NEW TODAY` section at the top of that digest — one
  line per ticker that moved up into TIGHTENING or COILED (ticker · stage · run-up · pivot · base tightness),
  deduped per (ticker, stage, scan date), one `flag_stage_transition` audit row each. Owner:
  `docs/setups/htf.md` § "Surfacing".

---

## CDNA again, 2026-12-02 — HTF, now a continuation "Rocket Base" (Leif Soreide tweet, 12-02 07:07 ET)

- **His read:** HTF pole 08-31 low 46.69 → 10-30 high 90.87 (+95%, 44 bars), flag 10-30 → 11-20 (−24%, 16 bars),
  then a tight base under ~78 breaking out 12-02 (+8% at 09:55, RS 99). "Model book HTF stuff."
- **Our stage board (`scripts/probes/_htf_cdna_1202/q*.out`):** `unqualified` every day 10-20 → 11-19, reason
  `runup_87%_below_90%` (pivot 10-30 at 90.87, run-up anchored 09-10, not 08-31); flag depth 20.7% on 11-19 (passes).
  **No row after 11-19:** CDNA left the scanned universe (`rs_top200`, RS rank 145 on 11-19) through the whole base.
- **Two failures, both seen before:**
  1. **Pole window** — his pole is 44 bars; our 40-session window ending at the pivot starts ~09-02 and misses the
     08-31 low, so +95% reads +87%. Same class as HNGE (~50-bar pole). **Second labelled pole longer than 40 bars.**
  2. **Universe** — a pullback base drops RS out of the top 200, so the name is not scanned while the base forms.
- One example; no threshold changed. The continuation base itself is a FAMILY condition (CLAUDE.md), not a setup.
  HTF stays behind EP.
