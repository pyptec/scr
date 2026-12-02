import copy
import csv
import importlib.util
import io
import sys
import types
import unittest
from decimal import Decimal, ROUND_HALF_UP
from unittest.mock import Mock, patch

from openpyxl import load_workbook
from db.solar_consolidado import resumen
from db.solar_economico import importe, valoracion
from tests.test_solar_economico_08c12 import fixture

LIMIT = Decimal('99999999999.99')

def expected(energy, rate):
    if energy is None:
        return None
    value = (Decimal(str(energy)) * Decimal(rate)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    return float(value) if abs(value) <= LIMIT else None

class LimitesEconomicos(unittest.TestCase):
    def test_api_exportaciones_y_acumulados(self):
        conn = fixture()
        base = resumen(conn, 1000, 2200, 2000000000, limitar_energia=False)
        conn.close()
        spec = importlib.util.spec_from_file_location('limit_app', 'api/app.py')
        app = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'util': types.ModuleType('util'), 'dotenv': types.SimpleNamespace(load_dotenv=Mock())}), patch('db.samee100_db.init_db'):
            spec.loader.exec_module(app)
        client = app.app.test_client()
        cases = [('nula', None, 0, '1'), ('cero', 0, 0, '1'), ('medio_centavo', 0.005, 0, '1'), ('inferior', 99999999999.98, 0, '1'), ('limite', 99999999999.99, 0, '1'), ('superior', 100000000000.0, 0, '1'), ('consolidado', 50000000000.0, 50000000000.0, '1'), ('minima', 1, 0, '0.000001'), ('predeterminada', 3.584, 0, '863.61'), ('maxima', 1, 0, '100000')]
        for name, a, b, rate in cases:
            with self.subTest(caso=name):
                data = copy.deepcopy(base)
                for device, value in [('29', a), ('30', b)]:
                    energy = data['dispositivos'][device]['exportacion_periodo']
                    energy['kwh'] = value
                    energy['quality'] = 'insuficiente' if value is None else 'valido'
                total = None if a is None else a + b
                data['exportacion_total_kwh'].update(valor=total, quality='insuficiente' if total is None else 'completo')
                data['exportacion_serie_kwh'] = [{'timestamp_utc': 1600, 'dispositivos_kwh': {'29': a, '30': b}, 'total_kwh': total, 'quality': 'insuficiente' if total is None else 'valido'}]
                for value in (a, b, total):
                    self.assertEqual(importe(value, Decimal(rate)), expected(value, rate))
                direct = valoracion(data, Decimal(rate), 'personalizada')
                self.assertEqual(direct['total']['valor_cop'], expected(total, rate))
                self.assertEqual(direct['serie_cop'][0]['total_cop'], expected(total, rate))
                with patch.object(app, 'get_conn', side_effect=fixture), patch('db.solar_consolidado.resumen', side_effect=lambda *args, **kwargs: copy.deepcopy(data)):
                    query = f'inicio=1000&fin=2200&tarifa_cop_kwh={rate}'
                    response = client.get('/api/solar/consolidado?' + query)
                    self.assertEqual(response.status_code, 200)
                    economic = response.get_json()['economico']
                    self.assertEqual(economic['total']['valor_cop'], expected(total, rate))
                    self.assertEqual(economic['serie_cop'][0]['total_cop'], expected(total, rate))
                    rows = []
                    for fmt in ('csv', 'xlsx'):
                        response = client.get('/api/solar/exportar?' + query + '&economico=1&formato=' + fmt)
                        self.assertEqual(response.status_code, 200)
                        if fmt == 'csv':
                            rows.append(list(csv.reader(io.StringIO(response.data.decode('utf-8-sig')))))
                        else:
                            book = load_workbook(io.BytesIO(response.data), data_only=True)
                            sheet = book.active
                            rows.append(list(sheet.values))
                            for row in sheet.iter_rows(min_row=2):
                                if row[15].value is not None:
                                    self.assertEqual(row[15].data_type, 'n')
                            book.close()
                    self.assertEqual(len(rows[0]), len(rows[1]))
                    for left, right in zip(*rows):
                        self.assertEqual(len(left), 18)
                        for x, y in zip(left, right):
                            if y is None: self.assertEqual(x, '')
                            elif isinstance(y, bool): self.assertEqual(x, str(y))
                            elif isinstance(y, (int, float)): self.assertEqual(float(x), float(y))
                            else: self.assertEqual(x, str(y))
                    for row in rows[1][1:]:
                        if row[5] in ('exportacion_periodo', 'exportacion_acumulada_periodo'):
                            value = {'29': a, '30': b, 'total': total}[row[4]]
                            self.assertEqual(row[6], value)
                            self.assertEqual(row[15], expected(value, rate))
                            if value is not None and expected(value, rate) is None:
                                self.assertEqual(row[16], 'estimacion_exportacion_fuera_de_rango')
                    self.assertEqual(rows[1][1][8], data['dispositivos']['29']['exportacion_periodo']['quality'])

class TransicionYCalidad(unittest.TestCase):
    def test_transicion_y_matriz(self):
        conn = fixture()
        base = resumen(conn, 1000, 2200, 2000000000, limitar_energia=False)
        conn.close()
        spec = importlib.util.spec_from_file_location('quality_app', 'api/app.py')
        app = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'util': types.ModuleType('util'), 'dotenv': types.SimpleNamespace(load_dotenv=Mock())}), patch('db.samee100_db.init_db'):
            spec.loader.exec_module(app)
        client = app.app.test_client()
        scenarios = [
            ('completo', 2, 'valido', 3, 'estimado', 5, 'completo'),
            ('cero', 0, 'valido', 0, 'valido', 0, 'completo'),
            ('insuficiente', None, 'insuficiente', 3, 'valido', 3, 'parcial'),
            ('laguna', 2, 'valido', None, 'laguna', 2, 'parcial'),
        ]
        for name, a, qa, b, qb, total, qt in scenarios:
            with self.subTest(caso=name):
                data = copy.deepcopy(base)
                for device, value, quality in [('29', a, qa), ('30', b, qb)]:
                    data['dispositivos'][device]['exportacion_periodo'].update(kwh=value, quality=quality)
                data['exportacion_total_kwh'].update(valor=total, quality=qt)
                # The accumulated series is monotonic; the second branch is zero.
                samples = [99999999999.98, 99999999999.99, 100000000000.0]
                data['exportacion_serie_kwh'] = [dict(timestamp_utc=1001+i, dispositivos_kwh={'29':v,'30':0}, total_kwh=v, quality='estimado') for i,v in enumerate(samples)]
                with patch.object(app, 'get_conn', side_effect=fixture), patch('db.solar_consolidado.resumen', side_effect=lambda *args, **kwargs: copy.deepcopy(data)):
                    q='inicio=1000&fin=2200&tarifa_cop_kwh=1'
                    result=client.get('/api/solar/consolidado?'+q).get_json()
                    econ=result['economico']
                    for key,value,quality in [('29',a,qa),('30',b,qb)]:
                        self.assertEqual(econ['dispositivos'][key]['quality'],quality)
                        self.assertEqual(econ['dispositivos'][key]['valor_cop'],expected(value,'1'))
                        self.assertEqual(econ['dispositivos'][key]['estado'],'sin_datos' if value is None else 'representable')
                    self.assertEqual(econ['total']['quality'],qt)
                    self.assertEqual(econ['total']['valor_cop'],expected(total,'1'))
                    for i,p in enumerate(econ['serie_cop']):
                        self.assertEqual(p['timestamp_utc'],1001+i)
                        self.assertEqual(p['quality'],'estimado')
                        self.assertEqual(p['dispositivos_cop']['29'],expected(samples[i],'1'))
                        self.assertEqual(p['total_cop'],expected(samples[i],'1'))
                        self.assertEqual(p['estado_total'],'fuera_de_rango' if i==2 else 'representable')
                        self.assertEqual(result['exportacion_serie_kwh'][i]['total_kwh'],samples[i])
                    csv_response=client.get('/api/solar/exportar?'+q+'&economico=1&formato=csv')
                    excel_response=client.get('/api/solar/exportar?'+q+'&economico=1&formato=xlsx')
                    self.assertEqual(csv_response.status_code,200)
                    self.assertEqual(excel_response.status_code,200)
                    csv_rows=list(csv.reader(io.StringIO(csv_response.data.decode('utf-8-sig'))))
                    book=load_workbook(io.BytesIO(excel_response.data),data_only=True)
                    ws=book.active
                    xlsx_rows=list(ws.values)
                    self.assertEqual(len(csv_rows),len(xlsx_rows))
                    for left,right in zip(csv_rows,xlsx_rows):
                        for x,y in zip(left,right):
                            if y is None: self.assertEqual(x,'')
                            elif isinstance(y,bool): self.assertEqual(x,str(y))
                            elif isinstance(y,(int,float)): self.assertEqual(float(x),float(y))
                            else: self.assertEqual(x,str(y))
                    for device,value,quality in [('29',a,qa),('30',b,qb),('total',total,qt)]:
                        row=next(row for row in xlsx_rows[1:] if row[4]==device and row[5]=='exportacion_periodo')
                        self.assertEqual((row[6],row[8],row[15]),(value,quality,expected(value,'1')))
                    for i,value in enumerate(samples):
                        for device in ('29','total'):
                            row=next(row for row in xlsx_rows[1:] if row[3]==1001+i and row[4]==device and row[5]=='exportacion_acumulada_periodo')
                            self.assertEqual((row[6],row[8],row[15]),(value,'estimado',expected(value,'1')))
                            if i==2: self.assertEqual(row[16],'estimacion_exportacion_fuera_de_rango')
                    book.close()

if __name__ == '__main__':
    unittest.main()
