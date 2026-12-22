SET default_transaction_read_only = on;
SELECT created_at AT TIME ZONE 'America/New_York' et, summary, detail FROM mi_audit_log WHERE event_type='output_ceilings_model_drift' ORDER BY created_at DESC LIMIT 3;
SELECT caller, model, count(*), max(output_tokens) mx, sum((stop_reason='max_tokens')::int) cut FROM api_usage WHERE created_at > now()-interval '14 days' AND model ILIKE '%sonnet-5-%' OR (created_at > now()-interval '14 days' AND model ILIKE '%opus-5-%') GROUP BY 1,2 ORDER BY 5 DESC NULLS LAST, 4 DESC LIMIT 45;
