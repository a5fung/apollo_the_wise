SET default_transaction_read_only = on;
\t on
\pset format unaligned
SELECT row_to_json(a) FROM mi_ep_alerts a WHERE ticker='ARGX' AND alert_date='2026-12-02';
