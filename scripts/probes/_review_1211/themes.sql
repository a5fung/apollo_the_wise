SET default_transaction_read_only = on;
SELECT t.name, replace(replace(coalesce(t.description,''),'|',' '),E'\n',' '), array_to_string(t.tickers,' '), coalesce(e.e_code,''), coalesce(e.method,'')
FROM mi_themes t LEFT JOIN mi_theme_ecosystems e ON e.theme_name=t.name
WHERE t.theme_date=(SELECT max(theme_date) FROM mi_themes) AND t.stage<>'Retired';
