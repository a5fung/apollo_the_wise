"""Theme-only story fetch for gappers the EP trade filters reject (operator 2026-12-13).

WHY. The EP scan researches a name's story only after it clears the trade-entry filters. A
name rejected first — 60-day cooldown, gap floor at decision time, extension — never gets a
story, so nothing in the theme stack can tie it to a narrative. On 2026-12-03 (the NSA
post-quantum advisory) LSCC gapped 19%, was rejected on cooldown and carried no story; PANW, ZS
and ARQQ likewise (8 of the 25 same-day gappers). Finding + replay:
docs/analysis/cross_industry_theme_early_2026-12-13.md. SSoT: docs/architecture/theme_engine.md.

WHAT. On a night the narrative lane wrote at least one narrative, fetch the SAME question the
scan asks ("What caused X stock to gap up?") for today's rejected gappers (down to a 5% gap, below the
9% EP floor — CSCO 7.3% on 12-03) that have no stored story, and keep the answer in
`mi_theme_story_fetch`.

THEME-ONLY — touches no trading path:
  - READS mi_ep_scan_log / mi_ep_alerts / mi_stock_scores (SELECT only).
  - WRITES one table, `mi_theme_story_fetch`, which nothing under broker/, the EP scan, the
    scorer or the grade judge reads. No alert, score, grade, cooldown or universe row changes;
    the scored universe (and so the $5 floor) is a FILTER here, never widened.
  - Runs at EOD inside the nightly pull, after the narrative lane, error-wrapped.
⚠ NO READER YET. The story-backed membership step that would consume these rows failed its
replay on 2026-12-13 and was not shipped; the rows accrue so that step can be tested on real
stories. Nothing live changes because a row exists here.

SPEND. One news search per name, ~$0.011 (the 2026-08-27 probe figure in spend_tracker), logged
by the search function itself under caller `perplexity_news_search`. Capped at
STORY_FETCH_MAX_PER_NIGHT (40), so a night costs at most ~$0.44 (replay: 9-32 names a night). Set the cap to 0 to switch it off.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

# The trade-entry rejects that skip the story fetch (mi_ep_scan_log.reject_stage). A name the
# universe floor or the quality filter rejects is NOT here: those are universe rules, and this
# step must not reach below them.
STORY_FETCH_REJECT_STAGES = ("cooldown", "gap_floor", "extension")
# Per-night ceiling, largest gap first. Borrowed: theme_engine.LANE2_ROSTER_MAX (20), the
# lane's own bound on how many lines one night may carry. 0 disables the step.
STORY_FETCH_MAX_PER_NIGHT = 40
# Theme-only gap floor, BELOW the EP trade floor (operator 2026-12-13, CSCO): on the 12-03
# post-quantum advisory day CSCO gapped 7.3% and was cut at the 9% EP floor, so it never carried
# a story. A subtle-theme member rarely gaps like an EP. Names under the EP floor rank AFTER the
# trade rejects and then by RS, so a timeout drops the weakest first. ~25-40 such names a day
# (12-03/08/11 at >=5%); cost <= 40 x ~$0.011 = ~$0.44 a night.
THEME_STORY_MIN_GAP_PCT = 5.0
STORY_MAX_CHARS = 600          # the scan's own news_summary cap (ep_detector)
_FETCH_CONCURRENCY = 3         # below the 5-at-once burst that drew 429s on 2026-08-11
# The step sits in the nightly pull ahead of promotion and the evening themes message, and
# nothing reads its rows yet — so it may never hold the pull up. One overall budget; names
# still pending when it runs out are dropped for the night (counted as `timed_out`).
STORY_FETCH_TOTAL_TIMEOUT_S = 60.0
_SCORED_WITHIN_DAYS = 7        # "has an RS score" = a row inside the last week

_SCHEMA_ENSURED = False


def story_query(ticker: str) -> str:
    """The scan's own question, verbatim (ep_detector's uncached fetch) — one wording, so a
    theme story and a scan story for the same name are the same kind of text."""
    return f"What caused {ticker} stock to gap up? Latest catalyst and news."


def select_story_fetch_candidates(
    scan_rows: list[dict],
    *,
    min_gap_pct: float,
    scored: "set[str]",
    have_story: "set[str]",
    alerted: "set[str]",
    cap: int = STORY_FETCH_MAX_PER_NIGHT,
    ep_floor_pct: "float | None" = None,
    rs: "dict[str, float] | None" = None,
) -> list[dict]:
    """PURE. `scan_rows` = one dict per ticker for the day: {ticker, gap_pct (the day's max),
    stages (every reject_stage seen)}. Keeps a ticker when ALL hold:
      - its max recorded gap is >= `min_gap_pct` (the theme floor, below the EP floor);
      - at least one of its rejects is a trade-entry reject (STORY_FETCH_REJECT_STAGES);
      - it is in the scored universe (so nothing under the $5 floor);
      - it has no stored story today and did not alert (an alert carries its own evidence).
    Order: names at/over `ep_floor_pct` first (largest gap first), then names under it by RS
    (highest first, `rs` = {ticker: rs_composite}), at most `cap`. With `ep_floor_pct` None every
    name counts as over the floor (largest gap first)."""
    out = []
    for r in scan_rows or []:
        tk = str(r.get("ticker") or "").upper()
        gap = r.get("gap_pct")
        stages = {s for s in (r.get("stages") or []) if s}
        if not tk or gap is None or float(gap) < min_gap_pct:
            continue
        if not (stages & set(STORY_FETCH_REJECT_STAGES)):
            continue
        if tk not in scored or tk in have_story or tk in alerted:
            continue
        out.append({"ticker": tk, "gap_pct": float(gap),
                    "stages": sorted(stages & set(STORY_FETCH_REJECT_STAGES))})
    rs = rs if isinstance(rs, dict) else {}

    def _key(x: dict):
        under = ep_floor_pct is not None and x["gap_pct"] < float(ep_floor_pct)
        if under:
            return (1, -float(rs.get(x["ticker"]) or 0.0), -x["gap_pct"], x["ticker"])
        return (0, 0.0, -x["gap_pct"], x["ticker"])

    out.sort(key=_key)
    return out[:max(0, int(cap))]


async def _ensure_schema() -> None:
    global _SCHEMA_ENSURED
    if _SCHEMA_ENSURED:
        return
    from agents.market_intelligence.db import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS mi_theme_story_fetch (
                scan_date    DATE NOT NULL,
                ticker       TEXT NOT NULL,
                story        TEXT NOT NULL,
                gap_pct      DOUBLE PRECISION,
                reject_stage TEXT,
                fetched_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY (scan_date, ticker)
            )
        """)
    _SCHEMA_ENSURED = True


async def _read_day(scan_date: Any) -> tuple[list[dict], dict, set, set]:
    """SELECT-only reads for one day: (scan rows, scored {ticker: latest rs_composite},
    have_story, alerted)."""
    from agents.market_intelligence.db import _to_date, get_pool
    d = _to_date(scan_date)
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT ticker, MAX(gap_pct) AS gap_pct,
                   array_remove(array_agg(DISTINCT reject_stage), NULL) AS stages,
                   bool_or(catalyst_quality IS NOT NULL) AS graded
            FROM mi_ep_scan_log WHERE scan_date = $1 GROUP BY ticker
        """, d)
        scan_rows = [dict(r) for r in rows]
        tickers = [r["ticker"] for r in scan_rows]
        scored = {r["ticker"]: r["rs"] for r in await conn.fetch("""
            SELECT DISTINCT ON (ticker) ticker, rs_composite AS rs FROM mi_stock_scores
            WHERE ticker = ANY($1) AND score_date > $2::date - $3::int
            ORDER BY ticker, score_date DESC
        """, tickers, d, _SCORED_WITHIN_DAYS)}
        # "Already has a story" = the scan GRADED it on some tick today (a grade is only ever
        # produced after the story fetch), or this step already fetched it. Read off the scan
        # log on purpose: the catalyst shadow table has a one-reader wall
        # (tests/test_catalyst_tier_shadow.py) and this step stays outside it. A misread costs
        # at most one redundant search.
        have = {r["ticker"] for r in scan_rows if r.get("graded")}
        have |= {r["ticker"] for r in await conn.fetch(
            "SELECT ticker FROM mi_theme_story_fetch WHERE scan_date = $1", d)}
        alerted = {r["ticker"] for r in await conn.fetch(
            "SELECT DISTINCT ticker FROM mi_ep_alerts WHERE alert_date = $1", d)}
    return scan_rows, scored, have, alerted


async def get_theme_stories(scan_date: Any) -> dict[str, str]:
    """{ticker: story} fetched by this step for `scan_date`. Read-only; for the theme stack."""
    from agents.market_intelligence.db import _to_date, get_pool
    await _ensure_schema()
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT ticker, story FROM mi_theme_story_fetch WHERE scan_date = $1",
            _to_date(scan_date))
    return {r["ticker"]: r["story"] for r in rows}


async def run_theme_story_fetch(scan_date: Any, *, narratives_tonight: int) -> dict:
    """Fetch + store stories for tonight's rejected gappers. Runs only when the narrative lane
    wrote >= 1 narrative tonight (no narrative, no story to tie a name to — and no spend).
    Never raises: the nightly pull must not break on a theme-only step."""
    out = {"date": str(scan_date), "candidates": 0, "fetched": 0, "failed": 0, "empty": 0,
           "timed_out": 0, "skipped": None, "error": None}
    try:
        if STORY_FETCH_MAX_PER_NIGHT <= 0:
            out["skipped"] = "disabled"
            return out
        if not narratives_tonight:
            out["skipped"] = "no_narrative_tonight"
            return out
        from agents.market_intelligence.collector import search_news_perplexity
        from agents.market_intelligence.db import _to_date, get_pool, log_audit_event
        from agents.market_intelligence.ep_detector import MIN_GAP_PCT
        await _ensure_schema()
        scan_rows, scored, have, alerted = await _read_day(scan_date)
        cands = select_story_fetch_candidates(
            scan_rows, min_gap_pct=THEME_STORY_MIN_GAP_PCT, scored=set(scored),
            have_story=have, alerted=alerted, ep_floor_pct=MIN_GAP_PCT, rs=scored)
        out["candidates"] = len(cands)
        sem = asyncio.Semaphore(_FETCH_CONCURRENCY)

        async def _one(c: dict) -> tuple[dict, Any]:
            async with sem:
                return c, await search_news_perplexity(story_query(c["ticker"]), recency="week")

        tasks = [asyncio.ensure_future(_one(c)) for c in cands]
        results: list = []
        if tasks:
            done, pending = await asyncio.wait(tasks, timeout=STORY_FETCH_TOTAL_TIMEOUT_S)
            for t in pending:
                t.cancel()
            out["timed_out"] = len(pending)
            results = [t.exception() or t.result() for t in done]
        d = _to_date(scan_date)
        pool = await get_pool()
        async with pool.acquire() as conn:
            for res in results:
                if isinstance(res, BaseException):
                    out["failed"] += 1
                    continue
                c, answer = res
                if getattr(answer, "provider_failed", False):
                    out["failed"] += 1     # no answer is not "no news" — store nothing
                    continue
                text = " ".join(str(answer or "").split())[:STORY_MAX_CHARS]
                if not text:
                    out["empty"] += 1
                    continue
                await conn.execute("""
                    INSERT INTO mi_theme_story_fetch (scan_date, ticker, story, gap_pct, reject_stage)
                    VALUES ($1, $2, $3, $4, $5)
                    ON CONFLICT (scan_date, ticker) DO NOTHING
                """, d, c["ticker"], text, c["gap_pct"], ";".join(c["stages"]))
                out["fetched"] += 1
        await log_audit_event(
            "theme_story_fetch_ran",
            f"{out['date']}: {out['candidates']} rejected gapper(s) without a story -> "
            f"{out['fetched']} fetched, {out['failed']} no answer, {out['empty']} empty, "
            f"{out['timed_out']} dropped at the {STORY_FETCH_TOTAL_TIMEOUT_S:.0f}s budget",
            detail=json.dumps({**out, "tickers": [c["ticker"] for c in cands]}))
        return out
    except Exception as e:  # noqa: BLE001 — theme-only step; surfaced, never fatal
        logger.warning(f"theme story fetch failed (non-fatal): {e}", exc_info=True)
        out["error"] = str(e)[:200]
        try:
            from agents.market_intelligence.db import log_audit_event
            await log_audit_event("theme_story_fetch_failed", f"{out['date']}: {out['error']}")
        except Exception as _audit_err:
            logger.warning("theme_story_fetch_failed audit row NOT written: %s", _audit_err)
        return out
