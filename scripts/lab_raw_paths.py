"""Find local acquisition files after the 2026-12-01 directory migration."""
from functools import lru_cache
from pathlib import Path
import csv
import os

LAB = Path(os.environ.get("LAB_ROOT", "D:/Lab"))
SEA_RAW = LAB/"raw"/"水塔实验"/"海试样件_电池标定"
MIGRATION = LAB/"verification"/"raw_reorg_20261201"/"path_map.csv"


@lru_cache(maxsize=1)
def moved_files():
    out = {}
    for mapping in (MIGRATION, MIGRATION.with_name("path_map_20261125_tc1_return.csv")):
        if not mapping.is_file():
            continue
        with mapping.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                target = Path(row.get("primary_path") or row["new"])
                out[os.path.normcase(row["old"])] = target
                if row.get("source_archive"):
                    out[os.path.normcase(row["source_archive"])] = target
    return out


def resolve_raw_file(path):
    original=Path(path)
    return original if original.is_file() else moved_files().get(os.path.normcase(str(original)),original)
