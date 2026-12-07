import sqlite3
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from db.solar_consolidado import resumen


class CoherenciaProvisional(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE dispositivos(device_id INTEGER, gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')
        self.start = int(datetime(2026, 12, 7, 20, 35, tzinfo=timezone.utc).timestamp())
        self.branches = {d: {'gateway': 17, 'power': 61, 'energy': 104, 'positive_energy': 100} for d in (60, 61)}
        for device, offset, delta, power in ((60, 0, 3, 2.85), (61, 3, 5, 4.69)):
            self.insert(device, self.start - 600, 104, 4)
            self.insert(device, self.start + 4200, 104, 4)
            for n in range(7):
                for unit, value in ((61, power), (100, 20 + delta*n/6), (104, 4)):
                    self.insert(device, self.start + offset + n*600, unit, value)

    def insert(self, device, timestamp, unit, value):
        self.db.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)', (str(timestamp), value, str(device), 17, 'device', unit))

    def data(self):
        return resumen(self.db, self.start, self.start+3603, self.start+4200, branches=self.branches)

    def test_uncertain_shared_interval_and_independent_reverse(self):
        data = self.data()
        self.assertEqual(data['participacion_generacion_quality'], 'provisional_discontinuidad_metrologica')
        self.assertAlmostEqual(sum(data['participacion_generacion_porcentaje'].values()), 100, places=1)
        self.assertEqual(data['dispositivos']['61']['energia_inversa_periodo']['kwh'], 0)
        for device, expected in (('60', 2.85), ('61', 4.69)):
            diagnostic = data['dispositivos'][device]['coherencia_diagnostica']
            self.assertEqual(diagnostic['quality'], 'diagnostico')
            self.assertTrue(diagnostic['provisional'])
            self.assertEqual(diagnostic['energia_potencia_kwh'], expected)
            self.assertEqual(diagnostic['duracion_s'], 3600)

    def test_power_interval_is_not_counter_period(self):
        self.db.execute('DELETE FROM mediciones_detalle WHERE device_id=? AND unit_id=61 AND timestamp_utc IN (?,?)', ('60', str(self.start), str(self.start+3600)))
        d = self.data()['dispositivos']['60']['coherencia_diagnostica']
        self.assertEqual((d['inicio_utc'], d['fin_utc']), (self.start+600, self.start+3000))
        self.assertEqual(d['energia_contador_kwh'], 2)
        self.assertEqual(d['energia_potencia_kwh'], 1.9)

    def test_missing_and_duplicate_power(self):
        self.db.execute('DELETE FROM mediciones_detalle WHERE device_id=? AND unit_id=61', ('60',))
        self.assertEqual(self.data()['dispositivos']['60']['coherencia_diagnostica']['motivo'], 'muestras_potencia_insuficientes')
        self.insert(61, self.start+3, 61, 99)
        self.assertEqual(self.data()['dispositivos']['61']['coherencia_diagnostica']['motivo'], 'potencia_duplicada_o_invalida')

    def test_gap_reset_jump_and_zero(self):
        self.db.execute('DELETE FROM mediciones_detalle WHERE device_id=? AND unit_id=61 AND timestamp_utc IN (?,?)', ('60', str(self.start+600), str(self.start+1200)))
        self.assertEqual(self.data()['dispositivos']['60']['coherencia_diagnostica']['quality'], 'laguna')
        self.db.execute('UPDATE mediciones_detalle SET valor=1 WHERE device_id=? AND unit_id=100 AND timestamp_utc=?', ('61', str(self.start+603)))
        self.assertIsNone(self.data()['participacion_generacion_porcentaje']['61'])
        self.db.execute('UPDATE mediciones_detalle SET valor=20 WHERE unit_id=100')
        self.assertEqual(self.data()['participacion_generacion_quality'], 'no_disponible')
        self.db.execute('UPDATE mediciones_detalle SET valor=25 WHERE device_id=? AND unit_id=100 AND timestamp_utc=?', ('61', str(self.start+603)))
        with patch.dict('os.environ', {'SAMEE_SOLAR_MAX_DELTA_KWH': '0.5'}):
            self.assertIsNone(self.data()['participacion_generacion_porcentaje']['61'])
