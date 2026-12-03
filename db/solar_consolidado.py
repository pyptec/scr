"""Consolidación ME337: valores de contador separados y calidad conservadora.

Los límites temporales son política provisional, no calibración metrológica.
"""
import math
import os
from bisect import bisect_right
from datetime import datetime, timedelta, timezone

def _max_gap():
    raw = os.getenv('SAMEE_SOLAR_MAX_GAP_S', '1200').strip()
    value = int(raw)
    if value <= 0 or value > 86400:
        raise ValueError('SAMEE_SOLAR_MAX_GAP_S debe estar entre 1 y 86400')
    return value
MAX_AGE = 1200
MAX_SKEW = 120


def _power_skew():
    value = int(os.getenv('SAMEE_SOLAR_POWER_SKEW_S', str(MAX_SKEW)))
    if not 0 <= value <= 86400:
        raise ValueError('SAMEE_SOLAR_POWER_SKEW_S debe estar entre 0 y 86400')
    return value
# Sin capacidad física confirmada no se impone un límite de energía arbitrario.
# SAMEE_SOLAR_MAX_DELTA_KWH opcional; umbral por incremento entre muestras.
def _max_delta():
    raw = os.getenv('SAMEE_SOLAR_MAX_DELTA_KWH', '').strip()
    if not raw:
        return None
    value = float(raw)
    if not math.isfinite(value) or value <= 0:
        raise ValueError('SAMEE_SOLAR_MAX_DELTA_KWH debe ser positivo y finito')
    return value


def _samples(conn, device, unit, start, end, gateway=None):
    if gateway is None:
        from db.solar_config import solar_branches
        gateway = solar_branches()[device]["gateway"]
    rows = conn.execute("""
        SELECT md.timestamp_utc, md.valor FROM mediciones_detalle md
        JOIN dispositivos d ON d.device_id = CAST(md.device_id AS INTEGER)
        WHERE TRIM(md.device_id) = ? AND d.gateway_id = ?
          AND (md.gateway_id IS NULL OR md.gateway_id = ?)
          AND (md.source_type = 'device' OR md.source_type IS NULL)
          AND md.unit_id = ? AND md.timestamp_utc NOT GLOB '*[^0-9]*'
          AND md.timestamp_utc <> ''
          AND CAST(md.timestamp_utc AS INTEGER) BETWEEN ? AND ?
        ORDER BY CAST(md.timestamp_utc AS INTEGER), md.id
    """, (str(device), gateway, gateway, unit, start, end))
    samples = []
    conflict = False
    for timestamp, value in rows:
        try:
            value = float(value)
            if not math.isfinite(value):
                raise ValueError()
            timestamp = int(timestamp)
        except (TypeError, ValueError, OverflowError):
            conflict = True
            continue
        if samples and samples[-1][0] == timestamp:
            if samples[-1][1] != value:
                conflict = True
            samples[-1] = (timestamp, value)
        else:
            samples.append((timestamp, value))
    return samples, conflict


def _energy(samples, conflict, start, end):
    """Interpolación lineal entre muestras cercanas; nunca extrapola.

    La distribución dentro de cada intervalo es una estimación, no una medida.
    """
    result = {'kwh': None, 'quality': 'insuficiente', 'muestras': len(samples),
              'cobertura': {'inicio_utc': start, 'fin_utc': end, 'completa': False},
              'metodo': None, 'control_salto': 'configurado' if _max_delta() is not None else 'no_configurado'}
    if conflict:
        result['quality'] = 'duplicado_conflictivo_o_invalido'
        return result
    gap_limit = _max_gap()
    before = [i for i, item in enumerate(samples) if item[0] <= start]
    after = [i for i, item in enumerate(samples) if item[0] >= end]
    if not before or not after:
        return result
    left, right = before[-1], after[0]
    used = samples[left:right + 1]
    if len(used) < 2 or start - used[0][0] > gap_limit or used[-1][0] - end > gap_limit:
        return result
    if any(b[0] - a[0] > gap_limit for a, b in zip(used, used[1:])):
        result['quality'] = 'laguna'
        return result
    if any(value < 0 for _, value in used):
        result['quality'] = 'contador_invalido'
        return result
    if any(b[1] < a[1] for a, b in zip(used, used[1:])):
        result['quality'] = 'contador_decreciente'
        return result
    limit = _max_delta()
    if limit is not None and any(b[1] - a[1] > limit for a, b in zip(used, used[1:])):
        result['quality'] = 'salto_anomalo'
        return result
    def at(t):
        for ts, value in used:
            if ts == t:
                return value, False
        for (ta, va), (tb, vb) in zip(used, used[1:]):
            if ta < t < tb:
                return va + (vb - va) * (t - ta) / (tb - ta), True
        raise ValueError('límite sin intervalo')
    first, estimated_first = at(start)
    last, estimated_last = at(end)
    estimated = estimated_first or estimated_last
    result.update(kwh=round(last-first, 3), quality='estimado' if estimated else 'valido',
                  metodo='interpolacion_lineal' if estimated else 'observado',
                  cobertura={'inicio_utc': start, 'fin_utc': end, 'completa': True,
                             'primera_muestra_utc': used[0][0], 'ultima_muestra_utc': used[-1][0]})
    return result


def _total(values):
    valid = [v for v in values if v is not None]
    return {'valor': round(sum(valid), 3) if valid else None,
            'quality': 'completo' if len(valid) == 2 else ('parcial' if valid else 'sin_datos')}


def resumen(conn, start, end, now, limitar_energia=True, branches=None):
    """Intervalo UTC [inicio, fin); el contador en fin define la frontera."""
    if branches is None:
        from db.solar_config import solar_branches
        branches = solar_branches()
    DEVICES = tuple(branches)
    devices = {}
    skew_limit = _power_skew()
    energy_samples = {}
    for device in DEVICES:
        power, power_bad = _samples(conn, device, branches[device]["power"], start, end - 1, branches[device]["gateway"])
        energy, energy_bad = _samples(conn, device, branches[device]["energy"], max(0, start - _max_gap()), min(now, end + _max_gap()), branches[device]["gateway"])
        energy_samples[str(device)] = energy
        observed = [sample for sample in energy if sample[0] < end]
        latest = power[-1] if power else None
        recent = latest and 0 <= now - latest[0] <= MAX_AGE and not power_bad
        devices[str(device)] = {
            'potencia_kw': latest[1] if recent else None,
            'potencia_timestamp_utc': latest[0] if latest else None,
            'potencia_quality': 'valido_provisional' if recent else ('duplicado_conflictivo_o_invalido' if power_bad else 'ausente_o_desactualizada'),
            'potencia_serie_kw': [{'timestamp_utc': ts, 'valor': value} for ts, value in power] if not power_bad else [],
            'exportacion_periodo': _energy(energy, energy_bad, start, end),
            'contador_exportacion_kwh': observed[-1][1] if observed and not energy_bad and observed[-1][1] >= 0 else None,
            'contador_timestamp_utc': observed[-1][0] if observed else None,
        }
    powers = [devices[str(i)]['potencia_kw'] for i in DEVICES]
    power_total = _total(powers)
    if all(v is not None for v in powers):
        times = [devices[str(i)]['potencia_timestamp_utc'] for i in DEVICES]
        if abs(times[0] - times[1]) > skew_limit:
            power_total = {'valor': None, 'quality': 'desalineado'}
    # Unión de tiempos, retención causal; no usa muestras futuras.
    series = {str(i): devices[str(i)]['potencia_serie_kw'] for i in DEVICES}
    timeline = sorted({p['timestamp_utc'] for rows in series.values() for p in rows})
    indices = {str(i): 0 for i in DEVICES}
    previous = {str(i): None for i in DEVICES}
    power_series = []
    for ts in timeline:
        for i in DEVICES:
            key = str(i)
            rows = series[key]
            while indices[key] < len(rows) and rows[indices[key]]['timestamp_utc'] <= ts:
                previous[key] = rows[indices[key]]
                indices[key] += 1
        valid = all(previous[str(i)] is not None and ts - previous[str(i)]['timestamp_utc'] <= skew_limit for i in DEVICES)
        point = {'timestamp_utc': ts, 'valor': None, 'quality': 'insuficiente'}
        if valid:
            point['valor'] = round(sum(previous[str(i)]['valor'] for i in DEVICES), 3)
            if any(previous[str(i)]['timestamp_utc'] != ts for i in DEVICES):
                point['quality'] = 'muestra_retenida'
            else:
                point['quality'] = 'simultanea'
        power_series.append(point)
    counters = [devices[str(i)]['contador_exportacion_kwh'] for i in DEVICES]
    counter_times = [devices[str(i)]['contador_timestamp_utc'] for i in DEVICES]
    counter_total = _total(counters)
    if all(t is not None for t in counter_times) and abs(counter_times[0] - counter_times[1]) > MAX_SKEW:
        counter_total = {'valor': None, 'quality': 'desalineado'}
    energy_values = [devices[str(i)]['exportacion_periodo']['kwh'] for i in DEVICES]
    total = _total(energy_values)
    shares = {str(i): None for i in DEVICES}
    if total['quality'] == 'completo' and total['valor'] > 0:
        shares = {str(i): round(energy_values[n] * 100 / total['valor'], 2) for n, i in enumerate(DEVICES)}
    # Energía acumulada desde inicio en una malla común, solo si cada rama
    # tiene calidad suficiente para todo el rango. Se limita el volumen de salida.
    timeline = sorted({start, end} | {ts for rows in energy_samples.values() for ts, _ in rows if start < ts < end})
    energy_limited = limitar_energia and len(timeline) > 2000
    if energy_limited:
        timeline = [timeline[round(n * (len(timeline)-1) / 1999)] for n in range(2000)]
    timestamps = {str(i): [t for t, _ in energy_samples[str(i)]] for i in DEVICES}
    timestamp_sets = {key: set(value) for key, value in timestamps.items()}
    def counter_at(key, ts):
        rows = energy_samples[key]
        index = bisect_right(timestamps[key], ts) - 1
        if index < 0:
            return None
        if rows[index][0] == ts:
            return rows[index][1]
        if index + 1 >= len(rows):
            return None
        a, b = rows[index], rows[index+1]
        return a[1] + (b[1]-a[1]) * (ts-a[0]) / (b[0]-a[0])
    baselines = {str(i): counter_at(str(i), start) for i in DEVICES}
    energy_series = []
    for ts in timeline:
        values = {}
        for i in DEVICES:
            key = str(i)
            value = counter_at(key, ts) if devices[key]['exportacion_periodo']['kwh'] is not None else None
            values[key] = round(value-baselines[key], 3) if value is not None and baselines[key] is not None else None
        complete = all(v is not None for v in values.values())
        estimated = any(devices[str(i)]['exportacion_periodo']['quality'] == 'estimado' or ts not in timestamp_sets[str(i)] for i in DEVICES)
        energy_series.append({'timestamp_utc': ts, 'dispositivos_kwh': values,
                              'total_kwh': round(sum(values.values()), 3) if complete else None,
                              'quality': ('estimado' if estimated else 'observado') if complete else 'insuficiente'})
    return {'inicio_utc': start, 'fin_utc': end, 'intervalo': '[inicio, fin)', 'gateway_id': next(iter({x['gateway'] for x in branches.values()})) if len({x['gateway'] for x in branches.values()}) == 1 else None, 'ramas': [{'device_id': d, 'gateway_id': b['gateway']} for d, b in branches.items()],
            'sentido': 'exportacion', 'generacion_confirmada': False,
            'escala_potencia': 'kW_segun_manual_pendiente_validacion_fisica',
            'politica': {'max_gap_s': _max_gap(), 'max_age_s': MAX_AGE, 'max_skew_s': skew_limit, 'max_delta_kwh': _max_delta()},
            'dispositivos': devices, 'potencia_total_kw': power_total,
            'exportacion_total_kwh': total, 'contador_exportacion_total_kwh': counter_total,
            'potencia_total_serie_kw': power_series, 'exportacion_serie_kwh': energy_series, 'exportacion_serie_limitada': energy_limited, 'participacion_porcentaje': shares,
            'participacion_quality': ('estimada' if any(devices[str(i)]['exportacion_periodo']['quality'] == 'estimado' for i in DEVICES) else 'observada') if all(v is not None for v in shares.values()) else 'no_disponible'}


COLOMBIA = timezone(timedelta(hours=-5))


def agrupaciones(conn, start, end, granularity, now, branches=None):
    """Períodos civiles Colombia intersectados con el intervalo UTC solicitado."""
    if branches is None:
        from db.solar_config import solar_branches
        branches = solar_branches()
    DEVICES = tuple(branches)
    if granularity not in ('dia', 'mes'):
        raise ValueError('agrupación inválida')
    current = datetime.fromtimestamp(start, COLOMBIA)
    current = current.replace(hour=0, minute=0, second=0, microsecond=0)
    if granularity == 'mes':
        current = current.replace(day=1)
    periods = []
    while int(current.timestamp()) < end:
        if granularity == 'dia':
            following = current + timedelta(days=1)
        else:
            following = current.replace(year=current.year + (current.month == 12), month=1 if current.month == 12 else current.month + 1)
        a, b = max(start, int(current.timestamp())), min(end, int(following.timestamp()))
        meters = {}
        for device in DEVICES:
            samples, conflict = _samples(conn, device, branches[device]["energy"], max(0, a-_max_gap()), min(now, b+_max_gap()), branches[device]["gateway"])
            meters[str(device)] = _energy(samples, conflict, a, b)
        values = [meters[str(i)]['kwh'] for i in DEVICES]
        total = _total(values)
        shares = {str(i): None for i in DEVICES}
        if total['quality'] == 'completo' and total['valor'] > 0:
            shares = {str(i): round(values[n] * 100 / total['valor'], 2) for n, i in enumerate(DEVICES)}
        estimated = any(meters[str(i)]['quality'] == 'estimado' for i in DEVICES)
        periods.append({'periodo_local': current.strftime('%Y-%m-%d' if granularity == 'dia' else '%Y-%m'),
                        'inicio_utc': a, 'fin_utc': b, 'periodo_civil_completo': a == int(current.timestamp()) and b == int(following.timestamp()),
                        'dispositivos': meters, 'total_kwh': total, 'participacion_porcentaje': shares,
                        'participacion_quality': ('estimada' if estimated else 'observada') if all(v is not None for v in shares.values()) else 'no_disponible'})
        current = following
    return {'agrupacion': granularity, 'zona_horaria': 'America/Bogota', 'unidad': 'kWh',
            'sentido': 'exportacion', 'generacion_confirmada': False, 'periodos': periods}


def reducir_potencia_visual(puntos, limite, max_gap):
    """Muestras originales seleccionadas; null adicional identifica lagunas.

    Límite orientativo: se excede si hay negativos, huecos o cambios de calidad.
    """
    if not puntos:
        return []
    points = []
    for n, point in enumerate(puntos):
        if n and point['timestamp_utc'] - puntos[n-1]['timestamp_utc'] > max_gap:
            points.append({'timestamp_utc': puntos[n-1]['timestamp_utc'] + 1,
                           'valor': None, 'quality': 'laguna'})
        points.append(point)
    mandatory = {0, len(points)-1}
    for i, point in enumerate(points):
        value = point.get('valor')
        if value is None or value < 0:
            mandatory.add(i)
        if i and point.get('quality') != points[i-1].get('quality'):
            mandatory.update((i-1,i))
        if value is None:
            if i: mandatory.add(i-1)
            if i+1 < len(points): mandatory.add(i+1)
    if len(points) <= limite:
        return points
    # Primer/último y máximo/mínimo de cada bloque; nunca se promedian valores.
    size = max(1, math.ceil(len(points) / max(1, limite // 4)))
    selected = set(mandatory)
    for start in range(0, len(points), size):
        end = min(start+size, len(points))
        selected.update((start,end-1))
        valid = [i for i in range(start,end) if points[i].get('valor') is not None]
        if valid:
            selected.add(min(valid,key=lambda i: points[i]['valor']))
            selected.add(max(valid,key=lambda i: points[i]['valor']))
    return [points[i] for i in sorted(selected)]


def optimizar_visual(data, limite):
    """Reduce solo las series de potencia ya calculadas, sin tocar KPI."""
    if limite < 20 or limite > 20000:
        raise ValueError('limite visual fuera de 20..20000')
    before = {}
    after = {}
    for device in data["dispositivos"]:
        key = str(device)
        rows = data['dispositivos'][key]['potencia_serie_kw']
        before[key] = len(rows)
        reduced = reducir_potencia_visual(rows, limite, data['politica']['max_gap_s'])
        data['dispositivos'][key]['potencia_serie_kw'] = reduced
        after[key] = len(reduced)
    rows = data['potencia_total_serie_kw']
    before['total'] = len(rows)
    data['potencia_total_serie_kw'] = reducir_potencia_visual(rows, limite, data['politica']['max_gap_s'])
    after['total'] = len(data['potencia_total_serie_kw'])
    data['visualizacion'] = {'modo': 'seleccion_extremos', 'limite_orientativo': limite,
                             'originales': before, 'devueltos': after,
                             'lagunas': 'marcador_null', 'valores_sinteticos': 'solo_marcadores_null'}
    return data
