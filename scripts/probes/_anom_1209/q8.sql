SET default_transaction_read_only = on;
WITH r AS (
 SELECT created_at, detail::json d FROM mi_audit_log WHERE event_type='theme_sector_cap_absorbed' AND created_at >= '2026-10-24' AND detail LIKE '{%' AND detail::jsonb ? 'members')
, m AS (
 SELECT created_at, d->>'source' src, d->>'target' tgt,
   json_array_length(d->'admitted') adm, json_array_length(d->'already_in_target') alr,
   (SELECT count(*) FROM json_each(d->'members') e WHERE e.value->>'path' IN ('tape','cooldown')) judged,
   json_array_length(d->'rejected') rej
 FROM r)
SELECT to_char(created_at AT TIME ZONE 'America/New_York','MM-DD') dd, src, adm, alr, judged, rej,
  CASE WHEN judged>=3 AND alr=0 AND 2*adm<judged THEN 'FLIP->kept' WHEN judged>=3 AND alr>0 AND 2*adm<judged THEN 'still merges (already)' ELSE 'same' END
FROM m ORDER BY created_at;
