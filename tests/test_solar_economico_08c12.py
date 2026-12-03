import csv
import importlib.util
import io
import os
import sqlite3
import sys
import types
import unittest
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from unittest.mock import Mock, patch
from openpyxl import load_workbook
from db.solar_economico import tarifa, importe, valoracion

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    db=sqlite3.connect(':memory:')
    db.executescript("CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(29,10),(30,10);")
    db.executemany("INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,source_type,unit_id) VALUES(?,?,?,'device',104)",[(str(t),100+n*v,str(d)) for d,v in ((29,1),(30,2)) for n,t in enumerate((1000,1600,2200))])
    return db


class EconomicTests(unittest.TestCase):
    def test_tariff_validation_and_env(self):
        with patch.dict(os.environ,{},clear=True): self.assertEqual(tarifa(),(Decimal('863.61'),'predeterminada'))
        with patch.dict(os.environ,{'SAMEE_ENERGY_TARIFF_COP_KWH':'0'}): self.assertEqual(tarifa(),(Decimal('0'),'predeterminada'))
        for value in ('','-1','NaN','Infinity','1,25','1e9',' 4','1.1234567'):
            with self.subTest(value=value), self.assertRaises(ValueError): tarifa(value)
        self.assertEqual(tarifa('0'),(Decimal('0'),'personalizada'))
        self.assertEqual(tarifa('1234.125')[0],Decimal('1234.125'))

    def test_limites_tarifa_y_monto(self):
        for text in ('0', '0.000001', '863.123456', '100000', '100000.000000'):
            self.assertEqual(tarifa(text)[0], Decimal(text))
        for text in ('100000.000001', '100001', '1.1234567', '-0.1', '1e3', 'NaN'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                tarifa(text)
        self.assertEqual(importe('0.001', Decimal('5')), 0.01)
        self.assertEqual(importe('99999999999.99', Decimal('1')), 99999999999.99)
        self.assertIsNone(importe('100000000000', Decimal('1')))
        self.assertEqual(importe('1e308', Decimal('0')), 0)
        self.assertIsNone(importe('1e308', Decimal('100000')))

    def test_rounding_and_null(self):
        rate=Decimal('863.61')
        expected=[float((Decimal(e)*rate).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)) for e in ('3.584','2.096','5.680')]
        self.assertEqual([importe(e,rate) for e in (3.584,2.096,5.68)],expected)
        self.assertEqual(expected,[3095.18,1810.13,4905.30])
        self.assertEqual(importe(0,rate),0)
        self.assertIsNone(importe(None,rate))
        self.assertEqual(importe(5.68,Decimal('0')),0)

    def test_partial_and_series_quality(self):
        data={'dispositivos':{'29':{'exportacion_periodo':{'kwh':0,'quality':'valido'}},'30':{'exportacion_periodo':{'kwh':None,'quality':'insuficiente'}}},'exportacion_total_kwh':{'valor':0,'quality':'parcial'},'participacion_porcentaje':{'29':None,'30':None},'participacion_quality':'no_disponible','exportacion_serie_kwh':[{'timestamp_utc':1,'dispositivos_kwh':{'29':0,'30':None},'total_kwh':None,'quality':'insuficiente'}]}
        out=valoracion(data,Decimal('1000'),'personalizada')
        self.assertEqual(out['dispositivos']['29']['valor_cop'],0)
        self.assertIsNone(out['dispositivos']['30']['valor_cop'])
        self.assertEqual(out['total'],{'valor_cop':0,'quality':'parcial','estado':'representable'})
        self.assertIsNone(out['serie_cop'][0]['total_cop'])
        zero=valoracion(data,Decimal('0'),'personalizada')
        self.assertEqual(zero['participacion_porcentaje'],{'29':None,'30':None})
        self.assertEqual(zero['participacion_quality'],'no_disponible')

    def test_api_and_exports(self):
        spec=importlib.util.spec_from_file_location('economic_app_test',ROOT/'api/app.py'); app=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'util':types.ModuleType('util'),'dotenv':types.SimpleNamespace(load_dotenv=Mock())}),patch('db.samee100_db.init_db'):
            spec.loader.exec_module(app)
        client=app.app.test_client()
        with patch.object(app,'get_conn',side_effect=fixture),patch.object(app,'_solar_branches',return_value={29: {'gateway':10,'power':61,'energy':104},30: {'gateway':10,'power':61,'energy':104}}),patch.dict(os.environ,{},clear=True):
            a=client.get('/api/solar/consolidado?inicio=1000&fin=2200').get_json()
            b=client.get('/api/solar/consolidado?inicio=1000&fin=2200&tarifa_cop_kwh=1000').get_json()
            self.assertEqual(a['exportacion_total_kwh'],b['exportacion_total_kwh'])
            self.assertEqual(b['economico']['total']['valor_cop'],6000)
            zero=client.get('/api/solar/consolidado?inicio=1000&fin=2200&tarifa_cop_kwh=0').get_json()
            self.assertEqual(zero['economico']['total']['valor_cop'],0)
            self.assertEqual(zero['economico']['participacion_quality'],'no_disponible')
            self.assertEqual(client.get('/api/solar/consolidado?inicio=1000&fin=2200&tarifa_cop_kwh=-1').status_code,400)
            for tariff in ('0.000001', '100000', '100000.000000'):
                for endpoint in ('consolidado', 'exportar'):
                    self.assertEqual(client.get('/api/solar/'+endpoint+'?inicio=1000&fin=2200&formato=csv&economico=1&tarifa_cop_kwh='+tariff).status_code, 200)
            for tariff in ('100000.000001', '100001', '1.1234567'):
                for endpoint in ('consolidado', 'exportar'):
                    self.assertEqual(client.get('/api/solar/'+endpoint+'?inicio=1000&fin=2200&formato=csv&economico=1&tarifa_cop_kwh='+tariff).status_code, 400)
            old=client.get('/api/solar/exportar?inicio=1000&fin=2200&formato=csv')
            self.assertEqual(len(next(csv.reader(io.StringIO(old.data.decode('utf-8-sig'))))),13)
            results=[]
            for fmt in ('csv','xlsx'):
                response=client.get('/api/solar/exportar?inicio=1000&fin=2200&economico=1&tarifa_cop_kwh=1000&formato='+fmt)
                self.assertEqual(response.status_code,200)
                if fmt=='csv': rows=list(csv.reader(io.StringIO(response.data.decode('utf-8-sig'))))
                else:
                    wb=load_workbook(io.BytesIO(response.data),read_only=False,data_only=True)
                    ws=wb.active; rows=[list(row) for row in ws.values]
                    self.assertEqual(ws['P2'].number_format,'"COP" #,##0.00')
                    self.assertEqual(ws['P2'].data_type,'n'); wb.close()
                results.append(rows)
            self.assertEqual(len(results[0]),len(results[1])); self.assertEqual(len(results[0][0]),18)
            for left,right in zip(*results):
                for x,y in zip(left,right):
                    if y is None: self.assertEqual(x,'')
                    elif isinstance(y,bool): self.assertEqual(x,str(y))
                    elif isinstance(y,(int,float)): self.assertEqual(float(x),float(y))
                    else: self.assertEqual(x,str(y))

if __name__=='__main__': unittest.main()
