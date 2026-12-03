import json
import logging
import os
import tempfile
import types
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import Mock, patch
from tests.test_acquisition_08b4 import extract
from db import samee100_db as db

class LocalIsolationTests(unittest.TestCase):
    def setUp(self):
        self.util = types.SimpleNamespace(logging=logging.getLogger("local_test"))
        self.mode = extract("awsaccess.py", "local_only", {"os": os})
        self.env = {"os": os, "util": self.util, "local_only": self.mode,
                    "AWSIoTMQTTClient": Mock(side_effect=AssertionError("client created")),
                    "on_publish": lambda *args: None}

    def test_local_mode_blocks_connect_publish_retry_and_receiver(self):
        with patch.dict(os.environ, {"SAMEE_LOCAL_ONLY": "true"}, clear=False):
            connect = extract("awsaccess.py", "connect_to_aws_iot", self.env)
            self.assertIsNone(connect("id", "host", "ca", "key", "cert"))
            client = Mock()
            pub = extract("awsaccess.py", "publish_to_topic", self.env)
            self.assertFalse(pub(client, "topic", "payload"))
            client.publish.assert_not_called()
            pending = Mock(side_effect=AssertionError("queue read"))
            self.env["obtener_pendientes_reintento"] = pending
            retry = extract("awsaccess.py", "reenviar_pendientes_aws", self.env)
            self.assertEqual(retry(client), 0)
            receive = extract("awsaccess.py", "iniciar_recepcion_mensajes", self.env)
            self.assertIsNone(receive())
            self.env["AWSIoTMQTTClient"].assert_not_called()

    def test_local_mode_does_not_queue_or_replay(self):
        queue = Mock(side_effect=AssertionError("must not queue lab data"))
        env = dict(self.env, agregar_a_cola=queue)
        publish = extract("awsaccess.py", "publish_mediciones", env)
        with patch.dict(os.environ, {"SAMEE_LOCAL_ONLY": "true"}):
            self.assertEqual(publish(Mock(), "data"), "local_only")
        queue.assert_not_called()

    def test_local_measurement_and_door_persist_without_network(self):
        aws = types.SimpleNamespace(local_only=lambda: True,
                                    connect_to_mqtt=Mock(side_effect=AssertionError("connect")),
                                    publish_mediciones=Mock(side_effect=AssertionError("publish")))
        self.util.ensure_internet_failover = Mock(side_effect=AssertionError("network"))
        self.util.check_internet_connection = Mock(side_effect=AssertionError("network"))
        with tempfile.TemporaryDirectory() as td, patch.object(db, "DB_PATH", Path(td)/"test.db"):
            db.init_db()
            env = {"util": self.util, "awsaccess": aws, "guardar_medicion": db.guardar_medicion}
            publish = extract("pypmedidores.py", "publicar_o_encolar_payload", env)
            item = {"d": [{"g": 29, "t": "123", "v": ["0"], "u": ["61"]}]}
            self.assertEqual(publish(json.dumps(item)), "local_only")
            door_env = {"os": os, "util": self.util, "awsaccess": aws, "guardar_medicion": db.guardar_medicion,
                        "json": json, "_payload_ivu": lambda i,v,u: {"d": [{"i": i,"t":"124","v":v,"u":u}]}}
            door = extract("Temp.py", "_publish_ivu", door_env)
            door(8, ["1"], ["138"])
            with closing(db.get_conn()) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM mediciones").fetchone()[0], 2)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM aws_queue").fetchone()[0], 0)
                self.assertEqual(conn.execute("SELECT SUM(sent_aws) FROM mediciones").fetchone()[0], 0)

    def test_compatibility_and_invalid_setting(self):
        with patch.dict(os.environ, {}, clear=True): self.assertFalse(self.mode())
        with patch.dict(os.environ, {"SAMEE_LOCAL_ONLY":"false"}): self.assertFalse(self.mode())
        with patch.dict(os.environ, {"SAMEE_LOCAL_ONLY":"typo"}): self.assertTrue(self.mode())

if __name__ == "__main__": unittest.main()
