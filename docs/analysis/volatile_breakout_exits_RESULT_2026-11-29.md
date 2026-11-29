# #737 volatile breakout exits — RESULT (2026-11-29): WRITTEN NULL on daily bars

Pre-registration: `docs/analysis/volatile_breakout_exits_prereg_DRAFT_2026-11-29.md`, frozen sha256 `b8b8ee38…` with his
rulings (F1 a: choose 2017 to 2020-10-06, confirm once on 2021-24; F2 a: daily bars; F5 0.05). Run once: `run/out/choose_a.txt`
(pick hashed `bae229b3…` before the confirm), `run/out/confirm_a.txt`. Blind recount: `recount/rc_recount.out`.

## Method and population
Population: the seed-1124 breakout events of the big-winner study, thirds by 20-day daily range (f01). Confirm set
2021-24: n = 6,266 events, VOL (top third) n = 2,070, REST (bottom + middle) n = 4,193, 3 with no third. Entry = stop-buy
at the level; stop = fill − 1 daily range; 60-session horizon; unit A = R after the 20% position cap at 1% risk per event.
2025-26 not opened.

## Result (confirm 2021-24, VOL)
| Exit | Mean A | Minus live exit |
|---|---|---|
| V0 live exit (1/3 at +2R or session-3 close, 20-day trail) | −0.124 | — |
| V1 Qullamaggie's rule (the pick: 1/3 at +2R, breakeven, 10-day trail) | −0.176 | −0.052 |
| V2 a third at +1R | −0.112 | +0.012 |
| V3 half at +1R | −0.107 | +0.017 |
| V6 time stop at session 20 | −0.098 | +0.026 |
| V9 buy the close when it holds the level | −0.009 (1,023 traded) | +0.044 |

- Holm over T1-T4: none met (T1 live exit pays p 0.98; T2 pick pays p 0.97; T3 pick beats live p 0.84; T4 volatile-only p 0.59).
- Verdict row 6: **WRITTEN NULL** — "None of these exits is shown to make the volatile third pay on daily bars with a
  one-daily-range stop. That is a measurement of eight exits, not a verdict on the stocks."
- The pick won on choose (+0.10 over the live exit, 2017-20) and reversed on confirm: chosen-years gains did not carry.
- REST also loses under every exit (V0 −0.069), so the loss is not special to the volatile third (T4).
- Blind recount: V0 −0.1235, V1 −0.1759, V2 −0.1126, V3 −0.1070, V6 −0.0975 on VOL — matches to the third decimal.

## Untried (from the prereg §8)
Gap-day skip; buy the first pullback after the break; V0 without the session-3 leg; a two-step ladder (1/3 at +1R and 1/3
at +2R); no breakeven move; partials at +1.5R or +4R; stops at the base low or level − ½ daily range; a volatility-scaled
target; a different stall-cut session; smaller size instead of an exit change; V9's entry with Qullamaggie's exit; any
exit at the live day-low stop (needs breakout-day minute bars, fork F2 b).

## What this does not answer
- The stop is one daily range below the fill, never the live stop (the breakout day's low); minute bars would test that.
- Regime: run Nov 2026 in a bear phase; confirm years 2021-24 include the 2022 bear.
- 2021-24 is now spent for breakout exit work; only 2025-26 (sealed) remains clean.
