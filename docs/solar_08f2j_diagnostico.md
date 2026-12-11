# 08F.2J: catálogo de variables

En `dashboard.js`, el arranque ejecutaba los cargadores solo cuando no existía
`.solar-panel`. La vista solar contiene ese elemento: ambos controles permanecían
con el texto inicial y no se enviaba la solicitud. La reorganización de vistas
también ocultaba los controles históricos. Ninguna de esas condiciones depende
de la hora inicial de la consulta. El recorte `slice(-30)` de la captura no
permite determinar qué peticiones anteriores se enviaron ni atribuir latencia a
J1939. Falta la traza real del navegador y la validación en Raspberry.

Los dos controles comparten `/api/variables`, que devuelve `{total, variables}`.
Se carga una sola vez al entrar en Reportes, con timeout de 15 s, validación de
HTTP y JSON, estado vacío y reintento. Abortar en el navegador no garantiza que
SQLite interrumpa una consulta ya iniciada en el servidor. Una respuesta posterior
al timeout no se guarda en caché. La consulta no depende del intervalo solar.

El endpoint de catálogo obtiene identidades distintas de `mediciones_detalle`
antes de hacer las uniones con `dispositivos`, `gateways` y `unidades`. El índice
compuesto declarado en `db/schema.sql` puede cubrir la lectura; no se instala ni
se supone presente en producción. La consulta todavía recorre el índice o la
tabla y puede ser costosa. Un catálogo basado solo en YAML omitiría variables
históricas y de otros orígenes, por lo que no se sustituye el contrato existente.

La gráfica usa `/api/serie/<unit_id>` y muestra primera y última fecha recibida;
el endpoint antiguo entrega como máximo las primeras 1000 muestras solicitadas,
lo que se indica como cobertura parcial cuando alcanza el límite. El Excel de
variables usa `/api/reporte/excel` y el período consultado. Ese reporte histórico
incluye KPI propios y transformaciones preexistentes: no es la exportación solar
consolidada ni certifica ahorro. Por su implementación sin límite de filas, la
interfaz restringe esa descarga a un día y comunica la limitación; no se han
redefinido escalas ni cálculos. La API histórica mantiene sus límites temporales
propios, incluido el extremo final inclusivo. Las exportaciones consolidadas de
energía y economía permanecen separadas.

El monitor J1939 principal usa intervalo de 5 s, `j1939Busy` y timeout de 3,5 s;
el historial tiene su propio polling de 30 s. Las bases solar y J1939 son
independientes; sí comparten CPU, memoria y capacidad del servidor. No se han
medido tiempos de espera de sus hilos en campo ni modificado sus servicios.

## Diagnóstico de campo, solo lectura

Ejecutar por el operador en la Raspberry. No guardar ni publicar datos o logs
operativos. Cada consulta HTTP tiene timeout; los endpoints y rutas son reales.
Cambiar la ruta SQLite solo si la configuración instalada apunta a otra base.

```bash
cd /home/pi/SAMEE200-PANELES/scr
timeout 20s curl -sS --max-time 15 -o /dev/null -w 'catalogo HTTP=%{http_code} segundos=%{time_total} bytes=%{size_download}\n' http://127.0.0.1:8080/api/variables
for desde in 1796619600 1796652000; do
  timeout 35s curl -sS --max-time 30 -o /dev/null -w "inicio=$desde HTTP=%{http_code} segundos=%{time_total} bytes=%{size_download}\n" "http://127.0.0.1:8080/api/solar/consolidado?inicio=$desde&fin=1796948100&visual=1"
done
timeout 10s journalctl -u samee-dashboard.service --since '15 minutes ago' --no-pager -n 100
timeout 10s free -h
timeout 10s top -b -n 1 | head -25
timeout 15s python3 - <<'PY'
import sqlite3
from pathlib import Path
p = Path('/home/pi/SAMEE200-PANELES/scr/data/samee100.db')
c = sqlite3.connect(p.as_uri() + '?mode=ro', uri=True, timeout=3)
c.execute('PRAGMA query_only=ON')
print('indices:', c.execute("PRAGMA index_list('mediciones_detalle')").fetchall())
q = '''SELECT DISTINCT gateway_id,source_type,device_id,unit_id
       FROM mediciones_detalle'''
print('plan:', c.execute('EXPLAIN QUERY PLAN ' + q).fetchall())
c.close()
PY
```

Los intervalos indicados son 7 de diciembre 00:00 y 09:00 hasta el 10 de
diciembre 19:15, hora Colombia. Comparar solo con datos y carga equivalentes;
la consulta de catálogo no recibe esos parámetros. Para el navegador, conservar
la pestaña Network, filtrar `/api/variables`, anotar inicio, estado HTTP,
duración y respuesta; no limitarse a las últimas 30 entradas. Las pruebas en PC
usan fixtures y no demuestran rendimiento ni cobertura real en Raspberry.
