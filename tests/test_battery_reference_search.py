import sys
from pathlib import Path

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from battery_reference_spectra import cross_coherence
from battery_reference_search import detrend, phase_coefficient, ridge_predict


def test_cross_coherence_common_signal_and_independent_noise():
    rng=np.random.default_rng(12)
    z=rng.normal(size=(12,1000,5))+1j*rng.normal(size=(12,1000,5))
    z[0]=2*z[7]
    p=np.mean(abs(z)**2,axis=1)
    c=np.mean(z*z[7:8].conj(),axis=1)
    coh=cross_coherence(p,c)
    np.testing.assert_allclose(coh[[0,7]],1,atol=1e-12)
    assert coh[1:7].mean()<.01


def test_detrend_removes_linear_only():
    t=np.arange(100)/5
    x=np.column_stack((4+2*t, -3+.4*t))
    np.testing.assert_allclose(detrend(t,x),0,atol=1e-12)


def test_phase_alignment_for_both_starting_polarities():
    t=np.arange(.1,10,.2)
    x=(4+2*t+.003*np.cos(2*np.pi*t/10+.4))[:,None]
    z=phase_coefficient(t,x,0,5,10,-1)
    np.testing.assert_allclose(z,.003*np.exp(.4j),atol=1e-12)
    np.testing.assert_allclose(phase_coefficient(t,x,0,5,10,1),-z,atol=1e-12)


def test_held_file_ridge_does_not_use_test_labels():
    y=np.tile([-1,1],20)
    train=[dict(x=np.column_stack((y,np.arange(40)*0)),y=y)]
    test=dict(x=np.column_stack((y,np.zeros(40))),y=y)
    score,=ridge_predict(train,[test],[0,1])
    np.testing.assert_array_equal(np.sign(score),y)
    reversed_score,=ridge_predict(train,[dict(test,y=-y)],[0,1])
    np.testing.assert_array_equal(score,reversed_score)
