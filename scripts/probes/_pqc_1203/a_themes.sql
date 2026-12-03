SET default_transaction_read_only = on;
SELECT theme_date, name, stage, round(score::numeric,1) score, round(rs_avg::numeric,1) rs, parent_theme, days_active, source, array_to_string(tickers,',') tickers
FROM mi_themes WHERE theme_date >= '2026-11-10' ORDER BY theme_date, score DESC NULLS LAST;
