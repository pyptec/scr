"""Explicit provisioning for a NEW dedicated J1939 database; never touches CAN."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3
import uuid

from j1939.evidence_store import EvidenceStore

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = {
    1: "001_engine_recorder.sql", 2: "002_auto_evidence.sql",
    3: "003_session_summary.sql", 4: "004_signal_observations.sql",
    5: "005_external_reports.sql",
}
REQUIRED = {"j1939_schema_migrations", "j1939_engine_events", "j1939_engine_sessions",
            "j1939_observation_gaps", "j1939_recorder_checkpoint", "j1939_recorder_batches",
            "j1939_evidence_segments", "j1939_session_summary", "j1939_signal_observations",
            "j1939_external_reports"}
REQUIRED_COLUMNS = {
    "j1939_engine_events": {"event_id", "timestamp_utc", "event_type", "rpm", "source_address", "pgn", "spn", "evidence_quality"},
    "j1939_engine_sessions": {"session_id", "start_event_id", "stop_event_id", "started_at_utc", "ended_at_utc", "duration_seconds", "status", "active", "quality"},
    "j1939_recorder_checkpoint": {"gateway_id", "equipment_id", "writer_id", "sequence", "session_id", "needs_reconcile"},
}


def safe_path(path: Path) -> Path:
    if not path.is_absolute() or path.is_symlink() or not path.parent.is_dir():
        raise ValueError("absolute path, existing parent and non-symlink database required")
    resolved = path.resolve()
    if resolved.is_relative_to(ROOT):
        raise ValueError("database must be outside the repository")
    return resolved


def verify(path: Path) -> dict:
    path = safe_path(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)) as c:
        result = c.execute("PRAGMA quick_check").fetchone()[0]
        journal = c.execute("PRAGMA journal_mode").fetchone()[0]
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if result != "ok" or journal.lower() != "wal" or not REQUIRED <= tables:
            raise ValueError("integrity, WAL or expected schema check failed")
        if any(t != "sqlite_sequence" and not t.startswith("j1939_") for t in tables):
            raise ValueError("database is not exclusively J1939")
        for table, required in REQUIRED_COLUMNS.items():
            columns = {row[1] for row in c.execute(f'PRAGMA table_info("{table}")')}
            if not required <= columns:
                raise ValueError("required columns are missing")
        index = c.execute("SELECT sql FROM sqlite_master WHERE type='index' AND name='idx_j1939_one_active_session'").fetchone()
        if not index or "UNIQUE" not in index[0].upper():
            raise ValueError("active session uniqueness index missing")
        versions = dict(c.execute("SELECT version, checksum FROM j1939_schema_migrations"))
        for version, filename in MIGRATIONS.items():
            content = (ROOT / "j1939" / "migrations" / filename).read_text(encoding="utf-8")
            if versions.get(version) != hashlib.sha256(content.encode()).hexdigest():
                raise ValueError("missing migration or checksum mismatch")
        if c.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("foreign key check failed")
        # Verify writer access without committing any rows.
        c.execute("BEGIN IMMEDIATE")
        probe = "j1939_probe_" + uuid.uuid4().hex
        c.execute(f'CREATE TABLE "{probe}" (value INTEGER)')
        c.execute(f'INSERT INTO "{probe}" VALUES (1)')
        if c.execute(f'SELECT value FROM "{probe}"').fetchone() != (1,):
            raise ValueError("write/read probe failed")
        c.rollback()
    return {"journal_mode": journal, "integrity": result, "migrations": sorted(versions)}


def prepare(path: Path) -> dict:
    path = safe_path(path)
    # Refuse every existing path, including an existing production DB.
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    store = EvidenceStore(path)
    store.migrate_evidence()
    store.migrate_external_reports()
    return verify(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "verify"))
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    try:
        print((prepare if args.action == "prepare" else verify)(args.database))
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"J1939 database: {exc}\n")


if __name__ == "__main__":
    main()
