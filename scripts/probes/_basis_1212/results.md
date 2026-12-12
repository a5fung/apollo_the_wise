# #727 family close basis — measured 2026-12-12 (for his call)
Data: prod weekly 1-minute archive (logs/cot_minutes, 4 files, sessions 11-13..12-11) + Yahoo daily bars pulled 12-12.
Scripts: basis.py (all market-days) and watch_join.py (the stored judged news-watch rows). Outputs: results.json, watch_join.json.
- The model of the live read is exact: recomputing "5 pm trade vs previous settlement" reproduces every stored close_z (median diff 0.000, 73 rows).
- All market-days (40 markets, 792): today's close vs the previous day's on a 5 pm-to-5 pm basis disagrees in direction with the live read on 111 (14%); 101 of them carry a contract mix (Yahoo daily still the old contract, 15 markets).
- Stored judged news rows since 11-13 (73): 5 would flip against/not against on 5 pm-to-5 pm — russell 12-03 x2 (z -0.04 vs +0.01, flat either way; one is a failure_full), wheat 12-03 (+1.80 vs -0.38, contract mix), copper 12-04 (+0.43 vs -0.20), swiss franc 12-04 (-0.14 vs +0.05).
- Limit: assumes the 17:15 daily bar is the 5 pm trade for every market (shown for the notes and gold); grains/livestock end trading ~14:20 ET.
- Fork (his call, verdict-affecting): (a) every market's close_z read 5 pm-to-5 pm from minute bars, as the notes now are (rec — one basis, and it removes the roll-lag mixes like wheat 12-03); (b) keep the mixed basis.
