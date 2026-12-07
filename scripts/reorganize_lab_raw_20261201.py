"""Plan, preserve, and apply the 2026-12-01 same-volume Lab migration."""
import argparse
from collections import Counter
from pathlib import Path
import csv
import hashlib
import json
import re

LAB = Path("D:/Lab")
RAW = LAB/"raw"
AUDIT = LAB/"verification"/"raw_reorg_20261201"
SEA = RAW/"水塔实验"/"海试样件_电池标定"
TANK = RAW/"水塔实验"/"透明器件_水桶测试"
RESULTS = LAB/"results"/"raw整理迁出_20261201"
B20 = SEA/"2026-11-20_正面侧面"
B24 = SEA/"2026-11-24_电压对照"
B25 = SEA/"2026-11-25_角度距离对照"
B30 = SEA/"2026-11-30_全角度扫描"


def destination(rel):
    if rel.name.startswith("~$"):
        return RAW/rel, "office_lock_untouched"
    group, sub, *rest = rel.parts
    tail = Path(*rest)
    if group == "海试样件":
        if sub == "TC2-电池电源标定":
            return B20/"阵列"/"TC2"/tail, "array"
        if sub == "403测试-距离1.63m":
            if rest[0] == "TC2-电池电源标定":
                return B20/"阵列"/"TC2"/Path(*rest[1:]), "duplicate_candidate"
            if rest[0] == "单通道":
                if rest[1] == "haishi":
                    rest = rest[2:]
                else:
                    rest = rest[1:]
                return B24/"源表"/"TC1"/Path(*rest), "source_meter"
            if any(p.startswith("处理后数据") for p in rest[:-1]):
                return RESULTS/"海试样件_电池标定"/B24.name/tail, "derived"
            assert rest[0] in ("TC1","TC2"), rel
            return B24/"阵列"/tail, "array"
        if sub == "右前方":
            assert rest[0] == "TC2", rel
            return B25/"阵列"/"TC2_右前方"/Path(*rest[1:]), "array"
        if sub in ("TC1-11.30","海试TC2-16V-测试件右上角"):
            device = "TC1_左前方" if sub == "TC1-11.30" else "TC2_右上角"
            if rest[0] == "左前方":
                rest = rest[1:]
            return B30/"阵列"/device/Path(*rest), "array"
        if sub == "单通道16V海试":
            return B30/"源表"/"TC1"/tail, "source_meter"
    elif group == "透明器件":
        if sub == "水桶单通道测试数据":
            return TANK/"源表"/"TC1"/tail, "source_meter"
        if sub == "图片":
            return TANK/"布置照片"/tail, "documentation"
        if sub.startswith("20261109"):
            return (TANK/"阵列"/"2026-11-09"/"TC2"/sub/"空白背景"/tail,
                    "duplicate_candidate")
        if sub == "水桶多通道测试数据":
            if any(p.startswith("处理后数据") for p in rest[:-1]):
                return RESULTS/"透明器件_水桶测试"/tail, "derived"
            if len(rest)>3 and rest[:3] == ["TC2","加盐TC2","单通道"]:
                return TANK/"源表"/"TC1"/"历史附档_原加盐TC2目录"/Path(*rest[3:]),"source_meter"
            if rel.suffix in (".tdms",".tdms_index"):
                d = re.match(r"(20\d{2})(\d{2})(\d{2})",rel.name)
                assert d and rest[0] in ("TC1","TC2"), rel
                return TANK/"阵列"/"-".join(d.groups())/tail, "array"
            return TANK/"原始归档与日志"/tail, "ancillary"
    elif group == "sjq" and sub == "放电":
        return RAW/"SJQ"/"2026-11-24_放电"/tail, "array"
    raise ValueError(f"Unmapped: {rel}")


def inside(path, root):
    return path.resolve().is_relative_to(root.resolve())


def write_table(path, rows):
    with path.open("x",encoding="utf-8-sig",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def plan():
    entries=sorted(RAW.rglob("*"),key=lambda p:str(p).casefold())
    dirs=[p for p in entries if p.is_dir()]
    files=[p for p in entries if p.is_file()]
    assert files and all(inside(p,RAW) and not p.is_symlink() for p in entries)
    rows=[]
    for p in files:
        rel=p.relative_to(RAW)
        dest, kind=destination(rel)
        assert inside(dest,LAB) and dest.name == p.name
        if kind=="duplicate_candidate":
            main_dest=dest
            dest=AUDIT/"候选副本保留"/rel
        else:
            main_dest=None
        stat=p.stat()
        rows.append(dict(old=str(p),new=str(dest),bytes=stat.st_size,mtime_ns=stat.st_mtime_ns,
                         category=kind,detector="TC1" if kind=="source_meter" else "",
                         primary_path=str(main_dest) if main_dest else ""))
    assert len({r["new"].casefold() for r in rows})==len(rows)
    primary={r["new"].casefold():r for r in rows if r["category"]!="duplicate_candidate"}
    for r in rows:
        if r["category"]!="office_lock_untouched":
            assert not Path(r["new"]).exists(),r["new"]
        if r["primary_path"]:
            assert r["primary_path"].casefold() in primary,r
    return entries,dirs,rows


def apply():
    assert not AUDIT.exists(), AUDIT
    entries,dirs,rows=plan()
    AUDIT.mkdir(parents=True)
    tree="D:/Lab/raw/\n"+"".join(
        f"{'  '*(len(p.relative_to(RAW).parts)-1)}{p.name}{'/' if p.is_dir() else ''}\n" for p in entries)
    (AUDIT/"before_tree.txt").write_text(tree,encoding="utf-8-sig")
    write_table(AUDIT/"path_map.csv",rows)
    with (AUDIT/"moves.jsonl").open("x",encoding="utf8") as journal:
        for r in rows:
            if r["category"]=="office_lock_untouched":
                continue
            src,dst=Path(r["old"]),Path(r["new"])
            assert inside(src,RAW) and inside(dst,LAB) and not dst.exists()
            assert (src.stat().st_size,src.stat().st_mtime_ns)==(r["bytes"],r["mtime_ns"])
            dst.parent.mkdir(parents=True,exist_ok=True)
            src.rename(dst)
            journal.write(json.dumps(dict(old=str(src),new=str(dst)),ensure_ascii=False)+"\n")
            journal.flush()
    for r in rows:
        if r["category"]=="office_lock_untouched":
            continue
        assert not Path(r["old"]).exists() and Path(r["new"]).stat().st_size==r["bytes"],r
    for d in sorted(dirs,key=lambda p:len(p.parts),reverse=True):
        if inside(d,RAW) and not any(d.iterdir()):
            d.rmdir()
    after=sorted(p.relative_to(RAW).as_posix()+("/" if p.is_dir() else "") for p in RAW.rglob("*"))
    (AUDIT/"after_tree.txt").write_text("\n".join(after)+"\n",encoding="utf-8-sig")
    print("Applied",len(rows),Counter(r["category"] for r in rows),sum(r["bytes"] for r in rows))


def check_duplicates():
    with (AUDIT/"path_map.csv").open(encoding="utf-8-sig",newline="") as f:
        rows=list(csv.DictReader(f))
    pairs=[]
    for r in rows:
        if not r["primary_path"]:
            continue
        p,q=Path(r["new"]),Path(r["primary_path"])
        def digest(path):
            with path.open("rb") as data:
                return hashlib.file_digest(data,"sha256").hexdigest()
        a,b=digest(p),digest(q)
        pairs.append(dict(candidate=str(p),primary=str(q),candidate_sha256=a,primary_sha256=b,identical=a==b))
    write_table(AUDIT/"duplicate_sha256.csv",pairs)
    print(Counter((Path(r["candidate"]).suffix,r["identical"]) for r in pairs))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["plan","apply","verify_duplicates"])
    args=p.parse_args()
    if args.action=="plan":
        _,dirs,rows=plan()
        print(len(dirs),"directories",len(rows),"files",Counter(r["category"] for r in rows))
    elif args.action=="apply":
        apply()
    else:
        check_duplicates()
