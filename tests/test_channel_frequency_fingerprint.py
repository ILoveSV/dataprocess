import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from channel_frequency_fingerprint import aligned, anonymous


def test_named_alignment_uses_median_and_preserves_channel_ids():
    ref=pd.Series({1:5000.,2:7000.,3:8000.})
    q=pd.Series({3:7920.,1:4950.,2:6940.})
    s,err=aligned(q,ref)
    assert s==.99
    np.testing.assert_allclose(err.loc[[1,3]],0)
    assert err.loc[2]>0


def test_anonymous_scale_and_permutation():
    ref=np.array([5000.,7000.,8000.,9325.])
    permutation=np.array([2,0,3,1])
    s,i,j=anonymous(.988*ref[permutation],ref)
    np.testing.assert_allclose(s,.988)
    np.testing.assert_array_equal(j,permutation[i])


def test_anonymous_match_with_missing_channel():
    ref=np.array([5000.,6100.,7800.,9000.,9950.])
    subset=np.array([3,1,0,4])
    s,i,j=anonymous(1.025*ref[subset],ref)
    np.testing.assert_allclose(s,1.025)
    np.testing.assert_array_equal(j,subset[i])
