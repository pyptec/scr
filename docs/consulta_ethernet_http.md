# Consulta Ethernet administrativa

La consulta de `/dashboard/red` y `/api/red/estado` es pública y de solo lectura; no aplica cambios a NetworkManager ni requiere credenciales. El botón de aplicación permanece deshabilitado. La autenticación administrativa se conserva para una fase futura. El equipo y el perfil necesitan validación en Raspberry antes del uso operativo.

HTTP directo no cifra contraseñas ni cookies y cualquier observador del tráfico puede reutilizarlas. La red privada y el AP no eliminan ese riesgo. Se recomienda usar el túnel SSH existente de extremo a extremo y abrir `http://localhost:8088/admin/red/login`; no se considera localhost una credencial. La sesión requiere usuario y contraseña, dura 15 minutos, usa cookies HttpOnly y SameSite Strict, y el cierre requiere CSRF. Por compatibilidad HTTP la cookie no lleva Secure. Evite iniciar sesión directamente por LAN o AP si no se acepta la exposición de credenciales y sesión.

La aplicación queda cerrada si faltan los parámetros externos `SAMEE_NETWORK_SECRET_KEY`, `SAMEE_NETWORK_ADMIN_USER`, `SAMEE_NETWORK_ADMIN_PASSWORD_HASH` o si no está disponible `SAMEE_NETWORK_ADMIN_RATE_DB`. Aprovisione una clave aleatoria distinta por equipo y una contraseña elegida por el administrador; genere el hash con `werkzeug.security.generate_password_hash` en un entorno privado. Entregue las variables al servicio mediante un mecanismo local protegido y compatible con systemd, sin agregarlas a Git ni a los archivos de configuración del proyecto. La clave de sesión debe permanecer estable entre workers y reinicios; rotarla invalida las sesiones.

El archivo SQLite del limitador debe existir antes del inicio y estar fuera del repositorio y de las bases operativas; su directorio debe pertenecer al usuario del servicio y ser privado (0700), y el archivo debe ser privado (0600). Todos los workers deben usar la misma ruta absoluta. La aplicación no crea el archivo: si no puede abrirlo en modo lectura y escritura rechaza el inicio de sesión. El límite global es cinco intentos por ventana móvil de 60 segundos, compartido entre trabajadores y persistente entre reinicios. Un atacante puede agotar la cuota temporalmente.

Para validar posteriormente: comprobar identidad y permisos del archivo y directorio, iniciar sesión por el túnel, consultar perfil activo y desconectado, comprobar menú y salida, verificar que el botón siga deshabilitado y revisar LTE, AP y AWS por sus procedimientos existentes. Ninguna de estas comprobaciones se realizó físicamente durante el desarrollo en PC.

## Aprovisionamiento en Raspberry

Este procedimiento se ejecuta por un administrador con acceso SSH, después de verificar el usuario real de `samee-dashboard.service` (`systemctl show -p User samee-dashboard.service`). El ejemplo supone `pi`; deténgase si el usuario es distinto. No pegue contraseñas en comandos ni publique el archivo resultante. Revise primero si existen los destinos y no los sobrescriba.

```sh
sudo install -d -o pi -g pi -m 0700 /var/lib/samee-network-admin
sudo -u pi touch /var/lib/samee-network-admin/attempts.sqlite
sudo chmod 0600 /var/lib/samee-network-admin/attempts.sqlite
sudo install -d -o root -g root -m 0700 /etc/samee-network-admin
sudo /home/pi/medidorsamee200paneles/bin/python - <<'PY'
import getpass, os, secrets
from pathlib import Path
from werkzeug.security import generate_password_hash
user = input('Usuario administrador (letras y números): ').strip()
if not user.isascii() or not user.isalnum():
    raise SystemExit('Usuario inválido')
password = getpass.getpass('Contraseña: ')
if len(password) < 12 or password != getpass.getpass('Repita contraseña: '):
    raise SystemExit('Contraseña inválida o no coincide')
path = Path('/etc/samee-network-admin/environment')
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w', encoding='utf-8') as f:
    f.write('SAMEE_NETWORK_ADMIN_USER=' + user + '\n')
    f.write('SAMEE_NETWORK_ADMIN_PASSWORD_HASH=' + generate_password_hash(password) + '\n')
    f.write('SAMEE_NETWORK_SECRET_KEY=' + secrets.token_urlsafe(48) + '\n')
    f.write('SAMEE_NETWORK_ADMIN_RATE_DB=/var/lib/samee-network-admin/attempts.sqlite\n')
PY
```

Configure un drop-in local de systemd, fuera del repositorio, que contenga `[Service]` y `EnvironmentFile=/etc/samee-network-admin/environment`, mediante `sudo systemctl edit samee-dashboard.service`. Revise el archivo y su acceso antes de `sudo systemctl daemon-reload` y de reiniciar únicamente `samee-dashboard.service`. Este paso requiere una ventana controlada: interrumpe brevemente el dashboard. Confirme con `systemctl status samee-dashboard.service` y `curl -i http://127.0.0.1:8080/dashboard/red`: sin sesión debe responder 200. No imprima las variables ni el archivo de entorno en terminales compartidas o registros.

Por el túnel existente abra `http://localhost:8088/admin/red/login`, autentíquese y consulte `/dashboard/red`; luego use «Cerrar sesión». La consulta sigue disponible sin sesión, mientras que las rutas administrativas siguen protegidas. Si aparece 503 al autenticar, revise el journal del servicio, que la base exista y los permisos del directorio y de sus archivos auxiliares SQLite, sin mostrar secretos. Si necesita desactivar la autenticación, retire el drop-in local mediante el mecanismo de systemd y reinicie únicamente el dashboard durante una ventana controlada; conserve el archivo privado hasta decidir su rotación. No borre bases energéticas.
