# run ON the server through ssh, read-only (UTC window = 15:40-16:00 ET 12-28): the 15:45 position scan line
docker logs --since 2026-12-28T20:40:00Z --until 2026-12-28T21:00:00Z apollo-execution 2>&1 | grep -iE "run_partial_exits: scanning|not a trading day" | cut -c1-120
docker logs --since 2026-12-28T20:40:00Z --until 2026-12-28T21:00:00Z apollo-market 2>&1 | grep -iE "run_partial_exits: scanning|not a trading day" | cut -c1-120
