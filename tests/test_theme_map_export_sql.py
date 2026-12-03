"""Theme Map (`theme_map` key of scripts/export_theme_snapshot.sql). SSoT: docs/architecture/theme_map_snapshot.md.

No database in the unit suite: the SQL's numbers were checked on an embedded Postgres against a synthetic fixture with an
independent Python recompute (scripts/probes/_theme_map_1203/, output.json beside it), and the older keys were compared
byte for byte against the previous SQL on the same fixture. The only static guard here is the read-only one.
"""
from __future__ import annotations

from pathlib import Path

from tests._sql_static import assert_one_read_only, strip_comments, strip_literals

REPO = Path(__file__).resolve().parents[1]


def test_export_is_still_one_read_only_statement():
    sql = (REPO / "scripts" / "export_theme_snapshot.sql").read_text()
    assert_one_read_only(strip_literals(strip_comments(sql)))
