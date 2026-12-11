# 08F.2K: inicio efectivo y tramos continuos

La ausencia anterior a la primera muestra ya se recortaba en 08F.2I. Una muestra
aislada anterior seguida de una separación superior a `SAMEE_SOLAR_MAX_GAP_S`
(1200 s predeterminado) era tratada como laguna y anulaba todo el intervalo.
La pantalla reportada indica `laguna` en ambas ramas, pero sin las muestras
productivas no se puede establecer dónde ocurre ni atribuirle una causa física.

Cada contador se divide en tramos de muestras consecutivas sin lagunas superiores
al umbral. Se mantienen las validaciones de duplicados conflictivos, valores
inválidos, disminuciones y saltos configurados. Los tramos rechazados no se
usan. Para cada rama se elige el tramo admisible continuo de mayor duración;
ante empate, el primero. Los demás tramos admisibles, rechazados y las lagunas
aparecen en los metadatos. La energía no se interpola a través de lagunas ni se
extrapola a extremos sin lectura.

El total compara los tramos de ambas ramas y elige la intersección continua
común de mayor duración; en empate, la primera. No suma tramos separados, ni
energías de distintas ventanas. `cobertura`, `motivo_parcial`,
`segmentos_comunes_disponibles` e `intervalos_no_incluidos` describen lo
seleccionado y lo no incluido. Los intervalos no incluidos pueden contener
otras lecturas válidas: no equivalen necesariamente a ausencia de medición.
La gráfica y la valoración se refieren exclusivamente al mismo tramo común.
La incertidumbre metrológica del 7 de diciembre de 2026 sigue vigente.

Con un fixture que contiene una muestra aislada a las 00:10 y adquisición
continua desde las 09:00, las consultas que comienzan a las 00:10 y a las 09:00
coinciden en el tramo común posterior, marcado parcial para la primera. Esto
no demuestra que la base real tenga esa distribución ni garantiza 1.296 kWh.

Dentro de una petición se reutilizan lecturas SQL idénticas durante llamadas
recursivas; la caché no se comparte entre solicitudes. No se crean índices ni
se modifican bases. El tiempo de 11,3 s observado en Chrome incluye red, cola,
servidor y transferencia: no permite separar sus componentes.

En PC se ejecutó el benchmark existente con cuatro días y 315.372 filas
sintéticas: antes de reutilizar lecturas, HTTP 200, 16 SELECT y 10,018 s; después,
HTTP 200, 9 SELECT y 1,778 s. Fueron ejecuciones individuales con cargas
concurrentes distintas; el tiempo no constituye una comparación controlada ni
una medición de la Raspberry. El conteo de consultas sí documenta la reducción
en ese fixture. La carga útil fue de aproximadamente 631 kB en ambas ejecuciones.

## Comprobación posterior en Raspberry: solo lectura

Ejecutar por el operador, no durante esta intervención. Verificar la ruta de la
base instalada; no publicar muestras ni logs operativos. El límite de 45 s del
proceso puede cortar la inspección en bases grandes. Ajustar `gap` únicamente
para reflejar la configuración existente, no para cambiarla.

```bash
cd /home/pi/SAMEE200-PANELES/scr
timeout 45s python3 - <<'PY'
import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path

zone = timezone(timedelta(hours=-5))
start = int(datetime(2026, 12, 7, 0, 10, tzinfo=zone).timestamp())
end = int(datetime(2026, 12, 10, 20, 10, tzinfo=zone).timestamp())
p = Path('/home/pi/SAMEE200-PANELES/scr/data/samee100.db')
c = sqlite3.connect(p.as_uri() + '?mode=ro', uri=True, timeout=3)
c.execute('PRAGMA query_only=ON')
gap = 1200
for device in ('60', '61'):
    for unit in (61, 100):
        first_ever = c.execute('''SELECT CAST(timestamp_utc AS INTEGER), valor
          FROM mediciones_detalle WHERE TRIM(device_id)=? AND unit_id=?
          AND (gateway_id=17 OR gateway_id IS NULL)
          AND (source_type='device' OR source_type IS NULL)
          AND timestamp_utc<>'' AND timestamp_utc NOT GLOB '*[^0-9]*'
          ORDER BY CAST(timestamp_utc AS INTEGER), id LIMIT 1''', (device, unit)).fetchone()
        print('first_recorded', device, unit, first_ever)
        q = '''SELECT CAST(timestamp_utc AS INTEGER), valor FROM mediciones_detalle
               WHERE TRIM(device_id)=? AND unit_id=?
               AND (gateway_id=17 OR gateway_id IS NULL)
               AND (source_type='device' OR source_type IS NULL)
               AND timestamp_utc<>'' AND timestamp_utc NOT GLOB '*[^0-9]*'
               AND CAST(timestamp_utc AS INTEGER) BETWEEN ? AND ?
               ORDER BY CAST(timestamp_utc AS INTEGER), id'''
        first = last = None; count = 0; anomalies = 0
        for row in c.execute(q, (device, unit, start-gap, end+gap)):
            if first is None: first = row
            if last is not None and (row[0]-last[0] > gap or
                (unit == 100 and row[1] is not None and last[1] is not None and row[1] < last[1])):
                anomalies += 1
                if anomalies <= 50: print('gap_or_decrease', device, unit, last, row)
            last = row; count += 1
        print('summary', device, unit, 'count', count, 'first', first, 'last', last, 'anomalies', anomalies)
c.close()
PY
timeout 35s curl -sS --max-time 30 -o /dev/null -w 'HTTP=%{http_code} seconds=%{time_total} bytes=%{size_download}\n' 'http://127.0.0.1:8080/api/solar/consolidado?inicio=1796620200&fin=1796951400&visual=1'
```

Comparar la respuesta API, sus tramos y la calidad con las lecturas y los
parámetros reales. El comando enumera máximo 50 anomalías por serie y no hace
validación metrológica ni calcula por sí solo la frontera común admisible.
