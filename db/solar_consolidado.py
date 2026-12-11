"""Consolidación ME337: valores de contador separados y calidad conservadora.

Los límites temporales son política provisional, no calibración metrológica.
"""
import math
import os
import sqlite3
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
              'motivo': 'frontera_no_verificable', 'metodo': None, 'control_salto': 'configurado' if _max_delta() is not None else 'no_configurado'}
    if conflict:
        result['quality'] = result['motivo'] = 'duplicado_conflictivo_o_invalido'
        return result
    gap_limit = _max_gap()
    before = [i for i, item in enumerate(samples) if item[0] <= start]
    after = [i for i, item in enumerate(samples) if item[0] >= end]
    if not before or not after:
        result['motivo'] = 'sin_contador' if not samples else 'frontera_no_verificable'
        return result
    left, right = before[-1], after[0]
    used = samples[left:right + 1]
    if len(used) < 2 or start - used[0][0] > gap_limit or used[-1][0] - end > gap_limit:
        return result
    if any(b[0] - a[0] > gap_limit for a, b in zip(used, used[1:])):
        result['quality'] = result['motivo'] = 'laguna'
        return result
    if any(value < 0 for _, value in used):
        result['quality'] = result['motivo'] = 'contador_invalido'
        return result
    if any(b[1] < a[1] for a, b in zip(used, used[1:])):
        result['quality'] = result['motivo'] = 'contador_decreciente'
        return result
    limit = _max_delta()
    if limit is not None and any(b[1] - a[1] > limit for a, b in zip(used, used[1:])):
        result['quality'] = result['motivo'] = 'salto_anomalo'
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
    result.update(motivo=None, kwh=round(last-first, 3), quality='estimado' if estimated else 'valido',
                  metodo='interpolacion_lineal' if estimated else 'observado',
                  cobertura={'inicio_utc': start, 'fin_utc': end, 'completa': True,
                             'primera_muestra_utc': used[0][0], 'ultima_muestra_utc': used[-1][0]})
    return result


def _total(values):
    valid = [v for v in values if v is not None]
    return {'valor': round(sum(valid), 3) if valid else None,
            'quality': 'completo' if len(valid) == 2 else ('parcial' if valid else 'sin_datos')}


def _generation_energy(samples, conflict, start, end, metrological_event=False):
    """Solo el subintervalo observado/interpolable; nunca extrapola."""
    if len(samples) < 2:
        return _energy(samples, conflict, start, end)
    a, b = max(start, samples[0][0]), min(end, samples[-1][0])
    if a >= b:
        return _energy(samples, conflict, start, end)
    result = _energy(samples, conflict, a, b)
    if result['quality'] == 'laguna':
        # Never bridge a gap: evaluate each uninterrupted run separately.
        runs = []
        first = 0
        gap_limit = _max_gap()
        for index in range(1, len(samples)):
            if samples[index][0] - samples[index - 1][0] > gap_limit:
                runs.append(samples[first:index])
                first = index
        runs.append(samples[first:])
        segments = []
        rejected = []
        for run in runs:
            if len(run) < 2:
                continue
            left, right = max(start, run[0][0]), min(end, run[-1][0])
            if left >= right:
                continue
            value = _energy(run, False, left, right)
            if value['kwh'] is not None:
                segments.append(value)
            else:
                rejected.append(dict(inicio_utc=left, fin_utc=right, motivo=value['quality']))
        if segments:
            # A single contiguous interval is selected, not a sum across gaps.
            result = max(segments, key=lambda v: (v['cobertura']['fin_utc'] - v['cobertura']['inicio_utc'], -v['cobertura']['inicio_utc']))
            result['segmentos_disponibles'] = [dict(inicio_utc=v['cobertura']['inicio_utc'], fin_utc=v['cobertura']['fin_utc'], kwh=v['kwh'], quality=v['quality']) for v in segments]
            result['motivo_parcial'] = 'laguna_interna_tramo_continuo_seleccionado'
            result['quality'] = 'parcial'
            result['cobertura']['completa'] = False
        result['segmentos_rechazados'] = rejected
        result['lagunas_internas'] = [dict(inicio_utc=x[-1][0], fin_utc=y[0][0]) for x, y in zip(runs, runs[1:]) if start <= x[-1][0] < y[0][0] <= end]
    if result['kwh'] is not None and (a != start or b != end):
        result['quality'] = 'parcial'
        result['cobertura']['completa'] = False
        result.setdefault('motivo_parcial', 'extremos_sin_lectura')
    # El día de la intervención es conocido, no su hora. No se inventa corte.
    day_start = int(datetime(2026, 12, 7, 5, tzinfo=timezone.utc).timestamp())
    if metrological_event and result['kwh'] is not None and start < day_start + 86400 and end > day_start:
        result['quality'] = 'discontinuidad_metrologica_incierta'
    return result


def resumen(conn, start, end, now, limitar_energia=True, branches=None, _generation=False, _sample_cache=None):
    """Intervalo UTC [inicio, fin); el contador en fin define la frontera."""
    if branches is None:
        from db.solar_config import solar_branches
        branches = solar_branches()
    if _sample_cache is None:
        _sample_cache = {}
    def read_samples(device, unit, first, last, gateway):
        key = (device, unit, first, last, gateway)
        if key not in _sample_cache:
            _sample_cache[key] = _samples(conn, device, unit, first, last, gateway)
        return _sample_cache[key]
    DEVICES = tuple(branches)
    devices = {}
    skew_limit = _power_skew()
    energy_samples = {}
    for device in DEVICES:
        power, power_bad = read_samples(device, branches[device]["power"], start, min(now, end - 1), branches[device]["gateway"])
        energy, energy_bad = read_samples(device, branches[device]["energy"], max(0, start - _max_gap()), min(now, end + _max_gap()), branches[device]["gateway"])
        energy_samples[str(device)] = energy
        observed = [sample for sample in energy if sample[0] < end]
        latest = power[-1] if power else None
        recent = latest and 0 <= now - latest[0] <= MAX_AGE and not power_bad
        devices[str(device)] = {
            'potencia_kw': latest[1] if recent else None,
            'potencia_timestamp_utc': latest[0] if latest else None,
            'potencia_quality': 'valido_provisional' if recent else ('duplicado_conflictivo_o_invalido' if power_bad else 'ausente_o_desactualizada'),
            'potencia_serie_kw': [{'timestamp_utc': ts, 'valor': value} for ts, value in power] if not power_bad else [],
            'exportacion_periodo': _generation_energy(energy, energy_bad, start, end, set(branches) == {60, 61} and all(b['gateway'] == 17 for b in branches.values())) if _generation else _energy(energy, energy_bad, start, end),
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
    last_comparable_power = None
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
            last_comparable_power = {'valor': point['valor'], 'timestamp_utc': ts,
                                     'ramas': {str(i): dict(previous[str(i)]) for i in DEVICES}}
        power_series.append(point)
    comparable_power = [p['valor'] for p in power_series if p['valor'] is not None]
    power_stats = {'maximo_kw': max(comparable_power) if comparable_power else None,
                   'media_muestras_kw': round(sum(comparable_power) / len(comparable_power), 3) if comparable_power else None,
                   'muestras_comparables': len(comparable_power),
                   'metodo': 'media_aritmetica_muestras_comparables',
                   'retencion_maxima_s': skew_limit}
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
    baselines = {str(i): counter_at(str(i), devices[str(i)]['exportacion_periodo']['cobertura']['inicio_utc'] if _generation and devices[str(i)]['exportacion_periodo']['kwh'] is not None else start) for i in DEVICES}
    energy_series = []
    for ts in timeline:
        values = {}
        for i in DEVICES:
            key = str(i)
            coverage = devices[key]['exportacion_periodo']['cobertura']
            value = counter_at(key, ts) if devices[key]['exportacion_periodo']['kwh'] is not None and coverage['inicio_utc'] <= ts <= coverage['fin_utc'] else None
            values[key] = round(value-baselines[key], 3) if value is not None and baselines[key] is not None else None
        complete = all(v is not None for v in values.values())
        estimated = any(devices[str(i)]['exportacion_periodo']['quality'] == 'estimado' or ts not in timestamp_sets[str(i)] for i in DEVICES)
        point_quality = ('estimado' if estimated else 'observado') if complete else 'insuficiente'
        if _generation and complete and any(devices[str(i)]['exportacion_periodo']['quality'] not in ('valido', 'estimado') for i in DEVICES):
            point_quality = 'parcial_o_incierto'
        energy_series.append({'timestamp_utc': ts, 'dispositivos_kwh': values,
                              'total_kwh': round(sum(values.values()), 3) if complete else None,
                              'quality': point_quality})
    result = {'inicio_utc': start, 'fin_utc': end, 'intervalo': '[inicio, fin)', 'gateway_id': next(iter({x['gateway'] for x in branches.values()})) if len({x['gateway'] for x in branches.values()}) == 1 else None, 'ramas': [{'device_id': d, 'gateway_id': b['gateway']} for d, b in branches.items()],
            'sentido': 'exportacion', 'generacion_confirmada': False,
            'escala_potencia': 'kW_segun_manual_pendiente_validacion_fisica',
            'politica': {'max_gap_s': _max_gap(), 'max_age_s': MAX_AGE, 'max_skew_s': skew_limit, 'max_delta_kwh': _max_delta()},
            'dispositivos': devices, 'potencia_total_kw': power_total, 'potencia_periodo': power_stats,
            'ultima_potencia_comparable': last_comparable_power, 'potencia_referencia_utc': now,
            'exportacion_total_kwh': total, 'contador_exportacion_total_kwh': counter_total,
            'potencia_total_serie_kw': power_series, 'exportacion_serie_kwh': energy_series, 'exportacion_serie_limitada': energy_limited, 'participacion_porcentaje': shares,
            'participacion_quality': ('estimada' if any(devices[str(i)]['exportacion_periodo']['quality'] == 'estimado' for i in DEVICES) else 'observada') if all(v is not None for v in shares.values()) else 'no_disponible'}
    if not _generation and all('positive_energy' in b for b in branches.values()):
        positive = {d: dict(b, energy=b['positive_energy']) for d, b in branches.items()}
        gen = resumen(conn, start, end, now, limitar_energia, positive, _generation=True, _sample_cache=_sample_cache)
        for key in devices:
            devices[key]['generacion_periodo'] = gen['dispositivos'][key]['exportacion_periodo']
            devices[key]['contador_positivo_kwh'] = gen['dispositivos'][key]['contador_exportacion_kwh']
            devices[key]['contador_positivo_timestamp_utc'] = gen['dispositivos'][key]['contador_timestamp_utc']
            devices[key]['energia_inversa_periodo'] = devices[key]['exportacion_periodo']
            devices[key]['contador_inverso_kwh'] = devices[key]['contador_exportacion_kwh']
            from db.solar_coherencia import comparar_potencia_contador
            coverage = devices[key]['generacion_periodo']['cobertura']
            power, power_conflict = read_samples(int(key), branches[int(key)]['power'], coverage['inicio_utc'], min(now, coverage['fin_utc']), branches[int(key)]['gateway'])
            period = devices[key]['generacion_periodo']
            counter = {'kwh': None, 'quality': 'insuficiente'}
            reason = 'muestras_potencia_insuficientes'
            if power_conflict:
                reason = 'potencia_duplicada_o_invalida'
            elif period['kwh'] is None:
                reason = 'contador_' + period['quality']
            elif len(power) >= 2:
                first, last = power[0][0], power[-1][0]
                samples, conflict = read_samples(int(key), branches[int(key)]['positive_energy'],
                                             max(0, first - _max_gap()), min(now, last + _max_gap()), branches[int(key)]['gateway'])
                counter = _energy(samples, conflict, first, last)
                reason = 'contador_' + counter['quality'] if counter['kwh'] is None else None
            diagnostic = comparar_potencia_contador(power if reason is None else [], counter['kwh'], _max_gap())
            if reason is None and diagnostic['quality'] != 'diagnostico':
                reason = 'potencia_' + diagnostic['quality']
            diagnostic.update(muestras_potencia=len(power), comparabilidad_temporal=reason is None,
                              calidad_contador=counter['quality'], calidad_metrologica=period['quality'],
                              provisional=period['quality'] == 'discontinuidad_metrologica_incierta', motivo=reason)
            devices[key]['coherencia_diagnostica'] = diagnostic
        periods = [devices[str(d)]['generacion_periodo'] for d in DEVICES]
        covers = [p['cobertura'] for p in periods]
        # Find all common continuous spans, even when each branch's longest
        # individual span is different. Never sum spans across an outage.
        spans = []
        for period in periods:
            candidates = period.get('segmentos_disponibles')
            if candidates is None:
                candidates = [period['cobertura']] if period['kwh'] is not None else []
            spans.append([(s['inicio_utc'], s['fin_utc']) for s in candidates])
        intersections = []
        if len(spans) == 2:
            i = j = 0
            while i < len(spans[0]) and j < len(spans[1]):
                a, b = spans[0][i], spans[1][j]
                left, right = max(a[0], b[0]), min(a[1], b[1])
                if left < right:
                    intersections.append((left, right))
                if a[1] <= b[1]: i += 1
                if b[1] <= a[1]: j += 1
        common_start, common_end = max(intersections, key=lambda s: (s[1]-s[0], -s[0])) if intersections else (max(c['inicio_utc'] for c in covers), min(c['fin_utc'] for c in covers))
        common = None
        if all(p['kwh'] is not None for p in periods) and common_start < common_end:
            common = resumen(conn, common_start, common_end, now, limitar_energia, positive, _generation=True, _sample_cache=_sample_cache)
        common_periods = {str(d): common['dispositivos'][str(d)]['exportacion_periodo'] for d in DEVICES} if common else {}
        valid_common = bool(common) and all(p['kwh'] is not None for p in common_periods.values())
        total_generation = dict(common['exportacion_total_kwh']) if valid_common else {'valor': None, 'quality': 'cobertura_desalineada' if all(p['kwh'] is not None for p in periods) else 'insuficiente', 'motivo': 'cobertura_desalineada' if all(p['kwh'] is not None for p in periods) else ', '.join(str(d) + ':' + (p.get('motivo') or p['quality']) for d, p in zip(DEVICES, periods) if p['kwh'] is None)}
        qualities = [p['quality'] for p in common_periods.values()]
        reliable = valid_common and all(q in ('valido', 'estimado') for q in qualities)
        provisional = valid_common and all(q in ('valido', 'estimado', 'discontinuidad_metrologica_incierta') for q in qualities) and not reliable
        if valid_common and (common_start != start or common_end != end or not reliable):
            total_generation['quality'] = 'parcial' if reliable else 'discontinuidad_metrologica_incierta'
        if valid_common:
            total_generation['cobertura'] = {'inicio_utc': common_start, 'fin_utc': common_end, 'completa': common_start == start and common_end == end}
            total_generation['intervalos_no_incluidos'] = ([{'inicio_utc': start, 'fin_utc': common_start}] if start < common_start else []) + ([{'inicio_utc': common_end, 'fin_utc': end}] if common_end < end else [])
            if len(intersections) > 1 or any(p.get('motivo_parcial') == 'laguna_interna_tramo_continuo_seleccionado' for p in periods):
                total_generation['segmentos_comunes_disponibles'] = [{'inicio_utc': a, 'fin_utc': b} for a, b in intersections]
                total_generation['motivo_parcial'] = 'lagunas_internas_tramo_comun_continuo_seleccionado'
        result.update(generacion_total_kwh=total_generation, generacion_serie_kwh=common['exportacion_serie_kwh'] if valid_common else [dict(p, total_kwh=None, quality='sin_cobertura_comun') for p in gen['exportacion_serie_kwh']],
                      generacion_comun_por_rama=common_periods,
                      participacion_generacion_porcentaje=common['participacion_porcentaje'] if reliable or provisional else {str(d): None for d in DEVICES},
                      participacion_generacion_quality=('provisional_discontinuidad_metrologica' if provisional and all(v is not None for v in common['participacion_porcentaje'].values()) else common['participacion_quality'] if reliable else 'no_disponible'),
                      energia_inversa_total_kwh=total,
                      metrologia={'intervencion_fecha_local': '2026-12-07', 'hora': 'no_confirmada', 'escala': 'pendiente_validacion'})
    elif not _generation:
        for key in devices:
            devices[key]['generacion_periodo'] = _energy([], False, start, end)
        result.update(generacion_total_kwh={'valor': None, 'quality': 'sin_configuracion'},
                      generacion_serie_kwh=[], participacion_generacion_porcentaje={str(d): None for d in DEVICES},
                      participacion_generacion_quality='no_disponible')
    return result


COLOMBIA = timezone(timedelta(hours=-5))


def agrupaciones(conn, start, end, granularity, now, branches=None):
    """Materializa una vez las muestras relevantes en SQLite temporal indexado.

    Conserva filas originales, duplicados y validaciones del cálculo existente.
    El almacenamiento temporal es privado; la base fuente solo se lee.
    """
    if branches is None:
        from db.solar_config import solar_branches
        branches = solar_branches()
    if granularity not in ('dia', 'mes'):
        raise ValueError('agrupación inválida')
    temporary = sqlite3.connect('')
    try:
        temporary.executescript('CREATE TABLE dispositivos(device_id INTEGER PRIMARY KEY, gateway_id INTEGER);'
            'CREATE TABLE mediciones_detalle(id INTEGER PRIMARY KEY, timestamp_utc TEXT, valor REAL, device_id TEXT, gateway_id INTEGER, source_type TEXT, unit_id INTEGER);')
        temporary.executemany('INSERT INTO dispositivos VALUES(?,?)', ((d,b['gateway']) for d,b in branches.items()))
        for device, config in branches.items():
            units = {config['power'], config['energy']}
            if 'positive_energy' in config:
                units.add(config['positive_energy'])
            placeholders = ','.join('?' for _ in units)
            rows = conn.execute('''SELECT md.id, md.timestamp_utc, md.valor, md.device_id, md.gateway_id, md.source_type, md.unit_id
                FROM mediciones_detalle md JOIN dispositivos d ON d.device_id = CAST(md.device_id AS INTEGER)
                WHERE TRIM(md.device_id) = ? AND d.gateway_id = ? AND (md.gateway_id IS NULL OR md.gateway_id = ?)
                  AND (md.source_type = 'device' OR md.source_type IS NULL)
                  AND md.unit_id IN (''' + placeholders + ''') AND md.timestamp_utc NOT GLOB '*[^0-9]*'
                  AND md.timestamp_utc <> '' AND CAST(md.timestamp_utc AS INTEGER) BETWEEN ? AND ?''',
                  (str(device), config['gateway'], config['gateway'], *sorted(units), max(0, start-_max_gap()), min(now, end+_max_gap())))
            temporary.executemany('INSERT INTO mediciones_detalle VALUES(?,?,?,?,?,?,?)', (tuple(row) for row in rows))
        temporary.execute('CREATE INDEX idx_solar_temporal ON mediciones_detalle(TRIM(device_id),unit_id,CAST(timestamp_utc AS INTEGER))')
        return _agrupaciones_original(temporary, start, end, granularity, now, branches)
    finally:
        temporary.close()


def _agrupaciones_original(conn, start, end, granularity, now, branches=None, _generation=False):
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
            meters[str(device)] = _generation_energy(samples, conflict, a, b, set(branches) == {60, 61} and all(x['gateway'] == 17 for x in branches.values())) if _generation else _energy(samples, conflict, a, b)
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
    result = {'agrupacion': granularity, 'zona_horaria': 'America/Bogota', 'unidad': 'kWh',
            'sentido': 'exportacion', 'generacion_confirmada': False, 'periodos': periods}
    if not _generation and all('positive_energy' in b for b in branches.values()):
        for old in periods:
            group = resumen(conn, old['inicio_utc'], old['fin_utc'], now, branches=branches)
            old['generacion'] = {'dispositivos': {key: value['generacion_periodo'] for key, value in group['dispositivos'].items()},
                                 'dispositivos_cobertura_comun': group['generacion_comun_por_rama'],
                                 'total_kwh': group['generacion_total_kwh'],
                                 'participacion_porcentaje': group['participacion_generacion_porcentaje']}
    return result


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
