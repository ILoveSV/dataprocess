"""Exercise the TDMS follow path against a paced, full-rate synthetic writer."""
from argparse import ArgumentParser
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep

import numpy as np
from nptdms import ChannelObject, TdmsWriter

from experiments.realtime_response.replay import replay_frames


def benchmark(path,seconds):
    dt=.1
    fs=400_000
    n=40_000
    count=round(seconds/dt)
    ref_seconds=8
    published={}
    observed={}
    events=[]
    errors=[]
    cancel=Event()
    writer_open=Event()
    writer_done=Event()
    props={"wf_start_time":np.datetime64("2026-12-03T12:00"),"wf_increment":1/fs,
           "wf_start_offset":0.,"unit_string":"Volts"}
    fs_hz=np.arange(5600,6800,100)
    tt=np.arange(n)/fs
    base=np.ascontiguousarray(5+.004*np.sin(2*np.pi*fs_hz[:,None]*tt))

    def publish():
        try:
            with path.open("xb",buffering=0) as stream, TdmsWriter(stream) as writer:
                writer_open.set()
                origin=monotonic()
                for i in range(count):
                    if cancel.wait(max(0,origin+(i+1)*dt-monotonic())):
                        return
                    y=base
                    if i in (108,111,114):
                        y=base.copy()
                        y[:5,8000:8040]+=.145
                    writer.write_segment([ChannelObject("Array",f"CH{c+1:02d}",x,properties=props)
                                          for c,x in enumerate(y)])
                    stream.flush()
                    published[i+1]=monotonic()
                # Leave it open so the assertion checks detection before writer close.
                cancel.wait(10)
        except BaseException as e:
            errors.append(e)
        finally:
            writer_done.set()

    def consume():
        try:
            with closing(replay_frames(path,follow=True,cancelled=cancel.is_set,
                                        background_prefix=ref_seconds,live_idle_timeout=8)) as source:
                for frame in source:
                    if frame["record"]!="window":
                        continue
                    i=round(frame["end_s"]/dt)
                    assert i not in observed
                    observed[i]=monotonic()
                    events.extend(e for e in frame["events"] if e["kind"] in
                                  ("synchronous_transient","pulse_activity_start"))
        except InterruptedError:
            if not cancel.is_set():
                errors.append(RuntimeError("Unexpected interruption"))
        except BaseException as e:
            errors.append(e)

    w=Thread(target=publish,daemon=True)
    r=Thread(target=consume,daemon=True)
    w.start()
    try:
        if not writer_open.wait(3):
            raise RuntimeError("Test writer did not open")
        r.start()
        deadline=monotonic()+seconds+9
        while len(observed)<count-round(ref_seconds/dt)-1 and monotonic()<deadline and not errors:
            sleep(.02)
        if errors:
            raise RuntimeError("Synthetic follow failed") from errors[0]
        expected=list(range(round(ref_seconds/dt)+1,count))
        assert list(observed)==expected,dict(expected=len(expected),actual=len(observed))
        assert not writer_done.is_set()
        expected_activity=[x for x in events if x["kind"]=="pulse_activity_start"]
        assert expected_activity and sum(x["kind"]=="synchronous_transient" for x in events)==3,events
        steady=[i for i in expected if i>=90]
        lag=np.array([observed[i]-published[i] for i in steady])
        return dict(simulated=True,channels=12,sample_rate=fs,payload_MB_per_s=12*8*fs/1e6,
                    nominal_window_s=dt,run_seconds=seconds,reference_seconds=ref_seconds,
                    expected_scored_windows=len(expected),actual_scored_windows=len(observed),
                    held_final_windows=1,detected_before_writer_close=True,events=events,
                    observer_lag_from_same_block_visible_s=dict(median=float(np.median(lag)),
                                                               p95=float(np.quantile(lag,.95)),max=float(lag.max())),
                    terminal_backlog_s=float(observed[count-1]-published[count]))
    finally:
        cancel.set()
        w.join(3)
        if r.ident:
            r.join(3)
        if w.is_alive() or r.is_alive():
            raise RuntimeError("Benchmark worker did not stop")


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--seconds",type=int,choices=range(14,31),default=16)
    p.add_argument("--json-output",type=Path)
    a=p.parse_args()
    with TemporaryDirectory(prefix="syncdaq_synthetic_") as d:
        summary=benchmark(Path(d)/"paced.tdms",a.seconds)
    text=json.dumps(summary,indent=2,allow_nan=False)+"\n"
    if a.json_output:
        with a.json_output.open("x",encoding="utf8") as f:
            f.write(text)
    print(text,end="")
