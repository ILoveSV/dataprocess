import numpy as np

from experiments.realtime_response.dashboard import ReplayJob
from experiments.realtime_response.time_trends import TimeTrends


def maw(end, value):
    return {"end_s":end,"channels":[{"M_v":value}]}


def test_fast_windows_end_on_10ms_grid_and_do_not_cross_gaps():
    calc=TimeTrends(1000,.1)
    x=np.repeat(np.arange(20,dtype=float),10)
    first=calc.step(x[None,:100],.1,None)["fast"][0]
    assert first[:2]==[[None,None],[None,.5]]
    assert first[-1]==[4.5,8.5]
    second=calc.step(x[None,100:],.2,None)["fast"][0]
    assert second[0]==[5.5,9.5]
    assert second[-1]==[14.5,18.5]
    gap=calc.step(x[None,:100],.4,None)["fast"][0]
    assert gap==first


def test_levels_keep_raw_minimum_separate_from_typical_voltage():
    calc=TimeTrends(1000,.1)
    x=np.full((2,100),5.)
    x[0,7:27]=-5.
    x[1,15]=np.nan
    result=calc.step(x,.1,None)
    assert result["levels"]==[[3.,5.,-5.,5.],[None]*4]
    assert result["fast"][1][-1]==[None,5.]


def test_ewma_reuses_maw_once_per_second_and_resets_on_missing_value():
    calc=TimeTrends(1000,.1)
    x=np.full((1,100),5.)
    assert calc.step(x,1.,maw(1.,5.))["ewma"]==[[5.,5.]]
    for i in range(11,20):
        assert calc.step(x,i/10,maw(1.,5.))["ewma"] is None
    value=calc.step(x,2.,maw(2.,6.))["ewma"][0]
    np.testing.assert_allclose(value,[6.,6.-np.exp(-1/3)])
    for i in range(21,40):
        calc.step(x,i/10,maw(3.,None) if i>=30 else maw(2.,6.))
    assert calc.step(x,4.,maw(4.,7.))["ewma"]==[[7.,7.]]


def test_time_view_only_returns_selected_channels_and_new_rows():
    job=ReplayJob(None,{},1.)
    job.time_rows.extend([(1,.1,{"levels":[[1.],[2.]]}),(2,.2,{"levels":[[3.],[4.]]})])
    job.serial=2
    job.frames.extend([{"seq":1},{"seq":2}])
    assert job.state()["time_view"] is None
    row=job.state(time_request=("levels",(1,0),1))["time_view"]
    assert row=={"mode":"levels","channels":(1,0),"seq":2,"series":[[[.2,[4.]]],[[.2,[3.]]]]}
