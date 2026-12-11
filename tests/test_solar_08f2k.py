import sqlite3
import unittest
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from unittest.mock import patch

from db.solar_consolidado import resumen, _generation_energy
from db.solar_economico import valoracion_generacion

BRANCHES = {d: {'gateway': 17, 'power': 61, 'energy': 104, 'positive_energy': 100} for d in (60, 61)}
COLOMBIA = timezone(timedelta(hours=-5))


class Solar08F2K(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')

    def add(self, device, points):
        self.db.executemany('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)', [(str(t), v, str(device), 17, 'device', 100) for t, v in points])

    def test_inicio_anterior_con_laguna_y_ventana_comun(self):
        midnight = int(datetime(2026, 12, 7, 0, 10, tzinfo=COLOMBIA).timestamp())
        first = int(datetime(2026, 12, 7, 9, 0, tzinfo=COLOMBIA).timestamp())
        end = first + 3600
        for device, offset in ((60, 0), (61, 60)):
            self.add(device, [(midnight, 1)] + [(first + offset + 600*n, 100 + n) for n in range(7)])
        a = resumen(self.db, midnight, end, end + 60, branches=BRANCHES)
        b = resumen(self.db, first, end, end + 60, branches=BRANCHES)
        total = a['generacion_total_kwh']
        self.assertEqual(total['cobertura']['inicio_utc'], first + 60)
        self.assertEqual(total['cobertura']['fin_utc'], end)
        self.assertFalse(total['cobertura']['completa'])
        self.assertEqual(total['valor'], b['generacion_total_kwh']['valor'])
        self.assertEqual(a['generacion_serie_kwh'][0]['timestamp_utc'], first + 60)
        self.assertEqual(a['generacion_serie_kwh'][0]['total_kwh'], 0)
        self.assertEqual(a['generacion_serie_kwh'][-1]['total_kwh'], total['valor'])
        self.assertEqual(a['dispositivos']['60']['generacion_periodo']['lagunas_internas'][0]['fin_utc'], first)
        self.assertIsNotNone(valoracion_generacion(a, Decimal('863.61'), 'test')['total']['valor_cop'])

    def test_segmentos_separados_no_se_suman(self):
        base = 1800000000
        for device in (60, 61):
            self.add(device, [(base, 10), (base+600, 12), (base+3600, 100), (base+4200, 103), (base+4800, 106)])
        data = resumen(self.db, base, base+4800, base+4800, branches=BRANCHES)
        total = data['generacion_total_kwh']
        self.assertEqual(total['valor'], 12)
        self.assertEqual(total['cobertura']['inicio_utc'], base+3600)
        self.assertEqual(len(total['segmentos_comunes_disponibles']), 2)
        self.assertEqual(data['generacion_serie_kwh'][0]['timestamp_utc'], base+3600)
        self.assertEqual(data['generacion_serie_kwh'][-1]['total_kwh'], 12)

    def test_extremos_y_calidad(self):
        points = [(100, 10), (200, 12), (300, 14)]
        for start, end, value, first, last in [(0,400,4,100,300),(100,300,4,100,300),(150,300,3,150,300),(100,400,4,100,300)]:
            with self.subTest(start=start,end=end):
                result = _generation_energy(points,False,start,end)
                self.assertEqual((result['kwh'], result['cobertura']['inicio_utc'], result['cobertura']['fin_utc']), (value,first,last))
        self.assertIsNone(_generation_energy([],False,0,400)['kwh'])
        self.assertEqual(_generation_energy([(100,10),(200,1)],False,100,200)['quality'],'contador_decreciente')
        with patch.dict('os.environ', {'SAMEE_SOLAR_MAX_DELTA_KWH':'1'}):
            self.assertEqual(_generation_energy([(100,10),(200,12)],False,100,200)['quality'],'salto_anomalo')

    def test_una_rama_sin_datos_no_inventa_total(self):
        self.add(60, [(1000,10),(1600,12)])
        result = resumen(self.db,1000,1600,1600,branches=BRANCHES)
        self.assertEqual(result['dispositivos']['60']['generacion_periodo']['kwh'],2)
        self.assertIsNone(result['generacion_total_kwh']['valor'])
        self.assertIsNone(valoracion_generacion(result,Decimal('863.61'),'test')['total']['valor_cop'])

    def test_ramas_con_tramos_mas_largos_diferentes(self):
        t = 1800000000
        self.add(60, [(t,0),(t+600,1),(t+1200,2),(t+1800,3),(t+6000,10),(t+6600,11),(t+7200,12)])
        self.add(61, [(t,0),(t+600,1),(t+6000,10),(t+6600,11),(t+7200,12),(t+7800,13)])
        result = resumen(self.db,t,t+7800,t+7800,branches=BRANCHES)
        coverage = result['generacion_total_kwh']['cobertura']
        self.assertEqual((coverage['inicio_utc'],coverage['fin_utc']), (t+6000,t+7200))
        self.assertEqual(result['generacion_total_kwh']['valor'],4)
        self.assertEqual(len(result['generacion_total_kwh']['segmentos_comunes_disponibles']),2)

    def test_tramo_decreciente_rechazado_ante_laguna(self):
        points = [(100,10),(200,9),(3000,20),(3100,22)]
        result = _generation_energy(points,False,100,3100)
        self.assertEqual(result['kwh'], 2)
        self.assertEqual(result['cobertura']['inicio_utc'], 3000)
        self.assertEqual(result['segmentos_rechazados'][0]['motivo'], 'contador_decreciente')


if __name__ == '__main__':
    unittest.main()
