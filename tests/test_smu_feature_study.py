import sys
from pathlib import Path

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from smu_feature_study import time_bins, max_run, local_filters, permutation_entropy
from smu_local_projection import project_windows, pulse_holdout
from smu_response_validation import harmonic_model


def test_true_time_bins_do_not_compress_gaps():
    t=np.array([0,.01,.02,.21,.22,.23,.31])
    centers,mean,rms,n=time_bins(t,np.array([1.,2.,3.,7.,8.,9.,0.]),.1)
    np.testing.assert_allclose(centers,[.05,.15,.25])
    np.testing.assert_allclose(mean[[0,2]],[2,8])
    assert np.isnan(mean[1])
    assert n.tolist()==[3,0,3]


def test_local_projection_preserves_dc_rejects_harmonic():
    t=np.arange(0,4,.01283)
    x=3+2*np.sin(2*np.pi*50*t)+.7*np.cos(2*np.pi*50*t)
    _,offset,amp,rms,_=project_windows(t,x)
    np.testing.assert_allclose(offset,3,atol=1e-11)
    np.testing.assert_allclose(amp,np.hypot(2,.7),atol=1e-11)
    assert rms.max()<1e-11


def test_projection_is_not_using_future_windows():
    t=np.arange(0,4,.01283); x=np.sin(2*np.pi*50*t)
    original=project_windows(t,x)
    x[t>=2]+=100
    altered=project_windows(t,x)
    for a,b in zip(original[1:4],altered[1:4]):
        np.testing.assert_allclose(a[:20],b[:20],atol=1e-10)


def test_harmonic_model_retains_negative_event():
    t=np.arange(0,10,.01283)
    x=.4+2*np.sin(2*np.pi*50.01*t)-5*np.exp(-((t-4)/.1)**2)
    r,fit=harmonic_model(t,x)
    assert abs(fit['fitted_hz']-50.01)<.005
    assert r.min() < -4
    assert abs(np.median(r)-.4)<.05


def test_repeat_length_and_gap_safe_entropy():
    assert max_run(np.array([1,1,2,3,3,3,3]))==4
    assert np.isnan(permutation_entropy(np.array([1,2,np.nan,3,4,np.nan,5,6])))


def test_pulse_holdout_handles_one_missing_calibration_peak():
    t=np.arange(.05,90,.1); x=np.zeros(len(t))
    for at in (4.05,14.15,34.35,44.45,54.55,64.65,74.75,84.85):
        x[np.argmin(abs(t-at))]=-1
    summary,rows=pulse_holdout(t,x)
    assert summary['training_skipped_cycles']==1
    assert abs(summary['period_from_first3_s']-10.1)<.01
    assert summary['matched']==summary['n_test']==5
