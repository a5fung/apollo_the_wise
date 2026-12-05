# Scoreboard S1 — our live breakout selection on Qullamaggie's call days: pre-registration (2026-11-29)

**Scoreboard row:** S1 — layer: selection, on docs/analysis/breakout_scoreboard.md

**Status: REGISTERED, NOT FROZEN, NOT RUN.** No S1 pick has been joined to a fill, a stop, an exit, an R or the account.
The picks themselves are built and counted (they read bars up to the watch night only). Measurement only: nothing here
changes or proposes a strategy, entry, stop, exit, size or safeguard (THE LINE). His ruling 2026-11-29: *"we either get
better or get it right, anything else must be stopped immediately."*

## In plain words

- **The question:** on the days Qullamaggie made his 236 calls, what does the account make if OUR live breakout list
  picks the names instead of him — everything else identical to row 0?
- **Row 0 (his names):** 174 of 236 filled, +0.64R a filled trade, account 1.85x. **Row 0c (random names, same days):**
  +0.12R, account 1.11x median.
- **S1 changes ONE layer:** the names. Entry, stop, exit, account settings, dates, candidate rows and data are row 0's,
  through the same imported functions.
- **Reading:** S1 is the cost of our selection against row 0. No pass / fail. The next row must fix selection and beat
  S1.
- **Action from him: none now.** The main loop freezes this doc and runs once.

## Method and population

- **Population:** the trendline-breakout candidate rows of `apollo_data/cb702_pre_v2/out/candidates_tl_com.tsv` on
  his 156 call days, 2017-21 (n = 23,834 rows: his 236 calls, the 23,188 control rows the random band draws from, and
  the 410 rows the control leaves out — the anchor's rule: the stock's base carries a label of any grade said on or
  before that row's day, and the row is not one of the 236; 314 of the 410 are another crossing of a base that holds
  one of his calls).
- **Dates and K:** each of the 156 days; K = the number of his calls that day (236 slots in all).
- **Engine (row 0, unchanged, imported):** `scripts/probes/_705_qm_replay_1023/01_replay.py` — `walk_event`
  (the 5-minute opening-range entry through the candidate row's level, the day-low stop, skipped when wider than the
  daily range), the exit `p33_s3_t10` (a third at the session-3 close, breakeven, the rest on the first close under the
  10-day average), `simulate` (1% risk, 20% position cap, 30% per stock, no margin), `sample_control` (the 200 draws,
  seed 702). Registration of the engine: `docs/analysis/cb_qm_replay_prereg_2026-10-23.md` (frozen).
- **Era A only.** Bars `cb702_pre_v2` (2016-01-04 .. 2022-06-30). The cb702 daily export (which holds 2025-26 rows),
  candidates and minutes are never opened: the run composes the era-A half of the anchor's loader from the anchor's
  own functions. Read under `cb702/qm_streams/`: the three stream-label files (latest date in them 2023-06-20) and the
  anchor's published outputs.
- **Script:** `scripts/probes/_scoreboard_s1_1129/s1_run.py` (stages `picks`, `--dry-run`, the real run).

## The one layer that changes — our selection

**The list of the night before each call day, built by the live code (imported, never re-written):**

| piece | live code | version |
|---|---|---|
| the list rules (10 gates) | `breakout_v1.v1_gates` via `breakout_v1_list.evaluate_members` | `breakout_v1.5-narrow` (asserted at run time) |
| the strength pool and ranks | `breakout_v1_list.night_cross_section` | same |
| the order | `breakout_v1_list.rank_all`, ranking = the pick model (`breakout_v1_pick_model`) | same |
| narrow names only | `breakout_v1.narrow_reading` read by the entry module's `narrow_of` | same |

**The pick rule (fixed now):**

1. Night D = the session before the call day E (asserted equal to every candidate row's own watch night).
2. Build our whole list on D and order it by the pick model.
3. Eligible = a list name that reads narrow AND is a candidate row on E AND passes the anchor's two data rules
   (minute bars fetched, no reused-symbol break).
4. Take the first K eligible names by list rank. A day with fewer than K takes what exists; no top-up.
5. Each pick IS a candidate row: its entry inputs (level, daily range) are the candidate row's, never our list's level.

## Can the live list be reproduced for 2017-21? — yes, with five stated approximations

| gap between the nightly job and this replay | reach (measured, outcome-free) |
|---|---|
| the strength pool is built by the replay's mirror of `scan_members`, not the function itself | on 5 nights, n = 14,677 names in both pools, 0 value differences; 119 membership differences, every one from the two forced rules below (`s1_faithful.txt`) |
| the $2 floor reads that night's raw close; a reused ticker symbol is dropped (live has an unapplied-split drop instead) | 108 of the 119 above are these two rules working as intended; 11 are the adjusted-price side of the same floor |
| security types, fund names and industry codes are as of 2026, not as of the night | no pick is a fund (n = 236: 198 common stock, 38 ADR); 7 of 236 picks change when the industry input is blanked on every name |
| the ranking switch is a prod DB row | not read; the code default (the pick model) is used. Whether prod's switch is on the default was NOT checked (no prod access here): a pre-freeze check for the main loop |
| the store starts 2016-01-04 | 1 of 156 nights has under 300 sessions loaded (the job's 52-week load); 0 have under 252 |

The same driver was compared with the research score on 2026-11-14 (`scripts/probes/_717_pick_live_1114/01_check.out`,
n = 40 era-A nights): 15 nights exact, 25 differ on reused ticker symbols only, the top 5 identical on all 40.

## Outputs fixed now (the real run prints these and nothing decides beyond them)

- n picks / n filled / n mature.
- Mean R per filled trade (the anchor's `stat_row`, same definition as row 0's +0.64).
- Account multiple (the anchor's primary account, same start day as row 0).
- Where S1 sits in the 200 random-pick accounts: the share of draws ending at or above S1.
- **Beside, deciding nothing:** the same per-trade table split 2017-2020 vs 2021; S1's 2021 account return against
  the band's; S1 by the class of the picked row (his call / control / left out of the control).
- **Reading:** a measurement of what our selection costs against row 0. No pass / fail line.

## Outcome-free counts (already printed: `s1_picks.txt`)

| year of E | his calls n | on our list | of them narrow | picked by us (in our top K) | median list rank | median list size |
|---|---|---|---|---|---|---|
| 2017 | 6 | 4 | 3 | 2 | 3 | 98 |
| 2019 | 8 | 6 | 1 | 0 | 8 | 124 |
| 2020 | 156 | 136 | 106 | 30 | 22 | 528 |
| 2021 | 66 | 54 | 37 | 7 | 52 | 658 |
| **all** | **236** | **200** | **147** | **39** | **26** | **529** |

- Picks: 236 of 236 slots, 0 days short of K.
- Picks by class (n = 236): 39 his calls, 152 control rows, 45 rows the control leaves out — 39 of those 45 are
  another crossing of a base that holds one of his calls. So 78 of 236 picks sit on a base he called.
- Among the eligible names, his 147 eligible calls rank at a median of 5; 83 sit in the first 5 and 132 in the first 20.
- Per night (median): 2,959 names in the strength pool, 532 on our list, 296 of them narrow; 130 candidate rows that
  day, 61 on our list, 41 eligible.
- The narrow rule alone takes 53 of his 200 listed calls out (200 on the list, 147 narrow).

## Row-0 parity (allowed to read outcomes: already published)

Rebuilt through the imported anchor at HEAD, era A only (`s1_dryrun.txt`): 236 calls, 174 filled, +0.639R, account
1.850 with 146 entered; control n = 17,939 mature at +0.120R; the band 0.847 / 1.111 / 1.441. Every published trade's
R (10 significant digits), the account's last equity (10 decimals) and the band file's percentiles (full precision)
reproduce exactly. `runner.py` and `constants.py` were edited by other work since the anchor's 10-23 freeze; the
parity is what settles that, and the real run refuses if it fails.

The real-run code path was exercised once on published outcomes only (`s1_run.py --selftest`, `s1_selftest.txt`): fed
his 236 calls as the picks it prints row 0 again (174 filled, +0.639R, 1.850). No S1 pick was joined.

## Rulings before the freeze (main loop, 2026-11-29)
- **Pool:** the wide pool (his calls + control + the labelled rows) is kept, so our list may pick his calls. The band share is printed but tagged NOT like-for-like, and decides nothing.
- **Live ranking switch:** prod `mi_safeguard_state` has no `breakout_v1_ranking` row (read-only query 2026-11-29), so the live ranking is the code default, the pick model — the one S1 uses.
- **In-sample:** the pick model was fitted on his 2017-20 buys, so the all-years S1 number is an UPPER BOUND; the scoreboard line carries the 2021-only read (66 slots) beside it.
- **Crash rule:** a crash before any S1 number prints → the trace is committed, the code-only fix is disclosed, the STOPPED file is kept as `s1_run.STOPPED.1.txt`, and the run is repeated once. A crash after a number prints → no rerun.

## What this does not answer

- **2017-20 is in-sample for our order.** The pick model was fitted on his 2017-2020 buys, and the list's thresholds
  and the narrow setting were chosen on his buys across all years. S1 therefore flatters our selection; only the 2021
  split (66 calls) is outside the pick model's fit, and no year is outside the thresholds.
- **The break is row 0's trendline break, not our list's level.** Every pick is a name that broke the anchor's
  trendline on E. Live, we buy a break of our own level (the high of the last 5 sessions) and cannot know the
  trendline broke. S1 measures our ranking among names that did break; it is not a replay of our live system.
- **The live slot order inside the day is not modelled.** Live fills 5 slots as names break, minute by minute; S1
  takes the first K by list rank.
- **The order of the cut is a choice.** S1 keeps the list names that are candidate rows that day and THEN takes the
  first K. Taking the first K of the whole list would leave most slots empty (a median of 61 of 532 list names are
  candidate rows).
- **S1's pool is wider than the random band's.** The band draws from the 23,188 control rows; S1 may also pick his
  236 calls and the 410 left-out rows (84 of the 236 picks). Of those 45 left-out picks, 44 were never walked by
  the anchor; the real run walks them with the same `walk_event`.
- **Not point-in-time:** security types, fund names, industry codes (reach in the table above).
- **One regime dominates:** 2020 holds 156 of the 236 slots; 2018 has none; 2022-24 is not in the frame.
- **No ship decision.** S1 is a cost measurement; the stop rule applies to the next row, not this one.

<!-- FREEZE -->
## Freeze record

Empty until the freeze commit. The main loop pastes below this line every pin `s1_run.py --dry-run` prints under
"## Pins (sha256)", including `picks` and `doc_body`, commits, then runs
`python3 scripts/probes/_scoreboard_s1_1129/s1_run.py` once. Any edit above the marker, to `picks.tsv` or to the
module after that changes a pin and the run refuses.

- live_breakout_v1: 0d191bf5495b2c9c3f90c559c5ef794bec539d45d2f7d58089b7940eb87c6d2f
- live_breakout_v1_list: ae1a6cb2746fb87469dd6a8b570775c695336689deb04c1516fe01db2652fe70
- live_pick_model: 39a51e5caaaf73870a43946153a985705998dd86cdd55329aa9cd63d631ca46f
- live_setup_versions: 031db2e258d58686653971614a50661db449841ad350f408db751fe9e1c7c292
- live_entry_narrow_of: f8a472d5bc4c8fbc7a7984c020bd3e8b58cd48aff2d4070f06095dde0b2fe42f
- live_cb_module: e14027be38b24352dd3c19fd5a1dcd54bae2e1cf80fc58a064d1ea65c821861b
- replay_store: 4df7e73ef7f2bd21cfc8c46941f45255b0ba9f6fb62b69380ce4d3b41f39bcb7
- list_driver: ea826fcbb36b5682925f801e0ad08f83b0dd2793ca904d185544f66ef1210742
- list_driver_setup: e69721886060daa3d9977b98e9a09edbab68eeb91374253e0418335acdceb367
- anchor_module: c44785889670b31f3e9baf1ac0e1563aeacfefacc5de5ef426ee7b15724e7bfa
- anchor_runner: a4f016720f8226933367ae3d776a7067d9d94dea634b28e5e5685e186bc3ad69
- anchor_constants: 95eb727029abcf69886fe53f99f10b70ada984504c1dbeb003367c4d43a05593
- labels_joined: d0299beba6f2d0def7947bb6e77eac008ced4586450bb260ceed51f7b0fdca3b
- matched_events: 4d07d6e542bf5064cacf5e446a20566e9a1cb17fd126efee560634a2f6cd11fc
- moments: f2c81633de6c6765477368876e300c4636d34222b43a5b13245cdf96b8d3add0
- cand_A: 3c5a66dc3052d0a284cbfee8202f74deb4e5bb75c74565dd8147df015e1baa5a
- export_A: 0d5d2d0eb027abc06e4186ddec7d1e8b1234fd86f92c26798a8e15f113db668d
- sessions_A: 098a9b50c92a1045043bc089a4d4d600a9631bdb45a8e22969d872440672f2f0
- guard_A: 876a75ec6d51744579c1ea2744c1b529cbd941355ef12eb8f0451bbe7ba1af08
- done_A: 1277e2b2e87845bd9c38d5978e1601681b0b6a89dd5afd10ba3d3b67420f0ac6
- sic_A: 0e476c4422d56648d615c48d941edb971a348dfb99821023116d0fd98e617346
- s1_module: 2ea1230c3f488f05b2d336cf35948c300018931a2fa5ed47c62e6de2b4097628
- picks: 74bc1cca30854d9c2eeba99f706e2110c42a3868f1c1b53e9219888e1cdedfb2
- doc_body: d029e5f4699a185b325aaff20644daef0c75154e644f2373bc67fe8fb5c21f54

> **Pin note 2026-12-04 (append-only, run already done):** `live_breakout_v1` and `live_setup_versions` no longer match HEAD — #790 (4923c717) appended the flat-base / weekly research readings to `breakout_v1.py` and listed four research constants in `setup_versions.py`; the 12-04 cleanup (533d6b49) touched only those new functions. `v1_gates` output is identical old vs new on 5,649 fixture rows and all 269 dated buys, and the buy-rule version hash is unchanged. A re-run of S1 must re-pin; the S1 result itself is unaffected. Same note applies to `scripts/probes/_breakout_winner_study_1124/stage1ab/pins.json`.
