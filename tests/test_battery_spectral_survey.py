import sys
from pathlib import Path

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from battery_spectral_survey import thin_peak, welch_blocks


def test_peak_envelope_keeps_maximum():
    f=np.arange(1001,dtype=float)
    y=np.zeros(1001)
    y[599]=100
    ff,yy=thin_peak(f,y,bins=100)
    assert yy.max()==100
    assert ff[yy.argmax()]==599
    assert ff[-1]>=990


def test_welch_power_and_epochs():
    import battery_spectral_survey as m
    old=m.FS
    try:
        m.FS=1000
        x=2+.003*np.sin(2*np.pi*123*np.arange(9000)/m.FS)
        p,epochs,counts,track=welch_blocks(x,1)
        assert np.argmax(p)==123
        assert (track==123).all()
        np.testing.assert_allclose(p.sum(),.003**2/2,rtol=1e-10)
        np.testing.assert_allclose(np.average(epochs,axis=0,weights=counts),p,atol=1e-20)
    finally:
        m.FS=old
