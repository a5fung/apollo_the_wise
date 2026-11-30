#!/usr/bin/env python3
"""HTF buy-point variants, side by side - the offline score (2026-11-29). READ-ONLY.

Reads the recorded flag paths (`mi_htf_variant_path`, written nightly by
`agents/market_intelligence/htf_variant_recorder.py`) and scores every variant in
`htf_variant_scorer.REGISTRY` on the SAME recorded flags. No money, no order path, no write.
Owner doc: docs/setups/htf.md, section "Buy-point variants (no money)".

Run (inside the market-agent container, or anywhere DATABASE_URL reaches the DB):
    python scripts/htf_variant_scores.py                    # every recorded flag
    python scripts/htf_variant_scores.py --since 2026-12-01 # flags that began on or after a date
    python scripts/htf_variant_scores.py --only a_live,g_inside --trades
    python scripts/htf_variant_scores.py --json > scores.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.market_intelligence.htf_variant_scorer import REGISTRY, format_table, score_recorded_flags  # noqa: E402


def render(result: dict, *, trades: bool = False) -> str:
    out = [f"HTF buy-point variants - {result['n_flags']} recorded flag(s), first open night "
           f"{result['first_night']} .. {result['last_night']}, rows {result['status']}"
           + (f"; {result['truncated']} more flag(s) first seen part-way (already open before the recorder's first "
              f"night on them) - not scored" if result.get("truncated") else ""),
           f"(settled trades only; managed trades run up to {result['horizon']} sessions; 3R+ = trades of "
           f"{result['big_r']:.0f}R or more; day0 = stopped on the entry day)",
           ""]
    out += format_table(result)
    out.append("")
    for s in result["variants"]:
        out.append(f"{s['key']}: {s['note']}")
        out.append(f"    best {s['best_r'] if s['best_r'] is None else round(s['best_r'], 2)}"
                   f" | open marks {s['open']} ({s['open_mark_r']:+.2f}R) | stopped on the entry day {s['same_day_stops']}"
                   f" | buyout-pinned {s['pinned']}"
                   + ("" if not s["pinned"] or s["r_per_trade_ex_pinned"] is None else
                      f" (without them: {s['trades_ex_pinned']} trades, {s['r_per_trade_ex_pinned']:+.2f}R, "
                      f"{100 * s['pct_per_trade_ex_pinned']:+.1f}% per trade)")
                   + f" | {s['counts']}")
        if trades:
            for t in s["trade_rows"]:
                out.append(f"      {t['entry_date']} {t['ticker']:<6} {t['leg']:<10} fill {t['fill']:.2f} "
                           f"(minute {t['fill_minute']}) stop {t['stop']:.2f} ({100 * t['width_pct']:.1f}%) "
                           f"{t['status']:<18} {t['r']:+.2f}R {100 * t['pct']:+.1f}%"
                           + ("  (pinned)" if t["pinned"] else "") + ("" if t["mature"] else "  (open)"))
    return "\n".join(out)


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
    result = asyncio.run(score_recorded_flags(a.since, a.until, variants))
    print(json.dumps(result, default=str, indent=1) if a.json else render(result, trades=a.trades))
    return 0


if __name__ == "__main__":
    sys.exit(main())
