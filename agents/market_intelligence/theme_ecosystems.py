"""Theme ecosystems — ADR 0032 Phase 1 (read-model only).

Two-level surface borrowed from Marios Stamatoudis: ECOSYSTEM (E-*) over
sub-THEMES (T-* = the existing `mi_themes` rows). Themes stay the unit of
discovery/validation/lifecycle; this module is an AGGREGATE on top:

  1. Taxonomy loader — `theme_ecosystems.yaml` at repo root (operator-signed
     SSoT, 20 buckets + reserved E-UNASSIGNED). Mirrors data_gated_reviews.py:
     module-cached, fail-safe (parse failure -> log + empty list, never raise).
  2. Theme -> ecosystem assignment — Haiku (analysis_scratchpad-first tool),
     deterministic keyword_stems + exemplar-overlap fallback, else E-UNASSIGNED.
     Persisted in `mi_theme_ecosystems` (db.py accessors) + audited.
  3. D3 ecosystem score — `compute_ecosystem_scores`, a PURE function:
     member-union breadth-weighted with capped depth boost + thin-floor.
     Uses member `rs_composite` directly, NEVER the stored `score` column
     (verified scale landmine: promoted rows write score=rs_avg 0-100 while
     native themes cap at 80).
  4. `/themes` v2 render — `format_ecosystem_board`: ecosystems ranked by
     boosted score, sub-themes nested with global theme rank, Fading shown
     struck-through INSIDE its ecosystem, stage as a per-line tag. Falls back
     to a flat comp-ranked list when the mapping table is empty (pre-backfill)
     so /themes never breaks. `format_ecosystem_scorecard_compact` (#473) is
     the brief-sized sibling (same grouping/scoring via
     _group_and_rank_ecosystems) used by the evening-briefing scorecard.

  5. Parent resolution (#505, 2026-09-26) — `containment_parent` /
     `resolve_theme_parent`: the ONE reader of the overloaded `parent_theme`
     column (containment link on a live row; retirement SUCCESSOR pointer on a
     Retired row) and the ruling-(5) resolver — every theme is a CHILD of a
     real theme, a ROOT under its ecosystem, or a CATCH-ALL root under
     E-UNASSIGNED. `format_ecosystem_board` nests children under their parent
     (↳) — the relationship's first operator surface.

NO MONEY PATH: themes feed briefs + the shadow-judge theme-axis only. This
module never touches trade state or discovery/validation/lifecycle logic; it
READS parent_theme (never writes it — the engine's parent pass and Phase-2
routes own the writes).
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import yaml

from shared.output_ceilings import max_tokens_for

from agents.market_intelligence.constants import trimmed_mean
from agents.market_intelligence.audit_events import THEME_ECOSYSTEM_ASSIGNED
# Safe at module scope: briefing's own theme_ecosystems imports stay
# FUNCTION-level (briefing → theme_engine resolves before this line runs when
# briefing is imported first; the reverse order completes briefing fully).
# Do NOT add a module-level `import theme_ecosystems` to briefing.py — that
# would close the cycle. (#473 hoisted this out of _theme_line's per-call body.)
from agents.market_intelligence.briefing import STAGE_EMOJI, _breadth_phrase

logger = logging.getLogger(__name__)

# Repo-root SSoT (same layout as data_gated_reviews.yaml — see that loader).
_PATH = Path(__file__).resolve().parents[2] / "theme_ecosystems.yaml"

E_UNASSIGNED = "E-UNASSIGNED"

# ── #505 parent resolution (ruling (5), operator 2026-07-27) ───────────────
PARENT_KIND_CHILD = "child"          # nested under a real theme (containment link)
PARENT_KIND_ROOT = "root"            # sits directly under its ecosystem
PARENT_KIND_CATCH_ALL = "catch_all"  # root under E-UNASSIGNED (or not mapped yet)


def containment_parent(theme: dict) -> "str | None":
    """The theme's CONTAINMENT parent, or None. `mi_themes.parent_theme` is
    OVERLOADED: on a Retired row it is the retirement SUCCESSOR pointer
    (theme_auto_retired / Arm-B absorption / the #214 rename tombstone), never
    a sub-theme link. Reading it through this one function is the semantics
    split #506's orphan metric needs — a count of `parent_theme IS NOT NULL`
    without the stage guard reported 8 links on 2026-07-27 when 3 were real."""
    if theme.get("stage") == "Retired":
        return None
    return theme.get("parent_theme") or None


def resolve_theme_parent(theme: dict, eco_map: dict[str, str]) -> tuple[str, str]:
    """Ruling (5): every theme has a parent. Returns (kind, parent):
      ("child", <theme name>)   — a real containment parent exists
      ("root", <E-code>)        — no containment parent; its ecosystem is the parent
      ("catch_all", E-UNASSIGNED) — unmapped or in the reserved catch-all bucket
    Pure; the dry-run probe and the render share it."""
    parent = containment_parent(theme)
    if parent:
        return PARENT_KIND_CHILD, parent
    code = eco_map.get(theme.get("name") or "", E_UNASSIGNED) or E_UNASSIGNED
    if code == E_UNASSIGNED:
        return PARENT_KIND_CATCH_ALL, E_UNASSIGNED
    return PARENT_KIND_ROOT, code

# ── D3 score constants (ADR 0032 — illustrative pins; CHANGE_PROCESS N>=10
#    backtest before any of these gates a live decision. They gate NOTHING
#    live today: the score is a read-model for /themes + briefs.) ───────────
STRONG_RS_MIN = 80.0          # member counts as "strong" at rs_composite >= 80
DEPTH_COMP_MIN = 85.0         # sub-theme must post trimmed-mean comp >= 85
ELITE_PAIR_MIN_RS = 90.0      # 2-member sub-theme qualifies only if both >= 90
STRONG_FLOOR = 5              # strong(E) < 5 -> boost 0 (thin-ecosystem floor)
BOOST_CAP = 0.30
BOOST_DEPTH_COEF = 0.04
BOOST_STRONG_COEF = 0.015
# Depth near-dup dedup (implementation refinement of D3, documented deviation):
# the literal "count qualifying sub-themes" is gameable by re-listing the same
# cohort under N near-identical names (raw/strong are union-safe; depth alone
# was not). Two qualifying sub-themes whose member sets overlap at Jaccard >=
# this threshold count ONCE (highest-comp survivor). Genuine sub-structure —
# disjoint clusters, or PARENT_CHILD subsets like a 3-member vuln-mgmt child
# inside a 12-member parent (Jaccard 0.25) — still counts fully, which is the
# Marios "inherited from Themes" pop the depth term exists for.
DEPTH_NEAR_DUP_JACCARD = 0.6

# Keyword-fallback weights (deterministic classifier, used when Haiku
# abstains/errors). The theme NAME is the thesis — a stem hit there is strong
# signal; the description is long LLM prose full of incidental words ("credit",
# "power" inside "empowering"...) so it gets a fractional weight. Exemplar
# membership is strong evidence. Calibrated on a read-only dry run over the 65
# live active themes (2026-07-14): equal weighting mis-bucketed 3 REIT/insurance
# themes on description noise; name-weighted resolved all three.
_NAME_STEM_WEIGHT = 2.0
_DESC_STEM_WEIGHT = 0.5
_EXEMPLAR_WEIGHT = 2.0
# Minimum score to assign at all: at least ONE name-stem hit or ONE exemplar
# member. Mappings are sticky (ensure_theme_ecosystems never re-assigns), so a
# description-noise-only match must land in the E-UNASSIGNED triage lane rather
# than stick a wrong bucket (dry run: "Life Science Tools..." scored 0.5 on
# E-CYBR via an incidental description word).
_KEYWORD_MIN_SCORE = 2.0

# Cost hygiene: cap Haiku assignment calls per engine run. Steady state is
# ~1-5 births/night; the cap only bites on a cold backfill, where the
# remainder falls to the deterministic keyword path (and the nightly hook
# retries unmapped names next run). The backfill script raises this.
_MAX_HAIKU_PER_RUN = 25
# #796: rows the nightly hook re-asks the AI classifier about (provisional), births first in the same cap.
_PROVISIONAL_METHODS = frozenset({"keyword", "unassigned"})


# ═════════════════════════════════════════════════════════════════════════
# 1. Taxonomy loader (mirrors data_gated_reviews._load_registry + cache)
# ═════════════════════════════════════════════════════════════════════════

_TAXONOMY_CACHE: list[dict[str, Any]] | None = None
# Phase 3 (#471): active rows of mi_theme_ecosystems_dynamic, normalized to
# taxonomy entries by refresh_dynamic_taxonomy(). None = never refreshed.
_DYNAMIC_CACHE: list[dict[str, Any]] | None = None


def _load_taxonomy() -> list[dict[str, Any]]:
    """Load + cache the ordered ecosystem list from theme_ecosystems.yaml.

    Fail-safe: missing file / parse error / wrong shape -> log + empty list,
    never raise (a broken taxonomy must degrade /themes to the flat list,
    not crash it). Parse failures are NOT cached so a fixed file heals on
    the next call; a successful (possibly empty) load is cached.
    """
    global _TAXONOMY_CACHE
    if _TAXONOMY_CACHE is not None:
        return _TAXONOMY_CACHE
    if not _PATH.exists():
        logger.warning(f"theme_ecosystems.yaml not found at {_PATH} — ecosystem layer disabled")
        return []
    try:
        raw = yaml.safe_load(_PATH.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        logger.exception("theme_ecosystems.yaml parse failed — ecosystem layer disabled")
        return []
    if not isinstance(raw, dict):
        logger.error(f"theme_ecosystems.yaml top level is {type(raw).__name__}, expected mapping")
        return []
    entries = [e for e in (raw.get("ecosystems") or [])
               if isinstance(e, dict) and e.get("e_code")]
    _TAXONOMY_CACHE = entries
    return entries


def reset_taxonomy_cache() -> None:
    """Test hook — drop BOTH module caches so a monkeypatched _PATH reloads
    and no dynamic bucket leaks between tests."""
    global _TAXONOMY_CACHE, _DYNAMIC_CACHE
    _TAXONOMY_CACHE = None
    _DYNAMIC_CACHE = None


async def refresh_dynamic_taxonomy() -> int:
    """Phase 3 (#471): re-read the ACTIVE auto-promoted buckets from
    mi_theme_ecosystems_dynamic into the module cache. The Phase-1 loader is
    sync + module-cached and DB access is async — this is the seam. Fail-safe:
    on ANY DB error the PREVIOUS cache is kept (or stays None), logged, never
    raised — /themes degrades to the YAML-only taxonomy, never breaks.
    Returns the number of dynamic entries now cached."""
    global _DYNAMIC_CACHE
    try:
        from agents.market_intelligence.db import get_dynamic_ecosystems
        rows = await get_dynamic_ecosystems(active_only=True)
    except Exception as e:
        logger.warning(
            f"[theme ecosystems] dynamic taxonomy refresh failed — keeping "
            f"{len(_DYNAMIC_CACHE or [])} cached entr(y/ies): {e}")
        return len(_DYNAMIC_CACHE or [])
    _DYNAMIC_CACHE = [
        {
            "e_code": r["e_code"],
            "name": r.get("name") or r["e_code"],
            "description": r.get("description") or "",
            "keyword_stems": list(r.get("keyword_stems") or []),
            "exemplars": list(r.get("exemplars") or []),
            "dynamic": True,
            "created_at": r.get("created_at"),
        }
        for r in rows if r.get("e_code")
    ]
    return len(_DYNAMIC_CACHE)


def get_ecosystems() -> list[dict[str, Any]]:
    """The effective ordered ecosystem list: YAML entries in YAML order, then
    the active DYNAMIC (auto-promoted, #471) buckets, then E-UNASSIGNED —
    which stays LAST (the render sort key and Phase-1 tests pin that). YAML
    wins on an e_code collision (the graduation path: a proven auto bucket
    added to the YAML shadows its DB row, so retiring the row is seamless)."""
    base = _load_taxonomy()
    dyn = _DYNAMIC_CACHE or []
    if not dyn:
        return base
    yaml_codes = {e["e_code"] for e in base}
    extra = [d for d in dyn if d["e_code"] not in yaml_codes]
    if not extra:
        return base
    idx = next((i for i, e in enumerate(base) if e["e_code"] == E_UNASSIGNED), len(base))
    return base[:idx] + extra + base[idx:]


def get_ecosystem_map() -> dict[str, dict[str, Any]]:
    """e_code -> taxonomy entry lookup (YAML ∪ dynamic)."""
    return {e["e_code"]: e for e in get_ecosystems()}


def get_ecosystem_codes() -> list[str]:
    """Ordered e_codes (YAML order, dynamic before E-UNASSIGNED)."""
    return [e["e_code"] for e in get_ecosystems()]


# ═════════════════════════════════════════════════════════════════════════
# 2. D3 ecosystem score — PURE function
# ═════════════════════════════════════════════════════════════════════════

def _jaccard(a: frozenset, b: frozenset) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def compute_ecosystem_scores(
    ecosystem_to_themes: dict[str, list[dict]],
    theme_rs_data: dict[str, dict],
) -> dict[str, dict]:
    """D3 (ADR 0032) — per-ecosystem score aggregate. PURE: no I/O.

    Inputs:
      ecosystem_to_themes: e_code -> theme dicts (need "name", "tickers",
        "stage"; Fading/Retired themes may be included — they are excluded
        from members/depth here).
      theme_rs_data: ticker -> {"rs_composite": float, ...} (the
        get_rs_for_tickers shape). The stored mi_themes `score` column is
        deliberately ignored (mixed-scale landmine).

    Returns e_code -> {raw, strong, depth, boost, boosted, member_union,
    n_scored, n_active_themes}.

      members(E) = dedup union of tickers across active non-Fading sub-themes
      raw(E)     = trimmed_mean(rs_composite of members(E))
      strong(E)  = |{m : rs_composite >= 80}|
      depth(E)   = |{T : (>=3 members OR elite pair) AND comp >= 85}|,
                   near-duplicate member-sets (Jaccard >= 0.6) counted once
      boost(E)   = 0 if strong < 5 else min(0.30, 0.04*depth + 0.015*strong)
      boosted(E) = raw * (1 + boost)

    Anti-fragmentation: the union base means splitting a cohort into N
    near-dups changes neither raw nor strong, and the depth near-dup dedup
    means it doesn't inflate depth either — the same members score the same
    whether they live in 1 sub-theme or 8 near-copies. Genuinely distinct
    sub-clusters DO raise depth (the intended Marios boost).
    """
    def _rs(tk: str) -> float | None:
        d = theme_rs_data.get(tk) or {}
        return d.get("rs_composite")

    out: dict[str, dict] = {}
    for e_code, themes in ecosystem_to_themes.items():
        active = [t for t in (themes or [])
                  if t.get("stage") not in ("Fading", "Retired")]

        union: set[str] = set()
        for t in active:
            union.update(t.get("tickers") or [])
        member_union = sorted(union)

        rs_vals = [v for v in (_rs(tk) for tk in member_union) if v is not None]
        raw = trimmed_mean(rs_vals) if rs_vals else 0.0
        strong = sum(1 for v in rs_vals if v >= STRONG_RS_MIN)

        # depth — qualifying sub-themes, near-dup member-sets counted once
        qualifying: list[tuple[float, str, frozenset]] = []
        for t in active:
            tks = list(t.get("tickers") or [])
            t_rs = [v for v in (_rs(tk) for tk in tks) if v is not None]
            if not t_rs:
                continue
            comp = trimmed_mean(t_rs)
            if comp < DEPTH_COMP_MIN:
                continue
            is_elite_pair = (len(tks) == 2 and len(t_rs) == 2
                             and min(t_rs) >= ELITE_PAIR_MIN_RS)
            if len(tks) >= 3 or is_elite_pair:
                qualifying.append((comp, t.get("name") or "", frozenset(tks)))
        qualifying.sort(key=lambda q: (-q[0], q[1]))   # deterministic survivor order
        counted: list[frozenset] = []
        for _comp, _name, tkset in qualifying:
            if any(_jaccard(tkset, prev) >= DEPTH_NEAR_DUP_JACCARD for prev in counted):
                continue
            counted.append(tkset)
        depth = len(counted)

        boost = 0.0 if strong < STRONG_FLOOR else min(
            BOOST_CAP, BOOST_DEPTH_COEF * depth + BOOST_STRONG_COEF * strong)
        out[e_code] = {
            "raw": raw,
            "strong": strong,
            "depth": depth,
            "boost": boost,
            "boosted": raw * (1.0 + boost),
            "member_union": member_union,
            "n_scored": len(rs_vals),
            "n_active_themes": len(active),
        }
    return out


# ═════════════════════════════════════════════════════════════════════════
# 3. Theme -> ecosystem assignment (Haiku primary, keyword fallback)
# ═════════════════════════════════════════════════════════════════════════

_ECOSYSTEM_ASSIGN_TOOL = {
    "name": "assign_theme_ecosystem",
    "description": (
        "Assign one stock-market theme to exactly one primary ecosystem "
        "bucket from the fixed taxonomy."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            # analysis_scratchpad: brief notes. Never word it as "reason first" — see
            # tests/test_no_reasoning_first_prompts.py (sonnet-5-5 refused that, 2026-09-29).
            "analysis_scratchpad": {
                "type": "string",
                "description": (
                    "REQUIRED. Brief notes: (1) the theme's "
                    "core thesis from its name/description/members, (2) the 1-2 "
                    "candidate ecosystems and why, (3) the decision. This is how "
                    "you avoid a forced bad fit — E-UNASSIGNED is a valid answer."
                ),
            },
            "e_code": {
                "type": "string",
                "description": (
                    "The chosen ecosystem code, EXACTLY as listed in the taxonomy. "
                    "Use E-UNASSIGNED when no bucket clearly fits."
                ),
            },
        },
        "required": ["analysis_scratchpad", "e_code"],
    },
}


async def _assign_via_haiku(
    theme: dict, ecosystems: list[dict], sectors: dict[str, str]
) -> str | None:
    """One forced-tool Haiku call. Returns a validated e_code, or None on
    abstain (E-UNASSIGNED) / unknown code / no tool call — caller falls back.
    Raises on transport errors (caller catches + falls back)."""
    # Reuse the theme engine's client — do NOT hand-roll a new anthropic client.
    from agents.market_intelligence.theme_engine import _get_anthropic_client
    from shared.llm_models import ECOSYSTEM_ASSIGN_MODEL

    valid_codes = {e["e_code"] for e in ecosystems} | {E_UNASSIGNED}
    taxonomy_lines = [
        f"- {e['e_code']} — {e.get('name', '')}: {e.get('description', '')}"
        for e in ecosystems
    ]
    members = list(theme.get("tickers") or [])[:30]
    member_lines = [
        f"- {tk}" + (f" ({sectors[tk]})" if sectors.get(tk) else "")
        for tk in members
    ] or ["(no members listed)"]

    prompt = f"""You are classifying a stock-market theme into a FIXED taxonomy of primary ecosystems.

ECOSYSTEM TAXONOMY (choose exactly one e_code):
{chr(10).join(taxonomy_lines)}
- {E_UNASSIGNED} — Unassigned: use when NO bucket clearly fits the theme's core thesis.

THEME TO CLASSIFY:
Name: {theme.get('name', '')}
Description: {(theme.get('description') or '')[:400]}
Members (with sector where known):
{chr(10).join(member_lines)}

Rules:
- Classify by the theme's CORE thesis, not by an incidental member.
- Pick the MOST SPECIFIC bucket (e.g. AI-native security -> E-CYBR, not E-SAAS;
  AI silicon -> E-AISEMI, not E-AIINFRA).
- When genuinely torn between two buckets or nothing fits, answer {E_UNASSIGNED} —
  that is a correct answer, not a failure.

Call `assign_theme_ecosystem` with brief notes in `analysis_scratchpad` and
the single chosen `e_code`."""

    client = _get_anthropic_client()
    resp = await client.messages.create(
        model=ECOSYSTEM_ASSIGN_MODEL,
        max_tokens=max_tokens_for("theme_ecosystem_assignment"),
        tools=[_ECOSYSTEM_ASSIGN_TOOL],
        tool_choice={"type": "tool", "name": "assign_theme_ecosystem"},
        messages=[{"role": "user", "content": prompt}],
    )
    # S2/F9: safe wrapper — see spend_tracker.log_anthropic_call_safe
    from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
    await log_anthropic_call_safe(model=ECOSYSTEM_ASSIGN_MODEL,
                                  caller="theme_ecosystem_assignment",
                                  response=resp)

    tool_uses = [b for b in resp.content if getattr(b, "type", "") == "tool_use"]
    if not tool_uses:
        logger.warning(
            f"[theme ecosystems] Haiku returned no tool call for '{theme.get('name')}'")
        return None
    e_code = str((tool_uses[0].input or {}).get("e_code") or "").strip().upper()
    if e_code not in valid_codes:
        logger.warning(
            f"[theme ecosystems] Haiku returned unknown e_code {e_code!r} "
            f"for '{theme.get('name')}' — falling back")
        return None
    if e_code == E_UNASSIGNED:   # explicit abstain → keyword fallback decides
        return None
    return e_code


def _stem_hit(stem: str, text: str) -> bool:
    """A stem counts only as a WHOLE word, plural allowed (2026-12-11): substring matching put 'Auto Aftermarket,
    Powertrain ...' in AI cloud & datacenter ('power' in 'powertrain') and 'Las Vegas ...' resorts in Energy ('gas' in
    'vegas'). Replayed on the 92 keyword-assigned themes: those 2 change to unassigned, 1 tie re-orders
    ('Electronic Components & Photonic/Timing Devices for Aerospace' scored 'space' inside 'aerospace').
    The yaml must therefore list each word FORM meant (banking, retailer, railcar ...): the same day's review replay
    on all 142 live themes found 4 that had lost their bucket to the strict rule until those forms were added."""
    # 'utility' also matches 'utilities' (12-11 review): a y-stem takes its -ies plural
    root = re.escape(stem[:-1]) + r"(?:ys?|ies)" if stem.endswith("y") else re.escape(stem) + r"(?:s|es)?"
    return re.search(r"(?<![a-z0-9])" + root + r"(?![a-z0-9])", text) is not None


def keyword_fallback_ecosystem(
    name: str,
    description: str,
    tickers: list[str] | None,
    ecosystems: list[dict] | None = None,
) -> tuple[str, float]:
    """Deterministic fallback classifier: keyword_stems substring hits — in the
    theme NAME (+2 each, the thesis) or the description (+0.5 each, noisy
    prose) — plus exemplar-ticker overlap (+2 each). Best score >=
    _KEYWORD_MIN_SCORE wins (at least one name-stem hit or exemplar member —
    mappings are sticky, so description-noise-only matches go to triage);
    ties keep the first bucket in taxonomy order.
    Returns (e_code, score) — (E-UNASSIGNED, best sub-threshold score) when
    nothing matches strongly enough."""
    if ecosystems is None:
        ecosystems = get_ecosystems()
    name_l = (name or "").lower()
    desc_l = (description or "").lower()
    members = {str(t).upper() for t in (tickers or [])}

    best_code, best_score = E_UNASSIGNED, 0.0
    for e in ecosystems:
        code = e.get("e_code")
        if not code or code == E_UNASSIGNED:
            continue
        score = 0.0
        for stem in (e.get("keyword_stems") or []):
            s = str(stem).lower() if stem else ""
            if not s:
                continue
            if _stem_hit(s, name_l):
                score += _NAME_STEM_WEIGHT
            elif _stem_hit(s, desc_l):
                score += _DESC_STEM_WEIGHT
        exemplars = {str(x).upper() for x in (e.get("exemplars") or [])}
        score += _EXEMPLAR_WEIGHT * len(members & exemplars)
        if score > best_score:
            best_code, best_score = code, score
    if best_score < _KEYWORD_MIN_SCORE:
        return E_UNASSIGNED, best_score
    return best_code, best_score


async def assign_theme_to_ecosystem(
    theme: dict,
    *,
    sectors: dict[str, str] | None = None,
    use_llm: bool = True,
) -> dict:
    """Classify ONE theme into the fixed E-* taxonomy.

    Primary: Haiku (analysis_scratchpad-first forced tool). Fallback on
    abstain/error: keyword_stems + exemplar overlap. Else E-UNASSIGNED.
    Classification only — persistence + audit live in ensure_theme_ecosystems.

    Returns {"e_code", "method": haiku|keyword|unassigned, "llm_attempted",
    "detail"}. Never raises.
    """
    name = (theme.get("name") or "").strip()
    ecosystems = get_ecosystems()
    if not ecosystems or not name:
        return {"e_code": E_UNASSIGNED, "method": "unassigned",
                "llm_attempted": False,
                "detail": "empty taxonomy" if not ecosystems else "unnamed theme"}

    llm_attempted = False
    if use_llm:
        llm_attempted = True
        try:
            e_code = await _assign_via_haiku(theme, ecosystems, sectors or {})
            if e_code:   # validated, non-abstain
                return {"e_code": e_code, "method": "haiku",
                        "llm_attempted": True, "detail": ""}
            logger.info(
                f"[theme ecosystems] Haiku abstained on '{name}' — keyword fallback")
        except Exception as e:
            logger.warning(
                f"[theme ecosystems] Haiku assignment failed for '{name}' — "
                f"keyword fallback: {type(e).__name__}: {e}")

    e_code, score = keyword_fallback_ecosystem(
        name, theme.get("description") or "", theme.get("tickers") or [], ecosystems)
    if e_code != E_UNASSIGNED:
        return {"e_code": e_code, "method": "keyword",
                "llm_attempted": llm_attempted,
                "detail": f"keyword score {score:g}"}
    return {"e_code": E_UNASSIGNED, "method": "unassigned",
            "llm_attempted": llm_attempted,
            "detail": "no keyword/exemplar match"}


async def ensure_theme_ecosystems(
    themes: list[dict],
    *,
    dry_run: bool = False,
    use_llm: bool = True,
    max_llm_calls: int = _MAX_HAIKU_PER_RUN,
) -> list[dict]:
    """Assign every UNMAPPED (no mi_theme_ecosystems row) non-Retired theme in
    `themes` to an ecosystem; upsert + audit each unless dry_run. Since #796
    (2026-12-11) a keyword / unassigned row is provisional: the AI classifier
    retries it each run (after births, same cap) and a real answer replaces it.

    Called from run_theme_engine after _save_themes (births get mapped at
    birth; renames self-heal next run) and from the backfill script. Already
    mapped haiku / manual / operator_fix names are never re-assigned (re-mapping
    those is an operator action via the backfill script / SQL).

    Returns the assignment records (used by the backfill script's report).
    DB errors propagate — the run_theme_engine hook wraps this call.
    """
    from agents.market_intelligence import db as _db

    if not themes:
        return []
    # Phase 3 (#471): a birth may belong in an auto-promoted bucket — the
    # Haiku prompt and the keyword fallback both iterate get_ecosystems().
    await refresh_dynamic_taxonomy()
    existing = await _db.get_all_theme_ecosystems()
    todo = [t for t in themes
            if (t.get("name") or "").strip()
            and t["name"] not in existing
            and t.get("stage") != "Retired"]
    # Same-run duplicates (shouldn't happen post-save-dedup, but cheap to guard)
    seen: set[str] = set()
    deduped: list[dict] = []
    for t in todo:
        if t["name"] not in seen:
            seen.add(t["name"])
            deduped.append(t)
    todo = deduped
    # #796 (operator 12-11 "ok"): a keyword / unassigned row is PROVISIONAL — every misfiled live theme found on
    # 12-11 (5 of 142) came from the sticky keyword fallback. Each night the AI classifier retries those rows (after
    # the births, inside the same call cap); a real answer replaces the row, an abstain or error leaves it as it is.
    # Manual / operator_fix / haiku rows are never touched.
    retry: list[dict] = []
    if use_llm:
        try:
            prov = {r["theme_name"]: r for r in await _db.get_theme_ecosystem_rows()
                    if r.get("method") in _PROVISIONAL_METHODS}
        except Exception as e:  # loud-ok: the retry is an extra; births still map
            logger.warning(f"[theme ecosystems] provisional-row read failed — no retry tonight: {e}")
            prov = {}
        seen_r: set[str] = set()
        for t in themes:
            n = (t.get("name") or "").strip()
            if n in prov and n not in seen_r and t.get("stage") != "Retired":
                seen_r.add(n)
                retry.append({**t, "_prev": prov[n]})
    if not todo and not retry:
        return []

    # Sector context for the Haiku prompt — best-effort, advisory input only.
    sectors: dict[str, str] = {}
    try:
        all_members = sorted({tk for t in todo + retry for tk in (t.get("tickers") or [])})
        if all_members:
            sectors = await _db.get_sectors_batch(all_members)
    except Exception as e:
        logger.warning(
            f"[theme ecosystems] sector fetch failed — assigning without sectors: {e}")

    results: list[dict] = []
    llm_budget = max_llm_calls if use_llm else 0
    for t in todo:
        res = await assign_theme_to_ecosystem(t, sectors=sectors,
                                              use_llm=llm_budget > 0)
        if res.get("llm_attempted"):
            llm_budget -= 1
        record = {"theme_name": t["name"], **res, "dry_run": dry_run}
        results.append(record)
        if dry_run:
            continue
        await _db.upsert_theme_ecosystem(t["name"], res["e_code"], res["method"])
        await _db.log_audit_event(
            THEME_ECOSYSTEM_ASSIGNED,
            summary=f"'{t['name']}' → {res['e_code']} ({res['method']})",
            detail=(f"members={', '.join((t.get('tickers') or [])[:20])} | "
                    f"{res.get('detail', '')}"),
        )
    for t in retry:
        if llm_budget <= 0:
            break
        llm_budget -= 1
        prev = t.pop("_prev")
        try:
            e_code = await _assign_via_haiku(t, get_ecosystems(), sectors)
        except Exception as e:  # loud-ok: the row stays as it is; retried next night
            logger.warning(f"[theme ecosystems] Haiku retry failed for '{t['name']}': {type(e).__name__}: {e}")
            continue
        if not e_code:
            # #796 close 12-16: a retry abstain was silent, so "no Haiku attempt" could not be told from "abstained".
            logger.info(f"[theme ecosystems] Haiku abstained on retry of '{t['name']}' — row stays {prev.get('method')}")
            continue
        record = {"theme_name": t["name"], "e_code": e_code, "method": "haiku", "llm_attempted": True,
                  "detail": f"retry of {prev.get('method')} {prev.get('e_code')}", "dry_run": dry_run}
        results.append(record)
        if dry_run:
            continue
        await _db.upsert_theme_ecosystem(t["name"], e_code, "haiku")
        await _db.log_audit_event(
            THEME_ECOSYSTEM_ASSIGNED,
            summary=f"'{t['name']}' → {e_code} (haiku retry, was {prev.get('method')} {prev.get('e_code')})",
            detail=f"members={', '.join((t.get('tickers') or [])[:20])} | #796 provisional retry",
        )
    n_llm = sum(1 for r in results if r["method"] == "haiku")
    n_un = sum(1 for r in results if r["e_code"] == E_UNASSIGNED)
    logger.info(
        f"[theme ecosystems] assigned {len(results)} theme(s) "
        f"(haiku={n_llm}, unassigned={n_un}, dry_run={dry_run})")
    return results


async def load_ecosystem_assignments() -> dict[str, str]:
    """Fail-safe fetch of the theme_name -> e_code mapping for render surfaces.
    Any DB failure degrades to {} (flat /themes fallback) — never raises."""
    # Phase 3 (#471): every render surface funnels through here, so ONE
    # refresh makes auto-promoted buckets visible on /themes, the theme-only
    # rerun and the evening scorecard. Fail-safe inside (keeps the last cache).
    await refresh_dynamic_taxonomy()
    try:
        from agents.market_intelligence.db import get_all_theme_ecosystems
        return await get_all_theme_ecosystems()
    except Exception as e:
        logger.warning(
            f"[theme ecosystems] mapping unavailable — flat render fallback: {e}")
        return {}


# ═════════════════════════════════════════════════════════════════════════
# 4. /themes v2 render (pure formatting — Telegram Markdown lines)
# ═════════════════════════════════════════════════════════════════════════

def _strike(text: str) -> str:
    """Unicode combining strikethrough — parse-mode independent (legacy
    Telegram Markdown has no strike entity; MarkdownV2 migration not worth
    the escaping blast radius for one decoration)."""
    return "".join(ch + "\u0336" for ch in text)


def _member_preview(tickers: list[str], theme_rs_data: dict[str, dict],
                    top_n: int = 5) -> str:
    """Top members by RS (RS>=50 filter, same as the v1 render)."""
    pairs = [
        (tk, theme_rs_data[tk]["rs_composite"])
        for tk in tickers
        if theme_rs_data.get(tk, {}).get("rs_composite") is not None
        and theme_rs_data[tk]["rs_composite"] >= 50
    ]
    pairs.sort(key=lambda x: -x[1])
    return " · ".join(f"{tk} {int(rs)}" for tk, rs in pairs[:top_n])


CHILD_MARKER = "↳ "   # #505: a nested child line starts with this (after its indent)


def _theme_line(st: dict, rank: int | None, theme_rs_data: dict[str, dict],
                indent: str = "  ", marker: str = "") -> list[str]:
    """One rendered sub-theme (or flat-list) entry: rank + name + stage tag +
    RS + member count and breadth in plain words (#580: '6 stocks · 67% above
    20-day avg'; the old day-over-day Δ was removed — it read ~0 all day), then a
    member preview line. `marker` (#505) prefixes the first line only — the
    preview keeps its column under the name."""
    stage = st.get("stage", "?")
    emoji = STAGE_EMOJI.get(stage, "")
    breadth = _breadth_phrase(st)
    breadth_str = f" · {breadth}" if breadth else ""
    rank_str = f"#{rank} " if rank is not None else ""
    lines = [
        f"{indent}{marker}{rank_str}{emoji}*{st['name']}*"
        f"  _[{stage}]_  RS {int(st['comp'])}{breadth_str}"
    ]
    preview = _member_preview(st.get("tickers") or [], theme_rs_data)
    if preview:
        lines.append(f"{indent}{' ' * len(marker)}    {preview}")
    return lines


def _nested_theme_lines(group_active: list[dict], global_rank: dict[str, int],
                        theme_rs_data: dict[str, dict]) -> list[str]:
    """#505 — one ecosystem group's active themes with every CHILD nested under
    its containment parent (`↳`, one extra indent per level; chains render as
    deeper indents). Order is unchanged for roots (the group's comp order);
    children follow their parent, in comp order. A child whose parent is not
    an active theme of THIS group (Fading, retired, mapped elsewhere) stays in
    place and carries an inline `↳ under <parent>` tag instead — the link is
    shown, never hidden. Cycle-safe (a visited set), so a bad row can't loop."""
    names = {st["name"] for st in group_active}
    kids_of: dict[str, list[dict]] = {}
    for st in group_active:
        p = containment_parent(st)
        if p and p in names and p != st["name"]:
            kids_of.setdefault(p, []).append(st)
    nested = {k["name"] for kids in kids_of.values() for k in kids}
    lines: list[str] = []
    seen: set[str] = set()

    def emit(st: dict, depth: int) -> None:
        if st["name"] in seen:
            return
        seen.add(st["name"])
        indent = "  " + "    " * depth
        marker = CHILD_MARKER if depth else ""
        entry = _theme_line(st, global_rank.get(st["name"]), theme_rs_data,
                            indent=indent, marker=marker)
        p = containment_parent(st)
        if depth == 0 and p and p != st["name"]:
            entry[0] += f"  {CHILD_MARKER}_under {p}_"
        lines.extend(entry)
        for kid in kids_of.get(st["name"], []):
            emit(kid, depth + 1)

    for st in group_active:
        if st["name"] in nested:
            continue  # rendered under its parent
        emit(st, 0)
    for st in group_active:   # safety net: a cycle among children never drops a theme
        emit(st, 0)
    return lines


def _group_and_rank_ecosystems(
    scored_themes: list[dict],
    fading: list[dict],
    theme_rs_data: dict[str, dict],
    eco_map: dict[str, str],
) -> tuple[list[str], dict[str, list[dict]], dict[str, list[dict]], dict[str, dict]]:
    """Shared grouping + D3 scoring + display order for every ecosystem render
    (full /themes board AND the compact brief scorecard — ONE scoring path,
    #473; the surfaces must never disagree on grouping or rank).

    Returns (ordered_codes, active_by_eco, fading_by_eco, scores). Codes are
    sorted boosted-desc with taxonomy-order tiebreak, E-UNASSIGNED pinned last.
    """
    active_by_eco: dict[str, list[dict]] = {}
    for st in scored_themes:
        active_by_eco.setdefault(eco_map.get(st["name"], E_UNASSIGNED), []).append(st)
    fading_by_eco: dict[str, list[dict]] = {}
    for t in fading:
        fading_by_eco.setdefault(eco_map.get(t.get("name"), E_UNASSIGNED), []).append(t)

    # Score input: every theme (compute filters Fading itself).
    eco_to_all: dict[str, list[dict]] = {}
    for code in set(active_by_eco) | set(fading_by_eco):
        eco_to_all[code] = (
            [{"name": st["name"], "tickers": st.get("tickers") or [],
              "stage": st.get("stage", "")} for st in active_by_eco.get(code, [])]
            + [{"name": t.get("name"), "tickers": t.get("tickers") or [],
                "stage": "Fading"} for t in fading_by_eco.get(code, [])]
        )
    scores = compute_ecosystem_scores(eco_to_all, theme_rs_data)

    tax_order = {code: i for i, code in enumerate(get_ecosystem_codes())}

    def _sort_key(code: str):
        # E-UNASSIGNED pinned last; else boosted desc, taxonomy order tiebreak.
        if code == E_UNASSIGNED:
            return (1, 0.0, 0, code)
        s = scores.get(code) or {}
        return (0, -s.get("boosted", 0.0), tax_order.get(code, 999), code)

    return sorted(eco_to_all, key=_sort_key), active_by_eco, fading_by_eco, scores


def format_ecosystem_board(
    scored_themes: list[dict],
    fading: list[dict],
    theme_rs_data: dict[str, dict],
    eco_map: dict[str, str],
) -> list[str]:
    """The /themes v2 body (list of Telegram Markdown lines, no header).

    With a mapping: ecosystems ranked by boosted D3 score, header per
    ecosystem, sub-themes nested with their GLOBAL theme rank, Fading
    sub-themes struck-through inside their ecosystem, stage as a per-line
    tag, E-UNASSIGNED last. Without a mapping (pre-backfill / DB down):
    flat list ranked by comp — which already fixes the Mainstream-buried-
    below-Nascent stage-order bug (the old render grouped
    Accelerating -> Nascent -> Mainstream).

    `scored_themes` is _compute_scored_themes output (comp-desc sorted);
    `fading` is the raw Fading theme dicts it set aside.
    """
    lines: list[str] = []

    if not eco_map:
        # ── Flat fallback — ranked by comp, stage as a tag ────────────────
        for rank, st in enumerate(scored_themes, 1):
            lines.append("")
            lines.extend(_theme_line(st, rank, theme_rs_data, indent=""))
        if fading:
            fading_names = " · ".join(t.get("name", "?") for t in fading[:5])
            lines.append(f"\n🔻 _Fading: {fading_names}_")
        return lines

    # ── Ecosystem view ────────────────────────────────────────────────────
    global_rank = {st["name"]: i for i, st in enumerate(scored_themes, 1)}

    ordered, active_by_eco, fading_by_eco, scores = _group_and_rank_ecosystems(
        scored_themes, fading, theme_rs_data, eco_map)
    tax = get_ecosystem_map()

    rank = 0  # ecosystem rank prefix (1., 2., …) — E-UNASSIGNED stays unnumbered
    for code in ordered:
        s = scores.get(code) or {}
        disp = (tax.get(code) or {}).get("name") or ""
        group_active = active_by_eco.get(code, [])
        group_fading = fading_by_eco.get(code, [])

        if code == E_UNASSIGNED:
            title = f"*{code}{' ' + disp if disp else ''}*"
            n = len(group_active) + len(group_fading)
            lines.append(f"\n❔ {title} — {n} theme(s) awaiting mapping")
        else:
            rank += 1
            title = f"*{rank}. {code}{' ' + disp if disp else ''}*"
            if not s.get("member_union"):
                lines.append(f"\n{title} — all sub-themes Fading")
            else:
                raw_i = round(s["raw"])
                boosted_i = round(s["boosted"])
                stat = (f"raw {raw_i} → boosted {boosted_i} (Δ+{boosted_i - raw_i})"
                        if s.get("boost", 0) > 0 else f"raw {raw_i}")
                lines.append(
                    f"\n{title} — {stat} · {len(s['member_union'])} names "
                    f"· {s['strong']} RS80+")

        # #505: children nested under their containment parent (↳); roots keep
        # the group's comp order.
        lines.extend(_nested_theme_lines(group_active, global_rank, theme_rs_data))
        for t in group_fading:    # struck-through INSIDE the ecosystem
            fade_line = f"  🔻 {_strike(t.get('name') or '?')} _(Fading)_"
            fade_parent = containment_parent(t)
            if fade_parent:
                fade_line += f"  {CHILD_MARKER}_under {fade_parent}_"
            lines.append(fade_line)

    return lines


def format_ecosystem_scorecard_compact(
    scored_themes: list[dict],
    fading: list[dict],
    theme_rs_data: dict[str, dict],
    eco_map: dict[str, str],
    max_ecosystems: int = 7,
    max_subthemes: int = 2,
) -> list[str]:
    """Brief-sized ecosystem view for the evening scorecard (#473, ADR 0032
    render-seam completion): top `max_ecosystems` ecosystems ranked by boosted
    D3 score — the SAME grouping/scoring as format_ecosystem_board via
    _group_and_rank_ecosystems, sized for a multi-section Telegram brief
    instead of the full ~19-ecosystem board. Each ecosystem: one header line
    (boosted score · names · RS80+) + its top `max_subthemes` sub-themes with
    a short member preview. Overflow ecosystems, unmapped themes and Fading
    collapse into a one-line footnote.

    Returns [] when the mapping is empty OR nothing renders (e.g. every theme
    unmapped) — the briefing then falls back to its legacy stage-grouped
    scorecard, so the brief never breaks on the ecosystem layer.
    """
    if not eco_map or not (scored_themes or fading):
        return []

    ordered, active_by_eco, fading_by_eco, scores = _group_and_rank_ecosystems(
        scored_themes, fading, theme_rs_data, eco_map)
    tax = get_ecosystem_map()

    lines: list[str] = []
    shown = 0
    hidden = 0
    for code in ordered:
        if code == E_UNASSIGNED:
            continue   # collapsed footnote below
        group_active = active_by_eco.get(code, [])
        if not group_active:
            continue   # all-Fading ecosystems don't earn brief space
        if shown >= max_ecosystems:
            hidden += 1
            continue
        shown += 1
        s = scores.get(code) or {}
        disp = (tax.get(code) or {}).get("name") or ""
        title = f"*{shown}. {code}{' ' + disp if disp else ''}*"
        lines.append("")
        lines.append(f"{title} — {round(s.get('boosted', 0.0))} "
                     f"· {len(s.get('member_union') or [])} names "
                     f"· {s.get('strong', 0)} RS80+")
        for st in group_active[:max_subthemes]:   # already comp-desc in group
            emoji = STAGE_EMOJI.get(st.get("stage", ""), "")
            breadth = _breadth_phrase(st)   # #580 — plain words, same as the board
            breadth_str = f" · {breadth}" if breadth else ""
            preview = _member_preview(st.get("tickers") or [], theme_rs_data, top_n=3)
            preview_str = f" — {preview}" if preview else ""
            lines.append(f"  {emoji}*{st['name']}* RS {int(st['comp'])}"
                         f"{breadth_str}{preview_str}")
        extra = len(group_active) - max_subthemes
        if extra > 0:
            lines.append(f"  _+{extra} more sub-theme(s)_")

    if shown == 0:   # mapping exists but matched nothing renderable → fallback
        return []

    n_unassigned = (len(active_by_eco.get(E_UNASSIGNED, []))
                    + len(fading_by_eco.get(E_UNASSIGNED, [])))
    footnotes = []
    if hidden:
        footnotes.append(f"+{hidden} more ecosystem(s)")
    if n_unassigned:
        footnotes.append(f"❔ {n_unassigned} unmapped")
    if fading:
        footnotes.append("🔻 Fading: "
                         + " · ".join(t.get("name", "?") for t in fading[:5]))
    footnotes.append("/themes = full board")
    lines.append("")
    lines.append("_" + "  ·  ".join(footnotes) + "_")
    return lines
