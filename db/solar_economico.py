"""Valoración estimada de exportación; no representa facturación ni generación."""
import os
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

DEFAULT_TARIFF = '863.61'
MAX_TARIFF = Decimal('100000')
MAX_CENTS = 9999999999999
MAX_COP = Decimal(MAX_CENTS) / 100
_TARIFF_PATTERN = re.compile(r'^\d{1,10}(?:\.\d{1,6})?$')


def tarifa(raw=None):
    source = 'personalizada' if raw is not None else 'predeterminada'
    text = raw if raw is not None else os.getenv('SAMEE_ENERGY_TARIFF_COP_KWH', DEFAULT_TARIFF)
    if not isinstance(text, str) or not _TARIFF_PATTERN.fullmatch(text):
        raise ValueError('Tarifa inválida: use número no negativo con hasta 6 decimales')
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError('Tarifa inválida') from exc
    if not value.is_finite() or value > MAX_TARIFF:
        raise ValueError('Tarifa inválida')
    return value, source


def importe(energy, rate):
    if energy is None:
        return None
    try:
        with localcontext() as context:
            context.prec = 400
            value = Decimal(str(energy)) * rate
            if not value.is_finite() or abs(value) > MAX_COP + Decimal('0.005'):
                return None
            value = value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            return float(value) if abs(value) <= MAX_COP else None
    except (InvalidOperation, ValueError, OverflowError):
        return None


def estado_importe(energy, rate):
    if energy is None:
        return 'sin_datos'
    return 'representable' if importe(energy, rate) is not None else 'fuera_de_rango'


def valoracion(data, rate, source, include_series=True):
    devices = {key: {'valor_cop': importe(data['dispositivos'][key]['exportacion_periodo']['kwh'], rate),
                     'quality': data['dispositivos'][key]['exportacion_periodo']['quality'],
                     'estado': estado_importe(data['dispositivos'][key]['exportacion_periodo']['kwh'], rate)}
               for key in data['dispositivos']}
    total = data['exportacion_total_kwh']
    result = {'moneda': 'COP', 'tarifa_cop_kwh': str(rate), 'fuente_tarifa': source,
              'naturaleza': 'estimacion_exportacion', 'redondeo': 'centavos_half_up', 'limite_cop': str(MAX_COP),
              'dispositivos': devices,
              'total': {'valor_cop': importe(total['valor'], rate), 'quality': total['quality'], 'estado': estado_importe(total['valor'], rate)},
              'participacion_porcentaje': data['participacion_porcentaje'] if rate > 0 else {key: None for key in devices},
              'participacion_quality': data['participacion_quality'] if rate > 0 else 'no_disponible'}
    if include_series:
        result['serie_cop'] = [
            {'timestamp_utc': p['timestamp_utc'],
             'dispositivos_cop': {d: importe(p['dispositivos_kwh'][d], rate) for d in devices},
             'total_cop': importe(p['total_kwh'], rate), 'quality': p['quality'],
             'estado_dispositivos': {d: estado_importe(p['dispositivos_kwh'][d], rate) for d in devices},
             'estado_total': estado_importe(p['total_kwh'], rate)}
            for p in data['exportacion_serie_kwh']]
    return result


def valoracion_generacion(data, rate, source, include_series=True):
    """Contrato separado: referencia de generación, sin alterar exportación."""
    total = data.get('generacion_total_kwh', {})
    common = data.get('generacion_comun_por_rama', {})
    safe = {'valido', 'estimado', 'discontinuidad_metrologica_incierta'}
    provisional = (total.get('quality') == 'discontinuidad_metrologica_incierta'
                   and set(common) == set(data['dispositivos']) and len(common) > 0
                   and all(p.get('quality') in safe and p.get('kwh') is not None for p in common.values())
                   and any(p.get('quality') == 'discontinuidad_metrologica_incierta' for p in common.values())
                   and total.get('valor') is not None and rate > 0)
    allowed = total.get('quality') == 'completo' or provisional
    devices = {}
    for key, meter in data['dispositivos'].items():
        energy = common.get(key, meter.get('generacion_periodo', {}))
        value = energy.get('kwh') if energy.get('quality') in safe and allowed else None
        devices[key] = {'valor_cop': importe(value, rate), 'quality': energy.get('quality', 'sin_datos'),
                        'estado': estado_importe(value, rate), 'provisional': provisional}
    value = total.get('valor') if allowed else None
    shares_allowed = rate > 0 and allowed and value is not None and value > 0 and all(v['valor_cop'] is not None for v in devices.values()) and importe(value, rate) is not None
    return {'moneda': 'COP', 'tarifa_cop_kwh': str(rate), 'fuente_tarifa': source,
            'naturaleza': 'referencia_generacion', 'dispositivos': devices, 'provisional': provisional,
            'total': {'valor_cop': importe(value, rate), 'quality': total.get('quality', 'sin_datos'), 'estado': estado_importe(value, rate), 'provisional': provisional},
            'participacion_porcentaje': data.get('participacion_generacion_porcentaje', {}) if shares_allowed else {key: None for key in devices},
            'participacion_quality': data.get('participacion_generacion_quality', 'no_disponible') if shares_allowed else 'no_disponible'}
