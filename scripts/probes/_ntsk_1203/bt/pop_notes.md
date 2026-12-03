# pop notes (PARTIAL - prod read was denied by the auto-mode classifier; no pop_rows.tsv produced)

## Sources found in code (no prod data read)
- Scored-and-downgraded rows: mi_audit_log event_type=catalyst_earnings_revenue_weak_downgrade; payload written at agents/market_intelligence/ep_detector.py:6312-6355 (keys: ticker, alert_date, from_quality, reason, q_revenue_yoy_pct, rubric{composite_scaled,label,caps_applied,axes_scored a1..a6}, gap_pct). Raw per-axis scores only; rev_accel NOT stored (only yoy via q_revenue_yoy_pct; reason string carries rubric composite).
- PASSES: ARE recorded with axes since #448 (commit 728e9159, 2026-09-05): event_type=catalyst_rubric_passed (audit_events.py:44), written ep_detector.py:5971-6008, payload rubric{label,composite_scaled,caps_applied,axes_scored}, gap_pct, ticker, alert_date. TELEMETRY only; no rev_yoy field in the pass row (axes_scored only). Dedup per ticker/day.
- Gate: ep_detector.py:5944-5965 ; floor CATALYST_RUBRIC_MIN_COMPOSITE=22, GATE_ENABLED default True (constants.py:503-505); secondary safety net EARNINGS_REVENUE_GATE_MIN_YOY=5.0 (constants.py:486).
- Axis scorer: catalyst_rubric.py:78-103 (axis 1), AXIS_WEIGHT a1=2,a5=2, MAX=39; label bands 30/22/14 (catalyst_rubric.py ~ LABEL_BANDS).
- Catalyst points per grade: ep_rubric.py:208-217 SCORE_WEIGHTS["catalyst"].points = game_changer 25, strong 15, default (routine) 0 (internal scale). Presented score = 1.25 x internal since 2026-11-28 (rule_eras.SCORE_SCALE_0_100_FROM, rule_eras.py:323; bar 50). So strong adds 18.75 presented points (before regime multiplier / conviction floor rules); NTSK 37.5 + 18.75 = 56.25 > 50, i.e. grade is the only thing between it and the bar (verify with ep_score_math, not done).
- Other tables to check for rows w/ ep_score/alerted: mi_ep_alerts, mi_ep_scan_log, mi_catalyst_tier_shadow (columns NOT confirmed: schema query denied).

## Era (from git, no prod)
- Scorer form (catalyst_rubric.py) unchanged since 2026-05-19 (8c7764c1); runtime input builder touched 2026-07-16 (REV_LINE_NAMES / find_revenue_row, 2fc9670a/86d33aba). Gate constants unchanged since 2026-05-19.
- Pass telemetry only exists from 2026-09-05: pass-side axes population = 2026-09-05 onward; downgrade-side from 2026-05-19 (verify min(created_at) on prod).
- Score scale: pre-2026-11-28 rows are scale v2 (1.25x+15, bar 65); convert before comparing. Not comparable across.

## Not done (blocked)
All prod queries: row counts, outcomes (daily bars table), ep_score/bar/alerted, rev_yoy. operator_labelled_eps.md join not done.
Needed: permission to run `ssh apollo@87.99.134.162 ... psql` read-only (SET default_transaction_read_only = on).
