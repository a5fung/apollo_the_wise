"""Option-(a) grader replay — the REAL `_classify_catalyst_claude`, current prompt (V0) vs the
prompt with a "named external event" rule added (V1). Research only; changes no production code.

Run inside the market-agent container, piped on stdin (see README.md for the exact commands):

    docker exec -i apollo-market python - --dry 6      < replay.py > dry.jsonl  2> dry.err
    docker exec -i apollo-market python - --runs 3     < replay.py > out.jsonl  2> out.err

What is real and what is not
  REAL   ep_detector._classify_catalyst_claude (prompt text, tool schema, model, max_tokens,
         truncation / no-quality handling, deal fields), ep_detector.assemble_grade_corpus (the
         premarket corpus frame), the shared/llm_client adapter, collector.get_fmp_profile (yfinance).
  SEAM   ep_detector._get_claude returns a proxy around the real client. V0: the request passes
         through untouched. V1: the user prompt gets V1_BLOCK inserted right after rule 4 —
         nothing else in the request changes. Proven at start-up, $0, with a fake client
         (`preflight`): unpatched request == V0 request, and V1 minus the block == V0.
  STUBS  every DB / audit / spend-row / Telegram side effect and the request-sample capture;
         Perplexity / Alpaca / SEC / FMP-news fetchers are tripwires that raise if reached.

stdout carries JSON lines only (header, row, call, skip, summary); everything else goes to stderr.
The same lines are appended to --mirror inside the container so --resume can pick up a cut run.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import sys
import time
from collections import Counter, defaultdict
from contextvars import ContextVar
from datetime import date
from types import SimpleNamespace

# JSON lines go to the ORIGINAL stdout; anything else that prints to stdout (a library, an app
# logging handler) is sent to stderr so the captured file stays parseable.
_OUT = os.fdopen(os.dup(1), "w", buffering=1)
os.dup2(2, 1)
sys.stdout = sys.stderr
sys.path.insert(0, os.getcwd())

HARD_CAP_USD = 15.00
DEFAULT_INPUTS = "/tmp/mktnews_inputs.jsonl"
DEFAULT_MIRROR = "/tmp/mktnews_replay_v3_out.jsonl"
EXPECTED_ROWS = 204                      # population.tsv
MUST_BE_FOUND = ("event_", "commodity_rebound", "silent_1203", "verify_excluded")

# Rule 4 exactly as it stands in the live prompt. V1 keeps it and adds V1_BLOCK right after it.
RULE4_ANCHOR = (
    "4. Broad SECTOR-MOMENTUM, SHORT-SQUEEZE, or non-company-specific technical moves with no concrete\n"
    "   company event = \"routine\" (a gap-up alone is not a catalyst).\n"
)
V1_BLOCK = (  # V3 wording (V2 minus the time clause, plus an add-only guard) (2026-12-03, after V1 missed every 12-03 name); output labelled V1 by the harness
    "   MARKET-MOVING NAMED EVENT — the one exception to rule 4. When a specific, NAMED external event —\n"
    "   a government or regulator policy action or advisory, or a major industry-wide announcement — is\n"
    "   what today's news shows the market re-pricing a\n"
    "   whole industry on it (several of that industry's companies moving together on that event), it IS a\n"
    "   real catalyst for companies whose CORE business is directly in that industry: grade it \"strong\"\n"
    "   (\"game_changer\" only if it meets that standard on its own). Do not require the event to name this\n"
    "   company or to quantify its revenue effect — the industry-wide re-pricing on a named event is the\n"
    "   evidence. A company only loosely adjacent to that industry stays \"routine\". Generic sector momentum\n"
    "   with no named event, a commodity price rebound, and sympathy with a peer's earnings stay \"routine\".\n"
    "   This exception changes nothing else: deals, mergers, FDA decisions, earnings and the company's own\n"
    "   news are graded exactly as the other rules say. It can only ADD a catalyst: it never makes any\n"
    "   other news count as less fresh, less verified or less material than the rules above already do.\n"
)
VARIANTS = ("V0", "V1")
RUN_VARIANTS = ("V1",)  # V0 already captured in out.jsonl (same inputs, model, prompt)

_CTX: ContextVar = ContextVar("mktnews_replay_ctx", default=None)
_STATE = {"abort": None, "side_effects": Counter()}


def emit(obj: dict, mirror=None) -> None:
    line = json.dumps(obj, ensure_ascii=False, default=str)
    # mirror FIRST: if the ssh pipe drops, the stdout write raises, and the paid call's line
    # (and its spend, which --resume counts against the cap) must already be in the mirror
    if mirror is not None:
        mirror.write(line + "\n")
        mirror.flush()
    _OUT.write(line + "\n")
    _OUT.flush()


def log(msg: str) -> None:
    print(f"[replay] {msg}", file=sys.stderr, flush=True)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ── the seam ────────────────────────────────────────────────────────────────────────────────
def apply_v1(kwargs: dict) -> dict:
    """A copy of the request with V1_BLOCK inserted after rule 4. Raises if the anchor is not
    there exactly once (a silent miss would make V1 identical to V0)."""
    msgs = kwargs["messages"]
    if len(msgs) != 1 or not isinstance(msgs[0].get("content"), str):
        raise RuntimeError("unexpected request shape: the grader prompt is one user string")
    content = msgs[0]["content"]
    if content.count(RULE4_ANCHOR) != 1:
        raise RuntimeError(f"rule-4 anchor found {content.count(RULE4_ANCHOR)} times, need 1")
    return {**kwargs, "messages": [{**msgs[0],
                                    "content": content.replace(RULE4_ANCHOR, RULE4_ANCHOR + V1_BLOCK)}]}


class _ProxyMessages:
    def __init__(self, inner_messages):
        self._inner = inner_messages

    async def create(self, **kwargs):
        ctx = _CTX.get()
        if ctx is None:
            raise RuntimeError("grader called outside a replay call")
        sent = kwargs if ctx["variant"] == "V0" else apply_v1(kwargs)
        sink = ctx["sink"]
        sink["attempts"] = sink.get("attempts", 0) + 1
        sink["kwargs"] = sent
        sink["prompt_sha"] = sha(sent["messages"][0]["content"])
        sink["prompt_chars"] = len(sent["messages"][0]["content"])
        try:
            resp = await self._inner.create(**sent)
        except Exception as e:
            sink["error"] = f"{type(e).__name__}: {str(e)[:300]}"
            raise
        u = getattr(resp, "usage", None)
        for k, attr in (("in_tok", "input_tokens"), ("out_tok", "output_tokens"),
                        ("cache_write_tok", "cache_creation_input_tokens"),
                        ("cache_read_tok", "cache_read_input_tokens")):
            sink[k] = sink.get(k, 0) + int(getattr(u, attr, 0) or 0)
        sink["stop_reason"] = getattr(resp, "stop_reason", None)
        sink["resp_model"] = getattr(resp, "model", None)
        return resp


class _ProxyClient:
    def __init__(self, inner_client):
        self.messages = _ProxyMessages(inner_client.messages)


class _FakeMessages:
    """$0 stand-in for the model: records the request, answers a valid tool call. `tokens` and
    `fail_from` exist to exercise the cap and the failed-grade paths without a paid call."""
    tokens = (0, 0)
    fail_from = None          # fail every call from the Nth on
    n = 0

    async def create(self, **kwargs):
        _FakeMessages.n += 1
        await asyncio.sleep(0.01)      # suspend like a real call, so concurrent calls interleave
        if _FakeMessages.fail_from is not None and _FakeMessages.n >= _FakeMessages.fail_from:
            raise RuntimeError("fake client: forced failure")
        return self._answer()

    def _answer(self):
        block = SimpleNamespace(type="tool_use", name="classify_catalyst", input={
            "quality": "routine", "deal_role": "none", "deal_status": "none",
            "deal_consideration": "none", "deal_counterparty": "",
            "quality_if_no_deal": "routine", "analysis": "fake client — no model was called"})
        return SimpleNamespace(content=[block], stop_reason="tool_use", model="fake",
                               usage=SimpleNamespace(input_tokens=self.tokens[0],
                                                     output_tokens=self.tokens[1]))


class _FakeClient:
    def __init__(self):
        self.messages = _FakeMessages()


def install_stubs(ep):
    """Remove every side effect the grader path can reach. Returns the ORIGINAL _get_claude."""
    from agents.market_intelligence import db as mi_db
    from agents.market_intelligence import llm_health, spend_tracker

    async def _noop_audit(*a, **k):
        _STATE["side_effects"]["audit_event_suppressed"] += 1

    async def _noop_spend(*a, **k):
        _STATE["side_effects"]["spend_row_suppressed"] += 1

    async def _credit_alert(context, exc, *a, **k):
        _STATE["abort"] = f"credit exhausted: {str(exc)[:200]}"

    def _tripwire(name):
        def _raise(*a, **k):
            raise RuntimeError(f"replay tripwire: {name} must not be reached")
        return _raise

    ep.log_audit_event = _noop_audit
    mi_db.log_audit_event = _noop_audit
    spend_tracker.log_anthropic_call_safe = _noop_spend
    llm_health.alert_credit_exhausted = _credit_alert
    mi_db.get_pool = _tripwire("db.get_pool")
    for name in ("search_news_perplexity", "get_alpaca_news", "get_sec_recent_filings",
                 "get_fmp_news", "_validate_catalyst_perplexity", "write_grade_corpus",
                 "insert_ep_alert", "get_pool"):
        if hasattr(ep, name):
            setattr(ep, name, _tripwire(name))
    return ep._get_claude


# ── inputs ──────────────────────────────────────────────────────────────────────────────────
def load_inputs(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("{"):
                rows.append(json.loads(line))
    rows.sort(key=lambda r: r["row_id"])
    ids = [r["row_id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise SystemExit("inputs: duplicate row_id")
    return rows


def corpus_path(row: dict, mode: str) -> str:
    """'enriched' when the name was first graded before 09:30 ET (the live premarket path grades
    the enriched corpus frame at a 12,000-char window), else 'lean' (stored text, 6,000 window)."""
    if mode in ("lean", "enriched"):
        return mode
    ts = row.get("first_seen_ny") or ""
    if len(ts) >= 16:
        hh, mm = int(ts[11:13]), int(ts[14:16])
        return "enriched" if (hh < 9 or (hh == 9 and mm < 30)) else "lean"
    return "lean"


def build_call_inputs(ep, row: dict, mode: str) -> dict:
    """What the live call was handed, rebuilt from the stored row. Returns
    {path, grounded_text, max_chars, news, skip}."""
    head = row.get("grounded_head")
    path = corpus_path(row, mode)
    if not row.get("found"):
        return {"skip": "row not in mi_catalyst_tier_shadow"}
    if not head:
        # Graded with no grounded corpus: the live prompt used the headline list instead.
        fmp = row.get("fmp_json")
        if path == "lean" and isinstance(fmp, list):
            pplx = row.get("perplexity_text")
            news = list(fmp) + ([{"title": "Perplexity synthesis", "text": pplx}] if pplx else [])
            return {"path": "lean_headlines", "grounded_text": None, "max_chars": 6000,
                    "news": news, "skip": None}
        return {"skip": "no stored corpus (grounded_head is NULL) and the headline list was not kept"}
    if path == "lean":
        return {"path": "lean", "grounded_text": head, "max_chars": 6000, "news": [], "skip": None}
    # Premarket: the real frame (date line + TODAY'S NEWS wrapper) around the stored text. The
    # prior-agreement / dilution / prior-earnings blocks are not stored and are not rebuilt.
    real_build = ep.build_grounded_text
    ep.build_grounded_text = lambda *a, **k: head
    try:
        corpus = ep.assemble_grade_corpus(date.fromisoformat(row["scan_date"]), None, None, None,
                                          None, None, enrich=True)
    finally:
        ep.build_grounded_text = real_build
    assert head in corpus and f"DATE CONTEXT: today is {row['scan_date']}." in corpus \
        and "[TODAY'S NEWS" in corpus, "enriched frame was not rebuilt around the stored text"
    assert len(corpus) <= ep._GRADE_ENRICH_MAX_CHARS, "frame + stored text exceeds the grade window"
    return {"path": "enriched", "grounded_text": corpus, "max_chars": ep._GRADE_ENRICH_MAX_CHARS,
            "news": [], "skip": None}


async def get_profile(row: dict, cache: dict, use_yf: bool) -> dict:
    """One profile per ticker, frozen for every variant and run. yfinance (the live source, free)
    with a stored-fields fallback; the market cap is TODAY's, not the scan date's."""
    t = row["ticker"]
    if t in cache:
        return cache[t]
    prof, src = {}, "stored_fallback"
    if use_yf:
        from agents.market_intelligence.collector import get_fmp_profile
        for attempt in range(2):
            try:
                got = await get_fmp_profile(t)
            except Exception as e:
                got = {}
                log(f"{t}: profile fetch raised {type(e).__name__}: {e}")
            if got and got.get("marketCap"):
                prof, src = got, "yfinance_now"
                break
            await asyncio.sleep(1.5)
    if not prof:
        prof = {"companyName": row.get("company_name_stored") or t,
                "sector": row.get("override_sector") or row.get("sector") or "",
                "description": row.get("override_description") or "", "marketCap": None}
    keep = {k: prof.get(k) for k in ("companyName", "sector", "marketCap", "description")}
    keep["description"] = keep.get("description") or ""
    keep["_src"] = src
    cache[t] = keep
    return keep


# ── one graded call ─────────────────────────────────────────────────────────────────────────
async def grade_once(ep, row: dict, ci: dict, profile: dict, variant: str) -> dict:
    sink: dict = {}
    token = _CTX.set({"variant": variant, "sink": sink})
    deal_sink: dict = {}
    prof = {k: v for k, v in profile.items() if not k.startswith("_")}
    try:
        if ci["path"] == "enriched":
            # the call _build_enriched_corpus makes
            quality, analysis = await ep._classify_catalyst_claude(
                row["ticker"], ci["news"], prof, grounded_text=ci["grounded_text"],
                max_chars=ep._GRADE_ENRICH_MAX_CHARS, deal_sink=deal_sink)
        else:
            # the legacy / after-09:30 call in run_ep_scan
            quality, analysis = await ep._classify_catalyst_claude(
                row["ticker"], ci["news"], prof, grounded_text=ci["grounded_text"],
                deal_sink=deal_sink)
    finally:
        _CTX.reset(token)
    failed = ep._CLASSIFY_FAIL_SENTINEL in (analysis or "")
    da = deal_sink.get("deal_answer")
    return {
        "status": "failed" if failed else "ok",
        "grade": None if failed else quality,
        "rationale": analysis,
        "quality_if_no_deal": deal_sink.get("quality_if_no_deal"),
        "deal_role": getattr(da, "role", None), "deal_status": getattr(da, "status", None),
        "deal_consideration": getattr(da, "consideration", None),
        "deal_counterparty": getattr(da, "counterparty", None),
        "in_tok": sink.get("in_tok", 0), "out_tok": sink.get("out_tok", 0),
        "cache_write_tok": sink.get("cache_write_tok", 0), "cache_read_tok": sink.get("cache_read_tok", 0),
        "attempts": sink.get("attempts", 0), "stop_reason": sink.get("stop_reason"),
        "resp_model": sink.get("resp_model"), "prompt_sha": sink.get("prompt_sha"),
        "prompt_chars": sink.get("prompt_chars"), "error": sink.get("error"),
        "_kwargs": sink.get("kwargs"),
    }


# ── $0 proof that the seam is clean ─────────────────────────────────────────────────────────
async def preflight(ep, orig_get_claude, sample_row: dict, ci: dict, profile: dict) -> dict:
    """With a FAKE model client: (1) the request the unpatched function sends == the request the
    V0 proxy sends, key for key; (2) the V1 request differs only in the user prompt, by exactly
    V1_BLOCK after rule 4; (3) model / max_tokens / tool are the live bindings."""
    from shared.llm_models import GROUNDED_GRADE_MODEL
    from shared.output_ceilings import max_tokens_for
    fake = _FakeClient()
    captured = {}

    class _Tap(_FakeMessages):
        async def create(self, **kwargs):
            captured["kw"] = kwargs
            return self._answer()

    # (1a) UNPATCHED: the function's own _get_claude, handed a fake client through its global.
    tap_client = SimpleNamespace(messages=_Tap())
    saved_claude, saved_get = getattr(ep, "_claude", None), ep._get_claude
    ep._get_claude = orig_get_claude
    ep._claude = tap_client
    try:
        prof = {k: v for k, v in profile.items() if not k.startswith("_")}
        kw_args = dict(grounded_text=ci["grounded_text"], deal_sink={})
        if ci["path"] == "enriched":
            kw_args["max_chars"] = ep._GRADE_ENRICH_MAX_CHARS
        await ep._classify_catalyst_claude(sample_row["ticker"], ci["news"], prof, **kw_args)
        live_kw = captured["kw"]
    finally:
        ep._claude, ep._get_claude = saved_claude, saved_get
    # (1b) through the proxy, V0 and V1
    ep._get_claude = lambda: _ProxyClient(fake)
    try:
        v0 = await grade_once(ep, sample_row, ci, profile, "V0")
        v1 = await grade_once(ep, sample_row, ci, profile, "V1")
    finally:
        ep._get_claude = saved_get
    k0, k1 = v0["_kwargs"], v1["_kwargs"]
    assert k0 == live_kw, "V0 request differs from the unpatched function's request"
    assert json.dumps(k0, sort_keys=True, default=str) == json.dumps(live_kw, sort_keys=True, default=str)
    p0, p1 = k0["messages"][0]["content"], k1["messages"][0]["content"]
    assert p0.count(RULE4_ANCHOR) == 1, "rule-4 anchor not found exactly once in the live prompt"
    assert V1_BLOCK not in p0 and p1.count(V1_BLOCK) == 1
    assert p1.replace(V1_BLOCK, "") == p0, "V1 differs from V0 by more than the inserted block"
    assert p1.index(V1_BLOCK) == p0.index(RULE4_ANCHOR) + len(RULE4_ANCHOR)
    assert {k: v for k, v in k1.items() if k != "messages"} == {k: v for k, v in k0.items() if k != "messages"}
    assert k0["model"] == GROUNDED_GRADE_MODEL == ep.GROUNDED_GRADE_MODEL
    assert k0["max_tokens"] == max_tokens_for("ep_catalyst_grade")
    assert k0["tools"] == [ep._CATALYST_TOOL]
    assert k0["tool_choice"] == {"type": "tool", "name": "classify_catalyst"}
    return {"v0_equals_unpatched_request": True, "v1_is_v0_plus_block_only": True,
            "sample_row": sample_row["row_id"], "sample_prompt_sha_v0": sha(p0),
            "sample_prompt_sha_v1": sha(p1), "tool_chars": len(json.dumps(k0["tools"]))}


def est_tokens(chars: int) -> int:
    return int(chars / 3.2) + 1          # deliberately high (English prose runs ~4 chars/token)


def dry_order(rows: list[dict]) -> list[dict]:
    """--dry order: round-robin across groups (in row_id order), so a short dry run touches
    every group instead of only the oldest rows."""
    by = defaultdict(list)
    for r in rows:
        by[r["grp"]].append(r)
    out, groups = [], sorted(by)
    while any(by[g] for g in groups):
        for g in groups:
            if by[g]:
                out.append(by[g].pop(0))
    return out


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", default=DEFAULT_INPUTS)
    ap.add_argument("--mirror", default=DEFAULT_MIRROR)
    ap.add_argument("--dry", type=int, default=0, help="N rows, both variants, 1 run")
    ap.add_argument("--runs", type=int, default=0, help="full run: repeats per row and variant")
    ap.add_argument("--tier", choices=("core", "all"), default="core")
    ap.add_argument("--ext-runs", type=int, default=None,
                    help="repeats for tier=ext rows (default: same as --runs)")
    ap.add_argument("--fake-model", action="store_true",
                    help="$0: run the whole paid flow against the fake client (plumbing check)")
    ap.add_argument("--fake-tokens", default="4000,450", help="fake usage per call: in,out")
    ap.add_argument("--fake-fail-from", type=int, default=None, help="fake fails from call N on")
    ap.add_argument("--corpus", choices=("auto", "lean", "enriched"), default="auto")
    ap.add_argument("--cap", type=float, default=HARD_CAP_USD)
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--resume", action="store_true", help="skip calls already ok in --mirror")
    ap.add_argument("--estimate", action="store_true", help="$0: build every prompt, price it")
    ap.add_argument("--selftest", action="store_true", help="$0: seam proof on one row of each corpus path")
    ap.add_argument("--no-yf", action="store_true", help="stored profile fields, no yfinance")
    args = ap.parse_args()
    if args.cap > HARD_CAP_USD:
        raise SystemExit(f"--cap may not exceed the hard cap ${HARD_CAP_USD:.2f}")
    paid = not (args.estimate or args.selftest)      # --fake-model walks the paid flow at $0
    if not args.selftest and not (args.dry or args.runs):
        raise SystemExit("pick one of --dry N, --runs N (alone or with --estimate), or --selftest")

    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    from agents.market_intelligence import ep_detector as ep
    from shared import llm_samples
    from shared.llm_models import GROUNDED_GRADE_MODEL, cost_for_call, pricing_for
    from shared.output_ceilings import max_tokens_for

    orig_get_claude = install_stubs(ep)
    price = pricing_for(GROUNDED_GRADE_MODEL)
    max_out = max_tokens_for("ep_catalyst_grade")

    all_rows = load_inputs(args.inputs)
    if paid:
        if len(all_rows) != EXPECTED_ROWS:
            raise SystemExit(f"inputs: {len(all_rows)} rows, expected {EXPECTED_ROWS} — re-pull inputs.sql")
        missing = [f"{r['scan_date']} {r['ticker']}" for r in all_rows
                   if not r.get("found") and r["grp"].startswith(MUST_BE_FOUND)]
        if missing:
            raise SystemExit(f"inputs: event / named-control rows not in the table: {missing}")
    rows = [r for r in all_rows if args.tier == "all" or r["tier"] == "core"]
    if args.dry:
        rows = dry_order(rows)[: args.dry]
    runs = 1 if (args.dry or args.selftest) else args.runs
    ext_runs = runs if args.ext_runs is None else min(args.ext_runs, runs)

    def reps_for(r):
        return ext_runs if r["tier"] == "ext" else runs
    run_label = 0 if args.dry else None            # dry calls are run 0, never mixed with the real runs

    mirror = None
    done, profiles, prior_usd = set(), {}, 0.0
    if paid:
        if args.resume and os.path.exists(args.mirror):
            for line in open(args.mirror, encoding="utf-8"):
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if o.get("type") == "call":
                    prior_usd += float(o.get("cost_usd") or 0)      # the cap spans a resumed run
                    if o.get("status") == "ok":
                        done.add((o["row_id"], o["variant"], o["run"]))
                elif o.get("type") == "row" and o.get("profile"):
                    profiles[o["ticker"]] = o["profile"]
        mirror = open(args.mirror, "a" if args.resume else "w", encoding="utf-8")

    with llm_samples.capture_disabled():
        # rows → call inputs + frozen profiles
        plan = []
        for r in rows:
            ci = build_call_inputs(ep, r, args.corpus)
            if ci.get("skip"):
                emit({"type": "skip", "row_id": r["row_id"], "ticker": r["ticker"],
                      "date": r["scan_date"], "group": r["grp"], "reason": ci["skip"]}, mirror)
                continue
            prof = await get_profile(r, profiles,
                                     use_yf=paid and not args.no_yf and not args.fake_model)
            plan.append((r, ci, prof))
        if not plan:
            raise SystemExit("nothing to run")
        # The six 12-03 event names are his one label; a run that skips any of them cannot
        # answer the question, so stop before any money is spent.
        planned = {r["row_id"] for r, _, _ in plan}
        label_skipped = [f"{r['scan_date']} {r['ticker']}" for r in rows
                         if r["grp"] == "event_policy" and r["scan_date"] == "2026-12-03"
                         and r["row_id"] not in planned]
        if label_skipped and paid and not args.dry:
            raise SystemExit(f"12-03 label rows have no replayable corpus: {label_skipped}")

        # Seam proof on one row of EVERY corpus path in the plan (enriched / lean / headlines),
        # not just the first row — each path builds the prompt differently.
        proofs = {}
        for item in plan:
            pth = item[1]["path"]
            if pth not in proofs:
                proofs[pth] = await preflight(ep, orig_get_claude, *item)
        proof = proofs[plan[0][1]["path"]]
        ep_path = ep.__file__
        header = {
            "type": "header", "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "mode": "selftest" if args.selftest else "estimate" if args.estimate
                    else f"dry{args.dry}" if args.dry else f"runs{args.runs}",
            "tier": args.tier, "corpus_mode": args.corpus, "rows_in_file": len(all_rows),
            "rows_planned": len(plan), "runs": runs, "ext_runs": ext_runs,
            "fake_model": args.fake_model, "model": GROUNDED_GRADE_MODEL,
            "price_per_mtok": price, "max_tokens": max_out, "cap_usd": args.cap,
            "ep_detector_sha256": hashlib.sha256(open(ep_path, "rb").read()).hexdigest(),
            "rule4_anchor": RULE4_ANCHOR, "v1_block": V1_BLOCK, "seam_proof": proofs,
            "skipped_by_group": dict(Counter(r["grp"] for r in rows if r["row_id"] not in planned)),
            "paths": dict(Counter(ci["path"] for _, ci, _ in plan)),
            "profile_src": dict(Counter(p["_src"] for _, _, p in plan)),
        }
        emit(header, mirror)
        if args.selftest:
            log("selftest passed: " + json.dumps(proofs))
            return 0

        # every row's exact V0 / V1 prompt, built by the real function against the fake client
        ep._get_claude = lambda: _ProxyClient(_FakeClient())
        est_in = {}
        for r, ci, prof in plan:
            per = {}
            for v in RUN_VARIANTS:
                g = await grade_once(ep, r, ci, prof, v)
                per[v] = g["prompt_chars"]
            est_in[r["row_id"]] = per
            emit({"type": "row", "row_id": r["row_id"], "ticker": r["ticker"], "date": r["scan_date"],
                  "group": r["grp"], "tier": r["tier"], "path": ci["path"],
                  "first_seen_ny": r.get("first_seen_ny"), "grounded_len": r.get("grounded_len"),
                  "corpus_chars": len(ci["grounded_text"] or ""), "corpus_sha": sha(ci["grounded_text"] or ""),
                  "prompt_chars": per, "profile": prof,
                  "stored_grade_last": r.get("live_quality_last"), "stored_acting": r.get("shadow_tier_last"),
                  "stored_raw_grade": r.get("corpus_raw_grade"), "stored_rule": r.get("rule_last"),
                  "stored_deal_role": r.get("deal_role"), "stored_deal_status": r.get("deal_status"),
                  "stored_deal_consideration": r.get("deal_consideration")}, mirror)
        tool_tok = est_tokens(proof["tool_chars"]) + 400      # + the forced-tool system overhead
        n_calls = sum(reps_for(r) for r, _, _ in plan) * len(RUN_VARIANTS)

        def call_est(chars, out_tok):
            return cost_for_call(GROUNDED_GRADE_MODEL, est_tokens(chars) + tool_tok, out_tok)

        est_typ = sum(call_est(c, 450) * reps_for(r) for r, _, _ in plan
                      for c in est_in[r["row_id"]].values())
        est_max = sum(call_est(c, max_out) * reps_for(r) for r, _, _ in plan
                      for c in est_in[r["row_id"]].values())
        log(f"{len(plan)} rows, {n_calls} calls (runs {runs}, ext rows {ext_runs}); projected "
            f"${est_typ:.2f} at 450 output tokens/call, ceiling ${est_max:.2f} at max_tokens; "
            f"cap ${args.cap:.2f}")
        if args.estimate:
            emit({"type": "summary", "mode": "estimate", "tier": args.tier, "rows": len(plan),
                  "runs": runs, "ext_runs": ext_runs, "calls": n_calls,
                  "projected_usd": round(est_typ, 2), "ceiling_usd": round(est_max, 2)}, mirror)
            return 0

        # ── paid ──
        if args.fake_model:
            _FakeMessages.tokens = tuple(int(x) for x in args.fake_tokens.split(","))
            _FakeMessages.n, _FakeMessages.fail_from = 0, args.fake_fail_from
        real_client = _FakeClient() if args.fake_model else orig_get_claude()
        ep._get_claude = lambda: _ProxyClient(real_client)
        if prior_usd:
            log(f"resume: ${prior_usd:.2f} already spent per the mirror — counted against the cap")
        spent = {"usd": prior_usd, "reserved": 0.0, "calls": 0, "failed": 0, "consec_failed": 0, "capped": 0}
        results = defaultdict(lambda: defaultdict(list))       # row_id -> variant -> [grade]
        queue: asyncio.Queue = asyncio.Queue()
        for run in range(1, runs + 1):                          # run-major: a cap stop loses a repeat
            for r, ci, prof in plan:
                if run <= reps_for(r):
                    queue.put_nowait((run_label if run_label is not None else run, r, ci, prof))

        async def one(run, r, ci, prof, variant):
            if (r["row_id"], variant, run) in done:
                return
            reserve = call_est(est_in[r["row_id"]][variant], max_out) * 2   # two tries at the ceiling
            if spent["usd"] + spent["reserved"] + reserve > args.cap:
                spent["capped"] += 1
                return
            spent["reserved"] += reserve
            try:
                g, cost, tries = None, 0.0, 0
                for tries in range(1, 4):
                    g = await grade_once(ep, r, ci, prof, variant)
                    c = cost_for_call(GROUNDED_GRADE_MODEL, g["in_tok"], g["out_tok"],
                                      g["cache_write_tok"], g["cache_read_tok"])
                    if g["in_tok"] == 0:
                        if g["status"] == "ok":
                            # the cap is blind without usage — stop rather than spend uncounted
                            _STATE["abort"] = "an answered call reported 0 input tokens"
                        # a failure with no usage (the adapter raised before returning it) may
                        # still have been billed: count it at the ceiling
                        c = call_est(est_in[r["row_id"]][variant], max_out)
                        g["cost_assumed"] = True
                    cost += c
                    spent["usd"] += c
                    if g["status"] == "ok" or _STATE["abort"]:
                        break
                    if spent["usd"] + spent["reserved"] > args.cap:
                        break
                    await asyncio.sleep(5 * tries)
            finally:
                spent["reserved"] -= reserve
            g.pop("_kwargs", None)
            spent["calls"] += 1
            if g["status"] == "ok":
                spent["consec_failed"] = 0
                results[r["row_id"]][variant].append(g["grade"])
            else:
                spent["failed"] += 1
                spent["consec_failed"] += 1
                if spent["consec_failed"] >= 5:
                    _STATE["abort"] = _STATE["abort"] or "5 failed grades in a row"
            emit({"type": "call", "row_id": r["row_id"], "ticker": r["ticker"], "date": r["scan_date"],
                  "group": r["grp"], "tier": r["tier"], "variant": variant, "run": run,
                  "path": ci["path"], **g, "tries": tries, "cost_usd": round(cost, 6),
                  "spent_usd": round(spent["usd"], 4)}, mirror)

        async def worker():
            while not queue.empty() and not _STATE["abort"]:
                run, r, ci, prof = queue.get_nowait()
                await asyncio.gather(*(one(run, r, ci, prof, v) for v in RUN_VARIANTS))   # V0/V1 paired

        await asyncio.gather(*(worker() for _ in range(max(1, args.concurrency))))

        # summary: replayed V0 vs the stored grades, and V0 -> V1 by group (majority of runs)
        def majority(gs):
            # a tie (e.g. 1-1 after a failed repeat) is reported as such, never broken by call order
            top = Counter(gs).most_common(2)
            if not top:
                return None
            return "tie" if len(top) > 1 and top[0][1] == top[1][1] else top[0][0]

        trans, v0_vs_raw, v0_vs_last = defaultdict(Counter), Counter(), Counter()
        for r, ci, prof in plan:
            m0, m1 = majority(results[r["row_id"]]["V0"]), majority(results[r["row_id"]]["V1"])
            if m0 is None or m1 is None:
                continue
            trans[r["grp"]][f"{m0}->{m1}"] += 1
            if r.get("corpus_raw_grade"):
                v0_vs_raw["same" if r["corpus_raw_grade"] == m0 else "differs"] += 1
            if r.get("live_quality_last"):
                v0_vs_last["same" if r["live_quality_last"] == m0 else "differs"] += 1
        n_ok = spent["calls"] - spent["failed"]
        emit({"type": "summary", "mode": header["mode"], "calls": spent["calls"], "failed": spent["failed"],
              "not_run_cap": spent["capped"], "abort": _STATE["abort"], "spent_usd": round(spent["usd"], 4),
              "usd_per_ok_call": round(spent["usd"] / n_ok, 5) if n_ok else None,
              "projected_usd_624_calls": round(spent["usd"] / n_ok * 624, 2) if n_ok else None,
              "projected_usd_1224_calls": round(spent["usd"] / n_ok * 1224, 2) if n_ok else None,
              "v0_vs_stored_raw_grade": dict(v0_vs_raw), "v0_vs_stored_last_grade": dict(v0_vs_last),
              "v0_to_v1_by_group": {g: dict(c) for g, c in sorted(trans.items())},
              "side_effects_suppressed": dict(_STATE["side_effects"])}, mirror)
        log(f"done: {spent['calls']} calls, {spent['failed']} failed, {spent['capped']} not run (cap), "
            f"${spent['usd']:.2f} spent" + (f" — ABORTED: {_STATE['abort']}" if _STATE["abort"] else ""))
        return 2 if _STATE["abort"] else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
