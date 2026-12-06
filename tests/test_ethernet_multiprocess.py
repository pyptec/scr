"""Shared limiter exercised with independent processes and temporary storage."""
import multiprocessing
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from flask import Flask
from api.ethernet_routes import reserve_attempt


def worker(path, start, output):
    app = Flask(__name__)
    app.config['NETWORK_ADMIN_RATE_DB'] = path
    start.wait()
    with app.app_context():
        try:
            output.put(reserve_attempt())
        except Exception as exc:
            output.put(type(exc).__name__)


class SharedLimiterTest(unittest.TestCase):
    def test_concurrent_processes_and_expiry(self):
        ctx = multiprocessing.get_context('spawn')
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'limit.sqlite')
            Path(path).touch()
            start, output = ctx.Event(), ctx.Queue()
            processes = [ctx.Process(target=worker, args=(path, start, output)) for _ in range(10)]
            for process in processes:
                process.start()
            start.set()
            results = [output.get(timeout=30) for _ in processes]
            for process in processes:
                process.join(30)
                self.assertEqual(process.exitcode, 0)
            self.assertEqual(results.count(True), 5)
            self.assertEqual(results.count(False), 5)
            import sqlite3
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('select count(*) from attempts').fetchone()[0], 5)
                db.execute('update attempts set created = ?', (time.time() - 61,))
                db.commit()
            app = Flask(__name__)
            app.config['NETWORK_ADMIN_RATE_DB'] = path
            with app.app_context():
                self.assertTrue(reserve_attempt())

    def test_missing_db_fails_closed(self):
        app = Flask(__name__)
        with tempfile.TemporaryDirectory() as directory:
            app.config['NETWORK_ADMIN_RATE_DB'] = str(Path(directory) / 'missing.sqlite')
            with app.app_context(), self.assertRaises(Exception):
                reserve_attempt()
