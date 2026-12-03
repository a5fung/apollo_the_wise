# Verify: an_report.md (NTSK 12-03 revenue-score variants) — REVISE

Verifier run 2026-12-03 PT. Offline, $0. Prod read was attempted (`vf_q1.sql`) and denied by the auto-mode classifier; not worked around. Recount driver: `vf_tail.py` -> `vf_tail.out`. `an_run.py` re-run reproduces `an_results.txt` (only tie-order differs).

## Verdict

- **REVISE.** Scoring math, population and label joins hold. The outcome counts drop hits already seen: a short window that had already reached +20% was counted as "unknown", so "no big winner where one can be measured" is false (OUST, AAON, SITM had all reached +20%).
- The bottom line "no change to the revenue score yet" still stands: 0 operator-named EPs gained, 0 names over +50%, most windows still open. The reason given ("the flipped names did worse") must go; corrected, they are no worse than the rest.

## Checks

| # | Check | Result |
|---|---|---|
| 1 | Population | OK. Input is the 11-19 capture, not `pop_rows.tsv` (never produced; `pop_notes.md` says why). Era 08-22..11-18 primary, 05-19..08-21 outcomes only. One row per name-day (first event; 0 of 326 differ between events). Passes (72 / 57) and downgrades (176 / 150) both present. 08-06/08-07 extraction-outage rows sit in the earlier era only. Minor: primary count includes KRNT 11-19, which has no bars. NTSK and everything after 11-18 absent (stated). |
| 2 | Scoring math vs `catalyst_rubric.py` | OK. Re-run through the real `composite_with_scaling`: NTSK V0 20.0 / V1 22.0; FLEX 18.35 -> V2 22.94; MDGL 21.52 -> V1 24.21 / V3 26.9; SIMO 11-06 17.88 -> V1 21.12 (no flip) / V3 24.38; APP 20.65 -> V2 22.94. All match. Gate is composite-only (`ep_detector.py:5960`), so a pass restores the original grade. |
| 3 | Would-be score uses real catalyst points | OK. Live `SCORE_WEIGHTS`: strong 15, game changer 25 (x1.25 shown), game-changer floor 60 at gap >= 10 (SEZL 75.0 = floor). Stored scores rebuilt 3,089 of 3,089. NTSK 56.25 assumes regime multiplier 1.0; still >= 50 at 1.2. |
| 4 | Labelled-EP joins | OK. The 9 (ticker, date) pairs match `operator_labelled_eps.md`; none was downgraded by the score total, so the label set cannot separate the variants (correctly stated). |
| 5 | Outcome windows | **ERROR 1 and 2 below.** |
| 6 | Recommendation at the stated N | "No change yet" holds as "not shown"; the "did worse" reasoning does not. |

## Error 1 — +20% hits inside short windows were discarded

Max high only rises with more sessions, so a name that reached +20% in 7-11 sessions has reached it in 10 and 20. `an_run.py::outcome` returns None for any short window. Counts below are hits over ALL names, with the still-open count (a "hit of resolved" rate would be biased upward, since a short window can only resolve as a hit).

| Primary era, +20% within 10 sessions | Report | Corrected |
|---|---|---|
| V2 flipped (13) | 1 of 10 | 3 hit (OUST, AAON, SITM), 9 miss, 1 open |
| V1 flipped (8) | 1 of 7 | 2 hit (OUST, AAON), 6 miss, 0 open |
| Kept routine (163) | 18 of 121 | 27 hit, 103 miss, 32 open, 1 no bar |
| Already strong (72) | 6 of 46 | 13 hit, 40 miss, 19 open |
| +50% in 20 sessions, any primary group | none flipped | unchanged: no flipped name |

- Flipped names are not worse than the rest on the tail; nor shown better.
- Day-0 open-to-close (0 of 21 closed up 5%+, vs about 3 in 10) is arithmetically right but is not a tail measure and cannot carry the verdict.

## Error 2 — the sector row silently left out the date holding half the confirmed names

- The 10-session sector cell (0 of 9 confirmed) excludes the ten 11-06 confirmed names: they had only 9 sessions, so they were dropped as "too recent" although 5 had already hit +20% (AMD, AOSL, FORM, MTSI, SITM).
- Split by date: confirmed on 11-06 = 5 hit, 0 miss, 5 open; confirmed on other dates = 0 hit, 9 miss; not confirmed on 11-06 = 1 hit, 2 open; not confirmed elsewhere = 19 hit, 98 miss.
- So the 11-06 result is one semiconductor day, and with only 3 unconfirmed names that day it cannot separate the date from the flag. On other dates the confirmed names did not run. No lean toward or against sector confirmation is supported; the report's conclusion stands, but its stated count was incomplete.
- The flag counts other gappers, not news. The operator's cybersecurity-news point is still untested.

## Not checkable here

- NTSK's own stored axes (task text used; prod read denied).
- Whether the six "revenue 1 at fast growth" rows carried a not-a-number acceleration. Code path confirmed: `_yoy` in `catalyst_rubric_runtime.py` tests `if new and old`, and a NaN is truthy, so a blank newest yfinance quarter yields NaN growth, NaN acceleration, and `score_axis_1_revenue` returns 1 (checked: +257%, +43%, +25% with NaN all score 1).
- A fresh capture (9 more sessions since 11-18: 11-26 closed, 12-03 unsettled) would complete the 20-session window for 5 of the 9 open flipped rows (FLEX, SIMO 10-29, COHU, MDGL, FLYW); 11-05 names reach 19 sessions, 11-06 18, AAON 16.
