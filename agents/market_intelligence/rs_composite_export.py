"""The Telegram HUD's "RS LEADERS — Top N by RS composite" list, for the dashboard's RS Leaders page. Display only.

``python -m agents.market_intelligence.rs_composite_export --splice`` reads the RS-leaders snapshot JSON on stdin
and writes the same bytes plus ONE last key, ``composite``. Same pattern as the breadth export's liquidity splice (the
nightly script's byte-prefix check relies on it).

The list is the HUD's, by construction: ``db.get_rs_leaders(today, limit=30)`` (liquid filter, sector filter,
deal-pin exclusion, ties by ticker), sliced to the HUD's top 10 (``briefing.py`` renders ``rs_leaders[:10]`` in the
evening briefing, `_format_evening_briefing`), with the HUD's description (``universe.get_description(ticker) or sector``, after the same
ticker-override refresh the briefing runs). Any failure = non-zero exit and EMPTY stdout; the caller then publishes
the RS file unchanged. SSoT: docs/architecture/rs_leaders_snapshot.md §Composite block.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import threading
from datetime import date, datetime

logger = logging.getLogger(__name__)

SPLICE_KEY = "composite"
HUD_COUNT = 10        # briefing.py: _format_rs_section(rs_leaders[:10], ...)
FETCH_LIMIT = 30      # briefing.py: get_rs_leaders(today_str, limit=30)
RUN_TIMEOUT_S = 90.0
WATCHDOG_S = 120.0    # under the nightly script's timeout

DEFINITION = (
    "The same list as the Telegram HUD's RS Leaders: Apollo's RS score blending 1/3/6-month ranks; "
    "$10+ price, $10M+ daily dollar volume, no small-cap biotech or buyout-pinned names."
)


def splice(rs_text: str, block: dict) -> str:
    """Add ``"composite": <block>`` as the LAST key of the snapshot JSON object, textually, so every existing byte
    is unchanged. Raises ValueError unless the input is one JSON object without the key and the result parses back
    to that object plus the key."""
    if not (rs_text.endswith("}\n") or rs_text.endswith("}")):
        raise ValueError("RS snapshot does not end with '}' and at most one newline")
    body = rs_text[:-1] if rs_text.endswith("\n") else rs_text
    base = json.loads(body)
    if not isinstance(base, dict) or not base:
        raise ValueError("RS snapshot is not a non-empty JSON object")
    if SPLICE_KEY in base:
        raise ValueError("RS snapshot already carries a composite key")
    out = body[:-1] + "," + json.dumps(SPLICE_KEY) + ":" + json.dumps(
        block, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "}\n"
    back = json.loads(out)
    if {k: v for k, v in back.items() if k != SPLICE_KEY} != base or back.get(SPLICE_KEY) != block:
        raise ValueError("spliced JSON does not round-trip")
    return out


def build_block(leaders: list[dict], describe) -> dict:
    """The HUD rows from ``get_rs_leaders`` output. ``describe(ticker)`` = ``universe.get_description``."""
    top = leaders[:HUD_COUNT]
    if not top:
        raise ValueError("no RS leaders for the latest score date")
    sd = top[0].get("score_date")
    as_of = sd.isoformat() if isinstance(sd, (date, datetime)) else (str(sd) if sd else None)
    if not as_of:
        raise ValueError("RS leaders carry no score_date")
    rows = []
    for i, s in enumerate(top, 1):
        ticker = s["ticker"]
        sector = s.get("sector") or ""
        rows.append({
            "rank": i,
            "ticker": ticker,
            "rs": int(s.get("rs_composite") or 0),        # the HUD's int(rs_composite)
            "desc": describe(ticker) or sector,            # the HUD's description
            "sector": sector,
        })
    return {"as_of": as_of, "rows": rows, "definition": DEFINITION}


async def collect() -> list[dict]:
    """Production inputs: the HUD's own query, after the HUD's own description-override refresh."""
    from agents.market_intelligence.briefing import _et_today
    from agents.market_intelligence.db import get_rs_leaders, get_ticker_overrides
    from agents.market_intelligence.universe import apply_overrides
    try:
        overrides = await get_ticker_overrides()
        if overrides:
            apply_overrides(overrides)
    except Exception as e:  # loud-ok: description only; the HUD proceeds the same way
        logger.warning(f"rs_composite_export: ticker overrides refresh failed: {e}")
    return await get_rs_leaders(_et_today().strftime("%Y-%m-%d"), limit=FETCH_LIMIT)


def run_cli(argv: list[str], stdin_text: str | None, fetch=None, describe=None) -> tuple[int, str, str]:
    """(exit code, stdout, stderr). ANY failure = non-zero code and EMPTY stdout."""
    try:
        if "--splice" not in argv or stdin_text is None or not stdin_text.strip():
            raise ValueError("--splice needs the RS snapshot JSON on stdin")
        if describe is None:
            from agents.market_intelligence.universe import get_description as describe
        fetch = fetch or collect

        async def run():
            return await asyncio.wait_for(fetch(), RUN_TIMEOUT_S)
        block = build_block(asyncio.run(run()), describe)
        return 0, splice(stdin_text, block), ""
    except BaseException as exc:  # noqa: BLE001 - every failure is the same outcome: no block tonight
        logger.warning(f"rs_composite_export: no block tonight ({type(exc).__name__}: {exc})")
        return 1, "", f"rs_composite_export: FAILED ({type(exc).__name__}: {exc})\n"


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    dog = threading.Timer(WATCHDOG_S, lambda: os._exit(1))
    dog.daemon = True
    dog.start()
    code, out, err = run_cli(argv, sys.stdin.read() if "--splice" in argv else None)
    sys.stdout.write(out)
    sys.stdout.flush()
    sys.stderr.write(err)
    sys.stderr.flush()
    os._exit(code)


if __name__ == "__main__":
    main()
