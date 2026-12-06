# Preparación J1939 SAMEE200 para laboratorio

Estado: candidato local, no instalado ni validado con EMCP3. La recepción de las tramas Docklight en MCP2515 fue reportada por el usuario. La unidad `deploy/samee200-j1939.service` es una propuesta específica para SAMEE200; no sustituye una unidad ya instalada. Antes de cualquier activación, inspeccione `systemctl list-units --all '*j1939*'` y `systemctl cat` de las unidades encontradas; no inicie un segundo receptor.

La unidad propuesta ejecuta `services/j1939_can_service.py` como `pi`, usa `/home/pi/medidorsamee200paneles/bin/python` y lee `/etc/samee200-j1939/receiver.env`, externo al repositorio. El entorno debe tener `python-can` y las dependencias existentes del proyecto. Su proceso recibe mediante SocketCAN; no expone una operación de transmisión. El modo listen-only, sin embargo, debe comprobarse en el controlador: el código no lo activa ni lo garantiza.

La unidad `samee200-can0.service` espera hasta 30 segundos la interfaz y comprueba `UP`, `250000`, `LISTEN-ONLY` y `restart-ms 0`. Si ya coincide no la altera; si no coincide, puede bajarla para configurarla y subirla de nuevo. El receptor requiere esta unidad y vuelve a comprobar los parámetros antes de iniciar. No instalarla hasta revisar si otra unidad administra can0. El helper se instala fuera del repositorio con propietario root, pues la unidad de configuración se ejecuta con privilegios. La prueba física y la compatibilidad con el formato de `ip` de la Raspberry siguen pendientes. LISTEN-ONLY no transmite ACK: con un solo transmisor puede requerirse otro nodo activo que reconozca las tramas.

Para una futura instalación autorizada, después de revisar que no existan servicios CAN/J1939 en conflicto, desde el directorio del proyecto:

```sh
git pull --ff-only
sudo install -d -m 755 /usr/local/libexec /etc/samee200-j1939
sudo install -o root -g root -m 755 deploy/samee200-can0.py /usr/local/libexec/samee200-can0.py
sudo install -o root -g root -m 644 deploy/samee200-can0.service deploy/samee200-j1939.service /etc/systemd/system/
if sudo test ! -e /etc/samee200-j1939/receiver.env; then
  sudo install -o root -g root -m 644 deploy/samee200-j1939.env.example /etc/samee200-j1939/receiver.env
else
  echo 'Existe receiver.env: revisar antes de continuar.'
fi
sudo systemctl daemon-reload
sudo systemctl enable --now samee200-can0.service samee200-j1939.service
ip -details -statistics link show can0
systemctl status samee200-can0.service samee200-j1939.service
curl --fail http://127.0.0.1:8765/api/j1939/status
```

Revisar previamente el archivo de entorno para no sobrescribir una configuración existente. El dashboard necesita su propia variable `J1939_ENABLED=true` y el mismo puerto; el archivo de entorno del receptor no modifica automáticamente el proceso Gunicorn. Verificar su configuración y las rutas efectivas antes de probar el proxy. Para detener la prueba: `sudo systemctl disable --now samee200-j1939.service` y, si procede, `sudo systemctl disable --now samee200-can0.service`; detener la unidad CAN no baja la interfaz. No borrar datos ni tocar los servicios de adquisición.

El ejemplo `deploy/samee200-j1939.env.example` deja deshabilitados el registrador de sesiones y la evidencia automática. No se debe afirmar que las sesiones estén activas con esa configuración. Antes de activarlas, revisar la configuración y migraciones 001 a 005 sobre una copia de prueba y la ruta SQLite elegida; respaldar la base operativa mediante un procedimiento compatible con SQLite. No aplicar migraciones a datos productivos sin una fase de revisión específica.

Las rutas `/api/j1939/` del dashboard dependen de `J1939_ENABLED` y del servicio local configurado; consulte el código y la configuración efectiva antes de activar. Tras una instalación autorizada, verificar estado y journal de la unidad, la API local, ausencia de nuevos errores CAN y accesibilidad del dashboard; confirmar además el conteo TX sin cambios y observar tramas Docklight. La validación EMCP3 real sigue pendiente. La desactivación de la prueba consiste en detener y deshabilitar únicamente la unidad J1939 candidata, sin reiniciar `can0`, adquisición, LTE ni el dashboard; conservar la base y la evidencia para revisión.
