# Qullamaggie breakout scorecard fixtures

- `buys.tsv` + `bars.psv.gz` — his 269 DATED breakout buys (2017-2023): the positions our own breakout / EP detector
  could date. Built by `scripts/probes/_qm_breakouts_vs_v1_1102/40_export_scorecard_fixture.py` (2026-11-02).
- `buys_undated_widened.tsv` + `bars_undated_widened.psv.gz` — 488 MORE of his positions, the ones our detector left
  undated (`undated_reason = no_event_in_window`): the buy window `lo .. hi` is known, our detector found no event in
  it. Built 2026-11-11 by `scripts/probes/_717_shape_gates_1111/20_widened_set.py` from `holdings_1024/entries.tsv`:
  1,040 undated -> window of 5 sessions or fewer 921 -> not a flicker 596 -> seen twice or more 570 -> has bars, not
  an initial holding 570 -> window ends by 2022-04-01 (era-A bar store only) 546 -> ticker and a bar in the window 537
  -> no EP-like gap in the window (open >= 9% over the prior close, the EP dating's own floor) **488**. Bars run from
  300 sessions before the first night through `hi` — none after it. The setup of each position is NOT known (the panel
  shows holdings, not why he bought): some are leveraged or index funds the list never takes, some may be other setups.
  The last three columns are the 2026-11-11 reading (on the list on any night `lo-1 .. hi-1`), not a spec.
- `mtw_bars.csv` — MTW to 2026-10-30 (breakout v1's first paper buy, "not a breakout").
- `bb_bars_2026-12-01.psv` — BB's daily bars 2025-09-02 .. 2026-12-01 from a PUBLIC source (yfinance, unadjusted;
  no prod access in the #790 build, 2026-12-04), bridged to prod: the live narrow reading on these bars at 12-01 is
  0.96, the value prod recorded on 12-02 ("swings ratio 0.96 > 0.60"). His 12-02 "clean flat base" example (#790).
- `vor_bars_2026-11-24.psv` — VOR's daily bars 2026-03-02 .. 2026-11-24 (prod `mi_daily_closes`; a copy of
  `scripts/probes/_vor_1125/vor_bars.psv`, 2026-11-25): the paper buy he called "a wide flat range", the bridge for the
  narrow reading (0.701 at 2026-11-20 — not narrow).
