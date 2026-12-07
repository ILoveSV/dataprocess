import numpy as np
import pytest

from experiments.realtime_response.band_envelope import POWER_SCALE, SIZE, TAPER
from experiments.realtime_response.band_view import BandView, MAX_PANES, REFERENCE, selection


def test_band_view_tracks_each_channel_and_backfills_reference_and_coarse():
    view=BandView(length=3)
    p=np.zeros((2,20001))
    p[0,623]=4e-12
    p[1,800]=49e-12
    coarse=np.zeros((2,798))
    coarse[0,23:25]=[9e-12,16e-12]
    coarse[1,31]=25e-12
    target=[{"rms_uv":2.5},{"rms_uv":4.1}]
    active={(0,"candidate_band_gain",23):{"band_hz":(6000.,6500.),"candidate_db":6.7},
            (0,"candidate_band_gain",24):{"band_hz":(6000.,6500.),"candidate_db":6.7},
            (1,"candidate_band_loss",31):{"band_hz":(8000.,8250.),"candidate_db":-8.}}
    view.append(.1,p,np.array([True,True]),coarse,target,active)
    fitted=view.configure([(0,6000,6500),(1,*REFERENCE),(0,6210,6250),(1,8000,8010)])
    assert fitted["series"]==[[[.1,5.]],[[.1,4.1]],[],[]]
    assert fitted["candidates"][0]==[dict(low_hz=6000,high_hz=6500,db=6.7)]
    view.append(.2,p,np.array([True,True]),coarse,target,active)
    assert view.snapshot()["series"][2:]==[[[.2,2.]],[[.2,7.]]]
    view.append(.3,p,np.array([True,False]),coarse,[target[0],None],active)
    assert view.snapshot()["series"][3][-1]==[.3,None]
    assert view.configure([(0,6210,6250)])["series"]==[[[.2,2.],[.3,2.]]]


def test_record_variation_options_do_not_require_a_background_or_rule_hit():
    view=BandView()
    p=np.zeros((2,20001))
    for k in range(1,61):
        powers=np.full((2,798),1e-10)
        powers[0,23]*=1 if k<=30 else 4
        powers[1,31]*=1 if k<=30 else 10
        view.append(k/10,p,np.array([True,True]),powers,[None,None],{})
    state=view.snapshot()
    assert state["candidates"]=={}
    assert state["variations"]=={0:[dict(low_hz=6000,high_hz=6250,db=6.)],
                                 1:[dict(low_hz=8000,high_hz=8250,db=10.)]}


def test_reference_can_win_when_diluted_by_a_strong_neighbor_in_the_coarse_band():
    view=BandView()
    p=np.zeros((1,20001))
    for k in range(1,61):
        powers=np.full((1,798),1e-8)
        rms=4. if k<=30 else 10.
        powers[0,167]+=rms**2*1e-12
        view.append(k/10,p,np.array([True]),powers,[{"rms_uv":rms}],{})
    assert view.snapshot()["variations"][0][0]==dict(low_hz=42200,high_hz=42260,db=8.)
    assert view.snapshot()["reference_hits"]=={}
    view.append(6.1,p,np.array([True]),powers,[{"rms_uv":10.}],
                {(0,"isolated_band_gain",-1):dict(target_db=7.4,band_hz=REFERENCE)})
    assert view.snapshot()["reference_hits"]=={0:7.4}


@pytest.mark.parametrize("lo,hi",[(1,50),(0,250),(300,300),(199900,200010),(500.5,550),(600,590)])
def test_band_selection_rejects_invalid_bounds(lo,hi):
    with pytest.raises(ValueError):
        selection({"bands":[dict(channel=0,low_hz=lo,high_hz=hi)]})


def test_twelve_independent_bands_can_share_one_channel():
    raw=[dict(channel=0,low_hz=1000+i*1000,high_hz=1250+i*1000) for i in range(MAX_PANES)]
    keys=selection({"bands":raw})
    assert len(keys)==12 and selection({"bands":[raw[0],raw[0]]})==[keys[0]]
    with pytest.raises(ValueError,match="12"):
        selection({"bands":raw+[raw[0]]})
    view=BandView(length=5)
    view.configure(keys)
    t=np.arange(SIZE)/400000
    x=.005*np.sin(2*np.pi*1100*t)+.001*np.sin(2*np.pi*12100*t)
    power=abs(np.fft.rfft((x-x.mean())*TAPER))**2*POWER_SCALE
    for end in (.1,.2):
        view.append(end,power[None,:],np.array([True]),np.zeros((1,798)),[None],{},x[None,:])
    traces=view.snapshot("fast")
    assert len(traces["series"])==12 and all(len(rows)==5 for rows in traces["series"])
    np.testing.assert_allclose([traces["series"][i][-2][1] for i in (0,11)],np.array([5000,1000])/np.sqrt(2),rtol=1e-6)
    assert all(len(rows)==2 for rows in traces["voltage"])
