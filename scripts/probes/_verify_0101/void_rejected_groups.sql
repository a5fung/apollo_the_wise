-- A WRITE. Run ONLY after the rejected-group fix is deployed AND on his explicit yes.
-- Six stored groups whose own sentence says the stock does NOT belong (read 12-31, fcx_and_429.out F3), and the one
-- page sent from them. An alert left with no row is read again by the 18:20 ET job with the fixed extractor, so each
-- of these is also a live test of the fix on a real rejection.
BEGIN;
DELETE FROM mi_judge_named_themes WHERE (id, ticker, canonical_key) IN (
  (90,'PSIX','ai-data-center-infrastructure'), (199,'NXT','ai-data-center-power'), (201,'APPN','ai-data-center-power'),
  (245,'ARGX','ai-power'), (254,'DDOG','storage-memory'), (262,'FCX','china-adr'))
  RETURNING id, ticker, alert_date, alert_id, group_name, canonical_key, judge_says_untracked, model, extracted_at, evidence;
DELETE FROM mi_judge_named_pages WHERE id = 4 AND group_key = 'china-adr' AND rename_done_at IS NULL RETURNING *;
-- expect 6 rows and 1 row; anything else: ROLLBACK
COMMIT;
