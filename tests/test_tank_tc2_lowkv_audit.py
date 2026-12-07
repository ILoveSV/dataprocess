import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from tank_tc2_lowkv_audit import fit_weights, levels, reference, background_limit
from tank_tc2_reference import coefficient


def test_weights_match_existing_drift_adjusted_regression():
    rng = np.random.default_rng(73)
    x = rng.normal(size=(34, 3, 4))
    np.testing.assert_allclose(np.einsum('t,tcf->cf', fit_weights(34, 4.1, 12.3), x),
                               coefficient(x, 4.1, 12.3), atol=1e-12)


def test_local_reference_and_levels():
    t = np.arange(170)*.1+.05
    x = np.where((t >= 4) & (t < 13), .2, .8)
    a, b, down, up = reference(x)
    np.testing.assert_allclose([a, b, down, up], [4, 13, -.6, .6])
    np.testing.assert_allclose(levels(t, x, a, b), [.8, .2, .8])


def test_linear_drift_is_not_a_state():
    t = np.arange(34)*.5+.25
    assert abs(fit_weights(34, 4, 13)@(1+3*t)) < 1e-12


def test_missing_control_channel_does_not_define_a_threshold():
    np.testing.assert_allclose(background_limit([[.2, np.nan, .01], [.3, np.nan, .02]]),
                               [.3, np.inf, .1])

