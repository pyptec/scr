import json
import logging
import os
import tempfile
import types
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch
from db import samee100_db as db
from tests.test_acquisition_08b4 import extract


class DoorQueueTests(unittest.TestCase):
    def test_disconnect_restart_retry_and_shared_gateway(self):
        util=types.SimpleNamespace(logging=logging.getLogger("door_test"),ensure_internet_failover=Mock(return_value=False))
        aws=types.SimpleNamespace(local_only=lambda:False,connect_to_mqtt=Mock(),disconnect_from_aws_iot=Mock())
        env={"os":os,"json":json,"util":util,"awsaccess":aws,"guardar_medicion":db.guardar_medicion,
             "_payload_ivu":lambda i,v,u:{"d":[{"i":i,"t":"1700000000","v":v,"u":u}]}}
        door=extract("Temp.py","_publish_ivu",env)
        with tempfile.TemporaryDirectory() as td, patch.object(db,"DB_PATH",Path(td)/"test.sqlite"):
            db.init_db()
            db.guardar_medicion({"d":[{"i":17,"t":"1699999999","v":["0"],"u":["53"]}]})
            door(17,["1","3"],["138","145"])
            with closing(db.get_conn()) as c:
                self.assertEqual(c.execute("SELECT COUNT(*) FROM mediciones").fetchone()[0],2)
                self.assertEqual([tuple(x) for x in c.execute("SELECT unit_id FROM mediciones_detalle ORDER BY id")],[(53,),(138,),(145,)])
                event=tuple(c.execute("SELECT medicion_id,payload_json,status FROM aws_queue").fetchone())
                self.assertEqual(event[2],"pending")
                self.assertEqual(json.loads(event[1])["d"][0]["t"],"1700000000")
                self.assertEqual(c.execute("SELECT sent_aws FROM mediciones WHERE id=?",(event[0],)).fetchone()[0],0)
            # Recreate retry function to model a new process reading persistent queue.
            send=Mock(side_effect=[False,True])
            retry=extract("awsaccess.py","reenviar_pendientes_aws",{"os":os,"util":util,"local_only":lambda:False,
                  "obtener_pendientes_reintento":db.obtener_pendientes_reintento,"marcar_enviado":db.marcar_enviado,
                  "marcar_error":db.marcar_error,"descartar_eventos_agotados":db.descartar_eventos_agotados,
                  "limpiar_enviados_antiguos":Mock(),"publish_to_topic":send})
            self.assertEqual(retry(object()),0)
            self.assertEqual(db.obtener_pendientes()[0]["attempts"],1)
            self.assertEqual(retry(object()),1)
            self.assertEqual(db.obtener_pendientes(),[])
            with closing(db.get_conn()) as c:
                self.assertEqual(c.execute("SELECT sent_aws FROM mediciones WHERE id=?",(event[0],)).fetchone()[0],1)
                self.assertEqual(c.execute("SELECT COUNT(*) FROM mediciones").fetchone()[0],2)
            self.assertEqual(send.call_args.args[2],event[1])

    def test_connected_calls_existing_retry_after_enqueue(self):
        util=types.SimpleNamespace(logging=logging.getLogger("door_test"),ensure_internet_failover=lambda:True)
        client=object(); aws=types.SimpleNamespace(local_only=lambda:False,connect_to_mqtt=lambda:client,
            reenviar_pendientes_aws=Mock(),disconnect_from_aws_iot=Mock())
        with tempfile.TemporaryDirectory() as td,patch.object(db,"DB_PATH",Path(td)/"test.sqlite"):
            db.init_db()
            env={"os":os,"json":json,"util":util,"awsaccess":aws,"guardar_medicion":db.guardar_medicion,
                 "_payload_ivu":lambda i,v,u:{"d":[{"i":i,"t":"1","v":v,"u":u}]}}
            extract("Temp.py","_publish_ivu",env)(17,["1"],["138"])
            aws.reenviar_pendientes_aws.assert_called_once_with(client,limit=50)
            self.assertEqual(len(db.obtener_pendientes()),1)

    def test_atomic_queue_failure_rolls_back(self):
        with tempfile.TemporaryDirectory() as td,patch.object(db,"DB_PATH",Path(td)/"test.sqlite"):
            db.init_db()
            with closing(db.get_conn()) as c: c.execute("DROP TABLE aws_queue");c.commit()
            with self.assertRaises(Exception): db.guardar_medicion({"d":[{"i":17,"t":"1","v":["1"],"u":["138"]}]},encolar_aws=True)
            with closing(db.get_conn()) as c: self.assertEqual(c.execute("SELECT count(*) FROM mediciones").fetchone()[0],0)

    def test_exhaustion_persists_and_explicit_recovery(self):
        with tempfile.TemporaryDirectory() as td, patch.object(db, "DB_PATH", Path(td)/"test.sqlite"):
            db.init_db()
            payload = {"d":[{"i":17,"t":"1700000000","v":["1"],"u":["138"]}]}
            mid=db.guardar_medicion(payload, encolar_aws=True, topic="synthetic")
            with closing(db.get_conn()) as c:
                qid=c.execute("SELECT id FROM aws_queue WHERE medicion_id=?",(mid,)).fetchone()[0]
            for _ in range(20): db.marcar_error(qid,"synthetic failure")
            self.assertEqual(db.descartar_eventos_agotados(),1)
            self.assertEqual(db.obtener_pendientes_reintento(),[])
            with closing(db.get_conn()) as c:
                row=c.execute("SELECT status,attempts,payload_json,medicion_id FROM aws_queue WHERE id=?",(qid,)).fetchone()
                self.assertEqual((row[0],row[1],row[3]),("discarded",20,mid))
                self.assertEqual(json.loads(row[2]),payload)
            self.assertTrue(db.recuperar_evento_descartado(qid))
            self.assertFalse(db.recuperar_evento_descartado(qid))
            row=db.obtener_pendientes_reintento()[0]
            self.assertEqual((row["attempts"],row["medicion_id"]),(0,mid))
            self.assertEqual(json.loads(row["payload_json"]),payload)
            with closing(db.get_conn()) as c:
                self.assertEqual(c.execute("SELECT count(*) FROM mediciones").fetchone()[0],1)
            util=types.SimpleNamespace(logging=logging.getLogger("door_test"))
            retry=extract("awsaccess.py","reenviar_pendientes_aws",{"os":os,"util":util,"local_only":lambda:False,
                  "obtener_pendientes_reintento":db.obtener_pendientes_reintento,"marcar_enviado":db.marcar_enviado,
                  "marcar_error":db.marcar_error,"descartar_eventos_agotados":db.descartar_eventos_agotados,
                  "limpiar_enviados_antiguos":Mock(),"publish_to_topic":Mock(return_value=True)})
            self.assertEqual(retry(object()),1)
            with closing(db.get_conn()) as c:
                row=c.execute("SELECT status,medicion_id FROM aws_queue WHERE id=?",(qid,)).fetchone()
                self.assertEqual(tuple(row),("sent",mid))
                self.assertEqual(c.execute("SELECT count(*) FROM mediciones").fetchone()[0],1)
