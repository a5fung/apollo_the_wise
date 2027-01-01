"""Output-token ceilings (`max_tokens`) for every LLM call site — ONE registry.

WHY THIS EXISTS (2026-08-09, follow-up to #543). Two callers (`postmortem`,
`system_review_weekly`) silently truncated the first time their auto-tracked role
moved to claude-sonnet-5 — every prior sonnet-4-6 call had completed cleanly. The
root class: ~24 hardcoded `max_tokens` numbers scattered across agents/, core/ and
channels/, each sized against whatever model the role ran when the number was
typed, none of them revisited when the model resolver (opt-all-in, 2026-07-31)
moved the role. A ceiling does not fail loudly when it rots — the response is cut
mid-JSON and reads downstream as an empty result.

WHY THE VALUES ARE STILL HAND-SET, NOT AUTO-DERIVED (measured 2026-08-09 against
prod `api_usage`, 6,634 rows; capture in the 08-09 session commit):

  * Auto-derivation ("trailing percentile of completed outputs x headroom") was
    the design intent and the DATA REFUSED IT. Truncated samples are censored AT
    the cap: for every (caller, model) pair that actually needed a new number,
    100% of the new-model samples were at-cap (postmortem 2/2 @800,
    system_review 1/1 @1200, theme_discovery 8/8 @4000, theme_advisor 149/151
    @600) — the completed-output percentile is undefined on zero completed
    samples, exactly when it is needed.
  * No headroom multiple is derivable either. Cross-model growth of completed
    outputs is caller-shaped: ~1.0x for forced-tool/schema-bounded callers
    (judge_divergence 464->475, mgmt_judge 194->202, theme_validation 293->272)
    but >=2.7x for freeform-prose callers (catalyst_metrics_extractor p50
    557->1484, and its true growth is UNKNOWN because the samples were censored
    again at the old 2000 cap). Even the 2.5x patch rule would have re-truncated
    that caller (2.5 x 720 = 1800 < 2000). Any single multiple is picked, not
    derived — the event that invalidates a ceiling (model change) is precisely
    the event after which no completed data exists yet.

  So the durable fix is DETECTION wired to the invalidating event, with the
  numbers auditable in one place:
    1. this registry — every ceiling with the model it was sized on + evidence;
    2. spend_tracker fires a LIVE alarm the moment any logged response reports
       stop_reason='max_tokens' (detection latency: seconds, was next-nightly);
    3. model_resolution's boot recorder names the callers whose ceilings were
       sized on the outgoing model whenever a role's model changes;
    4. cost_board's nightly check adds a NEAR-CEILING arm (completed output >=
       NEAR_CEILING_FRACTION of the registry cap) so drift is seen before the
       first cut;
    5. a build gate (tests/test_output_ceilings.py) refuses new hardcoded
       max_tokens literals in agents/ core/ channels/ — new callers register.

COST OF GENEROSITY: max_tokens bills only tokens actually generated — an
over-provisioned ceiling on a completing caller costs $0. The worst case is a
runaway single call: cap x output-price (8000 on sonnet-5 = ~$0.12; the cost
watchdog catches repetition). Hence caps here err high, bounded by HARD_CAP.

Update discipline: change a value HERE (same commit as any evidence), never at
the call site. `sized_on` = the model id the number was sized against; when the
role's model changes, the boot recorder will flag the entry until re-evidenced.
"""
from __future__ import annotations

from typing import NamedTuple


class OutputCeiling(NamedTuple):
    max_tokens: int
    role: str | None   # shared.llm_models role constant name (None = untracked model)
    sized_on: str      # model id the number was sized against
    evidence: str      # one-line provenance (api_usage measurement, date)


# Ceiling on the ceiling: above ~16K output the SDK requires streaming to avoid
# HTTP timeouts (a technical boundary, not a taste) — nothing here may exceed it.
HARD_CAP = 16000

# Near-ceiling nightly threshold (cost_board). Derived from the 2026-08-09
# measurement: every currently-HEALTHY caller's max completed output sits at
# <=86% of its cap (orchestrator 3517/4096), while every caller later caught
# truncating passed through >=95% first. 0.90 sits strictly above all healthy
# traffic (cannot cry wolf on day one) and below the observed pre-failure zone.
NEAR_CEILING_FRACTION = 0.90

# Callers whose truncation is DELIBERATE — liveness pings that request a tiny
# max_tokens and discard the text. Consumed by cost_board's nightly check AND
# spend_tracker's live alarm. Keep SHORT and justified per entry.
TRUNCATION_BY_DESIGN = frozenset({
    "healthcheck",        # orchestrator Anthropic liveness ping: max_tokens=5, text unused
    "perplexity_health",  # collector Perplexity liveness ping: max_tokens=5, text unused
})

# Callers whose truncation is RECOVERED by their own retry — a different thing from
# TRUNCATION_BY_DESIGN above, which means "we never read this output and the cap is 5 tokens".
# Here the output matters and the cap is large; what makes the truncation benign is that the
# caller detects it and retries under a bound that works.
#
# theme_discovery (2026-09-01). Its loop runs tool_choice=AUTO on purpose so the #173 advisor
# path survives, so free reasoning can exhaust the budget; a truncation flips force_report and
# retries SCHEMA-BOUNDED with thinking off. MEASURED that night: 15 calls, 2 truncated at 8000,
# and BOTH recovered ~10s later on iteration 2 in 820 and 795 tokens — a tenth of the cap,
# because the forced call skips the freeform reasoning entirely. Themes wrote normally (118,
# against 121 the night before). The LIVE red alarm was therefore firing on the healthy half of
# a loop that works, nightly and forever — the #604 cry-wolf class, and the fastest way to teach
# the operator to ignore every truncation alert including a real one.
#
# ⚠ SCOPE: this suppresses only the LIVE alarm. The nightly cost-board digest still counts these
# truncations, because the RATE is a real signal — if recovery starts firing on most calls, the
# batch size is wrong again and we want to see it.
#
# 🔴 CORRECTED 2026-09-23 — the line that used to be here ("the forced retry ALSO missing ...
# Telegrams on its own from theme_engine's loop guard") was WRONG, not just imprecise. The
# forced retry truncating is a DIFFERENT code path from the loop_guard>8 give-up this
# referenced, and until 2026-09-23 that path only ever hit `logger.warning` — no audit row, no
# Telegram, the batch's themes silently gone. Found while fixing the same class of noise
# elsewhere in the stack (four false Telegram alerts triaged the same night). Both paths now
# share one alarm, `theme_engine._alarm_discovery_batch_lost`, called from the loop_guard>8
# site AND from the forced-retry-truncated site — so this comment cannot drift out of sync
# with the code again the way it just did.
TRUNCATION_SELF_HEALS = frozenset({
    "theme_discovery",  # forced schema-bounded retry lands it; see the block above
})

# Callers where "raise the ceiling" is the WRONG fix even when truncating (2026-08-10,
# reconfirmed 2026-08-19 after both truncation alerts prescribed exactly this and got it
# wrong): the ── theme engine ── block below shows raising re-pegged within days for the
# first four — the fix is bounding the output BY CONSTRUCTION (input batching /
# forced-tool transport), never a bigger number. The three theme_advisor_* entries carry
# the identical verdict on _ADVISOR above ("DO NOT raise again for at-cap pressure —
# freeform-prose caller that fills ANY cap"), remedied the same way (a brevity contract
# in theme_engine._call_advisor's system prompt) rather than a bigger cap. Single source
# for BOTH alerting call sites (spend_tracker's live alarm, cost_board's nightly check —
# both via diagnose_truncation() below) so the do-not-raise judgment can never drift into
# a second, silently-stale copy.
DO_NOT_RAISE_FOR_AT_CAP_PRESSURE = frozenset({
    "theme_assignment",
    "theme_discovery",
    "theme_split",
    "narrative_theme_discovery",
    "theme_advisor_discovery",
    "theme_advisor_split",
    "theme_advisor_assignment",
})


_ADVISOR = OutputCeiling(
    1500, "THEME_ADVISOR_MODEL", "claude-opus-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
    "RAISED 2026-08-09 from 600. 2026-08-13 (#479): DO NOT raise again for at-cap "
    "pressure — freeform-prose caller that fills ANY cap (api_usage: p50 = exactly "
    "600 at the old 600 cap; the only opus-5 call pegged 1500). Demand bounded "
    "instead: brevity contract in theme_engine._call_advisor's system prompt "
    "(verdict first line, <=6 sentences); a residual cut clips tail reasoning only. "
    "#575 2026-08-21: tripped the live truncation alarm 2026-08-12. thinking is left "
    "ON the model default here (genuinely freeform judgment call, not a fixed "
    "schema) — this number is STILL a shared thinking+text budget. Made recoverable "
    "differently than the theme-engine tool callers: _call_advisor now checks "
    "is_truncated()/empty-text and returns the explicit 'use your best judgment' "
    "fallback instead of a silent empty string (no retry — a second Opus call per "
    "truncated advisor consult was judged not worth the cost for a call already "
    "capped at 3/run).",
)

# One shared judge-transport ceiling: ep_grade_judge.grade_holistic passes it, and
# judge_divergence + the robustness eval ride grade_holistic with a model swap only.
_JUDGE = OutputCeiling(
    1500, "JUDGE_MODEL", "claude-opus-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
    "2026-08-07 raise from transport-default 500 (#543): 79/404 opus-4-8 and 7/49 "
    "opus-5 calls censored at 500; two truncated verdicts had promoted to HIGH.",
)

CEILINGS: dict[str, OutputCeiling] = {
    # ── graders / judges (pre-open path — registry is a static import, no DB read) ──
    "ep_catalyst_grade": OutputCeiling(
        1500, "GROUNDED_GRADE_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "2026-08-07 raise from 300 (#543): 38/78 sonnet-5 calls censored at 300."),
    "ep_grade_judge": _JUDGE,
    "mna_headline_question": OutputCeiling(
        1000, "GROUNDED_GRADE_MODEL", "claude-sonnet-5-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "NEW 2026-10-02 (#692), sized, not yet measured: a 5-field forced-tool answer is ~80 "
        "tokens, but thinking shares the budget on the 5.5 models (opus-5-5 measured ~176 on a "
        "~100-token answer, shared/llm_client) and a cut answer reads as UNANSWERED. Billed only "
        "on use; re-evidence from api_usage after the first week."),
    "judge_divergence": _JUDGE._replace(
        max_tokens=3000, role="JUDGE_DIVERGENCE_MODEL", sized_on="claude-sonnet-5-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        evidence="Rides ep_grade_judge.grade_holistic (model-swapped twin; passes its own "
                 "ceiling since 2026-10-06). Max completed 475 on sonnet-5. 2026-10-06 raise "
                 "1500 -> 3000: on sonnet-5-5, which thinks between tools, TLN 10-06 truncated "
                 "at 1500 and the second opinion failed open (also a failure 09-28); 2x room, "
                 "billed only on use."),
    "judge_robustness_eval": _JUDGE._replace(
        evidence="scripts/evals harness — rides grade_holistic. ⚠ The 2026-08-03 opus-5 "
                 "eval ran pre-raise: all 144 calls at exactly 500 (censored)."),
    "mgmt_judge": OutputCeiling(
        500, "JUDGE_MODEL", "claude-opus-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "Max completed 202 on opus-5, 194 on opus-4-8 (40% of cap); ~1.0x model growth."),

    # ── catalyst pipeline ──
    "catalyst_materiality": OutputCeiling(
        200, "MATERIALITY_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "n=1 sonnet-5 completed at 68 (34% of cap); JSON-only contract."),
    "catalyst_type_classifier": OutputCeiling(
        220, "CATALYST_TYPE_MODEL", "claude-haiku-4-5-20251001",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "100 haiku calls, max completed 164 (75% of cap)."),
    "catalyst_metrics_extractor": OutputCeiling(
        8000, "METRICS_EXTRACTION_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "2026-08-07 raise from 2000 (PLAN #542): sonnet-5 p50 1484 vs 557 on 4-6 "
        "(>=2.7x model growth), 3 calls censored at 2000. No post-raise sample yet."),
    "judge_named_themes": OutputCeiling(
        3000, "JUDGE_NAMED_THEMES_MODEL", "claude-haiku-4-5-20251001",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "2026-09-12 FIRST-RUN ESTIMATE, unsized (#651): forced-tool JSON of <=5 groups x "
        "(name + slug + <=300-char evidence sentence + bool) ~ 60-400 output tokens; "
        "re-size from api_usage after the ~105-alert historical pass. 2026-12-31: 900 -> 1800, "
        "the tool now also lists groups the judge rejected (up to 10 items, unmeasured). 2027-01-01: "
        "1800 -> 3000 with the move to the sonnet tier (haiku's longest answer was 431 tokens over 402 "
        "calls); re-size from the sonnet test run."),
    "cot_fed_read": OutputCeiling(
        3000, "COT_FED_READ_MODEL", "claude-sonnet-5-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "2026-12-13 FIRST-RUN ESTIMATE (#727 part 6): the answer is a verdict line plus a one- or "
        "two-sentence reason (~60-120 output tokens); the rest is headroom for the model's always-on "
        "thinking, which shares max_tokens. A cut-off answer is refused (never read as neutral). "
        "Re-size from api_usage after the first live FOMC day (2027-01-27)."),
    "cot_oil_read": OutputCeiling(
        3000, "COT_OIL_REPORT_READ_MODEL", "claude-sonnet-5-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "2026-12-13 FIRST-RUN ESTIMATE, unsized: the same answer shape as cot_fed_read (a verdict line "
        "plus a one- or two-sentence reason, ~60-120 output tokens); the rest is headroom for the "
        "model's always-on thinking. A cut-off answer is refused (never read as neutral). Re-size "
        "from api_usage after the first live report day."),

    # ── theme engine ──
    # 2026-08-10: the four truncating theme callers were fixed by BOUNDING THE
    # OUTPUT BY CONSTRUCTION (input batching / forced-tool transport), not by
    # raising these values — the 08-07 raises pegged again within days, proving
    # the caps were never the constraint. Derivations + diagnosis per caller:
    # theme_engine.py at _ASSIGN_LLM_BATCH_SIZE / _DISCOVERY_LLM_BATCH_STOCKS /
    # _LANE2_NARRATIVE_TOOL, and docs/architecture/theme_engine.md 2026-08-10.
    # Do NOT raise theme_assignment / theme_discovery / theme_split /
    # narrative_theme_discovery again for at-cap pressure — fix the demand.
    # 2026-08-18: theme_discovery truncated once more (1 call at-cap on a
    # 2x-call-volume day, 7 clean days prior) — NOT a re-raise, the batch cap
    # itself was tightened 37->22 for more headroom (derivation at
    # _DISCOVERY_LLM_BATCH_STOCKS). theme_assignment was asked the same
    # question same day but prod api_usage was not queried (no DB access
    # available that session) — NO CHANGE made for lack of data, not
    # because the answer is known to be "no". Re-check when queryable.
    # 2026-08-20/21 (#575) — ROOT CAUSE: every number below was derived as a TEXT
    # budget, but on sonnet-5 the extended-thinking block SHARES max_tokens with
    # the text/tool output (unset = adaptive thinking on by default). That is why
    # three straight raises above all re-pegged within days — the ceiling was never
    # the constraint, an invisible second consumer was. Fix: `thinking=` is now set
    # EXPLICITLY per caller (see shared/llm_thinking.py) instead of inherited.
    # theme_validation / theme_assignment / theme_split / narrative_theme_discovery
    # / theme_synthesis now pass thinking=DISABLED (forced-tool or schema-only
    # output, analysis_scratchpad already IS the reasoning surface) — for THOSE
    # five, the number below is now a genuine text-only budget again.
    # theme_discovery stays on the model default for its first (tool_choice=auto)
    # attempt — deliberately, it's a genuinely open-ended advisor-or-report
    # decision — and only disables thinking on the forced retry that already
    # existed for truncation recovery; the number below is STILL a shared
    # thinking+text budget on a clean first-attempt run.
    "narrative_theme_discovery": OutputCeiling(
        1500, "THEME_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "WATCH: sonnet-5 max completed 1249 (83% of cap) vs 355 on 4-6 — 3.5x model "
        "growth; the near-ceiling arm is expected to fire here first. #575 2026-08-21: "
        "thinking=DISABLED at both call sites (forced tool from turn 1, no advisor "
        "branch) — this number is a text-only budget again."),
    "theme_descriptions": OutputCeiling(
        2000, "DESCRIPTION_MODEL", "claude-haiku-5-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "136 haiku-4-5 calls, max completed 308 (62% of 500). 2026-10-08: the tier moved to haiku-5-5 (10-07 "
        "21:22 resolution) and this prompt's output went from avg 51 to avg 328 tokens on its first 4 calls, "
        "one cut at 500 (a 15-ticker JSON map cut mid-object loses that whole chunk's descriptions); raised to "
        "2000 like description_backfill, billed only on use."),
    "theme_validation": OutputCeiling(
        2024, "THEME_MODEL", "claude-sonnet-5-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "RAISED 2026-08-13 from 400 (#479): near-ceiling fired at 385/400. Verified in "
        "api_usage: 508 sonnet-5 calls, ZERO truncations, max completed 385 (96% of "
        "cap), p50 just 9 — schema-bounded JSON ({\"remove\": [...]} <= input tickers), "
        "~1.0x model growth, so a straight raise is right: 2.5x the 385 max ~ 1000. "
        "#575 2026-08-21: this WAS the decisive truncation row (1000/1000 tokens, "
        "ZERO text, blocks=['thinking']) — thinking=DISABLED now (no scratchpad at "
        "all, plain JSON), this number is a text-only budget again. 2026-10-09 (#693): THINKING ON "
        "again — a replay of 10-05's 151 calls found the cut setting noisy (26 removed live, 33 on a re-run "
        "agreeing on 16; 5 with thinking on); 1000 -> 2024 = llm_client.thinking_headroom(1000). Replay "
        "with thinking on: max completed 455, mean 59."),
    "theme_assignment": OutputCeiling(
        16000, "THEME_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "2026-08-07 raise after 10 days dead at 4000 (#543 — every call censored). "
        "POST-RAISE SAMPLE NOW IN, measured 2026-08-18 over 8 days: 152 calls, ZERO "
        "truncations, max completed 2968 (37% of cap), mean 1374. The 08-10 input "
        "batching (_ASSIGN_LLM_BATCH_SIZE=18) is what fixed it — ample headroom, no "
        "action needed here, and NOTHING to raise. Contrast theme_discovery, which was "
        "at 83% of cap on its clean days and tripped on a heavy one. #575 2026-08-21: "
        "thinking=DISABLED (tool_choice=any forces assign_stocks_to_themes or "
        "consult_advisor every turn; analysis_scratchpad already IS the reasoning "
        "surface) — this number is a text-only budget again. 2026-09-29: THINKING ON — the analysis_scratchpad left the tool (sonnet-5-5 refuses to write reasoning out), so 8000 -> 16000 = llm_client.thinking_headroom(8000), the same headroom the adapter already gave sonnet-5-5 when it dropped thinking=disabled."),
    "theme_discovery": OutputCeiling(
        8000, "THEME_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "2026-08-07 raise from 4000: 8/8 sonnet-5 calls censored at 4000; "
        "no post-raise sample yet. #575 2026-08-21: thinking is left ON the model "
        "default for the first (tool_choice=auto) attempt — a genuinely open-ended "
        "advisor-or-report decision, not a fixed schema — so this number is STILL a "
        "SHARED thinking+text budget on a clean run. Once the existing force_report "
        "retry fires (truncation OR no tool call), thinking=DISABLED is added to that "
        "retry call, doubling as the truncation-recovery mechanism."),
    "theme_synthesis": OutputCeiling(
        8000, "SYNTHESIS_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "2026-08-07 raise from 4000: 22/29 sonnet-4-6 calls censored at 4000. "
        "#575 2026-08-21: the task text guessed this caller was freeform like "
        "theme_discovery — it is NOT: tool_choice is forced to "
        "propose_emerging_cohorts from turn 1, single-shot, no advisor branch. "
        "thinking=DISABLED, this number is a text-only budget again. NOTE: unlike "
        "its siblings this caller still has no is_truncated() guard at the call "
        "site (out of #575 scope — flagged for a follow-up, not fixed here)."),
    "theme_split": OutputCeiling(
        3500, "THEME_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "RAISED 2026-08-09 from 800: the only sonnet-5 call censored at exactly 800; "
        "2.5x the 4-6 max completed (691) ~ 1750. PROVISIONAL. #575 2026-08-21: "
        "thinking=DISABLED (forced tool_choice=any, analysis_scratchpad already IS "
        "the reasoning surface) — this number is a text-only budget again. 2026-09-29: THINKING ON — the analysis_scratchpad left the tool (sonnet-5-5 refuses to write reasoning out), so 1750 -> 3500 = llm_client.thinking_headroom(1750), the same headroom the adapter already gave sonnet-5-5 when it dropped thinking=disabled."),
    "theme_rename": OutputCeiling(
        3500, "THEME_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "NEW caller 2026-08-26 (#214 rename-instead-of-strip). No sample of its own yet — "
        "sized by ANALOGY to theme_split, whose output shape is identical: ONE forced tool "
        "call emitting a terse analysis_scratchpad plus a single theme object (name + "
        "thesis + ticker echo), thinking=DISABLED, no advisor branch. theme_split's "
        "measured envelope on that shape: max completed 691 of 1750 on sonnet-4-6, and one "
        "sonnet-5 call censored at the pre-raise 800. The only part that can run larger "
        "here is the ticker echo (up to ~46 symbols, ~120 tokens, vs split's <=8), which "
        "fits inside that headroom. It REUSES the report_themes schema, so it is bounded "
        "by construction — one theme, not a pool. PROVISIONAL: re-derive from api_usage "
        "after the first real firings (expect ~3 per 10 days at the observed rate). 2026-09-29: THINKING ON — the analysis_scratchpad left the tool (sonnet-5-5 refuses to write reasoning out), so 1750 -> 3500 = llm_client.thinking_headroom(1750), the same headroom the adapter already gave sonnet-5-5 when it dropped thinking=disabled."),
    "theme_merge_adjudication": OutputCeiling(
        700, None, "claude-haiku-4-5-20251001",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "107 haiku calls, max completed 457 (65% of cap). Model passed per-call "
        "(default HAIKU tier constant, no tracked role)."),
    "theme_parent_adjudication": OutputCeiling(
        1000, "THEME_PARENT_ADJUDICATION_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "NEW caller 2026-09-26 (#505's own containment adjudicator, replacing a reuse of "
        "theme_merge_adjudication's Haiku call). No sample yet — sized by ANALOGY: identical "
        "output shape to theme_merge_adjudication (terse analysis_scratchpad + verdict enum + "
        "<=25-word reason, no merged_name/driver_a/driver_b fields), same 700-token envelope "
        "measured there, plus headroom for Sonnet's typically longer prose and "
        "thinking=DISABLED (llm_thinking.THINKING_DISABLED) so this is a text-only budget from "
        "day one, not a shared thinking+text one (#575). PROVISIONAL: re-derive from api_usage "
        "after the first real firings (cap PARENT_PASS_CAP_PER_NIGHT=6/night)."),
    "theme_ecosystem_assignment": OutputCeiling(
        1000, "ECOSYSTEM_ASSIGN_MODEL", "claude-haiku-4-5-20251001",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "240 haiku calls, max completed 757 (76% of cap)."),
    "ecosystem_discovery_proposal": OutputCeiling(
        2500, "SYNTHESIS_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "NEW caller 2026-09-12 (#471 ADR 0032 Phase 3, ecosystem_discovery.py). No "
        "sample yet — sized by ANALOGY: one forced tool call, thinking=DISABLED, a "
        "terse scratchpad + one ecosystem object (code/name/one-line description/"
        "<=12 stems/<=12 exemplars/3-6 theme names/1-2 lines of evidence). Same "
        "shape as theme_split/theme_rename (1750, max completed 691) with a longer "
        "evidence field; 2500 leaves ~3x headroom. PROVISIONAL: re-derive from "
        "api_usage after the first real firings (expect <=2 per Sunday run)."),
    # theme_advisor's spend rows are phase-suffixed (theme_advisor_{discovery,split,
    # assignment}) but ONE call site serves all three — identical ceiling by construction.
    "theme_advisor_discovery": _ADVISOR,
    "theme_advisor_split": _ADVISOR,
    "theme_advisor_assignment": _ADVISOR,

    # ── operator-facing analysis ──
    "postmortem": OutputCeiling(
        4000, "POSTMORTEM_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "2026-08-16 raise from 1500: censored AGAIN (1 of 2 calls at-cap), so 1500 was "
        "still under the real need and the 08-08 raise only moved the wall. Both prior "
        "raises were sized as a multiple of a 4-6 sample that has now been wrong twice; "
        "4000 is deliberately generous rather than the next incremental step — a "
        "truncated call reads downstream as an EMPTY RESULT, not an error, so the cost "
        "of an over-wide ceiling is a few tokens and the cost of a tight one is silent "
        "corruption of an operator-facing analysis. STILL no completed sonnet-5 sample."),
    "system_review_weekly": OutputCeiling(
        8000, "SYSTEM_REVIEW_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "2026-08-16 raise from 2800: censored AGAIN (1/1 calls at-cap) — the third "
        "truncation for this caller (1200 -> 2800 -> here). Every prior estimate was "
        "sized off 4-6 runs that were THEMSELVES at-cap (10 of 15), so the sample never "
        "measured the real need and each raise just moved the wall. 8000 breaks that "
        "pattern deliberately: this is the WEEKLY OPERATOR REVIEW, it runs once a week, "
        "and a censored run silently truncates the digest he actually reads. #575 "
        "2026-08-21: thinking is left ON the model default for the first attempt "
        "(freeform digest prose, not a fixed schema) — this number is STILL a shared "
        "thinking+text budget on a clean run. NEW: one retry with thinking=DISABLED "
        "if the first attempt truncates (this caller had zero truncation handling "
        "before #575 despite 3 prior truncations)."),
    "description_backfill": OutputCeiling(
        2000, "DESCRIPTION_MODEL", "claude-haiku-4-5-20251001",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "35 haiku calls, max completed 724 (36% of cap)."),
    "market_agent_general": OutputCeiling(
        1024, "MARKET_AGENT_MODEL", "claude-haiku-4-5-20251001",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "n=1 completed at 213 (21% of cap)."),

    # ── orchestrator container ──
    "orchestrator": OutputCeiling(
        4096, "ORCHESTRATOR_MODEL", "claude-sonnet-5",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "Tool-use loop; 232 calls on 4-6, p99 1754, max completed 3517 (86%), zero "
        "truncations in 6 months."),
    "context_compression": OutputCeiling(
        2500, "COMPRESSION_MODEL", "claude-haiku-4-5-20251001",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "RAISED 2026-08-09 from 1024: 5/78 haiku calls censored at exactly 1024 "
        "(silently lossy compression); 2.5x the largest completed (993) ~ 2500."),
    "healthcheck": OutputCeiling(
        5, "HEALTHCHECK_MODEL", "claude-haiku-4-5-20251001",  # model-ok: provenance only — records which model this ceiling was MEASURED on, never selects one
        "Liveness ping — truncation BY DESIGN, response text discarded."),
    "perplexity_health": OutputCeiling(
        5, None, "sonar-pro",
        "Perplexity liveness ping — truncation BY DESIGN, response text discarded."),
}


def max_tokens_for(caller: str) -> int:
    """The registered output ceiling for a spend-tracker caller name.

    KeyError on an unknown caller is DELIBERATE — call sites bind at import, so a
    typo or an unregistered new caller fails at boot/test time, never silently."""
    return CEILINGS[caller].max_tokens


def callers_for_role(role: str) -> tuple[str, ...]:
    """Callers whose ceiling was sized against the model of `role` — the set the
    boot recorder flags when that role's resolved model changes."""
    return tuple(sorted(c for c, e in CEILINGS.items() if e.role == role))


def diagnose_truncation(
    caller: str,
    *,
    cap: int,
    this_call_tokens: int,
    mean_completed: float | None,
    typical_max_completed: int | None,
) -> str:
    """Caller-specific diagnosis for a truncated call (2026-08-19) — replaces the
    blanket "raise the ceiling" instruction the live/nightly alerts used to give,
    which was wrong for BOTH real cases the same week: theme_discovery is on the
    do-not-raise list below (a straight raise had already re-pegged it within
    days), and theme_validation truncated with 1000 tokens of headroom over a
    31-token mean (one oversized-input call, not a tight cap). Reads the caller's
    OWN measured history instead of prescribing one fix for every caller. Three
    outcomes, tried in order:

      1. DO-NOT-RAISE — caller is in DO_NOT_RAISE_FOR_AT_CAP_PRESSURE: raising is
         forbidden regardless of headroom; name the real remedy instead.
      2. NO HEADROOM — the caller's typical (clean, non-truncated) peak already
         sits at or above NEAR_CEILING_FRACTION of the cap: the cap may
         genuinely be the constraint.
      3. AMPLE HEADROOM, ONE OUTLIER — mean and peak sit well below the cap:
         this reads as an input anomaly on THIS call, not a ceiling problem.

    Numbers are always in the returned line — "which situation is this" is only
    credible with the evidence attached (operator ask, 2026-08-19).

    Kept DELIBERATELY SHORT: this renders inside a Telegram code block, which
    does NOT wrap on a phone (#477 parity fix, 2026-08-19 — the first version of
    this function produced a ~250-character unwrapped line). The "why" (input
    batching / forced-tool transport as the construction-side fix, the re-pegging
    history) stays in this registry's own comments above, not in the alert text.
    """
    if caller in DO_NOT_RAISE_FOR_AT_CAP_PRESSURE:
        if mean_completed is not None and typical_max_completed is not None:
            pct = round(100.0 * typical_max_completed / cap)
            return (f"do-not-raise — bound input, don't raise "
                     f"(peak {typical_max_completed}/{cap} {pct}%)")
        return f"do-not-raise — bound input, don't raise (cap {cap})"
    if mean_completed is None or typical_max_completed is None or mean_completed <= 0:
        return f"no completed-call history (cap {cap}, this call {this_call_tokens})"
    pct = round(100.0 * typical_max_completed / cap)
    if typical_max_completed >= NEAR_CEILING_FRACTION * cap:
        return (f"NO HEADROOM — peak {typical_max_completed}/{cap} {pct}%, "
                "cap may be the constraint")
    ratio = this_call_tokens / mean_completed
    return (f"AMPLE HEADROOM — mean {mean_completed:.0f}, peak "
            f"{typical_max_completed}/{cap} {pct}%, {ratio:.0f}x mean, check input")
