from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from j1939.integration import build_integration
from tools.prepare_samee200_j1939_db import prepare, verify


class PreparationTests(unittest.TestCase):
    def test_new_dedicated_db_wal_and_integration_without_raw(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            db = root / 'engine.sqlite'
            self.assertEqual(prepare(db)['migrations'], [1, 2, 3, 4, 5])
            self.assertEqual(verify(db)['journal_mode'].lower(), 'wal')
            with closing(sqlite3.connect(db)) as c:
                self.assertEqual(c.execute("SELECT count(*) FROM sqlite_master WHERE name LIKE 'j1939_probe_%'").fetchone()[0], 0)
            raw = json.loads(Path('deploy/samee200-engine.example.json').read_text(encoding='utf-8'))
            raw['database'] = str(db)
            config = root / 'engine.json'
            config.write_text(json.dumps(raw), encoding='utf-8')
            integration = build_integration({'engine_events_enabled': True, 'auto_evidence_enabled': False,
                                             'engine_config': str(config)}, start=False)
            self.assertIsNotNone(integration)
            self.assertIsNone(integration.evidence)
            self.assertFalse((root / 'raw').exists())
            integration.close()

    def test_existing_solar_db_refused_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp).resolve() / 'solar.sqlite'
            with closing(sqlite3.connect(db)) as c:
                c.execute('CREATE TABLE mediciones (value REAL)')
                c.commit()
            before = db.read_bytes()
            with self.assertRaises(FileExistsError):
                prepare(db)
            self.assertEqual(db.read_bytes(), before)
            with self.assertRaises((ValueError, sqlite3.Error)):
                verify(db)
            self.assertEqual(db.read_bytes(), before)

    def test_relative_and_repository_paths_rejected(self):
        with self.assertRaises(ValueError):
            prepare(Path('not-absolute.sqlite'))
        with self.assertRaises(ValueError):
            prepare(Path.cwd().resolve() / 'forbidden.sqlite')

    def test_missing_unique_session_index_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp).resolve() / 'engine.sqlite'
            prepare(db)
            with closing(sqlite3.connect(db)) as c:
                c.execute('DROP INDEX idx_j1939_one_active_session')
                c.commit()
            with self.assertRaises(ValueError):
                verify(db)


if __name__ == '__main__':
    unittest.main()
