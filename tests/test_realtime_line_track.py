from base64 import b64decode

import numpy as np
from scipy.fft import rfft

from experiments.realtime_response.band_envelope import POWER_SCALE, SIZE, TAPER
from experiments.realtime_response.line_track import LineTrack


def spectrum(*tones):
    t=np.arange(SIZE)/400000
    x=sum((a*np.sin(2*np.pi*f*t) for f,a in tones),start=np.zeros(SIZE))
    return abs(rfft(x*TAPER))**2*POWER_SCALE


def test_line_outside_is_tracked_and_true_gain_remains_visible():
    view=LineTrack(74500,74750,32)
    for i,f in enumerate(np.linspace(74511,74477,20),1):
        view.append(i/10,spectrum((f,.001)))
    view.append(2.1,spectrum((74477,.0015)))
    snap=view.snapshot(0.)
    assert snap["rows"][0][4]=="locked"
    assert snap["rows"][19][4]=="outside"
    assert snap["rows"][19][2]<30
    np.testing.assert_allclose([row[3] for row in snap["rows"][:20]],1000/np.sqrt(2),atol=.3)
    assert abs(snap["rows"][20][3]-1500/np.sqrt(2))<.3
    heat=snap["heat"]
    assert len(b64decode(heat["data"]))==heat["width"]*heat["height"]


def test_loss_and_competing_peaks_do_not_restart_on_different_line():
    view=LineTrack(74500,74750,32)
    view.append(.1,spectrum((74510,.001),(74560,.001)))
    assert view.rows[-1][1:5]==(None,1000.,None,"ambiguous")
    view.append(.2,spectrum((74510,.001)))
    view.append(.3,None)
    view.append(.4,spectrum((74600,.01)))
    assert [r[4] for r in view.rows]==["ambiguous","locked","lost","lost"]
    assert view.rows[-1][3] is None
