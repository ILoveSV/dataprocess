"""Single entry; raw extraction is resumable, derived steps use verified caches."""
import argparse
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cached',action='store_true')
    args=parser.parse_args()
    steps=['tank_narrowband_search','tank_single_candidates','tank_low_voltage_candidates',
           'tank_tc2_reference','tank_narrowband_report']
    if not args.cached:steps.insert(0,'tank_narrowband_extract')
    for step in steps:
        subprocess.run([sys.executable,'-X','utf8',str(Path(__file__).with_name(f'{step}.py'))],check=True)


if __name__=='__main__':main()
