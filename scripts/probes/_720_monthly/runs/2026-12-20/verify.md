# Verification of the #720 run 2026-12-20 (page.md, forensic.md, agenda.md)

**Verdict: PASS WITH CORRECTIONS.** The trade population is right, and 42 of the 47 page numbers recount exactly from the CSVs. All 26 forensic classes come out the same when the written rules are applied mechanically. No line decides a stop level. Before it goes to him, three claims need fixing:
- EVER (and SHOP in forensic.md) did not open under the stop.
- The "4% vs 4% reached 4x" tie is produced by a walk that stops counting at +2R.
- The header "it does not hold up" is stronger than three trades support.

Recount scripts (independent of `analysis/agenda_calc.py`):
`/private/tmp/claude-501/-Users-alvinfung-apollo-the-wise/d30e3944-e07e-4b44-97de-010acba78d0b/scratchpad/verify720/p1.py` … `p5.py`.

## Population

| Check | Result |
|---|---|
| Window 2026-11-22..12-20 by ET close date | SUPPORTED: 26 closed trades. 3 MAGNA53 live, 23 breakout paper. |
| The runner's excluded list (MTW, ABCL, OUST, AMLX, ZYME) | SUPPORTED: all of them closed 11-02 to 11-13, so none is in the window or in the 35. |
| Lanes and setup versions kept apart | SUPPORTED: the versions are 10 v1.4 and 13 v1.5-narrow. `setup_versions.py` says v1.4 starts on the first paper session (11-17) and v1.5-narrow on 11-30. An unstamped row maps by date (`setup_version_for_row`), so no window trade is pooled across versions. |
| Other lanes / legacy paper | SUPPORTED: `trades.csv` holds only magna53 live and breakout_v1 paper, and `legacy_paper_count` = 0. `pre_window_closes` = 2 counts closes since 08-16, not closes in this window, and it cannot be placed from the capture. |
| Regime tag on every row | SUPPORTED: 25 Crisis, 1 Correcting (QLYS), on all 26 rows. |
| Cumulative populations labelled | PARTLY: "35 closed paper trades" (since 11-17) and "26 real-money fills" (since 08-18, three exit eras) sit next to window numbers with no label. See corrections 5 and 7. |

## Every number on page.md

| Line | Page says | Recount | Result |
|---|---|---|---|
| 5 | 26 trades closed 11-22 to 12-20 | 26 | MATCH |
| 5 | 25 bought in Crisis, 1 Correcting | 25 / 1 | MATCH |
| 5 | market moved to Correcting this week | Not in the capture. The latest stamp is NET 12-17, Crisis. | NOT VERIFIABLE from the capture |
| 9 | MAGNA53 3 closed | 3 | MATCH |
| 9 | +0.5 risks | +0.52 | MATCH |
| 9 | -$21; the winner was a 1-share position | -$20.63; KYMR 1 share | MATCH |
| 9 | KYMR kept 2.6x after reaching 4.1x | +2.55 / +4.10 | MATCH |
| 9 | CBRS, NAVN full losses | -1.00, -1.03 | MATCH |
| 10 | older rules 10 closed | 10 | MATCH |
| 10 | -1.5 risks, -$189 | -1.47, -$189.31 | MATCH |
| 10 | 6 full losses | 6 | MATCH |
| 10 | CBRL, MRNA, TENB the only trades that kept 1x or more | same three | MATCH |
| 11 | today's rules 13 closed | 13 | MATCH |
| 11 | -10.2 risks, -$1,614 | -10.15, -$1,614.06 | MATCH |
| 11 | 9 full losses, 5 the same day | 9; 5 (SN, RYTM, ECHO, PEPG, SGMT) | MATCH |
| 11 | best trade kept half a risk | ENTG +0.52 | MATCH |
| 14 | big winners: none | 0 window trades kept +4R | MATCH |
| 14 | the runner's "2" are VICR and KOD | review.md tail table | MATCH |
| 15 | MRNA 6.2x kept 1.5x | 6.23 / 1.51 | MATCH |
| 15 | CBRL 5.6x kept 2.0x | 5.64 / 1.96 | MATCH |
| 15 | ENTG 4.5x kept 0.5x | 4.49 / 0.52 | MATCH |
| 15 | six reached 2x or more, kept 4.9 | 6 (CBRL, MRNA, KSS, ENTG, QLYS, APEI; AMC peaked 1.999), +4.90 | MATCH |
| 16 | TTWO -2.2 | -2.22 | MATCH |
| 16 | EVER -1.5, "worse than 1.5 risks" | EVER is exactly -1.50, not worse | WRONG (wording): say "1.5 risks or worse" |
| 17 | four stops under a third of a daily range | GKOS 0.25, SN 0.28, RYTM 0.23, SGMT 0.28 | MATCH |
| 17 | all four out the same day | yes | MATCH |
| 17 | GKOS in under a minute | 56 s | MATCH |
| 20 | 5 paper slots | `consolidation_breakout.md:479` (a_live "5 slots") | MATCH |
| 21 | 23 of the 26 bought trades on the older rules | 23 of 26 mature seated | MATCH |
| 21 | 3 bought vs 415 left out on today's rules | 3 / 415 | MATCH |
| 21 | 4% left out, 4% bought reached 4x (33 of 870, 1 of 26) | The walk stops at the first +2R day, so the best move is capped. Uncapped, break day counted: **127 of 870 (15%) left out vs 5 of 26 (19%) bought**. Runner's walk: 143 (16%) vs 6 (23%). | WRONG |
| 24 | half the signed distance on all 26 real-money fills | median 0.52 (0.48 to 0.65); orb_low above the signed stop on 26 of 26 | MATCH |
| 24 | 8 of 26 first-day lows under it while the signed stop held | 8 (AMLX, MRNA, OKTA, SOLS, HUM, IRON, CRWV, XENE) | MATCH |
| 24 | 4 of those ended winners | AMLX, MRNA, OKTA, IRON. XENE is still open, so it is 4 of 7 closed. | MATCH |
| 24 | watchdog rule set 11-20 | `safeguards.md:498-500` | MATCH |
| 25 | median half a daily range | 0.52 (35 trades since 11-17; the window's 23 = 0.50) | MATCH (unlabelled population) |
| 25 | 26 of 35 full losses, 13 same day | 26 / 13 | MATCH (since 11-17, not the window: window = 15 of 23, 7 same day) |
| 25 | 17 of 22 older, 9 of 13 today's | 17/22, 9/13 | MATCH (same label issue) |
| 25 | 870 left-out breakouts | 870 mature of 1,303 | MATCH |
| 25 | about half out the same day under a third of a range (45% / 55%) | 30/67 = 44.8%, 48/88 = 54.5%. The bin is under 0.30, not 0.33. | MATCH (nit) |
| 25 | under 1 in 10 for the widest (10% / 6%) | 18/177 = 10.2% on the older rules, so not under 1 in 10 | WRONG (wording): "about 1 in 10 or fewer" |
| 25 | 26 to 41% reach 2x at every width | 26.1% to 40.7% | MATCH |
| 25 | replay 28% vs 24% winners; 3.1% vs 3.6% reaching 5x | `cb_his_exit_2026-10-18.md` table 2.3: 27.9% / 23.5%, 3.1% / 3.6% | MATCH |
| 28 | -0.43 vs -0.04 a trade, 14 to 16 trades, 17 days | No local file. The only local variant output is `scripts/probes/_verify_1130/bvr_scores.out`, the 11-30 read. Consistent with agenda.md (b). | NOT VERIFIABLE locally |
| 29 | 741 of 1,607 (46%) | 866 + 741 over 15 sessions 11-30..12-18; 46.1% | MATCH |
| 30 | next review the last weekend of January | `data_gated_reviews.yaml:174` "Runs the last weekend of each month" | MATCH |

Tally: 47 numbers — 42 MATCH (some with a label or wording nit), 3 WRONG (lines 16, 21, 25), 2 NOT VERIFIABLE (lines 5, 28).

## Claims

| Claim | Result | Evidence |
|---|---|---|
| Line 16: "both overnight gaps that opened under the stop" | **UNSUPPORTED for EVER** | Capture daily bar for 11-23: EVER opened $29.03 against a $28.68 stop and sold at $28.37 at 09:34. TTWO opened 12-10 at $236.74 against $237.49, so it is a real gap. The cause of EVER's 0.50-risk overrun is not established; the after-hours refusal of 11-20 left no resting stop until the 09:35 retry, which could explain it. |
| forensic.md: "Stop sales through the stop (3: EVER, TTWO, SHOP): all three are opening gaps"; SHOP "gap at the open"; EVER "gapped under the stop at the 11-23 open" | **UNSUPPORTED for EVER and SHOP** | SHOP opened 12-17 at $163.90 against a $160.19 stop and sold at $158.02 at 09:34. Class (a) still holds for all three, on its own rule (0.25 risk or more through the stop). |
| Line 19: "it does not hold up" | **UNSUPPORTED as worded** | On the older rules (23 bought) the left-out names did better: 34% vs 22% reached 2x, median 1.06 vs 0.54. On today's rules 3 bought trades meet the plan's floor, but agenda.md itself calls that "not a reading to lean on either way". The WATCH verdict stands; the header overstates it. |
| Line 21: "the share reaching 4x is the same either way" | **UNSUPPORTED** | That is the capped-walk artifact (see line 21 above). Uncapped, the bought trades reached 4x a little more often: 19% vs 15% pooled, 17% vs 16% on the older rules, 1 of 3 vs 13% on today's. The runner's `missed_proxy_walk` (`run_review.py:1019-1025`) stops the best move at the first +2R day too, where the plan defines MFE_10 as the max over 10 sessions. The medians are unaffected this month (all under 2). |
| Line 24 (item 1) evidence | **SUPPORTED, but one-sided** | The 8-of-26 and 4-winners figures are correct. The runner's own `stop_orb_low` lens in review.out goes the other way: era D won +4.73 (n 8), era E won +1.43 (n 9), both WATCH. A full stop at the opening-range low read better in that replay. The page cites only the evidence against it. |
| Line 25 (item 2) | SUPPORTED | Width bins, the replay doc and the version split all check. |
| Line 29: "their price data was not captured" | **UNSUPPORTED as worded** | 238 of 409 original-only name-days were read on captured daily bars. What is missing is their buy and stop prices (`original_would_buy` is filtered out) and the bars for 171 (42%). |
| Forensic classes (26) | SUPPORTED | The written rules, applied in code (`p5.py`), reproduce every class: entry-mechanics 4, exit-discipline 14 (gap 3, gave back 2x or more 6, peak 1-2x then full loss 5), regime 5, variance 3. |
| Forensic QLYS: "nothing left to sell into the move" | UNSUPPORTED (wording) | Two-thirds were held through the +2.67 peak and came back to breakeven. What was gone was the third, already sold flat on session 3. |
| Forensic per-row fill vs list level / trigger, sale vs stop | SUPPORTED | Spot-checked against `breakout_list.csv` and the exits JSON: GKOS +0.19R and 0.24R through, TTWO 1.22R through, EVER 0.50R through, QLYS +7.87% over the list level. |
| No recommendation decides a stop level for him | SUPPORTED | Both stop items are framed "decisions that are yours" with a one-line recommendation; nothing is changed or pre-decided. |
| Plain words | MOSTLY | "Risk" is defined on line 5. "Runner" (lines 14, 19) reads as the trailing part of a position on a trading page; say "the review script". "Signed stop" is his term. |
| agenda.md file path | WRONG (nit) | `broker/trade_stream.py:912/:1025` is `agents/market_intelligence/broker/trade_stream.py` (both sites confirmed to place at `orb_low`). |
| forensic.md entry-mechanics rule ("a defect in … stop placement") vs agenda (d) ("the width is the rule, not a defect") | Inconsistent (nit) | The class name is fine; the definition contradicts agenda (d). |

## Corrections

1. **page.md line 16:** replace "both overnight gaps that opened under the stop" with "TTWO opened under its stop; EVER fell through its stop in the first four minutes and sold half a risk past it".
2. **forensic.md (stop-sales bullet and the EVER and SHOP why-cells):** only TTWO is an opening gap. EVER (open $29.03, stop $28.68) and SHOP (open $163.90, stop $160.19) fell through after the open, cause not established. The class stays exit-discipline (a).
3. **page.md line 21 and agenda.md lens tail bullet:** replace "4% left out, 4% bought" with uncapped figures. Left out 127 of 870 (15%), bought 5 of 26 (19%); older rules 16% vs 17%; today's rules 13% vs 1 of 3. Fix the "MFE >= 4R" count in `agenda_calc.py` to use the max before the stop, not the high on the first +2R day.
4. **page.md line 19 header:** replace "it does not hold up" with "it holds only on the retired rules; on today's rules 3 bought trades is too few to read". The verdict stays WATCH, no proposal.
5. **page.md line 25:** label "26 of 35 … (17 of 22 / 9 of 13)" as "since paper started 11-17". The window alone is 15 of 23 full losses, 7 the same day.
6. **page.md line 25:** replace "under 1 in 10 for the widest" with "about 1 in 10 or fewer for the widest". Optionally, "under a third" becomes "under 0.3".
7. **page.md line 24:** add one clause: the review script's replay of a full opening-range-low stop read better in eras D and E, on under 10 trades each, so it stays on watch. Label the 26 fills as "since 08-18". The recommendation stays his call.
8. **page.md line 16:** replace "worse than 1.5 risks" with "1.5 risks or worse" (EVER is exactly -1.50).
9. **page.md line 29:** replace "their price data was not captured" with "their buy and stop prices were not captured, and 4 in 10 have no daily bars".
10. **page.md lines 5 and 28:** name the source ("from the weekly review", "regime gauge 12-18"). Neither is in this run's capture.
11. **page.md lines 14 and 19:** replace "the runner" with "the review script".
12. **forensic.md QLYS why:** "the session-3 third sold flat the day before the +2.7 peak; the other two-thirds rode it and came back to breakeven".
13. **agenda.md (a):** the path is `agents/market_intelligence/broker/trade_stream.py`.
14. **Runner, for January (no edit here):** `run_review.py` `missed_proxy_walk` caps the best move at the first +2R session, against the plan's MFE_10 definition. This is pre-existing and does not change this month's test.
