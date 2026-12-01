import csv
import importlib.util
import io
import sqlite3
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch
from openpyxl import load_workbook
from db.reporte_excel import crear_reporte_solar_consolidado
from db.solar_consolidado import _samples, resumen

ROOT=Path(__file__).resolve().parents[1]

class BatchTests(unittest.TestCase):
    def test_divide_excel_repite_cabeceras_sin_perder_filas(self):
        rows=[['id','valor']]+[[n,n*2] for n in range(7)]
        output=crear_reporte_solar_consolidado(iter(rows),max_filas=3)
        wb=load_workbook(output,read_only=False,data_only=True)
        self.assertEqual(len(wb.sheetnames),4)
        seen=[]
        for ws in wb:
            items=list(ws.values); self.assertEqual(list(items[0]),rows[0]); self.assertEqual(ws.auto_filter.ref, f'A1:B{len(items)}'); seen.extend(map(list,items[1:]))
        self.assertEqual(seen,rows[1:]); wb.close(); output.close()
        with self.assertRaises(ValueError): crear_reporte_solar_consolidado(iter(rows),max_filas=1)
    def test_lecturas_ordenadas_y_duplicados_conflictivos(self):
        c=sqlite3.connect(':memory:'); self.addCleanup(c.close)
        c.executescript("CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(29,10);")
        c.executemany('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,source_type,unit_id) VALUES(?,?,\'29\',\'device\',61)', [('010',0),('2',-1),('10',5),('20',0)])
        rows,conflict=_samples(c,29,61,0,100)
        self.assertEqual(rows,[(2,-1.0),(10,5.0),(20,0.0)]); self.assertTrue(conflict)
    def test_csv_interrumpido_y_parametros_invalidos(self):
        spec=importlib.util.spec_from_file_location('app_stream_08c08',ROOT/'api/app.py'); module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'util':types.ModuleType('util'),'dotenv':types.SimpleNamespace(load_dotenv=Mock())}),patch('db.samee100_db.init_db'):
            spec.loader.exec_module(module)
        def conn():
            c=sqlite3.connect(':memory:')
            c.executescript("CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER);")
            return c
        with patch.object(module,'get_conn',side_effect=conn):
            response=module.app.test_client().get('/api/solar/exportar?inicio=1&fin=100&formato=csv',buffered=False)
            self.assertEqual(response.status_code,200); self.assertTrue(response.is_streamed)
            first=next(iter(response.response)); self.assertTrue(first)
            response.close()
        self.assertEqual(module.app.test_client().get('/api/solar/exportar?inicio=100&fin=1').status_code,400)
    def test_consultas_concurrentes_sobre_misma_base(self):
        with tempfile.TemporaryDirectory(prefix='samee_concurrent_') as td:
            path=Path(td)/'sintetica.db'; c=sqlite3.connect(path)
            c.executescript("CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(29,10),(30,10);")
            c.executemany('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,source_type,unit_id) VALUES(?,?,?,?,?)',[(str(t),float(t/600),str(d),'device',104) for d in (29,30) for t in range(0,86401,600)])
            c.commit(); c.close()
            def query(_):
                db=sqlite3.connect(path)
                try: return resumen(db,0,86400,86400)['exportacion_total_kwh']
                finally: db.close()
            with ThreadPoolExecutor(max_workers=2) as pool: result=list(pool.map(query,range(2)))
            self.assertEqual(result,[{'valor':288.0,'quality':'completo'}]*2)

if __name__=='__main__': unittest.main()
