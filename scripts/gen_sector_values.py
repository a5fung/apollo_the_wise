"""Regenerate the `sector_map` VALUES block in the breadth exports from sector_groups.yaml.

The exports (scripts/export_breadth_snapshot.sql, scripts/export_breadth_reference.sql) are bare psql files with no
Python, so the hand-edited map in sector_groups.yaml is copied into each as a CTE between two marker comments:

    -- BEGIN GENERATED sector_map (scripts/gen_sector_values.py from sector_groups.yaml — do not hand-edit)
    sector_map AS (...),
    -- END GENERATED sector_map

    python scripts/gen_sector_values.py          # rewrite both files in place
    python scripts/gen_sector_values.py --check  # exit 1 if either file differs from the generator's output

tests/test_sector_groups.py runs the same comparison, so the YAML and the SQL cannot drift. Display only.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
YAML_PATH = REPO / "sector_groups.yaml"
TARGETS = (REPO / "scripts" / "export_breadth_snapshot.sql", REPO / "scripts" / "export_breadth_reference.sql")

BEGIN = "-- BEGIN GENERATED sector_map (scripts/gen_sector_values.py from sector_groups.yaml — do not hand-edit)"
END = "-- END GENERATED sector_map"
BLOCK_RE = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.S)


def _lit(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def load_sectors(path: Path = YAML_PATH) -> list[dict]:
    return yaml.safe_load(path.read_text())["sectors"]


def render_block(sectors: list[dict] | None = None) -> str:
    """The marked block: one (industry, code, name, ord) VALUES row per industry, in YAML order (ord = row position)."""
    sectors = load_sectors() if sectors is None else sectors
    rows = []
    for ord_, s in enumerate(sectors):
        for ind in s["industries"]:
            rows.append(f"        ({_lit(ind)}, {_lit(s['code'])}, {_lit(s['name'])}, {ord_})")
    return (f"{BEGIN}\n"
            "sector_map AS (\n"
            "    SELECT v.industry, v.code, v.name, v.ord\n"
            "      FROM (VALUES\n"
            + ",\n".join(rows) + "\n"
            "      ) AS v(industry, code, name, ord)\n"
            "),\n"
            f"{END}")


def apply(text: str) -> str:
    if len(BLOCK_RE.findall(text)) != 1:
        raise SystemExit("expected exactly one BEGIN/END GENERATED sector_map block")
    block = render_block()
    return BLOCK_RE.sub(lambda _m: block, text)


def main(argv: list[str]) -> int:
    check = "--check" in argv
    bad = 0
    for p in TARGETS:
        cur = p.read_text()
        new = apply(cur)
        if new != cur:
            if check:
                print(f"DRIFT: {p.relative_to(REPO)} differs from sector_groups.yaml — run scripts/gen_sector_values.py")
                bad = 1
            else:
                p.write_text(new)
                print(f"rewrote {p.relative_to(REPO)}")
        else:
            print(f"ok {p.relative_to(REPO)}")
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
