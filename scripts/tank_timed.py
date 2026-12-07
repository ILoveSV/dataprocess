"""Reproduce the timed tank extension from existing caches and selected raw records."""
import subprocess
import sys
from pathlib import Path

if __name__=='__main__':
    for module in ['tank_timed_search','tank_raw_coherence','tank_timed_array','tank_timed_finish']:
        subprocess.run([sys.executable,'-X','utf8',str(Path(__file__).with_name(module+'.py'))],check=True)
