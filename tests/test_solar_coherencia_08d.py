"""Fixture sintético construido a partir de evidencia de campo comunicada."""
import unittest

from db.solar_coherencia import comparar_potencia_contador


class CoherenciaSolar(unittest.TestCase):
    def test_evidencia_campo(self):
        a = comparar_potencia_contador(list(zip([0, 600, 1200, 1800, 2400], [7.2, 7.1, 5.5, 7.4, 8.7])), 5)
        b = comparar_potencia_contador(list(zip([2, 602, 1203, 1803, 2403], [10.4, 10.2, 8.2, 10.8, 12.4])), 7)
        self.assertEqual(a['energia_potencia_kwh'], 4.658)
        self.assertEqual(b['energia_potencia_kwh'], 6.769)
        self.assertEqual(a['quality'], 'diagnostico')
        self.assertEqual(b['duracion_s'], 2401)

    def test_laguna_y_potencia_negativa(self):
        self.assertEqual(comparar_potencia_contador([(0, 1), (1201, 1)], 1)['quality'], 'laguna')
        self.assertEqual(comparar_potencia_contador([(0, -2), (600, -2)], 0)['energia_potencia_kwh'], -0.333)


if __name__ == '__main__':
    unittest.main()
