"""Diagnóstico de coherencia; no sustituye ni corrige los contadores."""
import math


def comparar_potencia_contador(muestras, energia_kwh, max_gap_s=1200):
    """Integra potencia trapezoidal entre muestras observadas, sin extrapolar.

    Las muestras son pares (epoch UTC, kW), ordenados y únicos. La energía
    del contador debe corresponder exactamente al intervalo indicado por ellas.
    """
    result = {'energia_contador_kwh': energia_kwh, 'energia_potencia_kwh': None,
              'inicio_utc': None, 'fin_utc': None, 'duracion_s': 0,
              'diferencia_kwh': None, 'diferencia_porcentaje': None,
              'quality': 'insuficiente'}
    if len(muestras) < 2 or not math.isfinite(max_gap_s) or max_gap_s <= 0:
        return result
    try:
        rows = [(int(t), float(p)) for t, p in muestras]
        if any(not math.isfinite(p) for _, p in rows):
            return result
        gaps = [b[0] - a[0] for a, b in zip(rows, rows[1:])]
        if any(g <= 0 for g in gaps):
            return result
        result.update(inicio_utc=rows[0][0], fin_utc=rows[-1][0],
                      duracion_s=rows[-1][0] - rows[0][0])
        if any(g > max_gap_s for g in gaps):
            result['quality'] = 'laguna'
            return result
        integral = sum((a[1] + b[1]) * gap / 7200
                       for a, b, gap in zip(rows, rows[1:], gaps))
        result.update(energia_potencia_kwh=round(integral, 3), quality='diagnostico')
        if energia_kwh is not None and math.isfinite(float(energia_kwh)) and float(energia_kwh) >= 0:
            difference = abs(float(energia_kwh) - integral)
            result['diferencia_kwh'] = round(difference, 3)
            if float(energia_kwh) > 0:
                result['diferencia_porcentaje'] = round(100 * difference / float(energia_kwh), 2)
    except (TypeError, ValueError, OverflowError):
        return result
    return result
