"""F3 dry-run harness (scripts/probes/_pqc_seed_dry_run_1204/seed_dry_run.py) — offline: no DB, no LLM.

Pins what makes the paid prod run safe and re-readable:
  1. every writer the called pieces can reach is patched before any touch, and a fixture night run
     through the REAL `_discover_new_themes_single` reaches none of the real writers;
  2. `--from-capture` re-renders the report with zero LLM clients and zero DB pools created;
  3. the running meter refuses a call that could pass the cap, before the call is made;
  4. stdin mode: argv comes from sys.argv[1:] and nothing reads __file__;
  5. the pure NOISE / MIXED classifier and the estimate formula.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from agents.market_intelligence import db as dbmod
from agents.market_intelligence import theme_engine as te
from agents.market_intelligence import spend_tracker
from agents.market_intelligence.universe import TICKER_DESC

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "probes" / "_pqc_seed_dry_run_1204" / "seed_dry_run.py"


def _load():
    spec = importlib.util.spec_from_file_location("seed_dry_run_1204", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


sdr = _load()


def _boom(label):
    async def _f(*a, **k):
        raise AssertionError(f"REAL WRITER REACHED: {label}")
    return _f


def _seed(tk, rank, close=3.0, sector="Technology", rs=None):
    s = {"ticker": tk, "sector": sector, "close": close, "ret_1w": 30.0, "weekly_rank": rank,
         "dollar_volume": 9e6, "weekly_seed": True}
    if rs is not None:
        s["rs_composite"] = rs
    return s


def _night_rec():
    return {
        "type": "night", "night": "2026-12-02", "as_of_tonight": "2026-12-02", "as_of_previous": "2026-12-01",
        "n_admitted": 4, "admitted_tickers": ["LAES", "QNT", "XNDU", "ZZZA"], "assigned_drop": [],
        "seeds": [_seed("LAES", 1, 3.1), _seed("QNT", 12, 14.0, rs=20.0), _seed("XNDU", 23, 2.2),
                  _seed("ZZZA", 30, 6.0, sector="Healthcare")],
        "existing_themes": [{"name": "Network Security", "stage": "Accelerating", "score": 78.0,
                             "tickers": ["NET", "ZS"]}],
        "covered": ["NET", "ZS"], "member_sectors": {"NET": "Technology", "ZS": "Technology"},
        "banned": [], "revalidated_out": [], "excluded": {"covered": [], "already_pooled": ["QBTS"]},
        "pooled_source": "fixture",
        # A weekly leader production already shows in its velocity pool: not a seed, but shown.
        "co_pooled": {"uncovered": [], "turner": [],
                      "velocity": [{"ticker": "QBTS", "rs_now": 55.0, "v1w": 9.0, "v2w": 4.0,
                                    "sector": "Technology", "weekly_rank": 24}]},
    }


# ═══ 1. no writes ════════════════════════════════════════════════════════════════════════════════

def test_guards_cover_every_writer_and_restore():
    sink = sdr.Sink()
    originals = {(m, a): getattr(sys.modules[m], a) for m, a, _ in sdr.GUARDED if m in sys.modules}
    restore = sdr.install_no_write_guards(sink)
    try:
        for mod_name, attr, _ in sdr.GUARDED:
            mod = sys.modules[mod_name]
            assert getattr(getattr(mod, attr), "_seed_dry_run_sink", False), f"{mod_name}.{attr} not patched"
        asyncio.run(te.log_audit_event("x", "y"))
        asyncio.run(dbmod.log_audit_event("x", "y"))
        asyncio.run(spend_tracker.log_anthropic_call_safe(model="m", caller="c", response=None))
        asyncio.run(dbmod.upsert_ticker_overrides_batch({"A": "b"}))
        assert len(sink.events) == 4
    finally:
        sdr.restore_guards(restore)
    for (m, a), orig in originals.items():
        assert getattr(sys.modules[m], a) is orig, f"{m}.{a} not restored"


def test_guard_list_holds_the_writers_discovery_and_descriptions_reach():
    names = {(m.rsplit(".", 1)[-1], a) for m, a, _ in sdr.GUARDED}
    for need in [("theme_engine", "log_audit_event"), ("db", "log_audit_event"),
                 ("db", "upsert_ticker_overrides_batch"), ("spend_tracker", "log_anthropic_call_safe"),
                 ("theme_engine", "_alarm_discovery_batch_lost"), ("llm_health", "maybe_alert_credit_exhausted"),
                 ("briefing", "send_telegram_message"), ("llm_client", "_audit_best_effort")]:
        assert need in names, need


def test_fixture_night_runs_real_discovery_and_reaches_no_real_writer(monkeypatch):
    # Real writers become tripwires FIRST; the guard must sit in front of every one of them.
    import importlib
    for mod_name, attr, is_async in sdr.GUARDED:
        if is_async:
            monkeypatch.setattr(importlib.import_module(mod_name), attr, _boom(attr))

    async def _no_pool():
        raise AssertionError("DB pool requested")
    monkeypatch.setattr(dbmod, "get_pool", _no_pool)
    for tk in ("LAES", "QNT", "XNDU", "ZZZA", "QBTS"):
        monkeypatch.setitem(TICKER_DESC, tk, f"Technology / Security — {tk} post-quantum chips")
    canned = [[{"name": "Post-Quantum Cryptography", "tickers": ["LAES", "QNT", "XNDU"], "thesis": "t"},
               {"name": "Momentum Grab Bag", "tickers": ["LAES", "QNT"], "thesis": "t2"}]]
    fake = sdr.FakeClient(canned)
    monkeypatch.setattr(te, "_anthropic_client", fake)

    sink = sdr.Sink()
    restore = sdr.install_no_write_guards(sink)
    try:
        rec = _night_rec()
        kept, thin = asyncio.run(sdr.discover_night(rec, {}))
    finally:
        sdr.restore_guards(restore)

    assert len(fake.requests) == 1                                   # ONE discovery call
    prompt = sdr._prompt_text(fake.requests[0])
    assert "WEEKLY LEADERS NOT IN ANY ACTIVE THEME" in prompt        # the production seed block
    assert "strength: unscored" in prompt and "RS 0," not in prompt.split("WEEKLY LEADERS")[1].split("RS LEADERS")[0]
    assert "Network Security" in prompt                              # the as-of-D board is the context
    vel = prompt.split("SUSTAINED MULTI-WEEK RS ACCELERATION")[1].split("WEEKLY LEADERS")[0]
    assert "- QBTS (" in vel                                         # co-pooled leader, in ITS pool
    assert "- QBTS (" not in prompt.split("WEEKLY LEADERS NOT IN ANY ACTIVE THEME")[1].split("RS LEADERS")[0]
    raw, _declined = sdr.last_report([sdr.fake_response(canned[0])])
    assert [t["name"] for t in raw] == ["Post-Quantum Cryptography", "Momentum Grab Bag"]
    assert [t["name"] for t in kept] == ["Post-Quantum Cryptography"]
    assert [t["name"] for t in thin] == ["Momentum Grab Bag"]        # production 3-name guard
    assert rec["n_shown"] == 5 and rec["n_seeds_shown"] == 4
    labels = {e[0] for e in sink.events}
    assert "spend_tracker.log_anthropic_call_safe" in labels and "theme_engine.log_audit_event" in labels


def test_discover_night_makes_no_call_when_no_seed_is_described(monkeypatch):
    fake = sdr.FakeClient()
    monkeypatch.setattr(te, "_anthropic_client", fake)
    rec = _night_rec()
    for s in rec["seeds"]:
        s["ticker"] = "QQ" + s["ticker"]            # no description anywhere
    kept, thin = asyncio.run(sdr.discover_night(rec, {}))
    assert (kept, thin, fake.requests) == ([], [], [])


# ═══ 2. --from-capture: zero LLM, zero DB ═══════════════════════════════════════════════════════

def test_from_capture_makes_zero_llm_calls_and_zero_db_reads(tmp_path, monkeypatch):
    import asyncpg
    import shared.llm_client as llm_client

    def _no(*a, **k):
        raise AssertionError("client or pool created in --from-capture")
    monkeypatch.setattr(te, "_get_anthropic_client", _no)
    monkeypatch.setattr(llm_client, "make_async_anthropic", _no)
    monkeypatch.setattr(dbmod, "get_pool", _no)
    monkeypatch.setattr(asyncpg, "create_pool", _no)
    monkeypatch.setattr(sdr, "run_live", _no)

    rec = _night_rec()
    for s in rec["seeds"]:
        s["desc"] = "Technology / Security — chips"
    rec["seeds"][3]["desc"] = "Healthcare / Biotech — drugs"
    rec["co_pooled"]["velocity"][0]["desc"] = "Technology / Security — quantum"
    rec["raw_themes"] = [{"name": "Post-Quantum Cryptography", "tickers": ["LAES", "QNT", "XNDU", "QBTS"],
                          "thesis": "pqc"},
                         {"name": "Speculative Movers", "tickers": ["LAES", "ZZZA", "NET"]}]
    rec["raw_declined"] = [{"tickers": ["ZZZA"], "reason": "alone"}]
    rec["returned_themes"] = [{"name": "Post-Quantum Cryptography", "tickers": ["LAES", "QNT", "XNDU"]}]
    rec["thin_dropped"] = []
    rec["n_shown"] = 4
    cap = tmp_path / "cap.jsonl"
    cap.write_text("\n".join(json.dumps(r) for r in [
        {"type": "meta", "nights": "2026-12-02:2026-12-02", "theme_model": "m", "estimate": {"total_usd": 0.2}},
        {"type": "llm_call", "night": "2026-12-02", "cost_usd": 0.12},
        rec]) + "\n{half a line")
    out = tmp_path / "r.md"
    assert sdr.main(["--from-capture", str(cap), "--report", str(out)]) == 0
    md = out.read_text()
    assert "## 2026-12-02" in md and "| LAES | 1 | $3.10 | yes |" in md
    assert "Mixed, seed + a name already in a theme: 1/2 = 50%" in md          # Speculative Movers + NET
    assert "Mixed, more than one industry or sector (a cross-industry catalyst group trips this too): 1/2 = 50%" in md
    assert "Mixed, seed + a name the model was not shown: 0/2 = 0%" in md     # QBTS was shown (co-pooled)
    assert "LAES*, QNT*, XNDU*, QBTS+" in md and "NET^" in md
    assert "LAES: seed on 1 night(s)" in md and "Post-Quantum Cryptography" in md
    assert "QBTS: seed on 0 night(s) (-); held out as already in a discovery pool: 2026-12-02 velocity" in md
    assert "actual spend $0.12" in md


def test_last_report_skips_a_truncated_partial():
    """Production discards a max_tokens response and forces a bounded retry; the report must read the
    retry, never the partial."""
    partial = sdr.fake_response([{"name": "Half", "tickers": ["A", "B"]}])
    partial.stop_reason = "max_tokens"
    retry = sdr.fake_response([{"name": "Whole", "tickers": ["A", "B", "C"]}])
    assert [t["name"] for t in sdr.last_report([retry, partial])[0]] == ["Whole"]
    assert sdr.last_report([partial])[0] == []


# ═══ 3. the meter ═════════════════════════════════════════════════════════════════════════════════

def test_recording_client_refuses_a_call_that_could_pass_the_cap():
    inner = sdr.FakeClient()
    written = []
    rc = sdr.RecordingClient(inner, written.append, max_usd=0.01, role_of_model={})
    kw = {"model": "claude-sonnet-5-5", "max_tokens": 8000,
          "messages": [{"role": "user", "content": [{"type": "text", "text": "x" * 3000}]}]}
    with pytest.raises(sdr.BudgetExceeded):
        asyncio.run(rc.create(**kw))
    assert rc.budget_hit and inner.requests == [] and written == []


def test_recording_client_captures_request_and_response():
    inner = sdr.FakeClient([[{"name": "A", "tickers": ["X", "Y"]}]])
    written = []
    rc = sdr.RecordingClient(inner, written.append, max_usd=5.0, role_of_model={"claude-sonnet-5-5": "discovery"})
    rc.night = "2026-11-20"
    asyncio.run(rc.create(model="claude-sonnet-5-5", max_tokens=100,
                          messages=[{"role": "user", "content": [{"type": "text", "text": "hello"}]}]))
    assert written[0]["type"] == "llm_call" and written[0]["night"] == "2026-11-20"
    assert written[0]["request"]["prompt"] == "hello" and written[0]["role"] == "discovery"
    assert written[0]["response"]["content"][0]["input"]["themes"][0]["name"] == "A"


# ═══ 4. stdin mode ════════════════════════════════════════════════════════════════════════════════

def test_stdin_mode_runs_as_python_dash(tmp_path):
    """The prod invocation shape: `python - ARGS < script` (no __file__ exists in that mode), from
    the repo root the container uses as cwd. --from-capture so it needs no DB or LLM."""
    import subprocess
    cap = tmp_path / "c.jsonl"
    cap.write_text(json.dumps({"type": "night", "night": "2026-12-02", "seeds": [], "raw_themes": []}) + "\n")
    out = tmp_path / "r.md"
    with open(SCRIPT) as fh:
        p = subprocess.run([sys.executable, "-", "--from-capture", str(cap), "--report", str(out)],
                           stdin=fh, cwd=str(REPO), capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    assert "## 2026-12-02" in p.stdout and out.read_text().strip() == p.stdout.strip()


def test_argv_parsing():
    a = sdr.parse_args(["--nights", "2026-11-18:2026-12-02"])
    assert sdr.parse_nights(a.nights) == (sdr.dt.date(2026, 11, 18), sdr.dt.date(2026, 12, 2))
    assert a.capture.startswith("/tmp/") and a.max_usd == 4.0
    with pytest.raises(ValueError):
        sdr.parse_nights("2026-12-02:2026-11-18")


# ═══ 5. pure pieces ═══════════════════════════════════════════════════════════════════════════════

def test_classify_theme_noise_and_mixed():
    sec = {"A": "Technology", "B": "Healthcare", "C": "Energy", "T": "Technology"}
    desc = {"A": "Technology / Semis — x", "B": "Healthcare / Biotech — y"}
    c = sdr.classify_theme({"name": "Speculative Momentum", "tickers": ["A", "B", "C", "T"]},
                           {"A", "B"}, {"T"}, sec, desc)
    assert c["noise"] and c["mixed"] and "seed+already-themed" in c["mixed_reasons"]
    assert "seed+name-not-shown" in c["mixed_reasons"] and c["naming_flag"].startswith("generic")
    shown = sdr.classify_theme({"name": "Q", "tickers": ["A", "C"]}, {"A"}, set(), {"A": "Technology", "C": "Technology"},
                               {}, pooled={"C"})
    assert shown["pooled_members"] == ["C"] and not shown["mixed"]       # a co-pooled name is not MIXED
    clean = sdr.classify_theme({"name": "Post-Quantum Cryptography", "tickers": ["A", "A2", "A3"]},
                               {"A", "A2", "A3"}, set(), {"A": "Technology", "A2": "Technology", "A3": "Technology"},
                               {"A": "Technology / Semis — x", "A2": "Technology / Semis — y"})
    assert not clean["noise"] and not clean["mixed"] and clean["passes_3_name_guard"]
    pair = sdr.classify_theme({"name": "P", "tickers": ["A", "B"]}, {"A"}, set(), sec, {})
    assert not pair["passes_3_name_guard"]


def test_industry_of_reads_the_ensure_descriptions_shape():
    assert sdr.industry_of("Technology / Software—Infrastructure — zero trust") == "Software—Infrastructure"
    assert sdr.industry_of("Copper & gold mining") is None and sdr.industry_of(None) is None


def test_estimate_formula():
    e = sdr.estimate_cost([3000], 0, 8000, {"input": 2.0, "output": 10.0}, 16, 2000, {"input": 1.0, "output": 5.0})
    # 1000 in-tok x $2 x 1.25 + 8000 x $10 = 0.0025 + 0.08; 2 chunks x (2000x$1 + 2000x$5) = 0.024
    assert e["per_night"][0] == {"in_tok": 1000, "usd": 0.0825}
    assert e["desc_chunks"] == 2 and e["desc_usd"] == 0.024 and e["total_usd"] == 0.1065


# ═══ 6. the live path end to end, offline (every DB read and the client faked) ═══════════════════

def _wire_live_offline(monkeypatch, canned):
    import shared.llm_client as llm_client

    class _Pool:
        async def close(self):
            pass

    async def _pool():
        return _Pool()

    async def _empty(*a, **k):
        return {}

    async def _nights(start, end):
        return [sdr.dt.date(2026, 12, 1), sdr.dt.date(2026, 12, 2)]

    async def _recon(d, *, yfinance):
        if d.isoformat() == "2026-12-01":
            return {"type": "night", "night": "2026-12-01", "skipped": "fixture: not a session"}
        return _night_rec()

    async def _no_pool():
        raise AssertionError("DB pool requested")

    def _no_client(**k):
        raise AssertionError("real client created")

    monkeypatch.setattr(sdr, "open_readonly_pool", _pool)
    monkeypatch.setattr(sdr, "trading_nights", _nights)
    monkeypatch.setattr(sdr, "reconstruct_night", _recon)
    monkeypatch.setattr(dbmod, "get_ticker_overrides", _empty)
    monkeypatch.setattr(dbmod, "get_all_theme_exclusions", _empty)
    monkeypatch.setattr(dbmod, "get_pool", _no_pool)
    for tk in ("LAES", "QNT", "XNDU", "ZZZA"):
        monkeypatch.setitem(TICKER_DESC, tk, f"Technology / Security — {tk} chips")
    fake = sdr.FakeClient(canned)
    monkeypatch.setattr(te, "_get_anthropic_client", lambda: fake)
    monkeypatch.setattr(te, "_anthropic_client", None)
    monkeypatch.setattr(llm_client, "make_async_anthropic", _no_client)
    return fake


def test_live_path_offline_estimate_only_makes_no_llm_call(tmp_path, monkeypatch):
    fake = _wire_live_offline(monkeypatch, [])
    rc = sdr.main(["--nights", "2026-12-01:2026-12-02", "--capture", str(tmp_path / "c.jsonl"),
                   "--report", str(tmp_path / "r.md"), "--estimate-only"])
    assert rc == 0 and fake.requests == [] and not (tmp_path / "c.jsonl").exists()


def test_live_path_offline_full_run_captures_and_reports(tmp_path, monkeypatch):
    canned = [[{"name": "Post-Quantum Cryptography", "tickers": ["LAES", "QNT", "XNDU"], "thesis": "pqc"}]]
    fake = _wire_live_offline(monkeypatch, canned)
    cap = tmp_path / "c.jsonl"
    rc = sdr.main(["--nights", "2026-12-01:2026-12-02", "--capture", str(cap), "--report", str(tmp_path / "r.md")])
    assert rc == 0 and len(fake.requests) == 1                     # one call: the 12-02 night only
    recs = sdr.load_capture(str(cap))
    kinds = [r["type"] for r in recs]
    assert kinds.count("llm_call") == 1 and kinds.count("meta") == 1
    night = [r for r in recs if r["type"] == "night" and r["night"] == "2026-12-02"][0]
    assert [t["name"] for t in night["raw_themes"]] == ["Post-Quantum Cryptography"]
    assert "Post-Quantum Cryptography" in (tmp_path / "r.md").read_text()
    # Re-run: 12-02 is in the capture, so no second paid call.
    fake.requests.clear()
    assert sdr.main(["--nights", "2026-12-01:2026-12-02", "--capture", str(cap),
                     "--report", str(tmp_path / "r.md")]) == 0
    assert fake.requests == []


# ═══ 7. review round 2: the seed-load cap, the production batch split, no LLM samples ════════════

from zoneinfo import ZoneInfo  # noqa: E402

_ETZ = ZoneInfo("America/New_York")


def _ts(h, m=0, day=2):
    return sdr.dt.datetime(2026, 12, day, h, m, tzinfo=_ETZ)


class _FakeConn:
    def __init__(self, rows):
        self.rows = rows

    async def fetch(self, sql, *args):
        return self.rows


def test_a_removal_after_the_seed_load_cap_is_not_counted():
    """Production's revalidated_out is the rescore pass only (before the seed load); a validation
    removal later on night D (post-assignment validation) must not exclude a seed or arm a ban."""
    cap = _ts(17, 10)
    rows = [{"ticker": "EARLY", "removed_at": _ts(17, 5)},
            {"ticker": "LATE", "removed_at": _ts(17, 40)}]
    assert asyncio.run(sdr.revalidated_out_on(_FakeConn(rows), sdr.dt.date(2026, 12, 2), cap)) == {"EARLY"}
    assert sdr.revalidated_from_rows(rows, None) == {"EARLY", "LATE"}      # uncapped = old behaviour
    # The ban's third distinct theme lands after the cap: no ban on D. Before the cap: banned.
    ban_rows = [{"ticker": "BAN", "theme_name": "A", "removed_at": _ts(17, 0, day=20 - 19)},
                {"ticker": "BAN", "theme_name": "B", "removed_at": _ts(12, 0)},
                {"ticker": "BAN", "theme_name": "C", "removed_at": _ts(17, 40)}]
    assert asyncio.run(sdr.banned_as_of(_FakeConn(ban_rows), sdr.dt.date(2026, 12, 2), 3, 30, cap)) == set()
    assert sdr.bans_from_rows(ban_rows, sdr.dt.date(2026, 12, 2), _ts(18, 0), 3, 30) == {"BAN"}
    # get_globally_banned_tickers' lower bound is NOW()-30d: a row 31 days before the cap is out.
    old = [dict(r) for r in ban_rows]
    old[0]["removed_at"] = cap - sdr.dt.timedelta(days=31)
    assert sdr.bans_from_rows(old, sdr.dt.date(2026, 12, 2), _ts(18, 0), 3, 30) == set()


def test_seed_cutoff_prefers_the_ban_row_then_the_first_discovery_call():
    ban, call = [_ts(17, 8)], [_ts(17, 20), _ts(17, 12)]
    c = sdr.pick_seed_cutoff(ban, call)
    assert c["at"] == _ts(17, 8) and c["source"] == "global_ticker_ban_active" and not c["note"]
    c = sdr.pick_seed_cutoff([], call)
    assert c["at"] == _ts(17, 12) and c["source"] == "theme_discovery_llm_call"
    # A manual daytime run's row is passed over for the nightly one.
    c = sdr.pick_seed_cutoff([_ts(11, 0), _ts(17, 9)], [])
    assert c["at"] == _ts(17, 9)
    c = sdr.pick_seed_cutoff([_ts(11, 0)], [])
    assert c["at"] == _ts(11, 0) and "first row used" in c["note"]
    # A daytime manual run's ban row does not beat the nightly run's discovery-call row.
    c = sdr.pick_seed_cutoff([_ts(11, 0)], [_ts(17, 15)])
    assert c["at"] == _ts(17, 15) and c["source"] == "theme_discovery_llm_call" and not c["note"]
    none = sdr.pick_seed_cutoff([], [])
    assert none["at"] is None and "WHOLE night" in none["note"]


def _leader(tk, sector, rs=90.0):
    return {"ticker": tk, "sector": sector, "rs_composite": rs}


def test_production_batches_split_a_cross_sector_group_and_the_report_says_so():
    # 30 uncovered leaders across sectors + 3 seeds: production makes 2 calls of <= 22.
    unc = ([_leader(f"E{i:02d}", "Energy") for i in range(12)]
           + [_leader(f"T{i:02d}", "Technology") for i in range(18)])
    board = [{"name": "Network Security", "stage": "Accelerating", "tickers": ["NET", "ZS"]}]
    src = {"leaders": [_leader("NET", "Technology", 85.0), *unc], "uncovered": unc, "velocity": [], "turner": []}
    seeds = [{"ticker": "LAES", "sector": "Utilities"}, {"ticker": "QNT", "sector": "Technology"},
             {"ticker": "XNDU", "sector": "Technology"}]
    pools = sdr.production_pools(src, board, placed={"T17"}, seeds=seeds)
    assert [e["ticker"] for e in pools["elite"]] == ["NET"] and pools["elite"][0]["_current_theme"] == "Network Security"
    assert "T17" not in {r["ticker"] for r in pools["uncovered"]}                 # assignment drop
    prod = sdr.production_batches(pools)
    assert prod["cap"] == te._DISCOVERY_LLM_BATCH_STOCKS and prod["n_calls"] == 2 and prod["n_candidates"] == 33
    assert prod["call_of"]["LAES"] != prod["call_of"]["QNT"]                      # sector-sorted boundary
    assert sdr.theme_call_split(["LAES", "QNT", "XNDU", "ZZZ"], prod).startswith("SPLIT across calls 1/2")
    assert "not a candidate: ZZZ" in sdr.theme_call_split(["LAES", "QNT", "XNDU", "ZZZ"], prod)
    assert prod["call_of"]["XNDU"] == prod["call_of"]["LAES"] == 2
    assert sdr.theme_call_split(["XNDU", "LAES"], prod) == "yes (call 2 of 2)"
    assert sdr.theme_call_split(["QNT"], None) == ""

    rec = _night_rec()
    rec["prod_batches"] = prod
    rec["seed_cutoff"] = {"at_et": None, "source": None, "note": "no ban row — WHOLE night", "n_rows": 0}
    rec["raw_themes"] = [{"name": "Post-Quantum Cryptography", "tickers": ["LAES", "QNT", "XNDU"]},
                         {"name": "Quantum pair", "tickers": ["XNDU", "LAES", "QBTS"]}]
    md = sdr.render_report([rec])
    assert "themes whose members would be split across production calls: 1 of 2" in md
    assert "they would NOT all share one production call" in md
    assert "⚠ no ban row — WHOLE night" in md
    # A capture from before the split still renders.
    old = _night_rec()
    old["raw_themes"] = rec["raw_themes"]
    md_old = sdr.render_report([old])
    assert "n/a (capture predates the split)" in md_old and "split across production calls: 0 of 0" in md_old


def test_paid_calls_run_with_llm_sample_capture_disabled(tmp_path, monkeypatch):
    from shared import llm_samples
    canned = [[{"name": "Post-Quantum Cryptography", "tickers": ["LAES", "QNT", "XNDU"], "thesis": "pqc"}]]
    fake = _wire_live_offline(monkeypatch, canned)
    seen = []
    orig_create = fake.create

    async def _create(**kw):
        seen.append(llm_samples.capture_is_disabled())
        return await orig_create(**kw)
    fake.create = _create
    rc = sdr.main(["--nights", "2026-12-01:2026-12-02", "--capture", str(tmp_path / "c.jsonl"),
                   "--report", str(tmp_path / "r.md")])
    assert rc == 0
    # The $0 dry pass uses its own FakeClient; this client is the paid one: recorded with capture OFF.
    assert seen == [True]
    assert llm_samples.capture_is_disabled() is False


class _ReconConn:
    """Dispatches on SQL text; the cooldown fetches return ALL fixture rows (the date window is
    SQL-side) so the cap is the only thing that can keep a late removal out."""

    def __init__(self, audit, cooldowns):
        self.audit, self.cooldowns = audit, cooldowns

    async def fetch(self, sql, *args):
        if "FROM mi_audit_log" in sql and "event_type IN" in sql:
            return self.audit
        if "FROM mi_audit_log" in sql:
            return []                                    # shown/declined fallback: unused
        if "FROM mi_validation_cooldowns" in sql:
            return self.cooldowns
        if "FROM mi_themes" in sql and "DISTINCT ON" in sql:
            return [{"name": "Network Security", "stage": "Accelerating", "score": 70.0,
                     "tickers": ["NET", "ZS"], "theme_date": sdr.dt.date(2026, 12, 1)}]
        if "FROM mi_themes" in sql:
            return []
        raise AssertionError(f"unexpected SQL: {sql[:80]}")


def _wire_recon(monkeypatch, audit, cooldowns):
    from unittest.mock import AsyncMock

    class _Acq:
        def __init__(self, conn):
            self.conn = conn

        async def __aenter__(self):
            return self.conn

        async def __aexit__(self, *a):
            return False

    conn = _ReconConn(audit, cooldowns)

    class _P:
        def acquire(self):
            return _Acq(conn)

    async def _pool():
        return _P()

    def _w(tk, rank):
        return {"ticker": tk, "rank": rank, "close": 3.0, "ret_1w": 40.0, "dollar_volume": 8e6,
                "sector": "Technology", "name": tk, "as_of": "2026-12-02"}
    tonight = [_w("LAES", 1), _w("QNT", 2), _w("EARLY", 3)]
    previous = [dict(r, as_of="2026-12-01") for r in tonight]

    async def _weekly(as_of, limit=50, include_deal_pinned=False, sessions_back=0):
        return list(previous if sessions_back else tonight)
    monkeypatch.setattr(dbmod, "get_pool", _pool)
    monkeypatch.setattr(dbmod, "get_rs_weekly_leaders", _weekly)
    leaders = [{"ticker": f"L{i:02d}", "sector": "Energy", "rs_composite": 95.0} for i in range(25)]
    monkeypatch.setattr(dbmod, "get_rs_leaders", AsyncMock(return_value=leaders))
    monkeypatch.setattr(dbmod, "get_rs_velocity", AsyncMock(return_value=[]))
    monkeypatch.setattr(dbmod, "get_rs_turners", AsyncMock(return_value=[]))
    monkeypatch.setattr(dbmod, "get_rs_for_tickers", AsyncMock(return_value={}))
    monkeypatch.setattr(dbmod, "get_sectors_batch", AsyncMock(return_value={}))


def test_reconstruct_night_applies_the_cap_and_builds_the_batch_split(monkeypatch):
    """The real reconstruct_night, offline: the cap reaches the seed admission and the ban, and the
    production partition is wired in."""
    cap = _ts(17, 10)
    audit = [{"event_type": "global_ticker_ban_active", "created_at": cap}]
    cooldowns = [  # rows carry theme_name for the ban fetch; the revalidated fetch ignores it
        {"ticker": "EARLY", "theme_name": "X", "removed_at": _ts(17, 5)},
        {"ticker": "LAES", "theme_name": "Y", "removed_at": _ts(17, 40)},   # post-assignment validation
        {"ticker": "QNT", "theme_name": "A", "removed_at": _ts(9, 0, day=1)},
        {"ticker": "QNT", "theme_name": "B", "removed_at": _ts(12, 0)},
        {"ticker": "QNT", "theme_name": "C", "removed_at": _ts(17, 30)},    # 3rd theme after the cap
    ]
    _wire_recon(monkeypatch, audit, cooldowns)
    rec = asyncio.run(sdr.reconstruct_night(sdr.dt.date(2026, 12, 2), yfinance=False))
    assert rec["revalidated_out"] == ["EARLY", "QNT"]       # QNT's 12:00 removal is before the cap
    assert rec["banned"] == []
    assert "LAES" in rec["admitted_tickers"] and "EARLY" not in rec["admitted_tickers"]
    assert rec["seed_cutoff"]["source"] == "global_ticker_ban_active" and rec["seed_cutoff"]["at_et"]
    prod = rec["prod_batches"]
    assert prod["cap"] == 22 and prod["n_candidates"] == 26 and prod["n_calls"] == 2
    assert "LAES" in prod["call_of"] and "EARLY" not in prod["call_of"]

    # No audit row at all: uncapped, and the report says so.
    _wire_recon(monkeypatch, [], cooldowns)
    rec2 = asyncio.run(sdr.reconstruct_night(sdr.dt.date(2026, 12, 2), yfinance=False))
    assert rec2["seed_cutoff"]["at_et"] is None and "WHOLE night" in rec2["seed_cutoff"]["note"]
    assert "LAES" in rec2["revalidated_out"] and rec2["banned"] == ["QNT"]
    rec2["raw_themes"] = []
    assert "⚠ no global_ticker_ban_active and no theme_discovery_llm_call row" in sdr.render_report([rec2])
