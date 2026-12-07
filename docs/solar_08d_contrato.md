# Contrato solar 08D y configuración Alkosto

El servicio candidato `deploy/systemd/samee-dashboard.service` declara
`SAMEE_DB_PATH=/home/pi/SAMEE200-PANELES/scr/data/samee100.db`. Con esa ruta,
`solar_branches()` exige gateway 17, dispositivos 60 y 61 y unidades 61, 100
y 104. Alternativamente `SAMEE_SOLAR_SITE=alkosto` activa la misma validación
independientemente de los nombres de los YAML o de la base. Los parámetros
`CFG_MEATROL1`, `CFG_MEATROL1_SECTION`, `CFG_MEATROL2` y
`CFG_MEATROL2_SECTION` siguen siendo obligatorios. Confirme el entorno efectivo
del servicio instalado antes del despliegue; no se ha consultado la Raspberry.

Los campos históricos `exportacion_*` mantienen EPExp (unidad 104). Los campos
`generacion_*` utilizan EPImp (unidad 100) y no representan exportación neta
a la red. La potencia utiliza PTotal (unidad 61). El total de generación usa
la intersección temporal de ambas ramas, con interpolación dentro de muestras
válidas y sin extrapolación. `generacion_total_kwh.cobertura` registra los
límites efectivos; `generacion_comun_por_rama` contiene los valores usados
para el total y la participación. Los incrementos individuales conservan su
propia cobertura. Un total parcial no recibe valoración económica definitiva.

Con cobertura común interpretable e incertidumbre metrológica documentada, una
tarifa positiva permite mostrar una referencia económica provisional. La API
indica `provisional` y conserva la calidad metrológica; los valores por rama
usan el mismo intervalo común que el total. Esta referencia no constituye
ahorro certificado, facturación ni remuneración por energía entregada a red.
La participación económica requiere tarifa positiva y total mayor que cero.

La fecha de intervención de las bobinas es 2026-12-07, hora desconocida; las
consultas que intersectan ese día se marcan con incertidumbre metrológica.
Escala y factor de potencia siguen pendientes de contraste físico.

El detalle calcula máximo y media aritmética sobre las muestras totales
comparables del intervalo, antes de reducir la serie visual. La suma usa la
retención causal limitada por `SAMEE_SOLAR_POWER_SKEW_S`; se excluyen muestras
sin ambas ramas. La media es una media de muestras, no una media ponderada por
tiempo ni una estimación de los intervalos sin datos. Para kWh/kWp se supone
que ambas ramas cubren los 268,515 kWp nominales de la planta completa; no se
aplica el 20 % de pérdidas de referencia a la energía ya medida.

Las agrupaciones copian únicamente las filas relevantes a una base SQLite
temporal privada e indexada por dispositivo, unidad y timestamp convertido.
El índice se destruye al cerrar esa base temporal; no se crea ni se cambia
ningún índice en la base productiva. La copia conserva filas inválidas y
duplicados necesarios para aplicar las reglas originales de calidad.

Para laboratorio, las exportaciones largas y consultas concurrentes deben
permanecer bajo supervisión hasta establecer límites con mediciones del equipo
de destino. El código actual no impone una cuota de disco temporal, un límite
específico de rango XLSX ni una cola de exportaciones; el timeout del benchmark
solo termina procesos de prueba y no protege Gunicorn. No se ha demostrado que
el espacio disponible de Raspberry soporte consultas concurrentes extensas.

## Comprobaciones posteriores de solo lectura en Raspberry

Tras la autorización de despliegue y desde la instalación, verificar la ruta
configurada y el estado del servicio sin imprimir archivos de credenciales:

```sh
systemctl show samee-dashboard.service -p WorkingDirectory -p ExecStart
systemctl is-active samee-dashboard.service
sqlite3 'file:/home/pi/SAMEE200-PANELES/scr/data/samee100.db?mode=ro' \
  "SELECT device_id,gateway_id FROM dispositivos WHERE device_id IN (60,61);"
sqlite3 'file:/home/pi/SAMEE200-PANELES/scr/data/samee100.db?mode=ro' \
  "SELECT device_id,unit_id,MAX(CAST(timestamp_utc AS INTEGER)) FROM mediciones_detalle WHERE device_id IN ('60','61') AND unit_id IN (61,100,104) GROUP BY device_id,unit_id;"
```

Consultar `/api/solar/consolidado` con un intervalo UTC conocido y contrastar
potencias, contadores, cobertura, calidad y duración; el perfil y sus YAML
efectivos deben comprobarse sin exponer otros valores del entorno. Estas
comprobaciones no autorizan ni realizan despliegue o calibración.
