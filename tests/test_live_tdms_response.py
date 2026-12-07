from itertools import islice
import json
from threading import Thread
from time import monotonic, sleep

import numpy as np
from nptdms import ChannelObject, TdmsWriter
import pytest

from experiments.realtime_response import dashboard
from experiments.realtime_response import live_tdms
from experiments.realtime_response.dashboard import ReplayJob, discover_record, options
from experiments.realtime_response.live_tdms import IncrementalSegments, LEAD, OPEN_SEGMENT, live_windows, shared_read
from experiments.realtime_response.replay import Config, windows
from experiments.realtime_response.verify_syncdaq import capture, compare, utc


def segment_bounds(path):
    result=[]
    with path.open("rb") as f:
        at=0
        while h:=f.read(LEAD.size):
            _,_,_,size,_=LEAD.unpack(h)
            end=at+LEAD.size+size
            result.append((at,end))
            at=end
            f.seek(at)
    return result


def writer(path,samples,parts):
    cfg=Config()
    props={"wf_start_time":np.datetime64("2026-12-02T12:00"),"wf_increment":1/cfg.fs,
           "wf_start_offset":0.,"unit_string":"Volts"}
    start=0
    with TdmsWriter(path) as td:
        for n in parts:
            td.write_segment([ChannelObject("A",f"CH{i+1}",v[start:start+n],properties=props)
                              for i,v in enumerate(samples)])
            start+=n


def test_complete_segments_match_normal_reader(tmp_path):
    p=tmp_path/"full.tdms"
    x=np.random.default_rng(17).normal(size=(4,220000))
    writer(p,x,[38000,44000,36000,42000,60000])
    a,b=live_windows(p,Config(),finalized=True),windows(p,Config())
    assert next(a)==next(b)
    aa,bb=list(a),list(b)
    assert [t for t,_ in aa]==[.1,.2,.3,.4,.5]
    np.testing.assert_array_equal(np.hstack([v for _,v in aa]),np.hstack([v for _,v in bb]))


def test_partial_and_open_tails_do_not_publish_or_duplicate(tmp_path):
    complete=tmp_path/"source.tdms"
    writer(complete,np.zeros((4,120000)),[40000]*3)
    bits=complete.read_bytes()
    a,b,c=segment_bounds(complete)
    p=tmp_path/"growing.tdms"
    p.write_bytes(bits[:b[0]+12])
    with shared_read(p) as f, p.open("r+b",buffering=0) as w:
        reader=IncrementalSegments(f,Config().fs)
        assert reader.read_segment() is None
        w.seek(b[0])
        tag,mask,ver,size,meta=LEAD.unpack(bits[b[0]:b[0]+LEAD.size])
        w.write(LEAD.pack(tag,mask,ver,OPEN_SEGMENT,meta))
        w.write(bits[b[0]+LEAD.size:b[1]-100])
        seg,paths=reader.read_segment()
        assert sum(s.shape[1] for s in reader.matrices(seg,paths))==40000
        assert reader.read_segment() is None
        w.seek(b[1]-100)
        w.write(bits[b[1]-100:c[0]+LEAD.size])
        assert reader.read_segment() is None
        w.seek(b[0])
        w.write(LEAD.pack(tag,mask,ver,size,meta))
        seg,paths=reader.read_segment()
        assert sum(s.shape[1] for s in reader.matrices(seg,paths))==40000
        assert reader.read_segment() is None
        assert reader.samples==80000


def test_preallocated_next_header_is_retried_without_skipping_samples(tmp_path):
    original=tmp_path/"closed.tdms"
    parts=[40000]*3
    x=np.arange(4*sum(parts),dtype=np.float64).reshape(4,-1)
    writer(original,x,parts)
    bits=original.read_bytes()
    a,b,c=segment_bounds(original)
    growing=tmp_path/"growing.tdms"
    growing.write_bytes(bits[:a[1]]+bytes(LEAD.size))
    with shared_read(growing) as f,growing.open("r+b",buffering=0) as w:
        reader=IncrementalSegments(f,Config().fs)
        assert reader.read_segment() is None
        assert reader.reason=="header_being_written"
        assert reader.offset==reader.samples==0
        w.seek(b[0])
        w.write(bits[b[0]:c[0]+LEAD.size])
        for i in range(2):
            seg,paths=reader.read_segment()
            block,=reader.matrices(seg,paths)
            np.testing.assert_array_equal(block,x[:,40000*i:40000*(i+1)])
        assert reader.samples==80000


def test_invalid_next_header_fails_if_persistent_and_in_finalized_input(tmp_path,monkeypatch):
    path=tmp_path/"bad_header.tdms"
    writer(path,np.zeros((4,40000)),[40000])
    bad_offset=path.stat().st_size
    with path.open("ab") as f:
        f.write(bytes(LEAD.size))
    with shared_read(path) as f:
        reader=IncrementalSegments(f,Config().fs)
        t=[0.]
        monkeypatch.setattr(live_tdms,"monotonic",lambda:t[0])
        assert reader.read_segment() is None
        with pytest.raises(ValueError,match=f"字节 {bad_offset}.*ToC"):
            reader.read_segment(finalized=True)
        t[0]=live_tdms.HEADER_WRITE_GRACE_S+.1
        with pytest.raises(ValueError,match=f"字节 {bad_offset}.*ToC"):
            reader.read_segment()
        assert reader.offset==reader.samples==0


def wait_for(predicate):
    stop=monotonic()+10
    while not predicate():
        assert monotonic()<stop,"Condition did not arrive"
        sleep(.025)


def test_whole_background_uses_all_complete_windows_and_reports_progress(tmp_path):
    target,ref=tmp_path/"target.tdms",tmp_path/"reference.tdms"
    fs=Config().fs
    x=.003*np.sin(2*np.pi*1200*np.arange(6*fs+25)/fs)
    writer(ref,np.stack([x+5]),[fs]*6+[25])
    writer(target,np.stack([x[:fs]+5]),[fs])
    args=dict(input=str(target),mode="file",background=str(ref),referenceFull=True,referenceSeconds=1.5)
    path,cfg,speed=options(args)
    assert cfg["reference_limit"] is None
    seen=[]
    from experiments.realtime_response.replay import replay_frames
    rows=list(replay_frames(path,**cfg,reference_progress=lambda t,end:seen.append((t,end))))
    ref_row=next(r for r in rows if r["record"]=="reference")
    assert ref_row["seconds"]==6 and ref_row["channel_count"]==1
    assert seen[0][0]==0 and seen[-1][0]==6 and seen[-1][1]>6
    args["referenceFull"]=False
    assert options(args)[1]["reference_limit"]==1.5


def test_restart_rebuilds_causal_state_before_first_displayed_window(tmp_path):
    p=tmp_path/"restart.tdms"
    fs=Config().fs
    t=np.arange(round(5.9*fs))/fs
    voltage=np.tile(5+.004*np.sin(2*np.pi*42230*t),(3,1))
    for at in (5.05,5.15,5.25):
        voltage[:,round(at*fs):round(at*fs)+60]+=.17
    writer(p,voltage,[fs//10]*59)
    band=(0,42200,42260)
    jobs=[]
    for anchor in (0.,5.7):
        job=ReplayJob(p,{"background_prefix":5.},16,restart_at=anchor)
        job.band_view.configure([band]);job.worker.start();jobs.append(job)
        try:
            wait_for(lambda:job.status in ("done","error"))
            assert job.status=="done",job.error
        finally:
            job.act({"op":"stop"});job.worker.join(3)
    whole,seek=jobs
    assert [f["end_s"] for f in seek.frames]==[5.7,5.8,5.9]
    assert [f["pulse_active"] for f in seek.frames]==[True,True,True]
    drop_seq=lambda f:{k:v for k,v in f.items() if k!="seq"}
    assert list(map(drop_seq,seek.frames))==list(map(drop_seq,list(whole.frames)[-3:]))
    assert whole.band_view.snapshot("slow",5.7)["series"]==seek.band_view.snapshot("slow",5.7)["series"]
    for mode in ("fast","levels"):
        a=whole.state(time_request=(mode,(0,2),whole.serial-seek.serial))["time_view"]["series"]
        b=seek.state(time_request=(mode,(0,2),0))["time_view"]["series"]
        assert a==b
    assert all(e["confirmed_s"]>=5.7 for e in seek.events)


def test_blank_capture_path_is_only_allowed_for_live_auto_selection(tmp_path):
    assert options({"follow":True,"input":""},tmp_path)[0] is None
    with pytest.raises(ValueError,match="TDMS"):
        options({"follow":False,"input":""},tmp_path)
    with pytest.raises(ValueError,match="找不到实时采集目录"):
        options({"follow":True,"input":""},tmp_path/"missing")


def test_discovery_waits_through_stale_and_multiple_files(tmp_path,monkeypatch):
    stale,a,b,ref=(tmp_path/n for n in ("new-looking.tdms","a.tdms","b.tdms","ref.tdms"))
    stale.write_bytes(b"completed")
    for p in (a,b,ref):
        p.touch()
    statuses=[]
    increments=iter([(a,b,ref),(a,ref),(a,ref)])

    def write_next(_):
        for p in next(increments):
            with p.open("ab") as f:
                f.write(b"data")

    monkeypatch.setattr(dashboard,"sleep",write_next)
    assert discover_record(tmp_path,cancelled=lambda:False,status=statuses.append,exclude=ref)==a
    assert statuses==["waiting_for_recording","multiple_recordings","waiting_for_recording"]


def test_pending_auto_job_can_be_stopped(tmp_path):
    job=ReplayJob(None,{"follow":True},1,live_dir=tmp_path)
    job.worker.start()
    try:
        wait_for(lambda:job.state()["source"] is not None)
        assert job.state()["status"]=="searching"
    finally:
        job.act({"op":"stop"})
        job.worker.join(2)
    assert job.status=="stopped"


def test_live_auto_job_detects_growth_with_writer_still_open(tmp_path):
    live=tmp_path/"capture.tdms"
    src=tmp_path/"stale.tdms"
    x=np.zeros((4,240000))
    writer(src,x,[40000]*6)
    bounds=segment_bounds(src)
    job=ReplayJob(None,{"follow":True},1,live_dir=tmp_path)
    job.worker.start()
    try:
        with src.open("rb") as f,live.open("xb",buffering=0) as out:
            for start,end in bounds:
                out.write(f.read(end-start))
                sleep(.40)
            wait_for(lambda:job.serial>=5 or job.error)
            assert job.state()["input_path"]==str(live)
            assert not job.error and not out.closed
    finally:
        job.act({"op":"stop"})
        job.worker.join(3)


def test_live_detection_emits_before_writer_closes_and_stops_cleanly(tmp_path):
    real=tmp_path/"input.tdms"
    grows=tmp_path/"running.tdms"
    fs=Config().fs
    t=np.arange(round(5.8*fs))/fs
    x=np.tile(5+.004*np.sin(2*np.pi*6000*t),(4,1))
    x[:,round(5.145*fs):round(5.16*fs)]+=.17
    writer(real,x,[fs]*5+[fs//10]*8)
    bounds=segment_bounds(real)
    with real.open("rb") as data,grows.open("wb",buffering=0) as acquisition:
        acquisition.write(data.read(bounds[4][1]))
        job=ReplayJob(grows,{"follow":True,"background_prefix":5.},1)
        job.worker.start()
        try:
            wait_for(lambda:job.source_state is not None and job.source_state["state"]=="waiting")
            assert job.serial==0
            acquisition.write(data.read(bounds[9][1]-bounds[4][1]))
            wait_for(lambda:job.serial>=4 or job.error)
            assert not job.error
            s=job.state()
            assert s["follow"] and s["reference"]["maw_channels"]==[1,2,3,4]
            assert job.worker.is_alive() and not acquisition.closed
            assert [f["end_s"] for f in s["frames"]]==[5.1,5.2,5.3,5.4]
            assert any(e["kind"]=="synchronous_transient" for e in s["events"])
            wait_for(lambda:job.source_state["state"]=="waiting")
            assert job.serial==4
            levels=job.state(time_request=("levels",(0,),0))["time_view"]["series"][0]
            assert [t for t,_ in levels]==[5.1,5.2,5.3,5.4]
            assert levels[1][1][3]>5.17
            fast=job.state(time_request=("fast",(0,),3))["time_view"]["series"][0]
            assert len(fast)==1 and fast[0][0]==5.4 and len(fast[0][1])==10
        finally:
            job.act({"op":"stop"})
            job.worker.join(3)
    assert job.status=="stopped"


def test_field_journal_proves_growth_while_writer_is_open_and_compares_replay(tmp_path):
    original, recording, log = (tmp_path/n for n in ("source.tdms", "live.tdms", "audit.jsonl"))
    fs=Config().fs
    t=np.arange(round(5.6*fs))/fs
    x=np.tile(5+.004*np.sin(2*np.pi*6000*t),(4,1))
    x[:,round(5.145*fs):round(5.16*fs)]+=.17
    writer(original,x,[fs]*5+[fs//10]*6)
    bounds=segment_bounds(original)

    def logged():
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text().splitlines() if line.endswith("}")]

    observer=Thread(target=capture,args=(recording,log,2.,{"background_prefix":5.}))
    with original.open("rb") as data, recording.open("xb",buffering=0) as out:
        out.write(data.read(bounds[5][1]))
        observer.start()
        try:
            wait_for(lambda:any(r["kind"]=="source" and r["state"]=="waiting" and r["readable_through_s"]==5.
                                for r in logged()))
            out.write(data.read(bounds[-1][1]-bounds[5][1]))
            wait_for(lambda:any(r["kind"]=="window" and r["end_s"]==5.5 for r in logged()))
            active=utc()
            assert not out.closed
        finally:
            observer.join(4)
    assert not observer.is_alive()
    info=compare(recording,log,active)
    assert info["live_windows"]==info["matching_windows"]==5
    assert info["offline_only_windows"]==1
    assert info["readable_after_catchup_updates"]>=2
    assert info["readable_after_catchup_span_s"]>0
    assert info["rule_matches_after_catchup_before_active_marker"]["synchronous_transient"]==1
    assert compare(recording,log)["rule_matches_before_active_marker"]=={}
