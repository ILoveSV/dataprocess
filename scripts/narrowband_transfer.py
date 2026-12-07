"""Single entry for the dated pump/electrochemical transfer study."""
import argparse
import subprocess
import sys
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-only",action="store_true",help="Render existing results only")
    parser.add_argument("--cached",action="store_true",help="Recompute derived results from completed spectral caches")
    args=parser.parse_args()
    steps=["report"] if args.report_only else (["pump","electro","drift","report"] if args.cached else ["extract","legacy","pump","electro","drift","report"])
    for step in steps:
        script=Path(__file__).with_name(f"narrowband_transfer_{step}.py")
        subprocess.run([sys.executable,"-X","utf8",str(script)],check=True)


if __name__=="__main__":
    main()
