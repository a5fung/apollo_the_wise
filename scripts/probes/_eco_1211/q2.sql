SET default_transaction_read_only = on;
SELECT column_name FROM information_schema.columns WHERE table_name='mi_theme_ecosystems';
SELECT a.theme, a.code FROM (SELECT DISTINCT ON (substring(summary from '^''(.*)'' →')) substring(summary from '^''(.*)'' →') theme, substring(summary from '→ (\S+)') code, summary FROM mi_audit_log WHERE event_type='theme_ecosystem_assigned' ORDER BY substring(summary from '^''(.*)'' →'), created_at DESC) a WHERE a.summary LIKE '%(keyword)%';
