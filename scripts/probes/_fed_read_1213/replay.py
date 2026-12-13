"""#727 part 6 — replay the Fed read on past Fed days (public federalreserve.gov documents only).

    python3 scripts/probes/_fed_read_1213/replay.py --out ~/cmr_lab/fed_read_1213 fetch
    python3 scripts/probes/_fed_read_1213/replay.py --out ~/cmr_lab/fed_read_1213 classify --via cli|api [--runs N]
    python3 scripts/probes/_fed_read_1213/replay.py --out ~/cmr_lab/fed_read_1213 table

CAPTURE ONCE: `fetch` stores each day's parsed documents and the exact prompt; `classify` stores every raw answer and
never re-asks one that is stored; `table` only reads files. The output directory is outside the repo on purpose (the
agreement with the newsletter's label is scored there; that label never enters this repo).

The documents, the prompt builder (`cot_fed_read.build_prompt` + `SYSTEM`) and the parser (`parse_answer`) are the
SHIPPED ones. `--via api` is the shipped call itself (`cot_fed_read.classify`, needs ANTHROPIC_API_KEY). `--via cli`
sends the same system + user text to the SAME model id through the Claude CLI as one tool-less completion (for a
machine with no API key): it does not pass through shared.llm_client, and the answer file says which path made it.
"""
import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from agents.market_intelligence import cot_family as cf            # noqa: E402
from agents.market_intelligence import cot_fed_read as fr          # noqa: E402

# (day, event type, the rate against its forecast as the calendar printed it; "" = no stored forecast)
DAYS = [
    ("2026-12-09", "FOMC", "Fed Interest Rate Decision 4.25% vs 4.25%"),      # DoD (6); the rate line is the 12-09 row's
    ("2026-10-28", "FOMC", ""),              # control: a hold
    ("2026-09-16", "FOMC", ""),              # control: a projections meeting
    ("2025-09-17", "FOMC", ""),              # control: an older projections meeting
    ("2026-11-18", "FED_MINUTES", ""),       # the minutes path (meeting of 2026-10-28)
]


def _key(day, et):
    return f"{day}_{et}"


def fetch(out: Path) -> None:
    for day, et, rate in DAYS:
        f = out / f"docs_{_key(day, et)}.json"
        if f.exists():
            print("kept", f.name)
            continue
        docs = fr.fetch_documents(date.fromisoformat(day), et, lambda u: cf._http_get(u, timeout=40.0), time.sleep)
        f.write_text(json.dumps({"docs": docs, "rate": rate, "system": fr.SYSTEM,
                                 "prompt": fr.build_prompt(docs, rate)}, indent=1))
        print("fetched", f.name, docs["documents"])


def _ask_cli(system: str, prompt: str, model: str) -> dict:
    with tempfile.TemporaryDirectory() as empty:
        r = subprocess.run(
            ["claude", "-p", "--model", model, "--system-prompt", system, "--tools", "", "--strict-mcp-config",
             "--disable-slash-commands", "--setting-sources", "", "--no-session-persistence", "--output-format", "json"],
            input=prompt, capture_output=True, text=True, cwd=empty, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"claude CLI exit {r.returncode}: {r.stderr[:300]}")
    j = json.loads(r.stdout)
    used = sorted((j.get("modelUsage") or {}).keys())
    if used != [model]:
        raise RuntimeError(f"the CLI answered with {used}, not {model}: not the shipped model, answer discarded")
    return {"via": "cli", "model": model, "text": j.get("result") or "", "usage": j.get("usage"),
            "cost_usd_cli_estimate": j.get("total_cost_usd")}


def _ask_api(docs: dict, rate: str) -> dict:
    a = asyncio.run(fr.classify(docs, rate))
    return {"via": "api", "model": a["model"], "text": f"VERDICT: {a['stance'].upper()}\nREASON: {a['reason']}",
            "usage": {"input_tokens": a["input_tokens"], "output_tokens": a["output_tokens"]}}


def classify(out: Path, via: str, runs: int) -> None:
    from shared.llm_models import COT_FED_READ_MODEL
    for day, et, _rate in DAYS:
        d = json.loads((out / f"docs_{_key(day, et)}.json").read_text())
        for i in range(1, (runs if day == DAYS[0][0] else 1) + 1):
            f = out / f"answer_{_key(day, et)}_run{i}.json"
            if f.exists():
                print("kept", f.name)
                continue
            ans = _ask_cli(d["system"], d["prompt"], COT_FED_READ_MODEL) if via == "cli" else _ask_api(d["docs"], d["rate"])
            try:
                ans["stance"], ans["reason"] = fr.parse_answer(ans["text"])
            except fr.FedReadError as e:
                ans["stance"], ans["error"] = None, str(e)
            f.write_text(json.dumps(ans, indent=1))
            print("asked", f.name, ans["stance"])


def table(out: Path) -> None:
    for f in sorted(out.glob("answer_*.json")):
        a = json.loads(f.read_text())
        print(f"{f.stem[7:]:36s} {str(a.get('stance')):8s} via {a.get('via')} {a.get('model')}  {a.get('reason') or a.get('error')}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("step", choices=["fetch", "classify", "table"])
    ap.add_argument("--via", choices=["cli", "api"], default="api")
    ap.add_argument("--runs", type=int, default=3, help="repeat runs of the first day (a one-shot pass is not a verify)")
    a = ap.parse_args()
    o = Path(a.out).expanduser()
    o.mkdir(parents=True, exist_ok=True)
    {"fetch": lambda: fetch(o), "classify": lambda: classify(o, a.via, a.runs), "table": lambda: table(o)}[a.step]()
