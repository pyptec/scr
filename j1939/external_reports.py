"""Explicit local administration of external maintenance reports; never CAN events."""
import math
import uuid
from datetime import datetime, timezone
from .engine_store import EngineStore, utc_text


def register_report(database, *, session_id, source, previous_hours, posterior_hours,
                    reported_start=None, start_precision="unknown", previous_at=None,
                    posterior_at=None, responsible=None, note=None):
    if not isinstance(session_id, str) or not session_id or not isinstance(source, str) or not source.strip():
        raise ValueError("session and source required")
    if start_precision not in ("unknown", "approximate", "exact"):
        raise ValueError("invalid precision")
    if (reported_start is None) != (start_precision == "unknown"):
        raise ValueError("start and precision must agree")
    values = (previous_hours, posterior_hours)
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0 for x in values) or posterior_hours < previous_hours:
        raise ValueError("invalid reported meter values")
    for value in (reported_start, previous_at, posterior_at):
        if value is not None and (not isinstance(value, datetime) or value.utcoffset() is None):
            raise ValueError("timestamps require timezone")
    if previous_at is not None and posterior_at is not None and posterior_at < previous_at:
        raise ValueError("invalid reading chronology")
    for value, limit in ((source, 120), (responsible, 120), (note, 2000)):
        if value is not None and (not isinstance(value, str) or len(value) > limit):
            raise ValueError("invalid text")
    report_id = str(uuid.uuid4())
    with EngineStore(database)._transaction() as c:
        if not c.execute("SELECT 1 FROM j1939_engine_sessions WHERE session_id=?", (session_id,)).fetchone():
            raise ValueError("unknown session")
        c.execute("INSERT INTO j1939_external_reports VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  (report_id, session_id, source.strip(), utc_text(datetime.now(timezone.utc)),
                   utc_text(reported_start) if reported_start else None, start_precision,
                   float(previous_hours), float(posterior_hours),
                   utc_text(previous_at) if previous_at else None,
                   utc_text(posterior_at) if posterior_at else None, responsible, note))
    return report_id
