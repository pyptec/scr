import sqlite3
import unittest

from db.solar_consolidado import optimizar_visual, resumen


class PotenciaTotalPuntual(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE dispositivos(device_id INTEGER,gateway_id INTEGER); CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY,timestamp_utc TEXT,valor REAL,device_id TEXT,gateway_id INTEGER,source_type TEXT,unit_id INTEGER); INSERT INTO dispositivos VALUES(60,17),(61,17);')
        self.branches = {d: {'gateway':17,'power':61,'energy':104} for d in (60,61)}

    def add(self, device, timestamp, value):
        self.db.execute('INSERT INTO mediciones_detalle(timestamp_utc,valor,device_id,gateway_id,source_type,unit_id) VALUES(?,?,?,?,?,61)',(str(timestamp),value,str(device),17,'device'))

    def test_ultima_pareja_historica_y_reduccion(self):
        for n in range(30):
            self.add(60,1000+n*600,30.3)
            self.add(61,1002+n*600,38.6)
        data=resumen(self.db,1000,20000,30000,branches=self.branches)
        pair=data['ultima_potencia_comparable']
        self.assertEqual(pair['valor'],68.9)
        self.assertEqual((pair['ramas']['60']['timestamp_utc'],pair['ramas']['61']['timestamp_utc']),(18400,18402))
        self.assertEqual(optimizar_visual(data,20)['ultima_potencia_comparable'],pair)
        self.assertIsNone(data['dispositivos']['60']['potencia_kw'])

    def test_ausente_desalineada_futura_y_retorno(self):
        self.add(60,1000,30)
        self.assertIsNone(resumen(self.db,1000,3000,3000,branches=self.branches)['ultima_potencia_comparable'])
        self.add(61,1300,38)
        self.assertIsNone(resumen(self.db,1000,3000,3000,branches=self.branches)['ultima_potencia_comparable'])
        self.add(60,2950,32); self.add(61,2951,39); self.add(60,3100,999)
        data=resumen(self.db,1000,3200,3000,branches=self.branches)
        self.assertEqual(data['ultima_potencia_comparable']['valor'],71)
        self.assertEqual(data['ultima_potencia_comparable']['timestamp_utc'],2951)
        self.assertEqual(data['potencia_total_kw']['quality'],'completo')


if __name__ == '__main__':
    unittest.main()
