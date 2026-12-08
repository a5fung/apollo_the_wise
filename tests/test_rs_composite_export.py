"""The HUD's RS-leaders list spliced into the RS snapshot (agents/market_intelligence/rs_composite_export.py). Offline."""
from __future__ import annotations

import json
from datetime import date

from agents.market_intelligence import rs_composite_export as M

RS = '{"version":1,"as_of":"2026-12-04","periods":{"1w":{"rows":[]}}}\n'


def _leaders(n=30):
    return [{"ticker": f"T{i:02d}", "rs_composite": 99.9 - i * 0.5, "sector": "Tech" if i % 2 else "",
             "score_date": date(2026, 12, 4)} for i in range(n)]


def _desc(t):
    return {"T00": "Chip maker"}.get(t, "")


async def _fetch():
    return _leaders()


def test_block_matches_the_hud_rows():
    b = M.build_block(_leaders(), _desc)
    assert b["as_of"] == "2026-12-04" and len(b["rows"]) == M.HUD_COUNT == 10
    r0, r1 = b["rows"][0], b["rows"][1]
    assert r0 == {"rank": 1, "ticker": "T00", "rs": 99, "desc": "Chip maker", "sector": ""}
    assert r1["rs"] == 99 and r1["desc"] == "Tech"          # int() truncates like the HUD; desc falls back to sector
    assert "Telegram HUD" in b["definition"]


def test_splice_keeps_every_input_byte_and_adds_one_last_key():
    code, out, err = M.run_cli(["--splice"], RS, fetch=_fetch, describe=_desc)
    assert code == 0 and err == ""
    assert out.startswith(RS[:-2]) and out.endswith("}\n")
    d = json.loads(out)
    assert list(d)[-1] == "composite" and d["composite"]["rows"][0]["ticker"] == "T00"


def test_any_failure_is_nonzero_with_empty_stdout():
    async def boom():
        raise RuntimeError("db down")

    async def none():
        return []
    for fetch in (boom, none):
        code, out, _ = M.run_cli(["--splice"], RS, fetch=fetch, describe=_desc)
        assert code == 1 and out == ""
    assert M.run_cli(["--splice"], "", fetch=_fetch, describe=_desc)[0] == 1
    assert M.run_cli([], RS, fetch=_fetch, describe=_desc)[0] == 1
    twice = M.run_cli(["--splice"], RS, fetch=_fetch, describe=_desc)[1]
    assert M.run_cli(["--splice"], twice, fetch=_fetch, describe=_desc)[0] == 1
