# #720 forensic classes, window 2026-11-22 to 2026-12-20 (26 closed trades, written by inspection from the row fields)

Breakout trades are split by setup version and never pooled. The capture has no `setup_version` column, so the version is
date-mapped by the registry's own rule (`setup_versions.setup_version_for_row`: fill session before 11-30 = `v1.4`, from
11-30 = `v1.5-narrow`; the registry names SN #1996 and ENTG #2037 as the first stamped narrow trades).

| class | L1 era_e (MAGNA53 live) | L3 breakout v1.4 (paper) | L3 breakout v1.5-narrow (paper) | total |
|---|---|---|---|---|
| variance | 1 | 1 | 1 | 3 |
| entry-quality | 0 | 0 | 0 | 0 |
| entry-mechanics | 0 | 1 | 3 | 4 |
| exit-discipline | 1 | 6 | 7 | 14 |
| regime | 1 | 2 | 2 | 5 |
| can't tell | 0 | 0 | 0 | 0 |
| n | 3 | 10 | 13 | 26 |
| sum R (real trades) | +0.52 | -1.47 | -10.15 | |

Every cell is n < 10 except the 13. Nothing here is a verdict; the class is one reading of one row. Regime is on every
row (25 of 26 alerts in Crisis, QLYS in Correcting): the class says WHERE the R went on that row, not why the tape failed.

**Class rules used (last month's, written out so the next run can reuse them):**
- **entry-mechanics** = a defect in the fill or the stop placement visible on the row: here, a stop under 0.30 of the
  stock's ADR that was hit the same session.
- **exit-discipline** = (a) the stop sale filled 0.25R or more through the stop (a gap; kept apart, mechanics not outcome);
  (b) a peak of +2R or more with 2R or more given back; (c) a peak of +1R to +2R that ended as a full loss with a stop as
  the only exit.
- **regime** = a clean fill, a stop sale within 0.15R of -1.0R, a peak under +1R, alert regime Crisis / Correcting.
- **variance** = the rules ran as written and the result is ordinary (a winner kept, or a small result, under 2R given back).
- **entry-quality** = the name itself a weak pick by its own row (his grade or label). Only 1 of 35 breakout trades is
  graded (review.md lens "his breakout grades"), so no row can be classed here this month.

## Every window trade

"Fill vs list level" = the fill against the prior night's list level (`breakout_list.csv`, the runner's own reference: median
+0.64%, max +7.87% on 45 fills), in % and in R. "vs trigger" = against the higher of that level and the row's opening-range
high (`orb_high`), the price the buy rule waits for. A fill under the trigger (EVER, BSP, CTKB) is an order sent in the minute
after the break that filled as price came back. "Sale vs stop" in the why-lines = how far through the stop the sale filled.
Peak / R / hold / stop width from `sell_discipline.csv`; the 10-session high after the exit from review.md.

### L3 breakout v1.4 (paper) — 10 trades, sum -1.47R, 6 full losses

| id | ticker | fill (ET) | fill vs list level; vs trigger | stop width | peak R (session) | exit | hold | regime | R | class | why |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 785 | CBRL | 11-17 09:46 | +0.36% (+0.17R); +0.17R | 0.54 ADR | +5.64 (11) | third at +2.15R 11-18; 10-day trail +1.87R 12-09 | 16 | Crisis | +1.96 | exit-discipline (b) | peaked +5.6R, kept +2.0R: 3.7R given back on the trailed two-thirds; best trade of the window |
| 1428 | ENR | 11-20 09:36 | +0.70% (+0.27R); +0.20R | 0.62 ADR | +0.12 (1) | stop -1.04R 11-23 | 2 | Crisis | -1.04 | regime | clean fill, clean stop, never moved |
| 1427 | EVER | 11-20 09:58 | -0.24% (-0.11R); -0.24R | 0.41 ADR | +0.84 (1) | stop sale -1.50R 11-23 09:34 | 2 | Crisis | -1.50 | exit-discipline (a) | opened $29.03 above the $28.68 stop, fell through it in the first four minutes and sold 0.50R past it (cause not established); 10-session high after +1.58R |
| 1564 | BSP | 11-23 09:39 | -0.38% (-0.09R); -0.21R | 0.63 ADR | +1.61 (1) | stop -1.03R 11-24 | 2 | Crisis | -1.03 | exit-discipline (c) | +1.6R on the buy day, full loss the next morning; no profit rule between |
| 1565 | CTKB | 11-23 09:39 | +1.01% (+0.32R); -0.15R | 0.52 ADR | +0.00 (1) | stop -1.03R 33 min later | 1 | Crisis | -1.03 | regime | clean, never above the fill; 10-session high after +2.21R |
| 1566 | GKOS | 11-23 09:40 | +0.30% (+0.22R); +0.19R | 0.25 ADR | +0.00 (1) | stop -1.24R 56 seconds later | 1 | Crisis | -1.24 | entry-mechanics | stop a quarter of a daily range away, filled 0.19R over the trigger, out in under a minute 0.24R through; 10-session high after +8.30R |
| 1579 | TENB | 11-23 10:13 | +0.64% (+0.13R); +0.13R | 0.70 ADR | +1.64 (5) | stall cut +1.40R 11-30 09:37 | 5 | Crisis | +1.40 | variance | rule ran, kept 86% of the peak; the cut came before the run (10-session high after +5.65R) |
| 1570 | VOR | 11-23 14:45 | +1.10% (+0.34R); +0.17R | 0.50 ADR | +1.12 (2) | stop -1.11R 11-25 | 3 | Crisis | -1.11 | exit-discipline (c) | +1.1R then a full loss; 10-session high after +6.86R |
| 1693 | MRNA | 11-24 09:45 | +3.58% (+0.93R); +0.12R | 0.48 ADR | +6.23 (11) | third at +2.38R 11-30; 10-day trail +1.10R 12-15 | 15 | Crisis | +1.51 | exit-discipline (b) | the biggest move of the window: peaked +6.2R, kept +1.5R, 4.7R given back |
| 1878 | KSS | 11-25 09:46 | +2.92% (+0.84R); +0.05R | 0.61 ADR | +2.95 (3) | third at +2.09R 11-27; rest at breakeven -0.13R 12-03 | 6 | Crisis | +0.60 | exit-discipline (b) | +3.0R, third sold, the rest handed back at the fill |

### L3 breakout v1.5-narrow (paper) — 13 trades, sum -10.15R, 9 full losses (5 the same day)

| id | ticker | fill (ET) | fill vs list level; vs trigger | stop width | peak R (session) | exit | hold | regime | R | class | why |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1996 | SN | 11-30 09:39 | +0.12% (+0.10R); +0.10R | 0.28 ADR | +0.32 (1) | stop -1.18R 80 min later | 1 | Crisis | -1.18 | entry-mechanics | stop 0.28 of a daily range away, out the same morning; 10-session high after +11.04R (3.1 ADR) |
| 2037 | ENTG | 11-30 11:01 | +0.08% (+0.02R); +0.02R | 0.50 ADR | +4.49 (4) | third at +2.00R 12-02; rest at breakeven -0.16R 12-09 | 8 | Crisis | +0.52 | exit-discipline (b) | peaked +4.5R, kept +0.5R: the breakeven stop returned the two-thirds at zero |
| 2355 | QLYS | 12-03 09:37 | +7.87% (+1.85R); +0.13R | 0.57 ADR | +2.67 (4) | session-3 third at -0.01R 12-07; rest at breakeven -0.02R 12-10 | 6 | Correcting | -0.01 | exit-discipline (b) | the session-3 third sold flat the day before the +2.7R peak; the other two-thirds rode it and came back to breakeven (in profit at the 15:45 check, $232.16 vs fill $231.56; the sale filled $231.50), nothing left to sell into the move |
| 3123 | ARQT | 12-09 09:36 | +1.58% (+0.80R); -0.01R | 0.44 ADR | +1.18 (2) | stop -1.02R 12-10 | 2 | Crisis | -1.02 | exit-discipline (c) | +1.2R on day 2, full loss the same day |
| 3122 | RYTM | 12-09 09:42 | +0.75% (+0.72R); +0.22R | 0.23 ADR | +0.00 (1) | stop -1.16R 41 min later | 1 | Crisis | -1.16 | entry-mechanics | the tightest stop of the window (0.23 ADR), filled 0.22R over the trigger, never above the fill |
| 3139 | TTWO | 12-09 10:24 | +1.36% (+0.68R); +0.10R | 0.36 ADR | +0.05 (1) | stop sale -2.22R 12-10 09:31 | 2 | Crisis | -2.22 | exit-discipline (a) | overnight gap: sold 1.22R under the stop at the open; the worst trade of the window |
| 3410 | ECHO | 12-10 09:36 | +0.16% (+0.08R); +0.08R | 0.43 ADR | +0.02 (1) | stop -1.04R 49 min later | 1 | Crisis | -1.04 | regime | clean, never moved |
| 3456 | APP | 12-10 10:26 | +0.04% (+0.01R); +0.01R | 0.49 ADR | +1.09 (3) | stop -1.04R 12-14 | 3 | Crisis | -1.04 | exit-discipline (c) | +1.1R on day 3, full loss the same day |
| 3458 | AMC | 12-10 10:32 | +0.83% (+0.23R); +0.23R | 0.53 ADR | +2.00 (4) | session-3 third at +0.92R 12-15; rest at breakeven 12-16 | 5 | Crisis | +0.31 | variance | rules ran: third in profit, rest out flat; 1.7R given back |
| 3469 | PEPG | 12-10 11:29 | +1.55% (+0.32R); +0.09R | 0.45 ADR | +0.16 (1) | stop -1.10R 3.5 h later | 1 | Crisis | -1.10 | regime | clean, never moved (stop $4.36, 3 cents under the row's `orb_low`) |
| 3488 | APEI | 12-10 15:04 | +0.79% (+0.31R); +0.31R | 0.53 ADR | +2.60 (5) | session-3 third at +1.41R 12-15; rest -0.21R 12-16 | 5 | Crisis | +0.32 | exit-discipline (b) | +2.6R on its last day, closed under the fill the same afternoon; 2.3R given back |
| 3836 | SHOP | 12-14 10:50 | +1.44% (+0.45R); +0.31R | 0.56 ADR | +1.30 (2) | stop sale -1.42R 12-17 09:34 | 4 | Crisis | -1.42 | exit-discipline (a) | opened $163.90 above the $160.19 stop, fell through after the open and sold 0.42R past it (cause not established), after a +1.3R peak |
| 4005 | SGMT | 12-15 09:36 | +1.22% (+0.76R); +0.00R | 0.28 ADR | +0.41 (1) | stop -1.12R 56 min later | 1 | Crisis | -1.12 | entry-mechanics | stop 0.28 of a daily range away, out within the hour |

### L1 MAGNA53 live, era_e — 3 trades, sum +0.52R (1 to 8 shares each)

| id | ticker | fill (ET) | fill vs trigger | stop width | peak R (session) | exit | hold | regime | R | class | why |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1467 | KYMR | 11-23 09:31 | +0.00% | 1.23 ADR | +4.10 (8) | depth sale (10-day trail) +2.55R 12-08 | 11 | Crisis | +2.55 | variance | winner kept: 62% of the peak, 1.6R given back; replay fidelity pass |
| 2057 | CBRS | 12-01 09:33 | -0.01% | 0.96 ADR | +1.15 (3) | stop -1.00R 12-04 | 4 | Crisis | -1.00 | exit-discipline (c) | +1.2R on day 3, full loss on day 4; 10-session high after +2.33R |
| 2979 | NAVN | 12-09 09:31 | +0.42% | 1.56 ADR | +0.46 (1) | stop -1.03R 12-17 | 7 | Crisis | -1.03 | regime | clean fill, clean stop after 7 sessions, never past +0.5R |

## Read across the rows (no verdict; one month, one regime)

- **No trade kept +4R.** The runner's "big winners 2" are VICR and KOD (closed in October) and its third bad loser CRWV closed
  11-12; none is a window trade. In the window: 0 trades kept +4R or more; 2 lost more than 1.5R (TTWO -2.22R, EVER -1.50R),
  only TTWO gapped under its stop at the open; EVER fell through its stop in the first four minutes.
- **The tail was reached and handed back (6 breakout trades, both versions).** CBRL, MRNA, KSS (v1.4) and ENTG, QLYS, APEI
  (v1.5-narrow) each peaked at +2.6R to +6.2R and kept -0.01R to +1.96R (sum kept +4.90R). Three peaked above +4R (MRNA
  +6.2R, CBRL +5.6R, ENTG +4.5R). This is a WATCH line by the plan's rule (a pattern on 3 or more tail trades, tickers named),
  not a finding: a breakeven stop and a 10-day trail give back exactly this in a failing tape.
- **Stops under 0.30 ADR (4 trades: GKOS v1.4; SN, RYTM, SGMT v1.5-narrow):** all four out the same session at -1.12R to
  -1.24R, GKOS in 56 seconds. GKOS and SN printed +8.3R and +11.0R within 10 sessions after — in price that is 2.1 and 3.1
  daily ranges; the R is large because the stop was tiny. Classed entry-mechanics, kept apart from the regime losses.
- **Stop sales through the stop (3: EVER, TTWO, SHOP):** costing 0.50R, 1.22R and 0.42R beyond the planned loss. Only
  TTWO is an opening gap (opened $236.74 under its $237.49 stop); EVER and SHOP opened above their stops and fell through in
  the first minutes, cause not established. EVER's exit came at 09:34 on 11-23 (the after-hours refusal sale of 11-20 was
  cancelled; fix `d6796470`).
- **Peaked +1R to +2R, then a full loss (5: BSP, VOR v1.4; ARQT, APP v1.5-narrow; CBRS L1):** the fields cannot separate
  "no profit rule under +2R" from "breakouts fail in this tape"; classed exit-discipline for comparability with 11-21.
- **Bought well above the list level (7 of 23: MRNA, KSS v1.4; QLYS, ARQT, RYTM, TTWO, SGMT v1.5-narrow):** fills 0.68R to
  1.85R over the list level (QLYS +7.87%, the widest of all 45 breakout fills) — gap-up opens bought over the opening-range
  high, as the rule says, and within 0.22R of that trigger. Three of the seven are tail trades (MRNA, KSS, QLYS), so no
  class rests on it.
- **Regime-classed (5):** ENR, CTKB, ECHO, PEPG (breakout) and NAVN (L1) — clean fills, clean stops, no move.
- **L1 (3 trades, 1 to 8 shares):** too few to read; KYMR is the only trade of the window above +2R realized.
- **Still open, next review:** breakout AXGN (11-23), ETON (12-15), FFIV, FIGS (12-16), NET (12-17); MAGNA53 XENE (12-16).
