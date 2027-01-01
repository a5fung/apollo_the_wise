# Session HANDOFF — cross-machine bootstrap

**Written 2026-07-07 (desktop). The operator is moving to a LAPTOP for ~1 week and will start
fresh Claude Code sessions there.** This file is IN THE REPO (git-synced), so a laptop session
gets it on `git pull`. It exists because the machine-local context does NOT transfer (see §1).

---

## 2027-01-01 (Fri, Seattle, market holiday; closed 15:45 PT) CLOSE — 🔴 RESUME HERE. Supersedes older closes below.
- Board 12 -> 11 (#800, #805 closed; #807 opened). CI green on `1590bd03` and `6c0f8b20`.
- SAT 01-02: (1) cleanup deploy, his OK given: `deploy.sh market-agent && deploy.sh execution`, session cron 09:12 PT; if the session is gone, run it by hand when he says "deploy". (2) #710 check-back, #717 chart sheet 5. SUN 01-03: #594 (17 of 20 alerts).
- PROD: all three services on `a8e94f63` (13:22 PT, 0 errors): the FCX rejected-group fix with the sonnet reader (paid run 4 passed, he accepted the side effect), the closed-day brief skip, and the eight alert changes (#807, design `docs/design/alert_noise_2027-01-01.md`).
- Market service moved to `1fd0186c` at 14:03 PT (close message counts routine filtered stocks per reason, always names failed orders).
- #805 CLOSED 14:41 PT. The 12-31 17:04 ET news refusal left no visible damage: all six themes first seen that night have a description. Evening brief skip VERIFIED 15:34 PT: run recorded at 18:00 ET, no missing-job or failed-send row, four stand-down rows. The monthly sweep job also shows a run at 18:00 ET (it returns early on a closed day): its result row must appear Mon 01-04, not before. Cleanup commit `1590bd03` is pushed, NOT deployed (market-agent && execution; his OK given, session cron Sat 01-02 09:12 PT, dies if the session closes).
- MON 01-04: FCX check after the 15:20 PT alert sweep; `void_rejected_groups.sql` only with his ok; #807 first close message 13:55 PT; #806, #799 (the 01-01 dashboard run already logged "year 2027, matched"), #789, #798, #727; ask about making the repo private.
- SHOWN to him 01-01 with "Keep" as my rec, no objection, not an explicit ruling: management text waits for the close message, 60-day theme repeat rule, close message up to 5 minutes late, the no-stop check reads every position.
- HIS CALLS, not yet asked: an immediate ping when a stock he named a real EP is cut by the revenue gate or a hedged answer; letting the missed 16:27 unprotected-position check page out loud when it is re-run; a second retry on the news rate limit.

## 2026-12-31 (Thu, Seattle; closed 20:33 PT) CLOSE — (superseded by 2027-01-01 above)

- He is back in Seattle: speak PT. Board 13 -> 12 (#801 closed). Prod `91de4f79` (execution + market-agent, 18:21 PT): two false-alert fixes + the COT cleanup.
- FCX rejected-group fix: 01-01 09:20-09:26 PT DEPLOYED on his word ("market is closed, we may be able to deploy now"): prod `c686ac75`, all three services, 0 errors. Paid test run 1 the same morning = FAIL on its own bar (`scripts/probes/_rejected_group_1231/RUN1_2027-01-01.md`): SNOW's real story dropped 3 of 3, and 8 kept lines that name no group; FCX itself is fixed (3 of 3) and 0 of 417 rejected groups were kept, so the deployed version is better than the old one and stays. CORRECTED on main, NOT deployed: needs his yes for a `market-agent` deploy plus run 2 (~$0.14, ceiling $0.51), BEFORE Mon 01-04 18:20 ET. `void_rejected_groups.sql` stays unrun.
- His dashboard (portfolio-app2) main = `61ff495`, live: an unreadable 2027 tab no longer takes the page or the stop alerts down (#799). Live page not opened by the session. He says both 2027 tabs are published (12-31 21:5x PT, "2027 tabs are published"); NOT yet seen working: Friday's run should log "no trades on this tab".
- FRI 01-01: (1) `gh run list --repo a5fung/portfolio-app2`: the scheduled alerts run (starts ~10:30 PT) must succeed; (2) with his OK, server reads for #805: `EP scan: skipping -`, no scan rows dated 01-01, no `api_failure_polygon` rows, and no "produced nothing" page for the EP scan from the 14:31 PT sweep.
- FULL NUMBERS DO NOT WORK (Google refuses the Excel form); he ruled "Leave it": rounded figures stay, do not re-ask. The 12-30 notes below that say otherwise are superseded.
- Also Sat 01-02: #710, #717 chart sheet 5. Sun 01-03: #594; #800 CLOSED 01-01 (the charts refilled themselves, he confirmed). Mon 01-04: #806 churn row, #799, #789, #798, #727; repository maintenance (ON HOLD, fresh yes needed).
- Open call for him: may I edit `collector.py` for a second retry on the news rate limit (the privacy plugin refused it; 2 hits in ~1,300 calls). Read which theme the 12-31 hit touched before calling it harmless.

## 2026-12-30 (Wed, Seoul; closed ~01:10 KST Thu 12-31 = 08:10 PT Wed 12-30) CLOSE — (superseded by 12-31 above)

- Board 13 -> 13. Prod `8bff49c6`, nothing undeployed. Last night's theme read: #806 night 1 of 3 good; the news-lookup failure was handled as designed.
- His dashboard (portfolio-app2) main = `1c5c07e`, pushed on his "push then close": every trade reads the sheet's full numbers (rounded CSV as fallback); a sent stop alert can no longer repeat when the read switches between the two. Live page not opened by the session.
- STILL OWED: "full numbers" seen on the page's own data check line (he looks). If it says "rounded", suspect the 20-second limit first. Then fix the "NOT yet confirmed" note in that repo's CLAUDE.md. The alerts log is only a second check.
- FIRST, after Thu 12-31 07:25 KST: ONE read-only #801 server read, his OK already given 12-30 for exactly this: `scripts/probes/_verify_1231/cot801.sql` -> `cot801.out` in the same folder. If that file exists it is DONE, do not re-run. #801 also needs his next Shapiro workbook to close.
- Fri 01-01 (his OK): #806 third theme night, close or re-date before 17:00 KST; #805 skip line + no `api_failure_polygon` rows. Sat 01-02: #710, chart sheet 5. Sun 01-03: #594, and #800 only once his 12/31 rows are in. Mon 01-04: #806 churn row; repository maintenance (ON HOLD, fresh yes needed).

## 2026-12-29 (Tue, Seoul; PT Mon 12-28 to Tue 12-29) CLOSE — (superseded by 12-30 above)

- Closed on his "close" ~23:30 KST. Board 13 -> 13 (#736 closed, #806 opened). Nothing waits on him.
- NEXT: Thu 12-31 KST #801 (CFTC release Wed 12-30 15:30 ET, Apollo's run 17:15 ET = Thu 07:15 KST, plus the workbook score when he sends it); Fri 01-01 #806 and #805; Sat 01-02 #710, chart sheet 5; Sun 01-03 #594 and #800 (only once his 12/31 rows are in); Mon 01-04 repository maintenance (ON HOLD, fresh yes needed). Prod reads need his OK.

- The 12-29 server read is DONE (do not re-run). #736 closed, board 13 -> 12. Results: the PLAN "Tue 12-29 KST" line.
- Both read-only pulls DONE: the airline name swap is a proven bug (#806, built, board 13); #333's next-year-forecast test read unreadable, next count 01-28.
- Quarterly news-grade review DONE, nothing changed, re-armed 03-29 (`docs/analysis/catalyst_rubric_quarterly_2026-12-28.md`).
- DEPLOYED 12-28 21:18-21:24 ET (11:24 KST 12-29): execution && market-agent, prod `8bff49c6`, healthy: #806 (theme names) + the recording fix for passed stocks' fundamentals scores. Nothing undeployed. Reads left, his OK each: #806 on Fri 01-01 morning KST, before 17:00 KST (the third theme night runs Thu 12-31 ~17:00 ET), and after Mon 01-04's theme night (churn row); `rubric_pass_axes_first_rows` = the first three passed stocks each hold a1..a6.

## 2026-12-28 (Mon, Seoul; PT Sun 12-27) CLOSE — (superseded by 12-29 above)

- Board 13 -> 13, no task opened or closed. Prod still `f2e29587`, nothing undeployed (HEAD beyond it is docs only).
- Weekly review of 12-27 worked through: breakout_v1 shows as held in paper by his ruling (the 12-20 hold is verified); its breakout-stop question was already answered 12-20 (next look: the 01-30 trade review); ranking read not re-run (no new session).
- FIRST after Tue 12-29 05:50 KST: one read-only server read, his OK already given 12-28 for exactly this: `scripts/probes/_verify_1229/mon1228.sql`, `notes3.sql`, `logs.sh` = #736 (due PT 12-28), #805 first half, the Polygon 15:45 ET scan, and the review's three notes (NUAI unfilled, AGLT / IAM filtered, airline theme churn; the "20" in the message is the query's LIMIT, not a count).
- Then: catalyst rubric quarterly review eligible 12-29; Thu 12-31 #801; Fri 01-01 #805 skip line + no `api_failure_polygon` rows (his OK); Sat 01-02 #710, chart sheet 5; Sun 01-03 #594 and #800 (only once his 12/31 rows are in); Mon 01-04 repository maintenance (ON HOLD, fresh yes needed).

## 2026-12-27 (Sun, Seoul; PT Sat 12-26) CLOSE — (superseded by 12-28 above)

- Board 13 -> 13 (#804 closed, #805 filed). Prod `f2e29587` (execution + market-agent, 12-26 18:18 ET): the EP scan stands down on market holidays. Nothing undeployed; HEAD beyond it is docs and records only.
- The RPD 12-25 alert row is marked `market_holiday` (undo line in `scripts/probes/_rpd_1227/mark.sql`).
- Three reads done, no rule changes: alert ranking, high-tight-flag, themes as an EP signal (next Sun 01-10 for the last two).
- Mon 12-28: weekly breakout review message 09:00 KST (check breakout_v1 is held in its paper line); #736 after the morning scan; prod reads, each needs his OK: #736 fill row, #805 scan-log rows, Polygon 15:45 ET position scan.
- #594 waits for 3 more EP alerts (17 of 20), next look 01-03. Thu 12-31: #801. Fri 01-01: #805 skip line + no `api_failure_polygon` rows (his OK). Sat 01-02: #710, chart sheet 5. Sun 01-03: #800, only once his 12/31 rows are in Allocation '27. Mon 01-04: repository maintenance (ON HOLD, fresh yes needed).

## 2026-12-26 (Sat) CLOSE — (superseded by 12-27 above)

- Board 13 -> 13. Prod `6e8904c2` (execution + market-agent): the Polygon holiday fix; nothing undeployed.
- SINCE THE CLOSE (Sun 12-27 KST): prod is now `f2e29587` (execution + market-agent, 12-26 18:18 ET, his "deploy it when it's ready"): the EP scan stands down on market holidays (#805). #804 closed on its Fri 12-25 audit row. The RPD 12-25 alert row is marked `market_holiday` (his yes). Reads left for #805, his OK each: Mon 12-28 scan-log rows exist; Fri 01-01 the log prints `EP scan: skipping -`.
- Reads left on it, each needs his OK: Mon 12-28 15:45 ET scan runs as before; Fri 01-01 no `api_failure_polygon` rows and a "standing down" line (EXPECT on the PLAN Sat 12-26 line).
- His dashboard (portfolio-app2) is at `6ed0024`; first scheduled alerts run on it is ~02:35 KST Sun 12-27, check it (`gh run list --repo a5fung/portfolio-app2`).
- Sun 12-27: #594 + weekly breakout review. Mon 12-28: #736. Thu 12-31: #801. Sat 01-02: #710, chart sheet 5. Mon 01-04: raise the repository maintenance again (ON HOLD, fresh yes needed).

## 2026-12-25 (Fri, market holiday) CLOSE — (superseded by 12-26 above)

- Board 13 -> 13. Prod `1532a4b0` (market-agent, two deploys on his override, #804): the flag scans skip a market holiday, and the quiet-detector alert can no longer be hidden by a dead flag labeller or an earlier page. Nothing undeployed at the close.
- DONE 07:47 KST Sat 12-26: the 12-25 flag scan logged "no scan", as expected.
- Since the close: the Polygon holiday fix (PLAN Sat 12-26 line) is on main; his "Deploy ok" = `execution` then `market-agent` Sat 11:17 KST.
- Repository maintenance: ON HOLD on his 12-26 word, raise it again Mon 01-04; needs a fresh yes, do not run it.
- #710 check-back done 12-26 (next 01-02). Sun 12-27: #594 + weekly review (breakout_v1). Mon 12-28: #736. Tue 12-29: #804's audit row. Thu 12-31: #801.

## 2026-12-24 (Thu) CLOSE — (superseded by 12-25 above)

- Board 14 -> 13: #803 closed (partials table, his "partials looks good"). After the close he OKd one deploy: market-agent Thu 12-24 21:20 ET, prod `071691c7` (#801 price retry + recorder, #804 quiet-detector alert, clearer model-update message); nothing undeployed.
- DONE: #739 half-day check passed 12-24 15:53 ET and the task is closed (12:45 ET scan ran, 15:45 stood down). Board 12.
- DONE 17:20 ET Thu 12-24: the server read. Settlement checks 9 of 9 agree (#727). Cocoa prices skipped a second evening, no alert lost, cause unknown; the retry and recorder are deployed (#801 line in PLAN).
- Repository maintenance: ON HOLD on his 12-26 word, raise it again Mon 01-04; needs a fresh yes, do not run it. Sat 12-26: #710 check-back. Sun 12-27: #594 + weekly review (breakout_v1 held in paper line). Mon 12-28: #736. #801: 12-31 (next CFTC release Wed 12-30 15:30 ET, plus his workbook).

## 2026-12-23 (Wed) CLOSE — (superseded by 12-24 above)

- Board 14 -> 14 (the gate's ceiling reads 15 from an uncommitted mid-session count; treat it as 14). No Apollo deploys: prod still `f335466f`; the verdict-first model-update message is on main, undeployed.
- #803 CLOSED 12-24 on his "partials looks good" (portfolio-app2 `f99ab94`). #727: "keep 5 pm prices".
- First: #801 read after Wed 12-23 17:15 ET (`cot801.sql`, read-only; his yes covers it). "No new report" in a holiday week = not yet. It cannot close before the 12-28 release and the workbook score.
- Both extra read-only checks DONE 12-23 evening (Sonnet 5.6's first heavy theme night clean; settlement rows unchanged): PLAN Wed 12-23 line.
- Thu 12-24: #739 half day (no execution deploy 12:45-12:55 ET). Sat 12-26: #710 check-back. Sun 12-27: #594 + weekly review (breakout_v1 held in paper line).

## 2026-12-22 (Tue) CLOSE — (superseded by 12-23 above)

- Covers 12-21 and 12-22 (closed Wed 12-23 on his "go"). Board 14 -> 14: #802 closed, #803 filed. Prod `f335466f` (Opus / Sonnet 5.6 live since 12-21 21:25 ET). On main, not deployed: the verdict-first model-update message (market-agent scope, needs his OK).
- Wed 12-23 after 17:15 ET: #801 (the 12-23 CFTC release stored as its own 12-21 row, no repeat set-up alert): run `scripts/probes/_verify_1222/cot801.sql` read-only. Thu 12-24: #739 half day, no execution deploy 12:45-12:55 ET. Sat 12-26: #710 check-back.
- #803 (partials on his dashboard's Positions page): PUSHED 12-23 (portfolio-app2 `0937e6b`); waits for his one look at the PARTIALS TAKEN table.
- First EP judged on Opus 5.6 (`ep_grade_decision` row) = the first read of its grades. #789, #727, #798 event-gated to 01-04.
- He is in Seoul until 01-02 (speak Seoul time; PLAN stays PT).

## 2026-12-20 (Sun) CLOSE — (superseded by 12-22 above)

- Main `877f2bc8` = #801 (COT: both weekly CFTC reports kept, calendar-week lookback) + #802 (FRED API key for the liquidity block). Not deployed; his "ok deploy when ready".
- Mon 12-21 12:00–13:00 ET: CI green → `bash scripts/deploy.sh market-agent` → `cot_recompute_index` dry runs for 2026-12-14 (expect 0) and 2026-12-16 (expect 12 markets) → his ok for `--write` before the 12-23 release. Then flip #801/#802 to deployed. 18:30 ET export: liquidity legs all available.
- He is in Seoul 12-22 → 01-02 (speak Seoul time; PLAN stays PT).

## 2026-12-01 (Tue) CLOSE — (superseded by 12-20 above)

- Board 15 → 16 (#789, his 'deploy' carryover). Server `a0605433`; main has #789 merged (not live).
- Wed 12-02 12:00–13:00 ET: `bash scripts/deploy.sh market-agent && bash scripts/deploy.sh execution` (delta vs server = #789 fix + #94 retirement + ONT label only), then flip #789 to deployed. Same day: #731 / #728 / #730 event-gated verifies, #734, #738.
- Thu 12-03 after 10:00 ET: #735 ISM verify. Sat 12-05 weekly A+ vs B/C sheet. Ranking review re-read when 12-01 alerts mature (12-08).

## 2026-11-30 (Mon) CLOSE — (superseded by 12-01 above)

- Board 16 → 15 (#717 closed). Server `119b5103`; main `c4f007a2`+ (simplify merge, not live until the next deploy).
- Tue 12-01: #731 / #728 / #730 event-gated verifies; liquidity tiles after 18:30 ET. Wed 12-02 #738. Sat 12-05 weekly A+ vs B/C sheet (review `breakout_weekly_grade_sheet_717`).
- His ruling 11-30 "original": the 26-of-26 big-winner bar binds the original breakout list only (SSoT consolidation_breakout.md).

## 2026-11-08 (Sun) CLOSE — 🔴 RESUME HERE. Supersedes the 11-07 close below.

**2026-11-08 (Sun): CLOSE run on his word ("Run close").** (Mirrors the machine-local pickup memory.)

- **Board 16 → 16** (#722 closed; #723 opened). Server **`e475346e`** (deployed today on his "Go": #312 + the #722 export). Main `dd6b8206` pushed, CI green.
- **Live:** #312 — the demote page (one page per breach episode, Demote / No action, one rung, compare-and-set, tokenized button), Demote effective without a restart, the chat route refused for /strategy, /resume, /partialnow, /timestop (his rulings; /pause and /syncnow open). Live probe passed (forged marker refused, one audit row, nothing moved). Verify Mon 16:17 ET ladder row → close.
- **Closed:** #722 groups (19 on the first export, three by hand, his "looks right").
- **Built, not yet live:** the 11-08 simplify merge + the rule_eras #718 row are on main, not the server (next deploy, Wed). Dashboard branch `simplify-1108-C` (`030dd40`) rides Thursday's push.
- **#720:** the review plan + runner FROZEN (4 challenge rounds, 71 tests); Sun 11-29 = capture, run, one page.
- **#723 live market breadth (his ask, Today view only):** pulled into the week — design Mon, reference + intraday job Tue-Wed, deploy Wed 21:15 ET on his go, page Thu, live check Fri.
- **Personal:** the Positions treemap pushed (`5efc315`).
- **Week:** the WEEK PLAN section at the top of PLAN.md.

## 2026-11-07 (Sat) CLOSE — (superseded by 11-08 above)

**2026-11-07 (Sat): CLOSE run on his word ("Run close").** (Mirrors the machine-local pickup memory.)

- **Board 18 → 16** (closed #210, #491, #719, #721; opened #721, #722). Server **`359fa1d7`** (deployed today on his "Go": #717 stage 2 + the #719 export). Main `2664e0c2` pushed, CI green all day.
- **Deployed dark:** #717 breakout stage 2 (batched bars on their own one-thread executor, slots by order score hold-only, the missed-by-slots record needing level + volume pace); paper switch read back OFF; D8 met (184 names, 8 requests, 3.1 s). Verify Mon 11-09.
- **Closed:** #719 Market Breadth tab (independent recount matched every count + three themes by hand; his "Breath looks good"); #721 market warning light (Basso's rule on SPY/QQQ, both ON — his phone); #210 (TradingView added a catalyst on 1 of 36 alerts, BSP); #491 (the wall's holds were no-ops or the bounces it stops).
- **His rulings:** close the chat route to /strategy changes (built on the #312 branch) and to /resume, /partialnow, /timestop (pause stays) — built Sun; theme groups lead the breadth tab (#722); dashboard 'compact' = more per screen, side by side.
- **His grades:** first breakout-list sheet + #594 sample 7 recorded (`tests/fixtures/breakout_list_grades.py`, `must_not_trade_charts.py`); the shelf lead held again (0.686; 0.750 over 24).
- **Not merged:** #312 branch `worktree-wf_49d78a27-7cf-1` @ `85b568dc` (3 review rounds + simplify, full suite 13,714) — Sunday's last round rebases it on main first (the simplify merge `331c196c` touched breakout_v1_entry.py). Dashboard branch `simplify-1107-C` (`00ebbbb`, 653 tests) ships with #722's push.
- **Personal (no tasks):** the hedge replay on his account (a standing index hedge would have cost +81% → +43% over 2020-26) → the warning light instead; Positions tile simplification + dollar sizing built together Sunday, mock first.
- **Sunday:** the WEEKEND PLAN section at the top of PLAN.md — #312 last round, #722 + the side-by-side lights, ONE deploy (market-agent → orchestrator → execution) on his go, then his dashboard "push", #314 re-read.

## 2026-11-06 (Fri) CLOSE — (superseded by 11-07 above)

**2026-11-06 (Fri): CLOSE run on his word ("Run close").** (Mirrors the machine-local pickup memory.)

- **Board 18 → 18** (#482 closed on its DONE-WHEN; #720 opened — ONE monthly comprehensive trade review, his ruling). Server **`35c646ff`** (no deploy).
- **Verified live:** #717 breakout stage 1 — Thu 150 + Fri 184 names, both meet EXPECT-STAGE1 (DONE-WHEN met; status stays `deployed` through stage 2).
- **Not closed:** #491 — 10 of 10 nights clean (0 bounces) but its own '≤ 10% holds' bound is breached (24 held vs 74 graduated, partly the same cohorts re-held) → Sun 11-08 diagnosis. #146 — no flag TRIGGERED since 10-12 (a pole-starved tape), reported per its DoD, weekly re-read 11-13. #210 — its n blocker cleared (20 readable rows): the read is owed Sat.
- **His rulings:** buy / stop / partial questions go to ONE periodic review (#720, first Sun 11-29) — no one-off forks; breakout stage 2 slots: HOLD-ONLY, the overflow WAITS for a slot the same session, and every name that broke out but never got a slot is recorded ("track what we miss").
- **#482 read** (pre-registered, blind recount matches): no bracket variant earns a live arm (13 of 13 NOT A CANDIDATE, eras C/D/E never pooled); 4 fills failed replay fidelity (VICR / KOD the two big winners — whole-share sales) → a fairer fidelity test goes into #720.
- **Stage 2 design** (Fable, read-only): `docs/design/717_stage2_design_2026-11-06.md` — build-ready for Saturday (batched minute bars, slots by order score, hold-only, the missed-by-slots record, '/bgrade' line dropped, EXPECT-STAGE2 drafted).
- **#719 breadth:** branch `worktree-wf_10fb8bc3-cd0-1` gained the simplify commit `fe39f895` (still not merged); after Saturday's deploy check the host crontab calls `$APOLLO_DIR/scripts/auto_export_snapshots.sh`.
- **Weekend:** the WEEKEND PLAN section at the top of PLAN.md (Sat: stage 2, his chart session, #719, #210; Sun: #312 demote button, #491 diagnosis). Deploys and the paper switch on his go.

## 2026-11-05 (Thu) CLOSE — (superseded by 11-06 above)

**2026-11-05 (Thu): CLOSE run on his word ("Advisor review then close").** (Mirrors the machine-local pickup memory.)

- **Board 19 → 18** (#718 closed, verified live: CHYM opened $32.05 under its $32.56 gap floor and was skipped with no order; APPN and U unaffected). Server **`35c646ff`** (no deploy).
- **His rulings:** the ORB high stays the OFFICIAL round-lot bar high — odd lots out (APPN: his chart's $56.28 = three odd-lot prints; `docs/setups/magna53_ep.md` 2026-11-05); breakout-list grading moves to CHART SHEETS in chat, not Telegram /bgrade.
- **#717:** the first new-rule breakout list meets EXPECT-STAGE1 (150 names, none under 2.1%, scores on every row, 6.3 s, 0 paper trades; the Telegram top 10 matches the DB, his paste). Fri 11-06's list completes the DONE-WHEN. The EXPECT's '/bgrade shows the top 10' half is moot by his chart-sheet ruling.
- **#491:** night 9 clean (0 bounces); night 10 Fri → the close (quote the DoD; clause 3 'answered by his 10-03 ruling (3), not met literally'; record the trim/hold share once).
- **Detectors-quiet page (flag breaks / HTF shadow silent 15 d):** NOT a detector fault — `flag_break_scan` runs 84/day, all success; the nightly flag board has held 0-3 live-stage names since ~10-07 (6-20 a week Jul-Sep), the same pole-starved tape that put 150 (not ~250) names on the breakout list. It becomes a detector question only if the board stays at 0-3 while breadth recovers.
- **Weekend:** stage 2 (+ the 12-chart grading sheet, the /bgrade line dropped), #719 breadth page + merge (rebase the branch) + deploy on his go, #312 demote button (Sun, orchestrator scope).
- **Capacity:** Fable resets Fri 11-06 8 PM PT — then delete the dated low-capacity memory.

## 2026-11-04 (Wed) CLOSE — (superseded by 11-05 above)

**2026-11-04 (Wed): CLOSE run on his word ("Run close").** (Mirrors the machine-local pickup memory.)

- **Board 19 → 19** (#540 closed as unexercised on his "Go with rec"; #719 opened — a daily Market Breadth tab, his idea). Server **`35c646ff`**: breakout stage 1 + the #706 export SQL DEPLOYED 21:16-21:27 ET (`deploy.sh market-agent` then `deploy.sh execution`, both OK; `breakout_v1_paper` still OFF).
- **Rulings today:** #312 — demotion is HIS one-click Demote / No action on a stats page, never automatic (ADR 0022 §1 amended; build Sun 11-08, orchestrator scope); the four stale tasks — #540 closed, #491 closes Fri after nights 9-10, #644 read → 11-28, #655 item 7 carried by its review.
- **#594:** sample 6 ruled (12 of 12, his three reasons: choppy base, gap into congestion, weak gap under the 200-day); the shelf-distance lead HELD on these fresh labels as pre-registered (0.829, bar 0.65, directional only — `docs/analysis/ep_rank_v2_prereg_2026-11-03.md` RESULT 3).
- **#719 (breadth):** the Apollo export is built, reviewed, fixed and VERIFIED on prod data on branch `worktree-wf_10fb8bc3-cd0-1` (pushed, NOT merged — rebase on main first); the dashboard page is a WIP on portfolio-app2 branch `market-breadth-1104`. Weekend, on his go.
- **Thu 11-05:** after 17:55 ET read the first new-rule breakout list against EXPECT-STAGE1 (PLAN #717). #718 verifies on the first flip-up HIGH that opens below the floor inside the ORB window.
- **Weekend:** stage 2 (Sat), #719 page + merge + deploy, #312 demote button (Sun).
- **Capacity (dated 11-01):** Fable ~5% — Opus cards until the reset Fri 11-06 8 PM PT; he asked to conserve.

## 2026-11-03 (Tue) CLOSE — (superseded by 11-04 above)

**2026-11-03 (Tue): CLOSE run on his word ("run close").** (Mirrors the machine-local pickup memory.)

- **Board 20 → 19** (#706 closed: `/trades` and the dashboard read against the broker on AEHR + his "yes i see it"; skip page one line per ticker). Server **`a638666d`** (no deploy today).
- **Live today:** the first LIVE depth sale (IRON 422, opening-auction sell 79.41, +$16.50) — review done; **#718 FLIPPED ON** (open below the 9% gap floor = skip; his "Ok." + "i auth it", 10:05 ET; SSoT `docs/setups/magna53_ep.md` 2026-11-03); #712's late-bar fix proven (AEHR served at +21.8 s); #312 Step A met on the first busy morning.
- **Studies (all $0, pre-registered, blind-recounted):** the EP alert ranking's decision-grade read FAILS the tail; ranking v2 from his reads FAILS twice (zones cleared 0.67 best; a lead: pullback distance to the shelf 0.688, needs fresh labels); the 09:31 gap re-check retest on live data removes losers (keep); the runner re-cut under #718 — the new rule's own effect is small (14 rows, +3.9R), the existing re-check's Apr-Aug +28R finding sits on #482.
- **Wed 11-04, in order:** send #594 sample 6 (`scripts/probes/_594_sample6_1104/sample6_blind.png`); #624 grading-strictness check; #312 his six 10-15 readings as one table with recs; #718 'on' verify; **21:15 ET deploy ON HIS GO** — stage 1 + #706's export SQL are ON MAIN: `deploy.sh market-agent` FIRST, then `deploy.sh execution`, poll the box; portfolio-app2 `706-open-stats` pushed on his go. **Stage 2 Sat 11-07.** Paper OFF.
- **Capacity (dated 11-01):** Fable ~5% — Opus cards until the reset Fri 11-06 8 PM PT.

## 2026-11-02 (Mon) CLOSE — (superseded by 11-03 above)

**2026-11-02 (Mon): CLOSE run on his word ("Run close").** (This section mirrors the machine-local pickup memory.)

- **Board 20 → 20.** Server **`a638666d`** (12:00 ET deploy, market-agent then execution: the breakout list's 4.26% daily-range floor + 1% pinned gate, the 11-01 simplify, the M&A sweep fix — the floors verified on the 17:55 list; #482's follow-ups verified on the 18:04 run).
- **Breakout v1 (#717):** the first paper buy (MTW) was not a setup by his eye → paper PAUSED (`breakout_v1_paper` OFF; MTW closed +$150). His method (verbatim, `docs/methodology/operator_shared_notes.md` 11-02): the scorecard is Qullamaggie's 269 dated breakout buys + 26 big winners; start with them all on the list and work backwards; gaps and losers go to his eye; never judge a rule by R. The rebuilt spec is SIGNED OFF: `docs/analysis/cb_rebuild_from_qm_trades_2026-11-02.md`.
- **Stage 1 BUILT** on branch `breakout-v2-stage1` (`c9f584a8`; reviewed, all PASS). **Wed 11-04:** drop `d1349b3d` (main already fixed RULING_SESSIONS), rebase on main, merge, deploy 21:15 ET ON HIS GO — `deploy.sh market-agent` first, then `deploy.sh execution`. **Stage 2 Sat 11-07** (execution: the entry job at ~250 names + slots by the order score). Paper stays OFF until he says.
- **#594:** sample 5 ruled outcome-blind; with his long-view re-reads (KOD good, ASPN bad) 8 of 8 match the 20-session result; the next sample needs a longer history + the gap day.
- **Tue 11-03:** #718 / #712 / #706 / #312 wait on an EP-alert morning (0 EP alerts on 11-02).
- **Capacity (dated 11-01):** Fable ~5% — Opus cards until the reset Fri 11-06 8 PM PT.

## 2026-11-01 (Sun) CLOSE — (superseded by 11-02 above)

**2026-11-01 (Sun): CLOSE run on his word ("run close").** (This section mirrors the machine-local pickup memory.)

- **Board 20 → 20.** No closes; #482 re-dated to its verify (Mon 11-02 18:04 ET), #314 to Sun 11-08 (event-gated shadow). **Server `1330bc75`** (#482's three follow-ups deployed on his "deploy").
- **Studies today (all research, no rule changed; results in `docs/setups/consolidation_breakout.md` change log 2026-11-01 and the vault):** breakout v1 paper baseline 2017-24 FAIL (-0.245R a trade); the path-to-his-template grid FAIL in every step — exit C (speed trail, no partial) matches his average win but halves the win rate; the gap is the count of 5R+ winners (his 13.7 vs ours 3.5-4.8 per 100); the spot-check of his 28 biggest buys: 4 on v1's list on his night, 0 matched, and v1's gates look the same on his winners and losers. #314 Qullamaggie ORB-entry short: PASS on the main population, thin.
- **His rulings / notes 11-01** (verbatim in `docs/methodology/operator_shared_notes.md` + vault): study thousands of big winners; catch the REAL big breakouts only; the template is Qullamaggie's low-win-rate, big-winner profile; exits A-D tested; base-stage hypothesis (v1 buys later-stage bases, he buys the first base).
- **Mon 11-02, in order:** (1) #706 skip-morning read BEFORE any deploy; (2) #717 first breakout paper buys; #718 shadow rows; #712 reads; (3) 12:00-13:00 ET ONE batched deploy ON HIS GO — today's simplify (`85932639`, shadow tracker / hour walk, behaviour-neutral) + the monthly-sweep M&A review fix (`24c40190`): `deploy.sh market-agent` then `deploy.sh execution`; (4) after 18:04 ET: #482's verify against `scripts/probes/_482_deploy_1101/pre_deploy_lfc_dump.csv`.
- **Next weekend Sat 11-07 / Sun 11-08 block (on the #717 line; pull forward if capacity allows):** base stage first, then group strength, his 14x exits, his buy point; task A (dating his graded setups) after, if selection is the gap (`scripts/probes/_qm_setup_dating_A_1101/README.md`).
- **Capacity (dated 11-01):** Fable ~5% left — every card on Opus until the weekly reset Fri 11-06 8 PM PT.
- **Ops:** prod reads that RUN a script in the container were refused once by the classifier (a psql read-only query was not); a server minute pull needs his "allow pull" each time; Alpaca maps reused tickers to their current owner — use Polygon (adjusted=false) for raw daily closes.

## 2026-10-31 (Sat) CLOSE — (superseded by 11-01 above)

**2026-10-31 (Sat): CLOSE run on his word ("Run close").** (This section mirrors the machine-local pickup memory.)

- **Board 23 → 20** (closed #704, #711, #714, #715, #716; filed #717 and #718). **Server `193dec08`** (market-agent then execution, DEPLOY OK x2, 0 errors).
- **Deployed Fri-Sat:** #712 (the GKOS opening-bar wait) + breakout v1 PHASE 1 (17:55 ET list + /bgrade) Fri noon; #716 (short /why); #717 breakout v1 PHASE 2 on PAPER (the orh5 buy, the day-low stop, the pp exit; first buys Mon); #718 (skip a flip-up MAGNA53 entry whose 09:30 open is below the gap floor) in SHADOW — the flip to `on` is his.
- **Evening:** advisor review + simplify on Fri-Sat code: #718's 09:31 reads now bounded by asyncpg's own timeout (#621; ≤ 30 s the stage on a stalled Postgres, fail open), breakout v1's name in one constant, live-board tests skip on an empty board (synthetic probes keep the checks running). Skipped by judgment: narrowing the breakout minute job, bounding the fill-stop marker lookup, larger refactors.
- **Mon 11-02 morning, in order:** (1) #706 — read the first skip morning where one ticker is evaluated twice, THE SAME DAY, before any deploy (a deploy wipes container logs); (2) #717 — the breakout entry job ticks 09:35-15:55 ET, paper orders only, capped by the 5 shared paper slots; (3) #718 — the `magna53_open_*` rows per its VERIFY-LIVE (compare the floor against `mi_ep_scan_log.prev_close`); (4) #712 GKOS-fix reads.
- **Sun 11-01 due:** #482 (three follow-ups), #314 (parabolic-short entry study). Optional weekend builds: date his setups across his review streams (PRICE FIRST), the v1 replay 2017-24.
- **His 10-31 rulings** are verbatim in `docs/methodology/operator_shared_notes.md` and the vault. #710 stays blocked on his 10-25 ruling (no reproduction of his trades yet).
- **Ops:** subagent prod reads are refused by the classifier — do prod reads in the main loop; set `git config core.commentChar ";"` once per clone (a conflicted rebase strips `#<task>` subjects).

## 2026-10-29 (Thu) CLOSE — (superseded by 10-31 above)

**2026-10-29 (Thu): CLOSE run on his word.** (This section mirrors the machine-local pickup memory.)

- **Board 21 → 21** (#712 filed, #694 closed). **Server checkout `60f32813`, containers on `d0e44011`-era code (the noon deploy).** main `192de560` on GitHub carries what Fri deploys.
- **LIVE — CLS fix VERIFIED** 16:45 ET (trade 429 unmarked, $272 kept; IRON trailed as before). Deployed noon (execution then market-agent; both print 3).
- **Fri 12:00-13:00 ET deploy (his "Friday"; the 21:15 one missed: the scope guard needed `both`, the classifier refused it, his go came after 22:15):** `bash scripts/deploy.sh both` then `bash scripts/deploy.sh execution`, polling the box. Ships #712 (the GKOS opening-bar wait, 6 tries + 1-s cache poll), breakout v1 PHASE 1 (17:55 list + /bgrade; first list Fri ~17:55 ET in the paper chat) and SONNET_PIN → sonnet-5-5 (no role holds on prod; offline fallback only). Verify: containers print `6 1`; 17:00 stores fund names; 17:55 `breakout_v1_list_run` + the message (EXPECT `docs/setups/consolidation_breakout.md` PHASE 1 BUILT).
- **Breakout v1 PHASE 2 (the paper buy + the pp exit) on branch `breakout-v1-phase2` (worktree `/Users/alvinfung/apollo_bv2`), NOT merged:** his rulings in: true-low re-check a minute after a fill; a third counts only when filled; option (a) for an unfilled +2R third. Pre-merge: the 7 low findings + 3 advisor items (`scripts/probes/_breakout_v1_phase2/low_findings_option_a_review_1029.jsonl` on the branch); one line to him on the ≤5-minute unstopped paper third; then merge + deploy (Fri 21:15 or weekend) for Monday's first paper buy.
- **#711:** its DoD needs an independent recount of step 6 that is not shown — find it or ask him in one line; the breakout task is filed when #711 closes (count flat).
- **His 10-29 rulings (all in his notes + vault):** chart sample 4 blind = all 8 bad; ZCSH = his breakout pattern; ODD 09-08 no setup → the breakdown check (in v1); single-asset funds in the universe; RS pool (a) = every security at $2/$5M; F1 volume pace ≥ 1.2× by minute; the paper cap shared; the three phase-2 mechanics.
- **Also:** GKOS miss in the defect-miss ledger (`magna53_ep.md`), its would-be trade read at 20 sessions under #712; CI cap 25 → 45 min (green on b8583096); #482 hour lane verified (follow-ups weekend, ETA 11-01 [b1]).
- **Weekend:** phase-2 merge if not Fri; A (date his setups across his review streams — PRICE FIRST), C (v1 replay 2017-24), B (#314); the #482 follow-ups.
- **Capacity (dated 10-29):** heavy Opus card use today (~4.3M subagent tokens across four workflows); the weekly reset is Fri 8 PM PT.

## 2026-10-28 (Wed) CLOSE — (superseded by 10-29 above)

**2026-10-28 (Wed): CLOSE run on his word.** (This section mirrors the machine-local pickup memory.)

- **Board 21 → 21.** **Server 52b0a46f; main is AHEAD** with the CLS live trail fix (`da6417a1`, `a541a356`, simplify `a6a0bb23`) and the 10-27 simplify (`7e44b589`) — NOT deployed.
- **LIVE — CLS (trade 429):** marked on its first close for the opening-auction sale because its 10/20-day line sat above the price since entry. His "clear + fix + read": the pending sale cleared on prod (one row; 19:01 placed nothing, verified); stop $272 on. **Thu:** read every open row on both books first (armed or not, `scripts/probes/_cls_1028/`); the #482 hour-lane verify (a defect = say so before deploying); 12:00 ET `bash scripts/deploy.sh execution`, poll the box, then `bash scripts/deploy.sh market-agent`; before 16:45 ET the running apollo-execution must print 3 for the `trail_arm_on_close_above=True` count; after 16:45 verify trade 429 unmarked (EXPECT: `docs/setups/exit_discipline.md` 2026-10-28). Missed noon = HIS call (repeat the one-row clear, or an operator-only anytime deploy).
- **Breakout v1 FINAL (his "Ok"; `docs/setups/consolidation_breakout.md` 2026-10-28):** caught 12 of his 24 dated good setups (14 with two earlier fires), ~4 names a night. **Paper build MOVED to Fri 10-30 (Opus), deploy 21:15 ET; first list Mon 11-02.** Thu: the build spec.
- **#711:** step 7b ran (no style an undirected sort can see; the oracle 300/300); step 7 = one population; step 8 paused on his pivot to near-term rules. Close Fri on its DoD, file breakout v1 paper as its own task. The 2020-08-10 video extracted and dated (`scripts/probes/_qm_0810_review/`); the stream-moment dating defect recorded (vault `database/BUILD.md`), audit Fri.
- **#314:** the 5-year replay ran once (frozen, STEP 0 pulled on the server, re-derived MATCH): CAN'T TELL; not one short ≥ 3R. Paused on his word.
- **Weekend:** A (date his setups across his review streams — PRICE FIRST), C (v1 replay 2017-24), B (#314 his entry/stop + Russo's 1-3 days).
- **Capacity (dated 10-28):** Fable out until Fri 8 PM PT.
- **Open his-call items:** whether the 10/20-day line should count the entry day's own close — not urgent.

## 2026-10-27 (Tue) CLOSE — (superseded by 10-28 above)

**2026-10-27 (Tue): CLOSE run on his word** ("can we finish tmr instead? Let's run advisor review and simplify today's work then wrap"). (This section mirrors the machine-local pickup memory.)

- **Board 21 → 21.** No closes, no new tasks. **Server 52b0a46f** (#482 hour lane deployed 21:27-21:35 ET, market-agent + execution).
- **main is AHEAD with undeployed LIVE changes:** `7e44b589` — the 10-27 simplify (behaviour-neutral; broker/shadow_orb_tracker.py, broker/hour_bar_walk.py, book_geometry_arms.py, scheduler.py). Deploy it AFTER Thu's #482 hour-lane verify — market-agent AND execution, one at a time, polling the box. The deferred simplify items and one possible bug (a late-fill hour row's insert + catch-up update are not one transaction) are on the #482 PLAN line.
- **#711 step 7b — his "B, that was the original ask, no preconceptions, just look at the trades":** prove a stronger sorting method on made-up trades shaped like his before it touches the real ones. Registration `docs/analysis/cb_asis_step7b_power_prereg_2026-10-27.md` frozen (`b605b8ac`, doc_body_7b `cf2ec533`) after two read-only reviews; Re-registration 1 below its marker (`7e44b589`). **The build is UNCOMMITTED in the working tree of the main machine** (`06b_power.py`, `tests/test_asis_power.py`, the `06_groups.py` switches/gates, `tests/test_asis_groups.py`, the printouts, `01_ledger.tsv` +2 shape rows) — the 3 asis test files were 91/91 green at close; backup at `apollo_data/cb702/qm_streams/asis_1026/7b_wip_backup_1027/` (patch + files). The last fix card's edits are applied but UNVERIFIED (the finish workflow was stopped on his word). The next card's prompt is `scripts/probes/_705_asis_1026/7b_cards/3_finish_prompt.md` (with the build prompt and every review finding beside it).
- **No method has touched his real trades** — the gates refused both of the builder's attempts.
- **Wed 10-28:** run the finish card (Fable) → one Opus adversarial check → commit the build → pins below the 7b marker (and the rebuilt 06_groups.py + its dry run below the STEP-7 marker) → `06b_power.py --power` (~1.2 h; leave the CPU alone) → the real run once (§7.1) → read. Also #314 replay build + its free Polygon/EDGAR pull; 16:50 ET the #482 hour lane's first run; evening #491 night 3.
- **Thu 10-29:** #482 hour-lane VERIFY-LIVE (EXPECT in `docs/setups/magna53_ep.md`; baseline `scripts/probes/_eve_1027/baseline_482_hour.out`), then the simplify deploy. **Fri 10-30:** #711 report; #687 / #695 / #704 / #706 / #655 reads.
- **Vault:** his B note ingested; `tests/711_as_is_day_check.md` and `tests/711_grouping_first_read.md` written.
- **Capacity (dated 10-27):** the session limit hit ~21:31 PT (reset 21:40); expires at the Fri 10-30 8 PM PT weekly reset.
- **Open his-call items: none.**

## 2026-10-26 (Mon) CLOSE — (superseded by 10-27 above)

**2026-10-26 (Mon): CLOSE run on his word.** (This section mirrors the machine-local pickup memory.) Capacity RESET by him ~13:40 PT — full on every model.

- **Board 22 → 21** (#701 the M&A filter watches CLOSED — the coil board's buyout hold fired correctly on its first real case, SYNA, a signed $123 cash target; the never-fired EP re-grade carried by the tripwire `mna_release_merit_grade_first_fire_701`; #705 CLOSED on its DoD — scaffold, the A+ read's verdict, the pp/A rows on all 571 first-night fills; its recorder forward checks carried into the review `consolidation_breakout_forward_read`; **#711 FILED** = his trades as they are, steps 6-8). **Server 738320a2** (market-agent 12:52 ET + execution 21:16 ET: the #482 book arms).
- **#705 reads, all done today:** the context-rules read (frozen `7c3ff0ae`, run `c7ecdd6d`, recount 27/27 `2431fffd`): NO CONTEXT GAIN — a 2020 map does not carry to 2021-22. His reaction: be certain of the goal first; his 8 steps (`docs/methodology/operator_shared_notes.md` L2608-2616): reverse-engineer his trades AS THEY ARE, no rule list until step 8; his streams are the reference; "he doesn't buy premarket".
- **#711 (his trades as they are)** — `docs/analysis/cb_asis_reconstruction_prereg_2026-10-26.md`, frozen (doc_body `2b330f04`): step 5 run + re-run 1 with the free minute pull (1,366 of 1,721 stock-days; buys 70% → 89% minute coverage); step 6a caption pass; first reader agreement 67% (below 80%) → wording fixed → fresh-150 re-test PASSED 80.7% (price 87.2%); the 434 priced statements re-labelled under v2 → **102 of his own priced statements feed R1**. Disclosed: the first readers shared a scratch folder (re-read in private folders). NEXT: build `03_check.py` + `04_band.py` (Fable build, Opus review) → pins → R1 → to him.
- **Live verifies tonight (all clean):** #482 night one (17 fill_facts rows, PENG +4.35, 195 old rows hash-equal; expected dead-column flags fired once before the first write); the pp recorder's first night (571 fills, 0 errors); #491 night 1 of 10 (0 bounces, the wall fired twice).
- **Committed, NOT deployed — Tue 10-27 12:00 ET market-agent** (execution only if the scope guard asks): the pp recorder tidy-ups (`4550681d`) + the #482 simplify (behaviour-neutral, golden byte-equal). #482's night two (18:04 ET) reads the refactored code — its checks unchanged.
- **CI** was red from `7dfa483e` (15 rule-mix lock tests need the local data) until `ecace282` (skip guard) — green now. Lesson saved: read CI after pushing; the pre-push hook runs where the data lives.
- **Week plan (his "Ok plan"; PLAN.md §WEEK PLAN):** Tue — deploy; #482 add-on (first-hour entry on every ORB alert) moved to Tue on his word; #655 RH read; evening verifies. Wed — #711 check code; #314 replay build + its free data pull (in his "Ok plan"). Thu — R1 runs → to him. Fri — step-6 report + step-7 plan; #314 run; #687/#695/#704/#706 reads.
- **Open his-call items: none.**

## 2026-10-25 (Sun) CLOSE — (superseded by 10-26 above)

**2026-10-25 (Sun): CLOSE run on his word.** (This section mirrors the machine-local pickup memory.)

- **Board 22 → 22** (#709 vault phases 2-3 CLOSED; #710 the one combined sealed 2025-26 test FILED, blocked). **Server 9a8d869e** (deployed tonight: market-agent then execution, healthy — the #705 (c) pp shadow recorder).
- **#705 (his option 1, then his rule-mix note):**
  - Intraday layer (frozen `3dbd2b72`, one check, recount all-match): ENTER FAIL (30-minute high 45% vs bar 50%; ANY of his three opening-range highs 63% vs 30% random, beside), STOP INCONCLUSIVE, EXIT FAIL (the 60-minute 20-EMA exit −0.03 of the gap on dated 2021-22).
  - His note: *"there's no 100% had rule, there's rules and discretion, so best to to categorize them e.g. 20% rule X, 34% rule Y"* → the RULE-MIX inventory registered (`docs/analysis/cb_rule_mix_prereg_2026-10-25.md`, reviewed + fixed); its module build is Fable work.
  - His ruling "1": the sealed 2025-26 data stays unspent; the RS-alone read left #705's DoD → #710.
  - #705 is `in_progress`, ETA Sat 10-31 at [b2] (his "Ok"). Closes on the pp recorder's first live fill (Mon 10-26 17:48 ET likely: the breakout shadow records ~545-868 fills a day).
- **Uncommitted at CLOSE:** the 2017-21 breakout re-run build (B1-B9; `scripts/probes/_cb_backtest/v2_*.py`, `_705_rerun_v2_1023/v2_*`, runner.py / 02_build_paths.py / 04_relaunch.sh edits, tests) — its Opus fix stage FINISHED after CLOSE (14 findings fixed; 285 tests, golden 21/21, old-file parity 17/17), but the commit is REFUSED by the source-pin gate: 4 tests in `tests/test_cb_v2_rerun.py` (l.292, 478, 790, 1069) assert on source text. Mon: rewrite them to test behaviour, commit; then freeze → run once → recount (`docs/analysis/cb_2017_21_rerun_v2_prereg_2026-10-25.md`).
- **Recorder follow-ups:** four small simplify cleanups to apply after that commit; the structural duplicate (the pp step / SQL copy the registered step's) deferred until after the first live read.
- **#314:** the nightly shadow row ran every market night, no climax yet (next verify 11-01); the replay plan round 4 on the corrected file is registered — its build is Fable work.
- **Capacity:** Fable's weekly allowance is used up; he will reset "in the next few days once we exhaust opus capacity". Fable queue after the reset: the rule-mix build, the #314 replay build.
- **Mon 10-26:** the 6 verifies (#491, #655, #694, #701, #706, #312); the pp recorder's first live read after the 17:48 ET job (SQL check + re-walk of the first 3 minute fills); the breakout re-run build commit.
- **Open his-call items: none.**

## 2026-10-24 (Sat) CLOSE — (superseded by 10-25 above)

**2026-10-24 (Sat): CLOSE run on his word.** (This section mirrors the machine-local pickup memory.)

- **Board 22 → 22. Server 66a44047** (deployed today, `both` + `execution`: the Opus fallback pin, the judge-eval gate, the #491 U2 promotion wall). Nothing undeployed that a service runs.
- **#705 — his trades are now known:** his 'A - Positions' watchlist on every stream frame = his holdings (verified 10-24). Holdings replay (frozen, recounted 13/13): **his bar PASSES** — +264% vs QQQ +27% (2020-01..2022-06), alpha t 2.31; the pass rests on the biggest winners.
  - His exits study (frozen, checked once): FAIL — no exit rule written from his words reproduces his exits (2.94× vs ours 1.33× on 2021-22).
  - **Reverse-engineering his rules** (his ask; registered `1e19a959`, frozen `1aea0959`, check `2cbc9a84`, recount all-match; `docs/analysis/cb_reverse_engineer_his_rules_prereg_2026-10-24.md` §RESULT): SELECT PASS (ADR20 ≥ 4.26%, not down > 5.8% over 60 sessions, a 52-week high within 233 sessions — 65% of his unseen buys at a 19% pool rate); ENTER FAIL; STOP INCONCLUSIVE; EXIT VOID; caption joins 12/20 (gate 70%; rests on two split calls).
  - **His ruling 10-24: "let's continue with option 1 tmr"** — register the intraday layer from his own words (1-minute and 30-minute opening-range highs to enter; 60-minute lows to stop; the 60-minute 20-EMA to exit) BEFORE the sealed 2025-26 test. #705 rebumped once to 10-25 ([b1]; its one free bump is spent).
  - Carried prerequisites: 2021-22 brackets are not a virgin check set for new entry levels (2019 + 2023 are untouched); any module the sealed test reuses must fix the era-B calendar index (the recount's finding).
- **Data:** buy-day minutes for the reverse-engineering read in `apollo_data/cb702/minutes_rev_1024/` (1,302 ok, 20 empty; fetched in apollo-execution with his OK; server temp files removed).
- **Vault** (`~/trading_vault`, private a5fung/trading-vault): tests pages for the holdings replay, the exits study and the reverse-engineering read; his 10-24 notes re-ingested.
- **Sun 10-25 (build slot):** #705 intraday-layer registration (Fable design → Opus review → fits → freeze → one check → recount); #314 parabolic replay round 3 on v2 (Fable); the data-corrected 2017–21 runner reads; #709 vault phases 2–3. Stagger heavy cards (the 5-hour cap).
- **Open his-call items: none** (`operator_asks.py` prints none; option 1 is ruled).

## 2026-10-23 (Fri) CLOSE — (superseded by 10-24 above)

**2026-10-23 (Fri): CLOSE run on his word.** (This section mirrors the machine-local pickup memory.)

- **Board 22 → 22. Server 0d78e80c.** Undeployed on main: the Opus fallback pin → opus-5-5 + the judge-eval gate accepting the evaluated model (CLAUDE.md 10-23 entry). Weekend deploys are unrestricted; deploy one service at a time and poll the box.
- **Data:** the rebuilt 2017–21 file `apollo_data/cb702_pre_v2/` (delisted refetch + dedupe + types) clears every file-only gate check; `cb702_pre` is untouched (pinned). Minute trees complete for it; EP-day minutes in `cb702/minutes_ep_1023/`.
- **#705 — his frame now (operator notes 10-23):** Qullamaggie's three setups are proven profitable (audited); a replay that misses it = OUR implementation defect, never "no edge". North star = a trading brain that trades them profitably; his database is the starting point. [[qullamaggie-setups-are-proven-profitable]] [[rebuild-qullamaggies-setup-database]]
  - Track A fit (frozen): FAIL — cap of 6/week on every crossing was a 98% cut; base depth encoded backwards.
  - Qullamaggie replay (frozen, run once, recounted): his 236 calls under his rules 1.85× 2017–21 (2020 +48%, 2021 +25%), beating 99.5% of same-day pick sets; verdict EXECUTION / data.
  - Execution-fix replay (frozen, recounted 50/50): fixes as written made it worse except the 30% cap (2.04×); verdict NEXT GAPS: structural stop, adds/pyramiding, exit timing, market exposure, EPs, parabolic shorts.
  - EP prep: 26 of his 294 unmatched buy calls sit on an EP gap day; EPs are bought at the gap-day ORH (his correction — a stream label dates the TALK, not the buy).
  - The sealed 2025–26 combined test is ON HOLD until an execution model reproduces his calls.
- **#491:** the 15-night test failed its cohort goal; U2 fix drafted in worktree `.claude/worktrees/wf_2f1dda4d-9e8-2` (16 tests) — Sat: Opus review, merge, deploy `both` + `execution`, file its EXPECT block.
- **Sat 10-24:** #491 U2 ship; #705 replay round 3 (the named next gaps, pre-registered from his words) + the EP replay registration. **Sun 10-25:** #314 parabolic replay round 3 on v2; the data-corrected repeat of the 2017–21 runner reads; #707 vault plan for him.
- **Open his-call items: none to raise.** The AMRX 30% fork sits on #705 — do not re-raise.

## 1. THE transition fact — what does and does NOT cross machines

| Surface | Location | Crosses to laptop? |
|---|---|---|
| **CLAUDE.md** (rules, protocol, THE LINE, schedules, architecture) | repo root | ✅ via `git pull` |
| **PLAN.md** (every task: project · ETA · status · detail — the SoT) | repo root | ✅ via `git pull` |
| **docs/decisions/** (ADRs 0011–0024, all signed) · **docs/roadmap/** | repo | ✅ via `git pull` |
| **This file (docs/HANDOFF.md)** — the in-flight "where we are" | repo | ✅ via `git pull` |
| **The pickup + MEMORY.md + ~40 feedback/project memories** | `~/.claude/projects/.../memory/` | ❌ **machine-local — NOT on the laptop** |

**So on the laptop, the load-bearing rules (CLAUDE.md) and all tasks (PLAN.md) and all design
(ADRs) ARE present. What's missing is the accumulated memory files.** §4 backstops the most
load-bearing of those; the rest is nuance the signed ADRs + PLAN.md task detail already carry.

## 2. Laptop OPEN ritual (do this first, every session)
1. `git pull origin main`
2. `python scripts/operator_now.py` (you're **PDT**; harness clock is UTC — never trust it for dates)
3. `python scripts/check_plan.py --today` → the day's plan (this reads PLAN.md, the SoT — works fine on the laptop)
4. ⛔ **`python scripts/operator_asks.py` — NEVER assemble "what waits on you" by hand.** If an
   item is not in that output it is NOT open: do not raise it, do not "just check". (Added here
   2026-09-08, the same day it became an OPEN step in CLAUDE.md — a laptop session following the
   old four-step list would hand-assemble the ask list, which is the exact failure it prevents.)
5. **Read THIS file (the LAST dated section) for in-flight context** (it replaces the machine-local
   pickup you won't have)
6. State the day's plan before reacting.

CLOSE ritual is unchanged (reconcile PLAN.md → `check_plan.py` must pass → commit+push). Your
laptop sessions build their OWN local memory as you go; PLAN.md (synced) stays the source of truth,
so when the operator returns to the desktop, `check_plan --today` off PLAN.md gives the true state
(the desktop's week-old pickup self-heals via PLAN.md).

## 3. WHERE WE ARE (as of 2026-08-07 PT — the silent-failure week)

**Board 83.** Everything pushed to `main`, clean tree, suite **4628** green, deployed + verified in
ALL THREE containers (market-agent · orchestrator · execution). Authoritative in-flight state is
always **PLAN.md** (`python scripts/check_plan.py --today`) + the desktop pickup memory; this
section is the laptop's backstop.

**THE WEEK IN ONE LINE:** a model tier bump (sonnet-4-6 → sonnet-5) broke EP grading silently for
two days, the operator found it by noticing there were no alerts during earnings season, and the
whole class got closed on 08-07 evening. **Money impact of the entire cluster: $0, measured** — the
three corrupted grades all ended $0 (two skipped out-of-ORB, one order never filled), and Friday's
three real losses were graded HIGH by the baseline rule before the judge ran.

**WHAT SHIPPED 08-07 (all deployed, NONE yet exercised by a real run):**
- `api_usage.stop_reason` on every LLM call, both containers → truncation is now SELF-REPORTING
  instead of inferred. A 17:52 ET check Telegrams any truncating caller AND any caller whose
  stop_reason is always NULL (a missed call site announces itself).
- Ceilings raised: `theme_synthesis` + `theme_discovery` 4000→8000, `ep_grade_judge` 500→1500,
  `ep_catalyst_grade` 300→1500. Cost of all of it: **+$0.11/day**.
- A truncated judge verdict is now DISCARDED, not half-read into a grade (ADR 0011 addendum).
- `shared/llm_response.py` — ONE canonical response reader; all 10 positional `content[0]` sites
  routed through it, with a test that blocks any new one.
- Cost: Perplexity same-run dedupe (it is 22.7% of the bill, the largest line, bigger than any
  Claude caller) + sonnet-5 was priced 50% too high (8% of the bill was accounting error, not spend).

**⚠ MONDAY 2026-08-10 = a SIX-ITEM VERIFY on #544.** Nothing above has run for real. The two that
matter most: (a) `theme_synthesis` at-cap % must FALL from 60% at the new ceiling — **if it does
NOT, the cap was never the constraint** and the fix is bounding the cohort count, not raising
again; (b) the 17:52 truncation check's FIRST real firing. Full list on the #544 PLAN line.
⚠ When it flags a caller with a tiny ceiling, do NOT just add it to `_TRUNC_BY_DESIGN` — confirm
that ceiling is intentional first. Every cap raised Friday was one someone thought was fine.

**BLOCKED ON THE OPERATOR — one fork, and it is the only thing stopping a whole lane:** **#494**
(market strength map) is now `blocked` [b3]. NOT waiting on work — design doc, inventory and gaps
are done. Waiting on ONE ruling: how to mix asset-level strength (gold, BTC, oil) with its equity
expression (miners, MSTR/COIN, E&Ps), which move together. SEPARATE layers / UNIFIED frame /
**HYBRID complex (leading candidate)**. #493 and #492-B cannot be sequenced until he calls it.
**SCHEDULED SAT 2026-08-08** (his call) — pulled in from 08-14. Data availability pre-answered:
all 20 asset-class ETF proxies (GLD/SLV/GDX/USO/XLE/CPER/URA/TLT/UUP…) already carry 279 bars in
`mi_daily_closes`, so the hybrid complex is buildable with NO new data source.

**STILL OPEN on #543 (ETA 08-11):** failed extractions are still CACHED as results (the bug that
made Friday's first fix inert) · the cost watchdog still mislabels a price-per-call rise as a retry
loop · the deferred deep fix — make a forgotten `stop_reason` IMPOSSIBLE rather than detected
(22 call sites, both containers; not done at midnight on live telemetry).

**COST BASELINE to measure against —** 7 days to 08-07, **$22.30**: perplexity_news_search $5.08
(22.7%) · judge_robustness_eval $3.66 (an EVAL, not production — next lever, unexamined) ·
catalyst_metrics_extractor $2.83 · ep_catalyst_grade $2.67 · ep_grade_judge $1.87 · theme_discovery
$1.85. **Friday's 114 Perplexity searches is the before-number** for the dedupe.

**LIVE-MONEY NOTES:** ask-aware entry went live 08-07 (#541, operator-signed). Friday's 3 losses
(TEAM −$23.94 · NET −$15.39 · FIGS −$6.84) were all BULL-tape entries — `exit_tune_bull_regime_read`
is now **3 of 8, not 0**; the "zero bull trades" claim was corrected 08-07 and must not be repeated.

*(v1.0 was DECLARED 2026-07-24 — operator signed §8 of `docs/roadmap/v1-closeout-productization.md`,
all 8 FL gates green, #418/#425 closed; the board is the #419 Phase-2 program. The 7/23-24 deploy
notes below are superseded but kept for continuity.)*


### (historical) CLOSE 2026-07-13 evening PDT — the M1-d reframe + coverage-loop day

**Today (a marathon, 25 commits, all pushed):** M1-d composite-authority wire-in built DARK + Opus-verified
vs the diff + deployed (T2c drift-band now ACCRUING — first samples 16:15 ET 7/13) · M1-b regrade ran ($5) ·
the EP↔theme coverage-loop investigation → **S1-S3 shadow instrumentation built + deployed DARK (#467)** ·
/simplify pass on it (silent-failure `_error` rename + SQL dedup + reuse; 1 false-positive reverted) · all
4 overdue data-gated reviews ran + dispositioned + deployed · 2 API-failure alerts triaged (both non-issues —
Perplexity self-recovered, FMP 402 was my own probe). Board **112** (≤113 baseline, 0 overdue).

**⚠ THE M1-d REFRAME (most important for the 7/18 sitting):** the theme boost is RARE on MODERATE
(~few/quarter), UN-EVIDENCEABLE from history (MODERATE was never instrumented until S1 today), and largely
REDUNDANT (hot-theme EP names already grade HIGH, ~16:1). So **7/18 M1-d = a KEEP/SHELVE call, NOT a
mechanical flip** — wire-in stays dark; the coverage-loop (#467) is the bigger theme-axis lever. Evidence:
docs/analysis/{m1b_regrade,m1_htf_readiness,ep_theme_coverage_loop_design,theme_membership_investigation}_2026-07-13.md.

**Coverage-loop verify-lives (#1 forward item, #467 in_progress):** deployed DARK; coverage_probe job
registered + ran clean 17:55 ET (0 rows — today was a 0-alert market). On the NEXT ACTIVE MARKET DAY verify
(a) coverage_probe writes mi_coverage_probe rows, (b) S1 writes MODERATE rows to mi_theme_axis_shadow → then
#467 completes. Safety: source='coverage_probe' is carved OUT of auto-promote (2 walls, pinned).

**Review dispositions (data_gated_reviews.yaml, deployed):**
- #1 conviction_floor: NO-GO (16% label < 35% bar) → operator confirm close.
- #2 stop_too_wide: CORRECTED read via canonical mi_ep_missed_outcomes → ~break-even, N=5<10, leans keep-as-is;
  7 rejections unpopulated (missed-outcomes lag — WATCH). Re-date 8/8; realized-R decision = operator's.
- #3 yoy-missing (7/27): 149→94 real cohort; recoverability PROVEN (yfinance has it). NEXT = build+test a
  yfinance q-rev+prior-year fallback in the catalyst extractor — a GRADE-INPUT change → operator-aware + backtest.
- #4 catalyst_discovery: gate MET → big-rock C2/C3 build (ADR 0006), own session, 8/15.

**Open threads (all in PLAN.md):**
1. Coverage-loop verify-lives — next active market day (#467).
2. M1-d keep/shelve at the 7/18 sitting (reframed above); #335 note updated.
3. #3 yfinance fallback (7/27, grade-input → operator-aware + backtest).
4. WATCH: mi_ep_missed_outcomes population lag (#2); FMP per-symbol 402 (CHTR/SMPL — minor, feeds #3).
   NOTE: probing prod API helpers (`_fmp_get`) fires operator alerts — use raw calls or flag first.

## 4. Critical operating rules the laptop won't have in memory (backstop — most are also in CLAUDE.md)

- **THE LINE** (CLAUDE.md, absolute): NEVER on your own authority change/disable any strategy, sell/entry
  discipline, sizing, target, safeguard, or anything touching real money / live trade state. In doubt: STOP + ask.
- **Deploys need EXPLICIT operator authorization each time.** Not standing.
- **`deploy.sh both` does NOT recreate `apollo-execution`** — broker/ (order_manager, trade_stream,
  live_tracker, alpaca_client) needs a SECOND `deploy.sh execution`. Verify `docker ps` shows
  apollo-execution "Up <seconds>" after. (The scope guard warns, but confirm.)
- **No `docker exec python -c` for trade-state MUTATION.** Read-only SELECTs are fine. Mutations go through
  a COMMITTED, reviewed, DRY-RUN-first script (see scripts/probes/reap_stale_pending_confirmation.py and
  scripts/probes/fix_double_encoded_exits_287.py as the pattern) — never inline.
- **Max 1 rebump; UNBLOCK+SHIP, not re-date** (CLAUDE.md). A due task → work it, don't roll the date.
- **Never invent a `/command`** — grep `channels/telegram.py` first; a command needs handler + dispatch +
  BotCommand registration in the same commit or it's invisible.
- **Established setups (EP/9M/HTF) → use the PRIMARY methodology definition**; don't invent variants.
- **Timezones**: operator = PDT · harness "today" = UTC (never use for operator dates) · market code = ET.
- **Concise** — no essays; a decision = the fork + a 1-line rec. Never mention session length / ending.
- **`advisor` is Opus-only** — works on Opus 4.8 (the default), fails on Fable-5 as main model.
- **Model split** (operator): Fable = design/review to execution depth · Sonnet = card execution · Opus =
  main-loop verify/deploy/review. Fable window = this weekend (Block 3 DONE Sat; Sun 7/13 = the
  Lane-1 sitting #459 + Block 4 #462); after Sunday Fable is unavailable for a while — the Block-4
  card builds + everything else run Opus/Sonnet.
- **jsonb double-encode class**: the pool codec auto-`json.dumps` every jsonb param — NEVER pre-`json.dumps`
  a jsonb value (double-encodes to a string). Pass the plain object; keep the `::jsonb` cast. (#177/#287/#412.)

---
*Keep this file's §3 roughly current if you do a long stint on the laptop; but PLAN.md is always the
authoritative task state. When the operator is back on the desktop, the machine-local memory resumes.*

---

## 2026-08-16 (PT) — RESUME POINT: the EP weekend, and what is open

**Board 79 · tree clean · everything pushed · no CLOSE run.** Full detail:
`docs/roadmap/ep_profitability_program.md` (2026-08-15/16 sections) and
`docs/methodology/structure_model.md`.

### Immediate next step — a broken filter, fix before quoting numbers
The market-wide "winners we never alerted on" scan is **contaminated by leveraged ETFs** (SOXL,
YINN, KORU, MULL, MVLL, QCML, MUU, RVI, VCX). The attempted fix — requiring a non-null `sector` +
`market_cap` in `mi_stock_scores` — **does not work** (sector is stored only for the top ~300 by
rank, so it matched nothing). Find a real discriminator and re-run; until then the "141 of 149
addressable miss" is an ETF-contaminated upper bound.

### Two operator forks, both with volatility-normalised evidence
1. **The extension filter** — the cohort it cuts is worse at the median (1.74× vs 2.32× MFE/ADR) and
   better in the tail (10.1% vs 3.7% reach ≥12×ADR).
2. **The intraday stop** — over 60 days on the traded cohort: live −6.0R · no intraday stop +36.8R
   (unbounded intraday risk) · re-entry ×2 +7.5R (worst case −2R). Holding longer alone does nothing.
3. Added 08-16 — **re-check the gap floor later in the morning** (78% of tradeable missed winners
   that opened <10% crossed 10% intraday — a ceiling, not a yield) and the **liquidity/volatility
   gates** (our alerts 5.5% ADR / ~$200M; the missed winners 9.9% / $106M).

### The three findings that govern all future analysis here
- **Our score separates nothing** — 66.8 vs 65.9 on n=3,292; `game_changer` is *less* common among
  winners.
- **Raw-percentage outcomes are volatility in disguise** — price, gap and the structure verdict all
  lose their effect or reverse once divided by ADR. Re-read anything measured in raw %.
- **Extension is the one signal that survives normalising** — and our structure verdict runs
  backwards to it.

### Monday verify-live
`profit_take_oco` is OFF (operator flips). Then the first live +2R carve-out as an OCO · the 16:22 ET
alert-day path job · the first `db_growth_check` row · EROC appearing in `mi_ep_missed_outcomes` ·
consolidation entry days now getting minute bars.

⚠ Subagent cap hit (200/200) — set `CLAUDE_CODE_MAX_SUBAGENTS_PER_SESSION` before the next launch.

---

## 2026-08-16 (PT) — 🔴 RESUME HERE: an operator-SIGNED money change is half-built in the tree

**Board 79 · everything else committed and deployed · two agents were still running when the session
ended, and their work is UNCOMMITTED IN THE WORKING TREE.**

### 🛑 FIRST THING ON RESUME — verify before you commit or deploy anything

**The operator SIGNED OFF (2026-08-16, "ok let's go for it") on a live stop + sizing change:**

1. Protective stop moves from the ORB low to **`entry − 2R`** where `R = entry − ORB_low`
   (i.e. `2 × ORB_low − entry`). The ORB low still DEFINES R; it is no longer the exit.
2. **Position size halves** so dollar risk is unchanged — ⚠ **check whether the sizing formula
   already does this automatically** (shares = risk_budget ÷ stop distance). Halving twice would
   QUARTER the position.
3. 🔴 **THE PROFIT TARGET MUST NOT MOVE** — 1/3 still comes off at the ORIGINAL `entry + 2 × (entry −
   ORB_low)` price. If `scan_profit_triggers` reads the NEW stop distance the target silently drifts
   to +4R, which was never tested. **This is the primary correctness risk of the whole change.**
4. Breakeven-after-partial and the SMA trail are UNCHANGED.

**Evidence (do not re-derive):** matched 43 reconstructed HIGH trades at EQUAL dollar risk — live
ORB-low stop **SUM −6.0, median −1.00**; 2R stop at half size **SUM +11.4, median +0.33**. 3R gave
+12.2 sum but a lower median and max, so 2R was chosen. Limits: one regime (April–May), reconstructed
not lived, slippage unmodelled, no out-of-sample until the shadow accrues.

▶ **It needs: SSoT updates in `magna53_ep.md` + `exit_discipline.md`, a CHANGE_PROCESS log entry with
the reversion flag, mutation-proven tests, the full suite, and BOTH deploy scopes.** Verify all of it
yourself — this is real money.

### Also uncommitted: the alert-rank shadow

A second recorder (`mi_alert_rank_shadow`) was being built to log the selection ranking beside every
alert — BOTH the EOD version (as tested) and an as-of-09:45 version, because **the tested tightness
feature uses the full day's range and is NOT knowable at 09:45.** Plus intraday variants:
ORB-range÷ATR (the live `stop_too_wide` ratio, recorded even for rejects), ORB-range÷ADR,
close-position-in-range, and bar contraction.

### Shipped and deployed today
- **`mi_exit_path_shadow`** — records every live position's daily path so any exit rule scores
  offline later. Review gated at **20 closed positions (~early October)**, filed in
  `data_gated_reviews.yaml` as `exit_path_shadow_first_read`.
- **Detector-liveness alarm** (#543) — 2 tables confirmed dark (anticipation lifecycle 61d,
  undercut-rally 59d).
- Consolidation entry days joined the minute-path capture.

### The findings that matter (full account: `ep_profitability_program.md` §0b synthesis)
- **Ranking rule, 2.5× lift:** rank by smaller gap + tighter EP day + less extension → top quartile
  holds **16 of the 26** tradeable ≥10R winners. ⚠ No out-of-sample exists yet.
- **Intraday:** opening-range TIGHTNESS does not predict; **close-position-in-range does** (top 30%
  of the ORB → 17% reach 8×ADR vs 6.8%).
- **Expectedness axis is buildable** from stored 8-K text, no LLM: unscheduled 11.6% vs scheduled
  3.8% reach 8×ADR. Candidate, not finding.
- **Nulls indict our ENCODING, not the concepts** (his correction) — the catalyst explains the gap,
  so its explanatory content is already priced in.

---

## 2026-08-29 (Sat) — 🔴 RESUME HERE. Everything below this line supersedes the older sections.

**State: clean.** Tree clean, all pushed (`0af5142d`), plan gate green at **82 open**, suite
**6550 passed / 7 skipped**. Nothing half-built, nothing awaiting deploy.

### The one number that matters

**EP is roughly break-even, and we find the outliers but do not hold them.**
`docs/analysis/ep_backtest_run1_2026-08-29.md` — the first backtest built under TODAY's rules
from raw bars rather than replayed off stale trade rows. n=194: mean **+0.14R**, median
**+0.33R**, win 55%. **Of 106 trades that hit the +2R partial, 82 gave the runner all the way
back to breakeven** and finished at exactly +0.33R; 24 ran further (median +1.98R).

⚠ The operator corrected the framing and was right: EP *is* an outlier strategy, so
outlier-dependence is not a weakness. The finding is that we do not HOLD them — an exit
question, not a selection one.

`docs/analysis/runner_rule_sweep_2026-08-29.md`: every looser runner rule earns more on the mean
(hold-20 +0.36R vs control +0.14R) **but the median flips negative and nothing separates at
95%.** Decision: **do not change it, collect and re-review.** Registered as
`runner_rule_sweep_recut` in `data_gated_reviews.yaml`, firing on 40 more closed trades **or any
single safeguard transition** — the second arm is his "review as needed", because a rules change
makes a read stale rather than thin.

### Shipped and deployed 08-29

| # | what |
|---|---|
| **#605** | only 12% of scanned candidates carried a score/catalyst grade, so no gate could be re-asked. **19 new `mi_ep_scan_log` columns (23→42)**, below-floor capture, **bar capture now scan-log-driven at 8%** (below the 9% live floor deliberately), guard test fails if a scoring input ships unlogged. **Monday's first scan populates it — verify.** |
| **#597** | a vanished broker position no longer books a wrong P&L — broker truth, or the row stays open and loud. Never fabricates a fill price. |
| **#595** | 60% of "missed winners" were never setups. Fixed + 2,397 rows backfilled. |
| **extension cap** | reverted 75%→50%, operator-signed; both re-open triggers watched nightly. |
| **bars** | 1.1M minute bars backfilled — ORB coverage on the backtest population 14% → **97%**. |

### Standing artifacts written 08-29 — use them

- **`docs/methodology/analysis_standard.md`** — how analysis is done here, with a catalogue of 13
  real failures. **Pre-commit Gate 6** enforces the decidable parts. **§2 (the population IS the
  analysis) is the one that matters** — population errors, not arithmetic, caused every
  retraction.
- **28-word cap on operator messages** (`scripts/report_format_gate.py`). Tables, code and quotes
  are exempt — put the numbers there.
- `docs/analysis/482_geometry_counterfactual_2026-08-29.md` is **RETRACTED**. Do not cite it.

### Next

**#327** — post-day-1 re-entry, queued as a fast-follow and now unblocked: the backtest
population and the `scripts/probes/_bt_replay.py` harness both exist. **The real work is defining
"base" and "reclaimed pivot" precisely enough to detect from minute bars, BEFORE any replay.**
His framing: an opening range is a day-1 construct, so a delayed entry should reference a base or
a reclaimed pivot — day 2, 3 or later.

⚠ #327's own +2.00R finding is stale on both counts — deprecated 9M cohort, and it predates six
August rule changes. A hypothesis to re-test, not a result to build on.

Also open: #533, #516, #504, #331, #335, #488, #486, #482.

### Rules that bit hardest on 08-29

- **Replay raw bars, never old trade rows.** The system changes weekly; a trade row is the output
  of the rules live that day. Population AND outcomes are era-stamped.
- **Dead strategies are not evidence.** Check `mi_strategies.enabled/phase` first — `9m_day2`,
  `fishhook_v3`, `flag_continuation` are deprecated.
- **Expectancy, not win rate.** And know what the column IS — `fwd_5d_pct` is maximum favourable
  excursion, positive on nearly every row.
- **Retract, do not patch a fourth time.** If the defect is in the population, no re-run fixes it.

---

## 2026-08-30 (Sun) — 🔴 RESUME HERE. Supersedes everything above.

**State: clean.** `17142280`, pushed, 82 open, suite 6583, **drift zero**.

### 🗂 Start at `docs/SSoT.md`
For any topic it names the ONE file that owns it. Pointers only. Gated by
`tests/test_ssot_router_complete.py`. `docs/analysis/**` and `docs/design/**` are findings,
**never owners**.

### 🔴 The lesson of 2026-08-29 — do this before any analysis
**Run `scripts/live_rules.py` and hand its output as a file path to every card.** It prints what
is ACTUALLY live, from code and prod, never from prose. Three analyses ran that day against
remembered state and were wasted — one attributed 22 of 55 missed EPs to a shortlist ranking
deleted on 08-22; the EP doc had quoted a 75% extension cap for a day after the revert. Now
`docs/methodology/analysis_standard.md` §3b, plus a pre-push warning and a nightly 18:02 ET job.

### Shipped 08-29
- **#605** capture fix live — 19 new `mi_ep_scan_log` columns (23→42), scan-log-driven bar
  capture at 8%, anti-rot guard test. **Verify Monday 08-31.**
- **14.5M minute bars** — EP-day ORB coverage 14%→97%, forward sessions 7%→**99.8%**.
- **Drift check** now automatic (pre-push + nightly) and scans architecture docs and findings,
  not only setups.
- **`docs/SSoT.md`** router + gate; **`analysis_standard.md`** with a 13-item failure catalogue.

### Sunday's plan: `~/.claude/plans/crystalline-waddling-charm.md`
9 tasks. **#516 first** — the M&A filter is throwing away real EPs and needs no new evidence; his
ruling IS the evidence. Then #554, #573 (parallel cards), #331 Step 0 + #533 (Fable),
#197/#486/#488 (check-and-close). Delayed entry Stage 2 last.
**⏱ 15:02 PT Sunday: the nightly drift job's first firing** — verify it actually ran.

### Delayed entry lives in ONE place now
`docs/setups/delayed_ep_reentry.md` § **THE CONTEXT LEDGER** — his rulings verbatim, every study
and what it established, the open questions. Read it first; two cards skipped it on 08-29 and
returned his own ideas back to him.
- **"Near" is a BEHAVIOUR** — approach → deceleration → cessation → consolidation → turn.
- **The pivot is the FILTER, not the trigger.** 620 alone +0.04R; 620 at the EP close +0.21R.
- Stage 1: **55 missed EPs**, materially different from the 44 stopped-out names (~93% tail-free)
  — we were stopped out of names with no tail and missed the ones that had one.

### Standing
⚠ Dead strategies are not evidence — check `mi_strategies.enabled/phase` (`9m_day2`,
`fishhook_v3`, `flag_continuation` are deprecated; he has twice asked not to see 9M).
⚠ 28-word replies; tables carry the numbers.
⚠ Retract, don't patch a fourth time — a population defect survives any re-run.

---

## 2026-08-31 (Mon) — 🔴 RESUME HERE. Supersedes everything above.

**State:** clean, pushed (`0e5b9088`), suite **6692**, drift **0**, board **82**.

### 🔴 FIVE VERIFIES DUE TODAY — a passed verify-date HARD-FAILS the next commit

| # | what confirms it |
|---|---|
| **#605** | first scan writes score/catalyst columns for candidates KILLED EARLY, not just the 12% surviving to grading |
| **#516** | a suppression row carries a non-null `match_path` for a path that previously wrote none |
| **#554** | a Telegram RS/score read returns the newest COMPLETE day |
| **#327** | `mi_delayed_entry_watch` gains rows for today's gap-day names (17:57 ET) |
| **#533** | `mi_ep_slot_rank_shadow` gains rows; on a MULTI-alert morning entries follow RS order |

⚠ A single-alert morning does NOT verify #533 — no ordering to observe. It carries forward.

### What shipped Sunday
- **The delayed-entry shadow end to end** — watch lane, three entry patterns, outcome measuring
  under two exit styles, a proximity pattern, re-entry recording. 17:57 ET, silent.
- **🔑 SLOT RANKING FLIPPED TO RS (operator-signed, money path).** Revert: flip
  `ep_slot_rank_rs` off — instant, no redeploy.
- #573 closed, #554 deployed, #606 filed, plus a simplify sweep over 68 commits.

### The number that matters
**Live: n=24, expectancy −0.48R, win 17%, average winner +1.78R.** At a 17% win rate the average
winner must clear ~4R to break even. That gap is the whole problem.

### Rules that cost time this week when skipped
⚠ Run `scripts/live_rules.py` FIRST; hand it to every card. Three analyses were wasted without it.
⚠ Every analysis card gets `docs/methodology/ANALYSIS_CARD_PREAMBLE.md` verbatim.
⚠ Win rate belongs to SELECTION, never to entry/exit.
⚠ Never pipe a deploy through `tail` — it hid a failed safety gate.
⚠ Deploy windows are ET; Sunday evening PT is already Monday ET.

---

## 2026-09-02 (Wed) — 🔴 RESUME HERE. Supersedes everything above.

**Paused ~08:10 PDT at the operator's request to restart the session for a newly released Fable
model.** Nothing half-applied. **Tree clean, pushed, HEAD `2fe2f5a2`, suite 6816 green.**

### THE ONE OUTSTANDING ACTION — THE DEPLOY

Today's six commits are **committed and pushed but NOT deployed.** Production runs `ddfdcf96`.

- I proposed *"deploying at 09:00 PDT unless you say hold"*; he paused the session instead of
  answering. **That is neither a hold nor an approval — re-state it and get his nod.**
- Windows **12:00–13:00 ET** or **21:15–22:15 ET**. `APOLLO_DEPLOY_ANYTIME=1` is OPERATOR-ONLY.
- **Scope `both`** (`shared/output_ceilings.py` changed), then expect deploy.sh to demand a second
  step **`bash scripts/deploy.sh execution`** — `scheduler.py` changed and apollo-execution runs it.
- Delta read before proposing: no `broker/`, no `execution_routes`, no `entry_pipeline`. Nothing on
  the money path rides along.
- **The only live-behaviour change in the deploy:** on an `is_revenue_stage` data outage the judge
  was handed the boost gate's fail-soft `True` as a measured "pre-revenue: yes"; it now renders
  "not checked". Everything else is shadow, telemetry, wording or cleanup.

### What shipped into the tree today

- **Verifies closed:** #584, #613, #611. **#615 → 09-08** (event-gated; zero alerts fired, so
  nothing was graded). **#471** ripened as forecast but keeps a second open checkpoint → stays
  `deployed`, ETA 09-09, behind EP work.
- **`/simplify` Phase 2**, four Sonnet reviewers over yesterday's diff, three commits. The altitude
  pass found a **live bug**: yesterday's judge fix reached only the one call site its own guard
  reads, so the production chart-axis shadow grader was still being told "no direct source" on
  every ticker. Fixed, and the guard now covers the mirror too. Also: the replay harness's
  `validation_verdict()` had never once been called; a theme-engine alarm wrote an event name no
  error sweep queries; three different SEC identities collapsed to one.
- **#616 built** (shadow-only ADR-proportional stop recording in the delayed-entry lane).
  Status **`in_progress`** — flip to `deployed` with verify-date **09-03** once it ships.

### #616's verify — the "before" leg is already captured

Pre-deploy prod baseline, read-only, also written onto #616's PLAN line:
**1,981 settled triggers · incumbent md5 `6c605ce05abb7df7d655642c346ecda0` · all `settle_v2`.**
After the first nightly, re-run that md5 filtered to `settle_version = 'settle_v2'` (existing rows
keep v2; only new settles stamp v3) — it must match. Settled `realized_r_*075/100` are NOT expected
night one: variants resolve up to 20 sessions after the fire.

### Still open

**#333** verify tonight 18:12 ET · **#615** 09-08 (⚠ filter `log_caller = 'ep_grade_judge'`) ·
**#601** (a ruling filed under a theme's name is lost when the theme is renamed) · **#612** rotate
the Polygon key (his) · **#545** carries the retry idea and the missed-EP read.

### The pattern worth carrying forward

Three instances in two days of **a fix, gate or alarm that exists but never actually acts** — a fix
at one call site of two, a validation function nothing called, an alarm named so no sweep reads it,
and #616's writers missing from the gate whose own comment says to register them. Before believing
a mechanism works, find where it FIRES.

---

## 2026-09-02 (Wed) — 🔴 RESUME HERE. Supersedes everything above.

**Closed clean. Suite 6873. Board 82 → 77 — five real closes, zero opened.** All three services
deployed twice today.

### The day's finding — lead with this

**We find the tail and fail to harvest it. Selection is not the constraint; conversion is.**
Admitted alerts reach +20% at 20 sessions on 13.8% of HIGHs and 13.2% of all 270; our own 26 closed
live trades hit the same proxy at 13.3%. **Of the proxy-tail names the bracket entered, it realized
≥4R on ZERO** — the live cohort is −7.8R, best +3.31R, 21 of 26 losers, never a 4R trade. Skip
buckets are not richer once compared like for like, and HTFL (the case that started it) enters fine
today and pays +1.43R. It matches the operator's own thesis: a fat-tailed population is harvested,
not filtered harder.

### Thursday

1. **#603** — Perplexity's endpoint dies 2026-09-27; only the post-deadline canary remains.
2. **#545 Phase 3** (his call: *"ok, phase 3 tmr"*) — the joint day-1 stop × target × runner sweep
   on the MAIN LINE. **Three $0 prerequisites first, recorded on #545 and in PLAN.md's week block:**
   read `campaigns_era_c.tsv`, which already answers the conversion gap; **replay the 22 pre-2R live
   trades under era_c rules** (the era-matched answer to "did the widening work" — the most
   decision-relevant cell on the board); and state why BAND and STRL are "not replayable".
3. **#333 verify 18:12 ET** — the first run that should store annual rows.
4. **Deploy the yfinance quarterly leg** — built tonight, window closed while the card ran.

### Rulings made today

Don't revert the score flip (reverting buys zero alerts on 09-02, one borderline on 09-01; the
drought is upstream — 317 died at the universe floor, 4 reached a score). No new data subscription.
Chart-vision (#519) moves to Saturday, with the scorer choice and one cost number reaching him
first. #612 is his, rebumped to 09-16.

### The pattern to break

Four times today I measured an adjacent quantity and asserted it was the thing — the stop he had
already widened, a look-ahead regime join, a fraction filtered as a percent, and an R basis over 2
of 26 rows. Plus the structural twin: a fix landing at ONE call site (1 of 10 judge-payload
callers). **Split on the era first; build the bridge before contradicting a number; fix the
function, not the caller.**

### Process

Never `git add -A` while a background card holds the tree — I swept half-finished work into a commit
and only the pre-push suite caught it. One heavy card per window; the 5-hour cap killed a card
mid-flight with nothing written.

---

## 2026-09-06 (Sun) — 🔴 **RESUME HERE. Supersedes every section above.**

**THE EXIT RULE IS FLIPPED LIVE ON REAL MONEY (#545, operator-signed). Read this before touching
anything exit-related.** Tree clean, pushed, suite **7701**, board 75 → 75.

### What changed

`mi_strategies` for **`magna53` ONLY**: `profit_trigger_r = 8.0`, `breakeven_arm_r = 3.0`.

- **1/3 partial at +8 ORB-R** (was +2). **Stop moves to entry at +3 ORB-R on PRICE**, whether or not
  a partial fired — previously impossible (breakeven only lived inside `execute_partial_exit`).
  **Trail UNCHANGED**: `max(SMA10, SMA20)`, still acting intraday. Both alternatives were tested and
  both lost (loose trail −9.0R, close-only −5.3R, each paired on the trades where both arms settled).
- ⚠ **R = ORB-R (`entry − orb_low`), NOT the placed stop distance.** The stop sits 2 ORB-R below
  entry, so +8R ≈ 4× the money risked and +3R ≈ 1.5×. The easiest thing here to misread.
- Evidence: **+3.54R → +12.10R** over 65 replayed trades · trades reaching 3R **0 → 5** · ex-two
  biggest winners **−2.40R → +4.78R**. Cost accepted: winners **36 → 23** (55% → 35% hit rate),
  median **+0.21 → −0.26**. ⚠ **IN-SAMPLE** — 30+ cells on the same 65 trades, no holdout.
- **SSoT**: `docs/setups/exit_discipline.md` (mechanism, exact SQL, flip-day duties) +
  `docs/setups/magna53_ep.md` (the rule). Both dated 2026-09-06 evening.
- **REVERSION is ONE statement, no redeploy** (acts on the next 5-minute poll):
  `UPDATE mi_strategies SET profit_trigger_r = NULL, breakeven_arm_r = NULL WHERE strategy_id = 'magna53';`

### ⏳ NOT VERIFIED-LIVE YET — and Mon 2026-09-07 is LABOR DAY (NYSE closed)

**First session under the rule is TUE 2026-09-08.** Two separate verifies:
1. **The path runs** — grep `apollo-execution` for `scan_breakeven_arms failed` (want zero) and
   confirm the 5-minute poll ticked.
2. **The rule acts** — the first trade touching +3 ORB-R arms breakeven, writes its audit row and
   replaces the stop at the broker. **That** is verified-live; the deploy and the SQL are not.

Open across the long weekend: **HOOD** (entry 118.37, arms 134.36, high 124.88) and **OKTA**
(entry 167.879, arms 193.92, high 174.85) — neither near a trigger, checked before flipping. Both
changed exit rules mid-hold; stated and accepted.

### 🛑 Do NOT refactor the money path this week

Full deferral list sits on #545's PLAN line. **The one that is a real defect, not tidiness:** on a
REJECTED stop replace, `execute_partial_exit` retries the status read 12× over ~3s
(`order_manager.py:4011`) while the new `_arm_breakeven_on_full_stop` reads ONCE (`:8272`) — two
copies of one state machine, disagreeing on the day the second was written. Fold in the ~15-line
bounded poll-and-classify helper next time that file is opened for a real reason.

### 🔴 Found, not fixed — his decisions

- ✅ **FIXED 2026-09-07 (#628) — the per-strategy SIZING knob was DEAD and is now wired.** `entry_pipeline.py:624` reads `position_size_multiplier`
  off `registry.Strategy`, which has no such field → always 1.0. The column exists and the drift
  check reads it, so it LOOKS wired. `Strategy` now carries the field and `entry_pipeline` reads it directly (the `getattr` default that hid this for months is gone). **NO live size changed: all 8 prod rows are 1.0, verified.** ⚠ The registry is a PROCESS CACHE with no periodic reload — like `live_real_enabled`, a value set by `UPDATE mi_strategies` acts only from the next restart of apollo-execution. Setting a value is still THE LINE, operator-only.
- **9M is GONE** — deprecated and disabled. Do not re-verify it; do not cite it as a risk.

### Lessons that cost me time today

- **A number that moves is a POPULATION question first.** An era_c read went +3.54R vs +3.87R
  between two of my own scripts: one deduped by ticker/day, one did not, and the alert feed carries
  MANE twice. I had already quoted the inflated one.
- **The censoring trap fires whenever a looser rule is tested** — a loose trail keeps winners OPEN,
  and open rows have no realized R, so a settled-only sum reads them as a catastrophe. It said
  "no trail = −24R" and the truth was +4R. `phase_replay` now emits `mark_r` so it is correctable.
- **Name the two things being compared, side by side.** Operator: *"you didn't tell me which exit
  for which, I have no idea where your conclusion are from."*

## 2026-09-07 (Mon, Labor Day) — 🔴 RESUME HERE. Supersedes everything above.

**Closed at `8b37be80`, suite 7777, board 75 → 71** (four real closes, no carryover).

**THE WEEK IS ALREADY PLANNED — read the top of `PLAN.md` first.** His instruction was *"at least one
[build] each day"*, main + stretch Tue-Fri with the weekend catching slippage. He rejected a first
list for mixing builds with verifies (*"I asked what's top ten build not what's left to verify"*), so
in that block MAIN/STRETCH means **unwritten code** and AGENDA means verifies, reads and rulings.

**THEMES ARE MEASURED; NAMING IS THE WEAK HALF.** Four $0 steps landed with their probes and findings
docs (`docs/analysis/step{1,2,3}_theme_*_2026-09-07.md`):
- Group-FINDING precision is **93%**; the "errors" are the engine mis-NAMING a group he identified
  correctly (crypto-miners-to-AI filed as "Crypto Asset Recovery").
- Recall came back a clean **null** and the defect was mine — a "≥3 strong peers" bar saturates above
  ~10 peers, firing on 93%/93%/92% of three different populations.
- **The payoff:** we name a theme a median **30 sessions after its first signal**, and **140 of 398
  themes sat unnamed in a correlation cluster** a median 26 sessions before birth. Naming **5 sessions
  earlier takes member gaps still ahead of us from 29% to 55%** — he aligned on 5.
- ⚠ The lever is **naming, not detection**: `_discover_new_themes` (`theme_engine.py:7500`) is already
  handed `correlation_clusters` and declined those groups.

**THREE RECORDERS ARE LIVE AS OF TONIGHT'S DEPLOY** (`both` then `execution`), first rows Tue
2026-09-08: `theme_discovery_shown_declined` (~17:00 ET) · the EOD unscored theme-axis recorder
(18:03 ET) · `exposure_family_checked` (next entry submission). **2,512 backfilled rows** already
give the null control: sub-bar names carry a theme 15.4% of the time vs 33% for alerts.

**THE DEFECT CLASS TO CARRY FORWARD:** a guard that writes a row only when it FIRES cannot be
verified, and its silence reads as safety. Three instances surfaced in one day (#452, #414, #540).
Thursday's #501 is ranked on that evidence.

**HIS RULINGS:** themes are **not** judged on returns yet (said twice — I closed a review on returns
and had to re-open it) · RS and EP are **reflexive**, so split grind from co-gap in every cohort read ·
**subtle RS** = rising / rising faster / holding up on down days, and the down-day leg did not exist ·
#452 stays observe-only · #281 closed (staging was built and never once started).

**WAITS ON HIM, not on us:** #184's dry-run flip · #612's key rotation · #519's scorer and spend.

---

## 2026-09-08 (Tue) — 🔴 RESUME HERE. Supersedes everything above.

**Tree clean, pushed through `07da77d2`, suite 7,793, board 71 → 68** (four real closes, one new
task filed, no carryover). Six changes live on the running images.

### 🔴 WEDNESDAY 9:31 ET, BEFORE ANYTHING ELSE — the only money-path change

The regime freshness rule read Labor Day as a missed session, called the regime row stale, and
**floored sizing on two live entries to a quarter of full size.** Fixed and deployed 12:06 ET:
`_last_ingested_session` asks `mi_daily_closes` what the last real session was, so the closes table
supplies the trading calendar and nobody maintains one.

**It has never run on an ordinary morning.** Check: **no `sizing_regime_fallback` audit row at 9:31,
and the first fill's `risk_dollars` at full size (~$37), not the ~$12.35 floor.**
⚠ **Zero entries Wednesday is NOT a pass** — it stays open until a real fill proves it.

### 🚦 12:00–13:00 ET — #630 deploy, `both` THEN `execution`, before any other push

Two corrections built Tuesday night after the 21:15 window closed. **A deploy ships the BRANCH, not
your diff** — if #486 deploys `market-agent` first without the second step, `order_manager.py` lands
on one image and the money path runs dark on the other.

- **The ORB regime read caches per calendar day.** It did a database read on *every* submission; at
  9:31 concurrent entries contend for a five-connection pool, and a timeout falls back to the
  calendar rule that floors — the bug would return on exactly the post-holiday morning the fix
  exists for. ⚖ No sizing, rule or threshold changed.
- **`active_themes_at_decision` → `lane2_narratives_at_decision`** — the value is the Lane-2 roster
  shown to the model (0–7, capped), never the ~118-theme board.

### The rest of Wednesday's verifies

From the 21:15 ET deploy (`6974a059`): discovery prompt cache · seed why-logging · cost trading-day
baselines · #582 truncation guard · the 9M shutdown. Plus three the advisor pass added:

- **Prove the cost-baseline reader RAN, not just shipped** — `_trading_sessions` swallows failures
  and falls back to calendar days, so "the watchdog didn't re-fire" passes either way. Real check:
  **zero `trading-session read failed` lines in the `apollo-market` logs.** Presence of code on an
  image is not evidence it executed.
- **tv_news NULL preservation** — after the 20:45 ET run a no-corpus row writes `NULL`, not `[]`.
- ⚠ **ONE 9M check, then 9M leaves the board forever.** CLAUDE.md says *do not re-verify it*; I had
  put three 9M verifies on Wednesday. Kept one only because the shutdown shipped Tuesday.

**MAIN BUILD: #486 (naming the groups discovery is already shown and declines).** Read Tuesday's
declined-cluster rows FIRST — the build follows the reason, not the other way round.

### ⛔ The day's real failure: I re-asked him questions he had already answered

*"everyday you tell me you're waiting on me for the same things, over and over"* → *"I don't want
you asking me these answered items again."* An audit found **three of four** standing asks already
answered, one carried seven weeks, and one asked despite a cadence gate built the week before for
exactly that purpose.

- **`scripts/operator_asks.py` is now the only way to say what waits on him**, and it is a GATE:
  `check_plan._standing_ask_gate` fails the commit on a proofless ask row, or on a task number
  listed as both an ask and retired-answered.
- ⚠ **Its first version could not have caught the one row it was written for** — the retired line
  parsed as `split("**")[1]`, and my RED test happened to use a task whose title was a bare number.
  Both arms are regex-parsed and re-tested RED now. *A test that passes while unable to fail is the
  same shape #625 hit last week.*
- **NOTHING WAITS ON HIM.** #519's chart-vision scorer was retired: his 2026-08-19 ruling (*"does it
  see what he sees, scored against his LABELLED set"*) is recorded on that very line. What remains
  is **mine** (one cost number from `pricing_for()`) and **calendar** (labels arrive through #594's
  gate — 40 alerts, earliest 2026-09-20).

### The rest of the week (top of PLAN.md, a build a day)

**Thu #501** the 13 gate-invisible silent failures · **Fri #368** rubric weights ·
**Sat/Sun #555** rewrite `canonicalize_themes`.

---

## 2026-09-09 (Wed) — 🔴 RESUME HERE. Supersedes everything above.

**CLOSED at `7f8b5ed0`, suite 7,862, board 68 → 68** (no growth, no carryover). Two deploys verified
live on the RUNNING images (noon + 21:15 ET), server `81223603`.

### The day's lesson, and it cost me a wrong headline

**A gate, test or probe that cannot come out the other way is indistinguishable from one that passes.**
Six instances in one day: eleven review predicates whose condition could never be true · a shadow table
asked "how often does a large cap clear the floor" when the floor IS its write condition · a brand-new
test asserting against a local copy of the guard it was testing. **Before trusting a green or a zero,
make it go RED once.**

I published *"the rel_volume floor rejects 100% of its population, highest reading ever 0.380"* — that
was `_emit_large_cap_relvol_floor_shadow`'s early return restated, not a finding. Real numbers from
`mi_ep_alerts`: **3 of 62 large-cap alerts cleared 0.5, max 0.690**, all three alerting 09:45–09:50 ET
and skipped out-of-ORB. **The verdict (do not ship) did not change; the evidence for it did.** Doc,
review note and the emitter docstring all corrected the same evening.

### 🔴 STILL UNPROVEN after two days — the regime sizing fix (the only money-path item)

The Labor-Day freshness bug floored two live entries to a quarter of full size. Fixed and deployed
Tuesday; **Wednesday produced no qualifying fill, so it has still never run on an ordinary morning.**
Check at 9:31: **no `sizing_regime_fallback` audit row, and the first fill's `risk_dollars` reads full
size (~$37), not the ~$12.35 floor.** ⚠ **Zero entries is NOT a pass.**

### Thursday's verifies — nine, all mine

- **#631 (one exit recorder, twelve arms) — TWO checks.** (a) `live_fill_counterfactual_recorded` shows
  12 arms + the digest renders its candidate block; (b) ⚠ **THE PIN** — new-arm rows on pre-09-06 fills
  must carry that fill's OWN `target_r` (**2.0**), not 8.0. **The arm count does not test the pin** and
  would read clean while the pin was broken.
- **#632 (the pager that fired on an ordinary busy night)** — no page on a sub-P95 night, L3 row still
  written. **Prod P95 is 19, tonight's value 9** — the expected answer is known before you look.
- #486 artifacts (no GOOG/BWMN cluster · `already_named` · non-empty scratchpads) · #630's rename
  (`lane2_narratives_at_decision` present, old key absent) · discovery prompt cache non-zero
  `cache_read` · seed why-logging `story` · tv_news NULL not `[]` · #582 · #471.

### Two things that shape the rest of the week

- **#634 is no longer a new gate.** It folds into `scripts/operator_asks.py` (which already runs every
  predicate over ssh) as one `--audit` flag plus one `check_plan` arm. He said *"stop one off,
  consolidate"* and then *"simplify"* — and **today's net machinery still went UP.** Do not answer that
  by building a fifth detector.
- **#633 remainder:** route `catalyst_rubric_quarterly` and
  `trade_stream_stop_placement_without_orders_row` — writer-less, exempted by name today.

**NOTHING WAITS ON THE OPERATOR.** `scripts/operator_asks.py` is the only way to say what does.

---

## 2026-09-10 (Thu) — 🔴 RESUME HERE. Supersedes everything above.

**Closed 21:40 ET. Tree clean, suite 7,953, board 68 → 66. Deployed 21:1x ET — `both` then
`execution`, box on `33cccd13` — and VERIFIED on the running images, not on an exit code.**

### The day's lesson — a claim nothing can falsify reads exactly like a true one

Yesterday: *a gate that cannot fail is indistinguishable from one that passes*. Today the same
defect showed up in **prose** and in **partial coverage**:

- A commit message said truncation *"also logs a warning at the moment it happens."* The line had
  been deleted by an edit **in that same commit**, and no test asserted it.
- **#638's lattice check covered 1 of the monitor's 3 triggers.** The announce block is shared, so
  an (a)- or (b)-only firing printed revert SQL with no check and no caveat — identical to before
  the fix. Trigger (a) was the worse half: it can name the lattice for a miss the lattice was never
  in the acting path of.
- The close gate's own bar extractor bled into `[ok:]` rebump prose on **12 of 67 lines, #540
  included** — the task whose mishandled close is the entire reason that gate exists. It could have
  been satisfied by quoting rebump history.

**Four gates shipped today; two had real defects within hours.** All three were found by a cleanup
pass over my own diff. **Review your own gates the day you write them.**

### What waits on him — nothing

**#642 CLOSED the same evening on his go-ahead.** Both unreadable audit rows repaired and confirmed:
`pg_input_is_valid = true`, `_truncated = true`, the surviving 8,000 characters preserved in
`_head`, originals snapshotted first. The bar query returns 0.
⚠ The count was wrong twice before it was right — "only 1", then 10, then **2**. The other 8 rows
that hit the cap hold plain prose and were never JSON.

### Verified live tonight — do not re-check

- Audit truncation: **both** containers at 32,000; a 40,009-character payload stores as valid JSON
  at 31,992 with the warning firing. That is the defect itself reproduced through deployed code.
- **#638 CLOSED** on prod data: `_lattice_retier_rows` over the real 09-09/09-10 window reads 13
  rows and `lattice_altered_nothing` returns True — the branch that withholds the revert SQL.
- `follows_live = arm[5]` (the exit recorder's index fix) is in the running image.
- **#486's component check passed and discriminates** — the 09-10 discovery rows carry a populated
  `scratchpads`, non-zero `covered_share` and non-empty `covered_by`; 09-09 and 09-08 read zero and
  empty on all three. The TASK is still blocked (70 of 75 clean rows share one judge grade) and was
  re-dated to 10-15 with the reason said out loud.

### The weekend — Saturday mine (9), Sunday his (3)

**Sat 09-12:** #485 · #488 · #519 · #561 · #579 · #639 · #640 (Rank Flow repaired, not retired) ·
#641. **Sun 09-13:** #368 (label 44 themed rows + D2/D3 weighting) · #397/#610 (the HTF
fork — *HTF as written today* has no edge, which is not a verdict on HTF as a setup).

🔴 **#641 is the one that matters most: `portfolio-app2` is invisible to every gate in this repo.**
`check_plan`, the delegation gate, the growth gate and `--audit-new` all run from
`apollo_the_wise`, and SHIPPED-BUT-UNRECORDED / LIKELY-BUILT derive from THIS repo's git log — so a
dashboard commit fires none of them. That is how **#555 sat five days** after shipping, found by a
Sonnet card grepping `git log`. **#561 and #553 are in the same hole now.** Second half: the
dashboard's deployed URL is **in no file I can read**, so *done = verified-live* cannot be satisfied
for any dashboard task; today's Weekly Movers fix was confirmed by recomputing against the same
snapshot JSON the page reads — the code being right, not the page.

### Still unproven — the regime sizing fix, now three days without evidence

No qualifying fill. Check: **no `sizing_regime_fallback` audit row at 9:31, and the first fill's
`risk_dollars` reads full size (~$37), not the ~$12.35 floor.** ⚠ Zero entries is NOT a pass.

---

## 2026-09-11 (Fri) — 🔴 **RESUME HERE. Supersedes every section above.**

**A live-money exit bug was found, fixed in four parts and deployed today. Read this before touching
`execute_full_exit` or the stop-cancel handler.** Tree clean, pushed, suite **8,065**, board 66 → 66.
Box on **`508ec617`**; origin ahead at **`f9be0bae`** with two builds awaiting Saturday's deploy.

### The bug (#646) — a full exit left a position naked BY CONSTRUCTION

OKTA, live money, 16:02 ET. `execute_full_exit` cancelled the resting stop to free the shares, the
sell was **rejected** (`insufficient qty available — requested 2, available 0, held_for_orders 2`
because Alpaca had not released them yet), and the function returned False **having restored
nothing**. The cancel and the sell raced each other and the function caused its own failure. This was
never confined to after hours — any full exit, including a real stop-driven one mid-session, could
lose its stop and keep its shares while price moved.

**⚠ OKTA never breached its stop** (low 166.17 vs stop 165.57). The defect fires on a HEALTHY
position, which is worse than the premise it was reported under.

### What shipped and is verified inside the running images

| part | what |
|---|---|
| (b) | `execute_full_exit` waits for the broker to release shares (`_await_shares_released`, bounded ~5s, an optimisation and never a gate) and **re-places the stop at its own price on ANY sell failure** before returning |
| (c) | the unprotected alert **computes** the next real repair time; after 16:05 it says "NO scheduled repair until Monday 9:31 — this will NOT fix itself tonight" |
| (d) | a rejected exit writes a `full_exit_rejected` audit row (before this, only a Telegram existed) |
| (e) | the stop-cancel handler **refills the pointer it clears**, but only on a broker-CONFIRMED replacement, with `expected_prior=None` so it can only fill a NULL and never overwrite |

Also deployed: #644's Sunday resilience recorder, #579's 17:40 spread-crossing alert, #638's lattice
audit row.

⚠ **Deploy gate G6 skipped on both deploys (market closed), so (b) and (e) are UNSMOKED. Monday
16:45 ET on OKTA is their first real broker exercise.**

### ⚠ #646's own premise was WRONG — do not repeat it

The task claimed a stop lost after ~16:30 sits bare *"until the next session's 09:31 — on a Friday
~64 hours."* **It does not: `evening_position_backstop` runs 21:00 ET mon-fri and calls
`sync_positions`, whose orphan loop re-places a missing stop.** That is what protected OKTA at 21:00.
The real exposure was **16:02 → 21:00, about five hours**, four of them inside extended-hours
trading. And it is not a weekend hole: every stop-touching cron is `mon-fri`, so nothing can strip a
stop over a weekend for anything to repair.

### Built, pushed, NOT deployed — deploy Saturday, `both` then `execution`

- **#646 (a1)** `evening_coverage_verify` — 21:10 ET mon-fri, execution-owned, verifies the 21:00
  repair actually held; writes `coverage_verified_evening` on EVERY run so a quiet night and a dead
  job are distinguishable; its own liveness is asserted in the 09:00 morning briefing.
  ⚖ **Detection only — it places, cancels and replaces nothing.** The operator ruled the repair fork
  on 2026-09-11: **page only. Do not re-raise it.**
- **#645** the exit-counterfactual digest printed `+0.2%` for five arms that changed nothing — that
  was the replay-vs-actual drift, not an exit result. Each arm is now measured against our own rule's
  replayed walk on the same bars, the fidelity gap has its own section with its own n, and the render
  got SHORTER (2,377 chars against a 2,500 cap).

### The book — all three positions carry a stop

OKTA 2 sh @ $165.57 (order `5a93bd8e`) · HOOD 4 sh @ $111 · SEI 2 sh @ $57.82. Read from inside
`apollo-execution` after both container restarts.

### 🔴 THE OPERATIONAL LESSON, and it cost him a wrong answer

**Alpaca credentials live ONLY in `apollo-execution`** (#256 W2). A broker probe run in
`apollo-market` returns `position: null, 0 open orders` — and `alpaca_client` swallows the credential
`RuntimeError` into an empty list, so **an empty read looks exactly like an empty broker**.
`_bootstrap_alpaca_credentials()` even returns `dual_ready` there while the key is absent. I told him
the broker disagreed with its own remediation message; he replied *"i see the open orders."*
**Always probe the broker from inside `apollo-execution`.**

---

## 2026-09-13 (Sun) — 🔴 RESUME HERE. Supersedes everything above.

Tree clean and pushed (`1e5a2db2`). Suite **8,419 passing**. Board **66 → 68** on his own carryover
instruction. Full detail is in the machine-local `next-session-pickup` memory; this is the
git-synced subset a fresh machine needs.

### 📌 THE ONE THING ON HIS DESK — #658, how the two theme changes reach production

Both changes are on `main`, **default ON**, and **NOT deployed**. The EP boost fix reads
`read_belonging_toggle` with `BELONGING_DEFAULT_ON` and **fails OPEN to the fix**, so
**any `deploy.sh market-agent` for any unrelated reason ships it live** — with its ~US$2 stage-2
backtest still unrun and the four nonsense matches he caught still unverified as rejected
(Dominion→fracking, Bakkt→satellites, QBTS→satellites, Compass→AI silicon).

**His ruling: run the backtest first, before the next deploy.** He was told plainly that nothing
enforces it. He did not take the pre-disable row. **Never write that row on your own authority** —
`mi_safeguard_state` is THE LINE. On request only:

```sql
INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at)
VALUES ('ep_theme_belonging', 'global', 'off', NOW(), NOW())
ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = 'off', updated_at = NOW();
```

### Live now

- **Theme birth gate = `dedup_only`** since 23:10:57 UTC, verified from three surfaces. The
  join/dedup arm acts; everything else stays off. Revert instantly with
  `set_theme_birth_gate_mode('observe')` — DB-backed, no redeploy. The day ran
  `on` → `observe` → `dedup_only`; the first two were reverted the same day.
- **Loud Telegram pages** for the eight naked-position / coverage watchdogs (#501 — they were silent).
- **The EXPECT/DONE-WHEN commit gate** — a new or edited `deployed` task must state what live data
  should show and when to stop watching. Escape `EXPECT-NA: <reason>`.

### Not deployed, on main (#658)

- **Cross-sector swap** (`b22e9ff3`): assignment ADMISSIONS move to market-adjusted co-movement at
  0.35. **Removals stay on the sector test** per his *"swap job 1 and leave job 2"* — verified at
  both call sites (`theme_engine.py:6544`, `:8248`).
- **EP theme-belonging fix** (`4835c0c7`): belongs = LISTED **or** (correlation shortlist ≥0.35 →
  fit confirmed by the nightly assignment judgement). His words: *"EP gets boost if it belongs to a
  theme, regardless if it's already in a theme or not at the time of EP alert."*
- Agreed window: Monday **21:15–22:15 ET**, so Monday's engine run stays a clean read of
  `dedup_only` alone. First live effect Tuesday ~17:00 ET.

### Monday 2026-09-14

First `dedup_only` gated engine run ~17:00 ET — audit rows must carry `/dedup_only]` and `shadow_v2`
must be promoting again. Also due: **`/simplify`** (he deferred it explicitly), the #658 backtest,
and the READY-but-unrun `lane2_narrative_grouping_quality` review.

### 🔴 The day's lesson — a check that CANNOT FAIL reads exactly like one that passes

Five confident reversals on one question in one evening; he stopped me twice. The worst was
circular: *"~53 junk one-day themes"* restated that bucket's own definition — measured properly, 5
were one-day, 48 lived 2+ days, 20 lived 14+, and he had signed a live flip on it. Separately,
`join_target` having no membership write is a **true fact** I filed as a defect without reading the
design doc that says joins are *"dedup, not kills"*. **A locally-true fact inside a misunderstood
system is a confident wrong answer.**

### ⚠ Two mechanical traps hit today

- **UTC rolls at 17:00 PDT.** ~20 stamps written that evening dated Sunday's work as Monday, across
  two SSoT change logs, four modules, CLAUDE.md and PLAN.md. All corrected. **Run
  `python scripts/operator_now.py`; never take the harness date.**
- **`core/` is orchestrator-owned to `deploy.sh:176` but is COPY'd into the market/execution
  image** — a `core/` change deploys, prints DEPLOY OK, and leaves `apollo-execution` stale (#656).

---

## 2026-09-20 (Sun) — 🔴 RESUME HERE. Supersedes everything above.

**Board 62.** The weekend build slot ran all day Sunday. ⚠ **CLOSE was NOT run** — he said *"let's
pick this up tmr"* — so Monday's growth ceiling **carries over at 62** from the watermark rather than
from a CLOSE. Expected, not a hole.

### 🔒 TWO FLAGS LIVE ON THE SERVER AND IN NO GIT FILE — the thing a fresh machine cannot know

`/home/apollo/apollo_the_wise/.env` (backup alongside it: `.env.bak-2026-09-20`):

```
APOLLO_RECOVERY_DRY_RUN=0
APOLLO_RECOVERY_SEND_LATE=1
```

These switched **#672's missed-job recovery sweep from dry-run to LIVE**, with late sends enabled.
A redeploy does not rewrite `.env`; a host rebuild would lose them — `docs/ops/disaster_recovery.md`
restores secrets from the nightly GPG bundle, but **verify these two by name after any restore.**
Before the flip, Friday 2026-09-18's 33 outage slots were closed **terminal** so switching live could
not re-run them.

⚠ **A LATE-banner Telegram is the system WORKING, not a failure.** It means a job was missed and
auto-recovered. Confirm with `mi_job_runs.scheduled_for` non-null + a `jobs_recovered` row. The real
failure is the opposite: a gap the next sweep leaves standing.

### Shipped and live Sunday — six deploys

| # | plain name |
|---|---|
| #661 | the EP theme-fit consult, forced-tool so a verdict cannot be lost |
| #675 | the legacy-Markdown Telegram branch retired (one live 400 fixed: `pg_dump`'s bare underscore) |
| #662 | the weekly system review split into an ACTION head + folded detail |
| #673 | three RS pools now exclude non-equities, **and the liquidity floor is dollars, not shares** |
| #677 | strong catalyst + moderate source gap surfaced together in missed-outcomes |
| #672 | the ledger-derived missed-job recovery sweep, **flipped live** (`eligible_jobs()` = 66 in prod) |

⚠ **#673's core finding: `adv_20` is a SHARE count (`db.py:4356`), not dollars.** The floor is now
`adv_20 * close >= $10M/day`. Derived, not hand-listed: **16 call sites — 14 take the new default; 2
(`scheduler.py:446`/`:493`) pass `min_adv=0`, the documented raw-universe bypass, unaffected.**

**Prod `5ccddf68` = repo on code** — `git diff 5ccddf68..HEAD -- agents/ core/ channels/ shared/ broker/`
is empty. Repo `8555948a`, ahead by docs/PLAN only. Suite **8658**, source pins **405**.
`scripts/operator_asks.py` is clear — **nothing waits on him** except the sitting below.

### Monday 2026-09-21 — a market day, four verifies due

**#671** (deal-pinned names leave the RS leaders) · **#661** (first EP alert writes
`ep_theme_fit_llm_proposed`) · **#673** (RS boards render, WGS-class names present) · **#675**
(briefing arrives formatted, zero `telegram_markdown_fallback` rows).
**Tuesday 09-22 carries ten more**: #624, #610, #327, #335, #210, #677, #672, #666, #664, #652.
**#662 verifies next Sunday 09-27** — the weekly review is the only day it runs.

### The one thing that needs HIM — ~20 minutes

`docs/analysis/655_step1_unnoted_no_rows.md` — **22 rows with catalysts attached**, each marked **W**
(should have caught it) or **I** (fine to miss). #655 cannot move without it.

### The lesson of the week — it fired at least eight more times Sunday

**THE POPULATION, NOT THE ARITHMETIC.** Every wrong number this week came from reading the wrong rows,
never from bad maths. He caught two Sunday: I read `mi_themes.parent_theme` (15 of 124 themes) when the
real mapping is `mi_theme_ecosystems` (**117 of 124**), and I cited
`docs/analysis/482_geometry_counterfactual_2026-08-29.md`, which **opens with "⛔ DO NOT CITE ANY
NUMBER IN THIS FILE"**. Derive the population with a query, and read a doc's header, before quoting.

### Standing conclusion on EP — do not re-litigate

Cooldown, extension cap and source gaps all measured **benign**. The problem is **capture, not
admission**: +0.87R peak → −1.00R realized, **19% of MFE captured**. Unreadable until the 2026-09-06
exit rules reach ~10 closed trades — **currently 2**. Gated as
`exit_rules_since_2026_09_06_first_readable_n` in `data_gated_reviews.yaml`.

### ⚠ Added late Sunday — the simplify pass shipped a real fix (`a12036c5`, deployed both + execution)

**`scripts/check_job_date_sources.py` examined 46 of 60 daily recoverable jobs and reported green
over the other 14.** It resolved a job's `id=` only when written as a literal; **22 of
scheduler.py's 109 `add_job` calls pass a module constant**, and `analyse()` dropped a null id
*silently*. The invisible set included `nightly_data_pull`, `evening_briefing` and
`morning_briefing` — the three jobs Friday 2026-09-18's outage actually lost.

The old test asserted `len(jobs) >= 40`; **46 clears that**, so it could never have caught it. The
new tests name the three jobs and pin the resolver — both verified RED. Widened, the gate found
exactly two real hits (`_9m_pace_digest_job`, `_judge_delta_digest_job`), now pinned.

🛑 **Four sites in the EP scan are marked `recovery-clock-ok` and MUST NOT be pinned.** They are
wall-clock TIME-OF-DAY labels — when the tick actually happened. What keeps a stale re-run off the
ORB path is the **freshness rule**, not the ORB guards: `classify_slot` marks a slot unrecoverable
once any session has opened since it, so a 09:00 slot dies at 09:30 and the only live recovery
window is roughly [09:00, 09:30) — where slot and real clock both satisfy `hour == 9 and minute
< 45` anyway. `ORB_QUIET` (09:25–10:05) is belt-and-braces. Pinning them would make the alert claim
a time the scan never ran at, and drop the safe default if freshness ever loosened. The reason is
written at each site — do not "fix" them.

Prod is `a12036c5`. Suite **8662**, source pins **405**, job-date gate **60 jobs / 0 unescaped**.

---

## 2026-09-22 (Tue) — 🔴 RESUME HERE. Supersedes every dated section above.

**Paused mid-day at his request for a model update. CLOSE was NOT run** — it is his trigger.
The machine-local pickup (`memory/next-session-pickup.md`) is the fuller account; this section
exists for a machine that does not have it.

| | |
|---|---|
| board | **58 open**, ceiling **59** — a STANDING ceiling he set 2026-09-21, enforced by `check_plan.py --set-ceiling`; binds downward only and self-clears once reached |
| prod | `05e71da3`, **current on code** — commits after it touch only docs/tests/PLAN |
| suite | **8766**, green on python 3.14 AND on 3.13 (what CI pins) |
| gates | `check_plan` OK · source pins 406 flat · `live_rules --drift-only` 0 findings |

**🔴 FOUR VERIFIES GO LIVE AT THE ~17:52 ET NIGHTLY: #610, #679, #680, #682.** For #680 note that
zero `ep_corpus_missing_news_provider` rows is **not yet discriminating** — no provider failure has
landed since its 00:01 deploy, so a clean reading is what the broken version produces too.

**🔴 SATURDAY 2026-09-26 IS BOOKED: `run fable weekend block 5`** — the delayed-entry exit day,
`docs/roadmap/fable-weekend-blocks.md` §Block 5. ⛔ **NO BIT-PART WORK ON DELAYED ENTRIES BEFORE
THEN** (his words: *"stop doing any more bit-part work and wait for the weekend"*). Scoping facts
may be quoted; derived results may not be produced.

**HIS FOUR RULINGS OF 2026-09-22, all now in memory and in CLAUDE-adjacent docs:**
1. A review he asks for means **find AND FIX**, not file — and never open a task off a review
   without asking first.
2. **Entries and exits are UNDETERMINED for any new setup** — its R measures the placeholder stop,
   never the setup.
3. For a question needing a dedicated block, deliver the **scope** and stop.
4. The growth ceiling is his to tighten, and it is now mechanical.

**⚠ ONE RETRACTION, so it is not re-derived:** a stop-widening ladder computed from
`mi_delayed_entry_trigger.mfe_r`/`mae_r` is INVALID — `compute_settlement` breaks its walk at the
incumbent stop, so those columns stop accumulating there. It scored FNGR 2026-08-26 (an actual
−1.00R loss) at +25.81R and flips 1,443 of 2,980 rows. The decisive finding stands: `r_none_s20`
is −1.00R with ZERO positives on all 2,980 settled fires.

**NEXT RECOMMENDED: #505** — his rule *"parent child relationship must work regardless on how
themes are discovered"*, and `parent_theme` is set on **1 of 94** live themes. Root cause traced
(`theme_engine.py:~4638`). No money path. Due Thu 2026-09-24.

⚠ **Do not spend time on the EXPECT/DONE-WHEN backlog** — checked 09-22, those 12 tasks already
carry `DoD:` + `DONE-WHEN:` + `WOULD-FAIL-IF:`; only the literal marker is missing.

## 2026-09-22 (Tue) CLOSE — 🔴 RESUME HERE. Supersedes the "NEXT RECOMMENDED: #505" line above.

**Board 54** (day began 61; his standing ceiling 59). Seven closes today: #664, #672, #659, #610,
#682, #680, #632. #505 moved to **Saturday** on his word; #354 is Sunday on its final signed bump.

**Deployed 21:19 ET: market-agent + execution** (`dfb15d8f`). Opus 5.5 is bound; the model notice
no longer asks for an eval and fires once per model change.

**🔴 WEDNESDAY 09-23 — two checks, both declared before they run:**
1. **~18:13 ET replay nightly:** new rows in `mi_sustain_reject_replays` and
   `mi_gap_near_miss_replays` read `replay_exit_era='era_d'`, `target_r=8`. WOULD-FAIL-IF: `era_d`
   with `target_r=2`, or still `era_c`. Carried on #359's line; record in both reviews' notes.
   (The low-cap lane was already re-walked tonight on his OK: 13 rows, all era D.)
2. **18:09 ET model notice:** exactly ONE "Grading judge is running a new model" Telegram naming
   claude-opus-5-5, with the `_TIER_OVERRIDES` rollback line and no eval request; Thursday none.
   Plus **#675** closes after Wednesday's digest if the fallback count stays zero.

**UNDEPLOYED on purpose (tonight's review fixes, behaviour-neutral, tested):**
`live_fill_counterfactuals.stack_walk_inputs`, `db.audit_event_exists`, the source-pin gate's
loop-variable fix. `db.py` is execution-loaded → the next deploy is `both` then `execution`,
AFTER Wednesday's 18:13 check so that check tests the code that shipped.

**⛔ Never delete rows in `mi_sustain_reject_replays` / `mi_gap_near_miss_replays`** — pre-09-07
walks are correctly era_c; post-flip ones stay labelled era_c by design.

## 2026-09-23 (Wed) CLOSE — 🔴 RESUME HERE. Supersedes the 09-22 close above.

**Board 53** (day began 54). Closed today: #675 (Telegram conversion path), #666 (catalyst monitor
explains itself). #683 filed on his instruction and deployed the same day.

**Deployed 21:21 ET, `both` + `execution` (3a375fd5):** #683 — ONE Anthropic client factory
(`shared/llm_client.py`) that rewrites whatever a new model rejects (forced tool → structured output;
thinking-off → dropped with headroom) plus a pre-adoption canary in the model refresh. **Opus 5.5 is
live** for the judge and theme advisor. His ruling: *"the update process needs to be automatic and
needs to work"* — never propose staying on an old model. Also shipped: four noise pages stopped
(9M liveness, catalyst withheld-finding Telegram, running-review overdue nag, self-healing
truncation) and a lost theme-discovery batch now pages.

**🔴 THURSDAY 09-24 — first checks, in order:**
1. **09:31 ET scan:** every EP grade-judge call returns a verdict on opus-5-5 (never exercised live).
   A judge 400 is EXPECTED once per rewrite per boot (the adapter learning) — the failure signal is a
   fail-open, not a 400 line. 16:02 ET: management judge verdict for each open position (#683).
2. **No noise pages:** no 9M-quiet, no withheld catalyst Telegram, no `alert_rank` overdue nag, no
   theme_discovery page at its 2-in-15 rate; the catalyst audit row still written.
3. **#519 (chart vision, due Thursday):** his ruling — build the FREE step first, hold the ~$190
   paid run. Turn his marked-up charts (`docs/methodology/traderlion_2020_leaders_2026-09-23.md`,
   `boik_monster_stock_lessons_2026-09-23.md`) into $0 daily-bar measures and score them against his
   35 rulings (no cutline search).

**⚠ Repo incident, resolved:** a test run from a git worktree corrupted this laptop's repo config
and I pushed a commit that deleted most files (6a27baa8, author `t`). Reverted (5f5e8b3b), fixed
(86faf640), never deployed; `tests/conftest.py` now clears GIT_* for every test. Leave the history
alone. Before any push: `git show --stat HEAD` (files + author).

**Weekend:** Sat 09-26 `run fable weekend block 5` (exit day; now reads his 24 marked charts first) +
#505/#506/#668. Sun 09-27 #354 (final signed bump) + #662/#677 verifies.

## 2026-09-24 (Thu) CLOSE — 🔴 RESUME HERE. Supersedes the 09-23 close above.

**Board 53** (day began 53; nothing opened, nothing closed). His rulings today: #519 option A signed
(~$20 whole path, one run, rules pre-registered in `docs/analysis/519_paid_run_scoping_2026-09-24.md`);
*"charts can only help/support"* → the read is scored as a LEAN, never a filter; *"at least help filter
out really bad charts"* → a separate garbage-filter line; Leif Soreide's HTF posts are primary study.

**Shipped and live (deploy 21:21 ET, `both` + `execution`, head 00d559e6):** split re-fetch covers a
ticker's whole stored history; catalyst monitor prescribes a lattice revert only when it LOWERED a grade
on a SCORED name (tonight's revert page was wrong — verified on prod rows: 38 rows, withheld); the
#519 option A harness (`scripts/probes/_519_option_a.py`, dry run by default); weekly purge keeps
`mi_daily_closes` (verified in the container). **Data:** five-year reload landed (2021-09-27 →, 1,254
sessions, 13.6M rows); split repair re-adjusted 1,100 of 1,100 split tickers (707k bars).

**NOT yet deployed (window closed):** `9b3ccdd6` split-list paging (cursor as param + repeat guard —
the repair hung an hour on it) and `bf144e9a` (self-healing caller near its cap no longer pages).

**🔴 FRIDAY 09-25 — in order:**
1. **09:31 ET:** if any EP alert, the grade judge's opus-5-5 verdict closes #683 — quote each DoD clause
   under its own evidence (mgmt judge 09-24 16:02; theme advisor 09-23 17:10 = shape accepted; the
   factory path = the 09-23 21:21 canary). No alert → verify-date follows the first alert day.
2. **12:00–13:00 ET:** `bash scripts/deploy.sh market-agent` (ships 9b3ccdd6 + bf144e9a).
3. **#519:** re-pull bars (5 years) → re-run `_519_free_read.py` (refactor verified byte-identical on
   Thursday's bars) → option A dry run in the container → price ≤ $20 → `--paid --max-usd 20` → the
   scorecard to him. Pre-run checks in the #519 line (QH continuous at its old seams ✓; QH still n/a).
4. **17:30 ET:** a `db_growth_check` page, if any, is the authorised reload — not a leak.

**Weekend:** Sat 09-26 `run fable weekend block 5` + #505/#506/#668. Sun 09-27 #354 + #662/#677 verifies.

## 2026-09-25 (Fri) CLOSE — 🔴 RESUME HERE. Supersedes the 09-24 close above.

**Board 51** (day began 53). Closed: #683 (model updates apply automatically — EP judge verdict on
opus-5-5, AKAM 07:01 ET), #652 (Telegram safe by default — 5 market days, zero fallbacks).

**His rulings today:** #519 option A ran ($9.22 real; WEAK/NO LEAN) → *"align with a pause here but not a
full stop … charts … the basis of my trading, discretionary and imprecise by design but critical"* → #519
paused, next = how charts enter the process (design pass Sat 10-03). #657: *"Yes to both"* → Shape A (the
tape also decides for singleton-sector members, ending the admit/strip loop) + the sector-cap re-home fix
(fail closed). Both DEPLOYED 01:50 ET Sat (`e2009945`, both + execution). HTF corpus: CDNA follow-up
(Leif Soreide = primary HTF source) and MRNA (PBA; rejected on flag depth, 27% vs 25%).

**Also shipped:** split paging fix + near-ceiling noise fix (12:01 ET); opus-5-5 priced at $4/$20 with
0.05× cache hits; /spend on the ET day, short and bulleted; /spend + TradingView alerts as HTML (#647).

**🔴 SATURDAY 09-26 — first, in order:**
1. **#657 decision (he set it for tomorrow):** the fix does not undo the 29 current memberships it would
   reject — 11 gas E&Ps form most of the Mainstream tanker theme (+10 to an EP score). Deadline = **Mon
   07:00 ET premarket scan**. Prep a DRY RUN of the removal first (which roster rows change), then ask:
   remove the 29, or leave and watch Monday. List: `docs/analysis/657_comove_removals_2026-09-25.md`
   §Re-homing defect.
2. **One-line offer:** restate `api_usage.cost_usd` for claude-opus-5-5 since 09-22 (overstated ~25%;
   cache reads 2.5×) — $0, a prod data change, his call.
3. `run fable weekend block 5` + #505/#506/#668 (Saturday build slot).
**Sunday 09-27:** #354 (final signed bump) + #662/#677 verifies. **Monday:** arm the #657 VERIFY-LIVE check
after the 17:00 ET theme run (first live evidence for both theme fixes).

## 2026-09-26 (Sat) CLOSE — 🔴 RESUME HERE. Supersedes the 09-25 close above.

**Board 50** (day began 51; closed #668 on his ruling — the 60–70% capture target retired: *"any EP related
trades are low winrate by default, what we want is always to catch big winners while limiting losses"*).

**Shipped and live today:** #657 cleanup (29 misplaced theme memberships removed on his word); cost fix (one
shared cost function; September restated $37.98 → $35.06); #506 theme-hierarchy health check; #505 parent pass
with a containment question on Sonnet, **switched ON by him** (first run Mon 17:00 ET); the delayed-entry
population guard (nightly; pages on any non-EP row), and the 3,667 voided non-EP trades + 4,397 watch rows moved to
`*_voided_0901` archive tables on his word.

**🔴 What went wrong today (his words: "This is not acceptable"):** Block 5 and the leaders/management read
(~1.5M agent tokens) measured the delayed-entry lane's voided first week — 98.5% non-EP gappers left in the table
after the 09-01 fix. Caught by the diagnosis; all three docs carry banners; memory
`check-the-population-before-the-analysis`; guard + archive make it mechanical. He said "I don't trust you
anymore" — every analysis now opens with its population checked against the database, the run halts on a
mismatch, and the verifier checks the population before the math.

**The right answer, verified (277 real EPs, May → 11 Sep, split at the 08-22 rule change per his option 1):** no
stop, target, exit or management rule makes the delayed-entry lane pay; both periods agree. The loss is made at
the stop (62% shaken out); the ceiling is selection (runners ~2% of trades). The "daily-range stop gets to ~0R"
read is one period only — not yet proven.

**🔴 SUNDAY 09-27 — in order:**
1. **#354** (merge the continuation-flag detector into Family A) — SHIPS today, his final-bump ruling.
2. **#327 stop × re-entry study** on the 277 real EPs (split at 08-22): daily-range stops × 1/2/3 tries, per
   pattern. Bar: survives dropping the best TWO names, gap-through stops charged at the open, both periods the
   same sign. **Population-first:** the run must reproduce 261 / 16 campaigns before any number; the verifier
   checks the population before the math.
3. **#662 / #677** verifies on the Sunday weekly review.
**Monday:** #505's first parent-pass run and #506's first row (17:00/17:30 ET), #657 nightly verify, the new
population guard's first nightly row (expect breach 0, legacy 0). **Capacity:** ~5.3M agent tokens used today —
stagger cards, one at a time.


## 2026-09-27 (Sun) CLOSE — 🔴 RESUME HERE. Supersedes the 09-26 close above.

**Board 50 → 48** (closed #354, #662, #677; filed #684 on his ok). Growth gate held.

**Shipped and verified today**
- **#662 / #677 closed** on the 09-27 weekly review (action head + fold; missed-EP rows carry SRC/GAP and the 3-of-18 count). The review's winner-capture line now carries its rule era (live: 17 old-rules trades, 0 current).
- **#354 closed** on his ruling — the undercut "watch for reclaim" item dropped (it failed its own signed test in July; board unchanged).
- **Confirm-entry review answered:** loses on the current wiring (42 trades, 24 days, −0.20R, 31% winners) — his 8/9 bar fails.
- **#327 (delayed-entry lane):** re-entry × stop study → eras disagree; hypotheses doc (H1–H13, his two ideas captured as H12/H13); free tests → no new edge, 3 of 35 draws clear, one mechanism. Stop-independent read: today's EP score is FLAT on who runs big (7–14% in every band). His ruling: keep observing. Six lane hypotheses (H6–H11) still untested — after #684.
- **The 09-29 first-read gate** now counts mature fires only (66 of 66 settled live rows were stops).
- **#592 (HTF pole):** 09-04 fix verified live (wick-walks 135/885 → 8/146); carry window widened to 40 days (derived from the lookback), deployed both services. ⚠ **9 of the 21 changed tops are outside his signed fix — his call Monday** (`scripts/probes/_592_carry_replay_out.txt`).
- **#655 (right themes):** step 1 SIGNED (four grouping bars: fit ≥90% · misfiled ≤5% · beats random ≥90% · under-3 ≤10%; baseline 90.7 / 3.4 / 87.3 fails / 8.5); step 2 SIGNED (new groups named within a median 10 sessions, tighten to 5 later; baseline 37, n=9). Nightly scorer deployed at 00:10 ET on his override; first live row matches.
- **#684 filed** (Sat 10-03): what, known on the gap day, marks the EPs that run big — ALL EPs, every scored candidate; pre-08-22 scan-log features are empty, compute from price history.

**Monday 09-28 — in order**
1. **12:00–13:00 ET: deploy the simplify commit** (`deploy.sh market-agent`, then `execution` — db.py and scheduler.py are execution-loaded). Behaviour identical except the winner-capture line also reads the older rules' capture.
2. **His calls:** the 9 flag tops (#592); #491 date (rec 10-03, cost the paid check for the cross-day theme switch) and #594 date (rec 10-05). He said "discuss tmr".
3. **Evening verifies:** #592 carry on the 17:25 ET flag scan; #505 first parent pass (17:00 ET); #506 row; #657; the #327 population guard (expect 0/0); the #655 nightly `theme_correctness_check` row.
4. Tuesday: #647 verify.

**Capacity:** ~3.9M subagent tokens today; he hit his session limit mid-day. Stagger cards.

## 2026-09-28 (Mon) mid-session save — 🔴 RESUME HERE (he is updating Claude Code; NOT a close)

**Board 48.** All work committed and pushed (`c9e924ca`).

**Do first on resume**
1. **Deploy in 21:15–22:15 ET tonight (18:15–19:15 PDT), else Tue 12:00–13:00 ET:** `deploy.sh market-agent`, then `deploy.sh execution`. Carries the extension-cap watch fix (only EPs the cap alone blocked are sent) and the claude-sonnet-5-5 price entry. **It also binds Sonnet 5.5** (resolver adopted it 18:08 ET; canary passed with both adapter rewrites). Read the delta first.
2. **Tue 09:31 ET:** first catalyst grades on Sonnet 5.5 — sane grades, no adapter errors.
3. **Tue evening:** #505 night 2 (close if heartbeat + links hold), #506 night 2 of 3, #657 night 2 of 5, #655 nightly row.

**Done today:** closed #684, #685, #592; filed #686 (Sept re-read, 10-16) and #687 (depth trail, Sat 10-03); his rulings recorded (#592's 9 tops stand; #491 → 10-03; #594 → 10-05; late-alert window change refuted; safeguard-blocked EPs stay in every EP study); first live +8R partial (KOD) verified at the broker.

**Open for him (not urgent):** #655 — both halves signed and the scorer is live; ask where the funnel-map strand should live before closing it.

## 2026-09-28 (Mon) CLOSE — 🔴 RESUME HERE. Supersedes the mid-session save and the 09-27 close above.

**Board 48 → 48** (closed #684, #685, #592; filed #686, #687). Growth gate held.

**Shipped and verified today**
- **#684 closed:** no gap-day feature marks the EPs that run big (670 scored candidates, one pass at chance rate); the score in force was neutral on runners. Follow-ups: live-entry frame measured (upper bounds); late-alert option REFUTED by the independent check (no entry-window change); his forks — September re-read yes (#686, 10-16), rejected-runner lane not yet.
- **#685 closed:** his hybrid trail on 79 real EPs — no rule beats or loses to today's stop once FTK/INFQ move; depth variant (sell at once 1 × ADR below the line, else at the close) is the lead → **#687** (backfill decides Sat 10-03; forward tracker on every real EP).
- **#592 closed** on tonight's scan (IRD, PBF kept carried tops); his ruling: the 9 stable-anchor tops stand.
- **Rulings:** #491 → 10-03 (price the cross-day theme switch); #594 → 10-05; safeguard-blocked alerts always IN EP study populations (memory `real-eps-regardless-of-safeguards`).
- **First live +8R partial** (KOD, 1 of 5 shares at $85.125; broker stop 4 shares at breakeven) — verified at the broker.
- **Extension-cap watch:** sends only EPs the cap ALONE blocked (SVRN 09-21 failed the $1M dollar-volume floor anyway); sample counter now counts the 50–75% band only (23, was miscounted 104); each name sent once.
- **Sonnet 5.5 bound** on all three services (10 roles; Opus 5.5 on 2 judges); canary passed; KOD catalyst re-graded game_changer through the live call; price $2/$10 added.
- **#658 DEFECT FIXED + DEPLOYED ~21:50 ET:** the co-movement test could not price the assignment pool, so the sector label kept deciding cross-sector names (8 rejections since the swap, incl. IREN 09-17, CIFR 09-21/09-28 — CIFR co-moves 0.875).
- Theme first nights: #505 parent pass 3 links (only on CHILD_OF), #506 row + brief line, #657 night 1 clean, #655 nightly row, #327 guard 0/0.

**Tuesday 09-29 — in order**
1. **09:31 ET:** first live catalyst grades on Sonnet 5.5 — sane grades, no adapter errors, no noise pages.
2. **Evening:** #505 night 2 → close; #506 night 2 of 3 (tell him its check date moved to 09-30 — self-tagged `[ok:]`); #657 night 2 of 5; #658 — expect `assignment_comove_admitted_over_sector` rows for converts and sector skips only for genuinely unjudgeable names; #655 nightly row; #647 verify.
3. #655: both halves signed, scorer live — ask where the funnel-map strand should live before closing.

**Capacity:** ~3.7M subagent tokens today.

## 2026-09-29 (Tue) mid-session save — 🔴 RESUME HERE (after the advisor review; CLOSE not yet run)

**Wednesday 09-30, in order:**
1. **09:31 ET** — first live EP theme-fit on the new prompt (Sonnet 5.5, no reasoning field). Read `mi_ep_theme_belonging_shadow` for 09-30: fits end confirmed/rejected with a non-empty `fit_rationale`; zero `fit_unjudged` on shortlisted names with a description (#689).
2. **17:00 ET theme run** — first real night on the 5.5 package: #689 night 1 of 3 (0 `assignment_error`), #505 night 2, #658's fix first run, #655 scorer row, #506/#657 night 3.
3. **18:00 ET crypto ingest** on the new `COINGECKO_API_KEY` (CoinGecko began refusing keyless calls 09-29; 09-29 re-run filled: 214 universe / 337 scored).
4. Sat 10-03 #687/#688/#491/#519 · Sun 10-04 #690 (test new models on our real prompts before adopting).

**09-29 evening:** Sonnet 5.5 refused every theme prompt that made it write its reasoning out (assignment, 6/6 parent checks, synthesis, 40/40 EP fit checks; no EP alerted that day). Fixed and shipped on his sign-off (c291cb62, deployed 21:16 ET both + execution; live: MSTR → Bitcoin Treasury, parent check answered). Evidence: `docs/analysis/689_sonnet55_theme_package_2026-09-29.md`. Guard: `tests/test_no_reasoning_first_prompts.py`. ~$5–7 of probe spend bypassed the cost meter (not in `api_usage`).

## 2026-09-29 (Tue) CLOSE — 🔴 RESUME HERE. Supersedes the mid-session save above.

**Board 48 → 48.** Closed #353 (consolidation entry not graduated, his ruling), #197 (cap+1 slot retired, his ruling), #647 (machine-text alerts verified). Filed #688 (base risk 1%→2%, Sat), #689 (theme jobs on Sonnet 5.5 — deployed, verify 09-30 → 10-02), #690 (test a new model on our real prompts before adopting it — his ask, Sun build).

**Wednesday 09-30, in order** (same as the mid-session save):
1. **09:31 ET** — first live EP theme-fit on the new prompt: `mi_ep_theme_belonging_shadow` 09-30 rows end confirmed/rejected with a `fit_rationale`; zero `fit_unjudged` on described, shortlisted names (#689).
2. **17:00 ET** — first full theme night on 5.5: #689 night 1/3 (0 `assignment_error`), #505 night 2, #658's fix first run, #655 row, #506/#657 night 3.
3. **18:00 ET** — crypto ingest on `COINGECKO_API_KEY` (free Demo plan: ~4.6k of 10k calls/month).
4. Sat 10-03: #687 build (depth rule behind a toggle + the 16:45 exit bugs), #688, #491, #519 · Sun 10-04: #690.

**Standing:** Fable capacity ~4% (09-29 07:30 PDT) — no Fable spawns until it resets; every Sonnet role on claude-sonnet-5-5 (`_ROLE_OVERRIDES` empty). New rule, gated: no prompt may ask a model to reason first (`tests/test_no_reasoning_first_prompts.py`).

## 2026-09-30 (Wed) mid-session save — 🔴 RESUME HERE (after the advisor review; CLOSE not yet run)

**Board 47** (closed #506). **Tonight 21:16 ET deploy** (both + execution): #690 real-prompt replay before adopting a model; #635 commit A (scheduler-side silent failures); alert-noise changes (delay-miss page retired; morning real-time-miss digest silent on zero genuine misses and now pages on a failed read; catalyst-tier monitor pages only when a revert could matter); secret redaction no longer masks "Basic Materials". Post-deploy import/commit check at 21:35 ET.

**Thursday 10-01:** (1) `logs/llm_samples/` has a theme_engine key (market) AND an ep_detector key (execution) — #690's positive check; (2) 17:00 ET #689 night 2 of 3, #505 next 6 pairs (~25 left → 10-07), #655 row, #657 night 4; (3) build slot free → #121 forward, or #663 (money-path, better Saturday).

**Saturday 10-03:** #687, #688, #635 commit B (branch `635-silent-failures` @ def8a298, rebase), #580 0%-breadth fix + newborn breadth fill (replay first), #663, #491, #519.

**Rulings today:** #580 one-sided theme trim STAYS (leaders light a theme up); #690 hold only on refusal/error/unreadable, changed answers → digest; alert noise: page only when there is something to act on.

## 2026-09-30 (Wed) CLOSE — 🔴 RESUME HERE. Supersedes the mid-session save above.

**Board 48 → 47** (closed #506 theme-hierarchy health check). **Shipped + verified today:** #580 display half (breadth + member count on /themes and the dashboard, same ranking, 0 of 79 positions differ — midday window); #690 real-prompt replay before adopting a model, #635 commit A, the three alert-noise changes and the "Basic Materials" redaction fix (21:16 ET window — server on 8a1562d2, all three services restarted, every changed module loads, market + execution can write `logs/llm_samples`).

**Thursday 10-01, in order:**
1. **#690 positive check:** `logs/llm_samples/` holds a `theme_engine:*` key (market-agent) AND an `ep_detector` key (execution, after an EP grade). No execution key after a graded day = the WOULD-FAIL-IF.
2. **17:00 ET:** #689 night 2 of 3 (0 `assignment_error`, no refusals); #505 next 6 pairs (~25 left → 10-07, 2 themes still unassigned); #655 nightly row (G4 small themes 11.6% vs 10% bar on 09-30); #657 night 4 of 5; #658 watch.
3. **Free build slot:** #121 (Telegram formatting) forward from Friday.

**Saturday 10-03:** #687 depth-rule exits + 16:45 exit bugs; #688 risk 1%→2%; #635 commit B (branch `635-silent-failures` @ def8a298, review PASS — rebase onto main, deploy both + execution); #580 0%-breadth decay fix + newborn breadth fill (replay which themes fade / which EP alerts lose the +10 first — money path); #663; #491; #519.

**Rulings today:** #580 one-sided theme trim STAYS ("strongest are the leaders that may be what lights up a theme"); #690 hold a job on its current model only on refusal / error / unreadable, changed answers go to the digest; alert noise — page only when there is something to act on (delay-miss page retired, morning digest silent on zero genuine misses, catalyst-tier monitor only when a revert could matter).

**Standing:** Fable ~4% (09-29) → Opus/Sonnet cards only; every Sonnet role on claude-sonnet-5-5, `_ROLE_OVERRIDES` empty, no role holds.

## 2026-10-01 (Thu) CLOSE — 🔴 RESUME HERE. Supersedes the 09-30 close above.

**Board 47 → 50** under his carryover ("approved"): three tasks filed on his word — #691 (monthly sweep: 7 of 12 checks unclassified, every `/audit <topic>` link dead, stale judge footer), #692 (M&A filter wrongly blocked 10 of 11 in September — his labels, only ACVA a real buyout; ground truth `docs/analysis/mna_filter_operator_labels_2026-10-01.md`), #693 (Sonnet 5.5's thinking-off switch is `between_tools`; our adapter drops the param so four theme jobs think in full; plus two scratchpad-first Sonnet prompts). **Deployed:** #121 (Telegram HTML) 21:16 ET, both + execution, server 56ecfc46, imports ok in all three, shell formatter escapes on the host.

**Tonight's readings:** #689 night 2 of 3 PASSED (15 batches on 5.5, no refusals); #505 6 pairs (1 linked, 0 errors); #655 G3 89.3% and G4 12.2% both fail their bars; #657 night 4 of 5; #690 capture confirmed (17 call-site keys); crypto ran (213).

**⚠ CAPACITY CONSERVE until Fri 10-02 08:00 PT** (his word) — no subagent cards before then.

**Friday 10-02, in order:**
1. #121 verify: 0 `telegram_markdown_fallback` / `send_failed` rows since 21:16 ET 10-01, migrated surfaces observed as HTML.
2. After 08:00 PT: #690 simulated release (a real model id through the pre-adoption replay → a verdict per job + one digest Telegram); #687 ONE cut-back round (scope audit, revert generalized hunks, his 4 rulings, OFF-path byte-identical test).
3. 17:00 ET: #689 night 3 → close per DoD; #657 night 5 → close per DoD; #505 next pairs; #655 row.

**Saturday 10-03:** #687 (or commit A alone); #688 risk 1%→2%; #635 commit B; #580 0%-breadth fix; #691; #692 (replay + his sign-off before deploy — THE LINE); #693 (after #689 closes); #663; #491; #519.

## 2026-10-02 (Fri) CLOSE — 🔴 RESUME HERE. Supersedes the 10-01 close above.

**Board 50 → 46** — closed #690 (new-model replay: practice release gave a verdict per job, held two, one digest sent), #689 (theme jobs on Sonnet 5.5, three clean nights), #657 (the tape decides removals, five clean nights), #121 (Telegram on HTML; his "what i saw looked fine"). Pulled into Sun 10-04 on his word: #598, #466, #394.

**Built, not deployed (Saturday):**
- **#687** branch `687-depth-rule` @ 42961e94 (rebased on main 97b08d51): cut-back round + his 10-01 rulings + his 10-02 rulings (ii) profit take left resting, (iv) a partial loss counted once; toggle-OFF convergence test (31 scenarios) green; suite 9410. Deploy both + execution with the depth toggle OFF → Mon–Tue paper rehearsal → his final yes. Follow-ups after the ship (his rulings): (i) flat vs unreadable broker read; (iii) sell-at-market at the six other stop sites.
- **main** already carries 62f45ade: the intraday "position unprotected" page sends again (it never did — ETON 08-14 missed) + #690 holds name the failing job. Ships with Saturday's deploy.
- **#692** branch `692-mna-target-question` @ 926f1a68: his seven rulings; paid replay (234 calls, $1.69) — 102 of 137 blocked days released, 35 still blocked, 3 newly blocked (ROKU), his 25 labels all held. **HIS SIGN-OFF FIRST** (THE LINE): page https://claude.ai/artifact/3AUhVyGCBa554w3NztgfZs — he reviews Saturday morning; then deploy market + execution.
- **#693** branch `693-thinking-between-tools` @ 761b11d3: thinking-off = between_tools on 5.5; refusal names its category; containment + synthesis notes after the verdict; measured −34% output tokens (~1¢/night). Deploy market + execution.

**Saturday 10-03:** his #692 sign-off → deploy batch (#687 OFF, #692, #693, main's 62f45ade) both + execution; #688 risk 1%→2% (his ruling 09-29); #635 commit B; #580 0%-breadth fix; #691; #663; #491; #519. **Sunday 10-04:** #598, #466, #394.

**Standing:** capacity full again after 20:00 PT 10-02; every Sonnet role on claude-sonnet-5-5.

## 2026-10-03 (Sat) CLOSE — 🔴 RESUME HERE. Supersedes the 10-02 close above.

**Board 46 → 44** — closed #691 (every monthly-sweep check in a named group; /audit opens each stored run — verified from his Telegram paste) and #663 (the EP scan result keeps its shape when the post-scan ceiling cancels the advisory; 20/20 suite runs).

**Shipped Saturday (both + execution each time; server now d6bd7199, deployed Sun 10-04 ~03:30 ET):**
- #687 depth exit (toggle OFF) + his rulings; then ruling (iii): sell at market when a stop is refused because the price is already through it, at the six other stop sites.
- #693 thinking-between-tools; #688 base risk 2% (his "go 2%"); #635 commit B; #580 0%-breadth fix + breadth at birth; #692 + #692b M&A filter (his sign-off; judge eval 36/36); #598 flag digest transitions; #466 zero-tolerance swallow gate (+2 NameError fixes); #394 coil board buyout screen + orderliness display; #491 re-homing pass.
- Last thing: his "review and simplify of all today's work" — four review cards, 9 defects fixed (M&A release now filtered on its merit grade; re-poll merit carry; no-merit row once/day; `mna_pin_unreadable`; review-script join; first-seen pinned coil kept off the board; birth-gate log line; fill page no longer claims a breakeven stop a plain limit lacks; news-source parse count), 5 simplifications; suite 9,927.

**Monday 10-05 = the first live trading day for all of it.** The check table (09:40 ET) is on the #687 / #692 / #394 / #491 PLAN lines as EXPECT / DONE-WHEN / WOULD-FAIL-IF.

**Sunday 10-04 (his ok, one at a time, start on his word):** #655 failing G3/G4 checks; #598 flag-board M&A screen + /flags header; #687 flat-vs-unreadable broker read; #686 pre-registration; the chart-eval adapter fix.

**Standing:** prod DB reads from the laptop are blocked by the permission classifier — ask him to run them (`! ssh ...`). #519 chart pilot parked to 60 closed trades (data-gated review `chart_pilot_rerun_60_closed_trades`).

## 2026-10-04 (Sun) CLOSE — 🔴 RESUME HERE. Supersedes the 10-03 close above.

**Board 44 → 44** (no closes; no new tasks). Server + main = 73dc7089 (deployed 17:07 ET, both + execution, logs clean).

**Shipped Sunday (his list, one at a time):**
- #655 (theme correctness): his "aligned" — a weak-Fading theme under 3 members retires the night it is weak (toggle `theme_small_fading_retire`, ON), after re-homing; bug E fixed (a re-promotion over a Retired tombstone goes through the birth gate). Rule 2 (retire themes failing the random-basket test) WAITS: re-measure after #491's third night (Wed 10-07).
- #598: the flag board's buyout screen covers TIGHTENING; /flags and /htf no longer call a stage a setup. $0 replay: in 90 days only FBRX (a known buyout) would have been caught.
- #687 ruling (i): a flat broker read places no stop (restore + ruling (iii)'s sale); his ruling (a): the 17:00/19:00 coverage repair reads the broker and places nothing when flat; its page names the flat broker.
- #686: the September-block read is registered and frozen (hashes pinned); it refuses to run before 10-17.
- Chart-judge eval goes through the shared model adapter. Review-and-simplify pass on the day: 3 tidy-ups, suite 9,984.

**Monday 10-05 = first live day for Saturday's and Sunday's work.** Checks are on the #687 / #692 / #688 / #655 / #598 / #491 PLAN lines (EXPECT / DONE-WHEN / WOULD-FAIL-IF). #687's depth-exit paper rehearsal runs Mon–Tue, then his yes/no on going live — no further change on that path before the rehearsal.

**Standing:** Fable capacity at 93% for the week — route the rest of the week to Opus/Sonnet. Prod DB reads via psql are blocked by the permission classifier; read-only probes through the app container work.

## 2026-10-05 (Mon) CLOSE — 🔴 RESUME HERE. Supersedes the 10-04 close above.

**Board 44 → 45** — closed #466 (silent-failure baseline at zero, gate zero-tolerance); filed #694 (EP shortlist volume fix) + #695 (two never-written columns) on his "go with rec", carryover 1 on his authorisation. Server + main = 571241c7 (deployed 21:15 ET, both + execution).

**Monday (first live day):**
- Morning checks clean; #594 chart sample #3 rebuilt on real EP days and ruled 10/10 (his reasoning in operator_shared_notes.md); theme-assignment cost kept on his "yes but monitor costs" (tripwire > $1/night).
- #687 paper rehearsal Day A ABORTED — the noon deploy's G6 preflight swept its paper orders. Restart **Tue 10-06 09:35 ET; no deploys until Day B ends Wed ~09:40 ET**, then his yes/no on going live.
- His rulings: sector-cap churn option (a) — keep a theme whose stocks don't co-move with the group's top theme (build Sat 10-10, on #655); rule B gets a one-night wait (deployed tonight); #693 validator replay with thinking on (~$1, Sat); #694 — he wants SEVERAL tie-breakers tested before choosing (list on the line).
- Evening alerts: the dead-column page was the sweep racing its writer (fixed: #543 two-step); the cooldown page was real (a big clean-up night; 4 removals look wrong). Found: the pre-open EP shortlist has been cut A→Z on crowded mornings since 08-22 (#694), and the 09:00 tick runs twice daily (on #694).
- HUT and CIFR now sit in no theme (rule B retired their home) — #491's P2 can only pass via discovery.

**Tue 10-06 night checks:** #655 B rows all `prior_members` < 3 + G4 ≤ 10%; #543 sweep log 'K suspect', no page; #580 / #693 night 2; #598 PURR not re-announced. Evidence for all of today: `scripts/probes/_1005/`.

**Standing (⚠ SUPERSEDED 2026-10-10 — capacity is back to full, Fable available):** Fable at 93% for the week — Opus/Sonnet only. Saturday 10-10 build slot: #694 test then build, #695, #693 replay, #655 option (a).

## 2026-10-06 (Tue) CLOSE — 🔴 RESUME HERE. Supersedes the 10-05 close above.

**Board 45 → 41** — closed #688 (2% risk on CEG, the first live entry since the switch), #394 (coil tune, verified live), #580 (breadth beside strength, 0 NULL two nights), #635 (F5–F13 surfaced + mutation-proven, quiet Mon–Tue). Server 571241c7; main has three small fixes queued for Wed noon (acting EP-bar labels 0566ae36, live-only open trades dffea502, second-opinion ceiling 3e8c8668).

**#687 depth exit — pulled forward on his "move it to Wednesday":** Tue's paper Day A failed (4/5/4: harness fired steps seconds after the buys; one REAL gap — a refused exit's single stop-restore attempt failed while the broker still held the cancelled stop's shares, ~40 s bare until the watchdog). Restore-retry built + reviewed + R1 (an INFO step that tries to make the retry fire live) on branch `worktree-wf_ab25af87-43d-1` @ 271dc904 — merge AFTER the Wed noon deploy, deploy Wed 21:15 ET both + execution; Thu 10-08 09:35 Day A (docker cp the new script first), Fri 10-09 Day B + his go-live call.

**His rulings / directions today:** #327 (2): H10 + H11 run (H10 holds — stops rank differently in capped dollars; H11 fails), H6–H9 Sat. #694: test several tie-breakers before choosing. Book (Qullamaggie) excerpt captured + test map, no changes. #624: history replay done (2.5% ≥ 3R on 279 trades, mean −0.42R); he names the catalyst as the gap → history can't rebuild it → PAPER LANE (live EP path, cap < $500M, paper) design + build Sun 10-11. #692: Polygon lost Benzinga mid-June → the deal headline scan also reads Alpaca/Benzinga ($0), Sun 10-11.

**Waiting on him:** #658 15-day read — P1b missed (tape removed 119 label-matched members vs added 45); keep, or sample 20 removals first.

**Standing (⚠ SUPERSEDED 2026-10-10 — capacity is back to full, Fable available):** Fable 93% for the week — Opus/Sonnet only. Saturday 10-10 is overloaded — #327 H6–H9 and the #694 tie-breaker test are $0 and could move to Thu/Fri.

## 2026-10-22 (Thu) CLOSE — 🔴 RESUME HERE. Supersedes the 10-21 close below.

- **Board 22 → 22** (no closes, no new tasks). Server 0a76e61b after tonight's deploy (`deploy.sh market-agent` then `deploy.sh execution`,
  21:17–21:28 ET, both exit 0, the box held 2.2–2.8 GB free; a 4 GB swapfile was added after the noon deploy froze the box).
  - #706 deployed: the rendered `/trades` was checked against the broker on IRON.
  - #655 deployed: its checks run on Friday's rescore.
  - main is ahead with the /simplify cleanups to #655 / #706 (behaviour-identical, suite green). They ship with the next `deploy.sh
    market-agent`.
- **#705 (breakout setup), today's reads, all $0, each verified by two independent agents (corrections applied in the docs):**
  - (1) **The A+ rating:** frozen and read once per era. CAN'T TELL × CAN'T TELL → not recorded. The rule named RS-alone as the next
    test; that test is frozen (`2df57aa9`) but HELD, not run, on his breakout ruling.
  - (2) **R decomposition** (`cb_r_decomposition_2026-10-22.md`).
  - (3) **His breakout definition** (`cb_breakout_definition_2026-10-22.md`): our trigger is early — the base high is cleared later on
    70–76% of fills.
  - (4) **His math check:** +2R before the stop on only 31% / 27% of trades (break-even 33%).
  - (5) **Market-trend split:** say uptrend / downtrend, not bull / bear. Lagging averages mislabel the 2020 V-bottom.
  - (6) **Big-winner recall** (`cb_big_winner_recall_2026-10-22.md`): half to two thirds of the doublers start as a measurable breakout.
    We watched under half, and the stop ended 3 in 4 of our triggers before half the move.
  - (7) **Stop × re-entry** (`cb_entry_stop_retry_2026-10-22.md`): a 1-ADR stop with 2 retries holds ~45% of the good doublers to half
    their move, but the exit keeps a median 5%, and every real breakout's book is flat / losing like matched stocks.
  - **Scope:** the "no edge" statements are DRIFT plus the daily-bar race, unfiltered. He rejected "no edge in breakouts"; the docs
    say so.
- **His rulings / words today** (all in `operator_shared_notes.md`):
  - AMRX belongs to the breakout setup. His 30% vs 25% fork is open on #705 — do not re-raise.
  - The labels are Qullamaggie's own stream grades (A+ / "needs a few more days"). His chart-grading ask is withdrawn.
  - A breakout = leaving the consolidation into expansion.
  - The edge = selection + asymmetric risk / reward.
  - Cut ~90% of the trades.
  - Attack from both ends: Track A fewer breakouts, Track B keep winners with small losses — one combined registered test on the
    sealed 2025–26.
  - Trail variants: decisive break / quick reclaim.
- **Fri 10-23 (builds continue, his word):**
  - the 8 verify-dues: #697 Flag Bases render, #706 dashboard + first skip morning, #314, #491, #624, #695, #701, #704;
  - the trail-variant read (Track B);
  - the caption extraction of Qullamaggie's graded moments (Track A, outcome-free);
  - #314's replay plan fixes (survivorship blockers).
  - Check capacity before launching the two workflows (today ≈ 3M+ subagent tokens).
- **Sat–Sun:** the combined test's registration; the #314 replay; the #707 vault planning with him.
- **Lessons:** [[prove-two-numbers-measure-the-same-thing]] — I called a reach-time "the move starts 5–6 weeks later", he built on it.
  [[dont-defend-the-status-quo-with-cost]] — "no edge in breakouts" overstated a drift-only measure.

## 2026-10-21 (Wed) CLOSE — 🔴 RESUME HERE. Supersedes the 10-20 close below.

- **Board 21 → 22:** closed #703 (single 09:00 scan, three weekdays; the 09:00-tick-alert case unexercised, his "ok"); opened #706
  (his `/trades` + dashboard stats + the duplicate ORB skip message) and #707 (the trading knowledge vault — on his signed carryover
  "i sign off"). Server 25fabf93; main ahead with docs / plan / research code only — no deploy needed.
- **Checks:** #540 still no broker rejection (verify → its 11-30 deadline); #697 item 4 DONE-WHEN met (first stamps LIFE + HTFL;
  verify → Fri 10-23 Flag Bases render); the SPCX duplicate skip message traced to two callers (bar stream + 09:31 fallback) → #706.
- **L2 cooldown anomaly (36 vs 11):** the sector cap absorbed the broad oil & gas theme INTO its own newborn 4-stock refiners
  sub-theme (score order), tape co-movement admitted drillers / E&Ps, Wednesday's description check removed 18. HIS RULING: Saturday's
  #655 build = direction (never absorb into a sub-theme of itself) + the description check on both move paths. Expect Friday's rescore
  to strip the 8 tankers absorbed tonight.
- **His ideas recorded:** breakouts need an A+ RATING (rank, top few a week) with secondary indicators (group strength every era;
  themes from 2026-03 only) — #705's round-2 read, a fixed pre-named score; the knowledge vault (#707).
- **Weekend plan + drop order:** the WEEKEND PLAN section in PLAN.md (Fri prep / Sat / Sun; breakouts + HTF first, parabolic review
  last). Friday early starts only on his ask, before the 8 PM PT capacity reset. The stale September week plan was retired (its
  "Standing — waits on the operator" block kept; `operator_asks.py` reads it).

## 2026-10-20 (Tue) CLOSE — superseded by the 10-21 close above.

- **Board 21 → 21:** closed #702 (DoD met — holdout verdict 10-19; the shadow's first pivot-cross night 10-20: all 88 crossing
  names got entries, every fill 15 exit rows; his "Ok" on the 12-vs-15 basis), opened #705 (round 2 of the breakout research).
  Server 25fabf93; main ahead with research code / docs / plan only — no deploy needed.
- **Checks today:** #703 day 2 PASS + no watchdog page either day (day 3 Wed 10-21 → close); #655 Mon guard check PASS, row (a)
  re-read 8 of 24 (exactly 1 in 3) → HIS RULING "yes": the fold runs the description check on moved stocks (build Sat); #704
  first split night clean (7 applied at the right factor, no consumer touched; waits on the first phantom); #697 scan 2 of 3
  clean (0 stamped; scan 3 Wed); #333 every check of the 10-16/10-17 changes read (verify back to the 11-30 accrual).
- **HTFL 10-20** (his named HTF breakout): the breakout shadow bought it (ORH5 $52.30, stop $51.00, close $55.59); the HTF board
  held WATCH (no TIGHTENING licence in 5 days after five SMA20 invalidations) — recorded on #697 as a labelled miss.
- **His short-seller excerpt** (book interview, captured as rule notes in `operator_shared_notes.md`; map in
  `docs/analysis/parabolic_short_vs_shared_short_rules_2026-10-20.md`): his rulings — weekend; test SMALL CAPS too (our
  floors came from the EP lane); the dilution rule = STEALTH dilution on the horizon (warrants / convertibles the run-up puts
  in the money), not a recent offering. All on the #314 line.
- **Weekend Sat 10-24:** #705 (scaffold + golden harness, then the two reads under ORH5 + `pp`; the shadow recorder dated
  10-31 if needed), #655 fold fix, #314 five-year replay (two populations, the selection reads, 3- vs 5-day time stop) —
  each pre-registered first. Regroup with him before launching builds.
- **Wed 10-21:** #703 day 3 + close (with the watchdog line), #697 scan 3, #540 verify-date.

## 2026-10-19 (Mon) CLOSE — superseded by the 10-20 close above.

- **Board 21 → 21** (no closes, no new tasks). Server 25fabf93; main ecc9d3a6 is ahead with #702 RESEARCH code and docs only
  (runner + tests + analysis docs; the live module and shadow are unchanged — no deploy needed).
- **Checks today:** #703 day 1 of 3 PASS (one 09:00 scan); #210 week bar met (3 readable rows; DoD ~20, verify 12-07); #312
  Monday dark row verified (verify 10-26); #701 (c) verified (stale-bar skip names the 9; verify 10-23 for (b)); #697 item-4
  scan 1 of 3 clean, 0 stamped (verify Wed 10-21); #333 annual leg first night 13/13 (verify Tue 10-20: first annual
  period-end comparison); #702 shadow first run 143 watch rows, no entry yet; #314 nightly row; #704 first split night
  verdicts recorded — the three consumers' actions NOT yet read.
- **#702 research today (each pre-registered, frozen, read once, re-derived MATCH):** 2017–21 read CAN'T TELL (one +54R
  Overstock trade carries C1); the hourly-close entry FAILS on 2022–24 and loses to ORH5 on the same bases; his exit:
  the day-3 third only in profit ADOPTED (his ruling; TSLA 06-01 −0.17R → +18.5R), the whole-trade-breakeven stop LOSES
  (−0.12R per trade on C1) → carried exit = `pp`. Docs: `docs/analysis/cb_2017_21_read_prereg_2026-10-19.md`,
  `cb_hourly_entry_prereg_2026-10-19.md`, `cb_exit_partial_prereg_2026-10-19.md`; his words in `operator_shared_notes.md`.
- **His instruction (10-19):** *"reserve more major building for weekend"* — weekdays = verifies + small items; regroup with
  him before launching the next build. Weekend (Sat 10-24): the shared registered-read scaffold + golden harness (before
  the next freeze), the two remaining tests under ORH5 + `pp` (breakout-day quality at the confirming bar; the stair-step
  number), recording `pp` in the forward shadow. All on the #702 line.
- **Tue 10-20:** #703 day 2; #333 annual period-end comparison; #655 (verify 10-20); #697 scan 2; read #704's consumers.
- **Housekeeping:** idle worktrees under `.claude/worktrees/` (today's: agent-a5798ac0…, agent-ad064651…, agent-a2a10105…,
  agent-a7702f20…) can be removed. Server copy of the 2017–21 minutes at `/home/apollo/cbpre_1019_minutes` (laptop copy at
  `apollo_data/cb702_pre/minutes`).

## 2026-10-18 (Sun) CLOSE — superseded by the 10-19 close above.

**Board 23 → 21.** Closed #700 (first weekly review) and #313 (first ci_status file, ACCEPTED-PARTIAL). No new tasks.
Server = 25fabf93 (both + execution). main is AHEAD with additive #702 research code only (the `com` level, his exit arms,
the P5 primary; `ARMS` unchanged, so the live shadow's behaviour is unchanged) — no deploy needed for it.

**#702 Consolidation Breakout (the day's main thread):**
- P4 frozen (morning). His note then reopened the level: read the base's CHARACTER first, then the line.
- P4b, all $0 data: 588 stream captions + Kyna's notes mined for free, then 58 of Qullamaggie's OWN drawn lines read off
  stream frames (free Apple Vision OCR screen + free Sonnet agent readers, every line scored against the real bars —
  `scripts/probes/_qm_streams/vision_*.py`, data in `apollo_data/cb702/qm_streams/vision/`). Paid one-shot vision reads
  FAILED (42–61%, arrow lines mistaken for trendlines); vision spend $3.08, stopped on his "run free first".
- His rules captured verbatim in `docs/methodology/operator_shared_notes.md` (10-18): the line sits on the consolidation's
  CENTER OF MASS and ignores 1–3 bar spikes; sell 1/3 at +2R (or after 3–5 days, "a combo"), breakeven, trail the 10-day
  (fast stocks) or 20-day; cut stallers (turnover); breakouts do worse in bear/choppy markets.
- Finding: his line = the base's MEDIAN HIGH (`com`). But on 2022–24 no level, exit or stop turns the broad group positive
  (2022's bear carries most of the loss); the strict cell C1 (trendline) is +0.32R under his exit — top-5-dependent, 2023
  alone, chosen after seeing 2022–24. Tight bases did worst.
- **P5 primary (his "aligned")** = trendline / ORH5 / low-of-day stop / his exit + staller cut (`c3_p33_t20_cut3`), the
  article arm + `com`/`comb` + year/regime slices beside. Pins re-printed (bf399605); `holdout --dry-run` passes; NOT run.
- Data: `com` minutes fetched (57,834 pairs) and merged into `cb702/minutes` (backup `cb702/minutes_pre_com_1018`; the raw
  delta in `cb702/minutes_com_delta_1018`).

**Mon 10-19:** the five pre-registered checks (#333, #697 item 4, #701(c) QRVO, #312 row, #655 guard) + first live runs
(#702 shadow 17:48 ET, #314 inside 17:15, #703 single 09:00 scan, #704 on the first split night). Evening: confirm the
staller-cut definition with him (no +1R by the day-3 close → sold at that close), run `runner.py holdout` ONCE, an
independent re-derivation written without the runner, report. Paper only on a PASS (wiring Sat 10-24, his weekend).

## 2026-10-17 (Sat) CLOSE — superseded by the 10-18 close above.

**Board 26 → 23.** Closed #686 (none hold, Opus MATCH), #679 (outage half to tripwire `perplexity_outage_theme_window_679`), #597 / #698 / #654 (each to a tripwire: `sync_position_gone_first_real_vanish_597` widened, `plus8r_two_share_first_event_698`, `flag_breakout_first_after_close_654`), #283 (wick_fill RETIRED on his word). New: #702 Consolidation Breakout, #703 09:00 double scan, #704 split outcomes. The 25-task board audit rewrote #687 / #655 / #312 / #314 / #333 in place. Server = 61974034 (both + execution, exit 0).

**His rulings Sat:** #655 a renaming merge STORES the merged description ("Yes"; quality-guarded) · close #679 with a tripwire ("Ok") · close #597/#698/#654 the same way + kill wick fill completely · the EP-first hold is LIFTED ("free to focus on other setups and building them to shadow and paper where we see fit"; live still his) · #312 six ladder readings as built, drawdown from the current peak (the ACT step still needs its own yes) · #314 build the parabolic-short B3 shadow · #703 drop the 09:00 ep_scan tick · his note: Qullamaggie's breakout is often a down-sloping TRENDLINE break (shared notes).

**Shipped + deployed Sat:** #655 (c)/(d) + the merged description + `arm_b_merge_rename` lineage · wick fill removed (prod row deprecated/disabled) · #702 P1 module + P1b harvest + P1c trendline + HTF report cell + P2 runner + the forward SHADOW recorder (job 17:48 ET mon-fri; SIC cache seeded on prod) · #314 parabolic-short B3 shadow (inside the 17:15 job; read-only borrow check via the facade; 0 climax candidates in the last 30 days) · #703 OrTrigger · the /simplify pass (7 pinned backtest hashes identical). HTF paper read = NO-GO for now (`htf_breakout_paper_graduation` resolution_2026_10_17).

**#702 state:** discovery 2022-03..2024-12 shows no edge on the primary triple (C0 -0.19 to -0.23R; C1 -0.05R on the trendline, n 79; HTF cell worse; the QQQ phase rule does not separate; median -1R). Holdout C1 ORH5 filled = 31 on the trendline (19-21 horizontal). P4 must: state that the "same sign in discovery" pass bar cannot be met as written, look at stop size (his call), re-print the freeze pins.

**Sun 10-18 (build day):** first #700 review (08:00 ET) → close #700 · first ci_status/selection_replay file → close #313 (ACCEPTED-PARTIAL) · #702 P4 freeze step · #702 minute-fetch outage fix (`raise_on_error`) · #704 split outcomes · his personal Trading Journal tab fixes (separate from Apollo: memory `personal-trading-review-2026`).
**Mon 10-19:** the pre-registered checks (#333, #697 item 4, #701(c) QRVO, #312 row, #655 guard) + #702 shadow first run 17:48 ET + #703 first single-09:00 day + #314 first 17:15 shadow run.

## 2026-10-16 (Fri) CLOSE — superseded by the 10-17 close above.

**Board 28 → 26.** Closed #693 (second clean full validator pass: 140 calls, 0 errors, 0 cut off, 9 removals; the Mon 10-12 night is the other) and #598 (its DoD met live; the screen arm closed on its own written zero arm — 10 trading days, 0 flag-screen blocks — with the tripwire `flag_mna_screen_first_fire_598` carrying the first real block). No new tasks. Server = 291cb305 (21:15–21:21 ET: `deploy.sh both` exit 0, then `deploy.sh execution` exit 0; symbols grepped in apollo-market AND apollo-execution; `mi_flag_candidates.post_breakout_from` / `days_since_breakout` exist; 0 error rows after boot). main = server + PLAN/probe commits only.

**Shipped + deployed tonight (pulled from Sat on his "go"):** #697 item 4 (post-breakout state) · #333 FMP /analyst-estimates removal + the yfinance annual 0y/+1y leg + the AEHR fiscal-year guard (EDGAR's year end disagreeing with the last 10-K → skip, never mislabel; 176-ticker cross-check: 304/304 labels and values = Yahoo's raw data; IBM = Alpha Vantage within 0.03%) · #531 theme-guard false alarm (a member another rule removed the same night — sector-outlier strip, validator — is not paged as an RS prune; IBP/HAYW/OKLO were all strips) · #701 (c) the coil scan skips names with no daily bar for 3+ sessions (QRVO + 8 others; no fresh name skipped).

**Answered tonight (no action):** "detectors gone quiet" for the Family A Confirm recorder (the 10-16 wording "consolidation breakout recorder" meant Family A Confirm — it is NOT the #702 Consolidation Breakout setup, a different setup with its own tables, `docs/setups/consolidation_breakout.md`) = a quiet tape, not a defect (a read-only replay reproduced 21/21 logged September fires; October's only fire, SYNA, was correctly blocked as a deal target) · the Apollo Trades dashboard ImportError = a stale Streamlit Cloud module; his reboot fixed it · dashboard R figures checked on the 23:30Z export (KOD +5.87R, VICR +7.30R; 90-day avg +0.14R, YTD +0.00R).

**Evening reads (all filed on their lines):** #312 ladder first scheduled run verified (values as registered; next verify Mon 10-19's row) · #624 heartbeat 5 + week read (quiet, 0 errors; next Fri 10-23) · #701 (a) met · ranking read (AAOI + HUM matured; unchanged; next BSP 10-21).

**Mon 10-19 checks (pre-registered on the lines):** #333 annual coverage >= 85% of quarterly tickers on the 18:12 run · #697 item 4 `scripts/probes/_697_item4/verify_live.sql` after the 17:25 scan · #655 the `theme_quality_clean` note carries `explained_by_other_rule` · #701 (c) one `anticipation_stale_bars_skipped` row naming QRVO · #312 the ladder's weekday row.
**Weekend 10-17/18:** #686 frozen read · #655 churn re-measure + his table · #687 · Sun 10-18 first #700 review + first ci_status file → close #313 (ACCEPTED-PARTIAL, his ruling) · DECISION: Finnhub quarterly label drift (does `stabilize_period_end` already absorb a 52/53-week MMDD drift? a month-end snap is WRONG for quarters).

## 2026-10-15 (Thu) CLOSE — superseded by the 10-16 close above.

**Board 28 → 28.** No closes, no new tasks. Server = main as of the 21:16 ET deploy (both + execution, exit 0): #312 dark ladder, #624 /trades TICKER both books, the trades export with original stops. main is later by the simplify pass (ships Fri noon).

**Built + shipped Thu:** #312 ladder watchdog, DARK (Fable build → Opus review → fix; first row already written by the recovery re-run: live magna53 not demoted on the built reading — but the worst-ever drawdown −13.1R WOULD demote under a worst-ever reading; that is the key ruling of six before any act step) · #624 /trades TICKER shows paper + live rows (pulled from the weekend) · #697 MRNA corpus entry (his two entries, third gate, TOP rating) · dashboard (portfolio-app2): calendar in date order on phones, R from the original stop, P&L shows period + all-time, YTD default · the trades export carries hard_stop/orb_low · simplify pass on all of it.

**His rulings / input Thu:** #313 close on what shipped (closes after Sunday's first status file) · default the dashboard to YTD · MRNA = a TOP post-EP consolidation (strong EP, orderly pullback, tightened, lower volume, broke out; buy the 9/16 inside day or the 9/17 ORB) — captured in operator_shared_notes with the bars · Muninn/Bonde "9M+ shares beats RVOL" food for thought — a $0 follow-up on #686 after Saturday's frozen read.

**Reviews Thu:** #584 $50M = NO (68% crash; measure corrected to #570's gap-day-excluded column), re-read 10-22 at $100M · #545 0.25×ADR variant too early (6 of 30), predicate fixed, 12-01 · ranking read unchanged (VICR the first top-cell 20-day winner).

**Evening (verified):** #697 the discriminating hold read PASSED (GRAL held exactly one day, released, not re-armed; IOVA a second hold) — read in the main loop after the cards' prod reads were refused · #624 heartbeat 4 ran (two small caps graded for real) · #655 night 4 G3 90.8% · the cooldowns anomaly = one merge glued 17 apparel names into the furniture theme → on Saturday's #655 table.

**Fri 10-16:** noon deploy (both → execution): the job_recovery fix (design (a): persist job_first_seen, skip slots before it — the recovery back-filled the new ladder job and paged Mon-Wed) + the simplify pass · tell him: `/trades <older ticker>` now shows pre-July Alpaca-paper rows tagged 📄 (not the low-cap lane) · 16:17 ET the ladder's first scheduled run (check trigger VALUES) · #693 full-pass re-read (his addendum decides) · #624 hb5 + week read, #701 week read · #598 close · after the 23:30Z export: recompute the dashboard's R on the new snapshot (KOD +5.87, VICR +7.30, avg ~+0.14) · capacity resets 8 PM PT — the runner-rule re-cut (Fable) only after that.
**Weekend 10-17/18:** runner-rule re-cut (depth control) · #655 churn re-measure + the table (incl. the apparel dispersal) · #697 item 4, MRNA first · #686 frozen read + the 9M share-count follow-up · Sun 10-18 first #700 review + first ci_status file → #313 close.

## 2026-10-14 (Wed) CLOSE — superseded by the 10-15 close above.

**Board 28 → 28.** No closes (none was due by its own DoD), no new tasks. Server = main as of 21:16 ET (both + execution, exit codes 0).

**Shipped + deployed Wed:** 12:00 ET — #687 dead-sale P&L-leg booking (`book_dead_full_exit_leg` in both containers) + /trades 💰 badge. 21:16 ET — #313 replay CI gate [5p/7] (pulled from Thu on his word; first run matched EXPECT: selection_replay MISSING WARN, two '(not built)', OK; /app/ci_status mounted + writable) + the theme catch-all alert needs 3+ new themes (his paste; all four were real themes outside the 19 ecosystems). Dashboard (portfolio-app2, his report): Contrib column = points of the portfolio's return (was share of a near-zero total gain, read +9928%) — pushed 1c6c827, page not opened (SSO); he glances.

**Reviews Wed:** #616 ADR-stop variants — too early (7 of 30 matured; wider stops lose less but still lose; QCOM carries the upside), predicate tightened, next 12-01 · #654 re-checked (no breakout since 10-01) → 10-28 · ranking-rule read unchanged (thin).

**Evening (Opus-verified):** #693 night 3 inconclusive (removals 15, the 'neither' band) → Fri re-read; his addendum (removals <15, 0 truncations) is the bar, my 20%/40 thinking figures are a proxy · #697 night 3 pass (10-15 is the discriminating GRAL hold read) · #655 fold DONE-WHEN met; Sat churn re-measure PRE-REGISTERED on the line, one table for him · #624 heartbeat 3 survived the deploy.

**Thu 10-15:** BUILD #312 demotion ladder (ships dark; money path → Fable build + Opus review first) · #584 $50M read · #697 GRAL hold read · #624 heartbeat 4 (first lane grading on the new image) · ranking read (WOLF matures). One line to him: #313 close fork (one replay job shipped; the other two need his cost/method calls).
**Fri 10-16:** #693 full-pass re-read · #624 + #701 week reads · #598 close · #686 registration · #697 Friday early look.
**Weekend 10-17/18:** runner-rule re-cut (depth control) · #655 churn re-measure + table · #697 item 4 · #686 frozen read · #700 first live Sunday review 10-18 (also writes the first ci_status/selection_replay.json).

## 2026-10-13 (Tue) CLOSE — superseded by the 10-14 close above.

**Board 30 → 28.** Closed #646 + #649 on their own 20-day arm (63/63 evening checks examined every live position, 0 gaps; repair + page paths UNPROVEN → tripwire `evening_stop_gap_first_fire_646_649`). No new tasks. Server = 3dc24793 (Tue noon: both + execution; era-E date + strip-rate audit-only, both confirmed in the containers; drift 0). main = later: the #687 P&L-leg booking + the /trades 💰 badge — **deploy Wed 12:00 ET.**

**#687 today:** the 08:25 paper test PROVED the restore (paper sold 1 of 3 at the open; production protected the 2 held in 0.15 s; the probe looked only for a 3-share stop and printed FAIL). It found a bookkeeping gap (a part-filled dead sale's shares unrecorded). First design (lower remaining_shares) failed five Opus rounds — parked in worktree wf_a8a2e5e1-5d6-1 @ c5bf1dfa, never merge. Redesign (book exits[] leg + P&L only, never remaining_shares) passed: merged 97f06936. Era E pinned (DEPTH_EXIT_LIVE_DATE 10-13, four #631 literals). The runner-rule tripwire fired on the depth toggle → re-cut owed weekend 10-17/18.

**His rulings Tue:** #312/#313 builds → Thu 10-15 ("light weekdays pick up some work") · bookkeeping fix → Wed ("can we do that tmr?") · strip-rate alerts → audit only (asked "any action?").

**Reviews Tue:** #584 same-morning-volume NO at $10M/$25M ($50M readable 10-15, $100M 10-21) · HTF graduation check-back re-gated behind his hold (11-13) · ranking-rule read unchanged (thin).

**Wed 10-14:** 12:00 ET deploy `both` then `execution` (unpiped, exit codes, grep `book_dead_full_exit_leg` + the 💰 badge in both containers) · #693 night 3 with the FIXED check (FULL_PASS + 0 error rows, else don't close) · #697 night 3 (a COILED drop to WATCH/TIGHTENING must hold) · #655 night 3 · #624 heartbeat 3 (first after the #687 deploy) · #654 date passes (event-gated) · remove worktree wf_bda946e1-366-2 after the deploy verifies.
**Thu 10-15:** BUILD #312 demotion ladder (ships dark) + #313 replay CI · #584 $50M read · #655/#624/#697 nightly.
**Fri 10-16:** #624 + #701 week reads · #697 Friday Flag Bases early look (DoD date 10-23) · #598 close · #655 decision · #686 registration.
**Weekend 10-17/18:** #697 item 4 · #686 frozen read · #655 churn re-measure (one fold undone within a night; promote-lane free night) · runner-rule re-cut with the depth control · /trades paper display gap (#624) · #700 first live Sunday review 10-18.

**Lessons (memory):** correct a field the safety path doesn't read (a-non-converging-fix-round) · unique remote temp files for parallel probe cards · light weekdays can take build work.

## 2026-10-12 (Mon) CLOSE — superseded by the 10-13 close above.

**Board 32 → 30.** Closed #692 (deal filter; live watches carried to #701), #505 (theme parent links; Opus-upheld), #699 (paper pages reach Apollo Paper, 0 fallbacks). Filed #701 (M&A filter live week, 10-16). Server = 243018da (both + execution, after-hours window; loss line confirmed in both containers); main adds only PLAN/.gitignore since.

**#687 depth exit is LIVE** — his "go live", both rows on 09:39 ET, stamp confirmed. Monday's paper test was VOID (the stop-ACK watchdog stopped the test position at 09:00). Re-armed for **Tue 08:25 ET** (host pid 2260800, probe md5 3e2315bb…): read `logs/expiry_test_2026-10-13.stdout` RESULT at ~09:32 ET + exactly one "Stop re-placed" page in Apollo Paper. Hands off apollo-execution 08:25–09:52 ET. The report must say plainly whether the restore path the live switch depends on is PROVEN; if it fails, the fork to him is turning the live row off (his call, never fix-forward).

**Shipped Mon:** Stop-confirmed page — a stop still below entry states "a fill here loses $X/share, -N R" (his ask, PENG) · probe captures: container logs/.err gitignored (they carry chat/order/account ids).

**His rulings Mon:** go live on #687 · run the depth SQL · loss + negative R on below-entry stop pages · **#312/#313 remaining builds → Thu 10-15** ("I'm allowing light weekdays to pick up some work"; memory `light-weekdays-can-take-build-work`).

**Tue 10-13:** 08:25 #687 test → 09:32 read. Noon window: ONE commit `rule_eras.DEPTH_EXIT_LIVE_DATE = date(2026,10,13)` + the YAML era literals the #631 test names (`live_fill_counterfactuals_first_read_482`, `exit_tune_cohort_review`, `exit_tune_bull_regime_read`, `runner_rule_sweep_recut`); deploy market-agent then execution, unpiped, check exit codes. #646/#649 one-line rulings off Monday's 19:00/21:10 rows · #655 Tuesday board · #697 night 2 · #312 first non-empty-morning book check · re-run `alert_rank_shadow_out_of_sample` after the rank job.

**Wed 10-14:** #693 night 2 (close if clean; BAR = original DoD) · #697 night 3 · #655 · #654 date passes (event-gated → re-date with event tag).
**Thu 10-15:** BUILD #312 demotion ladder (ships dark) + #313 replay-everything CI (#302); nightly #655/#624/#697.
**Fri 10-16:** #624 week read (after 18:15 ET) · #701 week read (after 17:35 ET) · #697 Friday "Flag Bases" section · #598 close · #655 3-of-5 decision · #686 registration committed before its Sat 10-17 read.
**Weekend 10-17/18:** #697 item 4 · #686 frozen read · #655 churn re-measure · /trades TICKER paper display gap (#624) · #700 first live Sunday review 10-18.

## 2026-10-11 (Sun) CLOSE — superseded by the 10-12 close above.

**Board 33 → 32.** Closed #486 (Sunday-review theme readout ran live with the declared numbers) and #311 (multi-setup roadmap parked until EP works; its own-evidence rule now in CHANGE_PROCESS rule 5). Filed #700 (weekly-review noise). Server = main after the ~20:15 PT deploy (both + execution, exit codes 0, new code confirmed in the running containers).

**Shipped + deployed Sun:** #687 option (c) — paper depth sale is a DAY market order, live keeps the opening auction · #699 paper alerts → Telegram group "Apollo Paper" (chat -5382801675; his test message confirmed) · #700 weekly review cut ~56% (he approved the preview; first live Sun 10-18) · depth-exit replays (era E from the row stamp / toggle) · early open-position skip fix (his "Ship"; restores no-same-day-re-entry) · #697 items 1, 2, 5, 6 · #146 UNPARKED on his word with `triggered_from` buckets · a simplify pass (32 fixes, identity-proven).

**His rulings Sun:** option (c) · #699 · #700 rule ("informative can stay, remove noise as much as possible") · #594/#559/#698 ("go with rec" Sat night) · early-skip "Ship" · #146 unpark + separate buckets · #540 paper rejects count · #314 TI3/TI4/TI5 retired, TI6 RMV removed ("a tightness measure in consolidation, not a setup") · #311 closed · thin analyst coverage ruled out as a neglect measure (his idea "no / slowing upgrades" on #333; Bonde's five kinds of neglect transcribed). **Capacity resets Friday 8 PM PT weekly — never carry a low-capacity note past it.**

**Mon 10-12:** 08:25 ET #687 paper test (host pid 1276060) → its page lands in **Apollo Paper** → his go-live yes → noon ET he runs BOTH depth rows (paste-ready message in the pickup / magna53_ep.md 2026-10-10: live then paper, each ONCE). 09:28 #312 allocator row · 10:10 #210 TradingView job + grade-corpus rows · #313 judge rows · #694/#624/#692/#655/#505/#693/#695/#491/#699 verifies · 17:25 flag scan → `_697/verify_carry_live.sql`, `verify_hold_live.sql`, `_146_unpark/verify_live.sql`. Expect one 18:02 ET drift page Monday night (depth-era date not set yet). After verifies: #312 → event-gated + dated ETA; ask him one line: #313 re-date to 10-27.

**Tue 10-13:** set `rule_eras.DEPTH_EXIT_LIVE_DATE = date(2026,10,13)` + move the YAML era literals the #631 test names, ONE commit. Re-run the ranking-rule read after the rank job. #646/#649 one-line rulings after Monday's rows.

**Deploy procedure (10-11 lesson):** run `deploy.sh <scope>` unpiped, check its exit code (11 = scope-drift abort), then grep a new symbol in the running container before calling it live.

## 2026-10-10 (Sat) CLOSE — superseded by the 10-11 close above.

**Board 39 → 33.** Closed #359 (keep $500M), #331→#519, #529→#491, #307/#309→#594, #308 (superseded), #414 (shelved), #559 (keep both real-time switches on). Filed #697 (HTF detection fixes, 10-17/18), #698 (+8R sells 1 of 2 shares), #699 (paper alerts to their own chat). Server = main after the ~00:15 ET Sun deploy (both + execution, preflight green).

**Shipped + deployed Sat:** #687 expired-sale restore fix + Monday paper test armed (host loop pid 1276060, 08:25 ET) · #694 · #624 paper lane (toggles mirror live) · #692 · #655 fold · #486 + #313 Sunday-review sections · #313 caller name required · #598 short-base display (✅ /flags KOD) · #312 Step A (09:28) · #698 (✅ live dry run) · #210 fix card (10:10 ET job, new mi_ep_grade_corpus) · simplify pass (37 fixes, 4 of 5 new source pins → behaviour tests) · depth-exit stamp now covers magna53_smallcap (inert: 0 toggle rows).

**His rulings Sat:** #594 supply read = dead end as a filter, labelling outcome-blind from sample #4 · #698 sell 1 of 2 ("ship it") · #559 keep switches on · depth exit covers the paper lane · paper depth sale = **option (c)** (paper-only DAY market order queued 19:01 ET; paper never fills opg) — **build Sunday** · #699 paper alerts → group "Apollo Paper" (chat id -5382801675, bot confirmed in it) — **build Sunday**.

**Capacity (as of 2026-10-10; capacity resets weekly — never carry a low-capacity note forward):** back to full (his word) — Fable available for hard design/analysis; explicit model on every spawn.

**Sun 10-11:** 08:00 ET weekly review → verify #486 (30d n=14, 11 of 14) + #313 ($45.33+, "$+17 over 6 closed trades (3 winners)"), re-run `_wk1010_486/_313 run_probe.py render`, close #486 (verify-due 10-11). Build (c) + #699 (Sonnet + Opus review), set `TELEGRAM_PAPER_CHAT_ID` on the server, deploy both then execution, re-run #687 `expiry_path_test.py status` + `dryrun_two_share.py` + `dryrun_stamp.py`.

**Mon 10-12:** 08:25 ET #687 paper test → its page should land in Apollo Paper → his go-live yes → noon ET he runs BOTH depth rows (live + paper; SQL in magna53_ep.md 2026-10-10). 09:28 #312 row; 10:10 #210 run; #313 judge rows; #694/#624/#692/#655/#505/#693/#695/#491 verifies. First suspects if the shortlist order or lane rows look off: the cleanup's `_last_night_adv_map` / `_grade_admitted` lane sink. After verifies: #312 → event-gated tag + dated ETA; #313's re-date to 10-27 goes to him as one line.

## 2026-10-09 (Fri) CLOSE — 🔴 RESUME HERE. Supersedes the 10-07 close below.

**Board 40 → 39** — closed #696 (/trades shows R; his Telegram reply 10-09). No new tasks. Server = 1bbce533 (Fri noon: both + execution); main = 7e49b6ab — **Saturday's deploy ships the whole delta** listed in `docs/roadmap/weekend_build_cards_2026-10-10.md` § "Also riding Saturday's deploy" (#693 validator thinking on, #505 keyword stems + closeness parent pick, #655 (a) sector-cap keep + empty-shell fix, the simplify edits to /trades + the dead-column sweep — re-check both after deploy).

**His rulings today:** #687 go-live → **Monday** (Sat fix of the expired-sale restore, Mon-open paper test from the SERVER, live switch-on Mon noon ET on his yes) · #655 → Mon 10-12 · #694 option 2 · #505 closeness pick + 0.5 industry minimum · #693 validator thinking ON · #655 (a) cap keep-rule + self-comparison bug · weekend order: #687 → #694 → (#505/#655 already built) → #624/#692 next free slot.

**Sat 10-10 (build slot):** Alpaca maintenance 07:00–08:00 ET. Build #687 (cards §1, narrowed per the review: keep the stream branch, exclude the dead sale, background-only retry, no new lock) and #694 (cards §2), then ONE deploy (both + execution) with the post-deploy checks. Scope the #655 churn / 2–3-member themes (parked findings on its line). Arm Monday's #687 paper test as a server-side nohup loop on Sunday night.

**Also due Sat 10-10:** #215 (theme-validator over-pruning; ETA a projection at [b6] — check whether today's #693 thinking-on change settles it, then put it to him) and #491 (theme thesis-drift verify).

**Sun 10-11 (his "bring more work to sunday"):** #624 small-cap PAPER lane (price the grading slots → design → build; his spec "everything the same as current EP except market cap"), #692 deal filter reads Benzinga via Alpaca news ($0), #359 the $500M EP floor read (pulled from 10-17; the floor stays his call), and arm Monday's #687 test as a server-side nohup loop.

**Tue 10-13:** bring him an HTF scope — detection first (stage board + its reach, #598; his HTF trades as the tuning corpus); builds the weekend of 10-17/18 (his 10-09: "if we're close to complete on our EP work after this weekend, I'd like to next bring up HTF"; recorded on #397).

**Mon 10-12:** #687 paper test at the open → his go-live yes → switch-on noon ET. Verifies: #505 (asks carry overlap ≥ 0.5 or a shared stock), #655 (a kept-distinct row; the settled G4), #693 (validator removals < 15/night, no truncation), #695 (sweep still 0 dead), #694 (shortlist ranks by volume on a crowded morning).

## 2026-10-07 (Wed) CLOSE — 🔴 RESUME HERE. Supersedes the 10-06 close above.

**Board 40 → 41** — filed #696 (/trades shows R on closed trades, no attempts count; his ask, carryover 1 on his auth). No closes today. Server = dc040c7c (deployed 21:15 ET, both + execution, verified in both containers): acting EP-bar labels, live-only open trades, second-opinion ceiling, #635 F8 baseline, #687 restore-retry + rehearsal R1. ⚠ The NOON deploy was missed (fixed-duration sleeps drift while the laptop sleeps — wakes are wall-clock loops now). After the deploy, simplify commit b00386a7 touched ep_detector.py again (comments, the threshold fold, a per-tick INFO drop-count log) — ships Fri noon (rehearsal freeze Thu 09:35 → Fri ~09:40).

**Today:** paper KO/PEP flat; VICR stopped out at the open $287.23 (+7.5R) — under the depth rule it would sell at Thu's open (close $283.30 < line $292.84, depth stop $274 untouched): compare Thu. PENG caught + bought live, added to his labelled EP list; its fill sat 4.3% above the trigger (real risk +31% over budget, #482 data point). Book/trader chart notes (PENG pivot lines) captured. #635 F8 fired on every tick on the thin-ticker background → baselined (no-prev-close past 4%); the #635 close carries an addendum. #655: wait night 2 G4 12.1% (7 held), rule A hold-out → his ruling: RULE A OFF; next = scope a fix for 2–3-member themes. #597/#540 still event-gated (→ 10-21); #505 0 links in 7 runs → read by Fri.

**Thu 10-08:** 09:28 ET `status` → docker cp the new paper_rehearsal.py → in-container `day-a --dry-run` → launch day-a (R1 09:35:30, A1 10:00). VICR open vs 287.23. #327 H6–H9. F8 verify = 0 `ep_candidate_parse_error` rows. Night: #655 G4. **Fri 10-09:** Day B + his #687 go-live call; #694 tie-breaker test; #505 queue read; noon deploy of b00386a7 (diff dc040c7c..HEAD first). **Sun 10-11:** #624 paper lane + #692 Alpaca/Benzinga scan.
