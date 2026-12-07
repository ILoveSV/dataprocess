"""Build a portable copy of the midterm signal-analysis handoff."""

import ast
from hashlib import file_digest
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deliverables/signal_analysis_handoff_20261127"
SLIDES = ROOT.parents[1] / "汇报ppt/26.11.27汇报_中期.pptx"
BATTERY = "analysis/battery_20261120"
EVIDENCE = """
analysis/background_reliability
analysis/pump_nov_background_repeatability
analysis/background_maw_identity_20261126
analysis/background_period_inventory
analysis/channel_frequency_fingerprint_20261125
analysis/device_frequency_specificity_20261125
analysis/intrinsic_waveform_fingerprint
analysis/background_state_full_spectrum_20261126
analysis/background_drift_channel_identity_20261126
analysis/highband_drift_root_cause_20261126
analysis/pump_onoff_evidence_20261126
analysis/pump_run_moments_energy_20261126
analysis/pump_fullband_rms_20261126
analysis/pump_ordinary_band_rms_20261126
analysis/vfd_carrier_narrowband_rms_20261127
analysis/battery_20261120
analysis/battery_20261120/ch8_triggered_stack
analysis/battery_20261120/comb_tracking
analysis/battery_20261120/reference_search
analysis/battery_narrowband_realtime_report_20261126
analysis/battery_haishi_20261125
analysis/smu_comprehensive_20261124
analysis/smu_comprehensive_20261124/haishi_multichannel
analysis/tank_tc2_lowkv_audit_20261127
analysis/tank_timed_20261125
analysis/tank_wavelet_array_20261125
analysis/seawater_tank_20261126
analysis/sjq_signal_audit_20261125
analysis/narrowband_transfer_20261124
analysis/narrowband_transfer_20261124/pump
analysis/narrowband_transfer_20261124/electro
analysis/receiver_response_model_20261127
experiments/20260731
experiments/20260806
experiments/20261111_pump
experiments/20261112_pump
experiments/202611_tank_e
""".split()
ENTRIES = set("""
build_lab_metadata_catalog tdms_preflight shape_preprocess channel_quality
plot_intrinsic_period_comparison pump_nov_background_repeatability other_background_repeatability
audit_background_maw_identity background_period_inventory channel_frequency_fingerprint
device_frequency_specificity audit_intrinsic_waveform_fingerprint background_state_spectra
analyze_background_state audit_drift_channel_identity investigate_highband_drift
analyze_20260731_tdms analyze_20260806_experiment plot_20260806_vfd_narrowband_rms
extract_20261111_pump analyze_20261111_pump analyze_20261112_pump coherence_20261111_pump
carrier_20261111_pump pump_fullband_rms_scan pump_ordinary_band_rms pump_run_moments_energy
pump_onoff_evidence_audit plot_pump_ch8_six_panel plot_pump_ch8_switch_alignment
narrowband_transfer narrowband_transfer_legacy narrowband_transfer_report narrowband_transfer_drift
narrowband_transfer_electro narrowband_transfer_pump battery_20261120_extract battery_20261120_test
battery_20261120_ch8 battery_20261120_stack battery_comb_tracking battery_comb_report battery_reference_spectra
battery_reference_search battery_reference_validate battery_reference_report battery_rms_moments
battery_distribution battery_spectral_survey battery_narrowband_realtime_report
haishi_20261125_battery_narrowband haishi_20261125_battery_compare smu_battery_batch
analyze_202611_tank_e tank_narrowband tank_narrowband_search tank_narrowband_report
tank_tc2_lowkv_audit tank_tc2_lowkv_fixed_transfer tank_tc2_lowkv_diagnostics
tank_tc1_single_channel_check tank_timed tank_timed_search tank_timed_finish tank_timed_array
tank_wavelet_array tank_raw_coherence seawater_20261126_extract seawater_20261126_analyze
seawater_20261126_line_audit seawater_20261126_sidebands seawater_20261126_cycle_audit
sjq_signal_audit sjq_audit_summary sjq_pulse_verify receiver_response_evidence
""".split())


def copy(source, name=None):
    path = OUT / (name or source.relative_to(ROOT))
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, path)


def scripts():
    available = {p.stem: p for p in (ROOT / "scripts").glob("*.py")}
    pending, copied = ENTRIES.copy(), set()
    while pending:
        name = pending.pop()
        if name in copied:
            continue
        source = available[name]
        tree = ast.parse(source.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                imports = [node.module] if node.module else [alias.name for alias in node.names]
            elif isinstance(node, ast.Import):
                imports = [alias.name for alias in node.names]
            else:
                continue
            local = [mod.removeprefix("scripts.").split(".")[0] for mod in imports]
            pending.update(name for name in local if name in available)
        copy(source)
        copied.add(name)
    for folder in ("src", "config"):
        for source in (ROOT / folder).rglob("*"):
            if source.is_file() and source.suffix in {".py", ".json", ".yaml", ".yml", ".md"}:
                copy(source)


def results():
    allowed = {".md", ".csv", ".json", ".png", ".pdf"}
    for folder in EVIDENCE:
        for p in (ROOT / folder).iterdir():
            if p.is_file() and p.suffix.lower() in allowed and p.stat().st_size < 4_000_000:
                copy(p)
    for name in ("01_preprocess_six.png", "pump_channel_time_detail.png"):
        copy(ROOT / "analysis/shape_gallery" / name)
    for name in ("records.csv", "groups.csv"):
        copy(ROOT / "experiments/lab_metadata/local_inventory_20261123" / name)
    copy(SLIDES, Path("source") / SLIDES.name)


def portable_inputs():
    target = OUT / "data"
    target.mkdir(exist_ok=True)
    table = pd.read_csv(ROOT / "analysis/vfd_carrier_narrowband_rms_20261127/carrier_narrowband_rms.csv")
    spectra, compact_hz, grid_step = {}, None, None
    for case in sorted(table.case_id.unique()):
        folder = ROOT / "experiments/20260806/exact_archive" / case
        assert (folder / "COMPLETE").is_file()
        with np.load(folder / "welch.npz") as z:
            f = z["frequency_hz"]
            keep = np.any(abs(f[:, None] - np.array([4000, 8000, 12000])) <= 30, axis=1)
            df = f[1] - f[0]
            if compact_hz is not None:
                assert np.array_equal(f[keep], compact_hz) and df == grid_step
            compact_hz, grid_step = f[keep], df
            spectra[case] = z["psd_mean"][:, keep]
    np.savez_compressed(target / "vfd_band_psd.npz", frequency_hz=compact_hz,
                        frequency_step_hz=grid_step, **spectra)

    rows = json.loads((ROOT / BATTERY / "inventory.json").read_text(encoding="utf-8"))
    by_file = {}
    for row in rows:
        tag = row["tag"]
        with np.load(ROOT / BATTERY / "reference_search/spectral_cache" / f"{tag}.npz") as z:
            assert z["bandpower"].shape[1:] == (12, 2)
            by_file[tag] = z["bandpower"][:, 5, 1]
    np.savez_compressed(target / "battery_ch6_power.npz", **by_file)


def finalize():
    files = [p for p in sorted(OUT.rglob("*")) if p.is_file()
             and p.name != "manifest.json" and not {"reproduced", "__pycache__"}.intersection(p.relative_to(OUT).parts)]
    manifest = {}
    for p in files:
        with p.open("rb") as fp:
            manifest[p.relative_to(OUT).as_posix()] = {"bytes": p.stat().st_size,
                                                        "sha256": file_digest(fp, "sha256").hexdigest()}
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    for action in ("verify", "vfd", "battery"):
        subprocess.run([sys.executable, "-B", "-X", "utf8", "handoff.py", action], cwd=OUT, check=True)
    archive = OUT.with_suffix(".zip")
    with ZipFile(archive, "w", compression=ZIP_DEFLATED, compresslevel=5) as z:
        for name in [*manifest, "manifest.json"]:
            z.write(OUT / name, f"{OUT.name}/{name}")
    print(f"{len(manifest)} files; {archive.stat().st_size / 1048576:.1f} MiB: {archive}")


if __name__ == "__main__":
    scripts()
    results()
    portable_inputs()
    finalize()
