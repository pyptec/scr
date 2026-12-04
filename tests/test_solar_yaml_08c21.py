import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import yaml
from db.solar_config import solar_branches, SolarConfigurationError
from db.solar_consolidado import resumen, agrupaciones, optimizar_visual
from db.solar_economico import valoracion
from decimal import Decimal

ROOT = Path(__file__).resolve().parent.parent

class SolarYamlTests(unittest.TestCase):
    def test_local_configuration_and_synthetic_data(self):
        env = {"CFG_MEATROL1": str(ROOT / "device/meatrolME337.yml"), "CFG_MEATROL1_SECTION": "meatrolME337",
               "CFG_MEATROL2": str(ROOT / "device/meatrolME3372.yml"), "CFG_MEATROL2_SECTION": "meatrolME337_2"}
        with patch.dict(os.environ, env):
            branches = solar_branches()
        self.assertEqual(list(branches), [60, 61])
        self.assertEqual([x["gateway"] for x in branches.values()], [17, 17])
        c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        c.executescript("CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17),(29,10);")
        for d, gw, increase in ((60,17,2), (61,17,6), (29,10,100)):
            for t, val in ((0,10),(100,10+increase)):
                c.execute("INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)", (str(t),val,str(d),gw,"device",104))
            c.execute("INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES('99',2,?,?, 'device',61)", (str(d),gw))
        result = resumen(c,0,100,100,branches=branches)
        self.assertEqual(result["exportacion_total_kwh"]["valor"],8)
        self.assertEqual(list(result["dispositivos"]),["60","61"])
        self.assertEqual(agrupaciones(c,0,100,"dia",100,branches=branches)["periodos"][0]["total_kwh"]["valor"],8)
        self.assertEqual(list(valoracion(result,Decimal("1"),"fixture")["dispositivos"]),["60","61"])
        self.assertEqual(list(optimizar_visual(result,20)["dispositivos"]),["60","61"])

    def test_another_installation_and_missing_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            paths=[]
            for device, gateway in ((101,301),(102,302)):
                p=Path(folder)/str(device)
                p.write_text(yaml.safe_dump({"medidores":{"meter":{"id_device":device,"gateway":{"gateway_id":gateway},"registers":[{"alias":"PTotal","unit":501},{"alias":"kWh_totalExp","unit":502}]}}}), encoding="utf8")
                paths.append(str(p))
            with patch.dict(os.environ,{"CFG_MEATROL1":paths[0],"CFG_MEATROL1_SECTION":"meter","CFG_MEATROL2":paths[1],"CFG_MEATROL2_SECTION":"meter"},clear=True):
                branches=solar_branches()
                self.assertEqual(branches[101],{"gateway":301,"power":501,"energy":502})
            with patch.dict(os.environ,{},clear=True):
                with self.assertRaises(SolarConfigurationError): solar_branches()

    def test_dynamic_api_and_exports(self):
        import importlib.util, sys, types, io, csv
        from unittest.mock import Mock
        from openpyxl import load_workbook
        spec=importlib.util.spec_from_file_location("solar_api_08c21", ROOT / "api/app.py")
        app=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"util": types.ModuleType("util"), "dotenv": types.SimpleNamespace(load_dotenv=Mock())}), patch("db.samee100_db.init_db"):
            spec.loader.exec_module(app)
        def fixture():
            c=sqlite3.connect(":memory:")
            c.executescript("CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17); INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,source_type,unit_id) VALUES('1',10,'60','device',104),('100',12,'60','device',104),('1',20,'61','device',104),('100',26,'61','device',104);")
            return c
        env={"CFG_MEATROL1":str(ROOT / "device/meatrolME337.yml"), "CFG_MEATROL1_SECTION":"meatrolME337", "CFG_MEATROL2":str(ROOT / "device/meatrolME3372.yml"), "CFG_MEATROL2_SECTION":"meatrolME337_2"}
        with patch.dict(os.environ,env),patch.object(app,"get_conn",side_effect=fixture):
            client=app.app.test_client()
            data=client.get("/api/solar/consolidado?inicio=1&fin=100").get_json()
            self.assertEqual(data["exportacion_total_kwh"]["valor"],8)
            self.assertEqual([x["device_id"] for x in data["ramas"]],[60,61])
            for fmt in ("csv","xlsx"):
                response=client.get("/api/solar/exportar?inicio=1&fin=100&formato="+fmt)
                self.assertEqual(response.status_code,200)
                if fmt=="csv": rows=list(csv.reader(io.StringIO(response.data.decode("utf-8-sig"))))
                else:
                    wb=load_workbook(io.BytesIO(response.data),read_only=True,data_only=True)
                    rows=list(wb.active.values);wb.close()
                self.assertEqual({str(row[4]) for row in rows[1:] if row[5]=="exportacion_periodo"}, {"60","61","total"})
        with patch.dict(os.environ,{},clear=True),patch.object(app,"get_conn",side_effect=fixture):
            self.assertEqual(app.app.test_client().get("/api/solar/consolidado?inicio=1&fin=100").status_code,503)

    def test_six_configs_through_project_loader(self):
        import logging
        from tests.test_acquisition_08b4 import extract
        load=extract("util.py","cargar_configuracion",{"yaml":yaml,"logging":logging})
        examples=[("sistema.yml","variables_del_sistema",58,None,5),
                  ("sht20.yml","sht20_sensor",59,8,2),
                  ("meatrolME337.yml","meatrolME337",60,1,62),
                  ("meatrolME3372.yml","meatrolME337_2",61,46,62),
                  ("door.yml","door_sensor",17,None,2),
                  ("pyp_Conect.yml","pyp_connect",17,None,1)]
        for name,section,device,slave,count in examples:
            with self.subTest(name=name):
                cfg=load(str(ROOT / "device" / name),section)
                self.assertEqual(cfg.get("id_device",cfg.get("i")),device)
                self.assertEqual(cfg.get("slave_id"),slave)
                self.assertEqual(len(cfg.get("registers",cfg.get("unidades",[]))),count)
