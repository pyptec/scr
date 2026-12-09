# 08F.1 - Cierre funcional de Reportes y diagnostico J1939

## Alcance y evidencia

La persona responsable informa que el commit a85c31443ffdb1b6d49aee905a1168139e1c424b esta instalado en Raspberry y que Reportes, CSV energetico/economico y Excel energetico/economico fueron verificados con datos reales, nombres diferenciados, jornada completa y consistencia. Informa medidor.service y samee-dashboard.service activos y HTTP 200 en Reportes. Es evidencia comunicada, no una inspeccion ejecutada por esta intervencion. La validacion funcional 08E se cierra para esos escenarios; sigue pendiente certificacion metrologica y no se demostraron cuotas estrictas de recursos. Referencia comunicada anteriormente: 170 + 237 = 407 kWh, EPExp 0 kWh y 351489.27 COP con tarifa 863.61. No se modifico ni leyo la base operativa.

El diagnostico a continuacion describe codigo local a85c314 y, donde se indica, trabajo local sin publicar. No confirma que los servicios J1939 esten instalados o activos en SAMEE200 ni que un EMCP3 real emita los PGN. En la bitacora se reporta recepcion fisica MCP2515 desde Docklight, no desde el EMCP3 (docs/j1939/PREPARACION_SAMEE200_LAB.md; bitacora seccion Docklight). El oscilador de 12 MHz y la instalacion de campo son datos aportados por el usuario, no verificados aqui.

## Inventario y arquitectura

| Archivo | Funcion y estado |
|---|---|
| services/j1939_can_service.py | Proceso receptor independiente; selecciona socketcan/serial/replay, API local, reconexion y cierre. No fue iniciado aqui. |
| j1939/transport.py | SocketCanFrameSource usa recv, filtra tramas no extendidas y no expone TX; SerialCanFrameSource solo lee; ReplayCanFrameSource reproduce capturas. No asegura por si mismo modo listen-only fisico. |
| j1939/parser.py, models.py | Identificador 29 bits, PGN/SA, validacion SLCAN y objetos de trama/senal. |
| j1939/decoder.py, config.py, state.py | Catalogo YAML; extrae bytes little endian, escala, offset, invalidez y rangos; estado, ultima muestra, contadores y recientes. |
| j1939/service.py, api/app.py | API local ThreadingHTTPServer y proxy Flask; servicio independiente, no WebSocket identificado. |
| j1939/engine_detector.py, engine_recorder.py, engine_store.py, integration.py | Detector RPM con tiempos/muestras y estado UNKNOWN; sesiones/eventos opcionales, cola y persistencia. Requiere identidad, configuracion y evidencia de campo. |
| j1939/capture.py, auto_evidence.py, evidence_store.py | Captura RAW y evidencia asociada, limites configurables; activacion/persistencia deben revisarse antes de usar en campo. |
| j1939/history.py, external_reports.py, migrations/001..005 | Consultas de sesiones, historial, reportes externos y esquema; no aplicar migraciones sobre base productiva en esta fase. |
| config/j1939_signals.yml | Catalogo de seis definiciones; tiene cambios locales preexistentes sin publicar, incluidos nombres de refrigerante y DC1. DC1 como bateria es atribucion del usuario, PROBABLE, no SPN confirmado. |
| config/j1939.env.example, j1939_recorder.example.json, j1939_integration.example.json, samee100_alkosto_j1939.reference.json | Ejemplos y referencia, no prueban configuracion activa ni identidad del equipo SAMEE200. |
| deploy/samee200-can0.py, samee200-can0.service, samee200-j1939.service, samee200-j1939.env.example | Propuestas de configuracion/servicio; helper comprueba can0 250000 y LISTEN-ONLY; no se instalaron ni ejecutaron. Verificar conflictos y reloj MCP2515 antes de cualquier activacion. |
| static/js/dashboard.js, j1939_diagnostics.js, j1939_history.js, j1939_maintenance.js; templates/dashboard.html; dashboard_vistas_08c13.js | Polling, RPM por SA, frescura, captura y vistas de sesiones/mantenimiento. history.js y plantilla tienen cambios locales ajenos; no se publican aqui. |
| tools/demo_j1939_08c16.py, tests/generar_demo_08c14.py | Generan datos/bases sinteticas para la vista demo; no prueban CAN ni un EMCP3. tests/test_j1939_docklight_samee200.py reproduce offline tramas reportadas, no transmite. ReplayCanFrameSource permite reproducir archivos existentes. No se identifico en este inventario un transmisor CAN fisico de simulacion listo para produccion. |
| tests/test_j1939_*.py y tests/test_j1939_*.js | Pruebas de parser, decoder, transporte simulado, detector, API, captura, persistencia y DOM. tests/browser_j1939_08c16.py cubre demo visual. No todas se ejecutaron en esta intervencion. |
| docs/j1939.md y docs/j1939/* | Contratos, preparacion de laboratorio, catalogo, integracion, captura automatica y sesiones. El catalogo historico antecede algunas integraciones posteriores; verificar siempre codigo actual. |

Arquitectura prevista: MCP2515/can0 -> SocketCanFrameSource -> J1939Runtime.process -> parser/SignalDecoder -> SignalState y captura -> API interna localhost:8765 -> proxy Flask -> polling JS. El registro de eventos y evidencia es opcional, deshabilitado por defecto en j1939/config.py y en deploy/samee200-j1939.env.example. El servicio de adquisicion solar no depende del receptor para funcionar segun su separacion de procesos, pero la coexistencia en Raspberry no fue probada en esta intervencion. Las muestras recientes de SignalState y el historial de motor tienen politicas de origen distintas; /engine/latest filtra SA 0xEA, por lo que esa identidad debe verificarse antes de usarla con el controlador real.

## Matriz tecnica de senales

Bytes numerados desde 1, little endian, sin signo, escala y offset del YAML local. IDs dados son ejemplos sinteticos de pruebas, no identidad de ECU real. CONFIRMED en YAML expresa contrato de referencia, no una validacion fisica de EMCP3.

| Variable | PGN hex | SPN | CAN ID de fixture | Bytes | Escala | Offset | Unidad | Estado/fuente |
|---|---|---|---|---|---|---|---|---|
| RPM motor | F004 | 190 | 0CF004EA | 4-5 | 0.125 | 0 | rpm | Habilitado; test_j1939_core.py y test_j1939_docklight_samee200.py, muestras sinteticas; ID/SA real pendiente. |
| Temperatura refrigerante | FEEE | 110 | 18FEEEEA | 1 | 1 | -40 | C | Habilitado; mismas pruebas sinteticas. |
| Horometro motor | FEE5 | 247 | 18FEE5EA | 1-4 | 0.05 | 0 | h | Habilitado; misma prueba sintetica, no equivale a tiempo de sesiones. |
| Campo DC1, bateria probable | FEF7 | no asignado | 18FEF7EA (fixture core) | 5-6 | 0.05 | 0 | V | Habilitado PROBABLE; asociacion bateria comunicada, no confirmada fisicamente; cambio local de etiqueta no publicado. |
| Campo DC2 | FEF7 | no asignado | no confirmado | 7-8 | 0.05 | 0 | V | Deshabilitado UNKNOWN, no disponible en decoder normal. |
| Frecuencia candidata | FE06 | no asignado | 0CFE06EA (fixture) | 1-2 | 0.2 | 0 | Hz | Deshabilitada por contratos contradictorios; no presentar como frecuencia real. |
| L1-L2, L2-L3, L1-L3 y L1/L2/L3-N | no identificado | no asignado | no identificado | no identificado | no identificado | no identificado | V | No hay definicion CAN activa identificada; valores del generador demo son sinteticos. |
| Estado de motor | no es PGN adicional | no asignado | no aplica | no aplica | no aplica | no aplica | estado | Detector inferido de RPM, configurable y opcional; no equivale a una alarma o estado EMCP3 confirmado. |
| Alarmas, sobrevelocidad, combustible, protecciones | no identificado | no asignado | no identificado | no identificado | no identificado | no identificado | no asignada | No se identifico contrato activo; informacion demo y eventos inferidos no son alarmas fisicas verificadas. |

## API, dashboard y estados

El proxy api/app.py:_j1939_proxy retorna 503 J1939_DISABLED si J1939_ENABLED no esta activado, y 503 J1939_SERVICE_UNAVAILABLE si falla localhost; no equivale a motor detenido. Ofrece GET /api/j1939/status, /signals, /signals/<key>, /frames/recent, /capture/status, /captures y descarga; POST de captura start/stop/marker no transmite CAN pero escribe evidencia si se habilita. /api/j1939/engine/latest, /sessions, /sessions/<id>, /maintenance y evidencia dependen de la integracion; servicio interno devuelve 503 ENGINE_INTEGRATION_UNAVAILABLE o HISTORY_UNAVAILABLE si falta integracion/DB. /api/demo/j1939 usa base marcada sintetica, separada del equipo real. No se verificaron servicios reales ni se invoco API Raspberry.

La vista Grupos mueve #j1939Section si se habilita; si no, informa indisponibilidad o presenta demo marcada. dashboard.js consulta status, signals, frames y capturas; j1939_diagnostics.js distingue comunicacion ausente, desactualizada y RPM valida por SA, sin inferir parada por silencio. j1939_history.js presenta sesiones y detalle si existe integracion; la calidad y las fechas deben interpretarse con el historial persistido, no como valores actuales. Datos AC y sobrevelocidad de demo no son mediciones. Pruebas Flask de proxy con DB bloqueada y dependencia fuera de linea verifican 503; no prueban una Raspberry real.

## Plan minimo 08F.2 (pendiente de revision, no ejecutar aqui)

1. Revisar configuracion y servicios existentes en campo de forma pasiva; verificar version, cableado, oscilador, bitrate, terminacion y ausencia de receptor duplicado sin cambiar servicios.
2. Con autorizacion expresa y plan de seguridad, comprobar listen-only real y que TX no aumenta; capturar evidencia pasiva protegida, sin publicar RAW ni enviar CAN.
3. Identificar SA, PGN, periodicidad y escalas del EMCP3 con documentacion del equipo y comparacion de valores de referencia; validar bateria, frecuencia y fases individualmente antes de habilitarlas.
4. Validar UNKNOWN, perdida/reconexion, reloj y estados; revisar como preservar independencia de adquisicion solar, limites de recursos y gestion de SQLite WAL en copia sintetica.
5. Solo con evidencia y revision, definir cambios minimos de catalogo, interfaz e historial, con pruebas sinteticas y despliegue separado; registrar restricciones de metrologia y ausencia de comandos de control.
