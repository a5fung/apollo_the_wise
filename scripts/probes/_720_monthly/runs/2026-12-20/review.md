# #720 monthly trade review — 2026-12-20

**1 lens(es) worth a CHANGE_PROCESS proposal; big winners 2, bad losers 3; action: see below.**

Window: trades closed 2026-11-22 to 2026-12-20 (ET). Eras are cumulative from each era's start; nothing is pooled across eras or lanes.

## Population

| Lane | Era | closed in window | carried from era start | still open | excluded | no R frame | re-entries |
|---|---|---|---|---|---|---|---|
| L1 | era_c | 0 | 7 | 0 | — | — | — |
| L1 | era_d | 0 | 8 | 0 | — | — | — |
| L1 | era_e | 3 | 7 | 1 | — | — | — |
| L3 | bp1 | 23 | 17 | 5 | MTW, ABCL, OUST, AMLX, ZYME | — | — |

Trades filled before the first window start and closed inside a window (era-B stop; not in the capture): live/magna53 2.

Legacy `mi_paper_trades` rows closed in the window: 0.0 (expected 0).

Recorder coverage (L1): era_c: 7 fills, 7 with recorder rows, 7 settled control pairs; era_d: 8 fills, 8 with recorder rows, 8 settled control pairs; era_e: 11 fills, 11 with recorder rows, 10 settled control pairs.
Recorder heartbeat: the 18:04 ET job wrote its nightly row on 19 of 19 sessions since 2026-11-22 (last 2026-12-18); error rows 0.

Replay fidelity (§5: within max(0.25R, 10% of the real R); the replay's partial re-weighted to the shares the live sizer sold): 23 of 25 fills pass — 21 on the stored replay, 2 only after re-weighting (their arms are compared with the replay) — 20 under the old 0.25R bar; failures by class: exit_session_differs 2.

## Lenses

| Lens | Lane / era | n | reading | verdict |
|---|---|---|---|---|
| buy_point: entry_first_hour_bar | L1 / era_e | 7 | era_e lost on n 7; context: era_c lost (n 6); era_d lost (n 8); pre-11-04 3 / post 4 | NOTHING |
| buy_point: book_first_hour_low_of_day | L1 / era_e | 7 | era_e lost on n 7; context: era_c lost (n 6); era_d lost (n 8); pre-11-04 3 / post 4 | NOTHING |
| stop: stop_orb_low | L1 / era_e | 9 | era_e WON on n 9 (< 10); context: era_c lost (n 6); era_d won (n 8); pre-11-04 3 / post 6 | WATCH |
| stop: stop_adr_050 | L1 / era_e | 7 | era_e WON on n 7 (< 10); context: era_c lost (n 6); era_d won (n 6); pre-11-04 2 / post 5 | WATCH |
| stop: stop_adr_075 | L1 / era_e | 8 | era_e WON on n 8 (< 10); context: era_c lost (n 6); era_d won (n 6); pre-11-04 2 / post 6 | WATCH |
| stop: stop_orb_3r | L1 / era_e | 8 | era_e lost on n 8; context: era_c lost (n 6); era_d lost (n 8); pre-11-04 3 / post 5 | NOTHING |
| stop: stop_low_of_day | L1 / era_e | 9 | era_e WON on n 9 (< 10); context: era_c lost (n 6); era_d won (n 8); pre-11-04 3 / post 6 | WATCH |
| partials: harvest_no_breakeven | L1 / era_e | 9 | era_e WON on n 9 (< 10); context: era_c lost (n 6); era_d lost (n 8); pre-11-04 3 / post 6 | WATCH |
| partials: harvest_trail_only | L1 / era_e | 9 | era_e lost on n 9; context: era_c lost (n 6); era_d won (n 8); pre-11-04 3 / post 6 | NOTHING |
| partials: harvest_t3 | L1 / era_e | 9 | era_e WON on n 9 (< 10); context: era_c lost (n 6); era_d lost (n 8); pre-11-04 3 / post 6 | WATCH |
| partials: harvest_legacy_2r | L1 / era_e | 9 | era_e WON on n 9 (< 10); context: era_c lost (n 6); era_d lost (n 8); pre-11-04 3 / post 6 | WATCH |
| exits: trail_pivot_swing | L1 / era_e | 8 | era_e lost on n 8; context: era_c lost (n 6); era_d lost (n 8); pre-11-04 3 / post 5 | NOTHING |
| exits: trail_character_ma | L1 / era_e | 3 | era_e lost on n 3; context: era_d lost (n 5); pre-11-04 0 / post 3 | NOTHING |
| selection: his EP labels | L1 | 2 | MRNA traded, PENG traded | NOTHING |
| selection: his breakout grades (chart sheets) | L3 / bp1 | 1 | graded 1 of 35 (no 1, ungraded 34) | CAN'T TELL |
| buy point: fill vs trigger | L1 / era_c | 7 | median +0.47% max +2.13% over +1%: 2 (R_cap sum -0.23 vs +2.64); fill vs trigger unknown on 0; real risk ÷ trigger risk median +1.047 max +1.432; fill minutes 09:31 1, 09:32 2, 09:33 1, 09:34 1, 09:36 1, 09:49 1 | context (CAN'T TELL) |
| buy point: fill vs trigger | L1 / era_d | 8 | median +0.29% max +4.35% over +1%: 1 (R_cap sum -0.87 vs +2.65); fill vs trigger unknown on 0; real risk ÷ trigger risk median +1.038 max +1.430; fill minutes 09:31 5, 09:33 1, 09:35 2 | context (CAN'T TELL) |
| buy point: fill vs trigger | L1 / era_e | 10 | median +0.15% max +0.51% over +1%: 0 (R_cap sum +0.00 vs -2.33); fill vs trigger unknown on 0; real risk ÷ trigger risk median +1.029 max +1.149; fill minutes 09:31 9, 09:33 1 | CAN'T TELL |
| stop: stopped out, then ran | L1 / era_c | 7 | 2 of 7 stop-outs printed +2R within 5 sessions (0 not judgeable); stop width median +6.92% / +1.58 ADR | descriptive |
| partials: fired / kept | L1 / era_c | 7 | partial fired 3; median capture +0.30; median giveback +1.30R; runner shape — partial then breakeven 1 (era C's), armed then breakeven 0 (eras D/E's, the row's own arm; n/a on 6 with no price-armed breakeven); ≤2-share positions 1; no record 0 | descriptive |
| exits: how trades ended | L1 / era_c | 7 | stop_hit 7; depth sales 0; median hold 8.0 days; median peak +1.31R vs kept +0.40R; disappoints (live R_cap sum +2.41 on 7): no | descriptive |
| stop: stopped out, then ran | L1 / era_d | 8 | 2 of 8 stop-outs printed +2R within 5 sessions (0 not judgeable); stop width median +7.80% / +1.71 ADR | descriptive |
| partials: fired / kept | L1 / era_d | 8 | partial fired 1; median capture -0.99; median giveback +1.42R; runner shape — partial then breakeven 0 (era C's), armed then breakeven 0 (eras D/E's, the row's own arm; n/a on 0 with no price-armed breakeven); ≤2-share positions 3; no record 0 | descriptive |
| exits: how trades ended | L1 / era_d | 8 | stop_hit 8; depth sales 0; median hold 5.0 days; median peak +0.64R vs kept -0.91R; disappoints (live R_cap sum +1.77 on 8): no | descriptive |
| stop: stopped out, then ran | L1 / era_e | 7 | 0 of 7 stop-outs printed +2R within 5 sessions (3 not judgeable); stop width median +7.60% / +1.20 ADR; pre-11-04 4 / post 6 | descriptive |
| partials: fired / kept | L1 / era_e | 10 | partial fired 0; median capture -1.00; median giveback +1.76R; runner shape — partial then breakeven 0 (era C's), armed then breakeven 0 (eras D/E's, the row's own arm; n/a on 0 with no price-armed breakeven); ≤2-share positions 3; no record 0; pre-11-04 4 / post 6 | descriptive |
| exits: how trades ended | L1 / era_e | 10 | stop_hit 8, sma_trail_stop 2; depth sales 2 (next-open sale vs signal close median +0.12R on 2); median hold 3.5 days; median peak +1.23R vs kept -0.99R; disappoints (live R_cap sum -2.33 on 10): yes; pre-11-04 4 / post 6 | descriptive |
| stop: stopped out, then ran | L3 / bp1 | 27 | 7 of 27 stop-outs printed +2R within 5 sessions (8 not judgeable); stop width median +3.09% / +0.52 ADR | descriptive |
| partials: fired / kept | L3 / bp1 | 35 | partial fired 8; median capture -1.44; median giveback +1.53R; runner shape — partial then breakeven 3 (era C's), armed then breakeven 0 (eras D/E's, the row's own arm; n/a on 35 with no price-armed breakeven); ≤2-share positions 0; no record 0 | descriptive |
| exits: how trades ended | L3 / bp1 | 35 | stop_hit 32, sma_trail_stop 2, breakout_stall_cut 1; depth sales 0; median hold 2.0 days; median peak +0.41R vs kept -1.03R; disappoints (live R_cap sum n/a on 0): n/a (no recorder) | descriptive |
| stop: the stop-too-wide filter | magna53 skips vs admitted (both modes, since 05-05) | 13 | rejected 13 hit +0.38 median MFE +9.51% vs admitted 37 hit +0.70 median +14.59%; KEEP (two-sided p 0.054); unscored 0 / 1; admitted modes live 26, paper 12; admitted admission eras adm_2026-08-26_rt_universe_authoritative 2, adm_2026-08-28_rubric_v4_rt_gap_authority 1, adm_2026-08-31_extension_cap_50_slot_rank_rs 10, adm_2026-11-04_open_below_floor 5, adm_pre_2026-08-20 20 | NOTHING |
| buy point: fill vs list level / fill-stop decision / thirds | L3 / bp1 | 45 | fill vs level median +0.64% max +7.87% on 45; fill-stop decisions kept 44, unchecked 1; thirds +2R 9, none 33, session_3 3 | descriptive |
| breakout: missed by slots vs seated | L3 / bp1 | 870 | +2R-before-stop share missed +0.32 vs seated +0.31; median MFE missed +0.60R vs seated +0.27R | PROPOSE |

## The tail (the real trades; never gated by fidelity)

**≥ +4R winners: 2**

| Ticker | Lane | Era | alert | fill min | shares | fill vs trigger | stop % / ADR | peak R (session) | R | capture | exit legs | hold | regime | admission era | label | best / worst arm | fidelity | 10-session high after exit (R) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| VICR | L1 | era_d | 2026-09-17 | 09:31 | 1.0 | -0.22% | +4.90 / +0.77 | +11.52 (11.0) | +7.30 | +0.63 | stop_hit@+7.30R 2026-10-07 | 15.0 | Crisis | adm_2026-08-31_extension_cap_50_slot_rank_rs | — | stop_orb_low +12.97 / trail_character_ma +2.54 | pass (reweighted) | +6.34 |
| KOD | L1 | era_d | 2026-09-28 | 09:31 | 5.0 | +0.40% | +8.03 / +1.46 | +8.06 (4.0) | +5.87 | +0.73 | partial_profit@+4.34R 2026-09-28; stop_hit@+6.26R 2026-10-13 | 12.0 | Correcting | adm_2026-08-31_extension_cap_50_slot_rank_rs | — | stop_adr_050 +16.24 / entry_first_hour_bar +0.13 | pass (stored) | +6.51 |

**≤ -1.5R losers: 3**

| Ticker | Lane | Era | alert | fill min | shares | fill vs trigger | stop % / ADR | peak R (session) | R | capture | exit legs | hold | regime | admission era | label | best / worst arm | fidelity | 10-session high after exit (R) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| CRWV | L1 | era_e | 2026-11-11 | 09:31 | 14.0 | +0.25% | +6.22 / +0.67 | +1.43 (1.0) | -1.60 | -1.12 | stop_hit@-1.60R 2026-11-12 | 2.0 | Correcting | adm_2026-11-04_open_below_floor | — | harvest_t3 -0.79 / harvest_trail_only -1.71 | pass (stored) | -0.17 |
| EVER | L3 | bp1 | 2026-11-20 | 09:58 | 543.0 | n/a% | +2.12 / +0.41 | +0.84 (1.0) | -1.50 | -1.79 | stop_hit@-1.50R 2026-11-23 | 2.0 | Crisis | n/a | — | n/a / n/a | n/a | +1.58 |
| TTWO | L3 | bp1 | 2026-12-09 | 10:24 | 34.0 | n/a% | +1.98 / +0.36 | +0.05 (1.0) | -2.22 | -44.33 | stop_hit@-2.22R 2026-12-10 | 2.0 | Crisis | n/a | — | n/a / n/a | n/a | n/a |

## Breakout: names that broke out but never got a paper slot

Missed records 1303 (mature 870; 0 dropped by the width rule, 0 unreadable JSON), seated trades the same days 40 (mature 26; all seated breakout trades 45); +2R-before-stop share missed +0.32 vs seated +0.31; median MFE (R) missed +0.60 vs seated +0.27. Verdict: PROPOSE.
Absence check: missed 1303 of 1728 held rows (observables: {'hold_rows': 3926, 'slots_full_holds': 1728, 'seated_trades': 45, 'list_nights': 35, 'toggle': 'on', 'entry_day_rows': 23, 'unreadable_rows': 0, 'strategy_enabled': True, 'strategy_phase': 'paper', 'env_default': 'not captured'}).

## The five folded reviews

| Review | predicate count (its own bar) | verdict here |
|---|---|---|
| bracket_geometry_variants_parked | 25 | WATCH |
| live_fill_counterfactuals_first_read_482 | 10 | WATCH |
| exit_tune_cohort_review | 10 | WATCH |
| runner_rule_sweep_recut | 10 | descriptive |
| stop_too_wide_outcome_cohort | 12 | NOTHING |

Live/global safeguard transitions since the current era start (each one = the 08-29 runner read is void): none.

**Action: breakout: missed by slots vs seated (L3 / bp1): write the CHANGE_PROCESS proposal — needs an N ≥ 10 backtest and your sign-off**

## Every closed trade in the window (the forensic fields; the classification is written by inspection on run day)

26 trade(s).

| id | Ticker | Lane | Era | alert | fill min | shares | fill vs trigger | stop % / ADR | peak R | R | exit | legs | hold | regime | admission era | post-11-04 | label | read 11-06 | fidelity | 10-session high after (R) | class |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 785 | CBRL | L3 | bp1 | 2026-11-17 | 09:46 | 251.0 | n/a% | +2.16 / +0.54 | +5.64 | +1.96 | sma_trail_stop | partial_profit@+2.15R 2026-11-18; sma_trail_stop@+1.87R 2026-12-09 | 16.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 1428 | ENR | L3 | bp1 | 2026-11-20 | 09:36 | 582.0 | n/a% | +2.60 / +0.62 | +0.12 | -1.04 | stop_hit | stop_hit@-1.04R 2026-11-23 | 2.0 | Crisis | n/a | yes | — | no | n/a | +0.09 | (by inspection) |
| 1427 | EVER | L3 | bp1 | 2026-11-20 | 09:58 | 543.0 | n/a% | +2.12 / +0.41 | +0.84 | -1.50 | stop_hit | stop_hit@-1.50R 2026-11-23 | 2.0 | Crisis | n/a | yes | — | no | n/a | +1.58 | (by inspection) |
| 1467 | KYMR | L1 | era_e | 2026-11-23 | 09:31 | 1.0 | +0.00% | +7.14 / +1.23 | +4.10 | +2.55 | sma_trail_stop (depth sale) | sma_trail_stop@+2.55R 2026-12-08 | 11.0 | Crisis | adm_2026-11-04_open_below_floor | yes | — | no | pass | n/a | (by inspection) |
| 1564 | BSP | L3 | bp1 | 2026-11-23 | 09:39 | 86.0 | n/a% | +4.31 / +0.63 | +1.61 | -1.03 | stop_hit | stop_hit@-1.03R 2026-11-24 | 2.0 | Crisis | n/a | yes | — | no | n/a | +0.98 | (by inspection) |
| 1565 | CTKB | L3 | bp1 | 2026-11-23 | 09:39 | 886.0 | n/a% | +3.09 / +0.52 | +0.00 | -1.03 | stop_hit | stop_hit@-1.03R 2026-11-23 | 1.0 | Crisis | n/a | yes | — | no | n/a | +2.21 | (by inspection) |
| 1566 | GKOS | L3 | bp1 | 2026-11-23 | 09:40 | 33.0 | n/a% | +1.38 / +0.25 | +0.00 | -1.24 | stop_hit | stop_hit@-1.24R 2026-11-23 | 1.0 | Crisis | n/a | yes | — | no | n/a | +8.30 | (by inspection) |
| 1579 | TENB | L3 | bp1 | 2026-11-23 | 10:13 | 102.0 | n/a% | +5.01 / +0.70 | +1.64 | +1.40 | breakout_stall_cut | breakout_stall_cut@+1.40R 2026-11-30 | 5.0 | Crisis | n/a | yes | — | no | n/a | +5.65 | (by inspection) |
| 1570 | VOR | L3 | bp1 | 2026-11-23 | 14:45 | 376.0 | n/a% | +3.23 / +0.50 | +1.12 | -1.11 | stop_hit | stop_hit@-1.11R 2026-11-25 | 3.0 | Crisis | n/a | yes | — | no | n/a | +6.86 | (by inspection) |
| 1693 | MRNA | L3 | bp1 | 2026-11-24 | 09:45 | 28.0 | n/a% | +3.72 / +0.48 | +6.23 | +1.51 | sma_trail_stop | partial_profit@+2.38R 2026-11-30; sma_trail_stop@+1.10R 2026-12-15 | 15.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 1878 | KSS | L3 | bp1 | 2026-11-25 | 09:46 | 241.0 | n/a% | +3.36 / +0.61 | +2.95 | +0.60 | stop_hit | partial_profit@+2.09R 2026-11-27; stop_hit@-0.13R 2026-12-03 | 6.0 | Crisis | n/a | yes | — | no | n/a | +1.25 | (by inspection) |
| 1996 | SN | L3 | bp1 | 2026-11-30 | 09:39 | 35.0 | n/a% | +1.19 / +0.28 | +0.32 | -1.18 | stop_hit | stop_hit@-1.18R 2026-11-30 | 1.0 | Crisis | n/a | yes | — | no | n/a | +11.04 | (by inspection) |
| 2037 | ENTG | L3 | bp1 | 2026-11-30 | 11:01 | 35.0 | n/a% | +4.15 / +0.50 | +4.49 | +0.52 | stop_hit | partial_profit@+2.00R 2026-12-02; stop_hit@-0.16R 2026-12-09 | 8.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 2057 | CBRS | L1 | era_e | 2026-12-01 | 09:33 | 2.0 | -0.01% | +9.80 / +0.96 | +1.15 | -1.00 | stop_hit | stop_hit@-1.00R 2026-12-04 | 4.0 | Crisis | adm_2026-11-04_open_below_floor | yes | — | no | pass | +2.33 | (by inspection) |
| 2355 | QLYS | L3 | bp1 | 2026-12-03 | 09:37 | 36.0 | n/a% | +3.95 / +0.57 | +2.67 | -0.01 | stop_hit | partial_profit@-0.01R 2026-12-07; stop_hit@-0.02R 2026-12-10 | 6.0 | Correcting | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 2979 | NAVN | L1 | era_e | 2026-12-09 | 09:31 | 8.0 | +0.42% | +8.32 / +1.56 | +0.46 | -1.03 | stop_hit | stop_hit@-1.03R 2026-12-17 | 7.0 | Crisis | adm_2026-11-04_open_below_floor | yes | — | no | pass | n/a | (by inspection) |
| 3123 | ARQT | L3 | bp1 | 2026-12-09 | 09:36 | 270.0 | n/a% | +1.95 / +0.44 | +1.18 | -1.02 | stop_hit | stop_hit@-1.02R 2026-12-10 | 2.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 3122 | RYTM | L3 | bp1 | 2026-12-09 | 09:42 | 67.0 | n/a% | +1.03 / +0.23 | +0.00 | -1.16 | stop_hit | stop_hit@-1.16R 2026-12-09 | 1.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 3139 | TTWO | L3 | bp1 | 2026-12-09 | 10:24 | 34.0 | n/a% | +1.98 / +0.36 | +0.05 | -2.22 | stop_hit | stop_hit@-2.22R 2026-12-10 | 2.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 3410 | ECHO | L3 | bp1 | 2026-12-10 | 09:36 | 84.0 | n/a% | +2.00 / +0.43 | +0.02 | -1.04 | stop_hit | stop_hit@-1.04R 2026-12-10 | 1.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 3456 | APP | L3 | bp1 | 2026-12-10 | 10:26 | 15.0 | n/a% | +2.97 / +0.49 | +1.09 | -1.04 | stop_hit | stop_hit@-1.04R 2026-12-14 | 3.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 3458 | AMC | L3 | bp1 | 2026-12-10 | 10:32 | 2032.0 | n/a% | +3.55 / +0.53 | +2.00 | +0.31 | stop_hit | partial_profit@+0.92R 2026-12-15; stop_hit@+0.00R 2026-12-16 | 5.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 3469 | PEPG | L3 | bp1 | 2026-12-10 | 11:29 | 1017.0 | n/a% | +4.80 / +0.45 | +0.16 | -1.10 | stop_hit | stop_hit@-1.10R 2026-12-10 | 1.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 3488 | APEI | L3 | bp1 | 2026-12-10 | 15:04 | 182.0 | n/a% | +2.54 / +0.53 | +2.60 | +0.32 | stop_hit | partial_profit@+1.41R 2026-12-15; stop_hit@-0.21R 2026-12-16 | 5.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 3836 | SHOP | L3 | bp1 | 2026-12-14 | 10:50 | 49.0 | n/a% | +3.11 / +0.56 | +1.30 | -1.42 | stop_hit | stop_hit@-1.42R 2026-12-17 | 4.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
| 4005 | SGMT | L3 | bp1 | 2026-12-15 | 09:36 | 762.0 | n/a% | +1.58 / +0.28 | +0.41 | -1.12 | stop_hit | stop_hit@-1.12R 2026-12-15 | 1.0 | Crisis | n/a | yes | — | no | n/a | n/a | (by inspection) |
