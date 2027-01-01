# Theme Engine — architecture notes

> SSoT for theme-engine behavior rules. Moved verbatim from CLAUDE.md
> 2026-07-16 (#417 doc-backfill) — update THIS file in the same commit as any
> behavior change. The exclusions rule + recency cap stay inline in CLAUDE.md.
> Ecosystem layer (ADR 0032): docs/decisions/0032-theme-ecosystems.md; Phase 2-3
> design: docs/analysis/theme_ecosystem_phase23_design_2026-07-14.md.

- Bottom-up from price action — themes emerge from RS, not hypotheses
- Lifecycle: Nascent → Accelerating → Mainstream → Fading → Retired (5 fading days; **under 3 members, 1 weak-Fading night — #655 rule B below**)
- **#655 RULE B — a WEAK-Fading theme under 3 members retires the SECOND night it is under 3 (2026-10-04, operator "aligned"; ONE-NIGHT WAIT added 2026-10-05; toggle `theme_small_fading_retire`, DEFAULT ON)**: a theme whose emitted row tonight is weak-Fading — stage `Fading` AND `rs_avg IS NULL`, the row ONLY `_rescore_existing_theme`'s weak branch writes (fewer than `THEME_COVERAGE_MIN` (3) strong members and not an elite pair) — with fewer than `SMALL_FADING_RETIRE_MIN_MEMBERS` (3) members is retired tonight instead of after `FADING_RETIRE_AFTER` (5) weak nights — **but only if it was ALREADY under 3 members on its PREVIOUS persisted night** (the one-night wait, operator 2026-10-05: its latest `mi_themes` row before tonight's `theme_date`, any stage, via `_prior_member_counts` off the `existing` snapshot Step 1 already loads — no extra read; `prior_members` is on the audit row's detail). **No previous row — or only a row dated tonight, a same-day "rerun theme engine" — is NOT retired tonight**; a theme the wait spares is retired the next night if it is still under 3. **Not changed: a theme emptied to 0 or 1 member is still dropped the same night by Step 4's cap (`PRUNE_MIN_TICKERS` = 2, older than this rule) — the wait only reaches the 3+ → 2 shape.** **Themes with ≥ 3 members keep the 5-night grace unchanged.** **A Fading row WITH `rs_avg` is the scored path and is never touched** (the #368 guard: a healthy pair the score-delta or hysteresis shows Fading — 'Cruise & Expedition Travel Operators', RS 81 on the 10-02 board). **Siting**: the stage decision runs in Step 1 (`_rescore_existing_theme`, BEFORE the pools are built), so this is a SEPARATE pass — `_retire_small_fading_themes`, Step 2a.6 in `run_theme_engine` — right AFTER Step 2a.5 (#491 re-homing) and before Step 2b: re-homing moves members OUT of a weak home first and only what the tape could not place is retired, so #491's pre-registered checks read its moves. **Mechanics are the 5-night path's**: the theme is dropped from `updated_themes`, the engine-drop block synthesizes its Retired tombstone (`theme_auto_retired`, `tickers []`), and the pass appends the same `theme_retired` changelog line (`via: small_fading`, tickers = the members AT retirement → the nightly message, the funnel count, the `theme_retired` audit row). **Tombstone lineage (review fix 2026-10-04)**: because the pass runs AFTER re-homing, a `theme_member_rehomed` `'<home>' -> '<target>'` row for ONE member leaving must not become the tombstone's successor — the members still in the theme were released, not absorbed (the first build wrote `parent_theme = <target>` and an "absorbed/superseded" note in exactly that case; caught by both reviewers). The engine-drop block reads the `via: small_fading` lines: `parent_theme` NULL and a note `"retired — weak Fading at N members (< 3), #655 rule B — members released: …"` with TONIGHT's count; the re-homing target is kept as successor ONLY when re-homing emptied the home to 0 members (#491's designed pointer, identical to what the Step 4 cap drop writes for that theme with this toggle OFF). **Two stated differences from the 5-night path**: (1) `covered_tickers` and the pools were built at Step 2, so the members are released to assignment/discovery the NEXT run, not the same night (the Step 1.5 retro-sweep accepts the same lag); (2) a released name is OUTSIDE the #491 leave feeder (it reaches covered names only) and returns through discovery — so #491's P2 can pass on a judged "stay" while the name (e.g. HUT, whose 10-02 home was a 2-member weak-Fading theme) sits in no theme for a night, and a re-discovered crypto/AI name can meet P3 via name inheritance; #655's and #491's live reads must name this. A theme renamed this run (`renamed_from`) is skipped for one night (its old name is already tombstoned with the new name as successor). **Audit**: one `theme_retired_small_fading` row per retirement — summary `"<theme>: retired — weak Fading at N members (< 3), #655"`, detail JSON with the tickers — so the live check can count them; `theme_small_fading_retire_error` if the pass raises (nothing retired by it that night; the nightly never goes down). **Evidence** (study `655_study`, 2026-10-04, replayed over the 19 rebuilt nights 2026-09-08..10-02): G4 (under-3-member share ≤ 10%) failed 18/19 nights at baseline and passes 19/19 with the SAME-NIGHT form of this rule (**with the 2026-10-05 one-night wait: 16/19** — the three misses are 09-10/09-11/09-14 at 11.6/10.9/10.7%, every night from 09-15 on passes, worst 8.7%; change log 2026-10-05); cost — 579 weak-small rows in 60 days (~13.8 a night), 48 regrew into a theme (8.3% of shell-nights), 12 of them after exactly ONE shell night: those 12 restart under a new name instead of resuming. **Revert, no redeploy**: `INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at) VALUES ('theme_small_fading_retire', 'global', 'off', NOW(), NOW()) ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW();` — OFF = today's behaviour exactly. Tests: `tests/test_theme_small_fading_retire.py`. Change log 2026-10-04.
- **#655 FAIL-ONLY FOLD of 2–3-member themes (2026-10-10, operator "ok"; toggle `theme_small_fold`, DEFAULT ON — rule B's convention)**: a theme with 2–3 members that **fails G3 tonight** (`theme_correctness.compute_g3`: its cohesion does not beat a size-matched random basket's p95) is dissolved. Its members are tested against every OTHER live theme in the **same ecosystem** (`mi_theme_ecosystems`, never `E-UNASSIGNED`) with **≥ 4 members, ≥ 3 with price history**, any stage. A member passes a home when it already sits in it, or co-moves with the home's basket at **≥ `ASSIGN_COMOVE_BAR` (0.35)** — `_comove_verdict`, the test `_admit_rehomed_members` uses — and is not barred by an operator exclusion or a live validation cooldown on that home. A home qualifies when **at least half** the members pass (**1 of 2, 2 of 3**) and it clears **#505's minimum** (shares a member, or industry overlap ≥ `PARENT_PASS_MIN_INDUSTRY_OVERLAP` 0.5); the **closest** qualifying home wins by #505's key `(-shared, -industry overlap, -word similarity, -size, name)` (`_closeness_rank` — one definition the parent pass and the fold both rank by) — **not the biggest**. Passing members move into the home; the rest are **released** (they leave the theme and come back through assignment/discovery). No qualifying home → the theme stays tonight. **A passing (or unjudgeable) small theme and every 4+-member theme are never touched.** Every decision reads the board as it stood before any fold that night. **Siting** (`_fold_small_failing_themes`, Step 4d of `run_theme_engine`): right after Arm B (4c), before the engine-drop retire block — membership is final there, nothing is saved yet; a folded incumbent gets its own Retired row (`parent_theme` = the home, note names moved/released) so the engine-drop block never double-retires it; a theme born tonight that folds gets no row; #505's parent pass and `_restore_sub_theme_links` then see the folded board. **G3 inside the engine**: the random-basket control draws from the WHOLE scored universe (`mi_stock_scores` at its latest date ≤ tonight, ~2,400 names), which the engine's assignment-pool context does not hold — so the fold makes ONE more read through the engine's own loader (`_build_comove_context` — the raising core `_load_comove_context` wraps; same date, same strictly-before-tonight sessions) over that universe + the board (the read the 17:30 check already pays; the scored universe comes from `theme_correctness.load_scored_universe`, the check's own loader) and uses it for both G3 and the members' test; the other membership-test sites keep their own context; if this read fails only the fold skips (no `theme_comove_context_failed` row — that row means the membership-test sites fell back, which this does not cause). G3 runs over the live board sorted by name, so each verdict is the engine's own draw: on the 10 scope nights **11 of 1,237 verdicts differ from the stored 17:31 rows (10 of 489 small-theme verdicts), folds 77 → 80** (`scripts/probes/_655_fold_build/g3_order.out`). **Port**: the pure planner `plan_small_theme_folds` reproduces the scope replay's **77 of 77** folds on the same inputs (`scripts/probes/_655_fold_build/parity.out`). **Not in the replay (each can only reduce folds)**: the exclusion/cooldown guards; a theme holding an operator-protected (`/bypass`) member is never folded, and with no readable protected set nothing folds that night; a theme renamed this run waits a night; a theme born tonight has no ecosystem row until after save, so it is judged the next night unless its name was already mapped; a home that gains members is not re-scored until the next night. **Audit**: one `theme_small_folded` row per fold (theme, home, moved, released, already-in-home, the theme's cohesion vs random p95, the home-pick key, per-member verdicts); one `theme_small_fold_ran` row per night with a 2–3-member theme (counts: small, failed G3, folded, and why not: no ecosystem / no home / members fail / protected / renamed — what tells a quiet night from a pass that never ran); `theme_small_fold_error` if the pass raises (nothing folds, the nightly continues). A `theme_retired` changelog line (`via: small_fold`, `into`: home) puts it in the nightly message; unlike rule B it writes no `theme_retired` audit row (that loop runs before Step 4) — `theme_small_folded` is the record. **Not built (his 10-10 ruling)**: no re-make block — a folded or released group can be re-minted by the shadow-promote lane; churn is re-measured after ruling (a) on 10-17. **Revert, no redeploy**: `INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at) VALUES ('theme_small_fold', 'global', 'off', NOW(), NOW()) ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW();` — OFF = nothing folds, no extra read. Tests: `tests/test_655_small_theme_fold.py`. Change log 2026-10-10.
- **#655 (c) — A THEME THE OPERATOR PROMOTES IS NOT ABSORBED BY PASS 1.5 FOR ITS FIRST 3 THEME NIGHTS (2026-10-17, his ruling "go with rec"; no toggle — the exemption set is empty unless he has promoted something)**: Pass 1.5 (`_merge_overlapping_themes`: a theme of ≤ 3 members with ≤ 1 unique member is absorbed into the highest-scored overlapping theme) skips a theme whose EXACT name has a `theme_operator_promoted` audit row inside the window. **The audit row is the only signal**: `mi_themes.source` is `shadow_promoted` for both his `/promotetheme` and the nightly graduation (`_upsert_promoted_theme` is the one shared write path), so the table cannot tell them apart; `promote_candidate_by_name` writes `theme_operator_promoted` (summary `Operator promoted '<name>' (N members)`, + ` — already a live theme, left intact` on a noop; a noop row counts). **Window = ENGINE nights, not calendar days**: the distinct `mi_themes.theme_date`s with `source = 'live'` STRICTLY AFTER the promotion's ET date and STRICTLY BEFORE tonight's (a same-evening re-run already wrote tonight's rows); exempt while fewer than 3 have passed, so night 1 is the first run after the promotion and night 4 is absorbed as today. A weekend does not use the window (no engine row), and neither does his weekend promotion of a DIFFERENT theme (`shadow_promoted`, not `live`). A promotion made before that day's own run also covers that run (the window is then 4 runs). A name promoted twice keeps the later window. **One read per run**: `_load_operator_exempt` (ONE query: promotion rows UNION the live night dates, counted in the pure `_operator_exempt_nights_left`) runs in `run_theme_engine` just before merge 1 and the same `OperatorExempt` object goes to merge 1 and merge 2. Any error = nothing exempt tonight (today's behaviour) + a `theme_pass1_5_operator_exempt_error` row. **Siting**: past every Pass-1.5 guard, immediately before the absorb, so the row names the target that WOULD have taken it; a promoted theme that was not Pass-1.5-eligible tonight writes nothing. **Audit**: one `theme_pass1_5_operator_exempt` row per theme per RUN (summary `Pass1.5: '<theme>' exempt (operator-promoted, night k of 3); would have joined '<target>'`; detail `t=` `would_be_absorber=` `night=k of 3` `nights_left_after_tonight=`) — merge 1 and 2 share one written-set; a same-night engine re-run writes another, so the live read counts DISTINCT themes per ET date, not rows. **What it does NOT touch**: Pass 1 (overlap merge / protect-strip), the Pass-2 sector cap, the per-stock cap (`MAX_THEMES_PER_STOCK`), rule B and the #655 fold (Step 4d) can all still remove a promoted 3-stock theme — a removal by one of those is a separate finding, not this rule failing. A non-promoted theme that does not overlap the exempt theme is absorbed exactly as before. One that does may now be absorbed INTO the exempt theme (it stays in the overlap pool, so it is a valid absorber), and the exempt theme's would-be absorber, no longer gaining its members, may itself become eligible for absorption. In a 3,000-board random replay the exemption fired 796 times; in 76 of those another theme's final members changed and in 48 the promoted theme grew beyond its own members. **Design fork (his call, not taken)**: the theme could instead be neither absorbed nor allowed to absorb others; rec = keep the current design, which is how sub-theme parents (the existing Pass 1.5 exemption) already work. **Evidence**: his 10-12 promotion 'Capital Markets & Deal-Flow Re-Rating' (PWP, PAX, CBOE) was absorbed 10-13 and 10-15 into 'Exchange, Options Trading & Alternative Consumer Credit Financials' (they share CBOE) and re-graduated 10-14; by 10-16 PWP and PAX sat in no theme; 4 of 9 operator promotions since 09-01 were absorbed within 3 nights (`scripts/probes/_655_churn_1017/TABLE_FILLED.md` row c, `q4_named_cases.out` C1-C4). **Revert**: delete the `operator_exempt=` arguments (or return an empty `OperatorExempt` from `_load_operator_exempt`) — Pass 1.5 is then byte-identical to before. Tests: `tests/test_655c_operator_promoted_exempt.py`. Change log 2026-10-17.
- **#727 (a) — THE NIGHTLY SECTOR-OUTLIER ARM CAN NEVER EMPTY A THEME, AND HIS PROMOTION SKIPS IT FOR ITS FIRST 3 ENGINE NIGHTS (2026-11-16, operator "ok"; BUG FIX, no toggle)**: in the carry-forward filter (`_apply_carryforward_deterministic_filter`, Step 2a) the sector arm — `sector_outlier` + `comove_below_bar`, both of which start from "this member's sector is shared by no other member" — removes NOBODY from a theme when (1) **floor**: members − hard-arm removals (ban / cooldown / deal pin) − sector-arm removals would be under `PRUNE_MIN_TICKERS` (2) — where every member carries a different sector, every member is "the odd one out" and there is no group to be odd against (his 11-02 'Home Pest Control & Lawn/Garden Residential Services', ROL / RTO / SMG in three sectors, was emptied on 11-03 and 11-05); a theme with a real majority is filtered as before (2 + 1 still loses the 1); or (2) **his promotion**: the theme's exact name is inside the #655 (c) window above (the same `OperatorExempt` set, read once per run, now above Step 2a) — night 4 onward is filtered normally. The hard arms still apply to every theme, his promotions included, and can still strip a theme to zero. **Audit** (one row per theme per run, only when the arm would have removed someone; the detail names them): `theme_sector_filter_floor_kept`, `theme_sector_filter_operator_exempt` (`night k of 3`). Not covered: three different known sectors + ≥ 2 Unknown-sector members (two survive, so the floor does not engage), and the birth strip `_strip_sector_outliers` (same shape, no floor). Tests: `tests/test_theme_carryforward_filter.py` (`test_727_*`). Change log 2026-11-16.
- **#655 MOVE PATHS (built 2026-10-24; his rulings 2026-10-20 "yes", 2026-10-21 "Yes" and "Ok"; no toggle — two rules, theme behaviour only)**: **(1) DIRECTION — "a sub-theme sits under its parent in the sector cap; the parent holds the slot the family earned": a theme is NEVER absorbed into its own sub-theme.** In the Pass-2 sector cap (`_merge_overlapping_themes`) a theme whose `sub_theme_parents` parent falls in the SAME keyword group is processed directly AFTER that parent whatever its score: a parent listed BELOW its child is pulled UP to the child's index (`_cap_order_children_after_parents`, pure, index-based so a re-minted namesake cannot confuse it; ancestors first along a chain) — the family competes at its best member's rank and the PARENT takes the slot the child would have held (review fix 2026-10-24: the first build pushed the child DOWN to the parent's rank instead, which let two unrelated themes take both slots and the whole family be absorbed into a peer). The child holds NO cap slot while the parent is kept with a roster (the child rides under it — the routing verdict's own picture) WHATEVER the child's own rank — a child ranked past the cap sits under its parent too, where the pre-change cap absorbed it into the group's TOP theme (its parent only when the parent happened to be the top), so a cap-2 group carries its two kept themes PLUS their sub-themes (every `sub_theme_parents` link: yesterday's, #505's, tonight's splits — the cap counts families, not slices; observable: `theme_sector_cap_child_under_parent` rows on ordinary nights, and themes per keyword group above the cap) — and is never a capped theme's target — not its own parent's, not anyone's (`under_parent` + the own-child guard in the top-theme pick). Only when the parent is NOT kept (absorbed, or an empty shell) is the child an ordinary theme, judged at the family's rank against the group's real kept top. Pass 1.5 now also skips a target that is the small theme's own child (`skipped_targets` reason `direction:target_is_own_subtheme`), and the fail-only fold never dissolves a theme into its own sub-theme (`plan_small_theme_folds(sub_theme_parents=)`, fed the night's links from Step 4d — after a split night the merge-2 dict Route A mutated live; a theme whose only homes are its own sub-themes counts `no_home_own_subtheme` in the RAN row; a child folding INTO its parent stays allowed — the ruling's "folds into it"; review fix 2026-10-24: the first build left the fold open, and a 3-member parent was dissolved into its own child, which ranks first by shared members). Pass 1 already coexists parent/child in both directions. **Arm B (`theme_merge_arm` gate 3a) refuses a parent/child pair only when the pair carries the in-memory `parent_theme` field, and Step 4c runs BEFORE `_restore_sub_theme_links` re-attaches it — so a child born on an EARLIER night is NOT seen by the gate (the #471 shape); its pair goes to the adjudicator, whose PARENT_CHILD verdict keeps both.** Measured 2026-10-22 (prod, read-only): 0 of the 58 Arm B merges in 90 days joined a theme with its prior-night sub-theme, and 13 pairs were answered PARENT_CHILD. So the direction holds in practice through the adjudicator, not the gate. A one-argument fix (pass the night's `sub_theme_parents` into `propose_merge_pairs`) would make the gate see it; it is not applied because no harm is measured and it would also stop those pairs from reaching the PARENT_CHILD path. **Keyed on `sub_theme_parents` alone** — yesterday's links, Route A's live mutation in Pass 1 of the same call (the 10-19 shape), and tonight's split children. **The per-family (biotech) branch is byte-identical**: `_cap_parent_in_group` returns None for a `PER_FAMILY_CAP` group, so neither the reorder nor the sits-under branch reaches it — a same-family child that out-scores its parent still takes the family slot and the parent is dropped, as before (review fix 2026-10-24: the first build reordered biotech too and dropped the CHILD). It has no absorption target, its analogue is a drop, and the ruling did not cover it — extending sits-under to that branch is a separate decision, not taken. **The 10-19 case**: 'Petroleum Refiners (Independent Refining & Marketing)' (CVI, DINO, MPC, PSX) was born and routed PARENT_CHILD under 'Oil & Gas Price Rally…' (containment 1.00), out-scored its parent in the cap's score-ordered slot race (oil_gas, cap 2), and the PARENT was absorbed into its child (`theme_orphan_sub` then logged the parent gone); drillers, E&Ps and tankers followed it in on tape co-movement over 10-19..10-21 and Wednesday's rescore removed 18 (`cooldowns_per_day` 36 vs median 11). **Audit**: one `theme_sector_cap_child_under_parent` row per child per merge pass (child, parent, group, the child's roster and score; no `'a' -> 'b'` arrow, so no retire path reads it) — the positive observable; merge 1 and 2 can each write one, so count distinct children per night. **(2) THE DESCRIPTION CHECK ON EVERY MOVED STOCK, both move paths**: a stock the Pass-2 sector cap (`_admit_rehomed_members`) or the fail-only fold (`_apply_fold_description_check`, Step 4d) would MOVE first passes the same description check an ordinary new member gets — `_validate_theme_membership` itself (the same prompt, model, thesis-aware rule and operator shield), in a new **moved-stock mode** `removable=`: the target's roster plus the movers are shown, ONLY the movers may be refused (a verdict on an existing member is context — the Mon/Wed/Fri rescore owns those), and a refused mover is NOT moved; the validator's minimum-survivor guard (never prune below 2) is skipped in this mode, since a refusal never shrinks the target — a 1-member target refuses a mover like any other (review fix 2026-10-24: the first build admitted it through the guard with no cooldown and no record). **One batched call per absorb / per HOME** (two folds into one home share a call; a fold moving nothing makes none), never a call per stock. The tape still runs first and an unjudged or tape-rejected pair never reaches the validator (the 09-25 contract holds). A refused mover **carries the ordinary 14-day cooldown on the target** (DB row + the run's `cooldown_set`, so merge 2 and the fold do not re-judge the pair tonight and tomorrow's tape cannot re-propose it) but **no eviction record** — it was never a member: `theme_move_rejected_by_description` instead of `ticker_revalidated_out` (the #214 name guard `_name_recently_mass_evicted` counts ≥ 3 of those a day as a mass eviction of the TARGET's name for 30 days), a `theme_move_rejected` changelog line instead of `ticker_revalidated_out` (the funnel row's F4 count), and the mass-removal tripwire is not consulted (a refused cohort says nothing about the target's name). **What a refusal does, per path**: cap — the mover stays with its source, and the source is then kept-distinct / dropped exactly as a tape reject leaves it today; `_cap_keep_distinct`'s "none admitted" counts the description check, so a cohort the tape would glue into a narrower theme but whose descriptions do not fit is KEPT as its own theme (it keeps its home) instead of glued in and stripped out next rescore — the 10-15 apparel outcome — and (review fix 2026-10-24) the keep HOLDS on merge 2 and on every later night: the refusal's 14-day cooldown routes those members down `_membership_path`'s 'cooldown' path, which the tape never sees, so "judged" now counts a cooldown from the target as a refusal on record (`_cooldown_refused` — ANY live cooldown row on the (stock, target) pair counts, whichever of its three writers made it: the description check, the #491 re-homing wall (reason `moved to … on the tape`) or the Arm A flagged-pair sweep; 2026-10-22 review — a narrower reading would filter on `removal_reason`; the kept row's `judged` = `judged_tape` + `judged_cooldown`, the summary says "on cooldown N") — a WIDENING of the 10-09 (a) wording "judged by the tape" (which excluded cooldowns), required by the 10-21 "keeps its current home" (the first build dropped the kept theme homeless one pass later); declared side effect: a cohort whose members all carry cooldowns from a PRIOR rescore eviction by the target is now kept distinct instead of dropped (`theme_sector_cap_not_absorbed`), and such a pass makes no validator call; fold — the mover is released, and the fold's own "at least half pass" bar (`_small_fold_need`) is re-read with the refusal counted: a theme left under the bar is NOT dissolved tonight (it keeps its home; no second-best home is tried — that would be a second call). **Fail direction** = the validator's own fail-open: an LLM error keeps every input, i.e. tonight's tape-only move, which is the behaviour before this check (neither 09-25 objection applies: no blind union, no eviction of the target's members). **Cost**: ≤ ~10 `THEME_MODEL` calls a night (cap absorptions with ≥ 1 tape admit ≈ 1–3; folds ≤ the homes they land in ≈ 4–8), ~$0.01 each (claude-sonnet-4-6 at $3/$15 per MTok, thinking on) ≈ $0.10–0.15 a night at the ceiling, typically under $0.05; the 14-day cooldown stops a refused pair being re-judged. **Audit**: the `theme_sector_cap_absorbed` / `_kept_distinct` detail gains `tape_admitted` and `description_rejected` (and each judged member a `description: admit|reject`); the `theme_small_folded` detail gains `description_refused` (its tombstone note names them); the `theme_small_fold_ran` counts gain `desc_checked`, `desc_refused`, `desc_check_unfolded`. **Rows that stay untouched**: Pass 1, the per-stock cap, rule B, assignment and the rescore. Tests: `tests/test_655_move_paths.py` (the 10-19 / 10-20 refiners replays through the real merge with Route A, the 10-15 apparel fragment through the real fold with the real validator, Pass 1.5, the ordering helper, the moved-stock mode; 19 of 25 RED on the parent commit; the 2026-10-24 review added 8 — the pull-up order, the 10-19 shape with two themes between child and parent, a past-the-cap child under its kept parent, the kept verdict surviving the next pass, biotech byte-identical, the fold's direction guard in both directions, the 1-member target — on the first build ecf479d3: 5 RED by behaviour, the 2 fold tests RED by the new `sub_theme_parents` keyword (F3's behavioural repro was the review's probe: the parent folded into its child), the past-the-cap pin green by design). Change log 2026-10-24.
- **#655 (d) — AN ARM B MERGE THAT RENAMES THE WINNER (2026-10-17, his rulings "go with rec" and "Yes"; no toggle, theme behaviour only)**: `_run_thesis_merge_pass` decides the merged name FIRST (the adjudicator's `merged_name` through the collision guard: empty, the winner's own, or an existing/persisted theme's name = no new name) and validates the union against IT, not the winner's old narrower name, with a joined thesis (`_merged_validation_thesis`: the two themes' own descriptions, each capped at 148 chars, garbage dropped, none usable = name alone). Only after the gutted-union check passes is the rename applied. **Two things happen on that adopted-rename branch and nowhere else**: (1) **the merged theme STORES the validation text as its description** (`winner["description"] = validate_thesis`; no LLM call, nothing invented) — **but only if that text passes `_check_description_quality(merged name, surviving members, text)`, the same #125 check the #214 rename path (`_apply_mass_flag_rename`) applies before it adopts a fresh thesis; `None` (no usable description on either side) or a failing text keeps the winner's own description (today's behaviour) and the merge, the members and the rename are untouched** — it reaches `mi_themes` through `_save_themes` (`INSERT ... description`, proved by `tests/test_655d_merged_description_and_lineage.py` against the real save), so the next Mon/Wed/Fri rescore validates against it (`thesis=theme.get("description")`, read BEFORE that day's `_news_check` regenerates the text, which then replaces it). **Who sees which half:** the EP theme judge and the nightly assignment prompt read only `description[:120]` (`_assignment_theme_line`), so in the usual case they still see only the winner's own text (it comes first; a winner half shorter than 120 characters spills into the absorbed half); the Arm B adjudicator, the ecosystem mapper and the Mon/Wed/Fri validator see both halves; (2) **the rename writes a #601 lineage row** `old winner -> merged name` (mechanism `arm_b_merge_rename`): the merge pass stages the old name(s) on the theme as `arm_b_renamed_from` (a LIST — one winner can win twice in a night) and `_save_themes` writes the edge with `record_theme_rename` when the merged theme's row lands, so a `/bypass` filed under the old name protects the member under the merged name on every LATER night (`_carry_protection_to_merged_name` still covers tonight's validation call, which runs before the save; a winner that wins twice in a night carries EVERY name it has held tonight into the second validation, adopt and non-adopt branch alike). It is deliberately NOT `renamed_from`: that flag also carries the old name's `days_active` counters, skips `_canonicalize_theme_names`, the small-theme fold and the weak-Fading retire, and is recorded under the #214 mechanism — none of which an Arm B rename is. **Not carried: the ABSORBED theme's rulings** (absorption is not a rename; only the winner's old name is an edge). **Side effects of the edge, stated** (it IS a rename, so the readers of `mi_theme_renames` follow it): `get_all_theme_exclusions` — a ban filed under the winner's old name now also strips that ticker from the merged theme; `theme_correctness` latency and `judge_named_themes` lead-time treat the merged name as the winner's continuation, not a fresh birth. Full entry, EXPECT and WOULD-FAIL-IF: change log 2026-10-17 #655 (d) follow-on.
- **Engine-drop themes skip Fading**: Pass1 cap_drop / Pass1.5 absorption removals get a synthetic Retired row (`theme_auto_retired` audit; `parent_theme=successor` recovered from the pass audit events) — the 5-day Fading→Retired path can't complete under the 7d recency cap. Stub until canonicalization (R3).
- **Validation**: `_validate_theme_membership()` runs Mon/Wed/Fri. `_extract_json_object()` is depth-aware (handles nested JSON Haiku appends). Concurrency capped via `_VALIDATION_SEMAPHORE(2)` + retry-once on 429. **Thesis-aware since #368 (2026-08-04)**: the rescore, #266 birth-validation and Arm-B post-merge callers pass the theme's own description; the prompt shows it and instructs judging against the THESIS, not the name alone — a member whose CURRENT driver matches the thesis stays even when its legacy industry label differs (the 7/27 WULF/CORZ eviction class). ⚠ **The FOURTH caller — post-assignment validation inside `_assign_uncovered_to_themes` — was MISSED on 08-04 and judged every new member against the NAME alone until 2026-10-03**, when the #491 re-homing build found it on its critical path (a converted miner landing in 'Emerging AI Compute…' would be evicted the same run on "bitcoin miner"). It now passes `thesis=theme.get("description")` too — enforcing the signed rule, not a new criterion; it changes every nightly assignment's post-assignment validation, stated in the 2026-10-03 change log. `_is_garbage` theses are omitted.
- **Member pruning (#368, 2026-08-04 — rising-recovery hold; rising test repaired 2026-08-26)**: hard prune (RS<25, 1 day) and soft prune (RS<35, 3 consecutive days) both SKIP a member whose RS is RISING over the last `PRUNE_HOLD_WINDOW_SESSIONS` (6) sessions. `_rs_rising` requires **at least `PRUNE_HOLD_MIN_POINTS` (4) DATA POINTS of history** — NOT a rise of 4 RS points (RS 1.8 → 3.1 qualifies; the constant's name is ambiguous and was misread once on 2026-08-04) — and now **TWO** conditions: (1) `hist[0] > hist[-1]` (newest above oldest, the original test) **AND** (2) `hist[0] >= min(hist[1:-1])` — today is not below EVERY intermediate reading. **Why (2) exists**: (1) alone compares two ENDPOINTS and is blind to everything between, so a collapse whose oldest reading happens to be a one-day trough scored as rising — BLDR on 2026-08-25 read `[10.0, 13.8, 25.7, 29.4, 29.2, 5.9]`, a 29 → 10 collapse, held/flagged as rising purely because `10.0 > 5.9`. The oldest point is the value being compared AGAINST, so it is excluded from the floor (`hist[1:-1]`, never `hist[1:]`, which would make the clause vacuous). Short history ⇒ no hold, prune as before. Mirrors the birth gate's derived level-OR-rising cell on the retention surface; changelog type `ticker_prune_held_rising`. Backtest: 77% of rising-held names recovered to RS≥50 in 10 sessions vs 31% of the falling control (N=13 scored / 25 held, `docs/analysis/368_crypto_ai_consolidation_2026-08-04.md`).
- **Retire streak counts WEAK-Fading rows only (#368, 2026-08-04)**: `_count_consecutive_fading` counts Fading rows with `rs_avg IS NULL` (the weak branch's); a Fading row WITH rs_avg (score-delta fade / hysteresis-held recovery — the strong floor passed that day) BREAKS the 5-day retire streak. Evidence: the crypto-miner lineage re-qualified healthy 8/03 (elite pair, rs_avg 84.9) yet retired 8/04 off the held row; 14 retirements in Jun–Aug carried a healthy-held row in their terminal streak ('AI Memory & Storage': six of its last eight days).
- **Nightly THEME QUALITY check (#531, 2026-08-04, `health_checks.run_theme_quality_check`, wired into `_post_nightly_audit_job`)**: the regression guard that keeps F2/F3 above working — a theme retiring while its last-known state was healthy (Fading, `rs_avg` populated, then a silent vanish — no explicit `mi_themes` row) or a member pruned while its RS was rising over the F3 hold window. Measured against 97 real trading days before shipping: 6/165 retirement incidents and 25/164 prune-shaped exits, both hand-verified real (79% of rising-held exits recovered to RS≥50 in 10 sessions vs 36% falling control). Deliberately does NOT fire on the ADR-0025 Arm-A 2-member dissolve shape or a Pass1/1.5 engine-drop retirement (different mechanisms, F2 doesn't touch them — the latter is a named, measured gap: 4 occurrences in the window, e.g. 'AI Memory & Storage' 07-13, filed as a future candidate). Fragmentation and churn signatures were ALSO measured (251 firings/122 pairs; 42/301 short-lived names) and DROPPED as too noisy / needing neighbourhood-clustering work not yet built — full measurement + both-ways proof in `docs/analysis/531_theme_quality_measurement_2026-08-04.md`. Dedupe (audit-log-based, permanent per finding, fails open) mirrors `run_inert_sweep_check`'s idiom. **Prune guard scope (2026-10-16): only exits no other rule explains the same night** — a carry-forward sector-outlier strip or a validator removal is not an RS prune (HAYW, OKLO, IBP were all strips), see §2026-08-04 (b).
- **⛔ Arm-B Stage-A family `compute_infra` (#368) — BUILT, GATED, NOT SHIPPED (2026-08-04)**: the crypto-mining and AI-datacenter framings of one physical asset base never share a stem family, and the majority-sector fallback cannot form for converting miners (FMP splits them Financial Services / Technology / blank) — so **ZERO crypto pairs have EVER been proposed for adjudication** (verified: 0 of 99 merge events mention crypto or bitcoin, while insurance and fintech pairs ran nightly). The family that fixes that was written and then HELD, because its own pre-deploy gate ran the two frozen historical pairs through the REAL Stage-B judge and neither consolidates: **P1 (07-21) → DISTINCT** (the gate's stated hold condition) and **P2 (08-04) → PARENT_CHILD**, which on this file's own operator-signed terms is not a consolidation — the v2 prompt ruling (7/12, rulings-pack R3) exists precisely because v1 *"answered PARENT_CHILD to pure slices, which keeps both themes and leaves the fragmentation (#274's whole purpose) unfixed"*. There is also no persistence path for a PARENT_CHILD verdict today: `parent_theme` + `sub_theme_parents` are ADR 0032 Phase 2 = **#471, not built**. So the change is correct and premature. Gated on #471 Phase 2, tracked as #529. The adjudicator's real behaviour here is itself the finding: it consolidates only when the theme's THESIS TEXT names the conversion (P2's thesis said *"not bitcoin price"*; P1's read as a crypto theme with one lease headline) — which makes thesis quality, not stem families, the live lever.
- **Nightly ECOSYSTEM REACTIVATION detector (#534 D3(b), 2026-08-05, `health_checks.run_ecosystem_reactivation_check`, wired into `_post_nightly_audit_job` at 17:30 ET — after the 17:00 engine so tonight's board + ecosystem mappings exist)**: deterministic, $0, no LLM. Fires when a DORMANT ecosystem (no live mapped theme, or all-Fading, judged at the alert window's START session against the strictly-prior board, 7d liveness horizon mirroring `get_active_themes`) collects **≥3 distinct HIGH EP tickers within 5 sessions** against a **quiet 15-session trailing baseline (≤1 mapped ticker)**. Ticker→ecosystem mapping = any non-Retired `mi_themes` membership row (INCLUDING tonight's board — the engine's same-night reactive births are how new wake-up names reach the dormant lineage's e_code; the dead themes never held them) whose name is in `mi_theme_ecosystems`, else taxonomy exemplars; a SECTOR fallback was measured and rejected (it admitted two sector-label pseudo-clusters). Thresholds DERIVED from a 66-session prod replay: one incident total (E-DEF 08-04, {AMRC PLTR TSAT VOYG}, baseline 0) and the ARM+LRCX+SIMO semis earnings night correctly suppressed by the quiet-baseline precondition — the §5 "an earnings surge is not a theme" proof; derivation + hand-checks in `health_checks.py`'s #534 header. Output: operator Telegram line (`E-DEF (Defense & space) reactivating: 4 EPs/1d, no live theme`) + a discovery seed in `mi_theme_candidates_shadow` (source=`ecosystem_reactivation`, cohort in `tickers`, dormant lineage named in the thesis). **NEVER an auto-promote**: the source is excluded from `AUTO_PROMOTE_THEME_SOURCES` (#469 allowlist, by construction) and from the judge's `active_narratives` feed — visible only via operator surfaces (`include_probe=True` → /themes, /promotetheme); the birth gate owns whether a reactivation cohort becomes a theme (pinned by `tests/test_ecosystem_reactivation.py`). Dedupe is audit-log-based but RECENCY-bounded (10d — one announcement per incident; an incident self-terminates in ~5 sessions as its own alerts walk into the baseline, and the same ecosystem may legitimately wake again months later), fails open.
- **#491 M2 — SEEDED ASSIGNMENT-POOL EXEMPTION (2026-08-05, operator-approved D1)**: a ticker named in an ACTIVE Lane-2 narrative row (`narrative_cogap`) or an ecosystem-reactivation seed (`ecosystem_reactivation`, #534/#536), ≤ `LANE2_WINDOW_TRADING_DAYS` (10) trading days old and PRIOR sessions only (tonight's lane rows are written after the assignment pass — scheduler 5c), is admitted to the ASSIGNMENT pool regardless of RS floor and fetch rank, its score row fetched explicitly via `get_rs_for_tickers` (no score row ⇒ skip). Why: RS is a 1/3/6-month lookback, so a business-model pivot is under the floor by construction (B2 — every one of the ten ex-miner names under RS 70 on 08-04 while the correct live AI theme sat 3 members wide). **Fork F-D (operator-ruled): the admission scope is ONLY those two seeded sources — NEVER a raw RS band** (`db.SEEDED_ASSIGN_SOURCES`; scope + the RS-free admission signature pinned by `tests/test_seeded_pool_exemption.py`). Never admitted: covered names any stage incl. Fading (covered-exclusivity/B1 stays M-CORE's territory), just-revalidated-out names, names already in the pool. Downstream walls unchanged (assignment LLM decides fit; global bans, pair cooldowns, post-assignment F4 validation, exclusions all apply — admitted names enter the standard pool); DISCOVERY untouched at top-40. Bounded ~15/night by construction (replay over 06-26→08-05: 45 admissions/28 nights, peak 10); >15 logs a loud warning — never a silent cap. Observability: one `seeded_pool_admission` audit row per run with per-ticker trigger pointers; fetch failure fails OPEN (one night without the exemption, never the run). Known accepted gap: seeded admissions can, like any pool name, be offered [Fading]-tagged themes — the "never migrate INTO Fading" predicate belongs to the RE-HOMING PASS (next bullet, built 2026-10-03), which never targets a Fading theme; the general assignment pass keeps Fading destinations (his D4 ruling 2026-10-03: a Fading theme recovers by gaining strong members).
- **#491 RE-HOMING PASS — custody by the tape (built 2026-10-03, OPERATOR-SIGNED "Rec on all" on D1/D3/D4/D5/D6; D2 the orphan reach ruled NO; design `docs/analysis/491_pivot_migration_proposal_2026-10-03.md` §2)**: the first LEAVE verb the engine has had. A stock whose business pivoted (the ex-bitcoin-miners now selling AI compute) sat in its legacy theme because a covered member is never offered to another theme (covered-exclusivity, `run_theme_engine` Step 2) and the only exits were an RS prune, a validation removal, a strip, the 2-theme cap or the theme dying. **Step 2a.5 of `run_theme_engine`** (after the carryforward strip, before assignment; `theme_engine._run_rehome_pass`) reads every member of the standing board against every live theme on the engine's own market-adjusted tape (`_rehome_candidates`, pre-built baskets via `_rehome_baskets` / `_rehome_pair_tie` — the same maths and reasons as `_comove_verdict`, pinned by a parity test) and offers the misfiled ones to the SAME assignment judgement (`_assign_uncovered_to_themes` with `rehome=` / `per_theme_cap=` / `rehome_state=`; `None` = the pre-change funnel byte-for-byte). **Two-stage, the shape `ep_theme_belonging` adopted**: the TAPE FILTERS (≥ `ASSIGN_COMOVE_BAR` 0.35 to the proposed theme — an unreadable pair is REFUSED, never handed to the sector label: `rehome_skipped_unjudgeable`), the JUDGEMENT DECIDES (same prompt body, same tool, same rules; only the candidate's own stock line carries its current home and the tape evidence — `_assignment_stock_line` renders `_rehome_note` when present, the EP path never sets it). **The verb on a confirmed fit = MOVE**: appended to the target (the funnel's own append), stripped from EVERY current home the same run, a `REHOME_COOLDOWN_DAYS` (14) `(name, home)` cooldown written with the `rehome:` reason prefix (`REHOME_REASON_PREFIX`) so the carryforward strip's cooldown arm blocks a bounce-back mechanically, the pairs added to the run's in-memory `cooldown_set` (Step 2b reads it the same night), one `theme_member_rehomed` audit row per (name, home) — summary `Rehome: '<home>' -> '<target>' TICKER …`, which the engine-drop retire path reads as the successor pointer when a home empties (`_successor_pointers_from_audit_rows`) — and one `ticker_rehomed` changelog line that `state_alerts.format_state_alerts` renders as `🔁 Moved on the tape` regardless of stage, saying *"a paying theme: +10 on its next EP"* when the target is Accelerating/Mainstream (U1, the same-day report).
  - **Feeders**: (i) a covered member misfiled on **#655 G2's signed shape** — own tie < 0.35 AND another live non-Fading theme ≥ 0.35 AND ≥ own + `REHOME_G2_MARGIN` (0.20 = `theme_correctness.G2_MARGIN`, kept a literal and pinned equal by test) — **PLUS the unjudgeable-home arm (D3)**: a home the tape cannot read (2-member theme → leave-one-out basket of 1 → `thin_basket`) AND another theme ≥ 0.35; without it the headline case (CIFR/HUT in a 2-stock theme) could never move. (iii) the NOVEL **uncovered** members of a Lane-1 newborn the birth gate suppressed as `join` (Step 3a.5, `_run_join_carry` / `_join_carry_candidates`) — offered to the join target instead of discarded (the 08-05 design's M1); a JOIN, not a move: no home, no cooldown, summary `Rehome: TICKER joined '<target>' …`. **(ii) the orphan reach is NOT built — his ruling 2026-10-03: themes form from strength; a name in no theme waits for its RS or a Lane-2 seed (M2), exactly as before.** The leave feeder never reaches an uncovered name (asserted by test).
  - **Walls**: never INTO a Fading theme (the pass offers non-Fading themes only AND the funnel refuses — `rehome_skipped_fading_target`); operator rulings outrank the tape (a `/bypass`-protected `(name, home)` is never a candidate and is re-checked before the strip, because `add_validation_cooldown`'s ON CONFLICT resets `bypassed`; an exclusion on the target blocks the pair in the funnel); **one JUDGEMENT per name per `REHOME_REJUDGE_DAYS` (14)** via its own `theme_rehome_judged` rows (`db.get_recent_rehome_judged_tickers`; one row per JUDGED candidate — a name the model actually saw and no wall refused — verdict move|stay, a stay naming post-assignment validation when that is what removed it; a cap-deferred, Fading-refused, unreadable, cooled-down or excluded name, and every name on a night the model call failed, gets NO row and is re-offerable) — a rejected name is not re-asked nightly; **≤ `REHOME_PER_TARGET_CAP` (3) admissions INTO one theme per night** (`rehome_skipped_cap`, counted on apply so the two-pass deferral cannot double-count; shared across both feeders); **≤ `REHOME_MAX_CANDIDATES` (18, one assignment batch) offered per night**, ranked by target tape, with the PRE-cap count in the `theme_rehome_pass_ran` heartbeat so the volume tripwire can fail; `db.get_globally_banned_tickers` EXCLUDES `rehome:` rows (a cohort that left three churned homes must not be banned from its destination by its own moves). Globally banned names are never candidates. Post-assignment F4 validation runs on the target as for every assignment; a member it removes never moved.
  - ⚠ **Known, accepted** (`db.add_validation_cooldown` ON CONFLICT): a rehome write onto an EXISTING `(name, home)` validation row overwrites its `removal_reason` (that row then leaves the global-ban count) and a later validation removal on the same pair overwrites the `rehome:` reason the other way. Neither is engineered around.
  - **Promotion wall (U2, BUG FIX 2026-10-23, no toggle)**: the move's `(name, home)` cooldown barred the assignment funnel, the sector cap and the fold — but NOT the nightly shadow promotion (`promote_shadow_themes`), which re-graduated the home's own shadow cohort, moved stock included, the next night as a 3-member `shadow_promoted` row (4 of 32 moves in 15 nights: MKSI 10-07, PAYX/YUM 10-16, CXM 10-21; verify `scripts/probes/_verify_1023/task_491.md`). Now `_strip_guarded_promotion_members` removes from each cohort, **after `_canonicalize_theme_names` and before every lookup**, each member `_hard_guard_refusal` bars from the cohort's live name — an operator exclusion (`_get_excluded_tickers_for_theme`, fuzzy + rename-lineage) or an active cooldown `(ticker, theme)` from `db.get_cooldown_set` (the SAME reader and key the funnel uses). `_hard_guard_refusal` is extracted from `_membership_path`, so sector-cap re-homing, the #655 fold and the promotion share ONE definition. Each removal writes a `promote_member_skipped` audit row (`path` = `cooldown` | `exclusion`, plain-words summary, `held_below_floor`). **Scope, stated**: (1) `get_cooldown_set` is *every* active non-bypassed cooldown — a validation removal's too, not only `rehome:` rows — exactly as the funnel applies it; operator-bypassed pairs are already excluded by its SQL. (2) A cohort the strip leaves under `_PROMOTE_MIN_MEMBERS` (3) is **held, not graduated** (all four bounce rows were exactly 3 members, so this is the actual case) and is subtracted from the zero-writes alarm like the birth-gate holds; the retired home stays retired. (3) The operator's `/promotetheme` (`promote_candidate_by_name`) is NOT filtered — it is his ruling. (4) The cooldown is matched on the **exact** canonical name (the funnel's own rule; exclusions keep their fuzzy net) — a reworded re-promotion would not match, a known gap. (5) The two reads are not wrapped: a failed read stops the nightly promote (scheduler step 5d records a `shadow_promotion_failed` audit row; the pull itself continues) rather than running with an empty wall. Tests `tests/test_491_u2_promotion_cooldown.py` (16; 8 mutations each turn a named test red); pre-registration in the 2026-10-23 change-log entry.
  - **Toggle `theme_rehome_pass`** (`mi_safeguard_state` / env `THEME_REHOME_PASS_ENABLED`, `db.get_runtime_toggle`, **DEFAULT ON** — his standing rule: themes / detectors = no money → ship full). OFF = the block is dead, byte-identical engine. `comove_ctx=None` (tape toggle off / closes read failed) also skips it — the tape is the only trigger; the toggle is read only when a context exists. A raised pass is audited (`theme_rehome_pass_error`) and never takes the nightly down. Revert, no redeploy: `INSERT INTO mi_safeguard_state (safeguard, account_mode, state, last_transition_at, updated_at) VALUES ('theme_rehome_pass', 'global', 'off', NOW(), NOW()) ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW();`
  - **Money-adjacent, stated**: a member moved INTO an Accelerating/Mainstream theme becomes LISTED and carries the +10 EP theme bonus on its next alert (`ep_theme_belonging.THEME_BONUS_STAGES`); moved OUT of a paying theme it loses the LISTED leg (the alert-time fit leg still applies). Pre-registration + verify bars: change log 2026-10-03 below. Tests: `tests/test_theme_rehome_pass.py` (32: move/stay through the real funnel, the stay row naming post-assignment validation when that removed the name, a failed model call freezing nobody, never into Fading, the cooldown blocks the bounce, ≤ 3 per target with the deferred name re-offerable, orphans unreached, join carry incl. the Step 3a.5 wiring, toggle wiring, ban exclusion, successor pointer; 6 mutations each turn a named test red), `tests/test_state_alerts_479.py::test_a_rehomed_member_gets_its_own_line…`.
- **#530 (2026-08-09) — the shadow-promote re-mint no longer clobbers an unchanged thesis**: `promote_shadow_themes` / `promote_candidate_by_name` used to write `description = tonight's candidate thesis` UNCONDITIONALLY every time a cohort still qualified (`_upsert_promoted_theme`'s `ON CONFLICT ... DO UPDATE SET description = EXCLUDED.description`, no comparison to what was already on the board). shadow_v2's correlation-lane LLM call re-runs fresh every night regardless of whether the cohort changed, and its thesis is frequently a generic price-correlation blurb ("pure-play Bitcoin miners... corr 0.84") — on a night the LIVE lane doesn't independently re-mint that name, this silently replaced a more specific, catalyst-grounded description already on the board. That mattered beyond tidiness: F4 (#368, line above) judges membership against the theme's own THESIS, so an overwritten thesis actively evicts correct members — the root cause of the WULF/CORZ eviction traced in #491. **Fix** (`theme_engine._resolve_promoted_theme_description`, the ONE decision point both promote paths now share): if tonight's ticker SET is EXACTLY unchanged from the last known `mi_themes` row for that name, the EXISTING description is preserved; a ticker-set CHANGE (any add/remove) is real membership evidence, so the fresh thesis is always allowed through. Mirrors the existing `_canonicalize_theme_names` (#59, 2026-05-11) precedent, which solved the identical churn problem for the theme NAME the same way — freeze on exact ticker-set match, no specificity scoring, no numeric threshold. Pinned by `tests/test_promotetheme.py` (`test_530_*`, 3 tests: unchanged cohort preserves the specific thesis, changed cohort refreshes it, no-prior-row is unaffected).
- **#214 RENAME-INSTEAD-OF-STRIP (2026-08-26, `theme_engine._apply_mass_flag_rename`)**: when membership validation flags the **mass-eviction signature** — `_is_mass_eviction(n_flagged, n_members)` = **>=3 flagged AND >=50% of the membership**, byte-identical to `health_checks._is_mass_eviction` — the theme is **RENAMED to describe the cluster it actually holds**; the members are NOT removed and **no validation cooldown is written**. Prior behaviour deleted the members so they would fit the name, which is backwards: the removals are CORRECT given the name, so the NAME is the defect (that is what the `validation_mass_removal_name_suspect` tripwire has been saying since 2026-06-09). Evidence it recurs: the same energy block tripped the signature **three times in ten days under three different names** — Oilfield Equipment 9/16 (08-17), Independent Oil Refiners **42/42** (08-19, swallowed by the min-survivor guard), Oil Refining & Marketing 17/24 (08-26, 17 regulated utilities + midstream deleted, cooldowns to 09-09), after which the theme refilled to 46 upstream names and re-armed (`docs/analysis/theme_mass_eviction_2026-08-26.md`).
  - **Naming REUSES the existing path** — `_THEME_DISCOVERY_TOOL` (`report_themes`), same `THEME_MODEL`, same #214 breadth contract on its `name` field; only the prompt differs (one existing cohort to name, not a pool to cluster). One forced tool call (`tool_choice=any`, thinking DISABLED), no advisor branch, no retry: ~1 bounded Sonnet call per firing (~3 per 10 days observed). Ceiling `theme_rename` (1750, sized by analogy to `theme_split` — same output shape).
  - **Scoped to the RESCORE caller only** (`mass_flag_out` out-param). The other three `_validate_theme_membership` callers keep stripping, deliberately: **birth validation** (#266 — no lineage to preserve, min-survivor guard already covers born-bad themes), **post-assignment** (the strip is rejecting a bad ASSIGNMENT, not judging the theme's name), **Arm-B post-merge** (it strips because the strip judges members against the MERGED name — the adjudicated name the pass is about to apply, decided first, #655 (d) 2026-10-17; before that it judged them against the winner's OLD narrower name, which is not the merge pass's product and stripped 17 apparel names on 10-15 — so a member removed there does not fit the name the merge chose, and renaming that name would fight the pass that just chose it). Passing no out-dict is byte-identical to pre-2026-08-26.
  - **Ordering inside the validator**: AFTER the operator-protection shield (a set that only reaches >=50% by counting operator-shielded names is not a mass eviction) and BEFORE the min-survivor guard (whose "would drop below 2 survivors -> skip removals" escape silently swallowed the 42/42 flag on 08-19 — the loudest possible name-is-wrong signal must reach the rename).
  - **LOOP CAP — a theme minted by one of these renames is not renamed again for `RENAME_LOOP_CAP_DAYS` (14)**, keyed on the NEW name (`theme_renamed_on_mass_flag` audit rows) so it bounds a CHAIN A->B->C, not just a per-name rate. Fails **CLOSED** (DB error => no rename), asymmetric with the #214 inheritance guard's fail-open on purpose: failing open here costs an unbounded rename loop. On cap exhaustion the theme is **NEITHER renamed NOR stripped** — falling back to a strip would reintroduce the defect — and a `theme_rename_cap_reached` row asks the operator to look. 14 days is the window `_canonicalize_theme_names` (#59) already uses for the analogous name-stability call, and the same 14 days as the cooldown a strip would have written.
  - **IDENTITY — a rename preserves the lineage, it does not mint a new theme.** `mi_themes` is keyed `(theme_date, name)`, so continuity is carried explicitly: (a) `days_active` / `consecutive_accelerating` — `_save_themes` also fetches the OLD name and falls back to it via `renamed_from`, because a reset to Nascent would cost every member the R4 +10 in-theme bonus, i.e. it WOULD change EP scores; (b) stage/age/history — `_get_theme_history` + `_count_consecutive_fading` already fall back to ticker-overlap (Jaccard >= 0.4) and a rename leaves the ticker set untouched, so they resolve at 1.0; (c) the OLD name gets an explicit **Retired tombstone with `parent_theme` = the new name** from the engine-drop pass, so `get_active_themes` stops counting it instead of holding the same cohort under two names for the rest of its 7-day window; (d) `sub_theme_parents` is re-keyed across the rename before `_restore_sub_theme_links`, which matches on names and would otherwise clear the link as a genuine orphan (#471's failure mode); (e) it is reported as a rename, never as a retirement. operator rulings filed under the OLD name follow the rename via the persisted lineage (#601 bullet below — the fuzzy exclusion match does NOT cover a broadening rename), and **nothing is ever written to `mi_theme_exclusions` here**; `mi_theme_ecosystems` re-maps on the next save.
  - ⚠ **`_canonicalize_theme_names` is CARVED OUT, and this is the load-bearing part.** That function renames today's theme back to a prior 14d name on an **exact ticker-set match** — and a #214 rename keeps the ticker set unchanged, which is precisely its trigger. Without the carve-out it reverts every rename the same night and logs it as ordinary `theme_renamed_for_continuity` churn: the fix would pass every test and no-op in production. Two guards: the in-memory `renamed_from` flag (protects today) and `_name_recently_mass_evicted(prior_name)` on the donor (protects every later run, since the old name's rows sit inside the 14d window for two more weeks) — the same rule and the same helper the #214 name-INHERITANCE guard already applies. Consequence worth knowing: **the `validation_mass_removal_name_suspect` tripwire emit is now load-bearing, not decorative** — the rename path writes no `ticker_revalidated_out` rows, so the tripwire is the only pattern `_name_recently_mass_evicted` can still match for that theme. It was deliberately kept ALONGSIDE the rename, never replaced by it.
  - **Refusal paths** (all keep the old name and never strip): target name already live (`_name_is_live` — a collision on `(theme_date, name)` would collapse two themes into one row), target name itself recently mass-evicted, model returned the same/unusable name, naming call failed or truncated. A fresh thesis is adopted only if it passes the #125 description-quality check — a failing thesis could cap an Accelerating/Mainstream theme to Nascent and cost every member the +10 bonus.
  - **What this does NOT fix, stated**: the ten-day loop's upstream cause — merge/retire passes killing whichever theme hosts the energy cluster, so its members go uncovered and pour into whatever narrow-named energy theme still exists. That is explicitly undetermined in the 08-26 analysis (§6) and untouched here. FIX 1 stops the eviction, not the churn that keeps re-creating the mismatch.
  - Tests: `tests/test_theme_rename_on_mass_flag.py` (31), each mutation-proven.
- **#601 OPERATOR RULINGS ARE KEYED ON THEME IDENTITY, NOT THE CURRENT NAME (2026-09-02, `db.mi_theme_renames`)**: an operator ruling is filed under a theme's NAME — a bypassed `mi_validation_cooldowns` row = *"this ticker belongs"* (the #213 shield), an `mi_theme_exclusions` row = *"never"*. A #214 rename keeps a NEW name, so the shield's exact `(ticker, theme_name)` match could never fire again, and the exclusion's 0.35-Jaccard word-overlap net fails on exactly the broadening renames #214 performs (`'Oil Refining & Marketing'` ↔ `'Energy Infrastructure'` scores unrelated — verified with the real function). **Fix**: `_save_themes` writes one append-only `(old_name, new_name, mechanism, theme_date)` row the moment the new name's `mi_themes` row lands (same connection, idempotent per day via `ON CONFLICT DO NOTHING`; **three writers**: a #214 rename — `renamed_from`, mechanism `mass_flag_rename` — since 2026-10-17 an Arm B thesis merge that ADOPTS the adjudicator's name — `arm_b_renamed_from`, mechanism `arm_b_merge_rename`, #655 d — and, since 2026-12-03, the OPERATOR's own rename request from a judge-named page — `renamed_from` + the run's `OperatorRenames.tonight`, mechanism `operator_rename`, #651; unlike the other two the engine never takes that name back: canonicalize drops the old name as a donor, name inheritance resolves it forward, and the #214 rename skips a theme wearing it — change log 2026-12-03), and BOTH ruling loaders — `get_operator_protected_set` and `get_all_theme_exclusions` — expand every ruling across the connected component of that lineage (`resolve_theme_aliases`: symmetric + transitive, A→B→C means a ruling under A applies to C, no time bound because the rulings themselves never expire). **Why a new table and not the two traces a rename already leaves**: the Retired tombstone's `parent_theme` is overloaded (Pass 1.5 absorption and Pass 1 protect-strip write the same column) and `restore_recently_retired_themes` DELETEs Retired rows; the audit summary needs a string parse a name containing `'` or `%` defeats; a `renamed_from` column on `mi_themes` would be NULLed by the same-night re-run's `ON CONFLICT DO UPDATE` (the #539 nights ran three times). **Fail-open is ISOLATED to the lineage step**: a lineage error returns the raw name-keyed result (pre-#601 behaviour for one run), never an empty set — the shield's own fail-open reads a raise as "remove", so a lineage failure inside the loader would have dropped ALL protection. **Known gap (accepted)**: nodes are NAMES and names get reused — if B retires, an unrelated B is born months later and is renamed to D, A→B and B→D merge and a ruling under A reaches D; only a surrogate theme id closes that, and it was rejected as out of scope (every operator command, `mi_themes`' conflict key and every reader are name-keyed). The asymmetry is benign for protection (keeps a flagged member) and a mild over-application for bans — the same class the 0.35 fuzzy threshold already accepts by design. Deliberately NOT carried: NON-bypassed cooldowns (`get_cooldown_set`) — the rename's premise is that the members were right, so a machine strip under the old name should expire, not follow. **Nothing is ever written to `mi_theme_exclusions`** (read-side expansion only). Tests: `tests/test_theme_rename_lineage_601.py` — the acceptance case is CROSS-RUN: the ruling is recorded under the old name, run 1 persists the rename, run 2 is a fresh process (no in-memory `renamed_from`) validating under the new name, with the no-lineage negative control proving the in-memory flag alone would have lost it.
- **`mi_theme_exclusions`**: user-directed permanent bans ONLY. NOT auto-populated from validation removals (deliberately — a bad-description removal once permanently banned TSEM from semiconductor theme).
- **Fading themes**: tickers from Fading themes ARE in `covered_tickers` — prevents validation-removed stocks appearing as uncovered in the same run.
- **Post-assignment validation**: immediately validates newly assigned stocks (don't wait for Mon/Wed/Fri).
- **Birth validation (#266, 2026-06-17, operator-signed)**: newly DISCOVERED themes run the SAME `_validate_theme_membership` on their founding members before `_save_themes` — discovery previously skipped it, so bad members sat ~6d until the next Mon/Wed/Fri (evidence: `docs/analysis/theme_birth_validation_evidence_2026-06-17.md`). Changes WHEN, not WHAT; min-survivor guard keeps small/born-bad themes intact; emits `theme_birth_validated`.
- **Tool schemas**: all three tools (assignment, discovery, split) have `analysis_scratchpad` as required first field — forces reasoning before JSON output.
- **Membership test = the TAPE, not the sector label (2026-09-13, OPERATOR-SIGNED)**: a proposed (stock, theme) pair is admitted when the stock's market-adjusted (SPY-subtracted) daily returns over the 60 sessions STRICTLY BEFORE the run date correlate at ≥ `ASSIGN_COMOVE_BAR` (0.35 — a PER-PAIR bar; derivation at the constant) with the theme's equal-weight member basket (leave-one-out; ≥3 members with history, ≥30 overlapping sessions — `market_adjusted_correlation`'s maths and guards, imported by both the EP scan and this engine, never re-derived; #660 moved them out of `ep_theme_belonging` 2026-09-18, a pure move). The two strip sites — the birth strip (`_strip_sector_outliers`) and the nightly carryforward strip (`_apply_carryforward_deterministic_filter`) — now RECEIVE the context too (**#657 Shape A, 2026-09-25, OPERATOR-SIGNED "Yes to both"**; from 2026-09-13 to 2026-09-25 they accepted the parameter but their call sites withheld it — operator 2026-09-13: *"swap job 1 and leave job 2"*). This can only re-judge a SINGLETON-sector member (the only member either strip ever touches): kept when it co-moves with the theme at ≥ `ASSIGN_COMOVE_BAR`, stripped when it does not or is unjudgeable — exactly what the label already strips at most, never more; it can never evict a same-sector member (that would be "Shape B", NOT adopted — #657 found it evidence-mixed and it stays undecided). Consequence measured: 16 of 21 cross-sector names the tape admitted since 09-13 were being stripped by the label within 7 days (observed 1-3), a loop; Shape A ends it. Whether the tape should ALSO decide same-sector removals (Shape B / down-weight / leave) is still answered, not pre-decided, in #657: `docs/analysis/657_comove_removals_2026-09-25.md` (§CORRECTED: the evidence does not separate evict, down-weight and leave; the question stays open). Change log 2026-09-25. **Fail direction**: a pair the tape cannot judge (no history / thin basket / closes read failed / toggle off) runs TODAY's sector test — `_sector_identity_gate`, verbatim: the singleton-sector rejection, the sector-keyword fallback with its description rescue, and the Unknown-sector description-overlap check — never a silent admit. **Two passes per run**: a pair thin only for want of members is re-judged after the run's other admits have landed, the label's own yeses first (IREN was proposed before BTDR in the same batch on 2026-09-08 and met a 2-name basket). ONE `mi_daily_closes` read per run (`_load_comove_context`, in `run_theme_engine`, handed to the three sites as `comove_ctx`; and, since 2026-09-25, to a fourth: the Pass-2 sector cap's re-homed members (`_admit_rehomed_members`), which until then were moved by blind union with no test at all — change log 2026-09-25, BUG FIX; `None` = the pre-change engine byte-for-byte). Toggle `theme_assign_comove` (`mi_safeguard_state` / env `THEME_ASSIGN_COMOVE_ENABLED`, DEFAULT ON). Audit: `assignment_comove_admitted_over_sector`, `assignment_skipped_comove_below_bar` (both carry the sector counterfactual), `assignment_comove_summary` (the nightly positive observable), `theme_comove_context_failed`; the strip's aggregate row gains `comove_kept=` / `comove_below_bar=`. Change log 2026-09-13.
- **Description chunking**: `_ensure_descriptions()` sends max 15 tickers per Haiku call.
- **`get_active_themes(stale_after_days=7)`**: recency cap is the de-facto retirement mechanism — themes that stop appearing in daily snapshots age out after a week.
- **Phase 2 re-granularization (ADR 0032, behind `THEME_SUBTHEME_ARM` DB toggle, fail-closed OFF)**: Route A protect-strip→PARENT_CHILD adjudication (inert on DISTINCT verdicts — fail-closed to today's strip) + Route B sole-sub-theme ecosystem-dominant split via `_split_fat_theme` (self-disarms: post-split the ecosystem has 2 themes). Split children persist via `parent_theme` (rebuilt into `sub_theme_parents` each run); covered-ticker exclusion keeps split-offs out of the discovery pool.
- **Phase 3 ecosystem auto-discovery lane (ADR 0032 D1, #471, built 2026-09-12, `ecosystem_discovery.py`)**: `E-UNASSIGNED` is the substrate. Sunday 09:30 ET: active themes mapped E-UNASSIGNED → deterministic pre-cluster (edge = shared ticker OR shared ≥5-char name token; components ≥3 themes) → first sighting = `sighted` row, no alert → a re-sighting ≥7d later with ≥50% of the earlier themes still present AND cluster age ≥14d (earliest `assigned_at`) → ONE Sonnet proposal (`propose_ecosystem`, forced tool, ≤2 clusters/run; validated: `E-[A-Z0-9]{2,8}`, no collision with YAML ∪ dynamic, ≥3 member themes ⊆ cluster, ≥3 stems) → `pending` + the 🆕 veto alert (48h grace; bare `/vetoecosystem` = one-tap). Hourly sweep at :12 (+ boot catch-up) claims `pending AND grace_ends_at <= now` with a status-guarded UPDATE and promotes: `mi_theme_ecosystems_dynamic` row (source `auto`) + member themes remapped E-UNASSIGNED → E-<new> (`method='ecosystem_discovery'`) + loader refresh (no "now live" message since 2027-01-01: the veto alert already gave the time; `ecosystem_auto_promoted` is the record). Veto → `vetoed`, 30d cooldown, a matching re-sighted cluster is SKIPPED (`ecosystem_cooldown_skip`). `/vetoecosystem <live auto code>` → soft-retire + themes back to E-UNASSIGNED + same cooldown (reversibility; rows never deleted). Effective taxonomy = YAML ∪ active dynamic, YAML wins, dynamic entries sit before E-UNASSIGNED; `load_ecosystem_assignments` / `ensure_theme_ecosystems` refresh the dynamic cache (fail-safe: DB error keeps the last cache). Heartbeat `ecosystem_discovery_ran` on EVERY run — the substrate is ~1 theme today (G8), so idle is the expected early reading. Not built (named): `fits_existing` remap, early re-surface of a strengthened vetoed cluster, 28d `sighted → expired`, 🆕 board marker, inline veto button. Tests: `tests/test_471_ecosystem_discovery_lane.py`.
- **#505 PARENT PASS — parent-child holds on EVERY discovery path (built 2026-09-26, DARK behind `theme_parent_pass` in `mi_safeguard_state`, fail-closed OFF; operator 2026-07-27: *"parent child relationship must work regardless on how themes are discovered, if not then it's broken"*)**. Design of record = ruling (5) 2026-07-27 (`docs/design/theme_system_consolidation_2026-07-27.md` §5): **a theme is either a CHILD of a real theme or a ROOT directly under its ecosystem; E-UNASSIGNED is the catch-all** — no synthetic placeholder themes. So "every theme has a parent" is satisfied by the resolver, and the pass only adds CHILD links. Three pieces, one commit:
  - **Resolver (`theme_ecosystems.containment_parent` / `resolve_theme_parent`)** — the ONE reader of the overloaded `parent_theme` column: on a Retired row it is the retirement SUCCESSOR pointer (auto-retire / Arm-B absorption / #214 tombstone), never a link — reading it without the stage guard reported 8 links on 2026-07-27 when 3 were real. Returns `("child", parent) | ("root", E-code) | ("catch_all", E-UNASSIGNED)`. 2026-09-25 board: 117 live themes = 10 child + 104 root + 3 catch-all → 117 of 117 have a parent. #506's orphan metric reads through this function, nothing else.
  - **The pass (`theme_engine._run_parent_pass`, wired in `run_theme_engine` AFTER the auto-retire block and Arm B, BEFORE `_restore_sub_theme_links`)** — runs over the FINAL board so it is path-agnostic by construction: it never asks how a theme was born. Every childless live theme (non-Retired, non-Fading, mapped to a real ecosystem) is offered its ONE best same-ecosystem BROADER candidate to `theme_merge_arm.adjudicate_containment_pair` — the pass's OWN adjudicator (Sonnet tier via `THEME_PARENT_ADJUDICATION_MODEL`), asking CONTAINMENT ("does the child sit inside the parent?"), never Arm B's same-catalyst MERGE question. The trigger `propose_parent_candidates` is PURE (no DB/LLM) and shared with the dry-run probe, so the probe prints exactly what an armed night asks. **Why thesis adjudication and not ticker containment**: measured 2026-09-26 before building — ticker containment (Route A's ≥0.8 / ≥3-shared trigger) fires on **1 of ~6,800 board pairs**; the 10 links that exist are ticker-DISJOINT thesis relationships from Arm B. Ticker overlap is therefore a PRIORITY signal (shared tickers → shared ≥5-char name tokens → parent breadth), never the gate.

    **🔴 2026-09-26 — the FIRST build asked the wrong question, corrected same day, dark the whole time.** The pass launched dark reusing Arm B's `adjudicate_merge_pair` (parent = A, child = B, "same DRIVER?"). A paid preview over the full 37-item queue (`scripts/probes/_505_parent_pass_preview_2026-09-26.txt`, log_spend=False, never armed) came back **3 PARENT_CHILD / 5 MERGE / 29 DISTINCT** — the merge adjudicator answered DISTINCT on pairs that ARE containment (e.g. `'Pure-Play NAND/DRAM Memory Chip Makers'` vs `'AI-Driven Memory & Storage Supply Shortage'`: different demand catalysts is the right answer to "same driver?", the wrong answer to "does one sit inside the other?"), and its own reasoning sometimes mislabelled which theme was A and which was B. Operator-approved fix: a **dedicated containment adjudicator**, `adjudicate_containment_pair(child, parent)` (`theme_merge_arm.py`), on the **Sonnet tier**, run the SAME day before anything armed — this pass never adjudicated a single real pair on the old question in production (toggle `theme_parent_pass` was OFF throughout).
    - **Prompt** labels the two themes by ROLE — `CANDIDATE CHILD: {name}` / `CANDIDATE PARENT: {name}`, each with its description and member tickers — **never A/B** (the exact ambiguity that produced the mislabelled reasoning above). One question: is the CHILD a narrower sub-theme riding a sub-driver of the PARENT's thesis?
    - **Verdict → action**:
      | Verdict | Meaning | Action |
      |---|---|---|
      | `CHILD_OF` | child sits inside parent | `parent_theme` set + `sub_theme_parents` map (`_restore_sub_theme_links` re-sets it against the truly final list); `theme_parent_pass_linked` |
      | `INVERTED` | labels were backwards for this pair — the candidate PARENT actually sits inside the candidate CHILD | NO link; `PARENT_PASS_INVERTED_COOLDOWN_DAYS` = 7d cooldown (shorter than PEERS/UNRELATED's 30d — our call: a real containment relationship exists, membership drift re-broadening one side is worth re-checking sooner than a genuine non-relationship, never zero so a stable pair isn't re-asked nightly for free); `theme_parent_pass_inverted` |
      | `PEERS` | related, same level, neither nests in the other | NO link; 30d cooldown (`MERGE_DISTINCT_COOLDOWN_DAYS`, the SAME `mi_theme_merge_cooldowns` table and duration the old DISTINCT verdict wrote — the verdict label itself is carried through as `PEERS`, not rewritten to `DISTINCT`, and `get_merge_distinct_pairs` doesn't care what the verdict string says, only that the pair has a live row); `theme_parent_pass_distinct` |
      | `UNRELATED` | no relationship at all | same as PEERS: NO link, 30d cooldown, `theme_parent_pass_distinct` |
      | `ERROR` / raised | adjudication failed | audited (`theme_parent_pass_error`), no cooldown — re-asked next night |
    - **Model**: `THEME_PARENT_ADJUDICATION_MODEL` — a NEW `RESOLVED_ROLES` entry (tier `sonnet`), never a hardcoded id; resolves today to `claude-sonnet-5` in production (same cache the other sonnet roles read — verified live via `mi_model_resolution`), falls back to the `claude-sonnet-4-6` pin offline. `thinking=DISABLED` (`shared/llm_thinking.THINKING_DISABLED`) — Sonnet's unset-thinking default SHARES `max_tokens` with the tool output (#575), and `analysis_scratchpad` already IS the reasoning surface. Spend logs under a NEW caller name, `theme_parent_adjudication` (`shared/output_ceilings.py`, ceiling 1000, sized by analogy to `theme_merge_adjudication`'s measured 700 — no sample of its own yet).
    - Cap `PARENT_PASS_CAP_PER_NIGHT` = 6 Sonnet calls (~$0.01-0.02/night, was ~$0.002 each on Haiku). **Arm B gets first right of refusal**: a child whose BEST candidate pair is one Arm B's uncapped Stage-A pairing would propose is DEFERRED, not offered its second-best — the dry run showed the one ticker-contained pair on the board (`Small Satellite & Space Services Rotation` inside `Space Economy: Satellite Communications & Launch Services`, containment 1.00, both `defense_aero` stems) is exactly such a pair, and the fallback candidate shared nothing with the child. Arm B's own verdict then unblocks it (DISTINCT → cooldown → next candidate; MERGE → gone; PARENT_CHILD → parented) — Arm B's own vocabulary, completely unchanged by this fix. Fail-open per pair and for the whole pass (the 2026-07-28 lesson — a crash is not a parity failure). One `theme_parent_pass_ran` heartbeat per armed run with counts.
    - **Which candidate parent is asked: the CLOSENESS pick (built 2026-10-09 on his *"Yes"* ruling, #505; replay `docs/analysis/505_picker_replay_2026-10-09.md`).** WHY: with no shared stock or name word the old fallback asked the BIGGEST same-ecosystem theme (Class I Railroads -> tanker shipping), and the 10-09 read found 31 PEERS + 12 UNRELATED of 54 asks; 7 of the 9 live parent links share no stock with their parent, so a stock/name FILTER was withdrawn. Rank key per childless theme, lowest first: **(-shared member stocks, -industry overlap, -word similarity, -parent member count, parent name)** (`propose_parent_candidates(..., industry_by_ticker=)`; was shared stocks, shared name tokens, size, name). *Industry overlap* = share of the child's members that have an industry (`mi_ticker_overrides.industry`) whose industry appears among the candidate's members' industries (`parent_industry_overlap`; members with no industry ignored). *Word similarity* = Jaccard of the name + description subject words (`parent_word_similarity`; stop words and common theme words dropped, light stemming; constants `_CLOSENESS_STOP_WORDS` / `_CLOSENESS_THEME_COMMON_WORDS`, fixed before the replay and not tuned). **THE MINIMUM (his 10-09 yes): a candidate with industry overlap < `PARENT_PASS_MIN_INDUSTRY_OVERLAP` (0.5) that shares NO member stock is never asked.** A child left with no candidate is simply not asked tonight - no cooldown row is written for a skipped pair, so it is reconsidered as boards move. On the 10-08 board with its live cooldowns (the armed night's population) 26 of the 51 childless themes are asked and 25 lose every candidate to the minimum (e.g. Railroads -> Tankers: 0 shared stocks, 0.0 overlap); all 9 live links pass it (2 share stocks, 7 have overlap 0.67-1.00). The minimum runs BEFORE Arm B's deferral, so a child whose best pair is Arm B's but falls under the minimum is asked its next pair instead of waiting (not seen on the 10-08 board). Industries are read ONCE per armed night by `_read_parent_pass_industries` (one batched `get_industries_for_tickers` over every live member; no per-ticker query). **Fail safe (review 2026-10-09):** industries unreadable or empty -> every overlap reads 0, so that night only pairs that SHARE a member stock are asked (the minimum still holds), one warning line, the heartbeat summary says 'industries unreadable', never a crash. The pre-closeness ranking survives only for callers that pass no industries at all (the offline probes). Unchanged: every eligibility rule (same ecosystem, strictly broader, not Fading/Retired, no cooldown, no cycle), Arm B's first right of refusal, the child ordering for the cap, and the cap itself. Offline bar: on the 9 live links the real parent ranks first on 4 of 9 under both rules, never lower (5 of 9 are out of the pass's reach on the 10-08 board), so the replay could not separate the two - the ruling rests on the 23-of-51 changed first asks and the minimum. Tests: `tests/test_505_closeness_pick.py` (22; the real-board cases read the committed replay captures; `test_the_full_queue_matches_the_replayed_rule_on_the_real_board` pins the ORDER of the key against the replay's own scorers — a swapped key fails it).
  - **Coverage by path, stated plainly**: Lane-1 discovery, the Route-B split, `/promotetheme` and every incumbent are on `all_themes` tonight → considered tonight. `shadow_promoted` rows are written by scheduler step 5d AFTER `run_theme_engine`, and tonight's NEWBORNS have no ecosystem row until `_map_ecosystems_nonfatal` runs after `_save_themes` → both are considered the NEXT night as incumbents (one night late, never never). The dry run found 8 `shadow_promoted` themes on the board, 5 of them in the WHOLE 37-item ask queue — none of tonight's 6 capped asks (the queue drains at 6/night, so a queue member isn't necessarily asked tonight; see the probe's `shadow_promoted_split`).
  - **Render (`format_ecosystem_board`, the /themes board)** — children nest under their containment parent (`↳`, one indent per level, chains render deeper; a child whose parent is Fading/elsewhere keeps an inline `↳ under <parent>` tag; Fading children carry the tag too). `briefing._compute_scored_themes` now carries `parent_theme` into the scored dict — before this the field reached four internal files and zero operator surfaces. Rendering reads whatever links exist; it is not a behaviour flip.
  - **Dry run / backfill = `scripts/probes/_505_parent_pass_dry_run.py`** (read-only, $0; output `_505_parent_pass_dry_run_out_2026-09-26.txt`): resolved parent per theme, tonight's capped asks + the whole queue with why, the 5 biggest families today and as an upper bound, and the backfill priced as ONE number via `pricing_for`. ⚠ **APPROXIMATION, not an exact replay of an armed night** (found on adversarial review 2026-09-26 — the probe originally claimed "the SAME inputs"; it does not): the probe reads YESTERDAY's already-saved `mi_themes` snapshot, not tonight's final post-engine board, and its sectors come from one `mi_stock_scores` join (top ~300 by rank) — the real engine's `stocks_by_ticker` is the top-`ASSIGN_POOL_CEILING` RS leaders PLUS every existing theme ticker outside that list, backfilled via `get_rs_for_tickers` + the persistent `mi_ticker_overrides` sector cache. Close enough to sign off the design, not identical to a real run. `--adjudicate` calls the SAME `adjudicate_containment_pair` an armed night calls (log_spend=False) but **writes nothing**: no `parent_theme` link, no cooldown row, no DB mutation — its printed verdicts and tally are exactly what an armed night would produce. Links are written only by the armed nightly pass once `theme_parent_pass` is ON. OPERATOR-authorised only. ⚖ **THE LINE**: theme structure feeds the judge's theme axis and allocation → the flip is CHANGE_PROCESS + operator sign-off on the dry run, and the toggle stays OFF until then. Forks for that sign-off: (a) drain the queue via the nightly cap (~7 armed nights, the toggle does the writing) vs a one-shot preview-then-manual-backfill session using `--adjudicate`'s printed verdicts; (b) ask zero-signal pairs at all (a childless theme is offered the broadest same-ecosystem theme even with no shared ticker/token — Arm B's own sector-family anchor pairing is the same heuristic and produced real links like `Non-Alcoholic Beverages & Energy Drinks → Defensive Consumer Staples Rotation`; the cost is one no-containment cooldown per wrong ask) vs require ≥1 signal. Tests: `tests/test_505_parent_pass.py` (29) + `tests/test_theme_merge_arm.py`'s containment-adjudicator section (tool schema, prompt labelling, spend/model/thinking pins) + `tests/test_505_probe_dry_run.py` (probe wiring).
- **`parent_theme` persistence across daily saves (#471, 2026-07-25 fix)**: `_rescore_existing_theme` rebuilds every theme dict from scratch each night, so a bare `t.get("parent_theme")` on the rebuilt dict is only ever set on birth day — the link went NULL on the very next save even while the parent was still alive (evidence: cyber-vuln child born 2026-07-17, `parent_theme` NULL from 2026-07-20 on; membership stayed stable only because the split used MOVE semantics with zero ticker overlap, masking the break). Fix has two parts: (1) `_rescore_existing_theme`'s two return branches now copy `theme.get("parent_theme")` forward; (2) `_restore_sub_theme_links` — called once, in `run_theme_engine`, immediately before `_save_themes` — is the final authority: for every name that is a key in the run's accumulated `sub_theme_parents` map, it (re)sets `parent_theme` if the parent is present (non-Retired) in today's final snapshot, else clears it. This is the same genuine-orphan semantics `_emit_pipeline_diagnostic`'s mid-pipeline remediation already had (kept as-is, for early audit visibility), just re-checked against the truly final list so it also catches drops from `_run_thesis_merge_pass` (runs after the last diagnostic call). Known gap, not hit by the evidenced case: `_canonicalize_theme_names` (inside `_save_themes`, after this reconciliation) can rename a theme to a 14d-prior canonical name — if that rename lands on a parent or child in the same run, the two names briefly disagree until the next day's `_restore_sub_theme_links` (keyed on the pre-rename name) re-derives them from `existing`; the pre-existing `sub_theme_parents`-based merge-protection carve-outs (Pass 1, ~line 4255) share this same name-stability assumption.

- **Nightly THEME-HIERARCHY health check (#506, built 2026-09-26, hardened same day on adversarial review, `health_checks.run_theme_hierarchy_health_check`, wired into `_post_nightly_audit_job` at 17:30 ET — after the 17:00 engine, right after `run_ecosystem_reactivation_check`, so tonight's board + ecosystem mappings exist)**: WHY — `parent_theme` sat at 1-of-94 for 11 days after the #471 arm flipped and NOTHING could have told anyone (four internal engine files write it, zero operator surfaces read it); the operator noticed unprompted. **Reads through #505's resolver (`theme_ecosystems.containment_parent` / `resolve_theme_parent`), never re-derives the overload split** — same-day landing, cross-referenced in both commits. Five metrics, operator's own words 2026-07-27, each threshold DERIVED off real history at RUNTIME every run — never a picked constant, so the floor keeps re-calibrating through whatever the eventual `theme_parent_pass` flip does to the population instead of needing a follow-up edit:
  1. **Share with a real (containment) parent** — live themes (mirrors `get_active_themes`'s own 7-day/non-Retired definition) that are `resolve_theme_parent`'s "child" kind. Measured 2026-09-26: 8.5% (10/118) — EXPECTED to stay low until the operator flips `theme_parent_pass` ON (THE LINE: CHANGE_PROCESS + sign-off on #505's dry run first; today's 10 links predate the pass, from ADR-0025 Route A, fired twice lifetime). Pages on a day-over-day DROP in this share past the historical max daily move + margin (`_derive_orphan_growth_alert_pp`, replayed off the last ~60 distinct `theme_date`s — see the pre-#471-fix exclusion below), never on the level — a known, already-tracked condition would otherwise page every night, and the flip can only RAISE this share.
  2. **Lost-parent-link** — a theme that carried a real containment parent on an earlier day and lost it on a LATER day without itself retiring — the operator's "half-completed nesting," and the `_canonicalize_theme_names` / `_restore_sub_theme_links` known gap actually firing. Two framings were tried and rejected FIRST, both measured 2026-09-26: a parent-centric "parent with zero children" (all 4 real candidates were single-child parents whose one child retired NATURALLY — attrition, not breakage), and a bare "child lost its link" scan (16 events/~90 days, but its biggest cluster — 3 in one day — was the PARENT itself retiring/renaming that night, the engine correctly clearing a dangling pointer, not the bug). **The shipped check also verifies the lost parent NAME is still a live theme** before counting a loss — that is what actually discriminates the bug from the engine working as designed. Pages when the trailing-7-day count of genuine losses exceeds the historical max (`_derive_lost_link_alert`).
  3. **Catch-all size** — `resolve_theme_parent`'s "catch_all" kind (`theme_ecosystems.E_UNASSIGNED`/unmapped) as a share of the live board (2026-09-26: 3/118, 2.5% — healthy, per ruling (5) that the ecosystem is the default parent). Operator: "when catch all grow too big, that's a red flag itself" — pages on GROWTH. ⚠ Comes from `_hier_ecosystem_breakdown`, which counts by `eco_map` alone — it INCLUDES a theme that is already a CHILD of a real parent but whose ecosystem happens to be `E_UNASSIGNED`; it is a different count from metric 1's child/root/catch_all split (`_hier_parent_kind_counts`), reported separately on purpose (both land in the same audit row).
  4. **Ecosystem concentration drift** — one `e_code`'s share of the live board swinging while others empty, usually classifier drift not a real market move (2026-09-26: 21 buckets, top E-SAAS 12/118, 10.2%). Two-sided (growth or hollowing-out), unlike 1-3.
  5. **Childless nominated parents** (added 2026-09-26, adversarial review) — the operator's OWN "nominated parents with no children" framing (distinct from metric 2's "had a link, lost it"), made measurable: a PARENT_CHILD adjudicator verdict — Route A `theme_subtheme_routed`, Arm B `theme_merge_parent_child`, or #505's own `theme_parent_pass_linked` (`db.PARENT_NOMINATION_EVENT_TYPES`, one shared regex parses the nominated parent name out of all three summaries) — named a parent in the last 30 days that is STILL a live theme but has no live theme pointing at it as a child today. A nominee that later retired is attrition, not a bug, and is excluded the same way metric 2 already excludes it.

  **Ecosystem-read failure is a graceful DEGRADE, never a false alarm** (adversarial-review fix, 2026-09-26): metrics 1-2 don't need `eco_map` at all (`containment_parent` reads no ecosystem data); if `get_theme_ecosystem_map` fails, metrics 3-4 and the root-vs-catch-all half of metric 1's kind-count are skipped (recorded `None`, `ecosystem_skipped_reason` set in the audit row) rather than computed off an EMPTY map — an empty map makes every live theme resolve to `E_UNASSIGNED`, so a naive continue would report a false 100% catch-all / 100% concentration off a pure read failure and could page against real history.

  **A genuine internal failure is LOUD, never dark** (adversarial-review fix, 2026-09-26): the check used to return early on a failed window query with NO audit row and NO alert — the function never raises, so the scheduler's own wrapping `except Exception: notify_job_failure(...)` around this call was unreachable, and the evening line silently vanished with no trace. Any such failure now writes a `status=error` audit row AND calls `core.notifications.notify_job_failure("theme_hierarchy_health_check", ...)` directly (`health_checks._hier_report_failure` — the same "a health guard calls its own notifier" idiom `check_recorder_failure_rate` already uses in this file), while the function itself still never raises. **Registered in the nightly liveness sweep** (`_DETECTOR_LIVENESS_TABLES`, keyed on `mi_audit_log` + `event_type = 'theme_hierarchy_health'` via its `extra_where` slot) so a night this check never even RAN (crash before reaching its own audit write, or dropped from the scheduler) is caught too — the exact "1-of-94 for 11 days, nothing could tell anyone" failure mode this whole check exists for, reproduced one layer up. ⚠ Follow-on caught the same night, before shipping: that loud `status=error` row (and the pre-existing thin-board `skipped` row) writes `metrics={}` — a real DICT, so a bare `baseline is not None` check in `_evaluate_theme_hierarchy` passed while every field was missing, and `baseline.get(x) or 0.0` then substituted 0 for the missing value, manufacturing a false day-over-day SPIKE the very next night off nothing but a read/skip failure. Every self-baselined check (metrics 3-5) now also requires `baseline.get(<field>) is not None`, matching the orphan-growth branch's already-correct guard.

  **Metrics 1-2 derive LIVE off `mi_themes`' own history every run — EXCLUDING history from before 2026-07-25** (the #471 persistence fix; adversarial-review fix, 2026-09-26): the 1-of-94 incident ran for 11 days on that known bug, so a max-of-history floor built off it would calibrate against broken behaviour as if it were normal noise. Only the HISTORICAL series each derivation replays is filtered — today's own reading never is. **Metrics 3-5 CANNOT be derived off `mi_themes` history at all**: `mi_theme_ecosystems` is current-state-only (no date column) and the nomination metric is an audit-log EVENT scan, not a daily snapshot column — none of the three has independent history to derive a floor from. So, like `run_db_growth_check`, all three self-baseline against this check's OWN accruing `theme_hierarchy_health` audit rows and stay silent until enough self-collected history exists (n=0 at ship, same bootstrap idiom). The evening line and audit summary render ruling-(5)'s own vocabulary in PLAIN WORDS, no shorthand, no internal codes and no redundant date (`health_checks._hier_format_summary`; ecosystem codes mapped to their human `theme_ecosystems.yaml` name via `_hier_ecosystem_name` — never the bare code) — e.g. *"10 of 118 themes sit under a parent theme, 108 under their sector group, none unassigned; no links lost this week; largest group is Enterprise software at 10%"* — never "orphan," so the wording cannot contradict the SSoT's "117 of 118 have a parent" claim (a root under its ecosystem IS a parent, by that ruling), and a flagged night names WHICH flag fired in words, not just a count. One such line renders on the operator's evening briefing EVERY night (`get_theme_hierarchy_evening_line`, reads tonight's own audit row, fails silent) — the actual gap the 1-of-94 incident exposed, since no surface rendered this at all before #505/#506. **Skips (writes a "skipped" audit row, computes nothing)** below `_HIER_MIN_LIVE_THEMES=10` live themes (the 07-28 zero-row crash night). Tests: `tests/test_506_theme_hierarchy_health.py`.

- **#655 signed THEME-CORRECTNESS test (2026-09-27, operator-signed bars, `agents/market_intelligence/theme_correctness.py::run_theme_correctness_check`, wired into `_post_nightly_audit_job` at 17:30 ET right after the #327 population check)**: are the right stocks together, and is a new group named fast enough — read-only, $0, no LLM, never touches `mi_themes`/membership. Full derivation + the probe numbers the bars were signed against: `docs/analysis/655_theme_correctness_test_2026-09-27.md` (its CORRECTED section wins). Four signed bars, all on the engine's own market-adjusted co-movement scale (`market_adjusted_correlation.py`, 60 sessions, imported not re-derived):
  - **G1 member fit** — leave-one-out tie of each member to its own theme's basket ≥ `ASSIGN_COMOVE_BAR` (0.35) for ≥ 90% of judgeable member-pairs (signed baseline 2026-09-25 board: 90.7%, 534 of 589).
  - **G2 misfiled** — a member tied < 0.35 to its own theme AND ≥ 0.35 (and ≥ own + 0.20) to a DIFFERENT live theme, ≤ 5% of judgeable pairs (baseline 3.4%, 20 of 589).
  - **G3 beats a random basket** — theme cohesion (mean pairwise tie) beats a size-matched random control's p95 (RS-composite × volatility tercile, 500 draws) for ≥ 90% of themes (baseline 87.3%, 103 of 118 — the one bar failing today; small 2-3 member themes are the shape defect).
  - **G4 shape** — themes under 3 members ≤ 10% of the board (baseline 8.5%, 10 of 118).
    - **Reported two ways (operator 2026-10-08, "Ok")**: the signed bar above, unchanged, and `g4.settled` — the same share with rule B's held themes (`waiting_night_names`: weak Fading, under 3, not under 3 the previous night) left off the board. Rule B's one-night wait keeps each newly shrunk theme for a night, which holds the signed figure near 12%; the wait's DONE-WHEN reads `settled` (10-08: signed 12.3%, settled 6.1%).
  - Plus, no bar: the judgeable-theme share (themes with ≥ 1 judgeable member).
  - **Step-2 naming latency** (separate signed target, same section): a genuinely NEW group — re-mints excluded via `compute_theme_latency`'s `held_between` (≥ half the founders already sitting in ONE live theme on ANY board night between first sighting and birth, ported from `scripts/probes/_655/critic_latency.py`) — is named within a median ≤ 10 trading sessions of its first stored `mi_correlation_clusters` sighting (baseline 37 sessions, n=9, censored at the 40-session lookback cap; tighten to 5 once 10 holds).
  - **Design**: every check is a PURE function over plain inputs (board rows / excess-return vectors / scored-universe rows / theme+cluster history) — no DB needed to test the maths; `run_theme_correctness_check` does the ONE async load (the live board via `db.get_active_themes(stale_after_days=7)` — never re-derived, the closes `ep_theme_belonging.fetch_closes` already reads, `mi_stock_scores`, `mi_themes` history, `mi_theme_renames`, `mi_correlation_clusters`) and writes ONE `mi_audit_log` row a night (`event_type='theme_correctness_check'`) carrying every value, its n, its bar, pass/fail, and tonight's births with lag + re-mint flag. Never raises: a failed load writes an error row and pages `notify_job_failure`, same contract as `run_delayed_entry_population_check` (#327); registered in `_DETECTOR_LIVENESS_TABLES` on that row. G3's random draws consume a LOCAL `random.Random(655)` in the exact call sequence the probe's global `random` module consumed — reproduced bit-for-bit by `tests/test_655_theme_correctness.py`'s anchor test against `scripts/probes/_655/grouping/`'s captured board (534/589, 20/589, 103/118, 10/118). Measured wall time on the anchor's real scale (118 themes / 711 slots / ~2,500 tickers × 60 sessions) plus a synthetic ~6,700-row theme history / ~4,000-row cluster history: ~3.7s of pure compute (G1+G2 ~1.3s, G3 ~2.4s, G4 + latency negligible) — DB I/O is additional but the same shape of query the engine's own `_load_comove_context` already runs nightly at similar scale.
  - **Not built here**: identity (is the theme named for its real driver) — the 2026-09-27 doc found no board-wide bar that beats a random alternative; it stays a named-case list (the miners/#491) for the operator, not a nightly check.

## Two-lane detection architecture + the judge-inference feed (#322)

Theme DETECTION runs on two structurally different lanes, both bottom-up (Pradeep:
themes emerge from price action, never a hypothesis fed in):
- **Lane 1 — price-action clustering** (this file's engine): RS/sector correlation
  against EXISTING clusters (`_assign_uncovered_to_themes`) or new-cluster discovery.
  Needs the ticker to CORRELATE with other names — a single name never clusters alone.
- **Lane 2 — narrative tracking**, two sub-lanes, both feeding
  `get_narrative_theme_candidates` → the judge's `active_narratives` context:
  - ⚠ **The grouping prompt's `ep N` is the 2026-08-22-scale score, on purpose** (2026-11-22,
    `ep_rubric.model_prompt_score`): EP scores are stored 0-100 from 2026-11-28, but this
    prompt (v1 and v2) keeps printing the number it always printed, because its cohorts
    reach the load-bearing grade judge. Changing what the model reads is a grading-input
    change (operator sign-off + the ADR 0030 judge-eval gate). The population cut is
    `ep_rubric.LANE2_MIN_EP_SCORE`. Pinned byte-identical: `tests/test_ep_score_0_100_invariant.py`.
  - `discover_narrative_themes` (#167, `theme_engine.py`, source='narrative_cogap')
    — SAME-DAY co-gap: groups today's EP alerts by shared story via one Sonnet call.
    Drops the whole pass below 2 qualifying alerts (`len(cand) < 2`) and requires
    `len(tks) >= 2` to keep any proposed theme — **structurally needs 2+ co-occurring
    names**, never a single ticker.
    **v2 — INCREMENTAL NARRATIVE REGISTRY (built dark 2026-07-27, flag
    `lane2_grouping_v2` in mi_safeguard_state, operator-signed and flipped on
    2026-08-09 (commit `9b4c5d7`); the DEFAULT is fail-closed off — see "Live
    toggle state" below):** when ON,
    the lane is state-carrying instead of re-derive-nightly.
    State = the lane's own persisted rows: ACTIVE narratives (latest
    `source='narrative_cogap'` row per name, `db.get_lane2_active_narratives`)
    + a single-name WATCH LIST (`source='narrative_seed'`,
    `db.get_lane2_pending_seeds` / `persist_lane2_seeds`), both windowed to
    `LANE2_WINDOW_TRADING_DAYS` (10) trading days since last touch. Each night
    ONE Sonnet call sees only TODAY's qualifying alerts with full budgeted
    `grounded_text`→`claude_analysis`→`catalyst` evidence plus the compact
    roster, and answers per name: JOIN an active narrative (registry name +
    thesis FROZEN, members unioned, FIFO-capped at 12, needs ≥1 same-day
    addition), BIRTH a new theme (2+ tickers from today + watch list, ≥1 from
    today), or SEED the watch list (lone name with a real story — the cross-day
    accretion hook: WULF 07-06 seed + CLSK 07-14 alert = a 2-member birth).
    Dedup is STRUCTURAL (a continuing story is a join, never a new name);
    member overlap between a birth and an active narrative only fires the
    surface-only `lane2_possible_duplicate_narrative` audit tripwire — never an
    auto-merge. ⚠ The seed hygiene ("already a member → consumed, never seeded")
    sees ONLY the lane's own `narrative_cogap` roster — never the live `mi_themes`
    board step 5 wrote minutes earlier — so a name Lane 1 already holds can still
    be parked as a seed (HOOD 09-03, OMER 08-13; change log 2026-09-08). Seeds are outside BOTH walls by construction (not in
    `AUTO_PROMOTE_THEME_SOURCES`, not in `get_narrative_theme_candidates`'s
    source list). OFF is byte-identical to v1 (pinned by
    `tests/test_lane2_grouping_v2.py`). ⚠ GRADE-AFFECTING: this
    lane feeds the judge's `active_narratives` — the flip is operator-gated
    (CHANGE_PROCESS + fresh judge-robustness eval; the ADR-0030
    `preflight_judge_eval_gate` will fire on the grade-surface drift by design).
  - `run_theme_synthesis` (#240, `theme_synthesis.py`, source='rs_slope_synthesis')
    — cross-ticker RS-slope: proposes cohorts from coordinated accelerators/turners,
    `_MIN_MEMBERS = 3` — **structurally needs 3+ coordinated movers**.
- **S2/S3 coverage_probe** (2026-07-13, `coverage_probe.py`, source='coverage_probe';
  ⚠ RETIRED behind the `theme_birth_gate` flag 2026-07-27 — see the Phase-1
  section below; P3 survives as the birth gate's evidence primitive)
  — a THIRD, deterministic (zero-LLM) lane: for every themeless HIGH/MODERATE alert,
  independently re-discovers a peer cohort via P1 named-entity match (a peer
  company's name appearing in the alert's own `grounded_text`) + P3 market-adjusted
  co-movement + cross-session persistence. By design it NEVER reads the judge's
  `fire_axes` as an input (read-only calibration column only) — it must re-derive
  the cohort from independent evidence. **Needs a P1 peer-name hit** — a judge
  inference that names no peer at all (pure world-knowledge company classification)
  scores P1=0 and never confirms.

**#322 finding — why JBL's judge-inferred AI-infra theme was invisible to all three**:
the Holistic Grade Judge (ADR 0011) reads the full grounded catalyst text with
open-ended world knowledge and is explicitly instructed to weigh theme as the #1
Pradeep catalyst axis — it can recognize "this ONE company belongs to a theme" from
the catalyst text alone (e.g. Jabil's AI-datacenter-buildout exposure), with **no
minimum cohort size and no peer name required**. Every detection lane above has a
structural multi-member (Lane 1: correlate with a cluster; Lane 2 either sub-lane:
2-3+ same-day/coordinated names) or peer-naming (coverage_probe P1) floor a single
semantic classification never clears. The judge's `fire_axes` recorded only THAT a
theme/narrative axis lit, never WHICH theme — the name lived only in free-text
`judge_rationale`, parsed by nothing (ADR 0011 addendum 2026-06-17). Detection gap,
not a labeling gap: the signal existed and was simply never captured anywhere durable.

**The feed (shipped #322, `judge_theme_gap.py`)**: `ep_detector.py::_judge_shadow`,
right after the judge's DB write succeeds, calls `feed_judge_theme_gap` — when
`fire_axes` lights theme/narrative AND BOTH `in_active_theme` and
`in_narrative_cohort` are False (the exact booleans the judge itself was fed), it
writes a stub candidate (`db.upsert_judge_theme_gap_candidate`) into
`mi_theme_candidates_shadow` under **`source='judge_inferred'`** — name built
deterministically from sector+alert-date (never parsed from the judge's prose, so a
malformed name can never reach the table), thesis = the judge's rationale verbatim
(where "AI-infra" actually lives). Same-sector fires on the SAME calendar day merge
via ticker-set union (`ON CONFLICT (run_date, name)`, and `name` embeds the alert
date) — **no cross-day accrual**: unlike coverage_probe (whose stub name anchors on
a STABLE persistence-window date, giving it cross-day continuity), a repeat fire on
a LATER day writes a separate 1-member row under a different name, it never unions
into an earlier one. A single fire is therefore a PERMANENT reviewable ONE-member
row — below `theme_engine._PROMOTE_MIN_MEMBERS` (3), the same floor
`promote_shadow_themes` and the operator's own `/promotetheme` enforce
(`too_few` status) — promotable only if 3+ same-sector fires happen to land on the
SAME day; otherwise it's the operator's judgment call (build/rename manually, or
just watch it recur), never automatic.

**Display, not just detection (verify-operator-facing-surface)**: correct rows in
`mi_theme_candidates_shadow` are not the same as an operator-visible surface.
`/themes <ticker-or-name>` (`_handle_theme_lookup`, reactive) already covers any
source via `get_shadow_theme_candidates(include_probe=True)`. The bare `/themes`
board (`_handle_theme_query`, proactive — what the operator actually watches) now
ALSO renders a "🔎 Judge-inferred theme gaps" section reading the same
`get_shadow_theme_candidates(include_probe=True)` call, filtered to
`source == 'judge_inferred'`. This is a DISPLAY-only reader — deliberately NOT
`get_narrative_theme_candidates` (which feeds the judge's own `active_narratives`
input) — so proactive visibility today never touches the anti-circularity wall.

**Anti-circularity (mirrors coverage_probe's walls — the judge must never
corroborate itself)**: `source='judge_inferred'` is (a) NOT in
`db.AUTO_PROMOTE_THEME_SOURCES` (the nightly auto-promote allowlist — pinned by
`tests/test_judge_theme_gap.py`'s promote-wall tests) and (b) NOT matched by
`get_narrative_theme_candidates`'s source filter, so a judge inference can never
re-enter the judge's OWN `active_narratives` input on a later call. Graduation to
a live theme is always the operator's call, gated the same way as every other
non-allowlisted source.

**Known coarse-proxy limitation**: `is_theme_gap` checks the two membership
BOOLEANS (`in_active_theme`, `in_narrative_cohort`), not "does either lane track
the STORY at all" — a judge NEW-JOINER fire (matching an already-active Lane-2
narrative the ticker isn't yet a listed member of, the RCAT 5/28 class in
`ep_grade_judge.assemble_judge_inputs`'s `active_narratives` docstring) also reads
as a gap here even though Lane 2 already has the story. Accepted as an
over-capture cost for a surface-only, never-auto-promoted shadow feed (worst case
is a redundant reviewable row) — documented in `judge_theme_gap.py`, not fixed
(would need re-fetching + fuzzy-matching `active_narratives`, out of this feed's
scope).

**Memory pointer**: `theme_detection_two_lane_architecture` (informal — no
standalone memory file exists; this section + `judge_theme_gap.py`'s module
docstring are the durable SSoT going forward).

### Judge-named theme capture (#651, built 2026-09-12) — the NAME, and how late the engine is

> ⚖ **RULED 2026-09-14 — LEAVE AS IS. Do not re-raise.** He tapped the promote button on
> *Semiconductor Equipment Cycle Recovery* (ACMR+ONTO) and got *"only 2 member(s) — need ≥3. Not
> promoted."* **That is the design, not a defect:** `format_candidate_alert` states the bar in
> words and the button is meant to PERSIST so the original message goes live if the judge names a
> third (`SEED_REFRESH_DAYS = 7`). ⚠ I started removing the button for sub-bar groups and
> `test_651_judge_named_themes.py` caught it — the test encodes the persistence deliberately.
> ⚠ **Known and accepted, stated so nobody files it as a bug:** the seed sits in a 7-day window,
> so a group that never gets a third naming lets its button stop resolving silently. This one's
> tickers were last named 2026-08-07, 38 days before it paged, so it is dormant and will likely
> never promote itself. **`_PROMOTE_MIN_MEMBERS` stays 3** (ruled 2026-09-13 for the auto-promote
> lane). Whether a MANUAL tap should be exempt from an auto-promote floor was surfaced to him on
> 2026-09-14 and he ruled **leave it**. [[never-re-ask-an-answered-question]]


The #322 feed above records THAT the judge fired on an untracked name, as a sector+date
stub, and deliberately never the group the judge named. #651 captures the name itself,
structured, from the prose the judge already wrote (`mi_ep_alerts.judge_rationale`): the
nightly job `judge_named_themes_extract` (18:20 ET, bounded batch) runs one Sonnet call (Haiku until 2027-01-01) per
still-owed alert (`judge_named_themes.extract_pending`) and writes one row per
`(alert, group)` into **`mi_judge_named_themes`** — `group_name`, a model-proposed
`canonical_key`, the judge's own sentence as `evidence`, `judge_says_untracked` — plus a
`(none)` sentinel for an alert that named nothing, so nothing is ever re-billed. **No
change to the judge's prompt or call path** (it cannot move a grade) and **off the alert
hot path by construction** (nightly, never per-scan — `ep_detector.py` does not reference
it, pinned).

**The purpose is a NUMBER, not a list — how late is the engine.** The read
(`judge_named_themes.lead_time_report`, runner `scripts/judge_named_themes_651.py
--report`) groups rows by normalised key and keeps only groups seen on **>= 2 distinct
tickers** — recurrence is the filter (one mention is a story, two names under one story
is a theme), there is no score or threshold — then asks whether `mi_themes` EVER held a
matching name (deterministic token match, rename lineage via `mi_theme_renames`,
near-misses printed beside every verdict) and reports `theme_first_date −
first_named_date` in days, positive = the judge was earlier. Verdicts `judge_earlier` /
`already_existed` / `never_matched`, each with its n. ⚠ The judge is fed our active-theme
context, so a rationale can ECHO our own theme name — the local timeline already holds a
theme literally named "AI data-center power buildout" four days before the SEI 09-08
rationale used those words. Only the dated comparison separates discovery from echo; the
name list alone does not.

**THE LINE / anti-circularity (same walls as #322):** the table is read by NOTHING that
grades, admits, sizes, enters, exits, creates or promotes a theme; the judge's own inputs
(`get_narrative_theme_candidates`, `ep_grade_judge`) never select from it
(`tests/test_651_judge_named_themes.py` group 5). Candidates surface for the operator's
ruling only. Finding: `docs/analysis/651_judge_named_themes_2026-09-12.md`; measured the
same day in prod ($0.24): of 45 groups over 144 alerts, 7 recur across >= 2 tickers — 2
named by the judge 11 and 8 days BEFORE the engine had the theme (7 tickers each), 3 already
existed, 2 never matched anything the engine ever held.

**A group named only to reject it is not recorded (bug fix 2026-12-31; single-case trigger
FCX).** The judge's only sentence was "the story does not match the active China ADR cohort";
the extractor stored China ADR as FCX's group, paged it under *Copper Miners* and offered it as
the theme's new name. Each extracted group carries a required `relation`:
`own_story` (what the stock's own business, news or move is about, also when no tracked cohort of
ours matches it), `joins` (the text places the stock in, next to or moving with the group) or
`set_apart` (named only to say the stock does not match it, or as a contrast). The model is asked
to list set-apart groups too, so a drop is visible. Code drops only `set_apart`; a missing or
unknown answer keeps the group and is counted in the audit row. (Until 2027-01-01 this was a yes/no
flag; it failed its labelled test twice, because "we track no cohort for it" was read as a no for
the stock's own story.) The 5-group cap counts kept groups. Dropped groups get no
row (all dropped = the `(none)` sentinel); each is listed with its full sentence in the
`judge_named_themes_extracted` audit row (the nightly job writes no capture file). To undo a wrong
drop, insert the group's row by hand from that audit line: an alert with any row is never read again. There is no phrase matching and no rename guard. **Rows stored before the fix are
not filtered by code.** Both pages that offer a rename now say it happens only if he taps, then
at the next theme run. Labelled set and runner: `scripts/probes/_rejected_group_1231/`.

**The surface (2026-09-12, second half — a silent list is the same trap as a fill that
quietly stops; nobody reads it, nothing happens).** After the sweep, the same nightly job runs
`judge_named_themes.surface_new_candidates` over THE SAME `lead_time_report`: a group named
on **>= 2 distinct tickers** (recurrence is the definition of a theme) whose verdict is
`never_matched` (no theme the engine EVER held — a match to a retired name is #534's
reactivation lane, not this) and that has not been paged before is **SEEDED as a shadow
candidate** (`db.persist_judge_named_seed`, source **`judge_named`**, through the same
source-guarded upsert as `persist_reactivation_seed`; name = the judge's most frequent
phrasing, tickers = the ones it was named on, thesis = the judge's own sentences) and
**PAGED ONCE** with the group name, the tickers, the judge's words, the closest names we ever
had, and the **EXISTING one-tap promote button** (`theme_synthesis.build_synthesis_keyboard`
→ `tpromo:` → `/promotetheme_id` → `theme_engine.promote_candidate_by_name`). No creation
path was invented and nothing auto-creates a theme — the tap is the operator's. The engine's
`_PROMOTE_MIN_MEMBERS` bar (3) applies at the tap; the trigger is at 2 tickers, so the alert
states the count and that the button goes live at the third — the seed is re-written nightly
with the CURRENT ticker set while the judge keeps naming the group (`SEED_REFRESH_DAYS`, the
7-day shadow window), and the button resolves the name against the newest row. Dedupe is per
group key, FOREVER (`db.get_judge_named_surfaced_keys` over `judge_named_theme_candidate`
audit rows), written only after a successful send (a lost page retries next night — loud,
never silent). **Walls, by construction and pinned (test group 6):** `judge_named` ∉
`AUTO_PROMOTE_THEME_SOURCES` (never auto-promotes), ∉ `get_narrative_theme_candidates` /
`get_lane2_active_narratives` (never the judge's own evidence), ∉ `SEEDED_ASSIGN_SOURCES`
(the #491 assignment-pool RS-floor exemption is an operator-ruled two-lane scope and was NOT
widened — seeding there would have let a judge inference bypass the RS floor into the
membership that feeds the judge); visible only to operator surfaces via `include_probe=True`.
**Liveness:** every run writes `judge_named_theme_candidates_evaluated` (counts, and per
recurring group which theme suppressed it) — a quiet month and a dead trigger otherwise read
identically; a read failure RAISES so `audit_wrap` records the failure and #501 pages.
Expected ~one page a month. $0 preview: `scripts/judge_named_themes_651.py --surface --dry-run`.

**Membership match (2026-12-03).** A group matches a theme of ours by MEMBERS before NAME:
on some date within `[first_named − 7d, last_named]` one theme holds **>= 2 and >= half** of
the group's tickers (`match_theme_by_members`; the theme's first-ever date stays the
lead-time anchor). The name rule (token Jaccard / containment) is the fallback. Trigger:
"cybersecurity sector rally" on NET + NTSK paged as "no theme of ours matches" while
*Network Security & Zero-Trust Edge* held both.

**Scenario pages (2026-12-03, operator rulings the same day).** He liked the NET/NTSK catch;
the stock list was too thin (2 names) and the promote button would have duplicated a theme we
hold. So a matched group is no longer dropped: it gets the page its scenario calls for. The
discriminator is **how much of the theme moved that day**, not "the group covers X% of the
theme" (the judge's names covered 2 of 16 members on 12-03; any coverage bar would have filed
a sector rally under "narrow"). Everything day-based anchors on the key's LATEST naming date
`D` (one key covered two events: NTSK 11-19 earnings sympathy, NET 12-03 the NSA advisory).

Symbols — `N` tickers the judge named for the key (all dates) · `S` named on `D` · `W` other
same-day gappers whose grader news names the same event · `E = S ∪ W` · `G = N ∪ W` · `T` the
matched theme · `P(X)` = of theme X's members with both closes, the share in `E` or up
`>= MOVE_BAR_PCT` on `D` · echo = the NAME rule also matches `T`.

Thresholds (`judge_named_themes.py`, all stated before any data was read): `MOVE_BAR_PCT`
3.0 (close-to-close on `D`), `SAME_MOVE_SHARE` 0.50 ("most" is his word; 50% is the literal
read), `PAGE_WINDOW_DAYS` 3 (inclusive), `THEME_SIZED_MIN` 3 (= `_PROMOTE_MIN_MEMBERS`),
`MIN_PRICED_SHARE` 0.70, `ROW2_REPAGE_DAYS` 7, `MAX_THEME_MEMBERS` 20 (= `MAX_THEME_STOCKS`).

**Gate for every new page kind:** `D` within the last 3 calendar days (so the first run after
a deploy pages nothing from history), no sent page for `(key, D)`, and theme-sized: `|E| >= 3`,
or `|N|` reaches 3 for the first time on `D`. First hit wins (`classify_group`, pure):

**Live holder beats a retired or missing match (fix 2026-12-03, single-case trigger: the
quantum key matched the retired 'Quantum Computing Pure-Plays' while the live Fading 'Quantum
Computing Hardware Pure-Plays' held IONQ/QNT/RGTI — row 7 would have paged a duplicate
Promote).** Before rows 1, 4/5 and 7, and before the gate: when `T` is unmatched or not live,
check every live theme (`get_active_themes(7)`, any non-Retired stage incl. Fading) against
the day's names — a theme that holds `>= 2` of `E` and `>= half` of `E` (or the same of `G`,
or of `N`: the membership rule against today's live themes — without it a group alone on its
day, whose `E` carries another event's names, missed its live theme) IS the group's theme, and rows 2/3/12/13 apply to it exactly as to a live `T` (echo = the NAME
rule against that theme). Exactly ONE live theme may clear the bar; two that tie fall through
to row 4 (or, with a retired `T`, to row 7). A retired match never wins over ONE live theme
holding the names. Known limits: that tie with a retired `T` still pages row 7's Promote (a
parent and its linked sub-theme both holding the names would do it); the holder is ranked on
its overlap with `E ∪ G`, so a theme holding another event's names can outrank the one holding
the judge's own.

| # | Scenario | Detected by | Page | Buttons |
|---|---|---|---|---|
| 1 | No match | no live holder (above); none below; `|N| >= 2` (the original trigger, ungated) | "Judge-named group — no theme of ours matches" + the widened list with the day's % | Promote (`tpromo:<12hex>`); seed = `N ∪ W` |
| 2 | Same move inside one theme | `T` matched and live, and (`P(T) >= 0.50` or echo or the group's name is one sector's day, `is_sector_day_label` — review fix 2026-12-03, single-case trigger) — or, unmatched, a live theme holds >= 2 of `G` with `P >= 0.50` ("theme in motion") | "Rally inside our theme: `<T>`" + "k of n members moved"; every member with the day's %; then the same-news names not in it and where each sits | NO promote. "Add `<tk>`" per addable name + "Add all" (on a two-group day incl. the unowned same-news names `X` this page found — ruling 2026-12-03 R1); "Rename our theme to `<group>`" only if `rename_offer` passes |
| 3 | Narrow driver inside a broad theme | `T` matched and live, `P(T) < 0.50`, not echo, and the group's name is NOT one sector's day (an event label with a one-word durable core: "cybersecurity sector rally" claims the theme moved, and a sub-theme named after one day's move is never offered; "AI server upgrades" keeps two durable words and can still be a narrow driver) | "New driver inside `<T>`: `<group>`"; event names only | "Promote as sub-theme of `<T>`"; "Rename our theme to `<group>`" only if `rename_offer` passes (ruling 2026-12-03 R3) |
| 4 | Spans 2+ themes | no match and no single live holder; >= 2 live themes each hold >= 2 of `G`; none moved as a whole | "Move across our themes: A + B" | Promote |
| 5 | Partial overlap | no match and no live holder; a live theme holds >= 1 of `G` | page 1 + "k of its n names sit in `<A>`" | Promote only |
| 6 | Names the engine cannot see | no `mi_stock_scores` row on the latest complete run, or close < $10 / ADV$ < $10M | a tag on any page: "not scored" / "below the leaders floor" | never in an Add button |
| 7 | Theme retired / dormant | `T` matched, not in `get_active_themes(7)` (nor a live name in its rename lineage), and no live theme holds the day's names (live holder, above) | "New move in a group we retired: `<T>` (last live `<date>`)" | Promote under the GROUP's name |
| 8 | Recurs and grows | a new naming date on a paged key | promote-type pages never re-page (forever by key; the seed is re-written for 7 days under the name the page's button carries) | — |
| 9 | Event-label name | `is_event_label` | any | rename hidden; a promote page's seed prefers the most frequent non-event phrasing, else the page says "event-style name"; a matched group whose name is one sector's day (`is_sector_day_label`) is row 2, never row 3 |
| 10 | One-day spike | a promote page never named again | page says "One day so far." | the button stops resolving after the 7-day seed window |
| 11 | One name from the judge, 3+ in the news | `|N| = 1`, `|E| >= 3` (`PAGE_ONE_NAME_KEYS`, kept on — ruling 2026-12-03 R2) | classified as above on `G` | as its row |
| 12 | Matched, nothing theme-sized | gate fails | none; the audit row says why | — |
| 13 | Prices not in | < 70% of the theme has a close for `D` | none, no page row; retried next night ("deferred: prices") | — |

- **Widening (`same_event_names`, no model call).** One read of `mi_catalyst_tier_shadow`
  (`news_summary` cut at 600 + `claude_analysis` at 300 — the caps it was scored on) for `D`
  and the 90 days before. Tokens: lowercase, possessives dropped, length >= 3, minus a fixed
  stop list, crude singular. A token is **rare** when it sits in at most `max(2 rows, 1.5%)`
  of the prior-90-day rows; a seed's signature = the rare tokens of its own row on `D`;
  another row is a same-event name when it shares **>= 3** signature tokens with ONE seed;
  cap 12. Scored once, as written, on 12 labelled multi-name events + 26 singles
  (`scripts/probes/_mktnews_1203/`): 12-03 with NET as the only seed returns CRWD, FFIV, FTNT,
  IONQ, QNT, RGTI and none of the five text-silent names; pair recall 72/88 (82%); 3 of 12
  events fully missed (CoreWeave / Nvidia sympathy, Bitcoin — their words are not rare);
  4 false names from event seeds, 2 on the singles. ⚠ The labels came from an agent read, not
  from him. An event built from common words is missed by design.
- **Two groups, one day: whose same-news name is it (`assign_same_news`; fix 2026-12-03, found
  by the post-deploy dry run — one event, the NSA post-quantum advisory, moved cyber AND quantum
  names, so "cybersecurity sector rally" and "quantum-sector rebound" got the same `W` and the
  quantum page would have listed CRWD/FFIV/FTNT/NET and carried them into its promote seed).**
  Applies only when 2+ keys that PAGE share the same `D`: who pages is first decided on every
  key's own list (the single-group run, unchanged); a key silent that night (one name, already
  surfaced, nothing theme-sized) never takes a name off a page or gains one. The paging keys'
  widened names are pooled and each is assigned: (1) to the group(s) whose named tickers
  `N` include it; else (2) to the group(s) whose matched theme `T` (live members, or the retired
  theme's recorded members) holds it; else (3) to nobody — then it is `X`, kept ONLY on the
  pages whose own matcher found it, as "same news, not in this theme", never in `G` (so never
  in a promote seed, and never a button on a non-rally page); there it still counts in `E` (the
  theme-sized gate) and in `held` (theme in motion / spans) exactly as before the split. **On a
  "Rally inside our theme" page that found it, `X` IS an Add candidate** (after the group's own
  names, same `addable_names` checks and 20-member room; listed as "same news, no theme of
  ours") — operator ruling 2026-12-03 R1 ("go with rec"; FFIV/FTNT on 12-03 were display-only).
  The press needs no change: it adds only what the page row's `add_tickers` holds. A name assigned to group A
  is REMOVED from group B's `W` (not on B's page, seed or buttons); it is added to A's `W` even
  if A's own matcher missed it. A name in `N` of one group and in `T` of another goes to the
  `N` group only. Unmatched groups have no `T`. A key that goes silent BECAUSE of the split
  (it was theme-sized only on the other event's names) stays silent, and the remaining keys
  re-split from their original lists, so the names it held return to the pages still going out.
  A key ALREADY paged for `D` on an earlier night still owns its `N`/`T` names on `D` (and
  counts toward "2+"): a group paging that day later never carries them. A key that only
  refreshes its seed (already surfaced, silent tonight) never takes a name off a page, but its
  refreshed seed keeps only the names assigned to it against the groups paging that day.
  ⚠ Consequence (ruling as written, OPEN): when BOTH paging groups' matchers found an unowned
  name and both get a rally page, BOTH offer its Add, each into its own theme — on 12-03 with
  the live quantum theme, FFIV and FTNT get Add on the cyber AND the quantum rally page
  (pinned in the live-quantum test). Nothing is added without his tap; the press does not check
  other themes, so tapping both puts the name in both themes. Which page keeps the Add when two
  found it is his fork (no rule named yet).
  Expected 12-03: the quantum seed holds no CRWD/FFIV/FTNT/NET; IONQ/QNT/RGTI sit on the quantum
  page when quantum's `T` holds them or it named them, otherwise they stay as `X` where found.
- **Add list (`addable_names`).** A name gets an Add button when it is in no live theme, has
  no `mi_theme_exclusions` row for `T` (lineage-expanded loader), no active un-bypassed
  cooldown for `(ticker, T)`, is scored and above the leaders floor, and `T` stays <= 20
  members. Everything else is listed with its reason.
- **Rename offer (`rename_offer`), on rally AND new-driver pages (operator ruling 2026-12-03
  R3, "go with rec"; it used to be hidden on new-driver pages as "narrower than the theme").**
  Never where it cannot work (normalises to `T`'s own name, over 80 chars, already a live
  theme). With `RENAME_HIDE_EVENT_LABELS` (on — ruled kept 2026-12-03) also hidden for a name carrying an event
  word (`rally, selloff, sell-off, rebound, bounce, move, surge, spike, squeeze, rotation,
  sympathy, relief, strength, weakness, pullback, breakout, earnings, beat, upgrade,
  read-through`; "recovery" is NOT one — durable names of ours use it), for fewer than 2 words
  after dropping event words and `sector / industry / stocks / names` (a sector's day,
  `is_sector_day_label`, is both). The page says "No rename offered (<why>)" when hidden. A
  new-driver page can carry both Promote-as-sub-theme and Rename for the same name: tapping
  both is safe — whichever lands second is refused by the existing checks (the run refuses a
  rename onto a live name and the 18:20 job reports it; a promote onto a live name is left
  intact). Why the event hide: a theme name is permanent and is the test every member is checked against on
  Mon/Wed/Fri — "does CHKP fit 'rally'?" has no answer.
- **Dedupe.** `mi_judge_named_pages` is UNIQUE `(group_key, trigger_date)`, written BEFORE
  the send with `sent_at` NULL and marked after (a failed send retries on the same row).
  Promote-type pages (1, 3, 4, 5, 7, 11) stay forever-by-key through the
  `judge_named_theme_candidate` audit row. A "same move" page: one per `(key, D)`, one per
  theme per `D` (a second key hitting the same theme is folded into the audit row), and at
  most one per theme per 7 days unless it offers a name never offered before. A key that got
  a "same move" page never later gets page 1.
- **His tap only (`judge_named_press.py`, the `ladder_press` shape).** A page writes one
  `mi_judge_named_pages` row and, for promote pages, the shadow seed — never `mi_themes`.
  The three actions ride the EXISTING `tpromo:` callback (the orchestrator forwards the
  payload verbatim as `/promotetheme_id <payload>`; a payload with a dot goes to the press,
  a bare 12-hex is the unchanged promote — **no `channels/telegram.py` change**):
  `tpromo:add.<page>.<token>.<i|a>` · `tpromo:ren.<page>.<token>` · `tpromo:sub.<page>.<token>`.
  The 16-hex token on the page row is what keeps them his: the chat assistant can reach
  `/promotetheme_id` but cannot know a token. One transaction, page row `FOR UPDATE`, token
  compared in constant time, allowlist re-checked, a second press answered "already …", the
  answer built from a re-read after the commit.
  - **add** → `db.assign_ticker_to_theme(..., conn=)` on the theme's LATEST row (a
    next-morning tap works), cooldown lifted, `theme_manual_assignment` + `judge_named_press_add`
    audited. Refused while `nightly_data_pull` is `running` (the theme run would overwrite
    it), when the theme is no longer live, or past the 20-member cap.
  - **rename** → files `mi_theme_rename_requests`; applied by the next theme run (below).
  - **sub** → `promote_candidate_by_name(seed, today, parent_theme=T)`: the row is born with
    `parent_theme`, the next run reads it into `prior_sub_parents`, and the overlap merge does
    not fold the sub-theme back into its parent (`SUBTHEME_PARENT_LINK`).
- **Liveness.** The nightly `judge_named_theme_candidates_evaluated` row now carries, per
  group, the bucket, `P` and the reason (`| same_move PAGED P=9/16: …`, `| silent: matched
  '<T>'; nothing theme-sized …`, `| deferred: prices — …`), plus the one-name keys evaluated
  inside the window. A "same move" page writes `judge_named_theme_page`.
- **Not reachable here (stated):** the post-quantum miss (SEALSQ at $1–3). The widening reads
  the gap board, which has its own price floor; the page can only TAG a name the engine cannot
  see. That gap belongs to the "feed the dashboard's weekly leaders into discovery" proposal.

### 2026-09-13 (late evening) — the ASSIGNMENT JUDGEMENT is now on the EP money path (`judge_theme_fit`)

**What changed**: `theme_engine.judge_theme_fit(ticker, description=, sector=, themes=)` asks the
nightly assignment pass's own question — the SAME prompt body, `assign_stocks_to_themes` tool and
rules (*clearly matches the thesis / when in doubt do not / most specific theme / exact name*),
since #661 (2026-09-20, change log) through the shared one-call primitive `_assignment_turn`
rather than through `_propose_assignment_batch` itself — of a caller-supplied theme SHORTLIST,
with the assign tool forced and no Opus advisor loop. It is stage 2 of the EP theme-bonus BELONGING test
(`ep_theme_belonging.py`, SSoT `docs/setups/magna53_ep.md` 2026-09-13): correlation shortlists ≤3
paying-stage themes, this judgement decides, and a confirmed fit pays the +10 on the EP score.
The prompt builders are extracted (`assignment_shared_prefix`, `_assignment_stock_line`,
`_assignment_theme_line`); the nightly render is byte-identical (pinned by literal in
`tests/test_ep_theme_fit.py`).

**⚠ What that means for anyone editing the assignment prompt**: its wording is now a SCORING
input on the money path, not only a nightly membership input. A "nightly-only" edit to the rules
text, the tool schema or the stock/theme line format silently moves EP scores the next morning.
Edit it as a detection-criterion change (CHANGE_PROCESS, magna53_ep.md) — that is the price of
having ONE definition of "fits a theme" instead of two that drift.

**Telemetry is separated on purpose**: the EP-time caller logs to the cost meter as
`ep_theme_fit` and writes `ep_theme_fit_llm_proposed` / `ep_theme_fit_silent_stop` audit rows —
never the nightly's `assignment_llm_proposed` / `assignment_silent_stop`, which
`data_gated_reviews.yaml` and `health_checks` read as the NIGHTLY pass's health (a dead nightly
must not look alive because the morning scan proposed something). Bounds live in
`ep_theme_belonging.py` (≤3 calls/tick, ≤40/day, 15 s timeout, premarket only, cached per day).

### 2026-09-13 — birth gate `observe` → `on` (OPERATOR-SIGNED)

**Trigger**: he asked why the gate was still observe-only and what to expect on flipping. It had
sat in `observe` for **45 days** (since 2026-07-30). Its gating review
(`theme_birth_gate_observe_calibration`) had its evidence bar — 8 clean `theme_date`s since
2026-07-29 — **met on 2026-08-07**; the predicate now reads **32**. It never surfaced as an
operator ask because the entry carries `earliest_review_date: 2026-10-01`. **Un-run, not blocked.**

**Evidence** — the forward review the flip required, run 2026-09-13 on **168 recorded verdicts**
over the 45-day observe window (`mi_theme_birth_candidates`):

| verdict | n | share | avg member RS | sightings |
|---|---|---|---|---|
| `join` | 86 | 51% | 63.0 | 1–14 |
| `await_second_sighting` | 53 | 32% | 68.5 | **1 only** |
| `birth` | 26 | 15% | 70.6 | 2–8 |
| `held_floor` | 3 | 2% | 29.3 | 2–5 |

- **Clause (a)/(c) — the wait arm lost nothing.** All 53 `await_second_sighting` candidates sit at
  exactly **1 sighting and never recurred** — one-day corpses. All 26 `birth` verdicts have 2–8
  sightings and birthed. ⚠ Verified the counter is not broken before believing it: `sightings`
  reaches **14**, with 107 rows above 1 and 107 whose `last_seen > first_seen`.
- **The 2026-08-11 objection does not survive.** It held that the defense theme
  {PLTR, TSAT, VOYG, AMRC} *"would not have been born that night at all"*. The candidate row:
  `U.S. Government/Defense Spending Surge`, verdict **birth**, sightings 2, first_seen 08-04,
  **born_date 08-05**. A **one-day delay**, not a suppression. The note stopped before the
  resolution.
- **Clause (b) — the join arm stops real duplication.** Three of the top ten joins name the SAME
  theme as their join target (*Gold & Precious Metals Miners Rotation*, *Government & Defense IT
  Services Providers*, *Precious Metals Royalty & Streaming*); others are plain synonyms
  (*Major US Passenger Airlines* → *U.S. Domestic Passenger Airlines*).

**Anticipated effect**: fewer, fuller themes. ~Half of new births fold into existing themes rather
than creating new ones, directly addressing *65% of 127 themes hold ≤5 members* and *20 themes sit
at 2, below `_PROMOTE_MIN_MEMBERS = 3`*. Expect theme birth ~1 day later for genuinely recurring
cohorts, and ~53 fewer one-day themes per 45 days. Almost nothing blocked outright (3 of 168).

⚠ **THE JOIN ARM IS NOT THE ONLY THING THAT CHANGED — TWO LANES RETIRED THE SAME INSTANT, and the
first version of this entry omitted both** (caught by an advisor review the same evening; he was
told only "fewer, fuller themes"):

1. **`shadow_v2` is retired** — its nightly pass is skipped (`run_theme_discovery_shadow`, scheduler
   5b) AND it leaves the effective auto-promote allowlist (`db.resolve_auto_promote_sources` returns
   `{narrative_cogap, rs_slope_synthesis}` at `on`). Nothing is lost: its a/a2 selectors were ported
   into Lane-1 discovery FIRST (`theme_engine.py:7428`), so those cohorts now arrive through Lane-1
   — which births at `NEW_THEME_MIN_STOCKS = 2`, not at `_PROMOTE_MIN_MEMBERS = 3`.
2. **The `coverage_probe` job is retired** (P3 survives as evidence annotation only).

🔴 **CONSEQUENCE — the effective auto-promote allowlist shrank from 3 sources to 2, so the night's
theme count will fall for TWO independent reasons** (joins acting, and a lane no longer feeding
promote). A birth-count drop is therefore **NOT** evidence the join arm worked: read the `join`
verdicts in the `/on]` rows, never the total. #655's Monday verify is written against that.

🔴 **"FEWER, FULLER THEMES" ABOVE IS HALF WRONG — the gate makes NO theme fuller, and it was never
built to** (found 2026-09-13 evening; the error is in this entry, not in the gate). A `join` verdict
is **de-duplication, not a merge** — `theme_birth_gate_derivation_2026-07-27.md:36`: *"Joins are
dedup, not kills: a birth suppressed because its cohort already lives on the board under another
name loses nothing… the bet stays on the board."* `join_target` is recorded for the ledger only;
there is no membership write, by design. The gate's whole effect on a non-birth verdict is
`new_themes = _gate_passed` (`:7897`).

⇒ **Read the effect as FEWER themes. Not fuller ones.** 86 of 168 observe verdicts (51%) were
`join`; step 1's defect (*65% of themes hold ≤5 members*) is untouched by this gate, and #655's
claim that the join arm is the lever for it has been corrected.

**Residual gap — the design's PREMISE, not its mechanism.** *"already lives on the board"* is exact
at overlap 1.00 and false below it. Measured on all 86: **64 (74%) are overlap 1.00 — nothing
orphaned, dedup exactly as designed**; the other **22 (26%) orphan ~2.1 members each** (~1 member a
night in no theme, where `observe` gave it one), because `BIRTH_GATE_JOIN_OVERLAP = 0.5` is
intersection-over-smaller — a cohort joins on a MINORITY of its own members; 7 of 86 are cohorts of
≤3 joining on a single shared ticker. `_assign_uncovered_to_themes` cannot catch them: Step 2b
(`:7767`) runs once, BEFORE discovery (`:7790`) and the gate (`:7844`).

**Recommendation (HIS call): keep `on`, floor stays 3, and close the partial-join orphan gap** —
either by re-running assignment on the orphans with the target hinted (NOT a direct `join_target`
write, which would bypass exclusions/cooldowns/bans/protected/F4) or by a small-cohort join-overlap
floor. `BIRTH_GATE_JOIN_OVERLAP = 0.5` was set with no small-cohort analysis.

**Promote floor** (`_PROMOTE_MIN_MEMBERS = 3`): lowering it to 2 was recommended and **WITHDRAWN**
the same evening — 6 of 8 two-member Lane-2 cohorts would draw a `join` (suppressed, identical to
today), so it buys two themes in 120 days. §11 of
`docs/analysis/theme_flow_and_the_0931_seam_2026-08-11.md` measured the same floor 33 days earlier
and its verdict — *"real but small, and for the EP-gap population specifically, unconfirmed"* —
**stands.** No recorded derivation exists for the value 3 (arrived with #226, `36e73843`).
Full evidence: `docs/analysis/lane2_grouping_quality_2026-09-13.md`.

**Reversion-flag**: INSTANT and no redeploy — `set_theme_birth_gate_mode('observe')` (or `'off'`).
The toggle is DB-backed in `mi_safeguard_state`; every reader fails closed to `off`.

⚠ **ONE JOIN IS UNRULED AND WILL NOW ACT.** `Emerging Bitcoin & AI Cloud Compute Miners` would JOIN
`Bitcoin Mining Equities Momentum Basket`, members including **APLD, NBIS, IREN**. That is the #491
case — he ruled on 2026-08-04 that the miners are *"converting into AI infra plays"*, a fundamental
shift and not a merge. **The flip was authorised with this flagged and unresolved**; if that join
lands wrong, it is the first thing to look at, and `/vetoecosystem` and a mode revert are both
one step.

### 2026-09-13 (same day, ~19:22 UTC) — REVERTED `on` → `observe` ON HIS INSTRUCTION ("Revert")

**Why**: the evidence I gave him to authorise the flip was circular. I reported *"all 53
`await_second_sighting` candidates were single sightings that never recurred — one-day corpses"* —
which restates the bucket's own definition, since under `observe` the theme was born anyway and the
candidate never re-presented. Measuring what those 53 cohorts actually did: **5 lived one day, 48
lived 2+ days, 20 lived 14+ days** (longest 31). The claimed *"~53 fewer one-day themes per 45
days"* is really about **5**, and the hold would have delayed 48 real themes by a night each.

**Second, unargued effect**: the same toggle retires `shadow_v2` — 445 of ~547 shadow candidate rows
(81%) — whose promote lane produced **224 of 495 themes born** in 120 days (45%), 120 of them
lasting 5+ days. Its a/a2 selectors were ported into Lane-1 first, but **that port has never run**
(market-days-only engine; last ran Fri 09-11 under `observe`). It was never argued on its own merits.

**What was NOT wrong — the arm worth keeping**: the join/dedup arm. 64 of its 86 observe-era
verdicts (74%) were overlap 1.00, i.e. the cohort genuinely already lived on the board under another
name. That is the piece the split below preserves.

**Verified from three surfaces**: the setter's read-back (`on` → `observe`), `apollo-execution`'s
independent read (`observe`), and the raw row — `theme_birth_gate | paper | observe |
2026-09-13 19:22:38+00`.

⏭ **NEXT, and it is the point of the revert: SPLIT THE TOGGLE** so the duplicate/join check can act
without the two-sighting hold and without the `shadow_v2` retirement. Three behaviours on one
3-state switch is why a good arm and two unargued ones shipped together. ⚖ Detection criterion —
his sign-off. Evidence: `docs/analysis/theme_lifecycle_diagnosis_2026-09-13.md`.

### 2026-09-13 (23:10 UTC) — FLIPPED to `dedup_only` ON HIS INSTRUCTION ("Go with rec")

Third and final mode change of the day, and the one the evidence supports. `observe` → `dedup_only`.

**What acts**: the join/dedup arm ALONE — `BIRTH_GATE_ACTED_OUTCOMES['dedup_only'] = {'join'}`, and
only on a FIRST CROSSING. `await_second_sighting`, `held_floor` and `held_no_rs` are born. Verified
live after the flip: acted verdicts `['join']`, auto-promote lanes
`['narrative_cogap','rs_slope_synthesis','shadow_v2']` — **`shadow_v2` retained**, its nightly pass
still runs, `coverage_probe` still runs, and the a/a2 Lane-1 fold stays OFF.

**Evidence it rests on** (`theme_birth_gate_dedup_only_flip` in `data_gated_reviews.yaml`, bar
declared before the query): of the 6 first-crossing joins to a DIFFERENT theme in the 45-day observe
window, **6 of 6 were correct** — 2 never appeared as a live theme, 4 died within 3 days, 0 survived
4+ days as a distinct lineage. n=6 is thin and was reported as thin; the change is ~3 suppressed
births a month and reverts instantly, so the bar was sized to the risk.

⚠ **Right-sized expectation, measured before the flip**: the gate had a verdict on only **20 of the
92** absorption/merge events in 45 days, so this prevents **at most ~22%** of the re-mint churn. The
other 72 are renamed back or absorbed by other passes before the gate ever sees them. The duplicate
problem is upstream, in naming — this is not its fix.

**Verified from three surfaces**: the setter read-back (`dedup_only`), the raw row
(`theme_birth_gate | dedup_only | 2026-09-13 23:10:57`), and `apollo-execution`'s independent read.

**Reversion-flag**: `set_theme_birth_gate_mode('observe')` — instant, no redeploy.
**Forward tripwire**: any cohort suppressed in `dedup_only` whose members later form a durable
distinct theme is a WRONG suppression — surface it immediately, do not wait for a review.

**Status**: shipped 2026-09-13 on his instruction ("Flip it") after the forward review above, and
**REVERTED the same day on his instruction ("Revert")** — see the entry immediately above.
Awaiting live validation — the forward check is whether consolidated themes mature at the same rate
as separately-born ones, which needs a fresh window at `on`.

### 2026-09-13 (evening) — SPLIT the toggle: new mode `dedup_only`, the join arm alone (SHIPPED DARK)

**Trigger**: the 19:22 UTC revert above. One 3-state switch carried FIVE behaviours that were never
argued separately — (a) the join/dedup arm, (b) the two-sighting hold, (c) the derived RS floor,
(d) the `shadow_v2` retirement (nightly pass skipped + allowlist minus `shadow_v2`), (e) the
`coverage_probe` retirement — so a measured arm and two unargued ones shipped together. Operator:
*"1. Split"*.

**What shipped**: `db.BIRTH_GATE_MODES = ("off", "observe", "dedup_only", "on")`. In `dedup_only`
`evaluate_birth` computes and RECORDS every verdict exactly as in `observe` (ledger row + audit row,
tag `[lane/dedup_only]`) and the callers act on **`join` only**: `await_second_sighting` /
`held_floor` / `held_no_rs` pass through as births; `shadow_v2` keeps its nightly pass AND its
allowlist seat (`db.resolve_auto_promote_sources` returns the full frozen set); `coverage_probe`
runs; the a/a2 fold into Lane-1 stays off — a **SIXTH** bundled behaviour the five-item list omitted
(the fold is the retirement's companion; folding while `shadow_v2` still runs would double-discover
its cohorts). Which verdicts act per mode is ONE table, `theme_birth_gate.BIRTH_GATE_ACTED_OUTCOMES`,
read by BOTH call sites through `gate_acts_on` (`promote_shadow_themes` and `run_theme_engine` Step
3a.5) and pinned against `db.BIRTH_GATE_MODES` so a mode cannot be added to one and not the other;
an unknown mode acts on nothing. Promote lane: acting is restricted to FIRST crossings
(`prior is None`) — the held-cohort fidelity carve-out (now engaging in `dedup_only` as well as
`observe`, via `gate_promotes_held`) re-evaluates a still-`watching` cohort the mode promoted anyway,
and in prod that re-evaluation draws `join` against ITSELF (the board holds last night's promotion
at overlap 1.00); acting on it would cancel a maintenance re-promotion `on` never gated. Scheduler
step 5b was extracted to `_theme_shadow_pass_step` so the per-mode retirement decision is testable
the way `_coverage_probe_job` is; no behaviour change.

**Evidence** (the revert entry's numbers): the hold kills 5 genuine one-day themes but delays 48
real ones (20 lived 14+ days); (d) silently cut the lane that produced 224 of 495 themes born in
120 days; (a) is measured — 64 of its 86 observe-era verdicts were overlap 1.00. ⚠ One caveat on
that 64: the promote lane's carve-out re-evaluates cohorts it promoted itself, and those draw a
self-`join` at 1.00 under the cohort's OWN name — run
`SELECT COUNT(*) FROM mi_theme_birth_candidates WHERE last_outcome='join' AND join_target=name`
before citing 64 as "under another name" (not run tonight — the prod read was unavailable from the
build machine). The self-join also means the carve-out's "hold progression accrues" claim is weaker
than written for the promote lane: on night 2 lever 1 short-circuits levers 2-3.

**Anticipated effect**: **none until flipped** — production stays `observe`; every off/observe
parity pin passed untouched and the diff is dark by construction. At `dedup_only`: roughly half of
would-be births (86 of 168 observe verdicts) are suppressed as duplicates of a theme already on the
board; NO theme is delayed a night; `shadow_v2` keeps feeding promote; the birth count falls for ONE
reason only, so a drop IS evidence the join arm acted (unlike the 09-13 flip). The "previously-held
later PASSED" counter reads as would-have-been-delayed there — the same caveat observe carries.

**Reversion-flag**: NEW (a new mode; `off` / `observe` / `on` behave exactly as before).

**Status**: shipped DARK 2026-09-13; live mode `observe`. Flipping to `dedup_only` is the
OPERATOR's call (THE LINE) — `set_theme_birth_gate_mode('dedup_only')`, instant, no redeploy;
revert with `set_theme_birth_gate_mode('observe')`. Pins: `tests/test_theme_birth_gate.py` (48 —
join acted on and ONLY join at both sites; holds born in `dedup_only` and not in `on`; `shadow_v2`
in the allowlist and its pass running; the self-join carve-out never suppressing; every off/observe
parity pin intact).

## ONE birth gate + lane retirements (consolidation Phase 1, 2026-07-27 — 4-state toggle `theme_birth_gate` since the 2026-09-13 split, fail-closed 'off')

Behind `mi_safeguard_state` toggle `theme_birth_gate`
(`db.get/set_theme_birth_gate_mode`, **4 states — the `broker_order_ingest`
off/dry_run/live idiom plus the 2026-09-13 split**,
`db.BIRTH_GATE_MODES = ("off","observe","dedup_only","on")`,
fail-closed 'off' on any error or unrecognized string, instant no-redeploy
transitions, OPERATOR-gated). **Which verdicts each mode ACTS on is ONE table,
`theme_birth_gate.BIRTH_GATE_ACTED_OUTCOMES`, read by both call sites through
`gate_acts_on` and pinned against `db.BIRTH_GATE_MODES`** — the verdict math is
identical in every non-`off` mode; only the caller's act differs:

- **`off`** (today's production state) ⇒ **byte-identical to the pre-gate
  engine** (pinned by `tests/test_theme_birth_gate.py`).
- **`observe`** (the DEPLOY state) ⇒ **zero behavioural difference from
  `off`** — every theme is born exactly as today, promote untouched, the
  retirements inactive, allowlist unchanged, Telegram parity pinned — while
  the gate COMPUTES and RECORDS its verdict on every would-be birth: per
  candidate the outcome, the DECIDING LEVER (`reason` ∈ pass_rs_level /
  pass_rs_rising / join / await_second_sighting / held_floor / held_no_rs),
  member-avg RS, pre-birth 5-session ΔRS, IoS overlaps vs board/ledger, and
  `mode`, persisted in `mi_theme_birth_candidates` + the `theme_birth_gate`
  audit rows (summary tag `[lane/observe]`). The ledger POPULATES in observe
  so join-or-new — the biggest lever, 50/106 in the July replay — is
  exercised, not starved. Forward evidence therefore accrues BEFORE the gate
  ever touches a live theme (the shadow-first discipline every prior flip
  followed); the observe→on comparison is the run-count-gated review
  `theme_birth_gate_observe_calibration` (data_gated_reviews.yaml — fires at
  20 observe-mode gate rows ≈ 2 trading weeks, NEVER date-gated per the
  2026-07-26 ruling). Observe fidelity notes: on the promote lane a
  still-`watching` ledger cohort keeps being re-evaluated even though observe
  promoted it (so two-sighting/floor progressions accrue real data); on Lane 1
  an observe-born cohort can't re-sight (it's covered next night), so Lane-1
  verdicts read as-at-first-sighting and the review judges the two-sighting
  lever from mi_themes presence (≥2-day themes = delayed-not-lost).
- **`dedup_only`** (the 2026-09-13 SPLIT, operator: *"1. Split"*) ⇒ the gate
  acts on the **`join` verdict ONLY**, at both call sites: a first-crossing
  cohort overlapping ≥ 0.5 (intersection-over-smaller) with a live theme is
  not born — the bet is already on the board under another name. **A FADING
  target also needs ≥ 0.5 of the NEW cohort's own members inside it**
  (`BIRTH_GATE_FADING_COHORT_SHARE`, operator 2026-12-13 — a fading theme does
  not swallow a larger new cohort; change log 2026-12-13). Every other
  verdict (`await_second_sighting` / `held_floor` / `held_no_rs`) is recorded
  exactly as in `observe` and the theme IS born — no theme is delayed a night;
  `shadow_v2` keeps its nightly pass AND its allowlist seat; `coverage_probe`
  runs; no a/a2 fold (the fold is the retirement's companion — folding while
  `shadow_v2` still runs would double-discover its cohorts). Promote-lane
  acting is restricted to FIRST crossings (`prior is None`): the held-cohort
  carve-out engages here as in observe, and a carve-out re-evaluation
  self-joins at overlap 1.00 in prod (the board holds last night's
  promotion) — acting on it would cancel a maintenance re-promotion `on`
  never gated. Audit tag `[lane/dedup_only]`; the
  `theme_birth_gate_observe_calibration` review keys on `%/observe]%` and
  does not count these rows.
- **`on`** ⇒ the gate ACTS on every non-birth verdict:

- **ONE birth gate on every live-theme birth path** (`theme_birth_gate.py`):
  Lane-1 discovery (`run_theme_engine` step 3a.5, after name-inheritance,
  before #266 birth validation) AND `promote_shadow_themes` first-ever
  crossings — the previously-ungated bypass. Order: join-or-new (≥0.5
  intersection-over-smaller vs the live board; member-majority-covered
  refinement proposals are carved out — the merge/Route-A machinery owns
  those) → two-sighting bar (≥2 distinct days vs the 14d
  `mi_theme_birth_candidates` ledger, quiet entries included — the #476
  re-mint memory) → derived floor (member-avg RS ≥ 70 **OR** pre-birth
  5-session cohort ΔRS ≥ 0; derivation:
  `docs/analysis/theme_birth_gate_derivation_2026-07-27.md` — the flat ≥70
  start was derived AGAINST: it kills 19.4% of everything that ever matured;
  the rising arm exists because weak-born maturers are RISING pre-birth
  (+2.5 median) and weak-born corpses are FALLING (−5.3)).
- **Existing live themes untouched, three legs**: re-promotions of any name
  with a prior `mi_themes` row bypass the gate (maintenance); Lane-1
  re-emissions of live names pass ungated (merge owns them); the gate never
  mutates `mi_themes` (a `join` only suppresses an INSERT). Board survivors of
  the retired funnel persist via the daily engine itself (`get_active_themes`
  reads all sources; day-2+ rows are `source='live'` — verified vs prod).
- **shadow_v2 stream RETIRED** (decision 1): the nightly
  `run_theme_discovery_shadow` call is skipped (audited
  `shadow_v2_stream_retired`), and `shadow_v2` leaves the EFFECTIVE
  auto-promote allowlist (`db.resolve_auto_promote_sources`, shared by both
  walls). Its a/a2 selectors (`get_rs_accelerators` + `get_rs_recovery_slope`)
  were PORTED into Lane-1 discovery first — same covered/RS≥THEME_RS_MIN
  filters the shadow applied, discovery-pool only.
- **coverage_probe job RETIRED** (decision 2: 0 confirmed cohorts lifetime):
  `_coverage_probe_job` skips (audited `coverage_probe_retired`). Its P3
  market-adjusted co-movement primitive survives as the gate's EVIDENCE
  ANNOTATION (`theme_birth_gate._p3_annotation` — never a blocking criterion;
  that threshold is underived).
- **Counter-only observability (design §7)**: one `theme_birth_gate` audit row
  per gated run/lane — `[lane/mode] N birth / N join / N awaiting-2nd-sighting /
  N held-floor` (emitted in observe AND on). No thresholds in the health line;
  those derive after the funnel settles.

**Graduation path (honest, shadow-first)**: deploy in `observe` → ~2 trading
weeks alongside the real engine → `theme_birth_gate_observe_calibration`
fires on run count → operator judges forward FN/join/two-sighting evidence
against the 254-replay numbers and signs the cell + FN list (CHANGE_PROCESS
r3 — findings stated, operator rules) → fresh ADR-0030 judge-robustness eval
(the preflight gate fires on grade-surface drift by design — never suppress)
→ `set_theme_birth_gate_mode('on')`.

## ⚠ Live toggle state — `lane2_grouping_v2` is ON in PAPER and was undocumented until 2026-08-29

`lane2_grouping_v2` was operator-signed and flipped on **2026-08-09** (commit `9b4c5d7`, recorded in `docs/roadmap/ep_profitability_program.md`); the `mi_safeguard_state` row carries **`last_transition_at` NULL** (so the
flip date is unrecoverable from the row). The flag selects lane-2's grouping mode in
`theme_engine.discover_narrative_themes` (#167 incremental narrative registry, operator-ruled
2026-07-27; `db.get_lane2_grouping_v2_enabled`, fail-closed OFF). **It is GRADE-AFFECTING when
ON** — the lane feeds the judge's `active_narratives`.

**Why this note exists.** The flip WAS signed and recorded in the profitability program — so nothing about it was unauthorized. What was missing is that no setup or architecture document mentioned the flag at all; the only
prose about it was in an analysis document that describes it as dark. So every doc read as if v1
were running while v2 has been acting in paper. Found 2026-08-29 the first time
`scripts/live_rules.py` was pointed at `docs/analysis/**` — the operator: *"how many times we do
we need to fix this, 100x more times???"*, which is what prompted extending the scan beyond
`docs/setups/`.

⚠ **This records the state, it does not change it.** Whether v2 should be on in paper, and
whether it should reach live, is the operator's call. What was wrong was that nobody could
have known it was running.

## Correlation cluster engine (Lane-1 statistical pre-pass) — parameters and what discovery is shown

`agents/market_intelligence/correlation_engine.py`, run by the nightly job (scheduler step 4.5)
before the theme engine; its output goes to BOTH `run_theme_engine` (17:07 ET, precision
disposition) and `run_theme_discovery_shadow` (~17:15 ET, recall disposition) and is persisted
to `mi_correlation_clusters`. Nothing under `broker/` reads it. Documented here 2026-09-09 (#486)
because nothing recorded these parameters before.

- **Universe** (`db.get_closes_for_correlation`): `mi_daily_closes`, close ≥ $5, security type
  CS/ADRC (`mi_security_types` — this is what keeps single-stock leveraged ETFs out; they sit at
  raw corr 1.00 to their underlying), average daily dollar volume ≥ $20M, full coverage over the
  window. 35 calendar days → ≥ 21 closes → 20 daily returns.
- **Source-level artifact removal (#486, 2026-09-09), BEFORE beta adjustment, on raw returns:**
  1. **Share classes of one issuer → one representative.** Candidate by ticker shape (same pre-dot
     root `BRK.A/BRK.B`; one ticker = the other + one trailing letter `GOOG/GOOGL`, `UA/UAA`; both
     ≥ 5 chars sharing the first four `BELFA/BELFB`, `GOOGM/GOOGN`) AND confirmed by raw-return
     correlation ≥ `_SHARE_CLASS_MIN_RAW_CORR = 0.90`. Survivor = shortest ticker, then
     alphabetical; siblings leave the matrix. **Why both tests:** on real closes the GOOG family's
     raw corr fell to 0.961 in one of 24 windows while DISTINCT issuers reached 0.99 (NSA/PSA, two
     self-storage REITs, 14 windows; RIG/VAL 24 windows) — a pure threshold would collapse real
     groups; a pure root match would merge ALM/ALMS (different companies, corr ≈ 0.3).
  2. **Cash-like series dropped.** A name whose daily-return std with its single largest |return|
     day removed is < `_MIN_EX_SPIKE_DAILY_STD = 0.3%` is a takeover target trading at its deal
     price (BWMN/HZO/VREX: +46-56% on 08-10, then 0.19-0.26%/day). Its beta residual is ∝ the
     market's return, so such names correlate with each other spuriously (five clustered at 0.92
     on 09-08). Measured: the universe's 0.5th percentile of the statistic was 0.20-0.43% across
     three windows; real cluster members sit at 1.3-4.2%/day.
- **Correlation**: beta-adjust each name against SPY (ddof=1 throughout), Pearson on residuals.
- **Clusters**: BFS connected components at pairwise residual corr ≥ 0.85; keep components of
  ≥ 4 members with mean pairwise corr ≥ 0.80 (the chaining filter). Hash = sha256 of the sorted
  members (first 8 hex).
- **Dedup vs themes**: a cluster with ≥ 50% of its members inside ONE non-Fading active theme is
  dropped before the write; a cluster spread across several themes passes (deliberate — a
  cross-theme cluster can be a sub-theme or a merge signal). Consequence, stated: the 33-name
  precious-metals block passed 25 nights while 31 of 33 members sat in five themes.
- **Enrichment**: `avg_rs` and, in memory only, `member_rs` (per-member RS from
  `get_rs_for_tickers`; not persisted — `get_correlation_clusters` readers fall back to the pool
  lookup).
- **What discovery is shown** (`_render_cluster_block`, #486): only clusters with ≥ 1 member not in
  any active theme; ordered strongest-first by avg RS; each member as `TICKER (RS, sector —
  description) [in: <theme>]` for the top `_CLUSTER_DESCRIBED_CAP = 12` members by RS, the rest on
  a `+K more` tail (the header says `N of M already in a theme`). **A Fading parent is named as
  such** — `[in: X (Fading)]`, header `(K of those in a Fading one)` — because the one split that
  did work in the history (tankers, cluster 09-01 → named 09-02) came out of a Fading 41-name
  energy blob, and a bare "already in a theme" on a dying parent would be a stronger skip signal
  than the bare ticker the model used to see. `_partition_discovery_pools`
  counts the described lines toward `_DISCOVERY_LLM_BATCH_STOCKS`. Members outside every pool get
  their description via `_ensure_cluster_member_descriptions` at both call sites (guarded — a
  fetch failure degrades to bare tickers, the pre-09-09 rendering). The three disposition sentences
  (propose on a clear thesis / do NOT force when unclear / real name, never 'Cluster A') are
  verbatim from before and are the criterion.
- **What the recorder writes** (`theme_discovery_shown_declined`, one row per discovery run):
  pools shown/declined, themes proposed, and every cluster as **taken / partial /
  already_named / declined** — `already_named` (2026-09-09) = no member claimed AND ≥ 50% of
  members already in an active theme (Fading included — the set the prompt itself uses), with
  `covered_share` + `covered_by`; plus `scratchpads` = the model's own one-line-per-cluster
  reasoning per batch, so "why did it decline?" is readable from the row.

## What is NOT a theme-engine coverage gap — deal-pinned names (2026-09-17, operator-signed)

The evening brief's 5-session persistent-unanchored line states a diagnosis:
*"theme-engine coverage gap — no theme claimed these names all week"*. **That claim is false for a
stock pinned by an announced acquisition, which is un-themeable by construction — no amount of
theme-engine work will ever claim it.**

Found by the operator on the line itself (`entered: ACVA`): *"but stock is being bought out."*
Our own bars already said so — ACVA gapped **+44.2% on 114.9M shares** on 2026-09-11 (vs a ~3M
norm) and every session since traded a **0.19–0.48%** range at 10.41–10.48. A cash deal price.

**Why it reaches the theme engine at all:** RS is a backward-looking 1M/3M/6M percentile, so one
deal gap moved ACVA **rank 1084 → 7**, still 17 six sessions later on flat bars. Eight such names
sat in the RS ≥ 90 population that day.

🔴 **And a deal had already promoted a theme.** `Management & Business Advisory Consulting Firms` is
**two names, `{HURN, CBZ}`**, and CBZ is deal-pinned. Its `rs_avg` ran **80.3 → 92.9** over
09-10 → 09-16 and it graduated **Nascent → Mainstream on 09-15** — that climb is CBZ's +17.6%
announcement on 24× volume averaged into a two-name theme. **`in_active_theme` counts only
Accelerating or Mainstream** (`ep_detector.py:1568`), so a name in that theme would collect the EP
theme boost on a promotion earned by an acquisition.

**THE RULE — reused, not invented.** `db.get_deal_pinned_tickers` lifts the threshold already signed
in `get_eod_9m_sugar_babies` (*"intraday range >= 2% of close (rejects merger-arb pins like DBRG)"*,
retired 9M path) to a shared helper. Two legs, because low range alone is just a sleepy stock:

| leg | test |
|---|---|
| the pin | last 4 sessions ALL inside 2% of close |
| the announcement | within 180 days, a day up ≥15% on ≥10× its trailing 21-day volume |

Calibrated on prod 2026-09-17: the pin leg alone matches **5,560** tickers (useless alone); both legs
match **54**, which reads like a live M&A book. Of the 8 hand-screened RS ≥ 90 names it catches 7 —
**ITGR is missed** — ⚠ **corrected 2026-09-17, same evening**: not because its announcement falls outside the
lookback (it does not — ITGR announced **2026-07-31**, 48 days back), but because no single day
clears **both** bars. Its announcement day is +20.2% on **6.0×** trailing volume against the 10×
required. So the knob ITGR misses on is `rvol_bar`, not `lookback_days`. That miss **fails open**
(the name stays in the population), which is the safe direction for a filter that removes things.

**APPLIED AT THE SOURCE — `db.get_rs_leaders`**, alongside the classifications already living
there: `SKIP_TICKERS_LIST`, the `mi_tracked_stocks.quote_type` non-equity clause, and
`is_sector_filtered`. A deal pin is the same KIND of fact as "this is an ETF" — a per-ticker
classification every downstream surface inherits without knowing what a deal is. The screen is
scoped to the rows already fetched (~`limit*2`), not the universe. `include_deal_pinned=True` opts
back in, so classification lives in one place and POLICY stays the caller's.

⚠ **A FIRST CUT PATCHED `brief_composer.compute_unanchored` AND WAS REVERTED THE SAME DAY**
(operator: *"Is there a better fix upstream so it's caught at the source"*). Two things were wrong
with it: it would have been the **third** M&A mechanism here — after the retired 9M range rule and
`parabolic_detector._news_check_for_exclusion` — and **the theme engine calls the same
`get_rs_leaders`** (`theme_engine.py:1296`), so the brief would have been clean while discovery and
assignment kept ingesting deal-pinned names.

⚠ **AND "FIXED BY INHERITANCE" WAS ITSELF TOO NARROW — corrected the same evening, by review.**
`get_rs_leaders` is **one of SIX** RS pools — five in the theme engine, and a sixth that never
touches it. The live gather (`theme_engine.py:7886`) takes
**leaders + `get_rs_velocity` + `get_rs_turners`**; a second live gather (`:7919`, behind
`birth_gate_on`) adds **`get_rs_accelerators` + `get_rs_recovery_slope`**, and
`run_theme_discovery_shadow` (`:1296`) takes all five unconditionally. Only the leaders were
filtered. This was not theoretical. **Observed on prod 2026-09-17 under the current UNFILTERED code**
(nothing was deployed yet): **BWMN is in prod's velocity top-30 and at leaders rank 193**, and
ACVA and MKTX are in the uncapped velocity pool one rank move from entering it. So the
leaders-only fix **would have dropped BWMN from the leaders and left it in velocity**. ⚠ Written
as the inference it is: an earlier draft of this section said BWMN was "gone from the leaders
while live in velocity" — a state that existed only in the local tree, never on prod. Same
shape as the #610 retraction earlier the same day.

⚠ **The two selectors found by the guard rather than by inspection are the most deal-prone of
all five**, which is why "no hit measured today" was never the right test:

- **`get_rs_accelerators`** — rank improvement **≥800 places** *or* an RS jump **≥25** inside two
  sessions. That is a definition of an acquisition gap. ACVA went rank **1084 → 7** and **RS
  54 → 99** on its announcement day, clearing *both* arms of the OR by a wide margin.
- **`get_rs_recovery_slope`** — `rs_1m ≥ 90 ∧ rs_6m ≤ 30`. One gap lifts `rs_1m` to the top decile
  while `rs_6m` still measures the pre-deal months — the shape is the deal.

Both are reached in the live path only when the birth gate is `on`; prod reads **`dedup_only`** as
of 2026-09-17, so they are **dark in live today** and reached unconditionally only by the shadow
pass. Filtered anyway — a dark selector is precisely the one nobody re-checks the day it is
switched on.

**Velocity is in fact the WORST leg to leave open.** An announcement gap is a one-week RS jump, so a
pinned name scores *maximum* front-weighted velocity for the four weeks the gap sits inside the
window — ACVA went **RS 54 → 99 in a single session** on its deal. Turners are a weaker fit (they
require RS ≤ 30 four weeks ago) and **none of the eight pinned names were turners**; that leg is a
completeness guard, stated plainly so it is not later read as a measured hit.

**All three inputs now apply the same filter, with the same `include_deal_pinned=True` escape:**

| stage | input | live? | effect |
|---|---|---|---|
| discovery | top-40 **leaders** | live | pinned names no longer seed a theme |
| discovery | **`get_rs_velocity`** (top-30, `min_rs` `THEME_RS_MIN` 50) | live | ← **the leg that was leaking — BWMN was in it on prod** |
| discovery | **`get_rs_turners`** (top-30) | live | completeness — no measured hit; a pinned name is a weak turner by construction (needs RS ≤ 30 four weeks ago) |
| discovery | **`get_rs_accelerators`** (ADR 0007 a) | gate `on` only — **dark today** | the most deal-shaped selector of the five; ACVA clears both arms |
| discovery | **`get_rs_recovery_slope`** (ADR 0007 a2) | gate `on` only — **dark today** | `rs_1m≥90 ∧ rs_6m≤30` is the post-gap shape |
| **evening brief** | **`get_rs_recovery`** — RECOVERY section, top-10 | **live, and he reads it** | `rs_1m≥70 ∧ composite≤45` ranked by the divergence **is** the post-gap signature; outside the theme engine entirely |
| assignment | RS ≥ `ASSIGN_POOL_RS_FLOOR` 70 within top-`ASSIGN_POOL_CEILING` — fed by `get_rs_leaders` | live | pinned names no longer join |
| coverage / staging | `THEME_COVERAGE_MIN` 3 members showing strong RS | live | a theme carried by a deal loses its member and re-stages by existing rules |

🔒 **GATED — `tests/test_deal_pinned_not_a_coverage_gap.py` derives the pool list from `db`'s own
function signatures and asserts every one carries `include_deal_pinned=False`.** POOL vs LOOKUP is
itself derived, never hand-listed: a pool ranks a population and takes `limit`; a lookup answers
about names the caller already holds and takes `tickers`/`conn`. That split sorted nine `get_rs_*`
functions into **6 pools and 3 lookups** with no overlap.

⚠ **THE GATE WAS REPLACED THE SAME EVENING, AND THE REASON MATTERS MORE THAN THE GATE.** Its first
version AST-walked `theme_engine.py`'s `asyncio.gather` calls — and it earned its keep immediately,
going **red on its first run** and surfacing `get_rs_accelerators` and `get_rs_recovery_slope`. But
its own population was wrong **in the same way the fix had been**: it could only see pools passed to
a `gather`, in one file. A repo-wide sweep then found `get_rs_velocity`/`get_rs_turners` called
**bare** in `theme_synthesis.py`, and `get_rs_recovery` feeding the **evening brief** from
`briefing.py` — outside any gather, outside the theme engine. So the derivation moved down a level,
from **call sites to definitions**: every RS pool in `db` carries the flag, wherever it is called
from and whether it is called at all. Strictly stronger, catches a new pool at definition rather
than at wiring, and reads no source text — so the #653 pin baseline went back **down** to 404
instead of up.

📌 **The lesson, the day's recurring one, and it repeated INSIDE its own fix:** "the theme engine
inherits the fix" was an inheritance claim tested against **one** call site. Corrected to five, it
was still wrong — six, and the sixth was the one that reaches the operator directly. Each time the
arithmetic was right and the population was wrong. **A guard is only as good as the population IT
derives**, which is why this one now derives from definitions, the narrowest place the answer can
hide.

✅ **It self-heals — no migration.** Membership is re-derived nightly, not carried: across 639
consecutive-day theme pairs since 09-08, **145 had a ticker LEAVE**. So the two affected themes
(`Management & Business Advisory Consulting Firms` {HURN, CBZ} → 1 member; `Emerging Medical Device
Innovators Breakout` → 2) fall under `THEME_COVERAGE_MIN` on the next run and fade by the rules
already in this file.

⚠ **The exclusion is silent, deliberately and by precedent** — ETFs, non-equities and small-cap
healthcare are already dropped here without announcement. The classification is documented in this
section and in the function's docstring, which is where a reader looks for "why is X not a leader".

### 🔒 The six RS pools read ONE universe (#673, 2026-09-20)

**All six RS pools read ONE universe: known non-equities are excluded by every one of them.**
"Known non-equity" is the two classifications the leaders board has carried since 2026-03-23 —
the `mi_tracked_stocks.quote_type` clause (`NOT EXISTS … quote_type != 'EQUITY'`) and the
hand-kept `SKIP_TICKERS_LIST` (leveraged / inverse / index / sector / commodity ETFs and ETNs).
**Gated:** `tests/test_deal_pinned_not_a_coverage_gap.py` §#673 derives the pool list from `db`'s
signatures (the same POOL-vs-LOOKUP rule as the deal-pin gate), runs each pool against a recording
connection, and classifies the statement it actually sends to `mi_stock_scores` — behaviour, not
source text. A pool that must read a wider universe carries a `UNIVERSE-EXCEPTION: <reason>`
docstring marker; the gate fails on a **silent** divergence and on a **stale** marker alike, so the
readout is always `N/0` or `N/M-with-reasons`, never `3/3-silent`. **Readout 2026-09-20: 6/0.**

**The 3/3 split was ACCIDENTAL, not a design** — how we know, from git rather than argument:

| when | what | who got it |
|---|---|---|
| 2026-03-16 · 03-18 | `get_rs_velocity`, `get_rs_turners` born | no non-equity clause existed yet |
| **2026-03-23 18:03 PT** | `a744d7f6` — *"Filter non-equity tickers from RS leaders via quote_type subquery. Also add SNXX to SKIP_TICKERS as immediate fix."* | **leaders ONLY** — an evening hotfix on the one board that had just shown an ETN; velocity and turners existed and were not touched, and no commit message or doc gives them a wider universe |
| **2026-03-24 07:50 PT** | `bbbfbccc` — the RS engine scores only common stock (`mi_security_types` CS / ADRC) | the **write** side. The read-side clause went dormant the next morning, which is why nobody propagated it: the last non-equity score row is dated 2026-03-23 |
| 2026-05-31 | `get_rs_accelerators`, `get_rs_recovery_slope` (ADR 0007) | cloned from the leaders' liquid branch — carry the clause by copy, not by decision |
| 2026-07-20 | `get_rs_recovery` (#492) | written fresh, without it |
| 2026-09-17 | deal pin on all six | the docstrings and this section assert ONE universe (*"a per-ticker classification every downstream surface inherits"*) — the recorded INTENT, which the split contradicted |

⚠ **"Inherits for free" (09-17, above) was true only of the pools that happened to carry the
clause.** Nothing is inherited: each pool's SQL is its own, and only the gate makes the six agree.
That is the #673 correction to this section's own wording.

**Why keep the read-side clause when the write side already filters?** The write filter FAILS OPEN
— `rs_engine.run_rs_engine` reads `if cs_tickers and ticker not in cs_tickers`, so an empty
`mi_security_types` scores everything — and 1,848 of today's ~2,400 scored rows are UNTRACKED (no
`quote_type` row), so on that failure only `SKIP_TICKERS_LIST` catches SPY / TQQQ. Two
classifications, both needed; the leaders board has carried both since the day they were born.

**This is not "subtle RS wants a wider universe".** `get_rs_recovery`'s docstring argues for a wider
RS *floor* (composite ≤ 45 catches the V-turn that the ≥ 40 velocity floor hides) — that is about RS
thresholds, not asset class. No file in `docs/setups` or `docs/architecture` gives velocity,
turners or recovery the ETFs.

**Two escapes, both written:** `get_rs_leaders(min_adv=0)` is the documented raw-universe branch
(its docstring; used only by the scheduler's sector-enrichment pass) and applies NO classification;
and the `UNIVERSE-EXCEPTION:` marker above.

**Dormant today, by the numbers (prod, 2026-09-19):** 70 ETFs hold 853 `mi_stock_scores` rows, the
last dated 2026-03-23; the current scored set is 533 EQUITY + 1,848 untracked + **0** non-equity.
So this change moves no name off any board today; it is the guard for the day the write filter
fails open.

⚖ **Two FINDINGS, deliberately NOT changed** — read-path population only; either would change what
RISING / ROTATION WATCH / RECOVERY show *today*, and that is the operator's call:
1. **Liquidity and small-cap-healthcare still split 3/3 — but liquidity's OWN mechanism was
   defective, fixed 2026-09-20 (#673(b), see below).** `min_price` $10 and `is_sector_filtered`
   (Healthcare < $50) remain leaders/accelerators/recovery-slope only, POLICY and unsized here.
2. **`get_ma_pullbacks`** (the brief's PULLBACKS section) carries skip / ADV / price / sector but NOT
   the `quote_type` clause — it predates the 03-23 hotfix too — and sits outside the derived pool
   list (optional `tickers`, no `limit`), so the gate does not see it.

### 🔒 The leaders liquidity floor was a SHARE count, not a DOLLAR floor (#673(b), 2026-09-20)

**`get_rs_leaders`, `get_rs_accelerators` and `get_rs_recovery_slope` gated `min_adv` on
`mi_stock_scores.adv_20`, which `db.py:4356` documents as raw SHARES — a ~100x stricter floor in
dollar terms for a $500 stock than a $5 one.** Measured on prod, 2026-09-20: **STRL missed the
500,000-share floor by 2,222 shares while trading $258,187,493/day** (`adv_20` 497,778 x `close`
$518.68) — a >=20R tradeable winner on the must-not-miss fixture
(`tests/fixtures/must_not_miss_eps.py`). Of **488 of 2,354 scored names the share floor blocked,
ZERO traded under $10M/day** — the floor was filtering on PRICE, not liquidity.

**Why NOT spread the bar to velocity/turners/recovery instead (the plan reversed the same day):**
propagating the (broken) share floor there would have dropped STRL from RECOVERY as "illiquid" —
the defect was in the mechanism, not in whether velocity/turners/recovery need a floor at all. They
stay unfiltered, per the operator's standing FINDING above.

**THE FIX:** `(adv_20 * close) >= min_adv` in all three, matching the shape `ep_detector.py:2155`
already uses for EP admission (`adv_dollar = adv_20 * prev_close`) and the existing
`get_top_dollar_volume_universe` helper (`db.py:11045`, `(adv_20 * close) >= $2`). Default raised
`500_000` (shares) -> `10_000_000.0` (dollars/day) — the same #673 measurement found the scored
universe's OWN floor is already $10.0M/day (p05 $12.5M, 2,354 names), so **this excludes ZERO
names today.** It is a guard against a future universe change admitting sub-$10M names, not a live
filter: names enter (the 488 the share floor wrongly blocked), none leave.

**Gated:** `tests/test_deal_pinned_not_a_coverage_gap.py` §#673(b) — behavioural, against a
recording connection (never `inspect.getsource` for the SQL shape): the statement each of the
three pools actually sends must compare `(adv_20 * close)`, never bare `adv_20`; the bound
parameter must be the pool's own live default, not a hardcoded copy; `get_rs_velocity` /
`get_rs_turners` / `get_rs_recovery` must carry no `min_adv` parameter at all. Four mutations run
RED: the SQL reverted to a bare share compare, the default reverted to 500,000, a `min_adv`
parameter added to `get_rs_velocity`, and the default raised past STRL's own dollar volume.

⚖ Read-path board filter only — no entry, exit, sizing or safeguard changed. `min_price` and
`is_sector_filtered` are untouched, per the task that shipped this (explicitly out of scope,
not measured here).


## How a NEWS-PROVIDER failure scores a theme (#679, 2026-09-21 — the guard existed and could not fire)

**The rule, and it is not new: a Perplexity failure must NEVER be scored as a finding about the
theme.** `_news_check` (`theme_engine.py`) returns `(news_score, description, api_err)`, and BOTH
its callers — **derived, not listed: `_rescore_existing_theme` (3825) and `_score_new_theme`
(6824), the only two `_news_check(` call sites in the module** — substitute a **neutral
`news_score = 15`** (half credit) when `api_err` is true, and `_rescore_existing_theme` also KEEPS
the theme's existing description rather than blanking it. The code comment has said so since the
behaviour was written: *"Perplexity is down/rate-limited — don't penalize the theme with score=0."*

🔴 **That guard had never once executed for a provider failure.** `collector.search_news_perplexity`
catches every exception, alerts, and returns `""` — its own comment reads *"Contract is UNCHANGED:
this only alerts, then we still return ''"*. So the outage reached `_news_check` as an empty answer,
took `if not answer: return 0, "", False`, and was recorded as the factual verdict **"no catalysts
found"**. The `except` arm that sets `api_err=True` was unreachable from below.

**What that cost, measured in prod rather than argued.** On **2026-09-04** four themes were capped
**Mainstream → Nascent** between **17 and 27 milliseconds** after their own `api_failure_perplexity`
audit row — Latin American Silver (17:01:28.127 ← .100), IT Consulting (17:01:30.590 ← .573), Life
Sciences (17:02:05.410 ← .388), Office REIT (17:02:42.955 ← .938), all `reason=empty_description`.
`ep_theme_belonging.THEME_BONUS_STAGES = ("Accelerating", "Mainstream")`, so **every member ticker
of those four themes lost the EP theme-belonging bonus because a news API timed out.** Two of the
four were HTTP 400s and two were timeouts — any provider failure does this, not just a 429.

**The fix:** `search_news_perplexity(..., raise_on_failure=True)` — an opt-in the theme engine
passes and the other ~12 callers do not, so their fail-open contract is byte-identical. The failure
now reaches the guard the engine already had.

⚠ **WHAT THIS DOES NOT MEAN, and the distinction matters for any future analysis of history.** A
zero news score is **NOT** a marker of a provider outage. `_is_garbage(answer)` returns the
byte-identical `(0, "", False)` from a **successful** call whose answer said there is no news, and
**2026-07-21 carries a zero-news theme row on a day with no provider failure of any kind**. Outage
and genuine-no-news were indistinguishable in the stored data. This change removes that ambiguity
**going forward only** — no historical theme score, stage or description is restated by it.

⚖ **Classified as a BUG FIX, not a criteria change**: it restores behaviour the code already
documents and intends, under the operator's 2026-08-27 ruling — *"make sure any issue with
perplexity doesn't affect live trades, just render as no-op or unavailable input."* A timeout
demoting a theme and stripping its tickers' EP bonus is the opposite of a no-op.

## Change log

### 2027-01-01 — where the theme messages arrive (messaging only; no theme, grade or membership change)

- The nightly state-change message and a flagged #506 hierarchy check go inside the 18:00 ET brief, or on
  their own when no brief will carry them. The hierarchy check's own failure still pages.
- The synthesis message names only groups whose members he has not been sent. `theme_synthesis_run` and the
  shadow candidates are written every night as before.
- Mechanics: `docs/architecture/market_agent_reference.md`, "One close message, one evening message".

### 2026-12-28 — a theme is no longer renamed back to a name it just absorbed; the two churn counters count tickers, not themes or weekends (BUG FIX, no toggle)

- **The fault** (the engine's own prod rows, read 2026-12-28): one airline theme (AAL, ALK, DAL,
  UAL, the same four every night) swapped names for two weeks, 12-14 to 12-24, with
  `theme_renamed_for_continuity` rows on 12-17, 12-21 and 12-23. Night A: two live names, Pass 1
  keeps L and tombstones Y (`Retired`, `tickers=[]`, `parent_theme`=L). Night B: only L is live,
  and `_canonicalize_theme_names` renames L back to Y, because it reads each donor's EARLIEST row
  in its 14 days and never sees last night's tombstone. L gets no tombstone of its own, so on
  night C both names load again.
- **Fix 1 — `_canonicalize_theme_names`**: a donor name is dropped when its LATEST row (same
  14 days) is `Retired` with `parent_theme` = the name the theme holds now. A row written earlier
  tonight counts, so a second run the same evening (`/theme/run`, `/data/refresh`) does not undo
  the first. Dropped before the earliest-wins pick, next to the operator-rename filter. A second query
  (`_latest_absorbed_into`), sent only when a theme has a same-ticker donor under another name;
  if it fails, a warning is logged and the function behaves as before.
  - **Unchanged**: a donor retired with another parent or none, or live again since, still
    converges (#59); so does one whose latest row is a live sub-theme of the held name. When the
    earliest donor's name is on tonight's board with other tickers, or is mass-evicted (every #214
    rename leaves this same tombstone), those two checks still decide and the held name stays, as
    before. The gap event is as it was.
- **Fix 2 — `db.get_weekly_theme_churn` (weekly review, measurement only)**: a comparison with a
  `Retired` snapshot on either side is skipped; it is the theme leaving or returning.
  `total_high_churn_pairs` is now the full count; the listed rows still stop at 20.
- **Fix 3 — `_detect_theme_constituent_churn` (nightly audit row, measurement only)**: a re-entry
  needs a theme night in between without the ticker. It used to be any calendar gap over one day,
  so every weekend counted and a Monday flagged nearly every pair (662 on Mon 12-21 against 9–17
  on other nights). A theme night is a Mon–Fri `theme_date` with a `source='live'` row: `/promotetheme`
  writes `shadow_promoted` rows on days the engine did not run, holidays included, and `/teach`
  writes `live` ones on weekends.
- **Evidence**: the airline theme replayed from its real rows (12-04 to 12-24). The old code swaps
  names about every other night. The new code never renames it if 12-28 runs on the new code. If
  12-28 runs on the old code (which puts `Major US Passenger Airlines` back) it settles on 12-29
  when Pass 1 keeps the `Laggard Cohort` name, as it did on 12-18, 12-22 and 12-24; if Pass 1
  keeps `Major US Passenger Airlines` instead, there is ONE more rename, on 12-30, and it settles
  on 12-31. 60,000 random boards, old function against new: no difference on any board without a
  tombstone pointing at a held name, and no theme the old code left alone is now renamed. Fixes 2
  and 3 and the
  new read were run on a real Postgres 16. One made-up board ending Mon 12-21 (80 steady pairs, 26
  real flips, the airline shape): weekly count 20 → 26 and the airlines gone from the list;
  nightly pairs 111 → 30. **Fix 1 is a single-case fix** (the airline theme); not yet seen on a
  prod night.
- **Limits**:
  - The rule looks one step back. If L is itself renamed or absorbed into M, a donor whose
    tombstone still says L can be re-adopted by M. That is the one extra airline rename above, and
    it is one rename only while Pass 1 keeps picking the same name. Pass 1 picks by score: with
    random news scores every night after an old-code 12-28, 210 of 500 airline replays renamed at
    least once in 40 nights and 2 were still doing it after night 20 (the old code: all 500).
  - The promote paths (`/promotetheme`, the nightly shadow promote) can still bring an absorbed
    name back: a cohort with the same tickers under a NEW name takes the earliest donor, and that
    donor's tombstone names the live theme, not the candidate. Unchanged by this fix; the next
    engine run absorbs it again.
  - The nightly counter still counts a night the whole theme was retired as an absence, so a
    theme that keeps dying and returning shows there (the 4 airline names in the 30 above).
  - `/teach` on a weekday market holiday still makes that day a theme night (its rows are `live`).
  - Both counts break with their own history: the weekly number was stuck at 20 and may read
    higher from now on with no change in the themes; the nightly one drops, most on Mondays.
- **No strategy, sizing, stop, entry or grading rule changed.**
- **Tests**: `tests/test_theme_rename_on_mass_flag.py` §4b; `tests/test_theme_history_sql.py`
  (needs `THEME_HISTORY_TEST_PG_DSN` for the SQL, skipped without it, so CI does not run it).
- **Reversion-flag**: NEW. Revert = drop `_latest_absorbed_into` and its filter.

### 2026-12-13 — birth gate: a FADING theme folds a new cohort only when it holds half of the NEW cohort (operator "no", 12-13)

- **His ruling** (`docs/methodology/operator_shared_notes.md`, 2026-12-13): asked whether a fading
  theme may swallow a much larger new cohort — *"no"*. Fold only when most of the new cohort
  (≥ 50% of its members) already sits in the old theme.
- **Before**: `theme_birth_gate.find_join_target` joined on intersection-over-SMALLER ≥ 0.5
  against any non-Retired theme. A 5-name Fading theme therefore absorbed any cohort carrying 3 of
  its names, however large the cohort.
- **After**: when the target's stage is `Fading`, a `join` ALSO needs
  intersection / |new cohort| ≥ `BIRTH_GATE_FADING_COHORT_SHARE` (0.5 — his number, not a derived
  one). A Fading target that fails it is skipped: the cohort is still checked against every other
  theme, then goes on to the remaining levers (ledger match, two-sighting, floor). Targets in any
  other stage keep the intersection-over-smaller rule **unchanged**; Retired rows were never
  targets. One function, so both call sites (Lane-1 Step 3a.5 and the promote path) get it.
- **The case** (replay, `docs/analysis/cross_industry_theme_early_2026-12-13.md`): the 12-name
  post-quantum cohort of 12-03 held 4 of the 5-name Fading *Quantum Computing Hardware Pure-Plays*
  — 0.80 of the smaller group, 0.33 of the cohort — and was folded. Under the new rule it is not a
  join (the live cybersecurity theme holds 5 of its 12, 0.42).
- **Evidence**: an operator ruling on one case; no N≥10 backtest was run and none is claimed.
  **Single-case.** Read against the ledger extract (10-15..12-12, $0): 136 cohorts whose latest
  verdict was `join`; 33 had a Fading target that night; in 1 the Fading theme held under half
  the cohort ("AI data-center power buildout", 0.28) and that cohort still joins a live theme —
  so **no past verdict in the window changes**. Limits: latest verdict per cohort only, and the
  ledger's tickers are the union across sightings.
- **Tests**: `tests/test_theme_birth_gate.py` — the 12-03 shape is not a join against a Fading
  target; the same shape against Nascent / Emerging / Accelerating / Mainstream still joins at
  0.80; the half-of-cohort boundary joins; a skipped Fading target leaves other themes in play.
- **Reversion-flag**: NEW. Revert = delete the Fading branch in `find_join_target`.

### 2026-12-13 — theme-only story fetch for gappers the EP trade filters reject (`theme_story_fetch.py`)

- **Why**: the scan researches a name's story only after it clears the trade-entry filters. On
  12-03 LSCC gapped 19%, was rejected on the 60-day cooldown and carried no story; PANW, ZS, ARQQ
  likewise — 8 of the 25 same-day gappers — so nothing could tie them to the post-quantum story.
- **What**: nightly step 5c.1, right after the narrative lane and ONLY on a night the lane wrote
  ≥ 1 narrative. For today's scan-log names whose max recorded gap is ≥ the EP gap floor, with a
  `cooldown` / `gap_floor` / `extension` reject, inside the scored universe, with no stored story
  and no alert: ask the scan's own question (same wording, same news search) and store the answer
  (≤ 600 chars) in `mi_theme_story_fetch`. Largest gap first, at most 20 a night
  (`STORY_FETCH_MAX_PER_NIGHT`, borrowed from `LANE2_ROSTER_MAX`; 0 switches it off). One 60-second
  budget for the whole step (`STORY_FETCH_TOTAL_TIMEOUT_S`) — it sits ahead of promotion and the
  evening themes message, so names still pending are dropped for the night, never waited for.
- **Touches no trading path**: SELECT-only on the scan log, alerts and scores ("already has a
  story" = the scan graded it today; the catalyst shadow table's one-reader wall is not crossed);
  writes its own table only (pinned by test); universe-floor and quality-filter rejects are never
  fetched, so the $5 floor is not reached below. No alert, score, grade or cooldown changes.
- **⚠ No reader yet.** The story-backed membership step failed its replay (entry below) and was
  not shipped, so these rows change nothing live; they accrue so that step can be tested on real
  stories. Heartbeat: `theme_story_fetch_ran` audit row on every narrative night.
- **2026-12-20 status**: ✅ the story FETCH itself is LIVE — merged 12-13 (`672e47b2`, 5% floor `151a1fad`, both in the prod checkout `da919e84`) and storing: 40 stories on the 12-14 narrative night (commit `c8cdfcf7`). Only the membership step the paragraph above calls "not shipped" is still NOT shipped: `comover_tickers` appears nowhere in the code at `da919e84`, and both 12-13 replays failed the pre-registered bar (entries below).
- **Spend**: one news search a name, ~$0.011; ≤ ~$0.22 a night at the cap. On the 14 narrative
  nights of 10-15..12-12 the capped count is at most 147 names ≈ $1.60 (about $0.80 a month); 12-03 alone
  is at most 8 names ≈ $0.09 (the replay pool counts every gapper without a story, not only
  the three reject stages, so both figures are upper bounds).
- **Tests**: `tests/test_theme_story_fetch.py`. **Reversion-flag**: NEW.
- **Amended same day (his CSCO read, commit 151a1fad)**: CSCO gapped 7.3% on 12-03 and was cut at
  the 9% EP floor. The theme floor is now 5% (`THEME_STORY_MIN_GAP_PCT`; the EP floor is
  unchanged); names under the EP floor rank after the trade rejects, highest RS first, so the
  60-second budget drops the weakest. Cap 40 a night (own value, no longer `LANE2_ROSTER_MAX`).
  Replay on the saved scan log (`scripts/probes/_pq_1213/data/`): 9-32 eligible names a night
  over 12-02..12-11 (upper bound — "already has a story" not applied), so the cap never binds;
  on 12-03 CSCO ranks 15 of 32, LSCC 2. Spend ~$0.10-0.35 a night, about $5 a month. The
  amounts in the bullets above describe the first version.

### 2026-12-13 — story-backed narrative membership (R1 only, tape arm dropped): second replay, NOT shipped

- After his ruling the tape arm (R2) was dropped (10 of its 14 checkable admissions read wrong)
  and the replay re-run with R1 only and the new Fading rule, against the SAME pre-registered bar.
- **Result: fails.** Post-quantum on 12-03 = NET, IONQ, FTNT, FFIV — no semiconductor name, and
  the 4 names are held as a join to the live (Nascent) cybersecurity theme at exactly 0.50, a rule
  the ruling leaves unchanged. 5 admissions in the window, 3 right. No cohort born.
- **What the replay cannot contain**: the stories the new fetch would have stored for LSCC, PANW,
  ZS, ARQQ. They do not exist for past dates and cannot be fetched as of 12-03. Whether R1 reaches
  LSCC once it has a story is therefore untested, not disproven.
- **Status**: membership change tested and not shipped, because it failed the bar above (no `comover_tickers`,
  no lane change; re-checked 2026-12-28 KST: no such name in `agents/` or `tests/`).

### 2026-12-13 — cross-industry narrative co-movers (post-quantum, 12-03): tested on a pre-registered rule, NOT shipped

**No behaviour change.** Recorded so the read is not redone (CHANGE_PROCESS rule 7). Full write-up,
pre-registration and replay: `docs/analysis/cross_industry_theme_early_2026-12-13.md`; probe
`scripts/probes/_cross_industry_comover_replay_1213.py` (read-only, $0).

- **The case.** 12-03 NSA post-quantum advisory: ~19 related names gapped; only NET, IONQ, FTNT
  alerted. The narrative lane reads alerts only, named "Post-quantum cryptography migration push"
  with NET + IONQ (under the 3-member floor), and nothing re-sighted it. Operator 12-13: this is
  the nascent cross-industry theme he wants spotted early.
- **The rule tested** (written and committed before the replay, `c18ec2dd`): a zero-model step
  after the lane's call that adds same-day scan-log gappers (gap ≥ the EP floor, scored universe)
  to a narrative — R1 when its stored story names a member company or a member's story names it
  and it co-moved (coverage_probe's two families), R2 when it passes the 09-13 tape membership
  test against the cohort — landing in a separate `comover_tickers` list so the judge's
  `active_narratives` feed stays byte-identical.
- **Result: NOT a pass on the pre-registered terms.** Members were reachable the night of 12-03
  (2 → 12: LSCC, RMBS; IONQ, RGTI, QBTS, QNT; NET, FTNT, FFIV, PANW, ZS, OKTA; LSCC at 0.57 on
  sessions before the event). Two failures, both narrower than "it does not work":
  (1) **the birth gate held the 12-name cohort** as a re-mint of the 5-name Fading quantum theme
  (4 of its 5 names, 0.80 against the smaller group; 0.33 of the cohort). The gate does NOT hold
  every cross-industry cohort — run on the 12-03 board, NET+IONQ+FTNT+FFIV+LSCC and the 6- and
  9-name balanced versions are born; it holds a small cyber-heavy cohort (half inside the 17-name
  cybersecurity theme: the lane's own NET+IONQ, and the R1-only 4 names) or one carrying 3+ of the
  5 quantum names. Filling by correlation pulled four quantum names. (2) **The pre-stated
  false-positive read failed**: 10 of the 14 checkable admissions read wrong against each name's
  own stored story — a strict read that also marks QNT (a name he gave) wrong. Post-hoc by
  industry, the tape on the event night passed 12 cyber / quantum / semi names and 1 unrelated
  (RSI) and failed six unrelated names; re-run the NEXT night, with the event day inside a
  34-session window, it also passed BIIB, SAIC, TAC — that re-run is loose. R1 alone is narrow
  (5 admissions, 3 right).
- **What it established about the engine**: the lane never looks past the alerts, yet the cohort
  was findable the same night with existing primitives; names a trade filter rejects (cooldown /
  extension) are never researched, so they carry no story to match (8 of 25 on 12-03, LSCC among
  them); and WHICH names fill a cohort decides whether the birth gate lets it through (prod:
  "AI-era cybersecurity demand surge", 4–7 members since 11-19, held as a join, never on the
  board — gate mode inferred from that ledger row).
- **Single case.** No second under-3-member cross-industry cohort exists in 10-15..12-12, and the
  tape arm was judgeable on 3 nights only.
- **Reversion-flag**: NEW (nothing changed). **Status**: tested and NOT shipped. A next rule
  (event-night tape only, a fill order that is not highest-correlation-first) must be
  pre-registered and tested on a NEW case — 12-03 has been seen. The birth-gate questions and the
  story fetch for filtered names are operator decisions, listed in the analysis.

### 2026-12-04 — weekly seeds F3: seeds spread across discovery calls also meet in ONE extra call (operator "Go with rec" 12-04; toggle `theme_weekly_seeds`, OFF = unchanged)

- **Problem** (prod dry run `scripts/probes/_pqc_seed_dry_run_1204/report_1204.md`, $0.38): production's sector-sorted
  ≤22-name partition split 4 of 10 proposed seed groups across calls — all four were seed-only groups whose sector labels
  differ (PQC quantum LAES/QNT/XNDU; AI power; battery storage ×2). A group split across calls can be proposed by neither half.
- **Fix** — `_seed_together_batches` (pure): the partition is untouched (seeds keep their sector place, so seed + same-sector
  peer groups — KYMR+LYCA+KRSA biotech, AVEX+RCAT+AADX drones — stay whole); when seeds land in >1 call, one EXTRA call
  holds all seeds (even halves when >22). A group proposed in two calls is folded by the member-overlap merge.
- **Rejected:** one seed atom in the partition — replay split 6 of 10 (pulled seeds off their peers).
- **Replay on the stored production split:** 0 of 10 split; 11 extra calls over 10 nights (~$0.04/night).

### 2026-12-03 — weekly seeds F1(b): a SEED-BORN theme's members on tonight's weekly top 50 count as strong from night 2 (operator ruling 2026-12-03 "Aligned, go"; same toggle `theme_weekly_seeds`, OFF = byte-identical)

**Trigger.** The replay (`scripts/probes/_pqc_1203/replay_p1.md` §3) showed a seed-born theme reads Nascent one night and
Fading from night 2, because the night-2 test counts only members scoring 50+ on the long-window score, and a weekly
mover coming off lows scores low (QNT 2-24) or is never scored (under $5). Two observations (12-03 quantum, 06-30
quantum); the rule adds no number — "tonight's weekly top 50" is the seed pool's own list.

**The rule (stated before the code; all in `_rescore_existing_theme`, applied ONLY when the toggle is ON and the theme is seed-born):**
1. **Seed-born marker** — `mi_themes.seed_born BOOLEAN NOT NULL DEFAULT FALSE` (migration: `ADD COLUMN IF NOT EXISTS`
   in `db.initialize_schema`, the repo's boot path). Set TRUE on a NEWBORN (a name not on the board before discovery)
   that holds any of tonight's admitted seeds, at the third 3-name guard (after merges, the cap and Arm B, before the
   #655 fold). Never set on a live theme that absorbs a seed. Carried: the rescore's two return dicts copy it, and
   `_save_themes` ORs it with the name's prior row (the same `prior_map` that follows #214 / operator renames) when
   that row is not a Retired tombstone and is at most `SEED_BORN_CARRY_DAYS` (7, the `get_active_themes` window) old —
   a later theme reusing the name starts unmarked; `ON CONFLICT` keeps TRUE (`mi_themes.seed_born OR
   EXCLUDED.seed_born`) so a same-night re-run cannot clear it.
2. **Weekly-strong** — a member of a seed-born theme that is in tonight's weekly top 50 (`db.get_rs_weekly_leaders(as_of,
   sessions_back=0)`, ANY theme status) counts toward the night-2+ coverage test (`THEME_COVERAGE_MIN` = 3), whether
   or not it has a score. Read ONCE per run before the rescore; the same list is reused for tonight's seed pool (no
   extra query). A failed read is audited (`theme_weekly_seeds_error`) and seed-born themes are staged as before for
   that night.
3. **Not RS-pruned while weekly-strong** (BUILDER DEFAULT, not in the ruling's text — his call to keep or drop) — such a member is also exempt from that night's RS prune (hard < 25, soft
   < 35 x 3, no-current-data). Without this the rule cannot hold its own case: QNT at 24 and not rising is
   hard-pruned before the coverage test, a 3-name theme drops to 2 and Fades anyway. Audited as a changelog
   `ticker_prune_held_weekly` row. Description re-validation (Mon/Wed/Fri) still applies.
4. **The score** — momentum = trimmed mean of the REAL scores of the strong members that have one (an unscored member is
   left out, not RS 0, the `_score_new_theme` rule); none scored → momentum 0 and `rs_avg` 0.0 — the value
   `_score_new_theme` writes on night 1 for the same theme (NULL stays the weak-Fading branch's mark, which
   `_count_consecutive_fading` and #655 rule B read). The elite-pair test (2 at 80+) reads real scores only, unchanged.
5. **A theme held only by weekly strength cannot pay** (BUILDER DEFAULT, not in the ruling's text — the replay's sketch
   let such a theme reach a paying stage on weekly strength; this build chose the side with no new money reach, his
   call to lift) — when the theme would fail the unchanged test (3+ scored members
   at 50+, or 2 at 80+) and passes only through rule 2, its stage is pinned at **Nascent**: neither Fading by score nor
   Accelerating / Mainstream (the only paying stages, `THEME_BONUS_STAGES`). So the SSoT property below still holds:
   a theme pays only through 3+ SCORED members at 50+ (or 2 at 80+). The breadth-decay override (two nights under 40%
   above the 20-day average) still forces Fading. Once the unchanged test passes, the normal stage machine runs.
   (Chosen because a weekly-held theme's score is news-driven — news alone moves 0 ↔ 30 and could otherwise confirm
   Accelerating on night 3 with no scored member at all.)
6. **Scope** — a theme without the marker, or any theme with the toggle OFF, gets exactly the pre-F1 call
   (`weekly_strong=None`). Night-2 routes into a live home that already existed are untouched (the #655 fold of a
   2-3-member theme, Pass-1 / Arm B merges, re-homing).

**Verify live (after his flip of `theme_weekly_seeds`).** Baseline: every `mi_themes.seed_born` FALSE. EXPECT: the first
seed-born birth writes `seed_born = TRUE`; on its night 2, with 3+ members still on the weekly top 50, its row is Nascent
(not Fading) and never Accelerating / Mainstream while fewer than 3 members score 50+; non-seed themes' stage mix is
unchanged. WOULD-FAIL-IF: a `seed_born` row reads Fading on night 2 while 3+ of its members are on that night's weekly top
50 and its breadth is >= 40%, or a `seed_born` row is at a paying stage with fewer than 3 members scoring 50+ (and not 2
at 80+). DONE-WHEN: two seed-born themes have been read through night 3, or 2 weeks ON with none born (then the seed
verify above decides).

Tests: `tests/test_weekly_seed_f1_staging.py` (seed-born survives night 2 with the realistic mix — one scored-low
non-rising member plus two unscored; non-seed theme unaffected; OFF byte-identical; the unscored-strong KeyError;
no-scored-strong score; the Nascent pin; marker carry through rescore, rename and re-run; no carry from a Retired
or stale row).

### 2026-12-03 — weekly-leader discovery SEEDS: unthemed one-week leaders (under $5 allowed) are extra discovery candidates behind a 2-session / 3-name guard (operator ruling 2026-12-03 "ok"; toggle `theme_weekly_seeds` SHIPS OFF — his flip)

**Trigger (single case, named as one).** Post-quantum cryptography was flagged on 12-02: our own dashboard
showed SEALSQ (LAES) as the #1 one-week mover and QNT was a weekly leader from 11-27, but the engine never reads
that list (LAES is under the $5 scoring floor; discovery reads the long-window score). Analysis:
`scripts/probes/_pqc_1203/` (`syn_report.md`, `ours_findings.md`, `replay_p1.md`). The rule below uses only
numbers that already existed (the export's top 50 / $1 / $5M, the ruling's 2 sessions / 3 names) — nothing is fitted to LAES.

**Ruling.** Build proposal 1: the unthemed weekly leaders feed discovery as extra seeds; stocks under $5 MAY be
discovery seeds and theme members behind the existing 2-day / 3-name guard. NOT changed: the $5 scoring floor
(`rs_engine.MIN_PRICE`), the sub-theme split (`theme_subtheme_arm`), `theme_ecosystems.yaml`, the correlation
engine's $5 / $20M universe.

**The rule** (all in `theme_engine.py`, pure parts unit-tested):
1. **Producer** — `db.get_rs_weekly_leaders(as_of, limit=50, include_deal_pinned=False, sessions_back=0)`: the
   export's `1w` leg (`scripts/export_rs_leaders_snapshot.sql`) read off Apollo's own closes: CS/ADRC, close >= $1.00,
   20-session MEDIAN dollar volume >= $5M on >= 15 of 20 sessions, deal-pinned names out (same two legs, same numbers),
   top 50 by 5-session return, ties by ticker. `tests/test_weekly_seed_pool.py` parses BOTH files so one cannot move alone;
   the SQL was also run on embedded Postgres against a 3,300-stock synthetic fixture and matched the export row for row
   for `sessions_back` 0 and 1 (incl. the deal pin and the liquidity floor). It carries a written `UNIVERSE-EXCEPTION`
   (it reads the dashboard's $1 / $5M universe, not the scored one) for the one-universe gate (#673).
2. **Admission** — `_weekly_seed_admissions(tonight, previous, covered, revalidated_out, globally_banned, already_pooled)`:
   a name in tonight's list AND the previous session's (two calls, `sessions_back` 0 and 1 — no stored state) that is not
   covered (any stage incl. Fading), not validation-removed tonight, not globally banned, not already in the uncovered /
   velocity / turner DISCOVERY pools. A weekly leader that also clears the assignment pool's RS floor (it has started to score) IS a seed until
   the assignment pass places it in an existing theme (then it is covered and is dropped from the seeds). **No strength-score argument by design** (QNT scored 2-24 the week it led; under $5 is never scored).
3. **Where seeds go** — DISCOVERY ONLY: a fifth pool `weekly_seeds` through `_discover_new_themes` →
   `_partition_discovery_pools` → `_discover_new_themes_single`, with its own prompt block that prints an unscored name as
   `strength: unscored` (never `RS 0`). Never `assignment_pool`, never `elite_covered`. Descriptions and sectors are filled
   first (an undescribed name is dropped by discovery); the pool is in `_comove_universe_for` (a name missing there is
   unjudgeable by the tape — the 09-28 bug); it is recorded in `pools_shown` of the `theme_discovery_shown_declined` row.
4. **3-name guard** — a proposed theme that holds ANY seed needs >= 3 members after the birth strips
   (`_drop_thin_seed_themes`, `WEEKLY_SEED_MIN_MEMBERS = 3`; discovery's own floor of 2 still governs seed-free themes).
   Applied three times: right after discovery (before scoring, so a dropped group costs no news call), again after the last newborn-only strip
   (`_validate_new_themes_at_birth` and `_strip_commodity_contradictions` can each cut a member), and a third time on tonight's NEWBORNS after the merges, the cap and Arm B and BEFORE the #655 fold (review fix 2026-12-03: the per-stock cap `_enforce_max_themes_per_stock` runs later and can strip a non-seed member,
   leaving a seed PAIR that `PRUNE_MIN_TICKERS` = 2 keeps; a theme on the board before discovery is never dropped by it). The prompt also states the rule.
   A seed is never carried into a LIVE theme by the birth gate's join-carry (it would put a possibly sub-$5 name into a theme that may already pay).
5. **Strength average** — `_score_new_theme` leaves an unscored seed OUT of the average (it is not RS 0). Byte-identical
   for every entry that has a score.
6. **Audit** — `theme_weekly_seeds_admitted` (one heartbeat per ON run: admitted / under $5 / unscored), `theme_weekly_seeds_dropped_thin`,
   `theme_weekly_seeds_error` (fail-open: a broken read costs the night its seeds, never the run; the name carries `error` for the nightly sweep).
7. **Toggle** — `mi_safeguard_state` `theme_weekly_seeds` / `paper`, `db.get_theme_weekly_seeds_enabled`, FAIL-CLOSED. OFF =
   no query, no pool, no prompt block, no audit key, no batch key: the run is the pre-seed engine.
   Cost ON: about one extra discovery batch a night, ~$0.15 (~$3 a month; estimate).

**What the replay found (read before flipping; `replay_p1.md`).**
- No seed-fed quantum theme forms before 12-02: the first session with three guarded quantum names is 12-02 (LAES, QNT, XNDU), the night the real theme was born. Coverage only, on this case.
- **Birth is not survival (night 2).** After night 1 a theme stays out of Fading only if 3+ members score 50+ (or 2 score 80+) on the long-window score (`_rescore_existing_theme`); unscored sub-$5 names never count and weekly leaders coming off lows score low at any price. A seed-born theme therefore reads Nascent one night, Fading from night 2, and retires about a week later (the real 12-02 quantum theme was Fading on 12-03; the June quantum theme was born 06-30 and retired 07-09). **Fixed by F1(b) the same day** (entry above: weekly-strong members count for a seed-born theme; a theme held only by them is pinned at Nascent).
- Noise is not measurable for free: a same-sector stand-in forms 16 groups of 3+ over 10 sessions, ~13 of them grab-bags. The real rate needs the paid dry run.

**THE LINE — every reader of theme membership, traced (table in `replay_p1.md` §4).**
- **Proven from code: a sub-$5 member can never get its own EP score, alert or entry.** `ep_detector.MIN_PREV_CLOSE = 5.0` is checked in `run_ep_scan`'s snapshot loop and `continue`s BEFORE the candidate list and the real-time universe are built; the small-cap paper lane draws only downstream of the same floor. Pinned by `tests/test_weekly_seed_pool.py` (floor behaviour + an AST order check).
- **Readers that CAN change something for a tradeable name act only through a theme at Accelerating or Mainstream** (`THEME_BONUS_STAGES`): the +10 listed bonus for its over-$5 members (e.g. QNT); the graded-shortlist order; the co-movement baskets (`ep_theme_belonging.prepare_basket_context` — `fetch_closes` has no price floor, so sub-$5 members' RETURNS would enter a paying basket; closed by F2(b), see the next bullet); the grade judge's `in_active_theme` flag and the small-cap paper lane (same set); ON NIGHT 1, a seed can land in an ALREADY-LIVE (possibly paying) theme by four routes NOT closed (only the birth gate's join-carry is; read from each pass's contract, not traced end to end — none is excluded): (i) discovery re-emits a live theme's NAME with seeds in it (the gate passes a live name straight through), (ii) the Pass-1 overlap merge (`_merge_overlapping_themes`) absorbs the newborn into a live theme, (iii) Arm B (`_run_thesis_merge_pass`) absorbs it, (iv) the #655 fold (`_fold_small_failing_themes`, default ON, takes every 2-3-member theme) folds a 3-member newborn that fails G3 into a live home (a seed PAIR is dropped by the third guard BEFORE the fold); plus a later re-homing move; a member crossing $5 (LAES closed $3.53 on 12-03) becomes EP-eligible. Everything else (display, telemetry, shadow, engine-internal) has no tradeable effect.
- **As built, sub-$5 seeds alone can never make a theme pay**: paying needs 3+ SCORED members at 50+ (or 2 at 80+) — kept under F1(b) by its Nascent pin. **Since F2(b) (same day) a sub-$5 member has zero EP effect**: it is out of the EP listed set and every basket (the EP readers above act on over-$5 members only); a member that crosses $5 re-enters on the next scan.

**Forks left to the operator (status 2026-12-03 — F1 and F2 ruled (b) "Aligned, go" and built; F3 open):**
- **F1 — night-2 staging**: RULED (b) 2026-12-03 "Aligned, go" and BUILT — see the F1(b) entry above (marker column, prune hold, the no-scored-strong score, the Nascent pay pin).
- **F2 — sub-$5 members in the EP readers**: RULED (b) 2026-12-03 "Aligned, go" and BUILT — the EP scan drops theme members whose last close is under `ep_detector.MIN_PREV_CLOSE` from its theme board before the listed set and the co-movement baskets are built (one helper, `ep_theme_belonging.themes_without_sub_floor_members`; a no-op while no member is under $5 — prod 12-03: none). SSoT `docs/setups/magna53_ep.md` change log 2026-12-03.
- **F3 — switch-on**: after a ~$2-3 one-run prod dry run of discovery with seeds over 11-18..12-02 (noise, naming, the mixed-group rate).

**Verify live (after his flip).** EXPECT (baseline: no `theme_weekly_seeds_*` rows, no `weekly_seeds` key in `theme_discovery_shown_declined`): every ON night one `theme_weekly_seeds_admitted` row and `pools_shown.weekly_seeds` populated whenever the dashboard list shows 10+ unthemed leaders on two sessions; at least one seed-born theme within 2 weeks; every EP score unchanged while no seed sits in a theme at a paying stage (a seed-born theme is born Nascent, but routes (i)-(iv) above can put a seed into an already-paying theme on night 1 — check `mi_themes` paying rows for any admitted seed ticker). WOULD-FAIL-IF: `pools_shown.weekly_seeds` is empty on a night the export shows 10+ guarded unthemed leaders, or a `theme_weekly_seeds_error` row appears. DONE-WHEN: 2 weeks of nights logged, births counted and named, noise judged by him. Tests: `tests/test_weekly_seed_pool.py` (32; mutations on the score guard, the 2-day guard, each of the three 3-name guards, the third guard running before the fold, the newborn-only scope of the third, the join-carry exclusion and the pool floor each turn a named test red). The admitted row's detail carries `as_of_tonight` / `as_of_previous` — read them against the run date (a late close load would make "tonight" yesterday's list). Deploy scope: `db.py`, `audit_events.py` and `theme_engine.py` are all in `scripts/exec_loaded_modules.txt`, so this needs `market-agent` AND `execution` (the two-step: `deploy.sh both` alone leaves the running execution container on old code, silent-dark, which is harmless while the toggle is OFF but is the #456 drift class). Orchestrator not needed.

### 2026-12-03 — #651 judge-named groups: scenario pages, the widened stock list, and the operator's rename (operator rulings 12-03; themes touch no money — shipped full, his tap only)

**Trigger.** 12-03 "cybersecurity sector rally" on NET + NTSK paged as a new-theme candidate
while *Network Security & Zero-Trust Edge* held both. He kept the page ("liked the catch") and
ruled: no promote when it is our theme moving; list the theme's members with the day's % and
offer "Add missing names"; keep promote for a narrower driver inside a broad theme; a rename
option he taps only when the name reads better; widen the list with the same-day gappers
whose news names the same event; think through every group-vs-theme scenario. Single-case
trigger; thresholds were stated before any data was read and are NOT fitted to 12-03.

**What changed.** The full rule lives in § *Judge-named theme capture (#651)* → "Scenario
pages" (scenario table, thresholds, matcher score, dedupe, buttons). In code:
`judge_named_themes.py` (pure: `same_event_names`, `theme_participation`, `is_event_label`,
`rename_offer`, `classify_group`, `addable_names`; pages: `format_theme_rally_alert`,
`format_sub_driver_alert`, `build_page_keyboard`; `surface_new_candidates` routes every key),
new `judge_named_press.py` (the three taps), `db.py` (tables `mi_judge_named_pages`,
`mi_theme_rename_requests`; readers; `assign_ticker_to_theme(conn=)`), `agent.py`
(`/promotetheme_id` sends a dotted payload to the press), `theme_engine.py` (sub-theme parent
link on promote; the operator rename, below). **No `channels/telegram.py` change, no new
slash command.**

**The operator's rename — the THIRD rename mechanism (`operator_rename`).** A tap-time rename
cannot hold: `_canonicalize_theme_names` renames an unchanged ticker set back to its earliest
name the same night. So the tap files `mi_theme_rename_requests` and the next theme run
applies it in `_rescore_existing_theme` (`operator_rename_to=`), right AFTER the Mon/Wed/Fri
validation block (any weekday, any member count), through the existing `renamed_from`
machinery: day counters carried by `_save_themes`, the old name tombstoned with
`parent_theme` = the new name, the lineage edge written with mechanism `operator_rename`,
sub-theme links re-keyed, the old name's `mi_theme_ecosystems` row copied to the new one.
Guards at apply: `_name_is_live`, `_name_recently_mass_evicted`. The request is closed AFTER
the save against the final board (`_resolve_operator_rename_requests`): `applied` only if the
new name reached it; otherwise `refused` with the reason (name already live · theme gone ·
retired in the same run · merged away later in the run), and the 18:20 job tells him.
The engine never takes his name back (`OperatorRenames`, read once per run):
1. `_canonicalize_theme_names` drops donors he renamed away BEFORE the earliest-wins pick
   (night 2 onward and a same-night re-run; a cosmetic re-wording still converges on HIS name);
2. name inheritance resolves such a name forward to the one he ended on;
3. `_apply_mass_flag_rename` leaves a theme wearing a name he chose alone — members kept,
   `theme_rename_skipped_operator_named` audited (`OPERATOR_NAME_PROTECT_DAYS = None`, for good);
4. a same-night re-run (the in-memory `renamed_from` is gone) still carries the OLD name's
   counters, off the durable edge.
A theme with no request and no operator-chosen name gets exactly the call it got before
(pinned: `test_a_theme_with_no_request_rescoring_is_unchanged_by_the_operator_rename_work`).
⚠ Known limit: the two PROMOTE paths call `_canonicalize_theme_names` without the rename
state, so a shadow candidate whose ticker set equals an operator-renamed theme's OLD rows
(inside 14 days) can still be promoted under the old name; the nightly save then dedupes the
identical sets. Rare; not fixed here (those callers' query order is pinned by tests).

**Four calls that are his (shipped as recommended; one constant each). The first two RULED
2026-12-03 ("go with rec").**

| Call | Shipped | Flip it and |
|---|---|---|
| `RENAME_HIDE_EVENT_LABELS` | True, RULED 2026-12-03 (R3) — rename shown on rally and new-driver pages, hidden for event labels and one-word leftovers | the event-label and one-word hide go too, hidden only where it cannot work |
| `PAGE_ONE_NAME_KEYS` | True, RULED kept 2026-12-03 (R2) — a key named on one stock pages when the day's news gives 3+ names (est. 3–4 more pages a month) | one-name keys stay silent; a 12-03-type catch then depends on the key having been used before |
| `SUBTHEME_PARENT_LINK` | True — his sub-theme promote writes `parent_theme` | plain promote; the page warns it may be folded into the parent after 3 nights |
| `theme_engine.OPERATOR_NAME_PROTECT_DAYS` | None — a name he chose is never auto-renamed | 14 = protected for the rename-loop window, then normal |

**Review fix (2026-12-03, same day): the 12-03 page no longer depends on the real closes.** As built, the
triggering group ("cybersecurity sector rally", an event label) paged a SUB-THEME PROMOTE whenever
under half the theme closed up 3%+ — the exact outcome he ruled out. A matched group whose name
(the most frequent non-event phrasing, else the event label) is one sector's day — an event label
with a one-word durable core, `is_sector_day_label` — is now always row 2: the rally page, with the
honest "k of n members moved" count. Single-case trigger (12-03), flagged as such. Conditional: if
prod recorded a NON-event phrasing for this key (e.g. "cybersecurity stocks"), the seed name is that
and the page falls back to the price bar — the dry-run below settles it.
**Still NOT VERIFIED (prod read was not available): the prod phrasing of the key and the real 12-03
participation count the page will print.** Local evidence only: 6 of the theme's 16 members were on
the 12-03 gap board. The check, after the deploy and before the 18:20 ET run:
`docker exec apollo-market python -m scripts.judge_named_themes_651 --surface --dry-run` must list the
`cybersecurity-sector-rally` key as `[same_move of 'Network Security & Zero-Trust Edge']`. The member
moves, for the count the page will print:
```sql
SELECT ticker, round((100*(c1/NULLIF(c0,0)-1))::numeric,2) pct FROM (
  SELECT ticker, max(close) FILTER (WHERE trade_date='2026-12-03') c1,
                 max(close) FILTER (WHERE trade_date='2026-12-02') c0
  FROM mi_daily_closes WHERE trade_date IN ('2026-12-02','2026-12-03')
   AND ticker = ANY(ARRAY['RBRK','CHKP','OKTA','ATEN','PANW','RDWR','CRWD','TENB','QLYS','SAIL','S','NET','RPD','NTSK','ZS','VRNS'])
  GROUP BY ticker) x ORDER BY pct DESC;
```
Also unmeasured: the base rate (share of theme-days with `P >= 0.5`; on a broad up-day every
theme reads "same move", which only hides a promote button), and the test fixture's 12-03
prices are FIXTURE values, not the real closes.

**Verified before the commit (local throwaway Postgres, real asyncpg — not prod).**
`initialize_schema()` twice (idempotent); all 17 new statements prepared; the readers on real
rows (text caps 600/300, a ticker with no prior close absent, not 0%); the page row written,
refreshed while unsent, refused once sent; the press end to end — wrong token refused, Add on
the theme's latest row, second tap "already added", refused while `nightly_data_pull` is
`running`, rename filed / "already queued" / re-filed after a refusal, every answer matching
the committed rows; the sub-theme row born with `parent_theme` and read back by
`get_active_themes`; and the rename across two nights through the real `_save_themes`
(night 1 counters 120 → 121 and the `operator_rename` edge; a same-night re-run still 121
under his name; night 2 still his name at 122, with the unguarded canonicalizer shown to
rename it back on the very same rows). That run caught one defect: the re-run window was
keyed on the edge's UTC write clock, so an evening re-run would have lost the counters — it
is keyed on the edge's ET `theme_date` now.

**Deploy.** `bash scripts/deploy.sh market-agent && bash scripts/deploy.sh execution`
(`agent.py`, `db.py`, `theme_engine.py` are on `scripts/exec_loaded_modules.txt`). No
orchestrator deploy. Two new tables are created by `init_db` at boot; 17 statements are
registered in `scripts/preflight_db_updates.py`.

**EXPECT** (written before deploy; baseline = zero rows in `mi_judge_named_pages` and
`mi_theme_rename_requests`, matched groups never paged):
- Every weekday 18:20 ET the `judge_named_theme_candidates_evaluated` audit row carries a
  `| <bucket>` tail per recurring group (`silent: …` on a quiet night). Positive on night one.
- The first night after deploy sends NO page for any naming older than 3 days (30+ matched
  historical groups stay silent).
- A deploy on or before Sun 12-06 sends the 12-03 page on its first weekday run: "Rally inside our
  theme: Network Security & Zero-Trust Edge", no promote button (the key's earlier promote page does
  not dedupe a rally page) — the first positive observable.
- The next time a judge-named key lands on a theme of ours with 3+ event names: one page,
  one `mi_judge_named_pages` row with `sent_at` set, `bucket` = `same_move` or `sub_driver`,
  and the page's member list shows a % for at least 70% of the theme.
- His first "Add" tap: the ticker appears in the theme's latest `mi_themes` row,
  `theme_manual_assignment` + `judge_named_press_add` audit rows, `added_tickers` on the page
  row; the ticker is still a member after that evening's theme run.
- His first rename tap: a `pending` `mi_theme_rename_requests` row; after the next 17:00 run
  it is `applied`, `mi_theme_renames` has an `operator_rename` edge, the new name's row
  carries `days_active` = the old name's + 1, and the old name has a Retired row with
  `parent_theme` = the new name. The night AFTER, the theme still wears his name.
- Unintended, watched together: pages per month above ~5 (the one-name rule is the lever);
  a rally page on a day the whole market was up 3% (every theme reads "same move");
  a same-event list carrying an obviously unrelated name (the matcher's 4-in-88 false rate).

**WOULD-FAIL-IF:** a matched group with 3+ event names produces no `mi_judge_named_pages`
row and no `deferred` / `silent` reason in the audit row · a rally page carries a Promote
button · an Add tap answers "Added" and the ticker is absent from the theme's latest row ·
a theme he renamed is back under its old name on any later night (a
`theme_renamed_for_continuity` row naming it) · a `theme_renamed_on_mass_flag` row whose old
name is a name he chose · any `mi_themes` write between 18:20 and his tap attributable to the
surface (it holds no theme writer — pinned).

**DONE-WHEN:** one real rally page and one real Add tap verified as above, and — if he ever
taps rename — the two-night check. Until a rename tap happens the rename half is
verified by tests only (stated, not hidden).

### 2026-11-26 — #727: the 3-night promotion window now also covers the ADR 0025 Arm A flagged-pair dissolve (BUG FIX, operator "go")

**Trigger.** His promotion 'Bitcoin Miners & AI/HPC Data-Center Pivot' (11-23) reached 2 members (RIOT, FIGR) after night 1's RS prune. On night 2 (11-25, a validation day) validation flagged FIGR and `_rescore_existing_theme` dissolved the pair via Arm A (`theme_retired`). Single-case incident; the structural gap is that Pass 1.5 and the sector arm honoured his window but Arm A did not.

**Change.** A theme whose exact name is in `OperatorExempt.nights_left` (his promotion, first 3 engine nights) is validated with `dissolve_flagged_pair=False` — the existing min-survivor guard then keeps a 2-member pair intact. What validation flagged is exposed via a new `flagged_out` out-parameter and written as ONE `theme_dissolve_operator_exempt` audit row per theme per run (none if nothing flagged). `_retro_sweep_flagged_pairs` skips an in-window promoted pair (no dissolve, no cooldown refresh) and writes the same event with `via=retro_sweep`. `_load_operator_exempt` is hoisted to ONE read before the rescore, shared with the sector arm and both merges. A >=3-member promoted theme validates exactly as before. Fail-open: `operator_exempt` None/load error = today's behaviour; night 4+ and non-promoted pairs dissolve as before. Tests: `tests/test_727_promo_dissolve_exempt.py`.

### 2026-11-16 — #727 (a): the nightly sector-outlier arm can no longer empty a theme, and his promotions skip it for their first 3 engine nights (BUG FIX, operator "ok")

**Trigger.** His 11-02 promotion 'Home Pest Control & Lawn/Garden Residential Services' (ROL Consumer Cyclical / RTO
Industrials / SMG Basic Materials) lost all three members to the carry-forward filter's sector arm on its first engine
night 11-03 (`theme_carryforward_filter_stripped`, audit id 66326) and again on 11-05 (id 69172). The arm removes a
member whose sector no other member shares; in a small theme where every member carries a different sector, every
member is "the odd one out", so the whole theme was removed. **Single-case fix** (one named theme, two nights) — the
defect itself is structural: the arm had no floor, while every other remover in the engine does (`PRUNE_MIN_TICKERS`).

**Classification: BUG FIX, not a criteria change.** The arm's purpose (2026-03-16 `0dd09144`, carried nightly since
2026-05-15 `3f0233ea`, tape-judged since 2026-09-13/09-25) is to remove a lone cross-sector name from a theme that HAS
a sector identity. A theme with a majority sector is filtered exactly as before; no threshold, bar or toggle moved.

**What changed** (`_apply_carryforward_deterministic_filter`, `audit_events.py`,
`tests/test_theme_carryforward_filter.py`). The SECTOR ARM (`sector_outlier` + `comove_below_bar` — both start from the
singleton-sector label) stands down for a theme, removing nobody, when:
1. **Floor** — `members − hard-arm removals (ban / cooldown / deal pin) − sector-arm removals < PRUNE_MIN_TICKERS (2)`.
   All-or-nothing per theme: there is no principled way to pick which "outlier" to keep when none has a group to be
   odd against. 2 + 1 still loses the 1 (two survive).
2. **His promotion** — the theme's exact name is inside the #655 (c) window (`OperatorExempt.nights_left`, the same
   3-engine-night set Pass 1.5 reads; `_load_operator_exempt` is still called ONCE per run, hoisted above Step 2a).
   From night 4 the theme is filtered normally.

The hard arms are untouched by both: a banned / cooled-down / deal-pinned member still leaves his promotion, and those
arms can still strip a theme to zero (the filter stays strip-only; retirement is decided later).

**Audit.** One row per theme per run, written ONLY on a night the arm would have removed someone (detail names them,
the would-be survivor count and the hard-arm removals): `theme_sector_filter_floor_kept`,
`theme_sector_filter_operator_exempt` (summary carries `night k of 3`). Neither is read by the quality check's
departure parser (`_explained_departures`) — those members stayed. The Pass 1.5 written-set (`OperatorExempt.logged`)
is not used, so Pass 1.5's own exempt row still fires the same night.

**Known, NOT changed here.** (i) A theme of three different known sectors plus two or more Unknown-sector members
still loses the three known ones (two survive, so the floor does not engage). (ii) The BIRTH strip
(`_strip_sector_outliers`) has the same every-member-a-singleton shape and no floor. (iii) With the co-movement test ON, a
three-sector theme where the tape admits two members and rejects one still loses the one (two survive = the floor;
the signed 09-13 rule) once it is past the promotion window. (iv) The theme itself is not restored by this fix —
re-promoting it is his call. (v) If the exemption read fails, nothing is exempt that night and the existing
`theme_pass1_5_operator_exempt_error` row is the only signal (its text names Pass 1.5 only).

**Reversion-flag**: new guard + new exemption (no prior decision reversed). Revert = drop the `#727 (a)` block in the
filter and the `operator_exempt=` argument at its one call site. **Money path**: none — theme membership only (the
existing +10 EP theme bonus follows a stock's theme, as with any membership change). **Deploy**: `market-agent`
THEN `execution` (`theme_engine.py` and `audit_events.py` are in `scripts/exec_loaded_modules.txt`, so
`deploy.sh market-agent` prints the EXECUTION-RUNTIME DRIFT warning and names `deploy.sh execution` as the required
follow-up; the nightly theme run itself is a market-agent job).

### 2026-10-23 — #491 U2: the nightly shadow promotion now honours the rehome cooldown — a moved stock can no longer bounce back into the theme it left (BUG FIX; the cooldown wall's missing fourth door)

**Trigger.** The 10-23 DONE-WHEN read (`scripts/probes/_verify_1023/task_491.md`): U2 ("re-added to its SOURCE
inside the 14-day cooldown, expect 0") FIRED — 4 of the 32 leave-moves in 15 nights were back in a
SOURCE-named theme the next night (MKSI 10-07, PAYX 10-16, YUM 10-16, CXM 10-21): the home retired on the move
night, then returned as a 3-member `shadow_promoted` row holding the moved stock. `rehome:` cooldown rows existed
(ids 932 / 1028 / 1073) and did not stop it — `promote_shadow_themes` / `_upsert_promoted_theme` read no cooldown,
ban or exclusion.

**Classification: BUG FIX, not a criteria change** — the signed rule (a moved name cannot return to its home for
14 days) was not enforced on one path; enforcing it needs no new evidence. No detection threshold, stage rule or
toggle moved. The one judgement call is the member floor below.

**What changed** (`agents/market_intelligence/theme_engine.py`; tests): `_hard_guard_refusal` (extracted from
`_membership_path`, which now calls it — behaviour identical), `_strip_guarded_promotion_members`, and
`promote_shadow_themes` reads `get_cooldown_set()` + `get_all_theme_exclusions()` once per run (after the
no-qualifying-cohort early return), strips each cohort after canonicalization, audits `promote_member_skipped`,
holds a cohort left under the 3-member floor, and subtracts those from the zero-writes alarm. The scope notes
(every active cooldown, the floor, `/promotetheme` untouched, exact-name key, unwrapped reads) are in the
top-level "Promotion wall (U2)" bullet.

**Pre-registration (written before deploy; baseline = the 10-23 read: 4 of 32 moves bounced in 15 nights, 0
`promote_member_skipped` rows because the event did not exist):**

| # | expectation | baseline | confirms | WOULD-FAIL-IF / refutes |
|---|---|---|---|---|
| E1 | the wall FIRES (the positive observable) | 0 rows (event new) | ≥ 1 `promote_member_skipped` row with `path=cooldown` within the first 10 nights that carry ≥ 1 `theme_member_rehomed` move | 10 nights with ≥ 2 moves and still 0 skip rows → read `shadow_themes_promoted` `promoted=` for the source names: either no cohort re-formed (a quiet board, not a pass) or the name key missed |
| E2 | no bounce | 4 of 32 moves back in their source within 1 trading day | 0 moved names (`theme_member_rehomed` `ticker`, `from`) inside a `shadow_promoted` row of the SAME name within 14 days | **a `theme_member_rehomed` ticker in a next-night `shadow_promoted` row of its `from` theme** (name drifted from the key → fuzzy-match gap, SSoT note 4) |
| U1 | over-reach into validation cooldowns | 0 | `promote_member_skipped` rows whose pair has NO `theme_member_rehomed` row are validation-removal cooldowns — expected and correct; report the share | > 25% of tonight's graduating cohorts held or trimmed, or `shadow_themes_promoted` count falling > 50% against the 15-night median → the strip is over-reaching, investigate before anything else |
| U2 | floor holds | — | every cohort left under 3 is absent from the board (`held_below_floor=true` rows, no `shadow_promoted` row that night) and NO `shadow_promotion_silent_failure` for it | a silent-failure ping for a floor-held cohort, or a 2-member `shadow_promoted` row |
| U3 | the nightly promote still runs | 15/15 nights `shadow_themes_promoted` row | a `shadow_themes_promoted` audit row every night the job runs | a night with no row, or any `shadow_promotion_failed` row after the deploy (then read that night's apollo-market log — the row records only the exception type and message) |

**DONE-WHEN**: the first `promote_member_skipped path=cooldown` row seen (E1) AND 10 trading days with 0 bounces
(E2) AND U1 read once with the trim/hold share written down. Verify-live is POSITIVE: the skip row names the
ticker, the theme and the path — "0 bounces" alone is also what a quiet board produces.

**Reversion-flag**: NEW (a previously-missing wall, nothing it replaces). Revert = redeploy the prior image; there is
no toggle (themes / detectors = no money). Deploy scope: `theme_engine.py` loads in `apollo-execution`
(`scripts/exec_loaded_modules.txt`) → `both` + `execution`; the promote job itself runs in the market agent.

**Status**: BUILT 2026-10-23, undeployed. Tests: `tests/test_491_u2_promotion_cooldown.py` (16) + the six
existing promote test files now pin the two reads (`tests/conftest.py::stub_promotion_guards`).

### 2026-10-24 — #655 move paths: a theme is never absorbed into its own sub-theme, and every moved stock passes the description check before it is admitted (his rulings 2026-10-20 "yes", 2026-10-21 "Yes" / "Ok")

**Trigger.** (a) The 10-20 re-read of churn row (a): 8 of 24 stocks the fail-only fold moved were removed
by the description check within 2 theme nights (33%, exactly the 1-in-3 bar; `scripts/probes/_655_reread_1020/q2_undone.out`)
— ruled 10-20: the fold runs the same check at fold time. (b) The 10-21 L2 anomaly `cooldowns_per_day`
36 vs median 11: 18 of the 36 were one theme, 'Petroleum Refiners (Independent Refining & Marketing)',
born 10-19 as a 4-stock sub-theme and routed PARENT_CHILD under 'Oil & Gas Price Rally…' (containment
1.00); the Pass-2 sector cap then absorbed its own PARENT into it (the child out-scored the parent in
the score-ordered slot race) and, on 10-19..10-21, the drillers (RIG, SDRL, VAL, NE), gas E&Ps (CRK,
CNX), services (HP, XPRO, TS, OII, SLB) and 8 tanker names on tape co-movement with no description
check; Wednesday's rescore removed 18. Ruled 10-21: the fix covers BOTH move paths, and the deeper
cause is the absorption DIRECTION — a theme is never absorbed into its own sub-theme.

**Change.** The #655 MOVE PATHS bullet at the top of this file carries the two rules in full. In
short: (1) `_cap_order_children_after_parents` (a later parent pulled UP to its child's index) + the
child-under-parent branch in Pass 2 + the own-child guard in the top-theme pick + the Pass-1.5
`direction:target_is_own_subtheme` skip + the fold's own-sub-theme home guard
(`plan_small_theme_folds(sub_theme_parents=)`); audit `theme_sector_cap_child_under_parent`.
(2) `_validate_theme_membership(removable=)` — the moved-stock mode of the one validator — called once
per absorb from `_admit_rehomed_members` and once per home from the fold's
`_apply_fold_description_check`; a refused mover is not moved, gets the ordinary 14-day cooldown, and
writes `theme_move_rejected_by_description` (not an eviction record). `_cap_keep_distinct`'s "none
admitted" and the fold's half bar (`_small_fold_need`) are read AFTER the check, and its "judged" counts
a cooldown from the target (`_cooldown_refused`).

**Review fixes, same day (adversarial review of the first build ecf479d3 — seven findings, all
reproduced by probe, all fixed; each has a test RED on ecf479d3 — the fold's by the new keyword, the rest by behaviour).** (i) The kept-distinct verdict died
on the next pass: the refusal's cooldown moved the members to the 'cooldown' path, tape-judged fell to 0,
and the theme was dropped homeless on merge 2 / the next night — "judged" now counts a cooldown from the
target (a WIDENING of the 10-09 (a) wording "judged by the tape"; the 10-21 "keeps its current home"
needs it). (ii) The first build pushed the CHILD DOWN to the parent's rank — with two unrelated themes
between them both slots went elsewhere and the whole family was absorbed into a peer; the parent is now
pulled UP to the child's rank ("the parent keeps the group slot" read as the slot the family earned; the
alternative, the child keeping its own rank when the parent is capped, is the reading not taken).
(iii) The fail-only fold could dissolve a 2-3-member parent into its own sub-theme (ranked first by
shared members) — guarded. (iv) The per-family (biotech) branch was reordered although claimed untouched
(a higher-scored child was DROPPED behind its parent) — `_cap_parent_in_group` returns None there, so
it is byte-identical. (v) The validator's minimum-survivor guard admitted a refused mover into a
1-member target — skipped in the moved-stock mode. (vi) DECLARED, not changed: a same-group child ranked
past the cap behind a kept parent sits under it with no slot (before: absorbed into the group's top) —
so a cap-2 group can carry 3+ themes; for the PLAN line's UNINTENDED list: baseline = count of
`theme_sector_cap_child_under_parent` rows whose child sat past the cap, and themes per keyword group
vs the cap. (vii) The missing tests (eight added).

**Evidence.** The two prod nights replayed as tests through the real merge (Route A in the same call,
as it ran) and the real fold with the real validator (a fake LLM): on the 10-19 shape the parent holds
the slot the child earned with its 8 members, the child sits under it, and the E&Ps are judged against
the group's real kept top — the parent, never the child; on the 10-20 shape the E&Ps land in the parent;
with two themes between child and parent the family still keeps its slot; the 10-15 apparel fragment
keeps its home when the check refuses its movers, and keeps it again on the next pass
(`tests/test_655_move_paths.py`, 19 of 25 RED on the parent commit; of the review's 8, 5 RED by behaviour on
ecf479d3, the 2 fold tests RED by the new keyword, 1 a declared-behaviour pin). Not a threshold change: no N≥10 backtest — the direction rule is the routing verdict's own
meaning and the description check is the existing check at an earlier point.

**Anticipated effect** (the pre-registered EXPECT is on the #655 PLAN line): no `theme_sector_cap_absorbed`
row whose source is the target's parent; `theme_sector_cap_child_under_parent` rows on nights a routed
child shares its parent's keyword group; the Mon/Wed/Fri description-check removals of moved stocks fall
from 8 of 24 toward 0 and `cooldowns_per_day` stops spiking on rescore nights — the refusals now land on
the MOVE night instead (`validation_cooldown_triggered` rows under the target's name), fewer of them,
because a refused pair is not re-judged for 14 days; the moved count per fold falls by about the refused
share; some capped themes that used to be absorbed are now kept distinct (their members fit the tape but
not the target's description). Cost ≤ ~10 Sonnet calls a night (≈ $0.10–0.15 at the ceiling, typically
under $0.05; `pricing_for(THEME_MODEL)` = claude-sonnet-4-6, $3/$15 per MTok). UNINTENDED, watched: a
mover the check wrongly refuses (it stays homeless a night longer and carries a 14-day cooldown on that
target); a child kept under a parent that the old race would have ranked above an unrelated third theme
now frees that slot for the third theme (the cap counts families, not slices); a child ranked PAST the
cap behind a kept parent now sits under it instead of being absorbed into the group's top, so a group can
carry more themes than its cap (its kept themes plus their sub-themes); a cohort whose members all carry
cooldowns from a prior rescore eviction by the target is kept distinct instead of dropped.

**Reversion-flag**: NEW for the direction rule (the routing verdict never had a Pass-2 consequence);
REFINEMENT of the 2026-09-25 cap fix and the 2026-10-10 fold (the same membership test, one more gate).
Revert = `git revert` of the commit; no toggle, no DB state (the cooldown rows it wrote expire in 14 days).

**Status**: built 2026-10-24, deploy pending (market-agent + execution: `theme_engine.py` loads in both).
Verify-live on the #655 PLAN line.

### 2026-10-17 — #655 (d) follow-on: a renaming Arm B merge stores the merged description and writes the #601 lineage row (his ruling "Yes")

**Why.** The two open items the #655 (d) entry below left for him: (2) the merged theme still STORED the winner's old description, so the next
Mon/Wed/Fri rescore judged name + that old narrow text and could strip the apparel names the merge had just kept; (4) an Arm B rename wrote
NO #601 lineage row, so a `/bypass` filed under the winner's old name stopped protecting from the next rescore on. He ruled "Yes" on the stored
description 2026-10-17; the lineage row is the bug fix for (4).

**Change.** Only on the `adopt_merged` branch of `_run_thesis_merge_pass`, after the gutted-union check: (1) `winner["description"] = validate_thesis` when
`_merged_validation_thesis` returned text AND `_check_description_quality(merged name, surviving members, text)` passes (None or a failing text keeps the winner's description;
the guard added the same day, below); (2) `winner.setdefault("arm_b_renamed_from", []).append(old_winner_name)`.
`_save_themes` persists both: the description through its existing upsert, the edge through `record_theme_rename(old, new, mechanism=THEME_RENAME_MECHANISM_ARM_B_MERGE,
conn=conn)` on the connection that just landed the merged theme's row (idempotent per `(old, new, theme_date)`; a failed write is loud —
`theme_rename_lineage_write_failed` — and never aborts the save, exactly as for #214). **Why staged in the save and not written inside the merge pass**:
the #601 invariant is "the edge lands with the new name's row"; a merge that a later step removes (the small-theme fold, a crash before the save) must not leave
an edge to a name that never existed, and the pass stays free of DB writes. **Why a new key and not `renamed_from`**: see the top-of-file #655 (d) bullet. The
`theme_thesis_merged` audit row gains ` description_stored=<bool> (description quality check: <ok|empty_description|no_member_ticker_mentioned|ticker_concat:..>) lineage_staged='<old>'->'<new>'` on an adopted rename
only (every other path's row is byte-identical). Unchanged: which pairs merge, the adjudicator, the 3-a-night cap, the validation call and its
protected-set carry (extended, as a review fix, to every name a twice-winning winner has held tonight), the no-usable-name fallback, the gutted-union dissolve, `renamed_from`'s three consumers.

**Readers of the new text, stated.** The Mon/Wed/Fri rescore's validation (`thesis=theme.get("description")`, read before `_news_check` regenerates the text on
that same refresh day — so the merged text is judged once and then replaced by fresh news-derived text under the merged name; kept on non-refresh days unless the score moves more than 10 points or a
Fading theme recovers, when fresh news text replaces it), the EP theme judge (`judge_theme_fit`) and the nightly assignment prompt (both through `_assignment_theme_line`: only
`description[:120]`, so in the usual case still only the winner's own text) and briefing display, Arm B's adjudicator (`description[:280]`, both halves) if the winner is paired again,
the ecosystem mapper (`name + description[:400]`, both halves, for the new name's first mapping), and `_check_description_quality` (#125).

**Side effects, stated (none touches an order, a size or a safeguard; theme membership/stage only).**
- **Description quality cap (#125) — GUARDED.** Rule B needs ONE member ticker named in the description, and the stored text is two descriptions each cut at 148 chars, which can drop the
  only ticker mention the old description had; an Accelerating/Mainstream theme whose text names no member is capped to Nascent on the next rescore (`theme_low_quality_description`), which
  costs its members the in-theme bonus on the EP score. So the merged text is stored ONLY if `_check_description_quality(merged name, surviving members, text)` passes — the same decision
  the #214 rename path makes before it adopts a fresh thesis — and otherwise the winner's own description stays; the merge, the members and the rename are untouched, and the audit row
  records the outcome (`description_stored=False (description quality check: <rule>)`). The check is run on the members that SURVIVE validation, not the pre-validation union. The kept
  winner description is subject to the same cap it always was (unchanged).
- **Exclusions follow the edge.** `get_all_theme_exclusions` expands across the same lineage, so an `mi_theme_exclusions` ban filed under the winner's old name now also strips
  that ticker from the merged theme (pinned by `test_side_effect_a_ban_filed_under_the_old_name_now_also_covers_the_merged_theme`). Read-side only; nothing is written to the table.
- **Lineage readers.** `theme_correctness.compute_theme_latency` and `judge_named_themes.lead_time_report` (and `scripts/judge_named_themes_651.py`) now treat the merged name as the
  winner's continuation instead of a fresh birth (the Jaccard fallback caught some of these before); `scripts/probes/_rehome_sector_cap.py` labels `mi_theme_renames` rows
  "the #214 mass-flag renames" and will now also see `arm_b_merge_rename` rows (a probe, filter by `mechanism`).
- **Absorbed theme's rulings do not move** (absorption is not a rename). **Names are reused**: the #601 known gap (a lineage node is a NAME) applies unchanged.
- **Same-night re-runs**: the edge is idempotent per day; a re-run that adopts a DIFFERENT merged name writes a second edge from the same old name, and the lineage then
  treats both merged names as one identity (the #601 over-application class, stated there).

**Reversion-flag**: completes (2) and (4) of the #655 (d) consequences below — no prior decision reversed. **Money path**: no scoring, sizing, admission or order code touched.

**EXPECT** (written before deploy; baseline = zero `arm_b_merge_rename` rows ever; every Arm B renamed merge to date stored the winner's old description):
- On the next Arm B merge whose `merged_name` differs from the winner's: the `theme_thesis_merged` detail ends `description_stored=<True|False> (description quality check: <ok|rule>) lineage_staged='<old>'->'<merged>'`.
- When it says `description_stored=True`: `mi_themes` for the merged name on that `theme_date` holds the stored text, which contains ` | ` when both descriptions are usable (one half otherwise) and is at most 300 characters, NOT the winner's old description. When it says `False`: the merged name's description is the winner's own text and the audit row names the failing rule (`empty_description`, `no_member_ticker_mentioned` or `ticker_concat:..`).
- One `mi_theme_renames` row per adopted rename on that date: `old_name` = the winner's old name, `new_name` = the merged name, `mechanism='arm_b_merge_rename'`; two rows if a winner won twice in the night (original name -> second merged name, and the second row with `old_name` = the first merged name, which was never saved as a theme row). None for the absorbed name.
- Unintended, expected and acceptable: a `ticker_excluded` / `persistent exclusion (DB)` changelog line if a ban existed under the old name; the merged name absent from the latency "fresh births" count.
- If a `/bypass` exists under the old name: the first following Mon/Wed/Fri run logs `#601: operator protection for <T> under '<old>' also shields it in '<merged>' (rename lineage)`. If none exists that line proves nothing.
- DONE-WHEN: one renamed merge verified in the audit trail and `mi_themes` / `mi_theme_renames` (or 14 days with none - then say so rather than close).

**WOULD-FAIL-IF**:
- A renamed merge's `theme_thesis_merged` row says `description_stored=True` but the merged name's `mi_themes.description` is the winner's OLD text (the save path dropped it).
- A renamed merge with no `arm_b_merge_rename` row for that date, or a `theme_rename_lineage_write_failed` row naming the pair.
- Any Arm B rename recorded with `mechanism='mass_flag_rename'`, or an Arm B rename that sets `renamed_from` (the old-name day counters carried, canonicalize skipped).
- A `theme_low_quality_description` row for the merged theme on its first rescore whose audit row said `description_stored=True` (the guard let a failing text through), or a merged name whose `mi_themes.description` contains the joined text although the audit row said `description_stored=False`.
- A night with no renamed Arm B merge is NOT a pass.

**Status**: BUILT 2026-10-17, deploy pending. Tests: `tests/test_655d_merged_description_and_lineage.py` (stored description equals the validation text and reaches `mi_themes`
through the REAL `_save_themes`; no usable description keeps the old one yet still records the rename; non-renaming merges - no name / the winner's own / a colliding one - and a gutted
renamed merge change neither description nor lineage; the lineage row is written once with the right names and mechanism and survives a same-night re-run; a winner that wins
twice records both names; a failed write is loud and does not abort the save; a `/bypass` under the old name protects under the merged name on a LATER night through the real
`get_operator_protected_set` and the real validator, with the no-lineage negative controls; the exclusion side effect is pinned). Mutation-checked: removing the description store,
the staging, the list append, the save-side loop, or switching to `renamed_from` each turns a named test red.
**Same-day review fixes** (tests in the same file): the quality guard (a merged text that fails the check is not stored and the audit row names the rule; the check runs on the surviving members;
a passing text is stored), and a winner that wins twice in a night carrying EVERY name it has held tonight into the second validation (the `/bypass` filed under the ORIGINAL name is
protected there, on the adopt AND the non-adopt branch; a first win that adopts no name still passes `protected` through untouched) — mutation-checked: no guard, the check run on the
pre-validation union, the audit line ignoring the outcome, carrying only the last name, and dropping the non-adopt carry each turn a named test red.

### 2026-10-17 — #655 (c): a theme he promotes is not absorbed by Pass 1.5 for its first 3 theme nights (his ruling "go with rec")

**Why.** His 10-12 promotion 'Capital Markets & Deal-Flow Re-Rating' (PWP, PAX, CBOE) was absorbed by Pass 1.5 on 10-13 into
'Exchange, Options Trading & Alternative Consumer Credit Financials' (they share CBOE), re-graduated by the nightly step on 10-14,
absorbed again 10-15, and by 10-16 PWP and PAX sat in no theme. 4 of 9 operator promotions since 09-01 were absorbed within 3 nights
(`scripts/probes/_655_churn_1017/TABLE_FILLED.md` row c; `q4_named_cases.out` C1-C4). Pass 1.5 already exempted sub-theme parents; it had no
exemption for his promotions and could not tell them from the nightly graduation (`source` is `shadow_promoted` for both).

**Change.** Pass 1.5 skips a theme whose exact name has a `theme_operator_promoted` row within the last 3 engine nights (distinct
`source='live'` `theme_date`s after the promotion's ET date, before tonight). One read per run (`_load_operator_exempt`), the same set to
merge 1 and merge 2; fail-open to today's behaviour with an error row. Audit events `theme_pass1_5_operator_exempt` (theme, would-be absorber,
night k of 3) and `theme_pass1_5_operator_exempt_error` (`audit_events.py`). Rule, window arithmetic, siting and what it does not touch:
the #655 (c) bullet at the top of this file.

**Reversion-flag**: new exemption (no prior decision reversed). **Money path**: no scoring, sizing, admission or order code touched —
theme membership only (as with any membership change, the existing +10 EP theme bonus follows a stock's theme and its stage).

**EXPECT** (written before deploy; baseline = 4 of 9 operator promotions since 09-01 were absorbed within 3 nights):
- The next operator-promoted theme that Pass 1.5 would otherwise absorb (<= 3 members, <= 1 unique member, overlapping a higher-scored theme) stays on the board through its first 3 engine nights.
- It writes one `theme_pass1_5_operator_exempt` row per night naming the would-be absorber; count DISTINCT themes per ET date, not rows (a same-night re-run writes another).
- From night 4 it is absorbed as today. No `theme_pass1_5_operator_exempt_error` row on any night.
- **Expected side effect, not a failure**: a `theme_pass1_5_absorption` row with the promoted name as the TARGET (right side) is this rule working. On night 1 any small graduate scored below 60 that shares a member with the promoted theme (e.g. PAX or PWP for 'Capital Markets & Deal-Flow Re-Rating') is absorbed into it, so a 5-member version of his theme is expected.
- DONE-WHEN: the first promotion after deploy has had 3 engine nights read.

**WOULD-FAIL-IF**:
- A `theme_pass1_5_absorption` row has the promoted name on its LEFT (absorbed) side inside the window.
- The prior-night board shows the theme eligible but no exempt row exists for that night.
- An `exempt_error` row appears on the first night after deploy (the query is broken in prod and nothing is exempt until fixed).
- A removal by `theme_small_folded`, the Pass-1 protect-strip, the sector cap, the per-stock cap or rule B is a separate finding, not this rule failing.
- Caveats: 'Capital Markets & Deal-Flow Re-Rating' itself is past its window (promoted 10-12) and off the 10-16 board, so this does nothing for it unless he re-promotes it (which starts a fresh 3-night window). A promotion made before that day's 17:00 ET run also covers that run (4 runs); the audit row reads "night 1 of 3" on both the promotion day and the next, so count distinct dates, not the night label.

**Status**: BUILT 2026-10-17, deploy pending. Tests: `tests/test_655c_operator_promoted_exempt.py` (inside the window: not absorbed + one exempt
row naming the absorber; night 4: absorbed as today; a non-promoted theme of the same shape absorbed; a promotion row for a different or
near-identical name exempts nothing; the window counts engine nights not calendar days, a weekend does not use it, a same-evening re-run
does not; one query; fail-open + error row; every `_merge_overlapping_themes` call passes the set).

### 2026-10-17 — #655 (d): an Arm B merge checks the combined members against the MERGED name, not the winner's old one (operator "go with rec", no toggle, theme behaviour only)

**Why.** On 10-15 Arm B merged 'U.S. Apparel & Fashion Recovery' (16 names) into the furniture theme 'Commercial, Office & Home Furniture
Retailers and Manufacturers', judged the 22-name union against the furniture name, stripped 17 apparel names for not being furniture
(`validation_mass_removal_name_suspect` 17:07:17.677, 17 `ticker_revalidated_out` .679–.745), and only then renamed the survivor
'Consumer Discretionary Cyclical Rebound: Apparel & Home Furnishings' (`theme_thesis_merged` .748). By 10-16 10 of the 17 sat in no theme
(`scripts/probes/_655_churn_1017/q4_named_cases.out` D2/D3b). The SSoT's reason for keeping the strip here — "that name is the merge
pass's own product" — did not hold: the name the strip used was the OLD one. The `mass_flag_out` carve-out (the #214 rename arm) was
never wired to this caller and still is not. Context: 24 tripwire events since 08-26, 6 ended in a strip by a caller without the rename
arm (D4/D5); only the 10-15 one is confirmed Arm B in the audit trail.

**Change.** `_run_thesis_merge_pass`, MERGE branch: (1) the merged name is decided FIRST, as a local — the adjudicator's `merged_name`
through the existing collision guard (empty, the winner's own, or an existing/persisted theme's name = no new name); (2) the union is
validated against it; (3) only after the gutted-union check passes is it applied, exactly as before (rename + tombstone for the old
winner name, absorbed tombstone, `winner["tickers"] = validated`). The theme dict keeps its old name until then, so a gutted union still
retires the two ORIGINAL themes by their own names. **Thesis:** the adjudicator returns a name and no description, so the validator's
thesis is the two themes' own descriptions side by side (`_merged_validation_thesis`: each capped at 148 chars — the validator shows
`thesis[:300]` — garbage descriptions dropped, none usable = name alone); the winner's description alone was written for the OLD name
and would pull the apparel names back out. **Operator rulings:** the shield matches `(ticker, theme_name)`, so a `/bypass` filed under
the winner's old name is also filed under the merged name for this one call only (`_carry_protection_to_merged_name`; a winner that wins twice in a night carries EVERY name it has held tonight, on the adopt and the non-adopt branch - 2026-10-17 review fix; it is needed because
an Arm B rename's #601 lineage row is only written when `_save_themes` lands the merged theme, after this call - **originally no row was written at all; superseded 2026-10-17, see the follow-on entry above**; an unreadable run-level prefetch is re-fetched once). **Fallback:** no usable
merged name → the winner's old name, the winner's own description and the very same protected set (a winner that already renamed itself tonight also gets its earlier names carried) — today's behaviour byte for byte —
and the audit row says why (`validated_against='<name>' (<basis>)` on `theme_thesis_merged` and `theme_merge_dissolved_post_validation`).
Unchanged: which pairs merge, the adjudicator, the 3-a-night cap, the strip itself for a member that fits neither name, `dissolve_flagged_pair`.

**Consequences, stated.** (1) A stripped member's 14-day cooldown is now filed under the MERGED name — the name the theme carries if the
merge survives (on a gutted renamed merge that name never exists) — where it used to be filed under the retired old name and fenced
nothing. (2) **[SUPERSEDED 2026-10-17 - his "Yes"; see the follow-on entry above - the merged theme now STORES the validation text when it passes the #125 quality check]** Not built at the time: the merged theme still STORED the winner's old description (no merged description exists to store; writing one changes the thesis the Mon/Wed/Fri rescore and `judge_theme_fit` read). The next rescore therefore judged name + that old description, and could strip or (mass-flag) rename the apparel names again. (3) #214
rename-instead-of-strip stays unwired here (the template's second option, not ruled). (4) **[FIXED 2026-10-17 - see the follow-on entry above]** Was open for the operator:
rulings (`/bypass`) filed under the winner's old name stopped protecting from the next Mon/Wed/Fri rescore on, because an Arm B rename wrote
no #601 lineage row (older than this change; the carry above covers the merge-time call only). The rename now writes the edge.

**Pre-registered expectation (written before deploy; event-gated).** EXPECT: on the next Arm B merge whose `merged_name` differs from
the winner's name, the `ticker_revalidated_out` / `validation_mass_removal_name_suspect` rows between `theme_merge_pairs_proposed` and
`theme_thesis_merged` (same minute) name the MERGED theme, the member count in `theme_thesis_merged` is near the union size (baseline
10-15: 5 kept of 22), and its detail carries `validated_against='<merged name>' (merged name)`. WOULD-FAIL-IF: such a row names the
winner's OLD name on a merge whose `merged_name` differs, or `validated_against` reads a winner-name basis when `merged_name` was a
fresh name. A night with no renamed Arm B merge is NOT a pass — it proves nothing. DONE-WHEN: one renamed merge verified in the audit trail
(or 14 days with none, then say so rather than close).

**Status**: BUILT 2026-10-17, deploy pending. Tests: `tests/test_theme_thesis_merge_pass.py` `test_655d_*` (the 10-15 shape keeps the
apparel names; a member that fits neither name is still stripped; the three no-usable-name cases validate exactly as before; the
operator's rulings follow the rename, through the REAL validator's shield; a gutted renamed union retires the original themes; thesis
cap and garbage drop). Mutation-checked: reverting the merged-name validation, the ruling carry, the joined thesis, or the
rename-before-gutted-check each turns named tests red.

### 2026-10-10 — #655: a 2–3-member theme that fails the random-basket test is folded into its closest same-ecosystem theme (operator "ok", toggle DEFAULT ON)

**Why.** Over the 10 nightly correctness reads 09-28..10-09, 144 of the 152 G3 failures were 2–3-member themes (4+-member themes
pass 98.6–100% a night); their members do not move together (median cohesion 0.15). Scope
`docs/analysis/655_scope_small_themes_churn_2026-10-10.md` option (iii) with #505's minimum, verifier-corrected: G3 passes 10 of 10
nights (91.9–95.9%), G4 7 of 10, 21 distinct themes taken, 2 of them strong early (Alternative Asset Managers, Liquid Biopsy). His
ruling 2026-10-10: "ok" — build the fold; no re-make block now.

**Change.** New Step 4d `_fold_small_failing_themes` (rule, siting, G3 context, guards and audit rows in the #655 FAIL-ONLY FOLD
bullet at the top of this file); the decision is the pure `plan_small_theme_folds`. Audit events `theme_small_folded`,
`theme_small_fold_ran`, `theme_small_fold_error` (`audit_events.py`). Toggle `theme_small_fold` / `THEME_SMALL_FOLD_ENABLED`, DEFAULT ON.

**Evidence the port is exact.** On the scope's 10 captured nights, same inputs (stored G3 verdicts, the capture's prices / ecosystem
map / industries), the planner makes the replay's **77 of 77** folds and no other (`scripts/probes/_655_fold_build/parity.py`
+ `.out`). Re-drawing G3 in the engine's order instead of reading the stored rows flips 11 of 1,237 verdicts and turns 77 folds into
80 (`g3_order.py` + `.out`) — borderline themes sitting at their p95.

**Anticipated effect (from the replay, not live).** About 4–11 themes folded a night (77 theme-nights over 10 nights), most moving
at least one stock (63 of 77); G3 above 90% every night; the under-3-member share falls with them. Overlaps rule B: the fold acts on
the same small themes one or more nights earlier, so rule B's nightly retirements should fall (not measured). Cost: ~1 in 3 themes
taken was a co-moving group on another night (7 of 21) — their stocks land in their closest co-moving theme instead of leaving the
board. **No new money-path mechanism, but the existing +10 EP theme bonus MOVES with membership** (his "ok" 10-10, with
these numbers): on the 10 replay nights about 52 stock-nights GAIN the bonus (moved into an Accelerating/Mainstream home)
and 39 LOSE it — ~25 released from a small Accelerating/Mainstream theme, 8 moved into a FADING home (a home may be at any
stage, the replay's rule; 9 of the 77 folds were Mainstream → Fading). **Gaps, stated:** the nightly funnel row's
`retired=` count is taken before the fold step, and the "retired while healthy" health check reads only
`theme_retired` rows — a fold writes `theme_small_folded`, so neither sees a fold (32 of the 77 replay folds dissolved a
small Mainstream theme; feeding folds into that check would fire it on every intended fold — his call if wanted). A
fold can push a home past the 20-member split trigger (the Fintech home reached 21–22 on 4 of 10 nights), so the split
call fires on it the next night, as assignment can already do. The nightly `theme_small_fold_ran` row records
`industries_read` (False = that night ranked homes on shared stocks only).

**Reversion-flag**: new rule (no prior decision reversed). Toggle `theme_small_fold` OFF = nothing folds and no extra read.

**Status**: BUILT 2026-10-10, deploy pending (acts under the toggle `theme_small_fold`, DEFAULT ON). Tests: `tests/test_655_small_theme_fold.py` (the pure decision: a failing pair with one
co-moving member folds and releases the other; 2 of 3 folds; 1 of 3 does not; a passing small theme untouched; the home is the
closest by the #505 key, not the biggest; a shared member outranks size; #505's minimum; 4+-member themes never fold; other
ecosystem / unassigned; exclusion, cooldown, protected. The engine pass with the real `compute_g3`: fold + tombstone + audit rows,
a cohesive pair left alone, a newborn fold writes no tombstone, toggle OFF / no small theme reads nothing; siting and toggle pins).


### 2026-10-05 — #655 rule B: a weak-Fading theme under 3 members now gets ONE NIGHT to recover (operator ruling after the first live night)

**Trigger**: rule B's first live night (Mon 10-05) retired 20 themes; **10 of them had ≥ 3 members the night before and were
emptied that same night** ('US Regional Bank Laggards Rate-Curve Basket' 9 → 2, 'Small Modular Reactor & Advanced Nuclear
Fission Technology' 4 → 0, 'Legacy Telecom & Pay-TV/Broadcasting Distribution Rebound' 3 → 2 after a wrong validator removal)
— a theme that loses most of its members in one night (a validator removal, a #491 move) had no night to recover. His
ruling 2026-10-05: add a one-night wait.

**Change**: `_retire_small_fading_themes` takes `prior_member_counts` (name → member count on the theme's PREVIOUS persisted
night) and retires only a weak-Fading theme under 3 members whose previous count was ALREADY under 3 (`_is_weak_fading_small(
theme, prior_members)`, pure; `_is_weak_fading_shape` is tonight's-row half). The counts come from the `existing` snapshot
(`get_active_themes`: latest row per name) that Step 1 already loads — snapshotted right after the load, before the rescore
gather; no new DB read. Only rows dated BEFORE tonight count (`_prior_member_counts`): on a same-day rerun the latest row is
tonight's own first pass, so the theme reads as having no previous row and is kept — the wait's default. A kept-by-the-wait
theme is logged (`name prior -> tonight`) and retired next night if still under 3. Toggle, `renamed_from` skip, audit rows
(summary unchanged; `prior_members` added to the detail JSON), the `theme_retired` changelog line and the tombstone lineage
are untouched.

**Reach, stated**: the wait only spares the **3+ → 2** shape. A theme emptied to 0 or 1 member ('Small Modular Reactor' 4 → 0)
is still dropped the SAME night by Step 4's cap (`_enforce_max_themes_per_stock`, `PRUNE_MIN_TICKERS` = 2, older than rule B),
with the cap's tombstone (the #491 re-homing successor, an 'absorbed' note) instead of rule B's. Pinned by
`test_emptied_from_three_to_zero_is_still_dropped_the_same_night_by_the_cap`.

**Evidence** (`scripts/probes/_655/fix_study/rules_replay4.py` + `.txt`, the verify_b harness on the 19 rebuilt nights
2026-09-08..10-02, static replay on baseline history — a night's qualifying rows, NOT sequential retirements): G4 (under-3
share ≤ 10%) passes **16/19** under the wait (baseline 1/19, same-night rule B 19/19) — **below the 17/19 bar the build was
told to check**. Misses: 09-10 11.6%, 09-11 10.9%, 09-14 10.7% (09-10 already sat at exactly 10.0% under same-night B: 11 of
its 17 small themes were not Fading and so out of this rule's reach); every night from 09-15 passes, worst 8.7%. Weak-small
rows meeting the criterion: 8.7 a night under the wait vs 10.6 same-night (165 vs 201 over 19 nights). The wait spared 36
theme-nights (1.9 a night), all with ≥ 3 members the night before; on their next persisted row 4 were back at ≥ 3 members,
24 were still under 3 (retired a night later), 6 were gone, 2 had no later row. No look-ahead; no prod access. Limits: the
history capture has no `rs_avg`, so weak-Fading is stage `Fading` alone (verify_b's proxy; over-states retirements); a
re-discovery under a new name is not simulated for either rule.

**Anticipated effect**: the board carries ~2 more under-3 themes a night than same-night rule B (first-night-small themes
wait a night), G4 stays under 10% on all but a heavy-backlog night; ~1 theme in 9 of those spared recovers instead of
restarting under a new name. No money path (Fading themes carry no EP +10).

**Reversion-flag**: NARROWS rule B (no new criterion; toggle `theme_small_fading_retire` unchanged — OFF = the 5-night path
only). Reverting the wait alone = drop the prior-count test from `_is_weak_fading_small` (one line, needs a deploy).

**Status**: BUILT 2026-10-05, deploy pending (acts under the existing toggle `theme_small_fading_retire`, DEFAULT ON). Tests: `tests/test_theme_small_fading_retire.py` (23: prior 9 /
3 / 4 → kept; prior 2 / 1 / 0 → retired with `prior_members` on the row; no previous row → kept; a same-day rerun row is not a
previous night; a scored pair and a trio untouched; `_prior_member_counts` pure; through the real `run_theme_engine`: 3 → 2 kept,
2 → 1 and 2 → 0 retired with the lineage unchanged, 3 → 0 dropped by the cap, toggle ON/OFF pair).

### 2026-10-04 — #655: a weak-Fading theme under 3 members retires the night it is weak (rule B, toggle DEFAULT ON) · a re-promotion over a Retired tombstone is a first crossing for the birth gate (bug E)

**Trigger**: the #655 nightly scorer's G4 bar (themes under 3 members ≤ 10% of the board) failed 18 of 19 rebuilt
nights 2026-09-08..10-02 while G1–G3 were in reach; the study (`655_study`, pass1 / rules_replay / verify_b, 2026-10-04)
replayed three candidate rules over those nights. His ruling 2026-10-04 (*"aligned"*): rule 1 (this one) YES, rule 2
(retire on repeated G3 failure) WAIT, and fix bug E found on the way.

**Evidence**: rule B replayed with no look-ahead passes G4 on 19/19 nights (baseline 1/19); the 10-02 board goes from
15 small themes of 133 (11.3%) to 5 of 123 (4.1%). Cost, measured on 60 days: 579 weak-small rows (~13.8 a night);
48 of those shells regrew into a theme (8.3% of shell-nights), 12 after exactly one shell night — under this rule those
12 restart under a new name instead of resuming (the lineage is tombstoned, the cohort is re-discovered). The 1-member
remnant a #491 move out of a pair leaves had no guard at all before this (0 such rows in 60 days, so untested in prod).

**Change (B)**: `_retire_small_fading_themes` (Step 2a.6 of `run_theme_engine`, right after the #491 re-homing pass):
retires every emitted row with stage `Fading` AND `rs_avg IS NULL` AND fewer than `SMALL_FADING_RETIRE_MIN_MEMBERS` (3)
members, through the engine-drop path the 5-night rule already uses — the theme is dropped from `updated_themes`, the
tombstone (`theme_auto_retired`) and the `theme_retired` changelog line / audit row follow as today. The stage decision
itself (`_rescore_existing_theme`, the `FADING_RETIRE_AFTER` = 5 count, `_count_consecutive_fading`) is untouched; a
scored row (numeric `rs_avg`, even when shown Fading) and every theme with ≥ 3 members behave exactly as before. Members
are released to the pools the NEXT run (the pools are built at Step 2, before this pass) — the one difference from a
5-night retirement, stated. One `theme_retired_small_fading` audit row per retirement names the rule. **Review fix (same
day, both reviewers)**: the tombstone of a B-retired theme must not inherit a `theme_member_rehomed` successor pointer
from one member leaving (it would read "absorbed/superseded by '<target>'" for a theme whose remaining members were
released) — the engine-drop block now reads the pass's `via: small_fading` changelog lines, writes `parent_theme` NULL
and a "#655 rule B … members released" note carrying tonight's count, and keeps the re-homing target as successor only
when re-homing emptied the home to 0 members (the same pointer the Step 4 cap drop writes for it with the toggle OFF).
Interaction with #491's live checks: a released name is outside the leave feeder (covered names only) and returns
through discovery, so P2 can pass on a judged "stay" while the name sits in no theme for a night, and a re-discovered
name can hit P3 via name inheritance — both reads should name it. Toggle
`theme_small_fading_retire` (`mi_safeguard_state` / env `THEME_SMALL_FADING_RETIRE_ENABLED`, `db.get_runtime_toggle`,
DEFAULT ON, read only on a night with a candidate; discoverable by `scripts/live_rules.py`); OFF = today's behaviour
exactly. A raised pass is audited (`theme_small_fading_retire_error`) and retires nothing that night.

**Change (E)**: `promote_shadow_themes` built `prior_rows` from the latest `mi_themes` row by name INCLUDING an
auto-retire tombstone (`tickers=[]`, stage `Retired`), so a cohort retired one night and re-promoted the next read as
"has a prior row ⇒ maintenance of a live theme" and the birth gate was never consulted — the `dedup_only` join arm could
not fire ('Defense & Space Systems Satellite Solutions' re-minted 10-02 over its live 'Aerospace Engine…' twin). The
prior-row read now carries `stage` (same single fetch) and `_first_crossing = prior is None or prior.stage == 'Retired'`.
`days_active` continuity through the tombstone is NOT part of the defect and is unchanged (the docstring of
`_resolve_promoted_theme_description` deliberately leaves the conviction counter unwindowed for a returning theme); the
"N new" count in the promote message keeps `prior is None`. A live prior is still maintenance, never gated.

**Anticipated effect**: ~10–15 weak 1–2-member Fading themes leave the board on the first live night (the 10-02 board
held 10 of them), then ~1–3 a night; G4 passes nightly; a small cohort that re-qualifies is re-discovered under a fresh
name rather than resuming its lineage (the 8.3% cost above). No money path: Fading themes carry no EP +10
(`ep_theme_belonging.THEME_BONUS_STAGES`), so no alert's score moves. On the promote lane, a re-minted duplicate over a
tombstone is held (`join`) in `dedup_only` instead of being written over its live twin.

**Reversion-flag**: NEW for B (a second, faster exit from Fading beside the 5-night rule; revert = toggle OFF, no
redeploy). BUG FIX for E (the gate's own "first crossing" definition, no new criterion).

**Status**: DEPLOYED 2026-10-04 (merge b09f82b9; server f5e27495, market-agent + execution), toggle `theme_small_fading_retire` ON; first live night Mon 10-05. Tests:
`tests/test_theme_small_fading_retire.py` (14: retire at 2 and at 1 member; a scored/elite pair never touched; ≥ 3 keep the grace; toggle OFF = old
behaviour, in the pass and through the real `run_theme_engine`; runs AFTER re-homing so a moved name is counted out; the
toggle is discoverable and defaults ON; a tombstone prior consults the gate and a `join` is held; a tombstone prior the
gate births keeps `days_active` continuity; a live prior is not consulted; + the review-fix pair: with the REAL
re-homing audit row present the B tombstone has no successor and a rule-B note, and a home re-homing emptied to 0 keeps
the re-homing target as successor). Verify-live and stopping rule: PLAN.md #655.

### 2026-10-03 — #491: the RE-HOMING PASS — a stock whose business changed can now LEAVE its legacy theme on the tape and JOIN the theme that matches its driver (detector change, +10 money-adjacent; toggle DEFAULT ON)

**Trigger**: his ruling 2026-08-04 — *"really this is a theme change for the stocks, not a similar theme merge … a
fundamental shift in this groups business"* — and his *"Rec on all"* 2026-10-03 on the proposal's decision table
(`docs/analysis/491_pivot_migration_proposal_2026-10-03.md` §4): **D1 build the pass (yes), D3 the
unjudgeable-home arm (yes), D2 the RS-free orphan reach (NO — themes form from strength; orphans rejoin when their
RS returns), D4 the general pass keeps Fading destinations / the re-homing pass never targets one, D5 first reading,
D6 the probe ran on prod.** Until tonight no verb let a covered member leave: the pivoted miners sat in a 2-stock
Fading theme they could not leave (CIFR, HUT) or in no theme at all.

**Evidence** (ONE cohort — stated plainly; the mechanism is general, the motivating case is not): the read-only
prod probe `scripts/probes/_491/pivot_probe.py` run 2026-10-03 ($0; output `scripts/probes/_491/pivot_probe_out.jsonl`,
summary `pivot_probe_summary.txt`) — **all 7 pivoted miners co-move with 'Emerging AI Compute & Cloud
Infrastructure Platforms' [Mainstream, 4 members] at 0.57–0.75 against the 0.35 bar (n = 7: CIFR 0.60, HUT 0.57,
IREN 0.68, WULF 0.73, CORZ 0.70, CLSK 0.60, APLD 0.75)**; CIFR/HUT's own 2-stock home reads `thin_basket`
(unjudgeable); CRWV, already in the AI theme, reads 0.82 to it and 0.78 to its next-best — the well-homed shape
that must never move. #655 G2's signed "misfiled" definition (own < 0.35, other ≥ 0.35 and ≥ own + 0.20) had a
3.4% baseline (20 of 589 memberships, 09-25 board). The 08-27 → 09-18 capture shows the churn the gap produced: the
8 names passed through 10 theme names (8 bitcoin/miner-named), the pivot theme itself living three lives in five
weeks. ⚠ The probe also showed the one case the judgement alone must hold: **HUT's best-tape theme is 'Electronics
Manufacturing Services (EMS) Providers' at 0.61, not the AI theme at 0.57** — the tape FILTERS, the judgement
DECIDES, and a miner landing in an EMS theme would be the failure to report (P2's WOULD-FAIL-IF below).

**What changed** (`agents/market_intelligence/theme_engine.py`, section "RE-HOMING PASS"; `db.py`; `state_alerts.py`):
- `_rehome_trigger` (the LEAVE trigger: G2's shape + the unjudgeable-home arm), `_rehome_baskets` /
  `_rehome_pair_tie` (pre-built baskets, parity-tested against `_comove_verdict`), `_rehome_candidates` (feeder i:
  covered members only — never an uncovered name), `_join_carry_candidates` + `_run_join_carry` (feeder iii at Step
  3a.5), `_rehome_through_funnel` (the verb), `_run_rehome_pass` (Step 2a.5 + the `theme_rehome_pass_ran`
  heartbeat), `_read_rehome_toggle`; constants `REHOME_G2_MARGIN` 0.20, `REHOME_PER_TARGET_CAP` 3,
  `REHOME_MAX_CANDIDATES` 18, `REHOME_REJUDGE_DAYS` 14, `REHOME_COOLDOWN_DAYS` 14, `REHOME_REASON_PREFIX` `rehome:`.
- `_assign_uncovered_to_themes` gained three kwargs (`rehome`, `per_theme_cap`, `rehome_state`) — for a re-homing
  candidate only: a Fading target is refused (`rehome_skipped_fading_target`), the per-theme cap is enforced on
  apply (`rehome_skipped_cap`), and an unreadable pair is refused with NO sector fallback
  (`rehome_skipped_unjudgeable`); `rehome_state` also records which candidates the model actually judged and
  which a wall refused, so the 14-day memory row is written only for judged-minus-refused. All three `None` = the
  pre-change funnel byte-for-byte (the nightly pool and the EP-time `judge_theme_fit` pass nothing).
  `_assignment_stock_line` renders a `_rehome_note` only when present — the prompt BODY and the theme list (a
  scoring input on the EP money path) are untouched.
- ⚠ **One change that reaches EVERY nightly assignment, not only re-homing**: the post-assignment validation call
  inside `_assign_uncovered_to_themes` now passes `thesis=theme.get("description")`. #368 (2026-08-04) made the
  validator thesis-aware at three callers and missed this fourth one; a new member was still judged against the
  theme NAME alone — the exact eviction class (7/27 WULF/CORZ) sitting on this feature's critical path, since a
  converted miner landing in the AI-compute theme reads "bitcoin miner" against that name. Enforcing the signed
  rule (classify: bug fix, not a criteria change); its effect on ordinary assignments — fewer same-run evictions
  of members whose current driver matches the thesis — is measured by the existing `ticker_revalidated_out` rows.
- `_successor_pointers_from_audit_rows` reads `theme_member_rehomed` move rows (`'<home>' -> '<target>'`) so an
  emptied home's Retired tombstone names where its members went; the engine-drop SQL IN list includes the event.
- `db.get_globally_banned_tickers` excludes `removal_reason LIKE 'rehome:%'`; new `db.get_recent_rehome_judged_tickers`
  (the 14-day re-judge memory) + `db.REHOME_JUDGED_EVENT`.
- `state_alerts.format_state_alerts`: a `🔁 Moved on the tape` section from `ticker_rehomed`, surfaced regardless of
  stage; a move into a paying theme reads *"— a paying theme: +10 on its next EP"*.

**Anticipated effect = the PRE-REGISTRATION (written before the first live run; measured against the 2026-10-03 probe
as BASELINE; positives and unintended in ONE table):**

| # | expectation | baseline (prod probe 2026-10-03) | confirms | WOULD-FAIL-IF / refutes |
|---|---|---|---|---|
| P1 | the verb acts | no verb; 0 moves ever; CIFR and HUT read OFFER tonight | ≥ 1 `theme_member_rehomed` row within 5 nightly runs | 0 rows in 5 runs while `theme_rehome_pass_ran` shows ≥ 1 candidate offered → read the `theme_rehome_judged` stay rows for why |
| P2 | the pivot pair resolves on the judgement, not the tape | CIFR 0.60 / HUT 0.57 to the AI theme; HUT 0.61 to an EMS theme | within 10 runs each of CIFR, HUT either sits in the AI theme or carries a `theme_rehome_judged` stay row with the model's reason | **a move INTO a theme whose thesis reads as the wrong business for the name** (the HUT → EMS 0.61 shape) — reported to him the same night; or a name still unresolved after 10 runs with no stay row |
| P3 | the re-mint churn stops | 10 theme names held the 8 names 08-27 → 09-18; 7 crypto-named ones held ≥ 2 of them | 0 new bitcoin/miner-named births holding ≥ 2 of the 8 over 15 trading days | ≥ 2 such births |
| P4 | misfiled share falls | #655 G2 = 3.4% (20 of 589, 09-25 board) | below 2% on ≥ 10 of 15 nights (`theme_correctness_check` rows) | unchanged or rising |
| U1 | 🔴 +10 exposure (money-adjacent) | 0 moved names; 5 of the 8 are not LISTED anywhere | every `ticker_rehomed` with `paying=true` is on the nightly themes message THAT night; the count of EP alerts whose HIGH depended on the +10 AND whose ticker was moved in the prior 14 days is **reported to him the same day, any count** | the line missing from the message on a paying-theme move |
| U2 | bounce-back | — | 0 re-admissions of a moved name into its old home inside 14 days | **WOULD-FAIL-IF: a `ticker_assigned` or `theme_sector_cap_absorbed` row puts a moved name back in its source inside the cooldown** |
| U3 | volume | **UNKNOWN — the probe read the 8 names, not the board**: 2 covered names fire tonight (CIFR, HUT); the 5 others are orphans D2 excludes. The FIRST night's `candidates_pre_cap` IS the baseline (the P1b precedent, stated the same way) | `candidates_pre_cap` in `theme_rehome_pass_ran` ≤ 15 a night | > 15 on any night → investigate before anything else (the offer cap is 18 and the PRE-cap count is recorded, so this can fail) |
| U4 | thrash | — | 0 names judged twice inside 14 days | **WOULD-FAIL-IF: two `theme_rehome_judged` rows for one name inside 14 days** |

**DONE-WHEN**: 15 trading days of `theme_rehome_pass_ran` rows; P1–P4 and U1–U4 read in ONE table against this one;
the eight names' homes written down against the 2026-10-03 probe. Verify-live is POSITIVE: the heartbeat row with
its pre-cap count every night, and P1's moved row.

**Reversion-flag**: NEW (the engine's first LEAVE verb; nothing it replaces). Revert = toggle `theme_rehome_pass`
OFF (instant, no redeploy — SQL in the top-level bullet); the funnel kwargs default to the pre-change path.

**Status**: DEPLOYED 2026-10-03 (both + execution; built on branch `491-rehome-pass`), toggle ON; first live check Mon 10-05 night. Deploy was TWO-STEP — `theme_engine.py`, `db.py`,
`state_alerts.py` all load in `apollo-execution` (`scripts/exec_loaded_modules.txt`) → **`both` + `execution`**;
verify-live = the first nightly `theme_rehome_pass_ran` row and P1 above (pending). Tests: `tests/test_theme_rehome_pass.py` (32) + one in
`tests/test_state_alerts_479.py`; mutations (strip line, cap check, cooldown write, Fading refusal, in-run
cooldown carry, judged-memory bookkeeping) each turn a named test red.

### 2026-10-03 — #580: a stored 0% breadth now counts as 0% in the breadth-decay rule (BUG FIX, money path)

**Trigger**: the #580 trim measurement (`docs/analysis/580_theme_trim_and_breadth_2026-09-30.md`) found the rule in
`_rescore_existing_theme` read the prior night's breadth as `(prev or 1.0) < 0.40`. A stored `0.0` — every member
below its 20-day average, the worst reading there is — is falsy in Python, became `1.0`, and the theme could never be
forced Fading. His yes 2026-09-30 ("aligned"); scheduled for Saturday 10-03.

**Evidence**: 2026-09-29 prod — 9 Mainstream themes at exactly 0% (Annuity-Focused Insurers, Canadian Big Banks,
Precious Metals Complex Rebound, …); 11 Accelerating/Mainstream themes that night had tonight's breadth < 0.40 AND a
prior stored 0.0, i.e. the rule's own condition met and suppressed. Their members kept the EP +10
(`ep_theme_belonging.THEME_BONUS_STAGES`). The stored breadth itself is correct (recomputed from daily closes, 114 of
115 rows exact). Replay of which themes fade and which EP alerts lose the +10: `scripts/probes/_580/replay_breadth_fix.py`
(read-only, run in the market container) — PENDING its run.

**Change**: the prior reading is tested explicitly — `prev is not None and prev < _BREADTH_DECAY_THRESHOLD`.
`None` (never measured) still does not count toward the two nights — byte-identical to before for every None and every
non-zero value; only an exact `0.0` changes meaning. Threshold (0.40), the two-night rule and everything else in the
stage logic untouched. Every other read of `pct_above_20sma` in this repo was checked for the same falsy-zero shape
(`briefing._conviction_suffix` / `_breadth_phrase`, the dashboard loader, the snapshot export, the regime's market-wide
breadth): all already test `is not None` or pass the value through — none changed.

**Anticipated effect**: a theme whose breadth sits below 40% for two nights with one of them at exactly 0% is forced
Fading on the second night (it was not). On 09-29 that is up to 11 paying-stage themes; their members stop receiving
the EP +10 the next morning unless they belong to another paying theme. A forced-Fading theme returns to Mainstream on
the first night its breadth is back at/above 40% (age ≥ 5 and score ≥ 50) — the RS rule is unchanged.

**Reversion-flag**: NEW (bug fix; the rule's intent — two nights below 40% → Fading — is unchanged since it shipped).

**Status**: DEPLOYED 2026-10-03 (both + execution, server 2c0dc512) after the prod replay (`scripts/probes/_580/replay_breadth_fix_2026-10-03*`: since 07-24 the fix fades 50 themes on 181 paying theme-days; one EP alert, ACN 10-01, loses the +10). Tests: `tests/test_580_breadth_decay.py` (0.0 fades — red on the old
code; None keeps today's behaviour; mutation-checked both ways).

### 2026-10-03 — #580: a theme is born WITH breadth on every birth path (money path: it is the decay rule's first prior reading)

**Trigger**: newborn themes carried NULL `pct_above_20sma` until their first rescore — 7 of 122 non-Retired rows on
2026-09-29, 420 since 08-01 (259 promote INSERTs, 151 engine births, 7 same-night retire + rediscovery — all births;
2 genuine no-data). Exactly the newest, hottest themes showed no breadth, and the decay rule had no prior reading the
next night. The first attempt (0c9660f2) was reverted (b51ea5b9) on review: an intraday `/promotetheme` read breadth
on an UNCHECKED `today`, and it acquired a second pool connection while holding one.

**Evidence**: the 09-30 null-breadth census (`scripts/probes/_580/_580_null_breadth_probe.py` + `.out.txt`): every
non-Retired NULL is a birth row except 2. Replay of the stage/EP effect: `scripts/probes/_580/replay_breadth_fix.py`
— PENDING its run.

**Change**:
- **ONE arithmetic** — `db.breadth_above_sma20(rows)`: share of member rows with `close > sma_20` among rows carrying
  both, rounded to 3; None when no row carries both. Byte-for-byte the SQL aggregate it replaced;
  `get_ticker_breadth_above_sma20` (the nightly rescore's call) now fetches the rows and applies it.
- **Engine births** (`_score_new_theme` — discovery and fat-theme split): the SAME call the rescore makes,
  `get_ticker_breadth_above_sma20(tickers, today)` on the engine's own date. A lookup failure stores NULL and never
  aborts the birth (all births share one `asyncio.gather`).
- **Promote births** (`promote_shadow_themes` nightly, `promote_candidate_by_name` = `/promotetheme`): `close, sma_20`
  ride on the RS query each path ALREADY runs, so breadth is read on the date `rs_avg` is read on — the #554
  completeness-checked `latest_complete_score_date_sql()` — on the held connection: no second query, no nested pool
  acquire, no unchecked `today`. Nightly: each cohort counts only its own members' rows. `_upsert_promoted_theme`
  takes `pct_above_20sma` as a REQUIRED keyword; a same-day re-write keeps a stored value when the new one is NULL
  (`COALESCE`).
- **`/teach` seed** (`db.seed_theme`): same — the completeness-checked date, the held connection.
- Retired rows (`_synthetic_retired_row`, the engine-drop `retire_rows`) stay NULL: they carry no members.

**⚠ Looks wrong, is right — an intraday `/promotetheme` on day D stores breadth from D−1** (the latest complete run)
on a row dated D. Tonight's engine run reads that row as the prior night (`get_active_themes` = latest row per name)
and computes tonight's from D, so the two-night decay rule sees D−1 and D: two genuine consecutive readings. Reading
`today` instead would have handed it either nothing or a one-stock stray (`score_single_ticker` writes on-demand rows
stamped with the calendar date).

**Anticipated effect**: no NULL breadth on any non-Retired theme except when no member has a 20-day average on the
date. A newborn born below 40% that is still below 40% on its first rescore is forced Fading that night (it was
spared: its prior was NULL = unknown). Newborns start Nascent, which pays no EP bonus, so the direct EP effect is on
themes that would otherwise have reached Accelerating soon after birth; the replay counts it.

**Reversion-flag**: NEW (the reverted first attempt never shipped).

**Status**: DEPLOYED 2026-10-03 (both + execution, server 2c0dc512); the replay would have filled 487 of 489 NULL birth rows. Tests: `tests/test_580_breadth_at_birth.py` (+ updated pins in
`tests/test_promotetheme.py`); 9 mutations (newborn key dropped, unchecked-`today` read, RS query without
`close/sma_20`, nested acquire, all-rows-per-cohort, COALESCE removed, `>=` vs `>`, 0.0-for-nothing, `/teach` on
`today`) each turn a named test red.

### 2026-10-02 — #693: "thinking off" is now really off on Sonnet 5.5, a decline says why, and two tools write their notes AFTER the answer

- **Defect:** on claude-sonnet-5-5 `thinking: {"type": "disabled"}` is a 400 whose text names the real off switch,
  `thinking: {"type": "between_tools"}`. `shared/llm_client.py` answered that 400 by DROPPING `thinking` and raising
  `max_tokens` (`thinking_headroom`) — so the four `THINKING_DISABLED` theme jobs (validation, narrative discovery,
  synthesis, containment/parent check) ran full adaptive thinking on 5.5 since 09-29: more output tokens billed, slower,
  no trade path touched.
- **Shipped (adapter):** a rejection that names `between_tools` is answered with `thinking: {"type": "between_tools"}`
  and `max_tokens` UNCHANGED (new rewrite `thinking_disabled_to_between_tools`, remembered per model, one
  `llm_request_rewrite_adopted` audit row). A rejection that does not name it (claude-opus-5-5, 09-23) keeps the drop +
  headroom. At `output_config.effort` xhigh/max the drop is used for that request (between_tools is a 400 there) — the
  cache still remembers what the model offers, so one xhigh request does not turn the drop on for everyone.
- **Shipped (refusals):** a refusal now says WHY — `stop_details.category` (`reasoning_extraction` = the prompt asks the
  model to write its reasoning into the answer; "no category" when absent) — in the adapter's error, in the log line for
  an un-rewritten request, and in the pre-adoption replay's `refused (<category>)`.
- **Shipped (two prompts):** the containment adjudicator (`adjudicate_theme_containment`, Sonnet) and the synthesis tool
  (`propose_emerging_cohorts`) required a scratchpad BEFORE the answer — the shape the 09-29 fix removed elsewhere. The
  notes (`analysis_scratchpad`, kept, brief) now come AFTER the verdict / cohorts in both the property order and
  `required`; the prompts say decide first, then add notes (`CONTAINMENT_ADJUDICATION_PROMPT_VERSION` v2). No reader
  consumed the field (the parent pass reads `verdict` and `reason`, synthesis reads `cohorts`).
- **Guard:** `tests/test_no_reasoning_first_prompts.py` now ALSO fails on a tool whose required scratchpad precedes its
  answer fields (the wording check missed both of these). Still scratchpad-first and listed with a reason: the MERGE
  adjudicator and ecosystem assignment (Haiku) and **`propose_ecosystem` (weekly ecosystem proposer, Sonnet tier) — found
  here, not changed; same fix when he wants it.**
- **Not measured yet:** the output-token saving. `scripts/probes/_693/measure_thinking_off.py` replays each job's latest
  captured request both ways on 5.5 (run in the market container; it prints its own worst-case cost first).

### 2026-09-30 — #580: every theme line shows its member count and breadth in plain words; the broken Δ is gone

- **Shown now** (`/themes`, HUD Themes button, theme-engine rerun, evening brief — one renderer,
  `briefing._breadth_phrase`): `RS 84 · 6 stocks · 67% above 20-day avg`. Breadth is the stored nightly
  `pct_above_20sma` (fraction of members above their own 20-day average, engine-written); missing breadth
  prints the member count only, never a number. Percent, not "3 of 5": the stored fraction's denominator is the
  members with a 20-day average on the engine's last run, which need not equal today's roster, so a "k of n"
  would be a made-up count.
- **Why it was always blank:** the scored dict built by `_compute_scored_themes` never carried `pct_above_20sma`
  (nor `days_active` / `consecutive_accelerating`), so `_conviction_suffix` always returned ''. The dict now
  carries breadth; the `d14 🔥×3 brd42%` shorthand is not used on theme lines (it stays for the raw-theme legacy
  section and the journal).
- **Δ removed** from the board line, flat list, compact scorecard and legacy scorecard. Rows are written ~17:03 ET,
  so all day `get_prior_theme_scores(today)` returned the rows being shown, and it subtracted the strong-only stored
  `rs_avg` from the all-member trimmed mean (unlike numbers): every Δ read ~0. No replacement built.
  `_compute_scored_themes` no longer emits `delta`; its `prior_scores` argument is kept (unused) so callers do not change.
- **Also:** Retired is excluded explicitly (43 historical Retired rows still carry tickers); ties sort by
  `(-comp, name)` so the order is stable and matches the dashboard.
- **The operator's dashboard** (portfolio-app2, Ecosystems view) ranks by the same rule and now shows the same
  wording; its one divergence (Retired dropped BEFORE latest-row-per-name, #214) is fixed there the same day.
- **Held on 09-29, SHIPPED 2026-10-03 (#580):** filling breadth at birth for newborn themes (7 of 122 were NULL on 09-29). It feeds the
  breadth-decay stage rule, so it goes with the 0%-counted-as-healthy fix on Saturday 10-03 after a replay (money
  path: stage → EP +10). The review of the first attempt also found it read an unchecked score date on an intraday
  `/promotetheme` and nested a second pool connection — both to fix then.
- **Ruled 2026-09-30:** the one-sided trim in `constants.trimmed_mean` stays (leaders light a theme up) —
  `docs/analysis/580_theme_trim_and_breadth_2026-09-30.md`.

### 2026-09-29 (evening) — theme jobs back on Sonnet 5.5: reasoning in thinking, reasons after the verdict (#689)

- **Change:** assignment (and the EP theme-fit check), discovery (and rename), and split lose their pre-verdict
  `analysis_scratchpad`. Short reasons now follow the verdict: `no_fit` [{ticker, reason ≤8 words}],
  `declined` [{tickers, reason ≤10 words}], `reason` (≤15 words). Thinking is ON for assignment, split and rename
  (off the #575 disabled list), with ceilings doubled to leave it room (8000 → 16000, 1750 → 3500 ×2). The
  `THEME_MODEL` pin to claude-sonnet-5 is cleared.
- **Why:** claude-sonnet-5-5 refuses prompts that make it write reasoning out (entry below). With the field gone,
  every job answers on 5.5 (assignment 15/15, EP fit 15/15, discovery 8/8, split 6/6, rename 3/3).
- **What changed in the answers** (`docs/analysis/689_sonnet55_theme_package_2026-09-29.md`): discovery found the same
  themes (5.5 declined one two-stock pair); assignment agreed on 2 of 3 batches; the EP fit check matches more
  (operator-reviewed, better).
- **The #486 recorder** keeps its `scratchpads` key; since this change it holds the `declined` lines.

### 2026-09-29 — BUG FIX: Sonnet 5.5 refuses prompts that make it write its reasoning out; theme stack restored

- **Defect:** the resolver moved the Sonnet tier to claude-sonnet-5-5 on 09-28. That model answers a prompt that tells it
  to write its reasoning into the answer ("Reason FIRST:", "Fill analysis_scratchpad FIRST", per-item reasoning in
  `analysis_scratchpad`) with stop_reason "refusal" and no output. 09-29: the assignment pass died at batch 1, 6 of 6
  parent checks failed, synthesis failed, and all 40 EP theme-fit checks fell back to list membership.
- **Measured on prod (claude-sonnet-5-5):** containment prompt refused 100% as written; reworded to "Brief notes:" it
  answered 5 of 5 with the same verdict as Sonnet 5. Stock assignment still refused 4 of 5 with the notes instruction
  reworded, and answered 5 of 5 with the `analysis_scratchpad` field removed; discovery 1 of 3 vs 4 of 4 the same way.
  Two adapter defects surfaced alongside: the thinking-off rejection's `between_tools` wording was not recognised, and
  structured output rejects `oneOf` (the split tool).
- **Shipped:** containment, synthesis and ecosystem prompts reworded as brief notes (they track the tier again);
  adapter recognises the new rejection wording and maps `oneOf` to `anyOf`; a refusal is logged as a refusal.
  `THEME_MODEL` (assignment, discovery, split, rename, validation) stays pinned to claude-sonnet-5 with its prompts
  unchanged — the assignment prompt is also the EP theme-fit check, so removing its reasoning field is his call.
- **Rule, gated:** no prompt string may tell the model to reason first (`tests/test_no_reasoning_first_prompts.py`).
  The model reasons in its own thinking; a field is worded as brief notes or dropped.

### 2026-09-28 — BUG FIX: the co-movement test could not price the assignment pool, so the sector label kept deciding cross-sector names

- **Defect:** the run's price context (`_comove_universe_for`, was inline) held leaders, velocity/turner pools, live
  theme members and clusters — but not the ASSIGNMENT POOL (RS-floor names and the #491 M2 seeded converts). Any
  candidate only there had no prices, was counted unjudgeable, and fell back to the sector test the operator signed
  to replace on 2026-09-13.
- **Measured on prod:** 8 `assignment_skipped_sector_outlier` rejections after the swap went live (09-15 → 09-28),
  including IREN 09-17 → 'Bitcoin Miners Pivoting to AI/HPC Data Center Hosting' and CIFR 09-21/09-28 → 'Bitcoin
  Mining Stocks Rotation Reversal'; recomputed with the engine's own `_comove_verdict`, CIFR co-moves with that theme
  at **0.875** (admit).
- **Fix:** the assignment pool joins the price universe. No bar, toggle or gate changed; enforcing the signed swap.
- **Exposure (as signed):** members of Accelerating/Mainstream themes get the +10 EP boost; tonight's affected themes
  are Nascent.
- **EXPECT:** from the next engine run, cross-sector candidates in the pool are judged on co-movement —
  `assignment_skipped_sector_outlier` rows only for names whose verdict is genuinely unjudgeable (no history / thin
  basket), and `assignment_comove_admitted_over_sector` rows for converts that co-move (CIFR-class). WOULD-FAIL-IF: a
  sector-outlier skip for a name that is in the assignment pool and has 60 sessions of prices.

### 2026-09-27 — #655: the operator's four signed correctness bars now score the board every night

**Trigger**: three probes measured whether the board's own stocks are grouped right and whether new
groups get named fast enough (`docs/analysis/655_theme_correctness_test_2026-09-27.md`); the
operator signed four grouping bars (G1-G4) and the step-2 naming-latency target the same day. This
entry wires that sign-off into a nightly scorer — see the top-level `#655` bullet above for the
bars, the design, and the reproduced anchor numbers. **What changed**: new module
`agents/market_intelligence/theme_correctness.py`; `scheduler.py::_post_nightly_audit_job` gained
one more try/except calling `run_theme_correctness_check`, right after the #327 population check;
`health_checks._DETECTOR_LIVENESS_TABLES` gained the row's own liveness entry. Nothing here changes
a threshold, a gate, or live theme state — it is a read-only nightly measurement, same class as
#327/#506 above.

### 2026-09-25 — #657 Shape A: the two REMOVAL sites now get the run's co-movement context (OPERATOR-SIGNED "Yes to both")

**Trigger**: his 2026-09-13 instruction when he split the membership-test change ("swap job 1 and
leave job 2") also filed a task to look into job 2 — *"file task to look into 2nd part and
eval/analysis"*. #657 (`docs/analysis/657_comove_removals_2026-09-25.md`) did that: measured, the
09-13 split created a LOOP — a name the tape admits at assignment is stripped by the sector-label
strips within days, because those two strips never saw the context the admission gate already
uses. Two independent verifiers re-ran the probe the same night and rejected the doc's original
recommendation (evict); the doc's §CORRECTED section is the one that governs. His ruling
2026-09-25: *"Yes to both"* — this entry is the Shape A half; the other half is the sector-cap
re-homing bug fix (the next entry, SR/ATO in a tanker theme).

**Evidence** (`docs/analysis/657_comove_removals_2026-09-25.md`, $0, read-only replay through the
live functions, byte-for-byte reproduced by both verifiers):
- **The loop**: 21 distinct cross-sector (stock, theme) pairs the tape admitted OVER the sector
  label since 2026-09-13; **16 of 21 were stripped again by the label as `sector_outlier` within
  7 days (observed 1-3)**; 9 of 21 were admitted at least twice and 3 (BAH, IRDM, VSAT) re-admitted
  twice or more, each bounce re-spending an assignment proposal and a validation for nothing.
- **Shape A's dry read, today's board (2026-09-24)**: 8 singleton-sector memberships exist (the
  only members either strip ever touches). Passing the run's `comove_ctx` to both strips would
  KEEP 7 of 8 (OKLO 0.90, LEU 0.84, MAS 0.68, PUBM 0.66, TNET 0.61, VSAT 0.49, WLTH 0.40 — all
  ≥ 0.35) and STRIP 1 of 8 (AGRO 0.09 — which the label strips anyway, so nothing is lost there).
  Shape A can never evict a same-sector member — the full-tape eviction rule ("Shape B", 52 of 608
  judgeable memberships below the bar today) is a different, larger, evidence-mixed question the
  doc leaves undecided (the one clean out-of-sample window splits 29 of 58 vs 29 of 58) and is
  **NOT** part of this change.

**What changed** (`agents/market_intelligence/theme_engine.py`):
- The nightly carry-forward strip call (`run_theme_engine`'s call to
  `_apply_carryforward_deterministic_filter`, just below where `comove_ctx` is built each run) now
  passes `comove_ctx=comove_ctx` instead of omitting it.
- The birth strip call (`_discover_new_themes_single`'s call to `_strip_sector_outliers`) now
  passes `comove_ctx=comove_ctx` — the parameter was already in scope (a no-op function argument
  since the 2026-09-13 change) but never forwarded.
- Both strip FUNCTIONS were unchanged — they have honoured `comove_ctx` since 2026-09-13 (see that
  entry); only their two production callers withheld it. `comove_ctx=None` (toggle off, or the
  nightly closes read failed) is the byte-identical pre-2026-09-25 path at both sites — verified by
  test, not just by the default argument.

**What did NOT change**: nothing else on the removal path. Same-sector members are never touched
by either strip (the sector-identity logic that gates which tickers are even candidates for
`_comove_verdict` — singleton sector, ≥3 members total — is untouched). No other removal arm
moved: the ban filter, the cooldown filter, the deal-pin arm (#671), Mon/Wed/Fri validation, the
min-survivor guard, the mass-eviction rename (#214). The ASSIGNMENT gate (2026-09-13) is untouched.
Shape B (evict any judgeable member below the bar, sector ignored) was **NOT** adopted — that
remains his open call, tracked in #657, not decided here. The stale SSoT sentence this entry
corrects: the "Membership test" summary bullet above said the two strips "accept the context but
are NOT passed it" — true from 09-13 to today, now updated to match the code.

**Anticipated effect**: the loop stops for singleton-sector members — the `assignment_comove_admitted_over_sector`
→ next-night `sector_outlier` bounce (measured 16 of 21 pairs since 09-13) should fall toward 0 for
singleton-sector pairs (a same-sector re-admit can still bounce for unrelated reasons — unaffected
by this change). ⚠ The carryforward strip writes an audit row only when it REMOVES something, so a
theme whose only change is keeping a singleton writes no row, and the birth strip writes none at all —
`comove_kept=` rows are NOT a usable verify signal (review 2026-09-25). Verify against #657's
DONE-WHEN instead: no `sector_outlier` strip of a member reading at or above the bar that night. **Exception, by construction, not a bug**:
a singleton in a 3-member theme gives leave-one-out only a 2-name basket — `thin_basket`,
`admit=None` — so it still falls to the label exactly as before (on today's board 24 themes have 3
judgeable members and 12 have 2). The verdict needs at least 3 OTHER members with enough overlapping
history, so the bounce ends only where the rest of the theme can be read.

**Reversion-flag**: REFINEMENT of the 2026-09-13 change (`docs/architecture/theme_engine.md`
2026-09-13 entry) — closes a gap that entry's own design section named as a risk ("Left alone they
would have turned the change into nightly churn") but the 09-13 SPLIT ruling deferred. Not a
reversal: job 1 (assignment) is untouched, and job 2 still uses the sector label for every
same-sector member — only the singleton-sector case moves.

**Status**: built; verify-live = #657's DONE-WHEN in PLAN.md (5 nightly runs with no `sector_outlier`
strip of a member at or above the bar that night, and an above-bar cross-sector member kept 3 nights
running). Tests:
`tests/test_theme_assign_comove.py` (4 new, through the real call sites — `run_theme_engine` and
`_discover_new_themes`/`_discover_new_themes_single`; the two context-present tests go red on the
pre-2026-09-25 wiring, the two no-context tests pin the unchanged path; 17 total in the file).

### 2026-10-09 — #655 (a): the sector cap KEEPS a theme that provably does not move with the group's top theme + BUG FIX: a capped theme was tested against itself

**Why.** The Pass-2 cap (`_SECTOR_KEYWORD_GROUPS`) groups by NAME keyword: 'gas' / 'crude' put E&P
producers and gas/electric utilities in the same `oil_gas` group as tanker shipping and refiners, then
absorbed or dropped everything past 2 themes — nightly churn (drop, re-mint, drop). Operator 2026-10-05
ruled "(a)" (a theme whose members the tape has judged and none co-moves with the top theme is its own
theme); **"yes" 2026-10-09 to build it plus the bug below.**

**Keep rule** (`_cap_keep_distinct`, called from `_admit_rehomed_members`; ported literally from the
replay `scripts/probes/_655a/replay.py`): when the cap would move a theme's members into the group's top
theme and **≥ 3 members were JUDGED** by the co-movement test (path `tape` — a reject counts; an
unjudgeable / cooldown / exclusion member does not — **a cooldown from the target COUNTS since the 2026-10-24 review
fix**, as a refusal on record; the #655 MOVE PATHS bullet at the top says why) **and none reached the 0.35 bar** (**since his 2026-12-09 "Yes": FEWER THAN HALF reached it** — `2 * admitted < judged`; then nothing moves, the passers included; the kept row's `passed` = the admitted count and `not_moved` names them. The 12-09 case: 'LNG Liquefaction & Export Infrastructure', 16 tape admits, 15 refused by the description check, ONE admitted — that one mover made it "absorbed", the source retired and 17 members were left with no theme; `cooldowns_per_day` 29 vs median 12; 13 of the 17 had no live theme after. $0 replay of every `theme_sector_cap_absorbed` row since 2026-10-24 (`scripts/probes/_anom_1209/q8.out`): 11 of 22 absorbs would have been kept instead — mostly aerospace/defense and oil & gas cohorts where 1–3 of 3–19 judged moved; 0 rows had the "one member already in the target" shape, which still merges) **and none already sits
in the top theme**, the theme is KEPT as its own theme that night. It takes no slot in the group's count
(appended after the top theme, so it is never a later capped theme's target), keeps its own roster, and
nothing is moved into the top theme. ONE audit row `theme_sector_cap_kept_distinct` per merge pass (two on a night a theme split re-runs the merge, so count DISTINCT themes per night, not rows) replaces the
`not_absorbed` row (`THEME_SECTOR_CAP_KEPT_DISTINCT`; detail: `source`, `group`, `target` (the same keys as the sibling cap rows), `judged`,
`passed` (0 before 2026-12-09), per-member verdicts; the summary has no `'a' -> 'b'` arrow, so no retire path reads it as a
successor). Anything else is unchanged: a theme where HALF OR MORE of the judged pass keeps the absorb path (before 2026-12-09: any passing member), **< 3 judged
or unjudgeable keeps today's drop**, no context fails closed as before, per-family biotech and the cap-0
drop are untouched, the group's kept themes and the cap order are unchanged.

**Replay (10 replayable nights 09-28..10-09; per-member results are recorded only since 09-25).** Of the
29 Pass-2 cap rows, the rule keeps **19** and keeps **0** with a passing member. (The pre-set bar —
"keep the three named churners on their churn nights" — was NOT met by the cap alone: their churn has two
more causes outside this rule, the earlier Pass-1.5 merge step and themes reaching the cap with only 2
members; both go to the 2–3-member scope.)

**Stated effect.** A keyword group (e.g. `oil_gas`, cap 2) can now hold MORE than its cap when the extra
themes provably do not move with its top theme (tape-judged, ≥ 3 members, none at the bar). The cap number
still limits themes that DO co-move; it no longer limits keyword coincidences.

**Bug (2026-10-07, `replay.out` § 2026-10-07).** 'Global Oil & Gas Producers and Refiners' was "absorbed"
into itself: all 19 members `thin_basket`, source == target. Root cause: discovery re-minted an existing
protected theme's NAME (`theme_discovered … (8 stocks)`); Pass 1's protect-strip (name-based) emptied the
newcomer (8 < 19 members) but left the empty shell in the list. The shell out-scored the group, took a cap
slot, and became the group's "top theme" (`next(f for f in final if group matches)` had no roster or
own-name guard), so the real 19-member namesake was capped and tested against an empty basket — and the
three themes capped after it were judged against the same empty shell. **Fix (Pass 2 only):** an
empty-roster theme holds NO slot (it is still passed through as before; the downstream below-minimum drop
removes it; one that lands past the cap is capped as today), and the top theme is the first kept group
member with a roster and a different name, so a capped theme is never its own target and the target is the
group's real kept top.

**Tests.** `tests/test_655a_sector_cap_keep.py`: kept at ≥ 3 judged / 0 passed (+ the audit row, no
`not_absorbed` row); exclusion members neither count nor block (a cooldown from the target counts as judged since 2026-10-24, `_cooldown_refused`); one passer → absorb path; < 3 judged,
unjudgeable and no-context → dropped as today; a member already in the top → not kept; a kept theme takes
no slot and later themes / cap order are unchanged; the 10-07 shape through the real Pass 1; an empty
shell is no target and no slot; a shell past the cap is capped as today. The kept and 10-07 tests are RED
on the pre-change branch; the "today's path" tests are regression guards (they pass before and after).

### 2026-09-25 — BUG FIX: the sector cap moved members into a theme they never passed the membership test for (SR / ATO in a tanker theme)

**Symptom (verified on prod).** 'Regulated Natural Gas Distribution Utilities' (SR, ATO) was retired on
2026-09-24 with `parent='(unknown)'` and both names appeared in 'Crude & Product Tanker Shipping' the
same night, reading 0.105 and 0.2665 against it (`ASSIGN_COMOVE_BAR` 0.35). No LLM judged the pair.

**Mechanism.** `_merge_overlapping_themes` Pass 2 (the keyword sector cap — `_SECTOR_KEYWORD_GROUPS`)
keeps the top N themes whose NAME matches a group and, in the int-cap branch, absorbed every further
match into the group's top theme by blind union: `top_theme["tickers"] = list(existing | extra)`. "gas"
put a utilities theme in `oil_gas`; the Mainstream tanker theme ("crude") held the top slot. No ticker
overlap was required (unlike Pass 1 and Pass 1.5, which fire only on shared members), no verdict, no
validator, and no audit row — which is also why the retire path had no successor pointer. Prod log line
`2026-09-24 21:08:30 … Theme merge (sector cap): 'Regulated Natural Gas Distribution Utilities' → 'Crude
& Product Tanker Shipping' (sector group 'oil_gas', 2 tickers absorbed)`. The prod file logs (eleven
rotations, from 2026-04-15) carry 470 such lines; the 203 absorbs since 04-30 that the replay can
reconstruct moved 1,783 members — 177 of 207 names two or more times (TALO 32×), because a strip or the
validator took most out within a day (834 of 1,559 departed arrivals lasted one day) and the next
night's cap put them back. It fed the #214 mass-flag rename three nights running this month, and on
09-25 fat-split the tanker theme (11 gas E&Ps in, 4 real tankers out to a child). Finding:
`docs/analysis/657_comove_removals_2026-09-25.md` § "Re-homing defect (fixed 2026-09-25)" — every
current membership that arrived this way, derived by `scripts/probes/_rehome_sector_cap.py` (45 on the
09-25 board; the fixed code rejects 29 of them at the branch, admits 16; EMBJ / RTX / AGRO, the
"untraceable" joins in #657's body, are among them).

**Fix (`_admit_rehomed_members`).** A member the cap would move must first pass: operator exclusion and
live validation cooldown for the target, then the tape (`_comove_verdict` against the target's current
members, bar 0.35). **A pair the tape cannot judge (no context / no history / thin basket) is NOT moved —
fail closed**; it returns to the pools and the normal assignment funnel can still admit it later through
the full test. With no context at all, the cap moves nothing. ⚠ Revised the same night after review: the
first cut sent unjudged pairs to `_validate_theme_membership`, which returns its input unchanged on any LLM
error (an outage re-created the blind union), and which judged and cooled down the TARGET's own members
and wrote per-name removal rows under the target's name that the #214 check reads as a mass eviction
(blocking the name for 30 days). `_merge_overlapping_themes` takes the run's `comove_ctx`,
`changelog`, `protected`, `cooldown_set`, `theme_exclusions` (both call sites in `run_theme_engine` pass
them; defaults None keep every other caller's signature). The cap's keep/absorb structure, the per-family
biotech branch, the cap-0 drop and every Pass-1/1.5 guard are unchanged. **2026-10-24 (#655 move paths):**
a member the tape ADMITS now also passes the description check before it moves (`_validate_theme_membership`
in its moved-stock mode — only the movers refusable, no eviction record under the target's name, fail-open
= the tape's admit); the two objections above were about UNJUDGED pairs and the target's own members, and
neither applies to that call.

**Audit + successor.** One row per absorb: `theme_sector_cap_absorbed` (≥ 1 admitted; summary
`Pass2: 'source' -> 'target': admitted k of n member(s) (sector group 'g')`, detail = every member's
path / reading / verdict as JSON; also written when a member already sits in the target, which is then its
successor) or `theme_sector_cap_not_absorbed` (none admitted and none already there; the source was
absorbed by nothing, so no successor, and its retire note says "dropped by the sector cap — no member
passed the membership test for 'target'"). The engine-drop retire lookup now reads both rows through the
pure `_successor_pointers_from_audit_rows`, so a cap-retired theme points at its successor instead of
`(unknown)`.

**Tests.** `tests/test_theme_sector_cap_rehome.py` reproduces the SR/ATO shape (three oil_gas-named
themes, disjoint rosters so only Pass 2 can move a member): the tape rejects SR/ATO and admits a
co-moving control; no context → nothing moves; an unjudgeable pair is not moved and never reaches the
validator (still true 2026-10-24 — since then a TAPE-ADMITTED member does reach it, in the validator's
moved-stock mode, as the #655 move-paths bullet describes; the test now pins that the validator sees
exactly the tape's admits); cooldown and exclusion hold; the audit row carries the successor pointer (also for a source
with a member already in the target); an all-rejected source has none. Observed RED on the pre-fix branch (`SR` in the tanker roster), green after.
`test_sector_cap_int_groups_unchanged` now patches the validator (admit-all) and locks the cap structure
alone.

**Not changed, stated.** Pass 1 (overlap ≥ 0.6 with ≥ 3 shared) and Pass 1.5 (≤ 3 members, ≤ 1 unique,
≥ 1 shared with the target) still union on overlap evidence without a per-member verdict; they are not
the zero-evidence path and were left alone — whether they should carry the same test is a separate
question for him. Deploy: `theme_engine.py` loads in `apollo-execution` too — two steps (`market-agent`
+ `execution`).

### 2026-09-20 — #661: the assignment LLM call has a SEAM — the EP money path no longer runs through the nightly batch driver (REFACTOR ONLY; old-vs-new replay byte-identical)

**Why**: `_propose_assignment_batch` — the nightly pass's multi-turn driver (advisor-consult loop,
truncation handling, batch-numbered telemetry) — had grown four bolt-on kwargs (`allow_advisor`,
`caller`, `audit_prefix`, `sink`) on 2026-09-13 so `judge_theme_fit` could reuse it. That put every
edit made for the NIGHTLY pass on the path that decides whether an EP alert gets its +10 and can
cross into HIGH. Safe as shipped (the forced tool made the advisor branch unreachable — dead code,
not a fork); the risk was the next edit. Found by the 2026-09-14 altitude review.

**What changed** (`theme_engine.py`, no prompt / bar / criterion / tool-schema change):
- The primitive is factored out and BOTH callers use it directly. `_assignment_body(stocks,
  cooldown_note, batch_note)` renders the prompt body ONE way; `_assignment_messages(prefix, body)`
  builds the cache-split opening turn; `_assignment_turn(client, messages, *, tools, tool_choice,
  caller)` makes ONE bounded call (same model, ceiling, `thinking=DISABLED`), meters it, and parses
  the result into `_AssignmentTurn.outcome` ∈ `proposed` / `truncated` / `silent_stop` / `consult`.
  `tools`, `tool_choice` and `caller` are REQUIRED keywords — there is no default a later edit could
  flip one caller onto the other's setting. No audit rows and no log lines live in the primitive.
- `_propose_assignment_batch(client, batch_stocks, shared_prefix, cooldown_note, advisor_state,
  batch_no, n_batches, pool_size)` is now the NIGHTLY wrapper: it appends the advisor paragraph
  (`_ASSIGNMENT_ADVISOR_NOTE`), offers both tools with `tool_choice=any`, loops on `consult`, and
  writes `assignment_llm_proposed` / `assignment_silent_stop` verbatim. **The four kwargs are gone.**
- `judge_theme_fit` calls `_assignment_turn` directly with the assign tool ALONE and FORCED
  (`_ASSIGN_TOOL_FORCED`), writes its own `ep_theme_fit_llm_proposed` / `ep_theme_fit_silent_stop`
  rows (same event names AND the same detail keys as before — batch 1/1, pool 1, advisor_calls 0 —
  so anything written against them since 09-13 keeps reading), and never enters the loop.

**The ONE input on which behaviour differs, stated rather than found**: a `consult_advisor` block
arriving on the EP path. Impossible live (the forced tool cannot produce it); the OLD code would
have entered the advisor loop there (the dead branch), the NEW code returns `FIT_FAILED` "no
verdict (consult)" with no Opus call and no second turn. That is the seam doing its job. The only
other visible difference is a LOG line: a truncated / silent EP call used to log the nightly's
"Theme assignment batch 1/1 TRUNCATED…" text and now logs "ep theme fit: TK — no verdict (…)".
Log lines are not audit rows and nothing reads them.

**Proof it is a pure refactor** — `scripts/probes/_661_assignment_seam_replay.py` (output:
`_661_assignment_seam_replay_out.txt`): the pre-seam `theme_engine.py` is read out of git
(`git show a25b6113:`) and exec'd beside the new one in ONE process; both are driven through the
REAL `_assign_uncovered_to_themes` and the REAL `judge_theme_fit` against identical scripted model
responses that walk every branch (advisor consult → propose with a cross-batch echo → direct
propose with a non-existent theme → truncated batch; silent stop → advisor budget exhausted;
six EP cases). Every `messages.create` kwargs (the prompt bytes incl. batch/cooldown notes and the
advisor paragraph, `tools`, `tool_choice`, model, ceiling, thinking, the advisor-turn follow-ups),
every cost-meter call, every audit row (type, summary, detail), the proposal list as applied
(changelog + remaining), and each EP verdict: **0 differing lines over 51 events**. A one-byte
prompt change shows as 8 differing lines, so the zero is not vacuous. ⚠ It proves the CODE turns
identical model output into identical requests and records; the raw model output of a real night
is not stored anywhere (only the proposals are), so the branches are scripted, not recorded. No
paid call.

**Tests** (`tests/test_ep_theme_fit.py` §4, each run RED against the mutation its docstring
names, then restored): the EP path never enters the batch driver · never reaches the advisor even
if the model asks (one turn, no Opus, no nightly row) · the four kwargs are gone · the primitive
has no defaults · the nightly loop still threads a consult through the primitive. The existing
forced-tool assertion was also driven RED by loosening the EP `tool_choice` to `any`.

### 2026-09-18 — #660: the market-adjusted correlation maths moved to its own module (PURE MOVE, verdicts byte-identical)

- **What**: `session_index`, `log_returns`, `excess_returns`, `usable` (was `_usable`), `_basket_mean`,
  `build_baskets`, `correlate`, `ThemeBasket` and the constants `BELONGING_LOOKBACK_SESSIONS` (60),
  `BELONGING_MIN_OVERLAP_SESSIONS` (30), `BELONGING_MIN_BASKET_MEMBERS` (3), `MARKET_TICKER`,
  `CALENDAR_DAYS_FOR_LOOKBACK` (100, was the private `_CALENDAR_DAYS_FOR_LOOKBACK`) now live in
  `agents/market_intelligence/market_adjusted_correlation.py`. `ep_theme_belonging.py` and this
  engine import it as a PEER; the lazy cross-imports inside `_load_comove_context` /
  `_comove_verdict` are gone, and nothing outside `ep_theme_belonging` reads a `_`-prefixed name of it.
- **Why**: the nightly engine depended on an EP-named module for generic maths, including a private
  constant (2026-09-14 altitude review). `correlation_engine.py` was NOT the home — its adjustment is
  a beta residual, this is SPY subtraction, and the 0.35 bars were measured on the subtraction.
- **What did NOT move**: `fetch_closes` (the `mi_daily_closes` read — I/O; `_load_comove_context`
  still calls `etb.fetch_closes`), both bars, the stage sets (`build_baskets` in the EP module keeps
  its `BELONGING_SHADOW_STAGES` default as a thin wrapper; the peer's `stages` is required).
- **No bar, threshold or criterion changed.** Evidence: the same harness run before and after over 7
  synthetic tapes (holes, thin history, flat closes, 2-member baskets, leave-one-out, no-SPY failure
  path) — 6,082 correlate / verdict / read values plus the context loader's fetch window and excess
  arrays, serialised byte-exactly, identical (commit message carries the checksums). Suite green with
  ONE test line changed (an import path: `etb._basket_mean` → `mac._basket_mean`).
- **Deploy**: `ep_theme_belonging` loads in `apollo-execution`, so the new module does too —
  `scripts/exec_loaded_modules.txt` regenerated; a deploy is `market-agent` + `execution` (#456 class).

### 2026-09-13 — THE MEMBERSHIP TEST ASKS THE TAPE: market-adjusted co-movement at 0.35 replaces the sector-identity test (OPERATOR-SIGNED, shipped ON, one-flag revertible)

> 🔒 **TWO RULES SIGNED 2026-09-14, AFTER the backtest — read these with the entry below; they are
> part of the change, not footnotes to it.**
>
> **RULE 1 — BATCH ORDER MUST NOT DECIDE MEMBERSHIP. The deferred, ordered second pass is
> DELIBERATE (operator 2026-09-14: *"keep it, and write it into the SSoT as a deliberate rule"*).**
> The apply-loop appends each admit to `theme["tickers"]` as it goes, so whether a proposal meets a
> judgeable basket depends on where the LLM's batching happened to put it. **This is not
> hypothetical: IREN on 2026-09-08 was proposed BEFORE BTDR in the same batch, was judged against
> CIFR+CORZ alone, could not be judged for want of members, fell through to the sector test — and
> was rejected. That is the headline case of this entire change, lost to batch order.** So a pair
> the tape cannot judge **ONLY** for `thin_basket` is deferred to a second pass after the run's
> other admits have landed, and that pass is ORDERED so the pairs the sector label would admit go
> first (they land regardless), giving the tape the largest basket the night allows.
> ⚠ **Fail-safe is unchanged:** a pair still thin on the second pass takes the sector test, exactly
> as before. Every other check re-runs on a deferred pair and is idempotent. **Only `thin_basket`
> defers** — a pair the tape judged and REJECTED is not given a second chance to pass, which would
> be shopping for a verdict.
> ⚠ It was originally added by the build agent beyond its instruction. It is signed now because it
> is right, not because it shipped — the reasoning above is the justification, and it belongs in the
> SSoT rather than in a code comment nobody re-reads.
>
> **RULE 2 — THE BAR STAYS SYMMETRIC, AND THE EXPECTATION MOVED INSTEAD (operator 2026-09-14:
> *"keep it as you signed; fix the expectation instead"*).** The swap was signed as a REPLACEMENT of
> the sector-identity test, so the tape decides both directions: it admits cross-sector pairs the
> label rejected **and** rejects same-sector pairs the label would have kept. Narrowing it to
> cross-sector pairs only would have made pre-registration P1 (*member count rises*) safe — and
> that was the wrong fix, because **P1 could not fail either way: a flat member count is produced
> identically by a change that works and one that does nothing.**
> **What changed is the instrument.** `comove_stats` counted `admitted_over_sector` and had **no
> mirror**, so the cost side of a symmetric test was invisible. It now also counts
> **`rejected_over_sector`** — pairs the label would have ADMITTED that the tape threw out — and
> both appear on the summary log line and in the `assignment_comove_summary` audit row.
> **P1 is retired and replaced by P1a/P1b** in `docs/analysis/cross_industry_themes_2026-09-13.md`:
> P1a = `admitted_over_sector` ≥ 1 per trading week (the change does something); P1b =
> `rejected_over_sector` ≤ `admitted_over_sector` over 15 days (it does not cost more than it buys).
> ⚠ **`rejected_over_sector` has NO historical baseline — it was never instrumented.** The first 15
> days ARE the baseline, and that is stated rather than papered over. If P1b fails, narrowing the
> test to cross-sector pairs returns to him as a real decision backed by a number.


**Trigger**: the operator's question 2026-09-13 — *"can a theme span more than one sector? I lean
yes, but we should verify"* — answered in `docs/analysis/cross_industry_themes_2026-09-13.md` (3 of
3 measurement angles survived adversarial refutation), then his sign-off on the bar, the
admit/reject case table and the money-path exposure (*"I thought I already signed it, you asked me
earlier"*). The case that named it: **IREN** excluded from `Emerging Bitcoin Miners Diversifying
into AI/HPC Hosting` — the theme named after his own #491 concept — solely because
`mi_stock_scores` files IREN as Financial Services and CIFR/CORZ/BTDR as Technology, while IREN
co-moves with them at 0.70–0.83 (as tightly as they do with each other).

**What was wrong (REVERSAL — the prior reasoning, and why it was wrong)**: the sector-outlier
post-filter was introduced 2026-03-16 (commit `0dd09144`: *"stricter discovery prompt requires 3+
tickers, genuine industry fit, sector outlier post-filter"*) as a PROXY for "genuine industry
fit", copied to the assignment gate (telemetry added 2026-05-08, `66476697`, #46) and to the
nightly carryforward strip 2026-05-15 (`3f0233ea`). Its premise: *a name whose top-level sector
differs from every other member does not belong to the group.* Measured, the premise is false —
not incomplete, false: the names the label ADMITS co-move with their themes at 0.65 and the names it
REJECTS at 0.61 (analysis, 389/83 pairs), 0.58 vs 0.65 in this replay (504/98 pairs); a random
board stock sits ≈0.05. The label was testing the data vendor's filing cabinet (MSTR "Technology"
among "Financial Services" peers, CMC "Industrials" among "Basic Materials" steel, PACS
"Healthcare" among "Real Estate" nursing REITs, converting miners split three ways), not the
tape. And its real cost was starvation, not coherence: 29 of 46 strip events left a theme under
the 3-member floor.

**What changed** (`theme_engine.py`, section "MEMBERSHIP TEST"):
- **`ASSIGN_COMOVE_BAR = 0.35`** — its own constant (registered in
  `scripts/gate_provenance_registry.py`), with the derivation and the PER-PAIR warning at the
  definition: the same number used to pick the BEST of ~119 themes admits nonsense (Dominion Energy
  matched a fracking theme at 0.45); here the LLM has already nominated one pair and the test
  judges that pair. `ep_theme_belonging.BELONGING_CORR_BAR` carries the same value for that other
  use and the two are free to diverge.
- **The maths is `ep_theme_belonging`'s** — `fetch_closes`, `session_index`, `log_returns`,
  `excess_returns`, `build_baskets`, `correlate` — imported, so the EP scan and the nightly engine
  cannot disagree about what "co-moves" means. *[2026-09-18, #660: the maths now lives in
  `market_adjusted_correlation.py`, a peer both modules import; only `fetch_closes` (the closes
  READ) stays in `ep_theme_belonging`. See the 2026-09-18 entry.]* Its `prepare_basket_context` was NOT reused: it
  builds baskets only for `BELONGING_SHADOW_STAGES` (assignment offers Fading themes too) and its
  module cache is the EP scan's own cost lever. `_load_comove_context` builds the nightly context
  from the same primitives: ONE read of members ∪ RS leaders ∪ velocity ∪ turners ∪ cluster names
  ∪ SPY, strictly before the run date (the fetch asks `< run date` and `session_index` re-applies
  it).
- **Three sites, one rule.** Assignment (`_assign_uncovered_to_themes`): where the tape can judge,
  it decides the pair and supersedes the whole sector block, keyword/description fallbacks
  included (they exist only because the label was blind); where it cannot, `_sector_identity_gate`
  — today's block extracted verbatim — decides. Birth strip and carryforward strip: a
  singleton-sector member is kept when it co-moves ≥ bar with the rest (leave-one-out), stripped
  when it does not, stripped as before when unjudgeable. **The strips had to move with the gate**:
  the analysis called them secondary because relaxing them ALONE changes nothing — true — but once
  assignment admits IREN on night 1, the carryforward strip removes it on night 2 before the LLM
  sees the board. Left alone they would have turned the change into nightly churn.
- **Fail direction, explicit**: no history, fewer than 30 overlapping sessions, a basket with
  fewer than 3 members that have history, a failed closes read, toggle off → TODAY's sector test at
  that site, byte-for-byte (`comove_ctx=None` IS that branch). Never a silent admit. ⚠ The sector-cap
  re-home (2026-09-25) is the one site with no sector fallback: an unjudged pair is simply not moved. Consequence,
  stated: a 3-member theme can be JOINED (basket 3) but a 3-member theme with a singleton cannot
  KEEP it via the strip (leave-one-out basket 2) — today's behaviour by construction; the guards
  are shared with the EP scan and were not forked to change it.
- **Two passes per run** (the one design decision beyond the instruction): the apply-loop appends
  admits to `theme["tickers"]` as it goes, so whether a proposal to a 2-member theme meets a
  3-member basket depended on where the LLM's batches put it. IREN on 2026-09-08 was listed BEFORE
  BTDR in the same batch, met CIFR+CORZ alone, could not be judged, and the label rejected the
  headline case. A pair thin only for want of members is deferred to a second pass after the run's
  other admits land, ordered sector-admit first (they land whether or not the tape can see them);
  a pair still thin then takes the sector test. Every other check re-runs on the deferred pair and
  is idempotent.
- **Toggle `theme_assign_comove`** — reversion only, DEFAULT ON (`db.get_runtime_toggle`:
  `mi_safeguard_state` row > env `THEME_ASSIGN_COMOVE_ENABLED` > default true; fail-open to the
  default on a read error — a grade-quality toggle, not capital). OFF = the pre-change engine at all
  three sites. Revert, no redeploy, ~60s cache lag: `INSERT INTO mi_safeguard_state (safeguard,
  account_mode, state, last_transition_at, updated_at) VALUES ('theme_assign_comove', 'global',
  'off', NOW(), NOW()) ON CONFLICT (safeguard, account_mode) DO UPDATE SET state = EXCLUDED.state,
  updated_at = NOW();` Nothing in the code writes that row.
- **Audit**: `assignment_comove_admitted_over_sector` and `assignment_skipped_comove_below_bar`
  (both carry `corr`, `overlap_sessions`, `basket_n`, `bar` and the SECTOR COUNTERFACTUAL — the
  pre-registration's P4 is readable from prod without a new instrument),
  `assignment_comove_summary` once per run (judged / admitted / admitted-over-sector / rejected /
  unjudgeable — the POSITIVE observable verify-live reads), `theme_comove_context_failed` when the
  read fails; the carryforward aggregate row gains `comove_kept=[…]` / `comove_below_bar=[…]`.
- The assignment PROMPT is unchanged and carries NO sector rule (*"Only assign if the stock's
  business CLEARLY matches the theme's thesis"*) — the gate was the binding constraint, not the
  prompt; U3 (the model has never been told cross-sector is allowed) stays a live-weeks question.

**Evidence** — `docs/analysis/assignment_comove_backtest_2026-09-13.md`, $0, the LIVE
`_comove_verdict` replayed over the last 60 trading days (2026-06-17 → 09-11, 60 nightly runs, 710
proposed pairs), each pair judged on the sessions strictly before its own night against the members
assignment saw (prior row − that night's strip + earlier admits, two passes as built):
- 602 of 710 pairs judgeable; 108 fall to the sector test (88 thin basket, 5 no history, 15 no
  prior row).
- **Admitted now, sector rejected: 88 of 98** judgeable sector-rejections (90%). **Rejected now,
  sector admitted: 95 of 504** judgeable sector-admissions (19%) — 75 of them had survived LLM
  validation and sat on the board that night.
- **IREN → the miners theme, 2026-09-08: ADMITTED at 0.83** over 60 sessions against 3 members
  (via the second pass — BTDR lands first).
- Named checks: MSTR 0.78–0.88 admit, CMC 0.76 admit, GPN 0.63–0.73 admit (15 nights), ECO →
  Hormuz 0.20 reject; ECO → the tanker themes 0.58–0.81 ADMIT (the analysis listed that add-back as
  legitimate — its −0.11 was a ±10-session read on the Hormuz theme); AGX 0.59 admit on 09-10 vs
  0.33 reject on the 09-11 board — sits at the bar. OTTR and SEDG were not sector-rejected inside
  the window.
- Returning names: **14 of 19** candidates clear the bar (4 refused: MAX 0.35, AGX 0.33, FIVE
  0.29, WLTH 0.24; 1 unjudgeable). The analysis's "26" was a rule-OFF count from 06-01 and included
  themes retired since (the miners theme) and an empty theme; 9 of the 11 names in its board table
  reappear here.
- Board 2026-09-11: 119 themes, mean members 6.03 → 6.15, ≤5-member share **70% → 66%** (83 → 79
  of 119) with the add-backs alone; **5.85 and 70% again** once the members the tape would have
  refused at assignment are removed too (a counterfactual — deploying does NOT remove them; the
  strip re-tests singleton-sector members only). **P1 may REFUTE under the symmetric bar**: 95
  refusals vs 88 admits over the window means the member count is more likely to fall than rise
  over weeks; narrowing the tape to cross-sector pairs only would remove that risk — ⚖ his call,
  not pre-decided. Likewise U1 only pre-registered the increase: same-sector refusals mean fewer
  FUTURE +10 carriers.
- Tightness across the 9 changed themes **0.53 → 0.55** (7 tighter, 2 looser); the matched random
  same-sector control lands at **0.48** — the returning names behave like members, random names do
  not. PACS is the one add the control beats (158 of 300 draws).
- Money path (U1): stocks carrying the +10 bonus **178 → 182** (ASC, ECO, BAH, PACS land in
  Accelerating themes) — the pre-registration said ~183.
- Starvation (P2): strips that left a theme under 3 members **27 → 19 of 44**; the tape keeps 27
  of the 58 singleton-sector members stripped in the window.

**Not pre-registered, found by the replay**: the bar is SYMMETRIC and the pre-registration modelled
only add-backs. The larger flow in pair-count is the refusals: 95 sector-admitted pairs the tape
rejects — HOOD → Wealth Management (−0.01, 0.01), ORCL → AI enterprise analytics (0.04), PYPL →
consumer fintech (0.08), MSFT (0.30), BOX (−0.17), ROKU (−0.03) — thematically plausible names that
do not move with their basket over 60 sessions. That is what "the tape decides" means; it is
reported here so the shape is his to keep or narrow (e.g. tape decides cross-sector pairs only),
⚖ not pre-decided.

**Anticipated effect**: ~1.5 cross-sector admits and ~1.5 same-sector refusals per night (88 and
95 over 60 nights); `assignment_skipped_sector_outlier` falls to the unjudgeable residue (~2 a
night); the ≤5-member share drifts under 70% over weeks if P1 holds; boosted-stock count stays under
190 if his EP prediction holds.

**Reversion-flag**: REVERSAL of the 2026-03-16 sector-outlier post-filter (`0dd09144`) and its
2026-05-15 carryforward copy (`3f0233ea`) — why the prior reasoning was wrong: above.

**Status**: shipped, awaiting field validation — measured against the pre-registration rows
P1–P4 / U1–U5 in `docs/analysis/cross_industry_themes_2026-09-13.md` (15+ trading days for the
drift rows). Tests: `tests/test_theme_assign_comove.py` (13, through the real functions).

### 2026-09-12 — #651: the judge's named groups are captured, and the read that turns them into "how late is the engine" is built — NOT yet run

**Themes touch no money; shipped full.** New: `judge_named_themes.py` (Haiku extraction over
`judge_rationale`, nightly `judge_named_themes_extract` 18:20 ET, table `mi_judge_named_themes`,
the recurrence + lead-time read), `scripts/judge_named_themes_651.py`, role
`JUDGE_NAMED_THEMES_MODEL` (sonnet tier since 2027-01-01), ceiling `judge_named_themes`, shadow-writer registration.
No judge prompt/call-path change; not on the alert path. Tests:
`tests/test_651_judge_named_themes.py` (26). Finding:
`docs/analysis/651_judge_named_themes_2026-09-12.md` — the paid pass (~$0.07) could not be run
from the build card (no prod route), so the lateness number is still owed; the doc carries the
command. Section: "Judge-named theme capture (#651)" above.

### 2026-09-09 — #486: the naming lag, read — two cluster artifacts killed at the source, the recorder made truthful, cluster members rendered like every other pool

**Themes touch no money; shipped full (operator working rule). Rule sentences unchanged — the
disposition is the criterion and did not move.** Evidence: the two 09-08 recorder rows
(`/tmp`-captured once), `mi_correlation_clusters` + `mi_themes` for 09-08, and the local frozen
history (`scripts/probes/_step3_clusters.tsv`, `_step1_themes.tsv`, `_step2_closes.tsv`, 06-01 →
09-04). Tests: `tests/test_correlation_engine_artifacts_486.py`,
`tests/test_theme_cluster_rendering_486.py`, `tests/test_theme_discovery_shown_declined.py`.

- **The recall-mode "inversion" (0 of 12 taken vs the nightly's 3) is sequencing, not a
  permissive-mode bug.** The shadow runs ~8 min after `run_theme_engine` has persisted its births
  and reads them back through `get_active_themes()`; it is told not to re-create existing themes,
  so it (correctly) did not; the recorder credited "taken" only against a run's OWN proposals, so
  the three clusters the nightly had just named read as declined — 8 + 3 = the 11 reported.
  Fixed in the instrument (the `already_named` class), not by re-sequencing the shadow.
- **The two "strong but declined" clusters were not misses.** Tankers (RS 92): the nightly named
  them that night — *Crude Oil, Product & LPG Tanker Shipping* → live *Oil & Product Tanker
  Shipping*, score 75. Precious-metals miners (RS 89, 33 names): 31 of 33 already sat in five
  themes (Gold & Precious Metals Miners Rotation, Silver-Focused Primary Miners, Latin American
  Silver & Gold, Royalty & Streaming, Miners Velocity Breakout) — a correct decline, and a
  fragmentation problem, not a naming one. Every other 09-08 decline was RS 18-51 and/or already
  held (healthcare REITs 5/6, shopping REITs 6/7).
- **The real miss class, from the history (06-01 → 09-04, 859 stored cluster-days):** of 145
  RS ≥ 70 clusters only 23% were ≥ 50% inside a theme; 70 cluster-days were strong AND < 25%
  covered; 41 of those were industry-coherent (14 distinct groups) and **only 6 got a theme within
  10 sessions**. Hotel REITs (APLE/DRH/HST/RLJ/SHO, RS 90-94, 6 nights), self-storage
  (CUBE/EXR/NSA/PSA, RS 76-78), shopping REITs, Canadian banks, European banks, security software,
  life-science tools and industrial machinery were **never named**; trucking (RS 89-94) took 18
  sessions, airlines 17, refiners two months. The other 29 were mixed-industry coincidences
  (ABT/ATAI/CDNA/MAN, INCY/IQV/ITRI/KNSA — the momentum factor the SPY residual does not remove),
  which the model declined correctly. **Why the coherent ones were declined is NOT established** —
  homebuilders (RS 22) and CRE brokers were named from bare tickers the same night Canadian banks
  were not; the scratchpad now captured is what answers it. **And naming is not the whole lag:**
  the 09-01 tankers cluster was named 09-02 and auto-retired 09-03 (*"dropped during
  merge/absorption (no successor found)"*), then re-named 09-08; the 08-13 refiners were named
  08-18 and absorbed into a 36-name E&P blob by 08-20. That churn is #555's territory.
- **Shipped (A) at the source** — share-class collapse + cash-like floor in the cluster engine
  (parameters above). GOOG×4 had held a slot 25 consecutive nights and became a live theme once
  (*Alphabet (Google) Platform Re-Rating*, 08-03 → 08-12). The cash-like floor is an ADDITION
  beyond the card's ask, justified by the 09-08 rows (Cluster F, corr 0.92, five takeover
  targets). `member_rs` attached in memory.
- **Shipped (B) the instrument** — `already_named` class with `covered_share`/`covered_by`, and the
  model's per-batch `analysis_scratchpad` stashed on the run-level `advisor_state` and written to
  the row (bounded 2,000 chars × 12). Tomorrow's row can say why.
- **Shipped (C) parity rendering** — cluster members now carry RS / sector / description and an
  `[in: theme]` tag, strongest cluster first, top-12 described + tail; descriptions ensured for
  cluster members at both call sites. Framed as parity, not as the fix for the miss class above.
- **Deliberately NOT changed:** the three disposition sentences and the precision/recall text;
  `THEME_RS_MIN` and the fact that the cluster path has **no RS floor** (homebuilders at RS 22 and
  CRE brokers at RS 32 went live 09-08 while every pool is floored at 50 — changing that is a
  criterion, operator's call); `_dedup_against_themes` (its single-theme-50% rule is why the
  fully-fragmented miners block keeps passing — a merge signal, #555); the merge/retire passes;
  the shadow's run order.
- **Operator forks (each one line, decide after one night of scratchpads):** (1) should a cluster
  need avg RS ≥ 50 like every pool, or is a low-RS coherent cluster a valid rotation seed? (2) do
  sector-rotation groups (REITs / banks / trucking at RS 90+) count as themes under the north
  star, or only catalyst cohorts? Rec: read the 09-09/09-10 scratchpads first.
- **Verify-live (09-10):** `mi_correlation_clusters` for 09-09 holds NO GOOG cluster and no
  BWMN/HZO/VREX cluster; `apollo-market` logs show `collapsed 1 share-class group(s)` and
  `dropped N cash-like series`; the 09-09 `theme_discovery_shown_declined` rows carry
  `already_named=` in the summary and non-empty `scratchpads`; discovery cache_read stays non-zero.

### 2026-09-08 — seed-story vs active-theme matcher: calibrated on 25 labelled seeds, NOT shipped

**No behaviour change.** Recorded so the read is not redone from the same mistaken evidence
(CHANGE_PROCESS rule 7 — the open question lives here, not in a ticket).

- **The rule (operator-approved)**: before parking a lone name as a Lane-2 seed, test its story
  against the ACTIVE themes; on a match, join instead of seeding. Its calibration was the ship
  condition: must fire on seeds that later joined a theme which already existed, must not fire on
  seeds that never joined anything. A rule that cannot separate labelled cases does not go live on
  a detection path.
- **The evidence did not hold** (`scripts/probes/_lane2_seed_story_match_sweep.py`, read-only, $0,
  25 seeds 2026-08-10 → 09-03, joins measured against the live `mi_themes` board because the
  evidence's four "existing themes" are live themes, not Lane-2 narratives). Of the five named
  misses: **BRUN and BLSH** joined themes born AFTER they were parked (08-13, 08-19) — not
  catchable. **HOOD and OMER were already members** of their pre-existing theme on the night they
  were parked (board rows written 21:07 and 21:09 UTC; the lane-2 decision 21:11 and 21:12) — a
  membership fact, not a story-matching one; HOOD had sat in *Wealth Management & Retail
  Brokerage Platforms* since at least 08-21, OMER in *Specialty Pharmaceutical Commercialization*
  since its 08-03 birth. MRNA likewise was on the 08-19 board before its decision. That leaves
  **CBRS (08-17) as the ONE genuine case** (theme born 08-13, CBRS not yet a member, joined
  08-18). "12 later joined, median lag 1 day" is a next-snapshot artefact: 3 were already in, 2
  (NESR, LPTH) were promoted by step 5d (`source='shadow_promoted'`) AFTER the lane-2 decision
  (+2.5 min and +62 ms), 7 truly joined later.
  Against the `active` parameter itself (the Lane-2 roster, 0-7 narratives on those nights) the
  strict must-fire set is EMPTY.
- **The sweep** (IDF-weighted distinctive-token overlap, story vs name+thesis; token floor
  0/1.5/2.5/3.5 × threshold 0.15/0.25/0.35/0.50): the only settings that fire on CBRS and HOOD
  (threshold 0.15) fire on **18 of 25 seeds, including 8 of the 13 that never joined**; every
  stricter setting misses both. No threshold can rescue it: CBRS's real theme ranks **10th of 94**
  on its board (0.20, below a storage-theme hit at 0.29 on `ai/data/infrastructure`), HOOD's ranks
  **9th of 118** (0.10, on `crypto/market`). What fired was catalyst boilerplate — `beat`,
  `guidance`, `raised`, `award`, `contract` — the catalyst-type words `_LANE2_NARRATIVE_RULES`
  forbids as themes. The operator's specific worry did not materialise: the never-joined biotech
  seeds (CGEM, ARGX, SLN, ABCL, AMLX) never paired with an oncology theme on Phase/oncology tokens
  (best 0.19, AMLX on `data/readout`).
- **What WAS found**: the seed hygiene reads only the lane's own roster (architecture bullet
  above). A check against the PRIOR-day live board (race-free — the same-night board can land
  after the decision, as NESR/LPTH show) is exact, needs no threshold, and would have consumed
  exactly HOOD and OMER. It has no write path (Lane 2 cannot add a member to `mi_themes`) — "join"
  can only mean *consume the seed and record it as covered*. Two measured costs: HOOD's
  prediction-market story would be absorbed by a 20-name, yields-driven brokerage cluster (a
  sector, not a theme), and OMER's seed demonstrably fed the 08-14 five-member Lane-2 birth the
  next night — a conversion the check would have prevented. **Operator decision, not taken here.**
- **Reversion-flag**: NEW (nothing changed). **Status**: tested and NOT shipped — a decision, not a
  pending deploy; re-run the probe when the labelled set has grown
  (`lane2_seed_birth_calibration`, data_gated_reviews.yaml).

### 2026-09-07 — discovery now records what it was SHOWN and what it DECLINED (#486)

**Shadow recorder. No behaviour change** — nothing about which themes are born, named, scored or
retired moves. Added because a measured question could not be asked of history at all.

- **What forced it.** `docs/analysis/step3_theme_runway_2026-09-07.md`: the engine names a group a
  median **30 sessions (~6 weeks) after its first signal**, and **140 of 398 themes (35%) had at
  least half their founders sitting in a stored correlation cluster a median 26 sessions before
  birth, unnamed**. `_discover_new_themes` is **already passed `correlation_clusters`** — so those
  groups were in front of the model and it declined them. **Naming is the lag, not detection.**
- **Why nothing could explain it.** The `theme_discovery_llm_call` audit row carries only token
  counts (`stop=tool_use out_tok=… iter=…`), and `mi_theme_candidates_shadow` records what WAS
  proposed — never what was shown or skipped. There was no record of a decline anywhere.
- **What now happens.** `_log_discovery_shown_and_declined` writes ONE `mi_audit_log` row per
  discovery run, event type **`theme_discovery_shown_declined`**: the tickers shown per pool
  (uncovered / velocity / turner / elite), the tickers claimed by proposed themes, the difference,
  and every correlation cluster split into **taken** (all members claimed), **partial**, and
  **declined** (not one member reached a theme — the class step 3 measured), each declined cluster
  carrying its hash, members, mean correlation and average RS.
- **Where.** `theme_engine.py`, called at **both** return paths of `_discover_new_themes` (the
  single-call fast path and the batched path) so a batched run is not silently unrecorded.
- **Safety.** The row is written after the result already exists and cannot alter it; the body is
  wrapped and `log_audit_event` swallows besides, so a failing recorder cannot break discovery.
  Frozen by `tests/test_theme_discovery_shown_declined.py`, including the case where the audit
  write itself raises.
- **Not yet answered:** *why* the model declines. This row is the instrument; the reading comes
  after it has run. Any change to the naming rule is a detection criterion — CHANGE_PROCESS,
  operator sign-off, and this file in the same commit.


### 2026-09-02 — a theme rename no longer discards the operator's rulings (#601)

Found 2026-08-26 reviewing the same night's #214 rename deploy. Themes touch no money, so
this ships full (no shadow arm). Behaviour spec in the **#601** bullet at the top of this file.

- **Defect**: both operator-ruling tables are keyed on the theme's NAME. `get_operator_protected_set`
  matched an EXACT `(ticker, theme_name)` pair — after a rename the ruling could never match again,
  deterministically. `mi_theme_exclusions` used a word-overlap net that survives rewordings but not
  the broadening renames #214 performs. Newly reachable: before #214, canonicalisation reverted almost
  every rename, which incidentally kept names stable; #214 is the first mechanism that KEEPS a new
  name. Losing the shield is worse than it sounds — it runs BEFORE the mass-eviction judgment, so an
  unshielded name goes back into `to_remove` uncounted and is stripped through the ordinary path.
- **Fix**: persisted rename lineage (`mi_theme_renames`, written by `_save_themes`) + both loaders
  expand rulings across it. The in-memory `renamed_from` flag was the only rename record the
  validator could see, and it dies with the run.
- **Reversion-flag**: NEW (first persisted theme-identity record). Revert = stop expanding in the two
  loaders; the table and its writer are inert on their own. No detection criterion, threshold or
  safeguard touched.
- **Direction / risk**: ruling-PRESERVING only. It can keep a member the operator ruled in, or strip
  one he ruled out, under a name the theme acquired later — never the reverse. A ruling now reaches a
  name it could not before; that is the operator's authority being honoured, not new behaviour.
- **Not exposed today** (prod, read-only 2026-08-26): the only protected pair is SIMO + SNDK in
  `AI Memory & Storage`; the two exclusions are CAR and ECOR on unrelated themes. Renames that fired
  between 08-28 and the deploy exist only as audit rows + tombstones and are NOT in the new table —
  backfill, if any are found, is one operator-run INSERT per `theme_renamed_on_mass_flag` row.
- **Verify-live** (first nightly run after deploy): `mi_theme_renames` exists (empty is fine); the
  next `theme_renamed_on_mass_flag` night writes ONE row with `mechanism='mass_flag_rename'`; the
  following Mon/Wed/Fri run logs `#601: operator protection ... (rename lineage)` for any protected
  pair under the old name. Deploy gate `[5h/7]`-adjacent: `preflight_db_updates.py` prepares the
  writer at deploy.

### 2026-08-26 — a too-narrow theme NAME is renamed, not paid for by evicting the members (three fixes)

Operator: *"fix it"* on all three findings in `docs/analysis/theme_mass_eviction_2026-08-26.md`.
Themes touch no money, so these ship full rather than shadow-first. **No EP threshold, score
weight or admission rule was touched** — `ep_rubric.SCORE_WEIGHTS` / `SHORTLIST_WEIGHTS` and
`ep_detector` are byte-unchanged.

**FIX 1 — rename on the mass-eviction signature (`#214`).** Full behaviour spec in the bullet
at the top of this file (naming-path reuse, caller scoping, ordering, loop cap, identity,
refusal paths). The short version: 17 of 24 removals on 08-26 were ONE theme whose name had
gone narrower than its cluster, we deleted the members to fit the name, and the same energy
block had already done this twice in the preceding ten days under two other names.

- **Reversion-flag**: NEW (first mechanism that renames a live theme on a validation signal).
  Revert = stop passing `mass_flag_out` from `_rescore_existing_theme`; the helpers
  (`_apply_mass_flag_rename`, `_rename_theme_to_fit_cluster`, `_recently_renamed_on_mass_flag`,
  `_name_is_live`) go inert and the strip returns exactly as before. The
  `_canonicalize_theme_names` carve-out and the `_save_themes` counter fallback are both
  no-ops when nothing carries `renamed_from`.
- **Cost**: one bounded Sonnet call per firing (~3 per 10 days at the observed rate), against
  a ~$4-6/day stack. It REPLACES no existing call — the validation call still happens.
- **Direction / risk**: strictly member-PRESERVING. It can only keep members that today would
  be evicted, never remove one. Consequence to know: a member kept in an Accelerating or
  Mainstream theme keeps the R4 +10 in-theme bonus it would otherwise have lost, so the fix
  can raise a future EP score relative to today's behaviour. That is the mechanism working as
  designed (membership is the input; the weight is untouched), not a scoring change. Tonight's
  actual case is inert on that axis — `Oil Refining & Marketing` is Nascent, and the bonus set
  only reads Accelerating/Mainstream. The accepted cost is the opposite one: a theme that was
  genuinely holding wrong members now gets a broader name instead of a cleanup, bounded by the
  breadth rule in the naming prompt and by the loop cap.
- **Verify-live** (next Mon/Wed/Fri engine run, 17:00 ET): the mismatch is already re-armed on
  the 46-member cohort for **Fri 2026-08-28**. Expect a `theme_renamed_on_mass_flag` audit row
  instead of a burst of `ticker_revalidated_out` + `validation_cooldown_triggered` rows; ZERO
  new `mi_validation_cooldowns` rows for that theme; an explicit `stage='Retired'` tombstone
  for the old name carrying `parent_theme` = the new name; the new name's `mi_themes` row
  carrying the OLD name's `days_active` (NOT 1); and — the one that proves the carve-out held —
  the new name still present the FOLLOWING run, with no `theme_renamed_for_continuity` row
  moving it back.
  ⚠ **A non-firing on Friday is NOT a failed fix.** The cohort is now 46 members and majority
  UPSTREAM producers, so the signature needs **>=23 of 46** flagged. If validation instead flags
  the 7 remaining refiners (7/46), `_is_mass_eviction` correctly does NOT fire, those 7 strip and
  get cooldowns exactly as before, and nothing renames — the signature working as scoped, not the
  mechanism failing. Read the `validation_mass_removal_name_suspect` row (or its absence) first.

**FIX 2 — `theme_count_active` counted NAMES, not themes.** The metric was
`COUNT(DISTINCT name)` over a 7-day window: it never took the latest row per name, so renamed,
merged-away and retired themes kept counting for 7 more days. It now mirrors
`db.get_active_themes` exactly (latest row per name FIRST, then drop Retired) — the same fix
`get_active_themes` made for itself on 2026-06-09 (#214 RETIRED-GAP) and this metric never got.

- **Measured on prod, read-only, before → after**: **2026-08-26: 166 → 104.** Also 08-25
  163 → 106, 08-24 160 → 104, 08-21 159 → 114, 08-19 141 → 113, 08-17 130 → 94, 08-06 124 → 92.
  The old metric read as CLIMBING through the week (159 → 166) while the real theme count FELL
  114 → 104. It fired L2 on four of the last six nights on that artifact. The corrected metric
  is also anchor-stable: across the 08-27 UTC rollover the old query moved 166 → 152 while the
  corrected one stayed 104 both sides.
- **The `CURRENT_DATE` (UTC) anchor is deliberately NOT changed.** `get_active_themes` uses the
  same bare `CURRENT_DATE`; ET-anchoring only the metric would put it on a different day from
  the reader it reports on. The 08-26 analysis noted the ET/UTC discrepancy — it is real, and it
  belongs to `get_active_themes`, not here.
- **Expect ONE L2 fire on the step down** (166 → 104 is a material level shift). The existing
  machinery covers the persistence: `_persistent_l2_downgrade` + `_recent_window_stable`
  (#352 fix-2) exist for exactly this class and downgrade a settled shift to L3 after the
  transition night, so it does not become a nightly nag while the 30d baseline catches up.
- The **drill query** was fixed the same way — the old one (`GROUP BY name, stage` over every
  row) reproduced the metric's own bug, so an operator drilling into the alarm was handed the
  artifact rather than the set.
- **Reversion-flag**: REFINEMENT of an existing metric definition. Revert = restore the
  `COUNT(DISTINCT name)` query.

**FIX 3 — "rising" now looks at the shape, not just the two endpoints.** `_rs_rising` was
`hist[0] > hist[-1]`. Second clause added: `hist[0] >= min(hist[1:-1])`. Behaviour spec in the
member-pruning bullet above; `health_checks._rs_rising_mirror` moved in lockstep (byte-parity
pinned).

- **Evidence, $0** — read-only prod capture (one pass), `mi_themes` 2026-03-19..2026-08-26
  (5,878 rows / 113 board-days) + `rs_composite` for every themed ticker;
  replay `scripts/probes/_rs_rising_shape_replay_2026-08-26.py`, output
  `_rs_rising_shape_replay_out.txt`. Scored the #368/#531 way: peak RS >= 50 within 10 sessions.
- **BOTH DIRECTIONS, on 645 de-duplicated prune-candidate episodes** (one row per contiguous
  candidate run, so one episode is not counted on every day it persists):
  | | held | held recovery | stops holding | those recover at | newly holds |
  |---|---|---|---|---|---|
  | current (endpoint) | 238 | 52% | — | — | — |
  | **shipped (interior floor)** | **226** | **53%** | **12** | **17%** | **0** |
  The true-hold is intact (52% → 53%) and the names it stops holding are the collapse class
  (17% recovery, vs the 52% base rate). **IREN + APLD 2026-07-22 — the verified ignitions this
  hold was built for — are still held.** BLDR, BRUN (`[12.2, 70.7, 71.6, 66.4, 36.6, 5.3]`) and
  MPWR are correctly rejected.
- ⚠ **FOUR BROADER SHAPE TESTS WERE MEASURED AND REJECTED, and this is the finding worth
  keeping**: OLS slope over the window, slope + above-median, recent-half vs older-half mean,
  and today-vs-median-of-earlier. Every one of them BROKE the true-hold — the names each
  stopped holding recovered at **41-58%**, at or above the held population's own base rate,
  while the extra names they admitted recovered at **29-35%**, well below it. The obvious
  "measure the trajectory properly" fix (OLS slope) is **net-harmful on this data**. Only a
  clause that can *narrow* the hold and nothing else survives — which is why the shipped test is
  a conjunction on top of the old one and provably admits nothing new.
- **Honest scope**: five of the six utilities in the 08-26 analysis (SO, EXC, AEP, ATO, FE) are
  genuinely higher than they were over a 6-session window and **still read rising** after this
  fix. The analysis's own gloss on them — "DOWN over the last 3 sessions" — is a shorter,
  different question. This fix targets the collapse class the analysis proved (BLDR); it does
  not, and should not, reject chop that is really up.
- **EP exposure, counted not estimated**: a stricter hold prunes more, and a pruned member of an
  Accelerating/Mainstream theme loses the +10 bonus. Over 1,191 candidate-day evaluations across
  113 board-days, exactly **2** newly-pruned members sat in an Accelerating or Mainstream theme
  (JOBY 2026-03-20, Accelerating — went on to die; MPWR 2026-08-20, Mainstream, no forward
  window yet). Bounded and tiny; stated so the operator can rule on it rather than discover it.
- **Classification**: BUG FIX inside an already-signed criterion, not a criterion change — the
  SSoT states the intent as "a member whose RS is RISING over the window", and `hist[0] >
  hist[-1]` is a defective implementation of that sentence (the same constant was already
  misread once, on 2026-08-04). The N>=10 both-directions backtest is attached anyway because it
  was free.
- **Reversion-flag**: REFINEMENT of #368's F3 rising-recovery hold. Revert = drop the second
  clause in `_rs_rising` AND in `_rs_rising_mirror` (the parity test forces both).

**Deploy scope: `both`.** `shared/output_ceilings.py` + `shared/llm_thinking.py` gained the
`theme_rename` caller, and `shared/` is owned by both services per the CLAUDE.md ownership map —
a `market-agent`-only deploy would ship the theme_engine call site without its ceiling entry and
`max_tokens_for` raises `KeyError` by design on an unregistered caller.

**Tests**: `tests/test_theme_rename_on_mass_flag.py` (31), `tests/test_rs_rising_shape.py` (9),
`tests/test_theme_count_active_metric.py` (8), plus the BLDR/BRUN/SO samples added to
`tests/test_theme_quality_check.py`'s mirror-parity pin and the `theme_rename` caller added to
`tests/test_llm_thinking.py`'s two classification pins. Each fix mutation-proven separately
(FIX 1 in six places: validator branch, canonicalize carve-out, loop cap, counter carry-forward,
tombstone successor, and the `renamed_from` key on a rescore return branch — the #471 lesson,
since pinning the fallback line does not prove the key REACHES it; verified by trace that the
only rebuilding transform on the rescore->save path, `_strip_sector_outliers`, spreads). Suite: 6394 passed / 7 skipped (baseline 6346).

### 2026-08-18 — discovery batch cap tightened 37→22 (headroom, not a re-raise)

- **Trigger**: the #543 live truncation alarm fired for `theme_discovery` — 1 of 22 calls
  at-cap on 08-18, after 7 clean days on the 08-10 batching fix (max output 5.6K-6.7K,
  well under the 8000 cap on every prior day). Call volume was ~2x the typical 4-11/day.
  Ceiling was NOT raised — `shared/output_ceilings.py` still forbids it for this class.
- **Diagnosis**: the 08-10 derivation sized the batch cap (37) to sit at ~88% of the
  8000 ceiling in the worst case it could measure at the time. The 08-18 truncation is a
  CENSORED sample — true output ≥ 8000, i.e. ≥ 216 tok/stock at N=37 — above every one of
  the 5 clean-day observations (152-182 tok/stock) and above the 190 tok/stock the 08-10
  fix designed for. More calls in a day means more draws from the same per-batch output
  distribution, and 08-18 drew further into its tail than any clean day had reached.
- **Fix**: `_DISCOVERY_LLM_BATCH_STOCKS` 37 → 22 (full arithmetic + the 6-day data table
  at the constant's definition in `theme_engine.py`). Re-derived the same way as 08-10:
  censored floor (8000/37) × the same 1.5x tail-allowance ratio ÷ 0.90 near-ceiling target.
- **Cost**: batches per night rise ~1.7x (37/22) for the same candidate pool — more calls,
  more repeated existing-themes-block input tokens; total OUTPUT tokens stay ≈ flat (set
  mainly by the pool size, not the chunking — mirrors how the 08-10 entry hedged this same
  claim for its own batching change; per-call fixed overhead now amortizes over fewer
  stocks, so the true number is a shade above flat, inside the 1.5x tail-allowance slack).
  Input is priced well below output on sonnet-5, so this is a small dollar cost against the
  truncation it prevents.
- **Residual risk raised by this change**: the 08-10 entry already flagged that a
  CROSS-sector catalyst cohort can straddle a batch boundary and fail to form (sector-sort +
  cluster atoms minimize but do not eliminate it). Smaller batches mean ~1.7x more boundaries
  per run, so that residual risk rises by roughly the same factor. Narrower than a
  truncation (costs one cohort, not the whole call) but worth having stated, not just cost
  and headroom.
- **theme_assignment**: checked against the same question same day. Could not query prod
  `api_usage` this session (no DB access available) — left UNCHANGED for lack of data, not
  because it's known to be fine. Needs a PLAN.md line + fresh data before the next time
  this class of alert fires for it (operator call — not filed here).
- **Tests**: `tests/test_theme_batching.py` — new pure-partition coverage (bound / full
  coverage / order-preservation on `_partition_discovery_pools`) plus the existing
  batch-count and derivation-gate tests updated for cap 22; mutation-proven.

### 2026-08-10 — output-bounded batching: the four theme LLM callers can no longer out-write their ceilings

- **Trigger**: the #543 ceilings (raised 4000→8000 on 08-07) pegged AGAIN — 08-10 live:
  theme_assignment 3/3 at 8000, theme_split 2/2 at 1750, theme_discovery 5/6 at 8000,
  narrative_theme_discovery 1/2 at 1500 — and the nightly digest showed **three consecutive
  engine nights with zero successful assignments** (the 08-07 `tool_choice="any"` fix changed
  the failure's shape from silent-stop to zero-proposals without restoring the component).
  The 08-07 note said it plainly: if at-cap% does not fall at 8000, the cap was never the
  constraint. It was not. No ceiling was raised in this change.
- **Root causes are NOT one shape** (measured per caller, prod `api_usage` × `mi_audit_log`):
  - **theme_assignment**: output is LINEAR in the candidate pool (the scratchpad contract is
    one line per ticker; measured fit on the 16 untruncated sonnet-4-6 calls:
    `output ≈ 274 + 73.4 × pool`). #534 D2 (operator-signed 08-05) widened the pool 75-97 →
    341-373 overnight → demand far beyond ANY ceiling. Every call since 07-18 was censored
    at-cap; there is NO untruncated sonnet-5 assignment sample.
  - **theme_discovery**: same class — output scales with the merged candidate population
    (uncovered + velocity + turners + elite; 63 rendered stocks on 08-10). Only untruncated
    sonnet-5 sample: a forced report at 7375 tokens ≈ 117/stock; its censored siblings prove
    ≥ 127/stock on the same pool.
  - **theme_split**: NOT an unbounded input (one theme, ~2.1K input tokens). The open-ended
    scratchpad let a more verbose model blow the 1750 cap, and the truncated response parsed
    as `propose_split` with `split` missing → logged **"Sonnet found theme already coherent"**
    — an affirmative lie, twice on 08-10.
  - **narrative_theme_discovery** (Lane-2): NOT the alert count. The raw-JSON TEXT transport
    let sonnet-5 spend ~1000 output tokens/call on freeform deliberation around a ~300-token
    JSON payload (sonnet-4-6: ~32 tok/alert, max completed 355 on 11 alerts; sonnet-5:
    completed 1312 of 1500 on a FIVE-alert night, sibling truncated mid-string →
    "Unterminated string" parse failure → 0 narrative themes).
- **Fixes (bound the output by construction — chunk the input, or remove the freeform channel)**:
  - **Assignment batching**: the pool is chunked into batches of ≤ `_ASSIGN_LLM_BATCH_SIZE`
    (= 18; derivation at the constant: worst-case fit + max residual × the 3.5x measured
    freeform model-growth ≤ 0.90 × 8000). Every batch sees the FULL theme list (input-side,
    costs no output) — a stock's best home is never "in another batch". The shared
    intro+theme-list prefix carries a `cache_control` breakpoint so batches 2..N read it at
    the cached rate. Proposals are validated against the batch that carried the stock
    (cross-batch echoes can neither duplicate nor steal an assignment); the validate/apply
    stage runs ONCE over the union, unchanged. The advisor budget (`_MAX_ADVISOR_CALLS`)
    stays RUN-level, shared across batches. An API failure mid-run applies the batches
    already collected instead of dropping them.
  - **Discovery batching**: `_discover_new_themes` is now a driver over
    `_discover_new_themes_single`; ≤ `_DISCOVERY_LLM_BATCH_STOCKS` (= 37; derivation at the
    constant) rendered stocks per call, full existing-themes context in every call, run-level
    advisor budget. Partitioning (`_partition_discovery_pools`, pure): correlation-cluster
    members are atomic (a statistical cluster is never split across calls, and its cluster
    block travels with it); a ticker in two pools keeps both renderings in one batch; atoms
    are sector-sorted so batch boundaries fall between sectors. **Residual risk, stated**: a
    CROSS-sector catalyst cohort (the HBM-maker + equipment-co case) can still straddle a
    batch boundary and fail to form; sector-sort + cluster atoms minimize but do not
    eliminate this. Same-named themes from two batches merge by ticker union. Both callers
    (live engine + `run_theme_discovery_shadow`) route through the driver unchanged.
  - **Split**: terse scratchpad contract (per candidate SUB-GROUP, never per stock — the
    proven 6/25 discovery recipe), `tool_choice="any"` (pre-tool prose can't eat the budget;
    the advisor path survives because `consult_advisor` is a tool), and a truncated response
    now returns no-split WITHOUT the `fat_theme_no_split` "already coherent" audit row.
    No batching — a coherence judgment cannot be chunked, and its input is already bounded.
  - **Lane-2**: converted to a FORCED tool call (`report_narrative_themes` schema; both v1
    and v2reg paths; prompt text byte-unchanged). The deliberation channel no longer exists,
    so demand returns to the measured ~32-48 tok/alert band (even a 28-alert night fits
    0.9 × 1500). The alert list is deliberately NOT chunked — TODAY+TODAY pairing is the
    lane's core signal and the population has never exceeded 11; a truncation now RAISES into
    the shared fail-open (a FAILED night, never "0 themes").
- **Truncation is never silent**: every `stop_reason='max_tokens'` already fires #543's live
  alarm (spend_tracker → `llm_truncation_live` audit row + Telegram) — REUSED, no second
  mechanism. What changed at the callers: a truncated response is a FAILED call — assignment
  skips the batch (stocks stay uncovered; no `assignment_llm_proposed` "proposed 0" row),
  discovery discards the partial and re-forces once (then returns [] loudly), split refuses
  to read the cut as a decline, Lane-2 raises. Note: a night where EVERY assignment batch
  truncates writes no `assignment_llm_proposed` rows at all, so the 3-night barren-streak
  check reads it as not-run — the live truncation alarm (same night, Telegram) is the signal
  for that case.
- **Tests**: `tests/test_theme_batching.py` (16) + 2 in `tests/test_lane2_grouping_v2.py`;
  each mutation-proven (break the load-bearing line → red → revert). Derivation-gate tests
  fail if either batch constant is bumped past what the measurements support.
- **Cost** (sonnet-5 standard $3/$15 per MTok; tonight's populations): assignment goes from
  1 call (~26K in / 8K out, producing NOTHING, $0.20/run) to ~21 batches ≈ $1.9/run at the
  373-stock pool — output-dominated (~117K generated); the cache_control prefix holds the
  input share to ~$0.13 (vs ~$0.55 uncached). Discovery ≈ flat (total output ≈ demand either
  way; themes-block input duplicated per batch ≈ +$0.05/night). Split + Lane-2 FALL (shorter
  outputs, ≈ −$0.04). Net ≈ **+$1.7/night ≈ +$50/month at the widened #534-D2 pool**
  (+$1.15/night during the sonnet-5 intro pricing through 08-31) — the price of the pool the
  operator signed on 08-05 actually being processed; the pre-batching spend bought zero
  assignments for three straight nights.

### 2026-08-09 — #530 shadow_v2 re-mint no longer overwrites an unchanged thesis with fresh generic text

- **Trigger**: PLAN #530, filed alongside #529 — "the shadow_v2 re-mint overwrites a correct
  theme thesis with generic crypto-beta text." #530's own note flagged that birth-gate Phase 1
  (2026-07-27, `theme_birth_gate`) MIGHT already retire this path — checked first, and it does
  NOT: prod's `theme_birth_gate` safeguard row is `state='observe'` today, and even at `mode='on'`
  the gate only retires the shadow_v2 DISCOVERY stream + strips it from the auto-promote
  allowlist for FIRST-time births; re-promotions of an existing live theme are explicit
  "maintenance" that bypasses the gate on all three modes (`promote_shadow_themes`'s own
  docstring). The defect lives one level lower, in the write path itself — and stays there even
  once the gate ships `on`: `narrative_cogap` and `rs_slope_synthesis` remain on the allowlist at
  `on` (only `shadow_v2` leaves it) and both re-promote through the SAME
  `_upsert_promoted_theme` write. So the birth gate was never going to cover this defect at any
  mode — not a timing gap that `on` eventually closes, a structural one this fix is the only
  closure for.
- **Reproduction** (code read + a regression test against the real function — a description
  reading was explicitly disallowed by the task): `theme_engine._upsert_promoted_theme`'s SQL is
  `ON CONFLICT (theme_date, name) DO UPDATE SET ... description = EXCLUDED.description ...` —
  `EXCLUDED.description` is always `thesis or desc_fallback`, i.e. whatever `promote_shadow_themes`
  or the operator's `/promotetheme` passes THIS call, with zero comparison to the description
  already on the board. `tests/test_promotetheme.py::test_530_unchanged_cohort_preserves_
  specific_thesis_on_remint` reproduces this directly: a same-ticker-set shadow_v2 re-proposal
  with generic text overwrote a specific stored thesis before the fix (confirmed RED via
  `git stash` isolating the fix commit, test file kept) — GREEN after.
  ⚠ **What prod does NOT show, stated so nobody re-derives it and reports it as observed**: a
  120-day replay of `mi_themes WHERE source='shadow_promoted'` (read-only, ssh) found ZERO rows
  where the SAME name + SAME ticker set got a DIFFERENT description on a later shadow-promote —
  the mechanism is real and provably fires (per the test above) but has not been CAUGHT firing
  via this exact path in that window; most shadow-promoted cohorts either write byte-identical
  text on repeat (`'AI Data Center Infrastructure Buildout'`, 08-04→08-07, three promotes,
  identical description every time) or get superseded by the LIVE lane the very next day (the
  crypto-miner lineage itself: `source='shadow_promoted'` only once, 07-17, then `source='live'`
  from 07-20 on). The description CHURN actually visible in prod for the crypto lineage — the
  text flipping between correlation-only and catalyst-specific phrasing across `theme_date` rows,
  Jun–Aug — is the LIVE lane's own daily re-synthesis (`_save_themes` / Lane-1 discovery), a
  separate, larger, explicitly out-of-scope mechanism (see Scope below) that `_canonicalize_
  theme_names`'s own docstring already names ("Sonnet's theme discovery generates new descriptive
  names every run"). So this fix hardens a latent path proven by direct test, not one caught
  in the act via `shadow_promoted` rows specifically — Monday's verify-live is written as a
  negative check for exactly this reason (below).
- **Fix**: new pure helper `theme_engine._resolve_promoted_theme_description` — the ONE decision
  point both `promote_shadow_themes` and `promote_candidate_by_name` now call before invoking
  the shared `_upsert_promoted_theme` write. Rule: **ticker-set EXACTLY unchanged from the last
  known TICKER-BEARING `mi_themes` row for that name ⇒ preserve that row's description; any
  ticker addition/removal ⇒ allow the fresh thesis through.** No specificity scoring, no numeric
  threshold — a threshold was proposed, shipped, and reverted earlier the same day this line was
  written; this rule needs no number because it mirrors an EXISTING precedent in this file's own
  code: `_canonicalize_theme_names` (#59, 2026-05-11) already solved the identical churn problem
  for the theme NAME by freezing on exact ticker-set match. This closes the same gap for the
  DESCRIPTION field.
- **Bug found and fixed on review, before ship: the lookup must SKIP auto-retire tombstones.**
  Every explicit Retired-row write in this file (`_synthetic_retired_row`, the engine-drop
  `retire_rows` in `run_theme_engine`) hardcodes `"tickers": []`. A naive "compare against the
  immediately-prior row" lookup would see that tombstone — `set() != set(tonight's cohort)` —
  and refuse to preserve whenever a retire-by-absorption tombstone sits directly ahead of a
  re-promote. **Measured, not estimated** (query in the commit; joins each `shadow_promoted`
  row to the most recent PRIOR row for that name carrying a non-empty ticker set, any
  distance back): **17 of the 93 `shadow_promoted` rows in the 120-day window have such a
  row, all of them within 14 days** (median gap 2 days, range 1–11) — that is the population
  this fix protects. The query returns only the ANCESTOR's date, not what sits between it and
  tonight, so whether a Retired tombstone specifically occupies that gap is NOT separately
  confirmed here (a short gap is also consistent with a quiet weekend with no row at all); what
  IS confirmed is that the immediately-prior row is frequently NOT the cohort row, which is the
  only fact the fix's correctness depends on. Fix: `promote_shadow_themes` /
  `promote_candidate_by_name` now run a SEPARATE query (`AND cardinality(tickers) > 0`, batched
  for the nightly path — not N+1) that
  skips tombstones and returns the most recent row that actually CARRIES the cohort;
  `prior_days_active` keeps reading the unfiltered immediately-prior row (that continuity must
  NOT skip tombstones — a theme's active-day count is real regardless of a same-week
  retire/re-promote blip). Pinned by
  `tests/test_promotetheme.py::test_530_tombstone_between_snapshots_still_preserves` (scenario)
  and `test_530_prior_desc_lookup_sql_filters_empty_tickers` /
  `test_530_operator_path_prior_desc_lookup_sql_filters_empty_tickers` (the SQL text itself,
  so a future edit that drops the `cardinality(tickers) > 0` clause fails a test even though
  the scenario tests hand the resolver pre-filtered rows and can't see the query directly).
- **Two more guards on the preserve branch, added on review, both borrowed from EXISTING code
  rather than new numbers**: a prior (ticker-bearing) row with `stage='Retired'` is NEVER
  preserved — the ticker-bearing filter above already excludes every CURRENT retirement
  mechanism (both hardcode empty tickers), so this guard has no confirmed live case in the
  120-day replay (the one Retired-with-tickers row found, 2026-04-10, predates that convention
  and is also >14 days old — already caught by the age guard below); kept as a categorical,
  zero-cost backstop against any future retirement path that doesn't follow it, stated honestly
  rather than implied as independently evidenced. A prior row OLDER than 14 days is NEVER
  preserved (the exact window `_canonicalize_theme_names` #59 already uses for the analogous
  name-freeze decision — borrowed, not invented). Both apply ONLY to this decision, not to the
  shared `prior_days_active` continuity.
- **Edge cases** (see the function's own docstring for the full statement): no prior row
  (genuine new crossing) → candidate thesis used, unaffected by the fix; prior row's description
  is NULL/empty → nothing worth preserving, candidate thesis used; ticker ORDER differs but the
  SET is identical → still counts as unchanged (set comparison, not list/order comparison);
  operator `/promotetheme` on an unchanged cohort → same protection applies, since the operator
  promotes whatever the shadow lane most recently proposed rather than typing new wording
  themselves, so there is no case of discarding operator-authored text; **a cohort whose
  membership never changes gets a STICKY description** — text written on the first promote
  persists until a ticker moves, even if the real-world story evolves while the ticker set stays
  fixed (a genuine same-membership story change must reach the board via the LIVE lane's own
  daily re-synthesis or an operator hand-edit, not this automated path — a deliberate trade
  against letting shadow_v2's noisy re-generation back in).
- **Why membership-change, not "specificity"**: a text-quality scorer needs either a threshold
  (banned by the task — one was tried and reverted today) or an LLM judgment call on every
  promote (cost + another source of drift); ticker-set equality is mechanical, needs no tuning,
  and is exactly the signal that already justifies a description refresh — the cohort itself
  changed.
- **Scope**: touches ONLY the two shadow-promote write paths (`_upsert_promoted_theme`'s two
  callers). The LIVE lane's own nightly re-synthesis (`_save_themes` / Lane-1 discovery) is a
  separate, much larger design surface (regenerates description for EVERY live theme, not just
  shadow-promoted ones) and is explicitly out of scope — changing it would be a detection-surface
  change needing its own CHANGE_PROCESS evidence, not a #530-shaped fix.
- **Status**: built + tested (9 new tests in `tests/test_promotetheme.py`, 4 pre-existing tests
  in `test_theme_birth_gate.py` / `test_coverage_probe.py` / `test_promote_ecosystem_mapping.py`
  updated for the new `conn.fetch` call shape, full suite 4886+ passed / 7 skipped), NOT
  deployed, NOT committed. No money/trade-state path touched (theme detection surface only).
- **Verify-live (Monday's nightly run) — written as a negative check on purpose**: the
  Reproduction section above already showed the exact "same cohort, different description"
  shape hasn't been CAUGHT via `source='shadow_promoted'` rows in the last 120 days, so
  "wait for an occurrence" is not an honest DoD. Instead: (1) confirm `promote_shadow_themes`
  ran without error and BOTH new prior-row queries (days_active lookup + the tombstone-skipping
  `description, tickers, theme_date, stage` lookup) fetched cleanly — no `KeyError`/SQL error in
  the nightly log; (2) the standing negative check, good indefinitely: for EVERY
  `source='shadow_promoted'` row written, find the MOST RECENT PRIOR row for that name that
  carries a non-empty ticker set (skip Retired tombstones — this is the tombstone-skip fix's own
  predicate, not the naive "immediately-prior row"). If that row's ticker set matches tonight's,
  is not itself Retired, and is ≤14 days old, tonight's `description` MUST equal that row's
  `description` exactly — any row breaking that invariant is the regression this fix exists to
  prevent. (3) If a real same-membership overwrite IS eventually caught by this check on some
  future night, that is the strongest possible confirmation and should be logged back onto this
  line.

### 2026-08-07 (b) — #543: the two theme LLM stages were being TRUNCATED, and it was invisible

- **Trigger**: chasing the 10-day `theme_assignment` outage the same day, we swept every LLM
  caller's `output_tokens` against its ceiling. Over the prior 7 days: `theme_synthesis` **60%
  of calls ended at EXACTLY 4000 tokens**, `theme_discovery` **28.6% at 4000**,
  `theme_assignment` **100% (7 of 7) at 4000**.
- **Why it matters here specifically**: both stages emit a forced/expected TOOL CALL whose JSON
  is the entire product. Truncated JSON yields no parseable `cohorts` / no `tool_use` block, and
  every caller's fail-open turns that into "proposed 0" — which reads as a quiet night. The
  4000-line in `theme_synthesis.py` had a June comment predicting this exact failure and naming
  the fix ("unless we record the stop_reason"); it recurred anyway, because a comment is not a
  column.
- **What shipped**:
  - `theme_synthesis` `max_tokens` 4000 → **8000**.
  - `theme_discovery` `_DISCOVERY_MAX_TOKENS` 4000 → **8000**. Its 6/25 root fix (terse
    scratchpad + no-free-text-before-tool prompt) cut truncation, it did not end it; this loop
    stays `tool_choice=auto` deliberately (the #173 advisor path), so free reasoning text can
    still consume the budget and headroom is the only lever that does not trade against it.
  - `theme_assignment` was fixed separately the same day (`tool_choice="any"` + 8000) — the
    structural fix, since `auto` is what let prose eat the whole budget.
  - **`api_usage.stop_reason`** recorded on every LLM call + a daily 17:52 ET truncation check
    that Telegrams on any truncating caller AND on any caller not reporting `stop_reason` at
    all. Tests: `tests/test_truncation_self_reporting_546.py`.
- **⚠ Watch**: if `theme_synthesis` at-cap% does NOT fall after a real run at 8000, the cap was
  never the constraint — the prompt asks for more output than any envelope and the fix is
  bounding the cohort count, not raising again.
- **Cost**: worst case across all three raises **+$0.11/day** against a ~$4-6/day total.

### 2026-08-05 (c) — #491 M2 seeded assignment-pool exemption (theme membership, $0 LLM)

- **Trigger**: #491 design D1/D3 (operator-approved 2026-08-05) — the ex-miner pivot cohort
  cannot reach the live AI theme because a pivot has low trailing RS by construction (all ten
  names under the RS-70 floor on 08-04); the price-action lanes already carry the names but
  they died in shadow rows the assignment pass never read.
- **What shipped**: `db.SEEDED_ASSIGN_SOURCES` + `db.get_seeded_assignment_tickers` (one
  read-only query over `mi_theme_candidates_shadow`), `theme_engine._seeded_pool_admissions`
  (pure, deliberately RS-free — fork F-D), and the M2 wiring block in `run_theme_engine`
  between pool-build and assignment. Full behavior spec in the bullet at the top of this file.
  Also fixed the assignment prompt's stale header "(RS >= 50, not in any active theme)" —
  wrong since the floor moved to 70, and M2 now admits below it — to "(not in any active
  theme; each line shows its RS)".
- **Evidence** ($0 replay, `scripts/probes/_491_m2_seeded_pool_replay.py` over the frozen
  `_368` exports + prod lane rows): 45 admissions over 28 replay nights (peak 10 on 08-05 —
  inside the ~15/night design bound). IREN admitted from 07-21 (the night after the 07-20
  Lane-2 "Bitcoin miners pivoting to AI data centers" row) at RS 1-36; BTDR admitted 08-05
  (trigger: the 08-04 co-gap row) with the correct live landing zone
  (`AI GPU Compute Infrastructure & Cloud Services`, Nascent) on the board. HUT correctly
  NEVER admitted (covered by the crypto incumbent — B1 is M-CORE's, not M2's). Known
  over-admission class, hand-checked: the ARM/LRCX/SIMO/COHU semis EARNINGS cluster
  (07-30/31 lane rows) — ~4 names × ~3 nights of pool lines; bounded, and the assignment
  LLM + F4 own whether any become members.
- **Reversion-flag**: NEW (first exemption on the assignment pool's floor). Revert = remove
  the M2 block in `run_theme_engine` (the db accessor + helper go inert).
- **Status**: ✅ **LIVE — verified in prod 2026-08-31, not inferred from the commit.**
  `mi_audit_log` holds **20 `seeded_pool_admission` rows, 2026-08-06 → 2026-08-26** — the
  exemption is not merely deployed, it has ACTED. Shipped `588ac305` (2026-08-05). The
  original day-of status (built + tested, 15 new tests, suite 4465 green, NOT deployed) is
  what stood when the entry was written; corrected here because the drift scan reads the
  most recent word on a subject as a CURRENT claim wherever it sits.
- **Verify-live**: after the first nightly run, check the `seeded_pool_admission` audit row
  + whether BTDR reaches the assignment prompt (and, if assigned, survives F4).

### 2026-08-05 (b) — #534 D3(b) ecosystem-reactivation detector (observability + discovery seed, $0)

- **Trigger**: operator, 2026-08-04, on the duplicate defense births: *"multiple defense stocks
  moving and having EP around the same time, this might be indicator that this group is coming
  back alive after a dormant period."* Design: `docs/analysis/534_theme_universe_expansion_2026-08-05.md` §5b.
- **What shipped**: `health_checks.run_ecosystem_reactivation_check` + 6 db.py accessors
  (`get_reactivation_sessions`, `get_high_ep_ticker_days`, `get_ticker_ecosystem_membership`,
  `get_mapped_theme_stages_before`, `get_reactivation_alerted_ecosystems`,
  `persist_reactivation_seed`), wired into `_post_nightly_audit_job`. Full behavior spec in the
  bullet at the top of this file; derivation + both-ways measurement in `health_checks.py`'s
  #534 section header.
- **Thresholds derived, not picked** (66-session replay, 324 HIGH ticker-day alerts): cluster
  K=3 (the size distribution's elbow — pairs are ~10× triples and belong to Lane-2's 2-member
  anchor / the gate's two-sighting arm), baseline B=15/Q≤1 (exactly what separates the defense
  wake-up, baseline 0, from the ARM+LRCX+SIMO same-night earnings cluster, baseline 2), window
  W=5 sessions, dormancy at window START (the five 08-04 reactive births land inside the window
  and must not mask the signal they ARE). Sector fallback measured and REJECTED (admitted
  E-INDL@05-06 and E-COMM@05-14 — sector-label pseudo-clusters, the earnings-surge trap).
- **False-positive rate over the replay**: ONE incident in 66 sessions (E-DEF 2026-08-04 —
  the operator's own worked example), everything else silent, including the entire late-July
  earnings surge.
- **Safety**: never births/retires/renames a theme; seed source excluded from the auto-promote
  allowlist + judge context by construction; birth gate owns promotion. Pinned by
  `tests/test_ecosystem_reactivation.py` (23 tests).

### 2026-08-05 — assignment pool widened: RS floor 90 → 70, ceiling 200 → 600 (#534 D2, operator-signed)

**Change**: `ASSIGN_POOL_RS_FLOOR` 90.0 → 70.0, `ASSIGN_POOL_CEILING` 200 → 600.
**DISCOVERY IS UNTOUCHED at top-40**, so this cannot mint a single new theme — it only lets
existing themes gain members.

**Operator's ask** (2026-08-05): *"we maybe need a larger universe and some sub groupings and show
the highest RS, biggest, strongest etc. but other stocks are still in a theme but not at the top."*
This ships the "still in a theme but not at the top" half.

**Measured before the change** (prod, 2026-08-04/05): 104 themes · 319 distinct tickers · avg 3.3
members, against **1,762 liquid names** (adv₂₀ ≥ 500k, close ≥ $10). Coverage by band: RS 90+ 39%,
**RS 70-89 22%**, under 70 10%. All liquid RS ≥ 70 = **517 names**, so ceiling 600 covers the band
with headroom. Cost ≈ **+$0.20/day** on a $0.50/day theme stack.

**⚠ What this does NOT fix, stated so nobody re-derives it.** The 100 unthemed liquid RS-90+ names
are **not** a reach problem — verified 2026-08-05, replicating `get_rs_leaders`' own filters:

| cause | count |
|---|---|
| removed upstream by `is_sector_filtered` (Healthcare < $50) | **28** |
| inside the pool, seen, never assigned | **72** |
| outside the pool's reach | **0** |

The filter cut includes **CDNA (rank 1, RS 100) and TRAX (rank 2, RS 99.9)** — 5 of the top 20. The
72 fail because assignment can only place a name into a theme that ALREADY EXISTS, and 104 narrow
themes averaging 3.3 members often have no home for a strong name; 12 of those 72 sit inside
discovery's own top-40 seed. **That is theme SUPPLY — discovery breadth — a separate lever, still
top-40, deliberately not changed here.**

**Direction / risk**: strictly additive membership; no theme is born, retired or renamed by this.
The accepted cost is junk assignments — watch the next nightly's assignments for names joining
themes they do not belong to.

**Reversion**: the two constants. Tests `tests/test_theme_assignment_pool.py` are re-based on the
CONSTANTS rather than literals, so a future widening still exercises the floor and the ceiling
instead of passing vacuously.

### 2026-08-04 (b) — #531 nightly THEME QUALITY check (two regression guards, observability-only)

- **Trigger**: operator, verbatim: *"i'm really asking for quality checks regularly to make sure
  our themes are solid without me needing to check it and review manually."*
- **What shipped**: `health_checks.run_theme_quality_check`, wired into `_post_nightly_audit_job`
  (17:30 ET) the same way `run_inert_sweep_check` is. Two signatures, each isolated (one bad query
  can't blind the other): (A) a theme retired while its last-known state was healthy (Fading,
  `rs_avg` populated, then silently vanished — the #368/F2 regression guard); (B) a member pruned
  from a still-alive theme while its RS was rising over F3's hold window (the #368/F3 regression
  guard). Two other candidates (fragmentation, churn) were measured and DROPPED — see below.
- **Evidence** (CHANGE_PROCESS — this is observability, not a strategy/detection-criterion change,
  so no backtest-before-deploy gate applies, but the same measurement discipline was used anyway):
  97 real trading days of prod `mi_themes` + RS history, captured once via read-only ssh. Signature
  A: 6 of 165 distinct retirement incidents fired, every one hand-verified real (129 of the 165 were
  a DIFFERENT legitimate mechanism — ADR-0025 Arm-A 2-member dissolve / engine-drop consolidation —
  and correctly excluded). Signature B: 25 of 164 prune-shaped exits fired; of the scored ones, 79%
  recovered to RS≥50 in 10 sessions vs 36% of the falling control — the spread, not the raw count,
  is what proves these are real defects. Full write-up + both-ways proof + live dry run against
  real prod data (2026-08-04): `docs/analysis/531_theme_quality_measurement_2026-08-04.md`.
- **Dropped**: fragmentation (251 day-level firings / 122 distinct theme-name pairs — the real
  fragmentation signature is F1's territory, "zero pairs ever proposed," not "themes overlap";
  overlap is Arm-B's normal input) and churn (42/301 short-lived names, mostly normal Nascent
  mortality — the operator's "repeatedly, in one neighbourhood" qualifier needs ticker-overlap
  clustering not yet built). Both reasoned through in the measurement doc.
- **No-money / observability-only**: reads `mi_themes` + `mi_audit_log`, writes only audit rows +
  Telegram. Nothing under `broker/`, no detection-criterion or safeguard changed.
- **Dedupe**: `db.get_theme_quality_alerted_targets`, mirrors `run_inert_sweep_check`'s idiom
  exactly (`mi_audit_log` IS the state, `SELECT DISTINCT split_part(summary, ':', 1)`, fails OPEN).
  Each finding is a discrete past event (a specific retirement, a specific prune) — dedupe is
  permanent once announced, no resolve/re-open path (unlike the null/job-liveness sweeps' reconcile).
- **2026-10-16 — a member another rule removed the same night is NOT an RS prune** (`_explained_departures`,
  `db.get_theme_departure_explanations`): the prune guard paged HAYW + OKLO (09-17) and IBP (10-16),
  and all three were the carry-forward filter's sector-outlier strip (`theme_carryforward_filter_stripped`),
  not the #368 hold. A departure is dropped before RS is read when that ET night's audit log holds a strip row
  for the same theme naming the ticker in a REMOVAL category (never `comove_kept` — those were kept) or a
  `ticker_revalidated_out` row whose summary is `_REMOVAL_SUMMARY_FMT` for it. The count is surfaced as
  `explained_by_other_rule` in the `theme_quality_clean` row; an unparseable row or a failed read explains
  nothing (fails open), so a real regression still pages. Guard-only: no engine behaviour changed.
- **Reversion-flag**: NEW (first check of this class). Revert = remove the `run_theme_quality_check`
  call site in `_post_nightly_audit_job`.
- **Status**: ✅ **LIVE — verified in prod 2026-08-31, not inferred from the commit.**
  `mi_audit_log` holds **16 `theme_quality_clean` rows, 2026-08-06 → 2026-08-28**, plus the
  guards' own firings (`theme_member_pruned_while_rising` ×4 to 08-25,
  `theme_retired_while_healthy` ×1, `theme_assignment_barren` ×1) — the check runs nightly
  AND has caught real cases. Shipped `5ef6781b` (2026-08-04). Day-of status was built +
  tested, 26 new tests, suite 4379 green, NOT deployed.
- **Caveat for verify-live** (RESOLVED — kept for the record): when written, #368's F2/F3
  were committed locally but not yet in prod, so the first live run was expected to alert on
  the 2026-08-04 Bitcoin Mining retirement (a real, correct alert on a defect the fix had not
  reached production for). F2/F3 shipped 2026-08-04 (see the member-pruning and retire-streak
  bullets at the top of this file, repaired 2026-08-26) and the prune guard has fired in
  prod since (`theme_member_pruned_while_rising`, 4 rows through 2026-08-25); the caveat
  no longer applies.
  first live run of this check WILL alert on the 2026-08-04 Bitcoin Mining retirement (a real,
  correct alert on a defect the fix hasn't reached production for yet, not a broken new guard).

### 2026-08-13 — #479 themes state-change message redesign (observability-only)

- **The nightly STATE CHANGES message is now theme-first** (operator-specified
  2026-08-12): keeps NEW themes, upward stage transitions, shadow→live
  graduations (folded in from `promote_shadow_themes` via a `changelog` param —
  no more standalone 🎓 ping seconds before the state message; standalone send
  remains when no changelog is passed), GROUP-level RS deterioration, stage-downs,
  retirements. Per-name RS deterioration, MA breaks, composition adds/prunes and
  nascent churn are COLLAPSED to on-demand mi_audit_log rows (`rs_deterioration`,
  `ma_break`, `theme_composition_churn`) surfaced by the existing audit-log
  command; composition state stays on `/themes`. Detection layer unchanged.
- **Group-deterioration rule is DERIVED, not picked**: ≥3 members down >15 RS in
  ~2wk AND binomial-tail P(X≥x | theme size, day base rate) ≤ 0.02 — measured on
  89 trading days (3,902 theme-days): 1.69 fires/day observed vs 0.16 by chance
  (10.4x lift); a raw count alone is chance-dominated at every k (k≥2 lift 1.0x).
  Constants + full derivation: `state_alerts.py` top-of-file.
- **Advisor output bounded by demand, not cap** (`_call_advisor`): brevity
  contract added to the system prompt (verdict first line, ≤6 sentences) — the
  freeform caller fills ANY cap (p50=600 at the old 600 cap; the only opus-5
  call pegged 1500), so raising `theme_advisor_*` again is banned in the
  registry evidence. `theme_validation` cap 400→1000 (schema-bounded, zero
  truncations, max completed 385/400 — straight raise).
- **Reversion-flag**: restore `send_state_alerts`'s previous flat-section render
  (git) and drop the `changelog` param default to revert exactly.

### 2026-08-04 — #368 crypto→AI-conversion consolidation (four fixes, live-on-deploy)

- **Trigger**: #368 labelling — 5 of the operator's 9 theme-credit false positives are ONE
  systematic mistake (converting miners filed under crypto mining: HUT ×2, WULF, CLSK, IREN).
  Operator asked for "the crypto to AI definition" next. Diagnosis: NOT a missing definition —
  the 7/08 birth thesis already said "miners as power/data-center landlords for the AI compute
  boom"; the phenomenon fragmented across 8+ names because (M1) Arm-B Stage A had no family for
  either framing (zero pairs EVER proposed — audit-verified), (M2) single-print pruning evicted
  the rising recovery cohort on day 2 of its ignition, (M3) name-vs-description validation
  removed WULF/CORZ from the AI theme whose own thesis was the conversion (7/27 dissolve + 14d
  cooldowns), (M4) the retire counter ran through a hysteresis-held recovery row and retired the
  lineage 8/04 — the day after it re-qualified healthy.
- **What changed**: (F1) `compute_infra` family — **WITHDRAWN before ship, see above; the working
  tree carries no change to `theme_merge_arm.py`**; (F2) `_count_consecutive_fading` counts weak (rs_avg-NULL) Fading rows only;
  (F3) rising-recovery hold on hard+soft prune (`PRUNE_HOLD_WINDOW_SESSIONS=6`,
  `PRUNE_HOLD_MIN_POINTS=4`, strict newest>oldest; `ticker_prune_held_rising` changelog); (F4)
  `_validate_theme_membership(thesis=…)` from all three callers, garbage-guarded.
- **Evidence** (CHANGE_PROCESS r1, backtests on frozen prod exports —
  `scripts/probes/_368_crypto_ai_consolidation_replay.py` + `docs/analysis/
  368_crypto_ai_consolidation_2026-08-04.md`): lifecycle replay's current-arm reproduces prod's
  exact death sequence (held-Fading rs_avg 84.9 on 8/03 → retired 8/04); fixed arm holds all six
  cohort names in ONE lineage 7/22–24 and SURVIVES to 8/04 holding APLD CBRS CIFR CRWV HUT vs
  prod's zero surviving themes. F3 backtest N=13 scored (25 held): 77% recovered vs 31% falling
  control; FP cost median 6 sessions (nightly re-check). F2 blast radius: 14 affected
  retirements Jun–Aug, several plainly wrong. Stage-A replay: crypto×AI pairs available from
  6/01; 1–2 budget displacements/night (bounded; cooldowns not modeled).
- **Anticipated effect**: the framings meet the corpus-cleared adjudicator on night 1 both
  exist → one surviving conversion lineage instead of competing shards; igniting recovery
  members stay through their V-bottom; themes stop retiring the day after recovering; ~14/2mo
  fewer wrong retirements; validator keeps thesis-consistent members. The 3 uncovered
  mislabelled alerts (HUT 5/06 · WULF 7/06 · CLSK 7/14) belong to the Lane-2 v2 registry flip
  (operator-gated) — deliberately NOT duplicated here; ditto shadow_v2 re-mint churn (birth-gate
  Phase 1 owns it).
- **Reversion-flag**: F1 NOT SHIPPED (withdrawn at its gate) · F2 REFINEMENT of the FADING_RETIRE_AFTER
  mechanism · F3 NEW (first trajectory term on pruning) · F4 NEW (first thesis input to
  validation). Each independently revertible (family entry / streak predicate / hold branch /
  thesis kwarg).
- **Pre-deploy gate**: run the probe's `--adjudicate` (~4 Haiku calls ≈ $0.02) where the key
  lives — expected MERGE (P1-0721) / MERGE (P2-0804) / DISTINCT (optical negative control). A
  DISTINCT on P1 means the adjudicator won't consolidate the framings — hold F1, the rest stand
  alone. The Stage-B pass record is NOT invalidated (its hash covers the adjudication prompt +
  tool schema only; F1 is Stage-A).
- **Status**: built + tested (40 new tests, suite 4378 green), NOT deployed, NOT committed —
  awaiting the adjudicate check + operator review.

### 2026-07-27 (d) — Phase-1 BIRTH GATE + shadow_v2/coverage_probe retirements (built dark, flag OFF)

- **Trigger**: theme-consolidation design ruled ADOPT on all six decisions
  (operator, 2026-07-27) — ~5.9 births/day vs a 56% lifetime corpse rate; the
  `shadow_promoted` path graduates with NO floor/adjudication (RS-38.7 Hospital
  and RS-49.1 Utilities graduated the same night the design was ruled).
- **Evidence** (CHANGE_PROCESS r1 — threshold change, backtest attached):
  254-birth replay, `docs/analysis/theme_birth_gate_derivation_2026-07-27.md`.
  Key: birth-RS LEVEL does not separate matured (median 90.8) from corpses
  (88.5); flat ≥70 = 19.4% FN at 40% precision; 19% of ALL matured themes were
  born <70 and their PRE-birth 5-session trajectory separates (+2.5 vs −5.3
  median) → derived cell = RS≥70 OR Δ5≥0. July's 106 births replayed through
  the full gate: 50 join + 5 two-sighting kills + 7 floor kills → 44/month
  ≈ 2.4/day (design estimate 40–55 ✓).
- **Anticipated effect** (when flipped ON): births ~5.9/day → ~2.4/day, biased
  to twice-sighted, level-or-rising cohorts; the sub-RS-70-and-falling
  graduate class never births; board drifts toward its 86 median; corpse rate
  falls (watch via the `theme_birth_gate` audit counters + §7 metrics).
- **Reversion-flag**: NEW (first gate on theme birth; no prior criterion on
  this surface). Instant revert = mode 'off' (byte-identical, no redeploy).
- **Status**: built dark, mode 'off' — NOT deployed, NOT flipped. 3-state
  toggle (off/observe/on — coordinator+operator-agreed same day: a dark
  deploy of a 2-state flag teaches nothing; observe accrues forward verdicts
  BEFORE the gate acts, matching how every prior flip validated). Deploy plan:
  ship in 'observe' → the run-count-gated review
  `theme_birth_gate_observe_calibration` (data_gated_reviews.yaml) fires at
  20 observe rows ≈ 2 trading weeks → operator signs the derived cell + the
  FORWARD FN list (CHANGE_PROCESS r3 — findings stated, operator rules; the
  254-replay is the backtest, the observe period the field validation) →
  fresh ADR-0030 judge eval → mode 'on'. Tests:
  `tests/test_theme_birth_gate.py` (30) — off byte-identical, observe
  zero-behavioural-difference (writes/Telegram parity pinned) with verdicts +
  levers + inputs recorded and the ledger populating, every threshold at its
  boundary, weekend two-sighting, existing-live-themes-untouched, a/a2 port
  present in Lane-1 discovery when acting.

### 2026-07-27 (c) — #167 registry: birth-bias correction + decision-record telemetry (still dark, flag OFF)

- **Trigger**: first registry replay (operator-run, ~$0.40). Architecture
  CONFIRMED — 23 near-duplicate pool proposals → 4 distinct narratives + 4
  joins; the miner chain assembled (WULF 07-06 birth → CLSK 07-14 join → HUT
  07-20 join) and power-landlord vs hardware-supply-chain stayed correctly
  SEPARATE. Regression: a bias TOWARD seeding — 06-17 AEHR+JBL (pool-caught)
  filed as two separate seeds instead of a birth; 07-20 IREN seeded while HUT
  joined the same story. Seeding was the costless choice and nothing pushed
  back.
- **What changed**: (1) `_build_lane2_registry_prompt` decision block
  reordered JOIN → NEW → SEED: NEW framed as the EXPECTED outcome when 2+
  visible names share a story ("never file the same story as two separate
  seeds"), a stock fitting an ACTIVE narrative "must be JOINED, never
  seeded", SEED demoted to explicit last resort + a pre-answer seed
  self-check. Deterministic birth guards UNCHANGED (>=2 members, >=1 today
  anchor, duplicate tripwire) — threshold moved, not the floor.
  (2) DECISION RECORD (operator: "if this info is captured, it allows us to
  tune over time"): one `lane2_decision_record` mi_audit_log row per
  evaluated night (JSON detail: offered names, per-name outcome
  join/birth/seed/none, watch list offered, seed→narrative conversions with
  origin date + lag_days, keyed off the PRE-hygiene seed map so a re-alerting
  seed that joins still counts). Never written on backfill runs (forward-pure
  stream). Makes the seed-vs-birth threshold EMPIRICAL: a converting seed was
  a deferred birth; an expiring one was correctly held.
  (3) Run-count-gated review `lane2_seed_birth_calibration` registered in
  `data_gated_reviews.yaml`: fires at 20 decision-record nights (~4 trading
  weeks at the replay-era rate, ~15-20 seed decisions — a directional
  conversion read), date field non-blocking per the 2026-07-26 ruling;
  records only accrue with the flag ON, so it cannot fire pre-flip.
- **Reversion-flag**: REFINEMENT of (b) (prompt-instruction ordering +
  telemetry; no population/guard change; never flipped ON).
- **Status**: built dark, flag OFF (OFF byte-identical re-pinned; 26 tests).
  Next gate: re-run the replay post-deploy — 06-17 and 07-20 must now
  birth/join, correctly-silent days must stay silent, both known-goods
  survive.

### 2026-07-27 (b) — #167 Lane-2 v2 reframed: incremental narrative REGISTRY (supersedes same-day pool draft; still dark, flag OFF)

- **Trigger**: operator, same day, on the pool-draft replay results — "is there
  a smarter way to optimize this given that the overlap and rediscovering the
  same thing there's an efficiency cost here?" The pool replay (2026-06-08 →
  07-24, $1.67) proved recall (23 proposals vs v1's 2; both audited misses
  caught) but 18 of 23 were ONE narrative re-minted under different wordings —
  a 10-day window re-reading the dominant story nightly re-derives and re-names
  it by construction, and each near-duplicate could auto-promote into live
  `mi_themes` (`narrative_cogap` is allowlisted).
- **Evidence**: the pool replay itself (operator-run; per-day results were in
  `/tmp/lane2_replay.json` in apollo-market) — e.g. 06-12/06-16/06-17/06-24/
  06-25/06-30/07-06/07-07/07-08/07-22 are all "AI data-center infrastructure
  buildout/power/leasing" re-namings. Also the double cost: ~25-35k input
  tokens/night re-sending 10 days of full documents.
- **What changed** (design, not population): same flag, same qualifying rule,
  same evidence budgets, same `_LANE2_NARRATIVE_RULES` verbatim. The WINDOW
  mechanism is replaced by carried STATE — see the Lane-2 architecture bullet
  above for the full mechanics (registry roster + watch-list seeds + JOIN /
  BIRTH / SEED contract + drift bounds). Superseded pool code removed:
  `_dedupe_lane2_pool`, `_build_lane2_v2_prompt`, `db.get_ep_alerts_window`.
  New: `db.get_lane2_active_narratives` / `get_lane2_pending_seeds` /
  `persist_lane2_seeds`, `theme_engine._discover_lane2_registry` /
  `_lane2_registry_clean` / `_build_lane2_registry_prompt` /
  `_norm_narrative_name`; constants `LANE2_REGISTRY_MAX_MEMBERS=12`,
  `LANE2_ROSTER_MAX=20`, `LANE2_SEED_STORY_BUDGET=160`.
  `LANE2_WINDOW_TRADING_DAYS=10` is retained as the registry MEMORY horizon
  (absence-based expiry, the `get_active_themes(stale_after_days=…)` idiom —
  but in TRADING days at the operator-measured chain length: the 7-calendar-day
  live-theme idiom would expire the WULF→CLSK seed link (8 calendar days) one
  day short). Drift bounds: name+thesis frozen at birth; a join needs ≥1
  same-day qualifying addition (no self-sustaining touches); FIFO member cap;
  hindsight/backfill runs never write seeds. Auto-promote interaction: a join
  refreshes ONE (run_date, name) row per story, so `DISTINCT ON (name)` gives
  auto-promote a single cohort per narrative; re-promotion happens only while
  the story is genuinely touched, and live rows age out via the themes 7d
  recency cap — bounded, not ever-growing.
- **Anticipated effect** (when flipped ON): near-duplicate proposal stream
  collapses (pool replay's 18-of-23 → joins of one narrative); prompt cost
  drops from ~25-35k to today's-docs + compact roster; cohorts accrete across
  days indefinitely while touched (no 10-day forgetting cliff); audit rows show
  `v2reg … N join + M new + K seed(s)` + the duplicate tripwire.
- **Reversion-flag**: REFINEMENT of 2026-07-27 (a) below (same intent — richer
  input + cross-day accretion — different window mechanism; (a) was never
  flipped ON, so no live behavior reverts).
- **Status**: built dark, flag OFF (OFF byte-identical re-pinned). NOT
  deployed, NOT committed at authoring time. Registry-mode replay over the same
  era is the next gate; then operator sign-off on the surviving-narrative list
  (CHANGE_PROCESS r3), fresh judge-robustness eval (ADR-0030), then
  `set_lane2_grouping_v2_enabled(True)`.

### 2026-07-27 (a) — #167 Lane-2 grouping v2: grounded input + 10-trading-day rolling window (SUPERSEDED same day by (b) — never flipped ON)

- **Trigger**: 167 grouping-quality audit
  (`docs/analysis/167_lane2_grouping_quality_2026-07-27.md`) — verdict "precise
  but shallow": 3 genuine misses + 1 borderline on 13 judgeable no-story days,
  all the same shape (cross-sector demand-side story written as company
  events). Operator ruled exactly two changes (2026-07-27): feed the real
  evidence; 10-TRADING-day rolling window. Proposals 3–5 explicitly out of
  scope.
- **Evidence**: forward-era replay data in the audit — `catalyst` hard-truncated
  at 500 chars in 62/62 qualifying alerts with only 280 fed (~4% of available
  evidence read), `grounded_text` populated 50/62 (81%) at median 7,413 chars
  and unused; the WULF 07-06 → CLSK 07-14 → HUT/IREN 07-20 accretion (pairwise
  corr +0.47..+0.87) structurally invisible same-day; prompt bias tested and
  DISCONFIRMED (§5) — the narrative-definition prompt text is therefore shared
  VERBATIM between v1/v2 (`_LANE2_NARRATIVE_RULES`), never reworded as a recall
  lever. Window size operator-measured on the real cohort: full chain = 10
  trading days; 5 misses WULF, 7 never sees the whole cohort.
- **Anticipated effect** (when flipped ON): the 15-per-33-runs `<2`-gate drops
  shrink (lone same-day alerts group against the pool); input-source mix
  appears in every `narrative_theme_discovery_ran` audit row
  (`input grounded=G analysis=A catalyst=C` — degraded days visible); expected
  recall gain on the 3 audited miss classes, precision guarded by the
  same-day-anchor rule + unchanged narrative-definition prompt + replay before
  flip. More/different proposals reach the judge's `active_narratives` ⇒
  grade surface drifts ⇒ ADR-0030 `preflight_judge_eval_gate` fires on deploy —
  expected, requires a fresh judge-robustness eval, never suppress.
- **Mechanics**: DB flag `lane2_grouping_v2` — currently ON in paper (default fail-closed off)
  (`db.get/set_lane2_grouping_v2_enabled`, mi_safeguard_state, instant no-redeploy revert). Window
  fetch `db.get_ep_alerts_window` (per-(ticker,day) best row, live-source only);
  cross-day dedup in `theme_engine._dedupe_lane2_pool` — highest ep_score wins,
  tie → latest date (same semantics as `get_today_ep_alerts`' same-day
  `DISTINCT ON ... ep_score DESC`, extended across days; the strongest alert
  carries the substantive evidence). Anchor set computed BEFORE dedup. Budgets:
  grounded 10,000 chars (= FULL doc in practice — era max 9,615; a 2.5k
  head-slice was tested on the replay pull and FALSIFIED: SEC boilerplate fills
  the head, the linking evidence sits at char 2.4k–6.6k, and the story-naming
  web synthesis is LAST in `build_grounded_text`'s order) / analysis 1,500 /
  catalyst 500. Realistic cost ≈ 25–35k input tokens ≈ $0.08–0.11/run at
  Sonnet 4.6 rates (worst-case ≈ $0.18). Trading-day math via
  `collector.prev_trading_days` (ET-frame, weekend-skipping).
- **Reversion-flag**: NEW (first change to Lane-2 grouping behavior since the
  lane shipped; no prior threshold on this surface).
- **Status**: SUPERSEDED same day by entry (b) above (registry reframe) after
  the replay exposed structural near-duplication — never flipped ON, no live
  behavior existed to revert. The two operator-ruled levers (rich input +
  cross-day accretion) carry forward into (b); the pool mechanics
  (`_dedupe_lane2_pool`, `_build_lane2_v2_prompt`, `db.get_ep_alerts_window`)
  were removed with the reframe.

### 2026-07-18 — judge → narrative-radar feed for judge-only theme inferences (#322)
- **What**: new `agents/market_intelligence/judge_theme_gap.py` +
  `db.upsert_judge_theme_gap_candidate` — when the judge's `fire_axes` lights
  theme/narrative on a ticker neither Lane 1 nor Lane 2 tracks, write a
  `source='judge_inferred'` candidate into `mi_theme_candidates_shadow`. Wired into
  `ep_detector.py::_judge_shadow` right after the judge's DB-first write succeeds,
  own try/except (SHADOW invariant — never disturbs the judge/alert path).
- **Why**: the judge (JBL 6/17, AI-infra) can make a single-name semantic theme
  classification no existing lane structurally can (see the section above) — that
  signal was previously discarded to free-text `judge_rationale` and lost forever.
- **Anti-circularity**: `judge_inferred` excluded from `AUTO_PROMOTE_THEME_SOURCES`
  and from `get_narrative_theme_candidates`'s source filter (can't feed the judge's
  own future `active_narratives` input) — surface-only, operator-promoted, same
  discipline as coverage_probe's walls.
- **Display**: `agent.py::_handle_theme_query` (the proactive `/themes` board, not
  just the reactive lookup) now renders a "🔎 Judge-inferred theme gaps" section
  from `get_shadow_theme_candidates(include_probe=True)` filtered to
  `source == 'judge_inferred'` — a separate DISPLAY-only read, so today's
  visibility doesn't touch the anti-circularity wall (verify-operator-facing-
  surface: DB rows alone are not a surface).
- **Honesty fix**: a single judge fire is below the 3-member `/promotetheme` floor
  (`theme_engine._PROMOTE_MIN_MEMBERS`) — docs/audit text say so explicitly rather
  than imply a lone row graduates on demand.
- **Tests**: `tests/test_judge_theme_gap.py` (20 cases) — predicate/formatting
  logic, feed wiring, and the two anti-circularity pins (auto-promote reader +
  promote-path re-filter both drop `judge_inferred`; the active-narratives reader
  never matches it).
- **Reversion flag**: remove the `feed_judge_theme_gap` call site in
  `ep_detector.py::_judge_shadow` to fully disable (SHADOW-only; no grade/tier
  impact either way).
- **Verify-live**: watch `mi_theme_candidates_shadow WHERE source='judge_inferred'`
  for real rows after a judge run fires `fire_axes` on an untracked ticker; confirm
  it never appears via `get_narrative_theme_candidates` or a promoted live theme.

### 2026-07-17 — biotech sector-cap 0 → PER-FAMILY (#476, operator-signed)
- **What**: `_SECTOR_KEYWORD_GROUPS` biotech entry `max_themes 0 → PER_FAMILY_CAP`
  (one keyword-theme slot per Stage-A stem family via `theme_merge_arm.family_of`;
  unstemmed names share one slot; ≤6 effective). Family-keyed slots make
  cross-family blind absorption structurally impossible.
- **Why the prior rule was wrong (not just incomplete)**: cap-0 ("exclude
  entirely", 2026-03-20) silently deleted every biotech-named theme in Pass 2
  (the bare-else drop, no audit for 4 months) while `promote_shadow_themes`
  resurrected the same cohort nightly — an infinite churn loop that orphaned an
  RS-elite cohort (12 names RS 85-98 homeless). The RS side had already walked
  back ITS biotech filter because the cohort is elite; the theme side never did
  — the rule was internally inconsistent with the system's own beliefs.
- **Evidence**: diagnosis `docs/analysis/476_biotech_crystallization_diagnosis_2026-07-17.md`;
  $0 replay backtest `docs/analysis/476_optionA_backtest_2026-07-16.md` (48
  killed cuts / 35d, 24-cell grid): convergence via Pass-1 (≥0.6 containment
  subsumes the replay's 0.8 rule — no new canonicalization code needed), mush
  guard clean everywhere, cap-2-global rejected (5-6 real lineages; per-family
  calibrated). Operator ruled Option A 7/16, signed the calibrated per-family
  cell 7/17.
- **Reversion flag**: single-line revert (`PER_FAMILY_CAP → 0`) restores the
  old exclusion exactly.
- **Forward verify**: ≥10/12 of the elite cohort covered within 5 nightly runs
  (the assignment pass homes the rest once stable biotech themes exist);
  `theme_sector_cap_dropped` / the board's E-BIO section are the watch surfaces.

### 2026-07-17 — assignment pool: fixed top-40 count → RS-level floor (#476)
- **What**: the ASSIGNMENT candidate pool (`_build_theme_pools` → the wider
  `assignment_pool`) now selects names with `RS ≥ ASSIGN_POOL_RS_FLOOR` (90)
  among the top `ASSIGN_POOL_CEILING` (200) leaders, instead of a fixed
  `leaders[:40]`. The `get_rs_leaders` fetch was raised 60→200. DISCOVERY keeps
  `leaders[:40]` (assignment-only widen — discovery has velocity/turners/
  clusters for emerging names and shouldn't force-cluster static singletons).
- **Why the prior rule was wrong**: a fixed COUNT floats the effective quality
  bar with how crowded the RS top is. On a bunched day (50 names ≥ RS 98) the
  40th slot sits at RS 98.4, so genuinely-strong uncovered names (RS 82-96) get
  shut out of assignment to the existing themes they clearly fit — the biotech
  elite-orphan symptom (#476). A name isn't less theme-worthy because 40 others
  spiked to 99 today; the floor gives a consistent bar (with a ceiling as a
  euphoric-tape backstop).
- **Evidence/design**: `docs/analysis/476_pool_threshold_design_2026-07-17.md`
  (measurements: real RS≥90 pool = 83 via the liquidity-filtered fetch;
  advisor-reviewed: floor+ceiling, assignment-only). Fed the theme axis →
  HIGH-tier, so no-money but money-ADJACENT → verify-live discipline.
- **Reversion flag**: revert the `_build_theme_pools` assignment branch to
  `leaders[:40]` (or set `ASSIGN_POOL_RS_FLOOR` = 999) to restore exactly.
- **Verify-live**: the next nightly run's assignments (`ticker_assigned`
  changelog / the /themes board) — the wider pool should assign strong
  sector-coherent names to existing themes (e.g. autoimmune ZBIO/DNTH → the
  immunology theme) and NOT junk-assign marginal names. Revert if junk.
