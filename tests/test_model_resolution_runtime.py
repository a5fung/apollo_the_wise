"""#509 model auto-resolution — agents/market_intelligence/model_resolution.py's
runtime pieces: current_role_bindings/_role_source, the boot recorder, the
nightly refresh, and the NEW nightly eval-divergence guardrail.

Pins:
  1. current_role_bindings reports the RESOLVED value for a RESOLVED_ROLES role
     (not the plain static constant) — the boot recorder's whole point is to
     record the TRUE running value.
  2. _role_source is role-driven: a role outside RESOLVED_ROLES is always
     "static", regardless of what family its literal id happens to parse into.
  3. record_boot_resolution: baseline (first-ever) writes are audit-only, never
     Telegram'd; a REAL change writes + audits + Telegrams; a no-op boot writes
     nothing; the whole function never raises.
  4. refresh_model_resolution: first run records candidates without spamming
     Telegram (no prior binding to compare against); a genuine new release on a
     tier Telegrams + audits, and calls out any RESOLVED_ROLES role riding that
     tier; a disappeared-tier is accepted loudly; an empty models.list raises
     (so audit_wrap marks the run failed) without touching the cache.
  5. check_judge_eval_divergence: match -> silent; mismatch -> ONE notice per change, no eval ask (audit +
     Telegram), never a block; missing/corrupt record -> a loud error event,
     never a raise; a downstream exception is swallowed, never propagates.
"""
import asyncio
import json
import re
from unittest.mock import AsyncMock

import pytest

from agents.market_intelligence import model_resolution as mr
from shared import llm_models
from shared.model_resolver import TierResolution


def _run(coro):
    return asyncio.run(coro)


# ─── current_role_bindings / _role_source ───────────────────────────────────

def test_current_role_bindings_reports_resolved_value_for_judge(monkeypatch):
    fake = TierResolution("opus", "claude-opus-5", "cache", "2026-07-30T00:00:00+00:00", "")
    monkeypatch.setitem(llm_models._ROLE_RESOLUTIONS, "JUDGE_MODEL", fake)
    bindings = mr.current_role_bindings()
    assert bindings["JUDGE_MODEL"] == "claude-opus-5"
    assert bindings["THEME_MODEL"] == llm_models.THEME_MODEL


def test_role_source_static_for_non_resolved_role():
    """EVERY registry role is tracked now (operator 2026-07-31: "all models need
    a path to upgrade, nothing shall remain stale"), so the un-tracked branch has
    no real role left to exercise — assert it against a synthetic name instead of
    deleting the coverage. `_role_source` must degrade to "static", never raise,
    for anything it doesn't know.
    """
    assert llm_models.role_resolution("SOME_FUTURE_MODEL") is None
    assert llm_models.effective_model("SOME_FUTURE_MODEL") == ""
    source, note = mr._role_source("SOME_FUTURE_MODEL", "claude-whatever")
    assert source == "static"
    assert "not in RESOLVED_ROLES" in note



def test_role_source_reads_the_real_resolution(monkeypatch):
    fake = TierResolution("opus", "claude-opus-5", "cache", "2026-07-30T00:00:00+00:00", "some note")
    monkeypatch.setitem(llm_models._ROLE_RESOLUTIONS, "JUDGE_MODEL", fake)
    source, note = mr._role_source("JUDGE_MODEL", "claude-opus-5")
    assert source == "cache"
    assert note == "some note"


# ─── record_boot_resolution ──────────────────────────────────────────────────

def _mock_boot_deps(monkeypatch, bindings, prior: dict, audit=None, telegram=None):
    monkeypatch.setattr(mr, "runs_intelligence_jobs", lambda: True)
    monkeypatch.setattr(mr, "current_role_bindings", lambda: bindings)

    async def fake_latest(role):
        return {"model": prior[role]} if prior.get(role) is not None else None
    monkeypatch.setattr(mr, "get_latest_model_resolution", fake_latest)

    insert_mock = AsyncMock()
    monkeypatch.setattr(mr, "insert_model_resolution", insert_mock)
    audit_mock = audit if audit is not None else AsyncMock()
    monkeypatch.setattr(mr, "log_audit_event", audit_mock)
    tg_mock = telegram if telegram is not None else AsyncMock()
    monkeypatch.setattr(mr, "_send_telegram", tg_mock)
    return insert_mock, audit_mock, tg_mock


def test_boot_recorder_skips_when_not_intelligence_role(monkeypatch):
    monkeypatch.setattr(mr, "runs_intelligence_jobs", lambda: False)
    called = AsyncMock()
    monkeypatch.setattr(mr, "current_role_bindings", called)
    _run(mr.record_boot_resolution())
    called.assert_not_called()


def test_boot_recorder_baseline_is_audit_only_no_telegram(monkeypatch):
    bindings = {"JUDGE_MODEL": "claude-opus-4-8"}
    insert_mock, audit_mock, tg_mock = _mock_boot_deps(monkeypatch, bindings, prior={})
    _run(mr.record_boot_resolution())
    insert_mock.assert_awaited_once()
    assert insert_mock.await_args.args[3] is None  # prev_model
    fired = [c.args[0] for c in audit_mock.await_args_list]
    assert fired == ["model_resolution_baseline"]
    tg_mock.assert_not_awaited()


def test_boot_recorder_noop_when_unchanged(monkeypatch):
    bindings = {"JUDGE_MODEL": "claude-opus-4-8"}
    insert_mock, audit_mock, tg_mock = _mock_boot_deps(
        monkeypatch, bindings, prior={"JUDGE_MODEL": "claude-opus-4-8"})
    _run(mr.record_boot_resolution())
    insert_mock.assert_not_awaited()
    audit_mock.assert_not_awaited()
    tg_mock.assert_not_awaited()


def test_boot_recorder_real_change_writes_audits_and_telegrams(monkeypatch):
    bindings = {"JUDGE_MODEL": "claude-opus-5", "THEME_MODEL": llm_models.THEME_MODEL}
    insert_mock, audit_mock, tg_mock = _mock_boot_deps(
        monkeypatch, bindings, prior={"JUDGE_MODEL": "claude-opus-4-8", "THEME_MODEL": llm_models.THEME_MODEL})
    _run(mr.record_boot_resolution())
    insert_mock.assert_awaited_once()
    args = insert_mock.await_args.args
    assert args[0] == "JUDGE_MODEL" and args[1] == "claude-opus-5" and args[3] == "claude-opus-4-8"
    fired = [c.args[0] for c in audit_mock.await_args_list]
    # The ceilings sweep (2026-08-09) rides the same change event: JUDGE_MODEL has
    # registered output ceilings, so the drift audit fires right after the change one.
    assert fired == ["model_resolution_change", "output_ceilings_model_drift"]
    tg_mock.assert_awaited_once()
    text = tg_mock.await_args.args[0]
    # Operator-facing wording (operator 2026-07-31 "could use some better
    # formatting"): plain-words role names and versions, NOT our constants and
    # raw ids. Pins the intent, so a revert to the log-dump form fails here.
    assert "grading judge" in text and "Opus 4.8 → Opus 5" in text
    assert "JUDGE_MODEL" not in text and "claude-opus-5" not in text
    # Ceilings sweep section: the callers whose max_tokens was sized on the
    # outgoing model are named at the binding moment, not after the first cut.
    assert "sized on the previous model" in text
    assert "ep_grade_judge" in text and "mgmt_judge" in text
    assert "Undo:" in text  # rollback lever always mentioned


def test_boot_recorder_never_raises_on_db_failure(monkeypatch):
    monkeypatch.setattr(mr, "runs_intelligence_jobs", lambda: True)
    monkeypatch.setattr(mr, "current_role_bindings", lambda: {"JUDGE_MODEL": "x"})

    async def boom(role):
        raise RuntimeError("db down")
    monkeypatch.setattr(mr, "get_latest_model_resolution", boom)
    _run(mr.record_boot_resolution())  # must not raise


# ─── refresh_model_resolution ────────────────────────────────────────────────

LIVE_IDS = [
    "claude-opus-5", "claude-sonnet-5", "claude-fable-5",
    "claude-opus-4-8", "claude-opus-4-7", "claude-sonnet-4-6",
    "claude-opus-4-6", "claude-opus-4-5-20251101", "claude-haiku-4-5-20251001",
]


def _mock_refresh_deps(monkeypatch, tmp_path, ids, audit=None, telegram=None):
    monkeypatch.setenv("APOLLO_MODEL_RESOLUTION_CACHE", str(tmp_path / "cache.json"))
    monkeypatch.setenv("APOLLO_LLM_SAMPLE_DIR", str(tmp_path / "samples"))   # no replay samples

    async def fake_list_ids():
        return list(ids)
    monkeypatch.setattr(mr, "_list_model_ids", fake_list_ids)
    audit_mock = audit if audit is not None else AsyncMock()
    monkeypatch.setattr(mr, "log_audit_event", audit_mock)
    tg_mock = telegram if telegram is not None else AsyncMock()
    monkeypatch.setattr(mr, "_send_telegram", tg_mock)
    # The pre-adoption canary (2026-09-23) makes real API calls through the factory; these
    # tests are about the resolver's bookkeeping, so every release passes here. The canary's
    # own adopt/refuse paths are pinned in tests/test_model_compat_adapter.py.
    monkeypatch.setattr(mr, "_canary_model", AsyncMock(return_value=(True, "")))
    monkeypatch.setattr(mr, "audit_event_exists", AsyncMock(return_value=False))
    return audit_mock, tg_mock


def test_refresh_first_run_writes_cache_no_telegram(monkeypatch, tmp_path):
    audit_mock, tg_mock = _mock_refresh_deps(monkeypatch, tmp_path, LIVE_IDS)
    n = _run(mr.refresh_model_resolution())
    assert n == 3
    from shared.model_resolver import read_cache
    cache = read_cache(tmp_path / "cache.json")
    assert cache["resolved"] == {
        "opus": "claude-opus-5", "sonnet": "claude-sonnet-5", "haiku": "claude-haiku-4-5-20251001",
    }
    # first-ever record: audit fires (candidate discovered) but nothing to
    # compare against yet, so no Telegram noise on cold start.
    fired = [c.args[0] for c in audit_mock.await_args_list]
    assert fired.count("model_release_detected") == 3
    tg_mock.assert_not_awaited()


def test_refresh_new_release_telegrams_and_flags_judge(monkeypatch, tmp_path):
    from shared.model_resolver import write_cache
    write_cache({"opus": "claude-opus-4-8", "sonnet": "claude-sonnet-4-6",
                 "haiku": "claude-haiku-4-5-20251001"}, {}, cache_path=tmp_path / "cache.json")
    audit_mock, tg_mock = _mock_refresh_deps(monkeypatch, tmp_path, LIVE_IDS)
    _run(mr.refresh_model_resolution())
    # #690: ONE Telegram per tier adoption (opus AND sonnet move in LIVE_IDS), each carrying that
    # tier's replay digest — so two messages here, and the judge callout lives in the opus one.
    assert tg_mock.await_count == 2
    texts = [c.args[0] for c in tg_mock.await_args_list]
    text = next(t for t in texts if "Opus 4.8 → Opus 5" in t)
    assert "claude-opus-5" not in text
    # the callout is still RESOLVED_ROLES-driven, but named in plain words
    assert "grading judge" in text and "JUDGE_MODEL" not in text
    # 2026-09-22 — the EVAL caveat is GONE, by his ruling, and the notice itself is kept:
    # "I want to keep it to notify me when a model is updated, just not the eval." It now states
    # the no-eval rule and names the real guardrail instead. Pinned both ways, so the eval ask
    # cannot quietly come back in a later rewording.
    assert "No eval for a routine release" in text
    assert "grades HIGH" in text, "the notice no longer names the guardrail that replaced the eval"
    for banned in ("re-run the eval", "robustness eval", "did not cover", "accept it as-is"):
        assert banned not in text, f"the model-change notice is asking for an eval again: {banned!r}"
    assert "ADR-0030" not in text and "preflight_judge_eval_gate" not in text


def test_refresh_disappeared_tier_accepted_loudly(monkeypatch, tmp_path):
    from shared.model_resolver import write_cache
    write_cache({"opus": "claude-opus-99-fictional"}, {}, cache_path=tmp_path / "cache.json")
    audit_mock, tg_mock = _mock_refresh_deps(monkeypatch, tmp_path, LIVE_IDS)
    _run(mr.refresh_model_resolution())
    fired = [c.args[0] for c in audit_mock.await_args_list]
    assert "model_resolution_refresh_anomaly" in fired


def test_refresh_empty_listing_raises_and_leaves_cache_untouched(monkeypatch, tmp_path):
    cache_path = tmp_path / "cache.json"
    from shared.model_resolver import write_cache, read_cache
    write_cache({"opus": "claude-opus-4-8"}, {}, cache_path=cache_path)
    before = read_cache(cache_path)
    _mock_refresh_deps(monkeypatch, tmp_path, [])
    with pytest.raises(RuntimeError):
        _run(mr.refresh_model_resolution())
    assert read_cache(cache_path) == before


# ─── check_judge_eval_divergence ─────────────────────────────────────────────

def _mock_divergence_deps(monkeypatch, tmp_path, record: "dict | None",
                          running: str = "claude-opus-4-8", audit=None, telegram=None):
    monkeypatch.setattr(llm_models, "effective_model", lambda role: running)
    record_path = tmp_path / "judge_eval_pass_record.json"
    if record is not None:
        record_path.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(mr, "_EVAL_RECORD_PATH", record_path)
    audit_mock = audit if audit is not None else AsyncMock()
    monkeypatch.setattr(mr, "log_audit_event", audit_mock)
    tg_mock = telegram if telegram is not None else AsyncMock()
    monkeypatch.setattr(mr, "_send_telegram", tg_mock)
    return audit_mock, tg_mock


def test_divergence_silent_when_running_matches_evaluated(monkeypatch, tmp_path):
    audit_mock, tg_mock = _mock_divergence_deps(
        monkeypatch, tmp_path, {"judge_model": "claude-opus-4-8"}, running="claude-opus-4-8")
    _run(mr.check_judge_eval_divergence())
    audit_mock.assert_not_awaited()
    tg_mock.assert_not_awaited()


def _no_prior_notice(monkeypatch, rows=None):
    """The dedupe reads its own prior audit rows; default to 'never announced'."""
    import agents.market_intelligence.db as db
    async def _fake(event_type, summary):
        return any(r.get("summary") == summary for r in (rows or []))
    monkeypatch.setattr(db, "audit_event_exists", _fake)


def test_divergence_notifies_never_blocks_on_mismatch(monkeypatch, tmp_path):
    """A new model on the judge is still ANNOUNCED — he kept the notice (2026-09-22)."""
    _no_prior_notice(monkeypatch)
    audit_mock, tg_mock = _mock_divergence_deps(
        monkeypatch, tmp_path, {"judge_model": "claude-opus-4-8"}, running="claude-opus-5")
    _run(mr.check_judge_eval_divergence())  # must not raise — a notice, never a block
    audit_mock.assert_awaited_once()
    assert audit_mock.await_args.args[0] == "judge_model_eval_divergence"
    tg_mock.assert_awaited_once()
    text = tg_mock.await_args.args[0]
    assert "claude-opus-5" in text and "claude-opus-4-8" in text


def test_the_notice_never_asks_for_an_eval(monkeypatch, tmp_path):
    """⚠ HIS RULING, pinned as a negative. 2026-07-30: track the newest model per tier with
    guardrails after the switch. 2026-09-22, when Opus 5 -> 5.5 was announced and an eval was
    proposed: "Why eval? This is just normal model update, I thought we decided not to eval on
    model updates as that happens often." Then: "keep it to notify me when a model is updated,
    just not the eval." This notice used to say "Run the judge robustness eval to confirm
    quality (then bump JUDGE's pin)". It must never ask again — and it must say how to roll back,
    because that one edit is what makes tracking-without-an-eval safe."""
    _no_prior_notice(monkeypatch)
    audit_mock, tg_mock = _mock_divergence_deps(
        monkeypatch, tmp_path, {"judge_model": "claude-opus-5"}, running="claude-opus-5-5")
    _run(mr.check_judge_eval_divergence())
    text = tg_mock.await_args.args[0]
    for banned in ("robustness eval", "run the eval", "re-run", "confirm quality", "UNEVALUATED"):
        assert banned.lower() not in text.lower(), f"the notice is asking for an eval again: {banned!r}"
    assert "_TIER_OVERRIDES" in text, "the notice lost its one-edit rollback"
    detail = audit_mock.await_args.args[2]
    assert "run the judge robustness eval" not in detail, "the audit row still demands an eval"


def test_the_same_change_is_announced_ONCE_not_every_weeknight(monkeypatch, tmp_path):
    """⚠ THE NAG THIS FIXES. The check runs every weeknight at 6:09 PM and had no dedupe. With no
    eval ever re-run (his rule), the pass record never moves — so from the day a release binds it
    would have paged him EVERY WEEKNIGHT indefinitely. The second run for the same pair must be
    silent. Remove the dedupe and this fails on the second Telegram."""
    rows: list = []
    import agents.market_intelligence.db as db

    async def _fake(event_type, summary):
        return any(r["event_type"] == event_type and r["summary"] == summary for r in rows)
    monkeypatch.setattr(db, "audit_event_exists", _fake)

    async def _record(event_type, summary, detail="", **kw):
        rows.append({"event_type": event_type, "summary": summary})
    tg_mock = AsyncMock()
    _mock_divergence_deps(monkeypatch, tmp_path, {"judge_model": "claude-opus-5"},
                          running="claude-opus-5-5", audit=AsyncMock(side_effect=_record),
                          telegram=tg_mock)
    _run(mr.check_judge_eval_divergence())   # night 1 — announces
    _run(mr.check_judge_eval_divergence())   # night 2 — same pair, must stay quiet
    _run(mr.check_judge_eval_divergence())   # night 3
    assert tg_mock.await_count == 1, (
        f"the same model change paged {tg_mock.await_count} times — it is a nightly nag again"
    )


def test_a_NEW_release_is_announced_again(monkeypatch, tmp_path):
    """Once per change, not once ever: the NEXT release is a new pair and must be announced."""
    _no_prior_notice(monkeypatch, rows=[
        {"summary": "JUDGE_MODEL now on claude-opus-5-5; last evaluated model claude-opus-5"}])
    _, tg_mock = _mock_divergence_deps(
        monkeypatch, tmp_path, {"judge_model": "claude-opus-5"}, running="claude-opus-6")
    _run(mr.check_judge_eval_divergence())
    tg_mock.assert_awaited_once()


def test_a_failed_dedupe_lookup_SENDS_rather_than_goes_silent(monkeypatch, tmp_path):
    """His guardrail #2: a model change is a NOTIFIED event, never silent. If the dedupe read
    breaks, the direction is 'send a duplicate', never 'drop the change'."""
    import agents.market_intelligence.db as db

    async def _boom(event_type, summary):
        raise RuntimeError("db down")
    monkeypatch.setattr(db, "audit_event_exists", _boom)
    _, tg_mock = _mock_divergence_deps(
        monkeypatch, tmp_path, {"judge_model": "claude-opus-5"}, running="claude-opus-5-5")
    _run(mr.check_judge_eval_divergence())
    tg_mock.assert_awaited_once()


def test_divergence_missing_record_is_loud_not_silent(monkeypatch, tmp_path):
    audit_mock, tg_mock = _mock_divergence_deps(monkeypatch, tmp_path, None)
    _run(mr.check_judge_eval_divergence())
    audit_mock.assert_awaited_once()
    assert audit_mock.await_args.args[0] == "model_resolution_eval_check_error"
    tg_mock.assert_not_awaited()


def test_divergence_corrupt_record_is_loud_not_silent(monkeypatch, tmp_path):
    record_path = tmp_path / "judge_eval_pass_record.json"
    record_path.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(llm_models, "effective_model", lambda role: "claude-opus-4-8")
    monkeypatch.setattr(mr, "_EVAL_RECORD_PATH", record_path)
    audit_mock = AsyncMock()
    monkeypatch.setattr(mr, "log_audit_event", audit_mock)
    monkeypatch.setattr(mr, "_send_telegram", AsyncMock())
    _run(mr.check_judge_eval_divergence())
    audit_mock.assert_awaited_once()
    assert audit_mock.await_args.args[0] == "model_resolution_eval_check_error"


def test_divergence_never_raises_even_if_audit_write_fails(monkeypatch, tmp_path):
    _no_prior_notice(monkeypatch)
    audit_mock = AsyncMock(side_effect=RuntimeError("db down"))
    tg_mock = AsyncMock()
    _mock_divergence_deps(
        monkeypatch, tmp_path, {"judge_model": "claude-opus-4-8"}, running="claude-opus-5",
        audit=audit_mock, telegram=tg_mock,
    )
    _run(mr.check_judge_eval_divergence())  # must not raise


# ─── fallback-pin staleness (operator 2026-07-31: nothing shall remain stale) ─

def _dt(days_ago: int) -> str:
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


def test_stale_tier_pins_quiet_when_pin_equals_served():
    from shared import llm_models
    resolved = dict(llm_models._TIER_PINS)          # served == pinned everywhere
    changed = {t: _dt(400) for t in resolved}
    assert mr.stale_tier_pins(resolved, changed) == []


def test_stale_tier_pins_quiet_inside_the_grace_window():
    """A release that landed yesterday is NOT drift — the pin is allowed to lag
    while the new model is still being watched."""
    resolved = {"opus": "claude-opus-5"}
    assert mr.stale_tier_pins(resolved, {"opus": _dt(3)}) == []


def test_stale_tier_pins_reports_a_pin_left_behind_for_a_month():
    # SERVED must be a model the pin is NOT. Anchored on a hypothetical future id rather than a
    # real one: this asserts the drift MECHANISM, and pinning it to whatever opus id is current
    # made it silently stop testing anything the day the pin was bumped (2026-08-03).
    from shared import llm_models
    _future = "claude-opus-99"
    assert _future != llm_models.OPUS_PIN, "fixture must differ from the live pin"
    got = mr.stale_tier_pins({"opus": _future}, {"opus": _dt(45)})
    assert len(got) == 1
    tier, pin, served, days = got[0]
    assert (tier, pin, served) == ("opus", llm_models.OPUS_PIN, _future)
    assert days == 45


def test_stale_tier_pins_never_dates_drift_it_cannot_date():
    """No changed_at (first-ever record) or an unparseable one must NOT be
    reported — a guessed age would be fabricated evidence."""
    assert mr.stale_tier_pins({"opus": "claude-opus-99"}, {}) == []
    assert mr.stale_tier_pins({"opus": "claude-opus-99"}, {"opus": "not-a-date"}) == []


def _seed_cache(tmp_path, resolved, changed_at):
    """Write a prior resolution cache so the refresh has a real 'previous'."""
    from shared.model_resolver import write_cache
    return write_cache(resolved, changed_at, cache_path=tmp_path / "cache.json")


def test_refresh_pin_drift_is_SILENT_between_monthly_boundaries(monkeypatch, tmp_path):
    """Throttled 2026-07-31 (/simplify efficiency finding): the audit row used to
    be ungated, so once a pin drifted it inserted one row per stale tier per
    weekday FOREVER, each restating an identical fact. Both the row and the nudge
    now fire only on the monthly boundary. Day 45 is between boundaries -> silence.
    """
    audit, tg = AsyncMock(), AsyncMock()
    _seed_cache(tmp_path, {"opus": "claude-opus-5"}, {"opus": _dt(45)})
    _mock_refresh_deps(monkeypatch, tmp_path, LIVE_IDS, audit=audit, telegram=tg)

    _run(mr.refresh_model_resolution())

    assert [c for c in audit.await_args_list if c.args[0] == "model_pin_drift"] == []
    tg.assert_not_awaited()


def test_refresh_pin_drift_nudges_on_the_monthly_boundary(monkeypatch, tmp_path):
    """Day 60 IS a multiple of 30 -> the Telegram nudge renders. Pins the text
    the operator would actually receive, including that it says there is no live
    impact (bindings resolve at boot; only a models.list outage serves the pin).
    """
    from shared import llm_models
    audit, tg = AsyncMock(), AsyncMock()
    # The refresh RECOMPUTES the tier from the available ids, so the drift this test asserts only
    # exists if the catalogue offers something NEWER than the committed pin. Pinning the fixture to
    # a real id made it silently stop testing anything the day OPUS_PIN was bumped to opus-5
    # (2026-08-03) — served then equalled the pin and no drift could occur. A hypothetical future
    # id keeps this about the MECHANISM rather than about today's pin value.
    _ids = LIVE_IDS + ["claude-opus-99"]
    _seed_cache(tmp_path, {"opus": "claude-opus-99"}, {"opus": _dt(60)})
    _mock_refresh_deps(monkeypatch, tmp_path, _ids, audit=audit, telegram=tg)

    _run(mr.refresh_model_resolution())

    # the guardrail must be able to SPEAK — in production this branch first runs
    # ~30 days after a release, so nothing else proves it works
    drift = [c for c in audit.await_args_list if c.args[0] == "model_pin_drift"]
    assert len(drift) == 1, "the pin-drift audit row never fired"
    assert llm_models.OPUS_PIN in drift[0].args[1] and "60d behind" in drift[0].args[1]
    tg.assert_awaited_once()
    text = tg.await_args.args[0]
    assert "OPUS_PIN" in text and llm_models.OPUS_PIN in text and "claude-opus-5" in text
    assert "No live impact" in text


def test_refresh_is_silent_about_pins_that_are_current(monkeypatch, tmp_path):
    """No drift when the served id IS the pin — the guardrail must not cry wolf
    on the normal state, or its one real firing gets ignored."""
    from shared import llm_models
    audit, tg = AsyncMock(), AsyncMock()
    ids = [llm_models.OPUS_PIN, llm_models.SONNET_PIN, llm_models.HAIKU_PIN]
    _seed_cache(tmp_path, dict(llm_models._TIER_PINS),
                {t: _dt(400) for t in llm_models._TIER_PINS})
    _mock_refresh_deps(monkeypatch, tmp_path, ids, audit=audit, telegram=tg)

    _run(mr.refresh_model_resolution())

    assert [c for c in audit.await_args_list if c.args[0] == "model_pin_drift"] == []
    tg.assert_not_awaited()


# ─── message shape (operator 2026-07-31: "could use some better formatting") ──

def test_transitions_group_by_version_not_one_line_per_role():
    """The complaint: 11 roles moving between the SAME two versions rendered as
    11 near-identical SCREAMING_SNAKE lines. One block per transition instead."""
    changes = [(f"R{i}_MODEL", "claude-sonnet-4-6", "claude-sonnet-5") for i in range(9)]
    changes.append(("JUDGE_MODEL", "claude-opus-4-8", "claude-opus-5"))
    out = "\n".join(mr._render_transitions(changes))
    assert out.count("Sonnet 4.6 → Sonnet 5") == 1, "sonnet block rendered more than once"
    assert out.count("Opus 4.8 → Opus 5") == 1
    assert "claude-sonnet-5" not in out and "_MODEL" not in out


def test_strongest_tier_is_listed_first():
    """The judge moves the grade surface — it must not sit under nine sonnet roles."""
    out = mr._render_transitions([
        ("THEME_MODEL", "claude-sonnet-4-6", "claude-sonnet-5"),
        ("JUDGE_MODEL", "claude-opus-4-8", "claude-opus-5"),
    ])
    joined = "\n".join(out)
    assert joined.index("Opus") < joined.index("Sonnet")


def test_unlabelled_role_renders_readably_never_blank():
    """A role added later without a label must degrade, not vanish or crash."""
    out = "\n".join(mr._render_transitions([
        ("SOME_FUTURE_MODEL", "claude-opus-4-8", "claude-opus-5")]))
    assert "some future" in out


# ─── #690 pre-adoption replay of our own requests + per-role holds ───────────
# Fake SDK client behind the REAL transport adapter (wrap_client); samples written as the capture
# writes them, under REAL call-site keys, so the role comes from the committed call-site map.

from types import SimpleNamespace  # noqa: E402

from shared import llm_samples  # noqa: E402
from shared.llm_client import wrap_client  # noqa: E402

THEME_KEY = "agents.market_intelligence.theme_engine:_rename_theme_to_fit_cluster"   # THEME_MODEL
GRADE_KEY = "agents.market_intelligence.ep_detector:_classify_catalyst_claude"        # GROUNDED_GRADE_MODEL
GRADE_TOOL = {"name": "grade_catalyst", "input_schema": {
    "type": "object", "required": ["quality"],
    "properties": {"quality": {"type": "string"}, "analysis": {"type": "string"}}}}
# 2026-10-29: the committed sonnet pin (= the resolution FLOOR) is now claude-sonnet-5-5, and a hold below it is ignored
# at boot — so the held (OLD) model sits AT the pin and the newly-released tier model (NEW) above it.
OLD, NEW = "claude-sonnet-5-5", "claude-sonnet-6"


class _Block:
    def __init__(self, type, **kw):
        self.type = type
        for k, v in kw.items():
            setattr(self, k, v)


class _Resp:
    def __init__(self, content, stop_reason="end_turn", model=NEW):
        self.content, self.stop_reason, self.model = content, stop_reason, model
        self.usage = SimpleNamespace(input_tokens=1, output_tokens=1,
                                     cache_creation_input_tokens=0, cache_read_input_tokens=0)

    def model_copy(self, update=None):
        new = _Resp(self.content, self.stop_reason, self.model)
        for k, v in (update or {}).items():
            setattr(new, k, v)
        return new


class _Http(Exception):
    def __init__(self, status, message="boom"):
        super().__init__(message)
        self.status_code, self.message = status, message


class _ReplayFake:
    def __init__(self, behaviour):
        self.behaviour, self.calls = behaviour, []

    async def create(self, **kw):
        self.calls.append(kw)
        return self.behaviour(kw)


def _grade_answer(quality="high", analysis="a different paragraph of reasoning"):
    return _Resp([_Block("tool_use", id="t", name="grade_catalyst",
                         input={"quality": quality, "analysis": analysis})], "tool_use")


def _is_theme(kw):
    return "theme" in json.dumps(kw["messages"])


def _write_sample(tmp_path, key, role, *, model=OLD, request=None, answer=None, subject=""):
    d = tmp_path / "samples"
    d.mkdir(exist_ok=True)
    data = {"schema": 1, "key": key, "role": role, "skipped": {}, "samples": [{
        "captured_at": "2026-09-29T20:00:00+00:00", "model": model, "role": role,
        "replayable": True, "request": request, "answer": answer, "subject": subject}]}
    llm_samples._file_for(key, d).write_text(json.dumps(data), encoding="utf-8")


def _theme_and_grade_samples(tmp_path, *, grade_quality="moderate"):
    _write_sample(tmp_path, THEME_KEY, "THEME_MODEL",
                  request={"model": OLD, "max_tokens": 400,
                           "messages": [{"role": "user", "content": "rename this theme"}]},
                  answer={"stop_reason": "end_turn", "text": "AI Networking"})
    _write_sample(tmp_path, GRADE_KEY, "GROUNDED_GRADE_MODEL", subject="ABCD",
                  request={"model": OLD, "max_tokens": 900, "tools": [GRADE_TOOL],
                           "tool_choice": {"type": "tool", "name": "grade_catalyst"},
                           "messages": [{"role": "user", "content": "Ticker: ABCD grade it"}]},
                  answer={"stop_reason": "tool_use", "tool": "grade_catalyst",
                          "tool_input": {"quality": grade_quality, "analysis": "old reasoning"}})


def _replay_refresh(monkeypatch, tmp_path, behaviour, *, resolved=None, holds=None, ids=None):
    from shared.model_resolver import write_cache
    cache = tmp_path / "cache.json"
    monkeypatch.setenv("APOLLO_MODEL_RESOLUTION_CACHE", str(cache))
    monkeypatch.setenv("APOLLO_LLM_SAMPLE_DIR", str(tmp_path / "samples"))
    write_cache(resolved or {"opus": "claude-opus-5-5", "sonnet": OLD,
                             "haiku": "claude-haiku-4-5-20251001"},
                {}, cache_path=cache, role_holds=holds)
    listing = ids or ["claude-opus-5-5", NEW, OLD, "claude-haiku-4-5-20251001"]
    monkeypatch.setattr(mr, "_list_model_ids", AsyncMock(return_value=list(listing)))
    monkeypatch.setattr(mr, "_canary_model", AsyncMock(return_value=(True, "")))
    monkeypatch.setattr(mr, "audit_event_exists", AsyncMock(return_value=False))
    audit, tg = AsyncMock(), AsyncMock()
    monkeypatch.setattr(mr, "log_audit_event", audit)
    monkeypatch.setattr(mr, "_send_telegram", tg)
    fake = _ReplayFake(behaviour)
    monkeypatch.setattr(mr, "_replay_client", lambda: wrap_client(SimpleNamespace(messages=fake)))
    monkeypatch.setattr(mr, "_log_replay_spend", AsyncMock())
    return audit, tg, fake, cache


def _events(audit):
    return [c.args[0] for c in audit.await_args_list]


def test_a_refusing_role_is_held_while_the_tier_moves_for_the_others(monkeypatch, tmp_path):
    """(a) The 2026-09-28 shape: the new sonnet refuses our theme prompts. THEME_MODEL is HELD on
    Sonnet 5.5, the tier still moves for every other role, and the Telegram names the hold."""
    from shared.model_resolver import read_cache
    _theme_and_grade_samples(tmp_path, grade_quality="high")
    audit, tg, fake, cache = _replay_refresh(
        monkeypatch, tmp_path,
        lambda kw: _Resp([], "refusal") if _is_theme(kw) else _grade_answer("high"))
    _run(mr.refresh_model_resolution())

    data = read_cache(cache)
    assert data["resolved"]["sonnet"] == NEW                           # adopted for the others
    hold = data["role_holds"]["THEME_MODEL"]
    assert hold["model"] == OLD and hold["candidate"] == NEW and hold["error"] == "rename theme to fit cluster: refused"   # the failing JOB is named (2026-10-02)
    assert set(data["role_holds"]) == {"THEME_MODEL"}                  # the grader is NOT held
    assert len(fake.calls) == 2 * mr.REPLAY_RUNS and {c["model"] for c in fake.calls} == {NEW}
    assert "model_role_held" in _events(audit) and "model_replay_digest" in _events(audit)

    text = tg.await_args.args[0]
    assert text.split("\n")[0] == "⚠️ <b>PARTLY PASSED: Sonnet 6</b>"
    assert "Sonnet 5.5 → Sonnet 6" in text
    assert "theme discovery: <b>HELD</b> on Sonnet 5.5 — rename theme to fit cluster: refused" in text
    assert "catalyst grading: 1 same" in text
    assert "next deploy or restart" in text

    # at the next boot the hold is what THEME_MODEL binds to; its neighbours take the new model
    assert llm_models._resolve_for("THEME_MODEL", "sonnet", cache).model == OLD
    assert llm_models._resolve_for("GROUNDED_GRADE_MODEL", "sonnet", cache).model == NEW


def test_a_changed_decision_is_reported_never_held(monkeypatch, tmp_path):
    """(b) Every run answers; the grade's quality moved moderate → high. Adopted, nothing held,
    and the digest names the change — the free-text analysis is NOT compared."""
    from shared.model_resolver import read_cache
    _theme_and_grade_samples(tmp_path, grade_quality="moderate")
    audit, tg, fake, cache = _replay_refresh(
        monkeypatch, tmp_path,
        lambda kw: _Resp([_Block("text", text="AI Infra")]) if _is_theme(kw) else _grade_answer("high"))
    _run(mr.refresh_model_resolution())
    data = read_cache(cache)
    assert data["resolved"]["sonnet"] == NEW and data["role_holds"] == {}
    text = tg.await_args.args[0]
    assert "catalyst grading: 1 changed (quality moderate → high on ABCD)" in text
    assert "analysis" not in text
    assert "theme discovery: 1 text answer, not compared" in text
    detail = next(c.args[2] for c in audit.await_args_list if c.args[0] == "model_replay_digest")
    assert json.loads(detail)["keys"][0]["runs"][0]["verdict"] == "pass"


def test_an_unfinished_replay_adopts_nothing_on_that_tier(monkeypatch, tmp_path):
    """(c) The budget runs out before the tier's requests are judged: the tier keeps its old id
    tonight, an audit row is written and the operator is told once."""
    from shared.model_resolver import read_cache
    _theme_and_grade_samples(tmp_path)
    monkeypatch.setattr(mr, "REPLAY_BUDGET_S", 0.0)
    audit, tg, fake, cache = _replay_refresh(monkeypatch, tmp_path, lambda kw: _grade_answer())
    _run(mr.refresh_model_resolution())
    data = read_cache(cache)
    assert data["resolved"]["sonnet"] == OLD and "sonnet" not in data["changed_at"]
    assert data["role_holds"] == {}
    assert fake.calls == []
    assert "model_replay_budget_exhausted" in _events(audit)
    assert "model_release_detected" not in _events(audit)
    tg.assert_awaited_once()
    head, why = tg.await_args.args[0].split("\n")[:2]
    assert head == "⏳ <b>NOT ADOPTED YET: Sonnet 6</b>"
    assert why.startswith("The test ran out of time, so we stay on the current model")


def test_the_budget_alert_is_sent_once_not_nightly(monkeypatch, tmp_path):
    _theme_and_grade_samples(tmp_path)
    monkeypatch.setattr(mr, "REPLAY_BUDGET_S", 0.0)
    audit, tg, _fake, _cache = _replay_refresh(monkeypatch, tmp_path, lambda kw: _grade_answer())
    monkeypatch.setattr(mr, "audit_event_exists", AsyncMock(return_value=True))
    _run(mr.refresh_model_resolution())
    tg.assert_not_awaited()
    assert "model_replay_budget_exhausted" in _events(audit)          # the row is still written


def test_a_held_role_is_released_once_its_requests_pass(monkeypatch, tmp_path):
    """(d) Next night, no new release: the held role's own requests are replayed on the tier's
    model, pass, and the hold is released (Telegram + audit)."""
    from shared.model_resolver import read_cache
    _write_sample(tmp_path, THEME_KEY, "THEME_MODEL",
                  request={"model": OLD, "max_tokens": 400,
                           "messages": [{"role": "user", "content": "rename this theme"}]},
                  answer={"stop_reason": "end_turn", "text": "AI Networking"})
    held = {"THEME_MODEL": {"model": OLD, "since": "2026-09-29T22:08:00+00:00",
                            "error": "refused", "candidate": NEW}}
    audit, tg, fake, cache = _replay_refresh(
        monkeypatch, tmp_path, lambda kw: _Resp([_Block("text", text="AI Networking")]),
        resolved={"opus": "claude-opus-5-5", "sonnet": NEW, "haiku": "claude-haiku-4-5-20251001"},
        holds=held)
    _run(mr.refresh_model_resolution())
    assert read_cache(cache)["role_holds"] == {}
    assert {c["model"] for c in fake.calls} == {NEW} and len(fake.calls) == mr.REPLAY_RUNS
    assert "model_role_hold_released" in _events(audit)
    tg.assert_awaited_once()
    text = tg.await_args.args[0]
    assert "hold released" in text.lower() and "theme discovery" in text and "Sonnet 6" in text


def test_a_held_role_that_still_fails_stays_held_quietly(monkeypatch, tmp_path):
    from shared.model_resolver import read_cache
    _write_sample(tmp_path, THEME_KEY, "THEME_MODEL",
                  request={"model": OLD, "max_tokens": 400,
                           "messages": [{"role": "user", "content": "rename this theme"}]},
                  answer={"stop_reason": "end_turn", "text": "AI Networking"})
    held = {"THEME_MODEL": {"model": OLD, "since": "2026-09-29T22:08:00+00:00",
                            "error": "refused", "candidate": NEW}}
    audit, tg, _fake, cache = _replay_refresh(
        monkeypatch, tmp_path, lambda kw: _Resp([], "refusal"),
        resolved={"opus": "claude-opus-5-5", "sonnet": NEW, "haiku": "claude-haiku-4-5-20251001"},
        holds=held)
    _run(mr.refresh_model_resolution())
    kept = read_cache(cache)["role_holds"]["THEME_MODEL"]
    assert kept["model"] == OLD and kept["since"] == "2026-09-29T22:08:00+00:00"
    tg.assert_not_awaited()
    assert "model_role_hold_released" not in _events(audit)


def test_a_hold_is_not_released_while_one_request_never_gets_a_clean_run(monkeypatch, tmp_path):
    """Two THEME_MODEL requests: one passes, the other is overloaded on every run. The role stays
    held — a single passing key is not evidence the whole role works on the new model."""
    from shared.model_resolver import read_cache
    _write_sample(tmp_path, THEME_KEY, "THEME_MODEL",
                  request={"model": OLD, "max_tokens": 400,
                           "messages": [{"role": "user", "content": "rename this theme"}]},
                  answer={"stop_reason": "end_turn", "text": "AI Networking"})
    _write_sample(tmp_path, "agents.market_intelligence.theme_engine:_split_fat_theme", "THEME_MODEL",
                  request={"model": OLD, "max_tokens": 400,
                           "messages": [{"role": "user", "content": "split this fat theme"}]},
                  answer={"stop_reason": "end_turn", "text": "no split"})
    held = {"THEME_MODEL": {"model": OLD, "since": "2026-09-29T22:08:00+00:00",
                            "error": "refused", "candidate": NEW}}

    def respond(kw):
        if "split" in json.dumps(kw["messages"]):
            raise _Http(529, "overloaded_error")
        return _Resp([_Block("text", text="AI Networking")])
    audit, tg, _fake, cache = _replay_refresh(
        monkeypatch, tmp_path, respond,
        resolved={"opus": "claude-opus-5-5", "sonnet": NEW, "haiku": "claude-haiku-4-5-20251001"},
        holds=held)
    _run(mr.refresh_model_resolution())
    assert read_cache(cache)["role_holds"]["THEME_MODEL"]["model"] == OLD
    assert "model_role_hold_released" not in _events(audit)


def test_rate_limits_are_unjudged_never_a_hold(monkeypatch, tmp_path):
    from shared.model_resolver import read_cache
    _theme_and_grade_samples(tmp_path)

    def always_429(kw):
        raise _Http(429, "rate_limit_error")
    audit, tg, fake, cache = _replay_refresh(monkeypatch, tmp_path, always_429)
    _run(mr.refresh_model_resolution())
    data = read_cache(cache)
    assert data["resolved"]["sonnet"] == NEW and data["role_holds"] == {}
    assert len(fake.calls) == 2 * mr.REPLAY_RUNS * 2                   # each run retried once
    assert "could not be checked (HTTP 429 (twice))" in tg.await_args.args[0]


def test_a_4xx_after_the_adapter_holds_the_role(monkeypatch, tmp_path):
    from shared.model_resolver import read_cache
    _theme_and_grade_samples(tmp_path)

    def grade_rejected(kw):
        if _is_theme(kw):
            return _Resp([_Block("text", text="ok")])
        raise _Http(400, "prompt is too long")
    _audit, _tg, _fake, cache = _replay_refresh(monkeypatch, tmp_path, grade_rejected)
    _run(mr.refresh_model_resolution())
    hold = read_cache(cache)["role_holds"]["GROUNDED_GRADE_MODEL"]
    assert hold["error"].startswith("classify catalyst claude: rejected (HTTP 400)")


def test_only_samples_recorded_on_the_tiers_current_model_are_replayed(monkeypatch, tmp_path):
    _write_sample(tmp_path, THEME_KEY, "THEME_MODEL", model="claude-sonnet-4-6",
                  request={"model": "claude-sonnet-4-6", "max_tokens": 50,
                           "messages": [{"role": "user", "content": "rename this theme"}]},
                  answer={"stop_reason": "end_turn", "text": "x"})
    _audit, tg, fake, _cache = _replay_refresh(monkeypatch, tmp_path, lambda kw: _Resp([], "refusal"))
    _run(mr.refresh_model_resolution())
    assert fake.calls == []
    assert "no recent request to replay" in tg.await_args.args[0]


def test_role_is_held_is_any_failure_and_nothing_else():
    R = mr.RunResult
    assert mr.role_is_held([R(mr.PASS), R(mr.FAIL, "refused"), R(mr.PASS)])
    assert not mr.role_is_held([R(mr.PASS), R(mr.UNJUDGED, "HTTP 529 (twice)"), R(mr.PASS)])
    assert not mr.role_is_held([])


def test_decision_diff_compares_decisions_not_prose():
    old = {"tool": "t", "tool_input": {"tier": "MODERATE", "grade": 70, "direct": True,
                                       "tags": ["b", "a"], "rationale": "x",
                                       "headline": "y" * 60}}
    new = {"tool": "t", "tool_input": {"tier": "HIGH", "grade": 70.0, "direct": True,
                                       "tags": ["a", "b"], "rationale": "z",
                                       "headline": "w" * 60}}
    assert mr.decision_diff(old, new) == ("changed", ["tier MODERATE → HIGH"])
    assert mr.decision_diff(old, old) == ("same", [])
    assert mr.decision_diff({"text": "a"}, {"text": "b"}) == ("text", [])
    assert mr.decision_diff(old, {"tool": "other", "tool_input": {}})[1] == ["tool t → other"]


# ─── #690 review fixes: holds survive an absence, retired ids, transient classes, digest ─────────

ADOPTED = {"opus": "claude-opus-5-5", "sonnet": NEW, "haiku": "claude-haiku-4-5-20251001"}
NO_OLD = ["claude-opus-5-5", NEW, "claude-haiku-4-5-20251001"]          # models.list without OLD
HELD_THEME = {"THEME_MODEL": {"model": OLD, "since": "2026-09-29T22:08:00+00:00",
                              "error": "refused", "candidate": NEW}}


def _ok_text(kw):
    return _Resp([_Block("text", text="AI Networking")])


def _grade_sample_only(tmp_path):
    _write_sample(tmp_path, GRADE_KEY, "GROUNDED_GRADE_MODEL", subject="ABCD",
                  request={"model": OLD, "max_tokens": 900, "tools": [GRADE_TOOL],
                           "tool_choice": {"type": "tool", "name": "grade_catalyst"},
                           "messages": [{"role": "user", "content": "Ticker: ABCD grade it"}]},
                  answer={"stop_reason": "tool_use", "tool": "grade_catalyst",
                          "tool_input": {"quality": "high", "analysis": "old reasoning"}})


def test_a_hold_is_never_released_on_an_absence(monkeypatch, tmp_path):
    """A held role with NO recent request to replay keeps its hold — nobody asked it anything, so
    nothing shows it now works. Nothing is replayed, released, or sent."""
    from shared.model_resolver import read_cache
    audit, tg, fake, cache = _replay_refresh(monkeypatch, tmp_path, _ok_text,
                                             resolved=ADOPTED, holds=HELD_THEME)
    _run(mr.refresh_model_resolution())
    assert read_cache(cache)["role_holds"] == HELD_THEME            # untouched, `since` and all
    assert fake.calls == []
    assert "model_role_hold_released" not in _events(audit)
    tg.assert_not_awaited()


def test_the_digest_says_a_held_role_has_no_request_to_retest(monkeypatch, tmp_path):
    """Same hold on a night the tier moves: the digest line says why it is still held."""
    from shared.model_resolver import read_cache
    _grade_sample_only(tmp_path)                        # the grader has a sample; THEME_MODEL has none
    audit, tg, _fake, cache = _replay_refresh(monkeypatch, tmp_path, lambda kw: _grade_answer("high"),
                                              holds=HELD_THEME)
    _run(mr.refresh_model_resolution())
    data = read_cache(cache)
    assert data["resolved"]["sonnet"] == NEW and data["role_holds"] == HELD_THEME
    assert "model_role_hold_released" not in _events(audit)
    text = tg.await_args.args[0]
    assert "theme discovery: still HELD on Sonnet 5.5 — no recent request to re-test" in text


def test_a_hold_on_a_retired_model_is_released_and_the_operator_told(monkeypatch, tmp_path):
    """The held id left models.list: nothing to hold the role on. Released WITHOUT a replay (the
    model cannot be called), an audit row, and the Telegram names it — never 'still HELD'."""
    from shared.model_resolver import read_cache
    _write_sample(tmp_path, THEME_KEY, "THEME_MODEL",
                  request={"model": OLD, "max_tokens": 400,
                           "messages": [{"role": "user", "content": "rename this theme"}]},
                  answer={"stop_reason": "end_turn", "text": "AI Networking"})
    audit, tg, fake, cache = _replay_refresh(monkeypatch, tmp_path, _ok_text, resolved=ADOPTED,
                                             holds=HELD_THEME, ids=NO_OLD)
    _run(mr.refresh_model_resolution())
    assert read_cache(cache)["role_holds"] == {}
    assert fake.calls == []                                          # the retired id is not replayed
    row = next(c for c in audit.await_args_list if c.args[0] == "model_role_hold_released")
    assert f"held model {OLD} is no longer served" in row.args[1]
    tg.assert_awaited_once()
    text = tg.await_args.args[0]
    assert f"held model {OLD} is no longer served — moving to {NEW}" in text
    assert "theme discovery" in text and "HELD" not in text


def test_the_digest_never_says_held_on_a_retired_id(monkeypatch, tmp_path):
    """Same retirement on a night the tier moves: the digest carries the release line."""
    from shared.model_resolver import read_cache
    _grade_sample_only(tmp_path)
    audit, tg, _fake, cache = _replay_refresh(monkeypatch, tmp_path, lambda kw: _grade_answer("high"),
                                              holds=HELD_THEME, ids=NO_OLD)
    _run(mr.refresh_model_resolution())
    data = read_cache(cache)
    assert data["resolved"]["sonnet"] == NEW and data["role_holds"] == {}
    assert "model_role_hold_released" in _events(audit)
    assert tg.await_count == 1
    text = tg.await_args.args[0]
    assert f"theme discovery: held model {OLD} is no longer served — moving to {NEW}" in text
    assert "HELD" not in text


def test_a_failing_role_whose_current_model_is_retired_is_not_held(monkeypatch, tmp_path):
    """The tier's old id is gone AND the new model refuses the theme prompts: there is no id to
    hold the role on, so it moves with the tier, says so, and is never reported as HELD."""
    from shared.model_resolver import read_cache
    _theme_and_grade_samples(tmp_path, grade_quality="high")
    audit, tg, _fake, cache = _replay_refresh(
        monkeypatch, tmp_path,
        lambda kw: _Resp([], "refusal") if _is_theme(kw) else _grade_answer("high"), ids=NO_OLD)
    _run(mr.refresh_model_resolution())
    data = read_cache(cache)
    assert data["resolved"]["sonnet"] == NEW and data["role_holds"] == {}
    assert "model_role_hold_impossible" in _events(audit) and "model_role_held" not in _events(audit)
    text = tg.await_args.args[0]
    assert "theme discovery: <b>FAILED</b> on Sonnet 6 — rename theme to fit cluster: refused" in text
    assert "Sonnet 5.5 is no longer served" in text and "HELD" not in text


# ── classification of a replayed call, through the real replay path ──────────

def _replay_one(monkeypatch, behaviour, request=None):
    import time as _time
    monkeypatch.setattr(mr, "_log_replay_spend", AsyncMock())
    fake = _ReplayFake(behaviour)
    req = request or {"model": NEW, "max_tokens": 100,
                      "messages": [{"role": "user", "content": "hi"}]}

    async def go():
        return await mr._replay_run(SimpleNamespace(messages=fake), req, _time.monotonic() + 60,
                                    asyncio.Semaphore(1))
    return _run(go()), fake


_FORCED = {"model": NEW, "max_tokens": 100, "tools": [GRADE_TOOL],
           "tool_choice": {"type": "tool", "name": "grade_catalyst"},
           "messages": [{"role": "user", "content": "grade it"}]}


def test_a_structured_output_error_is_a_failure(monkeypatch):
    from shared.llm_client import StructuredOutputError

    def refused(kw):
        raise StructuredOutputError("the model refused to answer")

    def garbled(kw):
        raise StructuredOutputError("not the JSON the schema promised")
    r, fake = _replay_one(monkeypatch, refused)
    assert (r.verdict, r.error) == (mr.FAIL, "refused") and len(fake.calls) == 1   # no retry
    r, _ = _replay_one(monkeypatch, garbled)
    assert r.verdict == mr.FAIL and r.error.startswith("unreadable answer")


def test_a_refusal_names_its_category_when_the_api_gave_one(monkeypatch):
    """#693: 'refused' alone left him guessing; the category (stop_details.category) says whether
    the prompt asks the model to write its reasoning out. Both refusal paths carry it."""
    from shared.llm_client import StructuredOutputError

    def structured_refusal(kw):
        raise StructuredOutputError("model refused the request (stop_reason=refusal, "
                                    "category=reasoning_extraction)",
                                    refusal_category="reasoning_extraction")
    r, _ = _replay_one(monkeypatch, structured_refusal)
    assert (r.verdict, r.error) == (mr.FAIL, "refused (reasoning_extraction)")

    def plain_refusal(kw):
        resp = _Resp([], "refusal")
        resp.stop_details = SimpleNamespace(type="refusal", category="cyber", explanation=None)
        return resp
    r, _ = _replay_one(monkeypatch, plain_refusal)
    assert (r.verdict, r.error) == (mr.FAIL, "refused (cyber)")

    # no stop_details at all (the older fakes above): still the bare word, never an AttributeError
    r, _ = _replay_one(monkeypatch, lambda kw: _Resp([], "refusal"))
    assert (r.verdict, r.error) == (mr.FAIL, "refused")


def test_an_answer_cut_off_at_its_own_max_tokens_is_a_failure(monkeypatch):
    r, _ = _replay_one(monkeypatch, lambda kw: _Resp([_Block("text", text="partial")], "max_tokens"))
    assert r.verdict == mr.FAIL and "cut off at its own max_tokens (100)" in r.error


def test_a_tool_answer_missing_a_required_key_is_a_failure(monkeypatch):
    r, _ = _replay_one(
        monkeypatch,
        lambda kw: _Resp([_Block("tool_use", id="t", name="grade_catalyst",
                                 input={"analysis": "no quality given"})], "tool_use"),
        request=_FORCED)
    assert r.verdict == mr.FAIL and r.error == "tool answer missing quality"


def test_a_forced_tool_request_answered_in_text_is_a_failure(monkeypatch):
    r, _ = _replay_one(monkeypatch, lambda kw: _Resp([_Block("text", text="I think high")]),
                       request=_FORCED)
    assert r.verdict == mr.FAIL and r.error == "answered without the required tool call"


def test_empty_text_on_a_plain_request_is_a_failure(monkeypatch):
    r, _ = _replay_one(monkeypatch, lambda kw: _Resp([_Block("text", text="   ")]))
    assert r.verdict == mr.FAIL and r.error == "empty answer"
    r, _ = _replay_one(monkeypatch, lambda kw: _Resp([]))
    assert r.verdict == mr.FAIL and r.error == "empty answer"


class APITimeoutError(Exception):
    """Named like the SDK's class — the classifier goes by name (the SDK is stubbed in tests)."""


def _raises(exc):
    def behaviour(kw):
        raise exc
    return behaviour


@pytest.mark.parametrize("exc", [
    _Http(500, "internal"), _Http(503, "unavailable"), _Http(529, "overloaded"),
    _Http(408, "request timeout"), _Http(409, "conflict"), _Http(429, "rate limited"),
    APITimeoutError("timed out"),
], ids=["500", "503", "529", "408", "409", "429", "APITimeoutError"])
def test_transient_errors_are_retried_once_then_unjudged_never_a_failure(monkeypatch, exc):
    r, fake = _replay_one(monkeypatch, _raises(exc))
    assert r.verdict == mr.UNJUDGED and r.error.endswith("(twice)")
    assert len(fake.calls) == 2                                      # one retry, no more
    assert not mr.role_is_held([r])


@pytest.mark.parametrize("status", [408, 409])
def test_a_transient_error_that_clears_on_the_retry_is_judged_normally(monkeypatch, status):
    state = {"n": 0}

    def flaky(kw):
        state["n"] += 1
        if state["n"] == 1:
            raise _Http(status, "try again")
        return _Resp([_Block("text", text="AI Networking")])
    r, fake = _replay_one(monkeypatch, flaky)
    assert r.verdict == mr.PASS and len(fake.calls) == 2


@pytest.mark.parametrize("status", [400, 401, 403, 404, 413, 422])
def test_other_4xx_after_the_adapter_are_failures_without_a_retry(monkeypatch, status):
    r, fake = _replay_one(monkeypatch, _raises(_Http(status, "nope")))
    assert r.verdict == mr.FAIL and f"HTTP {status}" in r.error and len(fake.calls) == 1


def test_an_unknown_exception_is_unjudged_not_a_failure_and_not_retried(monkeypatch):
    r, fake = _replay_one(monkeypatch, _raises(RuntimeError("something odd")))
    assert r.verdict == mr.UNJUDGED and "RuntimeError" in r.error and len(fake.calls) == 1
    assert not mr.role_is_held([r])


# ── digest: a label that becomes prose is a change, not a skip ───────────────

def test_a_decision_field_that_becomes_free_text_is_reported_not_skipped():
    prose = "The catalyst is a multi-year contract that changes the revenue base materially."
    short = {"tool": "t", "tool_input": {"verdict": "HIGH", "headline": "x"}}
    long_ = {"tool": "t", "tool_input": {"verdict": prose, "headline": "x"}}
    assert mr.decision_diff(short, long_) == ("changed", ["verdict became free text"])
    assert mr.decision_diff(long_, short) == ("changed", ["verdict was free text, now HIGH"])
    # two long texts are still free text, and a field NAMED as free text is never compared
    other = {"tool": "t", "tool_input": {"verdict": prose + " More.", "headline": "x"}}
    assert mr.decision_diff(long_, other) == ("same", [])
    named = {"tool": "t", "tool_input": {"rationale": "yes"}}
    named_long = {"tool": "t", "tool_input": {"rationale": prose}}
    assert mr.decision_diff(named, named_long) == ("same", [])


def test_the_digest_line_names_the_field_that_became_prose():
    kr = mr.KeyReplay(
        "k", "GROUNDED_GRADE_MODEL", "ABCD",
        {"tool": "grade", "tool_input": {"quality": "high"}},
        [mr.RunResult(mr.PASS, "", {"tool": "grade", "tool_input": {"quality": "x" * 90}})])
    line = mr._role_counts_line("catalyst grading", [kr])
    assert "1 changed (quality became free text on ABCD)" in line



def test_a_hold_names_the_job_that_failed_not_just_the_role():
    """2026-10-02 practice release: THEME_MODEL spans discovery, assignment, splits and checks, and
    the digest said 'theme discovery: HELD — tool answer missing reason' when the SPLIT job had
    failed. The hold error now leads with the failing call site's function in plain words."""
    ok = mr.RunResult(mr.PASS)
    bad = mr.RunResult(mr.FAIL, "tool answer missing reason")
    replays = [
        mr.KeyReplay("agents.market_intelligence.theme_engine:_propose_assignment_batch",
                     "THEME_MODEL", "", {}, [ok, ok, ok]),
        mr.KeyReplay("agents.market_intelligence.theme_engine:_split_fat_theme",
                     "THEME_MODEL", "", {}, [bad, ok, ok]),
    ]
    assert mr._first_failure_by_job(replays) == "split fat theme: tool answer missing reason"
    assert mr._first_failure_by_job(replays[:1]) == ""


# ─── verdict-first headlines (operator 2026-12-21: "lead with good/pass or not") ─────────────────

def _key(role, *, verdict=None, old="moderate", new="moderate", key="a.b:job"):
    run = mr.RunResult(verdict or mr.PASS, "HTTP 529 (twice)" if verdict else "",
                       None if verdict else {"tool": "t", "tool_input": {"quality": new}})
    return mr.KeyReplay(key, role, "ABCD", {"tool": "t", "tool_input": {"quality": old}}, [run])


def _digest(replays=(), *, new_holds=None, retests=None, unholdable=None, retest_info=None,
            moved_untested=None):
    return mr._render_tier_digest("sonnet", OLD, NEW, OLD, list(replays), {}, new_holds or {},
                                  retests or {}, unholdable, retest_info, moved_untested)


HOLD = {"model": OLD, "error": "refused", "candidate": NEW}


def test_verdict_problem_when_a_job_cannot_be_held():
    lines = _digest(unholdable={"THEME_MODEL": HOLD}).split("\n")
    assert lines[0] == "❌ <b>PROBLEM: Sonnet 6</b>"
    assert lines[1] == ("1 job failed and will move to it anyway, because the old model is gone. "
                        f"{_untested(1)}")
    assert lines[4].startswith("Action: needs your attention")


def test_verdict_problem_outranks_a_held_job():
    text = _digest(unholdable={"THEME_MODEL": HOLD, "MATERIALITY_MODEL": HOLD},
                   new_holds={"GROUNDED_GRADE_MODEL": HOLD})
    assert text.split("\n")[0] == "❌ <b>PROBLEM: Sonnet 6</b>"
    assert text.split("\n")[1].startswith("2 jobs failed")


def test_verdict_partly_passed_for_a_new_hold_and_for_a_retest_still_held():
    lines = _digest([_key("GROUNDED_GRADE_MODEL")], new_holds={"THEME_MODEL": HOLD}).split("\n")
    assert lines[:2] == ["⚠️ <b>PARTLY PASSED: Sonnet 6</b>",
                         f"1 job stays on Sonnet 5.5; the rest move. {_untested(1, held=1)}"]
    still = {"retests": {"THEME_MODEL": ("held", "still HELD on Sonnet 5")},
             "retest_info": {"THEME_MODEL": ("claude-sonnet-5", 0)}}
    lines = _digest([_key("GROUNDED_GRADE_MODEL")], **still).split("\n")
    assert lines[:2] == ["⚠️ <b>PARTLY PASSED: Sonnet 6</b>",
                         f"1 job stays on Sonnet 5; the rest move. {_untested(1, held=1)}"]
    # nothing of the moving jobs was answered: a re-test still held is not a part-pass
    assert _digest(**still).split("\n")[:2] == [
        "⚠️ <b>FAILED ON SOME OF OUR WORK: Sonnet 6</b>",
        "1 job stays on Sonnet 5; the rest move unchecked."]


def test_verdict_not_fully_checked_never_renders_as_a_pass():
    replays = [_key("GROUNDED_GRADE_MODEL", verdict=mr.UNJUDGED),
               _key("THEME_MODEL", old="moderate", new="high")]
    lines = _digest(replays).split("\n")
    assert lines[0] == "⚠️ <b>PASSED, NOT FULLY CHECKED: Sonnet 6</b>"
    assert lines[1] == (f"1 of our 2 requests could not be checked. {_untested(2)} "
                        "1 answer changed, see below.")


def test_verdict_passed_counts_requests_and_changed_answers():
    lines = _digest([_key("GROUNDED_GRADE_MODEL"), _key("THEME_MODEL")]).split("\n")
    assert lines[:2] == ["✅ <b>PASSED: Sonnet 6</b>",
                         f"All 2 of our own requests worked. {_untested(2)}"]
    assert lines[2:6] == ["<b>Sonnet 5.5 → Sonnet 6</b> (sonnet tier)",
                          "Takes over at the next deploy or restart, never mid-session.",
                          "Action: none.", ""]
    one = _digest([_key("THEME_MODEL", new="high")]).split("\n")
    assert one[:2] == ["✅ <b>PASSED: Sonnet 6</b>",
                       f"Our own 1 request worked. {_untested(1)} 1 answer changed, see below."]
    # a released hold was re-tested: that is a try, not "nothing to try it on"
    released = _digest(retests={"THEME_MODEL": ("released", "hold released")},
                       retest_info={"THEME_MODEL": (OLD, 2)})
    assert released.split("\n")[:2] == ["✅ <b>PASSED: Sonnet 6</b>",
                                        f"All 2 of our own requests worked. {_untested(1)}"]


def test_verdict_basic_test_only_when_nothing_was_replayed():
    lines = _digest().split("\n")
    assert lines[:2] == ["✅ <b>PASSED THE BASIC TEST: Sonnet 6</b>",
                         "No recent request of ours to try it on."]


def test_verdict_nothing_switches_when_every_job_is_held():
    roles = [r for r, t in llm_models.RESOLVED_ROLES.items() if t == "sonnet"]
    lines = _digest(new_holds={r: HOLD for r in roles}).split("\n")
    assert lines[1] == f"{len(roles)} jobs stay on Sonnet 5.5; nothing moves."
    assert lines[3] == "Nothing switches for now."


def test_verdict_nothing_answered_is_never_a_pass():
    lines = _digest([_key("GROUNDED_GRADE_MODEL", verdict=mr.UNJUDGED),
                     _key("THEME_MODEL", verdict=mr.UNJUDGED)]).split("\n")
    assert lines[:2] == ["⚠️ <b>NOT TESTED ON OUR WORK: Sonnet 6</b>",
                         "It passed the basic check, but none of our 2 requests could be checked. "
                         f"{_untested(2)}"]
    one = _digest([_key("THEME_MODEL", verdict=mr.UNJUDGED)]).split("\n")
    assert "PASSED" not in one[0]
    assert one[1] == ("It passed the basic check, but our 1 request could not be checked. "
                      f"{_untested(1)}")


RETIRED = {"retests": {"THEME_MODEL": ("released", "held model is no longer served")},
           "moved_untested": {"THEME_MODEL"}}
MOVES = "1 job moves untested because its old model is gone."


def test_verdict_an_untested_move_is_never_a_plain_pass():
    lines = _digest([_key("GROUNDED_GRADE_MODEL")], **RETIRED).split("\n")
    assert lines[:2] == ["⚠️ <b>PASSED, NOT FULLY CHECKED: Sonnet 6</b>",
                         f"Our own 1 request worked. {MOVES} {_untested(1, moved=1)}"]
    lines = _digest(**RETIRED).split("\n")
    assert lines[:2] == ["⚠️ <b>NOT TESTED ON OUR WORK: Sonnet 6</b>",
                         f"It passed the basic check. {MOVES}"]


def test_verdict_an_untested_move_is_mentioned_beside_a_hold_or_a_failure():
    held = _digest(new_holds={"GROUNDED_GRADE_MODEL": HOLD}, **RETIRED).split("\n")
    assert held[:2] == ["⚠️ <b>FAILED ON SOME OF OUR WORK: Sonnet 6</b>",
                        f"1 job stays on Sonnet 5.5; the rest move unchecked. {MOVES}"]
    held = _digest([_key("MATERIALITY_MODEL")], new_holds={"GROUNDED_GRADE_MODEL": HOLD},
                   **RETIRED).split("\n")
    assert held[:2] == ["⚠️ <b>PARTLY PASSED: Sonnet 6</b>",
                        f"1 job stays on Sonnet 5.5; the rest move. {MOVES} "
                        f"{_untested(1, held=1, moved=1)}"]
    failed = _digest(unholdable={"GROUNDED_GRADE_MODEL": HOLD}, **RETIRED)
    assert failed.split("\n")[0] == "❌ <b>PROBLEM: Sonnet 6</b>"
    assert failed.split("\n")[1] == (
        f"1 job failed and will move to it anyway, because the old model is gone. {MOVES} "
        f"{_untested(1, moved=1)}")
    assert "Don't want it?" not in failed and "another model that is still served" in failed


def test_a_retired_hold_reaches_the_headline_through_the_refresh(monkeypatch, tmp_path):
    _write_sample(tmp_path, GRADE_KEY, "GROUNDED_GRADE_MODEL", model=NEW, subject="ABCD",
                  request={"model": NEW, "max_tokens": 900, "tools": [GRADE_TOOL],
                           "tool_choice": {"type": "tool", "name": "grade_catalyst"},
                           "messages": [{"role": "user", "content": "Ticker: ABCD grade it"}]},
                  answer={"stop_reason": "tool_use", "tool": "grade_catalyst",
                          "tool_input": {"quality": "high", "analysis": "old"}})
    newer = "claude-sonnet-7"
    _audit, tg, _fake, _cache = _replay_refresh(
        monkeypatch, tmp_path, lambda kw: _grade_answer("high"), resolved=ADOPTED, holds=HELD_THEME,
        ids=["claude-opus-5-5", newer, NEW, "claude-haiku-4-5-20251001"])
    _run(mr.refresh_model_resolution())
    assert tg.await_args.args[0].split("\n")[:2] == [
        "⚠️ <b>PASSED, NOT FULLY CHECKED: Sonnet 7</b>",
        f"Our own 1 request worked. {MOVES} {_untested(1, moved=1)}"]


# ─── the headline counts every job that moves, tested or not (2026-12-23) ────────────────────────

def _sonnet_roles():
    return sorted(r for r, t in llm_models.RESOLVED_ROLES.items() if t == "sonnet")


def _testable():
    return [r for r in _sonnet_roles() if r not in llm_samples.EXCLUDED_ROLES]


def _untested(n_tested, held=0, moved=0):
    """The expected coverage sentence when `n_tested` moving jobs had something to test."""
    total = len(_testable()) - held
    who = f"the other {total}" if held else f"{total}"
    return f"{total - n_tested - moved} of {who} jobs had nothing recent to test."


def test_verdict_every_job_held_is_a_fail():
    lines = _digest(new_holds={r: HOLD for r in _sonnet_roles()}).split("\n")
    n = len(_sonnet_roles())
    assert lines[:2] == ["❌ <b>FAILED ON OUR WORK: Sonnet 6</b>",
                         f"{n} jobs stay on Sonnet 5.5; nothing moves."]
    assert lines[3:5] == ["Nothing switches for now.",
                          "Action: none. Held jobs are re-checked every night."]


def test_verdict_a_hold_with_nothing_else_answered_is_not_partly_passed():
    lines = _digest([_key("THEME_MODEL", verdict=mr.FAIL),
                     _key("GROUNDED_GRADE_MODEL", verdict=mr.UNJUDGED)],
                    new_holds={"THEME_MODEL": HOLD}).split("\n")
    assert lines[:2] == [
        "⚠️ <b>FAILED ON SOME OF OUR WORK: Sonnet 6</b>",
        "1 job stays on Sonnet 5.5; the rest move unchecked. The other jobs' 1 request could not "
        f"be checked. {_untested(1, held=1)}"]
    # nothing at all tried on the movers: "unchecked" already says it
    lines = _digest(new_holds={"THEME_MODEL": HOLD}).split("\n")
    assert lines[:2] == ["⚠️ <b>FAILED ON SOME OF OUR WORK: Sonnet 6</b>",
                         "1 job stays on Sonnet 5.5; the rest move unchecked."]


def test_verdict_partly_passed_also_reports_what_the_moving_jobs_could_not_check():
    # the held job's own failed request is not counted again
    lines = _digest([_key("THEME_MODEL", verdict=mr.FAIL), _key("GROUNDED_GRADE_MODEL"),
                     _key("MATERIALITY_MODEL", verdict=mr.UNJUDGED)],
                    new_holds={"THEME_MODEL": HOLD}).split("\n")
    assert lines[:2] == [
        "⚠️ <b>PARTLY PASSED: Sonnet 6</b>",
        "1 job stays on Sonnet 5.5; the rest move. 1 of the other jobs' 2 requests could not be "
        f"checked. {_untested(2, held=1)}"]


def test_verdict_a_released_retest_counts_as_passed_beside_a_hold():
    lines = _digest(new_holds={"THEME_MODEL": HOLD},
                    retests={"GROUNDED_GRADE_MODEL": ("released", "hold released")},
                    retest_info={"GROUNDED_GRADE_MODEL": (OLD, 1)}).split("\n")
    assert lines[:2] == [
        "⚠️ <b>PARTLY PASSED: Sonnet 6</b>",
        f"1 job stays on Sonnet 5.5; the rest move. {_untested(1, held=1)}"]


def test_verdict_changed_answers_are_reported_beside_a_hold():
    lines = _digest([_key("GROUNDED_GRADE_MODEL", new="high")],
                    new_holds={"THEME_MODEL": HOLD}).split("\n")
    assert lines[:2] == [
        "⚠️ <b>PARTLY PASSED: Sonnet 6</b>",
        f"1 job stays on Sonnet 5.5; the rest move. {_untested(1, held=1)} "
        "1 answer changed, see below."]


def test_verdict_problem_also_names_the_held_job_and_the_moving_jobs_results():
    lines = _digest([_key("THEME_MODEL", verdict=mr.FAIL), _key("MATERIALITY_MODEL", verdict=mr.FAIL),
                     _key("GROUNDED_GRADE_MODEL", verdict=mr.UNJUDGED)],
                    new_holds={"MATERIALITY_MODEL": HOLD},
                    unholdable={"THEME_MODEL": HOLD}).split("\n")
    assert lines[:2] == [
        "❌ <b>PROBLEM: Sonnet 6</b>",
        "1 job failed and will move to it anyway, because the old model is gone. 1 job stays on "
        "Sonnet 5.5. The other jobs' 1 request could not be checked. "
        f"{_untested(2, held=1)}"]


def test_verdict_one_sampled_job_passes_and_says_how_many_had_nothing():
    lines = _digest([_key("THEME_MODEL")]).split("\n")
    assert lines[:2] == ["✅ <b>PASSED: Sonnet 6</b>",
                         f"Our own 1 request worked. {_untested(1)}"]


def test_verdict_everything_sampled_and_passed_adds_nothing():
    replays = [_key(r) for r in _testable()]
    lines = _digest(replays).split("\n")
    assert lines[:2] == ["✅ <b>PASSED: Sonnet 6</b>",
                         f"All {len(replays)} of our own requests worked."]


def test_verdict_every_testable_job_held_is_a_fail_though_chat_still_moves():
    # chat / ping jobs are never sampled, so never held: this is the total failure production can reach
    lines = _digest(new_holds={r: HOLD for r in _testable()}).split("\n")
    assert lines[:2] == ["❌ <b>FAILED ON OUR WORK: Sonnet 6</b>",
                         f"{len(_testable())} jobs stay on Sonnet 5.5; the rest move unchecked."]
    assert lines[3] == "Takes over at the next deploy or restart, never mid-session."


@pytest.mark.parametrize("kwargs", [
    {"replays": [("THEME_MODEL", None)]},
    {"replays": [("GROUNDED_GRADE_MODEL", None)], "new_holds": {"THEME_MODEL": HOLD}},
    {"replays": [("GROUNDED_GRADE_MODEL", None)],
     "retests": {"THEME_MODEL": ("released", "hold released — its tier is back on the held model")}},
    {"replays": [("GROUNDED_GRADE_MODEL", None)], **RETIRED},
], ids=["one-sampled", "with-hold", "moot-release", "retired"])
def test_the_headline_count_matches_the_bodys_no_recent_request_line(kwargs):
    kwargs = dict(kwargs)
    text = _digest([_key(r) for r, _ in kwargs.pop("replays")], **kwargs)
    listed = next(ln for ln in text.split("\n") if ln.startswith("• no recent request to replay: "))
    said = int(re.search(r"(\d+) of (?:the other )?\d+ jobs had nothing", text.split("\n")[1]).group(1))
    assert said == len(listed.split(": ", 1)[1].split(" · "))
