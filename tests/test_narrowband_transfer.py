import sys
from pathlib import Path

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from narrowband_transfer_extract import SpectrumAccumulator,FS
from narrowband_transfer_pump import labels
from narrowband_transfer_electro import templates
from narrowband_transfer_drift import fold_frequency,follow_ridge


def test_psd_voltage_units_and_chunk_invariance():
    t=np.arange(FS)/FS
    x=.007+.002*np.sin(2*np.pi*1000*t)
    a,b=SpectrumAccumulator(),SpectrumAccumulator()
    a.push(x)
    for block in np.array_split(x,37):
        b.push(block)
    np.testing.assert_array_equal(a.spectra,b.spectra)
    np.testing.assert_allclose(np.sum(a.spectra[0])*10,.002**2/2,rtol=1e-6)
    np.testing.assert_allclose(a.means,.007,atol=1e-12)
    np.testing.assert_allclose(a.variances,.002**2/2,rtol=1e-9)


def test_pump_nominal_transition_windows():
    starts=np.array([0,10,15,20,25,30,40,45,50,55,65,70,80,90,100,115,120])
    y,_=labels("4m1","20261112",starts,125,guard=0)
    expected=["STOP","STOP","UNKNOWN","UNKNOWN","RUN50","RUN50","RUN50",
              "UNKNOWN","UNKNOWN","STOP","STOP","UNKNOWN","RUN50","UNKNOWN",
              "RUN30","UNKNOWN","UNKNOWN"]
    np.testing.assert_array_equal(y,expected)
    repeat,_=labels("3-2","20261111",np.array([5,35,65,95]),120,guard=2)
    np.testing.assert_array_equal(repeat,["STOP","RUN50","STOP","RUN50"])


def test_unknown_time_templates_do_not_retain_constant_or_linear_trend():
    t=np.arange(131)+.5
    q,info=templates(t,131.09,60)
    assert len(info)==78
    np.testing.assert_allclose(q@np.ones(len(t)),0,atol=1e-12)
    np.testing.assert_allclose(q@(t-t.mean()),0,atol=1e-11)
    np.testing.assert_allclose(np.linalg.norm(q,axis=1),1,atol=1e-12)


def test_fixed_band_burst_can_be_constant_amplitude_chirp():
    f=np.arange(300)
    centers=np.linspace(70,130,101)
    p=np.exp(-.5*((f[None,:]-centers[:,None])/.65)**2)
    p/=p.sum(1)[:,None]
    ridge,tracked=follow_ridge(p,100)
    fixed=p[:,97:104].sum(1)*10
    assert fixed.max()>100*max(fixed[0],1e-30)
    assert np.ptp(tracked)/np.mean(tracked)<1e-4
    np.testing.assert_allclose(ridge,centers*10,atol=.1)


def test_folded_harmonic_frequency():
    np.testing.assert_allclose(fold_frequency(np.array([0,4000,199000,256400,400000])),
                               [0,4000,199000,143600,0])
