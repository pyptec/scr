import sqlite3
import unittest
from datetime import datetime, timezone
from decimal import Decimal

from db.solar_consolidado import resumen, _energy, _generation_energy
from db.solar_economico import tarifa, valoracion_generacion


BRANCHES = {d: {'gateway': 17, 'power': 61, 'energy': 104, 'positive_energy': 100} for d in (60, 61)}


class Solar08F2I(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')

    def add(self, device, points, unit=100):
        self.db.executemany('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)', [(str(t), v, str(device), 17, 'device', unit) for t, v in points])

    def test_case_a_partial_reference(self):
        start = int(datetime(2026, 12, 10, 12, 9, tzinfo=timezone.utc).timestamp())
        for d, delta in ((60, 8.0), (61, 8.292)):
            self.add(d, [(start + n * 600, 100 + delta * n / 5) for n in range(6)])
        data = resumen(self.db, start, start + 3600, start + 3600, branches=BRANCHES)
        self.assertEqual(data['generacion_total_kwh']['valor'], 16.292)
        self.assertEqual(data['generacion_total_kwh']['quality'], 'parcial')
        result = valoracion_generacion(data, Decimal('863.61'), 'test')
        self.assertEqual(result['total']['valor_cop'], 14069.93)
        self.assertTrue(result['total']['provisional'])
        self.assertEqual(data['generacion_total_kwh']['cobertura']['fin_utc'], start + 3000)

    def test_gap_and_individual_branch(self):
        start = int(datetime(2026, 12, 7, 5, tzinfo=timezone.utc).timestamp())
        self.add(60, [(start, 10), (start + 600, 11), (start + 3000, 12)])
        self.add(61, [(start + n * 600, 20 + n) for n in range(6)])
        for d in (60, 61):
            self.add(d, [(start, 10), (start + 3000, 10)], unit=61)
        data = resumen(self.db, start, start + 3 * 86400, start + 3 * 86400, branches=BRANCHES)
        self.assertEqual(data['dispositivos']['60']['generacion_periodo']['kwh'], 1)
        self.assertEqual(data['dispositivos']['60']['generacion_periodo']['motivo_parcial'], 'laguna_interna_tramo_continuo_seleccionado')
        self.assertEqual(data['generacion_total_kwh']['valor'], 2)
        self.assertEqual(data['generacion_total_kwh']['cobertura']['fin_utc'], start + 600)
        self.assertTrue(data['potencia_total_serie_kw'])
        self.assertTrue(any(p['dispositivos_kwh']['61'] is not None for p in data['generacion_serie_kwh']))
        self.assertEqual(data['generacion_serie_kwh'][-1]['total_kwh'], 2)

    def test_boundaries_and_invalid_counters(self):
        cases = [([], 50, 300, None, 'insuficiente'), ([(100, 10)], 50, 300, None, 'insuficiente'),
                 ([(100, 10), (200, 12)], 50, 300, 2, 'parcial'),
                 ([(100, 10), (200, 12)], 100, 200, 2, 'valido'),
                 ([(100, 10), (200, 9)], 100, 200, None, 'contador_decreciente'),
                 ([(100, 10), (1400, 12)], 100, 1400, None, 'laguna')]
        for rows, start, end, value, quality in cases:
            with self.subTest(rows=rows, start=start, end=end):
                result = _generation_energy(rows, False, start, end)
                self.assertEqual((result['kwh'], result['quality']), (value, quality))
        self.assertIsNone(_energy([(100, 1), (200, 2)], False, 90, 200)['kwh'])

    def test_tariff_and_invalid_energy(self):
        with self.assertRaises(ValueError): tarifa('')
        with self.assertRaises(ValueError): tarifa('-1')
        self.assertEqual(tarifa('863.61')[0], Decimal('863.61'))
        data = {'dispositivos': {'60': {'generacion_periodo': {'kwh': None, 'quality': 'laguna'}}, '61': {'generacion_periodo': {'kwh': 2, 'quality': 'valido'}}}, 'generacion_total_kwh': {'valor': None, 'quality': 'insuficiente', 'motivo': '60:laguna'}}
        value = valoracion_generacion(data, Decimal('863.61'), 'test')
        self.assertIsNone(value['total']['valor_cop'])
        self.assertEqual(value['total']['motivo'], '60:laguna')
        self.assertEqual(value['dispositivos']['61']['valor_cop'], 1727.22)

    def test_multiday_and_exclusive_end(self):
        start = 1800000000
        end = start + 3 * 86400
        for device in (60, 61):
            self.add(device, [(t, float(n)) for n, t in enumerate(range(start, end + 1, 600))])
        data = resumen(self.db, start, end, end, branches=BRANCHES)
        self.assertEqual(data['generacion_total_kwh']['valor'], 864)
        self.assertEqual(data['generacion_total_kwh']['quality'], 'completo')
        self.assertEqual(data['generacion_serie_kwh'][-1]['timestamp_utc'], end)
        self.assertEqual(data['generacion_serie_kwh'][-1]['total_kwh'], 864)

    def test_api_case_a_and_future_end(self):
        import importlib.util
        import sys
        import types
        from pathlib import Path
        from unittest.mock import Mock, patch

        start = int(datetime(2026, 12, 10, 12, 9, tzinfo=timezone.utc).timestamp())
        spec = importlib.util.spec_from_file_location('solar_api_08f2i', Path(__file__).resolve().parents[1] / 'api/app.py')
        app = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'util': types.ModuleType('util'), 'dotenv': types.SimpleNamespace(load_dotenv=Mock())}), patch('db.samee100_db.init_db'):
            spec.loader.exec_module(app)
        def fixture():
            db = sqlite3.connect(':memory:')
            db.executescript('CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')
            for d, delta in ((60, 8.0), (61, 8.292)):
                db.executemany('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)', [(str(start+n*600), 100+delta*n/5, str(d), 17, 'device', 100) for n in range(6)])
            return db
        with patch.object(app, 'get_conn', side_effect=fixture), patch.object(app, '_solar_branches', return_value=BRANCHES), patch.object(app.time, 'time', return_value=start+3000):
            response = app.app.test_client().get(f'/api/solar/consolidado?inicio={start}&fin={start+3600}&tarifa_cop_kwh=863.61')
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data['generacion_total_kwh']['valor'], 16.292)
        self.assertEqual(data['generacion_total_kwh']['cobertura']['fin_utc'], start+3000)
        self.assertEqual(data['economico_generacion']['total']['valor_cop'], 14069.93)


if __name__ == '__main__':
    unittest.main()
