import unittest
from decimal import Decimal

from db.solar_economico import tarifa, valoracion_generacion


class EconomiaProvisional(unittest.TestCase):
    def fixture(self, quality='discontinuidad_metrologica_incierta'):
        parts = {'60': {'kwh': 62, 'quality': quality}, '61': {'kwh': 115, 'quality': quality}}
        return {'dispositivos': {key: {'generacion_periodo': value, 'exportacion_periodo': {'kwh': 0, 'quality': 'valido'}} for key, value in parts.items()},
                'generacion_comun_por_rama': parts, 'generacion_total_kwh': {'valor': 177, 'quality': 'completo' if quality == 'valido' else quality},
                'participacion_generacion_porcentaje': {'60': 35.03, '61': 64.97}, 'participacion_generacion_quality': 'observada' if quality == 'valido' else 'provisional_discontinuidad_metrologica'}

    def test_valido_y_provisional_referencia(self):
        for quality in ('valido', 'discontinuidad_metrologica_incierta'):
            data = self.fixture(quality)
            result = valoracion_generacion(data, Decimal('863.61'), 'test')
            self.assertEqual(result['total']['valor_cop'], 152858.97)
            self.assertEqual(result['dispositivos']['60']['valor_cop'], 53543.82)
            self.assertEqual(result['participacion_porcentaje'], {'60': 35.03, '61': 64.97})
            self.assertEqual(result['provisional'], quality != 'valido')
            self.assertEqual(data['dispositivos']['60']['exportacion_periodo']['kwh'], 0)

    def test_zero_invalid_unusable_and_no_common(self):
        data = self.fixture()
        result = valoracion_generacion(data, Decimal('0'), 'test')
        self.assertIsNone(result['total']['valor_cop'])
        self.assertEqual(result['participacion_quality'], 'no_disponible')
        with self.assertRaises(ValueError): tarifa('-1')
        for quality in ('contador_decreciente', 'salto_anomalo', 'duplicado_conflictivo_o_invalido', 'laguna'):
            data = self.fixture()
            data['generacion_comun_por_rama']['60']['quality'] = quality
            result = valoracion_generacion(data, Decimal('863.61'), 'test')
            self.assertIsNone(result['total']['valor_cop'], quality)
            self.assertEqual(result['participacion_quality'], 'no_disponible')
        data = self.fixture()
        data['generacion_comun_por_rama'] = {}
        self.assertIsNone(valoracion_generacion(data, Decimal('863.61'), 'test')['total']['valor_cop'])
        data = self.fixture()
        data['generacion_total_kwh']['valor'] = 0
        result = valoracion_generacion(data, Decimal('863.61'), 'test')
        self.assertEqual(result['participacion_quality'], 'no_disponible')
