import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from tools.demo_j1939_08c16 import generate


class SyntheticJ1939Tests(unittest.TestCase):
    def test_new_database_is_marked_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'demo.sqlite'
            events, sessions = generate(path)
            self.assertEqual(events.count('START'), 1)
            self.assertEqual(events.count('STOP'), 1)
            self.assertIn('COMM_LOST', events)
            self.assertEqual(sessions, [('CERRADA', 8.0)])
            with closing(sqlite3.connect(path)) as conn:
                self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertEqual(conn.execute('SELECT kind FROM j1939_demo_marker').fetchone()[0], 'SYNTHETIC_08C16')
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM j1939_demo_rpm').fetchone()[0], 14)
                self.assertEqual([r[0] for r in conn.execute('SELECT DISTINCT overspeed FROM j1939_demo_electrical ORDER BY overspeed')], ['ACTIVE', 'NORMAL', 'RECOVERING', 'WARNING'])
            before = path.read_bytes()
            with self.assertRaises(FileExistsError):
                generate(path)
            self.assertEqual(path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
