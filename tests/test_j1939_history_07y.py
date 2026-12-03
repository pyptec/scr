"""Synthetic tests for independent external reports and migration 005."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from j1939.evidence_store import EvidenceStore
from j1939.external_reports import register_report
from j1939.history import detail, sessions


class ExternalReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'synthetic.sqlite';self.store=EvidenceStore(self.path)
        self.store.migrate_evidence(create=True)
        with closing(sqlite3.connect(self.path)) as c:
            c.execute("INSERT INTO j1939_engine_sessions(session_id,gateway_id,equipment_id,observed_from_utc,observed_until_utc,status,active,quality) VALUES('s','g','e','2032-04-01T12:00:00Z','2032-04-01T13:00:00Z','INDETERMINADA',0,'INCOMPLETE')")
            c.commit()

    def test_legacy_read_and_empty_migration_rollback(self):
        self.assertEqual(detail(self.path,'s')['external_reports'],[])
        self.store.migrate_external_reports();self.store.migrate_external_reports()
        with closing(sqlite3.connect(self.path)) as c:
            self.assertEqual([x[0] for x in c.execute('SELECT version FROM j1939_schema_migrations ORDER BY version')],[1,2,3,4,5])
        self.store.rollback_external_reports_if_empty()
        self.assertEqual(detail(self.path,'s')['external_reports'],[])
        self.store.migrate_external_reports()

    def test_report_is_separate_immutable_and_retains_unknown_times(self):
        self.store.migrate_external_reports()
        t=datetime(2032,4,1,12,tzinfo=timezone.utc)
        register_report(self.path,session_id='s',source='synthetic maintenance',previous_hours=100,posterior_hours=100.5,reported_start=t,start_precision='approximate')
        d=detail(self.path,'s');r=d['external_reports'][0]
        self.assertEqual(d['external_reported_delta'],.5)
        self.assertIsNone(r['previous_at_utc']);self.assertIsNone(r['posterior_at_utc'])
        self.assertIsNone(d['start_event_id']);self.assertEqual(d['status'],'INDETERMINADA')
        self.assertIsNone(d['hourmeter_delta'])
        with self.assertRaises(ValueError):self.store.rollback_external_reports_if_empty()
        with closing(sqlite3.connect(self.path)) as c:
            with self.assertRaises(sqlite3.IntegrityError):c.execute('DELETE FROM j1939_external_reports')
            with self.assertRaises(sqlite3.IntegrityError):c.execute("UPDATE j1939_external_reports SET source='x'")

    def test_grouped_page_matches_individual_detail_without_crossing_sessions(self):
        self.store.migrate_external_reports()
        with closing(sqlite3.connect(self.path)) as c:
            c.execute("INSERT INTO j1939_engine_sessions(session_id,gateway_id,equipment_id,observed_from_utc,observed_until_utc,status,active,quality) VALUES('s2','g','e','2032-04-02T12:00:00Z','2032-04-02T13:00:00Z','INDETERMINADA',0,'INCOMPLETE')")
            c.execute("INSERT INTO j1939_observation_gaps(gap_id,gateway_id,equipment_id,session_id,started_at_utc,reason) VALUES('gap','g','e','s','2032-04-01T12:30:00Z','synthetic')")
            c.commit()
        register_report(self.path,session_id='s',source='synthetic',previous_hours=2,posterior_hours=3)
        register_report(self.path,session_id='s2',source='synthetic other',previous_hours=7,posterior_hours=8)
        page=sessions(self.path)
        self.assertEqual({d['session_id'] for d in page},{'s','s2'})
        for item in page:self.assertEqual(item,detail(self.path,item['session_id']))
        by_id={d['session_id']:d for d in page}
        self.assertEqual(by_id['s']['external_reports'][0]['previous_hours'],2)
        self.assertEqual(by_id['s2']['external_reports'][0]['previous_hours'],7)
        self.assertEqual(len(by_id['s']['observation_gaps']),1)
        self.assertEqual(len(by_id['s2']['observation_gaps']),0)

    def test_invalid_external_input_rejected(self):
        self.store.migrate_external_reports()
        with self.assertRaises(ValueError):register_report(self.path,session_id='s',source='synthetic',previous_hours=2,posterior_hours=1)
        with self.assertRaises(ValueError):register_report(self.path,session_id='missing',source='synthetic',previous_hours=1,posterior_hours=2)
        with self.assertRaises(ValueError):register_report(self.path,session_id='s',source='synthetic',previous_hours=1,posterior_hours=2,start_precision='approximate')


if __name__ == '__main__': unittest.main()
