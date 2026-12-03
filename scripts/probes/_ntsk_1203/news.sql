SET default_transaction_read_only = on;
SELECT scan_date, ticker, sector, live_quality_last, shadow_tier_last, round(gap_pct_last::numeric,1) gap, live_ep_score,
       left(news_summary, 700) AS news
FROM mi_catalyst_tier_shadow
WHERE scan_date BETWEEN '2026-12-01' AND '2026-12-03'
  AND (news_summary ~* '(cyber|security|zero.trust|firewall)' OR claude_analysis ~* '(cyber|security)')
ORDER BY scan_date, ticker;
