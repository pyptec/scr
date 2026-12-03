"""Synthetic tests for 07W persistence and time windows."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch
from j1939.engine_detector import EngineState
from j1939.engine_store import RecordingBatch
from j1939.evidence_store import EvidenceStore
from j1939.history import detail, _verified_snapshot


def snapshot(stamp, temp=None, hours=None):
    samples=[]
    for key,pgn,spn,unit,value in (("coolant_temperature",0xFEEE,110,"°C",temp),("engine_total_hours",0xFEE5,247,"h",hours)):
        if value is not None:
            samples.append(dict(key=key,pgn=pgn,spn=spn,unit=unit,value=value,sourceAddress=234,
                                available=True,quality="GOOD",confidence="CONFIRMED",timestampUtc=stamp))
    return json.dumps(dict(kind="j1939_signal_snapshot_v2",evaluatedAtUtc=stamp,maxSampleAgeSeconds=5,signals=samples))


class History07WTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"test.sqlite"; self.store=EvidenceStore(self.db)
        self.store.migrate_evidence(create=True)

    def session(self):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO j1939_engine_events(event_id,gateway_id,equipment_id,timestamp_utc,event_type,previous_state,current_state,source_address,reason,evidence_quality,recorded_at_utc) VALUES('stop','g','e','2031-01-02T12:00:00Z','STOP','RUNNING','STOPPED',234,'synthetic','GOOD','2031-01-02T12:00:00Z')")
            c.execute("INSERT INTO j1939_engine_sessions(session_id,gateway_id,equipment_id,stop_event_id,observed_from_utc,observed_until_utc,ended_at_utc,status,active,verified_seconds,quality) VALUES('s','g','e','stop','2031-01-01T10:00:00Z','2031-01-02T12:00:00Z','2031-01-02T12:00:00Z','INDETERMINADA',0,70,'INCOMPLETE')")
            c.commit()

    def record(self, ident, stamp, temp=None, hours=None):
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("INSERT INTO j1939_signal_observations VALUES(?,?,?,?,?,?)",('g','e',stamp[:16],stamp,ident,snapshot(stamp,temp,hours)))
            c.commit()

    def test_migration_idempotent_and_writer_minute_bound(self):
        self.store.migrate_observations(); self.store.migrate_observations()
        t=datetime(2031,1,1,tzinfo=timezone.utc); self.store.begin_run('g','e','writer',t)
        for i in range(2):
            batch=RecordingBatch(batch_id=f'b{i}',writer_id='writer',sequence=i+1,gateway_id='g',equipment_id='e',source_address=234,timestamp_utc=t+timedelta(seconds=i),state=EngineState.STOPPED,last_confirmed_state=EngineState.STOPPED,evidence_ref=snapshot((t+timedelta(seconds=i)).isoformat(),temp=40))
            self.store.apply(batch)
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM j1939_signal_observations').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM j1939_schema_migrations WHERE version=4').fetchone()[0],1)
            self.assertEqual(c.execute('PRAGMA quick_check').fetchone()[0],'ok')
            self.assertEqual(c.execute('PRAGMA journal_mode').fetchone()[0].lower(),'wal')

    def test_storage_quota_is_visible_without_stopping_recorder_writes(self):
        self.store.migrate_observations()
        t=datetime(2031,1,1,tzinfo=timezone.utc); self.store.begin_run('g','e','writer',t)
        with patch('j1939.engine_store.OBSERVATION_MAX_ROWS',1):
            for i in range(2):
                at=t+timedelta(minutes=i)
                batch=RecordingBatch(batch_id=f'q{i}',writer_id='writer',sequence=i+1,gateway_id='g',equipment_id='e',source_address=234,timestamp_utc=at,state=EngineState.STOPPED,last_confirmed_state=EngineState.STOPPED,evidence_ref=snapshot(at.isoformat(),temp=40))
                self.assertTrue(self.store.apply(batch))
        self.assertTrue(self.store.observation_quota_reached)
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM j1939_signal_observations').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM j1939_recorder_batches').fetchone()[0],2)

    def test_quota_survives_restart_and_preserves_existing_samples(self):
        self.store.migrate_observations()
        t=datetime(2031,1,1,tzinfo=timezone.utc); self.store.begin_run('g','e','first',t)
        batch=RecordingBatch(batch_id='q',writer_id='first',sequence=1,gateway_id='g',equipment_id='e',source_address=234,timestamp_utc=t,state=EngineState.STOPPED,last_confirmed_state=EngineState.STOPPED,evidence_ref=snapshot(t.isoformat(),temp=40))
        with patch('j1939.engine_store.OBSERVATION_MAX_ROWS',1):
            self.store.apply(batch)
            self.assertTrue(self.store.observation_quota_reached)
            restarted=EvidenceStore(self.db); restarted.begin_run('g','e','second',t+timedelta(minutes=1))
            self.assertTrue(restarted.observation_quota_reached)
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM j1939_signal_observations').fetchone()[0],1)

    def test_migration_checksum_and_uncommitted_crash(self):
        self.store.migrate_observations()
        script="import os,sqlite3,sys;c=sqlite3.connect(sys.argv[1]);c.execute('BEGIN IMMEDIATE');c.execute(\"INSERT INTO j1939_signal_observations VALUES('g','e','minute','time','b','{}')\");os._exit(0)"
        self.assertEqual(subprocess.run([sys.executable,'-B','-c',script,str(self.db)],timeout=10).returncode,0)
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM j1939_signal_observations').fetchone()[0],0)
            self.assertEqual(c.execute('PRAGMA quick_check').fetchone()[0],'ok')
            c.execute("UPDATE j1939_schema_migrations SET checksum='incorrect' WHERE version=4");c.commit()
        with self.assertRaises(ValueError): self.store.migrate_observations()

    def test_locked_database_rolls_back_and_allows_retry(self):
        self.store.migrate_observations(); self.store.busy_ms=0
        t=datetime(2031,1,1,tzinfo=timezone.utc); self.store.begin_run('g','e','writer',t)
        batch=RecordingBatch(batch_id='blocked',writer_id='writer',sequence=1,gateway_id='g',equipment_id='e',source_address=234,timestamp_utc=t,state=EngineState.STOPPED,last_confirmed_state=EngineState.STOPPED,evidence_ref=snapshot(t.isoformat(),temp=40))
        with closing(sqlite3.connect(self.db,timeout=0)) as lock:
            lock.execute('BEGIN IMMEDIATE')
            with self.assertRaises(sqlite3.OperationalError): self.store.apply(batch)
            lock.rollback()
        self.assertTrue(self.store.apply(batch))
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM j1939_signal_observations').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM j1939_recorder_batches').fetchone()[0],1)

    def test_snapshot_rejects_stale_future_and_legacy_temperature(self):
        stamp='2031-01-01T10:00:00Z'
        payload=json.loads(snapshot(stamp,temp=80))
        event=dict(event_id='b',event_type='BATCH_SAMPLE',timestamp_utc=stamp,evidence_ref=json.dumps(payload))
        self.assertIsNotNone(_verified_snapshot(event,'coolant_temperature',0xFEEE,110,'°C'))
        for altered in ('stale','future','v1','bad_quality','wrong_spn'):
            data=json.loads(snapshot(stamp,temp=80))
            if altered=='stale':data['signals'][0]['timestampUtc']='2031-01-01T09:59:00Z'
            if altered=='future':data['signals'][0]['timestampUtc']='2031-01-01T10:00:01Z'
            if altered=='v1':data['kind']='j1939_signal_snapshot_v1'
            if altered=='bad_quality':data['signals'][0]['quality']='BAD'
            if altered=='wrong_spn':data['signals'][0]['spn']=999
            event['evidence_ref']=json.dumps(data)
            self.assertIsNone(_verified_snapshot(event,'coolant_temperature',0xFEEE,110,'°C'),altered)

    def test_invalid_or_wrong_ecu_coolant_is_not_reported(self):
        self.store.migrate_observations(); self.session()
        self.record('invalid','2031-01-01T10:10:00Z',temp=255)
        snap=json.loads(snapshot('2031-01-01T10:11:00Z',temp=95));snap['signals'][0]['sourceAddress']=235
        with closing(sqlite3.connect(self.db)) as c:
            c.execute('INSERT INTO j1939_signal_observations VALUES(?,?,?,?,?,?)',('g','e','2031-01-01T10:11','2031-01-01T10:11:00Z','bad',json.dumps(snap)));c.commit()
        self.assertIsNone(detail(self.db,'s')['coolant_max'])

    def test_temperature_hourmeter_window_and_elapsed(self):
        self.store.migrate_observations(); self.session()
        self.record('prior','2031-01-01T09:59:59Z',temp=45,hours=100)
        self.record('run','2031-01-01T10:10:00Z',temp=90)
        self.record('end','2031-01-02T11:59:59Z',temp=55)
        self.record('post','2031-01-02T12:05:00Z',hours=101)
        d=detail(self.db,'s')
        self.assertEqual(d['elapsed_seconds'],26*3600)
        self.assertEqual(d['verified_seconds'],70)
        self.assertEqual(d['elapsed_reference'],'first_observed_running')
        self.assertEqual(d['coolant_observations']['first']['value'],45)
        self.assertEqual(d['coolant_max'],90)
        self.assertEqual(d['coolant_observations']['last']['value'],55)
        self.assertEqual(d['hourmeter_observations']['prior']['value'],100)
        self.assertEqual(d['hourmeter_observations']['posterior']['value'],101)
        self.assertIsNone(d['hourmeter_delta'])

    def test_unconfirmed_stop_keeps_maximum_within_observed_interval(self):
        self.store.migrate_observations(); self.session()
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE j1939_engine_sessions SET stop_event_id=NULL,ended_at_utc=NULL WHERE session_id='s'");c.commit()
        self.record('late-running','2031-01-01T12:00:00Z',temp=88)
        self.record('after-observation','2031-01-02T12:30:00Z',temp=100)
        d=detail(self.db,'s')
        self.assertEqual(d['coolant_max'],88)
        self.assertIsNone(d['elapsed_seconds'])
        self.assertIsNone(d['hourmeter_observations']['posterior'])

    def test_outside_hourmeter_window_and_missing_legacy(self):
        self.session()
        d=detail(self.db,'s'); self.assertIsNone(d['coolant_max'])
        self.store.migrate_observations()
        self.record('old','2031-01-01T08:00:00Z',hours=100)
        self.record('late','2031-01-02T13:30:00Z',hours=101)
        h=detail(self.db,'s')['hourmeter_observations']
        self.assertIsNone(h['prior']); self.assertIsNone(h['posterior'])


if __name__ == '__main__': unittest.main()
