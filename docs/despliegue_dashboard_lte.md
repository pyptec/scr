# Dashboard y LTE — preparación para laboratorio

**Candidato para revisión de laboratorio; no validado en Raspberry.** El perfil LTE de laboratorio `samee-4g.nmconnection` no instala ruta predeterminada ni DNS LTE; la plantilla `samee-4g-produccion.nmconnection` permite ambos, pero conserva autoconexión desactivada hasta aprobación y prueba. No cargar ambos perfiles simultáneamente para el mismo módem. NetworkManager documenta que `autoconnect-retries=0` significa reintentos ilimitados, pero la recuperación real debe comprobarse en el equipo: [opciones de conexión](https://www.networkmanager.dev/docs/api/latest/settings-connection.html).

La unidad web propuesta usa Gunicorn como usuario `pi`, puerto 8080 y una ruta SQLite explícita abierta por la aplicación en modo lectura. La ruta debe corresponder a la base real: no iniciarla si difiere. La importación normal de `api.app` ejecuta `init_db`; con `SAMEE_DB_PATH` se selecciona el modo lectura existente, pero compatibilidad de todas las vistas y concurrencia con el escritor siguen pendientes. Gunicorn no está incluido en el entorno del PC ni se ha comprobado en el entorno de Raspberry. La unidad exige dos direcciones de escucha explícitas en `/etc/samee-dashboard/bind.env`; seleccionar exclusivamente IP locales de Ethernet y AP, nunca una dirección comodín o LTE. No se implementa autenticación para el dashboard general ni se alteran reglas de firewall; el acceso de la LAN y AP requiere validación de seguridad.

## A y B — PC y Git

El responsable debe revisar los cambios, pruebas y publicación antes de ejecutar en Raspberry:

```bash
cd /home/pi/SAMEE200-PANELES/scr
git status --short
git branch --show-current
git log -1 --oneline
git pull --ff-only
git log -1 --oneline
```

No ejecutar el pull con cambios locales que impidan una actualización segura. Confirmar el commit publicado y los archivos antes de proseguir.

## C y D — LTE y rutas

Con acceso físico o alternativo al AP, comprobar `nmcli device status`, `mmcli -L`, `nmcli connection show --active`, `ip -4 route` y `resolvectl status` si está disponible. Antes de cargar un perfil, resolver la sesión QMI manual y confirmar que ModemManager sea el único gestor; ver [procedimiento y punto de parada](despliegue_samee_4g_networkmanager.md). No reutilizar CID/handle históricos. No cambiar la ruta por defecto durante SSH sin vía de recuperación.

Para laboratorio, revisar e instalar únicamente el perfil sin ruta por defecto descrito en la guía anterior. Su activación no demuestra internet. Para Alkosto, con autorización y conexión de respaldo, revisar la plantilla de producción, comprobar que no haya perfil duplicado y cargarla con permisos root 0600 mediante `nmcli connection load`; activar explícitamente en el dispositivo GSM identificado. La configuración del perfil puede cambiar DNS y rutas al activarse. Revisar `ip -4 route`, DNS y acceso desde Ethernet y AP antes y después; nunca modificar el perfil Wi-Fi. La métrica 700 por sí sola no hace que LTE prevalezca sobre una ruta Ethernet de métrica 100; el responsable deberá planear y autorizar por separado la política Ethernet y sus rutas internas. `ipv4.method=shared` del AP puede realizar NAT: esta intervención no lo modifica y no implica habilitar compartición hacia Ethernet.

Verificar tráfico real por LTE mediante un método aislado aprobado y observar `nmcli connection show --active`, `mmcli` y `ip -4 addr`; un bearer o una IP no prueban internet. Probar DNS, AWS y túnel SSH por separado. Solo tras la prueba controlada, habilitar `connection.autoconnect yes` en el UUID LTE verificado y ensayar desconexión y reconexión. No reiniciar inicialmente.

## E — Unidad web

Comprobar la base y el servidor antes de copiar la unidad:

```bash
test -f /home/pi/SAMEE200-PANELES/scr/data/samee100.db
/home/pi/medidorsamee200paneles/bin/python -m gunicorn --version
ss -ltnp | grep ':8080'
sudo systemd-analyze verify deploy/systemd/samee-dashboard.service
```

Si Gunicorn no está disponible, revisar e instalar `deploy/requirements-dashboard.txt` en el entorno virtual únicamente en una ventana autorizada, sin alterar dependencias globales. Verificar que no exista otro servidor web en 8080. Identificar mediante `ip -4 addr show dev eth0` e `ip -4 addr show dev wlan0` las direcciones reales y definirlas en `/etc/samee-dashboard/bind.env`, propiedad root, por ejemplo `SAMEE_DASHBOARD_ETH_BIND=IP_ETH_VERIFICADA:8080` y `SAMEE_DASHBOARD_AP_BIND=IP_AP_VERIFICADA:8080`. Sustituir los marcadores por direcciones asignadas y distintas de 0.0.0.0 y de LTE; no usar los ejemplos como valores reales. Verificar cambios de IP y política firewall local antes de instalar. Sin el archivo la unidad no arranca. La vinculación a IP no sustituye un firewall ni protege contra cambios de asignación o acceso desde LAN/AP. Probar manualmente Gunicorn con esas mismas direcciones y la base en modo lectura; detenerlo antes de iniciar systemd:

```bash
cd /home/pi/SAMEE200-PANELES/scr
SAMEE_DB_PATH=/home/pi/SAMEE200-PANELES/scr/data/samee100.db /home/pi/medidorsamee200paneles/bin/gunicorn --bind "$ETH_IP:8080" --bind "$AP_IP:8080" --workers 1 --threads 4 api.app:app
```

`ETH_IP` y `AP_IP` deben definirse por el operador con las direcciones verificadas; parar con Ctrl-C. Si una interfaz pierde su dirección el servicio puede fallar al iniciar: no modificar la red automáticamente. Tras revisar rutas y lectura de SQLite, instalar la unidad y verificarla antes de iniciarla:

```bash
sudo install -m 644 deploy/systemd/samee-dashboard.service /etc/systemd/system/samee-dashboard.service
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/samee-dashboard.service
sudo systemctl start samee-dashboard.service
systemctl status samee-dashboard.service --no-pager
curl --fail --max-time 10 "http://$ETH_IP:8080/dashboard"
```

Probar también desde un cliente Ethernet y otro del AP, revisar `ss -ltnp` y comprobar desde una fuente LTE autorizada que 8080 no acepte conexiones, así como `journalctl -u samee-dashboard.service`. Detener la prueba si se observa escucha LTE. Habilitar con `sudo systemctl enable samee-dashboard.service` solo después de superar las pruebas; no asumir que la importación o el estado systemd prueban respuesta HTTP.

## F y G — Integración y recuperación

Comprobar `medidor.service`, ciclos Modbus y publicaciones AWS mediante evidencias operativas existentes; probar dashboard y lectura de SQLite concurrente sin alterar históricos. Simular la pérdida de LTE en una ventana autorizada y verificar adquisición local, reconexión y acceso al AP. El arranque tras reinicio requiere prueba física posterior con autorización y acceso local; no se ha demostrado. Los endpoints Ethernet experimentales deben devolver 404.

Para revertir la web: `sudo systemctl disable --now samee-dashboard.service`, comprobar que el proceso se detuvo y conservar `medidor.service`. Para LTE, desactivar autoconexión y desconectar exclusivamente el UUID creado para la prueba, con acceso alterno confirmado; restaurar manualmente la situación previa documentada. No detener globalmente NetworkManager ni ModemManager y no modificar Wi-Fi. Ante incertidumbre conservar el estado y solicitar intervención local.
