import numpy as np
from nptdms import ChannelObject, TdmsWriter

from experiments.realtime_response.band_backfill import backfill


def test_rebuild_past_band_at_original_timestamps_without_future(tmp_path):
    path=tmp_path/"historical.tdms"
    t=np.arange(3*40000)/400000
    x=5.+.002*np.sin(2*np.pi*88600*t)
    with TdmsWriter(path) as td:
        for raw in np.split(x,3):
            td.write_segment([ChannelObject("Array","CH02",raw)])
    key=(0,88500,88750)
    track,voltage=backfill(path,[key],2,3,("CH02",),100,lambda:False)[key]
    assert [round(at,3) for at,_ in track.slow]==[.2,.3]
    assert len(track.fast)==8 and track.fast[-1][0]==.3
    assert track.fast[-1][1]>1000
    assert len(voltage.detail(.2)["values_uv"])==800
    assert voltage.detail(.4) is None
    quiet=(0,5000,5250)
    both=backfill(path,[key,quiet],2,3,("CH02",),100,lambda:False)
    np.testing.assert_allclose(both[key][0].fast,track.fast)
    assert both[key][0].track.snapshot(0)["rows"]==track.track.snapshot(0)["rows"]
    assert all(row[4]=="locked" for row in track.track.snapshot(0)["rows"])
    assert both[quiet][0].fast[-1][1]<.001
    assert backfill(path,[key],1,3,("CH02",),100,lambda:True)=={}
