import sqlite3
import unittest

from db.solar_consolidado import resumen, optimizar_visual


class PotenciaDetalle(unittest.TestCase):
    def test_muestras_comparables_sin_reduccion_y_negativos(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript('CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')
        for device, points in ((60, [(1000, 1), (1600, -2), (2200, 4)]), (61, [(1003, 2), (1603, 3), (2203, 2)])):
            for t, value in points:
                db.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,?)', (str(t),value,str(device),17,'device',61))
        branches={d:{'gateway':17,'power':61,'energy':104,'positive_energy':100} for d in (60,61)}
        data=resumen(db,1000,2204,2204,branches=branches)
        stats=data['potencia_periodo']
        self.assertEqual(stats['maximo_kw'],6)
        self.assertEqual(stats['media_muestras_kw'],3.333)
        self.assertEqual(stats['muestras_comparables'],3)
        self.assertEqual(data['dispositivos']['60']['potencia_serie_kw'][1]['valor'],-2)
        self.assertEqual(optimizar_visual(data,20)['potencia_periodo'],stats)
        db.execute('DELETE FROM mediciones_detalle WHERE device_id=?', ('61',))
        self.assertIsNone(resumen(db,1000,2204,2204,branches=branches)['potencia_periodo']['maximo_kw'])
