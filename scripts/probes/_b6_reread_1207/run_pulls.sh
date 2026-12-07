#!/bin/bash
set -u
cd "$(dirname "$0")"
Q() { ssh apollo@87.99.134.162 'docker exec -i apollo-postgres psql -U apollo -d apollo -A -F "|"' < "$1"; }
Q pull_1_population.sql > pull_1.out 2> pull_1.err
Q pull_2_scanlog.sql > pull_2_scanlog.out 2> pull_2.err
Q pull_3_alerts_trades.sql > pull_3_alerts_trades.out 2> pull_3.err
Q pull_4_daily.sql | gzip > pull_4_daily.out.gz
Q pull_5_minutes_day0_post.sql | gzip > pull_5_minutes_day0_post.out.gz
Q pull_5_minutes_day0_pre.sql | gzip > pull_5_minutes_day0_pre.out.gz
Q pull_6_wide_ticks_events.sql | gzip > pull_6.out.gz
ls -la *.out *.gz *.err
