SET default_transaction_read_only = on;
SELECT * FROM mi_theme_exclusions WHERE ticker IN ('LAES','ARQQ','BTQ','QUBT','WKEY') OR created_at >= '2026-11-15' LIMIT 50;
