import sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from narrowband_transfer_extract import SpectrumAccumulator,FS
from tank_narrowband_search import excursion
from tank_tc2_reference import coefficient


def test_half_second_aggregation_keeps_voltage_power():
    a=SpectrumAccumulator(average=5)
    t=np.arange(FS)/FS
    a.push(.002*np.sin(2*np.pi*1000*t))
    assert len(a.spectra)==2
    np.testing.assert_allclose(np.sum(a.spectra,axis=1)*10,2e-6,rtol=1e-6)


def test_excursion_rejects_linear_drift_but_keeps_local_change():
    t=np.arange(32)*.5+.25
    x=2+.3*t
    np.testing.assert_allclose(excursion(x[:,None]),0,atol=1e-12)
    x[(t>=4)&(t<7)]+=3
    assert excursion(x[:,None])[0]>1
    altered=x.copy();altered[24:]+=1e6
    np.testing.assert_allclose(excursion(x[:,None]),excursion(altered[:,None]))


def test_reference_regression_recovers_state_change_not_linear_drift():
    t=np.arange(32)*.5+.25
    q=((t>=4)&(t<13)).astype(float)
    x=(7+.3*t+2.5*q)[:,None,None]
    np.testing.assert_allclose(coefficient(x,4,13),2.5,atol=1e-12)
