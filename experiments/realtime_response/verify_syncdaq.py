"""Collect read-only live timing evidence and check it against the finalized TDMS."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic

from .replay import replay_frames


def utc():
    return datetime.now(timezone.utc)


def stamp(value):
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("The active marker must include a UTC offset")
    return result


def fingerprint(window):
    return sha256(json.dumps(window, sort_keys=True, allow_nan=False).encode()).hexdigest()


def capture(path, journal, duration, config):
    started = monotonic()
    latest = {"state": None, "readable_through_s": 0.0}
    last_wait_s = None
    with journal.open("x", encoding="utf-8") as f:
        def record(kind, **fields):
            f.write(json.dumps(dict(kind=kind, utc=utc().isoformat(), **fields), allow_nan=False) + "\n")
            f.flush()

        def status(state, reason, available, acquisition_start):
            nonlocal last_wait_s
            if state == "waiting" and available > 0:
                last_wait_s = available
            data = dict(state=state, reason=reason, readable_through_s=available,
                        after_catchup=last_wait_s is not None and available > last_wait_s)
            if latest != data:
                latest.clear()
                latest.update(data)
                record("source", **data)

        record("session", source=str(path.resolve()), duration_limit_s=duration, config=config)
        result = "source_closed"
        try:
            with closing(replay_frames(path, follow=True, cancelled=lambda: monotonic() - started >= duration,
                                       source_status=status, **config)) as stream:
                for row in stream:
                    if row["record"] == "header":
                        record("channels", sample_rate=row["config"]["fs"], channels=row["channels"])
                    if row["record"] == "reference":
                        record("reference", seconds=row["seconds"], channels=row["channels"])
                    if row["record"] == "window":
                        record("window", end_s=row["end_s"], digest=fingerprint(row), pump=row["pump"],
                               events=[e["kind"] for e in row["events"] if e["status"] == "rule_match"],
                               **latest)
        except InterruptedError:
            result = "time_limit"
        except KeyboardInterrupt:
            result = "operator_ended_monitor"
        except Exception as exc:
            record("end", status="error", error=str(exc))
            raise
        record("end", status=result)


def compare(path, journal, active_marker=None):
    with journal.open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    if not rows or rows[0]["kind"] != "session" or Path(rows[0]["source"]) != path.resolve():
        raise ValueError("Select the same recording used to create the live journal")
    live = [row for row in rows if row["kind"] == "window"]
    matches, mismatched, later, seen = 0, [], 0, 0
    for row in replay_frames(path, **rows[0]["config"]):
        if row["record"] != "window":
            continue
        if seen < len(live):
            observed = live[seen]
            if row["end_s"] != observed["end_s"] or fingerprint(row) != observed["digest"]:
                mismatched.append(observed["end_s"])
            else:
                matches += 1
        else:
            later += 1
        seen += 1
    if seen < len(live):
        mismatched.extend(row["end_s"] for row in live[seen:])
    before = [row for row in rows if active_marker is not None and stamp(row["utc"]) < active_marker]
    resumed = [row for row in before if row["kind"] == "source" and row["after_catchup"]]
    decisions = Counter(e for row in before if row["kind"] == "window" for e in row["events"])
    decisions_from_new_data = Counter(e for row in before if row["kind"] == "window" and row["after_catchup"]
                                      for e in row["events"])
    file_window_advance = round(resumed[-1]["readable_through_s"] - resumed[0]["readable_through_s"], 6) if resumed else 0.
    return dict(live_windows=len(live), matching_windows=matches, mismatched_windows_s=mismatched,
                offline_only_windows=later, journal_end=rows[-1].get("status") if rows[-1]["kind"] == "end" else None,
                active_marker_used=active_marker is not None, readable_after_catchup_updates=len(resumed),
                readable_after_catchup_span_s=file_window_advance, rule_matches_before_active_marker=dict(decisions),
                rule_matches_after_catchup_before_active_marker=dict(decisions_from_new_data))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode", required=True)
    c = modes.add_parser("capture", help="Observe an explicitly selected short test while SyncDAQ writes it")
    r = modes.add_parser("compare", help="Compare against the same file after stopping SyncDAQ recording")
    for sub in (c, r):
        sub.add_argument("file", type=Path)
        sub.add_argument("--journal", required=True, type=Path)
    c.add_argument("--wall-seconds", type=int, choices=range(1, 601), default=60, metavar="1-600")
    ref = c.add_mutually_exclusive_group(required=True)
    ref.add_argument("--background-prefix", type=float)
    ref.add_argument("--background", type=lambda v: str(Path(v).resolve()))
    c.add_argument("--reference-limit", type=float)
    c.add_argument("--pump-model", type=lambda v: str(Path(v).resolve()))
    c.add_argument("--pump-stop-prefix", type=float)
    c.add_argument("--ch6-profile", action="store_true")
    r.add_argument("--known-still-recording-utc", type=stamp)
    a = p.parse_args()
    if a.mode == "capture":
        options = {k: v for k, v in vars(a).items() if k not in ("mode", "file", "journal", "wall_seconds")}
        capture(a.file, a.journal, a.wall_seconds, options)
    else:
        result = compare(a.file, a.journal, a.known_still_recording_utc)
        print(json.dumps(result, indent=2, allow_nan=False))
        if not result["live_windows"] or result["mismatched_windows_s"] or result["journal_end"] in (None, "error"):
            raise SystemExit(2)


if __name__ == "__main__":
    main()
