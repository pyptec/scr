"""Comprobación de páginas independientes contra una base DEMO marcada."""
import os, sqlite3, sys, threading, types, uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
path=(ROOT/'data/demo_08c14_20261202_a.db').resolve()
os.environ['SAMEE_DB_PATH']=os.environ['SAMEE_DEMO_DB']=str(path)
import api.app as module
assert module.DEMO_MODE
with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as conn:
    start,end=conn.execute('SELECT min(CAST(timestamp_utc AS INTEGER)),max(CAST(timestamp_utc AS INTEGER)) FROM mediciones_detalle').fetchone()
server=make_server('127.0.0.1',0,module.app,threaded=True); threading.Thread(target=server.serve_forever,daemon=True).start()
local=lambda t:datetime.fromtimestamp(t,timezone(timedelta(hours=-5))).strftime('%Y-%m-%dT%H:%M')
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(headless=True,executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe')
  page=browser.new_page(viewport={'width':1366,'height':900},accept_downloads=True)
  errors=[]; page.on('pageerror',lambda e:errors.append(str(e)))
  base=f'http://127.0.0.1:{server.server_port}'
  page.goto(base+'/dashboard/resumen',wait_until='load')
  response=page.request.get(base+f'/api/solar/consolidado?inicio={start}&fin={end}'); assert response.status==200
  data=response.json(); assert data['exportacion_total_kwh']['valor']==9
  page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')")
  run=uuid.uuid4().hex
  for name in ('resumen','detalle','economico','calidad','reportes'):
   if name!='resumen': page.locator('#tab-'+name).click(); page.wait_for_load_state('load')
   assert page.url.endswith('/dashboard/'+name),page.url
   assert page.locator('.demo-banner').inner_text()=='MODO DEMOSTRACIÓN — DATOS SIMULADOS'
   assert page.locator('#vista-'+name).is_visible()
   page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')",timeout=30000)
   assert page.locator('#fechaInicioReporte').input_value()==local(start)
   if name=='detalle':
    page.wait_for_function("(() => {let c=Chart.getChart('chartPrincipal');return c && c.data.datasets[0].data.length && c.data.datasets[0].data.every(x=>x>=5 && x<=7)})()",timeout=30000)
    assert 'ME337-1 SIMULADO' in page.locator('#tituloGrafica').inner_text()
   out=ROOT/'docs/bitacora'/f'08c14_demo_{run}_{name}.png'
   with out.open('xb') as f: f.write(page.screenshot(full_page=True))
   print('PAGINA',name,'PASS','EVIDENCIA',out.name,flush=True)
  for button in ('descargarEnergiaCsv','descargarEnergiaExcel','descargarEconomicoCsv','descargarEconomicoExcel'):
   with page.expect_download() as d: page.locator('#'+button).click()
   assert Path(d.value.path()).stat().st_size>0
   print('DESCARGA',button,'PASS',flush=True)
  assert page.request.post(base+'/api/j1939/capture/start').status==403
  assert page.request.get(base+'/dashboard/invalida').status==404
  page.set_viewport_size({'width':390,'height':900})
  for name in ('resumen','detalle','economico','calidad','reportes'):
   assert not page.locator('#dashboard-nav').is_visible()
   page.locator('.menu-toggle').click()
   assert page.locator('#dashboard-nav').is_visible()
   if name == 'resumen':
    mobile_menu=ROOT/'docs/bitacora'/f'08c14_demo_{run}_menu_movil.png'
    with mobile_menu.open('xb') as f: f.write(page.screenshot(full_page=False))
   page.locator('#tab-'+name).click(); page.wait_for_load_state('load')
   page.wait_for_function("document.getElementById('solarEstado').textContent.includes('Consulta cargada')",timeout=30000)
   assert page.evaluate('document.documentElement.clientWidth===document.documentElement.scrollWidth')
   mobile=ROOT/'docs/bitacora'/f'08c14_demo_{run}_movil_{name}.png'
   with mobile.open('xb') as f: f.write(page.screenshot(full_page=True))
   print('MOVIL',mobile.name,flush=True)
  assert not errors,errors
  print('ERRORES',errors,'BROWSER_PASS',flush=True)
  browser.close()
finally: server.shutdown()
