#!/usr/bin/env python3
"""F3 dry run (2026-12-04): theme DISCOVERY fed the weekly-leader SEED POOL, one night at a time,
over prod history — answers the operator's F3 question before he flips `theme_weekly_seeds`:
"show the noise, the naming, and the mixed-group rate". SSoT: docs/architecture/theme_engine.md
(weekly seeds, F1/F2/F3); free replay: scripts/probes/_pqc_1203/replay_p1.md.

RUN (prod, nothing new in the image; reads the script from stdin):
    docker exec -i apollo-market python - --nights 2026-11-18:2026-12-02 \
        < scripts/probes/_pqc_seed_dry_run_1204/seed_dry_run.py
    # $0 first look (no LLM call at all, prints seeds + the cost estimate, then stops):
    docker exec -i apollo-market python - --estimate-only < .../seed_dry_run.py
    # re-render the report from the capture: zero LLM calls, zero DB reads:
    docker exec -i apollo-market python - --from-capture /tmp/pqc_seed_dry_run_1204.jsonl < .../seed_dry_run.py
    # then BEFORE any deploy (a deploy recreates the container and wipes /tmp):
    docker cp apollo-market:/tmp/pqc_seed_dry_run_1204.jsonl . ; docker cp apollo-market:/tmp/pqc_seed_dry_run_1204.md .

ZERO PROD WRITES — how (every patch is installed by `install_no_write_guards` BEFORE any DB or LLM
touch, and restored at exit):
  * BACKSTOP: `db._pool` is replaced by this script's OWN asyncpg pool opened with
    server_settings default_transaction_read_only=on, so any write that slipped past the patches
    below raises in Postgres instead of landing. The schema-init path is never called.
  * theme_engine.log_audit_event, db.log_audit_event (lazy importers, e.g. shared.llm_client's
    _audit_best_effort) -> in-memory sink.
  * spend_tracker.log_anthropic_call_safe + log_anthropic_call (api_usage rows AND the #543
    truncation Telegram) -> in-memory sink. Cost is metered here instead (shared.llm_models.cost_for_call).
  * theme_engine._alarm_discovery_batch_lost, llm_health.maybe_alert_credit_exhausted,
    briefing.send_telegram_message -> no-op (no Telegram).
  * db.upsert_ticker_overrides_batch -> no-op: `_ensure_descriptions` generates a missing description
    (yfinance + Haiku, exactly as production would on that night) into the in-memory TICKER_DESC only.
  * shared.llm_client._audit_best_effort -> no-op.
  * `_get_sector` writes only theme_engine's in-memory `_sector_cache` (no DB) — left as is.
  * No call to run_theme_engine / _save_themes / _discover_new_themes (that wrapper writes the
    `theme_discovery_shown_declined` row): only the PURE pieces are called — `_weekly_seed_admissions`,
    `_weekly_seed_stock`, `_build_theme_pools`, `_discover_new_themes_single` (prompt + model +
    post-filters exactly as production), `_drop_thin_seed_themes`.

PRODUCTION BEHAVIOUR APPROXIMATED (also printed in the report header):
  A1 Seeds-only call: each night ONE discovery call whose only candidate pool is the seeds
     (production would batch them with the uncovered / velocity / turner / elite pools, <= 22 names a
     batch, sector-sorted, so a seed could also be grouped with a non-seed discovery candidate).
  A2 No correlation clusters, and comove_ctx=None: the birth strip uses the sector-label test, not
     the tape (prod with the co-movement toggle ON can keep a singleton-sector member the label strips).
     The RAW model proposal (before any strip) is captured and is what noise/naming/mixed are judged on.
  A3 Board as of night D = newest mi_themes row per name with theme_date in [D-7, D), dropped if that row
     is Retired (= get_active_themes on D before the run). Rescore-time retirements on D are not undone.
  A4 revalidated_out on D = mi_validation_cooldowns rows removed on D (ET), rehome rows excluded;
     `removed_at` is overwritten on an upsert, so a name re-removed later shows its later date.
  A5 Global bans as of D = same SQL as get_globally_banned_tickers with the 30-day window ending at the
     end of D (ET); `bypassed` is today's value.
  A6 already_pooled on D = the date-keyed readers production uses (get_rs_leaders / get_rs_velocity /
     get_rs_turners on D) through the real `_build_theme_pools`; on a read error, the night's
     `theme_discovery_shown_declined` pools (post-assignment, velocity capped at 20).
  A7 The assignment drop (a seed placed in an existing theme on D stops being a seed) = names that
     appear on D in a theme that already existed before D.
  A8 Descriptions and cached sectors are TODAY's (mi_ticker_overrides); a seed still undescribed gets
     the production `_ensure_descriptions` (yfinance + Haiku), not persisted. Exclusions are today's
     (get_all_theme_exclusions, user-directed only). The model is today's THEME_MODEL.

COST: estimate = sum over nights of [ceil(prompt_chars / 3.0) x input_price x 1.25 (all priced as a
cache WRITE) + max_tokens_for("theme_discovery") x output_price] + description chunks
[ceil(n_undescribed/15) x (2000 x haiku_in + max_tokens_for("theme_descriptions") x haiku_out)],
prices from shared.llm_models.pricing_for; abort before any paid call if > --max-usd (default $4).
A running meter refuses any call (forced retry / advisor) that could push the actual spend past it.
CAPTURE ONCE: every call's request + raw response and every night's reconstruction is appended to the
JSONL (flushed per line); nights already in it are skipped on a re-run.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import datetime as dt
import json
import math
import os
import re
import sys
from typing import Any

DEFAULT_NIGHTS = "2026-11-18:2026-12-02"
DEFAULT_CAPTURE = "/tmp/pqc_seed_dry_run_1204.jsonl"
DEFAULT_REPORT = "/tmp/pqc_seed_dry_run_1204.md"
DEFAULT_MAX_USD = 4.0
TARGET_USD = 3.0
CHARS_PER_TOKEN = 3.0               # conservative (real ~3.5-4 for this prompt)
DESC_CHUNK = 15                     # _ensure_descriptions' Haiku chunk size
DESC_CHUNK_IN_TOKENS = 2000
NOISE_MIN_SECTORS = 3
# The quantum / post-quantum names of the 12-02 miss (replay_p1.py TARGET + hindsight ASPI).
PQC_WATCH = ("LAES", "QNT", "XNDU", "INFQ", "QBTS", "RGTI", "IONQ", "QUBT", "ARQQ", "BTQ", "WKEY", "QNC")
CALIBRATION_NIGHT = "2026-12-02"
CALIBRATION_MUST_ADMIT = ("LAES", "QNT", "XNDU")   # the free replay's guarded quantum names on 12-02
GENERIC_NAME_WORDS = ("momentum", "movers", "mover", "rally", "speculative", "mixed", "diversified",
                      "various", "high-beta", "high beta", "small-cap", "small cap", "meme", "squeeze",
                      "rebound", "beaten", "low-priced", "penny")
APPROXIMATIONS = [
    "A1 seeds-only call per night (prod batches seeds with the other discovery pools, <=22 names/batch)",
    "A2 no correlation clusters; comove_ctx=None (sector-label birth strip, not the tape); noise/naming/mixed judged on the RAW proposal",
    "A3 board as of D = newest mi_themes row per name in [D-7, D), Retired dropped",
    "A4 revalidated_out = validation cooldowns removed on D (ET), rehome excluded; removed_at is overwritten on upsert",
    "A5 global bans = 30-day window ending end of D; `bypassed` as of today",
    "A6 already_pooled = get_rs_leaders/velocity/turners on D via _build_theme_pools (fallback: that night's shown/declined row)",
    "A7 assignment drop = names that appear on D in a theme that existed before D",
    "A8 descriptions, cached sectors, exclusions and the model are today's; undescribed seeds described in memory only",
]


# ════════════════════════════════════════════════════════════════════════════════════════════
# Pure helpers (unit-tested offline)
# ════════════════════════════════════════════════════════════════════════════════════════════

def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="seed_dry_run", description="F3 weekly-seed discovery dry run")
    p.add_argument("--nights", default=DEFAULT_NIGHTS, help="START:END (ISO dates, inclusive)")
    p.add_argument("--capture", default=DEFAULT_CAPTURE, help="JSONL capture path (appended)")
    p.add_argument("--report", default=DEFAULT_REPORT, help="markdown report path")
    p.add_argument("--from-capture", dest="from_capture", default=None,
                   help="re-render the report from this JSONL: zero LLM calls, zero DB reads")
    p.add_argument("--max-usd", dest="max_usd", type=float, default=DEFAULT_MAX_USD)
    p.add_argument("--estimate-only", dest="estimate_only", action="store_true",
                   help="reconstruct + $0 dry pass + estimate, then stop (no LLM call)")
    p.add_argument("--skip-calibration", dest="skip_calibration", action="store_true",
                   help="proceed even if 12-02 does not admit LAES/QNT/XNDU")
    p.add_argument("--no-yfinance", dest="no_yfinance", action="store_true",
                   help="do not fill Unknown sectors / missing descriptions from yfinance+Haiku")
    return p.parse_args(argv)


def parse_nights(spec: str) -> tuple[dt.date, dt.date]:
    a, _, b = spec.partition(":")
    start = dt.date.fromisoformat(a.strip())
    end = dt.date.fromisoformat((b or a).strip())
    if end < start:
        raise ValueError(f"--nights end {end} before start {start}")
    return start, end


def industry_of(desc: str | None) -> str | None:
    """`_ensure_descriptions` writes "Sector / Industry — what they sell"; return the Industry part."""
    if not desc:
        return None
    head = desc.split(" — ", 1)[0] if " — " in desc else ""
    if " / " in head:
        return head.split(" / ", 1)[1].strip() or None
    return None


def classify_theme(theme: dict, seeds: set[str], covered: set[str],
                   sector_of: dict[str, str], desc_of: dict[str, str]) -> dict:
    """NOISE / NAMING / MIXED for one proposed theme. Heuristics only — the report leaves a column
    for the operator's eye on each."""
    members = [str(t).upper() for t in (theme.get("tickers") or [])]
    name = str(theme.get("name") or "")
    seed_m = [t for t in members if t in seeds]
    themed_m = [t for t in members if t not in seeds and t in covered]
    other_m = [t for t in members if t not in seeds and t not in covered]
    sectors = sorted({sector_of.get(t) or "Unknown" for t in members})
    known_sectors = [s for s in sectors if s != "Unknown"]
    # Industries compared only among members whose description carries one; different known
    # sectors also mean different industries. A member with neither is not counted either way.
    industries = sorted({i for i in (industry_of(desc_of.get(t)) for t in members) if i})
    mixed_reasons = []
    if seed_m and themed_m:
        mixed_reasons.append("seed+already-themed")
    if seed_m and other_m:
        mixed_reasons.append("seed+unseeded-other")
    if len(industries) > 1 or len(known_sectors) > 1:
        mixed_reasons.append(f"{max(len(industries), len(known_sectors))} industries/sectors")
    low = name.lower()
    generic = [w for w in GENERIC_NAME_WORDS if w in low]
    return {
        "name": name,
        "members": members,
        "n": len(members),
        "seed_members": seed_m,
        "themed_members": themed_m,
        "other_members": other_m,
        "holds_seed": bool(seed_m),
        "sectors": sectors,
        "industries": industries,
        "noise": len(known_sectors) >= NOISE_MIN_SECTORS,
        "naming_flag": ("generic word: " + ", ".join(generic)) if generic else "",
        "mixed": bool(mixed_reasons),
        "mixed_reasons": mixed_reasons,
        "passes_3_name_guard": (not seed_m) or len(members) >= 3,
    }


def estimate_cost(prompt_chars: list[int], tool_chars: int, max_out: int, theme_price: dict,
                  n_undescribed: int, desc_max_out: int, desc_price: dict) -> dict:
    """The up-front estimate (formula in the module docstring). Prices are $/MTok."""
    per_night = []
    for c in prompt_chars:
        in_tok = math.ceil((c + tool_chars) / CHARS_PER_TOKEN)
        cost = in_tok * theme_price["input"] * 1.25 / 1e6 + max_out * theme_price["output"] / 1e6
        per_night.append({"in_tok": in_tok, "usd": round(cost, 4)})
    n_chunks = math.ceil(n_undescribed / DESC_CHUNK) if n_undescribed else 0
    desc_usd = n_chunks * (DESC_CHUNK_IN_TOKENS * desc_price["input"] + desc_max_out * desc_price["output"]) / 1e6
    total = sum(p["usd"] for p in per_night) + desc_usd
    return {"per_night": per_night, "desc_chunks": n_chunks, "desc_usd": round(desc_usd, 4),
            "total_usd": round(total, 4)}


def load_capture(path: str) -> list[dict]:
    out = []
    if not path or not os.path.exists(path):
        return out
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue        # a half-written last line from an interrupted run
    return out


def _fmt_close(c) -> str:
    return "?" if c is None else f"${float(c):.2f}"


def _cell(s: Any) -> str:
    return str(s).replace("|", "/").replace("\n", " ")


def render_report(records: list[dict]) -> str:
    """Markdown report from capture records alone (no DB, no LLM)."""
    metas = [r for r in records if r.get("type") == "meta"]
    nights = {}
    for r in records:
        if r.get("type") == "night":
            nights[r["night"]] = r          # last write wins (a re-run of a night replaces it)
    calls = [r for r in records if r.get("type") == "llm_call"]
    L: list[str] = []
    L.append("# F3 dry run — discovery with the weekly seed pool")
    if metas:
        m = metas[-1]
        L.append(f"- Nights requested: {m.get('nights')} · model: {m.get('theme_model')} · "
                 f"estimate ${m.get('estimate', {}).get('total_usd', '?')}")
    spent = sum(float(c.get("cost_usd") or 0) for c in calls)
    L.append(f"- LLM calls captured: {len(calls)} · actual spend ${spent:.2f}")
    L.append("- Approximations of production:")
    for a in APPROXIMATIONS:
        L.append(f"  - {a}")
    L.append("")

    agg = collections.Counter()
    seeds_per_night = []
    pqc_seed_nights: dict[str, list[str]] = collections.defaultdict(list)
    pqc_themes: dict[str, list[str]] = collections.defaultdict(list)
    for d in sorted(nights):
        n = nights[d]
        seeds = n.get("seeds") or []
        seed_set = {s["ticker"] for s in seeds}
        covered = set(n.get("covered") or [])
        sector_of = dict(n.get("member_sectors") or {})
        sector_of.update({s["ticker"]: s.get("sector") for s in seeds})
        desc_of = {s["ticker"]: s.get("desc") or "" for s in seeds}
        L.append(f"## {d}")
        if n.get("skipped"):
            L.append(f"- skipped: {n['skipped']}")
            L.append("")
            continue
        seeds_per_night.append(len(seeds))
        L.append(f"- weekly lists as of {n.get('as_of_tonight')} / {n.get('as_of_previous')} · "
                 f"admitted {n.get('n_admitted')} · dropped as assigned {len(n.get('assigned_drop') or [])} · "
                 f"seeds {len(seeds)} · shown to the model (described) {n.get('n_shown')} · "
                 f"already_pooled source: {n.get('pooled_source')}")
        ex = n.get("excluded") or {}
        if ex:
            L.append("- On both lists but not admitted: " + "; ".join(
                f"{k} {', '.join(sorted(v))}" for k, v in sorted(ex.items()) if v))
        if n.get("error"):
            L.append(f"- ⚠ {n['error']}")
        L.append("")
        L.append("| seed | weekly rank | close | under $5 | 1-week | strength | sector | described |")
        L.append("|---|---|---|---|---|---|---|---|")
        for s in seeds:
            under5 = "yes" if (s.get("close") is not None and float(s["close"]) < 5.0) else ""
            rs = "unscored" if s.get("rs_composite") is None else f"{float(s['rs_composite']):.0f}"
            ret = "" if s.get("ret_1w") is None else f"{float(s['ret_1w']):+.0f}%"
            L.append(f"| {s['ticker']} | {s.get('weekly_rank')} | {_fmt_close(s.get('close'))} | {under5} | "
                     f"{ret} | {rs} | {_cell(s.get('sector'))} | {'yes' if s.get('desc') else 'NO'} |")
            if s["ticker"] in PQC_WATCH:
                pqc_seed_nights[s["ticker"]].append(d)
        L.append("")
        raw = n.get("raw_themes") or []
        L.append(f"**Proposed (raw model output): {len(raw)}**")
        if raw:
            L.append("")
            L.append("| theme | members (*seed, ^already themed) | sectors | NOISE (3+ sectors) | NAMING flag | MIXED | 3-name guard | operator: noise? name fits? |")
            L.append("|---|---|---|---|---|---|---|---|")
        for t in raw:
            c = classify_theme(t, seed_set, covered, sector_of, desc_of)
            agg["proposed"] += 1
            if c["holds_seed"]:
                agg["seed_themes"] += 1
                agg["seed_mixed"] += int(c["mixed"])
                agg["seed_noise"] += int(c["noise"])
                agg["seed_pass_guard"] += int(c["passes_3_name_guard"])
            agg["mixed"] += int(c["mixed"])
            agg["noise"] += int(c["noise"])
            agg["naming_flag"] += int(bool(c["naming_flag"]))
            marked = ", ".join(m + ("*" if m in seed_set else "^" if m in covered else "") for m in c["members"])
            L.append(f"| {_cell(c['name'])} | {marked} | {_cell(', '.join(c['sectors']))} | "
                     f"{'NOISE' if c['noise'] else ''} | {_cell(c['naming_flag'])} | "
                     f"{_cell('; '.join(c['mixed_reasons']))} | {'pass' if c['passes_3_name_guard'] else 'DROPPED (<3)'} |  |")
            for m in c["members"]:
                if m in PQC_WATCH:
                    pqc_themes[m].append(f"{d}: {c['name']}")
        for t in raw:
            if t.get("thesis"):
                L.append(f"- _{_cell(t.get('name'))}_ thesis: {_cell(t.get('thesis'))}")
        dec = n.get("raw_declined") or []
        if dec:
            L.append("- Declined by the model: " + "; ".join(
                f"{'/'.join(str(x) for x in (d_.get('tickers') or []))}: {_cell(d_.get('reason'))}"
                for d_ in dec if isinstance(d_, dict)))
        ret_ = n.get("returned_themes") or []
        thin = n.get("thin_dropped") or []
        L.append(f"- After production post-filters: {len(ret_)} theme(s) "
                 + ("; ".join(f"{_cell(t.get('name'))} [{', '.join(t.get('tickers') or [])}]" for t in ret_))
                 + (f" · dropped by the 3-name guard: {', '.join(_cell(t.get('name')) for t in thin)}" if thin else ""))
        if seeds:
            L.append("- Seed descriptions: " + "; ".join(
                f"{s['ticker']}: {_cell((s.get('desc') or '-')[:90])}" for s in seeds))
        L.append("")

    run = [d for d in nights if not nights[d].get("skipped")]
    L.append("## Summary")
    L.append(f"- Nights run: {len(run)} of {len(nights)}")
    if seeds_per_night:
        L.append(f"- Seeds a night: avg {sum(seeds_per_night) / len(seeds_per_night):.1f} "
                 f"(min {min(seeds_per_night)}, max {max(seeds_per_night)})")
    L.append(f"- Themes proposed: {agg['proposed']} ({agg['seed_themes']} holding a seed; "
             f"{agg['seed_pass_guard']} of those pass the 3-name guard)")
    st = agg["seed_themes"]
    if st:
        L.append(f"- Mixed-group rate (seed-holding themes): {agg['seed_mixed']}/{st} = {agg['seed_mixed'] / st:.0%}")
        L.append(f"- Noise rate (3+ sectors, seed-holding themes): {agg['seed_noise']}/{st} = {agg['seed_noise'] / st:.0%}")
    else:
        L.append("- Mixed-group rate: n/a (no seed-holding theme proposed)")
    L.append(f"- Names flagged generic by the naming heuristic: {agg['naming_flag']} of {agg['proposed']}")
    L.append("- PQC-style names:")
    for tk in PQC_WATCH:
        sn = pqc_seed_nights.get(tk) or []
        th = pqc_themes.get(tk) or []
        if sn or th:
            L.append(f"  - {tk}: seed on {len(sn)} night(s) ({', '.join(sn) or '-'}); "
                     f"in a proposed theme: {'; '.join(th) or 'never'}")
    if not any(pqc_seed_nights.get(t) or pqc_themes.get(t) for t in PQC_WATCH):
        L.append("  - none of them was a seed or in a proposed theme")
    L.append(f"- LLM spend: ${spent:.2f} over {len(calls)} call(s)")
    return "\n".join(L) + "\n"


# ════════════════════════════════════════════════════════════════════════════════════════════
# Side-effect guards
# ════════════════════════════════════════════════════════════════════════════════════════════

class Sink:
    """In-memory stand-in for every writer. Records what production WOULD have written."""

    def __init__(self) -> None:
        self.events: list[tuple[str, tuple, dict]] = []

    def make(self, label: str):
        async def _sink(*args, **kwargs):
            self.events.append((label, args, kwargs))
            return 0.0 if label.startswith("spend") else None
        _sink.__name__ = f"no_write_{label}"
        _sink._seed_dry_run_sink = True
        return _sink

    def make_sync(self, label: str):
        def _sink(*args, **kwargs):
            self.events.append((label, args, kwargs))
            return None
        _sink.__name__ = f"no_write_{label}"
        _sink._seed_dry_run_sink = True
        return _sink


# (module path, attribute, async?) — every writer the called pieces can reach.
GUARDED = [
    ("agents.market_intelligence.theme_engine", "log_audit_event", True),
    ("agents.market_intelligence.db", "log_audit_event", True),
    ("agents.market_intelligence.db", "upsert_ticker_overrides_batch", True),
    ("agents.market_intelligence.spend_tracker", "log_anthropic_call_safe", True),
    ("agents.market_intelligence.spend_tracker", "log_anthropic_call", True),
    ("agents.market_intelligence.theme_engine", "_alarm_discovery_batch_lost", True),
    ("agents.market_intelligence.llm_health", "maybe_alert_credit_exhausted", True),
    ("agents.market_intelligence.briefing", "send_telegram_message", True),
    ("shared.llm_client", "_audit_best_effort", False),
]


def install_no_write_guards(sink: Sink) -> list[tuple[Any, str, Any]]:
    """Patch every writer in GUARDED; return the restore list. A module that cannot be imported is
    reported (its writer then cannot be reached through it either)."""
    import importlib
    restore = []
    for mod_name, attr, is_async in GUARDED:
        try:
            mod = importlib.import_module(mod_name)
        except Exception as e:  # noqa: BLE001
            print(f"[guard] could not import {mod_name} ({type(e).__name__}) — its {attr} is unreachable",
                  file=sys.stderr)
            continue
        if not hasattr(mod, attr):
            raise RuntimeError(f"[guard] {mod_name}.{attr} missing — the guard list is stale, refusing to run")
        restore.append((mod, attr, getattr(mod, attr)))
        setattr(mod, attr, sink.make(f"{mod_name.rsplit('.', 1)[-1]}.{attr}") if is_async
                else sink.make_sync(f"{mod_name.rsplit('.', 1)[-1]}.{attr}"))
    return restore


def restore_guards(restore: list[tuple[Any, str, Any]]) -> None:
    for mod, attr, orig in reversed(restore):
        setattr(mod, attr, orig)


async def open_readonly_pool():
    """The db module's own pool shape, plus default_transaction_read_only=on (the write backstop)."""
    import asyncpg
    from agents.market_intelligence import db
    dsn = db.get_secrets().postgres_dsn_sync
    after_scheme = dsn.split("://")[1]
    user_pass, host_db = after_scheme.rsplit("@", 1)
    user = user_pass.split(":")[0]
    password = user_pass.split(":", 1)[1] if ":" in user_pass else ""
    host_port, dbname = host_db.split("/", 1)
    host = host_port.split(":")[0]
    port = int(host_port.split(":")[1]) if ":" in host_port else 5432

    async def _init(conn):
        await conn.set_type_codec("jsonb", encoder=db._json_encoder, decoder=db._json_decoder,
                                  schema="pg_catalog")

    pool = await asyncpg.create_pool(
        host=host, port=port, database=dbname.split("?")[0], user=user, password=password,
        min_size=1, max_size=4, init=_init,
        server_settings={"default_transaction_read_only": "on"})
    db._pool = pool
    return pool


# ════════════════════════════════════════════════════════════════════════════════════════════
# LLM clients: the recording/metered wrapper, and the $0 fake for the dry pass + tests
# ════════════════════════════════════════════════════════════════════════════════════════════

class BudgetExceeded(Exception):
    pass


def _jsonable(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        try:
            return obj.model_dump(mode="json")
        except Exception:  # noqa: BLE001
            pass
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def _request_chars(kw: dict) -> int:
    n = len(str(kw.get("system") or ""))
    for m in kw.get("messages") or []:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, str):
            n += len(c)
        elif isinstance(c, list):
            for b in c:
                if isinstance(b, dict):
                    n += len(str(b.get("text") or b.get("content") or ""))
                else:
                    n += len(str(b))
    return n


def _prompt_text(kw: dict) -> str:
    """The first user message's text blocks — the discovery prompt (cache prefix + body)."""
    for m in kw.get("messages") or []:
        if isinstance(m, dict) and m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, str):
                return c
            if isinstance(c, list):
                return "".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return ""


class _NS:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def model_dump(self, mode: str = "json"):
        return _jsonable({k: v for k, v in self.__dict__.items()})


def fake_response(themes: list[dict] | None = None, declined: list[dict] | None = None):
    block = _NS(type="tool_use", name="report_themes", id="toolu_fake",
                input={"themes": themes or [], "declined": declined or []})
    usage = _NS(input_tokens=0, output_tokens=0, cache_creation_input_tokens=0, cache_read_input_tokens=0)
    return _NS(content=[block], stop_reason="tool_use", usage=usage, model="fake")


class FakeClient:
    """$0 stand-in: records every request and answers report_themes with canned themes."""

    def __init__(self, themes_by_call: list[list[dict]] | None = None):
        self.requests: list[dict] = []
        self._themes = list(themes_by_call or [])
        self.messages = self

    async def create(self, **kw):
        self.requests.append(kw)
        themes = self._themes.pop(0) if self._themes else []
        return fake_response(themes)


class RecordingClient:
    """Wraps the real client: meters cost with cost_for_call, refuses a call that could pass the cap,
    appends request + raw response to the capture."""

    def __init__(self, inner, writer, max_usd: float, role_of_model: dict[str, str]):
        self._inner = inner
        self._writer = writer
        self.max_usd = max_usd
        self.spent = 0.0
        self.budget_hit = False
        self.night: str | None = None
        self.night_calls: list[Any] = []
        self._role = role_of_model
        self.messages = self

    def _ceiling(self, kw: dict) -> float:
        from shared.llm_models import pricing_for
        p = pricing_for(kw.get("model") or "")
        in_tok = math.ceil((_request_chars(kw) + len(json.dumps(_jsonable(kw.get("tools") or [])))) / CHARS_PER_TOKEN)
        return in_tok * p["input"] * 1.25 / 1e6 + int(kw.get("max_tokens") or 0) * p["output"] / 1e6

    async def create(self, **kw):
        ceiling = self._ceiling(kw)
        if self.spent + ceiling > self.max_usd:
            self.budget_hit = True
            raise BudgetExceeded(f"spent ${self.spent:.2f} + this call's ceiling ${ceiling:.2f} > ${self.max_usd:.2f}")
        resp = await self._inner.messages.create(**kw)
        from shared.llm_models import cost_for_call
        u = getattr(resp, "usage", None)
        cost = cost_for_call(kw.get("model") or "", int(getattr(u, "input_tokens", 0) or 0),
                             int(getattr(u, "output_tokens", 0) or 0),
                             int(getattr(u, "cache_creation_input_tokens", 0) or 0),
                             int(getattr(u, "cache_read_input_tokens", 0) or 0))
        self.spent += cost
        self.night_calls.append(resp)
        self._writer({
            "type": "llm_call", "night": self.night, "role": self._role.get(kw.get("model"), "?"),
            "model": kw.get("model"), "cost_usd": cost, "spent_usd": round(self.spent, 6),
            "request": {"system": kw.get("system"), "max_tokens": kw.get("max_tokens"),
                        "tool_choice": _jsonable(kw.get("tool_choice")),
                        "prompt": _prompt_text(kw), "n_messages": len(kw.get("messages") or [])},
            "response": _jsonable(resp),
        })
        return resp


def last_report(responses: list[Any]) -> tuple[list[dict], list[dict]]:
    """The raw `report_themes` input of the LAST response that carried one."""
    for resp in reversed(responses):
        for b in getattr(resp, "content", None) or []:
            if getattr(b, "type", None) == "tool_use" and getattr(b, "name", None) == "report_themes":
                inp = getattr(b, "input", None) or {}
                themes = inp.get("themes") if isinstance(inp, dict) else None
                dec = inp.get("declined") if isinstance(inp, dict) else None
                return ([t for t in (themes or []) if isinstance(t, dict)],
                        [d for d in (dec or []) if isinstance(d, dict)])
    return [], []


# ════════════════════════════════════════════════════════════════════════════════════════════
# Read-only reconstruction of night D
# ════════════════════════════════════════════════════════════════════════════════════════════

async def trading_nights(start: dt.date, end: dt.date) -> list[dt.date]:
    from agents.market_intelligence import db
    pool = await db.get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT c.trade_date FROM mi_daily_closes c
              JOIN mi_security_types t ON t.ticker = c.ticker
             WHERE c.trade_date BETWEEN $1 AND $2 AND t.security_type IN ('CS', 'ADRC')
             GROUP BY c.trade_date HAVING count(*) >= 3000 ORDER BY c.trade_date""", start, end)
    return [r["trade_date"] for r in rows]


async def board_before(conn, d: dt.date) -> list[dict]:
    rows = await conn.fetch("""
        SELECT * FROM (
            SELECT DISTINCT ON (name) name, stage, score, tickers, theme_date
              FROM mi_themes
             WHERE theme_date >= $1::date - 7 AND theme_date < $1::date
             ORDER BY name, theme_date DESC
        ) latest WHERE stage != 'Retired'""", d)
    return [{"name": r["name"], "stage": r["stage"], "score": float(r["score"] or 0),
             "tickers": list(r["tickers"] or [])} for r in rows]


async def assigned_on(conn, d: dt.date, board: list[dict]) -> set[str]:
    prior = {t["name"]: set(t["tickers"]) for t in board}
    rows = await conn.fetch("SELECT name, tickers FROM mi_themes WHERE theme_date = $1", d)
    out: set[str] = set()
    for r in rows:
        if r["name"] in prior:
            out |= set(r["tickers"] or []) - prior[r["name"]]
    return out


async def revalidated_out_on(conn, d: dt.date) -> set[str]:
    rows = await conn.fetch("""
        SELECT DISTINCT ticker FROM mi_validation_cooldowns
         WHERE (removed_at AT TIME ZONE 'America/New_York')::date = $1
           AND (removal_reason IS NULL OR removal_reason NOT LIKE 'rehome:%')""", d)
    return {r["ticker"] for r in rows}


async def banned_as_of(conn, d: dt.date, threshold: int, lookback: int) -> set[str]:
    rows = await conn.fetch("""
        SELECT ticker FROM mi_validation_cooldowns
         WHERE NOT bypassed
           AND (removed_at AT TIME ZONE 'America/New_York')::date <= $1
           AND (removed_at AT TIME ZONE 'America/New_York')::date > $1::date - $2::int
           AND (removal_reason IS NULL OR removal_reason NOT LIKE 'rehome:%')
         GROUP BY ticker HAVING COUNT(DISTINCT theme_name) >= $3""", d, lookback, threshold)
    return {r["ticker"] for r in rows}


async def shown_pools_on(conn, d: dt.date) -> set[str] | None:
    rows = await conn.fetch("""
        SELECT detail FROM mi_audit_log
         WHERE event_type = 'theme_discovery_shown_declined'
           AND (created_at AT TIME ZONE 'America/New_York')::date = $1
           AND summary LIKE '%recall_mode=False%'
         ORDER BY created_at DESC LIMIT 1""", d)
    if not rows:
        return None
    try:
        detail = rows[0]["detail"]
        shown = (detail if isinstance(detail, dict) else json.loads(detail)).get("shown") or {}
    except Exception:  # noqa: BLE001
        return None
    return {tk for k in ("uncovered", "velocity", "turner") for tk in (shown.get(k) or [])}


async def reconstruct_night(d: dt.date, *, yfinance: bool) -> dict:
    """Everything production would hand the seed pool + discovery on night D — reads only."""
    from agents.market_intelligence import db
    from agents.market_intelligence import theme_engine as te
    from agents.market_intelligence.universe import TICKER_DESC
    ds = d.isoformat()
    tonight, previous = await asyncio.gather(db.get_rs_weekly_leaders(ds), db.get_rs_weekly_leaders(ds, sessions_back=1))
    as_of_t = tonight[0].get("as_of") if tonight else None
    as_of_p = previous[0].get("as_of") if previous else None
    rec: dict = {"type": "night", "night": ds, "as_of_tonight": str(as_of_t), "as_of_previous": str(as_of_p),
                 "n_tonight": len(tonight), "n_previous": len(previous)}
    if not tonight or str(as_of_t) != ds:
        rec["skipped"] = f"no weekly list for {ds} (as_of {as_of_t}) — not a session"
        return rec
    pool = await db.get_pool()
    async with pool.acquire() as conn:
        board = await board_before(conn, d)
        assigned = await assigned_on(conn, d, board)
        reval = await revalidated_out_on(conn, d)
        banned = await banned_as_of(conn, d, te._GLOBAL_BAN_THRESHOLD, te._GLOBAL_BAN_LOOKBACK_DAYS)
        shown_fallback = await shown_pools_on(conn, d)
    covered = {tk for t in board for tk in t["tickers"]}
    try:
        leaders, velocity_all, turners_all = await asyncio.gather(
            db.get_rs_leaders(ds, limit=te.ASSIGN_POOL_CEILING),
            db.get_rs_velocity(ds, min_rs=te.THEME_RS_MIN, limit=30),
            db.get_rs_turners(ds, max_rs_4w_ago=30.0, min_consecutive_weeks=3, limit=30))
        uncovered, _assign = te._build_theme_pools(leaders, covered, reval)
        pooled = {s["ticker"] for s in uncovered}
        pooled |= {s["ticker"] for s in velocity_all if s["ticker"] not in covered}
        pooled |= {s["ticker"] for s in turners_all if s["ticker"] not in covered}
        rec["pooled_source"] = "date-keyed readers"
    except Exception as e:  # noqa: BLE001
        pooled = set(shown_fallback or set())
        rec["pooled_source"] = (f"shown/declined row (readers raised {type(e).__name__})"
                                if shown_fallback is not None else f"NONE (readers raised {type(e).__name__}, no row)")
    admitted = te._weekly_seed_admissions(tonight, previous, covered, reval, banned, pooled)
    both = {str(r["ticker"]).upper() for r in tonight} & {str(r["ticker"]).upper() for r in previous}
    rec["excluded"] = {
        "covered": sorted(both & covered), "revalidated_out": sorted(both & reval),
        "banned": sorted(both & banned), "already_pooled": sorted(both & pooled)}
    rec["n_admitted"] = len(admitted)
    rec["admitted_tickers"] = [r["ticker"] for r in admitted]
    rec["assigned_drop"] = sorted({r["ticker"] for r in admitted} & assigned)
    final = [r for r in admitted if r["ticker"] not in assigned]
    tickers = [r["ticker"] for r in final]
    scores = await db.get_rs_for_tickers(ds, tickers) if tickers else {}
    stocks = [te._weekly_seed_stock(r, scores.get(r["ticker"])) for r in final]
    for st in stocks:
        if (not st.get("sector") or st["sector"] == "Unknown"):
            cached = (await db.get_sectors_batch([st["ticker"]])).get(st["ticker"])
            if cached:
                st["sector"] = cached
            elif yfinance:
                st["sector"] = await te._get_sector(st["ticker"])
    members = sorted(covered)
    rec["member_sectors"] = await db.get_sectors_batch(members) if members else {}
    rec["covered"] = members
    rec["existing_themes"] = board
    rec["revalidated_out"] = sorted(reval)
    rec["banned"] = sorted(banned)
    rec["seeds"] = stocks
    rec["undescribed"] = [t for t in tickers if not TICKER_DESC.get(t)]
    return rec


async def discover_night(rec: dict, exclusions: dict[str, set[str]]) -> tuple[list[dict], list[dict]]:
    """ONE production discovery call (`_discover_new_themes_single`) with the seeds as its only pool,
    then the production 3-name guard. Returns (post-filter themes, thin-dropped)."""
    from agents.market_intelligence import theme_engine as te
    from agents.market_intelligence.universe import TICKER_DESC
    seeds = [dict(s) for s in rec.get("seeds") or []]
    stocks_by_ticker: dict[str, dict] = {}
    for tk, sec in (rec.get("member_sectors") or {}).items():
        stocks_by_ticker[tk] = {"ticker": tk, "sector": sec}
    for s in seeds:
        stocks_by_ticker[s["ticker"]] = s
    rec["n_shown"] = sum(1 for s in seeds if TICKER_DESC.get(s["ticker"]))
    if not rec["n_shown"]:
        # Production would still have the other pools in the call; a seeds-only call with nothing
        # described would be an empty prompt, so it is not made (and costs nothing).
        return [], []
    themes = await te._discover_new_themes_single(
        [], rec.get("existing_themes") or [], stocks_by_ticker,
        [], [], [],
        theme_exclusions=exclusions, correlation_clusters=None,
        globally_banned=set(rec.get("banned") or []), recall_mode=False,
        advisor_state={"calls": 0}, comove_ctx=None, weekly_seeds=seeds)
    kept, thin = te._drop_thin_seed_themes(themes, {s["ticker"] for s in seeds})
    return kept, thin


# ════════════════════════════════════════════════════════════════════════════════════════════
# Main
# ════════════════════════════════════════════════════════════════════════════════════════════

def _writer_for(path: str):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    fh = open(path, "a")

    def _write(obj: dict) -> None:
        fh.write(json.dumps(obj, default=str) + "\n")
        fh.flush()
    _write.close = fh.close  # type: ignore[attr-defined]
    return _write


def emit_report(records: list[dict], report_path: str) -> str:
    md = render_report(records)
    print(md)
    if report_path:
        d = os.path.dirname(report_path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(report_path, "w") as fh:
            fh.write(md)
    return md


async def run_live(args: argparse.Namespace) -> int:
    sink = Sink()
    restore = install_no_write_guards(sink)       # FIRST — before any DB or LLM touch
    pool = None
    write = None
    try:
        from agents.market_intelligence import db
        from agents.market_intelligence import theme_engine as te
        from agents.market_intelligence.universe import TICKER_DESC, apply_overrides
        from shared.llm_models import (THEME_MODEL, THEME_ADVISOR_MODEL, DESCRIPTION_MODEL, pricing_for)
        from shared.output_ceilings import max_tokens_for
        pool = await open_readonly_pool()
        apply_overrides(await db.get_ticker_overrides())     # what the agent does at startup (in memory)
        exclusions = await db.get_all_theme_exclusions()

        start, end = parse_nights(args.nights)
        done = {r["night"] for r in load_capture(args.capture) if r.get("type") == "night" and not r.get("error")}
        nights = await trading_nights(start, end)
        print(f"[seed dry run] {len(nights)} session(s) {start}..{end}; already captured: {sorted(done)}", file=sys.stderr)
        recs = []
        for d in nights:
            rec = await reconstruct_night(d, yfinance=not args.no_yfinance)
            recs.append(rec)
            print(f"[seed dry run] {d}: admitted {rec.get('n_admitted', 0)}, seeds "
                  f"{len(rec.get('seeds') or [])}: {[s['ticker'] for s in rec.get('seeds') or []]}"
                  + (f" ({rec['skipped']})" if rec.get("skipped") else ""), file=sys.stderr)

        # Calibration: the free replay's 12-02 guarded quantum names must be admitted.
        cal = next((r for r in recs if r["night"] == CALIBRATION_NIGHT), None)
        if cal is not None and not cal.get("skipped"):
            # Admitted, or held out ONLY because production already shows it in another discovery
            # pool (correct production behaviour, still in front of the model there).
            ok = set(cal.get("admitted_tickers") or []) | set((cal.get("excluded") or {}).get("already_pooled") or [])
            pooled_only = [t for t in CALIBRATION_MUST_ADMIT if t in ok and t not in (cal.get("admitted_tickers") or [])]
            if pooled_only:
                print(f"[seed dry run] calibration note: {pooled_only} on {CALIBRATION_NIGHT} are in another "
                      f"discovery pool, so not seeds (production behaviour)", file=sys.stderr)
            missing = [t for t in CALIBRATION_MUST_ADMIT if t not in ok]
            if missing:
                print(f"[seed dry run] CALIBRATION FAILED: {CALIBRATION_NIGHT} does not admit {missing}; "
                      f"excluded as {cal.get('excluded')}", file=sys.stderr)
                if not args.skip_calibration:
                    print("[seed dry run] aborting before any paid call (--skip-calibration to override)", file=sys.stderr)
                    return 3

        # $0 dry pass: the exact prompts, through the production function, with a fake client.
        todo = [r for r in recs if not r.get("skipped") and r["night"] not in done and r.get("seeds")]
        undescribed = sorted({t for r in todo for t in r.get("undescribed") or []})
        fake = FakeClient()
        # The ACCESSOR is swapped (not just the cached global), so every LLM call any called piece
        # makes goes to exactly the client named here; restored in the finally blocks.
        orig_get_client = te._get_anthropic_client
        te._get_anthropic_client = lambda: fake
        prompt_chars = []
        placeholders = [t for t in undescribed if not TICKER_DESC.get(t)]
        for t in placeholders:     # sized like a real one, so the estimate counts the line; removed below
            TICKER_DESC[t] = "Placeholder Sector / Placeholder Industry — estimate-only placeholder text"
        try:
            for r in todo:
                n0 = len(fake.requests)
                await discover_night(dict(r), exclusions)
                prompt_chars.append(sum(_request_chars(k) for k in fake.requests[n0:n0 + 1]))
        finally:
            te._get_anthropic_client = orig_get_client
            for t in placeholders:
                TICKER_DESC.pop(t, None)
        tool_chars = len(json.dumps([te._THEME_DISCOVERY_TOOL, te._ADVISOR_TOOL]))
        est = estimate_cost(prompt_chars, tool_chars, max_tokens_for("theme_discovery"), pricing_for(THEME_MODEL),
                            0 if args.no_yfinance else len(undescribed), max_tokens_for("theme_descriptions"),
                            pricing_for(DESCRIPTION_MODEL))
        print(f"[seed dry run] ESTIMATE: {len(todo)} discovery call(s) on {THEME_MODEL} "
              f"(${pricing_for(THEME_MODEL)['input']}/${pricing_for(THEME_MODEL)['output']} per MTok) "
              f"+ {est['desc_chunks']} description chunk(s) = ${est['total_usd']:.2f} "
              f"(cap ${args.max_usd:.2f}; target ${TARGET_USD:.2f}). Per night: "
              + ", ".join(f"{r['night']} ~{p['in_tok']} in-tok ${p['usd']:.3f}" for r, p in zip(todo, est["per_night"])),
              file=sys.stderr)
        if est["total_usd"] > TARGET_USD:
            print(f"[seed dry run] note: estimate above the ${TARGET_USD:.2f} target", file=sys.stderr)
        if est["total_usd"] > args.max_usd:
            print(f"[seed dry run] ABORT: estimate ${est['total_usd']:.2f} > cap ${args.max_usd:.2f}", file=sys.stderr)
            return 4
        if args.estimate_only:
            print("[seed dry run] --estimate-only: stopping before any LLM call", file=sys.stderr)
            return 0

        write = _writer_for(args.capture)
        write({"type": "meta", "at": dt.datetime.now(dt.timezone.utc).isoformat(), "nights": args.nights,
               "theme_model": THEME_MODEL, "advisor_model": THEME_ADVISOR_MODEL,
               "description_model": DESCRIPTION_MODEL, "estimate": est, "max_usd": args.max_usd,
               "approximations": APPROXIMATIONS})
        real = orig_get_client()
        rc = RecordingClient(real, write, args.max_usd,
                             {THEME_MODEL: "discovery", THEME_ADVISOR_MODEL: "advisor", DESCRIPTION_MODEL: "descriptions"})
        te._get_anthropic_client = lambda: rc
        try:
            if undescribed and not args.no_yfinance:
                rc.night = "descriptions"
                await te._ensure_descriptions(undescribed)        # persistence patched out (in memory only)
                for t in undescribed:
                    write({"type": "description", "ticker": t, "desc": TICKER_DESC.get(t) or None,
                           "source": "generated in memory (not persisted)"})
            for r in recs:
                if r.get("skipped") or r["night"] in done:
                    if r.get("skipped"):
                        write(r)
                    continue
                if rc.budget_hit:
                    r["error"] = "not run: spend cap reached on an earlier night"
                    write(r)
                    continue
                rc.night = r["night"]
                rc.night_calls = []
                try:
                    kept, thin = await discover_night(r, exclusions)
                except Exception as e:  # noqa: BLE001
                    kept, thin = [], []
                    r["error"] = f"discovery raised {type(e).__name__}: {e}"
                raw, declined = last_report(rc.night_calls)
                for s in r.get("seeds") or []:
                    s["desc"] = TICKER_DESC.get(s["ticker"]) or ""
                r["raw_themes"] = raw
                r["raw_declined"] = declined
                r["returned_themes"] = kept
                r["thin_dropped"] = thin
                r["n_llm_calls"] = len(rc.night_calls)
                if rc.budget_hit and not r.get("error"):
                    r["error"] = "spend cap reached during this night — its result may be partial"
                if r.get("n_shown") and not rc.night_calls and not r.get("error"):
                    r["error"] = "no LLM response captured (discovery failed — see the stderr log)"
                write(r)
                print(f"[seed dry run] {r['night']}: {len(raw)} proposed, {len(kept)} kept, "
                      f"spent ${rc.spent:.2f}", file=sys.stderr)
        finally:
            te._get_anthropic_client = orig_get_client
        print(f"[seed dry run] writers intercepted (would-have-written, NOT written): "
              f"{dict(collections.Counter(e[0] for e in sink.events))}", file=sys.stderr)
        emit_report(load_capture(args.capture), args.report)
        print(f"[seed dry run] capture: {args.capture}  report: {args.report}  spend: ${rc.spent:.2f}", file=sys.stderr)
        return 0
    finally:
        if write is not None:
            write.close()
        if pool is not None:
            await pool.close()
        restore_guards(restore)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(list(sys.argv[1:] if argv is None else argv))
    if args.from_capture:
        recs = load_capture(args.from_capture)
        if not recs:
            print(f"[seed dry run] empty or missing capture {args.from_capture}", file=sys.stderr)
            return 2
        emit_report(recs, args.report)
        return 0
    return asyncio.run(run_live(args))


if __name__ == "__main__":
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())     # `python -` in /app: the repo root is the cwd
    sys.exit(main())
