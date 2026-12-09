# 08F.2A — Comparación J1939 SAMEE100 / SAMEE200

## Alcance y fuentes

Revisión estática en PC, sin conexión a Raspberry ni acceso al bus. SAMEE200: `6848242843dca6ca9a59a74aa2197a54e412c7f3`; SAMEE100 referencia remota disponible: `b8385b7015b391a4c179c81fe9b0fd6bbd4f091b`; rama local: `27b9f37f76c374310590d4f80535620209588b28`. Las referencias local y remota SAMEE100 difieren: no se hizo fetch y no se afirma cuál es la versión remota actual. Se compararon ambas con HEAD para los archivos principales. Hay cambios locales anteriores en el YAML y pruebas, excluidos de la comparación de commits.

| Aspecto | SAMEE100 | SAMEE200 | Evidencia / límite |
|---|---|---|---|
| MCP2515, SPI, GPIO, cristal, transceptor | MCP2515 en PCB, can0; no se encontró en las fuentes revisadas asignación verificable de SPI, GPIO, frecuencia o modelo de transceptor instalado. | El usuario informa spi1.0, IRQ GPIO12 y cristal físico 8 MHz; modelo de transceptor no informado. | `b8385b7:docs/j1939.md`, `config/j1939.env.example`; datos de campo comunicados. No se demuestra diferencia física. |
| 250 kbit/s | can0 ya configurado por Linux; bitrate en env es metadato, no configura hardware. | Reportados 250000 bit/s; helper candidato configura/comprueba bitrate y LISTEN-ONLY. | `b8385b7:docs/j1939.md`; `deploy/samee200-can0.py`. La frecuencia efectiva del reloj declarada por el driver no queda demostrada por leer el cristal. |
| LISTEN-ONLY y ACK | El receptor solo llama recv y no asegura listen-only; estado efectivo histórico no encontrado. | Usuario reporta LISTEN-ONLY confirmado y TX cero; helper candidato exige ese modo y restart-ms 0. | `j1939/transport.py`, helper; unidad candidata no demuestra instalación. No se puede afirmar que SAMEE100 diera ACK ni que el modo explique el síntoma. |
| Recepción y filtros | `Bus(interface="socketcan", channel=...)`, recv por defecto 0,5 s; descarta tramas no extendidas tras recibir, sin filtro PGN/SA explícito en esta fuente. | Archivos de transporte, parser, decoder, servicio y catálogo comprometidos idénticos a ambas referencias SAMEE100. | `git diff` de los cinco archivos; no demuestra filtros de otras aplicaciones, configuración del kernel o hardware. |
| Servicio y entorno | `deploy/samee100-j1939.service`: `.env`, ruta SAMEE100, sin precomprobación CAN en esa unidad. | `deploy/samee200-j1939.service` candidato: entorno externo, depende del helper y comprueba CAN; habilitación real no demostrada. Usuario informa servicios J1939 permanentes deshabilitados. | Los ejemplos de entorno no son la configuración efectiva. Servicios solares no inspeccionados en esta intervención. |
| Estado del motor | La bitácora histórica reporta F004 y 0 rpm con controlador conectado; no consta transición física en esa evidencia. | Muestra comunicada: 3000 tramas del único ID `0C0000EA`, motor detenido. | Diferentes momentos/instalaciones; sin captura original verificable no demuestra condiciones idénticas. |

La entrada 08F.1 anterior menciona 12 MHz por información entonces comunicada. **La información más reciente del usuario corrige el dato físico de SAMEE200 a 8 MHz**; no se verificó visualmente ni se determinó el reloj declarado al driver, y no se extrapola al SAMEE100.

## Identificadores y señales

`b8385b7:docs/j1939/ACTIVACION_SAMEE100_ALKOSTO.md` y `b8385b7:docs/bitacora/2026-11-14_samee100_j1939_arranque.md` registran el reporte del responsable: SAMEE100 `ERROR-ACTIVE`, 250000 bit/s, `0CF004EA#FFFFFF0000FFFFFF`, F004/SPN190, SA EA y 0 rpm. Es evidencia histórica reportada como real, no una captura original inspeccionada aquí; no prueba que otras señales ni estados hayan sido verificados.

Según el parser compartido, `0C0000EA` produce prioridad 3, PDU1, PGN 0000, destino 00 y origen EA. `0CF004EA` produce prioridad 3, PDU2, PGN F004 y origen EA. El mismo byte EA no acredita que el emisor físico sea el mismo, y el payload `CDFFFFFFFFFFFFFF` no demuestra RPM. La muestra actual procede del reporte del usuario, no de una captura abierta aquí.

El catálogo comprometido define RPM F004/SPN190 bytes 4–5 ×0,125; temperatura FEEE/SPN110 byte 1 −40; horómetro FEE5/SPN247 bytes 1–4 ×0,05; campo DC1 FEF7 bytes 5–6 ×0,05 como probable. DC2 y frecuencia FE06 están deshabilitados. El catálogo y las pruebas sintéticas no prueban emisión de esos PGN por el EMCP3 real; tampoco asignan automáticamente la SA EA a todos ellos. `tests/test_j1939_docklight_samee200.py` reproduce muestras reportadas de Docklight offline: no es una captura del controlador.

## Hipótesis, ordenadas para investigar

1. **Punto de conexión y tráfico disponible:** comprobar si ambos equipos observaron el mismo par, puerto, segmento, controlador y estado operativo. Un controlador energizado y motor detenido no garantiza por sí solo qué PGN periódicos emite. Revisar plano y documentación del equipo, y contrastar una captura histórica autenticada con otra pasiva fechada.
2. **Modo y presencia de otro nodo activo:** listen-only no proporciona ACK; si el segmento no tiene otro receptor activo, podría haber reintentos. Es una posibilidad, no diagnóstico: la repetición no demuestra falta de ACK. Verificar topología y contadores de errores mediante observación sin modificar el bus.
3. **Capa física y temporización:** discrepancia entre cristal y reloj registrado por el driver, cableado CAN-H/CAN-L, masa/referencia, transceptor/alimentación, polaridad, terminación o calidad de señal podrían afectar la recepción. Verificar visualmente etiquetas y planos, reloj mostrado por `ip` si aparece y contadores. Las mediciones eléctricas y la comprobación de terminación requieren personal cualificado y procedimiento aprobado; no desconectar ni medir resistencia con el sistema energizado por esta guía. Recepción Docklight demuestra un camino de laboratorio, no el tramo real completo.
4. **Diferencia de PGN/SA, filtros externos o decodificación:** el único ID recibido en la muestra es diferente de F004. Revisar captura sin filtros, timestamps y contadores y luego el origen/PGN de una trama auténtica; el decoder no puede crear F004 ausente en candump. El código receptor comparado no muestra filtro explícito PGN/SA, pero no se descartan filtros en otros niveles.

## Siguiente diagnóstico mínimo — ejecución futura por operador

No se ejecutaron estos comandos aquí. En Raspberry, mantener la instalación existente y comprobar primero que `can0` está UP y LISTEN-ONLY; si no lo está, detenerse y no reconfigurarla. Registrar fecha, estado y contadores antes y después; observar hasta 20 tramas durante máximo 15 s, sin publicar datos RAW ni modificar archivos:

```sh
date --iso-8601=seconds
ip -details -statistics link show dev can0
systemctl is-active medidor.service samee-dashboard.service
timeout 15s candump -L -n 20 can0
ip -details -statistics link show dev can0
```

`timeout` puede devolver 124 si no llegan 20 tramas; eso no autoriza cambiar configuración. Comparar RX/TX y errores antes/después, IDs distintos, marcas de tiempo y periodicidad; revisar estado de encendido y topología sin provocar arranque. `candump` es una lectura pasiva de SocketCAN, condicionada a que LISTEN-ONLY siga activo. No arrancar servicios, transmitir, cambiar bitrate, poner la interfaz down/up ni manipular el cableado. Si aparece F004, conservar evidencia local protegida y comparar bytes con fuente y estado confirmados; si no, contrastar captura previa, puerto, reloj y topología antes de plantear cualquier cambio. No se determina una causa raíz con los datos disponibles.

## Validación local

Comparación de objetos Git y 15 pruebas Python de parser/decoder, FakeBus y muestras Docklight offline: OK. Se ejecutaron en el árbol local, con YAML y prueba core previamente modificados; no validan hardware, ACK ni EMCP3. La coincidencia de los cinco archivos comprometidos se comprobó frente a ambas referencias SAMEE100. No se ejecutaron servicios ni se abrió una interfaz CAN.
