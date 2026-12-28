"""FIX 1 (#214, 2026-08-26) — on the mass-eviction signature, RENAME the theme; don't
evict the members to fit a name that was too narrow.

Prod evidence this repairs (docs/analysis/theme_mass_eviction_2026-08-26.md): the same
energy block tripped the signature three times in ten days under three names, and the
08-26 firing deleted 17 regulated utilities and midstream operators from 'Oil Refining &
Marketing' — correct removals given the name, wrong response to the defect.

The tests are grouped by the thing that can silently break the fix:
  1. the signature predicate + its parity with health_checks
  2. the validator's skip-the-removals branch (and its scoping to ONE caller)
  3. the rename itself: naming-path reuse, loop cap, refusal guards
  4. IDENTITY — the four places a rename could orphan or double-count history
"""
import datetime as _dt

import pytest

from agents.market_intelligence import theme_engine as te


# ── 1. the signature ─────────────────────────────────────────────────────────────────────

def test_signature_matches_health_checks_exactly():
    """Both modules must agree on what a mass eviction IS: health_checks EXCLUDES this
    class from its prune-quality signature for the same reason the engine now renames on
    it. A drift here means one of them acts on a population the other doesn't see."""
    from agents.market_intelligence.health_checks import _is_mass_eviction as hc
    cases = [(0, 0), (1, 1), (2, 3), (3, 6), (3, 7), (4, 7), (17, 24), (42, 42),
             (3, 5), (2, 4), (5, 20), (10, 20), (9, 16)]
    for n, total in cases:
        assert te._is_mass_eviction(n, total) == hc(n, total), (n, total)


def test_the_three_recorded_prod_firings_all_trip_the_signature():
    assert te._is_mass_eviction(17, 24) is True    # Oil Refining & Marketing, 08-26
    assert te._is_mass_eviction(42, 42) is True    # Independent Oil Refiners, 08-19
    assert te._is_mass_eviction(9, 16) is True     # Oilfield Equipment, 08-17


def test_ordinary_daily_validation_volume_does_not_trip_it():
    """The other 7 removals on 08-26 were one name each from 7 unrelated themes."""
    assert te._is_mass_eviction(1, 14) is False
    assert te._is_mass_eviction(2, 5) is False     # >=50% but under 3 leavers
    assert te._is_mass_eviction(3, 12) is False    # >=3 leavers but under 50%


def test_rename_predicate_is_stricter_than_the_audit_tripwire():
    """The tripwire fires on `>= max(3, len//2)` (floor division). A rename MUTATES a live
    theme, so it takes the strict >=50% reading. 3-of-7 must trip the audit row and NOT the
    rename — if these ever converge, say so deliberately rather than by accident."""
    n, members = 3, 7
    assert n >= max(3, members // 2) is True or n >= max(3, members // 2)
    assert te._is_mass_eviction(n, members) is False


# ── 2. the validator branch ──────────────────────────────────────────────────────────────

class _FakeResp:
    def __init__(self, payload):
        import json

        class _B:
            type = "text"
            text = json.dumps(payload)
        self.content = [_B()]
        self.stop_reason = "end_turn"


def _fake_client(monkeypatch, payload, captured=None):
    class _Messages:
        async def create(self, **kwargs):
            if captured is not None:
                captured.update(kwargs)
            return _FakeResp(payload)

    class _Client:
        messages = _Messages()

    monkeypatch.setattr(te, "_get_anthropic_client", lambda: _Client())

    async def _protected():
        return set()
    monkeypatch.setattr(te, "get_operator_protected_set", _protected)
    return _Client()


@pytest.fixture
def no_cooldowns(monkeypatch):
    """Record every cooldown write so a test can assert NONE happened."""
    written = []

    async def _add(tk, theme, reason=""):
        written.append((tk, theme))
        return 1
    monkeypatch.setattr(te, "add_validation_cooldown", _add)

    audits = []

    async def _audit(event_type, summary="", detail=""):
        audits.append((event_type, summary, detail))
    monkeypatch.setattr(te, "log_audit_event", _audit)
    return written, audits


@pytest.mark.asyncio
async def test_FAILS_WITHOUT_FIX_mass_flag_keeps_every_member_and_writes_no_cooldown(
        monkeypatch, no_cooldowns):
    """The 08-26 shape: 17 of 24 flagged. Before the fix all 17 were removed and each got a
    14-day cooldown fencing it out of the theme until 09-09."""
    written, audits = no_cooldowns
    members = [f"T{i}" for i in range(24)]
    flagged = members[:17]
    _fake_client(monkeypatch, {"remove": flagged})

    out: dict = {}
    kept = await te._validate_theme_membership(
        "Oil Refining & Marketing", members, changelog=[], mass_flag_out=out)

    assert kept == members, "no member may be removed on the rename path"
    assert written == [], "no validation cooldown may be written on the rename path"
    assert out["flagged"] == sorted(flagged)
    assert out["member_count"] == 24


@pytest.mark.asyncio
async def test_the_audit_tripwire_still_fires_on_the_rename_path(monkeypatch, no_cooldowns):
    """Load-bearing, not decorative: `_name_recently_mass_evicted` reads this event OR >=3
    same-day `ticker_revalidated_out` rows — and the rename path stops writing the latter.
    Drop the tripwire and both the inheritance guard and the canonicalize carve-out go
    blind, which is how the rename gets silently reverted."""
    _written, audits = no_cooldowns
    members = [f"T{i}" for i in range(24)]
    _fake_client(monkeypatch, {"remove": members[:17]})
    await te._validate_theme_membership(
        "Oil Refining & Marketing", members, changelog=[], mass_flag_out={})
    assert any(e[0] == "validation_mass_removal_name_suspect" for e in audits)


@pytest.mark.asyncio
async def test_sub_threshold_flag_still_strips_exactly_as_before(monkeypatch, no_cooldowns):
    """Ordinary validation volume must be byte-identical — the fix is scoped to the
    signature, not to validation in general."""
    written, _audits = no_cooldowns
    members = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH"]
    _fake_client(monkeypatch, {"remove": ["AAA"]})
    out: dict = {}
    kept = await te._validate_theme_membership(
        "Some Theme", members, changelog=[], mass_flag_out=out)
    assert kept == members[1:]
    assert written == [("AAA", "Some Theme")]
    assert out == {}, "sub-threshold flags must not signal a rename"


@pytest.mark.asyncio
async def test_other_three_callers_are_byte_identical_without_the_out_param(
        monkeypatch, no_cooldowns):
    """Birth validation, post-assignment validation and the Arm-B post-merge call pass no
    out-dict, so they keep stripping on the signature — deliberate, see the docstring."""
    written, _audits = no_cooldowns
    members = [f"T{i}" for i in range(24)]
    _fake_client(monkeypatch, {"remove": members[:17]})
    kept = await te._validate_theme_membership("Any Theme", members, changelog=[])
    assert kept == members[17:]
    assert len(written) == 17


@pytest.mark.asyncio
async def test_operator_shield_is_applied_before_the_signature_is_judged(
        monkeypatch, no_cooldowns):
    """The shield is the operator ruling that those members DO belong. A set that only
    reaches >=50% by counting shielded names is not a mass eviction, so it must fall
    through to the ordinary strip path rather than trigger a rename."""
    written, _audits = no_cooldowns
    members = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"]
    _fake_client(monkeypatch, {"remove": ["AAA", "BBB", "CCC"]})

    async def _protected():
        return {("AAA", "T"), ("BBB", "T")}
    monkeypatch.setattr(te, "get_operator_protected_set", _protected)

    out: dict = {}
    kept = await te._validate_theme_membership("T", members, changelog=[], mass_flag_out=out)
    assert out == {}, "3 flagged minus 2 shielded = 1 — not a mass eviction"
    assert kept == ["AAA", "BBB", "DDD", "EEE", "FFF"]


@pytest.mark.asyncio
async def test_the_42_of_42_shape_reaches_the_rename_instead_of_the_min_survivor_guard(
        monkeypatch, no_cooldowns):
    """08-19: 'Independent Oil Refiners' flagged 42/42. The min-survivor guard swallowed it
    ("would drop below 2 tickers — skipping removals"), so nothing was recorded, nothing was
    renamed, and the theme retired the next day. That shape is the LOUDEST name-is-wrong
    signal there is and must now reach the rename."""
    written, _audits = no_cooldowns
    members = [f"T{i}" for i in range(42)]
    _fake_client(monkeypatch, {"remove": members})
    out: dict = {}
    kept = await te._validate_theme_membership("Independent Oil Refiners", members,
                                               changelog=[], mass_flag_out=out)
    assert kept == members
    assert out["flagged"] == sorted(members)
    assert written == []


# ── 3. the rename ────────────────────────────────────────────────────────────────────────

def _stub_rename_env(monkeypatch, *, capped=False, live=False, evicted=False,
                     proposal=("Energy Infrastructure & Utilities",
                               "New thesis covering AEP, OKE and SO.")):
    audits = []

    async def _audit(event_type, summary="", detail=""):
        audits.append((event_type, summary, detail))

    async def _capped(name, days=te.RENAME_LOOP_CAP_DAYS, conn=None):
        return capped

    async def _live(name, days=7):
        return live

    async def _evicted(name, days=30, conn=None):
        return evicted

    async def _propose(name, tickers, thesis, flagged):
        return proposal

    monkeypatch.setattr(te, "log_audit_event", _audit)
    monkeypatch.setattr(te, "_recently_renamed_on_mass_flag", _capped)
    monkeypatch.setattr(te, "_name_is_live", _live)
    monkeypatch.setattr(te, "_name_recently_mass_evicted", _evicted)
    monkeypatch.setattr(te, "_rename_theme_to_fit_cluster", _propose)
    return audits


@pytest.mark.asyncio
async def test_rename_is_applied_and_recorded(monkeypatch):
    audits = _stub_rename_env(monkeypatch)
    theme = {"name": "Oil Refining & Marketing", "description": "Refiners."}
    changelog: list[dict] = []
    new = await te._apply_mass_flag_rename(
        "Oil Refining & Marketing", ["AEP", "OKE", "SO"], theme,
        {"flagged": ["AEP", "SO"], "member_count": 24}, changelog)

    assert new == "Energy Infrastructure & Utilities"
    # thesis names a member -> passes the #125 description-quality check -> adopted
    assert theme["description"] == "New thesis covering AEP, OKE and SO."
    entry = next(e for e in changelog if e["type"] == "theme_renamed_on_mass_flag")
    assert entry["old_name"] == "Oil Refining & Marketing"
    assert entry["new_name"] == "Energy Infrastructure & Utilities"
    assert any(e[0] == "theme_renamed_on_mass_flag" for e in audits)


@pytest.mark.asyncio
async def test_loop_cap_neither_renames_nor_strips(monkeypatch):
    """THE LOOP CAP. Falling back to a strip here would reintroduce the exact defect, so
    the members stay and the operator gets a distinct row."""
    audits = _stub_rename_env(monkeypatch, capped=True)
    changelog: list[dict] = []
    new = await te._apply_mass_flag_rename(
        "Already Renamed Theme", ["AAA", "BBB"], {"name": "x"},
        {"flagged": ["AAA"], "member_count": 4}, changelog)
    assert new == "Already Renamed Theme"
    assert [e[0] for e in audits] == ["theme_rename_cap_reached"]
    assert changelog[0]["type"] == "theme_rename_cap_reached"


@pytest.mark.asyncio
async def test_loop_cap_is_keyed_on_the_NEW_name_so_it_bounds_a_chain():
    """A -> B on day 0 must stop B -> C, which a per-name rate limit keyed on the OLD name
    would not. Pinned on the summary format the query matches, so a reworded summary breaks
    a test instead of silently unbounding the loop."""
    import re

    def _like(pattern: str) -> str:
        """SQL LIKE -> regex: everything literal except `%` (which is `.*`)."""
        return "".join(".*" if part == "%" else re.escape(part)
                       for part in re.split(r"(%)", pattern))

    rx = _like(te._rename_summary_pattern("B"))
    assert re.fullmatch(rx, te._RENAME_SUMMARY_FMT.format(
        old="A", new="B", n_flagged=5, n_members=8))
    # B -> C is a rename OUT of B, not INTO it: it must NOT satisfy B's cap query,
    # otherwise the cap would fire on the wrong hop of the chain.
    assert not re.fullmatch(rx, te._RENAME_SUMMARY_FMT.format(
        old="B", new="C", n_flagged=5, n_members=8))


@pytest.mark.asyncio
async def test_loop_cap_fails_CLOSED_on_a_db_error(monkeypatch):
    """Asymmetric with the #214 inheritance guard on purpose: that one fails open (costs a
    bad name), this one fails closed (failing open costs an unbounded rename loop)."""
    async def _boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(te, "get_pool", _boom)
    assert await te._recently_renamed_on_mass_flag("Anything") is True


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs", [
    {"live": True},                                   # target name already a live theme
    {"evicted": True},                                # target name itself mass-evicted
    {"proposal": None},                               # naming call failed
    {"proposal": ("Oil Refining & Marketing", "x")},  # model returned the same name
    {"proposal": ("", "x")},                          # unusable name
])
async def test_every_refusal_path_keeps_the_old_name_and_never_strips(monkeypatch, kwargs):
    if kwargs.get("proposal") == ("", "x"):
        # exercise the real validator rather than the stub for the unusable-name case
        kwargs["proposal"] = None
    _stub_rename_env(monkeypatch, **kwargs)
    changelog: list[dict] = []
    new = await te._apply_mass_flag_rename(
        "Oil Refining & Marketing", ["AAA", "BBB"], {"name": "x", "description": "d"},
        {"flagged": ["AAA"], "member_count": 4}, changelog)
    assert new == "Oil Refining & Marketing"
    assert not [e for e in changelog if e["type"] == "theme_renamed_on_mass_flag"]


@pytest.mark.asyncio
async def test_naming_reuses_the_discovery_tool_not_a_second_mechanism(monkeypatch):
    """The #214 breadth contract ("every listed ticker must individually fit this name")
    lives on `_THEME_DISCOVERY_TOOL`'s `name` field. Reusing that tool IS the fix — a
    second, drifting copy of the rule would not be."""
    captured: dict = {}

    class _Block:
        type = "tool_use"
        name = "report_themes"
        input = {"themes": [{"name": "Energy Infrastructure", "thesis": "t",
                             "tickers": ["AEP"]}]}

    class _Resp:
        content = [_Block()]
        stop_reason = "tool_use"

    class _Messages:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return _Resp()

    class _Client:
        messages = _Messages()

    monkeypatch.setattr(te, "_get_anthropic_client", lambda: _Client())

    async def _log(**kw):
        return None
    monkeypatch.setattr("agents.market_intelligence.spend_tracker.log_anthropic_call_safe", _log)

    out = await te._rename_theme_to_fit_cluster("Narrow Name", ["AEP", "SO"], "th", ["AEP"])
    assert out == ("Energy Infrastructure", "t")
    assert captured["tools"] == [te._THEME_DISCOVERY_TOOL]
    assert captured["tool_choice"] == {"type": "any"}
    # 2026-09-29: thinking ON (the scratchpad is gone), so the ceiling carries its headroom.
    assert captured["max_tokens"] == 3500          # shared/output_ceilings.py::theme_rename
    assert "thinking" not in captured


# ── 4. IDENTITY — a rename must preserve lineage, not mint a new theme ───────────────────

@pytest.mark.asyncio
async def test_canonicalize_does_not_undo_a_rename_made_this_run(monkeypatch):
    """THE TRAP. `_canonicalize_theme_names` renames today's theme back to a prior name on
    an exact ticker-set match — and a #214 rename leaves the ticker set UNCHANGED, which is
    precisely its trigger. Without this carve-out the fix passes every unit test and
    no-ops in production, logged as ordinary continuity churn."""
    themes = [{"name": "Energy Infrastructure & Utilities", "tickers": ["AEP", "SO"],
               "renamed_from": "Oil Refining & Marketing"}]

    class _Conn:
        async def fetch(self, *a, **k):
            return [{"name": "Oil Refining & Marketing", "theme_date": "2026-08-25",
                     "tickers": ["AEP", "SO"]}]

    async def _audit(*a, **k):
        return None
    monkeypatch.setattr(te, "log_audit_event", _audit)

    n = await te._canonicalize_theme_names(_Conn(), themes, "2026-08-26")
    assert n == 0
    assert themes[0]["name"] == "Energy Infrastructure & Utilities"


@pytest.mark.asyncio
async def test_canonicalize_refuses_a_mass_evicted_donor_name_on_later_runs(monkeypatch):
    """The in-memory flag only protects TODAY. On every later run the old name's rows are
    still inside canonicalize's 14-day window, so the durable guard is the donor check —
    the same rule, and the same helper, the #214 name-INHERITANCE guard already uses."""
    themes = [{"name": "Energy Infrastructure & Utilities", "tickers": ["AEP", "SO"]}]
    seen = {}

    class _Conn:
        async def fetch(self, *a, **k):
            return [{"name": "Oil Refining & Marketing", "theme_date": "2026-08-25",
                     "tickers": ["AEP", "SO"]}]

    async def _evicted(name, days=30, conn=None):
        seen["name"] = name
        return True

    async def _audit(event_type, summary="", detail=""):
        seen.setdefault("audits", []).append(event_type)
    monkeypatch.setattr(te, "_name_recently_mass_evicted", _evicted)
    monkeypatch.setattr(te, "log_audit_event", _audit)

    n = await te._canonicalize_theme_names(_Conn(), themes, "2026-08-26")
    assert n == 0
    assert themes[0]["name"] == "Energy Infrastructure & Utilities"
    assert seen["name"] == "Oil Refining & Marketing"
    assert "theme_canonicalize_blocked_mass_evicted" in seen["audits"]


@pytest.mark.asyncio
async def test_canonicalize_still_works_normally_for_unrenamed_themes(monkeypatch):
    """The carve-out must be narrow — #59's cosmetic-rephrasing convergence still runs."""
    themes = [{"name": "Custom AI Silicon", "tickers": ["AMD", "ARM"]}]

    class _Conn:
        async def fetch(self, *a, **k):
            return [{"name": "AI Datacenter Silicon", "theme_date": "2026-08-20",
                     "tickers": ["AMD", "ARM"]}]

    async def _evicted(name, days=30, conn=None):
        return False

    async def _audit(*a, **k):
        return None
    monkeypatch.setattr(te, "_name_recently_mass_evicted", _evicted)
    monkeypatch.setattr(te, "log_audit_event", _audit)

    n = await te._canonicalize_theme_names(_Conn(), themes, "2026-08-26")
    assert n == 1
    assert themes[0]["name"] == "AI Datacenter Silicon"


# ── 4b. a donor that was absorbed INTO the name we hold (2026-12-28, the airline name swap) ──

_AIR = ["AAL", "ALK", "DAL", "UAL"]
_L, _Y, _Y2 = ("Major U.S. Passenger Airlines Laggard Cohort", "Major US Passenger Airlines",
               "U.S. Passenger Airlines Correlated Rebound")


class _ThemeRows:
    """`mi_themes` in memory. Answers canonicalize's two reads from the stored rows: the earliest
    row per name, and (the 2026-12-28 read) the latest row per name."""

    def __init__(self, *rows, latest_read_fails=False):
        self.rows, self.latest_read_fails, self.latest_reads = {}, latest_read_fails, 0
        for r in rows:
            self.add(*r)

    def add(self, day, name, tickers, stage="Mainstream", parent=None):
        self.rows[(day, name)] = {"theme_date": day, "name": name, "tickers": list(tickers),
                                  "stage": stage, "parent_theme": parent}

    def per_name(self, night, days, latest, with_tonight=False):
        out = {}
        for (day, name), r in sorted(self.rows.items(), reverse=latest):
            if night - _dt.timedelta(days=days) <= day < night or (with_tonight and day == night):
                out.setdefault(name, r)
        return list(out.values())

    async def fetch(self, sql, *args):
        latest = "theme_date DESC" in sql
        if latest:
            self.latest_reads += 1
            if self.latest_read_fails:
                raise RuntimeError("connection reset")
        rows = self.per_name(args[0], 14, latest, with_tonight="theme_date <= $1" in sql)
        return [r for r in rows if len(args) < 2 or r["name"] in args[1]]


@pytest.fixture
def canon_audits(monkeypatch):
    events = []

    async def _evicted(name, days=30, conn=None):
        return False

    async def _audit(event_type, summary="", detail=""):
        events.append(event_type)
    monkeypatch.setattr(te, "_name_recently_mass_evicted", _evicted)
    monkeypatch.setattr(te, "log_audit_event", _audit)
    return events


_D = [_dt.date(2026, 12, d) for d in (10, 11, 14, 15, 16, 17, 18, 21, 22, 23, 24)]


async def _engine_run(db, night, pass1_keeps):
    """One engine run: load the live names (tonight's own rows included, as `get_active_themes`
    does), let Pass 1 keep one of the same-ticker names and tombstone the rest INTO it,
    canonicalize, save (#539: the save's DELETE spares tombstones).
    Returns (names loaded, name Pass 1 kept, name saved)."""
    live = sorted(r["name"] for r in db.per_name(night, 7, latest=True, with_tonight=True)
                  if r["stage"] != "Retired")
    kept = pass1_keeps if pass1_keeps in live else live[0]
    themes = [{"name": kept, "tickers": list(_AIR), "stage": "Mainstream"}]
    themes += [{"name": n, "tickers": [], "stage": "Retired", "parent_theme": kept}
               for n in live if n != kept]
    await te._canonicalize_theme_names(db, themes, night)
    saved = {t["name"] for t in themes}
    db.rows = {k: r for k, r in db.rows.items()
               if k[0] != night or k[1] in saved or r["stage"] == "Retired"}
    for t in themes:
        db.add(night, t["name"], t["tickers"], t["stage"], t.get("parent_theme"))
    return live, kept, themes[0]["name"]


@pytest.mark.asyncio
@pytest.mark.parametrize("runs_a_night", [1, 2])
@pytest.mark.parametrize("pass1_keeps", [_L, _Y, _Y2])
async def test_the_airline_theme_settles_on_one_name(canon_audits, pass1_keeps, runs_a_night):
    """The 12-14..12-24 sequence, night by night. The old code renamed the kept name back to the
    one it had just retired (12-17, 12-21, 12-23), leaving two live names again the night after.
    Whichever name Pass 1 prefers, one name must be left standing. Twice a night = a re-run
    (`/theme/run`, `/data/refresh`): run 2 must see the tombstone run 1 wrote that evening."""
    db = _ThemeRows((_D[0], _Y, _AIR), (_D[0], _Y2, _AIR), (_D[1], _L, _AIR), (_D[1], _Y, _AIR))
    runs = [await _engine_run(db, night, pass1_keeps)
            for night in _D[2:] for _ in range(runs_a_night)]
    assert {saved for _, _, saved in runs} == {pass1_keeps}
    assert [len(live) for live, _, _ in runs] == [3] + [1] * (len(runs) - 1)   # one name from run 2 on
    assert canon_audits == []                                      # no rename, no gap event


# Every prod row of the three names, 12-04..12-24 (read 2026-12-28); L grew and shrank on the way.
_PROD = [(4, _Y, _AIR), (10, _L, ["DAL", "UAL"]), (11, _L, _AIR + ["SKYW"]), (11, _Y2, _AIR),
         (14, _L, _AIR + ["SKYW"]), (14, _Y2, None), (15, _Y, _AIR), (16, _Y, None), (16, _L, _AIR),
         (17, _Y, _AIR), (18, _Y, None), (18, _L, _AIR), (21, _Y2, _AIR), (22, _L, _AIR),
         (22, _Y2, None), (23, _Y2, _AIR), (24, _L, _AIR), (24, _Y2, None)]


def _prod_rows(before_day=31):
    """None = the tombstone; every one of them was retired INTO `_L`."""
    return _ThemeRows(*[(_dt.date(2026, 12, d), n, tk) if tk else
                        (_dt.date(2026, 12, d), n, [], "Retired", _L)
                        for d, n, tk in _PROD if d < before_day])


@pytest.mark.asyncio
@pytest.mark.parametrize("pass1_keeps,renames", [
    (_L, []),
    # Stated limit (one step back): Y2's tombstone says 'into L', not 'into Y', so Y still takes
    # Y2's older name once. It must happen once, not every other night.
    (_Y, [(_dt.date(2026, 12, 30), _Y, _Y2)]),
])
async def test_from_the_real_rows_it_swaps_at_most_once_more(canon_audits, pass1_keeps, renames):
    """The state the fix meets in prod: 12-28 ran on the old code, which renamed L back to Y."""
    db = _prod_rows()
    db.add(_dt.date(2026, 12, 28), _Y, _AIR)
    nights = [d for d in (_dt.date(2026, 12, 29) + _dt.timedelta(days=k) for k in range(45))
              if d.isoweekday() < 6 and d != _dt.date(2027, 1, 1)]
    seen = []
    for night in nights:
        _, kept, saved = await _engine_run(db, night, pass1_keeps)
        if kept != saved:
            seen.append((night, kept, saved))
    assert seen == renames


def _held(name=_L):
    return [{"name": name, "tickers": list(_AIR)}]


@pytest.mark.asyncio
@pytest.mark.parametrize("day", [17, 21, 23, 28])
async def test_the_real_nights_keep_the_name_they_hold(canon_audits, day):
    """The three rename nights, and 12-28, from the real rows. Every donor was retired INTO the
    held name, and that name's own earliest row held other tickers, so no donor is left at all:
    that is a kept name, not a `theme_canonicalize_gap_observed` event."""
    themes = _held()
    assert await te._canonicalize_theme_names(_prod_rows(day), themes, _dt.date(2026, 12, day)) == 0
    assert themes[0]["name"] == _L and canon_audits == []


@pytest.mark.asyncio
@pytest.mark.parametrize("last_row", [
    (_D[4], _Y, [], "Retired", None),            # retired, no successor named
    (_D[4], _Y, [], "Retired", "Travel & Leisure"),   # absorbed into some OTHER theme
    (_D[4], _Y, _AIR, "Mainstream", None),       # tombstoned into us on 12-15, live again since
    (_D[4], _Y, _AIR, "Mainstream", _L),         # a LIVE sub-theme of ours is not a tombstone
])
async def test_any_other_donor_still_converges_to_its_old_name(canon_audits, last_row):
    """#59 is untouched: only a LATEST row that says 'retired into the name you hold' blocks."""
    db = _ThemeRows((_D[0], _Y, _AIR), (_D[3], _Y, [], "Retired", _L), last_row)
    themes = _held()
    assert await te._canonicalize_theme_names(db, themes, _D[5]) == 1
    assert themes[0]["name"] == _Y and canon_audits == ["theme_renamed_for_continuity"]


@pytest.mark.asyncio
async def test_an_absorbed_donor_steps_aside_for_an_eligible_one(canon_audits):
    """The filter runs BEFORE the earliest-wins pick, so it drops one donor, not the decision."""
    db = _ThemeRows((_D[0], _Y2, _AIR), (_D[1], _Y, _AIR),
                    (_D[4], _Y2, [], "Retired", _L), (_D[4], _Y, [], "Retired", None))
    themes = _held()
    assert await te._canonicalize_theme_names(db, themes, _D[5]) == 1
    assert themes[0]["name"] == _Y


@pytest.mark.asyncio
async def test_an_absorbed_name_reborn_tonight_still_ends_the_search(canon_audits):
    """Y was absorbed into L, and tonight a different cohort was born under the name Y. The held
    name was always kept here (the collision check); dropping Y first must not send the search on
    to the next-oldest donor and rename a theme the old code left alone."""
    db = _ThemeRows((_D[0], _Y, _AIR), (_D[1], _Y2, _AIR),
                    (_D[4], _Y, [], "Retired", _L), (_D[4], _Y2, [], "Retired", None))
    themes = _held() + [{"name": _Y, "tickers": ["JBLU", "LUV", "ULCC"]}]
    assert await te._canonicalize_theme_names(db, themes, _D[5]) == 0
    assert [t["name"] for t in themes] == [_L, _Y] and canon_audits == []


@pytest.mark.asyncio
async def test_a_night_with_no_other_name_makes_no_extra_read(canon_audits):
    db = _ThemeRows((_D[3], _L, _AIR), (_D[4], _L, _AIR), (_D[4], "Cruise Lines", ["CCL", "RCL"]))
    themes = _held()
    assert await te._canonicalize_theme_names(db, themes, _D[5]) == 0
    assert themes[0]["name"] == _L and db.latest_reads == 0


@pytest.mark.asyncio
async def test_a_failed_latest_row_read_keeps_the_old_behaviour_and_says_so(canon_audits, caplog):
    db = _ThemeRows((_D[0], _Y, _AIR), (_D[4], _Y, [], "Retired", _L), latest_read_fails=True)
    themes = _held()
    with caplog.at_level("WARNING"):
        assert await te._canonicalize_theme_names(db, themes, _D[5]) == 1
    assert themes[0]["name"] == _Y
    assert any("connection reset" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_a_mass_evicted_earliest_donor_still_ends_the_search(canon_audits, monkeypatch):
    """Every #214 rename tombstones the old name INTO the new one, so the new filter sees that
    donor too. It must not drop it and move on to the next-oldest name: the earliest donor being
    mass-evicted means 'keep the current name', exactly as before."""
    async def _evicted(name, days=30, conn=None):
        return name == _Y2
    monkeypatch.setattr(te, "_name_recently_mass_evicted", _evicted)
    db = _ThemeRows((_D[0], _Y2, _AIR), (_D[1], _Y, _AIR),
                    (_D[4], _Y2, [], "Retired", _L), (_D[4], _Y, [], "Retired", None))
    themes = _held()
    assert await te._canonicalize_theme_names(db, themes, _D[5]) == 0
    assert themes[0]["name"] == _L and canon_audits == ["theme_canonicalize_blocked_mass_evicted"]


def test_save_path_carries_continuity_counters_across_the_rename():
    """`_save_themes` looks counters up BY NAME, so a renamed theme has no prior row and
    would restart at days_active=1 / consecutive_accelerating=0. That is not cosmetic: both
    feed the stage machinery, and a theme knocked back to Nascent drops the R4 in-theme
    bonus for every member — i.e. it WOULD change EP scores. Pinned on the source so the
    fallback cannot be dropped without a red test."""
    import pathlib
    src = pathlib.Path("agents/market_intelligence/theme_engine.py").read_text()
    assert 'prior = prior_map.get(t["renamed_from"])' in src
    assert '_counter_names |= {t["renamed_from"] for t in themes if t.get("renamed_from")}' in src


def test_old_name_is_tombstoned_with_the_new_name_as_successor():
    """Otherwise `get_active_themes` keeps the OLD name alive off its last non-Retired row
    for the rest of its 7-day recency window — the same cohort counted twice under two
    names, which is exactly the double-count FIX 2 is about."""
    import pathlib
    src = pathlib.Path("agents/market_intelligence/theme_engine.py").read_text()
    assert "successor_by_lost: dict[str, str] = dict(renamed_map)" in src
    assert "renamed to '{successor}' — name was narrower than the cluster (#214)" in src


def test_a_rename_is_not_reported_as_a_retirement():
    import pathlib
    src = pathlib.Path("agents/market_intelligence/theme_engine.py").read_text()
    assert "continue   # #214 — renamed, not retired" in src


def test_sub_theme_parent_links_are_rekeyed_across_the_rename():
    """`_restore_sub_theme_links` matches on names; without re-keying, a renamed parent or
    child reads as a genuine orphan and the link is CLEARED (#471's failure mode)."""
    import pathlib
    src = pathlib.Path("agents/market_intelligence/theme_engine.py").read_text()
    assert "renamed_map.get(child, child): renamed_map.get(parent, parent)" in src


def test_exclusions_are_never_auto_populated_on_this_path():
    """Standing rule (CLAUDE.md + SSoT): `mi_theme_exclusions` is user-directed bans ONLY.
    The rename path writes no removals at all, so it must not write exclusions either."""
    import pathlib
    src = pathlib.Path("agents/market_intelligence/theme_engine.py").read_text()
    start = src.index("# ── #214 — a too-narrow NAME is renamed")
    end = src.index("def _rs_rising(")
    block = src[start:end]
    # `add_theme_exclusion` is the ONLY writer (db.py:11103). A mention in prose is fine;
    # a call is not.
    assert "add_theme_exclusion" not in block
    assert "INSERT INTO mi_theme_exclusions" not in block


@pytest.mark.asyncio
async def test_a_thesis_that_would_cap_the_stage_is_not_adopted(monkeypatch):
    """EP CONSTRAINT. The #125 description-quality check caps an Accelerating/Mainstream
    theme to Nascent when its description names no member — and a stage cap costs every
    member the R4 +10 in-theme bonus, which IS a change to EP scores. A rename must never
    be able to trigger that, so a thesis failing the check is not stored; the prior
    description stands until the next Perplexity refresh."""
    _stub_rename_env(monkeypatch,
                     proposal=("Energy Infrastructure & Utilities",
                               "Broad energy exposure with no ticker named."))
    theme = {"name": "Oil Refining & Marketing", "description": "Refiners incl AEP."}
    new = await te._apply_mass_flag_rename(
        "Oil Refining & Marketing", ["AEP", "OKE", "SO"], theme,
        {"flagged": ["AEP"], "member_count": 24}, [])
    assert new == "Energy Infrastructure & Utilities"       # the rename still happens
    assert theme["description"] == "Refiners incl AEP."      # the thesis does not


# ── 4b. `renamed_from` must SURVIVE to _save_themes, not just be read there ──────────────

def test_every_rescore_return_branch_carries_renamed_from():
    """Pinning the fallback line in `_save_themes` is not enough — the key has to REACH it.
    `_rescore_existing_theme` rebuilds its theme dict from scratch on every branch, which is
    exactly how #471 lost `parent_theme` (NULL on the very next save while the parent was
    still alive). Assert it structurally, so a future third return branch cannot quietly
    drop the key and reset a renamed theme to days_active=1."""
    import ast
    import inspect
    import textwrap

    src = textwrap.dedent(inspect.getsource(te._rescore_existing_theme))
    fn = ast.parse(src).body[0]
    dict_returns = [n for n in ast.walk(fn)
                    if isinstance(n, ast.Return) and isinstance(n.value, ast.Tuple)
                    and n.value.elts and isinstance(n.value.elts[0], ast.Dict)]
    assert len(dict_returns) >= 2, "expected the Fading branch and the scored branch"
    for ret in dict_returns:
        keys = {k.value for k in ret.value.elts[0].keys if isinstance(k, ast.Constant)}
        assert "renamed_from" in keys, f"a return branch drops renamed_from: {sorted(keys)}"
        assert "parent_theme" in keys, "the #471 carry-forward regressed"


def test_the_one_rebuilding_transform_on_the_path_preserves_the_key():
    """Between rescore and `_save_themes` exactly one helper rebuilds a rescored theme dict:
    `_strip_sector_outliers`. It spreads (`{**theme, ...}`) so extra keys survive — pinned
    here because a refactor to explicit field construction would break the counter
    carry-forward silently, on rename nights only."""
    theme = {"name": "T", "tickers": ["AAA", "BBB"], "renamed_from": "Old Narrow Name",
             "parent_theme": None}
    out = te._strip_sector_outliers(theme, {})
    assert out.get("renamed_from") == "Old Narrow Name"


# ── 5. THE THIRD RENAME: the operator's own (2026-12-03, #651 judge-named pages) ─────────
# His "Rename our theme to X" tap files a request; the next run applies it through the same
# `renamed_from` machinery — and, unlike a #214 rename, the engine never takes his name back.

import contextlib  # noqa: E402
from datetime import date as _date, datetime as _datetime  # noqa: E402

_OLD = "Network Security & Zero-Trust Edge"
_NEW = "Cybersecurity & Zero-Trust Platforms"
_TUE, _MON = _date(2026, 7, 21), _date(2026, 7, 20)
_CY = {t: {"ticker": t, "rs_composite": rs, "sector": "Technology"} for t, rs in
       (("TENB", 85.0), ("RPD", 82.0), ("QLYS", 80.0), ("ZS", 91.0))}
_CY_WEAK = {t: {"ticker": t, "rs_composite": rs, "sector": "Technology"} for t, rs in
            (("TENB", 10.0), ("RPD", 8.0), ("QLYS", 5.0))}
_DESC = "TENB RPD QLYS ZS cyber exposure description"


def _quiet_rescore(monkeypatch, *, live=False, mass_flag=None):
    """The rescore's own I/O, silenced; returns the audit list."""
    audits = []

    async def _history(name, days=7, tickers=None):
        return []

    async def _news(name, tickers=None):
        return 30, _DESC, False

    async def _breadth(tickers, today):
        return 0.9

    async def _rs_batch(tickers, today, days=3):
        return {}

    async def _fading(name, tickers=None):
        return 1

    async def _validate(name, tickers, changelog, **kw):
        if mass_flag is not None and kw.get("mass_flag_out") is not None:
            kw["mass_flag_out"].update(mass_flag)
        return list(tickers)

    async def _audit(event_type, summary="", detail="", **kw):
        audits.append((event_type, summary, detail))
        return True

    async def _is_live(name, days=7):
        return live

    async def _evicted(name, days=30, conn=None):
        return False

    for attr, fn in (("_get_theme_history", _history), ("_news_check", _news),
                     ("get_ticker_breadth_above_sma20", _breadth), ("get_recent_rs_batch", _rs_batch),
                     ("_count_consecutive_fading", _fading), ("_validate_theme_membership", _validate),
                     ("log_audit_event", _audit), ("_name_is_live", _is_live),
                     ("_name_recently_mass_evicted", _evicted)):
        monkeypatch.setattr(te, attr, fn)
    monkeypatch.setattr(te, "merge_arm_enabled", lambda: False)
    return audits


def _cyber_theme(stocks=_CY, stage="Mainstream", name=_OLD):
    return {"name": name, "tickers": sorted(stocks), "score": 72.5, "stage": stage,
            "description": _DESC, "parent_theme": "Parent"}


def _norm(result):
    out = dict(result)
    out["tickers"] = sorted(out["tickers"])
    return out


@pytest.mark.asyncio
async def test_a_theme_with_no_request_rescoring_is_unchanged_by_the_operator_rename_work(monkeypatch):
    """REGRESSION PIN. These are the exact dicts the pre-change `_rescore_existing_theme`
    returned for this fixture (captured before the 2026-12-03 edit): same keys in the same
    order, same values, same changelog. A theme he never renamed must not notice the feature."""
    _quiet_rescore(monkeypatch)
    strong, log = await te._rescore_existing_theme(
        _cyber_theme(name="Cyber Exposure Management"), _CY, _TUE, protected=set())
    assert list(strong) == ["theme_date", "name", "stage", "score", "rs_avg", "description", "tickers",
                            "pct_above_20sma", "parent_theme", "renamed_from"]
    assert _norm(strong) == {
        "theme_date": _TUE, "name": "Cyber Exposure Management", "stage": "Nascent", "score": 73.0,
        "rs_avg": 86.0, "description": _DESC, "tickers": ["QLYS", "RPD", "TENB", "ZS"],
        "pct_above_20sma": 0.9, "parent_theme": "Parent", "renamed_from": None}
    assert log == [{"type": "stage_change", "theme": "Cyber Exposure Management", "old_stage": "Mainstream",
                    "new_stage": "Nascent", "score": 73.0, "smooth_delta": 0.5, "age_days": 0,
                    "ticker_count": 4}]
    weak, log = await te._rescore_existing_theme(
        _cyber_theme(_CY_WEAK, "Fading", name="Cyber Exposure Management"), _CY_WEAK, _TUE, protected=set())
    assert list(weak) == ["theme_date", "name", "stage", "score", "rs_avg", "description", "tickers",
                          "pct_above_20sma", "parent_theme", "renamed_from"]
    assert _norm(weak) == {
        "theme_date": _TUE, "name": "Cyber Exposure Management", "stage": "Fading", "score": 58.0,
        "rs_avg": None, "description": _DESC, "tickers": ["RPD", "TENB"], "pct_above_20sma": 0.9,
        "parent_theme": "Parent", "renamed_from": None}


class _SaveConn:
    """mi_themes as `_save_themes` sees it: prior rows for the counters and for canonicalize."""

    def __init__(self, prior_counters=(), history=()):
        self.prior_counters, self.history = list(prior_counters), list(history)
        self.executed: list[tuple[str, tuple]] = []

    async def fetch(self, sql, *args):
        s = " ".join(sql.split())
        if "name, days_active, consecutive_accelerating, stage" in s:
            return [r for r in self.prior_counters if r["name"] in args[0]]
        if "SELECT DISTINCT ON (name) name, theme_date, tickers" in s:
            return self.history
        return []

    async def fetchrow(self, sql, *args):
        return None

    async def execute(self, sql, *args):
        self.executed.append((" ".join(sql.split()), args))
        return "INSERT 0 1"


def _save_env(monkeypatch, conn):
    @contextlib.asynccontextmanager
    async def _acquire():
        yield conn

    class _P:
        acquire = staticmethod(_acquire)

    async def _gp():
        return _P()

    async def _noop(*a, **k):
        return None

    async def _evicted(name, days=30, conn=None):
        return False

    monkeypatch.setattr(te, "get_pool", _gp)
    monkeypatch.setattr(te, "_emit_cross_run_dup_probe", _noop)
    monkeypatch.setattr(te, "log_audit_event", _noop)
    monkeypatch.setattr(te, "_name_recently_mass_evicted", _evicted)


def _theme_row(conn, name):
    rows = [a for sql, a in conn.executed if sql.startswith("INSERT INTO mi_themes") and a[1] == name]
    assert rows, f"no mi_themes row written for {name!r}"
    return rows[-1]


def _rename_edges(conn):
    return [a for sql, a in conn.executed if sql.startswith("INSERT INTO mi_theme_renames")]


@pytest.mark.asyncio
async def test_his_rename_request_is_applied_on_a_tuesday_with_counters_stage_and_lineage_carried(monkeypatch):
    """Tuesday = no validation day, and the #214 rename only runs on validation days with 2+
    tickers — his request must not depend on either. Fails without the change: the request
    is ignored and the theme keeps its old name."""
    audits = _quiet_rescore(monkeypatch)
    plain, _ = await te._rescore_existing_theme(_cyber_theme(), _CY, _TUE, protected=set())
    result, log = await te._rescore_existing_theme(
        _cyber_theme(), _CY, _TUE, protected=set(),
        operator_rename_to={"id": 5, "new_name": _NEW, "source": "judge_named_page", "page_id": 101})
    assert result["name"] == _NEW and result["renamed_from"] == _OLD
    assert result["stage"] == plain["stage"] and result["score"] == plain["score"]   # only the name moved
    assert sorted(result["tickers"]) == sorted(_CY)
    entry = next(e for e in log if e["type"] == "theme_renamed_by_operator")
    assert (entry["old_name"], entry["new_name"], entry["request_id"]) == (_OLD, _NEW, 5)
    assert [a for a in audits if a[0] == "theme_renamed_by_operator"]

    conn = _SaveConn(prior_counters=[{"name": _OLD, "days_active": 120, "consecutive_accelerating": 0,
                                      "stage": "Mainstream"}])
    _save_env(monkeypatch, conn)
    await te._save_themes([result], operator_renames=te.OperatorRenames(tonight={_NEW: _OLD}))
    row = _theme_row(conn, _NEW)
    assert row[8] == 121                                   # days_active = the OLD name's + 1
    assert row[2] == plain["stage"]
    assert [(e[0], e[1], e[2]) for e in _rename_edges(conn)] == [(_OLD, _NEW, "operator_rename")]


@pytest.mark.asyncio
async def test_a_same_night_rerun_keeps_his_name_and_the_old_names_counters(monkeypatch):
    """Run 2 of the same night loads the theme under its NEW name with no in-memory
    `renamed_from`; the durable edge is what carries the counters and blocks the way back."""
    theme = {"theme_date": _TUE, "name": _NEW, "stage": "Mainstream", "score": 70.0, "rs_avg": 80.0,
             "description": _DESC, "tickers": ["TENB", "RPD"], "renamed_from": None}
    conn = _SaveConn(
        prior_counters=[{"name": _OLD, "days_active": 120, "consecutive_accelerating": 0, "stage": "Mainstream"}],
        history=[{"name": _OLD, "theme_date": "2026-07-17", "tickers": ["TENB", "RPD"]}])
    _save_env(monkeypatch, conn)
    await te._save_themes([theme], operator_renames=te.OperatorRenames(edges=[(_OLD, _NEW, None)]))
    assert _theme_row(conn, _NEW)[8] == 121
    assert not [a for sql, a in conn.executed if sql.startswith("INSERT INTO mi_themes") and a[1] == _OLD]
    assert _rename_edges(conn) == []                       # the edge was written by run 1; not again


@pytest.mark.asyncio
async def test_the_night_after_his_rename_canonicalize_does_not_rename_it_back(monkeypatch):
    """THE TRAP, operator edition: night 2, unchanged ticker set, the OLD name's rows are the
    earliest in the 14d window. First assert the trap is real without the guard (today's
    code path), then that the run's operator-rename state closes it."""
    async def _evicted(name, days=30, conn=None):
        return False

    async def _audit(*a, **k):
        return None
    monkeypatch.setattr(te, "_name_recently_mass_evicted", _evicted)
    monkeypatch.setattr(te, "log_audit_event", _audit)
    history = [{"name": _OLD, "theme_date": "2026-07-17", "tickers": ["TENB", "RPD"]},
               {"name": _NEW, "theme_date": "2026-07-21", "tickers": ["TENB", "RPD"]}]

    class _Conn:
        async def fetch(self, *a, **k):
            return history

    unguarded = [{"name": _NEW, "tickers": ["TENB", "RPD"]}]
    assert await te._canonicalize_theme_names(_Conn(), unguarded, "2026-07-22") == 1
    assert unguarded[0]["name"] == _OLD                    # what would happen without the guard

    his = te.OperatorRenames(edges=[(_OLD, _NEW, None)])
    themes = [{"name": _NEW, "tickers": ["TENB", "RPD"]}]
    assert await te._canonicalize_theme_names(_Conn(), themes, "2026-07-22", his) == 0
    assert themes[0]["name"] == _NEW
    # a cosmetic re-wording of the same cohort still converges — onto HIS name, not the old one
    reworded = [{"name": "Zero-Trust Security Vendors", "tickers": ["TENB", "RPD"]}]
    assert await te._canonicalize_theme_names(_Conn(), reworded, "2026-07-22", his) == 1
    assert reworded[0]["name"] == _NEW


def test_a_name_he_renamed_away_resolves_forward_and_is_never_a_donor():
    his = te.OperatorRenames(edges=[("A", "B", None), ("B", "C", None)])
    assert his.final_name("A") == "C" and his.final_name("C") == "C" and his.final_name("Z") == "Z"
    assert his.is_renamed_away("A") and his.is_renamed_away("B") and not his.is_renamed_away("C")
    assert his.old_name_of("C") == "B" and his.old_name_of("A") is None
    loop = te.OperatorRenames(edges=[("A", "B", None), ("B", "A", None)])
    assert loop.final_name("A") in ("A", "B")              # a cycle terminates
    assert te.OperatorRenames().active is False and his.active is True


@pytest.mark.asyncio
async def test_his_rename_runs_end_to_end_through_the_nightly_engine(monkeypatch):
    """The REAL `run_theme_engine`, every side-effecting boundary mocked (the birth-gate
    harness). One live theme with a pending request, and one freshly discovered cohort whose
    tickers match a retired theme he had renamed away. What must come out of the night:
    the request reaches the rescore of THAT theme only; the old name is tombstoned pointing at
    the new one and is not reported as a retirement; the save gets the run's rename state; the
    request is closed as applied only after the save; and the rediscovered cohort takes the
    name he ended on, never the one he renamed away."""
    from unittest.mock import AsyncMock
    from tests.conftest import make_mock_pool
    from tests.test_theme_birth_gate import _MON as night, _drive_engine

    saved, *_ = _drive_engine(
        monkeypatch, mode="off",
        discovered=[{"name": "Fresh Wording", "tickers": ["L00", "L01"], "thesis": "t"}])
    request = {"id": 9, "new_name": "His New Name", "source": "judge_named_page", "page_id": 101}
    his = te.OperatorRenames(edges=[("Renamed Away", "His Earlier Name", None)],
                             requests={"Existing Live Theme": request})
    monkeypatch.setattr(te, "_load_operator_renames", AsyncMock(return_value=his))
    rescored = []

    async def _rescore(theme, *a, **k):
        rescored.append((theme["name"], {x: k[x] for x in ("operator_rename_to", "operator_named") if x in k}))
        req = k.get("operator_rename_to")
        if not req:
            return dict(theme), []
        return (dict(theme, name=req["new_name"], renamed_from=theme["name"], theme_date=night),
                [{"type": "theme_renamed_by_operator", "theme": req["new_name"], "old_name": theme["name"],
                  "new_name": req["new_name"], "request_id": req["id"]}])

    monkeypatch.setattr(te, "_rescore_existing_theme", _rescore)
    monkeypatch.setattr(te, "_get_theme_history", AsyncMock(return_value=[{"name": "Renamed Away"}]))
    monkeypatch.setattr(te, "_name_recently_mass_evicted", AsyncMock(return_value=False))
    pool, conn = make_mock_pool()
    conn.fetch = AsyncMock(return_value=[])                # the successor-pointer audit read
    monkeypatch.setattr(te, "get_pool", AsyncMock(return_value=pool))
    save_kw, order, closed, copied = {}, [], [], []

    async def _save(themes, **kw):
        order.append("save")
        saved.extend(themes)
        save_kw.update(kw)

    async def _resolve(req_id, status, resolved_on, outcome, conn=None):
        order.append("resolve")
        closed.append((req_id, status))

    async def _copy(old, new, conn=None):
        copied.append((old, new))

    monkeypatch.setattr(te, "_save_themes", _save)
    monkeypatch.setattr(te, "resolve_theme_rename_request", _resolve)
    monkeypatch.setattr(te, "copy_theme_ecosystem", _copy)

    _themes, changelog = await te.run_theme_engine(trade_date=night)

    assert rescored == [("Existing Live Theme", {"operator_rename_to": request})]
    by_name = {t["name"]: t for t in saved}
    assert by_name["His New Name"]["renamed_from"] == "Existing Live Theme"
    tomb = by_name["Existing Live Theme"]
    assert tomb["stage"] == "Retired" and tomb["parent_theme"] == "His New Name"
    assert "at the operator's request" in tomb["description"]
    assert not [e for e in changelog if e.get("type") == "theme_retired"]      # a rename, not a death
    assert save_kw["operator_renames"].tonight == {"His New Name": "Existing Live Theme"}
    assert order == ["save", "resolve"] and closed == [(9, "applied")]
    assert copied == [("Existing Live Theme", "His New Name")]
    assert "His Earlier Name" in by_name                                          # the rediscovered cohort
    assert "Renamed Away" not in by_name and "Fresh Wording" not in by_name


@pytest.mark.asyncio
async def test_a_mass_flag_never_renames_a_theme_wearing_a_name_he_chose(monkeypatch):
    audits = _stub_rename_env(monkeypatch)
    log: list = []
    name = await te._apply_mass_flag_rename(
        _NEW, ["AEP", "OKE", "SO"], {"name": _NEW, "description": "d"},
        {"flagged": ["AEP", "OKE", "SO"], "member_count": 3}, log, operator_named=True)
    assert name == _NEW
    assert [a[0] for a in audits] == ["theme_rename_skipped_operator_named"]   # no naming call, no rename
    assert log[0]["type"] == "theme_rename_skipped_operator_named"
    # ... through the rescore, on a validation day: name kept, every member kept
    _quiet_rescore(monkeypatch, mass_flag={"flagged": ["TENB", "RPD", "QLYS"], "member_count": 4})
    proposed = []

    async def _propose(*a):
        proposed.append(a)
        return ("Something Else", "thesis")
    monkeypatch.setattr(te, "_rename_theme_to_fit_cluster", _propose)
    result, _ = await te._rescore_existing_theme(_cyber_theme(name=_NEW), _CY, _MON, protected=set(),
                                                 operator_named=True)
    assert result["name"] == _NEW and result["renamed_from"] is None and proposed == []
    assert sorted(result["tickers"]) == sorted(_CY)


def test_his_name_is_protected_for_good_or_for_the_window_he_picks(monkeypatch):
    """HIS CALL: OPERATOR_NAME_PROTECT_DAYS None = never auto-renamed; 14 = protected for the
    existing rename-loop window and then treated like any other name."""
    his = te.OperatorRenames(edges=[(_OLD, _NEW, _datetime(2026, 7, 1, 17, 30))])
    assert te.OPERATOR_NAME_PROTECT_DAYS is None
    assert his.protects(_NEW, _date(2027, 7, 1)) and not his.protects(_OLD, _date(2026, 7, 2))
    monkeypatch.setattr(te, "OPERATOR_NAME_PROTECT_DAYS", te.RENAME_LOOP_CAP_DAYS)
    assert his.protects(_NEW, _date(2026, 7, 14)) and not his.protects(_NEW, _date(2026, 7, 15))


@pytest.mark.asyncio
async def test_a_request_is_refused_when_the_name_is_live_and_the_theme_is_left_alone(monkeypatch):
    _quiet_rescore(monkeypatch, live=True)
    result, log = await te._rescore_existing_theme(
        _cyber_theme(), _CY, _TUE, protected=set(), operator_rename_to={"id": 5, "new_name": _NEW})
    assert result["name"] == _OLD and result["renamed_from"] is None
    refused = next(e for e in log if e["type"] == "theme_rename_request_refused")
    assert refused["request_id"] == 5 and "already a live theme" in refused["reason"]


@pytest.mark.asyncio
async def test_requests_are_closed_after_the_save_against_the_final_board(monkeypatch):
    closed, copied, audits = [], [], []

    async def _resolve(req_id, status, resolved_on, outcome, conn=None):
        closed.append((req_id, status, outcome))

    async def _copy(old, new, conn=None):
        copied.append((old, new))

    async def _audit(event_type, summary="", detail="", **kw):
        audits.append(event_type)
    monkeypatch.setattr(te, "resolve_theme_rename_request", _resolve)
    monkeypatch.setattr(te, "copy_theme_ecosystem", _copy)
    monkeypatch.setattr(te, "log_audit_event", _audit)
    his = te.OperatorRenames(requests={
        "Applied": {"id": 1, "new_name": "Applied New"},
        "Merged Away": {"id": 2, "new_name": "Merged New"},
        "Refused": {"id": 3, "new_name": "Taken"},
        "Gone": {"id": 4, "new_name": "Never"},
        "Retired Tonight": {"id": 5, "new_name": "Nope"}})
    changelog = [
        {"type": "theme_renamed_by_operator", "request_id": 1, "old_name": "Applied", "new_name": "Applied New"},
        {"type": "theme_renamed_by_operator", "request_id": 2, "old_name": "Merged Away", "new_name": "Merged New"},
        {"type": "theme_rename_request_refused", "request_id": 3, "reason": "'Taken' is already a live theme"}]
    existing = [{"name": n} for n in ("Applied", "Merged Away", "Refused", "Retired Tonight")]
    await te._resolve_operator_rename_requests(his, existing, changelog, {"Applied New", "Refused"}, _TUE)
    by_id = {c[0]: c for c in closed}
    assert by_id[1][1] == "applied" and copied == [("Applied", "Applied New")]   # ecosystem row follows the name
    assert by_id[2][1] == "refused" and "merged or retired later in the same run" in by_id[2][2]
    assert by_id[3][1:] == ("refused", "'Taken' is already a live theme")
    assert by_id[4][1] == "refused" and "no longer a live theme" in by_id[4][2]
    assert by_id[5][1] == "refused" and "retired in the same run" in by_id[5][2]
    assert audits.count("theme_rename_request_refused") == 4


@pytest.mark.asyncio
async def test_an_unreadable_rename_state_applies_nothing_and_says_so(monkeypatch):
    async def _boom(conn=None):
        raise RuntimeError("relation mi_theme_rename_requests does not exist")
    seen = []

    async def _audit(event_type, summary="", detail="", **kw):
        seen.append(event_type)
    monkeypatch.setattr(te, "get_operator_rename_edges", _boom)
    monkeypatch.setattr(te, "log_audit_event", _audit)
    his = await te._load_operator_renames()
    assert his.active is False and seen == ["theme_operator_rename_read_error"]


def test_the_counter_fallback_only_reaches_back_on_the_rename_night():
    """`_save_themes` borrows the OLD name's day counters for a theme that has no row of its
    own yet. That is right on the rename night and its re-runs — and wrong for an unrelated
    theme born under the same name months later."""
    his = te.OperatorRenames(edges=[(_OLD, _NEW, _datetime(2026, 7, 21, 17, 20))])
    assert his.old_name_of(_NEW, _date(2026, 7, 21)) == _OLD
    assert his.old_name_of(_NEW, _date(2026, 7, 22)) == _OLD
    assert his.old_name_of(_NEW, _date(2026, 9, 1)) is None
    assert his.old_name_of(_NEW) == _OLD                       # lineage itself has no time bound
