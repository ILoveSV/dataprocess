import numpy as np

from experiments.realtime_response.band_view import BandView, HISTORY_WINDOWS, REFERENCE
from experiments.realtime_response.band_voltage import BandVoltage


def test_signed_band_voltage_carries_state_and_returns_full_rate_tail():
    track=BandVoltage(*REFERENCE,length=3)
    fs=track.fs
    for i in range(4):
        t=i*.1+np.arange(fs//10)/fs
        x=5.+.002*np.sin(2*np.pi*42230*t)+.03*np.sin(2*np.pi*43000*t)
        track.append((i+1)/10,x)
    assert len(track.overview())==3
    assert track.detail(.1) is None
    assert track.detail(.4)["step_ms"]==.0025
    assert len(track.detail(.4)["values_uv"])==800
    u=np.array(track.detail(.4)["values_uv"])
    assert 1900<-u.min()<2100 and 1900<u.max()<2100
    track.append(.5,np.full(fs//10,np.nan))
    assert track.detail(.5) is None
    assert track.overview()[-1]==[.5,None,None]


def test_history_exceeds_the_largest_view():
    view=BandView()
    assert HISTORY_WINDOWS==2400
    p=np.zeros((1,20001))
    for i in range(1301):
        view.append((i+1)/10,p,np.array([True]),np.ones((1,4)),[{"rms_uv":1}],{})
    trace,=view.configure([(0,*REFERENCE)])["series"]
    assert trace[0][0]==.1 and trace[-1][0]==130.1
