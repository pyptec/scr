"""Generate an isolated synthetic J1939 recorder database; never opens CAN or AWS."""
from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from j1939.engine_detector import DetectorConfig, RpmSample
from j1939.engine_recorder import EngineRecorder, RecorderConfig
from j1939.engine_store import EngineStore


class SyntheticClock:
    def __init__(self):
        self.seconds = 0
        self.start = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def monotonic(self): return self.seconds
    def utcnow(self): return self.start + timedelta(seconds=self.seconds)
    def advance(self, seconds): self.seconds += seconds


def generate(path: Path):
    path = path.resolve()
    if path.exists():
        raise FileExistsError('Output must be a new database')
    if not path.parent.is_dir():
        raise ValueError('Output directory must already exist')
    clock = SyntheticClock()
    cfg = DetectorConfig('DEMO-generator', 234, 600, 100, 3000, 3, 3, 2, 2, 5, 2, 1)
    store = EngineStore(path)
    store.migrate(create=True)
    recorder = EngineRecorder(RecorderConfig('DEMO-gateway', cfg, enabled=True), clock, store)
    samples = []
    for rpm in (0, 0, 0, 800, 1500, 1800, 1800, 1850, 2100, 1800, 1800, 0, 0, 0):
        clock.advance(1)
        sample = RpmSample(clock.utcnow(), rpm, 234, 'DEMO-generator')
        assert recorder.offer(sample, evidence_ref='synthetic:08c16')
        recorder.flush()
        while recorder.drain_once(): pass
        if recorder.last_error:
            raise RuntimeError(recorder.last_error)
        samples.append((clock.utcnow().isoformat(), rpm))
    clock.advance(6)
    recorder.poll()
    while recorder.drain_once(): pass
    if recorder.last_error:
        raise RuntimeError(recorder.last_error)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute('CREATE TABLE j1939_demo_marker (kind TEXT PRIMARY KEY CHECK(kind = "SYNTHETIC_08C16"))')
        conn.execute('INSERT INTO j1939_demo_marker VALUES (?)', ('SYNTHETIC_08C16',))
        conn.execute('CREATE TABLE j1939_demo_rpm (timestamp_utc TEXT PRIMARY KEY, rpm REAL NOT NULL, origin TEXT NOT NULL)')
        conn.executemany('INSERT INTO j1939_demo_rpm VALUES (?, ?, ?)', [(stamp, rpm, 'SYNTHETIC') for stamp, rpm in samples])
        conn.execute('CREATE TABLE j1939_demo_electrical (timestamp_utc TEXT PRIMARY KEY, battery_v REAL, frequency_hz REAL, ll12 REAL, ll23 REAL, ll31 REAL, ln1 REAL, ln2 REAL, ln3 REAL, overspeed TEXT NOT NULL, origin TEXT NOT NULL)')
        states = ('NORMAL','NORMAL','NORMAL','NORMAL','NORMAL','NORMAL','NORMAL','WARNING','ACTIVE','RECOVERING','NORMAL','NORMAL','NORMAL','NORMAL')
        for (stamp, rpm), state in zip(samples, states):
            running = rpm >= 600
            conn.execute('INSERT INTO j1939_demo_electrical VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                         (stamp, 26.4, 60.0 if running else 0.0,
                          208.0 if running else 0.0, 207.0 if running else 0.0, 209.0 if running else 0.0,
                          120.0 if running else 0.0, 119.5 if running else 0.0, 120.5 if running else 0.0,
                          state, 'SYNTHETIC_FIXTURE'))
        conn.commit()
        assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        events = [r[0] for r in conn.execute('SELECT event_type FROM j1939_engine_events ORDER BY rowid')]
        sessions = conn.execute('SELECT status, duration_seconds FROM j1939_engine_sessions').fetchall()
    if events.count('START') != 1 or events.count('STOP') != 1 or 'COMM_LOST' not in events:
        raise RuntimeError(f'Unexpected synthetic event sequence: {events}')
    return events, sessions


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New isolated SQLite file; never an existing file')
    args = parser.parse_args()
    events, sessions = generate(args.output)
    print('SYNTHETIC ONLY', 'events=', events, 'sessions=', sessions)
