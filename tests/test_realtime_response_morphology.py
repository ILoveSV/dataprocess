import numpy as np

from experiments.realtime_response.detector import Config
from experiments.realtime_response.morphology import Morphology


def setup_case():
    cfg=Config()
    detector=Morphology(cfg)
    rng=np.random.default_rng(17)
    def noise():
        return 5+rng.normal(0,.002,(4,round(cfg.fs*cfg.window_s)))
    return detector,noise


def test_repeated_dips_and_simultaneous_pulse_coexist():
    d,noise=setup_case()
    for _ in range(15):
        d.learn(noise())
    d.freeze()
    x=noise()
    x[:3,402:420]-=5
    x[0,4000:4018]-=4
    _,events=d.step(x,.1)
    assert [r["kind"] for r in events]==["synchronous_transient","repeated_voltage_dips"]
    assert events[0]["channels"]==[1,2,3] and events[1]["channel"]==1


def test_uncalibrated_and_unknown_deviation():
    d,noise=setup_case()
    assert d.step(noise(),.1)[0]["unknown"]=="uncalibrated"
    for _ in range(15):
        d.learn(noise())
    d.freeze()
    for i in range(1,6):
        x=noise()
        x[1]+=.04
        _,events=d.step(x,i*.1)
        if i<5:
            assert not events
    assert events[0]["kind"]=="unknown_deviation" and events[0]["channel"]==2


def test_persistent_deviation_explained_by_a_known_branch():
    d,noise=setup_case()
    for _ in range(15):
        d.learn(noise())
    d.freeze()
    for i in range(1,7):
        x=noise()
        x[1]+=.04
        _,events=d.step(x,i*.1,explained=(2,))
        assert not events


def test_train_requires_three_distinct_clusters():
    d,noise=setup_case()
    for _ in range(15):
        d.learn(noise())
    d.freeze()
    for i in range(1,4):
        x=noise()
        x[:3,8000:8012]-=4
        _,events=d.step(x,i*.1)
        assert any(r["kind"]=="synchronous_train" for r in events)==(i==3)
