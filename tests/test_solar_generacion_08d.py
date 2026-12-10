import os
import sqlite3
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from db.solar_config import solar_branches, SolarConfigurationError
from db.solar_consolidado import resumen, _generation_energy, agrupaciones, _agrupaciones_original
from db.solar_economico import valoracion_generacion

ROOT = Path(__file__).resolve().parent.parent


class Generacion08D(unittest.TestCase):
    def test_configuracion_produccion(self):
        env = {'CFG_MEATROL1': str(ROOT / 'device/meatrolME337.yml'), 'CFG_MEATROL1_SECTION': 'meatrolME337',
               'CFG_MEATROL2': str(ROOT / 'device/meatrolME3372.yml'), 'CFG_MEATROL2_SECTION': 'meatrolME337_2', 'SAMEE_SOLAR_SITE': 'alkosto'}
        with patch.dict(os.environ, env):
            branches = solar_branches()
        self.assertEqual(set(branches), {60, 61})
        self.assertEqual([(b['gateway'], b['power'], b['positive_energy'], b['reverse_energy']) for b in branches.values()], [(17, 61, 100, 104)] * 2)
        with patch.dict(os.environ, dict(env, CFG_MEATROL2=env['CFG_MEATROL1'], CFG_MEATROL2_SECTION='meatrolME337')):
            with self.assertRaises(SolarConfigurationError): solar_branches()

    def test_identidad_en_servicio_produccion_sin_nombres_conocidos(self):
        import tempfile, yaml
        with tempfile.TemporaryDirectory() as folder:
            env = {'SAMEE_DB_PATH':'/home/pi/SAMEE200-PANELES/scr/data/samee100.db'}
            for index, device in enumerate((29, 30), 1):
                path = Path(folder) / ('alternative' + str(index) + '.yml')
                path.write_text(yaml.safe_dump({'medidores':{'meter':{'id_device':device, 'gateway':{'gateway_id':10}, 'registers':[{'alias':'PTotal','unit':61}, {'alias':'kWh_total','unit':100}, {'alias':'kWh_totalExp','unit':104}]}}}), encoding='utf-8')
                env['CFG_MEATROL'+str(index)] = str(path)
                env['CFG_MEATROL'+str(index)+'_SECTION'] = 'meter'
            with patch.dict(os.environ, env, clear=True):
                with self.assertRaises(SolarConfigurationError): solar_branches()

    def test_generacion_separada_y_economia(self):
        c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.executescript('CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17),(29,17);')
        for device, delta in ((60, 5), (61, 7), (29, 100)):
            for unit, initial, increment in ((100, 10, delta), (104, 3, 0), (61, 8, 0)):
                for t, val in ((1000, initial), (1100, initial + increment)):
                    c.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)', (str(t),val,str(device),17,'device',unit))
        branches = {d: {'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
        data = resumen(c,1000,1100,1100,branches=branches)
        self.assertEqual(data['generacion_total_kwh']['valor'], 12)
        self.assertEqual(data['exportacion_total_kwh']['valor'], 0)
        self.assertEqual(data['participacion_generacion_porcentaje'], {'60':41.67,'61':58.33})
        self.assertEqual(valoracion_generacion(data,Decimal('863.61'),'test')['total']['valor_cop'], 10363.32)

    def test_parcial_y_contador_decreciente(self):
        value = _generation_energy([(100, 10), (200, 12)], False, 50, 300)
        self.assertEqual((value['kwh'], value['quality'], value['cobertura']['inicio_utc'], value['cobertura']['fin_utc']), (2, 'parcial', 100, 200))
        self.assertEqual(_generation_energy([(100, 10), (200, 9)], False, 100, 200)['quality'], 'contador_decreciente')

    def test_cobertura_comun_desfase_y_ausencia(self):
        c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.executescript('CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')
        for d, rows in ((60, [(1000, 10), (1600, 11), (2200, 12)]), (61, [(1002, 20), (1602, 22), (2203, 24)])):
            for t, val in rows:
                c.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)', (str(t), val, str(d), 17, 'device', 100))
        branches = {d: {'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
        data = resumen(c,1000,2203,2203,branches=branches)
        total = data['generacion_total_kwh']
        self.assertEqual(total['quality'], 'parcial')
        self.assertEqual(total['cobertura'], {'inicio_utc':1002,'fin_utc':2200,'completa':False})
        self.assertAlmostEqual(total['valor'], 5.987, places=3)
        self.assertEqual(data['generacion_serie_kwh'][-1]['total_kwh'], total['valor'])
        self.assertAlmostEqual(sum(data['participacion_generacion_porcentaje'].values()), 100, places=1)
        self.assertEqual(valoracion_generacion(data,Decimal('863.61'),'test')['total']['valor_cop'], 5170.43)
        c.execute('DELETE FROM mediciones_detalle WHERE device_id=?', ('61',))
        missing = resumen(c,1000,2203,2203,branches=branches)
        self.assertIsNone(missing['generacion_total_kwh']['valor'])
        c.execute('DELETE FROM mediciones_detalle')
        for d, rows in ((60, [(1000,10),(1100,11)]), (61, [(1300,20),(1400,21)])):
            for t, val in rows:
                c.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)', (str(t),val,str(d),17,'device',100))
        self.assertEqual(resumen(c,1000,1400,1400,branches=branches)['generacion_total_kwh']['quality'], 'cobertura_desalineada')

    def test_intervencion_incierta_y_salto(self):
        from datetime import datetime, timezone
        start = int(datetime(2026, 12, 7, 18, tzinfo=timezone.utc).timestamp())
        result = _generation_energy([(start, 1), (start+600, 2)], False, start, start+600, True)
        self.assertEqual(result['quality'], 'discontinuidad_metrologica_incierta')
        with patch.dict(os.environ, {'SAMEE_SOLAR_MAX_DELTA_KWH': '0.5'}):
            self.assertEqual(_generation_energy([(100,1),(200,2)], False,100,200)['quality'], 'salto_anomalo')

    def test_agrupacion_equivalente_con_consultas_acotadas(self):
        from datetime import datetime, timezone
        c=sqlite3.connect(':memory:'); self.addCleanup(c.close)
        c.executescript('CREATE TABLE dispositivos(device_id INTEGER PRIMARY KEY,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')
        start=int(datetime(2026,12,30,5,tzinfo=timezone.utc).timestamp()); end=start+3*86400
        for d in (60,61):
            for n,t in enumerate(range(start-600,end+601,600)):
                for unit,value in ((61,7.0),(100,float(n)),(104,3.0)):
                    c.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)',(str(t+(d-60)*3),value,str(d),17,'device',unit))
        branches={d:{'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
        for kind in ('dia','mes'):
            expected=_agrupaciones_original(c,start,end,kind,end+600,branches)
            queries=[]; c.set_trace_callback(lambda sql: queries.append(sql) if sql.lstrip().upper().startswith('SELECT') else None)
            actual=agrupaciones(c,start,end,kind,end+600,branches); c.set_trace_callback(None)
            self.assertEqual(actual,expected)
            self.assertEqual(len(queries),2)

    def test_agrupacion_equivalente_discontinuidad_y_errores(self):
        from datetime import datetime, timezone
        start=int(datetime(2026,12,7,5,tzinfo=timezone.utc).timestamp())
        branches={d:{'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
        for case in ('discontinuidad','duplicado','decreciente','salto','laguna'):
            with self.subTest(case=case), sqlite3.connect(':memory:') as c:
                c.executescript('CREATE TABLE dispositivos(device_id INTEGER PRIMARY KEY,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')
                for device in (60,61):
                    for n in range(5):
                        if case=='laguna' and device==60 and n in (1,2,3): continue
                        value = (0 if case=='decreciente' and device==60 and n==3 else (n*10 if case=='salto' and device==60 else n))
                        c.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)',(str(start+n*600),value,str(device),17,'device',100))
                    if case=='duplicado' and device==60:
                        c.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)',(str(start+600),999,str(device),17,'device',100))
                with patch.dict(os.environ,{'SAMEE_SOLAR_MAX_DELTA_KWH':'5'}):
                    for kind in ('dia','mes'):
                        self.assertEqual(agrupaciones(c,start,start+2400,kind,start+2400,branches),_agrupaciones_original(c,start,start+2400,kind,start+2400,branches))

    def test_api_csv_excel_y_agrupaciones(self):
        import csv, io, importlib.util, sys, types
        from unittest.mock import Mock
        from openpyxl import load_workbook
        spec = importlib.util.spec_from_file_location('solar_api_08d', ROOT / 'api/app.py')
        app = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'util': types.ModuleType('util'), 'dotenv': types.SimpleNamespace(load_dotenv=Mock())}), patch('db.samee100_db.init_db'):
            spec.loader.exec_module(app)
        def fixture():
            db = sqlite3.connect(':memory:')
            db.executescript('CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')
            for device, delta in ((60,5),(61,7)):
                for unit, v0, inc in ((100,10,delta),(104,3,0),(61,8,0)):
                    for t, v in ((1000,v0),(1100,v0+inc)):
                        db.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)',(str(t),v,str(device),17,'device',unit))
            return db
        branches = {d: {'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
        with patch.object(app,'get_conn',side_effect=fixture), patch.object(app,'_solar_branches',return_value=branches):
            client = app.app.test_client()
            response = client.get('/api/solar/consolidado?inicio=1000&fin=1100&tarifa_cop_kwh=863.61')
            self.assertEqual(response.status_code,200)
            data = response.get_json()
            self.assertEqual(data['generacion_total_kwh']['valor'],12)
            self.assertEqual(data['exportacion_total_kwh']['valor'],0)
            self.assertEqual(data['economico_generacion']['total']['valor_cop'],10363.32)
            self.assertEqual(data['dispositivos']['60']['contador_positivo_kwh'],10)
            self.assertEqual(data['dispositivos']['61']['contador_inverso_kwh'],3)
            grouped = client.get('/api/solar/agrupaciones?inicio=1000&fin=1100&tipo=dia').get_json()
            self.assertEqual(grouped['periodos'][0]['generacion']['total_kwh']['valor'],12)
            for fmt in ('csv','xlsx'):
                response = client.get('/api/solar/exportar?inicio=1000&fin=1100&formato='+fmt+'&economico=1')
                self.assertEqual(response.status_code,200)
                if fmt == 'csv': rows = list(csv.reader(io.StringIO(response.data.decode('utf-8-sig'))))
                else:
                    wb = load_workbook(io.BytesIO(response.data), read_only=True, data_only=True)
                    rows = list(wb.active.values); wb.close()
                header = rows[0]
                self.assertEqual(list(header[:6]), ['inicio_utc','fin_utc','zona_horaria','timestamp_utc','device_id','variable'])
                records = [dict(zip(header,row)) for row in rows[1:]]
                total = next(r for r in records if str(r['device_id']) == 'total' and r['variable'] == 'generacion_periodo')
                self.assertEqual(float(total['valor']),12)
                self.assertEqual(float(total['valor_cop']),10363.32)
                self.assertEqual({str(r['device_id']) for r in records if r['variable'] == 'contador_inverso'}, {'60','61'})
                self.assertEqual({float(r['valor']) for r in records if r['variable'] == 'exportacion_periodo'}, {0.0})

    def test_api_y_exportaciones_casos_incompletos(self):
        import csv, io, importlib.util, sys, types
        from unittest.mock import Mock
        from openpyxl import load_workbook
        spec = importlib.util.spec_from_file_location('solar_api_scenarios_08d', ROOT / 'api/app.py')
        app = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'util': types.ModuleType('util'), 'dotenv': types.SimpleNamespace(load_dotenv=Mock())}), patch('db.samee100_db.init_db'):
            spec.loader.exec_module(app)
        branches = {d: {'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
        scenarios = {
            'ausente': ({60:[(1000,10),(1100,11)],61:[]}, 'insuficiente'),
            'parcial': ({60:[(1010,10),(1090,11)],61:[(1012,20),(1092,22)]}, 'parcial'),
            'sin_solapamiento': ({60:[(1000,10),(1040,11)],61:[(1060,20),(1100,21)]}, 'cobertura_desalineada'),
            'constante': ({60:[(1000,10),(1100,10)],61:[(1000,20),(1100,20)]}, 'completo'),
            'reinicio': ({60:[(1000,10),(1100,1)],61:[(1000,20),(1100,21)]}, 'insuficiente'),
        }
        for name, (samples, expected) in scenarios.items():
            def fixture():
                db=sqlite3.connect(':memory:')
                db.executescript('CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')
                for d, points in samples.items():
                    for t,v in points:
                        db.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)',(str(t),v,str(d),17,'device',100))
                return db
            with self.subTest(name=name), patch.object(app,'get_conn',side_effect=fixture), patch.object(app,'_solar_branches',return_value=branches):
                connection=fixture()
                try:
                    for kind in ('dia','mes'):
                        self.assertEqual(agrupaciones(connection,1000,1100,kind,1100,branches), _agrupaciones_original(connection,1000,1100,kind,1100,branches))
                finally:
                    connection.close()
                client=app.app.test_client()
                data=client.get('/api/solar/consolidado?inicio=1000&fin=1100').get_json()
                total=data['generacion_total_kwh']; self.assertEqual(total['quality'],expected)
                for fmt in ('csv','xlsx'):
                    response=client.get('/api/solar/exportar?inicio=1000&fin=1100&formato='+fmt)
                    self.assertEqual(response.status_code,200)
                    if fmt=='csv': rows=list(csv.reader(io.StringIO(response.data.decode('utf-8-sig'))))
                    else:
                        wb=load_workbook(io.BytesIO(response.data),read_only=True,data_only=True); rows=list(wb.active.values); wb.close()
                    record=next(r for r in (dict(zip(rows[0], row)) for row in rows[1:]) if str(r['device_id'])=='total' and r['variable']=='generacion_periodo')
                    self.assertEqual(record['calidad'],expected)
                    if total['valor'] is None: self.assertIn(record['valor'], (None,''))
                    else: self.assertEqual(float(record['valor']),total['valor'])


if __name__ == '__main__': unittest.main()
