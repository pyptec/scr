import csv
import importlib.util
import io
import sqlite3
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from openpyxl import load_workbook
from db.solar_consolidado import optimizar_visual, reducir_potencia_visual, resumen

ROOT=Path(__file__).resolve().parents[1]

def conn_fixture():
    c=sqlite3.connect(':memory:')
    c.executescript('''CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER);
    CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY, timestamp_utc TEXT, valor REAL, device_id TEXT, gateway_id INTEGER, source_type TEXT, unit_id INTEGER);
    INSERT INTO dispositivos VALUES(29,10),(30,10);''')
    for d in (29,30):
        for n in range(2105):
            c.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,source_type,unit_id) VALUES(?,?,?,?,?)',(str(n*600),n*(d-28),str(d),'device',104))
        for t,v in ((0,0),(600,-2 if d==29 else 4),(1200,9),(1800,3)):
            c.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,source_type,unit_id) VALUES(?,?,?,?,?)',(str(t),v,str(d),'device',61))
    return c

class VisualTests(unittest.TestCase):
    def test_extremos_negativos_nulos_y_lagunas(self):
        rows=[{'timestamp_utc':i*10,'valor':float(i%7),'quality':'simultanea'} for i in range(500)]
        rows[123]['valor']=999; rows[234]['valor']=-23; rows[300]['valor']=None; rows[400]['quality']='muestra_retenida'
        rows += [{'timestamp_utc':9000,'valor':2.0,'quality':'simultanea'}]
        result=reducir_potencia_visual(rows,40,20)
        self.assertLess(len(result),len(rows))
        self.assertEqual(result[0],rows[0]); self.assertEqual(result[-1],rows[-1])
        self.assertIn(rows[123],result); self.assertIn(rows[234],result); self.assertIn(rows[300],result)
        self.assertIn(rows[399],result); self.assertIn(rows[400],result)
        self.assertTrue(any(p.get('quality')=='laguna' and p['valor'] is None for p in result))
    def test_kpi_igual_y_exportacion_sin_reduccion(self):
        with conn_fixture() as c:
            raw=resumen(c,0,2104*600,2104*600)
            reduced=optimizar_visual(resumen(c,0,2104*600,2104*600),40)
            full=resumen(c,0,2104*600,2104*600,limitar_energia=False)
        self.assertEqual(raw['exportacion_total_kwh'],reduced['exportacion_total_kwh'])
        self.assertEqual(raw['participacion_porcentaje'],reduced['participacion_porcentaje'])
        self.assertEqual(raw['dispositivos']['29']['exportacion_periodo'],reduced['dispositivos']['29']['exportacion_periodo'])
        self.assertEqual(len(raw['exportacion_serie_kwh']),2000)
        self.assertEqual(len(full['exportacion_serie_kwh']),2105)
        self.assertFalse(full['exportacion_serie_limitada'])

class ApiVisualTests(unittest.TestCase):
    def test_endpoint_compatible_y_opcional(self):
        spec=importlib.util.spec_from_file_location('app_visual_08c07',ROOT/'api/app.py')
        module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'util':types.ModuleType('util'),'dotenv':types.SimpleNamespace(load_dotenv=Mock())}),patch('db.samee100_db.init_db'):
            spec.loader.exec_module(module)
        with patch.object(module,'get_conn',side_effect=conn_fixture):
            default=module.app.test_client().get('/api/solar/consolidado?inicio=0&fin=1262400')
            visual=module.app.test_client().get('/api/solar/consolidado?inicio=0&fin=1262400&visual=1&limite_visual=40')
        self.assertEqual(default.status_code,200); self.assertEqual(visual.status_code,200)
        self.assertNotIn('visualizacion',default.get_json())
        self.assertEqual(visual.get_json()['visualizacion']['limite_orientativo'],40)
        self.assertEqual(default.get_json()['exportacion_total_kwh'],visual.get_json()['exportacion_total_kwh'])
        self.assertEqual(module.app.test_client().get('/api/solar/consolidado?inicio=0&fin=1262400&visual=1&limite_visual=1').status_code,400)

class ExportAuditTests(unittest.TestCase):
    def test_todas_las_filas_csv_xlsx_con_api(self):
        spec=importlib.util.spec_from_file_location('app_08c07_test',ROOT/'api/app.py')
        module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'util':types.ModuleType('util'),'dotenv':types.SimpleNamespace(load_dotenv=Mock())}),patch('db.samee100_db.init_db'):
            spec.loader.exec_module(module)
        end=86400  # Limite inicial XLSX 08E.
        with conn_fixture() as c: expected=resumen(c,0,end,end,limitar_energia=False)
        downloads=[]
        for fmt in ('csv','xlsx'):
            with patch.object(module,'get_conn',side_effect=conn_fixture):
                response=module.app.test_client().get(f'/api/solar/exportar?inicio=0&fin={end}&formato={fmt}')
            self.assertEqual(response.status_code,200)
            if fmt=='csv':
                rows=list(csv.reader(io.StringIO(response.data.decode('utf-8-sig'))))
            else:
                wb=load_workbook(io.BytesIO(response.data),read_only=True,data_only=True)
                rows=[['' if x is None else str(x) for x in row] for row in wb.active.values]
                wb.close()
            downloads.append(rows)
        self.assertEqual(len(downloads[0]),len(downloads[1]))
        for csv_row, xlsx_row in zip(downloads[0],downloads[1]):
            for left,right in zip(csv_row,xlsx_row):
                try:
                    self.assertEqual(float(left),float(right))
                except ValueError:
                    self.assertEqual(left,right)
        header=downloads[0][0]
        records=[dict(zip(header,row)) for row in downloads[0][1:]]
        self.assertTrue(all(r['inicio_utc']=='0' and r['fin_utc']==str(end) and r['zona_horaria']=='America/Bogota' for r in records))
        self.assertTrue(all(r['serie_energia_reducida']=='False' for r in records))
        for device in ('29','30'):
            actual=[r for r in records if r['device_id']==device and r['variable']=='potencia']
            points=expected['dispositivos'][device]['potencia_serie_kw']
            self.assertEqual([(int(r['timestamp_utc']),float(r['valor'])) for r in actual],[(p['timestamp_utc'],p['valor']) for p in points])
            energy=[r for r in records if r['device_id']==device and r['variable']=='exportacion_acumulada_periodo']
            self.assertEqual(len(energy),len(expected['exportacion_serie_kwh']))
            for row,point in zip(energy,expected['exportacion_serie_kwh']):
                self.assertEqual(int(row['timestamp_utc']),point['timestamp_utc'])
                value=point['dispositivos_kwh'][device]
                self.assertEqual(None if row['valor']=='' else float(row['valor']),value)
                self.assertEqual(row['calidad'],point['quality'])
                self.assertEqual(row['unidad'],'kWh')
        total=[r for r in records if r['device_id']=='total' and r['variable']=='potencia']
        self.assertEqual([(int(r['timestamp_utc']),None if r['valor']=='' else float(r['valor']),r['calidad']) for r in total],[(p['timestamp_utc'],p['valor'],p['quality']) for p in expected['potencia_total_serie_kw']])
        accumulated=[r for r in records if r['device_id']=='total' and r['variable']=='exportacion_acumulada_periodo']
        self.assertEqual([(int(r['timestamp_utc']),None if r['valor']=='' else float(r['valor']),r['calidad']) for r in accumulated],[(p['timestamp_utc'],p['total_kwh'],p['quality']) for p in expected['exportacion_serie_kwh']])
        period=[r for r in records if r['variable']=='exportacion_periodo']
        self.assertEqual(len(period),3)
        self.assertEqual(float(next(r['valor'] for r in period if r['device_id']=='total')),expected['exportacion_total_kwh']['valor'])
        for device in ('29','30'):
            row=next(r for r in period if r['device_id']==device)
            energy=expected['dispositivos'][device]['exportacion_periodo']
            self.assertEqual(float(row['valor']),energy['kwh'])
            self.assertEqual(row['calidad'],energy['quality'])
            self.assertEqual(row['metodo'],energy['metodo'])
            self.assertEqual(row['cobertura_completa'],str(energy['cobertura']['completa']))
            self.assertEqual(row['control_salto'],energy['control_salto'])

if __name__=='__main__': unittest.main()
