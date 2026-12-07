"""Read local acquisition headers and prior labels; do not read TDMS waveforms."""
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
from nptdms import TdmsFile

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "experiments/lab_metadata/local_inventory_20261123"
LAB = Path("D:/Lab")
RAW = LAB / "raw"
TANK = RAW / "水下信号探测"
ROOTS = [LAB, Path("D:/USB_Backups"), Path("D:/Detector_Handoff")]
OLD = json.loads((REPO / "experiments/lab_metadata/catalog.json").read_text("utf-8"))
OLD_RECORDS = {r["record_id"]: r for r in OLD["records"]}
CHASSIS = OLD["detector_by_chassis"]
RECORDS, CHANNELS, FILES, ERRORS, ARCHIVES = [], [], [], [], []


def identity(path):
    return hashlib.sha256(str(path.resolve()).casefold().encode("utf-8")).hexdigest()[:20]


def clean(value):
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, (datetime, np.datetime64)):
        return str(value)
    if isinstance(value, np.generic):
        return clean(value.item())
    if isinstance(value, float) and not np.isfinite(value):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def csvout(name, rows):
    columns = list(dict.fromkeys(k for row in rows for k in row))
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        for row in rows:
            w.writerow({k: json.dumps(clean(v), ensure_ascii=False) if isinstance(v, (list,dict))
                        else v for k, v in row.items()})


def labels(p):
    result = {"family": None, "condition": None, "label_source": None}
    if p.is_relative_to(RAW / "raw"):
        relative = p.relative_to(RAW / "raw").as_posix()
        old = OLD_RECORDS.get(relative)
        if old:
            fields = {k:v for k,v in old.items() if k not in
                      {"channels","channel_count","chassis","sample_rate_hz","duration_s",
                       "bytes","record_id","metadata_read_status","has_tdms_index"}}
            result.update(fields)
            result["legacy_record_id"] = relative
            result["inherited_label_catalog"] = "experiments/lab_metadata/catalog.json"
    elif p.is_relative_to(TANK):
        rel = p.relative_to(TANK).as_posix()
        result.update(family="tank_electric", label_source="directory_nominal_and_existing_tank_report",
                      condition_label=rel.rsplit("/",1)[0], condition="UNRESOLVED",
                      medium_nominal="salt_water" if "盐水" in rel or "加盐" in rel else
                      "water" if "注水" in rel else "empty" if "空桶" in rel else None)
        for part in p.relative_to(TANK).parts:
            m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*k[vV]", part, re.I)
            if m:
                result["voltage_nominal_kv"] = float(m[1])
            m = re.fullmatch(r"(\d+(?:\.\d+)?)m", part)
            if m:
                result["distance_nominal_m"] = float(m[1])
        for word, bearing in [("东北","NE"),("东南","SE"),("西北","NW"),("正北","N")]:
            if word in rel:
                result["bearing_nominal"] = bearing
        if "屏蔽" in rel:
            result["shielding_label"] = "屏蔽"  # Do not infer the physical implementation.
        if "空白" in rel:
            result["condition"] = "BLANK_LABEL"
        elif "空桶" in rel:
            result["condition"] = "EMPTY_TANK_LABEL"
        elif "voltage_nominal_kv" in result:
            result["condition"] = "HV_NOMINAL"
        if p.suffix.lower() == ".csv":
            result.update(receiver_type="SMU_current", receiver_model_reported="B2911A",
                          receiver_model_source="experiments/202611_tank_e/REPORT.md",
                          detector=None, detector_status="array_equivalence_not_established")
    elif "TC2-电池电源标定" in str(p):
        result.update(family="battery_calibration", detector="TC2",
                      condition="BG" if "403背景2m" in str(p) else
                      "MIXED" if "背景" in p.parent.name else "CYCLIC",
                      distance_nominal_m=2, distance_reference=None,
                      orientation_nominal="side" if "侧面" in str(p) else "front_by_filename_convention",
                      label_source="analysis/battery_20261120/REPORT.md",
                      nominal_half_period_s=None if "403背景2m" in str(p) else 5,
                      timing_status="no_synchronized_switch_log")
        if "50s背景" in str(p):
            result["nominal_sequence"] = ["BG_50s","CYCLIC"]
        if "40s放电" in str(p):
            result["nominal_sequence"] = ["CYCLIC_40s","BG"]
    return result


def base(p, kind):
    stat = p.stat()
    return dict(record_id=identity(p), path=str(p), filename=p.name, bytes=stat.st_size,
                mtime_utc=datetime.fromtimestamp(stat.st_mtime,timezone.utc).isoformat(),
                record_kind=kind, group_path=str(p.parent),
                folder_label=p.parent.name, measurement_session_id=None,
                repeat_id=None, run_id=None, physical_input_map=None,
                gain=None, input_range=None, coupling=None, grounding=None,
                actual_switch_times_s=None, operator=None, temperature_c=None,
                conductivity_value=None, conductivity_unit=None,
                raw_waveform_health="not_evaluated_in_metadata_inventory")


def tdms(p):
    r = base(p, "tdms_acquisition")
    r.update(labels(p))
    td = TdmsFile.read_metadata(p)
    r["file_properties"] = clean(td.properties)
    r["group_properties"] = {g.name:clean(g.properties) for g in td.groups()}
    rr = []
    for g in td.groups():
        for c in g.channels():
            prop = c.properties
            ni = prop.get("NI_ChannelName", c.name)
            match = re.search(r"(cDAQ\d+-[0-9A-F]+)Mod(\d+)/ai(\d+)",ni,re.I)
            dt = prop.get("wf_increment")
            ch = dict(record_id=r["record_id"], channel_id=ni, group=g.name, name=c.name,
                      chassis=match[1] if match else None,
                      module=int(match[2]) if match else None, ai=int(match[3]) if match else None,
                      channel_number_1based=(int(match[2])-1)*4+int(match[3])+1 if match else None,
                      samples=len(c), unit=prop.get("unit_string"),
                      interval_s=dt, duration_s=len(c)*dt if dt else None,
                      sample_rate_hz=1/dt if dt else None,
                      wf_start_time_raw=str(prop.get("wf_start_time","")),
                      start_offset_s=prop.get("wf_start_offset"),
                      physical_sensor_id=None, properties=clean(prop))
            rr.append(ch)
    names = sorted({c["chassis"] for c in rr if c["chassis"]})
    detector = CHASSIS.get(names[0]) if len(names)==1 else None
    if detector and r.get("detector") not in (None,detector):
        r["detector_conflict"] = r["detector"]
    r.update(detector=detector, detector_status="confirmed_chassis_match" if detector else "unknown",
             chassis=names, channel_count=len(rr), metadata_status="ok",
             source_of_technical_fields="TDMS_header",
             acquisition_time_timezone_status="raw_header_preserved_not_corrected")
    r["channel_lengths_equal"] = len({c["samples"] for c in rr})==1
    r["sample_intervals_equal"] = len({c["interval_s"] for c in rr})==1
    r["duration_s"] = rr[0]["duration_s"] if rr and r["channel_lengths_equal"] and r["sample_intervals_equal"] else None
    r["sample_rate_hz"] = rr[0]["sample_rate_hz"] if rr and r["sample_intervals_equal"] else None
    r["wf_start_time_raw"] = rr[0]["wf_start_time_raw"] if rr else None
    m = re.fullmatch(r"(\d{14}\.\d+)-(\d+)\.tdms",p.name,re.I)
    r["filename_datetime_naive"] = datetime.strptime(m[1],"%Y%m%d%H%M%S.%f").isoformat() if m else None
    r["volume_number_label"] = int(m[2]) if m else None
    r["repeat_unit_status"] = "unconfirmed"
    if p.is_relative_to(RAW / "raw" / "26.5.12"):
        r["repeat_unit_status"] = "continuous_split_volumes_not_independent_repeats"
    idx = p.with_suffix(".tdms_index")
    r["has_index"] = idx.exists()
    r["index_sha256"] = hashlib.sha256(idx.read_bytes()).hexdigest() if idx.exists() else None
    r["full_waveform_hash"] = None
    r["sidecar_logs"] = [str(q) for q in p.parent.parent.glob("*.txt")] + [str(q) for q in p.parent.glob("*.txt")]
    CHANNELS.extend(rr)
    return r


def smu(p):
    r = base(p, "smu_csv_acquisition")
    r.update(labels(p))
    d = pd.read_csv(p,encoding="utf-8-sig")
    r["columns"] = d.columns.tolist()
    pair = ["CH1 Time","CH1 Current"]
    valid = d[pair].notna()
    r["blank_export_rows"] = int((~valid.any(axis=1)).sum())
    r["incomplete_rows"] = int((valid.any(axis=1)&~valid.all(axis=1)).sum())
    t = pd.to_numeric(d.loc[valid.all(axis=1),"CH1 Time"],errors="raise").to_numpy()
    dt = np.diff(t)
    r.update(metadata_status="ok", points=len(t), channel_count=1,
             measurement_quantity="current", value_unit="A", time_unit="s",
             unit_source="existing_tank_report_and_export_format",
             start_s=float(t[0]),end_s=float(t[-1]),duration_s=float(t[-1]-t[0]),
             dt_median_s=float(np.median(dt)),dt_min_s=float(dt.min()),dt_max_s=float(dt.max()),
             timestamps_increasing=bool(np.all(dt>0)),
             sample_rate_hz=None, absolute_acquisition_time=None,
             timing_status="relative_times_only_filesystem_time_not_acquisition_time",
             metadata_source="CSV_time_column_and_existing_tank_report")
    return r


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    for root in ROOTS:
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            kind = "other"
            suf = p.suffix.lower()
            if suf == ".tdms": kind = "tdms_acquisition"
            elif suf == ".tdms_index": kind = "tdms_index"
            elif suf == ".csv" and p.is_relative_to(TANK): kind = "smu_csv_acquisition"
            elif p.name == "scope_1.csv" and p.is_relative_to(Path("D:/USB_Backups")): kind = "scope_csv_acquisition"
            elif p.is_relative_to(LAB/"old"): kind = "legacy_derived_or_document"
            elif p.is_relative_to(LAB/"results") or p.is_relative_to(LAB/"verification"): kind = "derived_result"
            elif suf in {".wav",".mp3",".m4a",".mp4",".mov",".avi"}: kind = "media"
            elif suf in {".txt",".docx",".xlsx",".xls",".md",".pdf",".pptx"}: kind = "supporting_document"
            elif suf == ".zip": kind = "archive_unextracted"
            FILES.append(dict(file_id=identity(p),path=str(p),bytes=p.stat().st_size,kind=kind))
            try:
                if kind == "tdms_acquisition": RECORDS.append(tdms(p))
                elif kind == "smu_csv_acquisition": RECORDS.append(smu(p))
                elif kind == "scope_csv_acquisition":
                    d = pd.read_csv(p,skiprows=[1])
                    t = pd.to_numeric(d.iloc[:,0],errors="raise").to_numpy()
                    dt = np.diff(t)
                    r = base(p,kind)
                    r.update(family="unknown_scope_experiment",detector=None,
                             metadata_status="ok",columns=list(d.columns),
                             points=len(t),channel_count=1,time_unit="s",value_unit="V",
                             unit_source="CSV_second_header_row",
                             start_s=float(t[0]),end_s=float(t[-1]),
                             duration_s=float(t[-1]-t[0]),dt_median_s=float(np.median(dt)),
                             dt_min_s=float(dt.min()),dt_max_s=float(dt.max()),
                             timestamps_increasing=bool(np.all(dt>0)),
                             sample_rate_hz=None,absolute_acquisition_time=None)
                    RECORDS.append(r)
                elif suf == ".zip" and p.is_relative_to(RAW):
                    with ZipFile(p) as z:
                        ARCHIVES.extend(dict(archive=str(p),member=m.filename,bytes=m.file_size,
                                             crc32=m.CRC,extracted_or_deduplicated=False)
                                        for m in z.infolist() if not m.is_dir())
            except Exception as e:
                ERRORS.append(dict(path=str(p),error_type=type(e).__name__,error=str(e)))
                if kind in {"tdms_acquisition","smu_csv_acquisition","scope_csv_acquisition"}:
                    r=base(p,kind); r.update(metadata_status="error",error=str(e)); RECORDS.append(r)
    # Candidate duplicate paths are not automatically counted as independent experiments.
    dup = defaultdict(list)
    for r in RECORDS:
        dup[(r["filename"],r["bytes"],r.get("index_sha256"))].append(r)
    for group in dup.values():
        if len(group)>1:
            for r in group:
                r["duplicate_candidate_paths"]=[g["path"] for g in group if g is not r]
                r["duplicate_evidence"]="same_name_size_and_index" if r.get("index_sha256") else "same_name_size"
                r["duplicate_full_content_verified"]=False
    current = {r.get("legacy_record_id") for r in RECORDS}
    missing = [dict(legacy_record_id=k,expected_path=str(RAW/"raw"/k),
                    status="historical_catalog_only_not_found_at_current_root",
                    detector=v.get("detector"),condition=v.get("condition"))
               for k,v in OLD_RECORDS.items() if k not in current]
    csvout("files.csv",FILES)
    csvout("records.csv",[{k:v for k,v in r.items() if k not in {"file_properties","group_properties"}} for r in RECORDS])
    csvout("channels.csv",[{k:v for k,v in c.items() if k!="properties"} for c in CHANNELS])
    csvout("historical_not_found.csv",missing)
    csvout("read_errors.csv",ERRORS)
    csvout("archive_members.csv",ARCHIVES)
    groups=defaultdict(list)
    for r in RECORDS: groups[r["group_path"]].append(r)
    csvout("groups.csv",[dict(group_id=identity(Path(k)),path=k,files=len(v),
                             detector=sorted({r.get("detector") or "unknown" for r in v}),
                             family=sorted({r.get("family") or "unknown" for r in v}),
                             existing_labels=v[0].get("condition_label",v[0].get("condition")))
                         for k,v in groups.items()])
    summary=dict(roots=[str(p) for p in ROOTS],files=len(FILES),records=len(RECORDS),
                 record_kinds=dict(Counter(r["record_kind"] for r in RECORDS)),
                 channel_rows=len(CHANNELS),groups=len(groups),errors=ERRORS,
                 historical_missing=len(missing),archive_members=len(ARCHIVES),
                 candidate_duplicate_paths=sum("duplicate_candidate_paths" in r for r in RECORDS),
                 scan_scope_note="Known local experiment directories only; E drive unavailable. No TDMS waveform read; no full-content deduplication.")
    with (OUT/"catalog.json").open("w",encoding="utf-8") as f:
        json.dump(clean(dict(schema_version=2,created_utc=datetime.now(timezone.utc).isoformat(),
                             summary=summary,records=RECORDS,channels=CHANNELS)),f,ensure_ascii=False,indent=2,allow_nan=False)
    with (OUT/"summary.json").open("w",encoding="utf-8") as f:
        json.dump(clean(summary),f,ensure_ascii=False,indent=2)
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
