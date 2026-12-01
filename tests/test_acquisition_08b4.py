import ast
import json
import logging
import os
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]

def extract(filename, name, env):
    tree = ast.parse((ROOT / filename).read_text(encoding="utf-8"))
    fn = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == name)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), filename, "exec"), env)
    return env[name]

class AcquisitionTests(unittest.TestCase):
    def test_full_cycle_independent_devices_and_recovery(self):
        configs = {"one": {"slave_id": 1, "id_device": 29},
                   "two": {"slave_id": 46, "id_device": 30},
                   "sensor": {"slave_id": 8, "id_device": 7}}
        calls, failed = [], set()
        def read(cfg):
            calls.append(cfg["id_device"])
            if cfg["id_device"] in failed: raise OSError("simulated disconnection")
            return {"d": [{"g": cfg["id_device"], "t": "123", "u": ["1"], "v": ["0"]}]}
        util = types.SimpleNamespace(cargar_configuracion=lambda p, s: configs[p], logging=logging.getLogger("cycle"))
        env = {"os": os, "json": json, "util": util,
               "registrar_gateway_dispositivo_desde_config": lambda c: None,
               "log_modo_lectura": lambda *x: None, "es_simulacion_activa": lambda c: False,
               "modbusdevices": types.SimpleNamespace(payload_event_modbus=read)}
        cycle = extract("pypmedidores.py", "obtener_datos_medidores_y_sensor", env)
        with patch.dict(os.environ, {"MEDIDOR_ACTIVO": "meatrol", "CFG_MEATROL1": "one",
                                     "CFG_MEATROL2": "two", "CFG_SHT20": "sensor"}):
            for failures in (set(), {29}, {30}, {29, 30}, {7}, set()):
                calls.clear(); failed.clear(); failed.update(failures)
                start = time.monotonic()
                result = cycle()
                self.assertEqual(calls, [29, 30, 7])
                self.assertEqual({json.loads(v)["d"][0]["g"] for v in result.values()},
                                 {29, 30, 7} - failures)
                self.assertLess(time.monotonic() - start, 1)

class IntegratedCycleTests(unittest.TestCase):
    def test_cycle_sqlite_and_queue(self):
        import tempfile
        from db import samee100_db as db
        configs = {"one": {"id_device": 29}, "two": {"id_device": 30}, "sensor": {"id_device": 7}}
        logger = logging.getLogger("integration")
        util = types.SimpleNamespace(cargar_configuracion=lambda p, sec: configs[p],
                                     logging=logger, check_internet_connection=lambda: False)
        def read(cfg):
            return {"d": [{"g": cfg["id_device"], "t": "1234567890", "u": ["1"], "v": ["0"]}]}
        env = {"os": os, "json": json, "util": util,
               "registrar_gateway_dispositivo_desde_config": lambda c: None,
               "log_modo_lectura": lambda *x: None, "es_simulacion_activa": lambda c: False,
               "modbusdevices": types.SimpleNamespace(payload_event_modbus=read)}
        cycle = extract("pypmedidores.py", "obtener_datos_medidores_y_sensor", env)
        def queue(client, payload, medicion_id=None):
            db.agregar_a_cola(payload, topic="fixture", medicion_id=medicion_id)
            return "queued"
        aws = types.SimpleNamespace(publish_mediciones=queue, disconnect_from_aws_iot=lambda c: None, local_only=lambda: False)
        publish = extract("pypmedidores.py", "publicar_o_encolar_payload",
                          {"util": util, "awsaccess": aws, "guardar_medicion": db.guardar_medicion, "marcar_medicion_enviada": db.marcar_medicion_enviada})
        with tempfile.TemporaryDirectory() as td, patch.object(db, "DB_PATH", Path(td) / "test.db"), patch.dict(os.environ, {
                "MEDIDOR_ACTIVO": "meatrol", "CFG_MEATROL1": "one", "CFG_MEATROL2": "two", "CFG_SHT20": "sensor"}):
            db.init_db()
            start = time.monotonic()
            for payload in cycle().values():
                self.assertEqual(publish(payload), "queued")
            elapsed = time.monotonic() - start
            from contextlib import closing
            with closing(db.get_conn()) as conn:
                rows = conn.execute("SELECT device_id, timestamp_utc, valor FROM mediciones_detalle ORDER BY id").fetchall()
                self.assertEqual([tuple(row) for row in rows], [("29", "1234567890", 0.0), ("30", "1234567890", 0.0), ("7", "1234567890", 0.0)])
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM aws_queue").fetchone()[0], 3)
            print("INTEGRATED_SIMULATED_CYCLE_SECONDS=%.3f" % elapsed)

class PublicationTests(unittest.TestCase):
    def test_mqtt_requires_explicit_success(self):
        util = types.SimpleNamespace(logging=logging.getLogger("test_aws"))
        fn = extract("awsaccess.py", "publish_to_topic", {"util": util, "on_publish": lambda *args: None, "local_only": lambda: False})
        client = Mock()
        for result in (False, None):
            client.publish.return_value = result
            self.assertFalse(fn(client, "topic", "payload"))
        client.publish.return_value = True
        self.assertTrue(fn(client, "topic", "payload"))

    def test_aws_outcomes(self):
        util = types.SimpleNamespace(logging=logging.getLogger("test_aws"))
        temp = types.SimpleNamespace(parpadear_led_500ms=lambda: None)
        queue, fallback = Mock(), Mock()
        env = {"os": os, "threading": threading, "Temp": temp, "util": util,
               "reenviar_pendientes_aws": Mock(), "publish_to_topic": Mock(return_value=True),
               "agregar_a_cola": queue, "fileventqueue": types.SimpleNamespace(agregar_evento=fallback), "local_only": lambda: False}
        publish = extract("awsaccess.py", "publish_mediciones", env)
        payload = json.dumps({"d": [{"g": 29, "t": "123", "u": ["61"], "v": ["0"]}]})
        self.assertEqual(publish(object(), payload), "published")
        queue.assert_not_called()
        env["publish_to_topic"].return_value = False
        self.assertEqual(publish(None, payload), "queued")
        self.assertEqual(queue.call_args.kwargs["payload"], payload)
        queue.side_effect = OSError()
        self.assertEqual(publish(None, payload), "queued_legacy")
        fallback.side_effect = OSError()
        self.assertEqual(publish(None, payload), "queue_error")

    def test_retry_recovers_queued_payload(self):
        import tempfile
        from db import samee100_db as db
        util = types.SimpleNamespace(logging=logging.getLogger("retry"))
        publish = Mock(side_effect=[False, True])
        env = {"util": util, "os": os, "obtener_pendientes_reintento": db.obtener_pendientes_reintento,
               "marcar_enviado": db.marcar_enviado, "marcar_error": db.marcar_error,
               "descartar_eventos_agotados": db.descartar_eventos_agotados,
               "limpiar_enviados_antiguos": Mock(), "publish_to_topic": publish, "local_only": lambda: False}
        retry = extract("awsaccess.py", "reenviar_pendientes_aws", env)
        payload = json.dumps({"d": [{"g": 30, "t": "123", "u": ["61"], "v": ["0"]}]})
        with tempfile.TemporaryDirectory() as td, patch.object(db, "DB_PATH", Path(td) / "retry.db"):
            db.init_db()
            medicion_id = db.guardar_medicion(payload, sent_aws=0)
            db.agregar_a_cola(payload, topic="test", medicion_id=medicion_id)
            self.assertEqual(retry(object()), 0)
            self.assertEqual(db.obtener_pendientes()[0]["attempts"], 1)
            self.assertEqual(retry(object()), 1)
            self.assertEqual(db.obtener_pendientes(), [])
            from contextlib import closing
            with closing(db.get_conn()) as conn:
                self.assertEqual(conn.execute("SELECT sent_aws FROM mediciones WHERE id=?", (medicion_id,)).fetchone()[0], 1)
            self.assertEqual(publish.call_args.args[2], payload)

    def test_status_never_marks_queued_as_sent(self):
        save = Mock(return_value=123)
        mark = Mock()
        aws = types.SimpleNamespace(connect_to_mqtt=Mock(return_value=object()),
                                    publish_mediciones=Mock(), disconnect_from_aws_iot=Mock(), local_only=lambda: False)
        util = types.SimpleNamespace(logging=logging.getLogger("test_publisher"),
                                     check_internet_connection=lambda: True)
        env = {"util": util, "awsaccess": aws, "guardar_medicion": save, "marcar_medicion_enviada": mark}
        publish = extract("pypmedidores.py", "publicar_o_encolar_payload", env)
        for status in ("published", "queued", "queued_legacy", "queue_error", None):
            mark.reset_mock()
            aws.publish_mediciones.return_value = status
            self.assertEqual(publish("payload"), status)
            self.assertEqual(save.call_args.kwargs["sent_aws"], 0)
            self.assertEqual(aws.publish_mediciones.call_args.kwargs["medicion_id"], 123)
            self.assertEqual(mark.call_count, int(status == "published"))
        aws.publish_mediciones.side_effect = OSError()
        self.assertEqual(publish("payload"), "unconfirmed")
        self.assertEqual(save.call_args.kwargs["sent_aws"], 0)

if __name__ == "__main__":
    unittest.main()
