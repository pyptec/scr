"""Browser smoke test with synthetic status and a temporary authentication DB."""
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
from flask import Flask
from playwright.sync_api import sync_playwright
from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server
from api.ethernet_routes import ethernet

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    db = Path(directory) / 'rate.sqlite'
    db.touch()
    app = Flask(__name__, template_folder=str(root / 'templates'), static_folder=str(root / 'static'))
    app.secret_key = 'test-only-secret'
    app.config.update(NETWORK_ADMIN_USER='test', NETWORK_ADMIN_PASSWORD_HASH=generate_password_hash('test-password'), NETWORK_ADMIN_RATE_DB=str(db), SESSION_COOKIE_SAMESITE='Strict')
    app.register_blueprint(ethernet)
    server = make_server('127.0.0.1', 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with patch('api.ethernet_routes.read_status', return_value={'addresses': [], 'link': 'down', 'profile': 'LAN', 'persistent': {'addresses': '10.0.0.5/24', 'dns': '1.1.1.1'}}), sync_playwright() as p:
            browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
            for width in (1280, 375):
                context = browser.new_context(viewport={'width': width, 'height': 800})
                page = context.new_page()
                base = f'http://127.0.0.1:{server.server_port}'
                assert page.goto(base + '/dashboard/red').status == 401
                page.goto(base + '/admin/red/login')
                page.locator('[name=username]').fill('test')
                page.locator('[name=password]').fill('test-password')
                page.get_by_role('button', name='Ingresar').click()
                page.wait_for_url('**/dashboard/red')
                page.get_by_text('DESCONECTADO').wait_for()
                assert page.locator('#saved-address').inner_text() == '10.0.0.5/24'
                assert page.get_by_role('button', name='Aplicar configuración de red').is_disabled()
                page.get_by_role('button', name='Cerrar sesión').click()
                page.wait_for_url('**/dashboard')
                assert page.goto(base + '/dashboard/red').status == 401
                context.close()
            browser.close()
    finally:
        server.shutdown()
        thread.join()
print('Consulta sintética: escritorio y móvil aprobados')
