"""#651 — the judge names groups our theme engine does not have; capture them, then measure
how LATE the engine is.

THE OBSERVATION (operator 2026-09-12): *"on EP alerts, the judge will say it may have spotted a
theme which isn't in our theme list."* Confirmed in the data — of 150 alerts with a stored
rationale since 2026-07-01, 105 mention a theme, and they name real things: SEI 09-08 *"AI
data-center power buildout"*, SNOW 09-03 *"the live AI infrastructure theme"*, AGX 09-03 *"ag
re-rating"* and *"LNG export cohorts"* while saying no active theme matched. The judge's
structured verdict has no field for any of this; it survives only as prose in
`mi_ep_alerts.judge_rationale`, parsed by nothing. (#322's feed writes a sector+date STUB for
the fire, deliberately never the name — see judge_theme_gap.py. This module captures the NAME.)

THE GOAL is not a list of names. The whole theme north-star is EARLINESS (subtle RS -> early
theme -> mature -> own the leaders before mainstream), and there is no number for how late the
engine is. The mechanism: where a judge-named group RECURS across two or more tickers before the
engine creates a matching theme, the gap between those dates IS the lateness, in days.

WHY RECURRENCE IS THE FILTER (load-bearing, no tuned threshold): one mention is a story, not a
theme. Two names moving under one story is the definition of a theme, so recurrence drops the
noise without a score. `recurring_groups` requires >= 2 DISTINCT TICKERS, never 2 mentions.

WHY A MODEL PASS, NOT A REGEX: a conservative pattern pass over the same rationales returned 200
matches, mostly sentence fragments ("and there is no active", "aligns with a hot"). A heuristic
extractor would bury the real candidates in junk. Haiku 4.5 at ~300 in / ~60 out tokens per
alert priced the whole historical pass at ~$0.07 and the forward flow at pennies a month —
operator-approved 2026-09-12.

A GROUP NAMED ONLY TO REJECT IT IS NOT THE STOCK'S GROUP (bug fix 2026-12-31, single-case trigger
FCX: "the story does not match the active China ADR cohort" was stored as FCX's group, paged under
Copper Miners and offered as its new name). The tool requires a `relation` per group: the stock's
own story, a group it joins, or a group it is set apart from. `_coerce_groups` drops only the last
(a missing or unusable answer is kept and counted), outside the MAX_GROUPS_PER_ALERT cap. Three
named answers since 2027-01-01: the first version asked yes/no "does the stock trade with this
group", and the model answered no for a stock's OWN story whenever the text added that we track no
cohort for it (two paid runs; `scripts/probes/_rejected_group_1231/RUN1_2027-01-01.md`, RUN2).
Dropped groups are not stored as rows; the `judge_named_themes_extracted` audit row lists each with
its full sentence (the nightly job writes no capture file). A wrong drop is undone by inserting
the group's row by hand from that audit line (an alert with any row is never read again). The model decides what a rejection is. The one phrase rule, `_NOT_A_GROUP`,
drops an answer that names the absence of a group ("No active theme match"). Rows
stored before this fix are NOT filtered by code.

THE SURFACE (second half, 2026-09-12 — measured first: of 45 groups over 144 alerts, 7 recurred
across >=2 tickers and 2 were named 8-11 days BEFORE the engine had the theme; 2 more matched
nothing we ever had). A silent list is the same trap as a fill that quietly stops — nobody reads
it, nothing happens. `surface_new_candidates` (nightly, after the sweep) fires when a group
reaches its SECOND distinct ticker and matches no theme the engine EVER held (same
`lead_time_report` rule the operator already read): it SEEDS a shadow candidate
(`db.persist_judge_named_seed`, source 'judge_named' — the `persist_reactivation_seed` shape)
and pages ONCE with the EXISTING one-tap promote button (`theme_synthesis.build_synthesis_keyboard`
-> `tpromo:` -> `/promotetheme_id` -> `theme_engine.promote_candidate_by_name`). No creation path
is invented; the engine's own `_PROMOTE_MIN_MEMBERS` bar applies at the tap. ~one page a month.
  - The trigger is at 2 tickers, the promote bar is 3: the alert says how many names it has;
    while the judge keeps naming the group the seed is re-written nightly with the CURRENT
    ticker set (`SEED_REFRESH_DAYS`), so the original alert's button goes live when a third
    name lands — the button resolves the name against the newest candidate row.
  - Dedupe is per group key, FOREVER (`db.get_judge_named_surfaced_keys`): a 3rd/4th ticker
    never re-pages. The dedupe row is written only AFTER a successful send — a lost page
    retries next night (a duplicate is loud; a silent loss is the failure this exists to end).
  - LIVENESS: every evaluation writes a `judge_named_theme_candidates_evaluated` audit row
    with counts and, per recurring group, which theme suppressed it. A month with no page
    reads the SAME whether the trigger works or died; that row is what tells them apart.

MATCH RULES (two, membership preferred — 2026-12-03). A judge-named group "matches a theme of
ours" when EITHER holds; if both, MEMBERS wins and is recorded (`match["rule"]` = "members" /
"name"; the report and the liveness audit row print it):
  - MEMBERS: on some date within [first_named_date - 7d, last_named_date], ONE theme's member
    list (`mi_themes.tickers` that day) contains >= 2 of the group's tickers AND >= half of
    them (ticker match case-insensitive). The theme's FIRST-EVER date (rename lineage via
    `theme_first_seen`) stays the lead-time anchor.
  - NAME: the Jaccard / containment token rule in `match_theme`.
  Why (defect 2026-12-03): "cybersecurity sector rally" on NET + NTSK paged as matching nothing
  while our "Network Security & Zero-Trust Edge" held BOTH on both dates — the judge words a
  group differently from our theme names, so a name-only match false-pages. Near-misses printed
  beside a verdict prefer themes sharing >= 1 ticker (shared tickers shown) over name overlap.
  A matched group never gets the "no theme of ours matches" page; since 2026-12-03 it gets the
  page its SCENARIO calls for (next section) or stays silent with the reason in the audit row.

SCENARIO PAGES (2026-12-03, operator rulings the same day — he liked the NET/NTSK catch, but the
list was 2 names and the promote button would have duplicated a theme we already hold). What
decides the page is HOW MUCH OF THE THEME MOVED THAT DAY, never "the group covers X% of the
theme" (the judge's names covered 2 of 16 members on 12-03 — any coverage bar files a sector
rally under "narrow"). Everything day-based is anchored on the key's LATEST naming date `D`
only: one key covered two events (NTSK 11-19 earnings sympathy, NET 12-03 the NSA advisory).
  Symbols: N = tickers the judge named for the key (all dates); S = named on D; W = other
  same-day gappers whose grader news names the same event (`same_event_names`); E = S ∪ W;
  G = N ∪ W (two keys that PAGE on the same D split the day's W by `assign_same_news`: a name
  stays only on the page of the group it belongs to; an unowned one is X, kept only where that
  key's own matcher found it: counted in E, shown, never seeded; on a "Rally inside our theme"
  page it gets an Add button like any addable name — operator ruling 2026-12-03 R1);
  T = the theme `match_theme` returns; P(X) = of theme X's members with both closes,
  the share in E or up >= MOVE_BAR_PCT on D (`theme_participation`); echo = the NAME rule also
  matches T (the judge repeated our own theme name).
  GATE for every new page kind: D within PAGE_WINDOW_DAYS (so the first run after a deploy
  pages nothing from history), no sent page for (key, D), and theme-sized — |E| >= 3, or |N|
  reaches 3 for the first time on D. First hit wins (`classify_group`):
    0. LIVE HOLDER (fix 2026-12-03): when T is unmatched or not live, ONE live theme (any
       non-Retired stage, Fading included) holding >= 2 and >= half of E — or of G, or of N —
       IS T, and 1/3 (and silent/deferred) apply to it. A retired match never wins over a live
       theme holding the names (the quantum key matched the retired 'Quantum Computing
       Pure-Plays' while the live 'Quantum Computing Hardware Pure-Plays' held IONQ/QNT/RGTI:
       a duplicate Promote). Two themes tying at the bar fall through (to "spans", or with a
       retired T to "retired" — a known limit, docs/architecture/theme_engine.md).
    1. T matched and live, and (P(T) >= SAME_MOVE_SHARE or echo or the group's name is one
       sector's day — `is_sector_day_label`, "cybersecurity sector rally" claims the theme moved;
       review fix 2026-12-03, single-case trigger) -> "same_move"
       "Rally inside our theme: <T>": every member with the day's %, then the same-news names
       not in it and where each sits. NO promote. "Add <tk>" per addable name (+ "Add all";
       unowned X names included, ruling 12-03 R1), and "Rename our theme to <group>" only when
       `rename_offer` passes.
    2. T not matched, but a live theme holds >= 2 of G with P >= SAME_MOVE_SHARE -> "same_move"
       for that theme (the theme-in-motion rule: 12-03 stays this page even had only NET been
       named).
    3. T matched and live, P < SAME_MOVE_SHARE, not echo, not a sector's day -> "sub_driver": "New driver inside
       <T>: <group>" with "Promote as sub-theme of <T>" (writes the parent link). No add;
       "Rename our theme to <group>" when `rename_offer` passes (ruling 12-03 R3).
    4. T matched but not live -> "retired": promote under the GROUP's name.
    5. otherwise the promote page: "spans" (>= 2 live themes each hold >= 2 of G), else the
       unchanged "no theme of ours matches" page — which now also fires for a key the judge
       named on ONE stock when the day's news gives 3+ names (PAGE_ONE_NAME_KEYS).
  Not paged: matched with nothing theme-sized ("silent"), or under MIN_PRICED_SHARE of the
  theme has a close for D yet ("deferred" — no page row, retried next night). Both are written
  into the nightly audit row with the reason.
  DEDUPE: promote-type pages stay forever-by-key (the 09-14 "leave as is" ruling); a
  "same_move" page is one per (key, D), one per theme per D, and at most one per theme per
  ROW2_REPAGE_DAYS unless it offers a name never offered before. A key that got a "same_move"
  page never later gets the "no theme matches" page.
  HIS TAP ONLY: a page writes one row in `mi_judge_named_pages` (and, for promote pages, the
  shadow seed). Adding a member, filing a rename and promoting a sub-theme happen ONLY in
  `judge_named_press.py`, on a press that carries the page's random token.

THE LINE (never crossed here): a ZERO-AUTHORITY post-process over text the judge already wrote.
  - Does NOT touch the judge's prompt or call path, so it cannot move a grade.
  - Writes ONLY `mi_judge_named_themes`, a SHADOW CANDIDATE row (never `mi_themes`), one
    `mi_judge_named_pages` row per page, and audit rows. Creates no theme, moves no
    membership, renames nothing, reaches no grade / entry / exit / size.
    Nothing here promotes, adds or renames — the tap is HIS (`judge_named_press`); the seed
    is a candidate, not a theme. Reads (never writes) the gap board's stored grader news and
    the day's closes to build a page — an operator DISPLAY read, like `/why`.
  - Anti-circularity as #322: the judge's own inputs (`db.get_narrative_theme_candidates`,
    `ep_grade_judge.assemble_judge_inputs`) never select from this table, and the
    'judge_named' seed source is outside AUTO_PROMOTE_THEME_SOURCES, the judge's narrative
    feed AND the #491 assignment-pool exemption (SEEDED_ASSIGN_SOURCES, an operator-ruled
    scope) — pinned by tests/test_651_judge_named_themes.py — so a judge inference can never
    become the judge's own future corroborating evidence.
  - Off the alert hot path by construction: the NIGHTLY sweep (`extract_pending`, scheduler
    job `judge_named_themes_extract`) does the work; the 5-minute scan never waits on it.

COST DISCIPLINE (CLAUDE.md): capture ONCE, read many. `extract_pending` appends every raw model
output to a JSONL capture file BEFORE the DB write; the report reads from the table OR the
capture, so a paid pass is never re-run to re-read it. A sentinel row (`NONE_KEY`) marks an
alert whose rationale named nothing, so the sweep never re-bills it; a FAILED extraction writes
nothing and is retried the next night.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from agents.market_intelligence.db import (
    JUDGE_NAMED_CANDIDATE_EVENT, JUDGE_NAMED_EVALUATED_EVENT, JUDGE_NAMED_PAGE_EVENT,
    JUDGE_NAMED_SEED_SOURCE,
    get_active_themes, get_all_theme_exclusions, get_catalyst_news_rows, get_cooldown_set,
    get_day_pct_moves, get_judge_named_pages, get_judge_named_surfaced_keys,
    get_judge_named_theme_rows, get_judge_named_themes_pending,
    get_pool, get_score_visibility, get_theme_name_history, get_theme_rename_edges,
    get_unreported_theme_rename_refusals, insert_judge_named_page, insert_judge_named_theme_row,
    log_audit_event, mark_judge_named_page_sent, mark_theme_rename_refusals_reported,
    persist_judge_named_seed, resolve_theme_aliases,
)
from shared.llm_models import JUDGE_NAMED_THEMES_MODEL, pricing_for
from shared.llm_response import is_truncated, usage_tokens
from shared.output_ceilings import max_tokens_for

logger = logging.getLogger(__name__)

# Sentinel canonical_key for "extracted, the rationale named no group". A ROW, not an absence,
# so the pending query can tell "never looked" from "looked, nothing there".
NONE_KEY = "(none)"
MAX_EVIDENCE_LEN = 300
MAX_GROUPS_PER_ALERT = 5
# The first alert with a judge rationale worth reading (the grounded-judge era).
DEFAULT_SINCE = date(2026, 7, 1)

_SEM = asyncio.Semaphore(4)
_client = None


# ═══════════════════════════════════════════════════════════════════════════════════
# Extraction — the one paid call, structured by a forced tool (no string parsing)

# How the rationale relates the stock to a group it names. Only SET_APART is dropped.
SET_APART = "set_apart"
RELATIONS = ("own_story", "joins", SET_APART)
# "No active theme match" is the absence of a group written as a name (4 tickers in the 2027-01-01 paid
# run, all with the key "no"): recorded, it would recur across stocks and page as a group of its own.
_NOT_A_GROUP = re.compile(r"no (active|theme|narrative|cohort|group|match|clear|tie)\b", re.IGNORECASE)

EXTRACT_TOOL: dict[str, Any] = {
    "name": "record_named_groups",
    "description": (
        "Record every GROUP / THEME / COHORT the judge's rationale says this stock trades "
        "under. A group is a story shared by several companies (e.g. 'AI data-center power "
        "buildout', 'LNG export', 'bitcoin miners', 'GLP-1'), NOT the company itself, NOT the "
        "catalyst type (an earnings beat, a contract, buyout talk), NOT a mention of a theme "
        "that does not say which one ('a hot theme'), NOT a bare sector word unless the "
        "rationale frames it as the story the stock is moving with. Zero groups is a valid "
        "and common answer — record nothing rather than invent a group. A group the rationale "
        "names only to say the stock does not belong to it is still listed, with "
        "relation 'set_apart'."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "groups": {
                "type": "array",
                # Room for rejected groups beside the kept ones; the cap on KEPT is in code.
                "maxItems": 2 * MAX_GROUPS_PER_ALERT,
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "The group in the judge's own words, short (2-6 words).",
                        },
                        "canonical_key": {
                            "type": "string",
                            "description": (
                                "A 2-4 word lowercase hyphenated label for the SAME group that "
                                "another alert would also produce for it — e.g. "
                                "'ai-data-center-power', 'lng-export', 'bitcoin-miner'. Drop "
                                "filler like 'theme', 'cohort', 'live', 'the'."
                            ),
                        },
                        "evidence": {
                            "type": "string",
                            "description": (
                                "The judge's own sentence (verbatim, <=300 chars) that names "
                                "this group."
                            ),
                        },
                        "judge_says_untracked": {
                            "type": "boolean",
                            "description": (
                                "true if the rationale states that NO active/tracked theme "
                                "matched this group; false if it says the group IS a tracked "
                                "theme; omit if it does not say."
                            ),
                        },
                        "relation": {
                            "type": "string",
                            "enum": list(RELATIONS),
                            "description": (
                                "How the rationale relates this stock to this group. "
                                "own_story: the group is what this stock's own business, news or "
                                "move is about. Choose it also when the text says none of the "
                                "active or tracked cohorts matches that story. "
                                "joins: the text places the stock in, next to, or moving with a "
                                "cohort or theme, member or not. "
                                "set_apart: the text names the group only to say the stock's story "
                                "does not match it, or as a contrast."
                            ),
                        },
                    },
                    "required": ["name", "canonical_key", "evidence", "relation"],
                },
            },
        },
        "required": ["groups"],
    },
}

_SYSTEM = (
    "You are a precise extractor reading a trading judge's written rationale for one stock's "
    "gap-up. Your ONLY job is to record the market GROUP(S) the rationale says the stock is "
    "moving with — the shared story several companies trade under. Quote the judge; never "
    "infer a group the text does not name. If the text names none, return an empty list. "
    "Give each group its relation: own_story, joins, or set_apart. When one sentence says the "
    "stock's own story matches none of the active cohorts, the story is own_story and the cohorts "
    "are set_apart; list both."
)


def build_prompt(ticker: str, alert_date: Any, rationale: str) -> str:
    ad = alert_date.isoformat() if hasattr(alert_date, "isoformat") else str(alert_date)
    return (
        f"Ticker: {ticker}\nAlert date: {ad}\n\nJudge rationale:\n\"\"\"\n{rationale}\n\"\"\"\n\n"
        "Record every group/theme/cohort this rationale names, with its relation to the stock. "
        "Empty is fine."
    )


def _get_client():
    global _client
    if _client is None:
        from shared.llm_client import make_async_anthropic
        _client = make_async_anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
    return _client


def _coerce_groups(raw: Any) -> tuple[list[dict], list[dict]]:
    """-> (kept, rejected). Rejected = the model answered `relation` set_apart. A missing or
    unknown answer keeps the group, marked
    `flag_unusable` so the sweep can count it. The cap applies to KEPT groups only."""
    out: list[dict] = []
    rejected: list[dict] = []
    if not isinstance(raw, list):
        return out, rejected
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:120]
        key = normalize_key(str(item.get("canonical_key") or "") or name)
        if not key:
            continue
        evidence = str(item.get("evidence") or "").strip()[:MAX_EVIDENCE_LEN]
        answer = str(item.get("relation")).strip().lower()
        if answer == SET_APART or _NOT_A_GROUP.match(name):   # both are listed in the audit row
            rejected.append({"name": name or key, "canonical_key": key, "evidence": evidence})
            continue
        if key in seen or len(out) >= MAX_GROUPS_PER_ALERT:
            continue
        seen.add(key)
        untracked = item.get("judge_says_untracked")
        out.append({
            "name": name or key,
            "canonical_key": key,
            "evidence": evidence,
            "judge_says_untracked": bool(untracked) if isinstance(untracked, bool) else None,
            "flag_unusable": answer not in RELATIONS,
        })
    return out, rejected


async def extract_named_themes(ticker: str, alert_date: Any, rationale: "str | None") -> "dict | None":
    """ONE model call over one stored rationale. Returns
    {"groups": [...], "rejected": [...], "input_tokens", "output_tokens", "model"} (`rejected` =
    groups named only to be rejected, never recorded as the stock's) — an EMPTY groups list is the
    common, valid answer (nothing named) and costs nothing when the rationale is blank.
    Returns None on ANY failure (client error, truncation, no tool block): fail-open, never
    raises, and the caller leaves the alert pending so the next night retries it."""
    text = (rationale or "").strip()
    if not text:
        return {"groups": [], "rejected": [], "input_tokens": 0, "output_tokens": 0, "model": None}
    prompt = build_prompt(ticker, alert_date, text)
    try:
        import anthropic
        async with _SEM:
            resp = None
            for attempt in range(2):
                try:
                    resp = await _get_client().messages.create(
                        model=JUDGE_NAMED_THEMES_MODEL,
                        max_tokens=max_tokens_for("judge_named_themes"),
                        system=_SYSTEM,
                        tools=[EXTRACT_TOOL],
                        tool_choice={"type": "tool", "name": EXTRACT_TOOL["name"]},
                        messages=[{"role": "user", "content": prompt}],
                    )
                    break
                except anthropic.RateLimitError:
                    if attempt == 1:
                        raise
                    await asyncio.sleep(2 + attempt)
        from agents.market_intelligence.spend_tracker import log_anthropic_call_safe
        await log_anthropic_call_safe(model=JUDGE_NAMED_THEMES_MODEL, caller="judge_named_themes",
                                      response=resp)
        if is_truncated(resp):
            logger.warning(f"judge_named_themes: {ticker} {alert_date} response TRUNCATED at "
                           f"max_tokens={max_tokens_for('judge_named_themes')} — discarded")
            return None
        block = next((b for b in resp.content if getattr(b, "type", None) == "tool_use"), None)
        if block is None:
            logger.warning(f"judge_named_themes: {ticker} {alert_date} no tool_use block")
            return None
        usage = usage_tokens(resp) or {}
        groups, rejected = _coerce_groups((block.input or {}).get("groups"))
        return {
            "groups": groups,
            "rejected": rejected,
            "input_tokens": int(usage.get("input_tokens") or 0),
            "output_tokens": int(usage.get("output_tokens") or 0),
            "model": JUDGE_NAMED_THEMES_MODEL,
        }
    except Exception as e:
        from agents.market_intelligence.llm_health import maybe_alert_credit_exhausted
        await maybe_alert_credit_exhausted("judge named-theme extractor", e)
        logger.warning(f"judge_named_themes: extraction failed for {ticker} {alert_date}: "
                       f"{type(e).__name__}: {e}")
        return None


# ═══════════════════════════════════════════════════════════════════════════════════
# The nightly sweep / historical pass — capture first, then record

def _cost_usd(model: "str | None", input_tokens: int, output_tokens: int) -> float:
    price = pricing_for(model) if model else pricing_for(JUDGE_NAMED_THEMES_MODEL)
    return input_tokens * price["input"] / 1e6 + output_tokens * price["output"] / 1e6


def _append_capture(path: "Path | str | None", record: dict) -> None:
    if not path:
        return
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, default=str) + "\n")


async def extract_pending(
    *, limit: int = 40, since: date = DEFAULT_SINCE, capture_path: "Path | str | None" = None,
    commit: bool = True,
) -> dict:
    """Extract every alert still owed a row (bounded by `limit`), oldest first.

    Per alert: call -> append the raw result to `capture_path` (JSONL, BEFORE any DB write —
    the paid output is durable even if the insert dies) -> write one row per group, or the
    NONE_KEY sentinel when nothing was named. A None result (failure) writes NOTHING, so the
    alert stays pending for the next run. `commit=False` = dry run: counts the pending
    population and spends nothing. Never raises past its own per-alert handling."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        pending = await get_judge_named_themes_pending(conn, since, limit)
    out = {"n_pending": len(pending), "n_alerts": 0, "n_rows_written": 0, "n_failed": 0,
           "n_named": 0, "n_rejected": 0, "n_flag_unusable": 0, "input_tokens": 0, "output_tokens": 0, "est_cost_usd": 0.0,
           "commit": commit}
    if not commit or not pending:
        out["n_alerts"] = len(pending) if not commit else 0
        return out

    # The Haiku calls run CONCURRENTLY, bounded by `_SEM` (4), which `extract_named_themes`
    # already acquires. It was declared and then never achieved: this loop used to await one
    # call at a time, so at most ONE was ever in flight and the budget was decoration — a
    # stated capacity nothing held. The WRITE loop below is unchanged and still strictly
    # ordered, so capture order, per-row failure handling and the pending-on-failure retry
    # are identical; only the network wait is shared. `return_exceptions=True` keeps one bad
    # call from cancelling its siblings — it lands as None, which the loop already means
    # "leave this alert pending".
    _results = await asyncio.gather(
        *(extract_named_themes(r["ticker"], r["alert_date"], r.get("judge_rationale"))
          for r in pending),
        return_exceptions=True,
    )

    dropped: list[str] = []
    for row, res in zip(pending, _results):
        ticker, alert_date = row["ticker"], row["alert_date"]
        out["n_alerts"] += 1
        if isinstance(res, BaseException):
            logger.warning("judge_named_themes: %s %s raised: %s", ticker, alert_date, res)
            res = None
        if res is None:
            out["n_failed"] += 1
            continue
        out["input_tokens"] += res["input_tokens"]
        out["output_tokens"] += res["output_tokens"]
        rejected = res.get("rejected") or []
        out["n_rejected"] += len(rejected)
        # The full stored sentence: this row is the only record of a drop in prod (no capture there).
        dropped += [f"{ticker} {alert_date}: {g['name']} — {g.get('evidence') or ''}" for g in rejected]
        out["n_flag_unusable"] += sum(bool(g.get("flag_unusable")) for g in res["groups"])
        _append_capture(capture_path, {
            "ticker": ticker, "alert_date": alert_date, "alert_id": row.get("id"),
            "model": res["model"], "input_tokens": res["input_tokens"],
            "output_tokens": res["output_tokens"], "groups": res["groups"], "rejected": rejected,
        })
        try:
            async with pool.acquire() as conn:
                rows = res["groups"] or [{"name": NONE_KEY, "canonical_key": NONE_KEY,
                                          "evidence": None, "judge_says_untracked": None}]
                for g in rows:
                    await insert_judge_named_theme_row(
                        conn, ticker, alert_date, row.get("id"), g["name"], g["canonical_key"],
                        g.get("evidence"), g.get("judge_says_untracked"), res["model"],
                    )
                    out["n_rows_written"] += 1
                if res["groups"]:
                    out["n_named"] += 1
        except Exception as e:
            out["n_failed"] += 1
            logger.warning(f"judge_named_themes: write failed for {ticker} {alert_date}: {e}")
    out["est_cost_usd"] = _cost_usd(JUDGE_NAMED_THEMES_MODEL, out["input_tokens"], out["output_tokens"])
    if out["n_alerts"]:
        await log_audit_event(
            "judge_named_themes_extracted",
            f"{out['n_alerts']} alert(s): {out['n_named']} named a group, "
            f"{out['n_rows_written']} row(s) written, {out['n_failed']} failed "
            f"(retry next run), {out['n_rejected']} group(s) dropped as rejected by the judge, "
            f"{out['n_flag_unusable']} kept with no usable answer, "
            f"~${out['est_cost_usd']:.4f}",
            "\n".join(dropped),
        )
    return out


# ═══════════════════════════════════════════════════════════════════════════════════
# The READ that answers the goal — pure functions over recorded rows + the engine's timeline

_STOP = frozenset({
    "the", "a", "an", "of", "and", "in", "on", "for", "to", "with", "via", "vs",
    "theme", "themes", "cohort", "cohorts", "stock", "stocks", "name", "names", "play",
    "plays", "trade", "trades", "group", "groups", "story", "narrative", "narratives",
    "live", "active", "hot", "basket", "baskets", "tracked", "current",
})


def _singular(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def normalize_key(text: "str | None") -> str:
    """Lowercase, punctuation -> spaces, filler words dropped, crude singular, hyphen-joined.
    'the live AI infrastructure theme' == 'AI-Infrastructure' == 'ai-infrastructure'.
    Deterministic and untuned: it collapses PHRASINGS of one label, it does not judge
    whether two different labels mean the same group — that is what the model's
    canonical_key is for, and what the operator's eye is for after that."""
    if not text:
        return ""
    toks = [_singular(t) for t in re.sub(r"[^a-z0-9]+", " ", str(text).lower()).split()
            if t not in _STOP]
    return "-".join(t for t in toks if t)


def _tokens(key: str) -> frozenset[str]:
    return frozenset(t for t in key.split("-") if t)


def recurring_groups(rows: list[dict], min_tickers: int = 2) -> list[dict]:
    """Group recorded rows by normalised canonical_key; keep those seen on >= 2 DISTINCT
    tickers. Recurrence is the filter (see the module docstring) — no score, no threshold.
    Sentinel rows never count. Sorted by first mention, oldest first.
    `min_tickers=1` (the scenario pages only) also returns one-name keys, so a key the judge
    named on one stock can page when the day's news gives it 3+ names; the report and every
    count in it keep the default 2."""
    by_key: dict[str, dict] = {}
    for r in rows:
        raw = r.get("canonical_key") or ""
        if raw == NONE_KEY:
            continue
        key = normalize_key(raw)
        if not key:
            continue
        g = by_key.setdefault(key, {"key": key, "variants": {}, "mentions": [], "evidence": []})
        variant = str(r.get("group_name") or raw)
        g["variants"][variant] = g["variants"].get(variant, 0) + 1
        g["mentions"].append((r["alert_date"], str(r["ticker"]).upper()))
        if r.get("evidence"):
            g["evidence"].append((r["alert_date"], str(r["ticker"]).upper(), r["evidence"]))
        if r.get("judge_says_untracked") is not None:
            g.setdefault("untracked_votes", []).append(bool(r["judge_says_untracked"]))
    out = []
    for g in by_key.values():
        tickers = sorted({t for _, t in g["mentions"]})
        if len(tickers) < min_tickers:
            continue
        mentions = sorted(g["mentions"])
        out.append({
            "key": g["key"],
            "variants": sorted(g["variants"]),
            "variant_counts": dict(g["variants"]),   # phrasing -> mentions; the seed name picks the modal one
            "tickers": tickers,
            "n_tickers": len(tickers),
            "n_alerts": len(mentions),
            "first_named_date": mentions[0][0],
            "last_named_date": mentions[-1][0],
            "mentions": mentions,
            "evidence": sorted(g["evidence"])[:6],
            "judge_untracked_share": (
                sum(g["untracked_votes"]) / len(g["untracked_votes"])
                if g.get("untracked_votes") else None),
        })
    out.sort(key=lambda g: (g["first_named_date"], g["key"]))
    return out


def theme_first_seen(theme_history: list[dict], rename_edges=()) -> dict[str, date]:
    """name -> the EARLIEST theme_date across the name's whole rename lineage."""
    first: dict[str, date] = {}
    for r in theme_history:
        n, d = r.get("name"), r.get("theme_date")
        if not n or d is None:
            continue
        if n not in first or d < first[n]:
            first[n] = d
    aliases = resolve_theme_aliases(list(rename_edges)) if rename_edges else {}
    out: dict[str, date] = {}
    for n, d in first.items():
        fam = aliases.get(n, frozenset({n}))
        out[n] = min(first[m] for m in fam if m in first)
    return out


MEMBER_WINDOW_LEAD_DAYS = 7


def _member_index(theme_history: list[dict]) -> dict[str, list[tuple[date, frozenset]]]:
    """name -> [(theme_date, upper-cased member set)] for rows that carry a member list."""
    idx: dict[str, list[tuple[date, frozenset]]] = {}
    for r in theme_history:
        n, d, tk = r.get("name"), r.get("theme_date"), r.get("tickers")
        if not n or d is None or not tk:
            continue
        idx.setdefault(n, []).append((d, frozenset(str(t).upper() for t in tk)))
    return idx


def match_theme_by_members(group: dict, first_seen: dict[str, date],
                           members: dict[str, list[tuple[date, frozenset]]]):
    """MEMBERSHIP rule (see the module docstring): on some date in
    [first_named - 7d, last_named], one theme holds >= 2 of the group's tickers and >= half of
    them. Returns (best entry or None, up to 5 near-misses sharing >= 1 ticker in that window).
    Best = most shared tickers, then earliest first-ever date, then name (deterministic)."""
    gt = {str(t).upper() for t in group.get("tickers", [])}
    lo = group["first_named_date"] - timedelta(days=MEMBER_WINDOW_LEAD_DAYS)
    hi = group["last_named_date"]
    best, near = None, []
    for name, days in members.items():
        top: "tuple[int, date, frozenset] | None" = None
        for d, mem in days:
            if not (lo <= d <= hi):
                continue
            shared = gt & mem
            if shared and (top is None or len(shared) > top[0]):
                top = (len(shared), d, frozenset(shared))
        if top is None:
            continue
        n_shared, d_on, shared = top
        entry = {"theme_name": name, "theme_first_date": first_seen.get(name, d_on),
                 "jaccard": 0.0, "contained": False, "rule": "members",
                 "shared_tickers": sorted(shared), "matched_on": d_on}
        if n_shared >= 2 and n_shared * 2 >= len(gt):
            key = lambda e: (-len(e["shared_tickers"]), e["theme_first_date"], e["theme_name"])
            if best is None or key(entry) < key(best):
                best = entry
        else:
            near.append(entry)
    near.sort(key=lambda e: (-len(e["shared_tickers"]), e["theme_name"]))
    return best, near[:5]


def match_theme(group: dict, first_seen: dict[str, date],
                members: "dict | None" = None) -> tuple["dict | None", list[dict]]:
    """Two deterministic rules, MEMBERS preferred (module docstring). With `members` given,
    `match_theme_by_members` runs first; a hit is returned as-is (rule="members").
    Otherwise (or on no member hit) the NAME rule: tokens of the judge's key (or any recorded
    variant) vs tokens of the theme name; a MATCH is Jaccard >= 0.5 OR full containment of a
    >=2-token side (rule="name"). A single shared token ('ai') is never a match. Returns
    (best match or None, up to 5 near-misses) — near-misses prefer themes sharing >= 1 ticker
    (shared tickers shown), falling back to name-token overlap — printed beside every verdict
    so a wrong 'never matched' is visible to the eye rather than buried."""
    mem_best, mem_near = (None, [])
    if members:
        mem_best, mem_near = match_theme_by_members(group, first_seen, members)
        if mem_best is not None:
            return mem_best, mem_near
    cands = {group["key"]} | {normalize_key(v) for v in group.get("variants", [])}
    cand_toks = [_tokens(c) for c in cands if c]
    best, near = None, []
    for name, d in first_seen.items():
        tt = _tokens(normalize_key(name))
        if not tt:
            continue
        score, contained = 0.0, False
        for ct in cand_toks:
            inter = len(ct & tt)
            if not inter:
                continue
            score = max(score, inter / len(ct | tt))
            small, big = (ct, tt) if len(ct) <= len(tt) else (tt, ct)
            if len(small) >= 2 and small <= big:
                contained = True
        if score == 0.0:
            continue
        entry = {"theme_name": name, "theme_first_date": d, "jaccard": round(score, 3),
                 "contained": contained, "rule": "name"}
        if score >= 0.5 or contained:
            if best is None or (score, contained) > (best["jaccard"], best["contained"]):
                best = entry
        else:
            near.append(entry)
    near.sort(key=lambda m: (-m["jaccard"], m["theme_name"]))
    # Ticker-sharing themes are the honest near-misses; name overlap only fills the rest.
    return best, (mem_near + near)[:5]


def lead_time_report(rows: list[dict], theme_history: list[dict], rename_edges=()) -> dict:
    """THE measurement. For every recurring judge-named group: did mi_themes ever hold a
    matching name, and when? lead_days = theme_first_date - first_named_date (POSITIVE =
    the judge named it that many days before the engine had it). Verdicts:
    judge_earlier / already_existed / never_matched. Every count carries its n."""
    alerts = {(str(r["ticker"]).upper(), r["alert_date"]) for r in rows}
    real = [r for r in rows if r.get("canonical_key") != NONE_KEY and normalize_key(r.get("canonical_key"))]
    naming = {(str(r["ticker"]).upper(), r["alert_date"]) for r in real}
    keys = {normalize_key(r["canonical_key"]) for r in real}
    groups = recurring_groups(rows)
    first_seen = theme_first_seen(theme_history, rename_edges)
    members = _member_index(theme_history)
    for g in groups:
        best, near = match_theme(g, first_seen, members)
        g["match"], g["near_misses"] = best, near
        if best is None:
            g["lead_days"], g["verdict"] = None, "never_matched"
        else:
            g["lead_days"] = (best["theme_first_date"] - g["first_named_date"]).days
            g["verdict"] = "judge_earlier" if g["lead_days"] > 0 else "already_existed"
    return {
        "n_alerts_extracted": len(alerts),
        "n_alerts_naming_a_group": len(naming),
        "n_distinct_keys": len(keys),
        "n_recurring": len(groups),
        "n_singletons": len(keys) - len(groups),
        "n_judge_earlier": sum(g["verdict"] == "judge_earlier" for g in groups),
        "n_already_existed": sum(g["verdict"] == "already_existed" for g in groups),
        "n_never_matched": sum(g["verdict"] == "never_matched" for g in groups),
        "n_theme_names_in_history": len(first_seen),
        "theme_history_span": (
            f"{min(first_seen.values())} -> "
            f"{max(r['theme_date'] for r in theme_history if r.get('theme_date'))}"
            if first_seen else None),
        "groups": groups,
    }


def format_report(rep: dict) -> str:
    """Plain text; FIRST LINE = THE ANSWER."""
    groups = rep["groups"]
    earlier = [g for g in groups if g["verdict"] == "judge_earlier"]
    never = [g for g in groups if g["verdict"] == "never_matched"]
    if earlier:
        leads = ", ".join(f"{g['lead_days']}d ({g['key']} -> '{g['match']['theme_name']}', "
                          f"n={g['n_tickers']} tickers)" for g in earlier)
        head = (f"MEASURED — {len(earlier)} group{'s' if len(earlier) != 1 else ''} named by the "
                f"judge BEFORE the engine had a matching theme (of {rep['n_recurring']} recurring); "
                f"lead: {leads}")
    elif never:
        head = (f"CANDIDATES, NO LEAD TIME YET — {len(never)} recurring group"
                f"{'s' if len(never) != 1 else ''} the engine has never had "
                f"({', '.join(g['key'] for g in never)}); lead time is undefined until the engine "
                f"creates one, and {rep['n_already_existed']} recurring group(s) already existed")
    else:
        head = (f"NULL — no judge-named group recurs across two or more tickers ahead of the engine "
                f"({rep['n_recurring']} recurring, all already existed; {rep['n_singletons']} "
                f"single-ticker names; {rep['n_alerts_naming_a_group']} of {rep['n_alerts_extracted']} "
                f"alerts named a group)")
    lines = [head, ""]
    lines.append(f"alerts extracted: {rep['n_alerts_extracted']} · naming >=1 group: "
                 f"{rep['n_alerts_naming_a_group']} · distinct keys: {rep['n_distinct_keys']} · "
                 f"recurring (>=2 tickers): {rep['n_recurring']} · single-ticker: {rep['n_singletons']}")
    lines.append(f"recurring verdicts — judge earlier: {rep['n_judge_earlier']} · already existed: "
                 f"{rep['n_already_existed']} · never matched: {rep['n_never_matched']} "
                 f"(theme history: {rep['n_theme_names_in_history']} names, span {rep['theme_history_span']})")
    for g in groups:
        lines.append("")
        lines.append(f"[{g['verdict']}] {g['key']}  first named {g['first_named_date']}  "
                     f"n={g['n_tickers']} tickers / {g['n_alerts']} alerts: {', '.join(g['tickers'])}")
        lines.append(f"   variants: {' | '.join(g['variants'])}")
        if g["match"]:
            m = g["match"]
            how = (f"members {','.join(m['shared_tickers'])} on {m['matched_on']}"
                   if m.get("rule") == "members"
                   else f"name: jaccard {m['jaccard']}, contained={m['contained']}")
            lines.append(f"   matched theme [{m.get('rule', 'name')}]: '{m['theme_name']}' first seen "
                         f"{m['theme_first_date']} ({how}) -> lead {g['lead_days']} days")
        if g["near_misses"]:
            lines.append("   near-misses (for the eye): " + "; ".join(
                f"'{m['theme_name']}' {m['theme_first_date']} "
                + (f"shares {','.join(m['shared_tickers'])}" if m.get("shared_tickers")
                   else f"j={m['jaccard']}") for m in g["near_misses"]))
        for d, t, ev in g["evidence"][:3]:
            lines.append(f"   {d} {t}: \"{ev}\"")
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════════════════════
# SCENARIO PAGES (2026-12-03) — pure functions: widen the stock list, measure the theme's day,
# pick the page. Every number below was stated BEFORE any data was read (module docstring).

# "Same move" vs "narrow driver": a member counts as moving when it closed up this much on D
# (close-to-close) or is one of the day's event names; the theme is "the same move" when at
# least this share of its priced members moved. "Most" is his wording; 50% is the literal read.
MOVE_BAR_PCT = 3.0
SAME_MOVE_SHARE = 0.50
# A new page kind only fires for a naming this many calendar days old or newer (inclusive: a
# Friday naming deferred for prices still lands on Monday). Also the flood guard on deploy.
PAGE_WINDOW_DAYS = 3
# Theme-sized: the promote bar (`theme_engine._PROMOTE_MIN_MEMBERS`), borrowed, pinned by test.
THEME_SIZED_MIN = 3
# Under this share of the theme with a close for D the day is not judged yet (deferred a night).
MIN_PRICED_SHARE = 0.70
# One "same_move" page per theme inside this many days, unless it offers a never-offered name.
ROW2_REPAGE_DAYS = 7
# Same-event matcher (scored once, as written, on 12 labelled multi-name events + 26 singles:
# 82% pair recall, 4 false names from event seeds, 2 on the singles).
SAME_EVENT_LOOKBACK_DAYS = 90
SAME_EVENT_MIN_SHARED = 3
SAME_EVENT_CAP = 12
RARE_MIN_ROWS = 2
RARE_SHARE = 0.015
# What the engine can see (`rs_engine.MIN_PRICE` 5; `db.get_rs_leaders` min_price 10 / $10M).
LEADERS_MIN_PRICE = 10.0
LEADERS_MIN_ADV_DOLLAR = 10_000_000.0
# The fat-theme split fires past this (`theme_engine.MAX_THEME_STOCKS`), pinned by test.
MAX_THEME_MEMBERS = 20

# ── The four calls that are HIS (each one constant; the handback lists what flipping does) ──
# RULED 2026-12-03 ("go with rec", R3): the rename shows on every rally AND new-driver page;
# True = still hidden for event labels ("... rally", "... selloff", a sector's day) and
# one-word leftovers. False = offered there too, hidden only where it cannot work (same name /
# too long / already live).
RENAME_HIDE_EVENT_LABELS = True
# RULED 2026-12-03 ("go with rec", R2): kept True = a key the judge named on ONE stock pages
# when the day's news gives 3+ names. False = one-name keys stay silent, as before 2026-12-03.
PAGE_ONE_NAME_KEYS = True
# True = his sub-theme promote writes the parent link, so the overlap merge does not fold the
# new theme back into its parent. False = a plain promote; the page warns it may be folded.
SUBTHEME_PARENT_LINK = True
# (The fourth — a name he chose is never auto-renamed — is theme_engine.OPERATOR_NAME_PROTECT_DAYS.)

BUCKET_SAME_MOVE = "same_move"     # rally inside one theme of ours
BUCKET_SUB_DRIVER = "sub_driver"   # narrow driver inside a broad theme
BUCKET_RETIRED = "retired"         # the matching theme is retired / dormant
BUCKET_SPANS = "spans"             # no match; two or more live themes each hold 2+ names
BUCKET_NONE = "none"               # no theme of ours matches (the original page)
BUCKET_SILENT = "silent"
BUCKET_DEFERRED = "deferred"
PROMOTE_BUCKETS = frozenset({BUCKET_SUB_DRIVER, BUCKET_RETIRED, BUCKET_SPANS, BUCKET_NONE})

# The prototype's stop list, verbatim (function words, weekdays/months, market boilerplate).
_EVENT_STOP = frozenset("""the a an of and in on for to with via vs is was are were be been its it this that these those as at by from or not
but has have had will would could may might after before than then also more most about into over under up down new
latest gap gapped gapup stock stocks share shares company companies investor investors market markets trading traded
premarket session report reported reports news appears appear driven mainly rather specific announcement catalyst
fresh move moved today monday tuesday wednesday thursday friday january february march april may june july august
september october november december dec nov oct sep aug nyse nasdaq assuming mean you price prior close open higher
lower rose fell rise jumped gain gains percent sec filed items which while their they there what when where who
alongside including include said says per one two three four five due amid against between both each other""".split())


def event_tokens(text: "str | None") -> list[str]:
    """Lowercase, possessives dropped, tokens `[a-z][a-z0-9]+` of length >= 3, minus the stop
    list, crude singular. Deterministic; the same function builds the background counts."""
    t = re.sub(r"[’']s\b", "", str(text or "").lower())
    return [_singular(w) for w in re.findall(r"[a-z][a-z0-9]+", t)
            if len(w) >= 3 and w not in _EVENT_STOP]


def _news_tokens(row: dict) -> frozenset[str]:
    return frozenset(event_tokens(f"{row.get('news_summary') or ''} {row.get('claude_analysis') or ''}"))


def background_doc_freq(rows: list[dict]) -> tuple[dict[str, int], int]:
    """(token -> number of background rows containing it, number of background rows)."""
    df: dict[str, int] = {}
    for r in rows:
        for tok in _news_tokens(r):
            df[tok] = df.get(tok, 0) + 1
    return df, len(rows)


def same_event_names(seed_tickers, day_rows: list[dict], bg_df: dict[str, int], n_bg: int) -> list[dict]:
    """Other gappers on the SAME day whose grader news names the same event as a seed's.
    A token is RARE when it sits in at most max(RARE_MIN_ROWS, RARE_SHARE of) the prior-90-day
    rows; a seed's signature = the rare tokens of its own row that day; another row is a
    same-event name when it shares >= SAME_EVENT_MIN_SHARED signature tokens with ONE seed.
    Ranked by shared count (then ticker), capped at SAME_EVENT_CAP. No model call.
    Known limit, by design: an event built from common words (bitcoin, nvidia, AI) is missed."""
    seeds = {str(t).upper() for t in seed_tickers}
    limit = max(RARE_MIN_ROWS, int(RARE_SHARE * n_bg))
    toks = {str(r["ticker"]).upper(): _news_tokens(r) for r in day_rows}
    best: dict[str, dict] = {}
    for seed in sorted(seeds):
        sig = {x for x in toks.get(seed, ()) if bg_df.get(x, 0) <= limit}
        if not sig:
            continue
        for tk, ts in toks.items():
            if tk in seeds:
                continue
            shared = sig & ts
            if len(shared) >= SAME_EVENT_MIN_SHARED and (
                    tk not in best or len(shared) > len(best[tk]["shared"])):
                best[tk] = {"ticker": tk, "seed": seed, "shared": sorted(shared)}
    ranked = sorted(best.values(), key=lambda e: (-len(e["shared"]), e["ticker"]))
    return ranked[:SAME_EVENT_CAP]


def theme_participation(members, event_names, pct: dict[str, float]) -> dict:
    """P(theme) on the day: of the members with both closes, the share that is one of the
    day's event names or closed up >= MOVE_BAR_PCT. Members with no close are counted in
    `n_members` only — `priced_share` says whether the day can be judged at all."""
    mem = sorted({str(m).upper() for m in members})
    ev = {str(e).upper() for e in event_names}
    priced = [m for m in mem if m in pct]
    moved = [m for m in priced if m in ev or pct[m] >= MOVE_BAR_PCT]
    return {
        "n_members": len(mem), "n_priced": len(priced), "n_moved": len(moved), "moved": moved,
        "share": (len(moved) / len(priced)) if priced else 0.0,
        "priced_share": (len(priced) / len(mem)) if mem else 0.0,
    }


# An event word names a day's move, not a group of companies. "recovery" is NOT here on
# purpose: durable names of ours use it ("Korean Financial Sector Recovery").
EVENT_WORDS = frozenset({
    "rally", "selloff", "sell-off", "rebound", "bounce", "move", "surge", "spike", "squeeze",
    "rotation", "sympathy", "relief", "strength", "weakness", "pullback", "breakout",
    "earnings", "beat", "upgrade", "read-through",
})
_RENAME_FILLER = frozenset({"sector", "industry", "stock", "stocks", "name", "names"})
MAX_RENAME_LEN = 80


def _name_words(name: "str | None") -> list[str]:
    return re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", str(name or "").lower())


def _is_event_word(word: str) -> bool:
    return word in EVENT_WORDS or _singular(word) in EVENT_WORDS


def is_event_label(name: "str | None") -> bool:
    """True when the name carries an event word ("cybersecurity sector rally", "chip stocks
    sell off"). Such a name labels one day's move; a theme name is permanent and is the test
    every member is checked against on Mon/Wed/Fri — "does CHKP fit 'rally'?" has no answer."""
    words = _name_words(name)
    if any(_is_event_word(w) for w in words):
        return True
    return any(f"{a}-{b}" in EVENT_WORDS for a, b in zip(words, words[1:]))


def durable_words(name: "str | None") -> list[str]:
    """What is left of a name after dropping event words and sector / industry / stocks / names."""
    return [w for w in _name_words(name) if not _is_event_word(w) and w not in _RENAME_FILLER]


def is_sector_day_label(name: "str | None") -> bool:
    """An event label whose durable core is ONE word — a sector's (or one company's) day:
    "cybersecurity sector rally", "chip stocks selloff", "Nvidia earnings". The engine's own
    naming rule refuses both halves as a theme ("relief rally" is a catalyst type; a one-word
    catchall is too generic), so such a group is never offered as a new sub-theme: it is our
    theme's day (`classify_group`). Narrower on purpose than `is_event_label`: "AI server
    upgrades" keeps two durable words and stays a possible narrow driver."""
    return is_event_label(name) and len(durable_words(name)) < 2


def rename_offer(group_name: "str | None", theme_name: str, bucket: str, live_names) -> tuple[bool, str]:
    """Should the page carry "Rename our theme to <group name>"? -> (offer, why not).
    Never offered where it cannot work: the name normalises to the theme's own, is over
    MAX_RENAME_LEN chars, or is already a live theme. With RENAME_HIDE_EVENT_LABELS (on) also
    hidden for an event label and for fewer than 2 durable words (one word is a sector label,
    which the engine's own naming prompt forbids). Offered on narrow-driver pages too —
    operator ruling 2026-12-03 R3 (it was hidden there as "narrower than the theme")."""
    name = str(group_name or "").strip()
    if not name:
        return False, "no name"
    if normalize_key(name) == normalize_key(theme_name):
        return False, "same as our name"
    if len(name) > MAX_RENAME_LEN:
        return False, f"over {MAX_RENAME_LEN} chars"
    if name.lower() in {str(n).strip().lower() for n in live_names}:
        return False, "already a live theme"
    if RENAME_HIDE_EVENT_LABELS:
        if is_event_label(name):
            return False, "event-style name"
        if len(durable_words(name)) < 2:
            return False, "one-word name"
    return True, ""


def visibility_tag(ticker: str, visibility: dict[str, dict]) -> str:
    """'' when the engine sees the name; else why it does not (the post-quantum miss: SEALSQ
    at $1-3 never reaches a theme because the RS engine does not score it)."""
    v = visibility.get(str(ticker).upper())
    if v is None:
        return "not scored"
    close, adv = v.get("close"), v.get("adv_dollar")
    if (close is not None and close < LEADERS_MIN_PRICE) or (
            adv is not None and adv < LEADERS_MIN_ADV_DOLLAR):
        return "below the leaders floor"
    return ""


def group_day_sets(group: dict, same_news: "list[str] | None" = None,
                   same_news_other: "list[str] | None" = None,
                   same_news_off: "list[str] | None" = None) -> dict:
    """N / D / S / W / E / G for one key (module docstring). `same_news` = the matcher's
    tickers for D THAT BELONG TO THIS GROUP (`assign_same_news`); a name the judge itself named
    on D is S, never W. `X` = names this key's OWN matcher found that no group paging the same
    day owns: still evidence the event was theme-sized (in E, exactly as before the split) but
    never in G, so never in a promote seed; a rally page offers them as Add (ruling 12-03 R1,
    `surface_new_candidates`). `off` = names removed because another group paging the same day
    owns them (audit only)."""
    n = {str(t).upper() for t in group.get("tickers", [])}
    day = group["last_named_date"]
    s = {t for d, t in group.get("mentions", []) if d == day}
    before = {t for d, t in group.get("mentions", []) if d < day}
    w = [t for t in dict.fromkeys(str(x).upper() for x in (same_news or [])) if t not in s]
    x = [t for t in dict.fromkeys(str(y).upper() for y in (same_news_other or []))
         if t not in s and t not in n and t not in w]
    return {"N": n, "D": day, "S": s, "before": before, "W": w, "X": x,
            "off": list(same_news_off or []),
            "E": s | set(w) | set(x), "G": n | set(w)}


def assign_same_news(entries: list[dict]) -> dict[str, dict]:
    """Two or more keys that page on the SAME day D share one event, so each gets the same
    same-event list W — and a quantum page would list cyber stocks (2026-12-03 dry run).
    Pure. `entries` = [{key, N, S, T, W}] for the keys sharing ONE D (N/S/T sets of upper-case
    tickers; T = members of the matched theme, live or retired, empty when unmatched; W = that
    key's own matcher list). Callers pass only keys that PAGE that night. Each pooled name goes
    to (1) the keys whose N include it; else (2) the keys whose T holds it; else (3) nobody ->
    X, only for the keys whose OWN W held it (it stays where it was found; it is never pushed
    onto another key's page or into its gate; never in a seed; Add only on a rally page). A
    name owned by another key is dropped from this key's W ("off"); an owner gets it in W even
    when its own matcher missed it. One entry: W returned unchanged.
    -> {key: {"W": [...], "X": [...], "off": [...]}}"""
    if len(entries) < 2:
        return {e["key"]: {"W": list(e.get("W") or []), "X": [], "off": []} for e in entries}
    pool = list(dict.fromkeys(str(t).upper() for e in entries for t in (e.get("W") or [])))
    out = {e["key"]: {"W": [], "X": [], "off": []} for e in entries}
    for tk in pool:
        owners = [e["key"] for e in entries if tk in e["N"]] or [
            e["key"] for e in entries if tk in e["T"]]
        for e in entries:
            res = out[e["key"]]
            own_w = tk in {str(t).upper() for t in (e.get("W") or [])}
            if tk in e["S"]:
                continue
            if not owners:
                if own_w:
                    res["X"].append(tk)
            elif e["key"] in owners:
                res["W"].append(tk)
            elif own_w:
                res["off"].append(tk)
    return out


def is_theme_sized(sets: dict) -> bool:
    """|E| >= THEME_SIZED_MIN, or |N| reaches it for the first time on D."""
    return len(sets["E"]) >= THEME_SIZED_MIN or (
        len(sets["N"]) >= THEME_SIZED_MIN and len(sets["before"]) < THEME_SIZED_MIN)


def live_holder(sets: dict, live_sets: dict[str, set]) -> "tuple[str, list[str]] | None":
    """The ONE live theme that holds the group's names: >= 2 and >= half of the day's event
    names E, or the same of G, or of N (the judge's own names — the membership rule run against
    today's live themes; without it a group alone on its day, whose E carries another event's
    names, missed its live theme). None when no theme clears the bar or two tie (row 4)."""
    def _holds(m: set, names: set) -> bool:
        k = len(m & names)
        return k >= 2 and 2 * k >= len(names)
    held = sorted(((n, m & (sets["E"] | sets["G"])) for n, m in live_sets.items()
                   if any(_holds(m, sets[k]) for k in ("E", "G", "N"))), key=lambda kv: -len(kv[1]))
    if not held or (len(held) > 1 and len(held[1][1]) == len(held[0][1])):
        return None
    return held[0][0], sorted(held[0][1])


def classify_group(
    group: dict, *, today: date, same_news: "list[str] | None", match_name: "str | None",
    match_live_name: "str | None", echo: bool, live_themes: dict[str, list[str]],
    pct: dict[str, float], same_news_other: "list[str] | None" = None,
    same_news_off: "list[str] | None" = None,
) -> dict:
    """Pick the page (module docstring, "SCENARIO PAGES"). Pure. `match_name` = the theme the
    match rule returned on N (None = unmatched); `match_live_name` = that theme's CURRENT live
    name (itself, or its rename successor), None when it is retired/dormant; `live_themes` =
    name -> current members; `pct` = ticker -> % move on D (absent = no close yet).
    Returns {bucket, theme, participation, reason, gated, sets, held, also_in}."""
    sets = group_day_sets(group, same_news, same_news_other, same_news_off)
    age = (today - sets["D"]).days
    in_window = 0 <= age <= PAGE_WINDOW_DAYS
    sized = is_theme_sized(sets)
    gate = in_window and sized
    live_sets = {n: {str(t).upper() for t in (m or [])} for n, m in live_themes.items()}
    # `held` reads G plus the unowned same-news names (X): a name nobody owns stays evidence
    # for "theme in motion" / "spans" exactly as before the split; seeds read G only.
    cls = sets["G"] | set(sets["X"])
    held = sorted(((n, sorted(cls & m)) for n, m in live_sets.items() if cls & m),
                  key=lambda kv: (-len(kv[1]), kv[0]))
    out = {"bucket": BUCKET_SILENT, "theme": None, "participation": None, "reason": "",
           "gated": gate, "sets": sets, "held": held, "also_in": []}
    why_not = ("named more than " f"{PAGE_WINDOW_DAYS} days ago" if not in_window
               else f"nothing theme-sized on {sets['D']} ({len(sets['E'])} event name(s), "
                    f"{len(sets['N'])} named in all)")

    # A live theme holding the day's names beats a retired or missing match (2026-12-03: the
    # quantum key matched the retired 'Quantum Computing Pure-Plays' while the live Fading
    # 'Quantum Computing Hardware Pure-Plays' held IONQ/QNT/RGTI — a duplicate Promote).
    note = ""
    holder = live_holder(sets, live_sets) if match_live_name is None else None
    if holder is not None:
        name, shared = holder
        note = (f" (live theme holds {', '.join(shared)}"
                + (f"; historical match '{match_name}' is retired)" if match_name else ")"))
        match_name = match_live_name = name
        echo = match_theme(group, {name: sets["D"]})[0] is not None

    if match_name is not None:
        if not gate:
            out["theme"] = match_live_name or match_name
            out["reason"] = f"matched '{out['theme']}'; {why_not}"
        elif match_live_name is None:
            out.update(bucket=BUCKET_RETIRED, theme=match_name,
                       reason=f"matched '{match_name}', which is no longer live")
        else:
            part = theme_participation(live_sets[match_live_name], sets["E"], pct)
            out.update(theme=match_live_name, participation=part)
            # A judge name that is ONE SECTOR'S DAY ("cybersecurity sector rally") claims the
            # theme moved — it is never a narrower driver with its own reason, and a sub-theme
            # promote would create a theme named after one day (review 2026-12-03: the triggering
            # NET/NTSK case paged a sub-theme promote whenever under half the theme closed up 3%+).
            day_label = is_sector_day_label(seed_name_for(group, prefer_durable=True))
            low = part["share"] < SAME_MOVE_SHARE
            if part["priced_share"] < MIN_PRICED_SHARE:
                out.update(bucket=BUCKET_DEFERRED,
                           reason=f"deferred: prices — {part['n_priced']} of {part['n_members']} "
                                  f"members of '{match_live_name}' have a close for {sets['D']}")
            elif not low or echo or day_label:
                out.update(bucket=BUCKET_SAME_MOVE,
                           reason=f"{part['n_moved']} of {part['n_priced']} members moved"
                                  + (" (the judge used our theme's own name)" if echo and low else
                                     " (the judge's name is a day's move, not a narrower group)"
                                     if day_label and low else ""))
            else:
                out.update(bucket=BUCKET_SUB_DRIVER,
                           reason=f"only {part['n_moved']} of {part['n_priced']} members moved")
        out["reason"] += note
        return out

    # Unmatched. Theme in motion first: a live theme holding >= 2 of G that moved as a whole.
    cands = [(n, tk) for n, tk in held if len(tk) >= 2]
    if gate and cands:
        parts = {n: theme_participation(live_sets[n], sets["E"], pct) for n, _ in cands}
        thin = [n for n, p in parts.items() if p["priced_share"] < MIN_PRICED_SHARE]
        if thin:
            p = parts[thin[0]]
            out.update(bucket=BUCKET_DEFERRED, theme=thin[0], participation=p,
                       reason=f"deferred: prices — {p['n_priced']} of {p['n_members']} members "
                              f"of '{thin[0]}' have a close for {sets['D']}")
            return out
        movers = sorted(((n, tk) for n, tk in cands if parts[n]["share"] >= SAME_MOVE_SHARE),
                        key=lambda kv: (-len(kv[1]), -parts[kv[0]]["n_moved"], kv[0]))
        if movers:
            name = movers[0][0]
            out.update(bucket=BUCKET_SAME_MOVE, theme=name, participation=parts[name],
                       also_in=[n for n, _ in movers[1:]],
                       reason=f"theme in motion: holds {len(movers[0][1])} of the event names and "
                              f"{parts[name]['n_moved']} of {parts[name]['n_priced']} members moved")
            return out
    if gate:
        if len(cands) >= 2:
            out.update(bucket=BUCKET_SPANS, reason="spans " + " + ".join(f"'{n}'" for n, _ in cands[:3]))
        elif len(sets["N"]) >= 2 or PAGE_ONE_NAME_KEYS:
            out.update(bucket=BUCKET_NONE, reason="no theme of ours matches")
        else:
            out["reason"] = "one name from the judge; one-name keys are not paged"
        return out
    if len(sets["N"]) >= 2:
        # The original trigger, unchanged: recurring on 2+ tickers, never matched.
        out.update(bucket=BUCKET_NONE, reason="no theme of ours matches")
    else:
        out["reason"] = f"one name from the judge; {why_not}"
    return out


def addable_names(
    theme_name: str, members, candidates: list[str], *, live_themes: dict[str, list[str]],
    exclusions: dict[str, set], cooldowns: set, visibility: dict[str, dict],
) -> tuple[list[str], dict[str, str]]:
    """Which same-news names get an "Add" button on a same_move page, and why each other one
    does not -> (addable in the given order, ticker -> where it sits / why not).
    Addable = in no live theme, not excluded from this theme (his ruling), no active
    validation cooldown for (ticker, theme), scored and above the leaders floor; capped so
    the theme stays <= MAX_THEME_MEMBERS (past that the fat-theme split fires)."""
    mem = {str(m).upper() for m in members}
    room = max(0, MAX_THEME_MEMBERS - len(mem))
    excluded = {str(t).upper() for t in (exclusions.get(theme_name) or ())}
    add: list[str] = []
    where: dict[str, str] = {}
    for tk in dict.fromkeys(str(c).upper() for c in candidates):
        if tk in mem:
            continue
        homes = sorted(n for n, m in live_themes.items()
                       if n != theme_name and tk in {str(x).upper() for x in (m or [])})
        tag = visibility_tag(tk, visibility)
        if homes:
            where[tk] = "in " + homes[0]
        elif tk in excluded:
            where[tk] = "excluded from this theme (your ruling)"
        elif (tk, theme_name) in cooldowns:
            where[tk] = "on validation cooldown here"
        elif tag:
            where[tk] = tag
        elif len(add) >= room:
            where[tk] = f"no theme (theme is at {MAX_THEME_MEMBERS} members)"
        else:
            where[tk] = "no theme"
            add.append(tk)
    return add, where


# ═══════════════════════════════════════════════════════════════════════════════════
# The SURFACE — seed a shadow candidate, page ONCE with the existing one-tap promote button

# The candidate name is what the operator sees in /themes for the life of the theme — capped
# to the synthesis lane's own name limit (theme_synthesis._MAX_NAME_LEN), no prefix.
MAX_SEED_NAME_LEN = 80
# Re-seed a surfaced-but-unpromoted group while its LAST naming is within this many days —
# the shadow window promote_candidate_by_name / the button read (get_shadow_theme_candidates
# days=7), so the button keeps resolving to a row carrying the current ticker set.
SEED_REFRESH_DAYS = 7


def seed_name_for(group: dict, prefer_durable: bool = False) -> str:
    """The judge's MOST FREQUENT phrasing of the group; ties -> shortest, then alphabetical
    (deterministic). Falls back to the slug only if no phrasing was recorded.
    `prefer_durable` (the scenario pages): the most frequent phrasing that is NOT an event
    label ("... rally") when one exists — a seed name becomes a theme name on his tap."""
    counts = group.get("variant_counts") or {}
    if not counts:
        return (group.get("key") or "")[:MAX_SEED_NAME_LEN]
    if prefer_durable:
        durable = {k: v for k, v in counts.items() if not is_event_label(k)}
        counts = durable or counts
    best = sorted(counts.items(), key=lambda kv: (-kv[1], len(kv[0]), kv[0]))[0][0]
    best = best.strip()
    if len(best) > MAX_SEED_NAME_LEN:
        best = best[:MAX_SEED_NAME_LEN - 1].rstrip() + "…"
    return best


def find_new_candidates(report: dict, surfaced: set[str]) -> list[dict]:
    """Recurring (>= 2 distinct tickers, the definition of a theme) AND matched no theme the
    engine EVER held (`lead_time_report`'s `never_matched`, the same deterministic rule the
    operator's report prints) AND never paged before. Oldest first, like the report.
    This is the "no theme of ours matches" trigger only; a MATCHED group is routed by
    `classify_group` (scenario pages, module docstring), no longer dropped here."""
    return [g for g in report["groups"]
            if g["verdict"] == "never_matched" and g["key"] not in surfaced]


def _thesis_for(group: dict, relation: str = "no theme of ours matched") -> str:
    """The candidate's thesis = the judge's own sentences, one per ticker, dated — what
    /themes shows beside the cohort and what a promoted theme's description starts from.
    `relation` says how the group stands to our themes (a sub-driver / a retired match)."""
    parts = [f"Judge-named on {group['n_tickers']} EP alerts "
             f"({group['first_named_date']} -> {group['last_named_date']}); "
             f"{relation} (#651)."]
    for d, t, ev in group.get("evidence", [])[:3]:
        parts.append(f"{d} {t}: {ev}")
    return " ".join(parts)[:400]


def _pct_cell(pct: dict[str, float], ticker: str) -> str:
    v = pct.get(ticker)
    return f"{v:+.1f}%" if v is not None else "n/a"


def _stock_table(rows: list[tuple[str, str, str]]) -> str:
    """Monospace block (never a pipe table): ticker, the day's % move, a short note."""
    from shared.telegram_format import pre
    if not rows:
        return ""
    w = max(len(r[0]) for r in rows)
    return pre("\n".join(f"{t:<{w}} {p:>7}  {note}".rstrip() for t, p, note in rows))


def _by_move(tickers, pct: dict[str, float]) -> list[str]:
    return sorted(tickers, key=lambda t: (-(pct[t]) if t in pct else float("inf"), t))


def _named_when(group: dict, ticker: str) -> str:
    days = sorted({d for d, t in group.get("mentions", []) if t == ticker})
    return "named " + days[-1].strftime("%m-%d") if days else "named"


def _event_note(group: dict, sets: dict, ticker: str) -> str:
    if ticker in sets["S"]:
        return "named by the judge"
    if ticker in sets["W"]:
        return "same news"
    if ticker in sets.get("X", ()):
        return "same news, not in this group's theme"
    if ticker in sets["N"]:
        return _named_when(group, ticker)
    return ""


def _judge_words(group: dict, day: "date | None" = None) -> list[str]:
    from shared.telegram_format import esc, i
    ev = [e for e in group.get("evidence", []) if day is None or e[0] == day] or group.get("evidence", [])
    if not ev:
        return []
    return ["", i("The judge's words:")] + [f"• {esc(str(d))} {esc(t)}: “{esc(x)}”" for d, t, x in ev[:3]]


def format_theme_rally_alert(group: dict, decision: dict, *, group_name: str, pct: dict[str, float],
                             members: list[str], where: dict[str, str], add: list[str],
                             rename_to: "str | None", rename_why: str = "") -> str:
    """The "same_move" page: this is OUR theme moving — every member with the day's %, then
    the same-news names that are not in it and where each sits. No promote button."""
    from shared.telegram_format import b, esc
    sets, part, theme = decision["sets"], decision["participation"], decision["theme"]
    day = sets["D"]
    lines = [
        f"🧭 {b('Rally inside our theme: ' + theme)}",
        f"Judge-named group: {b(group_name)} — {esc(', '.join(sorted(sets['S'])))} on {esc(str(day))}",
        f"{part['n_moved']} of {part['n_priced']} members moved on {esc(day.strftime('%m-%d'))} "
        f"(up {MOVE_BAR_PCT:.0f}%+, or in the same news)"
        + (f"; {part['n_members'] - part['n_priced']} have no close yet"
           if part["n_priced"] < part["n_members"] else ""),
        "",
        _stock_table([(t, _pct_cell(pct, t), _event_note(group, sets, t))
                      for t in _by_move({str(m).upper() for m in members}, pct)]),
    ]
    outside = [t for t in _by_move((sets["G"] | set(sets.get("X", ()))) - {str(m).upper() for m in members}, pct)]
    if outside:
        lines += ["Same news, not in this theme:",
                  _stock_table([(t, _pct_cell(pct, t), where.get(t, "")) for t in outside])]
    if decision.get("also_in"):
        lines.append("Also moving: " + esc(", ".join(decision["also_in"])))
    lines += _judge_words(group, day)
    lines.append("")
    tail = "No promote button: this group is a theme we already hold."
    if add and rename_to:
        tail += (f" Tap to add {esc(', '.join(add))} to it, or tap Rename to rename it to "
                 f"{esc(rename_to)} (applied at the next theme run). Nothing changes until you tap.")
    else:
        if add:
            tail += f" Tap to add {esc(', '.join(add))} to it — nothing is added until you tap."
        if rename_to:
            tail += (f" Tap Rename to rename it to {esc(rename_to)}; it is applied at the next "
                     "theme run. Nothing changes until you tap.")
        elif rename_why:
            tail += f" No rename offered ({esc(rename_why)})."
    lines.append(tail)
    return "\n".join(x for x in lines if x is not None)


def format_sub_driver_alert(group: dict, decision: dict, *, name: str, pct: dict[str, float],
                            members: list[str], n_seed: int, promote_min: int,
                            event_style: bool = False, rename_to: "str | None" = None,
                            rename_why: str = "") -> str:
    """The "sub_driver" page: a narrower story inside a broad theme of ours (post-quantum
    inside cybersecurity). Event names only — no dump of the whole theme."""
    from shared.telegram_format import b, esc
    sets, part, theme = decision["sets"], decision["participation"], decision["theme"]
    mem = {str(m).upper() for m in members}
    rows = [(t, _pct_cell(pct, t),
             ("in the theme" if t in mem else "not in the theme")
             + (", " + note if (note := _event_note(group, sets, t)) else ""))
            for t in _by_move(sets["G"] | set(sets.get("X", ())), pct)]
    lines = [
        f"🧭 {b('New driver inside ' + theme + ': ' + name)}",
        f"{part['n_moved']} of {part['n_priced']} members of the theme moved on "
        f"{esc(sets['D'].strftime('%m-%d'))} — the rest did not, so this reads as its own story.",
        "",
        _stock_table(rows),
    ]
    lines += _judge_words(group, sets["D"])
    lines.append("")
    if event_style:
        lines.append("Event-style name: the judge's wording names a day's move, not a group — "
                     "it becomes the theme's name if you tap.")
    if n_seed < promote_min:
        lines.append(f"{n_seed} names so far — the promote bar is {promote_min}.")
    lines.append(
        f"Tap below to create it as a sub-theme of {esc(theme)} ({n_seed} members"
        + ("" if SUBTHEME_PARENT_LINK else "; it may be folded back into the parent after 3 nights")
        + (")." if rename_to else "). Nothing is created until you tap."))
    if rename_to:
        lines.append(f"Or tap Rename to rename {esc(theme)} to {esc(rename_to)}; it is applied at "
                     "the next theme run. Nothing changes until you tap.")
    elif rename_why:
        lines.append(f"No rename offered ({esc(rename_why)}).")
    return "\n".join(lines)


def format_candidate_alert(group: dict, name: str, promote_min: int, ctx: "dict | None" = None) -> str:
    """The page. HTML (#121 layer) — the judge's prose carries '&' and '<', esc() is total.
    Carries: the group name, the tickers it was named on, the judge's own words, that we have
    no theme for it (plus the closest names we ever had, for the eye), and — plainly — how
    many names it has against the promote bar, so a tap that must fail is never offered as
    if it would succeed.

    `ctx` (scenario pages, 2026-12-03; None = the page exactly as before): `headline`
    replaces the first line ("Move across our themes: A + B" / "New move in a group we
    retired: T"); `table` = [(ticker, % move, note)] the widened list; `seed_tickers` = the
    names the button would promote (judge-named + same news); `sits_in` = [(theme, k)] where
    the names sit today; `one_day` / `event_style` add one plain line each."""
    from shared.telegram_format import b, code, esc, i

    ctx = ctx or {}
    n = group["n_tickers"]
    seed_tickers = list(ctx.get("seed_tickers") or group["tickers"])
    n_seed = len(seed_tickers)
    lines = [
        f"🧭 {b(ctx.get('headline') or 'Judge-named group — no theme of ours matches')}",
        b(name),   # b() escapes internally — never esc() twice (a '&' would render '&amp;amp;')
        f"Named on {n} ticker{'s' if n != 1 else ''}: {code(' '.join(group['tickers']))}  "
        f"({esc(str(group['first_named_date']))} → {esc(str(group['last_named_date']))})",
    ]
    if ctx.get("table"):
        lines += ["", _stock_table(ctx["table"])]
    lines += ["", i("The judge's words:")]
    for d, t, ev in group.get("evidence", [])[:3]:
        lines.append(f"• {esc(str(d))} {esc(t)}: “{esc(ev)}”")
    near = group.get("near_misses") or []
    if near:
        closest = ", ".join(
            f"{esc(m['theme_name'])} ({esc(str(m['theme_first_date']))})"
            + (f" shares {esc(' '.join(m['shared_tickers']))}" if m.get("shared_tickers") else "")
            for m in near[:3])
        lines.append("")
        lines.append(f"Closest names we ever had (none matched): {closest}")
    for theme, k in (ctx.get("sits_in") or [])[:3]:
        lines.append(f"{k} of its {n_seed} names sit{'s' if k == 1 else ''} in {esc(theme)}")
    lines.append("")
    if ctx.get("one_day"):
        lines.append("One day so far.")
    if ctx.get("event_style"):
        lines.append("Event-style name: the judge's wording names a day's move, not a group — "
                     "it becomes the theme's name if you tap.")
    if n_seed < promote_min:
        lines.append(
            f"{n_seed} names so far — the promote bar is {promote_min}. The button below goes live "
            f"when the judge names a third; the candidate refreshes on each new naming. "
            f"Nothing is created until you tap.")
    else:
        lines.append(
            f"Tap below to create it as a live theme ({n_seed} members). "
            f"Nothing is created until you tap.")
    return "\n".join(lines)


def build_page_keyboard(bucket: str, *, page_id: "int | None", token: "str | None", seed_name: "str | None",
                        theme_name: "str | None" = None, add: "list[str] | None" = None,
                        rename_to: "str | None" = None) -> "dict | None":
    """The page's buttons. Every one rides the EXISTING `tpromo:` callback (the orchestrator
    forwards everything after the first colon verbatim as `/promotetheme_id <payload>`), so no
    channel code changes: a bare 12-hex payload is the unchanged promote; a dotted payload
    (`add.` / `ren.` / `sub.` + page id + the page's token) goes to `judge_named_press`. The
    token is why add / rename / sub-theme are his tap only — the chat assistant can reach
    `/promotetheme_id` but cannot know a token. All under Telegram's 64-byte limit."""
    from agents.market_intelligence.theme_synthesis import (
        PROMOTE_CALLBACK_PREFIX, _button_label, build_synthesis_keyboard,
    )
    if bucket == BUCKET_SAME_MOVE:
        rows: list[list[dict]] = []
        add = list(add or [])
        if page_id is not None and token:
            cells = [{"text": f"➕ Add {tk}",
                      "callback_data": f"{PROMOTE_CALLBACK_PREFIX}add.{page_id}.{token}.{idx}"}
                     for idx, tk in enumerate(add)]
            rows += [cells[k:k + 3] for k in range(0, len(cells), 3)]
            if len(add) > 1:
                rows.append([{"text": f"➕ Add all {len(add)} to {_button_label(theme_name or '', 28)}",
                              "callback_data": f"{PROMOTE_CALLBACK_PREFIX}add.{page_id}.{token}.a"}])
            if rename_to:
                rows.append([{"text": f"✏️ Rename our theme to {_button_label(rename_to, 36)}",
                              "callback_data": f"{PROMOTE_CALLBACK_PREFIX}ren.{page_id}.{token}"}])
        return {"inline_keyboard": rows} if rows else None
    if bucket == BUCKET_SUB_DRIVER:
        if page_id is None or not token:
            return None
        rows = [[{
            "text": f"✅ Promote as sub-theme of {_button_label(theme_name or '', 32)}",
            "callback_data": f"{PROMOTE_CALLBACK_PREFIX}sub.{page_id}.{token}"}]]
        if rename_to:   # a durable group name (ruling 12-03 R3); event labels never get here
            rows.append([{"text": f"✏️ Rename our theme to {_button_label(rename_to, 36)}",
                          "callback_data": f"{PROMOTE_CALLBACK_PREFIX}ren.{page_id}.{token}"}])
        return {"inline_keyboard": rows}
    return build_synthesis_keyboard([{"name": seed_name}]) if seed_name else None


def _live_name_for(name: str, live: dict, aliases: dict) -> "str | None":
    """The theme's CURRENT live name: itself, or a name in its rename lineage that is live."""
    if name in live:
        return name
    return next((n for n in sorted(aliases.get(name, ())) if n in live), None)


async def _load_page_context(pool, recent: list[dict]) -> dict:
    """Everything the scenario pages read, ONCE, and only when a key was named inside the
    window: the live themes, each naming day's news rows (and the 90 days before it, for
    rarity), the day's % moves, score visibility, exclusions and cooldowns."""
    live_rows = await get_active_themes()
    live = {t["name"]: [str(x).upper() for x in (t.get("tickers") or [])] for t in live_rows}
    days = sorted({g["last_named_date"] for g in recent})
    news: dict = {}
    async with pool.acquire() as conn:
        for d in days:
            rows = await get_catalyst_news_rows(conn, d, SAME_EVENT_LOOKBACK_DAYS)
            day_rows = [r for r in rows if r["scan_date"] == d]
            df, n_bg = background_doc_freq([r for r in rows if r["scan_date"] != d])
            news[d] = (day_rows, df, n_bg)
        same_news: dict[str, list[str]] = {}
        want: dict = {d: set() for d in days}
        for g in recent:
            d = g["last_named_date"]
            day_rows, df, n_bg = news[d]
            seeds = {t for dd, t in g["mentions"] if dd == d}
            w = [e["ticker"] for e in same_event_names(seeds, day_rows, df, n_bg)]
            same_news[g["key"]] = w
            names = {str(t).upper() for t in g["tickers"]} | set(w)
            want[d] |= names
            for members in live.values():
                if names & set(members):
                    want[d] |= set(members)
        pct = {d: await get_day_pct_moves(conn, sorted(want[d]), d) for d in days}
        visibility = await get_score_visibility(conn, sorted(set().union(*want.values()) if want else set()))
    exclusions = await get_all_theme_exclusions()
    cooldowns = await get_cooldown_set()
    return {"live": live, "same_news": same_news, "pct": pct, "visibility": visibility,
            "exclusions": exclusions, "cooldowns": cooldowns}


def _same_move_blocked(theme: str, day: date, add: list[str], pages: list[dict]) -> str:
    """'' when a same_move page for `theme` may go out; else why not (folded into the audit)."""
    mine = [p for p in pages if p["bucket"] == BUCKET_SAME_MOVE and p["theme_name"] == theme]
    if any(p["trigger_date"] == day for p in mine):
        return f"'{theme}' already paged for {day}"
    recent = [p for p in mine if 0 <= (day - p["trigger_date"]).days < ROW2_REPAGE_DAYS]
    if recent:
        offered = {str(t).upper() for p in mine for t in (p.get("add_tickers") or [])}
        if not (set(add) - offered):
            return (f"'{theme}' paged on {max(p['trigger_date'] for p in recent)} "
                    f"(inside {ROW2_REPAGE_DAYS} days) and no new name to add")
    return ""


async def _report_refused_renames(pool) -> int:
    """Tell him about rename requests the theme run could not apply (with the reason), once."""
    from agents.market_intelligence.briefing import send_telegram_message
    from shared.telegram_format import b, esc
    async with pool.acquire() as conn:
        refused = await get_unreported_theme_rename_refusals(conn)
    if not refused:
        return 0
    lines = [f"✏️ {b('Theme rename not applied')}"]
    for r in refused:
        lines.append(f"• {esc(r['theme_name'])} → {esc(r['new_name'])}: {esc(r.get('outcome') or 'refused')}")
    if not await send_telegram_message("\n".join(lines), parse_mode="HTML"):
        logger.warning("judge_named_themes: refused-rename report did not send — retries next night")
        return 0
    async with pool.acquire() as conn:
        await mark_theme_rename_refusals_reported(conn, [r["id"] for r in refused])
    return len(refused)


async def surface_new_candidates(*, today: "date | None" = None, dry_run: bool = False) -> dict:
    """The nightly trigger. Reads the recorded rows + the engine's full theme timeline, runs
    THE SAME `lead_time_report` the operator's report uses, and decides one PAGE per key
    (`classify_group`, module docstring "SCENARIO PAGES"):
      - promote-type pages (no theme matches / spans / retired / sub-driver): SEED (so the
        button has a target) -> PAGE ROW -> SEND -> DEDUPE ROW (only if the send landed);
        forever-by-key. Already-paged ones still being named are re-seeded silently
        (SEED_REFRESH_DAYS).
      - "same_move" (rally inside our theme): PAGE ROW -> SEND; no seed, no promote button.
      - silent / deferred: nothing sent; the reason goes in the audit row.
    ALWAYS ends with the liveness audit row — even on a quiet night. `dry_run` reads
    everything and writes/sends nothing (the $0 preview). Raises on a read failure on
    purpose: audit_wrap records the job failed and #501 pages — a trigger that dies quietly
    is the failure this surface exists to end."""
    if today is None:
        from agents.market_intelligence.collector import et_today
        today = et_today()
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await get_judge_named_theme_rows(conn)
        hist = await get_theme_name_history(conn)
        edges = await get_theme_rename_edges(conn)
        surfaced = await get_judge_named_surfaced_keys(conn)
        pages = await get_judge_named_pages(conn)
    rep = lead_time_report(rows, hist, rename_edges=edges)
    groups = rep["groups"]
    unmatched = [g for g in groups if g["verdict"] == "never_matched"]
    by_key = {g["key"]: g for g in groups}
    first_seen = theme_first_seen(hist, edges)
    member_idx = _member_index(hist)
    aliases = resolve_theme_aliases(list(edges)) if edges else {}
    # One-name keys (never in the report: recurrence needs 2) join only for the page decision.
    singles = []
    for g in (recurring_groups(rows, min_tickers=1) if PAGE_ONE_NAME_KEYS else []):
        if g["key"] not in by_key:
            g["match"], g["near_misses"] = match_theme(g, first_seen, member_idx)
            g["verdict"] = "never_matched" if g["match"] is None else "already_existed"
            singles.append(g)
    paged_pairs = {(p["group_key"], p["trigger_date"]) for p in pages}
    same_move_keys = {p["group_key"] for p in pages if p["bucket"] == BUCKET_SAME_MOVE}
    page_seed = {p["group_key"]: p for p in pages if p["bucket"] in PROMOTE_BUCKETS}

    def _in_window(g):
        return 0 <= (today - g["last_named_date"]).days <= PAGE_WINDOW_DAYS

    recent = [g for g in groups + singles
              if _in_window(g) and (g["key"], g["last_named_date"]) not in paged_pairs]
    ctx = await _load_page_context(pool, recent) if recent else {
        "live": {}, "same_news": {}, "pct": {}, "visibility": {}, "exclusions": {}, "cooldowns": set()}

    # Two or more keys that PAGE on the same D share one event: each widened name stays only on
    # the page of the group it belongs to (`assign_same_news`; a quantum page must not list
    # cyber). Who pages is first decided on every key's OWN list — exactly the single-group
    # run — and only those keys split; a key that is silent that night (a one-name key, an
    # already-surfaced one) never takes a name off a page or gains one. A key that goes
    # silent BECAUSE of the split stays silent (decided on the split it lost names under: it
    # paged only on the other event's names) and leaves the set; the rest re-split from the
    # ORIGINAL lists, so the names it held return to the pages still going out.
    orig_same_news = {k: list(v) for k, v in ctx["same_news"].items()}
    theme_members_of: dict[str, set] = {}
    # A key ALREADY paged for its D (a past night) still owns its names on D: a group that pages
    # that day later must not carry them (owners only — it is not re-decided, its own list is []).
    paged_on: dict = {}
    for g in groups + singles:
        if (g["key"], g["last_named_date"]) in paged_pairs:
            paged_on.setdefault(g["last_named_date"], []).append(g)
    for g in recent + [g for gs in paged_on.values() for g in gs]:
        m, tm = g.get("match"), set()
        if m:
            live_name = _live_name_for(m["theme_name"], ctx["live"], aliases)
            tm = ({str(t).upper() for t in ctx["live"].get(live_name, [])} if live_name
                  else {str(t).upper() for _, mem in member_idx.get(m["theme_name"], []) for t in mem})
        theme_members_of[g["key"]] = tm

    def _decide(split: dict) -> dict[str, dict]:
        decs: dict[str, dict] = {}
        for g in groups + singles:
            if (g["key"], g["last_named_date"]) in paged_pairs:
                decs[g["key"]] = {"bucket": BUCKET_SILENT, "theme": None, "participation": None,
                                  "reason": f"already paged for {g['last_named_date']}",
                                  "sets": group_day_sets(g), "held": [], "also_in": [], "gated": False}
                continue
            m = g.get("match")
            match_name = m["theme_name"] if m else None
            echo = False
            if m is not None:
                name_best, _ = match_theme(g, first_seen, None)
                echo = name_best is not None and (
                    name_best["theme_name"] == match_name
                    or name_best["theme_name"] in aliases.get(match_name, ()))
            res = split.get(g["key"])
            decs[g["key"]] = classify_group(
                g, today=today,
                same_news=res["W"] if res is not None else orig_same_news.get(g["key"]),
                match_name=match_name,
                match_live_name=_live_name_for(match_name, ctx["live"], aliases) if match_name else None,
                echo=echo, live_themes=ctx["live"], pct=ctx["pct"].get(g["last_named_date"], {}),
                same_news_other=res["X"] if res is not None else None,
                same_news_off=res["off"] if res is not None else None)
        return decs

    def _select(decs: dict[str, dict]) -> list[tuple[dict, dict]]:
        """Which decisions actually page, after the dedupe rules (mutates `decs`)."""
        chosen: list[tuple[dict, dict]] = []
        for g in groups + singles:
            dec = decs[g["key"]]
            if dec["bucket"] == BUCKET_SAME_MOVE:
                members = ctx["live"].get(dec["theme"], [])
                # Unowned same-news names (X) are Add candidates here, after the group's own
                # names (operator ruling 2026-12-03 R1: FFIV/FTNT on 12-03 were display-only).
                # They stay out of G, so out of every seed and every non-rally page's buttons.
                x_names = list(dec["sets"]["X"])
                dec["add"], dec["where"] = addable_names(
                    dec["theme"], members,
                    sorted(dec["sets"]["N"] - set(members)) + dec["sets"]["W"] + x_names,
                    live_themes=ctx["live"], exclusions=ctx["exclusions"], cooldowns=ctx["cooldowns"],
                    visibility=ctx["visibility"])
                for t in x_names:
                    if dec["where"].get(t) == "no theme":
                        dec["where"][t] = "same news, no theme of ours"
                blocked = _same_move_blocked(dec["theme"], dec["sets"]["D"], dec["add"], pages + [
                    {"bucket": BUCKET_SAME_MOVE, "theme_name": d["theme"], "trigger_date": d["sets"]["D"],
                     "add_tickers": d.get("add", [])} for _, d in chosen if d["bucket"] == BUCKET_SAME_MOVE])
                if blocked:
                    dec.update(bucket=BUCKET_SILENT, reason=f"{dec['reason']}; not paged — {blocked}")
                    continue
                chosen.append((g, dec))
            elif dec["bucket"] in PROMOTE_BUCKETS:
                if g["key"] in surfaced:
                    dec.update(bucket=BUCKET_SILENT, reason="already surfaced")
                elif dec["bucket"] in (BUCKET_NONE, BUCKET_SPANS) and g["key"] in same_move_keys:
                    dec.update(bucket=BUCKET_SILENT,
                               reason="already paged as a rally inside one of our themes")
                else:
                    chosen.append((g, dec))
        return chosen

    def _assign_day(gs: list[dict], day, extra: "list[dict]" = ()) -> dict[str, dict]:
        """`assign_same_news` for the keys `gs` on `day` plus `extra` and the keys already
        paged for it; returns only `gs`' results ({} when fewer than two groups share the day)."""
        others = [o for o in list(extra) + paged_on.get(day, []) if o not in gs]
        entries = [{"key": g["key"], "N": {str(t).upper() for t in g["tickers"]},
                    "S": {t for d, t in g["mentions"] if d == day}, "T": theme_members_of[g["key"]],
                    "W": orig_same_news.get(g["key"], [])}
                   for g in gs + others]
        if len(entries) < 2:
            return {}
        res = assign_same_news(entries)
        return {g["key"]: res[g["key"]] for g in gs}

    def _split(pager_keys: set) -> dict[str, dict]:
        by_day: dict = {}
        for g in recent:
            if g["key"] in pager_keys:
                by_day.setdefault(g["last_named_date"], []).append(g)
        split: dict[str, dict] = {}
        for day, gs in by_day.items():
            split.update(_assign_day(gs, day))
        return split

    decisions = _decide({})
    to_page = _select(decisions)
    pagers = {g["key"] for g, _ in to_page}
    pinned: dict[str, dict] = {}
    split = _split(pagers)
    eff: dict[str, dict] = {}
    while split or pinned:          # the set only shrinks, so this ends
        eff = {**split, **pinned}
        decisions = _decide(eff)
        to_page = _select(decisions)
        dropped = pagers - {g["key"] for g, _ in to_page}
        if not dropped:
            break
        pinned.update({k: eff[k] for k in dropped if k in eff})
        pagers -= dropped
        split = _split(pagers)

    refresh = [g for g in groups + singles
               if g["key"] in surfaced and (today - g["last_named_date"]).days <= SEED_REFRESH_DAYS
               and (g["verdict"] == "never_matched" or g["key"] in page_seed)
               and (g["n_tickers"] >= 2 or g["key"] in page_seed)]
    out = {
        "today": today.isoformat(), "dry_run": dry_run,
        "n_recurring": len(groups), "n_matched": len(groups) - len(unmatched),
        "n_unmatched": len(unmatched),
        "n_already_surfaced": sum(1 for g in unmatched if g["key"] in surfaced),
        "n_refreshed": 0, "n_fired": 0, "n_send_failed": 0, "n_seed_failed": 0,
        "n_deferred": sum(d["bucket"] == BUCKET_DEFERRED for d in decisions.values()),
        "n_renames_reported": 0,
        "would_fire": [{"key": g["key"], "bucket": d["bucket"], "theme": d["theme"],
                        "name": seed_name_for(g, prefer_durable=True),
                        "tickers": (sorted(d["sets"]["G"]) if d["sets"]["W"] else g["tickers"])}
                       for g, d in to_page],
        "fired": [],
    }
    if dry_run:
        return out

    import secrets

    from agents.market_intelligence.theme_engine import _PROMOTE_MIN_MEMBERS
    from agents.market_intelligence.briefing import send_telegram_message

    # Silent refresh: the seed is the button's target; keep it current while the judge keeps
    # naming the group (a third name is what makes the tap clear the promote bar). A key with
    # a page row keeps the NAME that page's button carries.
    for g in refresh:
        prior = page_seed.get(g["key"]) or {}
        # A refresh-only key (silent tonight) keeps the names it owns against the groups paging
        # (or paged) that day; it never takes a name off a page (`gs` = it alone).
        g_sets = decisions[g["key"]]["sets"]
        g_w = g_sets["W"]
        if g["key"] not in eff and g in recent:
            day_pagers = [p for p, _ in to_page
                          if p["last_named_date"] == g["last_named_date"] and p is not g]
            mine = _assign_day([g], g["last_named_date"], extra=day_pagers)
            if mine:
                g_w = mine[g["key"]]["W"]
        tickers = sorted(set(g["tickers"]) | g_sets["N"] | set(g_w)
                         | {str(t).upper() for t in (prior.get("event_tickers") or [])})
        try:
            async with pool.acquire() as conn:
                await persist_judge_named_seed(
                    conn, today, prior.get("seed_name") or seed_name_for(g), tickers, _thesis_for(g))
            out["n_refreshed"] += 1
        except Exception as e:
            out["n_seed_failed"] += 1
            logger.warning(f"judge_named_themes: seed refresh failed for {g['key']}: {e}")

    for g, dec in to_page:
        bucket, sets, theme = dec["bucket"], dec["sets"], dec["theme"]
        pct = ctx["pct"].get(sets["D"], {})
        promote_type = bucket in PROMOTE_BUCKETS
        widened = bool(sets["W"])
        seed_tickers = sorted(sets["G"]) if widened else list(g["tickers"])
        name = seed_name_for(g, prefer_durable=True)
        event_style = is_event_label(name)
        members = ctx["live"].get(theme, []) if theme else []
        rename_to, rename_why = None, ""
        if bucket in (BUCKET_SAME_MOVE, BUCKET_SUB_DRIVER):
            ok, rename_why = rename_offer(name, theme, bucket, ctx["live"].keys())
            rename_to = name if ok else None
        relation = {BUCKET_SUB_DRIVER: f"a narrower driver inside our theme '{theme}'",
                    BUCKET_RETIRED: f"matched our retired theme '{theme}'"}.get(
                        bucket, "no theme of ours matched")
        seeded = True
        if promote_type:
            try:
                async with pool.acquire() as conn:
                    await persist_judge_named_seed(conn, today, name, seed_tickers,
                                                   _thesis_for(g, relation))
            except Exception as e:
                # The finding still reaches him; only the button is lost (it would resolve nothing).
                seeded = False
                out["n_seed_failed"] += 1
                logger.warning(f"judge_named_themes: seed write failed for {g['key']}: {e}")
        # The page row BEFORE the send (sent_at NULL); a failed send retries on the same row.
        token = secrets.token_hex(8)
        page_id = None
        try:
            async with pool.acquire() as conn:
                page_id = await insert_judge_named_page(
                    conn, group_key=g["key"], trigger_date=sets["D"], bucket=bucket, theme_name=theme,
                    group_name=name, seed_name=name if promote_type else None,
                    event_tickers=seed_tickers, add_tickers=dec.get("add", []),
                    rename_to=rename_to, token=token)
        except Exception as e:
            logger.warning(f"judge_named_themes: page row write failed for {g['key']}: {e}")
        if page_id is None and bucket in (BUCKET_SAME_MOVE, BUCKET_SUB_DRIVER):
            # These pages' buttons need the row; without it nothing honest can be offered.
            out["n_send_failed"] += 1
            dec["reason"] += "; page row not written — retries next night"
            continue

        if bucket == BUCKET_SAME_MOVE:
            text = format_theme_rally_alert(
                g, dec, group_name=name, pct=pct, members=members, where=dec["where"],
                add=dec["add"], rename_to=rename_to, rename_why=rename_why)
        elif bucket == BUCKET_SUB_DRIVER:
            text = format_sub_driver_alert(
                g, dec, name=name, pct=pct, members=members, n_seed=len(seed_tickers),
                promote_min=_PROMOTE_MIN_MEMBERS, event_style=event_style,
                rename_to=rename_to, rename_why=rename_why)
        else:
            page_ctx = None
            if dec["gated"] or widened:
                headline = None
                if bucket == BUCKET_SPANS:
                    headline = "Move across our themes: " + " + ".join(
                        n for n, tk in dec["held"] if len(tk) >= 2)
                elif bucket == BUCKET_RETIRED:
                    last = max((d for d, _ in member_idx.get(theme, [])), default=None)
                    headline = (f"New move in a group we retired: {theme}"
                                + (f" (last live {last})" if last else ""))
                page_ctx = {
                    "headline": headline, "seed_tickers": seed_tickers,
                    "table": [(t, _pct_cell(pct, t),
                               ", ".join(x for x in (_event_note(g, sets, t),
                                                     visibility_tag(t, ctx["visibility"])) if x))
                              for t in _by_move(sets["G"] | set(sets.get("X", ())), pct)],
                    "sits_in": [(n, len(tk)) for n, tk in dec["held"]] if bucket != BUCKET_RETIRED else [],
                    "one_day": len({d for d, _ in g["mentions"]}) == 1,
                    "event_style": event_style,
                }
            text = format_candidate_alert(g, name, _PROMOTE_MIN_MEMBERS, page_ctx)
        if promote_type and not seeded:
            text += "\n\n⚠ The candidate could not be seeded tonight — the button will not resolve; /themes tomorrow."
        markup = build_page_keyboard(
            bucket, page_id=page_id, token=token, seed_name=name if seeded else None,
            theme_name=theme, add=dec.get("add"), rename_to=rename_to)
        ok = await send_telegram_message(text, parse_mode="HTML", reply_markup=markup)
        if not ok:
            out["n_send_failed"] += 1
            dec["reason"] += "; page did not send — retries next night"
            logger.warning(f"judge_named_themes: page for {g['key']} did not send — retries next night")
            continue
        if page_id is not None:
            try:
                async with pool.acquire() as conn:
                    await mark_judge_named_page_sent(conn, page_id)
            except Exception as e:
                logger.warning(f"judge_named_themes: page #{page_id} sent but not marked sent "
                               f"(it may repeat tomorrow): {e}")
        if promote_type:
            await log_audit_event(
                JUDGE_NAMED_CANDIDATE_EVENT,
                f"{g['key']}: '{name}' named on {g['n_tickers']} tickers "
                f"({', '.join(g['tickers'])}) {g['first_named_date']} -> {g['last_named_date']}; "
                + ("no theme ever matched" if bucket in (BUCKET_NONE, BUCKET_SPANS)
                   else f"{bucket} of '{theme}'")
                + f"; seeded source={JUDGE_NAMED_SEED_SOURCE}"
                + ("" if seeded else " (SEED FAILED)"),
                detail=str({k: v for k, v in g.items() if k != "mentions"}),
            )
        else:
            await log_audit_event(
                JUDGE_NAMED_PAGE_EVENT,
                f"{g['key']}: rally inside '{theme}' on {sets['D']} — {dec['reason']}; "
                f"add offered: {', '.join(dec['add']) or 'none'}; rename offered: {rename_to or 'no'}",
                detail=str({"page_id": page_id, "event": sorted(sets["E"]), "where": dec["where"],
                            "rename_why": rename_why}),
            )
        dec["paged"] = True
        out["n_fired"] += 1
        out["fired"].append({"key": g["key"], "name": name, "tickers": seed_tickers, "seeded": seeded,
                             "bucket": bucket, "theme": theme, "page_id": page_id})

    out["n_renames_reported"] = await _report_refused_renames(pool)

    # LIVENESS — the positive observable. Per group: which theme matched it and which page it
    # got (or why none), so a wrong match or a wrong bucket is visible in the audit log
    # rather than silently swallowing a real candidate.
    def _line(g: dict) -> str:
        dec = decisions[g["key"]]
        if g["match"]:
            head = (f"matched [{g['match'].get('rule', 'name')}] '{g['match']['theme_name']}' "
                    f"({g['match']['theme_first_date']}"
                    + (f", lead {g['lead_days']}d" if "lead_days" in g else "") + ")")
        else:
            head = ("paged tonight" if dec.get("paged")
                    else ("already surfaced" if g["key"] in surfaced
                          else ("unmatched" if dec["bucket"] == BUCKET_SILENT
                                else "unmatched, page did not send")))
        part = dec.get("participation")
        tail = (f" | {dec['bucket']}" + (" PAGED" if dec.get("paged") else "")
                + (f" P={part['n_moved']}/{part['n_priced']}" if part else "")
                + (f": {dec['reason']}" if dec["reason"] else "")
                + (f" [same-day split: off={','.join(dec['sets']['off'])}]" if dec["sets"].get("off") else "")
                + (f" [same news, unowned={','.join(dec['sets']['X'])}]" if dec["sets"].get("X") else ""))
        return f"{g['key']}[{g['n_tickers']}t] -> {head}{tail}"

    per_group = "; ".join(_line(g) for g in groups)
    one_name = "; ".join(_line(g) for g in singles if _in_window(g))
    await log_audit_event(
        JUDGE_NAMED_EVALUATED_EVENT,
        f"{out['n_recurring']} recurring group(s): {out['n_matched']} matched a theme, "
        f"{out['n_unmatched']} unmatched ({out['n_already_surfaced']} already surfaced, "
        f"{out['n_refreshed']} re-seeded), {out['n_fired']} fired"
        + (f", {out['n_deferred']} deferred for prices" if out["n_deferred"] else "")
        + (f", {out['n_send_failed']} send failed" if out["n_send_failed"] else "")
        + (f", {out['n_seed_failed']} seed failed" if out["n_seed_failed"] else ""),
        detail=(per_group or "no recurring groups yet")
        + (f" || one-name keys in the window: {one_name}" if one_name else ""),
    )
    return out
