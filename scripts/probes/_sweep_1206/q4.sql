SET default_transaction_read_only = on;
SELECT count(*), max(alert_date) FROM mi_paper_trades;
