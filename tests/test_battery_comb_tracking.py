import sys
from pathlib import Path

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from battery_comb_tracking import FS, track
from battery_comb_report import step_fit


def test_off_grid_frequency_amplitude_and_relative_phase():
    f=5732.391
    phase=.47
    rel=-.81
    t=np.arange(FS//2)/FS
    x=5+.0014*np.cos(2*np.pi*f*t+phase)+.0008*np.cos(2*np.pi*3*f*t+3*phase+rel)
    _,freq,c=track(x,5733,[1,3])
    np.testing.assert_allclose(freq,np.tile([f,3*f],(len(freq),1)),atol=1e-5)
    np.testing.assert_allclose(abs(c),np.tile([.0014,.0008],(len(c),1)),atol=2e-10)
    np.testing.assert_allclose(np.angle(c[:,1]),rel,atol=1e-5)


def test_edge_step_separates_offset_from_linear_drift():
    t=np.arange(-2,2,.2)
    x=np.column_stack((5+3*t+4*(t>0),2-.3*t))
    np.testing.assert_allclose(step_fit(t,x,0),[4,0],atol=1e-12)
