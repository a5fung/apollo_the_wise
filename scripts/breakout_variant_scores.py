#!/usr/bin/env python3
"""Breakout rule variants, side by side - the offline score (2026-11-29). READ-ONLY.

Reads the recorded paths (`mi_breakout_variant_path`, written nightly by
`agents/market_intelligence/breakout_variant_recorder.py`) and scores every variant in
`breakout_variant_scorer.REGISTRY` on the SAME recorded days. No money, no order path, no write.
Owner doc: docs/setups/consolidation_breakout.md, section "Rule variants side by side".

Run (inside the market-agent container, or anywhere DATABASE_URL reaches the DB):
    python scripts/breakout_variant_scores.py                    # every recorded day
    python scripts/breakout_variant_scores.py --since 2026-12-01 # from a date
    python scripts/breakout_variant_scores.py --only a_live,b_top20 --trades
    python scripts/breakout_variant_scores.py --json > scores.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.market_intelligence.breakout_variant_scorer import REGISTRY, Book, format_table  # noqa: E402


def render(result: dict, *, trades: bool = False) -> str:
    out = [f"Breakout rule variants - {result['n_days']} recorded day(s) "
           f"{result['first_day']} .. {result['last_day']}, {result['rows']} list rows {result['status']}",
           f"(settled trades only; horizon {result['horizon']} sessions; big winner = {result['big_winner_r']:.0f}R or more)",
           ""]
    out += format_table(result)
    out.append("")
    for s in result["variants"]:
        out.append(f"{s['key']}: {s['note']}")
        out.append(f"    sized total R {s['total_r_sized']:+.2f} | best {s['best_r'] if s['best_r'] is None else round(s['best_r'], 2)}"
                   f" | open marks {s['open']} ({s['open_mark_r']:+.2f}R) | missed for no free slot {s['missed_by_slots']}"
                   f" | seated after a hold {s['seated_after_hold']} | marked at the horizon {s['closed_at_horizon']}"
                   f" | {s['counts']}")
        if trades:
            for t in s["trade_rows"]:
                out.append(f"      {t['break_date']} {t['ticker']:<6} rank {t['rank']} fill {t['fill']:.2f} stop {t['stop']:.2f} "
                           f"{t['status']:<12} {t['sessions_held']:>3} sessions  {t['r']:+.2f}R"
                           + ("" if t["mature"] else "  (open)")
                           + ("" if t.get("held_from_minute") is None
                              else f"  (held from minute {t['held_from_minute']}, seated minute {t['fill_minute']})"))
    return "\n".join(out)


async def _score(since: date, until: date, variants: tuple) -> dict:
    """One recorded day in memory at a time (`Book.add_day`)."""
    from agents.market_intelligence.db import bvp_get_break_dates, bvp_get_paths
    book = Book(variants)
    for d in await bvp_get_break_dates(since, until):
        book.add_day(d, await bvp_get_paths(d, d))
    return book.result()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since", type=date.fromisoformat, default=date(2026, 11, 1))
    ap.add_argument("--until", type=date.fromisoformat, default=date.max)
    ap.add_argument("--only", default="", help="comma-separated variant keys")
    ap.add_argument("--trades", action="store_true", help="list every trade")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    keys = [k for k in a.only.split(",") if k]
    variants = tuple(v for v in REGISTRY if not keys or v.key in keys)
    unknown = set(keys) - {v.key for v in REGISTRY}
    if unknown:
        print(f"unknown variant key(s): {sorted(unknown)}; known: {[v.key for v in REGISTRY]}", file=sys.stderr)
        return 2
    result = asyncio.run(_score(a.since, a.until, variants))
    print(json.dumps(result, default=str, indent=1) if a.json else render(result, trades=a.trades))
    return 0


if __name__ == "__main__":
    sys.exit(main())
