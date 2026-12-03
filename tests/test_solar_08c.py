import importlib.util
import sqlite3
import sys
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from db.solar_consolidado import resumen, agrupaciones
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).resolve().parents[1]

class SolarTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.executescript('''CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER);
        CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY, timestamp_utc TEXT, valor REAL,
        device_id TEXT, gateway_id INTEGER, source_type TEXT, unit_id INTEGER);
        INSERT INTO dispositivos VALUES(29,10),(30,10),(31,10);''')
        self.addCleanup(self.db.close)
    def add(self, device, unit, t, value, gateway=None):
        self.db.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)', (str(t), value, str(device), gateway, 'device', unit))
    def test_individual_total_and_shares(self):
        for d,p,start,end in [(29,2,10,12),(30,3,100,106),(31,100,0,1000)]:
            self.add(d,61,99,p); self.add(d,104,0,start); self.add(d,104,100,end)
        data=resumen(self.db,0,100,100)
        self.assertEqual(data['potencia_total_kw'], {'valor':5.0,'quality':'completo'})
        self.assertEqual(data['exportacion_total_kwh']['valor'],8)
        self.assertEqual(data['contador_exportacion_total_kwh']['valor'],110)
        self.assertEqual(data['potencia_total_serie_kw'], [{'timestamp_utc':99,'valor':5.0,'quality':'simultanea'}])
        self.assertEqual(data['participacion_porcentaje'],{'29':25.0,'30':75.0})
        self.assertEqual(data['dispositivos']['29']['contador_exportacion_kwh'],10)
    def test_partial_zero_and_stale(self):
        self.add(29,61,99,0); self.add(29,104,0,5); self.add(29,104,100,5)
        result=resumen(self.db,0,100,100)
        self.assertEqual(result['potencia_total_kw'],{'valor':0.0,'quality':'parcial'})
        self.assertEqual(result['exportacion_total_kwh'],{'valor':0.0,'quality':'parcial'})
        self.assertIsNone(result['participacion_porcentaje']['29'])
        self.assertIsNone(resumen(self.db,0,100,1400)['potencia_total_kw']['valor'])
    def test_negative_power_and_skew(self):
        self.add(29,61,1,-2); self.add(30,61,199,3)
        result=resumen(self.db,0,200,200)
        self.assertEqual(result['dispositivos']['29']['potencia_kw'],-2)
        self.assertEqual(result['potencia_total_kw']['quality'],'desalineado')
    def test_resets_jumps_gaps_and_boundaries(self):
        for samples, quality in [([(0,10),(100,9)],'contador_decreciente'), ([(0,0),(100,51)],'salto_anomalo'), ([(0,0),(1500,1)],'laguna'), ([(1,0),(100,1)],'insuficiente')]:
            with self.subTest(quality=quality):
                self.db.execute('DELETE FROM mediciones_detalle')
                for t,v in samples: self.add(29,104,t,v)
                end=1500 if quality=='laguna' else 100
                with patch.dict('os.environ', {'SAMEE_SOLAR_MAX_DELTA_KWH':'50'}):
                    self.assertEqual(resumen(self.db,0,end,end)['dispositivos']['29']['exportacion_periodo']['quality'],quality)
    def test_duplicates_and_order(self):
        self.add(29,104,100,7); self.add(29,104,0,5); self.add(29,104,100,7)
        self.assertEqual(resumen(self.db,0,100,100)['dispositivos']['29']['exportacion_periodo']['kwh'],2)
        self.add(29,104,100,8)
        self.assertEqual(resumen(self.db,0,100,100)['dispositivos']['29']['exportacion_periodo']['quality'],'duplicado_conflictivo_o_invalido')
    def test_gateway_and_empty(self):
        self.add(29,61,100,9,99)
        self.assertIsNone(resumen(self.db,0,100,100)['potencia_total_kw']['valor'])

class CalendarTests(SolarTests):
    def test_midnight_interpolation_and_percentages(self):
        zone=timezone(timedelta(hours=-5))
        start=int(datetime(2025,12,31,tzinfo=zone).timestamp())
        end=start+86400
        # Lecturas cada 600 s, desplazadas 300 s respecto a medianoche.
        for device, step in [(29,1),(30,3)]:
            for n in range(146):
                self.add(device,104,start-300+n*600,n*step)
        data=agrupaciones(self.db,start,end,'dia',end+300)['periodos'][0]
        self.assertEqual(data['periodo_local'],'2025-12-31')
        self.assertEqual(data['dispositivos']['29']['quality'],'estimado')
        self.assertEqual(data['participacion_quality'],'estimada')
        self.assertEqual(data['participacion_porcentaje'],{'29':25.0,'30':75.0})
        self.assertEqual(data['total_kwh']['valor'],576)
    def test_month_missing_day_and_year_boundary(self):
        zone=timezone(timedelta(hours=-5))
        start=int(datetime(2025,12,1,tzinfo=zone).timestamp())
        end=int(datetime(2026,2,1,tzinfo=zone).timestamp())
        for device in (29,30):
            for n in range(0, int((end-start)/600)+1):
                if 15*86400 <= n*600 < 16*86400: continue
                self.add(device,104,start+n*600,n)
        groups=agrupaciones(self.db,start,end,'mes',end)['periodos']
        self.assertEqual([g['periodo_local'] for g in groups],['2025-12','2026-01'])
        self.assertEqual(groups[0]['dispositivos']['29']['quality'],'laguna')
        self.assertIsNone(groups[0]['participacion_porcentaje']['29'])
        self.assertEqual(groups[1]['dispositivos']['29']['quality'],'valido')
    def test_missing_boundary_and_different_frequencies(self):
        for t in (0,600,1200): self.add(29,104,t,t/600)
        for t in (0,300,600,900,1200): self.add(30,104,t,t/300)
        row=agrupaciones(self.db,0,1200,'dia',1200)['periodos'][0]
        self.assertEqual(row['total_kwh']['valor'],6)
        self.assertEqual(row['participacion_porcentaje'],{'29':33.33,'30':66.67})
        self.db.execute("DELETE FROM mediciones_detalle WHERE device_id='30' AND timestamp_utc='1200'")
        row=agrupaciones(self.db,0,1200,'dia',1200)['periodos'][0]
        self.assertEqual(row['total_kwh']['quality'],'parcial')
        self.assertIsNone(row['participacion_porcentaje']['29'])
    def test_unconfigured_limit_and_bad_configuration(self):
        self.add(29,104,0,0); self.add(29,104,100,51)
        with patch.dict('os.environ', {}, clear=True):
            item=resumen(self.db,0,100,100,branches={29: {'gateway':10,'power':61,'energy':104},30: {'gateway':10,'power':61,'energy':104}})['dispositivos']['29']['exportacion_periodo']
            self.assertEqual(item['kwh'],51)
            self.assertEqual(item['control_salto'],'no_configurado')
        with patch.dict('os.environ', {'SAMEE_SOLAR_MAX_DELTA_KWH':'0'}):
            with self.assertRaises(ValueError): resumen(self.db,0,100,100)

class RangeTests(SolarTests):
    def test_asof_alignment_and_exclusive_end(self):
        self.add(29,61,100,2); self.add(30,61,130,3)
        self.add(29,61,180,4); self.add(30,61,300,99)
        with patch.dict('os.environ', {'SAMEE_SOLAR_POWER_SKEW_S':'60'}):
            row=resumen(self.db,0,300,300)
        self.assertEqual(row['intervalo'],'[inicio, fin)')
        self.assertEqual(row['potencia_total_serie_kw'],[
            {'timestamp_utc':100,'valor':None,'quality':'insuficiente'},
            {'timestamp_utc':130,'valor':5.0,'quality':'muestra_retenida'},
            {'timestamp_utc':180,'valor':7.0,'quality':'muestra_retenida'}])
    def test_alignment_rejects_old_sample(self):
        self.add(29,61,10,1); self.add(30,61,150,2)
        with patch.dict('os.environ', {'SAMEE_SOLAR_POWER_SKEW_S':'30'}):
            series=resumen(self.db,0,200,200)['potencia_total_serie_kw']
        self.assertIsNone(series[-1]['valor'])
    def test_range_interpolated_energy_series(self):
        for d,factor in ((29,1),(30,3)):
            for t in (0,600,1200): self.add(d,104,t,t/600*factor)
        result=resumen(self.db,300,900,1200)
        self.assertEqual(result['dispositivos']['29']['exportacion_periodo']['quality'],'estimado')
        self.assertEqual(result['participacion_porcentaje'],{'29':25.0,'30':75.0})
        self.assertEqual(result['exportacion_serie_kwh'][0]['total_kwh'],0)
        self.assertEqual(result['exportacion_serie_kwh'][-1]['total_kwh'],4)
        self.assertEqual(result['exportacion_serie_kwh'][-1]['quality'],'estimado')
    def test_range_across_new_year_and_hours(self):
        start=int(datetime(2025,12,31,23,30,tzinfo=timezone(timedelta(hours=-5))).timestamp())
        end=start+7200
        for d in (29,30):
            for t in range(start,end+1,600): self.add(d,104,t,(t-start)/600)
        self.assertEqual(resumen(self.db,start,end,end)['exportacion_total_kwh']['valor'],24)

class ApiTests(unittest.TestCase):
    def test_contract_and_invalid_range(self):
        import db.reporte_excel
        spec=importlib.util.spec_from_file_location('app_08c_test', ROOT/'api/app.py')
        module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'util':types.ModuleType('util'), 'dotenv':types.SimpleNamespace(load_dotenv=Mock())}), patch('db.samee100_db.init_db'):
            spec.loader.exec_module(module)
        db=sqlite3.connect(':memory:')
        db.executescript('CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER, timestamp_utc TEXT, valor REAL, device_id TEXT, gateway_id INTEGER, source_type TEXT, unit_id INTEGER);')
        with patch.object(module,'get_conn',return_value=db):
            response=module.app.test_client().get('/api/solar/consolidado?inicio=1&fin=100')
        self.assertEqual(response.status_code,200)
        self.assertFalse(response.get_json()['generacion_confirmada'])
        self.assertEqual(module.app.test_client().get('/api/solar/consolidado?inicio=100&fin=1').status_code,400)
        self.assertEqual(module.app.test_client().get('/api/solar/consolidado?inicio=1000').status_code,400)
        self.assertEqual(module.app.test_client().get('/api/solar/consolidado?inicio=abc&fin=100').status_code,400)
        self.assertEqual(module.app.test_client().get('/api/solar/consolidado?inicio=1700000000000&fin=1700000060000').status_code,400)
        self.assertEqual(module.app.test_client().get('/api/solar/agrupaciones?inicio=1&fin=100&tipo=semana').status_code,400)
        db2=sqlite3.connect(':memory:')
        db2.executescript("CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER, timestamp_utc TEXT, valor REAL, device_id TEXT, gateway_id INTEGER, source_type TEXT, unit_id INTEGER);")
        with patch.object(module,'get_conn',return_value=db2):
            response=module.app.test_client().get('/api/solar/agrupaciones?inicio=1&fin=100&tipo=mes')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.get_json()['zona_horaria'],'America/Bogota')
        self.assertEqual(response.get_json()['periodos'][0]['total_kwh']['quality'],'sin_datos')
        from io import BytesIO
        from openpyxl import load_workbook
        for fmt in ('csv', 'xlsx'):
            fixture=sqlite3.connect(':memory:')
            fixture.executescript("CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY, timestamp_utc TEXT, valor REAL, device_id TEXT, gateway_id INTEGER, source_type TEXT, unit_id INTEGER); INSERT INTO dispositivos VALUES(29,10),(30,10); INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,source_type,unit_id) VALUES('1',10,'29','device',104),('100',12,'29','device',104),('1',20,'30','device',104),('100',26,'30','device',104);")
            with patch.object(module,'get_conn',return_value=fixture):
                result=module.app.test_client().get('/api/solar/exportar?inicio=1&fin=100&formato='+fmt)
            self.assertEqual(result.status_code,200)
            if fmt == 'csv':
                text=result.data.decode('utf-8-sig')
                self.assertIn('exportacion_periodo',text)
                self.assertIn('America/Bogota',text)
                self.assertIn('completo',text)
            else:
                sheet=load_workbook(BytesIO(result.data)).active
                self.assertEqual(sheet['A2'].value,1)
                self.assertEqual(sheet['E2'].value,'29')
                self.assertEqual(sheet['G2'].value,2)
        self.assertEqual(module.app.test_client().get('/api/solar/exportar?inicio=1&fin=100&formato=pdf').status_code,400)

if __name__ == '__main__': unittest.main()
