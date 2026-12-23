# Cooldown re-read, written before any new outcome was read (2026-12-24 KST)

Question: does the 11-27 lead (blocked names with a 50-session run-up <=25% hold better) repeat on blocks that had no
20-session outcome on 11-27? Same measures, same 25% cut, same artifact filter as `_cooldown_review_1127/q2_analysis.py`.

- **New cohort** = cooldown-blocked ticker-days with scan_date >= 2026-10-22 and a 20-session close now.
- **Repeats** if the <=25% side beats the >25% side on BOTH mean and median r20, with >= 10 on each side, and the sign
  holds after dropping any single ticker. **Fails** if either is negative. Under 10 on a side = too few, no verdict.
- Second factor, same bar: run since the prior live alert, cut at 10%.
- Control: live alerts in the same dates, same cut. If they split by as much, it is the tape, not the cooldown.
- Reported beside it: era B (>= 08-27) refreshed, names closing >= +20%, names peaking >= +50%.
- What follows: repeats -> a pipeline replay is worth scoping (recommendation only; any rule is his). Fails or too few ->
  keep the cooldown, next read when the cohort has grown. No rule is proposed off this read either way.
- Regime: Oct-Dec 2026, bear/correction phase; a loss on both sides says nothing about the EP setup.
