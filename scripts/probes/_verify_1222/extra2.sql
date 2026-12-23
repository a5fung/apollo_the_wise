SET default_transaction_read_only = on;
\echo === judge_model_eval_divergence
SELECT created_at AT TIME ZONE 'America/New_York' et, left(summary,900), left(detail,3500) FROM mi_audit_log WHERE event_type='judge_model_eval_divergence' ORDER BY created_at DESC LIMIT 4;
\echo === grade-type events per day
SELECT (created_at AT TIME ZONE 'America/New_York')::date d, event_type, count(*) FROM mi_audit_log WHERE created_at > now()-interval '9 days' AND event_type ILIKE 'ep_%' GROUP BY 1,2 ORDER BY 2,1;
\echo === 12-22 + prior ep_grade_decision
SELECT created_at AT TIME ZONE 'America/New_York' et, left(summary,260) FROM mi_audit_log WHERE event_type='ep_grade_decision' AND created_at > now()-interval '15 days' ORDER BY 1;
