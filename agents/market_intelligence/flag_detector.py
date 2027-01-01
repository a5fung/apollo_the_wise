"""
Continuation-flag detector (Stage 1 — pure compute).

Codifies the post-runup VCP / Qullamaggie tightening flag as a daily
state-machine scan. Per-ticker metrics anchor to that ticker's own
pivot-high bar — *not* against rigid global thresholds — because the
shape of the contraction differs by stock and base age.

Five stages emitted per (ticker, scan_date):
  * unqualified  — universe / runup / proximity gates fail. Persisted, no alert.
  * WATCH        — runup present, currently consolidating near highs.
  * TIGHTENING   — at least one of {range, volume} contracting vs early-base.
  * COILED       — range AND volume contracted + small bodies + holding MAs.
  * TRIGGERED    — broke base_high on volume, from a TIGHTENING-or-better base (#146, 2026-10-11:
                   COILED today / COILED, TIGHTENING or TRIGGERED stored in the last 5 days).
                   `triggered_from` says which path licensed the read.
  * INVALIDATED  — lost base_low / SMA20 / aged out (>25 sessions).

`failed_at` / `low_after_breakout` / `undercut_after_breakout` (#354 Sunday
shadow sub-piece, 2026-09-13): observational-only columns recording WHEN a
TRIGGERED breakout later closed back under the base it broke out of, and HOW
FAR it fell — set inside `compute_flag_metrics`, right after the pivot
anchor. They never affect `stage`. See the CREATE TABLE comment on
mi_flag_candidates (db.py) for the NULL semantics of each.

`post_breakout_from` / `days_since_breakout` (#697 item 4, 2026-10-16): the flag a name
last broke out of and how many sessions ago, so the rows after the pivot re-anchors read
more than a bare `base_age_0`. Same stance - observational, set right after the pivot
anchor, read by no stage. See `_post_breakout_state` and docs/setups/htf.md.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
from datetime import date, datetime, time as _dt_time, timedelta
from functools import lru_cache
from statistics import median as _median_stat
from typing import Any, Optional

from agents.market_intelligence.parabolic_detector import _sma
from shared import telegram_format as tf
from shared.env_flags import env_is_true

logger = logging.getLogger(__name__)

_SCAN_CONCURRENCY = 8       # bound per-ticker history fetches
_HISTORY_DAYS     = 262     # TRADING days (2026-09-05: get_recent_daily_history now counts rows,
                            # not a calendar span — see its docstring). 262 = the MEDIAN the old
                            # calendar filter actually delivered (it ranged 258-263 with holidays),
                            # chosen over the 260 its own comment claimed because this change is
                            # about making the COUNT honest, not about moving the window: 260 would
                            # shift live behaviour for no evidenced reason. Operator-approved
                            # 2026-09-05. Measured either way: of 405 replayed (ticker, date) pairs
                            # 116 got a window 1-3 rows different and ALL 116 produced an identical
                            # stage and reason, and the direction is one-sided — fewer rows can only
                            # LOWER the 52-week high the Stage-2 gate reads, so weakly more
                            # permissive, never stricter.
                            # Enough for the 200d MA + 52w-high Stage-2 gate. (Below ~200 trading rows,
                            # sma_200 goes silently None / dead — advisor 6/27, #381 class.)

# ── Universe / runup gates ──────────────────────────────────────────────────
_PIVOT_LOOKBACK_DAYS = 25       # Walk back this far to find pivot-high bar
# #592 (2026-09-27): how many CALENDAR days back a ticker's last anchored row may be and still seed
# the stable anchor — derived from the lookback (sessions -> calendar days, plus a week of holidays)
# so a name out of the scan for a week keeps its top; the finder ignores a carried top outside
# its own lookback anyway. Was 5 days, sized for a weekend.
_PIVOT_CARRY_DAYS = math.ceil(_PIVOT_LOOKBACK_DAYS * 7 / 5) + 5
_PIVOT_HIGH_BAND     = 0.02     # Volume candidate's high must be within 2% of max_high
                                # (was 0.05 — VECO 5/06 case: 5/5 high $52.16 was 2.4%
                                # below period max $53.43 with 3M vol vs 1.5M at the
                                # max-high bar (4/24). Pivot wrongly reset to 5/5 →
                                # base_age=0 → unqualified the day before VECO's +25%
                                # breakout. Tightening keeps non-near-max-high bars
                                # from stealing pivot via volume alone. True blow-off
                                # shooting stars are typically <2% off max anyway.)
_PIVOT_WALK_THRESHOLD = 0.01    # Stable-anchor floor: walk pivot forward only
                                # when the current lookback's max_high beats prior
                                # pivot by ≥ this fraction OR by ≥ 0.25 × ATR-14
                                # (whichever is larger — see _PIVOT_WALK_ATR_MULT).
                                # 1% on $5 stock = 5¢; on a high-ATR runup name
                                # 5¢ is one tick of noise. ATR-relative arm makes
                                # the gate methodology-aware.
_PIVOT_WALK_ATR_MULT = 0.25     # Stable-anchor ATR component. 0.25 × ATR-14 ≈
                                # quarter of a typical day's range. For a $50
                                # name with ATR $5, that's $1.25 (2.5%) vs the
                                # flat 1% floor of $0.50 — the higher gate wins.
                                # For a $100 / ATR $2 name (low vol), flat 1%
                                # = $1 wins over $0.50. Whichever is harder to
                                # cross by accident.
# HTF flagpole (SOURCED — O'Neil/Minervini/Qullamaggie, operator_shared_notes.md 2026-06-22).
# REPLACES the n=1 "50%/60d" (a single-case pick, first commit 2026-05-01, never validated — the
# exact reason Family-A was split into the sourced setups). Spec: flagpole ≥90% in ~8wk.
_RUNUP_LOOKBACK_DAYS = 40       # ~8-wk pole window (spec: C≥1.9×C₄₀ / High₄₀≥1.9×Low₄₀)
_RUNUP_MIN_RATIO     = 1.90     # pivot_high / 40d_low ≥ 1.9×  (flagpole ≥ 90%)
_FLAG_DEPTH_MIN      = 0.75     # flag's ABSOLUTE low ≥ 0.75×pivot_high (≤25% pullback — the "tight")
# Flagpole DATA-ARTIFACT guard (Gemini 6/27; htf.md "Flagpole data-artifact"): a one-session CLOSE jump above
# `_POLE_ARTIFACT_JUMP`x on LESS than `_POLE_ARTIFACT_VOL_MULT`x the window's mean volume is a split / bad tick, not a
# pole. Named here (they were inline literals) so the consolidation-breakout module imports them instead of
# mirroring the numbers. NOT the same rule as the pole-volume confirmation below (a spike day at >= 2.0x), which
# merely shares the value.
_POLE_ARTIFACT_JUMP     = 1.50
_POLE_ARTIFACT_VOL_MULT = 2.0
# Liquidity / tradability floors (sourced HTF spec; VERIFY 6/28 found the $5M dollar-vol universe floor does
# NOT cover them). TUNABLE named constants — value + rationale live in docs/setups/htf.md. _HTF_MIN_ADV is a
# standard liquidity floor (firm). _HTF_MIN_ADR is a STARTING value — 4% is NOT canonical (sources run 3-6%),
# so it is DATA-GATED for review once the breakout-shadow accrues real HTF winners (data_gated_reviews.yaml).
_HTF_MIN_ADV_SHARES  = 500_000  # avg daily VOLUME floor (shares), trailing _LIQ_WINDOW
_HTF_MIN_ADR_PCT     = 0.04     # avg daily RANGE floor (high-low)/close — STARTING value, data-gated tune
_LIQ_WINDOW          = 20       # trailing sessions for the ADV / ADR average
_HTF_BREAKOUT_TARGET_R = 3.0    # #356 Phase 3 shadow: "capture" = fwd MFE ≥ 3R (the settle threshold)
_HTF_SETTLE_WINDOW = 12         # forward trading bars for the HTF breakout settlement


def _htf_settle_from_bars(bars, entry_idx, *, entry_price, stop, target_r=_HTF_BREAKOUT_TARGET_R,
                          window=_HTF_SETTLE_WINDOW):
    """#356 Phase 3 — settle one HTF breakout-shadow row from daily bars. Delegates the capture/stop/
    open WALK + fwd_mfe_r to anticipation.entry_bet_outcome (F11 dedup — the single source for THAT
    scan loop; entry_price=entry_price AND include_entry_bar=True because the HTF entry FILLS at
    base_high — a stop-limit-buy — NOT the bar close, entry_bet_outcome's default, and the BREAK DAY
    itself is in the forward window since the fill is intraday). #402(4) docstring fix: NOT a thin
    wrapper — entry_bet_outcome returns only (outcome, fwd_mfe_r); realized_r (capture=+target_r /
    stop=-1.0 / open=mark-to-window at the window end) is a SEPARATE branch computed HERE, not
    delegated. Capture credited on a same-bar high>=tgt tie. bars are db_rows_to_bars dicts with
    c/h/l.

    THREE RETURN SHAPES, and the caller must tell the last two apart (#667):
      {outcome, fwd_mfe_r, realized_r}          — settled.
      None                                      — TEMPORARY abstain: the forward window is not
                                                  complete yet. Retry on the next run.
      {"outcome": None, "abstain_reason": str}  — PERMANENT abstain: the fill itself was
                                                  impossible (break-day low above our stop-limit
                                                  entry). No number of forward bars fixes it; the
                                                  row must be MARKED, never settled."""
    from agents.market_intelligence.anticipation import entry_bet_outcome
    entry = float(entry_price)

    # ── #667: REFUSE A FILL WE COULD NOT HAVE GOT ────────────────────────────────────────
    # The HTF entry is a stop-limit BUY at base_high. It can only fill if the break day
    # actually TRADED at or below that price. When the day's LOW is above our entry the stock
    # gapped straight over the order — the limit blocks it, and any real fill would have been
    # at a WORSE price (the open), which is a different trade from the one recorded.
    #
    # This was not hypothetical: CDNA 2026-07-31 was booked at 40.47 on a break day whose low
    # was 40.67, and it was the ONLY `capture` in the whole table. The settler passed
    # include_entry_bar=True and never compared the entry to that bar's low, so the single win
    # in the evidence base was a trade nobody could have entered.
    #
    # Abstain PERMANENTLY rather than return None: None means "not enough forward bars yet,
    # retry next run", and this can never become bookable no matter how many bars arrive.
    low = bars[entry_idx].get("l") if entry_idx < len(bars) else None
    if low is not None and float(low) > entry:
        return {"outcome": None,
                "abstain_reason": f"unfillable_entry_{entry:.2f}_below_break_low_{float(low):.2f}"}

    bet = entry_bet_outcome(bars, entry_idx, stop, target_r=target_r, window=window,
                            entry_price=entry, include_entry_bar=True)
    if bet is None:
        return None
    out, fwd_mfe_r = bet
    if out == "open" and (len(bars) - 1 - entry_idx) < window:
        return None   # not enough forward bars yet — abstain, retry next run
    if out == "capture":
        realized_r = target_r
    elif out == "stop":
        realized_r = -1.0
    else:   # mark-to-window: unrealized R at the window end
        end = min(entry_idx + window, len(bars) - 1)
        risk = entry - stop
        realized_r = (bars[end]["c"] - entry) / risk
    return {"outcome": out, "fwd_mfe_r": round(fwd_mfe_r, 2),
            "realized_r": round(realized_r, 2)}


HTF_SHADOW_NOTIONAL = 100_000.0   # fixed notional for the HTF breakout SHADOW sizing (R is equity-independent)
_HTF_MAX_LOSS_PCT = 0.08          # the HTF cap (sourced 5-8%); prefer a tighter stop, flag if base_low exceeds


def prepare_htf_breakout_order(*, base_high, base_low, sma_10=None, sma_20=None,
                               regime_record=None, notional=None):
    """#356 Phase 3 — the would-be HTF breakout-entry order SHAPE (SHADOW; NEVER submitted). Lives in
    flag_detector (intelligence-side, PURE MATH) NOT broker/ — the shadow computes the shape but submits
    nothing, so it must not import across the execution boundary (#154/#296 http split). Entry = base_high
    (a stop-limit BUY); stop = the TIGHTEST of {base_low, sma_10, sma_20} within the 5-8% cap; sizing off a
    FIXED notional. The reject gates become would_reject_reason (the row is ALWAYS returned — the shadow
    wants the rejects). Returns (spec, would_reject_reason); would_reject_reason is None on a clean order."""
    from agents.market_intelligence.constants import vix_scaled_risk_pct, RISK_PCT
    notional = float(notional) if notional is not None else HTF_SHADOW_NOTIONAL
    entry = float(base_high)
    would_reject = None
    cands = [(k, float(v)) for k, v in
             (("base_low", base_low), ("sma_10", sma_10), ("sma_20", sma_20))
             if v is not None and float(v) < entry]
    if not cands:
        stop = round(entry * (1 - _HTF_MAX_LOSS_PCT), 2)
        stop_kind = "synthetic_cap"
        would_reject = "no_valid_stop_below_entry"
    else:
        within = [(k, s) for k, s in cands if (entry - s) / entry <= _HTF_MAX_LOSS_PCT]
        # #402(4): within/cands collapse — max() over whichever list is non-empty; "tightest within
        # the cap" if any qualify, else "tightest available (still > cap)" and flag the reject.
        stop_kind, stop = max(within or cands, key=lambda x: x[1])
        if not within:
            would_reject = "stop_distance_gt_8pct"
    risk_per_share = entry - stop
    min_risk = entry * 0.02
    if risk_per_share < min_risk:
        risk_per_share = min_risk   # 2% floor — guards a near-zero stop from oversizing
    # #456 — this HTF shadow site is DELIBERATELY NOT folded into the regime map
    # (operator-ruled 2026-07-26: "we're not enabling HTF to live money yet, so
    # leave to old for now is fine"). It stays on the pre-#456 VIX+halve formula
    # regardless of REGIME_SIZING_ENABLED.
    #
    # Why folding it would be a net negative today: this function's only caller
    # (the intraday scan below) passes `regime_record=None`, so the fold would
    # pin the shadow at the 0.25x floor permanently — no regime signal reaches
    # it either way, so there is nothing to gain.
    #
    # And the cost is NOT the "uniform scale" it looks like: `max_position =
    # notional * 0.20` currently clamps every stop distance under ~5% to the
    # SAME share count, so folding changes the ratio non-uniformly — measured
    # 0.625x / 0.415x / 0.250x / 0.248x at 2 / 3 / 5 / 8% stops. That would put a
    # discontinuity in the #356 dataset for no benefit. (The graded edge itself
    # is safe either way — mi_htf_breakout_shadow settles on realized_r, which
    # is share-count independent — but shares/position_size/risk_dollars shift.)
    #
    # Revisit when this path is wired to a real regime AND HTF is a money path.
    vix_value = regime_record.get("vix") if regime_record else None
    risk_pct = vix_scaled_risk_pct(vix_value, base_pct=RISK_PCT)
    if regime_record and regime_record.get("qqq_ema_bullish") is False:
        risk_pct *= 0.5
    risk_dollars = notional * risk_pct
    shares = math.floor(risk_dollars / risk_per_share) if risk_per_share > 0 else 0
    max_position = notional * 0.20
    if shares * entry > max_position:
        shares = math.floor(max_position / entry)
    if shares < 1 and would_reject is None:
        would_reject = "size_lt_1_share"
    # stop-limit BUY limit: 0.5% or $0.02 above entry (inlined from order_manager.stop_limit_buy_price —
    # a pure formula; importing the broker module would cross the execution boundary, #154).
    limit_price = round(max(entry * 1.005, entry + 0.02), 2)
    spec = {
        "entry_price": round(entry, 2),
        "limit_price": limit_price,
        "stop_loss_price": round(stop, 2),
        "stop_kind": stop_kind,
        "max_loss_pct": round((entry - stop) / entry, 4),
        "risk_per_share": round(risk_per_share, 2),
        "risk_dollars": round(max(shares, 0) * risk_per_share, 2),
        "shares": max(shares, 0),
        "position_size": round(max(shares, 0) * entry, 2),
        "notional_basis": notional,
    }
    return spec, would_reject


# ── #396 HTF Phase 4 — EMA-trail MANAGEMENT shadow (sourced docs/setups/htf.md "Management,
# Phase 4, shadow"): scale 33-50% into strength day 3-5 -> breakeven -> trail the runner on the
# 10/20 EMA (exit only on a daily CLOSE below) -> hard max-loss 5-8% (already the Phase 3
# stop_loss_price, computed via _HTF_MAX_LOSS_PCT above — reused as-is, no new stop constant).
# This REPLACES Phase 3's fixed-3R capture/stop bet (_htf_settle_from_bars) with the ACTUAL
# sourced management lifecycle for a SEPARATE, richer readout — Phase 3's simple bet keeps
# settling unchanged (a different question: "would a fixed-target bet have paid off" vs this
# Phase 4 question: "what would the sourced scale-out+trail protocol actually have done").
_HTF_MGMT_TRAIL_MODE = "ema_10_20"      # sourced: "trail the runner on the 10/20-day EMA"
_HTF_MGMT_SCALE_FRACTION = 0.40         # sourced range 33-50%; STARTING mid-range value (mirrors
                                        # _HTF_MIN_ADR_PCT's sourced-range convention above) — a
                                        # point WITHIN the cited range, not an invented number.
                                        # Tunable within [0.33, 0.50] via this named constant.


def _htf_management_replay(bars, entry_idx, *, entry_price, initial_stop, shares,
                           scale_fraction=_HTF_MGMT_SCALE_FRACTION,
                           trail_mode=_HTF_MGMT_TRAIL_MODE):
    """#396 HTF Phase 4 — replay the SOURCED management lifecycle (scale-out day 3-5 ->
    breakeven -> 10/20 EMA trail-exit) forward from `entry_idx` over `bars` (db_rows_to_bars
    shape: date/o/h/l/c/v, ascending). Pure, idempotent, FULL RECOMPUTE from the raw bars each
    call — no incremental state is trusted across runs (restart-safe by construction: the only
    ground truth is price history + the immutable entry spec).

    Drives broker.exit_logic.apply_daily_exit_step ONE FORWARD DAY AT A TIME (mirrors exactly
    how the live tracker calls it, just batched into one replay instead of one DB round-trip per
    day) with trail_mode/scale_fraction opted in; the entry day itself (`bars[entry_idx]`) is
    EXCLUDED from the trail window by that function's own alert_date semantics (today<=alert_date
    skips) — consistent with the live SMA-trail path.

    Returns None if risk_per_share <= 0 or shares <= 0 (bad/degenerate spec — abstain, matches
    _htf_settle_from_bars' contract). Otherwise, even with ZERO forward bars available yet
    (entry_idx is the last bar in `bars`) returns status='open' with just the synthetic 'entry'
    event — the caller re-calls next run once more bars land:
      {status, remaining_shares, partial_taken, breakeven_active, events, realized_r,
       last_bar_date}
    status ∈ 'open' (still running — recompute next call) / 'closed_trail_exit' /
      'closed_hard_stop'. events is an ordered list of {date, type, ...} dicts, type ∈
      'entry' / 'scale_out' / 'breakeven' / 'trail_exit' / 'hard_stop_exit' — the literal
      entry->scale->BE->trail-exit lifecycle. realized_r is total realized PnL (across the
      scale-out + any close) / (risk_per_share * initial shares); None while nothing has
      realized yet (still fully open, no exits booked)."""
    from datetime import date as _date
    from agents.market_intelligence.broker.exit_logic import iter_exit_ladder, seed_exit_state  # exec-boundary-ok: exit_logic is PURE exit-ladder math (no Alpaca client, no trade-state I/O) — the #396 management SHADOW reuses the tested ladder rather than re-implementing it (F11 discipline)

    entry_price = float(entry_price)
    initial_stop = float(initial_stop)
    shares = float(shares)
    risk_per_share = entry_price - initial_stop
    if risk_per_share <= 0 or shares <= 0:
        return None

    entry_date = _date.fromisoformat(bars[entry_idx]["date"])
    # #445: seed + carry live in the ONE driver; this consumer keeps only its
    # events fold (entry->scale->BE->trail-exit vocabulary).
    state = seed_exit_state(alert_date=entry_date, entry_price=entry_price,
                            hard_stop=initial_stop, remaining_shares=shares)
    events = [{"date": entry_date.isoformat(), "type": "entry",
               "price": round(entry_price, 4), "shares": shares}]
    status = "open"
    last_bar_date = entry_date
    last_step = None
    was_breakeven = False  # pre-step snapshot, carried by the fold (seed = False)

    fwd = ((_date.fromisoformat(b["date"]), b) for b in bars[entry_idx + 1:])
    for i, today, step in iter_exit_ladder(state, fwd, trail_mode=trail_mode,
                                           scale_fraction=scale_fraction):
        last_step = step
        last_bar_date = today

        if step.partial_fired:
            events.append({"date": today.isoformat(), "type": "scale_out",
                           "price": step.partial_price, "shares": step.partial_shares,
                           "pnl": step.partial_pnl})
            if step.new_breakeven_active and not was_breakeven:
                # breakeven activates ATOMICALLY with the scale-out in this model (same
                # apply_daily_exit_step step) — a distinct dated event per the spec's
                # entry->scale->BE->trail-exit vocabulary, not a separate trigger day.
                events.append({"date": today.isoformat(), "type": "breakeven",
                               "stop": entry_price})
        was_breakeven = step.new_breakeven_active

        if step.closed:
            status = "closed_hard_stop" if step.close_reason == "stop_hit" else "closed_trail_exit"
            events.append({"date": today.isoformat(),
                           "type": "hard_stop_exit" if status == "closed_hard_stop" else "trail_exit",
                           "price": step.close_price, "shares": step.close_shares,
                           "pnl": step.close_pnl})

    total_pnl = last_step.new_total_pnl if last_step is not None else 0.0
    risk_dollars_basis = risk_per_share * shares
    realized_r = round(total_pnl / risk_dollars_basis, 4) if risk_dollars_basis > 0 else None
    return {
        "status": status,
        "remaining_shares": state["remaining_shares"],
        "partial_taken": state["partial_taken"],
        "breakeven_active": state["breakeven_active"],
        "events": events,
        "realized_r": realized_r,
        "last_bar_date": last_bar_date,
    }


# The stages the M&A screen + the deal-pin backstop run on: every stage the scan names to the
# operator (#598, 2026-10-04: TIGHTENING added — a buyout-pinned name reads as a perfect
# TIGHTENING base and reached the board and the NEW TODAY block). WATCH stays unscreened.
_MNA_SCREENED_STAGES = ("TIGHTENING", "COILED", "TRIGGERED")


def _demote_unqualified(r: dict, reason: str) -> None:
    """Demote a scored row to `unqualified` in place (M&A news screen / deal-pin backstop), keeping the scored stage in
    `original_stage` for the audit row. ONE place for the invariant that a demoted row carries no TRIGGERED licence
    (#146): it was not TRIGGERED, so `triggered_from` must not survive on it."""
    r["original_stage"] = r["stage"]
    r["stage"] = "unqualified"
    r["triggered_from"] = None
    r["reason"] = reason


# Deal-pin M&A signature (Layer 3): once price is pinned at an announced
# deal value, daily ranges collapse to bid-ask noise (~0.2-0.5%). Real
# VCPs run 1.5-3% even when tight, so a strict 0.5% threshold has
# near-zero false-positive risk.
_DEAL_PIN_LOOKBACK_DAYS          = 10
_DEAL_PIN_RANGE_THRESHOLD        = 0.005
_DEAL_PIN_MIN_SUB_THRESHOLD_DAYS = 5

# Layer 3b — FRESH deal pins (#502, operator-signed 2026-07-24). The rule above
# needs a 10-session median under 0.5%, which a days-old deal structurally cannot
# reach: its window still holds the pre-announcement volatility. Measured over the
# table's lifetime it had fired 5 times ever, and caught KALV ~29 days AFTER its
# first 4-session COILED leak; ATAI/CCRN/PAYO leaked and were never caught.
#
# A fresh pin is instead a two-axis conjunction — price welded in a narrow band
# AND a preceding announcement-sized volume event. Either axis alone is ambiguous
# (a quiet coil is also narrow; a gapper is also heavy), the pair is not. Over a
# 405-row replay the two populations do not overlap: every fresh pin >= 12.6x
# spike, every non-pin <= 2.9x, and the nearest non-pin by band (HUM, +25.7% over
# the next 20 sessions) sits at 3.07% band / 1.0x spike. Band in {2.0, 2.5, 3.0}
# crossed with spike in {5, 10} all select the same 11 rows, so neither threshold
# is load-bearing. Full evidence: docs/analysis/htf_deal_pin_fresh_2026-07-24.md.
_FRESH_PIN_BAND_DAYS       = 5      # sessions the price must stay welded across
_FRESH_PIN_BAND_MAX        = 0.025  # (max high - min low) / avg close
_FRESH_PIN_VOL_EVENT_DAYS  = 10     # window the announcement volume must fall in
_FRESH_PIN_VOL_BASE_START  = 11     # baseline ADV window (1-indexed, inclusive)
_FRESH_PIN_VOL_BASE_END    = 40
_FRESH_PIN_VOL_SPIKE_MIN   = 5.0    # max event volume / baseline ADV

# Layer 3 STICKY carry (#502 refinement, 2026-08-06). Measured a 2-3 session
# HOLE between layer 3 aging out (the announcement volume event falls out of
# its 10-session window on session 11) and layer 2 reaching its 10-session
# median < 0.5% (needs ~session 13). ATAI leaked COILED on 07-30 and 07-31 in
# that hole. Bridges it with margin, no new persistent state — see
# _evaluate_fresh_pin's docstring for the mechanism and its release condition.
_FRESH_PIN_STICKY_SESSIONS = 5

# Deep enough to serve BOTH evaluators from one fetch (mature rule reads the
# first _DEAL_PIN_LOOKBACK_DAYS rows; the fresh rule needs the ADV baseline).
_PIN_HISTORY_DAYS          = _FRESH_PIN_VOL_BASE_END
# (Removed 2026-06-27: the #80 runup-scaled proximity band — superseded by the
# HTF flat ≤25% absolute-low depth gate. #80 relaxed the band to ~35% for high-
# runup names, right for a generic flag but wrong for HTF where ≤25% is the
# "tight". Generic-flag recall is now Anticipation's. Rationale at the depth gate.)

# ── Tightening gates ────────────────────────────────────────────────────────
_RANGE_CONTRACTION_MAX = 0.75   # recent_5d / early_5d TR%   — ≤ 0.75 = tight
_VOL_CONTRACTION_MAX   = 0.70   # recent_5d / early_5d vol   — ≤ 0.70 = drying up
_BODY_TIGHTNESS_MAX    = 0.50   # |close-open| / ATR14       — small bodies
_BREAKOUT_VOL_RATIO    = 1.50   # today_vol / 20d_avg_vol    — TRIGGERED gate

# ── Fresh-tightening gates (parallel COILED path for short bases) ───────────
# Fires when last 2 bars are clearly tighter than the post-runup volatility,
# even when base_age is too short for the early-vs-recent window math to
# separate. OKLO 5/4 surfaced the gap: bars 1 and 2 of a 6d base are still in
# both early and recent windows so the ratio sticks near 1.0, but the user
# sees "past 2 sessions are coiling." Fresh path captures that signal directly.
_FRESH_TIGHT_RATIO_MAX     = 0.6   # max(2bar TR%) / ATR14% — ≤ 0.6 = clearly tight
_FRESH_TIGHT_BASE_AGE_MIN  = 4     # relaxed from _BASE_AGE_MIN_COILED (6)

# ── Stage gates ─────────────────────────────────────────────────────────────
_BASE_AGE_MIN_WATCH   = 3
_BASE_AGE_MIN_COILED  = 6
_BASE_AGE_MAX         = 25      # > 25 sessions → INVALIDATED (stale base)
_COILED_LOOKBACK_DAYS = 5       # the TRIGGERED licence window: stored labels of the last N CALENDAR days
                                # (db.get_recent_flag_stages) - see `_TRIGGER_LICENCE`; the name predates #146
_TIGHTNESS_WINDOW     = 5       # base's last N bars vs its first N (range / volume contraction ratios);
                                # the short-base DISPLAY cutoff (`_SHORT_BASE_MAX`) follows it
_ATR_WINDOW           = 14
_SMA10_WINDOW         = 10
_SMA20_WINDOW         = 20
_SMA50_WINDOW         = 50      # HTF Stage-2 trend filter (spec: above 10/20/50)
_SMA200_WINDOW        = 200     # Stage-2 long-term trend (above it = a leader, not a crash-recovery)
_STAGE2_NEAR_HIGH_MIN = 0.75    # pole top must be >= 75% of the 52w high (near highs, not -90% in a hole)

_STAGE_ORDER = ("unqualified", "WATCH", "TIGHTENING", "COILED", "TRIGGERED")


def stage_after_hold(
    proposed: str,
    yesterday_stage: Optional[str],
    yesterday_was_held: bool = False,
) -> tuple[str, Optional[str]]:
    """The hysteresis step, pure. Returns `(stage, held_from_stage)`.

    A downgrade against YESTERDAY'S STORED stage is held ONE day — the documented rule
    (`docs/setups/flag_continuation.md` "Hysteresis"). `yesterday_was_held` says yesterday's stored
    row was itself a hold (`held_from_stage IS NOT NULL`): a hold is never followed by a hold, so
    the reading the detector actually made today stands. Before #697 item 5 (2026-10-11) this flag
    did not exist and the stored (already held) stage was fed back in as `yesterday_stage`, so the
    hold re-armed every night until INVALIDATED or a pivot reset (htf_scope G4: 12 of 16 TRIGGERED,
    21 of 40 COILED and 11 of 102 TIGHTENING rows in the 60-day window were holds).

    Not a stricter or looser rule — a hold of exactly one night. Upgrades, equal stages, a
    missing/unknown yesterday and INVALIDATED (never reaches here) are untouched. Deliberately NOT
    "compare against yesterday's RAW read": that would re-hold a second-step downgrade (held COILED,
    raw TIGHTENING yesterday, raw WATCH today -> held at TIGHTENING), which is a hold following a hold.
    """
    if (
        not yesterday_was_held
        and yesterday_stage
        and yesterday_stage in _STAGE_ORDER
        and proposed in _STAGE_ORDER
        and _STAGE_ORDER.index(proposed) < _STAGE_ORDER.index(yesterday_stage)
    ):
        return yesterday_stage, proposed
    return proposed, None


# ── #146 UNPARKED (operator ruling 2026-10-11): which stored label licenses a breakout to read TRIGGERED ─────────────
#
# A breakout (close over the base's highest close on >= 1.5x the base's recent volume) reads TRIGGERED when it is
# LICENSED: COILED today, or a stored label in the last `_COILED_LOOKBACK_DAYS` calendar days from this table, strongest
# first. The first entry that matches names the bucket stamped on the row (`mi_flag_candidates.triggered_from`), so the
# operator can split performance per path (htf.md "Bucket the TRIGGERED reads"):
#   'coiled'      the SHIPPED path - COILED today or a COILED label in the window
#   'tightening'  a TIGHTENING label in the window and no COILED (the #146 path)
#   'retrigger'   only an earlier TRIGGERED label in the window (page 146_detection_page section 2: 5 of the 101 extras)
# Stored labels count whether or not the stored row was itself a hold - exactly arm B of the detection page.
#
# THE ONE-LINE REVERT: `_TRIGGER_LICENCE = (("COILED", "coiled"),)` restores the shipped rule bit for bit (the
# same-day COILED half lives in `trigger_licence`, not here, and is never behind the flag). tests/test_146_unpark_*.
_TRIGGER_LICENCE: tuple[tuple[str, str], ...] = (
    ("COILED", "coiled"),
    ("TIGHTENING", "tightening"),
    ("TRIGGERED", "retrigger"),
)
# The closed vocabulary of the stamp, independent of the table above: after a revert the already-stored
# 'tightening' / 'retrigger' rows still need their labels. ONE table: its keys ARE the buckets (in display order), its
# values the plain words (`triggered_from_label`), so a bucket cannot exist without a label.
_TRIGGERED_FROM_LABELS = {"coiled": "from COILED", "tightening": "from TIGHTENING", "retrigger": "re-trigger"}
TRIGGERED_FROM_BUCKETS: tuple[str, ...] = tuple(_TRIGGERED_FROM_LABELS)


def trigger_licence(coiled_today: bool, recent_stages: Optional[list[str]]) -> Optional[str]:
    """PURE. The bucket that licenses a breakout to read TRIGGERED, or None when nothing does.

    `recent_stages` = the stored labels of the last `_COILED_LOOKBACK_DAYS` calendar days, most recent last (every
    stored row, so it also holds WATCH / INVALIDATED / unqualified days: the test is MEMBERSHIP, not "yesterday").
    Precedence is `_TRIGGER_LICENCE` order, with COILED today first: coiled > tightening > retrigger.
    """
    if coiled_today:
        return "coiled"
    window = recent_stages[-_COILED_LOOKBACK_DAYS:] if recent_stages else ()
    for label, bucket in _TRIGGER_LICENCE:
        if label in window:
            return bucket
    return None


# Recency window for "is this a fresh pullback / support test?" Replaces
# day_low (cumulative high-water) with min(low) over last K minutes per
# advisor 2026-05-26 review + #124 backward-check data. Distribution of
# today's 27 events showed median staleness 31min, max 367min; K=30
# preserves bulk of legitimate touches while blocking stale tails.
# Applies to BOTH #95 support-test and #96 MA-pullback.
_INTRADAY_TOUCH_RECENCY_MIN = 30


async def _recent_low_in_window(
    ticker: str, scan_time: datetime, k_minutes: int = _INTRADAY_TOUCH_RECENCY_MIN,
) -> tuple[Optional[float], Optional[datetime]]:
    """Fetch 1-min bars over last k_minutes and return (min_low, low_time).

    Returns (None, None) on fetch failure or no bars in window — caller
    should skip the ticker for the current scan.

    Cost note: 1 Polygon API call per ticker per scan tick. Invoked only
    AFTER existing snapshot-based gates pass, so cost is bounded to
    actual alert candidates (~5-10/scan), not the full watchlist (~25).
    """
    from agents.market_intelligence.collector import _polygon_get
    end_ms = int(scan_time.timestamp() * 1000)
    start_ms = end_ms - (k_minutes * 60_000)
    try:
        data = await _polygon_get(
            f"/v2/aggs/ticker/{ticker}/range/1/minute/{start_ms}/{end_ms}",
            {"adjusted": "true", "sort": "asc", "limit": 100},
        )
    except Exception as e:
        logger.debug(f"recent-low fetch failed for {ticker}: {e}")
        return None, None
    bars = data.get("results") or []
    if not bars:
        return None, None
    lowest = min(bars, key=lambda b: b["l"])
    low_time = datetime.fromtimestamp(lowest["t"] / 1000, tz=scan_time.tzinfo)
    return float(lowest["l"]), low_time


# ─────────────────────────────────────────────────────────────────────────────
# Helpers (operate on ascending OHLCV row lists)
# ─────────────────────────────────────────────────────────────────────────────

def _wilder_tr(bar: dict, prev_close: Optional[float]) -> float:
    """Wilder's true range: max(H-L, |H-C_prev|, |L-C_prev|).

    Falls back to H-L for the first bar in a window (no prev_close available).
    Full-TR computation is non-negotiable for a VCP detector — close-only
    approximations let stocks with wild intraday whips look "tight" if the
    closes happen to land flat. `mi_daily_closes` carries H/L per the
    2026-04-25 OHLC backfill.
    """
    h = float(bar["high_price"])
    l = float(bar["low_price"])
    if prev_close is None:
        return h - l
    pc = float(prev_close)
    return max(h - l, abs(h - pc), abs(l - pc))


def _atr_14(rows: list[dict], end_idx: int) -> Optional[float]:
    """Simple-mean ATR-14 ending at end_idx. Wilder-smoothed EMA overkill for
    the tightness reference point; mean of the last 14 TRs is fine and
    matches what the eyeball-tightness check is comparing against."""
    if end_idx < _ATR_WINDOW:
        return None
    trs = []
    for i in range(end_idx + 1 - _ATR_WINDOW, end_idx + 1):
        prev_close = float(rows[i - 1]["close"]) if i > 0 else None
        trs.append(_wilder_tr(rows[i], prev_close))
    return sum(trs) / len(trs) if trs else None


# RMV ratio-to-baseline calibration. FLOOR = the recent/baseline NTR ratio at which the spring is
# fully coiled (RMV=0); CEILING = the ratio at which volatility is expanding (RMV=100). These are
# CALIBRATABLE from the operator's anticipation-labeling pass (the worksheet that revealed the old
# min-max form was minting false coils) — start at the creator's suggested 0.4 / 1.5.
_RMV_FLOOR = 0.4
_RMV_CEILING = 1.5
# Recent-window NTR floor (percent): if every recent bar's NTR is below this, the recent window is
# range-dead (trading halt / frozen feed / zero-tick days), NOT a coiled spring — return None, not a
# phantom rmv 0 (Gemini-confirmed 2026-06-27). 0.05% sits safely under real ultra-tight coils
# (PAYO 0.14%, NUVL 0.15%) yet above any genuinely halted 3-bar stretch.
_RMV_DEAD_NTR_FLOOR = 0.05


def _ntr(bar: dict, prev_close: Optional[float]) -> Optional[float]:
    """Normalized True Range — the gap-aware Wilder TR as a percent of close. Normalizing by close
    makes RMV price-level neutral (a $10 and a $500 name map onto the same 0-100 scale, no skew).
    Returns None when close is non-positive (degenerate / bad bar)."""
    close = float(bar["close"])
    if close <= 0:
        return None
    return _wilder_tr(bar, prev_close) / close * 100.0


def _compute_rmv(
    rows: list[dict],
    today_idx: int,
    lookback: int = 15,
    current_window: int = 3,
) -> Optional[float]:
    """Relative Measured Volatility (DeepVue / TraderLion) — 0-100 contraction index, low = coiled.

    RATIO-TO-BASELINE form (creator-confirmed 2026-06-27). Compares recent micro-trend volatility to
    the rolling baseline volatility and maps the ratio onto 0-100:
        ratio = mean(NTR over last `current_window` bars) / mean(NTR over last `lookback` bars)
        RMV   = clamp( (ratio - FLOOR) / (CEILING - FLOOR) * 100,  0, 100 )
    where NTR = gap-aware Wilder TR ÷ close × 100 (price-level neutral).

    Why NOT min-max (the prior implementation): min-max normalized today's vol against the [min, max]
    of the window, so a single wide RUNUP bar owned the denominator (ATR_max) and crushed any mildly
    quiet follow-through day to ~0 — flagging "max coil" on the *exhaust* of the preceding move, not a
    real base. That false-positived every post-runup name (operator's 6/27 labeling pass: the entire
    rmv≈0 block was garbage). A ratio to the *average* baseline forces the recent window to be
    legitimately, sustainedly quiet (2-4 bars) before RMV approaches 0.

    Returns None — never 0 — when history is insufficient (today_idx < lookback), a bar's close is
    non-positive, the baseline volatility is 0, or the recent window is range-dead (every recent NTR
    below _RMV_DEAD_NTR_FLOOR — a halt / frozen / dead feed). 0 is a REAL max-coil signal, so these
    degenerate cases must be None: returning 0 there would mint a phantom coil buy on dead data.

    Recorded as telemetry (rmv_5d + rmv_15d); since 2026-06-27 rmv_15d ALSO gates #327's SHADOW
    consolidation-entry (anticipation.is_entry_tight / ENTRY_RMV_MAX) — no longer telemetry-only.
    FLOOR/CEILING are calibratable from the operator's labeling pass.
    """
    if today_idx < lookback or current_window < 1:
        return None

    # NTR for each bar across the baseline window (the recent window is its trailing tail).
    earliest = today_idx - lookback + 1
    ntrs: list[float] = []
    for i in range(earliest, today_idx + 1):
        prev_close = float(rows[i - 1]["close"]) if i > 0 else None
        v = _ntr(rows[i], prev_close)
        if v is None:
            return None  # non-positive close in the window — degenerate
        ntrs.append(v)
    if len(ntrs) < current_window:
        return None
    if max(ntrs[-current_window:]) < _RMV_DEAD_NTR_FLOOR:
        return None  # range-dead recent window (halt / frozen feed) — a void, not a coil (Gemini 2026-06-27)

    base = sum(ntrs) / len(ntrs)
    recent = sum(ntrs[-current_window:]) / current_window
    if base <= 0:
        return None  # dead / frozen feed — never a real coil, do not mint 0

    ratio = recent / base
    rmv = (ratio - _RMV_FLOOR) / (_RMV_CEILING - _RMV_FLOOR) * 100.0
    return max(0.0, min(100.0, rmv))


def rmv_none_reason(
    rows: list[dict],
    today_idx: int,
    lookback: int = 15,
    current_window: int = 3,
) -> Optional[str]:
    """#488 SHADOW — WHY did `_compute_rmv` return None (or None if it returned a value)?

    `_compute_rmv`'s None is deliberately overloaded across four degenerate causes; the
    dead-data-guard shadow compare (dead_data_guard_shadow.py) needs them SEPARATED so the
    authoritative halt flag can be judged against the ONE cause that means "dead/halted data"
    (`dead_floor`), not against insufficient history. Pure sibling — mirrors `_compute_rmv`'s
    branch order EXACTLY and NEVER changes its behavior (the guard itself is a detection
    criterion — THE LINE; tests/test_488_dead_data_guard_shadow.py pins reason-is-None ⟺
    rmv-is-not-None parity so drift between the two is caught).

    Returns:
        None                     — `_compute_rmv` returns a real value on these inputs
        "insufficient_history"   — today_idx < lookback, current_window < 1, or short series
        "degenerate_close"       — a bar in the window has a non-positive close
        "dead_floor"             — every recent-window NTR < _RMV_DEAD_NTR_FLOOR (the halt /
                                   frozen-feed / zero-tick inference this shadow measures)
        "zero_base"              — baseline mean NTR ≤ 0 (defensive; unreachable when the
                                   dead-floor branch fires first, kept for exact parity)
    """
    if today_idx < lookback or current_window < 1:
        return "insufficient_history"
    earliest = today_idx - lookback + 1
    ntrs: list[float] = []
    for i in range(earliest, today_idx + 1):
        prev_close = float(rows[i - 1]["close"]) if i > 0 else None
        v = _ntr(rows[i], prev_close)
        if v is None:
            return "degenerate_close"
        ntrs.append(v)
    if len(ntrs) < current_window:
        return "insufficient_history"
    if max(ntrs[-current_window:]) < _RMV_DEAD_NTR_FLOOR:
        return "dead_floor"
    if sum(ntrs) / len(ntrs) <= 0:
        return "zero_base"
    return None


def _compute_fresh_tightening(
    rows: list[dict], today_idx: int, base_age: int,
    recent_avg_vol: Optional[float] = None,
) -> tuple[bool, Optional[float], Optional[float]]:
    """Last-2-bar tightening relative to ATR-14, with dry-volume confirmation.

    Returns (fires, fresh_2bar_max_tr_pct, atr14_pct). `fires` is True only when:
      - base_age >= _FRESH_TIGHT_BASE_AGE_MIN
      - max(TR% of last 2 bars) ≤ _FRESH_TIGHT_RATIO_MAX × ATR14%
      - max(volume of last 2 bars) ≤ max(recent_avg_vol, 0.5 × ADV20)
        Hybrid reference: recent base avg (matches breakout_vol_ratio
        denominator at L369 — both anchor on contraction floor, not the
        climax-inflated 20d trailing) with an ADV20-floored fallback so a
        single sub-average bar in the recent window can't over-tighten the
        gate. Pure ADV20 was too lenient for post-parabolic names where
        the 20d denominator absorbs runup climax (OKLO 5/4: 14.65M vs
        ADV20 15M = 0.98 barely passing). When recent_avg_vol is None
        (e.g. base_age<2 or unknown), falls back to ADV20-only.

    Designed as a parallel path to the existing range_tight + vol_tight gate,
    not a replacement — kicks in for short bases where early/recent windows
    overlap and the ratio mechanically can't separate.
    """
    if today_idx < 20 or base_age < _FRESH_TIGHT_BASE_AGE_MIN:
        return (False, None, None)
    today = rows[today_idx]
    close_today = float(today["close"])
    if close_today <= 0:
        return (False, None, None)

    # Last 2 bars TR%
    trs_pct: list[float] = []
    for i in (today_idx - 1, today_idx):
        prev_close = float(rows[i - 1]["close"]) if i > 0 else None
        tr = _wilder_tr(rows[i], prev_close)
        c = float(rows[i]["close"])
        trs_pct.append((tr / c * 100.0) if c > 0 else 0.0)
    fresh_max_tr_pct = max(trs_pct)

    atr14 = _atr_14(rows, today_idx)
    if atr14 is None or atr14 <= 0:
        return (False, fresh_max_tr_pct, None)
    atr14_pct = atr14 / close_today * 100.0
    if atr14_pct <= 0:
        return (False, fresh_max_tr_pct, atr14_pct)

    if (fresh_max_tr_pct / atr14_pct) > _FRESH_TIGHT_RATIO_MAX:
        return (False, fresh_max_tr_pct, atr14_pct)

    vols = [float(rows[i]["volume"] or 0) for i in (today_idx - 1, today_idx)]
    adv20_window = [float(rows[i]["volume"] or 0)
                    for i in range(today_idx - 20, today_idx)]
    if len(adv20_window) != 20:
        return (False, fresh_max_tr_pct, atr14_pct)
    adv20 = sum(adv20_window) / 20
    if adv20 <= 0:
        return (False, fresh_max_tr_pct, atr14_pct)

    if recent_avg_vol is not None and recent_avg_vol > 0:
        dry_vol_ceiling = max(recent_avg_vol, 0.5 * adv20)
    else:
        dry_vol_ceiling = adv20
    if max(vols) > dry_vol_ceiling:
        return (False, fresh_max_tr_pct, atr14_pct)

    return (True, fresh_max_tr_pct, atr14_pct)


def _flag_resolved_by(rows: list[dict], pivot_idx: int, pivot_high: float, mx_idx: int) -> bool:
    """Has price LEFT the flag that formed after `pivot_idx` by the time of the new high
    at `mx_idx`?  A pole top is a high that price has not CLOSED above; the flag under it
    is resolved the moment some bar closes above it. So:
      • pole still extending (fewer than `_BASE_AGE_MIN_WATCH` bars since the pivot — no
        flag has formed) → True, the top keeps walking exactly as it always has;
      • any bar in (pivot_idx, mx_idx] CLOSED above `pivot_high` → True (resolved; a
        close-above followed days later by a higher wick still counts);
      • otherwise → False: the new high is a wick over an unresolved flag and must not
        become the pole top.
    Deliberately a CLOSE test with no volume term: volume is the TRIGGERED gate's business.
    A volume-gated version was measured first (2026-09-04) and held the anchor BELOW price
    for weeks on real pole continuations that ran on 1.3–1.5× volume (NEO +40%, RNG +16%
    above a stale pivot) — an invalid geometry. #592.
    """
    if mx_idx - pivot_idx - 1 < _BASE_AGE_MIN_WATCH:
        return True
    return any(float(rows[j]["close"]) > pivot_high for j in range(pivot_idx + 1, mx_idx + 1))


def _find_pivot_high(
    rows: list[dict],
    today_idx: int,
    prior_pivot_date: Optional[date] = None,
    prior_pivot_high: Optional[float] = None,
) -> tuple[Optional[int], Optional[float]]:
    """Find pivot index (within `rows`) and pivot_high_price.

    Lookback: 25 sessions BEFORE today (today excluded). Anchor = bar with
    highest VOLUME among those whose HIGH is within 2% of max_high in the
    lookback. High-anchored (not close-anchored) so blow-off shooting-star
    reversal days — which carry the runup's true volume climax but close
    well below their high — still get captured.

    Stable-anchor: when `prior_pivot_date`/`prior_pivot_high` are supplied
    AND the prior pivot bar still falls within the current lookback, the
    pivot is held in place unless the current max_high beats prior_pivot_high
    by at least `_PIVOT_WALK_THRESHOLD`. Prevents the pivot from walking
    forward 1¢-at-a-time on a base making slow higher-highs, which leaves
    base_age stuck near zero and starves the contraction window.
    Since #592 (2026-09-04) a decisive beat over a FORMED flag only walks the
    pivot if price has CLOSED above the pole top since the flag formed
    (`_flag_resolved_by`) — a wick over the top no longer becomes the top.

    Returns (idx_in_rows, pivot_high_price) or (None, None) if no qualifying
    bar.
    """
    earliest = max(0, today_idx - _PIVOT_LOOKBACK_DAYS)
    lookback = list(range(earliest, today_idx))   # exclude today
    if not lookback:
        return (None, None)
    max_high = max(float(rows[i]["high_price"]) for i in lookback)
    if max_high <= 0:
        return (None, None)

    # Stable-anchor branch: if prior pivot is still within the lookback AND
    # the new max_high doesn't beat it decisively, keep the prior anchor.
    # Look up the prior pivot's index by trade_date — gracefully fall through
    # to fresh re-anchor if the date isn't found (data gap, halt day).
    if (
        prior_pivot_date is not None
        and prior_pivot_high is not None
        and prior_pivot_high > 0
    ):
        prior_idx: Optional[int] = None
        for i in lookback:
            if rows[i]["trade_date"] == prior_pivot_date:
                prior_idx = i
                break
        if prior_idx is not None:
            # ATR-relative walk threshold (filed from #41): take whichever
            # is larger — the flat 1% floor or 0.25× ATR-14. Methodology-aware
            # so a high-ATR runup name needs a real beat, not just one bar
            # of normal volatility. ATR computed on bars ending at prior_idx
            # (history available up to that point); falls back to flat-only
            # if insufficient history.
            atr_at_prior = _atr_14(rows, prior_idx)
            flat_beat = prior_pivot_high * _PIVOT_WALK_THRESHOLD
            atr_beat = (atr_at_prior * _PIVOT_WALK_ATR_MULT) if atr_at_prior else 0.0
            walk_floor = prior_pivot_high + max(flat_beat, atr_beat)
            if max_high <= walk_floor:
                # No decisive break → keep prior anchor. Use the bar's actual
                # current high (in case the row was repaired after the prior
                # scan, e.g. split adjustment); the band recomputes around it.
                return (prior_idx, float(rows[prior_idx]["high_price"]))
            # #592 (2026-09-04) — a decisive HIGH alone does not resolve a FORMED flag.
            # Price must have CLOSED above the pole top since the flag formed. Before
            # this, a wick over the top that closed back inside the flag became the new
            # "pole top", the 40-session pole window slid INTO the flag, and the pole
            # re-read as a stub and was rejected for good (QLYS: +2.2% wick closing 3%
            # under the top, 94% pole → 88%, ejected, then +31% in 20 sessions; CHYM
            # 110% → 71%). Measured 06-29→09-04 over the stored candidate history: 8
            # names kept, 3 lose 1–2 rows (docs/setups/htf.md change log). No new
            # constant; a pole still extending (< _BASE_AGE_MIN_WATCH bars since the
            # pivot) walks as before.
            mx_idx = max(lookback, key=lambda i: float(rows[i]["high_price"]))
            if not _flag_resolved_by(rows, prior_idx, float(rows[prior_idx]["high_price"]), mx_idx):
                return (prior_idx, float(rows[prior_idx]["high_price"]))

    threshold = max_high * (1.0 - _PIVOT_HIGH_BAND)
    candidates = [i for i in lookback if float(rows[i]["high_price"]) >= threshold]
    if not candidates:
        return (None, None)
    pivot_idx = max(candidates, key=lambda i: float(rows[i]["volume"] or 0))
    return (pivot_idx, float(rows[pivot_idx]["high_price"]))


# ── #697 item 4 (htf_scope G3, 2026-10-16): the post-breakout state ─────────────────────────────────────────
#
# When price CLOSES above the pole top of a formed flag, the next scan re-anchors the pivot on the breakout bar
# (`_find_pivot_high` + `_flag_resolved_by`), the base window restarts at zero and the row reads a bare
# `base_age_0_below_3`: the board forgets the flag (CDNA 08-26, MRNA 09-23; 11 pushable ticker-days in 60). These
# helpers record WHICH flag the name broke out of and how many sessions ago, as two columns on the row
# (`post_breakout_from`, `days_since_breakout`). TELEMETRY ONLY: no stage, gate, threshold, hysteresis, M&A screen,
# universe path or order path reads them (tests/test_697_item4_post_breakout.py replays the corpus and asserts every
# other field of every row is identical with and without them).
#
# The definition is a chart fact, deliberately NOT a stage test: MRNA, the operator's top-rated example, was
# `unqualified` (flag depth on the low) every night of its flag and still broke out of it on 2026-09-22.
#   * the flag: a pole top whose pole the detector would call a pole (`_RUNUP_MIN_RATIO` over `_RUNUP_LOOKBACK_DAYS`,
#     measured exactly as the runup gate measures it) with a base of at least `_BASE_AGE_MIN_WATCH` sessions under it
#     when the breakout bar printed - fewer bars is a pole still extending, not a flag (`_flag_resolved_by`'s own line);
#   * the breakout: the first bar after that, strictly before today, that CLOSED above the pole top's high;
#   * the re-anchor: the pivot the finder chose today is a LATER bar than yesterday's carried pivot;
#   * `days_since_breakout` = trading sessions from the breakout bar to today (1 = the first row after the breakout
#     bar), derived from the bars every night so a skipped scan cannot drift it; the stamp lapses after
#     `_PIVOT_LOOKBACK_DAYS` sessions, and it only shows while the ticker is still SCANNED: the universe carry
#     (htf.md item 2, path (e)) holds a TIGHTENING-or-better name 25 sessions from its last such row, not from the
#     breakout bar, and does not cover a name that never reached a pushable stage (MRNA's rows come from the
#     organic universe).
# The carried date comes from the ticker's last stored row (`db.get_flag_post_breakout_carry`); a newer breakout
# replaces it. A claim the bars no longer support (the pole bar is gone, no formed close above it) lapses to NULL.

def _index_of_date(rows: list[dict], d: date, lo: int, hi: int) -> Optional[int]:
    """Index in `rows[lo:hi]` of the bar dated `d`, or None."""
    for i in range(lo, hi):
        if rows[i]["trade_date"] == d:
            return i
    return None


def _flag_breakout_idx(rows: list[dict], pole_idx: int, before_idx: int) -> Optional[int]:
    """Index of the bar that broke out of the flag under the pole top at `pole_idx`, or None. PURE.

    None unless the pole is a pole (high / lowest low of the `_RUNUP_LOOKBACK_DAYS` sessions ending at the top,
    >= `_RUNUP_MIN_RATIO` - the runup gate's own quantity). Else the first bar from `_BASE_AGE_MIN_WATCH` sessions
    after the top up to (not including) `before_idx` that closed above the top's high."""
    start = max(0, pole_idx - _RUNUP_LOOKBACK_DAYS + 1)
    low = min(float(r["low_price"]) for r in rows[start: pole_idx + 1])
    pole_high = float(rows[pole_idx]["high_price"])
    if low <= 0 or pole_high / low < _RUNUP_MIN_RATIO:
        return None
    for j in range(pole_idx + 1 + _BASE_AGE_MIN_WATCH, before_idx):
        if float(rows[j]["close"]) > pole_high:
            return j
    return None


def _post_breakout_state(
    rows: list[dict],
    today_idx: int,
    pivot_idx: int,
    prior_pivot_date: Optional[date],
    carried_from: Optional[date],
) -> tuple[Optional[date], Optional[int]]:
    """`(post_breakout_from, days_since_breakout)` for today's row; `(None, None)` when the name has not broken out
    of a flag within `_PIVOT_LOOKBACK_DAYS` sessions. PURE. `pivot_idx` is the pivot the finder chose today,
    `prior_pivot_date` yesterday's carried pivot, `carried_from` the date stamped on the ticker's last stored row."""
    # a breakout re-anchor TODAY: the pivot moved forward off a pole top still inside the lookback, and a formed flag
    # under that top closed above it. The newest breakout wins over a carried one.
    if prior_pivot_date is not None:
        prior_idx = _index_of_date(rows, prior_pivot_date, max(0, today_idx - _PIVOT_LOOKBACK_DAYS), today_idx)
        if prior_idx is not None and pivot_idx > prior_idx:
            b = _flag_breakout_idx(rows, prior_idx, today_idx)
            if b is not None:
                return prior_pivot_date, today_idx - b
    if carried_from is not None:
        pole_idx = _index_of_date(rows, carried_from, 0, today_idx)
        if pole_idx is not None:
            b = _flag_breakout_idx(rows, pole_idx, today_idx)
            if b is not None and today_idx - b <= _PIVOT_LOOKBACK_DAYS:
                return carried_from, today_idx - b
    return None, None


def post_breakout_label(r: dict) -> str:
    """PURE. Plain words for the post-breakout state on a stored row (`post_breakout_from` + `days_since_breakout`),
    e.g. `broke out of the 09-16 flag 4 sessions ago` (`1 session ago` on the first row after the breakout bar), or ""
    when the row carries none. Says "sessions ago", never "day N": a reader takes "day 1" for the breakout day itself,
    one session early. The breakout date is not stored (a third column was rejected), so the date of the flag it broke
    out of is the only date named. Markdown-safe (no underscores or asterisks). ONE place, so the 14-day history cannot
    word it two ways. Display only - nothing gates on it."""
    frm, days = r.get("post_breakout_from"), r.get("days_since_breakout")
    if frm is None or days is None:
        return ""
    try:
        stamp = (frm if isinstance(frm, date) else date.fromisoformat(str(frm))).strftime("%m-%d")
        n = int(days)
        return f"broke out of the {stamp} flag {n} session{'' if n == 1 else 's'} ago"
    except (TypeError, ValueError):
        return ""


def _failure_anchors(prior_failure: dict) -> list[dict]:
    """Breakout anchors in a `get_flag_failure_carry` dict: the `anchors` list, else the single legacy anchor
    (no breakout scan_date -> incremental path)."""
    anchors = list(prior_failure.get("anchors") or [])
    if not anchors and prior_failure.get("anchor_base_high") is not None:
        anchors = [{
            "pivot_high_date": prior_failure.get("pivot_high_date"),
            "scan_date": prior_failure.get("anchor_scan_date"),
            "base_high": prior_failure.get("anchor_base_high"),
            "base_low": prior_failure.get("anchor_base_low"),
            "breakout_close": prior_failure.get("anchor_breakout_close"),
        }]
    return anchors


def _apply_failure_telemetry(base: dict, rows: list[dict],
                             prior_failure: Optional[dict], close_today: float) -> None:
    """#354 / #654 failure columns (`failed_at`, `low_after_breakout`, `undercut_after_breakout`). Sets all three on
    `base`. TELEMETRY ONLY - reads no stage and changes none. Only the breakout this base came from counts: the
    anchor's pivot_high_date must equal today's pivot or today's `post_breakout_from` (a re-anchored pivot), so an
    unrelated prior cycle never leaks in. With the breakout's scan_date the columns come from the bars (first close
    after it under min(base_high, breakout_close); min close since; any close under base_low); an anchor without a
    scan_date falls back to the old day-by-day carry."""
    base["failed_at"] = base["low_after_breakout"] = base["undercut_after_breakout"] = None
    pf = prior_failure or {}
    pivot_date = base["pivot_high_date"]
    pbf = base.get("post_breakout_from")
    anchors = _failure_anchors(pf)
    anchor = next((a for a in anchors if a.get("pivot_high_date") == pivot_date), None)
    if anchor is None and pbf is not None:
        anchor = next((a for a in anchors if a.get("pivot_high_date") == pbf), None)
    same_cycle = pf.get("pivot_high_date") is not None and pf.get("pivot_high_date") in (pivot_date, pbf)
    if same_cycle:
        base["failed_at"] = pf.get("failed_at")
        base["low_after_breakout"] = pf.get("low_after_breakout")
        base["undercut_after_breakout"] = pf.get("undercut_after_breakout")
    if anchor is None or anchor.get("base_high") is None or anchor.get("breakout_close") is None:
        return
    # `base_high` is the max INTRADAY HIGH of the base window, always >= the max-CLOSE level that gated TRIGGERED, so
    # alone it is too strict; `breakout_close` is the closer upper bound - take the tighter (#354 advisor finding).
    level = min(float(anchor["base_high"]), float(anchor["breakout_close"]))
    low_lvl = float(anchor["base_low"]) if anchor.get("base_low") is not None else None
    bd = anchor.get("scan_date")
    if bd is None:  # legacy anchor: day-by-day carry
        base["low_after_breakout"] = (
            close_today if base["low_after_breakout"] is None else min(base["low_after_breakout"], close_today))
        if base["failed_at"] is None and close_today < level:
            base["failed_at"] = base["scan_date"]
        if base["undercut_after_breakout"] is None:
            base["undercut_after_breakout"] = False
        if low_lvl is not None and close_today < low_lvl:
            base["undercut_after_breakout"] = True
        return
    since = [r for r in rows if r["trade_date"] >= bd and r.get("close") is not None]
    if not since:
        return
    closes = [float(r["close"]) for r in since]
    base["low_after_breakout"] = min(closes)
    if base["failed_at"] is None:
        base["failed_at"] = next(
            (r["trade_date"] for r in since if r["trade_date"] > bd and float(r["close"]) < level), None)
    base["undercut_after_breakout"] = bool(low_lvl is not None and any(c < low_lvl for c in closes))


def compute_flag_metrics(
    rows: list[dict],
    ticker: Optional[str] = None,
    rs_rank: Optional[int] = None,
    rs_composite: Optional[float] = None,
    sector: Optional[str] = None,
    yesterday_stage: Optional[str] = None,
    recent_stages: Optional[list[str]] = None,
    prior_pivot_date: Optional[date] = None,
    prior_pivot_high: Optional[float] = None,
    prior_failure: Optional[dict] = None,
    yesterday_was_held: bool = False,
    prior_post_breakout: Optional[date] = None,
) -> dict[str, Any]:
    """Score the LAST row in `rows` as a continuation-flag candidate.

    `rows` is OHLCV ascending by trade_date. Each row needs:
    `trade_date`, `open_price`, `high_price`, `low_price`, `close`, `volume`.
    Caller passes enough history (at least ~60 sessions for runup math).

    `recent_stages` = stored stages of the last 5 CALENDAR days (most recent last),
    the TRIGGERED licence window (`trigger_licence`: a COILED, TIGHTENING or
    TRIGGERED label licenses a breakout since #146, 2026-10-11; held labels
    count). Pass empty list during fresh replay.

    `prior_failure` = db.get_flag_failure_carry()'s per-ticker dict (pivot_high_date,
    failed_at, low_after_breakout, undercut_after_breakout, anchor_base_high,
    anchor_base_low) — carries the #354 Sunday failure-telemetry state and the
    FROZEN breakout anchor across days. Pass None during fresh replay (the three
    output columns then stay None, same as "no breakout on record").

    `yesterday_was_held` = yesterday's STORED row was itself a hold (`held_from_stage IS NOT
    NULL`; `db.get_yesterday_flag_state` returns it with the stage, from the same row). Pass it
    whenever `yesterday_stage` is a stored stage — a replay that threads its own output must pass
    `prev["held_from_stage"] is not None` — or a downgrade is held night after night (the
    pre-#697-item-5 behaviour).

    `prior_post_breakout` = the `post_breakout_from` stamped on the ticker's last stored row
    (`db.get_flag_post_breakout_carry`) - the flag it broke out of, carried until the stamp lapses
    after `_PIVOT_LOOKBACK_DAYS` sessions (#697 item 4). Telemetry: read by no stage or gate; pass None
    during a fresh replay (the two output columns then appear only on a breakout re-anchor seen today).

    Returns a dict with every metric + final `stage`. Hysteresis applied at end:
    a downgrade vs `yesterday_stage` is held ONE day (except INVALIDATED, which fires
    immediately) — see `stage_after_hold`: a hold is never followed by a hold.
    """
    base = {
        "ticker": ticker,
        "scan_date": rows[-1]["trade_date"] if rows else None,
        "rs_rank": rs_rank,
        "rs_composite": rs_composite,
        "sector": sector,
        "pivot_high_date": None,
        "pivot_high_price": None,
        "base_age": None,
        "base_high": None,
        "base_low": None,
        "runup_pct": None,
        "runup_start_date": None,
        "flagpole_ratio": None,
        "flag_depth_pct": None,
        # #610 four-reading observer (2026-09-19, operator ruling 2026-09-18:
        # "observe multiple parameters ... hard to make a final call right now").
        # RECORDED, NEVER READ by any gate below — the live admission gate is
        # unchanged (flag LOW ÷ pole high ≥ _FLAG_DEPTH_MIN). See the CREATE
        # TABLE comment on mi_flag_candidates (db.py) for definitions + sign.
        "depth_on_low": None,
        "depth_on_close": None,
        "sma20_margin": None,
        "ma_stack_margin": None,
        "range_contraction_ratio": None,
        "vol_contraction_ratio": None,
        "last_body_pct": None,
        "prev_body_pct": None,
        "atr_14": None,
        "sma_10": None,
        "sma_20": None,
        "sma_50": None,
        "sma_200": None,
        "high_52w": None,
        "breakout_close": None,
        "breakout_volume_ratio": None,
        "fresh_tight_fires": False,
        "fresh_2bar_tr_pct": None,
        "atr14_pct": None,
        "rmv_5d": None,
        "rmv_15d": None,
        "score": 0,
        "stage": "unqualified",
        "reason": None,
        "held_from_stage": None,
        # #146 (2026-10-11): which licence registered a RAW TRIGGERED read - 'coiled' | 'tightening' | 'retrigger'
        # (`trigger_licence`). NULL on every other row, including a HELD TRIGGERED one: nothing licensed it today.
        "triggered_from": None,
        # #354 Sunday shadow sub-piece (2026-09-13) — see the CREATE TABLE
        # comment on mi_flag_candidates (db.py) for NULL semantics. Set below,
        # right after the pivot anchor, so none of the early-returns further
        # down this function can silently null out an already-recorded
        # failure (the liquidity-floor rejects ABOVE this point are the one
        # gap — see the block's own comment).
        "failed_at": None,
        "low_after_breakout": None,
        "undercut_after_breakout": None,
        # #697 item 4 (2026-10-16): the flag this name broke out of, and how many sessions ago (see
        # `_post_breakout_state`). Telemetry; NULL until a breakout re-anchor is on record for the name.
        "post_breakout_from": None,
        "days_since_breakout": None,
    }

    if not rows:
        base["reason"] = "no_rows"
        return base

    today_idx = len(rows) - 1
    today = rows[today_idx]
    if any(today.get(k) is None for k in ("open_price", "high_price", "low_price", "close", "volume")):
        base["reason"] = "missing_ohlcv_today"
        return base

    close_today = float(today["close"])
    open_today  = float(today["open_price"])
    vol_today   = float(today["volume"] or 0)

    # ── Liquidity / tradability floors (sourced HTF — the universe doesn't cover them, VERIFIED 6/28).
    #    ADV > 500k shares + ADR > 4% over the trailing _LIQ_WINDOW. Gated HERE (per-ticker), not in the
    #    universe SQL, so EVERY inclusion path is covered — not just the organic one. Early-reject before
    #    the pivot/runup work. (ADR threshold is data-gated for tune — see the constants above.)
    # #402(2): MEDIAN, not mean — matches the canonical adv_20 convention used everywhere else in
    # this codebase (db.get_adv_from_daily_closes' PERCENTILE_CONT(0.5), rs_engine, ep_detector, and
    # this file's OWN #94 intraday-break-scan query below, L~1580) — spike-immune (a single block-
    # trade day no longer inflates a thin ticker over the floor). _median_stat already imported above
    # for the TR% calcs (search-before-build; no new primitive).
    _liq = rows[-_LIQ_WINDOW:] if len(rows) >= _LIQ_WINDOW else rows
    _adv_shares = _median_stat([float(r["volume"] or 0) for r in _liq]) if _liq else 0.0
    if _adv_shares < _HTF_MIN_ADV_SHARES:
        base["reason"] = f"adv_{_adv_shares/1000:.0f}k_below_{_HTF_MIN_ADV_SHARES // 1000}k_shares"
        return base
    _adr_vals = [(float(r["high_price"]) - float(r["low_price"])) / float(r["close"])
                 for r in _liq if r.get("close") and float(r["close"]) > 0]
    _adr = sum(_adr_vals) / len(_adr_vals) if _adr_vals else 0.0
    if _adr < _HTF_MIN_ADR_PCT:
        base["reason"] = f"adr_{_adr*100:.1f}pct_below_{_HTF_MIN_ADR_PCT*100:.0f}pct"
        return base

    # ── Pivot anchor ─────────────────────────────────────────────────────
    pivot_idx, pivot_high = _find_pivot_high(
        rows, today_idx,
        prior_pivot_date=prior_pivot_date,
        prior_pivot_high=prior_pivot_high,
    )
    if pivot_idx is None:
        base["reason"] = "no_pivot_in_lookback"
        return base
    pivot_close = float(rows[pivot_idx]["close"])
    base["pivot_high_date"]  = rows[pivot_idx]["trade_date"]
    base["pivot_high_price"] = pivot_high

    # ── Failure telemetry (#354 Sunday shadow sub-piece, 2026-09-13) ──────
    # Records WHEN a TRIGGERED breakout later closed back under the base it
    # broke out of, and HOW FAR it fell — purely observational, never
    # changes `stage`, gates, entries, exits, sizing, or anything reaching
    # the operator. Placed here (right after the pivot anchor, before every
    # later early-return in this function) so a same-cycle reject further
    # down — the flagpole guards, the flag-depth gate, an INVALIDATED
    # return — can't silently null out an already-recorded failure. The one
    # gap: the liquidity-floor checks ABOVE this point still skip it on a
    # reject day; that's a transient, self-healing gap (get_flag_failure_carry's
    # 5-day lookback bridges it, same as the pivot/stage carry-forward
    # already does for weekend gaps), not a permanent loss.
    #
    # `prior_failure` (db.get_flag_failure_carry) is matched on pivot_high_date
    # so a brand-new base never inherits a prior, unrelated cycle's failure.
    # The anchor (anchor_base_high/anchor_base_low) it supplies is FROZEN on
    # the day the breakout actually fired — comparing against TODAY's
    # freshly-walked base_high/base_low instead would self-poison exactly
    # like the #354 undercut→WATCH_UR probe found for base_low_close: the
    # breakout day's own high/close enters the base window the day after it
    # stops being "today", ratcheting the threshold up to chase the price
    # down (a "failure" would then fire almost immediately, not on a real
    # reversal). See get_flag_failure_carry's docstring for the query.
    # ── Post-breakout state (#697 item 4, 2026-10-16) ─────────────────────
    # Placed here, before the `base_age_N_below_3` return just below: the rows it exists for ARE those rows (the
    # night after a breakout re-anchors the pivot, base_age is 0). Observational only - no stage, gate or threshold
    # reads it - and it must never be load-bearing for the scan: a bar it cannot read leaves both columns NULL
    # rather than costing the ticker its row.
    try:
        base["post_breakout_from"], base["days_since_breakout"] = _post_breakout_state(
            rows, today_idx, pivot_idx, prior_pivot_date, prior_post_breakout,
        )
    except Exception as e:
        logger.warning("post-breakout state skipped for %s: %s", ticker, e)
        base["post_breakout_from"], base["days_since_breakout"] = None, None

    # #654 (2026-11-29): the failure columns follow the breakout the name MADE, including after the pivot
    # re-anchors to the breakout day (KOD 11-24 -> re-anchor 11-25 never stamped). The anchor is the frozen row of
    # the breakout whose pivot_high_date is today's pivot OR today's post_breakout_from; failed_at / low / undercut
    # are then recomputed from the bars (exact even over a missed night). Telemetry only; fails open.
    try:
        _apply_failure_telemetry(base, rows, prior_failure, close_today)
    except Exception as e:
        logger.warning("failure telemetry skipped for %s: %s", ticker, e)
        base["failed_at"] = base["low_after_breakout"] = base["undercut_after_breakout"] = None

    # ── Base window: strictly between pivot and today ────────────────────
    base_rows = rows[pivot_idx + 1 : today_idx]   # excludes pivot AND today
    base_age = len(base_rows)
    base["base_age"] = base_age

    if base_age < _BASE_AGE_MIN_WATCH:
        base["reason"] = f"base_age_{base_age}_below_{_BASE_AGE_MIN_WATCH}"
        return base

    # Two anchors: intraday extremes (for stop reference / display) and
    # closing extremes (for state-machine gates). Using *closes* for TRIGGERED
    # and INVALIDATED is right because the user trades on closing breakouts —
    # an early-base wicked-up loose bar shouldn't permanently veto a clean
    # closing breakout, and an intraday support test that recovers shouldn't
    # invalidate the structure either.
    base_high       = max(float(r["high_price"]) for r in base_rows)   # intraday — display / stop ref
    base_low        = min(float(r["low_price"])  for r in base_rows)
    base_high_close = max(float(r["close"])      for r in base_rows)   # closing — state gates
    base_low_close  = min(float(r["close"])      for r in base_rows)
    base["base_high"] = base_high
    base["base_low"]  = base_low
    # flag_depth_pct = pullback fraction off the pole top, on the SAME quantities
    # (base_low, pivot_high) the flag-depth gate below (_FLAG_DEPTH_MIN) compares —
    # not the closing variants. Recorded here (telemetry) even for rows the runup/
    # artifact/INVALIDATED checks below still go on to reject, so offline analysis
    # sees the metric at every candidate that got this far (#356 follow-up).
    base["flag_depth_pct"] = (1.0 - (base_low / pivot_high)) if pivot_high > 0 else None
    # #610 four-reading observer, readings (a) + (b): the fraction of the pole the
    # flag RETAINED, under the two depth readings on the table — (a) on the flag's
    # extreme LOW (the LIVE reading; the gate below fires when this is
    # < _FLAG_DEPTH_MIN) and (b) on the flag's lowest CLOSE (the spec's literal
    # `Close ≥ 0.75 × High`). Same quantities the gate compares, recorded for
    # EVERY row that reaches the base window — including the ones the runup /
    # trend / depth checks below go on to reject — so the two readings can be
    # compared on live data. depth_on_low == 1 - flag_depth_pct by construction.
    # Observation only: nothing reads these keys.
    base["depth_on_low"]   = (base_low / pivot_high)       if pivot_high > 0 else None
    base["depth_on_close"] = (base_low_close / pivot_high) if pivot_high > 0 else None

    # ── Runup magnitude: pivot_high / min(low) over 40 sessions ending at pivot (sourced HTF)
    runup_window_start = max(0, pivot_idx - _RUNUP_LOOKBACK_DAYS + 1)
    runup_rows = rows[runup_window_start : pivot_idx + 1]
    if not runup_rows:
        base["reason"] = "runup_window_empty"
        return base
    runup_low = min(float(r["low_price"]) for r in runup_rows)
    if runup_low <= 0:
        base["reason"] = "runup_low_nonpositive"
        return base
    runup_pct = (pivot_high / runup_low) - 1.0
    base["runup_pct"] = runup_pct
    # flagpole_ratio = pivot_high / runup_low = 1 + runup_pct — the same ratio the
    # runup gate (_RUNUP_MIN_RATIO) below compares, just carried as its own column
    # so offline analysis doesn't have to re-derive it from runup_pct (#356 follow-up).
    base["flagpole_ratio"] = 1.0 + runup_pct
    base["runup_start_date"] = next(
        (r["trade_date"] for r in runup_rows if float(r["low_price"]) == runup_low), None
    )
    if (pivot_high / runup_low) < _RUNUP_MIN_RATIO:
        base["reason"] = f"runup_{runup_pct*100:.0f}%_below_90%"
        return base

    # ── Flagpole quality guards (Gemini 6/27) ──────────────────────────────
    # mi_daily_closes is split-ADJUSTED (Polygon grouped-daily, adjusted=true),
    # so reverse-splits shouldn't reach here — but guard the backstop AND require
    # the institutional-volume signature the spec's "undeniable institutional
    # demand" implies:
    #  • data-artifact: a >50% single-day CLOSE jump with NO volume (< 2× the
    #    window avg) is a split / bad tick, not a pole → reject.
    #  • pole-volume: ≥1 day in the window at ≥ 2× the window's avg volume →
    #    real accumulation; 0 spike-days = a slow low-volume "grinder" → reject.
    win_vols = [float(r["volume"] or 0) for r in runup_rows]
    avg_win_vol = (sum(win_vols) / len(win_vols)) if win_vols else 0.0
    spike_days = 0
    for i in range(1, len(runup_rows)):
        prev_c = float(runup_rows[i - 1]["close"])
        cur_c  = float(runup_rows[i]["close"])
        v      = win_vols[i]                      # already coerced above
        if prev_c > 0 and cur_c / prev_c > _POLE_ARTIFACT_JUMP and avg_win_vol > 0 and v < _POLE_ARTIFACT_VOL_MULT * avg_win_vol:
            base["reason"] = f"flagpole_data_artifact_{cur_c/prev_c:.1f}x_1d_no_vol"
            return base
        if avg_win_vol > 0 and v >= 2.0 * avg_win_vol:
            spike_days += 1
    if avg_win_vol > 0 and spike_days < 1:
        base["reason"] = "flagpole_no_volume_confirmation_grinder"
        return base

    # ── INVALIDATED checks (override everything except actual breakout) ─
    sma_10 = _sma(rows, today_idx, _SMA10_WINDOW)
    sma_20 = _sma(rows, today_idx, _SMA20_WINDOW)
    sma_50 = _sma(rows, today_idx, _SMA50_WINDOW)
    base["sma_10"] = sma_10
    base["sma_20"] = sma_20
    base["sma_50"] = sma_50
    # #610 four-reading observer, readings (c) + (d) — SIGNED margins, relative
    # to the level each gate compares against; NEGATIVE = that gate fires, by
    # that fraction. (c) the SMA20 invalidation: (close − sma_20) / sma_20.
    # (d) the MA stack (10 ≥ 20 ≥ 50): the TIGHTER of its two legs,
    # (sma_10 − sma_20) / sma_20 and (sma_20 − sma_50) / sma_50 — None whenever
    # the gate itself cannot evaluate (any SMA missing), so the column mirrors
    # the gate exactly. Recorded here, before the INVALIDATED returns below, so
    # every row that computed the SMAs carries both readings whatever rejects
    # it next. Observation only: nothing reads these keys.
    base["sma20_margin"] = (
        (close_today - sma_20) / sma_20 if sma_20 is not None and sma_20 > 0 else None
    )
    base["ma_stack_margin"] = (
        min((sma_10 - sma_20) / sma_20, (sma_20 - sma_50) / sma_50)
        if None not in (sma_10, sma_20, sma_50) and sma_20 > 0 and sma_50 > 0 else None
    )

    if base_age > _BASE_AGE_MAX:
        base["stage"]  = "INVALIDATED"
        base["reason"] = f"base_age_{base_age}_over_{_BASE_AGE_MAX}"
        return base
    if close_today < base_low_close:
        base["stage"]  = "INVALIDATED"
        base["reason"] = f"close_{close_today:.2f}_below_base_low_close_{base_low_close:.2f}"
        return base
    if sma_20 is not None and close_today < sma_20:
        base["stage"]  = "INVALIDATED"
        base["reason"] = f"close_{close_today:.2f}_below_sma20_{sma_20:.2f}"
        return base
    # Trend filter (SOURCED — Stage-2 uptrend above the MAs; Minervini/O'Neil).
    # Below the 50-day = not a Stage-2 trend → INVALIDATED. The MAs must also be
    # stacked 10≥20≥50 (a proper uptrend) → else unqualified. The 10-day is NOT a
    # close-above floor: a flag routinely tests the 10/20 on a support pullback
    # (that's the stop/trail reference, not a veto). See docs/setups/htf.md.
    if sma_50 is not None and close_today < sma_50:
        base["stage"]  = "INVALIDATED"
        base["reason"] = f"close_{close_today:.2f}_below_sma50_{sma_50:.2f}"
        return base
    if None not in (sma_10, sma_20, sma_50) and not (sma_10 >= sma_20 >= sma_50):
        base["reason"] = f"ma_stack_not_stage2_{sma_10:.1f}/{sma_20:.1f}/{sma_50:.1f}"
        return base
    # ── Stage-2 long-term gate (SOURCED "Stage-2 uptrend", Minervini; operator 6/27
    # NCI catch). The 10/20/50 alone PASSES a sharp CRASH-RECOVERY — the short MAs
    # catch up fast — so NCI (spiked $110 → crashed $4 → bouncing $11 = −90% from its
    # high, BELOW the 200d) slipped through as a "221% flagpole" that was a dead-cat
    # bounce. A real HTF flags NEAR its highs from STRENGTH, so:
    #  • near the 52w high: pivot_high ≥ 75% of the max high over the loaded history;
    #  • above the 200d (when computable): close ≥ sma_200 (a leader, not a broken stock).
    hi_52w = max(float(r["high_price"]) for r in rows)
    base["high_52w"] = hi_52w
    if hi_52w > 0 and pivot_high < _STAGE2_NEAR_HIGH_MIN * hi_52w:
        base["reason"] = (
            f"pole_{pivot_high:.2f}_only_{pivot_high/hi_52w*100:.0f}%_of_52w_high_{hi_52w:.2f}_(not_stage2)"
        )
        return base
    sma_200 = _sma(rows, today_idx, _SMA200_WINDOW)
    base["sma_200"] = sma_200
    if sma_200 is not None and close_today < sma_200:
        base["stage"]  = "INVALIDATED"
        base["reason"] = f"close_{close_today:.2f}_below_sma200_{sma_200:.2f}_(not_stage2)"
        return base

    # ── Flag-depth gate (SOURCED ≤25%, on the ABSOLUTE low — Gemini 6/27) ──
    # The flag's intraday LOW must hold within 25% of the pole top (base_low ≥
    # 0.75×pivot_high). Uses the absolute low, NOT the close: O'Neil/Minervini
    # reject a deep intraday shakeout that rallies to a tight close (the spring
    # uncoiled). REPLACES the old off-pivot-close proximity + its #80 runup-
    # scaling. Why #80 is WRONG for HTF (not just superseded — CHANGE_PROCESS
    # #3): #80 RELAXED the band to ~35% for high-runup names, correct for a
    # GENERIC flag (deeper bases are still valid setups) but WRONG for HTF,
    # where ≤25% tightness is DEFINITIONAL — the "tight" in high-tight-flag.
    # The generic-flag recall #80 served is now Anticipation's job; HTF is the
    # tight subset.
    if base_low < _FLAG_DEPTH_MIN * pivot_high:
        base["reason"] = (
            f"flag_low_{base_low:.2f}_below_{_FLAG_DEPTH_MIN*100:.0f}%_of_pole_{pivot_high:.2f}"
        )
        return base

    # ── Tightening metrics ──────────────────────────────────────────────
    # Use first 5 / last 5 of base; if base_age < 5, both windows = full base
    win = min(_TIGHTNESS_WINDOW, base_age)
    early = base_rows[:win]
    recent = base_rows[-win:]

    def _tr_pct_at(idx_in_rows: int) -> float:
        prev_close = float(rows[idx_in_rows - 1]["close"]) if idx_in_rows > 0 else None
        tr = _wilder_tr(rows[idx_in_rows], prev_close)
        c  = float(rows[idx_in_rows]["close"])
        return (tr / c * 100.0) if c > 0 else 0.0

    early_idx_set  = [pivot_idx + 1 + i for i in range(win)]
    recent_idx_set = [today_idx - win + i for i in range(win)]   # last `win` base rows = (today_idx - win) ... (today_idx - 1)

    early_tr_pcts  = [_tr_pct_at(i) for i in early_idx_set]
    recent_tr_pcts = [_tr_pct_at(i) for i in recent_idx_set]
    early_med  = _median_stat(early_tr_pcts)  if early_tr_pcts  else 0.0
    recent_med = _median_stat(recent_tr_pcts) if recent_tr_pcts else 0.0
    range_ratio = (recent_med / early_med) if early_med > 0 else None
    base["range_contraction_ratio"] = range_ratio

    early_avg_vol  = sum(float(r["volume"] or 0) for r in early)  / max(1, len(early))
    recent_avg_vol = sum(float(r["volume"] or 0) for r in recent) / max(1, len(recent))
    vol_ratio = (recent_avg_vol / early_avg_vol) if early_avg_vol > 0 else None
    base["vol_contraction_ratio"] = vol_ratio

    # ATR-14 + body tightness on last 2 bars (today + yesterday)
    atr14 = _atr_14(rows, today_idx)
    base["atr_14"] = atr14
    if atr14 and atr14 > 0:
        base["last_body_pct"] = abs(close_today - open_today) / atr14
        if today_idx >= 1:
            prev = rows[today_idx - 1]
            base["prev_body_pct"] = abs(float(prev["close"]) - float(prev["open_price"])) / atr14

    # ── Breakout volume reference: today vs base's recent_5d avg ────────
    # NOT today vs 20d trailing — for a post-parabolic-runup name, the 20d
    # window is half runup-climax volume / half dried-up base volume, which
    # makes the denominator structurally inflated. Today's breakout volume
    # only "looks small" because the climax days are still being averaged
    # in. The right reference is "what did the contraction dry up to" —
    # bursting 1.5× past that is the dry-up-then-burst pattern.
    breakout_vol_ratio = (vol_today / recent_avg_vol) if recent_avg_vol > 0 else None

    # ── Stage classification ────────────────────────────────────────────
    range_tight = range_ratio is not None and range_ratio <= _RANGE_CONTRACTION_MAX
    vol_tight   = vol_ratio   is not None and vol_ratio   <= _VOL_CONTRACTION_MAX
    bodies_tight = (
        base["last_body_pct"] is not None and base["last_body_pct"] <= _BODY_TIGHTNESS_MAX
        and base["prev_body_pct"] is not None and base["prev_body_pct"] <= _BODY_TIGHTNESS_MAX
    )
    ma_aligned = (
        sma_10 is not None and sma_20 is not None
        and close_today >= sma_10 >= sma_20
    )

    # Fresh-tightening complement: catches OKLO-class names where base_age is
    # too short (4-5d) for the early/recent ratio to separate but the last 2
    # bars are clearly tight relative to ATR-14. Computed regardless of stage
    # so the row always carries the metric for offline tuning.
    fresh_fires, fresh_tr_pct, atr14_pct = _compute_fresh_tightening(
        rows, today_idx, base_age, recent_avg_vol=recent_avg_vol,
    )
    base["fresh_tight_fires"]  = fresh_fires
    base["fresh_2bar_tr_pct"]  = fresh_tr_pct
    base["atr14_pct"]          = atr14_pct

    # RMV (Phase 1 telemetry — TI #54). Pure persistence, no gate effect.
    # Computed for every candidate (incl. unqualified) so offline Phase 2
    # divergence analysis has the full distribution. Both 5d (short-base
    # sensitive) and 15d (classic VCP) — Phase 2 picks the more useful
    # window after ≥30 days of data.
    base["rmv_5d"]  = _compute_rmv(rows, today_idx, lookback=5)
    base["rmv_15d"] = _compute_rmv(rows, today_idx, lookback=15)

    # COILED via either path:
    #  (a) existing — full base contraction (range_tight AND vol_tight, age ≥ 6)
    #  (b) fresh    — last-2-bar tight vs ATR (age ≥ 4)
    # Both paths still require bodies_tight + ma_aligned.
    coiled_today = bodies_tight and ma_aligned and (
        (range_tight and vol_tight and base_age >= _BASE_AGE_MIN_COILED)
        or (fresh_fires and base_age >= _FRESH_TIGHT_BASE_AGE_MIN)
    )

    breakout_now = (
        close_today > base_high_close
        and breakout_vol_ratio is not None and breakout_vol_ratio >= _BREAKOUT_VOL_RATIO
    )
    # #146 (2026-10-11): licensed by COILED today / a COILED label in the window (shipped), or a TIGHTENING /
    # TRIGGERED label in it (`_TRIGGER_LICENCE`). The breakout leg above is unchanged.
    licence = trigger_licence(coiled_today, recent_stages) if breakout_now else None

    if licence is not None:
        proposed = "TRIGGERED"
        base["triggered_from"] = licence
        base["breakout_close"] = close_today
        base["breakout_volume_ratio"] = breakout_vol_ratio
        base["reason"] = (
            f"close_{close_today:.2f}>base_high_close_{base_high_close:.2f} "
            f"vol_{breakout_vol_ratio:.2f}x"
        )
    elif coiled_today:
        proposed = "COILED"
        if fresh_fires and not (range_tight and vol_tight and base_age >= _BASE_AGE_MIN_COILED):
            base["reason"] = (
                f"fresh_2bar {fresh_tr_pct:.1f}%/atr {atr14_pct:.1f}% "
                f"bodies_{base['last_body_pct']:.2f}/{base['prev_body_pct']:.2f}"
            )
        else:
            base["reason"] = (
                f"range_{range_ratio:.2f} vol_{vol_ratio:.2f} "
                f"bodies_{base['last_body_pct']:.2f}/{base['prev_body_pct']:.2f}"
            )
    elif range_tight or vol_tight or fresh_fires:
        proposed = "TIGHTENING"
        rr = f"range_{range_ratio:.2f}" if range_ratio is not None else "range_NA"
        vr = f"vol_{vol_ratio:.2f}"   if vol_ratio   is not None else "vol_NA"
        ft = " fresh" if fresh_fires else ""
        base["reason"] = f"{rr} {vr}{ft}"
    else:
        proposed = "WATCH"
        base["reason"] = (
            f"runup_{runup_pct*100:.0f}% base_{base_age}d "
            f"close_vs_pivot_{(close_today/pivot_high - 1)*100:+.1f}%"
        )

    # ── Score (informational) — count of {runup ✓, base_age ✓, range_tight, vol_tight, bodies_tight}
    base["score"] = sum([
        1,                                     # runup gate already passed if we got here
        1 if base_age >= _BASE_AGE_MIN_COILED else 0,
        1 if range_tight else 0,
        1 if vol_tight else 0,
        1 if bodies_tight else 0,
    ])

    # ── Hysteresis: hold a downgrade ONE night, except INVALIDATED ───────
    # (a hold is never followed by a hold — see `stage_after_hold`, #697 item 5)
    base["stage"], base["held_from_stage"] = stage_after_hold(
        proposed, yesterday_stage, yesterday_was_held,
    )
    return base


# ── "The latest flag night" skips market holidays (bug fix 2026-12-24) ──
# The 17:25 scan also ran on weekday holidays and wrote a few junk rows (11-26: 2 rows, 0 flags), so on the next
# session "the newest scan_date before today" was the holiday night and every intraday scan watched nothing. Each
# such pick keeps its own date bound and adds `session_night_sql` with `recent_non_trading_days`.
def recent_non_trading_days(today: date, days: int = 14) -> list[date]:
    """Weekday market holidays from `today` back `days` days (empty on any stretch without one; weekends are not
    listed, so they behave as before). Fail-open like the calendar: unreadable = nothing excluded."""
    return list(_closed_weekdays(today, days))


@lru_cache(maxsize=4)
def _closed_weekdays(today: date, days: int) -> tuple[date, ...]:
    """Cached per day (a fail-open answer too): the calendar logs on every call and the scans run every 5 min."""
    from agents.market_intelligence.trading_calendar import get_market_status

    back = (today - timedelta(days=n) for n in range(days + 1))
    return tuple(d for d in back if d.weekday() < 5 and not get_market_status(d).is_trading_day)


def session_night_sql(param: int) -> str:
    """The shared exclusion; bind `recent_non_trading_days(...)` - a list, never None - as ${param}."""
    return f"AND NOT (scan_date = ANY(${param}::date[]))"


async def run_flag_scan(scan_date: date) -> dict[str, list[dict]]:
    """Daily flag-continuation scan: SQL pre-filter → per-ticker compute →
    persist all rows. Mirrors `parabolic_detector.run_parabolic_scan` —
    every scored ticker writes a row (including `unqualified`) so thresholds
    can be retuned offline.

    TRIGGERED rows fire single-ticker Telegram alerts as they're found.
    Daily digest summarizes the rest.
    """
    from agents.market_intelligence import db
    from agents.market_intelligence.trading_calendar import get_market_status

    by_stage: dict[str, list[dict]] = {
        "TRIGGERED": [], "COILED": [], "TIGHTENING": [],
        "WATCH": [], "INVALIDATED": [], "unqualified": [],
    }
    # The cron is mon-fri, holidays included: a closed day has no bars to scan (and fails open if unreadable).
    status = get_market_status(scan_date)
    if not status.is_trading_day:
        logger.info(f"flag_scan {scan_date}: no scan, {status.reason}")
        return by_stage

    # ⚠ NO STRATEGY GATE HERE — removed 2026-08-03 after it silently starved the detector.
    #
    # This used to bail on `should_run("flag_continuation")`. On 2026-08-02 the deprecated
    # `flag_continuation` STRATEGY row was correctly disabled (it can never place an order), and
    # that ALSO switched off the DETECTOR — which is a different thing and was meant to stay live.
    # Measured cost: `mi_flag_candidates` went 577 rows on 7/31 to ZERO on 8/03, and
    # `mi_htf_breakout_shadow` wrote nothing at all, because THIS SCAN IS HTF'S ENGINE. #356's
    # go-live evidence stalled without a single error being raised — the job reported success.
    #
    # Operator, 2026-08-02, stating the distinction directly: *"flag detector is on, that can just
    # be detecting flags in general of which the real setups can be sourced from."* A SETUP needs a
    # buy point and a stop; continuation is a FAMILY that hosts setups. Retiring the strategy must
    # never retire the detection that other setups are sourced from.
    #
    # Safe by construction: this module places no orders — it writes `mi_flag_candidates`, emits
    # digests, and feeds HTF. Entry gating belongs at the ENTRY path, which is where a strategy
    # phase is actually meaningful. Pinned by tests/test_flag_detector_not_strategy_gated.py.

    # P7.2 (2026-05-17): get_flag_universe now returns dict[ticker, sources]
    # so we can record which universe pattern admitted each ticker. The
    # `universe` list passed downstream is just the keys; sources are
    # threaded into metrics via `universe_sources_map`.
    universe_sources_map = await db.get_flag_universe(scan_date)
    universe = list(universe_sources_map.keys())
    if not universe:
        logger.info(f"flag_scan {scan_date}: empty universe")
        return by_stage

    # P7.2 telemetry: log per-source counts
    from collections import Counter as _Counter
    _source_counts = _Counter()
    for _srcs in universe_sources_map.values():
        for _s in _srcs:
            _source_counts[_s] += 1
    logger.info(
        f"flag_scan {scan_date}: universe={len(universe)} | "
        + " ".join(f"{src}={n}" for src, n in _source_counts.most_common())
    )

    ((yesterday_map, held_yesterday), recent_map, rs_map, sector_map, pivot_map,
     failure_map, post_breakout_map) = await asyncio.gather(
        # #697 item 5: the stored stage AND which of those stored stages were themselves a hold (a hold is never
        # followed by one) — one statement, so both come from the same row of the same snapshot
        db.get_yesterday_flag_state(scan_date),
        db.get_recent_flag_stages(scan_date, lookback_days=_COILED_LOOKBACK_DAYS),
        db.get_rs_for_tickers(scan_date, universe),
        db.get_sectors_batch(universe),
        db.get_yesterday_flag_pivots(scan_date, carry_days=_PIVOT_CARRY_DAYS),
        db.get_flag_failure_carry(scan_date),
        # #697 item 4: the flag each ticker last broke out of (telemetry; fails open to {} - see the reader)
        db.get_flag_post_breakout_carry(scan_date, carry_days=_PIVOT_CARRY_DAYS),
    )

    # holds_carried = how many tickers' yesterday-row was a hold, i.e. how many will NOT be held again (#697 item 5).
    # It shows the hold READER is running every night; it does NOT show the hysteresis uses the flag (a call site that
    # dropped `yesterday_was_held` would still log it). That proof is the violators=0 + fingerprint probe in
    # scripts/probes/_697/verify_hold_live.sql.
    logger.info(
        f"flag_scan {scan_date}: scoring {len(universe)} candidates | holds_carried={len(held_yesterday)}"
    )
    sem = asyncio.Semaphore(_SCAN_CONCURRENCY)

    async def _score(ticker: str) -> Optional[dict]:
        async with sem:
            try:
                history = await db.get_recent_daily_history(ticker, _HISTORY_DAYS, end_date=scan_date)
                if not history or len(history) < 60:
                    return None
                rs = rs_map.get(ticker) or {}
                prior_pivot = pivot_map.get(ticker)
                metrics = compute_flag_metrics(
                    history,
                    ticker=ticker,
                    rs_rank=rs.get("rs_rank"),
                    rs_composite=float(rs["rs_composite"]) if rs.get("rs_composite") is not None else None,
                    sector=sector_map.get(ticker),
                    yesterday_stage=yesterday_map.get(ticker),
                    yesterday_was_held=ticker in held_yesterday,
                    recent_stages=recent_map.get(ticker, []),
                    prior_pivot_date=prior_pivot[0] if prior_pivot else None,
                    prior_pivot_high=prior_pivot[1] if prior_pivot else None,
                    prior_failure=failure_map.get(ticker),
                    prior_post_breakout=post_breakout_map.get(ticker),
                )
                metrics["scan_date"] = scan_date
                # P7.2: record universe-pattern provenance for telemetry
                metrics["universe_sources"] = universe_sources_map.get(ticker, [])
                await db.insert_flag_candidate(metrics)
                if metrics.get("held_from_stage"):
                    await db.log_audit_event(
                        "flag_stage_flip_held",
                        f"{ticker} {metrics['held_from_stage']}→held@{metrics['stage']}",
                        detail=metrics.get("reason") or "",
                    )
                return metrics
            except Exception as e:
                logger.error(f"flag_scan: {ticker} failed: {e}", exc_info=True)
                return None

    results = await asyncio.gather(*(_score(t) for t in universe))

    # M&A filter — every stage the operator is told about by name (TIGHTENING, COILED,
    # TRIGGERED; #598 added TIGHTENING 2026-10-04) gets the Polygon news lookup, because a
    # deal-pinned name reads as a perfect base and would otherwise reach the board and the
    # 17:25 NEW TODAY block. WATCH stays unscreened: it is digest-silent and ~40-50 names a day.
    # COST: the model call fires only on keyword-hit headlines, <=3 articles a ticker, memoized
    # per ET day (the memo resets daily), on the "shared" budget pool inside ma_filter
    # (unchanged). The screen runs every night on every TIGHTENING name still held, so lookups
    # grow with names held x days held x keyword-hit articles; no per-scan held count is
    # recorded. The deal-pin layer below is price-only (no API). Filtered candidates downgrade to `unqualified`
    # with reason="mna_filter:<source>" — preserved in mi_flag_candidates so
    # offline review can audit the filter's hit rate.
    from agents.market_intelligence.ma_filter import is_likely_ma, day_window_pin
    actionable = [r for r in results if r is not None and r.get("stage") in _MNA_SCREENED_STAGES]
    if actionable:
        async def _mna_check(r: dict) -> None:
            try:
                # 2026-10-03 (operator): the news nominates, the price decides. This scan runs
                # 17:25 ET; the scan date's own bar is in mi_daily_closes from the 17:00 pull, so
                # the DAY WINDOW (own-day range vs DAY_WINDOW_PIN_MAX_PCT) is readable here. The
                # reader is only awaited when an answer nominates (a few names a day at most).
                async def _day_reader():
                    rows = await db.get_recent_daily_history(r["ticker"], 5, end_date=scan_date)
                    return day_window_pin(rows or [], scan_date)
                is_mna, meta = await is_likely_ma(
                    r["ticker"],
                    check_polygon=True,
                    on_or_before=scan_date,
                    polygon_lookback_days=21,  # base typically forms 6-25d after pivot
                    pin_reader=_day_reader,
                )
                if is_mna:
                    _demote_unqualified(r, f"mna_filter:{(meta or {}).get('source', 'unknown')}")
                    # _score already inserted the row at its scored stage.
                    # Re-upsert so the persisted row reflects the flip.
                    await db.insert_flag_candidate(r)
                    # Filter behavior is ALWAYS applied (re-upsert above);
                    # only audit log is deduped (#89, 2026-05-23). Flag scan
                    # runs once daily but bundle ships consistency across
                    # all 5 mna_filter_fired sites.
                    from agents.market_intelligence.ma_filter import should_log_mna_filter_fired
                    if await should_log_mna_filter_fired(r["ticker"], "flag"):
                        await db.log_audit_event(
                            "mna_filter_fired",
                            f"{r['ticker']} via {(meta or {}).get('source', 'unknown')} (flag)",
                            detail=str({"detector": "flag", "stage": r['original_stage'], **(meta or {})})[:500],
                        )
            except Exception as e:
                logger.warning(f"flag_scan: M&A check failed for {r['ticker']}: {e}")

        await asyncio.gather(*(_mna_check(r) for r in actionable))

        # Layer 3 M&A backstop: deal-pin price signature.
        # KALV 2026-05-11 surfaced the case where Polygon has ZERO news on
        # an M&A target (small biotech, recent announcement, or coverage
        # gap) → L0+L1+L2 all miss. The price action itself is the tell:
        # once price is pinned at the deal value, daily range collapses to
        # bid-ask noise (~0.2-0.5%). Real VCPs have 1.5-3% daily ranges
        # even when tight, so a strict 0.5% threshold has near-zero
        # false-positive risk against legitimate continuation flags.
        # Filter criteria (require all): median (H-L)/C over last 10
        # sessions < 0.5%, AND ≥5 sessions sub-0.5%. KALV today:
        # median 0.22%, 8 of 9 sessions sub-0.5%, vs SXT 3.2% / SEI 6.0%
        # also-COILED → KALV cleanly outlier.
        still_actionable = [
            r for r in actionable if r.get("stage") in _MNA_SCREENED_STAGES
        ]
        if still_actionable:
            try:
                pin_map = await _check_deal_pin_signatures_batch(
                    [r["ticker"] for r in still_actionable], scan_date,
                )
            except Exception as e:
                logger.warning(f"flag_scan: deal-pin batch query failed: {e}")
                pin_map = {}

            async def _deal_pin_check(r: dict) -> None:
                try:
                    sig = pin_map.get(r["ticker"])
                    # Mature pin (10-session median) OR fresh pin (#502 band +
                    # volume-event conjunction, possibly STICKY-carried from a
                    # prior session — #502 refinement 2026-08-06). Distinct
                    # reasons so all three stay separable in offline review;
                    # the mature rule wins the label when both fire, since
                    # it's the older and more specific signature.
                    if sig and (sig.get("is_pin") or sig.get("is_fresh_pin")):
                        mature = bool(sig.get("is_pin"))
                        sticky_from = 0 if mature else int(sig.get("sticky_from_session") or 0)
                        if mature:
                            reason = "mna_filter:deal_pin_signature"
                        elif sticky_from:
                            reason = "mna_filter:deal_pin_sticky"
                        else:
                            reason = "mna_filter:deal_pin_fresh"
                        _demote_unqualified(r, reason)
                        await db.insert_flag_candidate(r)
                        # Same-trading-day audit dedup (#89). Same detector
                        # tag as the keyword-match flag site above — both
                        # share `(flag)` suffix; dedup is per (ticker,
                        # detector) so first-of-day wins regardless of
                        # which sub-path (keyword vs deal_pin) fires first.
                        from agents.market_intelligence.ma_filter import should_log_mna_filter_fired
                        source = (
                            "deal_pin_signature" if mature
                            else "deal_pin_sticky" if sticky_from
                            else "deal_pin_fresh"
                        )
                        if mature:
                            detail_txt = (
                                f"median {sig['median_range_pct']:.3%}, "
                                f"{sig['sub_threshold_days']}/{sig['total_days']} sub-0.5%"
                            )
                        elif sticky_from:
                            detail_txt = (
                                f"band {sig['band_pct']:.2%} over {sig['band_days']}d "
                                f"(max {sig['band_max']:.2%}), "
                                f"pin verified {sticky_from} session"
                                f"{'s' if sticky_from != 1 else ''} ago"
                            )
                        else:
                            detail_txt = (
                                f"band {sig['band_pct']:.2%} over {sig['band_days']}d "
                                f"(max {sig['band_max']:.2%}), "
                                f"vol spike {sig['vol_spike_x']:.1f}x "
                                f"(min {sig['spike_min']:.0f}x)"
                            )
                        if await should_log_mna_filter_fired(r["ticker"], "flag"):
                            await db.log_audit_event(
                                "mna_filter_fired",
                                f"{r['ticker']} via {source} (flag) — {detail_txt}",
                                detail=str({
                                    "detector": "flag",
                                    "stage": r["original_stage"],
                                    "source": source,
                                    **sig,
                                })[:500],
                            )
                except Exception as e:
                    logger.warning(
                        f"flag_scan: deal-pin check failed for {r['ticker']}: {e}"
                    )

            await asyncio.gather(*(_deal_pin_check(r) for r in still_actionable))

    for r in results:
        if r is None:
            continue
        by_stage.setdefault(r["stage"], []).append(r)

    logger.info(
        f"flag_scan {scan_date}: "
        f"{len(by_stage['TRIGGERED'])} triggered, "
        f"{len(by_stage['COILED'])} coiled, "
        f"{len(by_stage['TIGHTENING'])} tightening, "
        f"{len(by_stage['WATCH'])} watch, "
        f"{len(by_stage['INVALIDATED'])} invalidated, "
        f"{len(by_stage['unqualified'])} unqualified"
    )

    # TRIGGERED rows surface in the digest's TRIGGERED section (same minute,
    # same details). Per-ticker alerts deleted as duplicate noise. #598: the digest's NEW TODAY
    # section is built from THIS scan's post-M&A `by_stage` and the `yesterday_map` read above —
    # the same stored state the stages themselves were decided from.
    await send_flag_digest(by_stage, scan_date, yesterday_map=yesterday_map)

    # Post-EOD reconciliation for intraday flag-breaks (#94, ADR 0005,
    # 2026-05-23). Flips mi_flag_breaks.parent_invalidated_eod=TRUE for
    # any same-day break whose parent ticker is now INVALIDATED. Backward-
    # check evidence script filters via parent_invalidated_eod=FALSE.
    # Non-blocking; reconciliation failure doesn't break flag scan output.
    try:
        await reconcile_flag_state_post_eod(scan_date)
    except Exception as e:
        logger.warning(f"reconcile_flag_state_post_eod failed (non-critical): {e}")

    return by_stage


def _evaluate_deal_pin(rows: list) -> Optional[dict]:
    """Pure-function evaluator: turn a ticker's daily H/L/C rows into a deal-pin signature dict."""
    if len(rows) < _DEAL_PIN_MIN_SUB_THRESHOLD_DAYS:
        return None
    ranges = [
        (float(r["high_price"]) - float(r["low_price"])) / float(r["close"])
        for r in rows
    ]
    ranges_sorted = sorted(ranges)
    median = ranges_sorted[len(ranges_sorted) // 2]
    sub = sum(1 for x in ranges if x < _DEAL_PIN_RANGE_THRESHOLD)
    return {
        "median_range_pct": median,
        "sub_threshold_days": sub,
        "total_days": len(rows),
        "is_pin": (
            median < _DEAL_PIN_RANGE_THRESHOLD
            and sub >= _DEAL_PIN_MIN_SUB_THRESHOLD_DAYS
        ),
        "range_threshold": _DEAL_PIN_RANGE_THRESHOLD,
    }


def _evaluate_fresh_pin(rows: list, *, _sticky: bool = False) -> Optional[dict]:
    """Pure-function evaluator for a FRESH deal pin (#502; STICKY carry #502
    refinement, 2026-08-06).

    `rows` must be newest-first. Returns None when there isn't enough history to
    judge (caller fails open — a missing signature never suppresses).

    Conjunction, both required, evaluated on TODAY's own data (rows[0:]):
      band  — (max high - min low) / avg close over the last _FRESH_PIN_BAND_DAYS
      spike — max volume in the last _FRESH_PIN_VOL_EVENT_DAYS, over the mean
              volume of the _FRESH_PIN_VOL_BASE_START.._END window behind it

    STICKY carry: the announcement volume spike ages out of its own
    _FRESH_PIN_VOL_EVENT_DAYS window on session 11, but layer 2 (the mature
    pin, a 10-session median) needs until ~session 13 to pick the name back
    up — a measured 2-3 session hole where a fresh, still-pinned deal reads
    as a plain coil and leaks onto the actionable board (ATAI, 07-30/07-31).
    If today's OWN conjunction does not fire but today's band is STILL
    <= _FRESH_PIN_BAND_MAX (still looks welded), re-run this exact function
    — the shipped code path, never a parallel lookalike (#416) — on
    `rows[i:]` for i in 1.._FRESH_PIN_STICKY_SESSIONS, i.e. "was this a
    verified fresh pin as of i sessions ago?". The first hit is carried
    forward and recorded in `sticky_from_session`.

    The release condition IS the design's whole safety property: stickiness
    requires TODAY's own band to still be <= _FRESH_PIN_BAND_MAX. The moment
    the deal breaks or price starts moving again, the band widens past that,
    stickiness lapses on its own, and no state needs to be cleaned up — there
    is none. The `_sticky` kwarg guards recursion: a carried-verdict lookup
    checks only that ONE session's own conjunction and never itself tries to
    carry further, so this can never recurse more than one level deep.

    Caveat (measured, not just theoretical): the caller fetches exactly
    _PIN_HISTORY_DAYS rows, so a carried lookup at offset i sees a baseline
    window of (_PIN_HISTORY_DAYS - _FRESH_PIN_VOL_BASE_START + 1 - i) bars,
    not the full one that session actually had at the time — the as-of
    verdict is an APPROXIMATION of the historical day's own verdict, not a
    byte-for-byte replay of it. A shorter baseline lowers the ADV denominator,
    which can only ever RAISE the computed spike ratio — so in principle this
    could carry-fire on a session that would not have fired if evaluated with
    its true full baseline. The #502 refinement replay (2026-08-06,
    405+2-row corpus) measured this directly rather than leaving it as an
    open risk: zero of the 407 evaluated rows flipped in that direction (the
    one row whose fresh-flag changed under the shortened baseline, AVNS, was
    independently suppressed by the mature rule both before and after,
    so it produced no observable behaviour change either way).
    """
    if len(rows) < _FRESH_PIN_VOL_BASE_START:
        return None
    band_rows = rows[:_FRESH_PIN_BAND_DAYS]
    if len(band_rows) < _FRESH_PIN_BAND_DAYS:
        return None
    closes = [float(r["close"]) for r in band_rows]
    avg_close = sum(closes) / len(closes)
    if avg_close <= 0:
        return None
    band = (
        max(float(r["high_price"]) for r in band_rows)
        - min(float(r["low_price"]) for r in band_rows)
    ) / avg_close

    # Baseline window is 1-indexed and inclusive; a short tail is fine as long as
    # the guard above left us at least one baseline bar.
    baseline = [
        float(r["volume"]) for r in rows[_FRESH_PIN_VOL_BASE_START - 1:_FRESH_PIN_VOL_BASE_END]
        if r["volume"] is not None
    ]
    event = [
        float(r["volume"]) for r in rows[:_FRESH_PIN_VOL_EVENT_DAYS]
        if r["volume"] is not None
    ]
    if not baseline or not event:
        return None
    adv = sum(baseline) / len(baseline)
    if adv <= 0:
        return None
    spike = max(event) / adv

    is_fresh_pin_today = (
        band <= _FRESH_PIN_BAND_MAX and spike >= _FRESH_PIN_VOL_SPIKE_MIN
    )

    result = {
        "band_pct": band,
        "vol_spike_x": spike,
        "band_days": len(band_rows),
        "baseline_days": len(baseline),
        "is_fresh_pin": is_fresh_pin_today,
        "band_max": _FRESH_PIN_BAND_MAX,
        "spike_min": _FRESH_PIN_VOL_SPIKE_MIN,
        "sticky_from_session": 0,
    }

    if is_fresh_pin_today:
        return result
    if _sticky:
        # An as-of-i-sessions-ago lookup — report that session's own verdict
        # only; never chain a sticky lookup off another one.
        return result
    if band > _FRESH_PIN_BAND_MAX:
        # Release condition: today no longer looks welded. No carry attempt.
        return result

    for i in range(1, _FRESH_PIN_STICKY_SESSIONS + 1):
        carried = _evaluate_fresh_pin(rows[i:], _sticky=True)
        if carried and carried["is_fresh_pin"]:
            result["is_fresh_pin"] = True
            result["sticky_from_session"] = i
            break

    return result


async def _check_deal_pin_signatures_batch(
    tickers: list[str],
    scan_date: date,
) -> dict[str, dict]:
    """Batch version: one DB round-trip for N tickers' last _PIN_HISTORY_DAYS bars.

    Serves BOTH pin evaluators off the single fetch — the mature rule reads the
    leading _DEAL_PIN_LOOKBACK_DAYS rows (unchanged behaviour), the fresh rule
    (#502) needs the deeper ADV baseline behind them.

    Returns {ticker: signature_dict} for every ticker with enough data;
    tickers with insufficient history are omitted (caller fails open).
    """
    if not tickers:
        return {}
    from agents.market_intelligence.db import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT ticker, rn, high_price, low_price, close, volume
            FROM (
                SELECT
                    ticker, high_price, low_price, close, volume,
                    ROW_NUMBER() OVER (
                        PARTITION BY ticker ORDER BY trade_date DESC
                    ) AS rn
                FROM mi_daily_closes
                WHERE ticker = ANY($1)
                  AND trade_date <= $2
                  AND high_price IS NOT NULL
                  AND low_price IS NOT NULL
                  AND close IS NOT NULL
                  AND close > 0
            ) sub
            WHERE rn <= $3
            ORDER BY ticker, rn
            """,
            tickers, scan_date, _PIN_HISTORY_DAYS,
        )
    by_ticker: dict[str, list] = {}
    for r in rows:
        by_ticker.setdefault(r["ticker"], []).append(r)
    out: dict[str, dict] = {}
    for ticker, ticker_rows in by_ticker.items():
        # The outer SELECT is ordered, but sort defensively — the fresh-pin
        # evaluator slices positionally and silently mis-reads a shuffled list,
        # unlike the mature rule's order-independent median/count.
        ticker_rows = sorted(ticker_rows, key=lambda r: r["rn"])
        sig = _evaluate_deal_pin(ticker_rows[:_DEAL_PIN_LOOKBACK_DAYS]) or {}
        fresh = _evaluate_fresh_pin(ticker_rows)
        if fresh:
            sig = {**sig, **fresh}
        if sig:
            out[ticker] = sig
    return out


def _fmt_pct(v: Optional[float], digits: int = 0, sign: bool = False) -> str:
    if v is None:
        return "—"
    fmt = f"{{:+.{digits}f}}%" if sign else f"{{:.{digits}f}}%"
    return fmt.format(v * 100)


def _fmt_ratio(v: Optional[float]) -> str:
    return f"{v:.2f}" if v is not None else "—"


# ── Short-base tightness (DISPLAY ONLY — wk1010, 2026-10-10) ─────────────────────────────────
# `compute_flag_metrics` compares the base's last 5 days with its first 5 over
# `win = min(5, base_age)` rows. For a base of 5 sessions or fewer both windows are the SAME bars,
# so `range_contraction_ratio` and `vol_contraction_ratio` are exactly 1.00 BY CONSTRUCTION — a
# number that says nothing about the base. (Live 2026-10-09: KOD, base 5d, stored 1 / 1 while the
# two-bar reading was 0.63.) The stage math already routes around it — the fresh-tight path
# (`_compute_fresh_tightening`, base_age >= `_FRESH_TIGHT_BASE_AGE_MIN`) is what can fire on a
# short base — but the renders still printed the 1.00s. They now print the measure that path
# actually gates on: the last two bars' range against the usual (ATR-14) daily range, tight when
# under `_FRESH_TIGHT_RATIO_MAX`. Nothing here touches a stage, threshold or detection.
# The cutoff IS the detector's own window (`_TIGHTNESS_WINDOW`, one constant); tests/test_htf_criteria.py
# also pins that the stored ratios really are 1.00 at base_age <= 5 and are not at 6.
_SHORT_BASE_MAX = _TIGHTNESS_WINDOW


def is_short_base(base_age) -> bool:
    """True when the base is too young for the first-5 vs last-5 ratios to mean anything."""
    return isinstance(base_age, (int, float)) and base_age <= _SHORT_BASE_MAX


def fresh_tight_ratio(r: dict) -> Optional[float]:
    """The fresh-tight measure: max TR% of the last 2 bars ÷ ATR-14% (`_FRESH_TIGHT_RATIO_MAX`
    is the bar; under it = clearly tight). From the persisted `fresh_2bar_tr_pct` / `atr14_pct`.
    None when not computable (base under `_FRESH_TIGHT_BASE_AGE_MIN`, short history, no ATR)."""
    tr, atr = r.get("fresh_2bar_tr_pct"), r.get("atr14_pct")
    if tr is None or atr is None:
        return None
    try:
        tr, atr = float(tr), float(atr)
    except (TypeError, ValueError):
        return None
    return tr / atr if atr > 0 else None


def _short_base_legend() -> str:
    """The one sentence that explains the short-base measure. Printed wherever the digest renders a
    short-base row (NEW TODAY or the standing COILED roster)."""
    return (
        f"A base of {_SHORT_BASE_MAX} days or fewer has no separate first and last 5 days, "
        "so it shows the last 2 bars' range against the usual daily range instead "
        f"(tight = under {_FRESH_TIGHT_RATIO_MAX:.2f} with volume dry)."
    )


def short_base_tightness(r: dict) -> str:
    """Plain-words tightness for a base of `_SHORT_BASE_MAX` sessions or fewer. Safe in both the
    HTML digest (no markup characters) and the Markdown /flags board (no underscores)."""
    ratio = fresh_tight_ratio(r)
    if ratio is None:
        return "tightness n/a"
    if r.get("fresh_tight_fires"):
        return f"last 2 bars tight ({ratio:.2f}× usual range)"
    if ratio <= _FRESH_TIGHT_RATIO_MAX:
        # `fresh_tight_fires` needs the range test AND dry volume (`_compute_fresh_tightening`): a
        # reading under the bar that did not fire failed on volume — say so rather than print a
        # sub-0.60 number the legend defines as 'tight' with no label on it.
        return f"last 2 bars {ratio:.2f}× usual range (tight on range, volume not dry)"
    return f"last 2 bars {ratio:.2f}× usual range"


def board_tightness(r: dict, *, compact: bool = False) -> str:
    """The tightness text on a /flags row (Markdown): the short-base measure for a base of
    `_SHORT_BASE_MAX` sessions or fewer, else the stored ratios - `range 0.45 · vol 0.80` on the
    board, `r0.45 v0.80` (`compact`) in the 14-day history. ONE place decides 'is this base too
    young for the ratios to mean anything', so the three /flags renders cannot drift apart. The
    digest keeps its own wording (`_fmt_coiled`, `_fmt_tightness`)."""
    if is_short_base(r.get("base_age")):
        return short_base_tightness(r)
    rr, vr = _fmt_ratio(r.get("range_contraction_ratio")), _fmt_ratio(r.get("vol_contraction_ratio"))
    return f"r{rr} v{vr}" if compact else f"range {rr} · vol {vr}"


# The digest is built as HTML with the shared helpers (#121 / #598) and sent with
# parse_mode="HTML" — every dynamic value goes through tf.esc()/tf.code()/tf.b(), so a ticker
# or a number can never 400 the message. Only the markup is hand-written.

def _fmt_coiled(r: dict) -> str:
    rr = r.get("range_contraction_ratio")
    vr = r.get("vol_contraction_ratio")
    runup = r.get("runup_pct")
    age = r.get("base_age")
    head = (
        f"  • {tf.code(r['ticker'])} — base {tf.esc(age)}d · run-up {tf.esc(_fmt_pct(runup, 0, sign=True))} · "
    )
    if is_short_base(age):       # the 1.00 / 1.00 ratios are the same bars compared with themselves
        return head + tf.esc(short_base_tightness(r))
    return head + f"range {tf.esc(_fmt_ratio(rr))} · volume {tf.esc(_fmt_ratio(vr))}"


def triggered_from_label(r: dict) -> str:
    """PURE. Plain words for the path that licensed a TRIGGERED read (`mi_flag_candidates.triggered_from`), or
    "" when the row carries none (a held TRIGGERED row, a legacy row, an unknown value). ONE place, so the digest,
    `/flags` and the 14-day history cannot word it three ways. Display only - nothing gates on it (#146)."""
    return _TRIGGERED_FROM_LABELS.get(r.get("triggered_from") or "", "")


def triggered_bucket_summary(rows: list[dict]) -> str:
    """PURE. `1 from COILED · 2 from TIGHTENING · 1 re-trigger · 1 held` - how many TRIGGERED rows each path licensed, in
    `TRIGGERED_FROM_BUCKETS` order, then how many are HELD over from yesterday (a hold carries no stamp: nothing licensed
    it today, so without this count the header's parts would not add up to the N beside it). Empty buckets are omitted;
    "" when no row carries a stamp or a hold. The line that answers "we got more breakouts - where do they come from"
    without a query (#146)."""
    counts = {b: 0 for b in TRIGGERED_FROM_BUCKETS}
    held = 0
    for r in rows:
        b = r.get("triggered_from")
        if b in counts:
            counts[b] += 1
        elif r.get("held_from_stage"):
            held += 1
    parts = [f"{n} {_TRIGGERED_FROM_LABELS[b]}" for b, n in counts.items() if n]
    if held:
        parts.append(f"{held} held")
    return " · ".join(parts)


# `compute_flag_metrics` writes the TRIGGERED row's reason as `close_52.21>base_high_close_51.90 vol_1.96x`: the second
# number is the level the gate TESTED (the base's highest CLOSE), which is not `base_high` (the highest HIGH) and is not
# stored in a column of its own. tests/test_146_unpark_* feeds the REAL detector output through this parser, so a change to
# the reason format fails a test instead of silently dropping the figure from the line.
_BASE_HIGH_CLOSE_RE = re.compile(r"base_high_close_(\d+(?:\.\d+)?)")


def triggered_close_phrase(r: dict) -> str:
    """PURE. How a TRIGGERED line states the breakout, worded against the level the gate actually tests - or "" when the
    row has no breakout close. The gate is `close > base_high_close` (the base's highest CLOSE); the old line said
    `close $X above $base_high` (the highest HIGH), which is false on about a third of reads (52 of 143 under #146, 16 of
    42 before it: the close cleared the base's best close but not its best high - HTFL 2026-10-05, close 52.21 against
    base high 52.22). Parsed from the row's `reason`; when that is missing or unreadable (a legacy row) it states the
    two numbers with no comparative, so it can never claim an ordering the gate did not test."""
    close = r.get("breakout_close")
    if close is None:
        return ""
    m = _BASE_HIGH_CLOSE_RE.search(r.get("reason") or "")
    if m:
        return f"close ${float(close):.2f} over the base's highest close ${float(m.group(1)):.2f}"
    bh = r.get("base_high")
    if bh is None:
        return f"close ${float(close):.2f}"
    return f"close ${float(close):.2f} · base high ${float(bh):.2f}"


def _fmt_triggered(r: dict) -> str:
    runup = r.get("runup_pct")
    age = r.get("base_age")
    bvr = r.get("breakout_volume_ratio")
    lab = triggered_from_label(r)
    lead = f"{tf.esc(lab)} · " if lab else ""
    head = (
        f"  • {tf.code(r['ticker'])} — {lead}base {tf.esc(age)}d · run-up {tf.esc(_fmt_pct(runup, 0, sign=True))} · "
        f"volume {tf.esc(_fmt_ratio(bvr))}×"
    )
    # Worded against the level the gate tests (the base's highest CLOSE) - see `triggered_close_phrase`.
    phrase = triggered_close_phrase(r)
    return f"{head} · {tf.esc(phrase)}" if phrase else head


# ────────────────────────────────────────────────────────────────────────
# Stage-transition push (#598, 2026-10-04)
# ────────────────────────────────────────────────────────────────────────
#
# CDNA reached TIGHTENING on 2026-08-18 — the day before an experienced trader bought it — and the
# only thing that ever carried that to the operator was a one-line "NEW TIGHTENING" roll-call of
# bare tickers: no run-up, no pivot, no tightness, nothing to chart from. This block turns that
# roll-call into the digest's first section: every ticker that moved UP into TIGHTENING or COILED on
# this scan, one line each (ticker · stage · run-up · pivot · base tightness).
#
# READ-ONLY by construction. It reads the stages the scan has ALREADY decided (`by_stage`, the
# post-M&A-filter result) and the previous stored stage (`yesterday_map`); it changes no stage,
# threshold, entry or trade path. It is a WATCH surface — a stage is a STATE, not a setup (no buy
# point, no stop; CLAUDE.md SETUP vs FAMILY) — and the message says so.
#
# Dedupe + record: one `flag_stage_transition` audit row per transition actually pushed, keyed
# `<TICKER> entered <STAGE> <scan_date>`. The key carries the SCAN date, not the wall-clock date
# the row was written, so a #672 recovery re-run of the same scan on a later calendar day still
# finds it. Only a DELIVERED row dedupes: a transition whose Telegram failed is recorded as
# `(not delivered)` and goes out again on the next run of that scan.

_TRANSITION_EVENT = "flag_stage_transition"
# Ends `_error` ON PURPOSE: the nightly `%error%` sweep and `show errors` list it, so a broken
# transition step cannot be silent.
_TRANSITION_ERROR_EVENT = "flag_stage_transition_error"

# Strongest first — the display order.
_PUSH_STAGES = ("COILED", "TIGHTENING")
# "Moved UP into a pushable stage" = rank(previous) < rank(today). Everything not listed
# (no row in the last 5 days, unqualified, WATCH, INVALIDATED) is rank 0, so re-entry from any of
# them counts; a relapse (COILED/TRIGGERED -> TIGHTENING, TRIGGERED -> COILED) never does.
# Not `_STAGE_ORDER`: that ranks WATCH above unqualified and omits INVALIDATED entirely.
_PUSH_RANK = {"TIGHTENING": 1, "COILED": 2, "TRIGGERED": 3}


def stage_transitions(
    by_stage: dict[str, list[dict]],
    yesterday_map: dict[str, str],
) -> list[dict]:
    """PURE. The tickers that moved UP into TIGHTENING or COILED on this scan.

    `by_stage` is the scan's own result AFTER the M&A / deal-pin layers ran (they rewrite a hit to
    `stage="unqualified"`, `reason="mna_filter:*"`, so it is not in the TIGHTENING / COILED bucket
    at all); `yesterday_map` is `db.get_yesterday_flag_stages` — each ticker's most recent stored
    stage over the prior 5 days. A ticker that STAYS in a stage returns nothing the next day; one
    that leaves and comes back returns again.

    Returns [{ticker, stage, prev, row}], COILED before TIGHTENING, each by run-up descending.
    """
    out: list[dict] = []
    for stage in _PUSH_STAGES:
        rows: list[dict] = []
        for r in by_stage.get(stage, []):
            # Belt and braces: a deal-pinned / M&A-suppressed row can never message, even if a
            # caller ever hands one over still filed under its pre-filter stage.
            if r.get("original_stage") or str(r.get("reason") or "").startswith("mna_filter:"):
                continue
            prev = yesterday_map.get(r["ticker"])
            if _PUSH_RANK.get(prev, 0) >= _PUSH_RANK[stage]:
                continue
            rows.append({"ticker": r["ticker"], "stage": stage, "prev": prev, "row": r})
        rows.sort(key=lambda t: (-(t["row"].get("runup_pct") or 0), t["ticker"]))
        out.extend(rows)
    return out


def _transition_key(ticker: str, stage: str, scan_date) -> str:
    d = scan_date.isoformat() if hasattr(scan_date, "isoformat") else str(scan_date)
    return f"{ticker} entered {stage} {d}"


def _fmt_tightness(r: dict) -> str:
    """Base tightness in plain numbers: the base's last 5 days against its first 5 (1.00 = no
    tightening yet; the stage bars are `_RANGE_CONTRACTION_MAX` / `_VOL_CONTRACTION_MAX`). A base of
    `_SHORT_BASE_MAX` sessions or fewer compares those 5 days with themselves — both read 1.00 — so
    it shows the last-two-bars measure instead (`short_base_tightness`)."""
    if is_short_base(r.get("base_age")):
        return short_base_tightness(r)
    parts = []
    rr, vr = r.get("range_contraction_ratio"), r.get("vol_contraction_ratio")
    if rr is not None:
        parts.append(f"range {rr:.2f}×")
    if vr is not None:
        parts.append(f"volume {vr:.2f}×")
    if r.get("fresh_tight_fires"):
        parts.append("last 2 bars tight")
    return ", ".join(parts) if parts else "—"


def _fmt_transition(t: dict) -> str:
    r = t["row"]
    pivot = r.get("pivot_high_price")
    pivot_s = f"${pivot:.2f}" if pivot is not None else "—"
    age = r.get("base_age")
    age_s = f" · base {tf.esc(age)}d" if age is not None else ""
    return (
        f"  • {tf.code(t['ticker'])} — {tf.b(t['stage'])} · "
        f"run-up {tf.esc(_fmt_pct(r.get('runup_pct'), 0, sign=True))} · pivot {tf.esc(pivot_s)} · "
        f"{tf.esc(_fmt_tightness(r))}{age_s}"
    )


_DIGEST_ROSTER_SHOWN = 8       # standing COILED names printed; the rest are a "…N more" line


def digest_sections(by_stage: dict[str, list[dict]], transitions: list[dict],
                    told: Optional[dict] = None) -> dict:
    """PURE. What the digest LISTS, by section — the ONE place that decides it, so the message
    (`build_flag_digest`) and its send record (`_record_digest_sent`) cannot drift apart.

    `new_today` = the transitions; `triggered` = TRIGGERED rows, run-up descending; `standing` = the
    COILED rows that are not announced under NEW TODAY the same night (a name is not listed twice);
    `roster_shown` / `roster_hidden` = the first `_DIGEST_ROSTER_SHOWN` standing names by tightest range
    (the printed roster) and the rest (the "…N more" line); `dropped_out` = the INVALIDATED count.

    `told` (2027-01-01 alert noise, row 4) = the names an earlier DELIVERED digest already listed, by
    section (`coiled` / `triggered`): they are left out, so `triggered` and `standing` hold new names
    only and `unchanged` counts the rest.
    """
    told = told or {}
    told_coiled = set(told.get("coiled") or [])
    told_triggered = set(told.get("triggered") or [])
    new_coiled = {t["ticker"] for t in transitions if t["stage"] == "COILED"}
    coiled = [r for r in by_stage.get("COILED", []) if r["ticker"] not in new_coiled]
    standing = [r for r in coiled if r["ticker"] not in told_coiled]
    triggered = [r for r in by_stage.get("TRIGGERED", []) if r["ticker"] not in told_triggered]
    unchanged = (len(coiled) - len(standing)
                 + len(by_stage.get("TRIGGERED", [])) - len(triggered))
    ranked = sorted(standing, key=lambda x: x.get("range_contraction_ratio") or 1)
    return {
        "new_today": transitions,
        "triggered": sorted(triggered, key=lambda x: x.get("runup_pct") or 0, reverse=True),
        "standing": standing,
        "roster_shown": ranked[:_DIGEST_ROSTER_SHOWN],
        "roster_hidden": ranked[_DIGEST_ROSTER_SHOWN:],
        "dropped_out": len(by_stage.get("INVALIDATED", [])),
        "unchanged": unchanged,
    }


def build_flag_digest(
    by_stage: dict[str, list[dict]],
    scan_date,
    transitions: list[dict],
    sections: Optional[dict] = None,
) -> Optional[str]:
    """PURE. The daily HTF digest as Telegram HTML, or None on a quiet day (no TRIGGERED, no
    COILED, no new transition). Section order: NEW TODAY (the transitions) · TRIGGERED · COILED
    that were already coiled · dropped-out count. `sections` = the caller's own `digest_sections(by_stage,
    transitions)` when it also needs them (`send_flag_digest` records the very sections it sent); omitted,
    they are derived here."""
    coiled      = by_stage.get("COILED", [])
    tightening  = by_stage.get("TIGHTENING", [])
    watch       = by_stage.get("WATCH", [])

    if sections is None:
        sections = digest_sections(by_stage, transitions)
    standing = sections["standing"]
    triggered = sections["triggered"]

    if not (triggered or standing or transitions):
        return None

    universe_total = sum(len(v) for v in by_stage.values())
    date_str = f"{scan_date.strftime('%b')} {scan_date.day}" if hasattr(scan_date, "strftime") else str(scan_date)
    lines = [
        f"🚩 {tf.b(f'HTF Scanner — {date_str}')}",
        tf.i(
            f"{universe_total} tickers scanned · {len(watch)} watch · {len(tightening)} tightening · "
            f"{len(coiled)} coiled · {len(by_stage.get('TRIGGERED', []))} triggered"
        ),
    ]

    legend_has_short = False
    if transitions:
        lines.append("")
        lines.append(f"🆕 {tf.b(f'NEW TODAY — entered TIGHTENING or COILED ({len(transitions)})')}")
        lines.extend(_fmt_transition(t) for t in transitions)
        legend = (
            "A watch list, not a trade signal — no buy point or stop is set. Range and volume are "
            "the base's last 5 days against its first 5 "
            f"(tight = range under {_RANGE_CONTRACTION_MAX:.2f}, volume under {_VOL_CONTRACTION_MAX:.2f})."
        )
        legend_has_short = any(is_short_base(t["row"].get("base_age")) for t in transitions)
        if legend_has_short:
            legend += " " + _short_base_legend()
        lines.append(tf.i(legend))

    if triggered:
        lines.append("")
        by_path = triggered_bucket_summary(triggered)          # #146: where today's breakouts came from
        lines.append(f"🎯 {tf.b(f'TRIGGERED ({len(triggered)})')}" + (f" {tf.i(by_path)}" if by_path else ""))
        for r in triggered:
            lines.append(_fmt_triggered(r))

    if standing:
        lines.append("")
        lines.append(f"🌀 {tf.b(f'COILED — still coiled ({len(standing)})')}")
        shown = sections["roster_shown"]
        for r in shown:
            lines.append(_fmt_coiled(r))
        if sections["roster_hidden"]:
            lines.append(f"  …{len(sections['roster_hidden'])} more")
        # A short-base name that has been coiled for days is in THIS roster, not in NEW TODAY, so
        # the NEW TODAY legend never reaches it (or is absent altogether): explain it here, once.
        if not legend_has_short and any(is_short_base(r.get("base_age")) for r in shown):
            lines.append(tf.i(_short_base_legend()))

    if sections.get("unchanged"):
        lines.append("")
        lines.append(f"+{sections['unchanged']} listed before, not repeated ({tf.code('/htf')})")

    # #479 (2026-07-17): the DROPPED-OUT roster (18 names on 7/17) was pure
    # scan-churn noise — a ticker leaving the watchlist isn't actionable. Keep
    # a one-line count so the churn is still visible; the roster is on `/htf`.
    # (The whole message is already suppressed when nothing actionable fired.)
    if sections["dropped_out"]:
        lines.append(f"📉 {sections['dropped_out']} dropped out ({tf.code('/htf')})")

    return tf.render(lines)


async def _delivered_transition_keys(keys: list[str]) -> set[str]:
    """Which of these `_transition_key`s already reached Telegram (a `sent` audit row exists).

    Inline query, not in db.py: db.py is on `scripts/exec_loaded_modules.txt`, so a query there
    would turn a market-agent-only change into a two-step deploy (same precedent as
    `ma_filter.should_log_mna_filter_fired`). FAILS OPEN — on any error nothing counts as
    delivered, so the worst case is a repeat on a quiet surface, never a silently dropped push.
    """
    if not keys:
        return set()
    try:
        from agents.market_intelligence.db import get_pool
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT summary FROM mi_audit_log "
                "WHERE event_type = $1 AND summary = ANY($2::text[])",
                _TRANSITION_EVENT, keys,
            )
        return {r["summary"] for r in rows}
    except Exception as e:
        logger.warning(f"flag transition dedupe lookup failed (fail-open): {e}")
        return set()


async def _record_transitions(transitions: list[dict], scan_date, outcome: str) -> None:
    """One `flag_stage_transition` audit row per transition. `outcome` is "sent" (the row's summary
    is the bare dedupe key) or "not delivered" (the key plus a suffix, so it does NOT dedupe)."""
    from agents.market_intelligence import db
    for t in transitions:
        r = t["row"]
        key = _transition_key(t["ticker"], t["stage"], scan_date)
        summary = key if outcome == "sent" else f"{key} ({outcome})"
        detail = json.dumps({
            "ticker": t["ticker"],
            "stage": t["stage"],
            "prev_stage": t["prev"],
            "scan_date": str(scan_date),
            "run_up_pct": r.get("runup_pct"),
            "pivot_high_price": r.get("pivot_high_price"),
            "range_contraction_ratio": r.get("range_contraction_ratio"),
            "vol_contraction_ratio": r.get("vol_contraction_ratio"),
            "base_age": r.get("base_age"),
            "telegram": outcome,
        }, default=str)
        await db.log_audit_event(_TRANSITION_EVENT, summary, detail)


# One row per digest SEND (#697 item 1b, 2026-10-11). Before this a send left no trace anywhere — only a
# stage TRANSITION wrote a row (`flag_stage_transition`: 2 since deploy, 5 scan days), so "did we tell him
# about X?" could not be answered from prod (CDNA 2026-08-18 is still unprovable). Ends in neither `_error`
# nor a transition key: it is a send log, not a dedupe key — a #672 recovery re-run of the same scan sends a
# second message and writes a second row (the summary carries the SCAN date; the audit row its own clock).
_DIGEST_SENT_EVENT = "flag_digest_sent"
_DIGEST_SENT_ERROR_EVENT = "flag_digest_sent_error"


# ── "Told" state (alert noise row 4) — which names an earlier DELIVERED message already listed. Read from
# the last row that was SENT (a "not delivered" row never counts), or from a later `*_told_pruned` row, which
# only ever REMOVES names (one that left the list on a night with nothing to send), so it returns as new.
_DIGEST_TOLD_PRUNED_EVENT = "flag_digest_told_pruned"


async def read_told(sent_event: str, pruned_event: str) -> Optional[dict]:
    """The names already listed, by section. `{}` when nothing was ever sent; None when the read FAILED
    (the caller then sends everything, as before this change). Also used by `parabolic_digest`."""
    try:
        from agents.market_intelligence.db import get_pool
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT detail FROM mi_audit_log "
                "WHERE (event_type = $1 AND summary LIKE '%(sent)') OR event_type = $2 "
                "ORDER BY created_at DESC, id DESC LIMIT 1",
                sent_event, pruned_event,
            )
        if row is None:
            return {}
        detail = json.loads(row["detail"])
        if "told" in detail:
            return detail["told"]
        # A row written before this change: what it printed.
        return {k: detail.get(k) or [] for k in ("coiled", "triggered")}
    except Exception as e:
        logger.warning(f"{sent_event}: already-listed read failed ({e}) — sending the full list")
        return None


def told_after(previous: dict, current: dict, shown: dict) -> dict:
    """PURE. Per section: names told before and still there, plus the names this message lists."""
    return {k: sorted((set(previous.get(k) or []) & set(current[k])) | set(shown.get(k) or []))
            for k in current}


async def prune_told(previous: Optional[dict], current: dict, pruned_event: str, label: str) -> None:
    """On a night with nothing to send: drop names that left the list. Writes only when some did."""
    if not previous:
        return
    kept = told_after(previous, current, {})
    if all(set(kept[k]) == set(previous.get(k) or []) for k in current):
        return
    from agents.market_intelligence import db
    await db.log_audit_event(pruned_event, f"{label} already-listed names pruned (nothing sent)",
                             json.dumps({"told": kept}))


def _digest_record(sections: dict, scan_date, outcome: str,
                   told: Optional[dict] = None) -> tuple[str, str]:
    """PURE. (summary, detail-JSON) for the send record: the tickers each section LISTED, taken from the
    same `digest_sections` the message was built from, plus which of the standing COILED names the
    8-name roster did not print (`coiled_not_shown`) — truncation must be visible, or "did we tell him
    about X" is unanswerable for the ninth name."""
    d = scan_date.isoformat() if hasattr(scan_date, "isoformat") else str(scan_date)
    detail = json.dumps({
        "scan_date": d,
        "telegram": outcome,
        "new_today": [t["ticker"] for t in sections["new_today"]],
        "triggered": [r["ticker"] for r in sections["triggered"]],
        "coiled": [r["ticker"] for r in sections["roster_shown"]],
        "coiled_not_shown": [r["ticker"] for r in sections["roster_hidden"]],
        "dropped_out": sections["dropped_out"],
        **({"told": told} if told is not None else {}),
    })
    return f"flag digest {d} ({outcome})", detail


async def _record_digest_sent(sections: dict, scan_date, outcome: str,
                              told: Optional[dict] = None) -> None:
    """Write the send record. NEVER raises: the digest has already reached (or failed to reach) the
    operator, and a broken record must not break the scan.

    Two different failures, two different signals. A failed audit WRITE is only a logged warning:
    `db.log_audit_event` swallows its own errors and never raises, so no `_error` row can follow it - a night
    that sent a digest but has no `flag_digest_sent` row IS the signal. `flag_digest_sent_error` names a
    record-BUILD failure (`_digest_record`, e.g. the detail JSON could not be encoded); it ends `_error`, so
    the nightly `%error%` sweep lists it."""
    from agents.market_intelligence import db
    try:
        summary, detail = _digest_record(sections, scan_date, outcome, told)
        await db.log_audit_event(_DIGEST_SENT_EVENT, summary, detail)
    except Exception as e:
        logger.exception(f"flag digest send record failed: {e}")
        try:
            await db.log_audit_event(
                _DIGEST_SENT_ERROR_EVENT,
                f"flag digest send record failed for {scan_date}: {type(e).__name__}",
                detail=str(e)[:500],
            )
        except Exception as e2:
            logger.warning(f"flag digest send record: the error row could not be written either: {e2}")


async def send_flag_digest(
    by_stage: dict[str, list[dict]],
    scan_date: date,
    yesterday_map: Optional[dict[str, str]] = None,
) -> None:
    """The daily HTF digest — NEW TODAY (stage transitions, #598) + TRIGGERED + COILED + a
    dropped-out count. TRIGGERED and COILED list only names no delivered digest has listed since
    they joined (alert noise row 4); suppressed entirely when there is no new transition and no
    such name.

    The transitions live at the TOP of this digest rather than in a message of their own because
    this digest already reaches the operator at 17:25 ET from the same run: a second message a
    minute apart would be noise, and the old "NEW TIGHTENING" roll-call it replaces was already
    the transition surface — it just carried no numbers.

    WATCH-only stocks are silenced — too noisy at 40-50/day. They live in
    `mi_flag_candidates` and surface via `/flags watch` on demand.
    """
    from agents.market_intelligence.briefing import send_telegram_message

    if yesterday_map is None:
        from agents.market_intelligence import db
        yesterday_map = await db.get_yesterday_flag_stages(scan_date)

    transitions: list[dict] = []
    try:
        transitions = stage_transitions(by_stage, yesterday_map)
        if transitions:
            delivered = await _delivered_transition_keys(
                [_transition_key(t["ticker"], t["stage"], scan_date) for t in transitions]
            )
            transitions = [
                t for t in transitions
                if _transition_key(t["ticker"], t["stage"], scan_date) not in delivered
            ]
    except Exception as e:
        # The roster still goes out; the lost transitions are named in the nightly error sweep.
        logger.exception(f"flag transition detection failed: {e}")
        transitions = []
        from agents.market_intelligence import db
        await db.log_audit_event(
            _TRANSITION_ERROR_EVENT,
            f"flag stage-transition detection failed for {scan_date}: {type(e).__name__}",
            detail=str(e)[:500],
        )

    told = await read_told(_DIGEST_SENT_EVENT, _DIGEST_TOLD_PRUNED_EVENT)
    current = {
        "coiled": [r["ticker"] for r in by_stage.get("COILED", [])],
        "triggered": [r["ticker"] for r in by_stage.get("TRIGGERED", [])],
    }
    sections = digest_sections(by_stage, transitions, told)
    msg = build_flag_digest(by_stage, scan_date, transitions, sections)
    if msg is None:
        await prune_told(told, current, _DIGEST_TOLD_PRUNED_EVENT, "flag digest")
        logger.info("flag_scan: no new triggered/coiled name or transition — digest suppressed")
        return

    from shared.telegram_hold import withholding
    ok = await send_telegram_message(msg, parse_mode="HTML")
    # A missed-job re-run withholds its messages (the send still returns True): not delivered, so not told.
    outcome = "sent" if ok and not withholding() else "not delivered"
    # The send record is written OUTSIDE the transition try/except above (and in a `finally`): a broken
    # transition step must not lose the record that a digest went out. One row per send, delivered or
    # not; a suppressed day (msg is None, returned above) sent nothing and writes nothing.
    try:
        if transitions:
            await _record_transitions(transitions, scan_date, outcome)
    finally:
        shown = {
            "coiled": [r["ticker"] for r in sections["roster_shown"]]
                      + [t["ticker"] for t in sections["new_today"] if t["stage"] == "COILED"],
            "triggered": [r["ticker"] for r in sections["triggered"]],
        }
        await _record_digest_sent(sections, scan_date, outcome,
                                  told_after(told or {}, current, shown))
    if ok is False:
        from core.notifications import notify_job_failure
        await notify_job_failure("flag_continuation_scan", "the coiled-setup list was NOT delivered")


# ────────────────────────────────────────────────────────────────────────
# Consolidated EOD digest for the 5 intraday entry-technique shadow detectors
# (#168 noise fix, 2026-06-07). Replaces ~23/day per-tick pings (now default-off)
# with ONE 16:00 ET roll-up. Reads the persisted tables only — detection +
# telemetry are unchanged; this is purely the surfacing layer.
# ────────────────────────────────────────────────────────────────────────

# (table, date_col, emoji, label) — every intraday entry-technique detector.
_INTRADAY_SIGNAL_TABLES = [
    ("mi_flag_breaks",         "break_date",    "🎯", "Flag-break"),
    ("mi_flag_ma_pullbacks",   "pullback_date", "📉", "MA-pullback"),
    ("mi_flag_support_tests",  "test_date",     "🛡", "Support-test"),
    ("mi_flag_undercut_rally", "ur_date",       "↩️", "Undercut&Rally"),
    ("mi_flag_low_vol_rests",  "rest_date",     "😴", "Low-vol-rest"),
]

# Parent-flag stage tag for the EOD roll-up (the operator asked the digest to show the stage too).
_STAGE_EMOJI = {"TIGHTENING": "🔧", "COILED": "🌀", "TRIGGERED": "🎯"}


def _build_intraday_signals_digest(scan_date, per_detector) -> Optional[str]:
    """Pure formatter for the EOD entry-technique digest.

    `per_detector`: list of (emoji, label, [(ticker, in_cohort_bool, parent_stage), ...]).
    Returns the message, or None when EVERY detector is empty (suppress on
    zero-fire days — no message at all).
    """
    sections, total = [], 0
    for emoji, label, rows in per_detector:
        if not rows:
            continue
        total += len(rows)
        names = ", ".join(_STAGE_EMOJI.get(st, "") + ("🍬" if c else "") + t for t, c, st in rows[:15])
        more = f" …+{len(rows) - 15}" if len(rows) > 15 else ""
        sections.append(f"{emoji} *{label}* ({len(rows)}): {names}{more}")
    if not sections:
        return None
    date_str = scan_date.strftime("%b %d") if hasattr(scan_date, "strftime") else str(scan_date)
    return "\n".join([
        f"📋 *Stocks-in-Play — entry-technique signals · {date_str}*",
        f"_{total} shadow signals across {len(sections)} techniques · stage 🔧tight 🌀coil 🎯trig · telemetry only, no entries._",
        "",
        *sections,
        "",
        "_Drill-down: `/detectors` · shadow eval pending N≥10._",
    ])


async def run_intraday_signals_eod_digest(scan_date) -> int:
    """One consolidated EOD digest of the day's intraday entry-technique signals
    (#168). Reads each detector's table for `scan_date` and suppresses entirely
    on zero-fire days. Error-isolated per table — a missing table (e.g. a
    detector not yet shipped) skips that section, never the digest.
    #479: no longer Telegrams directly — the render text goes to
    close_digest.contribute("SIGNALS", ...) and lands in the 16:55 Market
    Close Digest (this runner is job-exclusive to intraday_signals_eod_digest).
    """
    from agents.market_intelligence import db
    from agents.market_intelligence.close_digest import contribute
    pool = await db.get_pool()
    per_detector = []
    async with pool.acquire() as conn:
        for table, dcol, emoji, label in _INTRADAY_SIGNAL_TABLES:
            try:
                rows = await conn.fetch(
                    f"SELECT ticker, COALESCE(in_sugar_baby_cohort, false) AS coh, parent_stage "
                    f"FROM {table} WHERE {dcol} = $1 ORDER BY ticker",
                    scan_date,
                )
            except Exception as e:
                logger.warning(f"intraday signals digest: {table} skipped — {e}")
                rows = []
            per_detector.append((emoji, label,
                                 [(r["ticker"], r["coh"], r["parent_stage"]) for r in rows]))
    msg = _build_intraday_signals_digest(scan_date, per_detector)
    if msg is None:
        logger.info("intraday signals EOD digest: zero fires — suppressed")
        return 0
    contribute("SIGNALS", msg)
    return sum(len(rows) for _, _, rows in per_detector)


# ────────────────────────────────────────────────────────────────────────
# Intraday flag-break detector (#94, ADR 0005, 2026-05-23 ship Commit 1)
# ────────────────────────────────────────────────────────────────────────
#
# The EOD `run_flag_scan` above is the IDENTIFICATION layer — it knows
# which stocks have tight bases + persists `base_high` and `base_low`
# per ticker. But classifying TRIGGERED at 5:25 PM ET means we observe
# the breakout AFTER intraday move has played out. Per #92 evidence,
# entering at next-day open shows -2.66% avg 10d returns + -2.03%
# overnight fade — the EOD measurement is structurally post-hoc.
#
# This detector adds the EXECUTION layer: real-time 5-min scan during
# market hours that fires when price tags base_high with volume
# confirmation. Telemetry-only first ship (shadow phase). Forward-
# return analysis at N>=10 settled (filed via data_gated_reviews YAML
# in Commit 2).

# Volume gate thresholds (per Gemini 2026-05-23 review):
_INTRADAY_BREAK_OPENING_MIN_VOL_FRAC = 0.15  # before 10:00 AM ET, today_vol >= 15% ADV
_INTRADAY_BREAK_OPENING_WINDOW_MIN = 30      # apply opening guard for first 30 min


async def run_intraday_flag_break_scan(scan_time):
    """Intraday range-break detection on TIGHTENING/COILED/TRIGGERED tickers.

    Reads the most-recent flag-classification (MAX(scan_date) before today,
    market holidays excluded by `session_night_sql`), filters to
    stage IN (TIGHTENING, COILED, TRIGGERED). For each candidate
    ticker, checks if current price > base_high AND volume-pace
    projection clears ADV (with opening-30min raw-volume floor to
    prevent block-trade false positives). New breaks are inserted
    into mi_flag_breaks (UNIQUE on ticker+break_date) and the
    consolidated Telegram alert fires.

    Args:
        scan_time: datetime in ET timezone

    Returns:
        int: count of new breaks inserted this scan
    """
    from agents.market_intelligence import db
    from agents.market_intelligence.collector import et_today, get_snapshot_all

    # Time gate (the cron is */5; we don't want pre-9:35 or post-3:55)
    if not (_dt_time(9, 35) <= scan_time.time() <= _dt_time(15, 55)):
        return 0

    minutes_since_open = (scan_time.hour - 9) * 60 + scan_time.minute - 30
    if minutes_since_open <= 0:
        return 0

    pool = await db.get_pool()
    async with pool.acquire() as conn:
        # 1. Load latest pre-today flag classification for TIGHTENING/COILED/TRIGGERED.
        # MAX(scan_date) < CURRENT_DATE does not by itself skip a holiday (the scan used to write junk rows on
        # one): `session_night_sql` does, so the morning after Memorial Day reads Friday's scan.
        # Idempotency guard (#145, 2026-05-28): exclude candidates whose prior
        # bar already closed above base_high. ADTN/IREN 2026-05-27 broke from
        # TIGHTENING with no intervening COILED stage; flag_detector's TRIGGERED
        # branch then required a COILED prerequisite, so they stayed
        # TIGHTENING despite close > base_high_close. (Since #146, 2026-10-11, a
        # TIGHTENING label licenses the read, so that case now reads TRIGGERED;
        # this guard is unchanged and is now belt-and-suspenders for it.) Without this guard,
        # the next day's intraday detector treats them as still-pre-break and
        # false-fires. Per user principle 2026-05-28: "if it breaks the range,
        # it's a flag break" — a break already realized yesterday isn't a
        # fresh break today.
        candidates = await conn.fetch(f"""
            WITH latest AS (
                SELECT MAX(scan_date) AS d FROM mi_flag_candidates
                WHERE scan_date < CURRENT_DATE
                  {session_night_sql(1)}
            )
            SELECT DISTINCT ON (c.ticker)
                   c.ticker, c.scan_date, c.stage, c.base_high, c.base_low, c.base_age,
                   c.pivot_high_price, c.runup_pct, c.rmv_5d, c.rmv_15d, c.range_contraction_ratio,
                   c.vol_contraction_ratio, c.atr_14, c.sma_10, c.sma_20
            FROM mi_flag_candidates c
            LEFT JOIN mi_daily_closes dc
                   ON dc.ticker = c.ticker
                  AND dc.trade_date = c.scan_date
            WHERE c.scan_date = (SELECT d FROM latest)
              AND c.stage IN ('TIGHTENING', 'COILED', 'TRIGGERED')
              AND c.base_high IS NOT NULL
              AND c.base_high > 0
              AND (dc.close IS NULL OR dc.close <= c.base_high)
            ORDER BY c.ticker, c.scan_date DESC
        """, recent_non_trading_days(et_today()))
        if not candidates:
            return 0

        watchlist = {r["ticker"]: dict(r) for r in candidates}

        # 3. Pre-fetch ADV-20 for the watchlist tickers (single batch query).
        # PERCENTILE_CONT(0.5) median, matching db.get_adv_from_daily_closes
        # SSoT — median is spike-immune (a single 5x-volume day distorts
        # mean but not median). Mean ADV would silently let block-trade
        # gappers fail the volume gate during normal sessions.
        adv_rows = await conn.fetch("""
            SELECT ticker,
                   PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY volume) AS adv_20
            FROM (
                SELECT ticker, volume,
                       ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY trade_date DESC) AS rn
                FROM mi_daily_closes
                WHERE ticker = ANY($1::text[])
                  AND trade_date >= CURRENT_DATE - INTERVAL '40 days'
                  AND volume > 0
            ) sub
            WHERE rn <= 20
            GROUP BY ticker
        """, list(watchlist.keys()))
        adv_map = {r["ticker"]: int(r["adv_20"] or 0) for r in adv_rows}

        # 4. Tickers already broken today (skip — UNIQUE-constraint dedup)
        already_broken = await conn.fetch("""
            SELECT ticker FROM mi_flag_breaks WHERE break_date = CURRENT_DATE
        """)
        already_set = {r["ticker"] for r in already_broken}

    # 5. Batch snapshot fetch (single Polygon API call).
    snapshots = await get_snapshot_all()
    if not snapshots:
        logger.warning("intraday_flag_break_scan: empty snapshot fetch; skipping")
        return 0

    # 6. Per-ticker detection
    new_breaks: list[dict] = []
    for ticker, cand in watchlist.items():
        if ticker in already_set:
            continue
        snap = snapshots.get(ticker)
        if not snap:
            continue
        # Same price fallback chain as 9M scan
        current_price = (
            snap.get("day", {}).get("c")
            or snap.get("min", {}).get("c")
            or snap.get("lastTrade", {}).get("p")
            or 0
        )
        if current_price <= 0:
            continue

        base_high = float(cand["base_high"])
        if current_price <= base_high:
            continue  # no break

        today_volume = int(snap.get("day", {}).get("v") or 0)
        adv_20 = adv_map.get(ticker, 0)
        if adv_20 <= 0 or today_volume <= 0:
            continue  # need volume context

        # Volume-pace projection: full-day pace must meet ADV
        projected_full_day = int(today_volume * (390.0 / minutes_since_open))
        if projected_full_day < adv_20:
            continue

        # Opening-30min block-trade guard (per Gemini 2026-05-23):
        # before 10:00 AM ET, additionally require raw absolute floor
        # to prevent single-print institutional blocks forging false projections.
        if minutes_since_open < _INTRADAY_BREAK_OPENING_WINDOW_MIN:
            if today_volume < adv_20 * _INTRADAY_BREAK_OPENING_MIN_VOL_FRAC:
                continue

        pct_above = (current_price - base_high) / base_high * 100.0
        volume_pct = today_volume / adv_20 * 100.0

        new_breaks.append({
            "ticker": ticker,
            "minutes_since_open": minutes_since_open,
            "parent_stage": cand["stage"],
            "parent_scan_date": cand["scan_date"],
            "base_high": base_high,
            "base_low": float(cand["base_low"]) if cand["base_low"] else None,
            "base_age": cand["base_age"],
            "pivot_high": float(cand["pivot_high_price"]) if cand.get("pivot_high_price") else None,
            "runup_pct": cand.get("runup_pct"),
            "rmv_5d": cand.get("rmv_5d"),
            "rmv_15d": cand.get("rmv_15d"),
            "range_contraction_ratio": cand.get("range_contraction_ratio"),
            "vol_contraction_ratio": cand.get("vol_contraction_ratio"),
            "atr_14": cand.get("atr_14"),
            "sma_10": cand.get("sma_10"),
            "sma_20": cand.get("sma_20"),
            "break_price": current_price,
            "pct_above_base_high": pct_above,
            "today_volume": today_volume,
            "adv_20": adv_20,
            "volume_pct_of_adv": volume_pct,
            "projected_full_day_volume": projected_full_day,
            "in_sugar_baby_cohort": False,  # cohort retired 2026-11-09; column kept
            "cohort_count_180d": None,
        })

    if not new_breaks:
        return 0

    # 7. Persist + audit + HTF shadow (consolidated single message below). #402(5): the shadow
    # insert used to acquire its OWN connection per break (N+1 acquires for N breaks) — folded into
    # this same pool.acquire() so all N breaks share ONE connection.
    async with pool.acquire() as conn:
        for b in new_breaks:
            await conn.execute("""
                INSERT INTO mi_flag_breaks (
                    ticker, break_date, break_time, minutes_since_open,
                    parent_stage, parent_scan_date, base_high, base_low, base_age,
                    break_price, pct_above_base_high,
                    today_volume, adv_20, volume_pct_of_adv, projected_full_day_volume,
                    in_sugar_baby_cohort, cohort_count_180d
                ) VALUES (
                    $1, CURRENT_DATE, NOW(), $2,
                    $3, $4, $5, $6, $7,
                    $8, $9,
                    $10, $11, $12, $13,
                    $14, $15
                )
                ON CONFLICT (ticker, break_date) DO NOTHING
            """,
                b["ticker"], b["minutes_since_open"],
                b["parent_stage"], b["parent_scan_date"],
                b["base_high"], b["base_low"], b["base_age"],
                b["break_price"], b["pct_above_base_high"],
                b["today_volume"], b["adv_20"], b["volume_pct_of_adv"],
                b["projected_full_day_volume"],
                b["in_sugar_baby_cohort"], b["cohort_count_180d"],
            )
            # Audit event — contract per ADR 0005 §discipline:
            #   {TICKER} stage={stage} pct_above={X.X}% vol_pct_adv={Y}%
            try:
                await db.log_audit_event(
                    "intraday_flag_break",
                    f"{b['ticker']} stage={b['parent_stage']} "
                    f"pct_above={b['pct_above_base_high']:+.1f}% "
                    f"vol_pct_adv={b['volume_pct_of_adv']:.0f}%"
                )
            except Exception as e:
                logger.debug(f"intraday_flag_break audit failed (non-critical): {e}")

            # HTF breakout-entry SHADOW (#356 Phase 3) — record the would-be order SHAPE for this
            # break. NO order is submitted; this is the edge dataset for the later paper gate.
            # Records ALL stages (no pre-gate) + would-be REJECTS (would_reject_reason, not
            # dropped). Wrapped PER BREAK so a shadow failure can NEVER break the live #94
            # detection above AND one bad break can't drop the shadow rows for the rest of the
            # tick (the edge dataset would accrue silent holes — #370 class).
            try:
                _spec, _wreject = prepare_htf_breakout_order(
                    base_high=b["base_high"], base_low=b["base_low"],
                    sma_10=b.get("sma_10"), sma_20=b.get("sma_20"), regime_record=None)
                # #402(3): re-derived from the persisted pivot_high_price/base_low/runup_pct — the
                # 2-line compute superseding the Phase-1-persist follow-up (both NULL before).
                # flagpole_ratio = pivot_high/runup_low = 1 + runup_pct (runup_pct is already that
                # ratio minus 1, compute_flag_metrics L744). flag_depth_pct = the pullback fraction
                # off the pole top = 1 - base_low/pivot_high (the gate this detector qualifies on,
                # compute_flag_metrics L842).
                _pivot_high = b.get("pivot_high")
                _flagpole_ratio = (1.0 + b["runup_pct"]) if b.get("runup_pct") is not None else None
                _flag_depth_pct = (
                    1.0 - (b["base_low"] / _pivot_high)
                    if _pivot_high and b.get("base_low") is not None else None
                )
                await db.insert_htf_breakout_shadow(
                    b["ticker"], scan_time.date(), break_time=scan_time,
                    parent_scan_date=b["parent_scan_date"], parent_stage=b["parent_stage"],
                    base_high=b["base_high"], base_low=b["base_low"], base_age=b["base_age"],
                    runup_pct=b.get("runup_pct"),
                    flagpole_ratio=_flagpole_ratio, flag_depth_pct=_flag_depth_pct,
                    rmv_5d=b.get("rmv_5d"), rmv_15d=b.get("rmv_15d"),
                    range_contraction_ratio=b.get("range_contraction_ratio"),
                    vol_contraction_ratio=b.get("vol_contraction_ratio"),
                    atr_14=b.get("atr_14"),
                    entry_price=_spec["entry_price"], limit_price=_spec["limit_price"],
                    stop_loss_price=_spec["stop_loss_price"], stop_kind=_spec["stop_kind"],
                    max_loss_pct=_spec["max_loss_pct"], risk_per_share=_spec["risk_per_share"],
                    risk_dollars=_spec["risk_dollars"], shares=_spec["shares"],
                    position_size=_spec["position_size"], notional_basis=_spec["notional_basis"],
                    would_reject_reason=_wreject,
                    minutes_since_open=b["minutes_since_open"], today_volume=b["today_volume"],
                    adv_20=b["adv_20"], volume_pct_of_adv=b["volume_pct_of_adv"],
                    target_r=_HTF_BREAKOUT_TARGET_R, conn=conn)
            except Exception as _e:   # loud-ok: shadow telemetry, must not break the live #94 scan
                logger.warning(
                    f"htf_breakout_shadow record failed for {b.get('ticker')} (non-critical): {_e}")

    # Per-tick Telegram OFF by default for this shadow detector (#168 noise fix,
    # 2026-06-07). DB writes + audit still fire; the day's breaks are surfaced in
    # ONE 16:00 ET consolidated digest (run_intraday_signals_eod_digest) instead
    # of ~7 per-tick pings. Toggle SHADOW_DETECTOR_TELEGRAM_ENABLED=true to
    # re-enable per-tick (e.g. a #168 graduation experiment) — DEFAULT FALSE so a
    # DR restore / fresh env can't silently bring the noise back (code is SoT).
    if env_is_true("SHADOW_DETECTOR_TELEGRAM_ENABLED"):
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            clock = scan_time.strftime("%H:%M")
            lines = [
                f"🎯 *Intraday Flag-Breaks ({len(new_breaks)} new)*",
                f"_5-min scan at {clock} ET — telemetry only, no entries submitted._",
                "",
            ]
            for b in new_breaks:
                lines.append(
                    f"• `{b['ticker']}` — broke ${b['base_high']:.2f} "
                    f"at {b['pct_above_base_high']:+.1f}% "
                    f"(base {b['base_age']}d {b['parent_stage']}, "
                    f"vol {b['volume_pct_of_adv']:.0f}% ADV)"
                )
            lines.append("")
            lines.append("_Drill-down: `/detectors` for today's full list + recent history_")
            await send_telegram_message("\n".join(lines))
        except Exception as e:
            logger.error(f"intraday_flag_break Telegram failed (non-critical): {e}")

    logger.info(f"intraday_flag_break_scan: {len(new_breaks)} new breaks detected")
    return len(new_breaks)


# ────────────────────────────────────────────────────────────────────────
# Intraday support-test detector (#95, entry-technique #2)
# ────────────────────────────────────────────────────────────────────────
#
# Counter-trend mechanic within established range. Detects when price
# intraday tags base_low (or undercuts within tolerance) AND bounces
# back above it — the classic Wyckoff/Livermore/Morales "Spring" /
# "Shakeout" / "Springboard" pattern.
#
# Per memory/user_tight_range_entry_techniques.md Entry #2:
#   "Tightest stop placement (just below `base_low`); BEST R:R if it
#    works; low signal/noise"
# Per Morales: "Volume is generally not a factor" — design departure
# from #94 (breakout requires volume confirmation).
#
# Stateless within-snapshot detection — uses day.l (intraday low so
# far) + day.c (current close) instead of multi-tick state.

# Support-test thresholds
_SUPPORT_TEST_TAG_TOL_PCT       = 1.0  # day_low within ±1% of base_low counts as a tag
_SUPPORT_TEST_MAX_UNDERCUT_PCT  = 2.0  # day_low no more than 2% BELOW base_low (else falling knife)
_SUPPORT_TEST_BOUNCE_FLOOR_PCT  = 0.5  # current_price at least 0.5% above day_low
_SUPPORT_TEST_HOLD_FLOOR_PCT    = 0.5  # current_price at least 0.5% above base_low (currently holding)

# U&R (Undercut & Rally) — #98, entry-technique #5 (Morales / OWL). The depth band
# is ADJACENT to (deeper than) the support-test ≤2% band above, so the two detectors
# never fire on the same bar — the DEPTH of the probe is what distinguishes a U&R
# (a real stop-run that reclaims) from a support-test (a shallow touch that holds).
_UR_MIN_UNDERCUT_PCT  = 2.0   # must undercut base_low by MORE than this (else it's a support-test)
_UR_MAX_UNDERCUT_PCT  = 8.0   # ...but no deeper than this — beyond is a breakdown, not a shakeout
_UR_RECLAIM_FLOOR_PCT = 0.0   # current price back at/above base_low (reclaimed the undercut level)


def is_undercut_rally(
    base_low: float,
    undercut_low: float,
    current_price: float,
    *,
    min_undercut_pct: float = _UR_MIN_UNDERCUT_PCT,
    max_undercut_pct: float = _UR_MAX_UNDERCUT_PCT,
    reclaim_floor_pct: float = _UR_RECLAIM_FLOOR_PCT,
) -> bool:
    """U&R (Undercut & Rally) — Morales/OWL, entry-technique #5. Pure predicate.

    A SHALLOW stop-run BELOW a prior low (`base_low`) that then RECLAIMS back above
    it. The undercut depth band is adjacent to — and deeper than — the support-test
    detector's ≤2% touch, so the two never double-count the same bar:
      - undercut depth in (min_undercut_pct, max_undercut_pct]  → a real probe, not a
        shallow tag (support-test territory) and not a breakdown
      - current_price reclaimed at/above base_low × (1 + reclaim_floor_pct/100)

    `undercut_low` is the day's low (the deepest point of the shakeout) and doubles as
    the STOP / Morales "selling guide". NO volume input — per Morales, "volume is
    generally not a factor". Returns True iff the shape matches.
    """
    if base_low <= 0 or undercut_low <= 0 or current_price <= 0:
        return False
    undercut_pct = (base_low - undercut_low) / base_low * 100.0  # +ve = below base_low
    if not (min_undercut_pct < undercut_pct <= max_undercut_pct):
        return False
    reclaim_target = base_low * (1.0 + reclaim_floor_pct / 100.0)
    return current_price >= reclaim_target


async def run_intraday_support_test_scan(scan_time):
    """Intraday support-test detection on TIGHTENING/COILED/TRIGGERED tickers.

    Reads the most-recent flag-classification (MAX(scan_date) before today,
    market holidays excluded by `session_night_sql`), filters to
    stage IN (TIGHTENING, COILED, TRIGGERED). For each candidate
    ticker, evaluates whether the day's intraday low tested base_low
    AND price has bounced back above it. NO volume gate (per Morales
    methodology). New tests inserted into mi_flag_support_tests
    (UNIQUE on ticker+test_date) and a consolidated Telegram digest
    fires.

    Gates (stateless within-snapshot):
      1. day.l ≤ base_low × 1.01 — tested low (within tolerance)
      2. day.l ≥ base_low × 0.98 — clean test, not falling knife
      3. day.c ≥ base_low × 1.005 — currently holding above base_low
      4. (day.c − day.l) / day.l ≥ 0.005 — minimum bounce magnitude

    Args:
        scan_time: datetime in ET timezone

    Returns:
        int: count of new support tests inserted this scan
    """
    from agents.market_intelligence import db
    from agents.market_intelligence.collector import et_today, get_snapshot_all

    if not (_dt_time(9, 35) <= scan_time.time() <= _dt_time(15, 55)):
        return 0

    minutes_since_open = (scan_time.hour - 9) * 60 + scan_time.minute - 30
    if minutes_since_open <= 0:
        return 0

    pool = await db.get_pool()
    async with pool.acquire() as conn:
        # Idempotency guard (#145, 2026-05-28) — see flag-break loader for context.
        candidates = await conn.fetch(f"""
            WITH latest AS (
                SELECT MAX(scan_date) AS d FROM mi_flag_candidates
                WHERE scan_date < CURRENT_DATE
                  {session_night_sql(1)}
            )
            SELECT DISTINCT ON (c.ticker)
                   c.ticker, c.scan_date, c.stage, c.base_high, c.base_low, c.base_age
            FROM mi_flag_candidates c
            LEFT JOIN mi_daily_closes dc
                   ON dc.ticker = c.ticker
                  AND dc.trade_date = c.scan_date
            WHERE c.scan_date = (SELECT d FROM latest)
              AND c.stage IN ('TIGHTENING', 'COILED', 'TRIGGERED')
              AND c.base_low IS NOT NULL
              AND c.base_low > 0
              AND (c.base_high IS NULL OR dc.close IS NULL OR dc.close <= c.base_high)
            ORDER BY c.ticker, c.scan_date DESC
        """, recent_non_trading_days(et_today()))
        if not candidates:
            return 0

        watchlist = {r["ticker"]: dict(r) for r in candidates}

        adv_rows = await conn.fetch("""
            SELECT ticker,
                   PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY volume) AS adv_20
            FROM (
                SELECT ticker, volume,
                       ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY trade_date DESC) AS rn
                FROM mi_daily_closes
                WHERE ticker = ANY($1::text[])
                  AND trade_date >= CURRENT_DATE - INTERVAL '40 days'
                  AND volume > 0
            ) sub
            WHERE rn <= 20
            GROUP BY ticker
        """, list(watchlist.keys()))
        adv_map = {r["ticker"]: int(r["adv_20"] or 0) for r in adv_rows}

        already_tested = await conn.fetch("""
            SELECT ticker FROM mi_flag_support_tests WHERE test_date = CURRENT_DATE
        """)
        already_set = {r["ticker"] for r in already_tested}

    snapshots = await get_snapshot_all()
    if not snapshots:
        logger.warning("intraday_support_test_scan: empty snapshot fetch; skipping")
        return 0

    new_tests: list[dict] = []
    for ticker, cand in watchlist.items():
        if ticker in already_set:
            continue
        snap = snapshots.get(ticker)
        if not snap:
            continue

        day = snap.get("day") or {}
        day_low = day.get("l")
        current_price = (
            day.get("c")
            or snap.get("min", {}).get("c")
            or snap.get("lastTrade", {}).get("p")
            or 0
        )
        if not day_low or day_low <= 0 or current_price <= 0:
            continue

        base_low = float(cand["base_low"])

        # Cheap snapshot-based pre-screen on day_low — if even the day's low
        # didn't touch base_low, skip without the Polygon recency fetch.
        tag_upper = base_low * (1.0 + _SUPPORT_TEST_TAG_TOL_PCT / 100.0)
        if day_low > tag_upper:
            continue  # never tested today at all

        # Recency check — replace day_low with min(low) over last K minutes.
        # day_low is cumulative-state; once a ticker touches base_low at 10:00
        # AM, day_low gates fire all afternoon. recent_low gates fire only
        # while the test is still LIVE (advisor 2026-05-26 + #124 data).
        recent_low, recent_low_time = await _recent_low_in_window(ticker, scan_time)
        if recent_low is None:
            continue  # fetch failed or no bars — skip rather than fall back

        # Gate 1: recent_low tested base_low within tolerance
        if recent_low > tag_upper:
            continue  # touch was too far back, recent action above tolerance

        # Gate 2: no falling-knife — recent_low not too far below base_low
        undercut_floor = base_low * (1.0 - _SUPPORT_TEST_MAX_UNDERCUT_PCT / 100.0)
        if recent_low < undercut_floor:
            continue  # too deep an undercut to be a clean test

        # Gate 3: currently holding above base_low (not still under it)
        hold_target = base_low * (1.0 + _SUPPORT_TEST_HOLD_FLOOR_PCT / 100.0)
        if current_price < hold_target:
            continue

        # Gate 4: minimum bounce magnitude from the RECENT low
        bounce_pct = (current_price - recent_low) / recent_low * 100.0
        if bounce_pct < _SUPPORT_TEST_BOUNCE_FLOOR_PCT:
            continue

        today_volume = int(day.get("v") or 0)
        adv_20 = adv_map.get(ticker, 0)
        volume_pct = (today_volume / adv_20 * 100.0) if adv_20 > 0 else None
        # pct_below_base_low now reports the RECENT low's depth (state-current),
        # not day_low (cumulative). User sees the touch the alert is actually about.
        pct_below_base_low = (recent_low - base_low) / base_low * 100.0
        # current state above MA (positive when bouncing) — for the new alert wording
        pct_current_above_base = (current_price - base_low) / base_low * 100.0

        new_tests.append({
            "ticker": ticker,
            "minutes_since_open": minutes_since_open,
            "parent_stage": cand["stage"],
            "parent_scan_date": cand["scan_date"],
            "base_high": float(cand["base_high"]) if cand["base_high"] else None,
            "base_low": base_low,
            "base_age": cand["base_age"],
            "day_low": float(recent_low),  # column kept for back-compat, now holds recent_low
            "recent_low_time": recent_low_time,
            "current_price": float(current_price),
            "pct_below_base_low": pct_below_base_low,
            "pct_current_above_base": pct_current_above_base,
            "bounce_pct_from_low": bounce_pct,
            "today_volume": today_volume or None,
            "adv_20": adv_20 or None,
            "volume_pct_of_adv": volume_pct,
            "in_sugar_baby_cohort": False,  # cohort retired 2026-11-09; column kept
            "cohort_count_180d": None,
        })

    if not new_tests:
        return 0

    async with pool.acquire() as conn:
        for t in new_tests:
            await conn.execute("""
                INSERT INTO mi_flag_support_tests (
                    ticker, test_date, test_time, minutes_since_open,
                    parent_stage, parent_scan_date, base_high, base_low, base_age,
                    day_low, current_price, pct_below_base_low, bounce_pct_from_low,
                    today_volume, adv_20, volume_pct_of_adv,
                    in_sugar_baby_cohort, cohort_count_180d
                ) VALUES (
                    $1, CURRENT_DATE, NOW(), $2,
                    $3, $4, $5, $6, $7,
                    $8, $9, $10, $11,
                    $12, $13, $14,
                    $15, $16
                )
                ON CONFLICT (ticker, test_date) DO NOTHING
            """,
                t["ticker"], t["minutes_since_open"],
                t["parent_stage"], t["parent_scan_date"],
                t["base_high"], t["base_low"], t["base_age"],
                t["day_low"], t["current_price"],
                t["pct_below_base_low"], t["bounce_pct_from_low"],
                t["today_volume"], t["adv_20"], t["volume_pct_of_adv"],
                t["in_sugar_baby_cohort"], t["cohort_count_180d"],
            )
            try:
                undercut_note = (
                    f"undercut={t['pct_below_base_low']:+.2f}%"
                    if t["pct_below_base_low"] < 0
                    else f"tag={t['pct_below_base_low']:+.2f}%"
                )
                await db.log_audit_event(
                    "intraday_support_test",
                    f"{t['ticker']} stage={t['parent_stage']} "
                    f"{undercut_note} bounce={t['bounce_pct_from_low']:+.2f}%"
                )
            except Exception as e:
                logger.debug(f"intraday_support_test audit failed (non-critical): {e}")

    # Per-tick Telegram OFF by default (#168 noise fix, 2026-06-07 — DEFAULT
    # FALSE so a DR restore / fresh env can't bring the noise back; code is SoT).
    # DB writes + audit still fire; the day's tests surface in the 16:00 ET
    # consolidated digest (run_intraday_signals_eod_digest). Toggle
    # SHADOW_DETECTOR_TELEGRAM_ENABLED=true to re-enable per-tick.
    if env_is_true("SHADOW_DETECTOR_TELEGRAM_ENABLED"):
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            clock = scan_time.strftime("%H:%M")
            lines = [
                f"🛡 *Intraday Support-Tests ({len(new_tests)} new)*",
                f"_5-min scan at {clock} ET — telemetry only, no entries submitted._",
                "",
            ]
            for t in new_tests:
                touch_clock = (
                    t["recent_low_time"].strftime("%H:%M")
                    if t.get("recent_low_time") else "?"
                )
                # Current-state wording: where price IS now relative to base_low,
                # plus when the recent test happened. Replaces cumulative-state
                # "day_low undercut X%" which was stale by hours (advisor 2026-05-26).
                lines.append(
                    f"• `{t['ticker']}` — tested ${t['base_low']:.2f} "
                    f"at {touch_clock} ({t['pct_below_base_low']:+.2f}% deep), "
                    f"now {t['pct_current_above_base']:+.2f}% above base "
                    f"(${t['current_price']:.2f}; "
                    f"base {t['base_age']}d {t['parent_stage']})"
                )
            lines.append("")
            lines.append("_Drill-down: `/supporttests` for today's full list + recent history_")
            await send_telegram_message("\n".join(lines))
        except Exception as e:
            logger.error(f"intraday_support_test Telegram failed (non-critical): {e}")

    logger.info(f"intraday_support_test_scan: {len(new_tests)} new tests detected")
    return len(new_tests)


# The undercut-and-rally scan's pool (the flags it can fire on), `{a}` = the table alias. ONE copy: the scan below and
# the liveness alarm's input probe (health_checks._DETECTOR_INPUT_PROBES, #543) both read it, so a change to the pool
# moves the alarm's expected count with it.
UNDERCUT_POOL_WHERE = ("{a}stage IN ('TIGHTENING', 'COILED', 'TRIGGERED') "
                       "AND {a}base_low IS NOT NULL AND {a}base_low > 0")


async def run_intraday_undercut_rally_scan(scan_time):
    """Intraday U&R (Undercut & Rally) detection on TIGHTENING/COILED/TRIGGERED tickers.

    Sibling of run_intraday_support_test_scan (same Morales/OWL no-volume lineage).
    For each flag candidate, fires when the day's low UNDERCUT base_low by more than
    the support-test band (2%) but not so deep it's a breakdown (≤ _UR_MAX_UNDERCUT_PCT),
    AND price has RECLAIMED back above base_low. The undercut low is the stop / selling
    guide. NO volume gate (per Morales). One row per ticker/day (UNIQUE ticker+ur_date).

    Gates (stateless within-snapshot — `is_undercut_rally` predicate):
      1. (base_low - day_low) / base_low ∈ (_UR_MIN_UNDERCUT_PCT, _UR_MAX_UNDERCUT_PCT]
      2. current_price ≥ base_low × (1 + _UR_RECLAIM_FLOOR_PCT/100)   — reclaimed

    Args:
        scan_time: datetime in ET timezone

    Returns:
        int: count of new U&Rs inserted this scan
    """
    from agents.market_intelligence import db
    from agents.market_intelligence.collector import et_today, get_snapshot_all

    if not (_dt_time(9, 35) <= scan_time.time() <= _dt_time(15, 55)):
        return 0

    minutes_since_open = (scan_time.hour - 9) * 60 + scan_time.minute - 30
    if minutes_since_open <= 0:
        return 0

    pool = await db.get_pool()
    async with pool.acquire() as conn:
        # Same universe + idempotency shape as the support-test scan (#145).
        candidates = await conn.fetch(f"""
            WITH latest AS (
                SELECT MAX(scan_date) AS d FROM mi_flag_candidates
                WHERE scan_date < CURRENT_DATE
                  {session_night_sql(1)}
            )
            SELECT DISTINCT ON (c.ticker)
                   c.ticker, c.scan_date, c.stage, c.base_high, c.base_low, c.base_age
            FROM mi_flag_candidates c
            LEFT JOIN mi_daily_closes dc
                   ON dc.ticker = c.ticker
                  AND dc.trade_date = c.scan_date
            WHERE c.scan_date = (SELECT d FROM latest)
              AND {UNDERCUT_POOL_WHERE.format(a="c.")}
              AND (c.base_high IS NULL OR dc.close IS NULL OR dc.close <= c.base_high)
            ORDER BY c.ticker, c.scan_date DESC
        """, recent_non_trading_days(et_today()))
        if not candidates:
            return 0

        watchlist = {r["ticker"]: dict(r) for r in candidates}

        adv_rows = await conn.fetch("""
            SELECT ticker,
                   PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY volume) AS adv_20
            FROM (
                SELECT ticker, volume,
                       ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY trade_date DESC) AS rn
                FROM mi_daily_closes
                WHERE ticker = ANY($1::text[])
                  AND trade_date >= CURRENT_DATE - INTERVAL '40 days'
                  AND volume > 0
            ) sub
            WHERE rn <= 20
            GROUP BY ticker
        """, list(watchlist.keys()))
        adv_map = {r["ticker"]: int(r["adv_20"] or 0) for r in adv_rows}

        already = await conn.fetch("""
            SELECT ticker FROM mi_flag_undercut_rally WHERE ur_date = CURRENT_DATE
        """)
        already_set = {r["ticker"] for r in already}

    snapshots = await get_snapshot_all()
    if not snapshots:
        logger.warning("intraday_undercut_rally_scan: empty snapshot fetch; skipping")
        return 0

    new_urs: list[dict] = []
    for ticker, cand in watchlist.items():
        if ticker in already_set:
            continue
        snap = snapshots.get(ticker)
        if not snap:
            continue

        day = snap.get("day") or {}
        day_low = day.get("l")
        current_price = (
            day.get("c")
            or snap.get("min", {}).get("c")
            or snap.get("lastTrade", {}).get("p")
            or 0
        )
        if not day_low or day_low <= 0 or current_price <= 0:
            continue

        base_low = float(cand["base_low"])

        # The day's low is the undercut probe (per advisor 2026-05-31 same-day trigger).
        # Predicate enforces the depth band + reclaim; one row per ticker/day handles
        # the cumulative-state staleness (we record the U&R once, when first detected).
        if not is_undercut_rally(base_low, float(day_low), float(current_price)):
            continue

        undercut_pct = (base_low - day_low) / base_low * 100.0
        reclaim_pct = (current_price - base_low) / base_low * 100.0
        today_volume = int(day.get("v") or 0)
        adv_20 = adv_map.get(ticker, 0)
        volume_pct = (today_volume / adv_20 * 100.0) if adv_20 > 0 else None

        new_urs.append({
            "ticker": ticker,
            "minutes_since_open": minutes_since_open,
            "parent_stage": cand["stage"],
            "parent_scan_date": cand["scan_date"],
            "base_high": float(cand["base_high"]) if cand["base_high"] else None,
            "base_low": base_low,
            "base_age": cand["base_age"],
            "undercut_low": float(day_low),
            "undercut_pct": undercut_pct,
            "current_price": float(current_price),
            "reclaim_pct_above_base": reclaim_pct,
            "today_volume": today_volume or None,
            "adv_20": adv_20 or None,
            "volume_pct_of_adv": volume_pct,
            "in_sugar_baby_cohort": False,  # cohort retired 2026-11-09; column kept
            "cohort_count_180d": None,
        })

    if not new_urs:
        return 0

    async with pool.acquire() as conn:
        for u in new_urs:
            await conn.execute("""
                INSERT INTO mi_flag_undercut_rally (
                    ticker, ur_date, ur_time, minutes_since_open,
                    parent_stage, parent_scan_date, base_high, base_low, base_age,
                    undercut_low, undercut_pct, current_price, reclaim_pct_above_base,
                    today_volume, adv_20, volume_pct_of_adv,
                    in_sugar_baby_cohort, cohort_count_180d
                ) VALUES (
                    $1, CURRENT_DATE, NOW(), $2,
                    $3, $4, $5, $6, $7,
                    $8, $9, $10, $11,
                    $12, $13, $14,
                    $15, $16
                )
                ON CONFLICT (ticker, ur_date) DO NOTHING
            """,
                u["ticker"], u["minutes_since_open"],
                u["parent_stage"], u["parent_scan_date"],
                u["base_high"], u["base_low"], u["base_age"],
                u["undercut_low"], u["undercut_pct"],
                u["current_price"], u["reclaim_pct_above_base"],
                u["today_volume"], u["adv_20"], u["volume_pct_of_adv"],
                u["in_sugar_baby_cohort"], u["cohort_count_180d"],
            )
            try:
                await db.log_audit_event(
                    "intraday_undercut_rally",
                    f"{u['ticker']} stage={u['parent_stage']} "
                    f"undercut=-{u['undercut_pct']:.2f}% reclaim=+{u['reclaim_pct_above_base']:.2f}% "
                    f"stop=${u['undercut_low']:.2f}"
                )
            except Exception as e:
                logger.debug(f"intraday_undercut_rally audit failed (non-critical): {e}")

    # Intraday FYI is OFF by default (operator 2026-05-31): during the shadow phase
    # U&R surfaces in the QUIET evening-brief roundup (get_undercut_rallies), not as
    # intraday pings. DB writes + audit always fire regardless. Flip
    # UNDERCUT_RALLY_INTRADAY_FYI=true to also ping live (e.g. once U&R graduates to a
    # tradeable, real-time setup where the moment-of-reclaim matters for entry).
    if env_is_true("UNDERCUT_RALLY_INTRADAY_FYI"):
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            clock = scan_time.strftime("%H:%M")
            lines = [
                f"🪤 *Intraday U&R — Undercut & Rally ({len(new_urs)} new)*",
                f"_5-min scan at {clock} ET — telemetry only, no entries submitted._",
                "",
            ]
            for u in new_urs:
                lines.append(
                    f"• `{u['ticker']}` — undercut ${u['base_low']:.2f} "
                    f"to ${u['undercut_low']:.2f} (-{u['undercut_pct']:.2f}%), "
                    f"reclaimed +{u['reclaim_pct_above_base']:.2f}% above base "
                    f"(${u['current_price']:.2f}; stop ${u['undercut_low']:.2f}; "
                    f"base {u['base_age']}d {u['parent_stage']})"
                )
            lines.append("")
            lines.append("_Drill-down: `/undercutrally` for today's full list + recent history_")
            await send_telegram_message("\n".join(lines))
        except Exception as e:
            logger.error(f"intraday_undercut_rally Telegram failed (non-critical): {e}")

    logger.info(f"intraday_undercut_rally_scan: {len(new_urs)} new U&Rs detected")
    return len(new_urs)


# ────────────────────────────────────────────────────────────────────────
# Intraday MA-pullback detector (#96, entry-technique #3)
# ────────────────────────────────────────────────────────────────────────
#
# Classic VCP/Minervini pullback: price retraces inside the range to
# SMA10 or SMA20, tags the MA, bounces back above. KEY differentiator
# from #94/#95: LIGHT-VOLUME gate (today_pace ≤ ADV) — pullbacks should
# NOT happen on heavy volume. Heavy volume on a pullback = distribution,
# not the desired institutional-pause signal.
#
# Stateless within-snapshot using day.l + day.c, same shape as #95.

_MA_PULLBACK_TAG_TOL_PCT       = 1.0   # day_low within ±1% of MA counts as a tag
_MA_PULLBACK_MAX_UNDERCUT_PCT  = 2.0   # day_low no more than 2% BELOW MA
_MA_PULLBACK_BOUNCE_FLOOR_PCT  = 0.5   # day_close at least 0.5% above day_low
_MA_PULLBACK_HOLD_FLOOR_PCT    = 0.5   # day_close at least 0.5% above MA
_MA_PULLBACK_VOL_CEIL_PCT      = 100.0 # full-day projected pace must be ≤ 100% ADV


async def run_intraday_ma_pullback_scan(scan_time):
    """Intraday MA-pullback detection on TIGHTENING/COILED/TRIGGERED tickers.

    Reads the most-recent flag-classification (MAX(scan_date) before today,
    market holidays excluded by `session_night_sql`), filters to stage IN (TIGHTENING, COILED,
    TRIGGERED) with non-null sma_10/sma_20. For each candidate ticker,
    evaluates whether the day's intraday low tested SMA10 or SMA20
    (preferring SMA10 if both fire), AND price has bounced back above
    it, AND the day's volume is LIGHT (pace ≤ ADV).

    Args:
        scan_time: datetime in ET timezone

    Returns:
        int: count of new MA pullbacks inserted this scan
    """
    from agents.market_intelligence import db
    from agents.market_intelligence.collector import et_today, get_snapshot_all

    if not (_dt_time(9, 35) <= scan_time.time() <= _dt_time(15, 55)):
        return 0

    minutes_since_open = (scan_time.hour - 9) * 60 + scan_time.minute - 30
    if minutes_since_open <= 0:
        return 0

    pool = await db.get_pool()
    async with pool.acquire() as conn:
        # Universe: at least one of sma_10 / sma_20 populated.
        # Idempotency guard (#145, 2026-05-28) — see flag-break loader for context.
        candidates = await conn.fetch(f"""
            WITH latest AS (
                SELECT MAX(scan_date) AS d FROM mi_flag_candidates
                WHERE scan_date < CURRENT_DATE
                  {session_night_sql(1)}
            )
            SELECT DISTINCT ON (c.ticker)
                   c.ticker, c.scan_date, c.stage,
                   c.base_high, c.base_low, c.base_age
            FROM mi_flag_candidates c
            LEFT JOIN mi_daily_closes dc
                   ON dc.ticker = c.ticker
                  AND dc.trade_date = c.scan_date
            WHERE c.scan_date = (SELECT d FROM latest)
              AND c.stage IN ('TIGHTENING', 'COILED', 'TRIGGERED')
              AND c.base_low IS NOT NULL AND c.base_low > 0
              AND c.base_high IS NOT NULL AND c.base_high > 0
              AND (dc.close IS NULL OR dc.close <= c.base_high)
            ORDER BY c.ticker, c.scan_date DESC
        """, recent_non_trading_days(et_today()))
        if not candidates:
            return 0

        watchlist = {r["ticker"]: dict(r) for r in candidates}

        adv_rows = await conn.fetch("""
            SELECT ticker,
                   PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY volume) AS adv_20
            FROM (
                SELECT ticker, volume,
                       ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY trade_date DESC) AS rn
                FROM mi_daily_closes
                WHERE ticker = ANY($1::text[])
                  AND trade_date >= CURRENT_DATE - INTERVAL '40 days'
                  AND volume > 0
            ) sub
            WHERE rn <= 20
            GROUP BY ticker
        """, list(watchlist.keys()))
        adv_map = {r["ticker"]: int(r["adv_20"] or 0) for r in adv_rows}

        # Fetch last 19 prior-day closes per ticker for fresh SMA computation
        # at scan time. Stored sma_10/sma_20 on mi_flag_candidates comes from
        # the 5:25 PM ET flag scan on the prior business day — that's a SMA
        # that doesn't include today's intraday price action. Chart platforms
        # (TradingView etc.) compute SMA10 over the rolling last-10-bar
        # window INCLUDING today's running close. The divergence makes our
        # reported "pct_below_ma" mismatch the chart visibly. Caught
        # 2026-05-26 (GLW: stored SMA10=$193.32 vs chart-style ~$192.39).
        # Drop the oldest of 10, append current_price.
        closes_rows = await conn.fetch("""
            SELECT ticker, array_agg(close ORDER BY trade_date DESC) AS closes
            FROM (
                SELECT ticker, trade_date, close,
                       ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY trade_date DESC) AS rn
                FROM mi_daily_closes
                WHERE ticker = ANY($1::text[])
                  AND trade_date >= CURRENT_DATE - INTERVAL '40 days'
            ) sub
            WHERE rn <= 19
            GROUP BY ticker
        """, list(watchlist.keys()))
        prior_closes_map = {r["ticker"]: list(r["closes"]) for r in closes_rows}

        already_pulled = await conn.fetch("""
            SELECT ticker FROM mi_flag_ma_pullbacks WHERE pullback_date = CURRENT_DATE
        """)
        already_set = {r["ticker"] for r in already_pulled}

    snapshots = await get_snapshot_all()
    if not snapshots:
        logger.warning("intraday_ma_pullback_scan: empty snapshot fetch; skipping")
        return 0

    new_pullbacks: list[dict] = []
    for ticker, cand in watchlist.items():
        if ticker in already_set:
            continue
        snap = snapshots.get(ticker)
        if not snap:
            continue

        day = snap.get("day") or {}
        day_low = day.get("l")
        current_price = (
            day.get("c")
            or snap.get("min", {}).get("c")
            or snap.get("lastTrade", {}).get("p")
            or 0
        )
        if not day_low or day_low <= 0 or current_price <= 0:
            continue

        adv_20 = adv_map.get(ticker, 0)
        if adv_20 <= 0:
            continue
        today_volume = int(day.get("v") or 0)
        if today_volume <= 0:
            continue

        # Light-volume gate — defining characteristic of pullback pattern
        projected_full_day = int(today_volume * (390.0 / minutes_since_open))
        if projected_full_day > adv_20 * (_MA_PULLBACK_VOL_CEIL_PCT / 100.0):
            continue

        base_low = float(cand["base_low"])
        base_high = float(cand["base_high"])

        # Fresh SMA10 / SMA20 at scan time — drop oldest prior close, append
        # today's current_price as the running close (matches chart-style
        # rolling SMA). Falls back to None if insufficient history; the
        # ma_value loop skips None entries.
        prior_closes = prior_closes_map.get(ticker, [])
        fresh_sma10 = (
            (sum(prior_closes[:9]) + current_price) / 10.0
            if len(prior_closes) >= 9 else None
        )
        fresh_sma20 = (
            (sum(prior_closes[:19]) + current_price) / 20.0
            if len(prior_closes) >= 19 else None
        )

        # Cheap snapshot-based pre-screen: if neither MA could conceivably
        # be tagged today (day_low > both MAs' upper tolerances), skip the
        # recency fetch entirely. The MA range gate already filters to
        # ma INSIDE base range, so MAs span ~base_low to ~base_high; if
        # day_low is above max(MA) × (1+tol), no MA can be tagged today.
        if all(
            (ma is None or ma <= 0
             or day_low > ma * (1.0 + _MA_PULLBACK_TAG_TOL_PCT / 100.0))
            for ma in (fresh_sma10, fresh_sma20)
        ):
            continue

        # Recency check — replace day_low with min(low) over last K minutes
        # (advisor 2026-05-26 + #124 backward-check data). day_low is
        # cumulative-state; recent_low fires only while the pullback is
        # LIVE. Fetch once per ticker, reuse across MA loop iterations.
        recent_low, recent_low_time = await _recent_low_in_window(ticker, scan_time)
        if recent_low is None:
            continue  # fetch failed or no bars

        # Try SMA10 first, then SMA20. First MA that passes all gates wins.
        chosen_ma = None
        chosen_label = None
        for ma_label, ma_value in (("SMA10", fresh_sma10),
                                    ("SMA20", fresh_sma20)):
            if ma_value is None or ma_value <= 0:
                continue
            ma_value = float(ma_value)

            # MA must be INSIDE the range — otherwise it's not a within-range pullback
            if not (base_low < ma_value < base_high):
                continue

            tag_upper = ma_value * (1.0 + _MA_PULLBACK_TAG_TOL_PCT / 100.0)
            if recent_low > tag_upper:
                continue  # touch was too far back, recent action above tolerance
            undercut_floor = ma_value * (1.0 - _MA_PULLBACK_MAX_UNDERCUT_PCT / 100.0)
            if recent_low < undercut_floor:
                continue  # too-deep undercut
            hold_target = ma_value * (1.0 + _MA_PULLBACK_HOLD_FLOOR_PCT / 100.0)
            if current_price < hold_target:
                continue  # not currently holding above
            bounce_pct = (current_price - recent_low) / recent_low * 100.0
            if bounce_pct < _MA_PULLBACK_BOUNCE_FLOOR_PCT:
                continue

            chosen_ma = ma_value
            chosen_label = ma_label
            break

        if chosen_ma is None:
            continue

        # State-current metrics for the alert: recent_low's depth + where
        # price IS now relative to the MA.
        pct_below_ma = (recent_low - chosen_ma) / chosen_ma * 100.0
        pct_current_above_ma = (current_price - chosen_ma) / chosen_ma * 100.0
        bounce_pct = (current_price - recent_low) / recent_low * 100.0
        volume_pct = today_volume / adv_20 * 100.0

        new_pullbacks.append({
            "ticker": ticker,
            "minutes_since_open": minutes_since_open,
            "parent_stage": cand["stage"],
            "parent_scan_date": cand["scan_date"],
            "base_high": base_high,
            "base_low": base_low,
            "base_age": cand["base_age"],
            "ma_label": chosen_label,
            "ma_value": chosen_ma,
            "day_low": float(recent_low),  # column kept for back-compat, now holds recent_low
            "recent_low_time": recent_low_time,
            "current_price": float(current_price),
            "pct_below_ma": pct_below_ma,
            "pct_current_above_ma": pct_current_above_ma,
            "bounce_pct_from_low": bounce_pct,
            "today_volume": today_volume,
            "adv_20": adv_20,
            "volume_pct_of_adv": volume_pct,
            "projected_full_day_volume": projected_full_day,
            "in_sugar_baby_cohort": False,  # cohort retired 2026-11-09; column kept
            "cohort_count_180d": None,
        })

    if not new_pullbacks:
        return 0

    async with pool.acquire() as conn:
        for p in new_pullbacks:
            await conn.execute("""
                INSERT INTO mi_flag_ma_pullbacks (
                    ticker, pullback_date, pullback_time, minutes_since_open,
                    parent_stage, parent_scan_date,
                    base_high, base_low, base_age,
                    ma_label, ma_value,
                    day_low, current_price, pct_below_ma, bounce_pct_from_low,
                    today_volume, adv_20, volume_pct_of_adv, projected_full_day_volume,
                    in_sugar_baby_cohort, cohort_count_180d
                ) VALUES (
                    $1, CURRENT_DATE, NOW(), $2,
                    $3, $4,
                    $5, $6, $7,
                    $8, $9,
                    $10, $11, $12, $13,
                    $14, $15, $16, $17,
                    $18, $19
                )
                ON CONFLICT (ticker, pullback_date) DO NOTHING
            """,
                p["ticker"], p["minutes_since_open"],
                p["parent_stage"], p["parent_scan_date"],
                p["base_high"], p["base_low"], p["base_age"],
                p["ma_label"], p["ma_value"],
                p["day_low"], p["current_price"],
                p["pct_below_ma"], p["bounce_pct_from_low"],
                p["today_volume"], p["adv_20"], p["volume_pct_of_adv"],
                p["projected_full_day_volume"],
                p["in_sugar_baby_cohort"], p["cohort_count_180d"],
            )
            try:
                undercut_note = (
                    f"undercut={p['pct_below_ma']:+.2f}%"
                    if p["pct_below_ma"] < 0
                    else f"tag={p['pct_below_ma']:+.2f}%"
                )
                await db.log_audit_event(
                    "intraday_ma_pullback",
                    f"{p['ticker']} stage={p['parent_stage']} "
                    f"ma={p['ma_label']} {undercut_note} "
                    f"bounce={p['bounce_pct_from_low']:+.2f}% "
                    f"vol_pct_adv={p['volume_pct_of_adv']:.0f}%"
                )
            except Exception as e:
                logger.debug(f"intraday_ma_pullback audit failed (non-critical): {e}")

    # Per-tick Telegram OFF by default (#168, see support_test equivalent above).
    # Day's pullbacks surface in the 16:00 ET consolidated digest.
    if env_is_true("SHADOW_DETECTOR_TELEGRAM_ENABLED"):
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            clock = scan_time.strftime("%H:%M")
            lines = [
                f"📉 *Intraday MA-Pullbacks ({len(new_pullbacks)} new)*",
                f"_5-min scan at {clock} ET — telemetry only, no entries submitted._",
                "",
            ]
            for p in new_pullbacks:
                touch_clock = (
                    p["recent_low_time"].strftime("%H:%M")
                    if p.get("recent_low_time") else "?"
                )
                # Current-state wording: where price IS now vs MA, plus when
                # the recent test happened. Replaces cumulative-state "day_low
                # undercut X%" which could be hours old (advisor 2026-05-26).
                lines.append(
                    f"• `{p['ticker']}` — {p['ma_label']} ${p['ma_value']:.2f} "
                    f"tested at {touch_clock} ({p['pct_below_ma']:+.2f}% deep), "
                    f"now {p['pct_current_above_ma']:+.2f}% above MA "
                    f"(${p['current_price']:.2f}; vol {p['volume_pct_of_adv']:.0f}% ADV)"
                )
            lines.append("")
            lines.append("_Drill-down: `/mapullbacks` for today's full list + recent history_")
            await send_telegram_message("\n".join(lines))
        except Exception as e:
            logger.error(f"intraday_ma_pullback Telegram failed (non-critical): {e}")

    logger.info(f"intraday_ma_pullback_scan: {len(new_pullbacks)} new pullbacks detected")
    return len(new_pullbacks)


# ── Low-volume rest (#97, tight-range entry-technique #4) ─────────────────────
# A quiet, tight coil INSIDE the base on LIGHT volume — no test/bounce; the
# defining feature is the calm (Qullamaggie/Morales "rest"). Distinct from the
# support-test (tests base_low + bounces) and MA-pullback (tests an MA): here
# price just sits still on dried-up volume, the classic pre-expansion pause.
# memory/user_tight_range_entry_techniques.md. Telemetry-only shadow phase.
_LOW_VOL_REST_VOL_CEIL_PCT   = 60.0  # projected full-day volume ≤ 60% ADV (dried-up = the signal)
_LOW_VOL_REST_RANGE_CEIL_PCT = 3.0   # intraday (high-low)/prev_close ≤ 3% (tight/quiet)
_LOW_VOL_REST_HOLD_FLOOR_PCT = 0.5   # current ≥ 0.5% above base_low (holding, not breaking down)
_LOW_VOL_REST_MIN_MINUTES    = 60    # ≥60 min elapsed — a rest must establish over time


def evaluate_low_vol_rest(
    *, base_low: float, base_high: float, day_high: float, day_low: float,
    current_price: float, prev_close: float, projected_full_day: int, adv_20: int,
) -> dict | None:
    """Pure decision for the low-volume-rest pattern. Returns metrics dict if the
    ticker is RESTING (quiet+tight+light, holding inside the base), else None.

    Gates: (1) light volume — projected_full_day ≤ ceil% ADV; (2) tight range —
    intraday spread ≤ ceil% of prev_close; (3) holding inside the base, above
    base_low with margin and not above base_high (a break-out is the flag-break
    detector's job, not a rest)."""
    if min(base_low, base_high, day_high, day_low, current_price, prev_close) <= 0:
        return None
    if adv_20 <= 0 or projected_full_day <= 0:
        return None
    # (1) light volume
    vol_pct_of_adv = projected_full_day / adv_20 * 100.0
    if vol_pct_of_adv > _LOW_VOL_REST_VOL_CEIL_PCT:
        return None
    # (2) tight intraday range
    range_pct = (day_high - day_low) / prev_close * 100.0
    if range_pct > _LOW_VOL_REST_RANGE_CEIL_PCT:
        return None
    # (3) holding INSIDE the base (resting, not broken out/down)
    if current_price > base_high:
        return None  # broken out — flag-break's job
    if current_price < base_low * (1.0 + _LOW_VOL_REST_HOLD_FLOOR_PCT / 100.0):
        return None  # below/at base_low — breaking down, not resting
    pos_in_base = ((current_price - base_low) / (base_high - base_low) * 100.0
                   if base_high > base_low else 0.0)
    return {
        "range_pct": range_pct,
        "vol_pct_of_adv": vol_pct_of_adv,
        "pos_in_base_pct": pos_in_base,
    }


async def run_intraday_low_vol_rest_scan(scan_time):
    """Intraday low-volume-rest detection on TIGHTENING/COILED/TRIGGERED tickers.

    Mirrors the support-test / MA-pullback shadow detectors (#95/#96): same flag
    universe + ADV map + per-day idempotency, telemetry-only. The signal is the
    calm — see evaluate_low_vol_rest. Returns count of new rests inserted.
    """
    from agents.market_intelligence import db
    from agents.market_intelligence.collector import et_today, get_snapshot_all

    if not (_dt_time(9, 35) <= scan_time.time() <= _dt_time(15, 55)):
        return 0
    minutes_since_open = (scan_time.hour - 9) * 60 + scan_time.minute - 30
    if minutes_since_open < _LOW_VOL_REST_MIN_MINUTES:
        return 0

    pool = await db.get_pool()
    async with pool.acquire() as conn:
        candidates = await conn.fetch(f"""
            WITH latest AS (
                SELECT MAX(scan_date) AS d FROM mi_flag_candidates
                WHERE scan_date < CURRENT_DATE
                  {session_night_sql(1)}
            )
            SELECT DISTINCT ON (c.ticker)
                   c.ticker, c.scan_date, c.stage, c.base_high, c.base_low, c.base_age
            FROM mi_flag_candidates c
            WHERE c.scan_date = (SELECT d FROM latest)
              AND c.stage IN ('TIGHTENING', 'COILED', 'TRIGGERED')
              AND c.base_low IS NOT NULL AND c.base_low > 0
              AND c.base_high IS NOT NULL AND c.base_high > 0
            ORDER BY c.ticker, c.scan_date DESC
        """, recent_non_trading_days(et_today()))
        if not candidates:
            return 0
        watchlist = {r["ticker"]: dict(r) for r in candidates}

        adv_rows = await conn.fetch("""
            SELECT ticker, PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY volume) AS adv_20
            FROM (
                SELECT ticker, volume,
                       ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY trade_date DESC) AS rn
                FROM mi_daily_closes
                WHERE ticker = ANY($1::text[])
                  AND trade_date >= CURRENT_DATE - INTERVAL '40 days' AND volume > 0
            ) sub WHERE rn <= 20 GROUP BY ticker
        """, list(watchlist.keys()))
        adv_map = {r["ticker"]: int(r["adv_20"] or 0) for r in adv_rows}

        already = await conn.fetch(
            "SELECT ticker FROM mi_flag_low_vol_rests WHERE rest_date = CURRENT_DATE")
        already_set = {r["ticker"] for r in already}

    snapshots = await get_snapshot_all()
    if not snapshots:
        logger.warning("intraday_low_vol_rest_scan: empty snapshot fetch; skipping")
        return 0

    new_rests: list[dict] = []
    for ticker, cand in watchlist.items():
        if ticker in already_set:
            continue
        snap = snapshots.get(ticker)
        if not snap:
            continue
        day = snap.get("day") or {}
        day_low, day_high = day.get("l"), day.get("h")
        current_price = (day.get("c") or snap.get("min", {}).get("c")
                         or snap.get("lastTrade", {}).get("p") or 0)
        prev_close = (snap.get("prevDay") or {}).get("c")
        adv_20 = adv_map.get(ticker, 0)
        today_volume = int(day.get("v") or 0)
        if not (day_low and day_high and prev_close) or today_volume <= 0 or adv_20 <= 0:
            continue
        projected_full_day = int(today_volume * (390.0 / minutes_since_open))
        m = evaluate_low_vol_rest(
            base_low=float(cand["base_low"]), base_high=float(cand["base_high"]),
            day_high=float(day_high), day_low=float(day_low),
            current_price=float(current_price), prev_close=float(prev_close),
            projected_full_day=projected_full_day, adv_20=adv_20,
        )
        if m is None:
            continue
        new_rests.append({
            "ticker": ticker, "minutes_since_open": minutes_since_open,
            "parent_stage": cand["stage"], "parent_scan_date": cand["scan_date"],
            "base_high": float(cand["base_high"]), "base_low": float(cand["base_low"]),
            "base_age": cand["base_age"], "current_price": float(current_price),
            "range_pct": m["range_pct"], "pos_in_base_pct": m["pos_in_base_pct"],
            "today_volume": today_volume, "adv_20": adv_20,
            "volume_pct_of_adv": m["vol_pct_of_adv"],
            "projected_full_day_volume": projected_full_day,
            "in_sugar_baby_cohort": False,  # cohort retired 2026-11-09; column kept
            "cohort_count_180d": None,
        })

    if not new_rests:
        return 0

    async with pool.acquire() as conn:
        for r in new_rests:
            await conn.execute("""
                INSERT INTO mi_flag_low_vol_rests (
                    ticker, rest_date, rest_time, minutes_since_open,
                    parent_stage, parent_scan_date, base_high, base_low, base_age,
                    current_price, range_pct, pos_in_base_pct,
                    today_volume, adv_20, volume_pct_of_adv, projected_full_day_volume,
                    in_sugar_baby_cohort, cohort_count_180d
                ) VALUES (
                    $1, CURRENT_DATE, NOW(), $2, $3, $4, $5, $6, $7,
                    $8, $9, $10, $11, $12, $13, $14, $15, $16
                ) ON CONFLICT (ticker, rest_date) DO NOTHING
            """,
                r["ticker"], r["minutes_since_open"], r["parent_stage"],
                r["parent_scan_date"], r["base_high"], r["base_low"], r["base_age"],
                r["current_price"], r["range_pct"], r["pos_in_base_pct"],
                r["today_volume"], r["adv_20"], r["volume_pct_of_adv"],
                r["projected_full_day_volume"], r["in_sugar_baby_cohort"],
                r["cohort_count_180d"],
            )
            try:
                await db.log_audit_event(
                    "intraday_low_vol_rest",
                    f"{r['ticker']} stage={r['parent_stage']} "
                    f"range={r['range_pct']:.2f}% vol_pct_adv={r['volume_pct_of_adv']:.0f}% "
                    f"pos_in_base={r['pos_in_base_pct']:.0f}%")
            except Exception as e:
                logger.debug(f"intraday_low_vol_rest audit failed (non-critical): {e}")

    # Per-tick Telegram OFF by default (#168). Day's rests surface in the 16:00 ET digest.
    if env_is_true("SHADOW_DETECTOR_TELEGRAM_ENABLED"):
        try:
            from agents.market_intelligence.briefing import send_telegram_message
            clock = scan_time.strftime("%H:%M")
            lines = [f"😴 *Intraday Low-Vol Rests ({len(new_rests)} new)*",
                     f"_5-min scan at {clock} ET — telemetry only, no entries submitted._", ""]
            for r in new_rests:
                lines.append(
                    f"• `{r['ticker']}` — resting {r['pos_in_base_pct']:.0f}% up in base "
                    f"(${r['current_price']:.2f}; range {r['range_pct']:.1f}%, "
                    f"vol {r['volume_pct_of_adv']:.0f}% ADV)")
            lines += ["", "_Drill-down: `/lowvolrests` for today's list + recent history_"]
            await send_telegram_message("\n".join(lines))
        except Exception as e:
            logger.error(f"intraday_low_vol_rest Telegram failed (non-critical): {e}")

    logger.info(f"intraday_low_vol_rest_scan: {len(new_rests)} new rests detected")
    return len(new_rests)


# ────────────────────────────────────────────────────────────────────────
# Entry-technique annotation (#93, 2026-05-23 ship)
# ────────────────────────────────────────────────────────────────────────
#
# For each TIGHTENING/COILED watchlist ticker, compute which of the 5
# tight-range entry techniques are currently eligible based on real-time
# price + the EOD candidate row. Pure compute — no DB calls. Caller
# provides snapshot + candidate; helper returns annotation list.
#
# See memory/user_tight_range_entry_techniques.md for the 5-row taxonomy.
# Only 4 of 5 implemented in this first ship:
#   1. Breakout-near    🎯  price within 3% of base_high
#   2. Support-test     🛡  price within 3% of base_low
#   3. MA-pullback      📉  price within 2% of sma_10 OR sma_20
#   4. Low-vol-rest     💤  today's vol <50% ADV AND price mid-range
#   5. U&R-recent       (deferred — needs swing-low logic not in current schema)

# Annotation thresholds (proximity gates; small enough that "near" means
# "actionable today" but loose enough that operator has 1-2 days to chart-review)
_BREAKOUT_NEAR_PCT     = 3.0   # price within 3% below base_high
_SUPPORT_TEST_NEAR_PCT = 3.0   # price within 3% above base_low
_MA_PULLBACK_NEAR_PCT  = 2.0   # price within 2% of MA
_LOWVOL_REST_VOL_PCT   = 50.0  # today's vol < 50% of ADV
_LOWVOL_REST_MID_BAND  = 0.25  # price within middle 50% of [base_low, base_high]


def compute_entry_technique_annotations(snap, candidate, adv_20=None):
    """Pure compute. Returns list of (technique, emoji, detail) tuples
    indicating which entry techniques are currently eligible for this ticker.

    Args:
        snap: Polygon snapshot dict (from get_snapshot_all)
        candidate: mi_flag_candidates row (must have base_high, base_low,
                   sma_10, sma_20; sma values may be None)
        adv_20: optional pre-fetched ADV; if None, low-vol-rest is skipped

    Returns:
        list[tuple[technique_name, emoji, detail_str]]
    """
    if not snap or not candidate:
        return []

    current_price = (
        snap.get("day", {}).get("c")
        or snap.get("min", {}).get("c")
        or snap.get("lastTrade", {}).get("p")
    )
    if not current_price or current_price <= 0:
        return []

    base_high = candidate.get("base_high")
    base_low = candidate.get("base_low")
    if not base_high or not base_low or base_high <= base_low:
        return []

    annotations: list[tuple[str, str, str]] = []

    # Entry #1 — Breakout-near (price near top of range, eligible for break alert)
    dist_to_high = (base_high - current_price) / current_price * 100.0
    if 0 < dist_to_high <= _BREAKOUT_NEAR_PCT:
        annotations.append((
            "breakout_near", "🎯",
            f"{dist_to_high:.1f}% below ${base_high:.2f}"
        ))

    # Entry #2 — Support-test (price near bottom; tightest stop)
    dist_above_low = (current_price - base_low) / current_price * 100.0
    if 0 < dist_above_low <= _SUPPORT_TEST_NEAR_PCT:
        annotations.append((
            "support_test", "🛡",
            f"{dist_above_low:.1f}% above ${base_low:.2f}"
        ))

    # Entry #3 — MA-pullback (price near MA10 or MA20 inside range)
    for ma_label, ma_value in (("MA10", candidate.get("sma_10")),
                                ("MA20", candidate.get("sma_20"))):
        if ma_value and ma_value > 0:
            # Only eligible if price is INSIDE the base (MA within range)
            if base_low < ma_value < base_high:
                dist_pct = abs(current_price - ma_value) / current_price * 100.0
                if dist_pct <= _MA_PULLBACK_NEAR_PCT:
                    side = "at" if abs(current_price - ma_value) < 0.01 else (
                        "above" if current_price > ma_value else "below"
                    )
                    annotations.append((
                        f"ma_pullback_{ma_label.lower()}", "📉",
                        f"{dist_pct:.1f}% {side} {ma_label} ${ma_value:.2f}"
                    ))
                    break  # one MA-pullback callout per ticker

    # Entry #4 — Low-volume rest (mid-range drift, contracting volume)
    if adv_20 and adv_20 > 0:
        today_volume = snap.get("day", {}).get("v") or 0
        vol_pct = today_volume / adv_20 * 100.0
        range_size = base_high - base_low
        if range_size > 0:
            position_in_range = (current_price - base_low) / range_size
            mid_band_low = 0.5 - _LOWVOL_REST_MID_BAND  # 0.25
            mid_band_high = 0.5 + _LOWVOL_REST_MID_BAND  # 0.75
            if (vol_pct < _LOWVOL_REST_VOL_PCT and
                mid_band_low <= position_in_range <= mid_band_high):
                annotations.append((
                    "lowvol_rest", "💤",
                    f"vol {vol_pct:.0f}% ADV, mid-range"
                ))

    # Entry #5 — U&R deferred (needs swing-low logic + recent undercut
    # tracking that isn't in current schema — see memory file + task #98)

    return annotations


async def get_flag_watchlist(scan_date=None):
    """Return current TIGHTENING/COILED watchlist with entry-technique
    annotations per ticker.

    Reads MAX(scan_date) WHERE < CURRENT_DATE from mi_flag_candidates, market
    holidays excluded (`session_night_sql`; trading-session-aware per ADR 0004). Calls
    get_snapshot_all() for live prices. Computes annotations via
    compute_entry_technique_annotations.

    Args:
        scan_date: optional override; defaults to latest pre-today
                   session scan_date in mi_flag_candidates

    Returns:
        list[dict] — one per watchlist ticker, with annotations list
    """
    from agents.market_intelligence import db
    from agents.market_intelligence.collector import et_today, get_snapshot_all

    pool = await db.get_pool()
    async with pool.acquire() as conn:
        if scan_date is None:
            scan_date = await conn.fetchval(f"""
                SELECT MAX(scan_date) FROM mi_flag_candidates
                WHERE scan_date < CURRENT_DATE
                  {session_night_sql(1)}
            """, recent_non_trading_days(et_today()))
        if not scan_date:
            return []

        candidates = await conn.fetch("""
            SELECT ticker, stage, base_age, base_high, base_low,
                   sma_10, sma_20, runup_pct, range_contraction_ratio,
                   vol_contraction_ratio, triggered_from, held_from_stage
            FROM mi_flag_candidates
            WHERE scan_date = $1
              AND stage IN ('TIGHTENING', 'COILED', 'TRIGGERED')
              AND base_high IS NOT NULL
            ORDER BY
                CASE stage WHEN 'TRIGGERED' THEN 1 WHEN 'COILED' THEN 2
                           WHEN 'TIGHTENING' THEN 3 END,
                base_age DESC
        """, scan_date)

        if not candidates:
            return []

        ticker_list = [c["ticker"] for c in candidates]
        # PERCENTILE_CONT(0.5) — see ADV-20 SSoT note in run_intraday_flag_break_scan.
        adv_rows = await conn.fetch("""
            SELECT ticker,
                   PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY volume) AS adv_20
            FROM (
                SELECT ticker, volume,
                       ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY trade_date DESC) AS rn
                FROM mi_daily_closes
                WHERE ticker = ANY($1::text[])
                  AND trade_date >= CURRENT_DATE - INTERVAL '40 days'
                  AND volume > 0
            ) sub
            WHERE rn <= 20
            GROUP BY ticker
        """, ticker_list)
        adv_map = {r["ticker"]: int(r["adv_20"] or 0) for r in adv_rows}

    # Single Polygon batch call
    snapshots = await get_snapshot_all()

    watchlist: list[dict] = []
    for cand in candidates:
        ticker = cand["ticker"]
        snap = snapshots.get(ticker)
        if not snap:
            continue
        current_price = (
            snap.get("day", {}).get("c")
            or snap.get("min", {}).get("c")
            or snap.get("lastTrade", {}).get("p")
        )
        if not current_price or current_price <= 0:
            continue
        annotations = compute_entry_technique_annotations(
            snap, dict(cand), adv_20=adv_map.get(ticker)
        )
        watchlist.append({
            "ticker": ticker,
            "stage": cand["stage"],
            "base_age": cand["base_age"],
            "base_high": float(cand["base_high"]),
            "base_low": float(cand["base_low"]) if cand["base_low"] else None,
            "current_price": float(current_price),
            "annotations": annotations,
            "scan_date": scan_date,
            # #146 (2026-10-11): which path licensed a TRIGGERED row - display only (`/watch`)
            "triggered_from": cand["triggered_from"],
            "held_from_stage": cand["held_from_stage"],
        })

    return watchlist


async def reconcile_flag_state_post_eod(scan_date):
    """Post-EOD reconciliation per Gemini contract 2026-05-23.

    After run_flag_scan commits its EOD classification (5:25 PM ET), flip
    parent_invalidated_eod = TRUE for any same-day break whose parent ticker
    is now classified INVALIDATED. Backward-check evidence script filters
    via parent_invalidated_eod = FALSE to evaluate structurally-surviving
    breakouts only.

    Also reconciles support-test rows (#95) by the same rule — a tested
    support that immediately invalidates structurally isn't worth counting
    in forward-return analysis.

    Args:
        scan_date: the date being classified (today in ET)

    Returns:
        tuple[int, int]: (breaks_invalidated, support_tests_invalidated)
    """
    from agents.market_intelligence import db
    pool = await db.get_pool()
    async with pool.acquire() as conn:
        breaks_result = await conn.execute("""
            UPDATE mi_flag_breaks
               SET parent_invalidated_eod = TRUE,
                   invalidated_at = NOW()
             WHERE break_date = $1
               AND parent_invalidated_eod = FALSE
               AND ticker IN (
                   SELECT ticker FROM mi_flag_candidates
                    WHERE scan_date = $1
                      AND stage = 'INVALIDATED'
               )
        """, scan_date)
        tests_result = await conn.execute("""
            UPDATE mi_flag_support_tests
               SET parent_invalidated_eod = TRUE,
                   invalidated_at = NOW()
             WHERE test_date = $1
               AND parent_invalidated_eod = FALSE
               AND ticker IN (
                   SELECT ticker FROM mi_flag_candidates
                    WHERE scan_date = $1
                      AND stage = 'INVALIDATED'
               )
        """, scan_date)
        pullbacks_result = await conn.execute("""
            UPDATE mi_flag_ma_pullbacks
               SET parent_invalidated_eod = TRUE,
                   invalidated_at = NOW()
             WHERE pullback_date = $1
               AND parent_invalidated_eod = FALSE
               AND ticker IN (
                   SELECT ticker FROM mi_flag_candidates
                    WHERE scan_date = $1
                      AND stage = 'INVALIDATED'
               )
        """, scan_date)
        urs_result = await conn.execute("""
            UPDATE mi_flag_undercut_rally
               SET parent_invalidated_eod = TRUE,
                   invalidated_at = NOW()
             WHERE ur_date = $1
               AND parent_invalidated_eod = FALSE
               AND ticker IN (
                   SELECT ticker FROM mi_flag_candidates
                    WHERE scan_date = $1
                      AND stage = 'INVALIDATED'
               )
        """, scan_date)
        rests_result = await conn.execute("""
            UPDATE mi_flag_low_vol_rests
               SET parent_invalidated_eod = TRUE,
                   invalidated_at = NOW()
             WHERE rest_date = $1
               AND parent_invalidated_eod = FALSE
               AND ticker IN (
                   SELECT ticker FROM mi_flag_candidates
                    WHERE scan_date = $1
                      AND stage = 'INVALIDATED'
               )
        """, scan_date)
    breaks_count = int(breaks_result.split()[-1]) if breaks_result else 0
    tests_count = int(tests_result.split()[-1]) if tests_result else 0
    pullbacks_count = int(pullbacks_result.split()[-1]) if pullbacks_result else 0
    urs_count = int(urs_result.split()[-1]) if urs_result else 0
    rests_count = int(rests_result.split()[-1]) if rests_result else 0
    if rests_count:
        logger.info(f"reconcile_flag_state_post_eod: invalidated {rests_count} low-vol-rest rows")
        try:
            await db.log_audit_event(
                "flag_low_vol_rests_reconciled",
                f"{rests_count} intraday low-vol-rests marked parent_invalidated_eod=TRUE for {scan_date}",
            )
        except Exception:  # loud-ok: best-effort audit write; logger.info above already surfaced the reconcile count
            pass
    if breaks_count:
        logger.info(f"reconcile_flag_state_post_eod: invalidated {breaks_count} break rows")
        try:
            await db.log_audit_event(
                "flag_breaks_reconciled",
                f"{breaks_count} intraday breaks marked parent_invalidated_eod=TRUE for {scan_date}",
            )
        except Exception:  # loud-ok: best-effort audit write; logger.info above already surfaced the reconcile count
            pass
    if tests_count:
        logger.info(f"reconcile_flag_state_post_eod: invalidated {tests_count} support-test rows")
        try:
            await db.log_audit_event(
                "flag_support_tests_reconciled",
                f"{tests_count} intraday support-tests marked parent_invalidated_eod=TRUE for {scan_date}",
            )
        except Exception:  # loud-ok: best-effort audit write; logger.info above already surfaced the reconcile count
            pass
    if pullbacks_count:
        logger.info(f"reconcile_flag_state_post_eod: invalidated {pullbacks_count} ma-pullback rows")
        try:
            await db.log_audit_event(
                "flag_ma_pullbacks_reconciled",
                f"{pullbacks_count} intraday ma-pullbacks marked parent_invalidated_eod=TRUE for {scan_date}",
            )
        except Exception:  # loud-ok: best-effort audit write; logger.info above already surfaced the reconcile count
            pass
    if urs_count:
        logger.info(f"reconcile_flag_state_post_eod: invalidated {urs_count} undercut-rally rows")
        try:
            await db.log_audit_event(
                "flag_undercut_rally_reconciled",
                f"{urs_count} intraday U&Rs marked parent_invalidated_eod=TRUE for {scan_date}",
            )
        except Exception:  # loud-ok: best-effort audit write; logger.info above already surfaced the reconcile count
            pass
    return (breaks_count, tests_count, pullbacks_count, urs_count, rests_count)
