"""Prueba local de aislamiento y navegación J1939 con bases sintéticas marcadas."""
import hashlib
import csv
import os
import sys
import threading
import uuid
from pathlib import Path

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
solar = ROOT / 'data/demo_08c14_20261202_a.db'
engine = ROOT / 'data/demo_j1939_08c16_b.sqlite'
os.environ['SAMEE_DB_PATH'] = os.environ['SAMEE_DEMO_DB'] = str(solar.resolve())
os.environ['SAMEE_J1939_DEMO_DB'] = str(engine.resolve())
before = hashlib.sha256(engine.read_bytes()).hexdigest()
import api.app as module

client = module.app.test_client()
result = client.get('/api/demo/j1939')
assert result.status_code == 200 and result.json['mode'] == 'SYNTHETIC_08C16'
assert [x['event_type'] for x in result.json['events']].count('START') == 1
assert [x['event_type'] for x in result.json['events']].count('STOP') == 1
assert result.json['sessions'][0]['duration_seconds'] == 8
assert client.get('/api/j1939/engine/latest').status_code == 403
os.environ['SAMEE_J1939_DEMO_DB'] = str(solar.resolve())
assert client.get('/api/demo/j1939').status_code == 503
os.environ.pop('SAMEE_J1939_DEMO_DB')
assert client.get('/api/demo/j1939').status_code == 503
os.environ['SAMEE_J1939_DEMO_DB'] = str(engine.resolve())
server = make_server('127.0.0.1', 0, module.app, threaded=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
 with sync_playwright() as p:
  browser = p.chromium.launch(headless=True, executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
  page = browser.new_page(viewport={'width':1366,'height':900})
  errors = []
  page.on('pageerror', lambda error: errors.append(str(error)))
  base = f'http://127.0.0.1:{server.server_port}'
  page.goto(base + '/dashboard/resumen')
  page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')")
  assert page.locator('[data-copy="solarET"]').first.inner_text() == '9 kWh'
  page.locator('#tab-grupos').click()
  page.wait_for_load_state('load')
  page.wait_for_function("document.querySelector('#vista-grupos').innerText.includes('Sesión CERRADA')")
  assert page.locator('#vista-grupos').is_visible()
  assert page.locator('.demo-banner').is_visible()
  assert page.locator('#vista-grupos canvas').count() == 2
  assert 'COMM_LOST' in page.locator('#vista-grupos').inner_text()
  assert 'ACTIVE' in page.locator('#vista-grupos').inner_text()
  page.wait_for_function("document.getElementById('maintenanceStatus').innerText.includes('1 sesiones')")
  assert 'DEMO-generator' in page.locator('#maintenanceRows').inner_text()
  page.locator('#maintenanceFrom').fill('2025-12-31')
  page.locator('#maintenanceTo').fill('2025-12-31')
  page.locator('#maintenanceFilter button[type=submit]').click()
  page.wait_for_function("document.getElementById('maintenanceStatus').innerText.includes('1 sesiones')")
  with page.expect_download() as download:
   page.locator('#maintenanceCsv').click()
  with open(download.value.path(), encoding='utf-8-sig', newline='') as stream:
   rows = list(csv.reader(stream))
  assert len(rows) == 2 and rows[1][0:2] == ['SIMULADO', 'DEMO-generator']
  assert float(rows[1][6]) == 8 and rows[1][7:9] == ['CERRADA', 'CONFIRMED']
  page.locator('#maintenanceFrom').fill('2026-01-01')
  page.locator('#maintenanceTo').fill('2026-01-01')
  page.locator('#maintenanceFilter button[type=submit]').click()
  page.wait_for_function("document.getElementById('maintenanceStatus').innerText.includes('0 sesiones')")
  for index, status in [(7,'WARNING'), (8,'ACTIVE'), (9,'RECOVERING'), (10,'NORMAL')]:
   page.get_by_label('Instante simulado').select_option(str(index))
   assert status in page.locator('#vista-grupos').inner_text()
  page.get_by_label('Instante simulado').select_option('8')
  run = uuid.uuid4().hex
  if not os.environ.get('SAMEE_TEST_NO_SCREENSHOTS'):
   with (ROOT/'docs/bitacora'/f'08c16_{run}_escritorio.png').open('xb') as f: f.write(page.screenshot(full_page=True))
  page.set_viewport_size({'width':390,'height':900})
  page.reload()
  page.wait_for_function("document.querySelector('#vista-grupos') && document.querySelector('#vista-grupos').innerText.includes('Sesión CERRADA')")
  if not os.environ.get('SAMEE_TEST_NO_SCREENSHOTS'):
   with (ROOT/'docs/bitacora'/f'08c16_{run}_movil.png').open('xb') as f: f.write(page.screenshot(full_page=True))
  assert not page.locator('#dashboard-nav').is_visible()
  page.locator('.menu-toggle').click()
  page.locator('#tab-resumen').click()
  assert page.url.endswith('/dashboard/resumen')
  assert page.evaluate('document.documentElement.clientWidth === document.documentElement.scrollWidth')
  assert not errors, errors
  browser.close()
finally:
 server.shutdown()
assert hashlib.sha256(engine.read_bytes()).hexdigest() == before
print('PASS_SYNTHETIC_BROWSER: J1939, isolation, navigation, solar and mobile')
