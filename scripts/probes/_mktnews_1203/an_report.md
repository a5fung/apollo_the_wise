# Market-moving events as catalysts — the bug did not cost NTSK; of 42 event names that did not alert, 22 already had a strong grade and up to 17 trace to the grade (2026-12-03 PT)

Research only. No code, config or threshold changed. Driver `an_run.py`, full output `an_results.txt`, bug probe `an_ntsk_bug_probe.txt` (all in `scripts/probes/_mktnews_1203/`).

## Answers

| Question | Answer |
|---|---|
| 1. Did the blank-quarter bug cost NTSK its score? | **No.** The bug can only produce a revenue score of 1; NTSK's stored revenue score is 2, which only a real, measured slowdown produces (+29% last quarter to +27%). NTSK lost its catalyst points to the scorecard RULE (growth easing scores 2 of 5), not to the bug. |
| 2. Is the system treating the NSA advisory as a catalyst? | **Not by design.** The news grader marked all 7 named members routine. A keyword-based correction lifted 6 to strong by accident of wording; CRWD was missed. Only NET, FTNT and IONQ alerted. |
| What a "strong" grade from the grader would have changed on 12-03 | **CRWD alerts** (lands exactly on the bar). **RGTI probably alerts and FFIV possibly**, through an existing rule that promotes an unscheduled, sector-confirmed strong to game changer. QNT stays short. NTSK is untouched: its text never names the event and its grade was removed by the earnings scorecard. |
| Do event-driven gappers run more than other gappers? | **Not shown.** Aug-Oct (all windows closed): 4 of 20 event names reached +20% within 20 sessions, against 36 of 124 other routine gappers and 33 of 127 strong ones. Policy/regulatory events are the only type with any tail (SECZ +83%). |
| Recommendation | **Option (a), narrow, as the one to test — not (b), not (c) yet.** It is his label written into the grader; it stops the outcome depending on wording. It is the operator's decision (grading change, CHANGE_PROCESS). |

## 1. NTSK and the bug

| Check | Result | Source |
|---|---|---|
| What the bug does | A blank Yahoo Finance quarter became not-a-number growth, which scored revenue **1** | fix in commit `52781b5f`, `catalyst_rubric_runtime.py` `_yoy` |
| NTSK stored scores (revenue, EPS, margin, beat, guidance, milestone) | 2, 4, 2, 3, 3, 1 = 20.0 of 39, floor 22 | `scripts/probes/_ntsk_1203/rubric.out` |
| Revenue score at +27% growth, run through the real scorer | blank acceleration (the bug) = 1 · unknown = 3 · slowing by 2 points = **2** · flat = 3 | `catalyst_rubric.py:78-106`, probe file |
| EPS score 4 | No blank-value path gives 4 (they give 0 or 1) | `catalyst_rubric.py:110-150`, probe file |
| Guidance score 3 | A raise under 10% scores 3 whether or not the size is known; the ~1% raise lost nothing | `catalyst_rubric.py:226-246` |
| What did cost NTSK | Scorecard 20 < 22 turned strong into routine (`ep_detector.py:5960`), catalyst points 15 to 0, shown score 37.5 instead of 56.25 against the bar of 50 | `_ntsk_1203/audit.out` |

Not checkable here: the acceleration input itself is not stored, and nothing was re-run in production.

## 2. How event names were graded, scored and alerted

Population: 823 graded gappers, 2026-08-24 to 12-03. The tier correction was the acting grade on every row. 59 rows are tied to a named external event (34 in 12 same-day clusters, 25 single names); 52 excluding 12-03.

Caution on the "news grader" column for earnings names: it is stored AFTER the earnings scorecard, so NTSK 12-03 reads routine although the grader said strong. The control groups below are split for that reason (earnings-type is a text heuristic).

| Group | Rows | Dates | Acting grade strong or better | Reached the bar | Alert rows |
|---|---|---|---|---|---|
| Event names, all | 59 | 18 | 39 | 17 | 17 (1 HIGH, 14 MODERATE, 2 logged with no tier) |
| — grader routine, lifted to strong | 33 | 13 | 33 | 17 | 17 |
| — grader routine, stayed routine | 20 | 13 | 0 | 0 | 0 |
| — grader strong / game changer | 6 | 5 | 6 | 0 | 0 |
| Other routine, not earnings | 242 | 59 | 0 | 0 | 0 |
| Other routine, earnings-type | 240 | 55 | 0 | 2 | 2 |
| Other strong | 237 | 61 | 237 | 65 | 65 |
| Other game changer | 24 | 17 | 24 | 23 | 23 |

- The grader called 53 of 59 event names routine (rule 4, `ep_detector.py:1564-1565`). The tier correction lifted 33 of them, but only when the rationale happened to contain both a "sector" word and an "event" word (`catalyst_tier_shadow.py:130-146, 295-298`). It does not recognise the event.
- Same day, same mechanism lifted SAIL, RMBS and RSI to strong with no event at all in their text. 49 of the 82 lifts in the window are non-event names.

### Held back ONLY by the catalyst grade

Score arithmetic in internal points (bar 40 in both eras; a strong grade is +15 internal = +18.75 shown; alert test is "at or over", `ep_detector.py:6682-6691`). Assumes the market-regime multiplier is unchanged.

| Case | Names | What happened after |
|---|---|---|
| Scored, routine, +15 reaches the bar | FSLR 11-04 (27 to 42), LITE 11-23 (25 to 40), TSM 11-23 (25 to 40), **CRWD 12-03 (25 to 40)** | FSLR day-0 −5.6%, best +4.3% in 20 sessions. LITE −3.4%, best +5.6% (7 sessions, open). TSM −5.7%, best +0.4% (7, open). CRWD no bar yet. |
| Routine, gap under 12%, never scored. A routine grade under a 12% gap is dropped before scoring (`ep_detector.py:2406`), but the pre-market volume floor drops names too and the stored gap is the last reading (128 routine names under 12% WERE scored, 225 were not) — so the grade is the likely cause, not a proven one, and the would-be score is unknown | MSTR 09-18, INFY, AI, AMT, DQ, SCZM, TTD, DELL 11-11, GGAL, HYMC, CIFR, EROC, USAR 12-02 (13) | +20% within 20 sessions: 1 hit (MSTR +25%), 4 miss, 8 open (HYMC +18% in 4 sessions, USAR +17% and EROC +18% in 1) |
| Scored, routine, still short with strong | UMC 11-23, VERA 11-27 | — |
| Other | CMC 10-05 (no score, near-zero volume) | — |

Already strong and still not alerted (grade was NOT the blocker): 22 event rows — 21 scored under the bar and SSMR 11-27 never scored. They include five of the six event rows that actually ran: SECZ 09-18 (+83%), SECZ 09-21 (+46%), FCEL 09-17 (+29%), FCEL 12-01 (+26%), SSMR (+23%). The sixth, MSTR 09-18, is in the routine row above.

Tally of the 42 event rows that did not alert: 22 strong but short · 4 routine that a strong grade lifts to the bar · 13 routine and never scored · 2 routine and short even with strong · 1 other.

### 12-03 in internal points (bar 40)

"With game changer" includes the existing floor of 60 for a game changer gapping 10% or more (`ep_rubric.py:274-277`); gaps are the last reading of the day.

| Name | In the event text? | Acting grade | Score now | With strong | With game changer | Alerted |
|---|---|---|---|---|---|---|
| NET | yes | strong | 50 | 50 | 60 | yes |
| FTNT | yes | strong | 40 | 40 | 50 | yes |
| IONQ | yes | strong | 40 | 40 | 50 | yes |
| QNT | yes | strong | 38 | 38 | 60 | no |
| FFIV | yes | strong | 37 | 37 | 60 | no |
| RGTI | yes | strong | 35 | 35 | 45 | no |
| CRWD | yes (news); the rationale cites the stale Zscaler deal | routine | 25 | **40** | 60 | no |
| NTSK | no (earnings) | routine (scorecard) | 30 | **45** | 60 | no |
| OKTA | no (earnings two days old) | routine | 25 | 40 | 60 | no |
| SAIL | no (price target) | strong (keyword lift) | 35 | 35 | 45 | no |
| QLYS, QBTS | no | routine | not scored | — | — | no |

**An existing rule already hands out game changer on days like this.** A grade that leaves the grader as strong, on an unscheduled, forward-looking catalyst, with the sector flag on, is promoted to game changer (`catalyst_tier_shadow.py:287-289`). Names lifted from routine never enter that rule; names the grader itself calls strong do. So option (a) is not only "+15":

| Event name (unscheduled and sector flag on) | Forward-looking? (re-derived from the stored 600 characters — a bound, the live check reads the full text) | Under option (a) |
|---|---|---|
| RGTI 12-03 | yes | game changer, 45 — alerts |
| FFIV 12-03 | not determinable | game changer (60) if forward-looking, else stays 37 |
| LITE 11-23 | yes | game changer, 60 — would have alerted; closed day 0 −3.4%, best +5.6% in 7 sessions (open) |
| NU 10-05, ARM 11-23 | not determinable | already alerted at 40; would rise to 60 if forward-looking |
| WDC 11-23 | reads backward | unchanged |

The sector flag is "Technology" and was on for 21 of 28 gappers on 12-03, so on a sector-flood day it is close to always on. The rule fired only 3 times in the whole window (CHRN, COGT, SNY).

## 3. Outcomes

Entry = day-0 open; max high measured from that open. Cells are **hit / miss / still open**; a short window that already reached the level counts as a hit. Daily bars end 12-02, so all seven 12-03 names have no outcome yet. November-December rows fall in the bear phase the operator expects momentum to fail in — a regime tag, not a verdict.

**All windows closed (Aug-Oct, before the bear phase)**

| Group | Rows | Day-0 closed up 5%+ | +20% in 10 sessions | +20% in 20 sessions | +50% in 20 sessions |
|---|---|---|---|---|---|
| Event names | 20 (9 dates) | 5 of 20 | 3 / 17 / 0 | 4 / 16 / 0 | 1 / 19 / 0 |
| Other routine, not earnings | 124 | 38 of 124 | 25 / 99 / 0 | 36 / 88 / 0 | 6 / 118 / 0 |
| Other routine, earnings-type | 102 | 33 of 102 | 17 / 85 / 0 | 25 / 77 / 0 | 0 / 102 / 0 |
| Other strong | 127 | 38 of 127 | 25 / 102 / 0 | 33 / 94 / 0 | 3 / 124 / 0 |
| Other game changer | 15 | 3 of 15 | 2 / 13 / 0 | 5 / 10 / 0 | 1 / 14 / 0 |

**Bear phase (Nov-Dec), most windows open**

| Group | Rows | Day-0 closed up 5%+ | +20% in 20 sessions | +50% in 20 sessions |
|---|---|---|---|---|
| Event names | 39 (7 with no bar) | 12 of 32 | 2 / 6 / 24 | 0 / 6 / 26 |
| Other routine, not earnings | 118 | 23 of 112 | 21 / 14 / 77 | 2 / 22 / 88 |
| Other routine, earnings-type | 138 | 42 of 136 | 34 / 27 / 75 | 1 / 37 / 98 |
| Other strong | 110 | 30 of 107 | 27 / 10 / 70 | 2 / 12 / 93 |
| Other game changer | 9 | 3 of 9 | 1 / 2 / 6 | 0 / 2 / 7 |

**Same dates only (the 17 event dates before 12-03), +20% in 20 sessions:** event names 6 / 22 / 24 of 52 · other routine not earnings 19 / 39 / 60 of 118 · earnings-type routine 16 / 27 / 21 of 64 · other strong 10 / 16 / 39 of 65.

**By event type (excluding 12-03; every cell is small — anecdotal)**

| Type | Events | Rows | Alerted | Day-0 closed up 5%+ | +20% in 20 sessions | +50% | Names that ran |
|---|---|---|---|---|---|---|---|
| Policy / regulatory | 13 | 16 | 1 | 8 of 16 | 4 / 7 / 5 | 1 / 10 / 5 | SECZ twice (one run), FCEL 09-17, MSTR 09-18 |
| Peer earnings sympathy | 9 | 12 | 6 | 2 of 12 | 0 / 2 / 10 | 0 / 2 / 10 | none yet (NTSK 11-19 +19.7% in 9 sessions) |
| Commodity | 6 | 12 | 2 | 6 of 12 | 1 / 3 / 8 | 0 / 3 / 9 | SSMR |
| Macro | 4 | 7 | 3 | 0 of 7 | 0 / 6 / 1 | 0 / 6 / 1 | none |
| Tech / industry announcement | 4 | 5 | 2 | 1 of 5 | 1 / 4 / 0 | 0 / 4 / 1 | FCEL 12-01 |

- The 14 event names that alerted before 12-03: none has reached +20% (7 closed misses, 7 open). The 6 event rows that did run were not alerted.
- 12-03 is a policy/regulatory event, the one type where names have run. That is 3 distinct names on crypto and power-policy news — a lean, not a finding.

## 4. Operator-named EPs

| Named EP in the window | In a cluster? | Note |
|---|---|---|
| PENG 10-07 | No | Company earnings, strong, alerted |
| ONT 11-05 | No | Company earnings, blocked as a takeover target |
| CHPT 09-03 | No | Never graded (market-cap floor) |

No operator-named EP was an event member. The only label for this class is his 12-03 call itself — one event.

## 5. Design options

| Option | What it would have admitted before 12-03 | How those did | 12-03 | Verdict |
|---|---|---|---|---|
| **(a) Grader prompt:** a named, dated external event that materially changes demand or expectations for the company's business is a catalyst (strong); peer-earnings sympathy and sector rebounds stay routine | Proxy by hand-tagging (the grader was not replayed): 14 routine event rows. 3 cross the bar (FSLR, LITE, TSM; LITE as a game changer). 10 were never scored, so their result is unknown (some may still fail the pre-market volume floor). Of the 33 already lifted, 30 keep their score; NU, ARM and WDC could be promoted to game changer. | The 3 that cross all closed day 0 down 3-6% and none ran (2 still open). Of the 10: MSTR 09-18 +25%; HYMC, USAR, EROC up 17-18% with windows open. | CRWD alerts (on the bar). RGTI probably alerts and FFIV possibly, via the existing game-changer promotion. QNT and NTSK unchanged. | **Recommend as the one to test** |
| **(b) Cluster rule:** N or more gappers sharing one named event lifts members | N at 2: FSLR crosses; AMT, DELL, HYMC become scoreable. N at 3: HYMC only. | FSLR faded; HYMC +18% in 4 sessions (open) | CRWD only. The text-silent names (NTSK, SAIL, OKTA, QLYS, QBTS) are not reached. | No — 29 of 34 cluster members already act as strong; it needs event matching that does not exist (the stored sector is "Technology", 21 of 28 gappers that day) |
| **(c) Earnings names:** scorecard downgrade offset when the gap is also driven by a market-moving event | Earnings-type routine names on a cluster date in the event's own industry: HL, ENLT, DOCN (22, 10, 22 internal — none reaches 40 with +15), SITM and QLYS (not scored). **0 admitted.** | — | NTSK alerts (45 internal, 56.25 shown) — if something links it to the event, which its text does not. | Not yet — one case, and it needs the same missing link as (b) |

**Why (a), against the goal (catch real EPs and big winners):**
- It makes the system's grade match his label instead of relying on wording. Today CRWD missed and SAIL was lifted for the same reason: keywords.
- It is small: 3 extra alerts in 3 months on scored names, plus up to 10 unknowns. It must also say whether an event-strong grade may enter the game-changer promotion — on a sector-flood day that rule would fire widely.
- Honest limit: nothing here shows event names run more than other gappers, and the three it would have added faded. It does not fix QNT or NTSK, and it reaches RGTI and FFIV only through the sector-flag promotion.

**Decisions that are his (not pre-decided here):**

| Fork | 1-line recommendation |
|---|---|
| Test option (a) with one grader replay on these 59 rows plus a control set of plain sector-rebound days, then decide | Yes — a paid run, to be priced before it starts |
| Should a top-tier event grade game changer for direct beneficiaries? (It is what clears FFIV, QNT and RGTI.) The existing promotion rule would already do this for some names under (a), on a coarse sector flag. | Decide it explicitly rather than let the sector flag decide; wait for the 12-03 windows to close — no outcome evidence yet |
| Earnings names on an event day (NTSK) | Wait; one case. The softer-revenue study already covers NTSK's own 2-point gap |

## What the data cannot see

- **12-03 outcomes.** No daily bar yet; every 12-03 window is open.
- **The grader's answer to a new prompt.** Option (a)'s admit list is my hand-tagging of 59 rows, not a replay; which events are "material" is a first pass, not his label.
- **Would-be scores of the 13 names never scored**, why each was dropped, and whether they pass the pre-market volume floor.
- **The forward-looking input for the game-changer promotion.** It is not stored; re-derived here from 600 characters.
- **Score scale.** Rows before 11-28 treated as the old scale (bar 65): every 11-23 alert sits at 65 or higher, AUGO 11-27 scored 55 with no alert, and the first alerts at 50 appear on 12-01.
- **Events the text never names** (NTSK). The stored news is capped at 600 characters and the rationale at 300.
- **Names that never reached grading** (top-20 shortlist, market-cap floor) and the short side (crypto fell).
- **Real entries.** Outcomes use the day-0 open, not the opening-range entry or our stop.
- **Which earnings rows were scorecard downgrades.** Inferred from text; the audit rows are in production.
- **Sample size.** 20 closed event rows on 9 dates; one event (12-03) carries his label.
