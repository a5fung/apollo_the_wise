# #710 — can its trigger ("an entry and an exit that reproduce him") still fire? (2026-12-06)

Findings only: read-only inventory, no new run, no sealed 2025-26 data opened, nothing in PLAN.md's #710 line changed (the
trigger is his ruling, 2026-10-25 "1"). Asked for by his "go" 2026-12-06 on "spend today on a test plan that unblocks #710".

## In plain words
- Every registered way to show that our entry and exit copy Qullamaggie's own trades has already run, and none passed (table below).
- Two of them failed for want of data, not for want of trying: his own priced fills number 11 against a floor of 100, and an
  undirected sort was proven unable to see a hidden style of 30% of his trades (the 7b power run).
- On 2026-10-28 he redirected the work: *"get to some near-term conclusion, some near-term rules ... refine over time as we trade
  ... let's not boil the ocean here"*. That direction became breakout v1 on paper (#717, closed 2026-11-30).
- **So the trigger as written cannot fire on the data we hold; the sealed data waits on a condition nothing in the pipeline is
  now working towards.** Which condition replaces it is his call (THE LINE does not apply — no money — but the sealed data is
  spent once, so the trigger is his).

## Method and population
- Method: read the RESULT section of every registered read that tried to copy his entry, stop or exit (listed below), plus his
  notes 2026-10-25..10-28 (`operator_shared_notes.md`). No query, no new count; every number is quoted from its source, with its n.
- Population: the reads' own frames — his 2020 trades (fit) and 2021-22 trades (check; n = 40 buy windows, 58 stop records,
  107 dated exits), his 66 spoken side statements (11 priced), and the 236-call scoreboard frame. 2025-26 untouched.

## Every entry / stop / exit attempt to reproduce him
| Read (date) | Frame | What was asked | Result |
|---|---|---|---|
| Reverse-engineer his rules (10-24) `cb_reverse_engineer_his_rules_prereg_2026-10-24.md` §RESULT | his 2020 trades, checked on 2021-22 | which daily / 5-minute level is his buy, stop, exit | SELECT PASS · **ENTER FAIL** (5-minute ORB high 36.6% vs random 31.7%) · STOP INCONCLUSIVE · EXIT VOID |
| Intraday layer (10-25) `cb_intraday_layer_prereg_2026-10-25.md` §RESULT | 40 in-session 2021-22 buy windows; 107 dated 2021-22 trades | the levels his own words name (1/30/60-minute highs; LOD stops; 60-minute 20-EMA exit) | **ENTER FAIL** (30-minute high 45.0% vs bar 50%) · STOP INCONCLUSIVE · **EXIT FAIL** (his exits 3.10x vs ours 1.57x; the best rule recovers −0.03 of the gap, bar 0.25) |
| Rule mix (10-26) `cb_rule_mix_prereg_2026-10-25.md` §RESULT | same trades, 2020 + 2021-22 | does a union of rules beat the same union fired at random | **no mix**: ENTER +6.9 / +14.7 points (bar +15 on both); STOP below chance; EXIT at chance |
| Context picks the rule (10-26) `cb_context_rules_prereg_2026-10-26.md` §RESULT | same | does chart context choose which rule he used | **no context gain** on every decision (2021-22: +1.7 / +0.0 / −0.9 points) |
| His trades as they are, step 6 (10-27/31) `cb_asis_reconstruction_prereg_2026-10-26.md` | his spoken trade statements | do his spoken prices sit inside our reconstructed ranges; do sides agree | R1 **NOT DECIDABLE** (11 priced fills vs floor 100); R5 **FAIL** 48/66 vs 90% |
| Step 7 grouping + 7b power (10-28) `cb_asis_step7_grouping_prereg_2026-10-27.md` | his confident trades | is there a hidden style group | **no style we could show we would see**; 7b: no unsupervised method finds a 30% group without inventing groups in groupless sets |
| Step 8 (10-28) | — | read his trades against his stated rules | **paused by him** before any document was written ("let's not boil the ocean") |
| Scoreboard entry / exit rows E1-X3 (11-29) `breakout_scoreboard.md` | his 236 stream calls | OUR entry/exit variants on his calls (account multiple) | best X2 2.20x vs anchor 1.85x — these measure our layers on his names, not a copy of his fills |
| Volatile breakout exits (#737, 11-29) `volatile_breakout_exits_RESULT_2026-11-29.md` | 2021-24 volatile third | eight exits on daily bars | WRITTEN NULL |

## Is there an untried, decidable reproduction row?
- **No.** The entry, stop and exit libraries were scored singly, as a union and by context; the remaining route (his priced fills)
  is short by a factor of nine, and adding the 510 seen-once trades was declined by him on 10-28 after the power run showed more
  trades of this kind cannot rescue an undirected sort.
- A correct implementation would read the same on these bars: with 11 priced fills, even a perfect copy cannot clear R1's floor.

## The fork (his)
- **A — keep the 10-25 condition.** The sealed 2025-26 data stays unspent indefinitely; #710 keeps re-dating weekly against a
  trigger nothing is working towards.
- **B — re-point the trigger to the scoreboard's own bar (rec).** The sealed test runs once a FULL rule set (selection + entry +
  exit, each layer earned one row at a time) beats the anchor row on the 236-call frame (+0.64R, 1.85x). Decidable, consistent
  with his 10-28 "near-term rules" direction and the scoreboard's stop rule ("nothing ships that has not beaten its row"), and it
  still keeps the sealed data from being spent on a rule set that reads at the random median (S1: 1.11x).
- Not offered: spending the sealed data now on breakout v1 as it stands — S1 already reads its selection at the random median,
  so the one sealed run would be spent on a known null.

## What this does not answer
- Whether a different KIND of read (e.g. his chart annotations, or a supervised read on labels he gives) could reproduce him — none
  is registered; such a read would be new work and his call.
- Whether breakout v1's current rules make money: that is #717's paper record and #720's monthly review, not this inventory.
- The numbers are quoted, not recounted here; each source carries its own independent recount.
