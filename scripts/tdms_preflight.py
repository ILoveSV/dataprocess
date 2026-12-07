"""Read-only preflight to run before analyzing TDMS waveforms."""
import argparse
import csv
from pathlib import Path

import numpy as np
from nptdms import TdmsFile


def scan(path, *, on_chunk=None):
    with TdmsFile.open(path) as td:
        groups = td.groups()
        channels = {c.path: c for g in groups for c in g.channels()}
        states = {key: [0, 0, True, None, 0, 0] for key in channels}
        props = [tuple(c.properties.get(k) for k in
                       ("wf_increment", "wf_start_time", "wf_start_offset"))
                 for c in channels.values()]
        dt, start, offset = props[0] if props else (None, None, None)
        time_ok = bool(len(groups) == 1 and dt is not None and np.isfinite(dt) and dt >= 1e-9
                       and start is not None and not np.isnat(start) and offset == 0
                       and all(p == props[0] for p in props)
                       and len({len(c) for c in channels.values()}) == 1)
        for block in td.data_chunks():
            for group in groups:
                for c in group.channels():
                    part = block[group.name][c.name]
                    x = part[:]
                    if not len(x):
                        continue
                    count, bad, contiguous, last, tail, longest = states[c.path]
                    finite = np.isfinite(x)
                    cuts = np.flatnonzero((x[1:] != x[:-1]) | ~finite[1:] | ~finite[:-1]) + 1
                    lengths = np.diff(np.r_[0, cuts, len(x)])
                    if finite[0] and last == x[0] and part.offset == count:
                        lengths[0] += tail
                    longest = max(longest, int(lengths[finite[np.r_[0, cuts]]].max(initial=0)))
                    states[c.path] = [count+len(x), bad+int((~finite).sum()),
                                      contiguous and part.offset == count,
                                      x[-1], int(lengths[-1]) if finite[-1] else 0, longest]
                    if on_chunk is not None:
                        on_chunk(c.path, x)
        status = td.file_status
        closed = not status.incomplete_final_segment and not status.channel_statuses
        for key,c in channels.items():
            count,bad,contiguous,_,_,longest = states[key]
            yield dict(file=str(path), channel=c.properties.get("NI_ChannelName", c.name),
                       integrity_ok=bool(closed and contiguous and count==len(c) and count and not bad),
                       time_compatible=time_ok, samples=count, nonfinite=bad,
                       longest_equal_points=longest,
                       longest_equal_us=longest*dt*1e6 if time_ok else None, error="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    paths = sorted({p for x in args.inputs for p in (x.rglob("*.tdms") if x.is_dir() else [x])})
    if not paths:
        parser.error("No TDMS files found")
    fields = ("file","channel","integrity_ok","time_compatible","samples","nonfinite",
              "longest_equal_points","longest_equal_us","error")
    with args.out.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for path in paths:
            try:
                rows = list(scan(path))
                if not rows:
                    raise ValueError("No channels")
                writer.writerows(rows)
            except (OSError, ValueError, RuntimeError, EOFError, KeyError) as exc:
                writer.writerow(dict(file=str(path),integrity_ok=False,error=str(exc)))


if __name__ == "__main__":
    main()
