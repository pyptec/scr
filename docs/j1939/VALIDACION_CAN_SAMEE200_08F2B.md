# 08F.2B — Modos CAN y alimentación

## Evidencia comunicada y límites

El responsable informa que SAMEE100 y SAMEE200 tienen MCP2515, spi1.0, IRQ 12, cristal 8 MHz y reloj Linux 4 MHz, a 250000 bit/s. SAMEE100 en laboratorio y con el mismo cable recibió F004, FEEE, FEF7, FEE5 y FE06 desde simulador. En SAMEE200 se informa que, al cambiar temporalmente de LISTEN-ONLY/restart-ms 0 a modo normal/restart-ms 100, se recibieron múltiples identificadores incluyendo `0CF004EA#FFFFFF0000FFFFFF` y `18FEE5EA#C71B0000FFFFFFFF`. El usuario comunica el ensayo; aquí no se vio una captura original ni se identificó independientemente la fuente física. Las dos variables de configuración cambiaron a la vez: falta de ACK es hipótesis plausible, no causa raíz demostrada. La prueba no verifica todas las señales ni sustituye validación del EMCP3 físico.

Estado final comunicado: can0 DOWN, LISTEN-ONLY, 250000, restart-ms 0; `medidor.service` y `samee-dashboard.service` activos, sin servicio J1939 permanente habilitado. No verificado desde el PC.

| Modo | Bitrate | LISTEN-ONLY | restart-ms | Comportamiento |
|---|---:|---|---:|---|
| `listen-only` (predeterminado) | 250000 | on | 0 | Observación sin ACK. |
| `normal-ack` (selección explícita) | 250000 | off | 100 | El controlador puede emitir ACK automático y participar en la gestión de errores aunque Python no envíe tramas. TX cero no prueba ausencia de ACK. |

## Configuración implementada

`deploy/samee200-can0.py` acepta `--mode listen-only` o `--mode normal-ack`; omitir modo selecciona `listen-only`. `--check` comprueba sin configurar; ambas modalidades verifican UP, bitrate, flags y restart-ms y registran el resultado. Se rechazan flags adicionales desconocidos y estados no reconocidos. Sin `--check` el helper puede bajar, reconfigurar y subir can0: afecta el bus y solo debe ejecutarse en una prueba autorizada. Un error posterior al down puede dejar la interfaz abajo. No transmite mensajes de aplicación. Los servicios candidatos existentes no pasan modo y siguen configurando y comprobando el predeterminado pasivo; no arrancan ni validan automáticamente modo normal. No se modificaron ni habilitaron servicios.

Selección de modo normal, únicamente en una futura prueba de laboratorio autorizada, con topología revisada y alimentación corregida: el operador seleccionaría explícitamente `--mode normal-ack` y verificaría con `--check --mode normal-ack` usando el helper instalado y revisado. La selección no es persistente ni se aplica por sí misma en el arranque; iniciar el servicio candidato existente volvería a solicitar modo pasivo. No usar el ejemplo antiguo de activación automática de `PREPARACION_SAMEE200_LAB.md` como procedimiento de esta fase. No enviar mensajes CAN, no arrancar ni detener el grupo. No se hicieron esos cambios aquí.

## Alimentación — bloqueo productivo

El responsable comunica `throttled=0x50005`: bits 0 y 2 activos (subtensión y limitación de frecuencia), bits 16 y 18 históricos. También informa core 0.8600 V, ARM 600117184 Hz y 47.2 °C. El voltaje de core no mide los 5 V de entrada. El historial de bits no indica duración ni causa. El reloj y la temperatura aislados no diagnostican la fuente.

La fuente externa 12 V/5 A, LM2576HVSX-ADJ nominal hasta 3 A bajo condiciones de diseño, FDS4935A y MAX6369/CD4017 son información comunicada; no se verificó esquema ni PCB. Solicitar a personal cualificado, con procedimiento de seguridad, mediciones de **+5V en salida del regulador**, **+5_2 después de conmutación** y **5 V en entrada de Raspberry**, referidas a la masa apropiada y comparadas bajo carga y transitorios; identificar físicamente cada punto mediante esquema y PCB, no asumir pines o accesibilidad. Registrar tensión y rizado con instrumentos apropiados, carga y condiciones; no puentear, desconectar ni modificar componentes en esta fase. No se atribuye al watchdog ni se diagnostica el componente causante.

## Validación futura

Corregir y verificar alimentación físicamente, revisar condiciones actuales e históricas de throttling y topología CAN, y acordar ventana de laboratorio. Comprobar servicios solares sin reiniciarlos, estado y contadores de can0, ausencia de emisores desde la aplicación, configuración efectiva y captura acotada de PGN con tiempos. Comparar ensayos variando una condición a la vez cuando sea viable; no inferir ACK de TX cero. Revisar procedencia de señales y valores de referencia antes de habilitar la integración. La aceptación de software con mocks no autoriza producción ni certifica recepción EMCP3.
