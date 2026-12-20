"""Where a FALLBACK protective stop goes when a filled trade is found with no stop.

One rule, three callers (operator rulings 2026-11-20 #728 for the stop-ACK watchdog, and
2026-12-20 "Fix" for the two entry-fill sites that had been left on the old level):

  * the trade's own LAST stop — the row's `stop_price`. `entry_pipeline` writes it at INSERT
    from the setup's signed stop rule (MAGNA53: entry − 2R, R = entry − ORB low) and the
    trail raises it afterwards;
  * the opening-range low ONLY when the row carries no stop price (legacy NULL / 0 rows);
  * neither → no anchor: the caller pages and places nothing.

`orb_low` is NOT a setup's stop: it sits at HALF the signed distance of a MAGNA53 stop and
far below a trailed one. This module is pure (no I/O, no imports from the broker layer) so
the watchdog in `scheduler.py` and the fill handler in `trade_stream.py` cannot drift apart.
The watchdog additionally lifts the price to the last level the broker held
(`order_manager._apply_reprotect_floor`) and then appends "+broker_floor" to the source;
the entry-fill sites have no earlier broker stop to floor against.
"""
from __future__ import annotations

from typing import Any, Mapping

LAST_STOP = "last_stop"
ORB_LOW_NO_LAST_STOP = "orb_low_no_last_stop"
NO_ANCHOR = "none"


def fallback_stop_target(row: Mapping[str, Any]) -> tuple[float | None, str]:
    """(price, source) for a fallback stop on `row` (a trade row: dict or asyncpg Record).

    source is `LAST_STOP` (`stop_price` > 0), `ORB_LOW_NO_LAST_STOP` (no stop price, an
    `orb_low` on the row) or `NO_ANCHOR` (price None). A missing key reads as NULL.
    """
    last_stop = row.get("stop_price")
    if last_stop is not None and float(last_stop) > 0:
        return float(last_stop), LAST_STOP
    orb_low = row.get("orb_low")
    if orb_low is not None:
        return float(orb_low), ORB_LOW_NO_LAST_STOP
    return None, NO_ANCHOR


def describe_source(source: str) -> str:
    """Plain words for a page: which level the fallback stop was placed at."""
    if source.startswith("orb_low"):
        return "the opening-range low — the trade had no stop price on record"
    return "the trade’s last stop"
