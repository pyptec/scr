"""Exercise the real Flask app against the project's marked demo database."""
import os
import tempfile
import threading
import sys
import types
from pathlib import Path
from unittest.mock import patch
from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
demo = root / 'data/demo_08c14_20261202_a.db'
os.environ['SAMEE_DB_PATH'] = os.environ['SAMEE_DEMO_DB'] = str(demo)
sys.modules['dotenv'] = types.SimpleNamespace(load_dotenv=lambda *args, **kwargs: None)
import api.app as module
# Keep the marked database read-only while exercising production route behavior;
# demo mode deliberately blocks every POST, including the login under test.
module.DEMO_MODE = False

with tempfile.TemporaryDirectory() as folder:
    db = Path(folder) / 'rate.sqlite'
    db.touch()
    module.app.config.update(SECRET_KEY='test-only-key', NETWORK_ADMIN_USER='test', NETWORK_ADMIN_PASSWORD_HASH=generate_password_hash('test-password'), NETWORK_ADMIN_RATE_DB=str(db))
    server = make_server('127.0.0.1', 0, module.app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    status = {'addresses': [{'address': '10.0.0.5', 'mask': '255.255.255.0'}], 'link': 'up', 'active_gateway': '10.0.0.1', 'profile': 'LAN', 'persistent': {'addresses': '10.0.0.5/24', 'dns': '1.1.1.1'}}
    try:
        with patch('api.ethernet_routes.read_status', return_value=status), sync_playwright() as p:
            browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
            for width in (320, 360, 390, 768, 1366):
                context = browser.new_context(viewport={'width': width, 'height': 900})
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                base = f'http://127.0.0.1:{server.server_port}'
                assert page.goto(base + '/dashboard').status == 200
                if page.locator('.menu-toggle').is_visible():
                    page.locator('.menu-toggle').click()
                assert page.get_by_role('link', name='Configuración de red').is_visible()
                assert page.goto(base + '/dashboard/red').status == 200
                page.goto(base + '/admin/red/login')
                page.locator('[name=username]').fill('test')
                page.locator('[name=password]').fill('test-password')
                page.get_by_role('button', name='Ingresar').click()
                page.wait_for_url('**/dashboard/red')
                page.get_by_text('CONECTADO', exact=True).wait_for()
                assert page.locator('#ip').inner_text() == '10.0.0.5'
                assert page.locator('#saved-dns').inner_text() == '1.1.1.1'
                assert page.get_by_role('button', name='Aplicar configuración de red').is_disabled()
                page.goto(base + '/dashboard')
                link = page.get_by_role('link', name='Configuración de red')
                if page.locator('.menu-toggle').is_visible():
                    page.locator('.menu-toggle').click()
                assert link.is_visible()
                link.click()
                page.get_by_role('button', name='Cerrar sesión').click()
                page.wait_for_url('**/dashboard')
                assert page.goto(base + '/dashboard/red').status == 200
                assert not errors, errors
                context.close()
            browser.close()
    finally:
        server.shutdown()
        thread.join()
print('Dashboard integrado: cinco tamaños aprobados')
