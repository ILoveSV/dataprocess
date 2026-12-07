"""Build a reproducible source deployment archive without research data."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/"experiments/realtime_response"
CORE=("band_backfill.py","band_view.py","band_voltage.py","band_envelope.py","comb_backend.py","dashboard.py","detector.py","episodes.py","live_tdms.py","maw.py",
      "morphology.py","pump.py","replay.py","field_requirements.txt","syncdaq_probe.ps1","verify_syncdaq.py")


def inputs():
    for path in [*(BASE/n for n in CORE),*(p for p in (BASE/"dashboard_web").glob("*") if p.is_file()),
                 ROOT/"analysis/realtime_response_v02/pump_tc2_20261111.json"]:
        yield path.relative_to(ROOT).as_posix(),path.read_bytes()
    yield "FIELD_SETUP.md",(BASE/"FIELD_SETUP.md").read_bytes()
    yield "bench_syncdaq_follow.py",(ROOT/"scripts/bench_syncdaq_follow.py").read_bytes()
    archive,=(ROOT/"otherprompts").glob("TC2*.zip")
    with ZipFile(archive) as z:
        member,=[n for n in z.namelist() if n.endswith("/process_one_file.py")]
        yield "experiments/realtime_response/comb_v2_payload.py",z.read(member)


def archive(out):
    rows=sorted(inputs())
    manifest={name:sha256(data).hexdigest() for name,data in rows}
    rows.append(("SHA256.json",json.dumps(manifest,indent=2).encode()))
    with ZipFile(out,"x",compression=ZIP_DEFLATED) as z:
        for name,data in rows:
            entry=ZipInfo(name,date_time=(2026,12,3,0,0,0))
            z.writestr(entry,data,compress_type=ZIP_DEFLATED)
    print(out)
    print(f"{len(rows)} files, {out.stat().st_size} bytes, SHA256 {sha256(out.read_bytes()).hexdigest()}")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,default=ROOT/"deliverables/syncdaq_monitor_field_20261203.zip")
    archive(p.parse_args().output)
