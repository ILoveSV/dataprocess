"""Verify and register the returned November 25 TC1 archive without relabeling it."""
import argparse
import csv
import json
from pathlib import Path

from nptdms import TdmsFile

from lab_raw_paths import LAB, SEA_RAW, MIGRATION

SRC = LAB/"raw"/"TC1"
DST = SEA_RAW/"2026-11-25_角度距离对照"/"阵列"/"TC1"
OUT = MIGRATION.with_name("path_map_20261125_tc1_return.csv")
HISTORY = Path(__file__).resolve().parents[1]/"analysis/battery_haishi_20261125/inventory.json"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--move",action="store_true")
    move=p.parse_args().move
    assert SRC.resolve().is_relative_to((LAB/"raw").resolve())
    assert DST.resolve().is_relative_to((LAB/"raw").resolve())
    assert SRC.is_dir() and DST.parent.is_dir() and not DST.exists()
    assert all(not f.is_symlink() and f.resolve().is_relative_to(SRC.resolve()) for f in SRC.rglob("*"))
    expected={Path(r["source"]).name:r for r in json.loads(HISTORY.read_text("utf8")) if r["device"]=="TC1"}
    local={f.name:f for f in SRC.rglob("*.tdms")}
    assert len(local)==len(expected)==59 and local.keys()==expected.keys()
    rows=[]
    for name,meta in sorted(expected.items()):
        f=local[name]
        rel=f.relative_to(SRC)
        assert f.stat().st_size==meta["bytes"]
        assert "/".join(("TC1",*rel.parts[:-1]))==meta["condition"], rel
        with TdmsFile.open(f) as td:
            ch=td.groups()[0].channels()
            names=[c.properties["NI_ChannelName"] for c in ch]
            t=ch[0].properties["wf_start_time"]
            assert names==meta["names"] and all("1855C19" in n.upper() for n in names),f
            assert all(abs(len(c)*c.properties["wf_increment"]-meta["duration"])<1e-8 and
                       c.properties["wf_start_time"]==t for c in ch),f
            assert not td.file_status.incomplete_final_segment and not td.file_status.channel_statuses,f
        for old,archive in ((f,Path(meta["source"])),
                            (f.with_suffix(".tdms_index"),Path(meta["source"]).with_suffix(".tdms_index"))):
            assert old.is_file()
            rows.append(dict(old=str(old),new=str(DST/old.relative_to(SRC)),bytes=old.stat().st_size,
                             source_archive=str(archive),condition=meta["condition"]))
    assert len(rows)==len(list(f for f in SRC.rglob("*") if f.is_file()))==118
    print(f"Verified {len(local)} TDMS and {len(rows)-len(local)} indexes: {sum(r['bytes'] for r in rows)} bytes")
    if move:
        with OUT.open("x",encoding="utf-8-sig",newline="") as output:
            writer=csv.DictWriter(output,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        SRC.rename(DST)
        assert not SRC.exists() and all(Path(r["new"]).stat().st_size==r["bytes"] for r in rows)
        print(f"Moved to {DST}")


if __name__=="__main__":
    main()
