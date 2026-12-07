"""Assemble the existing response-validation evidence; do not replay TDMS."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import re
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
A = "analysis/"
E = "experiments/"
V = {n: f"{A}realtime_response_v0{n}/" for n in "234"}
P = A + "pump_expanded_20261130/"
B = A + "battery_narrowband_realtime_report_20261126/"
T = A + "tank_narrowband_20261125/"
M = E + "lab_metadata/local_inventory_20261123/"
S = A + "sjq_signal_audit_20261125/"
X = V["3"] + "expanded_archive/"
D = A + "audit_42k_cross_campaign/"
SEA30 = A + "sea_angle_20261130/"
SMU = A + "smu_comprehensive_20261124/"
RULES = ("narrow", "isolated", "train", "dips", "pump", "unknown", "sync_cluster")


def read(rel):
    with (ROOT / rel).open(encoding="utf-8-sig", newline="") as stream:
        if rel.endswith(".json"):
            return json.load(stream)
        if rel.endswith(".jsonl"):
            return [json.loads(line) for line in stream if line.strip()]
        return list(csv.DictReader(stream))


def put(base, rel, rows):
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                          for k, v in row.items()} for row in rows)


def name(path):
    return PureWindowsPath(str(path)).name


def truth(v):
    return str(v).lower() in ("true", "1")


def val(row, *keys):
    return next((row[k] for k in keys if row.get(k) not in (None, "")), "")


class Audit:
    def __init__(self):
        self.records = {}
        self.uses = {}
        self.results = []
        self.tags = defaultdict(set)
        self.meta = defaultdict(list)
        for r in read(M + "records.csv"):
            self.meta[r["filename"].lower()].append(r)

    def add(self, path, group, r, source, role="historically_explored", note=""):
        if not path:
            raise ValueError((group, source, r))
        filename = name(path)
        tdms = bool(re.fullmatch(r"\d{14}[^/\\]*\.tdms", filename, re.I))
        key = filename.lower() if tdms else (
            str(r.get("sha256") or f"{group}:{path}").replace("\\", "/").lower())
        ident = ("tdms:" + filename.lower()) if tdms else ("ref:" + sha256(key.encode()).hexdigest()[:20])
        if tdms:
            self.tags[filename[:14]].add(ident)
        candidates = self.meta[filename.lower()] if tdms else []
        sizes = {c["bytes"] for c in candidates if c.get("bytes")}
        # Identical timestamped filenames under moved roots are aliases, not verified hashes.
        meta = candidates[0] if len(sizes) <= 1 and candidates else {}
        tokens = str(path).replace("\\", "/").split("/")
        group_label = val(r, "group", "case", "folder", "rel", "condition") or "/".join(tokens[-3:-1])
        detector = val(r, "device", "detector") or val(meta, "detector")
        if not detector:
            found = re.search(r"(?i)(?<![a-z0-9])TC[12](?![0-9])", str(path))
            detector = found[0].upper() if found else ""
        def number(pattern):
            got = re.findall(pattern, "/".join(tokens[:-1]) + "/" + str(group_label), re.I)
            return got[-1] if got else ""
        exact_duration = val(r, "duration_s", "duration") or val(meta, "duration_s")
        nominal_state = val(r, "condition", "role", "kind") or val(meta, "condition")
        is_blank = val(r, "blank", "background", "is_blank")
        if str(is_blank).lower() in ("true", "false"):
            nominal_state = "background" if truth(is_blank) else (nominal_state or "excitation_record")
        if not nominal_state:
            if re.search(r"背景|(?:^|/)(?:bkg2?|bg|空白背景)(?:/|$)", "/".join(tokens[:-1]), re.I):
                nominal_state = "background"
            elif group in ("tank_kv", "sea_trial", "battery_calibration") and re.search(r"\d\s*k?v(?:$|/)|放电|信号源", str(path), re.I):
                nominal_state = "excitation_record"
        row = dict(record_id=ident, filename=filename, family=group,
                   date=filename[:8] if tdms else val(r, "date", "acquisition_date"),
                   device=detector, condition_label=nominal_state, setup_label=group_label,
                   voltage_label=number(r"(?<![\d.])(\d+(?:\.\d+)?\s*k?v)(?![a-z])"),
                   voltage_kv=val(r, "voltage_kv", "kv", "nominal_kv"),
                   voltage_v=val(r, "excitation_v"),
                   current_label=val(r, "set_current_ma", "current_reported_for_group") or number(r"(?<![\d.])(\d+(?:\.\d+)?\s*m?a)(?![a-z])"),
                   current_ma=val(r, "set_current_ma"),
                   distance_m=val(r, "distance", "distance_m", "distance_nominal_m") or
                       val(meta, "distance_nominal_m", "distance_m") or number(r"(?<![\d.])(\d+(?:\.\d+)?)\s*m(?![a-z])"),
                   angle_deg=val(r, "beta", "angle") or number(r"β-?(\d+(?:\.\d+)?)"),
                   position=val(r, "position", "bearing") or val(meta, "bearing", "position"),
                   duration_s=exact_duration,
                   duration_basis=source if val(r, "duration_s", "duration") else (M + "records.csv" if exact_duration else ""),
                   original_path=str(path), legacy_path=val(meta, "path"),
                   label_basis=val(r, "label_source", "reference") or val(meta, "condition_source", "label_source") or "report_or_directory_nominal",
                   time_ranges=val(r, "time_ranges", "nominal_intervals") or val(meta, "nominal_intervals"),
                   time_basis=val(r, "time_basis") or val(meta, "timing_status"),
                   sample_rate_hz=val(r, "sample_rate_hz", "fs") or val(meta, "sample_rate_hz"),
                   channels=val(r, "channel_count") or val(meta, "channel_count"), metadata_identity_conflict=len(sizes)>1)
        if tdms and not row["duration_s"]:
            try:
                from nptdms import TdmsFile
                candidate = Path(path)
                if candidate.is_file():
                    td = TdmsFile.read_metadata(candidate)
                    channels = [c for g in td.groups() for c in g.channels()]
                    spacings = {float(c.properties.get("wf_increment", 0)) for c in channels}
                    counts = {len(c) for c in channels}
                    if len(spacings) == len(counts) == 1 and min(spacings) > 0:
                        row.update(duration_s=min(spacings)*min(counts), sample_rate_hz=1/min(spacings),
                                   channels=len(channels), duration_basis="live_TDMS_header_only")
            except (ImportError, OSError, ValueError, KeyError):
                pass
        previous = self.records.setdefault(ident, row)
        for k, value in row.items():
            if previous[k] in (None, "") and value not in (None, ""):
                previous[k] = value
                if k == "duration_s":
                    previous["duration_basis"] = row["duration_basis"]
        evidence = dict(record_id=ident, source=source, role=role, note=note, path=path,
                        observed_group=group_label, observed_condition=nominal_state, label_basis=row["label_basis"])
        self.uses[ident, source, role] = evidence
        return ident

    def lookup(self, tag):
        exact = "tdms:" + str(tag).lower().removesuffix(".tdms") + ".tdms"
        if exact in self.records:
            return exact
        ids = self.tags[str(tag)[:14]]
        if len(ids) == 1:
            return next(iter(ids))
        return ""

    def decision(self, ident, protocol, group, rule, count, source, seconds="", reason="", unit="record"):
        assert ident in self.records, (protocol, group, rule, source)
        self.results.append(dict(record_id=ident, protocol=protocol, group=group, rule=rule, unit=unit,
                                 status=("not_assessed" if count is None else "triggered" if count else "not_triggered"),
                                 count=count, assessed_s=seconds if count is not None else "",
                                 reason=reason, source=source))


def build(base):
    audit = Audit()
    add, decide = audit.add, audit.decision
    windows = read(P + "array_windows.csv")
    preds = read(P + "predictions.csv")
    key = lambda r: tuple(r[k] for k in ("date", "detector", "file", "center_s"))
    features = {key(r): r for r in windows}
    assert len(features) == len(windows)
    scored = {r["file"] for r in preds if r["branch"] == "clean_delta"}
    for r in read(P + "inventory.csv"):
        add(r["path"], "pump", r, P + "inventory.csv",
            "rotating_leave_day_out_and_other_folds_training" if r["file"] in scored else "STOP_calibration_only",
            "Same-setup STOP input calibration in addition to model training; see protocol audit.")
    cohort_sources = [
        (E + "20261111_pump/inventory.csv", "pump", "source", "historically_explored"),
        (E + "20261112_pump/inventory.csv", "pump", "source", "historically_explored"),
        (E + "20261117_needle/records.csv", "tank_kv", "source", "historically_explored"),
        (T + "split_manifest.csv", "tank_kv", "source", "historical_study_split"),
        (A + "battery_20261120/inventory.json", "battery_calibration", "source", "feature_selection_and_CH6_tuning"),
        (A + "battery_haishi_20261125/inventory.json", "sea_trial", "source", "historical_transfer_and_feature_audit"),
        (SEA30 + "inventory_qc.csv", "sea_trial", "path", "historical_angle_and_response_audit"),
        (A + "right_front_array_20261129/per_record.csv", "sea_trial", "source", "historical_angle_audit"),
        (A + "seawater_tank_20261126/inventory.json", "seawater", "source", "historically_explored"),
        (SMU + "inventory_qc.csv", "smu_reference", "source", "separate_current_domain_study"),
    ]
    for source, family, column, role in cohort_sources:
        for r in read(source):
            if family == "battery_calibration":
                r.update(device="TC2", background=("背景" in r["group"] and "放电" not in r["group"]))
            if family == "tank_kv" and source.startswith(E):
                r.update(device="TC1")
            extra = str(val(r, "split"))
            add(r[column], family, r, source, role, extra)
    for season, folder, stage in (("20260811", "8.11", "historical_electrochem"),
                                   ("20260811_2", "8.11.2", "historical_electrochem")):
        source = E + season + "/case_inventory.csv"
        for r in read(source):
            files = list((Path("E:/Lab/raw") / folder / r["case"]).glob("*.tdms"))
            prefix = "20260811" + r["start_time"][11:19].replace(":", "")
            candidates = [p for p in files if p.name.startswith(prefix)]
            path = str(files[0]) if len(files) == 1 else str(candidates[0]) if len(candidates) == 1 else ""
            r.update(device="TC2", condition=r.get("kind") or r["case"])
            add(path or f"{season}/{r['case']}", "electrochemical", r | {"date": "20260811"}, source, stage,
                "Original filename unresolved." if not path else "")
    for r in read(M + "records.csv"):
        if r.get("family") in ("cathodic", "electrochemical"):
            add(r["path"], "electrochemical", r, M + "records.csv", "historical_electrochem")
    catalogue = E + "lab_metadata/catalog.json"
    for r in read(catalogue)["records"]:
        if r.get("batch") == "26.11.10":
            m = dict(r, excitation_v=r.get("voltage_nominal_v"), set_current_ma=r.get("current_nominal_ma"),
                     time_ranges=dict(sequence=r["nominal_sequence"], nominal_on_s=r["nominal_on_s"]) if r.get("nominal_sequence") else "",
                     time_basis="operator_nominal; no synchronized switch timestamps")
            add("D:/Lab/raw/" + r["record_id"], "electrochemical", m, catalogue, "historical_electrochem",
                "Historical directory; not a statement of current raw-file availability.")
    sjq = {name(r["file"]): r["file"] for r in read(S + "preflight.csv")}
    for r in read(S + "files.csv"):
        add(sjq[r["file"]], "SJQ", dict(r, duration_s=r["seconds"], device="TC1", channel_count=12,
                                        sample_rate_hz=400000), S + "files.csv", "independent_method_exploration")
    pump_labels = read(E+"20261111_pump/record_labels.json")
    for r in pump_labels["records"]:
        ident = audit.lookup(name(r["source"]))
        if ident:
            audit.records[ident]["time_ranges"] = pump_labels["protocols"][r["mode"]]
            audit.records[ident]["time_basis"] = "operator_nominal; exclude TRANSITION from steady-state scores"
    schedule12 = {
        "4m1": [[15,"RUN50"],[45,"STOP"],[70,"RUN50"],[90,"RUN30"],[115,"STOP"]],
        "3m1": [[25,"RUN50"],[50,"RUN30"],[90,"RUN50"]],
        "2m1": [[15,"RUN50"],[30,"RUN30"],[45,"RUN50"],[55,"RUN30"],
                 [70,"RUN50"],[82,"RUN30"],[100,"RUN50"],[110,"RUN30"]],
    }
    for r in read(E+"20261112_pump/inventory.csv"):
        ident = audit.lookup(name(r["source"]))
        if ident:
            audit.records[ident]["time_ranges"] = dict(initial="powered_STOP", settle_s=10,
                                                       commands_s=schedule12.get(r["case"], []))
            audit.records[ident]["time_basis"] = "operator_nominal; confirmed powered STOP for back2/back3/back4"
    for r in audit.records.values():
        if r["family"] != "pump":
            continue
        if not r["time_ranges"] and r["condition_label"] in ("STOP", "BG", "NOMINAL_30HZ", "NOMINAL_50HZ", "RUN30", "RUN50"):
            r["time_ranges"] = {"scope":"record nominally static; use scored windows for steady state"}
            r["time_basis"] = "historical state labels; not synchronized source timestamps"

    pulse_source = V["3"] + "all_local_morphology.csv"
    pulse_rows = read(pulse_source)
    morphology_mapping = dict(sync_cluster="pulse", isolated="pulse_only_pattern", train="train", dips="dip")
    events = []
    for r in pulse_rows:
        group = r["group"]
        ident = add(r["source"], "tank_kv" if group.startswith("tank_") else "sea_trial", r, pulse_source,
                    "development_raw_replay", "Same-file 1.5 s provisional startup reference.")
        for rule, field in morphology_mapping.items():
            n = int(truth(r[field])) if rule == "isolated" else int(r[field])
            decide(ident, "v03_morphology", group, rule, n if float(r["assessed_s"]) > 0 else None,
                   pulse_source, r["assessed_s"] if rule != "dips" else "",
                   "Separate dip exposure not retained." if rule == "dips" else "")
            for t in json.loads(r.get(field + "_times", "[]")):
                events.append(dict(record_id=ident, protocol="v03_morphology", rule=rule, start_s=t, source=pulse_source))

    # Attach original filenames for historical spectra before using short cache tags.
    diag = defaultdict(list)
    for r in read(D + "per_file_channel.csv"):
        diag[r["day"], r["device"], r["tag"]].append(r)
    spec_source = X + "spectral_file_audit.csv"
    unresolved = []
    for r in read(spec_source):
        ident = audit.lookup(r["tag"])
        cohort = r["day"] + "/" + r["device"] + "/" + r["class"]
        if not ident:
            diag_row = diag[r["day"], r["device"], r["tag"]][0]
            ident = add(f"{cohort}/{r['tag']}", "sea_trial", dict(diag_row, date="2026"+r["day"].replace(".", "")), spec_source,
                        "development_offline_cache", "Full filename link unresolved; retain cache tag.")
        for rule, field, flag in (("narrow", "any_narrow", "any_assessed"),
                                  ("narrow_ch6", "ch6_narrow", "profile_assessed"),
                                  ("narrow_ch6_strict", "ch6_peak", "profile_assessed"),
                                  ("co_gain_ch6", "ch6_co_gain", "profile_assessed")):
            decide(ident, "v03_spectral_cache", cohort, rule, int(truth(r[field])) if truth(r[flag]) else None,
                   spec_source, reason="No eligible channels/windows in saved cache." if not truth(r[flag]) else "")
        audit.uses[ident, spec_source, "development_offline_cache"] = dict(record_id=ident, source=spec_source,
            role="development_offline_cache", note=cohort, path="", observed_group=cohort, observed_condition="", label_basis="")

    for k in ("activity_by_file", "activity_independent_3m"):
        source = V["4"] + k + ".csv"
        for r in read(source):
            group = r["group"]
            family = "electrochemical" if "cath" in group or "8.11" in r["source"] else (
                "sea_trial" if "3m" in group else "battery_calibration")
            ident = add(r["source"], family, r, source, "development_raw_activity_replay", r["background"])
            if r["background"].lower().endswith(".tdms"):
                add(r["background"], family, {}, source, "deployment_calibration_reference",
                    "Reference for " + name(r["source"]))
            decide(ident, "v04_" + k, group, "train", int(r["starts"]) if float(r["evaluated_s"]) else None,
                   source, r["evaluated_s"])
            for kind, data in json.loads(r["events_json"]).items():
                for item in data:
                    if isinstance(item, dict):
                        events.append(dict(record_id=ident, protocol="v04_" + k, rule=kind, **item, source=source))
                    else:
                        events.append(dict(record_id=ident, protocol="v04_" + k, rule=kind, start_s=item, source=source))

    pilot = {r["tag"]: r for r in read(V["2"] + "pilot_manifest.json")}
    log_summary = []
    for n in "234":
        for file in sorted((ROOT / V[n]).glob("*.jsonl")):
            source = file.relative_to(ROOT).as_posix()
            data = read(source)
            header, summary = data[0], data[-1]
            p = pilot.get(file.stem, {})
            ident = audit.lookup(name(header["input"]))
            family = audit.records[ident]["family"] if ident else "unresolved_replay"
            ident = add(header["input"], family, {}, source, "development_replay",
                        "Replay JSONL header records actual calibration inputs.")
            reference = header.get("background")
            if reference:
                add(reference, family, {}, source, "deployment_calibration_reference", "Reference for " + name(header["input"]))
            cal = header.get("background_prefix")
            seconds = summary.get("replay_time_s")
            bq = summary.get("branch_status", {})
            counts = summary.get("events", {})
            spectral_n = summary.get("status", {}).get("assessed", 0)
            log_summary.append(dict(record_id=ident, protocol=header["version"], source=source,
                declared_group=p.get("group", ""), background_file=reference, background_prefix_s=cal,
                pump_stop_prefix_s=header.get("pump_stop_prefix"), scan_limit=header.get("scan_limit"),
                replay_s=seconds, channel_names=header["channels"], calibrated_channels=header.get("calibrated_channels"),
                config=header["config"], branch_status=bq, event_counts=counts))
            if n in ("2", "4"):
                group = p.get("group", file.stem)
                protocol = "v02_pilot" if n == "2" else "v04_example_logs"
                specs = [("narrow", "isolated_band_gain", spectral_n, ""),
                         ("sync_cluster", "synchronous_transient", bq.get("pulse:assessed", 0), .1),
                         ("dips", "repeated_voltage_dips", bq.get("dip:assessed", 0), .1),
                         ("train", "pulse_activity_start" if n == "4" else "synchronous_train", bq.get("pulse:assessed", 0), .1),
                         ("unknown", "unknown_deviation", bq.get("unknown:assessed", 0), .1),
                         ("pump", "pump_running_candidate", bq.get("pump:run", 0)+bq.get("pump:stop", 0), 5.)]
                for rule, event, k, dt in specs:
                    if n == "2" and rule == "train":
                        decide(ident, protocol, group, rule, None, source, reason="This historical executable did not export train.")
                    else:
                        decide(ident, protocol, group, rule, int(counts.get(event, 0)) if k else None,
                               source, round(dt*k, 6) if dt else "",
                               "No assessed windows for this branch." if not k else "")
            for rec in data[1:-1]:
                payload = {k: v for k, v in rec.items() if k not in ("source", "record")}
                events.append(dict(record_id=ident, protocol=header["version"], rule=rec.get("kind", "pump_window"),
                                   record_type=rec["record"], source=source, source_attribution=rec.get("source"), **payload))

    detail = []
    main = defaultdict(list)
    for r in preds:
        ident = audit.lookup(r["file"])
        f = features[key(r)]
        detail.append(dict(record_id=ident, threshold=.5, **f, branch=r["branch"],
                           score=r["score"], prediction=r["prediction"], correct=r["correct"]))
        if r["branch"] == "clean_delta":
            main[ident, f["state"]].append(r)
    for (ident, stage), rows in main.items():
        case = "pure_background" if stage == "BG" else "pump_run" if truth(rows[0]["run"]) else "powered_stop"
        decide(ident, "pump_historical_clean_delta", case, "pump", sum(truth(r["prediction"]) for r in rows),
               P + "predictions.csv", reason=f"{len(rows)} scored windows; inspect centers in pump_windows.csv.", unit="record_stage")
    for r in read(P+"inventory.csv"):
        if r["file"] not in scored:
            decide(audit.lookup(r["file"]), "pump_historical_clean_delta", "powered_stop_calibration_only", "pump",
                   None, P+"inventory.csv", reason="Used only as STOP calibration.")

    split_fields = []
    for source, day in ((B + "nov20_replay_by_file.json", "20261120"), (B + "nov24_frozen_threshold.json", "20261124"),
                        (B + "nov25_frozen_threshold.json", "20261125")):
        for r in read(source):
            tag = (day + r["tag"]) if day == "20261120" else r["tag"]
            ident = audit.lookup(tag)
            if not ident:
                unresolved.append(dict(source=source, tag=tag, reason="No unambiguous original filename in audit inputs."))
                continue
            extra = "CH8 reference where available; otherwise timing template as documented."
            add(audit.records[ident]["original_path"], audit.records[ident]["family"], r, source,
                "earliest_CH6_development" if day=="20261120" else "historical_frozen_absolute_threshold_transfer", extra)
            if r["confirm"] == 2:
                if day == "20261120":
                    if r["ref_edges"]:
                        decide(ident, "historical_ch6_absolute_0p2s", "11.20/CH8_eligible_edge_matches", "ch6_edge_match",
                               r["matched"], source, reason=f"{r['ref_edges']} eligible CH8 reference edges; compare by edge, not event origin.")
                    if r["bg_windows"]:
                        decide(ident, "historical_ch6_absolute_0p2s", "11.20/annotated_background", "narrow_ch6",
                               r["bg_high"], source, round(.2*r["bg_windows"], 5), f"{r['bg_windows']} scored 0.2 s background windows.")
                elif r["background"]:
                    n = r["bg_windows"]
                    decide(ident, "historical_ch6_absolute_0p2s", f"{day}/{r['device']}/blank", "narrow_ch6",
                           r["bg_high"] if n else None, source, round(.2*n, 5), f"{n} scored 0.2 s windows; see source thresholds.")
                else:
                    n = r["windows"][1]
                    decide(ident, "historical_ch6_absolute_0p2s", f"{day}/{r['device']}/{r['condition']}", "narrow_ch6",
                           r["above"][1] if n else None, source, round(.2*n, 5),
                           f"{n} scored central 0.2 s windows; {r['reference']} timing. File trigger means any high central window.")
    for r in read(B + "nov20_replay_reference_edges.json"):
        ident = audit.lookup("20261120" + r["tag"])
        assert ident
        delay = r["diff_s"]
        events.append(dict(record_id=ident, protocol="historical_ch6_absolute_0p2s", rule="CH8_reference_edge_match",
                           reference_s=r["ref_edge_s"], confirmed_s=r["ref_edge_s"]+delay if delay is not None else None,
                           threshold_rms_uv=6.642954354599299, source=B+"nov20_replay_reference_edges.json", **r))
    for r in read(T+"split_manifest.csv"):
        split_fields.append(dict(protocol="tank_legacy_narrowband_study", role=r["split"], record_id=audit.lookup(r["file"]),
                                 source=T+"split_manifest.csv", note="Historical project split; not a new blinded set."))
    for r in read(P+"leave_day_out.csv"):
        if r["branch"] != "clean_delta":
            continue
        dates = sorted({z["date"] for z in preds if z["pool"] == r["pool"] and z["date"] != r["date"]})
        split_fields.append(dict(protocol="pump_historical_clean_delta", role="rotating_holdout_date",
                                 device=r["pool"], test_date=r["date"], model_training_dates=";".join(dates),
                                 source=P+"leave_day_out.csv", note="Test-date STOP references allowed under deployment protocol."))
    for r in log_summary:
        if r["background_file"] or r["background_prefix_s"]:
            split_fields.append(dict(protocol=r["protocol"], role="deployment_calibration_reference", record_id=r["record_id"],
                source=r["source"], note=r["background_file"] or f"Declared same-file prefix: {r['background_prefix_s']} s."))
    for r in read(V["4"] + "activity_independent_3m.csv"):
        split_fields.append(dict(protocol="v04_activity_independent_3m", role="deployment_calibration_reference",
            record_id=audit.lookup(name(r["source"])), source=V["4"]+"activity_independent_3m.csv", note=r["background"]))

    # Keep unavailable branch cells distinct from valid zero-trigger results.
    by_group = defaultdict(list)
    for r in audit.results:
        by_group[r["protocol"], r["group"]].append(r)
    for family in ("SJQ", "electrochemical", "seawater", "smu_reference"):
        by_group["historical_different_method", family] = []
    matrix = []
    def summarize(protocol, group, rows):
        cell = {"protocol":protocol, "group":group, "record_count":len({r["record_id"] for r in rows}) if rows
                else sum(r["family"]==group for r in audit.records.values())}
        for rule in (*RULES, "narrow_ch6", "narrow_ch6_strict", "co_gain_ch6", "ch6_edge_match"):
            eligible = [r for r in rows if r["rule"] == rule and r["status"] != "not_assessed"]
            cell[rule] = f"{sum(r['status']=='triggered' for r in eligible)}/{len(eligible)}" if eligible else "NE"
            cell[rule+"_excluded"] = sum(r["rule"] == rule and r["status"] == "not_assessed" for r in rows)
        return cell
    for (protocol, group), rows in sorted(by_group.items()):
        matrix.append(summarize(protocol, group, rows))
    stratified = defaultdict(list)
    by_record = defaultdict(list)
    setup_keys = ("date", "device", "distance_m", "angle_deg", "condition_label")
    for d in audit.results:
        r = audit.records[d["record_id"]]
        by_record[r["record_id"]].append(d)
        if r["family"] == "sea_trial":
            key2 = tuple(str(r[k]) for k in setup_keys)
            stratified[d["protocol"], d["group"], key2].append(d)
    split_sea = [dict(zip(setup_keys, dimensions)) | summarize(protocol, group, rows)
                 for (protocol, group, dimensions), rows in sorted(stratified.items())]
    availability = []
    for r in audit.records.values():
        ident = r["record_id"]
        for rule in RULES:
            scored_rows = [d for d in by_record[ident] if d["rule"]==rule and d["status"]!="not_assessed"]
            if rule == "narrow":
                scored_rows.extend(d for d in by_record[ident] if d["rule"]=="narrow_ch6" and d["status"]!="not_assessed")
            excluded = [d["reason"] for d in by_record[ident] if d["rule"]==rule and d["status"]=="not_assessed"]
            availability.append(dict(record_id=ident, family=r["family"], rule=rule,
                status="saved_result" if scored_rows else "not_assessed",
                protocols=";".join(sorted({d["protocol"] for d in scored_rows})),
                reason="" if scored_rows else "; ".join(sorted(set(filter(None, excluded)))) or
                       "No linked result for this rule in the retained artifacts; historical evidence may use a different method."))
    status = defaultdict(set)
    for r in audit.uses.values():
        status[r["record_id"]].add(r["role"])
    for ident, r in audit.records.items():
        r["roles"] = ";".join(sorted(status[ident]))
        r["new_blinded_test_status"] = "not_documented"
        r["duration_status"] = "available" if r["duration_s"] else "not_in_source_tables"
    july = [r for r in detail if r["date"] == "20260731" and r["detector"] == "TC2"]
    july_summary = []
    for branch in sorted({r["branch"] for r in july}):
        for group in ("0", "1"):
            g = [r for r in july if r["branch"]==branch and r["run"]==group]
            row = dict(branch=branch, run_label=group, n=len(g), above_threshold=sum(truth(r["prediction"]) for r in g))
            for field in ("score", "raw_0", "raw_1", "raw_2", "clean_0", "clean_1", "clean_2",
                          "raw_delta_0", "raw_delta_1", "raw_delta_2", "clean_delta_0", "clean_delta_1", "clean_delta_2"):
                values = sorted(float(r[field]) for r in g)
                n = len(values)
                row.update({field+"_min":values[0], field+"_median":(values[(n-1)//2]+values[n//2])/2, field+"_max":values[-1]})
            july_summary.append(row)

    put(base, "01_inventory/records.csv", sorted(audit.records.values(), key=lambda r:(r["family"],r["date"],r["filename"])))
    put(base, "01_inventory/record_usage_sources.csv", list(audit.uses.values()))
    put(base, "01_inventory/coverage_counts.csv", [dict(family=fam, records=n) for fam,n in sorted(Counter(r["family"] for r in audit.records.values()).items())])
    put(base, "01_inventory/legacy_unresolved_links.csv", unresolved or [dict(source="", tag="", reason="None")])
    put(base, "02_protocol/splits_calibration.csv", split_fields)
    put(base, "03_decisions/response_trigger_matrix.csv", matrix)
    put(base, "03_decisions/sea_trigger_matrix_by_setup.csv", split_sea)
    put(base, "03_decisions/branch_availability_by_record.csv", availability)
    put(base, "03_decisions/per_record_rule_decisions.csv", audit.results)
    put(base, "03_decisions/per_event_saved_fields.csv", events)
    put(base, "03_decisions/replay_log_index.csv", log_summary)
    put(base, "04_pump/pump_windows.csv", detail)
    put(base, "04_pump/july31_tc2_windows.csv", july)
    put(base, "04_pump/july31_tc2_score_feature_ranges.csv", july_summary)
    assert len(pulse_rows)==248 and len(read(spec_source))==233 and len(scored)==418
    assert len([r for r in detail if r["branch"]=="clean_delta"])==949
    return {"records":len(audit.records),"record_usage_links":len(audit.uses),"record_rule_rows":len(audit.results),
            "saved_event_and_log_window_rows":len(events),"pump_variant_window_rows":len(detail),
            "historical_missing_link_rows":len(unresolved)}


def inputs():
    decisions = [
        *(V.values()), A+"realtime_response_v0/", P, A+"pump_comb_crossday_20261130/",
        A+"pump_comb_audit_20261130/", A+"pump_onoff_evidence_20261126/", A+"battery_20261120/",
        A+"battery_20261120/ch8_triggered_stack/", A+"battery_20261120/reference_search/",
        A+"battery_haishi_20261125/", B, D, S, SEA30, A+"right_front_array_20261129/",
        A+"seawater_tank_20261126/", A+"cathodic_mentor_methods_v1/", A+"narrowband_transfer_20261124/electro/",
        A+"tank_tc2_lowkv_audit_20261127/", T, A+"tank_timed_20261125/", A+"tank_wavelet_array_20261125/",
        SMU, E+"20261117_needle/", E+"202611_tank_e/", E+"20261111_pump/", E+"20261112_pump/",
        E+"20260921_switching/", E+"20260811/", E+"20260811_2/", M, E+"lab_metadata/catalog.json",
    ]
    for rel in decisions:
        f = ROOT / rel
        if f.is_file():
            yield f
            continue
        files = f.rglob("*") if rel.startswith(tuple(V.values())) else f.glob("*")
        for p in sorted(files):
            if p.is_file() and p.suffix.lower() in (".csv",".json",".jsonl",".md",".txt") and "cache" not in p.parts:
                yield p
    yield from sorted((ROOT / P / "records").glob("*.json"))
    yield from sorted((ROOT / P / "records").glob("*.csv"))
    for f in ("leave_day_out.png",):
        yield ROOT / P / f
    yield from sorted((ROOT / E / "realtime_response").glob("*.*"))
    yield from sorted((ROOT / "otherprompts").glob("TC2*.zip"))
    yield from sorted((ROOT / "tests").glob("test_realtime_response_*.py"))
    for pattern in ("pump_comb*.py","pump_expand*.py","pump_run_moments_energy.py","shape_plots.py","shape_preprocess.py",
                    "tdms_preflight.py","lab_raw_paths.py","audit_comb_retention_and_boundaries.py","*_20261111_pump.py",
                    "analyze_20261112_pump.py","sjq_pulse_verify.py","sjq_audit_summary.py",
                    "audit_battery_comb_phase_break.py","sjq_signal_audit.py","audit_42k_cross_campaign.py",
                    "battery_narrowband_realtime_report.py","narrowband_transfer*.py","seawater_20261126*.py"):
        yield from sorted((ROOT/"scripts").glob(pattern))
    yield from (ROOT/f for f in ("requirements.txt","requirements-research.txt","scripts/package_response_performance_audit.py"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Output exists; choose a different archive.")
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        counts = build(base)
        audit_doc = ROOT/"docs/response_performance_audit_round1.md"
        with ZipFile(output, "x", ZIP_DEFLATED, compresslevel=5) as archive:
            archive.write(audit_doc, "README_zh.md")
            archive.writestr("00_row_counts.json", json.dumps(counts, indent=2))
            for p in sorted(base.rglob("*.csv")):
                archive.write(p, p.relative_to(base).as_posix())
            for p in sorted(set(inputs())):
                archive.write(p, "original/" + p.relative_to(ROOT).as_posix())
        with ZipFile(output) as archive:
            assert archive.testzip() is None
            assert not any(Path(n).suffix.lower() in (".tdms", ".tdms_index") for n in archive.namelist())
            assert len(archive.namelist()) == len(set(archive.namelist()))
            print(json.dumps(counts | {"zip_entries": len(archive.namelist()),"zip_bytes": output.stat().st_size}, indent=2))


if __name__ == "__main__":
    main()
