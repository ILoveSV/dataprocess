import sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from tank_wavelet_array import haar_edges, causal_haar, best_pair


def test_haar_constant_and_boundary():
    z=haar_edges(np.ones((20,2)),3)
    assert np.isnan(z[:3]).all() and np.isnan(z[-3:]).all()
    np.testing.assert_allclose(z[3:-3],0)


def test_step_pair_not_tied_to_nominal_times():
    x=np.zeros(40);x[8:24]=4
    z=haar_edges(x,2)
    strength,on,off=best_pair(np.arange(41)*.5,z)
    assert (strength,on,off)==(4,4,12)


def test_causal_features_do_not_see_future():
    x=np.arange(40,dtype=float)[:,None];y=x.copy();y[21:]=1000
    a=causal_haar(x,4);b=causal_haar(y,4)
    np.testing.assert_allclose(a[:21],b[:21],equal_nan=True)
    assert np.isnan(a[:7]).all()
    np.testing.assert_allclose(a[7:],4)
