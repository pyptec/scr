import importlib.util
from contextlib import closing
import logging
import sys
import threading
import time
import types
import unittest
import db.reporte_excel  # Cargar dependencias antes de parchear sys.modules.
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

def load_reader():
    modbus = types.ModuleType("minimalmodbus")
    modbus.MODE_RTU = "rtu"
    modbus.BYTEORDER_BIG = 0
    serial = types.ModuleType("serial")
    serial.PARITY_NONE, serial.PARITY_EVEN, serial.PARITY_ODD = "N", "E", "O"
    util = types.ModuleType("util")
    util.logging = logging.getLogger("test_modbus")
    util.get__time_utc = lambda: "1234567890"
    with patch.dict(sys.modules, {"minimalmodbus": modbus, "serial": serial, "util": util}):
        spec = importlib.util.spec_from_file_location("reader_08b", ROOT / "modbusdevices.py")
        reader = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reader)
    return reader, modbus

def config(slave, device):
    return {"slave_id": slave, "id_device": device, "baudrate": 19200,
            "bytesize": 8, "parity": "N", "stopbits": 1, "timeout": 1,
            "registers": [{"address": 1, "unit": 61}, {"address": 2, "unit": 104}]}

class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.reader, self.modbus = load_reader()
        self.behavior = {}
        self.calls = []
        parent = self
        class Instrument:
            def __init__(self, port, slave):
                self.serial = types.SimpleNamespace()
                self.slave = slave
                if parent.behavior.get((slave, "open")):
                    raise OSError("port occupied")
            def read_register(self, address, *args, **kwargs):
                parent.calls.append((self.slave, address))
                value = parent.behavior.get((self.slave, address), 0)
                if isinstance(value, Exception):
                    raise value
                return value
        self.modbus.Instrument = Instrument

    def read(self, slave):
        return self.reader.payload_event_modbus(config(slave, 29 if slave == 1 else 30))

    def test_two_devices_and_valid_zero(self):
        first, second = self.read(1), self.read(46)
        self.assertEqual([first["d"][0]["g"], second["d"][0]["g"]], [29, 30])
        self.assertEqual(first["d"][0]["v"], ["0", "0"])
        self.assertEqual(self.calls, [(1, 1), (1, 2), (46, 1), (46, 2)])

    def test_partial_timeout_crc_and_recovery(self):
        for error in (TimeoutError(), ValueError("CRC"), ValueError("invalid response")):
            self.behavior[(1, 2)] = error
            item = self.read(1)["d"][0]
            self.assertEqual(item["v"], ["0"])
            self.assertEqual(item["u"], ["61"])
        self.behavior.clear()
        self.assertEqual(len(self.read(1)["d"][0]["v"]), 2)

    def test_disconnected_devices_and_port_error(self):
        for slave in (1, 46):
            self.behavior[(slave, 1)] = TimeoutError()
            self.behavior[(slave, 2)] = TimeoutError()
        self.assertIsNone(self.read(1))
        self.assertIsNone(self.read(46))
        self.behavior.clear()
        self.behavior[(1, "open")] = True
        self.assertIsNone(self.read(1))
        self.assertIsNotNone(self.read(46))

    def test_missing_unit_does_not_misalign(self):
        cfg = config(1, 29)
        cfg["registers"].insert(1, {"address": 3})
        payload = self.reader.payload_event_modbus(cfg)["d"][0]
        self.assertEqual(payload["u"], ["61", "104"])
        self.assertEqual(payload["v"], ["0", "0"])

    def test_three_timeouts_preserve_prior_valid_and_retry_next_cycle(self):
        cfg = config(1, 29)
        cfg["registers"] = [{"address": n, "unit": n} for n in range(1, 6)]
        for n in (2, 3, 4):
            self.behavior[(1, n)] = TimeoutError()
        payload = self.reader.payload_event_modbus(cfg)["d"][0]
        self.assertEqual(payload["u"], ["1"])
        self.assertEqual(self.calls, [(1, 1), (1, 2), (1, 3), (1, 4)])
        self.calls.clear()
        self.behavior.clear()
        payload = self.reader.payload_event_modbus(cfg)["d"][0]
        self.assertEqual(len(payload["u"]), 5)
        self.assertEqual(len(payload["v"]), 5)

    def test_lock_excludes_concurrent_reads(self):
        active = 0
        peak = 0
        guard = threading.Lock()
        parent = self
        class Instrument:
            def __init__(self, port, slave):
                self.serial = types.SimpleNamespace()
            def read_register(self, address, *args, **kwargs):
                nonlocal active, peak
                with guard:
                    active += 1
                    peak = max(peak, active)
                time.sleep(.01)
                with guard:
                    active -= 1
                return 1
        self.modbus.Instrument = Instrument
        ts = [threading.Thread(target=self.read, args=(s,)) for s in (1, 46)]
        for t in ts: t.start()
        for t in ts: t.join(2)
        self.assertFalse(any(t.is_alive() for t in ts))
        self.assertEqual(peak, 1)

class DisconnectDurationTests(unittest.TestCase):
    def test_two_full_me337_configs_disconnected(self):
        import yaml
        reader, modbus = load_reader()
        class Instrument:
            def __init__(self, port, slave):
                self.serial = types.SimpleNamespace()
            def read_float(self, *args, **kwargs):
                time.sleep(1)
                raise TimeoutError()
        modbus.Instrument = Instrument
        configs = []
        for filename, key in (("meatrolME337.yml", "meatrolME337"), ("meatrolME3372.yml", "meatrolME337_2")):
            with (ROOT / "device" / filename).open(encoding="utf-8") as f:
                configs.append(yaml.safe_load(f)["medidores"][key])
        self.assertEqual([len(c["registers"]) for c in configs], [62, 62])
        start = time.monotonic()
        for c in configs:
            self.assertIsNone(reader.payload_event_modbus(c))
        elapsed = time.monotonic() - start
        print("ME337_DISCONNECTED_CYCLE_SECONDS=%.3f" % elapsed)
        self.assertGreaterEqual(elapsed, 6)
        self.assertLess(elapsed, 9)

class DashboardMissingTests(unittest.TestCase):
    def test_zero_and_absence_are_distinct(self):
        import sqlite3
        from unittest.mock import Mock
        spec = importlib.util.spec_from_file_location("dashboard_08b_test", ROOT / "api/app.py")
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"util": types.ModuleType("util"), "dotenv": types.SimpleNamespace(load_dotenv=Mock())}), patch("db.samee100_db.init_db"):
            spec.loader.exec_module(module)
        def conn():
            c = sqlite3.connect(":memory:")
            c.execute("CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER)")
            c.execute("CREATE TABLE mediciones_detalle(unit_id INTEGER, valor REAL, timestamp_utc TEXT, device_id TEXT, gateway_id INTEGER, source_type TEXT)")
            return c
        cfg = {"gateway_id": 10, "device_id": "29", "source_type": "device"}
        module.app.config["TESTING"] = True
        with patch.object(module, "get_conn", side_effect=conn), patch.object(module, "obtener_config_dashboard_desde_yml", return_value=cfg):
            result = module.app.test_client().get("/api/dashboard?inicio=1&fin=100").get_json()
            self.assertIsNone(result["potencia_actual_kw"])
            self.assertIsNone(result["generacion_kwh"])
        with closing(conn()) as c:
            c.row_factory = sqlite3.Row
            cur = c.cursor()
            self.assertIsNone(module.calcular_delta_acumulado(cur,104,1,100,10,29))
            cur.executemany("INSERT INTO mediciones_detalle VALUES (104, ?, ?, '29', 10, 'device')", [(0, "10"), (0, "20")])
            self.assertEqual(module.calcular_delta_acumulado(cur,104,1,100,10,29), 0.0)
            self.assertIsNone(module.calcular_delta_acumulado(cur,104,1,100,10,30))

class SQLiteTests(unittest.TestCase):
    def test_queue_retry_and_identity(self):
        import json
        import tempfile
        from db import samee100_db as db
        with tempfile.TemporaryDirectory() as td:
            with patch.object(db, "DB_PATH", Path(td) / "queue.db"):
                db.init_db()
                payload = {"d": [{"g": 30, "t": "1234567890", "u": ["61"], "v": ["0"]}]}
                queue_id = db.agregar_a_cola(json.dumps(payload), topic="test")
                db.marcar_error(queue_id, "simulated failure")
                pending = db.obtener_pendientes_reintento()
                self.assertEqual(len(pending), 1)
                self.assertEqual(pending[0]["attempts"], 1)
                self.assertEqual(json.loads(pending[0]["payload_json"]), payload)
                db.marcar_enviado(queue_id)
                self.assertEqual(db.obtener_pendientes_reintento(), [])

    def test_partial_payload_identity_and_queue(self):
        import json
        import tempfile
        from db import samee100_db as db
        with tempfile.TemporaryDirectory() as td:
            with patch.object(db, "DB_PATH", Path(td) / "test.db"):
                db.init_db()
                payloads = [
                    {"d": [{"g": 29, "t": "1234567890", "u": ["61"], "v": ["0"]}]},
                    {"d": [{"g": 30, "t": "1234567890", "u": ["104"], "v": ["12"]}]},
                    {"d": [{"g": 29, "t": "1234567891", "u": [], "v": []}]},
                ]
                for payload in payloads:
                    db.guardar_medicion(payload)
                db.agregar_a_cola(json.dumps(payloads[0]), topic="test")
                with closing(db.get_conn()) as conn:
                    rows = conn.execute("SELECT device_id, unit_id, valor FROM mediciones_detalle ORDER BY id").fetchall()
                    self.assertEqual([tuple(row) for row in rows], [("29", 61, 0.0), ("30", 104, 12.0)])
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM aws_queue").fetchone()[0], 1)

if __name__ == "__main__":
    unittest.main()
