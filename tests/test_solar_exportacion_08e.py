import unittest
from unittest.mock import patch
from unittest.mock import Mock
import importlib.util
import sys
import types
from pathlib import Path

spec = importlib.util.spec_from_file_location('solar_export_test_08e', Path(__file__).resolve().parents[1] / 'api/app.py')
module = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'util': types.ModuleType('util'), 'dotenv': types.SimpleNamespace(load_dotenv=Mock())}), patch('db.samee100_db.init_db'):
    spec.loader.exec_module(module)
app, _solar_export_lock = module.app, module._solar_export_lock


class ExportLimits08E(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_synthetic_407_api_csv_excel(self):
        import sqlite3, csv, io
        from openpyxl import load_workbook
        start = 1796706000  # Synthetic period; not Raspberry evidence.
        end = start + 86400
        branches = {d: {'gateway': 17, 'power': 61, 'energy': 104, 'positive_energy': 100} for d in (60, 61)}
        def fixture():
            conn = sqlite3.connect(':memory:')
            conn.executescript("CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);")
            for d, total in ((60,170),(61,237)):
                for n in range(145):
                    for unit, value in ((100, 1000 + total*n/144), (104, 12), (61, 8)):
                        conn.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)', (str(start+n*600),value,str(d),17,'device',unit))
            return conn
        with patch.object(module, 'get_conn', side_effect=fixture), patch.object(module, '_solar_branches', return_value=branches):
            url = f'inicio={start}&fin={end}&tarifa_cop_kwh=863.61'
            data = self.client.get('/api/solar/consolidado?'+url).get_json()
            self.assertAlmostEqual(data['generacion_total_kwh']['valor'],407)
            self.assertAlmostEqual(data['exportacion_total_kwh']['valor'],0)
            self.assertEqual(data['economico_generacion']['total']['valor_cop'],351489.27)
            results = {}
            for economic in (0, 1):
              for fmt in ('csv','xlsx'):
                response = self.client.get('/api/solar/exportar?'+url+'&economico='+str(economic)+'&formato='+fmt)
                self.assertEqual(response.status_code,200)
                if fmt == 'csv':
                    rows = list(csv.reader(io.StringIO(response.data.decode('utf-8-sig'))))
                else:
                    book=load_workbook(io.BytesIO(response.data),read_only=True,data_only=True)
                    rows=list(book.active.values); book.close()
                self.assertEqual(len(rows[0]), 23 if economic else 16)
                self.assertEqual('valor_cop' in rows[0], bool(economic))
                results[economic,fmt] = rows
                if not economic:
                    continue
                records=[dict(zip(rows[0],r)) for r in rows[1:]]
                total=next(r for r in records if str(r['device_id'])=='total' and r['variable']=='generacion_periodo')
                self.assertAlmostEqual(float(total['valor']),407)
                self.assertEqual(float(total['valor_cop']),data['economico_generacion']['total']['valor_cop'])
                for dev, value in (('60',170),('61',237)):
                    branch=next(r for r in records if str(r['device_id'])==dev and r['variable']=='generacion_comun_periodo')
                    self.assertAlmostEqual(float(branch['valor']),value)
                    self.assertEqual(float(branch['valor_cop']),data['economico_generacion']['dispositivos'][dev]['valor_cop'])
            for economic in (0,1):
                csv_rows, xlsx_rows = results[economic,'csv'], results[economic,'xlsx']
                self.assertEqual(len(csv_rows),len(xlsx_rows))
                for csv_row, xlsx_row in zip(csv_rows,xlsx_rows):
                    self.assertEqual(len(csv_row),len(csv_rows[0]))
                    self.assertLessEqual(len(xlsx_row),len(xlsx_rows[0]))
                    xlsx_row = list(xlsx_row) + [None] * (len(xlsx_rows[0]) - len(xlsx_row))
                    for csv_value, xlsx_value in zip(csv_row,xlsx_row):
                        if xlsx_value is None: self.assertEqual(csv_value,'')
                        elif isinstance(xlsx_value,bool): self.assertEqual(csv_value,str(xlsx_value))
                        elif isinstance(xlsx_value,(int,float)):
                            import math
                            self.assertTrue(math.isclose(float(csv_value),float(xlsx_value),rel_tol=1e-14,abs_tol=1e-9))
                        else: self.assertEqual(csv_value,str(xlsx_value))

            with patch('db.reporte_excel.crear_reporte_solar_consolidado', side_effect=RuntimeError('synthetic generator failure')):
                failure=self.client.get('/api/solar/exportar?'+url+'&formato=xlsx')
            self.assertEqual(failure.status_code,500)
            self.assertTrue(failure.is_json)
            self.assertNotIn('attachment',failure.headers.get('Content-Disposition',''))
            self.assertTrue(_solar_export_lock.acquire(blocking=False))
            _solar_export_lock.release()

    def test_preflight_rejects_excess_before_consolidation(self):
        import sqlite3
        def fixture():
            c=sqlite3.connect(':memory:')
            c.executescript("CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);")
            c.executemany("INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,1,'60',17,'device',61)", [(str(x),) for x in range(1,13)])
            c.commit()
            return c
        branches={d:{'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
        with patch.object(module,'get_conn',side_effect=fixture), patch.object(module,'_solar_branches',return_value=branches), patch.object(module,'_SOLAR_EXPORT_MAX_SAMPLES',10), patch('db.solar_consolidado.resumen',side_effect=AssertionError('must not consolidate')):
            response=self.client.get('/api/solar/exportar?inicio=1&fin=100&formato=csv')
        self.assertEqual(response.status_code,413)

    def test_empty_sqlite_returns_controlled_error(self):
        import sqlite3
        def fixture():
            c = sqlite3.connect(':memory:')
            c.executescript("CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);")
            return c
        branches={d:{'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
        with patch.object(module,'get_conn',side_effect=fixture), patch.object(module,'_solar_branches',return_value=branches):
            for fmt in ('csv','xlsx'):
                response=self.client.get('/api/solar/exportar?inicio=1000&fin=1100&formato='+fmt)
                self.assertEqual(response.status_code,404)
                self.assertTrue(response.is_json)
                self.assertIn('No hay lecturas',response.get_json()['error'])
                self.assertNotIn('attachment',response.headers.get('Content-Disposition',''))

    def test_only_outside_samples_and_valid_interpolation(self):
        import sqlite3
        branches={d:{'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
        def fixture(bracket):
            c=sqlite3.connect(':memory:')
            c.executescript("CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);")
            for device in (60,61):
                for t,v in ([(900,10),(1200,13)] if bracket else [(900,10)]):
                    c.execute("INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,17,'device',100)",(str(t),v,str(device)))
            return c
        with patch.object(module,'_solar_branches',return_value=branches):
            for fmt in ('csv','xlsx'):
                with patch.object(module,'get_conn',side_effect=lambda:fixture(False)):
                    self.assertEqual(self.client.get('/api/solar/exportar?inicio=1000&fin=1100&formato='+fmt).status_code,404)
                with patch.object(module,'get_conn',side_effect=lambda:fixture(True)):
                    self.assertEqual(self.client.get('/api/solar/exportar?inicio=1000&fin=1100&formato='+fmt).status_code,200)

    def test_excel_cleans_own_temporaries_on_exceptions(self):
        from db.reporte_excel import crear_reporte_solar_consolidado
        from openpyxl.worksheet._writer import ALL_TEMP_FILES
        from openpyxl import Workbook
        before=set(ALL_TEMP_FILES)
        def failing_rows():
            yield ['valor']
            yield [1]
            raise RuntimeError('synthetic row failure')
        with self.assertRaises(RuntimeError):
            crear_reporte_solar_consolidado(failing_rows())
        self.assertEqual(set(ALL_TEMP_FILES),before)
        with patch.object(Workbook,'save',side_effect=OSError('synthetic disk failure')):
            with self.assertRaises(OSError):
                crear_reporte_solar_consolidado(iter([['valor'],[1]]))
        self.assertEqual(set(ALL_TEMP_FILES),before)

    def test_limits_before_database(self):
        for fmt, days in [('csv', 2), ('xlsx', 2)]:
            response = self.client.get(f'/api/solar/exportar?inicio=1&fin={1 + days * 86400}&formato={fmt}')
            self.assertEqual(response.status_code, 400)
            self.assertIn('límite', response.get_json()['error'])

    def test_busy_does_not_access_database(self):
        self.assertTrue(_solar_export_lock.acquire(blocking=False))
        try:
            with patch.object(module, 'get_conn', side_effect=AssertionError('database accessed')):
                response = self.client.get('/api/solar/exportar?inicio=1&fin=100&formato=csv')
            self.assertEqual(response.status_code, 429)
        finally:
            _solar_export_lock.release()

    def test_concurrent_requests_release_lock(self):
        import threading
        entered, finish = threading.Event(), threading.Event()
        result = []
        def blocked_connection():
            entered.set()
            if not finish.wait(5):
                raise RuntimeError('test timed out')
            raise OSError('synthetic failure')
        def first():
            with app.test_client() as client:
                result.append(client.get('/api/solar/exportar?inicio=1&fin=100&formato=csv').status_code)
        with patch.object(module, 'get_conn', side_effect=blocked_connection):
            thread = threading.Thread(target=first)
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.client.get('/api/solar/exportar?inicio=1&fin=100&formato=xlsx').status_code,429)
            finally:
                finish.set()
                thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result,[503])
        self.assertTrue(_solar_export_lock.acquire(blocking=False))
        _solar_export_lock.release()

    def test_invalid_tariff(self):
        response = self.client.get('/api/solar/exportar?inicio=1&fin=100&formato=csv&economico=1&tarifa_cop_kwh=-1')
        self.assertEqual(response.status_code, 400)

    def test_lock_released_on_failure(self):
        with patch.object(module, 'get_conn', side_effect=OSError('synthetic failure')):
            response = self.client.get('/api/solar/exportar?inicio=1&fin=100&formato=csv')
        self.assertEqual(response.status_code, 503)
        self.assertTrue(_solar_export_lock.acquire(blocking=False))
        _solar_export_lock.release()


if __name__ == '__main__':
    unittest.main()
