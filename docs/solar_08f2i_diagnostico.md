# 08F.2I: cobertura y valoración de referencia

La consulta recibe segundos Unix UTC y usa `[inicio, fin)`. El formulario interpreta
la hora Colombia una sola vez con desplazamiento -05:00. La muestra del contador
exactamente en `fin` puede definir la frontera; no es una muestra de potencia
perteneciente al período. Se buscan contadores hasta un margen de `max_gap_s`
alrededor de los límites, sin usar datos posteriores al reloj del servidor.

Para generación EPImp se recorta cada rama a muestras observadas. Dentro de ese
tramo se interpolan únicamente fronteras encerradas por muestras consecutivas
separadas como máximo por `SAMEE_SOLAR_MAX_GAP_S` (1200 s predeterminado). Se
rechaza el tramo ante conflictos, datos inválidos, lagunas, contador decreciente
o salto superior al límite opcional. No se extrapola ni se rellenan lagunas.
La energía total y su serie necesitan un tramo común válido para ambas ramas;
sin este, se muestran las ramas válidas y el total queda indeterminado. Una
consulta cuyo fin supera la última lectura mantiene solo la cobertura observada.

La valoración usa los kWh admisibles y la tarifa COP/kWh. Un total parcial requiere
dos ramas válidas en el mismo tramo y coherencia con su suma; la calidad y la
cobertura permanecen visibles. La discontinuidad metrológica conocida del 7 de
diciembre de 2026 sigue siendo provisional. El importe no certifica ahorro,
facturación, exportación ni ingresos. Si no se determina el total, cada rama
puede tener su propia referencia y se expone el motivo de indisponibilidad.

Los YAML de los dos ME337 configuran FC3, potencia total float32 en 1034 (unidad
61), EPImp uint32 en 2606 (unidad 100, kWh) y EPExp uint32 en 2614 (unidad 104,
kWh). No se cambió la escala. La validez física y la interpretación metrológica
siguen pendientes de verificación.

## Diagnóstico posterior de solo lectura en Raspberry

Ejecutar únicamente por el operador, en la instalación, con permisos de lectura.
No copiar ni publicar la base ni los resultados sensibles. Esta consulta abre
SQLite en modo de solo lectura y resume muestras y anomalías para el caso B;
el margen de 1200 s debe ajustarse a la configuración efectiva, sin cambiarla.

```bash
cd /home/pi/SAMEE200-PANELES/scr
python3 - <<'PY'
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

path = Path('/home/pi/SAMEE200-PANELES/scr/data/samee100.db')
start = int(datetime(2026, 12, 7, 5, 0, tzinfo=timezone.utc).timestamp())
end = int(datetime(2026, 12, 10, 22, 6, tzinfo=timezone.utc).timestamp())
con = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
con.execute('PRAGMA query_only=ON')
for device in (60, 61):
    for unit in (61, 100, 104):
        rows = con.execute('''SELECT CAST(timestamp_utc AS INTEGER), valor
          FROM mediciones_detalle WHERE TRIM(device_id)=? AND unit_id=?
          AND (gateway_id=17 OR gateway_id IS NULL)
          AND (source_type='device' OR source_type IS NULL)
          AND timestamp_utc <> '' AND timestamp_utc NOT GLOB '*[^0-9]*'
          AND CAST(timestamp_utc AS INTEGER) BETWEEN ? AND ?
          ORDER BY CAST(timestamp_utc AS INTEGER), id''',
          (str(device), unit, start-1200, end+1200)).fetchall()
        print('device', device, 'unit', unit, 'count', len(rows),
              'first', rows[0] if rows else None, 'last', rows[-1] if rows else None)
        if unit == 100:
            for a, b in zip(rows, rows[1:]):
                if b[0]-a[0] > 1200 or (a[1] is not None and b[1] is not None and b[1] < a[1]):
                    print('gap_or_decrease', a, b, 'seconds', b[0]-a[0])
con.close()
PY
```

Comparar el motivo y la cobertura por rama con la API de la versión instalada;
comprobar también duplicados conflictivos, configuración real del gateway,
reloj y umbral de salto. Potencia presente por sí sola no demuestra continuidad
de los contadores. Los escenarios A y B de las pruebas son sintéticos y no
demuestran la causa concreta en la base productiva.
