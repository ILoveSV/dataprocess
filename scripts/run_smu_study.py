"""Single entry for the frozen 2026-11-24 SMU study and sea-specimen supplement."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import time

BASE=Path(__file__).resolve().parents[1]
OUT=BASE/"analysis/smu_comprehensive_20261124"
STAGES=("smu_feature_study","smu_response_validation","smu_local_projection",
        "smu_injection_validation","smu_causal_replay","smu_final_checks",
        "haishi_20261124","build_smu_study_index")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regenerate-gallery",action="store_true")
    parser.add_argument("--stages",nargs="+",choices=STAGES,default=STAGES)
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    runs=[]
    for stage in args.stages:
        script=BASE/"scripts"/(stage+".py")
        command=[sys.executable,"-X","utf8",str(script)]
        if stage=="smu_feature_study" and not args.regenerate_gallery: command.append("--no-gallery")
        started=time.perf_counter()
        subprocess.run(command,cwd=BASE,check=True)
        runs.append(dict(stage=stage,seconds=round(time.perf_counter()-started,3),
                         script_sha256=hashlib.sha256(script.read_bytes()).hexdigest(),command=command))
        print("Completed",stage,flush=True)
    test_command=[sys.executable,"-m","pytest","tests/test_smu_feature_study.py","tests/test_shape_preprocess.py","-q"]
    subprocess.run(test_command,cwd=BASE,check=True)
    manifest=dict(study_date="2026-11-24",python=sys.version,stages=runs,
        packages={name:importlib.metadata.version(name) for name in ("numpy","scipy","pandas","scikit-learn","matplotlib","npTDMS")},
        tests=dict(command=test_command,status="passed"),
        code_review_note="Raw sources read only; new outputs only. Historical multichannel conclusions referenced, not all raw historical TDMS reread.",
        methodological_changes=["50 Hz diagnostic motivated by raw-time spectral scan; not physical-source attribution",
            "preserve Repeat block gaps rather than checking global Point increments",
            "local 0.1 s harmonic projection checked against whole-record fit and raw metrics",
            "pulse timing uses nominal10s to allow missed calibration cycles; no end-of-record partial scoring",
            "plateau descriptions use matched8/9/10s horizons and log piecewise SSE",
            "no formal post-selection significance claimed"])
    (OUT/"run_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")


if __name__=="__main__": main()
