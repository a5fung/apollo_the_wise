# NTSK 12-03 sector-news probe — PARTIAL (prod reads denied)

STATUS: the prod read-only SSH/psql call (news_q1.sql / news_q2.sql) was DENIED by the auto-mode classifier
("Unauthorized Access"). Not worked around. Items 1 (corpus) and 3 (historical) are NOT done. Item 2 (code) is done.
The two SQL files were written (news_q1.sql, news_q2.sql) but did not run; no .out exists.

## 1. Sector news (web only; corpus not read)
- NTSK = Netskope (network security / SASE), not Gen Digital (search returned Gen Digital noise; ignore).
- WebSearch found NO dated 12-02/12-03 2026 cybersecurity item. Nearest hits (undated or other dates, unverified for 12-03):
  - Stocktwits: PANW/CRWD/ZS lead Nasdaq-100 gains on Nvidia AI-agent safety push + security scares (undated "Monday").
  - FourWeekMBA 11-18: cyber stocks up to 11.5% ahead of Palo Alto results; DHS secretary warned of AI-scaled attacks.
  - 247wallst 09-23: Anthropic/OpenAI AI-agent warnings lifted cyber stocks.
- The actual material 12-02/12-03 item is NOT identified. Needs the corpus query (mi_catalyst_tier_shadow news_summary/grounded_head
  for cyber names on 12-02..12-03) or a dated market report.

## 2. How the system treats sector/sympathy news (code)
- Grader prompt rule 4: agents/market_intelligence/ep_detector.py:1564 — "Broad SECTOR-MOMENTUM, SHORT-SQUEEZE, or non-company-specific technical
  moves with no concrete company event = routine". Applies only when there is no concrete company event; NTSK had earnings, so rule 4 does not
  by itself apply to it.
- Demotion marker regex: catalyst_tier_shadow.py:130-135 (_DEMOTION_MARKER_RE); detect_demotion_marker :185.
- Sector confirm: sector_follow_through :201-221; thresholds SECTOR_CONFIRM_MIN_N=4, SECTOR_CONFIRM_MIN_SHARE=0.30 (:149-150). Counts other
  same-sector names on the day's crossed board (beta-confounded on flood days).
- Lattice: shadow_retier :261-300. sector_confirm has exactly ONE effect: `strong` + unscheduled + forward + sector_confirm -> game_changer
  (strong_promoted_group_repricing, :288-289). Earnings is scheduled, so it can never take this path. `routine` is promoted to `strong` only via
  demotion_marker AND concrete_event (:291-293); sector_confirm is not consulted there.
- Acting grade is resolved by ep_detector.py:2454 (_resolve_acting_catalyst_quality) -> compute_shadow_verdict/resolve_live_tier.
- The earnings scorecard (catalyst_rubric.py / catalyst_rubric_runtime.py) has no sector input at all (grep for sector/sympathy: no hits).
- Conclusion on "did NTSK get credit for sector_confirm=t, share 0.78": NO. Not in the lattice (scheduled earnings, not routine-with-demotion) and
  not in the scorecard (no sector axis). The downgrade strong->routine happened inside the scorecard gate, downstream of/independent of sector_confirm.
- What would have had to differ: (a) an unscheduled classification + forward content (not the case for a scheduled earnings print), or
  (b) a sector/news axis (or composite uplift) in the scorecard — a criterion change needing CHANGE_PROCESS + operator sign-off + N>=10 backtest.
  (Unverified against NTSK's actual shadow row since prod was not read; sector_confirm=t / share 0.78 taken from the task text.)

## 3. Historical sector_confirm=true earnings names downgraded by the scorecard
- NOT RUN (needs prod). Suggested query: mi_catalyst_tier_shadow WHERE sector_confirm AND expct_sched='scheduled', joined to audit event
  catalyst_earnings_revenue_weak_downgrade, restricted to the rubric's current-form era.
