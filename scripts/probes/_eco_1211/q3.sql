SET default_transaction_read_only = on;
SELECT e_code, name, status FROM mi_theme_ecosystems_dynamic;
SELECT theme_name, e_code, method, assigned_at FROM mi_theme_ecosystems WHERE theme_name ILIKE 'Auto Aftermarket%' OR theme_name ILIKE 'Las Vegas%' OR theme_name ILIKE 'Agricultural Commodity%' OR theme_name ILIKE 'Electronics Manufacturing & IT%';
SELECT DISTINCT method FROM mi_theme_ecosystems;
