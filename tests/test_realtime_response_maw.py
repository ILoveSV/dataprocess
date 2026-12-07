import json
from pathlib import Path

import numpy as np
from nptdms import ChannelObject, TdmsWriter

from experiments.realtime_response.maw import MawQC, combine
from experiments.realtime_response.replay import replay_frames
from experiments.realtime_response.dashboard import ReplayJob


def test_maw_matches_original_samples_and_is_causal():
    rng=np.random.default_rng(3)
    x=rng.normal(size=(10,3,400))+np.arange(10)[:,None,None]*.1
    m,r=x.mean(-1),x.std(-1)
    expected=np.stack([x.mean((0,2)),x.transpose(1,0,2).reshape(3,-1).std(-1),r.std(0,ddof=1)],axis=-1)
    np.testing.assert_allclose(combine(m,r),expected)
    qc=MawQC()
    for i in range(100):
        qc.step(x[i%10],(i+1)/10,learn=True)
    qc.freeze()
    for i,v in enumerate(x):
        updated=qc.step(v,i/10+.1)
        if i<9:
            assert updated is None
    assert updated["state"]=="insufficient"  # only three calibrated ordinary channels


def test_maw_uncalibrated_then_detects_bias_without_masking_rail():
    x=np.tile(np.linspace(-.002,.002,400),(12,1))
    qc=MawQC()
    for i in range(50):
        qc.step(x,(i+1)/10,learn=True)
    qc.freeze()
    for i in range(10):
        out=qc.step(x+np.r_[np.ones(2)*.03,np.zeros(10)][:,None],i/10+.1)
    assert out["state"]=="deviation" and out["flagged"]==[1,2]
    assert out["valid_count"]==10
    large=x.copy()
    large[0,4]=10.
    qc.step(large,1.1)
    assert qc.qc[0]["flags"]==["near_rail"]
    ort=MawQC()
    for i in range(10):
        out=ort.step(x,i/10+.1)
    assert out["state"]=="uncalibrated" and out["channels"][0]["A_v"]>0


def test_tdms_replay_exports_no_reference_metrics(tmp_path:Path):
    f=tmp_path/"record.tdms"
    fs=400_000
    t=np.arange(fs*11//10)/fs
    properties={"wf_start_time":np.datetime64("2026-12-02T11:00"),"wf_start_offset":0.,
                "wf_increment":1/fs,"unit_string":"Volts"}
    with TdmsWriter(f) as out:
        for u in np.array_split(t,3):
            out.write_segment([ChannelObject("A",f"CH{i+1}",5+.004*np.sin(2*np.pi*(5600+i)*u),
                                             properties=properties) for i in range(4)])
    rows=list(replay_frames(f))
    json.dumps(rows,allow_nan=False)
    assert rows[0]["duration_s"]==1.1
    assert rows[1]["maw_channels"]==[]
    complete=[r for r in rows if r["record"]=="window"]
    assert len(complete)==11 and complete[9]["maw"]["state"]=="uncalibrated"
    assert complete[9]["spectral_status"]==["uncalibrated"]*4
    assert rows[-1]["replay_time_s"]==1.1


def test_episodes_and_qc_get_separate_status():
    j=ReplayJob(Path("test.tdms"),{},1)
    j.push_events([{"kind":"maw_deviation","status":"qc"}],[{"kind":"spectral_episode","status":"exploratory"}])
    assert [e["status"] for e in j.state()["events"]]==["qc","exploratory"]
