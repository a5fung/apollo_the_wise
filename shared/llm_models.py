"""Central LLM model registry — the ONLY place production model ids live (#257).

Why: model ids were scattered as string literals across 17 call sites, and they
DRIFTED — the theme advisor was still on claude-opus-4-6 while the judge eval
compared against claude-opus-4-8, and the metrics extractor sat on a stale
claude-sonnet-4-5 pin nobody had revisited. A model upgrade done file-by-file
will always miss spots; this registry + its deploy gate make that impossible
(same enforcement idiom as the pytz ban).

Rules:
  - Call sites in agents/ core/ channels/ shared/ import a ROLE constant from
    here. A `claude-*` string literal anywhere else fails
    `scripts/preflight_model_registry.py` (deploy gate) and
    `tests/test_model_registry.py`.
  - Deliberate literal exception: `# model-ok: <reason>` on the line.
  - Changing a ROLE binding is a model-selection decision: its own commit, with
    rationale, per docs/model_selection_baseline.md (quality primary, cost
    tiebreaker — memory feedback_model_selection_quality_over_cost). Never bump
    a binding inside an unrelated refactor.

Pricing tables (core/spend.py, agents/.../spend_tracker.py) key off these
constants; every id that ever ran keeps its own explicit rate (the LEGACY section),
and an unlisted release prices at its family's highest listed rate (pricing_for). Use `pricing_for(id)`
rather than a raw dict `.get` anywhere the id MIGHT be an auto-resolved release
not yet in the table (see AUTO-RESOLUTION below) — a raw `.get` silently
mis-prices an unrecognised id at DEFAULT_PRICING_PER_MTOK.

── AUTO-RESOLUTION (operator-ruled 2026-07-30) ───────────────────────────────
Policy (verbatim intent): "go with the leaders, but have guardrails to make
sure there's no major degradation … and we can always trace back to when they
were updated." The mechanism below is shaped by ONE hard constraint discovered
while building it, so read this before touching any of it:

`scripts/preflight_judge_eval_gate.py` runs on the HOST at deploy time — no API
key, no DB, no import of this module — it re-parses THIS FILE'S SOURCE TEXT
with `ast` to pull `JUDGE_MODEL`'s value (one-hop alias resolution) and
compares it to the last passing judge-robustness eval record
(scripts/evals/judge_eval_pass_record.json). A value produced by calling code
(e.g. `_resolve_tier(...)`) is INVISIBLE to that parser — the assignment node
is a Call, not a Constant/Name — so it can only ever validate what is
COMMITTED. Consequently:

    THE MODULE-LEVEL TIER CONSTANTS (OPUS/SONNET/HAIKU) AND EVERY ROLE
    BINDING DERIVED FROM THEM (JUDGE_MODEL, THEME_ADVISOR_MODEL, …) STAY
    PLAIN AST-PARSEABLE LITERALS — exactly as before this feature, never
    reassigned via the resolver. Do not "fix" this by making them dynamic;
    it defeats the one guardrail the deploy gate provides and is invisible
    drift by construction.

The deploy gate is UNCHANGED — it keeps validating the COMMITTED pin. That is
deliberate, not a gap: it is the guardrail for the SOURCE. Auto-resolution
gets a SEPARATE guardrail for the RUNTIME, via a parallel system that never
touches the literals above:

  1. shared/model_resolver.py — pure-stdlib id parser/orderer + a cache-file
     ("logs/model_resolution.json") reader/writer. No network, ever, here.
  2. agents/.../model_resolution.py::refresh_model_resolution — NIGHTLY,
     IN-CONTAINER (only there is ANTHROPIC_API_KEY reachable): calls
     `models.list`, computes the newest id per tier, writes the cache. A new
     release is NEVER silent — Telegram + audit event, before it can take
     effect anywhere. Since 2026-09-23 a new release must first PASS a canary
     (every production request shape, sent through shared/llm_client's
     transport adapter) or the tier keeps its last working id and he is told
     the exact error — opus-5-5 had been adopted while rejecting every
     forced-tool call the judges make. Since 2026-09-30 (#690) it must ALSO
     answer our own recent requests: shared/llm_samples.py keeps the last 3
     real requests per call site, and each call site's latest is replayed 3×
     on the release. A role whose requests FAIL there (refused, rejected, cut
     off, missing tool fields, empty) is HELD on its current id — written to
     the cache as `role_holds`, re-tested nightly, released once they pass —
     while the rest of the tier moves; changed answers only go to the digest
     Telegram. (sonnet-5-5 passed the canary on 09-28 and then refused the
     real theme prompts.)
  3. RESOLVED_ROLES below — the opt-in list of ROLE bindings whose ACTUAL live
     calls track the resolver (today: JUDGE_MODEL only — the one role the
     ADR-0030 robustness eval polices; every other role stays hand-pinned,
     unaffected). `effective_model(role)` returns a role's live value:
     _ROLE_OVERRIDES > _TIER_OVERRIDES > cache role_holds > cache tier id
     (never below the pin) > pin — CANNOT raise (see
     shared/model_resolver.resolve_role / resolve_tier). A hold can only keep
     a role on an OLDER id, never move it forward. Resolved ONCE, from the cache FILE
     only (zero network, zero re-read per LLM invocation) — at whichever
     point this module or a role's call site first reads it, which in
     practice means process/container boot ("the running process keeps its
     boot-time binding"). `ep_grade_judge.py` binds its `model=` default to
     `effective_model("JUDGE_MODEL")` at import — that is the ONE real call
     site this actually drives.
  4. agents/.../model_resolution.py::record_boot_resolution — boot hook,
     persists + Telegrams every EFFECTIVE role/model pairing (via
     `effective_model`, so it reflects #3 truthfully, not the static
     constant) to `mi_model_resolution`, insert-on-change — the durable "what
     was role X running on date Y" record.
  5. agents/.../model_resolution.py::check_judge_eval_divergence — NEW
     nightly WARN (never a block): compares what THIS process is actually
     running the judge on (`effective_model("JUDGE_MODEL")`) against the
     model recorded in the last PASSING eval. This is exactly the comparison
     the host-side deploy gate structurally cannot make (it only ever sees
     the committed pin). Warn, not block — adopting a new judge id needs a
     paid eval + operator sign-off; a hard deploy block would hold every
     unrelated change hostage over a model release.

🔙 ROLLBACK — the 9:31am path when grades look wrong after a model change:
    ONE EDIT: set the tier's entry in `_TIER_OVERRIDES` below to the last-good
    concrete id (e.g. "opus": "claude-opus-4-8") and redeploy —
    `effective_model` honors an override ahead of the cache unconditionally.
    Clear it back to None to resume auto-tracking.
    ONE ROLE only: `_ROLE_OVERRIDES` below, same rules.
    A replay HOLD (#690) needs no edit: it keeps just that role on its last
    working id and releases itself the night its requests pass. To end one
    early, set that role in `_ROLE_OVERRIDES` (an override beats a hold), or
    delete its entry from `role_holds` in logs/model_resolution.json and
    restart.
    (To change the COMMITTED pin itself — the value the deploy gate checks —
    edit `OPUS_PIN`/`SONNET_PIN`/`HAIKU_PIN` directly; that is its own
    model-selection commit per the Rules above, evaluated by ADR-0030 first
    for JUDGE_MODEL specifically.)
"""

from shared.model_resolver import TierResolution as _TierResolution
from shared.model_resolver import parse_model_id as _parse_model_id
from shared.model_resolver import resolve_role as _resolve_role
from datetime import date as _date
from shared.dates import et_today as _et_today

# ── Tier pins (committed fail-safe floor — what the deploy gate validates;
# never auto-edited) ──────────────────────────────────────────────────────────
SONNET_PIN = "claude-sonnet-5-5"   # 2026-10-29: the model every sonnet role has resolved to since 09-28 (the 30-day
                                   # "fallback pin behind" nudge); was claude-sonnet-4-6. Only the offline fallback moves.
HAIKU_PIN = "claude-haiku-5-5"   # 2026-11-09: the model every haiku role has resolved to for 30 days (the "fallback
                                 # pin behind" nudge); was claude-haiku-4-5-20251001. Only the offline fallback moves.
OPUS_PIN = "claude-opus-5-5"   # 2026-10-23: the model production runs AND the passing judge eval graded
                               # (36/36 on 10-03, scripts/evals/judge_eval_pass_record.json). Earlier pins: the legacy group.

# ── Tiers (raw model ids) — PLAIN LITERAL ALIASES, never auto-edited or
# resolver-bound. See AUTO-RESOLUTION above for why these specifically must
# stay statically parseable. ──────────────────────────────────────────────────
SONNET = SONNET_PIN
HAIKU = HAIKU_PIN
OPUS = OPUS_PIN

# Legacy ids — kept for pricing historical spend rows / deliberate pins only.
SONNET_5 = "claude-sonnet-5"

# claude-sonnet-5 bills at $2/$10 — this is its STANDARD rate, not a discount.
# It launched as "introductory pricing through 2026-08-31" with a scheduled rise to $3/$15 on
# 09-01, and this module encoded that as a date check so it would flip itself. On 2026-09-01
# ANTHROPIC CANCELLED THE RISE and made $2/$10 permanent — so the date check fired on a price
# change that never happened and overstated every sonnet-5 call by 50% for a day. The watchdog
# then alarmed on our own arithmetic.
# The date check is REMOVED rather than re-dated: there is no longer a second rate to switch to,
# and a self-flipping mechanism whose destination no longer exists is worse than a plain number.
# ⚠ The original lesson still stands and is why sonnet-5 has an explicit entry at all: it was
# missing from the table on 2026-08-07, fell through to the sonnet-TIER $3/$15, and mis-priced
# 8% of the bill while the operator was asking why spend kept rising.

SONNET_4_5 = "claude-sonnet-4-5"
# Each of these was the opus pin once; they stay so old spend rows price at their own $5/$25 (the opus
# tier fallback is now opus-5-5's $4/$20, which would under-price them).
OPUS_5 = "claude-opus-5"
OPUS_4_8 = "claude-opus-4-8"
OPUS_4_7 = "claude-opus-4-7"
OPUS_4_6 = "claude-opus-4-6"

_TIER_PINS: dict[str, str] = {"opus": OPUS_PIN, "sonnet": SONNET_PIN, "haiku": HAIKU_PIN}


def tier_of(model_id: str) -> "str | None":
    """Which tier FAMILY a model id parses into (opus/sonnet/haiku), via the
    resolver's own id grammar (shared/model_resolver.parse_model_id) — this
    recognises ANY concrete release in a tracked family (including legacy pins
    like SONNET_4_5/OPUS_4_7/OPUS_4_6 — they parse fine, they're just not
    RESOLVED_ROLES-tracked), not just the three currently-pinned literals, so a
    genuinely auto-resolved id (e.g. a newer opus release picked up by
    effective_model) is correctly attributed. None only for a shape the
    resolver structurally cannot order at all — a family word it doesn't know
    (claude-fable-5), no numeric version, or an unrecognised prefix. NOTE:
    "parses into a family" is NOT the same question as "is this role
    RESOLVED_ROLES-tracked" — use `role_resolution(role)` for the latter."""
    parsed = _parse_model_id(model_id)
    return parsed.family if parsed else None


# ── Explicit tier overrides — THE one-edit rollback lever (see docstring) ────
# A non-None value bypasses the resolver for that tier's RESOLVED_ROLES roles.
# Changing an entry is a model-selection decision: its own commit, with
# rationale. (This overrides the RUNTIME binding only — it never touches the
# committed *_PIN the deploy gate validates.)
_TIER_OVERRIDES: dict[str, str | None] = {
    # 2026-09-23: pinned to claude-opus-5 for a few hours after opus-5-5 rejected forced
    # tool_choice and thinking-off; UNPINNED the same day once shared/llm_client adapted both
    # rejections and the adapted judges were verified live on opus-5-5 (#683). A release that
    # the adapter still cannot serve is now refused by the refresh's pre-adoption canary.
    "opus": None,
    "sonnet": None,
    "haiku": None,
}

# ── Per-role overrides — the same lever, narrowed to ONE role ─────────────────
# Wins over the tier override and the resolver. For a release that breaks some roles of a tier
# but not others: pin the broken roles and leave the rest (the money-path graders especially)
# tracking. Same rules as _TIER_OVERRIDES: its own commit, with rationale; None to resume.
_ROLE_OVERRIDES: dict[str, str | None] = {
    # Empty by design. 2026-09-29: a THEME_MODEL pin to claude-sonnet-5 was committed (80d959cc) when
    # claude-sonnet-5-5 refused the theme prompts that made it write reasoning out, and cleared the
    # same evening, before any deploy, when those prompts dropped their analysis_scratchpad (#689,
    # operator-signed; assignment 15/15, EP fit 15/15, discovery 8/8, split 6/6 on 5.5). The pin
    # never ran in prod. docs/architecture/theme_engine.md 2026-09-29.
}

# ── Auto-tracked role bindings: role constant name -> tier. Adding a role
# here is a deliberate decision that its ACTUAL live calls (not just this
# file's constant) will move when the nightly refresh adopts a new release.
# Today: only the primary EP judge opts in — ep_grade_judge.py binds its
# `model=` default to effective_model("JUDGE_MODEL") at import. Every role
# NOT listed here is completely unaffected: effective_model on it just
# returns the plain module constant, unchanged behavior. ─────────────────────
# ── Operator-facing role labels ──────────────────────────────────────────────
# The change notification is read by the OPERATOR, not by us: SCREAMING_SNAKE
# constants are our notation leaking into his Telegram. Labels say what the role
# DOES. Deliberately fallback-safe rather than exhaustive — a role added later
# without a label degrades to a readable form of its own name, so this map can
# never rot into a KeyError or a blank line.
ROLE_LABELS: dict[str, str] = {
    "JUDGE_MODEL": "grading judge",
    "JUDGE_DIVERGENCE_MODEL": "second-opinion check",
    "THEME_ADVISOR_MODEL": "theme advisor",
    "THEME_MODEL": "theme discovery",
    "ORCHESTRATOR_MODEL": "orchestrator",
    "MARKET_AGENT_MODEL": "market agent",
    "SYNTHESIS_MODEL": "synthesis",
    "GROUNDED_GRADE_MODEL": "catalyst grading",
    "MATERIALITY_MODEL": "materiality",
    "METRICS_EXTRACTION_MODEL": "metrics extraction",
    "CATALYST_TYPE_MODEL": "catalyst type",
    "DESCRIPTION_MODEL": "descriptions",
    "ECOSYSTEM_ASSIGN_MODEL": "ecosystem assignment",
    "THEME_PARENT_ADJUDICATION_MODEL": "theme parent check",
    "POSTMORTEM_MODEL": "trade postmortems",
    "SYSTEM_REVIEW_MODEL": "weekly review",
    "COMPRESSION_MODEL": "conversation compression",
    "HEALTHCHECK_MODEL": "health check ping",
    "JUDGE_NAMED_THEMES_MODEL": "judge-named theme capture",
    "COT_FED_READ_MODEL": "Fed decision read (COT family)",
    "COT_OIL_REPORT_READ_MODEL": "oil report read (COT family)",
}


def label_for(role: str) -> str:
    """Plain-words name for a role, for operator-facing text."""
    if role in ROLE_LABELS:
        return ROLE_LABELS[role]
    return role.removesuffix("_MODEL").replace("_", " ").lower() or role


def pretty_model(model_id: str) -> str:
    """`claude-opus-4-8` -> `Opus 4.8`; `claude-haiku-4-5-20251001` -> `Haiku 4.5`.
    Unparseable ids come back unchanged — never invent a name."""
    parsed = _parse_model_id(model_id)
    if not parsed:
        return model_id
    ver = ".".join(str(n) for n in parsed.version)
    return f"{parsed.family.capitalize()} {ver}"


RESOLVED_ROLES: dict[str, str] = {
    # ── ALL roles opted in (operator 2026-07-31: "opt all in") ──────────────
    # The first build covered ONLY the judge, which was backwards: the judge is
    # the one role with money consequences, while the Sonnet/Haiku roles are
    # analytical and are exactly where staleness actually bit — the theme
    # advisor sat stranded on opus-4-6 while the judge eval compared 4-8, and
    # METRICS_EXTRACTION_MODEL is STILL on a pin flagged 2026-06-09.
    "JUDGE_MODEL": "opus",
    "THEME_ADVISOR_MODEL": "opus",
    "ORCHESTRATOR_MODEL": "sonnet",
    "THEME_MODEL": "sonnet",
    "SYNTHESIS_MODEL": "sonnet",
    # #505 parent-pass containment adjudicator (2026-09-26, operator-approved: "give the
    # pass a CONTAINMENT question and run it on the Sonnet tier"). A brand-new role, not a
    # binding change to an existing one — opts straight into the tracked pool so it never
    # starts life stale.
    "THEME_PARENT_ADJUDICATION_MODEL": "sonnet",
    "GROUNDED_GRADE_MODEL": "sonnet",
    "MATERIALITY_MODEL": "sonnet",
    "METRICS_EXTRACTION_MODEL": "sonnet",
    "POSTMORTEM_MODEL": "sonnet",
    "SYSTEM_REVIEW_MODEL": "sonnet",
    "MARKET_AGENT_MODEL": "haiku",
    "DESCRIPTION_MODEL": "haiku",
    "ECOSYSTEM_ASSIGN_MODEL": "haiku",
    "CATALYST_TYPE_MODEL": "haiku",
    "COMPRESSION_MODEL": "haiku",
    "HEALTHCHECK_MODEL": "haiku",
    # #651 (2026-09-12): the judge-named theme capture — a zero-authority post-process over
    # text the judge already wrote (mi_ep_alerts.judge_rationale). Sonnet since 2027-01-01: telling a
    # stock's own story from a cohort it is set apart from IS a judgment, and haiku failed the same
    # labelled test under three different instructions (scripts/probes/_rejected_group_1231/RUN3*).
    # One call per stored alert, about 20 a month, so the tier costs cents a month.
    "JUDGE_NAMED_THEMES_MODEL": "sonnet",
    # #727 part 6 (2026-12-13, operator 12-09 "We need to interpret Fed action"): the COT family's read of the Fed's
    # own statement / projections / minutes as hawkish, dovish or neutral. Sonnet because it is a judgment on policy
    # text, and the volume is about 16 calls a YEAR (8 decisions + 8 minutes), a few cents each. Alerts only.
    "COT_FED_READ_MODEL": "sonnet",
    # 2026-12-13: the COT family's read of the OPEC / IEA monthly oil report from the day's news headlines as bullish,
    # bearish or neutral for oil. Sonnet for the same reason as the Fed read (a judgment); about 24 calls a YEAR
    # (two reports a month), under a cent each (a few dozen headlines in, two sentences out). Alerts only.
    "COT_OIL_REPORT_READ_MODEL": "sonnet",
    # JUDGE_DIVERGENCE_MODEL tracks the SONNET tier — deliberately a DIFFERENT
    # tier from JUDGE_MODEL (opus), never a different VINTAGE.
    #
    # I first excluded this to protect the #301 independence ("not just a cheaper
    # rerun of the same model" — its own registry comment). The operator caught
    # that excluding it meant NOTHING would ever update it: "all models need a
    # path to upgrade, nothing shall remain stale." He is right, and my exclusion
    # recreated the exact staleness this whole change exists to kill — the second
    # opinion would have sat on sonnet-4-6 while the judge advanced every
    # release, so the gap would widen until the "independent read" was simply a
    # much WEAKER model rather than a different one.
    #
    # INDEPENDENCE COMES FROM THE TIER, NOT FROM THE VINTAGE. Keep this bound to
    # a tier that differs from JUDGE_MODEL's; do NOT point both at the same tier.
    "JUDGE_DIVERGENCE_MODEL": "sonnet",
}

# Resolved ONCE at import (cache-FILE read only — never a network call, never
# re-read per invocation): the forensics view AND the value effective_model
# returns for a RESOLVED_ROLES role. CANNOT raise (resolve_role's contract).
def _resolve_for(role: str, tier: str, cache_path=None) -> _TierResolution:
    # PRECEDENCE: code _ROLE_OVERRIDES > code _TIER_OVERRIDES > cache role_holds > tier resolution.
    # (A role_hold is written by the nightly replay (#690) and can only keep a role on an OLDER id.)
    return _resolve_role(role, tier, _TIER_PINS[tier],
                         _ROLE_OVERRIDES.get(role) or _TIER_OVERRIDES.get(tier), cache_path)


_ROLE_RESOLUTIONS: dict[str, _TierResolution] = {
    role: _resolve_for(role, tier) for role, tier in RESOLVED_ROLES.items()
}


def effective_model(role: str) -> str:
    """The model `role` is ACTUALLY bound to in this process. For a
    RESOLVED_ROLES role this is the cache-resolved id (see AUTO-RESOLUTION
    above); for any other role name this is simply that name's plain module
    constant — `effective_model("THEME_MODEL") == THEME_MODEL`, always,
    since THEME_MODEL never appears in RESOLVED_ROLES."""
    res = _ROLE_RESOLUTIONS.get(role)
    if res is not None:
        return res.model
    return globals().get(role, "")


def role_resolution(role: str) -> "_TierResolution | None":
    """Full resolution forensics (source/changed_at/note) for a RESOLVED_ROLES
    role; None for a role that isn't auto-tracked (i.e. a "static" role)."""
    return _ROLE_RESOLUTIONS.get(role)

# ── Role bindings (what each subsystem actually calls) ───────────────────────
# Orchestrator tool-use loop (core/orchestrator.py)
ORCHESTRATOR_MODEL = effective_model("ORCHESTRATOR_MODEL")
# Market agent's own small LLM calls (agents/.../agent.py)
MARKET_AGENT_MODEL = effective_model("MARKET_AGENT_MODEL")

# Theme engine: discovery/assignment/validation (Sonnet since #213 — Haiku
# misread narrowing name qualifiers as membership filters)
THEME_MODEL = effective_model("THEME_MODEL")
# Theme engine's senior-advisor escalation (capped 3 calls/run).
# 2026-06-09: opus-4-6 → opus-4-8. Same price tier ($5/$25), strictly more
# capable, and aligns the advisor with the model the judge eval compares
# against (the drift that motivated this registry).
THEME_ADVISOR_MODEL = effective_model("THEME_ADVISOR_MODEL")
# Ticker-description generation (theme engine chunked + nightly backfill)
DESCRIPTION_MODEL = effective_model("DESCRIPTION_MODEL")
# Theme → ecosystem bucket pick (ADR 0032 Phase 1, theme_ecosystems.py).
# Cheap structured single-code classification against a FIXED 20-bucket
# taxonomy with a scratchpad-first forced tool — Haiku tier; a deterministic
# keyword/exemplar fallback backstops abstains/errors, so a misfire degrades
# to E-UNASSIGNED (read-model only, no money path).
ECOSYSTEM_ASSIGN_MODEL = effective_model("ECOSYSTEM_ASSIGN_MODEL")
# Cross-ticker emerging-theme synthesis (theme_synthesis.py — #240 advisory
# feed; Sonnet: the same cross-sector narrative reasoning tier as THEME_MODEL)
SYNTHESIS_MODEL = effective_model("SYNTHESIS_MODEL")
# #505 nightly PARENT PASS's own adjudicator (theme_merge_arm.adjudicate_containment_pair) —
# asks CONTAINMENT ("does the child sit inside the parent?"), never Arm B's same-catalyst
# MERGE question. Sonnet, operator-approved 2026-09-26 after the paid preview
# (scripts/probes/_505_parent_pass_preview_2026-09-26.txt) showed the merge question answers
# the wrong thing for parenting.
THEME_PARENT_ADJUDICATION_MODEL = effective_model("THEME_PARENT_ADJUDICATION_MODEL")

# EP holistic grade judge (ADR 0011; W1 eval owns this choice).
# OPUS since 2026-06-10: operator-labeled closed-gap eval (lit Lane-2 theme
# axis, grounded corpus, 36 alerts / 17 disagreements) scored Opus 9 - Sonnet
# 2 - Neither 4 - tie 1. Decision doc:
# docs/analysis/judge_model_eval_closed_gap_2026-06-10.md; baseline:
# docs/model_selection_baseline.md. Cost gap small ($5/$25 vs $3/$15);
# quality-over-cost on the load-bearing path. Live latency budgets raised
# with the flip (judge timeout 15->25s; ep_detector post-loop 60->110s) —
# Opus is slower and a tight timeout converts quality into fail-open noise.
JUDGE_MODEL = effective_model("JUDGE_MODEL")
# Ensemble-divergence SHADOW 2nd opinion (#301, ADR 0011 sibling — zero-authority
# MONITOR, never a grade input). Deliberately SONNET, not OPUS: the point is an
# INDEPENDENT second read on the JUDGE_MODEL verdict, so it must differ in
# model/tier from JUDGE_MODEL, not just be a cheaper rerun of the same model.
# Also cheap — ~2-5 calls/day expected (HIGH-tier verdicts only).
JUDGE_DIVERGENCE_MODEL = effective_model("JUDGE_DIVERGENCE_MODEL")
# Grounded-summary catalyst grade (#190 — Haiku confabulated on raw headlines)
GROUNDED_GRADE_MODEL = effective_model("GROUNDED_GRADE_MODEL")
# Deterministic-adjacent materiality assessment (catalyst_materiality.py)
MATERIALITY_MODEL = effective_model("MATERIALITY_MODEL")
# Multi-quarter catalyst metrics extraction (catalyst_metrics_extractor.py)
METRICS_EXTRACTION_MODEL = effective_model("METRICS_EXTRACTION_MODEL")  # was SONNET_4_5, a pin flagged stale 2026-06-09 and never
# revisited — the exact rot the resolver exists to kill. Runtime already resolved this role to
# the newest sonnet (it is in RESOLVED_ROLES); this re-points the OFFLINE FALLBACK too, so a
# resolver outage degrades to current-sonnet instead of two generations back. Same tier, same
# $3/$15 rate — no cost change. (operator 2026-07-31: "nothing shall remain stale")
# Catalyst TYPE classification (fire identity; cheap, structured)
CATALYST_TYPE_MODEL = effective_model("CATALYST_TYPE_MODEL")

# Trade postmortem narration (postmortem.py)
POSTMORTEM_MODEL = effective_model("POSTMORTEM_MODEL")
# Sunday weekly system review narration (system_review.py)
SYSTEM_REVIEW_MODEL = effective_model("SYSTEM_REVIEW_MODEL")

# Orchestrator conversation compression (core/context.py)
COMPRESSION_MODEL = effective_model("COMPRESSION_MODEL")
# /agents health-check ping (channels/telegram.py — 5 tokens)
HEALTHCHECK_MODEL = effective_model("HEALTHCHECK_MODEL")
# #651 judge-named theme capture (judge_named_themes.py) — nightly extraction over the
# judge's stored rationale; never inside the judge, never near a grade.
JUDGE_NAMED_THEMES_MODEL = effective_model("JUDGE_NAMED_THEMES_MODEL")
# #727 part 6: the COT family's Fed read (cot_fed_read.py) — one call per FOMC decision day and per Fed-minutes day.
COT_FED_READ_MODEL = effective_model("COT_FED_READ_MODEL")
# 2026-12-13: the COT family's oil report read (cot_oil_read.py) — one call per OPEC / IEA monthly report day.
COT_OIL_REPORT_READ_MODEL = effective_model("COT_OIL_REPORT_READ_MODEL")

# ── Pricing ($ per 1M tokens) — ONE copy ─────────────────────────────────────
# Both spend tables (core/spend.py orchestrator-side, agents/.../spend_tracker.py
# market-agent-side) import this. The 2026-06-09 stale-rate bug (Haiku 0.80/4.00,
# Opus 15/75) existed precisely because the rates lived in two hand-typed copies.
# Verified against the live model catalog 2026-06-09; the opus tier row is the explicit
# "claude-opus-5-5" entry below ($4/$20, verified 2026-09-25); sonnet-5's own note is by its entry.
#
# AUTO-RESOLUTION NOTE: SONNET/HAIKU are the same literal as their *_PIN (the
# duplicate key is harmless, same value) and OPUS / OPUS_PIN are the explicit
# "claude-opus-5-5" entry, so a direct `.get` on THOSE names always hits. The gap is a RESOLVED_ROLES
# role's live id (e.g. effective_model("JUDGE_MODEL") returning a genuinely
# newer opus release not yet in this table) — a raw `.get(model, DEFAULT)`
# would silently price an Opus call at the $3/$15 default. Call sites
# that log spend for a RESOLVED_ROLES role's id MUST use `pricing_for(id)`
# below, not a raw dict `.get`. LIMIT, stated plainly: a new release that
# changes its TIER's PRICE (not just its id) is mispriced by pricing_for's
# tier-rate fallback until this table is hand-updated — models.list carries
# no pricing, so the resolver cannot verify rates; pricing_for logs a WARNING
# every time it uses the fallback so this doesn't stay silent.
_HAIKU_5_5_RATE = {"input": 0.10, "output": 0.50,
                   "long_context": {"over_tokens": 100_000, "input": 0.50, "output": 2.50}}
_SONNET_5_5_RATE = {"input": 2.00, "output": 10.00, "cache_read_mult": 0.05}
PRICING_PER_MTOK: dict[str, dict[str, float]] = {
    SONNET:     _SONNET_5_5_RATE,   # = SONNET_PIN
    SONNET_PIN: _SONNET_5_5_RATE,   # claude-sonnet-5-5 since 2026-10-29 (one key with the literal row below, so one shared row)
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},   # the pre-10-29 pin, kept priced for old rows / an override
    SONNET_4_5: {"input": 3.00, "output": 15.00},
    # claude-haiku-5-5 — verified against https://platform.claude.com/docs/en/about-claude/pricing (fetched
    # 2026-11-09): $0.10 in / $0.50 out for prompts up to 100,000 tokens, cache reads $0.01 (the usual 0.1x); a
    # prompt OVER 100,000 tokens bills the whole call at $0.50 / $2.50 (`long_context`). It had sat on the haiku
    # tier fallback ($1/$5, haiku-4-5's rate) since the resolver adopted it, so every haiku call was overstated 10x.
    HAIKU:      _HAIKU_5_5_RATE,   # = HAIKU_PIN (one key; the shared row keeps an edit to either name live)
    HAIKU_PIN:  _HAIKU_5_5_RATE,
    "claude-haiku-4-5-20251001": {"input": 1.00, "output": 5.00},   # the pre-11-09 pin, kept priced for old rows
    OPUS_5:     {"input": 5.00, "output": 25.00},
    OPUS_4_8:   {"input": 5.00, "output": 25.00},
    OPUS_4_7:   {"input": 5.00, "output": 25.00},
    OPUS_4_6:   {"input": 5.00, "output": 25.00},
    # claude-sonnet-5 was MISSING here and fell through to the sonnet-tier rate ($3/$15).
    # That is its STANDARD rate and will be right again from 2026-09-01 — but Anthropic is
    # running an INTRODUCTORY $2/$10 through 2026-08-31, so we were overstating it by 50%.
    # MEASURED 2026-08-07: sonnet-5 is 24.7% of the 7-day bill and $1.84 of $22.30 was pure
    # accounting error — on the exact metric the operator is watching rise. Handled by
    # `_SONNET_5_INTRO_UNTIL` in pricing_for rather than a hardcoded number, so it CORRECTS
    # ITSELF on 09-01 instead of needing a calendar task nobody will action. Under-pricing
    # after the intro ends would be the worse error, so the fallback direction is standard.
    SONNET_5:   {"input": 2.00, "output": 10.00},   # standard since launch; see the note above
    # claude-opus-5-5 — verified against https://platform.claude.com/docs/en/about-claude/pricing
    # (fetched 2026-09-25): $4 in / $20 out, CHEAPER than opus-5's $5/$25, so the tier fallback it
    # sat on since the 09-22 adoption overstated every judge call by 25%. Its cache hits are 0.05x
    # the base input, not the usual 0.1x — `cache_read_mult` carries that to the spend tracker.
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_read_mult": 0.05},
    # claude-sonnet-5-5 — verified against https://platform.claude.com/docs/en/about-claude/models/overview
    # (fetched 2026-09-28, the day the resolver detected it): $2 in / $10 out. Cache reads are 0.05x the
    # base input ($0.10), per https://platform.claude.com/docs/en/about-claude/pricing (read 2026-12-21).
    "claude-sonnet-5-5": _SONNET_5_5_RATE,
    # claude-opus-5-6 / claude-sonnet-5-6 — verified against
    # https://platform.claude.com/docs/en/about-claude/pricing (read 2026-12-21): $4/$20 and $2/$10, cache
    # reads 0.05x the base input. 5m cache writes are 1.25x, which cost_for_call already applies.
    "claude-opus-5-6": {"input": 4.00, "output": 20.00, "cache_read_mult": 0.05},
    "claude-sonnet-5-6": {"input": 2.00, "output": 10.00, "cache_read_mult": 0.05},
    # ── Perplexity (#377 cost meter) ─────────────────────────────────────────
    # Token rates verified against https://docs.perplexity.ai/guides/pricing
    # (fetched 2026-06-25). Perplexity bills BOTH per-token AND a per-request
    # search fee that varies by search-context size; the flat per-request fee
    # below is the MEDIUM-context tier (the default our callers hit). The fee is
    # added by log_perplexity_call as a flat cost_usd component, separate from
    # the token cost. If Perplexity changes its published rates, update HERE only.
    "sonar-pro": {"input": 3.00, "output": 15.00},
    "sonar":     {"input": 1.00, "output": 1.00},
}
DEFAULT_PRICING_PER_MTOK: dict[str, float] = {"input": 3.00, "output": 15.00}


def cost_for_call(model_id: str, input_tokens: int, output_tokens: int,
                  cache_creation_tokens: int = 0, cache_read_tokens: int = 0) -> float:
    """$ for one Anthropic call. ONE copy for both spend writers (market-agent and orchestrator).

    Anthropic's `usage.input_tokens` EXCLUDES cached input: cache writes and cache reads are reported
    in their own fields and each is billed on its own. The two older copies subtracted the cache
    fields from `input_tokens` first, which zeroed the uncached input on every call that also used
    the cache (fixed 2026-09-26). Proof it excludes: theme_assignment's 30-day `input_tokens` (804k)
    is smaller than its `cache_read` (2.6M), impossible if input included the cache.
    Cache writes at 1.25x base input (5-minute cache); cache reads at the model's `cache_read_mult`
    (0.1x unless the table says otherwise, e.g. claude-opus-5-5 at 0.05x). A row with `long_context` (claude-haiku-5-5)
    bills the whole call at its higher rate once the prompt (input + cache writes + cache reads) passes `over_tokens`."""
    prices = pricing_for(model_id)
    long_ = prices.get("long_context")
    if long_ and input_tokens + cache_creation_tokens + cache_read_tokens > long_["over_tokens"]:
        prices = {**prices, **{k: long_[k] for k in ("input", "output")}}   # the whole call at the long-prompt rate
    base = prices["input"]
    return round(
        input_tokens / 1_000_000 * base
        + cache_creation_tokens / 1_000_000 * base * 1.25
        + cache_read_tokens / 1_000_000 * base * prices.get("cache_read_mult", 0.10)
        + output_tokens / 1_000_000 * prices["output"], 6)


def pricing_for(model_id: str) -> dict[str, float]:
    """$/MTok {input, output} for `model_id`. Exact match first (covers every
    literal id already in PRICING_PER_MTOK, current + historical). Falls back
    to the HIGHEST {input, output} among the table's own entries of the id's PARSED
    family for a genuine tracked-family release that isn't in the table yet (e.g. a
    fresh effective_model("JUDGE_MODEL") resolution, or a rollback to an old id) —
    over-state, never under-state (models.list carries no pricing), never inherits a
    cache discount, and is independent of which id the fail-safe pin names (2026-10-23:
    pinning the cheaper opus-5-5 had re-priced every unlisted opus at its $4/$20).
    LOGGED every time so a stale rate table doesn't stay a silent mis-price. Final fallback:
    DEFAULT_PRICING_PER_MTOK, for ids in no recognised family at all.

    No dated special cases: claude-sonnet-5's $2/$10 is its standard rate. It used to carry a
    date check for a scheduled 09-01 rise to $3/$15; Anthropic cancelled that rise on the day,
    so the check fired on a price change that never happened and overstated a day of spend by
    50%. Removed rather than re-dated — there is no second rate to switch to."""
    exact = PRICING_PER_MTOK.get(model_id)
    if exact is not None:
        return exact
    parsed = _parse_model_id(model_id)
    family = [v for k, v in PRICING_PER_MTOK.items()
              if parsed and (p := _parse_model_id(k)) and p.family == parsed.family]
    if family:
        price = {"input": max(v["input"] for v in family), "output": max(v["output"] for v in family)}
        import logging
        logging.getLogger(__name__).warning(
            "llm_models.pricing_for: %r not in PRICING_PER_MTOK — pricing at "
            "the %s family's highest listed rate (%s) as the best available estimate; "
            "add an explicit entry once the real rate for this id is confirmed.",
            model_id, parsed.family, price,
        )
        return price
    return DEFAULT_PRICING_PER_MTOK

# Perplexity per-request search fee in USD. Published 2026-06-25: sonar-pro
# medium = $10/1k req ($0.010/req); sonar medium = $8/1k req ($0.008/req).
# ASSUMED-MEDIUM: our callers do NOT set `search_context_size`, so the ACTUAL
# billed tier is Perplexity's API default — not confirmed to be medium. Token
# rates ARE confirmed; this per-request fee is the SOFT number. VERIFY the real
# tier + rate at the quarterly pricing sweep (Perplexity tiers this by context
# size and has changed it before). OPERATOR: confirm/adjust if exact $ matters.
PERPLEXITY_REQUEST_FEE_USD: dict[str, float] = {
    "sonar-pro": 0.010,
    "sonar":     0.008,
}
DEFAULT_PERPLEXITY_REQUEST_FEE_USD: float = 0.010
