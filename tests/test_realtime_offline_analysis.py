from time import monotonic, sleep

import numpy as np
from nptdms import ChannelObject, TdmsWriter
import pytest

from experiments.realtime_response import offline_analysis as offline


@pytest.fixture
def drifting_record(tmp_path):
    t=np.arange(40_000)/400_000
    tone=lambda f,rms: 5+np.sqrt(2)*rms*1e-6*np.sin(2*np.pi*f*t)
    props=dict(wf_start_time=np.datetime64("2026-11-12T10:00"),wf_increment=1/400_000,
               wf_start_offset=0.,unit_string="Volts")
    path=tmp_path/"analysis.tdms"
    with TdmsWriter(path) as writer:
        for i in range(7):
            writer.write_segment([ChannelObject("A","CH1",tone(74530 if i<3 else 74470,700),properties=props),
                                  ChannelObject("A","CH2",tone(12600,55),properties=props)])
    return path


def inspect(job,start,end,bands,channel=0):
    return job.inspect(dict(start=start,end=end,channel=channel,overview=True,
                            bands=[dict(channel=c,low_hz=lo,high_hz=hi) for c,lo,hi in bands]))


def test_whole_record_overview_and_exact_band_cache(drifting_record):
    job=offline.OfflineJob(drifting_record,1)
    job.run()
    assert job.state()["status"]=="ready"
    assert job.state()["duration_s"]==.7
    bands=[(0,74500,74750),(0,74400,74600),(1,12500,12750)]
    result=inspect(job,.1,.7,bands)
    assert len(result["overview"])==7
    assert result["overview"][0][0]==.1
    assert result["overview"][-1][0]==.7
    fixed=result["bands"][0]["points"]
    assert fixed[0]==[.2,700.]
    assert fixed[-1]==[.7,0.]
    assert result["bands"][2]["q"]==[55.,55.,55.]

    timeout=monotonic()+8
    while result["bands"][1]["status"]=="loading" and monotonic()<timeout:
        sleep(.02)
        result=inspect(job,.1,.7,bands)
    assert result["bands"][1]["q"]==[700.,700.,700.]
    np.testing.assert_allclose(job.exact[bands[1]],np.full(7,700e-6))
    earlier=inspect(job,0,.2,bands,1)
    assert earlier["overview"][-1]==[.7,55.]
    assert earlier["bands"][1]["points"]==[[.1,700.],[.2,700.]]


def test_combined_windows_keep_final_part_and_power_weight(drifting_record,monkeypatch):
    monkeypatch.setattr(offline,"MAX_CACHE_BYTES",4*2*offline.BIN_COUNT*2)
    job=offline.OfflineJob(drifting_record,2)
    job.run()
    assert job.state()["status"]=="ready"
    assert job.state()["step_s"]==.4
    result=inspect(job,0,.7,[(0,74500,74750)])
    assert result["overview"]==[[.4,700.],[.7,700.]]
    assert result["bands"][0]["points"][-1]==[.7,0.]
    density=result["psd"][74500//offline.GRID]
    assert density==pytest.approx(10*np.log10((700e-6)**2*3/7/250),abs=.01)


def test_spectrum_moves_across_record_and_preserves_fft_bins_when_zoomed(drifting_record):
    job=offline.OfflineJob(drifting_record,3)
    job.run()
    bounds=dict(channel=0,low_hz=74200,high_hz=74800)
    a=job.spectrum(dict(bounds,time=.2))
    b=job.spectrum(dict(bounds,time=.7))
    assert a["interval"]==[.1,.2] and b["interval"]==[.6,.7]
    assert a["step_hz"]==b["step_hz"]==10
    assert [max(r["points"],key=lambda p:p[1])[0] for r in (a,b)]==[74530,74470]
    whole=job.spectrum(dict(channel=0,low_hz=0,high_hz=200000,time=.7))
    assert len(whole["points"])<=1400
    assert max(whole["points"],key=lambda p:p[1])[0]==74470
    assert len(job.frames)==2
