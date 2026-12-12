SET default_transaction_read_only = on;
SELECT COALESCE(e.e_code,'(none)'), COALESCE(e.method,''), t.name, array_to_string(t.tickers[1:6],' ')
FROM mi_themes t LEFT JOIN mi_theme_ecosystems e ON e.theme_name=t.name
WHERE t.theme_date='2026-12-11' AND t.stage<>'Retired' ORDER BY 1,3;
