# LTE con ModemManager y NetworkManager — propuesta para validación

Se elige ModemManager para el control del módem QMI y NetworkManager para el perfil e IP. Esto evita mantener un segundo administrador WDS/CID. La alternativa Python anterior no demuestra la propiedad de sesiones después de reinicios; no ejecutarla como gestor simultáneo. El monitor anterior tampoco es necesario para esta arquitectura.

ModemManager documenta puertos QMI y `qmi_wwan`, y explica que QMI RAW-IP generalmente entrega parámetros IP estáticos mediante el bearer para que el gestor de red configure la interfaz. La documentación no confirma la combinación exacta SIM7600G-H/firmware/paquetes de esta Raspberry: se requiere validación en el equipo. No cambiar la composición USB ni forzar RNDIS. Fuentes: [detección de puertos](https://modemmanager.org/docs/modemmanager/port-and-device-detection/), [configuración IP LTE](https://modemmanager.org/docs/modemmanager/ip-connectivity-setup-in-lte-modems/), [opciones de conexión NetworkManager](https://www.networkmanager.dev/docs/api/latest/settings-connection.html).

El perfil `deploy/networkmanager/samee-4g.nmconnection` contiene APN Claro, autoconexión inicialmente desactivada, IPv4 sin ruta predeterminada y sin DNS automático, e IPv6 desactivada. No fija `wwan0`; identificar el dispositivo en cada instalación y seleccionar explícitamente el que NetworkManager presenta. Ninguna métrica habilita failover aquí. `never-default` no impide toda ruta conectada y la conectividad mediante LTE debe validarse de forma aislada. La recuperación de NM y sus límites dependen de versión y configuración; `autoconnect-retries=0` solicita reintentos ilimitados cuando se habilite autoconexión, pero debe probarse. No activar autoconexión en la primera prueba.

## Auditoría previa en Raspberry — ejecución manual futura

No ejecutar hasta acordar una ventana de intervención y disponer de acceso local o alternativo. La instalación o inicio de ModemManager puede detectar y sondear el módem activo; no instalar ni iniciar servicios antes de resolver el riesgo de la sesión manual. Comprobar versiones y estado sin imprimir identificadores de SIM en registros compartidos:

```bash
cd /home/pi/SAMEE200-PANELES/scr
git status --short
git branch --show-current
git log -1 --oneline
command -v nmcli mmcli qmicli ip
systemctl is-active NetworkManager ModemManager medidor.service
nmcli device status
nmcli connection show
ip -4 route show default
ip -4 address show dev eth0
```

Verificar que SSH y AWS estén funcionando y que haya acceso de recuperación. Comprobar políticas `unmanaged` y perfiles existentes antes de cambiar el dispositivo WWAN; no modificar perfiles Ethernet/Wi-Fi. La identificación del módem debe asociar control y datos mediante sysfs y `qmicli -w`; no suponer que los índices son permanentes. Si ModemManager ya está activo, inspeccionar `mmcli -L` y su módem correspondiente sin iniciar otro gestor. No ejecutar consultas qmicli simultáneamente si el acceso es incierto.

## Transferencia manual: punto de parada obligatorio

El responsable debe encontrar el registro original de la sesión manual y comprobar que el CID, handle y dispositivo pertenecen a esa misma generación USB. Una consulta con un CID nuevo no demuestra que no existan sesiones de terceros. El CID y handle históricos no son prueba de vigencia; si no puede demostrarse la atribución o la ausencia de gestores competidores, **detener el procedimiento sin cerrar ni liberar nada**.

Solo si se ha demostrado la propiedad, el estado y el dispositivo y existe una ventana controlada, el operador puede detener la sesión con los valores verificados en ese momento, con ModemManager y cualquier gestor concurrente sin controlar ese módem:

```bash
# Sustituir los tres valores mediante inspección local, nunca por los históricos.
sudo qmicli -p -d "$QMI_DEVICE" --wds-stop-network="$PDH_VERIFICADO" --client-cid="$CID_VERIFICADO" --client-no-release-cid
# Solo tras confirmar que terminó y que el CID es el mismo cliente propio:
sudo qmicli -p -d "$QMI_DEVICE" --wds-noop --client-cid="$CID_VERIFICADO"
```

No se dispone aquí de un método validado que enumere y atribuya con certeza todas las sesiones y handles del dispositivo. Confirmar el resultado con la herramienta y evidencia de la sesión original y revisar el estado de la interfaz; ante error o incertidumbre, parar. No iniciar ModemManager hasta resolverlo. Esta transición aún requiere validación local y no está lista para laboratorio.

## Perfil y prueba futura

Después de verificar paquetes, compatibilidad, ausencia de sesión manual y control único del módem, preparar el perfil sin activarlo. Revisar previamente `nmcli connection show` y no crear otro perfil del mismo nombre. Copiar la plantilla al directorio de perfiles con dueño root y permisos 0600, y cargarla explícitamente:

```bash
sudo install -o root -g root -m 600 deploy/networkmanager/samee-4g.nmconnection /etc/NetworkManager/system-connections/samee-4g.nmconnection
sudo nmcli connection load /etc/NetworkManager/system-connections/samee-4g.nmconnection
nmcli -f connection.id,connection.autoconnect,gsm.apn,ipv4.never-default,ipv4.ignore-auto-dns connection show id samee-4g
```

Revisar el estado gestionado de la interfaz y resolverlo únicamente para el dispositivo celular, conforme a la versión de NM y su configuración local. Activar manualmente con `sudo nmcli connection up id samee-4g ifname "$DISPOSITIVO_NM"` solo después de confirmar el nombre que NM expone para ese módem; puede no coincidir con el puerto de datos WWAN. Consultar `mmcli -L`, `nmcli device status`, `nmcli connection show --active`, `ip -4 address show dev "$WWAN"` e `ip -4 route show`. Probar tráfico LTE usando un método aislado aprobado que no altere rutas globales; `ping -I "$WWAN"` puede fallar por falta de ruta aun con sesión correcta y no es prueba concluyente. Verificar `medidor.service`, AWS y SSH antes de cualquier cambio adicional. El perfil no habilita salida a internet ni failover por sí solo.

Solo tras pruebas autorizadas de desconexión, recuperación USB, cambio de IP y coexistencia se podría activar `connection.autoconnect yes` en el perfil y verificar comportamiento y límites de reintentos. No se han hecho esas pruebas.

## Rollback

Antes de ejecutar cualquier paso, preservar acceso alterno. Para revertir un perfil efectivamente creado por esta intervención, desactivar autoconexión y detener exclusivamente ese perfil mediante su UUID verificado; después eliminarlo y retirar únicamente su archivo. Verificar rutas, DNS, SSH, AWS y `medidor.service`. No detener ModemManager ni NetworkManager globalmente si otros servicios dependen de ellos. Recuperar la sesión manual solo mediante un procedimiento autorizado y con parámetros obtenidos de nuevo; no reutilizar identificadores antiguos.
