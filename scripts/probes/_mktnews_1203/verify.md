# Verify — an_report.md (market-moving events as catalysts), 2026-12-03 PT

**Verdict: REVISE** — both answers and the recommendation hold; the event population shrinks 59→54, option (a)'s clean adds shrink 3→1, and two claims are overstated. Offline, $0, no code changed.

## Confirmed

| Check | Result |
|---|---|
| Q1 NTSK bug | Holds. `score_axis_1_revenue` with NaN acceleration falls through to 1 (all `>=`/`<` comparisons False); NaN growth gives 0. Stored a1 = 2 (`_ntsk_1203/rubric.out`), so the bug did not fire. Weighted sum 2·2+4+2+3+2·3+1 = 20 of 39; revenue 2→3 alone would have reached the 22 floor, so the RULE cost NTSK, not the bug. |
| Score-scale conversion | Correct. `rule_eras.SCORE_SCALE_0_100_FROM = 2026-11-28`; v2 = 1.25·x+15 bar 65 (from 08-22, before the window), v3 = 1.25·x bar 50. Alerts: every 11-23 alert at 65+, 12-01..12-03 alerts at 50+. |
| Grade / floor arithmetic | `ep_rubric` strong +15, game changer +25, floor 60 at gap ≥10 (branch 4 only); `_grade_floor_filters` drops routine under 12% gap; GC promotion rule at `catalyst_tier_shadow.py:287-289` as stated. Regime multiplier: 820 of 823 stored internals are whole numbers, consistent with ×1.0 throughout (×1.2 would leave fractions) — the report's assumption holds; no number moves. |
| Outcomes | Recomputed from c_daily (open, max high, day-0 close): SECZ 09-18 +16.5/+82.5, SECZ 09-21 +45.8, FCEL 09-17 +29.0, MSTR 09-18 +25.3, LITE 11-23 −3.4/+5.6, FSLR 11-04 −5.6/+4.3, TSM 11-23 −5.7/+0.4, HYMC 11-27 +17.9 — all exact. No duplicate bars. |
| Alert tallies | 14 event alerts before 12-03, none reached +20% (7 closed, 7 open); 6 event runners all un-alerted; 82 routine→strong lifts, 49 non-event. All match. |
| Labelled-EP join | Correct: CHPT 09-03, PENG 10-07, ONT 11-05 are the only labelled EPs in the window; none is an event member. |
| 12-03 members | NET, FTNT, IONQ, RGTI, FFIV, CRWD name the NSA/post-quantum push as the driver in their news text. Text-silent set (NTSK, SAIL, OKTA, QLYS, QBTS) correct. 12-03 score cells recomputed from a_shadow.out (shown→internal, +15 / +25, floor 60 at gap ≥10): all match. Sector flag 21 of 28 = the stored sector_n/board_n at the last read; every Technology row on 12-03 had it on. |

## Corrections

| # | Report says | Correct to | Why |
|---|---|---|---|
| 1 | NTSK revenue 2 = "+29% last quarter to +27%" | "a slowdown of unknown size" | Score 2 at 27% needs a finite negative acceleration (or 15-25% growth with unknown acceleration); no stored row or operator note gives a prior-quarter figure. Conclusion unchanged. |
| 2 | 59 event rows | **54** (52 excl 12-03 → **48**) | Spot-check of 33 members + 5 silent names. OUT: RXO 10-05 (freight momentum, news dated 10-02; jobs report only "a possible backdrop"), INFY 10-01 (own collaboration + IT rebound), TTD 11-09 (pre-earnings positioning), TSM 11-23 (rebound from a policy-driven SELL-off + an unconfirmed rival report), QNT 12-03 (its own research milestone is the driver; NSA only as background in the rationale). KEEP with flag: LITE 11-23 (named policy event, but an all-stock merger target tracking MRVL). SECZ S05 and E02 are one SEC exemption on two days. |
| 2a | Grader routine→lifted 33 · stayed routine 20 · grader strong 6 | **31 · 17 · 6** | RXO and QNT were lifts; INFY, TTD, TSM stayed routine. |
| 2b | 42 non-alerted: 22 strong-short · 4 to the bar · 13 never scored · 2 short · 1 other | **37: 20 · 3 · 11 · 2 · 1** | RXO, QNT were strong-short; TSM was a to-the-bar; INFY, TTD never scored. |
| 2c | 12-03: grader marked all 7 members routine, lift took 6 | **6 members, lift took 5; CRWD missed** | QNT out. CRWD/RGTI/FFIV/NET/FTNT/IONQ unchanged. |
| 3 | Option (a) adds 3 that cross the bar: FSLR, LITE, TSM | **2: FSLR, LITE — and LITE is a defect, not a catch** | TSM out (item 2). LITE is a merger target whose price is pinned to MRVL; (a) would also promote it to game changer (60). The one clean add, FSLR, closed day 0 −5.6%. |
| 4 | "Policy/regulatory events are the only type with any tail" | "The only +50% runner is one name (SECZ) on one event" | Commodity (SSMR +22.7%) and tech-announcement (FCEL 12-01 +25.6%) also hit +20%. Policy's 4 hits are 3 names, SECZ twice; distinct policy events excl 12-03 = 11, not 13 (TSM out, SECZ deduped). |

**Caveat, not a correction:** 10 commodity rows (E06 gold, E07 silver/gold miners, E11 bitcoin, S12 silver) are price rebounds — the same "generic momentum" class the report excluded elsewhere. All are Nov-Dec, so the closed-window table does not move; the replay's control set should include them.

Effect on event-vs-control (Aug-Oct, windows closed): dropping RXO and INFY gives event names **4 of 18** reaching +20% in 20 sessions (3 distinct names) vs 36 of 124 other routine. Still "not shown" — direction unchanged.

## Does the recommendation hold?

- Yes, as worded: "test (a) with a grader replay, his decision." It rests on his one labelled day (12-03), which the report states; the outcome data is null-to-negative, which it also states.
- What (a) buys on 12-03: CRWD on the bar exactly (its rationale cites the stale Zscaler deal; the news names the NSA) and RGTI via a forward-looking read re-derived from 600 characters — both fragile.
- The replay's control set should include the commodity price-rebound days and LITE-type merger targets, so (a) is shown not to lift them.

## Minor

- TSM 11-23 bar open $385.49 vs the news' ~$340 premarket quote — price text and bar disagree; outcome uses the bar.
- USAR/EROC 12-02 and SSMR 11-27 texts describe the move on an earlier day (12-01, 11-24); day-0 here is a second-day gap.
