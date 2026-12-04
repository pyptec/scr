# Servicio de medición SAMEE200-SOL-GEN

La instalación y validación física corresponden al operador en Raspberry. El túnel SSH inverso es independiente de esta unidad; no modificarlo. Antes de iniciar, identificar cualquier otra unidad o proceso de adquisición y detenerlo de forma ordenada. Una unidad systemd evita iniciar dos veces esa misma unidad, pero no impide procesos manuales ni otras unidades.

```bash
cd /home/pi/SAMEE200-PANELES/scr
git status --short --branch
pgrep -af '[p]ython.*pypmedidores.py'
systemctl list-units --all --type=service | grep -i medidor
```

Si existe un proceso, identificar su propietario y unidad, detenerlo con `systemctl stop` si pertenece a un servicio o con SIGTERM si es manual, y comprobar que terminó con `pgrep`. No continuar si permanece una instancia activa. Revisar cambios locales antes de actualizar:

```bash
git pull --ff-only
sudo cp deploy/systemd/medidor.service /etc/systemd/system/medidor.service
sudo systemd-analyze verify /etc/systemd/system/medidor.service
sudo systemctl daemon-reload
sudo systemctl enable medidor.service
sudo systemctl start medidor.service
```

El inicio incluye 90 segundos de espera en cada arranque o reinicio. `network-online.target` ordena el inicio, pero no garantiza conectividad AWS. Verificar después de la espera:

```bash
sudo systemctl status medidor.service
sudo journalctl -u medidor.service -n 100 --no-pager
pgrep -af '[p]ython.*pypmedidores.py'
systemctl show medidor.service -p MainPID -p Environment
```

Confirmar que existe un solo proceso y que `Environment` incluye `SAMEE_LOCAL_ONLY=false`. Para comprobar la variable efectiva del proceso sin mostrar otras variables, con el servicio activo:

```bash
pid=$(systemctl show --value -p MainPID medidor.service)
sudo cat /proc/"$pid"/environ | tr '\0' '\n' | grep '^SAMEE_LOCAL_ONLY='
```

`false` permite AWS; no demuestra conexión ni entrega. Revisar el journal y la recepción real en iotrack. No imprimir el entorno completo, pues puede contener secretos.

Operación:

```bash
sudo systemctl stop medidor.service
sudo systemctl restart medidor.service
sudo systemctl disable medidor.service
```

Para revertir la activación, detener y deshabilitar la unidad, verificar que ya no exista el proceso y recuperar el mecanismo anterior solamente tras comprobar que no se duplicará. El programa no tiene un manejador explícito SIGTERM de cierre ordenado: validar en laboratorio la detención, reinicio e integridad de SQLite sin modificar datos históricos. No se modifican Flask ni el túnel mediante esta unidad.
