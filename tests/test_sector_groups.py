"""Sector rows on the breadth file (2026-12-16): sector_groups.yaml is the hand-edited map, the exports carry a generated
copy, and the page's rows must cover every Yahoo industry on file exactly once.

Static only (the unit suite has no database). The SQL itself is exercised by the probe fixture in
scripts/probes/_719_export_breadth_1104/ (see the SSoT's Verified line)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import gen_sector_values as gen  # noqa: E402

from tests._sql_static import strip_comments  # noqa: E402

S3 = REPO / "scripts" / "probes" / "_sector_1216" / "s3.out"
NIGHTLY = REPO / "scripts" / "export_breadth_snapshot.sql"
REFERENCE = REPO / "scripts" / "export_breadth_reference.sql"
EXCLUDED = {"Shell Companies"}


def _sectors() -> list[dict]:
    return yaml.safe_load(gen.YAML_PATH.read_text())["sectors"]


def _known_industries() -> set[str]:
    """The 142 Yahoo industries seen on file (sector|industry|count rows of the 2026-12-16 probe)."""
    out = set()
    for line in S3.read_text().splitlines():
        parts = line.split("|")
        if len(parts) == 3 and parts[2].strip().isdigit():
            out.add(parts[1])
    return out


def test_probe_list_is_the_142_industries():
    assert len(_known_industries()) == 142


def test_the_map_has_the_36_approved_rows_in_order():
    s = _sectors()
    assert len(s) == 36
    assert s[0]["code"] == "S-SEMI" and s[-1]["code"] == "S-REAL"
    codes = [r["code"] for r in s]
    assert len(set(codes)) == 36 and all(c.startswith("S-") for c in codes)
    assert len({r["name"] for r in s}) == 36


def test_every_known_industry_maps_to_exactly_one_row_except_shell_companies():
    mapped = [i for r in _sectors() for i in r["industries"]]
    assert len(mapped) == len(set(mapped)), f"an industry sits in two rows: {sorted(i for i in set(mapped) if mapped.count(i) > 1)}"
    known = _known_industries()
    # mapped ⊇ known − excluded: a newly seen Yahoo industry (the 12-16 back-fill added three) may be mapped before the
    # probe list is refreshed, so extra mapped strings are allowed; a known industry with no row is not.
    assert set(mapped) >= known - EXCLUDED, f"unmapped: {sorted(known - EXCLUDED - set(mapped))}"
    assert not EXCLUDED & set(mapped)


def test_the_three_backfill_industries_are_mapped_to_their_rows():
    rows = {i: r["code"] for r in _sectors() for i in r["industries"]}
    assert rows["Business Equipment & Supplies"] == "S-BIZSVC"
    assert rows["Pharmaceutical Retailers"] == "S-RETAIL"
    assert rows["Infrastructure Operations"] == "S-CONSTR"


def test_every_row_has_industries_and_no_blank_strings():
    for r in _sectors():
        assert r["industries"], r["code"]
        assert all(isinstance(i, str) and i == i.strip() and i for i in r["industries"]), r["code"]


@pytest.mark.parametrize("path", [NIGHTLY, REFERENCE], ids=["nightly", "reference"])
def test_the_sql_block_equals_the_generators_output(path):
    """The YAML and the SQL cannot drift: the marked block must be byte-for-byte what the generator writes."""
    text = path.read_text()
    blocks = gen.BLOCK_RE.findall(text)
    assert len(blocks) == 1, "exactly one BEGIN/END GENERATED sector_map block"
    assert blocks[0] == gen.render_block(), "run `python scripts/gen_sector_values.py`"
    assert gen.apply(text) == text


def test_the_nightly_and_reference_blocks_are_identical():
    assert gen.BLOCK_RE.findall(NIGHTLY.read_text()) == gen.BLOCK_RE.findall(REFERENCE.read_text())


def test_the_sql_values_rows_are_exactly_the_yaml_industries_with_row_order():
    code = strip_comments(NIGHTLY.read_text())
    m = re.search(r"\bsector_map AS \(\n(.*?)\n\),\n", code, re.S)
    assert m
    rows = re.findall(r"\(\s*'((?:[^']|'')*)'\s*,\s*'((?:[^']|'')*)'\s*,\s*'((?:[^']|'')*)'\s*,\s*(\d+)\s*\)", m.group(1))
    want = [(i, r["code"], r["name"], str(n)) for n, r in enumerate(_sectors()) for i in r["industries"]]
    assert [(a.replace("''", "'"), b, c.replace("''", "'"), d) for a, b, c, d in rows] == want


def test_sectors_unmapped_counts_nonblank_unclaimed_labels_and_leaves_shell_companies_out():
    code = " ".join(strip_comments(NIGHTLY.read_text()).split())
    assert ("sector_unmapped AS ( SELECT o.industry, count(*) AS n FROM universe u JOIN mi_ticker_overrides o ON "
            "o.ticker = u.ticker LEFT JOIN sector_map sm ON sm.industry = o.industry WHERE sm.industry IS NULL AND "
            "btrim(o.industry) <> '' AND o.industry <> 'Shell Companies' GROUP BY o.industry )") in code
    assert "o.industry <> '%s'" % next(iter(EXCLUDED)) in code
    assert ("'sectors_unmapped', json_build_object( 'n', (SELECT COALESCE(sum(n), 0)::int FROM sector_unmapped), "
            "'industries', (SELECT COALESCE(json_agg(t.industry ORDER BY t.n DESC, t.industry), '[]'::json) "
            "FROM (SELECT industry, n FROM sector_unmapped ORDER BY n DESC, industry LIMIT 10) t)),") in code
    assert code.index("'sectors', (") < code.index("'sectors_unmapped'") < code.index("'stocks', (")


def test_the_generator_check_mode_passes():
    assert gen.main(["--check"]) == 0
