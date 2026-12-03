SET default_transaction_read_only = on;
SELECT * FROM mi_catalyst_tier_shadow WHERE ticker='NTSK' AND scan_date >= '2026-11-18' ORDER BY scan_date;
