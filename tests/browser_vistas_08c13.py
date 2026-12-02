"""08C.13: navegación y diseño en navegador con histórico en solo lectura."""
import hashlib, json, os, sys, threading, types, uuid
from pathlib import Path
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
paths=[ROOT/'data/integracion_08c10_v3.db',ROOT/'data/samee100.db']
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
before=[sha(p) for p in paths]; os.environ['SAMEE_DB_PATH']=str(paths[0])
sys.modules['dotenv']=types.SimpleNamespace(load_dotenv=Mock()); sys.modules['util']=types.ModuleType('util')
import api.app as app
from db.samee100_db import _db_selection
assert _db_selection()==(paths[0].resolve(),True)
server=make_server('127.0.0.1',0,app.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(headless=True,executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
  page=browser.new_page(viewport={'width':1366,'height':900})
  errors=[]; page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(f'http://127.0.0.1:{server.server_port}/dashboard',wait_until='load')
  page.locator('#fechaInicioReporte').fill('2026-09-10T09:52'); page.locator('#fechaFinReporte').fill('2026-09-10T10:47')
  with page.expect_response(lambda r:'/api/solar/consolidado?' in r.url,timeout=60000) as pending: page.locator('#solarFiltro button[type=submit]').click()
  assert pending.value.status==200
  page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')",timeout=60000)
  assert page.locator('[data-copy=solarVT]').first.inner_text()=='COP 4.905,30'
  tabs=['resumen','detalle','economico','calidad','reportes']
  for width in (320,360,375,390,768,1366,1920):
   page.set_viewport_size({'width':width,'height':900})
   for tab in tabs:
    page.locator('#tab-'+tab).click(); page.wait_for_timeout(100)
    assert page.locator('#vista-'+tab).is_visible()
    dims=page.evaluate('''() => ({client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth})''')
    assert dims['client']==dims['scroll'],(width,tab,dims)
   print('VIEWPORT',width,'5 VISTAS PASS',flush=True)
  page.set_viewport_size({'width':1366,'height':900})
  run=uuid.uuid4().hex
  for tab in tabs:
   page.locator('#tab-'+tab).click(); page.wait_for_timeout(300)
   if tab=='resumen':
    assert page.evaluate("['solarPower','solarEnergy','solarPie','participacionEconomica'].every(id=>{let c=Chart.getChart(id);return c && c.width>0 && c.height>0})")
   if tab=='economico': assert page.evaluate("(()=>{let c=Chart.getChart('solarEconomic');return c && c.width>0 && c.height>0})()")
   assert page.locator('#fechaInicioReporte').input_value()=='2026-09-10T09:52'
   evidence=ROOT/'docs/bitacora'/f'08c13_{run}_{tab}.png'
   with evidence.open('xb') as output: output.write(page.screenshot(full_page=True))
   print('EVIDENCIA',evidence,flush=True)
  assert not errors,errors
  print('PAGE_ERRORS',json.dumps(errors),'BROWSER_PASS',flush=True)
  browser.close()
finally:
 server.shutdown(); after=[sha(p) for p in paths]
 print('HASH_BEFORE',*before,flush=True); print('HASH_AFTER',*after,flush=True); assert before==after
