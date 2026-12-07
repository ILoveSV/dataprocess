import sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from tank_timed_search import state_effect


def test_state_effect_requires_change_from_both_ends():
    t=np.arange(30)*.5+.25
    x=np.zeros((30,2));x[(t>=5)&(t<12),0]=3;x[:,1]=t
    np.testing.assert_allclose(state_effect(t,x),[3,0])
    for shift in (-1,1):np.testing.assert_allclose(state_effect(t,x,shift),[3,0])


def test_state_effect_keeps_negative_response():
    t=np.arange(30)*.5+.25;x=np.zeros((30,1));x[(t>=5)&(t<12)]=-2
    np.testing.assert_allclose(state_effect(t,x),[-2])
