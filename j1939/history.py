"""Read-only views of existing engine sessions and event snapshots."""
from contextlib import closing
import json
import hashlib
import math
import os
from pathlib import Path
from datetime import datetime, timedelta, timezone
import sqlite3
from datetime import date as calendar_date


def maintenance(path, start_date=None, end_date=None):
    """Read sessions by Colombia calendar date of confirmed start or first observation."""
    try:
        start = calendar_date.fromisoformat(start_date) if start_date else None
        end = calendar_date.fromisoformat(end_date) if end_date else None
    except (ValueError, TypeError):
        raise ValueError('invalid date')
    if start and end and start > end:
        raise ValueError('invalid date range')
    # Colombia is UTC-05:00; bounds are inclusive local days, exclusive end.
    zone = timezone(timedelta(hours=-5))
    try:
        lower = datetime.combine(start, datetime.min.time(), zone).astimezone(timezone.utc).isoformat() if start else None
        upper = (datetime.combine(end, datetime.min.time(), zone) + timedelta(days=1)).astimezone(timezone.utc).isoformat() if end else None
    except OverflowError:
        raise ValueError('date out of range')
    query = "SELECT equipment_id,started_at_utc,ended_at_utc,observed_from_utc,status,quality,duration_seconds,verified_seconds,start_event_id,stop_event_id FROM j1939_engine_sessions WHERE 1=1"
    args = []
    if lower:
        query += " AND julianday(COALESCE(started_at_utc,observed_from_utc)) >= julianday(?)"
        args.append(lower)
    if upper:
        query += " AND julianday(COALESCE(started_at_utc,observed_from_utc)) < julianday(?)"
        args.append(upper)
    query += " ORDER BY COALESCE(started_at_utc,observed_from_utc) DESC, session_id DESC LIMIT 10001"
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = [dict(row) for row in conn.execute(query, args)]
    if len(rows) > 10000:
        raise ValueError('range exceeds 10000 sessions; narrow dates')
    return {'sessions': rows, 'confirmed_starts': sum(bool(r['start_event_id']) for r in rows),
            'verified_seconds': sum(r['verified_seconds'] or 0 for r in rows),
            'date_basis': 'confirmed_start_or_first_observation', 'timezone': 'America/Bogota'}


def sessions(path, limit=20, offset=0):
    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("invalid pagination")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        rows = c.execute("SELECT * FROM j1939_engine_sessions ORDER BY observed_from_utc DESC, session_id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        grouped = {"gaps": {}, "evidence": {}, "reports": {}}
        if rows:
            ids = [row["session_id"] for row in rows]
            placeholders = ",".join("?" for _ in ids)
            queries = [("gaps", "j1939_observation_gaps", "started_at_utc ASC"),
                       ("evidence", "j1939_evidence_segments", "started_at_utc ASC"),
                       ("reports", "j1939_external_reports", "registered_at_utc DESC, report_id DESC")]
            for key, table, ordering in queries:
                if table in tables:
                    for item in c.execute(f"SELECT * FROM {table} WHERE session_id IN ({placeholders}) ORDER BY {ordering}", ids):
                        grouped[key].setdefault(item["session_id"], []).append(dict(item))
        return [_detail(c, row, tables=tables, grouped=grouped) for row in rows]


def detail(path, session_id):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        row = c.execute("SELECT * FROM j1939_engine_sessions WHERE session_id=?", (session_id,)).fetchone()
        if row is None:
            return None
        return _detail(c, row)


def _verified_snapshot(event, key, pgn, spn, unit, confidence="CONFIRMED"):
    """Return a verified v2 measurement with provenance."""
    try:
        snap = json.loads(event["evidence_ref"] or "{}")
        if snap.get("kind") != "j1939_signal_snapshot_v2":
            return None
        evaluated = datetime.fromisoformat(snap["evaluatedAtUtc"].replace("Z", "+00:00"))
        event_time = datetime.fromisoformat(event["timestamp_utc"].replace("Z", "+00:00"))
        limit = snap["maxSampleAgeSeconds"]
        if (evaluated.utcoffset() is None or event_time.utcoffset() is None or evaluated > event_time
                or isinstance(limit, bool) or not isinstance(limit, (int, float))
                or not math.isfinite(limit) or limit <= 0):
            return None
        valid = []
        for sample in snap.get("signals", []):
            if not isinstance(sample, dict):
                continue
            value = sample.get("value")
            if (sample.get("key") != key or sample.get("pgn") != pgn
                    or sample.get("spn") != spn or sample.get("sourceAddress") != 0xEA
                    or sample.get("unit") != unit or sample.get("available") is not True
                    or sample.get("quality") != "GOOD" or sample.get("confidence") != confidence
                    or isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or (key in ("engine_total_hours", "dc_voltage_field_1") and value < 0)
                    or (key == "coolant_temperature" and not -40 <= value <= 210)):
                continue
            stamp = datetime.fromisoformat(sample["timestampUtc"].replace("Z", "+00:00"))
            if stamp.utcoffset() is not None and 0 <= (evaluated - stamp).total_seconds() <= limit:
                valid.append((stamp, {"value": value, "timestamp_utc": sample["timestampUtc"],
                                      "event_id": event["event_id"], "event_type": event["event_type"],
                                      "source": "event_snapshot_v2", "source_address": 234, "pgn": pgn,
                                      "spn": spn, "unit": unit, "quality": sample["quality"],
                                      "confidence": sample["confidence"], "max_age_seconds": limit,
                                      "ecu_name": sample.get("ecuName") if isinstance(sample.get("ecuName"), str) else None}))
        return max(valid, key=lambda x: x[0]) if valid else None
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return None


def _hourmeter_snapshot(event):
    return _verified_snapshot(event, "engine_total_hours", 0xFEE5, 247, "h")


def _hourmeter_history(c, row, window_seconds=3600, *, tables=None):
    result = {"start": None, "stop": None, "prior": None, "posterior": None, "delta": None,
              "continuity": "CONTINUIDAD_NO_DETERMINADA", "delta_reason": "identidad_ecu_no_acreditada"}
    try:
        reference = row["started_at_utc"] if row["start_event_id"] and row["started_at_utc"] else row["observed_from_utc"]
        first = datetime.fromisoformat(reference.replace("Z", "+00:00"))
        stop = datetime.fromisoformat(row["ended_at_utc"].replace("Z", "+00:00")) if row["ended_at_utc"] and row["stop_event_id"] else None
        bound_end = stop or datetime.fromisoformat(row["observed_until_utc"].replace("Z", "+00:00"))
        if first.utcoffset() is None or bound_end.utcoffset() is None or bound_end < first:
            return result
    except (AttributeError, TypeError, ValueError):
        return result
    if isinstance(window_seconds, bool) or not isinstance(window_seconds, (int, float)) or not math.isfinite(window_seconds) or not 0 < window_seconds <= 86400:
        raise ValueError("invalid hourmeter observation window")
    result["reference_kind"] = "confirmed_start" if row["start_event_id"] and row["started_at_utc"] else "first_observed_running"
    result["window_seconds"] = window_seconds
    previous = c.execute("SELECT MAX(COALESCE(ended_at_utc, observed_until_utc)) FROM j1939_engine_sessions WHERE gateway_id=? AND equipment_id=? AND session_id!=? AND observed_from_utc<?", (row["gateway_id"], row["equipment_id"], row["session_id"], reference)).fetchone()[0]
    following = c.execute("SELECT MIN(COALESCE(started_at_utc, observed_from_utc)) FROM j1939_engine_sessions WHERE gateway_id=? AND equipment_id=? AND session_id!=? AND observed_from_utc>?", (row["gateway_id"], row["equipment_id"], row["session_id"], row["observed_from_utc"])).fetchone()[0]
    try:
        previous = datetime.fromisoformat(previous.replace("Z", "+00:00")) if previous else None
        following = datetime.fromisoformat(following.replace("Z", "+00:00")) if following else None
        if (previous and previous.utcoffset() is None) or (following and following.utcoffset() is None):
            return result
    except (AttributeError, TypeError, ValueError):
        return result
    lower = (first - timedelta(seconds=window_seconds)).astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    upper = (bound_end + timedelta(seconds=window_seconds)).astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    prior = []; posterior = []; coolant = []; dc_samples = []; meter_samples = []
    params = (row["gateway_id"], row["equipment_id"], lower, upper)
    events = list(c.execute("SELECT event_id,event_type,timestamp_utc,evidence_ref FROM j1939_engine_events WHERE gateway_id=? AND equipment_id=? AND timestamp_utc>=? AND timestamp_utc<=? ORDER BY timestamp_utc, event_id", params))
    if tables is None:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "j1939_signal_observations" in tables:
        events.extend(c.execute("SELECT batch_id AS event_id,'BATCH_SAMPLE' AS event_type,timestamp_utc,evidence_ref FROM j1939_signal_observations WHERE gateway_id=? AND equipment_id=? AND timestamp_utc>=? AND timestamp_utc<=?", params))
    for event in events:
        temperature = _verified_snapshot(event, "coolant_temperature", 0xFEEE, 110, "°C")
        if temperature:
            coolant.append(temperature)
        voltage = _verified_snapshot(event, "dc_voltage_field_1", 0xFEF7, None, "V", "PROBABLE")
        if voltage:
            dc_samples.append(voltage)
        reading = _hourmeter_snapshot(event)
        if not reading:
            continue
        stamp, sample = reading
        meter_samples.append(reading)
        if event["event_id"] == row["start_event_id"] and event["event_type"] == "START":
            result["start"] = sample
        if event["event_id"] == row["stop_event_id"] and event["event_type"] == "STOP":
            result["stop"] = sample
        if first - timedelta(seconds=window_seconds) <= stamp <= first and (previous is None or stamp > previous):
            prior.append(reading)
        if stop is not None and stop < stamp <= stop + timedelta(seconds=window_seconds) and (following is None or stamp < following):
            posterior.append(reading)
    if prior:
        result["prior"] = max(prior, key=lambda x: x[0])[1]
    if posterior:
        result["posterior"] = min(posterior, key=lambda x: x[0])[1]
    initial = [x for x in coolant if x[0] <= first and (first - x[0]).total_seconds() <= x[1]["max_age_seconds"]]
    final = [x for x in coolant if stop and x[0] <= stop and (stop - x[0]).total_seconds() <= x[1]["max_age_seconds"]]
    inside = [x for x in coolant if first <= x[0] <= bound_end]
    result["coolant"] = {"first": max(initial, key=lambda x: x[0])[1] if initial else None,
                          "last": max(final, key=lambda x: x[0])[1] if final else None,
                          "maximum": max(inside, key=lambda x: x[1]["value"])[1] if inside else None,
                          "first_observed": min(inside, key=lambda x: x[0])[1] if inside else None,
                          "last_observed": max(inside, key=lambda x: x[0])[1] if inside else None}
    inside_dc = [x for x in dc_samples if first <= x[0] <= bound_end]
    dc_names = {sample[1]["ecu_name"] for sample in inside_dc if sample[1]["ecu_name"]}
    if len(dc_names) > 1:
        inside_dc = []  # SA reutilizada por más de una identidad: no mezclar.
    result["dc_voltage"] = {"first": min(inside_dc, key=lambda x: x[0])[1] if inside_dc else None,
                            "minimum": min(inside_dc, key=lambda x: x[1]["value"])[1] if inside_dc else None,
                            "last": max(inside_dc, key=lambda x: x[0])[1] if inside_dc else None}
    a, b = result["prior"], result["posterior"]
    result["estimated_delta"] = None
    if a and b:
        first_stamp = datetime.fromisoformat(a["timestamp_utc"].replace("Z", "+00:00"))
        last_stamp = datetime.fromisoformat(b["timestamp_utc"].replace("Z", "+00:00"))
        between = sorted((x for x in meter_samples if first_stamp <= x[0] <= last_stamp), key=lambda x: x[0])
        names = {x[1]["ecu_name"] for x in between if x[1]["ecu_name"]}
        decreased = any(y[1]["value"] < x[1]["value"] for x, y in zip(between, between[1:]))
        if b["value"] < a["value"] or decreased or len(names) > 1:
            result["continuity"] = "DISCONTINUIDAD_DETECTADA"
            result["delta_reason"] = "contador_decreciente_o_identidad_incompatible"
        elif a["source_address"] == b["source_address"]:
            result["estimated_delta"] = b["value"] - a["value"]
            result["estimate_status"] = "ESTIMACION_NO_VERIFICADA"
    # Address EA alone cannot establish ECU identity or exclude an unseen reset.
    # No currently persisted data support CONTINUIDAD_VERIFICADA.
    return result


def _detail(c, row, *, tables=None, grouped=None):
    session_id = row["session_id"]
    if tables is None:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    result = dict(row)
    result["observation_gaps"] = grouped["gaps"].get(session_id, []) if grouped is not None else [dict(x) for x in c.execute("SELECT * FROM j1939_observation_gaps WHERE session_id=? ORDER BY started_at_utc", (session_id,))]
    # Context only: no UPDATE and no inferred session_id. The unlinked gap must
    # close at the exact reconciliation event that opened this session.
    result["prior_observation_context"] = []
    if row["start_event_id"] is None and session_id.endswith(":session"):
        reconcile_id = session_id[:-len(":session")] + ":reconciled"
        event = c.execute("""SELECT timestamp_utc, observed_at_utc FROM j1939_engine_events
                          WHERE event_id=? AND gateway_id=? AND equipment_id=?
                          AND event_type='STATE_RECONCILED' AND current_state='RUNNING'""",
                          (reconcile_id, row["gateway_id"], row["equipment_id"])).fetchone()
        if event and event["observed_at_utc"] == row["observed_from_utc"]:
            candidates = c.execute("""SELECT * FROM j1939_observation_gaps
                      WHERE gateway_id=? AND equipment_id=? AND session_id IS NULL
                      AND recovered_at_utc=?""", (row["gateway_id"], row["equipment_id"], event["timestamp_utc"])).fetchall()
            try:
                first = datetime.fromisoformat(row["observed_from_utc"].replace("Z", "+00:00"))
                end = datetime.fromisoformat(event["timestamp_utc"].replace("Z", "+00:00"))
                if first.utcoffset() is not None and end.utcoffset() is not None and 0 <= (end-first).total_seconds() <= 2:
                    for gap in candidates:
                        start = datetime.fromisoformat(gap["started_at_utc"].replace("Z", "+00:00"))
                        if start.utcoffset() is not None and 0 <= (first-start).total_seconds() <= 300:
                            result["prior_observation_context"].append(dict(gap))
            except (TypeError, ValueError, AttributeError):
                pass
    result["events"] = []
    for event_id in (row["start_event_id"], row["stop_event_id"]):
        if event_id:
            event = c.execute("SELECT * FROM j1939_engine_events WHERE event_id=?", (event_id,)).fetchone()
            if event:
                result["events"].append(dict(event))
    result["evidence"] = []
    if "j1939_evidence_segments" in tables:
        result["evidence"] = grouped["evidence"].get(session_id, []) if grouped is not None else [dict(x) for x in c.execute("SELECT * FROM j1939_evidence_segments WHERE session_id=? ORDER BY started_at_utc", (session_id,))]
    # Event snapshots are evidence, not interpolated samples. Only accept EA and
    # the recorded availability decision made at event time.
    result["event_measurements"] = {}
    legacy_freshness_unknown = False
    expected = {"engine_speed": 0xF004, "coolant_temperature": 0xFEEE,
                "engine_total_hours": 0xFEE5, "dc_voltage_field_1": 0xFEF7}
    for event in result["events"]:
        readings = {}
        try:
            snapshot = json.loads(event["evidence_ref"] or "{}")
            if snapshot.get("kind") in ("j1939_signal_snapshot_v1", "j1939_signal_snapshot_v2"):
                if snapshot.get("kind") == "j1939_signal_snapshot_v1":
                    legacy_freshness_unknown = True
                for sample in snapshot.get("signals", []):
                    if (isinstance(sample, dict) and sample.get("sourceAddress") == 0xEA
                            and expected.get(sample.get("key")) == sample.get("pgn")
                            and sample.get("available") is True and sample.get("quality") == "GOOD"
                            and sample.get("confidence") == ("PROBABLE" if sample.get("key") == "dc_voltage_field_1" else "CONFIRMED")):
                        try:
                            sample_time = datetime.fromisoformat(sample["timestampUtc"].replace("Z", "+00:00"))
                            event_time = datetime.fromisoformat(event["timestamp_utc"].replace("Z", "+00:00"))
                            valid_time = (sample_time.utcoffset() is not None and event_time.utcoffset() is not None
                                          and sample_time <= event_time)
                            if valid_time and snapshot.get("kind") == "j1939_signal_snapshot_v2":
                                evaluated = datetime.fromisoformat(snapshot["evaluatedAtUtc"].replace("Z", "+00:00"))
                                limit = snapshot["maxSampleAgeSeconds"]
                                valid_time = (evaluated.utcoffset() is not None and evaluated <= event_time
                                              and isinstance(limit, (int, float)) and not isinstance(limit, bool)
                                              and math.isfinite(limit) and limit > 0
                                              and 0 <= (evaluated - sample_time).total_seconds() <= limit)
                            if valid_time:
                                readings[sample["key"]] = sample
                        except (KeyError, TypeError, ValueError, AttributeError):
                            continue
        except (TypeError, ValueError, AttributeError):
            pass
        result["event_measurements"][event["event_type"]] = readings
    for position, event_type in (("first", "START"), ("last", "STOP")):
        sample = result["event_measurements"].get(event_type, {}).get("coolant_temperature")
        result["coolant_" + position] = sample.get("value") if sample else None
    result["rpm_max"] = None
    if "j1939_session_summary" in tables:
        peak = c.execute("SELECT rpm_max FROM j1939_session_summary WHERE session_id=? AND source_address=234 AND pgn=61444", (session_id,)).fetchone()
        if peak:
            result["rpm_max"] = peak[0]
    a, b = row["initial_hourmeter"], row["final_hourmeter"]
    raw_window = os.getenv("J1939_HISTORY_WINDOW_SECONDS", "3600")
    try:
        window = float(raw_window)
    except ValueError:
        window = 3600
    if not math.isfinite(window) or not 0 < window <= 86400:
        window = 3600
    result["hourmeter_observations"] = _hourmeter_history(c, row, window, tables=tables)
    result["hourmeter_delta"] = result["hourmeter_observations"]["delta"]
    result["external_reports"] = []
    if "j1939_external_reports" in tables:
        result["external_reports"] = grouped["reports"].get(session_id, []) if grouped is not None else [dict(r) for r in c.execute("SELECT * FROM j1939_external_reports WHERE session_id=? ORDER BY registered_at_utc DESC, report_id DESC", (session_id,))]
    result["external_reported_delta"] = None
    if result["external_reports"]:
        report = result["external_reports"][0]
        result["external_reported_delta"] = report["posterior_hours"] - report["previous_hours"]
    result["coolant_observations"] = result["hourmeter_observations"].get("coolant", {})
    result["dc_voltage_observations"] = result["hourmeter_observations"].get("dc_voltage", {})
    result["coolant_max"] = (result["coolant_observations"].get("maximum") or {}).get("value")
    reference = row["started_at_utc"] if row["start_event_id"] and row["started_at_utc"] else row["observed_from_utc"]
    result["elapsed_seconds"] = None
    result["elapsed_reference"] = "confirmed_start" if row["start_event_id"] and row["started_at_utc"] else "first_observed_running"
    if row["stop_event_id"] and row["ended_at_utc"]:
        try:
            begin = datetime.fromisoformat(reference.replace("Z", "+00:00"))
            end = datetime.fromisoformat(row["ended_at_utc"].replace("Z", "+00:00"))
            if begin.utcoffset() is not None and end.utcoffset() is not None and end >= begin:
                result["elapsed_seconds"] = (end - begin).total_seconds()
        except (TypeError, ValueError, AttributeError):
            pass
    result["warnings"] = []
    if legacy_freshness_unknown:
        result["warnings"].append("legacy_snapshot_freshness_limit_unknown")
    if result["rpm_max"] is None:
        result["warnings"].append("rpm_max_not_recorded")
    else:
        result["warnings"].append("rpm_max_persisted_samples_only")
    if result["coolant_first"] is None or result["coolant_last"] is None:
        result["warnings"].append("coolant_snapshot_unavailable")
    if not row["start_event_id"]:
        result["warnings"].append("unconfirmed_start")
    if result["observation_gaps"]:
        result["warnings"].append("observation_gaps")
    if result["prior_observation_context"]:
        result["warnings"].append("unlinked_prior_observation_context")
    if not result["evidence"] or any(e["integrity"] != "COMPLETE" for e in result["evidence"]):
        result["warnings"].append("raw_evidence_incomplete_or_missing")
    if a is not None and b is not None and b < a:
        result["warnings"].append("hourmeter_decreased")
    return result


def verify_evidence(segment, *, max_bytes=64 * 1024 * 1024):
    """Explicit read-only check; a checksum match never changes temporal integrity."""
    result = {"exists": False, "size_match": None, "sha256_match": None,
              "computed_sha256": None, "temporal_integrity": segment.get("integrity"),
              "close_reason": segment.get("close_reason"), "warnings": [], "error": None}
    try:
        manifest = json.loads(segment.get("manifest_json") or "{}")
        result["warnings"] = manifest.get("warnings", [])
    except (TypeError, ValueError):
        result["warnings"] = ["invalid_manifest"]
    try:
        path = Path(segment["file_path"])
        with path.open("rb") as stream:
            import os
            before = os.fstat(stream.fileno())
            result["exists"] = True
            result["actual_size"] = before.st_size
            result["size_match"] = before.st_size == segment.get("size_bytes")
            if before.st_size > max_bytes:
                result["error"] = "SIZE_LIMIT_EXCEEDED"
                return result
            digest = hashlib.sha256()
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                digest.update(block)
            after = os.fstat(stream.fileno())
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                result["error"] = "FILE_CHANGED_DURING_CHECK"
                return result
            result["computed_sha256"] = digest.hexdigest()
            if segment.get("sha256"):
                result["sha256_match"] = result["computed_sha256"] == segment["sha256"].lower()
    except FileNotFoundError:
        result["error"] = "FILE_NOT_FOUND"
    except (OSError, KeyError, TypeError, ValueError):
        result["error"] = "FILE_UNREADABLE"
    return result


def verify_registered_evidence(database, session_id, segment_id, raw_directory, *, max_bytes=64 * 1024 * 1024, max_seconds=2.0):
    """Check one DB-registered RAW under a trusted directory, without following links.

    Platforms without secure directory-relative opening fail closed.
    """
    import os
    import re
    import stat
    import time
    if not re.fullmatch(r"[A-Za-z0-9:_-]{1,160}", session_id) or not re.fullmatch(r"[A-Za-z0-9:_-]{1,160}", segment_id):
        raise ValueError("invalid identifier")
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        row = c.execute("SELECT * FROM j1939_evidence_segments WHERE session_id=? AND segment_id=?", (session_id, segment_id)).fetchone()
    if row is None:
        return None
    segment = dict(row)
    result = {"segment_id": segment_id, "exists": False, "size_match": None,
              "sha256_match": None, "computed_sha256": None,
              "temporal_integrity": segment["integrity"], "close_reason": segment["close_reason"], "error": None}
    try:
        manifest = json.loads(segment["manifest_json"] or "{}")
        result["warnings"] = manifest.get("warnings", []) if isinstance(manifest, dict) else ["invalid_manifest"]
    except (TypeError, ValueError):
        result["warnings"] = ["invalid_manifest"]
    root = Path(raw_directory).resolve()
    target = Path(segment["file_path"])
    if (not target.is_absolute() or target.parent.resolve() != root
            or not re.fullmatch(r"j1939_auto_[a-f0-9]{32}_[a-f0-9]{32}\.txt(?:\.partial)?", target.name)):
        result["error"] = "PATH_NOT_AUTHORIZED"
        return result
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        result["error"] = "SECURE_OPEN_UNSUPPORTED"
        return result
    directory_fd = file_fd = None
    try:
        directory_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        file_fd = os.open(target.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
        before = os.fstat(file_fd)
        if not stat.S_ISREG(before.st_mode):
            result["error"] = "NOT_REGULAR_FILE"
            return result
        result["exists"] = True
        result["size_match"] = before.st_size == segment["size_bytes"]
        if before.st_size > max_bytes:
            result["error"] = "SIZE_LIMIT_EXCEEDED"
            return result
        digest, total, deadline = hashlib.sha256(), 0, time.monotonic() + max_seconds
        while True:
            if time.monotonic() > deadline:
                result["error"] = "TIME_LIMIT_EXCEEDED"
                return result
            block = os.read(file_fd, min(1024 * 1024, max_bytes - total + 1))
            if not block: break
            total += len(block)
            if total > max_bytes:
                result["error"] = "SIZE_LIMIT_EXCEEDED"
                return result
            digest.update(block)
        after = os.fstat(file_fd)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            result["error"] = "FILE_CHANGED_DURING_CHECK"
            return result
        result["computed_sha256"] = digest.hexdigest()
        if segment["sha256"]:
            result["sha256_match"] = result["computed_sha256"] == segment["sha256"].lower()
    except FileNotFoundError:
        result["error"] = "FILE_NOT_FOUND"
    except OSError:
        result["error"] = "FILE_UNREADABLE"
    finally:
        if file_fd is not None: os.close(file_fd)
        if directory_fd is not None: os.close(directory_fd)
    return result
