"""#509 model auto-resolution — shared/llm_models.py's opt-in runtime layer.

Pins the design fork this card resolved: `scripts/preflight_judge_eval_gate.py`
runs on the HOST at deploy time and re-parses this file's SOURCE with `ast` — a
value computed by calling code is invisible to it. So:

  1. OPUS/SONNET/HAIKU and every role binding derived from them (JUDGE_MODEL
     included) MUST stay plain literals — never reassigned via the resolver.
     (tests/test_preflight_judge_eval_gate.py::test_extract_live_keys_matches_
     the_real_module_hash is the AST-level pin for this; these tests pin the
     runtime-value side.)
  2. Auto-resolution lives ENTIRELY behind `effective_model`/`role_resolution`,
     driven by the opt-in `RESOLVED_ROLES` map — untouched roles are
     byte-identical to their plain constant, always.
  3. `tier_of` recognises any concrete id in a tracked family (parser-based),
     not just the three pinned literals.
  4. `pricing_for` falls back to a resolved id's TIER rate (not the flat
     DEFAULT) when the exact id isn't in PRICING_PER_MTOK yet.
"""
from shared import llm_models
from shared.model_resolver import TierResolution


# ─── The gate constraint: constants stay plain literals ─────────────────────

def test_tier_constants_are_plain_literal_pins():
    # The committed FAIL-SAFE FLOOR: this assertion moves WITH a deliberate bump and fails loudly on an accidental one.
    assert llm_models.OPUS == llm_models.OPUS_PIN == "claude-opus-5-5"
    assert llm_models.SONNET == llm_models.SONNET_PIN == "claude-sonnet-5-5"
    assert llm_models.HAIKU == llm_models.HAIKU_PIN == "claude-haiku-5-5"


def test_judge_model_is_the_plain_pin_alias():
    # This is the exact value the AST-based deploy gate reads — it must be a
    # source-level literal-or-alias chain, never a call result.
    assert llm_models.JUDGE_MODEL == llm_models.OPUS_PIN


# ─── RESOLVED_ROLES scope ────────────────────────────────────────────────────

def _role_constants():
    """Every `*_MODEL` role binding the registry defines, by introspection.

    Introspected, NOT hand-listed — a hand-list is the same rot it is meant to
    catch (a role added next month wouldn't be in it).
    """
    return {n: v for n, v in vars(llm_models).items()
            if n.endswith("_MODEL") and isinstance(v, str)}


def test_EVERY_role_has_an_upgrade_path():
    """THE gate. Operator 2026-07-31: "all models need a path to upgrade,
    nothing shall remain stale."

    A role in the registry but absent from RESOLVED_ROLES is FROZEN FOREVER —
    nothing on earth would ever advance it. That is exactly the rot this card
    exists to kill (theme advisor stranded on opus-4-6 while the judge moved to
    opus-4-8; the metrics extractor sat on a sonnet-4-5 pin flagged 2026-06-09
    and never revisited).

    Fails on the NEXT role someone adds without opting it in. That is the point:
    the upgrade path is now a default you must not forget, not a favour.
    """
    missing = sorted(set(_role_constants()) - set(llm_models.RESOLVED_ROLES))
    assert not missing, (
        f"role(s) with NO upgrade path — they can never advance: {missing}. "
        "Add each to RESOLVED_ROLES with its tier."
    )


def test_no_role_falls_back_to_a_superseded_pin():
    """The other half of stale: a role can be tracked and STILL name an old id
    as its offline fallback (METRICS_EXTRACTION_MODEL = SONNET_4_5 did exactly
    that until 2026-07-31). Every role must bind to a CURRENT tier pin, so a
    resolver outage degrades to today's model, not to 2025's.
    """
    current = {llm_models.OPUS, llm_models.SONNET, llm_models.HAIKU}
    # An explicit _ROLE_OVERRIDES pin is the deliberate rollback lever, not a stale fallback;
    # test_role_model_overrides.py owns it.
    pinned = {r for r, v in llm_models._ROLE_OVERRIDES.items() if v}
    stale = {n: v for n, v in _role_constants().items() if v not in current and n not in pinned}
    assert not stale, f"role(s) pinned to a superseded id: {stale}"


def test_the_divergence_model_tracks_a_DIFFERENT_TIER_than_the_judge():
    """#301's independence pin, restated after the operator's 2026-07-31 ruling.

    JUDGE_DIVERGENCE_MODEL is the independent second read on JUDGE_MODEL's
    verdict — "not just a cheaper rerun of the same model", per its own registry
    comment. I first protected that by EXCLUDING it from auto-resolution, which
    was wrong: it froze the second opinion on sonnet-4-6 while the judge advanced
    every release, so the check would have decayed into "a much weaker model"
    rather than "a different one".

    INDEPENDENCE IS THE TIER, NOT THE VINTAGE. Both track latest; they must
    never track the SAME tier.
    """
    judge = llm_models.RESOLVED_ROLES["JUDGE_MODEL"]
    diverge = llm_models.RESOLVED_ROLES["JUDGE_DIVERGENCE_MODEL"]
    assert judge != diverge, (
        "the divergence check has collapsed into a rerun of the judge — "
        f"both resolve tier '{judge}'"
    )
    # ...and the live values must differ too, not just the tier labels.
    assert llm_models.effective_model("JUDGE_DIVERGENCE_MODEL") != \
        llm_models.effective_model("JUDGE_MODEL")


def test_unknown_role_name_effective_model_is_empty_not_a_crash():
    assert llm_models.effective_model("NOT_A_REAL_ROLE") == ""
    assert llm_models.role_resolution("NOT_A_REAL_ROLE") is None


# ─── effective_model / role_resolution for a RESOLVED_ROLES role ────────────
# _ROLE_RESOLUTIONS is computed once at import; these tests inject a fake
# TierResolution directly rather than re-exercising resolve_tier's own
# precedence chain (already covered by tests/test_model_resolver.py) —
# they pin that the ACCESSOR reads it correctly.

def test_effective_model_reads_role_resolutions(monkeypatch):
    fake = TierResolution("opus", "claude-opus-5", "cache",
                          "2026-07-30T00:00:00+00:00", "cache newer than pin")
    monkeypatch.setitem(llm_models._ROLE_RESOLUTIONS, "JUDGE_MODEL", fake)
    assert llm_models.effective_model("JUDGE_MODEL") == "claude-opus-5"
    assert llm_models.role_resolution("JUDGE_MODEL") is fake


def test_effective_model_falls_back_when_resolution_is_pin(monkeypatch):
    fake = TierResolution("opus", llm_models.OPUS_PIN, "pin", None, "no resolution cache")
    monkeypatch.setitem(llm_models._ROLE_RESOLUTIONS, "JUDGE_MODEL", fake)
    assert llm_models.effective_model("JUDGE_MODEL") == llm_models.OPUS_PIN


def test_ep_grade_judge_binds_to_effective_model_at_import():
    # The one real call site #509 actually drives — pin that it used the
    # accessor, not the raw constant, at its own import time.
    from agents.market_intelligence import ep_grade_judge
    assert ep_grade_judge.MODEL == llm_models.effective_model("JUDGE_MODEL")


# ─── tier_of: parser-based, recognises any family member ────────────────────

def test_tier_of_recognises_pinned_and_legacy_ids():
    assert llm_models.tier_of(llm_models.OPUS) == "opus"
    assert llm_models.tier_of(llm_models.SONNET) == "sonnet"
    assert llm_models.tier_of(llm_models.HAIKU) == "haiku"
    # legacy pins parse fine too — they're just not RESOLVED_ROLES-tracked
    assert llm_models.tier_of(llm_models.OPUS_4_7) == "opus"
    assert llm_models.tier_of(llm_models.SONNET_4_5) == "sonnet"


def test_tier_of_recognises_a_genuinely_newer_unpinned_release():
    # The exact scenario the old exact-3-value map got wrong (advisor catch):
    # a release NEWER than anything pinned must still be attributed correctly.
    assert llm_models.tier_of("claude-opus-5") == "opus"


def test_tier_of_none_for_unparseable():
    assert llm_models.tier_of("claude-fable-5") is None
    assert llm_models.tier_of("gpt-4") is None
    assert llm_models.tier_of("") is None


# ─── pricing_for ─────────────────────────────────────────────────────────────

def test_pricing_for_exact_match():
    assert llm_models.pricing_for(llm_models.OPUS) == {"input": 4.00, "output": 20.00, "cache_read_mult": 0.05}
    assert llm_models.pricing_for(llm_models.OPUS_5) == {"input": 5.00, "output": 25.00}   # the previous pin's history
    # SONNET is claude-sonnet-5-5 since 2026-10-29 ($2/$10, its real rate); the previous pin keeps its
    # own explicit row, so an old row or an override on claude-sonnet-4-6 still prices at $3/$15.
    assert llm_models.pricing_for(llm_models.SONNET) == {"input": 2.00, "output": 10.00, "cache_read_mult": 0.05}
    assert llm_models.pricing_for("claude-sonnet-5-5") == {"input": 2.00, "output": 10.00, "cache_read_mult": 0.05}
    assert llm_models.pricing_for("claude-sonnet-4-6") == {"input": 3.00, "output": 15.00}
    assert llm_models.pricing_for("sonar-pro") == {"input": 3.00, "output": 15.00}


def test_pricing_for_unpinned_release_falls_back_to_tier_rate():
    # claude-opus-6 is not a key in PRICING_PER_MTOK — must price at opus's
    # rate, NOT silently fall to DEFAULT_PRICING_PER_MTOK ($3/$15, the Sonnet
    # rate) which would understate a real Opus call's cost.
    price = llm_models.pricing_for("claude-opus-6")
    assert price == {"input": 5.00, "output": 25.00}   # the opus family's highest listed rate, no cache discount
    assert price != llm_models.DEFAULT_PRICING_PER_MTOK


def test_pricing_for_totally_unknown_id_falls_back_to_default():
    assert llm_models.pricing_for("gpt-4-turbo") == llm_models.DEFAULT_PRICING_PER_MTOK
    assert llm_models.pricing_for("claude-fable-5") == llm_models.DEFAULT_PRICING_PER_MTOK


def test_every_tracked_role_has_an_operator_facing_label():
    """/simplify altitude finding: ROLE_LABELS is a THIRD hand-maintained
    enumeration of roles. label_for() falls back rather than crashing, so a
    missing entry is quiet — a mechanically-generated label forever, no alarm.
    This is the alarm.
    """
    missing = sorted(set(llm_models.RESOLVED_ROLES) - set(llm_models.ROLE_LABELS))
    assert not missing, f"role(s) with no operator-facing label: {missing}"


def test_opus_5_5_prices_at_its_published_rate_with_its_cache_discount():
    """2026-09-25: claude-opus-5-5 is $4/$20 with cache hits at 0.05x (published pricing page), and
    it sat on opus-5's $5/$25 tier fallback from its adoption until this entry."""
    from agents.market_intelligence.spend_tracker import _cost_for_call
    p = llm_models.pricing_for("claude-opus-5-5")
    assert (p["input"], p["output"]) == (4.00, 20.00)
    # 1M cache-read tokens at 0.05x of $4 = $0.20; opus-5 keeps 0.1x. (No uncached input
    # here: Anthropic's input_tokens excludes cached tokens, so it is passed as 0.)
    assert abs(_cost_for_call("claude-opus-5-5", 0, 0, 0, 1_000_000) - 0.20) < 1e-9
    assert abs(_cost_for_call(llm_models.OPUS_5, 0, 0, 0, 1_000_000) - 0.50) < 1e-9


def test_the_5_6_rows_and_sonnet_5_5_price_cache_reads_at_0_05x(caplog):
    """Published pricing page, read 2026-12-21: Opus 5.6 $4/$20, Sonnet 5.6 and 5.5 $2/$10, cache
    reads 0.05x the base input on all three."""
    with caplog.at_level("WARNING", logger="shared.llm_models"):
        assert llm_models.pricing_for("claude-opus-5-6") == {"input": 4.00, "output": 20.00, "cache_read_mult": 0.05}
        assert llm_models.pricing_for("claude-sonnet-5-6") == {"input": 2.00, "output": 10.00, "cache_read_mult": 0.05}
        assert "not in PRICING_PER_MTOK" not in caplog.text
        llm_models.pricing_for("claude-opus-9-9")   # control: an unlisted release does log the fallback
        assert "not in PRICING_PER_MTOK" in caplog.text
    for model, want in (("claude-opus-5-6", 0.20), ("claude-sonnet-5-6", 0.10), ("claude-sonnet-5-5", 0.10)):
        assert abs(llm_models.cost_for_call(model, 0, 0, 0, 1_000_000) - want) < 1e-9, model


# The claude-* rows that deliberately state no `cache_read_mult`: their cache reads bill at the
# standard 0.10x. A new row does NOT belong here unless the pricing page says 0.10x for it.
_STANDARD_CACHE_READ_ROWS = frozenset({
    "claude-haiku-4-5-20251001",
    "claude-haiku-5-5",
    "claude-opus-4-6",
    "claude-opus-4-7",
    "claude-opus-4-8",
    "claude-opus-5",
    "claude-sonnet-4-5",
    "claude-sonnet-4-6",
    "claude-sonnet-5",
})


def test_every_claude_price_row_states_its_cache_read_rate_or_is_a_known_standard_one():
    """A row without `cache_read_mult` silently bills cache reads at 0.10x, which is how
    claude-sonnet-5-5 (really 0.05x) was billed wrong."""
    silent = {k for k, v in llm_models.PRICING_PER_MTOK.items()
              if k.startswith("claude-") and "cache_read_mult" not in v}
    assert silent == _STANDARD_CACHE_READ_ROWS, (
        "read the pricing page and state cache_read_mult on the new row. "
        f"Unstated and unlisted: {sorted(silent - _STANDARD_CACHE_READ_ROWS)}; "
        f"listed but no longer unstated: {sorted(_STANDARD_CACHE_READ_ROWS - silent)}"
    )


def test_haiku_5_5_prices_at_its_published_rate_and_a_long_prompt_at_the_higher_one():
    """2026-11-09: claude-haiku-5-5 is $0.10/$0.50 up to 100,000 prompt tokens and $0.50/$2.50 for the whole call
    above that (published pricing page); it sat on haiku-4-5's $1/$5 tier rate since its adoption (10x over)."""
    from agents.market_intelligence.spend_tracker import _cost_for_call as mkt
    from core.spend import _cost_for_call as orch
    for f in (mkt, orch):
        assert abs(f("claude-haiku-5-5", 1_000_000, 1_000_000, 0, 0) - (0.50 + 2.50)) < 1e-9     # 1M prompt: long
        assert abs(f("claude-haiku-5-5", 100_000, 1_000_000, 0, 0) - (0.01 + 0.50)) < 1e-9       # exactly 100k: base
        # the prompt counts cache writes and reads too: 40k + 30k written + 40k read = 110k > 100k
        want = 40_000 / 1e6 * 0.5 + 30_000 / 1e6 * 0.5 * 1.25 + 40_000 / 1e6 * 0.5 * 0.10 + 1_000 / 1e6 * 2.5
        assert abs(f("claude-haiku-5-5", 40_000, 1_000, 30_000, 40_000) - want) < 1e-9
        assert abs(f("claude-haiku-4-5-20251001", 1_000_000, 0, 0, 0) - 1.00) < 1e-9             # old rows keep $1


def test_uncached_input_is_billed_alongside_cache_tokens_in_both_writers():
    """2026-09-26: both cost copies subtracted the cache fields from input_tokens, which Anthropic
    reports WITHOUT them, so a cached call's uncached input cost \$0. Measured: theme_assignment's
    30-day input_tokens (804k) is below its cache_read (2.6M)."""
    from agents.market_intelligence.spend_tracker import _cost_for_call as mkt
    from core.spend import _cost_for_call as orch
    # 2,500 uncached + 86,500 cache-read + 300 output on opus-5-5: 0.01 + 0.0173 + 0.006
    want = 2_500 / 1e6 * 4 + 86_500 / 1e6 * 4 * 0.05 + 300 / 1e6 * 20
    for f in (mkt, orch):
        assert abs(f("claude-opus-5-5", 2_500, 300, 0, 86_500) - want) < 1e-9


# ─── #690 per-role replay holds: the precedence chain ───────────────────────
# code _ROLE_OVERRIDES > code _TIER_OVERRIDES > cache role_holds > tier resolution. Exercised
# through llm_models._resolve_for (the function _ROLE_RESOLUTIONS is built from) against a real
# cache file, so a reordering of the chain fails here, not in prod.

# 2026-10-29: the committed sonnet pin (claude-sonnet-5-5) is the FLOOR of resolution, so the scenario sits
# above it: the tier resolved to a hypothetical newer claude-sonnet-6 and THEME_MODEL is held back AT the pin.
def _hold_cache(tmp_path, *, sonnet="claude-sonnet-6", hold="claude-sonnet-5-5"):
    from shared.model_resolver import write_cache
    path = tmp_path / "cache.json"
    write_cache({"sonnet": sonnet}, {"sonnet": "2026-09-28T22:08:00+00:00"}, cache_path=path,
                role_holds={"THEME_MODEL": {"model": hold, "since": "2026-09-30T22:08:00+00:00",
                                            "error": "refused", "candidate": sonnet}})
    return path


def test_a_cache_hold_keeps_the_role_on_its_held_id_and_only_that_role(tmp_path):
    path = _hold_cache(tmp_path)
    held = llm_models._resolve_for("THEME_MODEL", "sonnet", path)
    assert (held.model, held.source) == ("claude-sonnet-5-5", "hold")
    assert held.changed_at == "2026-09-30T22:08:00+00:00" and "refused" in held.note
    other = llm_models._resolve_for("SYNTHESIS_MODEL", "sonnet", path)
    assert (other.model, other.source) == ("claude-sonnet-6", "cache")


def test_a_tier_override_beats_a_hold(tmp_path, monkeypatch):
    path = _hold_cache(tmp_path)
    monkeypatch.setitem(llm_models._TIER_OVERRIDES, "sonnet", "claude-sonnet-4-6")
    res = llm_models._resolve_for("THEME_MODEL", "sonnet", path)
    assert (res.model, res.source) == ("claude-sonnet-4-6", "override")


def test_a_role_override_beats_a_tier_override_and_a_hold(tmp_path, monkeypatch):
    path = _hold_cache(tmp_path)
    monkeypatch.setitem(llm_models._TIER_OVERRIDES, "sonnet", "claude-sonnet-4-6")
    monkeypatch.setitem(llm_models._ROLE_OVERRIDES, "THEME_MODEL", "claude-sonnet-5")   # distinct from the hold (5-5), the tier (6) and the tier override (4-6)
    res = llm_models._resolve_for("THEME_MODEL", "sonnet", path)
    assert (res.model, res.source) == ("claude-sonnet-5", "override")


def test_a_hold_can_never_move_a_role_forward(tmp_path):
    # a hold NEWER than the tier's own resolution is ignored — holds only ever keep a role back
    path = _hold_cache(tmp_path, sonnet="claude-sonnet-6", hold="claude-sonnet-6-1")
    res = llm_models._resolve_for("THEME_MODEL", "sonnet", path)
    assert (res.model, res.source) == ("claude-sonnet-6", "cache")


def test_a_hold_below_the_committed_pin_is_ignored(tmp_path, caplog):
    # the hold is parseable, same tier and OLDER than the tier's resolution — only the pin floor (claude-sonnet-5-5)
    # can be what drops it, and the warning names that rule
    path = _hold_cache(tmp_path, sonnet="claude-sonnet-6", hold="claude-sonnet-5")
    with caplog.at_level("WARNING", logger="shared.model_resolver"):
        res = llm_models._resolve_for("THEME_MODEL", "sonnet", path)
    assert (res.model, res.source) == ("claude-sonnet-6", "cache")
    assert "below the pin claude-sonnet-5-5" in caplog.text


def test_the_cache_carries_role_holds_through_a_write(tmp_path):
    from shared.model_resolver import cached_role_hold, read_cache
    path = _hold_cache(tmp_path)
    assert read_cache(path)["role_holds"]["THEME_MODEL"]["model"] == "claude-sonnet-5-5"
    assert cached_role_hold("THEME_MODEL", path)["error"] == "refused"
    assert cached_role_hold("SYNTHESIS_MODEL", path) is None

