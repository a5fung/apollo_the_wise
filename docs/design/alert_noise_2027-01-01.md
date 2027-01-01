# Fewer, higher-signal Telegram alerts (design, 2027-01-01)

His ask: *"i find not every alert is useful anymore. Can you inventory all the daily alerts and review how we can make it
more efficient and high signal?"* His ruling on the eight-row table: *"yes, build all eight, have advisor review first"*.
Inventory: 224 messages (five readers + one challenger). MESSAGING ONLY: no strategy, size, stop, order, grade or
safeguard changes. Trade, stop, order-failure, coverage and EP HIGH messages are not touched.

## Invariants (every card proves these)
- I1 Silence still means every check ran clean. A check that raises, a digest that cannot be built, and a digest that
  cannot be sent each PAGE. An item is never lost: if it cannot be queued it is sent directly, as today.
- I2 Every audit row written today is still written, with the same event name and detail.
- I3 Nothing crosses containers through memory. Execution and intelligence share only the database.
- I4 State that means "he has been told" advances only after a send that returned True.

## What December's real sends say (`scripts/probes/_verify_0101/alert_gates.out`, `alert_freq.out`)
- BOOK was in 0 of 22 close messages: confirmed missing live, not only in code.
- The health pages are NOT the noise. 11-30..12-31, fired only: 1 L1 breach, 2 L2 anomalies, 5 "job produced nothing", detectors
  quiet on 3 days, 0 row-count drift, 0 docs drift since 12-14, 0 concentration flags, 1 strength crossing, about 4 cost anomalies
  since 12-14. The "up to ~18 pages each evening" told to him was a code maximum, not a count, and was wrong as a description.
- The noise is the daily set: morning brief, 16:02 management judge, close message, coiled-setup list (14 of 24 days), theme
  state changes, evening brief + mosaic; plus bursts (9 downgrade pings on 12-17).
- So there is NO queue / `ops_digest` mechanism. It would risk burying a sole warning to save about 3 messages a week.

## The eight rows as built
1. HEALTH (reduced, told to him). The error sweep leaves out rows already paged, and its own failure pages. Nothing else moves.
2. EVENING. Theme state changes ready before the 18:00 ET brief go inside it; the lines are stored in the DB, and marked delivered only
   after a True send. Pull ends later, no brief that day, or the brief failed = they go on their own, as today. Mosaic: no Telegram
   send, X post kept. Theme synthesis only when a group is new or changed (buttons kept). Hierarchy page dropped (line already in
   the brief; its failure page stays). Strength map unchanged (1 crossing in three weeks). Regime change unchanged.
3. CLOSE. `_close_digest_job` builds BOOK from the DB on the intelligence side, split by `account_mode`, paper tagged as today;
   `live_tracker` stops contributing. The 16:02 management judge and a 16:18 concentration flag go into it; "no open positions"
   is not sent. A failed digest send pages. The separate paper-chat 16:02 message is unchanged.
4. REPEATS. Coiled-setup list and parabolic scan: new or changed names only; "told" is read from the last row that was SENT.
5. DOWNGRADES. The 10:10 ET digest reads all three downgrade events + failed extractions; per-ticker pings stop. A name he called a
   real EP still pages at once. "Window closed" goes inside the HIGH alert.
6. CLOSED DAYS. Friday watchlist, parabolic, source-quality drift, metric anomalies stand down with a run record; the monthly sweep
   moves to the next session. Safety checks and heartbeats keep running.
7. DROPPED, record kept: market-agent-online, clean Saturday validation, ecosystem live, dead columns, dormant book, 9M time-stop,
   overdue reviews. "Apollo online" only when an agent is down. First show what reveals a crash loop; if nothing does, keep a page
   for 3+ restarts in an hour.
8. SAFETY (adds pages). `run_naked_position_check`: a failed read and a failed `_emit_l1` page at once. The breach row is still written
   BEFORE the send (the 2026-08-10 lesson); delivery is a SECOND row, and only a delivered book blocks the 16:27 re-page. Other L1
   checks that raise page too. PLAN #730: the naked alert must still fire on a genuinely uncovered position.

## Build
- Card C (Sonnet): rows 4-7. Card S (Opus): rows 1, 8. Then card B (Opus): rows 2, 3. At most two at once, each in its own worktree,
  each reviewed by a second agent. `scheduler.py` is shared: touch only the named jobs. I merge and run the full suite.
- Scope: scheduler.py, briefing.py and agent.py are loaded by execution; any shared/ or core/ file = all three services.

## EXPECT / DONE-WHEN
- Baseline per session day (Dec): close message without BOOK 22 of 22; separate 16:02, theme and mosaic messages daily; coiled list 14 of 24.
- EXPECT, first session day after deploy: `market_close_digest_sent.sections` contains BOOK; no separate mosaic; at most one evening
  message carries themes; the coiled list only when a name is new. WOULD-FAIL-IF: a close row without BOOK while a live position is open,
  or theme lines stored and not marked delivered by 09:00 ET next day.
- DONE-WHEN: five session days matching EXPECT, and no trade, stop or coverage page missing against its audit row.

## As built (2027-01-01, merged on main)
- Cards C, S, B, each reviewed by a second agent, then an integration pass over the merged tree. Full suite on the first merge: 16,581
  passed, 1 failed (a duplicate import between two cards, fixed).
- Beyond the table, adds pages only: the unprotected-position alert is held back per POSITION and severity, not per book, so a notice about one
  stock no longer silences another the same day.
- A withheld missed-job re-run never counts as "he has been told" (coiled list, parabolic, error sweep, naked check, close message).
- OPEN, HIS TO RULE (live since 13:22 PT, never put to him in those words): judge text waits in memory until 16:55, so a restart between loses it (the message says sections may be missing); a
  revenue-gate or hedged-answer downgrade of a name he called a real EP is told by the 10:10 list, as before it never pinged; the 10:10
  list is not re-run if the service is down across its slot; a Friday holiday has no watchlist; the same theme group is not proposed again
  for 60 days (6 if renamed); the close message can be up to 5 minutes late; the unprotected-position check now reads every position, not the
  newest ten; a missed 16:27 unprotected-position check that is re-run later stays silent, as before.
- `close_book.py`'s queries ran read-only on prod 01-01 (`scripts/probes/_verify_0101/close_book_test.out`): all work. 182 filtered rows on
  12-31 led to the second change (all 182 were paper, which prints as one count; live had none), live 14:03 PT: routine reasons counted, failed orders always named.
