from dataclasses import replace

import numpy as np

from experiments.realtime_response.detector import SpectralChange


def setup_case():
    d=SpectralChange()
    t=np.arange(d.size)/d.cfg.fs
    rng=np.random.default_rng(9)

    def block(frequency=42230,amp=1e-4):
        return (amp*np.sin(2*np.pi*frequency*t)+rng.normal(0,3e-5,d.size))[None,:]
    return d,block


def test_gain_and_confirmation_without_future():
    d,block=setup_case()
    d.calibrate(block() for _ in range(20))
    assert d.step(block(amp=4e-4),.1)[1]==[]
    assert d.step(block(amp=4e-4),.2)[1]==[]
    candidate=d.last_target[0]
    assert candidate["window_kind"]=="isolated_band_gain"
    assert candidate["gain_db"]>=4 and candidate["line_excess_db"]>=6
    assert candidate["gain_db"]-candidate["neighbor_db"]>=3
    events=d.step(block(amp=4e-4),.3)[1]
    exact=[r for r in events if r["kind"]=="isolated_band_gain"]
    assert len(exact)==1 and exact[0]["confirmed_s"]==.3
    assert exact[0]["target_db"]==d.last_target[0]["gain_db"]
    assert exact[0]["neighbor_db"]==d.last_target[0]["neighbor_db"]
    assert d.step(block(amp=4e-4),.4)[1]==[]


def test_drift_not_gain():
    d,block=setup_case()
    d.calibrate(block(42170) for _ in range(20))
    for end in (.1,.2,.3):
        _,events=d.step(block(),end)
    assert any(x["kind"]=="peak_drift" for x in events)
    assert not any(x["kind"]=="isolated_band_gain" for x in events)


def test_unknown_band_and_artifact_breaks_persistence():
    d,block=setup_case()
    assert d.step(block(),.1)==(["uncalibrated"],[])
    d.calibrate(block() for _ in range(20))
    t=np.arange(d.size)/d.cfg.fs
    def changed():
        return block()+.0005*np.sin(2*np.pi*7600*t)
    d.step(changed(),.1)
    bad=changed()
    bad[0,20]=-5
    assert d.step(bad,.2)==(["artifact_or_flat"],[])
    assert d.last_target[0]["rms_uv"]>0
    assert d.last_target[0]["gain_db"] is None
    assert d.last_target[0].get("neighbor_db") is None
    assert d.step(changed(),.3)[1]==[]
    assert d.step(changed(),.4)[1]==[]
    assert any(x["kind"]=="candidate_band_gain" and x["status"]=="exploratory"
               and x["band_hz"][0]<=7600<x["band_hz"][1]
               for x in d.step(changed(),.5)[1])


def test_only_nonfinite_voltage_omits_rms_from_display():
    d,block=setup_case()
    raw=np.repeat(block(),3,axis=0)
    raw[1]=.25
    raw[2,0]=np.nan
    status,_=d.step(raw,.1)
    assert status==["uncalibrated","artifact_or_flat","artifact_or_flat"]
    assert d.last_target[0]["rms_uv"]>0
    assert d.last_target[1]["rms_uv"]==0
    assert d.last_target[2] is None


def test_line_with_changing_neighbors_is_not_isolated():
    d,block=setup_case()
    d.calibrate(block() for _ in range(20))
    t=np.arange(d.size)/d.cfg.fs
    rng=np.random.default_rng(11)
    side=(rng.normal(size=21)+1j*rng.normal(size=21))
    local=np.exp(2j*np.pi*np.arange(42310,42511,10)[:,None]*t)
    x=3e-6*(side@local).real
    for end in (.1,.2,.3):
        _,events=d.step(block(amp=.002)+x,end)
    assert any(e["kind"]=="line_and_neighbors_gain" for e in events)
    assert not any(e["kind"]=="isolated_band_gain" for e in events)


def test_known_profile_does_not_erase_other_channel_evidence():
    d,block=setup_case()
    d=SpectralChange(replace(d.cfg,ch6_profile=True))
    d.calibrate(np.repeat(block(),6,axis=0) for _ in range(20))
    for end in (.1,.2,.3):
        _,events=d.step(np.repeat(block(amp=.0005),6,axis=0),end)
    assert [r["channel"] for r in events if r["kind"]=="profile_ch6_42k"]==[6]
    assert len([r for r in events if r["kind"]=="isolated_band_gain"])==6
