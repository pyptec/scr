import json
import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from j1939.engine_store import EngineStore
from j1939.history import maintenance
from j1939.service import start_local_api


class MaintenanceHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'synthetic.sqlite'
        EngineStore(self.path).migrate(create=True)
        with closing(sqlite3.connect(self.path)) as conn:
            values = [
                ('s1', 'g1', 'group-A', '2026-01-01T04:59:59Z', '2026-01-01T04:59:59Z', 'CERRADA', 0, 'CONFIRMED', 8, 5, 'start-1', 'stop-1'),
                ('s2', 'g1', 'group-B', '2026-01-01T05:00:00Z', '2026-01-01T05:00:00Z', 'INDETERMINADA', 0, 'INCOMPLETE', None, 3, None, None),
                ('s3', 'g1', 'group-A', '2026-01-02T04:59:59Z', '2026-01-02T04:59:59Z', 'CERRADA', 0, 'CONFIRMED', 12, 7, 'start-3', 'stop-3'),
                ('s4', 'g1', 'group-A', '2026-01-02T05:00:00Z', '2026-01-02T05:00:00Z', 'ABIERTA', 1, 'INCOMPLETE', None, 2, 'start-4', None),
            ]
            conn.executemany("INSERT INTO j1939_engine_sessions(session_id,gateway_id,equipment_id,observed_from_utc,observed_until_utc,status,active,quality,duration_seconds,verified_seconds,start_event_id,stop_event_id,started_at_utc,ended_at_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [row + (row[3] if row[10] else None, row[3] if row[11] else None) for row in values])
            conn.commit()

    def test_colombia_day_and_incomplete_session(self):
        result = maintenance(self.path, '2026-01-01', '2026-01-01')
        self.assertEqual([x['equipment_id'] for x in result['sessions']], ['group-A', 'group-B'])
        self.assertEqual(result['confirmed_starts'], 1)
        self.assertEqual(result['verified_seconds'], 10)
        self.assertIsNone(result['sessions'][1]['duration_seconds'])
        self.assertEqual(result['sessions'][1]['quality'], 'INCOMPLETE')
        self.assertEqual(len(maintenance(self.path)['sessions']), 4)

    def test_invalid_dates_and_overflow(self):
        for start, end in [('2026-02-30', None), ('2026-01-02', '2026-01-01'), (None, '9999-12-31')]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                maintenance(self.path, start, end)

    def test_service_route_uses_same_history(self):
        runtime = SimpleNamespace(engine_integration=SimpleNamespace(recorder=SimpleNamespace(store=SimpleNamespace(path=self.path))))
        server, thread = start_local_api(runtime, '127.0.0.1', 0)
        try:
            base = f'http://127.0.0.1:{server.server_address[1]}'
            with urllib.request.urlopen(base + '/api/j1939/engine/maintenance?from=2026-01-01&to=2026-01-01') as response:
                data = json.load(response)
            self.assertEqual(data['verified_seconds'], 10)
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base + '/api/j1939/engine/maintenance?from=bad')
            self.assertEqual(error.exception.code, 400)
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)


if __name__ == '__main__':
    unittest.main()
