SET default_transaction_read_only = on;
SELECT scan_date, ticker, live_quality_first, live_quality_last, left(claude_analysis,420) FROM mi_catalyst_tier_shadow WHERE ticker='SWBI' ORDER BY scan_date DESC LIMIT 3;
