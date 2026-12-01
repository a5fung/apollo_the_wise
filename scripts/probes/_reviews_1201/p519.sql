SET default_transaction_read_only = on;
SELECT count(*) FROM mi_live_trades
WHERE account_mode = 'live' AND status = 'closed' AND signal_type = 'magna53'
  AND pnl_attribution IS NULL;
    discriminates_on: [mi_live_trades.account_mode, mi_live_trades.status, mi_live_trades.signal_type, mi_live_trades.pnl_attribution]
    can_fire:
predicate_runs: "2026-10-03 - run against prod, returns 32 (the pilot's own scored population, same filter)."
nonzero_possible: "Already nonzero (32); it grows with every closed live trade (32 closes 07-06..09-14, about 3 a week)."
lane_live: "MAGNA53 EP is the live setup; trades open and close every week the market runs (risk 2% per trade since 10-03, #688)."
;
