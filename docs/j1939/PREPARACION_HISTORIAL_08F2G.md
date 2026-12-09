# 08F.2G — preparación del historial J1939

## Resultado de la auditoría

SAMEE100 y SAMEE200 comparten el detector de RPM; SAMEE200 amplía almacenamiento e historial. El ejemplo conserva referencias no calibradas: STOPPED con RPM ≤100, RUNNING con RPM ≥600, tres muestras y dos segundos, timeout 5 s. Son parámetros provisionales, no límites Caterpillar validados. La primera muestra por encima del umbral es candidata, no evento persistido; no hay registro garantizado del primer giro. START/STOP se confirman solo después de muestras y tiempo, con timestamp de confirmación UTC y muestra observada. Silencio produce COMM_LOST, no STOP; al reiniciar o recuperar comunicación se reconcilia y se conserva incertidumbre sin inventar transición.

La integración está deshabilitada hasta configurar `J1939_ENGINE_EVENTS_ENABLED=true`, un JSON explícito y una DB externa dedicada y migrada. `J1939_AUTO_EVIDENCE_ENABLED=false` mantiene RAW automático apagado. Las tablas guardan sesiones, eventos UTC, calidad, PGN/SPN/SA, huecos y checkpoint; sesiones incompletas no se presentan como paradas ciertas. API existentes: `/api/j1939/engine/latest`, `/api/j1939/engine/sessions` y detalle por ID. La interfaz muestra horas Colombia y paginación; evita reconstruir la tabla si la respuesta no cambia. El registro de primer giro y captura continua siguen pendientes.

## Preparación futura — no ejecutada

No preparar ni activar nada con subtensión sin evaluación física y autorización operativa. Antes del pull verificar rama, commit, árbol limpio y cambios; revisar unidades existentes, usuario efectivo, reloj UTC, fuente SA, tasa de RPM, carga, permisos, espacio y backups. Los siguientes comandos son para una ventana autorizada y **solo una DB nueva**. Confirmar que `/var/lib/samee200-j1939` y la ruta de DB no existen; si existen, detenerse y revisar; no aplicar el comando de creación sobre una DB previa ni sobre la base solar. El servicio debe ejecutarse como `pi` para los permisos mostrados.

```sh
cd /home/pi/SAMEE200-PANELES/scr
test ! -e /var/lib/samee200-j1939 || { echo 'Directorio existente: detenerse'; exit 1; }
sudo install -d -o pi -g pi -m 0700 /var/lib/samee200-j1939
sudo -u pi /home/pi/medidorsamee200paneles/bin/python -m tools.prepare_samee200_j1939_db prepare /var/lib/samee200-j1939/engine.sqlite
sudo -u pi /home/pi/medidorsamee200paneles/bin/python -m tools.prepare_samee200_j1939_db verify /var/lib/samee200-j1939/engine.sqlite
stat -c '%U %G %a %n' /var/lib/samee200-j1939 /var/lib/samee200-j1939/engine.sqlite
```

La herramienta exige ruta absoluta fuera del repo, directorio existente y creación exclusiva (`O_EXCL`), rechaza bases existentes, crea la DB con permisos 0600 y aplica 001–005 sin activar RAW. Comprueba tablas/columnas clave, índice de sesión activa, hashes, integridad, referencias, WAL y escritura/lectura en una transacción revertida; esta comprobación no sustituye una auditoría completa del esquema. Si falla cualquier paso, detenerse y conservar la DB parcial para diagnóstico; no borrarla ni reintentar automáticamente. WAL necesita espacio y escritura en el directorio para archivos auxiliares. Se probó con SQLite temporal en PC, no con `pi`, disco o sistema de archivos de Raspberry.

Antes de habilitar eventos, revisar y colocar fuera del repo la configuración candidata `deploy/samee200-engine.example.json`; la ruta DB debe coincidir, identidad y SA deben confirmarse y umbrales revisarse. En el entorno efectivo de la unidad J1939 establecer `J1939_ENGINE_CONFIG` a ese JSON, `J1939_ENGINE_EVENTS_ENABLED=true` y mantener `J1939_AUTO_EVIDENCE_ENABLED=false`. No publicar archivos de entorno sensibles. Aplicar y reiniciar exclusivamente el receptor mediante una ventana y procedimiento autorizados, no los servicios solares. Confirmar `/api/j1939/status`: `engineIntegration.enabled`, error de inicialización, colas, descartes y errores de escritura; comprobar `/api/j1939/engine/latest` y `/sessions`. Un flag true sin esos controles no prueba persistencia.

## Recuperación, respaldo y reversión

Ejecutar el respaldo con SQLite Online Backup desde una conexión de lectura de la DB J1939 a un archivo nuevo, fuera del repo y con permisos mínimos; validar `quick_check` y conservar una copia independiente. No copiar solo el archivo principal mientras WAL esté activo. Ensayar recuperación en una ruta de prueba aislada, comparar integridad, migraciones, sesiones, huecos y últimos eventos; nunca sobrescribir la DB activa ni archivos WAL. Tras reinicio autorizado verificar integración, estado, checkpoint/sesión y huecos; no interpretar comunicación perdida como STOP. Registrar reloj y observación del operador: la hora exacta de transiciones durante huecos es desconocida.

Si se requiere desactivar, en ventana autorizada volver `J1939_ENGINE_EVENTS_ENABLED=false` y mantener RAW false, reiniciar solo el receptor si corresponde y conservar DB/respaldos; no eliminar ni restaurar sobre almacenamiento activo. Revertir código mediante cambio revisado en PC y pull posterior, sin alterar servicios solares. El modo CAN y su reversión se tratan en `PLAN_08F2F_ALKOSTO.md`.

## Matriz de evidencia

| Función | Implementado | Prueba local | Pendiente |
|---|---|---|---|
| START/STOP, sesión UTC, duración, SA y calidad | Sí | Fixture sintético y DB temporal | Calibración y transición física EMCP3 |
| Pérdida de comunicación y reinicio | Sí, con reconciliación | Simulación; no equivale a corte eléctrico | Prueba supervisada en Raspberry |
| Preparación y permisos DB | Herramienta y procedimiento | WAL y lectura/escritura en DB temporal | Usuario pi, montaje, espacio y persistencia reales |
| Historial web | API y UI existentes; actualización estable para datos iguales | DOM simulado | Dashboard desplegado y datos reales |
| Primer giro y grabación continua | No garantizados | No afirmado | Instrumentación/evidencia independiente |

La subtensión `0x50005` reportada sigue abierta. Los datos reales de 0 rpm, 53 °C, 25,85 V y 355,55 h fueron comunicados por el usuario; no se consultó hardware durante esta intervención.
