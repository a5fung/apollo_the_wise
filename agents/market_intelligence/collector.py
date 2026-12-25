"""
Data collection layer.

Polygon.io (Massive) — EOD OHLCV, pre-market snapshots, ticker details.
FMP — company profiles, earnings, analyst ratings.

Rate limits:
- Polygon Starter: unlimited calls (snapshot returns all US tickers in one call)
- FMP free: 250 calls/day → use sparingly, cache aggressively
"""
from __future__ import annotations

import asyncio
import logging
import sys
import os
import random
import re
import time
import urllib.parse
from datetime import date, datetime, timedelta
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

POLYGON_BASE = "https://api.polygon.io"
# FMP migrated off the legacy /api/v3/ API — it now 403s on EVERY endpoint
# (incl. the free quote, verified 2026-06-25, #380). The current API is /stable/
# (query-param style: ?symbol=AAPL). `_fmp_get` has no live callers today; this
# base is correct for any future re-wire. (Was "https://financialmodelingprep.com/api".)
FMP_BASE = "https://financialmodelingprep.com/stable"

# (Removed 2026-05-21: _fmp_paywall_alerted flag and FMP-paywall alerting.
# FMP news call stripped entirely — get_fmp_news now goes straight to yfinance.
# See get_fmp_news docstring.)

# Polygon Starter: unlimited calls, but keep a small delay to be polite
_polygon_lock = asyncio.Semaphore(1)
_polygon_last_call: float = 0.0
POLYGON_RATE_DELAY = 0.2  # seconds — minimal courtesy delay


async def _polygon_get(path: str, params: dict | None = None) -> Any:
    """GET request to Polygon API with retry on 429."""
    global _polygon_last_call
    api_key = os.environ.get("POLYGON_API_KEY", "")
    if not api_key:
        raise RuntimeError("POLYGON_API_KEY not set")

    async with _polygon_lock:
        # Minimal courtesy delay between calls
        now = asyncio.get_event_loop().time()
        elapsed = now - _polygon_last_call
        if elapsed < POLYGON_RATE_DELAY:
            await asyncio.sleep(POLYGON_RATE_DELAY - elapsed)

        all_params = {"apiKey": api_key, **(params or {})}
        # #380/#370 loud-failure guard wraps the WHOLE retry loop: a retried 429 OR a retried
        # transient transport/timeout (`continue`) never reaches this except, so only a SUSTAINED
        # failure (final-attempt raise) alerts. The wrapper RE-RAISES so callers' existing fallbacks
        # still run — loud, but still gracefully degrading.
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                for attempt in range(3):
                    try:
                        r = await client.get(f"{POLYGON_BASE}{path}", params=all_params)
                    except httpx.TransportError as te:
                        # #383: a transient timeout / connection blip retries like a 429 — only a
                        # SUSTAINED failure (all 3 attempts) falls through to the loud alert. (One
                        # transient RYAAY timeout 6/25 fired a spurious alert; the same call returned
                        # 7439 bars in 0.4s seconds later.) HTTPStatusError (4xx/5xx) is NOT caught
                        # here — it raises below and alerts immediately, as it should.
                        if attempt < 2:
                            logger.warning(f"Polygon {type(te).__name__} — retry {attempt + 1}/3")
                            await asyncio.sleep(2 * (attempt + 1))  # 2s, 4s
                            continue
                        raise  # final attempt — fall to the loud alert
                    _polygon_last_call = asyncio.get_event_loop().time()
                    if r.status_code == 429:
                        wait = 15 * (attempt + 1)  # 15s, 30s, 45s
                        logger.warning(f"Polygon 429 — waiting {wait}s (attempt {attempt + 1}/3)")
                        await asyncio.sleep(wait)
                        continue
                    r.raise_for_status()
                    return r.json()
                r.raise_for_status()  # raise on final attempt
                return r.json()
        except Exception as e:
            from agents.market_intelligence.llm_health import maybe_alert_api_failure
            await maybe_alert_api_failure("polygon", e, context=f"GET {path}")
            raise


async def _fmp_get(path: str, params: dict | None = None) -> Any:
    """GET request to FMP's `/stable/` API.

    NOTE (#380, 2026-06-25): this helper currently has NO live callers — the
    fundamentals/profile/news data flow migrated off FMP-REST to yfinance +
    Polygon `/vX/reference/financials` long ago (commit 5c3f25b). It is kept as
    the canonical FMP transport for any future re-wire (see #380 mapping doc).

    The base now points at FMP's `/stable/` API (the legacy `/api/v3/` returns
    403 Forbidden on every endpoint incl. the free quote — verified 2026-06-25).
    The `/stable/` API takes the symbol as a QUERY param (`?symbol=AAPL`), NOT a
    path segment (`/income-statement/AAPL`) — callers must pass it in `params`,
    e.g. `_fmp_get("/income-statement", {"symbol": t, "period": "quarter"})`.
    Several `/stable/` endpoints (key-metrics, ratios, news/stock-latest) are
    402 Payment Required on the free tier — see the #380 mapping for what's
    available vs paid.
    """
    api_key = os.environ.get("FMP_API_KEY", "")
    if not api_key:
        raise RuntimeError("FMP_API_KEY not set")

    all_params = {"apikey": api_key, **(params or {})}
    # #380/#370 loud-failure guard: a 403 (deprecated v3) / 402 (paid-only) /
    # transport error here previously failed SILENTLY (the caller's except
    # swallowed it). Alert before re-raising so the caller's fallback still runs.
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(f"{FMP_BASE}{path}", params=all_params)
            r.raise_for_status()
            return r.json()
    except Exception as e:
        from agents.market_intelligence.llm_health import maybe_alert_api_failure
        await maybe_alert_api_failure("fmp", e, context=f"GET {path}")
        raise


# FMP /stable/ income-statement → our normalized quarter dict (#380 mapping).
#
# THE FIELD MAP (verified live 2026-06-25 against the real /stable/ response —
# the v3 names differed, which is why a naive base-URL swap would have produced
# null fundamentals even once wired). Stable uses camelCase top-level fields; the
# Polygon source `fetch_ep_fundamentals.compute_growth_deltas` consumes already
# matches this normalized shape, so this adapter lets a future re-wire feed FMP
# into the SAME growth/acceleration math without changing that code.
#
#   our field          ← FMP /stable/ income-statement field
#   revenue            ← revenue
#   gross_profit       ← grossProfit
#   operating_income   ← operatingIncome
#   net_income         ← netIncome
#   eps_basic          ← eps
#   eps_diluted        ← epsDiluted
#   fiscal_period      ← period          (e.g. "Q2")
#   fiscal_year        ← fiscalYear
#   end_date           ← date
#   filing_date        ← filingDate
#
# NOT WIRED: no live caller routes FMP into the grade today — wiring it in is a
# new structured grade source (methodology change, operator/#380 + CHANGE_PROCESS
# gated). This adapter + `_fmp_get` are the tested SEAM for that decision, not a
# live behavior change.
_FMP_STABLE_INCOME_MAP = {
    "revenue": "revenue",
    "gross_profit": "grossProfit",
    "operating_income": "operatingIncome",
    "net_income": "netIncome",
    "eps_basic": "eps",
    "eps_diluted": "epsDiluted",
}


def normalize_fmp_stable_quarter(report: dict) -> dict:
    """Map one FMP `/stable/income-statement` quarter into the normalized quarter
    shape consumed by `fetch_ep_fundamentals.compute_growth_deltas` (revenue,
    eps, margins, fiscal_year/period). Pure + side-effect-free; the #380 re-wire
    seam. Margins are COMPUTED from absolutes (the free tier has no ratios/
    key-metrics endpoint — both 402), matching the Polygon path exactly."""
    out: dict = {
        "source": "fmp_stable",
        "fiscal_period": report.get("period"),
        "fiscal_year": report.get("fiscalYear"),
        "end_date": report.get("date"),
        "filing_date": report.get("filingDate"),
    }
    for our_field, fmp_field in _FMP_STABLE_INCOME_MAP.items():
        v = report.get(fmp_field)
        out[our_field] = v if isinstance(v, (int, float)) else None
    rev = out.get("revenue")
    if rev and rev > 0:
        if out.get("gross_profit") is not None:
            out["gross_margin"] = out["gross_profit"] / rev
        if out.get("operating_income") is not None:
            out["op_margin"] = out["operating_income"] / rev
        if out.get("net_income") is not None:
            out["net_margin"] = out["net_income"] / rev
    return out


# ── Polygon endpoints ──────────────────────────────────────────────────────────

async def get_grouped_daily(trade_date: str) -> dict[str, dict]:
    """
    Get all US stock OHLCV for a given date.
    Returns: {ticker: {o, h, l, c, v, vw, t}} or empty dict if market closed.
    trade_date: "YYYY-MM-DD"
    """
    try:
        data = await _polygon_get(
            f"/v2/aggs/grouped/locale/us/market/stocks/{trade_date}",
            {"adjusted": "true", "include_otc": "false"},
        )
        results = data.get("results", [])
        return {r["T"]: r for r in results if "T" in r}
    except Exception as e:
        logger.error(f"Grouped daily failed for {trade_date}: {e}")
        return {}


# ── #501 F2 (2026-09-10): the 200-OK-but-EMPTY snapshot guard ───────────────
# `_polygon_get` raising is LOUD (maybe_alert_api_failure → audit + Telegram). A
# 200 OK whose body is `{"tickers": []}` (Polygon maintenance / partial outage)
# raises NOTHING anywhere, so no exception-based guard can ever see it — and
# every intraday consumer (EP scan, 5 flag scans, 9M) treats `{}` as a quiet day:
# a detection BLACKOUT with zero trace (ninem had no log line at all; ep's said
# "market may not be open yet", a mislabel). Guarded HERE, at the source, so all
# 12 callers — and any future one — are covered by one site. Return value is
# unchanged (`{}`): observability only. Audit row on EVERY empty tick; Telegram
# once SUSTAINED (3 empties within 1h ≈ 3 consecutive 5-minute scans), deduped
# for the window — via llm_health.alert_endpoint_shape_anomaly, the existing
# audit-always/page-when-sustained canary (TV-news precedent).
#
# ⚠ CRY-WOLF RISK, MEASURED before shipping (2026-09-10) rather than left as a
# "verify it later". The card that built this flagged one thing it could not
# prove offline: is an empty snapshot ever LEGITIMATE pre-market, in which case
# this pages on a normal morning? Checked against `mi_ep_scan_log` over the last
# 9 trading days: ET hours 07/08/09 recorded 108/108/117 distinct minute-ticks —
# every scheduled 5-minute tick, no misses — each writing thousands of rows. So
# the snapshot was non-empty on 333 consecutive pre-market ticks. "Polygon
# answers with last-known data around the clock" is now evidence, not an
# assumption, and an empty body really is anomalous at any hour.
#
# ⛔ Do NOT "fix" a false page here by time-gating it to market hours: pre-market
# IS the EP scan's job (gap detection ahead of the 9:31 ORB), so blindness then
# is the most expensive kind, not the least.
_SNAPSHOT_EMPTY_WINDOW_HOURS = 1
_SNAPSHOT_EMPTY_SUSTAINED = 3


async def _note_empty_snapshot(caller: str) -> None:
    """Record one 200-OK-empty full-market snapshot. NEVER raises."""
    try:
        from agents.market_intelligence.audit_events import POLYGON_SNAPSHOT_EMPTY_ERROR
        from agents.market_intelligence.llm_health import alert_endpoint_shape_anomaly
        from shared.telegram_format import b, esc
        label = caller or "unknown"
        logger.error(
            f"Polygon snapshot came back EMPTY (200 OK, 0 tickers) for {label} — "
            f"intraday detection is BLIND this tick (not a market-hours condition)"
        )
        page = (
            f"🔴 {b('POLYGON SNAPSHOT EMPTY — EP / flag DETECTION IS BLIND')}\n"
            f"The full-market snapshot answered 200 OK with 0 tickers {{count}}× in the "
            f"last {{window_hours}}h (latest caller: {esc(label)}). No exception fires "
            f"for this, so nothing else will page — every intraday scan reads it as a "
            f"quiet day.\n"
            f"Check status.polygon.io; scans self-heal on the next non-empty tick."
        )
        await alert_endpoint_shape_anomaly(
            "polygon", POLYGON_SNAPSHOT_EMPTY_ERROR,
            f"empty_snapshot_on_200 caller={label}",
            detail=f"caller={label}",
            window_hours=_SNAPSHOT_EMPTY_WINDOW_HOURS,
            sustained_count=_SNAPSHOT_EMPTY_SUSTAINED,
            telegram_text=page,
        )
    except Exception as e:
        logger.warning(f"_note_empty_snapshot swallowed for {caller}: {e}")


async def get_snapshot_all(caller: str = "") -> dict[str, dict]:
    """
    Get current snapshot for all tickers (includes pre-market data).
    Returns: {ticker: snapshot_dict}
    Pre-market price is in snapshot["lastTrade"]["p"] or snapshot["day"]["o"]

    `caller` labels the audit row on an empty response (#501 F2); when omitted
    the calling function's name is used.
    """
    try:
        data = await _polygon_get(
            "/v2/snapshot/locale/us/markets/stocks/tickers",
            {"include_otc": "false"},
        )
        tickers = data.get("tickers", [])
        snaps = {t["ticker"]: t for t in tickers if "ticker" in t}
        if not snaps:
            # 200 OK, nothing in it — the class no `except` can catch (#501 F2).
            # The exception path below is NOT guarded here: _polygon_get already
            # alerted, a second surface would double-report one outage.
            await _note_empty_snapshot(caller or sys._getframe(1).f_code.co_name)
        return snaps
    except Exception as e:
        logger.error(f"Snapshot fetch failed: {e}")
        return {}


async def get_alpaca_snapshots_batch(tickers: list[str], timeout_s: float = 4.0,
                                     concurrency: int = 1,
                                     stats: dict | None = None,
                                     executor=None,
                                     max_consecutive_failures: int | None = None) -> dict[str, dict]:
    """#489 real-time SIP snapshots for a bounded EP Pass-2 symbol list (the delayed Polygon
    detection feed's real-time confirm). Batches at <=100 symbols/call (operator-ruled batch
    size, #490 fork 5 — probe 200 in RT-0 before adopting). Returns
    {ticker: {price, price_ts, prev_close, minute_close, day_volume, minute_volume, ...}} —
    missing symbols omitted (Alpaca symbology gaps → caller falls back to delayed). NEVER
    raises; {} on total failure. Mirrors get_alpaca_news idioms (paper creds, run_in_executor,
    fail-soft).

    #490 RT-1 additions (design §2.1/§3/§5 — all backward-compatible extra keys/kwargs):
      - per-symbol: BOTH daily bars with their timestamps (`daily_bar_close/daily_bar_ts`,
        `prev_daily_bar_ts`) for the DATE-KEYED prev_close cross-check (pre-open Alpaca's
        `previous_daily_bar` deterministically holds T-2 — 190/190 proof, design §1.2);
        `latest_quote` fields (`bid/ask/bid_size/ask_size/quote_ts`) for the Q1 NBBO band;
        `minute_ts` for Q3 bar-age corroboration.
      - `concurrency` (default 1 = today's proven serial behavior): >1 runs chunk fetches
        under an asyncio.Semaphore — the §5.2 wall-clock margin option.
      - `stats` (optional out-param): filled with {batches_total, batches_failed} so the
        Pass-0 caller can emit the §5.3 rung-2 `ep_rt_universe_degraded` audit event.

    #723 live breadth additions (both default to today's behaviour — the EP callers pass neither):
      - `executor`: the concurrent.futures executor the blocking alpaca-py calls run on. None = the
        event loop's default pool (EP Pass-2 / Pass-0, a handful of calls). breadth_live passes its OWN
        one-thread executor: alpaca-py sets no HTTP timeout and `wait_for` abandons a hung call without
        stopping its thread, so ~50 calls a refresh on the shared pool could park every other
        `run_in_executor(None, ...)` in apollo-market behind a hanging endpoint.
      - `max_consecutive_failures`: None = every chunk is attempted (today). N = after N chunks in a
        row produced nothing, the remaining chunks are not attempted and count as failed — a dead
        endpoint costs N × 2 × timeout_s, not 50 × 2 × timeout_s.
    """
    if not tickers:
        return {}
    try:
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.data.requests import StockSnapshotRequest
        from alpaca.data.enums import DataFeed
    except ImportError as e:
        logger.warning(f"alpaca-py snapshot import failed: {e}")
        return {}
    api_key = os.environ.get("ALPACA_PAPER_API_KEY") or os.environ.get("ALPACA_API_KEY", "")
    secret = os.environ.get("ALPACA_PAPER_SECRET_KEY") or os.environ.get("ALPACA_SECRET_KEY", "")
    if not api_key or not secret:
        logger.warning("Alpaca credentials not set; skipping RT snapshots")
        return {}
    feed = DataFeed.SIP if os.environ.get("ALPACA_DATA_FEED", "iex").lower() == "sip" else DataFeed.IEX
    client = StockHistoricalDataClient(api_key=api_key, secret_key=secret)
    loop = asyncio.get_event_loop()
    out: dict[str, dict] = {}
    chunks = [tickers[i:i + 100] for i in range(0, len(tickers), 100)]

    consecutive_failures = 0   # chunks in a row that produced nothing (reset by any success)

    def _give_up() -> bool:
        return max_consecutive_failures is not None and consecutive_failures >= max_consecutive_failures

    async def _fetch_chunk(chunk):
        nonlocal consecutive_failures
        if _give_up():
            return None                      # not attempted: counted failed below, never fetched
        req = StockSnapshotRequest(symbol_or_symbols=chunk, feed=feed)
        for attempt in range(2):
            try:
                got = await asyncio.wait_for(
                    loop.run_in_executor(executor, lambda r=req: client.get_stock_snapshot(r)),
                    timeout=timeout_s,
                )
                consecutive_failures = 0
                return got
            except Exception as e:
                if attempt == 1:
                    logger.warning(f"Alpaca snapshot batch failed ({len(chunk)} syms): {e}")
        consecutive_failures += 1
        if _give_up():
            logger.warning(f"Alpaca snapshot fetch: {consecutive_failures} chunks failed in a row — "
                           f"not attempting the rest")
        return None

    if concurrency > 1:
        sem = asyncio.Semaphore(concurrency)

        async def _guarded(chunk):
            async with sem:
                return await _fetch_chunk(chunk)
        results = await asyncio.gather(*[_guarded(c) for c in chunks])
    else:
        results = [await _fetch_chunk(c) for c in chunks]

    batches_failed = 0
    for snaps in results:
        if not snaps:
            batches_failed += 1
            continue
        for sym, sn in snaps.items():
            try:
                lt = getattr(sn, "latest_trade", None)
                mb = getattr(sn, "minute_bar", None)
                db_ = getattr(sn, "daily_bar", None)
                pdb = getattr(sn, "previous_daily_bar", None)
                lq = getattr(sn, "latest_quote", None)
                price = getattr(lt, "price", None) if lt else None
                if price is None and mb:
                    price = getattr(mb, "close", None)
                out[sym] = {
                    "price": price,
                    "price_ts": getattr(lt, "timestamp", None) if lt else None,
                    "prev_close": getattr(pdb, "close", None) if pdb else None,
                    "minute_close": getattr(mb, "close", None) if mb else None,
                    "day_volume": getattr(db_, "volume", None) if db_ else None,
                    "minute_volume": getattr(mb, "volume", None) if mb else None,
                    # #490 RT-1 (§2.1 date-keyed cross-check + §3 tick-quality inputs)
                    "minute_ts": getattr(mb, "timestamp", None) if mb else None,
                    "daily_bar_close": getattr(db_, "close", None) if db_ else None,
                    "daily_bar_ts": getattr(db_, "timestamp", None) if db_ else None,
                    # #723 live breadth (additive): today's running high / low — the new-high / new-low test
                    "daily_bar_high": getattr(db_, "high", None) if db_ else None,
                    "daily_bar_low": getattr(db_, "low", None) if db_ else None,
                    "prev_daily_bar_ts": getattr(pdb, "timestamp", None) if pdb else None,
                    # #736 (additive): the previous bar's volume, so the EP scan's missing-prevDay
                    # fill can take close AND volume from the SAME date-matched bar
                    "prev_daily_bar_volume": getattr(pdb, "volume", None) if pdb else None,
                    "bid": getattr(lq, "bid_price", None) if lq else None,
                    "ask": getattr(lq, "ask_price", None) if lq else None,
                    "bid_size": getattr(lq, "bid_size", None) if lq else None,
                    "ask_size": getattr(lq, "ask_size", None) if lq else None,
                    "quote_ts": getattr(lq, "timestamp", None) if lq else None,
                }
            except Exception:  # loud-ok: one malformed symbol in the batch is skipped best-effort — caller degrades that ticker to the delayed gap
                continue
    if stats is not None:
        stats["batches_total"] = len(chunks)
        stats["batches_failed"] = batches_failed
    return out


async def get_alpaca_minute_cum_volumes(tickers: list[str], now_et: datetime,
                                        timeout_s: float = 6.0) -> dict[str, dict]:
    """#490 §6.1 volume/RVOL refresh — ONE batched multi-symbol Alpaca minute-bars call on
    the candidate cohort only (≤~50 syms), summed into the two RVOL@T anchors:
    pm (04:00–09:29 ET cumulative) + session (09:30 ET–now cumulative). Feeds
    `compute_rvol_at_time` under the `ep_rt_volume_authoritative` runtime toggle; in shadow
    (toggle off) it powers the (vol_delayed, vol_rt, would_rvol_gate_flip) telemetry.

    Returns {ticker: {"pm_vol": int, "session_vol": int, "pm_bars": int, "session_bars": int}}
    — symbols Alpaca returned nothing for are omitted entirely.

    ⚠ The `*_bars` COUNTS are what separate "not yet available" from "measured zero", and the
    caller MUST read them (`ep_detector._rt_anchor_measured`). A bucket that summed ZERO BARS is
    NOT a measurement of zero volume: the EP scan's 09:30 tick fires 5–25 s after the bell, and
    no minute bar timestamped ≥ 09:30 has been published yet (the 09:30 bar only closes at
    09:31:00), so `session_vol` is 0 while `pm_vol` from this SAME successful call is full and
    correct. Root-caused 2026-08-27 off 678 recorded shadow rows: 155/155 of the rt=0.00×
    readings sit at the 09:30 tick with `session_vol == 0` and a large `pm_vol`; not one of the
    523 rows at any other tick (07:00→09:55, including 09:31) has a zero acting bucket.
    Bars that are PRESENT but all carry volume 0 is a real measurement and keeps `*_bars > 0`.

    NEVER raises; {} on any failure (caller keeps the delayed volume — today's behavior)."""
    if not tickers:
        return {}
    try:
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame
        from alpaca.data.enums import DataFeed
    except ImportError as e:
        logger.warning(f"alpaca-py bars import failed: {e}")
        return {}
    api_key = os.environ.get("ALPACA_PAPER_API_KEY") or os.environ.get("ALPACA_API_KEY", "")
    secret = os.environ.get("ALPACA_PAPER_SECRET_KEY") or os.environ.get("ALPACA_SECRET_KEY", "")
    if not api_key or not secret:
        logger.warning("Alpaca credentials not set; skipping RT minute volumes")
        return {}
    feed = DataFeed.SIP if os.environ.get("ALPACA_DATA_FEED", "iex").lower() == "sip" else DataFeed.IEX
    client = StockHistoricalDataClient(api_key=api_key, secret_key=secret)
    loop = asyncio.get_event_loop()
    session_start_min = 9 * 60 + 30
    start = now_et.replace(hour=4, minute=0, second=0, microsecond=0)  # pm anchor (04:00 ET)
    try:
        req = StockBarsRequest(symbol_or_symbols=list(tickers), timeframe=TimeFrame.Minute,
                               start=start, feed=feed)
        bars = await asyncio.wait_for(
            loop.run_in_executor(None, lambda r=req: client.get_stock_bars(r)),
            timeout=timeout_s,
        )
    except Exception as e:  # loud-ok: shadow/authoritative volume degrades to the delayed read, never blocks the scan
        logger.warning(f"Alpaca minute-volume batch failed ({len(tickers)} syms): {e}")
        return {}
    out: dict[str, dict] = {}
    data = getattr(bars, "data", None) or {}
    for sym, blist in data.items():
        pm_vol = session_vol = 0
        pm_bars = session_bars = 0
        try:
            for b in blist or []:
                ts = getattr(b, "timestamp", None)
                vol = int(getattr(b, "volume", 0) or 0)
                if ts is None:
                    continue  # untimestamped bar measures NEITHER bucket — not counted
                bt = ts.astimezone(_ET)
                if bt.hour * 60 + bt.minute < session_start_min:
                    pm_vol += vol
                    pm_bars += 1
                else:
                    session_vol += vol
                    session_bars += 1
            # Symbols whose bar list came back EMPTY are kept with explicit 0 counts rather
            # than dropped: an absent key means "Alpaca returned nothing for this symbol",
            # a present key with 0 bars means "returned, nothing in this bucket yet". Both
            # route to the delayed read, but the caller can tell them apart in telemetry.
            out[sym] = {"pm_vol": pm_vol, "session_vol": session_vol,
                        "pm_bars": pm_bars, "session_bars": session_bars}
        except Exception:  # loud-ok: one malformed symbol skipped — that ticker keeps the delayed volume
            continue
    return out


async def get_alpaca_latest_quotes(tickers: list[str], timeout_s: float = 6.0) -> dict[str, dict]:
    """#624 low-cap lane — ONE batched Alpaca latest-NBBO call for a small ticker set (the
    lane's free-term survivors, typically 0-3 a tick). Returns
    {ticker: {"bid", "ask", "bid_size", "ask_size", "ts"}} — the fillability record the
    operator required of the lane (quoted spread + DEPTH at the tick), which
    `broker.alpaca_client.get_latest_quote` does not carry (bid/ask only, single symbol) and
    which an intelligence-side module may not import in any case (the #256 boundary).
    Same credential + feed discipline as `get_alpaca_minute_cum_volumes` above. Symbols with
    no quote, or a zero/absent ask, are OMITTED (no information is not a cheap offer).
    NEVER raises; {} on any failure — the lane records NULL fillability for that tick."""
    if not tickers:
        return {}
    try:
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.data.requests import StockLatestQuoteRequest
        from alpaca.data.enums import DataFeed
    except ImportError as e:
        logger.warning(f"alpaca-py quotes import failed: {e}")
        return {}
    api_key = os.environ.get("ALPACA_PAPER_API_KEY") or os.environ.get("ALPACA_API_KEY", "")
    secret = os.environ.get("ALPACA_PAPER_SECRET_KEY") or os.environ.get("ALPACA_SECRET_KEY", "")
    if not api_key or not secret:
        logger.warning("Alpaca credentials not set; skipping latest quotes")
        return {}
    feed = DataFeed.SIP if os.environ.get("ALPACA_DATA_FEED", "iex").lower() == "sip" else DataFeed.IEX
    client = StockHistoricalDataClient(api_key=api_key, secret_key=secret)
    loop = asyncio.get_event_loop()
    try:
        req = StockLatestQuoteRequest(symbol_or_symbols=list(tickers), feed=feed)
        result = await asyncio.wait_for(
            loop.run_in_executor(None, lambda r=req: client.get_stock_latest_quote(r)),
            timeout=timeout_s,
        )
    except Exception as e:  # loud-ok: shadow fillability record degrades to NULL, never blocks anything
        logger.warning(f"Alpaca latest-quote batch failed ({len(tickers)} syms): {e}")
        return {}
    out: dict[str, dict] = {}
    for sym in tickers:
        try:
            q = result.get(sym) if hasattr(result, "get") else None
            if q is None:
                continue
            ask = float(getattr(q, "ask_price", 0) or 0)
            bid = float(getattr(q, "bid_price", 0) or 0)
            if ask <= 0:
                continue
            ts = getattr(q, "timestamp", None)
            out[sym] = {
                "bid": bid, "ask": ask,
                "bid_size": float(getattr(q, "bid_size", 0) or 0),
                "ask_size": float(getattr(q, "ask_size", 0) or 0),
                "ts": ts if isinstance(ts, datetime) else None,
            }
        except Exception:  # loud-ok: one malformed symbol skipped — that ticker records NULL fillability
            continue
    return out


async def get_alpaca_minute_closes(tickers: list[str], now_et: "datetime",
                                   lookback_min: int = 15,
                                   timeout_s: float = 6.0) -> dict[str, list]:
    """#490 sustain rule — recent per-minute CLOSES for a small ticker set, newest last.

    Returns `{ticker: [(HH:MM, close), ...]}`, oldest→newest, missing symbols omitted.

    Deliberately separate from `get_alpaca_minute_cum_volumes`, which fetches the SAME bars but
    from 04:00 ET and sums them into two cumulative totals — it discards the per-bar closes and
    runs at a different point in the scan. This one asks for a short window (`lookback_min`) on the
    tiny would-be-catch set (typically 0-3 symbols a tick), so it is a small request rather than a
    reuse of a large one.

    NEVER raises; `{}` on any failure — the caller must then treat the sustain rule as unavailable
    and fall through to today's behaviour rather than rejecting on missing data.
    """
    if not tickers:
        return {}
    try:
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame
        from alpaca.data.enums import DataFeed
    except ImportError as e:
        logger.warning(f"alpaca-py bars import failed: {e}")
        return {}
    api_key = os.environ.get("ALPACA_PAPER_API_KEY") or os.environ.get("ALPACA_API_KEY", "")
    secret = os.environ.get("ALPACA_PAPER_SECRET_KEY") or os.environ.get("ALPACA_SECRET_KEY", "")
    if not api_key or not secret:
        logger.warning("Alpaca credentials not set; skipping RT minute closes")
        return {}
    feed = DataFeed.SIP if os.environ.get("ALPACA_DATA_FEED", "iex").lower() == "sip" else DataFeed.IEX
    client = StockHistoricalDataClient(api_key=api_key, secret_key=secret)
    loop = asyncio.get_event_loop()
    start = now_et - timedelta(minutes=lookback_min)
    try:
        req = StockBarsRequest(symbol_or_symbols=list(tickers), timeframe=TimeFrame.Minute,
                               start=start, feed=feed)
        bars = await asyncio.wait_for(
            loop.run_in_executor(None, lambda r=req: client.get_stock_bars(r)),
            timeout=timeout_s,
        )
    except Exception as e:  # loud-ok: sustain rule degrades to unavailable, never blocks the scan
        logger.warning(f"Alpaca minute-close batch failed ({len(tickers)} syms): {e}")
        return {}
    out: dict[str, list] = {}
    data = getattr(bars, "data", None) or {}
    for sym, blist in data.items():
        series = []
        try:
            for b in blist or []:
                ts = getattr(b, "timestamp", None)
                close = getattr(b, "close", None)
                if ts is None or close is None:
                    continue
                series.append((ts.astimezone(_ET).strftime("%H:%M"), float(close)))
            series.sort()
            if series:
                out[sym] = series
        except Exception:  # loud-ok: one malformed symbol omitted -> rule unavailable for it
            continue
    return out


async def get_splits_today(execution_date: str) -> "set[str] | None":
    """#490 §2.2 corporate-action (split) guard — the one Polygon reference call per morning.
    Returns the set of tickers with a split EFFECTIVE on `execution_date` (YYYY-MM-DD), or
    None when the reference call FAILS (caller falls back to the 0.5% cross-check alone —
    today's protection level; the degrade event stays loud). Cached per-day by the caller
    (`ep_detector._corp_action_holds_today`). Polygon Starter includes reference endpoints."""
    try:
        data = await _polygon_get("/v3/reference/splits",
                                  {"execution_date": execution_date, "limit": "1000"})
        return {r["ticker"] for r in data.get("results", []) if r.get("ticker")}
    except Exception as e:  # loud-ok: None = "no split data" → cross-check-only protection (design §2.2)
        logger.warning(f"Polygon splits reference failed for {execution_date}: {e}")
        return None


async def fetch_all_ticker_types() -> dict[str, dict]:
    """
    Fetch security type + exchange + name for all US stock tickers from Polygon Reference API.
    Returns: {ticker: {"type": "CS"|"ETF"|..., "exchange": "XNYS"|..., "name": str | None}}
    Paginated — typically 3-4 API calls for ~14K tickers.
    """
    result: dict[str, dict] = {}
    cursor = None
    page = 0
    while True:
        params = {"market": "stocks", "active": "true", "limit": "1000"}
        if cursor:
            params["cursor"] = cursor
        try:
            data = await _polygon_get("/v3/reference/tickers", params)
        except Exception as e:
            logger.error(f"Ticker types fetch failed (page {page}): {e}")
            break

        for t in data.get("results", []):
            ticker = t.get("ticker")
            if ticker:
                result[ticker] = {
                    "type": t.get("type", ""),
                    "exchange": t.get("primary_exchange", ""),
                    # breakout v1 (2026-10-29): the single-asset fund rule reads the fund's name
                    "name": t.get("name") or None,
                }

        next_url = data.get("next_url")
        if not next_url:
            break
        # Extract cursor from next_url
        parsed = urllib.parse.urlparse(next_url)
        qs = urllib.parse.parse_qs(parsed.query)
        cursor = qs.get("cursor", [None])[0]
        if not cursor:
            break
        page += 1

    logger.info(f"Fetched types for {len(result)} tickers ({page + 1} pages)")
    return result


async def get_ticker_details(ticker: str) -> dict:
    """Get company details: name, sector, shares outstanding, etc."""
    try:
        data = await _polygon_get(f"/v3/reference/tickers/{ticker}")
        return data.get("results", {})
    except Exception as e:
        logger.warning(f"Ticker details failed for {ticker}: {e}")
        return {}


async def get_index_history(ticker: str, from_date: str, to_date: str) -> list[dict]:
    """
    Get daily bars for a ticker over a date range.
    Used for SPY/QQQ/VIX regime calculations.

    A range with no NYSE session returns [] without calling Polygon (NYSE-listed tickers only; a
    7-day market such as crypto would need its own fetch).
    """
    from agents.market_intelligence.trading_calendar import range_has_session
    if not range_has_session(from_date, to_date):
        logger.info(f"History for {ticker} {from_date}..{to_date}: no NYSE session in the range, not requested")
        return []
    try:
        data = await _polygon_get(
            f"/v2/aggs/ticker/{ticker}/range/1/day/{from_date}/{to_date}",
            {"adjusted": "true", "sort": "asc", "limit": 300},
        )
        return data.get("results", [])
    except Exception as e:
        logger.error(f"History failed for {ticker}: {e}")
        return []


async def get_alpaca_minute_bars_window(tickers: list[str], start_et: "datetime", end_et: "datetime",
                                        timeout_s: float = 6.0, *, raise_on_error: bool = False
                                        ) -> dict[str, list[dict]]:
    """#692 pin reading — OHLCV minute bars in [start_et, end_et) for a small ticker set, from
    the same Alpaca bars + feed (ALPACA_DATA_FEED) the ORB entry reads its 09:30 bar from
    (broker.alpaca_client.get_first_bar), so the price the filter reads is the price the entry
    would trade. Returns `{ticker: [{ts, open, high, low, close, volume}, ...]}` oldest→newest,
    missing symbols omitted. Sibling of `get_alpaca_minute_closes` (which keeps only closes).

    By default NEVER raises; `{}` on any failure — the caller treats the window as unreadable (held).
    That is the right contract for `ma_filter`'s pin reader, and the wrong one for a caller that must
    tell "Alpaca failed" from "Alpaca answered and a symbol had no bars" - both come back as `{}` /
    a missing key. `raise_on_error=True` (#702, the `broker.alpaca_client.get_asset` precedent) makes
    every failure RAISE after the same warning - an unusable alpaca-py import (ImportError), missing
    credentials (RuntimeError), a timeout (asyncio.TimeoutError) or an API error - so that a RETURNED
    dict, `{}` included, means Alpaca answered. Nothing else about the call changes."""
    if not tickers:
        return {}
    try:
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame
        from alpaca.data.enums import DataFeed
    except ImportError as e:
        logger.warning(f"alpaca-py bars import failed: {e}")
        if raise_on_error:
            raise
        return {}
    api_key = os.environ.get("ALPACA_PAPER_API_KEY") or os.environ.get("ALPACA_API_KEY", "")
    secret = os.environ.get("ALPACA_PAPER_SECRET_KEY") or os.environ.get("ALPACA_SECRET_KEY", "")
    if not api_key or not secret:
        logger.warning("Alpaca credentials not set; skipping minute-bar window")
        if raise_on_error:
            raise RuntimeError("Alpaca credentials not set")
        return {}
    feed = DataFeed.SIP if os.environ.get("ALPACA_DATA_FEED", "iex").lower() == "sip" else DataFeed.IEX
    client = StockHistoricalDataClient(api_key=api_key, secret_key=secret)
    loop = asyncio.get_event_loop()
    try:
        req = StockBarsRequest(symbol_or_symbols=list(tickers), timeframe=TimeFrame.Minute,
                               start=start_et, end=end_et, feed=feed)
        bars = await asyncio.wait_for(
            loop.run_in_executor(None, lambda r=req: client.get_stock_bars(r)),
            timeout=timeout_s,
        )
    except Exception as e:  # loud-ok: the reading degrades to unreadable, never to a verdict (or RAISES: raise_on_error)
        logger.warning(f"Alpaca minute-bar window failed ({len(tickers)} syms): {e}")
        if raise_on_error:
            raise
        return {}
    out: dict[str, list[dict]] = {}
    data = getattr(bars, "data", None) or {}
    for sym, blist in data.items():
        series = []
        for b in blist or []:
            ts = getattr(b, "timestamp", None)
            if ts is None:
                continue
            try:
                series.append({
                    "ts": ts, "open": float(b.open), "high": float(b.high),
                    "low": float(b.low), "close": float(b.close),
                    "volume": int(getattr(b, "volume", 0) or 0),
                })
            except (TypeError, ValueError, AttributeError):
                continue
        series.sort(key=lambda r: r["ts"])
        out[sym] = series
    return out


async def get_minute_bars(ticker: str, from_date: str, to_date: str) -> list[dict]:
    """
    Fetch 1-minute aggregate bars for `ticker` over [from_date, to_date].

    Polygon returns extended-hours bars (pre/post-market) when present, which
    is required for our pre-market RVOL@T baselines. Each bar dict has at
    minimum {t: epoch_ms, v: volume}; we don't need OHLC for volume curves.

    Date strings are ISO YYYY-MM-DD. Returns up to 50,000 bars in one call —
    enough for ~30 trading days of minute data per ticker. Empty list on
    error so the caller can skip a ticker without aborting the batch.
    """
    try:
        data = await _polygon_get(
            f"/v2/aggs/ticker/{ticker}/range/1/minute/{from_date}/{to_date}",
            {"adjusted": "true", "sort": "asc", "limit": 50000},
        )
        return data.get("results", []) or []
    except Exception as e:
        logger.warning(f"Minute bars failed for {ticker} {from_date}..{to_date}: {e}")
        return []


async def get_vix_history(from_date: str, to_date: str) -> list[dict]:
    """
    Get actual VIX daily closes from yfinance ^VIX (free, reliable for daily bars).
    Returns list of dicts with at least {"c": float} matching get_index_history format.

    NB (2026-06-30): Polygon I:VIX is NOT queried. I:VIX is a Polygon *Indices* ticker,
    which our Starter plan (stocks only) does not include → it always returned HTTP 403,
    and the #370 loud-failure layer surfaced that as a DAILY false alarm (yfinance was
    already covering it via the old fallback, so the regime VIX never actually degraded —
    the alert just mislabeled a self-healed, non-degrading failure). yfinance is the sole
    source; re-add a Polygon-first attempt only if we ever buy the Indices plan.
    """
    try:
        import yfinance as yf
        loop = asyncio.get_event_loop()

        # yfinance end is exclusive — add 1 day so to_date itself is included
        yf_end = (date.fromisoformat(to_date) + timedelta(days=1)).strftime("%Y-%m-%d")

        def _fetch():
            df = yf.download("^VIX", start=from_date, end=yf_end, progress=False, auto_adjust=True)
            if df.empty:
                return []
            # Normalise to Polygon bar format: {"t": epoch_ms, "c": close}
            bars = []
            for ts, row in df.iterrows():
                close = float(row["Close"].iloc[0]) if hasattr(row["Close"], "iloc") else float(row["Close"])
                bars.append({"t": int(ts.timestamp() * 1000), "c": close})
            return bars

        bars = await loop.run_in_executor(None, _fetch)
        logger.debug(f"VIX history: got {len(bars)} bars from yfinance ^VIX")
        return bars
    except Exception as e:
        logger.error(f"VIX history failed (yfinance ^VIX): {e}")
        return []


def prev_trading_days(n: int, from_date: date | None = None) -> list[date]:
    """
    Return a list of n approximate trading dates going back from from_date.
    Approximation: skips weekends only (not holidays). Good enough for RS calc.
    """
    d = from_date or et_today()
    days = []
    while len(days) < n:
        d -= timedelta(days=1)
        if d.weekday() < 5:  # Mon-Fri
            days.append(d)
    return days


# last_trading_day moved to shared/dates.py so the orchestrator container
# (which has no agents/market_intelligence/) can import it for slash commands.
from shared.dates import last_trading_day  # noqa: F401, E402


def trading_date_n_months_ago(months: int) -> str:
    """Approximate trading date n months ago (skip weekends)."""
    d = et_today() - timedelta(days=months * 21)  # ~21 trading days/month
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.strftime("%Y-%m-%d")


# et_today moved to shared/dates.py — kept as re-export here so the 20+
# market-side modules importing it from collector keep working.
from shared.dates import _ET, et_today  # noqa: F401, E402
from shared.output_ceilings import max_tokens_for as _ceiling_max_tokens  # noqa: E402


# ── yfinance — company profile, analyst ratings (free, no API key) ────────────

async def get_fmp_profile(ticker: str) -> dict:
    """
    Company profile via yfinance: sector, float, market cap, 52W high, description.
    Normalised to match the field names the EP scorer expects.
    """
    try:
        import yfinance as yf
        loop = asyncio.get_event_loop()
        info = await loop.run_in_executor(None, lambda: yf.Ticker(ticker).info)
        return {
            "companyName":   info.get("longName", ticker),
            "sector":        info.get("sector", ""),
            "industry":      info.get("industry", ""),
            "description":   info.get("longBusinessSummary", "")[:500],
            "floatShares":   info.get("floatShares"),
            "marketCap":     info.get("marketCap"),
            "52WeekHigh":    info.get("fiftyTwoWeekHigh"),
            "price":         info.get("currentPrice") or info.get("regularMarketPrice"),
        }
    except Exception as e:
        logger.warning(f"yfinance profile failed for {ticker}: {e}")
        return {}


async def get_fmp_earnings(ticker: str) -> list[dict]:
    """Earnings history via yfinance."""
    try:
        import yfinance as yf
        loop = asyncio.get_event_loop()
        t = yf.Ticker(ticker)
        hist = await loop.run_in_executor(None, lambda: t.earnings_history)
        if hist is None or hist.empty:
            return []
        return hist.head(4).to_dict("records")
    except Exception as e:
        logger.warning(f"yfinance earnings failed for {ticker}: {e}")
        return []


# get_fmp_analyst_ratings REMOVED (#332, 2026-07-18, operator-signed). It read yfinance
# Ticker.recommendations, which returns the AGGREGATE grade-count table (columns like
# period|strongBuy|buy|hold|sell|strongSell) — the string-matcher below was comparing grade
# NAMES against INTEGER COUNTS, which can never match. Verified dead against the real
# production function (NVDA/AAPL/PLTR + 20 sampled live-alerted tickers all returned 0);
# the feed that fed _score_ep's analyst-upgrades bonus (also removed, same commit) had been
# structurally dead since 2026-03-14. Full evidence:
# docs/analysis/332_analyst_bonus_backtest_2026-07-18.md.
# The classifier's low-coverage proxy (setup_class_classifier.py, ADR 0028 §2) now sources
# from get_recent_upgrade_events below (yfinance Ticker.upgrades_downgrades — dated events,
# the source the backtest VALIDATED) instead.


async def get_recent_upgrade_events(ticker: str) -> "list[dict] | None":
    """Dated analyst rating-CHANGE events via yfinance `Ticker.upgrades_downgrades` (#332,
    2026-07-18) — the source that replaces the retired `get_fmp_analyst_ratings` (that read
    `Ticker.recommendations`, an AGGREGATE count table with no dates; see the removal note
    above). Each event: `{"date": date, "to_grade": str, "action": str}` — `action` is
    yfinance's own direction tag ('up' / 'down' / 'init' / 'main' / 'reit', etc.).

    Returns `[]` when the ticker genuinely has no events on file, `None` on a fetch failure —
    the two are semantically DIFFERENT to the caller (a confirmed empty history vs "we don't
    know"), mirroring the #332 backtest probe's own `fetch_upgrade_events` failure marker.
    Pure I/O — the AS-OF window filtering + "positive-direction" counting is a separate,
    pure, testable step (`setup_class_classifier.count_recent_upgrades`)."""
    try:
        import yfinance as yf
        loop = asyncio.get_event_loop()
        t = yf.Ticker(ticker)
        ud = await loop.run_in_executor(None, lambda: t.upgrades_downgrades)
        if ud is None or ud.empty:
            return []
        return [
            {
                "date": idx.date() if hasattr(idx, "date") else idx,
                "to_grade": str(row.get("ToGrade", "")),
                "action": str(row.get("Action", "")),
            }
            for idx, row in ud.iterrows()
        ]
    except Exception as e:
        logger.warning(f"yfinance upgrades_downgrades failed for {ticker}: {e}")
        return None


async def get_fmp_news(
    ticker: str,
    limit: int = 5,
    *,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
) -> list[dict]:
    """Stock news — historically called FMP `/stable/news/stock-latest`.

    2026-05-21: FMP news is paywalled on our plan (402). Stripped the FMP
    attempt entirely — was producing daily paywall warnings with no
    operator action available. The yfinance.news fallback (which was the
    de-facto behavior anyway) is what this function returns now.

    Naming kept as `get_fmp_news` for caller-compatibility (extract_earnings_metrics,
    backward-check scripts). The "FMP" label is now historical — implementation
    is purely yfinance.news.

    Live extraction has Polygon (date-windowed) + Alpaca News (Benzinga,
    date-windowed) as the primary sources. yfinance here adds marginal
    current-news coverage (~5 items per ticker). Historical backward
    checks should NOT rely on this function — it's current-time only.

    Date params (`from_date`/`to_date`) accepted for caller-compat but
    ignored. Future: if FMP plan is upgraded, restore the FMP call path
    (see git history pre-2026-05-21).
    """
    # FMP attempt removed 2026-05-21 — paywalled on current plan, was
    # producing daily 402 + Telegram noise with no operator action.
    # Restore the FMP try-block from git history if plan is ever upgraded.
    try:
        import yfinance as yf
        loop = asyncio.get_event_loop()
        t = yf.Ticker(ticker)
        news = await loop.run_in_executor(None, lambda: t.news)
        if not news:
            return []
        return [{"title": n.get("content", {}).get("title", ""),
                 "text":  n.get("content", {}).get("summary", "")}
                for n in news[:limit]]
    except Exception as e:
        logger.warning(f"yfinance news failed for {ticker}: {e}")
        return []


async def get_alpaca_news(
    ticker: str,
    *,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    lookback_days: int = 7,
    limit: int = 20,
    include_content: bool = False,
) -> list[dict]:
    """Stock news via Alpaca News API (`alpaca.data.historical.news.NewsClient`).

    Free with any Alpaca account; Benzinga-sourced content including
    press releases, analyst notes, and aggregator stories. Supports
    historical date ranges (start/end) so this is suitable for both
    live extraction and historical re-validation / backtest.

    Returns list of {title, summary, content, author, source, url, created_at}
    dicts. Empty list on any failure — never raises.
    """
    try:
        from alpaca.data.historical.news import NewsClient
        from alpaca.data.requests import NewsRequest
        from datetime import timezone as _tz
    except ImportError as e:
        logger.warning(f"alpaca-py NewsClient import failed: {e}")
        return []

    api_key = os.environ.get("ALPACA_PAPER_API_KEY") or os.environ.get("ALPACA_API_KEY", "")
    secret = os.environ.get("ALPACA_PAPER_SECRET_KEY") or os.environ.get("ALPACA_SECRET_KEY", "")
    if not api_key or not secret:
        logger.warning("Alpaca credentials not set; skipping Alpaca News")
        return []

    end = to_date or et_today()
    start = from_date or (end - timedelta(days=lookback_days))
    start_dt = datetime(start.year, start.month, start.day, tzinfo=_tz.utc)
    end_dt = datetime(end.year, end.month, end.day, 23, 59, 59, tzinfo=_tz.utc)

    try:
        client = NewsClient(api_key=api_key, secret_key=secret)
        # include_content=True pulls the full Benzinga article body (otherwise only
        # headline + summary). #344: the EP grade path was silently discarding PR
        # bodies — fuller corpus for catalyst grading. Default off for other callers.
        req = NewsRequest(
            symbols=ticker,
            start=start_dt,
            end=end_dt,
            limit=limit,
            include_content=include_content,
        )
        loop = asyncio.get_event_loop()
        resp = await loop.run_in_executor(None, lambda: client.get_news(req))
        items = resp.dict().get("news", []) if hasattr(resp, "dict") else resp.model_dump().get("news", [])
        out = []
        for n in items[:limit]:
            out.append({
                "title": n.get("headline", "") or "",
                "summary": n.get("summary", "") or "",
                "content": n.get("content", "") or "",
                "author": n.get("author", "") or "",
                "source": n.get("source", "") or "",
                "url": n.get("url", "") or "",
                # symbols tagged on the item — used by is_primary_subject_news()
                # to reject multi-tag bleed + roundups (#210 Wave A relevance filter)
                # and by Wave B source-provenance.
                "symbols": list(n.get("symbols", []) or []),
                "created_at": n.get("created_at", "").isoformat() if hasattr(n.get("created_at", ""), "isoformat") else str(n.get("created_at", "")),
            })
        return out
    except Exception as e:
        logger.warning(f"Alpaca News failed for {ticker} ({start}..{end}): {e}")
        return []


# Roundup / basket headlines that name many tickers and are never "about" one
# stock — the #88/#90 multi-ticker contamination class (e.g. "12 IT Stocks
# Moving", "Stocks To Watch", "Midday Movers"). Rejected before any item enters
# the grounded catalyst corpus (#210 Wave A).
_ROUNDUP_RE = re.compile(
    r"\b\d+\s+[\w\s]{0,30}?\b(stocks|stories|movers|things|tickers|names|charts|trades|picks)\b"
    r"|\bstocks?\s+(to\s+watch|to\s+buy|moving|on\s+the\s+move|in\s+focus|in\s+play)\b"
    r"|\b(midday|premarket|pre-market|after-hours|market)\s+(movers|wrap|update|roundup|recap)\b"
    r"|\bthings\s+to\s+know\b|\bwhat\s+to\s+watch\b|\bmovers\s+(&|and)\s+shakers\b",
    re.IGNORECASE,
)

# Generic/legal name tokens skipped when matching a company's lead token, so we
# don't match on "Inc"/"Group"/"Holdings". Module-scope (mirrors _ROUNDUP_RE) —
# is_primary_subject_news runs per-item per-ticker across the whole EP scan.
# NB: theme_axis_shadow._CORPORATE_SUFFIX_TOKENS/_AMBIGUOUS_SINGLE_TOKENS cover
# the same corporate-token concept for a DIFFERENT rule (name normalization) —
# kept separate deliberately (this set feeds the LIVE is_primary_subject_news
# filter). Adding a token either place → check the sibling (d2-review G2).
_GENERIC_NAME_TOKENS = frozenset({
    "THE", "INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY",
    "GROUP", "HOLDINGS", "HOLDING", "LTD", "LIMITED", "PLC", "SA", "NV",
    "AG", "TECHNOLOGIES", "TECHNOLOGY", "INTERNATIONAL", "SYSTEMS",
})


def is_primary_subject_news(item: dict, ticker: str, company_name: str = "") -> bool:
    """True if a news item is primarily ABOUT `ticker`, not a multi-tag bleed.

    Guards the grounded catalyst corpus (#210 Wave A) against the #88/#90
    contamination class: Alpaca/Benzinga returns items co-tagged with the
    query ticker even when the article's real subject is a sibling (e.g. an
    SMCI "falling 11%" headline co-tagged GRRR) or a basket roundup ("12 IT
    Stocks Moving"). Errs toward PRECISION — when in doubt, drop — because the
    grade reasons on grounded_text and an off-subject headline confabulates it.

    Keep when, AND the title is not a roundup:
      - the ticker appears as a standalone token in the title, OR
      - the company's lead name-token appears in the title, OR
      - the item is single-symbol-tagged (a clean per-ticker PR).
    """
    title = (item.get("title") or "")
    if not title:
        return False
    if _ROUNDUP_RE.search(title):
        return False

    tk = (ticker or "").strip().upper()
    if tk and re.search(rf"\b{re.escape(tk)}\b", title.upper()):
        return True

    # Company lead token (e.g. "Gorilla" from "Gorilla Technology Group, Inc.").
    # Skip generic/legal tokens so we don't match on "Inc"/"Group"/"Holdings".
    for tok in re.split(r"[^A-Za-z]+", company_name or ""):
        if len(tok) >= 4 and tok.upper() not in _GENERIC_NAME_TOKENS:
            if re.search(rf"\b{re.escape(tok)}\b", title, re.IGNORECASE):
                return True
            break  # only test the lead token — avoids matching trailing generics

    syms = item.get("symbols") or []
    if len(syms) == 1 and tk and str(syms[0]).upper() == tk:
        return True

    return False


async def get_polygon_news(
    ticker: str,
    *,
    lookback_days: int = 7,
    limit: int = 20,
    on_or_before: Optional[date] = None,
) -> list[dict]:
    """Recent news headlines via Polygon /v2/reference/news.

    Free coverage backstop for catalyst lookup when Perplexity hedges.
    Returns list of {title, description, published_utc, publisher} dicts.
    Empty list on any failure — never raises.
    """
    try:
        end = on_or_before or et_today()
        start = end - timedelta(days=lookback_days)
        params = {
            "ticker": ticker,
            "published_utc.gte": start.isoformat(),
            "published_utc.lte": end.isoformat(),
            "limit": limit,
            "order": "desc",
            "sort": "published_utc",
        }
        data = await _polygon_get("/v2/reference/news", params)
        # `tickers` and `insights` (per-ticker sentiment_reasoning) are the
        # load-bearing fields for the M&A filter's multi-ticker-tag-bleed fix
        # (#88 2026-05-23). Previously dropped these; QBTS/RGTI got M&A-
        # filtered off a Motley Fool sector roundup tagged with their symbols
        # but only insighted on IONQ. See ma_filter.polygon_news_has_mna_headline.
        return [
            {
                "title": r.get("title", ""),
                "description": r.get("description", ""),
                "published_utc": r.get("published_utc", ""),
                "publisher": (r.get("publisher") or {}).get("name", ""),
                "tickers": r.get("tickers") or [],
                "insights": r.get("insights") or [],
            }
            for r in data.get("results", [])
        ]
    except Exception as e:
        logger.warning(f"Polygon news fetch failed for {ticker}: {e}")
        return []


# ── SEC EDGAR (catalyst sourcing, #187) ──────────────────────────────────────
# Free/public. Uses the near-real-time submissions endpoint (NOT the laggy efts
# full-text index). B0 (2026-06-04) confirmed an 8-K is retrievable within ~2 min
# of acceptance; RUM's $270M GPU-cloud deal 8-K was on EDGAR at 5:04am ET — 4.5h
# before the 9:40 scan — but we never queried it. SEC requires a descriptive UA.
_SEC_UA = {
    "User-Agent": os.environ.get("SEC_USER_AGENT", "Apollo Research lastone99@gmail.com"),
    "Accept-Encoding": "gzip, deflate",
}
_sec_cik_map: Optional[dict[str, str]] = None
_sec_cik_lock = asyncio.Semaphore(1)


def _strip_html(html: str) -> str:
    """Crude HTML→text for SEC filing docs (no bs4 dependency)."""
    txt = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html)
    txt = re.sub(r"(?s)<[^>]+>", " ", txt)
    txt = txt.replace("&#160;", " ").replace("&nbsp;", " ").replace("&amp;", "&")
    return re.sub(r"\s+", " ", txt).strip()


async def _sec_cik_for(client: httpx.AsyncClient, ticker: str) -> Optional[str]:
    """Map ticker → zero-padded CIK via SEC company_tickers.json (cached process-wide)."""
    global _sec_cik_map
    async with _sec_cik_lock:
        if _sec_cik_map is None:
            r = await client.get("https://www.sec.gov/files/company_tickers.json")
            r.raise_for_status()
            _sec_cik_map = {
                str(row["ticker"]).upper(): str(row["cik_str"]).zfill(10)
                for row in r.json().values()
            }
    return _sec_cik_map.get(ticker.upper())


# Forms whose PRIMARY document is only a cover wrapper — the substance is in an
# EX-99 exhibit (#208). 6-K = foreign private issuer current report (SE/BABA
# earnings, deals): the cover is ~1.5k chars of boilerplate, the press release is
# a 200k+ char EX-99.1. 8-K is NOT here — its body is in the primary doc.
_SEC_COVER_FORMS = ("6-K",)

# 8-K items whose disclosure substance is typically carried in an EX-99.1 press
# release rather than the (often thin/pointer) primary doc (#210 Wave D): 2.02
# results, 7.01 Reg-FD, 8.01 other events. Item 1.01 (material agreement, the RUM
# GPU-deal class) keeps its terms in the PRIMARY body — so for 8-K we CONCATENATE
# the exhibit, never replace (unlike the 6-K cover, which is pure boilerplate).
_SEC_8K_EXHIBIT_ITEMS = ("2.02", "7.01", "8.01")
_SEC_THIN_PRIMARY_CHARS = 600  # below this the primary is a pointer; pull EX-99 too


async def _sec_exhibit_url(
    client: httpx.AsyncClient, cik: str, acc_no: str, primary: str
) -> Optional[str]:
    """For cover-style filings (6-K), find the EX-99 press-release exhibit URL via
    the filing index.json. Prefers an ex99* document; falls back to the largest
    non-primary .htm. Returns None on any failure (caller keeps the cover text)."""
    try:
        idx = (await client.get(
            f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc_no}/index.json"
        )).json()
        cands: list[tuple] = []
        for it in idx.get("directory", {}).get("item", []):
            name = it.get("name") or ""
            low = name.lower()
            if not low.endswith((".htm", ".html")):
                continue
            # Skip the cover, the EDGAR index pages, and iXBRL R-render files.
            if name == primary or "index" in low or re.match(r"r\d+\.htm", low):
                continue
            try:
                size = int(it.get("size") or 0)
            except (ValueError, TypeError):
                size = 0
            # EX-99 (press release) wins; otherwise rank by size (largest body).
            is_ex99 = "ex99" in low or "ex-99" in low or "dex99" in low
            cands.append(((0 if is_ex99 else 1, -size), name))
        if not cands:
            return None
        cands.sort()
        best = cands[0][1]
        return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc_no}/{best}"
    except Exception as e:
        logger.debug(f"SEC exhibit lookup failed for {cik}/{acc_no}: {e}")
        return None


async def get_sec_recent_filings(
    ticker: str,
    *,
    forms: tuple[str, ...] = ("8-K",),
    lookback_days: int = 4,
    max_filings: int = 2,
    want_text: bool = True,
) -> list[dict]:
    """Recent SEC filings (default 8-K) for `ticker`, newest first, via the
    near-real-time submissions endpoint. Returns list of
    {form, filed, accepted, items, url, text}. Empty list on ANY failure — never
    raises, so it can't slow or break the EP scan (#187 catalyst sourcing).
    The 8-K disclosure body is in the PRIMARY doc (after the iXBRL cover header).
    For 6-K (foreign issuers, #208) the primary is only a cover — `text` is pulled
    from the EX-99 exhibit and `url` points at it."""
    try:
        async with httpx.AsyncClient(timeout=10, headers=_SEC_UA, follow_redirects=True) as client:
            cik = await _sec_cik_for(client, ticker)
            if not cik:
                return []
            sub = (await client.get(f"https://data.sec.gov/submissions/CIK{cik}.json")).json()
            recent = sub["filings"]["recent"]
            n = len(recent["form"])
            acc = recent.get("acceptanceDateTime", [""] * n)
            items = recent.get("items", [""] * n)
            cutoff = (et_today() - timedelta(days=lookback_days)).isoformat()
            out: list[dict] = []
            for i, form in enumerate(recent["form"]):
                if not any(form.startswith(f) for f in forms):
                    continue
                if recent["filingDate"][i] < cutoff:
                    continue
                acc_no = recent["accessionNumber"][i].replace("-", "")
                primary = recent["primaryDocument"][i]
                url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc_no}/{primary}"
                # 6-K substance lives in an EX-99 exhibit, not the cover (#208).
                is_cover_form = any(form.startswith(f) for f in _SEC_COVER_FORMS)
                if is_cover_form:
                    ex_url = await _sec_exhibit_url(client, cik, acc_no, primary)
                    if ex_url:
                        url = ex_url  # point at the press release, not the cover
                rec = {
                    "form": form,
                    "filed": recent["filingDate"][i],
                    "accepted": acc[i],
                    "items": items[i],
                    "url": url,
                }
                if want_text:
                    try:
                        rec["text"] = _strip_html((await client.get(url)).text)[:4000]
                    except Exception as e:
                        logger.debug(f"SEC filing text fetch failed for {ticker} {url}: {e}")
                        rec["text"] = ""
                    # 8-K (#210 Wave D): the primary doc is often a thin pointer; the
                    # results/PR substance (item 2.02/7.01/8.01) lives in EX-99.1.
                    # CONCATENATE it (item 1.01 deal terms stay in the primary, so we
                    # never replace). Bounded: one extra exhibit GET, uncached path.
                    if form.startswith("8-K") and not is_cover_form:
                        item_str = items[i] or ""
                        if (len(rec["text"].strip()) < _SEC_THIN_PRIMARY_CHARS
                                or any(it in item_str for it in _SEC_8K_EXHIBIT_ITEMS)):
                            try:
                                ex_url = await _sec_exhibit_url(client, cik, acc_no, primary)
                                if ex_url and ex_url != url:
                                    ex_text = _strip_html((await client.get(ex_url)).text)
                                    if ex_text.strip():
                                        rec["text"] = (
                                            (rec["text"] + "\n\n[EX-99] " + ex_text).strip()
                                        )[:6000]
                                        rec["exhibit_url"] = ex_url
                            except Exception as e:
                                logger.debug(f"8-K exhibit concat failed for {ticker}: {e}")
                out.append(rec)
                if len(out) >= max_filings:
                    break
            return out
    except Exception as e:
        logger.warning(f"SEC filings fetch failed for {ticker}: {e}")
        return []


def _extract_snapshot_price(snap: dict) -> float | None:
    """Latest price from a Polygon /v2/snapshot ticker entry, pre-market-aware fallback:
    `min.c` (latest minute-bar close — updates pre-market) → `lastTrade.p` → `day.o`."""
    return (
        snap.get("min", {}).get("c")
        or snap.get("lastTrade", {}).get("p")
        or snap.get("day", {}).get("o")
    )


async def get_premarket_snapshot() -> dict[str, float]:
    """
    Pre-market price snapshot for SPY and QQQ via Polygon.
    Returns overnight % change keyed as spy_pct and qqq_pct.

    Uses Polygon /v2/snapshot (not yfinance — yfinance is unreliable pre-market):
      - prevDay.c  = confirmed 4 PM regular-session close (reliable reference)
      - min.c      = latest minute bar close (updates in pre-market)

    Fails gracefully — returns empty dict on any error.
    """
    try:
        data = await _polygon_get(
            "/v2/snapshot/locale/us/markets/stocks/tickers",
            {"tickers": "SPY,QQQ"},
        )
        snaps = {t["ticker"]: t for t in data.get("tickers", []) if "ticker" in t}
        result = {}
        for ticker, key in (("SPY", "spy_pct"), ("QQQ", "qqq_pct")):
            snap = snaps.get(ticker, {})
            prev = snap.get("prevDay", {}).get("c")
            current = _extract_snapshot_price(snap)
            if prev and current and prev != 0:
                pct = (current - prev) / prev * 100
                result[key] = pct
                logger.debug(f"Premarket snapshot {ticker}: current={current:.2f} prevDay.c={prev:.2f} → {pct:+.2f}%")
        return result
    except Exception as e:
        logger.warning(f"Premarket snapshot failed: {e}")
        return {}


async def get_premarket_prices(tickers: list[str]) -> dict[str, float]:
    """Latest available PRE-MARKET price per ticker via Polygon /v2/snapshot.

    Reads `min.c` (latest minute-bar close — updates in pre-market) → `lastTrade.p`
    → `day.o`, same precedence as `get_premarket_snapshot` (yfinance/Alpaca are
    unreliable pre-market). For the 9:00 ET gap-risk scan (ADR 0023 Card 5). Fails
    graceful — returns a partial/empty dict, never raises."""
    tickers = [t for t in (tickers or []) if t]
    if not tickers:
        return {}
    try:
        data = await _polygon_get(
            "/v2/snapshot/locale/us/markets/stocks/tickers",
            {"tickers": ",".join(sorted(set(tickers)))},
        )
        out: dict[str, float] = {}
        for snap in data.get("tickers", []):
            t = snap.get("ticker")
            if not t:
                continue
            px = _extract_snapshot_price(snap)
            if px:
                out[t] = float(px)
        return out
    except Exception as e:
        logger.warning(f"Premarket prices fetch failed ({len(tickers)} tickers): {e}")
        return {}


async def get_overnight_snapshot(watchlist: list[dict]) -> list[dict]:
    """
    Fetch overnight price changes for all watchlist instruments via yfinance.
    Returns list of dicts with symbol, name, pct_change, price, threshold, triggered.
    """
    if not watchlist:
        return []
    try:
        import yfinance as yf
        loop = asyncio.get_event_loop()

        def _fetch() -> list[dict]:
            results = []
            for item in watchlist:
                symbol = item["symbol"]
                try:
                    fi = yf.Ticker(symbol).fast_info
                    price = getattr(fi, "last_price", None)
                    prev = getattr(fi, "previous_close", None)
                    if price is not None and prev is not None and prev != 0:
                        pct = (price - prev) / prev * 100
                        threshold = item.get("threshold_pct", 0.5)
                        results.append({
                            "symbol": symbol,
                            "name": item.get("display_name", symbol),
                            "price": round(price, 2),
                            "pct_change": round(pct, 2),
                            "threshold": threshold,
                            "category": item.get("category", "other"),
                            "triggered": abs(pct) >= threshold,
                        })
                except Exception as e:
                    logger.debug(f"Overnight snapshot: {symbol} fetch failed: {e}")
            return results

        return await asyncio.wait_for(loop.run_in_executor(None, _fetch), timeout=30)
    except asyncio.TimeoutError:
        logger.warning("Overnight snapshot timed out after 30s — skipping")
        return []
    except Exception as e:
        logger.warning(f"Overnight snapshot failed: {e}")
        return []


_PERPLEXITY_SYSTEM_DEFAULT = (
    "You are a financial market analyst. Give direct, specific answers "
    "about current market catalysts. "
    "Never include citation numbers like [1] or [2]. "
    "Never say 'search results show' or 'I cannot find'. "
    "Plain text only — no markdown, no bullets."
)


# ── Perplexity Agent API (#603, operator-directed 2026-08-27) ────────────────────────────
# The old /chat/completions endpoint is sunset on 2026-09-27 ("Sonar Chat Completions is now
# Agent API. Sonar will be supported until September 27, 2026"). It fails OPEN here, so the
# lapse would have been SILENT — the catalyst second opinion and the brief's overnight section
# would just stop appearing.
#
# 🔒 NO MODEL STRING ANYWHERE, BY DESIGN (operator: "make sure when we migrate we make it
# future proof, auto updates without needing to manual update or hardcode anywhere"). The Agent
# API takes a PRESET — a capability tier — and routes to whatever model is currently best for
# it; the probe on 2026-08-27 came back on `openai/gpt-5.6-luna` without us naming anything.
# The old code pinned "sonar-pro" as a raw literal at four sites, invisible to
# preflight_model_registry, which is exactly the rot the 2026-07-30 model-pinning ruling
# forbids. A preset is a stable tier name, so there is nothing left to hand-update.
_PPLX_AGENT_URL = "https://api.perplexity.ai/v1/agent"
_PPLX_PRESET = "fast"          # capability tier, NOT a model — see above
_PPLX_HEALTH_PRESET = "fast"


def _pplx_answer_text(data: "dict | None") -> str:
    """Pull the answer out of an Agent API response. Returns "" on any shape surprise.

    ⚠ FIND THE MESSAGE BY TYPE, NEVER BY INDEX. `output` holds one item per search round
    followed by the message — the 2026-08-27 probes returned it at index 1 on one call and
    index 2 on the next, so an index would be a latent, intermittent blanking bug.
    """
    try:
        for item in (data or {}).get("output") or []:
            if item.get("type") == "message":
                for part in item.get("content") or []:
                    if part.get("text"):
                        return part["text"]
    except (AttributeError, TypeError):
        pass
    return ""


async def check_perplexity_health() -> tuple[bool, int, str]:
    """
    Probe Perplexity with a minimal call to verify the API key and credit balance.
    Returns (ok, status_code, error_message).

    - (True, 200, ""): API is healthy — engine may proceed
    - (False, 401, "..."): Invalid API key or no credits — HARD ABORT required
    - (False, 402, "..."): Payment required / credits exhausted — HARD ABORT required
    - (True, 0, ""): Network/transient error — treat as OK (don't abort for flakiness)
    """
    api_key = os.environ.get("PERPLEXITY_API_KEY")
    if not api_key:
        return False, 0, "PERPLEXITY_API_KEY env var not set"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                _PPLX_AGENT_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "preset": _PPLX_HEALTH_PRESET,
                    "input": "ping",
                    # ⚠ No web_search tool CONFIGURED — but that does not mean no search:
                    # measured 2026-08-27, a preset request searches anyway (~$0.0025 of
                    # tool cost) whether `tools` is omitted or sent empty. The ping still
                    # does its job (endpoint + key + 401/402 detection); it just is not free.
                    # registry: truncation BY DESIGN on this liveness ping
                    "max_output_tokens": _ceiling_max_tokens("perplexity_health"),
                },
            )
            if r.status_code in (401, 402):
                return False, r.status_code, r.text[:300]
            try:  # #377 cost meter — additive, never alters the health verdict.
                from agents.market_intelligence.spend_tracker import log_perplexity_call
                _j = {}
                try:
                    _j = r.json() or {}
                except Exception as e:
                    logger.debug(f"Perplexity health usage parse failed: {e}")
                await log_perplexity_call(caller="perplexity_health", response=_j)
            except Exception as e:
                logger.debug(f"Perplexity health cost-meter log failed: {e}")
            return True, r.status_code, ""
    except Exception as e:
        # Network errors, timeouts, DNS — treat as transient, don't abort
        logger.warning(f"Perplexity health probe network error (non-fatal): {e}")
        return True, 0, ""


# Disclaimer markers that indicate Perplexity returned "no info found" rather
# than actual ticker-specific catalyst content. When these appear in the lead
# of a Perplexity response, the rest of the text is unrelated filler (often
# a "nearest match" stock or industry chatter) that should NOT be fed to
# downstream keyword scanners. See review
# `perplexity_hallucination_keyword_leak` — 11 mna_filter_fired FPs in 90d
# caused by disclaimer text matching M&A keywords on unrelated companies.
_PERPLEXITY_DISCLAIMER_MARKERS: tuple[str, ...] = (
    "no recent catalysts found",
    "no direct catalyst",
    "no specific news",
    "no direct information",
    "nearest match",
    "closest match",
    "i don't have information",
    "i dont have information",
    "no information about",
    "search results reference",
    "search results focus on",
)


def strip_perplexity_disclaimer(text: str | None) -> tuple[str, bool]:
    """Detect Perplexity 'no info found' disclaimer patterns in the LEAD of
    a response. Returns (clean_text, is_disclaimer).

    Conservative — only flags when a marker appears in the first 200 chars,
    not when it appears mid-content as a legitimate quote. Used by every
    detector that feeds Perplexity output to keyword scanners; downstream
    callers should treat the catalyst text as unusable when is_disclaimer=True.
    """
    if not text:
        return ("", False)
    lead = text[:200].lower()
    for marker in _PERPLEXITY_DISCLAIMER_MARKERS:
        if marker in lead:
            return (text, True)
    return (text, False)


# ── Perplexity same-run dedupe (#543 cost control, 2026-08-07) ──────────────────────────
#
# `perplexity_news_search` is the single largest line on the bill: 371 calls / $5.08 over the
# 7 days to 08-07, 22.7% of ALL LLM spend, on a day the operator said *"spend increase is
# concerning, it keeps going up"*. Almost all of it is the per-request SEARCH FEE, not tokens —
# so the lever is CALL COUNT, and only call count.
#
# Eleven call sites funnel through here and several ask the IDENTICAL question about the same
# ticker inside one run: `ep_detector` asks "What caused {ticker} stock to gap up?" from two
# separate paths (the enrichment fetch and the gap-cause fetch) with the same recency. Every
# one of those was a second $0.006 request for an answer we already had seconds earlier.
#
# So: an in-process TTL memo on the EXACT (query, recency, system_prompt) triple. Deliberately
# narrow — different phrasings are genuinely different questions and are NOT collapsed; this
# only kills the literal repeat.
#
# ⚠ FAILURES ARE NEVER CACHED. That is the #543 lesson from the same week: the catalyst
# extractor persisted a failed extraction and every later scan served the failure back, so a
# transient error became a sticky one and the first fix was inert. An empty/failed search must
# retry.
#
# TTL is short by design: news is the one thing that must not go stale. 15 minutes covers a
# single scan chain and nothing more.
_PPLX_CACHE_TTL_S = 900
_PPLX_CACHE_MAX = 256
_PPLX_CACHE: dict[tuple, tuple[float, str]] = {}

# Fix-2b (2026-08-12) — 429 bounded-retry backoff (see search_news_perplexity).
# Default used when Perplexity omits `Retry-After`; max caps a huge/malformed
# header so a rate-limit response can never stall an interactive call long.
# The cap applies BEFORE jitter (+0-50%, decorrelates concurrent retries), so
# the true worst case is MAX_S * 1.5.
_PPLX_429_BACKOFF_DEFAULT_S = 2.0
_PPLX_429_BACKOFF_MAX_S = 5.0


def pplx_429_wait_s(exc: BaseException) -> float | None:
    """Seconds to wait before ONE retry of a Perplexity 429, or None if `exc` is not a 429.

    Lifted out of `search_news_perplexity`'s loop on 2026-09-21 so the OTHER Perplexity call
    site can use the same rule instead of growing a second copy. It had no second user for six
    weeks, and that is exactly the bug: `ep_detector._validate_catalyst_perplexity` had no retry
    at all, so a transient provider blip that the news path absorbed silently paged the operator
    from the catalyst path. Both now share this.

    Honors `Retry-After`, falls back to a short fixed backoff, caps it so an interactive call
    never stalls long, then adds +0-50% jitter: concurrent callers hit by the SAME burst would
    otherwise read the identical Retry-After and retry in lockstep, re-tripping the limit that
    just rejected them.
    """
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status != 429:
        return None
    wait = _PPLX_429_BACKOFF_DEFAULT_S
    try:
        wait = float(exc.response.headers.get("Retry-After", wait))
    except (TypeError, ValueError, AttributeError):
        pass
    wait = min(max(wait, 0.0), _PPLX_429_BACKOFF_MAX_S)
    return wait * random.uniform(1.0, 1.5)


def _pplx_cache_get(key: tuple) -> str | None:
    """Live entry, or None. Prunes on read so the dict cannot grow without bound."""
    hit = _PPLX_CACHE.get(key)
    if hit is None:
        return None
    stamped, answer = hit
    if time.monotonic() - stamped > _PPLX_CACHE_TTL_S:
        _PPLX_CACHE.pop(key, None)
        return None
    return answer


def _pplx_cache_put(key: tuple, answer: str) -> None:
    """Store a SUCCESSFUL answer only — an empty string is a failure here, never a result."""
    if not answer:
        return
    if len(_PPLX_CACHE) >= _PPLX_CACHE_MAX:
        # The TTL is fixed, so the oldest entry is always the one closest to (or past) expiry —
        # evicting it IS the expired-sweep, without a second pass over the dict.
        _PPLX_CACHE.pop(min(_PPLX_CACHE, key=lambda k: _PPLX_CACHE[k][0]), None)
    _PPLX_CACHE[key] = (time.monotonic(), answer)


class NewsAnswer(str):
    """The synthesized answer, carrying WHETHER THE PROVIDER ACTUALLY ANSWERED.

    #680 (2026-09-21). #679 fixed the one call site where a Perplexity outage being recorded as
    a factual "no news" had already cost something — four themes demoted Mainstream -> Nascent on
    2026-09-04, and every member ticker's EP theme bonus with them. It fixed that site by adding
    an opt-in `raise_on_failure`, which left the DEFAULT still lying to the other ten callers:
    `""` is returned both when the provider said "there is no news" and when the provider never
    answered at all. Those are different facts and the caller could not tell them apart.

    This is a `str` SUBCLASS on purpose. Every existing call site keeps working byte-identically —
    it compares, slices, truncates, joins and falsifies exactly like the `str` it used to get, so
    nothing downstream had to change and no caller can be broken by the migration. The difference
    is that the information now EXISTS at all eleven sites instead of being destroyed at the
    boundary, and a site that cares reads `.provider_failed`.

    ⚠ Why not raise by default: `ep_detector.py:1221` is awaited inside a
    `gather(..., return_exceptions=True)` whose consumer re-raises the first exception, so a
    blanket default-flip would abort that whole enrichment step. Fail-open stays the default
    BEHAVIOUR; what changes is that failing open is no longer indistinguishable from a real
    negative finding. [[answer-the-ask-not-a-narrower-measurable-one]]
    """

    #: True when we never got an answer — no key, transport/HTTP failure, or an undecodable 200.
    #: False for a genuine answer, INCLUDING a genuine "there is no news about this" answer.
    provider_failed: bool = False
    #: Short machine-readable cause when `provider_failed` — for logs and audit rows, never copy.
    failure_reason: "str | None" = None

    def __new__(cls, value: str = "", *, provider_failed: bool = False,
                failure_reason: "str | None" = None) -> "NewsAnswer":
        self = super().__new__(cls, value)
        self.provider_failed = provider_failed
        self.failure_reason = failure_reason
        return self


async def search_news_perplexity(
    query: str, recency: str = "month", system_prompt: str | None = None,
    *, fresh: bool = False, raise_on_failure: bool = False,
) -> NewsAnswer:
    """Use Perplexity Sonar for news search. Returns a synthesized answer string.

    ⚠ The return is a `NewsAnswer` — a `str` that also says whether the provider ANSWERED.
    It behaves as a plain `str` everywhere; read `.provider_failed` when "no news" and "no
    answer" must be told apart. See the class docstring for why this is not an exception.

    recency: "day" | "week" | "month" | "year" — use "week" for EP catalysts.
    system_prompt: override the default system prompt for specialized callers.

    Fix-2a (2026-07-14): ONE bounded retry on TIMEOUT only. A single transient
    timeout here used to blank the morning-brief overnight summary (2026-07 CPI
    miss) and every catalyst cross-check for the run — fail-open "" with no
    second attempt. A fresh attempt is cheap insurance. Non-timeout failures
    keep the exact prior single-attempt path; if the retry also times out we
    fail open exactly as before (alert + return "").

    Fix-2b (2026-08-12): the same ONE bounded retry now also covers HTTP 429,
    honoring `Retry-After` when Perplexity sends it (+0-50% jitter, since
    concurrent callers hit by the same burst would otherwise read the
    identical Retry-After and retry in lockstep). Root cause confirmed from
    prod mi_audit_log (2026-08-11): 3 `api_failure_perplexity` 429s landed in
    the same millisecond at 17:10:36 ET, right after `theme_engine_funnel`
    logged 6 newly-discovered themes surviving discovery. `run_theme_engine`
    scores every survivor via `asyncio.gather(*[_score_new_theme(...) for
    raw in new_raw])` — unconditional per new theme, no refresh-day gate —
    and each call reaches `_news_check`'s `_SEARCH_SEM` (semaphore(5) in
    theme_engine.py), so 5 of the 6 fired at once. Total daily volume was low
    (36 calls that day, 183 the day before with zero 429s) — a concurrency
    burst, not over-use. Every other non-timeout failure (5xx, other 4xx,
    connect) keeps the exact prior single-attempt fail-open path.
    """
    api_key = os.environ.get("PERPLEXITY_API_KEY")
    if not api_key:
        return NewsAnswer(provider_failed=True, failure_reason="no_api_key")
    # Same-run dedupe: an identical question asked twice inside 15 minutes costs a second
    # $0.006 search fee for an answer we already hold. See the block above for why this is
    # narrow and why failures are never stored.
    # `fresh=True` opts OUT — for a HUMAN asking "what's happening with X right now". The TTL
    # was reasoned about for automated scan chains; serving a person 15-minute-old news when
    # they explicitly asked for current news is a staleness bug wearing a cost fix's clothes.
    _ck = (query, recency, system_prompt)
    _cached = None if fresh else _pplx_cache_get(_ck)
    if _cached is not None:
        logger.debug("perplexity search served from cache")
        return NewsAnswer(_cached)
    last_exc: Exception | None = None
    for attempt in (1, 2):
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.post(
                    _PPLX_AGENT_URL,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "preset": _PPLX_PRESET,
                        # `instructions` is the Agent API's system-prompt field; the
                        # question is the bare `input`.
                        "instructions": system_prompt or _PERPLEXITY_SYSTEM_DEFAULT,
                        "input": query,
                        # Recency moved INTO the web_search tool config — same
                        # "day"/"week"/"month" vocabulary the callers already pass, so no
                        # call site changes.
                        # 2026-09-04 FIX: `search_recency_filter` was sent as a direct
                        # sibling of `type` on the tool object. Perplexity's documented
                        # Agent API schema nests every search filter (search_recency_filter,
                        # search_domain_filter, search_after/before_date_filter, ...) under
                        # a `filters` sub-object on the web_search tool
                        # (docs.perplexity.ai/docs/agent-api/tools/web-search#filters) —
                        # confirmed against three separate pages of their current docs. The
                        # flat placement dates to the 2026-08-27 migration and is fixed here
                        # regardless. ⚠ NOT CONFIRMED: whether this specific shape is what
                        # produced the 3 `api_failure_perplexity` http_4xx rows on
                        # 2026-09-04 — the flat shape was accepted (200s, real cost rows) for
                        # the 8 days prior, the failing calls' response bodies were not
                        # captured, and no PERPLEXITY_API_KEY was available at diagnosis time
                        # to reproduce against the live API. Ship this fix on its own merit
                        # (it matches the documented contract either way); if a 400
                        # recurs post-fix, log_audit_event's detail column now also carries
                        # the response body (see llm_health.alert_api_failure, 2026-09-04),
                        # so the next one names its own cause.
                        "tools": [{"type": "web_search",
                                   "filters": {"search_recency_filter": recency}}],
                    },
                )
                r.raise_for_status()
                try:
                    _data = r.json()
                except ValueError as je:
                    # #603 DoD (3): a 200 that doesn't even decode as JSON never raises a
                    # classifiable provider-health exception — `classify_api_failure` treats
                    # a JSONDecodeError as a code bug, not a provider signal, and returns
                    # None (no alert). A vendor endpoint change (e.g. an HTML "moved" body
                    # served with a 200) would be silent here otherwise.
                    logger.warning(f"Perplexity response was not valid JSON: {je}")
                    from agents.market_intelligence.llm_health import alert_perplexity_invalid_json
                    await alert_perplexity_invalid_json(str(je))
                    return NewsAnswer(provider_failed=True, failure_reason="undecodable_200")
                try:  # #377 cost meter — additive, never alters the search result.
                    # Covers #186A + the ~11 indirect callers of this choke point.
                    from agents.market_intelligence.spend_tracker import log_perplexity_call
                    await log_perplexity_call(
                        caller="perplexity_news_search", response=_data,
                    )
                except Exception as e:
                    logger.debug(f"Perplexity news search cost-meter log failed: {e}")
                _answer = _pplx_answer_text(_data)
                # An empty answer is the pre-existing fail-open value, but it must not be
                # CACHED as if it were a result — that would serve the blank for 15 minutes.
                if _answer:
                    _pplx_cache_put(_ck, _answer)
                else:
                    # #603 DoD (3): a 200 with nothing extractable is the OTHER silent
                    # shape-anomaly case — no exception at all is raised here, so nothing
                    # upstream would ever alert on it. A legitimate "no info found" answer
                    # comes back as HEDGE TEXT (see strip_perplexity_disclaimer), not blank —
                    # a true "" is the response shape breaking, not the model having nothing
                    # to say.
                    from agents.market_intelligence.llm_health import alert_perplexity_empty_answer
                    await alert_perplexity_empty_answer()
                    # #680 (2026-09-21, review): this branch's OWN comment says a true "" is the
                    # response shape breaking — and it ALERTS on that — so returning it with
                    # `provider_failed=False` contradicted the code three lines above. It is the
                    # outage class the flag most needs to carry: a vendor changing its response
                    # shape produces no exception at all, so every other signal stays silent.
                    # The VALUE is unchanged ("" — fail-open exactly as before); only what we
                    # know about it changes. Sibling case `undecodable_200` was already flagged.
                    return NewsAnswer(provider_failed=True, failure_reason="empty_200")
                return NewsAnswer(_answer)
        except Exception as e:
            # Duck-typed timeout check (matches classify_api_failure): every
            # httpx timeout type ends in "Timeout"/"TimeoutException".
            if attempt == 1 and "Timeout" in type(e).__name__:
                logger.warning(f"Perplexity search timeout (attempt 1/2) — retrying once: {e}")
                continue
            # Fix-2b (2026-08-12): 429 (rate-limited) — a concurrent burst from a
            # caller (theme-engine new-theme scoring, up to 5 at once via
            # _SEARCH_SEM — see docstring) rather than daily over-use. One
            # bounded retry honoring `Retry-After` (fallback to a
            # short fixed backoff when absent/unparseable, capped so an
            # interactive `fresh=True` call never stalls long). Same bounded-
            # ONE-retry shape as the timeout path — never adds latency to a
            # healthy call, only to the rare one that got rate-limited.
            _wait = pplx_429_wait_s(e)        # None unless this is a 429
            if attempt == 1 and _wait is not None:
                logger.warning(f"Perplexity search rate-limited (429, attempt 1/2) — retrying in {_wait:.1f}s")
                await asyncio.sleep(_wait)
                continue
            last_exc = e
            break
    e = last_exc
    if e is None:  # defensive — loop always returns or sets last_exc
        return NewsAnswer(provider_failed=True, failure_reason="unknown")
    # #273: a 402/401 here is Perplexity CREDIT exhaustion — the #186A
    # catalyst cross-check (and every other Perplexity use) silently returns
    # "" and degrades. Alert it (terminal + actionable) before failing open.
    # #380/#370: a NON-credit failure here (5xx, timeout, connect, a non-
    # 401/402 4xx) is the silent-degradation class too — routed via the same
    # shared triage (credit check, then the #603 DoD-3 fixed-URL 404 special
    # case vs. the generic data-API guard). Contract is UNCHANGED: this only
    # alerts, then we still return "".
    from agents.market_intelligence.llm_health import triage_perplexity_exception
    await triage_perplexity_exception(
        e, credit_context="Perplexity news search", api_context="news search",
    )
    logger.warning(f"Perplexity search failed: {e}")
    # #679 (2026-09-21): DEFAULT IS UNCHANGED — return "" and let the caller fail open. ~12
    # production callers rely on that and none of them are touched.
    #
    # ⚠ WHY THE OPT-IN EXISTS, and it is not a style preference. Returning "" for BOTH "the
    # provider is down" and "there genuinely is no news" made a real safety guard UNREACHABLE.
    # `theme_engine._news_check` has an `except` arm that returns api_err=True precisely so the
    # caller can substitute a neutral news score of 15 instead of 0 — its comment reads "don't
    # penalize the theme with score=0". That arm had never once executed for a provider failure,
    # because the exception is swallowed HERE, one layer below it. So an outage was recorded as
    # the factual verdict "no catalysts found".
    #
    # MEASURED 2026-09-04: four themes were capped Mainstream -> Nascent 17-27ms after their own
    # Perplexity failure row, and THEME_BONUS_STAGES is ("Accelerating", "Mainstream") — so every
    # member ticker silently lost the EP theme-belonging bonus because a news API timed out.
    if raise_on_failure:
        raise e
    from agents.market_intelligence.llm_health import classify_api_failure
    return NewsAnswer(provider_failed=True,
                      failure_reason=(classify_api_failure(e) or type(e).__name__)[:40])


async def search_news_tavily(query: str) -> list[dict]:
    """Use Tavily for news search when available."""
    api_key = os.environ.get("TAVILY_API_KEY")
    if not api_key:
        return []
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(
                "https://api.tavily.com/search",
                json={"api_key": api_key, "query": query, "search_depth": "basic", "max_results": 5},
            )
            r.raise_for_status()
            return r.json().get("results", [])
    except Exception as e:
        logger.warning(f"Tavily search failed: {e}")
        return []
