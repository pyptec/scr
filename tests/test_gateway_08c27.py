import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import yaml
from db import samee100_db as db
from db.solar_consolidado import _samples, resumen, agrupaciones
from db.solar_config import solar_branches

ROOT = Path(__file__).resolve().parents[1]

class GatewayTests(unittest.TestCase):
    def test_catalog_update_retains_rows_and_filters_explicit_foreign_gateway(self):
        names = ("sistema.yml", "sht20.yml", "meatrolME337.yml", "meatrolME3372.yml")
        cfgs = [next(iter(yaml.safe_load((ROOT / "device" / n).read_text(encoding="utf8"))["medidores"].values())) for n in names]
        with tempfile.TemporaryDirectory() as folder, patch.object(db, "DB_PATH", Path(folder) / "test.db"), patch.dict(os.environ, {}, clear=True):
            db.init_db()
            with closing(db.get_conn()) as c:
                for dev in (58,59,60,61):
                    c.execute("INSERT INTO gateways(gateway_id,nombre) VALUES(?,?)",(dev,"synthetic"))
                    c.execute("INSERT INTO dispositivos(device_id,gateway_id) VALUES(?,?)",(dev,dev))
                c.commit()
            for dev in (60,61):
                for stamp,val in ((1000,10),(1100,12)):
                    db.guardar_medicion({"d":[{"g":dev,"t":str(stamp),"v":[str(val)],"u":["104"]}]})
            with closing(db.get_conn()) as c:
                # Explicit foreign gateway must never be attributed to the new one.
                c.execute("INSERT INTO mediciones_detalle(timestamp_utc,device_id,gateway_id,source_type,unit_id,valor,created_at) VALUES('1050','60',60,'device',104,999,'synthetic')")
                c.commit()
                before=[tuple(row) for row in c.execute("SELECT id,device_id,gateway_id,timestamp_utc,unit_id,valor FROM mediciones_detalle ORDER BY id")]
            for cfg in cfgs: db.registrar_gateway_dispositivo_desde_config(cfg)
            env={"CFG_MEATROL1":str(ROOT/"device/meatrolME337.yml"),"CFG_MEATROL1_SECTION":"meatrolME337","CFG_MEATROL2":str(ROOT/"device/meatrolME3372.yml"),"CFG_MEATROL2_SECTION":"meatrolME337_2"}
            with patch.dict(os.environ,env): branches=solar_branches()
            with closing(db.get_conn()) as c:
                after=[tuple(row) for row in c.execute("SELECT id,device_id,gateway_id,timestamp_utc,unit_id,valor FROM mediciones_detalle ORDER BY id")]
                self.assertEqual(before,after)
                self.assertEqual([tuple(row) for row in c.execute("SELECT device_id,gateway_id FROM dispositivos WHERE device_id IN (58,59,60,61) ORDER BY device_id")],[(58,17),(59,17),(60,17),(61,17)])
                self.assertEqual(_samples(c,60,104,1000,1100,branches[60]["gateway"])[0],[(1000,10.0),(1100,12.0)])
                self.assertEqual(resumen(c,1000,1100,1100,branches=branches)["exportacion_total_kwh"]["valor"],4)
                self.assertEqual(agrupaciones(c,1000,1100,"dia",1100,branches=branches)["periodos"][0]["total_kwh"]["valor"],4)
