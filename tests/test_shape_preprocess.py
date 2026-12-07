import json

import numpy as np
import pytest
from nptdms import ChannelObject, TdmsWriter

from scripts.shape_preprocess import FS, WINDOW, main, read_cache, read_csv, read_tdms


def write_tdms(path, samples, *, start="2026-01-01T00:00:00.000000", split=None):
    if samples.ndim == 1:
        samples = samples[:, None]
    pieces = [samples] if split is None else [samples[:split], samples[split:]]
    with TdmsWriter(path) as writer:
        for x in pieces:
            writer.write_segment([
                ChannelObject("measure", f"CH{i+1}", x[:, i], properties={
                    "wf_start_time": np.datetime64(start, "us"),
                    "wf_start_offset": 0.0,
                    "wf_increment": 1 / FS,
                    "unit_string": "Volts",
                    "NI_ChannelName": f"cDAQ9188-1B5105DMod{i//4+1}/ai{i%4}",
                })
                for i in range(x.shape[1])
            ])


def test_tdms_csv_and_cache_agree(tmp_path):
    n = 2 * WINDOW + 23
    samples = np.column_stack((np.arange(n, dtype=float) / n, np.sin(np.arange(n))))
    samples[19997:20004, 0] = -1
    raw = tmp_path / "test.tdms"
    write_tdms(raw, samples, split=20000)
    expected = samples[:2*WINDOW].reshape(2, WINDOW, 2)
    direct = read_tdms(raw)
    np.testing.assert_allclose(direct.mean_mv, expected.mean(1)*1000)
    np.testing.assert_allclose(direct.rms_mv, expected.std(1)*1000)
    assert direct.qc[0]["longest_equal_points"] == 7

    full_csv = tmp_path / "full.csv"
    values = np.column_stack((np.round(np.arange(n)/FS, 9), samples))
    np.savetxt(full_csv, values, delimiter=",", header="time,channel1,channel2",
               comments="", fmt=["%.9f", "%.17g", "%.17g"])
    csv = read_csv(full_csv)
    np.testing.assert_allclose(csv.mean_mv, direct.mean_mv, rtol=0, atol=1e-10)
    np.testing.assert_allclose(csv.rms_mv, direct.rms_mv, rtol=0, atol=1e-10)
    assert csv.qc_status == "csv_only_raw_qc_not_verified"
    values[-1, 0] += 1/FS
    np.savetxt(full_csv, values, delimiter=",", header="time,channel1,channel2",
               comments="", fmt=["%.9f", "%.17g", "%.17g"])
    with pytest.raises(ValueError, match="continuous"):
        read_csv(full_csv)

    out = tmp_path / "gallery"
    assert main([str(raw), "--out", str(out), "--channels", "1"]) == 0
    assert list(out.glob("*.png")) and (out / "index.html").exists()
    report, = json.loads((out / "report.json").read_text("utf-8"))
    assert report["qc_status"] == "checked_raw"
    cache = read_cache(next(out.glob("*.npz")))
    np.testing.assert_array_equal(cache.mean_mv, direct.mean_mv)
    np.testing.assert_array_equal(cache.rms_mv, direct.rms_mv)
    assert cache.qc == direct.qc


def test_explicit_merge_requires_contiguous_volumes(tmp_path):
    volumes = tmp_path / "volumes"
    volumes.mkdir()
    x=np.arange(WINDOW*12,dtype=float).reshape(WINDOW,12)/1e6
    write_tdms(volumes / "record-1.tdms", x)
    write_tdms(volumes / "record-2.tdms", -x, start="2026-01-01T00:00:00.100000")
    out = tmp_path / "merged"
    args = [str(volumes), "--merge-volumes", "--channels", "1"]
    assert main([*args, "--out", str(out)]) == 0
    assert (out / "merged_full.csv").exists()
    report, = json.loads((out / "report.json").read_text("utf-8"))
    assert report["qc_status"] == "checked_raw_before_export"
    assert len(report["qc"]) == 24
    assert report["windows"] == 2
    write_tdms(volumes / "record-2.tdms", -x, start="2026-01-01T00:00:00.200000")
    bad = tmp_path / "gap"
    assert main([*args, "--out", str(bad)]) == 1
    assert not list(bad.glob("*.png"))
    report, = json.loads((bad / "report.json").read_text("utf-8"))
    assert "timing mismatch" in report["error"]


def test_legacy_tank_cache_preserves_variance_between_small_windows(tmp_path):
    p = tmp_path / "tank.npz"
    means = np.repeat([[1.,2.],[3.,6.],[5.,10.],[7.,14.]], 50, axis=0)
    rms = np.ones_like(means)
    np.savez(p, means=means, rms=rms, channels=np.array(["a","b"]), duration=.2)
    data = read_cache(p, "tank")
    np.testing.assert_array_equal(data.mean_mv, 1000*np.array([[2.,4.],[6.,12.]]))
    np.testing.assert_allclose(data.rms_mv, 1000*np.sqrt([[2.,5.],[2.,5.]]))
    assert not data.qc


def test_raw_integrity_failure_is_reported_without_plotting(tmp_path):
    raw = tmp_path / "bad.tdms"
    samples = np.arange(2*WINDOW+1,dtype=float)
    samples[-1] = np.nan
    write_tdms(raw, samples)
    out = tmp_path / "bad"
    assert main([str(raw), "--out", str(out)]) == 1
    report, = json.loads((out / "report.json").read_text("utf-8"))
    assert report["qc_status"] == "raw_preflight_failed"
    assert report["qc"][0]["nonfinite"] == 1
    assert not list(out.glob("*.png"))
