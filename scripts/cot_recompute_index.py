"""One-off: recompute the stored COT index rows of ONE report with the current code (2026-12-20 two-reports fix).

Why: report 2026-12-16 was indexed on 2026-12-18 by code that kept one report per week, so the Monday report
(2026-12-14) was missing from its lookback window. The nets of both reports are stored; only the index rows are wrong.

What it does: reads mi_cot_nets_weekly and that report's mi_cot_index_weekly rows, recomputes the index, and prints
before -> after for every market that changes. Without --write NOTHING is written. With --write it upserts that
report's changed mi_cot_index_weekly rows and adds one cot_index_recompute audit row. It never touches mi_cot_weeks
(known_from, message_sent_at), mi_cot_alerts, mi_cot_news_watch or Telegram, and it makes no network request.
Idempotent: a second run prints "nothing to change".

Usage (prod, the OPERATOR runs it, AFTER the market-agent deploy that carries the fix):
    docker exec apollo-market python -m scripts.cot_recompute_index 2026-12-16            # dry run
    docker exec apollo-market python -m scripts.cot_recompute_index 2026-12-16 --write
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import date

from agents.market_intelligence import cot_family as cf


def _fmt(r) -> str:
    if r is None:
        return "(no row)"
    g = lambda v: "  -" if v is None else f"{v:3d}"  # noqa: E731
    flag = f"set up {r['setup']}" if r["setup"] else f"close {r['close_setup']}" if r["close_setup"] else "-"
    return f"C{g(r['comm'])} L{g(r['lspec'])} S{g(r['sspec'])}  {flag}"


def render(res: dict) -> str:
    out = [f"report {res['report_date']}: {res['stored_markets']} stored markets, {res['recomputed_markets']} recomputed, "
           f"{len(res['changes'])} to change"]
    for c in res["changes"]:
        nets = "" if c["before"] is None or all(c["before"][k] == c["after"][k] for k in ("comm_net", "lspec_net", "sspec_net")) \
            else "  (nets differ too)"
        out.append(f"  {cf.name_of(c['market']):<20s} {_fmt(c['before']):<28s} -> {_fmt(c['after'])}{nets}")
    if res["left_alone"]:
        out.append("  stored but not recomputed (left as they are): " + ", ".join(res["left_alone"]))
    out.append("WRITTEN" if res["written"] else "nothing to change" if not res["changes"]
               else "DRY RUN: nothing written (add --write)")
    return "\n".join(out)


async def main(report: date, write: bool) -> dict:
    res = await cf.recompute_report_index(cf.Io(), report, write)
    print(render(res))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report", type=date.fromisoformat, help="the report's as-of date, e.g. 2026-12-16")
    ap.add_argument("--write", action="store_true", help="write the changed index rows (default: dry run)")
    a = ap.parse_args()
    asyncio.run(main(a.report, a.write))
