"""Judge-named page press — HIS tap on a #651 scenario page: add a name to a theme, file a
rename, or promote a sub-theme (2026-12-03).

THE ONLY PLACE A JUDGE-NAMED PAGE CHANGES A THEME. The nightly surface
(`judge_named_themes.surface_new_candidates`) decides which page a judge-named group gets and
writes one `mi_judge_named_pages` row per page; it never touches `mi_themes`. The three actions
below happen only here, only on a press:

  tpromo:add.<page>.<token>.<i|a>   add offered name i (or all of them) to the page's theme
  tpromo:ren.<page>.<token>         file "rename our theme to <group name>" for the next theme run
  tpromo:sub.<page>.<token>         promote the group as a SUB-THEME of the page's theme

NO NEW CALLBACK, NO CHANNEL CHANGE. `channels/telegram.py::_handle_theme_promote_callback`
forwards everything after `tpromo:` verbatim as `/promotetheme_id <payload>` (behind the shared
authorization gate, carrying the pressing user's id). `agent._handle_promotetheme_id` sends a
payload containing a dot here; a bare 12-hex payload is the unchanged one-tap promote.

THE BUTTON IS THE ONLY SENDER — PROVEN BY A TOKEN (the `ladder_press` lesson, #312 review). The
chat assistant can reach `/promotetheme_id` with free text, so each page carries a random token
(`mi_judge_named_pages.token`, 16 hex chars) that only its own buttons hold; a press whose token
does not match in constant time is refused and audited, nothing changed. A second check of the
operator allowlist sits in front of everything.

ONE TRANSACTION, IDEMPOTENT. The page row is locked (`FOR UPDATE`), the token and the page's
state checked, the action applied and the page marked, all on one connection:
  - add: `db.assign_ticker_to_theme(..., conn=<this connection>)` on the theme's LATEST row (so a
    next-morning tap works — there is no row dated today until the evening run), which also lifts
    the pair's validation cooldown and writes `theme_manual_assignment`, exactly as `/theme assign`.
    The names a page may add are exactly its row's `add_tickers` (on a day two groups page, that
    includes the unowned same-news names its rally page offered — operator ruling 2026-12-03 R1).
    A second tap answers "already added". Refused while the nightly pull is running (the theme
    run would overwrite the add), when the theme is no longer live, or past the 20-member cap.
  - rename: files a row in `mi_theme_rename_requests`. Nothing is renamed at tap time on purpose:
    `_canonicalize_theme_names` would rename it straight back that night (same ticker set, earliest
    name wins). The next theme run applies it through the engine's rename lineage (day counters
    carried, old name tombstoned with a successor pointer) and the 18:20 job reports a refusal.
  - sub: `theme_engine.promote_candidate_by_name(seed, today, parent_theme=<the theme>)` — the
    same promotion `/promotetheme` runs, plus the parent link. It runs on its own connection (the
    promotion is idempotent); the page lock held here makes a double tap wait and then read
    "already promoted".
The answer is built AFTER the transaction from a re-read of the page row: an audit write that
failed inside the transaction leaves it aborted, and Postgres answers that COMMIT with a silent
ROLLBACK — the screen must not say "Added" then.

MONEY PATH: none. A name he adds gains the in-theme bonus on its EP score exactly as
`/theme assign` does today; nothing here grades, sizes, enters or exits.
"""
from __future__ import annotations

import hmac
import json
import logging
import re

from agents.market_intelligence.ladder_press import allowed_user_ids

logger = logging.getLogger(__name__)

ADD_EVENT = "judge_named_press_add"
RENAME_REQUESTED_EVENT = "judge_named_press_rename_requested"
SUB_PROMOTED_EVENT = "judge_named_press_sub_promoted"
REFUSED_EVENT = "judge_named_press_refused"
RENAME_REQUEST_SOURCE = "judge_named_page"
NIGHTLY_PULL_JOB_ID = "nightly_data_pull"   # scheduler.JOB_NIGHTLY_DATA_PULL (pinned by test)

_PAYLOAD_RE = re.compile(r"^(add|ren|sub)\.(\d{1,10})\.([0-9a-f]{8,32})(?:\.(a|\d{1,2}))?$")

PAGE_FOR_UPDATE_SQL = """
    SELECT id, group_key, trigger_date, bucket, theme_name, group_name, seed_name,
           event_tickers, add_tickers, rename_to, token, sent_at, added_tickers,
           add_done_at, rename_done_at, sub_done_at
    FROM mi_judge_named_pages WHERE id = $1 FOR UPDATE
"""
PAGE_ADD_DONE_SQL = """
    UPDATE mi_judge_named_pages
    SET added_tickers = $2::text[], add_done_at = NOW(), add_done_by = $3
    WHERE id = $1
"""
PAGE_RENAME_DONE_SQL = """
    UPDATE mi_judge_named_pages SET rename_done_at = NOW(), rename_done_by = $2
    WHERE id = $1 AND rename_done_at IS NULL
"""
PAGE_SUB_DONE_SQL = """
    UPDATE mi_judge_named_pages SET sub_done_at = NOW(), sub_done_by = $2
    WHERE id = $1 AND sub_done_at IS NULL
"""
# The post-commit re-read the answer is built from.
PAGE_STATE_SQL = """
    SELECT added_tickers, rename_done_at, sub_done_at FROM mi_judge_named_pages WHERE id = $1
"""
# A `running` row older than the nightly pull's own hard cap is an orphan (the boot reaper marks
# those), not a run in progress — bounded so a stuck row can never lock the buttons for good.
NIGHTLY_RUNNING_SQL = """
    SELECT 1 FROM mi_job_runs
    WHERE job_id = $1 AND status = 'running' AND started_at > NOW() - INTERVAL '90 minutes'
    LIMIT 1
"""
THEME_LATEST_ROW_SQL = """
    SELECT name, theme_date, stage, tickers, parent_theme FROM mi_themes
    WHERE name = $1 ORDER BY theme_date DESC LIMIT 1
"""
RENAME_EDGE_EXISTS_SQL = "SELECT 1 FROM mi_theme_renames WHERE old_name = $1 AND new_name = $2 LIMIT 1"
PAGE_LAST_REQUEST_STATUS_SQL = """
    SELECT status FROM mi_theme_rename_requests WHERE page_id = $1 ORDER BY id DESC LIMIT 1
"""


def parse_payload(payload: str) -> "tuple[str, int, str, str | None] | None":
    """`add.<page>.<token>.<i|a>` / `ren.<page>.<token>` / `sub.<page>.<token>` -> parts."""
    m = _PAYLOAD_RE.match((payload or "").strip())
    if not m:
        return None
    verb, page_id, token, arg = m.group(1), int(m.group(2)), m.group(3), m.group(4)
    if (verb == "add") != (arg is not None):
        return None
    return verb, page_id, token, arg


async def _refuse(conn, *, page_id, user_id, why: str, reason_code: str, strict: bool = True) -> str:
    """Record the refusal and answer it. `strict` raises on a failed audit write (inside the
    press transaction a swallowed failure would abort it silently)."""
    from agents.market_intelligence.db import log_audit_event
    await log_audit_event(
        REFUSED_EVENT, f"judge-named page #{page_id}: press refused — {why}",
        json.dumps({"page_id": page_id, "pressed_by": user_id, "reason": reason_code}, default=str),
        conn=conn, strict=strict)
    return f"Not done — {why}"


async def _live_theme_row(conn, theme_name: str) -> "dict | None":
    """The theme's latest row, following ONE recorded rename (the page may predate a rename he
    asked for on this very page). None when the theme is gone or retired."""
    row = await conn.fetchrow(THEME_LATEST_ROW_SQL, theme_name)
    if row is None:
        return None
    row = dict(row)
    if row["stage"] == "Retired":
        successor = row.get("parent_theme")
        if not successor or not await conn.fetchval(RENAME_EDGE_EXISTS_SQL, theme_name, successor):
            return None
        nxt = await conn.fetchrow(THEME_LATEST_ROW_SQL, successor)
        if nxt is None or nxt["stage"] == "Retired":
            return None
        row = dict(nxt)
    return row


async def _add(conn, page: dict, arg: str, *, user_id) -> "tuple[str, dict | None]":
    from agents.market_intelligence.db import assign_ticker_to_theme, log_audit_event
    from agents.market_intelligence.judge_named_themes import BUCKET_SAME_MOVE, MAX_THEME_MEMBERS

    offered = [str(t).upper() for t in (page["add_tickers"] or [])]
    done = [str(t).upper() for t in (page["added_tickers"] or [])]
    if page["bucket"] != BUCKET_SAME_MOVE or not offered:
        return await _refuse(conn, page_id=page["id"], user_id=user_id, reason_code="nothing_to_add",
                             why=f"page #{page['id']} offers no name to add"), None
    if arg == "a":
        targets = offered
    elif int(arg) < len(offered):
        targets = [offered[int(arg)]]
    else:
        return await _refuse(conn, page_id=page["id"], user_id=user_id, reason_code="no_such_name",
                             why=f"page #{page['id']} has no name #{arg}"), None
    todo = [t for t in targets if t not in done]
    if not todo:
        return f"Already added: {', '.join(targets)} (page #{page['id']}). Nothing was changed.", None
    if await conn.fetchval(NIGHTLY_RUNNING_SQL, NIGHTLY_PULL_JOB_ID):
        return await _refuse(
            conn, page_id=page["id"], user_id=user_id, reason_code="nightly_running",
            why=("the nightly theme run is in progress and would overwrite the add; tap again "
                 "once it has finished (usually by 5:45 PM ET). Nothing was changed.")), None
    row = await _live_theme_row(conn, page["theme_name"])
    if row is None:
        return await _refuse(
            conn, page_id=page["id"], user_id=user_id, reason_code="theme_not_live",
            why=f"'{page['theme_name']}' is no longer a live theme. Nothing was changed."), None
    members = [str(t).upper() for t in (row["tickers"] or [])]
    room = MAX_THEME_MEMBERS - len(set(members))
    new = [t for t in todo if t not in members]
    if len(new) > room:
        return await _refuse(
            conn, page_id=page["id"], user_id=user_id, reason_code="theme_full",
            why=(f"'{row['name']}' has {len(set(members))} members and the cap is "
                 f"{MAX_THEME_MEMBERS}; adding {', '.join(new)} would trip the fat-theme split. "
                 f"Add them one at a time, or use /theme assign. Nothing was changed.")), None
    lifted, after = [], members
    for tk in todo:
        res = await assign_ticker_to_theme(tk, row["name"], row["theme_date"], conn=conn)
        if not res["matched"]:
            raise RuntimeError(f"theme row for '{row['name']}' on {row['theme_date']} vanished mid-press")
        after = res["after"]
        if res.get("lifted_cooldown"):
            lifted.append(tk)
    now_done = sorted(set(done) | set(todo))
    await conn.execute(PAGE_ADD_DONE_SQL, page["id"], now_done, user_id)
    await log_audit_event(
        ADD_EVENT,
        f"{', '.join(todo)} added to '{row['name']}' (judge-named page #{page['id']}, pressed by {user_id})",
        json.dumps({"page_id": page["id"], "group_key": page["group_key"], "theme": row["name"],
                    "theme_row_date": row["theme_date"], "added": todo, "members_after": after,
                    "cooldown_lifted": lifted, "pressed_by": user_id}, default=str),
        conn=conn, strict=True)
    answer = (f"Added {', '.join(todo)} to {row['name']} ({len(after)} members). "
              f"They stay unless the theme run's own checks remove them"
              + (f"; validation cooldown lifted for {', '.join(lifted)}" if lifted else "") + ".")
    return answer, {"added": now_done}


async def _rename(conn, page: dict, *, user_id) -> "tuple[str, dict | None]":
    from agents.market_intelligence.db import THEME_RENAME_REQUEST_INSERT_SQL, log_audit_event

    new_name = (page["rename_to"] or "").strip()
    if not new_name or not page["theme_name"]:
        return await _refuse(conn, page_id=page["id"], user_id=user_id, reason_code="no_rename_offered",
                             why=f"page #{page['id']} offered no rename"), None
    if page["rename_done_at"] is not None:
        # A request the theme run REFUSED may be filed again from the same page (there is no
        # typed rename command); a pending or applied one is not filed twice.
        last = await conn.fetchval(PAGE_LAST_REQUEST_STATUS_SQL, page["id"])
        if last == "applied":
            return f"Already applied: the theme is now '{new_name}'. Nothing was changed.", None
        if last != "refused":
            return (f"Already queued: '{page['theme_name']}' becomes '{new_name}' at the next "
                    f"theme run. Nothing was changed."), None
    row = await _live_theme_row(conn, page["theme_name"])
    if row is None:
        return await _refuse(
            conn, page_id=page["id"], user_id=user_id, reason_code="theme_not_live",
            why=f"'{page['theme_name']}' is no longer a live theme. Nothing was changed."), None
    req_id = await conn.fetchval(THEME_RENAME_REQUEST_INSERT_SQL, row["name"], new_name,
                                 RENAME_REQUEST_SOURCE, page["id"], user_id)
    await conn.execute(PAGE_RENAME_DONE_SQL, page["id"], user_id)
    await log_audit_event(
        RENAME_REQUESTED_EVENT,
        f"rename requested: '{row['name']}' -> '{new_name}' (judge-named page #{page['id']}, "
        f"pressed by {user_id}); applied at the next theme run",
        json.dumps({"page_id": page["id"], "request_id": req_id, "theme": row["name"],
                    "new_name": new_name, "pressed_by": user_id}, default=str),
        conn=conn, strict=True)
    return (f"Queued — '{row['name']}' becomes '{new_name}' at the next theme run (weekdays about "
            f"5 PM ET). Its history and members carry over. If the run cannot apply it, the "
            f"6:20 PM report says why."), {"rename": True}


async def _sub(conn, page: dict, *, user_id, render_promote) -> "tuple[str, dict | None]":
    from agents.market_intelligence.collector import et_today
    from agents.market_intelligence.db import log_audit_event
    from agents.market_intelligence.judge_named_themes import BUCKET_SUB_DRIVER, SUBTHEME_PARENT_LINK
    from agents.market_intelligence.theme_engine import promote_candidate_by_name

    if page["bucket"] != BUCKET_SUB_DRIVER or not page["seed_name"]:
        return await _refuse(conn, page_id=page["id"], user_id=user_id, reason_code="not_a_sub_driver_page",
                             why=f"page #{page['id']} is not a sub-theme page"), None
    if page["sub_done_at"] is not None:
        return (f"Already promoted: '{page['seed_name']}' (page #{page['id']}). "
                f"Nothing was changed."), None
    if await conn.fetchval(NIGHTLY_RUNNING_SQL, NIGHTLY_PULL_JOB_ID):
        return await _refuse(
            conn, page_id=page["id"], user_id=user_id, reason_code="nightly_running",
            why=("the nightly theme run is in progress; tap again once it has finished "
                 "(usually by 5:45 PM ET). Nothing was changed.")), None
    parent = None
    if SUBTHEME_PARENT_LINK:
        row = await _live_theme_row(conn, page["theme_name"])
        parent = row["name"] if row else None
    res = await promote_candidate_by_name(page["seed_name"], et_today(), parent_theme=parent)
    text = render_promote(res, page["seed_name"]) if render_promote else str(res)
    if res.get("status") not in ("promoted", "noop"):
        return text, None          # too few / aged out — the page stays pressable
    await conn.execute(PAGE_SUB_DONE_SQL, page["id"], user_id)
    await log_audit_event(
        SUB_PROMOTED_EVENT,
        f"'{res.get('name')}' promoted as a sub-theme of '{parent or page['theme_name']}' "
        f"(judge-named page #{page['id']}, pressed by {user_id}): {res.get('status')}",
        json.dumps({"page_id": page["id"], "parent_theme": parent, "status": res.get("status"),
                    "name": res.get("name"), "tickers": res.get("tickers"),
                    "pressed_by": user_id}, default=str),
        conn=conn, strict=True)
    if res.get("status") == "promoted":
        text += (f"\n\nSub-theme of {parent}: the overlap merge will not fold it back into its parent."
                 if parent else
                 "\n\nNo parent link was written: it may be folded into the broad theme after 3 nights.")
    return text, {"sub": True}


async def _press_locked(conn, verb: str, page_id: int, token: str, arg: "str | None", *,
                        user_id, render_promote) -> "tuple[str, dict | None]":
    """The body of the ONE transaction. Returns (answer, what the committed page must show for
    a 'done' answer — None for a refusal or a no-op)."""
    page = await conn.fetchrow(PAGE_FOR_UPDATE_SQL, page_id)
    if page is None:
        return await _refuse(conn, page_id=page_id, user_id=user_id, reason_code="no_such_page",
                             why=f"no such page (#{page_id})"), None
    page = dict(page)
    if page["sent_at"] is None:
        return await _refuse(conn, page_id=page_id, user_id=user_id, reason_code="page_unsent",
                             why=f"page #{page_id} was never confirmed as sent. Nothing was changed."), None
    expected = page.get("token") or ""
    if not token or not expected or not hmac.compare_digest(expected, token):
        return await _refuse(
            conn, page_id=page_id, user_id=user_id, reason_code="bad_token",
            why=(f"this press did not come from page #{page_id}'s own buttons (its token did not "
                 f"match). Nothing was changed.")), None
    if verb == "add":
        return await _add(conn, page, arg or "a", user_id=user_id)
    if verb == "ren":
        return await _rename(conn, page, user_id=user_id)
    return await _sub(conn, page, user_id=user_id, render_promote=render_promote)


def _committed(expect: dict, state) -> bool:
    if state is None:
        return False
    if "added" in expect:
        return set(expect["added"]) <= {str(t).upper() for t in (state["added_tickers"] or [])}
    if "rename" in expect:
        return state["rename_done_at"] is not None
    return state["sub_done_at"] is not None


async def handle_press(payload: str, *, user_id: "int | None", render_promote=None) -> str:
    """Apply his press. `payload` = what followed `tpromo:` on the button. Returns the
    plain-words answer the button shows."""
    from agents.market_intelligence.db import get_pool

    parsed = parse_payload(payload)
    if parsed is None:
        return "Not done — this button's data is malformed. Nothing was changed."
    verb, page_id, token, arg = parsed
    pool = await get_pool()
    async with pool.acquire() as conn:
        if user_id not in allowed_user_ids():
            return await _refuse(conn, page_id=page_id, user_id=user_id, reason_code="unauthorized",
                                 why="this user is not authorized to act on a theme page", strict=False)
        answer, expect, error = "", None, None
        try:
            async with conn.transaction():
                answer, expect = await _press_locked(conn, verb, page_id, token, arg,
                                                     user_id=user_id, render_promote=render_promote)
        except Exception as e:  # loud-ok: the transaction rolled back; logged, and answered "Not done" below
            logger.exception(f"judge-named press on page #{page_id} did not commit: {e}")
            error = e
        if error is not None:
            return (f"Not done — the write failed ({type(error).__name__}: {str(error)[:120]}); "
                    f"nothing was changed. Tap the button again.")
        if expect is not None and not _committed(expect, await conn.fetchrow(PAGE_STATE_SQL, page_id)):
            logger.error(f"judge-named press on page #{page_id}: transaction did not commit ({expect})")
            return "Not done — the write did not commit; nothing was changed. Tap the button again."
        return answer
